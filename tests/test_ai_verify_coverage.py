# ruff: noqa: ANN202
"""验收**字段覆盖**（H5/P1）：`checked/total` 必须真实，界面不能笼统说"验收通过"。

判据来自论文映射（`docs/ai-harness-audit/findings.csv` H5）：
- verifier 只核对了命令效果的一部分时，必须照实说「n/m 字段」；
- 没有验收器的命令（如 `restore`）必须显示「未核对」，不能算通过；
- `unverified` 的 checked 必须是 0（没核对就别说核对了 1 个字段）。
"""

import json
import shlex
from copy import deepcopy

import pytest

from src.models.inventory import runs_out_date, worn_since_date
from src.services import ai_policy, ai_verify
from src.services import ai_verify_coverage as coverage


def _seed_inventory(sandbox, items: list[dict]) -> None:
    (sandbox / "inventory.json").write_text(
        json.dumps({"_version": 1, "items": items, "locations": []}, ensure_ascii=False),
        encoding="utf-8")


def test_add_item_reports_name_but_not_quantity() -> None:
    """`add_item` 只核对 name → 传了 name+quantity 时是 1/2，不是"全部通过"。"""
    checked, total, fields = coverage.coverage_of("add_item", {"name": "纸巾", "quantity": 2})
    assert (checked, total) == (1, 2), (checked, total)
    assert fields == ("name",)


def test_fields_that_were_not_passed_are_not_counted_in_the_denominator() -> None:
    """分母按传入的参数计，不据此推断执行器是否会应用默认值或改变状态。"""
    assert coverage.coverage_of("add_item", {"name": "纸巾"}) == (1, 1, ("name",))
    assert coverage.coverage_of("add_item", {"name": "纸巾", "quantity": 1}) == (
        1, 2, ("name",))
    assert coverage.coverage_of("update_item", {}) == (0, 0, ())
    assert coverage.coverage_of("update_item", {"notes": ""}) == (
        1, 1, ("notes",))


@pytest.mark.parametrize(
    ("operation", "effect", "post_state", "expected"),
    [
        ("complete_task", "status", "pending", ai_verify.MISMATCH),
        ("complete_task", "status", "archived_pending", ai_verify.MISMATCH),
        ("complete_task", "status", "missing", ai_verify.MISMATCH),
        ("complete_task", "status", "completed", ai_verify.VERIFIED),
        ("delete_item", "exists", "present", ai_verify.MISMATCH),
        ("delete_item", "exists", "deleted", ai_verify.VERIFIED),
    ],
)
def test_implicit_effects_are_counted_even_without_arguments(
        sandbox, operation, effect, post_state, expected) -> None:
    """隐式效果的覆盖计数必须与真实后态验收一致，不能只凭 OK 通过。"""
    assert coverage.coverage_of(operation, {}) == (1, 1, (effect,))
    command = f"python scripts/actions.py {operation} --id target"
    if operation == "complete_task":
        (sandbox / "semesters.json").write_text(
            json.dumps({"current_semester": "s_test"}), encoding="utf-8")
        semester = sandbox / "semesters" / "s_test"
        semester.mkdir(parents=True)
        state_path = semester / "tasks.json"
        task = {"id": "target", "title": "复习", "status": "pending"}
        initial = {"tasks": [task], "archived": []}
        after = {"tasks": [], "archived": []}
        if post_state == "pending":
            after["tasks"] = [task]
        elif post_state == "archived_pending":
            after["archived"] = [task]
        elif post_state == "completed":
            after["archived"] = [dict(task, status="completed")]
        expected_before = {"exists": True, "completed": False}
    else:
        state_path = sandbox / "inventory.json"
        item = {"id": "target", "name": "纸巾"}
        other = {"id": "other", "name": "牙膏"}
        initial = {"items": [item, other], "locations": []}
        after = initial if post_state == "present" else {
            "items": [other], "locations": []}
        expected_before = {"exists": True}
    state_path.write_text(json.dumps(initial, ensure_ascii=False), encoding="utf-8")
    before = ai_verify.observe(command, sandbox)
    assert before == expected_before
    state_path.write_text(json.dumps(after, ensure_ascii=False), encoding="utf-8")
    verdict = coverage.check_ex(command, before, f"OK {operation} target", sandbox)
    assert verdict.state == expected
    assert (verdict.checked, verdict.total, verdict.fields) == (1, 1, (effect,))
    assert verdict.resolves == (expected == ai_verify.VERIFIED)


