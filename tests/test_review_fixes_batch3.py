"""第三批整改的回归测试（复盘 329/388/409/427/431/450）。"""
# ruff: noqa: ANN003, ANN202, RUF012
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


# ── 329: routine 保存失败仍 emit ──────────────────────────────────────────


def test_routine_save_failure_does_not_emit(qapp, monkeypatch) -> None:
    from src.ui.panels import routine_panel

    emitted: list[str] = []

    class FakeRoutines:
        def save(self) -> bool:
            return False

    panel = routine_panel.RoutinePanel.__new__(routine_panel.RoutinePanel)
    panel._dm = type("DM", (), {"routines": FakeRoutines(),
                                "data_changed": type("S", (), {"emit": staticmethod(emitted.append)})()})()
    panel._refresh = lambda: None
    warned: list[tuple] = []
    monkeypatch.setattr(routine_panel.QMessageBox, "warning",
                        staticmethod(lambda *a, **k: warned.append(a)))
    panel._save_and_refresh()
    assert warned and emitted == []


# ── 388: 脏 time_slots 让整张课表画不出来 ─────────────────────────────────


def test_place_all_skips_dirty_slots(qapp, monkeypatch) -> None:
    from PySide6.QtWidgets import QWidget

    from src.ui.widgets.course_table import CourseTable

    placed: list[tuple] = []
    holder = QWidget()
    holder._period_count = 6
    holder._last_conflicts = {}
    holder._place_course = lambda *a, **k: placed.append(a)
    holder._place_conflict = lambda *a, **k: None

    CourseTable._place_all(holder, [
        {"day_of_week": 1, "time_slots": [{"start": "x", "end": 2}]},
        {"day_of_week": 1, "time_slots": [{"start": 2, "end": None}]},
        {"day_of_week": 2, "time_slots": [{"start": 3, "end": 4}]},
    ])
    assert len(placed) == 1, "只有合法那一节应被放置"
    assert placed[0][2] == 1                    # day index = day_of_week-1


# ── 409: 新建学期没有确认、也不检查 id ────────────────────────────────────


def _fake_semester_dialog(create_returns: str):
    from PySide6.QtCore import QDate
    from PySide6.QtWidgets import QWidget

    from src.ui.widgets.semester_dialog import SemesterDialog

    class FakeLine:
        def text(self) -> str:
            return " 2027 春 "

    class FakeDate:
        def date(self):
            return QDate(2027, 2, 22)

    class FakeSpin:
        def __init__(self, value: int) -> None:
            self._v = value

        def value(self) -> int:
            return self._v

    class FakeLabel:
        def __init__(self) -> None:
            self.text = ""

        def setText(self, text: str) -> None:
            self.text = text

        def setStyleSheet(self, _css: str) -> None:
            pass

    class FakeDM:
        def __init__(self) -> None:
            self.calls: list[dict] = []

        def create_semester(self, **kw):
            self.calls.append(kw)
            return create_returns

    w = QWidget()
    w._start_input = FakeDate()
    w._name_input = FakeLine()
    w._weeks_input = FakeSpin(18)
    w._periods_input = FakeSpin(5)
    w._exam_input = FakeSpin(2)
    w._issues_label = FakeLabel()
    w._dm = FakeDM()
    w._refresh = lambda: None
    return SemesterDialog, w


def test_semester_create_requires_confirmation(qapp, monkeypatch) -> None:
    from src.ui.widgets import semester_dialog as sd

    SemesterDialog, w = _fake_semester_dialog("sem_1")
    monkeypatch.setattr(sd.QMessageBox, "question",
                        staticmethod(lambda *a, **k: sd.QMessageBox.StandardButton.No))
    SemesterDialog._on_create(w)
    assert w._dm.calls == [], "取消确认时不该创建"


def test_semester_create_reports_failure(qapp, monkeypatch) -> None:
    from src.ui.widgets import semester_dialog as sd

    SemesterDialog, w = _fake_semester_dialog("")
    monkeypatch.setattr(sd.QMessageBox, "question",
                        staticmethod(lambda *a, **k: sd.QMessageBox.StandardButton.Yes))
    SemesterDialog._on_create(w)
    assert len(w._dm.calls) == 1
    assert w._issues_label.text and "失败" in w._issues_label.text


