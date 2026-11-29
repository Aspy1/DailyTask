"""治理门禁自身的测试：三个检查脚本的判定逻辑必须可靠。

治理脚本一旦误判，要么天天误报被绕过，要么静默放过——两者都比没有门禁更糟。
这里只测纯逻辑（路径归一化、AST 扫描、规则表完整性），不跑全仓库扫描。
"""

from __future__ import annotations

import ast
import copy
import json
import shlex
import sys
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml

from scripts import check_docs_refs as docs
from scripts import check_test_hygiene as hygiene
from scripts import ci_local as ci
from scripts import governance_report as gov
from src.models import task as task_module

ROOT = Path(__file__).resolve().parent.parent


def _scan(source: str) -> dict[str, bool]:
    tree = ast.parse(source)
    func = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef))
    return hygiene.scan_function(func)


def test_normalize_accepts_relative_paths() -> None:
    assert docs.normalize("src/app.py") == "src/app.py"
    assert docs.normalize("scripts/check_quality.py:12") == "scripts/check_quality.py"
    assert docs.normalize("ERRORS.md#006") == "ERRORS.md"


def test_normalize_rejects_commands_and_runtime_paths() -> None:
    assert docs.normalize("data/settings.ini") is None
    assert docs.normalize(".venv\\Scripts\\python.exe") is None
    assert docs.normalize("python -m pytest") is None
    assert docs.normalize("...") is None


def test_hygiene_flags_missing_assert() -> None:
    assert _scan("def test_x():\n    value = 1\n")["no_assert"] is True


def test_hygiene_accepts_raises_and_assert() -> None:
    assert _scan("def test_x():\n    assert 1 == 1\n")["no_assert"] is False
    assert _scan("import pytest\ndef test_x():\n    with pytest.raises(ValueError):\n        int('x')\n")[
        "no_assert"] is False


def test_hygiene_flags_sleep_and_network_without_flagging_real_helpers() -> None:
    assert _scan("import time\ndef test_x():\n    time.sleep(1)\n    assert True\n")["sleep"] is True
    assert _scan("import requests\ndef test_x():\n    requests.get('http://x')\n    assert True\n")[
        "network"] is True
    assert _scan("def test_x():\n    slept = 0\n    assert slept == 0\n")["sleep"] is False


def test_registry_rules_are_well_formed_and_enforcements_exist() -> None:
    rules = gov.load_rules()
    assert rules, "规则表不能为空"
    assert gov.validate_rules(rules) == []
    ids = [r["id"] for r in rules]
    assert len(ids) == len(set(ids)), "规则 id 必须唯一"
    for rule in rules:
        assert rule.get("level") in {"block", "ratchet", "report"}, rule["id"]
        assert rule.get("mode") in {"auto", "model", "policy"}, rule["id"]
        if rule["mode"] == "auto":
            assert rule["enforced_by"], rule["id"]
            assert rule["checker"] in rule["enforced_by"], rule["id"]
        for entry in rule.get("enforced_by", []):
            assert gov.check_enforcement(entry), f"{rule['id']} 的检查点不存在：{entry}"


def test_baselines_are_valid_json() -> None:
    for name in ("test_hygiene_baseline.json", "governance_baseline.json"):
        path = ROOT / "scripts" / name
        assert path.exists(), f"缺少基线：{name}"
        data = json.loads(path.read_text(encoding="utf-8"))
        _assert_baseline_structure(name, data)


def _assert_baseline_structure(name: str, data: object) -> None:
    assert isinstance(data, dict), name
    required = hygiene.CATEGORIES if name == "test_hygiene_baseline.json" else ("uncovered",)
    assert set(required) <= data.keys(), name
    for key in required:
        entries = data[key]
        assert isinstance(entries, list), (name, key)
        assert all(isinstance(entry, str) and entry.strip() for entry in entries), (name, key)
        assert len(entries) == len(set(entries)), (name, key)


@pytest.mark.parametrize("defect", ["missing", "empty", "wrong_type", "missing_checker"])
def test_registry_rejects_invalid_auto_checkpoints(monkeypatch: pytest.MonkeyPatch, defect: str) -> None:
    rules = copy.deepcopy(gov.load_rules())
    rule = next(rule for rule in rules if rule["mode"] == "auto")
    if defect == "missing":
        rule.pop("enforced_by")
    elif defect == "empty":
        rule["enforced_by"] = []
    elif defect == "wrong_type":
        rule["enforced_by"] = rule["checker"]
    else:
        rule["checker"] = "scripts/does_not_exist.py"
    monkeypatch.setattr(gov, "load_rules", lambda: rules)
    with pytest.raises(AssertionError):
        test_registry_rules_are_well_formed_and_enforcements_exist()


