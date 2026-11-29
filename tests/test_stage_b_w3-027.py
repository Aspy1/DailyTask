# ruff: noqa: ANN201, ANN202
"""Wave-three token gate regressions; file writes use the sandbox fixture."""

import argparse
import contextlib
import io
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import MagicMock, call, patch

from scripts import check_ui_tokens as checker


def _scan(sources):
    files = []
    for name, source in sources.items():
        file = MagicMock(spec=Path)
        file.name = Path(name).name
        file.relative_to.return_value = Path(name)
        if isinstance(source, Exception):
            file.read_text.side_effect = source
        else:
            file.read_text.return_value = source
        files.append(file)
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        result = checker._scan_files(files, set(), {}, True)
    return result, output.getvalue()


def _counts(px=None, size_lit=None):
    return {"px": px or {}, "size_lit": size_lit or {}}


def test_existing_qss_custom_names_and_builtin_exemptions():
    for name in ("QCustom", "_CustomWidget", "CustomWidget"):
        findings = checker._find_qss_class_findings(name + " { padding: 0; }")
        assert [fragment for _, fragment, _ in findings] == [name]
    for name in ("QWidget", "QPushButton", "QPlainTextEdit", "QToolTip"):
        assert checker._find_qss_class_findings(name + " { }") == []
    assert checker._find_qss_class_findings("#customWidget { }") == []


def test_inline_comment_keeps_real_color_and_qfont():
    result, output = _scan({
        "src/widget.py": 'color = "#123456"; QFont("F", 12)  # rgba(1, 2, 3, 1)\n',
    })
    assert result[1] == {"COLOR": 1, "QFONT": 1}
    assert "widget.py:1:" in output
    assert "rgba(1, 2, 3, 1)" not in output


def test_docstring_semicolon_keeps_following_code():
    result, _ = _scan({"src/widget.py": '\"\"\"#abcdef\"\"\"; QFont("F", 12)\n'})
    assert result[1] == {"QFONT": 1}
    assert checker.mask_doc_lines(['"doc"; QFont("F", 12)']) == [False]


def test_non_docstring_expression_is_not_exempt():
    result, _ = _scan({"src/widget.py": 'pass\n"#123456"\n'})
    assert result[1] == {"COLOR": 1}


def test_nested_docstrings_comments_and_unicode_columns():
    source = ('"""module #abcdef\nmore rgba(1, 2, 3, 1)\n"""\n'
              'class Card:\n    """class #abcdef"""\n'
              '    def build(self):\n'
              '        """说明 #abcdef"""; color = "#123456"  # #fedcba\n')
    result, output = _scan({"src/widget.py": source})
    assert result[1] == {"COLOR": 1}
    assert "widget.py:7:" in output


def test_doc_mask_preserves_existing_incomplete_source_contract():
    lines = ['"""example #abcdef"""', '    # #123456', '    color = "#fedcba"']
    assert checker.mask_doc_lines(lines) == [True, True, False]


def test_qss_fstring_body_is_scanned():
    source = 'style = f"""QWidget {{\n color: #123456;\n}}"""  # note\n'
    result, _ = _scan({"src/widget.py": source})
    assert result[1] == {"COLOR": 1}


def test_scan_paths_use_posix_keys():
    result, output = _scan({"src/panels/widget.py": 'color = "#123456"\n'})
    assert result[2] == {"src/panels/widget.py": 1}
    assert result[3] == {"COLOR": {"src/panels/widget.py": 1}}
    assert "src/panels/widget.py:1:" in output


def test_legacy_windows_baseline_keys_match_posix_counts():
    baseline = _counts({"src\\panels\\widget.py": 2})
    assert checker._over_baseline({"PX": {"src/panels/widget.py": 2}}, baseline) == []
    over = checker._over_baseline({"PX": {"src/panels/widget.py": 3}}, baseline)
    assert len(over) == 1


def test_windows_counts_match_posix_baseline_keys():
    baseline = _counts({"src/panels/widget.py": 2})
    assert checker._over_baseline({"PX": {"src\\panels\\widget.py": 2}}, baseline) == []


def test_colliding_path_aliases_do_not_expand_allowance():
    baseline = _counts({"src\\widget.py": 5, "src/widget.py": 1})
    assert checker._over_baseline({"PX": {"src/widget.py": 2}}, baseline)


def test_atomic_publish_and_stable_serialization(sandbox):
    target = sandbox / "baseline.json"
    with patch.object(checker, "_baseline_path", return_value=target):
        checker._write_px_baseline(_counts({"src/z.py": 2, "src/a.py": 1}))
        first = target.read_bytes()
        checker._write_px_baseline(_counts({"src/a.py": 1, "src/z.py": 2}))
    assert target.read_bytes() == first
    assert json.loads(first)["px"] == {"src/a.py": 1, "src/z.py": 2}
    assert list(sandbox.iterdir()) == [target]


