"""Escritura en un fichero .xlsx local (para pruebas o si el Excel está en una carpeta de red)."""
from __future__ import annotations

import threading
from datetime import datetime

from openpyxl import Workbook, load_workbook
from openpyxl.utils import get_column_letter, range_boundaries

from ..config import Settings
from .base import ExcelError, Movimiento, construir_fila

_lock = threading.Lock()


class LocalExcel:
    def __init__(self, cfg: Settings):
        self.cfg = cfg
        self.path = cfg.local_file

    def _crear_si_no_existe(self) -> None:
        if self.path.exists():
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        wb = Workbook()
        ws = wb.active
        ws.title = self.cfg.sheet or "Movimientos"
        ws.append(["Fecha", "Tipo", "S/N", "Modelo / Producto", "Observaciones"])
        for col, ancho in zip("ABCDE", (12, 10, 24, 36, 30)):
            ws.column_dimensions[col].width = ancho
        wb.save(self.path)

    def _hoja_y_tabla(self, wb, tipo: str):
        tabla_nombre, hoja_nombre = self.cfg.destino(tipo)
        if tabla_nombre:
            for ws in wb.worksheets:
                if tabla_nombre in ws.tables:
                    return ws, ws.tables[tabla_nombre]
            raise ExcelError(f"No se encuentra la tabla '{tabla_nombre}' en {self.path.name}")
        if hoja_nombre:
            if hoja_nombre not in wb.sheetnames:
                raise ExcelError(f"No se encuentra la hoja '{hoja_nombre}' en {self.path.name}")
            return wb[hoja_nombre], None
        return wb.worksheets[0], None

    def encabezados(self, tipo: str = "entrada") -> list[str]:
        self._crear_si_no_existe()
        wb = load_workbook(self.path, read_only=False)
        ws, tabla = self._hoja_y_tabla(wb, tipo)
        if tabla is not None:
            min_col, min_row, max_col, _ = range_boundaries(tabla.ref)
            return [str(ws.cell(min_row, c).value or "") for c in range(min_col, max_col + 1)]
        fila = self.cfg.header_row
        return [str(c.value or "") for c in ws[fila]] if ws.max_row >= fila else []

    def registrar(self, mov: Movimiento) -> dict:
        with _lock:
            self._crear_si_no_existe()
            try:
                wb = load_workbook(self.path)
            except PermissionError as exc:
                raise ExcelError("El Excel está bloqueado (¿abierto en otro programa?)") from exc
            ws, tabla = self._hoja_y_tabla(wb, mov.tipo)
            fecha = datetime(mov.fecha.year, mov.fecha.month, mov.fecha.day)
            texto_tipo = self.cfg.tipo_entrada if mov.tipo == "entrada" else self.cfg.tipo_salida

            if tabla is not None:
                min_col, min_row, max_col, max_row = range_boundaries(tabla.ref)
                headers = [str(ws.cell(min_row, c).value or "") for c in range(min_col, max_col + 1)]
                fila_n = max_row + 1
            else:
                min_col = 1
                hr = self.cfg.header_row
                headers = [str(c.value or "") for c in ws[hr]] if ws.max_row >= hr else []
                # Primera fila vacía después de los datos
                fila_n = ws.max_row + 1
                while fila_n > hr + 1 and all(ws.cell(fila_n - 1, c).value in (None, "") for c in range(1, max(len(headers), 1) + 1)):
                    fila_n -= 1

            valores = construir_fila(headers, mov, texto_tipo=texto_tipo, fecha_valor=fecha,
                                     forzados=self.cfg.field_headers, orden_defecto=self.cfg.column_order)
            for i, v in enumerate(valores):
                celda = ws.cell(fila_n, min_col + i, v if v != "" else None)
                if isinstance(v, datetime):
                    celda.number_format = "DD/MM/YYYY"
                elif isinstance(v, str) and v:
                    celda.data_type = "s"  # siempre texto (nunca fórmula)
            if tabla is not None:
                tabla.ref = f"{get_column_letter(min_col)}{min_row}:{get_column_letter(max_col)}{fila_n}"
                if tabla.autoFilter is not None:
                    tabla.autoFilter.ref = tabla.ref
            try:
                wb.save(self.path)
            except PermissionError as exc:
                raise ExcelError("No se pudo guardar: el Excel está abierto en otro programa") from exc
            return {"fila": fila_n, "hoja": ws.title}
