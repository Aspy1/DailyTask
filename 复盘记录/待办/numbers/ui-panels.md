# w61 数字分类：面板、样式、主窗口与 i18n

状态：完成（只读静态勘察）。静态取证日期：2026-11-26。

## 基线与边界

- HEAD：`593131bd7112aa3f9c7339e569eda799ca36eeda`。工作树有大量既有改动，本文以本次工作树及 w61 文件摘要取证，禁止据此声称 HEAD 原文相同。
- 范围：`src/ui/panels/*.py`（22 文件）、`src/ui/styles/*.py`（4 文件）、`src/ui/main_window.py`（1 文件）；`src/ui/i18n` 不存在，已全量扫描实际 `src/i18n/`（2 个 Python 文件、24 个 JSON）。按任务明确要求额外只读 `design/tokens.json` 对照主题令牌，并定点追溯模型/设置/门禁/跨分工调用点；这些支持证据不扩入本次候选计数。
- 仅勘察、分类、统计与分批计划；不改代码/令牌/规则登记表，不读写真实 `data/`，不启动应用、不联网。
- `.venv` 不存在。项目门禁、pytest、compileall、生成脚本均未运行；不会以系统 Python 代跑。`rg` 未安装，以系统文本命令静态取证。没有运行截图、视觉验收或行为测试结论。
- w61 的逐方法索引与文件摘要保存在 `复盘记录/xingchi-6.1sol/w61/`。本报告是本分工唯一指定产出，不修改总表或共享 README。

## 分类口径与计数单位

三类沿用总任务书：设计值、业务阈值、局部字面量。设计值再区分已有语义对应令牌（复用）、需要新增语义令牌（新增）、语义不明待定；不因数值相等就强行复用令牌。业务值区分模块常量、所属共享模块、settings.ini（开发参数标 `[dev]`）。

最终明细以「一个候选源行」为一项，一项可含多个数值；跨行重复分别计数。值列是该源行的数字文本，混同行中的下标/零重置不因此都要迁移；建议动作只针对理由指出的语义值。明显下标、布尔替代、空布局和单位边界不计候选，但另列排除依据；QSS/HTML/正则/国际化文案中的数字不能只靠 Python 数字节点排除。示例文案与格式常数保留在局部类，避免数字普查被误读为全部要整改。

## 统计摘要

53 个源/语言文件，447 个函数/方法定义；全部文件逐行数字扫描得到 999 行词法命中，人工语义分类保留 455 个候选源行，排除 544 行。另只读对照 `design/tokens.json`，不把权威令牌定义重复算作待整改。逐行证据、定义定位与 SHA-256 基线均在 w61 目录。

| 范围 | 设计值 | 业务阈值 | 局部字面量 | 合计 |
|---|---:|---:|---:|---:|
| `src/ui/panels/` | 226 | 51 | 45 | 322 |
| `src/ui/styles/` | 66 | 0 | 7 | 73 |
| `src/ui/main_window.py` | 20 | 8 | 2 | 30 |
| `src/i18n/` | 0 | 9 | 21 | 30 |
| **合计** | **312** | **68** | **75** | **455** |

| 主动作（每源行只计一次） | 数量 | 含义 |
|---|---:|---|
| 复用令牌 | 138 | 现有尺寸/间距/圆角/文字角色可承接 |
| 新增令牌（含复用刻度） | 163 | 行内至少有一项缺少语义键，已存在的部分仍复用 |
| 新增令牌 | 3 | 单独缺失的描边、弹窗宽或单元格留白规格 |
| 待定（删除候选） | 8 | 两个旧样式工厂的数值；需核运行时可达性 |
| 抽模块常量 | 10 | 调用方独立的刷新/预览/上限等规则 |
| 抽所属共享常量 | 45 | 同一领域规则跨显示/输入/保存重复，含复用模型已有常量 |
| 复用所属常量/配置 | 10 | 已有设置默认值或模型常量，调用与文案要同源 |
| 进配置（非 dev） | 1 | 天气套餐额度，新增配置仅为方案 |
| 保留（已集中） | 2 | 已命名的轮询周期与备注长度上限 |
| 保留（明确哨兵） | 1 | 坏日期的远期哨兵 |
| 保留 | 74 | 剩余局部格式、协议、排序与示例 |
| **合计** | **455** | **其中 370 行有确定整改方向；8 行待定；77 行保留** |

设计值细分为：现成令牌 138、需补语义令牌/决策 166、删除待定 8。166 是涉及的源行数，不是要求新增 166 个 token；按用途合并规格。业务阈值中，66 行需要同源化/配置化，2 行已经集中。统计与下文明细逐行键一一对应，不等于门禁违规数量，也不是数值 token 的出现次数。

## theme.py 与 tokens.json 专题

加载层已同源，剩余问题集中在字符串模板和少量回退。`theme.py:23–24` 读取令牌文件；`theme.py:26–74` 分别导出字体、字号、角色、圆角、间距、控件、布局、动效、表面角色。不能因为本文件名为 theme，就把它内部的硬编码当成新的权威定义。

| 位置与数字 | 已有真值/缺口 | 执行方向 |
|---|---|---|
| `src/ui/styles/theme.py:469,481,488,496,679,684,716,722,784` 的 4/8 圆角 | `design/tokens.json:489–494` 有 radius_sm/md/lg/pill | 对应属性复用 RADIUS；含其他缺口的混合行仍按主动作“新增”统计 |
| `src/ui/styles/theme.py:488,600,614,680,683,696,721` 的 4/8/12/16 间距 | `design/tokens.json:521–529` 已有 SPACING 刻度 | 只替换来源，保持每边语义，不顺便改变内边距 |
| `src/ui/styles/theme.py:379` 的 fallback weight=400 | `design/tokens.json:451–454` 的 body 角色 | 对齐 body 真值；保留角色表缺失时的安全回退能力，不能改成无保护下标访问 |
| `src/ui/styles/theme.py:466,480,482,501,526,546,547,599,666,678,694,715` 的 1/2px 描边/分隔线 | colors.border 是颜色，不是宽度；controls 当前见 `design/tokens.json:288–295` | 补描边/分隔线规格；checkbox 的 2px 与普通 1px 不因同属 border 就合并 |
| `src/ui/styles/theme.py:469,470,483,503,506,507,510,511,533,634,646,659,662` 的 6/10/22/24/32/36 等 | 缺导航最小高、输入内衬、滚动条几何与下拉槽等语义规格 | 逐控件族补 controls/layout 键；全局 drop-down=24 与 combo_qss=22 保持区分，统一尺寸属于另一次视觉决策 |
| `src/ui/styles/theme.py:476,546,571,585,736,782` 的 500/600 字重 | `design/tokens.json:442–466` 只有现有六种完整文字角色；字号刻度/size_notes 不等于所有用途的现成角色 | 按导航、按钮、表头、FAB、标签补完整角色；现有 bodyStrong/sectionTitle/pageTitle 能承接的直接复用 |
| `src/ui/styles/theme.py:747,749,750,758,759,761,764,774` | 旧 toggle_switch_qss/card_qss 工厂；范围内静态检索仅定义 | 8 行记为删除待定，不先补旧规格令牌；动态 getattr、外部消费者、运行时可达性未验证 |
| `src/ui/styles/cards.py:35–55,78–80,103,124` | 卡片变体半径/颜色/pad/色条宽已用令牌；描边 1 仍独立 | 保留半径除2及坐标边界算法；仅让描边宽读新规格，不重写自绘路径 |
| `src/ui/main_window.py:123–124` 的最小尺寸与初始 1210×792 | 最小尺寸在 `design/tokens.json:341–342`，没有初始尺寸键 | 新增初始窗口宽/高语义规格；不把最小值 990×638 当成初始值 |
| `src/ui/panels/habit_panel.py:38,40,341,411`、`src/ui/panels/routine_dialog.py:32` | 210×135、FAB偏移64、字号FAB/2、弹窗380没有相应用途键 | 建议新增卡片最小尺寸、悬浮按钮边距、近期安排弹窗宽；字号引用 SIZE_FAB，避免与按钮直径强耦合 |

**现成角色不能漏算，也不能滥用。** `exam_panel.py:278–279`、`expense_panel.py:103–104`、`habit_panel.py:301–302`、`inventory_panel.py:134–135`、`routine_panel.py:288–289`、`task_panel.py:159–160`、`study_panel.py:240,384` 都已使用 pageTitle，重复的内联 600 可删除覆盖或从同一角色读取。`habit_panel.py:132,136`、`routine_panel.py:133–135`、`study_panel.py:297–298`、`expense_cards.py:30–31` 是 14px/600，可用 bodyStrong。反例：`course_panel.py:53–54` 是 13px/600，现有 bodySmall=13/400、bodyStrong=14/600 均不能原样替代；`expense_cards.py:74–75` 的20px/600金额也不因与pageTitle等值就自动同义。

上述新键均是方案，未改令牌。新增前在现有权威文件讨论用途；不按数值生成 token_6/VALUE_600，不为每个调用各造一个键，不把新规格当成已批准的视觉标准。颜色数值示例出现在 `color.py:12–14,53–54` 与 `theme.py:131` 的说明中，不能把这些说明里的 hex 算成运行时配色违规。`color.py:31,58` 的 255/0..1/.3f 是编码与序列化，不应搬进配色令牌。

## 业务值的归属与配置边界

| 规则族与证据 | 归属/建议名 | 同步范围与注意事项 |
|---|---|---|
| 考试 7/15 天：`exam_panel.py:196,198,228,230`；`main_window.py:500,502` | 考试规则所属模块，建议 EXAM_URGENT_DAYS / EXAM_SOON_DAYS | 卡底、徽章、状态栏共享分档；阈值不是颜色 token；保留过期、今天、7/8/15/16天各边界 |
| 状态栏最多5场：`main_window.py:489` 对照 `src/models/exam.py:61–66` | 调用方 STATUS_EXAM_QUERY_LIMIT | 已证实为 limit，非“未来5天”；不能把考试总数文案的含义在令牌化时改掉 |
| 刷新30秒、明日截止窗口、08:30、准备30分钟：`main_window.py:148,424,440–444` | 主窗口模块；STATUS_REFRESH_INTERVAL_MS、预览窗口天数、DEFAULT_FIRST_COURSE_HHMM、EARLY_COURSE_CUTOFF_HHMM、WAKE_PREPARATION_MIN | 时间兜底与早课判定先区分语义；明日+2天严格小于与任务单元格 today+3天小于等于不是完全相同的集合 |
| 点名提前30分钟：`src/i18n/zh-CN.d/course_table.json:3` | 已有 `src/models/course.py:36` ATTENDANCE_LEAD_MINUTES | 菜单文字用 {minutes}；消费方 `src/ui/widgets/course_table.py:223` 已读此常量。不同于起床准备时间，不合并 |
| 习惯/附加任务默认与选项：`habit_dialogs.py:94–95,170–172,211–213,247–248,291–292,311,334–335,360–380,424–437,468–472`；`habit_panel.py:263–279` | 规则所属的习惯、附加任务、库存模块分别负责 | 30分钟习惯、24小时延迟、15分钟附加任务、月4次、日1次、消耗默认1/上限99各自命名；输入选项/显示fallback/提交fallback同批同源；摘要最多2项独立留面板 |
| 学习分钟/满分/目标：`study_dialogs.py:61,143–145,189`；`study_panel.py:163,319` | 复用 `src/models/study.py:36,45–46` 的默认目标360、MAX_MINUTES、DEFAULT_FULL_SCORE | 模型已有分钟上限与满分默认；1000分输入上限还可对照 `scripts/actions_specs.py:209`，不要声称模型已执行同一上限。新增60/180分钟等默认要按用途命名 |
| 学习预览10/5项、备考30/90天：`study_panel.py:96,165,337` | 学习面板模块命名常量 | 和考试7/15天独立，不因都画红/橙色而合并业务规则 |
| 任务临期3天、归档20条：`task_cells.py:106`；`task_panel.py:503`；`src/i18n/zh-CN.d/task_panel.json:44` | 临期归任务规则模块，归档预览上限归面板 | 归档标题改{n}；MAX_NOTES在 `task_detail_dialog.py:56` 已集中，先保留。附件限制已引用服务常量，`task_detail_dialog.py:88–90` 无需再造配额 |
| 学期范围/季节预设：`src/i18n/zh-CN.d/semester.json:12,14–16,34` | 复用 `src/models/semester.py:26–36` 的上下限与 AUTUMN_START/SPRING_START | 翻译用占位符，UI按问题码传限值；16+1作为建议示例可保留，不强制改成默认学期数据 |
| 邮件与位置fallback：`settings_panel.py:245,301,440–441` | `src/services/settings_manager.py:59,243–252` 的配置默认来源 | 属正常用户设置，不进[dev]；复用默认定义/默认访问函数，不能用可能含无效已存值的属性替代真正默认值 |
| 天气额度与预报天数：`src/i18n/zh-CN.d/settings_panel.json:47`、`src/i18n/zh-CN.d/main_window.json:40` | 额度建议正常 Weather 配额配置；天数归天气视图展示规则 | 50000套餐额度未验证，支持未知/未配置；3天标题与 `src/ui/widgets/weather_dialog.py:167` 同源。widgets为w60的跨分工消费点，本轮只记录依赖 |

只在规则确需调试调整时考虑 `[dev]`，且不增加应用设置页条目。`settings_panel.py:49` 的 `_HERMES_POLL_MS` 已有名称与单位，可保留模块常量；`main_window.py:148` 的状态刷新周期亦优先模块常量。正常 SMTP、经纬度、套餐额度不放 `[dev]`。本次不读取实际 settings.ini、不新增配置键、不推定任何用户位置/套餐/密钥。

## 排除口径与保留边界

999行是宽松的含数字行扫描，包含注释、标识符、示例与结构数字；455候选逐行键之外的544行全部留有原始证据。筛选不能简单写成“数字>1才审”，也不能把所有切片都豁免。

| 排除项 | 代表证据 | 判据 |
|---|---|---|
| 注释/历史编号/文档例子 | `theme.py:48–57,119,131,366–370`；`habit_dialogs.py:3` | 非运行时规则；例子里的200不是实际max_width默认 |
| 导入/模块名/编码中的数字 | `theme.py:14–19,24,399–401`；`src/i18n/loader.py:60` | PySide6、i18n、qt6、utf-8为标识/协议 |
| 根布局零边距、零重置、stretch=1 | `course_panel.py:40–41,97`；`main_window.py:155–163`；`theme.py:509,513,522,663` | 关闭内边距/禁用子控件区域或结构比例；不新增ZERO_TOKEN |
| 下标、游标、计数初值、存在性边界 | `theme.py:185,211–229`；`inventory_panel.py:116,321,389–390,477`；`task_cells.py:39–40` | 0/1/-1为算法边界；列2/3/4与5列总数另外以局部类保留作普查证据 |
| 日期/颜色字符串切片 | `course_panel.py:182`；`task_panel.py:71,416,505`；`color.py:17,26` | [:10]/[:16]为ISO格式裁切，颜色[7:9]/[1:7]为格式重排；不同于habit_panel.py:279、study_panel.py:96、task_panel.py:503的产品预览上限，后三者已纳业务候选 |
| 数学恒等与日历边界 | `expense_panel.py:276,278,316,341,393`；`habit_panel.py:266,269,429`；`cards.py:101` | 求和初值0、金额正数边界0、每月第1日、频次为1的文案选择、明天+1日、像素矩形末端-1无需配置 |
| 已引用令牌、仅注释有数字 | `theme.py:435`；`inventory_cards.py:83`；`task_panel.py:49–50` | SIZE_BODY、SPACING与task_page_size已经同源；不因令牌值本身是数字而再报候选 |

局部类75行保留而不强行抽常量：ISO周长、CSS通道编码、百分比、几何除2、表格列号、版本/端点标识、格式精度、输入示例均各有上下文。`provider_catalog.py:17,23,31–32` 的模型名/端点版本未联网验证；本文只判断其字符串用途，不判断服务当前可用性。`inventory_dialogs.py:196` 的“12”已核对为placeholder，不是默认会员续费周期。

## 静态门禁观察（未运行）

`scripts/check_ui_tokens.py:37–40,157–177` 的数字相关检查是 font-size裸px、QFont大小与setFixed/Minimum/Maximum尺寸调用。按当前正则，`resize(1210,792)`、布局边距、QSS padding/radius、font-weight不属于这些数值模式，不能由“门禁绿”推导“数字同源已完成”。脚本的注释/docstring遮罩见 `scripts/check_ui_tokens.py:202–228`，f-string QSS不能误遮罩。

因此本报告455项与现门禁基线不是同一口径，不据本次静态报告增加基线或规则登记表。后续若扩数字检查，先按“属性语义+所属模块”出报告，再单独评估增量阻断；不要全仓禁止2/3/7/255，也不要把示例字符串和业务参数不分层地拦截。本轮没有运行check_ui_tokens、check_quality、ci_local或任何Python项目脚本。

## 分批执行计划

以下是后续代码整改方案，本轮只出报告。预计处数统一为本报告候选源行，包含同一行多个字面量；新令牌的定义行、测试与跨分工消费点是额外改动，不计入370。每批保持现有数值与业务边界，先同源化，再另行决定视觉/业务调整；小步提交，不能一次扫完全仓。

| 顺序 | 文件/范围与预计源行 | 必须同时做的事 | 风险与验收条件 |
|---|---|---|---|
| 0 待定支线 | `theme.py:747–774` 中8个删除待定源行 | 确认toggle_switch_qss/card_qss的动态/外部引用；确认无用途再删整工厂，否则记录真正用途并进入对应规格批次 | 未验证运行时可达性，本轮不删；不把旧40×22开关直接改成controls的44×24 |
| 1 现成样式令牌 | `theme.py` 中主动作“复用令牌”的16行 | 圆角、现有间距、body fallback同源；不改值，不破坏缺角色时fallback | 全局影响，但改动机械；检查深浅主题工厂输出及回退，tokens同步检查与门禁通过 |
| 2 全局缺口 | `theme.py` 41行 + `cards.py` 1行，共42行 | 先补描边/控件几何/文字角色语义键；按菜单、输入、滚动条、按钮等族分别小提交；跑gen_design_tokens | 全局视觉风险高；在可运行环境核125%/150%缩放、菜单/输入高度、中文裁切、深浅主题；本轮没有执行这些验收 |
| 3 课程/考试/任务/主窗口 | `course_panel.py`、`exam_panel.py`、`task_cells.py`、`task_detail_dialog.py`、`task_panel.py`、`main_window.py` 与course_table/task_panel翻译，共76行（设计60、业务16） | 先考试卡+主窗口52行，再课程/任务/两处文案24行；共享考试7/15天；任务3天与明日窗口保留各自端点；已有pageTitle去重复覆盖 | 刷新/重建/切主题同时核对；考试过期/0/7/8/15/16天、坏日期、limit=5、严格/非严格DDL边界均有隔离测试 |
| 4 财务与库存 | expense三文件25行；inventory_cards/dialogs/panel共44行；合计69（设计68、业务1） | 列宽独立命名、56/70按钮覆盖先保留变体；库存PAGE_SIZE=8令牌化；过期时间默认+3天命名；不改金额/库存算法 | 验收窄窗口、长标题、分页、续费placeholder、输入/换肤一致；同步校正inventory_panel.py:1“14 cards/page”与:58实际8的旧docstring |
| 5 习惯与近期安排 | habit_dialogs46行、habit_panel26行、routine_panel/dialog18行，共90（设计62、业务28） | 三个子批依次做；习惯/附加任务/库存各自持有默认规则；卡片尺寸/FAB/三态框/拖拽阈值令牌化 | 默认/坏输入fallback一致、附加任务选项不变、卡片不截字、拖拽顺序/点击阈值有顺序断言；不能改提醒业务或三态语义 |
| 6 学习与学期文案 | study_panel/dialogs与semester翻译，共32行（设计17、业务15） | 优先复用MAX_MINUTES、DEFAULT_FULL_SCORE、默认目标及学期常量；让限值文案收参数；学习30/90天与考试7/15天独立 | 分数/分钟/目标上下界、默认值、周汇总、预览10/5项与学期问题码文案参数均测试；确认模型与actions对同一规则一致 |
| 7 设置/插件/天气文案 | settings_panel、plugins_panel及天气两处翻译，共45行（设计39、业务6） | 设置默认读取同源；两个插件展示入口样式同批；额度配置支持未知、预报天数与w60消费点协同；已有轮询常量保留 | 用户配置不被覆盖、不泄露数据；无配置/无缓存文案可用；tr占位符齐全；沿用后台邮件/天气工作，不新增主线程网络 |
| **确定整改方向合计** | **370行：设计304、业务66** | **另保留77行；删除待定8行** | **370+77+8=455，与总表闭合** |

批2的“新增规格”是用途决策，不等同于把所有脱网格值永久合法化：保留旧值的兼容规格、批准统一到现有网格、删除冗余样式是不同选择，执行前逐控件族决定并留差异证据。不能仅因6/10/14数值接近就直接舍入到4/8/12/16。

每个实施子批都补新增行为的测试，写数据的测试使用sandbox；源码变更前按AGENTS做compileall。先跑相关测试，再跑 `scripts/ci_local.py --keep-going`；跨功能批次额外跑acceptance_check。令牌变动运行gen_design_tokens与同步测试。这里只列后续验收条件，没有把未运行项写成通过。

回滚按每个子批的精确提交/差异进行，保留现有工作树用户改动；不整仓重置、不碰真实data/、不增加quality_baseline。配置新增若改变默认访问路径，要覆盖旧配置缺键回退，不能要求用户清空settings.ini。JSON翻译加占位符后所有调用方须传同名参数：`src/i18n/loader.py:65–79` 会捕获格式错误并返回原文，因此“界面没崩”不等于没有漏传，测试要断言无裸占位符。

## 未验证项与本轮边界

- 无`.venv`，Python门禁、compileall、pytest、acceptance_check、令牌生成/同步测试均未运行；没有安装依赖或用系统Python替代。
- 按任务禁止启动应用与联网，动态调用、实际绘制/DPI/可访问性、天气套餐额度、外部模型/端点当前可用性未验证。
- 源码已有修改，不能把本报告当HEAD原文快照；SHA-256对应当前工作树。`inventory_panel.py:1` 的14页大小说明与:58的8冲突，按代码8出结论；因本任务明确不改代码，旧docstring随批4修正，不在本轮编辑src。
- 不改总任务的共享README/总表、PLAN、规则登记、基线或其他分工报告；本分工结论和计划完整保存在指定报告，跨w60消费点只标依赖。

## 逐行候选明细

