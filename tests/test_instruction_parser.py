"""指令执行器契约：在内存执行、逐条隔离、**不触碰 Model**（CODE_STANDARDS Q-B2）。

`execute` 现在只接受 commands（不再接收 dm/settings）：
数据重载与信号由主线程的 AIService 负责；若签名被改回，本测试会立刻失败。
"""

import pytest

from src.services.ai_service import InstructionParser


def test_execute_runs_in_process(sandbox) -> None:
    out = InstructionParser.execute(["python scripts/actions.py status"])
    assert len(out) == 1
    assert "tasks=" in out[0]


def test_execute_isolates_errors_per_command(sandbox) -> None:
    out = InstructionParser.execute([
        "python scripts/actions.py definitely_not_a_command",
        "python scripts/actions.py status",
    ])
    assert len(out) == 2
    assert "unknown action" in out[0].lower()
    assert "tasks=" in out[1]          # 前一条失败不影响后一条


def test_execute_isolates_raised_errors_per_command(sandbox, monkeypatch) -> None:
    commands = [
        "python scripts/actions.py definitely_not_a_command",
        "python scripts/actions.py status",
    ]
    calls: list[str] = []

    def fake_run_in_process(command: str) -> str:
        calls.append(command)
        if command == commands[0]:
            raise RuntimeError("controlled executor failure")
        return "controlled status success"

    monkeypatch.setattr("scripts.actions.run_in_process", fake_run_in_process)

    out = InstructionParser.execute(commands)

    assert calls == commands
    assert len(out) == 2
    assert "error" in out[0].lower()
    assert "controlled executor failure" in out[0]
    assert out[1] == "controlled status success"


# ── 回复解析：截断容忍（2026-10-16 实测踩到）─────────────────

def test_parse_reads_complete_block() -> None:
    """同一允许块保留所有合法行的顺序与引号，不执行 argparse。"""
    text = ("好的，我来导入。\n```sh\n"
            'python scripts/actions.py add_course --name "算法 导论" --day 1 --weeks "1-16" --slots "1-2"\n'
            "\n"
            "# 接下来导入第二门课程。\n"
            "下面是第二门课程。\n"
            'python scripts/actions.py add_course --name "线性 代数" --day 2 --weeks "1-16" --slots "3-4"\n'
            "最后检查导入结果。\n"
            "python scripts/actions.py status\n"
            "```\n导入命令已列出。\n")
    expected = [
        'python scripts/actions.py add_course --name "算法 导论" --day 1 --weeks "1-16" --slots "1-2"',
        'python scripts/actions.py add_course --name "线性 代数" --day 2 --weeks "1-16" --slots "3-4"',
        "python scripts/actions.py status",
    ]
    assert InstructionParser.parse(text) == expected
    result = InstructionParser.parse_result(text)
    assert result.commands == expected
    assert result.dropped_invalid == ["下面是第二门课程。", "最后检查导入结果。"]


def test_parse_ignores_later_blocks() -> None:
    """当前合同每轮只接受第一个允许块，不合并后续合法块。"""
    text = ("```sh\n"
            "python scripts/actions.py status\n"
            "```\n另一个代码块不属于本轮允许范围。\n"
            "```bash\n"
            'python scripts/actions.py lookup_item --name "笔记本"\n'
            "```\n")
    assert InstructionParser.parse(text) == ["python scripts/actions.py status"]
    result = InstructionParser.parse_result(text)
    assert result.commands == ["python scripts/actions.py status"]
    assert result.blocks == 2
    assert result.dropped_blocks == 1
    assert result.dropped_invalid == []


