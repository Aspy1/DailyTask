"""动作账本 + 错误分类恢复（专项审查 §3.1 / §3.4 / §2.3）的回归。

账本要回答的是"**哪些目标**达成了"，不是"成功了几条命令" ✗；
恢复要把 ERROR **分类**，连"该做什么 / 不能做什么"一起回喂模型 ——
α 测试里真实出现过三种猜法：原样重发、猜 id、自己加 `--yes` ✗。
"""

from copy import deepcopy

import pytest

from src.services import ai_ledger, ai_verify

# ── 账本 ────────────────────────────────────────────────────

def test_ledger_counts_by_state_not_by_command_count() -> None:
    led = ai_ledger.Ledger()
    led.record("c1", ai_ledger.VERIFIED)
    led.record("c2", ai_ledger.VERIFIED)
    led.record("c3", ai_ledger.NOOP)
    led.record("c4", ai_ledger.MISMATCH)
    assert led.counts() == {ai_ledger.VERIFIED: 2, ai_ledger.NOOP: 1, ai_ledger.MISMATCH: 1}
    assert "验收通过 2" in led.summary() and "没达到预期 1" in led.summary()


def test_ledger_is_clean_only_without_mismatch_failure_or_block() -> None:
    led = ai_ledger.Ledger()
    led.record("c1", ai_ledger.VERIFIED)
    led.record("c2", ai_ledger.NOOP)
    led.record("c3", ai_ledger.UNVERIFIED)
    assert led.is_clean(), "未验收不算「出错」（它只是没验收器）"
    led.record("c4", ai_ledger.MISMATCH)
    assert not led.is_clean()


def test_ledger_summary_is_empty_without_goals() -> None:
    assert ai_ledger.Ledger().summary() == ""


@pytest.mark.parametrize(("state", "expected"), [
    (ai_ledger.VERIFIED, True),
    (ai_ledger.NOOP, True),
    (ai_ledger.UNVERIFIED, True),
    (ai_ledger.MISMATCH, False),
    (ai_ledger.FAILED, False),
    (ai_ledger.BLOCKED, False),
])
def test_ledger_is_clean_for_each_state_independently(state: str, expected: bool) -> None:
    led = ai_ledger.Ledger()
    led.record("only-goal", state)
    assert led.is_clean() is expected, (
        f"{state}: UNVERIFIED means no verifier, not an execution error"
    )


# ── 分类恢复（关键词取自 scripts/ 里真实出现的 ERROR 文案）──

def test_classify_error_covers_the_real_error_texts() -> None:
    cases = {
        "ERROR 未知参数 --foo（update_item 只接受：--id）": "参数不合法",
        "ERROR item not found: i_009": "对象不存在",
        "ERROR 没有 alpha-2026 的备份（先用 list_backups 查看）": "对象不存在",
        "ERROR 已有同名同位置且无区别的物品 i_003（纸巾 @书架3）": "对象已存在",
        "ERROR 保存被拒（数据被其它程序改过）": "保存冲突",
        "ERROR restore 需要显式 --yes（手动恢复入口，避免误覆盖）": "需要用户授权",
    }
    for text, expected in cases.items():
        assert ai_ledger.classify_error(text)[0] == expected, text


@pytest.mark.parametrize(("text", "expected"), [
    ("ERROR 未知参数 --foo（update_item 只接受：--id）",
     ("参数不合法", "按字段级错误改参数后重试", "原样重复同一条命令")),
    ("ERROR item not found: i_009",
     ("对象不存在", "先查询候选（`lookup_item` / `list_*`）或向用户澄清",
      "猜一个 id，或擅自新建替代对象")),
    ("ERROR 没有 alpha-2026 的备份（先用 list_backups 查看）",
     ("对象不存在", "先查询候选（`lookup_item` / `list_*`）或向用户澄清",
      "猜一个 id，或擅自新建替代对象")),
    ("ERROR 已有同名同位置且无区别的物品 i_003（纸巾 @书架3）",
     ("对象已存在", "用 `update_item` 改那一条（回执里有 id）", "为了「记上」再建一条同样的")),
    ("ERROR 保存被拒（数据被其它程序改过）",
     ("保存冲突", "重读最新状态，保留原意重新算改动", "关掉冲突检测硬覆盖")),
    ("ERROR restore 需要显式 --yes（手动恢复入口，避免误覆盖）",
     ("需要用户授权", "把这条**转达给用户**，等他们自己确认", "自己加 `--yes` 替用户拍板")),
    ("ERROR 数据损坏，解析失败",
     ("数据异常", "保留已完成的部分，如实说明卡在哪", "绕过合法入口去改文件")),
])
def test_classify_error_returns_complete_recovery_contract(
    text: str, expected: tuple[str, str, str],
) -> None:
    assert ai_ledger.classify_error(text) == expected


