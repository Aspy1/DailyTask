"""finance / reminder_rules 的输入校验：坏金额、坏日期、坏提醒不拖垮提醒。"""

from datetime import UTC, date, datetime, timedelta

from src.services import finance, reminder_rules


class _Settings:
    def __init__(self, values: dict[str, str]) -> None:
        self.values = values

    def get_bool(self, _section: str, key: str) -> bool:
        return key == "campus_card_enabled"

    def get(self, _section: str, key: str) -> str:
        return self.values.get(key, "")


def test_median_rejects_non_finite_samples() -> None:
    assert finance.median([1, 2, 3]) == 2
    try:
        finance.median([1, "bad"])
    except ValueError as exc:
        assert "finite" in str(exc)
    else:
        raise AssertionError("非法样本必须抛 ValueError")


def test_summary_ignores_invalid_and_future_dates() -> None:
    today = date(2026, 11, 30)
    records = [
        {"date": "2026-11-01", "amount": 10},
        {"date": "2026-12-01", "amount": 99},
        {"date": "not-a-date", "amount": 5},
    ]
    summary = finance.summary(records, {}, today=today)
    assert summary["spent"] == 10


def test_exam_task_ignores_non_string_fields() -> None:
    assert reminder_rules._is_exam_task({"title": None, "tags": ["exam"]})
    assert not reminder_rules._is_exam_task({"title": None, "tags": "考试"})
    assert not reminder_rules._is_exam_task({"title": 3, "tags": [1, None]})


def test_exam_items_skip_invalid_dates_and_names() -> None:
    exams = [{"course_name": "高数", "exam_date": "bad"},
             {"course_name": None, "exam_date": "2026-12-01"},
             {"course_name": "英语", "exam_date": "2026-12-02T09:00:00"}]
    items = reminder_rules.collect_exam_items(exams, [])
    assert [item["key"] for item in items] == ["英语@2026-12-02"]


def test_exam_reminder_due_invalid_date_returns_none() -> None:
    assert reminder_rules.exam_reminder_due({"date": "bad"}, date(2026, 11, 30), set()) == (None, [])


def test_balance_alerts_skip_invalid_amounts() -> None:
    settings = _Settings({"campus_card_balance": "bad", "campus_card_threshold": "10"})
    assert reminder_rules.balance_alerts(settings) == []

    settings = _Settings({"campus_card_balance": "10", "campus_card_threshold": "10"})
    alerts = reminder_rules.balance_alerts(settings)
    assert alerts and "10.00" in alerts[0]


def test_parse_notify_time_accepts_only_strings_and_returns_utc() -> None:
    assert reminder_rules.parse_notify_time(None) is None
    assert reminder_rules.parse_notify_time("bad") is None
    parsed = reminder_rules.parse_notify_time("2026-11-30T10:00:00")
    assert parsed is not None and parsed.tzinfo is not None


def test_pending_custom_reminders_handles_invalid_and_due_entries() -> None:
    now = datetime(2026, 11, 30, 10, 0)
    cutoff = now - timedelta(days=1)
    reminders = [
        {"id": "due", "notify_time": "2026-11-30T09:00:00"},
        {"id": "bad", "notify_time": "not-a-time"},
        {"id": "future", "notify_time": "2026-11-30T11:00:00"},
    ]
    fire, delete = reminder_rules.pending_custom_reminders(reminders, now, cutoff)
    assert [item["id"] for item in fire] == ["due"]
    assert delete == ["bad"]


def test_expired_custom_reminders_append_once() -> None:
    now = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)
    delete = ["old"]
    reminders = [
        {"id": "old", "notify_time": "2026-11-01T10:00:00"},
        {"id": "bad", "notify_time": "bad"},
        {"id": "fresh", "notify_time": "2026-11-30T09:00:00"},
    ]
    reminder_rules.expired_custom_reminder_ids(reminders, now, delete)
    assert delete == ["old", "bad"]
