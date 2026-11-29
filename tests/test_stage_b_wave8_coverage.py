# ruff: noqa: ANN002, ANN003, ANN202
"""第 8 波补齐：天气统计失败、worker 生命周期、余额提醒去重。"""

from datetime import datetime
from unittest.mock import Mock

from src.services import reminder_service, weather_service, weather_store
from src.services.reminder_service import ReminderService
from src.services.weather_service import WeatherService, WeatherWorker


def test_worker_stats_failure_emits_signal(monkeypatch, qapp, tmp_path) -> None:
    worker = WeatherWorker("h", "k", "loc", "now", tmp_path / "stats.json")
    seen: list[tuple[str, str]] = []
    worker.stats_failed.connect(lambda msg, kind: seen.append((msg, kind)))

    def boom(*_args, **_kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(weather_store, "record_request", boom)
    worker._record_request()
    assert seen == [("disk full", "now")]


def test_forget_worker_only_removes_same_instance(qapp, tmp_path) -> None:
    svc = WeatherService(data_dir=tmp_path)
    first, second = object(), object()
    svc._workers = {"now": first}
    svc._forget_worker("now", second)
    assert svc._workers == {"now": first}
    svc._forget_worker("now", first)
    assert svc._workers == {}


def test_fetch_returns_false_for_missing_credentials_cache_and_quota(
        monkeypatch, qapp, tmp_path) -> None:
    svc = WeatherService(data_dir=tmp_path)
    errors: list[str] = []
    svc.error_occurred.connect(errors.append)
    assert svc._fetch_now() is False
    assert svc._fetch_7d() is False

    svc._host, svc._key = "h", "k"
    svc._now_cache, svc._now_cache_time = {"temp": "1"}, datetime.now()
    svc._7d_cache, svc._7d_cache_time = [{"fxDate": "2026-11-29"}], datetime.now()
    assert svc._fetch_now() is False
    assert svc._fetch_7d() is False

    svc._now_cache = svc._7d_cache = None
    monkeypatch.setattr(svc, "check_quota", lambda: (False, "配额不足"))
    assert svc._fetch_now() is False
    assert svc._fetch_7d() is False
    assert errors == ["配额不足", "配额不足"]


def test_start_worker_success_and_start_failure(monkeypatch, qapp, tmp_path) -> None:
    svc = WeatherService(data_dir=tmp_path)
    errors: list[str] = []
    svc.error_occurred.connect(errors.append)

    class QuietWorker(WeatherWorker):
        started = False

        def start(self) -> None:
            self.started = True

    monkeypatch.setattr(weather_service, "WeatherWorker", QuietWorker)
    assert svc._start_worker("now", svc._on_now_finished) is True
    assert svc._workers["now"].started is True

    class BoomWorker(WeatherWorker):
        def start(self) -> None:
            raise RuntimeError("boom")

    monkeypatch.setattr(weather_service, "WeatherWorker", BoomWorker)
    svc._workers.clear()
    assert svc._start_worker("now", svc._on_now_finished) is False
    assert svc._workers == {}
    assert errors == ["[now] boom"]


def test_refresh_reports_whether_any_request_started(monkeypatch, qapp, tmp_path) -> None:
    svc = WeatherService(data_dir=tmp_path)
    svc._host, svc._key = "h", "k"
    monkeypatch.setattr(svc, "_fetch_now", lambda force=False: False)
    monkeypatch.setattr(svc, "_fetch_7d", lambda force=False: True)
    assert svc.refresh() is True


def test_weather_text_for_ai_uses_now_and_forecast(qapp, tmp_path) -> None:
    svc = WeatherService(data_dir=tmp_path)
    svc._now_cache = {"text": "晴", "temp": "20", "feelsLike": "19",
                      "humidity": "40", "windDir": "北", "windScale": "3"}
    svc._7d_cache = [{"fxDate": "2026-11-30", "textDay": "雨",
                      "tempMin": "5", "tempMax": "9", "precip": "2.5"}]
    text = svc.get_weather_text_for_ai()
    assert "【天气信息】" in text
    assert "当前: 晴 20°C" in text
    assert "降雨2.5mm" in text


class _FakeSettings:
    def __init__(self, day: str) -> None:
        self.values = {"last_balance_notify_date": day}
        self.saved = 0

    def get(self, _section: str, _key: str, fallback: str = "") -> str:
        return self.values.get("last_balance_notify_date", fallback)

    def set(self, _section: str, _key: str, value: str) -> None:
        self.values["last_balance_notify_date"] = value

    def save(self) -> None:
        self.saved += 1


def _balance_service(monkeypatch, day: str, notify_result: bool) -> tuple:
    monkeypatch.setattr(reminder_service, "balance_alerts", lambda _settings: ["余额不足"])
    svc = ReminderService.__new__(ReminderService)
    settings = _FakeSettings(day)
    svc._settings = settings
    svc._notify = Mock(return_value=notify_result)
    return svc, settings


def test_check_balances_skips_when_already_notified_today(monkeypatch) -> None:
    svc, settings = _balance_service(monkeypatch, "2026-11-29", True)
    svc._check_balances(datetime(2026, 11, 29, 9, 0))
    svc._notify.assert_not_called()
    assert settings.saved == 0


def test_check_balances_does_not_mark_sent_when_notify_fails(monkeypatch) -> None:
    svc, settings = _balance_service(monkeypatch, "2026-11-28", False)
    svc._check_balances(datetime(2026, 11, 29, 9, 0))
    assert settings.values["last_balance_notify_date"] == "2026-11-28"
    assert settings.saved == 0


def test_check_balances_marks_sent_after_successful_notify(monkeypatch) -> None:
    svc, settings = _balance_service(monkeypatch, "2026-11-28", True)
    svc._check_balances(datetime(2026, 11, 29, 9, 0))
    assert settings.values["last_balance_notify_date"] == "2026-11-29"
    assert settings.saved == 1


def test_check_passes_now_to_balance(monkeypatch) -> None:
    svc = ReminderService.__new__(ReminderService)
    captured: list[datetime] = []
    for name in ("_reset_notified_if_new_day", "_check_water", "_check_attendance",
                 "_check_ddl_email", "_check_ddl_reminder", "_check_exam_email",
                 "_check_ddl", "_check_custom_reminders", "_check_restock"):
        monkeypatch.setattr(ReminderService, name, lambda self, *a, **k: None)
    for name in ("_check_habits", "_meal_reminder_notify",
                 "_billing_charges_notify", "_persist_last_check"):
        monkeypatch.setattr(reminder_service, name, lambda *a, **k: None)
    monkeypatch.setattr(ReminderService, "_check_balances",
                        lambda self, now=None: captured.append(now))
    svc._check()
    assert captured and isinstance(captured[0], datetime)
    assert svc._last_check == captured[0]