def test_unknown_error_is_not_forced_into_a_class() -> None:
    name, should, _ = ai_ledger.classify_error("ERROR 某种没见过的失败")
    assert name == "未分类" and should == "", "归不到类就明说，别硬套"
    assert ai_ledger.classify_error("ERROR 某种没见过的失败") == ("未分类", "", "")


@pytest.mark.parametrize("text", ["", "ERROR", "opaque::42"])
def test_unknown_error_formats_have_no_recovery_constraints(text: str) -> None:
    assert ai_ledger.classify_error(text) == ("未分类", "", "")


def test_recovery_note_skips_ok_and_unclassified() -> None:
    assert ai_ledger.recovery_note(["OK add_item i_001"]) == ""
    assert ai_ledger.recovery_note(["ERROR 某种没见过的失败"]) == ""
    note = ai_ledger.recovery_note(["OK x", "ERROR item not found: i_009"])
    assert "对象不存在" in note and "不要" in note
    assert note.count("[对象不存在]") == 1, "同类建议去重"


def test_recovery_note_deduplicates_classes_and_preserves_specific_advice() -> None:
    note = ai_ledger.recovery_note([
        "OK 保存被拒",
        "ERROR item not found: i_009",
        "ERROR 没有 alpha-2026 的备份（先用 list_backups 查看）",
        "ERROR 某种没见过的失败",
        "ERROR 未知参数 --foo",
    ])
    assert note.splitlines() == [
        "",
        "[恢复建议]",
        "  [对象不存在] 该做：先查询候选（`lookup_item` / `list_*`）或向用户澄清；"
        "**不要**：猜一个 id，或擅自新建替代对象",
        "  [参数不合法] 该做：按字段级错误改参数后重试；**不要**：原样重复同一条命令",
    ]


# ── 接进 worker（从真实入口）────────────────────────────────

def _run_text(
    replies: list[str], dm=None, *, requests: list[dict[str, object]] | None = None,
    events: list[tuple[str, str, list[str]]] | None = None,
) -> list[str]:
    assert replies, "script must contain at least one reply"
    from src.services.ai_service import AIWorker

    class _Stub:
        def __init__(self, script: list[str]) -> None:
            self._script, self.calls = script, 0

        def chat(self, **_kw: object) -> str:
            if requests is not None:
                requests.append(deepcopy(_kw))
            assert self.calls < len(self._script), "unexpected provider call: script exhausted"
            text = self._script[self.calls]
            self.calls += 1
            return text

    provider = _Stub(replies)
    worker = AIWorker(provider, "stub", "s", [{"role": "user", "content": "x"}], dm, None)
    out: list[str] = []
    errors: list[str] = []
    worker.finished_with_instructions.connect(lambda t, _i: out.append(t))
    worker.finished.connect(out.append)
    worker.error.connect(out.append)
    worker.error.connect(errors.append)
    if events is not None:
        worker.finished_with_instructions.connect(
            lambda t, i: events.append(("finished_with_instructions", t, list(i))))
        worker.finished.connect(lambda t: events.append(("finished", t, [])))
        worker.error.connect(lambda t: events.append(("error", t, [])))
    worker.run()
    assert not errors, errors
    assert provider.calls == len(replies), "unused scripted replies"
    return out


def _instruction_report(
    events: list[tuple[str, str, list[str]]], commands: list[str],
) -> str:
    assert len(events) == 1, events
    kind, report, instructions = events[0]
    assert kind == "finished_with_instructions", events
    assert instructions == commands
    return report


BAD = 'python scripts/actions.py add_item --name "纸巾" --quantity -1'


def test_run_text_rejects_empty_script() -> None:
    with pytest.raises(AssertionError, match="script must contain at least one reply"):
        _run_text([])


def test_run_text_rejects_exhausted_script(qapp, sandbox) -> None:
    requests: list[dict[str, object]] = []
    with pytest.raises(AssertionError, match="script exhausted"):
        _run_text([f"```sh\n{BAD}\n```"], requests=requests)
    assert len(requests) == 2, "the unexpected second provider request must be visible"


def test_run_text_rejects_unused_replies(qapp, sandbox) -> None:
    with pytest.raises(AssertionError, match="unused scripted replies"):
        _run_text(["你好。", "这条不该被消费。"])


