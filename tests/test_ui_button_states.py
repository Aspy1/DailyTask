# ruff: noqa: B905, PLR0915, RUF005, RUF007, S314
"""UI 审查 U1 / U4 的回归守卫（`dev-logs/2026-10-18-UI审查整改第一批.md`）。

- **U1**：自绘按钮的伪状态必须从**选择器**里读。原来正则把选择器丢掉，于是每个块都落进
  `normal`、后写的覆盖先写的 —— 主按钮最后显示的是 disabled 灰、次级按钮长期用 pressed 色。
- **U4**：不能拿"拼 8 位十六进制"当加透明度用。Qt 的 QSS 把 8 位十六进制当
  **AARRGGBB**，`#B93B3B18` 会被解释成透明橄榄色，而不是浅红。
"""

from collections.abc import Iterator

import pytest

from src.ui.styles.theme import qcolor, rgba
from src.ui.widgets.rounded_button import _extract, _state_of


@pytest.fixture(autouse=True)
def _drop_widgets_created_here(qapp) -> Iterator[None]:
    """本文件会造不少顶层控件；测完按**安全顺序**清掉。

    ⚠ conftest 明确警告过：**不能**对所有顶层控件统一 `deleteLater()` / `close()`
    （会双重释放）。这里只处理**本测试新造**的：先让测试函数返回（它的局部引用随之释放），
    再 `deleteLater()` + 跑一次事件循环 —— 这正是 conftest 说的安全姿势。

    为什么必须做：不清理的话解释器退出时 Qt 会**乱序**销毁它们 —— 2026-10-18 本地实测
    连跑三次就有一次 SIGSEGV（CI 的 3.12 job 因此偶发"530 passed 但退出码 1"）。
    """
    from PySide6.QtWidgets import QApplication

    before = set(QApplication.topLevelWidgets())
    yield
    for widget in QApplication.topLevelWidgets():
        if widget not in before:
            widget.deleteLater()
    QApplication.processEvents()

QSS = ("QPushButton { background: #111111; border: 1px solid #222222; border-radius: 8px; }"
       "QPushButton:hover { background: #333333; }"
       "QPushButton:pressed { background: #444444; }"
       "QPushButton:disabled { background: #555555; }")


def test_pseudo_states_are_parsed_from_the_selector() -> None:
    """⚠ U1 回归：四个状态各归各位，不再互相覆盖。"""
    colors, border, radius = _extract(QSS)

    assert colors["normal"] == qcolor("#111111")
    assert colors["hover"] == qcolor("#333333")
    assert colors["pressed"] == qcolor("#444444")
    assert colors["disabled"] == qcolor("#555555")
    assert border == qcolor("#222222")
    assert radius == 8


def test_state_priority_prefers_disabled_over_hover() -> None:
    """同时带多个伪状态时按优先级取（`:hover:disabled` 是禁用态）。"""
    assert _state_of("QPushButton:hover:disabled") == "disabled"
    assert _state_of("QPushButton:pressed:hover") == "pressed"
    assert _state_of("QPushButton:checked") == "checked"
    assert _state_of("QPushButton") == "normal"


def test_rgba_helper_is_not_hex_alpha_concatenation() -> None:
    """⚠ U4 回归：用 `rgba()`，不要拼 `{color}18`。"""
    out = rgba("#B93B3B", 0.1)
    assert out == "rgba(185, 59, 59, 0.100)"
    assert "#B93B3B18" not in out


def test_rgba_clamps_alpha() -> None:
    assert rgba("#000000", 5) == "rgba(0, 0, 0, 1.000)"
    assert rgba("#000000", -1) == "rgba(0, 0, 0, 0.000)"


