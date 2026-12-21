from chambaflow.answers import QuestionAnswerer

CFG = {
    "enabled": True,
    "salary_expectation": "30000",
    "phone": "",
    "english_level": "intermedio",
    "years_total": 3,
    "has_degree": True,
    "has_cedula": None,
    "available_onsite": True,
    "relocate": False,
    "databases": "PostgreSQL, MySQL, SQL Server, MongoDB",
    "project_summary": "Sthorme: SaaS con Next.js y Node.",
    "portfolio": "https://isrradev.com",
    "banking_experience": "Sí, backend Java para BBVA México.",
    "skills": {
        "java": 1, "spring": {"years": 1, "aliases": ["spring boot", "springboot"]},
        "react": 3, "javascript": 3, "sql": 3, "python": 1,
        "c#": {"years": 1, "aliases": [".net"]}, "api rest": {"years": 3, "aliases": ["apis", "rest"]},
    },
    "lacks": ["mulesoft", "sap"],
    "custom": [{"match": "gitflow", "answer": "Git y GitFlow a diario; Jenkins y SonarQube no."}],
}
A = QuestionAnswerer(CFG)

LEVEL = ["Básico", "Medio", "Avanzado", "Experto"]


def test_disabled_returns_none():
    assert QuestionAnswerer({}).answer("¿Cuál es tu expectativa salarial?") is None


def test_salary_open():
    assert A.answer("¿Cuáles son tus pretensiones económicas mensuales netas?").text == "30000"


def test_phone_missing_returns_none():
    assert A.answer("Déjanos el número dónde podemos localizarte") is None


def test_years_options_never_inflates():
    a = A.answer("¿Cuánto tiempo de experiencia posees con desarrollo Java Springboot SpringMVC?",
                 ["1 año", "2 años", "Más de 2 años"])
    assert a.text == "1 año"


def test_years_ranges():
    opts = ["+10 años", "de 5 a 10 años", "de 2 a 5 años", "menos de 2 años"]
    a = A.answer("¿Tienes experiencia comprobable en el desarrollo de aplicaciones utilizando Java/J2EE, Spring Boot?", opts)
    assert a.text == "menos de 2 años"


def test_yes_no_known_and_unknown_skill():
    assert A.answer("¿Cuentas con experiencia en construcción y consumo de APIs REST?", ["Si", "No"]).text == "Si"
    assert A.answer("¿Has desarrollado APIs con MuleSoft en ambientes productivos?", ["Si", "No"]).text == "No"


def test_level_scale_single_skill():
    assert A.answer("Java", LEVEL).text == "Medio"
    assert A.answer("python", ["Ninguno", "Básico", "Intermedio", "Avanzado", "Experto"]).text == "Intermedio"
    assert A.answer("Big Data", LEVEL).text == "Básico"


def test_english_level():
    assert A.answer("inglés", LEVEL).text == "Medio"
    assert "intermedio" in A.answer("What´s your level of english?").text.lower()


def test_degree_and_unknown_cedula():
    assert A.answer("¿Cuentas con Título en Ingeniería en Sistemas?", ["Sí", "No"]).text == "Sí"
    assert A.answer("¿Cuentas con Título y Cédula Profesional en Ingeniería en Sistemas?", ["Sí", "No"]) is None


def test_availability_and_relocation():
    assert A.answer("El trabajo es presencial sigue siendo de tu interés?").text.startswith("Sí")
    assert A.answer("¿Tienes disponibilidad para laborar en esquema híbrido en Polanco?", ["Sí", "No"]).text == "Sí"
    assert A.answer("¿Estás dispuesto a reubicarte en EEUU?", ["Sí", "No"]).text == "No"


def test_custom_rule_wins():
    a = A.answer("¿Qué experiencia tienes con Gitflow, Jenkins, SonarQube?")
    assert "GitFlow" in a.text and a.rule == "custom"


def test_open_text_helpers():
    assert "PostgreSQL" in A.answer("¿Qué bases de datos dominas o has trabajado?").text
    assert A.answer("Comparte tres sitios web que hayas desarrollado personalmente.").text == "https://isrradev.com"
    assert "BBVA" in A.answer("Has trabajado en proyectos con empresas de giro Bancario o Fintech?").text
    assert "Sthorme" in A.answer("Describe el proyecto más complejo en el que has participado").text


def test_open_years_text():
    assert A.answer("¿Cuántos años de experiencia tienes desarrollando aplicaciones con C# y .NET?").text.startswith("1 año")
    assert A.answer("¿Cuántos años de experiencia tienes en ventas B2B?").text.startswith("Sin experiencia")


def test_list_options_pick_known_or_none():
    assert A.answer("¿Que lenguajes de programación has utilizado?", ["PHP", "PYTHON", "JAVA"]).text == "PYTHON"
    assert A.answer("¿Haz trabajado con algun ERP?", ["INFOR", "AFIN", "SAP"]) is None


def test_descriptive_year_options():
    opts = [
        "Entre 6 meses y 2 años dando mantenimiento a aplicaciones existentes",
        "Entre 2 y 4 años desarrollando módulos completos en .NET",
        "Más de 5 años diseñando arquitecturas empresariales",
        "Menos de 6 meses de experiencia o experiencia únicamente académica.",
    ]
    a = A.answer("¿Cuál de las siguientes opciones describe mejor tu experiencia práctica desarrollando con C# y .NET?", opts)
    assert a.option_index == 0
