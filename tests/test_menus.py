# ruff: noqa: ANN202, I001
"""弹出菜单模板的回归测试（CODE_STANDARDS Q-H15）。

守住三件事：

1. **去原生阴影**：`NoDropShadowWindowHint`（Windows 上会清掉 `CS_DROPSHADOW`）
2. **`exec()` 必须返回**：旧自研菜单靠 `destroyed` 结束内嵌事件循环，而关闭走的是
   `close()`（不销毁控件）→ `exec()` 永不返回 → 读 `last_action` 的 5 个右键菜单
   点了没反应，并且每次打开都遗留一个内嵌事件循环
3. **动作可执行**：`add_action(..., 回调)` 触发后回调真的被调用
"""

import pytest

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMenu

from src.ui.widgets.menu import add_action, add_separator, new_menu


def test_menu_has_no_native_shadow(qapp) -> None:
    menu = new_menu()
    assert menu.windowFlags() & Qt.WindowType.NoDropShadowWindowHint
    assert menu.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)


def test_menu_uses_tokens(qapp) -> None:
    from src.ui.styles.theme import get_colors

    qss = new_menu().styleSheet()
    assert get_colors()["bg_elevated"] in qss
    assert get_colors()["border_strong"] in qss


def test_menu_is_stock_qmenu_and_close_only_hides() -> None:
    """隔离验证确切类型及非模态的显示→隐藏转换，不声称动态证明 exec() 返回。

    旧自研菜单靠 destroyed 结束 exec()，但 close() 只隐藏、不销毁。
    按工厂契约要求确切的 QMenu 类型，排除覆盖 exec() 的子类。
    在独立进程中用 show()/close() 验证生命周期，避免共享 QApplication 的
    累积状态；不调用 exec()、app.exec() 或 processEvents()（ERRORS #039）。
    """
    import os
    import subprocess
    import sys
    from pathlib import Path
    from textwrap import dedent

    result = subprocess.run(
        [sys.executable, "-c", dedent("""\
            from PySide6.QtWidgets import QApplication, QMenu

            from src.ui.widgets.menu import add_action, new_menu

            app = QApplication([])
            menu = new_menu()
            add_action(menu, "随便", lambda checked=False: None)
            assert type(menu) is QMenu, "工厂必须返回标准 QMenu，而非子类"
            actions = menu.actions()
            assert actions, "显示前菜单必须包含动作"
            try:
                menu.show()
                assert menu.isVisible(), "必须先显示菜单，才能验证隐藏转换"
                menu.close()
                assert not menu.isVisible(), "close() 必须隐藏已显示的菜单"
                assert menu.actions() == actions, "close() 后菜单及动作必须仍存在"
            finally:
                menu.close()
        """)],
        cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_action_callback_is_invoked(qapp) -> None:
    menu = new_menu()
    calls: list[str] = []
    add_action(menu, "编辑", lambda checked=False: calls.append("edit"))
    add_action(menu, "删除", lambda checked=False: calls.append("delete"))
    add_separator(menu)

    actions = menu.actions()
    assert [a.text() for a in actions] == ["编辑", "删除", ""]   # 分隔符无文案
    assert [a.isSeparator() for a in actions] == [False, False, True]
    assert calls == []
    actions[0].trigger()
    assert calls == ["edit"]
    actions[1].trigger()
    assert calls == ["edit", "delete"]


@pytest.mark.parametrize(
    ("options", "is_checkable", "initial_checked"),
    [
        pytest.param({}, False, False, id="defaults"),
        pytest.param({"checkable": True}, True, False, id="default-unchecked"),
        pytest.param({"checked": True}, False, False, id="default-non-checkable"),
        pytest.param({"checkable": True, "checked": True}, True, True, id="checked"),
        pytest.param({"checkable": True, "checked": False}, True, False, id="unchecked"),
        pytest.param(
            {"checkable": False, "checked": True}, False, False,
            id="non-checkable-checked-ignored",
        ),
        pytest.param(
            {"checkable": False, "checked": False}, False, False,
            id="non-checkable-unchecked",
        ),
    ],
)
def test_checkable_action_carries_state(
    qapp, options: dict[str, bool], is_checkable: bool, initial_checked: bool,
) -> None:
    menu = new_menu()
    calls: list[bool] = []

    def on_triggered(checked: bool) -> None:
        calls.append(checked)

    add_action(menu, "全部课程", on_triggered, **options)
    action = menu.actions()[0]
    assert action.isCheckable() is is_checkable
    assert action.isChecked() is initial_checked
    assert calls == []

    expected_states = [not initial_checked, initial_checked] if is_checkable else [False, False]
    for count, expected_checked in enumerate(expected_states, start=1):
        action.trigger()
        assert action.isCheckable() is is_checkable
        assert action.isChecked() is expected_checked
        assert calls == expected_states[:count]
        assert all(type(value) is bool for value in calls)


def test_data_round_trip(qapp) -> None:
    """课程菜单靠 data() 携带动作类型与参数，必须能原样取回。"""
    menu = new_menu()
    add_action(menu, "修改课程名称", data=("rename", "c_001"))
    assert menu.actions()[0].data() == ("rename", "c_001")


def test_course_context_menu_actions(qapp) -> None:
    """课程右键菜单的条目与 data 标签（原先因为 exec 不返回而全部失效）。"""
    from src.ui.widgets.course_table import build_course_context_menu

    menu = build_course_context_menu({"id": "c_001", "name": "高等数学"})
    assert isinstance(menu, QMenu)
    actions = menu.actions()
    texts = [a.text() for a in actions]
    assert texts[:3] == ["修改课程名称", "删除这门课", "查看关于这门课的事项"]
    # 第 4 项是「会点名」开关（默认未开启 → 显示"开启…"）
    assert texts[3] == "开启点名提醒（提前 30 分钟）"
    assert len(actions) == 4
    assert [a.data() for a in actions] == [
        ("rename", "c_001"),
        ("delete", "c_001"),
        ("view_tasks", "高等数学"),
        ("toggle_attendance", "c_001"),
    ]


def test_course_context_menu_attendance_label_flips(qapp) -> None:
    """已开启点名的课 → 菜单项变成"关闭点名提醒"（标签按状态翻转）。"""
    from src.ui.widgets.course_table import build_course_context_menu

    menu = build_course_context_menu(
        {"id": "c_001", "name": "高等数学", "reminders": {"attendance": True}})
    assert menu.actions()[3].text() == "关闭点名提醒"
    assert menu.actions()[3].data() == ("toggle_attendance", "c_001")


@pytest.mark.parametrize("attendance_on", [False, True], ids=["enable", "disable"])
def test_course_context_menu_attendance_trigger_persists(
    qapp, tmp_path, monkeypatch, attendance_on: bool,
) -> None:
    """菜单选择经真实课程表和面板控制器切换提醒，并能从独立模型回读。"""
    from types import SimpleNamespace
    from unittest.mock import Mock

    from PySide6.QtCore import QPoint

    from src.models.course import CourseModel
    from src.ui.panels.course_panel import CoursePanel
    from src.ui.widgets import course_table

    path = tmp_path / "courses.json"
    courses = CourseModel(path)
    course_id = courses.add_course({
        "id": "c_001", "name": "高等数学", "day_of_week": 1,
        "reminders": {"attendance": attendance_on},
    })
    courses.add_course({"id": "c_002", "name": "线性代数", "day_of_week": 2})
    assert courses.save()
    untouched_course = courses.courses[1]
    dm = SimpleNamespace(courses=courses, data_changed=Mock())
    refresh = Mock()
    # 隔离周视图刷新；保留真实菜单分发、信号接线、控制器和磁盘保存。
    monkeypatch.setattr(CoursePanel, "_refresh", refresh)
    panel = CoursePanel(dm)
    refresh.reset_mock()
    table = panel.table
    index = table.model().index(0, 0)
    monkeypatch.setattr(table, "indexAt", lambda _pos: index)
    table._cell_courses[(0, 0)] = courses.courses[0]
    selected = []

    def choose_attendance(menu):
        actions = [
            action for action in menu.actions()
            if action.data() == ("toggle_attendance", course_id)
        ]
        assert len(actions) == 1
        action = actions[0]
        assert action.text() == (
            "关闭点名提醒" if attendance_on else "开启点名提醒（提前 30 分钟）"
        )
        # 替代模态弹出：触发真实 QAction，再将所选动作交还生产分发逻辑。
        action.trigger()
        selected.append(action.data())
        return action

    monkeypatch.setattr(course_table, "show_at_cursor", choose_attendance)
    table._open_menu_at(QPoint())

    assert selected == [("toggle_attendance", course_id)]
    expected = {"attendance": not attendance_on, "lead_minutes": 30}
    assert courses.courses[0]["reminders"] == expected
    reloaded = CourseModel(path)
    assert reloaded.courses[0]["reminders"] == expected
    assert reloaded.courses[1] == untouched_course
    dm.data_changed.emit.assert_called_once_with("course")
    refresh.assert_called_once_with()
    reopened_menu = course_table.build_course_context_menu(reloaded.courses[0])
    assert reopened_menu.actions()[3].text() == (
        "开启点名提醒（提前 30 分钟）" if attendance_on else "关闭点名提醒"
    )
