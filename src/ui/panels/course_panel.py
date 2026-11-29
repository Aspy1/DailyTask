"""Course schedule panel — refined toolbar and table."""

import logging
from datetime import date, timedelta

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.i18n.loader import tr
from src.models.semester import (
    DEFAULT_TOTAL_WEEKS,
    STATE_ACTIVE,
    STATE_EXPIRED,
    STATE_NONE,
)
from src.services.data_manager import DataManager
from src.ui.components.semester_text import semester_state_text
from src.ui.styles.theme import SIZE_BODY_S, font, get_colors
from src.ui.widgets.course_table import CourseTable
from src.ui.widgets.rounded_button import RoundedButton
from src.ui.widgets.semester_dialog import SemesterDialog

logger = logging.getLogger(__name__)


class CoursePanel(QWidget):
    def __init__(self, dm: DataManager, parent=None) -> None:
        super().__init__(parent)
        self._dm = dm

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        c = get_colors()

        # Toolbar
        bar = QWidget()
        bar.setObjectName("courseBar")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(16, 8, 16, 8)

        self._week_label = QLabel()
        self._week_label.setFont(font(SIZE_BODY_S))
        self._week_label.setStyleSheet("font-weight: 600; border: none;")
        bar_layout.addWidget(self._week_label)

        semester_btn = RoundedButton(tr("panel.course.btn_semester"))
        semester_btn.setStyleSheet(f"""
            QPushButton {{ background-color: {c['btn_secondary_bg']}; color: {c['btn_secondary_fg']};
                border-radius: 8px; padding: 4px 12px; font-size: {SIZE_BODY_S}px; }}
            QPushButton:hover {{ background-color: {c['btn_secondary_hover']}; color: {c['btn_secondary_hover_fg']}; }}
        """)
        semester_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        semester_btn.clicked.connect(self._open_semester_dialog)
        bar_layout.addWidget(semester_btn)

        refresh_btn = RoundedButton(tr("panel.course.btn_refresh"))
        refresh_btn.setStyleSheet(f"""
            QPushButton {{ background-color: {c['btn_secondary_bg']}; color: {c['btn_secondary_fg']};
                border-radius: 8px; padding: 4px 12px; font-size: {SIZE_BODY_S}px; }}
            QPushButton:hover {{ background-color: {c['btn_secondary_hover']}; color: {c['btn_secondary_hover_fg']}; }}
        """)
        refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh_btn.clicked.connect(self._refresh)
        bar_layout.addWidget(refresh_btn)

        bar_layout.addStretch()

        for text, slot in [(tr("panel.course.btn_prev_week"), self._prev_week),
                           (tr("panel.course.btn_today"), self._go_today),
                           (tr("panel.course.btn_next_week"), self._next_week)]:
            btn = RoundedButton(text)
            btn.setStyleSheet(f"""
                QPushButton {{ background-color: {c['btn_secondary_bg']}; color: {c['btn_secondary_fg']};
                    border-radius: 8px; padding: 4px 12px; font-size: {SIZE_BODY_S}px; }}
                QPushButton:hover {{ background-color: {c['btn_secondary_hover']}; color: {c['btn_secondary_hover_fg']}; }}
            """)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(slot)
            bar_layout.addWidget(btn)

        layout.addWidget(bar)

        # Table — row count driven by semester data, default 5
        self._table = CourseTable(self._dm.courses.get_period_count())
        self._connect_table()
        layout.addWidget(self._table, stretch=1)

        # Footer
        footer = QWidget()
        footer.setObjectName("courseFooter")
        footer.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(16, 4, 16, 4)
        self._count_label = QLabel()
        self._count_label.setObjectName("courseCount")
        fl.addWidget(self._count_label)
        layout.addWidget(footer)

        self._current_week_offset = 0
        self._refresh()

    def _connect_table(self) -> None:
        """课程表信号接线（单独成方法：`__init__` 已接近「单函数 ≤60 行」）。"""
        self._table.course_rename_requested.connect(self._rename_course)
        self._table.course_delete_requested.connect(self._delete_course)
        self._table.course_attendance_toggle_requested.connect(self._toggle_attendance)

    @property
    def _week_number(self) -> int:
        """当前显示的周次 = **状态口径**的当前周 + 手动偏移（钳在 1..总周数）。

        口径统一在 `models/semester.py`：此前这里自己算日期、且状态栏另算一套，
        结果学期过期时两处显示不一致。
        """
        status = self._dm.courses.semester_status()
        total = status.get("total_weeks") or DEFAULT_TOTAL_WEEKS
        base = status.get("week") or (total if status["state"] == STATE_EXPIRED else 1)
        week = max(1, min(base + self._current_week_offset, total))
        self._current_week_offset = week - base
        return week

    def _refresh(self) -> None:
        status = self._dm.courses.semester_status()
        week = self._week_number
        total = status.get("total_weeks") or DEFAULT_TOTAL_WEEKS
        weeks_text = tr("panel.course.week_label", week=week, total=total)
        if status.get("state") == STATE_ACTIVE:
            self._week_label.setText(weeks_text)
        elif status.get("state") == STATE_NONE and not self._dm.courses.semesters:
            self._week_label.setText(semester_state_text(status))
        else:
            # 未开学 / 已结束 / 数据异常：状态 + 正在看的周次，两件事都说清
            self._week_label.setText(
                tr("panel.course.week_label_state",
                   state=semester_state_text(status), weeks=weeks_text))
        self._week_label.setStyleSheet(
            f"font-weight: 600; border: none; color: {get_colors()['fg_primary']};")

        courses = []
        for day in range(1, 8):
            courses.extend(self._dm.courses.get_courses_for_day(day, week))

        self._table.set_courses(courses, week, self._collect_markers(week),
                                self._dm.courses.conflicts_by_cell(week))
        self._count_label.setText(tr("panel.course.course_count", n=len(courses)))

    def _week_monday(self, week: int) -> date:
        """该周的"第 1 天"日期。

        有学期时以 `start_date + (week-1)*7` 为准（与 `_week_number` 的口径一致，
        注意学期开始日未必是周一）；没有学期时退回"本周一 + 偏移"。
        """
        semester = self._dm.courses.get_semester(self._dm.courses.current_semester)
        try:
            start = date.fromisoformat(semester["start_date"])
            return start + timedelta(days=(week - 1) * 7)
        except (KeyError, TypeError, ValueError):
            today = date.today()
            monday = today - timedelta(days=today.isoweekday() - 1)
            return monday + timedelta(days=self._current_week_offset * 7)

    def _collect_markers(self, week: int) -> dict[int, list[str]]:
        """`{isoweekday: [文案, ...]}`：本周每天要显示的 DDL / 考试 / 计划。"""
        monday = self._week_monday(week)
        markers: dict[int, list[str]] = {}

        def add(day: date, text: str) -> None:
            if 0 <= (day - monday).days < 7:
                markers.setdefault(day.isoweekday(), []).append(text)

        def parse(value: str) -> date | None:
            if not isinstance(value, str):
                return None
            try:
                return date.fromisoformat((value or "")[:10])
            except ValueError:
                return None

        for task in self._dm.tasks.pending:
            due = parse(task.get("due_date", ""))
            if due:
                add(due, tr("widget.course_table.marker_due", name=task.get("title", "")))

        for exam in self._dm.exams.exams:
            when = parse(exam.get("exam_date", ""))
            if when:
                add(when, tr("widget.course_table.marker_exam",
                             name=exam.get("course_name", "")))

        for offset in range(7):
            day = monday + timedelta(days=offset)
            for plan in self._dm.daily_logs.get_plans(day.isoformat()):
                add(day, tr("widget.course_table.marker_plan", name=plan.get("title", "")))

        return markers

    def _prev_week(self) -> None:
        self._current_week_offset -= 1
        self._refresh()

    def _next_week(self) -> None:
        self._current_week_offset += 1
        self._refresh()

    def _go_today(self) -> None:
        self._current_week_offset = 0
        self._refresh()

    def _open_semester_dialog(self) -> None:
        """打开学期管理（新建 / 切换 / 查看数据检查结果）。"""
        dialog = SemesterDialog(self._dm, self)
        if dialog.exec():
            self._current_week_offset = 0
            self._refresh()

    def _rename_course(self, course_id: str) -> None:
        course = None
        for c in self._dm.courses.courses:
            if c["id"] == course_id:
                course = c
                break
        if course is None:
            return
        old_name = course.get("name", "")
        new_name, ok = QInputDialog.getText(
            self, tr("panel.course.dlg_rename_title"), tr("panel.course.dlg_rename_label"), text=old_name
        )
        if ok and new_name.strip():
            self._dm.courses.update_course(course_id, {"name": new_name.strip()})
            if not self._dm.courses.save():
                self._dm.courses.update_course(course_id, {"name": old_name})   # 回滚（复盘 265）
                QMessageBox.warning(self, tr("common.save_failed_title"),
                                    tr("common.msg_save_failed"))
                return
            self._dm.data_changed.emit("update_course")
            self._refresh()

    def _toggle_attendance(self, course_id: str) -> None:
        """右键「会点名」开关：写 course["reminders"]，提醒服务据此提前 30 分钟提醒。"""
        from src.ui.widgets.course_table import toggle_course_attendance

        toggle_course_attendance(self._dm, course_id)
        self._refresh()

    def _delete_course(self, course_id: str) -> None:
        course = None
        for c in self._dm.courses.courses:
            if c["id"] == course_id:
                course = c
                break
        if course is None:
            return
        name = course.get("name", tr("panel.course.unknown_name"))
        reply = QMessageBox.question(
            self, tr("panel.course.dlg_delete_title"),
            tr("panel.course.dlg_delete_body", name=name),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._dm.courses.delete_course(course_id)
            self._dm.courses.save()
            self._dm.data_changed.emit("delete_course")
            self._refresh()

    def on_view_tasks(self, callback) -> None:
        """Register each callback once for this panel's lifetime."""
        callbacks = getattr(self, "_view_tasks_callbacks", ())
        if callback in callbacks:
            return
        self._table.view_course_tasks.connect(callback)
        self._view_tasks_callbacks = (*callbacks, callback)

    @property
    def table(self) -> CourseTable:
        return self._table

    def refresh_theme(self) -> None:
        """Reapply dynamic styles on theme change."""
        c = get_colors()
        # generic button style for this panel
        btn_qss = f"""
            QPushButton {{ background-color: {c['btn_secondary_bg']}; color: {c['btn_secondary_fg']};
                border-radius: 8px; padding: 4px 12px; font-size: {SIZE_BODY_S}px; }}
            QPushButton:hover {{ background-color: {c['btn_secondary_hover']}; color: {c['btn_secondary_hover_fg']}; }}
        """
        for btn in self.findChildren(QPushButton):
            try:
                btn.setStyleSheet(btn_qss)
            except Exception:
                logger.debug("CoursePanel.refresh_theme 中忽略异常", exc_info=True)

        # labels
        try:
            self._week_label.setStyleSheet("font-weight: 600; border: none; color: {};".format(c['fg_primary']))
        except Exception:
            logger.debug("CoursePanel.refresh_theme 中忽略异常", exc_info=True)

        # propagate to course table if it supports refresh
        if hasattr(self._table, 'refresh_theme') and callable(self._table.refresh_theme):
            try:
                self._table.refresh_theme()
            except Exception:
                logger.debug("CoursePanel.refresh_theme 中忽略异常", exc_info=True)
