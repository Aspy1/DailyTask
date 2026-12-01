# ruff: noqa: ANN002, ANN003
"""提醒服务的并发/性能边界。

两个真实风险：
1. 应用关了几天再打开 → `_catch_up()` 逐分钟扫几万次（启动卡死）；
2. 邮件在主线程同步 `smtplib`（UI 冻结最长 10s）。
"""

import threading
import time
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import ClassVar

from src.services import email_sender
from src.services.email_sender import EmailConfig, EmailSender
from src.services.reminder_service import CATCHUP_MAX_MINUTES, ReminderService
from src.services.settings_manager import SettingsManager


class _FakeHabits:
    habits: ClassVar[list] = []

    @staticmethod
    def is_active_today(_hid: str) -> bool:
        return True


class _FakeDM:
    habits = _FakeHabits()

    def __init__(self, data_dir) -> None:
        self.data_dir = data_dir
        self.tasks = SimpleNamespace(pending=[])
        self.expenses = SimpleNamespace(add=lambda *a, **k: None, save=lambda: None)
        self.inventory = SimpleNamespace(items=[], need_restock=[], save=lambda: None)
        self.daily_logs = SimpleNamespace(get_reminders=lambda: [], save=lambda: None)
        self.courses = SimpleNamespace(get_today_courses=lambda: [])
        self.exams = SimpleNamespace(exams=[])
        self.data_changed = SimpleNamespace(emit=lambda *_a: None)


def _service(tmp_path, days_ago: float = 2) -> ReminderService:
    settings = SettingsManager(tmp_path / "settings.ini")
    settings.set("Email", "last_reminder_check",
                 (datetime.now() - timedelta(days=days_ago)).isoformat())
    settings.save()
    svc = ReminderService(settings, _FakeDM(tmp_path))
    svc._timer.stop()
    return svc


def test_catch_up_skips_huge_gap_without_minute_scan(tmp_path) -> None:
    """⭐ 关了两天再打开：不能逐分钟扫（2×1440 次 × 习惯数）。"""
    svc = _service(tmp_path, days_ago=2)
    started = time.monotonic()
    svc._catch_up()
    assert time.monotonic() - started < 1.0

    saved = datetime.fromisoformat(svc._settings.get("Email", "last_reminder_check"))
    assert abs((datetime.now() - saved).total_seconds()) < 60


def test_catch_up_window_is_capped() -> None:
    assert CATCHUP_MAX_MINUTES <= 24 * 60


def test_send_email_enqueues_instead_of_blocking(tmp_path, monkeypatch) -> None:
    """服务边界精确委托一次；真实异步行为由下面的工作线程测试验证。"""
    seen: list[tuple] = []

    class _Recorder:
        def send(self, config, subject, body) -> None:
            seen.append((config, subject, body))

    def unexpected_sync_send(*_args, **_kwargs) -> None:
        raise AssertionError("提醒服务必须委托入队，不能直接同步发信")

    monkeypatch.setattr(email_sender, "get_sender", _Recorder)
    monkeypatch.setattr(email_sender, "send_email_sync", unexpected_sync_send)
    svc = _service(tmp_path)
    expected = EmailConfig(
        host="smtp.example.com", port=465, user="u@example.com",
        password="p", recipient="recipient@example.com",  # noqa: S106 - 测试用假凭据
    )
    for key, value in {
        "smtp_host": expected.host, "smtp_port": str(expected.port),
        "smtp_user": expected.user, "smtp_pass": expected.password,
        "recipient": expected.recipient,
    }.items():
        svc._settings.set("Email", key, value)

    svc._send_email("主题", "正文")
    assert seen == [(expected, "主题", "正文")]


def test_email_sender_returns_before_smtp_finishes(monkeypatch) -> None:
    """真实 worker 被 Event 阻塞时入队仍返回，且 SMTP 不在调用线程执行。"""
    entered = threading.Event()
    release = threading.Event()
    returned = threading.Event()
    completed = threading.Event()
    calls: list[tuple] = []

    def fake_send(config, subject, body) -> None:
        calls.append((config, subject, body, threading.get_ident()))
        entered.set()
        release.wait()
        completed.set()

    monkeypatch.setattr(email_sender, "send_email_sync", fake_send)
    sender = EmailSender()
    config = EmailConfig(user="u", password="p")  # noqa: S106 - 测试用假凭据

    def enqueue() -> None:
        sender.send(config, "主题", "正文")
        returned.set()

    caller = threading.Thread(target=enqueue, daemon=True)
    try:
        caller.start()
        assert entered.wait(timeout=2.0), "真实工作线程必须开始发送"
        assert returned.wait(timeout=2.0), "SMTP 尚未结束时入队调用必须返回"
        assert not completed.is_set(), "入队返回时 SMTP 必须仍被 Event 阻塞"
    finally:
        release.set()
        caller.join(timeout=2.0)
        sender.shutdown()

    assert not caller.is_alive(), "调用线程必须退出"
    assert completed.is_set(), "释放 Event 后 SMTP 必须完成"
    assert [(cfg, subject, body) for cfg, subject, body, _ in calls] == [
        (config, "主题", "正文"),
    ]
    assert calls[0][3] != caller.ident, "SMTP 不能在入队调用线程同步执行"
    assert calls[0][3] != threading.get_ident(), "SMTP 不能在测试主线程执行"


def test_email_sender_worker_sends_and_survives_errors(monkeypatch) -> None:
    calls: list[tuple[str, int]] = []
    completed = threading.Event()
    caller_thread_id = threading.get_ident()

    def fake_send(config, subject, body) -> None:
        calls.append((subject, threading.get_ident()))
        if subject == "bad":
            raise RuntimeError("smtp down")
        if subject == "ok2":
            completed.set()

    monkeypatch.setattr(email_sender, "send_email_sync", fake_send)
    sender = EmailSender()
    config = EmailConfig(user="u", password="p")  # noqa: S106 - 测试用假凭据
    try:
        sender.send(config, "ok", "body")
        sender.send(config, "bad", "body")
        sender.send(config, "ok2", "body")
        assert completed.wait(timeout=2.0), "工作线程异常后必须继续处理后续邮件"
    finally:
        sender.shutdown()
    assert [subject for subject, _ in calls] == ["ok", "bad", "ok2"]
    worker_thread_ids = {thread_id for _, thread_id in calls}
    assert len(worker_thread_ids) == 1, "邮件必须由同一工作线程串行发送"
    assert caller_thread_id not in worker_thread_ids, "邮件发送不能在调用线程同步执行"
