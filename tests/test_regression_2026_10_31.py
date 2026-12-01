# ruff: noqa: ANN202, PLR0913, PLR0915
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
    monkeypatch.setattr(sync, "_scope_violations", lambda _rel: [])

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


def test_prompt_cache_invalidates_when_content_changes(qapp, sandbox: Path,
                                                       monkeypatch) -> None:
    """同内容须命中缓存；等长改名须重建且不能残留旧文案。"""
    from src.services import ai_service as ai_service_module

    now = datetime(2026, 10, 31, 12)
    monkeypatch.setattr(time, "time", lambda: now.timestamp())
    clock = Mock(wraps=ai_service_module.date)
    clock.today.return_value = now.date()
    monkeypatch.setattr(ai_service_module, "date", clock)
    monkeypatch.setattr("src.services.ai_prompts.date", clock)

    dm = DataManager(sandbox)
    settings = SettingsManager(sandbox / "settings.ini")
    settings.load()
    svc = AIService(settings, dm)
    svc._weather_cache = {"value": "  晴 20°C", "fetched_at": time.time()}
    svc._ds_balance_cache = {"value": "", "fetched_at": time.time()}
    # 本测试只验证提示词缓存，不启动后台联网预热。
    monkeypatch.setattr(svc, "_warm_context_cache", Mock())
    render_habits = Mock(wraps=ai_service_module._habit_list)
    monkeypatch.setattr(ai_service_module, "_habit_list", render_habits)

    dm.habits.add_habit({"name": "跑步"})
    first = svc._build_system_prompt()
    assert "跑步" in first
    assert "游泳" not in first
    render_habits.assert_called_once_with(dm)
    assert svc._build_system_prompt() is first
    render_habits.assert_called_once_with(dm)

    dm.habits.habits[0]["name"] = "游泳"   # 长度相同
    second = svc._build_system_prompt()
    assert second != first
    assert "游泳" in second
    assert "跑步" not in second
    assert render_habits.call_count == 2
    assert svc._build_system_prompt() is second
    assert render_habits.call_count == 2


# ── 日程视图 ────────────────────────────────────────────────

@pytest.mark.parametrize("course_location", [
    pytest.param("", id="empty-course-location"),
    pytest.param("22楼201", id="conflicting-course-location"),
])
def test_course_slot_uses_slot_location(course_location: str) -> None:
    """节次地点必须优先于课程地点，包括课程地点非空且冲突的情况。"""
    slots = {i: [] for i in range(1, 7)}
    add_course_to_slots(slots, {
        "name": "算法", "location": course_location,
        "time_slots": [{"start": 2, "end": 2, "location": "33楼310"}],
    })
    assert slots[2][0]["location"] == "33楼310"


@pytest.mark.parametrize(("habit_id", "expected_done"), [
    pytest.param("h_completed", True, id="completed"),
    pytest.param("h_pending", False, id="pending"),
])
def test_habit_slot_carries_done_status(habit_id: str, expected_done: bool) -> None:
    dm = Mock(spec=["habits"])
    dm.habits = Mock(spec=["is_active_today", "is_done_today"])
    dm.habits.is_active_today.return_value = True
    dm.habits.is_done_today.side_effect = {
        "h_completed": True, "h_pending": False,
    }.__getitem__
    slots = {i: [] for i in range(1, 7)}
    habit = {"id": habit_id, "name": "跑步", "reminder_time": "07:00"}

    add_habit_to_slots(slots, habit, dm)

    assert len(slots[1]) == 1
    assert slots[1][0]["done"] is expected_done
    dm.habits.is_active_today.assert_called_once_with(habit_id)
    dm.habits.is_done_today.assert_called_once_with(habit_id)


def test_day_view_hash_includes_done() -> None:
    base = [{"type": "plan", "title": "复习", "done": False}]
    done = [{"type": "plan", "title": "复习", "done": True}]
    base_hash = slot_content_hash(base, [], False)
    done_hash = slot_content_hash(done, [], False)
    assert slot_content_hash(copy.deepcopy(base), [], False) == base_hash
    assert slot_content_hash(copy.deepcopy(done), [], False) == done_hash
    assert base_hash != done_hash


