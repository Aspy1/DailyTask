# ruff: noqa: RUF043
"""基准产物的**归档**必须可复核（`PERFORMANCE_WORKFLOW.md` §5「保留原始样本」）。

手册要求"保留原始样本"、"报告记录基准 SHA、环境、命令和结果"。只存汇总
（中位 / P95）不够 —— P95 的秩、最大值、失败分布都在**逐次样本**里，
所以 `archive()` 必须把 `durations_ms` 一起落盘。

这里钉住四件事：

1. `archive()` 写出环境指纹 + 提交号 + 逐次样本；
2. `write_manifest()` 生成"每份产物是干什么的"清单（不留下无人认领的 json）；
3. **仓库里现有的产物**都带 `raw_samples`（报告引用的数字可复核）；
4. 报告里引用的档位在产物里真的存在（50k 缺口不许再出现）。
"""

import json
import math
from pathlib import Path

import pytest

import scripts.perf_bench as bench


def test_measure_can_restore_real_mutation_before_each_iteration(monkeypatch) -> None:
    states = []
    clock_ns = 0

    def prepare() -> None:
        nonlocal clock_ns
        states.append("pending")
        clock_ns += 50_000_000

    def complete() -> None:
        nonlocal clock_ns
        assert states[-1] == "pending"
        states[-1] = "completed"
        clock_ns += 2_000_000

    monkeypatch.setattr(bench.time, "perf_counter_ns", lambda: clock_ns)
    sample = bench.measure(complete, label="complete", repeat=3, warmup=2,
                           before_each=prepare)
    assert states == ["completed"] * 5
    assert sample.durations_ms == [2.0] * 3
    assert sample.failures == 0


@pytest.mark.parametrize(
    ("warmup", "failed_attempts", "expected_attempts", "expected_failures"),
    [(0, (1, 3), 4, 2), (2, (1,), 5, 0)],
)
def test_measure_recovers_after_failures(
    monkeypatch, warmup, failed_attempts, expected_attempts, expected_failures,
) -> None:
    state = "completed"
    starts = []
    clock_ns = 0

    def prepare() -> None:
        nonlocal state, clock_ns
        state = "pending"
        clock_ns += 50_000_000

    def complete() -> None:
        nonlocal state, clock_ns
        starts.append(state)
        assert state == "pending"
        clock_ns += 2_000_000
        if len(starts) in failed_attempts:
            state = "failed"
            raise RuntimeError("injected operation failure")
        state = "completed"

    monkeypatch.setattr(bench.time, "perf_counter_ns", lambda: clock_ns)
    sample = bench.measure(complete, label="complete", repeat=4, warmup=warmup,
                           before_each=prepare)

    assert starts == ["pending"] * expected_attempts
    assert state == "completed"
    assert sample.failures == expected_failures
    assert sample.durations_ms == [2.0] * (4 - expected_failures)


PERF_DATA = Path(__file__).resolve().parent.parent / "dev-logs" / "perf-data"


def _sample(values: list[float], label: str = "demo") -> bench.Sample:
    sample = bench.Sample(label=label)
    sample.durations_ms = values
    return sample


def test_archive_writes_environment_and_raw_samples(tmp_path, monkeypatch) -> None:
    """⭐ 归档必须含：环境指纹、提交号、逐次耗时。"""
    profile = {
        "platform": "test-platform",
        "python": "3.12.9",
        "machine": "test-machine",
        "cpu_count": 7,
        "pyside6": "6.8.2",
        "qt": "6.8.1",
    }
    commit = "abc1234"
    monkeypatch.setattr(bench, "ARTIFACT_DIR", tmp_path)
    monkeypatch.setattr(bench, "machine_profile", lambda: profile.copy())
    monkeypatch.setattr(bench, "git_commit", lambda: commit)
    payload = {"tiers": {"1000": [{"label": "x"}]}}
    samples = {"1000/x": _sample([1.0, 2.0, 3.0])}

    target = bench.archive("demo", payload, samples=samples)
    assert target == tmp_path / "demo.json"
    assert target.is_file()
    document = json.loads(target.read_text(encoding="utf-8"))

    assert document["environment"] == {**profile, "commit": commit}
    assert document["results"] == payload
    raw = document["raw_samples"]["1000/x"]
    assert raw["durations_ms"] == [1.0, 2.0, 3.0]
    assert raw["n"] == 3


