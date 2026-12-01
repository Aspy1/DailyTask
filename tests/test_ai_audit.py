# ruff: noqa: ANN202
"""只追加审计日志（H4/P1）：JSONL 可解析、**脱敏**、轮转。

红线（`AGENTS.md` §0）：日志会进 `data/` 仓库 —— 备注原文、手机号、密钥都不许落盘。
"""

import builtins
import json
import shlex
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from threading import Barrier
from unittest.mock import Mock, mock_open

import pytest

from src.services import ai_audit


def _log(tmp_path) -> ai_audit.AuditLog:
    return ai_audit.AuditLog(tmp_path / "ai_actions.jsonl")


def test_append_is_one_json_line_per_event(tmp_path) -> None:
    log = _log(tmp_path)
    log.request("req1", model="deepseek-chat", user_text="记一包抽纸")
    log.action("req1", 'python scripts/actions.py add_item --name "抽纸"',
               operation="add_item", level="low_write", status="OK add_item i_001")
    log.verify("req1", "add_item", state="verified", detail="在清单里", checked=1, total=2)

    lines = log.path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3
    records = [json.loads(line) for line in lines]
    assert [r["kind"] for r in records] == ["request", "action", "verify"]
    assert all("ts" in r for r in records)
    assert records[2]["checked"] == 1 and records[2]["total"] == 2
    assert log.read() == records

    payloads = [{key: value for key, value in record.items() if key != "ts"}
                for record in records]
    payloads[1]["command"] = shlex.split(payloads[1]["command"])
    assert payloads == [
        {"kind": "request", "request_id": "req1", "model": "deepseek-chat",
         "user_text": "记一包抽纸"},
        {"kind": "action", "request_id": "req1", "operation": "add_item",
         "level": "low_write", "status": "OK add_item i_001",
         "command": ["python", "scripts/actions.py", "add_item", "--name", "抽纸"]},
        {"kind": "verify", "request_id": "req1", "command": "add_item",
         "state": "verified", "detail": "在清单里", "checked": 1, "total": 2},
    ]
    for record in records:
        assert isinstance(record["ts"], str)
        timestamp = datetime.fromisoformat(record["ts"])
        assert timestamp.tzinfo is not None
        assert timestamp.utcoffset().total_seconds() == 0


def test_append_preserves_existing_events_after_reopening(sandbox) -> None:
    log = _log(sandbox)
    original = log.request("earlier", model="first")
    prefix = log.path.read_bytes()
    reopened = ai_audit.AuditLog(log.path)
    appended = reopened.request("later", model="second")
    contents = log.path.read_bytes()
    assert contents.startswith(prefix)
    assert contents.endswith(b"\n")
    records = [json.loads(line) for line in contents.splitlines()]
    assert records == [original, appended]
    assert [record["request_id"] for record in records] == ["earlier", "later"]
    assert [record["model"] for record in records] == ["first", "second"]
    assert reopened.read() == records


def test_concurrent_append_keeps_every_request_and_payload(sandbox) -> None:
    log = _log(sandbox)
    workers = 4
    gate = Barrier(workers)

    def write(index):
        gate.wait(timeout=5)
        return log.verify(f"parallel-{index}", "add_item", state="verified",
                          detail=f"row {index}", checked=index, total=workers)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(write, index) for index in range(workers)]
        returned = [future.result(timeout=5) for future in futures]
    contents = log.path.read_bytes()
    assert contents.endswith(b"\n")
    records = [json.loads(line) for line in contents.splitlines()]
    assert len(records) == workers
    by_id = {record["request_id"]: record for record in records}
    assert set(by_id) == {f"parallel-{index}" for index in range(workers)}
    for index in range(workers):
        record = by_id[f"parallel-{index}"]
        assert record == returned[index]
        assert {key: value for key, value in record.items() if key != "ts"} == {
            "kind": "verify", "request_id": f"parallel-{index}",
            "command": "add_item", "state": "verified", "detail": f"row {index}",
            "checked": index, "total": workers,
        }
    assert log.read() == records


