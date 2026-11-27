"""Servidor web: foto de etiqueta -> datos -> fila en el Excel."""
from __future__ import annotations

import hmac
import logging
from datetime import date
from pathlib import Path

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import settings
from .excel import ExcelError, Movimiento, get_excel
from .excel.base import campo_de_encabezado
from .ocr import analizar_imagen
from .parser import extraer
from .plantillas import Plantillas

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("entradasalida")

STATIC = Path(__file__).parent / "static"
MAX_BYTES = 15 * 1024 * 1024

plantillas = Plantillas(settings.plantillas_file)

app = FastAPI(title="Entrada/Salida de material")
app.mount("/static", StaticFiles(directory=STATIC), name="static")


def comprobar_pin(x_app_pin: str = Header(default="")) -> None:
    if settings.app_pin and not hmac.compare_digest(x_app_pin, settings.app_pin):
        raise HTTPException(status_code=401, detail="PIN incorrecto")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/config")
def config():
    return {"pin": bool(settings.app_pin), "backend": settings.backend}


@app.get("/api/estado", dependencies=[Depends(comprobar_pin)])
async def estado():
    """Comprueba la conexión con el Excel y qué columnas se rellenarán."""
    try:
        headers = await run_in_threadpool(get_excel().encabezados, "entrada")
    except ExcelError as exc:
        return {"ok": False, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001
        log.exception("Error comprobando el Excel")
        return {"ok": False, "error": f"Error inesperado: {exc}"}
    columnas = [{"encabezado": h, "campo": campo_de_encabezado(h, settings.field_headers)} for h in headers]
    return {"ok": True, "columnas": columnas}


@app.post("/api/leer", dependencies=[Depends(comprobar_pin)])
async def leer(foto: UploadFile = File(...)):
    data = await foto.read()
    if not data:
        raise HTTPException(400, "La foto está vacía")
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "La foto es demasiado grande")
    try:
        texto, codigos = await run_in_threadpool(analizar_imagen, data)
    except Exception as exc:  # noqa: BLE001
        log.exception("Error leyendo la imagen")
        raise HTTPException(422, f"No se pudo leer la imagen: {exc}") from exc
    r = extraer(texto, codigos)
    # Si ya conocemos este tipo de etiqueta, sus reglas aprendidas mandan
    det = plantillas.detectar(r.lineas, codigos)
    for campo in ("sn", "modelo"):
        valor = getattr(det, campo)
        if valor:
            setattr(r, campo, valor)
            lista = getattr(r, f"{campo}_candidatos")
            if valor in lista:
                lista.remove(valor)
            lista.insert(0, valor)
    log.info("Leído S/N=%r modelo=%r plantilla=%r (codigos=%s)", r.sn, r.modelo, det.plantilla, codigos)
    return {
        "plantilla": det.plantilla,
        "sn": r.sn,
        "modelo": r.modelo,
        "sn_candidatos": r.sn_candidatos,
        "modelo_candidatos": r.modelo_candidatos,
        "lineas": r.lineas,
        "codigos": codigos,
        "texto": texto,
    }


class Registro(BaseModel):
    tipo: str = Field(pattern="^(entrada|salida)$")
    fecha: date
    sn: str = Field(default="", max_length=200)
    modelo: str = Field(default="", max_length=300)
    cantidad: str = Field(default="", max_length=20)
    observaciones: str = Field(default="", max_length=500)
    # Lo que se leyó de la foto, para aprender la etiqueta
    lineas: list[str] = Field(default_factory=list, max_length=300)
    codigos: list[str] = Field(default_factory=list, max_length=20)


@app.post("/api/registrar", dependencies=[Depends(comprobar_pin)])
async def registrar(reg: Registro):
    if not reg.sn.strip() and not reg.modelo.strip():
        raise HTTPException(400, "Indica al menos el S/N o el modelo")
    mov = Movimiento(
        tipo=reg.tipo,
        fecha=reg.fecha,
        sn=reg.sn.strip(),
        modelo=reg.modelo.strip(),
        cantidad=reg.cantidad.strip(),
        observaciones=reg.observaciones.strip(),
    )
    try:
        info = await run_in_threadpool(get_excel().registrar, mov)
    except ExcelError as exc:
        raise HTTPException(502, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        log.exception("Error escribiendo en el Excel")
        raise HTTPException(500, f"Error inesperado al escribir en el Excel: {exc}") from exc
    log.info("Registrado %s S/N=%r modelo=%r -> %s", reg.tipo, reg.sn, reg.modelo, info)
    aprendida = None
    if reg.lineas:
        try:
            aprendida = await run_in_threadpool(plantillas.aprender, reg.lineas, reg.codigos, reg.sn.strip(),
                                                reg.modelo.strip())
        except Exception:  # noqa: BLE001 - aprender nunca debe impedir el registro
            log.exception("No se pudo aprender la etiqueta")
    return {"ok": True, "plantilla": aprendida, **info}


@app.get("/api/plantillas", dependencies=[Depends(comprobar_pin)])
def listar_plantillas():
    return plantillas.listar()


@app.delete("/api/plantillas/{nombre}", dependencies=[Depends(comprobar_pin)])
def borrar_plantilla(nombre: str):
    if not plantillas.borrar(nombre):
        raise HTTPException(404, "No existe esa etiqueta aprendida")
    return {"ok": True}
