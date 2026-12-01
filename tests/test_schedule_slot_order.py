"""时段卡片的**顺序**必须始终按节次 —— 2026-10-19 审查 R5 的回归。

病根：`_refresh_day` 是 hash **增量**刷新（内容没变的时段跳过重建），但重建的卡片一律
`insertWidget(count - 1)`，也就是**插到末尾**。切分类筛选只改变其中一部分时段 →
被重建的那几张跑到时间轴后面去（原生运行实测 `[1,2,3,4,5]` 变 `[2,3,4,5,1]`，
批量截图里还出现过 `[3,4,1,2,5]`）。

所以这里断言的是**布局里控件的实际顺序**，不是"筛选后还能不能看到目标文本"。
"""

from datetime import date

import pytest
from PySide6.QtWidgets import QLabel, QWidget

from src.models.course import schedule_date
from src.services.data_manager import DataManager
from src.ui.widgets.schedule_view import ScheduleView

TODAY = schedule_date().isoformat()


def _order(view: ScheduleView) -> list[int]:
    """先校验布局与登记卡片一一对应，再按实际顺序返回 period。"""
    widgets = []
    for i in range(view._content_layout.count()):
        widget = view._content_layout.itemAt(i).widget()
        if widget is not None:  # 尾部 stretch 不属于卡片。
            widgets.append(widget)
    assert sorted(id(widget) for widget in widgets) == sorted(
        id(card) for card in view._slot_cards.values()
    ), "布局卡片与 _slot_cards 不一致"
    periods = {id(card): period for period, card in view._slot_cards.items()}
    return [periods[id(widget)] for widget in widgets]


def _seeded_view(tmp_path) -> tuple[ScheduleView, DataManager]:
    dm = DataManager(tmp_path)
    # 第 1 段是学习类（带课程）、第 2 段生活类、第 3 段学习类 —— 切分类时只变一部分
    dm.daily_logs.add_plan({"title": "复习英语", "time_slot": 1, "course_name": "英语"}, TODAY)
    dm.daily_logs.add_plan({"title": "整理桌面", "time_slot": 2}, TODAY)
    dm.daily_logs.add_plan({"title": "写实验报告", "time_slot": 3, "type": "course_note"}, TODAY)
    dm.daily_logs.save()
    return ScheduleView(dm), dm


@pytest.mark.parametrize("mismatch", ("extra", "missing", "replacement"))
def test_order_rejects_card_registry_mismatch(qapp, tmp_path, mismatch) -> None:
    """多余、缺失或同数量替换的卡片都不能被顺序检查静默忽略。"""
    view, _ = _seeded_view(tmp_path)
    assert _order(view)
    if mismatch in ("missing", "replacement"):
        view._content_layout.removeWidget(next(iter(view._slot_cards.values())))
    if mismatch in ("extra", "replacement"):
        extra = QWidget(view._content)
        view._content_layout.insertWidget(view._content_layout.count() - 1, extra)
    with pytest.raises(AssertionError, match="布局卡片与 _slot_cards 不一致"):
        _order(view)


def test_slot_order_is_period_order_on_first_build(qapp, tmp_path) -> None:
    view, dm = _seeded_view(tmp_path)
    order = _order(view)
    expected = list(range(1, dm.courses.get_period_count() + 1))
    assert len(order) == len(set(order)), f"初次构建出现重复节次：{order}"
    assert order == expected, f"初次构建节次不完整或乱序：{order}，预期：{expected}"


def test_slot_order_survives_category_filter_change(qapp, tmp_path, monkeypatch) -> None:
    """切分类后节次完整有序、内容正确，且确实重建了内容变化的卡片。"""
    monkeypatch.setattr(ScheduleView, "_current_slot", lambda self: None)
    view, dm = _seeded_view(tmp_path)
    expected = list(range(1, dm.courses.get_period_count() + 1))
    titles = {1: "复习英语", 2: "整理桌面", 3: "写实验报告"}
    shown_periods = {"all": {1, 2, 3}, "life": {2}, "study": {1, 3}}
    assert set(titles) <= set(expected), "种子计划的节次必须全部存在"

    def assert_content(mode: str) -> None:
        for period in expected:
            texts = [label.text() for label in view._slot_cards[period].findChildren(QLabel)]
            actual = {title for title in titles.values()
                      if any(title in text for text in texts)}
            wanted = {titles[period]} if period in shown_periods[mode] else set()
            assert actual == wanted, (
                f"切到 {mode} 后第 {period} 节内容错误：{actual}，预期：{wanted}"
            )

    assert _order(view) == expected, "筛选前节次必须完整有序"
    assert_content("all")
    previous_mode = "all"
    for mode in ("life", "study", "all", "life", "all"):
        before = dict(view._slot_cards)
        view._category_filter._pick(mode)
        assert view._category_filter.value == mode, f"筛选未切换到 {mode}"
        order = _order(view)
        assert order == expected, f"切到 {mode} 后节次不完整或乱序：{order}"
        assert_content(mode)
        changed = shown_periods[previous_mode] ^ shown_periods[mode]
        for period in changed:
            assert view._slot_cards[period] is not before[period], (
                f"切到 {mode} 后第 {period} 节内容变化却未重建卡片"
            )
        for period in set(expected) - set(titles):
            assert view._slot_cards[period] is before[period], (
                f"切到 {mode} 后未变化的空时段 {period} 不应重建"
            )
        previous_mode = mode


