import chambaflow.launcher as launcher
from chambaflow.launcher import build_launch_command, can_auto_launch, launch_debug_browser, parse_debugger_address


def test_parse_and_can_auto_launch():
    assert parse_debugger_address("127.0.0.1:9222") == ("127.0.0.1", 9222)
    assert can_auto_launch("127.0.0.1:9222")
    assert can_auto_launch("localhost:9333")
    assert not can_auto_launch("192.168.1.5:9222")
    assert not can_auto_launch("127.0.0.1")
    assert not can_auto_launch("")


def test_build_launch_command(tmp_path):
    cmd = build_launch_command("/bin/brave", 9222, str(tmp_path / "perfil"), "https://www.occ.com.mx/")
    assert cmd[0] == "/bin/brave"
    assert "--remote-debugging-port=9222" in cmd
    assert f"--user-data-dir={tmp_path / 'perfil'}" in cmd
    assert cmd[-1] == "https://www.occ.com.mx/"


def test_launch_waits_until_port_responds(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, "find_browser_path", lambda b: "/bin/brave")
    calls, answers = [], iter([False, False, True])
    ok, msg = launch_debug_browser(
        "brave", "127.0.0.1:9222", str(tmp_path / "perfil"),
        is_available=lambda addr: next(answers),
        popen=lambda cmd, **kw: calls.append((cmd, kw)),
        sleep=lambda s: None,
    )
    assert ok, msg
    assert len(calls) == 1
    assert (tmp_path / "perfil").is_dir()


def test_launch_times_out(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, "find_browser_path", lambda b: "/bin/brave")
    ok, msg = launch_debug_browser(
        "brave", "127.0.0.1:9222", str(tmp_path / "p"),
        is_available=lambda addr: False, popen=lambda cmd, **kw: None,
        sleep=lambda s: None, timeout_s=2,
    )
    assert not ok and "no respondió" in msg


def test_launch_refuses_remote_address(tmp_path):
    ok, msg = launch_debug_browser(
        "brave", "10.0.0.2:9222", str(tmp_path), is_available=lambda a: True,
        popen=lambda *a, **k: (_ for _ in ()).throw(AssertionError("no debe lanzar")),
    )
    assert not ok


def test_launch_without_browser_installed(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, "find_browser_path", lambda b: None)
    ok, msg = launch_debug_browser("brave", "127.0.0.1:9222", str(tmp_path), is_available=lambda a: False)
    assert not ok and "no se encontró" in msg
