# ruff: noqa: S105
# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""Regression coverage for fix-017; run on the host with project dependencies."""

import json

import pytest

from scripts.perf_week_web import instrument_week
from src.models.semester import MAX_PERIOD_COUNT
from src.ui.widgets import week_web_prototype as proto


@pytest.mark.parametrize("closing", ["</body>", "</BODY>", "</BoDy >", "</body\t>"])
def test_instrument_week_preserves_closing_body(closing: str) -> None:
    html = instrument_week("<html><body>week" + closing + "</html>", "ready-1")

    assert html.endswith(closing + "</html>")
    assert html.count("requestAnimationFrame(() => requestAnimationFrame(") == 1
    assert html.index("document.title") < html.index(closing)


def test_instrument_week_rejects_missing_body_marker() -> None:
    with pytest.raises(ValueError, match="</body>"):
        instrument_week("<html><body>week</html>", "ready-1")


def test_instrument_week_encodes_token_as_script_safe_json() -> None:
    token = "'\"\\\n</script><script>alert(1)</script>\u2028\u2029"
    html = instrument_week("<body>week</body>", token)
    assignment = html.split("document.title = ", 1)[1]
    decoded, end = json.JSONDecoder().raw_decode(assignment)

    assert decoded == token
    assert assignment[end:].startswith(";")
    assert html.lower().count("</script>") == 1
    assert "\\u003c/script>" in assignment
    assert "\u2028" not in assignment and "\u2029" not in assignment


@pytest.mark.parametrize("day", [None, "bad", 0, 8, 1.5, True,
                                 float("nan"), float("inf"), float("-inf")])
def test_append_course_skips_invalid_day(day: object) -> None:
    days = {number: [] for number in range(1, 8)}

    proto._append_course(days, {"day_of_week": day,
                               "time_slots": [{"start": 1, "end": 2}]})

    assert all(not slots for slots in days.values())


@pytest.mark.parametrize("slots", [None, {}, {"start": 1, "end": 2}, "bad", 4])
def test_append_course_skips_invalid_slot_collection(slots: object) -> None:
    days = {1: []}

    proto._append_course(days, {"day_of_week": 1, "time_slots": slots})

    assert days[1] == []


@pytest.mark.parametrize("bad_slot", [
    None, "bad", 0, [], {}, {"start": 1}, {"end": 2},
    {"start": "bad", "end": 2}, {"start": 1, "end": "bad"},
    {"start": 0, "end": 2}, {"start": -1, "end": 2},
    {"start": 3, "end": 2},
    {"start": 1, "end": MAX_PERIOD_COUNT + 1},
    {"start": 10**100, "end": 10**100},
    {"start": 1.5, "end": 2}, {"start": 1, "end": 2.5},
    {"start": True, "end": 2}, {"start": 1, "end": True},
    {"start": float("nan"), "end": 2}, {"start": float("inf"), "end": 2},
    {"start": float("-inf"), "end": 2},
    {"start": 1, "end": float("nan")}, {"start": 1, "end": float("inf")},
    {"start": 1, "end": float("-inf")},
])
def test_append_course_keeps_valid_slots_around_bad_slot(bad_slot: object) -> None:
    days = {1: []}
    course = {"name": "Course", "day_of_week": "1", "time_slots": [
        {"start": "1", "end": 2.0, "location": "A"}, bad_slot,
        {"start": MAX_PERIOD_COUNT, "end": MAX_PERIOD_COUNT, "location": "B"},
    ]}

    proto._append_course(days, course)

    assert days[1] == [
        {"start": 1, "end": 2, "title": "Course", "location": "A", "conflict": False},
        {"start": MAX_PERIOD_COUNT, "end": MAX_PERIOD_COUNT,
         "title": "Course", "location": "B", "conflict": False},
    ]
