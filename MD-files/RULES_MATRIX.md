# 规则 → 判定脚本 对照表

> 由 gen_rules_matrix.py 生成，勿手改生成区。唯一真值是 `scripts/governance_rules.json`，
> 包括 auto/model/policy；生成区禁止手改。`mode` 表示判定主体，`level` 表示阻断级别。

## 判定方式说明

| mode | 判定主体 |
|---|---|
| `auto` | 脚本自动判定，检查点必须为可验证的 Python 符号 |
| `model` | 脚本只标注和取样，判定交给模型复核 |
| `policy` | 由运行环境或流程保证，人工确认 |

| level | 失败后果 |
|---|---|
| `block` | 必须为零；门禁执行失败则阻断 |
| `ratchet` | 存量基线只许下降；新增即阻断 |
| `report` | 只报告，不作为阻断条件 |

生成区之外的说明为人工维护模板。重新生成用 `python scripts/gen_rules_matrix.py`，
只比较用 `python scripts/gen_rules_matrix.py --check`；登记表校验用
`python scripts/check_rules_consistency.py`。均应使用项目 venv 解释器。

<!-- BEGIN GENERATED RULES: gen_rules_matrix.py -->

由 gen_rules_matrix.py 生成，勿手改。

## A. 结构与分层

| 编号 | 规则 | 检查点 | mode | 级别 | 备注 |
|---|---|---|---|---|---|
| S-01 | 顶层目录与根文件白名单 | scripts/check_quality.py::check_top_level | auto | block | git 跟踪项 |
| S-02 | 分层 ui → services → models，禁反向 | scripts/check_quality.py::run_console_tool | auto | block | 契约在 `.importlinter` |
| S-03 | 模块间无循环依赖 | scripts/check_import_cycles.py::main；scripts/ci_local.py::_steps | auto | ratchet | 全 src 环组登记在 scripts/import_cycles_baseline.json；新增环或基线过期失败；--allow-stale 仅过渡期用 |
| S-04 | 模块只能通过公开入口互相调用 | scripts/check_public_api.py::main；scripts/ci_local.py::_steps | auto | ratchet | R1 私有符号 59 / R2 facade 旁路 44 / R3 方向 3；基线 105 条，只减；新增或过期失败 |
| S-05 | 目录/文件命名与职责一致（__init__ 仅导出；禁杂物文件名） | MD-files/MODEL_REVIEW_RULES.md::S-05 | model | report | 命名语义无法静态判定 |
| S-06 | 无临时/调试文件入库 | scripts/check_quality.py::check_top_level | auto | block | 仅顶层白名单与 ruff；目录内临时文件语义需复核 |

## B. 令牌化与参数化

| 编号 | 规则 | 检查点 | mode | 级别 | 备注 |
|---|---|---|---|---|---|
| T-01 | 颜色只来自 tokens | scripts/check_ui_tokens.py::_find_color_findings | auto | block | hex/rgb 字面量 |
| T-02 | 字号/间距/尺寸走 token | scripts/check_ui_tokens.py::check_line | auto | block | `--check-px` |
| T-03 | QSS 选择器合法 | scripts/check_ui_tokens.py::_find_qss_class_findings | auto | block | 自定义类名无效 |
| T-04 | tokens 真值与生成文档同步 | tests/test_design_tokens_sync.py::test_design_tokens_doc_in_sync | auto | block | 只验证 DESIGN_TOKENS.md，不宣称验证生成代码 |
| T-05 | 令牌命名可读且成体系 | MD-files/MODEL_REVIEW_RULES.md::T-05 | model | report | 脚本只能查拼写 |
| T-06 | 阈值/超时集中定义 | scripts/check_architecture.py::magic_report | auto | report | 三类：设计值走 tokens、业务阈值走常量/配置、局部字面量允许；settings.ini 可设 [dev] 分区（不显示在设置界面）；全量分类审查见 PLAN |
| T-07 | 间距/圆角/动效时长参数化 | scripts/check_ui_tokens.py::check_line | auto | ratchet | 尺寸/px 棘轮；动效语义复核，时长候选见 T-06 |
| T-08 | 重复字面量抽常量 | MD-files/MODEL_REVIEW_RULES.md::T-08 | model | report | 与 T-06 重叠；全量审查时统一处理，暂不单独升级 |

