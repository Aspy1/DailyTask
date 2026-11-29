"""w52 标准库纯逻辑回归，可直接 python3 tests/test_rule_registry.py。"""

from __future__ import annotations

import ast
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_rules_consistency as registry  # noqa: E402
from scripts import gen_rules_matrix as matrix  # noqa: E402


def rule(**changes: object) -> dict:
    entry = {"id": "S-01", "title": "example", "mode": "auto", "level": "block",
             "category": "A. example", "enforced_by": ["check.py::run"], "notes": ""}
    entry.update(changes)
    return entry


class IsolatedTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = tempfile.TemporaryDirectory(prefix="w52-test-", dir=ROOT)
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name)
        (self.root / "check.py").write_text("raise RuntimeError('never import')\ndef run():\n    return 1\n",
                                             encoding="utf-8")

    def errors(self, entries: object, text: str = "") -> list[str]:
        return registry.validate_rules(entries, root=self.root, model_text=text)


class SchemaTests(IsolatedTests):
    def test_valid_auto_and_empty_policy_checkpoints_pass(self) -> None:
        entries = [rule(), rule(id="P-02", mode="policy", level="report", enforced_by=[])]
        self.assertEqual(self.errors(entries), [])

    def test_required_fields_cannot_be_omitted(self) -> None:
        for key in ("id", "title", "mode", "level", "enforced_by"):
            with self.subTest(key=key):
                entry = rule()
                del entry[key]
                self.assertTrue(self.errors([entry]))

    def test_duplicate_id_is_rejected(self) -> None:
        self.assertTrue(any("重复" in error for error in self.errors([rule(), rule()])))

    def test_invalid_enums_and_unhashable_values_are_reported(self) -> None:
        for changes in ({"mode": "manual"}, {"level": "warn"}, {"mode": []}, {"level": {}},
                        {"id": []}, {"id": "S-010"}, {"title": "  "}, {"title": 1}):
            with self.subTest(changes=changes):
                self.assertTrue(self.errors([rule(**changes)]))

    def test_invalid_top_level_and_nonobject_rules_are_reported(self) -> None:
        for entries in (None, {}, [], "rules", [None], ["bad"]):
            with self.subTest(entries=entries):
                self.assertTrue(self.errors(entries))

    def test_checkpoint_metadata_requires_string_list(self) -> None:
        for entries in (None, "check.py::run", {}, [None], [4], [""], ["  "]):
            with self.subTest(entries=entries):
                self.assertTrue(self.errors([rule(enforced_by=entries)]))

    def test_auto_cannot_have_empty_checkpoints(self) -> None:
        self.assertTrue(any("auto" in error for error in self.errors([rule(enforced_by=[])])))

    def test_legacy_checker_must_match_auto_checkpoint(self) -> None:
        self.assertEqual(self.errors([rule(checker="check.py::run")]), [])
        self.assertTrue(self.errors([rule(checker="check.py::other")]))

    def test_load_rules_rejects_invalid_root_and_rules(self) -> None:
        path = self.root / "registry.json"
        for payload in ([], None, {}, {"rules": {}}):
            with self.subTest(payload=payload):
                path.write_text(json.dumps(payload), encoding="utf-8")
                with self.assertRaises(ValueError):
                    registry.load_rules(path)

    def test_load_rules_accepts_valid_document_and_rejects_broken_json(self) -> None:
        path = self.root / "registry.json"
        path.write_text(json.dumps({"rules": [rule()]}), encoding="utf-8")
        self.assertEqual(registry.load_rules(path), [rule()])
        path.write_text("{", encoding="utf-8")
        with self.assertRaises(ValueError):
            registry.load_rules(path)


