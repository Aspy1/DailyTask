# ruff: noqa: ANN201, ANN202
"""Regressions for course markers and bounded week navigation."""

from datetime import date
from types import SimpleNamespace

import pytest

from src.models.semester import STATE_ACTIVE, STATE_EXPIRED, STATE_NONE
from src.ui.panels.course_panel import CoursePanel

MONDAY = date(2026, 11, 23)


def _marker_panel(value, source):
    task = {"title": "task", "due_date": value}
    exam = {"course_name": "exam", "exam_date": value}
    return SimpleNamespace(
        _week_monday=lambda _week: MONDAY,
        _dm=SimpleNamespace(
            tasks=SimpleNamespace(pending=[task] if source == "task" else []),
            exams=SimpleNamespace(exams=[exam] if source == "exam" else []),
            daily_logs=SimpleNamespace(get_plans=lambda _day: []),
        ),
    )


@pytest.mark.parametrize("source", ["task", "exam"])
@pytest.mark.parametrize("value", [
    None, "", 0, False, 1, True, 1.5,
    ["2026-11-23"], {"date": "2026-11-23"}, ("2026-11-23",),
    b"2026-11-23", MONDAY, "invalid", "2026-02-30",
])
def test_markers_ignore_invalid_date_values(source, value):
    panel = _marker_panel(value, source)

    assert CoursePanel._collect_markers(panel, 1) == {}


@pytest.mark.parametrize("source", ["task", "exam"])
@pytest.mark.parametrize("value", [
    "2026-11-23", "2026-11-23T12:30:00", "2026-11-23T12:30:00+08:00",
])
def test_markers_keep_iso_dates_and_datetimes(source, value):
    panel = _marker_panel(value, source)

    markers = CoursePanel._collect_markers(panel, 1)

    assert set(markers) == {1}
    assert len(markers[1]) == 1
    assert source in markers[1][0]


def test_markers_keep_plans_and_exclude_dates_outside_week():
    panel = _marker_panel("2026-11-30", "task")
    panel._dm.exams.exams = [{"course_name": "exam", "exam_date": "2026-11-22"}]
    panel._dm.daily_logs.get_plans = (
        lambda day: [{"title": "plan"}] if day == "2026-11-24" else []
    )

    markers = CoursePanel._collect_markers(panel, 1)

    assert set(markers) == {2}
    assert len(markers[2]) == 1
    assert "plan" in markers[2][0]


class _WeekPanel:
    _week_number = CoursePanel._week_number
    _prev_week = CoursePanel._prev_week
    _next_week = CoursePanel._next_week
    _go_today = CoursePanel._go_today

    def __init__(self, week, state=STATE_ACTIVE, total=20, offset=0) -> None:
        status = {"week": week, "state": state, "total_weeks": total}
        self._dm = SimpleNamespace(
            courses=SimpleNamespace(semester_status=lambda: status),
        )
        self._current_week_offset = offset
        self.displayed_weeks = []

    def _refresh(self):
        self.displayed_weeks.append(self._week_number)


@pytest.mark.parametrize("week, offset", [(1, 0), (10, -9), (20, -19)])
def test_repeated_previous_at_first_week_reverses_immediately(week, offset):
    panel = _WeekPanel(week, offset=offset)

    for _ in range(3):
        panel._prev_week()
    panel._next_week()

    assert panel.displayed_weeks == [1, 1, 1, 2]
    assert panel._current_week_offset == 2 - week


@pytest.mark.parametrize("week, offset", [(1, 19), (10, 10), (20, 0)])
def test_repeated_next_at_last_week_reverses_immediately(week, offset):
    panel = _WeekPanel(week, offset=offset)

    for _ in range(3):
        panel._next_week()
    panel._prev_week()

    assert panel.displayed_weeks == [20, 20, 20, 19]
    assert panel._current_week_offset == 19 - week


@pytest.mark.parametrize("state, expected", [(STATE_NONE, 2), (STATE_EXPIRED, 19)])
def test_boundary_navigation_uses_semester_state_fallback(state, expected):
    panel = _WeekPanel(None, state=state)
    forward = panel._next_week if state == STATE_EXPIRED else panel._prev_week
    backward = panel._prev_week if state == STATE_EXPIRED else panel._next_week

    for _ in range(3):
        forward()
    backward()

    assert panel.displayed_weeks[-1] == expected


def test_single_week_semester_stays_at_zero_offset():
    panel = _WeekPanel(1, total=1)

    panel._prev_week()
    panel._next_week()

    assert panel.displayed_weeks == [1, 1]
    assert panel._current_week_offset == 0


def test_go_today_resets_manual_week_offset():
    panel = _WeekPanel(10, offset=-9)

    panel._go_today()

    assert panel.displayed_weeks == [10]
    assert panel._current_week_offset == 0
