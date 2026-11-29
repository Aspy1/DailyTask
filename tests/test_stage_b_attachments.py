# ruff: noqa: ANN202
# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""Regression cases for fix-013; all filesystem writes use sandbox."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from typing import Never

import pytest

from src.services import attachments as att


def _symlink(target: Path, link: Path, *, directory: bool = False) -> None:
    try:
        link.symlink_to(target, target_is_directory=directory)
    except (OSError, NotImplementedError):
        pytest.skip("Symbolic links are unavailable on this host")


@pytest.mark.parametrize("referenced", [False, True])
def test_orphan_report_does_not_traverse_external_task_link(sandbox, monkeypatch, referenced) -> None:
    store = att.AttachmentStore(sandbox / "attachments")
    store.root.mkdir()
    outside = sandbox / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_bytes(b"private")
    link = store.root / "linked"
    _symlink(outside, link, directory=True)
    original = Path.iterdir
    visited = []

    def tracked_iterdir(path):
        visited.append(path)
        return original(path)

    monkeypatch.setattr(Path, "iterdir", tracked_iterdir)
    tasks = [{"id": "linked", "attachments": []}] if referenced else []
    assert store.orphan_report(tasks) == {"task_dirs": [], "files": []}
    assert link not in visited


def test_orphan_report_excludes_external_file_link(sandbox) -> None:
    store = att.AttachmentStore(sandbox / "attachments")
    folder = store.task_dir("known")
    folder.mkdir(parents=True)
    outside = sandbox / "secret.txt"
    outside.write_bytes(b"private")
    _symlink(outside, folder / "external.txt")
    (folder / "local.txt").write_bytes(b"local")
    assert store.orphan_report([{"id": "known"}]) == {
        "task_dirs": [], "files": ["known/local.txt"],
    }


@pytest.mark.parametrize("operation", ["is_dir", "iterdir"])
def test_orphan_report_handles_unreadable_root(sandbox, monkeypatch, operation) -> None:
    store = att.AttachmentStore(sandbox / "attachments")
    store.root.mkdir()
    original = getattr(Path, operation)

    def denied(path):
        if path == store.root:
            raise PermissionError("root unavailable")
        return original(path)

    monkeypatch.setattr(Path, operation, denied)
    assert store.orphan_report([]) == {"task_dirs": [], "files": []}


@pytest.mark.parametrize("operation", ["iterdir", "is_file"])
def test_orphan_report_continues_after_unreadable_task(sandbox, monkeypatch, operation) -> None:
    store = att.AttachmentStore(sandbox / "attachments")
    for task in ("bad", "good"):
        folder = store.task_dir(task)
        folder.mkdir(parents=True)
        (folder / "stray.txt").write_bytes(b"local")
    denied_path = store.task_dir("bad")
    if operation == "is_file":
        denied_path /= "stray.txt"
    original = getattr(Path, operation)

    def denied(path):
        if path == denied_path:
            raise PermissionError("task unavailable")
        return original(path)

    monkeypatch.setattr(Path, operation, denied)
    assert store.orphan_report([{"id": "bad"}, {"id": "good"}]) == {
        "task_dirs": [], "files": ["good/stray.txt"],
    }


def test_part_attachment_counts_toward_limit_without_existing(sandbox) -> None:
    store = att.AttachmentStore(sandbox / "attachments", max_files=1)
    source = sandbox / "legitimate.part"
    source.write_bytes(b"first")
    entry = store.add("task", source)
    assert entry["stored_name"].endswith(".part")
    assert store._file_count("task") == 1
    another = sandbox / "another.txt"
    another.write_bytes(b"second")
    with pytest.raises(att.AttachmentLimitReached):
        store.add("task", another)


def test_file_count_excludes_only_strict_staging_names(sandbox) -> None:
    store = att.AttachmentStore(sandbox / "attachments")
    folder = store.task_dir("task")
    folder.mkdir(parents=True)
    token = "a" * 32
    names = (
        f".attachment-{token}.part",
        "0123456789abcdef-legitimate.part",
        ".attachment-not-a-token.part",
        f".attachment-{token}.part.extra",
    )
    for name in names:
        (folder / name).write_bytes(b"content")
    assert store._file_count("task") == 3


def test_in_progress_copy_is_excluded_from_file_count(sandbox, monkeypatch) -> None:
    store = att.AttachmentStore(sandbox / "attachments")
    source = sandbox / "input.txt"
    source.write_bytes(b"complete")
    original = att.shutil.copyfile
    counts = []

    def inspect_copy(src, destination):
        result = original(src, destination)
        counts.append(store._file_count("task"))
        return result

    monkeypatch.setattr(att.shutil, "copyfile", inspect_copy)
    store.add("task", source)
    assert counts == [0]
    assert store._file_count("task") == 1


def test_concurrent_copies_to_same_target_have_independent_staging(sandbox, monkeypatch) -> None:
    store = att.AttachmentStore(sandbox / "attachments")
    source = sandbox / "input.txt"
    source.write_bytes(b"complete")
    target = store.task_dir("task") / "stored.txt"
    barrier = Barrier(2)
    original = att.shutil.copyfile
    destinations = []

    def synchronized_copy(src, destination):
        result = original(src, destination)
        destinations.append(Path(destination))
        barrier.wait(timeout=5)
        return result

    monkeypatch.setattr(att.shutil, "copyfile", synchronized_copy)
    outcomes = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(store._copy_atomic, source, target) for _ in range(2)]
        for future in futures:
            try:
                future.result(timeout=10)
                outcomes.append("ok")
            except (PermissionError, att.AttachmentSourceRejected):
                # Windows 对同一目标并发 os.replace 可能返回 WinError 5；
                # 允许一个写者失败，但目标必须是完整内容且无临时残留。
                outcomes.append("busy")
    assert outcomes.count("ok") >= 1
    assert len(set(destinations)) == 2
    assert target.read_bytes() == b"complete"
    assert [p.name for p in target.parent.iterdir()] == [target.name]


def test_copy_and_cleanup_failure_preserves_original_cause(sandbox, monkeypatch) -> None:
    store = att.AttachmentStore(sandbox / "attachments")
    source = sandbox / "input.txt"
    source.write_bytes(b"complete")
    target = store.task_dir("task") / "stored.txt"
    copy_error = OSError("copy failed")

    def fail_copy(src, destination) -> Never:
        Path(destination).write_bytes(b"partial")
        raise copy_error

    def fail_cleanup(path, *, missing_ok=False) -> Never:
        raise PermissionError("cleanup failed")

    monkeypatch.setattr(att.shutil, "copyfile", fail_copy)
    monkeypatch.setattr(Path, "unlink", fail_cleanup)
    with pytest.raises(att.AttachmentSourceRejected) as caught:
        store._copy_atomic(source, target)
    assert caught.value.__cause__ is copy_error
    assert any("cleanup failed" in note for note in copy_error.__notes__)
    assert not target.exists()


def test_replace_failure_preserves_target_and_removes_staging(sandbox, monkeypatch) -> None:
    store = att.AttachmentStore(sandbox / "attachments")
    source = sandbox / "input.txt"
    source.write_bytes(b"new")
    target = store.task_dir("task") / "stored.txt"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"old")
    replace_error = PermissionError("replace failed")

    def fail_replace(src, destination) -> Never:
        raise replace_error

    monkeypatch.setattr(att.os, "replace", fail_replace)
    with pytest.raises(att.AttachmentSourceRejected) as caught:
        store._copy_atomic(source, target)
    assert caught.value.__cause__ is replace_error
    assert target.read_bytes() == b"old"
    assert list(target.parent.iterdir()) == [target]
