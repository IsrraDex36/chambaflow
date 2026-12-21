"""Flujo de entrada de run_once (resumen → navegador → sesiones → búsqueda) sin navegador real."""
import pytest

import chambaflow.cli as cli


class FakeDriver:
    def quit(self):
        pass


class FakeOCC:
    sitio = "OCC"
    blocked = False

    def __init__(self, driver, **kw):
        self.searched = []

    def search_and_apply(self, keyword, cv_path, max_apps):
        self.searched.append(keyword)
        return 1


@pytest.fixture
def env(tmp_path, monkeypatch):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        'sitios: ["occ"]\nbrowser: "brave"\ndebugger_address: "127.0.0.1:9222"\n'
        'keywords: ["react", "node"]\nmax_postulaciones_dia: 5\n',
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    calls = {"driver": 0, "launch": 0, "bots": []}

    def fake_setup_driver(**kw):
        calls["driver"] += 1
        return FakeDriver()

    def fake_occ(driver, **kw):
        bot = FakeOCC(driver, **kw)
        calls["bots"].append(bot)
        return bot

    monkeypatch.setattr(cli, "setup_driver", fake_setup_driver)
    monkeypatch.setattr(cli, "BotOCC", fake_occ)
    monkeypatch.setattr(cli, "release_driver", lambda d, attached=False: None)
    monkeypatch.setattr(cli, "debugger_is_available", lambda addr: True)
    monkeypatch.setattr(cli.ui, "confirm_start", lambda: True)
    monkeypatch.setattr(cli, "login_phase", lambda bots, **kw: list(bots))
    return str(cfg), calls


def test_cancel_at_confirm_opens_nothing(env, monkeypatch):
    cfg, calls = env
    monkeypatch.setattr(cli.ui, "confirm_start", lambda: False)
    assert cli.run_once(cfg, interactive=True, confirm=True) == 0
    assert calls["driver"] == 0


def test_full_flow_runs_after_login(env, capsys):
    cfg, calls = env
    assert cli.run_once(cfg, interactive=True, confirm=True) == 2
    out = capsys.readouterr().out
    assert "Resumen de la corrida" in out
    assert "Paso 2/3" in out and "Paso 3/3" in out
    assert "Listo" in out
    assert calls["bots"][0].searched == ["react", "node"]


def test_no_site_with_session_stops_before_searching(env, monkeypatch):
    cfg, calls = env
    monkeypatch.setattr(cli, "login_phase", lambda bots, **kw: [])
    assert cli.run_once(cfg, interactive=True, confirm=True) == 0
    assert calls["bots"][0].searched == []


def test_auto_launches_browser_when_missing(env, monkeypatch):
    cfg, calls = env
    monkeypatch.setattr(cli, "debugger_is_available", lambda addr: False)
    launched = []

    def fake_launch(browser, addr, profile, **kw):
        launched.append((browser, addr, profile))
        return True, "abierto"

    monkeypatch.setattr(cli, "launch_debug_browser", fake_launch)
    assert cli.run_once(cfg, interactive=True, confirm=True) == 2
    assert launched == [("brave", "127.0.0.1:9222", "session_data_brave")]


def test_no_launch_when_disabled(env, monkeypatch):
    cfg, calls = env
    with open(cfg, "a", encoding="utf-8") as f:
        f.write("auto_launch_browser: false\n")
    monkeypatch.setattr(cli, "debugger_is_available", lambda addr: False)
    monkeypatch.setattr(
        cli, "launch_debug_browser",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("no debe lanzar")),
    )
    assert cli.run_once(cfg) == 0
    assert calls["driver"] == 0


def test_non_interactive_has_no_summary(env, capsys):
    cfg, _ = env
    assert cli.run_once(cfg) == 2
    assert "Resumen de la corrida" not in capsys.readouterr().out
