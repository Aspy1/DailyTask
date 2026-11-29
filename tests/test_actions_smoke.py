"""scripts/actions.py 命令层冒烟测试。

每条命令在隔离的临时数据目录中跑一遍，断言：
  1. 返回成功（"OK ..."），而不是 ERROR / 异常；
  2. JSON 文件按预期发生变化。

这是改动 actions.py / 数据模型时的安全网。测试不依赖 Qt，也不触碰真实 data/。
"""

from collections.abc import Callable
from datetime import date

import pytest
from helpers import read_json, run

import scripts.actions as actions


def _sandbox_snapshot(sandbox) -> dict:
    """记录沙箱全部路径与字节，覆盖业务文件、备份和临时文件。"""
    return {
        path.relative_to(sandbox).as_posix(): path.read_bytes() if path.is_file() else None
        for path in sandbox.rglob("*")
    }


# ── 作业 ────────────────────────────────────────────────────

def test_add_task_writes_task(sandbox) -> None:
    out = run('python scripts/actions.py add_task --course "算法" '
              '--title "背包问题" --due 2026-06-20')
    assert out.startswith("OK add_task"), out
    data = read_json(sandbox, "tasks.json")
    assert data["archived"] == []
    assert len(data["tasks"]) == 1
    task = data["tasks"][0]
    assert task["id"] == "t_001"
    assert task["id"] == out.split()[2]
    assert task["title"] == "背包问题"
    assert task["course_name"] == "算法"
    assert task["due_date"].startswith("2026-06-20")
    assert task["due_date"] == "2026-06-20T23:00:00"


def test_add_task_without_due_is_rejected(sandbox) -> None:
    """回归：ERRORS #005 —— 缺可选参数不应崩溃，缺必填 due 应报 ERROR。"""
    before = _sandbox_snapshot(sandbox)
    assert before == {}
    out = run('python scripts/actions.py add_task --title "无截止"')
    assert out.startswith("ERROR"), out
    assert out == "ERROR 缺少必填参数 --due"
    assert _sandbox_snapshot(sandbox) == before
    assert read_json(sandbox, "tasks.json") == {}


def test_add_task_without_due_preserves_existing_files(sandbox) -> None:
    created = run('python scripts/actions.py add_task --title "保留" --due 2026-06-20')
    assert created.startswith("OK add_task"), created
    before = _sandbox_snapshot(sandbox)
    assert before
    out = run('python scripts/actions.py add_task --title "无截止"')
    assert out == "ERROR 缺少必填参数 --due"
    assert _sandbox_snapshot(sandbox) == before


def test_complete_task_archives(sandbox) -> None:
    created = run('python scripts/actions.py add_task --title "A" --due 2026-06-20')
    assert created.startswith("OK add_task"), created
    task_id = created.split()[2]
    initial = read_json(sandbox, "tasks.json")
    assert len(initial["tasks"]) == 1
    assert initial["archived"] == []
    original_task = initial["tasks"][0]
    assert original_task["id"] == task_id
    out = run(f"python scripts/actions.py complete_task --id {task_id}")
    assert out.startswith("OK complete_task"), out
    assert out == f"OK complete_task {task_id}"
    data = read_json(sandbox, "tasks.json")
    assert data["tasks"] == []
    assert len(data["archived"]) == 1
    assert data["archived"][0]["status"] == "completed"
    assert {key: data["archived"][0][key] for key in original_task} == {
        **original_task, "status": "completed",
    }


# ── 考试 ────────────────────────────────────────────────────

def test_add_exam(sandbox) -> None:
    created = run('python scripts/actions.py add_course --name "高等数学" --day 1 '
                  '--weeks 1-16 --slots 1-2 --location A201')
    assert created.startswith("OK add_course"), created
    out = run('python scripts/actions.py add_exam --course "高等数学" '
              '--date 2026-06-20 --scope "第1-8章"')
    assert out.startswith("OK add_exam"), out
    exam = read_json(sandbox, "exams.json")["exams"][0]
    assert exam["id"] == "e_001"
    assert exam["exam_date"] == "2026-06-20"
    assert exam["scope"] == "第1-8章"
    assert exam["course_name"] == "高等数学"


