"""w53 纯逻辑回归；可用 unittest 运行，不加载 Qt/pytest conftest。"""

from __future__ import annotations

import ast
import configparser
import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

from scripts import check_docs_refs as docs

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"


def _load_cycles_checker() -> ModuleType:
    spec = importlib.util.spec_from_file_location("w53_import_cycles", SCRIPTS / "check_import_cycles.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cycles = _load_cycles_checker()


class IsolatedFilesTestCase(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(dir=ROOT / "tests")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def write(self, relative: str, text: str) -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path


class DocumentCommandTests(IsolatedFilesTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.write("scripts/gate.py", 'from argparse import ArgumentParser\n'
                   'parser = ArgumentParser()\nparser.add_argument("-s", "--strict")\n'
                   'raise RuntimeError("The checker must never run this script")\n')
        self.enterContext(patch.object(docs, "ROOT", self.root))

    def test_windows_inline_and_bash_commands_are_checked_without_execution(self) -> None:
        command = r'.venv\Scripts\python.exe scripts/gate.py --strict=yes --help'
        self.assertEqual(docs.check_commands(f"`{command}`"), [])
        self.assertEqual(docs.check_commands(f"```bash\n{command}\n```"), [])
        self.assertEqual(len(docs.check_commands(f"`{command} --strcit`")), 1)
        self.assertEqual(docs.check_commands(f"`{command} --strcit`"),
                         ["scripts/gate.py：未声明帮助参数 --strcit"])
        self.assertEqual(docs.check_commands(f"```bash\n{command} --strcit\n```"),
                         ["scripts/gate.py：未声明帮助参数 --strcit"])

    def test_missing_script_and_undeclared_option_are_reported_once(self) -> None:
        command = "python scripts/gate.py --unknown"
        expected = ["scripts/gate.py：未声明帮助参数 --unknown"]
        self.assertEqual(docs.check_commands(f"`{command}`"), expected)
        self.assertEqual(docs.check_commands(f"```bash\n{command}\n```"), expected)
        problems = docs.check_commands(f"`{command}`\n```bash\n{command}\n```")
        self.assertEqual(len(problems), 1)
        self.assertIn("--unknown", problems[0])
        self.assertEqual(problems, expected)
        self.assertEqual(len(docs.check_commands("`python scripts/missing.py --help`")), 1)

    def test_basename_shorthand_resolves_scripts_and_respects_root_precedence(self) -> None:
        self.assertEqual(docs.check_commands("`gate.py --strict`"), [])
        self.assertEqual(docs.check_commands("`gate.py --unknown`"),
                         ["gate.py：未声明帮助参数 --unknown"])
        self.write("gate.py", 'import argparse\np = argparse.ArgumentParser()\np.add_argument("--root")\n')
        self.assertEqual(docs.check_commands("`python gate.py --root`"), [])
        self.assertEqual(len(docs.check_commands("`python gate.py --strict`")), 1)

    def test_disabled_help_and_short_aliases(self) -> None:
        self.write("scripts/gate.py", 'import argparse\np = argparse.ArgumentParser(add_help=False)\n'
                   'p.add_argument("-s", "--strict")\n')
        self.assertEqual(docs.declared_options(self.root / "scripts/gate.py"), {"-s", "--strict"})
        self.assertEqual(docs.check_commands("`python scripts/gate.py -s yes`"), [])
        self.assertEqual(len(docs.check_commands("`python scripts/gate.py --help`")), 1)
        self.assertEqual(docs.check_commands("`python scripts/gate.py --help`"),
                         ["scripts/gate.py：未声明帮助参数 --help"])

    def test_bash_continuations_and_end_of_options(self) -> None:
        text = "```bash\n.venv\\Scripts\\python.exe scripts/gate.py \\\n  --strict=yes\n```"
        self.assertEqual(docs.check_commands(text), [])
        self.assertEqual(len(docs.check_commands(text.replace("--strict", "--unknown"))), 1)
        self.assertEqual(docs.check_commands("`python scripts/gate.py -- --literal`"), [])
        self.assertEqual(docs.check_commands("`python scripts/gate.py --literal`"),
                         ["scripts/gate.py：未声明帮助参数 --literal"])

    def test_outside_path_and_syntax_error_fail_closed(self) -> None:
        self.assertEqual(len(docs.check_commands("`python ../outside.py --help`")), 1)
        self.write("outside.py", "def outside(:\n")
        nested_root = self.root / "nested"
        nested_root.mkdir()
        with patch.object(docs, "ROOT", nested_root):
            self.assertEqual(docs.check_commands("`python ../outside.py --help`"),
                             ["../outside.py：脚本不存在或越界"])
        self.write("scripts/broken.py", "def broken(:\n")
        self.assertEqual(len(docs.check_commands("`python scripts/broken.py --help`")), 1)
        problem = docs.check_commands("`python scripts/broken.py --help`")[0]
        self.assertRegex(problem,
                         r"^scripts/broken\.py：无法校验帮助参数（invalid syntax \(.+, line 1\)）$")

    def test_main_scans_both_documents_and_reports_governance_source(self) -> None:
        agents = self.write("AGENTS.md", "`python scripts/gate.py --strict`\n")
        governance = self.write("MD-files/GOVERNANCE.md", "")
        with patch.object(docs, "AGENTS", agents), patch.object(docs, "GOVERNANCE", governance):
            for command in ("`python scripts/gate.py --unknown`",
                            "```bash\n.venv\\Scripts\\python.exe scripts/gate.py --unknown\n```",
                            "`python scripts/missing.py --help`"):
                with self.subTest(command=command):
                    governance.write_text(command, encoding="utf-8")
                    output = io.StringIO()
                    with redirect_stdout(output):
                        self.assertEqual(docs.main(["--strict"]), 1)
                    self.assertIn("MD-files/GOVERNANCE.md", output.getvalue())

            agents.write_text("`python scripts/gate.py --agents-only`", encoding="utf-8")
            governance.write_text("`python scripts/gate.py --governance-only`", encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(docs.main(["--strict"]), 1)
            self.assertIn("AGENTS.md：scripts/gate.py：未声明帮助参数 --agents-only",
                          output.getvalue())
            self.assertIn("MD-files/GOVERNANCE.md：scripts/gate.py：未声明帮助参数 --governance-only",
                          output.getvalue())

    def test_main_valid_documents_and_missing_governance_modes(self) -> None:
        agents = self.write("AGENTS.md", "`python scripts/gate.py --strict`\n")
        governance = self.write("MD-files/GOVERNANCE.md", "`gate.py --strict`\n")
        with (patch.object(docs, "AGENTS", agents), patch.object(docs, "GOVERNANCE", governance),
              redirect_stdout(io.StringIO()) as output):
            self.assertEqual(docs.main(["--strict"]), 0)
            self.assertIn("结果：通过", output.getvalue())
            output.seek(0)
            output.truncate(0)
            governance.unlink()
            self.assertEqual(docs.main([]), 0)
            normal_output = output.getvalue()
            output.seek(0)
            output.truncate(0)
            self.assertEqual(docs.main(["--strict"]), 1)
            for report in (normal_output, output.getvalue()):
                with self.subTest(report=report):
                    self.assertIn("MD-files/GOVERNANCE.md：文档不存在", report)
                    self.assertIn("PATH  缺失 0 处", report)
                    self.assertIn("RULE  未定义引用 0 处", report)
                    self.assertIn("COMMAND 静态路径/帮助参数错误 1 处", report)
                    self.assertIn("结果：1 处不一致", report)


class ImportCycleTests(IsolatedFilesTestCase):
    def make_cycle(self) -> Path:
        self.write("pkg/__init__.py", "")
        self.write("pkg/a.py", "from . import b\n")
        self.write("pkg/b.py", "def later():\n    from pkg.a import Thing\n")
        return self.root / "pkg"

    def test_graph_resolves_relative_and_local_imports_with_line_evidence(self) -> None:
        source = self.make_cycle()
        self.write("pkg/leaf.py", 'import json\nTEXT = "import pkg.a"\n')
        graph, locations = cycles.build_graph(source)
        self.assertEqual(cycles.cycle_components(graph), [("pkg.a", "pkg.b")])
        self.assertEqual(graph["pkg.leaf"], set())
        self.assertEqual(locations[("pkg.b", "pkg.a")], ["pkg/b.py:2"])

        self.assertEqual(graph, {
            "pkg": set(),
            "pkg.a": {"pkg", "pkg.b"},
            "pkg.b": {"pkg.a"},
            "pkg.leaf": set(),
        })
        self.assertEqual(locations, {
            ("pkg.a", "pkg"): ["pkg/a.py:1"],
            ("pkg.a", "pkg.b"): ["pkg/a.py:1"],
            ("pkg.b", "pkg.a"): ["pkg/b.py:2"],
        })

    def test_import_extraction_handles_multiline_inline_and_type_checking(self) -> None:
        text = '"""import pkg.fake"""\nfrom . import (\n a, b as alias,\n)\n'
        text += "if TYPE_CHECKING:\n    import pkg.c as c\nif True: import pkg.d; from .e import Item\n"
        nodes = cycles.import_statements(text)
        self.assertEqual([node.lineno for node in nodes], [2, 6, 7, 7])
        self.assertEqual([alias.name for alias in nodes[0].names], ["a", "b"])
        self.assertEqual(nodes[-1].module, "e")
        self.assertEqual([type(node) for node in nodes],
                         [ast.ImportFrom, ast.Import, ast.Import, ast.ImportFrom])
        self.assertEqual([
            (getattr(node, "module", None), getattr(node, "level", None),
             [(alias.name, alias.asname) for alias in node.names])
            for node in nodes
        ], [
            (None, 1, [("a", None), ("b", "alias")]),
            (None, None, [("pkg.c", "c")]),
            (None, None, [("pkg.d", None)]),
            ("e", 1, [("Item", None)]),
        ])

    def test_newer_fstring_syntax_does_not_hide_imports_on_python311(self) -> None:
        nodes = cycles.import_statements('label = f"{payload["key"]}"\nfrom .b import Item\n')
        self.assertEqual(len(nodes), 1)
        self.assertEqual((nodes[0].module, nodes[0].level, nodes[0].lineno), ("b", 1, 2))

    def test_nested_packages_aliases_and_package_initializers(self) -> None:
        self.write("pkg/__init__.py", "from . import a\n")
        self.write("pkg/a.py", "import pkg.sub.b as alias\n")
        self.write("pkg/sub/__init__.py", "")
        self.write("pkg/sub/b.py", "from ..a import Item\n")
        graph, _ = cycles.build_graph(self.root / "pkg")
        self.assertEqual(graph["pkg"], {"pkg.a"})
        self.assertEqual(graph["pkg.sub.b"], {"pkg.a"})
        self.assertEqual(cycles.cycle_components(graph), [("pkg.a", "pkg.sub.b")])
        self.assertEqual(graph, {
            "pkg": {"pkg.a"},
            "pkg.a": {"pkg.sub.b"},
            "pkg.sub": set(),
            "pkg.sub.b": {"pkg.a"},
        })

    def test_relative_import_cannot_escape_package(self) -> None:
        node = ast.parse("from ... import outside").body[0]
        with self.assertRaises(ValueError):
            cycles.import_targets(node, "pkg.a", False, {"pkg", "pkg.a"})

        modules = {"pkg", "pkg.sub", "pkg.sub.a", "pkg.outside"}
        legal = ast.parse("from .. import outside").body[0]
        self.assertEqual(cycles.import_targets(legal, "pkg.sub.a", False, modules),
                         {"pkg", "pkg.outside"})
        with self.assertRaises(ValueError):
            cycles.import_targets(node, "pkg.sub.a", False, modules)

    def test_components_include_self_loops_and_exclude_one_way_edges(self) -> None:
        graph = {"a": {"b"}, "b": {"a", "c"}, "c": set(), "d": {"d"}}
        self.assertEqual(cycles.cycle_components(graph), [("a", "b"), ("d",)])
        self.assertEqual(cycles.cycle_components(dict(reversed(list(graph.items())))),
                         [("a", "b"), ("d",)])
        self.assertEqual(cycles.cycle_components({"a": {"b"}, "b": set()}), [])

    def test_long_dependency_chain_does_not_recurse(self) -> None:
        graph = {str(i): {str(i + 1)} for i in range(1200)}
        graph["1200"] = set()
        self.assertEqual(cycles.cycle_components(graph), [])

    def test_baseline_allows_existing_edges_but_detects_new_cycles(self) -> None:
        graph = {"a": {"b"}, "b": {"a"}, "c": set()}
        allowed = {("a", "b"), ("b", "a")}
        self.assertEqual(cycles.unreviewed_cycle_edges(graph, allowed), set())
        graph["b"].add("c")
        graph["c"].add("b")
        self.assertEqual(cycles.unreviewed_cycle_edges(graph, allowed), {("b", "c"), ("c", "b")})
        self.assertEqual(cycles.unreviewed_cycle_edges({"a": set()}, allowed), set())

    def test_malformed_baseline_is_rejected(self) -> None:
        for payload in ({"version": 2, "edges": []}, {"version": 1, "edges": [["a"]]}, []):
            with self.subTest(payload=payload):
                baseline = self.write("baseline.json", json.dumps(payload))
                with self.assertRaises(ValueError):
                    cycles.load_baseline(baseline)

    def test_cli_report_strict_and_baseline_exit_codes(self) -> None:
        source = self.make_cycle()
        baseline = self.write("baseline.json", json.dumps({"version": 1, "edges": [
            ["pkg.a", "pkg.b"], ["pkg.b", "pkg.a"]]}))
        args = ["--source", str(source)]
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cycles.main(args), 0)
            self.assertEqual(cycles.main([*args, "--strict"]), 1)
            self.assertEqual(cycles.main([*args, "--strict", "--baseline", str(baseline)]), 0)
            self.write("pkg/c.py", "from . import b\n")
            self.write("pkg/b.py", "from . import a, c\n")
            self.assertEqual(cycles.main([*args, "--strict", "--baseline", str(baseline)]), 1)

    def test_scan_error_is_never_reported_as_success(self) -> None:
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
            cycles.main(["--source", str(self.root / "missing")])
        self.assertEqual(caught.exception.code, 2)

    def test_report_lists_every_cycle_edge_and_source_location(self) -> None:
        graph, locations = cycles.build_graph(self.make_cycle())
        report = cycles.render_report(graph, locations)
        self.assertIn("pkg.a -> pkg.b", report)
        self.assertIn("pkg.b -> pkg.a", report)
        self.assertIn("pkg/b.py:2", report)


class RepositoryContractTests(unittest.TestCase):
    def test_current_cycles_do_not_expand_reviewed_baseline(self) -> None:
        graph, _ = cycles.build_graph(ROOT / "src")
        allowed = cycles.load_baseline(SCRIPTS / "import_cycles_baseline.json")
        self.assertEqual(cycles.unreviewed_cycle_edges(graph, allowed), set())

    def test_independence_contract_has_no_current_direct_or_transitive_violations(self) -> None:
        config = configparser.ConfigParser()
        config.read(ROOT / ".importlinter", encoding="utf-8")
        contract = config["importlinter:contract:independent-core-models"]
        self.assertEqual(contract["type"], "independence")
        modules = set(contract["modules"].split())
        self.assertGreater(len(modules), 1)
        graph, _ = cycles.build_graph(ROOT / "src")
        self.assertTrue(modules <= graph.keys())
        for origin in sorted(modules):
            reachable: set[str] = set()
            pending = list(graph[origin])
            while pending:
                node = pending.pop()
                if node not in reachable:
                    reachable.add(node)
                    pending.extend(graph[node] - reachable)
            self.assertEqual(reachable & (modules - {origin}), set(), origin)


if __name__ == "__main__":
    unittest.main()
