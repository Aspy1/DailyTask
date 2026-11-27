"""治理 CLI 的端到端小测试：让新增脚本的"门禁入口"也被测试覆盖。

覆盖三处：
1. `check_test_hygiene` 的写基线 → 严格模式往返；
2. `governance_report` 的写基线 → 棘轮判定；
3. `ci_local._steps` 确实包含新增的两步与覆盖率 JSON 参数。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts import check_test_hygiene as hygiene
from scripts import ci_local
from scripts import governance_report as gov


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_hygiene_cli_write_then_strict(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tests_dir = tmp_path / "tests"
    _write(tests_dir / "test_sample.py", "import time\n\n\ndef test_a() -> None:\n    time.sleep(1)\n")
    monkeypatch.setattr(hygiene, "TESTS", tests_dir)
    monkeypatch.setattr(hygiene, "rel", lambda path: path.name)
    monkeypatch.setattr(hygiene, "BASELINE", tmp_path / "baseline.json")

    assert hygiene.main(["--write-baseline"]) == 0
    assert hygiene.main(["--strict"]) == 0

    _write(tests_dir / "test_more.py", "def test_b() -> None:\n    pass\n")
    assert hygiene.main(["--strict"]) == 1


def test_governance_cli_write_then_ratchet(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    checker = "scripts/governance_report.py::check_enforcement"
    rules = [{"id": "A-01", "title": "t", "mode": "auto", "level": "block",
              "checker": checker, "enforced_by": [checker]}]
    monkeypatch.setattr(gov, "load_rules", lambda: rules)
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({"uncovered": ["A-01"]}), encoding="utf-8")
    monkeypatch.setattr(gov, "BASELINE", baseline)

    assert gov.main(["--write-baseline"]) == 0
    assert gov.main(["--strict"]) == 0

    baseline.write_text(json.dumps({"uncovered": ["A-01"]}), encoding="utf-8")
    assert gov.ratchet(["A-01"], []) is True
    assert gov.ratchet(["A-01", "A-02"], []) is False
    assert gov.ratchet(["A-01"], [("A-01", "x")]) is False


def test_ci_steps_include_new_gates() -> None:
    steps = dict(ci_local._steps(with_audit=False))
    assert "碰了就修" in steps
    assert "变更行覆盖" in steps
    assert "--cov-report=json:coverage.json" in steps["pytest"]


def test_ci_main_runs_all_steps(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    class Ok:
        returncode = 0

    def fake_run(cmd: list[str], cwd: Path) -> Ok:
        calls.append(cmd)
        return Ok()

    monkeypatch.setattr(ci_local.subprocess, "run", fake_run)
    monkeypatch.setattr(ci_local.sys, "argv", ["ci_local.py"])
    ci_local.main()
    assert len(calls) == len(ci_local._steps(True))

    class Bad:
        returncode = 1

    monkeypatch.setattr(ci_local.subprocess, "run", lambda cmd, cwd: Bad())
    with pytest.raises(SystemExit):
        ci_local.main()
    monkeypatch.setattr(ci_local.sys, "argv", ["ci_local.py", "--no-audit"])
    with pytest.raises(SystemExit):
        ci_local.main()


def test_governance_main_handles_bad_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom() -> list[dict]:
        raise ValueError("bad registry")

    monkeypatch.setattr(gov, "load_rules", boom)
    assert gov.main(["--strict"]) == 1


def test_governance_reports_broken_checker(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rules = [{"id": "A-01", "title": "t", "mode": "auto", "level": "block",
              "checker": "nope.py::x", "enforced_by": ["nope.py::x"]}]
    baseline = tmp_path / "b.json"
    baseline.write_text(json.dumps({"uncovered": []}), encoding="utf-8")
    monkeypatch.setattr(gov, "load_rules", lambda: rules)
    monkeypatch.setattr(gov, "BASELINE", baseline)
    assert gov.main(["--strict"]) == 1


def test_governance_refuses_widening_baseline(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    baseline = tmp_path / "b.json"
    baseline.write_text(json.dumps({"uncovered": []}), encoding="utf-8")
    monkeypatch.setattr(gov, "BASELINE", baseline)
    with pytest.raises(ValueError):
        gov.write_baseline(["A-01"])
