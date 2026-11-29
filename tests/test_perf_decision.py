"""方案 C 的**决策判据**必须可复核（`PERFORMANCE_WORKFLOW.md` §3.4）。

手册要求"试验前先为主要指标定预算……再决定是否实装"。这条规则如果只写在报告里，
下次换个数据就能得出相反结论；所以把判据本身钉成测试：

1. 预算表覆盖手册点名的四类操作；
2. `judge()` 的语义正确（改善阈值 vs 允许劣化阈值是两个方向）；
3. 用**本次实测**的 10k 数据得出一致结论：整体切换不批准、仅切写入批准；
4. 少一项指标时**不批准**（缺证据不能当通过）。

这里的“本次实测”专指归档的历史 10k 样本，不表示当前性能。
"""

import json
import math
from pathlib import Path

import pytest

import scripts.perf_sqlite_decision as decision


def _rows(**overrides: float) -> list[dict]:
    """构造 `perf_sqlite_bench` 形状的行（可逐项覆盖 P95 改善值）。"""
    base = {
        "单条完成": 100.0, "分页 100 条": 98.8,
        "按学期列表": -158.2, "批量导入": -32.9,
    }
    base.update(overrides)
    return [{"label": f"{key}·JSON", "median_improvement_pct": value,
             "p95_improvement_pct": value}
            for key, value in base.items()]


@pytest.mark.parametrize(
    ("p95", "median", "approved"),
    [(30.0, -100.0, True), (-30.0, 100.0, False)],
)
def test_decision_uses_p95_instead_of_median(
    p95: float, median: float, approved: bool,
) -> None:
    rows = _rows(**{"按学期列表": 25.0, "批量导入": 30.0})
    write_row = next(row for row in rows if row["label"] == "单条完成·JSON")
    write_row["p95_improvement_pct"] = p95
    write_row["median_improvement_pct"] = median

    verdict = decision.decide(rows)
    write_result = next(
        item for item in verdict["results"] if item["indicator"] == "单条完成 P95"
    )

    assert write_result["improvement_pct"] == p95
    assert write_result["pass"] is approved
    assert verdict["full_switch_approved"] is approved
    assert verdict["write_only_approved"] is approved


def test_budgets_cover_the_four_documented_operations() -> None:
    keys = {key for _label, key, _allowed, _note in decision.BUDGETS}

    assert keys == {"单条完成", "分页 100 条", "按学期列表", "批量导入"}
    expected_budgets = {
        "单条完成": 20.0,
        "分页 100 条": 0.0,
        "按学期列表": -20.0,
        "批量导入": -20.0,
    }
    assert len(decision.BUDGETS) == len(keys) == len(expected_budgets) == 4
    assert {
        key: allowed for _label, key, allowed, _note in decision.BUDGETS
    } == expected_budgets


def test_judge_direction_is_correct() -> None:
    """唯一方向：`improvement_pct >= 下限`（改善为正、变慢为负）。

    语义统一成"最低改善百分比"，所以：
      +20 要求至少改善 20%；0 要求持平或更快；-20 允许最多慢 20%。
    """
    assert decision.judge(100.0, 20.0) is True       # 改善 100% 满足"≥20%"
    assert decision.judge(10.0, 20.0) is False       # 只改善 10%，不满足"≥20%"
    assert decision.judge(0.0, 0.0) is True          # 持平满足"不许变慢"
    assert decision.judge(-1.0, 0.0) is False        # 变慢 1%，违反"不许变慢"
    assert decision.judge(-10.0, -20.0) is True      # 慢 10%，仍在"最多慢 20%"内
    assert decision.judge(-30.0, -20.0) is False     # 慢 30%，超出预算


@pytest.mark.parametrize("budget", [20.0, 0.0, -20.0])
def test_judge_includes_threshold_and_checks_nearest_floats(budget: float) -> None:
    assert decision.judge(budget, budget) is True
    assert decision.judge(math.nextafter(budget, -math.inf), budget) is False
    assert decision.judge(math.nextafter(budget, math.inf), budget) is True


