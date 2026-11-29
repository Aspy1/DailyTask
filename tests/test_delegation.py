"""CLI 委派给应用（`PLAN.md` P17 阶段 3 / 审查 #7）：通道决策 + 编解码 + **分帧**。

三个风险点：通道决策（连不上 / 连上没回应各走哪条路）、参数原样送达、
以及**字节流分帧** —— 本地 socket 不是消息流，一次读可能只有半帧。
"""

import json
import os
import subprocess
import sys
import uuid
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtNetwork import QLocalServer
from PySide6.QtTest import QTest

from src.services.single_instance import (
    BAD_REQUEST_MESSAGE,
    CHANNEL_DELEGATE,
    CHANNEL_DIRECT,
    CHANNEL_REFUSE,
    MAX_FRAME_CHARS,
    decide_channel,
    decode_reply,
    decode_request,
    encode_reply,
    encode_request,
    feed_buffer,
)


@pytest.mark.parametrize(("connected", "replied", "expected"), [
    (False, False, CHANNEL_DIRECT),      # 应用没跑 → CLI 自己写文件
    (True, True, CHANNEL_DELEGATE),      # 应用在跑且回应 → 交给它执行
    (True, False, CHANNEL_REFUSE),       # 连上但没回应（旧版本）→ 拒绝，不静默直写
])
def test_decide_channel(connected: bool, replied: bool, expected: str) -> None:
    assert decide_channel(connected, replied) == expected


def test_request_roundtrip_keeps_arguments_with_spaces() -> None:
    """参数里有空格 / 中文也必须原样送达 —— 这正是"传 argv 而不是命令串"的原因。"""
    argv = ["add_item", "--name", "抽纸 一提", "--quantity", "3"]
    assert decode_request(encode_request(argv).decode().strip()) == argv


@pytest.mark.parametrize(("argv", "legacy_line"), [
    ([], '{"argv": []}'),
    ([""], '{"argv": [""]}'),
    (["status"], '{"argv": ["status"]}'),
    (["--name", 'a "quoted" value'], r'{"argv": ["--name", "a \"quoted\" value"]}'),
    (["--notes", "first\nsecond"], r'{"argv": ["--notes", "first\nsecond"]}'),
    (["--name", "--looks-like-flag", "--option=value"],
     '{"argv": ["--name", "--looks-like-flag", "--option=value"]}'),
    (["add_item", "--name", "抽纸 一提"],
     r'{"argv": ["add_item", "--name", "\u62bd\u7eb8 \u4e00\u63d0"]}'),
])
def test_request_matches_fixed_legacy_frames(argv: list[str], legacy_line: str) -> None:
    """独立旧协议样本同时约束编码字段与解码兼容性。"""
    assert decode_request(legacy_line) == argv
    frame = encode_request(argv)
    assert isinstance(frame, bytes)
    assert frame.endswith(b"\n")
    assert frame.count(b"\n") == 1
    assert json.loads(frame.decode("utf-8")) == {"argv": argv}


@pytest.mark.parametrize("bad", [
    "not json", '{"nope": 1}', '{"argv": "x"}', "[]",
    '{"argv": ["status", null]}',
    '{"argv": ["status", 1]}',
    '{"argv": ["status", true]}',
    '{"argv": ["status", {}]}',
    '{"argv": ["status", []]}',
])
def test_bad_request_is_rejected(bad: str) -> None:
    """非法请求返回 None（服务端回错误，不崩）。"""
    assert decode_request(bad) is None


@pytest.mark.parametrize("extra_chars", [-1, 0, 1])
def test_request_character_limit(extra_chars: int) -> None:
    prefix, suffix = '{"argv":["', '"]}'
    argv = ["纸" * (MAX_FRAME_CHARS + extra_chars - len(prefix) - len(suffix))]
    line = prefix + argv[0] + suffix
    assert len(line) == MAX_FRAME_CHARS + extra_chars
    if extra_chars > 0:
        assert decode_request(line) is None
    else:
        assert decode_request(line) == argv