def test_replace_plans_counts_each_plan_subfield() -> None:
    """`--plans` 分母按各计划的字段出现次数计，重叠字段也逐条计数。"""
    raw = json.dumps([
        {"title": "复习", "time_slot": 2},
        {"title": "运动", "note": "户外"},
    ], ensure_ascii=False)
    checked, total, fields = coverage.coverage_of("replace_plans", {"plans": raw})
    assert (checked, total) == (3, 3), (checked, total)
    assert fields == ("note", "time_slot", "title")


def test_replace_plans_slot_mismatch_is_not_verified(sandbox) -> None:
    """⭐ 标题相同、time_slot 不同 → 不能报 VERIFIED 1/1（H5 的 false success）。"""
    (sandbox / "daily_logs.json").write_text(json.dumps({
        "_version": 4,
        "logs": {},
        "plans": {"2026-11-02": [{"title": "复习", "time_slot": 1}]},
    }, ensure_ascii=False), encoding="utf-8")
    command = ('python scripts/actions.py replace_plans --date 2026-11-02 '
               '--plans \'[{"title":"复习","time_slot":2}]\'')
    before = ai_verify.observe(command, sandbox)
    verdict = coverage.check_ex(command, before, "OK replace_plans 2026-11-02 | 1 items", sandbox)
    assert verdict.state == ai_verify.MISMATCH
    assert verdict.total == 2 and verdict.checked == 2
    assert "time_slot" in verdict.detail
    assert not verdict.resolves


def test_replace_plans_matching_subfields_is_verified(sandbox) -> None:
    """后态已满足即可通过；这不是 replace_plans 命令实际执行过的证据。"""
    (sandbox / "daily_logs.json").write_text(json.dumps({
        "_version": 4,
        "logs": {},
        "plans": {"2026-11-02": [{"title": "复习", "time_slot": 2, "type": "custom"}]},
    }, ensure_ascii=False), encoding="utf-8")
    command = ('python scripts/actions.py replace_plans --date 2026-11-02 '
               '--plans \'[{"title":"复习","time_slot":2,"type":"custom"}]\'')
    before = ai_verify.observe(command, sandbox)
    verdict = coverage.check_ex(command, before, "OK replace_plans 2026-11-02 | 1 items", sandbox)
    assert verdict.state == ai_verify.VERIFIED
    assert (verdict.checked, verdict.total) == (3, 3)
    assert verdict.fields == ("time_slot", "title", "type")
    assert verdict.resolves
    assert "逐字段核对" in verdict.detail


def test_replace_plans_type_mismatch_is_not_verified(sandbox) -> None:
    """title/time_slot 都相同、仅 type 不符时，目标后态仍未满足。"""
    (sandbox / "daily_logs.json").write_text(json.dumps({
        "_version": 4,
        "logs": {},
        "plans": {"2026-11-02": [{"title": "复习", "time_slot": 2, "type": "course"}]},
    }, ensure_ascii=False), encoding="utf-8")
    command = ('python scripts/actions.py replace_plans --date 2026-11-02 '
               '--plans \'[{"title":"复习","time_slot":2,"type":"custom"}]\'')
    before = ai_verify.observe(command, sandbox)
    verdict = coverage.check_ex(command, before, "OK replace_plans 2026-11-02 | 1 items", sandbox)
    assert verdict.state == ai_verify.MISMATCH
    assert (verdict.checked, verdict.total) == (3, 3)
    assert verdict.fields == ("time_slot", "title", "type")
    assert not verdict.resolves
    assert "type: 期望 'custom'，实际 'course'" in verdict.detail


