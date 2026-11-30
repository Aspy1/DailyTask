# ruff: noqa: ANN202, PLR0913, PLR0915, S106
"""点名提醒 + 作业 3 天提醒（2026-10-16 新增）。

规则本身是纯函数（`services/reminder_rules.py`）→ 主要直接测纯函数；
另加服务级用例，验证总开关、点名幂等以及作业通知冷却 / 每日邮件合同。
作业去重仅在当前实例内生效；服务重建会再发，不把 sent 入参当作持久化保证。
"""

from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from src.services import reminder_rules as rules

# ── 点名提醒（会点名的课，开课前 30 分钟）────────────────────

def _course(**kw: object) -> dict:
    base = {"id": "c_001", "name": "算法设计与分析",
            "time_slots": [{"start": 1, "end": 2, "location": "二教 301"}]}
    base.update(kw)
    return base


def test_course_start_time_uses_earliest_slot() -> None:
    assert rules.course_start_time(
        _course(time_slots=[{"start": 3, "end": 4}, {"start": 1, "end": 2}])) == "08:30"
    assert rules.course_start_time({"time_slots": []}) is None
    assert rules.course_start_time({"time_slots": [{"start": 99}]}) is None


@pytest.mark.parametrize("course", [
    {},
    {"time_slots": [{}]},
    {"time_slots": [{"start": None}, {"start": "1"}, {"start": 99}]},
])
def test_course_start_time_missing_or_invalid_slots(course) -> None:
    assert rules.course_start_time(course) is None


@pytest.mark.parametrize("slots", [
    [{"start": 1}, {"start": 1}],
    [{"start": 99}, {"start": 3}, {"start": 1}],
    [{}, {"start": "1"}, {"start": 3}, {"start": 1}, {"start": 1}],
])
def test_course_start_time_duplicates_and_mixed_slots(slots) -> None:
    assert rules.course_start_time(_course(time_slots=slots)) == "08:30"


def test_attendance_fires_only_inside_window() -> None:
    course = _course(reminders={"attendance": True, "lead_minutes": 30})
    # 08:00 = 开课前 30 分钟 → 命中
    assert rules.attendance_due([course], datetime(2026, 10, 16, 8, 0), set()) \
        == [(course, "08:30")]
    # 07:29 太早 → 不命中
    assert rules.attendance_due([course], datetime(2026, 10, 16, 7, 29), set()) == []
    # 08:31 已经上课 → 不命中（迟到的点名提醒没有意义）
    assert rules.attendance_due([course], datetime(2026, 10, 16, 8, 31), set()) == []


@pytest.mark.parametrize(("hour", "minute", "expected_due"), [
    (7, 59, False),
    (8, 0, True),
    (8, 30, True),
    (8, 31, False),
])
def test_attendance_window_boundaries(hour: int, minute: int, expected_due: bool) -> None:
    course = _course(reminders={"attendance": True, "lead_minutes": 30})
    expected = [(course, "08:30")] if expected_due else []
    assert rules.attendance_due(
        [course], datetime(2026, 10, 16, hour, minute), set()) == expected


def test_attendance_requires_flag_and_skips_already_sent() -> None:
    assert rules.attendance_due([_course()], datetime(2026, 10, 16, 8, 0), set()) == []
    course = _course(reminders={"attendance": True})
    key = "c_001@2026-10-16@08:30"
    assert rules.attendance_due([course], datetime(2026, 10, 16, 8, 0), {key}) == []
    sent: set[str] = set()
    assert rules.attendance_due([course], datetime(2026, 10, 16, 8, 0), sent) \
        == [(course, "08:30")]
    assert sent == set()
    course["reminders"]["attendance"] = False
    assert rules.attendance_due([course], datetime(2026, 10, 16, 8, 0), sent) == []
    assert sent == set()


@pytest.mark.parametrize(("sent_keys", "expected_due"), [
    (set(), True),
    ({"c_001@2026-10-16@08:30"}, False),
    ({"c_001@2026-10-15@08:30"}, True),
    ({"c_001@2026-10-16@10:20"}, True),
    ({"c_002@2026-10-16@08:30"}, True),
])
def test_attendance_sent_key_scope_and_input_unchanged(
        sent_keys: set[str], expected_due: bool) -> None:
    course = _course(reminders={"attendance": True})
    sent = sent_keys.copy()
    before = sent.copy()
    expected = [(course, "08:30")] if expected_due else []
    assert rules.attendance_due(
        [course], datetime(2026, 10, 16, 8, 0), sent) == expected
    assert sent == before


