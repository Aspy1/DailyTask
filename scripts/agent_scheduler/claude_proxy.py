# ruff: noqa: ANN002, ANN202, S104, S310
"""Anthropic Messages → OpenAI Responses 代理。

用途：Claude Code CLI 只会说 Anthropic `/v1/messages`，而星驰网关只开放
`/v1/responses`。本代理把请求/响应和工具调用做双向转换，并合成 Anthropic SSE。

启动：
    python scripts/agent_scheduler/claude_proxy.py --port 8787
Claude Code：
    ANTHROPIC_BASE_URL=http://host.docker.internal:8787
    ANTHROPIC_API_KEY=dummy
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import sqlite3
import sys
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

UPSTREAM = "https://api.xingchiapi.com/v1/responses"
MODEL = "gpt-6.1-sol"
UA = "codex_cli_rs/0.172.0"


def _load_key() -> str:
    key = os.environ.get("XINGCHI_KEY", "")
    if key:
        return key
    db = Path.home() / ".cc-switch" / "cc-switch.db"
    con = sqlite3.connect(db)
    row = con.execute(
        "select settings_config from providers where website_url like '%xingchi%'").fetchone()
    con.close()
    return json.loads(row[0])["auth"]["OPENAI_API_KEY"]


def _text_of(content) -> str:
    if isinstance(content, str):
        return content
    parts = []
    for block in content or []:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(str(block.get("text") or ""))
    return "\n".join(part for part in parts if part)


def _tool_output(content) -> str:
    if isinstance(content, str):
        return content
    parts = []
    for block in content or []:
        if isinstance(block, dict):
            if block.get("type") == "text":
                parts.append(str(block.get("text") or ""))
            else:
                parts.append(json.dumps(block, ensure_ascii=False))
        else:
            parts.append(str(block))
    return "\n".join(part for part in parts if part)


def _image_item(block: dict) -> dict | None:
    source = block.get("source") or {}
    if source.get("type") == "base64":
        data = f"data:{source.get('media_type', 'image/png')};base64,{source.get('data', '')}"
        return {"type": "input_image", "image_url": data}
    return None


def _assistant_items(content) -> list[dict]:
    blocks = content if isinstance(content, list) else [{"type": "text", "text": content}]
    items: list[dict] = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text":
            items.append({"type": "message", "role": "assistant",
                          "content": [{"type": "output_text", "text": str(block.get("text") or "")}]})
        elif block.get("type") == "tool_use":
            items.append({"type": "function_call", "call_id": str(block.get("id") or ""),
                          "name": str(block.get("name") or ""),
                          "arguments": json.dumps(block.get("input") or {}, ensure_ascii=False)})
    return items


def _user_items(content) -> list[dict]:
    if isinstance(content, str):
        return [{"role": "user", "content": [{"type": "input_text", "text": content}]}]
    items: list[dict] = []
    pending: list[str] = []

    def flush() -> None:
        if pending:
            items.append({"role": "user", "content": [
                {"type": "input_text", "text": "\n".join(pending)}]})
            pending.clear()

    for block in content or []:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text":
            pending.append(str(block.get("text") or ""))
        elif block.get("type") == "tool_result":
            flush()
            items.append({"type": "function_call_output",
                          "call_id": str(block.get("tool_use_id") or ""),
                          "output": _tool_output(block.get("content"))})
        elif block.get("type") == "image":
            image = _image_item(block)
            if image:
                flush()
                items.append({"role": "user", "content": [image]})
    flush()
    return items


def _tool_specs(tools: list) -> list[dict]:
    return [{"type": "function", "name": tool["name"],
             "description": str(tool.get("description") or ""),
             "parameters": tool.get("input_schema") or {"type": "object", "properties": {}}}
            for tool in tools if tool.get("name")]


def _tool_choice(body: dict):
    choice = body.get("tool_choice") or {}
    if choice.get("type") == "any":
        return "required"
    if choice.get("type") == "tool" and choice.get("name"):
        return {"type": "function", "name": choice["name"]}
    return "auto"


def to_responses_request(body: dict, model: str = MODEL) -> dict:
    items: list[dict] = []
    for message in body.get("messages") or []:
        content = message.get("content")
        items.extend(_assistant_items(content) if message.get("role") == "assistant"
                     else _user_items(content))
    payload = {"model": model, "input": items, "store": False, "stream": False,
               "tool_choice": _tool_choice(body)}
    system = _text_of(body.get("system"))
    if system:
        payload["instructions"] = system
    tools = _tool_specs(body.get("tools") or [])
    if tools:
        payload["tools"] = tools
    if body.get("max_tokens"):
        payload["max_output_tokens"] = body["max_tokens"]
    return payload


def from_responses_response(data: dict, model: str = MODEL) -> dict:
    blocks = []
    has_tool = False
    for item in data.get("output") or []:
        if item.get("type") == "message":
            for part in item.get("content") or []:
                if part.get("type") == "output_text" and part.get("text"):
                    blocks.append({"type": "text", "text": part["text"]})
        elif item.get("type") == "function_call":
            has_tool = True
            try:
                args = json.loads(item.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            blocks.append({"type": "tool_use", "id": item.get("call_id") or item.get("id") or "",
                           "name": item.get("name") or "", "input": args})
    usage = data.get("usage") or {}
    return {
        "id": data.get("id") or "msg_proxy",
        "type": "message", "role": "assistant", "model": model,
        "content": blocks,
        "stop_reason": "tool_use" if has_tool else "end_turn",
        "stop_sequence": None,
        "usage": {"input_tokens": int(usage.get("input_tokens", 0) or 0),
                  "output_tokens": int(usage.get("output_tokens", 0) or 0)},
    }


def sse_events(message: dict) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    start = dict(message)
    start["content"] = []
    start["stop_reason"] = None
    start["usage"] = {"input_tokens": message["usage"]["input_tokens"], "output_tokens": 0}
    events.append(("message_start", {"type": "message_start", "message": start}))
    for index, block in enumerate(message.get("content") or []):
        if block["type"] == "text":
            events.append(("content_block_start", {"type": "content_block_start", "index": index,
                                                   "content_block": {"type": "text", "text": ""}}))
            events.append(("content_block_delta", {"type": "content_block_delta", "index": index,
                                                   "delta": {"type": "text_delta", "text": block["text"]}}))
        else:
            events.append(("content_block_start", {"type": "content_block_start", "index": index,
                                                   "content_block": {"type": "tool_use", "id": block["id"],
                                                                     "name": block["name"], "input": {}}}))
            chunk = json.dumps(block.get("input") or {}, ensure_ascii=False)
            events.append(("content_block_delta", {"type": "content_block_delta", "index": index,
                                                   "delta": {"type": "input_json_delta",
                                                             "partial_json": chunk}}))
        events.append(("content_block_stop", {"type": "content_block_stop", "index": index}))
    events.append(("message_delta", {"type": "message_delta",
                                     "delta": {"stop_reason": message["stop_reason"]},
                                     "usage": {"output_tokens": message["usage"]["output_tokens"]}}))
    events.append(("message_stop", {"type": "message_stop"}))
    return events


class Proxy:
    def __init__(self, key: str, model: str = MODEL) -> None:
        self.key = key
        self.model = model
        self.lock = threading.Lock()

    def call(self, payload: dict) -> dict:
        req = urllib.request.Request(
            UPSTREAM, data=json.dumps(payload).encode(),
            headers={"Authorization": "Bearer " + self.key,
                     "Content-Type": "application/json",
                     "User-Agent": UA, "originator": "codex_cli_rs"},
            method="POST")
        with urllib.request.urlopen(req, timeout=600) as response:
            return json.loads(response.read())


class Handler(BaseHTTPRequestHandler):
    proxy: Proxy

    def log_message(self, *_args) -> None:
        return

    def _send(self, status: int, body: bytes, kind: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            self._send(400, b'{"error":"bad json"}', "application/json")
            return
        path = self.path.split("?", 1)[0]
        if path.endswith("/count_tokens"):
            text = json.dumps(body)
            self._send(200, json.dumps({"input_tokens": max(1, len(text) // 4)}).encode(),
                       "application/json")
            return
        if not path.endswith("/messages"):
            self._send(404, b'{"error":"not found"}', "application/json")
            return
        try:
            upstream = self.proxy.call(to_responses_request(body, self.proxy.model))
            message = from_responses_response(upstream, self.proxy.model)
        except urllib.error.HTTPError as exc:
            detail = exc.read(500).decode("utf-8", "replace")
            self._send(exc.code, json.dumps({"error": detail}).encode(), "application/json")
            return
        except Exception as exc:  # noqa: BLE001
            self._send(502, json.dumps({"error": str(exc)}).encode(), "application/json")
            return
        if body.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            for event, data in sse_events(message):
                payload = f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
                self.wfile.write(payload.encode())
                self.wfile.flush()
            return
        self._send(200, json.dumps(message, ensure_ascii=False).encode(), "application/json")


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--model", default=MODEL)
    args = parser.parse_args()
    Handler.proxy = Proxy(_load_key(), args.model)
    server = ThreadingHTTPServer(("0.0.0.0", args.port), Handler)
    print(f"proxy http://0.0.0.0:{args.port} -> {UPSTREAM} model={args.model}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
