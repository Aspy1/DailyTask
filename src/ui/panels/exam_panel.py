"""Exam panel — card-style list with countdown highlights."""

import logging
from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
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
from src.ui.styles.cards import Card
from src.ui.styles.theme import (
    CIRCLE_BADGE,
    LAYOUT,
    SIZE_BODY_M,
    SIZE_BODY_S,
    SIZE_CAPTION,
    font,
    get_colors,
)
from src.ui.widgets.dialog_shell import action_row, cap_height, form_row, make_scrollable
from src.ui.widgets.menu import (
    add_action,
    new_menu,
    show_at,
)
from src.ui.widgets.rounded_button import RoundedButton
from src.ui.widgets.rounded_input import RoundedLineEdit

logger = logging.getLogger(__name__)


def _exam_sort_key(exam: dict) -> tuple[int, int]:
    """未来考试在前（按日期升序），过期考试在后（最近的过期在前），脏日期垫底。"""
    try:
        d = date.fromisoformat(exam.get("exam_date", ""))
    except (ValueError, TypeError):
        return 2, 0
    if d < date.today():
        return 1, -d.toordinal()
    return 0, d.toordinal()


def _exam_days_left(exam: dict) -> int:
    try:
        return (date.fromisoformat(exam.get("exam_date", "")) - date.today()).days
    except (ValueError, TypeError):
        logger.debug("考试日期无法解析", exc_info=True)
        return 999


def _exam_card_for(panel, exam: dict, days_left: int, cache: dict) -> tuple["_ExamCard", str]:
    """内容+剩余天数签名相同就复用；否则只重建这一张（复盘 269）。"""
    cid = exam["id"]
    card, old_sig = cache.get(cid, (None, ""))
    sig = f"{exam!r}|{days_left}"
    if card is not None and old_sig == sig:
        return card, sig
    if card is not None:
        panel._card_layout.removeWidget(card)
        card.setParent(None)
        card.deleteLater()
    card = _ExamCard(exam, days_left)
    card.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    # pos 是**卡片**局部坐标 → 必须拿卡片当锚点（拿面板会偏）
    card.customContextMenuRequested.connect(
        lambda pos, ex=exam, c=card: panel._context_menu(pos, ex, c))
    return card, sig


def _sync_empty(panel, needed: bool) -> None:
    """空态卡片单例：需要时建一次，有考试时删掉。"""
    current = getattr(panel, "_empty_widget", None)
    if needed and current is None:
        from src.ui.widgets.empty_state import empty_state

        current = empty_state(
            tr("panel.exam.empty_title"), tr("panel.exam.empty_body"),
            tr("panel.exam.btn_add"), lambda: panel._add_exam(), panel)
        panel._card_layout.insertWidget(0, current, alignment=Qt.AlignmentFlag.AlignHCenter)
        panel._empty_widget = current
    elif not needed and current is not None:
        panel._card_layout.removeWidget(current)
        current.setParent(None)
        current.deleteLater()
        panel._empty_widget = None


def _sync_exams(panel) -> None:
    """考试列表差量刷新：复用量未变化的卡片，只增删/替换变化项（复盘 269）。"""
    exams = sorted(panel._dm.exams.exams, key=_exam_sort_key)
    cache: dict[str, tuple[_ExamCard, str]] = getattr(panel, "_exam_cards", {})
    new = {e["id"]: _exam_card_for(panel, e, _exam_days_left(e), cache) for e in exams}
    for eid, (card, _sig) in cache.items():
        if eid not in new:
            panel._card_layout.removeWidget(card)
            card.setParent(None)
            card.deleteLater()
    for index, (card, _sig) in enumerate(new.values()):
        panel._card_layout.insertWidget(index, card)
    _sync_empty(panel, not new)
    panel._exam_cards = new


