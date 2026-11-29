"""课程表渲染：去网格 + 课程块（圆角/色条/两行）+ 今天列高亮 + 时段列降噪。

改造依据（2026-10-16 视觉审查）：
- 原来每个单元格都画 1px 边框 → 24 个格子变成 Excel；现在不画网格，只用极淡的
  横向分隔与"时段列底色"区分结构
- 原来课程只是"居中文本"，没有实体感；现在每节课是一个圆角块（左侧 3px 色条 +
  课程名 + 地点），连排多节次合并成一个块（`setSpan`）
- 表头降为 11px 常规字重；"今天"那一列用强调色
- 颜色索引改用 `crc32`：原来用 `hash()`，进程间随机化会导致**每次启动课程颜色都变**
"""

import re

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHeaderView,
    QLabel,
    QMenu,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src.i18n.loader import tr
from src.models.coerce import as_int
from src.models.course import ATTENDANCE_LEAD_MINUTES, PERIOD_TIMES
from src.models.course_rules import slots_of
from src.ui.styles.theme import (
    LAYOUT,
    RADIUS,
    SIZE_BODY_S,
    SIZE_TINY,
    SPACING,
    get_colors,
    surface_color,
)
from src.ui.widgets.menu import (
    add_action,
    add_separator,
    new_menu,
    show_at_cursor,
)

DAY_LABELS = [tr("day.monday"), tr("day.tuesday"), tr("day.wednesday"),
              tr("day.thursday"), tr("day.friday"), tr("day.saturday"), tr("day.sunday")]


def _rgba(color: str, alpha: float | None = None) -> QColor:
    """颜色 → QColor（统一覆盖 alpha）；格式或范围错误返回无效颜色。"""
    m = re.fullmatch(
        r"rgba\(\s*(\d{1,3}),\s*(\d{1,3}),\s*(\d{1,3}),\s*"
        r"(\d+(?:\.\d*)?|\.\d+)\s*\)", color.strip())
    if m:
        r, g, b = (int(m.group(i)) for i in (1, 2, 3))
        a = float(m.group(4))
        if max(r, g, b) > 255 or not 0 <= a <= 1:
            return QColor()
        c = QColor(r, g, b, int(a * 255))
    else:
        c = QColor(color)
    if alpha is not None:
        if not 0 <= alpha <= 1 or not c.isValid():
            return QColor()
        c.setAlpha(int(alpha * 255))
    return c


