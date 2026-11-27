# 服务层数字分类（w62）

状态：完成（本分工的静态数字分类与方案）。调查日期：2026-11-26。

## 范围、证据与计数口径

- 范围仅 `src/services/`：40 个 Python 文件，包含空 `__init__.py`。基准 HEAD 为 `593131bd7112aa3f9c7339e569eda799ca36eeda`；存在先前未提交变更，以下行号对应**当前工作树**，不是干净 HEAD 的旧内容。
- 离线词法普查覆盖 580 个 `def`；得到 471 个代码数字 token、463 条含数字字符串记录。它们是筛查输入，**不是违规数**，也不是 Python AST 统计。`wc -l` 为 9144（换行符数），逐文件逻辑行数合计 9146（两个文件末尾无换行）。
- 方法索引、文件 SHA-256 与原始上下文保存在 `复盘记录/xingchi-6.1sol/w62/方法索引.md`、`数字词法清单.json`；索引逐方法写回。词法工具 `scan-services.cjs` 不导入或执行项目模块。
- 明细按“同文件、同业务语义的一组位置”记一个**决策项**；同值但单位/职责不同不合并。普通下标、计数初值、`0/1/-1` 哨兵、切片结构值默认排除；真正的业务阈值即使为 1 也列入。字符串中的配置默认值、提示词规则和 SQL 参数也检查。
- 无 `.venv`：项目脚本、compileall、CI、pytest、acceptance **未运行**；不启动应用、不联网、不读取 `data/settings.ini`。静态结论不等于行为测试通过。产品代码、规则登记表和存量基线均未修改。
- 本文件只给实施建议；建议中的新常量、新配置键均**尚未实现**。`[dev]` 只用于工程调优且不进入设置界面；不可把安全/领域约束交给无界限的任意配置。

## 数字明细

位置均相对仓库根；下表省略统一前缀 `src/services/`。分类为“设计值 / 业务阈值 / 局部字面量”。

### 1. AI 审批、审计、执行与循环控制

| ID | 文件:行号 | 值 | 上下文 | 分类 | 动作、归属与理由 |
|---|---|---|---|---|---|
| A01 | ai_approval.py:44 | 120.0 s | DEFAULT_TIMEOUT_S | 业务阈值 | 保留本模块命名常量及构造参数；不进设置。审批超时是拒绝边界，不能与网络 120 s 因同值合并。 |
| A02 | ai_approval.py:125 | 8 bytes | token_hex 手势随机量 | 业务阈值 | 抽本模块 GESTURE_TOKEN_BYTES；属于安全标识长度，不进 `[dev]`，改动需安全评估。 |
| A03 | ai_approval.py:202 | 60 chars | 不可审批日志的命令摘要 | 业务阈值 | 抽本模块 APPROVAL_LOG_COMMAND_CHARS；日志长度策略，不是视觉 token。 |
| A04 | ai_audit.py:37 | 2 × 1024 × 1024 bytes | DEFAULT_MAX_BYTES | 业务阈值 | 已有本模块常量；如确需部署调优再映射 `[dev] audit_max_bytes` 并设上下界；1024 为二进制单位换算，不另建业务配置。 |
| A05 | ai_audit.py:38 | 5 archives | DEFAULT_KEEP | 业务阈值 | 已有本模块常量；同上可选 `[dev] audit_keep`；与快照 50 份是独立保留策略。 |
| A06 | ai_audit.py:53 | regex {8,} | 密钥脱敏的最短匹配长度 | 业务阈值 | 抽本模块 SECRET_MIN_SUFFIX_CHARS 或保留有注释的正则约束；不进入可随意调小的配置，防止脱敏覆盖倒退。 |
| A07 | ai_audit.py:55 | 1、3–9、9 位 | 手机号结构正则 | 局部字面量 | 保留并说明格式；属于编码格式，不能当重试/配额参数抽配置。 |
| A08 | ai_audit.py:57 | 400 chars | _MAX_TEXT 审计文本截断 | 业务阈值 | 保留本模块，建议改为带单位 AUDIT_TEXT_MAX_CHARS；无需上移通用 text limits。 |
| A09 | ai_audit.py:115、227 | 16 hex chars | 用户文本/声明的 sha256 摘要前缀 | 业务阈值 | 合并为本模块 AUDIT_DIGEST_HEX_CHARS；两处必须随隐私/碰撞权衡同步修改，不进设置。 |
| A10 | ai_audit.py:136 | 6 levels | 脱敏递归深度 | 业务阈值 | 抽本模块 REDACT_MAX_DEPTH；安全防御边界，不进 `[dev]`。 |
| A11 | ai_audit.py:141 | 50 items | 脱敏列表截断 | 业务阈值 | 抽本模块 REDACT_MAX_ITEMS；同 A10，防止日志放大。 |
| A12 | ai_guard.py:91 | 100 chars、5 条 | 未写入动作摘要 | 业务阈值 | 分别抽本模块 BLOCKED_COMMAND_CHARS、BLOCKED_DISPLAY_LIMIT；不能仅因值为 5 与 AI 轮数共用。 |
| A13 | ai_guard.py:113 | 60 chars | replace_plans 审批预览 | 业务阈值 | 抽本模块 APPROVAL_PLAN_PREVIEW_CHARS；审批摘要业务，不是设计间距。 |
| A14 | ai_guard.py:209、226 | 60、80 chars | 状态审计摘要、失败验收消息 | 业务阈值 | 分别命名本模块状态/错误长度；确认消费者需求后才共享，不与 A03 强行统一。 |
| A15 | ai_guard.py:230 | 1000、1 | 秒转毫秒并保留 1 位小数 | 局部字面量 | 保留单位换算/格式精度；不进配置。 |
| A16 | ai_instructions.py:31–34 | 1 block、8 条/轮、24 条/请求 | 三个 MAX_* 执行上限 | 业务阈值 | 以本模块现有常量为唯一真值，供 ai_prompts.py:39–40 和 ai_loop_guards.py:78、88 插值；无需新增共享杂物模块，不进任意可调设置。 |
| A17 | ai_instructions.py:76 | 120 chars、3 条 | invalid_report 回喂长度 | 业务阈值 | 分别抽本模块 INVALID_LINE_MAX_CHARS、INVALID_REPORT_MAX_LINES；非课程标题的 120 字。 |
| A18 | ai_loop_guards.py:60、62、65 | 第 2 次告知、第 3 次收束 | repeat_nudge | 业务阈值 | 抽本模块 REPEAT_WARN_COUNT、REPEAT_STOP_COUNT，文案插值同源；不与“可重试次数”按数值合并。 |
| A19 | ai_loop_guards.py:75、82 | 1 次 | 空回复/工具格式纠正次数上限 | 业务阈值 | 抽本模块 FORMAT_CORRECTION_LIMIT；两处策略相同再共用，不开放 UI。 |
| A20 | ai_loop_guards.py:97 | 2 次 | 声称写入却无命令的纠正上限 | 业务阈值 | 抽本模块 CLAIM_CORRECTION_LIMIT；与 A19 独立，可作为有界 `[dev]` 调试项但优先常量。 |
| A21 | ai_providers.py:46 | 120 s | AI_REQUEST_TIMEOUT | 业务阈值 | 已有常量；可映射有界 `[dev] ai_request_timeout_s`。与请求总软预算独立，必须说明单次 SDK 超时与其重试会影响实际总耗时。 |
| A22 | ai_providers.py:67 | /1.0 | User-Agent 产品版本 | 局部字面量 | 保留协议标识；若将来统一版本信息，引用版本源，不能作为阈值配置。 |
| A23 | ai_service.py:49 | 5 条 | EXEC_LOG_KEEP | 业务阈值 | 已有本模块常量；执行事实保留数，与聊天历史/失败展示条数职责不同。 |
| A24 | ai_service.py:84 | 5 条 | 失败命令反馈上限 | 业务阈值 | 抽本模块 FAILED_COMMAND_REPORT_LIMIT，独立于 EXEC_LOG_KEEP。 |
| A25 | ai_service.py:167–171 | 90 s 默认、10.0 s 下限 | AI.max_seconds 软预算 | 业务阈值 | 保留 `[AI] max_seconds`（非 `[dev]`，已有读取但未在 DEFAULT_SETTINGS 声明），统一默认与回退为本模块常量；10 s 校验下限命名。 |
| A26 | ai_service.py:176–180 | 8192 默认、512–32768 tokens | AI.max_tokens 与夹取 | 业务阈值 | 保留已有 `[AI] max_tokens`（非 `[dev]`）；与 settings_manager.py:39 的默认共源；边界留 AI 预算所属模块，不能直接把未知模型上限当已验证。 |
| A27 | ai_service.py:194、327 | 5 turns、4 为最后一轮索引 | 循环上限与可续跑判定 | 业务阈值 | 抽本模块 MAX_AI_TURNS 并以其减 1 推导；需要调试才有界 `[dev] ai_max_turns`，不把 4 单独配置。 |
| A28 | ai_service.py:204 | 0.3 | create_message temperature 实参 | 业务阈值 | 读现有 `[AI] temperature`（非 `[dev]`）并校验；当前该路径写死 0.3，settings_manager.py:40 的同名默认并不等于已生效。 |
| A29 | ai_service.py:332 | 40 chars | nudge 日志摘要 | 业务阈值 | 抽本模块 NUDGE_LOG_MAX_CHARS；非视觉 token。 |
| A30 | ai_service.py:511 | 300 s | DeepSeek 余额缓存有效期 | 业务阈值 | 抽本模块 BALANCE_CACHE_TTL_S；可选 `[dev] balance_cache_ttl_s`，与天气 TTL 独立。 |
| A31 | ai_service.py:558–559 | 31.23、121.47 degrees | Weather.lat/lon 回退坐标 | 业务阈值 | 归属天气配置；与 settings_manager.py:244、252 共源，保留 `[Weather] lat/lon`（非 `[dev]`），不得独立复制默认城市。 |
| A32 | ai_service.py:751、753 | 16 messages | 历史裁剪判定与切片 | 业务阈值 | 合为本模块 HISTORY_MAX_MESSAGES；可选有界 `[dev]`。ai_service.py:759 的“10 exchanges”与实现 16 messages 不一致，应随实施修正文案。 |
| A33 | ai_service.py:529 | 300 s | 天气提示词缓存有效期 | 业务阈值 | 抽本模块 WEATHER_PROMPT_CACHE_TTL_S；可选 `[dev] weather_prompt_cache_ttl_s`，即使与 A30 同值也不合并；不等于 W01/W11 的提供商数据缓存。 |
| A34 | ai_service.py:676 | 1 week | 当前教学周未知时回退 | 业务阈值 | 保留已注释的领域回退，优先由现有课程/学期口径管理；不作为独立 `[dev]` 参数。 |

