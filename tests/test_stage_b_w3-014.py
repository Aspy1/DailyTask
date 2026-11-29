# ruff: noqa: ANN201, ANN202
"""Regression coverage for the study-dialog fixes in w3-014."""

from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QDialog

from src.ui.panels import study_dialogs


def _manager(subjects):
    return SimpleNamespace(study=SimpleNamespace(subjects=subjects))


@pytest.mark.parametrize("current", ["missing", ""])
def test_unknown_subject_leaves_combo_unselected(qapp, current):
    combo = study_dialogs._subject_combo(
        _manager([{"id": "math", "name": "Math"}]), current,
    )
    try:
        assert combo.currentIndex() == -1
        assert combo.currentData() is None
    finally:
        combo.close()


@pytest.mark.parametrize("current,expected", [(None, "math"), ("english", "english")])
def test_subject_combo_preserves_default_and_known_selection(qapp, current, expected):
    combo = study_dialogs._subject_combo(_manager([
        {"id": "math", "name": "Math"},
        {"id": "english", "name": "English"},
    ]), current)
    try:
        assert combo.currentData() == expected
    finally:
        combo.close()


@pytest.mark.parametrize("subject_id", [None, "", "   ", False, 7])
def test_subject_combo_excludes_missing_or_unstable_ids(qapp, subject_id):
    combo = study_dialogs._subject_combo(_manager([
        {"name": "Missing ID"},
        {"id": subject_id, "name": "Invalid ID"},
        {"id": "math", "name": "Math"},
    ]))
    try:
        assert combo.count() == 1
        assert combo.currentData() == "math"
    finally:
        combo.close()


@pytest.mark.parametrize("dialog_name", ["StudySessionDialog", "MistakeDialog", "MockDialog"])
@pytest.mark.parametrize("subjects", [[], [{"name": "Missing ID"}]])
def test_dialog_rejects_missing_subject_and_retains_input(qapp, monkeypatch, dialog_name, subjects):
    warnings = []
    monkeypatch.setattr(study_dialogs.QMessageBox, "warning", lambda *args: warnings.append(args))
    dialog = getattr(study_dialogs, dialog_name)(_manager(subjects))
    dialog._date.setText("2026-11-28")
    dialog._note.setText("Keep this note")
    if isinstance(dialog, study_dialogs.MistakeDialog):
        dialog._topic.setText("Keep this topic")
    try:
        dialog._ok()
        assert dialog.result() == QDialog.DialogCode.Rejected
        assert dialog.result_data is None
        assert dialog._date.text() == "2026-11-28"
        assert dialog._note.text() == "Keep this note"
        if isinstance(dialog, study_dialogs.MistakeDialog):
            assert dialog._topic.text() == "Keep this topic"
    finally:
        dialog.close()


@pytest.mark.parametrize("dialog_name", ["StudySessionDialog", "MistakeDialog", "MockDialog"])
@pytest.mark.parametrize("clear_selection", [False, True])
def test_dialog_saves_valid_stable_subject_id(qapp, monkeypatch, dialog_name, clear_selection):
    warnings = []
    monkeypatch.setattr(study_dialogs.QMessageBox, "warning", lambda *args: warnings.append(args))
    dialog = getattr(study_dialogs, dialog_name)(_manager([{"id": "math", "name": "Math"}]))
    dialog._date.setText("2026-11-28")
    dialog._note.setText("Keep this note")
    if isinstance(dialog, study_dialogs.MistakeDialog):
        dialog._topic.setText("Keep this topic")
    try:
        if clear_selection:
            dialog._subject.setCurrentIndex(-1)
            dialog._ok()
            assert dialog.result() == QDialog.DialogCode.Rejected
            assert dialog.result_data is None
            assert dialog._note.text() == "Keep this note"
            dialog._subject.setCurrentIndex(0)
        dialog._ok()
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.result_data["subject"] == "math"
        assert dialog.result_data["note"] == "Keep this note"
        assert warnings == []
    finally:
        dialog.close()
