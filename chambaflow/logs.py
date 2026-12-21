"""
Log persistente de las corridas en logs/chambaflow.log (rotativo).

El bot ya escribe todo su progreso con print() (208 llamadas repartidas en
los bots). En vez de reescribirlas una por una, setup_logging() envuelve
sys.stdout: cada línea se sigue mostrando en consola igual que antes y,
además, se guarda con fecha/hora en el archivo de log. Así una corrida
desatendida del scheduler deja rastro para diagnosticar después.

Los errores inesperados se registran con traceback completo vía
log_exception() (en consola solo sale el mensaje corto).
"""
from __future__ import annotations

import logging
import os
import re
import sys
from contextlib import contextmanager
from logging.handlers import RotatingFileHandler

LOGGER_NAME = "chambaflow"
DEFAULT_LOG_DIR = "logs"
LOG_FILENAME = "chambaflow.log"
MAX_BYTES = 2 * 1024 * 1024  # 2 MB por archivo
BACKUP_COUNT = 5             # chambaflow.log.1 ... .5

# Secuencias de color/cursor que rich/questionary escriben en la terminal:
# en el archivo solo estorban.
_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")

logger = logging.getLogger(LOGGER_NAME)


class _TeeStream:
    """Pasa todo al stream original y copia cada línea completa al logger."""

    def __init__(self, stream, log):
        self._stream = stream
        self._log = log
        self._buffer = ""
        self.paused = False

    def write(self, data):
        written = self._stream.write(data)
        if self.paused:
            return written
        try:
            self._buffer += data
            while "\n" in self._buffer:
                line, self._buffer = self._buffer.split("\n", 1)
                line = _ANSI_RE.sub("", line).rstrip()
                if line.strip():
                    self._log.info(line)
        except Exception:
            # Un fallo del log nunca debe tumbar la corrida.
            self._buffer = ""
        return written

    def flush(self):
        self._stream.flush()

    def __getattr__(self, name):
        # isatty, fileno, encoding, etc.: rich y questionary los consultan
        # para decidir colores/ancho; deben ver la terminal real.
        return getattr(self._stream, name)


def setup_logging(log_dir: str | None = DEFAULT_LOG_DIR):
    """
    Activa el log a archivo. log_dir vacío/None lo desactiva. Idempotente:
    llamarlo dos veces no duplica líneas. Devuelve la ruta del log o None.
    """
    if not log_dir:
        return None
    os.makedirs(log_dir, exist_ok=True)
    path = os.path.abspath(os.path.join(log_dir, LOG_FILENAME))

    for h in logger.handlers:
        if isinstance(h, RotatingFileHandler) and h.baseFilename == path:
            return path

    handler = RotatingFileHandler(
        path, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False

    if not isinstance(sys.stdout, _TeeStream):
        sys.stdout = _TeeStream(sys.stdout, logger)
    return path


def log_exception(message: str):
    """Registra el traceback de la excepción en curso solo en el archivo."""
    file_handlers = [h for h in logger.handlers if isinstance(h, logging.FileHandler)]
    if not file_handlers:
        return
    record = logger.makeRecord(
        logger.name, logging.ERROR, __file__, 0, message, None, sys.exc_info()
    )
    for h in file_handlers:
        h.handle(record)


@contextmanager
def pause_capture():
    """
    Deja de copiar la consola al log mientras dura el bloque. Para prompts
    interactivos (questionary redibuja la pantalla con secuencias de cursor
    que en el archivo serían basura).
    """
    stream = sys.stdout
    if not isinstance(stream, _TeeStream):
        yield
        return
    stream.flush()
    previous, stream.paused = stream.paused, True
    try:
        yield
    finally:
        stream._buffer = ""
        stream.paused = previous
