# ruff: noqa: ANN201, PLR0913
"""日程的 日/周 切换与周视图「事项行」（合并 B）。

背景：课程表原来是独立导航项，且**只有课程块** —— 没课的日子一片空白，
用户会以为"这周什么都没有"，而实际上有作业截止、考试、日程计划。
现在：课程表并入「日程」，顶部 日/周 切换；周视图末行列出每天的事项。
"""

from datetime import date, datetime, timedelta

import pytest
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QApplication, QLabel, QScrollArea

from src.i18n.loader import tr
from src.models import course, semester_registry
from src.services.data_manager import DataManager
from src.ui.panels import course_panel
from src.ui.styles import theme
from src.ui.widgets import schedule_view
from src.ui.widgets.schedule_view import ScheduleView

_SEMESTER_START = date(2026, 11, 23)


@pytest.fixture(autouse=True)
def fixed_schedule_clock(monkeypatch, sandbox):
    """同一固定时钟驱动排课日、时段及学期周次；写入仅限 sandbox。"""
    clock = {"now": datetime(2026, 11, 30, 12)}

    class FixedDateTime(datetime):
        @classmethod
        def now(cls):
            return clock["now"]

    class BusinessDate(date):
        @classmethod
        def today(cls):
            return course.schedule_date()

    monkeypatch.setattr(course, "datetime", FixedDateTime)
    monkeypatch.setattr(schedule_view, "datetime", FixedDateTime)
    monkeypatch.setattr(semester_registry, "date", BusinessDate)
    monkeypatch.setattr(course_panel, "date", BusinessDate)
    return clock


def _monday() -> date:
    today = course.schedule_date()
    return today - timedelta(days=today.isoweekday() - 1)


def _view(tmp_path) -> tuple[ScheduleView, DataManager]:
    dm = DataManager(tmp_path)
    dm.create_semester("固定测试学期", _SEMESTER_START, total_weeks=4)
    return ScheduleView(dm), dm


def _assert_mode_controls(sv: ScheduleView, mode: str) -> None:
    active, idle = ((sv._mode_day, sv._mode_week) if mode == "day"
                    else (sv._mode_week, sv._mode_day))
    QApplication.processEvents()
    for button, token in ((active, "accent"), (idle, "btn_secondary_bg")):
        assert button.isEnabled()
        assert not button.isHidden()
        button._absorb_qss()
        assert button._bg["normal"] == theme.qcolor(theme.get_colors()[token])
    assert sv._mode_day.text() == tr("widget.schedule.mode_day")
    assert sv._mode_week.text() == tr("widget.schedule.mode_week")


def _marker_texts(table) -> dict[int, list[str]]:
    assert table.columnCount() == 7
    assert 0 <= table._marker_row < table.rowCount()
    texts = {}
    for column in range(table.columnCount()):
        label = table.cellWidget(table._marker_row, column)
        assert label is None or isinstance(label, QLabel)
        texts[column + 1] = label.text().splitlines() if label is not None else []
    return texts


@pytest.mark.parametrize(("now", "expected_day", "expected_week"), [
    (datetime(2026, 11, 29, 0, 59), date(2026, 11, 28), 1),
    (datetime(2026, 11, 29, 1), date(2026, 11, 29), 1),
    (datetime(2026, 11, 30, 0), date(2026, 11, 29), 1),
    (datetime(2026, 11, 30, 0, 59), date(2026, 11, 29), 1),
    (datetime(2026, 11, 30, 1), date(2026, 11, 30), 2),
])
def test_schedule_clock_shares_business_day_and_week(
        qapp, sandbox, fixed_schedule_clock, now, expected_day, expected_week) -> None:
    fixed_schedule_clock["now"] = now
    sv, dm = _view(sandbox)
    monday = expected_day - timedelta(days=expected_day.weekday())
    assert course.schedule_date() == expected_day
    assert sv._target_date == expected_day
    assert _monday() == monday
    assert dm.courses.semester_status()["week"] == expected_week
    sv._mode_week.click()
    assert sv.course_panel._week_number == expected_week
    assert sv.course_panel._week_monday(expected_week) == monday


