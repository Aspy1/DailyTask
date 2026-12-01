# ruff: noqa: ANN002, ANN003, I001, UP012
"""天气统计/缓存读写守卫（`services/weather_store.py`）。

**回归背景**（2026-10-16 全量验收发现的真崩溃）：
`weather_stats.json` 由 now / 7d 两个 worker 并发写，写入用的是非原子 `write_text`
→ 文件出现"尾部多一个 `}`"的损坏形态；而设置面板在**启动时**读它且没有保护
→ `JSONDecodeError` 让**应用启动即崩**。
"""

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.services import weather_store


_EXPECTED_REPLACE_DELAYS = (0.01, 0.03, 0.07)
_THREAD_TIMEOUT = 10.0
_CORRUPT_TAILS = ("}", '\n{"partial":', '\n{"ignored": true}', "\n并发写入残留")


@pytest.fixture
def frozen_weather_clock(monkeypatch: pytest.MonkeyPatch) -> datetime:
    class FrozenClock(datetime):
        @classmethod
        def now(cls, tz=None) -> datetime:
            return instant if tz is None else instant.astimezone(tz)

    instant = FrozenClock(2026, 1, 31, 23, 59, 59, 123456)
    monkeypatch.setattr(weather_store, "datetime", FrozenClock)
    # 设置面板在方法内导入 datetime，也必须使用同一月末时钟。
    monkeypatch.setattr("datetime.datetime", FrozenClock)
    return instant


def _corrupt_like_concurrent_write(
    path: Path, extra: str = "}", *, now: datetime,
) -> None:
    """构造真实遇到的损坏形态：完整 JSON 后面多出残留内容。

    必须传入与被测代码和断言相同的固定时间，避免跨日/月漂移。
    """
    day = now.strftime("%Y-%m-%d")
    month = now.strftime("%Y-%m")
    good = json.dumps({"daily": {day: {"now": 1, "7d": 0, "warning": 0, "total": 1}},
                       "monthly": {month: {"now": 1, "7d": 0, "warning": 0, "total": 1}}},
                      indent=2)
    path.write_text(good + extra, encoding="utf-8")


# ── 读：坏文件永不抛 ────────────────────────────────────────

def test_read_missing_file_returns_empty(tmp_path) -> None:
    path = tmp_path / "nope.json"
    assert not path.exists()

    assert weather_store.read_json_safe(path) == {}

    assert not path.exists()
    assert list(tmp_path.iterdir()) == []


def test_read_directory_returns_empty(sandbox) -> None:
    path = sandbox / "weather_stats.json"
    path.mkdir()

    assert weather_store.read_json_safe(path) == {}

    assert path.is_dir()
    assert list(path.iterdir()) == []
    assert list(sandbox.iterdir()) == [path]


@pytest.mark.parametrize(
    "error_type", [PermissionError, OSError], ids=["permission-denied", "io-error"],
)
def test_read_io_error_returns_empty_without_changing_file(
    sandbox, monkeypatch, error_type: type[OSError],
) -> None:
    path = sandbox / "weather_stats.json"
    original = b'{"preserve": true}\n'
    path.write_bytes(original)
    read_text = Path.read_text
    reads = []

    def fail_read(candidate: Path, *args, **kwargs) -> str:
        if candidate != path:
            return read_text(candidate, *args, **kwargs)
        reads.append(candidate)
        raise error_type("Injected weather cache read failure")

    with monkeypatch.context() as fault:
        fault.setattr(Path, "read_text", fail_read)
        assert weather_store.read_json_safe(path) == {}

    assert reads == [path]
    assert path.read_bytes() == original
    assert list(sandbox.iterdir()) == [path]


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param({"a": 1}, id="ascii"),
        pytest.param({"城市": "北京", "天气": "晴"}, id="utf8-chinese"),
    ],
)
def test_read_valid_file(sandbox, payload: dict) -> None:
    path = sandbox / "x.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    assert weather_store.read_json_safe(path) == payload


