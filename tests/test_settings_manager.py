# ruff: noqa: ANN202
"""settings.ini 的写入语义（ERRORS #044 的根治）。

旧实现每次 `save()` 都**整份写回内存副本** —— 运行中的应用每 60s 写一次
`last_reminder_check`，外部脚本改的 `AI.model` 几分钟后就被静默回滚。
现在只回写**改动过的键**，其余键以磁盘为准。
"""

import configparser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src import atomic_io
from src.services import settings_manager as settings_module
from src.services.settings_manager import DEFAULT_SETTINGS, SettingsManager

_THREAD_TIMEOUT_SECONDS = 10


def _read(path: Path) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(path, encoding="utf-8")
    return parser


def _spy_writes(settings: SettingsManager, monkeypatch) -> tuple[Mock, Mock]:
    atomic_write = Mock(wraps=settings._atomic_write)
    replace = Mock(wraps=atomic_io.os.replace)
    monkeypatch.setattr(settings, "_atomic_write", atomic_write)
    monkeypatch.setattr(atomic_io, "os", SimpleNamespace(
        fsync=atomic_io.os.fsync, replace=replace, fdopen=atomic_io.os.fdopen,
    ))
    return atomic_write, replace


def _assert_atomic_replace(replace: Mock, path: Path) -> None:
    """替换只调用一次，且临时文件是同目录下的独立隐藏文件。"""
    replace.assert_called_once()
    tmp, target = replace.call_args.args
    assert target == path
    assert tmp.parent == path.parent
    assert tmp.name.startswith(f".{path.name}.")
    assert tmp.name.endswith(".tmp")


def test_first_run_writes_defaults(sandbox) -> None:
    path = sandbox / "settings.ini"
    settings = SettingsManager(path)
    assert path.exists()
    parser = _read(path)
    assert parser.get("General", "language") == "zh-CN"
    assert parser.get("AI", "model") == "deepseek-chat"
    assert parser.getint("AI", "max_tokens") == 8192
    assert parser.getboolean("General", "reminder_enabled") is True
    assert parser.getboolean("Backup", "auto_backup_enabled") is True
    reopened = SettingsManager(path)
    assert set(parser.sections()) == set(DEFAULT_SETTINGS)
    for section, defaults in DEFAULT_SETTINGS.items():
        assert dict(parser.items(section)) == defaults
        for key, value in defaults.items():
            assert settings.get(section, key) == value
            assert reopened.get(section, key) == value
    assert settings.save() is False
    assert reopened.save() is False


def test_first_run_propagates_replace_failure(sandbox, monkeypatch) -> None:
    path = sandbox / "settings.ini"
    replace = Mock(side_effect=OSError("replace blocked"))
    with monkeypatch.context() as patch:
        patch.setattr(atomic_io, "os", SimpleNamespace(
            fsync=atomic_io.os.fsync, replace=replace, fdopen=atomic_io.os.fdopen,
        ))
        with pytest.raises(OSError, match="replace blocked"):
            SettingsManager(path)
    _assert_atomic_replace(replace, path)
    assert not path.exists()
    assert not list(sandbox.glob("*.tmp"))
    assert SettingsManager(path).get("AI", "model") == "deepseek-chat"
    assert _read(path).get("General", "language") == "zh-CN"


def test_save_preserves_external_changes(sandbox) -> None:
    """⭐ 只回写脏键：外部改的 AI.model 不能被运行中的应用回滚。"""
    path = sandbox / "settings.ini"
    settings = SettingsManager(path)

    # 外部脚本改了模型（模拟另一个进程）
    parser = _read(path)
    parser.set("AI", "model", "deepseek-v4.1-flash")
    with open(path, "w", encoding="utf-8") as f:
        parser.write(f)

    # 应用只改了 last_reminder_check 并保存
    settings.set("Email", "last_reminder_check", "2026-10-31T12:00:00")
    assert settings.save() is True

    parser = _read(path)
    assert parser.get("AI", "model") == "deepseek-v4.1-flash", "外部改动被回滚了"
    assert parser.get("Email", "last_reminder_check") == "2026-10-31T12:00:00"


