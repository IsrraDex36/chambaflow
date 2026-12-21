import csv

from chambaflow.analyzer import JobAnalyzer, log_analysis, normalize

PROFILE = {
    "enabled": True,
    "min_score": 2,
    "skills": ["react", "javascript|js", "typescript", "node|node.js|nodejs", "sql"],
    "dealbreakers": ["java", "cobol"],
    "years_experience": 2,
    "years_tolerance": 1,
    "english_level": "intermedio",
    "modalities": ["remoto", "hibrido"],
    "locations": ["puebla"],
    "min_salary": 20000,
}

GOOD = (
    "Buscamos desarrollador Full Stack con experiencia en React, Node.js y SQL. "
    "Requisitos: 2 años de experiencia, inglés intermedio. Esquema 100% remoto. "
    "Sueldo $25,000 - $30,000 mensuales."
)


def test_disabled_accepts_everything():
    a = JobAnalyzer({"enabled": False}).analyze("Java Dev", "cobol " * 50)
    assert a.accept


def test_good_match_accepted():
    a = JobAnalyzer(PROFILE).analyze("Desarrollador Full Stack", GOOD)
    assert a.accept, a.reasons
    assert set(a.matched_skills) >= {"react", "node", "sql"}
    assert a.years_required == 2
    assert a.english_required == "intermedio"
    assert a.salary_max == 30000


def test_java_does_not_match_javascript():
    a = JobAnalyzer(PROFILE).analyze("Dev", "Desarrollador JavaScript y React, trabajo remoto. " * 3)
    assert a.dealbreakers_found == []


def test_dealbreaker_lowers_score():
    desc = "Full stack con Java Spring y React, 2 años de experiencia, remoto. " * 2
    a = JobAnalyzer(PROFILE).analyze("Full Stack", desc)
    assert "java" in a.dealbreakers_found
    assert not a.accept


def test_too_many_years_rejected():
    a = JobAnalyzer(PROFILE).analyze("Dev", GOOD.replace("2 años", "5 años"))
    assert not a.accept
    assert a.years_required == 5


def test_year_range_uses_minimum():
    assert JobAnalyzer.extract_years(normalize("Experiencia de 3 a 5 años en React")) == 3


def test_company_age_not_counted_as_experience():
    assert JobAnalyzer.extract_years(normalize("Empresa con 25 años de experiencia en el mercado")) is None


def test_english_advanced_rejected():
    a = JobAnalyzer(PROFILE).analyze("Dev", GOOD.replace("inglés intermedio", "inglés avanzado (C1)"))
    assert not a.accept
    assert a.english_required == "avanzado"


def test_presencial_other_city_rejected():
    desc = GOOD.replace("Esquema 100% remoto.", "Trabajo presencial en Monterrey.")
    a = JobAnalyzer(PROFILE).analyze("Dev", desc, location="Monterrey, NL")
    assert not a.accept


def test_hibrido_in_my_city_accepted():
    desc = GOOD.replace("Esquema 100% remoto.", "Esquema híbrido.")
    a = JobAnalyzer(PROFILE).analyze("Dev", desc, location="Puebla, Pue.")
    assert a.accept, a.reasons


def test_low_salary_rejected():
    a = JobAnalyzer(PROFILE).analyze("Dev", GOOD.replace("$25,000 - $30,000", "$12,000"))
    assert not a.accept


def test_empty_description_falls_back_to_title():
    assert JobAnalyzer(PROFILE).analyze("React Dev", "").accept
    assert not JobAnalyzer({**PROFILE, "require_description": True}).analyze("React Dev", "").accept


def test_log_analysis_writes_header_once(tmp_path):
    path = tmp_path / "a.csv"
    a = JobAnalyzer(PROFILE).analyze("Dev", GOOD)
    log_analysis(str(path), "OCC", "react", "Dev", "ACME", "Apta", a)
    log_analysis(str(path), "OCC", "react", "Dev", "ACME", "Apta", a)
    rows = list(csv.reader(open(path, encoding="utf-8")))
    assert rows[0][0] == "Fecha" and len(rows) == 3


def test_english_percent_and_nearby_remote_percent():
    assert JobAnalyzer.extract_english(normalize("Inglés 90%")) == "avanzado"
    assert JobAnalyzer.extract_english(normalize("Inglés intermedio. Esquema 100% remoto")) == "intermedio"


def test_preferred_modality_adds_point():
    desc = "Buscamos dev con React, 2 años de experiencia. Trabajo remoto desde casa, buen ambiente. " * 2
    base = JobAnalyzer({**PROFILE, "min_score": 2}).analyze("Dev", desc)
    pref = JobAnalyzer({**PROFILE, "min_score": 2, "preferred_modalities": ["remoto"]}).analyze("Dev", desc)
    assert pref.score == base.score + 1
    assert pref.accept and not base.accept


def test_occ_workspace_field_wins():
    t = normalize("Espacio de trabajo: Presencial. Ofrecemos home office los viernes, esquema híbrido a futuro.")
    assert JobAnalyzer.extract_modalities(t) == ["presencial"]
