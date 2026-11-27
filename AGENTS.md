# AGENTS.md — 生活助手项目约束

> 本文件是本项目对 AI Agent 的最高优先级约束，每次操作前自动加载，适用于任何在本仓库工作的 Agent。
> 与全局指令（`~/.config/opencode`、`~/.claude`）冲突时，以本文件为准。
>
> 本文件只写**目标与边界**，不规定逐步操作。具体怎么做按你的判断来，但门禁、红线、提交规则是硬约束。

---

## 0. 工作原则

- **证据优先**：任何关于代码的结论都要能落到证据上——命令输出、`文件:行号`、测试结果。做不到就写"未验证"，不要用"应该""大概""已模拟通过"这类无法复核的表述。
- **以代码为准**：文档与代码冲突时，信代码，并在同一次改动里把文档改成与代码一致。
- **不猜**：接口、路径、字段名不确定就去看代码或问人，不要按印象写。
- **不留尾巴**：能当次做完的不写 TODO。确实要延后的，写进 `PLAN.md` 的任务项并给验收条件；不要只在注释或文档里留一句"待整改"。
- **不制造新债**：门禁的存量基线只能缩小，不能扩大（见 §3）。

## 1. 工作区与安全

- **工作区根**：`D:\ClaudeCoding\日程规划`（git 仓库根）。
- **默认只在工作区内读写。** 需要动工作区外的东西（`~/.config/opencode/`、`~/.claude/`、注册表、`D:\Dev\`、其它仓库）时，先说明理由并取得同意。
- **`data/` 是真实用户数据**：不得为测试改动。测试一律用隔离目录（`tests/conftest.py` 的 `sandbox` fixture）。
- **`data/settings.ini` 含真实密钥**：不读取、不打印、不复制、不提交。
- **不碰来路不明的文件或改动**：可能是用户正在进行的工作，先调查再决定。

## 2. 环境

| 项 | 值 |
|---|---|
| 解释器 | `.venv\Scripts\python.exe`（3.14.x） |
| Python 下限 | `>=3.12`（`pyproject.toml`） |
| 启动应用 | `.venv\Scripts\python.exe main.py` |
| 跑测试 | `.venv\Scripts\python.exe -m pytest` |
| 依赖声明 | `requirements.txt`（区间）· `requirements.lock.txt`（精确）· `requirements-dev.txt`（开发） |

- **一律用 venv 解释器**。PATH 上的 `python` 不保证版本，且和项目的 site-packages 无关。
- **装依赖顺序**：先看 `D:\Dev` 有没有现成的；没有再装。本项目 venv 基于 `D:\Dev\Python314`。
- **新增/升级依赖**：同步更新 `requirements.txt`，并重新生成 `requirements.lock.txt`。
- **命令走 Git Bash**：Git 装在 `D:\Program Files\Git`（不是默认的 `C:\Program Files`）；`D:\Dev\w64devkit` 的 bash 处理不了中文路径。
  - 长脚本用 PowerShell here-string 写好后管道给 `bash -s`，避免二次转义。
  - **命令串里不要写中文**（会被管道编码吃掉变 `????`）：中文写进文件，用编辑工具落盘。
  - 控制台乱码时设 `PYTHONIOENCODING=utf-8`。
- **已知环境坑**：`openai` / `anthropic` 构造客户端会经 `httpx2 → truststore → platform.system() → cmd 子进程`，CPU 被占满时可能假死（非本项目缺陷）。跑应用时别同时跑满 CPU 的重任务。

## 3. 验证：以门禁为准

```bash
# 一把梭：与 CI 完全同款
.venv\Scripts\python.exe scripts/ci_local.py --keep-going
```

单项：

| 命令 | 覆盖 |
|---|---|
| `scripts/check_ui_tokens.py --strict --check-px` | 字面量颜色、自定义类名 QSS 选择器、`SIZE_*` 常量、生硬 px/尺寸 |
| `scripts/check_quality.py --strict` | 文件/类/函数尺寸、静默吞异常、`len()+1`、令牌名、i18n 计数、顶层目录、密钥入库、vulture、radon、import-linter、detect-secrets |
| `pytest` | 行为测试 |
| `scripts/acceptance_check.py` | 全量功能验收（沙箱隔离，不碰真实数据/注册表） |
| `scripts/check_docs_refs.py` | AGENTS.md 点名的文件/规则编号是否真实存在 |
| `scripts/governance_report.py` | 每条规则是否有可执行的检查点（`scripts/governance_rules.json`） |
| `scripts/check_test_hygiene.py` | 测试是否有断言、是否联网、是否靠 sleep 同步 |

- 提交前 `ci_local.py` 必须全绿；跨功能批次或大改动后额外跑一次 `acceptance_check.py`。
- **门禁的存量基线（`scripts/quality_baseline.json`）只许减不许加**：修好一处就把对应条目从基线里删掉，不要为了过门禁把违规加进基线。
- 数据写入类测试必须用 `sandbox` fixture；新增行为必须有对应测试。

## 4. 改动的强度：按影响面定，不按文件数

先判断你这次动到了什么，再决定额外要做什么：

| 影响面 | 必须额外做 |
|---|---|
| 数据 schema（`_version` / `migrate()` / JSON 字段） | 读 `ARCHITECTURE.md` 的数据章节；补迁移与兼容测试；旧数据要能读 |
| 信号 / 线程 / 子进程 | emit → connect → slot 两端都能追到；线程归属和生命周期写清；`tests/` 里补并发或顺序断言 |
| 系统提示词 / `scripts/actions.py` 命令集 | `tests/test_prompt_consistency.py` 必须绿（双向：prompt 不宣传不存在的命令，已实现命令都要能被宣传） |
| UI | 先读 `design/INDEX.md`；颜色/字号/圆角只改 `design/tokens.json` 并跑 `gen_design_tokens.py` |
| 依赖 | 更新 `requirements.txt` + 重新生成 lock |
| 纯文案 / 纯逻辑 | 直接改，门禁 + 相关测试即可 |

判断由你做，但上表和门禁是硬要求；拿不准就往重的一档走。

## 5. 编辑规则

- **精确编辑**（patch / edit），禁止整文件重写、禁止 `content.replace()` 式批量替换——替换目标落在被替换函数体内时会造成递归（`ERRORS.md #006`）。
- 源码与文档统一 **UTF-8（无 BOM）**。`core.autocrlf=true`：库内存 LF、检出 CRLF，不要手工改行尾。
- 改代码前先做语法检查：`.venv\Scripts\python.exe -m compileall <路径>`。

