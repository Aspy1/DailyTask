"""Habit tracking panel — card grid layout with attached tasks."""

import logging

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from src.i18n.loader import tr
from src.services.data_manager import DataManager
from src.ui.panels.habit_dialogs import HabitDialog
from src.ui.styles.cards import Card
from src.ui.styles.theme import (
    FAB,
    SIZE_BODY,
    SIZE_BODY_S,
    SIZE_CAPTION,
    SIZE_FAB,
    SIZE_TINY,
    font,
    get_colors,
)
from src.ui.widgets.flow_grid import FlowGrid
from src.ui.widgets.menu import (
    add_action,
    new_menu,
    show_at_cursor,
)
from src.ui.widgets.rounded_button import RoundedButton

CARD_MIN_WIDTH = 210
# **最小**高度（不是固定高度）：内容多就长高，不再一律截到 135（审查 U6）
CARD_MIN_HEIGHT = 135


logger = logging.getLogger(__name__)


def _visible_habit_entries(dm) -> list[tuple[str, dict, bool, bool, str]]:
    """今天该显示的习惯：`(id, habit, active, done, 内容签名)`（复盘 278）。"""
    entries: list[tuple[str, dict, bool, bool, str]] = []
    for habit in dm.habits.habits:
        active = dm.habits.is_active_today(habit["id"])
        done = dm.habits.is_done_today(habit["id"])
        if not active and not done:
            continue
        entries.append((habit["id"], habit, active, done,
                        f"{habit!r}|{active}|{done}"))
    return entries


def _make_habit_card(panel, habit: dict, active: bool, done: bool) -> "_HabitCard":
    """建卡并接线（只在新卡/内容变化时调用）。"""
    card = _HabitCard(habit, active, done)
    card.toggled.connect(panel._toggle_habit)
    card.edit_requested.connect(panel._edit_habit)
    card.postpone_clicked.connect(panel._postpone_habit)
    card.skip_clicked.connect(panel._skip_habit)
    card.setParent(panel._grid)
    card.show()
    return card


def _drop_card(card) -> None:
    """从网格摘掉一张卡（延迟销毁）。"""
    card.hide()
    card.setParent(None)
    card.deleteLater()


def _drop_stale_cards(old_cards: dict, new_cards: dict) -> None:
    """删掉本次不再显示的卡片。"""
    for hid, (card, _sig) in old_cards.items():
        if hid not in new_cards:
            _drop_card(card)


def _save_habit_edit(model, hid: str, data: dict) -> bool:
    """Recheck the target and restore its state if saving is refused."""
    habit = next((h for h in model.habits if h["id"] == hid), None)
    if habit is None:
        return False
    before = habit.copy()
    if not model.update_habit(hid, data):
        return False
    if model.save():
        return True
    habit.clear()
    habit.update(before)
    return False


