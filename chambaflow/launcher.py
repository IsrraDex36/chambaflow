"""
Abre Brave/Chrome en modo depuración cuando `debugger_address` apunta a esta
máquina y no hay navegador escuchando. Antes el bot abortaba y había que
correr scripts/run_occ.sh (o abrir el navegador a mano con
--remote-debugging-port) antes de cada corrida.

Usa el mismo perfil que los scripts (`session_dir`, default
session_data_brave / session_data_chrome), así que las sesiones iniciadas
ahí se conservan entre corridas.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from typing import Callable, Optional

from chambaflow.browser_detect import find_browser_path

LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


def parse_debugger_address(address: str) -> tuple[str, Optional[int]]:
    host, _, port = (address or "").strip().rpartition(":")
    try:
        return host, int(port)
    except ValueError:
        return host, None


def can_auto_launch(debugger_address: str) -> bool:
    host, port = parse_debugger_address(debugger_address)
    return host in LOCAL_HOSTS and port is not None


def build_launch_command(browser_path: str, port: int, profile_dir: str, start_url: str = "") -> list[str]:
    cmd = [
        browser_path,
        f"--remote-debugging-port={port}",
        f"--user-data-dir={os.path.abspath(profile_dir)}",
        "--no-first-run",
        "--no-default-browser-check",
    ]
    if start_url:
        cmd.append(start_url)
    return cmd


def launch_debug_browser(
    browser: str,
    debugger_address: str,
    profile_dir: str,
    *,
    is_available: Callable[[str], bool],
    start_url: str = "",
    timeout_s: float = 20,
    popen=subprocess.Popen,
    sleep=time.sleep,
) -> tuple[bool, str]:
    """
    Lanza el navegador y espera a que el puerto de depuración responda.
    Devuelve (ok, mensaje). No lanza nada si la dirección no es local.
    """
    if not can_auto_launch(debugger_address):
        return False, f"'{debugger_address}' no es una dirección local; ábrelo a mano."
    browser = (browser or "chrome").strip().lower()
    path = find_browser_path(browser)
    if not path:
        return False, f"no se encontró {browser.capitalize()} instalado en este equipo."

    _, port = parse_debugger_address(debugger_address)
    os.makedirs(profile_dir, exist_ok=True)
    kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "stdin": subprocess.DEVNULL}
    if sys.platform.startswith("win"):
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        # Sesión propia: Ctrl+C en el bot no cierra el navegador.
        kwargs["start_new_session"] = True
    try:
        popen(build_launch_command(path, port, profile_dir, start_url), **kwargs)
    except OSError as e:
        return False, f"no se pudo abrir {browser.capitalize()}: {e}"

    waited = 0.0
    while waited < timeout_s:
        if is_available(debugger_address):
            return True, f"{browser.capitalize()} abierto en modo depuración ({debugger_address})."
        sleep(0.5)
        waited += 0.5
    return False, f"{browser.capitalize()} se abrió pero no respondió en {debugger_address} tras {timeout_s:.0f}s."
