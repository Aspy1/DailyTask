"""第三批整改的回归测试（复盘 329/388/409/427/431/450）。"""
# ruff: noqa: ANN002, ANN003, ANN202, RUF012
from __future__ import annotations

from copy import deepcopy
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


# ── 329: routine 保存失败仍 emit ──────────────────────────────────────────


def test_routine_save_failure_does_not_emit(qapp, monkeypatch) -> None:
    from src.ui.panels import routine_panel

    emitted: list[str] = []
    saved: list[None] = []
    refreshed: list[None] = []

    class FakeRoutines:
        def save(self) -> bool:
            saved.append(None)
            return False

    panel = routine_panel.RoutinePanel.__new__(routine_panel.RoutinePanel)
    panel._dm = type("DM", (), {"routines": FakeRoutines(),
                                "data_changed": type("S", (), {"emit": staticmethod(emitted.append)})()})()
    panel._refresh = lambda: refreshed.append(None)
    warned: list[tuple] = []
    monkeypatch.setattr(routine_panel.QMessageBox, "warning",
                        staticmethod(lambda *a, **k: warned.append(a)))
    panel._save_and_refresh()
    assert warned and emitted == []
    assert saved == [None]
    assert refreshed == []
    assert warned == [(panel, routine_panel.tr("common.save_failed_title"),
                       routine_panel.tr("common.msg_save_failed"))]


# ── 388: 脏 time_slots 让整张课表画不出来 ─────────────────────────────────


def test_place_all_skips_dirty_slots(qapp) -> None:
    from PySide6.QtWidgets import QWidget

    from src.ui.widgets.course_table import CourseTable

    holder = QWidget()
    holder._period_count = 6
    holder._last_conflicts = {}
    holder._specs_for_course = lambda course, drawn: CourseTable._specs_for_course(
        holder, course, drawn)
    holder._conflict_spec = lambda day, cell: CourseTable._conflict_spec(holder, day, cell)
    valid_course = {"id": "c_valid", "day_of_week": 2, "location": "default",
                    "time_slots": [{"start": 3, "end": 4, "location": "Room 201"}]}
    specs = CourseTable._chip_specs(holder, [
        {"day_of_week": 1, "time_slots": [{"start": "x", "end": 2}]},
        {"day_of_week": 1, "time_slots": [{"start": 2, "end": None}]},
        valid_course,
    ])
    assert len(specs) == 1, "只有合法那一节应被放入"
    assert specs[0]["col"] == 1 and specs[0]["start"] == 2
    assert specs[0] == {
        "key": (2, 1), "start": 2, "end": 4, "col": 1, "kind": "course",
        "course": valid_course, "location": "Room 201",
        "sig": ("course", repr(valid_course), "Room 201", 2, 4),
    }
    assert specs[0]["course"] is valid_course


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
    w._refresh_calls = []
    w._refresh = lambda: w._refresh_calls.append(None)
    return SemesterDialog, w


def test_semester_create_passes_all_form_values(qapp, monkeypatch) -> None:
    from src.ui.widgets import semester_dialog as sd

    SemesterDialog, w = _fake_semester_dialog("sem_1")
    w._weeks_input._v = 19
    w._periods_input._v = 7
    w._exam_input._v = 3
    questions: list[tuple] = []
    monkeypatch.setattr(sd.QMessageBox, "question",
                        staticmethod(lambda *a, **k: questions.append((a, k))
                                     or sd.QMessageBox.StandardButton.Yes))
    SemesterDialog._on_create(w)
    assert w._dm.calls == [{
        "name": "2027 春", "start": date(2027, 2, 22),
        "total_weeks": 19, "period_count": 7, "exam_weeks": 3,
    }]
    assert questions == [(
        (w, sd.tr("dialog.semester.confirm_create_title"),
         sd.tr("dialog.semester.confirm_create_body", name="2027 春",
               start="2027-02-22", weeks=19, exam=3, periods=7)),
        {},
    )]
    assert w._refresh_calls == [None]
    assert w._issues_label.text == sd.tr("dialog.semester.created", name="2027 春")


def test_semester_create_requires_confirmation(qapp, monkeypatch) -> None:
    from src.ui.widgets import semester_dialog as sd

    SemesterDialog, w = _fake_semester_dialog("sem_1")
    questions: list[tuple] = []
    monkeypatch.setattr(sd.QMessageBox, "question",
                        staticmethod(lambda *a, **k: questions.append((a, k))
                                     or sd.QMessageBox.StandardButton.No))
    SemesterDialog._on_create(w)
    assert w._dm.calls == [], "取消确认时不该创建"
    assert questions == [(
        (w, sd.tr("dialog.semester.confirm_create_title"),
         sd.tr("dialog.semester.confirm_create_body", name="2027 春",
               start="2027-02-22", weeks=18, exam=2, periods=5)),
        {},
    )]
    assert w._refresh_calls == []
    assert w._issues_label.text == ""


def test_semester_create_reports_failure(qapp, monkeypatch) -> None:
    from src.ui.widgets import semester_dialog as sd

    SemesterDialog, w = _fake_semester_dialog("")
    monkeypatch.setattr(sd.QMessageBox, "question",
                        staticmethod(lambda *a, **k: sd.QMessageBox.StandardButton.Yes))
    SemesterDialog._on_create(w)
    assert len(w._dm.calls) == 1
    assert w._issues_label.text and "失败" in w._issues_label.text
    assert w._dm.calls == [{
        "name": "2027 春", "start": date(2027, 2, 22),
        "total_weeks": 18, "period_count": 5, "exam_weeks": 2,
    }]
    assert w._refresh_calls == []
    assert w._issues_label.text == sd.tr("dialog.semester.create_failed")


# ── 427: AI 命名空间没有 amount → AttributeError ──────────────────────────