def test_default_mode_is_day(qapp, tmp_path) -> None:
    sv, _ = _view(tmp_path)
    assert sv.view_mode == "day"
    assert sv._stack.currentIndex() == 0
    assert isinstance(sv._stack.currentWidget(), QScrollArea)
    assert sv._stack.currentWidget().widget() is sv._content
    _assert_mode_controls(sv, "day")
    assert sv._nav_buttons
    assert all(not button.isHidden() for button in sv._nav_buttons)
    assert not sv._date_label.isHidden()
    assert not sv._refresh_btn.isHidden()
    assert sv._date_label.text().startswith(sv._target_date.isoformat())


def test_switch_between_day_and_week(qapp, tmp_path) -> None:
    sv, _ = _view(tmp_path)
    day_page = sv._stack.currentWidget()
    requested = QSignalSpy(sv.course_table_requested)
    assert sv._nav_buttons
    _assert_mode_controls(sv, "day")

    sv._mode_week.click()
    assert sv.view_mode == "week"
    assert sv._stack.currentIndex() == 1
    assert sv._stack.currentWidget() is sv.course_panel
    assert requested.count() == 1
    _assert_mode_controls(sv, "week")
    # 日视图专属控件（日期导航 / 调整）在周视图里隐藏
    # 用 isHidden()（显式隐藏标志）而不是 isVisible()：后者要求整条祖先链都可见
    assert all(b.isHidden() for b in sv._nav_buttons)
    assert sv._date_label.isHidden()
    assert sv._refresh_btn.isHidden()

    sv._mode_day.click()
    assert sv.view_mode == "day"
    assert sv._stack.currentIndex() == 0
    assert sv._stack.currentWidget() is day_page
    assert requested.count() == 1
    _assert_mode_controls(sv, "day")
    assert all(not button.isHidden() for button in sv._nav_buttons)
    assert not sv._date_label.isHidden()
    assert not sv._refresh_btn.isHidden()


def test_week_view_lists_ddl_exam_and_plan(qapp, sandbox) -> None:
    """周视图的"事项行"必须把当天的 DDL / 考试 / 计划都列出来。"""
    monday = _monday()
    sv, dm = _view(sandbox)
    dm.tasks.add({"title": "习题一", "due_date": monday.isoformat()})
    dm.exams.add_exam({"course_name": "高等数学",
                       "exam_date": (monday + timedelta(days=2)).isoformat()})
    dm.daily_logs.add_plan({"title": "复习", "time_slot": 3},
                           day=(monday + timedelta(days=1)).isoformat())
    dm.tasks.add({"title": "Monday extra", "due_date": monday.isoformat()})
    dm.tasks.add({"title": "Sunday task",
                  "due_date": (monday + timedelta(days=6)).isoformat()})
    for offset in (-1, 7):
        outside = (monday + timedelta(days=offset)).isoformat()
        dm.tasks.add({"title": "Outside task", "due_date": outside})
        dm.exams.add_exam({"course_name": "Outside exam", "exam_date": outside})
        dm.daily_logs.add_plan({"title": "Outside plan", "time_slot": 3}, day=outside)

    panel = sv.course_panel
    sv._set_mode("week")
    markers = panel._collect_markers(panel._week_number)

    assert "习题一" in " ".join(markers[1])          # 周一：作业截止
    assert "复习" in " ".join(markers[2])            # 周二：计划
    assert "高等数学" in " ".join(markers[3])        # 周三：考试

    table = panel.table
    assert not table.isRowHidden(table._marker_row)
    assert table.rowCount() == table.period_count + 1
    assert panel._week_monday(panel._week_number) == monday
    assert panel._week_number == dm.courses.semester_status()["week"] == 2
    expected = {day: [] for day in range(1, 8)}
    expected[1] = [tr("widget.course_table.marker_due", name="习题一"),
                   tr("widget.course_table.marker_due", name="Monday extra")]
    expected[2] = [tr("widget.course_table.marker_plan", name="复习")]
    expected[3] = [tr("widget.course_table.marker_exam", name="高等数学")]
    expected[7] = [tr("widget.course_table.marker_due", name="Sunday task")]
    assert markers == {day: texts for day, texts in expected.items() if texts}
    assert _marker_texts(table) == expected


