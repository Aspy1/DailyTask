import json

from scripts.hermes_plugin.documents import DocumentTools


def test_document_create_read_and_update(tmp_path) -> None:
    root = tmp_path / "documents"
    root.mkdir()
    tool = DocumentTools(root)

    def call(operation: str, **fields: str) -> dict:
        return json.loads(tool.call({"operation": operation, **fields}))

    created = call("write", path="notes.md", text="first", revision="new")
    assert created["ok"]
    original = call("read", path="notes.md")
    assert original["ok"]
    assert original["text"] == "first"
    assert original["revision"] == created["revision"]

    for path in ("z-last.md", "a-first.md"):
        assert call("write", path=path, text=path, revision="new")["ok"]
    listed = call("list")
    assert listed["ok"]
    assert listed["entries"] == ["a-first.md", "notes.md", "z-last.md"]

    assert not call("write", path="notes.md", text="stale", revision="new")["ok"]
    after_conflict = call("read", path="notes.md")
    assert after_conflict["ok"]
    assert after_conflict["text"] == "first"
    assert after_conflict["revision"] == original["revision"]

    updated = call("write", path="notes.md", text="second", revision=original["revision"])
    assert updated["ok"]
    assert updated["revision"] != original["revision"]
    current = call("read", path="notes.md")
    assert current["ok"]
    assert current["text"] == "second"
    assert current["revision"] == updated["revision"]

    assert not call("write", path="notes.md", text="stale", revision=original["revision"])["ok"]
    after_stale = call("read", path="notes.md")
    assert after_stale["ok"]
    assert after_stale["text"] == "second"
    assert after_stale["revision"] == current["revision"]


def test_files_outside_allowlist_are_not_accessible(tmp_path) -> None:
    root = tmp_path / "documents"
    root.mkdir()
    (root / "notes.md").write_text("allowed", encoding="utf-8")
    (root / "code.py").write_text("value = 1", encoding="utf-8")
    (tmp_path / "outside.txt").write_text("private", encoding="utf-8")
    tool = DocumentTools(root)

    allowed = json.loads(tool.call({"operation": "read", "path": "notes.md"}))
    assert allowed["ok"] is True
    assert allowed["text"] == "allowed"

    relative_error = "Use a relative path with forward slashes."
    outside_error = "Hidden files and paths outside the document directory are unavailable."
    cases = (
        ("code.py", "This document format is unavailable for the requested operation."),
        ("../outside.txt", outside_error),
        ("/outside.txt", outside_error),
        (str(tmp_path / "outside.txt"), relative_error if tmp_path.drive else outside_error),
        ("notes.md:stream", relative_error),
    )
    for path, expected_error in cases:
        result = json.loads(tool.call({"operation": "read", "path": path}))
        assert result == {"ok": False, "error": expected_error}, path


def test_copy_binary_document_preserves_bytes_and_existing_destination(tmp_path) -> None:
    payload = b"%PDF-synthetic"
    (tmp_path / "original.pdf").write_bytes(payload)
    tool = DocumentTools(tmp_path)
    request = {"operation": "copy", "source": "original.pdf", "path": "copy.pdf"}
    assert json.loads(tool.call(request))["ok"]
    assert (tmp_path / "copy.pdf").read_bytes() == payload

    existing_payload = b"%PDF-existing-destination"
    (tmp_path / "copy.pdf").write_bytes(existing_payload)
    assert not json.loads(tool.call(request))["ok"]
    assert (tmp_path / "copy.pdf").read_bytes() == existing_payload
    assert (tmp_path / "original.pdf").read_bytes() == payload
    assert set(tmp_path.rglob("*")) == {
        tmp_path / "original.pdf",
        tmp_path / "copy.pdf",
    }
