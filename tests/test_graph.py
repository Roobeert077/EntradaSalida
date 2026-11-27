from datetime import date

import pytest

from app.config import Settings
from app.excel import graph as g
from app.excel.base import Movimiento


class FakeGraph(g.GraphExcel):
    """GraphExcel con las llamadas HTTP simuladas."""

    def __init__(self, cfg, respuestas):
        self.cfg = cfg
        self._base = "BASE"
        self.respuestas = respuestas
        self.llamadas = []

    def _req(self, metodo, url, **kw):
        self.llamadas.append((metodo, url, kw.get("json")))
        for (m, prefijo), resp in self.respuestas.items():
            if m == metodo and url.startswith(prefijo):
                return resp
        return {}


def _cfg(**kw):
    cfg = Settings()
    cfg.table = cfg.sheet = cfg.table_entradas = cfg.table_salidas = cfg.sheet_entradas = cfg.sheet_salidas = ""
    cfg.field_headers = {}
    cfg.header_row = 1
    for k, v in kw.items():
        setattr(cfg, k, v)
    return cfg


MOV = Movimiento(tipo="entrada", fecha=date(2026, 11, 27), sn="000123", modelo="Router RX")


def test_tabla():
    fx = FakeGraph(_cfg(table="Movimientos"), {
        ("GET", "/tables/Movimientos/headerRowRange"): {"values": [["Fecha", "Entrada/Salida", "S/N", "Modelo"]]},
    })
    fx.registrar(MOV)
    metodo, url, body = fx.llamadas[-1]
    assert (metodo, url) == ("POST", "/tables/Movimientos/rows")
    assert body == {"values": [["27/11/2026", "Entrada", "'000123", "Router RX"]]}


def test_hoja_siguiente_fila():
    fx = FakeGraph(_cfg(sheet="Hoja 1"), {
        ("GET", "/worksheets/Hoja%201/usedRange"): {
            "address": "'Hoja 1'!A1:D25",
            "values": [["Fecha", "S/N", "Modelo", "Tipo"]] + [["a", "b", "c", "d"]] * 24,
        },
    })
    assert fx.registrar(MOV) == {"hoja": "Hoja 1", "fila": 26}
    metodo, url, body = fx.llamadas[-1]
    assert metodo == "PATCH" and url == "/worksheets/Hoja%201/range(address='A26:D26')"
    assert body["values"][0] == ["27/11/2026", "'000123", "Router RX", "Entrada"]


def test_hoja_vacia_usa_orden_por_defecto():
    fx = FakeGraph(_cfg(sheet="H"), {("GET", "/worksheets/H/usedRange"): {"address": "H!A1", "values": [[""]]}})
    assert fx.registrar(MOV)["fila"] == 2


def test_share_id():
    assert g._share_id("https://onedrive.live.com/redir?resid=1231244193912!12") == \
        "u!aHR0cHM6Ly9vbmVkcml2ZS5saXZlLmNvbS9yZWRpcj9yZXNpZD0xMjMxMjQ0MTkzOTEyITEy"


@pytest.mark.parametrize("v,esperado", [("ABC", "ABC"), ("00123", "'00123"), ("=SUMA(1)", "'=SUMA(1)"), ("", "")])
def test_como_texto(v, esperado):
    assert g._como_texto(v) == esperado