def test_consume_defaults_amount_when_missing(monkeypatch, sandbox) -> None:
    import argparse

    import pytest

    from scripts import actions_cmds_items as items

    used: list[int] = []
    saved: list[tuple[str, dict]] = []
    emitted: list[str] = []
    events: list[str] = []
    item = {"id": "i_1", "name": "洗手液", "quantity": 1, "unit": "瓶"}
    monkeypatch.setattr(items, "load", lambda name: {"items": [item]})
    monkeypatch.setattr(items, "save",
                        lambda name, data: saved.append((name, deepcopy(data))) or events.append("save"))
    monkeypatch.setattr(items, "now_iso", lambda: "t")
    monkeypatch.setattr(items, "apply_consume",
                        lambda it, amount: used.append(amount) or it.update(
                            {"remaining_doses": 0}))
    monkeypatch.setattr(items, "InventoryModel",
                        type("M", (), {"derive_status": staticmethod(lambda it: "不足")}))
    monkeypatch.setattr(items, "emit",
                        lambda message: emitted.append(message) or events.append("emit"))
    items.cmd_consume(argparse.Namespace(id="i_1"))       # 没有 amount 字段
    assert used == [1], "缺 amount 时按 1 处理"
    expected = {"id": "i_1", "name": "洗手液", "quantity": 1, "unit": "瓶",
                "remaining_doses": 0, "status": "不足", "updated_at": "t"}
    expected_saved = [("inventory.json", {"items": [expected]})]
    expected_output = ["OK consume i_1 | 剩 0 （1瓶 · 不足）"]
    assert item == expected
    assert saved == expected_saved
    assert emitted == expected_output
    assert events == ["save", "emit"]

    items.cmd_consume(argparse.Namespace(id="i_1", amount=3))
    assert used == [1, 3]
    assert saved == expected_saved * 2
    assert emitted == expected_output * 2
    assert events == ["save", "emit"] * 2

    with pytest.raises(ValueError):
        items.cmd_consume(argparse.Namespace(id="i_1", amount="invalid"))
    assert used == [1, 3]
    assert saved == expected_saved * 2
    assert emitted == expected_output * 2
    assert events == ["save", "emit"] * 2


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
    saved: list[None] = []

    class FakeCourses:
        courses = [course]

        def update_course(self, cid, patch):
            for c in self.courses:
                if c["id"] == cid:
                    c["reminders"] = patch["reminders"]

        def save(self) -> bool:
            saved.append(None)
            return False

    class FakeDM:
        courses = FakeCourses()
        data_changed = type("S", (), {"emit": staticmethod(emitted.append)})()

    assert toggle_course_attendance(FakeDM(), "c1") is False
    assert course["reminders"]["attendance"] is False, "保存失败要回滚"
    assert emitted == []
    assert saved == [None]


@pytest.mark.parametrize("initial", [False, True])
def test_toggle_attendance_restores_complete_reminders_on_save_failure(initial: bool) -> None:
    from src.ui.widgets.course_table import toggle_course_attendance

    before = {"attendance": initial, "lead_minutes": 45,
              "email": True, "custom": {"channels": ["tray", "email"]}}
    course = {"id": "c1", "reminders": deepcopy(before)}
    emitted: list[str] = []
    saved: list[dict] = []
    updates: list[tuple] = []

    class FakeCourses:
        courses = [course]

        def update_course(self, cid, patch):
            updates.append((cid, deepcopy(patch)))
            if cid == course["id"]:
                course.update(patch)

        def save(self) -> bool:
            saved.append(deepcopy(course["reminders"]))
            return False

    dm = type("DM", (), {"courses": FakeCourses(),
                        "data_changed": type("S", (), {"emit": staticmethod(emitted.append)})()})()
    assert toggle_course_attendance(dm, "c1") is initial
    assert course["reminders"] == before
    assert emitted == []
    attempted = {**before, "attendance": not initial}
    assert saved == [attempted]
    assert updates == [("c1", {"reminders": attempted}), ("c1", {"reminders": before})]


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
    assert not btn.grab().isNull()   # 没有 normal 色也不许抛 KeyError
    btn.setEnabled(False)
    assert not btn.grab().isNull()


# ── 396: DDL 快照无上界 ──────────────────────────────────────────────────


def test_snapshot_ddl_lines_are_capped() -> None:
    from src.ui.widgets.schedule_snapshot import ddl_lines

    class FakeTasks:
        pending = [{"title": f"t{i}", "due_date": f"2026-12-{i:02d}T23:59:00"}
                   for i in range(1, 26)]
        pending = pending[::2] + pending[1::2]

    class FakeDM:
        tasks = FakeTasks()

    lines = ddl_lines(FakeDM())
    assert "共25项" in lines[0] and "仅列最近 20 条" in lines[0]
    body = [ln for ln in lines if ln.startswith("  ●")]
    assert len(body) == 20, f"应只列 20 条，实际 {len(body)}"
    assert body[0].endswith("截止: 2026-12-01 23:59")
    titles = [line.split()[1] for line in body]
    assert titles == [f"t{i}" for i in range(1, 21)]
    assert titles[-1] == "t20"
    assert body[-1].endswith("2026-12-20 23:59")
    assert "t21" not in titles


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


# ── 628: build_theme("dark") 里混进浅色 surface ──────────────────────────

def test_build_theme_uses_argument_mode_for_surfaces(monkeypatch) -> None:
    from src.ui.styles import theme

    monkeypatch.setattr(theme, "_current_mode", "light")
    monkeypatch.setattr(theme, "_color_cache", None)
    assert theme.get_mode() == "light"
    assert theme.get_colors() is theme.TOKENS["light"]

    dark_page = theme.TOKENS["dark"][theme.SURFACES["page"]]
    light_page = theme.TOKENS["light"][theme.SURFACES["page"]]
    assert dark_page != light_page

    qss = theme.build_theme("dark")          # 全局 mode 仍是默认 light
    assert f"QMainWindow {{ background-color: {dark_page}; }}" in qss
    assert f"QMainWindow {{ background-color: {light_page}; }}" not in qss
    assert theme.get_mode() == "light"

    monkeypatch.setattr(theme, "_current_mode", "dark")
    monkeypatch.setattr(theme, "_color_cache", None)
    assert theme.get_colors() is theme.TOKENS["dark"]
    light_qss = theme.build_theme("light")
    assert f"QMainWindow {{ background-color: {light_page}; }}" in light_qss
    assert f"QMainWindow {{ background-color: {dark_page}; }}" not in light_qss
    assert theme.get_mode() == "dark"


