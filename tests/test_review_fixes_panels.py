"""第二批整改的回归测试（复盘 270/274/279/283/286/288）。"""
# ruff: noqa: ANN002, ANN003, ANN202, ANN204, RUF012
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parent.parent


# ── 283: 脏 days 让 _weekly_tag_text 崩 ────────────────────────────────────


def test_weekly_tag_text_skips_dirty_days(qapp) -> None:
    from src.i18n.loader import tr
    from src.ui.panels.habit_panel import _HabitCard

    text = _HabitCard._weekly_tag_text({"days": [3, "x", 9, 1, 1, None]})
    assert "一" in text and "三" in text and "二" not in text
    assert _HabitCard._weekly_tag_text({"days": None})      # 不崩
    assert text == (tr("panel.habit.weekly_prefix")
                    + tr("panel.habit.day_mon") + tr("panel.habit.day_wed"))
    assert _HabitCard._weekly_tag_text({"days": None}) == tr("panel.habit.weekly_prefix")


# ── 286: 不过滤时 sort 改了模型自身的记录顺序 ──────────────────────────────


def test_expense_filter_does_not_mutate_model_order(qapp) -> None:
    from src.ui.panels.expense_panel import ExpensePanel

    class FakeExpenses:
        records = [
            {"date": "2026-11-01", "amount": 12.5, "note": "lunch"},
            {"date": "2026-11-03", "amount": 8.0, "note": "bus"},
            {"date": "2026-11-02", "amount": 18.5, "note": "dinner"},
        ]

    class FakeDM:
        expenses = FakeExpenses()

    panel = ExpensePanel.__new__(ExpensePanel)
    panel._dm = FakeDM()
    panel._filter_category = None
    panel._filter_start = None
    panel._filter_end = None
    before = [r["date"] for r in FakeExpenses.records]
    snapshot = deepcopy(FakeExpenses.records)
    got = panel._get_filtered()
    assert [r["date"] for r in got] == ["2026-11-03", "2026-11-02", "2026-11-01"]
    assert [r["date"] for r in FakeExpenses.records] == before, "模型顺序不该被改"
    assert FakeExpenses.records == snapshot, "记录的全部字段都不该被改"


@pytest.mark.parametrize(("category", "start", "end", "expected_ids"), [
    (None, None, None, ["r2", "r1", "r3", "r4"]),
    ("food", None, None, ["r1", "r3"]),
    (None, "2026-11-02", None, ["r2", "r1", "r3"]),
    (None, None, "2026-11-02", ["r1", "r3", "r4"]),
    ("food", "2026-11-02", "2026-11-02", ["r1", "r3"]),
    ("travel", "2026-11-02", "2026-11-02", []),
])
def test_expense_filters_preserve_full_records(
    qapp, category: str | None, start: str | None, end: str | None, expected_ids: list[str],
) -> None:
    from src.ui.panels.expense_panel import ExpensePanel

    records = [
        {"id": "r1", "date": "2026-11-02", "category": "food", "amount": 12.5, "note": "lunch"},
        {"id": "r2", "date": "2026-11-03", "category": "travel", "amount": 8.0, "note": "bus"},
        {"id": "r3", "date": "2026-11-02", "category": "food", "amount": 18.5, "note": "dinner"},
        {"id": "r4", "date": "2026-11-01", "category": "travel", "amount": 20.0, "note": "taxi"},
    ]
    snapshot = deepcopy(records)
    by_id = {record["id"]: record for record in snapshot}
    panel = SimpleNamespace(
        _dm=SimpleNamespace(expenses=SimpleNamespace(records=records)),
        _filter_category=category, _filter_start=start, _filter_end=end,
    )

    got = ExpensePanel._get_filtered(panel)

    assert got == [by_id[rid] for rid in expected_ids]
    assert records == snapshot
    assert got is not records


# ── 270/274: exam 保存失败却照样 emit/刷新 ────────────────────────────────