### `src/ui/styles/theme.py`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/ui/styles/theme.py:379` | `400` | `spec = TEXT_ROLES.get("body", {"size": SIZE_BODY, "weight": 400})` | 设计值 | 复用令牌 | 字体兜底 400 已有 TEXT_ROLES.body.weight；读取同一角色，避免令牌变化而 fallback 漂移。 |
| `src/ui/styles/theme.py:461` | `4` | `QFrame[frameShape="4"] {{ border: none; background: transparent; color: transparent; }} /* HLine dividers */` | 局部字面量 | 保留 | QSS frameShape=4 是 Qt HLine 枚举协议，不是设计刻度；可另做枚举可读性整理，不进入配置。 |
| `src/ui/styles/theme.py:466` | `1` | `#topNav {{ background-color: {t["nav_bg"]}; border-bottom: 1px solid {t["border"]}; }}` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:469` | `8, 6, 16` | `border-radius: 8px; padding: 6px 16px; font-size: {SIZE_BODY}px;` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:470` | `32` | `min-height: 32px;` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:476` | `500` | `background-color: {t["nav_selected_bg"]}; color: {t["nav_selected_fg"]}; font-weight: 500;` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:480` | `1, 2, 0` | `QMenuBar {{ background-color: {t["bg_surface"]}; color: {t["fg_primary"]}; border-bottom: 1px solid {t["border"]}; padding: 2px 0; font-size: {SIZE_BODY_S}px; }}` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:481` | `4` | `QMenuBar::item:selected {{ background-color: {t["bg_elevated"]}; border-radius: 4px; }}` | 设计值 | 复用令牌 | 圆角 4/8 与常规内边距 4/8/12/16 已有 RADIUS、SPACING 语义刻度；按具体属性读取，维持当前数值。 |
| `src/ui/styles/theme.py:482` | `1, 4` | `QMenu {{ background-color: {t["bg_elevated"]}; color: {t["fg_primary"]}; border: 1px solid {t["border_strong"]}; padding: 4px; }}` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:483` | `6, 32, 6, 12` | `QMenu::item {{ padding: 6px 32px 6px 12px; }}` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:485` | `1, 4, 8` | `QMenu::separator {{ height: 1px; background-color: {t["divider"]}; margin: 4px 8px; }}` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:488` | `8, 16` | `QPushButton {{ background-color: transparent; border: none; color: {t["fg_primary"]}; padding: 8px 16px; border-radius: {RADIUS["radius_md"]}px; font-size: {SIZE_BODY}px; }}` | 设计值 | 复用令牌 | 圆角 4/8 与常规内边距 4/8/12/16 已有 RADIUS、SPACING 语义刻度；按具体属性读取，维持当前数值。 |
| `src/ui/styles/theme.py:496` | `8, 12, 4` | `QListWidget::item {{ padding: 8px 12px; border-radius: 4px; }}` | 设计值 | 复用令牌 | 圆角 4/8 与常规内边距 4/8/12/16 已有 RADIUS、SPACING 语义刻度；按具体属性读取，维持当前数值。 |
| `src/ui/styles/theme.py:501` | `1, 4, 8, 12` | `QTextEdit, QPlainTextEdit {{ background-color: {t["input_bg"]}; color: {t["fg_primary"]}; border: 1px solid {t["border"]}; border-radius: 4px; padding: 8px 12px; font-size: {SIZE_BODY}px; selection-background-color: {t["selection_bg"]}; selection-color: {t["fg_primary"]}; }}` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:503` | `0, 10` | `QLineEdit {{ background: transparent; color: {t["fg_primary"]}; border: none; padding: 0 10px; font-size: {SIZE_BODY_S}px; min-height: {FIELD_H}px; }}` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:506` | `8, 4, 0` | `QScrollBar:vertical {{ background: transparent; width: 8px; margin: 4px 0; }}` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:507` | `36, 4` | `QScrollBar::handle:vertical {{ background-color: {t["fg_disabled"]}; min-height: 36px; border-radius: 4px; }}` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:510` | `8, 0, 4` | `QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 0 4px; }}` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:511` | `36, 4` | `QScrollBar::handle:horizontal {{ background-color: {t["fg_disabled"]}; min-width: 36px; border-radius: 4px; }}` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:517` | `1` | `QSplitter::handle:horizontal {{ width: 1px; }}` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:520` | `4, 16, 1` | `QStatusBar {{ background-color: {t["status_bar_bg"]}; color: {t["fg_primary"]}; font-size: {SIZE_BODY_S}px; padding: 4px 16px; border-top: 1px solid {t["border_strong"]}; }}` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:525` | `8` | `QCheckBox {{ color: {t["fg_primary"]}; spacing: 8px; font-size: {SIZE_BODY}px; }}` | 设计值 | 复用令牌 | 圆角 4/8 与常规内边距 4/8/12/16 已有 RADIUS、SPACING 语义刻度；按具体属性读取，维持当前数值。 |
| `src/ui/styles/theme.py:526` | `18, 18, 2, 4` | `QCheckBox::indicator {{ width: 18px; height: 18px; border: 2px solid {t["fg_hint"]}; border-radius: 4px; background: transparent; }}` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:530` | `1, 0, 10` | `QComboBox {{ background-color: {t["input_bg"]}; color: {t["fg_primary"]}; border: 1px solid {t["border"]}; border-radius: {RADIUS["radius_md"]}px; padding: 0 10px; font-size: {SIZE_BODY_S}px; min-height: {FIELD_H}px; }}` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:533` | `24` | `QComboBox::drop-down {{ border: none; width: 24px; }}` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:534` | `1` | `QComboBox QAbstractItemView {{ background-color: {t["bg_elevated"]}; color: {t["fg_primary"]}; border: 1px solid {t["border_strong"]}; selection-background-color: {t["accent_bg"]}; outline: none; }}` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:546` | `1, 600` | `QHeaderView::section {{ background-color: {surface_color("chrome", mode)}; color: {t["fg_secondary"]}; border: none; border-bottom: 1px solid {t["border"]}; padding: {LAYOUT["table_cell_pad_v"]}px {LAYOUT["table_cell_pad_h"]}px; min-height: {LAYOUT["table_header_height"]}px; font-weight: 600; font-size: {SIZE_BODY_S}px; }}` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:547` | `1, 8, 6, 10` | `QToolTip {{ background-color: {surface_color("elevated", mode)}; color: {t["fg_primary"]}; border: 1px solid {t["border_strong"]}; border-radius: 8px; padding: 6px 10px; font-size: {SIZE_CAPTION}px; }}` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:551` | `1` | `#courseBar, #taskBar {{ background-color: {surface_color("chrome", mode)}; border-bottom: 1px solid {t["divider"]}; }}  /* static chrome shares the footer surface */` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:552` | `1` | `#courseFooter, #taskFooter {{ background-color: {surface_color("chrome", mode)}; border-top: 1px solid {t["divider"]}; }}` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:554` | `1` | `#aiHeader {{ background-color: {t["sidebar_bg"]}; border-bottom: 1px solid {t["border"]}; }}` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:555` | `1` | `#aiInputContainer {{ background-color: {t["sidebar_bg"]}; border-top: 1px solid {t["border"]}; }}` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:558` | `1` | `#taskTable::item {{ padding: {LAYOUT["table_cell_pad_v"]}px {LAYOUT["table_cell_pad_h"]}px; min-height: {LAYOUT["table_row_height"]}px; border-bottom: 1px solid {t["divider"]}; }}` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:571` | `8, 8, 12, 500` | `border-radius: 8px; padding: 8px 12px; font-size: {SIZE_BODY_S}px; font-weight: 500;` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:585` | `8, 8, 12, 500` | `border-radius: 8px; padding: 8px 12px; font-size: {SIZE_BODY_S}px; font-weight: 500;` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:599` | `1, 8` | `border: 1px solid {c['border_strong']}; border-radius: 8px;` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:600` | `8, 12` | `padding: 8px 12px; font-size: {SIZE_BODY_S}px;` | 设计值 | 复用令牌 | 圆角 4/8 与常规内边距 4/8/12/16 已有 RADIUS、SPACING 语义刻度；按具体属性读取，维持当前数值。 |
| `src/ui/styles/theme.py:614` | `8, 8, 12` | `border-radius: 8px; padding: 8px 12px; font-size: {SIZE_BODY_S}px;` | 设计值 | 复用令牌 | 圆角 4/8 与常规内边距 4/8/12/16 已有 RADIUS、SPACING 语义刻度；按具体属性读取，维持当前数值。 |
| `src/ui/styles/theme.py:634` | `0, 10` | `padding: 0 10px; font-size: {SIZE_BODY_S}px;` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:646` | `0, 10` | `border: none; padding: 0 10px; font-size: {SIZE_BODY_S}px;` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:659` | `0, 10` | `padding: 0 10px; font-size: {SIZE_BODY_S}px;` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:662` | `22` | `QComboBox::drop-down {{ border: none; width: 22px; }}` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:666` | `1` | `border: 1px solid {c['border_strong']};` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:678` | `1` | `border: 1px solid {c['border_strong']};` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:679` | `8` | `border-radius: 8px;` | 设计值 | 复用令牌 | 圆角 4/8 与常规内边距 4/8/12/16 已有 RADIUS、SPACING 语义刻度；按具体属性读取，维持当前数值。 |
| `src/ui/styles/theme.py:680` | `4` | `padding: 4px;` | 设计值 | 复用令牌 | 圆角 4/8 与常规内边距 4/8/12/16 已有 RADIUS、SPACING 语义刻度；按具体属性读取，维持当前数值。 |
| `src/ui/styles/theme.py:683` | `8, 12` | `padding: 8px 12px;` | 设计值 | 复用令牌 | 圆角 4/8 与常规内边距 4/8/12/16 已有 RADIUS、SPACING 语义刻度；按具体属性读取，维持当前数值。 |
| `src/ui/styles/theme.py:684` | `4` | `border-radius: 4px;` | 设计值 | 复用令牌 | 圆角 4/8 与常规内边距 4/8/12/16 已有 RADIUS、SPACING 语义刻度；按具体属性读取，维持当前数值。 |
| `src/ui/styles/theme.py:694` | `1` | `height: 1px;` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:696` | `4, 8` | `margin: 4px 8px;` | 设计值 | 复用令牌 | 圆角 4/8 与常规内边距 4/8/12/16 已有 RADIUS、SPACING 语义刻度；按具体属性读取，维持当前数值。 |
| `src/ui/styles/theme.py:715` | `1` | `border: 1px solid {c['border']};` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:716` | `8` | `border-radius: 8px;` | 设计值 | 复用令牌 | 圆角 4/8 与常规内边距 4/8/12/16 已有 RADIUS、SPACING 语义刻度；按具体属性读取，维持当前数值。 |
| `src/ui/styles/theme.py:721` | `8, 12` | `padding: 8px 12px;` | 设计值 | 复用令牌 | 圆角 4/8 与常规内边距 4/8/12/16 已有 RADIUS、SPACING 语义刻度；按具体属性读取，维持当前数值。 |
| `src/ui/styles/theme.py:722` | `4` | `border-radius: 4px;` | 设计值 | 复用令牌 | 圆角 4/8 与常规内边距 4/8/12/16 已有 RADIUS、SPACING 语义刻度；按具体属性读取，维持当前数值。 |
| `src/ui/styles/theme.py:736` | `600` | `border-radius: {RADIUS['radius_pill']}px; font-size: {SIZE_FAB}px; font-weight: 600;` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:747` | `8` | `QCheckBox {{ spacing: 8px; font-size: {SIZE_BODY_S}px; color: {c['fg_primary']}; }}` | 设计值 | 待定（删除候选） | toggle_switch_qss/card_qss 在 src、scripts、plugins 的静态文本检索只有定义，未见调用；先核动态 getattr/外部引用，再决定删除整个遗留工厂。未验证运行时可达性，不先给未用旧规格造令牌。 |
| `src/ui/styles/theme.py:749` | `40, 22` | `width: 40px; height: 22px;` | 设计值 | 待定（删除候选） | toggle_switch_qss/card_qss 在 src、scripts、plugins 的静态文本检索只有定义，未见调用；先核动态 getattr/外部引用，再决定删除整个遗留工厂。未验证运行时可达性，不先给未用旧规格造令牌。 |
| `src/ui/styles/theme.py:750` | `11` | `border-radius: 11px;` | 设计值 | 待定（删除候选） | toggle_switch_qss/card_qss 在 src、scripts、plugins 的静态文本检索只有定义，未见调用；先核动态 getattr/外部引用，再决定删除整个遗留工厂。未验证运行时可达性，不先给未用旧规格造令牌。 |
| `src/ui/styles/theme.py:758` | `18, 18` | `width: 18px; height: 18px;` | 设计值 | 待定（删除候选） | toggle_switch_qss/card_qss 在 src、scripts、plugins 的静态文本检索只有定义，未见调用；先核动态 getattr/外部引用，再决定删除整个遗留工厂。未验证运行时可达性，不先给未用旧规格造令牌。 |
| `src/ui/styles/theme.py:759` | `9` | `border-radius: 9px;` | 设计值 | 待定（删除候选） | toggle_switch_qss/card_qss 在 src、scripts、plugins 的静态文本检索只有定义，未见调用；先核动态 getattr/外部引用，再决定删除整个遗留工厂。未验证运行时可达性，不先给未用旧规格造令牌。 |
| `src/ui/styles/theme.py:761` | `2` | `margin: 2px;` | 设计值 | 待定（删除候选） | toggle_switch_qss/card_qss 在 src、scripts、plugins 的静态文本检索只有定义，未见调用；先核动态 getattr/外部引用，再决定删除整个遗留工厂。未验证运行时可达性，不先给未用旧规格造令牌。 |
| `src/ui/styles/theme.py:764` | `20` | `margin-left: 20px;` | 设计值 | 待定（删除候选） | toggle_switch_qss/card_qss 在 src、scripts、plugins 的静态文本检索只有定义，未见调用；先核动态 getattr/外部引用，再决定删除整个遗留工厂。未验证运行时可达性，不先给未用旧规格造令牌。 |
| `src/ui/styles/theme.py:774` | `8` | `border-radius: 8px;` | 设计值 | 待定（删除候选） | toggle_switch_qss/card_qss 在 src、scripts、plugins 的静态文本检索只有定义，未见调用；先核动态 getattr/外部引用，再决定删除整个遗留工厂。未验证运行时可达性，不先给未用旧规格造令牌。 |
| `src/ui/styles/theme.py:782` | `500` | `font-weight: 500;` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:783` | `2, 10` | `padding: 2px 10px;` | 设计值 | 新增令牌（含复用刻度） | 含 1px/2px 描边、脱网格间距、独立控件几何或未定义文字角色；需先补有语义的 controls/layout/text_roles 键，已有圆角/间距仍复用，不能拿等值字号/间距假扮控件规格。 |
| `src/ui/styles/theme.py:784` | `4` | `border-radius: 4px;` | 设计值 | 复用令牌 | 圆角 4/8 与常规内边距 4/8/12/16 已有 RADIUS、SPACING 语义刻度；按具体属性读取，维持当前数值。 |

### `src/ui/styles/cards.py`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/ui/styles/cards.py:103` | `2, 2` | `radius = min(RADIUS[spec["radius"]], rect.height() / 2, rect.width() / 2)` | 局部字面量 | 保留 | 宽高除以 2 是圆半径几何上界，不抽成半径令牌；原始尺寸已来自 RADIUS。 |
| `src/ui/styles/cards.py:124` | `1` | `pen.setWidth(1)` | 设计值 | 新增令牌 | QPen 的 1 是描边宽度；现有颜色 border 不包含宽度，新增描边规格后 QSS/自绘统一读取。 |

### `src/ui/styles/color.py`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/ui/styles/color.py:16` | `9` | `if len(css) == 9:` | 局部字面量 | 保留 | 9 为含 # 的 CSS 八位色长度；3 为 RGB 分量数/alpha 位置；255 是通道编码上限；0..1 钳位与 .3f 是色值序列化精度。均为格式/算法常数，不是配色值或业务阈值。 |
| `src/ui/styles/color.py:27` | `3` | `r, g, b = (int(float(p)) for p in parts[:3])` | 局部字面量 | 保留 | 9 为含 # 的 CSS 八位色长度；3 为 RGB 分量数/alpha 位置；255 是通道编码上限；0..1 钳位与 .3f 是色值序列化精度。均为格式/算法常数，不是配色值或业务阈值。 |
| `src/ui/styles/color.py:28` | `3, 3, 1.0` | `a = float(parts[3]) if len(parts) > 3 else 1.0` | 局部字面量 | 保留 | 9 为含 # 的 CSS 八位色长度；3 为 RGB 分量数/alpha 位置；255 是通道编码上限；0..1 钳位与 .3f 是色值序列化精度。均为格式/算法常数，不是配色值或业务阈值。 |
| `src/ui/styles/color.py:31` | `255` | `return QColor(r, g, b, int(a * 255))` | 局部字面量 | 保留 | 9 为含 # 的 CSS 八位色长度；3 为 RGB 分量数/alpha 位置；255 是通道编码上限；0..1 钳位与 .3f 是色值序列化精度。均为格式/算法常数，不是配色值或业务阈值。 |
| `src/ui/styles/color.py:58` | `0.0, 1.0, 3` | `f"{max(0.0, min(1.0, alpha)):.3f})")` | 局部字面量 | 保留 | 9 为含 # 的 CSS 八位色长度；3 为 RGB 分量数/alpha 位置；255 是通道编码上限；0..1 钳位与 .3f 是色值序列化精度。均为格式/算法常数，不是配色值或业务阈值。 |

### `src/ui/main_window.py`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/ui/main_window.py:45` | `0, 5` | `sep.setStyleSheet(f"color: {c['border_strong']}; margin: 0 5px;")` | 设计值 | 新增令牌（含复用刻度） | 状态栏 3/5px、关于页 28px、初始窗口 1210×792、描边 1px、700 字重及 caption 强调角色缺少独立语义；最小窗口尺寸令牌不能替代初始尺寸。 |
| `src/ui/main_window.py:75` | `600` | `f"color: {c['red']}; font-size: {SIZE_CAPTION}px; font-weight: 600;"` | 设计值 | 新增令牌（含复用刻度） | 状态栏 3/5px、关于页 28px、初始窗口 1210×792、描边 1px、700 字重及 caption 强调角色缺少独立语义；最小窗口尺寸令牌不能替代初始尺寸。 |
| `src/ui/main_window.py:76` | `0, 3` | `f"padding: 0 3px;")` | 设计值 | 新增令牌（含复用刻度） | 状态栏 3/5px、关于页 28px、初始窗口 1210×792、描边 1px、700 字重及 caption 强调角色缺少独立语义；最小窗口尺寸令牌不能替代初始尺寸。 |
| `src/ui/main_window.py:91` | `600` | `f"color: {c['orange']}; font-size: {SIZE_CAPTION}px; font-weight: 600;"` | 设计值 | 新增令牌（含复用刻度） | 状态栏 3/5px、关于页 28px、初始窗口 1210×792、描边 1px、700 字重及 caption 强调角色缺少独立语义；最小窗口尺寸令牌不能替代初始尺寸。 |
| `src/ui/main_window.py:92` | `0, 3` | `f" padding: 0 3px;")` | 设计值 | 新增令牌（含复用刻度） | 状态栏 3/5px、关于页 28px、初始窗口 1210×792、描边 1px、700 字重及 caption 强调角色缺少独立语义；最小窗口尺寸令牌不能替代初始尺寸。 |
| `src/ui/main_window.py:124` | `1210, 792` | `self.resize(1210, 792)` | 设计值 | 新增令牌（含复用刻度） | 状态栏 3/5px、关于页 28px、初始窗口 1210×792、描边 1px、700 字重及 caption 强调角色缺少独立语义；最小窗口尺寸令牌不能替代初始尺寸。 |
| `src/ui/main_window.py:148` | `30_000` | `self._status_timer.start(30_000)` | 业务阈值 | 抽模块常量 | 状态栏刷新周期 30000ms，建议 STATUS_REFRESH_INTERVAL_MS，归主窗口；目前无用户调整需求，不新增设置界面。 |
| `src/ui/main_window.py:246` | `1` | `border: 1px solid {c['border']};` | 设计值 | 新增令牌（含复用刻度） | 状态栏 3/5px、关于页 28px、初始窗口 1210×792、描边 1px、700 字重及 caption 强调角色缺少独立语义；最小窗口尺寸令牌不能替代初始尺寸。 |
| `src/ui/main_window.py:251` | `32, 28, 32, 24` | `layout.setContentsMargins(32, 28, 32, 24)` | 设计值 | 新增令牌（含复用刻度） | 状态栏 3/5px、关于页 28px、初始窗口 1210×792、描边 1px、700 字重及 caption 强调角色缺少独立语义；最小窗口尺寸令牌不能替代初始尺寸。 |
| `src/ui/main_window.py:252` | `8` | `layout.setSpacing(8)` | 设计值 | 复用令牌 | 布局间距 8/12 与状态栏 padding 4/16 对应 SPACING 现有刻度。 |
| `src/ui/main_window.py:256` | `700` | `f"font-size: {SIZE_SUBTITLE}px; font-weight: 700; color: {c['fg_primary']};")` | 设计值 | 新增令牌（含复用刻度） | 状态栏 3/5px、关于页 28px、初始窗口 1210×792、描边 1px、700 字重及 caption 强调角色缺少独立语义；最小窗口尺寸令牌不能替代初始尺寸。 |
| `src/ui/main_window.py:264` | `12` | `layout.addSpacing(12)` | 设计值 | 复用令牌 | 布局间距 8/12 与状态栏 padding 4/16 对应 SPACING 现有刻度。 |
| `src/ui/main_window.py:291` | `1` | `border-top: 1px solid {c['border']};` | 设计值 | 新增令牌（含复用刻度） | 状态栏 3/5px、关于页 28px、初始窗口 1210×792、描边 1px、700 字重及 caption 强调角色缺少独立语义；最小窗口尺寸令牌不能替代初始尺寸。 |
| `src/ui/main_window.py:292` | `4, 16` | `padding: 4px 16px;` | 设计值 | 复用令牌 | 布局间距 8/12 与状态栏 padding 4/16 对应 SPACING 现有刻度。 |
| `src/ui/main_window.py:347` | `600` | `+ (" font-weight: 600;" if alert else ""))` | 设计值 | 新增令牌（含复用刻度） | 状态栏 3/5px、关于页 28px、初始窗口 1210×792、描边 1px、700 字重及 caption 强调角色缺少独立语义；最小窗口尺寸令牌不能替代初始尺寸。 |
| `src/ui/main_window.py:424` | `2` | `threshold = (tomorrow + timedelta(days=2)).isoformat()` | 业务阈值 | 抽模块常量 | 明日预览的紧急截止窗口为明日再加 2 天，且比较为严格小于；命名必须注明基准日与排除端点，保留日期语义。 |
| `src/ui/main_window.py:440` | `08:30` | `first_start = "08:30"          # 坏数据不崩，按最早一节处理` | 业务阈值 | 抽所属共享常量 | 08:30 同时用于坏课表兜底与早课判定；先区分 DEFAULT_FIRST_COURSE_TIME 与 EARLY_COURSE_CUTOFF，是否共用须由规则决定，不能仅因等值合并。 |
| `src/ui/main_window.py:441` | `08:30` | `is_early = first_start <= "08:30"` | 业务阈值 | 抽所属共享常量 | 08:30 同时用于坏课表兜底与早课判定；先区分 DEFAULT_FIRST_COURSE_TIME 与 EARLY_COURSE_CUTOFF，是否共用须由规则决定，不能仅因等值合并。 |
| `src/ui/main_window.py:444` | `30` | `wake_dt = dt.combine(schedule_date(), start_t) - timedelta(minutes=30)` | 业务阈值 | 抽模块常量 | 起床准备提前 30 分钟属于预览规则；不与点名提前提醒的 30 分钟按数值相同合并。 |
| `src/ui/main_window.py:468` | `0` | `count_to(self._expense_label, total, fmt="¥{:.0f}")` | 局部字面量 | 保留 | 金额 .0f 是状态栏显示精度，未发现业务计算在此舍入；保留当前展示，不与金额输入限额混为阈值。 |
| `src/ui/main_window.py:481` | `0, 3` | `self._habit_count_label.setStyleSheet(f"color: {c3['green'] if done == total else c3['fg_secondary']}; font-size: {SIZE_CAPTION}px; padding: 0 3px;")` | 设计值 | 新增令牌（含复用刻度） | 状态栏 3/5px、关于页 28px、初始窗口 1210×792、描边 1px、700 字重及 caption 强调角色缺少独立语义；最小窗口尺寸令牌不能替代初始尺寸。 |
| `src/ui/main_window.py:484` | `0, 3` | `self._habit_count_label.setStyleSheet(f"color: {c3['fg_hint']}; font-size: {SIZE_CAPTION}px; padding: 0 3px;")` | 设计值 | 新增令牌（含复用刻度） | 状态栏 3/5px、关于页 28px、初始窗口 1210×792、描边 1px、700 字重及 caption 强调角色缺少独立语义；最小窗口尺寸令牌不能替代初始尺寸。 |
| `src/ui/main_window.py:489` | `5` | `upcoming = self._data_manager.exams.get_upcoming(5)` | 业务阈值 | 抽模块常量 | src/models/exam.py:61 的形参为 limit：5 是状态栏查询的最多考试条数，不是未来 5 天；建议 STATUS_EXAM_QUERY_LIMIT，归调用方展示规则。 |
| `src/ui/main_window.py:499` | `999` | `delta = 999` | 局部字面量 | 保留（明确哨兵） | 999 是坏考试日期的远期哨兵，不是 999 天查询配额；宜命名或显式无日期分支，保持非紧迫行为并补坏数据测试。 |
| `src/ui/main_window.py:500` | `7` | `if delta <= 7:` | 业务阈值 | 抽所属共享常量 | 7/15 天考试紧迫度分档与 exam_panel 的两组分支同义，提到考试规则所属模块作为唯一真值；不要进视觉令牌。 |
| `src/ui/main_window.py:502` | `15` | `elif delta <= 15:` | 业务阈值 | 抽所属共享常量 | 7/15 天考试紧迫度分档与 exam_panel 的两组分支同义，提到考试规则所属模块作为唯一真值；不要进视觉令牌。 |
| `src/ui/main_window.py:508` | `600, 0, 3` | `f"color: {color}; font-size: {SIZE_CAPTION}px; font-weight: 600; padding: 0 3px;")` | 设计值 | 新增令牌（含复用刻度） | 状态栏 3/5px、关于页 28px、初始窗口 1210×792、描边 1px、700 字重及 caption 强调角色缺少独立语义；最小窗口尺寸令牌不能替代初始尺寸。 |
| `src/ui/main_window.py:522` | `600` | `f"color: {c['red']}; font-size: {SIZE_CAPTION}px; font-weight: 600;"` | 设计值 | 新增令牌（含复用刻度） | 状态栏 3/5px、关于页 28px、初始窗口 1210×792、描边 1px、700 字重及 caption 强调角色缺少独立语义；最小窗口尺寸令牌不能替代初始尺寸。 |
| `src/ui/main_window.py:523` | `0, 3` | `f"padding: 0 3px;")` | 设计值 | 新增令牌（含复用刻度） | 状态栏 3/5px、关于页 28px、初始窗口 1210×792、描边 1px、700 字重及 caption 强调角色缺少独立语义；最小窗口尺寸令牌不能替代初始尺寸。 |
| `src/ui/main_window.py:529` | `0, 3` | `f"padding: 0 3px;")` | 设计值 | 新增令牌（含复用刻度） | 状态栏 3/5px、关于页 28px、初始窗口 1210×792、描边 1px、700 字重及 caption 强调角色缺少独立语义；最小窗口尺寸令牌不能替代初始尺寸。 |

