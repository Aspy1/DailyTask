# ruff: noqa: ANN002, ANN202
# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""fix-038 card replacement tests; pending verification on the host."""

import pytest
from PySide6.QtCore import QEvent
from shiboken6 import isValid

from src.services.data_manager import DataManager
from src.ui.widgets.schedule_view import ScheduleView


def _layout_widgets(view):
    layout = view._content_layout
    return [layout.itemAt(i).widget() for i in range(layout.count())]


@pytest.mark.parametrize("failure_period", [1, 2])
def test_factory_failure_preserves_old_layout_and_caches(qapp, sandbox, monkeypatch, failure_period) -> None:
    view = ScheduleView(DataManager(sandbox))
    assert len(view._slot_cards) >= 2
    old_cards = view._slot_cards.copy()
    old_hashes = view._slot_hashes.copy()
    old_layout = _layout_widgets(view)
    old_label = view._date_label.text()
    view._day_offset += 1
    factory = view._create_slot_card
    staged = []

    def fail_factory(period, *args):
        if period == failure_period:
            raise RuntimeError("synthetic card failure")
        card = factory(period, *args)
        staged.append(card)
        return card

    monkeypatch.setattr(view, "_create_slot_card", fail_factory)
    with pytest.raises(RuntimeError, match="synthetic card failure"):
        view._refresh_day(force=True)

    assert view._slot_cards == old_cards
    assert view._slot_hashes == old_hashes
    assert _layout_widgets(view) == old_layout
    assert view._date_label.text() == old_label
    qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert all(isValid(card) for card in old_cards.values())
    assert all(not isValid(card) for card in staged)

    monkeypatch.setattr(view, "_create_slot_card", factory)
    view._refresh_day(force=True)
    assert all(view._slot_cards[p] is not old for p, old in old_cards.items())
    expected = [view._slot_cards[p] for p in sorted(view._slot_cards)]
    assert [w for w in _layout_widgets(view) if w is not None] == expected


def test_incremental_refresh_replaces_only_changed_card(qapp, sandbox, monkeypatch) -> None:
    monkeypatch.setattr(ScheduleView, "_current_slot", lambda self: 0)
    dm = DataManager(sandbox)
    view = ScheduleView(dm)
    old_cards = view._slot_cards.copy()
    day = view._target_date.isoformat()
    dm.daily_logs.add_plan({"title": "synthetic plan", "time_slot": 1}, day)

    view._refresh_day()

    assert view._slot_cards[1] is not old_cards[1]
    assert all(view._slot_cards[p] is card for p, card in old_cards.items() if p != 1)
    expected = [view._slot_cards[p] for p in sorted(view._slot_cards)]
    assert [w for w in _layout_widgets(view) if w is not None] == expected

