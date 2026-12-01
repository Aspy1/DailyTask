# ruff: noqa: B905
"""`inventory_panel` 的卡片渲染守卫。

这个面板此前**没有任何测试覆盖**。这一批把它的 5 张卡从"内联 QSS 的 QWidget"
改成自绘 `Card`，并把"子项缩进"从 QSS `margin-left`（只改内容区、缩不了卡片本身）
改成外层**容器控件**。两处都容易悄悄退回去：

1. 子项卡必须挂在**容器控件**上 —— `_refresh()` 靠 `item.widget()` 清卡，
   若改用嵌套 layout，`item.widget()` 是 None → 旧卡不会被删、会留在屏幕上。
2. 刷新多次后卡片数不能累积（清卡确实生效）。

面板只读 `dm.inventory` 的 `items` / `categories` / `all_tags` / 数据集属性，所以用 stub 驱动即可。
⚠ 2026-10-18：stub 里少写一个 `current_dataset` 就把测试打红了 → 现在**直接挂真模型**
（`InventoryModel`），只把 `items` 塞进去，面板读什么它就得有什么。
"""

from PySide6.QtCore import QCoreApplication, QEvent, QPoint
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from src.i18n.loader import tr
from src.models.inventory import InventoryModel
from src.ui.styles.cards import Card
from src.ui.styles.theme import SPACING

ITEM = {"id": "i_001", "name": "创可贴", "category": "药品", "group": "急救",
        "quantity": 2, "status": "充足", "tags": ["急救"], "instances": []}


class _StubDataManager:
    """面板只用到 `dm.inventory`；用**真模型**（只预置 `items`），避免读接口漂移。"""

    def __init__(self, items: list[dict], tmp_path) -> None:
        self.inventory = InventoryModel(tmp_path / "inventory.json")
        self.inventory.data["items"] = items


def _panel(qapp, items: list[dict], tmp_path) -> QWidget:
    from src.ui.panels.inventory_panel import InventoryPanel

    panel = InventoryPanel(_StubDataManager(items, tmp_path))
    panel.resize(420, 600)
    panel.show()
    qapp.processEvents()
    return panel


def _flush_deletes() -> None:
    """`deleteLater()` 是延迟删除，不等事件循环跑过就不会真的消失。"""
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_refresh_does_not_accumulate_cards(qapp, tmp_path) -> None:
    panel = _panel(qapp, [dict(ITEM)], tmp_path)
    inventory = panel._dm.inventory
    original_categories = list(dict.fromkeys([*inventory.categories, ITEM["category"]]))
    cards = panel.findChildren(Card)
    first = len(cards)
    assert first > 0, "分类视图至少应渲染出一张卡片"

    for refresh_index in range(3):
        previous_cards = cards
        previous_categories = list(inventory.categories)
        categories = [f"刷新{refresh_index}-{name}" for name in original_categories]
        inventory.data["categories"] = categories
        inventory.data["items"] = [
            {**ITEM, "id": f"i_refresh_{refresh_index}_{index}", "category": categories[0]}
            for index in range(refresh_index + 2)
        ]
        panel._refresh()
        _flush_deletes()
        qapp.processEvents()

        cards = panel.findChildren(Card)
        assert len(cards) == first, "每次刷新都不应累积或漏建卡片"
        assert all(
            card is not old_card for card in cards for old_card in previous_cards
        ), "刷新应替换旧卡片，不能仅保留相同数量的旧卡"
        for card, category in zip(cards, categories):
            texts = {label.text() for label in card.findChildren(QLabel)}
            assert category in texts, "卡片应展示本次刷新的分类名称"
            count = refresh_index + 2 if category == categories[0] else 0
            assert tr("panel.inventory.count_pieces", n=count) in texts, "卡片应展示最新数量"
            assert texts.isdisjoint(previous_categories), "卡片不应残留上次的分类名称"


def test_instance_cards_are_indented_via_wrapper(qapp, tmp_path) -> None:
    instances = [
        {"tags": ["随身"], "status": "充足", "notes": "随身备用"},
        {"tags": ["替换"], "status": "不足", "notes": "剩余一片"},
        {"tags": ["补充"], "status": "需购", "notes": "用完补货"},
    ]
    item = {**ITEM, "quantity": len(instances), "instances": instances}
    panel = _panel(qapp, [item], tmp_path)
    # 通过入口方法准备布局状态；点击交互不在本测试中断言。
    panel._enter_category(item["category"])
    panel._enter_group(item["group"])
    panel._toggle_expand(item["id"])
    _flush_deletes()
    qapp.processEvents()

    cards = panel.findChildren(Card)
    parent_cards = [card for card in cards if card.variant == "item"]
    subs = [card for card in cards if card.variant == "sub"]
    assert len(parent_cards) == 1, "组视图应有且仅有一张类型卡"
    assert len(subs) == len(instances), "每个真实实例都应渲染为一张子卡"
    parent_card = parent_cards[0]
    assert panel._card_layout.count() == len(instances) + 2, "类型卡、各实例行及末尾弹簧"
    assert panel._card_layout.itemAt(0).widget() is parent_card
    parent_x = parent_card.mapTo(panel._container, QPoint(0, 0)).x()

    for index, inst in enumerate(instances, start=1):
        wrapper = panel._card_layout.itemAt(index).widget()
        assert isinstance(wrapper, QWidget) and not isinstance(wrapper, Card), (
            f"实例 #{index} 必须由顶层容器控件承载，不能直接插入卡片或嵌套布局")
        assert wrapper.parentWidget() is panel._container
        row_layout = wrapper.layout()
        assert isinstance(row_layout, QHBoxLayout), "实例行应使用水平布局"
        assert row_layout.count() == 1, "每个容器只应承载对应的实例卡"
        sub = row_layout.itemAt(0).widget()
        assert isinstance(sub, Card) and sub.variant == "sub"
        assert sub.parentWidget() is wrapper, "子卡必须直接属于对应的容器控件"
        assert row_layout.contentsMargins().left() == SPACING["spacing_xxl"]
        texts = {label.text() for label in sub.findChildren(QLabel)}
        assert {f"#{index}", inst["status"], inst["notes"], *inst["tags"]} <= texts, (
            f"实例 #{index} 应展示自身的数据，而不是按数量生成的默认数据")
        offset = sub.mapTo(panel._container, QPoint(0, 0)).x() - parent_x
        assert offset == SPACING["spacing_xxl"], (
            f"实例 #{index} 应缩进 {SPACING['spacing_xxl']}px，实际 {offset}px")
