# ruff: noqa: PLR0913
"""2026-10-31 审查的回归测试（核心数据 + UI 接线）。"""

import copy
import json
import time
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import pytest

from src.models import task as task_module
from src.models.expense import DEFAULT_EXPENSES
from src.models.task import AUTO_ARCHIVE_DELAY, DEFAULT_TASKS, TaskModel
from src.services.ai_service import AIService
from src.services.data_manager import DataManager
from src.services.git_sync import GitSync
from src.services.settings_manager import SettingsManager
from src.ui.panels.task_panel import TaskPanel
from src.ui.widgets.schedule_slots import add_course_to_slots, add_habit_to_slots
from src.ui.widgets.schedule_view import ScheduleView, slot_content_hash

# ── 数据层 ──────────────────────────────────────────────────

@pytest.fixture
def task_now(monkeypatch) -> datetime:
    clock = Mock(wraps=datetime)
    clock.now.return_value = datetime(2026, 10, 31, 12)
    monkeypatch.setattr(task_module, "datetime", clock)
    return clock.now.return_value


def test_task_auto_archive_is_persisted(sandbox: Path, task_now: datetime) -> None:
    """⭐ 启动时的自动归档必须落盘。

    旧实现只改内存；退出时 `flush_on_exit()` 把差异当成"外部改动"→ 写冲突副本，
    真正的归档永远不生效（而且每次退出都多一份无用的副本）。
    """
    path = sandbox / "tasks.json"
    old = (task_now - AUTO_ARCHIVE_DELAY - timedelta(days=1)).isoformat()
    path.write_text(json.dumps({
        "_version": 2,
        "tasks": [{"id": "t_001", "title": "旧作业", "status": "completed",
                   "completed_at": old}],
        "archived": [],
    }, ensure_ascii=False), encoding="utf-8")

    model = TaskModel(path)
    assert model.tasks == []
    assert [t["id"] for t in model.archived] == ["t_001"]

    on_disk = json.loads(path.read_text(encoding="utf-8"))
    assert on_disk["tasks"] == [], "归档没有落盘"
    assert [t["id"] for t in on_disk["archived"]] == ["t_001"]


@pytest.mark.parametrize(("offset", "should_archive"), [
    pytest.param(-timedelta(microseconds=1), False, id="before-threshold"),
    pytest.param(timedelta(0), False, id="at-threshold"),
    pytest.param(timedelta(microseconds=1), True, id="after-threshold"),
])
def test_task_auto_archive_threshold(sandbox: Path, task_now: datetime,
                                     offset: timedelta, should_archive: bool) -> None:
    path = sandbox / "tasks.json"
    completed = {
        "id": "archive_boundary", "title": "boundary", "status": "completed",
        "completed_at": (task_now - AUTO_ARCHIVE_DELAY - offset).isoformat(),
    }
    archived = {"id": "existing_archive", "title": "keep archived"}
    path.write_text(json.dumps({
        "_version": DEFAULT_TASKS["_version"],
        "tasks": [completed], "archived": [archived],
    }), encoding="utf-8")

    model = TaskModel(path)
    expected_tasks = [] if should_archive else [completed]
    expected_archived = [archived, completed] if should_archive else [archived]
    assert model.tasks == expected_tasks
    assert model.archived == expected_archived
    on_disk = json.loads(path.read_text(encoding="utf-8"))
    assert on_disk["tasks"] == expected_tasks
    assert on_disk["archived"] == expected_archived

    reloaded = TaskModel(path)
    assert reloaded.tasks == expected_tasks
    assert reloaded.archived == expected_archived
    assert json.loads(path.read_text(encoding="utf-8")) == on_disk


