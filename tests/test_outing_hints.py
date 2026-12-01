"""出门与设备提醒（C 类第 7 项，`PLAN.md` P20）。

用户 P20 原话要点：
- **关键物品归位**：出门前提醒归位到**默认位置**（口径：`右手架子上`）
- **倒垃圾**：每天**第一次出门**时提醒 —— 结合日程 / 习惯判断"今天是否会出门"（**上课也算出门**）
- **电子设备**：提醒充电 / 检查电量
- 在**日程界面**给一条**可以直接 x 掉**的提示（骨架见 C 类第 3 项）

"出门"的判断全在**代码**里 ✓ —— 不让模型猜。
"""

import datetime
import json

from src.services.hints import outing_hints, today_hints

# 2026-10-19 是周一（isoweekday == 1）
MONDAY = datetime.date(2026, 10, 19)
MONDAY_NOON = datetime.datetime.combine(MONDAY, datetime.time(12))


def test_no_class_no_plan_means_no_outing_hints() -> None:
    assert outing_hints([], [], MONDAY) == [], "不出门就别啰嗦"


def test_real_course_today_triggers_outing_hints(sandbox) -> None:
    """⭐ 用**真实模型**建一门今天的课（只有课、没有计划）→ 出门提示必须出现。

    回归 R7：`_has_class_on()` 原来按 `time_slots[].day` 判断，而**生产里没有这个字段**
    （星期在 `course.day_of_week`）—— 于是真实有课也永远不触发，旧测试还专门造了
    带 `day` 的假 slot 来配合实现 ✗。
    """
    from src.services.data_manager import DataManager

    dm = DataManager(sandbox)
    dm.create_semester("出门提示测试", MONDAY, total_weeks=16, exam_weeks=0)
    assert dm.semesters.save() is True
    dm.courses.add_course({"name": "高等数学", "day_of_week": MONDAY.isoweekday(),
                           "weeks": {"start": 1, "end": 16},
                           "time_slots": [{"start": 1, "end": 2, "location": "教三 201"}]})
    assert dm.courses.save() is True

    hints = today_hints(sandbox, now=MONDAY_NOON)
    assert "outing.keys" in [h.key for h in hints], "今天有课 → 该提醒出门"
    assert "有课" in next(h.text for h in hints if h.key == "outing.keys")


def test_real_course_on_another_weekday_does_not_trigger(sandbox) -> None:
    """⭐ 反例：课不在今天 → 不该提醒出门（同样是**真实模型**建的课）。"""
    from src.services.data_manager import DataManager

    course_day = MONDAY_NOON + datetime.timedelta(days=1)
    other_day = course_day.isoweekday()
    dm = DataManager(sandbox)
    dm.create_semester("出门提示测试", MONDAY, total_weeks=16, exam_weeks=0)
    assert dm.semesters.save() is True
    dm.courses.add_course({"name": "大学英语", "day_of_week": other_day,
                           "weeks": {"start": 1, "end": 16},
                           "time_slots": [{"start": 3, "end": 4, "location": "教三 202"}]})
    assert dm.courses.save() is True

    assert "outing.keys" in [h.key for h in today_hints(sandbox, now=course_day)]
    assert "outing.keys" not in [h.key for h in today_hints(sandbox, now=MONDAY_NOON)]