@pytest.mark.parametrize("bad", [
    "not json", '{"nope": 1}', '{"argv": "x"}', "[]",
    '{"argv": ["status", null]}',
    '{"argv": ["status", 1]}',
    '{"argv": ["status", true]}',
    '{"argv": ["status", {}]}',
    '{"argv": ["status", []]}',
])
def test_server_rejects_bad_request_without_dispatch(bad: str, monkeypatch, sandbox) -> None:
    from scripts import actions
    from src.app import App

    dispatch = Mock(return_value="unexpected dispatch")
    monkeypatch.setattr(actions, "run_argv_in_process", dispatch)
    manager = Mock()
    sock = Mock()
    sock.property.return_value = None
    sock.readAll.return_value = (bad + "\n").encode("utf-8")

    App._on_instance_message(SimpleNamespace(_data_manager=manager), sock)

    dispatch.assert_not_called()
    manager.reload_all.assert_not_called()
    manager.data_changed.emit.assert_not_called()
    sock.setProperty.assert_called_once_with("buf", b"")
    sock.write.assert_called_once()
    reply = sock.write.call_args.args[0]
    assert reply.endswith(b"\n")
    assert decode_reply(reply.decode("utf-8")) == (False, f"ERROR {BAD_REQUEST_MESSAGE}")
    sock.flush.assert_called_once()
    assert list(sandbox.iterdir()) == []


def test_reply_roundtrip() -> None:
    assert decode_reply(encode_reply(True, "OK 已添加").decode().strip()) == (True, "OK 已添加")


@pytest.mark.parametrize(("ok", "out", "legacy_line"), [
    (True, "", '{"ok": true, "out": ""}'),
    (False, "", '{"ok": false, "out": ""}'),
    (True, "OK 已添加", '{"ok": true, "out": "OK 已添加"}'),
    (True, "first\nsecond", r'{"ok": true, "out": "first\nsecond"}'),
    (False, 'ERROR "quoted"\n下一行',
     r'{"ok": false, "out": "ERROR \"quoted\"\n\u4e0b\u4e00\u884c"}'),
])
def test_reply_matches_fixed_legacy_frames(ok: bool, out: str, legacy_line: str) -> None:
    assert decode_reply(legacy_line) == (ok, out)
    frame = encode_reply(ok, out)
    assert isinstance(frame, bytes)
    assert frame.endswith(b"\n")
    assert frame.count(b"\n") == 1
    assert json.loads(frame.decode("utf-8")) == {"ok": ok, "out": out}
    buf, line = feed_buffer(b"", frame[:-1])
    assert line is None
    assert buf == frame[:-1]
    buf, line = feed_buffer(buf, frame[-1:])
    assert buf == b""
    assert line is not None
    assert decode_reply(line) == (ok, out)


@pytest.mark.parametrize("bad", [
    "garbage",                       # 不是 JSON
    "[]",                            # 不是对象
    '{"ok": 1, "out": "x"}',         # ok 不是 bool
    '{"ok": true}',                  # 缺 out
    '{"ok": true, "out": 5}',        # out 不是 str
])
def test_bad_reply_is_rejected(bad: str) -> None:
    """结构不对 → None，调用方必须**拒绝**，不能把原文当结果（审查 #7）。"""
    assert decode_reply(bad) is None