def test_restore_has_no_verifier_and_no_coverage(sandbox) -> None:
    """`restore` 不在 `_CHECKS` 里 → 必须显示"未核对"，而不是假装有分母。"""
    _seed_inventory(sandbox, [])
    assert coverage.coverage_of("restore", {"name": "inventory.json"}) == (0, 0, ())
    verdict = coverage.check_ex(
        'python scripts/actions.py restore --name "inventory.json" --yes',
        {}, "OK restore inventory.json", sandbox)
    assert verdict.state == ai_verify.UNVERIFIED
    assert "没有验收器" in verdict.detail
    assert verdict.checked == 0 and verdict.total == 0
    assert "未核对" in verdict.render()


def test_false_success_is_not_reported_as_verified(sandbox) -> None:
    """⭐ 命令回 OK 但没有真的写入 → 验收必须 MISMATCH，不能"通过"。"""
    _seed_inventory(sandbox, [])
    command = 'python scripts/actions.py add_item --name "牙膏" --quantity 2'
    before = ai_verify.observe(command, sandbox)
    verdict = coverage.check_ex(
        command, before, "OK add_item i_001", sandbox)
    assert verdict.state == ai_verify.MISMATCH
    assert verdict.partial and verdict.coverage_text() == "（1/2 字段）"


@pytest.mark.parametrize(
    "stored_quantity",
    [
        pytest.param(2, id="quantity_matches"),
        pytest.param(1, id="quantity_mismatch_not_checked"),
    ],
)
def test_partial_success_renders_the_real_coverage(sandbox, stored_quantity) -> None:
    """名称匹配即通过，但数量无论是否匹配都未核对，界面必须照实说 1/2。"""
    command = 'python scripts/actions.py add_item --name "牙膏" --quantity 2'
    _seed_inventory(sandbox, [])
    before = ai_verify.observe(command, sandbox)
    _seed_inventory(sandbox, [
        {"id": "i_001", "name": "牙膏", "quantity": stored_quantity},
    ])
    verdict = coverage.check_ex(command, before, "OK add_item i_001", sandbox)
    assert verdict.state == ai_verify.VERIFIED
    assert (verdict.checked, verdict.total) == (1, 2)
    assert verdict.fields == ("name",)
    assert verdict.partial
    assert "只核对了 1/2 字段" in verdict.render()


def test_every_write_operation_has_a_coverage_denominator() -> None:
    """写命令须有非空登记，且用独立的合法代表参数得到正分母。"""
    writes = {op for op, level in ai_policy.OP_LEVEL.items()
              if level in (ai_policy.LOW_WRITE, ai_policy.HIGH_WRITE)}
    assert writes, "权限表中没有写命令，无法检查覆盖度分母"
    registered = set(coverage._EFFECT_FIELDS) | set(coverage._IMPLICIT_FIELDS)
    missing = sorted(writes - registered)
    assert not missing, f"这些写命令没有覆盖度登记：{missing}"

    # 不从覆盖度登记表生成参数，否则登记漏字段时，样例也会跟着漏掉。
    # 参数对应 CLI 的显式输入；这里只计算分母，不执行命令或读取业务数据。
    representative_args = {
        "add_task": {"title": "复习", "due": "2026-12-01"},
        "complete_task": {"id": "t_test"},
        "add_exam": {"course": "高数", "date": "2026-12-01"},
        "add_habit": {"name": "复习", "schedule": "daily/1"},
        "log_habit": {"id": "h_test"},
        "add_plan": {"date": "2026-12-01", "title": "复习", "slot": "1"},
        "complete_plan": {"date": "2026-12-01", "index": "1"},
        "delete_plan": {"date": "2026-12-01", "index": "1"},
        "replace_plans": {
            "date": "2026-12-01",
            "plans": json.dumps([{"title": "复习", "time_slot": 1}], ensure_ascii=False),
        },
        "add_course": {"name": "高数", "day": "1", "weeks": "1-16", "slots": "1-2"},
        "update_course": {"id": "c_test", "name": "高数"},
        "delete_course": {"id": "c_test"},
        "add_item": {"name": "纸巾"},
        "update_item": {"id": "i_test", "name": "纸巾"},
        "delete_item": {"id": "i_test"},
        "consume": {"id": "i_test", "amount": "1"},
        "add_location": {"name": "书桌"},
        "set_locations": {"values": "书桌,衣柜"},
        "add_expense": {"amount": "12.50", "category": "food"},
        "add_saving": {"amount": "100"},
        "delete_expense": {"id": "e_test"},
        "finance_set": {"balance": "100"},
        "log_study": {"subject": "math", "minutes": "30"},
        "add_mistake": {"subject": "math", "topic": "极限"},
        "review_mistake": {"id": "m_test"},
        "master_mistake": {"id": "m_test"},
        "add_mock": {"subject": "math", "score": "100", "full_score": "150"},
        "study_set_target": {"date": "2027-12-25", "daily_goal": "120"},
    }
    missing_examples = sorted(writes - set(representative_args))
    assert not missing_examples, f"这些写命令没有合法代表参数：{missing_examples}"
    empty = sorted(op for op in writes if not (
        coverage._EFFECT_FIELDS.get(op) or coverage._IMPLICIT_FIELDS.get(op)))
    assert not empty, f"这些写命令的覆盖度登记字段为空：{empty}"
    zero_total = sorted(
        op for op in writes
        if coverage.coverage_of(op, representative_args[op])[1] <= 0)
    assert not zero_total, f"这些写命令使用合法代表参数时覆盖度分母不为正：{zero_total}"


