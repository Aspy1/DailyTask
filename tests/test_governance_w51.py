"""w51 纯逻辑回归；可 python3 tests/test_governance_w51.py 独立运行。"""

from __future__ import annotations

import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_architecture as architecture  # noqa: E402
from scripts import check_commit_msg as commit_msg  # noqa: E402
from scripts import check_data_writes as writes  # noqa: E402
from scripts import check_docs_refs as docs  # noqa: E402
from scripts import check_quality as quality  # noqa: E402
from scripts import ci_local  # noqa: E402
from scripts import gen_rules_matrix as matrix  # noqa: E402
from scripts import governance_report as gov  # noqa: E402


class RegistryTests(unittest.TestCase):
    def test_audit_is_default_but_can_be_explicitly_skipped(self) -> None:
        default = [cmd for _, cmd in ci_local._steps()]
        offline = [cmd for _, cmd in ci_local._steps(False)]
        self.assertTrue(any("pip_audit" in cmd for cmd in default))
        self.assertFalse(any("pip_audit" in cmd for cmd in offline))
        audit = next(cmd for cmd in default if "pip_audit" in cmd)
        self.assertEqual(audit[-2:], ["-r", "requirements.lock.txt"])

    def test_ruff_complexity_rules_are_enabled(self) -> None:
        config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        selected = config["tool"]["ruff"]["lint"]["select"]
        self.assertTrue({"PLR0912", "PLR0913", "PLR0915"} <= set(selected))
        lint = config["tool"]["ruff"]["lint"]
        for rule in ("PLR0912", "PLR0913", "PLR0915"):
            self.assertFalse(any(rule.startswith(ignored) for ignored in lint["ignore"]))
            for path, ignored in lint["per-file-ignores"].items():
                if any(rule.startswith(code) for code in ignored):
                    self.assertFalse(any(char in path for char in "*?[]{}"), path)
                    self.assertTrue((ROOT / path).is_file(), path)

    def test_real_registry_and_matrix_share_53_rules(self) -> None:
        rules = gov.load_rules()
        self.assertEqual(len(rules), 53)
        self.assertEqual(gov.validate_rules(rules), [])
        original = matrix.MATRIX.read_text(encoding="utf-8")
        self.assertEqual(matrix.update_matrix(original, rules), original)
        self.assertEqual(sum(r["mode"] == "model" for r in rules), 15)

    def test_symbol_must_be_definition_not_text(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT / "tests") as folder:
            root = Path(folder)
            (root / "gate.py").write_text(
                'NOTE = "ghost"\nclass Gate:\n    def check(self):\n        return 1\n', encoding="utf-8")
            with patch.object(gov, "ROOT", root):
                self.assertTrue(gov.check_enforcement("gate.py::Gate.check"))
                self.assertTrue(gov.check_enforcement("gate.py::NOTE"))
                self.assertFalse(gov.check_enforcement("gate.py::ghost"))
                self.assertFalse(gov.check_enforcement("gate.py::Gate.missing"))
                self.assertFalse(gov.check_enforcement("."))
                self.assertFalse(gov.check_enforcement("../outside.py"))

    def test_duplicate_auto_without_checkpoint_and_contradiction_fail(self) -> None:
        rule = {"id": "S-01", "mode": "auto", "level": "block", "checker": "x", "enforced_by": []}
        errors = gov.validate_rules([rule, rule], model_text="")
        self.assertTrue(any("ID" in e for e in errors))
        self.assertTrue(any("auto" in e for e in errors))
        model = {**rule, "mode": "model"}
        errors = gov.validate_rules([model], model_text="S-01 only mentioned")
        self.assertEqual(len(errors), 2)
        self.assertEqual(gov.validate_rules([{**model, "level": "report"}], "### S-01 title"), [])

    def test_registry_rejects_malformed_checkpoint_metadata(self) -> None:
        checkpoint = "scripts/governance_report.py::validate_rules"
        rule = {"id": "D-03", "mode": "auto", "level": "block", "checker": checkpoint,
                "enforced_by": [checkpoint]}
        self.assertEqual(gov.validate_rules([rule]), [])
        for invalid in ({"checker": ""}, {"enforced_by": []}, {"enforced_by": [None]},
                        {"mode": "invalid"}, {"level": "invalid"}):
            with self.subTest(invalid=invalid):
                self.assertTrue(gov.validate_rules([{**rule, **invalid}]))
        self.assertTrue(gov.validate_rules(["invalid row"]))

    def test_symbols_cover_annotated_constants_and_async_methods(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT / "tests") as folder:
            root = Path(folder)
            (root / "gate.py").write_text(
                'LIMIT: int = 3\nclass Gate:\n    async def check(self):\n        return 1\n', encoding="utf-8")
            with patch.object(gov, "ROOT", root):
                self.assertTrue(gov.check_enforcement("gate.py::LIMIT"))
                self.assertTrue(gov.check_enforcement("gate.py::Gate.check"))
                self.assertFalse(gov.check_enforcement("gate.py::check"))
                self.assertFalse(gov.check_enforcement("gate.py::Gate.return"))

    def test_generation_preserves_surroundings_and_detects_stale_content(self) -> None:
        rules = gov.load_rules()
        text = "before\n" + matrix.START + "stale" + matrix.END + "\nafter"
        result = matrix.update_matrix(text, rules)
        self.assertTrue(result.startswith("before\n"))
        self.assertTrue(result.endswith("\nafter"))
        self.assertNotEqual(text, result)
        with self.assertRaises(ValueError):
            matrix.update_matrix("no markers", rules)

    def test_model_policy_are_never_counted_as_automatic_coverage(self) -> None:
        covered, uncovered, broken = gov.evaluate([
            {"id": "S-05", "mode": "model", "enforced_by": []},
            {"id": "P-02", "mode": "policy", "enforced_by": []},
        ])
        self.assertEqual((covered, uncovered, broken), ([], [], []))
        with patch.object(gov, "check_enforcement", side_effect=[True, False]):
            covered, uncovered, broken = gov.evaluate([
                {"id": "S-05", "mode": "model", "enforced_by": []},
                {"id": "A-01", "mode": "auto", "enforced_by": ["gate.py::check"]},
                {"id": "P-02", "mode": "policy", "enforced_by": []},
                {"id": "A-02", "mode": "auto", "enforced_by": ["gate.py::missing"]},
            ])
        self.assertEqual((covered, uncovered, broken), (
            ["A-01"], ["A-02"], [("A-02", "gate.py::missing")],
        ))


