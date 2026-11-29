# ruff: noqa: ANN201, ANN202, PLR0913
"""Panel benchmark navigation and invalid-sample regressions; host validation required."""

import json
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scripts import perf_panel_bench as panel

KEYS = ("schedule", "tasks", "exams", "daily", "routines",
        "study", "expenses", "inventory", "meals", "settings")


class _Workspace:
    def __init__(self) -> None:
        self._panel_map = {key: index for index, key in enumerate(KEYS)}
        self._slots = {}
        self.current = "schedule"
        self.transitions = []
        self._stack = SimpleNamespace(
            currentIndex=lambda: self._panel_map[self.current],
        )

    def switch_to(self, key):
        self.transitions.append((self.current, key))
        self.current = key


@pytest.fixture
def workspace(monkeypatch):
    ws = _Workspace()
    monkeypatch.setattr(panel, "_prepare", lambda _tier: None)
    monkeypatch.setattr(panel, "_build_workspace", lambda _lazy, _prepared: ws)
    return ws


@pytest.mark.parametrize("lazy", [False, True])
def test_each_hot_return_starts_on_another_page(workspace, lazy):
    sample = panel.measure_repeat_switch(lazy, repeat=2)

    assert sample.n == 2
    assert sample.failures == 0
    returns = [source for source, target in workspace.transitions[1:] if target == "tasks"]
    assert returns and set(returns) == {"schedule"}
    assert workspace.current == "tasks"
    assert "热切回作业" in sample.label


@pytest.mark.parametrize("lazy", [False, True])
def test_all_panels_include_construction_and_visit_every_key(workspace, lazy):
    sample = panel.measure_all_panels(lazy, repeat=2)

    assert sample.n == 2
    assert sample.failures == 0
    assert {target for _source, target in workspace.transitions} == set(KEYS)
    assert workspace.current == "settings"
    assert "构造并全页就绪" in sample.label


def test_silent_navigation_failure_is_not_a_success(workspace, monkeypatch, capsys):
    def silent_tasks(key):
        if key != "tasks":
            workspace.current = key

    monkeypatch.setattr(workspace, "switch_to", silent_tasks)

    sample = panel.measure_all_panels(True, repeat=2)

    assert sample.n == 0
    assert sample.failures == 2
    assert "tasks" in capsys.readouterr().err


def test_unconstructed_target_is_not_ready(workspace, capsys):
    workspace._slots["tasks"] = object()

    sample = panel.measure_all_panels(True, repeat=2)

    assert sample.n == 0
    assert sample.failures == 2
    assert "tasks" in capsys.readouterr().err


@pytest.mark.parametrize("difference", ["missing", "extra"])
def test_navigation_coverage_mismatch_fails_the_sample(workspace, difference, capsys):
    if difference == "missing":
        del workspace._panel_map["tasks"]
    else:
        workspace._panel_map["new_panel"] = len(KEYS)

    sample = panel.measure_all_panels(True, repeat=2)

    assert sample.n == 0
    assert sample.failures == 2
    assert "coverage" in capsys.readouterr().err


@pytest.fixture
def benchmark_stubs(monkeypatch, sandbox, qapp):
    compare = Mock(wraps=panel.bench.compare)
    archive = Mock(return_value=sandbox / "archive.json")
    monkeypatch.setattr(panel.bench, "compare", compare)
    monkeypatch.setattr(panel.bench, "machine_profile", lambda: {})
    monkeypatch.setattr(panel.bench, "git_commit", lambda: "test-revision")
    monkeypatch.setattr(panel.bench, "archive", archive)
    monkeypatch.setattr(panel.bench, "write_manifest", lambda: sandbox / "INDEX.md")
    output = sandbox / "panel-report.json"
    monkeypatch.setattr(sys, "argv", ["perf_panel_bench.py", "--json", str(output)])
    return SimpleNamespace(compare=compare, archive=archive, output=output)


@pytest.mark.parametrize(
    ("base_values", "base_failures", "cand_values", "cand_failures"),
    [([], 2, [], 2), ([], 2, [1.0, 2.0], 0), ([1.0, 2.0], 0, [], 2),
     ([1.0], 1, [1.0, 2.0], 0), ([1.0, 2.0], 0, [1.0], 1),
     ([1.0], 0, [1.0, 2.0], 0)],
)
def test_invalid_samples_are_archived_without_comparison(
    monkeypatch, benchmark_stubs, capsys,
    base_values, base_failures, cand_values, cand_failures,
):
    base = panel.bench.Sample("scenario", base_values, base_failures)
    cand = panel.bench.Sample("scenario", cand_values, cand_failures)
    monkeypatch.setattr(panel, "SCENARIOS", (
        (lambda lazy, _repeat, _tier: cand if lazy else base, 2),
    ))

    assert panel.main() == 1

    benchmark_stubs.compare.assert_not_called()
    benchmark_stubs.archive.assert_called_once()
    samples = benchmark_stubs.archive.call_args.kwargs["samples"]
    assert list(samples.values()) == [base, cand]
    payload = json.loads(benchmark_stubs.output.read_text(encoding="utf-8"))
    assert payload["tiers"] == {"200": []}
    assert "改善 中位" not in capsys.readouterr().out


def test_successful_samples_keep_comparison_and_zero_exit(monkeypatch, benchmark_stubs):
    base = panel.bench.Sample("scenario", [4.0, 6.0])
    cand = panel.bench.Sample("scenario", [2.0, 3.0])
    monkeypatch.setattr(panel, "SCENARIOS", (
        (lambda lazy, _repeat, _tier: cand if lazy else base, 2),
    ))

    assert panel.main() == 0

    benchmark_stubs.compare.assert_called_once_with(base, cand)
    benchmark_stubs.archive.assert_called_once()
    payload = json.loads(benchmark_stubs.output.read_text(encoding="utf-8"))
    row = payload["tiers"]["200"][0]
    assert row["median_improvement_pct"] == 50.0
    assert row["baseline"]["n"] == row["candidate"]["n"] == 2


def test_one_invalid_scenario_makes_the_entire_run_fail(monkeypatch, benchmark_stubs):
    base = panel.bench.Sample("valid", [4.0, 6.0])
    cand = panel.bench.Sample("valid", [2.0, 3.0])
    failed = panel.bench.Sample("failed", [], 2)
    monkeypatch.setattr(panel, "SCENARIOS", (
        (lambda lazy, _repeat, _tier: cand if lazy else base, 2),
        (lambda _lazy, _repeat, _tier: failed, 2),
    ))

    assert panel.main() == 1

    benchmark_stubs.compare.assert_called_once_with(base, cand)
    samples = benchmark_stubs.archive.call_args.kwargs["samples"]
    assert len(samples) == 4
    assert sum(sample.failures for sample in samples.values()) == 4
    payload = json.loads(benchmark_stubs.output.read_text(encoding="utf-8"))
    assert len(payload["tiers"]["200"]) == 1
