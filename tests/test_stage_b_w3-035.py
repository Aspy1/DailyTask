# ruff: noqa: ANN201
"""Regression coverage for protocol text being mistaken for an attempted call."""

import pytest

from src.services.ai_loop_guards import _continuation_nudge, _looks_like_tool_call

DSML_CALL = '<｜｜DSML｜｜ invoke name="add_item">'


@pytest.mark.parametrize("reply", [
    'The attribute invoke name="add_item" is part of the format.',
    f"Example: {DSML_CALL}",
    f"`{DSML_CALL}`",
    f'"{DSML_CALL}"',
    f"> {DSML_CALL}",
    f"```text\n{DSML_CALL}\n```",
    f"~~~xml\n{DSML_CALL}\n~~~",
    "The markers <｜ and ｜> are delimiters.",
    "<｜assistant｜>This is ordinary text.",
    "<tool_callback>This is a different tag.</tool_callback>",
])
def test_protocol_examples_do_not_request_another_turn(reply):
    assert _looks_like_tool_call(reply) is False
    assert _continuation_nudge(reply, False) is None


@pytest.mark.parametrize("reply", [
    DSML_CALL,
    f" \n\t{DSML_CALL}",
    '<｜DSML｜invoke name="add_item">',
    '<|DSML|invoke name="add_item">',
    '<||DSML|| invoke name="add_item">',
    '<｜dsml｜ INVOKE NAME = "add_item">',
    f"<｜DSML｜function_calls>\n{DSML_CALL}",
    '<tool_call>{"name": "add_item", "arguments": {}}</tool_call>',
    '<TOOL_CALL>{"name": "add_item"}</TOOL_CALL>',
    '<function_calls><invoke name="add_item"></invoke></function_calls>',
    '<INVOKE NAME="add_item">',
])
def test_actual_protocol_output_requests_format_correction(reply):
    assert _looks_like_tool_call(reply) is True
    note = _continuation_nudge(reply, False)
    assert note is not None
    assert "```sh" in note
    assert "scripts/actions.py" in note


def test_tool_format_correction_still_retries_only_once():
    assert _continuation_nudge(DSML_CALL, False, empty_retries=1) is None