### `src/ui/panels/course_panel.py`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/ui/panels/course_panel.py:50` | `16, 8, 16, 8` | `bar_layout.setContentsMargins(16, 8, 16, 8)` | 设计值 | 复用令牌 | 工具栏/页脚 16/8/4/12 间距与 8px 圆角已有 SPACING、RADIUS 对应刻度；构造与 refresh_theme 必须同批委托同一工厂。 |
| `src/ui/panels/course_panel.py:54` | `600` | `self._week_label.setStyleSheet("font-weight: 600; border: none;")` | 设计值 | 新增令牌（含复用刻度） | 周次标签在53行指定 SIZE_BODY_S=13，600 分散在构造/刷新；需13px/600的周次/辅助强调角色。现有 bodyStrong 是14px/600、bodySmall 是13px/400，均不能原样替代。 |
| `src/ui/panels/course_panel.py:60` | `8, 4, 12` | `border-radius: 8px; padding: 4px 12px; font-size: {SIZE_BODY_S}px; }}` | 设计值 | 复用令牌 | 工具栏/页脚 16/8/4/12 间距与 8px 圆角已有 SPACING、RADIUS 对应刻度；构造与 refresh_theme 必须同批委托同一工厂。 |
| `src/ui/panels/course_panel.py:70` | `8, 4, 12` | `border-radius: 8px; padding: 4px 12px; font-size: {SIZE_BODY_S}px; }}` | 设计值 | 复用令牌 | 工具栏/页脚 16/8/4/12 间距与 8px 圆角已有 SPACING、RADIUS 对应刻度；构造与 refresh_theme 必须同批委托同一工厂。 |
| `src/ui/panels/course_panel.py:85` | `8, 4, 12` | `border-radius: 8px; padding: 4px 12px; font-size: {SIZE_BODY_S}px; }}` | 设计值 | 复用令牌 | 工具栏/页脚 16/8/4/12 间距与 8px 圆角已有 SPACING、RADIUS 对应刻度；构造与 refresh_theme 必须同批委托同一工厂。 |
| `src/ui/panels/course_panel.py:104` | `16, 4, 16, 4` | `fl.setContentsMargins(16, 4, 16, 4)` | 设计值 | 复用令牌 | 工具栏/页脚 16/8/4/12 间距与 8px 圆角已有 SPACING、RADIUS 对应刻度；构造与 refresh_theme 必须同批委托同一工厂。 |
| `src/ui/panels/course_panel.py:146` | `600` | `f"font-weight: 600; border: none; color: {get_colors()['fg_primary']};")` | 设计值 | 新增令牌（含复用刻度） | 周次标签在53行指定 SIZE_BODY_S=13，600 分散在构造/刷新；需13px/600的周次/辅助强调角色。现有 bodyStrong 是14px/600、bodySmall 是13px/400，均不能原样替代。 |
| `src/ui/panels/course_panel.py:149` | `1, 8` | `for day in range(1, 8):` | 局部字面量 | 保留 | 7/8 是 ISO 一周长度与 range 排他端点；周次换算/标记遍历是日历结构，不能配置成任意天数。 |
| `src/ui/panels/course_panel.py:165` | `1, 7` | `return start + timedelta(days=(week - 1) * 7)` | 局部字面量 | 保留 | 7/8 是 ISO 一周长度与 range 排他端点；周次换算/标记遍历是日历结构，不能配置成任意天数。 |
| `src/ui/panels/course_panel.py:169` | `7` | `return monday + timedelta(days=self._current_week_offset * 7)` | 局部字面量 | 保留 | 7/8 是 ISO 一周长度与 range 排他端点；周次换算/标记遍历是日历结构，不能配置成任意天数。 |
| `src/ui/panels/course_panel.py:177` | `0, 7` | `if 0 <= (day - monday).days < 7:` | 局部字面量 | 保留 | 7/8 是 ISO 一周长度与 range 排他端点；周次换算/标记遍历是日历结构，不能配置成任意天数。 |
| `src/ui/panels/course_panel.py:197` | `7` | `for offset in range(7):` | 局部字面量 | 保留 | 7/8 是 ISO 一周长度与 range 排他端点；周次换算/标记遍历是日历结构，不能配置成任意天数。 |
| `src/ui/panels/course_panel.py:285` | `8, 4, 12` | `border-radius: 8px; padding: 4px 12px; font-size: {SIZE_BODY_S}px; }}` | 设计值 | 复用令牌 | 工具栏/页脚 16/8/4/12 间距与 8px 圆角已有 SPACING、RADIUS 对应刻度；构造与 refresh_theme 必须同批委托同一工厂。 |
| `src/ui/panels/course_panel.py:296` | `600` | `self._week_label.setStyleSheet("font-weight: 600; border: none; color: {};".format(c['fg_primary']))` | 设计值 | 新增令牌（含复用刻度） | 周次标签在53行指定 SIZE_BODY_S=13，600 分散在构造/刷新；需13px/600的周次/辅助强调角色。现有 bodyStrong 是14px/600、bodySmall 是13px/400，均不能原样替代。 |

### `src/ui/panels/exam_panel.py`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/ui/panels/exam_panel.py:47` | `2, 0` | `return 2, 0` | 局部字面量 | 保留 | 排序的 2 是无日期分组优先级，999 是日期解析失败哨兵，直径 //2 是半径几何；三者不进入设计值/业务配置。 |
| `src/ui/panels/exam_panel.py:58` | `999` | `return 999` | 局部字面量 | 保留 | 排序的 2 是无日期分组优先级，999 是日期解析失败哨兵，直径 //2 是半径几何；三者不进入设计值/业务配置。 |
| `src/ui/panels/exam_panel.py:134` | `16, 12, 16, 12` | `layout.setContentsMargins(16, 12, 16, 12)` | 设计值 | 复用令牌 | 卡片/工具栏/弹窗已有 SPACING 刻度与 RADIUS.radius_md；维持布局并引用令牌。 |
| `src/ui/panels/exam_panel.py:135` | `12` | `layout.setSpacing(12)` | 设计值 | 复用令牌 | 卡片/工具栏/弹窗已有 SPACING 刻度与 RADIUS.radius_md；维持布局并引用令牌。 |
| `src/ui/panels/exam_panel.py:143` | `4` | `info.setSpacing(4)` | 设计值 | 复用令牌 | 卡片/工具栏/弹窗已有 SPACING 刻度与 RADIUS.radius_md；维持布局并引用令牌。 |
| `src/ui/panels/exam_panel.py:146` | `0, 600` | `self._name_lbl.setStyleSheet(f"color: {c['fg_primary'] if days_left >= 0 else c['fg_secondary']}; font-size: {SIZE_BODY_M}px; font-weight: 600; border: none; background: transparent;")` | 设计值 | 新增令牌（含复用刻度） | 600/700 徽章及15px卡名角色、14/6/10 间距、6px 圆角、1px 描边缺少完整语义键；新增或复核角色，不改倒计时分档。 |
| `src/ui/panels/exam_panel.py:171` | `600` | `f" font-size: {SIZE_BODY_M}px; font-weight: 600;"` | 设计值 | 新增令牌（含复用刻度） | 600/700 徽章及15px卡名角色、14/6/10 间距、6px 圆角、1px 描边缺少完整语义键；新增或复核角色，不改倒计时分档。 |
| `src/ui/panels/exam_panel.py:196` | `7` | `if days_left <= 7:` | 业务阈值 | 抽所属共享常量 | 考试卡底色与圆徽章两套 7/15 天条件同主窗口；共享考试紧迫度规则，颜色仍走 colors 令牌。 |
| `src/ui/panels/exam_panel.py:198` | `15` | `if days_left <= 15:` | 业务阈值 | 抽所属共享常量 | 考试卡底色与圆徽章两套 7/15 天条件同主窗口；共享考试紧迫度规则，颜色仍走 colors 令牌。 |
| `src/ui/panels/exam_panel.py:227` | `600` | `fg, bg, weight = c["fg_hint"], c["bg_input"], 600` | 设计值 | 新增令牌（含复用刻度） | 600/700 徽章及15px卡名角色、14/6/10 间距、6px 圆角、1px 描边缺少完整语义键；新增或复核角色，不改倒计时分档。 |
| `src/ui/panels/exam_panel.py:228` | `7` | `elif days_left <= 7:` | 业务阈值 | 抽所属共享常量 | 考试卡底色与圆徽章两套 7/15 天条件同主窗口；共享考试紧迫度规则，颜色仍走 colors 令牌。 |
| `src/ui/panels/exam_panel.py:229` | `700` | `fg, bg, weight = c["fg_on_fill"], c["red_fill"], 700` | 设计值 | 新增令牌（含复用刻度） | 600/700 徽章及15px卡名角色、14/6/10 间距、6px 圆角、1px 描边缺少完整语义键；新增或复核角色，不改倒计时分档。 |
| `src/ui/panels/exam_panel.py:230` | `15` | `elif days_left <= 15:` | 业务阈值 | 抽所属共享常量 | 考试卡底色与圆徽章两套 7/15 天条件同主窗口；共享考试紧迫度规则，颜色仍走 colors 令牌。 |
| `src/ui/panels/exam_panel.py:231` | `700` | `fg, bg, weight = c["fg_on_fill"], c["orange_fill"], 700` | 设计值 | 新增令牌（含复用刻度） | 600/700 徽章及15px卡名角色、14/6/10 间距、6px 圆角、1px 描边缺少完整语义键；新增或复核角色，不改倒计时分档。 |
| `src/ui/panels/exam_panel.py:233` | `600` | `fg, bg, weight = c["fg_secondary"], c["bg_input"], 600` | 设计值 | 新增令牌（含复用刻度） | 600/700 徽章及15px卡名角色、14/6/10 间距、6px 圆角、1px 描边缺少完整语义键；新增或复核角色，不改倒计时分档。 |
| `src/ui/panels/exam_panel.py:235` | `2` | `f" background: {bg}; border-radius: {CIRCLE_BADGE // 2}px;")` | 局部字面量 | 保留 | 排序的 2 是无日期分组优先级，999 是日期解析失败哨兵，直径 //2 是半径几何；三者不进入设计值/业务配置。 |
| `src/ui/panels/exam_panel.py:274` | `16, 8, 16, 8` | `bl.setContentsMargins(16, 8, 16, 8)` | 设计值 | 复用令牌 | 卡片/工具栏/弹窗已有 SPACING 刻度与 RADIUS.radius_md；维持布局并引用令牌。 |
| `src/ui/panels/exam_panel.py:275` | `8` | `bl.setSpacing(8)` | 设计值 | 复用令牌 | 卡片/工具栏/弹窗已有 SPACING 刻度与 RADIUS.radius_md；维持布局并引用令牌。 |
| `src/ui/panels/exam_panel.py:279` | `600` | `title.setStyleSheet(f"color: {c['fg_primary']}; font-weight: 600; border: none;")` | 设计值 | 复用令牌 | 前一行已 font(pageTitle)，600 正是 text_roles.pageTitle.weight；移除内联重复覆盖或从同角色读取，不新增标题角色。 |
| `src/ui/panels/exam_panel.py:286` | `8, 4, 14, 600` | `border-radius: 8px; padding: 4px 14px; font-size: {SIZE_BODY_S}px; font-weight: 600; }}` | 设计值 | 新增令牌（含复用刻度） | 600/700 徽章及15px卡名角色、14/6/10 间距、6px 圆角、1px 描边缺少完整语义键；新增或复核角色，不改倒计时分档。 |
| `src/ui/panels/exam_panel.py:295` | `8, 4, 12` | `border-radius: 8px; padding: 4px 12px; font-size: {SIZE_BODY_S}px; }}` | 设计值 | 复用令牌 | 卡片/工具栏/弹窗已有 SPACING 刻度与 RADIUS.radius_md；维持布局并引用令牌。 |
| `src/ui/panels/exam_panel.py:309` | `16, 8, 16, 16` | `self._card_layout.setContentsMargins(16, 8, 16, 16)` | 设计值 | 复用令牌 | 卡片/工具栏/弹窗已有 SPACING 刻度与 RADIUS.radius_md；维持布局并引用令牌。 |
| `src/ui/panels/exam_panel.py:310` | `8` | `self._card_layout.setSpacing(8)` | 设计值 | 复用令牌 | 卡片/工具栏/弹窗已有 SPACING 刻度与 RADIUS.radius_md；维持布局并引用令牌。 |
| `src/ui/panels/exam_panel.py:392` | `1, 6, 10` | `border: 1px solid {c['border']}; padding: 6px 10px; font-size: {SIZE_BODY_S}px;` | 设计值 | 新增令牌（含复用刻度） | 600/700 徽章及15px卡名角色、14/6/10 间距、6px 圆角、1px 描边缺少完整语义键；新增或复核角色，不改倒计时分档。 |
| `src/ui/panels/exam_panel.py:393` | `6` | `border-radius: 6px;` | 设计值 | 新增令牌（含复用刻度） | 600/700 徽章及15px卡名角色、14/6/10 间距、6px 圆角、1px 描边缺少完整语义键；新增或复核角色，不改倒计时分档。 |
| `src/ui/panels/exam_panel.py:398` | `12` | `outer.setSpacing(12)` | 设计值 | 复用令牌 | 卡片/工具栏/弹窗已有 SPACING 刻度与 RADIUS.radius_md；维持布局并引用令牌。 |
| `src/ui/panels/exam_panel.py:399` | `24, 20, 24, 16` | `outer.setContentsMargins(24, 20, 24, 16)` | 设计值 | 复用令牌 | 卡片/工具栏/弹窗已有 SPACING 刻度与 RADIUS.radius_md；维持布局并引用令牌。 |

### `src/ui/panels/expense_cards.py`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/ui/panels/expense_cards.py:22` | `16, 8, 16, 8` | `lay.setContentsMargins(16, 8, 16, 8)` | 设计值 | 复用令牌 | 汇总/预测卡 16×8 内边距有现成 SPACING 刻度。 |
| `src/ui/panels/expense_cards.py:28` | `0` | `amount = QLabel("¥0")` | 局部字面量 | 保留 | ¥0 是初始化占位；.2f 是金额文本精度，不是金额计算阈值或上限。 |
| `src/ui/panels/expense_cards.py:31` | `600` | `" font-weight: 600; border: none;")` | 设计值 | 复用令牌 | 前一行金额为 SIZE_BODY=14，600 可使用 bodyStrong 角色；无需新增同值正文强调角色。 |
| `src/ui/panels/expense_cards.py:44` | `16, 8, 16, 8` | `lay.setContentsMargins(16, 8, 16, 8)` | 设计值 | 复用令牌 | 汇总/预测卡 16×8 内边距有现成 SPACING 刻度。 |
| `src/ui/panels/expense_cards.py:51` | `0` | `self._projected = QLabel("¥0")` | 局部字面量 | 保留 | ¥0 是初始化占位；.2f 是金额文本精度，不是金额计算阈值或上限。 |
| `src/ui/panels/expense_cards.py:75` | `600` | `" font-weight: 600; border: none;")` | 设计值 | 新增令牌（含复用刻度） | 预计金额为 SIZE_SUBTITLE=20/600；pageTitle 虽然等值，但金额与页面标题不是同一用途，需独立金额角色或经语义决策复用。 |
| `src/ui/panels/expense_cards.py:83` | `2` | `self._projected.setText(f"¥{result['projected']:.2f}")` | 局部字面量 | 保留 | ¥0 是初始化占位；.2f 是金额文本精度，不是金额计算阈值或上限。 |
| `src/ui/panels/expense_cards.py:85` | `2` | `income=f"{result['income']:.2f}",` | 局部字面量 | 保留 | ¥0 是初始化占位；.2f 是金额文本精度，不是金额计算阈值或上限。 |
| `src/ui/panels/expense_cards.py:86` | `2` | `left=f"{result['left']:.2f}"))` | 局部字面量 | 保留 | ¥0 是初始化占位；.2f 是金额文本精度，不是金额计算阈值或上限。 |

### `src/ui/panels/expense_inputs.py`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/ui/panels/expense_inputs.py:27` | `16, 4, 16, 4` | `layout.setContentsMargins(16, 4, 16, 4)` | 设计值 | 复用令牌 | 输入行 16/4 边距和 8 间距已有 SPACING 刻度。 |
| `src/ui/panels/expense_inputs.py:28` | `8` | `layout.setSpacing(8)` | 设计值 | 复用令牌 | 输入行 16/4 边距和 8 间距已有 SPACING 刻度。 |
| `src/ui/panels/expense_inputs.py:54` | `56` | `size_small_button(button, 56)` | 设计值 | 新增令牌（含复用刻度） | 56/70 是对统一小按钮宽 72 的局部覆盖，5px 垂直 padding 与 1px 描边未令牌化；先决定是否保留尺寸变体，再新增语义键，不能擅改为 72。 |
| `src/ui/panels/expense_inputs.py:58` | `5, 12, 600` | `border-radius: {RADIUS['radius_md']}px; padding: 5px 12px; font-weight: 600;` | 设计值 | 新增令牌（含复用刻度） | 56/70 是对统一小按钮宽 72 的局部覆盖，5px 垂直 padding 与 1px 描边未令牌化；先决定是否保留尺寸变体，再新增语义键，不能擅改为 72。 |
| `src/ui/panels/expense_inputs.py:74` | `16, 4, 16, 4` | `layout.setContentsMargins(16, 4, 16, 4)` | 设计值 | 复用令牌 | 输入行 16/4 边距和 8 间距已有 SPACING 刻度。 |
| `src/ui/panels/expense_inputs.py:75` | `8` | `layout.setSpacing(8)` | 设计值 | 复用令牌 | 输入行 16/4 边距和 8 间距已有 SPACING 刻度。 |
| `src/ui/panels/expense_inputs.py:94` | `70` | `size_small_button(button, 70)` | 设计值 | 新增令牌（含复用刻度） | 56/70 是对统一小按钮宽 72 的局部覆盖，5px 垂直 padding 与 1px 描边未令牌化；先决定是否保留尺寸变体，再新增语义键，不能擅改为 72。 |
| `src/ui/panels/expense_inputs.py:98` | `1` | `border: 1px solid {c['border_strong']}; border-radius: {RADIUS['radius_md']}px;` | 设计值 | 新增令牌（含复用刻度） | 56/70 是对统一小按钮宽 72 的局部覆盖，5px 垂直 padding 与 1px 描边未令牌化；先决定是否保留尺寸变体，再新增语义键，不能擅改为 72。 |
| `src/ui/panels/expense_inputs.py:99` | `5, 12` | `padding: 5px 12px; font-size: {SIZE_BODY_S}px; }}` | 设计值 | 新增令牌（含复用刻度） | 56/70 是对统一小按钮宽 72 的局部覆盖，5px 垂直 padding 与 1px 描边未令牌化；先决定是否保留尺寸变体，再新增语义键，不能擅改为 72。 |

