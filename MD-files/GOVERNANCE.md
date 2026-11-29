# 治理与监督：标准 + 门禁

> 本文件回答两个问题：**什么算"做对了"**（标准），以及**谁来保证它一直对**（门禁）。
> 规则的可执行版本在 `scripts/governance_rules.json`；覆盖率由 `scripts/governance_report.py` 统计。

49 条规则的唯一登记来源是 `scripts/governance_rules.json`，完整对照见
`MD-files/RULES_MATRIX.md`。矩阵标记区由 `scripts/gen_rules_matrix.py` 生成，禁止手改；
本文件的分类表只解释检查边界，不另立规则编号或覆盖率口径。

登记项的 `mode` 分为 `auto`、`model`、`policy`；`checker` 指向脚本符号或配置。
`auto` 必须有有效的 `enforced_by`，其中 `路径::符号` 用 AST 校验真实定义；
`model` 必须有 `MD-files/MODEL_REVIEW_RULES.md` 同名编号小节，且不能标为 `block`。
治理门禁还检查 ID 唯一、生成矩阵一致性；只统计自动检查点，不把模型或流程约束计入自动覆盖。

## 1. 三条基本原则

这三条来自各家公开实践，也是本项目的取舍依据：

1. **指令分两类：非确定 vs 确定。**
   `AGENTS.md`、提示词、skill 里的规则是**非确定**的——模型通常执行，但可以自行判断例外。
   门禁、钩子、权限规则是**确定**的——每次都必须执行。
   一条规则如果"每次都必须成立"，它就不该只写在 AGENTS.md 里，必须有检查点。
   （Anthropic《Best practices for Claude Code》：CLAUDE.md 是建议性的，hook / permission 才是确定的。）

2. **只写模型无法从代码推断的东西，并且写短。**
   AGENTS.md 里该有的是：命令、坑、无法从代码看出的决策、纠正过两次的错误。
   不该有的是：目录结构描述、API 文档、历史变更、"现状待整改"。
   官方建议单个文件 **< 200 行**，越长越容易失焦。
   （Anthropic memory 文档；agents.md 官方 FAQ。）

3. **架构约束要变成适应度函数（fitness function）。**
   "UI 不得依赖 Services 的内部实现"是意图书；`import-linter` 的 layers 契约才是可执行的约束。
   任何"重要但只能靠自觉"的架构决定，都应该有一个客观、可重复、会失败/通过的检查。
   （Ford/Parsons/Kua《Building Evolutionary Architectures》；import-linter、ArchUnit 等实践。）

## 2. 标准清单

分七类。每条都有：标准 → 度量 → 门禁 → 阻断级别。

### 2.1 结构（S）

| 标准 | 度量 | 门禁 | 级别 |
|---|---|---|---|
| 顶层目录与根文件受控 | 白名单外的新目录/文件数 | `check_quality.py` TOP-DIR | 阻断 |
| 分层依赖方向 `ui → services → models`，禁止反向 | 违约 import 数 | `check_quality.py` IMPORT-LINTER（契约在 `.importlinter`） | 阻断 |
| 模块之间无循环依赖 | 新增环内边 / 基线过期条数 | `check_import_cycles.py --strict --baseline` | 棘轮 |
| 模块通过公开入口互相调用 | 新增私有符号 / facade 旁路 / 方向例外数 | `check_public_api.py --strict --policy --baseline` | 棘轮 |

### 2.2 令牌化与参数化（T）

| 标准 | 度量 | 门禁 | 级别 |
|---|---|---|---|
| 颜色只来自 `design/tokens.json` | 字面量 hex/rgb 数 | `check_ui_tokens.py` COLOR | 阻断 |
| 字号/间距/尺寸走 `SIZE_*` / tokens | 生硬 px、固定尺寸字面量数 | `check_ui_tokens.py` PX / SIZE-LIT | 阻断 |
| QSS 选择器只用 `#objectName` 或 Qt 内置类名 | 自定义类名选择器数 | `check_ui_tokens.py` QSS-CLASS | 阻断 |
| tokens 单一真值与生成文档同步 | DESIGN_TOKENS.md 与源不一致数 | `tests/test_design_tokens_sync.py` | 阻断 |
| 阈值/超时集中定义 | UI Qt 时长/尺寸调用中的数字候选 | `check_architecture.py` MAGIC（只报告） | 报告 |
| 用户可见文本走 i18n | `src/ui` 未国际化中文字面量 | `check_quality.py` I18N（棘轮） | 棘轮 |

