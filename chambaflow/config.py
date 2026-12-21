import difflib
import os
import shutil
import sys

import yaml

if getattr(sys, "frozen", False):
    # Ejecutable de PyInstaller (--onefile): __file__ no apunta a un archivo
    # real en disco. sys._MEIPASS es el directorio temporal donde se
    # descomprimen los datos embebidos vía `datas=` en chambaflow.spec
    # (ver docs/BUILD.md) en cada arranque.
    _PROJECT_ROOT = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
else:
    # chambaflow/config.py -> chambaflow/ -> raíz del proyecto
    _PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULT_TEMPLATE_PATH = os.path.join(_PROJECT_ROOT, "config", "config.example.yaml")


def ensure_config_exists(config_path, template_path=None):
    """
    Si config_path no existe, lo crea copiando la plantilla
    config/config.example.yaml y avisa en consola. No hace nada (ni pisa
    nada) si config_path ya existe. Devuelve True si tuvo que crearlo.
    """
    if os.path.isfile(config_path):
        return False
    template_path = template_path or DEFAULT_TEMPLATE_PATH
    if not os.path.isfile(template_path):
        return False
    shutil.copyfile(template_path, config_path)
    print(
        f"No existía '{config_path}'; se creó copiando la plantilla "
        f"'{template_path}'. Ábrelo y ajusta tus datos antes de correr el bot."
    )
    return True


class ConfigError(Exception):
    """config.yaml no se puede usar tal cual (YAML inválido o valores imposibles)."""


def load_config(config_path):
    """
    Lee config.yaml. Un archivo vacío (o solo comentarios) devuelve {} en vez
    de None, para que los `.get()` posteriores no truenen. Si el YAML no es
    un mapeo (ej. una lista suelta) o no parsea, lanza ConfigError.
    """
    with open(config_path, 'r', encoding='utf-8') as f:
        try:
            data = yaml.safe_load(f)
        except yaml.YAMLError as e:
            raise ConfigError(f"'{config_path}' no es YAML válido: {e}") from e
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ConfigError(
            f"'{config_path}' debe ser un mapeo clave: valor en el nivel superior, "
            f"no {type(data).__name__}."
        )
    return data


# ---------------------------------------------------------------------------
# Validación de esquema
#
# Cada entrada: clave -> tipo(s) esperado(s). Para bloques anidados, el valor
# es un dict con sus subclaves conocidas. Una clave desconocida no es error
# (el bot la ignora), pero se avisa con sugerencia por si es un typo — antes
# `max_postulacion_dia` se ignoraba en silencio y se usaba el default.
# ---------------------------------------------------------------------------

_NUM = (int, float)
_STR_OR_NONE = (str, type(None))

_FILTER_KEYS = {
    "exclude_terms": list,
    "exclude_regex": list,
    "include_tech_terms": list,
    "keyword_ignore_tokens": list,
    "include_title_must_contain_any": list,
    # Ventana de dedupe por título+empresa (los tres sitios, compartida):
    "dedupe_days": _NUM,
    # Solo OCC (antigüedad de la publicación):
    "min_days_old": _NUM,
    "max_days_old": _NUM,
    "sort_by_date": bool,
    "reject_unknown_posting_age": bool,
    "max_pages_when_sorted_by_date": int,
}

