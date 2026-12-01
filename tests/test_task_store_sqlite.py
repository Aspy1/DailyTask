# ruff: noqa: RUF043
"""方案 C 原型的功能验收（`MD-files/PERFORMANCE_WORKFLOW.md` §3.3）。

原型只回答"值不值得实装"，所以这里守的是**正确性**而不是性能：

1. 按学期隔离（跨学期不串号）；
2. 未完成筛选；
3. **分页不重不漏**（稳定排序键）；
4. 单条完成幂等；
5. 批量导入幂等（重复导入不重复插入）；
6. 版本化 schema（更高版本拒绝打开）；
7. 在线备份可恢复；
8. 查询计划真的走索引。

性能对照见 `scripts/perf_sqlite_bench.py` 与报告。
"""

import json
import sqlite3
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier, Event

import pytest

from src.services import task_store_sqlite as store


def _tasks(n: int, *, semester_prefix: str = "") -> list[dict]:
    return [{"id": f"{semester_prefix}t_{i:04d}", "title": f"作业 {i}",
             "course_name": f"课程 {i % 5}", "due_date": f"2026-{1 + i % 12:02d}-{1 + i % 28:02d}T23:59:00",
             "status": "completed" if i % 4 == 0 else "pending",
             "tags": ["标签"], "notes": "", "attachments": [],
             "created_at": "2026-01-01T00:00:00", "reminded": False}
            for i in range(n)]


@pytest.fixture
def db(sandbox) -> Iterator[object]:
    connection = store.connect(sandbox / "tasks.db")
    yield connection
    connection.close()


def test_import_and_list_round_trip(db) -> None:
    tasks = _tasks(50)
    tasks[0]["completed_at"] = "2026-01-02T10:00:00"
    tasks[1].update(
        priority="high", tags=["first", "second"], notes="Keep these notes",
        attachments=[{"name": "report.pdf", "stored_name": "saved-report.pdf"}],
        reminded=True,
    )
    assert store.import_tasks(db, "sem_001", tasks) == 50

    got = store.list_tasks(db, "sem_001")

    assert len(got) == 50
    assert {t["id"] for t in got} == {t["id"] for t in tasks}
    assert {task["id"]: task for task in got} == {
        task["id"]: {"priority": "medium", "completed_at": None, **task}
        for task in tasks
    }


def test_semesters_are_isolated(db) -> None:
    """⭐ 身份关联：`semester_id` + `task_id` 是主键，跨学期不串号。"""
    first = _tasks(1)
    second = _tasks(1)
    first[0]["title"] = "第一学期同一任务"
    second[0]["title"] = "第二学期同一任务"
    store.import_tasks(db, "sem_001", first)
    store.import_tasks(db, "sem_002", second)

    assert store.list_tasks(db, "sem_001") == [
        {"priority": "medium", "completed_at": None, **first[0]}
    ]
    assert store.list_tasks(db, "sem_002") == [
        {"priority": "medium", "completed_at": None, **second[0]}
    ]


def test_pending_filter(db) -> None:
    target = _tasks(4)
    other_semester = _tasks(2, semester_prefix="other_")
    store.import_tasks(db, "sem_001", target)
    store.import_tasks(db, "sem_002", other_semester)

    pending = store.pending_tasks(db, "sem_001")
    expected = {task["id"] for task in target if task["status"] == "pending"}

    assert pending and all(t["status"] == "pending" for t in pending)
    assert len(pending) == len(expected)
    assert {task["id"] for task in pending} == expected


def test_pagination_is_complete_and_unique(db) -> None:
    """⭐ 分页不重不漏（稳定排序键是唯一 tie-breaker）。"""
    tasks = _tasks(15)
    for task in tasks:
        task["due_date"] = "2026-04-01T00:00:00"
    tasks.reverse()
    store.import_tasks(db, "sem_001", tasks)

    seen: list[str] = []
    for offset in range(0, len(tasks), 4):
        seen.extend(t["id"] for t in store.page_tasks(
            db, "sem_001", offset=offset, limit=4))

    assert seen == sorted(task["id"] for task in tasks), "同截止时间必须按 task_id 稳定排序"
    assert len(seen) == len(set(seen)), "跨页出现了重复项"
    assert store.page_tasks(db, "sem_001", offset=len(tasks), limit=4) == []


