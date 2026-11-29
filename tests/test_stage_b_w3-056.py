# ruff: noqa: ANN201, ANN202
"""Regression coverage for expense labels, tag uniqueness, and routine drops."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QMimeData, QPointF
from PySide6.QtWidgets import QDialog, QLabel, QListWidget, QWidget

from src.ui.panels import expense_panel, inventory_dialogs, routine_panel
from src.ui.widgets.rounded_input import RoundedLineEdit


@pytest.fixture
def summary_panel(qapp):
    panel = expense_panel.ExpensePanel.__new__(expense_panel.ExpensePanel)
    QWidget.__init__(panel)
    panel._build_summary_row().setParent(panel)
    return panel


@pytest.mark.parametrize("key", ["month", "today", "budget", "saved"])
def test_summary_lookup_keeps_original_label(summary_panel, key):
    label = summary_panel._find_sum_label(key)
    assert label.parentWidget() is getattr(summary_panel, f"_sum_{key}")
    label.setObjectName("renamed_summary_value")
    assert summary_panel._find_sum_label(key) is label


def test_unknown_summary_key_fails_without_creating_label(summary_panel):
    before = summary_panel.findChildren(QLabel)
    with pytest.raises(KeyError, match="missing"):
        summary_panel._find_sum_label("missing")
    assert summary_panel.findChildren(QLabel) == before


def test_summary_construction_reports_missing_value_label(qapp, monkeypatch):
    panel = expense_panel.ExpensePanel.__new__(expense_panel.ExpensePanel)
    QWidget.__init__(panel)
    monkeypatch.setattr(expense_panel, "summary_card", lambda _key, _text: QWidget())
    with pytest.raises(RuntimeError, match="sum_month"):
        panel._build_summary_row()


@pytest.mark.parametrize(
    ("new_text", "accepted", "expected"),
    [
        (" second ", True, "first"),
        (" first ", True, "first"),
        (" renamed ", True, "renamed"),
        ("  ", True, "first"),
        ("", True, "first"),
        ("renamed", False, "first"),
    ],
)
def test_tag_rename_preserves_uniqueness(qapp, monkeypatch, new_text, accepted, expected):
    seen = []

    def inspect_dialog(dialog):
        tags = dialog.findChild(QListWidget)
        tags.setCurrentRow(0)
        tags.doubleClicked.emit(tags.model().index(0, 0))
        seen.extend(tags.item(i).text() for i in range(tags.count()))
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(inventory_dialogs.DialogShell, "exec", inspect_dialog)
    monkeypatch.setattr(
        inventory_dialogs.QInputDialog, "getText", lambda *a, **k: (new_text, accepted)
    )
    assert inventory_dialogs.edit_tags_dialog(
        None, SimpleNamespace(), {"id": "item-1", "tags": ["first", "second"]}
    ) is False
    assert seen == [expected, "second"]


def test_tag_add_still_rejects_existing_trimmed_text(qapp, monkeypatch):
    seen = []

    def inspect_dialog(dialog):
        tags = dialog.findChild(QListWidget)
        entry = dialog.findChild(RoundedLineEdit)
        for text in (" first ", " third ", " third "):
            entry.setText(text)
            entry.returnPressed.emit()
        seen.extend(tags.item(i).text() for i in range(tags.count()))
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(inventory_dialogs.DialogShell, "exec", inspect_dialog)
    assert inventory_dialogs.edit_tags_dialog(
        None, SimpleNamespace(), {"id": "item-1", "tags": ["first", "second"]}
    ) is False
    assert seen == ["first", "second", "third"]


def _drop_event(source, payload, mime_type=routine_panel.MIME_ROUTINE):
    mime = QMimeData()
    mime.setData(mime_type, payload)
    return SimpleNamespace(
        source=lambda: source,
        mimeData=lambda: mime,
        position=Mock(return_value=QPointF(0, -1)),
        acceptProposedAction=Mock(),
        ignore=Mock(),
    )


@pytest.fixture
def routine_board(qapp):
    board = routine_panel.RoutineBoard()
    card = routine_panel.RoutineCard({"id": "routine-1", "title": "First"}, "")
    board.add_card(card)
    return board, card


@pytest.mark.parametrize(
    "case",
    ["bad_utf8", "empty", "oversized", "mismatch", "wrong_mime", "no_source",
     "foreign_card", "external_widget"],
)
def test_routine_drop_rejects_invalid_data_without_signal(routine_board, case):
    board, card = routine_board
    source = card
    payload = b"routine-1"
    mime_type = routine_panel.MIME_ROUTINE
    if case == "bad_utf8":
        payload = b"\xff"
    elif case == "empty":
        payload = b""
    elif case == "oversized":
        payload = b"x" * (routine_panel.MAX_ROUTINE_ID_BYTES + 1)
    elif case == "mismatch":
        payload = b"other-id"
    elif case == "wrong_mime":
        mime_type = "application/octet-stream"
    elif case == "no_source":
        source = None
    elif case == "foreign_card":
        source = routine_panel.RoutineCard({"id": "routine-1", "title": "Other"}, "")
    else:
        source = QWidget()
    event = _drop_event(source, payload, mime_type)
    reordered = Mock()
    board.reordered.connect(reordered)

    board.dropEvent(event)

    assert event.ignore.called
    reordered.assert_not_called()
    event.ignore.assert_called_once_with()
    event.acceptProposedAction.assert_not_called()
    event.position.assert_not_called()


@pytest.mark.parametrize("at_limit", [False, True])
def test_routine_drop_emits_before_accepting(routine_board, at_limit):
    board, card = routine_board
    if at_limit:
        card._rid = "x" * routine_panel.MAX_ROUTINE_ID_BYTES
    event = _drop_event(card, card._rid.encode("utf-8"))
    order = []
    board.reordered.connect(lambda rid, index: order.append((rid, index)))
    event.acceptProposedAction.side_effect = lambda: order.append("accepted")

    board.dropEvent(event)

    assert order == [(card._rid, 0), "accepted"]
    event.ignore.assert_not_called()
    event.acceptProposedAction.assert_called_once_with()
