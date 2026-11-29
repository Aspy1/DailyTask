"""循环依赖门禁：环内边、基线新增、基线过期与 --allow-stale。"""

import json

from scripts import check_import_cycles as cycles


def _package(tmp_path) -> object:
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "a.py").write_text("import pkg.b\n", encoding="utf-8")
    (pkg / "b.py").write_text("import pkg.a\n", encoding="utf-8")
    return pkg


def _baseline(tmp_path, edges) -> object:
    path = tmp_path / "baseline.json"
    path.write_text(json.dumps({"version": 1, "edges": edges}), encoding="utf-8")
    return path


def test_cycle_edges_and_new_edges() -> None:
    graph = {"a": {"b"}, "b": {"a"}, "c": {"a"}}
    assert cycles.cycle_edges(graph) == {("a", "b"), ("b", "a")}
    assert cycles.unreviewed_cycle_edges(graph, {("a", "b")}) == {("b", "a")}
    assert cycles.stale_baseline_edges(graph, {("a", "b"), ("x", "y")}) == {("x", "y")}


def test_strict_fails_without_baseline(tmp_path) -> None:
    pkg = _package(tmp_path)
    assert cycles.main(["--strict", "--source", str(pkg)]) == 1


def test_strict_passes_when_all_cycle_edges_are_baselined(tmp_path) -> None:
    pkg = _package(tmp_path)
    baseline = _baseline(tmp_path, [["pkg.a", "pkg.b"], ["pkg.b", "pkg.a"]])
    assert cycles.main(["--strict", "--source", str(pkg), "--baseline", str(baseline)]) == 0


def test_strict_fails_on_stale_baseline_edge(tmp_path) -> None:
    pkg = _package(tmp_path)
    baseline = _baseline(tmp_path, [["pkg.a", "pkg.b"], ["pkg.b", "pkg.a"],
                                    ["pkg.x", "pkg.y"]])
    assert cycles.main(["--strict", "--source", str(pkg), "--baseline", str(baseline)]) == 1


def test_allow_stale_is_the_only_escape_hatch(tmp_path) -> None:
    pkg = _package(tmp_path)
    baseline = _baseline(tmp_path, [["pkg.a", "pkg.b"], ["pkg.b", "pkg.a"],
                                    ["pkg.x", "pkg.y"]])
    assert cycles.main(["--strict", "--allow-stale", "--source", str(pkg),
                        "--baseline", str(baseline)]) == 0