def test_failed_atomic_replace_preserves_old_baseline(sandbox):
    target = sandbox / "baseline.json"
    target.write_text("previous baseline", encoding="utf-8")
    with (patch.object(checker, "_baseline_path", return_value=target),
          patch.object(checker.os, "replace", side_effect=OSError("publish denied")),
          TestCase().assertRaises(OSError)):
        checker._write_px_baseline(_counts({"src/widget.py": 1}))
    assert target.read_text(encoding="utf-8") == "previous baseline"
    assert list(sandbox.iterdir()) == [target]


def test_failed_flush_preserves_old_baseline(sandbox):
    target = sandbox / "baseline.json"
    target.write_text("previous baseline", encoding="utf-8")
    with (patch.object(checker, "_baseline_path", return_value=target),
          patch.object(checker.os, "fsync", side_effect=OSError("disk failure")),
          TestCase().assertRaises(OSError)):
        checker._write_px_baseline(_counts())
    assert target.read_text(encoding="utf-8") == "previous baseline"
    assert list(sandbox.iterdir()) == [target]


def test_invalid_counts_never_replace_baseline(sandbox):
    target = sandbox / "baseline.json"
    target.write_text("previous baseline", encoding="utf-8")
    invalid = [[], {}, {**_counts(), "_note": "override"}, {"px": [], "size_lit": {}}]
    invalid += [_counts({"src/widget.py": value}) for value in (-1, True, 1.5, "2")]
    invalid += [_counts({key: 1}) for key in ("../outside.py", "/outside.py", "C:\\outside.py", "")]
    for counts in invalid:
        with (patch.object(checker, "_baseline_path", return_value=target),
              TestCase().assertRaises((TypeError, ValueError))):
            checker._write_px_baseline(counts)
        assert target.read_text(encoding="utf-8") == "previous baseline"
        assert list(sandbox.iterdir()) == [target]


def test_published_paths_are_canonical(sandbox):
    target = sandbox / "baseline.json"
    with patch.object(checker, "_baseline_path", return_value=target):
        checker._write_px_baseline(_counts({"src\\widget.py": 1}))
    assert json.loads(target.read_text(encoding="utf-8"))["px"] == {"src/widget.py": 1}


def test_same_basename_outside_token_definition_is_not_exempt():
    result, output = _scan({
        "design/tokens.json": '"#abcdef"',
        "other/tokens.json": 'color = "#123456"',
    })
    assert result[2] == {"other/tokens.json": 1}
    assert "other/tokens.json:1:" in output


def test_read_failures_are_reported_and_other_files_are_scanned():
    result, output = _scan({
        "src/unreadable.py": OSError("permission denied"),
        "src/bad_encoding.py": UnicodeError("invalid utf-8"),
        "src/valid.py": 'color = "#123456"',
    })
    assert result[1] == {"SCAN-ERROR": 2, "COLOR": 1}
    assert result[2] == {"src/unreadable.py": 1, "src/bad_encoding.py": 1, "src/valid.py": 1}
    assert "permission denied" in output and "invalid utf-8" in output
    assert "src/valid.py:1:" in output


def _run_main(sandbox, paths, *, write=False):
    args = argparse.Namespace(paths=paths, strict=False, check_px=False,
                              write_px_baseline=write)
    with (patch.object(checker, "ROOT", sandbox),
          patch.object(checker, "_parse_args", return_value=args),
          patch.object(checker, "load_tokens", return_value=(set(), {})),
          patch.object(checker, "_force_utf8_stdout"),
          contextlib.redirect_stdout(io.StringIO())):
        checker.main()


def _source_files(sandbox):
    source = sandbox / "src"
    source.mkdir()
    for name in ("a.py", "b.py"):
        (source / name).write_text("pass\n", encoding="utf-8")
    return source


def test_partial_rebuild_cannot_publish_baseline(sandbox):
    _source_files(sandbox)
    with patch.object(checker, "_write_px_baseline") as writer, TestCase().assertRaises(SystemExit):
        _run_main(sandbox, ["src/a.py"], write=True)
    assert not writer.called


def test_full_rebuild_can_publish_baseline(sandbox):
    _source_files(sandbox)
    with patch.object(checker, "_write_px_baseline") as writer:
        _run_main(sandbox, ["src"], write=True)
    assert writer.call_args_list == [call(_counts())]


def test_incomplete_scan_cannot_publish_baseline(sandbox):
    source = _source_files(sandbox)
    (source / "a.py").write_bytes(b"\xff")
    with patch.object(checker, "_write_px_baseline") as writer, TestCase().assertRaises(SystemExit):
        _run_main(sandbox, ["src"], write=True)
    assert not writer.called


def test_read_failure_exits_nonzero_without_strict(sandbox):
    source = _source_files(sandbox)
    (source / "a.py").write_bytes(b"\xff")
    with TestCase().assertRaises(SystemExit) as error:
        _run_main(sandbox, ["src"])
    assert error.exception.code != 0
