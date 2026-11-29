# ruff: noqa: ANN003
"""2026-10-16 全量验收后的小修守卫（1/3/4/5 项）。

对应验收报告里的 4 条次要问题：
1. 状态栏只在 30s 定时器上刷新 → 切学期后显示旧数字
3. i18n 门禁范围漏掉应用入口 `src/app.py`
4. 日志：git 失败原因可能为空 / logger 命名不一致
5. 习惯面板没有空态提示
"""

import ast
import re
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from PySide6.QtWidgets import QLabel

from src.models.course import PERIOD_TIMES
from src.services.data_manager import DataManager
from src.services.settings_manager import SettingsManager

ROOT = Path(__file__).resolve().parent.parent


def _monday(today: date) -> date:
    return today - timedelta(days=today.isoweekday() - 1)


@pytest.mark.parametrize(("today", "expected"), [
    (date(2026, 11, 29), date(2026, 11, 23)),
    (date(2026, 11, 30), date(2026, 11, 30)),
    (date(2027, 1, 1), date(2026, 12, 28)),
])
def test_monday_uses_supplied_schedule_day(today, expected) -> None:
    assert _monday(today) == expected


@pytest.fixture(params=[
    (datetime(2026, 11, 29, 23, 59, 59), date(2026, 11, 29), True),
    (datetime(2026, 11, 30, 0, 30), date(2026, 11, 29), True),
    (datetime(2026, 11, 30, 1), date(2026, 11, 30), False),
], ids=["before-midnight", "after-midnight", "next-schedule-week"])
def fixed_schedule_day(monkeypatch, request) -> tuple[date, bool]:
    """Use one frozen clock for the real schedule-date function and the window."""
    from src.models import course
    from src.ui import main_window

    moment, expected_day, all_done = request.param

    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None) -> datetime:
            return moment

    class FixedDate(date):
        @classmethod
        def today(cls) -> date:
            return moment.date()

    monkeypatch.setattr(course, "datetime", FixedDateTime)
    monkeypatch.setattr(main_window, "datetime", FixedDateTime)
    monkeypatch.setattr(main_window, "date", FixedDate)
    assert course.schedule_date() == expected_day
    assert main_window.schedule_date() == expected_day
    return expected_day, all_done


# ── 1) 状态栏随数据变化立即刷新 ─────────────────────────────

def test_statusbar_refreshes_on_data_changed(qapp, sandbox, monkeypatch, fixed_schedule_day) -> None:
    """切学期（`data_changed`）后状态栏要**立即**更新，不能等 30s 定时器。"""
    from src.i18n import loader
    from src.ui.main_window import MainWindow

    monkeypatch.setattr(loader.I18nLoader, "_instance", None)
    monkeypatch.setattr(loader, "t", loader.I18nLoader())
    loader.t.load("zh-CN")
    today, all_done = fixed_schedule_day
    dm = DataManager(sandbox)
    initial = dm.create_semester("有课学期", _monday(today))
    assert isinstance(initial, str) and initial
    assert dm.semesters.current_semester == initial
    assert dm.semesters.get_semester(initial) is not None
    assert dm.semesters.current["start_date"] == _monday(today).isoformat()
    course_id = dm.courses.add_course({"name": "今天的课", "day_of_week": today.isoweekday(),
                                      "time_slots": [{"start": 1, "end": 1}],
                                      "weeks": {"start": 1, "end": 16}})
    dm.courses.save()
    assert [course["id"] for course in dm.courses.get_today_courses()] == [course_id]

    settings = SettingsManager(sandbox / "settings.ini")
    settings.load()
    mw = MainWindow(settings, dm, None)
    mw._refresh_status()
    assert "节课" in mw._course_info_label.text(), mw._course_info_label.text()
    key = "window.status.course_all_done" if all_done else "window.status.course_next"
    initial_text = loader.tr(key, total=1, finished=int(all_done),
                             name="今天的课", start=PERIOD_TIMES[0][0])
    assert mw._course_info_label.text() == initial_text

    empty = dm.create_semester("空学期", date(2027, 3, 2))  # 新学期没有课 → 发 data_changed
    assert isinstance(empty, str) and empty and empty != initial
    assert dm.semesters.current_semester == empty
    assert dm.semesters.get_semester(empty) is not None
    assert dm.courses.courses == []
    assert dm.courses.get_today_courses() == []
    assert mw._course_info_label.text() != "共1节课", "状态栏应已随 data_changed 刷新"
    assert mw._course_info_label.text() == "今日无课", mw._course_info_label.text()
    assert mw._course_info_label.text() == loader.tr("status.no_course")

    assert dm.switch_semester(initial) is True
    assert dm.semesters.current_semester == initial
    assert [course["id"] for course in dm.courses.get_today_courses()] == [course_id]
    assert mw._course_info_label.text() == initial_text


