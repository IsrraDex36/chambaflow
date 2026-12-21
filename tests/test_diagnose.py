import pytest

import chambaflow.bots.base as base
import chambaflow.driver as driver_mod
from chambaflow.bots.base import BotBase, PagedSearchMixin
from chambaflow.diagnose import diagnose_bot, print_report


class FakeDriver:
    current_window_handle = "main"
    page_source = "<html></html>"

    def __init__(self):
        self.visited = []

    def get(self, url):
        self.visited.append(url)


class FakePaged(PagedSearchMixin, BotBase):
    sitio = "Fake"
    ITEM_ID_KEY = "id"
    WAIT_CARD_SEL = ".card"

    def __init__(self, items, detail):
        super().__init__(FakeDriver())
        self.items = items
        self.detail = detail
        self.applied = False

    def _build_search_url(self, keyword):
        return f"https://fake/{keyword}"

    def _wait_for_cards(self, timeout=15):
        return bool(self.items)

    def _collect_job_items(self, limit):
        return self.items

    def _click_card(self, item_id, title):
        return True

    def _get_detail_text(self):
        return self.detail

    def _apply_item(self, *a, **k):
        self.applied = True
        return True


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr(driver_mod, "get_random_delay", lambda *a, **k: None)
    monkeypatch.setattr(base, "get_random_delay", lambda *a, **k: None)


def test_paged_site_all_ok(capsys):
    bot = FakePaged([{"id": "1", "title": "Dev React", "company": "Acme"}], "x" * 200)
    report = diagnose_bot(bot, "react")
    assert report.ok
    assert not bot.applied
    print_report(report)
    assert "OK" in capsys.readouterr().out


def test_paged_site_without_cards_flags_problem():
    report = diagnose_bot(FakePaged([], ""), "react")
    assert not report.ok
    assert any(c.paso == "Leer cards" and c.ok is False for c in report.checks)


def test_short_description_flags_selector():
    bot = FakePaged([{"id": "1", "title": "Dev", "company": "Acme"}], "corto")
    report = diagnose_bot(bot, "react")
    assert not report.ok
    desc = [c for c in report.checks if c.paso == "Descripción"][0]
    assert desc.ok is False and "selector" in desc.detalle


def test_exception_in_step_is_reported_not_raised():
    bot = FakePaged([{"id": "1", "title": "Dev", "company": "Acme"}], "")

    def boom():
        raise RuntimeError("DOM cambió")

    bot._get_detail_text = boom
    report = diagnose_bot(bot, "react")
    desc = [c for c in report.checks if c.paso == "Descripción"][0]
    assert desc.ok is False and "DOM cambió" in desc.detalle


def test_save_html(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    bot = FakePaged([{"id": "1", "title": "Dev", "company": "Acme"}], "x" * 200)
    report = diagnose_bot(bot, "react", guardar_html=True)
    assert len(report.html_guardado) == 2
    assert all((tmp_path / p).is_file() for p in report.html_guardado)
