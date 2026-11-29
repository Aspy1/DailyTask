"""日程的「学习 / 生活」区分（C 类第 2 项，用户用例表第 13 条）。

用户原话："日程表界面有些拥挤了，加功能区分学习和生活显示"。

设计：**规则给默认 + 用户可覆盖 + 顶部筛选**
（不按类别分组 —— 日程是按**节次**排的，分组会打乱时间轴 ✗）。
"""

from copy import deepcopy

import pytest

from src.models.daily_log import LIFE, STUDY, DailyLogModel, plan_category
from src.ui.widgets.schedule_filter import visible


def test_plan_category_defaults_by_rule() -> None:
    """规则给默认：带 `course_name` / 课业类 `type` → 学习；其余 → 生活。"""
    assert plan_category({"title": "复习英语"}) == LIFE
    assert plan_category({"title": "复习英语", "course_name": "英语"}) == STUDY
    assert plan_category({"title": "x", "type": "course_note"}) == STUDY


def test_user_override_wins_over_the_rule() -> None:
    """用户改过的以**存下来的**为准（即使规则会判成另一个）。"""
    assert plan_category({"title": "x", "course_name": "英语", "category": LIFE}) == LIFE
    assert plan_category({"title": "x", "category": STUDY}) == STUDY
    assert plan_category({"title": "x", "category": "垃圾值"}) == LIFE, "非法值退回规则"
    assert plan_category({"title": "x", "course_name": "英语", "category": "垃圾值"}) == STUDY
    assert plan_category({"title": "x", "type": "study", "category": "垃圾值"}) == STUDY


def test_filter_visibility_rules() -> None:
    """课程算学习、习惯算生活、计划按规则。"""
    assert visible("all", "course") and visible("all", "habit")
    assert visible("study", "course") is True
    assert visible("life", "course") is False
    assert visible("life", "habit") is True
    assert visible("study", "habit") is False
    assert visible("study", "plan", {"title": "x", "course_name": "英语"}) is True
    assert visible("life", "plan", {"title": "x", "course_name": "英语"}) is False


def test_set_plan_category_persists(sandbox) -> None:
    model = DailyLogModel(sandbox / "daily_logs.json")
    model.add_plan({"title": "复习英语"}, day="2026-10-18")

    assert model.set_plan_category("2026-10-18", 0, STUDY) is True
    assert model.get_plans("2026-10-18")[0]["category"] == STUDY
    # Model 的 setter 只改内存；业务调用方负责显式 save。
    assert model.save() is True
    reopened = DailyLogModel(sandbox / "daily_logs.json")
    assert reopened.get_plans("2026-10-18") == model.get_plans("2026-10-18")
    assert reopened.get_plans("2026-10-18")[0]["category"] == STUDY
    before = deepcopy(model._data)
    disk_before = (sandbox / "daily_logs.json").read_bytes()
    assert model.set_plan_category("2026-10-18", 9, STUDY) is False, "越界返回 False"
    assert model._data == before
    assert (sandbox / "daily_logs.json").read_bytes() == disk_before
    # 用相反类别验证，避免错误地改中第 0 条却因值相同而漏报。
    for day, index, category in (
        ("2026-10-18", -1, LIFE),
        ("2026-10-18", 9, LIFE),
        ("2026-10-19", 0, LIFE),
        ("2026-10-18", 0, "invalid"),
    ):
        assert model.set_plan_category(day, index, category) is False
        assert model._data == before
        assert (sandbox / "daily_logs.json").read_bytes() == disk_before


@pytest.mark.parametrize(("plan", "expected"), [
    pytest.param({"course_name": ""}, LIFE, id="empty-course"),
    pytest.param({"course_name": "  "}, LIFE, id="blank-course"),
    pytest.param({"course_name": None}, LIFE, id="null-course"),
    pytest.param({"type": "course"}, STUDY, id="course-type"),
    pytest.param({"type": "study"}, STUDY, id="study-type"),
    pytest.param({"course_name": "", "type": "study"}, STUDY, id="empty-course-study"),
    pytest.param({"type": "unknown"}, LIFE, id="unknown-type"),
    pytest.param({"course_name": "英语", "type": "unknown"}, STUDY, id="course-unknown-type"),
])
def test_plan_category_defaults_at_boundaries(plan: dict, expected: str) -> None:
    assert plan_category({"title": "x", **plan}) == expected


@pytest.mark.parametrize(("plan", "study_visible", "life_visible"), [
    pytest.param({"title": "x"}, False, True, id="life-default"),
    pytest.param({"course_name": "英语"}, True, False, id="study-default"),
    pytest.param({"type": "study"}, True, False, id="study-type"),
    pytest.param({"category": STUDY}, True, False, id="study-override"),
    pytest.param({"course_name": "英语", "category": LIFE}, False, True, id="life-override"),
    pytest.param({"category": "invalid"}, False, True, id="invalid-life-default"),
    pytest.param({"course_name": "英语", "category": "invalid"}, True, False,
                 id="invalid-study-default"),
])
def test_filter_plan_category_matrix(plan: dict, study_visible: bool, life_visible: bool) -> None:
    assert visible("all", "plan", plan) is True
    assert visible("study", "plan", plan) is study_visible
    assert visible("life", "plan", plan) is life_visible
    assert visible("unknown", "plan", plan) is False


@pytest.mark.parametrize("kind", ["course", "habit", "unknown"])
def test_filter_rejects_unknown_category(kind: str) -> None:
    assert visible("unknown", kind) is False


@pytest.mark.parametrize("category", ["all", "study", "life"])
def test_filter_rejects_unknown_kind(category: str) -> None:
    assert visible(category, "unknown") is False