# ── 370: 开关几何写死 44/24，令牌改了会错位 ─────────────────────────────

def test_toggle_switch_geometry_follows_tokens(qapp, monkeypatch) -> None:
    from src.ui.widgets import toggle_switch as ts

    calls: dict[str, list[tuple]] = {"round": [], "ellipse": []}

    class FakePainter:
        class RenderHint:
            Antialiasing = 0

        def __init__(self, *_a, **_k) -> None:
            pass

        def setRenderHint(self, *_a) -> None:
            pass

        def setBrush(self, *_a) -> None:
            pass

        def setPen(self, *_a) -> None:
            pass

        def drawRoundedRect(self, *args) -> None:
            calls["round"].append(args)

        def drawEllipse(self, *args) -> None:
            calls["ellipse"].append(args)

        def end(self) -> None:
            pass

    monkeypatch.setattr(ts, "QPainter", FakePainter)
    monkeypatch.setattr(ts, "TOGGLE_W", 60)
    monkeypatch.setattr(ts, "TOGGLE_H", 30)
    monkeypatch.setattr(ts, "get_colors", lambda: {
        "accent": "#111111", "fg_disabled": "#222222",
        "fg_on_fill": "#333333", "focus_ring": "#444444"})

    w = ts.ToggleSwitch()
    w._checked = True
    w.paintEvent(None)

    assert calls["round"][0][:4] == (0, 0, 60, 30), calls["round"][0]
    assert calls["round"][0][4:] == (15.0, 15.0)
    # 滑块 = h-4 = 26，开态贴右侧：60-26-2 = 32
    assert calls["ellipse"][0][:5] == (32, 2, 26, 26), calls["ellipse"][0]


# ── 395: 换肤一整段 try，前面失败后面不刷新 ─────────────────────────────

def test_schedule_refresh_theme_isolates_each_part(monkeypatch, caplog) -> None:
    from src.ui.widgets.schedule_view import ScheduleView

    ran: list[str] = []

    def boom() -> None:
        raise ValueError("脏数据")

    view = ScheduleView.__new__(ScheduleView)
    view._style_mode_buttons = lambda: ran.append("buttons")
    view._hint_bar = type("H", (), {"refresh": staticmethod(lambda: ran.append("hint"))})()
    view._category_filter = type("F", (), {"refresh_theme": staticmethod(boom)})()
    view._course_panel = type("C", (), {"refresh_theme": staticmethod(lambda: ran.append("course"))})()
    view._refresh = lambda force=False: ran.append(f"refresh:{force}")

    viewer = ScheduleView.refresh_theme
    with caplog.at_level("WARNING"):
        viewer(view)

    # 中间一步失败，后面的课程面板与内容刷新仍要执行
    assert ran == ["buttons", "hint", "course", "refresh:True"], ran
    assert any("category_filter" in r.getMessage() for r in caplog.records)


# ── 275: 换主题整页重建考试卡 ────────────────────────────────────────────

def test_exam_card_refresh_theme_restyles_labels(qapp, monkeypatch) -> None:
    from src.ui.panels import exam_panel as ep

    card = ep._ExamCard({"id": "e1", "course_name": "高数",
                         "exam_date": "2026-12-01"}, 3)
    real = ep.get_colors()
    monkeypatch.setattr(ep, "get_colors", lambda: {
        **real, "fg_primary": "#010203", "fg_secondary": "#040506",
        "fg_hint": "#070809", "fg_on_fill": "#0a0b0c"})

    card.refresh_theme()
    assert "#010203" in card._name_lbl.styleSheet()
    assert "#010203" in card._badge.styleSheet() or "#0a0b0c" in card._badge.styleSheet()


def test_exam_panel_refresh_theme_reuses_cards(qapp) -> None:
    from PySide6.QtWidgets import QVBoxLayout, QWidget

    from src.ui.panels import exam_panel as ep

    holder = QWidget()
    panel = ep.ExamPanel.__new__(ep.ExamPanel)
    panel._card_layout = QVBoxLayout(holder)
    panel._card_layout.addStretch(1)
    card = ep._ExamCard({"id": "e1", "course_name": "高数",
                         "exam_date": "2026-12-01"}, 3)
    panel._card_layout.insertWidget(0, card)
    panel._refresh = lambda: (_ for _ in ()).throw(AssertionError("不该整页重建"))

    ep.ExamPanel.refresh_theme(panel)
    assert panel._card_layout.itemAt(0).widget() is card


# ── 327: 三态切换重建整页卡片 ────────────────────────────────────────────

def test_routine_card_set_status_updates_in_place(qapp) -> None:
    from src.ui.panels.routine_panel import _BOX_TEXT, RoutineCard

    card = RoutineCard({"id": "r1", "title": "背单词"}, "")
    card.set_status("done")
    assert card._bg == "bg_surface"
    assert card._box.text() == _BOX_TEXT["done"]

    card.set_status("")
    assert card._bg == "bg_card"
    assert card._box.text() == ""