@pytest.mark.parametrize(
    ("tail", "keep_tail"),
    [
        pytest.param(
            'python scripts/actions.py add_course --name "课程3" --day 3 --weeks "1-16" --slots "5-6"',
            True,
            id="complete-tail",
        ),
        pytest.param(
            'python scripts/actions.py add_course --name "课程3" --day 3 --weeks "1-16" --slots "5-',
            True,
            id="unclosed-quote-tail",
        ),
        pytest.param(
            'python scripts/actions.py add_course --name "课程3" --day 3 --weeks "1-16" --slots',
            True,
            id="missing-argument-value-tail",
        ),
        pytest.param(
            "python scripts/actions.py",
            False,
            id="missing-action-tail",
        ),
    ],
)
def test_parse_keeps_complete_lines_when_reply_is_truncated(
    tail: str, keep_tail: bool,
) -> None:
    """没有收尾围栏时，完整前缀的顺序、引号和所有参数必须原样保留。

    解析层只检查命令形态，不运行 shlex/argparse：未闭引号或缺参数值的尾行
    仍原样交给执行层校验；缺少动作名的尾行则由解析层拒绝。
    """
    complete_prefix = [
        'python scripts/actions.py add_course --name "课程1" --day 1 --weeks "1-16" --slots "1-2"',
        'python scripts/actions.py add_course --name "课程2" --day 2 --weeks "1-16" --slots "3-4"',
    ]
    truncated = "```sh\n" + "\n".join([*complete_prefix, tail])
    expected = [*complete_prefix, tail] if keep_tail else complete_prefix

    assert InstructionParser.parse(truncated) == expected
    result = InstructionParser.parse_result(truncated)
    assert result.commands == expected
    assert result.dropped_invalid == ([] if keep_tail else [tail])


def test_parse_ignores_prose_without_script_call() -> None:
    assert InstructionParser.parse("请提供课程名称、时间、周次，我来帮你导入。") == []
    assert InstructionParser.parse("```sh\nls -la\n```") == []


def test_parse_accepts_other_fence_labels() -> None:
    """模型常写 ```bash / ```shell —— 只认 ```sh 会让命令整段失效。

    （2026-10-17 用户报"AI 回复了奇怪的代码"：模型用了非 sh 围栏，
    命令没执行、代码还漏到聊天里。）
    """
    assert InstructionParser.parse("```bash\npython scripts/actions.py status\n```") \
        == ["python scripts/actions.py status"]
    assert InstructionParser.parse("```shell\npython scripts/actions.py status\n```") \
        == ["python scripts/actions.py status"]


def test_strip_code_blocks_hides_any_fence() -> None:
    from src.services.ai_service import _strip_code_blocks

    assert _strip_code_blocks("好的\n```bash\ncmd\n```") == "好的"
    assert _strip_code_blocks("```shell\ncmd\n```") == ""
    assert _strip_code_blocks("```sh\ncmd\n```") == ""


def test_looks_truncated_detects_unclosed_fence() -> None:
    from src.services.ai_service import _looks_truncated

    assert _looks_truncated("```sh\ncmd") is True
    assert _looks_truncated("```sh\ncmd\n```") is False
    assert _looks_truncated("普通文本") is False


# ── 超时与空回复 ────────────────────────────────────────────

def test_provider_sets_request_timeout() -> None:
    """不能沿用 SDK 默认的 10 分钟：端点卡住时用户会干等且毫无提示。"""
    from src.services.ai_service import AI_REQUEST_TIMEOUT, DeepSeekProvider

    provider = DeepSeekProvider("sk-test", "https://example.invalid/v1")
    assert provider._client.timeout == AI_REQUEST_TIMEOUT
    assert AI_REQUEST_TIMEOUT <= 180


def test_empty_reply_surfaces_a_hint(qapp, tmp_path) -> None:
    """空回复不能静默（界面一片空白 = 用户以为 AI 没反应）。"""
    from src.services.ai_service import AIService
    from src.services.data_manager import DataManager
    from src.services.settings_manager import SettingsManager

    settings = SettingsManager(tmp_path / "settings.ini")
    settings.load()
    dm = DataManager(tmp_path)
    dm._reload_timer.stop()        # 不留运行中的定时器（见 conftest 的清理说明）
    svc = AIService(settings, dm)
    seen: list[str] = []
    svc.response_received.connect(seen.append)

    svc._on_response("")
    assert seen and seen[0].strip(), "空回复必须给出可读提示"