class _ExamCard(Card):
    """Card widget for one exam."""

    def __init__(self, exam: dict, days_left: int, parent=None) -> None:
        c = get_colors()
        # 底色按紧迫度取**令牌名**（不再拼派生色），hover 高亮交给 Card
        bg_key, accent_key = self._make_urgency_keys(days_left)
        accent_color = c[accent_key]
        super().__init__("item", pad="spacing_none", bg=bg_key,
                         hover_bg="accent_bg", parent=parent)
        self._exam = exam
        self._days_left = days_left

        self.setMinimumHeight(LAYOUT["card_min_height_xxl"])
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        # 识别钩子（不再是 QSS 选择器）：测试/调试按它找考试卡
        self.setObjectName("examCard")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(12)

        # Left: countdown badge
        self._badge = self._make_badge(days_left, c)
        layout.addWidget(self._badge)

        # Center: info
        info = QVBoxLayout()
        info.setSpacing(4)

        self._name_lbl = QLabel(exam.get("course_name", ""))
        self._name_lbl.setStyleSheet(f"color: {c['fg_primary'] if days_left >= 0 else c['fg_secondary']}; font-size: {SIZE_BODY_M}px; font-weight: 600; border: none; background: transparent;")
        info.addWidget(self._name_lbl)

        self._date_lbl = QLabel(f"📅 {exam.get('exam_date', '')}")
        self._date_lbl.setStyleSheet(f"color: {accent_color}; font-size: {SIZE_BODY_S}px; border: none; background: transparent;")
        info.addWidget(self._date_lbl)

        self._detail_lbl = self._make_detail_label(exam, c)
        if self._detail_lbl is not None:
            info.addWidget(self._detail_lbl)

        layout.addLayout(info, stretch=1)
        layout.addStretch()

    def refresh_theme(self) -> None:
        """只重设子标签颜色，不重建卡片（复盘 275）。

        换主题时整页重建会丢掉滚动位置与悬停状态，考试越多越慢；
        卡片底色本来就在 `paintEvent` 里现取令牌，这里只需把写死 QSS 的标签重刷。
        """
        c = get_colors()
        _, accent_key = self._make_urgency_keys(self._days_left)
        positive = self._days_left >= 0
        self._name_lbl.setStyleSheet(
            f"color: {c['fg_primary'] if positive else c['fg_secondary']};"
            f" font-size: {SIZE_BODY_M}px; font-weight: 600;"
            " border: none; background: transparent;")
        self._date_lbl.setStyleSheet(
            f"color: {c[accent_key]}; font-size: {SIZE_BODY_S}px;"
            " border: none; background: transparent;")
        if self._detail_lbl is not None:
            self._detail_lbl.setStyleSheet(
                f"color: {c['fg_hint']}; font-size: {SIZE_CAPTION}px;"
                " border: none; background: transparent;")
        self._badge.setStyleSheet(self._badge_qss(self._days_left, c))
        self.update()

    @staticmethod
    def _make_urgency_keys(days_left: int) -> tuple[str, str]:
        """按紧迫度返回 (卡片底色**令牌名**, 强调色**令牌名**)。

        ⚠ 返回**令牌名**而不是色值：卡片自绘时现取令牌 → 切主题自动跟随。
        此前这里是 `c["red"] + "12"`（拼派生色），既绕过令牌体系，
        又踩了"QColor 与 QSS 对 8 位 hex 理解不同"的坑。
        """
        if days_left < 0:
            # 已过 ≠ 禁用：fg_disabled 在浅色下只有 1.5:1，正文必须仍可读
            return "bg_surface", "fg_secondary"
        if days_left == 0:
            return "red_tint", "red"
        if days_left <= 7:
            return "red_tint_weak", "red"
        if days_left <= 15:
            # 用 `_weak` 档：0.03 < red_tint_weak 之上不能更浓，否则紧迫度梯度倒挂
            return "orange_tint_weak", "orange"
        return "card_bg", "accent"

    @staticmethod
    def _make_badge(days_left: int, c: dict) -> QLabel:
        """左侧倒计时徽章（**圆形**）。

        ⚠ 圆角必须取直径的**一半**：原来用 `radius_pill`（999），Qt 会把它画成
        **圆角方块**而不是圆（2026-10-18 用户看渲染图发现的）。
        """
        if days_left < 0:
            text = tr("panel.exam.badge_past")
        elif days_left == 0:
            text = tr("panel.exam.badge_today")
        else:
            text = tr("panel.exam.badge_days_left", days=days_left)

        badge = QLabel(text)
        badge.setFixedSize(CIRCLE_BADGE, CIRCLE_BADGE)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setStyleSheet(_ExamCard._badge_qss(days_left, c))
        return badge

    @staticmethod
    def _badge_qss(days_left: int, c: dict) -> str:
        """徽章样式（创建与换肤共用，避免两份颜色表）。"""
        if days_left < 0:
            fg, bg, weight = c["fg_hint"], c["bg_input"], 600
        elif days_left <= 7:
            fg, bg, weight = c["fg_on_fill"], c["red_fill"], 700
        elif days_left <= 15:
            fg, bg, weight = c["fg_on_fill"], c["orange_fill"], 700
        else:
            fg, bg, weight = c["fg_secondary"], c["bg_input"], 600
        return (f"color: {fg}; font-size: {SIZE_BODY_S}px; font-weight: {weight};"
                f" background: {bg}; border-radius: {CIRCLE_BADGE // 2}px;")

    @staticmethod
    def _make_detail_label(exam: dict, c: dict) -> QLabel | None:
        """范围 / 地点 / 备注 合并行（均无时返回 None）。"""
        extras = []
        if exam.get("scope"):
            extras.append(tr("panel.exam.detail_scope", scope=exam["scope"]))
        if exam.get("location"):
            extras.append(exam["location"])
        if exam.get("notes"):
            extras.append(exam["notes"])
        if not extras:
            return None
        detail = QLabel(" · ".join(extras))
        detail.setWordWrap(True)
        detail.setStyleSheet(f"color: {c['fg_hint']}; font-size: {SIZE_CAPTION}px; border: none; background: transparent;")
        return detail

    def contextMenuEvent(self, ev) -> None:
        # Handled by parent panel
        pass


