"""界面接线守卫：导航键与面板、菜单入口。

回归：侧边栏没有"更多"入口 → `MainWindow._show_more_menu`（唯一含
「切换主题」的地方）永远不可达，README 宣称的深浅色主题切换等于没有 UI 入口。
"""

import pytest
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication


def test_sidebar_nav_keys_are_all_routed(tmp_path, qapp) -> None:
    """必需入口与正式路由一致，真实点击必须切到对应面板。"""
    from src.services.data_manager import DataManager
    from src.services.settings_manager import SettingsManager
    from src.ui.main_window import MainWindow

    # 独立于生产侧栏和路由表，防止两边一起漏掉合法入口仍然通过。
    required_panels = {
        "schedule": "_schedule_view",
        "tasks": "_task_panel",
        "exams": "_exam_panel",
        "daily": "_habit_panel",
        "routines": "_routine_panel",
        "study": "_study_panel",
        "expenses": "_expense_panel",
        "inventory": "_inventory_panel",
        "meals": "_meal_panel",
        "settings": "_settings_panel",
    }
    dm = DataManager(tmp_path)
    settings = SettingsManager(tmp_path / "settings.ini")
    settings.load()
    mw = MainWindow(settings, dm, None)
    try:
        sidebar = mw._sidebar
        workspace = mw._workspace
        required_keys = set(required_panels)
        assert set(sidebar._nav_items) == required_keys | {"more"}
        assert set(workspace._panel_map) == required_keys
        assert len(set(workspace._panel_map.values())) == len(required_keys)
        assert workspace._stack.count() == len(required_keys)

        switched: list[str] = []
        workspace.panel_changed.connect(switched.append)
        for key, attribute in required_panels.items():
            # 先离开目标页，避免初始日程页或重复点击掩盖失效的接线。
            other_key = "settings" if key == "schedule" else "schedule"
            sidebar._nav_items[other_key].click()
            assert workspace._stack.currentIndex() != workspace._panel_map[key], key
            switched.clear()

            sidebar._nav_items[key].click()

            assert switched == [key], f"{key}: 未发出正确的面板切换信号"
            assert workspace._stack.currentIndex() == workspace._panel_map[key], key
            assert workspace._stack.currentWidget() is getattr(workspace, attribute), key
            assert sidebar._nav_items[key].isChecked(), key
    finally:
        mw.deleteLater()


def test_mainwindow_routes_more(tmp_path, qapp, monkeypatch) -> None:
    """`more` 必须被 MainWindow 特判，不能当面板 key 丢给 switch_to。

    （`about` 已并入设置面板，不再是导航项。）处理函数会开模态菜单，测试里替换掉。
    """
    from src.services.data_manager import DataManager
    from src.services.settings_manager import SettingsManager
    from src.ui.main_window import MainWindow

    dm = DataManager(tmp_path)
    settings = SettingsManager(tmp_path / "settings.ini")
    settings.load()
    mw = MainWindow(settings, dm, None)

    switched: list[str] = []
    routed: list[str] = []
    monkeypatch.setattr(mw._workspace, "switch_to", lambda key: switched.append(key))
    monkeypatch.setattr(mw, "_show_more_menu", lambda: routed.append("more"))

    mw._sidebar._nav_items["more"].click()

    assert routed == ["more"], routed
    assert switched == [], f"more 不应触发面板切换：{switched}"
    assert "about" not in mw._sidebar._nav_items, "关于已并入设置面板"