def test_notes_are_redacted(tmp_path) -> None:
    """⭐ 备注原文不落盘（它可能在 `private/` 或用户备注里）。"""
    log = ai_audit.AuditLog(tmp_path / "a.jsonl")
    record = log.action("r", 'python scripts/actions.py add_item --name "x"',
                        operation="add_item", note="这是我家的地址：某路 1 号", notes="秘密")
    assert record["note"] == ai_audit.REDACTED
    assert record["notes"] == ai_audit.REDACTED
    assert "某路" not in log.path.read_text(encoding="utf-8")

    contents = log.path.read_text(encoding="utf-8")
    stored = json.loads(contents)
    assert stored == record
    assert stored["note"] == ai_audit.REDACTED
    assert stored["notes"] == ai_audit.REDACTED
    assert "这是我家的地址：某路 1 号" not in contents
    assert "秘密" not in contents
    assert stored["kind"] == "action" and stored["request_id"] == "r"
    assert stored["operation"] == "add_item"
    assert shlex.split(stored["command"]) == [
        "python", "scripts/actions.py", "add_item", "--name", "x",
    ]


def test_phone_and_keys_are_redacted_even_in_free_text(tmp_path) -> None:
    """自由文本（用户原话 / 命令）里的手机号与密钥也要挡掉。"""
    log = ai_audit.AuditLog(tmp_path / "a.jsonl")
    record = log.request("r", user_text="我的手机号 13812345678，key 是 sk-abcdefgh12345678",
                         command='python scripts/actions.py add_item --notes "13812345678"')
    blob = json.dumps(record, ensure_ascii=False)
    assert "13812345678" not in blob
    assert "sk-abcdefgh12345678" not in blob
    assert "1**********" in blob

    contents = log.path.read_text(encoding="utf-8")
    stored = json.loads(contents)
    assert stored == record
    assert "13812345678" not in contents
    assert "sk-abcdefgh12345678" not in contents
    assert stored["kind"] == "request" and stored["request_id"] == "r"


@pytest.mark.parametrize("phone,credential,mask", [
    ("13812345678", "sk-" + "test_abcdefgh123456", "sk-***"),
    ("19987654321", "sk-" + "proj-demo_test-123456", "sk-***"),
    ("15912345678", "Bearer " + "demo.token-12345", "Bearer ***"),
    ("18912345678", "bEaReR " + "demo_token456", "Bearer ***"),
])
def test_free_text_secrets_in_retained_command_are_redacted(
    sandbox, phone, credential, mask,
) -> None:
    log = _log(sandbox)
    record = log.action(
        "retained", f'python scripts/actions.py add_item --name "call {phone} {credential}"',
        operation="add_item", quantity=2,
    )
    contents = log.path.read_text(encoding="utf-8")
    stored = json.loads(contents)
    assert stored == record
    for event in (record, stored):
        assert shlex.split(event["command"]) == [
            "python", "scripts/actions.py", "add_item", "--name", f"call 1********** {mask}",
        ]
        assert event["operation"] == "add_item" and event["quantity"] == 2
        assert phone not in json.dumps(event, ensure_ascii=False)
        assert credential not in json.dumps(event, ensure_ascii=False)
    assert phone not in contents
    assert credential not in contents


def test_note_values_inside_command_are_redacted(tmp_path) -> None:
    """⭐ 探针回归：`--notes "…"` 的值不能跟着 command 原样落盘。"""
    log = ai_audit.AuditLog(tmp_path / "a.jsonl")
    record = log.action(
        "r",
        'python scripts/actions.py add_item --name "抽纸" --notes "我家地址：某路 1 号"')
    assert "某路" not in json.dumps(record, ensure_ascii=False)
    assert "--notes ***" in record["command"]
    assert "我家地址" not in log.path.read_text(encoding="utf-8")

    stored = json.loads(log.path.read_text(encoding="utf-8"))
    assert stored == record
    for event in (record, stored):
        assert shlex.split(event["command"]) == [
            "python", "scripts/actions.py", "add_item", "--name", "抽纸", "--notes", "***",
        ]


