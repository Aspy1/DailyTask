# ruff: noqa: ANN003, ANN201, ANN202
"""Wave three job w3-016 regressions; synthetic models and sandbox paths only."""

import json
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


@pytest.mark.parametrize("with_directory", [False, True])
def test_hint_timer_refreshes_injected_models_as_time_advances(
    qapp, sandbox, monkeypatch, with_directory,
):
    from src.services import hints
    from src.ui.widgets import hint_bar

    clock = [datetime(2026, 11, 28, 11, 39)]
    original = hints.today_hints
    calls = []

    def compute(data_dir, **kwargs):
        calls.append(kwargs)
        return original(data_dir, now=clock[0], **kwargs)

    read = Mock(side_effect=AssertionError("Injected models must avoid disk reads"))
    weather = Mock(return_value=({}, []))
    monkeypatch.setattr(hints, "read_json_safe", read)
    monkeypatch.setattr(hint_bar, "load_weather", weather)
    monkeypatch.setattr(hint_bar, "today_hints", compute)
    dm = SimpleNamespace(
        inventory=SimpleNamespace(items=[]),
        daily_logs=SimpleNamespace(get_plans=Mock(return_value=[])),
        courses=SimpleNamespace(get_courses_for_date=Mock(return_value=[])),
        expenses=SimpleNamespace(records=[], budget={"monthly": 0}),
    )
    bar = hint_bar.HintBar(sandbox if with_directory else None, dm)
    try:
        assert bar._refresh_timer.isActive()
        assert bar._refresh_timer.interval() == hint_bar.REFRESH_INTERVAL_MS
        bar.refresh()
        assert not hints.meal_hints(clock[0])
        before = {hint.key for hint in bar._hints}
        clock[0] = datetime(2026, 11, 28, 11, 40)
        bar._refresh_timer.timeout.emit()
        meal_keys = {hint.key for hint in hints.meal_hints(clock[0])}
        assert meal_keys and meal_keys.isdisjoint(before)
        assert meal_keys <= {hint.key for hint in bar._hints}
        assert len(calls) == 2
        assert calls[-1]["items"] is dm.inventory.items
        assert calls[-1]["records"] is dm.expenses.records
        assert calls[-1]["weather"] == ({}, [])
        assert weather.call_count == (2 if with_directory else 0)
        read.assert_not_called()
    finally:
        bar._refresh_timer.stop()
        bar._blink_timer.stop()
        bar.deleteLater()


def test_hint_bar_without_providers_stays_empty(qapp, monkeypatch):
    from src.ui.widgets import hint_bar

    compute = Mock(side_effect=AssertionError("No provider must stay empty"))
    monkeypatch.setattr(hint_bar, "today_hints", compute)
    bar = hint_bar.HintBar()
    try:
        assert not bar._refresh_timer.isActive()
        bar.refresh()
        assert bar._hints == []
        compute.assert_not_called()
    finally:
        bar.deleteLater()


def test_hint_bar_directory_only_keeps_its_provider(qapp, sandbox, monkeypatch):
    from src.ui.widgets import hint_bar

    weather = ({}, [])
    monkeypatch.setattr(hint_bar, "load_weather", Mock(return_value=weather))
    compute = Mock(return_value=[])
    monkeypatch.setattr(hint_bar, "today_hints", compute)
    bar = hint_bar.HintBar(sandbox)
    try:
        assert bar._refresh_timer.isActive()
        bar._refresh_timer.timeout.emit()
        compute.assert_called_once_with(sandbox, weather=weather)
    finally:
        bar._refresh_timer.stop()
        bar.deleteLater()


@pytest.mark.parametrize(("category", "kind", "expected"), [
    ("all", "course", True), ("all", "habit", True), ("all", "plan", True),
    ("study", "course", True), ("life", "course", False),
    ("life", "habit", True), ("study", "habit", False),
    ("study", "plan", False), ("life", "plan", True),
])
def test_filter_preserves_known_kinds_and_missing_plan(category, kind, expected):
    from src.ui.widgets.schedule_filter import visible

    assert visible(category, kind) is expected


@pytest.mark.parametrize("category", ["all", "study", "life"])
@pytest.mark.parametrize("kind", ["unknown", "", None])
def test_filter_rejects_unknown_kind_even_under_all(category, kind):
    from src.ui.widgets.schedule_filter import visible

    assert visible(category, kind, {"category": "study"}) is False


@pytest.mark.parametrize("category", ["unknown", "", None])
@pytest.mark.parametrize("kind", ["course", "habit", "plan"])
def test_filter_rejects_unknown_category(category, kind):
    from src.ui.widgets.schedule_filter import visible

    assert visible(category, kind) is False


@pytest.mark.parametrize("category", ["study", "life"])
def test_filter_keeps_explicit_plan_category(category):
    from src.ui.widgets.schedule_filter import visible

    plan = {"course_name": "synthetic course", "category": category}
    assert visible(category, "plan", plan) is True
    opposite = "life" if category == "study" else "study"
    assert visible(opposite, "plan", plan) is False


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_web_json_rejects_nested_non_finite_numbers(value):
    from src.ui.widgets.week_web_prototype import _safe_json

    with pytest.raises(ValueError):
        _safe_json({"values": [value]})


@pytest.mark.parametrize("value", [object(), {"bad": {1, 2}}, {1: "non-string key"}])
def test_web_json_rejects_values_outside_its_data_contract(value):
    from src.ui.widgets.week_web_prototype import _safe_json

    with pytest.raises(TypeError):
        _safe_json(value)


def test_web_json_preserves_unicode_and_neutralizes_script_end():
    from src.ui.widgets.week_web_prototype import _safe_json

    value = {"title": "中文</script><img src=x>", "values": [None, True, 1, 2.5]}
    encoded = _safe_json(value)
    assert "中文" in encoded
    assert "<" not in encoded
    assert "\\u003c/script>" in encoded
    assert json.loads(encoded) == value


def test_web_json_depth_boundary_and_cycle_are_bounded():
    from src.ui.widgets import week_web_prototype as proto

    value = 0
    for _ in range(proto.MAX_JSON_DEPTH):
        value = [value]
    assert json.loads(proto._safe_json(value)) == value
    with pytest.raises(ValueError, match="depth"):
        proto._safe_json([value])
    cycle = []
    cycle.append(cycle)
    with pytest.raises(ValueError, match="depth"):
        proto._safe_json(cycle)


def test_web_json_limit_counts_escaped_utf8_bytes(monkeypatch):
    from src.ui.widgets import week_web_prototype as proto

    monkeypatch.setattr(proto, "MAX_JSON_BYTES", 8)
    assert len(proto._safe_json("<").encode("utf-8")) == 8
    with pytest.raises(ValueError, match="bytes"):
        proto._safe_json("a<")
    monkeypatch.setattr(proto, "MAX_JSON_BYTES", 5)
    assert json.loads(proto._safe_json("中")) == "中"
    monkeypatch.setattr(proto, "MAX_JSON_BYTES", 4)
    with pytest.raises(ValueError, match="bytes"):
        proto._safe_json("中")


def test_web_json_accepts_nested_json_data_and_tuples():
    from src.ui.widgets.week_web_prototype import _safe_json

    assert json.loads(_safe_json({"values": (None, False, 0)})) == {
        "values": [None, False, 0],
    }
