"""Configuración leída de variables de entorno (o del fichero .env)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _parse_map(raw: str) -> dict[str, str]:
    """'sn=Nº Serie;modelo=Equipo' -> {'sn': 'Nº Serie', 'modelo': 'Equipo'}"""
    result: dict[str, str] = {}
    for part in raw.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            if k.strip() and v.strip():
                result[k.strip().lower()] = v.strip()
    return result


@dataclass
class Settings:
    # "graph" = Excel en OneDrive/SharePoint, "local" = fichero .xlsx en disco (pruebas)
    backend: str = field(default_factory=lambda: _env("EXCEL_BACKEND", "graph").lower())

    # --- Microsoft Graph ---
    # "app"    = credenciales de aplicación (OneDrive for Business / SharePoint)
    # "device" = inicio de sesión de un usuario con código (OneDrive personal o sin admin)
    graph_auth: str = field(default_factory=lambda: _env("GRAPH_AUTH", "app").lower())
    tenant_id: str = field(default_factory=lambda: _env("GRAPH_TENANT_ID"))
    client_id: str = field(default_factory=lambda: _env("GRAPH_CLIENT_ID"))
    client_secret: str = field(default_factory=lambda: _env("GRAPH_CLIENT_SECRET"))
    token_cache: Path = field(
        default_factory=lambda: Path(_env("GRAPH_TOKEN_CACHE", str(BASE_DIR / ".token_cache.json")))
    )
    # Localización del Excel (una de estas opciones):
    share_url: str = field(default_factory=lambda: _env("GRAPH_SHARE_URL"))
    drive_id: str = field(default_factory=lambda: _env("GRAPH_DRIVE_ID"))
    site_id: str = field(default_factory=lambda: _env("GRAPH_SITE_ID"))
    drive_user: str = field(default_factory=lambda: _env("GRAPH_DRIVE_USER"))
    file_path: str = field(default_factory=lambda: _env("GRAPH_FILE_PATH"))

    # --- Fichero local ---
    local_file: Path = field(
        default_factory=lambda: Path(_env("LOCAL_EXCEL_FILE", str(BASE_DIR / "data" / "entradas_salidas.xlsx")))
    )

    # --- Estructura del Excel ---
    # Si se indica una tabla de Excel se usa (recomendado). Si no, se usa la hoja.
    table: str = field(default_factory=lambda: _env("EXCEL_TABLE"))
    sheet: str = field(default_factory=lambda: _env("EXCEL_SHEET"))
    # Opcional: hojas/tablas distintas para entradas y salidas
    table_entradas: str = field(default_factory=lambda: _env("EXCEL_TABLE_ENTRADAS"))
    table_salidas: str = field(default_factory=lambda: _env("EXCEL_TABLE_SALIDAS"))
    sheet_entradas: str = field(default_factory=lambda: _env("EXCEL_SHEET_ENTRADAS"))
    sheet_salidas: str = field(default_factory=lambda: _env("EXCEL_SHEET_SALIDAS"))
    # Fila donde están los encabezados (modo hoja)
    header_row: int = field(default_factory=lambda: int(_env("EXCEL_HEADER_ROW", "1") or 1))
    # Forzar qué encabezado corresponde a cada campo: "sn=Nº Serie;modelo=Equipo"
    field_headers: dict[str, str] = field(default_factory=lambda: _parse_map(_env("EXCEL_FIELD_HEADERS")))
    # Orden de columnas si el Excel no tiene encabezados reconocibles
    column_order: list[str] = field(
        default_factory=lambda: [c.strip().lower() for c in _env("EXCEL_COLUMN_ORDER", "fecha,tipo,sn,modelo").split(",") if c.strip()]
    )
    date_format: str = field(default_factory=lambda: _env("DATE_FORMAT", "%d/%m/%Y"))
    tipo_entrada: str = field(default_factory=lambda: _env("TEXTO_ENTRADA", "Entrada"))
    tipo_salida: str = field(default_factory=lambda: _env("TEXTO_SALIDA", "Salida"))

    # --- App ---
    app_pin: str = field(default_factory=lambda: _env("APP_PIN"))
    ocr_lang: str = field(default_factory=lambda: _env("OCR_LANG"))  # vacío = automático
    # Fichero donde se guardan las etiquetas aprendidas
    plantillas_file: Path = field(
        default_factory=lambda: Path(_env("PLANTILLAS_FILE", str(BASE_DIR / "data" / "plantillas.json")))
    )
    # Ruta a tesseract.exe en Windows si no está en el PATH
    tesseract_cmd: str = field(default_factory=lambda: _env("TESSERACT_CMD"))

    def destino(self, tipo: str) -> tuple[str, str]:
        """Devuelve (tabla, hoja) a usar según el tipo de movimiento."""
        if tipo == "entrada" and (self.table_entradas or self.sheet_entradas):
            return self.table_entradas, self.sheet_entradas
        if tipo == "salida" and (self.table_salidas or self.sheet_salidas):
            return self.table_salidas, self.sheet_salidas
        return self.table, self.sheet


settings = Settings()
