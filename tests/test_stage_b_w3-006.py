# ruff: noqa: ANN201
"""Exam validation and legacy-record regressions for w3-006."""

from copy import deepcopy
from datetime import date, timedelta

import pytest

from src.models.exam import ExamModel


@pytest.fixture
def exam_model(sandbox):
    return ExamModel(sandbox / "exams.json")


def test_add_exam_skips_malformed_legacy_records(exam_model):
    legacy = [None, "broken", 17, [], {}, {"id": "e_009"}]
    exam_model.exams.extend(deepcopy(legacy))

    eid = exam_model.add_exam({"course_name": "new", "exam_date": "2028-02-29"})

    assert eid == "e_010"
    assert exam_model.exams[:-1] == legacy
    assert exam_model.exams[-1]["course_name"] == "new"


@pytest.mark.parametrize("bad_record", [None, "broken", 17, [], {}, {"scope": "no id"}])
def test_update_exam_skips_unrelated_bad_records(exam_model, bad_record):
    eid = exam_model.add_exam({"course_name": "original"})
    exam_model.exams.insert(0, bad_record)

    assert exam_model.update_exam(eid, {"scope": "updated"}) is True
    assert exam_model.exams[1]["scope"] == "updated"
    assert exam_model.exams[0] == bad_record


@pytest.mark.parametrize("bad_record", [None, "broken", 17, [], {}, {"scope": "no id"}])
def test_delete_exam_skips_unrelated_bad_records(exam_model, bad_record):
    eid = exam_model.add_exam({"course_name": "target"})
    exam_model.exams.insert(0, bad_record)

    assert exam_model.delete_exam(eid) is True
    assert exam_model.exams == [bad_record]


def test_missing_exam_lookup_preserves_legacy_records(exam_model):
    exam_model.exams.extend([None, {}, {"id": "e_003"}])
    before = deepcopy(exam_model.exams)

    assert exam_model.update_exam("e_404", {"tags": "invalid"}) is False
    assert exam_model.delete_exam("e_404") is False
    assert exam_model.exams == before


@pytest.mark.parametrize("operation", ["add", "update"])
@pytest.mark.parametrize(("field", "invalid"), [
    ("course_name", None),
    ("course_name", 17),
    ("exam_date", None),
    ("exam_date", 20280101),
    ("exam_date", "9999-12-99"),
    ("exam_date", "2027-02-29"),
    ("scope", []),
    ("location", False),
    ("notes", {}),
    ("tags", None),
    ("tags", "one"),
    ("tags", [{"nested": "invalid"}]),
    ("tags", ["one", 17]),
])
def test_invalid_exam_fields_leave_model_unchanged(exam_model, operation, field, invalid):
    eid = exam_model.add_exam({"course_name": "original", "exam_date": "2028-02-29"})
    before = deepcopy(exam_model.exams)
    payload = {"course_name": "replacement", field: invalid}

    with pytest.raises(ValueError, match=field):
        if operation == "add":
            exam_model.add_exam(payload)
        else:
            exam_model.update_exam(eid, payload)

    assert exam_model.exams == before


def test_exam_tags_are_owned_by_the_model(exam_model):
    tags = ["initial"]
    eid = exam_model.add_exam({"tags": tags})
    tags.append("external")
    assert exam_model.exams[0]["tags"] == ["initial"]

    updated_tags = ["replacement"]
    assert exam_model.update_exam(eid, {"tags": updated_tags}) is True
    updated_tags.append("external update")
    assert exam_model.exams[0]["tags"] == ["replacement"]


def test_optional_exam_fields_and_iso_datetime_remain_supported(exam_model):
    eid = exam_model.add_exam({"course_name": "placeholder"})
    assert exam_model.exams[0]["exam_date"] == ""
    assert exam_model.exams[0]["tags"] == []
    assert exam_model.update_exam(eid, {"exam_date": "2028-02-29T09:30:00"}) is True
    assert exam_model.exams[0]["exam_date"] == "2028-02-29T09:30:00"
    assert exam_model.update_exam(eid, {"exam_date": ""}) is True


def test_upcoming_ignores_invalid_dates_and_sorts_same_day_times(exam_model):
    today = date.today()
    tomorrow = (today + timedelta(days=1)).isoformat()
    yesterday = (today - timedelta(days=1)).isoformat()
    day = today.isoformat()
    exam_model.exams.extend([
        {"id": "tomorrow", "exam_date": tomorrow},
        {"id": "late", "exam_date": day + "T23:59:59"},
        None,
        "broken",
        [],
        {},
        {"id": "bad-text", "exam_date": "9999-not-a-date"},
        {"id": "bad-day", "exam_date": "9999-12-99"},
        {"id": "null", "exam_date": None},
        {"id": "number", "exam_date": 99999999},
        {"id": "past", "exam_date": yesterday + "T23:59:59"},
        {"id": "legacy", "exam_date": day + " 12:00:00"},
        {"id": "early", "exam_date": day + "T00:00:01"},
        {"id": "date-only", "exam_date": day},
    ])
    before = deepcopy(exam_model.exams)

    assert [e["id"] for e in exam_model.get_upcoming()] == [
        "date-only", "early", "legacy", "late", "tomorrow",
    ]
    assert [e["id"] for e in exam_model.get_upcoming(3)] == ["date-only", "early", "legacy"]
    assert exam_model.exams == before
