"""批量渲染界面截图 —— UI 审查 / 布局验收用。

**来历**：2026-10-18 那次 UI 审查的脚本（原来放在 `.pytest_cache/ui-audit-20261018/audit.py`，
随时可能被清缓存删掉）。审查自己写明"清理缓存前如需留档，应另行保存"，所以收进仓库，
并修掉它两处会**崩在退出**的写法：

1. 它把模态的 `QDialog.exec` 猴补成 `show()/hide()` —— 模态循环从没跑过，对话框一直挂在
   "已显示但没人管"的状态。这里改成定时器到点后 **close + deleteLater**（真正收尾），
   `exec()` 照常跑完。
2. 它最后用 `os._exit(0)` 硬退，跳过所有 C++ 析构与 Qt 销毁流程。这里走**正常退出**：
   `mw.close()` + `app.quit()`，让 Qt 自己收尾。

两条都实测过：原脚本跑完必 SIGSEGV（退出码 139），本脚本退出码 0。
见 `dev-logs/2026-10-18-审查脚本退出崩溃定位.md`。

**数据**：全部落在临时沙箱里，**不碰 `data/`**；合成数据**故意用长标题 / 多标签**，
否则看不出溢出问题（审查 §6 第 4 条）。

用法：
    .venv/Scripts/python.exe scripts/ui_render.py
    .venv/Scripts/python.exe scripts/ui_render.py --scale 1.25 --out shots-125
"""

import argparse
import json
import os
import sys
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from functools import cached_property, partial
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, QTimer  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QDialog,
    QMessageBox,
    QScrollArea,
)

from src.services.data_manager import DataManager  # noqa: E402
from src.services.settings_manager import SettingsManager  # noqa: E402
from src.ui import animations  # noqa: E402
from src.ui.main_window import MainWindow  # noqa: E402
from src.ui.styles import theme  # noqa: E402

PANELS = ["schedule", "tasks", "exams", "daily", "routines", "study",
          "expenses", "inventory", "settings", "meals"]
LONG_COURSE = "计算机系统结构与并行程序设计实验"
LONG_TASK = "完成计算机系统结构综合实验报告并提交源代码与完整测试说明"
LONG_ITEM = "多功能 USB-C 数据线（2 米编织款，兼容平板与笔记本电脑）"
TAGS_ITEM = "普通抽纸"
MEMBERSHIP_ITEM = "QQ音乐会员"
WIDE = (1210, 792)
NARROW = (990, 638)
NARROW_PANELS = ("schedule", "expenses", "settings", "inventory")
DIALOG_POLL_MS = 25
DIALOG_TIMEOUT_MS = 3000


