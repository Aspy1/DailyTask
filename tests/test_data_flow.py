"""数据流回归：外部写入就地刷新 + save_all 覆盖面。

两个真实缺陷：

1. **TG/外部写入不刷新非课程面板**：`_auto_reload` 广播的是 `external`，
   而 `MainWorkspace._on_data_changed` 按域名字符串匹配（`"task" in "external"` 为假），
   于是作业/习惯/考试/记账/库存面板要等切页才更新 —— README 宣称的"TG 写入即时可见"不成立。
2. **`save_all()` 漏 exams / inventory**：退出或重启时未显式落盘的考试与库存改动会丢。
"""

import json
import time
from datetime import date
from pathlib import Path
from unittest.mock import Mock

from src.services.data_manager import DataManager
from src.services.settings_manager import SettingsManager
from src.ui.components.main_workspace import MainWorkspace
from src.ui.panels.task_cells import TITLE_COL


def _workspace(tmp_path) -> tuple[DataManager, MainWorkspace]:
    dm = DataManager(tmp_path)
    settings = SettingsManager(tmp_path / "settings.ini")
    settings.load()
    return dm, MainWorkspace(settings, dm, None)


def _per_semester_path(data_dir, name: str) -> Path:
    """按学期分文件后，课程/作业/考试在 `semesters/<当前学期>/` 下。"""
    from src.models import semester_paths

    return semester_paths.resolve(data_dir, name)


def test_per_semester_path_matches_active_semester(sandbox, qapp) -> None:
    dm = DataManager(sandbox)
    semester_id = dm.create_semester("路径合同", date(2027, 2, 22))
    assert dm.semesters.current_semester == semester_id

    for model, name in ((dm.courses, "courses.json"),
                        (dm.tasks, "tasks.json"), (dm.exams, "exams.json")):
        expected = sandbox / "semesters" / semester_id / name
        assert _per_semester_path(sandbox, name) == expected
        assert model.file_path == expected


def _external_append(path, key, item) -> None:
    """模拟 TG bot / 其它进程直接改文件。"""
    data = json.loads(path.read_text(encoding="utf-8"))
    data.setdefault(key, []).append(item)
    time.sleep(0.25)                      # 让 mtime 与 DataManager 记录的差值 > 0.1s
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def test_external_write_refreshes_task_panel_in_place(tmp_path, qapp, sandbox) -> None:
    dm, ws = _workspace(tmp_path)
    dm.tasks.add({"title": "原有作业", "due_date": "2026-01-01T23:00:00"})
    dm.tasks.save()
    dm.reload_all()

    ws._task_panel._status_filter = "all"
    ws.switch_to("tasks")
    assert ws._task_panel._table.rowCount() == 1
    panel = ws._task_panel
    table = panel._table

    _external_append(_per_semester_path(tmp_path, "tasks.json"), "tasks", {
        "id": "t_999", "title": "TG 写入的作业", "due_date": "2026-01-02T23:00:00",
        "status": "pending", "course_name": "", "tags": [],
    })
    dm._auto_reload()

    assert any(t["id"] == "t_999" for t in dm.tasks.tasks), "模型应已重载"
    assert ws._task_panel._table.rowCount() == 2, "外部写入后面板应就地刷新"
    assert ws._task_panel is panel
    assert panel._table is table
    added_rows = [row for row, task in enumerate(panel._row_tasks)
                  if task["id"] == "t_999"]
    assert len(added_rows) == 1
    assert table.item(added_rows[0], TITLE_COL).text() == "TG 写入的作业"
    assert {table.item(row, TITLE_COL).text() for row in range(table.rowCount())} == {
        "原有作业", "TG 写入的作业",
    }


def test_external_write_refreshes_exam_and_inventory_panels(tmp_path, qapp) -> None:
    dm, ws = _workspace(tmp_path)
    fired: list[str] = []
    for panel, key in ((ws._exam_panel, "exam"), (ws._inventory_panel, "inventory")):
        original = panel._refresh
        panel._refresh = lambda _p=original, _k=key: (fired.append(_k), _p())[1]

    dm.data_changed.emit("external")

    assert sorted(fired) == ["exam", "inventory"], fired