def test_theme_menu_is_reachable_from_sidebar(tmp_path, qapp, monkeypatch) -> None:
    """沿真实更多路由构造菜单，并触发深浅主题动作验证回调。"""
    from src.services.data_manager import DataManager
    from src.services.settings_manager import SettingsManager
    from src.ui import main_window
    from src.ui.main_window import MainWindow

    dm = DataManager(tmp_path)
    settings = SettingsManager(tmp_path / "settings.ini")
    settings.load()
    mw = MainWindow(settings, dm, None)
    try:
        opened = []
        switched: list[str] = []
        # 只拦截阻塞式弹出边界，保留真实路由、菜单和 QAction 接线。
        monkeypatch.setattr(
            main_window, "show_below",
            lambda menu, anchor: opened.append((menu, anchor)),
        )
        monkeypatch.setattr(
            main_window, "show_at_cursor",
            lambda menu: opened.append((menu, None)),
        )
        monkeypatch.setattr(mw, "_switch_theme", switched.append)

        mw._sidebar._nav_items["more"].click()

        assert len(opened) == 1, "点侧边栏「更多」应打开真实菜单一次"
        menu, anchor = opened[0]
        assert anchor is mw._sidebar._nav_items["more"]
        assert "more" not in mw._workspace._panel_map, "more 不是面板，不该被 switch_to"
        theme_entries = [
            action for action in menu.actions()
            if action.menu() is not None
            and action.text() == main_window.tr("menu.view.toggle_theme")
        ]
        assert len(theme_entries) == 1, "真实更多菜单必须包含主题子菜单"
        theme_entry = theme_entries[0]
        assert theme_entry.isEnabled() and theme_entry.isVisible()
        theme_menu = theme_entry.menu()
        assert switched == [], "打开菜单不应直接切换主题"
        for mode in ("dark", "light"):
            actions = [
                action for action in theme_menu.actions()
                if action.text().lstrip("● ") == main_window.tr(f"window.theme.{mode}")
            ]
            assert len(actions) == 1, f"主题菜单必须包含唯一的 {mode} 动作"
            action = actions[0]
            assert action.isEnabled() and action.isVisible(), mode
            switched.clear()
            action.trigger()
            assert switched == [mode], f"{mode} 动作必须调用对应主题回调且仅调用一次"
    finally:
        mw.deleteLater()


def test_theme_switch_repaints_baked_styles(tmp_path, qapp, monkeypatch) -> None:
    """回归：切主题后，"颜色写死在样式表里"的部件必须重刷。

    两个真实缺陷（2026-10-16 视觉审查）：
    1. 侧边栏 / 内容区 / 顶栏都是普通 QWidget，Qt 不绘制它们的 QSS 背景，
       需要 WA_StyledBackground（否则侧边栏与内容区糊在一起、只有边框可见）；
    2. ScheduleView 的 hash 增量把卡片跳过重建，深色模式下留着**白卡片**。
    """
    from PySide6.QtCore import Qt

    from src.services.data_manager import DataManager
    from src.services.settings_manager import SettingsManager
    from src.ui.main_window import MainWindow
    from src.ui.styles.theme import TOKENS, init_theme

    dm = DataManager(tmp_path)
    settings = SettingsManager(tmp_path / "settings.ini")
    settings.load()
    qapp.setStyleSheet(init_theme(qapp, "light"))
    mw = MainWindow(settings, dm, None)
    sv = mw._workspace._schedule_view
    mw._workspace.switch_to("schedule")

    light_sidebar_qss = mw._sidebar.styleSheet()

    assert mw._sidebar.testAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    assert mw._workspace.testAttribute(Qt.WidgetAttribute.WA_StyledBackground)

    # 卡片自绘（`styles/cards.py`）：颜色**不写进样式表**，paintEvent 里现取令牌
    card = sv._slot_cards[1]
    assert card.styleSheet() == "", "Card 应自绘，不该把颜色写进样式表"
    light_card_pixels = card.grab().toImage()

    mw._switch_theme("dark")

    dark = TOKENS["dark"]
    assert dark["sidebar_bg"] in mw._sidebar.styleSheet()
    assert mw._sidebar.styleSheet() != light_sidebar_qss
    # 用"切主题后像素确实变了"验证卡片跟随主题 —— 比查样式表更贴近用户看到的结果
    dark_card_pixels = sv._slot_cards[1].grab().toImage()
    assert dark_card_pixels != light_card_pixels, "切主题后卡片必须重绘成新配色"
    assert sv._slot_cards[1] is not card, "切主题后时段卡片应重建（哈希增量不保留旧配色）"


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_switch_theme_updates_settings_and_qss(tmp_path, qapp, mode) -> None:
    from src.services.data_manager import DataManager
    from src.services.settings_manager import SettingsManager
    from src.ui.main_window import MainWindow

    dm = DataManager(tmp_path)
    settings = SettingsManager(tmp_path / "settings.ini")
    settings.load()
    mw = MainWindow(settings, dm, None)

    mw._switch_theme(mode)

    assert settings.get("General", "theme", "") == mode
    assert mw._workspace._task_panel is not None        # refresh_theme 未炸