## C. 可维护性

| 编号 | 规则 | 检查点 | mode | 级别 | 备注 |
|---|---|---|---|---|---|
| C-01 | 文件 ≤800 / 类 ≤400 / 函数 ≤60 行 | scripts/check_quality.py::check_sizes | auto | ratchet |  |
| C-02 | 圈复杂度无 C 级 | scripts/check_quality.py::run_tool | auto | block |  |
| C-03 | 无死代码 | scripts/check_quality.py::run_tool | auto | block |  |
| C-04 | 禁止静默吞异常 | scripts/check_quality.py::check_silent_swallow | auto | block |  |
| C-05 | ID 禁 len()+1 | scripts/quality_ast.py::id_generation_lines | auto | block |  |
| C-06 | 日志可静态剥离 | scripts/check_quality.py::check_log_embedded | auto | block |  |
| C-07 | 嵌套深度/参数个数受控 | scripts/ci_local.py::_steps | auto | block | 启用 PLR0912/13/15；ruff 缺失，现状清单与精确 per-file ignore 待宿主，不添加猜测豁免 |
| C-08 | 重复代码率 | scripts/check_public_api.py::main；scripts/ci_local.py::_steps | auto | ratchet | R1 私有符号 59 / R2 facade 旁路 44 / R3 方向 3；基线 105 条，只减；新增或过期失败 |
| C-09 | 抽象层次合理（避免过早/过度抽象） | MD-files/MODEL_REVIEW_RULES.md::C-09 | model | report | 人工判断 |
| C-10 | 注释解释"为什么"而非"做什么" | MD-files/MODEL_REVIEW_RULES.md::C-10 | model | report | 人工判断 |
| C-11 | 命名表意（不用 data/obj/tmp 之类） | MD-files/MODEL_REVIEW_RULES.md::C-11 | model | report | 人工判断 |
| C-12 | 错误处理策略恰当（类型/恢复/上报） | MD-files/MODEL_REVIEW_RULES.md::C-12 | model | report | 静态只能查吞异常 |

## D. 测试

| 编号 | 规则 | 检查点 | mode | 级别 | 备注 |
|---|---|---|---|---|---|
| X-01 | 测试必须能失败 | scripts/check_test_hygiene.py::has_assertion | auto | ratchet |  |
| X-02 | 测试不联网 | scripts/check_test_hygiene.py::scan_function | auto | ratchet |  |
| X-03 | 测试不靠 sleep 同步 | scripts/check_test_hygiene.py::scan_function | auto | ratchet |  |
| X-04 | 测试不吞异常 | scripts/check_test_hygiene.py::scan_function | auto | ratchet | 棘轮：不得新增；改动到含存量违规的文件时由 X-09 强制清理 |
| X-05 | 数据写入测试用 sandbox | MD-files/MODEL_REVIEW_RULES.md::X-05 | model | report | 可做 AST 启发式，先人工 |
| X-06 | 覆盖率地板 | scripts/ci_local.py::_steps | auto | block | 当前 50% |
| X-07 | 测试命名描述行为 | MD-files/MODEL_REVIEW_RULES.md::X-07 | model | report | 人工判断 |
| X-08 | 断言强度（不只断言非空） | MD-files/MODEL_REVIEW_RULES.md::X-08 | model | report | 人工判断 |
| X-09 | 碰了就修：改动含存量违规的测试文件必须清零 | scripts/check_touch_it_fix.py::main | auto | block | 改动文件 ∩ test_hygiene_baseline；存量条目必须先清掉再提交 |
| X-10 | 变更行覆盖：本次改动的可执行行必须有测试覆盖 | scripts/check_diff_coverage.py::main | auto | block | 默认下限 80%，只查 src/ 与 scripts/；数据来自 pytest --cov-report=json |

## E. 文档与治理