@pytest.mark.parametrize(
    ("table_name", "operation"),
    [
        ("_EFFECT_FIELDS", "add_item"),
        ("_IMPLICIT_FIELDS", "complete_task"),
        ("_EFFECT_FIELDS", "replace_plans"),
    ],
)
def test_write_coverage_guard_rejects_empty_registered_fields(
        monkeypatch, table_name, operation) -> None:
    """保留登记键但清空字段也须失败，包括单独处理 JSON 的 replace_plans。"""
    monkeypatch.setitem(getattr(coverage, table_name), operation, ())
    with pytest.raises(AssertionError, match="覆盖度登记字段为空") as error:
        test_every_write_operation_has_a_coverage_denominator()
    assert operation in str(error.value)


def test_write_coverage_guard_rejects_an_empty_write_set(monkeypatch) -> None:
    monkeypatch.setattr(ai_policy, "OP_LEVEL", {})
    with pytest.raises(AssertionError, match="权限表中没有写命令"):
        test_every_write_operation_has_a_coverage_denominator()


def test_write_coverage_guard_checks_the_computed_denominator(monkeypatch) -> None:
    """即使登记非空，coverage_of 回退为 0/0 时也不能放行。"""
    original = coverage.coverage_of

    def zero_total_for_add_item(operation, args):
        if operation == "add_item":
            return 0, 0, ()
        return original(operation, args)

    monkeypatch.setattr(coverage, "coverage_of", zero_total_for_add_item)
    with pytest.raises(AssertionError, match="覆盖度分母不为正") as error:
        test_every_write_operation_has_a_coverage_denominator()
    assert "add_item" in str(error.value)


# 独立于覆盖度登记的 CLI 值、落盘字段、正确值和反例值。
# 这里只约束验收器回读，不把构造后态说成 CLI 已执行的证据。
_UPDATE_ITEM_FIELD_EXAMPLES = {
    "name": ("目标名称", "name", "目标名称", "错误名称"),
    "group": ("daily", "group", "daily", "reserve"),
    "category": ("日用", "category", "日用", "办公"),
    "quantity": ("4", "quantity", 4, 5),
    "status": ("active", "status", "active", "inactive"),
    "unit": ("盒", "unit", "盒", "袋"),
    "location": ("书桌", "location", "书桌", "衣柜"),
    "tags": ("日用,补货", "tags", ["日用", "补货"], ["日用"]),
    "notes": ("目标备注", "notes", "目标备注", "错误备注"),
    "min_qty": ("2", "min_quantity", 2, 3),
    "min_doses": ("3", "min_doses", 3, 4),
    "doses_per_unit": ("5", "doses_per_unit", 5, 6),
    "instances": ('[{"id":"part_a"}]', "instances",
                  [{"id": "part_a"}], [{"id": "part_b"}]),
    "membership": ('{"level":"standard"}', "membership",
                   {"level": "standard"}, {"level": "other"}),
    "billing_type": ("monthly", "billing_type", "monthly", "yearly"),
    "amount": ("12.50", "amount", 12.5, 13.5),
    "due_day": ("10", "due_day", 10, 11),
    "installments": ("12", "installments", 12, 11),
    "runs_out": ("2026-12-10", "runs_out_on", "2026-12-10", "2026-12-11"),
    "runs_out_months": ("2", "runs_out_on",
                        lambda: runs_out_date(2), lambda: runs_out_date(3)),
    "stock_target": ("6", "stock_target", 6, 7),
    "expires": ("2027-01-10", "expires_on", "2027-01-10", "2027-01-11"),
    "remind_before": ("7", "remind_before_days", 7, 8),
    "worn_days": ("3", "worn_since",
                  lambda: worn_since_date(3), lambda: worn_since_date(4)),
    "needs_wash": ("yes", "needs_wash", True, False),
}