def test_model_saves_after_actions_created_the_file(sandbox: Path) -> None:
    """⭐ CLI 创建的任务必须能经模型再次保存，版本和任务内容都不能丢失。

    缺版本的历史数据另用手写样例覆盖，不假定当前 CLI 仍然遗漏版本。
    """
    from scripts.actions import run_in_process

    assert run_in_process('add_task --title "图论作业" --due 2026-12-01').startswith("OK")
    path = sandbox / "semesters" / "sem_default" / "tasks.json"
    created = json.loads(path.read_text(encoding="utf-8"))
    assert created["_version"] == DEFAULT_TASKS["_version"]
    assert len(created["tasks"]) == 1
    assert created["tasks"][0]["title"] == "图论作业"
    assert created["tasks"][0]["due_date"] == "2026-12-01T23:00:00"
    dm = DataManager(sandbox)
    assert dm.tasks.file_path == path
    assert dm.tasks.tasks == created["tasks"]
    assert dm.tasks.save() is True, "actions 写的文件不能被误判为外部改动"
    on_disk = json.loads((sandbox / "semesters" / "sem_default" / "tasks.json")
                         .read_text(encoding="utf-8"))
    assert on_disk["_version"] == DEFAULT_TASKS["_version"]
    assert on_disk["tasks"] == created["tasks"]
    assert not list((sandbox / "backup" / "save_conflict").glob("tasks.*.json"))


def test_model_saves_edited_nonempty_legacy_tasks(sandbox: Path) -> None:
    path = sandbox / "semesters" / "sem_default" / "tasks.json"
    path.parent.mkdir(parents=True)
    legacy = {
        "tasks": [{"id": "legacy_task", "title": "keep title", "status": "pending",
                   "course_name": "Algorithms", "notes": "original notes"}],
        "archived": [{"id": "legacy_archive", "title": "keep archive"}],
        "legacy_marker": {"source": "before versions"},
    }
    path.write_text(json.dumps(legacy), encoding="utf-8")
    assert "_version" not in json.loads(path.read_text(encoding="utf-8"))

    dm = DataManager(sandbox)
    assert dm.tasks.file_path == path
    assert dm.tasks.tasks == legacy["tasks"]
    assert dm.tasks.archived == legacy["archived"]
    assert dm.tasks.update("legacy_task", {"notes": "edited legacy notes"}) is True
    expected = copy.deepcopy(dm.tasks.data)
    assert dm.tasks.save() is True

    on_disk = json.loads(path.read_text(encoding="utf-8"))
    assert on_disk == expected
    assert on_disk["_version"] == dm.tasks.version
    assert on_disk["tasks"][0]["title"] == legacy["tasks"][0]["title"]
    assert on_disk["tasks"][0]["notes"] == "edited legacy notes"
    assert on_disk["archived"] == legacy["archived"]
    assert on_disk["legacy_marker"] == legacy["legacy_marker"]
    assert TaskModel(path).tasks == on_disk["tasks"]
    assert not list((sandbox / "backup" / "save_conflict").glob("tasks.*.json"))


@pytest.mark.parametrize(("command", "relative_path", "defaults", "collection",
                          "expected_record"), [
    pytest.param(
        "add_expense --amount 10 --category food", Path("expenses.json"),
        DEFAULT_EXPENSES, "records", {"amount": 10.0}, id="expense",
    ),
    pytest.param(
        'add_task --title "图论作业" --due 2026-12-01',
        Path("semesters/sem_default/tasks.json"), DEFAULT_TASKS, "tasks",
        {"title": "图论作业", "due_date": "2026-12-01T23:00:00"}, id="task",
    ),
])
def test_actions_save_writes_schema_version(
        sandbox: Path, command: str, relative_path: Path,
        defaults: dict, collection: str, expected_record: dict) -> None:
    """CLI 写入应成功新增记录，并使用模型定义的 schema 版本。"""
    from scripts.actions import run_in_process

    output = run_in_process(command)
    assert output.startswith("OK"), output

    data = json.loads((sandbox / relative_path).read_text(encoding="utf-8"))
    assert data["_version"] == defaults["_version"]
    records = data[collection]
    assert len(records) == 1
    assert all(records[0].get(key) == value
               for key, value in expected_record.items())