def test_complete_is_idempotent(db) -> None:
    store.import_tasks(db, "sem_001", _tasks(5))

    assert store.complete_task(db, "sem_001", "t_0001", "2026-03-01T10:00:00") is True
    assert store.complete_task(db, "sem_001", "t_0001", "2026-03-02T10:00:00") is False

    task = next(t for t in store.list_tasks(db, "sem_001") if t["id"] == "t_0001")
    assert task["status"] == "completed"
    assert task["completed_at"] == "2026-03-01T10:00:00", "幂等：不再改第二次的时间"


def test_independent_connections_only_complete_the_same_task_once(sandbox) -> None:
    path = sandbox / "tasks.db"
    with closing(store.connect(path)) as db:
        store.import_tasks(db, "sem_001", _tasks(2))

    start = Barrier(2, timeout=10)
    writer_active = Event()
    contender_observed_lock = Event()
    observed_interleaving: list[bool] = []
    stamps = ["2026-03-01T10:00:00", "2026-03-01T10:01:00"]

    def complete(stamp: str) -> bool:
        with closing(store.connect(path)) as db:
            def trace(statement: str) -> None:
                sql = " ".join(statement.upper().split())
                if stamp == stamps[0] and sql.startswith("UPDATE TASKS SET "):
                    # 持有写锁，暂停到另一连接实际观察到 SQLITE_BUSY。
                    observed_interleaving.append(db.in_transaction)
                    writer_active.set()
                    # SQLite 会吞掉回调异常，因此把等待结果留到主线程断言。
                    observed_interleaving.append(contender_observed_lock.wait(10))

            db.set_trace_callback(trace)
            start.wait()
            if stamp == stamps[1]:
                assert writer_active.wait(10), "首个连接未进入持锁 UPDATE"
                db.execute("PRAGMA busy_timeout = 0")
                try:
                    db.execute("BEGIN IMMEDIATE")
                except sqlite3.OperationalError as exc:
                    assert "locked" in str(exc).lower(), str(exc)
                else:
                    raise AssertionError("另一连接未观察到 SQLite 写锁竞争")
                finally:
                    contender_observed_lock.set()
                db.execute("PRAGMA busy_timeout = 5000")
            return store.complete_task(db, "sem_001", "t_0001", stamp)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(complete, stamps))

    assert observed_interleaving == [True, True], "未观察到持锁期间的 SQL 竞争"
    assert results[0] is True
    assert results[1] is False
    with closing(store.connect(path)) as db:
        task = next(t for t in store.list_tasks(db, "sem_001") if t["id"] == "t_0001")
    assert task["status"] == "completed"
    assert task["completed_at"] == stamps[0]


def test_reimport_does_not_duplicate(db) -> None:
    """批量导入幂等（UPSERT）：重复导入同一批不产生重复行。"""
    tasks = _tasks(20)
    store.import_tasks(db, "sem_001", tasks)
    store.import_tasks(db, "sem_001", tasks)

    assert store.counts(db)["total"] == 20
    got = store.list_tasks(db, "sem_001")
    assert len(got) == len(tasks)
    assert {task["id"] for task in got} == {task["id"] for task in tasks}
    assert {task["id"]: task for task in got} == {
        task["id"]: {"priority": "medium", "completed_at": None, **task}
        for task in tasks
    }


def test_reimport_updates_in_place(db) -> None:
    tasks = _tasks(3)
    tasks[0].update(
        priority="high", notes="Keep these notes",
        attachments=[{"name": "notes.txt", "stored_name": "saved-notes.txt"}],
        completed_at="2026-01-02T10:00:00", reminded=True,
    )
    store.import_tasks(db, "sem_001", tasks)
    changed = [dict(task) for task in tasks]
    changed[0]["title"] = "改过的标题"
    store.import_tasks(db, "sem_001", changed)

    got = next(t for t in store.list_tasks(db, "sem_001") if t["id"] == "t_0000")

    assert got["title"] == "改过的标题"
    assert store.counts(db)["total"] == 3
    all_tasks = store.list_tasks(db, "sem_001")
    assert len(all_tasks) == len(changed)
    assert {task["id"]: task for task in all_tasks} == {
        task["id"]: {"priority": "medium", "completed_at": None, **task}
        for task in changed
    }