def test_save_merges_external_changes_during_save(sandbox, monkeypatch) -> None:
    """外部写入与 save 调用交叠，在其重读磁盘之前完成。"""
    path = sandbox / "settings.ini"
    settings = SettingsManager(path)
    settings.set("AI", "model", "application-model")
    read_started, external_written = Event(), Event()
    read_disk = settings._read_disk_into

    def read_after_external_write(target):
        read_started.set()
        if not external_written.wait(_THREAD_TIMEOUT_SECONDS):
            raise TimeoutError("external writer did not finish")
        return read_disk(target)

    monkeypatch.setattr(settings, "_read_disk_into", read_after_external_write)
    with ThreadPoolExecutor(max_workers=1) as executor:
        saving = executor.submit(settings.save)
        try:
            assert read_started.wait(_THREAD_TIMEOUT_SECONDS)
            assert saving.running()
            parser = _read(path)
            parser.set("AI", "model", "external-model")
            parser.set("General", "theme", "dark")
            parser.add_section("External")
            parser.set("External", "marker", "preserved")
            with path.open("w", encoding="utf-8") as stream:
                parser.write(stream)
        finally:
            external_written.set()
        assert saving.result(timeout=_THREAD_TIMEOUT_SECONDS) is True

    parser = _read(path)
    assert parser.get("AI", "model") == "application-model"
    assert parser.get("General", "theme") == "dark"
    assert parser.get("External", "marker") == "preserved"
    reopened = SettingsManager(path)
    assert reopened.get("AI", "model") == "application-model"
    assert reopened.get("General", "theme") == "dark"
    assert reopened.get("External", "marker") == "preserved"
    assert reopened.save() is False


def test_no_dirty_keys_means_no_write(sandbox, monkeypatch) -> None:
    path = sandbox / "settings.ini"
    settings = SettingsManager(path)
    atomic_write, replace = _spy_writes(settings, monkeypatch)
    before = path.stat().st_mtime_ns
    assert settings.save() is False
    assert path.stat().st_mtime_ns == before
    atomic_write.assert_not_called()
    replace.assert_not_called()


def test_setting_same_value_does_not_dirty(sandbox, monkeypatch) -> None:
    path = sandbox / "settings.ini"
    settings = SettingsManager(path)
    atomic_write, replace = _spy_writes(settings, monkeypatch)
    before = path.stat().st_mtime_ns
    settings.set("General", "language", settings.get("General", "language"))
    settings.set("General", "reminder_check_interval_minutes", 1)
    assert settings.save() is False
    assert path.stat().st_mtime_ns == before
    atomic_write.assert_not_called()
    replace.assert_not_called()


def test_same_value_keeps_other_dirty_keys_and_new_keys(sandbox, monkeypatch) -> None:
    path = sandbox / "settings.ini"
    settings = SettingsManager(path)
    atomic_write, replace = _spy_writes(settings, monkeypatch)
    settings.set("AI", "model", "pending-model")
    settings.set("General", "reminder_check_interval_minutes", 1)
    settings.set("NewSection", "attempts", 3)
    settings.set("NewSection", "attempts", "3")
    assert settings.save() is True
    parser = _read(path)
    assert parser.get("AI", "model") == "pending-model"
    assert parser.get("General", "reminder_check_interval_minutes") == "1"
    assert parser.get("NewSection", "attempts") == "3"
    reopened = SettingsManager(path)
    assert reopened.get("AI", "model") == "pending-model"
    assert reopened.get_int("NewSection", "attempts") == 3
    atomic_write.assert_called_once()
    replace.assert_called_once()
    assert settings.save() is False
    atomic_write.assert_called_once()
    replace.assert_called_once()


def test_percent_in_password_roundtrip(tmp_path) -> None:
    """授权码里带 `%`，默认的 BasicInterpolation 会抛异常（旧实现会保存失败）。"""
    path = tmp_path / "settings.ini"
    settings = SettingsManager(path)
    settings.set("Email", "smtp_pass", "ab%cd%ef")
    assert settings.save() is True
    assert SettingsManager(path).get("Email", "smtp_pass") == "ab%cd%ef"


def test_atomic_write_leaves_no_tmp(sandbox) -> None:
    path = sandbox / "settings.ini"
    settings = SettingsManager(path)
    settings.set("AI", "model", "x")
    assert settings.save() is True
    assert _read(path).get("AI", "model") == "x"
    assert SettingsManager(path).get("AI", "model") == "x"
    assert not list(sandbox.glob("*.tmp"))


def test_replace_failure_preserves_file_and_can_retry(sandbox, monkeypatch) -> None:
    path = sandbox / "settings.ini"
    settings = SettingsManager(path)
    original = path.read_bytes()
    settings.set("AI", "model", "retry-model")
    replace = Mock(side_effect=OSError("replace blocked"))
    with monkeypatch.context() as patch:
        patch.setattr(atomic_io, "os", SimpleNamespace(
            fsync=atomic_io.os.fsync, replace=replace, fdopen=atomic_io.os.fdopen,
        ))
        with pytest.raises(OSError, match="replace blocked"):
            settings.save()
        _assert_atomic_replace(replace, path)
        assert path.read_bytes() == original
        assert _read(path).get("AI", "model") == "deepseek-chat"
        assert SettingsManager(path).get("AI", "model") == "deepseek-chat"
        assert settings.get("AI", "model") == "retry-model"
        assert not list(sandbox.glob("*.tmp"))
    assert settings.save() is True
    assert _read(path).get("AI", "model") == "retry-model"
    assert SettingsManager(path).get("AI", "model") == "retry-model"
    assert not list(sandbox.glob("*.tmp"))