class CheckpointTests(IsolatedTests):
    def test_ast_validation_does_not_import_checker(self) -> None:
        self.assertIsNone(registry.checkpoint_error("check.py::run", self.root))

    def test_comments_and_strings_do_not_define_symbol(self) -> None:
        (self.root / "fake.py").write_text("# def missing():\ntext = 'def missing():'\n", encoding="utf-8")
        self.assertIsNotNone(registry.checkpoint_error("fake.py::missing", self.root))

    def test_missing_file_and_future_symbol_are_broken_links(self) -> None:
        for checkpoint in ("future.py::run", "check.py::future"):
            with self.subTest(checkpoint=checkpoint):
                self.assertIsNotNone(registry.checkpoint_error(checkpoint, self.root))

    def test_syntax_error_and_invalid_encoding_are_reported(self) -> None:
        path = self.root / "bad.py"
        for payload in (b"def broken(:\n", b"\xff"):
            with self.subTest(payload=payload):
                path.write_bytes(payload)
                self.assertIsNotNone(registry.checkpoint_error("bad.py::run", self.root))

    def test_checkpoint_requires_python_path_and_valid_symbol(self) -> None:
        for checkpoint in ("check.py", "check.py::", "check.py::run()", "check.py::run::other",
                           "check.py::A..run", "notes.md::run", "::run", "check.py::run."):
            with self.subTest(checkpoint=checkpoint):
                self.assertIsNotNone(registry.checkpoint_error(checkpoint, self.root))

    def test_absolute_and_parent_paths_are_rejected(self) -> None:
        for checkpoint in (f"{self.root / 'check.py'}::run", "../outside.py::run"):
            with self.subTest(checkpoint=checkpoint):
                self.assertIsNotNone(registry.checkpoint_error(checkpoint, self.root))

    def test_async_methods_and_constants_are_real_definitions(self) -> None:
        tree = ast.parse("LIMIT: int = 3\nVALUE = 4\nclass Scan:\n    async def run(self):\n        pass\n")
        for symbol in ("LIMIT", "VALUE", "Scan", "Scan.run"):
            with self.subTest(symbol=symbol):
                self.assertTrue(registry.symbol_exists(tree, symbol))
        self.assertFalse(registry.symbol_exists(tree, "run"))
        self.assertFalse(registry.symbol_exists(tree, "Other.run"))
        self.assertFalse(registry.symbol_exists(tree, "Scan.missing"))


class ModelTests(IsolatedTests):
    def test_same_id_heading_is_required_not_mention_or_longer_id(self) -> None:
        entry = rule(id="S-05", mode="model", level="report", enforced_by=[])
        for text in ("S-05 mentioned", "### S-050 wrong", "### S-05wrong", "# S-05 document title"):
            with self.subTest(text=text):
                self.assertTrue(self.errors([entry], text))
        self.assertEqual(self.errors([entry], "### S-05 naming\n"), [])

    def test_model_block_conflicts_but_report_and_ratchet_are_allowed(self) -> None:
        for level in ("report", "ratchet"):
            self.assertEqual(self.errors([rule(mode="model", level=level, enforced_by=[])], "## S-01 rule"), [])
        self.assertTrue(self.errors([rule(mode="model", enforced_by=[])], "## S-01 rule"))

    def test_headings_inside_fenced_examples_do_not_count(self) -> None:
        text = "```md\n### S-05 fake\n```\n~~~\n## T-05 fake\n~~~\n### C-09 real\n"
        self.assertEqual(registry.model_rule_ids(text), {"C-09"})

    def test_missing_model_document_is_reported(self) -> None:
        entry = rule(mode="model", level="report", enforced_by=[])
        errors = registry.validate_rules([entry], root=self.root)
        self.assertTrue(any("模型复核文档" in error for error in errors))

    def test_invalid_model_id_is_reported_without_type_error(self) -> None:
        self.assertTrue(self.errors([rule(id=[], mode="model", level="report", enforced_by=[])]))