# ── 习惯 ────────────────────────────────────────────────────

def test_add_habit_weekly(sandbox) -> None:
    out = run('python scripts/actions.py add_habit --name "跑步" '
              '--schedule "weekly/1,3,5" --duration 45')
    assert out.startswith("OK add_habit"), out
    h = read_json(sandbox, "habits.json")["habits"][0]
    assert h["id"] == "h_001"
    assert h["schedule"] == {"type": "weekly", "days": [1, 3, 5]}
    assert h["duration_minutes"] == 45


@pytest.mark.parametrize("log_day", ["2026-12-31", "2027-01-01"])
def test_log_habit(sandbox, monkeypatch, log_day) -> None:
    fixed_today = date.fromisoformat(log_day)

    class FixedDate(date):
        @classmethod
        def today(cls) -> date:
            return fixed_today

    completed_at = f"{log_day}T00:01:00"
    monkeypatch.setattr(actions, "date", FixedDate)
    monkeypatch.setattr(actions, "now_iso", lambda: completed_at)
    created = run('python scripts/actions.py add_habit --name "跑步" --schedule "daily/1"')
    assert created.startswith("OK add_habit"), created
    habit_id = created.split()[2]
    out = run(f"python scripts/actions.py log_habit --id {habit_id}")
    assert out.startswith("OK log_habit"), out
    data = read_json(sandbox, "habits.json")
    assert len(data["habits"]) == 1
    assert data["habits"][0]["id"] == habit_id
    assert data["habits"][0]["streak"] == 1
    assert data["logs"][log_day][habit_id]["completed"] is True
    assert data["logs"] == {
        log_day: {habit_id: {"completed": True, "completed_at": completed_at}},
    }


# ── 日程计划 ────────────────────────────────────────────────

_TWO_PLANS = ("python scripts/actions.py replace_plans --date 2026-06-08 "
              '--plans \'[{"title":"A","time_slot":1},{"title":"B","time_slot":2}]\'')


def test_add_plan(sandbox) -> None:
    out = run('python scripts/actions.py add_plan --date 2026-06-08 '
              '--title "复习" --slot 3')
    assert out.startswith("OK add_plan"), out
    plans = read_json(sandbox, "daily_logs.json")["plans"]
    assert set(plans) == {"2026-06-08"}
    assert len(plans["2026-06-08"]) == 1
    plan = plans["2026-06-08"][0]
    assert plan["time_slot"] == 3
    assert plan["title"] == "复习"


def test_replace_plans(sandbox) -> None:
    old = run('python scripts/actions.py add_plan --date 2026-06-08 '
              '--title "旧计划" --slot 3 --note "应被替换"')
    assert old.startswith("OK add_plan"), old
    other = run('python scripts/actions.py add_plan --date 2026-06-09 '
                '--title "他日保留" --slot 4 --note "保留备注"')
    assert other.startswith("OK add_plan"), other
    before = read_json(sandbox, "daily_logs.json")
    assert len(before["plans"]["2026-06-08"]) == 1
    assert before["plans"]["2026-06-08"][0]["title"] == "旧计划"
    assert len(before["plans"]["2026-06-09"]) == 1
    out = run(_TWO_PLANS)
    assert out.startswith("OK replace_plans"), out
    plans = read_json(sandbox, "daily_logs.json")["plans"]["2026-06-08"]
    assert [p["title"] for p in plans] == ["A", "B"]
    assert read_json(sandbox, "daily_logs.json") == {
        **before,
        "plans": {
            **before["plans"],
            "2026-06-08": [
                {"title": "A", "time_slot": 1, "type": "custom"},
                {"title": "B", "time_slot": 2, "type": "custom"},
            ],
        },
    }