def test_slot_order_survives_a_single_slot_update(qapp, tmp_path, monkeypatch) -> None:
    """单条计划完成后，状态、目标卡片重建和完整节次顺序必须同时正确。"""
    monkeypatch.setattr(ScheduleView, "_current_slot", lambda self: None)
    monkeypatch.setattr(
        "src.ui.widgets.schedule_view.schedule_date", lambda: date.fromisoformat(TODAY)
    )
    view, dm = _seeded_view(tmp_path)
    expected = list(range(1, dm.courses.get_period_count() + 1))
    assert _order(view) == expected, "更新前节次必须完整有序"
    plans_before = dm.daily_logs.get_plans(TODAY)
    target = plans_before[0]
    period = target["time_slot"]
    assert period in expected, "待更新计划必须位于已有时段"
    assert not target.get("done", False), "种子计划应为未完成"
    card_before = view._slot_cards[period]
    hash_before = view._slot_hashes[period]

    assert dm.daily_logs.set_plan_done(TODAY, 0, True) is True, "计划完成操作未命中目标"
    plans_after = dm.daily_logs.get_plans(TODAY)
    assert plans_after[0].get("done") is True, "计划未实际标为完成"
    assert plans_after[1:] == plans_before[1:], "单条更新不应改变其他计划"
    view._refresh()

    order = _order(view)
    assert order == expected, f"单时段更新后节次不完整或乱序：{order}，预期：{expected}"
    assert view._slot_hashes[period] != hash_before, "完成状态变化未更新目标时段指纹"
    assert view._slot_cards[period] is not card_before, "目标时段内容变化却未重建卡片"
    labels = [label for label in view._slot_cards[period].findChildren(QLabel)
              if target["title"] in label.text()]
    assert len(labels) == 1, "完成计划必须仍在目标时段中且仅显示一次"
    assert labels[0].text() == f"✅ {target['title']}", "目标计划未显示完成标记"
    assert "line-through" in labels[0].styleSheet(), "目标计划未显示完成删除线"


def test_slot_order_survives_current_slot_highlight_change(qapp, tmp_path, monkeypatch) -> None:
    """当前时段从第 1 段切到第 2 段：高亮迁移、卡片重建且完整顺序不变。"""
    monkeypatch.setattr(ScheduleView, "_current_slot", lambda self: 1)
    view, dm = _seeded_view(tmp_path)
    expected = list(range(1, dm.courses.get_period_count() + 1))
    assert {1, 2} <= set(expected), "高亮切换需要至少两个时段"
    assert _order(view) == expected, "高亮切换前节次必须完整有序"

    def highlighted_periods() -> set[int]:
        return {period for period, card in view._slot_cards.items()
                if any(label.text() == "▶" for label in card.findChildren(QLabel))}

    assert highlighted_periods() == {1}, "初始高亮必须只在第 1 段"
    cards_before = dict(view._slot_cards)
    hashes_before = dict(view._slot_hashes)
    monkeypatch.setattr(ScheduleView, "_current_slot", lambda self: 2)
    view._refresh()

    order = _order(view)
    assert order == expected, f"高亮变化后节次不完整或乱序：{order}，预期：{expected}"
    assert highlighted_periods() == {2}, "高亮必须从第 1 段迁移到第 2 段"
    for period in (1, 2):
        assert view._slot_hashes[period] != hashes_before[period], (
            f"第 {period} 段高亮变化未更新指纹"
        )
        assert view._slot_cards[period] is not cards_before[period], (
            f"第 {period} 段高亮变化却未重建卡片"
        )
    for period in set(expected) - {1, 2}:
        assert view._slot_cards[period] is cards_before[period], (
            f"未变化的第 {period} 段不应重建"
        )