def test_measured_data_rejects_a_full_switch() -> None:
    """⭐ 本次实测：2/4 达标 → 整体切换不批准，但仅切写入批准。"""
    verdict = decision.decide(_rows())

    assert verdict["full_switch_approved"] is False
    assert verdict["passed"] == 2 and verdict["total"] == 4
    assert verdict["write_only_approved"] is True

    # 固定的历史快照只验证决策规则，不是当前性能测量。
    assert len(verdict["results"]) == 4
    assert {
        item["indicator"]: (
            item["improvement_pct"], item["budget_pct"], item["pass"], item["note"],
        )
        for item in verdict["results"]
    } == {
        "单条完成 P95": (
            100.0, 20.0, True, "重负载下作业操作至少改善 20%（手册示例）",
        ),
        "分页 100 条 P95": (98.8, 0.0, True, "不许变慢（分页是高频只读操作）"),
        "全量列表 P95": (-158.2, -20.0, False, "最多允许慢 20%"),
        "批量导入 P95": (-32.9, -20.0, False, "最多允许慢 20%"),
    }


def test_a_clean_sweep_would_approve_the_full_switch() -> None:
    """反向用例：四项都达标时判据必须给出"批准"（判据不是永远说不）。"""
    verdict = decision.decide(_rows(**{"按学期列表": 25.0, "批量导入": 30.0}))

    assert verdict["full_switch_approved"] is True
    assert verdict["passed"] == verdict["total"] == 4
    assert verdict["write_only_approved"] is True
    assert len(verdict["results"]) == 4
    assert all(item["pass"] is True for item in verdict["results"])
    assert {
        item["indicator"]: (
            item["improvement_pct"], item["budget_pct"], item["note"],
        )
        for item in verdict["results"]
    } == {
        "单条完成 P95": (
            100.0, 20.0, "重负载下作业操作至少改善 20%（手册示例）",
        ),
        "分页 100 条 P95": (98.8, 0.0, "不许变慢（分页是高频只读操作）"),
        "全量列表 P95": (25.0, -20.0, "最多允许慢 20%"),
        "批量导入 P95": (30.0, -20.0, "最多允许慢 20%"),
    }


@pytest.mark.parametrize(
    ("operation", "p95", "failed_indicator", "write_only"),
    [
        ("单条完成", 19.99, "单条完成 P95", False),
        ("分页 100 条", -0.01, "分页 100 条 P95", True),
        ("按学期列表", -20.01, "全量列表 P95", True),
        ("批量导入", -20.01, "批量导入 P95", True),
    ],
)
def test_one_failed_indicator_rejects_the_full_switch(
    operation: str, p95: float, failed_indicator: str, write_only: bool,
) -> None:
    rows = _rows(**{"按学期列表": 25.0, "批量导入": 30.0})
    row = next(item for item in rows if item["label"] == f"{operation}·JSON")
    row["p95_improvement_pct"] = p95

    verdict = decision.decide(rows)

    assert verdict["full_switch_approved"] is False
    assert verdict["write_only_approved"] is write_only
    assert verdict["passed"] == 3 and verdict["total"] == 4
    assert len(verdict["results"]) == 4
    assert [
        item["indicator"] for item in verdict["results"] if not item["pass"]
    ] == [failed_indicator]
    failed = next(item for item in verdict["results"] if not item["pass"])
    assert failed["improvement_pct"] == p95


def test_missing_indicator_counts_as_not_approved() -> None:
    """少一项指标 → 不批准（缺证据 ≠ 通过）。"""
    rows = [r for r in _rows() if not r["label"].startswith("批量导入")]
    verdict = decision.decide(rows)

    assert verdict["full_switch_approved"] is False
    missing = next(r for r in verdict["results"] if r["indicator"] == "批量导入 P95")
    assert missing["pass"] is False and "没有测到" in missing["note"]
    assert missing["measured"] is None
    assert missing["improvement_pct"] is None
    assert missing["budget_pct"] == -20.0
    assert verdict["passed"] == 2 and verdict["total"] == 4
    assert verdict["write_only_approved"] is True


