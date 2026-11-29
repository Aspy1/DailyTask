# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""Regression cases for fix-021; model writes stay inside sandbox."""

from copy import deepcopy
from datetime import date, datetime, timedelta

import pytest

from src.models.habit import HabitModel


def test_missing_id_does_not_block_pending_or_delete(sandbox) -> None:
    model = HabitModel(sandbox / "habits.json")
    invalid = {"name": "Legacy record without identity"}
    model.habits.append(invalid)
    hid = model.add_habit({"name": "Walk", "schedule": {"type": "daily"}})
    assert model.save() is True
    model.reload()

    assert [habit["id"] for habit in model.get_pending_today()] == [hid]
    assert model.delete_habit(hid) is True
    assert model.habits == [invalid]
    assert model.delete_habit(hid) is False


def test_postponed_datetime_respects_time_on_same_day() -> None:
    today = date.today().isoformat()
    future = (datetime.now() + timedelta(minutes=10)).isoformat()

    assert HabitModel._check_postponed({"postpone_until": future}, today) is False


def test_postponed_date_accepts_today_and_rejects_future() -> None:
    today = date.today()
    tomorrow = (today + timedelta(days=1)).isoformat()

    assert HabitModel._check_postponed({"postpone_until": today.isoformat()}, today.isoformat()) is True
    assert HabitModel._check_postponed({"postpone_until": tomorrow}, today.isoformat()) is False


def test_invalid_postponed_values_raise_clear_errors() -> None:
    today = date.today().isoformat()

    with pytest.raises(ValueError):
        HabitModel._check_postponed({"postpone_until": "not-a-date"}, today)
    with pytest.raises(TypeError):
        HabitModel._check_postponed({"postpone_until": 123}, today)


def test_expired_postponed_value_is_cleared() -> None:
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    habit = {"postpone_until": yesterday}

    assert HabitModel._check_postponed(habit, date.today().isoformat()) is None
    assert habit["postpone_until"] is None


@pytest.mark.parametrize("value", [0, -1, 1.5, True, False, None, "2"])
@pytest.mark.parametrize("start_date", [None, "2026-11-28"])
def test_interval_rejects_invalid_values(value, start_date) -> None:
    schedule = {"type": "interval", "value": value, "start_date": start_date}

    with pytest.raises(ValueError, match="positive integer"):
        HabitModel._is_active_by_interval(schedule, date(2026, 11, 28))


@pytest.mark.parametrize("unit", ["week", "month", "", None])
def test_interval_rejects_unsupported_units(unit) -> None:
    with pytest.raises(ValueError, match="unit"):
        HabitModel._is_active_by_interval({"value": 2, "unit": unit}, date(2026, 11, 28))


def test_interval_accepts_day_and_preserves_start_date_rules() -> None:
    today = date(2026, 11, 28)
    schedule = {"value": 2, "unit": "day", "start_date": today.isoformat()}

    assert HabitModel._is_active_by_interval(schedule, today) is True
    assert HabitModel._is_active_by_interval(schedule, today + timedelta(days=1)) is False
    assert HabitModel._is_active_by_interval(schedule, today + timedelta(days=2)) is True
    assert HabitModel._is_active_by_interval(schedule, today - timedelta(days=1)) is False
    assert HabitModel._is_active_by_interval({}, today) is True


@pytest.mark.parametrize("field", ["delay_hours", "duration_minutes"])
@pytest.mark.parametrize("value", [None, "2", -1, True, float("nan"), float("inf"), 1e30])
def test_add_template_rejects_invalid_timing_without_mutation(sandbox, field, value) -> None:
    model = HabitModel(sandbox / "habits.json")
    template = {"name": "Follow up", field: value}

    with pytest.raises((TypeError, ValueError, OverflowError)):
        model.add_template(template)

    assert model.attached_task_templates == []
    assert "id" not in template


@pytest.mark.parametrize("field", ["delay_hours", "duration_minutes"])
@pytest.mark.parametrize("value", [None, "2", -1, True, float("nan"), float("inf"), 1e30])
@pytest.mark.parametrize("existing_entry", [False, True])
def test_invalid_attached_timing_leaves_log_and_streak_unchanged(
    sandbox, field, value, existing_entry,
) -> None:
    model = HabitModel(sandbox / "habits.json")
    hid = model.add_habit({
        "name": "Walk", "streak": 3, "longest_streak": 5,
        "attached_tasks": [{"name": "Valid first", "delay_hours": 1}, {field: value}],
    })
    if existing_entry:
        model.log(hid, False, "Keep existing note")
    before = deepcopy(model.logs)

    with pytest.raises((TypeError, ValueError, OverflowError)):
        model.log(hid, True, "New note")

    assert model.logs == before
    assert model.habits[0]["streak"] == 3
    assert model.habits[0]["longest_streak"] == 5


def test_delay_beyond_datetime_range_is_rejected_before_mutation(sandbox) -> None:
    model = HabitModel(sandbox / "habits.json")
    template = {"name": "Too far away", "delay_hours": 1e8}

    with pytest.raises(ValueError, match="datetime range"):
        model.add_template(template)

    assert model.attached_task_templates == []
    hid = model.add_habit({"name": "Walk", "attached_tasks": [template]})
    with pytest.raises(ValueError, match="datetime range"):
        model.log(hid, True)

    assert model.logs == {}
    assert model.habits[0]["streak"] == 0
    assert model.habits[0]["longest_streak"] == 0


@pytest.mark.parametrize("timing", [{}, {"delay_hours": 0, "duration_minutes": 0},
                                     {"delay_hours": 1.5, "duration_minutes": 2.5}])
def test_valid_template_timing_generates_attached_task(sandbox, timing) -> None:
    model = HabitModel(sandbox / "habits.json")
    template = {"name": "Follow up", **timing}
    tid = model.add_template(template)
    hid = model.add_habit({"name": "Walk", "attached_tasks": [template]})
    before = datetime.now()

    attached = model.log(hid, True)
    after = datetime.now()
    delay = timedelta(hours=timing.get("delay_hours", 24))

    assert template["id"] == tid
    assert template["duration_minutes"] == timing.get("duration_minutes", 15)
    assert len(attached) == 1
    assert attached[0]["title"] == "Follow up"
    assert before + delay <= datetime.fromisoformat(attached[0]["due_date"]) <= after + delay
    assert model.is_done_today(hid) is True
    assert model.habits[0]["streak"] == 1


@pytest.mark.parametrize(("field", "value"), [
    ("schedule", None), ("schedule", []), ("schedule", "daily"),
    ("attached_tasks", None), ("attached_tasks", {}), ("attached_tasks", "invalid"),
    ("canceled_on", None), ("canceled_on", {}), ("canceled_on", "2026-11-28"),
])
def test_add_habit_rejects_invalid_container_fields_without_mutation(sandbox, field, value) -> None:
    model = HabitModel(sandbox / "habits.json")
    habit = {"name": "Walk", field: value}
    original = deepcopy(habit)

    with pytest.raises(TypeError, match=field):
        model.add_habit(habit)

    assert model.habits == []
    assert habit == original


@pytest.mark.parametrize("fields", [
    {}, {"schedule": {"type": "daily"}, "attached_tasks": [], "canceled_on": []},
])
def test_add_habit_accepts_missing_or_valid_container_fields(sandbox, fields) -> None:
    model = HabitModel(sandbox / "habits.json")
    hid = model.add_habit({"name": "Walk", **fields})

    assert [habit["id"] for habit in model.get_pending_today()] == [hid]
    assert model.habits[0]["attached_tasks"] == []
    assert model.habits[0]["canceled_on"] == []
