"""Retos anti-bot: se detectan y se espera al usuario; nunca se resuelven solos."""
import pytest

import chambaflow.bots.base as base
from chambaflow.bots.base import ChallengeBlocked
from chambaflow.bots.computrabajo import BotComputrabajo
from chambaflow.bots.indeed import BotIndeed


class ChallengeDriver:
    """execute_script de detección devuelve los valores de `states` en orden."""

    def __init__(self, states, page_text="", dom_out=False):
        self.states = list(states)
        self.page_text = page_text
        self.dom_out = dom_out
        self.visited = []
        self.current_window_handle = "main"

    def get(self, url):
        self.visited.append(url)

    def execute_script(self, script, *args):
        if "titles" in script:
            return self.states.pop(0) if self.states else False
        if "offsetParent !== null));" in script:
            return self.dom_out
        return self.page_text


class UIRec:
    def __init__(self):
        self.events = []

    def __getattr__(self, name):
        return lambda *a, **k: self.events.append(name)


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    import chambaflow.login as login
    import chambaflow.ui as ui

    monkeypatch.setattr(base, "get_random_delay", lambda *a, **k: None)
    monkeypatch.setattr(login, "enter_pressed", lambda t: False)
    rec = UIRec()
    for name in ("challenge_waiting", "challenge_cleared", "challenge_blocked"):
        monkeypatch.setattr(ui, name, getattr(rec, name))
    return rec


def test_no_challenge_returns_immediately():
    bot = BotIndeed(ChallengeDriver([False]))
    assert bot.wait_if_challenge() is True
    assert not bot.blocked


def test_non_interactive_challenge_blocks_site(_fast):
    bot = BotIndeed(ChallengeDriver([True]))
    with pytest.raises(ChallengeBlocked):
        bot.wait_if_challenge("buscar")
    assert bot.blocked
    assert _fast.events == ["challenge_blocked"]


def test_interactive_waits_until_user_solves(_fast):
    bot = BotIndeed(ChallengeDriver([True, True, True, False]))
    bot.interactive = True
    assert bot.wait_if_challenge("buscar") is True
    assert not bot.blocked
    assert _fast.events == ["challenge_waiting", "challenge_cleared"]


def test_interactive_timeout_blocks(monkeypatch, _fast):
    t = iter(range(0, 10_000, 100))
    monkeypatch.setattr(base.time, "monotonic", lambda: next(t))
    bot = BotIndeed(ChallengeDriver([True] * 100))
    bot.interactive = True
    bot.challenge_wait_min = 5
    with pytest.raises(ChallengeBlocked):
        bot.wait_if_challenge()
    assert bot.blocked


def test_blocked_site_skips_next_keywords():
    bot = BotIndeed(ChallengeDriver([]))
    bot.blocked = True
    assert bot.search_and_apply("react", "cv.pdf", 5) == 0
    assert bot.driver.visited == []


def test_search_stops_cleanly_on_unsolved_challenge():
    bot = BotIndeed(ChallengeDriver([True]))
    assert bot.search_and_apply("react", "cv.pdf", 5) == 0
    assert bot.blocked


def test_is_logged_in_none_when_challenge_unsolved():
    bot = BotIndeed(ChallengeDriver([True], page_text="iniciar sesión"))
    assert bot.is_logged_in() is None
    assert bot.blocked


def test_computrabajo_login_detected_by_dom_button():
    # "Login" no está en las señales de texto: lo detecta [data-login-button-desktop].
    bot = BotComputrabajo(ChallengeDriver([False], page_text="buscar empleos crear cv login", dom_out=True))
    assert bot.is_logged_in() is False
    assert bot.LOGIN_URL.startswith("https://candidato.mx.computrabajo.com/acceso")