# ── 3) i18n 度量范围包含应用入口 ────────────────────────────

def test_i18n_metric_covers_app_entry() -> None:
    """`src/app.py` 也有用户可见文案（托盘菜单/气泡），度量范围必须包含它。"""
    import scripts.check_quality as cq

    files = {f.as_posix() for f in cq._ui_py_files()}
    assert any(f.endswith("/src/app.py") for f in files), files
    assert any("/src/ui/" in f for f in files)


def test_app_entry_has_no_hardcoded_ui_text() -> None:
    """入口文件里不应再有裸中文界面文案（托盘「同步到 GitHub」等已走 `tr()`）。"""
    import scripts.check_quality as cq

    app_file = ROOT / "src" / "app.py"
    assert cq._count_cn_in_file(app_file) == 0, "app.py 仍有未国际化的中文字面量"


@pytest.mark.parametrize(("source", "expected"), [
    ('label = QLabel("裸中文")', 1),
    ('label.setText("裸中文")', 1),
    ('label.setText(f"第 {number} 节课")', 2),
    ('record = {"key": "中文值"}', 1),
    ('"""模块说明"""\nclass Widget:\n    """类说明"""\n    pass', 0),
    ('label.setText(tr("label.key", "中文后备文案"))', 0),
    ('logger.warning("中文诊断")', 0),
    ('record = {"中文数据键": 1}', 0),
])
def test_i18n_scanner_counts_independent_samples(tmp_path, source, expected) -> None:
    """The source samples provide an oracle independent of the scanner output."""
    import scripts.check_quality as cq

    sample = tmp_path / "i18n_sample.py"
    sample.write_text(source, encoding="utf-8")
    assert cq._count_cn_in_file(sample) == expected


# ── 4) 日志：git 失败原因 / logger 命名 ─────────────────────

def test_git_failure_message_includes_reason_from_stdout(tmp_path) -> None:
    """回归：只看 `stderr` 会得到"冒号后什么都没有"的日志，原因可能只在 stdout。

    （用 ASCII 输出，避免把"子进程编码"混进这条断言 —— 那是另一条修复。）
    """
    from src.services.git_sync import _GitWorker

    worker = _GitWorker(tmp_path, [[sys.executable, "-c",
                                    "print('reason-on-stdout'); raise SystemExit(3)"]])
    seen: list[tuple] = []
    worker.done.connect(lambda ok, msg, _state: seen.append((ok, msg)))
    events: list[tuple] = []
    worker.done.connect(lambda ok, msg, state: events.append((ok, msg, state)))
    worker.run()                                   # 同步跑，避免线程
    assert seen and seen[0][0] is False
    assert "reason-on-stdout" in seen[0][1], seen[0][1]
    assert events == [(False, seen[0][1], "")]
    assert seen[0][1].endswith(": reason-on-stdout")


