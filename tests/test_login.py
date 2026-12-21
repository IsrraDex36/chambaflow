from chambaflow.login import ensure_logged_in, login_phase


class RecordingUI:
    def __init__(self):
        self.events = []

    def __getattr__(self, name):
        def record(sitio, *a, **k):
            self.events.append((name, sitio))
        return record


class FakeBot:
    sitio = "OCC"

    def __init__(self, home_states, page_states=None):
        # home_states: resultados sucesivos de is_logged_in() (navega al home)
        # page_states: resultados sucesivos de current_page_login_state() (no navega)
        self.home_states = list(home_states)
        self.page_states = list(page_states or [])
        self.login_opened = 0

    def is_logged_in(self):
        return self.home_states.pop(0) if self.home_states else False

    def current_page_login_state(self):
        return self.page_states.pop(0) if self.page_states else False

    def open_login_page(self):
        self.login_opened += 1
        return True


class Clock:
    def __init__(self, step):
        self.t = 0.0
        self.step = step

    def __call__(self):
        self.t += self.step
        return self.t


def _never(_timeout):
    return False


def test_already_logged_in_does_not_open_login():
    bot, ui = FakeBot([True]), RecordingUI()
    assert ensure_logged_in(bot, interactive=True, ui=ui, wait_enter=_never) is True
    assert bot.login_opened == 0
    assert ("login_ok", "OCC") in ui.events


def test_unknown_state_continues_like_before():
    bot, ui = FakeBot([None]), RecordingUI()
    assert ensure_logged_in(bot, interactive=True, ui=ui, wait_enter=_never) is True
    assert bot.login_opened == 0


def test_not_interactive_skips_without_waiting():
    bot, ui = FakeBot([False]), RecordingUI()
    assert ensure_logged_in(bot, interactive=False, ui=ui, wait_enter=_never) is False
    assert bot.login_opened == 0
    assert ("login_skipped", "OCC") in ui.events


def test_opens_login_and_detects_session_passively():
    bot, ui = FakeBot([False], page_states=[False, False, True]), RecordingUI()
    ok = ensure_logged_in(bot, interactive=True, ui=ui, wait_enter=_never, now=Clock(1), timeout_s=60)
    assert ok is True
    assert bot.login_opened == 1
    assert ui.events[0] == ("login_waiting", "OCC")
    assert ui.events[-1] == ("login_ok", "OCC")


def test_enter_confirms_by_checking_home():
    bot, ui = FakeBot([False, True]), RecordingUI()
    ok = ensure_logged_in(bot, interactive=True, ui=ui, wait_enter=lambda t: True, now=Clock(1), timeout_s=60)
    assert ok is True


def test_enter_without_session_retries_and_reopens_login():
    presses = iter([True, False, False])
    bot, ui = FakeBot([False, False], page_states=[False, True]), RecordingUI()
    ok = ensure_logged_in(
        bot, interactive=True, ui=ui, wait_enter=lambda t: next(presses, False),
        now=Clock(1), timeout_s=60,
    )
    assert ok is True
    assert ("login_retry", "OCC") in ui.events
    assert bot.login_opened == 2


def test_timeout_skips_site():
    bot, ui = FakeBot([False]), RecordingUI()
    ok = ensure_logged_in(bot, interactive=True, ui=ui, wait_enter=_never, now=Clock(30), timeout_s=60)
    assert ok is False
    assert ui.events[-1] == ("login_skipped", "OCC")


def test_login_phase_keeps_only_ready_bots():
    a, b = FakeBot([True]), FakeBot([False])
    b.sitio = "Indeed"
    ready = login_phase([a, b], interactive=False, ui=RecordingUI())
    assert ready == [a]
