# ruff: noqa: ANN202
"""菜单冒烟：把**每一个**菜单都打开一遍（`exec` 用替身，不阻塞）。

动机：迁移到 `menu.py` 模板时踩过两个坑，都是"运行到那一步才炸"的类型：

1. `Sidebar.nav_item` 被误加到 `SidebarSection` → 点「更多…」抛 `AttributeError`，菜单根本不弹
2. 考试面板的 `pos` 是**卡片**局部坐标，却按**面板**局部坐标映射 → 菜单位置偏移

这两个 bug 都能被"逐个打开菜单 + 检查锚点"的测试挡住。
"""


from collections.abc import Callable
from inspect import signature
from typing import Any
from unittest.mock import Mock

import pytest
from helpers import run

from src.services.data_manager import DataManager
from src.services.settings_manager import SettingsManager

SEED = [
    'python scripts/actions.py add_course --name "高等数学" --day 1 --weeks 1-20 --slots 1-2',
    'python scripts/actions.py add_task --course "高等数学" --title "习题" --due 2026-12-01',
    'python scripts/actions.py add_exam --course "高等数学" --date 2026-12-20',
    'python scripts/actions.py add_habit --name "跑步" --schedule "daily/1"',
    'python scripts/actions.py add_item --name "洗发水" --category 日常消耗品 --quantity 2',
    'python scripts/actions.py add_plan --date 2026-12-01 --title "复习" --slot 3',
]


@pytest.fixture
def app_env(sandbox, qapp) -> tuple:
    """离屏 MainWindow + 有数据的沙箱。

    ⚠ 必须带 `sandbox`：它把 `actions.DATA` 指到临时目录，种子数据才不会写进真实 data/。
    （helpers.run 现在会硬失败来兜住这个错误。）
    """
    from src.ui.main_window import MainWindow
    from src.ui.styles.theme import init_theme

    for cmd in SEED:
        out = run(cmd)
        assert out.startswith("OK"), (cmd, out)

    qapp.setStyleSheet(init_theme(qapp, "dark"))
    settings = SettingsManager(sandbox / "settings.ini")
    settings.load()
    dm = DataManager(sandbox)
    mw = MainWindow(settings, dm, None)
    mw.resize(1200, 800)
    return mw, dm


@pytest.fixture
def opened(monkeypatch) -> list:
    """显式声明必需入口并记录 (消费模块, 函数名, menu, 参数)。"""
    from src.ui import main_window
    from src.ui.panels import exam_panel, expense_panel, habit_panel, inventory_panel, task_panel
    from src.ui.widgets import course_table, schedule_view

    required_entries = (
        (main_window, ("show_below",)),
        (exam_panel, ("show_at",)),
        (expense_panel, ("show_below",)),
        (habit_panel, ("show_at_cursor",)),
        (inventory_panel, ("show_at_cursor", "show_below")),
        (task_panel, ("show_below",)),
        (course_table, ("show_at_cursor",)),
        (schedule_view, ("show_at_cursor",)),
    )
    calls: list[tuple] = []

    def recorder(module: str, name: str, entry: Callable) -> Callable:
        entry_signature = signature(entry)

        def _rec(*args: Any, **kwargs: Any) -> None:
            bound = entry_signature.bind(*args, **kwargs)
            calls.append((module, name, *bound.arguments.values()))
            return None
        return _rec

    for mod, names in required_entries:
        for name in names:
            entry = getattr(mod, name)
            monkeypatch.setattr(mod, name, recorder(mod.__name__, name, entry), raising=True)
    return calls


def _assert_menu_opened(opened: list, module: str, name: str) -> tuple:
    """每次调用只能由指定消费模块展示一个非空菜单。"""
    assert len(opened) == 1, opened
    actual_module, actual_name, menu, *args = opened.pop()
    assert (actual_module, actual_name) == (f"src.ui.{module}", name)
    assert menu.actions(), "空菜单说明构建逻辑被改坏了"
    if name == "show_below":
        assert args and hasattr(args[0], "text"), args
    return tuple(args)