def test_routine_cycle_does_not_rebuild_board(qapp, monkeypatch) -> None:
    from src.ui.panels import routine_panel as rp

    updated: list[str] = []
    emitted: list[str] = []
    cycled: list[str] = []
    saved: list[None] = []

    class FakeRoutines:
        def cycle_status(self, rid: str) -> str:
            cycled.append(rid)
            return "done"

        def save(self) -> bool:
            saved.append(None)
            return True

    class FakeCard:
        def set_status(self, status: str) -> None:
            updated.append(status)

    class FakeBoard:
        def card(self, rid: str):
            return FakeCard() if rid == "r1" else None

    panel = rp.RoutinePanel.__new__(rp.RoutinePanel)
    panel._dm = type("DM", (), {"routines": FakeRoutines(),
                                "data_changed": type("S", (), {"emit": staticmethod(emitted.append)})()})()
    panel._board = FakeBoard()
    panel._update_count = lambda: None
    panel._refresh = lambda: (_ for _ in ()).throw(AssertionError("不该重建整页"))

    rp.RoutinePanel._on_cycle(panel, "r1")
    assert updated == ["done"] and emitted == ["routine"]
    assert cycled == ["r1"]
    assert saved == [None]


def test_routine_cycle_save_failure_does_not_update_board(qapp, monkeypatch) -> None:
    from src.ui.panels import routine_panel as rp

    cycled: list[str] = []
    saved: list[None] = []
    emitted: list[str] = []
    looked_up: list[str] = []
    updated: list[str] = []
    counted: list[None] = []
    refreshed: list[None] = []
    warned: list[tuple] = []

    class FakeRoutines:
        def cycle_status(self, rid: str) -> str:
            cycled.append(rid)
            return "done"

        def save(self) -> bool:
            saved.append(None)
            return False

    class FakeCard:
        def set_status(self, status: str) -> None:
            updated.append(status)

    class FakeBoard:
        def card(self, rid: str) -> FakeCard:
            looked_up.append(rid)
            return FakeCard()

    panel = rp.RoutinePanel.__new__(rp.RoutinePanel)
    panel._dm = type("DM", (), {"routines": FakeRoutines(),
                                "data_changed": type("S", (), {"emit": staticmethod(emitted.append)})()})()
    panel._board = FakeBoard()
    panel._update_count = lambda: counted.append(None)
    panel._refresh = lambda: refreshed.append(None)
    monkeypatch.setattr(rp.QMessageBox, "warning",
                        staticmethod(lambda *a, **k: warned.append(a)))

    rp.RoutinePanel._on_cycle(panel, "r1")
    assert cycled == ["r1"]
    assert saved == [None]
    assert emitted == []
    assert looked_up == []
    assert updated == []
    assert counted == []
    assert refreshed == []
    assert warned == [(panel, rp.tr("common.save_failed_title"), rp.tr("common.msg_save_failed"))]


# ── 633: 输入框外观有两份来源（全局 QSS vs input_qss） ───────────────────

def test_input_appearance_has_single_source() -> None:
    import re

    from src.ui.styles import theme

    qss = theme.build_theme("light")
    block = re.search(r"QLineEdit \{([^}]*)\}", qss)
    assert block is not None
    inner = block.group(1)
    assert "border-radius" not in inner and "1px solid" not in inner, inner

    assert "border: none" in theme.input_qss()
    assert "QLineEdit" not in theme.dialog_qss()


# ── 日期口径：任务临期按日程日算 ─────────────────────────────────────────

def _freeze_calendar_date(monkeypatch, calendar_day: date, *modules) -> None:
    import datetime

    class CalendarDate(date):
        @classmethod
        def today(cls) -> date:
            return calendar_day

    monkeypatch.setattr(datetime, "date", CalendarDate)
    for module in modules:
        monkeypatch.setattr(module, "date", CalendarDate, raising=False)
    assert datetime.date.today() == calendar_day


def test_near_ddl_uses_schedule_date(monkeypatch) -> None:
    from datetime import date, timedelta

    from src.ui.panels import task_cells

    fixed = date(2026, 11, 26)
    calendar_day = fixed + timedelta(days=1)
    _freeze_calendar_date(monkeypatch, calendar_day, task_cells)
    assert calendar_day != fixed
    monkeypatch.setattr(task_cells, "schedule_date", lambda: fixed)
    assert task_cells.is_near_ddl(fixed + timedelta(days=2), True)
    assert not task_cells.is_near_ddl(fixed + timedelta(days=5), True)
    assert not task_cells.is_near_ddl(fixed + timedelta(days=2), False)
    assert task_cells.is_near_ddl(fixed + timedelta(days=3), True)
    assert not task_cells.is_near_ddl(fixed + timedelta(days=4), True)
    assert task_cells.is_near_ddl(fixed - timedelta(days=1), True)
    assert not task_cells.is_near_ddl(fixed + timedelta(days=3), False)
    assert not task_cells.is_near_ddl(None, True)


# ── 244: 截止列“还有几天”用自然日而非日程日 ─────────────────────────────

@pytest.mark.parametrize("row", [0, 3])
def test_due_cell_uses_schedule_date(qapp, monkeypatch, row: int) -> None:
    from datetime import date, timedelta

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QLabel

    from src.ui.panels import task_cells, task_panel

    fixed = date(2026, 11, 26)
    _freeze_calendar_date(monkeypatch, fixed + timedelta(days=1), task_cells, task_panel)
    monkeypatch.setattr(task_cells, "schedule_date", lambda: fixed)
    monkeypatch.setattr(task_panel, "schedule_date", lambda: fixed)
    got: dict[str, tuple] = {}
    item_calls: list[tuple] = []
    widget_calls: list[tuple] = []

    class FakeTable:
        def setItem(self, *args) -> None:
            got["item"] = args
            item_calls.append(args)

        def setCellWidget(self, *args) -> None:
            got["widget"] = args
            widget_calls.append(args)

        def columnWidth(self, _col: int) -> int:
            return 120

        def font(self) -> QFont:
            return QFont()

    panel = task_panel.TaskPanel.__new__(task_panel.TaskPanel)
    panel._table = FakeTable()
    panel._highlight_ddl = True
    colors = task_panel.get_colors()
    task_panel.TaskPanel._fill_due_cell(
        panel, row, {"due_date": (fixed + timedelta(days=2)).isoformat()},
        colors)
    assert "widget" in got, got            # 临期 → 富文本单元格
    assert got["item"][2].text() == ""     # 原 item 被清空
    assert len(item_calls) == 1
    assert len(widget_calls) == 1
    assert item_calls[0][:2] == (row, task_cells.DUE_COL)
    assert widget_calls[0][:2] == (row, task_cells.DUE_COL)
    label = widget_calls[0][2]
    assert isinstance(label, QLabel)
    assert label.textFormat() == Qt.TextFormat.RichText
    due_display = (fixed + timedelta(days=2)).isoformat()
    assert label.text() == (
        f'<span style="color:{colors["red"]};font-size: {task_cells.SIZE_BODY_S}px;">'
        f'{due_display}</span>'
        f' <span style="color:{colors["fg_secondary"]};font-size: {task_cells.SIZE_BODY_S}px;">'
        f'{task_cells.tr("panel.task.days_left", days=2)}</span>'
    )


