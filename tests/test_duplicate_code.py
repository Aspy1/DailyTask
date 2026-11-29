"""重复代码报告器：阈值、注释过滤、出现位置。"""

from scripts import check_duplicate_code as dup

BLOCK = "\n".join(f"value_{index} = 'abcdefghijklmnop'" for index in range(8)) + "\n"


def _write(path, text) -> object:
    path.write_text(text, encoding="utf-8")
    return path


def test_identical_block_in_two_files_is_one_clone(tmp_path) -> None:
    a = _write(tmp_path / "a.py", "first = 1\n" + BLOCK)
    b = _write(tmp_path / "b.py", "second = 2\n" + BLOCK)
    clones = dup.scan_files([a, b], tmp_path)
    assert len(clones) == 1
    assert {occ.file for occ in clones[0].occurrences} == {"a.py", "b.py"}
    assert clones[0].lines >= 8


def test_comments_and_blank_lines_do_not_break_the_block(tmp_path) -> None:
    text = "# header\n\n" + "\n\n".join(f"value_{index} = 'abcdefghijklmnop'"
                                        for index in range(8)) + "\n"
    a = _write(tmp_path / "a.py", text)
    b = _write(tmp_path / "b.py", text)
    clones = dup.scan_files([a, b], tmp_path)
    assert len(clones) == 1


def test_short_block_is_ignored(tmp_path) -> None:
    short = "\n".join(f"x_{index} = 1" for index in range(8)) + "\n"
    a = _write(tmp_path / "a.py", short)
    b = _write(tmp_path / "b.py", short)
    assert dup.scan_files([a, b], tmp_path) == []


def test_render_lists_groups(tmp_path) -> None:
    a = _write(tmp_path / "a.py", BLOCK)
    b = _write(tmp_path / "b.py", BLOCK)
    clones = dup.scan_files([a, b], tmp_path)
    text = dup.render(clones, [a, b])
    assert "D001" in text and "a.py" in text and "b.py" in text


def test_iter_files_and_input_hash(tmp_path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    a = _write(src / "a.py", BLOCK)
    b = _write(src / "b.py", BLOCK)
    files = dup.iter_files(tmp_path)
    assert files == [a, b]
    assert dup.input_hash([a]) == dup.input_hash([a])


def test_cli_writes_json_report(tmp_path) -> None:
    import json

    src = tmp_path / "src"
    src.mkdir()
    _write(src / "a.py", BLOCK)
    _write(src / "b.py", BLOCK)
    out = tmp_path / "dup.json"
    assert dup.main(["--root", str(tmp_path), "--json", str(out)]) == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["files"] == 2
    assert len(payload["groups"]) == 1


def test_baseline_roundtrip_and_new_group(tmp_path) -> None:
    a = _write(tmp_path / "a.py", BLOCK)
    b = _write(tmp_path / "b.py", BLOCK)
    clones = dup.scan_files([a, b], tmp_path)
    path = tmp_path / "baseline.json"
    dup.write_baseline(path, clones)
    assert dup.load_baseline(path) == {dup.clone_identity(clone) for clone in clones}
    other = "\n".join(f"other_{index} = 'qrstuvwxyzabcdef'" for index in range(8)) + "\n"
    c = _write(tmp_path / "c.py", other)
    d = _write(tmp_path / "d.py", other)
    current = dup.scan_files([a, b, c, d], tmp_path)
    assert len(current) == 2
    assert len({dup.clone_identity(clone) for clone in current} - dup.load_baseline(path)) == 1