def _fake_exam_panel(save_ok: bool):
    emitted: list[str] = []

    class FakeExams:
        def __init__(self) -> None:
            self.data = {"exams": [{"id": "e1", "course_name": "数学"}]}

        @property
        def exams(self):
            return self.data["exams"]

        def add_exam(self, data):
            self.exams.append({"id": "e2", **data})

        def update_exam(self, _id, data):
            for exam in self.exams:
                if exam["id"] == _id:
                    exam.update(deepcopy(data))
                    return True
            return False

        def delete_exam(self, eid):
            for index, exam in enumerate(self.exams):
                if exam["id"] == eid:
                    self.exams.pop(index)
                    return True
            return False

        def save(self):
            return save_ok

    class FakeDM:
        exams = FakeExams()
        data_changed = type("S", (), {"emit": staticmethod(emitted.append)})()

    from PySide6.QtWidgets import QWidget

    panel = QWidget()                 # QMessageBox 需要一个真 parent
    dm = FakeDM()
    panel._dm = dm
    panel._refresh = Mock()
    dm.exams.update_exam = Mock(wraps=dm.exams.update_exam)
    dm.exams.delete_exam = Mock(wraps=dm.exams.delete_exam)
    dm.exams.save = Mock(wraps=dm.exams.save)
    return panel, dm.exams, emitted


def test_edit_exam_updates_requested_record(qapp, monkeypatch, request) -> None:
    from src.ui.panels import exam_panel

    panel, model, emitted = _fake_exam_panel(save_ok=True)
    request.addfinalizer(panel.deleteLater)
    model.exams.append({"id": "e3", "course_name": "physics", "notes": "old"})
    untouched = deepcopy(model.exams[0])
    target = model.exams[1]
    payload = {
        "course_name": "chemistry", "exam_date": "2026-12-01", "scope": "chapter 3",
        "location": "room 2", "notes": "bring calculator", "tags": ["final"],
    }
    dialog = Mock(result_data=deepcopy(payload))
    dialog.exec.return_value = 1
    dialog_factory = Mock(return_value=dialog)
    warning = Mock()
    monkeypatch.setattr(exam_panel, "ExamDialog", dialog_factory)
    monkeypatch.setattr(exam_panel.QMessageBox, "warning", warning)

    exam_panel.ExamPanel._add_exam(panel, target)

    dialog_factory.assert_called_once_with(target, panel)
    model.update_exam.assert_called_once_with("e3", payload)
    assert model.exams == [untouched, {"id": "e3", **payload}]
    model.save.assert_called_once_with()
    warning.assert_not_called()
    assert emitted == ["exam"]
    panel._refresh.assert_called_once_with()


def test_fake_exam_delete_distinguishes_missing_id(qapp, request) -> None:
    panel, model, emitted = _fake_exam_panel(save_ok=True)
    request.addfinalizer(panel.deleteLater)
    snapshot = deepcopy(model.data)

    assert model.delete_exam("missing") is False
    assert model.data == snapshot
    assert model.delete_exam("e1") is True
    assert model.exams == []
    assert model.delete_exam("e1") is False
    assert model.exams == []
    model.save.assert_not_called()
    assert emitted == []
    panel._refresh.assert_not_called()


def test_add_exam_save_failure_warns_and_skips_emit(qapp, monkeypatch, request) -> None:
    from src.i18n.loader import tr
    from src.ui.panels import exam_panel
    from src.ui.panels.exam_panel import ExamPanel

    panel, model, emitted = _fake_exam_panel(save_ok=False)
    request.addfinalizer(panel.deleteLater)
    warned: list[tuple] = []
    monkeypatch.setattr(exam_panel.QMessageBox, "warning",
                        staticmethod(lambda *a, **k: warned.append(a)))

    class FakeDialog:
        result_data = {"course_name": "英语", "exam_date": "2026-12-01"}

        def __init__(self, *a, **k) -> None:
            pass

        def exec(self) -> int:
            return 1

    monkeypatch.setattr(exam_panel, "ExamDialog", FakeDialog)
    ExamPanel._add_exam(panel)
    assert warned, "保存失败要提示"
    assert emitted == [], "保存失败不能 emit"
    assert warned == [(panel, tr("common.save_failed_title"), tr("common.msg_save_failed"))]
    model.save.assert_called_once_with()
    panel._refresh.assert_not_called()