# ── 414: 课程详情用自然日，凌晨 0–1 点会错位 ─────────────────────────────

def test_course_detail_uses_schedule_date(qapp, monkeypatch) -> None:
    from datetime import date, timedelta

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor

    from src.ui.widgets import course_detail_dialog as cdd

    fixed = date(2026, 11, 26)
    calendar_day = fixed + timedelta(days=1)
    _freeze_calendar_date(monkeypatch, calendar_day, cdd)
    assert calendar_day != fixed
    monkeypatch.setattr(cdd, "schedule_date", lambda: date(2026, 11, 26))
    plan_cases = [("2026-11-25", "past"), ("2026-11-26", "schedule-day"),
                  ("2026-11-27", "calendar-day")]
    plans = {day: [{"course_name": "高数", "time_slot": "AM", "title": title}]
             for day, title in reversed(plan_cases)}

    class FakeDM:
        daily_logs = type("D", (), {"_data": {"plans": plans}})()
        tasks = type("T", (), {"active": []})()

    dlg = cdd.CourseDetailDialog(FakeDM(), "高数")
    assert dlg._today == "2026-11-26"
    assert dlg._sched_list.count() == len(plan_cases)
    items = [dlg._sched_list.item(index) for index in range(dlg._sched_list.count())]
    assert [item.text() for item in items] == [
        cdd.tr("dialog.course.plan_item", day=day, slot="AM", title=title)
        for day, title in plan_cases
    ]
    assert items[0].foreground().color() == QColor(Qt.GlobalColor.gray)
    assert all(item.foreground().style() == Qt.BrushStyle.NoBrush for item in items[1:])


# ── 305: 换肤时整页重建库存卡片 ──────────────────────────────────────────

def test_inventory_refresh_theme_does_not_rebuild(qapp) -> None:
    from PySide6.QtWidgets import QVBoxLayout, QWidget

    from src.ui.panels import inventory_panel as ip

    holder = QWidget()
    panel = ip.InventoryPanel.__new__(ip.InventoryPanel)
    panel._card_layout = QVBoxLayout(holder)
    card = QWidget()
    panel._card_layout.addWidget(card)
    calls: list[str] = []
    panel._restyle_chrome = lambda: calls.append("chrome")
    panel._refresh = lambda: (_ for _ in ()).throw(AssertionError("不该重建整页"))

    ip.InventoryPanel.refresh_theme(panel)
    assert calls == ["chrome"]
    assert panel._card_layout.count() == 1          # 卡片仍在原处


def test_inventory_badge_uses_token_tint(qapp) -> None:
    from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

    from src.ui.panels import inventory_panel as ip
    from src.ui.styles.theme import get_colors

    holder = QWidget()
    panel = ip.InventoryPanel.__new__(ip.InventoryPanel)
    panel._card_layout = QVBoxLayout(holder)
    panel._context_menu = lambda item: None
    item = {"id": "i1", "name": "洗手液", "quantity": 1, "unit": "瓶",
            "status": "需购", "remaining_doses": 1, "category": "日常消耗品"}
    ip.InventoryPanel._render_item_card(panel, get_colors(), item)

    badge = next(w for w in holder.findChildren(QLabel) if w.text() == "需购")
    style = badge.styleSheet()
    assert get_colors()["red_tint"] in style
    assert "0.100" not in style          # 不再用 rgba(bc, 0.1) 现算（旧实现）


# ── 280: 换肤时整页重建习惯卡片 ──────────────────────────────────────────

def test_habit_refresh_theme_does_not_rebuild(qapp) -> None:
    from PySide6.QtWidgets import QWidget

    from src.ui.panels import habit_panel as hp

    class FakeFab:
        def setStyleSheet(self, _css: str) -> None:
            pass

    panel = hp.HabitPanel.__new__(hp.HabitPanel)
    panel._fab = FakeFab()
    panel._grid = QWidget()
    rebuilt: list[int] = []
    panel._refresh = lambda: rebuilt.append(1)

    hp.HabitPanel.refresh_theme(panel)
    assert rebuilt == [], "换主题不该重建整页"


def test_habit_cards_get_remapped_to_new_theme(qapp, monkeypatch) -> None:
    from PySide6.QtWidgets import QApplication, QLabel, QWidget

    from src.ui.panels.habit_panel import _HabitCard
    from src.ui.styles import theme

    # 别的测试可能已切到深色：本用例只验证 light→dark 映射，先固定 light
    monkeypatch.setattr(theme, "_current_mode", "light")
    monkeypatch.setattr(theme, "_color_cache", None)

    holder = QWidget()
    card = _HabitCard({"id": "h1", "name": "背单词", "schedule": {"type": "daily"}},
                      True, False, parent=holder)
    holder.show()
    name = next(lbl for lbl in card.findChildren(QLabel) if lbl.text() == "背单词")

    light_fg = theme.TOKENS["light"]["fg_primary"]
    dark_fg = theme.TOKENS["dark"]["fg_primary"]
    assert light_fg in name.styleSheet()

    theme.remap_stylesheets(QApplication.instance(), "light", "dark")
    assert dark_fg in name.styleSheet(), name.styleSheet()