## 6. 数据写入

- **业务数据只有两条合法写入路径**：
  1. UI → `DataManager` / Model 的 `save()`（原子写 + 锁）；
  2. AI / TG → `scripts/actions.py`（入口统一校验参数、写前自动备份、可 `restore` 回滚）。
- 缓存、草稿一类非业务文件由所属服务模块负责原子写（例如 `weather_store`），不得绕过模块直接 `open(..., "w")` 写 `data/*.json`。
- 不要手工编辑 `data/*.json`：应用每 3 秒轮询并在外部变更时 reload。

## 7. 架构红线

- **R-001 单例**：`SettingsManager`、`DataManager`、`AIService` 只在 `App.__init__` 实例化，其它地方通过注入拿到。
- **R-002 数据写入**：见 §6，除两条主路径与所属服务模块外，禁止直接写 `data/*.json`。
- **R-003 信号与槽类型匹配**：`ddl_alert(int)` 不能连无参槽。
- **R-004 主线程不阻塞**：`App.__init__`、UI 槽函数、构建系统提示词的路径，禁止同步网络请求、`time.sleep`、大文件遍历。需要网络就预热到缓存再用（参考 `ai_service._warm_context_cache`）。
- **R-005 阈值集中**：新增阈值放常量或配置，不要散在调用点；改阈值同步更新文档。
- **R-006 单实例**：`QLocalServer` 的 key 与超时不要改，改了会让新旧实例互相踩。
- **R-007 托盘闪烁**：保留现有闪烁机制（它是有意的提醒手段）。
- **R-008 UI 约束**：
  - QSS 选择器用 `#objectName` 或 Qt 内置类名（`QPushButton { ... }` 合法）；**自定义 Python 类名选择器无效**，别用。
  - `QCheckBox` 用 `clicked(bool)`，不要让 `toggled` 与 `setChecked` 形成回环；自定义开关控件用它自己的信号（如 `ToggleSwitch.toggled`）。
  - 颜色只走 token（`get_colors()` / `design/tokens.json`），禁止硬编码 hex。
  - ID 生成禁止 `len()+1`（删过条目后长度不等于最大序号）。
  - 数据集操作禁止让 LLM 直接改结构化文件，一律走 `scripts/actions.py`。
  - 用户可见文本走 `i18n`。

