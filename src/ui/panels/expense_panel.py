"""Expense tracking panel — add, filter, summarize."""

import logging
from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src.i18n.loader import tr
from src.services.data_manager import DataManager
from src.services.finance import summary as finance_summary
from src.ui.panels.expense_cards import ForecastCard, summary_card
from src.ui.styles.theme import (
    LAYOUT,
    RADIUS,
    SIZE_BODY_S,
    combo_qss,
    font,
    get_colors,
    input_qss,
    is_accent_button,
)
from src.ui.widgets.flow_grid import FlowGrid
from src.ui.widgets.menu import (
    add_action,
    add_separator,
    new_menu,
    show_below,
)
from src.ui.widgets.rounded_button import RoundedButton

logger = logging.getLogger(__name__)


def _row_values(record: dict, cat_names: dict[str, str]) -> tuple[str, str, str, str]:
    """一条记录 → 表格四列文本（分类查字典，不再逐行线性扫 categories，复盘 287）。"""
    cat_id = record.get("category", "other")
    amount = record.get("amount", 0)
    return (record.get("date", "")[:10], cat_names.get(cat_id, cat_id),
            f"¥{amount:.2f}", record.get("note", ""))


def _sync_table(table, rows: list[tuple[str, str, str, str]], cache: list[tuple]) -> None:
    """把表格同步到 `rows`：行数一致且内容相同的行整行跳过（复盘 287）。"""
    if rows == cache:
        return
    table.setRowCount(len(rows))
    for i, values in enumerate(rows):
        if i < len(cache) and values == cache[i]:
            continue
        _write_row(table, i, values)