def _assert_declared_item_field_is_checked(sandbox, field) -> None:
    raw, stored_field, expected, wrong = _UPDATE_ITEM_FIELD_EXAMPLES[field]
    expected = expected() if callable(expected) else deepcopy(expected)
    wrong = wrong() if callable(wrong) else deepcopy(wrong)
    # name/notes 是独立的通过条件：移除目标字段的比较后，不能因没有可验字段
    # 而偶然返回 unverified；下面的变异测试必须真正暴露错误放行。
    args = {"id": "target", "name": "对照物品", "notes": "对照备注", field: raw}
    parts = ["python", "scripts/actions.py", "update_item"]
    for key, value in args.items():
        parts.extend((f"--{key.replace('_', '-')}", value))
    command = shlex.join(parts)
    initial = {"id": "target", "name": "原物品", "notes": "原备注",
               "quantity": 2, "doses_per_unit": 3, "remaining_doses": 6}
    _seed_inventory(sandbox, [initial])
    before = ai_verify.observe(command, sandbox)
    assert before, "必须使用真实的前态观察结果"
    after = dict(initial, name=args["name"], notes=args["notes"])
    after[stored_field] = expected
    if field == "quantity":
        after["remaining_doses"] = 12
    elif field == "doses_per_unit":
        after["remaining_doses"] = 10
    elif field == "status":
        after["status_locked"] = True
    expected_fields = tuple(sorted(set(args) - {"id"}))
    _seed_inventory(sandbox, [after])
    matched = coverage.check_ex(command, before, "OK update_item target", sandbox)
    assert matched.state == ai_verify.VERIFIED, (field, matched)
    assert matched.resolves
    assert (matched.checked, matched.total, matched.fields) == (
        len(expected_fields), len(expected_fields), expected_fields)

    # ID、其它显式字段及派生字段都保持正确，仅破坏被声明核对的落盘字段。
    bad_after = deepcopy(after)
    bad_after[stored_field] = wrong
    assert {key for key in after if after[key] != bad_after[key]} == {stored_field}
    _seed_inventory(sandbox, [bad_after])
    mismatched = coverage.check_ex(command, before, "OK update_item target", sandbox)
    assert mismatched.state == ai_verify.MISMATCH, (
        f"update_item.{field} 单字段错误后态未被拒绝：{mismatched}")
    assert not mismatched.resolves
    assert (mismatched.checked, mismatched.total, mismatched.fields) == (
        len(expected_fields), len(expected_fields), expected_fields)


@pytest.mark.parametrize("field", tuple(_UPDATE_ITEM_FIELD_EXAMPLES))
def test_declared_item_fields_reject_single_field_post_state_errors(sandbox, field) -> None:
    """每个 update_item 声明字段都有正确后态对照和只错该字段的真实回读反例。"""
    assert field in coverage._VERIFIED_FIELDS["update_item"]
    _assert_declared_item_field_is_checked(sandbox, field)