def test_attendance_lead_minutes_override() -> None:
    course = _course(reminders={"attendance": True, "lead_minutes": 60})
    assert rules.attendance_due([course], datetime(2026, 10, 16, 7, 45), set()) != []
    assert rules.attendance_due([course], datetime(2026, 10, 16, 7, 45), set()) \
        == [(course, "08:30")]


@pytest.mark.parametrize(("hour", "minute", "override_due", "default_due"), [
    (7, 29, False, False),
    (7, 30, True, False),
    (7, 45, True, False),
    (7, 59, True, False),
    (8, 0, True, True),
    (8, 30, True, True),
    (8, 31, False, False),
])
def test_attendance_lead_override_and_default_boundaries(
        hour: int, minute: int, override_due: bool, default_due: bool) -> None:
    override = _course(reminders={"attendance": True, "lead_minutes": 60})
    default = _course(reminders={"attendance": True})
    now = datetime(2026, 10, 16, hour, minute)
    assert rules.attendance_due([override], now, set()) \
        == ([(override, "08:30")] if override_due else [])
    assert rules.attendance_due([default], now, set()) \
        == ([(default, "08:30")] if default_due else [])


@pytest.mark.parametrize(("course", "expected_location"), [
    pytest.param(_course(), "二教 301", id="single-slot"),
    pytest.param(
        _course(name='算法 <A&B> "设计" \'分析\'', time_slots=[
            {"start": 1, "end": 2, "location": '二教 <301&302> "东" \'侧\''},
        ]), '二教 <301&302> "东" \'侧\'', id="plain-text-special-characters"),
    pytest.param(
        _course(location="课程备用地点", time_slots=[
            {"start": 1, "end": 2, "location": "第一时段地点"},
            {"start": 3, "end": 4, "location": "第二时段地点"},
        ]), "第一时段地点", id="first-slot-over-later-and-course"),
    pytest.param(
        _course(time_slots=[
            {"start": 3, "end": 4, "location": "列表首项地点"},
            {"start": 1, "end": 2, "location": "最早时段地点"},
        ]), "列表首项地点", id="first-listed-slot-not-earliest"),
    pytest.param(
        _course(location="课程备用地点", time_slots=[
            {"start": 1, "end": 2},
            {"start": 3, "end": 4, "location": "第二时段地点"},
        ]), "课程备用地点", id="missing-first-location-falls-back-to-course"),
    pytest.param(
        _course(location="课程备用地点", time_slots=[
            {"start": 1, "end": 2, "location": ""},
            {"start": 3, "end": 4, "location": "第二时段地点"},
        ]), "课程备用地点", id="empty-first-location-falls-back-to-course"),
    pytest.param(
        _course(location="课程备用地点", time_slots=[]),
        "课程备用地点", id="no-slots-falls-back-to-course"),
    pytest.param(
        _course(time_slots=[
            {"start": 1, "end": 2, "location": None},
            {"start": 3, "end": 4, "location": "第二时段地点"},
        ]), None, id="no-fallback-does-not-use-later-location"),
    pytest.param(_course(time_slots=[]), None, id="no-location-omits-line"),
])
def test_attendance_body_carries_location(course: dict, expected_location: str | None) -> None:
    # 正文是纯文本；地点按列表首项、课程级地点回退，不按 start_str 重选时段。
    body = rules.attendance_body(course, "08:30")
    lines = [f'「{course["name"]}」08:30 开始']
    if expected_location is not None:
        lines.append(f"地点: {expected_location}")
    lines.append("这门课会点名，记得按时到、别忘了签到。")
    assert body == "\n".join(lines)


# ── 作业截止前 3 天 ─────────────────────────────────────────

def _task(due: str, **kw: object) -> dict:
    base = {"id": "t_001", "title": "背包问题", "course_name": "算法",
            "due_date": due, "status": "pending"}
    base.update(kw)
    return base


@pytest.mark.parametrize(("today", "days_left"), [
    (date(2026, 10, 15), None),  # 4 天外
    (date(2026, 10, 16), 3),
    (date(2026, 10, 17), 2),
    (date(2026, 10, 18), 1),
    (date(2026, 10, 19), 0),
    (date(2026, 10, 20), None),  # 已过期
])
def test_ddl_reminder_window_and_supplied_sent_key(
        today: date, days_left: int | None) -> None:
    task = _task("2026-10-19T23:00")
    sent: set[str] = set()
    expected = [] if days_left is None else [(task, days_left)]
    assert rules.ddl_reminder_due([task], today, sent) == expected
    assert sent == set(), "纯规则不登记发送状态；实际去重由服务级测试验证"

    sent = {"t_001@2026-10-19"}
    assert rules.ddl_reminder_due([task], today, sent) == []
    assert sent == {"t_001@2026-10-19"}