class CommitMessageTests(unittest.TestCase):
    def test_commit_format_length_and_optional_ci_step(self) -> None:
        for kind in ("fix", "feat", "docs", "chore", "refactor"):
            self.assertEqual(commit_msg.validate_message(f"{kind}: add gate checks\n"), [])
        self.assertEqual(commit_msg.validate_message("fix: " + "x" * 55), [])
        for message in ("fix: " + "x" * 56, "fix: 中文", "bug: missing prefix", "fix: ",
                        " fix: leading space", "fix: subject\nbody", "# comment only"):
            self.assertTrue(commit_msg.validate_message(message), message)
        self.assertFalse(any("scripts/check_commit_msg.py" in cmd for _, cmd in ci_local._steps(False)))
        steps = ci_local._steps(False, "message.txt")
        self.assertEqual(steps[-1][1][-2:], ["scripts/check_commit_msg.py", "message.txt"])


class DocumentCommandTests(unittest.TestCase):
    def test_disabled_help_is_not_assumed_and_short_options_are_allowed(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT / "tests") as folder:
            root = Path(folder)
            (root / "gate.py").write_text(
                'import argparse\np = argparse.ArgumentParser(add_help=False)\n'
                'p.add_argument("-v", "--verbose")\np.add_argument("filename")\n', encoding="utf-8")
            with patch.object(docs, "ROOT", root):
                self.assertEqual(docs.declared_options(root / "gate.py"), {"-v", "--verbose"})
                self.assertEqual(docs.check_commands('`python gate.py -v yes`'), [])
                self.assertEqual(len(docs.check_commands('`python gate.py --help`')), 1)

    def test_documented_script_paths_and_help_flags_are_checked(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT / "tests") as folder:
            root = Path(folder)
            (root / "gate.py").write_text(
                'import argparse\np = argparse.ArgumentParser()\np.add_argument("--strict")\n', encoding="utf-8")
            with patch.object(docs, "ROOT", root):
                self.assertEqual(docs.check_commands('`python gate.py --strict=yes --help`'), [])
                self.assertEqual(docs.check_commands('```bash\npython gate.py --strict\n```'), [])
                self.assertEqual(len(docs.check_commands('`python gate.py --strcit`')), 1)
                self.assertEqual(len(docs.check_commands('`python missing.py --help`')), 1)
                self.assertEqual(len(docs.check_commands('`python ../outside.py`')), 1)
        self.assertEqual(docs.parse_command(r'.venv\Scripts\python.exe scripts/gate.py --strict'),
                         ('scripts/gate.py', ['--strict']))