def test_opened_requires_declared_menu_entry(monkeypatch) -> None:
    """必需入口被移除时必须失败，不能被可选补丁掩盖。"""
    from src.ui import main_window

    monkeypatch.delattr(main_window, "show_below")
    with pytest.raises(AttributeError, match="show_below"):
        opened.__wrapped__(monkeypatch)


@pytest.mark.parametrize("calls", [
    [],
    [("src.ui.main_window", "show_below", None)] * 2,
    [("src.ui.panels.task_panel", "show_below", None)],
    [("src.ui.main_window", "show_at_cursor", None)],
])
def test_menu_assertion_rejects_missing_extra_or_misrouted_calls(calls) -> None:
    """总数相同也不能掩盖漏弹、重复展示或模块/入口错配。"""
    with pytest.raises(AssertionError):
        _assert_menu_opened(calls, "main_window", "show_below")


@pytest.mark.parametrize(("entry_name", "arg_count"), [
    ("show_below", 0),
    ("show_below", 1),
    ("show_below", 3),
    ("show_at", 2),
    ("show_at", 4),
    ("show_at_cursor", 0),
    ("show_at_cursor", 2),
])
def test_opened_rejects_invalid_argument_shapes(opened, entry_name, arg_count) -> None:
    """非阻塞替身也必须遵守真实展示函数的参数形状。"""
    from src.ui import main_window
    from src.ui.panels import exam_panel
    from src.ui.widgets import schedule_view

    entries = {
        "show_below": main_window.show_below,
        "show_at": exam_panel.show_at,
        "show_at_cursor": schedule_view.show_at_cursor,
    }
    with pytest.raises(TypeError):
        entries[entry_name](*(object() for _ in range(arg_count)))
    assert opened == []


def test_opened_records_keyword_arguments_in_signature_order(opened) -> None:
    """合法关键字调用不能因替身的可变参数而误报或丢失锚点。"""
    from src.ui import main_window

    menu, anchor = object(), object()
    assert main_window.show_below(widget=anchor, menu=menu) is None
    assert opened == [("src.ui.main_window", "show_below", menu, anchor)]


@pytest.mark.parametrize("selected_key", [
    "cancel", None, "today", "tomorrow", "this_week", "next_week",
    "this_month", "overdue", "no_date",
])
def test_time_filter_dispatches_only_selected_action(app_env, monkeypatch, selected_key) -> None:
    """用真实 QAction 触发信号并返回选中项；分派用替身，不改业务数据。"""
    from PySide6.QtWidgets import QMenu

    from src.ui.panels import task_panel

    mw, _dm = app_env
    panel = mw._workspace._task_panel
    dispatch = Mock()
    monkeypatch.setattr(panel, "_apply_time_filter", dispatch)
    shown = []

    def select_action(menu, widget):
        assert isinstance(menu, QMenu)
        assert widget is panel._time_btn
        shown.append(menu)
        if selected_key == "cancel":
            return None
        label = next(label for label, key in task_panel.TIME_BUCKETS if key == selected_key)
        actions = [action for action in menu.actions() if action.text() == label]
        assert len(actions) == 1, label
        action = actions[0]
        assert action.isEnabled() and action.isCheckable()
        action.trigger()
        return action

    monkeypatch.setattr(task_panel, "show_below", select_action)
    panel._show_time_filter()

    assert len(shown) == 1
    if selected_key == "cancel":
        dispatch.assert_not_called()
    else:
        dispatch.assert_called_once_with(selected_key)


