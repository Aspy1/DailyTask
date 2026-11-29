"""P1：模型载入的**损坏分类**与轮询探针（审计 2026-11-21）。

已复现（审计原文）：JSON 根为数组、版本为错误类型、或内容为非法 UTF-8 时，
模型**绕过**预期的损坏处理 —— `load()` 只捕获 `json.JSONDecodeError`，
上面三种会从别处炸开（`AttributeError` / `TypeError` / `UnicodeDecodeError`），
于是既没有留档，也没有"用默认值继续并留痕"，而是把异常抛给启动路径。

轮询也漏掉 mtime 只改变 50 毫秒的内容更新（`abs(mtime - last) > 0.1`，
float 精度 + 阈值双重损失）。

验收（审计原文）：统一分类缺失、不可读、编码错误、schema 不符和未来版本；
可恢复损坏保留现场，暂时不可读延迟重试；轮询用存在状态和 `st_mtime_ns` 做探针。
"""

import json
from pathlib import Path

import pytest

from src.models.base import READ_ATTEMPTS, DataCorrupted, Unreadable
from src.models.task import DEFAULT_TASKS, TaskModel


def _write(path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)


def _assert_recovered_defaults(model: TaskModel, target: Path, before: bytes) -> None:
    assert model.recovered_from is not None
    assert model.recovered_from != target
    assert model.recovered_from.parent == target.parent
    assert model.recovered_from.is_file()
    assert model.recovered_from.read_bytes() == before
    assert model.data == DEFAULT_TASKS
    assert model.tasks == DEFAULT_TASKS["tasks"]
    assert model.archived == DEFAULT_TASKS["archived"]
    assert type(model.version) is int
    assert model.version == DEFAULT_TASKS["_version"]
    assert model._write_blocked is False
    assert target.is_file()
    on_disk = json.loads(target.read_text(encoding="utf-8"))
    assert on_disk == DEFAULT_TASKS
    assert type(on_disk["_version"]) is int
    assert on_disk["_version"] == DEFAULT_TASKS["_version"]


# ── 载入：五种状态必须分开 ─────────────────────────────────

def test_missing_file_creates_defaults(tmp_path, sandbox) -> None:
    """缺失 → 建默认值（既有行为，不能被新分类改坏）。"""
    model = TaskModel(tmp_path / "tasks.json")

    assert model.tasks == []
    assert (tmp_path / "tasks.json").is_file()
    on_disk = json.loads((tmp_path / "tasks.json").read_text(encoding="utf-8"))
    assert on_disk == DEFAULT_TASKS
    assert type(on_disk["_version"]) is int
    assert on_disk["_version"] == DEFAULT_TASKS["_version"]
    assert model.data == DEFAULT_TASKS
    assert type(model.version) is int
    assert model.version == DEFAULT_TASKS["_version"]
    assert model.archived == []
    assert model.recovered_from is None
    assert model._write_blocked is False
    assert list(sandbox.glob("tasks.corrupt-*")) == []


def test_json_root_is_an_array_is_treated_as_corrupt(tmp_path, sandbox) -> None:
    """⭐ 根是数组：`self._data` 变成 list，后续 `.setdefault` 会 AttributeError。"""
    target = tmp_path / "tasks.json"
    _write(target, b'[{"id": "t_001"}]')
    before = target.read_bytes()

    model = TaskModel(target)

    assert model.tasks == [], "应当退回默认值"
    assert model.recovered_from is not None, "现场必须留档"
    assert not target.exists() or json.loads(target.read_text(encoding="utf-8")) == DEFAULT_TASKS
    _assert_recovered_defaults(model, sandbox / "tasks.json", before)


@pytest.mark.parametrize("payload", [
    b'"just a string"', b"null", b"true", b"false", b"0", b"-1", b"1.5",
])
def test_json_root_is_a_scalar_is_treated_as_corrupt(tmp_path, sandbox, payload: bytes) -> None:
    target = tmp_path / "tasks.json"
    _write(target, payload)
    before = target.read_bytes()

    model = TaskModel(target)

    assert model.recovered_from is not None
    _assert_recovered_defaults(model, sandbox / "tasks.json", before)


@pytest.mark.parametrize("version", ["2", True, False])
def test_wrong_typed_version_is_treated_as_corrupt(tmp_path, sandbox, version) -> None:
    """⭐ `_version` 是字符串时 `version > supported_version` 直接 TypeError。"""
    target = tmp_path / "tasks.json"
    _write(target, json.dumps({"_version": version, "tasks": [], "archived": []}).encode())
    before = target.read_bytes()

    model = TaskModel(target)

    assert model.recovered_from is not None
    assert isinstance(model.version, int)
    _assert_recovered_defaults(model, sandbox / "tasks.json", before)