### `src/ui/panels/expense_panel.py`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/ui/panels/expense_panel.py:53` | `2` | `f"¥{amount:.2f}", record.get("note", ""))` | 局部字面量 | 保留 | 4 列/列下标是表格结构，.2f 是金额文本格式；列几何另列设计候选，不把列编号令牌化。 |
| `src/ui/panels/expense_panel.py:99` | `16, 8, 16, 8` | `bar_layout.setContentsMargins(16, 8, 16, 8)` | 设计值 | 复用令牌 | 工具栏/页脚/汇总网格及普通按钮的 4/8/12/16 与圆角 8 均有现成刻度。 |
| `src/ui/panels/expense_panel.py:100` | `8` | `bar_layout.setSpacing(8)` | 设计值 | 复用令牌 | 工具栏/页脚/汇总网格及普通按钮的 4/8/12/16 与圆角 8 均有现成刻度。 |
| `src/ui/panels/expense_panel.py:104` | `600` | `title.setStyleSheet("font-weight: 600; border: none;")` | 设计值 | 复用令牌 | 前一行已 font(pageTitle)，重复的 600 应随既有 pageTitle 角色统一读取/移除覆盖，不新增角色。 |
| `src/ui/panels/expense_panel.py:144` | `0, 4` | `self._table = QTableWidget(0, 4)` | 局部字面量 | 保留 | 4 列/列下标是表格结构，.2f 是金额文本格式；列几何另列设计候选，不把列编号令牌化。 |
| `src/ui/panels/expense_panel.py:154` | `2` | `self._table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)` | 局部字面量 | 保留 | 4 列/列下标是表格结构，.2f 是金额文本格式；列几何另列设计候选，不把列编号令牌化。 |
| `src/ui/panels/expense_panel.py:155` | `3` | `self._table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)` | 局部字面量 | 保留 | 4 列/列下标是表格结构，.2f 是金额文本格式；列几何另列设计候选，不把列编号令牌化。 |
| `src/ui/panels/expense_panel.py:156` | `0, 100` | `self._table.setColumnWidth(0, 100)` | 设计值 | 新增令牌（含复用刻度） | 支出表日期/分类/金额列宽 100/80/80 没有语义列宽令牌；描边、5px padding、辅助标签字重另需角色。不要拿同值 input_width 替代列宽。 |
| `src/ui/panels/expense_panel.py:157` | `1, 80` | `self._table.setColumnWidth(1, 80)` | 设计值 | 新增令牌（含复用刻度） | 支出表日期/分类/金额列宽 100/80/80 没有语义列宽令牌；描边、5px padding、辅助标签字重另需角色。不要拿同值 input_width 替代列宽。 |
| `src/ui/panels/expense_panel.py:158` | `2, 80` | `self._table.setColumnWidth(2, 80)` | 设计值 | 新增令牌（含复用刻度） | 支出表日期/分类/金额列宽 100/80/80 没有语义列宽令牌；描边、5px padding、辅助标签字重另需角色。不要拿同值 input_width 替代列宽。 |
| `src/ui/panels/expense_panel.py:173` | `16, 4, 16, 4` | `fl.setContentsMargins(16, 4, 16, 4)` | 设计值 | 复用令牌 | 工具栏/页脚/汇总网格及普通按钮的 4/8/12/16 与圆角 8 均有现成刻度。 |
| `src/ui/panels/expense_panel.py:187` | `8, 4, 12` | `border-radius: 8px; padding: 4px 12px; font-size: {SIZE_BODY_S}px; }}` | 设计值 | 复用令牌 | 工具栏/页脚/汇总网格及普通按钮的 4/8/12/16 与圆角 8 均有现成刻度。 |
| `src/ui/panels/expense_panel.py:204` | `1` | `f" border-top: 1px solid {c['divider']};")` | 设计值 | 新增令牌（含复用刻度） | 支出表日期/分类/金额列宽 100/80/80 没有语义列宽令牌；描边、5px padding、辅助标签字重另需角色。不要拿同值 input_width 替代列宽。 |
| `src/ui/panels/expense_panel.py:211` | `600` | `f" font-weight: 600; background: transparent;")` | 设计值 | 新增令牌（含复用刻度） | 支出表日期/分类/金额列宽 100/80/80 没有语义列宽令牌；描边、5px padding、辅助标签字重另需角色。不要拿同值 input_width 替代列宽。 |
| `src/ui/panels/expense_panel.py:237` | `12` | `grid.setSpacing(12)` | 设计值 | 复用令牌 | 工具栏/页脚/汇总网格及普通按钮的 4/8/12/16 与圆角 8 均有现成刻度。 |
| `src/ui/panels/expense_panel.py:292` | `2` | `self._find_sum_label("month").setText(f"¥{month_total:.2f}")` | 局部字面量 | 保留 | 4 列/列下标是表格结构，.2f 是金额文本格式；列几何另列设计候选，不把列编号令牌化。 |
| `src/ui/panels/expense_panel.py:293` | `2` | `self._find_sum_label("today").setText(f"¥{today_total:.2f}")` | 局部字面量 | 保留 | 4 列/列下标是表格结构，.2f 是金额文本格式；列几何另列设计候选，不把列编号令牌化。 |
| `src/ui/panels/expense_panel.py:294` | `2` | `self._find_sum_label("budget").setText(f"¥{remaining:.2f}")` | 局部字面量 | 保留 | 4 列/列下标是表格结构，.2f 是金额文本格式；列几何另列设计候选，不把列编号令牌化。 |
| `src/ui/panels/expense_panel.py:295` | `2` | `self._find_sum_label("saved").setText(f"¥{today_saved:.2f}")` | 局部字面量 | 保留 | 4 列/列下标是表格结构，.2f 是金额文本格式；列几何另列设计候选，不把列编号令牌化。 |
| `src/ui/panels/expense_panel.py:305` | `2` | `date=date_info, total=f"{total:.2f}"))` | 局部字面量 | 保留 | 4 列/列下标是表格结构，.2f 是金额文本格式；列几何另列设计候选，不把列编号令牌化。 |
| `src/ui/panels/expense_panel.py:426` | `8, 5, 12, 600` | `btn.setStyleSheet(f"QPushButton {{ background-color: {c['accent']}; color: {c['fg_on_fill']}; border: none; border-radius: 8px; padding:5px 12px; font-weight:600; }}")` | 设计值 | 新增令牌（含复用刻度） | 支出表日期/分类/金额列宽 100/80/80 没有语义列宽令牌；描边、5px padding、辅助标签字重另需角色。不要拿同值 input_width 替代列宽。 |

### `src/ui/panels/habit_dialogs.py`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/ui/panels/habit_dialogs.py:45` | `1, 5, 8` | `f" border: 1px solid {c['border']}; padding: 5px 8px; font-size: {SIZE_BODY_S}px; }}"` | 设计值 | 新增令牌（含复用刻度） | 1px 描边、2/3/5/6/10px 间距、16px 下拉箭头槽及局部字重需语义规格；可复用现有刻度的部分继续复用，输入外观最终委托统一工厂。 |
| `src/ui/panels/habit_dialogs.py:46` | `2` | `f" QCheckBox {{ color: {c['fg_primary']}; spacing: 2px; }}")` | 设计值 | 新增令牌（含复用刻度） | 1px 描边、2/3/5/6/10px 间距、16px 下拉箭头槽及局部字重需语义规格；可复用现有刻度的部分继续复用，输入外观最终委托统一工厂。 |
| `src/ui/panels/habit_dialogs.py:51` | `12` | `layout.setSpacing(12)` | 设计值 | 复用令牌 | 弹窗边距、4/8/12 间距、4/8 圆角已有 SPACING/RADIUS；不扩大统一输入工厂的数值分歧。 |
| `src/ui/panels/habit_dialogs.py:52` | `24, 20, 24, 16` | `layout.setContentsMargins(24, 20, 24, 16)` | 设计值 | 复用令牌 | 弹窗边距、4/8/12 间距、4/8 圆角已有 SPACING/RADIUS；不扩大统一输入工厂的数值分歧。 |
| `src/ui/panels/habit_dialogs.py:68` | `0, 1, 2, 0` | `type_map = {"daily": 0, "weekly": 1, "monthly": 2, "interval": 0}` | 局部字面量 | 保留 | monthly 对应控件索引 2，是选项结构映射；0/1 同类边界不单独计候选。 |
| `src/ui/panels/habit_dialogs.py:94` | `15, 30, 45, 60, 90, 120, 180` | `self._duration.addItems(["15", "30", "45", "60", "90", "120", "180"])` | 业务阈值 | 抽所属共享常量 | 习惯时长选项/默认 30min、日频次默认 1/月频次默认 4、附加任务延迟默认 24h/时长 15min、消耗默认 1 与上限 99，需由各自习惯/附加任务/库存规则提供；选择项、显示 fallback、提交 fallback 同步，不为所有 1/4/15 建通用常量。 |
| `src/ui/panels/habit_dialogs.py:95` | `30, 30` | `self._duration.setCurrentText(str(habit.get("duration_minutes", 30) if habit else "30"))` | 业务阈值 | 抽所属共享常量 | 习惯时长选项/默认 30min、日频次默认 1/月频次默认 4、附加任务延迟默认 24h/时长 15min、消耗默认 1 与上限 99，需由各自习惯/附加任务/库存规则提供；选择项、显示 fallback、提交 fallback 同步，不为所有 1/4/15 建通用常量。 |
| `src/ui/panels/habit_dialogs.py:110` | `600` | `sep.setStyleSheet(f"color: {c['section_heading']}; font-weight: 600; font-size: {SIZE_BODY_S}px;")` | 设计值 | 新增令牌（含复用刻度） | 1px 描边、2/3/5/6/10px 间距、16px 下拉箭头槽及局部字重需语义规格；可复用现有刻度的部分继续复用，输入外观最终委托统一工厂。 |
| `src/ui/panels/habit_dialogs.py:116` | `1` | `QListWidget {{ background-color: {c['bg_input']}; border: 1px solid {c['border']}; }}` | 设计值 | 新增令牌（含复用刻度） | 1px 描边、2/3/5/6/10px 间距、16px 下拉箭头槽及局部字重需语义规格；可复用现有刻度的部分继续复用，输入外观最终委托统一工厂。 |
| `src/ui/panels/habit_dialogs.py:117` | `4, 8` | `QListWidget::item {{ padding: 4px 8px; }}` | 设计值 | 复用令牌 | 弹窗边距、4/8/12 间距、4/8 圆角已有 SPACING/RADIUS；不扩大统一输入工厂的数值分歧。 |
| `src/ui/panels/habit_dialogs.py:130` | `4, 4, 10` | `border: none; border-radius: 4px; padding: 4px 10px; font-size: {SIZE_CAPTION}px; }}` | 设计值 | 新增令牌（含复用刻度） | 1px 描边、2/3/5/6/10px 间距、16px 下拉箭头槽及局部字重需语义规格；可复用现有刻度的部分继续复用，输入外观最终委托统一工厂。 |
| `src/ui/panels/habit_dialogs.py:140` | `600` | `sep2.setStyleSheet(f"color: {c['section_heading']}; font-weight: 600; font-size: {SIZE_BODY_S}px;")` | 设计值 | 新增令牌（含复用刻度） | 1px 描边、2/3/5/6/10px 间距、16px 下拉箭头槽及局部字重需语义规格；可复用现有刻度的部分继续复用，输入外观最终委托统一工厂。 |
| `src/ui/panels/habit_dialogs.py:144` | `1, 4, 8` | `self._linked_list.setStyleSheet(f"QListWidget {{ background-color: {c['bg_input']}; border: 1px solid {c['border']}; }} QListWidget::item {{ padding: 4px 8px; }}")` | 设计值 | 新增令牌（含复用刻度） | 1px 描边、2/3/5/6/10px 间距、16px 下拉箭头槽及局部字重需语义规格；可复用现有刻度的部分继续复用，输入外观最终委托统一工厂。 |
| `src/ui/panels/habit_dialogs.py:165` | `4` | `dl.setSpacing(4)` | 设计值 | 复用令牌 | 弹窗边距、4/8/12 间距、4/8 圆角已有 SPACING/RADIUS；不扩大统一输入工厂的数值分歧。 |
| `src/ui/panels/habit_dialogs.py:170` | `1, 2, 3` | `self._times_per_day.addItems(["1", "2", "3"])` | 业务阈值 | 抽所属共享常量 | 习惯时长选项/默认 30min、日频次默认 1/月频次默认 4、附加任务延迟默认 24h/时长 15min、消耗默认 1 与上限 99，需由各自习惯/附加任务/库存规则提供；选择项、显示 fallback、提交 fallback 同步，不为所有 1/4/15 建通用常量。 |
| `src/ui/panels/habit_dialogs.py:172` | `1` | `val = sched.get("times_per_day") or sched.get("value", 1)` | 业务阈值 | 抽所属共享常量 | 习惯时长选项/默认 30min、日频次默认 1/月频次默认 4、附加任务延迟默认 24h/时长 15min、消耗默认 1 与上限 99，需由各自习惯/附加任务/库存规则提供；选择项、显示 fallback、提交 fallback 同步，不为所有 1/4/15 建通用常量。 |
| `src/ui/panels/habit_dialogs.py:184` | `2` | `wl.setSpacing(2)` | 设计值 | 新增令牌（含复用刻度） | 1px 描边、2/3/5/6/10px 间距、16px 下拉箭头槽及局部字重需语义规格；可复用现有刻度的部分继续复用，输入外观最终委托统一工厂。 |
| `src/ui/panels/habit_dialogs.py:206` | `4` | `ml.setSpacing(4)` | 设计值 | 复用令牌 | 弹窗边距、4/8/12 间距、4/8 圆角已有 SPACING/RADIUS；不扩大统一输入工厂的数值分歧。 |
| `src/ui/panels/habit_dialogs.py:211` | `1, 2, 3, 4, 5, 8, 10, 15, 20, 30` | `self._monthly_times.addItems(["1", "2", "3", "4", "5", "8", "10", "15", "20", "30"])` | 业务阈值 | 抽所属共享常量 | 习惯时长选项/默认 30min、日频次默认 1/月频次默认 4、附加任务延迟默认 24h/时长 15min、消耗默认 1 与上限 99，需由各自习惯/附加任务/库存规则提供；选择项、显示 fallback、提交 fallback 同步，不为所有 1/4/15 建通用常量。 |
| `src/ui/panels/habit_dialogs.py:213` | `4` | `self._monthly_times.setCurrentText(str(sched.get("value", 4)))` | 业务阈值 | 抽所属共享常量 | 习惯时长选项/默认 30min、日频次默认 1/月频次默认 4、附加任务延迟默认 24h/时长 15min、消耗默认 1 与上限 99，需由各自习惯/附加任务/库存规则提供；选择项、显示 fallback、提交 fallback 同步，不为所有 1/4/15 建通用常量。 |
| `src/ui/panels/habit_dialogs.py:223` | `2` | `self._monthly_widget.setVisible(idx == 2)` | 局部字面量 | 保留 | monthly 对应控件索引 2，是选项结构映射；0/1 同类边界不单独计候选。 |
| `src/ui/panels/habit_dialogs.py:229` | `1, 3, 4` | `border: 1px solid {c['border']}; padding: 3px 4px; font-size: {SIZE_BODY_S}px; }}` | 设计值 | 新增令牌（含复用刻度） | 1px 描边、2/3/5/6/10px 间距、16px 下拉箭头槽及局部字重需语义规格；可复用现有刻度的部分继续复用，输入外观最终委托统一工厂。 |
| `src/ui/panels/habit_dialogs.py:230` | `16` | `QComboBox::drop-down {{ border: none; width: 16px; }}` | 设计值 | 新增令牌（含复用刻度） | 1px 描边、2/3/5/6/10px 间距、16px 下拉箭头槽及局部字重需语义规格；可复用现有刻度的部分继续复用，输入外观最终委托统一工厂。 |
| `src/ui/panels/habit_dialogs.py:237` | `8, 8, 12` | `border: none; border-radius: 8px; padding: 8px 12px; font-size: {SIZE_BODY_S}px; }}` | 设计值 | 复用令牌 | 弹窗边距、4/8/12 间距、4/8 圆角已有 SPACING/RADIUS；不扩大统一输入工厂的数值分歧。 |
| `src/ui/panels/habit_dialogs.py:247` | `24` | `delay=at.get('delay_hours', 24),` | 业务阈值 | 抽所属共享常量 | 习惯时长选项/默认 30min、日频次默认 1/月频次默认 4、附加任务延迟默认 24h/时长 15min、消耗默认 1 与上限 99，需由各自习惯/附加任务/库存规则提供；选择项、显示 fallback、提交 fallback 同步，不为所有 1/4/15 建通用常量。 |
| `src/ui/panels/habit_dialogs.py:248` | `15` | `duration=at.get('duration_minutes', 15))` | 业务阈值 | 抽所属共享常量 | 习惯时长选项/默认 30min、日频次默认 1/月频次默认 4、附加任务延迟默认 24h/时长 15min、消耗默认 1 与上限 99，需由各自习惯/附加任务/库存规则提供；选择项、显示 fallback、提交 fallback 同步，不为所有 1/4/15 建通用常量。 |
| `src/ui/panels/habit_dialogs.py:275` | `1` | `QListWidget {{ background-color: {c['bg_input']}; border: 1px solid {c['border']}; }}` | 设计值 | 新增令牌（含复用刻度） | 1px 描边、2/3/5/6/10px 间距、16px 下拉箭头槽及局部字重需语义规格；可复用现有刻度的部分继续复用，输入外观最终委托统一工厂。 |
| `src/ui/panels/habit_dialogs.py:276` | `6, 10` | `QListWidget::item {{ padding: 6px 10px; }}` | 设计值 | 新增令牌（含复用刻度） | 1px 描边、2/3/5/6/10px 间距、16px 下拉箭头槽及局部字重需语义规格；可复用现有刻度的部分继续复用，输入外观最终委托统一工厂。 |
| `src/ui/panels/habit_dialogs.py:280` | `24` | `delay=t.get('delay_hours', 24)))` | 业务阈值 | 抽所属共享常量 | 习惯时长选项/默认 30min、日频次默认 1/月频次默认 4、附加任务延迟默认 24h/时长 15min、消耗默认 1 与上限 99，需由各自习惯/附加任务/库存规则提供；选择项、显示 fallback、提交 fallback 同步，不为所有 1/4/15 建通用常量。 |
| `src/ui/panels/habit_dialogs.py:291` | `24` | `"delay_hours": t.get("delay_hours", 24),` | 业务阈值 | 抽所属共享常量 | 习惯时长选项/默认 30min、日频次默认 1/月频次默认 4、附加任务延迟默认 24h/时长 15min、消耗默认 1 与上限 99，需由各自习惯/附加任务/库存规则提供；选择项、显示 fallback、提交 fallback 同步，不为所有 1/4/15 建通用常量。 |
| `src/ui/panels/habit_dialogs.py:292` | `15` | `"duration_minutes": t.get("duration_minutes", 15),` | 业务阈值 | 抽所属共享常量 | 习惯时长选项/默认 30min、日频次默认 1/月频次默认 4、附加任务延迟默认 24h/时长 15min、消耗默认 1 与上限 99，需由各自习惯/附加任务/库存规则提供；选择项、显示 fallback、提交 fallback 同步，不为所有 1/4/15 建通用常量。 |
| `src/ui/panels/habit_dialogs.py:311` | `1` | `consume = li.get("consume_per_use", 1)` | 业务阈值 | 抽所属共享常量 | 习惯时长选项/默认 30min、日频次默认 1/月频次默认 4、附加任务延迟默认 24h/时长 15min、消耗默认 1 与上限 99，需由各自习惯/附加任务/库存规则提供；选择项、显示 fallback、提交 fallback 同步，不为所有 1/4/15 建通用常量。 |
| `src/ui/panels/habit_dialogs.py:327` | `1, 6, 10` | `lst.setStyleSheet(f"QListWidget {{ background-color: {c['bg_input']}; border: 1px solid {c['border']}; }} QListWidget::item {{ padding: 6px 10px; }}")` | 设计值 | 新增令牌（含复用刻度） | 1px 描边、2/3/5/6/10px 间距、16px 下拉箭头槽及局部字重需语义规格；可复用现有刻度的部分继续复用，输入外观最终委托统一工厂。 |
| `src/ui/panels/habit_dialogs.py:334` | `1, 99` | `self._consume_spin.setRange(1,99)` | 业务阈值 | 抽所属共享常量 | 习惯时长选项/默认 30min、日频次默认 1/月频次默认 4、附加任务延迟默认 24h/时长 15min、消耗默认 1 与上限 99，需由各自习惯/附加任务/库存规则提供；选择项、显示 fallback、提交 fallback 同步，不为所有 1/4/15 建通用常量。 |
| `src/ui/panels/habit_dialogs.py:335` | `1` | `self._consume_spin.setValue(1)` | 业务阈值 | 抽所属共享常量 | 习惯时长选项/默认 30min、日频次默认 1/月频次默认 4、附加任务延迟默认 24h/时长 15min、消耗默认 1 与上限 99，需由各自习惯/附加任务/库存规则提供；选择项、显示 fallback、提交 fallback 同步，不为所有 1/4/15 建通用常量。 |
| `src/ui/panels/habit_dialogs.py:360` | `30` | `dur_val = 30` | 业务阈值 | 抽所属共享常量 | 习惯时长选项/默认 30min、日频次默认 1/月频次默认 4、附加任务延迟默认 24h/时长 15min、消耗默认 1 与上限 99，需由各自习惯/附加任务/库存规则提供；选择项、显示 fallback、提交 fallback 同步，不为所有 1/4/15 建通用常量。 |
| `src/ui/panels/habit_dialogs.py:367` | `1` | `tpd = 1` | 业务阈值 | 抽所属共享常量 | 习惯时长选项/默认 30min、日频次默认 1/月频次默认 4、附加任务延迟默认 24h/时长 15min、消耗默认 1 与上限 99，需由各自习惯/附加任务/库存规则提供；选择项、显示 fallback、提交 fallback 同步，不为所有 1/4/15 建通用常量。 |
| `src/ui/panels/habit_dialogs.py:380` | `4` | `mval = 4` | 业务阈值 | 抽所属共享常量 | 习惯时长选项/默认 30min、日频次默认 1/月频次默认 4、附加任务延迟默认 24h/时长 15min、消耗默认 1 与上限 99，需由各自习惯/附加任务/库存规则提供；选择项、显示 fallback、提交 fallback 同步，不为所有 1/4/15 建通用常量。 |
| `src/ui/panels/habit_dialogs.py:401` | `4` | `border-radius: 4px;` | 设计值 | 复用令牌 | 弹窗边距、4/8/12 间距、4/8 圆角已有 SPACING/RADIUS；不扩大统一输入工厂的数值分歧。 |
| `src/ui/panels/habit_dialogs.py:402` | `3, 4` | `padding: 3px 4px; font-size: {SIZE_BODY_S}px; text-align: center; }}` | 设计值 | 新增令牌（含复用刻度） | 1px 描边、2/3/5/6/10px 间距、16px 下拉箭头槽及局部字重需语义规格；可复用现有刻度的部分继续复用，输入外观最终委托统一工厂。 |
| `src/ui/panels/habit_dialogs.py:403` | `16` | `QComboBox::drop-down {{ border: none; width: 16px; }}` | 设计值 | 新增令牌（含复用刻度） | 1px 描边、2/3/5/6/10px 间距、16px 下拉箭头槽及局部字重需语义规格；可复用现有刻度的部分继续复用，输入外观最终委托统一工厂。 |
| `src/ui/panels/habit_dialogs.py:412` | `8, 5, 8` | `border-radius: 8px; padding: 5px 8px;` | 设计值 | 新增令牌（含复用刻度） | 1px 描边、2/3/5/6/10px 间距、16px 下拉箭头槽及局部字重需语义规格；可复用现有刻度的部分继续复用，输入外观最终委托统一工厂。 |
| `src/ui/panels/habit_dialogs.py:424` | `1, 2, 4, 6, 12, 24, 48, 72, 168` | `self._delay.addItems(["1", "2", "4", "6", "12", "24", "48", "72", "168"])` | 业务阈值 | 抽所属共享常量 | 习惯时长选项/默认 30min、日频次默认 1/月频次默认 4、附加任务延迟默认 24h/时长 15min、消耗默认 1 与上限 99，需由各自习惯/附加任务/库存规则提供；选择项、显示 fallback、提交 fallback 同步，不为所有 1/4/15 建通用常量。 |
| `src/ui/panels/habit_dialogs.py:425` | `24` | `self._delay.setCurrentText("24")` | 业务阈值 | 抽所属共享常量 | 习惯时长选项/默认 30min、日频次默认 1/月频次默认 4、附加任务延迟默认 24h/时长 15min、消耗默认 1 与上限 99，需由各自习惯/附加任务/库存规则提供；选择项、显示 fallback、提交 fallback 同步，不为所有 1/4/15 建通用常量。 |
| `src/ui/panels/habit_dialogs.py:436` | `5, 10, 15, 20, 30, 45, 60, 90` | `self._duration.addItems(["5", "10", "15", "20", "30", "45", "60", "90"])` | 业务阈值 | 抽所属共享常量 | 习惯时长选项/默认 30min、日频次默认 1/月频次默认 4、附加任务延迟默认 24h/时长 15min、消耗默认 1 与上限 99，需由各自习惯/附加任务/库存规则提供；选择项、显示 fallback、提交 fallback 同步，不为所有 1/4/15 建通用常量。 |
| `src/ui/panels/habit_dialogs.py:437` | `15` | `self._duration.setCurrentText("15")` | 业务阈值 | 抽所属共享常量 | 习惯时长选项/默认 30min、日频次默认 1/月频次默认 4、附加任务延迟默认 24h/时长 15min、消耗默认 1 与上限 99，需由各自习惯/附加任务/库存规则提供；选择项、显示 fallback、提交 fallback 同步，不为所有 1/4/15 建通用常量。 |
| `src/ui/panels/habit_dialogs.py:468` | `24` | `delay = 24` | 业务阈值 | 抽所属共享常量 | 习惯时长选项/默认 30min、日频次默认 1/月频次默认 4、附加任务延迟默认 24h/时长 15min、消耗默认 1 与上限 99，需由各自习惯/附加任务/库存规则提供；选择项、显示 fallback、提交 fallback 同步，不为所有 1/4/15 建通用常量。 |
| `src/ui/panels/habit_dialogs.py:472` | `15` | `dur = 15` | 业务阈值 | 抽所属共享常量 | 习惯时长选项/默认 30min、日频次默认 1/月频次默认 4、附加任务延迟默认 24h/时长 15min、消耗默认 1 与上限 99，需由各自习惯/附加任务/库存规则提供；选择项、显示 fallback、提交 fallback 同步，不为所有 1/4/15 建通用常量。 |

