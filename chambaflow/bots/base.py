"""
Piezas compartidas entre bots de sitios de empleo.

- BotBase: atributos de __init__ y filtro de relevancia comunes a los tres
  bots (OCC, Computrabajo, Indeed).
- PagedSearchMixin: bucle de búsqueda paginada + espera de cards, común a
  Computrabajo e Indeed (los hooks cubren lo que difiere por sitio).
- WizardApplyMixin: helpers del flujo de postulación multi-paso ("wizard")
  que Computrabajo e Indeed comparten casi línea por línea (formulario
  in-page tras "Postularme" / "Apply"). OCC no lo usa: su flujo es un modal
  de un solo paso con DOM propio (ver cv_bot_occ.py / bots/occ.py).
"""
from __future__ import annotations

import os
import re
import time
import unicodedata
from datetime import datetime
from typing import Any, Optional

from selenium.common.exceptions import TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from chambaflow.driver import get_random_delay, take_screenshot
from chambaflow.analyzer import JobAnalyzer, log_analysis
from chambaflow.filters import RelevanceFilter


def _strip_accents(s: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn"
    )


def normalize_signature(title: str, company: str) -> str:
    """Firma título+empresa sin acentos/mayúsculas/espacios dobles, igual en los tres sitios."""
    def norm(s):
        s = _strip_accents((s or "").lower().strip())
        return re.sub(r"\s+", " ", s)
    return f"{norm(title)}|{norm(company)}"


# ─────────────────────────────────────────────
# Retos anti-bot ("no soy un robot", Cloudflare, hCaptcha, reCAPTCHA)
#
# El bot NO intenta resolverlos ni evitarlos: los detecta, avisa y espera a
# que el usuario los resuelva a mano en el navegador (como el login). Sin
# consola interactiva, o si pasa el tiempo, se deja de usar ese sitio en la
# corrida. Verificado en vivo (2026-12-21): Indeed responde con la página
# de Cloudflare "Verificación adicional requerida" (título "Un momento…")
# incluso en un Chrome normal sin automatizar.
# ─────────────────────────────────────────────

CHALLENGE_TEXTS = [
    "verificación adicional requerida",
    "additional verification required",
    "verifica que eres un ser humano",
    "verify you are human",
    "confirma que eres humano",
    "no soy un robot",
    "i'm not a robot",
    "checking your browser",
    "comprobando tu navegador",
]
CHALLENGE_TITLES = ["un momento", "just a moment", "attention required"]
CHALLENGE_CSS = (
    'iframe[src*="challenges.cloudflare.com"], [name="cf-turnstile-response"], '
    '#challenge-form, #challenge-stage, '
    'iframe[src*="hcaptcha.com"], iframe[src*="recaptcha"][src*="anchor"]'
)
CHALLENGE_WAIT_MIN_DEFAULT = 5


class ChallengeBlocked(Exception):
    """El sitio mostró un reto anti-bot y no se resolvió a tiempo."""


