import io
import logging
import sys

import pytest

from chambaflow import logs


@pytest.fixture(autouse=True)
def _restore_logging():
    original_stdout = sys.stdout
    yield
    sys.stdout = original_stdout
    for h in list(logs.logger.handlers):
        logs.logger.removeHandler(h)
        h.close()


def _read(path):
    for h in logs.logger.handlers:
        h.flush()
    with open(path, encoding="utf-8") as f:
        return f.read()


def test_setup_logging_disabled_with_empty_dir():
    assert logs.setup_logging("") is None
    assert not logs.logger.handlers


def test_print_goes_to_console_and_file(tmp_path, capsys):
    path = logs.setup_logging(str(tmp_path / "logs"))
    print("Buscando: react")
    print("\x1b[1mcon color\x1b[0m")
    out = capsys.readouterr().out
    assert "Buscando: react" in out
    content = _read(path)
    assert "Buscando: react" in content
    assert "con color" in content
    assert "\x1b[" not in content


def test_setup_logging_is_idempotent(tmp_path):
    d = str(tmp_path / "logs")
    p1 = logs.setup_logging(d)
    p2 = logs.setup_logging(d)
    assert p1 == p2
    assert len(logs.logger.handlers) == 1
    print("una vez")
    assert _read(p1).count("una vez") == 1


def test_tee_keeps_partial_lines_until_newline():
    sink = io.StringIO()
    records = []

    class ListHandler(logging.Handler):
        def emit(self, record):
            records.append(record.getMessage())

    log = logging.getLogger("chambaflow.test_tee")
    log.addHandler(ListHandler())
    log.setLevel(logging.INFO)
    tee = logs._TeeStream(sink, log)
    tee.write("hola ")
    assert records == []
    tee.write("mundo\n")
    assert records == ["hola mundo"]
    assert sink.getvalue() == "hola mundo\n"


def test_log_exception_writes_traceback_only_to_file(tmp_path, capsys):
    path = logs.setup_logging(str(tmp_path / "logs"))
    try:
        raise ValueError("selector roto")
    except ValueError:
        logs.log_exception("fallo en corrida")
    assert "Traceback" not in capsys.readouterr().out
    content = _read(path)
    assert "fallo en corrida" in content
    assert "ValueError: selector roto" in content