## 8. 提交与仓库

- **两个仓库**：
  - 代码仓库 `Aspy1/DailyTask`（公开）：源码 / 脚本 / 测试 / 文档；`data/` 整个目录不进库。
  - 数据仓库 `Aspy1/DailyTask-OnlyPrivateData`（私有）：`data/` 本身是一个 git 仓库，由 `git_sync` 自动提交推送；`settings.ini` 与 `private/` 两边都 ignore。
- **Agent 默认只 commit，不 push**。push 会进公开仓库且不可撤销，由人确认后执行。
- 提交信息 ≤60 字符英文，`fix: ...` / `feat: ...` / `docs: ...` / `chore: ...` / `refactor: ...`。
- **数据同步范围只有一个口径**：`src/services/git_sync.py` 的 `DATA_FILES` / `DATA_DIRS`，自动同步与托盘手动同步都用它。新增数据文件必须同步加进清单（`tests/test_git_sync_scope.py` 会拿 `DataManager._models()` 对照）。
- 不进版本库：`data/`、`*.bak`、`*.tmp`、`.venv/`、`__pycache__/`、`.pytest_cache/`。

## 9. 文档

| 改动 | 同步到 |
|---|---|
| 运作原理（启动顺序、数据流、信号链、并发模型、不变量、schema） | `MD-files/ARCHITECTURE.md` |
| 代码/工程规范 | `MD-files/CODE_STANDARDS.md`，并在 `PLAN.md` 登记 |
| 新踩的坑 | `ERRORS.md`（先查索引再加条目，写法短、可检索：症状 → 原因 → 修法） |
| UI 规范 | `design/INDEX.md` 及其指向的权威文件 |
| 治理标准与门禁覆盖 | `MD-files/GOVERNANCE.md`、`scripts/governance_rules.json` |
| 新增顶层目录或用户可见文件 | `README.md` |

- 文档里没写的内容不要编造；不知道就标 `*（待补）*` 并说明缺口。
- 不再维护逐文件 `.py.md`。

## 10. 并行 Agent

多 Agent 同时工作时：

- 开工前声明你负责的**目录或文件清单**，只在这片范围内写。
- 产出写进各自约定的目录（如 `复盘记录/<agent>/`），不覆盖别人的文件。
- 共享文件（`AGENTS.md`、`requirements*.txt`、`PLAN.md`、`README.md`、`design/tokens.json`）改动前先说一声，避免互相覆盖。
- 需要启动应用、点界面才能确认的验证，与其他 Agent 协调后再做，不要抢同一个窗口/数据目录。

## 11. 命令速查

```bash
.venv\Scripts\python.exe scripts/ci_local.py --keep-going      # 门禁全跑（与 CI 同款）
.venv\Scripts\python.exe scripts/check_quality.py --strict     # 只看工程规范
.venv\Scripts\python.exe scripts/check_ui_tokens.py --strict --check-px
.venv\Scripts\python.exe scripts/check_docs_refs.py --strict          # 文档引用
.venv\Scripts\python.exe scripts/governance_report.py --strict        # 规则覆盖
.venv\Scripts\python.exe scripts/check_test_hygiene.py --strict       # 测试卫生
.venv\Scripts\python.exe -m pytest -q                          # 测试
.venv\Scripts\python.exe scripts/acceptance_check.py           # 全量功能验收
.venv\Scripts\python.exe main.py                               # 启动应用
```
