"""P0：semester_paths 的路径边界、留档唯一性与"读不出来不重建"。"""

from datetime import datetime as real_datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src import atomic_io
from src.models import semester_paths


@pytest.mark.parametrize("bad", ["..", "../x", "a/b", "a\\b", "C:x", "/abs", "."])
def test_invalid_semester_id_is_rejected(tmp_path, bad: str) -> None:
    with pytest.raises(ValueError):
        semester_paths.semester_dir(tmp_path, bad)


@pytest.mark.parametrize("bad", ["../tasks.json", "a/../tasks.json", "C:tasks.json", "C:/tmp/x", "", "a\\b.json"])
def test_resolve_rejects_escaping_names(tmp_path, bad: str) -> None:
    with pytest.raises(ValueError):
        semester_paths.resolve(tmp_path, bad)


def test_resolve_allows_nested_data_path(tmp_path) -> None:
    resolved = semester_paths.resolve(tmp_path, "private/memberships.json")
    assert resolved == tmp_path / "private" / "memberships.json"


def test_resolve_stays_inside_data_root(tmp_path) -> None:
    resolved = semester_paths.resolve(tmp_path, "habits.json")
    assert resolved == tmp_path / "habits.json"


def test_quarantine_keeps_each_corrupt_copy(tmp_path, monkeypatch) -> None:
    class _FixedDateTime:
        @classmethod
        def now(cls):
            return real_datetime(2026, 12, 1, 12, 0, 0)

    monkeypatch.setattr(semester_paths, "datetime", _FixedDateTime)
    path = semester_paths.registry_path(tmp_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    path.write_text("bad-1", encoding="utf-8")
    first = semester_paths._quarantine(path)
    path.write_text("bad-2", encoding="utf-8")
    second = semester_paths._quarantine(path)

    assert first is not None and second is not None and first != second
    assert first.read_text(encoding="utf-8") == "bad-1"
    assert second.read_text(encoding="utf-8") == "bad-2"
    assert not path.exists()


def test_ensure_current_refuses_to_rebuild_unreadable_registry(tmp_path) -> None:
    """注册表存在但读不出来 → 抛错并保留原件，不能当空注册表重建。"""
    path = semester_paths.registry_path(tmp_path)
    path.mkdir(parents=True)                      # 目录：read_text 必失败

    with pytest.raises(semester_paths.RegistryUnreadable):
        semester_paths.ensure_current(tmp_path)

    assert path.is_dir(), "读不出来时不能覆盖原注册表"


def test_atomic_write_uses_unique_temp_names(tmp_path, monkeypatch) -> None:
    target = tmp_path / "semesters.json"
    replace = Mock(wraps=atomic_io.os.replace)
    monkeypatch.setattr(atomic_io, "os", SimpleNamespace(
        fsync=atomic_io.os.fsync, replace=replace, fdopen=atomic_io.os.fdopen,
    ))

    semester_paths._atomic_write_text(target, "{}\n")
    semester_paths._atomic_write_text(target, '{"a": 1}\n')

    temps = [call.args[0] for call in replace.call_args_list]
    assert len(temps) == 2
    assert temps[0] != temps[1], "两次写入复用了同一个临时文件"
    assert all(t.name.startswith(".semesters.json.") for t in temps)
    assert target.read_text(encoding="utf-8") == '{"a": 1}\n'
    assert not list(tmp_path.glob("*.tmp"))