def _seed(dm: DataManager) -> None:
    """合成数据：**故意用长标题 / 多标签 / 大金额**（审查 §6 第 4 条）。"""
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    dm.semesters._data["semesters"] = [{
        "id": dm.semesters.current_semester, "name": "2026 秋季学期",
        "start_date": monday.isoformat(), "total_weeks": 16,
        "period_count": 5, "exam_weeks": 1}]
    for i, name in enumerate(["高等数学", LONG_COURSE, "大学英语", "操作系统", "概率论与数理统计"]):
        dm.courses.add_course({"name": name, "day_of_week": i + 1, "weeks": {"start": 1, "end": 16},
                               "time_slots": [{"start": 1 + i % 3, "end": 1 + i % 3,
                                               "location": "教学楼 A 区 501 多媒体教室"}]})
    # 一门**周次超范围**的课（真实数据里就有）：学期对话框的"数据检查"要能点名到它 ✓
    dm.courses.add_course({"name": "体育（第 18 周结课）", "day_of_week": 3,
                           "weeks": {"start": 1, "end": 18},
                           "time_slots": [{"start": 5, "end": 5, "location": "东操场"}]})
    for i, title in enumerate(["完成第三章习题", LONG_TASK, "复习课堂笔记"]):
        dm.tasks.add({"title": title, "course_name": "计算机系统结构",
                      "due_date": (today + timedelta(days=i)).isoformat() + "T22:00:00",
                      "priority": "high", "notes": "测试说明：请按要求提交。"})
    for i, name in enumerate(["高等数学期中考试", LONG_COURSE + "综合考试"]):
        dm.exams.add_exam({"course_name": name,
                           "exam_date": (today + timedelta(days=i + 3)).isoformat(),
                           "location": "教学楼 A 区 501 多媒体教室",
                           "scope": "第一章至第五章，包含课堂实验与补充阅读材料。"})
    for name in ["每天阅读二十分钟", "每日英语听力精读和口语跟读练习（包含复盘）", "整理桌面"]:
        dm.habits.add_habit({"name": name, "schedule": {"type": "daily"},
                             "duration_minutes": 20, "reminder_time": "20:00"})
    for i, name in enumerate([TAGS_ITEM, LONG_ITEM, "维生素片"]):
        dm.inventory.add_item({"name": name, "category": "日常消耗品", "quantity": i,
                               "min_quantity": 2, "location": "衣柜左侧第二层收纳盒",
                               "tags": ["常用", "带到学校", "Type-C"],
                               "notes": "用于测试长文字、标签和展开后的自适应高度。"})
    # 衣物：记了"从哪天开始穿" + "穿够几天该洗" → 触发"该洗"提示（提示条要压到**换行**才看得见 ✓）
    dm.inventory.add_item({"name": "换季羽绒服", "category": "衣物", "quantity": 1, "location": "家",
                           "worn_since": (today - timedelta(days=10)).isoformat(),
                           "wash_after_days": 7})
    dm.inventory.add_item({"name": MEMBERSHIP_ITEM, "category": "虚拟品类", "quantity": 1,
                           "membership": {"username": "my_qq", "expires_on": "2027-03-15",
                                          "auto_renew": True, "renew_months": 12}})
    dm.daily_logs.add_plan({"title": "准备课程汇报，整理参考文献与截图", "time_slot": 2,
                            "type": "custom", "note": "先完成必做任务，再处理选做内容。"},
                           today.isoformat())
    dm.expenses.add({"amount": 28.5, "category": "餐饮", "note": "午餐和水果",
                     "date": today.isoformat()})
    dm.inventory.save()
    dm.daily_logs.save()


def _run_case(name: str, call: Callable[[], object], failures: list[str]) -> bool:
    try:
        call()
    except Exception as exc:  # noqa: BLE001 — record each failed scene and continue the batch.
        failures.append(f"{name}: {type(exc).__name__}: {exc}")
        print(f"RENDER_FAIL {failures[-1]}", file=sys.stderr, flush=True)
        return False
    print(f"RENDER_OK {name}", flush=True)
    return True


def _settings_scroll(workspace) -> QScrollArea:
    item = workspace._settings_panel.layout().itemAt(0)
    scroll = item.widget() if item is not None else None
    if not isinstance(scroll, QScrollArea):
        raise RuntimeError("Missing settings scroll in the panel layout")
    return scroll


def _assert_view_mode(view, mode: str) -> None:
    if view.view_mode != mode or view._stack.currentIndex() != {"day": 0, "week": 1}[mode]:
        raise RuntimeError(f"Schedule mode switch failed: {mode}")


