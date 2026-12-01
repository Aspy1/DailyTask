"""`services/attachments.py` 的单元测试（沙箱目录，绝不碰真实 `data/`）。

覆盖：文件名清洗 / 路径穿越 / 目录与符号链接拒绝 / sha256 去重 /
大小与数量上限 / 缺失文件（不抛异常）/ **先提交索引再删文件** / 孤儿报告。
"""

import errno
import hashlib
import json
import os
from datetime import datetime
from pathlib import Path

import pytest

from src.services import attachments as att


@pytest.fixture
def store(tmp_path) -> att.AttachmentStore:
    return att.AttachmentStore(tmp_path / "attachments")


def _write(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


# ── 文件名清洗 ──────────────────────────────────────────────

@pytest.mark.parametrize(("raw", "expected"), [
    (r"..\..\evil.txt", "evil.txt"),
    ("../../notes.pdf", "notes.pdf"),
    ("/etc/passwd", "passwd"),
    (r"C:\Users\me\report.docx", "report.docx"),
    ("CON", "_CON"),
    ("con.txt", "_con.txt"),
    ("Com1.log", "_Com1.log"),
    ("report. . ", "report"),
    ("a. ", "a"),
    ("", "file"),
    ("..", "file"),
    (".", "file"),
])
def test_sanitize_filename(raw: str, expected: str) -> None:
    assert att.sanitize_filename(raw) == expected


def test_sanitize_filename_removes_illegal_and_control_chars() -> None:
    raw = 'a<b>:c|d?e*f"g\x00h\x1fi.txt'
    cleaned = att.sanitize_filename(raw)
    assert not set(cleaned) & set('<>:"/\\|?*')
    assert not any(ord(ch) < 32 for ch in cleaned)
    assert cleaned.endswith(".txt")
    assert cleaned == "a_b__c_d_e_f_g_h_i.txt"


def test_sanitize_filename_truncates_but_keeps_extension() -> None:
    raw = "x" * 400 + ".pdf"
    cleaned = att.sanitize_filename(raw)
    assert len(cleaned) <= att.MAX_NAME_LEN
    assert cleaned.endswith(".pdf")
    assert cleaned == "x" * (att.MAX_NAME_LEN - len(".pdf")) + ".pdf"


@pytest.mark.parametrize("character", ["x", "学", "🙂"])
@pytest.mark.parametrize(("offset", "kept_offset"), [(-1, -1), (0, 0), (1, 0)])
def test_sanitize_filename_preserves_stem_at_length_boundary(
    character: str, offset: int, kept_offset: int,
) -> None:
    stem_limit = att.MAX_NAME_LEN - len(".pdf")
    raw = character * (stem_limit + offset) + ".pdf"
    expected = character * (stem_limit + kept_offset) + ".pdf"
    assert att.sanitize_filename(raw) == expected


def test_task_key_is_path_safe() -> None:
    assert att.task_key("t_001") == "t_001"
    # `.` 也会被替换：目录名里不留任何点号，`..` 无从构造
    assert att.task_key("../../evil") == "______evil"
    assert "/" not in att.task_key("a/b")
    assert att.task_key("") == "unknown"
    assert att.task_key(r"..\..\evil") == "______evil"
    assert att.task_key(r"C:\Users\me\t_001") == "C__Users_me_t_001"
    assert att.task_key(r"\\server\share\t_001") == "__server_share_t_001"
    assert att.task_key(r"a\b") == "a_b"


# ── 新增 / 去重 / 限额 ──────────────────────────────────────

@pytest.mark.usefixtures("sandbox")
def test_add_copies_file_and_records_relative_metadata(store, tmp_path) -> None:
    src = _write(tmp_path / "inbox" / "作业说明.txt", b"hello")
    entry = store.add("t_001", src)

    assert entry["name"] == "作业说明.txt"
    assert entry["size"] == 5
    assert entry["sha256"] == att._sha256_of(src)
    assert entry["sha256"] == hashlib.sha256(b"hello").hexdigest()
    assert entry["added_at"]
    added_at = datetime.fromisoformat(entry["added_at"])
    assert added_at.isoformat(timespec="seconds") == entry["added_at"]
    # 元数据里**不能**出现绝对路径（数据目录搬家后仍可用）
    assert str(tmp_path) not in json.dumps(entry, ensure_ascii=False)
    assert Path(entry["stored_name"]).name == entry["stored_name"]
    copied = store.resolve("t_001", entry["stored_name"])
    assert copied is not None and copied.read_bytes() == b"hello"
    assert copied.is_relative_to((tmp_path / "attachments").resolve())


def test_add_deduplicates_same_content_within_task(store, tmp_path) -> None:
    first = store.add("t_001", _write(tmp_path / "a.txt", b"same"))
    second = store.add("t_001", _write(tmp_path / "b.txt", b"same"), [first])

    assert second["stored_name"] == first["stored_name"]
    files = list((tmp_path / "attachments" / "t_001").iterdir())
    assert files == [tmp_path / "attachments" / "t_001" / first["stored_name"]]


def test_add_same_name_different_content_is_not_deduplicated(store, sandbox) -> None:
    first = store.add("t_001", _write(sandbox / "first" / "a.txt", b"first"))
    second = store.add("t_001", _write(sandbox / "second" / "a.txt", b"second"), [first])

    assert first["name"] == second["name"] == "a.txt"
    assert first["sha256"] == hashlib.sha256(b"first").hexdigest()
    assert second["sha256"] == hashlib.sha256(b"second").hexdigest()
    assert first["stored_name"] != second["stored_name"]
    first_path = store.resolve("t_001", first["stored_name"])
    second_path = store.resolve("t_001", second["stored_name"])
    assert first_path is not None and first_path.read_bytes() == b"first"
    assert second_path is not None and second_path.read_bytes() == b"second"
    assert first_path != second_path
    folder = (sandbox / "attachments" / "t_001").resolve()
    assert first_path.parent == second_path.parent == folder
    assert {path.name for path in folder.iterdir()} == {first["stored_name"], second["stored_name"]}


@pytest.mark.usefixtures("sandbox")
def test_add_same_content_different_tasks_is_not_deduplicated(store, tmp_path) -> None:
    src = _write(tmp_path / "a.txt", b"same")
    first = store.add("t_001", src)
    second = store.add("t_002", src)
    assert (tmp_path / "attachments" / "t_002").is_dir()
    first_path = store.resolve("t_001", first["stored_name"])
    second_path = store.resolve("t_002", second["stored_name"])
    assert first_path is not None and first_path.read_bytes() == b"same"
    assert second_path is not None and second_path.read_bytes() == b"same"
    assert first_path.parent == (tmp_path / "attachments" / "t_001").resolve()
    assert second_path.parent == (tmp_path / "attachments" / "t_002").resolve()
    assert first_path != second_path


@pytest.mark.usefixtures("sandbox")
def test_add_rejects_file_over_size_limit(tmp_path) -> None:
    store = att.AttachmentStore(tmp_path / "attachments", max_bytes=4)
    root = tmp_path / "attachments"
    assert not root.exists()
    with pytest.raises(att.AttachmentTooLarge):
        store.add("t_001", _write(tmp_path / "big.bin", b"12345"))
    assert not root.exists()

    source = _write(tmp_path / "exact.bin", b"1234")
    entry = store.add("t_001", source)
    copied = root / "t_001" / entry["stored_name"]
    assert entry["size"] == 4
    assert copied.read_bytes() == b"1234"
    assert source.read_bytes() == b"1234"
    assert set(root.rglob("*")) == {copied.parent, copied}


@pytest.mark.usefixtures("sandbox")
def test_add_rejects_more_than_file_count_limit(tmp_path) -> None:
    store = att.AttachmentStore(tmp_path / "attachments", max_files=2)
    entries = []
    for i in range(2):
        entries.append(store.add("t_001", _write(tmp_path / f"f{i}.txt", bytes([i]))))
    folder = tmp_path / "attachments" / "t_001"
    expected = {entry["stored_name"]: bytes([i]) for i, entry in enumerate(entries)}
    assert len(expected) == 2
    assert {path.name: path.read_bytes() for path in folder.iterdir()} == expected
    with pytest.raises(att.AttachmentLimitReached):
        store.add("t_001", _write(tmp_path / "f2.txt", b"third"))
    assert len(list((tmp_path / "attachments" / "t_001").iterdir())) == 2
    assert {path.name: path.read_bytes() for path in folder.iterdir()} == expected
    assert set((tmp_path / "attachments").rglob("*")) == {folder, *(folder / name for name in expected)}


@pytest.mark.usefixtures("sandbox")
def test_add_rejects_directory_and_missing_source(store, tmp_path) -> None:
    (tmp_path / "folder").mkdir()
    _write(tmp_path / "folder" / "nested" / "keep.bin", b"directory sentinel")
    before = {
        path.relative_to(tmp_path): path.read_bytes() if path.is_file() else None
        for path in tmp_path.rglob("*")
    }
    with pytest.raises(att.AttachmentSourceRejected):
        store.add("t_001", tmp_path / "folder")
    assert {
        path.relative_to(tmp_path): path.read_bytes() if path.is_file() else None
        for path in tmp_path.rglob("*")
    } == before
    with pytest.raises(att.AttachmentSourceRejected):
        store.add("t_001", tmp_path / "nope.txt")
    assert {
        path.relative_to(tmp_path): path.read_bytes() if path.is_file() else None
        for path in tmp_path.rglob("*")
    } == before


def test_add_rejects_symlink_source(store, tmp_path) -> None:
    target = _write(tmp_path / "real.txt", b"x")
    link = tmp_path / "link.txt"
    assert tmp_path.is_dir()
    assert target.is_file()
    assert not link.exists()
    try:
        os.symlink(target, link)
    except NotImplementedError:
        pytest.skip("当前环境不允许创建符号链接")
    except OSError as exc:
        unavailable_errnos = {errno.EACCES, errno.EPERM, errno.ENOSYS}
        unavailable_errnos.update(
            value for value in (getattr(errno, "EOPNOTSUPP", None), getattr(errno, "ENOTSUP", None))
            if value is not None
        )
        if exc.errno in unavailable_errnos or getattr(exc, "winerror", None) in {5, 50, 1314}:
            pytest.skip("当前环境不允许创建符号链接")
        raise
    with pytest.raises(att.AttachmentSourceRejected):
        store.add("t_001", link)


# ── 缺失 / 越界 ────────────────────────────────────────────

def test_resolve_returns_none_for_missing_file_without_raising(store, tmp_path) -> None:
    entry = store.add("t_001", _write(tmp_path / "a.txt", b"x"))
    stored_path = tmp_path / "attachments" / "t_001" / entry["stored_name"]
    resolved = store.resolve("t_001", entry["stored_name"])
    assert resolved == stored_path
    assert resolved is not None
    assert resolved.read_bytes() == b"x"
    stored_path.unlink()
    assert store.resolve("t_001", entry["stored_name"]) is None


def test_resolve_rejects_names_that_escape_the_task_dir(store, sandbox) -> None:
    folder = sandbox / "attachments" / "t_001"
    allowed = _write(folder / "allowed.txt", b"valid attachment")
    assert store.resolve("t_001", allowed.name) == allowed
    for stored_name in ("../secrets.txt", r"..\..\secrets.txt", "sub/dir.txt"):
        sentinel = _write(folder / stored_name, b"existing sentinel")
        assert sentinel.is_file()

    assert store.resolve("t_001", "../secrets.txt") is None
    assert store.resolve("t_001", r"..\..\secrets.txt") is None
    assert store.resolve("t_001", "sub/dir.txt") is None
    assert store.resolve("t_001", "") is None


@pytest.mark.parametrize("stored_name", [
    "../escape.txt",
    r"..\escape.txt",
    "/escape.txt",
    r"C:\escape.txt",
    r"\\server\share\escape.txt",
    "sub/escape.txt",
    r"sub\escape.txt",
    "",
    ".",
    "..",
])
def test_private_target_guard_blocks_traversal(store, stored_name: str) -> None:
    with pytest.raises(att.AttachmentPathInvalid):
        store._target("t_001", stored_name)


def test_private_target_guard_accepts_plain_filename(store) -> None:
    target = store._target("t_001", "safe.txt")
    assert target == store.root / "t_001" / "safe.txt"
    assert target.resolve().is_relative_to(store.root.resolve())
    assert target.name == "safe.txt"


@pytest.mark.parametrize("escape_preexists", [False, True])
def test_task_id_cannot_escape_root(tmp_path, escape_preexists: bool) -> None:
    store = att.AttachmentStore(tmp_path / "case" / "attachments")
    escaped = tmp_path / "evil"
    assert not escaped.exists()
    if escape_preexists:
        sentinel = _write(escaped / "keep.bin", b"existing sentinel")
        assert sentinel.read_bytes() == b"existing sentinel"
    before = {
        path.relative_to(escaped): path.read_bytes() if path.is_file() else None
        for path in escaped.rglob("*")
    }
    source = _write(tmp_path / "a.txt", b"x")

    entry = store.add("../../evil", source)

    folder = store.root / "______evil"
    assert {path.name for path in folder.iterdir()} == {entry["stored_name"]}
    copied = folder / entry["stored_name"]
    assert copied.resolve().is_relative_to(store.root.resolve())
    assert copied.read_bytes() == source.read_bytes() == b"x"
    assert escaped.exists() == escape_preexists
    assert {
        path.relative_to(escaped): path.read_bytes() if path.is_file() else None
        for path in escaped.rglob("*")
    } == before


# ── 删除：先提交索引、再删文件 ─────────────────────────────

def test_remove_keeps_file_when_index_commit_fails(store, tmp_path) -> None:
    entry = store.add("t_001", _write(tmp_path / "a.txt", b"x"))
    calls: list[str] = []

    def commit() -> bool:
        calls.append("commit")
        return False

    assert store.remove("t_001", entry["stored_name"], commit=commit) is False
    assert calls == ["commit"]
    remaining = store.resolve("t_001", entry["stored_name"])
    assert remaining is not None
    assert remaining.read_bytes() == b"x"


def test_remove_deletes_file_only_after_index_commit(store, tmp_path) -> None:
    entry = store.add("t_001", _write(tmp_path / "a.txt", b"x"))
    calls: list[str] = []

    def commit() -> bool:
        # 提交时文件必须还在（否则就是"先删文件后写索引"）
        calls.append("commit")
        return store.resolve("t_001", entry["stored_name"]) is not None

    assert store.remove("t_001", entry["stored_name"], commit=commit) is True
    assert calls == ["commit"]
    assert store.resolve("t_001", entry["stored_name"]) is None


@pytest.mark.usefixtures("sandbox")
def test_remove_requires_commit_callback(store, tmp_path) -> None:
    entry = store.add("t_001", _write(tmp_path / "a.txt", b"x"))
    stored_path = tmp_path / "attachments" / "t_001" / entry["stored_name"]
    assert stored_path.read_bytes() == b"x"
    before = {
        path.relative_to(tmp_path): path.read_bytes() if path.is_file() else None
        for path in tmp_path.rglob("*")
    }
    with pytest.raises(TypeError, match=r"^remove\(\) 必须传 commit（索引先写、文件后删）$"):
        store.remove("t_001", entry["stored_name"])
    assert stored_path.read_bytes() == b"x"
    assert {
        path.relative_to(tmp_path): path.read_bytes() if path.is_file() else None
        for path in tmp_path.rglob("*")
    } == before


def test_orphan_report_is_read_only(store, tmp_path) -> None:
    entry = store.add("t_001", _write(tmp_path / "a.txt", b"x"))
    store.add("t_002", _write(tmp_path / "b.txt", b"y"))
    root = tmp_path / "attachments"
    # 已知任务目录里的多余文件 → 记进 files；未知目录整目录记进 task_dirs
    _write(root / "t_001" / "stray-in-known.txt", b"z")
    _write(root / "t_999" / "keep.bin", b"unknown task sentinel")
    (root / "t_999" / "empty").mkdir()
    before = {
        path.relative_to(root): path.read_bytes() if path.is_file() else None
        for path in root.rglob("*")
    }

    task = {"id": "t_001", "attachments": [entry]}
    report = store.orphan_report([task])
    assert report["task_dirs"] == ["t_002", "t_999"]
    assert report["files"] == ["t_001/stray-in-known.txt"]
    assert {
        path.relative_to(root): path.read_bytes() if path.is_file() else None
        for path in root.rglob("*")
    } == before


def test_remove_task_preserves_other_tasks(store, tmp_path) -> None:
    store.add("t_001", _write(tmp_path / "a.txt", b"x"))
    store.add("t_002", _write(tmp_path / "b.txt", b"y"))
    root = tmp_path / "attachments"
    _write(root / "t_001" / "stray-in-known.txt", b"z")
    _write(root / "t_999" / "keep.bin", b"unknown task sentinel")
    (root / "t_999" / "empty").mkdir()
    remaining = {
        path.relative_to(root): path.read_bytes() if path.is_file() else None
        for path in root.rglob("*")
        if path.relative_to(root).parts[0] != "t_001"
    }

    assert store.remove_task("t_001") == 2
    assert not (root / "t_001").exists()
    assert {
        path.relative_to(root): path.read_bytes() if path.is_file() else None
        for path in root.rglob("*")
    } == remaining

    assert store.remove_task("t_001") == 0
    assert not (root / "t_001").exists()
    assert {
        path.relative_to(root): path.read_bytes() if path.is_file() else None
        for path in root.rglob("*")
    } == remaining


def test_human_size() -> None:
    assert att.human_size(0) == "0 B"
    assert att.human_size(1023) == "1023 B"
    assert att.human_size(1024) == "1.0 KB"
    assert att.human_size(1600) == "1.6 KB"
    assert att.human_size(1024 * 1024 - 1) == "1024.0 KB"
    assert att.human_size(1024 * 1024) == "1.0 MB"
    assert att.human_size(1600 * 1024) == "1.6 MB"
    assert att.human_size(None) == "0 B"