class ExamPanel(QWidget):
    def __init__(self, dm: DataManager, parent=None) -> None:
        super().__init__(parent)
        self._dm = dm
        c = get_colors()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Toolbar
        bar = QWidget()
        bar.setObjectName("taskBar")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(16, 8, 16, 8)
        bl.setSpacing(8)

        title = QLabel(tr("panel.exam.title"))
        title.setFont(font("pageTitle"))
        title.setStyleSheet(f"color: {c['fg_primary']}; font-weight: 600; border: none;")
        bl.addWidget(title)
        bl.addStretch()

        add_btn = RoundedButton(tr("panel.exam.btn_add"))
        add_btn.setStyleSheet(f"""
            QPushButton {{ background-color: {c['accent']}; color: {c['fg_on_fill']}; border: none;
                border-radius: 8px; padding: 4px 14px; font-size: {SIZE_BODY_S}px; font-weight: 600; }}
            QPushButton:hover {{ background-color: {c['accent_hover']}; }}
        """)
        add_btn.clicked.connect(lambda: self._add_exam())
        bl.addWidget(add_btn)

        refresh_btn = RoundedButton(tr("panel.exam.btn_refresh"))
        refresh_btn.setStyleSheet(f"""
            QPushButton {{ background-color: {c['btn_secondary_bg']}; color: {c['btn_secondary_fg']};
                border-radius: 8px; padding: 4px 12px; font-size: {SIZE_BODY_S}px; }}
            QPushButton:hover {{ background-color: {c['btn_secondary_hover']}; }}
        """)
        refresh_btn.clicked.connect(self._refresh)
        bl.addWidget(refresh_btn)

        layout.addWidget(bar)

        # Scrollable card area
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self._card_container = QWidget()
        self._card_layout = QVBoxLayout(self._card_container)
        self._card_layout.setContentsMargins(16, 8, 16, 16)
        self._card_layout.setSpacing(8)
        self._card_layout.addStretch()
        scroll.setWidget(self._card_container)
        layout.addWidget(scroll, stretch=1)

        self._refresh()

    def _refresh(self) -> None:
        _sync_exams(self)

    def _add_exam(self, exam: dict | None = None) -> None:
        model = self._dm.exams
        eid = exam["id"] if exam else None
        dlg = ExamDialog(exam, self)
        if dlg.exec():
            if self._dm.exams is not model:
                return
            data = dlg.result_data
            if eid is not None:
                if not model.update_exam(eid, data):
                    return
            else:
                model.add_exam(data)
            if not model.save():
                # 保存被拒（磁盘被外部改过）：不能装作成功（同族 P1，复盘 270）
                QMessageBox.warning(self, tr("common.save_failed_title"),
                                    tr("common.msg_save_failed"))
                return
            self._dm.data_changed.emit("exam")
            self._refresh()

    def _context_menu(self, pos, exam: dict, anchor=None) -> None:
        menu = new_menu(self)
        add_action(menu, tr("panel.exam.menu_edit"), lambda checked=False: self._add_exam(exam))
        add_action(menu, tr("panel.exam.menu_delete"), lambda checked=False: self._delete_exam(exam["id"]))
        show_at(menu, anchor or self, pos)

    def _delete_exam(self, eid: str) -> None:
        model = self._dm.exams
        name = eid
        for e in model.exams:
            if e["id"] == eid:
                name = e.get("course_name", eid)
                break
        box = QMessageBox(QMessageBox.Icon.Question,
                          tr("panel.exam.msg_confirm_delete_title"),
                          tr("panel.exam.msg_confirm_delete", name=name),
                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                          self)
        # 默认按钮给 No：误按 Enter 不该删掉考试（数据破坏性操作，复盘 274）
        box.setDefaultButton(QMessageBox.StandardButton.No)
        if box.exec() != QMessageBox.StandardButton.Yes:
            return
        if self._dm.exams is not model:
            return
        before = list(model.exams)
        if not model.delete_exam(eid):
            return
        if not model.save():
            model.data["exams"] = before      # 回滚：内存与磁盘保持一致
            QMessageBox.warning(self, tr("common.save_failed_title"),
                                tr("common.msg_save_failed"))
            return
        self._dm.data_changed.emit("exam")
        self._refresh()

    def refresh_theme(self) -> None:
        # 有考试卡就原地换色（复盘 275）；空状态/无卡时才整页重建
        cards = [self._card_layout.itemAt(i).widget()
                 for i in range(self._card_layout.count())]
        cards = [w for w in cards if isinstance(w, _ExamCard)]
        if not cards:
            self._refresh()
            return
        for card in cards:
            card.refresh_theme()