@pytest.mark.parametrize("entry_point", ["dispatch", "menu"])
def test_schedule_view_tasks_opens_course_details(qapp, tmp_path, monkeypatch,
                                                 entry_point: str) -> None:
    """详情须使用当前管理器和日程视图；真实菜单载荷也须走同一分派路径。"""
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QWidget

    from src.ui.widgets import course_detail_dialog
    from src.ui.widgets import schedule_view as schedule_view_module

    dm = DataManager(tmp_path)
    view = ScheduleView(dm)
    course_name = "算法"
    item = {"course": {"id": "c_001", "name": course_name}}
    dialog = Mock(spec=["exec"])
    dialog_factory = Mock(return_value=dialog)
    monkeypatch.setattr(course_detail_dialog, "CourseDetailDialog", dialog_factory)

    if entry_point == "dispatch":
        view._handle_course_action("view_tasks", course_name, item)
    else:
        def choose_view_tasks(menu):
            actions = [action for action in menu.actions()
                       if action.data() and action.data()[0] == "view_tasks"]
            assert len(actions) == 1
            assert tuple(actions[0].data()) == ("view_tasks", course_name)
            return actions[0]

        show_menu = Mock(side_effect=choose_view_tasks)
        monkeypatch.setattr(schedule_view_module, "show_at_cursor", show_menu)
        dispatch = Mock(wraps=view._handle_course_action)
        monkeypatch.setattr(view, "_handle_course_action", dispatch)
        # 菜单所属卡片与详情父窗口不同，不能把卡片误传给详情对话框。
        course_card = QWidget(view)
        view._course_menu(QPoint(), item, course_card)
        show_menu.assert_called_once()
        dispatch.assert_called_once_with("view_tasks", course_name, item)

    dialog_factory.assert_called_once_with(dm, course_name, view)
    assert dialog_factory.call_args.args[0] is dm
    assert dialog_factory.call_args.args[2] is view
    dialog.exec.assert_called_once_with()


def test_task_filter_by_course_refreshes_table(qapp, tmp_path) -> None:
    """⭐ 从课程表点「查看事项」后，任务面板要真的筛过（旧实现只改了筛选状态）。"""
    from src.ui.panels.task_cells import COURSE_COL, TITLE_COL

    dm = DataManager(tmp_path)
    dm.tasks.add({"title": "算法作业", "course_name": "算法", "due_date": "2026-12-01"})
    dm.tasks.add({"title": "物理作业", "course_name": "物理", "due_date": "2026-12-02"})
    panel = TaskPanel(dm)
    table = panel._table
    assert table.rowCount() == 2
    assert {
        (table.item(row, COURSE_COL).text(), table.item(row, TITLE_COL).text())
        for row in range(table.rowCount())
    } == {("算法", "算法作业"), ("物理", "物理作业")}

    panel.filter_by_course("算法")
    assert table.rowCount() == 1
    assert table.item(0, COURSE_COL).text() == "算法"
    assert table.item(0, TITLE_COL).text() == "算法作业"


