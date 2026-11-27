"""治理门禁自身的测试：三个检查脚本的判定逻辑必须可靠。

治理脚本一旦误判，要么天天误报被绕过，要么静默放过——两者都比没有门禁更糟。
这里只测纯逻辑（路径归一化、AST 扫描、规则表完整性），不跑全仓库扫描。
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

from scripts import check_docs_refs as docs
from scripts import check_test_hygiene as hygiene
from scripts import governance_report as gov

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
    ids = [r["id"] for r in rules]
    assert len(ids) == len(set(ids)), "规则 id 必须唯一"
    for rule in rules:
        assert rule.get("level") in {"block", "ratchet", "report"}, rule["id"]
        for entry in rule.get("enforced_by", []):
            assert gov.check_enforcement(entry), f"{rule['id']} 的检查点不存在：{entry}"


def test_baselines_are_valid_json() -> None:
    for name in ("test_hygiene_baseline.json", "governance_baseline.json"):
        path = ROOT / "scripts" / name
        assert path.exists(), f"缺少基线：{name}"
        json.loads(path.read_text(encoding="utf-8"))
