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
def env(sandbox, qapp) -> tuple:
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


def _add_exam(dm, name: str, days: int) -> None:
    """⚠ 用 `schedule_date()`（**凌晨 1 点前算前一天**）—— 与生产代码同源。

    用 `date.today()` 会在刚过午夜时差一天 → "14 天提醒"算成 15 天 ✗
    （2026-10-19 00:30 实测：本地 5 个测试红，而 CI 跑 UTC 是绿的 ✗）。
    """
    dm.exams.add_exam({
        "course_name": name,
        "exam_date": (schedule_date() + timedelta(days=days)).isoformat(),
    })
    dm.exams.save()


def _run(rem) -> None:
    rem._check_exam_email()


# ── 数据来源 ────────────────────────────────────────────────

@pytest.mark.parametrize("days", [14, 7, 3, 1, 0])
def test_exam_from_exams_json_triggers(env, days) -> None:
    dm, rem, mails, trays = env
    _add_exam(dm, "高等数学", days)
    _run(rem)
    assert len(mails) == 1, mails
    assert "高等数学" in mails[0][0]
    assert trays and "高等数学" in trays[0][1]


def test_far_exam_does_not_trigger(env) -> None:
    dm, rem, mails, _ = env
    _add_exam(dm, "下学期期末", 30)
    _run(rem)
    assert mails == []


def test_past_exam_does_not_trigger(env) -> None:
    dm, rem, mails, _ = env
    _add_exam(dm, "昨天的考试", -1)
    _run(rem)
    assert mails == []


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


def test_same_exam_in_both_sources_notified_once(env) -> None:
    """authored twice（exams.json + 同名 task）只提醒一次。"""
    dm, rem, mails, _ = env
    day = (date.today() + timedelta(days=4)).isoformat()
    dm.tasks.add({"title": "大学物理", "tags": ["考试"], "due_date": day})
    dm.exams.add_exam({"course_name": "大学物理", "exam_date": day})
    _run(rem)
    assert len(mails) == 1, mails


# ── 不重复轰炸 ──────────────────────────────────────────────

def test_one_exam_three_days_left_sends_single_mail(env) -> None:
    """回归：剩 3 天时以前会发 3 封（14/7/3 各一封）。"""
    dm, rem, mails, trays = env
    _add_exam(dm, "线性代数", 3)
    _run(rem)
    assert len(mails) == 1
    assert len(trays) == 1


def test_repeated_checks_do_not_resend(env) -> None:
    dm, rem, mails, _ = env
    _add_exam(dm, "概率论", 6)
    _run(rem)
    _run(rem)
    _run(rem)
    assert len(mails) == 1, mails


def test_thresholds_advance_over_days(env) -> None:
    """14 天提醒过之后，到 7 天、3 天时应各再提醒一次（每天最多一封）。"""
    dm, rem, mails, _ = env
    _add_exam(dm, "数据结构", 14)
    _run(rem)                     # 14 天
    assert len(mails) == 1
    item = rem._collect_exam_items()[0]
    for days, expect_total in ((7, 2), (3, 3)):
        item["date"] = (date.today() + timedelta(days=days)).isoformat()
        rem._check_exam_item(item, date.today())
        assert len(mails) == expect_total, (days, mails)