class RedlineTests(unittest.TestCase):
    def test_magic_candidates_ignore_tokens_comments_and_booleans(self) -> None:
        source = ('# animation.setDuration(999)\n'
                  'animation.setDuration(300)\nwidget.resize(640, 480)\n'
                  'animation.setDuration(DURATION_MS)\ntimer.start(True)\nCOUNT = 3')
        self.assertEqual(architecture.magic_number_findings(source), [
            (2, "animation.setDuration", [300]), (3, "widget.resize", [640, 480]),
        ])

    def test_redline_definitions_must_exist_once_and_be_real_code(self) -> None:
        app = ('self._flash_timer = QTimer(self)\nself._flash_timer.timeout.connect(self._flash_tick)\n'
               'self._flash_timer.start(800)\nself._flash_timer.stop()')
        sources = {architecture.KEY_FILE: 'SINGLE_INSTANCE_KEY = "key"', architecture.APP_FILE: app}
        self.assertEqual(architecture.redline_violations(sources), [])
        duplicate = {**sources, "src/other.py": 'SINGLE_INSTANCE_KEY = "different"'}
        self.assertTrue(any("SINGLE_INSTANCE_KEY" in e for e in architecture.redline_violations(duplicate)))
        fake = {architecture.KEY_FILE: '# SINGLE_INSTANCE_KEY = "key"',
                architecture.APP_FILE: 'note = "self._flash_timer = QTimer(self)"'}
        self.assertGreaterEqual(len(architecture.redline_violations(fake)), 2)
        errors = architecture.redline_violations(fake)
        self.assertCountEqual(errors, [
            f"SINGLE_INSTANCE_KEY 必须在 {architecture.KEY_FILE} 唯一定义，实际 0 处",
            f"_flash_timer 必须在 {architecture.APP_FILE} 唯一定义，实际 0 处",
            "_flash_timer 必须实际构造 QTimer",
        ])
        broken = {**sources, architecture.APP_FILE: 'self._flash_timer = "QTimer"'}
        self.assertIn("_flash_timer 必须实际构造 QTimer", architecture.redline_violations(broken))
        broken = {**sources, architecture.APP_FILE: app.rsplit("\n", 1)[0]}
        self.assertTrue(any("stop" in e for e in architecture.redline_violations(broken)))


class DataWriteTests(unittest.TestCase):
    def test_copy_and_open_fingerprints_preserve_nested_scope(self) -> None:
        source = ('class Store:\n    def save(self):\n'
                  '        io.open(file="data/x.json", mode="w")\n'
                  '        Path("tmp").replace("data/x.json")\n'
                  '        shutil.copy("tmp", "data/x.json")\n')
        findings = writes.scan_source(source, "scripts/probe.py")
        self.assertEqual(len(findings), 3)
        self.assertEqual(len({hit["key"] for hit in findings}), 3)
        self.assertTrue(all(hit["key"].startswith("scripts/probe.py::Store.save::") for hit in findings))
        self.assertEqual([hit["line"] for hit in findings], [3, 4, 5])
        self.assertTrue(all(hit["path"] == "scripts/probe.py" for hit in findings))
        self.assertEqual(writes.scan_source('io.open("data/x.json", "r")', "scripts/probe.py"), [])
        self.assertEqual(writes.scan_source('Path("data/x.json").open("rb")', "scripts/probe.py"), [])

    def test_json_write_paths_and_allowed_modules(self) -> None:
        for source in (
            'open("data/x.json", "w")', 'open(file="data/x.json", mode="a")',
            'Path("data/x.json").write_text("x")',
            'path = DATA_DIR / "x.json"\npath.open(mode="w")',
            'target = Path("data") / "x.json"\nos.replace(tmp, target)',
        ):
            with self.subTest(source=source):
                self.assertEqual(len(writes.scan_source(source, "src/ui/bad.py")), 1)
                self.assertEqual(writes.scan_source(source, "src/models/base.py"), [])
        for source in ('open("data/x.json", "r")', 'Path("docs/x.json").write_text("x")'):
            self.assertEqual(writes.scan_source(source, "src/ui/good.py"), [])

    def test_duplicate_write_cannot_hide_in_old_baseline(self) -> None:
        hit = writes.scan_source('open("data/x.json", "w")', "src/ui/bad.py")[0]
        self.assertEqual(writes.new_findings([hit], {hit["key"]: 1}), [])
        self.assertEqual(len(writes.new_findings([hit, hit], {hit["key"]: 1})), 1)
        findings = writes.scan_source(
            'open("data/x.json", "w")\nopen("data/x.json", "w")\n', "src/ui/bad.py")
        self.assertEqual(findings, [{**hit, "line": 1}, {**hit, "line": 2}])
        self.assertEqual(writes.new_findings(findings, {hit["key"]: 1}), [
            f"{hit['key']}（2 > 1）",
        ])
        with self.assertRaises(SyntaxError):
            writes.scan_source("invalid python!", "src/ui/bad.py")


