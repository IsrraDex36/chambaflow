"""
PagedSearchMixin (bucle compartido de Computrabajo/Indeed) probado con un
sitio falso: sin Selenium real, solo el orden de filtros, dedupe, tope de
postulaciones y paginación.
"""
import pytest

import chambaflow.bots.base as base
from chambaflow.bots.base import BotBase, PagedSearchMixin
from chambaflow.bots.computrabajo import BotComputrabajo
from chambaflow.bots.indeed import BotIndeed


class FakeDriver:
    def __init__(self):
        self.visited = []
        self.current_window_handle = "main"

    def get(self, url):
        self.visited.append(url)


class FakeSite(PagedSearchMixin, BotBase):
    sitio = "Fake"
    ITEM_ID_KEY = "id"
    WAIT_CARD_SEL = ".card"

    def __init__(self, pages, apply_ok=True, **kw):
        super().__init__(FakeDriver(), controlled_mode=True, max_scan_per_keyword=50, **kw)
        self.pages = pages
        self.page = 0
        self.apply_ok = apply_ok
        self.clicked = []
        self.applied = []

    def _build_search_url(self, keyword):
        return f"https://fake/{keyword}"

    def _wait_for_cards(self, timeout=15):
        return True

    def _collect_job_items(self, limit):
        return self.pages[self.page][:limit]

    def _click_card(self, item_id, title):
        self.clicked.append(item_id)
        return True

    def _get_next_page_url(self):
        if self.page + 1 < len(self.pages):
            self.page += 1
            return f"https://fake/p{self.page + 1}"
        return None

    def _apply_item(self, cv_path, item_id, title, company, keyword):
        self.applied.append(item_id)
        if self.apply_ok:
            self._mark_applied_signature(title, company)
        return self.apply_ok


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr(base, "get_random_delay", lambda *a, **k: None)


def _item(i, title="Desarrollador React", company=None):
    return {"id": str(i), "title": title, "company": company or f"Empresa {i}"}


def test_applies_until_max_and_paginates():
    bot = FakeSite([[_item(1), _item(2)], [_item(3), _item(4)]])
    assert bot.search_and_apply("react", "cv.pdf", 3) == 3
    assert bot.applied == ["1", "2", "3"]
    assert bot.driver.visited == ["https://fake/react", "https://fake/p2"]


def test_irrelevant_titles_are_not_opened():
    bot = FakeSite(
        [[_item(1, "Contador Senior"), _item(2)]],
        filter_config={"include_title_must_contain_any": ["react"]},
    )
    assert bot.search_and_apply("react", "cv.pdf", 5) == 1
    assert bot.clicked == ["2"]


def test_duplicates_skipped_within_same_run_and_across_sites():
    state = {}
    other_site = FakeSite([[]], state=state)
    other_site._mark_applied_signature("Desarrollador React", "Acme")

    bot = FakeSite(
        [[_item(1, company="Acme"), _item(2, company="Beta"), _item(3, company="Beta")]],
        state=state,
    )
    assert bot.search_and_apply("react", "cv.pdf", 5) == 1
    assert bot.applied == ["2"]


def test_repeated_ids_across_pages_are_ignored():
    bot = FakeSite([[_item(1)], [_item(1)]])
    assert bot.search_and_apply("react", "cv.pdf", 5) == 1
    assert bot.applied == ["1"]


def test_failed_apply_does_not_count():
    bot = FakeSite([[_item(1), _item(2)]], apply_ok=False)
    assert bot.search_and_apply("react", "cv.pdf", 5) == 0
    assert bot.applied == ["1", "2"]


def test_dry_run_returns_simulated_count_without_scanning():
    bot = FakeSite([[_item(1)]], dry_run=True)
    assert bot.search_and_apply("react", "cv.pdf", 5) == 2
    assert bot.clicked == []


def test_exception_is_contained(monkeypatch):
    monkeypatch.setattr(base, "take_screenshot", lambda *a, **k: None)
    bot = FakeSite([[_item(1)]])

    def boom(limit):
        raise RuntimeError("DOM cambió")

    bot._collect_job_items = boom
    assert bot.search_and_apply("react", "cv.pdf", 5) == 0


def test_real_bots_build_search_urls():
    ct = BotComputrabajo(FakeDriver())
    assert ct._build_search_url("Desarrollador React!") == \
        "https://mx.computrabajo.com/trabajo-de-desarrollador-react"
    ind = BotIndeed(FakeDriver())
    assert ind._build_search_url("desarrollador react") == \
        "https://mx.indeed.com/jobs?q=desarrollador+react&l="


def test_indeed_skips_cards_without_quick_apply(capsys):
    ind = BotIndeed(FakeDriver())
    assert ind._skip_before_click({"quick_apply": False}, "X") is True
    assert ind._skip_before_click({"quick_apply": True}, "X") is False
