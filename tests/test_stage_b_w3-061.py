# ruff: noqa: ANN201, ANN202
"""QSS absorption must retain its last committed state when a step fails."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.ui.widgets import rounded_button as buttons


def _button():
    return SimpleNamespace(
        _absorbed=False,
        _absorbing=False,
        _original_qss="QPushButton { background: transparent; border: none; }",
        _bg={"normal": "old-fill"},
        _border="old-border",
        _radius=7,
        _applied_qss="old-applied",
        styleSheet=Mock(return_value="old-applied"),
        setStyleSheet=Mock(),
    )


def _snapshot(button):
    return button._bg, button._border, button._radius, button._applied_qss


@pytest.mark.parametrize("failure", ["extract", "write"])
def test_absorption_failure_preserves_state_and_allows_retry(monkeypatch, failure):
    button = _button()
    old_state = _snapshot(button)
    parsed = ({"normal": "new-fill"}, "new-border", 11)
    extractor = Mock(return_value=parsed)
    monkeypatch.setattr(buttons, "_extract", extractor)
    failing_step = extractor if failure == "extract" else button.setStyleSheet
    failing_step.side_effect = RuntimeError("absorption failed")

    with pytest.raises(RuntimeError, match="absorption failed"):
        buttons.RoundedButton._absorb_qss(button)

    assert not button._absorbed
    assert not button._absorbing
    assert _snapshot(button) == old_state
    failing_step.side_effect = None
    buttons.RoundedButton._absorb_qss(button)

    assert button._absorbed
    assert not button._absorbing
    assert _snapshot(button)[:3] == parsed
    assert button._applied_qss == button.setStyleSheet.call_args.args[0]
    calls = extractor.call_count, button.setStyleSheet.call_count
    buttons.RoundedButton._absorb_qss(button)
    assert (extractor.call_count, button.setStyleSheet.call_count) == calls


def test_absorption_commits_after_write_and_ignores_reentry(monkeypatch):
    button = _button()
    old_state = _snapshot(button)
    parsed = ({"normal": "new-fill"}, "new-border", 11)
    extractor = Mock(return_value=parsed)
    monkeypatch.setattr(buttons, "_extract", extractor)

    def write_stylesheet(_qss):
        assert button._absorbing
        assert not button._absorbed
        assert _snapshot(button) == old_state
        buttons.RoundedButton._absorb_qss(button)

    button.setStyleSheet.side_effect = write_stylesheet
    buttons.RoundedButton._absorb_qss(button)

    assert button._absorbed
    assert not button._absorbing
    assert _snapshot(button)[:3] == parsed
    extractor.assert_called_once_with(button._original_qss)
    button.setStyleSheet.assert_called_once()


def test_absorption_with_no_qss_remains_retryable(monkeypatch):
    button = _button()
    button._original_qss = ""
    button.styleSheet.return_value = ""
    old_state = _snapshot(button)
    extractor = Mock()
    monkeypatch.setattr(buttons, "_extract", extractor)

    buttons.RoundedButton._absorb_qss(button)

    assert not button._absorbed
    assert not button._absorbing
    assert _snapshot(button) == old_state
    extractor.assert_not_called()
    button.setStyleSheet.assert_not_called()
