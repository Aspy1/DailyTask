# ruff: noqa: ANN002, ANN003, ANN202
# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""Fix-047 regressions; behavioral execution awaits the host environment."""

import logging
from copy import deepcopy
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from src.models.course import PERIOD_TIMES, schedule_date
from src.models.daily_log import DailyLogModel
from src.ui.components.main_workspace import MainWorkspace

DAY = "2026-11-28"


@pytest.mark.parametrize("plan", [
    None, [], "bad", {}, {"title": " "}, {"title": 3},
    {"title": "valid", "type": None}, {"title": "valid", "type": []},
    {"title": "valid", "type": " "},
    {"title": "valid", "time_slot": None},
    {"title": "valid", "time_slot": True},
    {"title": "valid", "time_slot": "3"},
    {"title": "valid", "time_slot": 1.5},
    {"title": "valid", "time_slot": 0},
    {"title": "valid", "time_slot": len(PERIOD_TIMES) + 1},
])
@pytest.mark.parametrize("existing", [False, True])
def test_invalid_plan_does_not_mutate_input_or_create_buckets(sandbox, plan, existing) -> None:
    model = DailyLogModel(sandbox / "daily_logs.json")
    if existing:
        model.add_plan({"title": "existing"}, DAY)
    before = deepcopy(model._data)
    original = deepcopy(plan)

    with pytest.raises(ValueError):
        model.add_plan(plan, DAY)

    assert model._data == before
    assert plan == original


@pytest.mark.parametrize("slot", [None, 1, len(PERIOD_TIMES)])
def test_plan_is_copied_without_changing_optional_fields(sandbox, slot) -> None:
    model = DailyLogModel(sandbox / "daily_logs.json")
    plan = {"title": "synthetic plan", "details": {"tags": ["original"]}}
    if slot is not None:
        plan["time_slot"] = slot
    original = deepcopy(plan)

    model.add_plan(plan, DAY)
    stored = model.get_plans(DAY)[0]

    assert plan == original
    assert stored == dict(original, type="custom")
    assert stored is not plan
    plan["title"] = "external change"
    plan["details"]["tags"].append("external change")
    assert stored == dict(original, type="custom")
    stored["details"]["tags"].append("internal change")
    assert plan["details"]["tags"] == ["original", "external change"]


@pytest.mark.parametrize("kind", ["custom", "course", "course_note", "study"])
def test_plan_preserves_explicit_type(sandbox, kind) -> None:
    model = DailyLogModel(sandbox / "daily_logs.json")
    model.add_plan({"title": "synthetic plan", "type": kind})
    assert model.get_today_plans() == [{"title": "synthetic plan", "type": kind}]


@pytest.mark.parametrize("amount", [None, "bad", {}, float("nan"), float("inf"), -float("inf")])
def test_invalid_saving_is_rejected_before_mutation(sandbox, amount) -> None:
    model = DailyLogModel(sandbox / "daily_logs.json")
    before = deepcopy(model._data)

    with pytest.raises((TypeError, ValueError)):
        model.add_saving(amount, day=DAY)

    assert model._data == before


def test_savings_totals_tolerate_legacy_amounts_without_rewriting(sandbox, caplog) -> None:
    path = sandbox / "daily_logs.json"
    model = DailyLogModel(path)
    today = schedule_date()
    day = today.isoformat()
    other_month = (today.replace(day=28) + timedelta(days=4)).replace(day=1)
    model._data["savings"] = {
        day: [{"amount": value} for value in ["12.50", 0.1, 0.2, None, "bad", "NaN", "Infinity", "-Infinity"]] + [{}],
        today.replace(day=1).isoformat(): [{"amount": "2.25"}],
        other_month.isoformat(): [{"amount": 1000}],
    }
    # Keep both entries when today happens to be the first of the month.
    model._data["savings"][day] = [
        {"amount": value} for value in ["12.50", 0.1, 0.2, None, "bad", "NaN", "Infinity", "-Infinity"]
    ] + [{}]
    sid = model.add_saving("1.25", day=day)
    assert model.get_savings(day)[-1]["id"] == sid
    assert model.get_savings(day)[-1]["amount"] == 1.25
    model.save()
    loaded = DailyLogModel(path)
    before = deepcopy(loaded._data)

    with caplog.at_level(logging.WARNING, logger="src.models.daily_log"):
        assert loaded.today_savings_total() == pytest.approx(14.05)
        expected_month = 14.05 if today.day == 1 else 16.30
        assert loaded.month_savings_total(today.year, today.month) == pytest.approx(expected_month)

    assert loaded._data == before
    assert any("saving" in record.getMessage().lower() for record in caplog.records)