@pytest.mark.parametrize(
    "leading_whitespace", ["", " \t\r\n"], ids=["no-prefix", "json-whitespace"],
)
@pytest.mark.parametrize("extra", _CORRUPT_TAILS)
def test_read_salvages_file_with_trailing_garbage(
    tmp_path: Path, frozen_weather_clock: datetime, extra: str, leading_whitespace: str,
) -> None:
    """尾部损坏时完整保留首个对象，包括各类别计数和额外字段。"""
    path = tmp_path / "weather_stats.json"
    day = frozen_weather_clock.strftime("%Y-%m-%d")
    month = frozen_weather_clock.strftime("%Y-%m")
    expected = {
        "daily": {day: {"now": 2, "7d": 3, "warning": 5, "total": 10}},
        "monthly": {month: {"now": 11, "7d": 13, "warning": 17, "total": 41}},
        "last_request": {"time": frozen_weather_clock.isoformat(), "type": "warning"},
        "metadata": {"city": "北京", "enabled": True, "tags": ["manual", "恢复"]},
    }
    path.write_text(
        leading_whitespace + json.dumps(expected, ensure_ascii=False, indent=2) + extra,
        encoding="utf-8",
    )

    assert weather_store.read_json_safe(path) == expected


@pytest.mark.parametrize(
    "original",
    [
        pytest.param("这不是 JSON".encode("utf-8"), id="non-json-utf8"),
        pytest.param(b"", id="empty-file"),
        pytest.param(b" \t\r\n", id="whitespace-only"),
        pytest.param(b'{"daily": {"total": 1', id="truncated-object"),
        pytest.param(b'{"city": "Beij', id="truncated-string"),
    ],
)
def test_read_totally_broken_returns_empty(sandbox, original: bytes) -> None:
    path = sandbox / "x.json"
    path.write_bytes(original)

    assert weather_store.read_json_safe(path) == {}

    assert path.read_bytes() == original
    assert list(sandbox.iterdir()) == [path]


@pytest.mark.parametrize(
    "original",
    [
        pytest.param(b'\xff{"daily": {}}\n', id="invalid-utf8-byte"),
        pytest.param(b'{"city": "\xe5\x8c', id="truncated-utf8-character"),
    ],
)
def test_read_invalid_utf8_raises_without_changing_file(sandbox, original: bytes) -> None:
    """当前实现仅捕获 OSError，非法 UTF-8 明确抛出 UnicodeDecodeError。"""
    path = sandbox / "x.json"
    path.write_bytes(original)

    with pytest.raises(UnicodeDecodeError):
        weather_store.read_json_safe(path)

    assert path.read_bytes() == original
    assert list(sandbox.iterdir()) == [path]


@pytest.mark.parametrize(
    "original",
    [
        pytest.param("[1, 2, 3]", id="array"),
        pytest.param("null", id="null"),
        pytest.param('"not an object"', id="string"),
        pytest.param("true", id="boolean-true"),
        pytest.param("false", id="boolean-false"),
        pytest.param("42", id="integer"),
        pytest.param("3.14", id="float"),
    ],
)
def test_read_non_dict_returns_empty(sandbox, original: str) -> None:
    path = sandbox / "x.json"
    path.write_text(original, encoding="utf-8")

    assert weather_store.read_json_safe(path) == {}

    assert path.read_text(encoding="utf-8") == original
    assert list(sandbox.iterdir()) == [path]


# ── 写：原子 + 并发安全 ─────────────────────────────────────

@pytest.mark.parametrize("existing", [False, True], ids=["new-file", "replace-existing"])
def test_write_json_atomic_produces_valid_json(sandbox, monkeypatch, existing: bool) -> None:
    path = sandbox / "x.json"
    old_bytes = b'{"previous": "kept"}\n'
    if existing:
        path.write_bytes(old_bytes)
    replace = weather_store.os.replace
    observations = []

    def observe_replace(source: Path, target: Path) -> None:
        if Path(target) != path:
            replace(source, target)
            return
        assert Path(source) == path.with_name(path.name + ".tmp")
        assert json.loads(Path(source).read_text(encoding="utf-8")) == {"k": "值"}
        observations.append(path.read_bytes() if path.exists() else None)
        replace(source, target)
        assert json.loads(path.read_text(encoding="utf-8")) == {"k": "值"}

    monkeypatch.setattr(weather_store.os, "replace", observe_replace)
    weather_store.write_json_atomic(path, {"k": "值"})
    assert json.loads(path.read_text(encoding="utf-8")) == {"k": "值"}
    assert not list(sandbox.glob("*.tmp")), "不应残留 .tmp 文件"
    assert observations == [old_bytes if existing else None]