def test_git_worker_timeout_stops_remaining_commands(tmp_path, monkeypatch) -> None:
    """A timed-out child emits one failure and never starts the next command."""
    from src.services import git_sync

    commands = [["git", "add", "--", "."], ["git", "push"]]
    error = subprocess.TimeoutExpired(commands[0], 60)
    calls = []

    def time_out(command, **kwargs) -> None:
        calls.append((command, kwargs))
        raise error

    monkeypatch.setattr(git_sync.subprocess, "run", time_out)
    worker = git_sync._GitWorker(tmp_path, commands)
    events = []
    worker.done.connect(lambda ok, message, state: events.append((ok, message, state)))
    worker.run()
    assert events == [(False, str(error), "")]
    assert len(calls) == 1
    assert calls[0][0] == commands[0]
    assert calls[0][1]["timeout"] == 60
    assert calls[0][1]["cwd"] == str(tmp_path)


def test_git_worker_thread_finishes_once(qapp, tmp_path, monkeypatch) -> None:
    """Use a fake child process while exercising the real QThread lifecycle."""
    from PySide6.QtTest import QSignalSpy

    from src.services import git_sync

    monkeypatch.setattr(
        git_sync.subprocess, "run",
        lambda command, **kwargs: subprocess.CompletedProcess(command, 0, "", ""),
    )
    worker = git_sync._GitWorker(tmp_path, [["git", "status"]])
    done = QSignalSpy(worker.done)
    finished = QSignalSpy(worker.finished)
    worker.start()
    try:
        if finished.count() == 0:
            assert finished.wait(2000), "Git worker did not finish within the test deadline"
        assert worker.wait(2000)
        assert worker.isFinished()
        assert not worker.isRunning()
        assert finished.count() == 1
        assert done.count() == 1
        assert done.at(0) == [True, "", "up-to-date"]
    finally:
        assert worker.wait(2000), "Git worker remained alive after cleanup"


def test_git_worker_survives_non_ascii_output(tmp_path) -> None:
    """回归：`text=True` 不指定编码 → 本机 gbk 遇非 ASCII 输出会 UnicodeDecodeError。"""
    from src.services.git_sync import _GitWorker

    worker = _GitWorker(tmp_path, [[sys.executable, "-c",
                                    "print('中文输出 规划书.md'); raise SystemExit(0)"]])
    seen: list[tuple] = []
    worker.done.connect(lambda ok, msg, _state: seen.append((ok, msg)))
    worker.run()
    assert seen and seen[0][0] is True, seen          # 不该因为编码而失败


@pytest.mark.parametrize("returncode", [0, 3])
def test_git_worker_decodes_explicit_utf8_bytes(tmp_path, monkeypatch, returncode) -> None:
    """Simulate a GBK default without changing the host locale or child encoding."""
    from src.services import git_sync

    output = "中文输出 规划书.md"
    payload = output.encode("utf-8")
    command = [sys.executable, "-c",
               f"import sys; sys.stdout.buffer.write({payload!r}); raise SystemExit({returncode})"]
    real_run = subprocess.run
    calls = []

    def run_with_gbk_default(command, **kwargs) -> subprocess.CompletedProcess:
        calls.append(kwargs.copy())
        kwargs.setdefault("encoding", "gbk")
        return real_run(command, **kwargs)

    monkeypatch.setattr(git_sync.subprocess, "run", run_with_gbk_default)
    worker = git_sync._GitWorker(tmp_path, [command])
    events = []
    worker.done.connect(lambda ok, message, state: events.append((ok, message, state)))
    worker.run()
    message = f"{' '.join(command)}: {output}" if returncode else ""
    state = "" if returncode else "up-to-date"
    assert events == [(returncode == 0, message, state)]
    assert len(calls) == 1
    assert calls[0].get("encoding") == "utf-8"
    assert calls[0].get("errors") == "replace"


def test_loggers_use_module_names() -> None:
    """logger 命名统一为 `__name__`（短名会让日志过滤不一致）。"""
    bad = []
    for f in (ROOT / "src").rglob("*.py"):
        if "__pycache__" in f.parts:
            continue
        for line in f.read_text(encoding="utf-8").splitlines():
            if re.match(r"\s*logger = logging\.getLogger\((?!__name__)", line):
                bad.append(f"{f.as_posix()}: {line.strip()}")
    assert not bad, bad