| 编号 | 规则 | 检查点 | mode | 级别 | 备注 |
|---|---|---|---|---|---|
| D-01 | AGENTS.md 引用文件存在 | scripts/check_docs_refs.py::check_paths | auto | block |  |
| D-02 | 规则编号不悬空 | scripts/check_docs_refs.py::check_rules | auto | block |  |
| D-03 | 每条规则有检查点 | scripts/governance_report.py::check_enforcement；scripts/check_rules_consistency.py::validate_rules | auto | block | 未覆盖集合棘轮 |
| D-04 | 文档结论与代码一致 | MD-files/MODEL_REVIEW_RULES.md::D-04 | model | report | 语义判断 |
| D-05 | 命令示例可执行 | scripts/check_docs_refs.py::check_commands | auto | block | AGENTS 行内/代码块 Python 脚本路径与 argparse 帮助参数静态预检；运行环境待宿主验证 |

## F. 安全与数据

| 编号 | 规则 | 检查点 | mode | 级别 | 备注 |
|---|---|---|---|---|---|
| E-01 | 密钥不入库 | scripts/check_quality.py::check_new_secrets | auto | block |  |
| E-02 | 依赖无已知高危漏洞 | scripts/ci_local.py::_steps | auto | block | 默认 pip-audit -r requirements.lock.txt；离线 --no-audit 显式跳过，本轮禁止执行审计 |
| E-03 | 不用 eval/exec/shell=True | scripts/ci_local.py::_steps | auto | block | 已由 ruff 覆盖 |
| E-04 | 数据只经两条写入路径 | scripts/check_data_writes.py::violations | auto | ratchet | 文件内静态 data JSON 写入白名单/调用次数棘轮；动态路径需复核 |
| E-05 | schema 变更带版本与迁移 | MD-files/MODEL_REVIEW_RULES.md::E-05 | model | report | 语义判断 |
| E-06 | 写入前备份、可回滚 | MD-files/MODEL_REVIEW_RULES.md::E-06 | model | report | 行为验证 |

## G. 进程与协作

| 编号 | 规则 | 检查点 | mode | 级别 | 备注 |
|---|---|---|---|---|---|
| P-01 | 提交信息格式 | scripts/check_commit_msg.py::validate_message；scripts/ci_local.py::_steps | auto | report | 校验器失败即非零；hook 模板未安装、CI 为 --commit-msg-file 可选，不能宣称默认强制 |
| P-02 | Agent 只 commit 不 push | — | policy | report | 由 harness 保证 |
| P-03 | 并行 Agent 不越界写 | MD-files/MODEL_REVIEW_RULES.md::P-03 | model | report | 运行期约定 |
| P-04 | 单实例 key / 托盘闪烁保留 | scripts/check_architecture.py::check_redlines | auto | block | AST 定义存在/唯一、QTimer 构造与 connect/start/stop；不保证 key 值和超时未变 |
| P-05 | 推送前验收：功能符合预期且不破坏原有功能 | MD-files/MODEL_REVIEW_RULES.md::P-05 | model | report | 破坏 = 原功能失效，或原功能的时间/空间开销变大；正常使用甚至更快不算破坏；功能正常但开销增加必须在推送说明里附数据并讨论 |

## H. 文案与体验

| 编号 | 规则 | 检查点 | mode | 级别 | 备注 |
|---|---|---|---|---|---|
| H-01 | 界面文案符合规范（机械子集） | scripts/check_text_style.py::scan_catalogs；scripts/ci_local.py::_steps | auto | ratchet | 指示词/按钮句式/符号当词/自夸/漏底/公文腔/tooltip 过长；判断类由 ux-writer 复核 |

<!-- END GENERATED RULES -->

## 需要模型复核的规则（脚本只标注）

共 14 条：S-05、T-05、T-08、C-09、C-10、C-11、C-12、X-05、X-07、X-08、D-04、E-05、E-06、P-03。

它们共同特点：**判定依赖语义**（命名是否表意、抽象是否过度、取舍是否合理、文档结论是否与代码一致），
脚本只能做到：

1. 列出规则；
2. 给出取样范围（按规则类型：全量 / 变更文件 / 高风险目录）；
3. 规定输出格式（方法 → 证据 → 判定 → 理由），便于回填和复核。
