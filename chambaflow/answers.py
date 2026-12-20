"""
Respuestas a las "preguntas filtro" (killer questions) que algunos reclutadores
ponen al postular en OCC (modal conversacional "Responde las siguientes preguntas").

Lógica pura, sin Selenium: recibe el texto de la pregunta (y las opciones si es
de opción única) y devuelve qué contestar, basado en el bloque `answers` de
config.yaml (tus datos reales). Si no hay forma honesta de contestar, devuelve
None y el bot omite la vacante y registra la pregunta en `pending_csv` para que
agregues la respuesta a mano (ver `custom`).

Tipos de pregunta en OCC (vistos en #hd_killerquestions, 2026-12):
- open  (lt=1): texto libre, máx 500 caracteres.
- closed (lt=2): una opción: Sí/No, escala Básico..Experto, rangos de años,
  o lista de tecnologías.
"""
from __future__ import annotations

import csv
import os
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

from chambaflow.analyzer import normalize

LEVELS = ["ninguno", "basico", "intermedio", "avanzado", "experto"]
_LEVEL_ALIASES = {
    "ninguno": 0, "nulo": 0, "sin experiencia": 0,
    "basico": 1, "principiante": 1, "bajo": 1,
    "medio": 2, "intermedio": 2, "regular": 2,
    "avanzado": 3, "alto": 3,
    "experto": 4,
}
_YES = {"si", "sí", "yes", "s"}
_NO = {"no", "n"}


@dataclass
class Answer:
    text: str = ""                 # respuesta abierta (o texto de la opción elegida)
    option_index: Optional[int] = None   # para preguntas cerradas
    rule: str = ""                 # qué regla contestó (para la bitácora)


def _rx(pattern: str) -> re.Pattern:
    return re.compile(pattern)


_SALARY = _rx(r"salari|sueldo|pretensi|expectativa (economica|salarial)|cuanto (quieres|esperas) ganar|ingreso (mensual|deseado)")
_PHONE = _rx(r"telefono|celular|whats ?app|numero (de contacto|donde|para)|localizarte")
_EMAIL = _rx(r"correo|e-?mail")
_ENGLISH = _rx(r"\bingles\b|\benglish\b")
_DEGREE = _rx(r"\btitulo\b|titulad|cedula|licenciatura|ingenieria en|carrera (afin|terminada)|egresad")
_CEDULA = _rx(r"cedula")
_RELOCATE = _rx(r"reubic|cambiar(te)? de (ciudad|residencia)|mudarte|relocat")
_RESIDE = _rx(r"resides|vives en|radicas|vivir en|cerca de")
_AVAILABILITY = _rx(r"disponibilidad|disponible|presencial|hibrid|traslad|acudir|asistir|horario|turno|sigue siendo de tu interes|viajar|inmediat")
_YEARS_Q = _rx(r"cuant[oa]s? (anos|tiempo|meses)|anos de experiencia|tiempo de experiencia|experiencia (de|en) anos")
_LEVEL_Q = _rx(r"nivel|dominio|que tanto (conoces|dominas)|grado de")
_EXPERIENCE_Q = _rx(r"experiencia|has (trabajado|desarrollado|utilizado|usado|participado|implementado|integrado)|haz (trabajado|utilizado)|cuentas con|manejas|conoces|dominas|tienes conocimiento|sabes")
_DATABASES_Q = _rx(r"(que|cuales) bases? de datos")
_LANGUAGES_Q = _rx(r"(que|cuales) lenguajes")
_PROJECT_Q = _rx(r"describe|cuentanos|platicanos|proyecto (mas|que)|logro")
_PORTFOLIO_Q = _rx(r"portafolio|portfolio|sitios? web que hayas|comparte .*(sitio|proyecto|link|enlace)|github|linkedin")
_VISA = _rx(r"pasaporte|\bvisa\b")
_GENERIC_DEV = _rx(r"desarrollo de (software|proyectos|aplicaciones|sistemas)|programacion|desarrollo web")
_BANKING = _rx(r"bancari|banca|fintech|financier|sector financiero")


def has_options_text_only(q: str) -> bool:
    """Preguntas cortas que no son un tema técnico (p.ej. "nombre", "edad")."""
    return bool(re.search(r"\b(nombre|edad|correo|direccion|domicilio|genero|curp|rfc)\b", q))


