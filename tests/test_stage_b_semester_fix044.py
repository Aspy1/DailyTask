# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""fix-044 semester regressions; pending host verification."""

from datetime import date

import pytest

from src.models import semester as sem


def _semester(**overrides: object) -> dict:
    value = {"id": "s1", "start_date": "2026-09-21", "total_weeks": 16}
    value.update(overrides)
    return value


@pytest.mark.parametrize("field,code", [
    ("period_count", sem.ISSUE_PERIOD_OUT_OF_RANGE),
    ("exam_weeks", sem.ISSUE_EXAM_OUT_OF_RANGE),
])
@pytest.mark.parametrize("value", ["bad", " ", True, False, 1.5, -1, 99])
def test_optional_integer_rejects_supplied_invalid_values(field, code, value) -> None:
    assert sem.validate_semester(_semester(**{field: value})) == [code]


@pytest.mark.parametrize("field", ["period_count", "exam_weeks"])
@pytest.mark.parametrize("value", [None, ""])
def test_optional_integer_preserves_missing_values(field, value) -> None:
    assert sem.validate_semester(_semester(**{field: value})) == []
    assert sem.validate_semester(_semester()) == []


@pytest.mark.parametrize("field,value", [
    ("period_count", 1), ("period_count", 12),
    ("period_count", "5"), ("period_count", 5.0),
    ("exam_weeks", 0), ("exam_weeks", 6),
    ("exam_weeks", "1"), ("exam_weeks", 1.0),
])
def test_optional_integer_preserves_supported_values(field, value) -> None:
    assert sem.validate_semester(_semester(**{field: value})) == []


@pytest.mark.parametrize("value,expected,warning", [
    (None, sem.DEFAULT_PERIOD_COUNT, False),
    ("", sem.DEFAULT_PERIOD_COUNT, False),
    (0, sem.DEFAULT_PERIOD_COUNT, True),
    (-1, sem.DEFAULT_PERIOD_COUNT, True),
    (13, sem.DEFAULT_PERIOD_COUNT, True),
    (99, sem.DEFAULT_PERIOD_COUNT, True),
    ("bad", sem.DEFAULT_PERIOD_COUNT, True),
    (True, sem.DEFAULT_PERIOD_COUNT, True),
    (1.5, sem.DEFAULT_PERIOD_COUNT, True),
    (1, 1, False), (12, 12, False), ("12", 12, False), (5.0, 5, False),
])
def test_status_normalizes_period_count_with_its_warning(value, expected, warning) -> None:
    status = sem.semester_status(_semester(period_count=value), date(2026, 9, 21))
    assert status["period_count"] == expected
    assert (sem.ISSUE_PERIOD_OUT_OF_RANGE in status["issues"]) is warning
    assert status["state"] == sem.STATE_ACTIVE


@pytest.mark.parametrize("slots", [
    None, [], "bad", {"start": 1, "end": 1},
    [None], ["bad"], [1], [{}], [{"start": 1}],
    [{"start": "bad", "end": 2}], [{"start": True, "end": 2}],
    [{"start": 1.5, "end": 2}], [{"start": 0, "end": 1}],
    [{"start": 2, "end": 1}], [{"start": 1, "end": 6}],
])
def test_malformed_slots_report_an_issue_without_raising(slots) -> None:
    course = {"day_of_week": 1, "time_slots": slots}
    assert sem.validate_courses([course], 16, 5) == [sem.ISSUE_COURSE_SLOTS]


@pytest.mark.parametrize("period_count,expected", [
    (None, []), (5, []),
    (0, [sem.ISSUE_COURSE_SLOTS]), (-1, [sem.ISSUE_COURSE_SLOTS]),
])
def test_slot_upper_bound_distinguishes_unknown_from_invalid(period_count, expected) -> None:
    course = {"day_of_week": 1, "time_slots": [{"start": 1, "end": 1}]}
    assert sem.validate_courses([course], 16, period_count) == expected


def test_slots_preserve_closed_intervals_and_existing_overlap_policy() -> None:
    course = {"day_of_week": 1, "time_slots": [
        {"start": 1, "end": 1}, {"start": 1, "end": 2},
    ]}
    assert sem.validate_courses([course], 16, 5) == []


@pytest.mark.parametrize("total", [None, 16])
@pytest.mark.parametrize("weeks", [
    [], [1], "bad", 0, False,
    {"start": 1}, {"end": 2}, {"start": None, "end": 2},
    {"start": "bad", "end": 2}, {"start": 1, "end": "bad"},
    {"start": True, "end": 2}, {"start": 1, "end": 2.5},
    {"start": 3, "end": 2}, {"start": 0, "end": 2},
])
def test_bad_week_ranges_have_consistent_codes_and_names(weeks, total) -> None:
    course = {"name": "broken", "weeks": weeks, "day_of_week": 1,
              "time_slots": [{"start": 1, "end": 1}]}
    assert sem.validate_courses([course], total, 5) == [sem.ISSUE_COURSE_WEEKS]
    assert sem.courses_out_of_week_range([course], total) == ["broken"]


@pytest.mark.parametrize("total,expected", [(None, False), (16, True)])
def test_valid_week_range_only_uses_a_known_upper_bound(total, expected) -> None:
    course = {"id": "c1", "weeks": {"start": 1, "end": 17}, "day_of_week": 1,
              "time_slots": [{"start": 1, "end": 1}]}
    assert sem.validate_courses([course], total, 5) == ([sem.ISSUE_COURSE_WEEKS] if expected else [])
    assert sem.courses_out_of_week_range([course], total) == (["c1"] if expected else [])


@pytest.mark.parametrize("total", [None, 16])
@pytest.mark.parametrize("week_fields", [{}, {"weeks": None}, {"weeks": {}}])
def test_wholly_unspecified_week_ranges_keep_legacy_compatibility(total, week_fields) -> None:
    course = {"day_of_week": 1, "time_slots": [{"start": 1, "end": 1}], **week_fields}
    assert sem.validate_courses([course], total, 5) == []
    assert sem.courses_out_of_week_range([course], total) == []


@pytest.mark.parametrize("weeks", [
    {"start": 1, "end": 16}, {"start": "1", "end": "16"},
    {"start": 16, "end": 16},
])
def test_valid_week_boundaries_are_preserved(weeks) -> None:
    course = {"weeks": weeks, "day_of_week": 1, "time_slots": [{"start": 1, "end": 1}]}
    assert sem.validate_courses([course], 16, 5) == []
    assert sem.courses_out_of_week_range([course], 16) == []
