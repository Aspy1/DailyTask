# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""Regression coverage for fix-016; run with the host project's dependencies."""

from types import SimpleNamespace

import pytest

from src.ui.widgets.course_table import CourseTable, _rgba, _slot_bounds


@pytest.mark.parametrize("slot", [
    None, [], 7,
    {"start": float("inf"), "end": 2},
    {"start": 1, "end": float("-inf")},
    {"start": float("nan"), "end": 2},
    {"start": True, "end": 2},
    {"start": 1, "end": False},
    {"start": 1.5, "end": 2},
    {"start": 1, "end": 2.5},
])
def test_slot_bounds_rejects_invalid_slot(slot) -> None:
    assert _slot_bounds(slot, 5) is None


@pytest.mark.parametrize("slot", [
    {"start": 2, "end": 8},
    {"start": "2", "end": "8"},
    {"start": 2.0, "end": 8.0},
])
def test_slot_bounds_keeps_integer_compatibility_and_clips_end(slot) -> None:
    assert _slot_bounds(slot, 5) == (1, 5, 2)


@pytest.mark.parametrize("course", [
    None, [],
    {"day_of_week": "Monday"},
    {"day_of_week": True},
    {"day_of_week": 1.5},
    {"day_of_week": float("inf")},
    {"day_of_week": float("nan")},
    {"day_of_week": 0},
    {"day_of_week": 8},
    {"day_of_week": 1, "time_slots": None},
    {"day_of_week": 1, "time_slots": 3},
    {"day_of_week": 1, "time_slots": "invalid"},
    {"day_of_week": 1, "time_slots": {"start": 1, "end": 2}},
])
def test_bad_course_does_not_hide_valid_course(course) -> None:
    table = SimpleNamespace(_period_count=5, _last_conflicts={})
    table._specs_for_course = lambda item, drawn: CourseTable._specs_for_course(
        table, item, drawn)
    valid = {"day_of_week": 2, "time_slots": [
        None, {"start": 1.5, "end": 3},
        {"start": 2, "end": 3, "location": "Room A"},
    ]}

    specs = CourseTable._chip_specs(table, [course, valid])

    assert len(specs) == 1
    assert specs[0]["key"] == (1, 1)
    assert specs[0]["end"] == 3
    assert specs[0]["location"] == "Room A"


def test_numeric_weekday_uses_normalized_conflict_key() -> None:
    table = SimpleNamespace(_period_count=5, _last_conflicts={(2, 1): []})
    seen = []
    table._conflict_spec = lambda day, cell: seen.append((day, cell)) or {"kind": "conflict"}
    course = {"day_of_week": "2", "time_slots": [{"start": 1, "end": 1}]}

    specs = CourseTable._specs_for_course(table, course, set())

    assert specs == [{"kind": "conflict"}]
    assert seen == [(1, (2, 1))]


@pytest.mark.parametrize("color", ["red", "#369", "#336699", "rgba(51,102,153,0.7)"])
def test_color_formats_apply_explicit_alpha(color) -> None:
    result = _rgba(color, 0.25)

    assert result.isValid()
    assert result.alphaF() == pytest.approx(0.25, abs=1 / 255)


@pytest.mark.parametrize("color", [
    "rgba(1,2,3,0..5)",
    "rgba(1,2,3,.)",
    "rgba(1,2,3,0.5)junk",
    "rgba(256,2,3,0.5)",
    "rgba(-1,2,3,0.5)",
    "rgba(1.5,2,3,0.5)",
    "rgba(1,2,3,1.5)",
    "rgba(1,2,3,-0.5)",
])
def test_invalid_rgba_returns_invalid_color(color) -> None:
    assert not _rgba(color).isValid()


@pytest.mark.parametrize("alpha", [-0.1, 1.1, float("inf"), float("nan")])
@pytest.mark.parametrize("color", ["red", "#369", "rgba(1,2,3,0.5)"])
def test_color_formats_reject_invalid_alpha(color, alpha) -> None:
    assert not _rgba(color, alpha).isValid()


def test_token_rgba_and_short_hex_keep_channels() -> None:
    assert _rgba("rgba(51,102,153,0.5)").getRgb() == (51, 102, 153, 127)
    assert _rgba("#369").getRgb() == (51, 102, 153, 255)


@pytest.mark.parametrize("color", [
    "rgba(1,2,3,1.5)",
    "rgba(256,2,3,0.5)",
    "rgba(1,2,3,0..5)",
    "rgba(1,2,3,0.5)junk",
    "not-a-color",
])
def test_explicit_alpha_does_not_accept_invalid_color(color) -> None:
    assert not _rgba(color, 0.5).isValid()


@pytest.mark.parametrize("color, expected", [
    ("rgba(0,255,0,0)", (0, 255, 0, 0)),
    ("rgba(255,0,255,1)", (255, 0, 255, 255)),
])
def test_rgba_accepts_channel_and_alpha_boundaries(color, expected) -> None:
    assert _rgba(color).getRgb() == expected