def test_future_schema_is_refused(sandbox) -> None:
    """更高版本 → 拒绝打开（不猜结构，也不静默降级写入）。"""
    path = sandbox / "future.db"
    with closing(sqlite3.connect(path)) as connection:
        connection.execute(f"PRAGMA user_version={store.SCHEMA_VERSION + 5}")
    before = path.read_bytes()
    before_entries = {entry.relative_to(sandbox) for entry in sandbox.rglob("*")}

    with pytest.raises(RuntimeError, match="拒绝打开"):
        store.connect(path)
    assert path.read_bytes() == before
    assert {entry.relative_to(sandbox) for entry in sandbox.rglob("*")} == before_entries


def test_query_plan_uses_the_index(db) -> None:
    """常用查询必须走索引（手册 §3.3-2：检查查询计划）。"""
    plan = store.query_plan(
        db,
        "SELECT * FROM tasks WHERE semester_id = ? AND status = 'pending' "
        "ORDER BY due_date, task_id", ("sem_001",))

    text = " ".join(plan).lower()
    assert "idx_tasks_sem_status_due" in text or "using index" in text, plan


def test_online_backup_is_restorable(sandbox, db) -> None:
    """⭐ 在线备份（Backup API）→ 副本可独立打开且内容一致。"""
    store.import_tasks(db, "sem_001", _tasks(30))
    original = {
        task["id"]: task for task in store.list_tasks(db, "sem_001")
    }
    target = sandbox / "backup.db"

    store.backup_to(db, target)
    restored = store.connect(target)
    try:
        assert store.counts(restored)["total"] == 30
        assert len(store.list_tasks(restored, "sem_001")) == 30
        assert {
            task["id"]: task for task in store.list_tasks(restored, "sem_001")
        } == original
    finally:
        restored.close()


def test_transaction_rolls_back_on_failure(db, sandbox) -> None:
    """一个事务里中途失败 → 整体回滚（不留半截写入）。"""
    store.import_tasks(db, "sem_001", _tasks(3))
    before = store.list_tasks(db, "sem_001")
    reached_failure = False

    with pytest.raises(ValueError, match="^模拟中途失败$"), store.transaction(db) as tx:
        tx.execute("UPDATE tasks SET title = '脏写' WHERE task_id = 't_0000'")
        assert tx.in_transaction
        assert tx.execute(
            "SELECT title FROM tasks WHERE task_id = ?", ("t_0000",)
        ).fetchone()[0] == "脏写"
        reached_failure = True
        raise ValueError("模拟中途失败")

    assert reached_failure
    assert not db.in_transaction
    got = next(t for t in store.list_tasks(db, "sem_001") if t["id"] == "t_0000")
    assert got["title"] == "作业 0"
    assert store.list_tasks(db, "sem_001") == before
    with closing(store.connect(sandbox / "tasks.db")) as reopened:
        assert store.list_tasks(reopened, "sem_001") == before


def test_json_payload_is_preserved(db) -> None:
    """`tags` / `attachments` 是 JSON 列，读回来要还原成容器（不能变成字符串）。"""
    store.import_tasks(db, "sem_001", [
        {"id": "t_x", "title": "带附件", "tags": ["a", "b"],
         "attachments": [
             {"name": "x.pdf", "stored_name": "h-x.pdf"},
             {"name": "y.txt", "stored_name": "h-y.txt"},
         ],
         "due_date": "2026-05-01T00:00:00"}])

    task = store.list_tasks(db, "sem_001")[0]

    assert task["tags"] == ["a", "b"]
    assert task["attachments"][0]["stored_name"] == "h-x.pdf"
    assert task["attachments"] == [
        {"name": "x.pdf", "stored_name": "h-x.pdf"},
        {"name": "y.txt", "stored_name": "h-y.txt"},
    ]
    assert json.dumps(task, ensure_ascii=False)   # 可序列化回 JSON
    assert json.loads(json.dumps(task, ensure_ascii=False)) == task
