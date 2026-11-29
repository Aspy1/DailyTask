# ruff: noqa: ANN002, ANN003, ANN201, ANN202
# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""fix-030 regressions; run on the host with project dependencies."""

import configparser
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, Mock

import pytest

from scripts import send_digest as digest

SYNTHETIC_DIR = Path("unused-synthetic-balance")


@pytest.mark.parametrize("name, day", [
    (None, "2026-11-28"), (7, "2026-11-28"),
    ("  ", "2026-11-28"), ("Exam", None), ("Exam", 20261128),
    ("Exam", "x"), ("Exam", "2026-02-30"), ("Exam", "20261128"),
])
def test_exam_rejects_invalid_values(name, day, caplog) -> None:
    items = {}
    digest._add_exam_item(items, name, day)
    assert items == {}
    assert "invalid exam" in caplog.text


def test_exam_names_with_separator_and_cross_source_duplicates() -> None:
    tasks = {"tasks": [{"title": "Exam@A", "tags": ["exam"],
                        "due_date": "2026-11-28", "status": "pending"}]}
    exams = {"exams": [
        {"course_name": " Exam@A ", "exam_date": "2026-11-28T09:00:00"},
        {"course_name": "Exam@A@B", "exam_date": "2026-11-28"},
        {"course_name": "Exam@A", "exam_date": "2026-11-29"},
    ]}
    items = digest.collect_exam_items(tasks, exams)
    assert [(item["name"], item["date"]) for item in items] == [
        ("Exam@A", "2026-11-28"), ("Exam@A@B", "2026-11-28"),
        ("Exam@A", "2026-11-29"),
    ]
    assert items[0]["key"] == "Exam@A@2026-11-28"


@pytest.mark.parametrize("due", [None, "", "bad", "2026-02-30", 20261128, []])
def test_urgent_line_invalid_date_is_not_overdue(due) -> None:
    line = digest._urgent_line({"title": "Example", "due_date": due}, date(2026, 11, 28))
    assert "已过期" not in line
    assert "日期无效" in line
    assert "Example" in line


@pytest.mark.parametrize("due, label", [
    ("2026-11-27", "已过期"), ("2026-11-28", "今天截止"),
    ("2026-11-30T23:00:00", "2天后"),
])
def test_urgent_line_valid_date_labels(due, label) -> None:
    line = digest._urgent_line({"title": "Example", "due_date": due}, date(2026, 11, 28))
    assert label in line
    assert due[:10] in line


@pytest.mark.parametrize("plans", [
    None, [], "bad", {"2026-11-28": None},
    {"2026-11-28": {}}, {"2026-11-28": "bad"},
])
def test_plans_rejects_invalid_containers(plans) -> None:
    assert digest._digest_plans({"plans": plans}, "2026-11-28") == []


def test_plans_skips_invalid_entries_and_preserves_existing_order() -> None:
    daily = {"plans": {"2026-11-28": [
        None, {"title": "First", "time_slot": 3, "done": True},
        "bad", 4, {"title": "Second", "time_slot": 1},
    ]}}
    lines = digest._digest_plans(daily, "2026-11-28")
    assert len(lines) == 4
    assert "First" in lines[2] and "时段3" in lines[2]
    assert "Second" in lines[3] and "时段1" in lines[3]
    assert digest._digest_plans({"plans": {"2026-11-28": [None, "bad"]}}, "2026-11-28") == []


def _mock_balance(monkeypatch, balance="10", threshold="10", error=None) -> None:
    def read_synthetic_config(config, *_args, **_kwargs):
        if error is not None:
            raise error
        config.read_dict({"Balance": {"campus_card_balance": balance,
                                      "campus_card_threshold": threshold}})
        return []

    monkeypatch.setattr(configparser.ConfigParser, "read", read_synthetic_config)


@pytest.mark.parametrize("balance, threshold", [
    ("nan", "10"), ("inf", "10"), ("-inf", "10"), ("bad", "10"),
    ("10", "nan"), ("10", "inf"), ("10", "-1"), ("10", "bad"),
])
def test_balance_rejects_invalid_numbers(monkeypatch, balance, threshold) -> None:
    _mock_balance(monkeypatch, balance, threshold)
    lines = digest._digest_balance(SYNTHETIC_DIR)
    assert "配置无效" in "\n".join(lines)
    assert not any("¥" in line for line in lines)


