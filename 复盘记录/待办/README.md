# 数字与门禁勘察索引

本轮共 8 个分册、4 份门禁勘察。所有结论基于 2026-11-26 的工作树（HEAD `a736912` 之前），
容器内无 `.venv`，除注明外均未运行项目测试与门禁。

## 数字分类（五份）

| 报告 | 范围 | 状态 |
|---|---|---|
| [ui-widgets](numbers/ui-widgets.md) | `src/ui/components/`、`src/ui/widgets/`（31 文件 / 5,373 行） | 完成（只读勘察 + 分批计划） |
| [ui-panels](numbers/ui-panels.md) | `src/ui/panels/`、`src/ui/styles/`、`src/ui/main_window.py` | 完成 |
| [services](numbers/services.md) | `src/services/`（40 文件）；471 个数字 token、463 条含数字字符串 | 完成（决策项按业务语义合并） |
| [models-entry](numbers/models-entry.md) | `src/models/`、`src/app.py`、`src/i18n/`、`main.py`、`plugins/` | 完成（兼容性单列标签） |
| [scripts](numbers/scripts.md) | `scripts/`（门禁/验收/perf/探针） | 完成（工具配置单列） |

三类口径：设计值（进 tokens）、业务阈值（常量或 `settings.ini`，可设 `[dev]` 分区）、
局部字面量（允许保留）。抽不抽的判据是"业务规则变化时这些位置是否必须一起改"。

## 门禁勘察（三份）

| 报告 | 现状结论 | 建议优先级 |
|---|---|---|
| [S-03 循环依赖](S-03-循环依赖.md) | 122 模块 / 382 边 / 2 个循环 SCC / 14 条环内边，与现有基线一致；`independence` 只约束了 7 个核心模型 | P1：把 strict+baseline 接进 CI、加"基线只减"检查、解 UI→app；P2：拆 AI 验收同层互依，最终零环 block |
| [S-04 公开入口](S-04-公开入口.md) | 导入 1,376 条、仓库内 591 条、跨大域 287 条、跨精确包 415 条；债务提案 48 条语句 / 47 个身份；另列动态子进程入口 | P1：先定公开 API 清单与例外，再上 forbidden 契约；符号级检查要单独设计（现有图是模块图） |
| [C-08 重复代码](C-08-重复代码.md) | 178 文件 / 39,653 物理行；16 组候选（36 处），人工裁决 **2 组应统一、14 组属样例/展示/协议** | 建议**先 report 不 block**；阈值 8 行 + 160 字符 + 100% 归一化相等；先把 2 组业务重复合掉 |

## 关键边界

- 三份门禁勘察都没有运行 import-linter / 重复扫描之外的工具；契约均为**提案**，未改 `.importlinter`、未改登记表。
- 数字分类只给"建议动作"，没有改任何产品代码；分批计划在各报告末尾。
- 与四家复盘（`codex` / `opencode` / `commandcode` / `xingchi-6.1sol`）的关系：这里是**规则与门禁**的勘察，
  不复述方法级复盘结论；方法级对齐用 `复盘记录/_对比/对照清单.csv`。