def _is_logger_factory(node, modules, factories) -> bool:
    if not isinstance(node, ast.Call):
        return False
    function = node.func
    if isinstance(function, ast.Name):
        return function.id in factories
    return (isinstance(function, ast.Attribute) and function.attr == "getLogger"
            and isinstance(function.value, ast.Name) and function.value.id in modules)


def _uses_module_name(call) -> bool:
    names = [*call.args, *(kw.value for kw in call.keywords if kw.arg == "name")]
    return len(names) == 1 and isinstance(names[0], ast.Name) and names[0].id == "__name__"


def _non_module_logger_lines(source) -> list[int]:
    tree = ast.parse(source)
    modules = {alias.asname or alias.name
               for node in ast.walk(tree) if isinstance(node, ast.Import)
               for alias in node.names if alias.name == "logging"}
    factories = {alias.asname or alias.name
                 for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
                 and node.module == "logging"
                 for alias in node.names if alias.name == "getLogger"}
    calls = [node for node in ast.walk(tree) if _is_logger_factory(node, modules, factories)]
    return [node.lineno for node in calls if not _uses_module_name(node)]


@pytest.mark.parametrize(("source", "expected"), [
    ('import logging\nlogger = logging.getLogger(__name__)', 0),
    ('import logging as log\nother = log.getLogger(\n    __name__\n)', 0),
    ('from logging import getLogger as factory\nlog = factory(name=__name__)', 0),
    ('import logging\nlogger = logging.getLogger("short")', 1),
    ('import logging\nother = logging.getLogger(\n    "short"\n)', 1),
    ('import logging as log\nother = log . getLogger ("short")', 1),
    ('from logging import getLogger as factory\nlog = factory("short")', 1),
    ('from logging import getLogger\nlog = getLogger()', 1),
    ('import logging\nexample = "logging.getLogger(123)"', 0),
    ('other.getLogger("unrelated")', 0),
])
def test_logger_ast_rule_samples(source, expected) -> None:
    assert len(_non_module_logger_lines(source)) == expected


def test_module_logger_names_with_ast() -> None:
    """Check real sources with the same rule exercised by the syntax samples."""
    bad = []
    for path in (ROOT / "src").rglob("*.py"):
        if "__pycache__" not in path.parts:
            bad.extend(f"{path.as_posix()}:{line}"
                       for line in _non_module_logger_lines(path.read_text(encoding="utf-8")))
    assert not bad, bad


# ── 5) 习惯面板空态 ────────────────────────────────────────

@pytest.fixture
def fixed_habit_day(monkeypatch) -> date:
    from src.models import habit

    reference = date(2026, 11, 29)

    class FixedHabitDate(date):
        @classmethod
        def today(cls) -> date:
            return reference

    monkeypatch.setattr(habit, "date", FixedHabitDate)
    assert habit.date.today() == reference
    return reference


def test_habit_panel_shows_empty_hint(qapp, sandbox, fixed_habit_day) -> None:
    """今天没有要做的日常时要有空态提示（此前整页空白，看着像坏了）。"""
    from src.i18n.loader import tr
    from src.ui.panels.habit_panel import HabitPanel, _HabitCard

    dm = DataManager(sandbox)
    other_day = fixed_habit_day.isoweekday() % 7 + 1
    habit_id = dm.habits.add_habit(
        {"name": "周六才做", "schedule": {"type": "weekly", "days": [other_day]}})
    assert dm.habits.is_active_today(habit_id) is False

    panel = HabitPanel(dm)
    panel._refresh()
    texts = [w.text() for w in panel.findChildren(QLabel)]
    assert any("今天没有要做的日常" in t for t in texts), texts[:10]
    hint = panel._empty_hint
    assert isinstance(hint, QLabel)
    assert hint.text() == tr("panel.habit.empty_today")
    assert hint.parentWidget() is panel._grid
    assert hint.isVisibleTo(panel._grid)
    assert not hint.isHidden()
    assert panel._cards == {}
    assert panel.findChildren(_HabitCard) == []
    panel._refresh()
    assert panel._empty_hint is hint
    assert hint.isVisibleTo(panel._grid)


