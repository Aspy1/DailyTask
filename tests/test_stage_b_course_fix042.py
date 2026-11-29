# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""Course regressions for fix-042; await host environment verification."""

from copy import deepcopy

import pytest

from src.models.course import CourseModel


@pytest.fixture
def model(sandbox) -> CourseModel:
    return CourseModel(sandbox / "courses.json")


@pytest.mark.parametrize("slots", [
    None, [], [None], ["bad"], {"start": 2}, "bad", [{}],
    [{"start": None}], [{"start": float("inf")}],
    [{"start": float("-inf")}], [{"start": float("nan")}],
])
def test_day_query_sorts_malformed_slots_stably(model, slots) -> None:
    model._data["courses"] = [
        {"id": "late", "day_of_week": 1, "time_slots": [{"start": 3}]},
        {"id": "broken", "day_of_week": 1, "time_slots": slots},
        {"id": "early", "day_of_week": 1, "time_slots": [{"start": "2"}]},
        {"id": "missing", "day_of_week": 1},
    ]
    assert [course["id"] for course in model.get_courses_for_day(1, 1)] == [
        "broken", "missing", "early", "late",
    ]


@pytest.mark.parametrize("slots", [None, "bad", {}, [{"start": 1}, None]])
def test_add_course_rejects_slots_without_partial_changes(model, slots) -> None:
    course = {"name": "Candidate", "time_slots": slots}
    original = deepcopy(course)
    before = deepcopy(model.data)
    with pytest.raises(ValueError, match="time_slots"):
        model.add_course(course)
    assert course == original
    assert model.data == before


def test_add_course_owns_nested_copy_and_keeps_defaults(model) -> None:
    course = {"name": "Candidate", "location": "Room A",
              "time_slots": [{"start": 1, "end": 2},
                             {"start": 3, "end": 3, "location": "Room B"}],
              "weeks": {"start": 1, "end": 16}}
    original = deepcopy(course)
    course_id = model.add_course(course)
    stored = model.courses[0]
    assert course == original
    assert stored["id"] == course_id
    assert stored["week_parity"] == "all"
    assert stored["day_of_week"] == 1
    assert [slot["location"] for slot in stored["time_slots"]] == ["Room A", "Room B"]
    course["name"] = "Changed"
    course["time_slots"][0]["start"] = 9
    course["weeks"]["end"] = 2
    assert stored["name"] == "Candidate"
    assert stored["time_slots"][0]["start"] == 1
    assert stored["weeks"]["end"] == 16


def test_add_course_keeps_explicit_id_and_default_weeks(model) -> None:
    course = {"id": "c_042", "name": "Candidate"}
    assert model.add_course(course) == "c_042"
    assert model.courses[0]["weeks"] == {"start": 1, "end": 20}
    assert course == {"id": "c_042", "name": "Candidate"}


@pytest.mark.parametrize("schedules", [
    None, {}, "bad", [None, "bad", 3], [{"weeks": None}],
    [{"weeks": []}], [{"weeks": {"start": "bad"}}],
    [{"weeks": {"start": None}}], [{"weeks": {"start": True}}],
    [{"weeks": {"start": float("inf")}}],
    [{"weeks": {"end": float("nan")}}],
    [{"weeks": {"start": 5, "end": 2}}],
])
def test_teacher_skips_malformed_rotations(schedules) -> None:
    assert CourseModel.get_teacher({"teacher": "Fallback",
                                    "teacher_schedule": schedules}, 3) == "Fallback"


@pytest.mark.parametrize("week, expected", [(1, "Fallback"), (2, "123"),
                                         (4, "123"), (5, "Fallback"),
                                         (None, "Fallback")])
def test_teacher_normalizes_text_endpoints_and_names(week, expected) -> None:
    course = {"teacher": "Fallback", "teacher_schedule": [
        None, {"name": 123, "weeks": {"start": "2", "end": "4"}},
    ]}
    assert CourseModel.get_teacher(course, week) == expected


@pytest.mark.parametrize("teacher, expected", [(None, ""), (123, "123")])
def test_teacher_fallback_is_text(teacher, expected) -> None:
    assert CourseModel.get_teacher({"teacher": teacher}) == expected
