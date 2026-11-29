# ruff: noqa: ANN201
# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""Regression coverage for fix-033; execution requires the host environment."""

import json
from pathlib import Path
from typing import Never

import pytest

import scripts.check_quality as cq


@pytest.mark.parametrize("items", [[], ["first"], ["first", "second"]])
def test_report_items_counts_each_finding_once(items) -> None:
    report = cq.Report()
    cq.report_items(report, "CHECK", "clear", items)
    assert report.failures == [f"CHECK {item}" for item in items]
    assert report.outcome("CHECK") == (cq.VIOLATION if items else cq.STATE_OK)
    assert all(f"            {item}" in report.lines for item in items)


def test_baseline_write_and_strict_modes_are_exclusive(monkeypatch) -> None:
    monkeypatch.setattr(cq, "write_baseline", lambda: pytest.fail("must not write"))
    with pytest.raises(SystemExit) as error:
        cq.main(["--strict", "--write-baseline"])
    assert error.value.code == 2


@pytest.mark.parametrize("error_type", [cq.ToolUnavailable, OSError])
def test_baseline_cli_reports_failure(monkeypatch, capsys, error_type) -> None:
    def fail() -> Never:
        raise error_type("refresh failed")

    monkeypatch.setattr(cq, "write_baseline", fail)
    assert cq.main(["--write-baseline"]) == 1
    assert "refresh failed" in capsys.readouterr().err


def test_baseline_cli_reports_success(monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(cq, "write_baseline", lambda: calls.append("written"))
    assert cq.main(["--write-baseline"]) == 0
    assert calls == ["written"]


@pytest.mark.parametrize("check,tag", [
    ("check_log_embedded", "LOG-STRIP"),
    ("check_log_sole_statement", "LOG-ONLY"),
])
@pytest.mark.parametrize("failure", ["syntax", "missing", "encoding"])
def test_log_source_failures_are_unavailable(tmp_path, monkeypatch, check, tag, failure) -> None:
    source = tmp_path / "broken.py"
    if failure == "syntax":
        source.write_text("def broken(:\n", encoding="utf-8")
    elif failure == "encoding":
        source.write_bytes(b"\xff")
    monkeypatch.setattr(cq, "ROOT", tmp_path)
    monkeypatch.setattr(cq, "iter_py", lambda: iter([source]))
    report = cq.Report()
    cq._report_check(report, tag, lambda: cq.report_items(
        report, tag, "clear", getattr(cq, check)()))
    assert report.outcome(tag) == cq.UNAVAILABLE
    assert len(report.unavailable_items) == 1
    assert "broken.py" in report.unavailable_items[0]
    monkeypatch.setattr(cq, "evaluate", lambda: report)
    assert cq.main(["--strict"]) == 1


def test_i18n_same_file_replacement_obeys_count_contract(tmp_path, monkeypatch) -> None:
    source = tmp_path / "view.py"
    monkeypatch.setattr(cq, "ROOT", tmp_path)
    monkeypatch.setattr(cq, "_ui_py_files", lambda: iter([source]))
    source.write_text('title = "旧文案"\n', encoding="utf-8")
    baseline = cq.count_ui_chinese_literals_by_file()
    source.write_text('title = "新文案"\n', encoding="utf-8")
    current = cq.count_ui_chinese_literals_by_file()
    report = cq.Report()
    cq.report_i18n(report, current, baseline)
    assert current == baseline == {"view.py": 1}
    assert report.failures == []
    source.write_text('title = "新文案"\nextra = "新增"\n', encoding="utf-8")
    report = cq.Report()
    cq.report_i18n(report, cq.count_ui_chinese_literals_by_file(), baseline)
    assert report.failures == ["I18N view.py=2"]


def test_i18n_cross_file_replacement_is_still_rejected() -> None:
    report = cq.Report()
    cq.report_i18n(report, {"new.py": 1}, {"old.py": 1})
    assert report.failures == ["I18N new.py=1"]


@pytest.fixture
def baseline_pair(tmp_path, monkeypatch):
    quality = tmp_path / "quality.json"
    secrets = tmp_path / "secrets.json"
    for path in (quality, secrets):
        path.write_text('{"old": true}\n', encoding="utf-8")
    monkeypatch.setattr(cq, "ROOT", tmp_path)
    monkeypatch.setattr(cq, "BASELINE_FILE", quality)
    monkeypatch.setattr(cq, "SECRETS_BASELINE", secrets)
    monkeypatch.setattr(cq, "check_sizes", dict)
    monkeypatch.setattr(cq, "check_token_names", list)
    monkeypatch.setattr(cq, "count_ui_chinese_literals_by_file", dict)
    monkeypatch.setattr(cq, "check_log_sole_statement", list)
    monkeypatch.setattr(cq, "run_secrets_scan", lambda: {
        "generated_at": "volatile", "results": {},
    })
    return quality, secrets


def test_scan_failure_preserves_both_baselines(baseline_pair, monkeypatch, capsys) -> None:
    original = [path.read_bytes() for path in baseline_pair]

    def fail() -> Never:
        raise cq.ToolUnavailable("scan failed")

    monkeypatch.setattr(cq, "run_secrets_scan", fail)
    assert cq.main(["--write-baseline"]) == 1
    assert [path.read_bytes() for path in baseline_pair] == original
    assert "scan failed" in capsys.readouterr().err


def test_baseline_publication_writes_valid_payloads(baseline_pair) -> None:
    quality, secrets = baseline_pair
    cq.write_baseline()
    assert json.loads(quality.read_text(encoding="utf-8"))["sizes"] == {}
    assert json.loads(secrets.read_text(encoding="utf-8")) == {"results": {}}
    assert set(quality.parent.iterdir()) == set(baseline_pair)


@pytest.mark.parametrize("failed_index", [0, 1])
def test_publish_failure_preserves_failed_target(baseline_pair, monkeypatch, capsys, failed_index) -> None:
    original = [path.read_bytes() for path in baseline_pair]
    replace = cq.os.replace
    failed_target = baseline_pair[failed_index]

    def interrupted(source, destination) -> None:
        assert Path(source).parent == Path(destination).parent
        if Path(destination) == failed_target:
            raise OSError("replace interrupted")
        replace(source, destination)

    monkeypatch.setattr(cq.os, "replace", interrupted)
    assert cq.main(["--write-baseline"]) == 1
    assert failed_target.read_bytes() == original[failed_index]
    assert all(json.loads(path.read_text(encoding="utf-8")) for path in baseline_pair)
    error = capsys.readouterr().err
    assert "replace interrupted" in error
    if failed_index == 0:
        assert [path.read_bytes() for path in baseline_pair] == original
    else:
        assert baseline_pair[0].read_bytes() != original[0]
        assert all(path.name in error for path in baseline_pair)
    assert set(failed_target.parent.iterdir()) == set(baseline_pair)


def test_interrupted_staging_preserves_both_baselines(baseline_pair, monkeypatch) -> None:
    original = [path.read_bytes() for path in baseline_pair]

    def interrupted(descriptor) -> Never:
        raise KeyboardInterrupt

    monkeypatch.setattr(cq.os, "fsync", interrupted)
    with pytest.raises(KeyboardInterrupt):
        cq.write_baseline()
    assert [path.read_bytes() for path in baseline_pair] == original
    assert set(baseline_pair[0].parent.iterdir()) == set(baseline_pair)
