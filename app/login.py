"""Inicio de sesión de Microsoft para el modo GRAPH_AUTH=device.

Uso:  python -m app.login
"""
from .config import settings
from .excel.base import ExcelError
from .excel.graph import Autenticacion


def main() -> None:
    if settings.graph_auth == "app":
        print("GRAPH_AUTH=app no necesita login (usa el secreto de la aplicación).")
        return
    try:
        Autenticacion(settings).login_interactivo()
    except ExcelError as exc:
        raise SystemExit(f"Error: {exc}")


if __name__ == "__main__":
    main()