### 2. 天气、缓存与提示

| ID | 文件:行号 | 值 | 上下文 | 分类 | 动作、归属与理由 |
|---|---|---|---|---|---|
| W01 | api_service.py:70 | 1800 s | Open-Meteo UI 天气缓存 | 业务阈值 | 抽本模块 WEATHER_CACHE_TTL_S；可选 `[dev] openmeteo_cache_ttl_s`。这是 APIService 的缓存，不能与和风实时天气 600 s 合成一个无提供商语义的 TTL。 |
| W02 | openmeteo.py:27–28 | 31.23、121.47 degrees | DEFAULT_LAT/LON | 业务阈值 | 与 A31、W10、S07 的默认坐标归并到现有天气配置所属模块；保留数值/字符串边界转换，不新增全局 constants.py。 |
| W03 | openmeteo.py:29 | 5 s | TIMEOUT | 业务阈值 | 已有本模块常量，补单位后缀；可选 `[dev] openmeteo_timeout_s`。与 DeepSeek 余额查询 5 s 无强制同改关系。 |
| W04 | openmeteo.py:33–42 | 0/1/2/3、45/48、51/53/55/56/57、61/63/65/66/67、71/73/75/77、80/81/82、85/86、95/96/99 | WEATHER_CODES 映射 | 局部字面量 | 保留协议枚举及说明；已集中在映射表，不抽每个数字、不配置。协议正确性未联网核验。 |
| W05 | openmeteo.py:74 | 1 day | 当前天气请求 forecast_days | 业务阈值 | 可命名 CURRENT_REQUEST_DAYS 留本模块；这是请求范围，不是应排除的下标 1。 |
| W06 | openmeteo.py:93、122 | 3 days | format_for_ai / fetch_text_for_ai 默认预报天数 | 业务阈值 | 以本模块 AI_FORECAST_DAYS 供两个默认参数使用；与 W14 同为 AI 预报展示范围，确认产品口径后由天气领域共享该值。 |
| W07 | hints.py:24 | 51–67、80–82、95–99 | RAIN_RANGES | 局部字面量 | 保留协议分类数据；与 ai_prompts.py:324 的相同下雨规则共享天气码分类的唯一真值，不能把数值搬进 `[dev]`。 |
| W08 | hints.py:25 | 35 °C、0 °C | HOT_C / COLD_C | 业务阈值 | 留天气提示所属模块并改名含单位；与 ai_prompts.py:325–326 的规则必须同改，可共享/生成说明。当前代码 :61 是 ≥35，提示词写“超过35”，边界不一致，先按实现修正描述。 |
| W09 | weather_service.py:50 | 10 s | 和风 requests 超时 | 业务阈值 | 抽本模块 QWEATHER_REQUEST_TIMEOUT_S；可选有界 `[dev]`，与 W13 的退出等待一起核对。 |
| W10 | weather_service.py:88–89 | "31.23"、"121.47" degrees | 无 SettingsManager 时默认坐标 | 业务阈值 | 上移到天气配置唯一默认源，与 W02/S07 同源，不单独新增配置。 |
| W11 | weather_service.py:79–80 | 600 s、21600 s | CACHE_NOW / CACHE_7D | 业务阈值 | 已有类常量，命名补 TTL_S；可选 `[dev] qweather_now_ttl_s`、`qweather_forecast_ttl_s`，互相独立。读取点为 :266、:286，实时定时器 :160 复用 CACHE_NOW。 |
| W12 | weather_service.py:83–85 | 1000/day、45000/month 警告、49900/month 阻断 | DAILY_LIMIT / MONTHLY_WARN / MONTHLY_LIMIT | 业务阈值 | 配额所属 Weather 模块保留有界命名常量；如套餐需调整，建议 `[Weather]` 配额键（非 `[dev]`），校验 warn ≤ limit；真实套餐上限未联网验证，不能自动提高。 |
| W13 | weather_service.py:163、171、256 | 60000 ms、07:45/12:00、11000 ms | 预报时点检查节拍、刷新时点、退出等待 | 业务阈值 | 分别命名 FORECAST_CHECK_INTERVAL_MS / FORECAST_REFRESH_TIMES / WORKER_JOIN_TIMEOUT_MS；节拍和等待留本模块，可选 `[dev]`；用户刷新时点有需求才入 `[Weather]`（非 `[dev]`）。11 s 是当前等待预算，不保证请求总墙钟必在其中结束。 |
| W14 | weather_service.py:367 | 3 days | AI 天气文本截断 forecast[:3] | 业务阈值 | 与 W06 同一 AI 展示规则时共享天气领域常量；不能与和风 API 的 7d 产品码混淆。 |
| W15 | weather_service.py:44–45、51、53 | 7d、v7、200/"200" | API 版本、接口标识、HTTP/业务成功码 | 局部字面量 | 保留协议字面量或有语义枚举；不是可调预报天数/配额。 |
| W16 | weather_store.py:29 | 0.01、0.03、0.07 s | 原子替换退避序列 | 业务阈值 | 保留本模块常量，改名含 S；与 ai_undo.py:90 完全相同但先核对同为 Windows replace 瞬态失败重试语义，抽底层文件替换策略时再共享；不随意抽通用 retry 工具。实际有序列内 3 次尝试及循环后最后 1 次 replace（:70–76）。 |

### 3. 提醒与补跑