@pytest.mark.parametrize(
    ("operation", "indicator", "budget", "write_only"),
    [
        ("单条完成", "单条完成 P95", 20.0, False),
        ("分页 100 条", "分页 100 条 P95", 0.0, True),
        ("按学期列表", "全量列表 P95", -20.0, True),
        ("批量导入", "批量导入 P95", -20.0, True),
    ],
)
def test_each_missing_indicator_is_reported_from_a_clean_sweep(
    operation: str, indicator: str, budget: float, write_only: bool,
) -> None:
    rows = [
        row for row in _rows(**{"按学期列表": 25.0, "批量导入": 30.0})
        if row["label"] != f"{operation}·JSON"
    ]

    verdict = decision.decide(rows)

    assert verdict["full_switch_approved"] is False
    assert verdict["write_only_approved"] is write_only
    assert verdict["passed"] == 3 and verdict["total"] == 4
    assert len(verdict["results"]) == 4
    assert {
        item["indicator"] for item in verdict["results"] if item["pass"]
    } == {"单条完成 P95", "分页 100 条 P95", "全量列表 P95", "批量导入 P95"} - {indicator}
    missing = next(item for item in verdict["results"] if item["indicator"] == indicator)
    assert missing == {
        "indicator": indicator,
        "measured": None,
        "improvement_pct": None,
        "budget_pct": budget,
        "pass": False,
        "note": f"没有测到「{operation}」",
    }


def test_empty_measurements_report_all_missing_indicators() -> None:
    verdict = decision.decide([])

    assert verdict["full_switch_approved"] is False
    assert verdict["write_only_approved"] is False
    assert verdict["passed"] == 0 and verdict["total"] == 4
    assert len(verdict["results"]) == 4
    expected = {
        "单条完成 P95": (20.0, "单条完成"),
        "分页 100 条 P95": (0.0, "分页 100 条"),
        "全量列表 P95": (-20.0, "按学期列表"),
        "批量导入 P95": (-20.0, "批量导入"),
    }
    assert {item["indicator"] for item in verdict["results"]} == set(expected)
    for item in verdict["results"]:
        budget, operation = expected[item["indicator"]]
        assert item == {
            "indicator": item["indicator"],
            "measured": None,
            "improvement_pct": None,
            "budget_pct": budget,
            "pass": False,
            "note": f"没有测到「{operation}」",
        }


@pytest.mark.parametrize("field", ["label", "p95_improvement_pct"])
def test_missing_required_measurement_field_is_rejected(field: str) -> None:
    rows = _rows(**{"按学期列表": 25.0, "批量导入": 30.0})
    row = next(item for item in rows if item["label"] == "单条完成·JSON")
    del row[field]

    with pytest.raises(KeyError) as error:
        decision.decide(rows)

    assert error.value.args == (field,)


@pytest.mark.parametrize("empty", [False, True])
def test_missing_measurements_can_be_rendered(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    empty: bool,
) -> None:
    rows = [] if empty else [
        row for row in _rows(**{"按学期列表": 25.0, "批量导入": 30.0})
        if row["label"] != "单条完成·JSON"
    ]
    payload_path = tmp_path / "benchmark.json"
    payload_path.write_text(json.dumps({"tiers": {"10000": rows}}), encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["perf_sqlite_decision.py", str(payload_path)])
    monkeypatch.setattr("sys.stdout.reconfigure", lambda **_options: None, raising=False)

    assert decision.main() == 0
    report = capsys.readouterr().out

    assert report.count("未测") == (4 if empty else 1)
    assert report.count("没有测到") == (4 if empty else 1)
    assert "没有测到「单条完成」" in report
    assert "整体切换：不批准" in report
    assert "仅切写入：不批准" in report
    assert f"{0 if empty else 3}/4" in report
    for indicator in ("单条完成 P95", "分页 100 条 P95", "全量列表 P95", "批量导入 P95"):
        assert indicator in report


def test_real_benchmark_output_matches_the_report() -> None:
    """用归档的原始输出复核一遍（报告与判据不许漂）。

    数据来自 `scripts/perf_sqlite_bench.py` 的归档（`perf-data/sqlite-comparison.json`）。
    """
    payload_path = (Path(__file__).resolve().parent.parent
                    / "dev-logs" / "perf-data" / "sqlite-comparison.json")
    if not payload_path.exists():
        pytest.skip("未附基准输出（可选产物）")

    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    rows = payload["results"]["tiers"]["10000"]
    verdict = decision.decide(rows)

    assert verdict["full_switch_approved"] is False
    assert verdict["write_only_approved"] is True
    # 原始样本也必须归档（手册 §5：可复核中位/P95/尾部）
    assert payload.get("raw_samples"), "归档里没有逐次样本"