class QuestionAnswerer:
    def __init__(self, cfg: Optional[dict[str, Any]] = None):
        c = cfg or {}
        self.enabled = bool(c.get("enabled", False))
        self.salary = str(c.get("salary_expectation") or "").strip()
        self.phone = str(c.get("phone") or "").strip()
        self.email = str(c.get("email") or "").strip()
        lvl = normalize(str(c.get("english_level") or ""))
        self.english_level = _LEVEL_ALIASES.get(lvl)
        self.years_total = float(c.get("years_total") or 0)
        self.has_degree = c.get("has_degree")          # True/False/None
        self.has_cedula = c.get("has_cedula")          # True/False/None
        self.available_onsite = c.get("available_onsite", True)
        self.relocate = c.get("relocate")              # True/False/None
        self.has_visa = c.get("has_visa")              # True/False/None
        self.city = [normalize(x) for x in (c.get("city") or [])]
        self.databases = str(c.get("databases") or "").strip()
        self.project_summary = str(c.get("project_summary") or "").strip()
        self.portfolio = str(c.get("portfolio") or "").strip()
        self.banking = str(c.get("banking_experience") or "").strip()
        # skills: {nombre: {years: n, aliases: [..]}} o {nombre: n}
        self.skills: list[tuple[str, float, list[re.Pattern]]] = []
        for name, val in (c.get("skills") or {}).items():
            if isinstance(val, dict):
                years = float(val.get("years", 0))
                aliases = [name] + list(val.get("aliases") or [])
            else:
                years = float(val)
                aliases = [name]
            pats = [re.compile(r"(?<![a-z0-9])" + re.escape(normalize(a)) + r"(?![a-z0-9])") for a in aliases]
            self.skills.append((name, years, pats))
        # Tecnologías que NO manejas: si la pregunta las menciona, se contesta "No"
        # aunque también mencione algo que sí sabes ("APIs con MuleSoft").
        self.lacks = [re.compile(r"(?<![a-z0-9])" + re.escape(normalize(t)) + r"(?![a-z0-9])")
                      for t in (c.get("lacks") or []) if str(t).strip()]
        self.custom = []
        for item in c.get("custom") or []:
            try:
                self.custom.append((re.compile(normalize(item["match"])), str(item["answer"])))
            except (KeyError, re.error):
                continue
        self.log_csv = (c.get("log_csv") or "respuestas_kq.csv").strip()
        self.pending_csv = (c.get("pending_csv") or "preguntas_pendientes.csv").strip()

    # ── helpers ──

    def _skills_in(self, text_n: str) -> list[tuple[str, float]]:
        return [(name, years) for name, years, pats in self.skills if any(p.search(text_n) for p in pats)]

    @staticmethod
    def _level_from_years(years: float) -> int:
        if years <= 0:
            return 0
        if years < 1:
            return 1
        if years < 3:
            return 2
        return 3  # "experto" nunca se autoasigna

    @staticmethod
    def _fmt_years(y: float) -> str:
        if y < 1:
            meses = max(1, round(y * 12))
            return f"{meses} meses"
        y_txt = str(int(y)) if float(y).is_integer() else f"{y:g}"
        return f"{y_txt} año" + ("" if y_txt == "1" else "s")

    @staticmethod
    def _option_kind(opts_n: list[str]) -> str:
        if opts_n and all(o.rstrip(".") in _YES | _NO for o in opts_n):
            return "yesno"
        if opts_n and all(o.rstrip(".") in _LEVEL_ALIASES for o in opts_n):
            return "level"
        if any(re.search(r"\d+\s*(anos?|meses)|anos? o mas|menos de", o) for o in opts_n):
            return "years"
        return "list"

    @staticmethod
    def _range(opt_n: str) -> Optional[tuple[float, float]]:
        """Rango en años de una opción: "menos de 2 años", "2 a 4 años", "entre 6 meses y 2 años", "+10 años"."""
        pairs = re.findall(r"(\d+)\s*(meses|mes|anos|ano)?", opt_n)
        if not pairs:
            return None
        nums: list[float] = []
        for i, (n, unit) in enumerate(pairs):
            if not unit:  # "2 a 4 años": hereda la unidad del siguiente número
                unit = next((u for _, u in pairs[i + 1:] if u), "anos")
            nums.append(float(n) / 12 if unit.startswith("mes") else float(n))
        if not any(u for _, u in pairs) and not re.search(r"ano|mes", opt_n):
            return None
        a = nums[0]
        if "menos de" in opt_n:
            return (0, a - 0.01)
        if re.search(r"mas de|\+\s*\d", opt_n):
            return (a + 0.01 if "mas de" in opt_n else a, 99)
        if "o mas" in opt_n:
            return (a, 99)
        if len(nums) >= 2:
            return (a, nums[1])
        return (a, a) if pairs[0][1].startswith("mes") else (a, a + 0.99)

    def _pick_years(self, opts_n: list[str], years: float) -> Optional[int]:
        ranges = [self._range(o) for o in opts_n]
        for i, r in enumerate(ranges):
            if r and r[0] <= years <= r[1]:
                return i
        # sin rango exacto: el mayor rango cuyo mínimo no supere tus años (nunca inflar)
        best, best_lo = None, -1.0
        for i, r in enumerate(ranges):
            if r and r[0] <= years and r[0] > best_lo:
                best, best_lo = i, r[0]
        return best

    @staticmethod
    def _pick_level(opts_n: list[str], level: int) -> Optional[int]:
        best, best_val = None, -1
        for i, o in enumerate(opts_n):
            v = _LEVEL_ALIASES.get(o.rstrip("."))
            if v is not None and v <= level and v > best_val:
                best, best_val = i, v
        if best is None:  # todas las opciones están por encima: la más baja
            vals = [(_LEVEL_ALIASES.get(o.rstrip("."), 99), i) for i, o in enumerate(opts_n)]
            best = min(vals)[1]
        return best

    @staticmethod
    def _pick_yesno(opts_n: list[str], yes: bool) -> Optional[int]:
        target = _YES if yes else _NO
        for i, o in enumerate(opts_n):
            if o.rstrip(".") in target:
                return i
        return None

    # ── decisión ──

    def _decide(self, q: str, has_options: bool = False) -> Optional[tuple[str, Any]]:
        """
        Devuelve (tipo, valor) independiente del formato:
          ("text", str) | ("years", float) | ("level", int) | ("yes", bool) | ("skills", [..])
        """
        for rx, ans in self.custom:
            if rx.search(q):
                return ("custom", ans)
        if _SALARY.search(q):
            return ("text", self.salary) if self.salary else None
        if _PHONE.search(q):
            return ("text", self.phone) if self.phone else None
        if _EMAIL.search(q):
            return ("text", self.email) if self.email else None
        if _ENGLISH.search(q) and not self._skills_in(q):
            return ("level", self.english_level) if self.english_level is not None else None
        if _DEGREE.search(q):
            val = self.has_cedula if _CEDULA.search(q) else self.has_degree
            return ("yes", bool(val)) if val is not None else None
        if _RELOCATE.search(q):
            return ("yes", bool(self.relocate)) if self.relocate is not None else None
        if _RESIDE.search(q):
            if not self.city:
                return None
            return ("yes", any(c in q for c in self.city))
        if _VISA.search(q):
            return ("yes", bool(self.has_visa)) if self.has_visa is not None else None
        found = self._skills_in(q)
        if _AVAILABILITY.search(q) and not found and not any(p.search(q) for p in self.lacks):
            return ("yes", bool(self.available_onsite))
        if any(p.search(q) for p in self.lacks):
            return ("years", 0.0) if _YEARS_Q.search(q) else ("lack", 0)
        if _BANKING.search(q):
            return ("banking", self.banking) if self.banking else None
        if _DATABASES_Q.search(q):
            return ("text", self.databases) if self.databases else None
        if _LANGUAGES_Q.search(q):
            return ("skills", [n for n, _, _ in self.skills])
        if _PORTFOLIO_Q.search(q) and not has_options:
            return ("text", self.portfolio) if self.portfolio else None
        if _PROJECT_Q.search(q) and not _YEARS_Q.search(q) and not has_options:
            return ("text", self.project_summary) if self.project_summary else None
        if _AVAILABILITY.search(q) and not _EXPERIENCE_Q.search(q):
            return ("yes", bool(self.available_onsite))

        if _YEARS_Q.search(q):
            if found:
                # varias tecnologías juntas: el mínimo (no inflar el stack combinado)
                return ("years", min(y for _, y in found))
            if re.search(r"desarroll|programa|software|aplicaciones|sistemas|\bti\b|profesional", q):
                return ("years", self.years_total)
            return ("years", 0.0)
        if found:
            if _LEVEL_Q.search(q) or len(q.split()) <= 6:
                return ("level", self._level_from_years(min(y for _, y in found)))
            return ("yes", True)
        if _GENERIC_DEV.search(q):
            if _LEVEL_Q.search(q) or len(q.split()) <= 6:
                return ("level", self._level_from_years(self.years_total))
            return ("yes", True)
        if _EXPERIENCE_Q.search(q):
            return ("yes", False)  # pregunta por algo que no está en tus skills
        if len(q.split()) <= 4 and not has_options_text_only(q):
            return ("level", 0)    # "Big Data", "GCP": tema suelto que no está en tus skills
        return None

    def answer(self, question: str, options: Optional[list[str]] = None) -> Optional[Answer]:
        if not self.enabled:
            return None
        q = normalize(question).strip(" ¿?¡!\"'")
        decision = self._decide(q, has_options=bool(options))
        if decision is None:
            return None
        kind, val = decision
        found = self._skills_in(q)

        if options:
            opts_n = [normalize(o) for o in options]
            okind = self._option_kind(opts_n)
            idx = None
            if kind == "custom":
                target = normalize(val)
                idx = next((i for i, o in enumerate(opts_n) if o == target), None)
                if idx is None:
                    idx = next((i for i, o in enumerate(opts_n) if target in o or o in target), None)
            elif kind == "lack":
                if okind == "yesno":
                    idx = self._pick_yesno(opts_n, False)
                elif okind == "level":
                    idx = self._pick_level(opts_n, 0)
                elif okind == "years":
                    idx = self._pick_years(opts_n, 0.0)
                else:
                    idx = next((i for i, o in enumerate(opts_n) if "ninguna" in o or "ninguno" in o or o == "no"), None)
            elif okind == "yesno":
                yes = val if kind == "yes" else (val > 0 if kind in ("years", "level") else bool(val))
                idx = self._pick_yesno(opts_n, bool(yes))
            elif okind == "level":
                level = val if kind == "level" else (
                    self._level_from_years(val) if kind == "years" else (2 if kind == "yes" and val else 0)
                )
                idx = self._pick_level(opts_n, int(level))
            elif okind == "years":
                years = val if kind == "years" else (
                    min((y for _, y in found), default=self.years_total) if kind in ("yes", "level") and val else 0.0
                )
                idx = self._pick_years(opts_n, float(years))
            elif all(len(o.split()) <= 4 for o in opts_n):  # lista corta de tecnologías
                best_y = -1.0
                for i, o in enumerate(opts_n):
                    ys = [y for _, y in self._skills_in(o)]
                    if ys and max(ys) > best_y:
                        idx, best_y = i, max(ys)
                if idx is None:
                    idx = next((i for i, o in enumerate(opts_n) if "ninguna" in o or "ninguno" in o), None)
            # opciones descriptivas largas sin años: no hay forma honesta de elegir -> None
            if idx is None:
                return None
            return Answer(text=options[idx], option_index=idx, rule=f"{kind}/{okind}")

        # pregunta abierta
        if kind in ("text", "custom", "banking"):
            return Answer(text=str(val), rule=kind) if val else None
        if kind == "lack":
            return Answer(text="No tengo experiencia directa con eso.", rule=kind)
        if kind == "skills":
            return Answer(text=", ".join(val[:12]), rule=kind)
        if kind == "years":
            names = ", ".join(n for n, _ in found)
            txt = self._fmt_years(val) if val > 0 else "Sin experiencia directa"
            return Answer(text=f"{txt}" + (f" con {names}." if names and val > 0 else "."), rule=kind)
        if kind == "level":
            if kind == "level" and found:
                y = max(y for _, y in found)
                return Answer(text=f"{LEVELS[val].capitalize()}, {self._fmt_years(y)} de experiencia.", rule=kind)
            return Answer(text=LEVELS[val].capitalize() if val is not None else "", rule=kind)
        if kind == "yes":
            if not val:
                return Answer(text="No tengo experiencia directa con eso.", rule=kind)
            if found:
                y = max(y for _, y in found)
                names = ", ".join(n for n, _ in found)
                return Answer(text=f"Sí, {self._fmt_years(y)} de experiencia con {names}.", rule=kind)
            return Answer(text="Sí.", rule=kind)
        return None


def _append_csv(path: str, header: list[str], row: list[Any]) -> None:
    if not path:
        return
    is_new = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if is_new:
            w.writerow(header)
        w.writerow(row)


def log_answer(path: str, sitio: str, title: str, company: str, question: str,
               options: Optional[list[str]], answer: Optional[Answer]) -> None:
    now = datetime.now()
    _append_csv(
        path,
        ["Fecha", "Hora", "Sitio", "Vacante", "Empresa", "Pregunta", "Opciones", "Respuesta", "Regla"],
        [now.strftime("%Y-%m-%d"), now.strftime("%H:%M:%S"), sitio, title, company, question,
         " | ".join(options or []), answer.text if answer else "", answer.rule if answer else "SIN RESPUESTA"],
    )