class MatrixTests(IsolatedTests):
    def test_generated_region_preserves_manual_template_and_is_idempotent(self) -> None:
        template = "manual before\n" + matrix.START + "stale" + matrix.END + "\nmanual after\n"
        generated = matrix.update_matrix(template, [rule()])
        self.assertTrue(generated.startswith("manual before\n"))
        self.assertTrue(generated.endswith("\nmanual after\n"))
        self.assertNotIn("stale", generated)
        self.assertEqual(matrix.update_matrix(generated, [rule()]), generated)

    def test_missing_duplicate_and_reversed_markers_are_rejected(self) -> None:
        for text in ("none", matrix.START, matrix.END, matrix.END + matrix.START,
                     matrix.START + matrix.START + matrix.END, matrix.START + matrix.END + matrix.END):
            with self.subTest(text=text), self.assertRaises(ValueError):
                matrix.update_matrix(text, [rule()])

    def test_render_uses_enforced_by_instead_of_legacy_checker(self) -> None:
        generated = matrix.render([rule(checker="obsolete")])
        self.assertIn("check.py::run", generated)
        self.assertNotIn("obsolete", generated)

    def test_render_is_sorted_and_escapes_table_cells(self) -> None:
        first = rule(title="left|right\nnext")
        second = rule(id="S-02")
        generated = matrix.render([second, first])
        self.assertEqual(generated, matrix.render([first, second]))
        self.assertLess(generated.index("S-01"), generated.index("S-02"))
        self.assertIn("left&#124;right next", generated)

    def test_model_and_policy_render_without_fake_automatic_checkpoints(self) -> None:
        generated = matrix.render([rule(mode="model", enforced_by=[]),
                                   rule(id="P-02", mode="policy", enforced_by=[])])
        self.assertIn("MD-files/MODEL_REVIEW_RULES.md::S-01", generated)
        self.assertIn("| — | policy |", generated)

    def test_check_mode_is_read_only_and_generation_fixes_stale_matrix(self) -> None:
        registry_path, matrix_path = self.root / "rules.json", self.root / "matrix.md"
        registry_path.write_text(json.dumps({"rules": [rule()]}), encoding="utf-8")
        original = (matrix.START + "stale" + matrix.END).encode()
        matrix_path.write_bytes(original)
        with patch.multiple(matrix, ROOT=self.root, REGISTRY=registry_path, MATRIX=matrix_path), redirect_stdout(io.StringIO()):
            self.assertEqual(matrix.main(["--check"]), 1)
            self.assertEqual(matrix_path.read_bytes(), original)
            self.assertEqual(matrix.main([]), 0)
            self.assertEqual(matrix.main(["--check"]), 0)

    def test_invalid_registry_does_not_overwrite_matrix(self) -> None:
        registry_path, matrix_path = self.root / "rules.json", self.root / "matrix.md"
        registry_path.write_text(json.dumps({"rules": [rule(enforced_by=[])]}), encoding="utf-8")
        matrix_path.write_text("keep me", encoding="utf-8")
        with patch.multiple(matrix, ROOT=self.root, REGISTRY=registry_path, MATRIX=matrix_path), redirect_stdout(io.StringIO()):
            self.assertEqual(matrix.main([]), 1)
        self.assertEqual(matrix_path.read_text(encoding="utf-8"), "keep me")


class RepositoryTests(unittest.TestCase):
    def test_registry_has_exact_53_rule_universe_and_15_model_rules(self) -> None:
        entries = registry.load_rules(registry.REGISTRY)
        expected = {f"{prefix}-{number:02d}" for prefix, count in
                    (("S", 6), ("T", 8), ("C", 12), ("X", 10), ("D", 5), ("E", 6), ("P", 5), ("H", 1))
                    for number in range(1, count + 1)}
        self.assertEqual({entry["id"] for entry in entries}, expected)
        self.assertEqual(len(entries), 53)
        self.assertEqual(sum(entry["mode"] == "model" for entry in entries), 15)
        self.assertEqual(registry.validate_rules(entries), [])

    def test_requested_checkpoints_are_registered_with_actual_symbols(self) -> None:
        entries = {entry["id"]: entry for entry in registry.load_rules(registry.REGISTRY)}
        expected = {"P-04": "scripts/check_architecture.py::check_redlines",
                    "T-06": "scripts/check_architecture.py::magic_report",
                    "E-04": "scripts/check_data_writes.py::violations",
                    "C-05": "scripts/quality_ast.py::id_generation_lines",
                    "D-05": "scripts/check_docs_refs.py::check_commands",
                    "P-01": "scripts/check_commit_msg.py::validate_message",
                    "E-02": "scripts/ci_local.py::_steps"}
        for rid, checkpoint in expected.items():
            with self.subTest(rid=rid):
                self.assertIn(checkpoint, entries[rid]["enforced_by"])
        self.assertEqual(entries["T-06"]["level"], "report")

    def test_checked_in_matrix_matches_registry(self) -> None:
        original = matrix.MATRIX.read_text(encoding="utf-8")
        entries = registry.load_rules(registry.REGISTRY)
        self.assertEqual(matrix.update_matrix(original, entries), original)

    def test_consistency_cli_succeeds_for_real_registry(self) -> None:
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(registry.main([]), 0)
        self.assertIn("53", output.getvalue())


class CommandTests(IsolatedTests):
    def test_cli_returns_nonzero_for_invalid_json_and_rule_errors(self) -> None:
        path, models = self.root / "registry.json", self.root / "model.md"
        models.write_text("", encoding="utf-8")
        for content in ("{", json.dumps({"rules": [rule(enforced_by=[])]})):
            with self.subTest(content=content), redirect_stdout(io.StringIO()):
                path.write_text(content, encoding="utf-8")
                self.assertEqual(registry.main(["--registry", str(path), "--model-rules", str(models)]), 1)

    def test_cli_reports_missing_files(self) -> None:
        with redirect_stdout(io.StringIO()):
            self.assertEqual(registry.main(["--registry", str(self.root / "missing.json")]), 1)


if __name__ == "__main__":
    unittest.main()