@pytest.mark.parametrize("bad", [
    "garbage", "[]", '{"ok": 1, "out": "x"}',
    '{"ok": true}', '{"ok": true, "out": 5}',
])
def test_cli_refuses_bad_reply_without_writing(bad: str, monkeypatch, sandbox, capsys) -> None:
    from scripts import actions, actions_core
    from src.services import single_instance

    argv = ["add_item", "--name", "must not write", "--quantity", "1"]
    sock = Mock()
    sock.waitForConnected.return_value = True
    sock.waitForReadyRead.return_value = True
    sock.readAll.return_value = (bad + "\n").encode("utf-8")
    monkeypatch.setattr("PySide6.QtNetwork.QLocalSocket", Mock(return_value=sock))
    channel, out = single_instance.delegate(argv)
    assert channel == CHANNEL_REFUSE
    assert out == single_instance.BAD_REPLY_MESSAGE
    sock.write.assert_called_once_with(encode_request(argv))
    sock.disconnectFromServer.assert_called_once()
    sock.abort.assert_called_once()
    sock.reset_mock()

    handler, execute, save = Mock(), Mock(), Mock()
    monkeypatch.setitem(actions.HANDLERS, "add_item", handler)
    monkeypatch.setattr(actions, "run_argv_in_process", execute)
    monkeypatch.setattr(actions, "save", save)
    monkeypatch.setattr(actions_core, "save", save)
    monkeypatch.setattr(actions, "_force_utf8_stdio", Mock())
    monkeypatch.setattr(sys, "argv", ["scripts/actions.py", *argv])
    actions.main()

    captured = capsys.readouterr()
    assert captured.out.startswith("ERROR ")
    assert single_instance.BAD_REPLY_MESSAGE in captured.out
    assert bad not in captured.out
    assert captured.err == ""
    sock.write.assert_called_once_with(encode_request(argv))
    handler.assert_not_called()
    execute.assert_not_called()
    save.assert_not_called()
    assert list(sandbox.iterdir()) == []


# ── 分帧（审查 #7）──────────────────────────────────────────

def test_feed_buffer_waits_for_full_line() -> None:
    """半帧不解析、凑齐换行才给出一行；多余的留在缓冲里等下一次。"""
    buf, line = feed_buffer(b"", b'{"argv": ["st')
    assert line is None
    assert buf == b'{"argv": ["st'

    buf, line = feed_buffer(buf, b'atus"]}\n')
    assert line == '{"argv": ["status"]}'
    assert buf == b""

    buf, line = feed_buffer(b"", b"a\nb\n")
    assert line == "a"
    assert buf == b"b\n", "第二行要留在缓冲里"

    buf, line = feed_buffer(buf, b"")
    assert line == "b"
    assert buf == b""
    buf, line = feed_buffer(buf, b"")
    assert line is None
    assert buf == b""


def test_feed_buffer_keeps_split_utf8_and_consumes_next_frame() -> None:
    payload = "纸巾\n".encode()
    next_frame = "下一帧\n".encode()
    buf = b""
    for size, byte in enumerate(payload[:-1], start=1):
        buf, line = feed_buffer(buf, bytes([byte]))
        assert line is None
        assert buf == payload[:size]

    buf, line = feed_buffer(buf, payload[-1:] + next_frame)
    assert line == "纸巾"
    assert buf == next_frame
    buf, line = feed_buffer(buf, b"")
    assert line == "下一帧"
    assert buf == b""