### `src/ui/panels/habit_panel.py`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/ui/panels/habit_panel.py:38` | `210` | `CARD_MIN_WIDTH = 210` | 设计值 | 新增令牌（含复用刻度） | 210×135 卡片最小尺寸、14/10/2px 间距、64px FAB 偏移与小字/FAB强调角色需语义令牌；FAB/2 作为圆半径是几何，作为字号则错误耦合尺寸与文字刻度，应读 SIZE_FAB。 |
| `src/ui/panels/habit_panel.py:40` | `135` | `CARD_MIN_HEIGHT = 135` | 设计值 | 新增令牌（含复用刻度） | 210×135 卡片最小尺寸、14/10/2px 间距、64px FAB 偏移与小字/FAB强调角色需语义令牌；FAB/2 作为圆半径是几何，作为字号则错误耦合尺寸与文字刻度，应读 SIZE_FAB。 |
| `src/ui/panels/habit_panel.py:125` | `16, 14, 16, 10` | `layout.setContentsMargins(16, 14, 16, 10)` | 设计值 | 新增令牌（含复用刻度） | 210×135 卡片最小尺寸、14/10/2px 间距、64px FAB 偏移与小字/FAB强调角色需语义令牌；FAB/2 作为圆半径是几何，作为字号则错误耦合尺寸与文字刻度，应读 SIZE_FAB。 |
| `src/ui/panels/habit_panel.py:126` | `4` | `layout.setSpacing(4)` | 设计值 | 复用令牌 | 卡片/按钮/网格/空态 4/8/12/16 间距与 8px 圆角有现成刻度。 |
| `src/ui/panels/habit_panel.py:130` | `8` | `row1.setSpacing(8)` | 设计值 | 复用令牌 | 卡片/按钮/网格/空态 4/8/12/16 间距与 8px 圆角有现成刻度。 |
| `src/ui/panels/habit_panel.py:136` | `600` | `f"font-weight: 600; color: {name_fg}; border: none; background: transparent;")` | 设计值 | 复用令牌 | 136行卡片名称在132行已指定 SIZE_BODY，可用 bodyStrong；302行标题在301行已指定 pageTitle，去掉同值600的重复覆盖，不新增角色。 |
| `src/ui/panels/habit_panel.py:146` | `500` | `color: {tag_fg}; font-size: {SIZE_TINY}px; font-weight: 500;` | 设计值 | 新增令牌（含复用刻度） | 210×135 卡片最小尺寸、14/10/2px 间距、64px FAB 偏移与小字/FAB强调角色需语义令牌；FAB/2 作为圆半径是几何，作为字号则错误耦合尺寸与文字刻度，应读 SIZE_FAB。 |
| `src/ui/panels/habit_panel.py:147` | `2, 10, 4` | `padding: 2px 10px; border-radius: 4px;` | 设计值 | 新增令牌（含复用刻度） | 210×135 卡片最小尺寸、14/10/2px 间距、64px FAB 偏移与小字/FAB强调角色需语义令牌；FAB/2 作为圆半径是几何，作为字号则错误耦合尺寸与文字刻度，应读 SIZE_FAB。 |
| `src/ui/panels/habit_panel.py:190` | `1, 7` | `days = sorted({d for d in raw if isinstance(d, int) and 1 <= d <= 7})` | 局部字面量 | 保留 | ISO 星期范围 1..7 是日历协议，保留并继续坏数据过滤，不能作为任意业务开关。 |
| `src/ui/panels/habit_panel.py:202` | `8` | `btn_row.setSpacing(8)` | 设计值 | 复用令牌 | 卡片/按钮/网格/空态 4/8/12/16 间距与 8px 圆角有现成刻度。 |
| `src/ui/panels/habit_panel.py:208` | `8, 8, 12, 600` | `border-radius: 8px; padding: 8px 12px; font-size: {SIZE_BODY_S}px; font-weight: 600;` | 设计值 | 新增令牌（含复用刻度） | 210×135 卡片最小尺寸、14/10/2px 间距、64px FAB 偏移与小字/FAB强调角色需语义令牌；FAB/2 作为圆半径是几何，作为字号则错误耦合尺寸与文字刻度，应读 SIZE_FAB。 |
| `src/ui/panels/habit_panel.py:220` | `1` | `border: 1px solid {c['border_strong']};` | 设计值 | 新增令牌（含复用刻度） | 210×135 卡片最小尺寸、14/10/2px 间距、64px FAB 偏移与小字/FAB强调角色需语义令牌；FAB/2 作为圆半径是几何，作为字号则错误耦合尺寸与文字刻度，应读 SIZE_FAB。 |
| `src/ui/panels/habit_panel.py:221` | `8, 8, 12` | `border-radius: 8px; padding: 8px 12px; font-size: {SIZE_BODY_S}px;` | 设计值 | 复用令牌 | 卡片/按钮/网格/空态 4/8/12/16 间距与 8px 圆角有现成刻度。 |
| `src/ui/panels/habit_panel.py:234` | `8, 8, 12` | `border-radius: 8px; padding: 8px 12px; font-size: {SIZE_BODY_S}px;` | 设计值 | 复用令牌 | 卡片/按钮/网格/空态 4/8/12/16 间距与 8px 圆角有现成刻度。 |
| `src/ui/panels/habit_panel.py:263` | `4` | `return tr("panel.habit.freq_monthly", n=sched.get('value', 4))` | 业务阈值 | 抽所属共享常量 | 月频次 4、间隔/日频次 1、时长 30min 的显示 fallback 与 HabitDialog 输入/保存同义，归对应习惯规则。 |
| `src/ui/panels/habit_panel.py:265` | `1` | `val = sched.get("value", 1)` | 业务阈值 | 抽所属共享常量 | 月频次 4、间隔/日频次 1、时长 30min 的显示 fallback 与 HabitDialog 输入/保存同义，归对应习惯规则。 |
| `src/ui/panels/habit_panel.py:268` | `1` | `tpd = sched.get("times_per_day", 1)` | 业务阈值 | 抽所属共享常量 | 月频次 4、间隔/日频次 1、时长 30min 的显示 fallback 与 HabitDialog 输入/保存同义，归对应习惯规则。 |
| `src/ui/panels/habit_panel.py:274` | `30` | `dur = habit.get("duration_minutes", 30)` | 业务阈值 | 抽所属共享常量 | 月频次 4、间隔/日频次 1、时长 30min 的显示 fallback 与 HabitDialog 输入/保存同义，归对应习惯规则。 |
| `src/ui/panels/habit_panel.py:279` | `2` | `names = [at.get("name", "") for at in ats[:2]]` | 业务阈值 | 抽模块常量 | [:2] 是附加任务名摘要只展示两项的产品上限，不是无意义切片；建议 ATTACHED_TASK_PREVIEW_LIMIT。 |
| `src/ui/panels/habit_panel.py:299` | `16, 8, 16, 8` | `bar_layout.setContentsMargins(16, 8, 16, 8)` | 设计值 | 复用令牌 | 卡片/按钮/网格/空态 4/8/12/16 间距与 8px 圆角有现成刻度。 |
| `src/ui/panels/habit_panel.py:302` | `600` | `title.setStyleSheet("font-weight: 600; border: none;")` | 设计值 | 复用令牌 | 136行卡片名称在132行已指定 SIZE_BODY，可用 bodyStrong；302行标题在301行已指定 pageTitle，去掉同值600的重复覆盖，不新增角色。 |
| `src/ui/panels/habit_panel.py:317` | `12` | `self._grid.setSpacing(12)` | 设计值 | 复用令牌 | 卡片/按钮/网格/空态 4/8/12/16 间距与 8px 圆角有现成刻度。 |
| `src/ui/panels/habit_panel.py:329` | `2, 600` | `border-radius: {FAB // 2}px; font-size: {SIZE_FAB}px; font-weight: 600; }}` | 设计值 | 新增令牌（含复用刻度） | 210×135 卡片最小尺寸、14/10/2px 间距、64px FAB 偏移与小字/FAB强调角色需语义令牌；FAB/2 作为圆半径是几何，作为字号则错误耦合尺寸与文字刻度，应读 SIZE_FAB。 |
| `src/ui/panels/habit_panel.py:341` | `64, 64` | `self._fab.move(self.width() - 64, self.height() - 64)` | 设计值 | 新增令牌（含复用刻度） | 210×135 卡片最小尺寸、14/10/2px 间距、64px FAB 偏移与小字/FAB强调角色需语义令牌；FAB/2 作为圆半径是几何，作为字号则错误耦合尺寸与文字刻度，应读 SIZE_FAB。 |
| `src/ui/panels/habit_panel.py:351` | `8, 4, 12` | `border-radius: 8px; padding: 4px 12px; font-size: {SIZE_BODY_S}px; }}` | 设计值 | 复用令牌 | 卡片/按钮/网格/空态 4/8/12/16 间距与 8px 圆角有现成刻度。 |
| `src/ui/panels/habit_panel.py:399` | `16, 4` | `f"color: {c['fg_hint']}; font-size: {SIZE_BODY_S}px; padding: 16px 4px;"` | 设计值 | 复用令牌 | 卡片/按钮/网格/空态 4/8/12/16 间距与 8px 圆角有现成刻度。 |
| `src/ui/panels/habit_panel.py:411` | `2, 2, 600` | `border-radius: {FAB // 2}px; font-size: {FAB // 2}px; font-weight: 600; }}` | 设计值 | 新增令牌（含复用刻度） | 210×135 卡片最小尺寸、14/10/2px 间距、64px FAB 偏移与小字/FAB强调角色需语义令牌；FAB/2 作为圆半径是几何，作为字号则错误耦合尺寸与文字刻度，应读 SIZE_FAB。 |

### `src/ui/panels/inventory_cards.py`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/ui/panels/inventory_cards.py:24` | `8` | `BADGE_RADIUS = 8` | 设计值 | 复用令牌 | BADGE_RADIUS=8 已命名但未接唯一真值，应读 RADIUS.radius_md；12/8 内边距读 SPACING。 |
| `src/ui/panels/inventory_cards.py:34` | `12, 8, 12, 8` | `cl.setContentsMargins(12, 8, 12, 8)` | 设计值 | 复用令牌 | BADGE_RADIUS=8 已命名但未接唯一真值，应读 RADIUS.radius_md；12/8 内边距读 SPACING。 |
| `src/ui/panels/inventory_cards.py:35` | `6` | `cl.setSpacing(6)` | 设计值 | 新增令牌（含复用刻度） | 6px 布局间隙、1/6px 标签 padding、500/600 小字角色缺规格；保留颜色已有令牌，不新增同色色值。 |
| `src/ui/panels/inventory_cards.py:39` | `600` | `f"color: {c['fg_hint']}; font-size: {SIZE_CAPTION}px; font-weight: 600;"` | 设计值 | 新增令牌（含复用刻度） | 6px 布局间隙、1/6px 标签 padding、500/600 小字角色缺规格；保留颜色已有令牌，不新增同色色值。 |
| `src/ui/panels/inventory_cards.py:47` | `500` | `f"color: {c['accent_text']}; font-size: {SIZE_TINY}px; font-weight: 500;"` | 设计值 | 新增令牌（含复用刻度） | 6px 布局间隙、1/6px 标签 padding、500/600 小字角色缺规格；保留颜色已有令牌，不新增同色色值。 |
| `src/ui/panels/inventory_cards.py:49` | `1, 8` | `" padding: 1px 8px; border: none;")` | 设计值 | 新增令牌（含复用刻度） | 6px 布局间隙、1/6px 标签 padding、500/600 小字角色缺规格；保留颜色已有令牌，不新增同色色值。 |
| `src/ui/panels/inventory_cards.py:56` | `600` | `f"color: {bc}; font-size: {SIZE_TINY}px; font-weight: 600;"` | 设计值 | 新增令牌（含复用刻度） | 6px 布局间隙、1/6px 标签 padding、500/600 小字角色缺规格；保留颜色已有令牌，不新增同色色值。 |
| `src/ui/panels/inventory_cards.py:59` | `1, 6` | `" padding: 1px 6px; border: none;")` | 设计值 | 新增令牌（含复用刻度） | 6px 布局间隙、1/6px 标签 padding、500/600 小字角色缺规格；保留颜色已有令牌，不新增同色色值。 |

### `src/ui/panels/inventory_dialogs.py`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/ui/panels/inventory_dialogs.py:74` | `2, 10, 2, 0` | `f" border-radius: {RADIUS['radius_sm']}px; padding: 2px 10px; margin: 2px 0; }}"` | 设计值 | 新增令牌（含复用刻度） | 圆角已经读取 RADIUS，但 2/10px padding 与 2px margin 仍写死；补紧凑标签规格。 |
| `src/ui/panels/inventory_dialogs.py:122` | `12` | `layout.setSpacing(12)` | 设计值 | 复用令牌 | 12px 弹窗行间距对应 SPACING.spacing_md。 |
| `src/ui/panels/inventory_dialogs.py:127` | `3` | `dt.setDateTime(datetime.now() + timedelta(days=3))` | 业务阈值 | 抽模块常量 | 过期时间编辑器初始值为现在 +3 天，是新增/编辑时的默认业务建议，不是日期结构；建议 DEFAULT_EXPIRY_OFFSET_DAYS。 |
| `src/ui/panels/inventory_dialogs.py:196` | `12` | `str(m.get("renew_months") or ""), "12")` | 局部字面量 | 保留 | 会员续费月数输入的 '12' 是 placeholder 示例，实际初值另由 renew_months 决定；不能当成默认续费 12 月。 |

