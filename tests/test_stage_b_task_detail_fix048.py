# ruff: noqa: ANN201
# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""Attachment boundary regressions for fix-048; host validation required."""

from types import SimpleNamespace

import pytest

from src.ui.panels import task_detail_dialog as tdd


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
    ("bad", "0 B"), ([], "0 B"), ({}, "0 B"), (None, "0 B"),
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
    meta = dialog._entry_meta(dialog._entries[0])
    expected = tdd.tr("dialog.task.attachment_meta", size="0 B", date="2026-11-28")
    assert meta == f"{expected} · {tdd.tr('dialog.task.missing_file')}"