def _luminance(color: str) -> float:
    """相对亮度（WCAG）—— 只看 `#RRGGBB`。"""
    r, g, b = (int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))

    def _lin(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def _contrast(fg: str, bg: str) -> float:
    a, b = _luminance(fg), _luminance(bg)
    lo, hi = min(a, b), max(a, b)
    return (hi + 0.05) / (lo + 0.05)


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_code_block_pair_has_enough_contrast(mode) -> None:
    """⚠ U8 回归：`code_bg` 是深色，文字必须配 `code_fg`。

    原来浅色主题的代码块继承正文色（深字 + 深底）→ 实测只有 1.32:1。
    """
    from src.ui.styles.theme import TOKENS

    pair = TOKENS[mode]
    ratio = _contrast(pair["code_fg"], pair["code_bg"])
    assert ratio >= 4.5, f"{mode}: code_fg/code_bg 只有 {ratio:.2f}:1"


def test_markdown_escapes_user_html() -> None:
    """⚠ U3 的一半：用户正文里的 `<b>` 不能被当成标签渲染。"""
    from src.ui.components.ai_panel import _md_to_html

    rendered = _md_to_html("<b>不是标签</b>")
    assert "&lt;b&gt;不是标签&lt;/b&gt;" in rendered
    assert "<b>" not in rendered
    assert "</b>" not in rendered
    assert "<b>粗</b>" in _md_to_html("**粗**")


class TestInventoryThresholds:
    """库存阈值的纯模型回归，与 UI 控件测试隔离。"""

    @pytest.fixture(autouse=True)
    def _drop_widgets_created_here(self) -> None:
        """覆盖模块 UI 清理夹具：模型用例不造控件，也不应隐式创建 qapp。"""

    @pytest.mark.parametrize("reverse_instances", [False, True], ids=["forward", "reversed"])
    @pytest.mark.parametrize(
        ("quantity", "min_quantity", "part_quantity", "expected"),
        [
            pytest.param(16, 1, 4, "充足", id="all-healthy"),
            pytest.param(16, 1, 2, "不足", id="part-at-threshold"),
            pytest.param(16, 1, 0, "需购", id="empty-part"),
            pytest.param(1, 2, 4, "不足", id="low-total-healthy-parts"),
            pytest.param(0, 1, 4, "需购", id="empty-total-healthy-parts"),
            pytest.param(1, 2, 0, "需购", id="empty-part-beats-low-total"),
            pytest.param(0, 1, 2, "需购", id="empty-total-beats-low-part"),
        ],
    )
    def test_instance_thresholds_use_or_semantics(
        self, reverse_instances: bool, quantity: int, min_quantity: int,
        part_quantity: int, expected: str,
    ) -> None:
        """任意位置的分件到下限即告急；整条与分件冲突时取更严重的状态。

        保留分件恰等于 2 的边界，并交换顺序，防止只检查最后一个分件。
        整条数量故意独立给定，确保充足分件不能掩盖整条告急，反之亦然。
        """
        from src.models.inventory import InventoryModel

        instances = [{"tags": ["0.5"], "quantity": 12, "min_doses": 2},
                     {"tags": ["0.4"], "quantity": part_quantity, "min_doses": 2}]
        if reverse_instances:
            instances.reverse()
        item = {"id": "i_001", "name": "笔芯", "quantity": quantity,
                "min_quantity": min_quantity, "instances": instances}
        assert InventoryModel.derive_status(item) == expected

    @pytest.mark.parametrize(
        "instance_quantities",
        [
            pytest.param(None, id="instances-absent"),
            pytest.param((), id="instances-empty"),
            pytest.param((None, None), id="quantities-absent"),
            pytest.param((None, 4), id="missing-before-healthy"),
            pytest.param((4, None), id="healthy-before-missing"),
        ],
    )
    @pytest.mark.parametrize(
        ("quantity", "min_quantity", "min_doses", "expected"),
        [
            pytest.param(2, 1, None, "充足", id="above-unit-threshold"),
            pytest.param(1, 1, None, "充足", id="at-unit-threshold"),
            pytest.param(1, 2, None, "不足", id="below-unit-threshold"),
            pytest.param(0, 1, None, "需购", id="empty-total"),
            pytest.param(1, 1, 1, "不足", id="at-dose-threshold"),
            pytest.param(2, 1, 1, "充足", id="above-dose-threshold"),
        ],
    )
    def test_instance_without_quantity_follows_the_item(
        self, instance_quantities: tuple[int | None, ...] | None,
        quantity: int, min_quantity: int, min_doses: int | None, expected: str,
    ) -> None:
        """缺数量、缺 instances 和混合健康分件都不能改变整条状态。

        单位级下限是严格小于；片级下限则包含相等，分别守住两种边界。
        """
        from src.models.inventory import InventoryModel

        item = {"id": "i_001", "name": "充电线", "quantity": quantity,
                "min_quantity": min_quantity}
        if min_doses is not None:
            item["min_doses"] = min_doses
        if instance_quantities is not None:
            item["instances"] = [
                {"tags": [tag], **({"quantity": count} if count is not None else {})}
                for tag, count in zip(("Type-C", "Lightning"), instance_quantities)
            ]
        assert InventoryModel.derive_status(item) == expected

    @pytest.mark.parametrize("reverse_instances", [False, True], ids=["forward", "reversed"])
    @pytest.mark.parametrize(
        ("quantity", "min_quantity"),
        [
            pytest.param(2, 1, id="above-unit-threshold"),
            pytest.param(1, 1, id="at-unit-threshold"),
            pytest.param(1, 2, id="below-unit-threshold"),
            pytest.param(0, 1, id="empty-total"),
        ],
    )
    def test_instance_explicit_zero_is_not_missing_quantity(
        self, reverse_instances: bool, quantity: int, min_quantity: int,
    ) -> None:
        """显式零与缺数量不同；即使整条充足或恰达下限，也必须需购。"""
        from src.models.inventory import InventoryModel

        instances = [{"tags": ["Type-C"]}, {"tags": ["Lightning"], "quantity": 0}]
        if reverse_instances:
            instances.reverse()
        item = {"id": "i_001", "name": "充电线", "quantity": quantity,
                "min_quantity": min_quantity, "instances": instances}
        assert InventoryModel.derive_status(item) == "需购"

    def test_instance_remainder_does_not_leak_from_the_item(self) -> None:
        """⚠ 单件算状态时不能被整条的 `remaining_doses` 串味。"""
        from src.models.inventory import InventoryModel

        item = {"id": "i_001", "name": "笔芯", "quantity": 1, "remaining_doses": 99,
                "instances": [{"tags": ["0.5"], "quantity": 1, "min_doses": 2}]}
        assert InventoryModel.derive_status(item) == "不足", "按单件自己的 1 算，不是整条的 99"


def test_control_specs_live_in_tokens() -> None:
    """⚠ 审查 §3：控件规格（高度 / 尺寸）要在 **tokens** 里，不是散在代码里。

    原来 `FIELD_H = 34` / `BTN_H_SM = 30` 是硬编码在 `theme.py` 的。
    """
    from src.ui.styles.theme import CONTROLS, FIELD_H

    assert CONTROLS, "tokens 里要有 controls 段"
    assert FIELD_H == CONTROLS["field_height"] == 34
    for key in ("button_height_sm", "button_width_sm", "toggle_width", "toggle_height", "fab"):
        assert key in CONTROLS, f"controls 缺 {key}"


def test_text_roles_group_size_and_weight() -> None:
    """⚠ 审查 §3：文字角色把 size + weight **成组**，调用点不再各挑一套。

    原来每个页面自己写 `font(SIZE_X, 600)`，字号和字重是两处独立的决定 —— 迟早漂。
    现在 `font()` 既收像素也收角色名（这样调用点只改一行、不用改导入）。
    """
    from src.ui.styles.theme import SIZE_BODY, SIZE_SUBTITLE, TEXT_ROLES, font

    assert TEXT_ROLES, "tokens 里要有 text_roles"
    assert font("pageTitle").pixelSize() == SIZE_SUBTITLE
    assert font("body").pixelSize() == SIZE_BODY
    assert font("pageTitle").weight() > font("body").weight(), "标题该更粗"
    assert font("不存在的角色").pixelSize() == SIZE_BODY, "未知角色退回 body"
    assert font(18, 700).pixelSize() == 18, "照样收像素字号"


def test_ui_token_baseline_guards_against_new_debt() -> None:
    """⚠ 审查 §6.2：存量（QSS 的 PX + 代码里的固定尺寸字面量）登记在基线里，**只允许减少**。

    改少了要重写基线（`--write-px-baseline`）；改多了 CI 会拦
    （`SIZE-LIT` 是**始终检查**的，不受 `--check-px` 开关影响）。
    """
    from scripts.check_ui_tokens import (
        _collect_files,
        _load_px_baseline,
        _scan_files,
        load_tokens,
    )

    names, value_to_name = load_tokens()
    _, by_kind, _, per_kind_file = _scan_files(_collect_files(["src"]), names, value_to_name, True)
    baseline = _load_px_baseline()

    assert baseline, "基线文件丢了（scripts/ui_tokens_baseline.json）"
    for key, kind in (("px", "PX"), ("size_lit", "SIZE-LIT")):
        base = baseline.get(key)
        # 新格式：**按文件**记账（只比总数会放过"这里少一处、那里多一处"）
        assert isinstance(base, dict), f"基线格式该是「按文件」的 dict（{key}）"
        total_base = sum(int(n) for n in base.values())
        assert by_kind.get(kind, 0) <= total_base, (
            f"{kind} 涨到 {by_kind.get(kind)}（基线 {total_base}）—— 新增了硬编码尺寸")
        grown = {p: n for p, n in (per_kind_file.get(kind) or {}).items()
                 if n > int(base.get(p, 0))}
        assert not grown, f"这些文件的 {kind} 新增了：{grown}"


def test_dialog_shell_caps_height_and_scrolls(qapp, monkeypatch) -> None:
    """⚠ U9 回归：长弹窗要**限高 + 中间滚动**，否则屏幕不够高时底部按钮够不着。"""
    from types import SimpleNamespace

    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtWidgets import QAbstractButton, QLabel, QScrollArea, QWidget

    from src.ui.widgets.dialog_shell import DialogShell

    screen_height = 600
    screen = SimpleNamespace(availableGeometry=lambda: QRect(0, 0, 800, screen_height))
    monkeypatch.setattr(DialogShell, "screen", lambda _self: screen)
    dlg = DialogShell(title="测试", min_width=320)
    tall_content = QWidget()
    tall_content.setMinimumHeight(screen_height * 3)
    bottom_label = QLabel("内容底部")
    dlg.body.addWidget(tall_content)
    dlg.body.addWidget(bottom_label)
    dlg.resize(360, screen_height)
    dlg.show()
    qapp.processEvents()

    # 固定屏幕 600 × 85%，不从生产常量推导期望，避免错误比例同步蒙混过关。
    assert dlg.maximumHeight() == 510, "必须按可用屏幕高度限高"
    assert 0 < dlg.height() <= 510
    scroll = dlg.findChild(QScrollArea)
    assert scroll is not None, "内容区必须可滚动"
    assert dlg.buttons is not None, "必须有固定按钮行"
    assert scroll.isAncestorOf(bottom_label), "长内容必须放在滚动区内"
    assert not scroll.isAncestorOf(dlg.buttons), "按钮行不能随内容滚动"
    buttons = dlg.buttons.findChildren(QAbstractButton)
    assert len(buttons) == 2, "确认和取消按钮都必须可达"
    button_rects = [QRect(btn.mapTo(dlg, QPoint()), btn.size()) for btn in buttons]
    bar = scroll.verticalScrollBar()
    assert bar.isVisible() and bar.isEnabled(), "长内容必须允许用户滚动"
    assert bar.maximum() > bar.minimum(), "必须实际产生滚动范围"

    for position in (bar.minimum(), bar.maximum()):
        bar.setValue(position)
        qapp.processEvents()
        assert bar.value() == position
        row_rect = QRect(dlg.buttons.mapTo(dlg, QPoint()), dlg.buttons.size())
        scroll_rect = QRect(scroll.mapTo(dlg, QPoint()), scroll.size())
        assert dlg.rect().contains(row_rect), "按钮行必须完整位于弹窗内"
        assert row_rect.top() > scroll_rect.bottom(), "按钮行必须位于滚动区下方"
        current_rects = [QRect(btn.mapTo(dlg, QPoint()), btn.size()) for btn in buttons]
        assert current_rects == button_rects, "滚动不得移动按钮"
        for btn, rect in zip(buttons, current_rects, strict=True):
            assert btn.isVisibleTo(dlg) and btn.isEnabled()
            assert not rect.isEmpty() and row_rect.contains(rect), "按钮不能被裁切"
        bottom_rect = QRect(bottom_label.mapTo(scroll.viewport(), QPoint()), bottom_label.size())
        if position == bar.minimum():
            assert bottom_rect.top() >= scroll.viewport().height(), "起点必须有屏外内容"
        else:
            assert scroll.viewport().rect().contains(bottom_rect), "终点必须能看到底部内容"


@pytest.mark.parametrize("spacing", [0, 12, 19])
def test_flow_grid_reports_height_for_width(qapp, spacing) -> None:
    """⚠ U6 回归：精确校验行高、间距、换行阈值及空项/隐藏项。"""
    from PySide6.QtWidgets import QWidget

    from src.ui.widgets.flow_grid import FlowGrid

    grid = FlowGrid(min_item_width=200)
    grid.setSpacing(spacing)
    assert grid.hasHeightForWidth() is True
    assert grid.sizePolicy().hasHeightForWidth() is True
    for width in (0, 200, 900):
        assert grid.heightForWidth(width) == spacing, "空布局只保留底部留白"

    children = []
    for height in (80, 100, 120):
        child = QWidget(grid)
        child.setMinimumHeight(height)
        child.show()
        children.append(child)

    # 独立手算：每行取最高子项，行间各一个 spacing，底部再留一个 spacing。
    three_rows_height = 80 + 100 + 120 + 2 * spacing + spacing
    two_rows_height = 100 + 120 + spacing + spacing
    one_row_height = 120 + spacing
    two_columns_width = 200 + 200 + spacing
    three_columns_width = 200 + 200 + 200 + 2 * spacing
    for width, expected in (
        (0, three_rows_height),
        (199, three_rows_height),
        (200, three_rows_height),
        (two_columns_width - 1, three_rows_height),
        (two_columns_width, two_rows_height),
        (two_columns_width + 1, two_rows_height),
        (three_columns_width - 1, two_rows_height),
        (three_columns_width, one_row_height),
        (three_columns_width + 1, one_row_height),
        (900, one_row_height),
    ):
        assert grid.heightForWidth(width) == expected, f"width={width}, spacing={spacing}"

    children[-1].hide()
    assert children[-1].isHidden()
    for width, expected in (
        (200, 80 + 100 + spacing + spacing),
        (two_columns_width - 1, 80 + 100 + spacing + spacing),
        (two_columns_width, 100 + spacing),
        (900, 100 + spacing),
    ):
        assert grid.heightForWidth(width) == expected, "隐藏的最高子项不应参与排布"

    for child in children:
        child.hide()
    for width in (0, 200, 900):
        assert grid.heightForWidth(width) == spacing, "全部隐藏应与空布局一致"


def test_flow_grid_natural_width_mode_does_not_stretch(qapp) -> None:
    """自然尺寸、边界和无重叠都须成立，真实 resize 必须自动换行及恢复。"""
    from PySide6.QtWidgets import QLabel

    from src.ui.widgets.flow_grid import FlowGrid

    spacing = 12
    grid = FlowGrid(uniform=False)
    grid.setSpacing(spacing)
    labels = [QLabel(text, grid) for text in ("短", "很长很长的标签文字")]
    for label in labels:
        label.show()
    natural_sizes = [label.sizeHint() for label in labels]
    widths = [size.width() for size in natural_sizes]
    heights = [size.height() for size in natural_sizes]
    assert 0 < widths[0] < widths[1], "输入必须具有不同的自然宽度"

    wide_width = sum(widths) + spacing
    single_row_positions = ((0, 0), (widths[0] + spacing, 0))
    wrapped_positions = ((0, 0), (0, heights[0] + spacing))
    single_row_height = max(heights) + spacing
    wrapped_height = sum(heights) + 2 * spacing
    grid.resize(wide_width, wrapped_height)
    grid.show()
    qapp.processEvents()
    assert grid.isVisible()

    # 恰好放下一行、少一个像素、仅够最长标签、再次展开；不直调私有布局。
    for width, positions, expected_height in (
        (wide_width, single_row_positions, single_row_height),
        (wide_width - 1, wrapped_positions, wrapped_height),
        (max(widths), wrapped_positions, wrapped_height),
        (wide_width, single_row_positions, single_row_height),
    ):
        grid.resize(width, wrapped_height)
        qapp.processEvents()
        assert grid.width() == width, "用例必须实际到达目标宽度"
        rects = [label.geometry() for label in labels]
        for label, size, rect, position in zip(labels, natural_sizes, rects, positions, strict=True):
            assert label.isVisibleTo(grid)
            assert rect.size() == size, f"{label.text()!r} 必须保持 sizeHint：{rect.size()} != {size}"
            assert (rect.x(), rect.y()) == position, f"width={width} 时位置错误：{rect}"
            assert grid.contentsRect().contains(rect), f"标签不能越界或被裁切：{rect}"
        assert not rects[0].intersects(rects[1]), "标签不能互相重叠"
        assert grid.minimumHeight() == expected_height, "行高、行间距和底部留白必须精确"


def test_course_table_columns_have_a_readable_minimum(qapp) -> None:
    """⚠ U6 回归：可见的窄课表保持独立下限，横向滚动后名称/教室仍完整可读。"""
    from PySide6.QtCore import QPoint, QRect, Qt
    from PySide6.QtWidgets import QAbstractItemView, QLabel

    from src.ui.widgets.course_table import DAY_COL_MIN_WIDTH, ROW_MIN_HEIGHT, CourseTable

    # 验收下限独立于生产常量；即便布局暂时撑大，常量退成 0 也必须失败。
    assert DAY_COL_MIN_WIDTH >= 96
    assert ROW_MIN_HEIGHT >= 56
    table = CourseTable(period_count=5)
    courses = [
        {"id": f"c_{row}_{col}", "name": "高等数学", "location": "A101",
         "day_of_week": col + 1, "time_slots": [{"start": row + 1, "end": row + 1}]}
        for row in range(5) for col in range(7)
    ]
    table.set_courses(courses)
    table.resize(300, 400)          # 故意很窄，必须滚动而不是压扁列
    table.show()
    qapp.processEvents()

    assert table.isVisible()
    widths = [table.columnWidth(c) for c in range(table.columnCount())]
    assert min(widths) >= 96, f"列被挤到 {widths}"
    heights = [table.rowHeight(r) for r in range(table.rowCount()) if not table.isRowHidden(r)]
    assert min(heights) >= 56, f"行被挤到 {heights}"
    viewport = table.viewport()
    bar = table.horizontalScrollBar()
    assert bar.isVisible() and bar.isEnabled(), "窄课表必须可横向滚动"
    assert bar.maximum() > bar.minimum(), "必须实际产生横向滚动范围"
    assert sum(widths) > viewport.width(), "用例必须触发宽度不足的布局"

    # 两端都要可达，不能只有表头配置或一个无效滚动条。
    for position, col in ((bar.minimum(), 0), (bar.maximum(), table.columnCount() - 1)):
        bar.setValue(position)
        qapp.processEvents()
        assert bar.value() == position
        index = table.model().index(0, col)
        assert viewport.rect().contains(table.visualRect(index)), "滚动终点必须露出完整边列"

    # 每一格都放真实课程块并滚动到可见区域；既验控件边界，也验文字所需边界。
    for row in range(5):
        for col in range(table.columnCount()):
            index = table.model().index(row, col)
            table.scrollTo(index, QAbstractItemView.ScrollHint.EnsureVisible)
            qapp.processEvents()
            cell_rect = table.visualRect(index)
            assert not cell_rect.isEmpty() and viewport.rect().contains(cell_rect)
            chip = table.cellWidget(row, col)
            assert chip is not None and chip.isVisibleTo(table)
            chip_rect = QRect(chip.mapTo(viewport, QPoint()), chip.size())
            assert cell_rect.contains(chip_rect), f"课程块超出单元格：{row}, {col}"
            labels = [label for label in chip.findChildren(QLabel) if label.isVisibleTo(chip)]
            assert {label.text() for label in labels} == {"高等数学", "A101"}
            for label in labels:
                label_rect = QRect(label.mapTo(chip, QPoint()), label.size())
                assert not label_rect.isEmpty() and chip.contentsRect().contains(label_rect)
                flags = int(label.alignment())
                if label.wordWrap():
                    flags |= int(Qt.TextFlag.TextWordWrap)
                text_rect = label.fontMetrics().boundingRect(label.contentsRect(), flags, label.text())
                assert label.contentsRect().contains(text_rect), (
                    f"文字被裁切：{row}, {col}, {label.text()!r}, "
                    f"需要 {text_rect}，实际 {label.contentsRect()}")


def test_habit_card_grows_instead_of_clipping(qapp) -> None:
    """⚠ U6 回归：窄宽度下长内容必须实际长高，标题、描述和状态标签均不可裁切。"""
    from PySide6.QtCore import QPoint, QRect, Qt
    from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

    from src.ui.panels.habit_panel import CARD_MIN_HEIGHT, _HabitCard

    short_name = "阅读"
    long_name = "很长很长很长的习惯名字" * 8
    task_names = ["阅读并整理本章重点内容" * 4, "记录练习中的疑问和心得" * 4]
    host = QWidget()
    layout = QVBoxLayout(host)
    layout.setContentsMargins(0, 0, 0, 0)
    width = 320
    host.setFixedWidth(width)
    cards = []
    for hid, name, tasks in (("h_short", short_name, []),
                             ("h_long", long_name, task_names)):
        card = _HabitCard({"id": hid, "name": name, "schedule": {"type": "daily"},
                           "attached_tasks": [{"name": task} for task in tasks]},
                          active=True, done=False)
        layout.addWidget(card)
        cards.append(card)
    host.ensurePolished()
    required_height = layout.heightForWidth(width)
    assert required_height > 0, "布局必须按受控宽度计算长文本所需高度"
    host.resize(width, required_height)
    host.show()
    qapp.processEvents()

    short_card, long_card = cards
    assert long_card.height() > short_card.height() >= 135, "长内容必须实际长高且保留有效下限"
    for card, name in zip(cards, (short_name, long_name), strict=True):
        assert card.minimumHeight() == CARD_MIN_HEIGHT
        assert card.maximumHeight() > CARD_MIN_HEIGHT, "不能再是固定高度"
        assert card.isVisibleTo(host) and card.width() == width
        labels = [label for label in card.findChildren(QLabel) if label.isVisibleTo(card)]
        title = next(label for label in labels if label.text() == name)
        assert title.wordWrap(), "长标题必须允许换行，而不是靠加宽或省略隐藏内容"
        assert len(labels) >= 3, "标题、描述和状态标签都必须可见"
        for label in labels:
            label_rect = QRect(label.mapTo(card, QPoint()), label.size())
            assert not label_rect.isEmpty() and card.contentsRect().contains(label_rect), (
                f"文本子控件超出卡片：{label.text()!r}")
            flags = int(label.alignment())
            if label.wordWrap():
                flags |= int(Qt.TextFlag.TextWordWrap)
                assert label.height() >= label.heightForWidth(label.width()), (
                    f"换行文本高度不足：{label.text()!r}")
            text_rect = label.fontMetrics().boundingRect(label.contentsRect(), flags, label.text())
            assert label.contentsRect().contains(text_rect), (
                f"文字被裁切：{label.text()!r}，需要 {text_rect}，实际 {label.contentsRect()}")

    long_labels = long_card.findChildren(QLabel)
    assert any(all(task in label.text() for task in task_names) for label in long_labels), (
        "长描述必须保留两个关联任务的完整内容")


@pytest.mark.parametrize("spacing", [0, 12, 19])
def test_flow_grid_divides_available_width(qapp, spacing) -> None:
    """⚠ U6 回归：真实 resize 后均分余宽，坐标、间距、整数余数和边界必须精确。"""
    from PySide6.QtWidgets import QWidget

    from src.ui.widgets.flow_grid import FlowGrid

    grid = FlowGrid(min_item_width=200)
    grid.setSpacing(spacing)
    children = []
    for _ in range(3):
        child = QWidget(grid)
        child.setMinimumHeight(100)
        child.show()
        children.append(child)
    grid.resize(750, 400)
    grid.show()
    qapp.processEvents()
    assert grid.isVisible()

    # 列数由独立的 200px 下限手算；不调用私有布局或从生产 metrics 取期望。
    # 750~752px 在这些间距下恰为三列；覆盖除以 3 的全部余数，再跨换行阈值收窄并恢复。
    for width, columns in (
        (750, 3), (751, 3), (752, 3),
        (600 + 2 * spacing, 3), (600 + 2 * spacing - 1, 2),
        (400 + spacing, 2), (400 + spacing - 1, 1),
        (200, 1), (750, 3),
    ):
        grid.resize(width, 400)
        qapp.processEvents()
        assert grid.width() == width, "用例必须实际到达目标宽度"
        item_width, remainder = divmod(width - (columns - 1) * spacing, columns)
        rects = [child.geometry() for child in children]
        for index, (child, rect) in enumerate(zip(children, rects, strict=True)):
            row, column = divmod(index, columns)
            assert child.isVisibleTo(grid)
            assert rect.width() == item_width >= 200, f"width={width}, spacing={spacing}: {rect}"
            assert rect.height() == 100
            assert (rect.x(), rect.y()) == (
                column * (item_width + spacing), row * (100 + spacing)
            ), f"width={width}, spacing={spacing}: 子项位置错误 {rect}"
            assert grid.contentsRect().contains(rect), f"子项不能溢出或被裁切：{rect}"

        first_row = rects[:columns]
        assert len({rect.y() for rect in first_row}) == 1, "整行子项必须处于同一行"
        for left, right in zip(first_row, first_row[1:]):
            assert right.left() - left.right() - 1 == spacing, "间距必须精确且不能重叠"
        assert sum(rect.width() for rect in first_row) + (columns - 1) * spacing == width - remainder
        # 所有列同宽、向下取整；右边只允许留下不足一列数的整数余数。
        assert width - (first_row[-1].right() + 1) == remainder
        assert 0 <= remainder < columns
        rows = (len(children) + columns - 1) // columns
        assert grid.minimumHeight() == rows * (100 + spacing), "行高和底部留白必须精确"


def test_toggle_switch_is_keyboard_operable(qapp) -> None:
    """⚠ U7 回归：真实 Tab 导航及键盘投递必须能切换，禁用/无关按键不能切换。

    `setChecked()` 必须实际赋值且不发 `toggled`，避免刷新界面触发写回（R-008）。
    """
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLineEdit, QVBoxLayout, QWidget

    from src.ui.widgets.toggle_switch import ToggleSwitch

    window = QWidget()
    layout = QVBoxLayout(window)
    before = QLineEdit(window)
    sw = ToggleSwitch(window)
    after = QLineEdit(window)
    for widget in (before, sw, after):
        layout.addWidget(widget)
    QWidget.setTabOrder(before, sw)
    QWidget.setTabOrder(sw, after)
    assert sw.focusPolicy() == Qt.FocusPolicy.StrongFocus, "Tab 必须能到"
    assert sw.accessibleName(), "至少有个无障碍名字"
    assert sw.isChecked() is False

    seen: list[bool] = []
    sw.toggled.connect(seen.append)
    window.show()
    window.activateWindow()
    before.setFocus(Qt.FocusReason.TabFocusReason)
    qapp.processEvents()
    assert qapp.focusWidget() is before
    QTest.keyClick(before, Qt.Key.Key_Tab)
    qapp.processEvents()
    assert qapp.focusWidget() is sw and sw.hasFocus(), "必须能通过真实 Tab 获得焦点"
    assert sw.isChecked() is False and seen == [], "仅聚焦不能触发切换"

    # 通过 Qt 分发按下/释放事件，不直接调用 keyPressEvent。
    QTest.keyClick(qapp.focusWidget(), Qt.Key.Key_Space)
    qapp.processEvents()
    assert sw.isChecked() is True
    assert seen == [True], "一次用户操作必须恰好发一次信号"

    sw.setChecked(False)
    assert sw.isChecked() is False, "程序性赋值必须真正复位，空实现不能通过"
    assert seen == [True], "程序性 setChecked 不该发信号"
    sw.setChecked(True)
    assert sw.isChecked() is True, "程序性赋值也必须能置为开启"
    assert seen == [True], "程序性置为开启也不该发信号"

    QTest.keyClick(qapp.focusWidget(), Qt.Key.Key_Space)
    qapp.processEvents()
    assert sw.isChecked() is False, "第二次 Space 必须能从开启切回关闭"
    assert seen == [True, False], "信号必须逐次记录用户切换后的状态"

    QTest.keyClick(qapp.focusWidget(), Qt.Key.Key_A)
    qapp.processEvents()
    assert sw.isChecked() is False
    assert seen == [True, False], "无关按键不得切换或发信号"

    sw.setEnabled(False)
    qapp.processEvents()
    assert not sw.isEnabled()
    QTest.keyClick(sw, Qt.Key.Key_Space)
    qapp.processEvents()
    assert sw.isChecked() is False
    assert seen == [True, False], "禁用时即使投递 Space 也不得切换或发信号"

    before.setFocus(Qt.FocusReason.TabFocusReason)
    qapp.processEvents()
    assert qapp.focusWidget() is before
    QTest.keyClick(before, Qt.Key.Key_Tab)
    qapp.processEvents()
    assert qapp.focusWidget() is after, "Tab 应跳过禁用开关"
    assert sw.isChecked() is False and seen == [True, False]


def test_qt_standard_buttons_are_localized(qapp) -> None:
    """⚠ U9 回归：`QDialogButtonBox` 的 OK/Cancel 必须是中文。

    原来没装 Qt 自带翻译 → 习惯/考试/标签/邮件弹窗底部是英文 OK / Cancel。
    """
    from PySide6.QtWidgets import QApplication, QDialogButtonBox

    from src.ui.styles.theme import _install_qt_translations

    # ⚠ 只装翻译，**不要**再调 `init_theme()`：它会重装 QProxyStyle，
    # 旧 style 在退出时被二次释放 → 进程崩在收尾（3.12 上实测到）
    _install_qt_translations(QApplication.instance())
    box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                           | QDialogButtonBox.StandardButton.Cancel)
    for btn in (QDialogButtonBox.StandardButton.Ok, QDialogButtonBox.StandardButton.Cancel):
        text = box.button(btn).text()
        assert text not in ("OK", "Cancel"), f"还是英文：{text!r}"
        assert any("\u4e00" <= ch <= "\u9fff" for ch in text), f"不是中文：{text!r}"