# ── 427: AI 命名空间没有 amount → AttributeError ──────────────────────────


def test_consume_defaults_amount_when_missing(monkeypatch) -> None:
    import argparse

    from scripts import actions_cmds_items as items

    used: list[int] = []
    item = {"id": "i_1", "name": "洗手液", "quantity": 1, "unit": "瓶"}
    monkeypatch.setattr(items, "load", lambda name: {"items": [item]})
    monkeypatch.setattr(items, "save", lambda name, data: None)
    monkeypatch.setattr(items, "now_iso", lambda: "t")
    monkeypatch.setattr(items, "apply_consume",
                        lambda it, amount: used.append(amount) or it.update(
                            {"remaining_doses": 0}))
    monkeypatch.setattr(items, "InventoryModel",
                        type("M", (), {"derive_status": staticmethod(lambda it: "不足")}))
    monkeypatch.setattr(items, "emit", lambda *a, **k: None)
    items.cmd_consume(argparse.Namespace(id="i_1"))       # 没有 amount 字段
    assert used == [1], "缺 amount 时按 1 处理"


# ── 431: 错误提示里的选项名与真实参数不一致 ──────────────────────────────


def test_finance_set_error_lists_real_options() -> None:
    import argparse

    import pytest

    from scripts import actions_cmds_finance as fin
    from scripts.actions_core import ActionError

    with pytest.raises(ActionError) as exc:
        fin.cmd_finance_set(argparse.Namespace())
    msg = str(exc.value)
    assert "--monthly-income" in msg and "--fixed-expenses" in msg


# ── 450: 点名开关保存失败仍 emit/返回新状态 ──────────────────────────────


def test_toggle_attendance_rolls_back_on_save_failure() -> None:
    from src.ui.widgets.course_table import toggle_course_attendance

    course = {"id": "c1", "name": "高数", "reminders": {"attendance": False}}
    emitted: list[str] = []

    class FakeCourses:
        courses = [course]

        def update_course(self, cid, patch):
            for c in self.courses:
                if c["id"] == cid:
                    c["reminders"] = patch["reminders"]

        def save(self) -> bool:
            return False

    class FakeDM:
        courses = FakeCourses()
        data_changed = type("S", (), {"emit": staticmethod(emitted.append)})()

    assert toggle_course_attendance(FakeDM(), "c1") is False
    assert course["reminders"]["attendance"] is False, "保存失败要回滚"
    assert emitted == []


# ── 481: as_int(5.0) 返回 None（JSON 数字就是 float） ─────────────────────


def test_coerce_as_int_accepts_float() -> None:
    from src.models.coerce import as_int

    assert as_int(5.0) == 5
    assert as_int(5) == 5
    assert as_int("5") == 5
    assert as_int("5.0") is None          # 字符串小数不硬转（保持原语义）
    assert as_int(None) is None and as_int("x") is None
    assert as_int(True) is None


# ── 565: 前缀比较把 "2026-11-2" 当成 "2026-11-24" ────────────────────────


def test_same_moment_requires_boundary() -> None:
    from src.services.ai_verify import _same_moment

    assert _same_moment("2026-11-24T09:30", "2026-11-24T09:30:00")
    assert _same_moment("2026-11-24", "2026-11-24T09:30:00")
    assert not _same_moment("2026-11-2", "2026-11-24T09:30:00")
    assert not _same_moment("", "2026-11-24")


# ── 595: 期望值没做去重，写入端会去重 → 永远 MISMATCH ────────────────────


def test_check_set_locations_normalizes_like_writer(tmp_path) -> None:
    import json

    from src.services.ai_verify import VERIFIED, _check_set_locations

    (tmp_path / "inventory.json").write_text(
        json.dumps({"locations": ["家", "学校"]}, ensure_ascii=False), encoding="utf-8")
    state, detail = _check_set_locations({}, {"values": " 家 , 学校 , 家 "}, tmp_path)
    assert state == VERIFIED, detail


# ── 1819: format_for_ai 抛异常时 fetch_text_for_ai 并不“永不抛” ───────────