### `src/ui/panels/inventory_panel.py`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/ui/panels/inventory_panel.py:58` | `8` | `PAGE_SIZE = 8` | 设计值 | 新增令牌（含复用刻度） | 分页 8 项、6/10/2/1px 间距、10px 圆角、15px/600 与 700 强调角色需各自语义键；PAGE_SIZE 已集中但不是令牌，不能复用任务表的 10 项。 |
| `src/ui/panels/inventory_panel.py:130` | `16, 8, 16, 8` | `bl.setContentsMargins(16, 8, 16, 8)` | 设计值 | 复用令牌 | 常规 4/8/12/16 间距、8px 圆角已有刻度；14px/600 的主名称可复用 bodyStrong 角色（代码原字号为 SIZE_BODY）。 |
| `src/ui/panels/inventory_panel.py:131` | `6` | `bl.setSpacing(6)` | 设计值 | 新增令牌（含复用刻度） | 分页 8 项、6/10/2/1px 间距、10px 圆角、15px/600 与 700 强调角色需各自语义键；PAGE_SIZE 已集中但不是令牌，不能复用任务表的 10 项。 |
| `src/ui/panels/inventory_panel.py:135` | `600` | `title.setStyleSheet(f"color: {c['fg_primary']}; font-weight: 600; border: none;")` | 设计值 | 复用令牌 | 前一行已 font(pageTitle)，600 为已有角色权重，移除重复覆盖或随同一角色读取。 |
| `src/ui/panels/inventory_panel.py:170` | `16, 8, 16, 8` | `self._card_layout.setContentsMargins(16, 8, 16, 8)` | 设计值 | 复用令牌 | 常规 4/8/12/16 间距、8px 圆角已有刻度；14px/600 的主名称可复用 bodyStrong 角色（代码原字号为 SIZE_BODY）。 |
| `src/ui/panels/inventory_panel.py:171` | `8` | `self._card_layout.setSpacing(8)` | 设计值 | 复用令牌 | 常规 4/8/12/16 间距、8px 圆角已有刻度；14px/600 的主名称可复用 bodyStrong 角色（代码原字号为 SIZE_BODY）。 |
| `src/ui/panels/inventory_panel.py:181` | `16, 4, 16, 4` | `fl.setContentsMargins(16, 4, 16, 4)` | 设计值 | 复用令牌 | 常规 4/8/12/16 间距、8px 圆角已有刻度；14px/600 的主名称可复用 bodyStrong 角色（代码原字号为 SIZE_BODY）。 |
| `src/ui/panels/inventory_panel.py:191` | `4, 8` | `btn.setStyleSheet(f"QPushButton {{ background: transparent; color: {c['fg_hint']}; border: none; padding: 4px 8px; font-size: {SIZE_BODY_S}px; }} QPushButton:hover {{ color: {c['fg_primary']}; }}")` | 设计值 | 复用令牌 | 常规 4/8/12/16 间距、8px 圆角已有刻度；14px/600 的主名称可复用 bodyStrong 角色（代码原字号为 SIZE_BODY）。 |
| `src/ui/panels/inventory_panel.py:206` | `16, 4, 16, 4` | `bc_layout.setContentsMargins(16, 4, 16, 4)` | 设计值 | 复用令牌 | 常规 4/8/12/16 间距、8px 圆角已有刻度；14px/600 的主名称可复用 bodyStrong 角色（代码原字号为 SIZE_BODY）。 |
| `src/ui/panels/inventory_panel.py:207` | `4` | `bc_layout.setSpacing(4)` | 设计值 | 复用令牌 | 常规 4/8/12/16 间距、8px 圆角已有刻度；14px/600 的主名称可复用 bodyStrong 角色（代码原字号为 SIZE_BODY）。 |
| `src/ui/panels/inventory_panel.py:212` | `2, 6, 600` | `self._back_btn.setStyleSheet(f"QPushButton {{ background: transparent; color: {c['accent_text']}; border: none; padding: 2px 6px; font-size: {SIZE_BODY_S}px; font-weight: 600; }} QPushButton:hover {{ color: {c['fg_primary']}; }}")` | 设计值 | 新增令牌（含复用刻度） | 分页 8 项、6/10/2/1px 间距、10px 圆角、15px/600 与 700 强调角色需各自语义键；PAGE_SIZE 已集中但不是令牌，不能复用任务表的 10 项。 |
| `src/ui/panels/inventory_panel.py:217` | `4, 2, 8` | `self._bc_cat.setStyleSheet(f"QPushButton {{ background: {c['bg_elevated']}; color: {c['fg_primary']}; border: none; border-radius: 4px; padding: 2px 8px; font-size: {SIZE_CAPTION}px; }} QPushButton:hover {{ background: {c['accent_bg']}; }}")` | 设计值 | 新增令牌（含复用刻度） | 分页 8 项、6/10/2/1px 间距、10px 圆角、15px/600 与 700 强调角色需各自语义键；PAGE_SIZE 已集中但不是令牌，不能复用任务表的 10 项。 |
| `src/ui/panels/inventory_panel.py:228` | `4, 2, 8` | `self._bc_group.setStyleSheet(f"QPushButton {{ background: {c['bg_elevated']}; color: {c['fg_primary']}; border: none; border-radius: 4px; padding: 2px 8px; font-size: {SIZE_CAPTION}px; }} QPushButton:hover {{ background: {c['accent_bg']}; }}")` | 设计值 | 新增令牌（含复用刻度） | 分页 8 项、6/10/2/1px 间距、10px 圆角、15px/600 与 700 强调角色需各自语义键；PAGE_SIZE 已集中但不是令牌，不能复用任务表的 10 项。 |
| `src/ui/panels/inventory_panel.py:229` | `2` | `self._bc_group.clicked.connect(lambda: self._navigate_to(2))` | 局部字面量 | 保留 | 2 分别为面包屑层级和库存状态排序分组，是 UI 状态结构；不要进分页/库存业务配置。 |
| `src/ui/panels/inventory_panel.py:247` | `8, 4, 12` | `return f"QPushButton {{ background-color: {c['btn_secondary_bg']}; color: {c['fg_hint']}; border-radius: 8px; padding: 4px 12px; font-size: {SIZE_BODY_S}px; }} QPushButton:hover {{ background-color: {c['btn_secondary_hover']}; color: {c['fg_secondary']}; }} QPushButton::menu-indicator {{ image: none; }}"` | 设计值 | 复用令牌 | 常规 4/8/12/16 间距、8px 圆角已有刻度；14px/600 的主名称可复用 bodyStrong 角色（代码原字号为 SIZE_BODY）。 |
| `src/ui/panels/inventory_panel.py:334` | `1, 2` | `else 1 if InventoryModel.effective_status(x) == "不足" else 2,` | 局部字面量 | 保留 | 2 分别为面包屑层级和库存状态排序分组，是 UI 状态结构；不要进分页/库存业务配置。 |
| `src/ui/panels/inventory_panel.py:430` | `16, 12, 16, 12` | `cl.setContentsMargins(16, 12, 16, 12)` | 设计值 | 复用令牌 | 常规 4/8/12/16 间距、8px 圆角已有刻度；14px/600 的主名称可复用 bodyStrong 角色（代码原字号为 SIZE_BODY）。 |
| `src/ui/panels/inventory_panel.py:431` | `8` | `cl.setSpacing(8)` | 设计值 | 复用令牌 | 常规 4/8/12/16 间距、8px 圆角已有刻度；14px/600 的主名称可复用 bodyStrong 角色（代码原字号为 SIZE_BODY）。 |
| `src/ui/panels/inventory_panel.py:434` | `600` | `name.setStyleSheet(f"color: {c['fg_primary']}; font-size: {SIZE_BODY_M}px; font-weight: 600; border: none; background: transparent;")` | 设计值 | 新增令牌（含复用刻度） | 分页 8 项、6/10/2/1px 间距、10px 圆角、15px/600 与 700 强调角色需各自语义键；PAGE_SIZE 已集中但不是令牌，不能复用任务表的 10 项。 |
| `src/ui/panels/inventory_panel.py:505` | `16, 12, 16, 12` | `cl.setContentsMargins(16, 12, 16, 12)` | 设计值 | 复用令牌 | 常规 4/8/12/16 间距、8px 圆角已有刻度；14px/600 的主名称可复用 bodyStrong 角色（代码原字号为 SIZE_BODY）。 |
| `src/ui/panels/inventory_panel.py:506` | `8` | `cl.setSpacing(8)` | 设计值 | 复用令牌 | 常规 4/8/12/16 间距、8px 圆角已有刻度；14px/600 的主名称可复用 bodyStrong 角色（代码原字号为 SIZE_BODY）。 |
| `src/ui/panels/inventory_panel.py:514` | `600` | `name.setStyleSheet(f"color: {c['fg_primary']}; font-size: {SIZE_BODY_M}px; font-weight: 600; border: none; background: transparent;")` | 设计值 | 新增令牌（含复用刻度） | 分页 8 项、6/10/2/1px 间距、10px 圆角、15px/600 与 700 强调角色需各自语义键；PAGE_SIZE 已集中但不是令牌，不能复用任务表的 10 项。 |
| `src/ui/panels/inventory_panel.py:538` | `16, 10, 16, 10` | `cl.setContentsMargins(16, 10, 16, 10)` | 设计值 | 新增令牌（含复用刻度） | 分页 8 项、6/10/2/1px 间距、10px 圆角、15px/600 与 700 强调角色需各自语义键；PAGE_SIZE 已集中但不是令牌，不能复用任务表的 10 项。 |
| `src/ui/panels/inventory_panel.py:539` | `4` | `cl.setSpacing(4)` | 设计值 | 复用令牌 | 常规 4/8/12/16 间距、8px 圆角已有刻度；14px/600 的主名称可复用 bodyStrong 角色（代码原字号为 SIZE_BODY）。 |
| `src/ui/panels/inventory_panel.py:542` | `8` | `hdr.setSpacing(8)` | 设计值 | 复用令牌 | 常规 4/8/12/16 间距、8px 圆角已有刻度；14px/600 的主名称可复用 bodyStrong 角色（代码原字号为 SIZE_BODY）。 |
| `src/ui/panels/inventory_panel.py:545` | `600` | `name.setStyleSheet(f"color: {c['fg_primary']}; font-size: {SIZE_BODY}px; font-weight: 600; border: none; background: transparent;")` | 设计值 | 复用令牌 | 常规 4/8/12/16 间距、8px 圆角已有刻度；14px/600 的主名称可复用 bodyStrong 角色（代码原字号为 SIZE_BODY）。 |
| `src/ui/panels/inventory_panel.py:550` | `700` | `qty.setStyleSheet(f"color: {c['fg_secondary']}; font-size: {SIZE_BODY}px; font-weight: 700; border: none; background: transparent;")` | 设计值 | 新增令牌（含复用刻度） | 分页 8 项、6/10/2/1px 间距、10px 圆角、15px/600 与 700 强调角色需各自语义键；PAGE_SIZE 已集中但不是令牌，不能复用任务表的 10 项。 |
| `src/ui/panels/inventory_panel.py:557` | `600, 10, 2, 0` | `badge.setStyleSheet(f"color: {bc}; font-size: {SIZE_TINY}px; font-weight: 600; background: {c[{'需购': 'red_tint', '不足': 'orange_tint', '充足': 'green_tint'}.get(status, 'green_tint')]}; border-radius: 10px; padding: 2px 0; border: none;")` | 设计值 | 新增令牌（含复用刻度） | 分页 8 项、6/10/2/1px 间距、10px 圆角、15px/600 与 700 强调角色需各自语义键；PAGE_SIZE 已集中但不是令牌，不能复用任务表的 10 项。 |
| `src/ui/panels/inventory_panel.py:575` | `500, 8, 1, 8` | `t.setStyleSheet(f"color: {c['accent_text']}; font-size: {SIZE_TINY}px; font-weight: 500; background: {c['accent_bg']}; border-radius: 8px; padding: 1px 8px; border: none;")` | 设计值 | 新增令牌（含复用刻度） | 分页 8 项、6/10/2/1px 间距、10px 圆角、15px/600 与 700 强调角色需各自语义键；PAGE_SIZE 已集中但不是令牌，不能复用任务表的 10 项。 |
| `src/ui/panels/inventory_panel.py:611` | `16, 10, 16, 10` | `cl.setContentsMargins(16, 10, 16, 10)` | 设计值 | 新增令牌（含复用刻度） | 分页 8 项、6/10/2/1px 间距、10px 圆角、15px/600 与 700 强调角色需各自语义键；PAGE_SIZE 已集中但不是令牌，不能复用任务表的 10 项。 |
| `src/ui/panels/inventory_panel.py:612` | `8` | `cl.setSpacing(8)` | 设计值 | 复用令牌 | 常规 4/8/12/16 间距、8px 圆角已有刻度；14px/600 的主名称可复用 bodyStrong 角色（代码原字号为 SIZE_BODY）。 |
| `src/ui/panels/inventory_panel.py:621` | `600` | `name.setStyleSheet(f"color: {c['fg_primary']}; font-size: {SIZE_BODY}px; font-weight: 600; border: none; background: transparent;")` | 设计值 | 复用令牌 | 常规 4/8/12/16 间距、8px 圆角已有刻度；14px/600 的主名称可复用 bodyStrong 角色（代码原字号为 SIZE_BODY）。 |
| `src/ui/panels/inventory_panel.py:636` | `700` | `qty_label.setStyleSheet(f"color: {c['fg_secondary']}; font-size: {SIZE_BODY}px; font-weight: 700; border: none; background: transparent;")` | 设计值 | 新增令牌（含复用刻度） | 分页 8 项、6/10/2/1px 间距、10px 圆角、15px/600 与 700 强调角色需各自语义键；PAGE_SIZE 已集中但不是令牌，不能复用任务表的 10 项。 |
| `src/ui/panels/inventory_panel.py:768` | `2, 6, 600` | `f" border: none; padding: 2px 6px; font-size: {SIZE_BODY_S}px; font-weight: 600; }}"` | 设计值 | 新增令牌（含复用刻度） | 分页 8 项、6/10/2/1px 间距、10px 圆角、15px/600 与 700 强调角色需各自语义键；PAGE_SIZE 已集中但不是令牌，不能复用任务表的 10 项。 |
| `src/ui/panels/inventory_panel.py:772` | `2, 8` | `f" border: none; border-radius: {RADIUS['radius_sm']}px; padding: 2px 8px;"` | 设计值 | 新增令牌（含复用刻度） | 分页 8 项、6/10/2/1px 间距、10px 圆角、15px/600 与 700 强调角色需各自语义键；PAGE_SIZE 已集中但不是令牌，不能复用任务表的 10 项。 |

### `src/ui/panels/inventory_text.py`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/ui/panels/inventory_text.py:49` | `2, 0` | `amount = f"{monthly_amount(it):,.2f}".rstrip("0").rstrip(".")` | 局部字面量 | 保留 | 分期金额 .2f 后去除尾零，属于格式化；不在此重复模型的金额/数量算法。 |

### `src/ui/panels/plugins_panel.py`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/ui/panels/plugins_panel.py:37` | `12, 12, 12, 12` | `layout.setContentsMargins(12, 12, 12, 12)` | 设计值 | 复用令牌 | 12/8 内边距与 8px 间距已有 SPACING；主名称 SIZE_BODY/600 对应 bodyStrong。 |
| `src/ui/panels/plugins_panel.py:38` | `10` | `layout.setSpacing(10)` | 设计值 | 新增令牌（含复用刻度） | 10px 行间距与按钮 6/10px padding 无刻度，需语义间距/按钮变体；8px 圆角继续复用。 |
| `src/ui/panels/plugins_panel.py:44` | `8, 8, 8, 8` | `self._list_layout.setContentsMargins(8, 8, 8, 8)` | 设计值 | 复用令牌 | 12/8 内边距与 8px 间距已有 SPACING；主名称 SIZE_BODY/600 对应 bodyStrong。 |
| `src/ui/panels/plugins_panel.py:45` | `8` | `self._list_layout.setSpacing(8)` | 设计值 | 复用令牌 | 12/8 内边距与 8px 间距已有 SPACING；主名称 SIZE_BODY/600 对应 bodyStrong。 |
| `src/ui/panels/plugins_panel.py:72` | `10` | `rl.setSpacing(10)` | 设计值 | 新增令牌（含复用刻度） | 10px 行间距与按钮 6/10px padding 无刻度，需语义间距/按钮变体；8px 圆角继续复用。 |
| `src/ui/panels/plugins_panel.py:74` | `600` | `name.setStyleSheet(f"font-weight:600; color: {c['fg_primary']}; font-size: {SIZE_BODY}px;")` | 设计值 | 复用令牌 | 12/8 内边距与 8px 间距已有 SPACING；主名称 SIZE_BODY/600 对应 bodyStrong。 |
| `src/ui/panels/plugins_panel.py:93` | `8, 6, 10` | `open_btn.setStyleSheet(f"background-color: {c['accent']}; color:{c['fg_on_fill']}; border-radius: 8px; padding:6px 10px;")` | 设计值 | 新增令牌（含复用刻度） | 10px 行间距与按钮 6/10px padding 无刻度，需语义间距/按钮变体；8px 圆角继续复用。 |

### `src/ui/panels/provider_catalog.py`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/ui/panels/provider_catalog.py:17` | `4, 20250514` | `"model": "claude-sonnet-4-20250514", "key_placeholder": "sk-ant-...",` | 局部字面量 | 保留 | 模型版本/日期标识、127.0.0.1、8000 端口、API v1 路径为预设标识或可编辑 endpoint 文本；不是重试/额度等阈值。端点及模型当前可用性未联网验证，不擅自升级。 |
| `src/ui/panels/provider_catalog.py:23` | `127.0, 0.1:8000` | `"endpoint": "http://127.0.0.1:8000/v1",` | 局部字面量 | 保留 | 模型版本/日期标识、127.0.0.1、8000 端口、API v1 路径为预设标识或可编辑 endpoint 文本；不是重试/额度等阈值。端点及模型当前可用性未联网验证，不擅自升级。 |
| `src/ui/panels/provider_catalog.py:31` | `` | `"name": "OpenCode Go", "endpoint": "https://opencode.ai/inference/go/openai/v1",` | 局部字面量 | 保留 | 模型版本/日期标识、127.0.0.1、8000 端口、API v1 路径为预设标识或可编辑 endpoint 文本；不是重试/额度等阈值。端点及模型当前可用性未联网验证，不擅自升级。 |
| `src/ui/panels/provider_catalog.py:32` | `2.5` | `"model": "longcat-2.5-preview-free", "key_placeholder": "sk-...",` | 局部字面量 | 保留 | 模型版本/日期标识、127.0.0.1、8000 端口、API v1 路径为预设标识或可编辑 endpoint 文本；不是重试/额度等阈值。端点及模型当前可用性未联网验证，不擅自升级。 |

### `src/ui/panels/routine_dialog.py`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/ui/panels/routine_dialog.py:32` | `380` | `dlg = DialogShell(parent, tr(title_key), min_width=380, buttons=False)` | 设计值 | 新增令牌 | DialogShell min_width=380 不在现有 dialog_width 刻度；新增用途明确的近期安排弹窗宽，或经视觉决策统一，不能把 380 自动改为 350/420。 |

### `src/ui/panels/routine_panel.py`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/ui/panels/routine_panel.py:42` | `22` | `BOX_SIZE = 22          # 三态框边长（与卡片首列对齐）` | 设计值 | 新增令牌（含复用刻度） | 三态框 22、拖柄 18、拖拽启动 6px 是交互几何规格，不是枚举/业务配额；10/2/6/14px 间距、描边和紧凑强调角色补语义键。 |
| `src/ui/panels/routine_panel.py:43` | `18` | `HANDLE_WIDTH = 18      # 拖动手柄宽度` | 设计值 | 新增令牌（含复用刻度） | 三态框 22、拖柄 18、拖拽启动 6px 是交互几何规格，不是枚举/业务配额；10/2/6/14px 间距、描边和紧凑强调角色补语义键。 |
| `src/ui/panels/routine_panel.py:44` | `52` | `CARD_MIN_HEIGHT = 52` | 设计值 | 复用令牌 | 52px 列表卡最小高对应 layout.card_min_height_md；4/8/16 间距对应 SPACING。 |
| `src/ui/panels/routine_panel.py:45` | `6` | `DRAG_START_PX = 6      # 移动超过这个距离才算拖动（否则只是点击）` | 设计值 | 新增令牌（含复用刻度） | 三态框 22、拖柄 18、拖拽启动 6px 是交互几何规格，不是枚举/业务配额；10/2/6/14px 间距、描边和紧凑强调角色补语义键。 |
| `src/ui/panels/routine_panel.py:104` | `12, 10, 10, 10` | `row.setContentsMargins(12, 10, 10, 10)` | 设计值 | 新增令牌（含复用刻度） | 三态框 22、拖柄 18、拖拽启动 6px 是交互几何规格，不是枚举/业务配额；10/2/6/14px 间距、描边和紧凑强调角色补语义键。 |
| `src/ui/panels/routine_panel.py:105` | `10` | `row.setSpacing(10)` | 设计值 | 新增令牌（含复用刻度） | 三态框 22、拖柄 18、拖拽启动 6px 是交互几何规格，不是枚举/业务配额；10/2/6/14px 间距、描边和紧凑强调角色补语义键。 |
| `src/ui/panels/routine_panel.py:130` | `2` | `col.setSpacing(2)` | 设计值 | 新增令牌（含复用刻度） | 三态框 22、拖柄 18、拖拽启动 6px 是交互几何规格，不是枚举/业务配额；10/2/6/14px 间距、描边和紧凑强调角色补语义键。 |
| `src/ui/panels/routine_panel.py:135` | `600` | `f"color: {c['fg_hint'] if done else c['fg_primary']}; font-weight: 600;"` | 设计值 | 复用令牌 | 135行标题 SIZE_BODY/600 对应 bodyStrong；289行前一行已 font(pageTitle)，不新增重复文字角色。 |
| `src/ui/panels/routine_panel.py:160` | `1` | `f" border: 1px solid {border}; border-radius: {RADIUS['radius_sm']}px;"` | 设计值 | 新增令牌（含复用刻度） | 三态框 22、拖柄 18、拖拽启动 6px 是交互几何规格，不是枚举/业务配额；10/2/6/14px 间距、描边和紧凑强调角色补语义键。 |
| `src/ui/panels/routine_panel.py:161` | `600, 0` | `f" font-size: {SIZE_CAPTION}px; font-weight: 600; padding: 0; }}"` | 设计值 | 新增令牌（含复用刻度） | 三态框 22、拖柄 18、拖拽启动 6px 是交互几何规格，不是枚举/业务配额；10/2/6/14px 间距、描边和紧凑强调角色补语义键。 |
| `src/ui/panels/routine_panel.py:195` | `16, 4, 16, 16` | `self._layout.setContentsMargins(16, 4, 16, 16)` | 设计值 | 复用令牌 | 52px 列表卡最小高对应 layout.card_min_height_md；4/8/16 间距对应 SPACING。 |
| `src/ui/panels/routine_panel.py:196` | `8` | `self._layout.setSpacing(8)` | 设计值 | 复用令牌 | 52px 列表卡最小高对应 layout.card_min_height_md；4/8/16 间距对应 SPACING。 |
| `src/ui/panels/routine_panel.py:220` | `16, 4` | `" padding: 16px 4px; background: transparent;")` | 设计值 | 复用令牌 | 52px 列表卡最小高对应 layout.card_min_height_md；4/8/16 间距对应 SPACING。 |
| `src/ui/panels/routine_panel.py:284` | `16, 8, 16, 8` | `row.setContentsMargins(16, 8, 16, 8)` | 设计值 | 复用令牌 | 52px 列表卡最小高对应 layout.card_min_height_md；4/8/16 间距对应 SPACING。 |
| `src/ui/panels/routine_panel.py:285` | `10` | `row.setSpacing(10)` | 设计值 | 新增令牌（含复用刻度） | 三态框 22、拖柄 18、拖拽启动 6px 是交互几何规格，不是枚举/业务配额；10/2/6/14px 间距、描边和紧凑强调角色补语义键。 |
| `src/ui/panels/routine_panel.py:289` | `600` | `title.setStyleSheet("font-weight: 600; border: none;")` | 设计值 | 复用令牌 | 135行标题 SIZE_BODY/600 对应 bodyStrong；289行前一行已 font(pageTitle)，不新增重复文字角色。 |
| `src/ui/panels/routine_panel.py:302` | `6, 14, 600` | `f" padding: 6px 14px; font-size: {SIZE_BODY_S}px; font-weight: 600; }}"` | 设计值 | 新增令牌（含复用刻度） | 三态框 22、拖柄 18、拖拽启动 6px 是交互几何规格，不是枚举/业务配额；10/2/6/14px 间距、描边和紧凑强调角色补语义键。 |