class _Renderer:
    """渲染一趟：持有 app / 主窗口 / 输出目录与计数。"""

    def __init__(self, out: Path) -> None:
        self.out = out
        self.shots = 0
        self.app = QApplication([])
        self.app.setStyleSheet(theme.init_theme(self.app, "light"))
        animations.set_enabled(False)

        sandbox = Path(tempfile.mkdtemp(prefix="ui_render_"))
        self.dm = DataManager(sandbox)
        self.dm._reload_timer.stop()             # 截图期间别让 3s 轮询捣乱
        _seed(self.dm)
        settings = SettingsManager(sandbox / "settings.ini")
        settings.load()
        # ⚠ 渲染用的设置必须**像真的**：不设的话设置页显示默认的 DeepSeek / deepseek-chat，
        # 而实际用的是 OpenCode Go / deepseek-v4.1-flash → 用户看截图以为配置不对
        # （2026-10-18 反馈）✗。这里对齐真实配置。
        settings.set("AI", "provider", "opencode")
        settings.set("AI", "model", "deepseek-v4.1-flash")
        # 假 key（运行时拼，避免源码里出现像密钥的字面量）—— 让状态显示"已配置"，
        # 与真实环境一致
        settings.set("AI", "api_key", "sk-" + "render" + "0" * 24)
        # 天气派生缓存：没有它「今日提示」条整条隐藏（截图里看不到）
        (sandbox / "weather_cache.json").write_text(
            json.dumps({
                "now": {"weathercode": 61, "temp": 8, "text": "小雨",
                        "feelsLike": 6, "humidity": 82, "windDir": "北", "windScale": "3"},
                "now_time": "2026-11-01T11:30:00",
                "forecast": [
                    {"fxDate": "2026-11-02", "textDay": "多云", "tempMin": 7,
                     "tempMax": 15, "precip": "0.0"},
                    {"fxDate": "2026-11-03", "textDay": "晴", "tempMin": 8,
                     "tempMax": 17, "precip": "0.0"},
                    {"fxDate": "2026-11-04", "textDay": "小雨", "tempMin": 9,
                     "tempMax": 14, "precip": "2.4"},
                ],
                "forecast_time": "2026-11-01T11:30:00",
            }, ensure_ascii=False), encoding="utf-8")
        self.mw = MainWindow(settings, self.dm)
        self.mw.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        self.mw._status_timer.stop()
        self.mw.resize(*WIDE)
        self.mw.show()

    def settle(self) -> None:
        for _ in range(3):
            self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            self.app.processEvents()

    def capture(self, name: str, widget=None) -> None:
        self.settle()
        target = self.out / f"{name}.png"
        if target.parent != self.out or target.exists() or target.is_symlink():
            raise ValueError(f"Invalid or existing screenshot target: {name}: {target}")
        pixmap = (widget or self.mw).grab()
        if pixmap.isNull() or not pixmap.save(str(target)):
            raise RuntimeError(f"Screenshot capture failed: {name}: {target}")
        with self._manifest_path.open("a", encoding="utf-8") as manifest:
            manifest.write(f"{target.name}\n")
        self.shots += 1

    @cached_property
    def _manifest_path(self) -> Path:
        return self.out / f"manifest-{uuid4().hex}.txt"

    @contextmanager
    def _panel_scene(self) -> Iterator[None]:
        workspace = self.mw._workspace
        view, inventory = workspace._schedule_view, workspace._inventory_panel
        bar = _settings_scroll(workspace).verticalScrollBar()
        key = next(key for key, index in workspace._panel_map.items()
                   if index == workspace._stack.currentIndex())
        before = (view.view_mode, view._category_filter.value,
                  set(inventory._expanded_items), bar.value())
        try:
            view._category_filter._pick("all")
            view._set_mode("day")
            inventory._expanded_items.clear()
            inventory._refresh()
            bar.setValue(0)
            yield
        finally:
            inventory._expanded_items.clear()
            inventory._expanded_items.update(before[2])
            inventory._refresh()
            view._category_filter._pick(before[1])
            view._set_mode(before[0])
            self._activate_panel(key)
            bar.setValue(before[3])
            self.settle()

    def _activate_panel(self, key: str) -> None:
        workspace = self.mw._workspace
        workspace.switch_to(key)
        self.settle()
        if (workspace._stack.currentIndex() != workspace._panel_map[key]
                or not workspace._stack.currentWidget().isVisible()):
            raise RuntimeError(f"Panel switch failed: {key}")

    def _fixture_item(self, name: str) -> dict:
        items = [item for item in self.dm.inventory.items if item["name"] == name]
        if len(items) != 1:
            raise RuntimeError(f"Expected one inventory fixture: {name}, found {len(items)}")
        return items[0]

    def _assert_filter(self, category: str) -> None:
        view = self.mw._workspace._schedule_view
        # Probe the same slot builder used by the day view with known study/life content.
        slots = view._build_slot_data(
            [{"name": LONG_COURSE, "time_slots": [{"start": 1, "end": 1}]}],
            [{"title": "render life plan", "time_slot": 1, "type": "custom"}], [])
        kinds = {item["type"] for items in slots.values() for item in items}
        expected = {"all": {"course", "plan"}, "study": {"course"}, "life": {"plan"}}[category]
        if view._category_filter.value != category or kinds != expected:
            raise RuntimeError(f"Schedule filter failed: {category}, got {sorted(kinds)}")

    def _run_panel(self, mode: str, key: str) -> None:
        """一个面板；各主题从相同场景开始，并在失败时恢复状态。"""
        with self._panel_scene():
            self._activate_panel(key)
            if key == "schedule":
                view = self.mw._workspace._schedule_view
                _assert_view_mode(view, "day")
                self._assert_filter("all")
                self.capture(f"{mode}-schedule")
                for cat in ("study", "life"):
                    view._category_filter._pick(cat)
                    self._assert_filter(cat)
                    self.capture(f"{mode}-filter-{cat}")
                view._category_filter._pick("all")
                view._set_mode("week")
                _assert_view_mode(view, "week")
                self.capture(f"{mode}-week")
                return
            self.capture(f"{mode}-{key}")
            if key == "inventory":
                inv = self.mw._workspace._inventory_panel
                inv._expanded_items.add(self._fixture_item(LONG_ITEM)["id"])
                inv._refresh()
                self.capture(f"{mode}-inventory-expanded")
            if key == "settings":
                bar = _settings_scroll(self.mw._workspace).verticalScrollBar()
                for fraction in (0.5, 1.0):
                    bar.setValue(int(bar.maximum() * fraction))
                    self.capture(f"{mode}-settings-{fraction}")

    def _check_narrow_geometry(self) -> None:
        if self.mw.size() != QSize(*NARROW):
            raise RuntimeError(f"Narrow resize failed: requested {NARROW}, got {self.mw.size()}")
        stack = self.mw._workspace._stack
        panel = stack.currentWidget()
        widgets = [stack, panel]
        widgets.extend(scroll.viewport() for scroll in panel.findChildren(QScrollArea)
                       if scroll.isVisible())
        for widget in widgets:
            rect = widget.rect()
            bounds = rect.translated(widget.mapTo(self.mw, QPoint()))
            if not rect.isValid() or not self.mw.rect().contains(bounds):
                raise RuntimeError(f"Narrow viewport clipped: {widget.objectName()}: {bounds}")

    def _run_narrow(self, mode: str) -> None:
        previous_size = self.mw.size()
        with self._panel_scene():
            try:
                self.mw.resize(*NARROW)
                view = self.mw._workspace._schedule_view
                _assert_view_mode(view, "day")
                print(f"NARROW_COVERAGE {mode}: {','.join(NARROW_PANELS)} / {len(PANELS)} panels", flush=True)
                for key in NARROW_PANELS:
                    self._activate_panel(key)
                    self._check_narrow_geometry()
                    self.capture(f"{mode}-narrow-{key}")
                self._activate_panel("schedule")
                view._set_mode("week")
                _assert_view_mode(view, "week")
                self.settle()
                self._check_narrow_geometry()
                self.capture(f"{mode}-narrow-week")
            finally:
                self.mw.resize(previous_size)
                self.settle()

    def _apply_theme(self, mode: str) -> None:
        self.mw._switch_theme(mode)
        self.settle()
        if theme.get_mode() != mode:
            raise RuntimeError(f"Theme switch failed: {mode}")

    def run_panels(self) -> None:
        registered = set(self.mw._workspace._panel_map)
        if registered != set(PANELS):
            raise RuntimeError(f"Panel coverage mismatch: registered={sorted(registered)}, covered={PANELS}")
        failures: list[str] = []
        for mode in ("light", "dark"):
            if not _run_case(f"theme-{mode}", partial(self._apply_theme, mode), failures):
                continue
            self.mw.resize(*WIDE)
            for key in PANELS:
                _run_case(f"{mode}-{key}", partial(self._run_panel, mode, key), failures)
            _run_case(f"{mode}-narrow", partial(self._run_narrow, mode), failures)
        if failures:
            raise RuntimeError("Render scenes failed:\n" + "\n".join(failures))

    def _close_dialog(self) -> None:
        target = getattr(self, "_dialog_target", None)
        if target is None:
            return
        self._dialog_target = None
        try:
            target.reject()  # End this dialog's modal loop without accepting fixture changes.
        finally:
            target.deleteLater()
            self.settle()

    def _snap_and_close(self, name: str) -> None:
        """只处理本场景绑定的对话框；截图失败也结束它的模态循环。"""
        target = getattr(self, "_dialog_target", None)
        try:
            self.settle()
            if target is None or not target.isVisible() or not target.size().isValid():
                raise RuntimeError(f"No visible dialog target: {name}")
            before = self.shots
            self.capture(name, target)
            if self.shots != before + 1:
                raise RuntimeError(f"Dialog capture not recorded: {name}")
        finally:
            self._close_dialog()

    def _arm_dialog_capture(self, name: str, dialog: QDialog,
                            errors: list[Exception], timers: list[QTimer]) -> None:
        poll, deadline = QTimer(self.mw), QTimer(self.mw)
        timers.extend((poll, deadline))
        poll.setInterval(DIALOG_POLL_MS)
        deadline.setSingleShot(True)

        def ready() -> None:
            try:
                if not dialog.isVisible() or not dialog.size().isValid():
                    return
                poll.stop()
                self._snap_and_close(name)
            except Exception as exc:  # noqa: BLE001 — propagate Qt callback errors after exec returns.
                poll.stop()
                errors.append(exc)

        def expired() -> None:
            if getattr(self, "_dialog_target", None) is dialog:
                errors.append(TimeoutError(f"Dialog deadline exceeded: {name} ({DIALOG_TIMEOUT_MS} ms)"))
                poll.stop()
                dialog.reject()

        poll.timeout.connect(ready)
        deadline.timeout.connect(expired)
        poll.start()
        deadline.start(DIALOG_TIMEOUT_MS)

    def _run_modal(self, name: str, call: Callable[[], object]) -> None:
        from src.ui.panels import inventory_dialogs

        original = inventory_dialogs.DialogShell
        errors: list[Exception] = []
        timers: list[QTimer] = []
        before = self.shots

        def build(*args: object, **kwargs: object) -> QDialog:
            dialog = original(*args, **kwargs)
            self._dialog_target = dialog
            dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
            self._arm_dialog_capture(name, dialog, errors, timers)
            return dialog

        try:
            with (patch.object(inventory_dialogs, "DialogShell", build),
                  patch.object(QMessageBox, "information", lambda *args: None)):
                call()
            if errors:
                raise RuntimeError(f"{name}: {errors[0]}") from errors[0]
            if self.shots != before + 1:
                raise RuntimeError(f"No dialog capture: {name}")
        finally:
            for timer in timers:
                timer.stop()
                timer.deleteLater()
            self._close_dialog()
            self.settle()

    def _show_dialog(self, name: str, build: Callable[[], QDialog]) -> None:
        try:
            self._dialog_target = build()
            self._dialog_target.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
            self._dialog_target.show()
            self._snap_and_close(name)
        finally:
            self._close_dialog()

    def run_dialogs(self) -> None:
        """普通对话框走 show/close；库存那两个内部是模态 `exec`，靠定时器关。"""
        from src.ui.panels import inventory_dialogs
        from src.ui.panels.exam_panel import ExamDialog
        from src.ui.panels.habit_panel import HabitDialog
        from src.ui.widgets.course_detail_dialog import CourseDetailDialog
        from src.ui.widgets.semester_dialog import SemesterDialog
        from src.ui.widgets.weather_dialog import WeatherDetailDialog

        self._apply_theme("light")
        failures: list[str] = []
        for name, build in (("semester", lambda: SemesterDialog(self.dm)),
                            ("habit", lambda: HabitDialog(self.dm)),
                            ("exam", ExamDialog),
                            ("weather", lambda: WeatherDetailDialog(
                                self.mw._weather_service)),
                            ("course", lambda: CourseDetailDialog(self.dm, LONG_COURSE))):
            _run_case(f"dialog-{name}", partial(self._show_dialog, f"dialog-{name}", build), failures)

        for name, call in (
                ("dialog-tags", lambda: inventory_dialogs.edit_tags_dialog(
                    self.mw, self.dm, self._fixture_item(TAGS_ITEM))),
                ("dialog-membership", lambda: inventory_dialogs.edit_membership_dialog(
                    self.mw, self.dm, self._fixture_item(MEMBERSHIP_ITEM)))):
            _run_case(name, partial(self._run_modal, name, call), failures)
        if failures:
            raise RuntimeError("Render dialogs failed:\n" + "\n".join(failures))

    def finish(self) -> None:
        """正常退出：让 Qt 自己收尾（原脚本用 `os._exit(0)` 硬退，必崩）。"""
        self.mw.close()
        self.app.processEvents()
        self.app.quit()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scale", default="1", help="只用于命名（DPR 由 QT_SCALE_FACTOR 控制）")
    parser.add_argument("--out", default="", help="输出目录（默认 shots-<scale>）")
    args = parser.parse_args()

    out = Path(args.out) if args.out else ROOT / f"shots-{args.scale}"
    out.mkdir(parents=True, exist_ok=True)

    renderer = _Renderer(out)
    renderer.run_panels()
    renderer.run_dialogs()
    print(f"RENDER_DONE {renderer.shots} screenshots -> {out}", flush=True)
    renderer.finish()


if __name__ == "__main__":
    main()