| ID | 文件:行号 | 值 | 上下文 | 分类 | 动作、归属与理由 |
|---|---|---|---|---|---|
| R01 | reminder_rules.py:16 | 3 days | DDL_REMIND_DAYS | 业务阈值 | 已在规则所属模块；reminder_service.py:462 的硬编码 3 应引用它。规则要改时必须同改，不新增第二份配置默认。 |
| R02 | reminder_rules.py:17 | 30 min | DDL_NOTIFY_COOLDOWN_MINUTES | 业务阈值 | 保留规则模块；如用户确需个性化，进 `[General]`（非 `[dev]`），与邮件每日去重独立。 |
| R03 | reminder_rules.py:18–19 | 6 hours、14/7/3 days | DDL_EMAIL_HOURS / EXAM_DAYS | 业务阈值 | 已有本模块常量，服务层已导入；紧急邮件与考试规则不因“都是提醒”统一成一个参数。 |
| R04 | reminder_rules.py:51 | 11:40、16:40 | MEAL_TIMES | 业务阈值 | 现有规则模块保留；若需用户修改可进 `[General]` 用餐时间（非 `[dev]`）。不能把时刻中的 40 抽成通用分钟数。 |
| R05 | reminder_rules.py:53 | 90 min | MEAL_WINDOW_MINUTES | 业务阈值 | 已有本模块常量；可与 R04 一并提供有界用户配置，不与 AI 90 s 预算共用。 |
| R06 | reminder_rules.py:217 | 30 min | WATER_INTERVAL_MIN | 业务阈值 | 保留本模块，补单位一致性；个性化需要时进 `[General]`（非 `[dev]`），与 DDL 30 min 冷却不同规则。 |
| R07 | reminder_rules.py:218、247–248 | 23:00–07:00 | DEFAULT_QUIET 与 quiet_start/quiet_end 默认字符串 | 业务阈值 | 保留已有 `[General] quiet_start/quiet_end`（非 `[dev]`），由一个默认时刻源推导分钟与字符串；60 是单位换算，不是新配置。 |
| R08 | reminder_rules.py:336 | 1 day | 自定义提醒过期清理 | 业务阈值 | 抽本模块 CUSTOM_REMINDER_RETENTION_DAYS；不能按结构用法排除 1。与 R16 的触发宽限窗是独立生命周期规则。 |
| R09 | reminder_service.py:57 | 5 min | EARLY_NOTIFY_MINUTES | 业务阈值 | 已有本模块常量；习惯预告的用户规则，如开放配置应为 `[General]` 非 `[dev]`。 |
| R10 | reminder_service.py:58、61 | 2 min、720 min | 补跑触发/最大间隙 | 业务阈值 | 已有本模块常量；工程上限可有界 `[dev] reminder_catchup_trigger_minutes / reminder_catchup_max_minutes`；保持“超限跳过”的语义，不误写成补跑最近 720 分钟。 |
| R11 | reminder_service.py:62 | 60 min | LOOKAHEAD_MINUTES | 业务阈值 | 已有本模块常量；工程前瞻窗口，优先常量，可选 `[dev]`。 |
| R12 | reminder_service.py:64 | 5 min | SETTINGS_SAVE_INTERVAL_MINUTES | 业务阈值 | 已有本模块常量；工程写盘节流，可选 `[dev] reminder_checkpoint_interval_minutes`，与习惯提前 5 分钟不同职责。 |
| R13 | reminder_service.py:258 | 60000 ms | _timer 提醒轮询间隔 | 业务阈值 | 已有 `[General] reminder_check_interval_minutes` 默认 1（settings_manager.py:29）但未读取。建议先保留分钟精度常量并明确弃用/接线决定；若接入配置须复核分钟匹配、补跑及重复通知，不能只乘 60000 就宣称安全。 |
| R14 | reminder_service.py:462 | 3 days | _check_ddl threshold_date | 业务阈值 | 引用 R01 的 DDL_REMIND_DAYS（上移到已有规则模块），不新建独立常量。 |
| R15 | reminder_service.py:581 | 587 | Email.smtp_port 回退 | 业务阈值 | 保留 `[Email] smtp_port`（非 `[dev]`），与 email_sender.py:29、settings_manager.py:59 的默认值共源。 |
| R16 | reminder_service.py:526 | 5 min | pending_custom_reminders 的 stale_cutoff | 业务阈值 | 抽规则所属模块 CUSTOM_REMINDER_GRACE_MINUTES 并注入调用；即使值同为 5，也不共用习惯提前量或设置写盘周期。 |
| R17 | reminder_service.py:381 | 1 day | DDL 通知时间字典保留窗口 | 业务阈值 | 抽本模块 DDL_NOTIFY_HISTORY_DAYS；与自定义提醒清理同值但集合/职责不同，不共用 R08。 |
| R18 | reminder_service.py:308 | 1 min | 习惯补跑游标步长 | 局部字面量 | 保留并说明算法按 HH:MM 匹配；须与 R13 的分钟精度一起评估，不能任意把步长配置为几分钟而漏提醒。 |

### 4. 网络、数据、附件与系统边界

| ID | 文件:行号 | 值 | 上下文 | 分类 | 动作、归属与理由 |
|---|---|---|---|---|---|
| I01 | attachments.py:34–35 | 25 × 1024² bytes、20 files/task | MAX_FILE_BYTES / MAX_FILES_PER_TASK | 业务阈值 | 已有本模块命名常量；存储保护上限优先常量，真有用户容量需求才进有界设置，不能只改界面。 |
| I02 | attachments.py:37–38 | 120 chars、16 hex chars | MAX_NAME_LEN / HASH_PREFIX_LEN | 业务阈值 | 已在附件模块；建议补单位；属于存储文件名/指纹格式，改动需兼容已有 stored_name，不与审计 16 字符共用。 |
| I03 | attachments.py:139 | 64 chars | task_key 目录片段截断 | 业务阈值 | 抽本模块 TASK_KEY_MAX_CHARS；改变会影响旧附件寻址，需兼容测试，不进 `[dev]`。 |
| I04 | attachments.py:159 | 1024 × 256 bytes | hash 文件读块大小 | 业务阈值 | 抽本模块 HASH_READ_CHUNK_BYTES；纯性能参数，通常不入设置，必要时有界 `[dev]`。 |
| I05 | attachments.py:42、47–48、149–153 | 0x00–0x1f、1–9 设备名、1024、2、1 位小数 | 文件系统格式、二进制单位、格式精度 | 局部字面量 | 保留/注释；设备名 range 上界 10 是排他上界，不能误判为附件数量 10。 |
| I06 | data_manager.py:113 | 3000 ms | 外部数据变更轮询 | 业务阈值 | 抽本模块 EXTERNAL_RELOAD_INTERVAL_MS；可有界 `[dev] external_reload_interval_ms`，不与提醒/天气的轮询周期共享。 |
| I07 | deepseek.py:24 | 5 s | fetch_balance 默认 timeout | 业务阈值 | 抽本模块 BALANCE_REQUEST_TIMEOUT_S，保留函数注入；可选 `[dev] balance_request_timeout_s`。不与 300 s 缓存期限混同。 |
| I08 | email_sender.py:29 | 587 | EmailConfig 默认端口 | 业务阈值 | 以本模块 SMTP_DEFAULT_PORT 供 R15/S05 回退引用；已有 `[Email] smtp_port`（非 `[dev]`）控制部署端口。 |
| I09 | email_sender.py:33 | 10 s | EmailConfig.timeout | 业务阈值 | 抽本模块 SMTP_TIMEOUT_S；部署排障才进 `[dev] smtp_timeout_s`；目前不是已有设置键。 |
| I10 | email_sender.py:82 | 2.0 s | shutdown join 预算 | 业务阈值 | 抽本模块 SMTP_SHUTDOWN_TIMEOUT_S；调用 reminder_service.py:591 没传参，实际复用此默认。2 s 不保证队列全部发完，应保留“尽量”措辞。 |
| I11 | git_sync.py:83 | 60 s | git 子进程 timeout | 业务阈值 | 抽本模块 GIT_COMMAND_TIMEOUT_S；可有界 `[dev]`，不能和前瞻 60 分钟共享。 |
| I12 | git_sync.py:99 | 300 chars | git 错误尾部截取 | 业务阈值 | 抽本模块 GIT_ERROR_TAIL_CHARS；本地诊断展示策略，不是 TTL。 |
| I13 | git_sync.py:121 | 30000 ms | 自动同步 debounce | 业务阈值 | 抽本模块 SYNC_DEBOUNCE_MS；可选 `[dev] git_sync_debounce_ms`，不得因调短而改变 DATA_FILES/DATA_DIRS。 |
| I14 | hermes_gateway.py:12 | 65536 bytes | _MAX_STATE_BYTES | 业务阈值 | 已有本模块常量；状态文件读取防御上限，保持有限，不放入任意配置。只读本地状态文件的代码，不访问实际 Hermes 目录。 |
| I15 | hermes_gateway.py:13–17、36、40、60 | 0x1000、0x00100000、258、1164447360000、100000、4、32、2³² | Windows API 标志、纪元换算、FILETIME、PID 格式 | 局部字面量 | 已命名的 ABI 常量保持；4 个输出参数、移位 32 位、PID 范围属于平台结构，不进配置；平台行为未运行验证。 |
| I16 | hermes_ledger.py:74 | 10 rows | uncertain 明细日志上限 | 业务阈值 | 抽本模块 UNCERTAIN_LOG_MAX_ITEMS；不与计划 10 天等共享。 |
| I17 | hermes_ledger.py:88 | 1 day | emit_keys 账本默认有效期 | 业务阈值 | 抽本模块 DEFAULT_KEY_TTL_DAYS，保留函数参数注入；命名与实际按日期过期语义一致，不等同精确 24 h。 |
| I18 | hermes_ledger.py:106、114 | LIMIT 2、len == 1 | 判断是否唯一运行中的 execution | 局部字面量 | 保留并注明“最多取两条用于检测不唯一”；不是配额/可调查询分页参数。 |
| I19 | single_instance.py:27–28 | 300 ms、5000 ms | CONNECT_TIMEOUT_MS / REPLY_TIMEOUT_MS | 业务阈值 | **原样保留且不配配置**，遵守 R-006；不能为数字治理更改单实例 key/超时，协议联调不属本任务。 |
| I20 | single_instance.py:103、105 | 1000 | ms ↔ s 换算 | 局部字面量 | 保留；不是另一个请求超时默认。 |
| I21 | task_store_sqlite.py:71 | 5.0 s | sqlite connect 锁等待 | 业务阈值 | 抽本模块 SQLITE_BUSY_TIMEOUT_S；性能原型参数，本模块优先，确需压测才 `[dev]`，不与 HTTP 5 s 共用。 |
| I22 | task_store_sqlite.py:31、54、117 | schema 1、SQL 默认 0、布尔 0/1 | SCHEMA_VERSION / reminded | 局部字面量 | 版本号和序列化约定保留，不是阈值；若未来改 schema 须按迁移流程，本次不触发迁移。 |

