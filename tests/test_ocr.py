"""Pruebas de lectura con etiquetas sintéticas (requieren Tesseract instalado)."""
import io
import shutil

import pytest
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from app import ocr
from app.parser import extraer

pytestmark = pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract no instalado")

FUENTE = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def _fuente(tam):
    try:
        return ImageFont.truetype(FUENTE, tam)
    except OSError:
        pytest.skip("Fuente DejaVu no disponible")


def etiqueta(lineas, angulo=0.0, giro=0, escala=1.0, codigo=None):
    img = Image.new("RGB", (1400, 800), "white")
    d = ImageDraw.Draw(img)
    d.rectangle([10, 10, 1390, 790], outline="black", width=4)
    y = 40
    for texto in lineas:
        d.text((40, y), texto, font=_fuente(46), fill="black")
        y += 80
    if codigo:
        barcode = pytest.importorskip("barcode")
        from barcode.writer import ImageWriter
        bc = barcode.get("code128", codigo, writer=ImageWriter()).render({"module_height": 15, "font_size": 0})
        img.paste(bc.resize((700, int(bc.height * 700 / bc.width))), (40, y + 10))
    img = img.rotate(angulo, expand=True, fillcolor="#ccc").filter(ImageFilter.GaussianBlur(1))
    fondo = Image.new("RGB", (img.width + 300, img.height + 300), (90, 100, 110))
    fondo.paste(img, (150, 150))
    if giro:
        fondo = fondo.rotate(giro, expand=True)
    if escala != 1:
        fondo = fondo.resize((int(fondo.width * escala), int(fondo.height * escala)))
    buf = io.BytesIO()
    fondo.save(buf, "JPEG", quality=75)
    return buf.getvalue()


L1 = ["TECNO-PUMP GmbH", "MODEL NO.: TP-3000/B", "SERIAL NO. 7731-AX-0045", "Made in Germany"]
L2 = ["Ref.: Bomba sumergible 2HP", "Nº Serie: 2025110034", "Fecha fab.: 03/2025"]


@pytest.mark.parametrize("kw", [
    dict(angulo=0), dict(angulo=-9), dict(angulo=7), dict(angulo=2, giro=90), dict(angulo=-2, giro=270),
    dict(angulo=1, giro=180),
], ids=["recta", "-9grados", "7grados", "movil-90", "movil-270", "boca-abajo"])
def test_lee_etiqueta_inglesa(kw):
    texto, codigos = ocr.analizar_imagen(etiqueta(L1, **kw))
    r = extraer(texto, codigos)
    assert r.sn == "7731-AX-0045"
    assert r.modelo == "TP-3000/B"


@pytest.mark.parametrize("kw", [dict(angulo=-3, escala=0.45), dict(angulo=12)], ids=["baja-resolucion", "12grados"])
def test_lee_etiqueta_espanola(kw):
    texto, codigos = ocr.analizar_imagen(etiqueta(L2, **kw))
    r = extraer(texto, codigos)
    assert r.sn == "2025110034"
    assert r.modelo == "Bomba sumergible 2HP"


def test_codigo_de_barras_corrige_ocr():
    pytest.importorskip("pyzbar")
    # En el texto pone la letra O, el código de barras tiene el número 0 (el dato bueno)
    texto, codigos = ocr.analizar_imagen(etiqueta(["Modelo: CX-450", "S/N: CX45O-0021987"], angulo=4,
                                                  codigo="CX450-0021987"))
    assert "CX450-0021987" in codigos
    r = extraer(texto, codigos)
    assert r.sn == "CX450-0021987"
    assert r.modelo == "CX-450"  # el código de barras no debe confundir la orientación