def test_static_labels_follow_theme(tmp_path, qapp) -> None:
    """回归：构造时写死颜色的**静态**部件也要跟着主题变。

    这类部件（汇总卡片的标题/数值、面包屑、设置分组标题…）不在 `_refresh()`
    的重建范围内，靠 `theme.remap_stylesheets()` 做色值映射整体重写。
    """
    from src.services.data_manager import DataManager
    from src.services.settings_manager import SettingsManager
    from src.ui.main_window import MainWindow
    from src.ui.styles.theme import TOKENS, init_theme

    dm = DataManager(tmp_path)
    settings = SettingsManager(tmp_path / "settings.ini")
    settings.load()
    qapp.setStyleSheet(init_theme(qapp, "dark"))
    mw = MainWindow(settings, dm, None)

    expense = mw._workspace._expense_panel
    amount = expense._find_sum_label("month")
    dark_qss = amount.styleSheet()
    assert TOKENS["dark"]["fg_primary"] in dark_qss

    mw._switch_theme("light")

    assert TOKENS["light"]["fg_primary"] in amount.styleSheet()
    assert TOKENS["light"]["card_bg"] in expense._sum_month.styleSheet()
    assert TOKENS["light"]["bg_elevated"] in mw._workspace._inventory_panel._bc_cat.styleSheet()


def test_rounded_inputs_drop_native_frame(qapp) -> None:
    """回归：带 border-radius 的输入类控件必须关掉原生方框。

    `QLineEdit`/`QComboBox` 默认 `frame=True`，Windows 上原生方框是**直角**的，
    会从 QSS 圆角之外露出来 → 看起来"圆角框周围有角点"
    （R-008 记的"QComboBox 禁止 border-radius（产生角点）"就是它）。
    """
    from PySide6.QtWidgets import QComboBox, QLineEdit

    from src.ui.styles.theme import RADIUS, init_theme

    qapp.setStyleSheet(init_theme(qapp, "light"))
    combo = QComboBox()
    combo.addItem("餐饮")
    combo.setStyleSheet(f"QComboBox {{ border-radius: {RADIUS['radius_md']}px; }}")
    edit = QLineEdit()
    edit.setStyleSheet(f"QLineEdit {{ border-radius: {RADIUS['radius_md']}px; }}")
    plain = QLineEdit()                       # 自带样式表里没圆角
    for w in (combo, edit, plain):
        # 直接投递 Show 事件即可让钩子跑起来：不必真上屏、也不必排空全局事件队列
        # （CI runner 上 `show()+processEvents()` 会崩，见 dev-log）
        QApplication.sendEvent(w, QEvent(QEvent.Type.Show))

    # 一律关掉：全局 QSS 也会给输入框圆角，只查自带样式表会漏掉一半（角点残留的根因）
    assert not combo.hasFrame()
    assert not edit.hasFrame()
    assert not plain.hasFrame()


def test_all_panels_share_one_input_style(qapp, tmp_path) -> None:
    """回归（Q-H18）：输入框样式只有一个来源。

    2026-10-16 实测同时存在 5 套副本：全局 QSS 半径 4px，而记账/设置面板各自写 8px，
    padding 与字号也各不相同 → 同一界面里输入框长得不一样。
    """
    from src.services.data_manager import DataManager
    from src.services.settings_manager import SettingsManager
    from src.ui.panels.expense_panel import ExpensePanel
    from src.ui.panels.settings_panel import SettingsPanel
    from src.ui.styles.theme import combo_qss, init_theme, input_qss

    init_theme(qapp, "light")
    dm = DataManager(tmp_path)
    settings = SettingsManager(tmp_path / "settings.ini")
    settings.load()

    expense = ExpensePanel(dm)
    settings_panel = SettingsPanel(settings, None, dm)

    assert expense._input_qss() == input_qss()
    assert expense._combo_qss() == combo_qss()
    assert settings_panel._input_qss() == input_qss()
    assert settings_panel._combo_qss() == combo_qss()
