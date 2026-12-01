# ruff: noqa: SIM300
"""数据模型版本与迁移守卫（CODE_STANDARDS Q-E4）。

数据可能被三个端同时读写（桌面 / TG bot / GitHub Actions），
字段结构变更必须有版本护栏，避免"旧文件按新结构解析"。
"""

import json
from copy import deepcopy
from unittest.mock import patch

import pytest

from src.models.course import CourseModel
from src.models.daily_log import DailyLogModel
from src.models.exam import ExamModel
from src.models.expense import ExpenseModel
from src.models.habit import HabitModel
from src.models.inventory import InventoryModel
from src.models.membership_contacts import MembershipContactsModel
from src.models.routine import RoutineModel
from src.models.semester_registry import SemesterRegistry
from src.models.study import StudyModel
from src.models.task import TaskModel

MODELS = [CourseModel, TaskModel, HabitModel, ExpenseModel, ExamModel,
          DailyLogModel, InventoryModel, RoutineModel, SemesterRegistry,
          StudyModel, MembershipContactsModel]


def test_model_parameters_match_data_manager_registry(tmp_path) -> None:
    """Every production-managed model must have versioned-file coverage."""
    from src.services.data_manager import DataManager

    manager = DataManager(tmp_path)
    managed_models = {type(model) for model, _name in manager._models()}
    assert set(MODELS) == managed_models


@pytest.mark.parametrize("model_cls", MODELS, ids=lambda c: c.__name__)
def test_model_creates_versioned_file(tmp_path, model_cls) -> None:
    m = model_cls(tmp_path / "x.json")
    assert type(m.version) is int and m.version >= 1
    on_disk = json.loads((tmp_path / "x.json").read_text(encoding="utf-8"))
    assert type(on_disk.get("_version")) is int
    assert on_disk.get("_version") == m.version


@pytest.mark.parametrize("model_cls", MODELS, ids=lambda c: c.__name__)
def test_migrate_to_current_is_noop(tmp_path, model_cls) -> None:
    path = tmp_path / "x.json"
    m = model_cls(path)
    before = deepcopy(m.data)
    disk_before = path.read_bytes()
    mtime_before = path.stat().st_mtime_ns
    with patch.object(m, "save", wraps=m.save) as save:
        m.migrate(m.version)                 # 目标 == 当前 → 不应改动或写盘
    assert m.data == before
    save.assert_not_called()
    assert path.read_bytes() == disk_before
    assert path.stat().st_mtime_ns == mtime_before


def test_default_data_is_not_shared_between_instances(tmp_path) -> None:
    """回归（ERRORS #024）：先证明新增生效，再检查同进程默认值隔离。"""
    import src.models.exam as exam_mod
    import src.models.inventory as inv_mod

    a = InventoryModel(tmp_path / "a.json")
    b = InventoryModel(tmp_path / "b.json")  # 同一临时目录下的另一个文件、另一个实例
    item_id = a.add_item({"name": "只属于 a 的东西"})
    assert isinstance(item_id, str) and item_id
    assert len(a.items) == 1
    assert a.items[0]["id"] == item_id
    assert a.items[0]["name"] == "只属于 a 的东西"
    assert inv_mod.DEFAULT_INVENTORY["items"] == [], "模块级默认值被污染"
    assert b.items == [], b.items
    assert InventoryModel(tmp_path / "c.json").items == []

    e1 = ExamModel(tmp_path / "e1.json")
    e2 = ExamModel(tmp_path / "e2.json")
    exam_id = e1.add_exam({"course_name": "只属于 e1", "exam_date": "2026-12-01"})
    assert isinstance(exam_id, str) and exam_id
    assert len(e1.exams) == 1
    assert e1.exams[0]["id"] == exam_id
    assert e1.exams[0]["course_name"] == "只属于 e1"
    assert e1.exams[0]["exam_date"] == "2026-12-01"
    assert exam_mod.DEFAULT_EXAMS["exams"] == []
    assert e2.exams == [], e2.exams
    assert ExamModel(tmp_path / "e3.json").exams == []


def test_nested_default_data_is_not_shared_between_instances(tmp_path) -> None:
    """列表中的字典也必须隔离，不能只复制顶层列表。"""
    import src.models.study as study_mod

    defaults_before = deepcopy(study_mod.DEFAULT_STUDY)
    subjects_before = deepcopy(study_mod.DEFAULT_SUBJECTS)
    s1 = StudyModel(tmp_path / "s1.json")
    s2 = StudyModel(tmp_path / "s2.json")
    original_minutes = subjects_before[0]["target_minutes"]

    s1.subjects[0]["target_minutes"] = original_minutes + 1
    assert s1.subjects[0]["target_minutes"] == original_minutes + 1
    assert study_mod.DEFAULT_STUDY == defaults_before
    assert study_mod.DEFAULT_SUBJECTS == subjects_before
    assert s2.subjects == subjects_before
    assert StudyModel(tmp_path / "s3.json").subjects == subjects_before


def test_synthetic_acceptance_data_files_are_versioned(tmp_path, monkeypatch) -> None:
    from scripts import acceptance_check

    monkeypatch.setattr(acceptance_check, "SANDBOX", tmp_path)
    acceptance_check._seed_synthetic()
    # Pin the acceptance fixture's intentional versions, including legacy schemas.
    expected_versions = {
        "semesters.json": 1,
        "semesters/sem_001/courses.json": 1,
        "semesters/sem_001/tasks.json": 2,
        "semesters/sem_001/exams.json": 1,
        "inventory.json": 1,
        "expenses.json": 1,
        "habits.json": 2,
        "routines.json": 1,
        "daily_logs.json": 4,
        "study.json": 1,
    }
    candidates = {path.relative_to(tmp_path).as_posix(): path
                  for path in tmp_path.rglob("*.json")}
    assert candidates.keys() == expected_versions.keys()
    for name, expected_version in expected_versions.items():
        path = candidates[name]
        document = json.loads(path.read_text(encoding="utf-8"))
        assert isinstance(document, dict), path
        assert type(document.get("_version")) is int, path
        assert document["_version"] == expected_version, path