def _write_row(table, i: int, values: tuple[str, str, str, str]) -> None:
    """写一行；已有 item 复用，只改变化的文本（保住选中/滚动与 item 身份）。"""
    aligns = (Qt.AlignmentFlag.AlignCenter, Qt.AlignmentFlag.AlignCenter,
              Qt.AlignmentFlag.AlignCenter,
              Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
    for col, (text, align) in enumerate(zip(values, aligns, strict=True)):
        item = table.item(i, col)
        if item is None:
            item = QTableWidgetItem()
            item.setTextAlignment(align)
            table.setItem(i, col, item)
        if item.text() != text:
            item.setText(text)


class ExpensePanel(QWidget):
    def __init__(self, dm: DataManager, parent=None) -> None:
        super().__init__(parent)
        self._dm = dm
        self._filter_category: str = ""
        self._filter_start: str = ""
        self._filter_end: str = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ── Toolbar ──────────────────────────────────────────
        bar = QWidget()
        bar.setObjectName("taskBar")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(16, 8, 16, 8)
        bar_layout.setSpacing(8)

        title = QLabel(tr("panel.expense.title"))
        title.setFont(font("pageTitle"))
        title.setStyleSheet("font-weight: 600; border: none;")
        bar_layout.addWidget(title)
        bar_layout.addStretch()

        filter_buttons = [
            (tr("panel.expense.filter_category"), self._show_cat_filter),
            (tr("panel.expense.filter_time"), self._show_time_filter),
        ]
        for text, slot in filter_buttons:
            btn = RoundedButton(text)
            btn.setStyleSheet(self._btn_qss())
            btn.clicked.connect(slot)
            bar_layout.addWidget(btn)
            if "分类" in text:
                self._cat_btn = btn
            else:
                self._time_btn = btn

        refresh_btn = RoundedButton(tr("panel.expense.btn_refresh"))
        refresh_btn.setStyleSheet(self._btn_qss())
        refresh_btn.clicked.connect(self._refresh)
        bar_layout.addWidget(refresh_btn)
        layout.addWidget(bar)

        layout.addWidget(self._build_summary_row())

        # ── Add / savings rows（拆到 expense_inputs.py，控制类行数 Q-A1）──
        from src.ui.panels.expense_inputs import build_add_row, build_savings_row

        self._add_row, self._amount_input, self._cat_combo, self._note_input = (
            build_add_row(self._dm.expenses.categories, self._input_qss(),
                          self._combo_qss(), self._band_qss(), self._sub_label_qss(),
                          self._add_expense))
        layout.addWidget(self._add_row)
        self._sav_row, self._sav_amount, self._sav_note = build_savings_row(
            self._input_qss(), self._sub_band_qss(), self._sub_label_qss(),
            self._add_saving)
        layout.addWidget(self._sav_row)

        # ── Table ────────────────────────────────────────────
        self._table = QTableWidget(0, 4)
        self._table.setObjectName("taskTable")
        self._table.setHorizontalHeaderLabels([
            tr("panel.expense.col_date"),
            tr("expense.category"),
            tr("expense.amount"),
            tr("expense.note"),
        ])
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self._table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self._table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self._table.setColumnWidth(0, 100)
        self._table.setColumnWidth(1, 80)
        self._table.setColumnWidth(2, 80)
        self._table.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
        self._table.verticalHeader().setVisible(False)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setShowGrid(False)
        self._table.setAlternatingRowColors(True)
        self._table.horizontalHeader().setSectionsClickable(False)
        layout.addWidget(self._table, stretch=1)

        # ── Footer ───────────────────────────────────────────
        footer = QWidget()
        footer.setObjectName("taskFooter")
        footer.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(16, 4, 16, 4)
        self._total_label = QLabel()
        self._total_label.setObjectName("taskCount")
        fl.addWidget(self._total_label)
        layout.addWidget(footer)

        self._refresh()

    # ── helpers ────────────────────────────────────────────

    def _btn_qss(self) -> str:
        c = get_colors()
        return f"""
            QPushButton {{ background-color: {c['btn_secondary_bg']}; color: {c['btn_secondary_fg']};
                border-radius: 8px; padding: 4px 12px; font-size: {SIZE_BODY_S}px; }}
            QPushButton:hover {{ background-color: {c['btn_secondary_hover']}; color: {c['btn_secondary_hover_fg']}; }}
        """

    def _input_qss(self) -> str:
        """委托 theme 的统一样式（Q-H18）。"""
        return input_qss()

    def _combo_qss(self) -> str:
        """委托 theme 的统一样式（Q-H18）。"""
        return combo_qss()

    @staticmethod
    def _sub_band_qss() -> str:
        """次级行（存钱）：透明底 + 顶部细线，视觉上从属于上面的支出行。"""
        c = get_colors()
        return (f"background: transparent;"
                f" border-top: 1px solid {c['divider']};")

    @staticmethod
    def _sub_label_qss() -> str:
        """次级行标签：13px/600 次要色，固定宽度与输入框对齐。"""
        c = get_colors()
        return (f"color: {c['fg_secondary']}; font-size: {SIZE_BODY_S}px;"
                f" font-weight: 600; background: transparent;")

    @staticmethod
    def _band_qss() -> str:
        """输入带（金额行/存钱行）底色。"""
        return (f"background-color: {get_colors()['card_bg']};"
                f" border-radius: {RADIUS['radius_md']}px;")

    @staticmethod
    def _card_qss() -> str:
        """汇总卡片底色。"""
        return (f"background-color: {get_colors()['card_bg']};"
                f" border-radius: {RADIUS['radius_md']}px;")

    def _build_summary_row(self) -> QWidget:
        """四张汇总卡 + 「预计本月支出」（A4：数值由 `services/finance` 算）。

        ⚠ 用 `FlowGrid` 而不是 `QHBoxLayout`：窄窗口 + 展开 AI 时（约 725px 内容宽）
        5 张卡放不下，横排会把「预计本月支出」挤到裁切（2026-11-01 截图实测）。
        """
        self._sum_month = summary_card("month", tr("panel.expense.sum_month"))
        self._sum_today = summary_card("today", tr("panel.expense.sum_today"))
        self._sum_budget = summary_card("budget", tr("panel.expense.sum_budget"))
        self._sum_saved = summary_card("saved", tr("panel.expense.sum_saved"))
        self._sum_labels: dict[str, QLabel] = {}
        for key, card in {"month": self._sum_month, "today": self._sum_today,
                          "budget": self._sum_budget, "saved": self._sum_saved}.items():
            label = card.findChild(QLabel, f"sum_{key}")
            if label is None:
                raise RuntimeError(f"Missing expense summary label: sum_{key}")
            self._sum_labels[key] = label
        self._forecast = ForecastCard()
        grid = FlowGrid(uniform=False)
        grid.setSpacing(12)
        for widget, min_width in (
            (self._sum_month, LAYOUT["stat_card_min_width"]),
            (self._sum_today, LAYOUT["stat_card_min_width"]),
            (self._sum_budget, LAYOUT["stat_card_min_width"]),
            (self._sum_saved, LAYOUT["stat_card_min_width"]),
            (self._forecast, LAYOUT["forecast_card_min_width"]),
        ):
            widget.setParent(grid)
            widget.setMinimumWidth(min_width)
            widget.show()
        grid._layout_children()
        return grid

    def _find_sum_label(self, key: str) -> QLabel:
        return self._sum_labels[key]

    # ── data ───────────────────────────────────────────────

    def _get_filtered(self) -> list[dict]:
        # ⚠ 先复制：没有筛选条件时 records **就是模型里的那个 list**，
        # 直接 sort 会把模型顺序改掉（复盘 286 实测的副作用）。
        records = list(self._dm.expenses.records)
        if self._filter_category:
            records = [r for r in records if r.get("category") == self._filter_category]
        if self._filter_start:
            records = [r for r in records if r.get("date", "") >= self._filter_start]
        if self._filter_end:
            records = [r for r in records if r.get("date", "") <= self._filter_end]
        records.sort(key=lambda r: r.get("date", ""), reverse=True)
        return records

    def _refresh(self) -> None:
        records = self._get_filtered()
        cat_names = {cat["id"]: cat["name"] for cat in self._dm.expenses.categories}
        rows: list[tuple[str, str, str, str]] = []
        total = 0.0
        for record in records:
            total += record.get("amount", 0)
            rows.append(_row_values(record, cat_names))

        # 差量：行没变就不动表格（复盘 287：旧实现每次都清空重建全部行）
        _sync_table(self._table, rows, getattr(self, "_row_cache", []))
        self._row_cache = rows

        # Summary cards
        month_total = self._dm.expenses.month_total()
        today_total = self._dm.expenses.today_total()
        budget = self._dm.expenses.budget.get("monthly", 0)
        remaining = budget - month_total
        today_saved = self._dm.daily_logs.today_savings_total()

        self._find_sum_label("month").setText(f"¥{month_total:.2f}")
        self._find_sum_label("today").setText(f"¥{today_total:.2f}")
        self._find_sum_label("budget").setText(f"¥{remaining:.2f}")
        self._find_sum_label("saved").setText(f"¥{today_saved:.2f}")
        self._forecast.update_summary(finance_summary(
            self._dm.expenses.records, self._dm.expenses.finance))

        # Footer: filtered total
        cat_info = f" ({self._filter_category})" if self._filter_category else ""
        date_info = ""
        if self._filter_start or self._filter_end:
            date_info = f" {self._filter_start or '...'} ~ {self._filter_end or '...'}"
        self._total_label.setText(tr("panel.expense.footer_summary", n=len(records), cat=cat_info,
                                     date=date_info, total=f"{total:.2f}"))

    def _add_expense(self) -> None:
        text = self._amount_input.text().strip()
        if not text:
            return
        try:
            amount = float(text)
        except ValueError:
            QMessageBox.warning(self, tr("panel.expense.error_title"), tr("panel.expense.msg_invalid_amount"))
            return
        if amount <= 0:
            # 负金额 / 0 会让"本月支出"倒着走；CLI 已校验，界面也必须一致
            QMessageBox.warning(self, tr("panel.expense.error_title"), tr("panel.expense.msg_invalid_amount"))
            return
        category = self._cat_combo.currentData()
        note = self._note_input.text().strip()
        self._dm.expenses.add({"amount": amount, "category": category, "note": note})
        if not self._dm.expenses.save():
            QMessageBox.warning(self, tr("common.save_failed_title"),
                                tr("common.msg_save_failed"))
            return                      # 不清输入框：用户可以直接重试
        self._amount_input.clear()
        self._note_input.clear()
        self._dm.data_changed.emit("expense")   # 先发事件，再兜底刷新（复盘 288）
        self._refresh()

    def _add_saving(self) -> None:
        text = self._sav_amount.text().strip()
        if not text:
            return
        try:
            amount = float(text)
        except ValueError:
            QMessageBox.warning(self, tr("panel.expense.error_title"), tr("panel.expense.msg_invalid_amount"))
            return
        if amount <= 0:
            QMessageBox.warning(self, tr("panel.expense.error_title"), tr("panel.expense.msg_invalid_amount"))
            return
        note = self._sav_note.text().strip()
        self._dm.daily_logs.add_saving(amount, note)
        self._dm.daily_logs.save()
        self._sav_amount.clear()
        self._sav_note.clear()
        self._refresh()
        self._dm.data_changed.emit("saving")

    def _show_cat_filter(self) -> None:
        menu = new_menu(self)
        add_action(menu, tr("panel.expense.filter_all_categories"),
                   lambda checked=False: self._apply_cat_filter(""))
        add_separator(menu)
        for cat in self._dm.expenses.categories:
            add_action(menu, cat["name"],
                       lambda checked=False, cid=cat["id"]: self._apply_cat_filter(cid))
        show_below(menu, self._cat_btn)

    def _apply_cat_filter(self, cat_id: str) -> None:
        self._filter_category = cat_id
        if cat_id:
            self._cat_btn.setText(tr("panel.expense.filter_category_active", cat=cat_id))
        else:
            self._cat_btn.setText(tr("panel.expense.filter_category"))
        self._refresh()

    def _show_time_filter(self) -> None:
        menu = new_menu(self)
        add_action(menu, tr("panel.expense.filter_all_time"), lambda checked=False: self._apply_time_filter("", ""))
        add_separator(menu)
        presets = [
            (tr("panel.expense.preset_today"), "today", "today"),
            (tr("panel.expense.preset_week"), "week", "week"),
            (tr("panel.expense.preset_month"), "month", "month"),
        ]
        for label, start, end in presets:
            add_action(menu, label,
                       lambda checked=False, s=start, e=end: self._apply_time_preset(s, e))
        show_below(menu, self._time_btn)

    def _apply_time_preset(self, start: str, end: str) -> None:
        today = date.today()
        if start == "today":
            self._filter_start = self._filter_end = today.isoformat()
        elif start == "week":
            weekday = today.weekday()
            self._filter_start = (today - date.resolution * weekday).isoformat()
            self._filter_end = today.isoformat()
        elif start == "month":
            self._filter_start = today.replace(day=1).isoformat()
            self._filter_end = today.isoformat()
        self._time_btn.setText(tr("panel.expense.filter_time_active"))
        self._refresh()

    def _apply_time_filter(self, start: str, end: str) -> None:
        self._filter_start = start
        self._filter_end = end
        if start or end:
            self._time_btn.setText(tr("panel.expense.filter_time_active"))
        else:
            self._time_btn.setText(tr("panel.expense.filter_time"))
        self._refresh()

    def _restyle_chrome(self) -> None:
        """重刷 __init__ 里写死颜色的静态骨架（汇总卡片 + 两条输入带）。"""
        for card in (self._sum_month, self._sum_today, self._sum_budget,
                     self._sum_saved):
            card.setStyleSheet(self._card_qss())
        self._forecast.refresh_theme()
        self._add_row.setStyleSheet(self._band_qss())
        self._sav_row.setStyleSheet(self._sub_band_qss())

    def refresh_theme(self) -> None:
        self._restyle_chrome()
        c = get_colors()
        # Update button styles
        btn_qss = self._btn_qss()
        for btn in self.findChildren(QPushButton):
            try:
                # 主按钮按**属性**判断（不看文案）：文案会随措辞/i18n 变，
                # 用文案判断会让高亮静默失效，或把次级按钮（如"记一笔"）误翻成强调色
                if is_accent_button(btn):
                    btn.setStyleSheet(f"QPushButton {{ background-color: {c['accent']}; color: {c['fg_on_fill']}; border: none; border-radius: 8px; padding:5px 12px; font-weight:600; }}")
                else:
                    btn.setStyleSheet(btn_qss)
            except Exception:
                logger.debug("ExpensePanel.refresh_theme 中忽略异常", exc_info=True)

        # Update inputs
        try:
            for le in self.findChildren(QLineEdit):
                le.setStyleSheet(self._input_qss())
            for cb in self.findChildren(QComboBox):
                cb.setStyleSheet(self._combo_qss())
        except Exception:
            logger.debug("ExpensePanel.refresh_theme 中忽略异常", exc_info=True)

        # 表格/汇总数字与数据无关，换肤只需重绘（内联色由全局 remap 覆盖）；
        # 旧实现调 `_refresh()` 重建全表行（复盘 290）。
        self._table.viewport().update()
