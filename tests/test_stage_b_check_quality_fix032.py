# ruff: noqa: ANN201
# 说明：四家复盘自动生成的回归测试；先保证行为覆盖，注解/参数数量后续统一补。
"""Regression coverage for fix-032; execution requires the host environment."""

import json

import pytest

import scripts.check_quality as cq


@pytest.fixture
def gate_tree(tmp_path, monkeypatch):
    for root in cq.CHECK_ROOTS:
        (tmp_path / root).mkdir()
    (tmp_path / "src" / "ui").mkdir()
    design = tmp_path / "design"
    design.mkdir()
    (design / "tokens.json").write_text(
        json.dumps({"colors": {"light": {"surface": "value"}}}), encoding="utf-8")
    baseline = tmp_path / "quality_baseline.json"
    baseline.write_text(json.dumps({
        "sizes": {}, "token_names": [], "ui_chinese_literals": {}, "log_sole_statement": 0,
    }), encoding="utf-8")
    monkeypatch.setattr(cq, "ROOT", tmp_path)
    monkeypatch.setattr(cq, "UI_DIR", tmp_path / "src" / "ui")
    monkeypatch.setattr(cq, "UI_EXTRA_FILES", ())
    monkeypatch.setattr(cq, "BASELINE_FILE", baseline)
    monkeypatch.setattr(cq, "data_write_violations", lambda root: [])
    monkeypatch.setattr(cq, "check_redlines", lambda root: [])
    monkeypatch.setattr(cq, "magic_report", lambda root: [])
    monkeypatch.setattr(cq, "report_git_checks", lambda rep: None)
    return tmp_path


def test_missing_required_root_is_unavailable(gate_tree) -> None:
    (gate_tree / "src" / "ui").rmdir()
    (gate_tree / "src").rmdir()
    with pytest.raises(cq.ToolUnavailable, match="src"):
        list(cq.iter_py())
    rep = cq.evaluate(with_tools=False)
    for tag in ("SIZE", "SILENT", "ID-GEN", "LOG-STRIP", "LOG-ONLY"):
        assert rep.outcome(tag) == cq.UNAVAILABLE


def test_non_directory_root_is_unavailable(gate_tree) -> None:
    root = gate_tree / "not_a_directory"
    root.write_text("value", encoding="utf-8")
    with pytest.raises(cq.ToolUnavailable, match="not_a_directory"):
        list(cq.iter_py((root.name,)))


def test_overlapping_roots_yield_each_source_once(gate_tree) -> None:
    first = gate_tree / "src" / "a.py"
    first.write_text("value = 1\n", encoding="utf-8")
    nested = gate_tree / "src" / "nested"
    nested.mkdir()
    second = nested / "b.py"
    second.write_text("value = 2\n", encoding="utf-8")
    cache = nested / "__pycache__"
    cache.mkdir()
    (cache / "ignored.py").write_text("value = 3\n", encoding="utf-8")
    assert list(cq.iter_py(("src", "src/nested", "src/../src"))) == [first, second]


@pytest.mark.parametrize("check", ["check_sizes", "check_silent_swallow"])
def test_source_checks_reject_syntax_errors(gate_tree, check) -> None:
    source = gate_tree / "src" / "broken.py"
    source.write_text("def broken(:\n", encoding="utf-8")
    with pytest.raises(cq.ToolUnavailable, match=r"src/broken\.py:1"):
        getattr(cq, check)()


def test_silent_swallow_still_detects_named_handlers(gate_tree) -> None:
    source = gate_tree / "src" / "handler.py"
    source.write_text("try:\n    work()\nexcept ValueError:\n    pass\n", encoding="utf-8")
    assert cq.check_silent_swallow() == ["src/handler.py:3"]


def test_i18n_parse_failure_cannot_be_counted_as_zero(gate_tree) -> None:
    source = gate_tree / "src" / "ui" / "broken.py"
    source.write_text("def broken(:\n", encoding="utf-8")
    with pytest.raises(cq.ToolUnavailable, match=r"src/ui/broken\.py:1"):
        cq._count_cn_in_file(source)
    with pytest.raises(cq.ToolUnavailable, match=r"src/ui/broken\.py:1"):
        cq.count_ui_chinese_literals_by_file()


def test_i18n_parse_failure_preserves_baseline(gate_tree, monkeypatch) -> None:
    source = gate_tree / "src" / "ui" / "broken.py"
    source.write_text("def broken(:\n", encoding="utf-8")
    original = cq.BASELINE_FILE.read_bytes()
    monkeypatch.setattr(cq, "check_sizes", dict)
    with pytest.raises(cq.ToolUnavailable, match=r"src/ui/broken\.py:1"):
        cq.write_baseline()
    assert cq.BASELINE_FILE.read_bytes() == original


def test_i18n_valid_source_keeps_existing_exclusions(gate_tree) -> None:
    source = gate_tree / "src" / "ui" / "valid.py"
    source.write_text(
        '"""说明"""\ntitle = "裸中文"\nwrapped = tr("翻译")\n'
        'logger.info("日志")\nmapping = {"键名": "value"}\n', encoding="utf-8")
    assert cq._count_cn_in_file(source) == 1


def test_parse_failures_are_reported_and_fail_strict_mode(gate_tree, monkeypatch, capsys) -> None:
    source = gate_tree / "src" / "ui" / "broken.py"
    source.write_text("def broken(:\n", encoding="utf-8")
    monkeypatch.setattr(cq, "check_id_generation", list)
    rep = cq.evaluate(with_tools=False)
    assert rep.failures == []
    for tag in ("SIZE", "SILENT", "LOG-STRIP", "LOG-ONLY", "I18N"):
        assert rep.outcome(tag) == cq.UNAVAILABLE
    assert "src/ui/broken.py:1" in rep.render()
    monkeypatch.setattr(cq, "evaluate", lambda: rep)
    assert cq.main(["--strict"]) == 1
    assert "无法执行" in capsys.readouterr().out


@pytest.mark.parametrize("tokens", [
    {"colors": {"light": []}}, {"colors": {"light": None}},
    {"colors": []}, {"colors": None}, {}, [],
])
def test_invalid_color_structure_is_unavailable(gate_tree, tokens) -> None:
    (gate_tree / "design" / "tokens.json").write_text(json.dumps(tokens), encoding="utf-8")
    with pytest.raises(cq.ToolUnavailable, match="colors"):
        cq.check_token_names()
    assert cq.evaluate(with_tools=False).outcome("TOKEN-NAME") == cq.UNAVAILABLE


def test_valid_color_groups_keep_token_name_checks(gate_tree) -> None:
    tokens = {"colors": {"dark": {"blue": "value", "badge_radius": "value", "surface": "value"}}}
    (gate_tree / "design" / "tokens.json").write_text(json.dumps(tokens), encoding="utf-8")
    assert cq.check_token_names() == ["colors.dark.badge_radius", "colors.dark.blue"]
