"""旧「场景存档」位置 → 天气设置 的一次性迁移。

场景功能已弃用（2026-10-16）：位置改由 `settings.ini [Weather] lat/lon` 提供，
旧数据在 `data/scenes_meta.json` 的当前场景 `location{lat,lon}`。
"""

import json
from unittest.mock import Mock

import pytest

from src.services.settings_manager import SettingsManager, migrate_legacy_scene_location

pytestmark = pytest.mark.usefixtures("sandbox")


def _legacy(tmp_path, lat=30.25, lon=120.15, current="s1") -> None:
    (tmp_path / "scenes_meta.json").write_text(json.dumps({
        "current_scene": current,
        "scenes": {"s1": {"id": "s1", "name": "在校", "location": {"lat": lat, "lon": lon}}},
    }, ensure_ascii=False), encoding="utf-8")


def _settings(tmp_path) -> SettingsManager:
    s = SettingsManager(tmp_path / "settings.ini")
    s.load()
    return s


def test_migrates_location_from_legacy_scene(tmp_path) -> None:
    (tmp_path / "scenes_meta.json").write_text(json.dumps({
        "current_scene": "s2",
        "scenes": {
            "s1": {"id": "s1", "name": "首项", "location": {"lat": 11.0, "lon": 22.0}},
            "s2": {"id": "s2", "name": "当前", "location": {"lat": 30.25, "lon": 120.15}},
        },
    }, ensure_ascii=False), encoding="utf-8")
    s = _settings(tmp_path)

    assert migrate_legacy_scene_location(tmp_path, s) is True

    assert s.weather_lat == "30.25"
    assert s.weather_lon == "120.15"
    reloaded = _settings(tmp_path)
    assert (reloaded.weather_lat, reloaded.weather_lon) == ("30.25", "120.15")


def test_migration_is_idempotent(tmp_path, monkeypatch) -> None:
    _legacy(tmp_path)
    s = _settings(tmp_path)
    assert migrate_legacy_scene_location(tmp_path, s) is True
    assert (s.weather_lat, s.weather_lon) == ("30.25", "120.15")
    migrated = _settings(tmp_path)
    assert (migrated.weather_lat, migrated.weather_lon) == ("30.25", "120.15")

    # 第二次不再改写，也不会用旧值覆盖用户后来改过的值
    s.weather_lat = "40.0"
    s.weather_lon = "-70.5"
    assert s.save() is True
    reloaded = _settings(tmp_path)
    settings_before = reloaded.file_path.read_bytes()
    save_spy = Mock(wraps=reloaded.save)
    monkeypatch.setattr(reloaded, "save", save_spy)

    assert migrate_legacy_scene_location(tmp_path, reloaded) is False
    assert (reloaded.weather_lat, reloaded.weather_lon) == ("40.0", "-70.5")
    assert reloaded.file_path.read_bytes() == settings_before
    save_spy.assert_not_called()


def test_noop_without_legacy_file(tmp_path, monkeypatch) -> None:
    s = _settings(tmp_path)
    settings_before = s.file_path.read_bytes()
    coordinates_before = (s.weather_lat, s.weather_lon)
    save_spy = Mock(wraps=s.save)
    monkeypatch.setattr(s, "save", save_spy)

    assert migrate_legacy_scene_location(tmp_path, s) is False
    assert (s.get("Weather", "lat"), s.get("Weather", "lon")) == ("", "")
    assert (s.weather_lat, s.weather_lon) == coordinates_before
    assert s.file_path.read_bytes() == settings_before
    assert not (tmp_path / "scenes_meta.json").exists()
    save_spy.assert_not_called()


@pytest.mark.parametrize("location", [
    None, {}, {"lat": 30.25}, {"lon": 120.15},
    {"lat": None, "lon": 120.15}, {"lat": 30.25, "lon": None},
])
def test_noop_when_scene_has_no_location(tmp_path, monkeypatch, location) -> None:
    scene = {"id": "s1"}
    if location is not None:
        scene["location"] = location
    legacy_path = tmp_path / "scenes_meta.json"
    legacy_path.write_text(
        json.dumps({"current_scene": "s1", "scenes": {"s1": scene}}), encoding="utf-8")
    s = _settings(tmp_path)
    settings_before = s.file_path.read_bytes()
    legacy_before = legacy_path.read_bytes()
    coordinates_before = (s.weather_lat, s.weather_lon)
    save_spy = Mock(wraps=s.save)
    monkeypatch.setattr(s, "save", save_spy)

    assert migrate_legacy_scene_location(tmp_path, s) is False
    assert (s.get("Weather", "lat"), s.get("Weather", "lon")) == ("", "")
    assert (s.weather_lat, s.weather_lon) == coordinates_before
    assert s.file_path.read_bytes() == settings_before
    assert legacy_path.read_bytes() == legacy_before
    save_spy.assert_not_called()


def test_noop_on_broken_json(tmp_path, monkeypatch) -> None:
    legacy_path = tmp_path / "scenes_meta.json"
    legacy_path.write_text("{ not json", encoding="utf-8")
    s = _settings(tmp_path)
    settings_before = s.file_path.read_bytes()
    legacy_before = legacy_path.read_bytes()
    coordinates_before = (s.weather_lat, s.weather_lon)
    save_spy = Mock(wraps=s.save)
    monkeypatch.setattr(s, "save", save_spy)

    assert migrate_legacy_scene_location(tmp_path, s) is False
    assert (s.get("Weather", "lat"), s.get("Weather", "lon")) == ("", "")
    assert (s.weather_lat, s.weather_lon) == coordinates_before
    assert s.file_path.read_bytes() == settings_before
    assert legacy_path.read_bytes() == legacy_before
    save_spy.assert_not_called()


def test_weather_service_location_follows_settings(tmp_path, qapp) -> None:
    """天气位置改由设置提供（原场景存档已删）。"""
    from src.services.weather_service import WeatherService

    s = _settings(tmp_path)
    s.weather_lat, s.weather_lon = "30.25", "120.15"
    service = WeatherService(s, data_dir=tmp_path)

    assert service.get_location() == "120.15,30.25"
    s.weather_lat, s.weather_lon = "40.5", "-70.25"
    assert service.get_location() == "-70.25,40.5"
    assert WeatherService(data_dir=tmp_path).get_location() == "121.47,31.23"