def test_delete_exam_rolls_back_on_save_failure(qapp, monkeypatch, request) -> None:
    from src.i18n.loader import tr
    from src.ui.panels import exam_panel
    from src.ui.panels.exam_panel import ExamPanel

    panel, model, emitted = _fake_exam_panel(save_ok=False)
    request.addfinalizer(panel.deleteLater)
    model.exams[0].update({"exam_date": "2026-12-01", "notes": "keep", "tags": ["final"]})
    model.exams.append({"id": "e3", "course_name": "physics", "tags": ["midterm"]})
    warned: list[tuple] = []
    monkeypatch.setattr(exam_panel.QMessageBox, "warning",
                        staticmethod(lambda *a, **k: warned.append(a)))
    monkeypatch.setattr(exam_panel.QMessageBox, "exec", lambda self: exam_panel.QMessageBox.StandardButton.Yes)
    before = list(model.exams)
    snapshot = deepcopy(model.data)
    saved: list[list[dict]] = []

    def fail_save():
        saved.append(deepcopy(model.exams))
        return False

    model.save.side_effect = fail_save
    ExamPanel._delete_exam(panel, "e1")
    assert model.exams == before, "保存失败要回滚内存中的删除"
    assert warned and emitted == []
    assert model.data == snapshot, "失败删除不能改动考试字段或嵌套列表"
    assert saved == [[snapshot["exams"][1]]], "保存时必须已经删除指定考试"
    model.delete_exam.assert_called_once_with("e1")
    model.save.assert_called_once_with()
    assert warned == [(panel, tr("common.save_failed_title"), tr("common.msg_save_failed"))]
    panel._refresh.assert_not_called()


# ── 279: 打卡保存失败仍继续加任务/emit ────────────────────────────────────


def test_toggle_habit_rolls_back_on_save_failure(qapp, monkeypatch) -> None:
    from datetime import date

    from src.models.habit import HabitModel
    from src.ui.panels import habit_panel

    logged: list[bool] = []
    log_calls: list[tuple[str, bool]] = []
    saved: list[dict] = []
    generated: list[dict] = []
    emitted: list[str] = []
    model = HabitModel.__new__(HabitModel)
    model.data = {"habits": [], "logs": {}}
    model._rebuild_index()
    model.add_habit({"id": "h1", "name": "walk", "streak": 2, "longest_streak": 2,
                     "attached_tasks": [{"name": "stretch", "delay_hours": 1}]})
    model.add_habit({"id": "h2", "name": "read", "streak": 7})
    model.log("h1", False)
    model.log("h2", False, note="untouched")
    snapshot = deepcopy(model.data)

    class FakeHabits:
        def is_done_today(self, hid):
            return model.is_done_today(hid)

        def log(self, hid, done):
            logged.append(done)
            log_calls.append((hid, done))
            attached = model.log(hid, done)
            generated.extend(attached)
            return attached

        def save(self):
            saved.append(deepcopy(model.data))
            return False

    class FakeDM:
        habits = FakeHabits()
        tasks = SimpleNamespace(add=Mock(), save=Mock(return_value=True))
        data_changed = type("S", (), {"emit": staticmethod(emitted.append)})()

    panel = habit_panel.HabitPanel.__new__(habit_panel.HabitPanel)
    panel._dm = FakeDM()
    panel._dm.habits.save = Mock(wraps=panel._dm.habits.save)
    panel._refresh = Mock()
    warned: list[tuple] = []
    monkeypatch.setattr(habit_panel.QMessageBox, "warning",
                        staticmethod(lambda *a, **k: warned.append(a)))
    panel._toggle_habit("h1")
    assert logged == [True, False], "失败后用相反状态回滚"
    assert warned and emitted == []
    assert log_calls == [("h1", True), ("h1", False)]
    assert model.logs == snapshot["logs"]
    assert model.habits[1] == snapshot["habits"][1]
    panel._dm.habits.save.assert_called_once_with()
    assert saved[0]["logs"][date.today().isoformat()]["h1"]["completed"] is True
    assert saved[0]["habits"][0]["streak"] == snapshot["habits"][0]["streak"] + 1
    assert [task["title"] for task in generated] == ["stretch"]
    panel._dm.tasks.add.assert_not_called()
    panel._dm.tasks.save.assert_not_called()
    panel._refresh.assert_not_called()


# ── 288: 记账保存失败却清空输入框并 emit ──────────────────────────────────


