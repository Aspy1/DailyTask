# ruff: noqa: ANN201, ANN202
"""Course input regressions for w3-046; await host verification."""

from collections.abc import Iterator
from copy import deepcopy

import pytest

from src.models.course import CourseModel


@pytest.fixture
def model(sandbox):
    return CourseModel(sandbox / "courses.json")


@pytest.mark.parametrize("holidays", [{}, {"excluded": []}, {"makeup": {}}])
def test_holiday_fills_missing_nested_keys(model, holidays):
    model._data["holidays"] = deepcopy(holidays)
    model.add_holiday(["2026-06-05"], {"2026-06-13": 5})
    assert model.holidays == {
        "excluded": ["2026-06-05"], "makeup": {"2026-06-13": 5},
    }


def test_holiday_merges_and_deduplicates_without_aliasing(model):
    model._data["holidays"] = {
        "excluded": ["2026-06-05"], "makeup": {"2026-06-13": 5}, "note": "keep",
    }
    excluded = ["2026-06-05", "2026-06-06", "2026-06-06"]
    makeup = {"2026-06-13": "3"}
    model.add_holiday(excluded, makeup)
    excluded.append("2026-06-07")
    makeup["2026-06-13"] = 7
    assert model.holidays == {
        "excluded": ["2026-06-05", "2026-06-06"],
        "makeup": {"2026-06-13": 3}, "note": "keep",
    }


@pytest.mark.parametrize("bad", ["2026-02-30", "20260605", "2026-W23-5", "", True, None])
@pytest.mark.parametrize("field", ["excluded", "makeup"])
def test_holiday_rejects_invalid_dates_without_partial_changes(model, bad, field):
    before = deepcopy(model.data)
    excluded, makeup = ["2026-06-05"], {"2026-06-13": 5}
    if field == "excluded":
        excluded.append(bad)
    else:
        makeup[bad] = 5
    with pytest.raises(ValueError):
        model.add_holiday(excluded, makeup)
    assert model.data == before


@pytest.mark.parametrize("bad", [True, False, 0, 8, None, 3.0, "bad", "03"])
def test_holiday_rejects_invalid_weekday_atomically(model, bad):
    before = deepcopy(model.data)
    with pytest.raises(ValueError, match="day_of_week"):
        model.add_holiday(["2026-06-05"], {"2026-06-13": bad})
    assert model.data == before


@pytest.mark.parametrize("holidays", [
    None, [], {"excluded": None}, {"excluded": "bad"}, {"makeup": []},
    {"excluded": ["bad"]}, {"makeup": {"2026-06-13": True}},
])
def test_holiday_rejects_existing_malformed_data_atomically(model, holidays):
    model._data["holidays"] = holidays
    before = deepcopy(model.data)
    with pytest.raises(ValueError):
        model.add_holiday(["2026-06-05"], {"2026-06-13": 5})
    assert model.data == before


@pytest.mark.parametrize("excluded,makeup", [(None, {}), ({}, {}), ([], []), ([], None)])
def test_holiday_rejects_invalid_input_containers(model, excluded, makeup):
    before = deepcopy(model.data)
    with pytest.raises(ValueError):
        model.add_holiday(excluded, makeup)
    assert model.data == before


@pytest.mark.parametrize("existing", [{}, {"makeup": {"2026-06-05": 3}}])
def test_holiday_rejects_conflicting_excluded_and_makeup(model, existing):
    model._data["holidays"] = existing
    before = deepcopy(model.data)
    with pytest.raises(ValueError, match="conflict"):
        model.add_holiday(["2026-06-05"], {"2026-06-05": 5})
    assert model.data == before


def test_holiday_rejects_conflict_with_existing_excluded_date(model):
    model.add_holiday(["2026-06-05"], {})
    before = deepcopy(model.data)
    with pytest.raises(ValueError, match="conflict"):
        model.add_holiday([], {"2026-06-05": 5})
    assert model.data == before


class _BrokenDates(list):
    def __iter__(self) -> Iterator[str]:
        yield "2026-06-05"
        raise RuntimeError("date iteration failed")


class _BrokenMakeup(dict):
    def items(self):
        yield "2026-06-13", 5
        raise RuntimeError("makeup iteration failed")


@pytest.mark.parametrize("excluded,makeup", [(_BrokenDates(), {}), ([], _BrokenMakeup())])
def test_holiday_iteration_failure_keeps_original_state(model, excluded, makeup):
    before = deepcopy(model.data)
    original = model.holidays
    with pytest.raises(RuntimeError, match="iteration failed"):
        model.add_holiday(excluded, makeup)
    assert model.data == before
    assert model.holidays is original


