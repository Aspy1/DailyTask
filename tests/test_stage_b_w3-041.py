# ruff: noqa: ANN201
"""Regression tests for safe, unambiguous button-smoke diagnostics."""

import sys
import tempfile

import pytest
import shiboken6
from PySide6.QtWidgets import QPushButton, QWidget


@pytest.fixture
def smoke(monkeypatch, sandbox):
    monkeypatch.setenv("LIFE_ASSISTANT_DATA_DIR", str(sandbox))
    with monkeypatch.context() as importing:
        importing.setattr(tempfile, "mkdtemp", lambda **_kwargs: str(sandbox))
        from scripts import ui_button_smoke

    monkeypatch.setattr(ui_button_smoke, "ERRORS", [])
    monkeypatch.setattr(ui_button_smoke, "CLICKED", [])
    return ui_button_smoke


def test_duplicate_sibling_labels_include_distinct_hierarchy(qapp, smoke):
    root = QWidget()
    root.setObjectName("smoke-root")
    first = QPushButton("same long button caption " * 2, root)
    second = QPushButton("same long button caption " * 2, root)

    first_label = smoke._label(first)
    second_label = smoke._label(second)

    assert first_label != second_label
    assert "smoke-root" in first_label
    assert "smoke-root" in second_label
    assert smoke._label(first) == first_label


def test_unnamed_top_level_buttons_have_distinct_labels(qapp, smoke):
    first = QPushButton("duplicate")
    second = QPushButton("duplicate")

    assert smoke._label(first) != smoke._label(second)


def test_label_survives_deleted_cpp_object(qapp, smoke):
    button = QPushButton("deleted")
    shiboken6.delete(button)

    label = smoke._label(button)

    assert "QPushButton" in label
    assert "unavailable:RuntimeError" in label


class _DeletingButton(QPushButton):
    def __init__(self, error_channel) -> None:
        super().__init__("delete while clicking")
        self.error_channel = error_channel

    def click(self) -> None:
        channel = self.error_channel
        shiboken6.delete(self)
        if channel == "raise":
            raise ValueError("original click failure")
        sys.stderr.write(
            "Traceback (most recent call last):\n"
            "ValueError: original slot failure\n"
        )


@pytest.mark.parametrize("error_channel", ["raise", "stderr"])
def test_click_keeps_label_and_original_failure_after_delete(qapp, smoke, error_channel):
    button = _DeletingButton(error_channel)
    before_click = smoke._label(button)

    smoke._click(button, "unit/delete")

    assert not shiboken6.isValid(button)
    assert len(smoke.ERRORS) == 1
    error = smoke.ERRORS[0]
    assert error["context"] == "unit/delete"
    assert error["widget"] == before_click
    expected = "original click failure" if error_channel == "raise" else "original slot failure"
    assert expected in error["error"]
    assert "already deleted" not in error["error"]
    assert [f"unit/delete :: {before_click}"] == smoke.CLICKED


def test_successful_click_preserves_existing_diagnostic_format(qapp, smoke):
    button = QPushButton("normal")
    label = smoke._label(button)

    smoke._click(button, "unit/success")

    assert smoke.ERRORS == []
    assert [f"unit/success :: {label}"] == smoke.CLICKED
