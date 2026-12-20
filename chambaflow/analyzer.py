"""
Análisis de la DESCRIPCIÓN de una vacante contra el perfil del usuario.

El RelevanceFilter (chambaflow/filters.py) solo mira el título. Eso deja pasar
vacantes con título correcto pero requisitos que no encajan ("Full Stack" que
pide 7 años de Java, inglés C1 o presencial en otra ciudad). JobAnalyzer lee
el texto completo del panel de la vacante y decide con razones explícitas,
para postular solo donde hay match real.

Lógica pura (sin Selenium): recibe strings y devuelve un JobAnalysis. Los bots
solo extraen el texto del panel y llaman a analyze(). Ver tests/test_analyzer.py.

Clave `profile` en config.yaml (todas opcionales):

    profile:
      enabled: true
      mode: auto            # auto | revisar (pregunta s/N) | analizar (nunca postula)
      min_score: 2          # skills tuyas que deben aparecer en la descripción
      skills: ["react", "javascript|js", "node|node.js|nodejs"]   # "|" = sinónimos
      dealbreakers: ["java", "cobol"]   # cada uno que aparezca resta 2 al score
      years_experience: 2
      years_tolerance: 1    # acepta vacantes que piden hasta years_experience + tolerance
      english_level: intermedio   # basico | intermedio | avanzado
      modalities: ["remoto", "hibrido", "presencial"]
      preferred_modalities: ["remoto"]   # suma +1 al score si la vacante lo ofrece
      locations: ["puebla"] # solo aplica a vacantes sin remoto; vacío = cualquier ciudad
      min_salary: 0         # mensual MXN; 0 = no filtrar
      require_description: false  # si true, sin descripción legible no se postula
      log_csv: analisis.csv
"""
from __future__ import annotations

import csv
import os
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

MODES = ("auto", "revisar", "analizar")

ENGLISH_LEVELS = {"basico": 1, "intermedio": 2, "avanzado": 3}

# Señales de nivel de inglés exigido. Se buscan en una ventana alrededor de
# "ingles"/"english" para no confundir "avanzado" de otra skill.
_ENGLISH_HIGH = re.compile(
    r"avanzad|fluid|fluent|bilingue|bilingual|nativ|native|advanced|\bc1\b|\bc2\b"
)
_ENGLISH_MID = re.compile(r"intermedi|intermediate|conversacional|conversational|\bb1\b|\bb2\b")
_ENGLISH_WORD = re.compile(r"ingles|english")
# "inglés 80%", "inglés al 90 %": porcentaje pegado a la palabra (un "100% remoto"
# cercano no debe contar como nivel de inglés).
_ENGLISH_PCT = re.compile(r"(?:ingles|english)\s*(?:al\s*|:\s*)?(\d{2,3})\s*%")

# "3 años", "3+ años", "2 a 3 años", "3-5 years", "mínimo 4 años"
_YEARS = re.compile(r"(\d{1,2})\s*\+?\s*(?:(?:a|-|–|to)\s*\d{1,2}\s*)?(?:anos|ano|years|year|yrs)\b")
_EXPERIENCE_WORD = re.compile(r"experiencia|experience")
# Ignorar "empresa con 20 años en el mercado": nadie pide >12 años a un dev.
_MAX_PLAUSIBLE_YEARS = 12

_MODALITY_PATTERNS = {
    "remoto": re.compile(r"\bremot[oa]\b|\bremote\b|home\s*office|teletrabajo|trabajo\s+desde\s+casa"),
    "hibrido": re.compile(r"\bhibrid[oa]\b|\bhybrid\b"),
    "presencial": re.compile(r"\bpresencial\b|on[\s-]?site\b|en\s+oficina"),
}

_WORKSPACE_FIELD = re.compile(r"espacio de trabajo:?\s*(remot[oa]|hibrid[oa]|presencial)")

# "$25,000 - $30,000", "$ 18 000", "25000 a 30000 mensual"
_SALARY = re.compile(r"\$\s*(\d{1,3}(?:[,.\s]\d{3})+|\d{4,6})")