def test_flush_does_not_treat_missing_version_as_conflict(sandbox: Path) -> None:
    """旧文件没有 `_version`：退出时不能因此写一份无用的冲突副本。"""
    data = sandbox
    semester = data / "semesters" / "sem_default"
    semester.mkdir(parents=True)
    path = semester / "tasks.json"
    legacy = {
        "tasks": [{"id": "flush_task", "title": "keep title", "status": "pending",
                   "course_name": "Algorithms", "notes": "before flush"}],
        "archived": [{"id": "flush_archive", "title": "keep archive"}],
        "legacy_marker": {"source": "flush legacy"},
    }
    path.write_text(json.dumps(legacy), encoding="utf-8")
    assert "_version" not in json.loads(path.read_text(encoding="utf-8"))
    dm = DataManager(data)
    assert dm.tasks.file_path == path
    assert dm.tasks.tasks == legacy["tasks"]
    assert dm.tasks.update("flush_task", {"notes": "saved by flush"}) is True
    expected = copy.deepcopy(dm.tasks.data)
    conflicts = []
    dm.save_conflict.connect(lambda name, path: conflicts.append((name, path)))
    dm.flush_on_exit()
    assert not list((data / "backup" / "save_conflict").glob("tasks.*.json"))
    on_disk = json.loads(path.read_text(encoding="utf-8"))
    assert on_disk == expected
    assert on_disk["_version"] == dm.tasks.version
    assert on_disk["tasks"][0]["notes"] == "saved by flush"
    assert on_disk["tasks"][0]["title"] == legacy["tasks"][0]["title"]
    assert on_disk["archived"] == legacy["archived"]
    assert on_disk["legacy_marker"] == legacy["legacy_marker"]
    assert conflicts == []
    dm.flush_on_exit()
    assert json.loads(path.read_text(encoding="utf-8")) == on_disk
    assert conflicts == []


@pytest.mark.parametrize(("ok", "error", "state", "expected_status"), [
    pytest.param(True, "", "pushed", "done: pushed", id="success"),
    pytest.param(False, "push failed", "", "error: push failed", id="failure"),
])
def test_gitsync_clears_finished_worker(tmp_path, qapp, monkeypatch,
                                       ok: bool, error: str, state: str,
                                       expected_status: str) -> None:
    """成功或失败后均须清除旧线程引用，下一轮不得访问已删除的线程。"""
    from src.services import git_sync as git_sync_module

    data = tmp_path / "data"
    data.mkdir()
    (data / ".git").mkdir()
    workers = [Mock(spec=["done", "finished", "deleteLater", "isRunning", "start"])
               for _ in range(2)]
    for worker in workers:
        worker.isRunning.side_effect = RuntimeError("worker already deleted")
    worker_factory = Mock(side_effect=workers)
    monkeypatch.setattr(git_sync_module, "_GitWorker", worker_factory)
    sync = GitSync(data, data)
    statuses: list[str] = []
    sync.sync_status.connect(statuses.append)

    sync.sync_now()
    first, second = workers
    assert sync._worker is first
    first.start.assert_called_once_with()
    first.done.connect.assert_called_once_with(sync._on_done)
    # 经实际连接的回调模拟完成，不启动真实线程或 git 子进程。
    first.done.connect.call_args.args[0](ok, error, state)
    assert sync._worker is None
    assert statuses == ["syncing", expected_status]

    sync.sync_now()
    assert worker_factory.call_count == 2
    assert sync._worker is second
    second.start.assert_called_once_with()
    second.done.connect.assert_called_once_with(sync._on_done)
    assert statuses == ["syncing", expected_status, "syncing"]
    for worker in workers:
        worker.finished.connect.assert_called_once_with(worker.deleteLater)
        worker.isRunning.assert_not_called()


def test_ai_service_rejects_concurrent_message(qapp, tmp_path, monkeypatch) -> None:
    """⭐ 忙时拒绝第二条：旧实现直接覆盖 `_thread`，正在跑的 QThread 可能被 GC。"""
    from src.services import ai_service as ai_service_module

    dm = DataManager(tmp_path)
    settings = SettingsManager(tmp_path / "settings.ini")
    settings.load()
    svc = AIService(settings, dm)
    errors: list[str] = []
    svc.error_occurred.connect(errors.append)
    thread_sentinel, worker_sentinel = object(), object()
    svc._thread = thread_sentinel
    svc._worker = worker_sentinel
    svc._history = [{"role": "user", "content": "第一条"}]
    history_before = copy.deepcopy(svc._history)
    worker_factory = Mock()
    monkeypatch.setattr(ai_service_module, "AIWorker", worker_factory)
    send_to_ai = Mock()
    monkeypatch.setattr(svc, "_send_to_ai", send_to_ai)

    svc._busy = True
    svc.send_message("第二条")
    assert len(errors) == 1 and "上一条" in errors[0]
    assert svc._thread is thread_sentinel, "忙时不该覆盖旧线程"
    assert svc._worker is worker_sentinel, "忙时不该覆盖旧 worker"
    assert svc._history == history_before, "忙时不该改写已有历史"
    assert svc._busy is True
    send_to_ai.assert_not_called()
    worker_factory.assert_not_called()