# ── 320: 换肤时整页重建学习面板 ──────────────────────────────────────────

def test_study_refresh_theme_does_not_rebuild(qapp) -> None:
    from PySide6.QtWidgets import QWidget

    from src.ui.panels import study_panel as sp
    from src.ui.styles.cards import Card

    content = QWidget()
    Card("item", pad="spacing_sm", parent=content)
    calls: list[int] = []

    panel = sp.StudyPanel.__new__(sp.StudyPanel)
    panel._content = content
    panel._last_days = 45
    panel._style = lambda: None
    panel._style_countdown = calls.append
    panel._refresh = lambda: (_ for _ in ()).throw(AssertionError("不该重建整页"))

    sp.StudyPanel.refresh_theme(panel)
    assert calls == [45], "紧急倒计时颜色要在换肤后恢复"


# ── 290: 换肤时重建整张支出表 ────────────────────────────────────────────

def test_expense_refresh_theme_does_not_rebuild_table(qapp) -> None:
    from PySide6.QtWidgets import QTableWidget, QWidget

    from src.ui.panels import expense_panel as ep

    calls: list[str] = []
    panel = QWidget()
    panel._restyle_chrome = lambda: calls.append("chrome")
    panel._table = QTableWidget(3, 4)
    panel._btn_qss = lambda: "QPushButton {}"
    panel._input_qss = lambda: ""
    panel._combo_qss = lambda: ""
    panel._refresh = lambda: (_ for _ in ()).throw(AssertionError("不该重建表格"))

    ep.ExpensePanel.refresh_theme(panel)
    assert calls == ["chrome"]
    assert panel._table.rowCount() == 3, "原有行应保留"


# ── 287: 支出表每次刷新都清空重建全部行 ──────────────────────────────────

def _fake_expense_panel() -> object:
    from PySide6.QtWidgets import QLabel, QTableWidget, QWidget

    from src.ui.panels.expense_panel import ExpensePanel

    records = [
        {"date": "2026-11-26", "category": "food", "amount": 12.5, "note": "午饭"},
        {"date": "2026-11-25", "category": "traffic", "amount": 3.0, "note": "地铁"},
    ]

    class FakeExpenses:
        categories = [{"id": "food", "name": "餐饮"}, {"id": "traffic", "name": "交通"}]
        budget = {"monthly": 1000}
        finance = {"balance": 0, "monthly_income": 0, "fixed_expenses": 0}

        def __init__(self) -> None:
            self.records = records

        def month_total(self) -> float:
            return 15.5

        def today_total(self) -> float:
            return 12.5

    class FakeDaily:
        @staticmethod
        def today_savings_total() -> float:
            return 0.0

    class FakeForecast:
        def update_summary(self, _summary) -> None:
            pass

    labels: dict[str, QLabel] = {}
    panel = QWidget()
    panel._dm = type("DM", (), {"expenses": FakeExpenses(), "daily_logs": FakeDaily()})()
    panel._filter_category = ""
    panel._filter_start = ""
    panel._filter_end = ""
    panel._table = QTableWidget(0, 4)
    panel._forecast = FakeForecast()
    panel._get_filtered = lambda: ExpensePanel._get_filtered(panel)
    panel._find_sum_label = lambda key: labels.setdefault(key, QLabel())
    panel._total_label = QLabel()
    return ExpensePanel, panel, records


def test_expense_refresh_reuses_rows_when_unchanged(qapp) -> None:
    ExpensePanel, panel, _records = _fake_expense_panel()

    ExpensePanel._refresh(panel)
    first = panel._table.item(0, 0)
    second = panel._table.item(1, 0)
    assert first.text() == "2026-11-26"

    ExpensePanel._refresh(panel)                      # 数据没变
    assert panel._table.item(0, 0) is first, "未变化的行应复用 item"
    assert panel._table.item(1, 0) is second


def test_expense_refresh_updates_only_changed_row(qapp) -> None:
    ExpensePanel, panel, records = _fake_expense_panel()

    ExpensePanel._refresh(panel)
    first = panel._table.item(0, 0)
    second = panel._table.item(1, 0)

    records[1]["note"] = "地铁（涨价）"
    ExpensePanel._refresh(panel)
    assert panel._table.item(0, 0) is first
    assert panel._table.item(1, 0) is second
    assert panel._table.item(1, 3).text() == "地铁（涨价）"


# ── 278: 习惯页每次刷新都重建全部卡片 ────────────────────────────────────

def _fake_habit_panel(habits: list[dict]):
    from PySide6.QtWidgets import QWidget

    from src.ui.panels import habit_panel as hp
    from src.ui.widgets.flow_grid import FlowGrid

    class FakeHabits:
        def __init__(self) -> None:
            self.habits = habits

        @staticmethod
        def is_active_today(hid: str) -> bool:
            return next(h["active"] for h in habits if h["id"] == hid)

        @staticmethod
        def is_done_today(hid: str) -> bool:
            return next(h["done"] for h in habits if h["id"] == hid)

    panel = QWidget()
    panel._grid = FlowGrid()
    panel._dm = type("DM", (), {"habits": FakeHabits()})()
    panel._toggle_habit = lambda hid: None
    panel._edit_habit = lambda hid: None
    panel._postpone_habit = lambda hid: None
    panel._skip_habit = lambda hid: None
    panel._add_empty_hint = lambda: hp.HabitPanel._add_empty_hint(panel)
    return hp.HabitPanel, panel


