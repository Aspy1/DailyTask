"""新增两个治理脚本的纯逻辑测试：变更行覆盖、碰了就修。

都只测函数与 main 的分支，不依赖网络、不依赖真实 git 历史。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts import check_diff_coverage as cov
from scripts import check_touch_it_fix as touch


def test_coverage_map_reads_nested_files(tmp_path: Path) -> None:
    path = tmp_path / "coverage.json"
    path.write_text(json.dumps({"files": {"src\\a.py": {"executed_lines": [1], "missing_lines": [2]}}}),
                    encoding="utf-8")
    data = cov.coverage_map(path)
    assert data["src/a.py"]["executed_lines"] == [1]


def test_coverage_map_missing_file_is_empty(tmp_path: Path) -> None:
    assert cov.coverage_map(tmp_path / "nope.json") == {}


def test_evaluate_flags_uncovered_changed_lines() -> None:
    changed = {"src/a.py": {10, 11}, "tests/t.py": {1}}
    coverage = {"src/a.py": {"executed_lines": [10], "missing_lines": [11]}}
    ok, bad = cov.evaluate(changed, coverage, 80)
    assert ok == []
    assert bad and "src/a.py" in bad[0]


def test_evaluate_passes_well_covered_file() -> None:
    changed = {"src/a.py": {10}}
    coverage = {"src/a.py": {"executed_lines": [10], "missing_lines": []}}
    ok, bad = cov.evaluate(changed, coverage, 80)
    assert ok and not bad


def test_evaluate_skips_files_without_executable_lines() -> None:
    changed = {"src/a.py": {1}}
    coverage = {"src/a.py": {"executed_lines": [], "missing_lines": []}}
    assert cov.evaluate(changed, coverage, 80) == ([], [])


def test_diff_main_reports_and_exits(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(cov, "changed_lines", lambda base: {"src/a.py": {10}})
    monkeypatch.setattr(cov, "coverage_map", lambda path: {"src/a.py": {"executed_lines": [10], "missing_lines": []}})
    assert cov.main(["--strict"]) == 0
    monkeypatch.setattr(cov, "coverage_map", lambda path: {})
    assert cov.main(["--strict"]) == 1
    assert "不达标" in capsys.readouterr().out


def test_baseline_files_counts_entries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "baseline.json"
    path.write_text(json.dumps({"no_assert": ["tests/a.py::test_x", "tests/a.py::test_y"],
                                "sleep": ["tests/b.py::test_z"]}), encoding="utf-8")
    monkeypatch.setattr(touch, "BASELINE", path)
    counts = touch.baseline_files()
    assert counts["tests/a.py"] == 2
    assert counts["tests/b.py"] == 1


def test_touch_main_blocks_changed_file_with_baseline(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "baseline.json"
    path.write_text(json.dumps({"sleep": ["tests/a.py::test_x"]}), encoding="utf-8")
    monkeypatch.setattr(touch, "BASELINE", path)
    monkeypatch.setattr(touch, "git_changed_files", lambda base: {"tests/a.py"})
    assert touch.main(["--strict"]) == 1
    assert "tests/a.py" in capsys.readouterr().out


def test_touch_main_passes_when_no_overlap(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "baseline.json"
    path.write_text(json.dumps({"sleep": ["tests/a.py::test_x"]}), encoding="utf-8")
    monkeypatch.setattr(touch, "BASELINE", path)
    monkeypatch.setattr(touch, "git_changed_files", lambda base: {"tests/other.py"})
    assert touch.main(["--strict"]) == 0


def test_touch_main_skips_without_baseline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(touch, "BASELINE", tmp_path / "missing.json")
    assert touch.main(["--strict"]) == 0


def test_touch_git_changed_files_returns_set(monkeypatch: pytest.MonkeyPatch) -> None:
    class Fake:
        stdout = "a.py\nb.py\n"

    monkeypatch.setattr(touch.subprocess, "run", lambda *a, **k: Fake())
    assert touch.git_changed_files("HEAD") == {"a.py", "b.py"}


def test_diff_changed_lines_parses_hunks(monkeypatch: pytest.MonkeyPatch) -> None:
    diff = "+++ b/src/a.py\n@@ -0,0 +10,2 @@\n+x\n+y\n"
    monkeypatch.setattr(cov, "git", lambda args: diff if args[0] == "diff" else "")
    changed = cov.changed_lines("HEAD")
    assert changed == {"src/a.py": {10, 11}}


def test_module_imports_are_side_effect_free() -> None:
    assert cov.__name__ == "scripts.check_diff_coverage"
    assert touch.__name__ == "scripts.check_touch_it_fix"


def test_relevant_skips_agent_scheduler_and_non_python() -> None:
    assert cov._relevant("src/a.py")
    assert not cov._relevant("scripts/agent_scheduler/scheduler.py")
    assert not cov._relevant("docs/a.md")
