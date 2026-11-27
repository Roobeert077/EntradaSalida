from app.parser import extraer
from app.plantillas import Plantillas, forma


def lineas(texto):
    return [l.strip() for l in texto.strip().splitlines() if l.strip()]


BRAUN_1 = lineas("""
BRAUNTEC Maschinenbau
Typ BX-77 Pro
Fabr.-Nr. 99A-11234
230V~ 50Hz IP54
Baujahr 2024
""")
BRAUN_2 = lineas("""
BRAUNTEC Maschinenbau
Typ BX-90
Fabr.-Nr. 12B-00077
400V~ 50Hz IP54
Baujahr 2025
""")
OTRO = lineas("""
Hidráulica Levante S.A.
Bomba centrífuga
Lote 5566
""")


def test_forma():
    assert forma("CX450-0021987") == "AA999-9999999"


def test_aprende_etiqueta_desconocida(tmp_path):
    # El lector genérico no entiende "Typ" ni "Fabr.-Nr."
    assert extraer("\n".join(BRAUN_2)).sn == ""
    p = Plantillas(tmp_path / "p.json")
    assert p.detectar(BRAUN_2, []).plantilla == ""
    # Primera vez: el usuario corrige a mano y guarda
    assert p.aprender(BRAUN_1, [], "99A-11234", "BX-77 Pro") == "BRAUNTEC Maschinenbau"
    # Segunda etiqueta del mismo fabricante, con otros datos: se lee sola
    d = p.detectar(BRAUN_2, [])
    assert (d.plantilla, d.sn, d.modelo) == ("BRAUNTEC Maschinenbau", "12B-00077", "BX-90")
    # Se guarda en disco y se recupera al reiniciar
    d = Plantillas(tmp_path / "p.json").detectar(BRAUN_2, [])
    assert d.sn == "12B-00077"


def test_tolera_errores_de_ocr(tmp_path):
    p = Plantillas(tmp_path / "p.json")
    p.aprender(BRAUN_1, [], "99A-11234", "BX-77 Pro")
    ruidosa = ["BRAUNTEC Maschlnenbau", "Typ BX-90", "Fabr-Nr. 12B-00077", "400V~ 50Hz IP54", "Baujahr 2025"]
    d = p.detectar(ruidosa, [])
    assert d.sn == "12B-00077" and d.modelo == "BX-90"


def test_no_confunde_fabricantes(tmp_path):
    p = Plantillas(tmp_path / "p.json")
    p.aprender(BRAUN_1, [], "99A-11234", "BX-77 Pro")
    assert p.detectar(OTRO, []).plantilla == ""


def test_valor_en_linea_siguiente_y_acentos(tmp_path):
    p = Plantillas(tmp_path / "p.json")
    p.aprender(["ÉLECTRO SUD", "Numéro série", "ES-4471", "Désignation: Pompe 3", "Fabriqué en France"],
               [], "ES-4471", "Pompe 3")
    d = p.detectar(["ÉLECTRO SUD", "Numéro série", "ES-9902", "Désignation: Ventilateur 12", "Fabriqué en France"], [])
    assert d.sn == "ES-9902"
    assert d.modelo == "Ventilateur 12"


def test_sn_en_codigo_de_barras(tmp_path):
    p = Plantillas(tmp_path / "p.json")
    base = ["LOGIMAT SYSTEMS", "Lagertechnik GmbH", "Made in EU"]
    p.aprender(base + ["Model LM-20"], ["LM7781234"], "LM7781234", "LM-20")
    d = p.detectar(base + ["Model LM-30"], ["LM7790001"])
    assert d.sn == "LM7790001"


def test_reaprende_y_olvida(tmp_path):
    p = Plantillas(tmp_path / "p.json")
    p.aprender(BRAUN_1, [], "99A-11234", "BX-77 Pro")
    p.aprender(BRAUN_2, [], "12B-00077", "BX-90")
    assert [x["usos"] for x in p.listar()] == [2]
    assert p.borrar("BRAUNTEC Maschinenbau")
    assert p.listar() == []


def test_no_aprende_sin_texto_fijo(tmp_path):
    p = Plantillas(tmp_path / "p.json")
    assert p.aprender(["99A-11234"], [], "99A-11234", "") is None
