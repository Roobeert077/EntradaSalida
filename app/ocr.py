"""Lectura de la etiqueta: preprocesado de imagen, OCR (Tesseract) y códigos de barras."""
from __future__ import annotations

import io
import logging
import re
from functools import lru_cache

import numpy as np
from PIL import Image, ImageFilter, ImageOps

import pytesseract

from .config import settings

log = logging.getLogger(__name__)

try:  # pyzbar necesita la librería del sistema libzbar
    from pyzbar import pyzbar
except Exception:  # pragma: no cover - depende del sistema
    pyzbar = None
    log.warning("pyzbar/libzbar no disponible: no se leerán códigos de barras")

if settings.tesseract_cmd:
    pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd

MAX_SIDE = 2400


@lru_cache(maxsize=1)
def _lang() -> str:
    if settings.ocr_lang:
        return settings.ocr_lang
    try:
        disponibles = set(pytesseract.get_languages(config=""))
    except Exception:
        return "eng"
    langs = [l for l in ("spa", "eng") if l in disponibles]
    return "+".join(langs) or "eng"


def _cargar(data: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img)
    img = img.convert("L")
    w, h = img.size
    lado = max(w, h)
    escala = 1.0
    if lado > MAX_SIDE:  # reducir fotos enormes (más rápido)
        escala = MAX_SIDE / lado
    elif lado < 1200:  # ampliar fotos pequeñas (Tesseract lee mejor letra grande)
        escala = min(2.5, 1600 / lado)
    if escala != 1.0:
        img = img.resize((int(w * escala), int(h * escala)), Image.LANCZOS)
    return img


