# ruff: noqa: ANN002, ANN201, ANN202
"""Render scenario regressions; execution is pending host verification."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest


def _schedule_view():
    category = SimpleNamespace(value="life")
    category._pick = Mock(side_effect=lambda value: setattr(category, "value", value))
    view = SimpleNamespace(_category_filter=category, view_mode="week", _stack=Mock())

    def set_mode(mode):
        view.view_mode = mode
        view._stack.currentIndex.return_value = {"day": 0, "week": 1}[mode]

    view._set_mode = Mock(side_effect=set_mode)
    set_mode("week")
    view._build_slot_data = Mock(side_effect=lambda *args: {
        1: [{"type": kind} for kind in {
            "all": ("course", "plan"), "study": ("course",), "life": ("plan",),
        }[category.value]],
    })
    return view


def _panel_stack(ui, state):
    from PySide6.QtCore import QPoint, QRect

    panels = [Mock() for _key in ui.PANELS]
    stack = Mock()
    for widget in [stack, *panels]:
        widget.rect.side_effect = lambda: QRect(QPoint(), state["size"])
        widget.mapTo.return_value = QPoint()
        widget.findChildren.return_value = []
        widget.isVisible.return_value = True
    stack.currentIndex.side_effect = lambda: state["index"]
    stack.currentWidget.side_effect = lambda: panels[state["index"]]
    return stack, panels


@pytest.fixture
def render_state(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QPoint, QRect, QSize

    from scripts import ui_render as ui

    renderer = object.__new__(ui._Renderer)
    state = {"size": QSize(*ui.WIDE), "index": 1, "bar": 7, "theme": "light"}
    view = _schedule_view()
    inventory = SimpleNamespace(_expanded_items={"preserved"}, _refresh=Mock())
    bar = Mock()
    bar.value.side_effect = lambda: state["bar"]
    bar.maximum.return_value = 100
    bar.setValue.side_effect = lambda value: state.update(bar=value)
    scroll = Mock(spec=ui.QScrollArea)
    scroll.verticalScrollBar.return_value = bar
    settings = Mock()
    settings.layout.return_value.itemAt.return_value.widget.return_value = scroll
    stack, panels = _panel_stack(ui, state)
    workspace = SimpleNamespace(
        _panel_map={key: index for index, key in enumerate(ui.PANELS)},
        _stack=stack, _schedule_view=view, _inventory_panel=inventory,
        _settings_panel=settings,
    )
    workspace.switch_to = Mock(side_effect=lambda key: state.update(index=workspace._panel_map[key]))
    renderer.mw = Mock()
    renderer.mw._workspace = workspace
    renderer.mw.size.side_effect = lambda: QSize(state["size"])
    renderer.mw.rect.side_effect = lambda: QRect(QPoint(), state["size"])
    renderer.mw.resize.side_effect = lambda *size: state.update(
        size=QSize(size[0]) if len(size) == 1 else QSize(*size))
    renderer.mw._switch_theme.side_effect = lambda mode: state.update(theme=mode)
    monkeypatch.setattr(ui.theme, "get_mode", lambda: state["theme"])
    renderer.dm = SimpleNamespace(inventory=SimpleNamespace(items=[
        {"id": "long", "name": ui.LONG_ITEM},
        {"id": "tags", "name": "普通抽纸"},
        {"id": "membership", "name": "QQ音乐会员"},
    ]))
    renderer.shots = 0
    renderer.settle = Mock()
    renderer.app = Mock()

    def capture(*args):
        renderer.shots += 1

    renderer.capture = Mock(side_effect=capture)
    return SimpleNamespace(ui=ui, renderer=renderer, state=state, workspace=workspace,
                           view=view, inventory=inventory, bar=bar, panels=panels)


@pytest.mark.parametrize("key", ["schedule", "inventory", "settings"])
def test_panel_failure_restores_the_complete_scene(render_state, key):
    env = render_state
    env.renderer.capture.side_effect = RuntimeError("capture failed")

    with pytest.raises(RuntimeError, match="capture failed"):
        env.renderer._run_panel("light", key)

    assert env.state["index"] == 1
    assert env.view.view_mode == "week"
    assert env.view._category_filter.value == "life"
    assert env.inventory._expanded_items == {"preserved"}
    assert env.state["bar"] == 7


def test_inventory_baselines_match_across_themes_and_use_fixture_identity(render_state):
    env = render_state
    scenes = []

    def capture(name):
        scenes.append((name, set(env.inventory._expanded_items)))
        env.renderer.shots += 1

    env.renderer.capture.side_effect = capture
    for mode in ("light", "dark"):
        env.renderer._run_panel(mode, "inventory")

    assert scenes == [("light-inventory", set()), ("light-inventory-expanded", {"long"}),
                      ("dark-inventory", set()), ("dark-inventory-expanded", {"long"})]
    assert env.inventory._expanded_items == {"preserved"}


def test_panel_switch_noop_is_reported(render_state):
    env = render_state
    env.workspace.switch_to.side_effect = None

    with pytest.raises(RuntimeError, match="Panel switch"):
        env.renderer._run_panel("light", "settings")

    env.renderer.capture.assert_not_called()


def test_missing_settings_scroll_is_reported(render_state):
    env = render_state
    env.workspace._settings_panel.layout.return_value.itemAt.return_value.widget.return_value = None

    with pytest.raises(RuntimeError, match="settings scroll"):
        env.renderer._run_panel("light", "settings")

    env.renderer.capture.assert_not_called()


def test_filter_leaking_study_content_into_life_is_rejected(render_state):
    env = render_state
    env.view._build_slot_data.side_effect = None
    env.view._build_slot_data.return_value = {1: [{"type": "course"}, {"type": "plan"}]}

    with pytest.raises(RuntimeError, match="filter"):
        env.renderer._assert_filter("life")


def test_new_registered_panel_requires_explicit_coverage(render_state):
    env = render_state
    env.workspace._panel_map["new-panel"] = 10

    with pytest.raises(RuntimeError, match="coverage"):
        env.renderer.run_panels()

    env.renderer.capture.assert_not_called()


def test_theme_switch_noop_is_reported(render_state):
    env = render_state
    env.renderer.mw._switch_theme.side_effect = None

    with pytest.raises(RuntimeError, match="Theme switch"):
        env.renderer._apply_theme("dark")

    assert env.state["theme"] == "light"


def test_schedule_mode_noop_is_reported(render_state):
    env = render_state
    env.view._set_mode.side_effect = None

    with pytest.raises(RuntimeError, match="Schedule mode"):
        env.renderer._run_panel("light", "schedule")

    env.renderer.capture.assert_not_called()


def test_panel_failure_does_not_skip_other_panels_or_theme(render_state):
    env = render_state
    count = 2 * len(env.ui.PANELS)
    env.renderer._run_panel = Mock(side_effect=[ValueError("broken panel"), *([None] * (count - 1))])
    env.renderer._run_narrow = Mock()

    with pytest.raises(RuntimeError, match="broken panel"):
        env.renderer.run_panels()

    assert env.renderer._run_panel.call_count == count
    assert env.renderer._run_narrow.call_count == 2


@pytest.mark.parametrize("failure", ["resize", "viewport", "capture", "none"])
def test_narrow_checks_actual_geometry_and_always_restores_state(render_state, failure, capsys):
    from PySide6.QtCore import QPoint

    env = render_state
    previous_size = env.renderer.mw.size()
    if failure == "resize":
        env.renderer.mw.resize.side_effect = None
    if failure == "viewport":
        env.workspace._stack.mapTo.return_value = QPoint(5000, 5000)
    if failure == "capture":
        env.renderer.capture.side_effect = RuntimeError("capture failed")

    if failure == "none":
        env.renderer._run_narrow("light")
        assert "NARROW_COVERAGE" in capsys.readouterr().out
        assert env.renderer.shots == len(env.ui.NARROW_PANELS) + 1
    else:
        with pytest.raises(RuntimeError, match=r"Narrow|viewport|capture"):
            env.renderer._run_narrow("light")

    assert env.renderer.mw.size() == previous_size
    assert env.state["index"] == 1
    assert env.view.view_mode == "week"
    assert env.view._category_filter.value == "life"
    assert env.inventory._expanded_items == {"preserved"}


def test_narrow_checks_visible_scroll_viewport_bounds(render_state):
    from PySide6.QtCore import QPoint, QRect

    env = render_state
    scroll = Mock()
    scroll.isVisible.return_value = True
    viewport = scroll.viewport.return_value
    viewport.rect.return_value = QRect(0, 0, 100, 100)
    viewport.mapTo.return_value = QPoint(5000, 5000)
    for panel in env.panels:
        panel.findChildren.return_value = [scroll]

    with pytest.raises(RuntimeError, match="viewport clipped"):
        env.renderer._run_narrow("light")

    assert env.state["size"].width() == env.ui.WIDE[0]
    env.renderer.capture.assert_not_called()


@pytest.mark.parametrize("failure", [False, True])
def test_snap_only_captures_bound_dialog_and_closes_it_on_failure(render_state, failure):
    from PySide6.QtCore import QSize

    env = render_state
    target, unrelated = Mock(), Mock()
    target.isVisible.return_value = True
    target.size.return_value = QSize(100, 100)
    env.renderer._dialog_target = target
    env.renderer.app.topLevelWidgets.return_value = [unrelated, target]
    if failure:
        env.renderer.capture.side_effect = RuntimeError("capture failed")
        with pytest.raises(RuntimeError, match="capture failed"):
            env.renderer._snap_and_close("dialog-tags")
    else:
        env.renderer._snap_and_close("dialog-tags")

    env.renderer.capture.assert_called_once_with("dialog-tags", target)
    target.reject.assert_called_once_with()
    target.deleteLater.assert_called_once_with()
    unrelated.reject.assert_not_called()
    unrelated.close.assert_not_called()
    unrelated.deleteLater.assert_not_called()
    assert env.renderer._dialog_target is None


def test_snap_without_bound_target_reports_failure(render_state):
    with pytest.raises(RuntimeError, match="target"):
        render_state.renderer._snap_and_close("missing")
    render_state.renderer.capture.assert_not_called()


@pytest.mark.parametrize("failure", [False, True])
def test_modal_exec_returns_after_success_or_capture_failure(render_state, qapp, failure):
    from PySide6.QtWidgets import QWidget

    from src.ui.panels import inventory_dialogs

    env = render_state
    window = QWidget()
    env.renderer.mw = window
    env.renderer.app = qapp
    env.renderer.settle = env.ui._Renderer.settle.__get__(env.renderer)
    original_information = env.ui.QMessageBox.information
    if failure:
        env.renderer.capture.side_effect = RuntimeError("capture failed")

    def call():
        return inventory_dialogs.edit_tags_dialog(window, Mock(), {"id": "tags", "name": "fixture"})

    try:
        if failure:
            with pytest.raises(RuntimeError, match="capture failed"):
                env.renderer._run_modal("dialog-tags", call)
        else:
            env.renderer._run_modal("dialog-tags", call)
            assert env.renderer.shots == 1
        assert env.renderer._dialog_target is None
        assert env.ui.QMessageBox.information is original_information
    finally:
        window.deleteLater()


def test_modal_that_never_appears_reports_failure_and_restores_patch(render_state):
    env = render_state
    original_information = env.ui.QMessageBox.information

    with pytest.raises(RuntimeError, match="No dialog capture"):
        env.renderer._run_modal("missing", lambda: None)

    assert env.ui.QMessageBox.information is original_information


@pytest.mark.parametrize("failure", ["hidden", "callback", "readiness"])
def test_modal_deadline_survives_readiness_and_capture_callback_errors(
        render_state, monkeypatch, failure):
    from PySide6.QtCore import QSize

    from src.ui.panels import inventory_dialogs

    env = render_state
    target, poll, deadline = Mock(), Mock(), Mock()
    target.size.return_value = QSize(100, 100)
    target.isVisible.return_value = failure != "hidden"
    builder = Mock(return_value=target)
    monkeypatch.setattr(inventory_dialogs, "DialogShell", builder)
    monkeypatch.setattr(env.ui, "QTimer", Mock(side_effect=[poll, deadline]))
    if failure == "callback":
        env.renderer._snap_and_close = Mock(side_effect=RuntimeError("callback failed"))
    if failure == "readiness":
        target.isVisible.side_effect = RuntimeError("readiness failed")
    original_information = env.ui.QMessageBox.information

    def call():
        inventory_dialogs.DialogShell()
        poll.timeout.connect.call_args.args[0]()
        deadline.timeout.connect.call_args.args[0]()

    expected = {"hidden": "deadline exceeded", "callback": "callback failed",
                "readiness": "readiness failed"}[failure]
    with pytest.raises(RuntimeError, match=expected):
        env.renderer._run_modal("deadline-test", call)

    assert target.reject.call_count >= 1
    deadline.start.assert_called_once_with(env.ui.DIALOG_TIMEOUT_MS)
    deadline.setSingleShot.assert_called_once_with(True)
    for timer in (poll, deadline):
        timer.stop.assert_called()
        timer.deleteLater.assert_called_once_with()
    assert env.renderer._dialog_target is None
    assert inventory_dialogs.DialogShell is builder
    assert env.ui.QMessageBox.information is original_information


def test_nonmodal_show_failure_still_cleans_bound_dialog(render_state):
    env = render_state
    target = Mock()
    target.show.side_effect = RuntimeError("show failed")

    with pytest.raises(RuntimeError, match="show failed"):
        env.renderer._show_dialog("ordinary", lambda: target)

    target.reject.assert_called_once_with()
    target.deleteLater.assert_called_once_with()
    assert env.renderer._dialog_target is None


def test_dialog_arguments_match_seeded_fixtures_after_item_reordering(render_state, monkeypatch):
    from src.ui.panels import inventory_dialogs
    from src.ui.widgets import course_detail_dialog

    env = render_state
    env.renderer.dm.inventory.items.reverse()
    env.renderer._show_dialog = Mock()
    env.renderer._run_modal = Mock()
    course, tags, membership = Mock(), Mock(), Mock()
    monkeypatch.setattr(course_detail_dialog, "CourseDetailDialog", course)
    monkeypatch.setattr(inventory_dialogs, "edit_tags_dialog", tags)
    monkeypatch.setattr(inventory_dialogs, "edit_membership_dialog", membership)

    env.renderer.run_dialogs()
    ordinary = {call.args[0]: call.args[1] for call in env.renderer._show_dialog.call_args_list}
    assert set(ordinary) == {"dialog-semester", "dialog-habit", "dialog-exam",
                             "dialog-weather", "dialog-course"}
    ordinary["dialog-course"]()
    course.assert_called_once_with(env.renderer.dm, env.ui.LONG_COURSE)
    for call in env.renderer._run_modal.call_args_list:
        call.args[1]()

    tags.assert_called_once_with(env.renderer.mw, env.renderer.dm,
                                 env.renderer._fixture_item(env.ui.TAGS_ITEM))
    membership.assert_called_once_with(env.renderer.mw, env.renderer.dm,
                                       env.renderer._fixture_item(env.ui.MEMBERSHIP_ITEM))


def test_dialog_failure_still_reports_all_remaining_cases(render_state):
    env = render_state
    env.renderer._show_dialog = Mock(side_effect=[RuntimeError("first dialog failed"), None, None, None, None])
    env.renderer._run_modal = Mock()

    with pytest.raises(RuntimeError, match="first dialog failed"):
        env.renderer.run_dialogs()

    assert env.renderer._show_dialog.call_count == 5
    assert env.renderer._run_modal.call_count == 2