def test_worker_feeds_recovery_advice_back_to_the_model(qapp, sandbox) -> None:
    """⭐ 命令报错时，回喂给模型的不只是 ERROR 原文，还要有"下一步怎么办"。"""
    from src.services.ai_service import AIWorker
    from src.services.data_manager import DataManager

    dm = DataManager(sandbox)
    worker = AIWorker(None, "m", "", [], dm, None)
    text, *_ = worker._run_commands([BAD], {})
    assert "[恢复建议]" in text and "参数不合法" in text, text

    requests: list[dict[str, object]] = []
    command_reply = f"```sh\n{BAD}\n```"
    out = _run_text([command_reply, "参数不合法，数量必须是非负数。"], dm, requests=requests)
    assert len(out) == 1
    assert len(requests) == 2
    assert requests[0] == {
        "system_prompt": "s",
        "messages": [{"role": "user", "content": "x"}],
        "model": "stub",
        "max_tokens": 8192,
        "temperature": 0.3,
    }, "the first request must remain a snapshot after later messages are appended"
    messages = requests[1]["messages"]
    assert len(messages) == 3
    assert messages[:2] == [
        {"role": "user", "content": "x"},
        {"role": "assistant", "content": command_reply},
    ]
    feedback = messages[2]
    assert feedback["role"] == "user"
    assert feedback["content"].startswith("[工具执行结果]\n")
    assert "ERROR" in feedback["content"]
    assert (
        "\n[恢复建议]\n  [参数不合法] 该做：按字段级错误改参数后重试；"
        "**不要**：原样重复同一条命令"
    ) in feedback["content"]


def test_worker_reports_the_ledger_when_something_failed(qapp, sandbox) -> None:
    """乙：失败要出现在**事实块**里（不再是"本次账本"那一行）。"""
    before = {p.relative_to(sandbox): p.read_bytes() if p.is_file() else None
              for p in sandbox.rglob("*")}
    events: list[tuple[str, str, list[str]]] = []
    out = _run_text([f"```sh\n{BAD}\n```", "记好了"], dm=None, events=events)
    assert any("【已执行】" in t for t in out), out
    assert any("没有生效" in t for t in out), out
    report = _instruction_report(events, [BAD])
    facts, heading, explanation = report.partition(
        "\n\n【说明】（模型自述，未核验；以【已执行】为准）\n")
    assert heading
    lines = facts.splitlines()
    assert len(lines) == 2
    assert lines[0] == "【已执行】"
    assert lines[1].startswith("  记入 纸巾：**没有生效** —— ERROR ")
    assert "必须在 0~100000 之间，收到 -1" in lines[1]
    assert explanation.startswith("  记好了\n\n")
    assert "记好了" not in facts
    after = {p.relative_to(sandbox): p.read_bytes() if p.is_file() else None
             for p in sandbox.rglob("*")}
    assert after == before, "失败命令不得创建、删除或修改沙箱内容"


def test_worker_shows_the_fact_block_even_when_clean(qapp, sandbox) -> None:
    """乙：全绿时**事实块照常显示**（那是报告本身），但不加账本尾巴。"""
    good = 'python scripts/actions.py add_item --name "抽纸" --quantity 2'
    joined = "\n".join(_run_text([f"```sh\n{good}\n```", "记好了"], dm=None))
    assert "【已执行】" in joined and "记入 抽纸" in joined, joined
    assert "本次账本" not in joined


# ── 乙：事实块（代码写事实、模型只解释）────────────────────

def test_fact_lines_use_chinese_verbs_and_labels() -> None:
    """事实行 = 动词 + 对象 + 证据；**不用** ✓/✗ 之类的符号（用户明确不要）。"""
    led = ai_ledger.Ledger()
    led.record("python scripts/actions.py consume --id i_001 --amount 1",
               ai_ledger.VERIFIED, "余量 24 → 23", "布洛芬")
    led.record("python scripts/actions.py update_item --id i_002 --location X",
               ai_ledger.MISMATCH, "位置还是「书架3」，期望「桌面」", "羽绒服")
    lines = ai_ledger.fact_lines(led.goals)
    assert lines[0] == "扣减 布洛芬：余量 24 → 23"
    assert lines[1].startswith("更新 羽绒服：**没有达到预期**")
    assert not any(ch in "".join(lines) for ch in "✓✗")
    assert lines == [
        "扣减 布洛芬：余量 24 → 23",
        "更新 羽绒服：**没有达到预期** —— 位置还是「书架3」，期望「桌面」",
    ]


def test_fact_lines_cover_failed_and_unverified() -> None:
    led = ai_ledger.Ledger()
    led.record("python scripts/actions.py add_item --name 纸巾", ai_ledger.FAILED, "参数不合法", "纸巾")
    led.record("python scripts/actions.py add_task --title 作业", ai_ledger.UNVERIFIED, "", "作业")
    led.record("python scripts/actions.py delete_item --id i_003",
               ai_ledger.BLOCKED, "需要用户授权", "旧药")
    led.record("python scripts/actions.py update_item --id i_004 --location 书架3",
               ai_ledger.NOOP, "位置本来就是书架3", "抽纸")
    lines = ai_ledger.fact_lines(led.goals)
    assert "没有生效" in lines[0]
    assert lines[1] == "记作业 作业：未核对"
    assert lines == [
        "记入 纸巾：**没有生效** —— 参数不合法",
        "记作业 作业：未核对",
        "删除 旧药：被阻塞 —— 需要用户授权",
        "更新 抽纸：无需改动",
    ]


