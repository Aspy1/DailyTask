"""Anthropic ↔ Responses 转换的纯函数测试。"""

from scripts.agent_scheduler import claude_proxy as proxy


def test_request_maps_system_tools_and_tool_result() -> None:
    body = {
        "system": "you are a coder",
        "tools": [{"name": "Bash", "description": "run",
                   "input_schema": {"type": "object", "properties": {"command": {"type": "string"}}}}],
        "messages": [
            {"role": "user", "content": "run pwd"},
            {"role": "assistant", "content": [
                {"type": "text", "text": "ok"},
                {"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {"command": "pwd"}},
            ]},
            {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "toolu_1", "content": "/workspace"},
            ]},
        ],
    }
    payload = proxy.to_responses_request(body)
    assert payload["instructions"] == "you are a coder"
    assert payload["tools"][0]["name"] == "Bash"
    assert payload["tool_choice"] == "auto"
    kinds = [item.get("type") for item in payload["input"]]
    assert "function_call" in kinds
    assert "function_call_output" in kinds
    call = next(item for item in payload["input"] if item.get("type") == "function_call")
    assert call["call_id"] == "toolu_1"
    assert call["arguments"] == '{"command": "pwd"}'


def test_response_maps_text_and_tool_use() -> None:
    data = {
        "id": "resp_1",
        "output": [
            {"type": "message", "content": [{"type": "output_text", "text": "hello"}]},
            {"type": "function_call", "call_id": "call_1", "name": "Bash",
             "arguments": '{"command": "pwd"}'},
        ],
        "usage": {"input_tokens": 10, "output_tokens": 5},
    }
    message = proxy.from_responses_response(data)
    assert message["stop_reason"] == "tool_use"
    assert message["content"][0] == {"type": "text", "text": "hello"}
    tool = message["content"][1]
    assert tool["type"] == "tool_use" and tool["id"] == "call_1"
    assert tool["input"] == {"command": "pwd"}


def test_sse_contains_start_delta_and_stop() -> None:
    message = {
        "id": "msg_1", "type": "message", "role": "assistant", "model": "m",
        "content": [{"type": "text", "text": "hi"}],
        "stop_reason": "end_turn", "stop_sequence": None,
        "usage": {"input_tokens": 1, "output_tokens": 2},
    }
    names = [name for name, _data in proxy.sse_events(message)]
    assert names[0] == "message_start"
    assert names[-1] == "message_stop"
    assert "content_block_delta" in names
    assert "message_delta" in names
