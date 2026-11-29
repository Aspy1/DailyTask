# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""fix-037 course rule regressions; await host environment verification."""

from copy import deepcopy

import pytest

from src.models.course_rules import is_active_week, slots_of


@pytest.mark.parametrize("course,week,active", [
    ({}, 2, True), ({"week_parity": "all"}, 2, True),
    ({"week_parity": "odd"}, 1, True), ({"week_parity": "odd"}, 2, False),
    ({"week_parity": "even"}, 1, False), ({"week_parity": "even"}, 2, True),
    ({"week_parity": " ODD "}, 1, True),
    ({"week_parity": " Even "}, 2, True),
])
def test_parity_defaults_and_normalized_enum(course, week, active) -> None:
    before = deepcopy(course)
    assert is_active_week(course, week) is active
    assert course == before


@pytest.mark.parametrize("parity", [None, "oddd", "", 1, {}, []])
def test_parity_rejects_explicit_invalid_values(parity) -> None:
    with pytest.raises(ValueError, match="week_parity"):
        is_active_week({"week_parity": parity}, 2)


@pytest.mark.parametrize("excluded,active", [
    (None, True), ([], True), ([2], False), (["2"], False),
    ([" 2 ", 2], False), ([1, "3"], True), ([2.0], False),
])
def test_excluded_weeks_normalize_without_changing_course(excluded, active) -> None:
    course = {"excluded_weeks": excluded}
    before = deepcopy(course)
    assert is_active_week(course, 2) is active
    assert course == before


@pytest.mark.parametrize("excluded", [
    2, "2", {}, True, [False], [None], ["two"], [2.5],
    [float("inf")], [float("nan")], [0], [-1],
])
def test_excluded_weeks_reject_bad_container_or_week(excluded) -> None:
    with pytest.raises(ValueError, match="excluded_weeks"):
        is_active_week({"excluded_weeks": excluded}, 2)


@pytest.mark.parametrize("slots", [
    [None], ["bad"], [2], [[]], [{"start": 1, "end": 1}, None],
    "bad", {"start": 1}, 2,
])
def test_slots_reject_malformed_structure_with_field_diagnostic(slots) -> None:
    course = {"time_slots": slots}
    before = deepcopy(course)
    with pytest.raises(ValueError, match="time_slots"):
        slots_of(course)
    assert course == before


@pytest.mark.parametrize("course", [{}, {"time_slots": None}, {"time_slots": []}])
def test_slots_keep_missing_or_empty_legacy_values(course) -> None:
    assert slots_of(course) == []


def test_slots_keep_closed_intervals_and_numeric_text() -> None:
    assert slots_of({"time_slots": [{"start": 1, "end": 1},
                                    {"start": "3", "end": "4"}]}) == [1, 3, 4]