def test_delegate_end_to_end_assembles_fragmented_reply(qapp, tmp_path) -> None:
    """**真实 socket + 真 CLI 子进程**：服务端分两次写应答 → CLI 必须拼成完整帧。

    客户端放在独立进程里（就像真的 `scripts/actions.py`）—— 纯 Python 线程没有 Qt 事件
    分发器，`waitForReadyRead` 在那种线程里不工作（本轮踩过）。主线程扮演服务端，
    用事件循环驱动读取。

    用 `status`（只读）当命令：委派成功时它由"应用"执行，**不会**落到真实数据上。

    ⚠ 必须用**独立管道名**：真实应用在跑时也占着生产 key，两个 `QLocalServer` 可以同时
    listen，客户端连接会被真实应用接走 → 测试服务端永远等不到连接（2026-11-04 门禁实测，
    也正是用户开着应用时全量必红的原因）。子进程通过环境变量拿到同一个测试 key，
    仍然是"真 socket + 真 CLI 子进程"，只隔离管道名。数据目录也指向 `tmp_path`，
    子进程绝不读写真实 `data/`。
    """
    key = f"StudentSchedulerTest-{os.getpid()}-{uuid.uuid4().hex}"
    env = {
        **os.environ,
        "LIFE_ASSISTANT_SINGLE_INSTANCE_KEY": key,
        "LIFE_ASSISTANT_DATA_DIR": str(tmp_path),
    }
    QLocalServer.removeServer(key)
    server = QLocalServer()
    assert server.listen(key), "测试用监听起不来"
    payload = encode_reply(True, "OK 分片回复")

    proc = subprocess.Popen([sys.executable, "scripts/actions.py", "status"],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            env=env,
                            text=True, encoding="utf-8", errors="replace")
    conn = None
    for _ in range(200):                     # 等服务端接到连接
        qapp.processEvents()
        if server.hasPendingConnections():
            conn = server.nextPendingConnection()
            break
        QTest.qWait(20)
    assert conn is not None, "CLI 没连上来"
    request_buf = bytearray()
    for _ in range(50):                      # 等请求到达
        qapp.processEvents()
        request_buf.extend(bytes(conn.readAll()))
        if b"\n" in request_buf:
            break
        QTest.qWait(20)

    conn.write(payload[:4])                  # 先发半帧
    conn.flush()
    for _ in range(5):                       # 让客户端确实先收到这半帧
        qapp.processEvents()
        QTest.qWait(20)
    conn.write(payload[4:])                  # 再发剩下的
    conn.flush()

    out, _err = proc.communicate(timeout=20)
    server.close()
    QLocalServer.removeServer(key)

    request_line, terminator, remainder = bytes(request_buf).partition(b"\n")
    assert terminator == b"\n", "CLI 必须发送完整请求帧"
    assert remainder == b"", "CLI 只能发送一个 status 请求"
    assert json.loads(request_line.decode("utf-8")) == {"argv": ["status"]}
    assert proc.returncode == 0, f"CLI 退出失败：stdout={out!r}, stderr={_err!r}"
    assert _err == "", f"CLI 产生了诊断输出：{_err!r}"
    assert out.strip() == "OK 分片回复", f"分片必须被拼成完整帧，实际：{out!r}"


@pytest.mark.parametrize("split", [1, 4, -1])
def test_delegate_reads_both_fragments_before_decoding(split: int, monkeypatch) -> None:
    from src.services import single_instance

    payload = encode_reply(True, "OK 分片回复")
    decoder = Mock(wraps=single_instance.decode_reply)
    sock = Mock()
    sock.waitForConnected.return_value = True
    sock.waitForReadyRead.side_effect = [True, True]
    chunks = iter((payload[:split], payload[split:]))

    def read_chunk() -> bytes:
        decoder.assert_not_called()
        return next(chunks)

    sock.readAll.side_effect = read_chunk
    monkeypatch.setattr("PySide6.QtNetwork.QLocalSocket", Mock(return_value=sock))
    monkeypatch.setattr(single_instance.time, "monotonic", lambda: 0.0)
    monkeypatch.setattr(single_instance, "decode_reply", decoder)

    assert single_instance.delegate(["status"]) == (CHANNEL_DELEGATE, "OK 分片回复")
    assert sock.readAll.call_count == 2
    assert sock.waitForReadyRead.call_count == 2
    decoder.assert_called_once_with(payload[:-1].decode("utf-8"))
    sock.write.assert_called_once_with(encode_request(["status"]))
    sock.disconnectFromServer.assert_called_once()
    sock.abort.assert_called_once()


def test_delegate_does_not_decode_unterminated_reply(monkeypatch) -> None:
    from src.services import single_instance

    decoder = Mock(wraps=single_instance.decode_reply)
    sock = Mock()
    sock.waitForConnected.return_value = True
    sock.waitForReadyRead.side_effect = [True, False]
    sock.readAll.return_value = encode_reply(True, "OK 半帧")[:-1]
    monkeypatch.setattr("PySide6.QtNetwork.QLocalSocket", Mock(return_value=sock))
    monkeypatch.setattr(single_instance.time, "monotonic", lambda: 0.0)
    monkeypatch.setattr(single_instance, "decode_reply", decoder)

    assert single_instance.delegate(["status"]) == (CHANNEL_REFUSE, single_instance.REFUSE_MESSAGE)
    decoder.assert_not_called()
    sock.readAll.assert_called_once()
    assert sock.waitForReadyRead.call_count == 2
    sock.disconnectFromServer.assert_called_once()
    sock.abort.assert_called_once()