@pytest.mark.parametrize("version", [[1], {}, None, 1.5, 2.0])
def test_non_integer_version_is_treated_as_corrupt(tmp_path, sandbox, version) -> None:
    target = tmp_path / "tasks.json"
    _write(target, json.dumps({"_version": version, "tasks": []}).encode())
    before = target.read_bytes()

    model = TaskModel(target)

    assert isinstance(model.version, int)
    _assert_recovered_defaults(model, sandbox / "tasks.json", before)


def test_invalid_utf8_is_treated_as_corrupt(tmp_path, sandbox) -> None:
    """⭐ 非法 UTF-8：原来在 `f.read()` 就抛 `UnicodeDecodeError`，没人接。"""
    target = tmp_path / "tasks.json"
    _write(target, b'{"_version": 2, "tasks": [], "archived": [], "x": "\xff\xfe"}')
    before = target.read_bytes()

    model = TaskModel(target)

    assert model.recovered_from is not None
    _assert_recovered_defaults(model, sandbox / "tasks.json", before)


@pytest.mark.parametrize(("payload", "reason"), [
    (b'{', "无法解析"),
    (b'{"_version": [1], "tasks": []}', "_version.*list"),
    (b'{"_version": 2, "tasks": [], "archived": [], "x": "\xff\xfe"}', "UTF-8"),
])
def test_corrupt_load_reports_reason_and_keeps_original_bytes(sandbox, payload: bytes, reason: str) -> None:
    target = sandbox / "tasks.json"
    model = TaskModel(target)
    _write(target, payload)

    with pytest.raises(DataCorrupted, match=reason) as failure:
        model.load()

    assert type(failure.value) is DataCorrupted
    assert not isinstance(failure.value, Unreadable)
    assert model.recovered_from is not None
    assert model.recovered_from != target
    assert model.recovered_from.parent == sandbox
    assert model.recovered_from.is_file()
    assert model.recovered_from.read_bytes() == payload
    assert not target.exists()


def test_future_version_only_warns_and_does_not_touch_the_file(tmp_path) -> None:
    """未来版本：**不算损坏**（可能是更新版应用写的）→ 只警告，不改动。"""
    target = tmp_path / "tasks.json"
    payload = {"_version": 99, "tasks": [{"id": "t_001", "title": "未来的"}], "archived": []}
    _write(target, json.dumps(payload).encode())
    before = target.read_bytes()

    model = TaskModel(target)

    assert model.recovered_from is None, "未来版本不是损坏"
    assert target.read_bytes() == before, "一个字节都不许改"
    assert model.save() is False, "也不许覆盖"


def test_schema_mismatch_is_reported_as_such(tmp_path) -> None:
    """顶层键类型不符（tasks 写成字符串）→ 也归到损坏，而不是中途崩。"""
    target = tmp_path / "tasks.json"
    _write(target, json.dumps({"_version": 2, "tasks": "不是数组"}).encode())

    model = TaskModel(target)

    assert model.recovered_from is not None


def test_quarantine_names_the_reason(tmp_path) -> None:
    """留档文件名要带**原因**，否则事后只能看到一堆 .corrupt-<时间戳>。"""
    target = tmp_path / "tasks.json"
    _write(target, b'[1, 2]')

    model = TaskModel(target)

    assert model.recovered_from is not None
    assert "corrupt" in model.recovered_from.name


def test_transiently_unreadable_is_retried_not_quarantined(tmp_path, monkeypatch) -> None:
    """⭐ 暂时不可读（占用 / 权限）**不能**留档：那是可恢复的，重试即可。"""
    target = tmp_path / "tasks.json"
    _write(target, json.dumps({"_version": 2, "tasks": [], "archived": []}).encode())
    calls = {"n": 0}
    real_read = type(target).read_text

    def flaky(self, *args: object, **kwargs: object) -> str:
        calls["n"] += 1
        if calls["n"] <= 2:
            raise PermissionError("被占用")
        return real_read(self, *args, **kwargs)

    monkeypatch.setattr(type(target), "read_text", flaky, raising=False)

    model = TaskModel(target)

    assert model.recovered_from is None, f"暂时不可读不该留档（{list(tmp_path.glob('*'))}）"
    assert calls["n"] >= 3, "应当重试"