def test_every_menu_opens_without_error(app_env, opened) -> None:
    """逐个打开菜单：逐次核对展示入口及消费模块，不允许遗漏或来源错配。"""
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QContextMenuEvent

    mw, dm = app_env
    ws = mw._workspace
    ws.switch_to("schedule")
    sv = ws._schedule_view

    # 侧边栏「更多…」（曾被 AttributeError 打断）
    mw._show_more_menu()
    _assert_menu_opened(opened, "main_window", "show_below")

    # 日程：课程 / 计划 / 日常卡片右键
    sv._course_menu(QPoint(5, 5), {"course": dm.courses.courses[0]}, sv)
    _assert_menu_opened(opened, "widgets.schedule_view", "show_at_cursor")
    sv._plan_menu(QPoint(5, 5), {"plan": {"title": "复习"}, "title": "复习"}, sv)
    _assert_menu_opened(opened, "widgets.schedule_view", "show_at_cursor")
    sv._habit_menu(QPoint(5, 5), {"habit": {"id": dm.habits.habits[0]["id"]},
                                  "name": "跑步"}, sv)
    _assert_menu_opened(opened, "widgets.schedule_view", "show_at_cursor")

    # 课程表
    table = ws.course_panel.table
    cell = next(iter(table._cell_courses))
    table._on_context_menu(table.visualItemRect(table.item(*cell)).center())
    _assert_menu_opened(opened, "widgets.course_table", "show_at_cursor")

    # 考试：锚点必须是卡片本身（曾被当成面板 → 位置偏）
    exam_panel = ws._exam_panel
    exam_panel._refresh()
    card = exam_panel._card_layout.itemAt(0).widget()
    exam_panel._context_menu(QPoint(5, 5), dm.exams.exams[0], card)
    anchor, *_rest = _assert_menu_opened(opened, "panels.exam_panel", "show_at")
    assert anchor is card, "考试菜单必须锚在卡片上（否则位置偏）"

    # 库存
    inv = ws._inventory_panel
    inv._refresh()
    inv._show_cat_filter()
    _assert_menu_opened(opened, "panels.inventory_panel", "show_below")
    inv._show_tag_filter()
    _assert_menu_opened(opened, "panels.inventory_panel", "show_below")
    inv._context_menu(dm.inventory.items[0])
    _assert_menu_opened(opened, "panels.inventory_panel", "show_at_cursor")

    # 记账
    ws._expense_panel._show_cat_filter()
    _assert_menu_opened(opened, "panels.expense_panel", "show_below")
    ws._expense_panel._show_time_filter()
    _assert_menu_opened(opened, "panels.expense_panel", "show_below")

    # 作业筛选
    ws._task_panel._show_course_filter()
    _assert_menu_opened(opened, "panels.task_panel", "show_below")
    ws._task_panel._show_time_filter()
    _assert_menu_opened(opened, "panels.task_panel", "show_below")

    # 日常卡片（contextMenuEvent 入口）
    habit_panel = ws._habit_panel
    habit_panel._refresh()
    habit_card = next(c for c in habit_panel._grid.children() if hasattr(c, "contextMenuEvent") and c.objectName() == "habitCard")
    habit_card.contextMenuEvent(
        QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(1, 1), QPoint(1, 1)))
    _assert_menu_opened(opened, "panels.habit_panel", "show_at_cursor")


def test_more_menu_is_anchored_to_the_more_item(app_env, opened, monkeypatch) -> None:
    """「更多…」只能通过 show_below 展示一次，并锚在对应导航项下方。

    屏幕边缘翻转和实际下方偏移仍需在宿主机验证。
    """
    from src.ui import main_window

    forbidden_entries = {name: Mock(name=name) for name in ("show_at", "show_at_cursor")}
    for name, entry in forbidden_entries.items():
        monkeypatch.setattr(main_window, name, entry, raising=False)

    mw, _dm = app_env
    mw._show_more_menu()

    anchor, *_rest = _assert_menu_opened(opened, "main_window", "show_below")
    assert anchor is mw._sidebar.nav_item("more")
    assert anchor.text() == "更多…"
    for entry in forbidden_entries.values():
        entry.assert_not_called()
