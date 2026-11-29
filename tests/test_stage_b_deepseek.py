# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""Regression coverage for fix-018 / A02-0108 (host verification required)."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.services import deepseek


@pytest.mark.parametrize("payload", [
    None, [], "invalid", 1,
    {"balance_infos": None},
    {"balance_infos": {}},
    {"balance_infos": ""},
    {"balance_infos": [None]},
    {"balance_infos": [1]},
    {"balance_infos": [{"total_balance": None}]},
    {"balance_infos": [{"total_balance": "invalid"}]},
    {"balance_infos": [{"total_balance": "NaN"}]},
    {"balance_infos": [{"total_balance": "Infinity"}]},
    {"balance_infos": [{"total_balance": "-Infinity"}]},
    {"balance_infos": [{"total_balance": 10 ** 1000}]},
])
def test_fetch_balance_returns_error_for_invalid_response(monkeypatch, payload) -> None:
    response = SimpleNamespace(status_code=200, raise_for_status=lambda: None,
                               json=lambda: payload)
    request = Mock(return_value=response)
    monkeypatch.setattr(deepseek.requests, "get", request)
    result = deepseek.fetch_balance("test-key")
    assert result["error"]
    assert result["error_kind"] == "network"
    assert "total_balance" not in result
    request.assert_called_once()


@pytest.mark.parametrize("infos,expected", [
    ([], 0.0),
    ([{"total_balance": "12.50"}, {"total_balance": "-2.25"}], 10.25),
    ([{"total_balance": 0}], 0.0),
    ([{"total_balance": -1}], -1.0),
])
def test_fetch_balance_preserves_valid_response(monkeypatch, infos, expected) -> None:
    response = SimpleNamespace(status_code=200, raise_for_status=lambda: None,
                               json=lambda: {"balance_infos": infos})
    monkeypatch.setattr(deepseek.requests, "get", Mock(return_value=response))
    result = deepseek.fetch_balance("test-key")
    assert "error" not in result
    assert result["total_balance"] == expected
    assert result["balance_infos"] == infos
    assert result["is_available"] is (expected > 0)
    assert result["currency"] == "CNY"
    assert result["timestamp"]