def test_governance_checkpoints_are_connected_to_ci() -> None:
    commands = [command for _name, command in ci._steps(with_audit=False)]
    for script in ("check_quality", "check_ui_tokens", "check_docs_refs",
                   "governance_report", "check_test_hygiene"):
        arguments = [sys.executable, f"scripts/{script}.py", "--strict"]
        if script == "check_ui_tokens":
            arguments.append("--check-px")
        assert arguments in commands, script
    assert [sys.executable, "-m", "pytest", "-q", "--cov=src", "--cov=scripts",
            "--cov-fail-under=50", "--cov-report=json:coverage.json"] in commands
    workflow = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    job = workflow["jobs"]["check"]
    assert "if" not in job
    assert not job.get("continue-on-error", False)
    gates = [step for step in job["steps"] if "scripts/ci_local.py" in step.get("run", "")]
    assert len(gates) == 1
    gate = gates[0]
    assert "if" not in gate
    assert not gate.get("continue-on-error", False)
    invocation = [shlex.split(line, comments=True) for line in gate["run"].splitlines()
                  if line.strip() and not line.lstrip().startswith("#")]
    assert invocation == [["./.venv/Scripts/python.exe", "scripts/ci_local.py", "--keep-going"]]


@pytest.mark.parametrize("target", ["scripts/governance_report.py", "scripts/check_test_hygiene.py", "pytest"])
def test_governance_ci_rejects_disconnected_gate(monkeypatch: pytest.MonkeyPatch, target: str) -> None:
    steps = [(name, command) for name, command in ci._steps(with_audit=False) if target not in command]
    monkeypatch.setattr(ci, "_steps", lambda **_kwargs: steps)
    with pytest.raises(AssertionError):
        test_governance_checkpoints_are_connected_to_ci()


@pytest.mark.parametrize("name", ["test_hygiene_baseline.json", "governance_baseline.json"])
@pytest.mark.parametrize("defect", ["top_level", "missing", "not_list", "invalid_entry", "duplicate"])
def test_baselines_reject_invalid_structures(name: str, defect: str) -> None:
    data = json.loads((ROOT / "scripts" / name).read_text(encoding="utf-8"))
    key = hygiene.CATEGORIES[0] if name == "test_hygiene_baseline.json" else "uncovered"
    if defect == "top_level":
        data = []
    elif defect == "missing":
        data.pop(key)
    elif defect == "not_list":
        data[key] = -1
    elif defect == "invalid_entry":
        data[key] = [None]
    else:
        data[key] = ["duplicate", "duplicate"]
    with pytest.raises(AssertionError):
        _assert_baseline_structure(name, data)


@pytest.mark.parametrize("name", ["test_hygiene_baseline.json", "governance_baseline.json"])
def test_baselines_accept_empty_valid_collections(name: str) -> None:
    keys = hygiene.CATEGORIES if name == "test_hygiene_baseline.json" else ("uncovered",)
    assert _assert_baseline_structure(name, {key: [] for key in keys}) is None


def test_task_add_copies_input_and_existing_objects(sandbox: Path) -> None:
    model = task_module.TaskModel(sandbox / "tasks.json")
    source = {"title": "original", "tags": ["course"], "details": {"labels": ["kept"]}}
    source_snapshot = copy.deepcopy(source)
    first_id = model.add(source)
    assert source == source_snapshot
    original = model.tasks[0]
    assert original is not source
    assert original["tags"] is not source["tags"]
    assert original["details"]["labels"] is not source["details"]["labels"]
    source["tags"].append("external")
    source["details"]["labels"].append("external")
    assert original["tags"] == source_snapshot["tags"]
    assert original["details"] == source_snapshot["details"]
    original_snapshot = copy.deepcopy(original)
    second_id = model.add(original)
    assert original == original_snapshot
    assert original["id"] == first_id
    assert second_id != first_id
    assert len(model.tasks) == len({task["id"] for task in model.tasks}) == 2
    duplicate = model.tasks[1]
    assert duplicate is not original
    duplicate["tags"].append("new")
    duplicate["details"]["labels"].append("new")
    assert original == original_snapshot


def test_task_active_expires_completed_without_mutating_storage(
    sandbox: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    start = datetime(2026, 1, 1, 12)
    clock = Mock(wraps=datetime)
    clock.now.return_value = start
    monkeypatch.setattr(task_module, "datetime", clock)
    model = task_module.TaskModel(sandbox / "tasks.json")
    pending_id = model.add({"title": "pending"})
    completed_id = model.add({"title": "completed", "status": "completed", "completed_at": start.isoformat()})
    undated_id = model.add({"title": "undated", "status": "completed"})
    snapshot = copy.deepcopy(model._data)
    clock.now.return_value = start + task_module.AUTO_ARCHIVE_DELAY
    assert {task["id"] for task in model.active} == {pending_id, completed_id, undated_id}
    clock.now.return_value += timedelta(microseconds=1)
    visible = model.active
    assert {task["id"] for task in visible} == {pending_id, undated_id}
    assert model.active == visible
    assert model._data == snapshot
    assert model._auto_archive() is True
    assert {task["id"] for task in model.archived} == {completed_id}
    assert {task["id"] for task in model.tasks} == {pending_id, undated_id}
    assert model.active == visible
    assert model._auto_archive() is False
