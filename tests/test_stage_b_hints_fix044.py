# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""fix-044 weather hint regressions; pending host verification."""

import pytest

from src.services import hints


@pytest.mark.parametrize("code", [
    "bad", None, [], {}, True, False, 61.5,
    float("nan"), float("inf"), float("-inf"), 10 ** 400,
])
def test_invalid_weather_code_does_not_hide_valid_temperature(code) -> None:
    result = hints.weather_hints({"weathercode": code, "temp": "35"})
    assert [hint.key for hint in result] == ["weather.hot"]


@pytest.mark.parametrize("temperature", [
    "bad", None, [], {}, True, False, "nan", "inf", "-inf",
    float("nan"), float("inf"), float("-inf"), 10 ** 400,
])
def test_invalid_temperature_does_not_hide_valid_rain(temperature) -> None:
    result = hints.weather_hints({"weathercode": "61", "temp": temperature})
    assert [hint.key for hint in result] == ["weather.rain"]


@pytest.mark.parametrize("code", [61, "61", 61.0, "61.0"])
def test_weather_code_accepts_integer_numeric_values(code) -> None:
    assert [hint.key for hint in hints.weather_hints({"weathercode": code})] == ["weather.rain"]


@pytest.mark.parametrize("temperature,expected", [
    (hints.HOT_C, ["weather.hot"]), (str(hints.HOT_C), ["weather.hot"]),
    (hints.HOT_C - 0.1, []), (str(hints.HOT_C - 0.1), []),
    (hints.COLD_C, []), (str(hints.COLD_C), []),
    (hints.COLD_C - 0.1, ["weather.cold"]),
    (str(hints.COLD_C - 0.1), ["weather.cold"]),
])
def test_temperature_numeric_strings_share_the_existing_thresholds(temperature, expected) -> None:
    result = hints.weather_hints({"weathercode": 0, "temp": temperature})
    assert [hint.key for hint in result] == expected
    assert all("nan" not in hint.text and "inf" not in hint.text for hint in result)


@pytest.mark.parametrize("now", [None, {}, [], ["bad"], "bad", 1])
def test_weather_hints_ignores_unusable_now_values(now) -> None:
    assert hints.weather_hints(now) == []


@pytest.mark.parametrize("now", [None, [1], "bad", 1, False])
@pytest.mark.parametrize("forecast", [None, {"bad": 1}, "bad", 1])
def test_load_weather_sanitizes_nested_container_types(sandbox, monkeypatch, now, forecast) -> None:
    paths = []

    def read_cache(path) -> dict:
        paths.append(path)
        return {"now": now, "forecast": forecast}

    monkeypatch.setattr(hints, "read_json_safe", read_cache)
    loaded_now, loaded_forecast = hints.load_weather(sandbox)
    assert (loaded_now, loaded_forecast) == ({}, [])
    assert paths == [sandbox / "weather_cache.json"]
    assert hints.weather_hints(loaded_now, loaded_forecast) == []


@pytest.mark.parametrize("now_valid", [True, False])
def test_load_weather_preserves_each_valid_field_independently(sandbox, monkeypatch, now_valid) -> None:
    now = {"weathercode": 61, "temp": 20}
    forecast = [{"tempMin": 12}]
    cache = {"now": now if now_valid else [1],
             "forecast": "bad" if now_valid else forecast}
    monkeypatch.setattr(hints, "read_json_safe", lambda path: cache)
    assert hints.load_weather(sandbox) == ((now, []) if now_valid else ({}, forecast))


@pytest.mark.parametrize("timestamps", [
    {}, {"now_time": "2000-01-01T00:00:00", "forecast_time": "2000-01-01T00:00:00"},
])
def test_load_weather_preserves_passive_snapshot_reading(sandbox, monkeypatch, timestamps) -> None:
    now = {"weathercode": 61, "temp": 20}
    forecast = [{"tempMin": 12}]
    cache = {"now": now, "forecast": forecast, **timestamps}
    monkeypatch.setattr(hints, "read_json_safe", lambda path: cache)
    assert hints.load_weather(sandbox) == (now, forecast)