@pytest.mark.parametrize("argument,redacted_args", [
    ('--note "private memo"', ["--note", "***"]),
    ("--notes 'private memo'", ["--notes", "***"]),
    ("--notes private", ["--notes", "***"]),
    ('--notes="private memo"', ["--notes=***"]),
    ('"--notes=private memo"', ["--notes=***"]),
    ("'--note=private memo'", ["--note=***"]),
    ("--NOTES='private memo'", ["--NOTES=***"]),
    ('--notes-text "private memo"', ["--notes-text", "***"]),
    ('--note=private --notes "private memo"', ["--note=***", "--notes", "***"]),
])
def test_note_command_syntax_preserves_safe_arguments(sandbox, argument, redacted_args) -> None:
    log = _log(sandbox)
    record = log.action(
        "syntax", f'python scripts/actions.py add_item --name "tissue box" {argument} --quantity 2',
    )
    contents = log.path.read_text(encoding="utf-8")
    stored = json.loads(contents)
    assert stored == record
    for event in (record, stored):
        assert shlex.split(event["command"]) == [
            "python", "scripts/actions.py", "add_item", "--name", "tissue box",
            *redacted_args, "--quantity", "2",
        ]
        assert "private" not in event["command"]
    assert "private" not in contents


def test_json_note_fields_inside_plans_are_redacted(tmp_path) -> None:
    """`replace_plans --plans '[{"note":"…"}]'` 里的备注也要剥掉。"""
    log = ai_audit.AuditLog(tmp_path / "a.jsonl")
    record = log.action(
        "r",
        'python scripts/actions.py replace_plans --plans '
        '\'[{"title":"复习","note":"秘密计划"}]\'')
    assert "秘密计划" not in json.dumps(record, ensure_ascii=False)
    assert '"note":"***"' in record["command"]

    contents = log.path.read_text(encoding="utf-8")
    stored = json.loads(contents)
    assert stored == record
    assert "秘密计划" not in contents
    for event in (record, stored):
        args = shlex.split(event["command"])
        assert args[:4] == ["python", "scripts/actions.py", "replace_plans", "--plans"]
        assert len(args) == 5
        assert json.loads(args[4]) == [{"title": "复习", "note": "***"}]


@pytest.mark.parametrize("indent", [None, 2])
def test_nested_plans_redact_escaped_notes_and_preserve_titles(sandbox, indent) -> None:
    log = _log(sandbox)
    plans = [
        {"title": "first", "note": 'private "quoted"\npath\\end',
         "steps": [{"title": "child", "notes": "nested secret"}]},
        {"title": "second", "notes": "second secret", "done": False},
    ]
    encoded = shlex.quote(json.dumps(plans, ensure_ascii=False, indent=indent))
    record = log.action("plans", f"python scripts/actions.py replace_plans --plans {encoded}")
    contents = log.path.read_text(encoding="utf-8")
    stored = json.loads(contents)
    assert stored == record
    for event in (record, stored):
        args = shlex.split(event["command"])
        assert args[:4] == ["python", "scripts/actions.py", "replace_plans", "--plans"]
        assert len(args) == 5
        assert json.loads(args[4]) == [
            {"title": "first", "note": "***", "steps": [{"title": "child", "notes": "***"}]},
            {"title": "second", "notes": "***", "done": False},
        ]
    for secret in ("private", "nested secret", "second secret"):
        assert secret not in contents