@pytest.mark.parametrize(("amount_text", "note_text"), [
    ("12.5", "午饭"),
    (" 12.5 ", " 午饭 "),
])
def test_add_expense_save_failure_keeps_inputs(
    qapp, monkeypatch, amount_text: str, note_text: str,
) -> None:
    from src.models.expense import ExpenseModel
    from src.ui.panels import expense_panel

    emitted: list[str] = []
    added: list[dict] = []
    saved: list[list[dict]] = []
    model = ExpenseModel.__new__(ExpenseModel)
    model.data = {"records": [{"id": "e_007", "date": "2026-11-01", "amount": 3.0,
                               "category": "transport", "note": "keep", "tags": ["old"]}]}
    snapshot = deepcopy(model.data)

    class FakeExpenses:
        @property
        def records(self):
            return model.records

        def add(self, data):
            added.append(deepcopy(data))
            return model.add(data)

        def save(self):
            saved.append(deepcopy(self.records))
            return False

    class FakeInput:
        def __init__(self, text):
            self._text = text
            self.cleared = 0

        def text(self):
            return self._text

        def clear(self):
            self.cleared += 1
            self._text = ""

    class FakeCombo:
        def currentData(self):
            return "food"

    panel = expense_panel.ExpensePanel.__new__(expense_panel.ExpensePanel)
    panel._dm = type("DM", (), {"expenses": FakeExpenses(),
                                "data_changed": type("S", (), {"emit": staticmethod(emitted.append)})()})()
    panel._dm.expenses.save = Mock(wraps=panel._dm.expenses.save)
    panel._amount_input = FakeInput(amount_text)
    panel._note_input = FakeInput(note_text)
    panel._cat_combo = FakeCombo()
    panel._refresh = Mock()
    warned: list[tuple] = []
    monkeypatch.setattr(expense_panel.QMessageBox, "warning",
                        staticmethod(lambda *a, **k: warned.append(a)))

    panel._add_expense()
    assert warned, "保存失败要提示"
    assert panel._amount_input.cleared == 0 and panel._note_input.cleared == 0
    assert emitted == []
    assert panel._amount_input.text() == amount_text
    assert panel._note_input.text() == note_text
    assert added == [{"amount": 12.5, "category": "food", "note": "午饭"}]
    panel._dm.expenses.save.assert_called_once_with()
    assert saved[0][:-1] == snapshot["records"]
    assert {key: saved[0][-1][key] for key in added[0]} == added[0]
    assert saved[0][-1]["id"] == "e_008"
    panel._refresh.assert_not_called()


@pytest.mark.parametrize("days", [
    [2, "x", 9],
    [2, 2, True, False, None, "2", 0, 8, 9],
])
def test_describe_schedule_reuses_weekly_text(qapp, monkeypatch, days: list) -> None:
    from src.i18n.loader import tr
    from src.ui.panels import habit_panel
    from src.ui.panels.habit_panel import _describe_schedule

    schedule = {"type": "weekly", "days": days}
    snapshot = deepcopy(schedule)
    weekly_text = Mock(wraps=habit_panel._HabitCard._weekly_tag_text)
    monkeypatch.setattr(habit_panel._HabitCard, "_weekly_tag_text", staticmethod(weekly_text))

    text = _describe_schedule(schedule)
    assert "二" in text and "一" not in text
    assert text == tr("panel.habit.weekly_prefix") + tr("panel.habit.day_tue")
    weekly_text.assert_called_once_with(schedule)
    assert weekly_text.call_args.args[0] is schedule
    assert schedule == snapshot

    weekly_text.reset_mock()
    weekly_text.return_value = "weekly-from-helper"
    assert _describe_schedule(schedule) == "weekly-from-helper"
    weekly_text.assert_called_once_with(schedule)


# ── 307: 金额 :g 超过 6 位有效数字会变科学计数法 ──────────────────────────


def test_billing_text_avoids_scientific_notation() -> None:
    from src.ui.panels.inventory_text import billing_text

    item = {"id": "i1", "name": "网盘", "billing_type": "monthly",
            "amount": 1234567.89, "due_day": 5, "installments": 0,
            "paid_count": 0, "billing_active": True}
    text = billing_text(item)
    assert "e+" not in text.lower() and "E" not in text, text
    assert "1,234,567.89" in text or "1234567.89" in text


# ── 342/345/348/350: settings.save() 失败照样弹“已保存” ──────────────────