_SCHEMA = {
    "sitios": list,
    "browser": str,
    "debugger_address": _STR_OR_NONE,
    "auto_launch_browser": bool,
    "login_wait_min": _NUM,
    "challenge_wait_min": _NUM,
    "session_dir": _STR_OR_NONE,
    "keywords": list,
    "cv_path": str,
    "max_postulaciones_dia": int,
    "postulaciones_csv": _STR_OR_NONE,
    "daily_quota": {
        "count_from_csv": bool,
        "count_simulated_for_quota": bool,
        "unlimited": bool,
        "csv_path": str,
    },
    "search": {
        "rotate_keywords": bool,
        "state_file": str,
        "reset_keyword_rotation_daily": bool,
    },
    "occ_max_scan_per_keyword": int,
    "occ_filter": _FILTER_KEYS,
    "computrabajo_filter": _FILTER_KEYS,
    "indeed_filter": _FILTER_KEYS,
    "occ_modal": {
        "max_attempts": int,
        "preferred_skill_ratings": list,
    },
    "controlled_mode": bool,
    "rotate_user_agent": bool,
    "stealth_mode": bool,
    "screenshots_retention_days": int,
    "log_dir": _STR_OR_NONE,
    "scheduler": {
        "enabled": bool,
        "start_hour": int,
        "end_hour": int,
        "pause_between_runs_min": _NUM,
    },
    "profile": {
        "enabled": bool,
        "mode": str,
        "min_score": int,
        "skills": list,
        "dealbreakers": list,
        "years_experience": _NUM,
        "years_tolerance": _NUM,
        "english_level": str,
        "modalities": list,
        "preferred_modalities": list,
        "locations": list,
        "min_salary": _NUM,
        "require_description": bool,
        "log_csv": str,
    },
    "answers": {
        "enabled": bool,
        "salary_expectation": (str, int, float),
        "phone": _STR_OR_NONE,
        "email": _STR_OR_NONE,
        "english_level": str,
        "years_total": _NUM,
        "has_degree": (bool, type(None)),
        "has_cedula": (bool, type(None)),
        "available_onsite": (bool, type(None)),
        "relocate": (bool, type(None)),
        "has_visa": (bool, type(None)),
        "city": list,
        "databases": _STR_OR_NONE,
        "portfolio": _STR_OR_NONE,
        "banking_experience": _STR_OR_NONE,
        "project_summary": _STR_OR_NONE,
        "skills": dict,
        "lacks": list,
        "custom": list,
        "log_csv": str,
        "pending_csv": str,
    },
}

SITIOS_VALIDOS = ("occ", "computrabajo", "indeed")
BROWSERS_VALIDOS = ("chrome", "brave")
PROFILE_MODES = ("auto", "revisar", "analizar")
ENGLISH_LEVELS = ("basico", "intermedio", "avanzado")

# Por encima de esto se avisa: límites "prácticamente desactivados".
_LIMIT_WARN = 100


def _type_name(expected):
    if isinstance(expected, tuple):
        return " o ".join(sorted({_type_name(t) for t in expected}))
    return {
        bool: "true/false", int: "número entero", float: "número", str: "texto",
        list: "lista", dict: "bloque", type(None): "vacío",
    }.get(expected, expected.__name__)


def _type_ok(value, expected):
    # bool es subclase de int en Python: `max_postulaciones_dia: true` no
    # debe pasar como entero.
    types = expected if isinstance(expected, tuple) else (expected,)
    if isinstance(value, bool) and bool not in types:
        return False
    return isinstance(value, types)


def _suggest(key, known):
    match = difflib.get_close_matches(key, list(known), n=1, cutoff=0.75)
    return f" ¿Quisiste decir '{match[0]}'?" if match else ""


def _check_block(data, schema, prefix, errors, warnings):
    for key, value in data.items():
        path = f"{prefix}{key}"
        if key not in schema:
            warnings.append(f"Clave desconocida '{path}' (se ignora).{_suggest(key, schema)}")
            continue
        expected = schema[key]
        if isinstance(expected, dict):
            if value is None:
                continue  # bloque vacío en YAML = usar defaults
            if not isinstance(value, dict):
                errors.append(f"'{path}' debe ser un bloque de claves, no {_type_name(type(value))}.")
                continue
            _check_block(value, expected, f"{path}.", errors, warnings)
        elif value is not None and not _type_ok(value, expected):
            errors.append(
                f"'{path}' debe ser {_type_name(expected)}; tiene {value!r}."
            )