class _CourseChip(QFrame):
    """一节课的视觉块：圆角 + 左侧色条 + 课程名/地点两行。

    `reminder` 是给"作业截止 / 会点名"这类备注预留的槽位（数据模型待定，见 PLAN F-7）。
    """

    def __init__(self, course: dict, location: str, reminder: dict | None = None,
                 parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("courseChip")

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumHeight(LAYOUT["card_min_height_sm"])
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        body = QVBoxLayout(self)
        body.setContentsMargins(10, 7, 10, 7)
        body.setSpacing(2)

        self._name = QLabel(course.get("name", ""))
        self._name.setWordWrap(True)
        body.addWidget(self._name)

        self._loc = QLabel(location or "")
        self._loc.setWordWrap(True)
        body.addWidget(self._loc)

        self._reminder = QLabel("")
        self._reminder.setWordWrap(True)
        body.addWidget(self._reminder)

        body.addStretch()

        self.set_reminder(reminder)
        self.refresh_theme()

    def set_reminder(self, reminder: dict | None) -> None:
        """块上的提醒徽章（如「作业截止」「会点名」）；无则隐藏。"""
        text = (reminder or {}).get("text", "")
        self._reminder.setText(f"⚑ {text}" if text else "")
        self._reminder.setVisible(bool(text))

    def refresh_theme(self) -> None:
        c = get_colors()
        # 中性块：底 bg_surface + 细描边；不再逐课配色（用户要求"不用多余颜色"）
        self.setStyleSheet(
            f"#courseChip {{ background-color: {c['bg_surface']};"
            f" border: 1px solid {c['border']};"
            f" border-radius: {RADIUS['radius_md']}px; }}")
        self._name.setStyleSheet(
            f"color: {c['fg_primary']}; font-size: {SIZE_BODY_S}px; font-weight: 600;"
            f" background: transparent;")
        self._loc.setStyleSheet(
            f"color: {c['fg_secondary']}; font-size: {SIZE_TINY}px; background: transparent;")
        self._reminder.setStyleSheet(
            f"color: {c['accent_text']}; font-size: {SIZE_TINY}px; font-weight: 600;"
            f" background: transparent;")


class _ConflictChip(QFrame):
    """同一时段有两门课：一块里把两门都列出来。

    为什么需要：原来 `setCellWidget` 直接放块，**同一格的第二门课会覆盖第一门** ——
    选修/重修撞课时，课表看起来"只有一门课"，用户不知道要请假。
    """

    def __init__(self, courses: list[dict], parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("courseConflictChip")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumHeight(LAYOUT["card_min_height_sm"])
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._courses = courses

        body = QVBoxLayout(self)
        body.setContentsMargins(10, 7, 10, 7)
        body.setSpacing(2)

        self._header = QLabel(tr("widget.course_table.conflict_header"))
        self._header.setWordWrap(True)
        body.addWidget(self._header)

        self._names: list[QLabel] = []
        for course in courses:
            label = QLabel(course.get("name", ""))
            label.setWordWrap(True)
            body.addWidget(label)
            self._names.append(label)
        body.addStretch()
        self.refresh_theme()

    @property
    def courses(self) -> list[dict]:
        return self._courses

    def refresh_theme(self) -> None:
        c = get_colors()
        self.setStyleSheet(
            f"#courseConflictChip {{ background-color: {c['accent_bg']};"
            f" border: 1px solid {c['accent']};"
            f" border-radius: {RADIUS['radius_md']}px; }}")
        self._header.setStyleSheet(
            f"color: {c['accent_text']}; font-size: {SIZE_TINY}px; font-weight: 600;"
            f" background: transparent;")
        for label in self._names:
            label.setStyleSheet(
                f"color: {c['fg_primary']}; font-size: {SIZE_BODY_S}px; font-weight: 600;"
                f" background: transparent;")


def build_conflict_menu(courses: list[dict], parent=None) -> QMenu:
    """冲突块的右键菜单：逐门课提供"查看事项"（重命名/删除请走非冲突处的课程块）。"""
    menu = new_menu(parent)
    header = add_action(menu, tr("widget.course_table.conflict_header"))
    header.setEnabled(False)
    add_separator(menu)
    for course in courses:
        add_action(menu, tr("widget.course_table.menu_view_tasks"),
                   data=("view_tasks", course.get("name", "")))
    return menu


def build_course_context_menu(course: dict, parent=None) -> QMenu:
    """课程右键菜单（课程表与日程视图共用）。"""
    menu = new_menu(parent)
    course_id = course.get("id", "")

    add_action(menu, tr("widget.course_table.menu_rename"), data=("rename", course_id))
    add_action(menu, tr("widget.course_table.menu_delete"), data=("delete", course_id))
    add_action(menu, tr("widget.course_table.menu_view_tasks"),
               data=("view_tasks", course.get("name", "")))
    # 点名提醒：标签按当前状态翻转（与邮件提醒同一套路 —— Q-H15：用 data/回调，
    # 不要"exec 之后比较文案"，那会随措辞/i18n 失效）
    attendance_on = bool((course.get("reminders") or {}).get("attendance"))
    add_action(menu,
               tr("widget.course_table.menu_attendance_off" if attendance_on
                  else "widget.course_table.menu_attendance_on"),
               data=("toggle_attendance", course_id))
    return menu


def toggle_course_attendance(dm, course_id: str) -> bool:
    """切换课程的「会点名」标记，返回切换后的状态。

    写入 `course["reminders"] = {"attendance": bool, "lead_minutes": 30}`；
    提醒服务据此在**开课前 30 分钟**发邮件 + 托盘（`services/reminder_service.py`）。
    界面不猜"哪门课会点名" —— 这门课点不点名只有用户知道，所以做成右键开关。
    """
    course = next((c for c in dm.courses.courses if c.get("id") == course_id), None)
    if course is None:
        return False
    conf = dict(course.get("reminders") or {})
    conf["attendance"] = not conf.get("attendance", False)
    conf.setdefault("lead_minutes", ATTENDANCE_LEAD_MINUTES)
    before = dict(course.get("reminders") or {})
    dm.courses.update_course(course_id, {"reminders": conf})
    if not dm.courses.save():
        dm.courses.update_course(course_id, {"reminders": before})   # 回滚（复盘 450）
        return bool(before.get("attendance", False))
    dm.data_changed.emit("course")
    return bool(conf["attendance"])


# 列 / 行下限（审查 U6）：窄窗口（或展开 AI 面板）不许把 7 列挤到看不清 ——
# 保证"内容所需宽度"，装不下时由表格自己的滚动条接手。
DAY_COL_MIN_WIDTH = 96
ROW_MIN_HEIGHT = 56


def _grid_int(value: object) -> int | None:
    """Keep integer-compatible values while rejecting non-finite input."""
    try:
        return as_int(value)
    except (ValueError, OverflowError):
        return None


def _slot_bounds(slot: dict, period_count: int) -> tuple[int, int, int] | None:
    """把一节课的 `start/end` 折成 0 基行号；脏数据返回 None（复盘 388）。

    单门课的坏数据不该让整张课表画不出来。
    """
    if not isinstance(slot, dict):
        return None
    raw_start = _grid_int(slot.get("start"))
    raw_end = _grid_int(slot.get("end"))
    if raw_start is None or raw_end is None:
        return None
    start = raw_start - 1
    end = min(raw_end, period_count)
    if start < 0 or start >= end:
        return None
    return start, end, raw_start


class CourseTable(QTableWidget):
    """Course grid. Emits signals for context menu actions."""

    course_rename_requested = Signal(str)
    course_delete_requested = Signal(str)
    view_course_tasks = Signal(str)  # course_name
    course_attendance_toggle_requested = Signal(str)  # course_id

    def __init__(self, period_count: int = 5, parent=None) -> None:
        self._period_count = max(1, period_count)
        self._marker_row = self._period_count      # 末行：当日事项（DDL / 考试 / 计划）
        labels = [*self._build_labels(), tr("widget.course_table.row_items")]

        super().__init__(self._period_count + 1, 7, parent)
        self.setHorizontalHeaderLabels(DAY_LABELS)
        self.setVerticalHeaderLabels(labels)

        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.horizontalHeader().setMinimumHeight(LAYOUT["table_header_height"])
        self.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        # ⚠ 列/行都要有**下限**（审查 U6）：原来只有 Stretch，窄窗口（或展开 AI 面板）时
        # 7 列会被挤到看不清 —— 课程名换行后把教室等信息顶掉。
        # 下限保证"内容所需宽度"，装不下时由表格自己的滚动条接手。
        self.horizontalHeader().setMinimumSectionSize(DAY_COL_MIN_WIDTH)
        self.verticalHeader().setMinimumSectionSize(ROW_MIN_HEIGHT)
        # 事项行按内容自适应高度（其它行均分）
        self.verticalHeader().setSectionResizeMode(
            self._marker_row, QHeaderView.ResizeMode.ResizeToContents)
        self.verticalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
        self.verticalHeader().setMinimumWidth(LAYOUT["course_header_min_width"])

        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setShowGrid(False)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._on_context_menu)

        self._cell_courses: dict[tuple[int, int], dict] = {}
        self._chips: dict[tuple[int, int], QWidget] = {}
        self._marker_labels: dict[int, QLabel] = {}
        self._last_courses: list[dict] = []
        self._last_week: int | None = None
        self._last_markers: dict[int, list[str]] = {}
        self._last_conflicts: dict[tuple[int, int], list[dict]] = {}
        self._apply_qss()

    # ── 样式 ────────────────────────────────────────────────

    def _apply_qss(self) -> None:
        """表格样式（切主题时重跑）。无网格线，只留极淡的横向分隔。

        ⚠ 横向表头**不再在这里覆盖**：底色 / 字号 / 内边距一律走全局 QSS 的
        `QHeaderView::section`（chrome 表面 + `layout.table_*` 令牌），这样课程表
        和任务表的表头长得一样（A4）。这里只保留行头（vertical）的特例。
        """
        c = get_colors()
        self.setStyleSheet(f"""
            QTableWidget {{
                background-color: {surface_color("content")};
                border: none;
                gridline-color: transparent;
            }}
            QTableWidget::item {{
                padding: 0;
                border: none;
                border-bottom: 1px solid {c['divider']};
            }}
            QHeaderView::section:vertical {{
                background-color: {surface_color("chrome")};
                color: {c['fg_secondary']};
                border: none;
                border-right: 1px solid {c['divider']};
                border-bottom: 1px solid {c['divider']};
                padding: {LAYOUT["table_cell_pad_v"]}px {SPACING["spacing_xs"]}px;
                font-size: {SIZE_TINY}px;
                font-weight: 400;
            }}
        """)
        self._highlight_today_header()

    def _highlight_today_header(self) -> None:
        """「今天」那一列的表头用强调色 + 浅底；其余列**不覆盖**颜色/字体。

        ⚠ 其余列以前会显式写 `fg_hint` + `setBold(False)`，那是对全局表头样式的
        覆盖（颜色与字重都和 QSS 不一致）→ 现在清掉角色，让 QSS 生效（A4）。
        """
        from datetime import date

        c = get_colors()
        today_col = date.today().isoweekday() - 1
        for col in range(7):
            item = self.horizontalHeaderItem(col)
            if item is None:
                continue
            if col == today_col:
                item.setForeground(QColor(c["accent_text"]))
                item.setBackground(_rgba(c["accent_bg"]))
            else:
                for role in (Qt.ItemDataRole.ForegroundRole,
                             Qt.ItemDataRole.BackgroundRole,
                             Qt.ItemDataRole.FontRole):
                    item.setData(role, None)

    def _build_labels(self) -> list[str]:
        labels = []
        for i in range(self._period_count):
            if i < len(PERIOD_TIMES):
                start, end = PERIOD_TIMES[i]
                labels.append(f"{start}\n{end}")
            else:
                labels.append(tr("widget.course_table.period_nth", n=i + 1))
        return labels

    @property
    def period_count(self) -> int:
        return self._period_count

    def refresh_theme(self) -> None:
        """切主题后重刷：样式表 + 课程块（块内颜色是写死的，必须重建）。"""
        self._apply_qss()
        self.set_courses(self._last_courses, self._last_week,
                         self._last_markers, self._last_conflicts)

    # ── 数据 → 视图 ─────────────────────────────────────────

    def set_courses(self, courses: list[dict], week: int | None = None,
                    markers: dict[int, list[str]] | None = None,
                    conflicts: dict[tuple[int, int], list[dict]] | None = None) -> None:
        """`markers`：`{isoweekday(1-7): [文案, ...]}` —— 当天的事项（DDL/考试/计划）。
        `conflicts`：`{(day_of_week, 节次): [课程, ...]}` —— 同一时段两门课的格子。
        """
        self._last_courses, self._last_week = courses, week
        self._last_markers = markers or {}
        self._last_conflicts = conflicts or {}

        self._apply_chip_specs(self._chip_specs(courses))
        self._render_markers()

    def _chip_specs(self, courses: list[dict]) -> list[dict]:
        """把课程/冲突折成「格子 → 块」清单（复盘 387：先算签名，再决定复用谁）。"""
        specs: list[dict] = []
        drawn: set[tuple[int, int]] = set()
        for course in courses:
            specs.extend(self._specs_for_course(course, drawn))
        return specs

    def _specs_for_course(self, course: dict, drawn: set[tuple[int, int]]) -> list[dict]:
        if not isinstance(course, dict):
            return []
        day = _grid_int(course.get("day_of_week", 1))
        if day is None or not 1 <= day <= 7:
            return []
        slots = course.get("time_slots", [])
        if not isinstance(slots, (list, tuple)):
            return []
        day -= 1
        specs: list[dict] = []
        for slot in slots:
            bounds = _slot_bounds(slot, self._period_count)
            if bounds is None:
                continue
            start, end, raw_start = bounds
            cell = (day + 1, raw_start)
            if cell in self._last_conflicts:
                if cell in drawn:
                    continue
                drawn.add(cell)
                specs.append(self._conflict_spec(day, cell))
                continue
            location = slot.get("location", course.get("location", ""))
            specs.append({"key": (start, day), "start": start, "end": end,
                          "col": day, "kind": "course", "course": course,
                          "location": location,
                          "sig": ("course", repr(course), location, start, end)})
        return specs

    def _conflict_spec(self, day: int, cell: tuple[int, int]) -> dict:
        group = self._last_conflicts[cell]
        rows = [n for course in group for n in slots_of(course)]
        start = max(0, (min(rows) if rows else 1) - 1)
        end = min(self._period_count, max(rows) if rows else 1)
        if start >= end:
            end = start + 1
        return {"key": (start, day), "start": start, "end": end, "col": day,
                "kind": "conflict", "courses": group,
                "sig": ("conflict", repr(group), start, end)}

    def _apply_chip_specs(self, specs: list[dict]) -> None:
        """只替换签名变化的块；未变化的 chip 原对象保留（复盘 387）。"""
        desired = {spec["key"]: spec for spec in specs}
        sigs: dict[tuple[int, int], tuple] = getattr(self, "_chip_sigs", {})
        self._remove_changed_chips(desired, sigs)
        self.clearSpans()
        for spec in specs:
            self._place_or_reuse(spec, sigs)
        self._rebuild_cell_courses(specs)
        self._chip_sigs = sigs

    def _remove_changed_chips(self, desired: dict, sigs: dict) -> None:
        for key, old_sig in list(sigs.items()):
            spec = desired.get(key)
            if spec is not None and spec["sig"] == old_sig:
                continue
            chip = self._chips.pop(key, None)
            if chip is not None:
                chip.setParent(None)
                chip.deleteLater()
            item = self.item(key[0], key[1])
            if item is not None:
                self.takeItem(key[0], key[1])
            del sigs[key]

    def _place_or_reuse(self, spec: dict, sigs: dict) -> None:
        key = spec["key"]
        if key not in sigs:
            if spec["kind"] == "course":
                self._place_course(spec["start"], spec["end"], spec["col"],
                                   spec["course"], spec["location"])
            else:
                self._place_conflict(spec["col"], spec["courses"])
            sigs[key] = spec["sig"]
        elif spec["end"] - spec["start"] > 1:
            self.setSpan(spec["start"], spec["col"], spec["end"] - spec["start"], 1)

    def _rebuild_cell_courses(self, specs: list[dict]) -> None:
        self._cell_courses.clear()
        for spec in specs:
            course = spec["course"] if spec["kind"] == "course" else spec["courses"][0]
            for row in range(spec["start"], spec["end"]):
                self._cell_courses[(row, spec["col"])] = course

    def _place_conflict(self, col: int, courses: list[dict]) -> None:
        """冲突格：按两门课合起来的节次范围放一个"列出两门课"的块。"""
        rows = [slot for course in courses for slot in slots_of(course)]
        start = max(0, (min(rows) if rows else 1) - 1)
        end = min(self._period_count, max(rows) if rows else 1)
        if start >= end:
            end = start + 1
        if end - start > 1:
            self.setSpan(start, col, end - start, 1)

        chip = _ConflictChip(courses, self)
        chip.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        chip.customContextMenuRequested.connect(
            lambda pos, c=chip: self._show_conflict_menu(c))
        self.setCellWidget(start, col, chip)
        self._chips[(start, col)] = chip

        item = QTableWidgetItem("")
        item.setFlags(Qt.ItemFlag.ItemIsEnabled)
        self.setItem(start, col, item)
        for row in range(start, end):
            self._cell_courses.setdefault((row, col), courses[0])

    def _show_conflict_menu(self, chip: _ConflictChip) -> None:
        menu = build_conflict_menu(chip.courses, self)
        chosen = show_at_cursor(menu)
        if chosen is None or chosen.data() is None:
            return
        action_type, payload = chosen.data()
        if action_type == "view_tasks":
            self.view_course_tasks.emit(payload)

    def _render_markers(self) -> None:
        """末行列出当天事项。

        为什么要它：周视图只有课程块时，**没课的日子一片空白** —— 用户会以为
        "这周什么都没有"，而实际上有作业截止、考试、日程计划。这里把它们列出来。
        """
        c = get_colors()
        for label in self._marker_labels.values():
            label.setParent(None)
            label.deleteLater()
        self._marker_labels.clear()

        markers = self._last_markers
        self.setRowHidden(self._marker_row, not any(markers.values()))
        for col in range(7):
            items = markers.get(col + 1, [])
            if not items:
                self.removeCellWidget(self._marker_row, col)
                continue
            label = QLabel("\n".join(items))
            label.setWordWrap(True)
            label.setContentsMargins(8, 6, 8, 6)
            label.setStyleSheet(
                f"color: {c['fg_secondary']}; font-size: {SIZE_TINY}px;"
                f" background: transparent;")
            self.setCellWidget(self._marker_row, col, label)
            self._marker_labels[col] = label

    def _place_course(self, start: int, end: int, col: int, course: dict,
                      location: str) -> None:
        """连排多节次合并成一个块（`setSpan`），而不是每格重复一遍。"""
        span = end - start
        if span > 1:
            self.setSpan(start, col, span, 1)

        chip = _CourseChip(course, location, course.get("reminder"), self)
        chip.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        chip.customContextMenuRequested.connect(
            lambda pos, c=chip: self._open_menu_at(c.mapTo(self.viewport(), pos)))
        self.setCellWidget(start, col, chip)
        self._chips[(start, col)] = chip

        item = QTableWidgetItem("")            # 占位：让 indexAt() 在 cellWidget 之下仍可用
        item.setFlags(Qt.ItemFlag.ItemIsEnabled)
        self.setItem(start, col, item)
        for row in range(start, end):
            self._cell_courses[(row, col)] = course

    # ── 右键 ────────────────────────────────────────────────

    def _on_context_menu(self, pos) -> None:
        self._open_menu_at(pos)

    def _open_menu_at(self, pos) -> None:
        index = self.indexAt(pos)
        if not index.isValid():
            return
        course = self._cell_courses.get((index.row(), index.column()))
        if course is None:
            return

        menu = build_course_context_menu(course, self)
        chosen = show_at_cursor(menu)
        if chosen is None or chosen.data() is None:
            return

        action_type, payload = chosen.data()
        course_id = course.get("id", "")
        if action_type == "rename":
            self.course_rename_requested.emit(course_id)
        elif action_type == "delete":
            self.course_delete_requested.emit(course_id)
        elif action_type == "view_tasks":
            self.view_course_tasks.emit(payload)
        elif action_type == "toggle_attendance":
            self.course_attendance_toggle_requested.emit(course_id)