def test_settings_save_failure_does_not_claim_saved(qapp, monkeypatch) -> None:
    from src.i18n.loader import tr
    from src.ui.panels import settings_panel as sp

    class FakeSettings:
        file_path = Path("x/settings.ini")

        def set(self, *a) -> None:
            pass

        def save(self) -> bool:
            return False

    panel = sp.SettingsPanel.__new__(sp.SettingsPanel)
    panel._settings = FakeSettings()
    panel._settings.save = Mock(wraps=panel._settings.save)
    warned: list[tuple] = []
    informed: list[tuple] = []
    monkeypatch.setattr(sp.QMessageBox, "warning", staticmethod(lambda *a, **k: warned.append(a)))
    monkeypatch.setattr(sp.QMessageBox, "information", staticmethod(lambda *a, **k: informed.append(a)))
    assert panel._save_settings_or_warn() is False
    assert warned and not informed
    panel._settings.save.assert_called_once_with()
    assert warned == [(panel, tr("common.save_failed_title"), tr("common.msg_save_failed"))]


def _settings_save_form(directory: Path):
    panel = SimpleNamespace(
        _settings=SimpleNamespace(file_path=directory / "settings.ini",
                                  set=Mock(), save=Mock(return_value=False)),
        _update_weather_stats=Mock(),
    )
    for name, value in {
        "_smtp_host": " smtp.example.invalid ", "_smtp_port": " 465 ",
        "_smtp_user": " user@example.invalid ", "_smtp_pass": " placeholder ",
        "_weather_api_key": " placeholder ", "_weather_api_host": " example.invalid ",
        "_weather_lat": " 31.2 ", "_weather_lon": " 121.5 ",
    }.items():
        setattr(panel, name, SimpleNamespace(text=Mock(return_value=value)))
    for name, value in {
        "_auto_start": True, "_minimize_tray": False, "_reminder": True,
        "_animations": False, "_weather_auto_update": True,
    }.items():
        setattr(panel, name, SimpleNamespace(isChecked=Mock(return_value=value)))
    panel._balance_widgets = {"electricity": {
        "enabled": SimpleNamespace(isChecked=Mock(return_value=True)),
        "balance": SimpleNamespace(text=Mock(return_value=" 12.5 ")),
        "threshold": SimpleNamespace(text=Mock(return_value=" 5 ")),
    }}
    return panel


@pytest.mark.parametrize("name", [
    "_save_general_settings", "_save_email_settings",
    "_save_weather_settings", "_save_balance_settings",
])
def test_settings_entry_save_failure_stops_side_effects(qapp, monkeypatch, sandbox, name: str) -> None:
    from src import app
    from src.i18n.loader import tr
    from src.ui import animations
    from src.ui.panels import settings_panel as sp

    panel = _settings_save_form(sandbox)
    panel._save_settings_or_warn = Mock(side_effect=lambda: sp.SettingsPanel._save_settings_or_warn(panel))
    effects = Mock()
    monkeypatch.setattr(sp.QMessageBox, "warning", effects.warning)
    monkeypatch.setattr(sp.QMessageBox, "information", effects.information)
    monkeypatch.setattr(animations, "set_enabled", effects.animations)
    monkeypatch.setattr(app, "set_autostart", effects.autostart)
    monkeypatch.setattr(sp, "publish_reminder_preference", effects.preference)

    getattr(sp.SettingsPanel, name)(panel)

    panel._save_settings_or_warn.assert_called_once_with()
    panel._settings.save.assert_called_once_with()
    assert panel._settings.save.call_count == 1
    effects.warning.assert_called_once_with(
        panel, tr("common.save_failed_title"), tr("common.msg_save_failed"))
    effects.information.assert_not_called()
    effects.animations.assert_not_called()
    effects.autostart.assert_not_called()
    effects.preference.assert_not_called()
    panel._update_weather_stats.assert_not_called()


def test_all_four_settings_saves_use_guard() -> None:
    import inspect

    from src.ui.panels.settings_panel import SettingsPanel

    for name in ("_save_general_settings", "_save_email_settings",
                 "_save_weather_settings", "_save_balance_settings"):
        src = inspect.getsource(getattr(SettingsPanel, name))
        assert "_save_settings_or_warn()" in src, f"{name} 必须走统一保存守卫"
        assert "self._settings.save()" not in src


