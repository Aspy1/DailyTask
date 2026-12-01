# ruff: noqa: PLR0913
"""工程规范门禁自身的守卫（`scripts/check_quality.py`）。

两层保证：
1. **探测器真的能探测** —— 用合成代码验证每个检查项，避免"门禁永远绿"的假象；
2. **当前仓库真的干净** —— `evaluate()` 无违规，且 baseline 不落后于现状。
"""

import ast
import json
from pathlib import Path

import pytest

import scripts.check_quality as cq

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def quality_root(monkeypatch, tmp_path) -> Path:
    for root in cq.CHECK_ROOTS:
        (tmp_path / root).mkdir()
    monkeypatch.setattr(cq, "ROOT", tmp_path)
    return tmp_path


# ── 1. 探测器有效性 ─────────────────────────────────────────
def test_silent_swallow_detects_named_exception() -> None:
    """ruff S110 漏检具名异常，这里必须能抓到。"""
    handler = ast.parse("try:\n    pass\nexcept (ValueError, TypeError):\n    pass\n").body[0].handlers[0]
    assert cq._is_pass_only(handler.body) is True


def test_silent_swallow_scans_named_exceptions(quality_root: Path) -> None:
    source = quality_root / "src" / "handlers.py"
    source.write_text(
        "try:\n    action()\nexcept (ValueError, TypeError):\n    pass\n"
        "try:\n    action()\nexcept RuntimeError:\n    recover()\n"
        "try:\n    action()\nexcept KeyError:\n    pass\n",
        encoding="utf-8",
    )
    assert cq.check_silent_swallow() == ["src/handlers.py:3", "src/handlers.py:11"]


def test_silent_swallow_ignores_real_handler() -> None:
    handler = ast.parse("try:\n    pass\nexcept ValueError:\n    print('x')\n").body[0].handlers[0]
    assert cq._is_pass_only(handler.body) is False


def test_id_ast_matches_len_plus_one_in_id_context() -> None:
    assert cq.id_generation_lines('x = f"c_{len(courses) + 1:03d}"') == [1]
    assert cq.id_generation_lines('item_id = len(items) + 1') == [1]
    assert cq.id_generation_lines('x = next_id("c", ids)') == []
    assert cq.id_generation_lines('count = len(items) + 1') == []


def test_id_generation_scans_only_id_assignments(quality_root: Path) -> None:
    source = quality_root / "src" / "ids.py"
    source.write_text(
        "count = len(items) + 1\n"
        "item_id = len(items) + 1\n"
        'safe_id = next_id("c", ids)\n'
        'label = f"c_{len(courses) + 1:03d}"\n'
        'note = "item_id = len(items) + 1"\n'
        "# item_id = len(items) + 1\n",
        encoding="utf-8",
    )
    assert cq.check_id_generation() == ["src/ids.py:2", "src/ids.py:4"]


def test_decl_violations_flags_oversized_class() -> None:
    src = "class Big:\n" + "    x = 1\n" * 500
    over = cq._decl_violations(ast.parse(src), "synthetic.py")
    assert any(k.startswith("class:Big@") for k in over)


def test_decl_violations_respects_class_limit_boundary() -> None:
    limit = cq.LIMITS["class"]
    within = "class Boundary:\n" + "    x = 1\n" * (limit - 1)
    oversized = within + "    x = 1\n"
    assert cq._decl_violations(ast.parse(within), "boundary.py") == {}
    assert cq._decl_violations(ast.parse(oversized), "boundary.py") == {
        "class:Boundary@boundary.py": limit + 1,
    }


def test_token_name_regex_flags_raw_color_names() -> None:
    assert cq.BAD_TOKEN_RE.match("red")
    assert cq.BAD_TOKEN_RE.match("yellow")
    assert not cq.BAD_TOKEN_RE.match("state_danger")


def test_token_names_scans_resource_name_boundaries(quality_root: Path) -> None:
    source = quality_root / "design" / "tokens.json"
    source.parent.mkdir()
    source.write_text(json.dumps({"colors": {
        "light": dict.fromkeys((
            "red", "green", "yellow", "orange", "blue", "purple",
            "red_alert", "yellowish", "infrared", "border_blue", "state_danger",
        ), "fixture"),
        "dark": {"blue": "fixture", "state_warning": "fixture", "blueberry": "fixture"},
    }}), encoding="utf-8")
    assert cq.check_token_names() == [
        "colors.dark.blue",
        "colors.light.blue",
        "colors.light.green",
        "colors.light.orange",
        "colors.light.purple",
        "colors.light.red",
        "colors.light.yellow",
    ]


