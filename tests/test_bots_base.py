import chambaflow.bots.base as base
from chambaflow.bots.occ import BotOCC


class FakeDriver:
    def __init__(self, page_text):
        self.page_text = page_text
        self.visited = []

    def get(self, url):
        self.visited.append(url)

    def execute_script(self, script):
        return self.page_text


class BrokenDriver:
    def get(self, url):
        raise RuntimeError("navegador cerrado")


def _bot(monkeypatch, page_text):
    monkeypatch.setattr(base, "get_random_delay", lambda *a, **k: None)
    return BotOCC(FakeDriver(page_text))


def test_is_logged_in_true_when_only_logged_in_signal(monkeypatch):
    bot = _bot(monkeypatch, "bienvenido juan | cerrar sesión | mis postulaciones")
    assert bot.is_logged_in() is True


def test_is_logged_in_false_when_only_logged_out_signal(monkeypatch):
    bot = _bot(monkeypatch, "inicia sesión para continuar | regístrate gratis")
    assert bot.is_logged_in() is False


def test_is_logged_in_none_when_ambiguous(monkeypatch):
    bot = _bot(monkeypatch, "vacantes de empleo en méxico")
    assert bot.is_logged_in() is None


def test_is_logged_in_none_when_both_signals_present(monkeypatch):
    # Pagina con banner "inicia sesion" residual pero tambien "cerrar sesion"
    # visible (ej. layout con ambos textos en el DOM): no confiar, marcar None.
    bot = _bot(monkeypatch, "cerrar sesión ... inicia sesión")
    assert bot.is_logged_in() is None


def test_is_logged_in_none_on_navigation_error(monkeypatch):
    monkeypatch.setattr(base, "get_random_delay", lambda *a, **k: None)
    bot = BotOCC(BrokenDriver())
    assert bot.is_logged_in() is None


def test_is_logged_in_none_when_no_login_check_url(monkeypatch):
    monkeypatch.setattr(base, "get_random_delay", lambda *a, **k: None)

    class BotSinLogin(base.BotBase):
        sitio = "SinLogin"

    bot = BotSinLogin(FakeDriver("cerrar sesión"))
    assert bot.is_logged_in() is None


class LoginDriver:
    def __init__(self, page_text, clicks=True, new_tab=False, challenge=False):
        self.challenge = challenge
        self.page_text = page_text
        self.clicks = clicks
        self.new_tab = new_tab
        self.window_handles = ["main"]
        self.switched = None
        self.visited = []

    def get(self, url):
        self.visited.append(url)

    def execute_script(self, script, *args):
        if "titles" in script:  # detección de reto anti-bot
            return self.challenge
        if "offsetParent !== null));" in script:  # LOGGED_OUT_CSS
            return False
        if args:  # búsqueda del link de login
            if self.clicks and self.new_tab:
                self.window_handles = ["main", "login"]
            return self.clicks
        return self.page_text

    @property
    def switch_to(self):
        drv = self

        class _S:
            def window(self, h):
                drv.switched = h
        return _S()


def test_current_page_login_state_does_not_navigate(monkeypatch):
    monkeypatch.setattr(base, "get_random_delay", lambda *a, **k: None)
    drv = LoginDriver("hola | cerrar sesión")
    bot = BotOCC(drv)
    assert bot.current_page_login_state() is True
    assert drv.visited == []


def test_open_login_page_clicks_link_and_follows_new_tab(monkeypatch):
    monkeypatch.setattr(base, "get_random_delay", lambda *a, **k: None)
    drv = LoginDriver("", clicks=True, new_tab=True)
    bot = BotOCC(drv)
    assert bot.open_login_page() is True
    assert drv.visited == [BotOCC.LOGIN_CHECK_URL]
    assert drv.switched == "login"


def test_open_login_page_uses_direct_url_when_defined(monkeypatch):
    monkeypatch.setattr(base, "get_random_delay", lambda *a, **k: None)

    class ConLoginUrl(BotOCC):
        LOGIN_URL = "https://example.test/login"

    drv = LoginDriver("")
    assert ConLoginUrl(drv).open_login_page() is True
    assert drv.visited == ["https://example.test/login"]


def test_open_login_page_false_when_no_link(monkeypatch):
    monkeypatch.setattr(base, "get_random_delay", lambda *a, **k: None)
    drv = LoginDriver("", clicks=False)
    assert BotOCC(drv).open_login_page() is False