# ── 319: study 保存失败后仍 emit/刷新 ─────────────────────────────────────


def test_study_save_failure_does_not_emit(qapp, monkeypatch) -> None:
    from src.i18n.loader import tr
    from src.ui.panels import study_panel

    emitted: list[str] = []

    class FakeStudy:
        def save(self) -> bool:
            return False

    panel = study_panel.StudyPanel.__new__(study_panel.StudyPanel)
    panel._dm = type("DM", (), {"study": FakeStudy(),
                                "data_changed": type("S", (), {"emit": staticmethod(emitted.append)})()})()
    panel._dm.study.save = Mock(wraps=panel._dm.study.save)
    panel._refresh = Mock()
    warned: list[tuple] = []
    monkeypatch.setattr(study_panel.QMessageBox, "warning",
                        staticmethod(lambda *a, **k: warned.append(a)))
    result = panel._save()
    assert warned and emitted == []
    assert result is None
    panel._dm.study.save.assert_called_once_with()
    panel._refresh.assert_not_called()
    assert warned == [(panel, tr("study.dialog.error_title"), tr("study.msg_save_conflict"))]


# ── 298: 清单外分类被藏起来 ──────────────────────────────────────────────


def test_inventory_category_names_include_used_ones() -> None:
    from src.ui.panels.inventory_panel import _category_names

    got = _category_names(["日常消耗品", "衣物"], {"衣物": 2, "药品": 1})
    assert got == ["日常消耗品", "衣物", "药品"], got


# ── 301: 右键也会展开（应只认左键） ──────────────────────────────────────


def test_expandable_card_only_expands_on_left_click(qapp) -> None:
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QVBoxLayout, QWidget

    from src.ui.panels.inventory_panel import InventoryPanel
    from src.ui.styles.theme import get_colors

    calls: list[str] = []
    panel = QWidget()
    panel._expanded_items = set()
    panel._card_layout = QVBoxLayout(panel)
    panel._card_layout.addStretch(1)
    panel._toggle_expand = calls.append

    InventoryPanel._render_expandable_card(
        panel, get_colors(), {"id": "i1", "name": "抽纸", "quantity": 1, "status": "充足"})
    card = panel._card_layout.itemAt(panel._card_layout.count() - 2).widget()

    def press(button):
        ev = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(1, 1), QPointF(1, 1),
                         button, button, Qt.KeyboardModifier.NoModifier)
        card.mousePressEvent(ev)

    press(Qt.MouseButton.RightButton)
    assert calls == [], "右键不该展开"
    press(Qt.MouseButton.LeftButton)
    assert calls == ["i1"], "左键展开一次"


# ── 303: 菜单用裸 status（日期驱动的状态会过期） ──────────────────────────


def test_inventory_context_menu_uses_effective_status(qapp, monkeypatch) -> None:
    from datetime import date, timedelta

    from src.ui.panels import inventory_panel as ip

    labels: list[str] = []
    monkeypatch.setattr(ip, "add_action", lambda menu, text, *a, **k: labels.append(text))
    monkeypatch.setattr(ip, "add_separator", lambda menu: None)
    monkeypatch.setattr(ip, "new_menu", lambda *a, **k: object())
    monkeypatch.setattr(ip, "show_at_cursor", lambda menu: None)

    panel = ip.InventoryPanel.__new__(ip.InventoryPanel)
    panel._quick_update = lambda *a, **k: None
    panel._set_location = lambda *a, **k: None
    panel._email_reminder = lambda *a, **k: None
    panel._edit_tags = lambda *a, **k: None
    panel._edit_membership = lambda *a, **k: None
    panel._delete_item = lambda *a, **k: None

    # 存储的 status 是“充足”，但会员昨天到期 → effective_status 应为“需购”
    item = {"id": "i1", "name": "网盘", "category": "会员订阅", "status": "充足",
            "expires_on": (date.today() - timedelta(days=1)).isoformat()}
    panel._context_menu(item)
    need_buy = ip.InventoryPanel.CATEGORY_LABELS[ip.MEMBERSHIP_CATEGORY]["需购"]
    assert need_buy not in labels, f"当前状态已是需购，不该再给“需购”项：{labels}"