def test_log_helpers_detect_module_logger_calls() -> None:
    assert cq._is_logging_call(ast.parse("logger.info('x')").body[0].value) is True
    assert cq._is_logging_call(ast.parse("logging.warning('x')").body[0].value) is True
    assert cq._is_logging_call(ast.parse("print('x')").body[0].value) is False
    # 非模块级 logger（如 self.logger）不在契约内
    assert cq._is_logging_call(ast.parse("self.logger.info('x')").body[0].value) is False


@pytest.mark.parametrize(("call", "is_module_logger"), [
    ("logger.info('x')", True),
    ("logging.warning('x')", True),
    ("log.error('x')", True),
    ("print('x')", False),
    ("self.logger.info('x')", False),
])
def test_log_rules_scan_exception_handlers(quality_root: Path, call: str, is_module_logger: bool) -> None:
    source = quality_root / "src" / "handler_logs.py"
    source.write_text(
        "try:\n    action()\nexcept ValueError:\n" + f"    {call}\n",
        encoding="utf-8",
    )
    assert cq.check_log_sole_statement() == (["src/handler_logs.py:4"] if is_module_logger else [])
    assert cq.check_log_embedded() == []

    source.write_text(
        "try:\n    action()\nexcept ValueError:\n" + f"    result = {call}\n",
        encoding="utf-8",
    )
    assert cq.check_log_sole_statement() == []
    assert cq.check_log_embedded() == (
        ["src/handler_logs.py:4 日志调用嵌在表达式里"] if is_module_logger else []
    )


def test_child_blocks_returns_if_branches() -> None:
    node = ast.parse("if x:\n    a()\nelse:\n    b()\n").body[0]
    assert len(cq._child_blocks(node)) == 2
    blocks = cq._child_blocks(node)
    assert blocks[0] is node.body
    assert blocks[1] is node.orelse


@pytest.mark.parametrize(("source_text", "expected"), [
    ('a = tr("面板标题")', 0),
    ('b = "裸中文"', 1),
    ('a = tr("面板标题")\nb = "裸中文"', 1),
    ('a = tr("面板标题")\nb = "裸中文"\nc = "另一个中文"\nd = "English"', 2),
])
def test_unwrapped_chinese_ignores_tr_arguments(tmp_path: Path, source_text: str, expected: int) -> None:
    """`tr("中文")` 的实参不算"未国际化"。"""
    source = tmp_path / "unwrapped_chinese.py"
    source.write_text(source_text, encoding="utf-8")
    assert cq._count_cn_in_file(source) == expected


# ── 2. 当前仓库状态 ─────────────────────────────────────────
def test_repository_passes_quality_gate() -> None:
    rep = cq.evaluate(with_tools=False)
    assert rep.failures == [], "\n".join(rep.failures)


def test_absolute_rules_are_clean() -> None:
    assert cq.check_silent_swallow() == []
    assert cq.check_id_generation() == []
    assert cq.check_log_embedded() == []
    assert cq.check_top_level() == []
    assert cq.check_secret_not_tracked() == []


def test_new_secrets_are_detected_against_baseline(monkeypatch, tmp_path) -> None:
    """`SECRETS` 是**只读比对**：基线之外的发现必须报出来。

    注意不能用 `detect-secrets scan --baseline X` —— 那个语义是"**更新**基线"
    （退出码恒 0，等于没检查），而且会写脏工作区。
    这里用合成扫描结果测**比对逻辑**（真实全仓扫描由 CI 的门禁步骤负责）。
    """
    baseline = tmp_path / ".secrets.baseline"
    baseline.write_text(json.dumps({"results": {
        "known.py": [{"hashed_secret": "h1", "type": "Secret Keyword", "line_number": 1}]},
    }), encoding="utf-8")
    monkeypatch.setattr(cq, "SECRETS_BASELINE", baseline)
    monkeypatch.setattr(cq, "run_secrets_scan", lambda: {"results": {
        "known.py": [{"hashed_secret": "h1", "type": "Secret Keyword", "line_number": 1}],
        "new.py": [{"hashed_secret": "h2", "type": "Secret Keyword", "line_number": 3}],
    }})
    baseline_before = baseline.read_bytes()
    assert cq.check_new_secrets() == ["new.py:3 (Secret Keyword)"]
    assert baseline.read_bytes() == baseline_before