### 5. 预算与财务

| ID | 文件:行号 | 值 | 上下文 | 分类 | 动作、归属与理由 |
|---|---|---|---|---|---|
| F01 | budget.py:19 | 90 days | HISTORY_DAYS | 业务阈值 | 保留本模块，改名 BUDGET_HISTORY_DAYS 明确口径；不能改成 finance 的“3 个完整月”，两种计算规则不同。 |
| F02 | budget.py:20 | 30 days | RENEW_WINDOW | 业务阈值 | 保留本模块 RENEWAL_FORECAST_WINDOW_DAYS；预算中即将扣费窗口，与库存会员不足的 7 天不同规则，不要求一起改。 |
| F03 | budget.py:52、54 | 1 day | 脏日期保守日均分母/有效分母下界 | 业务阈值 | 保留已注释的保守规则或命名 MIN_HISTORY_SPAN_DAYS；本模块，不进配置。与 :53 的“含今天 +1”结构运算区分。 |
| F04 | budget.py:93 | 28、4、1 | 跨月算法定位下月第一天 | 局部字面量 | 保留并注释算法；不是预算天数，不抽配置。 |
| F05 | budget.py:98–103 | 2 decimals | 金额输出 round | 局部字面量 | 保留货币表示精度；和容差阈值 0.005 的业务关系在 V03 单列，不把所有 round(...,2) 机械配置化。 |
| F06 | finance.py:15 | 3 months | BASIS_MONTHS | 业务阈值 | 已有本模块常量，口径为此前完整月份；ai_prompts.py:256 的“3 个月平均”措辞应随实际 finance 计算依据同步，不能与 F01 合并。 |
| F07 | finance.py:22–23、30、38–41、51–52、69–76 | 7 字符、2、12、02d | YYYY-MM 提取、货币舍入、中位数、月份回绕 | 局部字面量 | 保留格式/算法常数；其中除以 2 是偶数中位数算法，不是折扣比例。 |

### 6. 快照与领域验收

| ID | 文件:行号 | 值 | 上下文 | 分类 | 动作、归属与理由 |
|---|---|---|---|---|---|
| V01 | ai_undo.py:48 | 50 snapshots | DEFAULT_KEEP | 业务阈值 | 已有本模块常量；可选有界 `[dev] ai_undo_keep`，独立于审计档案 5 份及业务备份 10 份，不能扩大为一份全局 KEEP。 |
| V02 | ai_undo.py:90 | 0.01、0.03、0.07 s | _replace_index 退避 | 业务阈值 | 先命名本模块 INDEX_REPLACE_RETRY_DELAYS_S；与 W16 同为替换失败策略，抽共享底层原子替换服务时一起迁移，保留最后一次 replace（:96）与异常传播语义。 |
| V03 | ai_verify.py:521、541、577 | 0.005 currency units | 支出/存钱/财务初始值比较容差 | 业务阈值 | 合成本模块 MONEY_ABS_TOLERANCE；三处必须同改。边界是严格 < 与对应失败 ≥，不得顺手改比较符；跨模块共享前核对金额精度归属，不进用户配置。 |
| V04 | ai_undo.py:221、226 | 12 hex chars | snapshot_id / blob 随机标识长度 | 业务阈值 | 抽本模块 SNAPSHOT_ID_HEX_CHARS；存储标识兼容要求，不与 :389 的哈希诊断预览长度按值合并，不进设置。 |
| V05 | ai_undo.py:389 | 12 hex chars | stale 冲突日志中的哈希前缀 | 业务阈值 | 抽本模块 HASH_LOG_PREFIX_CHARS；只控制日志，不是快照身份格式。 |
| V06 | ai_verify.py:203 | 80 chars | 命令失败回执截断 | 业务阈值 | 抽本模块 VERIFY_FAILURE_MAX_CHARS；与 ai_guard.py:226 相近但先确认是否同一输出契约，未确认前不建共享文字长度常量。 |
| V07 | ai_verify.py:317 | 1 unit | consume 缺省 amount | 业务阈值 | 与写入端的默认消耗量同源，不能独立调参；脚本 CLI 默认见 scripts/actions_cli.py:167。静态默认一致，运行行为未验证。 |
| V08 | ai_verify_inventory.py:193 | 1 dose/unit | 验收计算 remaining_doses 回退 | 业务阈值 | 与 scripts/actions_cmds_items.py:79、src/models/inventory.py:216、308 同一库存默认语义；归库存领域规范化入口，不进 `[dev]`。 |
| V09 | ai_verify_plans.py:100、113 | daily/1、1 次/天 | schedule 规范化与回读格式 | 业务阈值 | 归习惯领域规范化；与 src/models/habit.py:113 共源，避免写入与验收各设默认，不新增配置。 |

### 7. 提示词规则、上下文预算与示例