def test_marker_row_hidden_when_week_is_empty(qapp, sandbox) -> None:
    sv, dm = _view(sandbox)
    dm.courses.add_course({"name": "Visible course", "day_of_week": 1,
                           "time_slots": [{"start": 1, "end": 1}],
                           "weeks": {"start": 1, "end": 4}})
    sv._set_mode("week")
    panel = sv.course_panel
    assert panel._week_number == dm.courses.semester_status()["week"] == 2
    assert panel._week_monday(panel._week_number) == _monday()
    assert panel._collect_markers(panel._week_number) == {}
    table = panel.table
    assert table.period_count > 0
    assert table.rowCount() == table.period_count + 1
    assert 0 <= table._marker_row < table.rowCount()
    assert table._marker_row == table.period_count
    header = table.verticalHeaderItem(table._marker_row)
    assert header is not None
    assert header.text() == tr("widget.course_table.row_items")
    assert table.isRowHidden(table._marker_row)
    assert all(not table.isRowHidden(row) for row in range(table.period_count))
    assert _marker_texts(table) == {day: [] for day in range(1, 8)}
    chip = table.cellWidget(0, 0)
    assert chip is not None
    assert any(label.text() == "Visible course" for label in chip.findChildren(QLabel))


@pytest.mark.parametrize(("initial_mode", "target_mode"), [
    ("light", "dark"), ("dark", "light"),
])
def test_week_view_survives_theme_refresh(
        qapp, sandbox, monkeypatch, initial_mode, target_mode) -> None:
    """换主题时周视图要重建（块与事项行的颜色是写死的）。"""
    original_mode = theme.get_mode()
    original_qss = qapp.styleSheet()
    original_palette = qapp.palette()
    # 全局重映射不能替代被测视图自己的 refresh_theme 接线。
    monkeypatch.setattr(theme, "remap_stylesheets", lambda *_args: 0)
    try:
        qapp.setStyleSheet(theme.switch_theme(initial_mode))
        monday = _monday()
        sv, dm = _view(sandbox)
        dm.tasks.add({"title": "习题一", "due_date": monday.isoformat()})
        sv._set_mode("week")
        table = sv.course_panel.table
        expected = {day: [] for day in range(1, 8)}
        expected[1] = [tr("widget.course_table.marker_due", name="习题一")]
        assert _marker_texts(table) == expected
        label = table.cellWidget(table._marker_row, 0)
        assert isinstance(label, QLabel)
        label.ensurePolished()
        old_color = theme.qcolor(theme.get_colors()["fg_secondary"])
        assert label.palette().color(label.foregroundRole()) == old_color

        qapp.setStyleSheet(theme.switch_theme(target_mode))
        assert theme.get_mode() == target_mode
        new_color = theme.qcolor(theme.get_colors()["fg_secondary"])
        assert new_color != old_color
        for _ in range(2):
            sv.refresh_theme()
            table = sv.course_panel.table
            assert not table.isRowHidden(table._marker_row)
            assert sv.view_mode == "week"
            assert sv._stack.currentWidget() is sv.course_panel
            assert _marker_texts(table) == expected
            label = table.cellWidget(table._marker_row, 0)
            assert isinstance(label, QLabel)
            label.ensurePolished()
            assert label.palette().color(label.foregroundRole()) == new_color
    finally:
        theme.switch_theme(original_mode)
        qapp.setStyleSheet(original_qss)
        qapp.setPalette(original_palette)


def test_course_panel_is_reachable_from_workspace(qapp, tmp_path) -> None:
    """课程表不再是独立面板，但仍要有入口（菜单/测试用）。"""
    from src.services.settings_manager import SettingsManager
    from src.ui.components.main_workspace import MainWorkspace

    settings = SettingsManager(tmp_path / "settings.ini")
    settings.load()
    dm = DataManager(tmp_path)
    ws = MainWorkspace(settings, dm, None)

    assert "courses" not in ws._panel_map          # 独立面板已取消
    assert ws.course_panel is ws._schedule_view.course_panel
    assert ws.course_panel.table is not None


def test_course_note_is_rendered_on_slot_card(qapp, tmp_path) -> None:
    sv, _dm = _view(tmp_path)
    plans = [{"course_name": "高等数学", "type": "course_note", "title": "带计算器"}]
    card = sv._create_course_item({"name": "高等数学"}, plans, theme.get_colors())
    texts = [label.text() for label in card.findChildren(QLabel)]
    assert any("📌 带计算器" in text for text in texts)
