"""send_digest 防御性校验：坏注册表/日历/习惯日志不拖垮日报。"""

from datetime import date

import pytest

from scripts import send_digest


def test_find_current_semester_rejects_invalid_registry() -> None:
    assert send_digest._find_current_semester({}) is None
    assert send_digest._find_current_semester({"current_semester": "  "}) is None
    assert send_digest._find_current_semester(
        {"current_semester": "s1", "semesters": "bad"}) is None
    assert send_digest._find_current_semester(
        {"current_semester": "s1", "semesters": ["bad"]}) is None
    assert send_digest._find_current_semester(
        {"current_semester": "s1", "semesters": [{"id": ""}]}) is None
    assert send_digest._find_current_semester(
        {"current_semester": "s1", "semesters": [{"id": "s1"}, {"id": "s1"}]}) is None


def test_find_current_semester_returns_match() -> None:
    semester = {"id": "s1", "start_date": "2026-09-01"}
    data = {"current_semester": "s1", "semesters": [{"id": "s0"}, semester]}
    assert send_digest._find_current_semester(data) == semester


def test_digest_holidays_and_off_day_ignore_bad_entries() -> None:
    assert send_digest._digest_holidays({"holidays": "bad"}) == {}
    assert send_digest._is_off_day({"holidays": {"excluded": "bad"}}, date(2026, 11, 30)) is False
    assert send_digest._is_off_day(
        {"holidays": {"excluded": ["not-a-date", "2026-13-40"]}}, date(2026, 11, 30)) is False
    assert send_digest._is_off_day(
        {"holidays": {"excluded": ["2026-11-30"]}}, date(2026, 11, 30)) is True
    assert send_digest._is_off_day(
        {"holidays": {"excluded": ["2026-11-30T00:00:00"]}}, date(2026, 11, 30)) is False


@pytest.mark.parametrize(("makeup", "expected"), [
    ("bad", 1),
    ({"2026-11-30": "3"}, 3),
    ({"2026-11-30": "bad"}, 1),
    ({"2026-11-30": 0}, 1),
    ({"2026-11-30": 8}, 1),
    ({"2026-11-30": True}, 1),
    ({"2026-11-30": 7}, 7),
])
def test_effective_day_of_week_validates_makeup(makeup, expected) -> None:
    data = {"holidays": {"makeup": makeup}}
    assert send_digest._effective_day_of_week(data, date(2026, 11, 30)) == expected


def test_digest_course_slots_keeps_only_valid_starts() -> None:
    assert send_digest._digest_course_slots({"time_slots": "bad"}) == []
    slots = send_digest._digest_course_slots({"time_slots": [
        1, {"start": None}, {"start": "x"}, {"start": 0}, {"start": True},
        {"start": 2}, {"start": "1"},
    ]})
    assert [slot["start"] for slot in slots] == ["1", 2]


@pytest.mark.parametrize("habit, logs", [
    ({}, {}),
    ({"id": "h"}, []),
    ({"id": "h"}, {"2026-11-30": []}),
    ({"id": "h"}, {"2026-11-30": {"h": []}}),
    ({"id": "h"}, {"2026-11-30": {"h": {"completed": "yes"}}}),
])
def test_is_habit_done_today_treats_bad_shapes_as_unknown(habit, logs) -> None:
    assert send_digest.is_habit_done_today(habit, logs, date(2026, 11, 30)) is False


def test_is_habit_done_today_reads_boolean() -> None:
    logs = {"2026-11-30": {"h": {"completed": True}}}
    assert send_digest.is_habit_done_today({"id": "h"}, logs, date(2026, 11, 30)) is True


def test_course_time_range_ignores_bad_slots() -> None:
    assert send_digest._course_time_range([]) == ""
    assert send_digest._course_time_range([{"start": "x"}]) == ""
    assert send_digest._course_time_range([{"start": 1, "end": 2}]).startswith(" ")