def test_domain_change_only_refreshes_that_panel(tmp_path, qapp) -> None:
    """域名字符串的单域广播不应连带刷其它面板（保持增量刷新的意义）。"""
    dm, ws = _workspace(tmp_path)
    fired: list[str] = []
    for panel, key in ((ws._task_panel, "task"), (ws._exam_panel, "exam"),
                       (ws._habit_panel, "habit"), (ws._expense_panel, "expense"),
                       (ws._inventory_panel, "inventory")):
        original = panel._refresh
        panel._refresh = lambda _p=original, _k=key: (fired.append(_k), _p())[1]

    dm.data_changed.emit("task")

    assert fired == ["task"], fired


def test_save_all_writes_every_model(tmp_path, qapp, sandbox, monkeypatch) -> None:
    dm, _ws = _workspace(tmp_path)
    dm.exams.add_exam({"course_name": "线性代数", "exam_date": "2026-12-11"})
    dm.inventory.add_item({"name": "纸巾", "quantity": 3})
    dm.daily_logs.add_plan({"title": "复习", "time_slot": 3}, day="2026-11-11")

    save_spies = []
    for model, name in dm._models():
        save = Mock(wraps=model.save, name=f"{name}.save")
        monkeypatch.setattr(model, "save", save)
        save_spies.append(save)

    dm.save_all()

    assert save_spies
    for save in save_spies:
        save.assert_called_once_with()

    def _disk(name) -> dict:
        return json.loads(_per_semester_path(tmp_path, name).read_text(encoding="utf-8")) \
            if name in ("exams.json", "tasks.json", "courses.json") \
            else json.loads((tmp_path / name).read_text(encoding="utf-8"))

    assert any(e["course_name"] == "线性代数" for e in _disk("exams.json")["exams"])
    assert any(i["name"] == "纸巾" for i in _disk("inventory.json")["items"])
    assert any(p["title"] == "复习" for p in _disk("daily_logs.json")["plans"]["2026-11-11"])


def test_timer_periods_match_architecture(tmp_path, qapp) -> None:
    """定时器周期是架构契约（ARCHITECTURE §6），改动需同步文档。

    ⚠ 必须保住引用：QObject/QTimer 被 GC 后会变成"already deleted"。
    """
    from src.services.git_sync import GitSync
    from src.services.reminder_service import ReminderService

    dm, _ws = _workspace(tmp_path)
    reminder = ReminderService(SettingsManager(tmp_path / "settings.ini"), dm)
    git = GitSync(tmp_path, tmp_path)

    assert dm._reload_timer.interval() == 3000        # 3s 外部改动轮询
    assert reminder._timer.interval() == 60_000       # 60s 提醒检查
    assert git._debounce.interval() == 30_000         # 30s Git 同步防抖


def test_auto_reload_reminder_recomputes_ddl_on_external(
    tmp_path, qapp, sandbox, monkeypatch, request,
) -> None:
    """外部改动后 DDL 计数也要重算（原先只认 "task" 域）。"""
    from src.services.reminder_service import ReminderService

    dm, _ws = _workspace(tmp_path)
    emailer = Mock()
    monkeypatch.setattr("src.services.reminder_service.email_sender.get_sender", lambda: emailer)
    rem = ReminderService(SettingsManager(tmp_path / "settings.ini"), dm)

    def _shutdown_reminder() -> None:
        rem.shutdown()
        assert not rem._timer.isActive()
        emailer.shutdown.assert_called_once_with()

    request.addfinalizer(_shutdown_reminder)
    monkeypatch.setattr("src.services.reminder_service.schedule_date",
                        lambda *_args: date(2026, 11, 29))
    counts: list[int] = []
    rem.ddl_alert.connect(counts.append)

    rem.start()                     # 连接 data_changed + 首轮检查
    assert counts == [0]
    counts.clear()

    urgent_id = dm.tasks.add({"title": "临期", "due_date": "2026-11-30T23:00:00"})
    dm.tasks.add({"title": "阈值当天", "due_date": "2026-12-02T23:00:00"})
    dm.tasks.add({"title": "阈值外", "due_date": "2026-12-03T23:00:00"})
    dm.tasks.add({"title": "已完成", "due_date": "2026-11-30T23:00:00",
                  "status": "completed"})
    dm.tasks.add({"title": "无截止日期"})
    dm.data_changed.emit("external")
    assert counts, "外部改动应触发一次 DDL 重算"
    assert counts == [2]

    assert dm.tasks.update(urgent_id, {"status": "completed"})
    dm.data_changed.emit("external")
    assert counts == [2, 1]
    rem._timer.stop()
    assert not rem._timer.isActive()


