"""P1：习惯容错与基础模型边界。"""

import json

import pytest

from src.models import base as base_module
from src.models.base import BaseJsonModel, next_id
from src.models.course import schedule_date
from src.models.habit import HabitModel


def test_habit_index_ignores_malformed_records(tmp_path) -> None:
    model = HabitModel(tmp_path / "habits.json")
    model._data["habits"] = ["bad", {"id": ["unhashable"]}, {"id": "h1", "name": "ok"}]

    assert list(model._habit_by_id) == ["h1"]
    assert [h['id'] for h in model.get_pending_today()] == ['h1']


def test_add_habit_repairs_none_fields(tmp_path) -> None:
    model = HabitModel(tmp_path / "habits.json")
    hid = model.add_habit({"name": "跑步", "schedule": None, "duration_minutes": None,
                           "attached_tasks": None, "canceled_on": None})

    habit = model.habits[0]
    assert habit["schedule"]["type"] == "interval"
    assert habit["duration_minutes"] == 30
    assert habit["attached_tasks"] == []
    assert habit["canceled_on"] == []
    assert hid == "h_001"


def test_add_habit_rejects_bad_duration(tmp_path) -> None:
    model = HabitModel(tmp_path / "habits.json")
    for bad in (0, -1, 1.5, True):
        with pytest.raises(ValueError):
            model.add_habit({"name": "x", "duration_minutes": bad})


def test_is_done_today_is_strict_bool_and_ignores_orphans(tmp_path) -> None:
    model = HabitModel(tmp_path / "habits.json")
    hid = model.add_habit({"name": "x"})
    model._data["logs"] = {schedule_date().isoformat(): {
        hid: {"completed": "false"},
        "orphan": {"completed": True},
    }}

    assert model.is_done_today(hid) is False
    assert model.is_done_today("orphan") is False


def test_default_data_empty_dict_is_preserved(tmp_path) -> None:
    model = BaseJsonModel(tmp_path / "x.json", {})
    assert model.supported_version == 1
    assert model.data == {}


def test_next_id_rejects_unicode_digits() -> None:
    assert next_id("i", ["i_1", "i_²"]) == "i_002"


def test_migrate_rejects_non_positive_target(tmp_path) -> None:
    model = BaseJsonModel(tmp_path / "x.json", {"_version": 1})
    for bad in (0, -1, True, 1.0):
        with pytest.raises(ValueError):
            model.migrate(bad)


def test_invalid_utf8_is_unreadable_not_fatal(tmp_path) -> None:
    path = tmp_path / "x.json"
    model = BaseJsonModel(path, {"_version": 1})
    path.write_bytes(b"\xff\xfe{")

    assert model._read_disk_state() == ("unreadable", None)


def test_atomic_write_refuses_nan(tmp_path) -> None:
    path = tmp_path / "x.json"
    model = BaseJsonModel(path, {"_version": 1})
    model._data["bad"] = float("nan")

    with pytest.raises(ValueError):
        model.atomic_write()
    assert json.loads(path.read_text(encoding="utf-8")) == {"_version": 1}


def test_migration_step_must_be_callable(tmp_path, monkeypatch) -> None:
    class _Model(BaseJsonModel):
        _migrate_v1_to_v2 = "not a function"

    model = _Model(tmp_path / "x.json", {"_version": 2})
    model._data["_version"] = 1

    with pytest.raises(base_module.MigrationUnavailable):
        model.migrate(2)
