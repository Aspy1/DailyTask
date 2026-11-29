# ruff: noqa: ANN201, ANN202
"""Regression tests for wave two job w2-008; no real service or user data."""

import logging
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


@pytest.fixture
def api_view(monkeypatch):
    from src.ui.widgets import api_test_dialog

    monkeypatch.setattr(api_test_dialog, "tr", lambda key, **kwargs: (key, kwargs))
    messages = []
    view = SimpleNamespace(_result_text=SimpleNamespace(append=messages.append),
                           _api=SimpleNamespace(fetch_weather=Mock()))
    return api_test_dialog.ApiTestDialog, view, messages


@pytest.mark.parametrize("result", [
    {}, {"total_balance": None}, {"total_balance": "oops"},
    {"total_balance": float("nan")}, {"total_balance": float("inf")},
    {"total_balance": -float("inf")}, {"total_balance": "NaN"},
    {"total_balance": "1e999"}, {"total_balance": True},
    {"total_balance": []}, {"total_balance": 10 ** 400},
])
def test_invalid_balance_is_unknown(api_view, result):
    cls, view, messages = api_view
    cls._on_balance_result(view, result)
    assert messages[-1][0] == "dialog.api_test.result_balance_success"
    assert messages[-1][1]["total"] == ("dialog.api_test.value_unknown", {})


@pytest.mark.parametrize(("raw", "expected"), [
    (0, "0.0000"), (0.0, "0.0000"), ("0", "0.0000"),
    ("12.3456", "12.3456"), (12.5, "12.5000"),
])
def test_balance_keeps_real_zero_and_numeric_strings(api_view, raw, expected):
    cls, view, messages = api_view
    cls._on_balance_result(view, {"total_balance": raw, "currency": "CNY"})
    assert messages[-1][1]["total"] == expected
    assert messages[-1][1]["currency"] == "CNY"


def test_balance_error_contract_is_preserved(api_view):
    cls, view, messages = api_view
    cls._on_balance_result(view, {"error": "synthetic failure"})
    assert messages == [("dialog.api_test.result_balance_error",
                         {"error": "synthetic failure"})]


@pytest.mark.parametrize(("lat", "lon"), [
    ("NaN", "0"), ("0", "NaN"), ("inf", "0"), ("0", "-inf"),
    ("91", "0"), ("-91", "0"), ("0", "181"), ("0", "-181"),
    ("1e999", "0"), ("", "0"), ("x", "0"),
])
def test_invalid_coordinates_do_not_start_a_request(api_view, lat, lon):
    cls, view, messages = api_view
    view._lat_input = SimpleNamespace(text=lambda: lat)
    view._lon_input = SimpleNamespace(text=lambda: lon)
    cls._test_weather(view)
    view._api.fetch_weather.assert_not_called()
    assert messages == [("dialog.api_test.msg_invalid_coords", {})]


@pytest.mark.parametrize(("lat", "lon"), [
    ("90", "180"), ("-90", "-180"), ("0", "0"), (" 31.23 ", " 121.47 "),
])
def test_coordinate_boundaries_and_valid_values_are_accepted(api_view, lat, lon):
    cls, view, messages = api_view
    view._lat_input = SimpleNamespace(text=lambda: lat)
    view._lon_input = SimpleNamespace(text=lambda: lon)
    cls._test_weather(view)
    view._api.fetch_weather.assert_called_once_with(float(lat), float(lon))
    assert messages[0][0] == "dialog.api_test.status_weather_request"


class _ThemeWidget:
    def __init__(self, qss, failure="", valid=True) -> None:
        self.qss = qss
        self.failure = failure
        self.valid = valid

    def remap_theme_colors(self, _maps):
        if self.failure == "hook":
            raise RuntimeError("synthetic hook failure")
        return False

    def styleSheet(self):
        if self.failure == "read":
            raise RuntimeError("synthetic stylesheet read failure")
        return self.qss

    def setStyleSheet(self, value):
        if self.failure == "write":
            raise RuntimeError("synthetic stylesheet write failure")
        self.qss = value


@pytest.mark.parametrize("failure", ["hook", "read", "write"])
def test_theme_remap_isolates_a_failed_widget_and_allows_retry(monkeypatch, caplog, failure):
    from src.ui.styles import theme

    old_qss = f"color: {theme.TOKENS['light']['fg_primary']};"
    new_qss = f"color: {theme.TOKENS['dark']['fg_primary']};"
    bad = _ThemeWidget(old_qss, failure=failure)
    good = _ThemeWidget(old_qss)
    invalid = _ThemeWidget(old_qss, valid=False)
    empty = _ThemeWidget("")
    app = SimpleNamespace(allWidgets=lambda: [bad, invalid, good, empty])
    monkeypatch.setattr(theme, "isValid", lambda widget: widget.valid)
    with caplog.at_level(logging.ERROR, logger=theme.__name__):
        assert theme.remap_stylesheets(app, "light", "dark") == 1
    assert good.qss == new_qss
    assert invalid.qss == old_qss
    assert empty.qss == ""
    assert len(caplog.records) == 1
    assert "_ThemeWidget" in caplog.text
    bad.failure = ""
    app.allWidgets = lambda: [bad]
    assert theme.remap_stylesheets(app, "light", "dark") == 1
    assert bad.qss == new_qss


@pytest.fixture
def translation_case(monkeypatch, tmp_path):
    from PySide6 import QtCore

    from src.ui.styles import theme

    candidates = [tmp_path / "first", tmp_path / "second"]
    for directory in candidates:
        directory.mkdir()
        (directory / "qt_zh_CN.qm").write_bytes(b"synthetic translation")
    translator = SimpleNamespace(load=Mock(return_value=True))
    monkeypatch.setattr(QtCore, "QTranslator", lambda _parent: translator)
    monkeypatch.setattr(theme, "_translation_dirs", lambda: [str(p) for p in candidates])
    return theme, translator


@pytest.mark.parametrize(("outcomes", "attempts", "installed"), [
    ([False, False], 2, False), ([False, True], 2, True), ([True], 1, True),
])
def test_translation_install_checks_result_and_continues_candidates(
        translation_case, caplog, outcomes, attempts, installed):
    theme, translator = translation_case
    app = SimpleNamespace(installTranslator=Mock(side_effect=outcomes))
    with caplog.at_level(logging.WARNING, logger=theme.__name__):
        theme._install_qt_translations(app)
    assert app.installTranslator.call_count == attempts
    if installed:
        assert app._qt_translator is translator
        assert not caplog.records
    else:
        assert not hasattr(app, "_qt_translator")
        assert len(caplog.records) == 1
        assert "install" in caplog.text


def test_failed_reinstallation_preserves_existing_translator(translation_case, caplog):
    theme, _translator = translation_case
    previous = object()
    app = SimpleNamespace(_qt_translator=previous,
                          installTranslator=Mock(side_effect=[False, False]))
    with caplog.at_level(logging.WARNING, logger=theme.__name__):
        theme._install_qt_translations(app)
    assert app._qt_translator is previous
    assert app.installTranslator.call_count == 2
    assert len(caplog.records) == 1
