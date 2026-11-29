# ruff: noqa: ANN003, ANN201, ANN202
"""Offline walkthrough regressions; pending host pytest/PySide6 verification."""

import ast
import sys
import time
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from copy import deepcopy
from math import isfinite
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest


@pytest.fixture
def walkthrough():
    """Load definitions only: importing the script creates a global sandbox."""
    source = Path(__file__).resolve().parents[1] / "scripts" / "ui_walkthrough.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    names = {
        "ScriptedProvider", "check", "patch_modals", "_modal_scope", "_unexpected_modal",
        "walk_panels", "_wait_for_ui", "_panel_ready", "_sidebar_ready", "_schedule_ready",
    }
    definitions = [node for node in tree.body
                   if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in names]
    constants = [node for node in tree.body if isinstance(node, ast.Assign)
                 and any(isinstance(target, ast.Name)
                         and target.id in {"_EXPECTED_PANELS", "UI_READY_TIMEOUT"}
                         for target in node.targets)]
    methods = (
        "exec", "information", "warning", "question", "critical", "about", "aboutQt",
        "getText", "getMultiLineText", "getInt", "getDouble", "getItem",
        "getOpenFileName", "getOpenFileNames", "getSaveFileName", "getExistingDirectory",
        "getOpenFileUrl", "getOpenFileUrls", "getSaveFileUrl", "getExistingDirectoryUrl",
    )
    owners = {name: SimpleNamespace(**{method: Mock(name=f"{name}.{method}") for method in methods})
              for name in ("QMessageBox", "QDialog", "QMenu", "QInputDialog", "QFileDialog")}
    owners["QMessageBox"].StandardButton = SimpleNamespace(Ok=1, Yes=2, No=3)
    namespace = dict(owners, CHECKS=[], QApplication=SimpleNamespace(processEvents=Mock()),
                     sys=sys, time=time, Iterator=Iterator, ExitStack=ExitStack,
                     contextmanager=contextmanager, deepcopy=deepcopy, isfinite=isfinite, patch=patch)
    exec(  # noqa: S102
        compile(ast.Module(body=constants + definitions, type_ignores=[]), str(source), "exec"),
        namespace)
    return namespace


@pytest.mark.parametrize("replies,error", [([], ValueError), (["ok", None], TypeError),
                                         (None, TypeError), ("reply", TypeError)])
def test_provider_rejects_invalid_presets(walkthrough, replies, error):
    with pytest.raises(error):
        walkthrough["ScriptedProvider"](replies)


def _request(provider, **overrides):
    request = dict(system_prompt="system", messages=[{"role": "user", "content": "hello"}],
                   model="offline-model", max_tokens=128, temperature=0.3)
    request.update(overrides)
    return provider.chat(**request)


def test_provider_freezes_replies_and_refuses_unexpected_retry(walkthrough):
    replies = ["first", "second"]
    provider = walkthrough["ScriptedProvider"](replies)
    replies[0] = "changed"
    replies.clear()
    assert _request(provider) == "first"
    assert _request(provider) == "second"
    with pytest.raises(RuntimeError, match="exhausted"):
        _request(provider)
    assert provider.calls == 2
    assert len(provider.requests) == 2
    assert provider._replies == ("first", "second")


def test_provider_records_a_deep_snapshot_of_every_request(walkthrough):
    provider = walkthrough["ScriptedProvider"](["one", "two"])
    messages = [{"role": "user", "content": [{"type": "text", "text": "original"}]}]
    expected = dict(system_prompt="custom prompt", messages=deepcopy(messages),
                    model="custom-model", max_tokens=256, temperature=0.7)
    assert _request(provider, **expected) == "one"
    expected_snapshot = deepcopy(expected)
    expected["messages"][0]["content"][0]["text"] = "changed"
    assert provider.requests == [expected_snapshot]
    assert _request(provider, messages=messages) == "two"
    assert provider.calls == len(provider.requests) == 2
    assert provider.requests[1]["messages"] == messages


@pytest.mark.parametrize("overrides", [
    {"system_prompt": None}, {"messages": {}}, {"model": ""}, {"model": 1},
    {"max_tokens": 0}, {"max_tokens": True}, {"temperature": float("inf")},
    {"temperature": float("nan")}, {"temperature": True}, {"temperature": "warm"},
])
def test_provider_diagnoses_bad_parameters_before_consuming_a_reply(walkthrough, overrides):
    provider = walkthrough["ScriptedProvider"](["unused"])
    with pytest.raises((TypeError, ValueError)):
        _request(provider, **overrides)
    assert provider.calls == 0
    assert provider.requests == []
    assert _request(provider) == "unused"