def test_habit_panel_hides_empty_hint_when_cards_exist(qapp, sandbox, fixed_habit_day) -> None:
    from src.ui.panels.habit_panel import HabitPanel, _HabitCard

    dm = DataManager(sandbox)
    habit_id = dm.habits.add_habit({"name": "每天", "schedule": {"type": "daily"}})

    panel = HabitPanel(dm)
    panel._refresh()
    labels = panel.findChildren(QLabel)
    texts = [w.text() for w in labels]
    assert not any("今天没有要做的日常" in t for t in texts)
    assert [w for w in labels if w.text()]        # 有内容
    cards = panel.findChildren(_HabitCard, "habitCard")
    assert len(cards) == 1
    card = cards[0]
    assert card._hid == habit_id
    assert card.isVisibleTo(panel._grid)
    assert "每天" in [label.text() for label in card.findChildren(QLabel)]
    assert getattr(panel, "_empty_hint", None) is None
    assert set(panel._cards) == {habit_id}
    assert panel._cards[habit_id][0] is card


def test_habit_panel_empty_hint_tracks_card_transitions(qapp, sandbox, fixed_habit_day) -> None:
    from PySide6.QtCore import QCoreApplication, QEvent

    from src.i18n.loader import tr
    from src.ui.panels.habit_panel import HabitPanel, _HabitCard

    dm = DataManager(sandbox)
    panel = HabitPanel(dm)
    panel._refresh()
    assert panel._empty_hint.isVisibleTo(panel._grid)
    habit_id = dm.habits.add_habit({"name": "Daily card", "schedule": {"type": "daily"}})
    panel._refresh()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert getattr(panel, "_empty_hint", None) is None
    cards = panel.findChildren(_HabitCard, "habitCard")
    assert len(cards) == 1
    assert cards[0]._hid == habit_id
    assert cards[0].isVisibleTo(panel._grid)
    assert all(label.text() != tr("panel.habit.empty_today")
               for label in panel._grid.findChildren(QLabel))
    assert dm.habits.delete_habit(habit_id) is True
    panel._refresh()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert panel.findChildren(_HabitCard) == []
    assert panel._cards == {}
    assert panel._empty_hint.text() == tr("panel.habit.empty_today")
    assert panel._empty_hint.isVisibleTo(panel._grid)


@pytest.mark.parametrize("due_display", ["2026-11-30<b>", "2026-11-30 & <img src=x>"])
def test_ddl_cell_escapes_dynamic_text(qapp, monkeypatch, due_display) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QTextDocument

    from src.ui.panels import task_cells

    translated_days = "<b>in 3 days & counting</b>"
    monkeypatch.setattr(task_cells, "tr", lambda key, **kwargs: translated_days)
    label = task_cells.make_ddl_cell(qapp.font(), 0, due_display, 3, task_cells.get_colors())
    assert label.textFormat() == Qt.TextFormat.RichText
    document = QTextDocument()
    document.setHtml(label.text())
    assert document.toPlainText() == f"{due_display} {translated_days}"