@pytest.mark.parametrize("failure_stage", ["write", "replace"])
def test_write_json_atomic_preserves_old_file_on_failure(sandbox, monkeypatch, failure_stage: str) -> None:
    path = sandbox / "x.json"
    old_bytes = b'{"previous": "kept"}\n'
    path.write_bytes(old_bytes)
    temporary = path.with_name(path.name + ".tmp")
    payload = {"next": "complete"}
    attempts = []
    delays = []
    write_text = Path.write_text
    replace = weather_store.os.replace

    def fail_write(candidate: Path, text: str, encoding: str | None = None) -> int:
        if candidate != temporary:
            return write_text(candidate, text, encoding=encoding)
        attempts.append(candidate)
        write_text(candidate, text[:3], encoding=encoding)
        assert path.read_bytes() == old_bytes
        raise OSError("Injected partial temporary write")

    def fail_replace(source: Path, target: Path) -> None:
        if Path(target) != path:
            replace(source, target)
            return
        attempts.append(Path(source))
        assert len(attempts) <= 4, "Replacement retries must be bounded"
        assert Path(source) == temporary
        assert json.loads(temporary.read_text(encoding="utf-8")) == payload
        assert path.read_bytes() == old_bytes
        raise PermissionError("Injected persistent replacement failure")

    monkeypatch.setattr(weather_store, "time", SimpleNamespace(sleep=delays.append))
    if failure_stage == "write":
        monkeypatch.setattr(Path, "write_text", fail_write)
    else:
        monkeypatch.setattr(weather_store.os, "replace", fail_replace)

    weather_store.write_json_atomic(path, payload)

    assert attempts == [temporary] * (1 if failure_stage == "write" else 4)
    assert delays == ([] if failure_stage == "write" else list(_EXPECTED_REPLACE_DELAYS))
    assert path.read_bytes() == old_bytes
    assert not list(sandbox.glob("*.tmp"))


def test_record_request_increments_and_creates(sandbox, frozen_weather_clock) -> None:
    path = sandbox / "weather_stats.json"
    weather_store.record_request(path, "now")
    weather_store.record_request(path, "7d")
    stats = json.loads(path.read_text(encoding="utf-8"))
    today = frozen_weather_clock.strftime("%Y-%m-%d")
    month = frozen_weather_clock.strftime("%Y-%m")
    assert stats["daily"][today]["now"] == 1
    assert stats["daily"][today]["7d"] == 1
    assert stats["daily"][today]["total"] == 2
    assert stats["last_request"]["type"] == "7d"
    counts = {"now": 1, "7d": 1, "warning": 0, "total": 2}
    assert stats == {
        "daily": {today: counts},
        "monthly": {month: counts},
        "last_request": {"time": frozen_weather_clock.isoformat(), "type": "7d"},
    }


@pytest.mark.parametrize("extra", _CORRUPT_TAILS)
def test_record_request_recovers_from_corrupted_file(sandbox, frozen_weather_clock, extra: str) -> None:
    path = sandbox / "weather_stats.json"
    _corrupt_like_concurrent_write(path, extra, now=frozen_weather_clock)
    weather_store.record_request(path, "now")
    stats = json.loads(path.read_text(encoding="utf-8"))     # 修复后可正常解析
    today = frozen_weather_clock.strftime("%Y-%m-%d")
    month = frozen_weather_clock.strftime("%Y-%m")
    assert stats["daily"][today]["now"] == 2                 # 旧数据 1 次 + 新增 1 次
    assert stats["monthly"][month]["total"] == 2             # 旧数据被救回并累加
    counts = {"now": 2, "7d": 0, "warning": 0, "total": 2}
    assert stats == {
        "daily": {today: counts},
        "monthly": {month: counts},
        "last_request": {"time": frozen_weather_clock.isoformat(), "type": "now"},
    }


@pytest.mark.parametrize("corrupt", [False, True], ids=["valid", "trailing-garbage"])
def test_record_request_preserves_existing_history(
    sandbox: Path, frozen_weather_clock: datetime, corrupt: bool,
) -> None:
    path = sandbox / "weather_stats.json"
    day = frozen_weather_clock.strftime("%Y-%m-%d")
    month = frozen_weather_clock.strftime("%Y-%m")
    history = {
        "daily": {
            day: {"now": 1, "7d": 2, "warning": 3, "total": 6},
            "2025-12-31": {"now": 4, "7d": 5, "warning": 6, "total": 15},
        },
        "monthly": {
            month: {"now": 4, "7d": 5, "warning": 6, "total": 15},
            "2025-12": {"now": 7, "7d": 8, "warning": 9, "total": 24},
        },
        "last_request": {"time": "2026-01-30T12:00:00", "type": "warning"},
        "metadata": {"preserve": True},
    }
    path.write_text(json.dumps(history) + ("}" if corrupt else ""), encoding="utf-8")
    expected = deepcopy(history)
    expected["daily"][day] = {"now": 2, "7d": 2, "warning": 3, "total": 7}
    expected["monthly"][month] = {"now": 5, "7d": 5, "warning": 6, "total": 16}
    expected["last_request"] = {"time": frozen_weather_clock.isoformat(), "type": "now"}

    weather_store.record_request(path, "now")

    assert json.loads(path.read_text(encoding="utf-8")) == expected