def test_archive_survives_without_samples(tmp_path, monkeypatch) -> None:
    """没有逐次样本时也要能写（有些场景只有汇总）。"""
    monkeypatch.setattr(bench, "ARTIFACT_DIR", tmp_path)

    target = bench.archive("bare", {"ok": True})

    document = json.loads(target.read_text(encoding="utf-8"))
    assert "raw_samples" not in document
    assert document["results"] == {"ok": True}


def _assert_manifest_entries(text: str, expected: dict[str, str]) -> None:
    entries = []
    for line in text.splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().split("|")[1:-1]]
        if cells in (["文件", "内容", "提交"], ["---", "---", "---"]):
            continue
        assert len(cells) == 3, f"清单条目必须包含文件、用途和提交：{line}"
        filename, purpose, commit = cells
        assert purpose and commit, f"清单条目缺少用途或提交：{line}"
        entries.append((filename, purpose))
    assert sorted(entries) == sorted(
        (f"`{filename}`", purpose) for filename, purpose in expected.items()
    )


def test_manifest_lists_every_artifact(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(bench, "ARTIFACT_DIR", tmp_path)
    expected = {"alpha.json": "Alpha 基准原始样本", "beta.json": "Beta 对照原始样本"}
    for filename, purpose in expected.items():
        document = {"_note": f"{purpose}。附加说明不属于用途摘要。",
                    "environment": {"commit": "abc1234"}}
        (tmp_path / filename).write_text(json.dumps(document), encoding="utf-8")
    (tmp_path / "notes.txt").write_text("非 JSON 文件不属于产物清单", encoding="utf-8")

    manifest = bench.write_manifest()

    assert manifest == tmp_path / "INDEX.md"
    text = manifest.read_text(encoding="utf-8")
    _assert_manifest_entries(text, expected)
    assert "不要手工编辑" in text


@pytest.mark.parametrize(
    "entries",
    [
        [("alpha.json", "Alpha"), ("beta.json", "Beta"), ("stale.json", "Stale")],
        [("alpha.json", "Alpha"), ("beta.json", "Beta"), ("alpha.json", "Alpha")],
        [("alpha.json", "Alpha")],
        [],
        [("alpha.json", "Alpha"), ("beta.json", "")],
        [("alpha.json", "Beta"), ("beta.json", "Alpha")],
    ],
    ids=["stale", "duplicate", "filename-only-in-prose", "prose-only",
         "missing-purpose", "wrong-purpose"],
)
def test_manifest_entry_check_rejects_invalid_entries(entries) -> None:
    text = "alpha.json 和 beta.json 仅在说明中出现；不要手工编辑。\n"
    text += "| 文件 | 内容 | 提交 |\n|---|---|---|\n"
    text += "\n".join(
        f"| `{filename}` | {purpose} | abc1234 |" for filename, purpose in entries
    )

    with pytest.raises(AssertionError):
        _assert_manifest_entries(text, {"alpha.json": "Alpha", "beta.json": "Beta"})


EXPECTED_ARTIFACTS = {
    "baseline-scenarios.json", "panel-lazy-construction.json",
    "memory-panels.json", "sqlite-comparison.json",
}


def _assert_raw_samples(document: dict, source: str) -> None:
    assert isinstance(document, dict), f"{source}: 产物必须是对象"
    raw = document.get("raw_samples")
    assert isinstance(raw, dict) and raw, f"{source}: raw_samples 必须是非空对象"
    for label, sample in raw.items():
        context = f"{source}/{label}"
        assert isinstance(label, str) and label.strip(), f"{context}: 样本键无效"
        assert isinstance(sample, dict), f"{context}: 样本必须是对象"
        assert {"n", "failures", "durations_ms"} <= set(sample), \
            f"{context}: 缺少样本字段"
        n, failures, values = sample["n"], sample["failures"], sample["durations_ms"]
        assert type(n) is int and n > 0, f"{context}: n 必须是正整数"
        assert type(failures) is int and failures >= 0, \
            f"{context}: failures 必须是非负整数"
        assert isinstance(values, list) and len(values) == n, \
            f"{context}: durations_ms 必须是长度等于 n 的列表"
        assert all(type(value) in (int, float) and math.isfinite(value) and value >= 0
                   for value in values), f"{context}: 样本必须是有限非负数值"


def _assert_sample_coverage(document: dict, source: str) -> None:
    raw, results = document["raw_samples"], document["results"]
    if source == "memory-panels.json":
        expected = {
            f"{caption}·{variant}": results[section][mode]
            for section, caption in (("steady", "稳态"), ("idle", "起点"))
            for mode, variant in (("eager", "全构造"), ("lazy", "首屏延迟"))
        }
        assert set(raw) == set(expected), f"{source}: 内存样本键不完整"
        for key, summary in expected.items():
            assert raw[key]["n"] == summary["rounds"] == len(summary["per_round_mb"]), \
                f"{source}/{key}: 原始样本次数与内存轮次不一致"
        return

    tiers = results["tiers"]
    if source == "sqlite-comparison.json":
        summaries = [row[side] for rows in tiers.values() for row in rows
                     for side in ("baseline", "candidate")]
        assert sorted((sample["n"], sample["failures"]) for sample in raw.values()) == sorted(
            (row["n"], row["failures"]) for row in summaries
        ), f"{source}: 原始样本组数或计数与汇总不一致"
        return

    expected_samples = {}
    for tier, rows in tiers.items():
        if source == "baseline-scenarios.json":
            expected_samples.update((f"{tier}/{row['label']}", row) for row in rows.values())
        else:
            expected_samples.update(
                (f"{tier}/{row['label']}·{variant}", row[side])
                for row in rows for side, variant in
                (("baseline", "全构造"), ("candidate", "首屏延迟"))
            )
    assert set(raw) == set(expected_samples), f"{source}: 原始样本键与场景不一致"
    for key, summary in expected_samples.items():
        assert (raw[key]["n"], raw[key]["failures"]) == (
            summary["n"], summary["failures"]
        ), f"{source}/{key}: 样本计数与场景汇总不一致"


def test_committed_artifacts_carry_raw_samples() -> None:
    """⭐ 预期产物不能缺失，且每份必须带结构完整、可复核的逐次样本。"""
    assert PERF_DATA.is_dir(), f"归档目录不存在：{PERF_DATA}"
    actual = {path.name for path in PERF_DATA.glob("*.json") if path.is_file()}
    assert actual == EXPECTED_ARTIFACTS, \
        f"产物集合不符：缺少 {EXPECTED_ARTIFACTS - actual}，多出 {actual - EXPECTED_ARTIFACTS}"
    for name in sorted(EXPECTED_ARTIFACTS):
        document = json.loads((PERF_DATA / name).read_text(encoding="utf-8"))
        _assert_raw_samples(document, name)
        _assert_sample_coverage(document, name)


@pytest.mark.parametrize(
    "filenames",
    [None, (), ("baseline-scenarios.json",),
     (*sorted(EXPECTED_ARTIFACTS), "unexpected.json")],
    ids=["missing-directory", "empty-directory", "missing-artifacts", "extra-artifact"],
)
def test_committed_artifact_check_rejects_incomplete_layouts(
    tmp_path, monkeypatch, filenames,
) -> None:
    directory = tmp_path / "perf-data"
    if filenames is not None:
        directory.mkdir()
        for name in filenames:
            (directory / name).write_text("{}", encoding="utf-8")
    monkeypatch.setitem(globals(), "PERF_DATA", directory)

    with pytest.raises(AssertionError, match="归档目录不存在|产物集合不符"):
        test_committed_artifacts_carry_raw_samples()


def _raw_document() -> dict:
    return {"raw_samples": {"1000/demo": {
        "n": 2, "failures": 0, "durations_ms": [0, 1.5],
    }}}


@pytest.mark.parametrize("damage", ["key", "tier", "missing", "n", "failures"])
def test_raw_sample_coverage_rejects_summary_mismatches(damage) -> None:
    source = "baseline-scenarios.json"
    document = _raw_document()
    document["results"] = {"tiers": {"1000": {"demo": {
        "label": "demo", "n": 2, "failures": 0,
    }}}}
    _assert_sample_coverage(document, source)
    raw = document["raw_samples"]
    if damage in ("key", "tier"):
        key = "1000/forged" if damage == "key" else "10000/demo"
        raw[key] = raw.pop("1000/demo")
    elif damage == "missing":
        raw.clear()
    else:
        raw["1000/demo"][damage] += 1
    with pytest.raises(AssertionError):
        _assert_sample_coverage(document, source)


@pytest.mark.parametrize("source", ["panel-lazy-construction.json", "sqlite-comparison.json"])
def test_raw_sample_coverage_checks_both_comparison_sides(source) -> None:
    baseline = {"label": "demo", "n": 2, "failures": 0}
    candidate = {"label": "candidate", "n": 3, "failures": 1}
    document = {"results": {"tiers": {"1000": [{
        "label": "demo", "baseline": baseline, "candidate": candidate,
    }]}}, "raw_samples": {
        "1000/demo·全构造": {"n": 2, "failures": 0},
        "1000/demo·首屏延迟": {"n": 3, "failures": 1},
    }}
    _assert_sample_coverage(document, source)
    del document["raw_samples"]["1000/demo·首屏延迟"]
    with pytest.raises(AssertionError):
        _assert_sample_coverage(document, source)


def test_raw_sample_coverage_checks_memory_rounds() -> None:
    expected_keys = ("稳态·全构造", "稳态·首屏延迟", "起点·全构造", "起点·首屏延迟")
    document = {"results": {
        section: {mode: {"rounds": 2, "per_round_mb": [0, 1.5]}
                  for mode in ("eager", "lazy")}
        for section in ("steady", "idle")
    }, "raw_samples": {key: {"n": 2} for key in expected_keys}}
    _assert_sample_coverage(document, "memory-panels.json")
    document["raw_samples"]["稳态·全构造"]["n"] = 1
    with pytest.raises(AssertionError):
        _assert_sample_coverage(document, "memory-panels.json")


def test_raw_sample_check_accepts_complete_samples() -> None:
    document = _raw_document()
    document["raw_samples"]["1000/demo"]["failures"] = 1
    _assert_raw_samples(document, "demo.json")
    assert document["raw_samples"]["1000/demo"]["durations_ms"] == [0, 1.5]


@pytest.mark.parametrize("document", [None, [], {}, {"raw_samples": {}}])
def test_raw_sample_check_rejects_missing_samples(document) -> None:
    with pytest.raises(AssertionError):
        _assert_raw_samples(document, "demo.json")


@pytest.mark.parametrize("raw", [True, "fake", [1], {"fake": True}, {"": {}}])
def test_raw_sample_check_rejects_forged_objects(raw) -> None:
    with pytest.raises(AssertionError):
        _assert_raw_samples({"raw_samples": raw}, "demo.json")


@pytest.mark.parametrize("field", ["n", "failures", "durations_ms"])
def test_raw_sample_check_requires_sample_fields(field) -> None:
    document = _raw_document()
    del document["raw_samples"]["1000/demo"][field]
    with pytest.raises(AssertionError, match="缺少样本字段"):
        _assert_raw_samples(document, "demo.json")


@pytest.mark.parametrize(
    ("field", "value"),
    [("n", value) for value in (True, 2.0, "2", 0, -1, 3)]
    + [("failures", value) for value in (False, 0.0, "0", -1)],
)
def test_raw_sample_check_rejects_invalid_counts(field, value) -> None:
    document = _raw_document()
    document["raw_samples"]["1000/demo"][field] = value
    with pytest.raises(AssertionError):
        _assert_raw_samples(document, "demo.json")


@pytest.mark.parametrize(
    "values",
    [None, "fake", (), [], [float("nan")], [float("inf")], [float("-inf")],
     [-1], [True], ["1.5"], [None]],
    ids=["null", "string", "tuple", "empty", "nan", "inf", "negative-inf",
         "negative", "boolean", "numeric-string", "null-value"],
)
def test_raw_sample_check_rejects_invalid_values(values) -> None:
    document = _raw_document()
    sample = document["raw_samples"]["1000/demo"]
    sample["durations_ms"] = values
    sample["n"] = len(values) if isinstance(values, list) else 2
    with pytest.raises(AssertionError):
        _assert_raw_samples(document, "demo.json")


@pytest.mark.skipif(not PERF_DATA.is_dir(), reason="仓库里没有 perf-data")
def test_committed_artifacts_cover_the_three_tiers() -> None:
    """手册 §1.2 要求三档都测 —— 报告引用的档位必须在产物里找得到。"""
    panel = json.loads((PERF_DATA / "panel-lazy-construction.json")
                       .read_text(encoding="utf-8"))
    baseline = json.loads((PERF_DATA / "baseline-scenarios.json")
                          .read_text(encoding="utf-8"))

    assert {"1000", "10000", "50000"} <= set(panel["results"]["tiers"]), \
        "面板对照缺档位（50k 缺口不许再出现）"
    assert {"1000", "10000", "50000"} <= set(baseline["results"]["tiers"])


@pytest.mark.skipif(not PERF_DATA.is_dir(), reason="仓库里没有 perf-data")
def test_memory_and_decision_inputs_are_archived() -> None:
    """内存与方案 C 决策的输入也必须落盘（报告 §8/§9 引用它们）。"""
    memory = json.loads((PERF_DATA / "memory-panels.json").read_text(encoding="utf-8"))
    sqlite = json.loads((PERF_DATA / "sqlite-comparison.json")
                        .read_text(encoding="utf-8"))

    assert "steady" in memory["results"] and "idle" in memory["results"]
    assert "10000" in sqlite["results"]["tiers"]


REPORT = Path(__file__).resolve().parent.parent / "dev-logs" \
    / "2026-11-23-性能改造对比报告.md"


def _report_text() -> str:
    """读报告并归一化减号：文档用排版减号 `−`，代码格式化出 ASCII `-`。"""
    return REPORT.read_text(encoding="utf-8").replace("\u2212", "-")


@pytest.mark.skipif(not (PERF_DATA / "sqlite-comparison.json").exists(),
                    reason="仓库里没有 perf-data")
def test_report_quotes_the_archived_sqlite_numbers() -> None:
    """⭐ 报告里的数字必须能在归档里找到（否则报告与产物会各自漂移）。

    这条守卫来自一次真实偏差：§3.3 的表格曾引用**上一轮**的测量
    （39.47/98.68 ms），而归档里是 40.93/101.69 ms —— 结论没变，但数字对不上，
    复核的人会以为产物被换过。
    """
    text = _report_text()
    tiers = json.loads((PERF_DATA / "sqlite-comparison.json")
                       .read_text(encoding="utf-8"))["results"]["tiers"]

    missing = []
    for row in tiers["10000"]:
        for key in ("baseline", "candidate"):
            value = f"{row[key]['median_ms']:.2f} ms"
            if value not in text:
                missing.append(f"{row['label']} {key}={value}")
        p95 = f"{row['p95_improvement_pct']:+.1f}%"
        if p95 not in text:
            missing.append(f"{row['label']} P95={p95}")
    assert not missing, f"报告里的数字与归档不一致：{missing}"


@pytest.mark.skipif(not (PERF_DATA / "memory-panels.json").exists(),
                    reason="仓库里没有 perf-data")
def test_report_quotes_the_archived_memory_numbers() -> None:
    text = _report_text()
    memory = json.loads((PERF_DATA / "memory-panels.json")
                        .read_text(encoding="utf-8"))["results"]

    missing = []
    for section in ("steady", "idle"):
        part = memory[section]
        for key in ("eager", "lazy"):
            value = f"{part[key]['private_commit_mb']} MiB"
            if value not in text:
                missing.append(f"{section}.{key}={value}")
        delta = f"{part['delta_mb']:+.1f} MiB"
        if delta not in text:
            missing.append(f"{section}.delta={delta}")
    assert not missing, f"报告里的内存数字与归档不一致：{missing}"


@pytest.mark.skipif(not (PERF_DATA / "panel-lazy-construction.json").exists(),
                    reason="仓库里没有 perf-data")
def test_report_quotes_the_archived_panel_numbers() -> None:
    """三档面板表里的数字也必须对得上（50k 缺口关闭后新加的）。"""
    text = _report_text()
    tiers = json.loads((PERF_DATA / "panel-lazy-construction.json")
                       .read_text(encoding="utf-8"))["results"]["tiers"]

    missing = []
    for tier in ("1000", "10000", "50000"):
        for row in tiers[tier]:
            value = f"{row['baseline']['median_ms']:.2f} ms"
            if value not in text:
                missing.append(f"{tier} {row['label']} base={value}")
    assert not missing, f"报告里的面板数字与归档不一致：{missing}"
