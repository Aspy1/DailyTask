"""第二批整改的回归测试（复盘 270/274/279/283/286/288）。"""
# ruff: noqa: ANN002, ANN003, ANN202, ANN204, RUF012
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


# ── 283: 脏 days 让 _weekly_tag_text 崩 ────────────────────────────────────


def test_weekly_tag_text_skips_dirty_days(qapp) -> None:
    from src.ui.panels.habit_panel import _HabitCard

    text = _HabitCard._weekly_tag_text({"days": [3, "x", 9, 1, 1, None]})
    assert "一" in text and "三" in text and "二" not in text
    assert _HabitCard._weekly_tag_text({"days": None})      # 不崩


# ── 286: 不过滤时 sort 改了模型自身的记录顺序 ──────────────────────────────


def test_expense_filter_does_not_mutate_model_order(qapp) -> None:
    from src.ui.panels.expense_panel import ExpensePanel

    class FakeExpenses:
        records = [{"date": "2026-11-01"}, {"date": "2026-11-03"}, {"date": "2026-11-02"}]

    class FakeDM:
        expenses = FakeExpenses()

    panel = ExpensePanel.__new__(ExpensePanel)
    panel._dm = FakeDM()
    panel._filter_category = None
    panel._filter_start = None
    panel._filter_end = None
    before = [r["date"] for r in FakeExpenses.records]
    got = panel._get_filtered()
    assert [r["date"] for r in got] == ["2026-11-03", "2026-11-02", "2026-11-01"]
    assert [r["date"] for r in FakeExpenses.records] == before, "模型顺序不该被改"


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
            pass

        def delete_exam(self, eid):
            self.data["exams"] = [e for e in self.exams if e["id"] != eid]
            return True

        def save(self):
            return save_ok

    class FakeDM:
        exams = FakeExams()
        data_changed = type("S", (), {"emit": staticmethod(emitted.append)})()

    from PySide6.QtWidgets import QWidget

    panel = QWidget()                 # QMessageBox 需要一个真 parent
    dm = FakeDM()
    panel._dm = dm
    panel._refresh = lambda: None
    return panel, dm.exams, emitted


def test_add_exam_save_failure_warns_and_skips_emit(qapp, monkeypatch) -> None:
    from src.ui.panels import exam_panel
    from src.ui.panels.exam_panel import ExamPanel

    panel, _model, emitted = _fake_exam_panel(save_ok=False)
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


def test_delete_exam_rolls_back_on_save_failure(qapp, monkeypatch) -> None:
    from src.ui.panels import exam_panel
    from src.ui.panels.exam_panel import ExamPanel

    panel, model, emitted = _fake_exam_panel(save_ok=False)
    warned: list[tuple] = []
    monkeypatch.setattr(exam_panel.QMessageBox, "warning",
                        staticmethod(lambda *a, **k: warned.append(a)))
    monkeypatch.setattr(exam_panel.QMessageBox, "exec", lambda self: exam_panel.QMessageBox.StandardButton.Yes)
    before = list(model.exams)
    ExamPanel._delete_exam(panel, "e1")
    assert model.exams == before, "保存失败要回滚内存中的删除"
    assert warned and emitted == []


# ── 279: 打卡保存失败仍继续加任务/emit ────────────────────────────────────


def test_toggle_habit_rolls_back_on_save_failure(qapp, monkeypatch) -> None:
    from src.ui.panels import habit_panel

    logged: list[bool] = []
    emitted: list[str] = []

    class FakeHabits:
        def is_done_today(self, _hid):
            return False

        def log(self, _hid, done):
            logged.append(done)
            return []

        def save(self):
            return False

    class FakeDM:
        habits = FakeHabits()
        tasks = type("T", (), {"add": staticmethod(lambda x: None), "save": lambda: True})()
        data_changed = type("S", (), {"emit": staticmethod(emitted.append)})()

    panel = habit_panel.HabitPanel.__new__(habit_panel.HabitPanel)
    panel._dm = FakeDM()
    panel._refresh = lambda: None
    warned: list[tuple] = []
    monkeypatch.setattr(habit_panel.QMessageBox, "warning",
                        staticmethod(lambda *a, **k: warned.append(a)))
    panel._toggle_habit("h1")
    assert logged == [True, False], "失败后用相反状态回滚"
    assert warned and emitted == []


# ── 288: 记账保存失败却清空输入框并 emit ──────────────────────────────────


def test_add_expense_save_failure_keeps_inputs(qapp, monkeypatch) -> None:
    from src.ui.panels import expense_panel

    emitted: list[str] = []

    class FakeExpenses:
        def add(self, _data):
            pass

        def save(self):
            return False

    class FakeInput:
        def __init__(self, text):
            self._text = text
            self.cleared = 0

        def text(self):
            return self._text

        def clear(self):
            self.cleared += 1

    class FakeCombo:
        def currentData(self):
            return "food"

    panel = expense_panel.ExpensePanel.__new__(expense_panel.ExpensePanel)
    panel._dm = type("DM", (), {"expenses": FakeExpenses(),
                                "data_changed": type("S", (), {"emit": staticmethod(emitted.append)})()})()
    panel._amount_input = FakeInput("12.5")
    panel._note_input = FakeInput("午饭")
    panel._cat_combo = FakeCombo()
    panel._refresh = lambda: None
    warned: list[tuple] = []
    monkeypatch.setattr(expense_panel.QMessageBox, "warning",
                        staticmethod(lambda *a, **k: warned.append(a)))

    panel._add_expense()
    assert warned, "保存失败要提示"
    assert panel._amount_input.cleared == 0 and panel._note_input.cleared == 0
    assert emitted == []


def test_describe_schedule_reuses_weekly_text(qapp) -> None:
    from src.ui.panels.habit_panel import _describe_schedule

    text = _describe_schedule({"type": "weekly", "days": [2, "x", 9]})
    assert "二" in text and "一" not in text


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
    from src.ui.panels import settings_panel as sp

    class FakeSettings:
        file_path = Path("x/settings.ini")

        def set(self, *a) -> None:
            pass

        def save(self) -> bool:
            return False

    panel = sp.SettingsPanel.__new__(sp.SettingsPanel)
    panel._settings = FakeSettings()
    warned: list[tuple] = []
    informed: list[tuple] = []
    monkeypatch.setattr(sp.QMessageBox, "warning", staticmethod(lambda *a, **k: warned.append(a)))
    monkeypatch.setattr(sp.QMessageBox, "information", staticmethod(lambda *a, **k: informed.append(a)))
    assert panel._save_settings_or_warn() is False
    assert warned and not informed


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
    from src.ui.panels import study_panel

    emitted: list[str] = []

    class FakeStudy:
        def save(self) -> bool:
            return False

    panel = study_panel.StudyPanel.__new__(study_panel.StudyPanel)
    panel._dm = type("DM", (), {"study": FakeStudy(),
                                "data_changed": type("S", (), {"emit": staticmethod(emitted.append)})()})()
    panel._refresh = lambda: None
    warned: list[tuple] = []
    monkeypatch.setattr(study_panel.QMessageBox, "warning",
                        staticmethod(lambda *a, **k: warned.append(a)))
    panel._save()
    assert warned and emitted == []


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
