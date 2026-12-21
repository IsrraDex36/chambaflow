"""
Diagnóstico de selectores contra la sesión real (`chambaflow diagnose`).

Los bots dependen del DOM de cada portal y no hay forma de probarlos sin
sesión iniciada. Este módulo recorre, en modo SOLO LECTURA, los mismos pasos
que usa cada bot antes de postular:

  1. abrir la búsqueda
  2. detectar cards del listado
  3. leer título/empresa de la primera card
  4. abrir esa card
  5. leer la descripción (lo que usa JobAnalyzer)

y reporta qué paso funcionó y cuál no. Nunca hace clic en "Postularme".
Con `guardar_html=True` guarda el HTML del listado y del detalle en
`diagnostico/` (gitignored) para usarlo como fixture de tests: revísalo antes
de subirlo a git, puede incluir tu nombre o datos de tu cuenta.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Optional

DIAG_DIR = "diagnostico"
MIN_DETAIL_CHARS = 80  # mismo umbral que JobAnalyzer para "descripción legible"


@dataclass
class Check:
    paso: str
    ok: Optional[bool]  # None = no aplica / no se pudo llegar a ese paso
    detalle: str = ""


@dataclass
class SiteReport:
    sitio: str
    url: str = ""
    checks: list[Check] = field(default_factory=list)
    html_guardado: list[str] = field(default_factory=list)

    def add(self, paso, ok, detalle=""):
        self.checks.append(Check(paso, ok, detalle))
        return ok

    @property
    def ok(self) -> bool:
        return all(c.ok is not False for c in self.checks) and any(c.ok for c in self.checks)


def _try(fn: Callable, default=None):
    try:
        return fn(), None
    except Exception as e:  # el diagnóstico nunca debe tronar a medias
        return default, f"{type(e).__name__}: {e}"


def _save_html(driver, sitio, nombre, report: SiteReport):
    os.makedirs(DIAG_DIR, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(DIAG_DIR, f"{sitio.lower()}_{nombre}_{stamp}.html")
    html, err = _try(lambda: driver.page_source, "")
    if err or not html:
        return
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    report.html_guardado.append(path)


def _preview(text, n=60):
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def _check_detail(bot, report: SiteReport):
    detail, err = _try(bot._get_detail_text, "")
    detail = detail or ""
    if err:
        return report.add("Descripción", False, err)
    ok = len(detail) >= MIN_DETAIL_CHARS
    return report.add(
        "Descripción",
        ok,
        f"{len(detail)} caracteres" + ("" if ok else f" (< {MIN_DETAIL_CHARS}: selector no encontró el panel)"),
    )


def diagnose_occ(bot, keyword, guardar_html=False) -> SiteReport:
    from chambaflow.driver import get_random_delay

    report = SiteReport(bot.sitio)
    report.url = f"https://www.occ.com.mx/empleos/de-{keyword.replace(' ', '-')}/"
    bot.search_url = report.url
    loaded = bot._safe_get(report.url)
    if not report.add("Abrir búsqueda", bool(loaded), report.url):
        return report
    get_random_delay(2.0, 3.0)
    _try(lambda: bot._scroll_to_load(target=5))

    ids, err = _try(lambda: bot._collect_job_ids(limit=5), [])
    if guardar_html:
        _save_html(bot.driver, bot.sitio, "listado", report)
    if not report.add("Cards del listado", bool(ids), err or f"{len(ids or [])} encontradas"):
        return report

    meta, err = _try(lambda: bot._read_card_meta(ids[0]), {})
    meta = meta or {}
    title = meta.get("title") or ""
    report.add(
        "Título/empresa de card",
        bool(title),
        err or f"{_preview(title)} — {_preview(meta.get('company') or '(sin empresa)', 30)}",
    )

    opened, err = _try(lambda: bot._click_card(ids[0], title), False)
    if not report.add("Abrir card", bool(opened), err or ""):
        return report
    if guardar_html:
        _save_html(bot.driver, bot.sitio, "detalle", report)

    _check_detail(bot, report)
    has_btn, err = _try(bot._has_apply_button, False)
    report.add("Botón Postularme visible", bool(has_btn), err or "(solo se detecta, no se hace clic)")
    return report


def diagnose_paged(bot, keyword, guardar_html=False) -> SiteReport:
    """Computrabajo e Indeed (PagedSearchMixin)."""
    from chambaflow.driver import get_random_delay

    report = SiteReport(bot.sitio)
    url, err = _try(lambda: bot._build_search_url(keyword), "")
    report.url = url or ""
    bot.search_url = report.url
    _, err = _try(lambda: bot.driver.get(report.url))
    if not report.add("Abrir búsqueda", err is None, err or report.url):
        return report
    get_random_delay(2.5, 4.0)
    _try(bot._on_page_loaded)

    cards, err = _try(bot._wait_for_cards, False)
    report.add("Cards del listado (espera)", bool(cards), err or f"selector {bot.WAIT_CARD_SEL!r}")

    items, err = _try(lambda: bot._collect_job_items(limit=5), [])
    items = items or []
    if guardar_html:
        _save_html(bot.driver, bot.sitio, "listado", report)
    if not report.add("Leer cards", bool(items), err or f"{len(items)} leídas"):
        return report

    item = items[0]
    title = item.get("title") or ""
    report.add(
        "Título/empresa de card",
        bool(title),
        f"{_preview(title)} — {_preview(item.get('company') or '(sin empresa)', 30)}",
    )

    opened, err = _try(lambda: bot._click_card(item[bot.ITEM_ID_KEY], title), False)
    if not report.add("Abrir card", bool(opened), err or ""):
        return report
    if guardar_html:
        _save_html(bot.driver, bot.sitio, "detalle", report)

    _check_detail(bot, report)
    return report


def diagnose_bot(bot, keyword, guardar_html=False) -> SiteReport:
    from chambaflow.bots.base import PagedSearchMixin

    if isinstance(bot, PagedSearchMixin):
        return diagnose_paged(bot, keyword, guardar_html)
    return diagnose_occ(bot, keyword, guardar_html)


def print_report(report: SiteReport):
    icon = {True: "✓", False: "✗", None: "·"}
    print(f"\n[{report.sitio}] {report.url}")
    width = max((len(c.paso) for c in report.checks), default=10)
    for c in report.checks:
        print(f"  {icon[c.ok]} {c.paso.ljust(width)}  {c.detalle}")
    for path in report.html_guardado:
        print(f"  HTML guardado: {path}")
    print(f"  Resultado: {'OK' if report.ok else 'REVISAR SELECTORES'}")
