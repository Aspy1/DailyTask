# ruff: noqa: ANN201
# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""fix-012: snapshot regressions; pytest execution awaits the host."""

from datetime import date
from types import SimpleNamespace

import pytest

from src.i18n import tr
from src.ui.widgets.schedule_snapshot import (
    course_lines,
    day_lines,
    free_slots_text,
    habit_lines,
    plan_lines,
)


@pytest.mark.parametrize(
    "raw_slots",
    [None, [None], [{}], [{"start": 2}], [{"end": 3}], ["bad"],
     {"start": 2, "end": 3}, "bad",
     [{"start": 1.5, "end": 3}], [{"start": 2, "end": float("inf")}],
     [{"start": float("nan"), "end": 3}], [{"start": True, "end": 3}],
     [{"start": 0, "end": 3}], [{"start": 3, "end": 2}]],
)
def test_bad_course_slots_do_not_break_other_courses(raw_slots) -> None:
    courses = [
        {"name": "occupied", "time_slots": [{"start": 1, "end": 1}]},
        {"name": "damaged", "time_slots": raw_slots},
    ]

    text = free_slots_text(courses, 4)

    assert "第1节" not in text
    assert all(f"第{period}节" in text for period in (2, 3, 4))
    assert "occupied" in "\n".join(course_lines(courses))


def test_mixed_slots_share_normalization_for_text_and_availability() -> None:
    courses = [{
        "name": "mixed",
        "time_slots": [None, {}, {"start": "2", "end": 3.0},
                       {"start": 1.5, "end": 4}],
    }]

    text = free_slots_text(courses, 4)

    assert "第1节" in text and "第4节" in text
    assert "第2节" not in text and "第3节" not in text
    assert "第2-3节" in "\n".join(course_lines(courses))


def test_occupied_range_is_bounded_by_visible_period_count() -> None:
    courses = [{"time_slots": [{"start": 2, "end": 10**30}]}]

    text = free_slots_text(courses, 4)

    assert "第1节" in text
    assert all(f"第{period}节" not in text for period in (2, 3, 4))


@pytest.fixture
def snapshot_dm():
    return SimpleNamespace(
        courses=SimpleNamespace(get_courses_for_date=lambda _day: []),
        habits=SimpleNamespace(habits=[], logs={}),
        daily_logs=SimpleNamespace(get_plans=lambda _day: []),
    )


def test_day_snapshot_survives_mixed_invalid_course_slots(snapshot_dm) -> None:
    courses = [{"name": "mixed", "time_slots": [None, {"start": "2", "end": 2}]}]
    snapshot_dm.courses.get_courses_for_date = lambda _day: courses
    day = date(2026, 11, 28)

    text = "\n".join(day_lines(snapshot_dm, day, "周六", day, 4))

    assert "mixed" in text and "第2-2节" in text
    assert "第1节" in text and "第2节(" not in text


def test_same_named_plans_expose_completion_identity_and_type() -> None:
    plans = [
        {"time_slot": 2, "title": "same", "done": True, "type": "study", "note": "private"},
        {"time_slot": 2, "title": "same", "done": False, "type": "custom"},
    ]

    lines = plan_lines(plans)

    assert f"[index=0; {tr('panel.task.col_done')}; type=study]" in lines[1]
    assert f"[index=1; {tr('panel.task.status_pending')}; type=custom]" in lines[2]
    assert "private" not in "\n".join(lines)
    assert plans[0]["done"] is True and plans[1]["done"] is False


@pytest.mark.parametrize("duration,expected", [(None, 30), (0, 0), (20, 20)])
def test_habit_null_fields_are_normalized_without_dropping_zero(duration, expected) -> None:
    text = "\n".join(habit_lines([{
        "id": None, "name": None, "reminder_time": None, "duration_minutes": duration,
    }]))

    assert "None" not in text
    assert f"({expected}分钟)" in text
    assert f"[id=?; {tr('panel.task.status_pending')}]" in text


def test_plan_null_fields_are_normalized() -> None:
    text = "\n".join(plan_lines([{"time_slot": None, "title": None, "type": None}]))

    assert "None" not in text and "第?节" in text
    assert "index=0" in text and "type=custom" in text


def test_habit_completion_uses_snapshot_date_without_mutating_habit(snapshot_dm) -> None:
    day = date(2026, 11, 28)
    tomorrow = date(2026, 11, 29)
    habit = {
        "id": "h_001", "name": "read", "duration_minutes": None,
        "schedule": {"type": "daily"},
    }
    snapshot_dm.habits.habits = [habit]
    snapshot_dm.habits.logs = {
        day.isoformat(): {"h_001": {"completed": True, "note": "private"}},
    }

    completed = "\n".join(day_lines(snapshot_dm, day, "周六", day, 4))
    pending = "\n".join(day_lines(snapshot_dm, tomorrow, "周日", day, 4))

    assert f"[id=h_001; {tr('panel.task.col_done')}]" in completed
    assert f"[id=h_001; {tr('panel.task.status_pending')}]" in pending
    assert "(30分钟)" in completed and "None" not in completed
    assert "private" not in completed and "done" not in habit
