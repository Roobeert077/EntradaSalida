"""Extrae S/N y modelo del texto leído por OCR y de los códigos de barras."""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

# Etiquetas habituales delante del número de serie
_SN_LABEL = re.compile(
    r"""(
        \b[S5]\s*[/|\\]\s*N(?:[O0º°](?![A-Z]))?(?![A-Z])\.?   # S/N, 5/N, S|N, S/NO
      | \bS\.\s*N\.?                              # S.N.
      | \bS[I1l]N\b(?=\s*[:#.\-])                 # SIN: (OCR de S/N)
      | \bSN\b
      | \bSER(?:IAL)?\b\.?\s*(?:N[O0º°](?![A-Z])\.?|NUM(?:BER)?\b\.?|\#)?   # SERIAL, SERIAL NO, SER. NO
      | \bN[º°O0]?\.?\s*(?:DE\s+)?SERIE\b          # Nº SERIE, N DE SERIE
      | \bN[UÚ]M(?:ERO)?\.?\s*(?:DE\s+)?SERIE\b    # NUMERO DE SERIE
      | \bSERIE\b
      | \(21\)                                     # GS1 serial
    )""",
    re.IGNORECASE | re.VERBOSE,
)

# Etiquetas delante del modelo / nombre de producto, por prioridad
_MODEL_LABELS: list[tuple[int, re.Pattern[str]]] = [
    (0, re.compile(r"\bMODEL(?:O|E)?\b\.?(?:\s*(?:N[O0º°](?![A-Z])\.?|NUMBER|NAME))?", re.I)),
    (0, re.compile(r"\bMOD\b\.?", re.I)),
    (1, re.compile(r"\bP\s*/\s*N\b\.?|\bPART\s*(?:N[O0º°](?![A-Z])\.?|NUMBER\b|NUM\b)|\bPN\b", re.I)),
    (2, re.compile(r"\bREF(?:ERENCIA|ERENCE)?\b\.?|\bART(?:[IÍ]CULO)?\b\.?(?=\s*[:#])", re.I)),
    (3, re.compile(r"\bTYPE\b|\bTIPO\b", re.I)),
    (4, re.compile(r"\bPRODUCT(?:O)?\b(?:\s*(?:NAME|NOMBRE))?|\bDESCRIPCI[OÓ]N\b|\bDESCRIPTION\b|\bNOMBRE\b", re.I)),
]

_SEP = re.compile(r"^[\s:;#=.\-_|>]+")
_TOKEN = re.compile(r"[A-Z0-9][A-Z0-9\-/.]*[A-Z0-9]|[A-Z0-9]", re.I)
_GS1_SEP = "\x1d"


@dataclass
class Resultado:
    sn: str = ""
    modelo: str = ""
    sn_candidatos: list[str] = field(default_factory=list)
    modelo_candidatos: list[str] = field(default_factory=list)
    lineas: list[str] = field(default_factory=list)


def _clean_value(value: str) -> str:
    value = _SEP.sub("", value).strip()
    return value.strip(" .,:;|_-")


def _first_token(value: str) -> str:
    m = _TOKEN.search(value)
    return m.group(0).upper() if m else ""


def _looks_like_serial(token: str) -> bool:
    t = token.replace("-", "").replace("/", "").replace(".", "")
    return len(t) >= 4 and t.isalnum() and any(c.isdigit() for c in t)


def _add(lst: list[str], value: str) -> None:
    if value and value not in lst:
        lst.append(value)


