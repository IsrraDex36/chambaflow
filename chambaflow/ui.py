"""
Pantallas de consola de `chambaflow run`: menú de sitios, resumen de la
corrida con confirmación, encabezados de paso y mensajes de la fase de
inicio de sesión. Todo con rich (ya es dependencia); la lógica vive en
cli.py / login.py y aquí solo se dibuja.
"""
from __future__ import annotations

from typing import Optional

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

SITIOS_INFO = {
    "occ": ("OCC Mundial", "occ.com.mx"),
    "computrabajo": ("Computrabajo", "mx.computrabajo.com"),
    "indeed": ("Indeed", "mx.indeed.com · solo IndeedApply"),
}

TOTAL_STEPS = 3


def console() -> Console:
    # Se crea en cada llamada: así respeta el sys.stdout vigente (el tee de
    # chambaflow/logs.py copia también estas pantallas al log, sin colores).
    return Console(highlight=False)


def step(n: int, title: str, total: int = TOTAL_STEPS):
    c = console()
    c.print()
    c.rule(f"[bold]Paso {n}/{total} · {title}[/bold]", align="left", style="white")


def info(msg: str):
    console().print(f"  {msg}")


def ok(msg: str):
    console().print(f"  [green]✓[/green] {msg}")


def warn(msg: str):
    console().print(f"  [yellow]⚠[/yellow] {msg}")


def error(msg: str):
    console().print(f"  [red]✗[/red] {msg}")


# ─────────────────────────────────────────────
# Menú de sitios
# ─────────────────────────────────────────────

def choose_sitios(disponibles, preseleccionados) -> Optional[list[str]]:
    """
    Checkbox con los sitios; vienen marcados los de `sitios` en config.yaml.
    Devuelve la lista elegida, o None si se cancela (Ctrl+C) o no se marca
    ninguno (entonces se usa config.yaml).
    """
    try:
        import questionary
    except ImportError:
        warn("Instala 'questionary' para el menú: pip install questionary. Usando config.yaml.")
        return None

    preseleccionados = {str(s).lower() for s in (preseleccionados or [])}
    choices = []
    for s in disponibles:
        nombre, detalle = SITIOS_INFO.get(s, (s, ""))
        choices.append(
            questionary.Choice(
                title=f"{nombre:<13} {detalle}",
                value=s,
                checked=s in preseleccionados,
            )
        )
    try:
        seleccion = questionary.checkbox(
            "¿En qué sitios postulo?",
            choices=choices,
            instruction="(Espacio marca · Enter confirma)",
            qmark="›",
        ).ask()
    except (KeyboardInterrupt, EOFError):
        return None
    if not seleccion:
        if seleccion is not None:
            info("Nada marcado: se usa la lista 'sitios' de config.yaml.")
        return None
    return seleccion


# ─────────────────────────────────────────────
# Resumen + confirmación
# ─────────────────────────────────────────────

def show_run_summary(rows: list[tuple[str, str]], notes: list[str] = ()):
    table = Table.grid(padding=(0, 2))
    table.add_column(style="dim", justify="right", no_wrap=True)
    table.add_column()
    for label, value in rows:
        table.add_row(label, value)
    body = table
    if notes:
        from rich.console import Group

        body = Group(table, Text(""), *[Text(f"⚠ {n}", style="yellow") for n in notes])
    console().print(Panel(body, title="[bold]Resumen de la corrida[/bold]", border_style="white", padding=(1, 2), expand=False))


def confirm_start() -> bool:
    try:
        import questionary

        from chambaflow.logs import pause_capture

        with pause_capture():
            answer = questionary.confirm("¿Arranco?", default=True, qmark="›").ask()
        return bool(answer)
    except ImportError:
        return True
    except (KeyboardInterrupt, EOFError):
        return False


# ─────────────────────────────────────────────
# Fase de inicio de sesión (chambaflow/login.py)
# ─────────────────────────────────────────────

def _site(sitio: str) -> str:
    return f"[bold]{sitio}[/bold]"


def login_ok(sitio: str):
    ok(f"{_site(sitio)}: sesión iniciada.")


def login_unknown(sitio: str):
    warn(f"{_site(sitio)}: no pude confirmar la sesión; sigo de todas formas.")


def login_skipped(sitio: str, reason: str):
    error(f"{_site(sitio)}: se salta ({reason}).")


def login_retry(sitio: str):
    warn(f"{_site(sitio)}: todavía no veo la sesión iniciada. Termina de entrar y presiona Enter otra vez.")


def login_waiting(sitio: str, opened: bool, minutes: float):
    donde = (
        "Te abrí la pantalla de inicio de sesión en el navegador."
        if opened
        else "Abre la página del sitio en el navegador y entra a tu cuenta."
    )
    body = Text.assemble(
        (f"{donde}\n", ""),
        ("Inicia sesión a mano (captcha incluido). ", ""),
        ("Lo detecto solo", "bold"),
        (" cuando termines, o presiona ", ""),
        ("Enter", "bold"),
        (".\n", ""),
        (f"Espero hasta {minutes:.0f} min; si no, salto este sitio.", "dim"),
    )
    console().print(
        Panel(body, title=f"[bold]Inicia sesión en {sitio}[/bold]", border_style="yellow", padding=(1, 2), expand=False)
    )


def challenge_waiting(sitio: str, context: str, minutes: float):
    body = Text.assemble(
        (f"{sitio} pide verificar que eres una persona", "bold"),
        (f" (al {context})" if context else "", ""),
        (".\n", ""),
        ("Resuélvelo tú en la ventana del navegador. El bot no toca el reto.\n", ""),
        ("Sigo solo en cuanto desaparezca.\n", ""),
        (f"Espero hasta {minutes:.0f} min; si no, dejo {sitio} por hoy.", "dim"),
    )
    console().print(
        Panel(body, title="[bold]Verificación \"no soy un robot\"[/bold]", border_style="yellow",
              padding=(1, 2), expand=False)
    )


def challenge_cleared(sitio: str):
    ok(f"{_site(sitio)}: verificación resuelta, sigo.")


def challenge_blocked(sitio: str, reason: str):
    error(f"{_site(sitio)}: verificación anti-bot sin resolver ({reason}); dejo {sitio} por esta corrida.")


def final_summary(rows: list[tuple[str, str]]):
    table = Table.grid(padding=(0, 2))
    table.add_column(style="dim", justify="right", no_wrap=True)
    table.add_column()
    for label, value in rows:
        table.add_row(label, value)
    console().print(Panel(table, title="[bold]Listo[/bold]", border_style="green", padding=(1, 2), expand=False))
