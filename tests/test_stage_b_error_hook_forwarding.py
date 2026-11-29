# ruff: noqa: ANN002, ANN201
# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""Logging failures must not prevent forwarding the original exception."""

import logging
import sys
import threading
from typing import Never

import pytest

from src.services import error_hook


@pytest.fixture
def previous_calls(monkeypatch):
    calls = []
    monkeypatch.setattr(error_hook, "_INSTALLED", False)
    monkeypatch.setattr(sys, "excepthook", lambda *args: calls.append(args))
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)
    error_hook.install_exception_hooks()
    return calls


class _FailingHandler(logging.Handler):
    def emit(self, record) -> None:
        raise RuntimeError("handler failed")


@pytest.fixture
def failing_logger(monkeypatch, caplog):
    logger = logging.getLogger(error_hook.LOGGER_NAME)
    caplog.set_level(logging.ERROR, logger=error_hook.LOGGER_NAME)
    monkeypatch.setattr(logger, "handlers", [_FailingHandler()])
    monkeypatch.setattr(logger, "propagate", False)
    monkeypatch.setattr(logger, "disabled", False)
    return logger


def test_handler_failure_still_forwards_original_exception(previous_calls, failing_logger) -> None:
    exc = ValueError("original")
    with pytest.raises(RuntimeError, match="handler failed"):
        sys.excepthook(ValueError, exc, None)
    assert previous_calls == [(ValueError, exc, None)]


def test_formatter_failure_still_forwards_original_exception(monkeypatch, previous_calls) -> None:
    def fail_format(*args) -> Never:
        raise RuntimeError("formatting failed")

    monkeypatch.setattr(error_hook.traceback, "format_exception", fail_format)
    exc = ValueError("original")
    with pytest.raises(RuntimeError, match="formatting failed"):
        sys.excepthook(ValueError, exc, None)
    assert previous_calls == [(ValueError, exc, None)]


def test_keyboard_interrupt_bypasses_logging(previous_calls, failing_logger) -> None:
    exc = KeyboardInterrupt()
    sys.excepthook(KeyboardInterrupt, exc, None)
    assert previous_calls == [(KeyboardInterrupt, exc, None)]


def test_successful_logging_forwards_once(previous_calls, caplog) -> None:
    exc = ValueError("original")
    with caplog.at_level(logging.ERROR, logger=error_hook.LOGGER_NAME):
        sys.excepthook(ValueError, exc, None)
    assert previous_calls == [(ValueError, exc, None)]
    assert any("original" in record.getMessage() for record in caplog.records)


def test_redacted_exception_hides_phone_and_token() -> None:
    try:
        raise ValueError("phone 13812345678 token sk-abcdefgh12345678")  # pragma: allowlist secret
    except ValueError:
        exc_type, exc, tb = sys.exc_info()
        text = error_hook._redacted_exception(exc_type, exc, tb)
    assert "13812345678" not in text  # pragma: allowlist secret
    assert "sk-abcdefgh12345678" not in text


def test_thread_hook_logs_and_redacts_thread_name(previous_calls, caplog) -> None:
    thread = threading.Thread(target=lambda: None, name="phone 13812345678")
    args = threading.ExceptHookArgs((ValueError, ValueError("boom"), None, thread))
    with caplog.at_level(logging.ERROR, logger=error_hook.LOGGER_NAME):
        threading.excepthook(args)
    text = "".join(record.getMessage() for record in caplog.records)
    assert "未捕获异常" in text
    assert "13812345678" not in text  # pragma: allowlist secret