class _HabitCard(Card):
    """Warm-paper card."""
    toggled = Signal(str)
    edit_requested = Signal(str)
    postpone_clicked = Signal(str)
    skip_clicked = Signal(str)

    def __init__(self, habit: dict, active: bool, done: bool, parent=None) -> None:
        c = get_colors()
        # 底色随完成状态变（传**令牌名**，卡片自绘时现取 → 切主题自动跟随）；
        # hover 高亮交给 Card 的 hover_bg，不再写 QSS
        super().__init__("item", pad="spacing_none",
                         bg="bg_surface" if done else "bg_card",
                         hover_bg="accent_bg", parent=parent)
        self._hid = habit["id"]
        self._active = active
        self._done = done

        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumWidth(CARD_MIN_WIDTH)
        # ⚠ 原为 `setFixedHeight(CARD_HEIGHT)`：长标题/多标签会被硬裁掉（审查 U6）
        self.setMinimumHeight(CARD_MIN_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        # 识别钩子（不再是 QSS 选择器 —— 样式由 Card 自绘）：测试与验收脚本按它找习惯卡
        self.setObjectName("habitCard")

        # Determine habit type
        sched = habit.get("schedule", {})
        is_daily = sched.get("type") in ("daily", "interval")
        is_weekly = sched.get("type") == "weekly"

        # 文字色：完成态整体弱化
        if done:
            name_fg = c["fg_hint"]
            desc_fg = c["fg_disabled"]
        else:
            name_fg = c["fg_primary"]
            desc_fg = c["fg_secondary"]

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 10)
        layout.setSpacing(4)

        # Row 1: name + tag
        row1 = QHBoxLayout()
        row1.setSpacing(8)
        name_lbl = QLabel(habit.get("name", ""))
        name_lbl.setFont(font(SIZE_BODY))
        name_lbl.setWordWrap(True)                    # 长标题换行，不再被挤掉（U6）
        name_lbl.setToolTip(habit.get("name", ""))    # 超长时给完整内容（U6）
        name_lbl.setStyleSheet(
            f"font-weight: 600; color: {name_fg}; border: none; background: transparent;")
        row1.addWidget(name_lbl)
        row1.addStretch()

        # Tag logic
        tag_text, tag_bg, tag_fg = self._build_tag_style(
            habit, sched, done, active, is_daily, is_weekly, c)

        tag = QLabel(tag_text)
        tag.setStyleSheet(f"""
            color: {tag_fg}; font-size: {SIZE_TINY}px; font-weight: 500;
            padding: 2px 10px; border-radius: 4px;
            background-color: {tag_bg}; border: none;
        """)
        row1.addWidget(tag, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(row1)

        # Row 2: description
        desc = _build_description(habit, is_daily, is_weekly)
        desc_lbl = QLabel(desc)
        desc_lbl.setWordWrap(True)
        desc_lbl.setStyleSheet(
            f"color: {desc_fg}; font-size: {SIZE_CAPTION}px; border: none; background: transparent;")
        layout.addWidget(desc_lbl)
        layout.addStretch()

        # Row 3: buttons — only when active and not done
        if active and not done:
            layout.addLayout(self._build_action_row(c))

    def _build_tag_style(self, habit: dict, sched: dict, done: bool, active: bool,
                         is_daily: bool, is_weekly: bool,
                         c: dict) -> tuple[str, str, str]:
        """返回标签 (文本, 背景色, 前景色)。"""
        if done:
            return tr("task.status.completed"), c["green_tint"], c["green"]
        if not active:
            text = self._weekly_tag_text(sched) if is_weekly else _describe_schedule(sched)
            return text, "transparent", c["fg_hint"]
        if is_daily:
            streak = habit.get("streak", 0)
            if streak > 0:
                return tr("panel.habit.tag_streak", n=streak), c["green_tint"], c["green"]
            return tr("panel.habit.tag_not_checked_in"), c["red_tint"], c["red"]
        if is_weekly:
            return self._weekly_tag_text(sched), c["accent_bg"], c["accent"]
        return _describe_schedule(sched), c["accent_bg"], c["accent"]

    @staticmethod
    def _weekly_tag_text(sched: dict) -> str:
        """「每周一二三」形式的标签文本。"""
        # 脏数据（None / "2" / 9）会让 `dn[d - 1]` 抛 IndexError/TypeError，
        # 而这条路径在刷新列表时执行 → 整个习惯页白屏（2026-11-25 复盘 283）。
        raw = sched.get("days")
        if not isinstance(raw, (list, tuple, set)):
            raw = []
        days = sorted({d for d in raw if type(d) is int and 1 <= d <= 7})
        dn = [
            tr("panel.habit.day_mon"), tr("panel.habit.day_tue"),
            tr("panel.habit.day_wed"), tr("panel.habit.day_thu"),
            tr("panel.habit.day_fri"), tr("panel.habit.day_sat"),
            tr("panel.habit.day_sun"),
        ]
        return tr("panel.habit.weekly_prefix") + "".join(dn[d - 1] for d in days)

    def _build_action_row(self, c: dict) -> QHBoxLayout:
        """活跃且未完成时的「完成打卡 / 推迟 / 跳过」按钮行。"""
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        done_btn = RoundedButton(tr("panel.habit.btn_check_in"))
        done_btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {c['accent']}; color: {c['fg_on_fill']}; border: none;
                    border-radius: 8px; padding: 8px 12px; font-size: {SIZE_BODY_S}px; font-weight: 600;
                }}
                QPushButton:hover {{ background-color: {c['accent_hover']}; }}
                QPushButton:pressed {{ background-color: {c['accent_dim']}; }}
            """)
        done_btn.clicked.connect(lambda: self.toggled.emit(self._hid))
        btn_row.addWidget(done_btn)

        postpone_btn = RoundedButton(tr("panel.habit.btn_postpone"))
        postpone_btn.setStyleSheet(f"""
                QPushButton {{
                    background: transparent; color: {c['fg_secondary']};
                    border: 1px solid {c['border_strong']};
                    border-radius: 8px; padding: 8px 12px; font-size: {SIZE_BODY_S}px;
                }}
                QPushButton:hover {{ background: {c['bg_input']}; }}
                QPushButton:pressed {{ background: {c['accent_bg']}; }}
            """)
        postpone_btn.clicked.connect(
            lambda: self.postpone_clicked.emit(self._hid))
        btn_row.addWidget(postpone_btn)

        skip_btn = RoundedButton(tr("panel.habit.btn_skip"))
        skip_btn.setStyleSheet(f"""
                QPushButton {{
                    background: transparent; color: {c['fg_hint']}; border: none;
                    border-radius: 8px; padding: 8px 12px; font-size: {SIZE_BODY_S}px;
                }}
                QPushButton:hover {{ color: {c['fg_secondary']}; }}
                QPushButton:pressed {{ color: {c['fg_primary']}; }}
            """)
        skip_btn.clicked.connect(
            lambda: self.skip_clicked.emit(self._hid))
        btn_row.addWidget(skip_btn)
        btn_row.addStretch()
        return btn_row

    def mouseDoubleClickEvent(self, ev) -> None:
        if self._active and not self._done:
            self.toggled.emit(self._hid)

    def contextMenuEvent(self, ev) -> None:
        
        menu = new_menu(self)
        add_action(menu, tr("panel.habit.menu_edit"), lambda checked=False: self.edit_requested.emit(self._hid))
        show_at_cursor(menu)


def _describe_schedule(sched: dict) -> str:
    st = sched.get("type", "daily")
    if st == "weekly":
        # 复用 `_HabitCard._weekly_tag_text`：那份已经过滤脏值，别再复制一套
        # （两份实现漂移正是 283 的来源；同时把本函数的复杂度压回 C 以下）。
        return _HabitCard._weekly_tag_text(sched)
    elif st == "monthly":
        return tr("panel.habit.freq_monthly", n=sched.get('value', 4))
    elif st == "interval":
        val = sched.get("value", 1)
        return tr("panel.habit.freq_daily") if val == 1 else tr("panel.habit.freq_every_n_days", n=val)
    else:  # daily
        tpd = sched.get("times_per_day", 1)
        return tr("panel.habit.freq_daily") if tpd == 1 else tr("panel.habit.freq_daily_n", n=tpd)


def _build_description(habit: dict, is_daily: bool, is_weekly: bool) -> str:
    parts = []
    dur = habit.get("duration_minutes", 30)
    if dur:
        parts.append(tr("panel.habit.desc_duration", n=dur))
    ats = habit.get("attached_tasks", [])
    if ats:
        names = [at.get("name", "") for at in ats[:2]]
        parts.append(" · ".join(names))
    return "  ·  ".join(parts) if parts else ""

class HabitPanel(QWidget):
    habit_logged = Signal(str, bool)

    def __init__(self, dm: DataManager, parent=None) -> None:
        super().__init__(parent)
        self._dm = dm

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Toolbar
        bar = QWidget()
        bar.setObjectName("taskBar")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(16, 8, 16, 8)
        title = QLabel(tr("panel.habit.title"))
        title.setFont(font("pageTitle"))
        title.setStyleSheet("font-weight: 600; border: none;")
        bar_layout.addWidget(title)
        bar_layout.addStretch()

        refresh_btn = RoundedButton(tr("panel.habit.btn_refresh"))
        refresh_btn.setStyleSheet(self._btn_qss())
        refresh_btn.clicked.connect(self._refresh)
        bar_layout.addWidget(refresh_btn)
        layout.addWidget(bar)

        # Scrollable card grid
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self._grid = FlowGrid(CARD_MIN_WIDTH)
        self._grid.setSpacing(12)
        scroll.setWidget(self._grid)
        layout.addWidget(scroll, stretch=1)

        # Floating + button
        c = get_colors()
        self._fab = RoundedButton("+", self)
        self._fab.setAccessibleName(tr("habit.add"))
        self._fab.setToolTip(tr("habit.add"))
        self._fab.setFixedSize(FAB, FAB)
        self._fab.setStyleSheet(f"""
            QPushButton {{ background-color: {c['accent']}; color: {c['fg_on_fill']}; border: none;
                border-radius: {FAB // 2}px; font-size: {SIZE_FAB}px; font-weight: 600; }}
            QPushButton:hover {{ background-color: {c['accent_hover']}; }}
            QPushButton:pressed {{ background-color: {c['accent_dim']}; }}
        """)
        self._fab.clicked.connect(self._add_habit)
        self._fab.setCursor(Qt.CursorShape.PointingHandCursor)
        self._fab.raise_()

        self._refresh()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fab.move(self.width() - 64, self.height() - 64)

    def showEvent(self, ev) -> None:
        super().showEvent(ev)
        self._fab.raise_()

    def _btn_qss(self) -> str:
        c = get_colors()
        return f"""
            QPushButton {{ background-color: {c['btn_secondary_bg']}; color: {c['btn_secondary_fg']};
                border-radius: 8px; padding: 4px 12px; font-size: {SIZE_BODY_S}px; }}
            QPushButton:hover {{ background-color: {c['btn_secondary_hover']}; }}
        """

    def _clear_grid(self) -> None:
        for child in list(self._grid.children()):
            if isinstance(child, QWidget):
                child.hide()
                child.setParent(None)
                child.deleteLater()

    def _refresh(self) -> None:
        # 差量刷新（复盘 278）：按 habit 内容 + 今日状态的签名复用卡片，
        # 只增删/替换变化的卡片，滚动位置与未变化卡片的状态都不动。
        old_cards: dict[str, tuple[_HabitCard, str]] = getattr(self, "_cards", {})
        new_cards: dict[str, tuple[_HabitCard, str]] = {}
        for hid, habit, active, done, sig in _visible_habit_entries(self._dm):
            card, old_sig = old_cards.get(hid, (None, ""))
            if card is not None and old_sig == sig:
                new_cards[hid] = (card, sig)
                continue
            if card is not None:                       # 内容变了：只换这一张
                _drop_card(card)
            new_cards[hid] = (_make_habit_card(self, habit, active, done), sig)

        _drop_stale_cards(old_cards, new_cards)
        self._cards = new_cards
        # `raise_()` 会重排 children 顺序 → 按数据顺序摆好（FlowGrid 按 children 排布）
        for card, _sig in new_cards.values():
            card.raise_()

        if not new_cards:
            # 空态：今天没有要做的日常（习惯不在今天 / 都已打卡）—— 不给提示的话整页空白，
            # 用户会以为面板坏了（2026-10-16 全量验收发现）
            self._add_empty_hint()
        elif getattr(self, "_empty_hint", None) is not None:
            self._empty_hint.deleteLater()
            self._empty_hint = None
        self._grid._layout_children()
        self._grid.update()

    def _add_empty_hint(self) -> None:
        if getattr(self, "_empty_hint", None) is not None:
            return
        c = get_colors()
        hint = QLabel(tr("panel.habit.empty_today"))
        hint.setWordWrap(True)
        hint.setStyleSheet(
            f"color: {c['fg_hint']}; font-size: {SIZE_BODY_S}px; padding: 16px 4px;"
            f" background: transparent;")
        hint.setParent(self._grid)
        hint.show()
        self._empty_hint = hint

    def refresh_theme(self) -> None:
        # Rebuild grid and fab style according to new theme
        c = get_colors()
        try:
            self._fab.setStyleSheet(f"""
                QPushButton {{ background-color: {c['accent']}; color: {c['fg_on_fill']}; border: none;
                    border-radius: {FAB // 2}px; font-size: {FAB // 2}px; font-weight: 600; }}
                QPushButton:hover {{ background-color: {c['accent_hover']}; }}
            """)
        except Exception:
            logger.debug("HabitPanel.refresh_theme 中忽略异常", exc_info=True)
        # 卡片内联色已由全局 `remap_stylesheets()` 换成新主题色；只需重绘，
        # 不再重建整页（复盘 280：旧实现在这里调用 `_refresh()`）。
        try:
            for card in self._grid.findChildren(_HabitCard):
                card.update()
        except Exception:
            logger.debug("HabitPanel.refresh_theme 中忽略异常", exc_info=True)

    

    def _postpone_habit(self, hid: str) -> None:
        """Postpone habit to tomorrow."""
        from datetime import date, timedelta
        model = self._dm.habits
        habit = next((h for h in model.habits if h["id"] == hid), None)
        if habit is None:
            return
        before = habit.copy()
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        if not model.postpone(hid, tomorrow):
            return
        if not model.save():
            habit.clear()
            habit.update(before)
            QMessageBox.warning(self, tr("common.save_failed_title"),
                                tr("common.msg_save_failed"))
            return
        self._dm.data_changed.emit("habit")
        self._refresh()

    def _skip_habit(self, hid: str) -> None:
        """Skip today's habit."""
        self._dm.habits.cancel_today(hid)
        self._dm.habits.save()
        self._dm.data_changed.emit("habit")
        self._refresh()

    def _toggle_habit(self, hid: str) -> None:
        done = self._dm.habits.is_done_today(hid)
        attached = self._dm.habits.log(hid, not done)
        if not self._dm.habits.save():
            self._dm.habits.log(hid, done)          # 回滚内存，别让界面状态领先磁盘
            QMessageBox.warning(self, tr("common.save_failed_title"),
                                tr("common.msg_save_failed"))
            return
        for at in attached:
            self._dm.tasks.add(at)
        if attached and not self._dm.tasks.save():
            # 打卡已落盘，附加任务没写进去：提示一下，别让用户以为全成功（复盘 279）
            QMessageBox.warning(self, tr("common.save_failed_title"),
                                tr("common.msg_save_failed"))
            self._refresh()
            return
        self._dm.data_changed.emit("habit")
        self._refresh()

    def _add_habit(self) -> None:
        dialog = HabitDialog(self._dm, parent=self)
        if dialog.exec():
            data = dialog.result_data
            self._dm.habits.add_habit(data)
            for at in data.get("attached_tasks", []):
                existing_names = {t["name"] for t in self._dm.habits.attached_task_templates}
                if at["name"] not in existing_names:
                    self._dm.habits.add_template(dict(at))
            self._dm.habits.save()
            self._dm.data_changed.emit("habit")
            self._refresh()

    def _edit_habit(self, hid: str) -> None:
        habit = None
        for h in self._dm.habits.habits:
            if h["id"] == hid:
                habit = h
                break
        if not habit:
            return
        dialog = HabitDialog(self._dm, habit, parent=self)
        while dialog.exec():
            if not _save_habit_edit(self._dm.habits, hid, dialog.result_data):
                QMessageBox.warning(self, tr("common.save_failed_title"),
                                    tr("common.msg_save_failed"))
                continue
            self._dm.data_changed.emit("habit")
            self._refresh()
            return