def test_malformed_plans_container_still_redacts_complete_note_values(sandbox) -> None:
    log = _log(sandbox)
    payload = '[{"title":"keep","note":"broken private"}'
    record = log.action(
        "broken-json", f"python scripts/actions.py replace_plans --plans {shlex.quote(payload)}",
    )
    contents = log.path.read_text(encoding="utf-8")
    stored = json.loads(contents)
    assert stored == record
    for event in (record, stored):
        assert shlex.split(event["command"]) == [
            "python", "scripts/actions.py", "replace_plans", "--plans",
            '[{"title":"keep","note":"***"}',
        ]
    assert "broken private" not in contents


def test_unclosed_plans_shell_quote_hides_the_entire_command(sandbox) -> None:
    log = _log(sandbox)
    record = log.action(
        "broken-shell", 'python scripts/actions.py replace_plans --plans \'[{"note":"private"}]',
    )
    contents = log.path.read_text(encoding="utf-8")
    stored = json.loads(contents)
    assert stored == record
    assert record["command"] == ai_audit.REDACTED
    assert stored["command"] == ai_audit.REDACTED
    assert stored["request_id"] == "broken-shell" and stored["kind"] == "action"
    assert "private" not in contents


def test_request_user_stores_only_hash_and_length(tmp_path) -> None:
    """⭐ 用户原话只留指纹 + 长度，不落原文（备注可能在原话里）。"""
    log = ai_audit.AuditLog(tmp_path / "a.jsonl")
    text = "帮我记一下：我家地址是某路 1 号，手机 13812345678"
    record = log.request_user("r", text)
    assert "某路" not in json.dumps(record, ensure_ascii=False)
    assert record["user_text_len"] == len(text)
    assert len(record["user_text_sha256"]) == 16

    contents = log.path.read_text(encoding="utf-8")
    stored = json.loads(contents)
    assert stored == record
    expected = {
        "kind": "request", "request_id": "r", "user_text_len": len(text),
        "user_text_sha256": sha256(text.encode("utf-8")).hexdigest()[:16],
    }
    for event in (record, stored):
        assert {key: value for key, value in event.items() if key != "ts"} == expected
    assert text not in contents
    assert "某路" not in contents
    assert "13812345678" not in contents


@pytest.mark.parametrize("text", ["", "a", "位置🏠e\u0301\nline"])
def test_request_user_hash_and_character_count_boundaries(sandbox, text) -> None:
    log = _log(sandbox)
    record = log.request_user("boundary", text, model="safe-model")
    stored = json.loads(log.path.read_text(encoding="utf-8"))
    assert stored == record
    expected = {
        "kind": "request", "request_id": "boundary", "model": "safe-model",
        "user_text_len": len(text),
        "user_text_sha256": sha256(text.encode("utf-8")).hexdigest()[:16],
    }
    for event in (record, stored):
        assert {key: value for key, value in event.items() if key != "ts"} == expected


@pytest.mark.parametrize("evidence,expected_evidence,secrets", [
    ("本次账本：验收通过 1", "本次账本：验收通过 1", ()),
    ("本次账本：验收通过 1；手机 13812345678；密钥 sk-" + "test_abcdefgh123456"
     + "；凭据 bEaReR demo.token-12345",
     "本次账本：验收通过 1；手机 1**********；密钥 sk-***；凭据 Bearer ***",
     ("13812345678", "test_abcdefgh123456", "demo.token-12345")),
])
def test_claim_and_evidence_are_recorded_without_raw_claim(
    sandbox, evidence, expected_evidence, secrets,
) -> None:
    log = _log(sandbox)
    claim = "已记录：秘密地址🏠é\n第二行"
    record = log.claim("r", claim, evidence)
    contents = log.path.read_bytes()
    assert contents.endswith(b"\n")
    assert len(contents.splitlines()) == 1
    stored = json.loads(contents)
    assert stored == record
    expected = {
        "kind": "claim", "request_id": "r", "claim_len": len(claim),
        "claim_sha256": sha256(claim.encode("utf-8")).hexdigest()[:16],
        "evidence": expected_evidence,
    }
    for event in (record, stored):
        assert {key: value for key, value in event.items() if key != "ts"} == expected
        blob = json.dumps(event, ensure_ascii=False)
        for secret in (claim, "秘密地址", *secrets):
            assert secret not in blob
    for secret in (claim, "秘密地址", *secrets):
        assert secret.encode("utf-8") not in contents
    assert log.read() == [stored]


