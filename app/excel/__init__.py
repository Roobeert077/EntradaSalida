"""Selección del destino de escritura (OneDrive/SharePoint o fichero local)."""
from __future__ import annotations

from functools import lru_cache

from ..config import settings
from .base import ExcelError, Movimiento

__all__ = ["ExcelError", "Movimiento", "get_excel"]


@lru_cache(maxsize=1)
def get_excel():
    if settings.backend == "local":
        from .local import LocalExcel
        return LocalExcel(settings)
    if settings.backend == "graph":
        from .graph import GraphExcel
        return GraphExcel(settings)
    raise ExcelError(f"EXCEL_BACKEND desconocido: {settings.backend!r} (usa 'graph' o 'local')")