@pytest.mark.parametrize("bad", [None, 3, "bad", [], {},
    {"item_type": "task", "item_name": "target"},
    {"item_type": "task", "item_date": DAY},
    {"item_name": "target", "item_date": DAY},
])
def test_reminder_lookup_and_delete_agree_after_malformed_entries(sandbox, bad, caplog) -> None:
    path = sandbox / "daily_logs.json"
    model = DailyLogModel(path)
    match = {"id": "one", "item_type": "task", "item_name": "target", "item_date": DAY}
    other = dict(match, id="other", item_name="other")
    model._data["reminders"] = [bad, match, other, dict(match, id="two")]
    model.save()
    model = DailyLogModel(path)
    before = deepcopy(model._data)

    with caplog.at_level(logging.WARNING, logger="src.models.daily_log"):
        assert model.find_reminder("task", "target", DAY) == match
        assert model._data == before
        assert model.delete_reminders_by_item("task", "target", DAY) == 2

    assert model.get_reminders() == [bad, other]
    after = deepcopy(model._data)
    assert model.find_reminder("task", "missing", DAY) is None
    assert model.delete_reminders_by_item("task", "missing", DAY) == 0
    assert model._data == after
    assert any("reminder" in record.getMessage().lower() for record in caplog.records)


def _record_hook(calls, failures, key):
    def hook(*args, **kwargs) -> None:
        calls.append((key, args, kwargs))
        if key in failures:
            raise RuntimeError(f"synthetic failure: {key}")
    return hook


def _dispatch_workspace(calls, failures):
    def panel(key):
        return SimpleNamespace(_refresh=_record_hook(calls, failures, key))

    return SimpleNamespace(
        _schedule_view=panel("schedule"),
        _slots={"tasks": SimpleNamespace(notify=_record_hook(calls, failures, "tasks"))},
        _built={"tasks": panel("duplicate"), "expenses": panel("expenses"), "routines": panel("routines")},
        _call_panel_hook=MainWorkspace._call_panel_hook,
        _refresh_panel=MainWorkspace._refresh_panel,
    )


@pytest.mark.parametrize("failed", ["schedule", "tasks", "expenses"])
def test_refresh_failure_does_not_stop_other_pages_or_later_batches(caplog, failed) -> None:
    calls, failures = [], {failed}
    workspace = _dispatch_workspace(calls, failures)

    with caplog.at_level(logging.ERROR, logger="src.ui.components.main_workspace"):
        MainWorkspace._apply_refresh(workspace, ["internal"])

    assert [key for key, _, _ in calls] == ["schedule", "tasks", "expenses", "routines"]
    assert calls[1][1:] == (("internal",), {"decided": True})
    assert any(failed in record.getMessage() and record.exc_info for record in caplog.records)
    failures.clear()
    calls.clear()
    caplog.clear()
    MainWorkspace._apply_refresh(workspace, ["internal"])
    assert [key for key, _, _ in calls] == ["schedule", "tasks", "expenses", "routines"]
    assert not caplog.records


def test_refresh_keeps_domain_filtering_and_coalescing() -> None:
    calls = []
    workspace = _dispatch_workspace(calls, set())
    MainWorkspace._apply_refresh(workspace, ["task", "task_status"])
    assert [key for key, _, _ in calls] == ["schedule", "tasks"]
    assert calls[1][1:] == (("task_status",), {"decided": True})
    calls.clear()
    MainWorkspace._apply_refresh(workspace, ["expense"])
    assert [key for key, _, _ in calls] == ["schedule", "tasks", "expenses"]
    assert calls[1][1:] == (("expense",), {"decided": False})


@pytest.mark.parametrize("failed", ["tasks", "routines", "_schedule_view"])
def test_theme_failure_is_isolated_for_slots_built_and_immediate_pages(caplog, failed) -> None:
    calls, failures, styles = [], {failed}, []

    def panel(key):
        return SimpleNamespace(refresh_theme=_record_hook(calls, failures, key))

    workspace = SimpleNamespace(
        _slots={"tasks": panel("tasks")},
        _built={"tasks": panel("duplicate"), "routines": panel("routines"), "expenses": panel("expenses")},
        _schedule_view=panel("_schedule_view"),
        _meal_panel=panel("_meal_panel"),
        _settings_panel=panel("_settings_panel"),
        _call_panel_hook=MainWorkspace._call_panel_hook,
        setStyleSheet=styles.append,
    )

    with caplog.at_level(logging.ERROR, logger="src.ui.components.main_workspace"):
        MainWorkspace.refresh_theme(workspace)

    expected = ["tasks", "routines", "expenses", "_schedule_view", "_meal_panel", "_settings_panel"]
    assert [key for key, _, _ in calls] == expected
    assert len(styles) == 1
    assert any(failed in record.getMessage() and record.exc_info for record in caplog.records)
    failures.clear()
    calls.clear()
    caplog.clear()
    MainWorkspace.refresh_theme(workspace)
    assert [key for key, _, _ in calls] == expected
    assert not caplog.records
