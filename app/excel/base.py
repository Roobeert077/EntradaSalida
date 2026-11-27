"""Lógica común: emparejar los encabezados del Excel con los campos de la app."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date

CAMPOS = ("fecha", "tipo", "sn", "modelo", "cantidad", "observaciones")

# Palabras que identifican cada columna (ya normalizadas: minúsculas y sin acentos).
# El orden importa: se comprueba primero "sn" para que "Nº de serie" no caiga en otro campo.
SINONIMOS: dict[str, tuple[str, ...]] = {
    "sn": ("s/n", "sn", "n/s", "serie", "serial", "numero de serie", "nº serie"),
    "fecha": ("fecha", "date", "dia"),
    "tipo": ("tipo", "movimiento", "entrada/salida", "e/s", "operacion", "accion"),
    "modelo": ("modelo", "producto", "nombre", "articulo", "material", "descripcion", "model", "equipo"),
    "cantidad": ("cantidad", "uds", "unidades", "qty"),
    "observaciones": ("observaciones", "notas", "comentarios", "obs"),
}


def normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", texto.lower()).strip()


def _palabras(texto: str) -> set[str]:
    return set(re.split(r"[^a-z0-9/]+", texto)) | {texto}


def campo_de_encabezado(header: str, forzados: dict[str, str] | None = None) -> str | None:
    h = normalizar(header)
    if not h:
        return None
    for campo, nombre in (forzados or {}).items():
        if normalizar(nombre) == h:
            return campo
    palabras = _palabras(h)
    for campo, sinonimos in SINONIMOS.items():
        for s in sinonimos:
            s = normalizar(s)
            if (" " in s and s in h) or s in palabras:
                return campo
    return None


@dataclass
class Movimiento:
    tipo: str  # "entrada" | "salida"
    fecha: date
    sn: str
    modelo: str
    cantidad: str = ""
    observaciones: str = ""


def construir_fila(headers: list[str], mov: Movimiento, *, texto_tipo: str, fecha_valor,
                   forzados: dict[str, str] | None = None, orden_defecto: list[str] | None = None) -> list:
    """Devuelve la lista de valores en el orden de las columnas del Excel."""
    valores = {
        "fecha": fecha_valor,
        "tipo": texto_tipo,
        "sn": mov.sn,
        "modelo": mov.modelo,
        "cantidad": mov.cantidad,
        "observaciones": mov.observaciones,
    }
    campos = [campo_de_encabezado(h, forzados) for h in headers]
    if not any(campos):
        # Sin encabezados reconocibles: usar el orden configurado
        orden = orden_defecto or ["fecha", "tipo", "sn", "modelo"]
        n = max(len(headers), len(orden))
        return [valores.get(orden[i], "") if i < len(orden) else "" for i in range(n)]
    usados: set[str] = set()
    fila = []
    for c in campos:
        if c and c not in usados:
            usados.add(c)
            fila.append(valores[c])
        else:
            fila.append("")
    return fila


class ExcelError(Exception):
    """Error legible para mostrar al usuario."""