| ID | 文件:行号 | 值 | 上下文 | 分类 | 动作、归属与理由 |
|---|---|---|---|---|---|
| P01 | ai_prompts.py:39–40 | 8 条/轮、1 block、24 条/请求 | 指令上限声明 | 业务阈值 | 引用 A16 的执行器常量生成文字；ai_loop_guards.py:78、88 同步，避免提示词宣称与实际执行不同。 |
| P02 | ai_prompts.py:52、64、69、73–81 | 6 大节、各起止时刻、1–7 星期、2 小节/大节、1–16 示例周 | 学校时段映射和导入指导 | 业务阈值 | 时段/节数取 src/models/course.py:25–32 的 PERIOD_TIMES；星期范围是日历结构，学期“1–16”不是全局默认总周数；2 小节映射是导入领域约定，留有来源说明，不能与普通除 2 运算混同。 |
| P03 | ai_prompts.py:54 | 120 / 500 chars | 标题/备注上限声明 | 业务阈值 | 以 scripts/actions_specs.py:7、10 的 MAX_TITLE / MAX_NOTE 为准，生成提示或加一致性测试；不把服务层描述另设一套配置。 |
| P04 | ai_prompts.py:175、300 | 7 days | 会员不足 / 保质期提醒默认窗口 | 业务阈值 | 取库存领域 src/models/inventory.py:30、378、410 的 RENEW_WARNING_DAYS；保质期允许单物品 remind_before_days 覆盖，不能把用户“提前30天”示例当新全局默认。 |
| P05 | ai_prompts.py:302 | 1/4 | 常备量不足比例 | 业务阈值 | 与 src/models/inventory.py:432 的 left * 4 <= target 同源，命名应表达库存比例/分母；保持 ≤ 边界，不进 `[dev]`。 |
| P06 | ai_prompts.py:271 | 1/2/4/7/15/30 days | 错题复习间隔声明 | 业务阈值 | 取 src/models/study.py:44 的 REVIEW_INTERVALS 生成文字；留领域模块，不在提示词复制规则序列。 |
| P07 | ai_prompts.py:324–326 | 雨码范围、35 °C、0 °C | 天气联动声明 | 业务阈值 | 文字由 W07/W08 的天气分类及阈值生成；35 °C 的文案“超过”须与 hints.py:61 的 ≥ 一致，0 °C 的 < 已一致。雨码本体仍按协议局部值保留。 |
| P08 | ai_prompts.py:409 | 20 records | 支出上下文最近条数 | 业务阈值 | 抽本模块 EXPENSE_CONTEXT_MAX_RECORDS；如要调输入预算，进有界 `[dev]`，不与附件 20 个共享。 |
| P09 | ai_prompts.py:517 | 10 populated dates | 计划上下文日期桶数量 | 业务阈值 | 抽本模块 PLAN_CONTEXT_MAX_DATES；实现是今天起最多 10 个“有计划的日期”，不是未来 10 个自然日。:513 和 ai_service.py:623 的文案需按实现修正；改变成自然日窗口属于另一次行为变更。 |
| P10 | ai_prompts.py:219 | quantity 1 | 用户未说数量时的默认 | 业务阈值 | 与 scripts/actions_cmds_items.py:135 的“仅 None 才回退 1”同源；0 必须保留为已用完（scripts/actions_cli.py:103–104），不使用 or 1 改写数量。 |
| P11 | ai_prompts.py:558 | 1 day | 习惯周期文本回退 | 业务阈值 | 归习惯领域默认显示规则；不能因值为 1 自动排除，也不与每日次数 daily/1 混为同一单位。 |
| P12 | ai_prompts.py:51、60–62、92、102–111、119、128–158、173、181–208、229、238、245–249、260–267、299–300、315 | 示例日期/ID/金额/数量/尺寸/非法边界等，完整值见词法清单 | 命令用法、用户叙述与反例（上述已单列的规则除外） | 局部字面量 | 保留示例，不把 12 个月会员、150 满分、180 分钟试卷、2027 日期、30 天用户要求、--day 9 反例配置化。示例本身不证明默认值/校验上限。 |

### 8. SettingsManager 中的数字默认值

| ID | 文件:行号 | 值 | 上下文 | 分类 | 动作、归属与理由 |
|---|---|---|---|---|---|
| S01 | settings_manager.py:29 | "1" minute | General.reminder_check_interval_minutes | 业务阈值 | 默认项存在，但消费链未接线（R13）；不新增另一同义键，先决定保留分钟精度还是支持配置。非 `[dev]` 的已有 General 键。 |
| S02 | settings_manager.py:39–40 | "8192"、"0.3" | AI.max_tokens / temperature | 业务阈值 | 保留已有 `[AI]` 键（非 `[dev]`）；输出预算默认共源，temperature 消费缺口见 A28。 |
| S03 | settings_manager.py:49 | "200" px | Window.sidebar_width | 设计值 | **已有对应令牌入口**：src/ui/components/sidebar.py:172 实际读 LAYOUT["sidebar_width"]，src/ui/styles/theme.py:58 从 layout 加载。该 INI 键未检出消费者，建议删除冗余默认而非再连一套宽度；令牌当前数值未读/未验证。 |
| S04 | settings_manager.py:50 | "320" px | Window.ai_panel_width | 设计值 | **建议删除（语义/消费者未落实）**：限定扫描未检出该键的消费；不据数值臆造 token。若后续恢复面板宽度偏好，先确认布局语义及现有 token，再决定新增令牌或保存用户尺寸；当前不新增 token。 |
| S05 | settings_manager.py:54–55 | "3" days、"10" copies | Backup.backup_interval_days / max_backups | 业务阈值 | 保留业务备份配置（非 `[dev]`）；max_backups 在 scripts/actions_backup.py:51 读取且夹为 1–100，interval_days 未检出消费者。两项不能报告为均已生效。 |
| S06 | settings_manager.py:59 | "587" | Email.smtp_port 默认 | 业务阈值 | 保留 `[Email]` 非 `[dev]`，与 I08/R15 共源；这是服务器部署端口，非视觉/算法数字。 |
| S07 | settings_manager.py:244、252 | "31.23"、"121.47" | Weather.lat/lon 属性回退 | 业务阈值 | 天气坐标默认唯一源建议放天气配置所属层；其它服务引用，无需让服务层导入 UI；已有键非 `[dev]`。 |
| S08 | settings_manager.py:67、70、73 | "20"、"10"、"30" currency units | Balance 三类余额提醒阈值 | 业务阈值 | 已在 `[Balance]` 用户配置（非 `[dev]`）；按校园卡/水卡/电费独立，不按同值 10/30 合并其它业务。动态 key 消费见 reminder_rules.py:199–208。 |

### 9. 经复核保留的结构数字

这些是复查词法清单后保留的局部值，单列用来解释“代码有数字，但无需新增阈值”的结果。普通 0/1 下标等仍按总口径排除，不逐 token 膨胀决策项。

| ID | 文件:行号 | 值 | 上下文 | 分类 | 动作、归属与理由 |
|---|---|---|---|---|---|
| E01 | ai_audit.py:90 | 2 | 去掉 -- 参数前缀 | 局部字面量 | 保留字符串语法长度，不命名成业务阈值。 |
| E02 | ai_prompts.py:416、417、505、562 | 10、1、7 | ISO 日期提取、金额显示精度、星期索引 | 局部字面量 | 保留格式/日历结构值；与 P08/P09 的上下文预算截断区分。 |
| E03 | ai_service.py:54、629–630、679、688、690、705 | 2、0/1、7、10 | 围栏/单双周奇偶、金额格式、星期、换行字符码 | 局部字面量 | 保留算法/格式；chr(10) 是换行不是保留 10 条。 |
| E04 | ai_undo.py:198、311 | 2 | JSON indent | 局部字面量 | 保留序列化排版，无需设计 token 或设置。 |
| E05 | ai_verify.py:40、53、522 | 2、10 | argv 偏移/去 --、ISO 日期提取 | 局部字面量 | 保留解析结构数字；不是命令数量和前瞻日期预算。 |
| E06 | ai_verify_study.py:127 | 10 | 目标日期的 ISO 日期部分 | 局部字面量 | 保留；没有服务层自设复习间隔，领域间隔见 P06。 |
| E07 | budget.py:32、45、49 | 10 | ISO 日期提取 | 局部字面量 | 保留格式长度，不与 HISTORY_DAYS 合并。 |
| E08 | data_manager.py:51 | 2 | JSON indent | 局部字面量 | 保留序列化格式，与 3000 ms 轮询独立。 |
| E09 | git_sync.py:101 | 2 | git push 命令前两个 argv | 局部字面量 | 保留命令结构匹配，不作为重试次数。 |
| E10 | paths.py:18 | 2 | __file__.parents[2] | 局部字面量 | 保留仓库层级定位，属于路径结构而非可调层数。 |
| E11 | reminder_rules.py:34、74、87、122、145、160、186、224、232、243、359 | 10/16 chars、60 | ISO 日期/分钟精度显示、小时/分钟/秒换算 | 局部字面量 | 保留格式与单位换算；不能与 30 min 冷却等领域值一同配置。 |
| E12 | reminder_service.py:182、327、470 | 2 decimals、60、10 chars | 金额格式、分钟换算、日期提取 | 局部字面量 | 保留；没有新的 60 分钟超时。 |
| E13 | task_store_sqlite.py:191 | 3 | EXPLAIN QUERY PLAN 描述列下标 | 局部字面量 | 保留结构下标（为普查对账单列，不要求抽常量）。 |
| E14 | weather_service.py:160 | 1000 | TTL 秒转 QTimer 毫秒 | 局部字面量 | 保留单位换算；TTL 真值已经是 CACHE_NOW。 |
| E15 | weather_store.py:69 | 2 | JSON indent | 局部字面量 | 保留缓存序列化格式，不是重试次数。 |

