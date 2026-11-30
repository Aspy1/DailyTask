"""P1：创建类命令必须按**显式提交的字段**回读验收（审计 2026-11-21）。

复现（静态审查）：`add_task` / `add_course` / `add_plan` 的验收只看"标题/名称在不在"，
于是 `--due` / `--slots` / `--slot` / `--priority` 写错也照样报"验收通过"。
审计原文：对接收 AI 命令的入口，用提交回执中的稳定记录 ID 回读截止时间、课程节次、
计划日期和默认字段；把提交成功、验收覆盖与可撤销性作为独立字段。

同位验收的老坑（`ERRORS #060`）：**验收与写入同一口径** —— 课程名归一化
（`match_course_from`）与日期解析（`parse_date`）必须调同一个函数。
"""

import json
import re
from copy import deepcopy
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from helpers import read_json, run

from src.models import semester_paths
from src.services import ai_verify


def _seed_registry(sandbox) -> None:
    payload = {"_version": 1, "current_semester": "sem_001", "semesters": [
        {"id": "sem_001", "name": "本学期", "start_date": "2026-09-21",
         "total_weeks": 16, "period_count": 6, "exam_weeks": 1}]}
    (semester_paths.registry_path(sandbox)).write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _run(command: str) -> str:
    out = run(command)
    assert out.startswith("OK"), out
    header, separator, _ = out.partition(" | ")
    tokens = header.split()
    operation, _ = ai_verify.parse_command(command)
    assert separator and tokens[:2] == ["OK", operation], out
    prefixes = {"add_task": "t", "add_course": "c", "add_habit": "h", "add_expense": "e"}
    if operation == "add_plan":
        assert tokens == ["OK", operation], out
    else:
        assert len(tokens) == 3, out
        assert re.fullmatch(rf"{prefixes[operation]}_[0-9]+", tokens[2]), out
    return out


@pytest.mark.parametrize("output", [
    "OKAY add_task t_001 | task", "OK_ERROR add_task t_001 | task",
    "OK add_course c_001 | task", "OK add_task | task",
    "OK add_task c_001 | task", "OK add_task task | task",
    "OK add_task t_bad | task", "OK add_task t_001 extra | task",
    "OK add_task t_001", "OK add_task t_001x | task", "",
])
def test_run_rejects_malformed_receipts(monkeypatch, output) -> None:
    monkeypatch.setitem(globals(), "run", lambda _command: output)
    with pytest.raises(AssertionError):
        _run("python scripts/actions.py add_task --title task --due 2026-12-02T09:05")


@pytest.mark.parametrize(("operation", "output"), [
    ("add_task", "OK add_task t_001 | task"),
    ("add_course", "OK add_course c_001 | course"),
    ("add_habit", "OK add_habit h_001 | habit"),
    ("add_expense", "OK add_expense e_001 | expense"),
    ("add_plan", "OK add_plan | 2026-12-02 | slot=2 | plan"),
])
def test_run_preserves_valid_receipts(monkeypatch, operation, output) -> None:
    monkeypatch.setitem(globals(), "run", lambda _command: output)
    assert _run(f"python scripts/actions.py {operation}") == output


def _check(sandbox, command: str) -> tuple[str, str]:
    before = ai_verify.observe(command, sandbox)
    out = _run(command)
    return ai_verify.check(command, before, out, sandbox)


# ── 作业：截止时间 / 课程 / 优先级 ──────────────────────────


def test_add_task_verifies_due_date(sandbox, monkeypatch) -> None:
    """`--due` 写错了不能报"验收通过"。"""
    class FixedDateTime(datetime):
        @classmethod
        def now(cls) -> datetime:
            return cls(2026, 11, 29, 9, 5)

    monkeypatch.setitem(globals(), "datetime", FixedDateTime)
    due = (datetime.now() + timedelta(days=3)).isoformat(timespec="minutes")
    command = f'python scripts/actions.py add_task --title 算法实验 --due {due} --course 算法'
    before = ai_verify.observe(command, sandbox)
    out = _run(command)
    state, detail = ai_verify.check(command, before, out, sandbox)
    assert state == ai_verify.VERIFIED, detail
    assert due[:10] in detail, detail
    task_id = out.partition(" | ")[0].split()[2]
    tasks = [task for task in read_json(sandbox, "tasks.json")["tasks"] if task["id"] == task_id]
    assert len(tasks) == 1
    assert tasks[0]["due_date"] == "2026-12-02T09:05:00"
    assert tasks[0]["course_name"] == "算法"
    assert due in detail, detail