@pytest.mark.parametrize("status", ["pending", "completed"])
@pytest.mark.parametrize(("due_fields", "days_left"), [
    pytest.param({"due_date": "2026-10-20"}, None, id="four-days-out"),
    pytest.param({"due_date": "2026-11-16"}, None, id="far-future"),
    pytest.param({"due_date": "2026-10-19T23:00"}, 3, id="three-days-left"),
    pytest.param({"due_date": "2026-10-18"}, 2, id="two-days-left"),
    pytest.param({"due_date": "2026-10-17"}, 1, id="one-day-left"),
    pytest.param({"due_date": "2026-10-16"}, 0, id="due-today-date-only"),
    pytest.param({"due_date": "2026-10-16T00:00"}, 0, id="due-today-midnight"),
    pytest.param({"due_date": "2026-10-16T23:59"}, 0, id="due-today-end-of-day"),
    pytest.param({"due_date": "2026-10-15"}, None, id="one-day-overdue"),
    pytest.param({"due_date": "2026-09-16"}, None, id="long-overdue"),
    pytest.param({}, None, id="missing-date"),
    pytest.param({"due_date": ""}, None, id="empty-date"),
    pytest.param({"due_date": None}, None, id="null-date"),
    pytest.param({"due_date": "not-a-date"}, None, id="malformed-date"),
    pytest.param({"due_date": "2026-02-30"}, None, id="impossible-day"),
    pytest.param({"due_date": "2026-13-16"}, None, id="invalid-month"),
])
def test_ddl_reminder_status_and_date_decision_table(
        qapp, tmp_path, monkeypatch, _ddl_clock, status: str,
        due_fields: dict, days_left: int | None) -> None:
    """完成状态由真实 tasks.pending 过滤；规则和服务都比较精确提醒集合。"""
    settings, dm, svc = _service(tmp_path)
    settings.set("General", "reminder_enabled", "true")
    case_id = dm.tasks.add({
        "id": "t_case", "title": "决策表任务", "course_name": "算法",
        "status": status, **due_fields,
    })
    control_id = dm.tasks.add(_task(
        "2026-10-16T23:00", id="t_control", title="有效对照"))
    assert dm.tasks.save()
    control = next(t for t in dm.tasks.tasks if t["id"] == control_id)
    task = next(t for t in dm.tasks.tasks if t["id"] == case_id)

    # 有效对照放在待测任务之后，防止异常分支提前终止整个批次。
    expected = []
    expected_lines = ["以下任务将在 3 天内截止：", ""]
    if status == "pending" and days_left is not None:
        expected.append((task, days_left))
        when = "今天" if days_left == 0 else f"{days_left} 天后"
        expected_lines.append(
            f"  • 决策表任务 [算法]  截止: {due_fields['due_date'][:16]}（{when}）")
    expected.append((control, 0))
    expected_lines.append("  • 有效对照 [算法]  截止: 2026-10-16T23:00（今天）")
    assert rules.ddl_reminder_due(
        dm.tasks.pending, date(2026, 10, 16), set()) == expected

    sent, mails = _ddl_deliveries(svc, monkeypatch)
    svc._reset_notified_if_new_day(_ddl_clock.now)
    svc._check_ddl_reminder()
    expected_body = "\n".join(expected_lines)
    assert sent == [("作业截止提醒", expected_body)]
    assert mails == [("作业截止提醒（3 天内）", expected_body)]


def test_ddl_reminder_body_mentions_days_left() -> None:
    body = rules.ddl_reminder_body([(_task("2026-10-19T23:00"), 3)])
    assert "3 天后" in body and "背包问题" in body


@pytest.mark.parametrize(("due", "days_left", "when"), [
    ("2026-10-16T08:15", 0, "今天"),
    ("2026-10-17T12:30", 1, "1 天后"),
    ("2026-10-18T18:45", 2, "2 天后"),
    ("2026-10-19T23:00", 3, "3 天后"),
])
def test_ddl_reminder_body_keeps_details_and_day_wording(
        due: str, days_left: int, when: str) -> None:
    task = _task(due, title='提交 <A&B> "草稿"', course_name='课程 <C&D> "中文"')
    body = rules.ddl_reminder_body([(task, days_left)])
    assert task["title"] in body
    assert f'[{task["course_name"]}]' in body
    assert due in body
    assert f"（{when}）" in body
    assert "0 天后" not in body


