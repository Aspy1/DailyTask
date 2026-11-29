"""保存冲突检测（审查 2026-10-17 #1）。

此前"整份文档写回"没有任何版本校验：两个 Model 实例（或应用 + AI / CLI / skill）先后读
同一文件、各自改、先后保存 → 后写者**静默**覆盖前写者。

现在 `save()` 写前比对**磁盘内容指纹**，并且"读指纹 → 比较 → 写"整段持 `WRITE_LOCK`：

- 不用 mtime：应用自己保存也会动 mtime；
- 不用 `_rev` 号：那要求每个写入方都配合维护，而 `scripts/actions_core.py`、skill、
  手工编辑都会漏 → 冲突照样静默通过，而这三条正是真实的并发来源；
- 加锁不保证"都写成功"，但保证**至少有一个被拒绝并告知**（审查 #1 的复现）。
"""

import json
import threading
from copy import deepcopy
from datetime import date
from pathlib import Path

import pytest

from src.models.inventory import InventoryModel
from src.services.data_manager import DataManager

_SAVE_TIMEOUT = 10


def _names(path: Path) -> list[str]:
    return [it["name"] for it in json.loads(path.read_text(encoding="utf-8"))["items"]]


def _external_append(path: Path, name: str) -> None:
    """模拟 skill / CLI / 手工编辑直接改文件。"""
    data = json.loads(path.read_text(encoding="utf-8"))
    data["items"].append({"id": "i_ext", "name": name, "quantity": 1})
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _observe_write_lock(monkeypatch: pytest.MonkeyPatch) -> tuple[threading.Event, list[bool], threading.local]:
    """代理真实写锁，报告第二线程是否确实遇到已占用的锁。"""
    import src.models.base as base_module

    real_lock = base_module.WRITE_LOCK
    attempted = threading.Event()
    blocked: list[bool] = []
    owned = threading.local()

    class _ObservedLock:
        def __enter__(self) -> None:
            if threading.current_thread().name == "save-b":
                acquired = real_lock.acquire(blocking=False)
                blocked.append(not acquired)
                attempted.set()
                if not acquired:
                    real_lock.acquire()
            else:
                real_lock.acquire()
            owned.active = True

        def __exit__(self, *exc: object) -> None:
            owned.active = False
            real_lock.release()

    monkeypatch.setattr(base_module, "WRITE_LOCK", _ObservedLock())
    return attempted, blocked, owned


def _observe_save_io(
    monkeypatch: pytest.MonkeyPatch, first: InventoryModel, owned: threading.local,
) -> tuple[threading.Event, threading.Event, list[InventoryModel], list[InventoryModel]]:
    """暂停第一个真实读盘，并在读盘和原子写入入口核对锁归属。"""
    reached, release = threading.Event(), threading.Event()
    reads: list[InventoryModel] = []
    writes: list[InventoryModel] = []
    real_read = InventoryModel._read_disk_state
    real_write = InventoryModel.atomic_write

    def _read(model: InventoryModel) -> tuple[str, str | None]:
        assert getattr(owned, "active", False), "读取并比较指纹必须持有写锁"
        state = real_read(model)
        reads.append(model)
        if model is first:
            reached.set()
            assert release.wait(timeout=_SAVE_TIMEOUT), "未释放受控读盘窗口"
        return state

    def _write(model: InventoryModel) -> None:
        assert getattr(owned, "active", False), "原子写入结束前不能释放写锁"
        writes.append(model)
        real_write(model)

    monkeypatch.setattr(InventoryModel, "_read_disk_state", _read)
    monkeypatch.setattr(InventoryModel, "atomic_write", _write)
    return reached, release, reads, writes


def test_second_writer_is_rejected(qapp, tmp_path, sandbox) -> None:
    """A、B 各自持有内存副本，A 先存，B 再存必须被拒。"""
    path = tmp_path / "inventory.json"
    a = InventoryModel(path)
    b = InventoryModel(path)          # 各自读同一文件 → 各自一份副本

    a.add_item({"name": "A 加的"})
    assert a.save() is True

    b.add_item({"name": "B 加的"})
    pending_items = deepcopy(b.items)
    assert [item["name"] for item in pending_items] == ["B 加的"]
    conflicts: list = []
    b.on_conflict = conflicts.append

    assert b.save() is False, "B 的保存必须被拒绝（磁盘已被 A 改过）"
    assert _names(path) == ["A 加的"], "A 的数据不能被 B 覆盖"
    assert conflicts == [b]
    assert b.items == pending_items, "拒写后必须保留 B 的完整未保存修改"