def test_balance_invalid_entry_does_not_hide_valid_entries(monkeypatch) -> None:
    def read_synthetic_config(config, *_args, **_kwargs):
        config.read_dict({"Balance": {"campus_card_balance": "nan",
                                      "water_card_balance": "12.5"}})
        return []

    monkeypatch.setattr(configparser.ConfigParser, "read", read_synthetic_config)
    text = "\n".join(digest._digest_balance(SYNTHETIC_DIR))
    assert "配置无效" in text
    assert "水卡: ¥12.5" in text


def test_balance_equal_threshold_and_default_threshold(monkeypatch) -> None:
    _mock_balance(monkeypatch)
    text = "\n".join(digest._digest_balance(SYNTHETIC_DIR))
    assert "不高于阈值" in text
    _mock_balance(monkeypatch, balance="12.5", threshold="")
    text = "\n".join(digest._digest_balance(SYNTHETIC_DIR))
    assert "¥12.5" in text and "⚠" not in text


@pytest.mark.parametrize("error", [
    configparser.MissingSectionHeaderError("synthetic", 1, "bad"),
    OSError("synthetic read failure"),
])
def test_balance_parse_failure_is_visible(monkeypatch, error) -> None:
    _mock_balance(monkeypatch, error=error)
    assert "余额配置无法读取" in "\n".join(digest._digest_balance(SYNTHETIC_DIR))


def test_balance_optional_absence_is_empty(monkeypatch) -> None:
    monkeypatch.setattr(configparser.ConfigParser, "read", lambda *_args, **_kwargs: [])
    assert digest._digest_balance(SYNTHETIC_DIR) == []


# fix-031: synthetic payloads and SMTP doubles only; host verification required.
def test_expenses_keep_valid_records_among_invalid_entries(monkeypatch) -> None:
    records = [
        {"date": "2026-11-28T12:00:00", "amount": "12.5"},
        {"date": "2026-11-28", "amount": 2.5},
        {"date": "2026-11-01", "amount": "10"},
        {"date": "2026-12-01", "amount": 100},
        {"date": "2026-11-31", "amount": 100},
        {"date": 20261128, "amount": 100},
        {"date": None, "amount": 100}, None, "bad",
        *({"date": "2026-11-28", "amount": amount}
          for amount in (None, "bad", "nan", "inf", True, 10 ** 400)),
    ]
    payload = {"records": records, "budget": {"monthly": "1000"}}
    monkeypatch.setattr(digest, "load_json", lambda _path: payload)
    text = "\n".join(digest._digest_expenses(SYNTHETIC_DIR, "2026-11-28"))
    assert "今日: ¥15.0（2笔）" in text
    assert "本月: ¥25.0 / 预算 ¥1000" in text
    assert records[0] == {"date": "2026-11-28T12:00:00", "amount": "12.5"}


@pytest.mark.parametrize("budget, expected", [
    ({"monthly": "1234.4"}, " / 预算 ¥1234"),
    ({"monthly": 0}, ""), ({"monthly": "0"}, ""),
    ({"monthly": None}, ""), ({"monthly": "bad"}, ""),
    ({"monthly": "nan"}, ""), ({"monthly": "inf"}, ""),
    ({"monthly": True}, ""), (None, ""), (["bad"], ""),
])
def test_expense_budget_validation_preserves_display(monkeypatch, budget, expected) -> None:
    payload = {"records": [{"date": "2026-11-28", "amount": "12.54"}],
               "budget": budget}
    monkeypatch.setattr(digest, "load_json", lambda _path: payload)
    lines = digest._digest_expenses(SYNTHETIC_DIR, "2026-11-28")
    assert lines[-1] == f"  本月: ¥12.5{expected}"
    assert "今日: ¥12.5（1笔）" in lines[-2]


def test_expenses_normalize_source_records_once(monkeypatch) -> None:
    records = MagicMock()
    records.__iter__.side_effect = [iter([
        {"date": "2026-11-28", "amount": 2},
        {"date": "2026-11-01", "amount": 3},
    ])]
    monkeypatch.setattr(digest, "load_json", lambda _path: {"records": records})
    lines = digest._digest_expenses(SYNTHETIC_DIR, "2026-11-28")
    assert "本月: ¥5.0" in lines[-1]
    records.__iter__.assert_called_once_with()


def test_expenses_preserve_missing_amount_and_no_today_behavior(monkeypatch) -> None:
    payload = {"records": [{"date": "2026-11-28"}]}
    monkeypatch.setattr(digest, "load_json", lambda _path: payload)
    assert "今日: ¥0.0（1笔）" in "\n".join(
        digest._digest_expenses(SYNTHETIC_DIR, "2026-11-28"))
    payload["records"] = [{"date": "2026-11-01", "amount": 10}]
    assert digest._digest_expenses(SYNTHETIC_DIR, "2026-11-28") == []


