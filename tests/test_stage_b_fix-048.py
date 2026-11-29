# ruff: noqa: ANN201, ANN202
# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""Regression coverage for fix-048; execution requires the host environment."""

from types import SimpleNamespace

import pytest

from src.services.ai_instructions import InstructionParser
from src.ui.panels import task_detail_dialog as tdd

COMMAND = "python scripts/actions.py status"


def _block(count=1, language="sh"):
    return f"```{language}\n" + "\n".join([COMMAND] * count) + "\n```"


def test_legacy_parse_is_per_call_and_budgeted_api_keeps_reports() -> None:
    assert [len(InstructionParser.parse(_block(9))) for _ in range(4)] == [8] * 4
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
@pytest.mark.parametrize("value", [1.5, 8.0, "8", None, True, False, float("inf"), float("nan")])
def test_non_integer_budgets_are_rejected(field, value) -> None:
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


@pytest.fixture
def dm_stub():
    return SimpleNamespace(attachments=SimpleNamespace(resolve=lambda *_args: None))


@pytest.mark.parametrize("raw", [None, 1, True, 1.5, "bad", {"stored_name": "a.txt"}, (1,)])
def test_invalid_attachment_containers_create_empty_drafts(qapp, dm_stub, raw) -> None:
    task = {"id": "t_001", "title": "Draft", "attachments": raw}
    dialog = tdd.TaskDetailDialog(dm_stub, task)
    assert dialog._entries == []
    assert dialog._original_entries == []
    assert task["attachments"] is raw


def test_valid_attachment_entries_are_filtered_and_copied(qapp, dm_stub) -> None:
    entry = {"stored_name": "a.txt", "name": "Original", "size": 1024}
    task = {"id": "t_001", "attachments": [entry, None, "bad", {"name": "missing"}]}
    dialog = tdd.TaskDetailDialog(dm_stub, task)
    assert dialog._entries == [entry]
    assert dialog._original_entries == [entry]
    assert dialog._entries[0] is not entry
    assert dialog._original_entries[0] is not dialog._entries[0]
    dialog._entries[0]["name"] = "Changed"
    assert entry["name"] == "Original"
    assert dialog._original_entries[0]["name"] == "Original"


@pytest.mark.parametrize("size,expected", [
    ("bad", "0 B"), ([], "0 B"), ([1], "0 B"), ({"bad": 1}, "0 B"), (None, "0 B"),
    (float("inf"), "0 B"), (float("nan"), "0 B"), (10 ** 400, "0 B"),
    (0, "0 B"), (-1, "0 B"), ("1024", "1.0 KB"), (1024, "1.0 KB"),
])
def test_invalid_size_does_not_interrupt_detail_form(qapp, dm_stub, size, expected) -> None:
    entry = {"stored_name": "a.txt", "size": size}
    dialog = tdd.TaskDetailDialog(dm_stub, {"id": "t_001", "attachments": [entry]})
    meta = dialog._entry_meta(dialog._entries[0])
    assert meta == f"{expected} · {tdd.tr('dialog.task.missing_file')}"
    assert dialog._rows_layout.count() == 1
    assert entry["size"] is size


def test_invalid_size_preserves_date_and_missing_file_hint(qapp, dm_stub) -> None:
    entry = {"stored_name": "a.txt", "size": "bad", "added_at": "2026-11-28T12:00:00"}
    dialog = tdd.TaskDetailDialog(dm_stub, {"id": "t_001", "attachments": [entry]})
    expected = tdd.tr("dialog.task.attachment_meta", size="0 B", date="2026-11-28")
    assert dialog._entry_meta(dialog._entries[0]) == (
        f"{expected} · {tdd.tr('dialog.task.missing_file')}")