def test_habit_refresh_reuses_unchanged_cards(qapp) -> None:
    habits = [
        {"id": "h1", "name": "A", "schedule": {"type": "daily"}, "streak": 1,
         "active": True, "done": False},
        {"id": "h2", "name": "B", "schedule": {"type": "daily"}, "streak": 2,
         "active": True, "done": False},
    ]
    HabitPanel, panel = _fake_habit_panel(habits)
    HabitPanel._refresh(panel)
    first = {hid: card for hid, (card, _sig) in panel._cards.items()}

    HabitPanel._refresh(panel)                        # 数据没变
    assert panel._cards["h1"][0] is first["h1"]
    assert panel._cards["h2"][0] is first["h2"]

    habits[1]["streak"] = 3                           # 只改第二张的显示内容
    HabitPanel._refresh(panel)
    assert panel._cards["h1"][0] is first["h1"], "未变化卡片应复用"
    assert panel._cards["h2"][0] is not first["h2"], "变化卡片应替换"
    assert list(panel._cards) == ["h1", "h2"], "顺序应与数据一致"


def test_habit_refresh_drops_card_and_keeps_single_empty_hint(qapp) -> None:
    habits = [{"id": "h1", "name": "A", "schedule": {"type": "daily"},
               "streak": 0, "active": True, "done": False}]
    HabitPanel, panel = _fake_habit_panel(habits)
    HabitPanel._refresh(panel)
    assert "h1" in panel._cards

    habits[0]["active"] = False                       # 今天不该显示
    HabitPanel._refresh(panel)
    assert panel._cards == {}
    hint = panel._empty_hint
    HabitPanel._refresh(panel)                        # 再刷一次不应重复加提示
    assert panel._empty_hint is hint


# ── 316: 学习页每次刷新都重建到期/本周/模考 ──────────────────────────────

def _fake_study_panel():
    from PySide6.QtWidgets import QVBoxLayout, QWidget

    from src.ui.panels import study_panel as sp

    due = [{"id": "m1", "subject": "s1", "topic": "函数", "next_review": "2026-11-26"},
           {"id": "m2", "subject": "s2", "topic": "积分", "next_review": "2026-11-27"}]
    subjects = [{"id": "s1", "name": "数学", "target_minutes": 60},
                {"id": "s2", "name": "英语", "target_minutes": 30}]
    mocks = [{"date": "2026-11-20", "subject": "s1", "score": 100,
              "full_score": 150, "duration_minutes": 180}]

    class FakeStudy:
        @staticmethod
        def subject_name(sid: str) -> str:
            return {"s1": "数学", "s2": "英语"}.get(sid, sid)

        @staticmethod
        def mock_history(limit: int) -> list[dict]:
            return mocks[:limit]

    FakeStudy.subjects = subjects

    holder = QWidget()
    main = QVBoxLayout(holder)
    panel = QWidget()
    panel._dm = type("DM", (), {"study": FakeStudy()})()
    panel._due_layout = QVBoxLayout()
    panel._week_layout = QVBoxLayout()
    panel._mock_layout = QVBoxLayout()
    for sub in (panel._due_layout, panel._week_layout, panel._mock_layout):
        main.addLayout(sub)
    panel._progress_qss = lambda: ""
    panel._due_card = lambda mistake: sp.StudyPanel._due_card(panel, mistake)
    panel._review = lambda mid: None
    panel._master = lambda mid: None
    return sp.StudyPanel, panel, holder, due, mocks


def test_study_due_cards_reuse_unchanged(qapp) -> None:
    StudyPanel, panel, _holder, due, _mocks = _fake_study_panel()
    StudyPanel._render_due(panel, due)
    first = dict(panel._due_cards)
    StudyPanel._render_due(panel, due)
    assert panel._due_cards["m1"][0] is first["m1"][0]
    assert panel._due_cards["m2"][0] is first["m2"][0]

    due[1]["topic"] = "积分（换元）"
    StudyPanel._render_due(panel, due)
    assert panel._due_cards["m1"][0] is first["m1"][0], "未变化卡片应复用"
    assert panel._due_cards["m2"][0] is not first["m2"][0], "变化卡片应替换"


def test_study_week_rows_reuse_unchanged(qapp) -> None:
    StudyPanel, panel, _holder, _due, _mocks = _fake_study_panel()
    StudyPanel._render_week(panel, {"s1": 120, "s2": 30})
    first = dict(panel._week_rows)
    StudyPanel._render_week(panel, {"s1": 120, "s2": 30})
    assert panel._week_rows["s1"][0] is first["s1"][0]
    assert panel._week_rows["s2"][0] is first["s2"][0]

    StudyPanel._render_week(panel, {"s1": 180, "s2": 30})
    assert panel._week_rows["s1"][0] is not first["s1"][0]
    assert panel._week_rows["s2"][0] is first["s2"][0], "其它科不应重建"


def test_study_mocks_reuse_labels(qapp) -> None:
    StudyPanel, panel, _holder, _due, mocks = _fake_study_panel()
    StudyPanel._render_mocks(panel)
    first = list(panel._mock_labels)
    StudyPanel._render_mocks(panel)
    assert panel._mock_labels[0][0] is first[0][0]

    mocks[0]["score"] = 120
    StudyPanel._render_mocks(panel)
    assert panel._mock_labels[0][0] is first[0][0], "同一标签应只改文本"
    assert panel._mock_labels[0][1] != first[0][1]


# ── 269: 考试页每次刷新都重建全部卡片 ────────────────────────────────────

def _fake_exam_panel(exams: list[dict]):
    from PySide6.QtWidgets import QVBoxLayout, QWidget

    from src.ui.panels import exam_panel as ep

    panel = QWidget()
    panel._card_layout = QVBoxLayout(panel)
    panel._card_layout.addStretch(1)
    panel._dm = type("DM", (), {"exams": type("E", (), {"exams": exams})()})()
    panel._context_menu = lambda *args: None
    panel._add_exam = lambda *args: None
    return ep.ExamPanel, panel


