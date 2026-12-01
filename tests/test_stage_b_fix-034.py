# ruff: noqa: ANN201, ANN202
# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""Regression coverage for fix-034; execution requires the host environment."""

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import scripts.check_quality as cq
from src.ui import animations
from src.ui.panels import settings_panel as sp


@pytest.fixture
def ui_scope(sandbox, monkeypatch):
    ui = sandbox / "src" / "ui"
    ui.mkdir(parents=True)
    entry = sandbox / "src" / "app.py"
    entry.write_text("pass\n", encoding="utf-8")
    monkeypatch.setattr(cq, "ROOT", sandbox)
    monkeypatch.setattr(cq, "UI_DIR", ui)
    monkeypatch.setattr(cq, "UI_EXTRA_FILES", (entry,))
    return ui, entry


@pytest.mark.parametrize("missing", ["root", "entry"])
def test_missing_ui_scope_is_unavailable(ui_scope, monkeypatch, missing) -> None:
    ui, entry = ui_scope
    if missing == "root":
        ui.rmdir()
    else:
        entry.unlink()
    with pytest.raises(cq.ToolUnavailable):
        list(cq._ui_py_files())
    report = cq.Report()
    cq._report_check(report, "I18N", lambda: cq.report_i18n(
        report, cq.count_ui_chinese_literals_by_file(), {}))
    assert report.outcome("I18N") == cq.UNAVAILABLE
    assert len(report.unavailable_items) == 1
    monkeypatch.setattr(cq, "evaluate", lambda: report)
    assert cq.main(["--strict"]) == 1


def test_ui_scope_deduplicates_canonical_paths(ui_scope, monkeypatch) -> None:
    ui, entry = ui_scope
    source = ui / "panel.py"
    source.write_text("pass\n", encoding="utf-8")
    nested = ui / "nested"
    nested.mkdir()
    cache = ui / "__pycache__"
    cache.mkdir()
    (cache / "ignored.py").write_text("pass\n", encoding="utf-8")
    monkeypatch.setattr(cq, "UI_EXTRA_FILES", (
        source, nested / ".." / "panel.py", entry, entry,
    ))
    files = list(cq._ui_py_files())
    assert len(files) == 2
    assert set(files) == {source.resolve(), entry.resolve()}


@pytest.fixture
def form(sandbox, monkeypatch):
    settings = Mock(file_path=sandbox / "settings.ini")
    settings.save.return_value = True
    for attr, value in (
        ("weather_api_key", "old-key"), ("weather_api_host", "old-host"),
        ("weather_auto_update", False), ("weather_lat", "10"), ("weather_lon", "20"),
    ):
        setattr(settings, attr, value)
    panel = SimpleNamespace(_settings=settings, _update_weather_stats=Mock())
    for attr, value in (
        ("smtp_host", "smtp.example.test"), ("smtp_port", "587"),
        ("smtp_user", "user@example.test"), ("smtp_pass", "placeholder"),
        ("weather_api_key", "new-key"), ("weather_api_host", "new-host"),
        ("weather_lat", "30"), ("weather_lon", "120"),
    ):
        field = Mock()
        field.text.return_value = value
        setattr(panel, f"_{attr}", field)
    for attr in ("weather_auto_update", "auto_start", "minimize_tray", "reminder", "animations"):
        toggle = Mock()
        toggle.isChecked.return_value = True
        setattr(panel, f"_{attr}", toggle)
    panel._save_settings_or_warn = lambda: sp.SettingsPanel._save_settings_or_warn(panel)
    monkeypatch.setattr(sp.QMessageBox, "warning", Mock())
    monkeypatch.setattr(sp.QMessageBox, "information", Mock())
    monkeypatch.setattr(sp, "EmailTestWorker", Mock())
    return panel


@pytest.mark.parametrize("action", ["_save_email_settings", "_send_test_email"])
@pytest.mark.parametrize("host,port", [
    ("smtp.example.test", "abc"), ("smtp.example.test", ""),
    ("smtp.example.test", "0"), ("smtp.example.test", "-1"),
    ("smtp.example.test", "65536"), ("", "587"), ("  ", "587"),
])
def test_invalid_email_server_has_no_side_effects(form, action, host, port) -> None:
    form._smtp_host.text.return_value = host
    form._smtp_port.text.return_value = port
    getattr(sp.SettingsPanel, action)(form)
    sp.QMessageBox.warning.assert_called_once()
    sp.QMessageBox.information.assert_not_called()
    form._settings.set.assert_not_called()
    form._settings.save.assert_not_called()
    sp.EmailTestWorker.assert_not_called()
    assert form._smtp_host.text() == host
    assert form._smtp_port.text() == port