@pytest.mark.parametrize(("filename", "hashed_secret", "secret_type", "expected"), [
    pytest.param("known.py", "h1", "T", [], id="line-number-drift-is-known"),
    pytest.param("other.py", "h1", "T", ["other.py:9 (T)"], id="same-hash-new-file-is-new"),
    pytest.param("known.py", "h2", "T", ["known.py:9 (T)"], id="new-hash-same-file-is-new"),
    pytest.param("known.py", "h1", "Other", [], id="type-change-is-known"),
])
def test_secrets_check_uses_file_and_hash_identity(
    monkeypatch, tmp_path, filename: str, hashed_secret: str, secret_type: str, expected: list[str],
) -> None:
    """发现身份是（文件路径、哈希）；行号和类型不参与基线匹配。"""
    baseline = tmp_path / ".secrets.baseline"
    baseline.write_text(json.dumps({"results": {
        "known.py": [{"hashed_secret": "h1", "type": "T", "line_number": 1}]}}),
        encoding="utf-8")
    monkeypatch.setattr(cq, "SECRETS_BASELINE", baseline)
    monkeypatch.setattr(cq, "run_secrets_scan", lambda: {"results": {
        filename: [{"hashed_secret": hashed_secret, "type": secret_type, "line_number": 9}]}})
    assert cq.check_new_secrets() == expected


@pytest.mark.parametrize(("available", "expected_state", "diagnostic", "summary"), [
    pytest.param(False, cq.UNAVAILABLE, "无法执行（未安装）", "1 项检查无法执行", id="missing-tool"),
    pytest.param(True, cq.VIOLATION, "违规：扫描结果不可信（输出无法解析）", "1 项违规", id="invalid-output"),
])
def test_secrets_check_reports_unavailable_tool(
    monkeypatch, capsys, available: bool, expected_state: str, diagnostic: str, summary: str,
) -> None:
    """工具未安装 → `UNAVAILABLE`；结果不可信 → `VIOLATION`；严格 CLI 均退出 1。"""
    monkeypatch.setattr(cq, "_console_script", lambda name: Path("detect-secrets") if available else None)

    def gone() -> None:
        raise cq.ToolUnavailable("输出无法解析")

    monkeypatch.setattr(cq, "run_secrets_scan", gone)
    rep = cq.Report()
    cq.report_secrets(rep)
    assert rep.outcome("SECRETS") == expected_state

    # 隔离其他检查，确保严格 CLI 仅因本例的 SECRETS 状态拒绝放行。
    monkeypatch.setattr(cq, "evaluate", lambda: rep)
    assert cq.main(["--strict"]) == 1
    captured = capsys.readouterr()
    assert f"SECRETS    {diagnostic}" in captured.out
    assert summary in captured.out
    assert "✓ 全部通过" not in captured.out
    assert captured.err == ""


def test_baseline_is_not_behind_current_state() -> None:
    """baseline 只允许"比现状多"（已修好但没划掉），不允许"比现状少"（会漏防）。"""
    baseline = json.loads((ROOT / "scripts" / "quality_baseline.json").read_text(encoding="utf-8"))
    current_sizes = cq.check_sizes()
    missing = set(current_sizes) - set(baseline.get("sizes", {}))
    assert not missing, f"这些超限项不在 baseline 里，会漏防: {sorted(missing)}"
    assert set(cq.check_token_names()) <= set(baseline.get("token_names", []))
    # i18n 存量**按文件**记账（2026-10-19 审查：只记总数会放过"这里少一处、那里多一处"）
    base_cn = baseline.get("ui_chinese_literals")
    if isinstance(base_cn, dict):
        current = cq.count_ui_chinese_literals_by_file()
        assert set(current) <= set(base_cn), \
            f"这些文件不在 baseline 里，会漏防: {sorted(set(current) - set(base_cn))}"
        for path, count in current.items():
            assert count <= base_cn[path], \
                f"{path} 的未国际化中文字面量超出 baseline: {count} > {base_cn[path]}"
    else:
        assert cq.count_ui_chinese_literals() <= (base_cn or 0)


def test_i18n_baseline_rejects_same_total_count_transfer(monkeypatch, capsys) -> None:
    """两个已有文件一增一减时，总量不变也必须被严格模式拒绝。"""
    baseline = {"src/ui/first.py": 2, "src/ui/second.py": 2}
    current = {"src/ui/first.py": 3, "src/ui/second.py": 1}
    assert set(current) == set(baseline)
    assert sum(current.values()) == sum(baseline.values())

    rep = cq.Report()
    cq.report_i18n(rep, current, baseline)
    assert rep.outcome("I18N") == cq.VIOLATION
    assert rep.failures == ["I18N src/ui/first.py=3"]

    monkeypatch.setattr(cq, "evaluate", lambda: rep)
    assert cq.main(["--strict"]) == 1
    captured = capsys.readouterr()
    assert "src/ui/first.py" in captured.out
    assert "✓ 全部通过" not in captured.out
    assert captured.err == ""