def test_add_task_reports_mismatch_when_due_is_wrong(sandbox) -> None:
    """命令回 OK 但落盘值对不上 → MISMATCH（不是 VERIFIED）。"""
    due = (datetime.now() + timedelta(days=3)).isoformat(timespec="minutes")
    command = f'python scripts/actions.py add_task --title 算法实验 --due {due}'
    before = ai_verify.observe(command, sandbox)
    out = _run(command)
    task_id = out.partition(" | ")[0].split()[2]
    _rewrite(sandbox, task_id, {"due_date": "2001-01-01T00:00:00"})

    state, detail = ai_verify.check(command, before, out, sandbox)

    assert state == ai_verify.MISMATCH, detail
    assert "截止" in detail


def test_add_task_reports_mismatch_when_course_is_wrong(sandbox) -> None:
    command = ('python scripts/actions.py add_task --title 算法实验 '
               '--due 2026-12-02T09:05 --course 算法')
    before = ai_verify.observe(command, sandbox)
    out = _run(command)
    _rewrite(sandbox, out.partition(" | ")[0].split()[2], {"course_name": "错误课程"})

    state, detail = ai_verify.check(command, before, out, sandbox)

    assert state == ai_verify.MISMATCH, detail
    assert "课程" in detail, detail


def test_add_course_verifies_slots_and_day(sandbox) -> None:
    command = ('python scripts/actions.py add_course --name 高等数学 '
               '--day 2 --slots "3-4" --location 教学楼A')
    before = ai_verify.observe(command, sandbox)
    out = _run(command)
    state, detail = ai_verify.check(command, before, out, sandbox)

    assert state == ai_verify.VERIFIED, detail
    assert "3-4" in detail or "节" in detail
    course_id = out.partition(" | ")[0].split()[2]
    courses = [course for course in read_json(sandbox, "courses.json")["courses"]
               if course["id"] == course_id]
    assert len(courses) == 1
    assert courses[0]["name"] == "高等数学"
    assert courses[0]["day_of_week"] == 2
    assert courses[0]["time_slots"] == [{"start": 3, "end": 4, "location": "教学楼A"}]
    assert "第 2 天 3-4 节" in detail, detail


def test_add_course_reports_mismatch_when_slots_are_wrong(sandbox) -> None:
    command = ('python scripts/actions.py add_course --name 高等数学 '
               '--day 2 --slots "3-4" --location 教学楼A')
    before = ai_verify.observe(command, sandbox)
    out = _run(command)
    state, detail = ai_verify.check(command, before, out, sandbox)
    assert state == ai_verify.VERIFIED, detail
    course_id = out.partition(" | ")[0].split()[2]
    expected = deepcopy(read_json(sandbox, "courses.json"))
    course = next(course for course in expected["courses"] if course["id"] == course_id)
    slot = next(slot for slot in course["time_slots"]
                if (slot["start"], slot["end"]) == (3, 4))
    slot.update({"start": 5, "end": 6})

    _rewrite_course(sandbox, course_id, {"start": 5, "end": 6}, slot=(3, 4))

    assert read_json(sandbox, "courses.json") == expected
    state, detail = ai_verify.check(command, before, out, sandbox)

    assert state == ai_verify.MISMATCH, detail
    assert detail == "节次是 5-6", detail


@pytest.mark.parametrize(("changes", "slot", "label"), [
    ({"day_of_week": 4}, None, "星期"),
    ({"start": 5, "end": 6}, (3, 4), "节次"),
    ({"location": "错误地点"}, (3, 4), "地点"),
])
def test_add_course_rejects_each_wrong_field(sandbox, changes, slot, label) -> None:
    command = ('python scripts/actions.py add_course --name 高等数学 '
               '--day 2 --slots "3-4" --location 教学楼A')
    before = ai_verify.observe(command, sandbox)
    out = _run(command)
    _rewrite_course(sandbox, out.partition(" | ")[0].split()[2], changes, slot=slot)

    state, detail = ai_verify.check(command, before, out, sandbox)

    assert state == ai_verify.MISMATCH, detail
    assert label in detail, detail