class BotBase:
    sitio = "Sitio"

    # Detección de sesión iniciada: heurística por texto de página (mismo
    # estilo que _detect_apply_page_type/_application_confirmed en los bots).
    # Cada subclase define su URL y sus señales; ver bots/occ.py, computrabajo.py,
    # indeed.py. Si no hay LOGIN_CHECK_URL, is_logged_in() no verifica nada (None).
    LOGIN_CHECK_URL: str = ""
    LOGGED_OUT_SIGNALS: list[str] = []
    LOGGED_IN_SIGNALS: list[str] = []
    # Para llevar al usuario a iniciar sesión (chambaflow/login.py): si hay
    # LOGIN_URL se abre directo; si no, se abre LOGIN_CHECK_URL y se hace
    # clic en el primer link/botón visible con alguno de LOGIN_LINK_TEXTS.
    # Buscar el link por texto sobrevive a cambios de URL del portal.
    LOGIN_URL: str = ""
    # Selectores CSS que, visibles, indican sesión NO iniciada (más fiables
    # que el texto cuando el botón dice algo genérico como "Login").
    LOGGED_OUT_CSS: list[str] = []
    LOGIN_LINK_TEXTS: list[str] = [
        "iniciar sesión", "inicia sesión", "ingresar", "ingresa", "acceder", "sign in",
    ]

    def __init__(
        self,
        driver,
        dry_run: bool = False,
        controlled_mode: bool = False,
        max_scan_per_keyword: int = 6,
        filter_config: Optional[dict[str, Any]] = None,
        postulaciones_csv: Optional[str] = None,
        profile: Optional[dict[str, Any]] = None,
        state: Optional[dict] = None,
    ):
        self.driver = driver
        # Lo activa cli.run_once cuando hay alguien en la consola: con eso los
        # retos anti-bot se esperan en vez de abandonar el sitio.
        self.interactive = False
        self.challenge_wait_min = CHALLENGE_WAIT_MIN_DEFAULT
        self.blocked = False  # True si un reto no se resolvió: el resto de la corrida salta el sitio
        self.dry_run = dry_run
        self.controlled_mode = controlled_mode
        self.max_scan_per_keyword = max(1, int(max_scan_per_keyword))
        self.search_url = ""
        self.postulaciones_csv = (postulaciones_csv or "").strip() or None
        self.relevance = RelevanceFilter(filter_config)
        # Análisis de la descripción completa contra el perfil (chambaflow/analyzer.py).
        self.analyzer = JobAnalyzer(profile)

        # Estado persistente entre ejecuciones (chambaflow_state.yaml). El
        # mismo dict lo comparten los tres bots de una corrida, así que
        # `seen_applications` deduplica también ENTRE sitios: si ya se
        # postuló a "Dev React — Acme" en OCC, se salta en Indeed.
        self.state = state if state is not None else {}
        self.seen_applications = self.state.setdefault("seen_applications", {})
        # No volver a postular a la misma vacante (título+empresa) si ya se hizo
        # dentro de esta ventana de días, aunque el sitio la liste con un id
        # nuevo (las agencias re-publican el mismo puesto cada pocos días).
        fc = filter_config or {}
        self.dedupe_days = max(0, int(fc.get("dedupe_days", 30)))

    def _is_relevant(self, title, keyword_low):
        return self.relevance.is_relevant(title, keyword_low)

    # ─────────────────────────────────────────────
    # DEDUPE (persistido entre ejecuciones y compartido entre sitios)
    # ─────────────────────────────────────────────

    def _is_duplicate_recent(self, title, company) -> bool:
        if self.dedupe_days <= 0:
            return False
        last = self.seen_applications.get(normalize_signature(title, company))
        if not last:
            return False
        try:
            last_date = datetime.strptime(str(last), "%Y-%m-%d")
        except ValueError:
            return False
        return (datetime.now() - last_date).days < self.dedupe_days

    def _mark_applied_signature(self, title, company):
        sig = normalize_signature(title, company)
        self.seen_applications[sig] = datetime.now().strftime("%Y-%m-%d")

    def _skip_if_duplicate(self, title, company) -> bool:
        """Imprime el motivo y devuelve True si la vacante debe saltarse por dedupe."""
        if not self._is_duplicate_recent(title, company):
            return False
        print(
            f"[{self.sitio}] Saltada (ya se postuló a vacante igual en algún sitio "
            f"hace <{self.dedupe_days}d): {title} — {company}"
        )
        return True

    def _get_detail_text(self) -> str:
        """Texto del panel de detalle de la vacante abierta. Cada bot lo sobreescribe."""
        return ""

    def _review_job(self, title, company="", keyword="", location="") -> bool:
        """
        Lee la descripción de la vacante abierta y decide si se postula.
        Registra cada decisión en profile.log_csv (analisis.csv) para auditar.
        Modos (profile.mode): auto | revisar (pregunta s/N) | analizar (nunca postula).
        """
        if not self.analyzer.enabled:
            return True
        try:
            description = self._get_detail_text() or ""
        except Exception as e:
            print(f"[{self.sitio}] No se pudo leer la descripción: {e}")
            description = ""

        analysis = self.analyzer.analyze(title, description, location)
        print(f"[{self.sitio}]   Análisis: {analysis.summary()}")
        print(f"[{self.sitio}]   Razones: {'; '.join(analysis.reasons)}")

        if not analysis.accept:
            decision, go = "Descartada", False
        elif self.analyzer.mode == "analizar":
            decision, go = "Apta (solo análisis)", False
        elif self.analyzer.mode == "revisar":
            try:
                ans = input(f"[{self.sitio}]   ¿Postular a '{title}' — {company}? [s/N]: ")
            except EOFError:
                ans = ""
            go = ans.strip().lower() in ("s", "si", "sí", "y", "yes")
            decision = "Aprobada manual" if go else "Rechazada manual"
        else:
            decision, go = "Apta", True

        if not self.dry_run:
            log_analysis(self.analyzer.log_csv, self.sitio, keyword, title, company, decision, analysis)
        return go

    def is_logged_in(self) -> Optional[bool]:
        """
        True/False si se pudo determinar por heurística de texto de página;
        None si no se pudo confirmar (sitio sin LOGIN_CHECK_URL, error de red,
        o página sin señales claras — no bloquea la corrida por sí solo).
        """
        if not self.LOGIN_CHECK_URL:
            return None
        try:
            self.driver.get(self.LOGIN_CHECK_URL)
            get_random_delay(1.5, 2.5)
            # Un reto anti-bot tapa la página (y suele decir "Iniciar sesión"
            # en el header): sin resolverlo no se puede saber nada.
            self.wait_if_challenge("revisar la sesión")
            page_text = self._current_page_text()
            dom_out = self._dom_logged_out()
        except ChallengeBlocked:
            return None
        except Exception as e:
            print(f"[{self.sitio}] No se pudo verificar sesión: {e}")
            return None
        return self._classify_login_text(page_text, dom_out)

    def _current_page_text(self) -> str:
        return (
            self.driver.execute_script(
                "return document.body ? document.body.innerText.toLowerCase() : '';"
            )
            or ""
        )

    def _dom_logged_out(self) -> bool:
        if not self.LOGGED_OUT_CSS:
            return False
        try:
            return bool(self.driver.execute_script(
                """
                return arguments[0].some(sel => [...document.querySelectorAll(sel)]
                    .some(el => el.offsetParent !== null));
                """,
                self.LOGGED_OUT_CSS,
            ))
        except Exception:
            return False

    def _classify_login_text(self, page_text: str, dom_logged_out: bool = False) -> Optional[bool]:
        has_in = any(s in page_text for s in self.LOGGED_IN_SIGNALS)
        has_out = dom_logged_out or any(s in page_text for s in self.LOGGED_OUT_SIGNALS)
        if has_in and not has_out:
            return True
        if has_out and not has_in:
            return False
        return None

    def current_page_login_state(self) -> Optional[bool]:
        """
        Como is_logged_in() pero SIN navegar: lee la página que el usuario
        tiene abierta. Se usa para detectar el login mientras el usuario
        escribe su contraseña (navegar ahí le borraría el formulario).
        """
        try:
            if self._challenge_present():
                return None
            return self._classify_login_text(self._current_page_text(), self._dom_logged_out())
        except Exception:
            return None

    # ─────────────────────────────────────────────
    # RETOS ANTI-BOT
    # ─────────────────────────────────────────────

    def _challenge_present(self) -> bool:
        try:
            return bool(self.driver.execute_script(
                """
                const [texts, titles, css] = arguments;
                const title = (document.title || '').toLowerCase();
                if (titles.some(t => title.startsWith(t))) return true;
                if (document.querySelector(css)) return true;
                const body = document.body ? document.body.innerText.toLowerCase().slice(0, 3000) : '';
                return texts.some(t => body.includes(t));
                """,
                CHALLENGE_TEXTS, CHALLENGE_TITLES, CHALLENGE_CSS,
            ))
        except Exception:
            return False

    def wait_if_challenge(self, context: str = "") -> bool:
        """
        Si hay un reto anti-bot en pantalla, espera a que el usuario lo
        resuelva a mano. True si no hay reto o se resolvió; si no, marca el
        sitio como bloqueado y lanza ChallengeBlocked.
        """
        if not self._challenge_present():
            return True
        from chambaflow import ui
        from chambaflow.login import enter_pressed

        if not self.interactive:
            ui.challenge_blocked(self.sitio, "no hay nadie en la consola para resolverlo")
            self.blocked = True
            raise ChallengeBlocked(self.sitio)

        ui.challenge_waiting(self.sitio, context, self.challenge_wait_min)
        deadline = time.monotonic() + self.challenge_wait_min * 60
        while time.monotonic() < deadline:
            enter_pressed(3.0)
            if not self._challenge_present():
                ui.challenge_cleared(self.sitio)
                get_random_delay(1.5, 2.5)  # Cloudflare redirige a la página original
                return True
        ui.challenge_blocked(self.sitio, f"no se resolvió en {self.challenge_wait_min:.0f} min")
        self.blocked = True
        raise ChallengeBlocked(self.sitio)

    def open_login_page(self) -> bool:
        """Lleva el navegador a la pantalla de inicio de sesión del sitio. True si lo logró."""
        try:
            if self.LOGIN_URL:
                self.driver.get(self.LOGIN_URL)
                return True
            if not self.LOGIN_CHECK_URL:
                return False
            self.driver.get(self.LOGIN_CHECK_URL)
            get_random_delay(1.5, 2.5)
            before = list(self.driver.window_handles)
            clicked = self.driver.execute_script(
                """
                const texts = arguments[0];
                const els = document.querySelectorAll('a, button, [role=button]');
                for (const el of els) {
                    const t = (el.innerText || el.textContent || '').trim().toLowerCase();
                    if (!t || t.length > 40) continue;
                    const r = el.getBoundingClientRect();
                    if (r.width === 0 || r.height === 0) continue;
                    if (texts.some(x => t.includes(x))) { el.click(); return true; }
                }
                return false;
                """,
                self.LOGIN_LINK_TEXTS,
            )
            if clicked:
                get_random_delay(1.0, 2.0)
                after = list(self.driver.window_handles)
                new_tabs = [h for h in after if h not in before]
                if new_tabs:  # el link abrió pestaña nueva (target=_blank)
                    self.driver.switch_to.window(new_tabs[-1])
            return bool(clicked)
        except Exception as e:
            print(f"[{self.sitio}] No se pudo abrir la página de inicio de sesión: {e}")
            return False


