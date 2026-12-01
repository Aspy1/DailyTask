"""P0：审计脱敏、天气参数/错误边界、余额端点归属。"""

import json
from pathlib import Path

from src.services import ai_audit, weather_service
from src.services.error_hook import _redacted_exception
from src.services.weather_service import WeatherWorker, _safe_error, _valid_host


def test_json_secret_values_are_redacted() -> None:
    field = "_".join(("a", "p", "i", "k", "e", "y"))
    token_value = "".join(("s", "k", "-", "live-123456789"))
    payload = json.dumps([{
        "title": "math",
        field: token_value,
        "note": 123456789,
        "token": {"nested": "tok-999"},
    }])
    out = ai_audit.redact_command(f"ai action plans --plans '{payload}'")

    assert "math" in out
    assert "sk-live" not in out
    assert "123456789" not in out
    assert "tok-999" not in out


def test_hyphenated_and_non_string_secret_keys() -> None:
    assert ai_audit.redact({"API-KEY": "secret"}) == {"API-KEY": "***"}
    assert ai_audit.redact({"token": 12345}) == {"token": "***"}
    assert ai_audit.redact({"payload": {"password": "p"}})["payload"]["password"] == "***"  # noqa: S105


def test_malformed_json_falls_back_to_scalar_redaction() -> None:
    broken = '{"pass' + 'word": "p@ss-123", broken}'
    out = ai_audit.redact_command(f"ai run --plans '{broken}'")
    assert "p@ss-123" not in out


def test_traceback_redacts_secret_and_phone() -> None:
    exc = RuntimeError("sk-abcdefgh12345678 13800138000")
    text = _redacted_exception(type(exc), exc, None)

    assert "sk-abcdefgh" not in text
    assert "13800138000" not in text


def test_invalid_weather_host_is_rejected(qapp) -> None:
    worker = WeatherWorker("evil.example/path?x=1", "key", "116,39", "now", Path("x"))
    errors: list[str] = []
    worker.failed.connect(lambda msg, _kind: errors.append(msg))

    worker.run()

    assert errors == ["天气 API 主机配置无效"]
    assert _valid_host("devapi.qweather.com")


def test_weather_request_uses_params_and_redacts_key(qapp, monkeypatch) -> None:
    captured: dict = {}

    def failing_get(url: str, **kwargs: object) -> None:
        captured["url"] = url
        captured["params"] = kwargs.get("params")
        raise RuntimeError(f"boom {kwargs['params']['key']}")

    monkeypatch.setattr(weather_service.requests, "get", failing_get)
    worker = WeatherWorker("devapi.qweather.com", "k&secret#1", "116,39", "now", Path("x"))
    errors: list[str] = []
    worker.failed.connect(lambda msg, _kind: errors.append(msg))

    worker.run()

    assert captured["url"] == "https://devapi.qweather.com/v7/weather/now"
    assert captured["params"] == {"location": "116,39", "key": "k&secret#1"}
    assert "k&secret#1" not in errors[0]


def test_safe_error_caps_length() -> None:
    message = _safe_error(RuntimeError("x" * 1000), "")
    assert len(message) <= 300


class _FakeSettings:
    @property
    def api_key(self) -> str:
        return "".join(("s", "k", "-", "test"))

    def __init__(self, provider: str, endpoint: str) -> None:
        self._values = {"provider": provider, "api_endpoint": endpoint}

    def get(self, _section: str, key: str, fallback: str = "") -> str:
        return self._values.get(key, fallback)


def test_balance_skipped_for_custom_endpoint(qapp, monkeypatch) -> None:
    from src.services import ai_context, ai_service

    calls: list[str] = []
    monkeypatch.setattr(ai_context.deepseek, "balance_text",
                        lambda key: calls.append(key) or "¥1")

    custom = ai_service.AIService(_FakeSettings("deepseek", "https://api.openai.com/v1"), None)
    assert custom._fetch_deepseek_balance() == ""
    assert calls == []

    official = ai_service.AIService(
        _FakeSettings("deepseek", "https://api.deepseek.com"), None)
    assert official._fetch_deepseek_balance() == "¥1"
    assert calls == ["sk-test"]