def test_concurrent_record_requests_keep_file_valid(sandbox, frozen_weather_clock) -> None:
    """并发写（真实场景：now / 7d 两个 worker）不能让文件损坏。"""
    path = sandbox / "weather_stats.json"
    kinds = ("now", "7d") * 15
    start = threading.Barrier(len(kinds) + 1, timeout=_THREAD_TIMEOUT)

    def record(kind: str) -> None:
        start.wait()
        weather_store.record_request(path, kind)

    with ThreadPoolExecutor(max_workers=len(kinds)) as pool:
        futures = [pool.submit(record, kind) for kind in kinds]
        start.wait()
        for future in futures:
            future.result(timeout=_THREAD_TIMEOUT)

    stats = json.loads(path.read_text(encoding="utf-8"))     # 不抛即为通过
    today = frozen_weather_clock.strftime("%Y-%m-%d")
    month = frozen_weather_clock.strftime("%Y-%m")
    assert stats["daily"][today]["total"] == 30
    assert not list(sandbox.glob("*.tmp"))
    counts = {"now": 15, "7d": 15, "warning": 0, "total": 30}
    assert stats["daily"] == {today: counts}
    assert stats["monthly"] == {month: counts}
    assert stats["last_request"]["time"] == frozen_weather_clock.isoformat()
    assert stats["last_request"]["type"] in {"now", "7d"}


def test_record_request_retries_transient_replace_error(sandbox, monkeypatch, frozen_weather_clock) -> None:
    path = sandbox / "weather_stats.json"
    weather_store.record_request(path, "now")
    old_bytes = path.read_bytes()
    temporary = path.with_name(path.name + ".tmp")
    today = frozen_weather_clock.strftime("%Y-%m-%d")
    month = frozen_weather_clock.strftime("%Y-%m")
    counts = {"now": 1, "7d": 1, "warning": 0, "total": 2}
    expected = {
        "daily": {today: counts},
        "monthly": {month: counts},
        "last_request": {"time": frozen_weather_clock.isoformat(), "type": "7d"},
    }
    replace = weather_store.os.replace
    attempts = []
    delays = []

    def temporarily_locked(source: Path, target: Path) -> None:
        if Path(target) != path:
            replace(source, target)
            return
        assert Path(source) == temporary
        assert json.loads(temporary.read_text(encoding="utf-8")) == expected
        assert path.read_bytes() == old_bytes
        attempts.append(target)
        assert len(attempts) <= 2, "Transient failure should require exactly one retry"
        if len(attempts) == 1:
            raise PermissionError("Temporary sharing violation")
        replace(source, target)

    monkeypatch.setattr(weather_store.os, "replace", temporarily_locked)
    monkeypatch.setattr(weather_store, "time", SimpleNamespace(sleep=delays.append))
    unrelated_source = sandbox / "unrelated.tmp"
    unrelated_target = sandbox / "unrelated.json"
    unrelated_source.write_text('{"unrelated": true}', encoding="utf-8")
    weather_store.os.replace(unrelated_source, unrelated_target)
    assert attempts == []
    assert delays == []
    assert not unrelated_source.exists()
    assert json.loads(unrelated_target.read_text(encoding="utf-8")) == {"unrelated": True}

    weather_store.record_request(path, "7d")
    assert attempts == [path, path]
    stats = json.loads(path.read_text(encoding="utf-8"))
    assert stats["daily"][today]["total"] == 2
    assert stats == expected
    assert delays == [_EXPECTED_REPLACE_DELAYS[0]]
    assert not list(sandbox.glob("*.tmp"))