def test_hint_blink_refresh_preserves_timer_schedule(qapp, monkeypatch, request) -> None:
    from src.services.hints import Hint
    from src.ui.widgets.hint_bar import HintBar

    bar = HintBar()
    native_timer = bar._blink_timer
    request.addfinalizer(native_timer.stop)
    timer = Mock(wraps=native_timer)
    monkeypatch.setattr(bar, "_blink_timer", timer)
    hints = [Hint("blink", "闪烁提示", blink=True)]

    bar.show_hints(hints)
    timer_id = native_timer.timerId()
    assert native_timer.isActive()
    for _ in range(3):
        bar.show_hints(hints)
        assert native_timer.timerId() == timer_id
    timer.start.assert_called_once_with()

    native_timer.timeout.emit()
    assert bar._blink_on is True
    bar.show_hints([])
    assert not native_timer.isActive()
    assert bar._blink_on is False
    timer.stop.assert_called_once_with()
    bar.show_hints([])
    timer.stop.assert_called_once_with()

    bar.show_hints(hints)
    assert native_timer.isActive()
    assert timer.start.call_count == 2


def test_hint_blink_tick_preserves_chip_geometry(qapp, monkeypatch, request) -> None:
    from PySide6.QtCore import QEvent, QObject

    from src.services.hints import Hint
    from src.ui.widgets.hint_bar import HintBar
    from src.ui.widgets.rounded_button import RoundedButton

    bar = HintBar()
    request.addfinalizer(bar._blink_timer.stop)
    bar.show_hints([Hint("blink", "闪烁提示", blink=True), Hint("still", "普通提示")])
    chips = [child for child in bar.children() if isinstance(child, RoundedButton)]
    assert len(chips) == 2
    blinking = bar._blink_chips[0][0]
    still = next(chip for chip in chips if chip is not blinking)
    for chip in chips:
        chip.ensurePolished()
    geometry = [(chip.geometry(), chip.sizeHint(), chip.minimumSizeHint()) for chip in chips]
    normal_style = blinking._original_qss
    blink_styles = Mock(wraps=blinking.setStyleSheet)
    still_styles = Mock(wraps=still.setStyleSheet)
    monkeypatch.setattr(blinking, "setStyleSheet", blink_styles)
    monkeypatch.setattr(still, "setStyleSheet", still_styles)
    style_changes = []

    class StyleChanges(QObject):
        def eventFilter(self, watched, event) -> bool:
            if event.type() == QEvent.Type.StyleChange:
                style_changes.append(watched)
            return False

    observer = StyleChanges(bar)
    for chip in chips:
        chip.installEventFilter(observer)
    for expected_on in (True, False):
        before = len(style_changes)
        bar._blink_timer.timeout.emit()
        assert bar._blink_on is expected_on
        assert len(style_changes) > before
        assert all(chip is blinking for chip in style_changes)
        assert [(chip.geometry(), chip.sizeHint(), chip.minimumSizeHint())
                for chip in chips] == geometry
        assert (blinking._original_qss != normal_style) is expected_on
    assert blink_styles.call_count == 2
    still_styles.assert_not_called()


def test_hint_dismiss_after_midnight_expires_previous_keys(qapp, monkeypatch, request) -> None:
    from src.services.hints import Hint
    from src.ui.widgets import hint_bar
    from src.ui.widgets.rounded_button import RoundedButton

    clock = Mock(wraps=date)
    clock.today.return_value = date(2026, 11, 28)
    monkeypatch.setattr(hint_bar, "date", clock)
    bar = hint_bar.HintBar()
    request.addfinalizer(bar._blink_timer.stop)
    bar.show_hints([Hint("a", "提示A"), Hint("b", "提示B")])
    bar._dismiss("a")
    assert bar._dismissed == {"a"}

    clock.today.return_value = date(2026, 11, 29)
    bar._dismiss("b")
    assert bar._dismissed_on == clock.today.return_value.isoformat()
    assert bar._dismissed == {"b"}
    chips = [child for child in bar.children() if isinstance(child, RoundedButton)]
    assert len(chips) == 1
    assert "提示A" in chips[0].text()
    assert "提示B" not in chips[0].text()
    bar._dismiss("b")
    assert bar._dismissed == {"b"}
