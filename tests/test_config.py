import pytest

from chambaflow.config import ensure_config_exists, load_config


def test_ensure_config_exists_copies_template_when_missing(tmp_path):
    template = tmp_path / "config.example.yaml"
    template.write_text("sitios: [\"occ\"]\nbrowser: \"brave\"\n", encoding="utf-8")
    config_path = tmp_path / "config.yaml"

    created = ensure_config_exists(str(config_path), template_path=str(template))

    assert created is True
    assert config_path.is_file()
    assert load_config(str(config_path)) == {"sitios": ["occ"], "browser": "brave"}


def test_ensure_config_exists_does_not_overwrite_existing(tmp_path):
    template = tmp_path / "config.example.yaml"
    template.write_text("browser: \"chrome\"\n", encoding="utf-8")
    config_path = tmp_path / "config.yaml"
    config_path.write_text("browser: \"brave\"\n", encoding="utf-8")

    created = ensure_config_exists(str(config_path), template_path=str(template))

    assert created is False
    assert load_config(str(config_path)) == {"browser": "brave"}


def test_ensure_config_exists_noop_when_template_missing(tmp_path):
    config_path = tmp_path / "config.yaml"
    template_path = tmp_path / "no_existe.yaml"

    created = ensure_config_exists(str(config_path), template_path=str(template_path))

    assert created is False
    assert not config_path.exists()


def test_default_template_path_points_to_real_file():
    from chambaflow.config import DEFAULT_TEMPLATE_PATH
    import os
    assert os.path.isfile(DEFAULT_TEMPLATE_PATH)


# --- load_config / validate_config ------------------------------------------

from chambaflow.config import ConfigError, validate_config


def _write(tmp_path, text):
    p = tmp_path / "config.yaml"
    p.write_text(text, encoding="utf-8")
    return str(p)


def test_load_config_empty_file_returns_empty_dict(tmp_path):
    assert load_config(_write(tmp_path, "# solo comentarios\n")) == {}


def test_load_config_non_mapping_raises(tmp_path):
    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, "- occ\n- indeed\n"))


def test_load_config_invalid_yaml_raises(tmp_path):
    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, "sitios: [occ\n"))


def test_example_config_is_valid():
    from chambaflow.config import DEFAULT_TEMPLATE_PATH

    errors, warnings = validate_config(load_config(DEFAULT_TEMPLATE_PATH))
    assert errors == []
    assert warnings == []


def test_unknown_key_warns_with_suggestion():
    errors, warnings = validate_config({"max_postulacion_dia": 5})
    assert errors == []
    assert any("max_postulaciones_dia" in w for w in warnings)


def test_unknown_nested_key_warns():
    _, warnings = validate_config({"profile": {"min_scor": 2}})
    assert any("profile.min_scor" in w and "min_score" in w for w in warnings)


def test_wrong_type_is_error():
    errors, _ = validate_config({"max_postulaciones_dia": "diez"})
    assert any("max_postulaciones_dia" in e for e in errors)


def test_bool_is_not_accepted_as_int():
    errors, _ = validate_config({"max_postulaciones_dia": True})
    assert errors


def test_null_block_is_ok():
    errors, warnings = validate_config({"daily_quota": None, "debugger_address": None})
    assert errors == [] and warnings == []


def test_invalid_sitio_browser_and_mode_are_errors():
    errors, _ = validate_config({
        "sitios": ["occ", "linkedin"],
        "browser": "firefox",
        "profile": {"mode": "analisar"},
    })
    joined = " ".join(errors)
    assert "linkedin" in joined
    assert "firefox" in joined
    assert "analisar" in joined


def test_revisar_mode_with_scheduler_is_error():
    errors, _ = validate_config({
        "profile": {"enabled": True, "mode": "revisar"},
        "scheduler": {"enabled": True},
    })
    assert any("revisar" in e for e in errors)


def test_revisar_mode_without_scheduler_is_ok():
    errors, _ = validate_config({
        "profile": {"enabled": True, "mode": "revisar"},
        "scheduler": {"enabled": False},
    })
    assert errors == []


def test_scheduler_hours_must_be_ordered():
    errors, _ = validate_config({"scheduler": {"enabled": True, "start_hour": 20, "end_hour": 8}})
    assert any("start_hour" in e for e in errors)


def test_high_limits_warn():
    _, warnings = validate_config({"max_postulaciones_dia": 999, "occ_max_scan_per_keyword": 999})
    assert len(warnings) == 2


def test_high_daily_limit_does_not_warn_when_unlimited():
    _, warnings = validate_config({
        "max_postulaciones_dia": 999,
        "daily_quota": {"unlimited": True},
    })
    assert warnings == []


def test_negative_limit_is_error():
    errors, _ = validate_config({"max_postulaciones_dia": -1})
    assert errors
