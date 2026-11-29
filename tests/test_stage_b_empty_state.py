# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""Regression coverage for fix-018 / A05-0022 (host verification required)."""

from src.ui.widgets.empty_state import empty_state
from src.ui.widgets.rounded_button import RoundedButton


def test_empty_state_omits_action_without_callback(qapp) -> None:
    widget = empty_state("Empty", "No entries", action_text="Add")
    assert widget.findChildren(RoundedButton) == []


def test_empty_state_calls_action_once_without_signal_arguments(qapp) -> None:
    calls = []
    widget = empty_state("Empty", "No entries", "Add", lambda: calls.append(True))
    buttons = widget.findChildren(RoundedButton)
    assert len(buttons) == 1
    buttons[0].click()
    assert calls == [True]


def test_empty_state_omits_callback_without_action_text(qapp) -> None:
    calls = []
    widget = empty_state("Empty", "No entries", on_action=lambda: calls.append(True))
    assert widget.findChildren(RoundedButton) == []
    assert calls == []
