# ruff: noqa: SIM300
"""AI 动作**权限分级**的回归（H1/H2/P0，2026-11-02）。

判据来自论文映射（`docs/ai-harness-audit/findings.csv` H1/H2）：
- 权限判定必须在**模型之外**，且默认拒绝；
- `restore` 这种"把整份文件盖回去"的动作不能留在 AI 的工具集里；
- 未知操作 = 拒绝（不是"试试看"）。
"""

import pytest

import scripts.actions as actions
from src.services import ai_policy


def _cmd(action: str) -> str:
    return f"python scripts/actions.py {action}"


def test_read_commands_do_not_need_approval() -> None:
    for action in ("status", "lookup_item", "need_restock", "expense_summary"):
        decision = ai_policy.decide(_cmd(action))
        assert decision.level == ai_policy.READ, action
        assert decision.allowed and not decision.requires_approval
        assert not decision.writes, action


def test_low_write_runs_without_approval_but_is_a_write() -> None:
    decision = ai_policy.decide(_cmd("add_item") + ' --name "抽纸" --quantity 2')
    assert decision.level == ai_policy.LOW_WRITE
    assert decision.allowed and decision.writes and not decision.requires_approval


@pytest.mark.parametrize("action", [
    "delete_item --id i_001",
    "delete_course --id c_001",
    "delete_expense --id e_001",
    "delete_plan --date 2026-11-02 --index 0",
    'replace_plans --date 2026-11-02 --plans \'[{"title":"x"}]\'',
    'set_locations --values "书架1"',
    "finance_set --balance 5000",
    "study_set_target --date 2027-12-25",
])
def test_high_risk_actions_need_human_approval(action: str) -> None:
    decision = ai_policy.decide(_cmd(action))
    assert decision.level == ai_policy.HIGH_WRITE, action
    assert decision.requires_approval and decision.allowed
    assert decision.writes, action
    assert decision.operation == action.split(maxsplit=1)[0], action


@pytest.mark.parametrize("command, operation, reason", [
    (
        'python scripts/actions.py restore --name "inventory.json" --yes',
        "restore",
        "restore 不由 AI 执行（仅限用户手动）",
    ),
    (
        "python scripts/actions.py definitely_not_a_command --x 1",
        "definitely_not_a_command",
        "未知操作 definitely_not_a_command（默认拒绝）",
    ),
    (
        "python scripts/actions.py rm -rf data",
        "rm",
        "未知操作 rm（默认拒绝）",
    ),
])
def test_restore_and_unknown_are_blocked(command: str, operation: str, reason: str) -> None:
    """合法入口须因恢复禁用或未知操作被拒绝，不能因格式异常而误通过。"""
    decision = ai_policy.decide(command)
    assert decision.level == ai_policy.BLOCKED, command
    assert not decision.allowed and not decision.requires_approval, command
    assert not decision.writes, command
    assert decision.operation == operation, command
    assert decision.reason == reason, command


def test_restore_is_not_ai_callable() -> None:
    assert ai_policy.is_ai_callable("restore") is False
    assert ai_policy.is_ai_callable("add_item") is True
    assert ai_policy.is_ai_callable("no_such_action") is False
    for action in (*sorted(ai_policy.OP_LEVEL), "no_such_action"):
        decision = ai_policy.decide(_cmd(action))
        assert decision.operation == action, action
        assert ai_policy.is_ai_callable(action) is decision.allowed, action


@pytest.mark.parametrize("command, reason", [
    (
        "cd scripts && python scripts/actions.py status",
        "不是 `python scripts/actions.py <动作>` 形式",
    ),
    (
        "sudo python scripts/actions.py status",
        "只接受 `python scripts/actions.py <动作>` 形式",
    ),
    (
        'echo "python scripts/actions.py status" > x.txt',
        "只接受 `python scripts/actions.py <动作>` 形式",
    ),
    (
        "python scripts/other.py status",
        "不是 `python scripts/actions.py <动作>` 形式",
    ),
    (
        "./scripts/actions.py status",
        "不是 `python scripts/actions.py <动作>` 形式",
    ),
    (
        "python scripts/actions.py status | head -3",
        "命令里不允许 shell 语法（| ; & < > `）",
    ),
    (
        "python scripts/actions.py status; rm -rf data",
        "不是 `python scripts/actions.py <动作>` 形式",
    ),
])
def test_non_standard_command_shapes_are_blocked(command: str, reason: str) -> None:
    """格式非法须保留入口拒绝原因，不能误归为未知操作。"""
    decision = ai_policy.decide(command)
    assert decision.level == ai_policy.BLOCKED, command
    assert not decision.allowed and not decision.requires_approval, command
    assert not decision.writes, command
    assert decision.operation == "", command
    assert decision.reason == reason, command
    assert ai_policy.classify(command) == ai_policy.BLOCKED, command


def test_quoted_gt_is_not_shell_syntax() -> None:
    """引号里的 `>` 是**数据**（`--note "5 > 3"`），须允许写入并保留完整备注。"""
    from src.services.ai_instructions import InstructionParser

    command = 'python scripts/actions.py add_expense --amount 5 --note "5 > 3"'
    decision = ai_policy.decide(command)
    assert decision.level == ai_policy.LOW_WRITE
    assert decision.allowed and decision.writes
    assert not decision.requires_approval

    parsed = InstructionParser.parse_result(f"```sh\n{command}\n```")
    assert parsed.commands == [command]
    assert not parsed.dropped_invalid and not parsed.truncated

    args = actions._build_action_namespace(actions._split_command_parts(parsed.commands[0]))
    assert args.action == "add_expense"
    assert args.note == "5 > 3"