class ExamDialog(QDialog):
    def __init__(self, exam: dict | None = None, parent=None) -> None:
        super().__init__(parent)
        c = get_colors()
        editing = exam is not None
        self.setWindowTitle(tr("panel.exam.dialog_title_edit") if editing
                            else tr("panel.exam.dialog_title_add"))
        self.setMinimumWidth(LAYOUT["dialog_width_lg"])
        self.setStyleSheet(f"""
            QDialog {{ background-color: {c['bg_card']}; color: {c['fg_primary']}; }}
            QLabel {{ color: {c['fg_primary']}; background: transparent; border: none; }}
            QLineEdit {{
                background-color: {c['bg_input']}; color: {c['fg_primary']};
                border: 1px solid {c['border']}; padding: 6px 10px; font-size: {SIZE_BODY_S}px;
                border-radius: 6px;
            }}
        """)

        outer = QVBoxLayout(self)
        outer.setSpacing(12)
        outer.setContentsMargins(24, 20, 24, 16)
        # 内容可滚动 + 限高（审查 U9）；⚠ 按钮行挂在 `outer` 上，不跟着内容滚
        layout = make_scrollable(outer)
        self._course = RoundedLineEdit(exam.get("course_name", "") if exam else "")
        self._course.setPlaceholderText(tr("panel.exam.placeholder_course"))
        self._date = RoundedLineEdit(exam.get("exam_date", "") if exam else "")
        self._date.setPlaceholderText("YYYY-MM-DD")
        self._scope = RoundedLineEdit(exam.get("scope", "") if exam else "")
        self._scope.setPlaceholderText(tr("panel.exam.placeholder_scope"))
        self._location = RoundedLineEdit(exam.get("location", "") if exam else "")
        self._location.setPlaceholderText(tr("panel.exam.placeholder_location"))
        self._notes = RoundedLineEdit(exam.get("notes", "") if exam else "")
        self._notes.setPlaceholderText(tr("panel.exam.placeholder_notes"))

        for label_key, field in (("panel.exam.label_course", self._course),
                                 ("panel.exam.label_date", self._date),
                                 ("panel.exam.label_scope", self._scope),
                                 ("panel.exam.label_location", self._location),
                                 ("panel.exam.label_notes", self._notes)):
            layout.addWidget(form_row(tr(label_key), field))

        outer.addWidget(action_row(tr("widget.dialog.btn_confirm"), self._ok,
                                   on_cancel=self.reject))
        cap_height(self)

    def _ok(self) -> None:
        if not self._course.text().strip():
            QMessageBox.warning(self, tr("panel.exam.msg_title_error"),
                                tr("panel.exam.msg_need_course"))
            return
        date_text = self._date.text().strip()
        if not date_text:
            QMessageBox.warning(self, tr("panel.exam.msg_title_error"),
                                tr("panel.exam.msg_need_date"))
            return
        try:
            exam_date = date.fromisoformat(date_text)
        except ValueError:
            # 以前随便写什么都存：倒计时算不出来就显示 999 天（静默错数据）
            QMessageBox.warning(self, tr("panel.exam.msg_title_error"),
                                tr("panel.exam.msg_bad_date"))
            return
        self.result_data = {
            "course_name": self._course.text().strip(),
            "exam_date": exam_date.isoformat(),
            "scope": self._scope.text().strip(),
            "location": self._location.text().strip(),
            "notes": self._notes.text().strip(),
        }
        self.accept()
