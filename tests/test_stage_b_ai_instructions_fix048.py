# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""Regression coverage for fix-048 parser contracts; host validation required."""

import pytest

from src.services.ai_instructions import InstructionParser

COMMAND = "python scripts/actions.py status"


def _block(count: int = 1, language: str = "sh") -> str:
    return f"```{language}\n" + "\n".join([COMMAND] * count) + "\n```"


def test_legacy_parse_has_only_per_call_limits() -> None:
    commands = _block(9)
    assert [len(InstructionParser.parse(commands)) for _ in range(4)] == [8, 8, 8, 8]


def test_budgeted_consumer_keeps_cross_turn_report() -> None:
    already = 0
    counts = []
    for _ in range(4):
        parsed = InstructionParser.parse_result(_block(8), already=already)
        counts.append(len(parsed.commands))
        already += len(parsed.commands)
    assert counts == [8, 8, 8, 0]
    assert already == 24
    assert parsed.dropped_over_request == 8
    assert parsed.report()


@pytest.mark.parametrize("field", ["per_turn", "per_request"])
@pytest.mark.parametrize("value", [1.5, 8.0, "8", None, True, float("inf"), float("nan")])
def test_non_integer_command_budgets_are_rejected(field, value) -> None:
    with pytest.raises(TypeError, match="budgets must be integers"):
        InstructionParser.parse_result(_block(), **{field: value})


@pytest.mark.parametrize("per_turn,per_request", [(0, 24), (-1, 24), (8, 0), (8, -1)])
def test_non_positive_integer_budgets_leave_no_commands(per_turn, per_request) -> None:
    parsed = InstructionParser.parse_result(
        _block(), per_turn=per_turn, per_request=per_request)
    assert parsed.commands == []
    assert parsed.truncated


@pytest.mark.parametrize("language", ["sh", "bash", "shell", "console", "zsh"])
@pytest.mark.parametrize("closed", [True, False])
@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_complete_fence_labels_preserve_commands(language, closed, newline) -> None:
    text = f"```{language} \t{newline}{COMMAND}"
    if closed:
        text += f"{newline}```"
    parsed = InstructionParser.parse_result(text)
    assert parsed.commands == [COMMAND]
    assert parsed.dropped_invalid == []


@pytest.mark.parametrize("language", ["shellfish", "shx", "bashful", "zsh-extra", "sh python"])
def test_language_prefixes_are_not_executable_fences(language) -> None:
    parsed = InstructionParser.parse_result(_block(language=language))
    assert parsed.commands == []
    assert parsed.blocks == 0