def test_fetch_text_for_ai_never_raises(monkeypatch) -> None:
    from src.services import openmeteo

    monkeypatch.setattr(openmeteo, "_request", lambda *a, **k: {"hourly": {}})
    monkeypatch.setattr(openmeteo, "format_for_ai",
                        lambda *a, **k: (_ for _ in ()).throw(ValueError("Invalid isoformat string")))
    text = openmeteo.fetch_text_for_ai()
    assert "暂不可用" in text


# ── 265: 重命名课程保存失败仍 emit ────────────────────────────────────────


def test_rename_course_rolls_back_on_save_failure(qapp, monkeypatch) -> None:
    from PySide6.QtWidgets import QInputDialog, QWidget

    from src.ui.panels import course_panel

    emitted: list[str] = []
    course = {"id": "c1", "name": "旧名"}

    class FakeCourses:
        courses = [course]

        def update_course(self, cid, patch):
            for c in self.courses:
                if c["id"] == cid:
                    c.update(patch)

        def save(self) -> bool:
            return False

    panel = QWidget()
    panel._dm = type("DM", (), {"courses": FakeCourses(),
                                "data_changed": type("S", (), {"emit": staticmethod(emitted.append)})()})()
    panel._refresh = lambda: None
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("新名", True)))
    warned: list[tuple] = []
    monkeypatch.setattr(course_panel.QMessageBox, "warning",
                        staticmethod(lambda *a, **k: warned.append(a)))
    course_panel.CoursePanel._rename_course(panel, "c1")
    assert course["name"] == "旧名", "保存失败要回滚"
    assert warned and emitted == []


# ── 401: 课程脏节次让整页日程崩 ──────────────────────────────────────────


def test_add_course_to_slots_skips_dirty_slots() -> None:
    from src.ui.widgets.schedule_slots import add_course_to_slots

    slots = {i: [] for i in range(1, 7)}
    add_course_to_slots(slots, {"name": "高数", "time_slots": [
        {"start": None, "end": 2}, {"start": "x", "end": 3}, {"start": 2, "end": 3}]})
    assert [k for k, v in slots.items() if v] == [2, 3]
    assert slots[2][0]["name"] == "高数"


# ── 380: 只有 hover 色、没有 normal 时 paintEvent KeyError ────────────────


def test_rounded_button_paints_without_normal_color(qapp) -> None:
    from PySide6.QtGui import QColor

    from src.ui.widgets.rounded_button import RoundedButton

    btn = RoundedButton("x")
    btn.resize(80, 30)
    btn._bg = {"hover": QColor("#123456")}
    btn.grab()                       # 不抛 KeyError
    btn.setEnabled(False)
    btn.grab()


# ── 396: DDL 快照无上界 ──────────────────────────────────────────────────


def test_snapshot_ddl_lines_are_capped() -> None:
    from src.ui.widgets.schedule_snapshot import ddl_lines

    class FakeTasks:
        pending = [{"title": f"t{i}", "due_date": f"2026-12-{i:02d}T23:59:00"}
                   for i in range(1, 26)]

    class FakeDM:
        tasks = FakeTasks()

    lines = ddl_lines(FakeDM())
    assert "共25项" in lines[0] and "仅列最近 20 条" in lines[0]
    body = [ln for ln in lines if ln.startswith("  ●")]
    assert len(body) == 20, f"应只列 20 条，实际 {len(body)}"
    assert body[0].endswith("截止: 2026-12-01 23:59")


# ── 657: 时段写死 6，7–12 节的课消失 ─────────────────────────────────────


def test_build_slot_data_uses_period_count(qapp) -> None:
    from src.ui.widgets.schedule_view import ScheduleView

    class FakeCourses:
        def get_period_count(self) -> int:
            return 8

    class FakeDM:
        courses = FakeCourses()

    view = ScheduleView.__new__(ScheduleView)
    view._dm = FakeDM()
    view._category_filter = type("F", (), {"value": "all"})()
    data = view._build_slot_data(
        [{"name": "高数", "day_of_week": 1, "time_slots": [{"start": 7, "end": 7}]}],
        [], [])
    assert data.get(7), "第 7 节应落在 7 号桶"
    assert len(data) == 8
