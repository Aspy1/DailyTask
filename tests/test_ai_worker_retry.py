"""AIWorker 的「没反应」自愈：空回复重试、截断分批。

2026-10-16 用户报"模型连续返回空内容、没有自动分批处理"：
- 空回复（`finish_reason=length`，推理把输出预算吃光）在旧代码里等于**直接结束**，
  界面只剩空白；
- 截断检测只看代码围栏，空回复（0 个围栏）压根不算"截断" → 分批逻辑从不触发。
现在两条路都会**要求模型继续**，最多续到 5 轮上限。
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from helpers import read_json, run

from src.services.ai_service import (
    AIWorker,
    _claims_done,
    _continuation_nudge,
    _looks_truncated,
)

TASK_CMD = 'python scripts/actions.py add_task --title "背包问题" --due 2026-10-20'


class _StubProvider:
    """按非空脚本逐轮返回文本；将请求序列化为不随消息列表变化的快照。"""

    def __init__(self, replies: list[str]) -> None:
        self._replies = replies
        self.calls: list[dict] = []

    def chat(self, system_prompt: str, messages: list[dict], model: str,
             max_tokens: int, temperature: float) -> str:
        if not self._replies:
            raise ValueError("_StubProvider requires at least one scripted reply")
        self.calls.append({
            "max_tokens": max_tokens,
            "messages": len(messages),
            "system_prompt": system_prompt,
            "model": model,
            "temperature": temperature,
            "messages_snapshot": json.dumps(messages, ensure_ascii=False, sort_keys=True),
        })
        idx = min(len(self.calls) - 1, len(self._replies) - 1)
        return self._replies[idx]


def _run(replies: list[str], settings=None) -> tuple[_StubProvider, list]:
    """同步调用 QObject worker.run；instr 保留原指令槽位并追加完整显示正文。"""
    provider = _StubProvider(replies)
    worker = AIWorker(provider=provider, model="stub", system_prompt="s",
                      messages=[{"role": "user", "content": "记个作业"}],
                      settings=settings)
    results: list = []
    worker.finished_with_instructions.connect(lambda t, i: results.append(("instr", i, t)))
    worker.finished.connect(lambda t: results.append(("text", t)))
    worker.error.connect(lambda e: results.append(("error", e)))
    worker.run()
    return provider, results


def test_stub_provider_rejects_empty_script() -> None:
    provider = _StubProvider([])
    with pytest.raises(ValueError, match="at least one scripted reply"):
        provider.chat("system", [], "model", 1024, 0.3)
    assert provider.calls == []


def test_stub_provider_snapshots_full_request() -> None:
    provider = _StubProvider(["first reply", "last reply"])
    messages = [{"role": "user", "content": [{"type": "text", "text": "original"}]}]
    assert provider.chat("system", messages, "model", 1024, 0.7) == "first reply"
    messages[0]["content"][0]["text"] = "changed"
    messages.append({"role": "assistant", "content": "later"})
    assert provider.chat("next system", messages, "next model", 2048, 0.2) == "last reply"
    assert provider.chat("next system", messages, "next model", 2048, 0.2) == "last reply"

    first, second, third = provider.calls
    assert json.loads(first["messages_snapshot"]) == [
        {"role": "user", "content": [{"type": "text", "text": "original"}]},
    ]
    assert isinstance(first["messages_snapshot"], str)
    assert (first["system_prompt"], first["model"], first["max_tokens"],
            first["temperature"], first["messages"]) == ("system", "model", 1024, 0.7, 1)
    assert json.loads(second["messages_snapshot"]) == messages
    assert (second["system_prompt"], second["model"], second["max_tokens"],
            second["temperature"], second["messages"]) == ("next system", "next model", 2048, 0.2, 2)
    assert second == third


def test_run_recorder_retains_signal_names_and_complete_payloads(qapp, monkeypatch) -> None:
    """只测同步记录器的连线和载荷；不把它当成工作线程生命周期测试。"""
    commands = [TASK_CMD]

    def emit_results(worker) -> None:
        worker.finished_with_instructions.emit("instruction body", commands)
        worker.finished.emit("plain body")
        worker.error.emit("error body")

    monkeypatch.setattr(AIWorker, "run", emit_results)
    provider, results = _run(["unused"])
    assert results == [
        ("instr", commands, "instruction body"),
        ("text", "plain body"),
        ("error", "error body"),
    ]
    assert provider.calls == []


# ── 续跑判定 ────────────────────────────────────────────────

def test_continuation_nudge_cases() -> None:
    assert _continuation_nudge("", False), "空回复要重来"
    assert _continuation_nudge("   \n ", False), "只有空白也算空"
    assert _continuation_nudge("", False, empty_retries=1) is None, "空回复只重试一次"
    assert _continuation_nudge(" \n\t ", False, empty_retries=1) is None, "空白回复耗尽后停止"
    assert _continuation_nudge("   ", False, empty_retries=2) is None, "空白回复不能绕过重试上限"
    empty_nudge = _continuation_nudge("", False)
    assert empty_nudge is not None and "```sh 命令块" in empty_nudge
    assert "每轮最多 8 条" in empty_nudge, "空回复提示要保留命令格式和批次上限"
    assert _continuation_nudge("```sh\ncmd", True), "截断要分批继续"
    truncated_nudge = _continuation_nudge("```sh\ncmd", True)
    assert truncated_nudge is not None and "被输出上限截断" in truncated_nudge
    assert "每轮最多 8 条命令" in truncated_nudge, "截断提示要保留分批协议"
    # 正常提问（模型在要信息）**不**续跑，否则会把问题刷 5 遍
    assert _continuation_nudge("请提供课程名称与周次", False) is None


def test_has_write_cmd_distinguishes_reads() -> None:
    """判定"有没有写"只看命令名；⚠ 记账类（add_location）不算用户可见效果。"""
    from src.services.ai_service import _has_write_cmd

    assert _has_write_cmd(["python scripts/actions.py lookup_item --name x"]) is False
    assert _has_write_cmd(["python scripts/actions.py add_item --name x"]) is True
    assert _has_write_cmd(["python scripts/actions.py add_location --name 柜子1"]) is False
    assert _has_write_cmd([]) is False


@pytest.mark.parametrize(("commands", "expected"), [
    (["python scripts/actions.py lookup_item --name x",
      "python scripts/actions.py add_item --name x"], True),
    (["python scripts/actions.py add_location --name x",
      "python scripts/actions.py lookup_item --name x"], False),
    (["python scripts/actions.py lookup_item --name add_item"], False),
    (["python scripts/actions.py custom_action --name add_item"], True),
])
def test_has_write_cmd_classifies_mixed_batches_by_command_name(commands: list[str],
                                                                 expected: bool) -> None:
    from src.services.ai_service import _has_write_cmd

    assert _has_write_cmd(commands) is expected


def test_repeat_nudge_ladder() -> None:
    """⚠ §13.4 桩测试（**不经过模型**）：同一批命令重复且无效果 → 告知 → 收束。"""
    from src.services.ai_loop_guards import repeat_nudge

    assert repeat_nudge({"k": 1}, "k", False) is None, "第一次不算重复"
    assert "已经执行过一次" in (repeat_nudge({"k": 2}, "k", False) or ""), "第二次要告知"
    assert "不要再发它" in (repeat_nudge({"k": 3}, "k", False) or ""), "第三次要收束"
    assert repeat_nudge({"k": 9}, "k", True) is None, "有效果就不该干预"
    assert repeat_nudge({}, "k", False) is None, "未见指纹不能触发重复提示"
    assert repeat_nudge({"other": 9}, "k", False) is None, "其他指纹的次数不能串入"
    assert repeat_nudge({"k": 1, "other": 9}, "k", False) is None
    assert "不要再发它" in (repeat_nudge({"k": 4}, "k", False) or "")
    assert "不要再发它" in (repeat_nudge({"k": 9}, "k", False) or "")
    assert repeat_nudge({"k": 2}, "k", True) is None
    assert repeat_nudge({"k": 3}, "k", True) is None


def test_worker_counts_repeated_batches_per_fingerprint_and_stops(qapp, sandbox,
                                                                  monkeypatch) -> None:
    """隔离命令执行边界，核对真实循环的分指纹计数、回喂和五轮收尾。"""
    from unittest.mock import Mock

    from src.services import ai_service
    from src.services.ai_loop_guards import repeat_nudge

    status = "python scripts/actions.py status"
    lookup = "python scripts/actions.py lookup_item --name x"
    commands = [status, status, lookup, status, status]
    execute = Mock(return_value=ai_service.ai_guard.BatchResult())
    repeat_spy = Mock(wraps=repeat_nudge)
    monkeypatch.setattr(ai_service.ai_guard, "run_batch", execute)
    monkeypatch.setattr(ai_service, "repeat_nudge", repeat_spy)

    provider, events = _run([f"```sh\n{command}\n```" for command in commands]
                            + ["unused sixth reply"])

    assert len(provider.calls) == 5, "无效果的重复命令必须在五轮上限收尾"
    assert [call.args[0] for call in execute.call_args_list] == [
        [command] for command in commands]
    assert repeat_spy.call_count == 5
    assert repeat_spy.call_args.args == ({status: 4, lookup: 1}, status, False)
    feedback = [json.loads(call["messages_snapshot"])[-1]["content"]
                for call in provider.calls[1:]]
    assert [("已经执行过一次" in text, "不要再发它" in text) for text in feedback] == [
        (False, False), (True, False), (False, False), (False, True),
    ]
    assert len(events) == 1
    assert events[0][:2] == ("instr", commands)
    assert "可能没记全" in events[0][2]


def test_finish_reports_partial_completion_quantitatively(qapp) -> None:
    """⚠ §9.3：部分完成要**量化**（"1/3 没生效"），不能是散文（"有些失败"）。"""
    from src.services.ai_service import AIWorker

    worker = AIWorker(None, "m", "", [], None, None)
    seen: list[str] = []
    worker.finished_with_instructions.connect(lambda t, _i: seen.append(t))
    events: list = []
    worker.finished_with_instructions.connect(lambda t, i: events.append(("instr", i, t)))
    worker.finished.connect(lambda t: events.append(("text", t)))
    worker.error.connect(lambda e: events.append(("error", e)))

    worker._finish(["c1", "c2", "c3"], wrote_data=False, display="记好了",
                   write_failures=["c2"], ok_count=2, finished_normally=False)
    assert seen and "1/3" in seen[-1], f"要说清几比几：{seen}"
    assert "没有生效" in seen[-1]
    assert len(seen) == 1, "每次收尾只能发射一次指令完成信号"
    assert events == [("instr", ["c1", "c2", "c3"], seen[0])]

    seen.clear()
    events.clear()
    worker._finish(["c1"], wrote_data=False, display="记好了", ok_count=0,
                   finished_normally=False)
    assert seen and "可能没记全" in seen[-1], "被轮次/时限切断要说明"
    assert len(seen) == 1, "第二次收尾也必须独立且唯一"
    assert events == [("instr", ["c1"], seen[0])]


@pytest.mark.parametrize(("commands", "display", "expected_kind"), [
    (["c1"], "", "instr"),
    ([], "plain reply", "text"),
    ([], "", "error"),
])
def test_finish_emits_exactly_one_terminal_signal(qapp, commands: list[str],
                                                 display: str, expected_kind: str) -> None:
    from src.services.ai_service import _EMPTY_REPLY_NOTE

    worker = AIWorker(None, "m", "", [])
    events: list = []
    worker.finished_with_instructions.connect(lambda t, i: events.append(("instr", i, t)))
    worker.finished.connect(lambda t: events.append(("text", t)))
    worker.error.connect(lambda e: events.append(("error", e)))

    worker._finish(commands, wrote_data=True, display=display)

    expected = {"instr": ("instr", commands, "已完成"),
                "text": ("text", display), "error": ("error", _EMPTY_REPLY_NOTE)}
    assert events == [expected[expected_kind]]


def test_worker_accumulates_write_counts_across_rounds(qapp, sandbox, monkeypatch) -> None:
    """用隔离回执经过真实循环累计统计；查询不计入写命令分母。"""
    from unittest.mock import Mock

    from src.services import ai_guard, ai_verify

    commands = [TASK_CMD, "python scripts/actions.py lookup_item --name x",
                "python scripts/actions.py add_task --title second --due 2026-10-20",
                "python scripts/actions.py add_item --name rejected"]
    results = ["OK first", "OK lookup", "OK second", "ERROR rejected"]
    states = [ai_verify.VERIFIED, ai_verify.UNVERIFIED, ai_verify.VERIFIED, ai_verify.FAILED]
    runs = [ai_guard.CommandRun(command, result=result,
                               verdict=ai_guard.Verdict(state, result), executed=True)
            for command, result, state in zip(commands, results, states, strict=True)]
    execute = Mock(side_effect=[ai_guard.BatchResult(runs[:2]), ai_guard.BatchResult(runs[2:])])
    monkeypatch.setattr(ai_guard, "run_batch", execute)
    replies = ["```sh\n" + "\n".join(batch) + "\n```"
               for batch in (commands[:2], commands[2:])]

    provider, events = _run([*replies, "处理结果如下。"])

    assert len(provider.calls) == 3
    assert [call.args[0] for call in execute.call_args_list] == [commands[:2], commands[2:]]
    assert len(events) == 1
    assert events[0][:2] == ("instr", commands)
    assert "1/3 条写命令没有生效" in events[0][2]
    assert events[0][2].count("1/3 条写命令") == 1
    assert commands[-1] in events[0][2]
    assert "可能没记全" not in events[0][2]


def test_finish_warns_when_claiming_without_data_change(qapp) -> None:
    """⭐ 汇报权归代码：模型说"已记录"但**数据没变** → 必须明确警告，不许像成功。"""
    from src.services.ai_service import AIWorker

    worker = AIWorker(None, "m", "", [], None, None)
    seen: list[str] = []
    worker.finished_with_instructions.connect(lambda t, _i: seen.append(t))
    worker.finished.connect(seen.append)      # 无命令时走这条
    events: list = []
    worker.finished_with_instructions.connect(lambda t, i: events.append(("instr", i, t)))
    worker.finished.connect(lambda t: events.append(("text", t)))
    worker.error.connect(lambda e: events.append(("error", e)))

    worker._finish(["python x"], wrote_data=False, display="已记录：牙膏 1 瓶",
                   write_failures=["python scripts/actions.py add_item --name x"])
    assert seen and "没有生效" in seen[-1], "命令失败要如实告知"
    assert events == [("instr", ["python x"], seen[0])]

    seen.clear()
    events.clear()
    worker._finish(["python x"], wrote_data=False, display="已记录：牙膏 1 瓶")
    assert seen and "没有任何改动" in seen[-1], "写了命令却没变也要警告"
    assert events == [("instr", ["python x"], seen[0])]

    seen.clear()
    events.clear()
    worker._finish([], wrote_data=False, display="已完成：扑克牌已收拾好")
    assert seen and "没有任何改动" in seen[-1], "一条命令都没发却说做了，也要警告"
    assert events == [("text", seen[0])]

    seen.clear()
    events.clear()
    worker._finish(["python scripts/actions.py lookup_item --name x"], wrote_data=False,
                   display="柜子2 里有：绿色洗面奶")
    assert seen and "没有任何改动" not in seen[-1], "纯查询不该报警告"
    assert seen == ["柜子2 里有：绿色洗面奶"]
    assert events == [("instr", ["python scripts/actions.py lookup_item --name x"], seen[0])]


def _run_final_text(replies: list[str]) -> tuple[_StubProvider, list]:
    """同步跑真实循环，返回提供方及保留通道、指令和最终正文的事件。"""
    provider = _StubProvider(replies)
    worker = AIWorker(provider=provider, model="stub", system_prompt="s",
                      messages=[{"role": "user", "content": "记一下"}], settings=None)
    events: list = []
    worker.finished_with_instructions.connect(lambda t, i: events.append(("instr", i, t)))
    worker.finished.connect(lambda t: events.append(("text", t)))
    worker.error.connect(lambda e: events.append(("error", e)))
    worker.run()
    return provider, events


def test_final_text_recorder_preserves_channels_and_payloads(qapp, monkeypatch) -> None:
    """记录器本身不得把错误、纯文本和带指令完成事件混为一谈。"""
    def emit_results(worker) -> None:
        worker.finished_with_instructions.emit("instruction body", [TASK_CMD])
        worker.finished.emit("plain body")
        worker.error.emit("error body")

    monkeypatch.setattr(AIWorker, "run", emit_results)
    provider, events = _run_final_text(["unused"])

    assert isinstance(provider, _StubProvider)
    assert provider.calls == []
    assert events == [
        ("instr", [TASK_CMD], "instruction body"),
        ("text", "plain body"),
        ("error", "error body"),
    ]


# 一定失败的命令：数量为负 → `actions.py` 校验层直接拒（不写任何文件）
BAD_CMD = 'python scripts/actions.py add_item --name "纸巾" --quantity -1'


def test_run_reports_failed_writes_when_model_stops_on_its_own(qapp, sandbox) -> None:
    """⭐ R1 回归：**模型自己收尾**（这轮没命令）时，累计的写失败也必须出现在最终文本里。

    原来 `_handle_no_instructions()` 直接 emit + return ✗ —— 绕过了 `_finish()`，
    于是"命令报错"这件事在"模型自己说完了"这条路上**完全报不出来** ✗
    （用户看到的就是模型那句"已记录" ✓）。
    """
    assert run("add_item --name existing --quantity 2").startswith("OK")
    before = {name: read_json(sandbox, name) for name in ("inventory.json", "tasks.json")}
    provider, events = _run_final_text([f"```sh\n{BAD_CMD}\n```", "已记录"])
    out = [event[-1] for event in events]
    assert out, "至少要有一个信号"
    assert any("没有生效" in t for t in out), f"写失败没被汇报：{out}"
    assert len(provider.calls) == 4, "一次失败命令后只允许两次纠正，再正常收尾"
    assert events == [("instr", [BAD_CMD], out[0])], "失败也只能走一次带指令完成通道"
    assert "1/1 条写命令没有生效或没达到预期" in out[0]
    assert out[0].count("1/1 条写命令") == 1
    assert BAD_CMD in out[0]
    assert "可能没记全" not in out[0], "模型自己结束不能误报轮次耗尽"
    assert {name: read_json(sandbox, name) for name in before} == before


def test_run_warns_when_model_never_ran_any_command(qapp, sandbox) -> None:
    """⭐ R1 回归：只说话不干活（追问耗尽后停下）→ 最终文本必须有"数据没有任何改动"。

    这条以前只在 `_finish()` 里成立 ✓，而"追问耗尽"走的是另一条出口 ✗。
    """
    assert run("add_item --name existing --quantity 2").startswith("OK")
    before = {name: read_json(sandbox, name) for name in ("inventory.json", "tasks.json")}
    provider, events = _run_final_text(["已记录：牙膏 1 瓶"] * 4)
    out = [event[-1] for event in events]
    assert any("没有任何改动" in t for t in out), f"没警告：{out}"
    assert len(provider.calls) == 3, "首次请求后必须纠正两次，不能提前退出或继续空转"
    assert events == [("text", out[0])], "零命令只能产生一次纯文本完成事件"
    assert out[0].startswith("已记录：牙膏 1 瓶")
    assert out[0].count("数据没有任何改动") == 1
    previous = [{"role": "user", "content": "记一下"}]
    assert json.loads(provider.calls[0]["messages_snapshot"]) == previous
    for call in provider.calls[1:]:
        messages = json.loads(call["messages_snapshot"])
        assert messages[:-2] == previous, "每次纠正必须保留此前的完整对话"
        assert messages[-2] == {"role": "assistant", "content": "已记录：牙膏 1 瓶"}
        assert messages[-1]["role"] == "user"
        assert "[系统]" in messages[-1]["content"]
        assert "这一轮**没有任何命令**" in messages[-1]["content"]
        assert "```sh 命令块" in messages[-1]["content"]
        previous = messages
    assert {name: read_json(sandbox, name) for name in before} == before


def test_nudge_when_model_claims_it_wrote_but_sent_no_command() -> None:
    """α 实测：模型只说"已记录：毛巾 2 条…"却一条命令都没发 → 数据其实没变 ✗。"""
    nudge = _continuation_nudge("已记录：毛巾 2 条，放在晾衣架。", False)
    assert nudge, "声称已写入却没有命令 → 要要求它真的输出命令"
    assert "命令" in nudge
    assert _continuation_nudge("已记录：毛巾 2 条。", False, empty_retries=2) is None, "只纠正两次"
    # 前面几轮**已经写过数据**了 → 这句是正常的收尾说明，不该再纠正
    assert _continuation_nudge("已记录：毛巾 2 条。", False, 0, True) is None
    # ⚠ 真实数据实测：先说"已记录"、被追问后改口"无需写入"，该记的**根本没落库**
    assert _continuation_nudge("无需写入。", False), "一条都没执行就说无需写入 → 要追问"
    assert _continuation_nudge("无需写入。", False, 0, True) is None, "已经写过就不用追问"
    # 正常的解释性回复不算"声称已写入"
    assert _continuation_nudge("衣柜左2 里是秋衣秋裤。", False) is None
    assert _claims_done("已记录：毛巾 2 条。") is True
    assert _claims_done("衣柜左2 里是秋衣秋裤。") is False


@pytest.mark.parametrize(("text", "empty_retries", "wrote_data", "expected"), [
    ("已记录：毛巾 2 条。", 0, False, True),
    ("已记录：毛巾 2 条。", 1, False, True),
    ("已记录：毛巾 2 条。", 2, False, False),
    ("已记录：毛巾 2 条。", 0, True, False),
    ("已记录：毛巾 2 条。", 1, True, False),
    ("无需写入。", 0, False, True),
    ("无需写入。", 1, False, True),
    ("无需写入。", 2, False, False),
    ("无需写入。", 0, True, False),
    ("无需写入。", 1, True, False),
    ("尚未记录，请提供名称。", 0, False, False),
    ("是否需要记录？", 1, False, False),
])
def test_claim_nudge_retry_and_data_boundaries(text: str, empty_retries: int,
                                              wrote_data: bool, expected: bool) -> None:
    nudge = _continuation_nudge(text=text, truncated=False,
                                empty_retries=empty_retries, wrote_data=wrote_data)
    if expected:
        assert nudge is not None and "命令" in nudge
    else:
        assert nudge is None


def test_worker_executes_command_after_claim_correction(qapp, sandbox) -> None:
    """声称完成的下一轮必须实际执行写命令，不能只检查提示文案。"""
    provider, events = _run_final_text([
        "已记录：背包问题。", f"```sh\n{TASK_CMD}\n```", "好的，已经记上了",
    ])

    assert len(provider.calls) == 3
    correction = json.loads(provider.calls[1]["messages_snapshot"])[-1]
    assert correction["role"] == "user"
    assert "这一轮**没有任何命令**" in correction["content"]
    assert len(events) == 1
    assert events[0][:2] == ("instr", [TASK_CMD])
    assert "好的，已经记上了" in events[0][2]
    assert "没有任何改动" not in events[0][2]
    tasks = read_json(sandbox, "tasks.json")["tasks"]
    assert len(tasks) == 1
    assert tasks[0]["title"] == "背包问题"


def test_looks_truncated_only_counts_fences() -> None:
    assert _looks_truncated("```sh\ncmd") is True
    assert _looks_truncated("```sh\ncmd\n```") is False
    assert _looks_truncated("") is False          # 空回复不算"截断"


@pytest.mark.parametrize(("text", "expected"), [
    ("```bash\ncmd", True),
    ("```bash\ncmd\n```", False),
    ("```\ntext", True),
    ("```\ntext\n```", False),
    ("```json\n{}\n```\n```sh\ncmd\n```", False),
    ("```sh\none\n```\n```bash\ntwo", True),
    ("```sh\none\n```\n```bash\ntwo\n```\n```json\n{}", True),
    ("```sh\none\n```\n```bash\ntwo\n```\n```json\n{}\n```", False),
    ("正文含 `cmd` 和 ``code``。", False),
    ("行内示例 ```sh cmd``` 只是正文。", False),
    ("```shell\r\ncmd\r\n```", False),
    ("```python\nprint('`single` and ``double``')\n```", False),
])
def test_looks_truncated_multiple_blocks_and_body_backticks(text: str, expected: bool) -> None:
    """仅约束三反引号计数启发式，不声称支持完整 Markdown 语法解析。"""
    assert _looks_truncated(text) is expected


# ── 空回复 → 重试 → 执行 ────────────────────────────────────

def test_worker_retries_on_empty_reply(qapp, sandbox) -> None:
    """空回复 → 要求模型继续 → 第二轮拿到命令并**真的执行**。"""
    provider, results = _run(["", f"```sh\n{TASK_CMD}\n```", "好的，已经记上了"])

    assert len(provider.calls) == 3, "空回复必须触发重试（第三轮是收尾说明）"
    assert results and results[-1][0] == "instr" and len(results[-1][1]) == 1
    assert "好的，已经记上了" in results[-1][2]
    assert read_json(sandbox, "tasks.json")["tasks"][0]["title"] == "背包问题"

    assert len(results) == 1, "重试期间不能提前报错或重复完成"
    assert results[0][1] == [TASK_CMD]
    assert len(read_json(sandbox, "tasks.json")["tasks"]) == 1
    retry_messages = json.loads(provider.calls[1]["messages_snapshot"])
    assert retry_messages[:-2] == [{"role": "user", "content": "记个作业"}]
    assert retry_messages[-2] == {"role": "assistant", "content": ""}
    assert retry_messages[-1]["role"] == "user"
    assert "```sh 命令块" in retry_messages[-1]["content"]
    assert "每轮最多 8 条" in retry_messages[-1]["content"]


def test_worker_stops_after_repeated_empty_replies(qapp, sandbox) -> None:
    """一直空回复不能空转：**只重试一次**，然后**明确报错**（不是"完成"）。

    实测教训：模型陷在思考里时，5 轮重试 = 用户白等三分半（43+41+43+44+45 秒）。
    ⚠ 报错而不是 `finished`：空回复此前会把**推理文本**当回答交给上层（含执行通道），
    现在只允许失败（2026-10-17）。
    """
    provider, results = _run(["", "", "", "", ""])

    assert len(provider.calls) == 2, "空回复只允许重试一次"
    assert results[-1][0] == "error", "连续空回复是失败，不是完成"
    assert "max_tokens" in results[-1][1], "报错要给出可操作的建议"
    assert results == [("error", results[-1][1])], "不能先完成或重复报错"


@pytest.mark.parametrize(("duration", "expected_calls"), [(90.0, 2), (91.0, 1)])
def test_worker_empty_reply_obeys_soft_deadline(qapp, sandbox, monkeypatch,
                                               duration: float, expected_calls: int) -> None:
    """注入慢调用后的时钟；只检验软时限，旧例中的历史秒数不是当前性能数据。"""
    from types import SimpleNamespace

    from src.services import ai_service

    elapsed = [0.0]
    original_chat = _StubProvider.chat

    def delayed_chat(provider: _StubProvider, *args: object, **kwargs: object) -> str:
        reply = original_chat(provider, *args, **kwargs)
        elapsed[0] += duration
        return reply

    monkeypatch.setattr(ai_service, "time", SimpleNamespace(monotonic=lambda: elapsed[0]))
    monkeypatch.setattr(_StubProvider, "chat", delayed_chat)
    provider, events = _run(["", ""])
    assert len(provider.calls) == expected_calls
    assert len(events) == 1 and events[0][0] == "error"
    assert "max_tokens" in events[0][1]


# ── 截断 → 分批继续 ─────────────────────────────────────────

def test_worker_asks_to_batch_when_truncated(qapp, sandbox) -> None:
    """无完整命令的截断触发分批提示，随后两批不同任务均须执行。"""
    truncated_reply = "```sh\n"
    first_batch = f"```sh\n{TASK_CMD}"
    second_cmd = 'python scripts/actions.py add_task --title "拓扑排序" --due 2026-10-21'
    second_batch = f"```sh\n{second_cmd}\n```"
    # 先走无命令的截断续问；下一轮仍用未闭合块，保留完整命令行先执行的覆盖。
    provider, results = _run([truncated_reply, first_batch, second_batch, "都记上了"])

    assert len(provider.calls) == 4, "截断续问、两批命令及最终收尾各调用一次"
    retry_messages = json.loads(provider.calls[1]["messages_snapshot"])
    assert retry_messages[:-2] == json.loads(provider.calls[0]["messages_snapshot"])
    assert retry_messages[-2] == {"role": "assistant", "content": truncated_reply}
    assert retry_messages[-1]["role"] == "user"
    nudge = retry_messages[-1]["content"]
    assert "被输出上限截断" in nudge
    assert "分批" in nudge
    assert "每轮最多 8 条命令" in nudge

    for call, reply in zip(provider.calls[2:], (first_batch, second_batch), strict=True):
        messages = json.loads(call["messages_snapshot"])
        assert messages[-2] == {"role": "assistant", "content": reply}
        assert messages[-1]["role"] == "user"
        assert messages[-1]["content"].startswith("[工具执行结果]\nOK")

    assert len(results) == 1, "分批期间不能提前完成、重复完成或同时报错"
    assert results[0][:2] == ("instr", [TASK_CMD, second_cmd])
    assert "都记上了" in results[0][2]
    tasks = read_json(sandbox, "tasks.json")["tasks"]
    assert sorted(task["title"] for task in tasks) == sorted(["背包问题", "拓扑排序"])


# ── 输出预算 ────────────────────────────────────────────────

def test_worker_reads_max_tokens_from_settings(qapp, tmp_path) -> None:
    """输出预算读设置（默认 8192，旧值 4096 会被推理吃光）。"""
    from src.services.settings_manager import SettingsManager

    settings = SettingsManager(tmp_path / "settings.ini")
    settings.load()
    provider, _ = _run(["你好"], settings=settings)
    assert provider.calls[0]["max_tokens"] == 8192

    settings.set("AI", "max_tokens", "2048")
    provider2, _ = _run(["你好"], settings=settings)
    assert provider2.calls[0]["max_tokens"] == 2048


# ── update_course / update_item：只改显式传入的字段 ─────────

def test_update_course_only_changes_passed_fields(sandbox) -> None:
    """回归：`update_*` 不能被"注入的默认值"改掉没传的字段。

    2026-10-17 实测：`update_course --slots` 会把 parity 重置成 all、
    `update_item --location` 会把 quantity 重置成 1（后者是更早的隐患）。
    """
    run('add_course --name "算法" --day 1 --weeks "1-16" --slots "3-3" --parity odd')
    assert run('update_course --id "c_001" --slots "2-2"').startswith("OK")

    course = read_json(sandbox, "courses.json")["courses"][0]
    assert [(s["start"], s["end"]) for s in course["time_slots"]] == [(2, 2)]
    assert course["week_parity"] == "odd", "没传 --parity 不能重置"
    assert course["day_of_week"] == 1 and course["name"] == "算法"


def test_update_course_rejects_bad_slots_without_writing(sandbox) -> None:
    run('add_course --name "算法" --day 1 --slots "3-3"')
    out = run('update_course --id "c_001" --slots "9-9"')
    assert out.startswith("ERROR"), out
    assert read_json(sandbox, "courses.json")["courses"][0]["time_slots"][0]["start"] == 3


def test_update_item_keeps_quantity(sandbox) -> None:
    """回归：`update_item --location` 以前会把数量重置成默认的 1。"""
    run('add_item --name "纸巾" --quantity 5')
    assert run('update_item --id "i_001" --location "柜子"').startswith("OK")

    item = read_json(sandbox, "inventory.json")["items"][0]
    assert item["quantity"] == 5 and item["location"] == "柜子"


# ── Provider：推理内容抢救 / 少想多做 ───────────────────────

class _FakeMessage:
    def __init__(self, content: str | None, reasoning: str | None = "") -> None:
        self.content = content
        self.reasoning_content = reasoning


class _FakeResponse:
    def __init__(self, content: str | None, reasoning: str | None = "") -> None:
        self.choices = [type("C", (), {
            "message": _FakeMessage(content, reasoning), "finish_reason": "stop"})()]
        self.usage = None


class _FakeCompletions:
    def __init__(self, responses: list, fail_first: bool = False) -> None:
        self._responses = responses
        self._fail_first = fail_first
        self.calls: list[dict] = []

    def create(self, **kwargs: object) -> object:
        self.calls.append(kwargs)
        if self._fail_first and len(self.calls) == 1:
            raise RuntimeError("400 unsupported parameter: reasoning_effort")
        idx = min(len(self.calls) - 1, len(self._responses) - 1)
        return self._responses[idx]


def _provider(responses: list, base: str = "https://opencode.ai/inference/go/openai/v1",
              fail_first: bool = False) -> tuple:
    from src.services.ai_service import DeepSeekProvider

    p = DeepSeekProvider("sk-test", base)
    fake = type("Client", (), {"chat": type("Chat", (), {
        "completions": _FakeCompletions(responses, fail_first)})()})()
    p._client = fake
    return p, fake.chat.completions


def test_content_empty_does_not_leak_reasoning() -> None:
    """content 为空时**不得**把推理当回答 —— 推理里的命令会被解析器真的执行。

    2026-10-17 之前这里是"用推理文本抢救"，等于把模型的**思考过程**（常含被否决
    或仅作举例的命令）送进 `InstructionParser` 执行。`actions.py` 只校验格式合法、
    校验不了**意图**，所以推理必须止步在显示层之外。
    """
    from src.services.ai_service import InstructionParser

    p, _calls = _provider([_FakeResponse("", f"```sh\n{TASK_CMD}\n```")])
    out = p.chat("sys", [{"role": "user", "content": "x"}], "m", 100, 0.3)
    assert out == "", "空 content 必须返回空，不得回落到推理文本"
    assert InstructionParser.parse(out) == [], "推理文本不得进入执行通道"


@pytest.mark.parametrize("content", [None, "", " \n\t ", "正常正文。",
                                     f"```sh\n{TASK_CMD}\n```"])
@pytest.mark.parametrize("reasoning", [None, "", f"```sh\n{BAD_CMD}\n```"])
def test_content_and_reasoning_remain_separate(content: str | None,
                                               reasoning: str | None) -> None:
    """空白正文保持原样；只允许正文中的命令进入解析器。"""
    from src.services.ai_service import InstructionParser

    p, calls = _provider([_FakeResponse(content, reasoning)])
    out = p.chat("sys", [{"role": "user", "content": "x"}], "m", 100, 0.3)

    assert out == (content or "")
    assert len(calls.calls) == 1
    expected = [TASK_CMD] if content and TASK_CMD in content else []
    assert InstructionParser.parse(out) == expected


@pytest.mark.parametrize("content", [None, "", " \n\t ", "正常正文。"])
def test_content_without_reasoning_attribute(content: str | None) -> None:
    from src.services.ai_service import InstructionParser

    response = _FakeResponse(content)
    del response.choices[0].message.reasoning_content
    p, calls = _provider([response])

    out = p.chat("sys", [], "m", 100, 0.3)

    assert out == (content or "")
    assert InstructionParser.parse(out) == []
    assert len(calls.calls) == 1


def test_worker_reports_empty_reply_as_error(qapp) -> None:
    """整条链路：content 空 + 推理里带命令 → 一条都不执行，且走 error 而不是"完成"。"""
    from src.services.ai_service import AIWorker

    p, _calls = _provider([_FakeResponse("", f"```sh\n{TASK_CMD}\n```")])
    worker = AIWorker(p, "m", "sys", [{"role": "user", "content": "x"}])
    errors: list[str] = []
    finished: list[str] = []
    worker.error.connect(errors.append)
    worker.finished.connect(finished.append)
    worker.finished_with_instructions.connect(lambda text, ins: finished.append(text))

    worker.run()

    assert errors, "空回复必须走 error（明确失败）"
    assert not finished, "空回复不得走 finished/finished_with_instructions"


def test_reasoning_effort_sent_to_opencode() -> None:
    from src.services.ai_service import REASONING_EFFORT

    p, calls = _provider([_FakeResponse("好的")])
    p.chat("sys", [{"role": "user", "content": "x"}], "m", 100, 0.3)
    assert calls.calls[0]["reasoning_effort"] == REASONING_EFFORT


def test_reasoning_effort_dropped_when_rejected() -> None:
    """端点不认这个参数 → 去掉重试一次（不能因此让 AI 完全不可用）。"""
    p, calls = _provider([_FakeResponse("好的")], fail_first=True)
    out = p.chat("sys", [{"role": "user", "content": "x"}], "m", 100, 0.3)
    assert out == "好的"
    assert len(calls.calls) == 2 and "reasoning_effort" not in calls.calls[1]


def test_reasoning_effort_not_sent_to_other_endpoints() -> None:
    p, calls = _provider([_FakeResponse("好的")], base="https://api.deepseek.com")
    p.chat("sys", [{"role": "user", "content": "x"}], "m", 100, 0.3)
    assert "reasoning_effort" not in calls.calls[0]
