"""Escritura en un Excel de OneDrive / SharePoint mediante Microsoft Graph."""
from __future__ import annotations

import base64
import logging
import re
import threading
from urllib.parse import quote

import msal
import requests

from ..config import Settings
from .base import ExcelError, Movimiento, construir_fila

log = logging.getLogger(__name__)

GRAPH = "https://graph.microsoft.com/v1.0"
SCOPES_DELEGADOS = ["Files.ReadWrite.All", "Sites.ReadWrite.All"]
_lock = threading.Lock()


def _share_id(url: str) -> str:
    """Convierte un enlace de compartir de OneDrive/SharePoint en el id que entiende Graph."""
    b64 = base64.urlsafe_b64encode(url.encode()).decode().rstrip("=")
    return "u!" + b64


def _col_a_num(col: str) -> int:
    n = 0
    for ch in col.upper():
        n = n * 26 + (ord(ch) - 64)
    return n


def _num_a_col(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _como_texto(valor):
    """Fuerza texto en Excel: evita fórmulas y que un S/N como 000123 pase a ser el número 123."""
    if isinstance(valor, str) and valor and (valor[0] in "=+-@'" or re.fullmatch(r"[\d.,eE+\-/ ]+", valor)):
        return "'" + valor
    return valor


class Autenticacion:
    def __init__(self, cfg: Settings):
        self.cfg = cfg
        if not cfg.client_id:
            raise ExcelError("Falta GRAPH_CLIENT_ID en la configuración (.env)")
        if cfg.graph_auth == "app":
            if not (cfg.tenant_id and cfg.client_secret):
                raise ExcelError("Modo 'app': faltan GRAPH_TENANT_ID y/o GRAPH_CLIENT_SECRET")
            self.app = msal.ConfidentialClientApplication(
                cfg.client_id,
                authority=f"https://login.microsoftonline.com/{cfg.tenant_id}",
                client_credential=cfg.client_secret,
            )
        else:
            self.cache = msal.SerializableTokenCache()
            if cfg.token_cache.exists():
                self.cache.deserialize(cfg.token_cache.read_text())
            tenant = cfg.tenant_id or "common"
            self.app = msal.PublicClientApplication(
                cfg.client_id, authority=f"https://login.microsoftonline.com/{tenant}", token_cache=self.cache
            )

    def _guardar_cache(self) -> None:
        if self.cfg.graph_auth != "app" and self.cache.has_state_changed:
            self.cfg.token_cache.write_text(self.cache.serialize())

    def token(self) -> str:
        if self.cfg.graph_auth == "app":
            r = self.app.acquire_token_for_client(scopes=["https://graph.microsoft.com/.default"])
        else:
            cuentas = self.app.get_accounts()
            r = self.app.acquire_token_silent(SCOPES_DELEGADOS, account=cuentas[0]) if cuentas else None
            if not r:
                raise ExcelError("No hay sesión de Microsoft iniciada. Ejecuta: python -m app.login")
            self._guardar_cache()
        if "access_token" not in r:
            raise ExcelError(f"Error de autenticación con Microsoft: {r.get('error_description') or r.get('error')}")
        return r["access_token"]

    def login_interactivo(self) -> None:
        """Inicio de sesión con código (solo modo 'device')."""
        flow = self.app.initiate_device_flow(scopes=SCOPES_DELEGADOS)
        if "user_code" not in flow:
            raise ExcelError(f"No se pudo iniciar el login: {flow.get('error_description')}")
        print(flow["message"], flush=True)
        r = self.app.acquire_token_by_device_flow(flow)
        if "access_token" not in r:
            raise ExcelError(f"Login fallido: {r.get('error_description')}")
        self._guardar_cache()
        print("Sesión iniciada correctamente. Ya puedes arrancar la app.")


class GraphExcel:
    def __init__(self, cfg: Settings):
        self.cfg = cfg
        self.auth = Autenticacion(cfg)
        self._base: str | None = None
        self.s = requests.Session()

    # ---------- HTTP ----------
    def _req(self, metodo: str, url: str, **kw) -> dict:
        headers = {"Authorization": f"Bearer {self.auth.token()}"}
        r = self.s.request(metodo, url if url.startswith("http") else self.base + url, headers=headers, timeout=30, **kw)
        if r.status_code >= 400:
            try:
                err = r.json().get("error", {})
                msg = f"{err.get('code')}: {err.get('message')}"
            except ValueError:
                msg = r.text[:300]
            if r.status_code == 404:
                msg = f"No encontrado ({msg}). Revisa la ruta/enlace del Excel y el nombre de la hoja o tabla."
            elif r.status_code in (401, 403):
                msg = f"Sin permiso para acceder al Excel ({msg}). Revisa los permisos de la app en Azure."
            elif r.status_code == 423:
                msg = "El Excel está bloqueado por otro usuario/programa. Inténtalo en unos segundos."
            raise ExcelError(msg)
        return r.json() if r.content else {}

    @property
    def base(self) -> str:
        """URL base del workbook: .../drives/{drive}/items/{item}/workbook"""
        if self._base:
            return self._base
        c = self.cfg
        if c.share_url:
            item = self._req("GET", f"{GRAPH}/shares/{_share_id(c.share_url)}/driveItem")
        elif c.file_path:
            ruta = quote(c.file_path.strip("/"))
            if c.drive_id:
                drive = f"{GRAPH}/drives/{c.drive_id}"
            elif c.site_id:
                drive = f"{GRAPH}/sites/{c.site_id}/drive"
            elif c.drive_user:
                drive = f"{GRAPH}/users/{quote(c.drive_user)}/drive"
            elif c.graph_auth != "app":
                drive = f"{GRAPH}/me/drive"
            else:
                raise ExcelError("Indica GRAPH_DRIVE_USER, GRAPH_SITE_ID o GRAPH_DRIVE_ID junto a GRAPH_FILE_PATH")
            item = self._req("GET", f"{drive}/root:/{ruta}")
        else:
            raise ExcelError("Configura GRAPH_SHARE_URL (enlace al Excel) o GRAPH_FILE_PATH")
        drive_id = item["parentReference"]["driveId"]
        self._base = f"{GRAPH}/drives/{drive_id}/items/{item['id']}/workbook"
        log.info("Excel localizado: %s", item.get("name"))
        return self._base

    # ---------- Lectura de estructura ----------
    def _hoja_por_defecto(self) -> str:
        hojas = self._req("GET", "/worksheets?$select=name,position").get("value", [])
        if not hojas:
            raise ExcelError("El libro no tiene hojas")
        return sorted(hojas, key=lambda h: h.get("position", 0))[0]["name"]

    def _encabezados_tabla(self, tabla: str) -> list[str]:
        r = self._req("GET", f"/tables/{quote(tabla, safe='')}/headerRowRange?$select=values")
        return [str(v) for v in r["values"][0]]

    def _rango_usado(self, hoja: str) -> dict:
        return self._req("GET", f"/worksheets/{quote(hoja, safe='')}/usedRange(valuesOnly=true)?$select=address,values,rowCount")

    def encabezados(self, tipo: str = "entrada") -> list[str]:
        tabla, hoja = self.cfg.destino(tipo)
        if tabla:
            return self._encabezados_tabla(tabla)
        hoja = hoja or self._hoja_por_defecto()
        usado = self._rango_usado(hoja)
        idx = self.cfg.header_row - self._fila_inicio(usado["address"])
        vals = usado.get("values") or []
        return [str(v) for v in vals[idx]] if 0 <= idx < len(vals) else []

    @staticmethod
    def _fila_inicio(address: str) -> int:
        m = re.search(r"!\$?([A-Z]+)\$?(\d+)", address)
        return int(m.group(2)) if m else 1

    # ---------- Escritura ----------
    def registrar(self, mov: Movimiento) -> dict:
        c = self.cfg
        texto_tipo = c.tipo_entrada if mov.tipo == "entrada" else c.tipo_salida
        fecha_txt = mov.fecha.strftime(c.date_format)
        mov = Movimiento(tipo=mov.tipo, fecha=mov.fecha, sn=_como_texto(mov.sn), modelo=_como_texto(mov.modelo),
                         cantidad=mov.cantidad, observaciones=_como_texto(mov.observaciones))
        tabla, hoja = c.destino(mov.tipo)
        with _lock:
            if tabla:
                headers = self._encabezados_tabla(tabla)
                fila = construir_fila(headers, mov, texto_tipo=texto_tipo, fecha_valor=fecha_txt,
                                      forzados=c.field_headers, orden_defecto=c.column_order)
                self._req("POST", f"/tables/{quote(tabla, safe='')}/rows", json={"values": [fila]})
                return {"tabla": tabla}

            hoja = hoja or self._hoja_por_defecto()
            usado = self._rango_usado(hoja)
            m = re.search(r"!\$?([A-Z]+)\$?(\d+)(?::\$?([A-Z]+)\$?(\d+))?", usado.get("address", ""))
            vals = usado.get("values") or []
            if m and any(any(str(v).strip() for v in fila) for fila in vals):
                col_ini, fila_ini = m.group(1), int(m.group(2))
                fila_fin = int(m.group(4) or m.group(2))
            else:
                col_ini, fila_ini, fila_fin = "A", 1, 0
            idx = c.header_row - fila_ini
            headers = [str(v) for v in vals[idx]] if 0 <= idx < len(vals) else []
            fila = construir_fila(headers, mov, texto_tipo=texto_tipo, fecha_valor=fecha_txt,
                                  forzados=c.field_headers, orden_defecto=c.column_order)
            destino = max(fila_fin + 1, c.header_row + 1)
            col_fin = _num_a_col(_col_a_num(col_ini) + len(fila) - 1)
            direccion = f"{col_ini}{destino}:{col_fin}{destino}"
            self._req("PATCH", f"/worksheets/{quote(hoja, safe='')}/range(address='{direccion}')",
                      json={"values": [fila]})
            return {"hoja": hoja, "fila": destino}