def umbral_adaptativo(img: Image.Image, radio: int | None = None, c: int = 12) -> Image.Image:
    """Tinta = píxeles claramente más oscuros que su entorno. Resiste sombras y fondos grises."""
    radio = radio or max(8, min(img.size) // 40)
    a = np.asarray(img, dtype=np.int16)
    fondo = np.asarray(img.filter(ImageFilter.BoxBlur(radio)), dtype=np.int16)
    return Image.fromarray(np.where(a < fondo - c, 0, 255).astype(np.uint8))


def _puntuacion_lineas(arr: np.ndarray) -> float:
    # Con el texto horizontal, las filas alternan entre "mucha tinta" y "nada": varianza alta
    perfil = arr.sum(axis=1)
    return float(np.var(np.diff(perfil)))


def _quitar_tramos_largos(tinta: np.ndarray, fraccion: float = 0.12) -> np.ndarray:
    """Borra tramos horizontales de tinta muy largos (bordes de etiqueta, mesa, sombras).

    El texto siempre tiene huecos entre letras/palabras, así que nunca forma tramos tan largos.
    """
    limite = max(20, int(tinta.shape[1] * fraccion))
    out = tinta.copy()
    for y in range(tinta.shape[0]):
        fila = np.concatenate(([0], tinta[y].astype(np.int8), [0]))
        cambios = np.flatnonzero(np.diff(fila))
        for ini, fin in zip(cambios[::2], cambios[1::2]):
            if fin - ini > limite:
                out[y, ini:fin] = False
    return out


def enderezar(img: Image.Image, max_angulo: float = 15) -> Image.Image:
    """Corrige la inclinación buscando el ángulo en el que las líneas de texto quedan más nítidas.

    También detecta fotos hechas con el móvil girado 90º. El caso "boca abajo" (180º)
    lo resuelve después la detección de orientación de Tesseract.
    """
    peq = img.copy()
    peq.thumbnail((800, 800))
    arr = np.asarray(umbral_adaptativo(peq)) == 0
    arr = _quitar_tramos_largos(_quitar_tramos_largos(arr).T).T  # bordes horizontales y verticales
    tinta = Image.fromarray((arr * 255).astype(np.uint8))

    def score(a: float) -> float:
        rot = tinta.rotate(a, resample=Image.BILINEAR, expand=True, fillcolor=0)
        return _puntuacion_lineas(np.asarray(rot, dtype=np.float32) / 255)

    def afinar(a0: float) -> tuple[float, float]:
        mejor = max(np.arange(a0 - 1, a0 + 1.01, 0.25), key=score)
        return float(mejor), score(mejor)

    angulos = np.arange(-max_angulo, max_angulo + 0.1, 1.0)
    a_h, s_h = afinar(max(angulos, key=score))              # texto horizontal
    a_v, s_v = afinar(max(angulos + 90, key=score))         # móvil girado 90º
    fondo = int(np.median(np.asarray(img)))

    def girar(a: float) -> Image.Image:
        return img if abs(a) < 0.3 else img.rotate(a, resample=Image.BICUBIC, expand=True, fillcolor=fondo)

    if s_h >= 3 * s_v:
        return girar(a_h)
    if s_v >= 3 * s_h:
        return girar(a_v)
    # Dudoso (p.ej. códigos de barras con muchas líneas verticales): decide el OCR
    opciones = [girar(a_h), girar(a_v)]
    return max(opciones, key=_cantidad_texto)


def _cantidad_texto(img: Image.Image) -> int:
    """Nº de caracteres reconocidos con buena confianza (rápido, sobre una imagen reducida)."""
    peq = img.copy()
    peq.thumbnail((1400, 1400))
    try:
        d = pytesseract.image_to_data(peq, lang=_lang(), config="--oem 1 --psm 11",
                                      output_type=pytesseract.Output.DICT)
    except pytesseract.TesseractError:
        return 0
    return sum(len(t.strip()) for t, c in zip(d["text"], d["conf"]) if float(c) > 60 and len(t.strip()) >= 2)


def _rotar_si_hace_falta(img: Image.Image) -> Image.Image:
    """Usa la detección de orientación de Tesseract (foto girada 90/180/270º)."""
    try:
        osd = pytesseract.image_to_osd(img, config="--psm 0 -c min_characters_to_try=10")
        m = re.search(r"Rotate:\s+(\d+)", osd)
        conf = re.search(r"Orientation confidence:\s+([\d.]+)", osd)
        if m and int(m.group(1)) and (not conf or float(conf.group(1)) > 1.5):
            return img.rotate(-int(m.group(1)), expand=True, fillcolor=255)
    except Exception:
        pass
    return img


def leer_codigos(img: Image.Image) -> list[str]:
    if pyzbar is None:
        return []
    codigos: list[str] = []
    for variante in (img, ImageOps.autocontrast(img), img.resize((img.width // 2, img.height // 2))):
        try:
            for c in pyzbar.decode(variante):
                valor = c.data.decode("utf-8", errors="replace").strip()
                if valor and valor not in codigos:
                    codigos.append(valor)
        except Exception as exc:  # pragma: no cover
            log.debug("Error leyendo códigos: %s", exc)
        if codigos:
            break
    return codigos


def leer_texto(img: Image.Image) -> str:
    lang = _lang()
    mejorada = ImageOps.autocontrast(img, cutoff=1).filter(ImageFilter.SHARPEN)
    textos = []
    # psm 6: bloque de texto uniforme / psm 11: texto disperso (típico en etiquetas)
    for variante, psm in ((mejorada, 6), (mejorada, 11), (umbral_adaptativo(mejorada), 11)):
        try:
            textos.append(pytesseract.image_to_string(variante, lang=lang, config=f"--oem 1 --psm {psm}"))
        except pytesseract.TesseractError as exc:
            log.warning("Tesseract psm %s falló: %s", psm, exc)
    # Unir sin repetir líneas
    vistas: dict[str, None] = {}
    for t in textos:
        for ln in t.splitlines():
            ln = ln.strip()
            if ln and ln not in vistas:
                vistas[ln] = None
    return "\n".join(vistas)


def analizar_imagen(data: bytes) -> tuple[str, list[str]]:
    img = _cargar(data)
    codigos = leer_codigos(img)
    img = _rotar_si_hace_falta(enderezar(img))
    if not codigos:
        codigos = leer_codigos(img)
    return leer_texto(img), codigos