@pytest.mark.parametrize("answer", [2, 3])
def test_modal_scope_selects_confirmation_or_cancellation_and_restores(walkthrough, answer):
    box = walkthrough["QMessageBox"]
    originals = {name: getattr(box, name) for name in ("information", "warning", "question")}
    with walkthrough["_modal_scope"](answer):
        assert box.question(None, "title", "question") == answer
        assert box.information(None, "title", "message") == box.StandardButton.Ok
        assert box.warning(None, "title", "message") == box.StandardButton.Ok
    assert all(getattr(box, name) is original for name, original in originals.items())


def test_modal_scope_restores_every_exit_on_exception_and_nested_use(walkthrough):
    names = ("QMessageBox", "QDialog", "QMenu", "QInputDialog", "QFileDialog")
    originals = {name: vars(walkthrough[name]).copy() for name in names}
    with pytest.raises(RuntimeError, match="body failed"), walkthrough["_modal_scope"](2):
        with walkthrough["_modal_scope"](3):
            assert walkthrough["QMessageBox"].question() == 3
        assert walkthrough["QMessageBox"].question() == 2
        raise RuntimeError("body failed")
    for name, attributes in originals.items():
        assert vars(walkthrough[name]) == attributes


@pytest.mark.parametrize("owner,method", [
    ("QDialog", "exec"), ("QMenu", "exec"), ("QMessageBox", "exec"),
    ("QMessageBox", "critical"), ("QMessageBox", "about"), ("QMessageBox", "aboutQt"),
    ("QInputDialog", "getText"), ("QInputDialog", "getInt"),
    ("QFileDialog", "getOpenFileName"), ("QFileDialog", "getExistingDirectory"),
])
def test_undeclared_modals_fail_explicitly_instead_of_opening(walkthrough, owner, method):
    with walkthrough["_modal_scope"](), pytest.raises(RuntimeError, match="modal"):
        getattr(walkthrough[owner], method)()


@pytest.fixture
def navigation(walkthrough):
    expected = walkthrough["_EXPECTED_PANELS"]
    workspace = SimpleNamespace(_panel_map={key: index for index, key in enumerate(expected)},
                                _stack=Mock())
    panels = {key: Mock(name=key) for key in expected}
    sidebar = SimpleNamespace(_current_nav=None, _nav_items={key: Mock() for key in expected})
    for key, attribute in expected.items():
        setattr(workspace, attribute, panels[key])
        panels[key].isVisible.return_value = False
        panels[key].grab.return_value.isNull.return_value = False
        sidebar._nav_items[key].isChecked.return_value = False
    schedule = workspace._schedule_view
    schedule._view_mode = "day"
    day_container = Mock()
    day_container.isAncestorOf.side_effect = lambda widget: widget is schedule._content
    schedule.course_panel.isAncestorOf.return_value = False
    state = {"current": None, "mode_widget": day_container}
    workspace._stack.currentWidget.side_effect = lambda: state["current"]
    schedule._stack.currentWidget.side_effect = lambda: state["mode_widget"]

    def set_mode(mode):
        schedule._view_mode = mode
        state["mode_widget"] = schedule.course_panel if mode == "week" else day_container
        schedule.course_panel.isVisible.return_value = schedule.isVisible() and mode == "week"
        schedule._content.isVisible.return_value = schedule.isVisible() and mode == "day"

    def navigate(key):
        current = list(panels.values())[workspace._panel_map[key]]
        state["current"] = current
        sidebar._current_nav = key
        for name, panel in panels.items():
            panel.isVisible.return_value = panel is current
            sidebar._nav_items[name].isChecked.return_value = name == key
        set_mode(schedule._view_mode)

    def settle(predicate):
        walkthrough["QApplication"].processEvents()
        return bool(predicate())

    schedule._set_mode.side_effect = set_mode
    walkthrough["_wait_for_ui"] = settle
    window = SimpleNamespace(_workspace=workspace, _sidebar=sidebar,
                             _on_sidebar_nav=Mock(side_effect=navigate))
    return window, panels, state