带 `token-check: ignore` 的行级豁免是允许的，但只用于"这里确实不是设计值"（例如图标底色），
豁免理由写在注释里。

### 2.3 可维护性（C）

| 标准 | 度量 | 门禁 | 级别 |
|---|---|---|---|
| 文件 ≤800 行 / 类 ≤400 行 / 函数 ≤60 行 | 超限项 | `check_quality.py` SIZE（棘轮） | 棘轮 |
| 圈复杂度不出现 C 级及以上 | radon C/D/E 数 | `check_quality.py` RADON | 阻断 |
| 无死代码 | vulture ≥80 置信度项 | `check_quality.py` VULTURE | 阻断 |
| 禁止静默吞异常 | `except: pass` 数 | `check_quality.py` SILENT | 阻断 |
| ID 生成禁止 `len()+1` | 违规数 | `check_quality.py` ID-GEN | 阻断 |
| 日志可静态剥离 | 嵌在表达式里的日志数 | `check_quality.py` LOG-STRIP | 阻断 |
| 分支/参数/语句数量受控 | PLR0912 / PLR0913 / PLR0915 | `pyproject.toml` 已启用；30 文件已据 HEAD/工作区 AST 存量证据逐规则豁免，真实 Ruff 诊断待宿主复核 | 阻断 |

### 2.4 文档一致性（D）

| 标准 | 度量 | 门禁 | 级别 |
|---|---|---|---|
| AGENTS.md 点名的文件必须存在 | 缺失引用数 | `check_docs_refs.py` | 阻断 |
| 规则编号不悬空 | 未定义的 `R-00x` 数 | `check_docs_refs.py` RULE | 阻断 |
| 每条规则都有检查点 | 未覆盖规则数 | `governance_report.py`（棘轮） | 阻断 |
| AGENTS 命令示例路径与帮助参数有效 | 静态错误数 | `check_docs_refs.py` COMMAND；不执行命令 | 阻断 |

### 2.5 测试质量（X）

| 标准 | 度量 | 门禁 | 级别 |
|---|---|---|---|
| 每个测试都要能失败 | 无 assert / `pytest.raises` 的测试数 | `check_test_hygiene.py` NO-ASSERT | 棘轮 |
| 测试不联网 | 网络调用点数 | `check_test_hygiene.py` NETWORK | 棘轮 |
| 不用 sleep 同步 | `sleep` 调用数 | `check_test_hygiene.py` SLEEP | 棘轮 |
| 不吞异常 | `except: pass` 数 | `check_test_hygiene.py` BARE-EXCEPT | 棘轮 |
| 数据写入测试必须隔离 | 用 `sandbox` fixture 的比例 | 代码评审 + `tests/conftest.py` | 人工 |

覆盖率只是"被执行过"的下限，不是质量证明；`ci_local.py` 里有 `--cov-fail-under=50` 的地板，
不要为了过门禁写空断言测试。

### 2.6 安全（E）

| 标准 | 度量 | 门禁 | 级别 |
|---|---|---|---|
| 密钥不入库 | `data/settings.ini` 是否被跟踪、detect-secrets 新命中 | `check_quality.py` SECRET / SECRETS | 阻断 |
| 依赖无已知高危漏洞 | pip-audit 结果 | `ci_local.py` 默认审计锁文件，发现漏洞或工具失败即非零 | 阻断 |
| data JSON 写入限定所属模块 | 白名单外静态可追踪写调用的新增指纹/次数 | `check_data_writes.py` DATA-WRITE | 棘轮 |

数据写入白名单仅包含 `src/models/base.py` 和 `src/services/` 下的
`data_manager.py`、`weather_store.py`、`ai_undo.py`、`plugin_manager.py`、`settings_manager.py`。
检查只读取源码，不访问真实数据；动态路径、跨函数路径与导入别名仍需复核，不能据此断言全部写入路径已被证明。

