# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""Offline regression guards for fix-050; run on the project host."""

from datetime import date, datetime, time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from src.services import email_sender
from src.services.email_sender import EmailConfig, send_email_sync


@pytest.mark.parametrize("port,implicit_tls", [(587, False), (465, True)])
def test_smtp_transport_matches_port(monkeypatch, port, implicit_tls) -> None:
    plain, implicit = MagicMock(), MagicMock()
    monkeypatch.setattr(email_sender.smtplib, "SMTP", plain)
    monkeypatch.setattr(email_sender.smtplib, "SMTP_SSL", implicit)
    config = EmailConfig(host="smtp.example.invalid", port=port,
                         user="sender@example.invalid", password="p",  # noqa: S106
                         recipient="recipient@example.invalid", timeout=3)

    send_email_sync(config, "subject", "body")

    selected, unused = (implicit, plain) if implicit_tls else (plain, implicit)
    selected.assert_called_once_with(config.host, port, timeout=3)
    unused.assert_not_called()
    session = selected.return_value.__enter__.return_value
    assert session.starttls.call_count == (0 if implicit_tls else 1)
    session.login.assert_called_once_with(config.user, config.password)
    session.send_message.assert_called_once()
    message = session.send_message.call_args.args[0]
    assert message["To"] == config.recipient
    assert message["Subject"] == "subject"
    assert message.get_payload(decode=True).decode("utf-8") == "body"


@pytest.mark.parametrize("port", [587, 465])
def test_smtp_send_failure_propagates(monkeypatch, port) -> None:
    connection = MagicMock()
    session = connection.return_value.__enter__.return_value
    session.send_message.side_effect = OSError("offline send failure")
    monkeypatch.setattr(email_sender.smtplib, "SMTP", connection)
    monkeypatch.setattr(email_sender.smtplib, "SMTP_SSL", connection)
    config = EmailConfig(port=port, user="sender@example.invalid", password="p")  # noqa: S106

    with pytest.raises(OSError, match="offline send failure"):
        send_email_sync(config, "subject", "body")


@pytest.mark.parametrize("failed", [
    ("_update_date",), ("_update_next_course",), ("_update_expense",),
    ("_update_habit_count",), ("_update_exam_alert",),
    ("_update_next_course", "_update_expense"),
])
def test_status_refresh_isolates_and_reports_failures(caplog, failed) -> None:
    from src.ui import main_window

    names = ("_update_date", "_update_next_course", "_update_expense",
             "_update_habit_count", "_update_exam_alert")
    recorder = MagicMock()
    updates = {name: MagicMock(side_effect=ValueError("bad section")
                              if name in failed else None) for name in names}
    for name, update in updates.items():
        recorder.attach_mock(update, name)
    window = SimpleNamespace(**updates)

    with caplog.at_level("WARNING", logger=main_window.__name__):
        main_window.MainWindow._refresh_status(window)

    assert [item[0] for item in recorder.mock_calls] == list(names)
    assert all(update.call_count == 1 for update in updates.values())
    records = [record for record in caplog.records
               if record.name == main_window.__name__]
    assert len(records) == 1
    assert all(name in records[0].getMessage() for name in failed)
    assert "bad section" in records[0].getMessage()


def test_date_label_uses_one_snapshot_across_midnight(monkeypatch) -> None:
    from src.ui import main_window

    clock, calendar = MagicMock(), MagicMock()
    clock.now.return_value = datetime(2026, 11, 28, 23, 59)
    calendar.today.return_value = date(2026, 11, 29)
    monkeypatch.setattr(main_window, "datetime", clock)
    monkeypatch.setattr(main_window, "date", calendar)
    monkeypatch.setattr(main_window, "tr", lambda key: key)
    window = SimpleNamespace(_render_semester=MagicMock(), _date_label=MagicMock())

    main_window.MainWindow._update_date(window)

    assert window._date_label.setText.call_count == 1
    assert window._date_label.setText.call_args.args == (
        "day.saturday 23:59  |  2026-11-28",)
    clock.now.assert_called_once_with()
    calendar.today.assert_not_called()
    window._render_semester.assert_called_once_with()


@pytest.mark.parametrize("bad_slot", [
    {}, None, "bad", {"start": 1}, {"end": 1},
    {"start": None, "end": 1}, {"start": "bad", "end": 1},
    {"start": 1, "end": "bad"}, {"start": 1, "end": None},
    {"start": 0, "end": 1}, {"start": 1, "end": 0},
    {"start": 1, "end": -1}, {"start": 3, "end": 2},
    {"start": 1, "end": 99}, {"start": 99, "end": 99},
    {"start": float("nan"), "end": 1},
    {"start": 1, "end": float("inf")},
])
def test_bad_slot_does_not_hide_valid_courses(caplog, bad_slot) -> None:
    from src.ui import main_window

    periods = main_window.PERIOD_TIMES
    mixed = {"name": "mixed", "time_slots": [bad_slot, {"start": 2, "end": 3}]}
    invalid = {"name": "invalid", "time_slots": [bad_slot]}
    early = {"name": "early", "time_slots": [{"start": 1, "end": 1}]}
    late = {"name": "late", "time_slots": [{"start": len(periods), "end": len(periods)}]}

    with caplog.at_level("WARNING", logger=main_window.__name__):
        entries = main_window.MainWindow._build_course_entries(
            [mixed, invalid, late, early])

    assert [entry[2] for entry in entries] == [early, mixed, late]
    assert entries[1][:2] == (time.fromisoformat(periods[1][0]),
                              time.fromisoformat(periods[2][1]))
    assert entries[2][1] == time.fromisoformat(periods[-1][1])
    assert sum("Skipping invalid course time slot" in record.getMessage()
               for record in caplog.records) == 2


@pytest.mark.parametrize("slots", [None, []])
def test_missing_course_slots_are_empty(slots) -> None:
    from src.ui.main_window import MainWindow

    assert MainWindow._build_course_entries([{"time_slots": slots}]) == []