def validate_config(cfg):
    """
    Revisa config.yaml contra el esquema conocido. Devuelve (errores, avisos):
    - errores: valores con los que el bot no debe arrancar (tipo incorrecto,
      sitio/navegador/modo inexistente, combinaciones imposibles).
    - avisos: claves desconocidas (posible typo) y límites desactivados.
    No modifica cfg.
    """
    errors, warnings = [], []
    if not isinstance(cfg, dict):
        return [f"La configuración debe ser un bloque de claves, no {_type_name(type(cfg))}."], []

    _check_block(cfg, _SCHEMA, "", errors, warnings)

    for s in cfg.get("sitios") or []:
        if str(s).strip().lower() not in SITIOS_VALIDOS:
            errors.append(
                f"'sitios' tiene '{s}', que no existe. Válidos: {', '.join(SITIOS_VALIDOS)}."
            )

    browser = cfg.get("browser")
    if isinstance(browser, str) and browser.strip().lower() not in BROWSERS_VALIDOS:
        errors.append(f"'browser: {browser}' no es válido. Usa: {', '.join(BROWSERS_VALIDOS)}.")

    for key in ("login_wait_min", "challenge_wait_min"):
        wait = cfg.get(key)
        if _type_ok(wait, _NUM) and wait <= 0:
            errors.append(f"'{key}' debe ser mayor que 0 (minutos de espera).")

    for key in ("max_postulaciones_dia", "occ_max_scan_per_keyword", "screenshots_retention_days"):
        v = cfg.get(key)
        if _type_ok(v, int) and v < 0:
            errors.append(f"'{key}' no puede ser negativo ({v}).")

    profile = cfg.get("profile") if isinstance(cfg.get("profile"), dict) else {}
    mode = profile.get("mode")
    if isinstance(mode, str) and mode.strip().lower() not in PROFILE_MODES:
        # JobAnalyzer cae a "auto" con un modo desconocido: un typo como
        # "analisar" terminaría POSTULANDO en vez de solo registrar.
        errors.append(
            f"'profile.mode: {mode}' no es válido. Usa: {', '.join(PROFILE_MODES)}."
        )
    for block_name, block in (("profile", profile), ("answers", cfg.get("answers"))):
        if isinstance(block, dict):
            lvl = block.get("english_level")
            if isinstance(lvl, str) and lvl.strip() and lvl.strip().lower() not in ENGLISH_LEVELS:
                errors.append(
                    f"'{block_name}.english_level: {lvl}' no es válido. Usa: {', '.join(ENGLISH_LEVELS)}."
                )

    scheduler = cfg.get("scheduler") if isinstance(cfg.get("scheduler"), dict) else {}
    if scheduler.get("enabled") is True:
        start = scheduler.get("start_hour", 7)
        end = scheduler.get("end_hour", 23)
        if _type_ok(start, int) and _type_ok(end, int):
            if not (0 <= start <= 23 and 1 <= end <= 24):
                errors.append("'scheduler.start_hour' va de 0 a 23 y 'scheduler.end_hour' de 1 a 24.")
            elif start >= end:
                errors.append(
                    f"'scheduler.start_hour' ({start}) debe ser menor que 'scheduler.end_hour' ({end})."
                )
        pause = scheduler.get("pause_between_runs_min", 20)
        if _type_ok(pause, _NUM) and pause <= 0:
            errors.append("'scheduler.pause_between_runs_min' debe ser mayor que 0.")
        if (
            profile.get("enabled") is True
            and isinstance(mode, str)
            and mode.strip().lower() == "revisar"
        ):
            errors.append(
                "'profile.mode: revisar' pregunta s/N en consola y deja colgado al scheduler "
                "sin nadie que conteste. Usa 'auto' o 'analizar', o apaga 'scheduler.enabled'."
            )

    daily = cfg.get("daily_quota") if isinstance(cfg.get("daily_quota"), dict) else {}
    max_dia = cfg.get("max_postulaciones_dia")
    if not daily.get("unlimited") and _type_ok(max_dia, int) and max_dia > _LIMIT_WARN:
        warnings.append(
            f"'max_postulaciones_dia: {max_dia}' deja el tope diario prácticamente desactivado; "
            f"un volumen alto aumenta el riesgo de bloqueo de cuenta."
        )
    scan = cfg.get("occ_max_scan_per_keyword")
    if _type_ok(scan, int) and scan > _LIMIT_WARN:
        warnings.append(
            f"'occ_max_scan_per_keyword: {scan}' deja el escaneo por keyword prácticamente sin tope."
        )

    return errors, warnings
