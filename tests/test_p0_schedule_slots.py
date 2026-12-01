"""P0：课表格子构造对脏数据的隔离（有限整数、稀疏桶、None 结构）。"""

from math import inf, nan

from src.models.coerce import as_int
from src.ui.widgets.schedule_slots import add_course_to_slots, add_plan_to_slots


def _buckets(count: int = 6) -> dict[int, list[dict]]:
    return {i: [] for i in range(1, count + 1)}


def test_as_int_rejects_non_finite_and_fractional() -> None:
    assert as_int(inf) is None
    assert as_int(nan) is None
    assert as_int(3.7) is None
    assert as_int(True) is None
    assert as_int("3") == 3
    assert as_int(3.0) == 3


def test_add_course_skips_bad_slots_without_raising() -> None:
    buckets = _buckets()
    course = {"name": "math", "time_slots": [
        {"start": 1, "end": 2},
        {"start": 3.7, "end": 4},
        {"start": inf, "end": 4},
        {"start": nan, "end": 2},
        {"start": None, "end": 2},
        {"start": True, "end": 2},
        "not-a-slot",
    ]}

    add_course_to_slots(buckets, course)

    assert [item["name"] for item in buckets[1]] == ["math"]
    assert [item["name"] for item in buckets[2]] == ["math"]
    assert buckets[3] == [] and buckets[4] == []


def test_add_course_tolerates_missing_time_slots() -> None:
    buckets = _buckets()
    add_course_to_slots(buckets, {"name": "x", "time_slots": None})
    assert all(not items for items in buckets.values())


def test_sparse_bucket_does_not_raise_keyerror() -> None:
    sparse = {1: [], 3: []}
    add_course_to_slots(sparse, {"name": "c", "time_slots": [{"start": 1, "end": 3}]})
    add_plan_to_slots(sparse, {"title": "missing", "time_slot": 2})
    add_plan_to_slots(sparse, {"title": "p", "time_slot": 3})

    assert [item["name"] for item in sparse[1] if item["type"] == "course"] == ["c"]
    assert [item["name"] for item in sparse[3] if item["type"] == "course"] == ["c"]
    assert [item["title"] for item in sparse[3] if item["type"] == "plan"] == ["p"]


def test_add_plan_normalizes_time_slot() -> None:
    buckets = _buckets()
    for value in (3, "3", 3.0):
        add_plan_to_slots(buckets, {"title": str(value), "time_slot": value})
    for value in (3.7, True, inf, nan, None):
        add_plan_to_slots(buckets, {"title": "bad", "time_slot": value})

    assert [item["title"] for item in buckets[3]] == ["3", "3", "3.0"]
    assert not any(item["title"] == "bad" for items in buckets.values() for item in items)