def test_record_request_preserves_stats_when_replace_retries_exhausted(
    sandbox, monkeypatch, frozen_weather_clock,
) -> None:
    path = sandbox / "weather_stats.json"
    weather_store.record_request(path, "now")
    old_bytes = path.read_bytes()
    temporary = path.with_name(path.name + ".tmp")
    today = frozen_weather_clock.strftime("%Y-%m-%d")
    month = frozen_weather_clock.strftime("%Y-%m")
    counts = {"now": 1, "7d": 1, "warning": 0, "total": 2}
    expected = {
        "daily": {today: counts},
        "monthly": {month: counts},
        "last_request": {"time": frozen_weather_clock.isoformat(), "type": "7d"},
    }
    replace = weather_store.os.replace
    attempts = []
    delays = []

    def persistently_locked(source: Path, target: Path) -> None:
        if Path(target) != path:
            replace(source, target)
            return
        attempts.append(Path(source))
        assert len(attempts) <= 4, "Persistent replacement failure must stop after four attempts"
        assert Path(source) == temporary
        assert json.loads(temporary.read_text(encoding="utf-8")) == expected
        assert path.read_bytes() == old_bytes
        raise PermissionError("Injected persistent sharing violation")

    with monkeypatch.context() as fault:
        fault.setattr(weather_store.os, "replace", persistently_locked)
        fault.setattr(weather_store, "time", SimpleNamespace(sleep=delays.append))
        weather_store.record_request(path, "7d")

    assert attempts == [temporary] * 4
    assert delays == list(_EXPECTED_REPLACE_DELAYS)
    assert path.read_bytes() == old_bytes
    assert not list(sandbox.glob("*.tmp"))

    weather_store.record_request(path, "7d")

    assert json.loads(path.read_text(encoding="utf-8")) == expected
    assert not list(sandbox.glob("*.tmp"))


# ── 启动路径守卫：设置面板读到损坏文件不能崩 ────────────────

def test_settings_panel_survives_corrupted_stats(qapp, tmp_path, monkeypatch, frozen_weather_clock) -> None:
    """回归：损坏的 `weather_stats.json` 曾让应用**启动即崩**（设置面板构造时读它）。"""
    from src.services.data_manager import DataManager
    from src.services.settings_manager import SettingsManager
    from src.ui.panels.settings_panel import SettingsPanel

    data_dir = tmp_path / "data"
    data_dir.mkdir()
    _corrupt_like_concurrent_write(data_dir / "weather_stats.json", now=frozen_weather_clock)
    # 设置面板按 __file__ 上溯找 data/ —— 这里直接把它读的那个路径换掉
    monkeypatch.setattr("src.ui.panels.settings_panel.Path",
                        lambda *a: data_dir / "weather_stats.json" if a else Path())

    dm = DataManager(tmp_path)
    settings = SettingsManager(tmp_path / "settings.ini")
    settings.load()
    panel = SettingsPanel(settings, None, dm)
    assert panel._weather_stats_label.text()          # 有文案（哪怕是 0 次）


def test_settings_panel_recovers_nonzero_stats_from_injected_root(
    qapp, sandbox, monkeypatch, frozen_weather_clock,
) -> None:
    """正式数据根必须读到坏样本，并把恢复出的非零月计数显示出来。"""
    from src.i18n.loader import tr
    from src.services.data_manager import DataManager
    from src.services.settings_manager import SettingsManager
    from src.ui.panels.settings_panel import SettingsPanel

    path = sandbox / "weather_stats.json"
    sample_time = frozen_weather_clock
    _corrupt_like_concurrent_write(path, now=sample_time)
    with pytest.raises(json.JSONDecodeError):
        json.loads(path.read_text(encoding="utf-8"))

    dm = DataManager(sandbox)
    settings = SettingsManager(sandbox / "settings.ini")
    settings.load()
    month = sample_time.strftime("%Y-%m")
    reads = []
    read_json_safe = weather_store.read_json_safe

    def observe_read(candidate: Path) -> dict:
        assert candidate == path, "设置面板必须使用注入的数据根，不能读到其它目录"
        reads.append(candidate)
        stats = read_json_safe(candidate)
        assert stats["monthly"][month]["total"] == 1
        return stats

    monkeypatch.setattr(weather_store, "read_json_safe", observe_read)
    panel = SettingsPanel(settings, None, dm)
    expected = tr("panel.settings.label_weather_stats", count=1)
    assert reads
    assert panel._weather_stats_label.text() == expected
    assert expected != tr("panel.settings.label_weather_stats", count=0)

    read_count = len(reads)
    panel._update_weather_stats()
    assert len(reads) == read_count + 1
    assert panel._weather_stats_label.text() == expected