@pytest.mark.parametrize(("save_template", "confirm"), [
    pytest.param(False, True, id="confirm-without-template"),
    pytest.param(True, True, id="confirm-and-save-template"),
    pytest.param(False, False, id="cancel-without-template"),
    pytest.param(True, False, id="cancel-after-requesting-template"),
])
def test_attached_task_dialog_no_longer_crashes(
        qapp, tmp_path: Path, monkeypatch, save_template: bool, confirm: bool) -> None:
    """附属事项控件可用；只有请求存模板且确认后，父弹窗才真正保存模板。"""
    from PySide6.QtWidgets import (
        QComboBox,
        QDialog,
        QLabel,
        QLineEdit,
        QListWidget,
        QPushButton,
    )

    from src.i18n.loader import tr
    from src.ui.panels import habit_dialogs

    def field(dialog, label_key, widget_type):
        labels = [label for label in dialog.findChildren(QLabel)
                  if label.text() == tr(label_key)]
        assert len(labels) == 1, label_key
        widgets = labels[0].parentWidget().findChildren(widget_type)
        assert len(widgets) == 1, label_key
        widget = widgets[0]
        assert widget.isVisibleTo(dialog) and widget.isEnabled(), label_key
        return widget

    def button(dialog, text_key):
        buttons = [btn for btn in dialog.findChildren(QPushButton)
                   if btn.text() == tr(text_key) and btn.isVisibleTo(dialog)]
        assert len(buttons) == 1, text_key
        assert buttons[0].isVisibleTo(dialog) and buttons[0].isEnabled(), text_key
        return buttons[0]

    dm = DataManager(tmp_path)
    dm.habits.add_template({
        "name": "保留旧模板", "delay_hours": 48, "duration_minutes": 30,
    })
    assert dm.habits.save() is True
    path = dm.habits.file_path
    before = json.loads(path.read_text(encoding="utf-8"))
    templates_before = copy.deepcopy(dm.habits.attached_task_templates)
    expected = {"name": "复习卡片", "delay_hours": 6, "duration_minutes": 20}
    outcomes = []
    expected_code = (QDialog.DialogCode.Accepted if confirm
                     else QDialog.DialogCode.Rejected)

    def interact(dialog):
        # 仅代替阻塞的模态事件循环；控件、信号、校验和保存均使用真实实现。
        dialog.show()
        try:
            name = field(dialog, "panel.habit.label_name", QLineEdit)
            delay = field(dialog, "panel.habit.label_delay", QComboBox)
            duration = field(dialog, "panel.habit.label_duration", QComboBox)
            assert delay.isEditable() and duration.isEditable()
            assert (delay.currentText(), duration.currentText()) == ("24", "15")
            name.setText("  复习卡片  ")
            delay.setCurrentText("6")
            duration.setCurrentText("20")
            save = button(dialog, "panel.habit.btn_save_template")
            accept = button(dialog, "widget.dialog.btn_confirm")
            cancel = button(dialog, "widget.dialog.btn_cancel")
            if save_template:
                save.click()
            # 请求存模板不能提前接受对话框或写盘，取消后也不得留下模板。
            assert QDialog.result(dialog) == QDialog.DialogCode.Rejected
            assert dm.habits.attached_task_templates == templates_before
            assert json.loads(path.read_text(encoding="utf-8")) == before
            (accept if confirm else cancel).click()
            code = QDialog.result(dialog)
            assert code == expected_code
            outcomes.append(code)
            return code
        finally:
            dialog.hide()

    monkeypatch.setattr(habit_dialogs._AttachedTaskDialog, "exec", interact)
    parent = habit_dialogs.HabitDialog(dm)
    field(parent, "panel.habit.label_name", QLineEdit).setText("学习")
    button(parent, "panel.habit.btn_add_attached").click()
    # Qt 信号回调可能吞掉异常，必须确认交互确实完成（取消分支也一样）。
    assert outcomes == [expected_code]
    attached_texts = [lst.item(i).text()
                      for lst in parent.findChildren(QListWidget)
                      for i in range(lst.count())]
    assert attached_texts == ([tr("panel.habit.item_attached", name=expected["name"],
                                 delay=6, duration=20)] if confirm else [])
    button(parent, "widget.dialog.btn_confirm").click()
    assert QDialog.result(parent) == QDialog.DialogCode.Accepted
    assert parent.result_data["attached_tasks"] == ([expected] if confirm else [])

    templates = dm.habits.attached_task_templates
    expected_templates = copy.deepcopy(templates_before)
    if save_template and confirm:
        assert len(templates) == len(templates_before) + 1
        assert templates[-1]["id"]
        expected_templates.append({**expected, "id": templates[-1]["id"]})
    assert templates == expected_templates
    assert json.loads(path.read_text(encoding="utf-8")) == {
        **before, "attached_task_templates": expected_templates,
    }
