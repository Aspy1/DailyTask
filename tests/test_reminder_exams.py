# ruff: noqa: PLR0913
"""考试提醒回归测试（ReminderService）。

两个真实缺陷：

1. **考试模块的数据进不了提醒**：`_check_exam_email` 只遍历 `tasks.pending`
   （靠标题含「考试」猜），而 AI 建的考试写在 `exams.json` → 考试提醒从未触发。
2. **同一天重复轰炸**：14/7/3 三个阈值用 `days_left <= d` 各自判定，
   剩 3 天时三个阈值同时命中 → 同一场考试一次发 3 封邮件。
"""

from datetime import date, datetime, timedelta

import pytest

from src.models.course import schedule_date


@pytest.fixture
def exam_now(monkeypatch) -> datetime:
    """造数与提醒检查共用固定时钟，避免跨 01:00 日界时各取一次当前日期。"""
    now = datetime(2026, 1, 2, 0, 59)
    today = schedule_date(now)
    monkeypatch.setattr("src.services.reminder_service.schedule_date", lambda: today)
    return now


@pytest.fixture
def env(sandbox, qapp, exam_now) -> tuple:
    """沙箱 DataManager + 记录型 ReminderService（不连 SMTP、不连托盘）。"""
    from src.services.data_manager import DataManager
    from src.services.reminder_service import ReminderService
    from src.services.settings_manager import SettingsManager

    settings = SettingsManager(sandbox / "settings.ini")
    settings.load()
    dm = DataManager(sandbox)
    rem = ReminderService(settings, dm)
    mails: list[tuple[str, str]] = []
    trays: list[tuple[str, str]] = []
    rem._send_email = lambda subject, body: mails.append((subject, body))
    rem.reminder_notify.connect(lambda title, body: trays.append((title, body)))
    return dm, rem, mails, trays


def _add_exam(dm, name: str, days: int, now: datetime) -> None:
    """用检查入口的同一参考时钟造数，并确认已保存到沙箱文件。"""
    dm.exams.add_exam({
        "course_name": name,
        "exam_date": (schedule_date(now) + timedelta(days=days)).isoformat(),
    })
    assert dm.exams.save(), "考试测试数据保存失败"


def _run(rem) -> None:
    rem._check_exam_email()


# ── 数据来源 ────────────────────────────────────────────────

@pytest.mark.parametrize(("days", "expected_text", "expected_stages"), [
    (14, "「高等数学」还有 14 天", {14}),
    (7, "「高等数学」还有 7 天", {14, 7}),
    (3, "「高等数学」还有 3 天", {14, 7, 3}),
    (1, "「高等数学」还有 1 天", {14, 7, 3}),
    (0, "「高等数学」还有 0 天", {14, 7, 3}),
])
def test_exam_from_exams_json_triggers(
    env, exam_now, days, expected_text, expected_stages,
) -> None:
    """独立列出阶段合同：邮件、托盘各一次，文案和登记阶段均须匹配。"""
    dm, rem, mails, trays = env
    exam_date = (schedule_date(exam_now) + timedelta(days=days)).isoformat()
    _add_exam(dm, "高等数学", days, exam_now)
    _run(rem)
    assert len(mails) == 1, mails
    assert mails[0] == (
        "考试提醒 - 高等数学", f"{expected_text}考试\n日期: {exam_date}",
    )
    assert len(trays) == 1, trays
    assert trays[0] == ("考试提醒", expected_text)
    assert rem._exam_emailed == {f"高等数学@{exam_date}": expected_stages}


@pytest.mark.parametrize("days", [15, 30], ids=["just-outside-window", "far-future"])
def test_far_exam_does_not_trigger(env, exam_now, days) -> None:
    """首个提醒窗口外一天及更远日期，邮件和托盘均应保持静默。"""
    dm, rem, mails, trays = env
    _add_exam(dm, "下学期期末", days, exam_now)
    _run(rem)
    assert mails == []
    assert trays == []


@pytest.mark.parametrize(("days", "should_notify"), [
    (0, True),
    (-1, False),
], ids=["today", "yesterday"])
def test_exam_today_and_yesterday_notification_window(
    env, exam_now, days, should_notify,
) -> None:
    """同一固定时钟对照今天和昨天，邮件、托盘均须遵守提醒窗口。"""
    dm, rem, mails, trays = env
    name = "窗口边界考试"
    exam_date = (schedule_date(exam_now) + timedelta(days=days)).isoformat()
    _add_exam(dm, name, days, exam_now)
    _run(rem)
    expected_text = f"「{name}」还有 {days} 天"
    expected_mails = [
        (f"考试提醒 - {name}", f"{expected_text}考试\n日期: {exam_date}"),
    ] if should_notify else []
    expected_trays = [("考试提醒", expected_text)] if should_notify else []
    assert mails == expected_mails
    assert trays == expected_trays