@pytest.mark.parametrize("day", [3, "3"])
def test_course_create_normalizes_weekday_without_mutating_input(model, day):
    course = {"name": "Wednesday", "day_of_week": day}
    original = deepcopy(course)
    course_id = model.add_course(course)
    assert course == original
    assert type(model.courses[0]["day_of_week"]) is int
    assert [row["id"] for row in model.get_courses_for_day(3, 1)] == [course_id]
    assert model.get_courses_for_day(2, 1) == []


@pytest.mark.parametrize("day", [True, False, 0, 8, None, 3.0, "bad", "03"])
def test_course_create_rejects_invalid_weekday_atomically(model, day):
    before = deepcopy(model.data)
    with pytest.raises(ValueError, match="day_of_week"):
        model.add_course({"name": "Invalid", "day_of_week": day})
    assert model.data == before


def test_course_update_normalizes_weekday_and_preserves_input(model):
    course_id = model.add_course({"name": "Before", "day_of_week": 1})
    changes = {"name": "After", "day_of_week": "3"}
    assert model.update_course(course_id, changes) is True
    assert changes["day_of_week"] == "3"
    assert type(model.courses[0]["day_of_week"]) is int
    assert [row["id"] for row in model.get_courses_for_day(3, 1)] == [course_id]
    assert model.get_courses_for_day(1, 1) == []


@pytest.mark.parametrize("day", [True, 0, 8, "bad"])
def test_course_update_rejects_weekday_before_changing_other_fields(model, day):
    course_id = model.add_course({"name": "Before"})
    before = deepcopy(model.data)
    with pytest.raises(ValueError, match="day_of_week"):
        model.update_course(course_id, {"name": "After", "day_of_week": day})
    assert model.data == before
    assert model.update_course("missing", {"day_of_week": day}) is False


@pytest.mark.parametrize("day", [3, "3"])
def test_course_load_and_reload_normalize_legacy_weekday_without_writing(model, day):
    model._data["courses"] = [{"id": "legacy", "day_of_week": day}]
    model.save()
    raw = model.file_path.read_bytes()
    loaded = CourseModel(model.file_path)
    for _ in range(2):
        assert loaded.courses[0]["day_of_week"] == 3
        assert type(loaded.courses[0]["day_of_week"]) is int
        assert [row["id"] for row in loaded.get_courses_for_day(3, 1)] == ["legacy"]
        assert loaded.file_path.read_bytes() == raw
        loaded.reload()
    assert loaded.save() is True
    assert loaded.recovered_from is None


@pytest.mark.parametrize("day", [True, 0, 8, "bad"])
def test_course_legacy_invalid_weekday_is_preserved_and_diagnosed(model, caplog, day):
    model._data["courses"] = [{"id": "invalid", "day_of_week": day}]
    model.save()
    raw = model.file_path.read_bytes()
    with caplog.at_level("WARNING"):
        loaded = CourseModel(model.file_path)
        assert loaded.get_courses_for_day(1, 1) == []
    assert loaded.courses[0]["day_of_week"] == day
    assert type(loaded.courses[0]["day_of_week"]) is type(day)
    assert loaded.file_path.read_bytes() == raw
    assert "day_of_week" in caplog.text


def test_course_query_uses_same_weekday_normalization(model):
    model._data["courses"] = [{"id": "legacy", "day_of_week": "3"}]
    assert [row["id"] for row in model.get_courses_for_day(3, 1)] == ["legacy"]
    assert [row["id"] for row in model.get_courses_for_day("3", 1)] == ["legacy"]


def test_course_reload_normalizes_external_weekday_change(model):
    course_id = model.add_course({"day_of_week": 3})
    assert model.save() is True
    loaded = CourseModel(model.file_path)
    model._data["courses"][0]["day_of_week"] = "5"
    assert model.save() is True
    raw = model.file_path.read_bytes()
    loaded.reload()
    assert type(loaded.courses[0]["day_of_week"]) is int
    assert [row["id"] for row in loaded.get_courses_for_day(5, 1)] == [course_id]
    assert loaded.get_courses_for_day(3, 1) == []
    assert loaded.file_path.read_bytes() == raw
    assert loaded.save() is True


@pytest.mark.parametrize("day", [True, 0, 8, "bad"])
def test_course_query_rejects_invalid_weekday_argument(model, day):
    with pytest.raises(ValueError, match="day_of_week"):
        model.get_courses_for_day(day, 1)