## 既有 settings.ini 键与引用位置

此处“既有键”仅指**代码中已有名称**，不表示实际用户文件已填值。仅用源码检索；没有读取用户配置，也没有调用 SettingsManager。`src/services/settings_manager.py:22–83` 是默认声明，`:197–211` 是通用读取器，不算每个键已被业务消费的证据。数值行的分类详见 S01–S08。

| 分区/键 | 默认声明或回退位置 | 实际引用/状态 | 归属建议 |
|---|---|---|---|
| General.reminder_check_interval_minutes | src/services/settings_manager.py:29（1） | 在 src/scripts/plugins 的 Python 文本中仅检出该声明；src/services/reminder_service.py:258 仍固定 60000 ms | 现有 General 用户键，非 `[dev]`；未接线，不宣称已生效。 |
| AI.max_seconds | src/services/ai_service.py:167、171（90） | :193 构造 deadline，:195 每轮开始前判定；DEFAULT_SETTINGS 未声明 | 保留已有 AI 键，非 `[dev]`；明确软预算，统一默认/坏值回退。 |
| AI.max_tokens | src/services/settings_manager.py:39（8192） | src/services/ai_service.py:176–180 读取/夹取，:191、:203 传入；src/services/ai_providers.py:31、119 透传 | 保留 AI 非 `[dev]`；512–32768 是当前代码边界，提供商支持度未验证。 |
| AI.temperature | src/services/settings_manager.py:40（0.3） | 未检出 SettingsManager 对该键的读取；src/services/ai_service.py:204 写死 0.3；src/services/ai_providers.py:32、120 只透传实参 | 已声明未消费；接线前补数值校验，非 `[dev]`。 |
| AI.provider / api_endpoint / model / api_key | src/services/settings_manager.py:34–37 | src/services/ai_service.py:423–427、456；api_key 属性封装在 src/services/settings_manager.py:226–232，余额查询使用于 src/services/ai_service.py:515–516 | 保留部署配置；本报告不抄录实际密钥，端点也仅列源码默认。 |
| Window.sidebar_width / ai_panel_width | src/services/settings_manager.py:49–50（200/320） | 键文本检索未发现消费者；sidebar 的实际尺寸来自 src/ui/components/sidebar.py:172 的 LAYOUT | 设计项：优先删除失效默认；不凭空新增 token。 |
| Backup.backup_interval_days | src/services/settings_manager.py:54（3） | 限定源码扫描未发现消费者 | 未接线；不能据声明宣称“每 3 天备份”。 |
| Backup.max_backups | src/services/settings_manager.py:55（10） | scripts/actions_backup.py:50–53 直接用 ConfigParser 读取（未执行）；:149 参与轮转 | 保留 Backup 非 `[dev]`，当前夹为 1–100，坏值回退 DEFAULT_MAX_BACKUPS。 |
| Email.smtp_port / smtp_host / smtp_user / smtp_pass / recipient | src/services/settings_manager.py:58–61；recipient 无默认声明 | src/services/reminder_service.py:579–585 快照给 EmailConfig，src/services/email_sender.py:38–46 发送；端口另有默认 587（:29） | 保留 Email 非 `[dev]`；recipient 缺省回退用户地址，与数字治理独立。 |
| Email.last_reminder_check | src/services/settings_manager.py:62（空串） | src/services/reminder_service.py:236 读取；:76 写回；:73–74 每 5 分钟节流 | 运行状态，不挪到 `[dev]`，不把时间戳当可调阈值。 |
| Balance.{campus_card,water_card,electricity}_threshold | src/services/settings_manager.py:67、70、73（20/10/30） | src/services/reminder_rules.py:199–208 动态 key；src/services/ai_prompts.py:482–483、531–532；src/ui/panels/settings_panel.py:613、669 读写 | 已有用户配置，非 `[dev]`；动态引用已按前缀展开。 |
| Balance.*_enabled / *_balance / last_balance_notify_date | src/services/settings_manager.py:65–74 | src/services/reminder_rules.py:200–203；src/services/reminder_service.py:352、498；src/ui/panels/settings_panel.py:608–609、667–668 | 开关/余额是用户数据，last_* 为运行状态；不因配置里有数字就视为阈值。 |
| Weather.lat / lon | src/services/settings_manager.py:244、252 属性回退，未列 DEFAULT_SETTINGS | src/services/ai_service.py:558–561；src/services/weather_service.py:146–147；src/services/settings_manager.py:289、309 为迁移检测/写入 | 保留 Weather 非 `[dev]`，默认坐标统一；迁移函数仅阅读未执行。 |
| Weather.api_key / api_host / auto_update | src/services/settings_manager.py:78–80 | 同文件 :258–280 属性封装；WeatherService 凭证入口见 src/services/weather_service.py:139–142，是否由应用完整接线未逐链验证 | 现有 Weather 非 `[dev]`，不得把配置存在写成每条路径均已使用。 |
| General.quiet_start / quiet_end | src/services/reminder_rules.py:247–248（23:00/07:00），未列 DEFAULT_SETTINGS | src/services/reminder_service.py:364 调 water_quiet_window | 用户免打扰时段，非 `[dev]`；补唯一默认源与时间格式校验。 |
| General.water_reminder / reminder_enabled | water_reminder 在 src/services/reminder_service.py:362 回退 true；reminder_enabled 默认见 src/services/settings_manager.py:28 | src/services/reminder_service.py:362、564；src/app.py:159 读取总开关 | 已有用户开关，非 `[dev]`；不是“0/1 数字配额”。 |
| Inventory.last_restock_notify_date | src/services/reminder_service.py:508 回退空串，未列 DEFAULT_SETTINGS | :508 判断当天是否发过，:514 写回 | 提醒运行状态，不是新增配置阈值。 |

上述“未检出消费者”来自限定目录的 Python 文本扫描，不能排除字符串动态拼接、外部工具或插件外部引用；因此删除旧 INI 默认时只删代码中无效声明，不擅自清理真实用户文件。当前未检出服务层 `[dev]` 分区读取；本报告所有 `[dev]` 键均为建议，尚不存在实现。

## 排除项与扫描局限