### 2.7 提交与协作（P）

| 标准 | 度量 | 门禁 | 级别 |
|---|---|---|---|
| 英文 ASCII 单行提交信息 ≤60 字符，`fix:/feat:/docs:/chore:/refactor:` | 不合规提交数 | `check_commit_msg.py`；hook 模板与 CI 可选步骤见 §3.1 | 报告 |
| Agent 只 commit 不 push | push 次数 | 由运行环境权限控制 | 人工 |
| 并行 Agent 各自的范围与产出目录 | 越界写入数 | 运行期约定（AGENTS §10） | 人工 |
| 单实例 key / 托盘闪烁保留 | 真实定义存在/唯一，QTimer 构造与 connect/start/stop | `check_architecture.py` REDLINE | 阻断 |

REDLINE 不比较 key 的字面值或超时，涉及这两项的变更仍须审查。

### 2.8 界面文案（H）

| 标准 | 度量 | 门禁 | 级别 |
|---|---|---|---|
| 用户可见文案不出现指示词、按钮句式、符号当词、自夸、漏底、公文腔、过长 tooltip | 基线外新增 / 基线过期条数 | `check_text_style.py --strict` | 棘轮 |
| 文案的立场、信息分档、容器选择、一物多名 | 按屏审查表 | `ux-writer` skill + 模型复核 | 人工 |

机械层只扫 `src/i18n/zh-CN.d/*.json`；判断层使用 `ux-writer` skill，
先出策略卡与按屏减法，再逐句给改法和理由。基线只许减。

### 2.9 重复代码（C-08）

| 标准 | 度量 | 门禁 | 级别 |
|---|---|---|---|
| 不新增业务重复 | 归一化重复组数 / 出现位置 | `check_duplicate_code.py --report`（手动/定期） | 报告 |

口径：≥8 个归一化保留行且 ≥160 字符，100% 文本相等；子组被更大组完全覆盖时丢弃。
报告器只读、可复现；P1 不接 CI，P2 再决定基线。判断类问题（样例/协议/业务规则）由人工裁决。

## 3. 执行入口

```bash
.venv\Scripts\python.exe scripts/ci_local.py --keep-going
```

顺序：编译 → ruff → UI 令牌 → 工程规范 → 文档引用 → 文案风格 → 治理覆盖 → 测试卫生 → 合成数据验收 → 依赖一致性 → pytest（含覆盖率地板）→ 可选提交信息检查 → 锁文件漏洞审计。
CI（`.github/workflows/ci.yml`）调用同一入口；是否实际全绿仍以各环境执行结果为准。
离线可加 `--no-audit`，脚本会明确提示跳过；这类结果不代表完整 CI 全绿。
旧 `--audit` 参数保留兼容，审计默认已开启。本轮容器未执行审计。

### 3.1 提交消息校验与本地 hook

直接校验消息文件：`.venv\Scripts\python.exe scripts/check_commit_msg.py .git/COMMIT_EDITMSG`。
统一门禁可加 `--commit-msg-file .git/COMMIT_EDITMSG`；默认 CI 不校验提交消息，
因此 P-01 保持 report，不能把提供模板当成全仓强制执行。

安装前在 Git Bash 执行 `git config --get core.hooksPath` 和 `git rev-parse --git-path hooks`，
确认实际 hook 目录位于本仓库内；若配置到了仓库外，先取得工作区外写入同意。
下面只供确认路径后手动安装；已有 hook 时保留原文件，将检查调用人工合并进去：

```bash
hook_dir=$(git rev-parse --git-path hooks)
if test -e "$hook_dir/commit-msg" || test -L "$hook_dir/commit-msg"; then
    printf '%s\n' 'Existing commit-msg hook found; merge manually.'
else
    mkdir -p "$hook_dir" &&
    cp scripts/hooks/commit-msg "$hook_dir/commit-msg" &&
    chmod +x "$hook_dir/commit-msg"
fi
```

模板优先使用 `.venv/Scripts/python.exe`，其次 `.venv/bin/python`；无项目 venv 则失败，
不会退回 PATH 解释器。只检查传入消息文件，不提交、不推送。w51 没有实际安装 hook。