def test_ddl_reminder_body_keeps_multiple_tasks_separate() -> None:
    matched = [
        (_task("2026-10-16T08:15", title="今日任务", course_name="课程甲"), 0),
        (_task("2026-10-17T12:30", title="明日任务", course_name="课程乙"), 1),
        (_task("2026-10-19T23:00", title="无课程任务", course_name=None), 3),
    ]
    body = rules.ddl_reminder_body(matched)
    lines = [line for line in body.splitlines() if "截止:" in line]
    assert len(lines) == len(matched)
    for line, (task, days_left) in zip(lines, matched, strict=True):
        assert body.count(task["title"]) == 1
        assert task["title"] in line
        assert task["due_date"] in line
        when = "今天" if days_left == 0 else f"{days_left} 天后"
        assert f"（{when}）" in line
        for other, _days in matched:
            if other is not task:
                assert other["title"] not in line
                assert other["due_date"] not in line
                if other["course_name"]:
                    assert other["course_name"] not in line
    assert "[课程甲]" in lines[0]
    assert "[课程乙]" in lines[1]
    assert "[" not in lines[2] and "None" not in lines[2]


# ── 服务级：总开关 / 只发一次 ───────────────────────────────

def _service(tmp_path) -> tuple:
    from src.services.data_manager import DataManager
    from src.services.reminder_service import ReminderService
    from src.services.settings_manager import SettingsManager

    settings = SettingsManager(tmp_path / "settings.ini")
    settings.load()
    dm = DataManager(tmp_path)
    svc = ReminderService(settings, dm)
    # 测试里不留运行中的定时器：它们会在别的测试的事件循环里被回收 → access violation
    svc._timer.stop()
    dm._reload_timer.stop()
    return settings, dm, svc


def test_notify_respects_global_switch(qapp, tmp_path, monkeypatch) -> None:
    """普通提醒显式请求邮件时，托盘和邮件都受总开关控制。"""
    settings, _dm, svc = _service(tmp_path)
    sent: list = []
    mails: list = []
    svc.reminder_notify.connect(lambda *a: sent.append(a))
    monkeypatch.setattr(svc, "_send_email", lambda s, b: mails.append((s, b)))

    settings.set("General", "reminder_enabled", "false")
    svc._notify("标题", "正文", email=True, subject="邮件主题", email_body="邮件正文")
    assert sent == []
    assert mails == []

    settings.set("General", "reminder_enabled", "true")
    svc._notify("标题", "正文", email=True, subject="邮件主题", email_body="邮件正文")
    assert sent == [("标题", "正文")]
    assert mails == [("邮件主题", "邮件正文")]


def test_notify_enabled_by_default(qapp, tmp_path, monkeypatch) -> None:
    """不设置总开关时默认启用，邮件主题与正文默认沿用托盘参数。"""
    _settings, _dm, svc = _service(tmp_path)
    sent: list = []
    mails: list = []
    svc.reminder_notify.connect(lambda *a: sent.append(a))
    monkeypatch.setattr(svc, "_send_email", lambda s, b: mails.append((s, b)))

    svc._notify("默认标题", "默认正文", email=True)
    assert sent == [("默认标题", "默认正文")]
    assert mails == [("默认标题", "默认正文")]


@pytest.mark.parametrize(("email_kwargs", "expected_mail"), [
    pytest.param({}, ("考试提醒", "还有 3 天"), id="default-content"),
    pytest.param(
        {"subject": "考试提醒 - 算法", "email_body": "算法还有 3 天考试\n日期: 2026-10-19"},
        ("考试提醒 - 算法", "算法还有 3 天考试\n日期: 2026-10-19"),
        id="explicit-email-content"),
])
def test_mandatory_email_bypasses_global_switch(
        qapp, tmp_path, monkeypatch, email_kwargs: dict, expected_mail: tuple) -> None:
    """保留真实通知和邮件封装，只替换队列；不启动 SMTP，精确验证入队合同。"""
    from src.services import email_sender

    sent: list = []
    mails: list = []
    queue = SimpleNamespace(send=lambda config, s, b: mails.append((config, s, b)))
    monkeypatch.setattr(email_sender, "get_sender", lambda: queue)
    settings, _dm, svc = _service(tmp_path)
    svc.reminder_notify.connect(lambda *a: sent.append(a))
    settings.set("General", "reminder_enabled", "false")
    for key, value in {
        "smtp_host": "smtp.example.invalid", "smtp_port": "465",
        "smtp_user": "sender@example.invalid", "smtp_pass": "test-only-password",
        "recipient": "recipient@example.invalid",
    }.items():
        settings.set("Email", key, value)
    expected_config = email_sender.EmailConfig(
        host="smtp.example.invalid", port=465, user="sender@example.invalid",
        password="test-only-password", recipient="recipient@example.invalid")  # pragma: allowlist secret
    expected_queue = [(expected_config, *expected_mail)]

    assert svc._notify(
        "考试提醒", "还有 3 天", email=True, mandatory=True, **email_kwargs) is True
    assert mails == expected_queue, "紧急邮件必须以精确配置、主题和正文入队一次"
    assert sent == [], "托盘仍然不该弹"

    assert svc._notify(
        "点名提醒", "开课前 30 分钟", email=True,
        subject="普通邮件主题", email_body="普通邮件正文") is False
    assert mails == expected_queue, "普通邮件不得入队，也不得改变已记录的紧急邮件"
    assert sent == [], "普通提醒也不该触发托盘"


