"""P1：附件存储的容量边界、保留名与部分删除。"""

from pathlib import Path

import pytest

from src.services import attachments
from src.services.attachments import AttachmentStore


def _store(tmp_path) -> AttachmentStore:
    return AttachmentStore(tmp_path / "attachments")


def _source(tmp_path, name: str = "note.txt") -> Path:
    path = tmp_path / name
    path.write_text("hello", encoding="utf-8")
    return path


def test_store_rejects_non_positive_limits(tmp_path) -> None:
    for limit in (0, -1, True, 1.5, "10"):
        with pytest.raises(ValueError):
            AttachmentStore(tmp_path / "a", max_bytes=limit)
        with pytest.raises(ValueError):
            AttachmentStore(tmp_path / "a", max_files=limit)


def test_reserved_name_with_multiple_dots_is_escaped() -> None:
    assert attachments.sanitize_filename("CON.foo.txt") == "_CON.foo.txt"
    assert attachments.sanitize_filename("com1.tar.gz").startswith("_com1")


def test_invalid_fallback_is_sanitized() -> None:
    assert attachments.sanitize_filename("..", fallback="../") == "file"
    assert attachments.sanitize_filename("", fallback="CON") == "_CON"


def test_long_filename_roundtrips_with_hash_prefix(tmp_path) -> None:
    store = _store(tmp_path)
    source = _source(tmp_path, "长" * 130 + ".txt")

    meta = store.add("t_001", source)

    assert len(meta["stored_name"]) <= attachments.MAX_NAME_LEN
    assert store.resolve("t_001", meta["stored_name"]) is not None


def test_duplicate_entry_without_stored_name_is_ignored(tmp_path) -> None:
    store = _store(tmp_path)
    source = _source(tmp_path)
    digest = attachments._sha256_of(source)

    meta = store.add("t_001", source, existing=[{"sha256": digest}])

    assert meta["stored_name"]
    assert (tmp_path / "attachments" / "t_001" / meta["stored_name"]).is_file()


def test_remove_task_reports_partial_progress(tmp_path, monkeypatch) -> None:
    store = _store(tmp_path)
    folder = store.task_dir("t_001")
    folder.mkdir(parents=True)
    for name in ("a.txt", "b.txt", "c.txt"):
        (folder / name).write_text("x", encoding="utf-8")

    real_rmtree = attachments.shutil.rmtree

    def partial(path, *args: object, **kwargs: object) -> None:
        (Path(path) / "a.txt").unlink()
        raise OSError("locked")

    monkeypatch.setattr(attachments.shutil, "rmtree", partial)

    assert store.remove_task("t_001") == 1
    assert (folder / "b.txt").exists()
    monkeypatch.setattr(attachments.shutil, "rmtree", real_rmtree)