def test_exam_refresh_reuses_unchanged_cards(qapp) -> None:
    exams = [{"id": "e1", "course_name": "高数", "exam_date": "2026-12-01"},
             {"id": "e2", "course_name": "英语", "exam_date": "2026-12-05"}]
    ExamPanel, panel = _fake_exam_panel(exams)
    ExamPanel._refresh(panel)
    first = dict(panel._exam_cards)

    ExamPanel._refresh(panel)                        # 数据没变
    assert panel._exam_cards["e1"][0] is first["e1"][0]
    assert panel._exam_cards["e2"][0] is first["e2"][0]

    exams[1]["course_name"] = "英语（二）"
    ExamPanel._refresh(panel)
    assert panel._exam_cards["e1"][0] is first["e1"][0], "未变化卡片应复用"
    assert panel._exam_cards["e2"][0] is not first["e2"][0], "变化卡片应替换"


def test_exam_refresh_keeps_single_empty_widget(qapp) -> None:
    exams: list[dict] = []
    ExamPanel, panel = _fake_exam_panel(exams)
    ExamPanel._refresh(panel)
    empty = panel._empty_widget

    ExamPanel._refresh(panel)
    assert panel._empty_widget is empty, "空态卡片不应重复创建"

    exams.append({"id": "e1", "course_name": "高数", "exam_date": "2026-12-01"})
    ExamPanel._refresh(panel)
    assert "e1" in panel._exam_cards
    assert getattr(panel, "_empty_widget", None) is None


def test_exam_refresh_puts_past_exams_last(qapp, monkeypatch) -> None:
    from src.ui.panels import exam_panel as ep

    _freeze_calendar_date(monkeypatch, date(2026, 11, 26), ep)
    exams = [{"id": "old", "course_name": "旧考试", "exam_date": "2025-06-01"},
             {"id": "new", "course_name": "新考试", "exam_date": "2026-12-01"}]
    ExamPanel, panel = _fake_exam_panel(exams)
    ExamPanel._refresh(panel)
    assert list(panel._exam_cards) == ["new", "old"], "未来考试应排在过期考试之前"
    cards = [panel._exam_cards[eid][0] for eid in ("new", "old")]
    assert [panel._card_layout.itemAt(index).widget() for index in range(2)] == cards
    assert cards[0]._days_left == 5
    assert cards[1]._days_left < 0


def test_exam_refresh_orders_clock_relative_groups_in_layout(qapp, monkeypatch) -> None:
    from datetime import timedelta

    from src.ui.panels import exam_panel as ep

    fixed = date(2026, 11, 26)
    _freeze_calendar_date(monkeypatch, fixed, ep)
    cases = [("old", (fixed - timedelta(days=5)).isoformat()),
             ("far", (fixed + timedelta(days=5)).isoformat()),
             ("dirty", "invalid-date"),
             ("near", (fixed + timedelta(days=1)).isoformat()),
             ("recent", (fixed - timedelta(days=1)).isoformat()),
             ("today", fixed.isoformat()), ("missing", ""), ("null", None)]
    exams = [{"id": eid, "course_name": eid, "exam_date": exam_date}
             for eid, exam_date in cases]
    ExamPanel, panel = _fake_exam_panel(exams)
    ExamPanel._refresh(panel)

    expected = ["today", "near", "far", "recent", "old", "dirty", "missing", "null"]
    assert list(panel._exam_cards) == expected
    assert panel._card_layout.count() == len(expected) + 1
    cards = [panel._card_layout.itemAt(index).widget() for index in range(len(expected))]
    assert cards == [panel._exam_cards[eid][0] for eid in expected]
    assert [card._exam["id"] for card in cards] == expected
    assert [card._days_left for card in cards] == [0, 1, 5, -1, -5, 999, 999, 999]
    assert panel._card_layout.itemAt(len(expected)).spacerItem() is not None


# ── 331: 空标题先关窗再校验，用户看不到提示 ─────────────────────────────

def test_routine_dialog_blocks_empty_title(qapp) -> None:
    from src.ui.panels import routine_dialog as rd

    class FakeTitle:
        def __init__(self, text: str) -> None:
            self._text = text
            self.focused = False

        def text(self) -> str:
            return self._text

        def setFocus(self) -> None:
            self.focused = True

    class FakeHint:
        def __init__(self) -> None:
            self.text = ""
            self.visible = False

        def setText(self, text: str) -> None:
            self.text = text

        def show(self) -> None:
            self.visible = True

    class FakeDlg:
        def __init__(self) -> None:
            self.accepted = False

        def accept(self) -> None:
            self.accepted = True

    dlg, hint = FakeDlg(), FakeHint()
    title = FakeTitle("   ")
    rd._confirm_routine(dlg, title, hint)
    assert not dlg.accepted, "空标题不应关闭弹窗"
    assert hint.visible and hint.text, "要给出可见提示"
    assert hint.text == rd.tr("panel.routine.msg_title_required")
    assert title.focused

    rd._confirm_routine(dlg, FakeTitle(" 背单词 "), FakeHint())
    assert dlg.accepted, "有标题时正常保存"


# ── 387: 每次切周/刷新都全量重建课程块 ───────────────────────────────────

def test_course_table_reuses_unchanged_chips(qapp) -> None:
    from src.ui.widgets.course_table import CourseTable

    table = CourseTable(period_count=5)
    courses = [
        {"id": "c1", "name": "高数", "day_of_week": 1,
         "time_slots": [{"start": 1, "end": 2, "location": "A101"}]},
        {"id": "c2", "name": "英语", "day_of_week": 2,
         "time_slots": [{"start": 3, "end": 4, "location": "B202"}]},
    ]
    table.set_courses(courses, week=12)
    first = dict(table._chips)

    table.set_courses(courses, week=12)               # 课程集合没变
    assert table._chips[(0, 0)] is first[(0, 0)]
    assert table._chips[(2, 1)] is first[(2, 1)]

    renamed = [dict(courses[0]), courses[1]]
    renamed[0]["name"] = "高数（下）"
    table.set_courses(renamed, week=12)
    assert table._chips[(0, 0)] is not first[(0, 0)], "变化课程应换块"
    assert table._chips[(2, 1)] is first[(2, 1)], "未变化课程应复用"
