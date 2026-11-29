# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""fix-045 parser regressions; pending host verification."""

import json
import sys
from typing import Never

import pytest

from src.services import single_instance as single


@pytest.mark.parametrize("value", [None, 1, True, {}, ["nested"]])
def test_request_rejects_non_string_arguments(value) -> None:
    assert single.decode_request(json.dumps({"argv": ["status", value]})) is None


@pytest.mark.parametrize("argv", [[], ["status"], ["add_item", "--name", "a b", "\u7eb8"]])
def test_request_keeps_string_arguments_unchanged(argv) -> None:
    assert single.decode_request(single.encode_request(argv).decode("utf-8")) == argv


@pytest.mark.parametrize("decoder", [single.decode_request, single.decode_reply])
@pytest.mark.parametrize("error", [ValueError, RecursionError])
def test_parser_failures_are_rejected(monkeypatch, decoder, error) -> None:
    def fail_parse(line) -> Never:
        raise error("injected JSON parser limit")
    monkeypatch.setattr(single.json, "loads", fail_parse)
    assert decoder("{}") is None


@pytest.mark.parametrize("decoder", [single.decode_request, single.decode_reply])
def test_deep_json_is_rejected_without_escaping_recursion_error(decoder) -> None:
    depth = sys.getrecursionlimit() + 100
    line = "[" * depth + "0" + "]" * depth
    assert decoder(line) is None


def test_request_rejects_oversized_integer_argument() -> None:
    assert single.decode_request('{"argv":[' + "9" * 10000 + "]}") is None


@pytest.mark.parametrize("decoder", [single.decode_request, single.decode_reply])
def test_oversized_frame_is_rejected_before_parsing(monkeypatch, decoder) -> None:
    monkeypatch.setattr(single, "MAX_FRAME_CHARS", 64)

    def unexpected_parse(line) -> Never:
        raise AssertionError("oversized frames must not reach JSON parsing")
    monkeypatch.setattr(single.json, "loads", unexpected_parse)
    assert decoder(" " * 65) is None


@pytest.mark.parametrize(("decoder", "line", "expected"), [
    (single.decode_request, '{"argv":["status"]}', ["status"]),
    (single.decode_reply, '{"ok":false,"out":"ERROR"}', (False, "ERROR")),
])
def test_frame_at_size_limit_is_accepted(monkeypatch, decoder, line, expected) -> None:
    monkeypatch.setattr(single, "MAX_FRAME_CHARS", len(line))
    assert decoder(line) == expected