@pytest.mark.parametrize("secret_key,token_key", [
    ("api_" + "key", "to" + "ken"),
    ("API_" + "KEY", "TO" + "KEN"),
    ("Api_" + "Key", "To" + "KeN"),
])
def test_secret_key_names_are_redacted_but_ordinary_keys_are_not(sandbox, secret_key, token_key) -> None:
    """完整敏感键忽略大小写、递归脱敏；近似普通键及落盘内容也要核对。"""
    log = _log(sandbox)
    ordinary = {
        "kind": "action", "key_count": 3,
        f"{secret_key}_count": 2, f"{token_key}_count": 1,
        f"not_{secret_key}": "keep-prefix", f"{token_key}ized": "keep-suffix",
    }
    # 普通占位值不命中自由文本脱敏，确保测到的是完整键名匹配。
    secrets = tuple(f"private-value-{index}" for index in range(6))
    payload = {
        **ordinary, secret_key: secrets[0], token_key: secrets[1],
        "nested": {
            **ordinary, secret_key: secrets[2], token_key: secrets[3],
            "items": [{**ordinary, secret_key: secrets[4], token_key: secrets[5]}],
        },
    }
    record = log.append("misc", **payload)
    contents = log.path.read_text(encoding="utf-8")
    lines = contents.splitlines()
    assert len(lines) == 1
    stored = json.loads(lines[0])
    redacted_fields = {secret_key: ai_audit.REDACTED, token_key: ai_audit.REDACTED}
    expected = {
        **ordinary, **redacted_fields,
        "nested": {
            **ordinary, **redacted_fields,
            "items": [{**ordinary, **redacted_fields}],
        },
    }
    assert stored == record
    for event in (record, stored):
        assert isinstance(event["ts"], str)
        assert {key: value for key, value in event.items() if key != "ts"} == expected
    for secret in secrets:
        assert secret not in contents
    assert log.read() == [stored]


def test_rotation_moves_the_whole_file(sandbox, monkeypatch) -> None:
    """整文件原字节轮转：恰好满额不转，超额后只淘汰最旧一批。"""
    timestamp = "2026-01-01T00:00:00.000+00:00"
    monkeypatch.setattr(ai_audit, "_now", lambda: timestamp)
    events = [
        {"ts": timestamp, "kind": "request", "request_id": f"req{index}",
         "user_text": "轮转边界"}
        for index in range(7)
    ]
    lines = [(json.dumps(event, ensure_ascii=False) + "\n").encode("utf-8")
             for event in events]
    assert len({len(line) for line in lines}) == 1
    log = ai_audit.AuditLog(sandbox / "ai_actions.jsonl",
                           max_bytes=2 * len(lines[0]), keep=2)
    archive_paths = [sandbox / f"ai_actions.{index}.jsonl" for index in (1, 2)]
    snapshots = []

    # 每批两条恰好填满；第七条触发第三次轮转，淘汰且仅淘汰 req0、req1。
    for batch_start in (0, 2, 4, 6):
        for index in range(batch_start, min(batch_start + 2, len(events))):
            event = events[index]
            assert log.request(event["request_id"], user_text=event["user_text"]) == event
            current = log.path.read_bytes()
            assert current == b"".join(lines[batch_start:index + 1])
            assert log.read() == events[batch_start:index + 1]

            archives = log.archives()
            expected_archives = list(reversed(snapshots[-2:]))
            assert archives == archive_paths[:len(expected_archives)]
            archive_bytes = [archive.read_bytes() for archive in archives]
            assert archive_bytes == expected_archives
            assert set(sandbox.glob("ai_actions*.jsonl")) == {log.path, *archives}

            retained = [json.loads(line)
                        for contents in [*reversed(archive_bytes), current]
                        for line in contents.splitlines()]
            retained_start = max(0, batch_start - 4)
            assert retained == events[retained_start:index + 1]
        snapshots.append(current)

    assert len(retained) == 5
    assert [record["request_id"] for record in retained] == [f"req{i}" for i in range(2, 7)]