### `src/ui/panels/settings_panel.py`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/ui/panels/settings_panel.py:49` | `3000` | `_HERMES_POLL_MS = 3000` | 业务阈值 | 保留（已集中） | _HERMES_POLL_MS=3000 已有模块级名称与单位，轮询归本面板，不为减少裸数字再造同义常量；如确需调试可选 [dev]，本轮不新增配置。 |
| `src/ui/panels/settings_panel.py:79` | `24, 24, 24, 24` | `layout.setContentsMargins(24, 24, 24, 24)` | 设计值 | 复用令牌 | 4/8/12/16/20/24 间距有 SPACING；SIZE_BODY_L/600 对应 sectionTitle，SIZE_BODY/600 对应 bodyStrong。 |
| `src/ui/panels/settings_panel.py:80` | `20` | `layout.setSpacing(20)` | 设计值 | 复用令牌 | 4/8/12/16/20/24 间距有 SPACING；SIZE_BODY_L/600 对应 sectionTitle，SIZE_BODY/600 对应 bodyStrong。 |
| `src/ui/panels/settings_panel.py:111` | `600, 0, 2` | `lbl.setStyleSheet(f"color: {c['section_heading']}; font-weight: 600; padding: 0 2px;")` | 设计值 | 新增令牌（含复用刻度） | 2/6/14/18px 间距、1px 分隔线、13px/600 操作文字角色尚无完整语义键；已有圆角仍复用，设置页插件卡与独立插件面板同批处理。 |
| `src/ui/panels/settings_panel.py:128` | `2` | `box.setSpacing(2)` | 设计值 | 新增令牌（含复用刻度） | 2/6/14/18px 间距、1px 分隔线、13px/600 操作文字角色尚无完整语义键；已有圆角仍复用，设置页插件卡与独立插件面板同批处理。 |
| `src/ui/panels/settings_panel.py:137` | `1, 0, 18` | `d.setStyleSheet(f"border: none; background-color: {c['divider']}; max-height: 1px; margin: 0 18px;")` | 设计值 | 新增令牌（含复用刻度） | 2/6/14/18px 间距、1px 分隔线、13px/600 操作文字角色尚无完整语义键；已有圆角仍复用，设置页插件卡与独立插件面板同批处理。 |
| `src/ui/panels/settings_panel.py:189` | `0, 8, 0, 8` | `layout.setContentsMargins(0, 8, 0, 8)` | 设计值 | 复用令牌 | 4/8/12/16/20/24 间距有 SPACING；SIZE_BODY_L/600 对应 sectionTitle，SIZE_BODY/600 对应 bodyStrong。 |
| `src/ui/panels/settings_panel.py:216` | `16, 12, 16, 12` | `br.setContentsMargins(16, 12, 16, 12)` | 设计值 | 复用令牌 | 4/8/12/16/20/24 间距有 SPACING；SIZE_BODY_L/600 对应 sectionTitle，SIZE_BODY/600 对应 bodyStrong。 |
| `src/ui/panels/settings_panel.py:223` | `8, 600` | `border-radius: 8px; font-weight: 600; font-size: {SIZE_BODY_S}px; }}` | 设计值 | 新增令牌（含复用刻度） | 2/6/14/18px 间距、1px 分隔线、13px/600 操作文字角色尚无完整语义键；已有圆角仍复用，设置页插件卡与独立插件面板同批处理。 |
| `src/ui/panels/settings_panel.py:237` | `0, 8, 0, 8` | `layout.setContentsMargins(0, 8, 0, 8)` | 设计值 | 复用令牌 | 4/8/12/16/20/24 间距有 SPACING；SIZE_BODY_L/600 对应 sectionTitle，SIZE_BODY/600 对应 bodyStrong。 |
| `src/ui/panels/settings_panel.py:245` | `587` | `self._smtp_port = RoundedLineEdit(self._settings.get("Email", "smtp_port", fallback="587"))` | 业务阈值 | 复用所属常量/配置 | SMTP 587 的加载/错误兜底应同 Email.smtp_port 默认来源；纬经度 31.23/121.47 的保存兜底应同 SettingsManager 天气默认来源。这些为正常用户配置，非 [dev]，不读实际 settings.ini。 |
| `src/ui/panels/settings_panel.py:263` | `0, 18` | `help_lbl.setStyleSheet(f"color: {c['fg_hint']}; font-size: {SIZE_BODY_S}px; padding: 0 18px;")` | 设计值 | 新增令牌（含复用刻度） | 2/6/14/18px 间距、1px 分隔线、13px/600 操作文字角色尚无完整语义键；已有圆角仍复用，设置页插件卡与独立插件面板同批处理。 |
| `src/ui/panels/settings_panel.py:270` | `16, 8, 16, 8` | `trl.setContentsMargins(16, 8, 16, 8)` | 设计值 | 复用令牌 | 4/8/12/16/20/24 间距有 SPACING；SIZE_BODY_L/600 对应 sectionTitle，SIZE_BODY/600 对应 bodyStrong。 |
| `src/ui/panels/settings_panel.py:284` | `16, 12, 16, 12` | `br.setContentsMargins(16, 12, 16, 12)` | 设计值 | 复用令牌 | 4/8/12/16/20/24 间距有 SPACING；SIZE_BODY_L/600 对应 sectionTitle，SIZE_BODY/600 对应 bodyStrong。 |
| `src/ui/panels/settings_panel.py:301` | `587` | `port = 587` | 业务阈值 | 复用所属常量/配置 | SMTP 587 的加载/错误兜底应同 Email.smtp_port 默认来源；纬经度 31.23/121.47 的保存兜底应同 SettingsManager 天气默认来源。这些为正常用户配置，非 [dev]，不读实际 settings.ini。 |
| `src/ui/panels/settings_panel.py:347` | `0, 8, 0, 8` | `layout.setContentsMargins(0, 8, 0, 8)` | 设计值 | 复用令牌 | 4/8/12/16/20/24 间距有 SPACING；SIZE_BODY_L/600 对应 sectionTitle，SIZE_BODY/600 对应 bodyStrong。 |
| `src/ui/panels/settings_panel.py:392` | `16, 12, 16, 12` | `sr.setContentsMargins(16, 12, 16, 12)` | 设计值 | 复用令牌 | 4/8/12/16/20/24 间距有 SPACING；SIZE_BODY_L/600 对应 sectionTitle，SIZE_BODY/600 对应 bodyStrong。 |
| `src/ui/panels/settings_panel.py:404` | `16, 12, 16, 12` | `br.setContentsMargins(16, 12, 16, 12)` | 设计值 | 复用令牌 | 4/8/12/16/20/24 间距有 SPACING；SIZE_BODY_L/600 对应 sectionTitle，SIZE_BODY/600 对应 bodyStrong。 |
| `src/ui/panels/settings_panel.py:411` | `8, 600` | `border-radius: 8px; font-weight: 600; font-size: {SIZE_BODY_S}px; }}` | 设计值 | 新增令牌（含复用刻度） | 2/6/14/18px 间距、1px 分隔线、13px/600 操作文字角色尚无完整语义键；已有圆角仍复用，设置页插件卡与独立插件面板同批处理。 |
| `src/ui/panels/settings_panel.py:440` | `31.23` | `for field, attr, default in ((self._weather_lat, "weather_lat", "31.23"),` | 业务阈值 | 复用所属常量/配置 | SMTP 587 的加载/错误兜底应同 Email.smtp_port 默认来源；纬经度 31.23/121.47 的保存兜底应同 SettingsManager 天气默认来源。这些为正常用户配置，非 [dev]，不读实际 settings.ini。 |
| `src/ui/panels/settings_panel.py:441` | `121.47` | `(self._weather_lon, "weather_lon", "121.47")):` | 业务阈值 | 复用所属常量/配置 | SMTP 587 的加载/错误兜底应同 Email.smtp_port 默认来源；纬经度 31.23/121.47 的保存兜底应同 SettingsManager 天气默认来源。这些为正常用户配置，非 [dev]，不读实际 settings.ini。 |
| `src/ui/panels/settings_panel.py:458` | `16, 14, 16, 14` | `layout.setContentsMargins(16, 14, 16, 14)` | 设计值 | 新增令牌（含复用刻度） | 2/6/14/18px 间距、1px 分隔线、13px/600 操作文字角色尚无完整语义键；已有圆角仍复用，设置页插件卡与独立插件面板同批处理。 |
| `src/ui/panels/settings_panel.py:459` | `6` | `layout.setSpacing(6)` | 设计值 | 新增令牌（含复用刻度） | 2/6/14/18px 间距、1px 分隔线、13px/600 操作文字角色尚无完整语义键；已有圆角仍复用，设置页插件卡与独立插件面板同批处理。 |
| `src/ui/panels/settings_panel.py:463` | `600` | `f"color: {c['fg_primary']}; font-size: {SIZE_BODY_L}px; font-weight: 600;"` | 设计值 | 复用令牌 | 4/8/12/16/20/24 间距有 SPACING；SIZE_BODY_L/600 对应 sectionTitle，SIZE_BODY/600 对应 bodyStrong。 |
| `src/ui/panels/settings_panel.py:492` | `8, 8, 8, 8` | `layout.setContentsMargins(8, 8, 8, 8)` | 设计值 | 复用令牌 | 4/8/12/16/20/24 间距有 SPACING；SIZE_BODY_L/600 对应 sectionTitle，SIZE_BODY/600 对应 bodyStrong。 |
| `src/ui/panels/settings_panel.py:493` | `8` | `layout.setSpacing(8)` | 设计值 | 复用令牌 | 4/8/12/16/20/24 间距有 SPACING；SIZE_BODY_L/600 对应 sectionTitle，SIZE_BODY/600 对应 bodyStrong。 |
| `src/ui/panels/settings_panel.py:497` | `8, 8, 8, 8` | `pcl.setContentsMargins(8, 8, 8, 8)` | 设计值 | 复用令牌 | 4/8/12/16/20/24 间距有 SPACING；SIZE_BODY_L/600 对应 sectionTitle，SIZE_BODY/600 对应 bodyStrong。 |
| `src/ui/panels/settings_panel.py:498` | `6` | `pcl.setSpacing(6)` | 设计值 | 新增令牌（含复用刻度） | 2/6/14/18px 间距、1px 分隔线、13px/600 操作文字角色尚无完整语义键；已有圆角仍复用，设置页插件卡与独立插件面板同批处理。 |
| `src/ui/panels/settings_panel.py:517` | `8, 6` | `row.setStyleSheet(f"background-color: {self._c()['card_bg']}; border-radius: 8px; padding: 6px;")` | 设计值 | 新增令牌（含复用刻度） | 2/6/14/18px 间距、1px 分隔线、13px/600 操作文字角色尚无完整语义键；已有圆角仍复用，设置页插件卡与独立插件面板同批处理。 |
| `src/ui/panels/settings_panel.py:519` | `8, 8, 8, 8` | `rl.setContentsMargins(8, 8, 8, 8)` | 设计值 | 复用令牌 | 4/8/12/16/20/24 间距有 SPACING；SIZE_BODY_L/600 对应 sectionTitle，SIZE_BODY/600 对应 bodyStrong。 |
| `src/ui/panels/settings_panel.py:520` | `8` | `rl.setSpacing(8)` | 设计值 | 复用令牌 | 4/8/12/16/20/24 间距有 SPACING；SIZE_BODY_L/600 对应 sectionTitle，SIZE_BODY/600 对应 bodyStrong。 |
| `src/ui/panels/settings_panel.py:524` | `600` | `f"font-weight: 600; font-size: {SIZE_BODY}px;"` | 设计值 | 复用令牌 | 4/8/12/16/20/24 间距有 SPACING；SIZE_BODY_L/600 对应 sectionTitle，SIZE_BODY/600 对应 bodyStrong。 |
| `src/ui/panels/settings_panel.py:536` | `8, 6, 10, 600` | `open_btn.setStyleSheet(f"background-color: {self._c()['accent']}; color: {self._c()['fg_on_fill']}; border-radius: 8px; padding:6px 10px; font-weight:600;")` | 设计值 | 新增令牌（含复用刻度） | 2/6/14/18px 间距、1px 分隔线、13px/600 操作文字角色尚无完整语义键；已有圆角仍复用，设置页插件卡与独立插件面板同批处理。 |
| `src/ui/panels/settings_panel.py:599` | `0, 8, 0, 8` | `layout.setContentsMargins(0, 8, 0, 8)` | 设计值 | 复用令牌 | 4/8/12/16/20/24 间距有 SPACING；SIZE_BODY_L/600 对应 sectionTitle，SIZE_BODY/600 对应 bodyStrong。 |
| `src/ui/panels/settings_panel.py:621` | `16, 8, 16, 8` | `rl.setContentsMargins(16, 8, 16, 8)` | 设计值 | 复用令牌 | 4/8/12/16/20/24 间距有 SPACING；SIZE_BODY_L/600 对应 sectionTitle，SIZE_BODY/600 对应 bodyStrong。 |
| `src/ui/panels/settings_panel.py:634` | `2` | `if idx < 2:` | 局部字面量 | 保留 | idx<2 在三个余额设置行之间插分隔线，是结构位置判断；不是最多两种余额。 |
| `src/ui/panels/settings_panel.py:645` | `16, 12, 16, 12` | `br.setContentsMargins(16, 12, 16, 12)` | 设计值 | 复用令牌 | 4/8/12/16/20/24 间距有 SPACING；SIZE_BODY_L/600 对应 sectionTitle，SIZE_BODY/600 对应 bodyStrong。 |
| `src/ui/panels/settings_panel.py:657` | `8, 600` | `border-radius: 8px; font-weight: 600; font-size: {SIZE_BODY_S}px; }}` | 设计值 | 新增令牌（含复用刻度） | 2/6/14/18px 间距、1px 分隔线、13px/600 操作文字角色尚无完整语义键；已有圆角仍复用，设置页插件卡与独立插件面板同批处理。 |

### `src/ui/panels/study_dialogs.py`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/ui/panels/study_dialogs.py:61` | `1, 1440, 60` | `self._minutes = _spin(1, 1440, 60, tr("study.unit_minutes_suffix"))` | 业务阈值 | 抽所属共享常量 | 1..1440 分钟、0/1..1000 分与默认 60/100/150/180/360 属学习输入规则；复用学习模型上限及默认目标真值，默认学习/模考时长按语义独立命名，UI、模型与 actions 参数界限一起验证。 |
| `src/ui/panels/study_dialogs.py:143` | `0, 1000, 100` | `self._score = _spin(0, 1000, 100, tr("study.unit_score_suffix"))` | 业务阈值 | 抽所属共享常量 | 1..1440 分钟、0/1..1000 分与默认 60/100/150/180/360 属学习输入规则；复用学习模型上限及默认目标真值，默认学习/模考时长按语义独立命名，UI、模型与 actions 参数界限一起验证。 |
| `src/ui/panels/study_dialogs.py:144` | `1, 1000, 150` | `self._full = _spin(1, 1000, 150)` | 业务阈值 | 抽所属共享常量 | 1..1440 分钟、0/1..1000 分与默认 60/100/150/180/360 属学习输入规则；复用学习模型上限及默认目标真值，默认学习/模考时长按语义独立命名，UI、模型与 actions 参数界限一起验证。 |
| `src/ui/panels/study_dialogs.py:145` | `1, 1440, 180` | `self._duration = _spin(1, 1440, 180, tr("study.unit_minutes_suffix"))` | 业务阈值 | 抽所属共享常量 | 1..1440 分钟、0/1..1000 分与默认 60/100/150/180/360 属学习输入规则；复用学习模型上限及默认目标真值，默认学习/模考时长按语义独立命名，UI、模型与 actions 参数界限一起验证。 |
| `src/ui/panels/study_dialogs.py:189` | `1, 1440, 360` | `self._goal = _spin(1, 1440, int(dm.study.data.get("daily_goal_minutes") or 360),` | 业务阈值 | 抽所属共享常量 | 1..1440 分钟、0/1..1000 分与默认 60/100/150/180/360 属学习输入规则；复用学习模型上限及默认目标真值，默认学习/模考时长按语义独立命名，UI、模型与 actions 参数界限一起验证。 |

### `src/ui/panels/study_panel.py`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/ui/panels/study_panel.py:96` | `10` | `new = {m["id"]: _due_card_for(panel, m, cache) for m in due[:10]}` | 业务阈值 | 抽模块常量 | 待复习最多展示 10 项、最近模考最多查询 5 项是独立预览上限，命名含 REVIEW_PREVIEW_LIMIT / MOCK_HISTORY_LIMIT；不把 [:10] 当无意义切片漏掉。 |
| `src/ui/panels/study_panel.py:110` | `4, 2, 4, 2` | `layout.setContentsMargins(4, 2, 4, 2)` | 设计值 | 新增令牌（含复用刻度） | 2/6px 紧凑间距、辅助倒计时13px/600、统计数20px/600缺少相应用途角色；不按相同600强行统一字号或挪用页面标题角色。 |
| `src/ui/panels/study_panel.py:111` | `8` | `layout.setSpacing(8)` | 设计值 | 复用令牌 | 常规行/卡/页面 8/12/16 间距已有 SPACING。 |
| `src/ui/panels/study_panel.py:118` | `0, 100` | `bar.setRange(0, 100)` | 局部字面量 | 保留 | 100 是百分比基数/显示上界，7 是日目标换算周目标的日历结构；不进入业务配置。 |
| `src/ui/panels/study_panel.py:119` | `100, 100, 0` | `bar.setValue(min(100, int(minutes * 100 / target)) if target else 0)` | 局部字面量 | 保留 | 100 是百分比基数/显示上界，7 是日目标换算周目标的日历结构；不进入业务配置。 |
| `src/ui/panels/study_panel.py:150` | `0, 7` | `target = int(subject.get("target_minutes") or 0) * 7` | 局部字面量 | 保留 | 100 是百分比基数/显示上界，7 是日目标换算周目标的日历结构；不进入业务配置。 |
| `src/ui/panels/study_panel.py:163` | `150` | `full=int(m.get("full_score") or 150),` | 业务阈值 | 抽所属共享常量 | 满分缺失回退 150 与 MockExamDialog 默认满分同规则，学习规则所属模块提供唯一默认值。 |
| `src/ui/panels/study_panel.py:165` | `5` | `for m in panel._dm.study.mock_history(limit=5)]` | 业务阈值 | 抽模块常量 | 待复习最多展示 10 项、最近模考最多查询 5 项是独立预览上限，命名含 REVIEW_PREVIEW_LIMIT / MOCK_HISTORY_LIMIT；不把 [:10] 当无意义切片漏掉。 |
| `src/ui/panels/study_panel.py:217` | `16, 8, 16, 16` | `self._content_layout.setContentsMargins(16, 8, 16, 16)` | 设计值 | 复用令牌 | 常规行/卡/页面 8/12/16 间距已有 SPACING。 |
| `src/ui/panels/study_panel.py:218` | `12` | `self._content_layout.setSpacing(12)` | 设计值 | 复用令牌 | 常规行/卡/页面 8/12/16 间距已有 SPACING。 |
| `src/ui/panels/study_panel.py:236` | `16, 8, 16, 8` | `row.setContentsMargins(16, 8, 16, 8)` | 设计值 | 复用令牌 | 常规行/卡/页面 8/12/16 间距已有 SPACING。 |
| `src/ui/panels/study_panel.py:237` | `8` | `row.setSpacing(8)` | 设计值 | 复用令牌 | 常规行/卡/页面 8/12/16 间距已有 SPACING。 |
| `src/ui/panels/study_panel.py:269` | `16, 12, 16, 8` | `row.setContentsMargins(16, 12, 16, 8)` | 设计值 | 复用令牌 | 常规行/卡/页面 8/12/16 间距已有 SPACING。 |
| `src/ui/panels/study_panel.py:270` | `12` | `row.setSpacing(12)` | 设计值 | 复用令牌 | 常规行/卡/页面 8/12/16 间距已有 SPACING。 |
| `src/ui/panels/study_panel.py:282` | `16, 8, 16, 8` | `layout.setContentsMargins(16, 8, 16, 8)` | 设计值 | 复用令牌 | 常规行/卡/页面 8/12/16 间距已有 SPACING。 |
| `src/ui/panels/study_panel.py:283` | `2` | `layout.setSpacing(2)` | 设计值 | 新增令牌（含复用刻度） | 2/6px 紧凑间距、辅助倒计时13px/600、统计数20px/600缺少相应用途角色；不按相同600强行统一字号或挪用页面标题角色。 |
| `src/ui/panels/study_panel.py:298` | `600` | `heading.setStyleSheet("font-weight: 600; border: none;")` | 设计值 | 复用令牌 | 298行前一行 heading 已设 SIZE_BODY，600 可用 bodyStrong；384行主标题在240行已 font(pageTitle)，移除同值600重复覆盖即可。 |
| `src/ui/panels/study_panel.py:301` | `6` | `body.setSpacing(6)` | 设计值 | 新增令牌（含复用刻度） | 2/6px 紧凑间距、辅助倒计时13px/600、统计数20px/600缺少相应用途角色；不按相同600强行统一字号或挪用页面标题角色。 |
| `src/ui/panels/study_panel.py:319` | `150` | `full=int(mock.get("full_score") or 150))` | 业务阈值 | 抽所属共享常量 | 满分缺失回退 150 与 MockExamDialog 默认满分同规则，学习规则所属模块提供唯一默认值。 |
| `src/ui/panels/study_panel.py:337` | `30, 90` | `color = c["red"] if days <= 30 else c["orange"] if days <= 90 else c["fg_secondary"]` | 业务阈值 | 抽模块常量 | 备考倒计时 30/90 天分档属于学习面板提醒规则，不与课程考试的 7/15 天按外观相似合并。 |
| `src/ui/panels/study_panel.py:339` | `600` | `f"color: {color}; font-size: {SIZE_BODY_S}px; font-weight: 600; border: none;")` | 设计值 | 新增令牌（含复用刻度） | 2/6px 紧凑间距、辅助倒计时13px/600、统计数20px/600缺少相应用途角色；不按相同600强行统一字号或挪用页面标题角色。 |
| `src/ui/panels/study_panel.py:348` | `12, 8, 12, 8` | `row.setContentsMargins(12, 8, 12, 8)` | 设计值 | 复用令牌 | 常规行/卡/页面 8/12/16 间距已有 SPACING。 |
| `src/ui/panels/study_panel.py:349` | `8` | `row.setSpacing(8)` | 设计值 | 复用令牌 | 常规行/卡/页面 8/12/16 间距已有 SPACING。 |
| `src/ui/panels/study_panel.py:384` | `600` | `f"color: {c['fg_primary']}; font-weight: 600; border: none;")` | 设计值 | 复用令牌 | 298行前一行 heading 已设 SIZE_BODY，600 可用 bodyStrong；384行主标题在240行已 font(pageTitle)，移除同值600重复覆盖即可。 |
| `src/ui/panels/study_panel.py:390` | `600` | `f" font-weight: 600; border: none;")` | 设计值 | 新增令牌（含复用刻度） | 2/6px 紧凑间距、辅助倒计时13px/600、统计数20px/600缺少相应用途角色；不按相同600强行统一字号或挪用页面标题角色。 |

### `src/ui/panels/task_cells.py`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/ui/panels/task_cells.py:41` | `2` | `TITLE_COL = 2` | 局部字面量 | 保留 | 2/3/4 列编号与 5 列总数已命名，是表格 schema；0/1 列同类结构另外排除，不提到设计 tokens。 |
| `src/ui/panels/task_cells.py:42` | `3` | `DONE_COL = 3` | 局部字面量 | 保留 | 2/3/4 列编号与 5 列总数已命名，是表格 schema；0/1 列同类结构另外排除，不提到设计 tokens。 |
| `src/ui/panels/task_cells.py:43` | `4` | `DETAIL_COL = 4` | 局部字面量 | 保留 | 2/3/4 列编号与 5 列总数已命名，是表格 schema；0/1 列同类结构另外排除，不提到设计 tokens。 |
| `src/ui/panels/task_cells.py:72` | `5` | `COLUMN_COUNT = 5` | 局部字面量 | 保留 | 2/3/4 列编号与 5 列总数已命名，是表格 schema；0/1 列同类结构另外排除，不提到设计 tokens。 |
| `src/ui/panels/task_cells.py:106` | `3` | `return due_date <= schedule_date() + timedelta(days=3)` | 业务阈值 | 抽所属共享常量 | 作业临期是 due<=schedule_date()+3 天；建议任务规则模块 TASK_DUE_SOON_DAYS。与主窗口明日预览严格小于阈值的语义不完全相同，不直接合并。 |
| `src/ui/panels/task_cells.py:136` | `0, 10` | `lbl.setMinimumWidth(max(0, width - 10))` | 设计值 | 新增令牌 | 临期富文本单元格的 width-10 是文字留白规格；新增/推导自该单元格真实 padding，避免列宽令牌变化而内嵌 QLabel 仍减魔数。 |

### `src/ui/panels/task_detail_dialog.py`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/ui/panels/task_detail_dialog.py:56` | `20000` | `MAX_NOTES = 20000` | 业务阈值 | 保留（已集中） | MAX_NOTES=20000 已为模块命名上限；本轮保留。以后跨 UI/CLI 要采用相同备注规则时上移任务规则模块，而不是复制 20000。 |
| `src/ui/panels/task_detail_dialog.py:88` | `1024, 1024` | `return tr(key, mb=MAX_FILE_BYTES // (1024 * 1024))` | 局部字面量 | 保留 | 1024×1024 为字节换 MiB 的编码换算；文件配额已引用附件服务 MAX_FILE_BYTES，不再建 UI 副本。 |
| `src/ui/panels/task_detail_dialog.py:144` | `1` | `f" border: 1px solid {c['border']}; border-radius: {RADIUS['radius_md']}px;"` | 设计值 | 新增令牌（含复用刻度） | 1px 描边、2px 紧凑行间距、caption/600 强调角色缺规格；已有 radius_md 保留引用。 |
| `src/ui/panels/task_detail_dialog.py:181` | `2` | `lay.setSpacing(2)` | 设计值 | 新增令牌（含复用刻度） | 1px 描边、2px 紧凑行间距、caption/600 强调角色缺规格；已有 radius_md 保留引用。 |
| `src/ui/panels/task_detail_dialog.py:187` | `600` | `f"color: {c['fg_primary']}; font-size: {SIZE_BODY_L}px; font-weight: 600;")` | 设计值 | 复用令牌 | SIZE_BODY_L/600 的元信息标题可对照 sectionTitle 角色整组使用。 |
| `src/ui/panels/task_detail_dialog.py:208` | `600` | `f"color: {c['fg_secondary']}; font-size: {SIZE_CAPTION}px; font-weight: 600;")` | 设计值 | 新增令牌（含复用刻度） | 1px 描边、2px 紧凑行间距、caption/600 强调角色缺规格；已有 radius_md 保留引用。 |