@pytest.fixture
def _ddl_clock(monkeypatch) -> SimpleNamespace:
    from src.services import reminder_service

    clock = SimpleNamespace(now=datetime(2026, 10, 16, 12, 0))
    schedule_date = reminder_service.schedule_date

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock.now if tz is None else clock.now.astimezone(tz)

    monkeypatch.setattr(reminder_service, "datetime", FrozenDateTime)
    monkeypatch.setattr(
        reminder_service, "schedule_date",
        lambda now=None: schedule_date(clock.now if now is None else now),
    )
    return clock


def _ddl_deliveries(svc, monkeypatch) -> tuple[list, list]:
    """保留真实 _notify，分别观察托盘信号和邮件入队边界，不连接 SMTP。"""
    sent: list = []
    mails: list = []
    svc.reminder_notify.connect(lambda title, body: sent.append((title, body)))
    monkeypatch.setattr(svc, "_send_email", lambda s, b: mails.append((s, b)))
    return sent, mails


def test_service_ddl_polling_cooldown_and_daily_email(
        qapp, tmp_path, monkeypatch, _ddl_clock) -> None:
    """现行合同：同一实例通知每 30 分钟一次，邮件按任务/截止日/当天去重。"""
    settings, dm, svc = _service(tmp_path)
    settings.set("General", "reminder_enabled", "true")
    dm.tasks.add(_task("2026-10-19T23:00"))
    assert dm.tasks.save()
    sent, mails = _ddl_deliveries(svc, monkeypatch)
    key = "t_001@2026-10-19"

    _ddl_clock.now = datetime(2026, 10, 15, 12, 0)
    svc._reset_notified_if_new_day(_ddl_clock.now)
    svc._check_ddl_reminder()
    assert sent == [] and mails == []
    assert svc._ddl_last_notified == {} and svc._ddl_mailed == set()

    for day_index, day in enumerate((16, 17, 18, 19)):
        start = datetime(2026, 10, day, 12, 0)
        _ddl_clock.now = start
        svc._reset_notified_if_new_day(start)
        # 重复轮询、冷却前一秒、恰好 30 分钟以及再次轮询。
        for seconds, daily_trays in ((0, 1), (0, 1), (60, 1), (1799, 1),
                                     (1800, 2), (1800, 2), (1801, 2)):
            _ddl_clock.now = start + timedelta(seconds=seconds)
            svc._check_ddl_reminder()
            assert len(sent) == day_index * 2 + daily_trays
            assert len(mails) == day_index + 1
            title, body = sent[-1]
            assert title == "作业截止提醒"
            assert "背包问题" in body and "2026-10-19T23:00" in body
            when = "今天" if day == 19 else f"{19 - day} 天后"
            assert f"（{when}）" in body
            assert mails[-1] == ("作业截止提醒（3 天内）", body)
        # 状态必须由真实检查自行登记，测试不手工注入 sent 键。
        assert svc._ddl_last_notified == {key: start + timedelta(minutes=30)}
        assert svc._ddl_mailed == {f"{key}@2026-10-{day}"}

    _ddl_clock.now = datetime(2026, 10, 20, 12, 0)
    svc._reset_notified_if_new_day(_ddl_clock.now)
    svc._check_ddl_reminder()
    assert len(sent) == 8 and len(mails) == 4, "过期后不再通知或发邮件"