def test_delete_plan(sandbox) -> None:
    seeded = run(_TWO_PLANS)
    assert seeded.startswith("OK replace_plans"), seeded
    before = read_json(sandbox, "daily_logs.json")
    assert before["plans"]["2026-06-08"] == [
        {"title": "A", "time_slot": 1, "type": "custom"},
        {"title": "B", "time_slot": 2, "type": "custom"},
    ]
    out = run("python scripts/actions.py delete_plan --date 2026-06-08 --index 0")
    assert out.startswith("OK delete_plan"), out
    plans = read_json(sandbox, "daily_logs.json")["plans"]["2026-06-08"]
    assert [p["title"] for p in plans] == ["B"]
    assert plans == [before["plans"]["2026-06-08"][1]]
    assert read_json(sandbox, "daily_logs.json") == {
        **before,
        "plans": {**before["plans"], "2026-06-08": [before["plans"]["2026-06-08"][1]]},
    }


# ── 课程 ────────────────────────────────────────────────────

def test_add_then_delete_course(sandbox) -> None:
    out = run('python scripts/actions.py add_course --name "高等数学" --day 1 '
              '--weeks 1-16 --slots 1-2 --location A201')
    assert out.startswith("OK add_course"), out
    assert len(read_json(sandbox, "courses.json")["courses"]) == 1
    c = read_json(sandbox, "courses.json")["courses"][0]
    assert c["id"] == "c_001"
    assert c["id"] == out.split()[2]
    assert c["name"] == "高等数学"
    assert c["day_of_week"] == 1
    assert c["weeks"] == {"start": 1, "end": 16}
    assert c["time_slots"][0] == {"start": 1, "end": 2, "location": "A201"}
    assert c["time_slots"] == [{"start": 1, "end": 2, "location": "A201"}]

    other = run('python scripts/actions.py add_course --name "英语" --day 3 '
                '--weeks 2-12 --slots 3-4 --location B202')
    assert other.startswith("OK add_course"), other
    other_id = other.split()[2]
    before = read_json(sandbox, "courses.json")
    assert other_id != c["id"]
    assert [course["id"] for course in before["courses"]] == [c["id"], other_id]

    out = run("python scripts/actions.py delete_course --id c_001")
    assert out.startswith("OK delete_course"), out
    assert read_json(sandbox, "courses.json") == {
        **before, "courses": [before["courses"][1]],
    }
    out = run(f"python scripts/actions.py delete_course --id {other_id}")
    assert out.startswith("OK delete_course"), out
    assert read_json(sandbox, "courses.json")["courses"] == []


# ── 物品 ────────────────────────────────────────────────────

def test_add_update_delete_item(sandbox) -> None:
    out = run('python scripts/actions.py add_item --name "洗发水" '
              '--category 日常消耗品 --quantity 2 --location 浴室')
    assert out.startswith("OK add_item"), out
    it = read_json(sandbox, "inventory.json")["items"][0]
    assert it["id"] == "i_001"
    item_id = it["id"]
    assert item_id == out.split()[2]
    assert it["quantity"] == 2
    assert it["status"] == "充足"
    original_item = it
    other = run('python scripts/actions.py add_item --name "毛巾" '
                '--quantity 5 --location 学校 --notes "保留备注"')
    assert other.startswith("OK add_item"), other
    other_id = other.split()[2]
    before = read_json(sandbox, "inventory.json")
    assert other_id != item_id
    assert [item["id"] for item in before["items"]] == [item_id, other_id]

    out = run(f"python scripts/actions.py update_item --id {item_id} "
              "--quantity 0 --status 需购")
    assert out.startswith("OK update_item"), out
    it = read_json(sandbox, "inventory.json")["items"][0]
    assert it["quantity"] == 0
    assert it["status"] == "需购"
    updated = read_json(sandbox, "inventory.json")
    assert updated == {
        **before,
        "items": [
            {**original_item, "quantity": 0, "remaining_doses": 0,
             "status": "需购", "status_locked": True, "updated_at": it["updated_at"]},
            before["items"][1],
        ],
    }

    out = run(f"python scripts/actions.py delete_item --id {item_id}")
    assert out.startswith("OK delete_item"), out
    assert read_json(sandbox, "inventory.json") == {
        **updated, "items": [before["items"][1]],
    }
    out = run(f"python scripts/actions.py delete_item --id {other_id}")
    assert out.startswith("OK delete_item"), out
    assert read_json(sandbox, "inventory.json")["items"] == []