class PagedSearchMixin:
    """
    Bucle de búsqueda paginada que Computrabajo e Indeed compartían copiado
    casi línea por línea: abre la búsqueda, recorre cards nuevas por página,
    filtra (relevancia, dedupe, review de descripción) y postula.

    Lo que difiere por sitio entra por hooks; el orden de los pasos es el
    mismo que tenían ambos bots antes de unificar:
      _skip_before_click -> relevancia -> dedupe -> _click_card
      -> _skip_after_click -> _review_job -> _apply_item

    Requiere en la subclase: ITEM_ID_KEY, WAIT_CARD_SEL, _build_search_url,
    _collect_job_items, _click_card, _get_next_page_url, _apply_item.
    """

    ITEM_ID_KEY: str = ""     # clave del id de vacante en cada item ("oi", "jk")
    WAIT_CARD_SEL: str = ""   # selector cuya presencia indica que cargó el listado
    # Pausa (s) antes de abrir cada vacante. Ritmo de una persona leyendo
    # el listado: menos peticiones seguidas al sitio.
    JOB_DELAY: tuple[float, float] = (1.0, 2.0)

    # ── hooks (defaults = sin efecto) ──

    def _build_search_url(self, keyword: str) -> str:
        raise NotImplementedError

    def _on_page_loaded(self):
        """Tras cargar una página de resultados (Indeed guarda la ventana principal)."""

    def _page_summary_extra(self, new_items) -> str:
        """Texto extra para la línea 'Pág N: X cards (Y nuevas...)'."""
        return ""

    def _skip_before_click(self, item, title) -> bool:
        """True si la card se descarta sin abrirla (ej. Indeed sin IndeedApply)."""
        return False

    def _skip_after_click(self, title) -> bool:
        """True si, ya abierto el panel, la vacante se descarta (ej. apply externo)."""
        return False

    def _apply_item(self, cv_path, item_id, title, company, keyword) -> bool:
        raise NotImplementedError

    # ── espera de cards ──

    def _count_cards(self):
        try:
            return len(self.driver.find_elements(By.CSS_SELECTOR, self.WAIT_CARD_SEL))
        except Exception:
            return 0

    def _wait_for_cards(self, timeout=15):
        try:
            WebDriverWait(self.driver, timeout).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, self.WAIT_CARD_SEL))
            )
            get_random_delay(0.8, 1.5)
            return True
        except TimeoutException:
            # Antes: si el HTML decía "captcha"/"robot" dormía 30 s y se
            # rendía. Ahora se espera a que el usuario resuelva el reto.
            if self._challenge_present():
                self.wait_if_challenge("cargar el listado")
                return self._count_cards() > 0
            return False

    # ── entry point ──

    def search_and_apply(self, keyword, cv_path, max_apps):
        """
        Punto de entrada principal. Recorre páginas de resultados,
        filtra vacantes relevantes y aplica a cada una.
        """
        apps_done = 0
        keyword_low = (keyword or "").lower()
        self.search_url = self._build_search_url(keyword)

        if self.blocked:
            print(f"[{self.sitio}] Sitio en pausa por un reto anti-bot sin resolver; se salta '{keyword}'.")
            return 0

        try:
            print(f"[{self.sitio}] Buscando: {keyword}")
            self.driver.get(self.search_url)
            get_random_delay(2.5, 4.0)
            self.wait_if_challenge(f"buscar '{keyword}'")
            self._on_page_loaded()

            if self.dry_run:
                print(f"[{self.sitio}] [DRY-RUN] Simulando búsqueda...")
                return min(2, max_apps)

            max_scan = (
                self.max_scan_per_keyword
                if self.controlled_mode
                else max(30, max_apps * 8)
            )
            seen_ids: set[str] = set()
            page_num = 1

            while apps_done < max_apps:
                if not self._wait_for_cards():
                    print(f"[{self.sitio}] No se cargaron cards en pág {page_num}.")
                    break

                job_items = self._collect_job_items(limit=max_scan)
                new_items = [j for j in job_items if j[self.ITEM_ID_KEY] not in seen_ids]
                print(
                    f"[{self.sitio}] Pág {page_num}: "
                    f"{len(job_items)} cards ({len(new_items)} nuevas"
                    f"{self._page_summary_extra(new_items)})"
                )

                if not new_items:
                    print(f"[{self.sitio}] Sin nuevas vacantes en pág {page_num}.")
                    break

                for idx, item in enumerate(new_items):
                    if apps_done >= max_apps:
                        break

                    item_id = item[self.ITEM_ID_KEY]
                    title   = item.get("title") or "Sin título"
                    company = item.get("company") or ""
                    seen_ids.add(item_id)

                    if item.get("already_applied"):
                        print(f"[{self.sitio}] Ya postulado: {title}")
                        continue

                    if self._skip_before_click(item, title):
                        continue

                    if not self._is_relevant(title, keyword_low):
                        print(f"[{self.sitio}] Saltada (no relevante): {title}")
                        continue

                    if self._skip_if_duplicate(title, company):
                        continue

                    print(
                        f"[{self.sitio}] [{idx+1}/{len(new_items)}] "
                        f"{title} — {company}"
                    )

                    get_random_delay(*self.JOB_DELAY)
                    if not self._click_card(item_id, title):
                        print(f"[{self.sitio}] No se pudo abrir card: {title}")
                        continue

                    if self._skip_after_click(title):
                        continue

                    if not self._review_job(title, company, keyword, item.get("location") or ""):
                        continue

                    if self._apply_item(cv_path, item_id, title, company, keyword):
                        apps_done += 1

                if apps_done >= max_apps:
                    break

                # Ir a la siguiente página
                next_url = self._get_next_page_url()
                if not next_url:
                    print(f"[{self.sitio}] Sin página siguiente, fin.")
                    break

                page_num += 1
                self.driver.get(next_url)
                get_random_delay(2.0, 3.5)
                self.wait_if_challenge(f"pasar a la página {page_num}")
                self._on_page_loaded()

        except ChallengeBlocked:
            print(f"[{self.sitio}] Se deja de usar {self.sitio} en esta corrida (reto anti-bot sin resolver).")
        except Exception as e:
            take_screenshot(self.driver, f"{self.sitio.lower()}_main_error")
            print(f"[{self.sitio}] Error principal: {e}")

        print(f"[{self.sitio}] Postulaciones '{keyword}': {apps_done}")
        return apps_done


