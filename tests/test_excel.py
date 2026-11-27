from datetime import date, datetime

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.table import Table

from app.config import Settings
from app.excel.base import Movimiento, campo_de_encabezado, construir_fila
from app.excel.local import LocalExcel


@pytest.mark.parametrize("header,campo", [
    ("Fecha", "fecha"), ("FECHA ENTRADA", "fecha"), ("S/N", "sn"), ("Nº de serie", "sn"),
    ("Número de Serie", "sn"), ("Modelo/Nombre del producto", "modelo"), ("Producto", "modelo"),
    ("Entrada/Salida", "tipo"), ("Tipo", "tipo"), ("Observaciones", "observaciones"),
    ("Cantidad", "cantidad"), ("Proveedor", None), ("", None),
])
def test_campo_de_encabezado(header, campo):
    assert campo_de_encabezado(header) == campo


MOV = Movimiento(tipo="salida", fecha=date(2026, 11, 27), sn="ABC123", modelo="Taladro X")


def test_construir_fila_por_encabezados():
    fila = construir_fila(["S/N", "Proveedor", "Fecha", "Modelo"], MOV, texto_tipo="Salida", fecha_valor="27/11/2026")
    assert fila == ["ABC123", "", "27/11/2026", "Taladro X"]


def test_construir_fila_forzada_y_por_orden():
    fila = construir_fila(["Código", "Equipo"], MOV, texto_tipo="Salida", fecha_valor="f",
                          forzados={"sn": "Código"})
    assert fila == ["ABC123", "Taladro X"]
    fila = construir_fila(["", ""], MOV, texto_tipo="Salida", fecha_valor="f", orden_defecto=["fecha", "sn", "modelo"])
    assert fila == ["f", "ABC123", "Taladro X"]


def _cfg(tmp_path, **kw):
    cfg = Settings()
    cfg.backend = "local"
    cfg.local_file = tmp_path / "libro.xlsx"
    cfg.table = cfg.sheet = cfg.table_entradas = cfg.table_salidas = cfg.sheet_entradas = cfg.sheet_salidas = ""
    cfg.field_headers = {}
    for k, v in kw.items():
        setattr(cfg, k, v)
    return cfg


def test_local_crea_y_anade(tmp_path):
    xl = LocalExcel(_cfg(tmp_path))
    assert xl.registrar(MOV)["fila"] == 2
    assert xl.registrar(Movimiento("entrada", date(2026, 1, 2), "=1+1", "M"))["fila"] == 3
    ws = load_workbook(tmp_path / "libro.xlsx").active
    assert [c.value for c in ws[2]][:4] == [datetime(2026, 11, 27), "Salida", "ABC123", "Taladro X"]
    assert ws.cell(3, 3).value == "=1+1" and ws.cell(3, 3).data_type == "s"


def test_local_tabla_y_hojas_por_tipo(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Salidas"
    ws.append(["Fecha", "Nº Serie", "Producto"])
    ws.append(["x", "y", "z"])
    ws.add_table(Table(displayName="TablaSalidas", ref="A1:C2"))
    wb.create_sheet("Entradas").append(["Fecha", "S/N", "Modelo"])
    wb.save(tmp_path / "libro.xlsx")

    xl = LocalExcel(_cfg(tmp_path, table_salidas="TablaSalidas", sheet_entradas="Entradas"))
    xl.registrar(MOV)
    xl.registrar(Movimiento("entrada", date(2026, 1, 2), "E1", "ME"))
    wb = load_workbook(tmp_path / "libro.xlsx")
    assert wb["Salidas"].tables["TablaSalidas"].ref == "A1:C3"
    assert [c.value for c in wb["Salidas"][3]][1:] == ["ABC123", "Taladro X"]
    assert [c.value for c in wb["Entradas"][2]][1:] == ["E1", "ME"]