@pytest.mark.parametrize("bad", [None, "bad", 7, {"id": "broken"}])
def test_shopping_bad_item_does_not_hide_other_needs(monkeypatch, caplog, bad) -> None:
    items = [{"id": "legacy", "name": "Soap", "status": "need"}, bad,
             {"id": "dynamic", "name": "Rice"},
             {"id": "full", "name": "Enough"}]

    def effective_status(item) -> str:
        if item["id"] == "broken":
            raise ValueError("synthetic invalid item")
        return "不足" if item["id"] == "dynamic" else "充足"

    status = Mock(side_effect=effective_status)
    monkeypatch.setattr(digest, "load_json", lambda _path: {"items": items})
    monkeypatch.setattr(digest.InventoryModel, "effective_status", status)
    text = "\n".join(digest._digest_shopping(SYNTHETIC_DIR))
    assert "Soap" in text and "Rice" in text
    assert "Enough" not in text
    assert "inventory item" in caplog.text
    assert ("broken" if isinstance(bad, dict) else "1") in caplog.text
    assert all(call.args[0]["id"] != "legacy" for call in status.call_args_list)


def test_shopping_status_exception_is_isolated(monkeypatch, caplog) -> None:
    items = [{"id": "broken", "name": "Broken"},
             {"id": "good", "name": "Soap", "status": "need"}]
    monkeypatch.setattr(digest, "load_json", lambda _path: {"items": items})
    monkeypatch.setattr(digest.InventoryModel, "effective_status",
                        Mock(side_effect=RuntimeError("synthetic failure")))
    text = "\n".join(digest._digest_shopping(SYNTHETIC_DIR))
    assert "Soap" in text and "Broken" not in text
    assert "broken" in caplog.text


@pytest.fixture
def smtp_stub(monkeypatch):
    connection = MagicMock()
    connection.__enter__.return_value = connection
    smtp = Mock(return_value=connection)
    smtp_ssl = Mock(return_value=connection)
    monkeypatch.setattr(digest.smtplib, "SMTP", smtp)
    monkeypatch.setattr(digest.smtplib, "SMTP_SSL", smtp_ssl)
    monkeypatch.setenv("SMTP_HOST", "smtp.invalid")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USER", "synthetic@example.invalid")
    monkeypatch.setenv("SMTP_PASS", "synthetic-password")
    return smtp, smtp_ssl, connection


def test_email_starttls_success(smtp_stub, capsys) -> None:
    smtp, smtp_ssl, connection = smtp_stub
    assert digest.send_email("Synthetic subject", "Synthetic body") is None
    smtp.assert_called_once_with("smtp.invalid", 587, timeout=15)
    smtp_ssl.assert_not_called()
    connection.starttls.assert_called_once_with()
    connection.login.assert_called_once_with("synthetic@example.invalid", "synthetic-password")
    message = connection.send_message.call_args.args[0]
    assert message["Subject"] == "Synthetic subject"
    assert message.get_payload(decode=True).decode("utf-8") == "Synthetic body"
    assert "Email sent" in capsys.readouterr().out


@pytest.mark.parametrize("missing", ["SMTP_USER", "SMTP_PASS"])
def test_email_missing_credentials_exit_nonzero(monkeypatch, smtp_stub, capsys, missing) -> None:
    smtp, smtp_ssl, _connection = smtp_stub
    monkeypatch.delenv(missing)
    with pytest.raises(SystemExit) as exc:
        digest.send_email("Synthetic subject", "Synthetic body")
    assert exc.value.code == 1
    smtp.assert_not_called()
    smtp_ssl.assert_not_called()
    assert "SMTP_USER or SMTP_PASS" in capsys.readouterr().out


@pytest.mark.parametrize("phase, error", [
    ("login", digest.smtplib.SMTPAuthenticationError(535, b"synthetic rejection")),
    ("starttls", digest.smtplib.SMTPNotSupportedError("synthetic TLS failure")),
    ("send_message", OSError("synthetic network failure")),
])
def test_email_failure_exits_nonzero_without_retry(smtp_stub, capsys, phase, error) -> None:
    smtp, smtp_ssl, connection = smtp_stub
    getattr(connection, phase).side_effect = error
    with pytest.raises(SystemExit) as exc:
        digest.send_email("Synthetic subject", "Synthetic body")
    assert exc.value.code == 1
    assert "ERROR sending email" in capsys.readouterr().out
    smtp.assert_called_once()
    smtp_ssl.assert_not_called()
    assert connection.send_message.call_count <= 1