class WizardApplyMixin:
    """
    Requiere en la subclase: self.driver, self.sitio, y las constantes de
    clase CONTINUE_XPATHS / SUBMIT_XPATHS con los selectores propios del sitio.
    """

    CONTINUE_XPATHS: list[str] = []
    SUBMIT_XPATHS: list[str] = []

    def _has_visible_form_fields(self):
        try:
            els = self.driver.find_elements(
                By.CSS_SELECTOR,
                "input[type='radio'], select, input[type='text'], input[type='number'], textarea"
            )
            return any(e.is_displayed() for e in els)
        except Exception:
            return False

    def _get_input_label_or_aria(self, inp):
        """Obtiene contexto del input (label asociado o aria-label)."""
        try:
            inp_id = inp.get_attribute("id")
            if inp_id:
                labels = self.driver.find_elements(By.CSS_SELECTOR, f"label[for='{inp_id}']")
                if labels:
                    return labels[0].text or ""
            aria = inp.get_attribute("aria-label") or ""
            if aria:
                return aria
            parent = inp.find_elements(By.XPATH, "./ancestor::label[1]")
            if parent:
                return parent[0].text or ""
        except Exception:
            pass
        return ""

    def _get_radio_label(self, radio_el):
        try:
            radio_id = radio_el.get_attribute("id")
            if radio_id:
                labels = self.driver.find_elements(By.CSS_SELECTOR, f"label[for='{radio_id}']")
                if labels:
                    return labels[0].text or ""
            parent = radio_el.find_elements(By.XPATH, "./ancestor::label[1]")
            if parent:
                return parent[0].text or ""
        except Exception:
            pass
        return ""

    def _click_continue_button(self):
        for xp in self.CONTINUE_XPATHS:
            try:
                btn = self.driver.find_element(By.XPATH, xp)
                if btn.is_displayed():
                    self.driver.execute_script("arguments[0].click();", btn)
                    get_random_delay(1.0, 2.0)
                    return True
            except Exception:
                continue
        return False

    def _find_submit_button(self):
        for xp in self.SUBMIT_XPATHS:
            try:
                btn = self.driver.find_element(By.XPATH, xp)
                if btn.is_displayed():
                    return btn
            except Exception:
                continue
        return None

    def _click_submit_button(self):
        btn = self._find_submit_button()
        if btn:
            self.driver.execute_script("arguments[0].click();", btn)
            get_random_delay(1.5, 2.5)
            return True
        return False

    def _capture_apply_failure_debug(self, id_value=None, id_label="id", title=""):
        try:
            os.makedirs("screenshots", exist_ok=True)
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            prefix = self.sitio.lower()
            safe_id = re.sub(r"[^0-9A-Za-z_-]+", "_", str(id_value or "unknown"))
            safe_title = re.sub(r"[^0-9A-Za-z_-]+", "_", (title or "sin_titulo")).strip("_")[:50]

            page_path = take_screenshot(self.driver, f"{prefix}_fail_{safe_id}_{timestamp}")
            log_path = os.path.join("screenshots", f"{prefix}_apply_failures.log")

            with open(log_path, "a", encoding="utf-8") as f:
                f.write(
                    f"{datetime.now().isoformat()} | "
                    f"{id_label}={id_value or 'unknown'} | "
                    f"title={safe_title} | "
                    f"url={self.driver.current_url} | "
                    f"search={self.search_url} | "
                    f"page_shot={page_path}\n"
                )

            print(f"[{self.sitio}] Debug guardado ({id_label}={id_value}, page={page_path})")
        except Exception as e:
            print(f"[{self.sitio}] No se pudo guardar debug: {e}")
