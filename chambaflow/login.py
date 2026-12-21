"""
Fase de inicio de sesión antes de buscar (`chambaflow run`).

Para cada sitio elegido:
  1. revisa si ya hay sesión (BotBase.is_logged_in, navega al home);
  2. si no hay y la consola es interactiva, abre la pantalla de login en el
     navegador y ESPERA: detecta sola la sesión leyendo la página actual cada
     pocos segundos (sin navegar, para no borrar lo que el usuario escribe),
     o el usuario presiona Enter cuando termine;
  3. si se acaba el tiempo (login_wait_min) el sitio se salta.

Así se inicia sesión en todos los sitios al principio y el resto de la
corrida queda desatendida. Sin consola interactiva (scheduler en segundo
plano, salida redirigida) no se espera: el sitio sin sesión se salta como
antes.
"""
from __future__ import annotations

import sys
import time
from typing import Callable, Optional

POLL_SECONDS = 3.0


def enter_pressed(timeout: float) -> bool:
    """
    Espera hasta `timeout` segundos a que el usuario presione Enter, sin
    bloquear más que eso. True si lo presionó. No deja hilos colgados
    leyendo stdin (eso se robaría respuestas de prompts posteriores, como
    el s/N de profile.mode: revisar).
    """
    try:
        if sys.platform.startswith("win"):
            import msvcrt

            end = time.monotonic() + timeout
            while time.monotonic() < end:
                while msvcrt.kbhit():
                    if msvcrt.getwch() in ("\r", "\n"):
                        return True
                time.sleep(0.1)
            return False

        import select

        ready, _, _ = select.select([sys.stdin], [], [], timeout)
        if ready:
            sys.stdin.readline()
            return True
        return False
    except Exception:
        time.sleep(timeout)
        return False


def ensure_logged_in(
    bot,
    *,
    interactive: bool,
    timeout_s: float = 600,
    poll_s: float = POLL_SECONDS,
    wait_enter: Callable[[float], bool] = enter_pressed,
    now: Callable[[], float] = time.monotonic,
    ui=None,
) -> bool:
    """
    Devuelve True si se puede postular en `bot.sitio` (sesión confirmada o
    imposible de confirmar), False si hay que saltar el sitio.
    """
    if ui is None:
        from chambaflow import ui as ui_mod
        ui = ui_mod

    state = bot.is_logged_in()
    if getattr(bot, "blocked", False):
        # is_logged_in() se topó con un reto anti-bot y no se resolvió.
        return False
    if state is True:
        ui.login_ok(bot.sitio)
        return True
    if state is None:
        ui.login_unknown(bot.sitio)
        return True
    if not interactive:
        ui.login_skipped(bot.sitio, "no hay sesión y la consola no es interactiva")
        return False

    opened = bot.open_login_page()
    ui.login_waiting(bot.sitio, opened=opened, minutes=timeout_s / 60)

    deadline = now() + timeout_s
    while now() < deadline:
        if wait_enter(poll_s):
            # El usuario dice que ya entró: confirmar navegando al home.
            confirmed = bot.is_logged_in()
            if confirmed is True:
                ui.login_ok(bot.sitio)
                return True
            if confirmed is None:
                ui.login_unknown(bot.sitio)
                return True
            ui.login_retry(bot.sitio)
            bot.open_login_page()
            continue
        if bot.current_page_login_state() is True:
            ui.login_ok(bot.sitio)
            return True

    ui.login_skipped(bot.sitio, f"no se detectó sesión en {timeout_s / 60:.0f} min")
    return False


def login_phase(bots, *, interactive: bool, timeout_s: float = 600, ui=None) -> list:
    """Corre ensure_logged_in para cada bot y devuelve los que quedan listos."""
    ready = []
    for bot in bots:
        if ensure_logged_in(bot, interactive=interactive, timeout_s=timeout_s, ui=ui):
            ready.append(bot)
    return ready


def is_interactive(stream: Optional[object] = None) -> bool:
    stream = stream or sys.stdin
    try:
        return bool(stream.isatty())
    except Exception:
        return False