@pytest.mark.parametrize("padding_bytes", [0, ai_audit.DEFAULT_MAX_BYTES],
                         ids=["broken-json", "oversized-broken-json"])
def test_read_skips_broken_lines(sandbox, caplog, padding_bytes) -> None:
    """坏 JSON（含超过默认轮转阈值的大行）跳过，前后完整记录不丢。"""
    # 禁用写侧轮转，确保超大坏行及两侧记录留在同一个待读文件中。
    log = ai_audit.AuditLog(sandbox / "ai_actions.jsonl", max_bytes=0)
    first = log.request("req1", user_text="正常记录")
    with log.path.open("a", encoding="utf-8") as handle:
        handle.write("\n \t\n{not json}" + "x" * padding_bytes + "\n\n")
    second = log.request("req2", user_text="后续记录")
    contents = log.path.read_bytes()

    assert log.read() == [first, second]
    assert log.path.read_bytes() == contents
    assert log.archives() == []
    messages = [(record.levelname, record.getMessage()) for record in caplog.records
                if record.name == ai_audit.__name__]
    assert messages == [("WARNING", f"审计日志有坏行，已跳过：{log.path}")]


@pytest.mark.parametrize("error_type", [OSError, PermissionError, FileNotFoundError])
def test_read_io_failure_returns_empty_and_logs_error(
    sandbox, monkeypatch, caplog, error_type,
) -> None:
    """存在的日志读取失败（含 exists 后被删除）返回空列表，而非坏行跳过。"""
    log = _log(sandbox)
    expected = [log.request("req1"), log.request("req2")]
    contents = log.path.read_bytes()
    failure = error_type("injected audit read failure")

    def fail_read(path, *, encoding):
        assert path == log.path
        assert encoding == "utf-8"
        raise failure

    with monkeypatch.context() as patch:
        patch.setattr(type(log.path), "read_text", fail_read)
        assert log.read() == []

    errors = [record for record in caplog.records if record.name == ai_audit.__name__]
    assert len(errors) == 1
    assert errors[0].levelname == "ERROR"
    assert errors[0].getMessage() == f"审计日志读取失败：{log.path}"
    assert errors[0].exc_info is not None
    assert errors[0].exc_info[1] is failure
    assert log.path.read_bytes() == contents
    assert log.read() == expected


@pytest.mark.parametrize("invalid_bytes", [b"\xff", b"\xc3("],
                         ids=["invalid-start-byte", "invalid-continuation-byte"])
def test_read_invalid_utf8_propagates_decode_error(sandbox, caplog, invalid_bytes) -> None:
    """当前 UTF-8 严格解码失败会向上传播，不能混同为可跳过的坏 JSON。"""
    log = _log(sandbox)
    log.request("req1", user_text="正常记录")
    log.request("req2", user_text="后续记录")
    lines = log.path.read_bytes().splitlines(keepends=True)
    contents = lines[0] + invalid_bytes + b"\n" + lines[1]
    log.path.write_bytes(contents)

    with pytest.raises(UnicodeDecodeError) as caught:
        log.read()

    assert caught.value.encoding == "utf-8"
    assert not [record for record in caplog.records if record.name == ai_audit.__name__]
    assert log.path.read_bytes() == contents


