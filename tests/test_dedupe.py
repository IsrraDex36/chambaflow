from datetime import datetime, timedelta

from chambaflow.bots.base import normalize_signature
from chambaflow.bots.computrabajo import BotComputrabajo
from chambaflow.bots.indeed import BotIndeed
from chambaflow.bots.occ import BotOCC
from chambaflow.state import prune_seen_applications


def _days_ago(n):
    return (datetime.now() - timedelta(days=n)).strftime("%Y-%m-%d")


def test_signature_ignores_case_accents_and_spaces():
    assert normalize_signature("Desarrollador  React", "Acmé SA") == \
        normalize_signature("desarrollador react ", "ACME sa")


def test_dedupe_is_shared_across_sites():
    state = {}
    occ = BotOCC(None, state=state)
    indeed = BotIndeed(None, state=state)
    ct = BotComputrabajo(None, state=state)

    occ._mark_applied_signature("Dev React", "Acme")

    assert indeed._is_duplicate_recent("dev react", "ACME")
    assert ct._is_duplicate_recent("Dev React", "Acme")
    assert not ct._is_duplicate_recent("Dev React", "Otra")


def test_dedupe_respects_window():
    state = {"seen_applications": {normalize_signature("Dev", "Acme"): _days_ago(40)}}
    bot = BotIndeed(None, state=state, filter_config={"dedupe_days": 30})
    assert not bot._is_duplicate_recent("Dev", "Acme")
    bot = BotIndeed(None, state=state, filter_config={"dedupe_days": 60})
    assert bot._is_duplicate_recent("Dev", "Acme")


def test_dedupe_disabled_with_zero_days():
    state = {}
    bot = BotComputrabajo(None, state=state, filter_config={"dedupe_days": 0})
    bot._mark_applied_signature("Dev", "Acme")
    assert not bot._is_duplicate_recent("Dev", "Acme")


def test_skip_if_duplicate_prints_reason(capsys):
    state = {}
    bot = BotComputrabajo(None, state=state)
    bot._mark_applied_signature("Dev", "Acme")
    assert bot._skip_if_duplicate("Dev", "Acme") is True
    assert "Saltada" in capsys.readouterr().out
    assert bot._skip_if_duplicate("Otro", "Acme") is False


def test_prune_seen_applications():
    state = {"seen_applications": {
        "viejo|a": _days_ago(100),
        "nuevo|b": _days_ago(5),
        "roto|c": "no-es-fecha",
    }}
    assert prune_seen_applications(state, 30) == 2
    assert list(state["seen_applications"]) == ["nuevo|b"]


def test_prune_noop_without_state():
    assert prune_seen_applications({}, 30) == 0
