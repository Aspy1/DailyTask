"""公开入口检查：R1 私有符号、R2 facade 旁路、R3 方向白名单。"""

from scripts import check_public_api as api

POLICY = {
    "version": 1,
    "facades": [{"package": "src.i18n", "implementation": "src.i18n.loader"}],
    "direction_rules": [{
        "id": "R3",
        "caller_packages": ["src.services"],
        "target_module": "scripts.actions_core",
        "allowed": [{"caller": "src.services.ai_guard", "symbols": ["last_commit"]}],
    }],
}


def _scan(source: str, module: str, modules=()) -> list[api.Finding]:
    parts = module.split(".")
    return api.scan_source(source, module, parts, POLICY, frozenset(modules))


def test_private_import_is_r1() -> None:
    findings = _scan("from pkg.b import _x\n", "pkg.a")
    assert [(f.rule, f.target, f.symbol) for f in findings] == [("R1", "pkg.b", "_x")]


def test_facade_bypass_is_r2_but_facade_itself_is_not() -> None:
    assert [f.rule for f in _scan("from src.i18n.loader import tr\n", "src.app")] == ["R2"]
    assert _scan("from src.i18n.loader import tr\n", "src.i18n") == []


def test_direction_whitelist_allows_listed_symbol_only() -> None:
    allowed = _scan("from scripts.actions_core import last_commit\n", "src.services.ai_guard")
    assert not [f for f in allowed if f.rule == "R3"]
    other = _scan("from scripts.actions_core import other\n", "src.services.ai_guard")
    assert [f.rule for f in other] == ["R3"]


def test_direction_checks_attribute_access_on_imported_module() -> None:
    source = "from scripts import actions_core\nvalue = actions_core.last_commit\n"
    findings = _scan(source, "src.services.ai_guard", {"scripts.actions_core"})
    assert not [f for f in findings if f.rule == "R3"]
    bad = "from scripts import actions_core\nvalue = actions_core.other\n"
    findings = _scan(bad, "src.services.ai_guard", {"scripts.actions_core"})
    assert [f.rule for f in findings] == ["R3"]


def test_baseline_roundtrip_uses_identity(tmp_path) -> None:
    finding = api.Finding("R1", "pkg.a", "pkg.b", "_x", 3)
    path = tmp_path / "baseline.json"
    api.write_baseline(path, [finding, finding])
    assert api.load_baseline(path) == {"R1|pkg.a|pkg.b|_x"}


def test_cli_writes_baseline_then_passes_strict(tmp_path, monkeypatch) -> None:
    pkg = tmp_path / "src" / "pkg"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "a.py").write_text("from pkg.b import _x\n", encoding="utf-8")
    (pkg / "b.py").write_text("", encoding="utf-8")
    policy = tmp_path / "policy.json"
    policy.write_text(__import__("json").dumps(POLICY), encoding="utf-8")
    baseline = tmp_path / "baseline.json"
    monkeypatch.setattr(api, "ROOT", tmp_path)
    assert api.main(["--write-baseline", "--policy", str(policy), "--baseline", str(baseline)]) == 0
    assert api.main(["--strict", "--policy", str(policy), "--baseline", str(baseline)]) == 0