def test_undo_and_approval_events_are_recorded(tmp_path) -> None:
    log = _log(tmp_path)
    approval = log.approval(
        "r", "python scripts/actions.py delete_item --id i_001",
        granted=False, reason="denied", gesture_id="", object="布洛芬",
    )
    undo = log.undo("r", "snap123", True, "已撤销")

    records = [json.loads(line) for line in log.path.read_text(encoding="utf-8").splitlines()]
    assert log.read() == records == [approval, undo]
    payloads = [{key: value for key, value in record.items() if key != "ts"}
                for record in records]
    payloads[0]["command"] = shlex.split(payloads[0]["command"])
    assert payloads == [
        {"kind": "approval", "request_id": "r",
         "command": ["python", "scripts/actions.py", "delete_item", "--id", "i_001"],
         "granted": False, "reason": "denied", "gesture_id": "", "object": "布洛芬"},
        {"kind": "undo", "request_id": "r", "snapshot_id": "snap123",
         "ok": True, "detail": "已撤销"},
    ]
    assert records[0]["granted"] is False
    assert records[1]["ok"] is True


@pytest.mark.parametrize("data_dir", [None, ""])
def test_for_data_dir_without_a_directory_returns_none(data_dir, sandbox, monkeypatch) -> None:
    """空目录配置必须在构造、路径解析和文件系统操作之前返回。"""
    monkeypatch.chdir(sandbox)
    before = list(sandbox.iterdir())
    boundaries = [
        (ai_audit.AuditLog, "__init__"),
        (ai_audit, "Path"),
        (Path, "resolve"),
        (Path, "mkdir"),
        (Path, "open"),
        (Path, "touch"),
        (builtins, "open"),
        (ai_audit.os, "open"),
    ]
    guards = [Mock(name=name, side_effect=AssertionError(
        f"empty data_dir must not call {name}",
    )) for _, name in boundaries]
    with monkeypatch.context() as patch:
        for (target, name), guard in zip(boundaries, guards, strict=True):
            patch.setattr(target, name, guard)
        assert ai_audit.AuditLog.for_data_dir(data_dir) is None
    for guard in guards:
        guard.assert_not_called()
    assert list(sandbox.iterdir()) == before


def test_append_creates_missing_parent_directories(sandbox) -> None:
    log = ai_audit.AuditLog(sandbox / "nope" / "deep" / "a.jsonl")
    assert not log.path.parent.exists()

    record = log.append("misc", value=1)

    assert log.path.parent.is_dir()
    assert json.loads(log.path.read_text(encoding="utf-8")) == record
    assert log.read() == [record]


@pytest.mark.parametrize("failure_point", ["write", "fsync"])
def test_write_failure_does_not_raise(sandbox, monkeypatch, caplog, failure_point) -> None:
    """实际写入或同步失败时，返回完整脱敏事件并保留异常诊断。"""
    log = _log(sandbox)
    failure = OSError(f"injected audit {failure_point} failure")
    fail = Mock(side_effect=failure)

    with monkeypatch.context() as patch:
        if failure_point == "write":
            opener = mock_open()
            opener.return_value.write = fail
            patch.setattr(type(log.path), "open", opener)
        else:
            patch.setattr(ai_audit.os, "fsync", fail)
        record = log.append("misc", request_id="write-failure", value=1, notes="private memo")

    fail.assert_called_once()
    assert record == {
        "ts": record["ts"], "kind": "misc", "request_id": "write-failure",
        "value": 1, "notes": ai_audit.REDACTED,
    }
    timestamp = datetime.fromisoformat(record["ts"])
    assert timestamp.tzinfo is not None
    assert timestamp.utcoffset().total_seconds() == 0
    if failure_point == "write":
        opener.assert_called_once_with("a", encoding="utf-8", newline="")
        fail.assert_called_once_with(json.dumps(record, ensure_ascii=False) + "\n")
        assert not log.path.exists()
    else:
        assert json.loads(log.path.read_text(encoding="utf-8")) == record
    errors = [entry for entry in caplog.records if entry.name == ai_audit.__name__]
    assert len(errors) == 1
    assert errors[0].levelname == "ERROR"
    assert errors[0].getMessage() == f"审计日志写入失败（不影响主流程）：{log.path}"
    assert errors[0].exc_info is not None
    assert errors[0].exc_info[1] is failure