@pytest.fixture
def quantity_item(sandbox) -> Callable[[str], dict]:
    """共用创建路径，同时核对数量用例的成功回执和唯一落盘记录。"""
    def add_item(command: str) -> dict:
        out = run(command)
        assert out.startswith("OK add_item"), out
        items = read_json(sandbox, "inventory.json")["items"]
        assert len(items) == 1
        assert items[0]["id"] == out.split()[2]
        return items[0]

    return add_item


def test_add_item_quantity_zero_marks_restock(sandbox, quantity_item) -> None:
    """--quantity 0（已用完）应记为需购。

    回归：cmd_add_item 原用 `args.quantity or 1`，把 0 当缺省值 → 记为 1 件充足。
    """
    it = quantity_item('python scripts/actions.py add_item --name "洗衣液" --quantity 0')
    assert it["quantity"] == 0 and it["status"] == "需购"


def test_add_item_without_quantity_defaults_to_one(sandbox, quantity_item) -> None:
    """不传 --quantity 时仍默认 1 件（不能因为区分 0 而变成 0 或缺值）。"""
    it = quantity_item('python scripts/actions.py add_item --name "洗发水"')
    assert it["quantity"] == 1 and it["status"] == "充足"


def test_need_restock_and_lookup(sandbox) -> None:
    created = run('python scripts/actions.py add_item --name "洗衣液" --quantity 2')
    assert created.startswith("OK add_item"), created
    item_id = created.split()[2]
    updated = run(f"python scripts/actions.py update_item --id {item_id} --status 需购")
    assert updated.startswith("OK update_item"), updated
    stocked = run('python scripts/actions.py add_item --name "毛巾" --quantity 5')
    assert stocked.startswith("OK add_item"), stocked
    stocked_id = stocked.split()[2]
    unrelated = run('python scripts/actions.py add_item --name "牙膏" --quantity 0')
    assert unrelated.startswith("OK add_item"), unrelated
    unrelated_id = unrelated.split()[2]
    before = read_json(sandbox, "inventory.json")
    assert [item["id"] for item in before["items"]] == [item_id, stocked_id, unrelated_id]
    assert [item["status"] for item in before["items"]] == ["需购", "充足", "需购"]
    out = run("python scripts/actions.py need_restock")
    assert "洗衣液" in out, out
    assert [line.split()[0] for line in out.splitlines()] == [
        f"[{item_id}]", f"[{unrelated_id}]",
    ], out
    out = run("python scripts/actions.py lookup_item --name 洗衣")
    assert "FOUND 1" in out, out
    lines = out.splitlines()
    assert len(lines) == 2, out
    assert lines[-1] == "FOUND 1", out
    assert lines[0].split()[0] == f"[{item_id}]", out
    assert "洗衣液" in lines[0], out
    assert read_json(sandbox, "inventory.json") == before


# ── 概览 / 未知命令 ─────────────────────────────────────────

def test_status(sandbox) -> None:
    run('python scripts/actions.py add_task --title "A" --due 2026-06-20')
    out = run("python scripts/actions.py status")
    assert "tasks=1" in out


def test_unknown_action_reports_error(sandbox) -> None:
    out = run("python scripts/actions.py definitely_not_a_command")
    assert out.startswith("ERROR") and "unknown action" in out.lower(), out