def test_prompt_cache_invalidates_when_content_changes(qapp, tmp_path) -> None:
    """⭐ 缓存键必须是内容指纹：只改标题/金额（长度不变）也要重建提示词。"""
    dm = DataManager(tmp_path)
    settings = SettingsManager(tmp_path / "settings.ini")
    settings.load()
    svc = AIService(settings, dm)
    svc._weather_cache = {"value": "  晴 20°C", "fetched_at": time.time()}
    svc._ds_balance_cache = {"value": "", "fetched_at": time.time()}

    dm.habits.add_habit({"name": "跑步"})
    first = svc._build_system_prompt()
    assert "跑步" in first

    dm.habits.habits[0]["name"] = "游泳"   # 长度相同
    second = svc._build_system_prompt()
    assert second != first
    assert "游泳" in second


# ── 日程视图 ────────────────────────────────────────────────

class _FakeHabits:
    @staticmethod
    def is_done_today(_hid: str) -> bool:
        return True

    @staticmethod
    def is_active_today(_hid: str) -> bool:
        return True


class _FakeDM:
    habits = _FakeHabits()


def test_course_slot_uses_slot_location() -> None:
    """教室存在 `time_slots[].location`，日视图必须显示它（旧实现只读 course["location"]）。"""
    slots = {i: [] for i in range(1, 7)}
    add_course_to_slots(slots, {
        "name": "算法", "location": "",
        "time_slots": [{"start": 2, "end": 2, "location": "33楼310"}],
    })
    assert slots[2][0]["location"] == "33楼310"


def test_habit_slot_carries_done_status() -> None:
    slots = {i: [] for i in range(1, 7)}
    add_habit_to_slots(slots, {"id": "h_001", "name": "跑步", "reminder_time": "07:00"},
                       _FakeDM())
    assert slots[1][0]["done"] is True


def test_day_view_hash_includes_done() -> None:
    base = [{"type": "plan", "title": "复习", "done": False}]
    done = [{"type": "plan", "title": "复习", "done": True}]
    base_hash = slot_content_hash(base, [], False)
    done_hash = slot_content_hash(done, [], False)
    assert slot_content_hash(copy.deepcopy(base), [], False) == base_hash
    assert slot_content_hash(copy.deepcopy(done), [], False) == done_hash
    assert base_hash != done_hash


def test_schedule_view_tasks_opens_course_details(qapp, tmp_path, monkeypatch) -> None:
    from types import SimpleNamespace

    from src.ui.widgets import course_detail_dialog

    dm = DataManager(tmp_path)
    view = ScheduleView(dm)
    seen: list[str] = []
    monkeypatch.setattr(course_detail_dialog, "CourseDetailDialog",
                        lambda _dm, name, _parent: SimpleNamespace(exec=lambda: seen.append(name)))
    view._handle_course_action("view_tasks", "算法", {"course": {"id": "c_001"}})
    assert seen == ["算法"]


def test_task_filter_by_course_refreshes_table(qapp, tmp_path) -> None:
    """⭐ 从课程表点「查看事项」后，任务面板要真的筛过（旧实现只改了筛选状态）。"""
    dm = DataManager(tmp_path)
    dm.tasks.add({"title": "算法作业", "course_name": "算法", "due_date": "2026-12-01"})
    dm.tasks.add({"title": "物理作业", "course_name": "物理", "due_date": "2026-12-02"})
    panel = TaskPanel(dm)

    panel.filter_by_course("算法")
    assert panel._table.rowCount() == 1


def test_attached_task_dialog_no_longer_crashes(qapp) -> None:
    """⭐ 旧实现复制了父类的「关联物品」UI，却调用不存在的方法 → 打开即 AttributeError。"""
    from src.ui.panels.habit_dialogs import _AttachedTaskDialog

    dlg = _AttachedTaskDialog()
    assert dlg._save_template is False
    assert not hasattr(dlg, "_refresh_linked")
