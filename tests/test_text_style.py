"""文案风格门禁的纯函数自检；不读真实目录。"""

import json

from scripts import check_text_style as style


def test_clean_button_passes() -> None:
    assert style.scan_text("btn.export", "导出账单") == []


def test_deictic_and_button_sentence_are_flagged() -> None:
    rules = {rule for rule, _ in style.scan_text("hint", "点击这里，上传到这里")}
    assert "DEICTIC" in rules
    assert "BUTTON-SENTENCE" in rules


def test_symbol_as_word_is_flagged() -> None:
    assert {rule for rule, _ in style.scan_text("status", "已同步 ✓")} == {"SYMBOL-WORD"}


def test_officialese_and_leak_are_flagged() -> None:
    assert {rule for rule, _ in style.scan_text("err", "尚未保存，请稍后重试")} >= {
        "OFFICIALESE"}
    assert {rule for rule, _ in style.scan_text("demo", "后端还没接，先用 Mock")} == {
        "LEAK"}


def test_tooltip_length_is_checked_by_key() -> None:
    value = "很长的提示" * 7
    rules = {rule for rule, _ in style.scan_text("panel.tooltip_long", value)}
    assert "TOOLTIP-LONG" in rules
    assert not {rule for rule, _ in style.scan_text("panel.title", value)}


def test_scan_catalogs_reads_shards_and_reports_duplicates(tmp_path) -> None:
    (tmp_path / "a.json").write_text(
        json.dumps({"a.btn": "导出账单到本地文件", "a.hint": "点击这里"}, ensure_ascii=False),
        encoding="utf-8")
    (tmp_path / "b.json").write_text(
        json.dumps({"b.btn": "导出账单到本地文件"}, ensure_ascii=False), encoding="utf-8")
    problems, duplicates, _ = style.scan_catalogs(tmp_path)
    assert any("DEICTIC|a.hint" in item for item in problems)
    assert any(item.startswith("导出账单到本地文件|") for item in duplicates)


def _catalog(tmp_path) -> object:
    (tmp_path / "a.json").write_text(
        json.dumps({"btn.ok": "保存"}, ensure_ascii=False), encoding="utf-8")
    return tmp_path


def test_cli_write_baseline_then_strict_passes(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(style, "CATALOG_DIR", _catalog(tmp_path))
    monkeypatch.setattr(style, "BASELINE", tmp_path / "baseline.json")
    assert style.main(["--write-baseline"]) == 0
    assert style.main(["--strict"]) == 0


def test_cli_strict_fails_on_new_violation(tmp_path, monkeypatch) -> None:
    catalog = _catalog(tmp_path)
    (catalog / "b.json").write_text(
        json.dumps({"hint": "点击这里"}, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(style, "CATALOG_DIR", catalog)
    monkeypatch.setattr(style, "BASELINE", tmp_path / "baseline.json")
    (tmp_path / "baseline.json").write_text(
        json.dumps({"version": 1, "items": []}), encoding="utf-8")
    assert style.main(["--strict"]) == 1


def test_cli_strict_fails_on_stale_baseline(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(style, "CATALOG_DIR", _catalog(tmp_path))
    monkeypatch.setattr(style, "BASELINE", tmp_path / "baseline.json")
    (tmp_path / "baseline.json").write_text(
        json.dumps({"version": 1, "items": ["DEICTIC|old|点击"]}), encoding="utf-8")
    assert style.main(["--strict"]) == 1
