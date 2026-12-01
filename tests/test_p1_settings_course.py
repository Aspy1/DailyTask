"""P1：设置回退值与损坏重建、课程 ID 唯一性。"""

import pytest

from src.models.course import CourseModel
from src.services.settings_manager import SettingsManager


def test_invalid_typed_values_use_fallbacks(tmp_path) -> None:
    settings = SettingsManager(tmp_path / "settings.ini")
    settings.set("AI", "max_tokens", "not-a-number")
    settings.set("General", "theme", "dark")   # 任意字符串不是布尔
    settings.set("Balance", "campus_card_threshold", "nan")
    settings.save()

    assert settings.get_int("AI", "max_tokens", 8192) == 8192
    assert settings.get_bool("General", "theme", True) is True
    assert settings.get_float("Balance", "campus_card_threshold", 20.0) == 20.0


def test_no_change_save_absorbs_external_updates(tmp_path) -> None:
    path = tmp_path / "settings.ini"
    settings = SettingsManager(path)
    settings.set("AI", "model", "old")
    assert settings.save() is True

    parser = settings._new_parser()
    parser.read(path, encoding="utf-8")
    parser.set("AI", "model", "external")
    with open(path, "w", encoding="utf-8") as handle:
        parser.write(handle)

    settings.set("AI", "model", "external")        # 与磁盘相同 → changed=False
    assert settings.save() is False
    assert settings.get("AI", "model") == "external"


def test_corrupt_rebuild_keeps_defaults(tmp_path) -> None:
    path = tmp_path / "settings.ini"
    path.write_text("[AI\nbad", encoding="utf-8")
    settings = SettingsManager(path)
    settings.set("AI", "model", "new")
    assert settings.save() is True

    reopened = SettingsManager(path)
    assert reopened.get("General", "language") == "zh-CN"
    assert reopened.get("AI", "model") == "new"


def test_add_course_rejects_duplicate_id_and_copies_slots(tmp_path) -> None:
    model = CourseModel(tmp_path / "courses.json")
    slots = [{"start": 1, "end": 2}]
    model.add_course({"name": "A", "day_of_week": 1, "time_slots": slots})
    slots[0]["start"] = 5

    assert model.courses[0]["time_slots"][0]["start"] == 1
    with pytest.raises(ValueError):
        model.add_course({"id": "c_001", "name": "B", "time_slots": []})