def normalize(text: str) -> str:
    """Minúsculas, sin acentos, espacios colapsados."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text.lower()).strip()


def _term_regex(term: str) -> re.Pattern:
    # Palabra completa con lookaround alfanumérico (igual que RelevanceFilter):
    # "java" no matchea "javascript"; ".net" y "c#" funcionan.
    return re.compile(r"(?<![a-z0-9])" + re.escape(normalize(term)) + r"(?![a-z0-9])")


@dataclass
class JobAnalysis:
    accept: bool
    score: int = 0
    matched_skills: list[str] = field(default_factory=list)
    dealbreakers_found: list[str] = field(default_factory=list)
    years_required: Optional[int] = None
    english_required: Optional[str] = None
    modalities: list[str] = field(default_factory=list)
    salary_max: Optional[int] = None
    reasons: list[str] = field(default_factory=list)

    def summary(self) -> str:
        parts = [f"score={self.score}"]
        if self.matched_skills:
            parts.append("skills=" + ",".join(self.matched_skills))
        if self.dealbreakers_found:
            parts.append("pide=" + ",".join(self.dealbreakers_found))
        if self.years_required is not None:
            parts.append(f"años={self.years_required}")
        if self.english_required:
            parts.append(f"inglés={self.english_required}")
        if self.modalities:
            parts.append("modalidad=" + "/".join(self.modalities))
        if self.salary_max:
            parts.append(f"sueldo≤{self.salary_max}")
        return " | ".join(parts)


class JobAnalyzer:
    def __init__(self, profile: Optional[dict[str, Any]] = None):
        p = profile or {}
        self.enabled = bool(p.get("enabled", False))
        mode = str(p.get("mode", "auto")).strip().lower()
        self.mode = mode if mode in MODES else "auto"
        self.min_score = int(p.get("min_score", 1))
        # Cada skill: lista de sinónimos -> (nombre visible, [regex])
        self.skills: list[tuple[str, list[re.Pattern]]] = []
        for raw in p.get("skills") or []:
            variants = [v.strip() for v in str(raw).split("|") if v.strip()]
            if variants:
                self.skills.append((variants[0], [_term_regex(v) for v in variants]))
        self.dealbreakers = [(str(t), _term_regex(str(t))) for t in (p.get("dealbreakers") or []) if str(t).strip()]
        self.years_experience = p.get("years_experience")
        self.years_tolerance = int(p.get("years_tolerance", 1))
        lvl = normalize(str(p.get("english_level", ""))) or None
        self.english_level = lvl if lvl in ENGLISH_LEVELS else None
        self.modalities = [normalize(m) for m in (p.get("modalities") or [])]
        self.preferred_modalities = [normalize(m) for m in (p.get("preferred_modalities") or [])]
        self.locations = [normalize(loc) for loc in (p.get("locations") or []) if str(loc).strip()]
        self.min_salary = int(p.get("min_salary", 0) or 0)
        self.require_description = bool(p.get("require_description", False))
        self.log_csv = (p.get("log_csv") or "analisis.csv").strip()

    # ── extractores (públicos para tests) ──

    @staticmethod
    def extract_years(text_norm: str) -> Optional[int]:
        """Mayor mínimo de años pedido cerca de la palabra experiencia."""
        found = []
        for m in _YEARS.finditer(text_norm):
            window = text_norm[max(0, m.start() - 60): m.end() + 60]
            if not _EXPERIENCE_WORD.search(window):
                continue
            n = int(m.group(1))
            if 0 < n <= _MAX_PLAUSIBLE_YEARS:
                found.append(n)
        return max(found) if found else None

    @staticmethod
    def extract_english(text_norm: str) -> Optional[str]:
        level = 0
        for m in _ENGLISH_PCT.finditer(text_norm):
            pct = int(m.group(1))
            level = max(level, 3 if pct >= 80 else 2 if pct >= 50 else 1)
        for m in _ENGLISH_WORD.finditer(text_norm):
            window = text_norm[max(0, m.start() - 20): m.end() + 30]
            if _ENGLISH_HIGH.search(window):
                level = max(level, 3)
            elif _ENGLISH_MID.search(window):
                level = max(level, 2)
            else:
                level = max(level, 1)
        for name, val in ENGLISH_LEVELS.items():
            if val == level:
                return name
        return None

    @staticmethod
    def extract_modalities(text_norm: str) -> list[str]:
        # OCC trae un campo estructurado ("Espacio de trabajo: Presencial"); si
        # existe manda sobre las menciones sueltas del resto del texto.
        m = _WORKSPACE_FIELD.search(text_norm)
        if m:
            word = m.group(1)
            return ["remoto" if word.startswith("remot") else "hibrido" if word.startswith("hibrid") else "presencial"]
        return [name for name, rx in _MODALITY_PATTERNS.items() if rx.search(text_norm)]

    @staticmethod
    def extract_salary_max(text_norm: str) -> Optional[int]:
        values = []
        for m in _SALARY.finditer(text_norm):
            digits = re.sub(r"\D", "", m.group(1))
            if digits:
                v = int(digits)
                if 3000 <= v <= 500000:  # rango mensual MXN plausible
                    values.append(v)
        return max(values) if values else None

    # ── decisión ──

    def analyze(self, title: str, description: str, location: str = "") -> JobAnalysis:
        title_n = normalize(title)
        desc_n = normalize(description)
        full = f"{title_n} {desc_n}".strip()

        if not self.enabled:
            return JobAnalysis(accept=True, reasons=["análisis desactivado"])

        if len(desc_n) < 80:
            if self.require_description:
                return JobAnalysis(accept=False, reasons=["sin descripción legible"])
            return JobAnalysis(accept=True, reasons=["sin descripción legible; se decide solo por título"])

        a = JobAnalysis(accept=True)

        for name, patterns in self.skills:
            if any(rx.search(full) for rx in patterns):
                a.matched_skills.append(name)
        a.score = len(a.matched_skills)

        for name, rx in self.dealbreakers:
            if rx.search(full):
                a.dealbreakers_found.append(name)
        a.score -= 2 * len(a.dealbreakers_found)

        a.years_required = self.extract_years(desc_n)
        if a.years_required is not None and self.years_experience is not None:
            limit = int(self.years_experience) + self.years_tolerance
            if a.years_required > limit:
                a.accept = False
                a.reasons.append(f"pide {a.years_required} años (tú {self.years_experience}+{self.years_tolerance})")

        a.english_required = self.extract_english(desc_n)
        if a.english_required and self.english_level:
            if ENGLISH_LEVELS[a.english_required] > ENGLISH_LEVELS[self.english_level]:
                a.accept = False
                a.reasons.append(f"inglés {a.english_required} (tú {self.english_level})")

        a.modalities = self.extract_modalities(full)
        if any(m in self.preferred_modalities for m in a.modalities):
            a.score += 1
        if a.score < self.min_score:
            a.accept = False
            a.reasons.append(f"score {a.score} < mínimo {self.min_score}")
        if a.modalities and self.modalities:
            if not any(m in self.modalities for m in a.modalities):
                a.accept = False
                a.reasons.append(f"modalidad {'/'.join(a.modalities)} no aceptada")

        remote_ok = "remoto" in a.modalities and "remoto" in self.modalities
        if self.locations and not remote_ok:
            where = normalize(location) + " " + full
            if not any(_term_regex(loc).search(where) for loc in self.locations):
                a.accept = False
                a.reasons.append(f"ubicación fuera de {', '.join(self.locations)}")

        a.salary_max = self.extract_salary_max(desc_n)
        if self.min_salary and a.salary_max and a.salary_max < self.min_salary:
            a.accept = False
            a.reasons.append(f"sueldo máx {a.salary_max} < {self.min_salary}")

        if a.accept:
            a.reasons.append("encaja con el perfil")
        return a


ANALYSIS_HEADER = ["Fecha", "Hora", "Sitio", "Keyword", "Vacante", "Empresa", "Decision", "Score", "Detalle", "Razones"]


def log_analysis(csv_path: str, sitio: str, keyword: str, title: str, company: str,
                 decision: str, analysis: JobAnalysis) -> None:
    """Bitácora de cada vacante analizada (postulada o no) para revisar a mano."""
    if not csv_path:
        return
    is_new = not os.path.exists(csv_path)
    now = datetime.now()
    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if is_new:
            w.writerow(ANALYSIS_HEADER)
        w.writerow([
            now.strftime("%Y-%m-%d"), now.strftime("%H:%M:%S"), sitio, keyword, title, company,
            decision, analysis.score, analysis.summary(), "; ".join(analysis.reasons),
        ])