def test_task_status_failure_restores_active_and_archived(qapp, sandbox, monkeypatch) -> None:
    from copy import deepcopy

    from PySide6.QtTest import QSignalSpy

    from src.ui.panels import task_cells

    dm = DataManager(sandbox)
    old_completion = (datetime.now() - timedelta(days=365)).isoformat()
    archived_id = dm.tasks.add({"title": "Archived", "status": "completed",
                                "completed_at": old_completion})
    assert dm.tasks._auto_archive() is True
    old_id = dm.tasks.add({"title": "Old completion", "status": "completed",
                           "completed_at": old_completion})
    target_id = dm.tasks.add({"title": "Pending"})
    assert dm.tasks.save() is True
    before = deepcopy(dm.tasks.data)
    disk_before = dm.tasks.file_path.read_bytes()
    changes = QSignalSpy(dm.data_changed)
    attempts = []
    warnings = []

    def reject_save() -> bool:
        attempts.append(deepcopy(dm.tasks.data))
        return False

    monkeypatch.setattr(dm.tasks, "save", reject_save)
    monkeypatch.setattr(task_cells, "warn_save_failed",
                        lambda parent, what: warnings.append((parent, what)))
    assert task_cells.commit_status(dm, target_id, True, None) is False
    assert len(attempts) == 1
    assert [task["id"] for task in attempts[0]["archived"]] == [archived_id, old_id]
    assert dm.tasks.data == before
    assert dm.tasks.tasks == before["tasks"]
    assert dm.tasks.archived == before["archived"]
    assert dm.tasks.file_path.read_bytes() == disk_before
    assert changes.count() == 0
    assert len(warnings) == 1


@pytest.mark.parametrize(("size", "expected"), [
    ("bad", 0), (None, 0), (-9, 0), (0, 0), (1024, 1024),
    ("2048", 2048), (True, 0), (float("nan"), 0), (float("inf"), 0),
    ({}, 0), ([], 0), (" 16 ", 16),
])
@pytest.mark.parametrize("notes", ["", "A note"])
def test_task_detail_tolerates_invalid_attachment_sizes(qapp, monkeypatch, size, expected, notes) -> None:
    from src.ui.panels import task_cells

    task = {"notes": notes, "attachments": [
        {"stored_name": "sample", "size": size},
        {"stored_name": "known", "size": 1024},
    ]}
    calls = []

    def translated(key, **values) -> str:
        calls.append((key, values))
        return key

    monkeypatch.setattr(task_cells, "tr", translated)
    key = "panel.task.detail_tooltip_both" if notes else "panel.task.detail_tooltip_files"
    values = {"files": 2, "size": task_cells.human_size(1024 + expected)}
    if notes:
        values["chars"] = len(notes)
    assert task_cells.detail_tooltip(task) == key
    assert calls == [(key, values)]
    cell = task_cells.make_detail_cell(task, lambda task_id: None)
    button = task_cells.detail_button(cell)
    assert button is not None
    assert button.toolTip() == key
    assert task_cells.detail_badge(cell) is not None


@pytest.mark.parametrize(("offset", "highlight", "expected"), [
    (-10, True, True), (0, True, True), (3, True, True),
    (4, True, False), (0, False, False), (None, True, False),
])
def test_task_ddl_highlight_uses_schedule_day(monkeypatch, offset, highlight, expected) -> None:
    from src.ui.panels import task_cells

    reference = date(2026, 11, 29)
    monkeypatch.setattr(task_cells, "schedule_date", lambda: reference)
    due = reference + timedelta(days=offset) if offset is not None else None
    assert task_cells.is_near_ddl(due, highlight) is expected


def test_task_ddl_displays_positive_overdue_days(qapp, monkeypatch) -> None:
    from PySide6.QtGui import QTextDocument

    from src.i18n import loader
    from src.ui.panels import task_cells

    monkeypatch.setattr(loader.I18nLoader, "_instance", None)
    monkeypatch.setattr(loader, "t", loader.I18nLoader())
    loader.t.load("zh-CN")
    reference = date(2026, 11, 29)
    monkeypatch.setattr(task_cells, "schedule_date", lambda: reference)
    due = reference - timedelta(days=10)
    assert task_cells.is_near_ddl(due, True) is True
    label = task_cells.make_ddl_cell(qapp.font(), 0, due.isoformat(),
                                     (due - task_cells.schedule_date()).days,
                                     task_cells.get_colors())
    document = QTextDocument()
    document.setHtml(label.text())
    text = document.toPlainText()
    assert due.isoformat() in text
    assert "已过期" in text
    assert "10天" in text
    assert "天后" not in text
    assert "-10" not in text