def test_font_factory_uses_pixels_not_points() -> None:
    """⚠ U5 回归：令牌是**像素**，字体必须 `setPixelSize`。

    `QFont(family, size)` 的第二个参数是 **point**（本机 20pt ≈ 27 逻辑像素），
    而 QSS 用 px —— 混用会让标题/标签/输入内容比例不一致。
    """
    from src.ui.styles.theme import SIZE_SUBTITLE, font

    f = font(SIZE_SUBTITLE)
    assert f.pixelSize() == SIZE_SUBTITLE
    assert f.pointSize() == -1, "不该同时设 point（两套单位会打架）"


@pytest.fixture
def _ai_history_light_theme(qapp) -> Iterator[None]:
    """只供历史重绘用例使用；初始化或断言失败也恢复调用前的主题。"""
    from src.ui.styles import theme

    original_mode = theme.get_mode()
    try:
        theme.switch_theme("light")
        yield
    finally:
        theme.switch_theme(original_mode)


def test_ai_history_is_rebuilt_on_theme_change(qapp, _ai_history_light_theme) -> None:
    """⚠ U3 回归：逐轮保留各角色历史，并在对应消息块上替换旧配色。"""
    from xml.etree import ElementTree

    from src.ui.components.ai_panel import AIPanel
    from src.ui.styles import theme

    panel = AIPanel()
    panel.append_message("user", "你好，保留用户历史")
    panel.append_message("ai", "这是已经收到的回复")
    panel.append_message("ai", "正在等待下一条回复", is_placeholder=True)
    expected_messages = (
        ("你好，保留用户历史", {"background-color": "accent", "color": "fg_on_fill"}),
        ("这是已经收到的回复", {"color": "fg_primary", "border-left": "border"}),
        ("正在等待下一条回复", {"color": "fg_hint", "border-left": "accent"}),
    )

    previous_colors = None
    for mode in ("light", "dark", "light"):
        if theme.get_mode() != mode:
            theme.switch_theme(mode)
            panel.refresh_theme()
        assert theme.get_mode() == mode
        colors = theme.get_colors().copy()
        # 样本正文无 HTML 标签；解析真实输出，不用生产渲染函数构造期望。
        history = ElementTree.fromstring(f"<history>{panel._chat_label.text()}</history>")
        assert len(history) == len(expected_messages), "历史不能被清空、遗漏或重复"
        for block, (text, properties) in zip(history, expected_messages, strict=True):
            message = block.find("div")
            assert message is not None, "必须保留独立的消息块"
            assert "".join(message.itertext()) == text, f"{mode} 下历史正文或顺序丢失"
            declarations = [
                tuple(part.strip().lower() for part in item.split(":", 1))
                for item in message.attrib["style"].split(";") if item.strip()
            ]
            for property_name, token in properties.items():
                values = [value for name, value in declarations if name == property_name]
                color = colors[token].lower()
                expected = f"2px solid {color}" if property_name == "border-left" else color
                assert values == [expected], f"{mode} 下 {text!r} 的 {property_name} 未更新"
                if previous_colors is not None and previous_colors[token] != colors[token]:
                    assert all(previous_colors[token].lower() not in value for value in values), (
                        f"{text!r} 的 {property_name} 仍含旧主题颜色")
        previous_colors = colors


def test_ai_placeholder_is_replaced_by_the_real_reply(qapp) -> None:
    """真回复只替换占位，独立历史消息及其顺序必须保留。"""
    from src.ui.components.ai_panel import AIPanel

    panel = AIPanel()
    history = [
        {"role": "user", "text": "之前的问题", "placeholder": False},
        {"role": "ai", "text": "之前的回答", "placeholder": False},
    ]
    for message in history:
        panel.append_message(message["role"], message["text"])
    panel.append_message("ai", "正在思考", is_placeholder=True)
    before = panel._chat_label.text()
    assert all(message["text"] in before for message in history)
    assert "正在思考" in before
    assert panel._messages == history + [
        {"role": "ai", "text": "正在思考", "placeholder": True},
    ]

    panel.append_message("ai", "答案")
    text = panel._chat_label.text()
    assert "答案" in text and "正在思考" not in text
    assert text.index("之前的问题") < text.index("之前的回答") < text.index("答案")
    assert panel._messages == history + [
        {"role": "ai", "text": "答案", "placeholder": False},
    ]