@pytest.mark.parametrize("field", tuple(_UPDATE_ITEM_FIELD_EXAMPLES))
def test_field_behavior_guard_rejects_a_verifier_that_ignores_the_field(
        sandbox, monkeypatch, field) -> None:
    """登记不变，真实验收器少比较一个字段时，行为反例必须失败。"""
    registered = coverage._VERIFIED_FIELDS["update_item"]
    original = ai_verify._CHECKS["update_item"]

    def ignore_one_requested_field(before, args, data_dir):
        remaining = {key: value for key, value in args.items() if key != field}
        return original(before, remaining, data_dir)

    monkeypatch.setitem(ai_verify._CHECKS, "update_item", ignore_one_requested_field)
    with pytest.raises(AssertionError, match="单字段错误后态未被拒绝") as error:
        _assert_declared_item_field_is_checked(sandbox, field)
    assert f"update_item.{field}" in str(error.value)
    assert coverage._VERIFIED_FIELDS["update_item"] == registered


def test_verified_fields_are_a_subset_of_effect_fields() -> None:
    """检查登记边界；update_item 的全部声明字段另有独立的行为反例。"""
    for operation, verified in coverage._VERIFIED_FIELDS.items():
        assert operation in ai_verify._CHECKS, f"{operation} 有核对字段但没有验收器"
        assert len(verified) == len(set(verified)), f"{operation} 重复登记核对字段"
        effects = set(coverage._EFFECT_FIELDS.get(operation, ()))
        effects |= set(coverage._IMPLICIT_FIELDS.get(operation, ()))
        assert set(verified) <= effects, (operation, set(verified) - effects)
    assert set(_UPDATE_ITEM_FIELD_EXAMPLES) == set(coverage._VERIFIED_FIELDS["update_item"]), (
        "update_item 声明字段与行为反例不一致")


@pytest.mark.parametrize(
    ("verdicts", "expected"),
    [
        pytest.param([], "", id="empty"),
        pytest.param(
            [coverage.Verdict(ai_verify.VERIFIED, "「牙膏」在清单里", 1, 2, ("name",))],
            f"\n[验收]\n  {ai_verify.VERIFIED}: 「牙膏」在清单里（1/2 字段）",
            id="partial",
        ),
        pytest.param(
            [
                coverage.Verdict(ai_verify.FAILED, "命令执行失败", 0, 1, ()),
                coverage.Verdict(ai_verify.VERIFIED, "「水杯」名称与数量一致",
                                 2, 2, ("name", "quantity")),
                coverage.Verdict(ai_verify.UNVERIFIED, "「牙刷」未核对任何字段", 0, 3, ()),
                coverage.Verdict(ai_verify.MISMATCH, "「纸巾」数量不符", 1, 2, ("quantity",)),
                coverage.Verdict(ai_verify.UNVERIFIED, "restore 没有验收器", 0, 0, ()),
            ],
            "\n[验收]\n"
            f"  {ai_verify.FAILED}: 命令执行失败（0/1 字段）\n"
            f"  {ai_verify.VERIFIED}: 「水杯」名称与数量一致（2/2 字段）\n"
            f"  {ai_verify.UNVERIFIED}: 「牙刷」未核对任何字段（0/3 字段）\n"
            f"  {ai_verify.MISMATCH}: 「纸巾」数量不符（1/2 字段）\n"
            f"  {ai_verify.UNVERIFIED}: restore 没有验收器",
            id="mixed_states_and_coverage",
        ),
        pytest.param(
            [
                coverage.Verdict(ai_verify.VERIFIED, "计划逐字段一致",
                                 3, 3, ("note", "time_slot", "title")),
                coverage.Verdict(ai_verify.VERIFIED, "仅核对两条计划标题",
                                 2, 4, ("title", "title")),
            ],
            "\n[验收]\n"
            f"  {ai_verify.VERIFIED}: 计划逐字段一致（3/3 字段）\n"
            f"  {ai_verify.VERIFIED}: 仅核对两条计划标题（2/4 字段）",
            id="same_state_distinct_details_and_ratios",
        ),
    ],
)
def test_summary_includes_checked_over_total(verdicts, expected) -> None:
    """精确约束汇总格式与输入顺序，不代表命令执行或真实 UI 已验证。"""
    assert coverage.summarize_verdicts(verdicts) == expected