## 4. 棘轮（ratchet）：存量只许降

| 文件 | 记录什么 | 更新方式 |
|---|---|---|
| `scripts/quality_baseline.json` | 尺寸/令牌名/i18n/日志存量 | `check_quality.py --write-baseline` |
| `scripts/test_hygiene_baseline.json` | 无断言/联网/sleep/吞异常的测试清单 | `check_test_hygiene.py --write-baseline` |
| `scripts/governance_baseline.json` | 没有检查点的规则清单 | `governance_report.py --write-baseline` |
| `scripts/data_write_baseline.json` | 白名单外 data JSON 静态写入调用指纹与次数 | 首次扫描已记录；后续只删除或降低次数 |

规则：**修好一项就从基线里删掉**；不要为了过关把违规加进基线。
`--write-baseline` 只用于获准的初始登记或缩减存量，不得借此扩大基线；治理基线写入入口也会拒绝新增未覆盖 ID。

## 5. 当前覆盖

w51 容器实测：登记 49 条，其中 auto 31 条、model 14 条、policy 4 条；
31 个自动规则均有有效的声明检查点。此结果验证登记与符号存在，不证明所有规则语义已自动覆盖，
也不证明外部工具已成功运行。C-07 尚缺真实 Ruff 存量报告；P-01 默认可选；
T-06 仅报告；D-05 只做静态路径与 argparse 参数预检，不验证运行时依赖。

S-03/S-04 已接入棘轮，C-08 已有报告器（未接 CI）；
P-02 由运行环境约束。未覆盖的 auto 集合按 `governance_baseline.json` 棘轮比较，
不会把 model/policy 算成自动覆盖。

## 6. 下一步（按性价比排序）

1. **S-03 循环依赖**：已接入 `check_import_cycles.py --strict --baseline`（新增环或基线过期失败）；后续拆环时同步缩小基线，清空后再评估 block。
2. **C-07 分支/参数/语句限制**：现有 30 文件逐规则豁免依据 HEAD 与工作区一致的 43 函数 AST 计数（见 w51 改动清单）；宿主须取得启用/停用豁免的真实 Ruff 诊断，比对清单、删除多余豁免并修复遗漏，不能整目录豁免。
3. **C-08 重复率**：报告器已实现（16 组 / 37 处）；先人工复核业务重复，再决定是否建基线。
4. **T-06 魔法数字**：先复核候选、确认集中化范围；没有稳定规则前保持报告。

宿主验收与后续项的完成条件集中在 `PLAN.md` 的 w51 节。容器无项目 venv，
完整 pytest、ci_local、合成数据验收及真实外部工具检查均待宿主执行。

## 7. 反模式

- **"让 CI 变绿"**：放宽检查、加 baseline、加 `noqa` 都不算修好。门禁配置本身要像代码一样评审。
- **空断言测试**：只增加覆盖率、不增加约束；`check_test_hygiene` 会盯着新增。
- **把偏好写成硬规则**：能写进 AGENTS.md 的是"模型无法从代码推断的决策"，不是个人口味。
- **写"现状：待整改"**：这类句子必然过期，过期后仍以权威口吻误导模型。
- **文档描述结构**：目录树、类清单会漂移；让模型读代码，文档只写"代码里看不出来的"。

## 8. 参考

- Anthropic《Best practices for Claude Code》与 memory 文档：CLAUDE.md 长度、非确定/确定的区别、hook 的使用场景。
- [agents.md](https://agents.md/)：AGENTS.md 是"给 Agent 的 README"，无必填字段，近邻文件优先。
- Ford / Parsons / Kua《Building Evolutionary Architectures》：fitness function（架构适应度函数）。
- [import-linter](https://import-linter.readthedocs.io/)：Python 的分层/禁止/无环契约。
- Atlassian Design System 的 `ensure-design-token-usage`、Firefox 的 `use-design-tokens`：令牌化的门禁做法。
- 公开的 quality-gate 实践（如 OmniRoute 的 `QUALITY_GATES.md`）：ratchet 基线、阻断只用于确定性检查、
  禁止用"降低检查强度"换取绿色。