def _checks(walkthrough):
    return {name: ok for name, ok, _detail in walkthrough["CHECKS"]}


def test_navigation_checks_real_panels_and_returns_to_visible_schedule(walkthrough, navigation):
    window, panels, state = navigation
    walkthrough["walk_panels"](window)
    assert walkthrough["CHECKS"]
    assert all(_checks(walkthrough).values())
    assert state["current"] is panels["schedule"]
    assert panels["schedule"]._set_mode.call_args_list[-1].args == ("day",)
    assert window._on_sidebar_nav.call_args_list[-1].args == ("schedule",)


def test_navigation_rejects_a_self_consistent_but_wrong_index_map(walkthrough, navigation):
    window, _panels, _state = navigation
    mapping = window._workspace._panel_map
    mapping["tasks"], mapping["exams"] = mapping["exams"], mapping["tasks"]
    walkthrough["walk_panels"](window)
    assert not _checks(walkthrough)["nav/tasks"]
    assert not _checks(walkthrough)["nav/exams"]


def test_navigation_rejects_missing_coverage_and_noop_switch(walkthrough, navigation):
    window, _panels, _state = navigation
    window._workspace._panel_map.pop("tasks")
    window._on_sidebar_nav.side_effect = None
    walkthrough["walk_panels"](window)
    assert not _checks(walkthrough)["nav/coverage"]
    assert not _checks(walkthrough)["nav/tasks"]


def test_navigation_rejects_stale_sidebar_and_empty_render(walkthrough, navigation):
    window, panels, _state = navigation
    window._sidebar._nav_items["tasks"].isChecked.side_effect = lambda: False
    panels["tasks"].grab.return_value.isNull.return_value = True
    walkthrough["walk_panels"](window)
    assert not _checks(walkthrough)["nav/tasks/sidebar"]
    assert not _checks(walkthrough)["nav/tasks/render"]


def test_schedule_rejects_noop_mode_switch(walkthrough, navigation):
    window, panels, _state = navigation
    panels["schedule"]._set_mode.side_effect = None
    walkthrough["walk_panels"](window)
    assert not _checks(walkthrough)["schedule/week"]


def test_schedule_rejects_hidden_parent(walkthrough, navigation):
    window, panels, _state = navigation
    panels["schedule"].isVisible.side_effect = lambda: False
    walkthrough["walk_panels"](window)
    assert not _checks(walkthrough)["schedule/week"]
    assert not _checks(walkthrough)["schedule/day"]


def test_navigation_reports_queued_errors_and_restores_exception_hook(walkthrough, navigation):
    window, _panels, _state = navigation
    previous = sys.excepthook
    walkthrough["QApplication"].processEvents.side_effect = lambda: sys.excepthook(
        RuntimeError, RuntimeError("queued failure"), None)
    walkthrough["walk_panels"](window)
    assert not _checks(walkthrough)["nav/queued-errors"]
    assert sys.excepthook is previous
    assert any("queued failure" in detail for _name, _ok, detail in walkthrough["CHECKS"])


def test_ui_wait_pumps_events_until_ready_without_sleep(walkthrough, monkeypatch):
    events = walkthrough["QApplication"].processEvents
    monkeypatch.setattr(time, "monotonic", lambda: 0.0)
    sleep = Mock(side_effect=AssertionError("unexpected sleep"))
    monkeypatch.setattr(time, "sleep", sleep)
    assert walkthrough["_wait_for_ui"](lambda: events.call_count >= 2)
    assert events.call_count >= 2
    sleep.assert_not_called()


def test_ui_wait_has_a_deterministic_deadline(walkthrough, monkeypatch):
    ticks = iter((0.0, walkthrough["UI_READY_TIMEOUT"] + 1.0))
    monkeypatch.setattr(time, "monotonic", lambda: next(ticks))
    assert not walkthrough["_wait_for_ui"](lambda: False)
    assert walkthrough["QApplication"].processEvents.call_count == 1


def test_ui_wait_rejects_readiness_after_the_deadline(walkthrough, monkeypatch):
    ticks = iter((0.0, 0.0, walkthrough["UI_READY_TIMEOUT"] + 1.0))
    monkeypatch.setattr(time, "monotonic", lambda: next(ticks))
    assert not walkthrough["_wait_for_ui"](lambda: True)
    assert walkthrough["QApplication"].processEvents.call_count == 2