def test_corrupt_file_is_quarantined_on_save(sandbox) -> None:
    path = sandbox / "settings.ini"
    path.write_text("[AI\nnot a config", encoding="utf-8")
    original = path.read_bytes()
    settings = SettingsManager(path)          # 读不出来 → 内存用默认值
    settings.set("AI", "model", "new-model")
    assert settings.save() is True

    backups = list(sandbox.glob("settings.corrupt-*.ini"))
    assert backups, "坏文件必须留档，不能直接覆盖（密钥现场）"
    assert len(backups) == 1
    assert backups[0].read_bytes() == original
    assert _read(path).get("AI", "model") == "new-model"
    assert SettingsManager(path).get("AI", "model") == "new-model"


def test_load_discards_unsaved_changes(tmp_path, monkeypatch) -> None:
    path = tmp_path / "settings.ini"
    settings = SettingsManager(path)
    settings.set("AI", "model", "persisted-model")
    assert settings.save() is True
    assert _read(path).get("AI", "model") == "persisted-model"

    atomic_write, replace = _spy_writes(settings, monkeypatch)
    settings.set("AI", "model", "unsaved")
    assert settings.get("AI", "model") == "unsaved"
    settings.load()
    assert settings.get("AI", "model") == "persisted-model"

    # load 必须清脏；否则后续 save 会把外部的新值覆盖成旧内存值。
    parser = _read(path)
    assert parser.get("AI", "model") == "persisted-model"
    parser.set("AI", "model", "external-after-load")
    with path.open("w", encoding="utf-8") as stream:
        parser.write(stream)
    before = path.read_bytes()
    assert settings.save() is False
    assert path.read_bytes() == before
    atomic_write.assert_not_called()
    replace.assert_not_called()

    # 真正保存另一个键时，也不能让被丢弃的修改复活。
    settings.set("General", "theme", "dark")
    assert settings.save() is True
    parser = _read(path)
    assert parser.get("AI", "model") == "external-after-load"
    assert parser.get("General", "theme") == "dark"
    reopened = SettingsManager(path)
    assert reopened.get("AI", "model") == "external-after-load"
    assert reopened.get("General", "theme") == "dark"
    assert reopened.save() is False
    atomic_write.assert_called_once()
    replace.assert_called_once()


def test_partial_parse_is_not_published(sandbox, caplog) -> None:
    """坏 INI 中途失败：已解析出的半份配置不能进内存，日志不能带密钥原行。"""
    path = sandbox / "settings.ini"
    path.write_text("[General]\ntheme = dark\n[AI\napi_key = sk-secret\n",
                    encoding="utf-8")

    settings = SettingsManager(path)

    assert settings.get("General", "theme") == "light", "半份配置被采纳了"
    assert "sk-secret" not in caplog.text


def test_quarantine_failure_refuses_overwrite(sandbox, monkeypatch) -> None:
    """留档失败时不许覆盖坏配置；脏键保留，等下一次重试。"""
    path = sandbox / "settings.ini"
    path.write_text("[AI\nbad", encoding="utf-8")
    settings = SettingsManager(path)
    settings.set("AI", "model", "new-model")

    def boom(*_args: object) -> None:
        raise OSError("copy blocked")

    monkeypatch.setattr(settings_module.shutil, "copyfileobj", boom)

    assert settings.save() is False
    assert path.read_text(encoding="utf-8") == "[AI\nbad"
    assert settings.get("AI", "model") == "new-model"
    assert not list(sandbox.glob("settings.corrupt-*.ini"))


def test_quarantine_keeps_each_corrupt_copy(sandbox, monkeypatch) -> None:
    """同一秒的两次损坏各留一份，后一份不覆盖前一份。"""
    from datetime import datetime as real_datetime

    class _FixedDateTime:
        @classmethod
        def now(cls):
            return real_datetime(2026, 12, 1, 12, 0, 0)

    monkeypatch.setattr(settings_module, "datetime", _FixedDateTime)
    path = sandbox / "settings.ini"
    path.write_text("bad-1", encoding="utf-8")
    settings = SettingsManager(path)

    first = settings._quarantine_corrupt()
    path.write_text("bad-2", encoding="utf-8")
    second = settings._quarantine_corrupt()

    assert first is not None and second is not None and first != second
    assert first.read_text(encoding="utf-8") == "bad-1"
    assert second.read_text(encoding="utf-8") == "bad-2"


def test_load_keeps_memory_when_disk_unreadable(sandbox) -> None:
    """磁盘读不出来时 load() 不能把内存配置换成默认值。"""
    path = sandbox / "settings.ini"
    settings = SettingsManager(path)
    settings.set("AI", "model", "keep-me")
    assert settings.save() is True

    path.write_text("[AI\nbad", encoding="utf-8")
    settings.load()

    assert settings.get("AI", "model") == "keep-me"
