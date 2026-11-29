# ruff: noqa: ANN002, ANN003, S105
# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""fix-043 weather response regressions; pending host verification."""

from typing import Never

import pytest

from src.services import openmeteo


@pytest.mark.parametrize("payload", [
    None, [], "invalid", 1,
    {"current_weather": None}, {"current_weather": []},
    {"hourly": None}, {"hourly": []}, {"hourly": "invalid"},
    {"hourly": {"temperature_2m": [20], "weathercode": [0], "time": [None]}},
    {"hourly": {"temperature_2m": [20], "weathercode": [0], "time": [123]}},
])
def test_fetch_text_rejects_malformed_response_without_raising(monkeypatch, payload) -> None:
    monkeypatch.setattr(openmeteo, "_request", lambda *args: payload)

    assert openmeteo.fetch_text_for_ai() == "  天气信息暂不可用"


@pytest.mark.parametrize("error", [
    OSError, ValueError, KeyError, TypeError, openmeteo.requests.HTTPError,
])
def test_fetch_text_does_not_expose_request_exception_details(monkeypatch, error) -> None:
    secret = "fake-private-path/example.invalid?token=fake-secret"  # pragma: allowlist secret

    def fail(*args) -> Never:
        raise error(secret)

    monkeypatch.setattr(openmeteo, "_request", fail)
    result = openmeteo.fetch_text_for_ai()

    assert result in ("  天气信息暂不可用", "  天气查询失败")
    assert secret not in result


@pytest.mark.parametrize("error", [ValueError, KeyError, TypeError, AttributeError])
def test_fetch_text_does_not_expose_formatting_exception_details(monkeypatch, error) -> None:
    secret = "fake-private-path/example.invalid?token=fake-secret"  # pragma: allowlist secret

    def fail(*args, **kwargs) -> Never:
        raise error(secret)

    monkeypatch.setattr(openmeteo, "_request", lambda *args: {})
    monkeypatch.setattr(openmeteo, "format_for_ai", fail)

    result = openmeteo.fetch_text_for_ai()

    assert result == "  天气信息暂不可用"
    assert secret not in result


def test_fetch_text_preserves_valid_response_and_optional_empty_fields(monkeypatch) -> None:
    payload = {
        "current_weather": {"temperature": 21.5, "windspeed": 8.0, "weathercode": 61},
        "hourly": {"time": ["2026-11-28T09:00"],
                   "temperature_2m": [20], "weathercode": [61]},
    }
    monkeypatch.setattr(openmeteo, "_request", lambda *args: payload)
    assert openmeteo.fetch_text_for_ai() == openmeteo.format_for_ai(payload)

    monkeypatch.setattr(openmeteo, "_request", lambda *args: {})
    assert openmeteo.fetch_text_for_ai() == openmeteo.format_for_ai({})