def test_pure_query_shows_no_fact_block(qapp, sandbox) -> None:
    """⭐ 丙：**没有写命令**（纯查询）→ 不显示事实块，也不显示"未核对"。"""
    from src.services.ai_service import AIWorker
    from src.services.data_manager import DataManager

    dm = DataManager(sandbox)
    item_id = dm.inventory.add_item({"name": "牙膏", "quantity": 2})
    dm.inventory.save()
    text, *_ = AIWorker(None, "m", "", [], dm, None)._run_commands(
        ['python scripts/actions.py lookup_item --name "牙膏"'], {})
    assert text, "查询本身要有结果"
    assert "未核对" not in text
    assert f"[{item_id}] 牙膏 2件 - " in text
    assert "FOUND 1" in text.splitlines()
    assert "ERROR" not in text and "NOT_FOUND" not in text

    command = 'python scripts/actions.py lookup_item --name "牙膏"'
    model_text = "牙膏有 2 件。"
    events: list[tuple[str, str, list[str]]] = []
    requests: list[dict[str, object]] = []
    _run_text([f"```sh\n{command}\n```", model_text], dm, events=events, requests=requests)
    assert len(requests) == 2
    messages = requests[1]["messages"]
    assert messages[-1]["role"] == "user"
    feedback = messages[-1]["content"]
    assert feedback.startswith("[工具执行结果]\n")
    assert f"[{item_id}] 牙膏 2件 - " in feedback
    assert "FOUND 1" in feedback.splitlines()
    assert "ERROR" not in feedback and "NOT_FOUND" not in feedback
    report = _instruction_report(events, [command])
    assert report == model_text
    assert "【已执行】" not in report
    assert "【说明】" not in report and "未核对" not in report


def test_model_text_is_labelled_as_explanation(qapp, sandbox) -> None:
    """乙：模型的话放在【说明】里，事实在【已执行】里，两者分开。"""
    events: list[tuple[str, str, list[str]]] = []
    out = "\n".join(_run_text(
        ['```sh\npython scripts/actions.py add_item --name "抽纸" --quantity 2\n```', "顺手放书架3"],
        dm=None, events=events))
    assert "【已执行】" in out and "【说明】" in out
    assert out.index("【已执行】") < out.index("【说明】"), "事实块必须在说明之前"
    assert "顺手放书架3" in out
    # H9：模型自述必须显式标注"未核验"，不能和代码验收事实混为一谈
    assert "模型自述，未核验" in out
    assert out.index("模型自述，未核验") > out.index("【已执行】")
    report = _instruction_report(events, [
        'python scripts/actions.py add_item --name "抽纸" --quantity 2',
    ])
    facts, heading, explanation = report.partition(
        "\n\n【说明】（模型自述，未核验；以【已执行】为准）\n")
    assert heading
    assert facts.startswith("【已执行】\n  记入 抽纸：")
    assert "顺手放书架3" not in facts
    assert explanation == "  顺手放书架3"


def test_render_facts_marks_model_text_as_unverified() -> None:
    """H9：有写命令时，模型的话只能作为**未核验的自述**出现。"""
    led = ai_ledger.Ledger()
    led.record("python scripts/actions.py add_item --name 纸巾",
               ai_ledger.VERIFIED, "「纸巾」在清单里", "纸巾", checked=1, total=2)
    out = ai_ledger.render_facts(led, "我把数量、位置都改好了")
    assert "【说明】（模型自述，未核验；以【已执行】为准）" in out
    assert "我把数量、位置都改好了" in out
    assert out.splitlines() == [
        "【已执行】",
        "  记入 纸巾：验收通过，但只核对了 1/2 字段 —— 「纸巾」在清单里",
        "",
        "【说明】（模型自述，未核验；以【已执行】为准）",
        "  我把数量、位置都改好了",
    ]


def test_pure_chat_is_not_labelled_as_fact() -> None:
    """没有写命令 → 只有模型的话，不伪造【已执行】块。"""
    out = ai_ledger.render_facts(ai_ledger.Ledger(), "今天有三节课")
    assert out == "今天有三节课"
    assert "【已执行】" not in out and "未核验" not in out


def test_verify_and_ledger_use_the_same_state_names() -> None:
    """⚠ 验收器与账本的状态字符串必须**同一套**（否则账本统计会漏）。"""
    assert ai_verify.VERIFIED == ai_ledger.VERIFIED
    assert ai_verify.NOOP == ai_ledger.NOOP
    assert ai_verify.MISMATCH == ai_ledger.MISMATCH
    assert ai_verify.FAILED == ai_ledger.FAILED
    assert ai_verify.UNVERIFIED == ai_ledger.UNVERIFIED