@pytest.mark.parametrize("action", ["_save_email_settings", "_send_test_email"])
@pytest.mark.parametrize("port", [1, 65535])
def test_valid_email_server_is_used_consistently(form, action, port) -> None:
    form._smtp_host.text.return_value = " smtp.example.test "
    form._smtp_port.text.return_value = f" {port} "
    getattr(sp.SettingsPanel, action)(form)
    sp.QMessageBox.warning.assert_not_called()
    if action == "_save_email_settings":
        form._settings.set.assert_any_call("Email", "smtp_host", "smtp.example.test")
        form._settings.set.assert_any_call("Email", "smtp_port", str(port))
        form._settings.save.assert_called_once_with()
        sp.EmailTestWorker.assert_not_called()
    else:
        sp.EmailTestWorker.assert_called_once()
        config, parent = sp.EmailTestWorker.call_args.args
        assert (config.host, config.port, config.recipient) == (
            "smtp.example.test", port, "user@example.test",
        )
        assert parent is form
        worker = sp.EmailTestWorker.return_value
        worker.done.connect.assert_called_once()
        worker.finished.connect.assert_called_once_with(worker.deleteLater)
        worker.start.assert_called_once_with()
        form._settings.save.assert_not_called()


@pytest.mark.parametrize("lat,lon", [
    ("abc", "20"), ("", "20"), ("20", "abc"), ("20", ""),
    ("nan", "20"), ("inf", "20"), ("-inf", "20"), ("1e309", "20"),
    ("91", "20"), ("-91", "20"), ("20", "nan"), ("20", "inf"),
    ("20", "-inf"), ("20", "1e309"), ("20", "181"), ("20", "-181"),
])
def test_invalid_weather_coordinates_preserve_input_and_settings(form, lat, lon) -> None:
    form._weather_lat.text.return_value = lat
    form._weather_lon.text.return_value = lon
    attrs = ("weather_lat", "weather_lon", "weather_api_key", "weather_api_host", "weather_auto_update")
    before = {attr: getattr(form._settings, attr) for attr in attrs}
    sp.SettingsPanel._save_weather_settings(form)
    assert {attr: getattr(form._settings, attr) for attr in attrs} == before
    assert form._weather_lat.text() == lat
    assert form._weather_lon.text() == lon
    form._settings.save.assert_not_called()
    form._update_weather_stats.assert_not_called()
    sp.QMessageBox.warning.assert_called_once()
    sp.QMessageBox.information.assert_not_called()


@pytest.mark.parametrize("lat,lon", [("-90", "-180"), ("90", "180"), (" 31.23 ", " 121.47 ")])
def test_valid_weather_coordinates_save_once(form, lat, lon) -> None:
    form._weather_lat.text.return_value = lat
    form._weather_lon.text.return_value = lon
    sp.SettingsPanel._save_weather_settings(form)
    assert (form._settings.weather_lat, form._settings.weather_lon) == (lat.strip(), lon.strip())
    assert (form._settings.weather_api_key, form._settings.weather_api_host) == ("new-key", "new-host")
    assert form._settings.weather_auto_update is True
    form._settings.save.assert_called_once_with()
    form._update_weather_stats.assert_called_once_with()
    sp.QMessageBox.warning.assert_not_called()
    sp.QMessageBox.information.assert_called_once()


@pytest.mark.parametrize("injected", [True, False])
@pytest.mark.parametrize("opened", [True, False])
def test_open_data_directory_uses_injected_path_and_reports_failure(form, sandbox, monkeypatch, injected, opened) -> None:
    fallback = sandbox / "fallback"
    selected = sandbox / "injected" if injected else fallback
    form._data_manager = SimpleNamespace(data_dir=selected) if injected else None
    monkeypatch.setattr(sp, "_DATA_DIR", fallback)
    opener = Mock(return_value=opened)
    monkeypatch.setattr(sp.QDesktopServices, "openUrl", opener)
    sp.SettingsPanel._open_data_dir(form)
    opener.assert_called_once()
    assert Path(opener.call_args.args[0].toLocalFile()) == selected
    assert sp.QMessageBox.warning.call_count == (0 if opened else 1)
    if not opened:
        assert str(selected) in sp.QMessageBox.warning.call_args.args[2]


@pytest.mark.parametrize("saved", [True, False])
def test_animation_preference_applies_only_after_successful_save(form, monkeypatch, saved) -> None:
    events = []

    def save():
        events.append("save")
        return saved

    form._settings.save.side_effect = save
    enable = Mock(side_effect=lambda value: events.append(("animations", value)))
    publish = Mock()
    autostart = Mock()
    monkeypatch.setattr(animations, "set_enabled", enable)
    monkeypatch.setattr(sp, "publish_reminder_preference", publish)
    monkeypatch.setitem(sys.modules, "src.services.autostart", SimpleNamespace(set_autostart=autostart))
    sp.SettingsPanel._save_general_settings(form)
    assert events == (["save", ("animations", True)] if saved else ["save"])
    if saved:
        enable.assert_called_once_with(True)
        publish.assert_called_once_with(form._settings.file_path.parent, True)
        autostart.assert_called_once_with(True)
        sp.QMessageBox.information.assert_called_once()
        sp.QMessageBox.warning.assert_not_called()
    else:
        enable.assert_not_called()
        publish.assert_not_called()
        autostart.assert_not_called()
        sp.QMessageBox.information.assert_not_called()
        sp.QMessageBox.warning.assert_called_once()