def test_email_connection_failure_exits_nonzero(smtp_stub, capsys) -> None:
    smtp, smtp_ssl, _connection = smtp_stub
    smtp.side_effect = OSError("synthetic connection failure")
    with pytest.raises(SystemExit) as exc:
        digest.send_email("Synthetic subject", "Synthetic body")
    assert exc.value.code == 1
    assert "synthetic connection failure" in capsys.readouterr().out
    smtp.assert_called_once()
    smtp_ssl.assert_not_called()


@pytest.mark.parametrize("port", ["abc", "", "0", "-1", "65536", "1.5"])
def test_email_invalid_port_is_diagnosed_without_connecting(monkeypatch, smtp_stub, capsys, port) -> None:
    smtp, smtp_ssl, _connection = smtp_stub
    monkeypatch.setenv("SMTP_PORT", port)
    with pytest.raises(SystemExit) as exc:
        digest.send_email("Synthetic subject", "Synthetic body")
    assert exc.value.code == 1
    assert "SMTP_PORT" in capsys.readouterr().out
    smtp.assert_not_called()
    smtp_ssl.assert_not_called()


@pytest.mark.parametrize("port", ["1", "65535"])
def test_email_valid_port_boundaries(monkeypatch, smtp_stub, port) -> None:
    smtp, _smtp_ssl, _connection = smtp_stub
    monkeypatch.setenv("SMTP_PORT", port)
    assert digest.send_email("Synthetic subject", "Synthetic body") is None
    smtp.assert_called_once_with("smtp.invalid", int(port), timeout=15)


def test_email_default_port_uses_starttls(monkeypatch, smtp_stub) -> None:
    smtp, smtp_ssl, connection = smtp_stub
    monkeypatch.delenv("SMTP_PORT")
    assert digest.send_email("Synthetic subject", "Synthetic body") is None
    smtp.assert_called_once_with("smtp.invalid", 587, timeout=15)
    smtp_ssl.assert_not_called()
    connection.starttls.assert_called_once_with()


def test_email_port_465_uses_implicit_tls(monkeypatch, smtp_stub) -> None:
    smtp, smtp_ssl, connection = smtp_stub
    monkeypatch.setenv("SMTP_PORT", "465")
    assert digest.send_email("Synthetic subject", "Synthetic body") is None
    smtp_ssl.assert_called_once_with("smtp.invalid", 465, timeout=15)
    smtp.assert_not_called()
    connection.starttls.assert_not_called()
    connection.send_message.assert_called_once()


@pytest.mark.parametrize("kind", ["missing", "file"])
def test_main_rejects_non_directory(monkeypatch, sandbox, smtp_stub, capsys, kind) -> None:
    target = sandbox / "not-a-directory"
    if kind == "file":
        target.write_text("synthetic", encoding="utf-8")
    monkeypatch.setenv("DATA_DIR", str(target))
    loader = Mock(side_effect=AssertionError("must not read rejected directory"))
    monkeypatch.setattr(digest, "_load_semester_data", loader)
    with pytest.raises(SystemExit) as exc:
        digest.main()
    assert exc.value.code == 1
    assert "Data directory" in capsys.readouterr().out
    loader.assert_not_called()
    smtp_stub[0].assert_not_called()
    smtp_stub[1].assert_not_called()


def test_main_smtp_failure_exits_nonzero(monkeypatch, sandbox, smtp_stub) -> None:
    monkeypatch.setenv("DATA_DIR", str(sandbox))
    monkeypatch.setattr(digest, "_build_digest_for_date", Mock(return_value="Synthetic body"))
    smtp_stub[0].side_effect = OSError("synthetic connection failure")
    with pytest.raises(SystemExit) as exc:
        digest.main()
    assert exc.value.code == 1
    smtp_stub[0].assert_called_once()


def test_main_samples_date_once_for_subject_and_body(monkeypatch, sandbox) -> None:
    clock = Mock(side_effect=[date(2026, 11, 28), date(2026, 11, 29)])
    sender = Mock()
    monkeypatch.setenv("DATA_DIR", str(sandbox))
    monkeypatch.setattr(digest, "beijing_today", clock)
    monkeypatch.setattr(digest, "_load_semester_data", lambda _path: {})
    monkeypatch.setattr(digest, "load_json", lambda _path: {})
    monkeypatch.setattr(digest, "_digest_balance", lambda _path: [])
    monkeypatch.setattr(digest, "send_email", sender)
    digest.main()
    clock.assert_called_once_with()
    sender.assert_called_once()
    subject, body = sender.call_args.args
    assert "2026-11-28" in subject
    assert body.splitlines()[0] == "【每日日程】2026-11-28 周六"
    assert "2026-11-29" not in subject + body