class IdGenerationTests(unittest.TestCase):
    def test_id_context_keeps_dictionary_values_and_function_boundaries(self) -> None:
        for context, source, expected in (
            ("assignment_expression", '(item_id := len(items) + 1)', [1]),
            ("nested_id_value", 'record = {"id": {"part": len(items) + 1}}', [1]),
            ("async_id_return", 'async def next_id():\n    return len(items) + 1', [2]),
        ):
            with self.subTest(context=context, source=source):
                self.assertTrue(quality.id_generation_lines(source))
                self.assertEqual(quality.id_generation_lines(source), expected)
        for source in ('record = {"id": 3, "count": len(items) + 1}',
                       'render(f"count {len(items) + 1}")',
                       'def count_items():\n    return len(items) + 1',
                       '(count := len(items) + 1)'):
            with self.subTest(source=source):
                self.assertEqual(quality.id_generation_lines(source), [])
        source = ('async def next_id():\n'
                  '    def count_items():\n'
                  '        return len(items) + 1\n'
                  '    return len(items) + 1\n')
        self.assertEqual(quality.id_generation_lines(source), [4])

    def test_len_plus_one_requires_id_semantics(self) -> None:
        for context, source, expected in (
            ("assignment", "item_id = len(items) + 1", [1]),
            ("attribute", "self.id = 1 + len(items)", [1]),
            ("annotated_assignment", "item_id: int = len(items) + 1", [1]),
            ("dictionary_value", "payload = {'id': len(items) + 1}", [1]),
            ("keyword", "make(task_id=len(items) + 1)", [1]),
            ("formatted_id", 'x = f"c_{len(sorted(items)) + 1:03d}"', [1]),
            ("id_return", "def next_id():\n    return len(items) + 1", [2]),
            ("id_after_count", "count = len(items) + 1\nitem_id = len(items) + 1", [2]),
        ):
            with self.subTest(context=context, source=source):
                self.assertTrue(quality.id_generation_lines(source))
                self.assertEqual(quality.id_generation_lines(source), expected)
        for context, source in (
            ("count", "count = len(items) + 1"),
            ("id_helper", "item_id = next_id(items)"),
            ("different_increment", "item_id = len(items) + 2"),
            ("boolean_increment", "item_id = len(items) + True"),
            ("comment", "# item_id = len(items) + 1"),
            ("string_literal", 'text = "item_id = len(items) + 1"'),
        ):
            with self.subTest(context=context, source=source):
                self.assertEqual(quality.id_generation_lines(source), [])


class ToolResultTests(unittest.TestCase):
    def test_secrets_requires_results_and_valid_hit_records(self) -> None:
        for payload in ({}, [], {"results": []}, {"results": {"x.py": ["bad"]}}):
            with self.subTest(payload=payload), self.assertRaises(quality.ToolUnavailable):
                quality.secret_results(payload)
        self.assertEqual(quality.secret_results({"results": {}}), {})
        with (patch.object(quality, "run_secrets_scan", return_value={}),
              self.assertRaises(quality.ToolUnavailable)):
            quality.check_new_secrets()
        rep = quality.Report()
        with (patch.object(quality, "_console_script", return_value=Path("fake")),
              patch.object(quality, "run_secrets_scan", return_value={})):
            quality.report_secrets(rep)
        self.assertEqual(rep.outcome("SECRETS"), quality.VIOLATION)

    def test_tool_failure_without_output_is_bad(self) -> None:
        for code, out, err, expected in (
            (2, "", "", "bad"), (0, "", "", "ok"),
            (1, "", "No module named vulture", "skip"),
            (1, "", "No module named dependency", "bad"),
            (0, "finding", "", "bad"),
        ):
            with self.subTest(code=code, err=err):
                result = SimpleNamespace(returncode=code, stdout=out, stderr=err)
                with patch.object(quality.subprocess, "run", return_value=result):
                    status, detail = quality.run_tool(["vulture", "src"])
                self.assertEqual(status, expected)
                if code == 2:
                    self.assertIn("2", detail)


if __name__ == "__main__":
    unittest.main()