def test_unreadable_forever_keeps_the_site_intact(tmp_path, monkeypatch, sandbox) -> None:
    """一直读不出来 → 用默认值继续，但**必须禁止写入**（不许毁现场）。"""
    target = tmp_path / "tasks.json"
    _write(target, json.dumps({"_version": 2, "tasks": [], "archived": []}).encode())
    before = target.read_bytes()

    unrelated = sandbox / "unrelated.txt"
    _write(unrelated, b"unrelated content")
    real_read = type(target).read_text
    calls: list[Path] = []

    def always_busy(self, *args: object, **kwargs: object) -> str:
        if self == target:
            calls.append(self)
            assert len(calls) <= READ_ATTEMPTS, "读取重试必须有界"
            raise PermissionError("一直被占用")
        return real_read(self, *args, **kwargs)

    monkeypatch.setattr(type(target), "read_text", always_busy, raising=False)

    assert unrelated.read_text(encoding="utf-8") == "unrelated content"
    model = TaskModel(target)

    assert calls == [target] * READ_ATTEMPTS
    assert model.recovered_from is None
    assert model._write_blocked is True, "读到坏现场前不许写"
    assert target.read_bytes() == before, "现场一个字节都不许动"
    assert model.data == DEFAULT_TASKS
    assert model.save() is False
    assert target.read_bytes() == before
    assert calls == [target] * READ_ATTEMPTS
    assert list(sandbox.glob("tasks.corrupt-*")) == []
    assert unrelated.read_text(encoding="utf-8") == "unrelated content"


def test_unreadable_classifies_apart_from_corrupt(sandbox, monkeypatch) -> None:
    """`Unreadable` 与 `DataCorrupted` 是**不同**结论：前者重试，后者留档。"""
    assert issubclass(Unreadable, RuntimeError)
    assert not issubclass(Unreadable, DataCorrupted)

    target = sandbox / "tasks.json"
    payload = {"_version": 2, "tasks": [], "archived": [], "marker": "keep"}
    _write(target, json.dumps(payload).encode("utf-8"))
    model = TaskModel(target)
    before = target.read_bytes()
    read_error = PermissionError("busy")
    real_read = type(target).read_text
    calls: list[Path] = []

    def busy(self, *args: object, **kwargs: object) -> str:
        if self == target:
            calls.append(self)
            assert len(calls) <= READ_ATTEMPTS
            raise read_error
        return real_read(self, *args, **kwargs)

    monkeypatch.setattr(type(target), "read_text", busy)

    with pytest.raises(Unreadable, match="busy") as failure:
        model.load()

    assert type(failure.value) is Unreadable
    assert failure.value.__cause__ is read_error
    assert calls == [target] * READ_ATTEMPTS
    assert model.data == payload
    assert model.recovered_from is None
    assert target.read_bytes() == before
    assert list(sandbox.glob("tasks.corrupt-*")) == []


@pytest.mark.parametrize(("payload", "reason"), [
    (b'[]', "顶层必须是 JSON 对象，收到 list"),
    (b'{}', None),
    (b'null', "顶层必须是 JSON 对象，收到 NoneType"),
    (b'{"_version": "x"}', "_version 必须是整数，收到 str"),
    (b'{"_version": 2, "tasks": 5}', "tasks 必须是 list，收到 int"),
])
def test_every_bad_shape_lands_in_the_same_bucket(sandbox, payload: bytes, reason: str | None) -> None:
    """四种坏形状走留档 + 默认值；空对象按合法旧数据载入。"""
    target = sandbox / "tasks.json"
    _write(target, payload)

    model = TaskModel(target)

    assert isinstance(model.data, dict)
    assert isinstance(model.version, int)
    if reason is None:
        assert model.data == {"_version": 1, "tasks": []}
        assert model.tasks == []
        assert model.archived == []
        assert type(model.version) is int
        assert model.version == 1
        assert model.recovered_from is None
        assert model._write_blocked is False
        assert target.read_bytes() == payload
        assert list(sandbox.glob("tasks.corrupt-*")) == []
        return

    _assert_recovered_defaults(model, target, payload)
    _write(target, payload)
    with pytest.raises(DataCorrupted, match=reason) as failure:
        model.load()
    assert type(failure.value) is DataCorrupted
    assert model.recovered_from is not None
    assert model.recovered_from.read_bytes() == payload
    assert not target.exists()