| 排除组 | 证据示例 | 处理 |
|---|---|---|
| 普通 0/1/-1 初值、哨兵、索引、循环加减 | src/services/ai_ledger.py:69–75、167；src/services/ai_verify_coverage.py:128–144、187、215；src/services/ai_verify_plans.py:194、213–215 | 不列候选，不要求抽“ZERO/ONE”；1 day/1 retry/0 °C 已在业务项单列。 |
| 注释/文档中的日期、审查编号、文件尺寸上限描述、例子 | src/services/ai_approval.py:1；src/services/ai_prompts.py:4；src/services/ai_verify.py:263–266 | 保留说明，不把文档里的 800 行/2026 年变成产品配置；真实规则的重复说明已用 A/P/R 项关联。 |
| 标识符、库名、编码名中的数字 | src/services/ai_undo.py:80 的 sha256、src/services/hermes_ledger.py:23 的 sqlite3、src/services/settings_manager.py:117 的 utf-8、src/services/ai_approval.py:33 的 PySide6 | 非数值参数；字符串词法筛查会对 sha256 等产生“56”子串噪声，已排除，不能以原始 token 数当违规数。 |
| 正则字符类、命令名、版本/接口号 | src/services/ai_policy.py:67 的 python3? / [0-9]；src/services/openmeteo.py:26 的 v1；src/services/weather_service.py:43–45 的 v7/7d | 保留协议/语法，雨码/手机号/ABI 在明细中另做局部值说明。 |
| 金额显示、哈希、日期格式的重复结构值 | src/services/deepseek.py:79 的 .2f；src/services/ai_verify.py:524、543；src/services/openmeteo.py:88、111 | 保留局部格式；金额比较 0.005、哈希前缀长度等实际策略已另列。 |
| 无本轮数字候选的文件 | src/services/__init__.py（空文件）；src/services/error_hook.py:1–43；src/services/plugin_manager.py:1–184；src/services/reminder_preference.py:1–35 | 已纳入范围，未因没有数字而漏文件；其异常注释/符号不是数字阈值。 |

词法工具不是 Python parser：f-string 中的表达式数字可能落在字符串记录，标识符中的数字可能不单列；已追加逐行数字回扫来交叉检查。143 条不在 token 索引中的含数字行经复核为标识符/导入、注释、已关联规则或 API 路径等，不另制造运行阈值；原始输入与文件 hash 可复核。没有使用系统 Python 代替项目 venv，也没有运行项目模块。

Provider 侧特别限制：`src/services/ai_providers.py:77–79` 只给 OpenAI 适配分支显式设置 120 s；Anthropic 分支 `:25` 没有显式 timeout。`:124–130` 对异常去掉 reasoning_effort 再调用一次，不仅限注释提及的 HTTP 400。SDK 内部超时/自动重试次数、本次请求真实墙钟耗时均**未验证**；不得将代码注释的 SDK 默认值当现测数据。

## 统计

### 按类别与主动作

本表统计明细的 **141 个决策项**（分组行），不是 934 条词法记录的等量分类，也不是 141 处实际修改。主动作每项只计一次；已命名常量可保留，建议性 `[dev]` 不另计“必须新增配置”。归并同源的引用项也可能与唯一真值项同时在表内，实施时不能据此重复改同一处。

| 类别 | 决策项 |
|---|---:|
| 设计值 | 2 |
| 业务阈值 | 108 |
| 局部字面量 | 31 |
| 合计 | 141 |

| 主动作 | 决策项 | 口径 |
|---|---:|---|
| 保留已有模块常量/配置/已注释规则 | 33 | 可补单位名、默认校验/消费状态说明；不因已命名就重复新抽象。 |
| 抽取或补齐本模块命名常量 | 43 | 包含同模块两个位置同源及规则边界命名；可选 `[dev]` 仅是后续部署需求。 |
| 归所属领域共享、复用/接线既有配置、生成同源描述 | 32 | 优先现有 ai_instructions、模型、天气配置或命令规格；不是建全局数字模块。 |
| 保留局部协议/算法/格式/示例 | 31 | 不进入设计 token 或业务设置。W07 协议数据保留，P07 的消费描述再同源生成。 |
| 删除失效设计默认（建议） | 2 | S03 已有令牌入口；S04 未检出消费者且语义未落实。没有经验证“需新增 token”的设计项。 |

主动作的逐 ID 分组与统计由本棒 `verify-services.cjs` 的显式规则复算，结果保存在 `复盘记录/xingchi-6.1sol/w62/统计与校验.json`；分类判断以明细理由为准。

### 按文件（含零候选文件）

统一前缀为 `src/services/`。

| 文件 | 设计值 | 业务阈值 | 局部字面量 | 合计 |
|---|---:|---:|---:|---:|
| __init__.py | 0 | 0 | 0 | 0 |
| ai_approval.py | 0 | 3 | 0 | 3 |
| ai_audit.py | 0 | 7 | 2 | 9 |
| ai_guard.py | 0 | 3 | 1 | 4 |
| ai_instructions.py | 0 | 2 | 0 | 2 |
| ai_ledger.py | 0 | 0 | 0 | 0 |
| ai_loop_guards.py | 0 | 3 | 0 | 3 |
| ai_policy.py | 0 | 0 | 0 | 0 |
| ai_prompts.py | 0 | 11 | 2 | 13 |
| ai_providers.py | 0 | 1 | 1 | 2 |
| ai_service.py | 0 | 12 | 1 | 13 |
| ai_undo.py | 0 | 4 | 1 | 5 |
| ai_verify.py | 0 | 3 | 1 | 4 |
| ai_verify_coverage.py | 0 | 0 | 0 | 0 |
| ai_verify_inventory.py | 0 | 1 | 0 | 1 |
| ai_verify_plans.py | 0 | 1 | 0 | 1 |
| ai_verify_study.py | 0 | 0 | 1 | 1 |
| api_service.py | 0 | 1 | 0 | 1 |
| attachments.py | 0 | 4 | 1 | 5 |
| budget.py | 0 | 3 | 3 | 6 |
| data_manager.py | 0 | 1 | 1 | 2 |
| deepseek.py | 0 | 1 | 0 | 1 |
| email_sender.py | 0 | 3 | 0 | 3 |
| error_hook.py | 0 | 0 | 0 | 0 |
| finance.py | 0 | 1 | 1 | 2 |
| git_sync.py | 0 | 3 | 1 | 4 |
| hermes_gateway.py | 0 | 1 | 1 | 2 |
| hermes_ledger.py | 0 | 2 | 1 | 3 |
| hints.py | 0 | 1 | 1 | 2 |
| openmeteo.py | 0 | 4 | 1 | 5 |
| paths.py | 0 | 0 | 1 | 1 |
| plugin_manager.py | 0 | 0 | 0 | 0 |
| reminder_preference.py | 0 | 0 | 0 | 0 |
| reminder_rules.py | 0 | 8 | 1 | 9 |
| reminder_service.py | 0 | 9 | 2 | 11 |
| settings_manager.py | 2 | 6 | 0 | 8 |
| single_instance.py | 0 | 1 | 1 | 2 |
| task_store_sqlite.py | 0 | 1 | 2 | 3 |
| weather_service.py | 0 | 6 | 2 | 8 |
| weather_store.py | 0 | 1 | 1 | 2 |
| 合计 | 2 | 108 | 31 | 141 |

## 归属与命名方案

1. **本模块优先**：没有共同变更要求的参数各归原模块。名字表达含义、单位和作用域：`BALANCE_CACHE_TTL_S`、`WEATHER_PROMPT_CACHE_TTL_S`、`SYNC_DEBOUNCE_MS`、`CUSTOM_REMINDER_GRACE_MINUTES`、`AUDIT_DIGEST_HEX_CHARS`；不能写 VALUE_300，也不以 token_xxx 命名非设计值。依据为各 A/W/R/I 明细的调用用途。
2. **同规则才共享**：命令上限归 `src/services/ai_instructions.py:31–34`，DDL 天数归 `src/services/reminder_rules.py:16`，课程时段归 `src/models/course.py:25–32`，库存/错题规则归模型，标题/备注长度归 `scripts/actions_specs.py:7–10`。避免为两个相同数字新建常量杂物箱，也避免为了引用数字制造 services→UI 的反向依赖。
3. **已有用户设置优先**：AI 预算、SMTP 端口、余额阈值、天气坐标、免打扰窗口保留既有分区（非 `[dev]`）。不能把配置声明等同于消费已接通；temperature、轮询间隔、备份间隔和宽度键的消费状态见键表。
4. **`[dev]` 可选且有界**：工程超时/退避/缓存/同步/写盘周期原则上先命名常量，只在确有离线调试或部署需要时增加 `[dev]`，不加设置界面控件。接入时需处理缺省、非数、零、负数、极大值及单位换算，不得降低安全保护或改变 R-006 单实例超时。当前不存在已实现的新 `[dev]` 键。
5. **设计值**：本次仅发现两个 INI 宽度默认，均未检出 INI 消费。sidebar 已有布局令牌消费证据；ai_panel_width 的令牌对应关系未验证。优先清除冗余声明，不让 SettingsManager 导入 Qt theme，也不擅自改设计 token 数值。