### `src/ui/panels/task_panel.py`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/ui/panels/task_panel.py:102` | `6` | `week_end = week_start + timedelta(days=6)` | 局部字面量 | 保留 | 星期一基准加 6 到星期日、加 7 到下周是日历结构；不配置周长度。 |
| `src/ui/panels/task_panel.py:106` | `7` | `week_start = today - timedelta(days=weekday) + timedelta(days=7)` | 局部字面量 | 保留 | 星期一基准加 6 到星期日、加 7 到下周是日历结构；不配置周长度。 |
| `src/ui/panels/task_panel.py:107` | `6` | `week_end = week_start + timedelta(days=6)` | 局部字面量 | 保留 | 星期一基准加 6 到星期日、加 7 到下周是日历结构；不配置周长度。 |
| `src/ui/panels/task_panel.py:155` | `16, 8, 16, 8` | `bar_layout.setContentsMargins(16, 8, 16, 8)` | 设计值 | 复用令牌 | 工具栏/页脚/按钮 4/8/12/16 间距与 8px 圆角已有 SPACING/RADIUS。 |
| `src/ui/panels/task_panel.py:156` | `8` | `bar_layout.setSpacing(8)` | 设计值 | 复用令牌 | 工具栏/页脚/按钮 4/8/12/16 间距与 8px 圆角已有 SPACING/RADIUS。 |
| `src/ui/panels/task_panel.py:160` | `600` | `title.setStyleSheet(f"color: {c['fg_primary']}; font-weight: 600; border: none;")` | 设计值 | 复用令牌 | 前一行已 font(pageTitle)，600 为既有角色权重；删除内联重复覆盖或随同一角色读取，不新增标题 token。 |
| `src/ui/panels/task_panel.py:180` | `16, 4, 16, 4` | `fl.setContentsMargins(16, 4, 16, 4)` | 设计值 | 复用令牌 | 工具栏/页脚/按钮 4/8/12/16 间距与 8px 圆角已有 SPACING/RADIUS。 |
| `src/ui/panels/task_panel.py:259` | `8` | `border: none; border-radius: 8px;` | 设计值 | 复用令牌 | 工具栏/页脚/按钮 4/8/12/16 间距与 8px 圆角已有 SPACING/RADIUS。 |
| `src/ui/panels/task_panel.py:260` | `4, 12` | `padding: 4px 12px; font-size: {SIZE_BODY_S}px; }}` | 设计值 | 复用令牌 | 工具栏/页脚/按钮 4/8/12/16 间距与 8px 圆角已有 SPACING/RADIUS。 |
| `src/ui/panels/task_panel.py:503` | `-20` | `for t in archived[-20:]:` | 业务阈值 | 抽模块常量 | archived[-20:] 是最近归档显示上限，须与 panel.task.dialog_archived_recent_title 同步改用 n 占位符，不因切片语法而排除。 |

### `src/i18n/zh-CN.json`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/i18n/zh-CN.json:3` | `0.9, 1` | `"app.version": "0.9.1",` | 局部字面量 | 保留 | 版本号与对话示例的日期/周数/教室/节次是元数据或示例，不是应用真实课程规则；版本是否与发行标识一致未验证，不能凭文案升级。 |
| `src/i18n/zh-CN.json:32` | `` | `"ai.placeholder": "输入你想做的事，例如：老师布置了高数作业，下周一下午5点截止",` | 局部字面量 | 保留 | 版本号与对话示例的日期/周数/教室/节次是元数据或示例，不是应用真实课程规则；版本是否与发行标识一致未验证，不能凭文案升级。 |
| `src/i18n/zh-CN.json:37` | `1, 2` | `"ai.first_guide": "欢迎使用生活助手！我是你的AI助手。\n\n首先，请在左侧切换到「设置」页面，填入你的 API Key：\n- DeepSeek: 在 platform.deepseek.com 获取\n- Claude: 在 console.anthropic.com 获取\n\n配置完成后，你可以这样和我对话：\n\n「本学期从2月24日开始，共19周。每周一、周三有高等数学（1-2节，A201教室）」\n\n你也可以随时告诉我你的生活习惯，比如多久洗一次澡、多久洗衣服，我会帮你追踪。",` | 局部字面量 | 保留 | 版本号与对话示例的日期/周数/教室/节次是元数据或示例，不是应用真实课程规则；版本是否与发行标识一致未验证，不能凭文案升级。 |

### `src/i18n/zh-CN.d/api_test_dialog.json`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/i18n/zh-CN.d/api_test_dialog.json:7` | `31.23` | `"dialog.api_test.placeholder_lat": "如: 31.23",` | 局部字面量 | 保留 | 31.23/121.47 是经纬度输入示例；不是实际用户位置或配额，可独立于默认位置更换。 |
| `src/i18n/zh-CN.d/api_test_dialog.json:9` | `121.47` | `"dialog.api_test.placeholder_lon": "如: 121.47",` | 局部字面量 | 保留 | 31.23/121.47 是经纬度输入示例；不是实际用户位置或配额，可独立于默认位置更换。 |

### `src/i18n/zh-CN.d/course_table.json`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/i18n/zh-CN.d/course_table.json:3` | `30` | `"widget.course_table.menu_attendance_on": "开启点名提醒（提前 30 分钟）",` | 业务阈值 | 复用所属常量/配置 | 提前 30 分钟文案镜像 src/models/course.py:36 的 ATTENDANCE_LEAD_MINUTES；改为 {minutes}，从规则提供值，保持 tr 只渲染不计算。 |

### `src/i18n/zh-CN.d/exam_panel.json`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/i18n/zh-CN.d/exam_panel.json:26` | `8` | `"panel.exam.placeholder_scope": "如：第1-8章",` | 局部字面量 | 保留 | 1–8 章、A201、示例日期只是输入/格式说明，可保留；不据此设置章节上限或日期范围。 |
| `src/i18n/zh-CN.d/exam_panel.json:27` | `` | `"panel.exam.placeholder_location": "如：教学楼A201",` | 局部字面量 | 保留 | 1–8 章、A201、示例日期只是输入/格式说明，可保留；不据此设置章节上限或日期范围。 |
| `src/i18n/zh-CN.d/exam_panel.json:33` | `2026, 12, 20` | `"panel.exam.msg_bad_date": "考试日期格式应为 YYYY-MM-DD（例如 2026-12-20）。"` | 局部字面量 | 保留 | 1–8 章、A201、示例日期只是输入/格式说明，可保留；不据此设置章节上限或日期范围。 |

### `src/i18n/zh-CN.d/habit_panel.json`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/i18n/zh-CN.d/habit_panel.json:38` | `22:30` | `"panel.habit.placeholder_reminder": "如 22:30（可选）",` | 局部字面量 | 保留 | 22:30 是可选提醒时间示例，未赋给习惯实际默认提醒时间。 |

### `src/i18n/zh-CN.d/inventory_panel.json`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/i18n/zh-CN.d/inventory_panel.json:51` | `2027, 03, 15` | `"panel.inventory.membership_bad_date": "到期日期要写成 YYYY-MM-DD（例如 2027-03-15）",` | 局部字面量 | 保留 | 2027-03-15 是日期格式示例，不是会员截止时间规则。 |

### `src/i18n/zh-CN.d/main_window.json`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/i18n/zh-CN.d/main_window.json:40` | `` | `"window.weather.forecast_title": "未来3天预报",` | 业务阈值 | 抽所属共享常量 | 未来 3 天标题与 src/ui/widgets/weather_dialog.py:167 的 range(3) 同义；天气视图提供预报展示天数，标题改用 {days}。widgets 属 w60，只记录跨分工依赖，不在本轮改代码。 |

### `src/i18n/zh-CN.d/routine_panel.json`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/i18n/zh-CN.d/routine_panel.json:6` | `50` | `"panel.routine.empty": "比如备考期间：「每天背单词 50 个」。做完这件事就删掉它 —— 这不是习惯，不用管连续天数。",` | 局部字面量 | 保留 | 背单词 50 个为用户输入示例，并非近期安排任务必须完成的数量。 |
| `src/i18n/zh-CN.d/routine_panel.json:16` | `50` | `"panel.routine.placeholder_note": "如：六级词汇 50 个（可选）",` | 局部字面量 | 保留 | 背单词 50 个为用户输入示例，并非近期安排任务必须完成的数量。 |

### `src/i18n/zh-CN.d/semester.json`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/i18n/zh-CN.d/semester.json:12` | `2000, 2100` | `"semester.issue.start_date_out_of_range": "开始日期超出合理范围（2000–2100）",` | 业务阈值 | 复用所属常量/配置 | 日期 2000–2100、总周数 1–30、期末周 0–6、节次 1–12、秋/春预设 9/21 与 3/2 镜像 src/models/semester.py:26–36 的已命名规则；采用占位符由调用方传参。第34行 16+1 教学/期末周部分是建议示例，保留并明确示例性质，不强制当作默认学期。 |
| `src/i18n/zh-CN.d/semester.json:14` | `1, 30` | `"semester.issue.total_weeks_out_of_range": "总周数超出范围（1–30）",` | 业务阈值 | 复用所属常量/配置 | 日期 2000–2100、总周数 1–30、期末周 0–6、节次 1–12、秋/春预设 9/21 与 3/2 镜像 src/models/semester.py:26–36 的已命名规则；采用占位符由调用方传参。第34行 16+1 教学/期末周部分是建议示例，保留并明确示例性质，不强制当作默认学期。 |
| `src/i18n/zh-CN.d/semester.json:15` | `0, 6` | `"semester.issue.exam_weeks_out_of_range": "期末周数超出范围（0–6）",` | 业务阈值 | 复用所属常量/配置 | 日期 2000–2100、总周数 1–30、期末周 0–6、节次 1–12、秋/春预设 9/21 与 3/2 镜像 src/models/semester.py:26–36 的已命名规则；采用占位符由调用方传参。第34行 16+1 教学/期末周部分是建议示例，保留并明确示例性质，不强制当作默认学期。 |
| `src/i18n/zh-CN.d/semester.json:16` | `1, 12` | `"semester.issue.period_count_out_of_range": "每天节次超出范围（1–12）",` | 业务阈值 | 复用所属常量/配置 | 日期 2000–2100、总周数 1–30、期末周 0–6、节次 1–12、秋/春预设 9/21 与 3/2 镜像 src/models/semester.py:26–36 的已命名规则；采用占位符由调用方传参。第34行 16+1 教学/期末周部分是建议示例，保留并明确示例性质，不强制当作默认学期。 |
| `src/i18n/zh-CN.d/semester.json:22` | `1, 7` | `"semester.issue.course_day_out_of_range": "有课程的星期不在 1–7",` | 局部字面量 | 保留 | 星期 1–7 是 ISO 日历协议；2026 春是名称示例，不是可创建年份上下限。 |
| `src/i18n/zh-CN.d/semester.json:34` | `9, 21, 3, 2, 16, 1` | `"dialog.semester.hint_season": "常见：秋季 9/21 起 · 春季 3/2 起（16 教学周 + 1 期末周）",` | 业务阈值 | 复用所属常量/配置 | 日期 2000–2100、总周数 1–30、期末周 0–6、节次 1–12、秋/春预设 9/21 与 3/2 镜像 src/models/semester.py:26–36 的已命名规则；采用占位符由调用方传参。第34行 16+1 教学/期末周部分是建议示例，保留并明确示例性质，不强制当作默认学期。 |
| `src/i18n/zh-CN.d/semester.json:36` | `2026` | `"dialog.semester.placeholder_name": "如：2026 春",` | 局部字面量 | 保留 | 星期 1–7 是 ISO 日历协议；2026 春是名称示例，不是可创建年份上下限。 |

### `src/i18n/zh-CN.d/settings_panel.json`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/i18n/zh-CN.d/settings_panel.json:20` | `123456789` | `"panel.settings.placeholder_smtp_user": "如 123456789@qq.com",` | 局部字面量 | 保留 | 邮件/Host 示例、POP3 协议名、纬经度示例及每周充值 20–30 的估算建议均非强制配额或用户真实数据；不把字符串中的每个数字抽成阈值。 |
| `src/i18n/zh-CN.d/settings_panel.json:23` | `` | `"panel.settings.hint_email_help": "QQ邮箱: 设置 → 账户 → POP3/SMTP服务 → 开启 → 生成授权码",` | 局部字面量 | 保留 | 邮件/Host 示例、POP3 协议名、纬经度示例及每周充值 20–30 的估算建议均非强制配额或用户真实数据；不把字符串中的每个数字抽成阈值。 |
| `src/i18n/zh-CN.d/settings_panel.json:41` | `` | `"panel.settings.placeholder_weather_api_host": "如: qh3qqthvqx.re.qweatherapi.com",` | 局部字面量 | 保留 | 邮件/Host 示例、POP3 协议名、纬经度示例及每周充值 20–30 的估算建议均非强制配额或用户真实数据；不把字符串中的每个数字抽成阈值。 |
| `src/i18n/zh-CN.d/settings_panel.json:43` | `31.23` | `"panel.settings.placeholder_weather_lat": "纬度，如 31.23",` | 局部字面量 | 保留 | 邮件/Host 示例、POP3 协议名、纬经度示例及每周充值 20–30 的估算建议均非强制配额或用户真实数据；不把字符串中的每个数字抽成阈值。 |
| `src/i18n/zh-CN.d/settings_panel.json:45` | `121.47` | `"panel.settings.placeholder_weather_lon": "经度，如 121.47",` | 局部字面量 | 保留 | 邮件/Host 示例、POP3 协议名、纬经度示例及每周充值 20–30 的估算建议均非强制配额或用户真实数据；不把字符串中的每个数字抽成阈值。 |
| `src/i18n/zh-CN.d/settings_panel.json:47` | `50000` | `"panel.settings.label_weather_stats": "本月调用: {count} 次 / 50000",` | 业务阈值 | 进配置（非 dev） | 50000 写死月套餐额度，当前套餐及额度真实性未联网验证；若保留额度展示，新增正常用户 Weather 套餐配额配置并用 {quota}，支持未知/未配置，不能把 50000 当官方承诺或开发调试参数。 |
| `src/i18n/zh-CN.d/settings_panel.json:67` | `20, 30` | `"panel.settings.hint_balance_electricity": "电费数据可从学校缴费平台查询，或按每周充值 20-30 估算。"` | 局部字面量 | 保留 | 邮件/Host 示例、POP3 协议名、纬经度示例及每周充值 20–30 的估算建议均非强制配额或用户真实数据；不把字符串中的每个数字抽成阈值。 |

### `src/i18n/zh-CN.d/study_panel.json`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/i18n/zh-CN.d/study_panel.json:51` | `2027, 12, 25` | `"study.dialog.bad_date": "日期格式应为 YYYY-MM-DD（例如 2027-12-25）。",` | 局部字面量 | 保留 | 2027-12-25 为错误提示里的合法格式示例，不是实际考研日期；实际目标日期来自模型数据。 |

### `src/i18n/zh-CN.d/task_panel.json`

| 文件:行号 | 数值文本 | 上下文（原始源行） | 分类 | 建议动作 | 理由与归属 |
|---|---|---|---|---|---|
| `src/i18n/zh-CN.d/task_panel.json:44` | `` | `"panel.task.dialog_archived_recent_title": "已归档（最近20条）",` | 业务阈值 | 抽所属共享常量 | 最近 20 条标题对应 task_panel.py:503 的真实归档展示上限；调用方使用同一模块常量并传 {n}，不复制业务常量到 loader。 |

## 本轮实际核验

已执行离线Node文本核验，结果写入 `复盘记录/xingchi-6.1sol/w61/核验记录.md`：53个范围文件加tokens共54份SHA-256与初始工作树摘要完全相同；447个def的文件/起始行定位有效；455个候选键唯一，原始源行、分类、动作、理由与分类登记逐行一致；544个排除形成999行命中的精确补集；24份语言JSON可解析；七批370行计划无交叉且计数闭合。复核后再运行报告差异模式，待修正行数为0。

这些是静态文档/证据一致性检查，不是Python语法、产品行为、视觉或CI通过证明。`.venv`缺失且任务禁止启动应用/联网，相关项目验证仍为未运行。产出写入范围限本报告与w61目录；本轮不提交、不push既有工作树改动。

## 逐文件统计与零候选覆盖

共53文件；37文件有候选、16文件零候选。零候选文件也已扫过，不能因报告无明细就视为遗漏。定义数是静态def定位，非运行时对象计数。

| 文件 | 行数 | 定义数 | 含数字行 | 设计值 | 业务阈值 | 局部字面量 | 候选合计 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `src/ui/panels/__init__.py` | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `src/ui/panels/course_panel.py` | 305 | 18 | 36 | 9 | 0 | 5 | 14 |
| `src/ui/panels/exam_panel.py` | 448 | 20 | 57 | 20 | 4 | 3 | 27 |
| `src/ui/panels/expense_cards.py` | 90 | 4 | 14 | 4 | 0 | 5 | 9 |
| `src/ui/panels/expense_inputs.py` | 106 | 2 | 12 | 9 | 0 | 0 | 9 |
| `src/ui/panels/expense_panel.py` | 443 | 24 | 52 | 12 | 0 | 9 | 21 |
| `src/ui/panels/habit_dialogs.py` | 478 | 17 | 68 | 23 | 23 | 2 | 48 |
| `src/ui/panels/habit_panel.py` | 488 | 25 | 59 | 21 | 5 | 1 | 27 |
| `src/ui/panels/inventory_cards.py` | 86 | 1 | 15 | 8 | 0 | 0 | 8 |
| `src/ui/panels/inventory_dialogs.py` | 227 | 8 | 23 | 2 | 1 | 1 | 4 |
| `src/ui/panels/inventory_panel.py` | 782 | 43 | 104 | 33 | 0 | 2 | 35 |
| `src/ui/panels/inventory_text.py` | 59 | 2 | 14 | 0 | 0 | 1 | 1 |
| `src/ui/panels/plugins_panel.py` | 129 | 5 | 14 | 7 | 0 | 0 | 7 |
| `src/ui/panels/provider_catalog.py` | 35 | 0 | 8 | 0 | 0 | 4 | 4 |
| `src/ui/panels/routine_dialog.py` | 52 | 2 | 4 | 1 | 0 | 0 | 1 |
| `src/ui/panels/routine_panel.py` | 390 | 34 | 40 | 17 | 0 | 0 | 17 |
| `src/ui/panels/settings_panel.py` | 689 | 30 | 59 | 32 | 5 | 1 | 38 |
| `src/ui/panels/study_dialogs.py` | 202 | 12 | 10 | 0 | 5 | 0 | 5 |
| `src/ui/panels/study_panel.py` | 458 | 35 | 45 | 17 | 5 | 3 | 25 |
| `src/ui/panels/task_cells.py` | 202 | 14 | 23 | 1 | 1 | 4 | 6 |
| `src/ui/panels/task_detail_dialog.py` | 464 | 27 | 27 | 4 | 1 | 1 | 6 |
| `src/ui/panels/task_panel.py` | 522 | 35 | 54 | 6 | 1 | 3 | 10 |
| `src/ui/styles/__init__.py` | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `src/ui/styles/cards.py` | 137 | 6 | 11 | 1 | 0 | 1 | 2 |
| `src/ui/styles/color.py` | 58 | 4 | 15 | 0 | 0 | 5 | 5 |
| `src/ui/styles/theme.py` | 786 | 41 | 131 | 65 | 0 | 1 | 66 |
| `src/ui/main_window.py` | 537 | 33 | 57 | 20 | 8 | 2 | 30 |
| `src/i18n/__init__.py` | 8 | 0 | 4 | 0 | 0 | 0 | 0 |
| `src/i18n/loader.py` | 86 | 5 | 13 | 0 | 0 | 0 | 0 |
| `src/i18n/zh-CN.d/ai_oversight.json` | 17 | 0 | 0 | 0 | 0 | 0 | 0 |
| `src/i18n/zh-CN.d/api_test_dialog.json` | 32 | 0 | 2 | 0 | 0 | 2 | 2 |
| `src/i18n/zh-CN.d/app.json` | 10 | 0 | 0 | 0 | 0 | 0 | 0 |
| `src/i18n/zh-CN.d/course_detail_dialog.json` | 15 | 0 | 0 | 0 | 0 | 0 | 0 |
| `src/i18n/zh-CN.d/course_panel.json` | 20 | 0 | 0 | 0 | 0 | 0 | 0 |
| `src/i18n/zh-CN.d/course_table.json` | 21 | 0 | 1 | 0 | 1 | 0 | 1 |
| `src/i18n/zh-CN.d/exam_panel.json` | 34 | 0 | 3 | 0 | 0 | 3 | 3 |
| `src/i18n/zh-CN.d/expense_panel.json` | 38 | 0 | 0 | 0 | 0 | 0 | 0 |
| `src/i18n/zh-CN.d/habit_panel.json` | 72 | 0 | 1 | 0 | 0 | 1 | 1 |
| `src/i18n/zh-CN.d/hermes.json` | 11 | 0 | 0 | 0 | 0 | 0 | 0 |
| `src/i18n/zh-CN.d/inventory_panel.json` | 81 | 0 | 1 | 0 | 0 | 1 | 1 |
| `src/i18n/zh-CN.d/main_window.json` | 47 | 0 | 1 | 0 | 1 | 0 | 1 |
| `src/i18n/zh-CN.d/main_workspace.json` | 6 | 0 | 0 | 0 | 0 | 0 | 0 |
| `src/i18n/zh-CN.d/plugins_panel.json` | 8 | 0 | 0 | 0 | 0 | 0 | 0 |
| `src/i18n/zh-CN.d/routine_panel.json` | 20 | 0 | 2 | 0 | 0 | 2 | 2 |
| `src/i18n/zh-CN.d/schedule_view.json` | 56 | 0 | 0 | 0 | 0 | 0 | 0 |
| `src/i18n/zh-CN.d/semester.json` | 50 | 0 | 7 | 0 | 5 | 2 | 7 |
| `src/i18n/zh-CN.d/settings_panel.json` | 68 | 0 | 7 | 0 | 1 | 6 | 7 |
| `src/i18n/zh-CN.d/sidebar.json` | 16 | 0 | 0 | 0 | 0 | 0 | 0 |
| `src/i18n/zh-CN.d/study_panel.json` | 56 | 0 | 1 | 0 | 0 | 1 | 1 |
| `src/i18n/zh-CN.d/task_detail.json` | 40 | 0 | 0 | 0 | 0 | 0 | 0 |
| `src/i18n/zh-CN.d/task_panel.json` | 46 | 0 | 1 | 0 | 1 | 0 | 1 |
| `src/i18n/zh-CN.d/widgets.json` | 6 | 0 | 0 | 0 | 0 | 0 | 0 |
| `src/i18n/zh-CN.json` | 108 | 0 | 3 | 0 | 0 | 3 | 3 |
| **合计** | 9145 | **447** | **999** | **312** | **68** | **75** | **455** |