def test_service_ddl_due_changes_follow_calendar_date_key(
        qapp, tmp_path, monkeypatch, _ddl_clock) -> None:
    """改时刻不换键；窗口内的新截止日立即提醒；改回旧日仍沿用旧日去重。"""
    settings, dm, svc = _service(tmp_path)
    settings.set("General", "reminder_enabled", "true")
    task_id = dm.tasks.add(_task("2026-10-18T23:00"))
    assert dm.tasks.save()
    sent, mails = _ddl_deliveries(svc, monkeypatch)
    start = _ddl_clock.now
    svc._reset_notified_if_new_day(start)
    svc._check_ddl_reminder()
    assert len(sent) == 1 and len(mails) == 1

    for minutes, due, trays, emails in (
        (1, "2026-10-18T22:00", 1, 1),  # 同日只改时刻
        (2, "2026-10-19T23:00", 2, 2),  # 推迟但仍在 3 天窗口
        (3, "2026-10-17T23:00", 3, 3),  # 提前：新截止日立即提醒
        (4, "2026-10-20T23:00", 3, 3),  # 推迟到窗口外
        (5, "2026-10-15T23:00", 3, 3),  # 改成已过期
        (6, "2026-10-18T21:00", 3, 3),  # 改回原日，尚在原日冷却内
        (30, "2026-10-18T21:00", 4, 3),  # 冷却到期仅再通知，不再发信
    ):
        _ddl_clock.now = start + timedelta(minutes=minutes)
        assert dm.tasks.update(task_id, {"due_date": due})
        assert dm.tasks.save()
        before_trays, before_emails = len(sent), len(mails)
        svc._check_ddl_reminder()
        assert len(sent) == trays and len(mails) == emails, due
        if trays > before_trays:
            assert due in sent[-1][1], "通知必须使用修改后的截止时间"
        if emails > before_emails:
            assert mails[-1] == ("作业截止提醒（3 天内）", sent[-1][1])
        svc._check_ddl_reminder()
        assert len(sent) == trays and len(mails) == emails, "立即重轮询不重复发送"

    assert svc._ddl_mailed == {
        f"{task_id}@2026-10-{day}@2026-10-16" for day in (17, 18, 19)
    }
    # 窗口外的新截止日，等进入窗口后才发送。
    assert dm.tasks.update(task_id, {"due_date": "2026-10-20T23:00"})
    assert dm.tasks.save()
    _ddl_clock.now = datetime(2026, 10, 17, 12, 0)
    svc._reset_notified_if_new_day(_ddl_clock.now)
    svc._check_ddl_reminder()
    svc._check_ddl_reminder()
    assert len(sent) == 5 and len(mails) == 4
    assert "2026-10-20T23:00" in sent[-1][1] and "3 天后" in sent[-1][1]
    assert mails[-1] == ("作业截止提醒（3 天内）", sent[-1][1])


def test_service_ddl_rebuild_does_not_restore_in_memory_dedup(
        qapp, tmp_path, monkeypatch, _ddl_clock) -> None:
    """刻画现有限制：任务可落盘重建，但发送状态不持久化，同日重建会再发。"""
    settings, dm, svc = _service(tmp_path)
    settings.set("General", "reminder_enabled", "true")
    settings.save()
    dm.tasks.add(_task("2026-10-19T23:00"))
    assert dm.tasks.save()
    sent, mails = _ddl_deliveries(svc, monkeypatch)
    svc._reset_notified_if_new_day(_ddl_clock.now)
    svc._check_ddl_reminder()
    svc._check_ddl_reminder()
    assert len(sent) == 1 and len(mails) == 1

    _ddl_clock.now += timedelta(minutes=1)
    _settings2, dm2, rebuilt = _service(tmp_path)
    assert dm2 is not dm and rebuilt is not svc
    assert dm2.tasks.pending == dm.tasks.pending
    assert rebuilt._ddl_last_notified == {} and rebuilt._ddl_mailed == set()
    rebuilt_sent, rebuilt_mails = _ddl_deliveries(rebuilt, monkeypatch)
    rebuilt._reset_notified_if_new_day(_ddl_clock.now)
    rebuilt._check_ddl_reminder()
    rebuilt._check_ddl_reminder()
    assert rebuilt_sent == sent and rebuilt_mails == mails
    assert len(sent + rebuilt_sent) == 2 and len(mails + rebuilt_mails) == 2