def test_courses_outside_the_semester_weeks_do_not_trigger(sandbox) -> None:
    """⭐ 教学周之外的课不算"今天有课" —— 这条规则由 `get_courses_for_date` 统一给 ✓。"""
    from src.services.data_manager import DataManager

    dm = DataManager(sandbox)
    dm.create_semester("出门提示测试", MONDAY, total_weeks=16, exam_weeks=0)
    assert dm.semesters.save() is True
    dm.courses.add_course({"name": "体育", "day_of_week": MONDAY.isoweekday(),
                           "weeks": {"start": 15, "end": 16},        # 只在前 16 周的后两周
                           "time_slots": [{"start": 5, "end": 5, "location": "东操场"}]})
    assert dm.courses.save() is True

    for week in (15, 16):
        course_day = MONDAY_NOON + datetime.timedelta(weeks=week - 1)
        assert "outing.keys" in [h.key for h in today_hints(sandbox, now=course_day)]
    assert "outing.keys" not in [h.key for h in today_hints(sandbox, now=MONDAY_NOON)]
    for outside_day in (MONDAY_NOON - datetime.timedelta(weeks=1),
                        MONDAY_NOON + datetime.timedelta(weeks=16)):
        assert "outing.keys" not in [h.key for h in today_hints(sandbox, now=outside_day)]


def test_a_plan_counts_as_going_out() -> None:
    hints = outing_hints([{"title": "去图书馆"}], [], MONDAY)
    assert hints and "有安排" in hints[0].text


def test_hints_cover_the_three_items() -> None:
    hints = outing_hints([{"title": "x"}], [], MONDAY)
    assert len(hints) == 3, "出门提示必须恰好三项，不能多项或重复"
    text_by_key = {h.key: h.text for h in hints}
    assert set(text_by_key) == {"outing.keys", "outing.trash", "outing.charge"}
    assert "放回" in text_by_key["outing.keys"]
    assert "右手架子上" in text_by_key["outing.keys"], "关键物品归位到默认位置"
    assert "垃圾" in text_by_key["outing.trash"]
    assert any(word in text_by_key["outing.trash"] for word in ("带", "倒"))
    assert "设备" in text_by_key["outing.charge"]
    assert any(word in text_by_key["outing.charge"] for word in ("电量", "充电")), "设备电量或充电提醒"


def test_today_hints_merges_outing_rules(tmp_path) -> None:
    """接进 `today_hints()`：今天有计划 → 出门提示出现（天气没有也不影响）。"""
    today = MONDAY.isoformat()
    (tmp_path / "daily_logs.json").write_text(
        json.dumps({"plans": {today: [{"title": "去实验室"}]}}), encoding="utf-8")
    keys = [h.key for h in today_hints(tmp_path, now=MONDAY_NOON)
            if h.key.startswith("outing.")]
    assert sorted(keys) == ["outing.charge", "outing.keys", "outing.trash"]


# ── 提示条的显示（2026-10-19 审查 §"提示层级过密"）────────────

def test_long_hint_wraps_at_the_dash() -> None:
    """单条长提示要**能换行** —— `QPushButton` 不自动换行 ✗，所以在「——」处插换行。"""
    from src.ui.widgets.hint_bar import HintBar

    text = "今天有安排 —— 出门前把钥匙串 / 卡包放回右手架子上 🔑"
    wrapped = HintBar._wrap_text(text)
    assert wrapped == "今天有安排 ——\n出门前把钥匙串 / 卡包放回右手架子上 🔑"

    # 仅移除破折号后断行处的空格，行首、行尾及行内的空格均须保留。
    spaced_text = "  今天  有安排 ——   出门前把钥匙串 / 卡包放回右手架子上 🔑  "
    assert HintBar._wrap_text(spaced_text) == (
        "  今天  有安排 ——\n出门前把钥匙串 / 卡包放回右手架子上 🔑  "
    ), "断行处以外的空格不能丢失"
    assert HintBar._wrap_text("短提示") == "短提示"


def test_hint_levels_use_different_colours() -> None:
    """警告（warn）与普通建议（info）配色要不同 —— 原来全都橙色，同样抢眼 ✗。"""
    from src.ui.styles.theme import get_colors
    from src.ui.widgets.hint_bar import HintBar

    c = get_colors()
    assert HintBar._chip_qss("warn", c) != HintBar._chip_qss("info", c)
    assert c["orange"] in HintBar._chip_qss("warn", c), "警告用橙色"
    assert c["orange"] not in HintBar._chip_qss("info", c), "普通建议别用警告色"