def parse_gs1(data: str) -> dict[str, str]:
    """Interpreta un código GS1 (DataMatrix/GS1-128) con identificadores 01 / 21 / 240."""
    out: dict[str, str] = {}
    s = data.replace("]C1", "").replace("]d2", "").lstrip(_GS1_SEP)
    fixed = {"01": 14, "02": 14, "11": 6, "13": 6, "15": 6, "17": 6}
    variable = {"10", "21", "240", "241", "250"}
    i = 0
    while i < len(s):
        ai2, ai3 = s[i:i + 2], s[i:i + 3]
        if ai2 in fixed:
            out[ai2] = s[i + 2:i + 2 + fixed[ai2]]
            i += 2 + fixed[ai2]
        elif ai3 in variable or ai2 in variable:
            ai = ai3 if ai3 in variable else ai2
            end = s.find(_GS1_SEP, i)
            end = len(s) if end == -1 else end
            out[ai] = s[i + len(ai):end]
            i = end + 1
        else:
            break
    return out if ("01" in out or "21" in out) else {}


def extraer(texto: str, codigos: list[str] | None = None) -> Resultado:
    codigos = codigos or []
    res = Resultado()
    lineas = [ln.strip() for ln in texto.splitlines()]
    lineas = [ln for ln in lineas if ln]
    res.lineas = lineas

    # --- Número de serie a partir del texto ---
    for i, ln in enumerate(lineas):
        for m in _SN_LABEL.finditer(ln):
            resto = _clean_value(ln[m.end():])
            tok = _first_token(resto)
            if not tok and i + 1 < len(lineas):  # etiqueta al final de la línea, valor debajo
                tok = _first_token(lineas[i + 1])
            if tok and _looks_like_serial(tok):
                _add(res.sn_candidatos, tok)

    # --- Modelo a partir del texto ---
    encontrados: list[tuple[int, int, str]] = []
    for i, ln in enumerate(lineas):
        for prio, pat in _MODEL_LABELS:
            m = pat.search(ln)
            if not m:
                continue
            valor = _clean_value(ln[m.end():])
            # Cortar si en la misma línea aparece otra etiqueta (p.ej. "MODEL: X100  S/N: 123")
            corte = _SN_LABEL.search(valor)
            if corte:
                valor = _clean_value(valor[:corte.start()])
            if not valor and i + 1 < len(lineas):
                valor = _clean_value(lineas[i + 1])
            if valor and len(valor) >= 2:
                encontrados.append((prio, i, valor))
            break
    for _, _, valor in sorted(encontrados):
        _add(res.modelo_candidatos, valor)

    # --- Códigos de barras: muy fiables, se usan para confirmar/corregir ---
    serial_codes: list[str] = []
    for code in codigos:
        gs1 = parse_gs1(code)
        if gs1:
            if gs1.get("21"):
                serial_codes.insert(0, gs1["21"])
            for ai in ("240", "01"):
                if gs1.get(ai):
                    _add(res.modelo_candidatos, gs1[ai])
            continue
        c = code.strip()
        # Algunos fabricantes prefijan el S/N en el código (p.ej. "S/N123..." o "SN123...")
        m = re.match(r"^(?:S/?N[:\s]*)(.+)$", c, re.I)
        if m:
            serial_codes.insert(0, m.group(1).strip())
        elif _looks_like_serial(c) and len(c) <= 40:
            serial_codes.append(c)

    if serial_codes:
        if res.sn_candidatos:
            # Si un código se parece al S/N leído por OCR, el código es más fiable
            ocr_sn = res.sn_candidatos[0]
            mejor = max(serial_codes, key=lambda c: difflib.SequenceMatcher(None, c.upper(), ocr_sn).ratio())
            if difflib.SequenceMatcher(None, mejor.upper(), ocr_sn).ratio() >= 0.6:
                res.sn_candidatos.insert(0, mejor)
        modelos_norm = {m.upper() for m in res.modelo_candidatos}
        for c in serial_codes:
            if c.upper() not in modelos_norm:
                _add(res.sn_candidatos, c)

    # Deduplicar manteniendo orden
    res.sn_candidatos = list(dict.fromkeys(res.sn_candidatos))
    res.sn = res.sn_candidatos[0] if res.sn_candidatos else ""
    res.modelo_candidatos = [m for m in res.modelo_candidatos if m.upper() != res.sn.upper()]
    res.modelo = res.modelo_candidatos[0] if res.modelo_candidatos else ""
    return res