@pytest.mark.parametrize(("title", "tags"), [
    ("期末考试", []),
    ("大学物理", ["考试"]),
], ids=["title-only", "tag-only"])
@pytest.mark.parametrize(("now", "expected_day"), [
    (datetime(2026, 1, 2, 0, 59), date(2026, 1, 1)),
    (datetime(2026, 1, 2, 1, 0), date(2026, 1, 2)),
], ids=["before-0100", "at-0100"])
def test_legacy_task_based_exam_still_works(
    env, monkeypatch, title, tags, now, expected_day,
) -> None:
    """旧任务的标题、标签分别识别，并遵守凌晨 01:00 的日程日边界。"""
    today = schedule_date(now)
    assert today == expected_day
    monkeypatch.setattr("src.services.reminder_service.schedule_date",
                        lambda: schedule_date(now))
    dm, rem, mails, trays = env
    exam_date = (today + timedelta(days=5)).isoformat()
    dm.tasks.add({"title": title, "tags": tags, "due_date": exam_date})
    _run(rem)
    assert len(mails) == 1, mails
    assert title in mails[0][0]
    assert "还有 5 天" in mails[0][1]
    assert exam_date in mails[0][1]
    assert len(trays) == 1, trays
    assert title in trays[0][1]
    assert "还有 5 天" in trays[0][1]


@pytest.mark.parametrize(("include_exam", "include_task"), [
    (True, False),
    (False, True),
    (True, True),
], ids=["exams-only", "tasks-only", "both-sources"])
def test_same_exam_in_both_sources_notified_once(
    env, monkeypatch, include_exam, include_task,
) -> None:
    """同一固定日、考试身份及提醒阶段：两个单来源与合并均只通知一次。"""
    today = date(2026, 1, 2)
    monkeypatch.setattr("src.services.reminder_service.schedule_date", lambda: today)
    dm, rem, mails, trays = env
    day = (today + timedelta(days=4)).isoformat()
    name = "大学物理"
    key = f"{name}@{day}"
    if include_task:
        dm.tasks.add({"title": name, "tags": ["考试"], "due_date": day})
    if include_exam:
        dm.exams.add_exam({"course_name": name, "exam_date": day})
    assert rem._collect_exam_items() == [{"key": key, "name": name, "date": day}]
    _run(rem)
    assert mails == [(f"考试提醒 - {name}", f"「{name}」还有 4 天考试\n日期: {day}")]
    assert trays == [("考试提醒", f"「{name}」还有 4 天")]
    assert rem._exam_emailed == {key: {14, 7}}


# ── 不重复轰炸 ──────────────────────────────────────────────

def test_one_exam_three_days_left_sends_single_mail(env, exam_now) -> None:
    """回归：剩 3 天时以前会发 3 封（14/7/3 各一封）。"""
    dm, rem, mails, trays = env
    _add_exam(dm, "线性代数", 3, exam_now)
    _run(rem)
    exam_date = (schedule_date(exam_now) + timedelta(days=3)).isoformat()
    assert mails == [(
        "考试提醒 - 线性代数", f"「线性代数」还有 3 天考试\n日期: {exam_date}",
    )]
    assert trays == [("考试提醒", "「线性代数」还有 3 天")]
    assert rem._exam_emailed == {f"线性代数@{exam_date}": {14, 7, 3}}


def test_repeated_checks_do_not_resend(env, exam_now) -> None:
    """首轮立即发送 7 天阶段提醒，后两轮邮件、托盘及阶段登记均不变。"""
    dm, rem, mails, trays = env
    exam_date = (schedule_date(exam_now) + timedelta(days=6)).isoformat()
    _add_exam(dm, "概率论", 6, exam_now)
    expected_mails = [(
        "考试提醒 - 概率论", f"「概率论」还有 6 天考试\n日期: {exam_date}",
    )]
    expected_trays = [("考试提醒", "「概率论」还有 6 天")]
    for check in range(1, 4):
        _run(rem)
        assert mails == expected_mails, (check, mails)
        assert trays == expected_trays, (check, trays)
        assert rem._exam_emailed == {f"概率论@{exam_date}": {14, 7}}, check


def test_thresholds_advance_over_days(env, monkeypatch) -> None:
    """固定考试日期，逐日走收集入口；只在 14/7/3 天提醒且同日不重发。"""
    dm, rem, mails, trays = env
    today = date(2026, 1, 1)
    monkeypatch.setattr("src.services.reminder_service.schedule_date", lambda: today)
    name = "数据结构"
    exam_day = date(2026, 1, 16)
    exam_date = exam_day.isoformat()
    key = f"{name}@{exam_date}"
    dm.exams.add_exam({"course_name": name, "exam_date": exam_date})
    assert dm.exams.save(), "考试测试数据保存失败"

    expected_mails: list[tuple[str, str]] = []
    expected_trays: list[tuple[str, str]] = []
    expected_stages: set[int] = set()
    for days_left in range(15, -1, -1):
        today = exam_day - timedelta(days=days_left)
        if days_left in (14, 7, 3):
            expected_mails.append((
                f"考试提醒 - {name}",
                f"「{name}」还有 {days_left} 天考试\n日期: {exam_date}",
            ))
            expected_trays.append(("考试提醒", f"「{name}」还有 {days_left} 天"))
            expected_stages.add(days_left)
        for _ in range(3):
            _run(rem)
            assert mails == expected_mails, (today, mails)
            assert trays == expected_trays, (today, trays)
            assert rem._exam_emailed == {key: expected_stages}, today