def test_add_plan_verifies_the_date_it_wrote_to(sandbox) -> None:
    """固定日期，精确核对 slot=2；异日同标题、不同节次的计划不得干扰。"""
    day, other_day = "2026-12-02", "2026-12-03"
    _run(f'python scripts/actions.py add_plan --date {other_day} --title 背单词 --slot 1')
    other_plans = deepcopy(read_json(sandbox, "daily_logs.json")["plans"][other_day])
    command = f'python scripts/actions.py add_plan --date {day} --title 背单词 --slot 2'
    before = ai_verify.observe(command, sandbox)
    assert before == {"count": 0}, before

    out = _run(command)
    state, detail = ai_verify.check(command, before, out, sandbox)

    assert out == f"OK add_plan | {day} | slot=2 | 背单词", out
    assert state == ai_verify.VERIFIED, detail
    assert detail == f"{day} 的计划「背单词」已写入（第 2 节）", detail
    plans = read_json(sandbox, "daily_logs.json")["plans"]
    assert set(plans) == {day, other_day}
    assert [(plan["title"], plan["time_slot"]) for plan in plans[day]] == [("背单词", 2)]
    assert plans[other_day] == other_plans


@pytest.mark.parametrize("corruption", ["wrong_date", "wrong_slot", "other_day_only"])
def test_add_plan_reports_mismatch_when_written_to_another_day(sandbox, corruption) -> None:
    """异日同名计划不得掩盖本次实际回执对应日期的写入错误。"""
    day, other_day = "2026-12-02", "2026-12-03"
    _run(f'python scripts/actions.py add_plan --date {other_day} --title 背单词 --slot 2')
    other_plans = deepcopy(read_json(sandbox, "daily_logs.json")["plans"][other_day])
    command = f'python scripts/actions.py add_plan --date {day} --title 背单词 --slot 2'
    before = ai_verify.observe(command, sandbox)
    assert before == {"count": 0}, before
    out = _run(command)
    assert out == f"OK add_plan | {day} | slot=2 | 背单词", out
    state, detail = ai_verify.check(command, before, out, sandbox)
    assert state == ai_verify.VERIFIED, detail

    payload = read_json(sandbox, "daily_logs.json")
    plans = payload["plans"]
    if corruption == "wrong_date":
        plans["2026-12-04"] = plans.pop(day)
    elif corruption == "wrong_slot":
        plans[day][0]["time_slot"] = 3
    else:
        # 目标日期仍有新增项，防止仅凭条数检查就掩盖跨日误匹配。
        plans[day][0]["title"] = "其他计划"
    (sandbox / "daily_logs.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    state, detail = ai_verify.check(command, before, out, sandbox)

    assert state == ai_verify.MISMATCH, detail
    assert day in detail, detail
    if corruption == "wrong_slot":
        assert "节次" in detail, detail
    assert read_json(sandbox, "daily_logs.json")["plans"][other_day] == other_plans


def test_add_habit_verifies_schedule_and_duration(sandbox) -> None:
    command = 'python scripts/actions.py add_habit --name 跑步 --schedule "daily/2" --duration 30'
    before = ai_verify.observe(command, sandbox)
    out = _run(command)
    state, detail = ai_verify.check(command, before, out, sandbox)

    assert state == ai_verify.VERIFIED, detail
    habit_id = out.partition(" | ")[0].split()[2]
    habits = [habit for habit in read_json(sandbox, "habits.json")["habits"]
              if habit["id"] == habit_id]
    assert len(habits) == 1
    assert habits[0]["schedule"] == {"type": "daily", "times_per_day": 2}
    assert habits[0]["duration_minutes"] == 30
    assert detail == "习惯「跑步」已写入（周期 daily/2 · 30 分钟）", detail


@pytest.mark.parametrize(("changes", "label"), [
    ({"schedule": {"type": "daily", "times_per_day": 1}}, "周期"),
    ({"duration_minutes": 45}, "时长"),
    ({"duration_minutes": 130}, "时长"),
])
def test_add_habit_rejects_each_wrong_schedule_or_duration(sandbox, changes, label) -> None:
    """daily/1、错误时长不能被名称或其他数字中的 30 掩盖。"""
    command = 'python scripts/actions.py add_habit --name 跑步30 --schedule "daily/2" --duration 30'
    before = ai_verify.observe(command, sandbox)
    out = _run(command)
    state, detail = ai_verify.check(command, before, out, sandbox)
    assert state == ai_verify.VERIFIED, detail
    assert detail == "习惯「跑步30」已写入（周期 daily/2 · 30 分钟）", detail
    habit_id = out.partition(" | ")[0].split()[2]
    _rewrite_habit(sandbox, habit_id, changes)

    state, detail = ai_verify.check(command, before, out, sandbox)

    assert state == ai_verify.MISMATCH, detail
    assert label in detail, detail


@pytest.mark.parametrize("reverse_order", [False, True])
@pytest.mark.parametrize(("changes", "expected_detail"), [
    pytest.param({"schedule": {"type": "weekly", "days": [1, 3]}}, "周期是 weekly/1,3",
                 id="wrong-schedule-type"),
    pytest.param({"schedule": {"type": "daily", "times_per_day": 1}}, "周期是 daily/1",
                 id="wrong-daily-interval"),
    pytest.param({"duration_minutes": 45}, "时长是 45", id="wrong-duration"),
])
def test_add_habit_reports_a_wrong_schedule(sandbox, changes, expected_detail, reverse_order) -> None:
    """真实回执定位目标习惯；非目标错误及其他字段的 MISMATCH 不得冒充。"""
    other_out = _run('python scripts/actions.py add_habit --name 散步 '
                     '--schedule "daily/9" --duration 90')
    other_id = other_out.partition(" | ")[0].split()[2]
    command = 'python scripts/actions.py add_habit --name 跑步 --schedule "daily/2" --duration 30'
    before = ai_verify.observe(command, sandbox)
    out = _run(command)
    habit_id = out.partition(" | ")[0].split()[2]
    assert habit_id != other_id
    expected = deepcopy(read_json(sandbox, "habits.json"))
    assert {habit["id"] for habit in expected["habits"]} == {other_id, habit_id}
    if reverse_order:
        expected["habits"].reverse()
        (sandbox / "habits.json").write_text(
            json.dumps(expected, ensure_ascii=False, indent=2), encoding="utf-8")
    state, detail = ai_verify.check(command, before, out, sandbox)
    assert state == ai_verify.VERIFIED, detail
    assert detail == "习惯「跑步」已写入（周期 daily/2 · 30 分钟）", detail
    other = next(habit for habit in expected["habits"] if habit["id"] == other_id)
    assert other["schedule"] == {"type": "daily", "times_per_day": 9}
    assert other["duration_minutes"] == 90
    habit = next(habit for habit in expected["habits"] if habit["id"] == habit_id)
    assert habit["name"] == "跑步"
    assert habit["schedule"] == {"type": "daily", "times_per_day": 2}
    assert habit["duration_minutes"] == 30
    habit.update(changes)
    _rewrite_habit(sandbox, habit_id, changes)
    assert read_json(sandbox, "habits.json") == expected

    state, detail = ai_verify.check(command, before, out, sandbox)

    assert state == ai_verify.MISMATCH, detail
    assert detail == expected_detail, detail


def test_add_expense_verifies_amount_before_the_write(sandbox) -> None:
    """金额是**钱**：回执必须是精确金额，不能只匹配数字子串。"""
    command = 'python scripts/actions.py add_expense --amount 25.5 --category food'
    state, detail = _check(sandbox, command)

    assert state == ai_verify.VERIFIED, detail
    match = re.fullmatch(r"支出 ¥([0-9]+(?:\.[0-9]+)?)（\d{4}-\d{2}-\d{2}）已写入", detail)
    assert match is not None, detail
    assert Decimal(match.group(1)) == Decimal("25.5"), detail


def test_add_expense_reports_mismatch_when_only_amount_is_wrong(sandbox) -> None:
    """125.50 也含 25.5 子串，但仅金额错误就必须报 MISMATCH。"""
    command = 'python scripts/actions.py add_expense --amount 25.5 --category food'
    before = ai_verify.observe(command, sandbox)
    out = _run(command)
    state, detail = ai_verify.check(command, before, out, sandbox)
    assert state == ai_verify.VERIFIED, detail

    expense_id = out.partition(" | ")[0].split()[2]
    payload = read_json(sandbox, "expenses.json")
    original = deepcopy(payload)
    records = [record for record in payload["records"] if record["id"] == expense_id]
    assert len(records) == 1, expense_id
    assert Decimal(str(records[0]["amount"])) == Decimal("25.5")
    records[0]["amount"] = 125.5
    (sandbox / "expenses.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    assert read_json(sandbox, "expenses.json") == payload

    state, detail = ai_verify.check(command, before, out, sandbox)

    assert state == ai_verify.MISMATCH, detail
    assert detail == "支出记录里找不到这一笔", detail
    assert read_json(sandbox, "expenses.json") == payload
    records[0]["amount"] = 25.5
    assert payload == original


# ── 辅助：在磁盘上把刚写的值改坏，模拟"写入路径与验收口径不一致" ──


def _path(sandbox, name: str) -> Path:
    return semester_paths.resolve(sandbox, name)


def _rewrite(sandbox, task_id: str, changes: dict) -> None:
    path = _path(sandbox, "tasks.json")
    payload = json.loads(path.read_text(encoding="utf-8"))
    tasks = [task for task in payload["tasks"] if task["id"] == task_id]
    assert len(tasks) == 1, task_id
    tasks[0].update(changes)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


@pytest.mark.parametrize("reverse_order", [False, True])
def test_rewrite_changes_only_the_receipt_task(sandbox, reverse_order) -> None:
    first = _run('python scripts/actions.py add_task --title interference --due 2026-12-02')
    target = _run('python scripts/actions.py add_task --title target --due 2026-12-02')
    first_id = first.partition(" | ")[0].split()[2]
    target_id = target.partition(" | ")[0].split()[2]
    payload = read_json(sandbox, "tasks.json")
    before = {task["id"]: dict(task) for task in payload["tasks"]}
    if reverse_order:
        payload["tasks"].reverse()
        _path(sandbox, "tasks.json").write_text(json.dumps(payload), encoding="utf-8")

    _rewrite(sandbox, target_id, {"notes": "changed"})

    after = {task["id"]: task for task in read_json(sandbox, "tasks.json")["tasks"]}
    assert set(after) == set(before) == {first_id, target_id}
    assert after[target_id] == {**before[target_id], "notes": "changed"}
    assert after[first_id] == before[first_id]


def test_rewrite_rejects_missing_task_id_without_writing(sandbox) -> None:
    _run('python scripts/actions.py add_task --title existing --due 2026-12-02')
    path = _path(sandbox, "tasks.json")
    before = path.read_bytes()

    with pytest.raises(AssertionError):
        _rewrite(sandbox, "t_missing", {"notes": "changed"})

    assert path.read_bytes() == before


def _rewrite_course(sandbox, course_id: str, changes: dict, *,
                    slot: tuple[int, int] | None = None) -> None:
    path = _path(sandbox, "courses.json")
    payload = json.loads(path.read_text(encoding="utf-8"))
    courses = [course for course in payload["courses"] if course["id"] == course_id]
    assert len(courses) == 1, course_id
    target = courses[0]
    if slot is not None:
        slots = [entry for entry in target["time_slots"]
                 if (entry["start"], entry["end"]) == slot]
        assert len(slots) == 1, (course_id, slot)
        target = slots[0]
    target.update(changes)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


@pytest.mark.parametrize("reverse_order", [False, True])
def test_rewrite_course_changes_only_the_selected_slot(sandbox, reverse_order) -> None:
    first = _run('python scripts/actions.py add_course --name interference '
                 '--day 4 --slots "3-4" --location 教学楼B')
    target = _run('python scripts/actions.py add_course --name target '
                  '--day 2 --slots "3-4" --location 教学楼A')
    first_id = first.partition(" | ")[0].split()[2]
    target_id = target.partition(" | ")[0].split()[2]
    payload = read_json(sandbox, "courses.json")
    assert {course["id"] for course in payload["courses"]} == {first_id, target_id}
    course = next(course for course in payload["courses"] if course["id"] == target_id)
    course["time_slots"][0].update({"day": 2, "weeks": [1, 3]})
    course["time_slots"].append({"start": 1, "end": 2, "day": 5,
                                 "location": "其他教室", "weeks": [2, 4]})
    if reverse_order:
        payload["courses"].reverse()
        course["time_slots"].reverse()
    expected = deepcopy(payload)
    expected_course = next(course for course in expected["courses"]
                           if course["id"] == target_id)
    expected_slot = next(slot for slot in expected_course["time_slots"]
                         if (slot["start"], slot["end"]) == (3, 4))
    expected_slot.update({"start": 5, "end": 6})
    _path(sandbox, "courses.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    _rewrite_course(sandbox, target_id, {"start": 5, "end": 6}, slot=(3, 4))

    assert read_json(sandbox, "courses.json") == expected


@pytest.mark.parametrize("missing", ["course", "slot", "duplicate_slot"])
def test_rewrite_course_rejects_invalid_target_without_writing(sandbox, missing) -> None:
    out = _run('python scripts/actions.py add_course --name existing '
               '--day 2 --slots "3-4" --location 教学楼A')
    course_id = out.partition(" | ")[0].split()[2]
    path = _path(sandbox, "courses.json")
    if missing == "duplicate_slot":
        payload = read_json(sandbox, "courses.json")
        course = next(course for course in payload["courses"] if course["id"] == course_id)
        course["time_slots"].append(deepcopy(course["time_slots"][0]))
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    before = path.read_bytes()

    with pytest.raises(AssertionError):
        _rewrite_course(sandbox, "c_missing" if missing == "course" else course_id,
                        {"start": 5, "end": 6},
                        slot=(1, 2) if missing == "slot" else (3, 4))

    assert path.read_bytes() == before


def _move_plans(sandbox, source: str, target: str, plan_id: str) -> None:
    path = sandbox / "daily_logs.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    plans = payload.get("plans", {})
    assert source in plans, source
    source_plans = plans[source]
    matches = [plan for plan in source_plans if plan.get("id") == plan_id]
    assert len(matches) == 1, plan_id
    if source == target:
        return
    assert all(plan.get("id") != plan_id for plan in plans.get(target, [])), plan_id

    moved = matches[0]
    source_plans.remove(moved)
    if not source_plans:
        del plans[source]
    plans.setdefault(target, []).append(moved)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


@pytest.mark.parametrize("reverse_order", [False, True])
def test_move_plans_preserves_unrelated_records(tmp_path, reverse_order) -> None:
    source, target, other_day = "2026-12-02", "2026-12-03", "2026-12-04"
    selected = {"id": "p_selected", "title": "同名计划", "time_slot": 2}
    payload = {
        "_version": 1,
        "plans": {
            source: [selected, {"id": "p_source", "title": "同名计划", "time_slot": 2},
                     {"title": "无ID源计划", "time_slot": 3}],
            target: [{"id": "p_target", "title": "同名计划", "time_slot": 2},
                     {"id": "p_other_target", "title": "其他计划", "time_slot": 1},
                     {"title": "无ID目标计划", "time_slot": 3}],
            other_day: [{"id": "p_other_day", "title": "同名计划", "time_slot": 2}],
        },
        "logs": {source: {"notes": "保留日志"}},
    }
    if reverse_order:
        payload["plans"][source].reverse()
        payload["plans"][target].reverse()
    expected = deepcopy(payload)
    expected["plans"][source] = [plan for plan in expected["plans"][source]
                                  if plan.get("id") != selected["id"]]
    expected["plans"][target].append(deepcopy(selected))
    path = tmp_path / "daily_logs.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    _move_plans(tmp_path, source, target, selected["id"])

    assert json.loads(path.read_text(encoding="utf-8")) == expected


@pytest.mark.parametrize("target_exists", [False, True])
def test_move_plans_removes_only_the_empty_source_date(tmp_path, target_exists) -> None:
    source, target = "2026-12-02", "2026-12-03"
    selected = {"id": "p_selected", "title": "计划", "time_slot": 2}
    payload = {"plans": {source: [selected]}, "logs": {source: {"notes": "保留日志"}}}
    if target_exists:
        payload["plans"][target] = []
    path = tmp_path / "daily_logs.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    _move_plans(tmp_path, source, target, selected["id"])

    assert json.loads(path.read_text(encoding="utf-8")) == {
        "plans": {target: [selected]}, "logs": payload["logs"],
    }


@pytest.mark.parametrize("invalid", [
    "missing_plans", "missing_source", "empty_source", "missing_id",
    "duplicate_source_id", "duplicate_target_id",
])
def test_move_plans_rejects_invalid_record_without_writing(tmp_path, invalid) -> None:
    source, target = "2026-12-02", "2026-12-03"
    selected = {"id": "p_selected", "title": "计划", "time_slot": 2}
    payload = {"plans": {
        source: [selected],
        target: [{"id": "p_target", "title": "已有计划", "time_slot": 1}],
    }}
    if invalid == "missing_plans":
        del payload["plans"]
    elif invalid == "missing_source":
        del payload["plans"][source]
    elif invalid == "empty_source":
        payload["plans"][source] = []
    elif invalid == "duplicate_source_id":
        payload["plans"][source].append(deepcopy(selected))
    elif invalid == "duplicate_target_id":
        payload["plans"][target].append(deepcopy(selected))
    path = tmp_path / "daily_logs.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    before = path.read_bytes()

    with pytest.raises(AssertionError):
        _move_plans(tmp_path, source, target,
                    "p_missing" if invalid == "missing_id" else selected["id"])

    assert path.read_bytes() == before


@pytest.mark.parametrize("plan_id", ["p_selected", "p_missing"])
def test_move_plans_validates_same_day_without_writing(tmp_path, plan_id) -> None:
    day = "2026-12-02"
    payload = {"plans": {day: [{"id": "p_selected", "title": "计划", "time_slot": 2}]}}
    path = tmp_path / "daily_logs.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    before = path.read_bytes()

    if plan_id == "p_missing":
        with pytest.raises(AssertionError):
            _move_plans(tmp_path, day, day, plan_id)
    else:
        _move_plans(tmp_path, day, day, plan_id)

    assert path.read_bytes() == before


def _rewrite_habit(sandbox, habit_id: str, changes: dict) -> None:
    path = sandbox / "habits.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    habits = [habit for habit in payload["habits"] if habit["id"] == habit_id]
    assert len(habits) == 1, habit_id
    habits[0].update(changes)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


@pytest.mark.parametrize("reverse_order", [False, True])
def test_rewrite_habit_changes_only_the_receipt_habit(sandbox, reverse_order) -> None:
    first = _run('python scripts/actions.py add_habit --name interference --schedule "daily/2"')
    target = _run('python scripts/actions.py add_habit --name target --schedule "daily/2"')
    first_id = first.partition(" | ")[0].split()[2]
    target_id = target.partition(" | ")[0].split()[2]
    payload = read_json(sandbox, "habits.json")
    before = {habit["id"]: dict(habit) for habit in payload["habits"]}
    if reverse_order:
        payload["habits"].reverse()
        (sandbox / "habits.json").write_text(json.dumps(payload), encoding="utf-8")
    schedule = {"type": "daily", "times_per_day": 3}

    _rewrite_habit(sandbox, target_id, {"schedule": schedule})

    after = {habit["id"]: habit for habit in read_json(sandbox, "habits.json")["habits"]}
    assert set(after) == set(before) == {first_id, target_id}
    assert after[target_id] == {**before[target_id], "schedule": schedule}
    assert after[first_id] == before[first_id]


def test_rewrite_habit_rejects_missing_id_without_writing(sandbox) -> None:
    _run('python scripts/actions.py add_habit --name existing --schedule "daily/2"')
    path = sandbox / "habits.json"
    before = path.read_bytes()

    with pytest.raises(AssertionError, match="h_missing"):
        _rewrite_habit(sandbox, "h_missing", {"duration_minutes": 45})

    assert path.read_bytes() == before