def test_service_attendance_sends_once_per_day(qapp, tmp_path, monkeypatch) -> None:
    """按课程×日期在实例内去重；次日再发，重建不会恢复内存发送状态。"""
    from src.services import email_sender

    # 不创建真实发送队列；保留 _notify，仅在邮件边界记录交付。
    monkeypatch.setattr(
        email_sender, "get_sender",
        lambda: SimpleNamespace(send=lambda *_args: pytest.fail("不应连接真实邮件队列")),
    )
    settings, dm, svc = _service(tmp_path)
    settings.set("General", "reminder_enabled", "true")
    settings.save()
    courses = [
        _course(reminders={"attendance": True}),
        _course(id="c_002", name="离散数学", reminders={"attendance": True}),
    ]
    for course in courses:
        dm.courses.add_course(course)
    assert dm.courses.save()
    # 同时段的两门课：先只返回第一门，再引入第二门以验证独立去重。
    today_courses = [courses[0]]
    monkeypatch.setattr(dm.courses, "get_today_courses", lambda: today_courses)
    clock = SimpleNamespace(now=datetime(2026, 10, 16, 8, 0))
    sent: list[tuple[date, str, str]] = []
    mails: list[tuple[date, str, str]] = []
    names = {"c_001": "算法设计与分析", "c_002": "离散数学"}
    bodies = {
        "c_001": "「算法设计与分析」08:30 开始\n地点: 二教 301\n"
                 "这门课会点名，记得按时到、别忘了签到。",
        "c_002": "「离散数学」08:30 开始\n地点: 二教 301\n"
                 "这门课会点名，记得按时到、别忘了签到。",
    }

    def observe(service) -> None:
        service.reminder_notify.connect(
            lambda title, body: sent.append((clock.now.date(), title, body)))
        monkeypatch.setattr(
            service, "_send_email",
            lambda subject, body: mails.append((clock.now.date(), subject, body)),
        )

    def poll(service, day: int, minute: int) -> None:
        clock.now = datetime(2026, 10, day, 8, minute)
        service._reset_notified_if_new_day(clock.now)
        service._check_attendance(clock.now)

    def assert_deliveries(expected: list[tuple[date, str]]) -> None:
        # 日期与独立课程 id 组成期望记录，托盘、邮件均比较完整内容及顺序。
        assert sent == [(day, "点名提醒", bodies[cid]) for day, cid in expected]
        assert mails == [
            (day, f"点名提醒 - {names[cid]}", bodies[cid]) for day, cid in expected
        ]

    observe(svc)
    first_day = date(2026, 10, 16)
    next_day = date(2026, 10, 17)
    expected = [(first_day, "c_001")]
    poll(svc, 16, 0)
    assert_deliveries(expected)
    poll(svc, 16, 5)
    assert_deliveries(expected)

    today_courses.append(courses[1])
    expected.append((first_day, "c_002"))
    poll(svc, 16, 6)
    assert_deliveries(expected)
    poll(svc, 16, 7)
    assert_deliveries(expected)

    expected.extend([(next_day, "c_001"), (next_day, "c_002")])
    poll(svc, 17, 0)
    assert_deliveries(expected)
    poll(svc, 17, 5)
    assert_deliveries(expected)
    assert svc._attendance_sent == {
        "c_001@2026-10-17@08:30", "c_002@2026-10-17@08:30",
    }, "跨日清除旧键，新日期由真实检查登记；测试不手工注入去重状态"

    # 同一路径重建设置、数据和服务：课程持久化，点名发送状态仅存内存。
    _settings2, dm2, rebuilt = _service(tmp_path)
    assert dm2 is not dm and rebuilt is not svc
    assert dm2.courses.courses == dm.courses.courses
    assert rebuilt._attendance_sent == set()
    monkeypatch.setattr(dm2.courses, "get_today_courses", lambda: dm2.courses.courses)
    observe(rebuilt)
    expected.extend([(next_day, "c_001"), (next_day, "c_002")])
    poll(rebuilt, 17, 6)
    assert_deliveries(expected)
    poll(rebuilt, 17, 7)
    assert_deliveries(expected)
    assert rebuilt._attendance_sent == svc._attendance_sent


# ── 右键开关写入的数据结构 ─────────────────────────────────

@pytest.mark.parametrize(("reminder_fields", "expected_lead"), [
    pytest.param({}, 30, id="default-lead"),
    pytest.param(
        {"reminders": {"email": True, "channels": ["tray", "email"]}},
        30, id="preserve-other-reminders"),
    pytest.param(
        {"reminders": {"lead_minutes": 60, "email": False, "channels": ["tray"]}},
        60, id="preserve-custom-lead"),
])
def test_toggle_attendance_writes_schema(
        qapp, sandbox, reminder_fields: dict, expected_lead: int) -> None:
    from copy import deepcopy

    from src.models.course import CourseModel
    from src.services.data_manager import DataManager
    from src.ui.widgets.course_table import toggle_course_attendance

    dm = DataManager(sandbox)
    dm._reload_timer.stop()        # 不留运行中的定时器（见 conftest 的清理说明）
    cid = dm.courses.add_course({
        "name": "算法", "day_of_week": 1,
        "time_slots": [{"start": 1, "end": 2}], **deepcopy(reminder_fields),
    })
    assert dm.courses.save()
    expected_course = deepcopy(next(c for c in dm.courses.courses if c["id"] == cid))
    expected_reminders = deepcopy(reminder_fields.get("reminders", {}))
    changes: list[str] = []
    dm.data_changed.connect(changes.append)

    for count, enabled in enumerate((True, False), start=1):
        assert toggle_course_attendance(dm, cid) is enabled
        expected_reminders.update(attendance=enabled, lead_minutes=expected_lead)
        expected_course["reminders"] = expected_reminders
        assert dm.courses.courses == [expected_course]
        # 每次切换后都新建模型读取磁盘，不用旧实例的内存证明持久化。
        reloaded = CourseModel(dm.courses.file_path)
        reloaded.load()
        assert reloaded.courses == [expected_course]
        assert changes == ["course"] * count


