# ruff: noqa: ANN201
"""Isolated regressions for nearest-rank P95 and repository provenance."""

import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

import scripts.perf_bench as bench


class TestNearestRank(unittest.TestCase):
    def test_boundary_counts_and_original_order(self):
        for count in (1, 2, 12, 20, 50):
            with self.subTest(count=count):
                values = list(reversed(range(1, count + 1)))
                sample = bench.Sample(label="scenario", durations_ms=values.copy())
                self.assertEqual(sample.p95, (95 * count + 99) // 100)
                self.assertEqual(sample.durations_ms, values)

    def test_empty_and_duplicate_samples_keep_numeric_contract(self):
        self.assertEqual(bench.Sample(label="empty").p95, 0.0)
        self.assertEqual(bench.Sample(label="ties", durations_ms=[2.5] * 12).p95, 2.5)


class TestGitCommit(unittest.TestCase):
    def test_clean_revision_uses_source_repository_and_checked_commands(self):
        outputs = [subprocess.CompletedProcess([], 0, "abc1234\n"),
                   subprocess.CompletedProcess([], 0, "")]
        with patch("subprocess.run", side_effect=outputs) as run:
            self.assertEqual(bench.git_commit(), "abc1234")
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args_list[0].args[0],
                         ["git", "rev-parse", "--short", "HEAD"])
        self.assertIn("status", run.call_args_list[1].args[0])
        root = Path(bench.__file__).resolve().parent.parent
        for call in run.call_args_list:
            self.assertEqual(call.kwargs["cwd"], root)
            self.assertTrue(call.kwargs["check"])
            self.assertTrue(call.kwargs["capture_output"])
            self.assertEqual(call.kwargs["timeout"], 10)

    def test_nonzero_exit_does_not_trust_stdout(self):
        failure = subprocess.CalledProcessError(128, ["git"], output="abc1234\n")
        with patch("subprocess.run", side_effect=failure) as run:
            self.assertEqual(bench.git_commit(), "unknown")
        self.assertTrue(run.call_args.kwargs["check"])

    def test_empty_revision_is_unknown(self):
        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, "")):
            self.assertEqual(bench.git_commit(), "unknown")

    def test_dirty_revision_changes_with_worktree_content(self):
        revisions = []
        for diff in (b"first tracked change", b"second tracked change"):
            outputs = [subprocess.CompletedProcess([], 0, "abc1234\n"),
                       subprocess.CompletedProcess([], 0, " M scripts/perf_bench.py\n"),
                       subprocess.CompletedProcess([], 0, diff)]
            with patch("subprocess.run", side_effect=outputs) as run:
                revisions.append(bench.git_commit())
            self.assertEqual(run.call_count, 3)
            command = run.call_args.args[0]
            for option in ("--binary", "--no-ext-diff", "--no-textconv", "HEAD"):
                self.assertIn(option, command)
            self.assertTrue(run.call_args.kwargs["check"])
            self.assertEqual(run.call_args.kwargs["cwd"],
                             Path(bench.__file__).resolve().parent.parent)
        self.assertTrue(all(value.startswith("abc1234-dirty-") for value in revisions))
        self.assertNotEqual(revisions[0], revisions[1])

    def test_untracked_files_do_not_claim_a_reproducible_revision(self):
        outputs = [subprocess.CompletedProcess([], 0, "abc1234\n"),
                   subprocess.CompletedProcess([], 0, "?? new_module.py\n")]
        with patch("subprocess.run", side_effect=outputs):
            self.assertEqual(bench.git_commit(), "unknown")

    def test_errors_in_each_command_return_unknown(self):
        clean_head = subprocess.CompletedProcess([], 0, "abc1234\n")
        dirty_status = subprocess.CompletedProcess([], 0, " M scripts/perf_bench.py\n")
        for prior in ([], [clean_head], [clean_head, dirty_status]):
            for error in (OSError("git unavailable"),
                          subprocess.TimeoutExpired(["git"], 10),
                          subprocess.CalledProcessError(1, ["git"], output="misleading")):
                with self.subTest(stage=len(prior), error=type(error).__name__):  # noqa: SIM117
                    with patch("subprocess.run", side_effect=[*prior, error]):
                        self.assertEqual(bench.git_commit(), "unknown")
