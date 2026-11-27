"""Aprendizaje de etiquetas por fabricante (gratis, todo en local).

Cuando se guarda un registro, la app recuerda cómo era esa etiqueta:
  - qué palabras la identifican (nombre del fabricante, textos fijos...),
  - qué texto aparece delante del S/N y del modelo (p.ej. "SER. NO" o "Typ"),
  - qué "forma" tienen los valores (p.ej. AA999-9999999),
  - si el S/N estaba en el código de barras.
La siguiente vez que llegue una etiqueta parecida, se usan esas reglas.
"""
from __future__ import annotations

import difflib
import json
import os
import re
import tempfile
import threading
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

MAX_PLANTILLAS = 500
_SEP = " :;#=.-_|>/\\()[]"
_TOKEN = re.compile(r"[A-Z0-9][A-Z0-9\-/.]*[A-Z0-9]|[A-Z0-9]", re.I)
_FIRMA = re.compile(r"[A-Z][A-Z0-9\-]{2,}")


def _norm(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", texto.upper()).strip()


def _norm_con_mapa(texto: str) -> tuple[str, list[int]]:
    """Como _norm (sin colapsar espacios), devolviendo para cada carácter su posición en el original."""
    out, mapa = [], []
    for i, ch in enumerate(texto or ""):
        for c in unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode().upper():
            out.append(c)
            mapa.append(i)
    return "".join(out), mapa


def _compacto(texto: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", _norm(texto))


def forma(valor: str) -> str:
    """'CX450-0021987' -> 'AA999-9999999'"""
    return re.sub(r"[0-9]", "9", re.sub(r"[A-Z]", "A", _norm(valor)))


def _parecido(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a, b).ratio() if a and b else 0.0


@dataclass
class Regla:
    prefijo: str = ""            # texto normalizado que va delante del valor
    linea_siguiente: bool = False  # el valor está en la línea de debajo del prefijo
    forma: str = ""
    en_codigo: bool = False      # el valor estaba en un código de barras


@dataclass
class Plantilla:
    nombre: str
    firma: list[str]
    sn: Regla = field(default_factory=Regla)
    modelo: Regla = field(default_factory=Regla)
    usos: int = 1
    actualizada: str = ""


@dataclass
class Deteccion:
    plantilla: str = ""
    sn: str = ""
    modelo: str = ""


def _firma(lineas: list[str], excluir: list[str]) -> list[str]:
    """Palabras fijas de la etiqueta (sin los valores variables ni números)."""
    fuera = {_compacto(e) for e in excluir if e}
    palabras: list[str] = []
    for ln in lineas:
        for p in _FIRMA.findall(_norm(ln)):
            p = p.strip("-")
            c = _compacto(p)
            if len(c) < 3 or sum(ch.isdigit() for ch in c) > len(c) // 2:
                continue
            if any(c in f or f in c for f in fuera if f):
                continue
            if p not in palabras:
                palabras.append(p)
    return palabras[:40]


def _buscar_en_lineas(lineas: list[str], valor: str) -> tuple[int, int] | None:
    """Localiza el valor dentro de las líneas leídas (tolerando errores de OCR)."""
    objetivo = _norm(valor)
    if not objetivo:
        return None
    mejor: tuple[float, int, int] | None = None
    for i, ln in enumerate(lineas):
        n = _norm(ln)
        pos = n.find(objetivo)
        if pos >= 0:
            return i, pos
        # Ventana deslizante para encontrar el trozo más parecido
        L = len(objetivo)
        for j in range(0, max(1, len(n) - L + 1)):
            r = _parecido(n[j:j + L], objetivo)
            if r >= 0.8 and (mejor is None or r > mejor[0]):
                mejor = (r, i, j)
    return (mejor[1], mejor[2]) if mejor else None


def _aprender_regla(lineas: list[str], codigos: list[str], valor: str) -> Regla:
    regla = Regla(forma=forma(valor))
    if not valor:
        return regla
    c_valor = _compacto(valor)
    regla.en_codigo = any(c_valor and c_valor in _compacto(c) for c in codigos)
    sitio = _buscar_en_lineas(lineas, valor)
    if sitio:
        i, pos = sitio
        prefijo = _norm(lineas[i])[:pos].strip(_SEP)  # las líneas de OCR no tienen espacios dobles
        if prefijo:
            regla.prefijo = prefijo[-30:]
        elif i > 0:
            regla.prefijo = _norm(lineas[i - 1]).strip(_SEP)[-30:]
            regla.linea_siguiente = True
    return regla


def _aplicar_regla(regla: Regla, lineas: list[str], codigos: list[str], *, multipalabra: bool) -> str:
    candidatos: list[str] = []
    if regla.prefijo:
        for i, ln in enumerate(lineas):
            n = _norm(ln)
            if regla.linea_siguiente:
                if _parecido(n.strip(_SEP), regla.prefijo) >= 0.75 and i + 1 < len(lineas):
                    resto = lineas[i + 1]
                else:
                    continue
            else:
                n, mapa = _norm_con_mapa(ln)
                pos = n.find(regla.prefijo)
                if pos < 0:
                    # Tolerar errores de OCR en el prefijo
                    L = len(regla.prefijo)
                    trozos = [(j, _parecido(n[j:j + L], regla.prefijo)) for j in range(0, max(1, len(n) - L + 1))]
                    j, r = max(trozos, key=lambda t: t[1])
                    if r < 0.75:
                        continue
                    pos = j
                fin = pos + len(regla.prefijo)
                resto = ln[mapa[fin]:] if fin < len(mapa) else ""
            resto = resto.strip(_SEP + " ")
            if not resto:
                continue
            if multipalabra:
                candidatos.append(resto)
            else:
                m = _TOKEN.search(resto)
                if m:
                    candidatos.append(m.group(0).upper())
    if regla.en_codigo:
        candidatos.extend(codigos)
    if not candidatos and regla.forma and not multipalabra:
        # Sin prefijo: buscar cualquier texto con la misma forma
        for ln in lineas:
            candidatos.extend(t.upper() for t in _TOKEN.findall(ln))
    if not candidatos:
        return ""
    if regla.forma:
        # Elegir el que más se parezca en forma (y que no sea absurdo)
        puntuados = [(_parecido(forma(c), regla.forma), -k, c) for k, c in enumerate(candidatos)]
        r, _, mejor = max(puntuados)
        umbral = 0.5 if regla.prefijo else 0.85
        return mejor if r >= umbral else ""
    return candidatos[0]


class Plantillas:
    def __init__(self, ruta: Path):
        self.ruta = ruta
        self._lock = threading.Lock()
        self._datos: list[Plantilla] = self._cargar()

    def _cargar(self) -> list[Plantilla]:
        try:
            crudo = json.loads(self.ruta.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            return []
        out = []
        for p in crudo:
            try:
                out.append(Plantilla(nombre=p["nombre"], firma=p["firma"], sn=Regla(**p["sn"]),
                                     modelo=Regla(**p["modelo"]), usos=p.get("usos", 1),
                                     actualizada=p.get("actualizada", "")))
            except (KeyError, TypeError):
                continue
        return out

    def _guardar(self) -> None:
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.ruta.parent, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump([asdict(p) for p in self._datos], f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.ruta)

    def listar(self) -> list[dict]:
        return [{"nombre": p.nombre, "usos": p.usos, "actualizada": p.actualizada} for p in self._datos]

    def borrar(self, nombre: str) -> bool:
        with self._lock:
            antes = len(self._datos)
            self._datos = [p for p in self._datos if p.nombre != nombre]
            if len(self._datos) != antes:
                self._guardar()
                return True
            return False

    def _mejor(self, firma: list[str]) -> tuple[Plantilla | None, float]:
        actual = set(firma)
        mejor, puntos = None, 0.0
        for p in self._datos:
            if not p.firma:
                continue
            comunes = len(actual & set(p.firma))
            score = comunes / len(p.firma)
            if comunes >= 2 and score > puntos:
                mejor, puntos = p, score
        return mejor, puntos

    def detectar(self, lineas: list[str], codigos: list[str]) -> Deteccion:
        p, score = self._mejor(_firma(lineas, []))
        if p is None or score < 0.5:
            return Deteccion()
        return Deteccion(
            plantilla=p.nombre,
            sn=_aplicar_regla(p.sn, lineas, codigos, multipalabra=False),
            modelo=_aplicar_regla(p.modelo, lineas, codigos, multipalabra=True),
        )

    def aprender(self, lineas: list[str], codigos: list[str], sn: str, modelo: str) -> str | None:
        """Guarda/actualiza la plantilla de esta etiqueta. Devuelve su nombre."""
        if not lineas or not (sn or modelo):
            return None
        firma = _firma(lineas, [sn, modelo])
        if len(firma) < 2:
            return None  # etiqueta sin texto fijo suficiente para reconocerla otra vez
        nueva_sn = _aprender_regla(lineas, codigos, sn)
        nueva_mod = _aprender_regla(lineas, codigos, modelo)
        with self._lock:
            existente, score = self._mejor(firma)
            if existente is not None and score >= 0.5:
                existente.sn = nueva_sn if (nueva_sn.prefijo or nueva_sn.en_codigo or not existente.sn.forma) else existente.sn
                existente.modelo = nueva_mod if (nueva_mod.prefijo or not existente.modelo.forma) else existente.modelo
                # La firma se queda con las palabras que se repiten (las realmente fijas)
                comunes = [w for w in existente.firma if w in firma]
                existente.firma = comunes if len(comunes) >= 3 else existente.firma
                existente.usos += 1
                existente.actualizada = datetime.now().isoformat(timespec="seconds")
                plantilla = existente
            else:
                plantilla = Plantilla(nombre=self._nombre(lineas, sn, modelo), firma=firma, sn=nueva_sn,
                                      modelo=nueva_mod, actualizada=datetime.now().isoformat(timespec="seconds"))
                self._datos.append(plantilla)
                if len(self._datos) > MAX_PLANTILLAS:
                    self._datos.sort(key=lambda p: (p.usos, p.actualizada))
                    self._datos = self._datos[-MAX_PLANTILLAS:]
            self._guardar()
            return plantilla.nombre

    def _nombre(self, lineas: list[str], sn: str, modelo: str) -> str:
        fuera = {_compacto(sn), _compacto(modelo)}
        for ln in lineas:
            c = _compacto(ln)
            if len(c) >= 3 and sum(ch.isalpha() for ch in c) >= 3 and not any(f and f in c for f in fuera):
                nombre = ln.strip()[:40]
                existentes = {p.nombre for p in self._datos}
                k, base = 2, nombre
                while nombre in existentes:
                    nombre, k = f"{base} ({k})", k + 1
                return nombre
        return f"Etiqueta {len(self._datos) + 1}"