# ── 摘要里标注会点名的课 ───────────────────────────────────

def test_digest_marks_attendance_courses() -> None:
    from scripts.send_digest import _course_line

    assert "会点名" in _course_line({"name": "算法", "reminders": {"attendance": True}})
    assert "会点名" not in _course_line({"name": "算法"})


@pytest.mark.parametrize(("reminder_fields", "expected_mark"), [
    ({}, False),
    ({"reminders": None}, False),
    ({"reminders": {}}, False),
    ({"reminders": {"attendance": False}}, False),
    ({"reminders": {"lead_minutes": 5}}, False),
    ({"reminders": {"attendance": False, "lead_minutes": 30}}, False),
    ({"reminders": {"attendance": True}}, True),
    ({"reminders": {"attendance": True, "lead_minutes": 60}}, True),
])
def test_digest_attendance_decision_preserves_course_details(
        reminder_fields: dict, expected_mark: bool) -> None:
    from scripts.send_digest import _course_line

    line = _course_line(_course(**reminder_fields))
    assert line.count("会点名") == int(expected_mark)
    assert line.startswith("  • 算法设计与分析 08:30-")
    assert "(二教 301)" in line


def test_course_panel_signal_writes_attendance(qapp, tmp_path) -> None:
    """课程表面板：右键菜单信号 → 槽 → 数据（emit → connect → slot 两端都要能追到）。"""
    from src.services.data_manager import DataManager
    from src.ui.panels.course_panel import CoursePanel

    dm = DataManager(tmp_path)
    dm._reload_timer.stop()        # 不留运行中的定时器（见 conftest 的清理说明）
    dm.courses.add_course({"name": "算法", "day_of_week": 1,
                           "time_slots": [{"start": 1, "end": 2}]})
    dm.courses.save()
    panel = CoursePanel(dm)
    cid = dm.courses.courses[0]["id"]

    panel._table.course_attendance_toggle_requested.emit(cid)
    assert dm.courses.courses[0]["reminders"]["attendance"] is True


def test_course_panel_menu_selection_emits_once_and_persists_both_states(
        qapp, sandbox, monkeypatch) -> None:
    from PySide6.QtCore import QPoint

    from src.models.course import CourseModel
    from src.services.data_manager import DataManager
    from src.ui.panels.course_panel import CoursePanel
    from src.ui.widgets import course_table

    dm = DataManager(sandbox)
    dm._reload_timer.stop()
    cid = dm.courses.add_course(_course(day_of_week=1))
    other_id = dm.courses.add_course(_course(id="c_002", name="Other", day_of_week=2))
    assert dm.courses.save()
    untouched = next(c for c in dm.courses.courses if c["id"] == other_id)
    panel = CoursePanel(dm)
    table = panel._table
    emitted: list[str] = []
    choices: list[tuple] = []
    table.course_attendance_toggle_requested.connect(emitted.append)
    index = SimpleNamespace(isValid=lambda: True, row=lambda: 0, column=lambda: 0)
    monkeypatch.setattr(table, "indexAt", lambda _pos: index)

    def choose_attendance(menu):
        actions = [action for action in menu.actions()
                   if tuple(action.data() or ()) == ("toggle_attendance", cid)]
        assert len(actions) == 1
        choices.append(tuple(actions[0].data()))
        return actions[0]

    monkeypatch.setattr(course_table, "show_at_cursor", choose_attendance)
    for expected, count in ((True, 1), (False, 2)):
        table._cell_courses[(0, 0)] = next(c for c in dm.courses.courses if c["id"] == cid)
        table._on_context_menu(QPoint())
        assert emitted == [cid] * count
        expected_conf = {"attendance": expected, "lead_minutes": 30}
        current = next(c for c in dm.courses.courses if c["id"] == cid)
        assert current["reminders"] == expected_conf
        reloaded = CourseModel(dm.courses.file_path)
        reloaded.load()
        persisted = {c["id"]: c for c in reloaded.courses}
        assert persisted[cid]["reminders"] == expected_conf
        assert persisted[other_id] == untouched
    assert choices == [("toggle_attendance", cid), ("toggle_attendance", cid)]