def test_every_handler_is_classified() -> None:
    """⭐ 新增写命令必须登记级别；漏登记 = BLOCKED（安全方向），但这里要求**显式**。"""
    unclassified = sorted(set(actions.HANDLERS) - set(ai_policy.OP_LEVEL))
    assert not unclassified, f"这些命令没有权限级别：{unclassified}"
    legal_levels = {
        ai_policy.READ, ai_policy.LOW_WRITE, ai_policy.HIGH_WRITE, ai_policy.BLOCKED,
    }
    assert set(ai_policy.LEVELS) == legal_levels
    for action, level in ai_policy.OP_LEVEL.items():
        assert level in legal_levels, (action, level)


def test_policy_table_has_all_levels() -> None:
    table = ai_policy.policy_table()
    assert table[ai_policy.READ] and table[ai_policy.LOW_WRITE]
    assert table[ai_policy.HIGH_WRITE] and table[ai_policy.BLOCKED] == ("restore",)
    # Independent product contract: do not derive expected groups from OP_LEVEL.
    expected = {
        ai_policy.READ: {
            "status", "lookup_item", "need_restock", "expense_summary",
            "finance_summary", "list_backups", "list_mistakes", "study_summary",
        },
        ai_policy.LOW_WRITE: {
            "add_task", "complete_task", "add_exam", "add_habit", "log_habit",
            "add_plan", "complete_plan", "add_course", "update_course",
            "add_item", "update_item", "consume", "add_location",
            "add_expense", "add_saving", "log_study", "add_mistake",
            "review_mistake", "master_mistake", "add_mock",
        },
        ai_policy.HIGH_WRITE: {
            "delete_item", "delete_course", "delete_expense", "delete_plan",
            "replace_plans", "set_locations", "finance_set", "study_set_target",
        },
        ai_policy.BLOCKED: {"restore"},
    }
    assert set(table) == set(expected)
    for level, operations in expected.items():
        assert set(table[level]) == operations, level
        assert len(table[level]) == len(operations), level
    grouped = [action for group in table.values() for action in group]
    assert len(grouped) == len(set(grouped))
    assert set(grouped) == set(actions.HANDLERS) == set(ai_policy.OP_LEVEL)
    assert ai_policy.OP_LEVEL == {
        action: level for level, operations in expected.items() for action in operations
    }


def test_audit_and_undo_are_not_ai_commands() -> None:
    """审计与撤销是**监督设施** —— 不能被模型当成工具调用（H3/H4 的边界）。"""
    from types import SimpleNamespace
    from unittest.mock import Mock

    from scripts.hermes_plugin import register
    from src.services import ai_prompts

    for name in ("undo", "audit", "ai_undo", "ai_audit"):
        assert name not in actions.HANDLERS, name
        assert ai_policy.is_ai_callable(name) is False, name
        decision = ai_policy.decide(_cmd(name))
        assert decision.level == ai_policy.BLOCKED, name
        assert not decision.allowed and not decision.writes, name
        assert not decision.requires_approval, name
    assert "scripts/actions.py restore" not in ai_prompts.SYSTEM_PROMPT_BASE
    assert "scripts/actions.py undo" not in ai_prompts.SYSTEM_PROMPT_BASE

    # Run registration only: never invoke any registered handler or bridge.
    context = SimpleNamespace(register_tool=Mock(), register_system_prompt_section=Mock())
    register(context)
    registered = [call.kwargs for call in context.register_tool.call_args_list]
    names = [entry["name"] for entry in registered]
    assert len(names) == len(set(names))
    assert set(names) == {"daily_task_query", "daily_task_update", "daily_task_documents"}
    schemas = {}
    for entry in registered:
        assert entry["schema"]["name"] == entry["name"]
        assert callable(entry["handler"])
        assert entry["schema"]["parameters"]["additionalProperties"] is False
        schemas[entry["name"]] = entry["schema"]["parameters"]
    assert set(schemas["daily_task_query"]["properties"]) == {"date", "scope"}
    assert set(schemas["daily_task_update"]["properties"]) == {"action", "parameters"}
    documents = schemas["daily_task_documents"]
    assert set(documents["properties"]) == {"operation", "path", "source", "text", "revision"}
    document_operations = documents["properties"]["operation"]["enum"]
    assert set(document_operations) == {"list", "read", "write", "copy"}
    assert len(document_operations) == len(set(document_operations))
    expected_mutations = {
        "add_task", "complete_task", "add_course", "update_course", "add_plan",
        "complete_plan", "add_item", "update_item", "consume",
    }
    exposed = schemas["daily_task_update"]["properties"]["action"]["enum"]
    assert set(exposed) == expected_mutations
    assert len(exposed) == len(expected_mutations)
    for action in exposed:
        assert action in actions.HANDLERS, action
        assert ai_policy.is_ai_callable(action) is True, action
        assert ai_policy.decide(_cmd(action)).level == ai_policy.LOW_WRITE, action