## 分批实施计划（仅方案，本轮不执行）

预计处数按“要处理的代码/文案锚点”估算，不含新增常量声明、import 和测试行；不是精确 patch 行数。先做数值不变的同源化，接配置导致的行为变化另批验证。所有批次都不得扩大任何门禁基线。

| 批次/优先级 | 文件与证据锚点 | 预计处数 | 内容/收益 | 风险与验收条件 |
|---|---|---:|---|---|
| B1 高 | ai_instructions.py:31–34；ai_prompts.py:39–40；ai_loop_guards.py:60–65、78、88 | 7–10 | 指令上限和循环告知文案同源，保留 1/8/24、2/3 次现有规则 | 中：提示词生成容易转义错误；必须跑 test_prompt_consistency.py，并验证第 8/9、24/25 条及第 2/3 次重复边界，字符串生成不导入 UI。 |
| B2 高 | ai_service.py:167–180、204；settings_manager.py:39–40 | 7–10 | AI 默认预算共源；temperature 接现有键需单独行为测试 | 中：有效/缺失/坏值配置，512/32768 边界；验证软预算只阻止下一轮，不虚称取消正在进行的 SDK 请求。 |
| B3 高 | ai_service.py:84、194、327、332、511、529、751、753；ai_prompts.py:409、517 | 10–14 | AI 轮次、日志、两类缓存、上下文预算命名，派生最后一轮索引；修“10 天/10 交换”失实文案 | 中：缓存独立过期、16 消息裁剪及 10 个有计划日期不变；日期稀疏/跨月场景不能变成自然日窗口。 |
| B4 高 | reminder_rules.py:16–19、218、247–248、336；reminder_service.py:258、381、462、526 | 9–14 | DDL 引用现有规则、免打扰默认共源、清理/宽限/节拍命名；先保持 1 min tick | 中高：3 天/6 小时/30 分钟冷却、跨夜静默、5 分钟宽限、1 天清理；2/720 分钟补跑阈值及超限跳过都需沙箱顺序断言。 |
| B5 中 | openmeteo.py:27–29、74、93、122；weather_service.py:50、79–89、163、171、256、367；settings_manager.py:244、252；ai_service.py:558–559 | 12–18 | 默认坐标、AI 预报范围同源，天气网络/缓存/节拍/退出预算命名 | 高：提供商间参数独立、无网络测试；模拟超时和线程完成顺序，配额 warn/limit 边界；不承诺 11 s 等待能强制终止线程。 |
| B6 中 | ai_audit.py:37–57、115、136、141、227；ai_approval.py:44、125、202；ai_guard.py:91、113、209、226 | 11–16 | 审计/审批保护与摘要策略命名，保留既有拒绝/脱敏边界 | 高：离线注入身份/长度上限/深度 6 与 7/轮转边界；不能把脱敏最短匹配等安全参数暴露成任意 `[dev]`。 |
| B7 中 | ai_undo.py:48、90、221、226、389；weather_store.py:29；attachments.py:34–38、139、159 | 9–13 | 快照/附件标识、限额和重试序列命名；确认等价后再抽共享 replace 策略 | 高：旧附件/旧 snapshot 仍可读；3 次退避加最后 1 次 replace 的顺序、异常语义和 stale 检测保持；文件操作仅沙箱。 |
| B8 中 | ai_verify.py:317、521、541、577；ai_verify_inventory.py:193；ai_verify_plans.py:100、113；ai_prompts.py:52、54、175、219、271、300、302、324–326 | 12–17 | 金额容差、模型默认、领域提示词同源 | 高：0.005 严格边界、quantity=0、daily/1、库存 1/4、35 °C 的 ≥ 文案与代码一致；不把预算 30 天窗口改成库存 7 天窗口。 |
| B9 中 | data_manager.py:113；deepseek.py:24；email_sender.py:29、33、82；git_sync.py:83、99、121；hermes_ledger.py:74、88；task_store_sqlite.py:71 | 9–12 | 数据轮询、网络、后台收尾、同步和账本诊断参数命名 | 中高：参数注入、毫秒/秒、后台队列退出及 git 超时模拟；不改变单实例 key/300/5000 ms，也不改 DATA_FILES/DATA_DIRS。 |
| B10 低 | settings_manager.py:29、49–55；src/ui/components/sidebar.py:172（消费证据） | 2–4 | 优先删除两项无消费者宽度默认；单独记录未消费的提醒/备份间隔，不贸然接线 | 低到中：不清理真实 INI，不导入 UI 获取 token；如要恢复用户可调轮询/备份，另定行为验收再实施，不能混入常量整理。 |
| B11 保持 | F01–F07、W04/W07/W15、I15/I18/I19/I22、E01–E15 及其它现有常量 | 0（除必要单位命名/注释） | 保留有意义的现有领域常量、算法、协议、schema 与局部格式 | 不制造批量改名债；预算 90 天和此前 3 整月独立，schema 数字和 R-006 超时原样保留。 |

后续实施统一先用项目 venv `compileall` 检查目标路径，再补对应行为测试；测试数据仅用 sandbox fixture。提示词改动跑 `tests/test_prompt_consistency.py`；信号/线程/子进程改动补顺序与生命周期断言；存储命名/字段若有变化，补迁移兼容。每批提交前 `scripts/ci_local.py --keep-going` 全绿，跨功能批次额外跑 `scripts/acceptance_check.py`。环境当前无 venv，以上均为未来验收条件，**本轮未运行**。

回滚按上述批次的独立代码提交执行，优先只回滚新增常量/引用/提示词生成；不得回滚用户真实数据。未来若增 `[dev]`，缺省必须复现现有行为，旧 INI 缺键必须可读；不把代码回滚与清除用户配置/附件/快照混为一谈。本轮没有代码提交或数据变更需要回滚。

## 验证记录

已运行本棒自带的离线文本工具 `scan-services.cjs`、`verify-services.cjs`，未运行产品/项目检查脚本。验证结果见 `复盘记录/xingchi-6.1sol/w62/统计与校验.json`：

- 40/40 个服务文件 SHA-256 与本棒调查起点一致；本轮未修改服务源码。基准 HEAD 的 9 个已修改服务文件属于进入任务时已有变更，不回退、不代为提交。
- 580 个方法定义与 580 行索引登记相符；索引仅表示静态筛查，不是逐方法行为验收。
- 141 决策项 ID 唯一且六列完整；按文件/类别/主动作复算与报告一致（设计 2、业务 108、局部 31；主动作 33/43/32/31/2）。
- 275 处 Python 文件引用通过“文件存在、行号在范围内”的检查；这是引用结构校验，语义判断见正文证据，不代表自动证明每一条建议正确。
- 471 个代码数字 token：269 个关联明细，202 个按普通边界/结构值排除；221 个非 0/1/0.0 的代码 token 均有明细锚点，未关联项为 0。另有 463 条含数字字符串记录和 143 条词法外含数字行，已按示例/说明/协议/同源规则复查；不把两种扫描计数相加当唯一数字总数。
- 新报告和方法索引无 BOM；Git 仅使用命令级 safe.directory，未修改全局配置。rg 未安装，以 shell/Node 离线文本扫描替代。
- `.venv` 不存在，compileall、CI、pytest、acceptance **未运行**；应用 **未启动**，网络 **未访问**，`data/settings.ini` **未读取**，真实数据 **未改动**，未 commit / push。

本分工只交付服务层明细和方案；总表/跨目录汇总、共享 README、三套门禁报告不在 w62 的写入分工内，本轮未改动。后续按 B1–B11 单独授权实施，不能把本报告的建议当成已落地修复。