def test_concurrent_saves_only_one_wins(qapp, tmp_path, sandbox) -> None:
    """审查 #1 的**并发**复现：两个写入者同时保存 → 恰好一个成功、另一个被拒。

    "读指纹 → 比较 → 写"若不互斥，两边都会通过检查、后写者静默覆盖（双方都报成功）。
    """
    path = tmp_path / "inventory.json"
    a = InventoryModel(path)
    b = InventoryModel(path)
    a.add_item({"name": "A 加的"})
    b.add_item({"name": "B 加的"})

    barrier = threading.Barrier(2)
    results: list[bool] = []
    outcomes: dict[InventoryModel, bool] = {}
    snapshots = {model: deepcopy(model.data) for model in (a, b)}

    def _save(model: InventoryModel) -> None:
        barrier.wait()                 # 尽量让两次保存同时发生
        result = model.save()
        results.append(result)
        outcomes[model] = result

    threads = [threading.Thread(target=_save, args=(m,)) for m in (a, b)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sorted(results) == [False, True], f"必须恰好一个成功，实际 {results}"
    assert _names(path) in (["A 加的"], ["B 加的"]), "磁盘上应是某个写入者的版本"
    assert len(outcomes) == 2
    winner = next(model for model, saved in outcomes.items() if saved)
    assert json.loads(path.read_text(encoding="utf-8")) == snapshots[winner]


def test_save_lock_covers_read_compare_and_write(qapp, sandbox, monkeypatch) -> None:
    """即使调度恰好串行，也必须观察到真实锁竞争及完整临界区。"""
    path = sandbox / "inventory.json"
    a, b = InventoryModel(path), InventoryModel(path)
    a.add_item({"name": "A 加的"})
    b.add_item({"name": "B 加的"})
    expected = deepcopy(a.data)
    attempted, blocked, owned = _observe_write_lock(monkeypatch)
    reached, release, reads, writes = _observe_save_io(monkeypatch, a, owned)
    results: dict[InventoryModel, bool] = {}
    errors: list[Exception] = []

    def _save(model: InventoryModel) -> None:
        try:
            results[model] = model.save()
        except Exception as exc:  # noqa: BLE001 - 主线程显式断言所有工作线程异常。
            errors.append(exc)

    threads = [
        threading.Thread(target=_save, args=(model,), name=name, daemon=True)
        for model, name in ((a, "save-a"), (b, "save-b"))
    ]
    threads[0].start()
    try:
        assert reached.wait(timeout=_SAVE_TIMEOUT), "第一个写入者未进入读盘窗口"
        threads[1].start()
        assert attempted.wait(timeout=_SAVE_TIMEOUT), "第二个写入者没有经过写锁"
        assert blocked == [True], "第二线程必须在第一线程完成写入前被锁挡住"
        assert reads == [a]
        assert writes == []
    finally:
        release.set()
        for thread in threads:
            if thread.ident is not None:
                thread.join(timeout=_SAVE_TIMEOUT)

    assert all(not thread.is_alive() for thread in threads), "保存线程必须全部结束"
    assert errors == [], f"保存线程异常：{errors}"
    assert results == {a: True, b: False}
    assert reads == [a, b]
    assert writes == [a]
    assert json.loads(path.read_text(encoding="utf-8")) == expected


def test_same_instance_can_save_repeatedly(qapp, tmp_path, sandbox) -> None:
    """不能误报：同一个实例"改一次存一次"必须都成功。"""
    model = InventoryModel(tmp_path / "inventory.json")
    for name in ("一", "二", "三"):
        model.add_item({"name": name})
        expected = deepcopy(model.data)
        assert model.save() is True
        assert json.loads(model.file_path.read_text(encoding="utf-8")) == expected
    assert _names(model.file_path) == ["一", "二", "三"]
    assert json.loads(model.file_path.read_text(encoding="utf-8"))["items"] == model.items


def test_reformatted_file_is_not_a_conflict(qapp, tmp_path, sandbox) -> None:
    """指纹与键序无关：只是被重新格式化（缩进/键序变了）不算改动。"""
    path = tmp_path / "inventory.json"
    model = InventoryModel(path)
    model.add_item({"name": "纸巾"})
    assert model.save() is True

    original_bytes = path.read_bytes()
    data = json.loads(path.read_text(encoding="utf-8"))
    reordered = dict(reversed(list(data.items())))
    reordered["items"] = [dict(reversed(list(item.items()))) for item in data["items"]]
    assert list(reordered) == list(reversed(data))
    assert list(reordered["items"][0]) == list(reversed(data["items"][0]))
    path.write_text(json.dumps(reordered, ensure_ascii=False, indent=4), encoding="utf-8")
    assert path.read_bytes() != original_bytes, "前提：格式及键序确实改变了文件字节"
    assert json.loads(path.read_text(encoding="utf-8")) == data, "前提：结构和数据未改变"

    model.add_item({"name": "抽纸"})
    expected = deepcopy(model.data)
    assert model.save() is True, "仅格式变化不该判成冲突"
    assert json.loads(path.read_text(encoding="utf-8")) == expected
    assert _names(path) == ["纸巾", "抽纸"]


def test_save_refuses_when_disk_became_corrupt(qapp, tmp_path, monkeypatch, sandbox) -> None:
    """载入时好好的、之后文件损坏 → save() **拒绝**，不能把现场覆盖掉（审查 #3）。"""
    path = tmp_path / "inventory.json"
    model = InventoryModel(path)
    model.add_item({"name": "纸巾"})
    assert model.save() is True

    path.write_text("{ 这不是 JSON", encoding="utf-8")      # 外部把文件写坏
    model.add_item({"name": "抽纸"})

    import src.models.base as base_module

    real_load = json.load
    decode_errors: list[json.JSONDecodeError] = []
    conflicts: list[InventoryModel] = []
    model.on_conflict = conflicts.append

    def _load(stream, *args: object, **kwargs: object) -> object:
        try:
            return real_load(stream, *args, **kwargs)
        except json.JSONDecodeError as exc:
            decode_errors.append(exc)
            raise

    monkeypatch.setattr(base_module.json, "load", _load)
    assert model.save() is False, "读不出来的文件不许覆盖"
    assert path.read_text(encoding="utf-8") == "{ 这不是 JSON", "现场必须原样保留"
    assert len(decode_errors) == 1, "必须真实经历 JSON 损坏解析路径"
    assert type(decode_errors[0]) is json.JSONDecodeError
    assert decode_errors[0].doc == "{ 这不是 JSON"
    assert conflicts == [model]


def test_quarantine_failure_blocks_writes(qapp, tmp_path, monkeypatch, sandbox) -> None:
    """留档失败 → **禁止写入**（现场还在原地，写替代文件等于毁掉它，审查 #3）。"""
    path = tmp_path / "inventory.json"
    path.write_text("{ 坏的", encoding="utf-8")

    import src.models.base as base_module

    real_os = base_module.os
    replacements: list[tuple[Path, Path]] = []

    class _BoomOs:
        """仅拦截 base 模块的 replace，其余 os 接口委托给真实模块。"""

        def __getattr__(self, name: str) -> object:
            return getattr(real_os, name)

        @staticmethod
        def replace(source: Path, destination: Path) -> None:
            replacements.append((source, destination))
            raise OSError("模拟：改名失败（文件被占用）")

    monkeypatch.setattr(base_module, "os", _BoomOs())

    model = InventoryModel(path)       # 构造时就会去读坏文件

    assert len(replacements) == 1, "必须确实尝试一次留档，不能由无关异常代替"
    source, destination = replacements[0]
    assert source == path
    assert destination.parent == path.parent
    assert destination.name.startswith("inventory.corrupt-")
    assert destination.suffix == path.suffix
    assert not destination.exists()
    assert model.recovered_from is None, "留档失败 → 没有留档路径"
    assert model._write_blocked is True, "必须禁止写入"
    assert model.save() is False
    assert path.read_text(encoding="utf-8") == "{ 坏的", "现场必须原样保留"
    assert replacements == [(source, destination)], "写入封锁后不得再次尝试替换文件"


def test_actions_core_refuses_stale_write(sandbox) -> None:
    """AI 那条路（`actions_core`）同样必须拒绝"用旧快照覆盖"（审查 #1）。"""
    from scripts import actions_core

    path = actions_core._path("inventory.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"_version": 1, "items": []}, ensure_ascii=False),
                    encoding="utf-8")

    data = actions_core.load("inventory.json")            # 记下读到的指纹
    _external_append(path, "外部加的")                     # 期间别人写了
    data["items"].append({"id": "i_ai", "name": "AI 加的", "quantity": 1})

    with pytest.raises(actions_core.ActionError):
        actions_core.save("inventory.json", data)

    assert _names(path) == ["外部加的"], "旧快照不许覆盖别人的改动"


def test_data_manager_writes_copy_and_emits_signal(qapp, tmp_path) -> None:
    """DataManager 层：冲突 → 我方版本留副本 + 发信号，磁盘上的外部改动保持原样。"""
    dm = DataManager(tmp_path)
    path = tmp_path / "inventory.json"
    dm.inventory.add_item({"name": "纸巾"})
    assert dm.inventory.save() is True

    _external_append(path, "外部加的")

    dm.inventory.add_item({"name": "我方加的"})
    conflicts: list[tuple[str, str]] = []
    dm.save_conflict.connect(lambda name, p: conflicts.append((name, p)))

    assert dm.inventory.save() is False

    assert _names(path) == ["纸巾", "外部加的"], "外部改动必须保留"
    assert conflicts and conflicts[0][0] == "inventory"
    copy = json.loads(Path(conflicts[0][1]).read_text(encoding="utf-8"))
    assert [it["name"] for it in copy["items"]] == ["纸巾", "我方加的"], "副本是我方版本"


def test_conflict_hook_survives_semester_switch(qapp, tmp_path) -> None:
    """切学期会重建 courses/tasks/exams → 回调必须重装，否则冲突又变回静默覆盖。"""
    dm = DataManager(tmp_path)
    dm.create_semester("测试学期", date(2026, 9, 21))
    for model, name in dm._models():
        assert model.on_conflict is not None, f"{name} 丢了冲突回调"


def test_actions_core_refuses_after_semester_switch(sandbox) -> None:
    """审查第三轮 #1：读 A 学期 → 切 B → 保存必须被拒。

    原来 `save()` 会**重新解析**当前学期，于是把 A 的快照写进 B；B 若还没有指纹记录
    更是直接跳过检查。
    """
    from scripts import actions_core
    from src.models import semester_paths

    a_path = actions_core._path("tasks.json")
    a_path.parent.mkdir(parents=True, exist_ok=True)
    a_path.write_text(json.dumps({"_version": 1, "tasks": [{"id": "t_001"}]}),
                      encoding="utf-8")
    data = actions_core.load("tasks.json")            # 读 A：记下 A 的路径 + 指纹

    registry = semester_paths.registry_path(actions_core.DATA)
    registry.parent.mkdir(parents=True, exist_ok=True)
    registry.write_text(json.dumps({
        "_version": 1, "current_semester": "sem_B",
        "semesters": [{"id": "sem_B", "name": "B 学期", "start_date": "2026-09-21"}],
    }, ensure_ascii=False), encoding="utf-8")
    assert actions_core._path("tasks.json") != a_path, "前提：解析结果确实换了学期"

    with pytest.raises(actions_core.ActionError):
        actions_core.save("tasks.json", data)

    assert "t_001" in a_path.read_text(encoding="utf-8"), "旧学期的文件不许被动"


def test_file_lock_blocks_another_process(sandbox) -> None:
    """审查第三轮 #2：锁必须**跨进程** —— 应用关掉后两个 CLI 同时写，一个要等另一个。

    进程内的 `RLock` 挡不住独立进程；这里真起一个子进程来验。
    """
    import subprocess
    import sys

    from scripts import actions_core
    from src.models.base import file_lock

    root = Path(__file__).resolve().parent.parent
    path = actions_core._path("inventory.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"_version": 1, "items": []}), encoding="utf-8")

    code = (
        f"import sys; sys.path.insert(0, r'{root!s}');"
        "from pathlib import Path;"
        "import scripts.actions_core as c;"
        f"c.DATA = Path(r'{actions_core.DATA!s}');"
        "d = c.load('inventory.json'); d['items'].append({'id': 'i_child'});"
        "c.save('inventory.json', d); print('CHILD-DONE')"
    )

    with file_lock(path):                     # 父进程先占住文件锁
        child = subprocess.Popen([sys.executable, "-c", code],
                                 stdout=subprocess.PIPE, text=True,
                                 encoding="utf-8", errors="replace")
        with pytest.raises(subprocess.TimeoutExpired):
            child.wait(timeout=0.6)       # 锁没跨进程生效时子进程会立刻结束
        assert child.poll() is None

    out, _err = child.communicate(timeout=20)
    assert "CHILD-DONE" in out, f"子进程没跑完：{out!r}"


def test_missing_file_then_semester_switch_is_rejected(sandbox) -> None:
    """审查第四轮 #1：A 学期**没有** tasks.json → 切到有任务的 B → 保存必须被拒。

    原来 `load()` 遇缺失文件直接 `return {}`、**不记基准** → 保存时跳过检查，覆盖 B。
    """
    from scripts import actions_core
    from src.models import semester_paths

    data = actions_core.load("tasks.json")            # A 学期：文件不存在
    assert data == {}

    b_dir = semester_paths.semester_dir(actions_core.DATA, "sem_B")
    b_dir.mkdir(parents=True, exist_ok=True)
    (b_dir / "tasks.json").write_text(
        json.dumps({"_version": 1, "tasks": [{"id": "t_b"}]}), encoding="utf-8")
    semester_paths.registry_path(actions_core.DATA).write_text(json.dumps({
        "_version": 1, "current_semester": "sem_B",
        "semesters": [{"id": "sem_B", "name": "B", "start_date": "2026-09-21"}],
    }, ensure_ascii=False), encoding="utf-8")

    data["tasks"] = [{"id": "t_new"}]
    with pytest.raises(actions_core.ActionError):
        actions_core.save("tasks.json", data)

    kept = json.loads((b_dir / "tasks.json").read_text(encoding="utf-8"))
    assert [t["id"] for t in kept["tasks"]] == ["t_b"], "B 的任务不许被覆盖"


def test_save_refuses_when_file_appears_after_missing_read(sandbox) -> None:
    """审查第四轮 #1（双进程首次创建）：读时文件不存在，别人先建了 → 必须拒绝。"""
    from scripts import actions_core

    data = actions_core.load("inventory.json")        # 不存在 → 记下"缺失"状态
    path = actions_core._path("inventory.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"_version": 1, "items": [{"id": "i_other"}]}),
                    encoding="utf-8")                 # 另一个进程先建了

    data["items"] = [{"id": "i_mine"}]
    with pytest.raises(actions_core.ActionError):
        actions_core.save("inventory.json", data)

    kept = json.loads(path.read_text(encoding="utf-8"))
    assert [it["id"] for it in kept["items"]] == ["i_other"], "别人的数据不许被覆盖"


def test_lock_acquisition_failure_keeps_original_error(qapp, tmp_path, monkeypatch) -> None:
    """审查第四轮 #2：**获取锁失败**时抛出的必须是原错误，不能被清理逻辑盖成 AttributeError。"""
    import src.models.base as base_module

    class _BoomMsvcrt:
        LK_LOCK, LK_UNLCK = 1, 2

        @staticmethod
        def locking(*args: object) -> None:
            raise OSError("模拟：拿不到锁")

    monkeypatch.setattr(base_module, "_msvcrt", _BoomMsvcrt)

    with pytest.raises(OSError, match="拿不到锁"), base_module.file_lock(tmp_path / "x.json"):
        pass


def test_lock_release_failure_does_not_mask(qapp, tmp_path, monkeypatch) -> None:
    """审查第四轮 #2：**释放锁失败**不许掩盖调用方真正的异常。"""
    import src.models.base as base_module

    class _ReleaseBoom:
        LK_LOCK, LK_UNLCK = 1, 2

        @staticmethod
        def locking(fd: int, mode: int, nbytes: int) -> None:
            if mode == _ReleaseBoom.LK_UNLCK:
                raise OSError("模拟：释放失败")

    monkeypatch.setattr(base_module, "_msvcrt", _ReleaseBoom)

    with pytest.raises(ValueError, match="业务错误"), base_module.file_lock(tmp_path / "x.json"):
        raise ValueError("业务错误")
