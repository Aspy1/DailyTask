# UI 组件与小组件：数字分类（w60）

状态：完成（只读勘察）；数字分类、统计、分批计划及离线对账已完成，未执行产品代码整改。

## 范围与证据基线

- 分工任务书：`复盘记录/xingchi-6.1sol/w60/本次提示词.md:3`；总任务书：`复盘记录/待办/prompt-数字与门禁勘察.md:27`。
- 范围仅为 `src/ui/components/`、`src/ui/widgets/`，共 31 个 Python 文件、5,373 行（`find`、`wc -l` 实测）。
- HEAD：`593131bd7112aa3f9c7339e569eda799ca36eeda`。工作区有既存未提交改动，包括本次范围内源码；下文行号和结论指向读取时的工作区文件，不能直接当作该提交的净版本。
- 只读源码，不修改产品代码、规则登记表或真实数据；不启动应用、不联网。没有 `.venv`，Python 脚本、语法检查、测试、CI 门禁均未运行；`rg` 未安装，使用 `find`、`grep`、`sed` 等离线工具。
- 完整方法索引与逐步进度保存在 `复盘记录/xingchi-6.1sol/w60/`。本报告为本分工的唯一汇总产出，不代写其他分工或公共 README。

## 统计口径

- 候选按源码中独立数字字面量的出现次数计数，同一行重复值分别计数；明细可在同一行列举多个出现，须给出次数。
- 排除注释、文档字符串、名称中的数字、纯编号/格式占位符；排除 0/1/-1 的算法边界、下标、切片等结构用途。
- CSS/QSS/HTML/JavaScript 字符串中实际生效的视觉或交互数字也纳入；不因字符串形态漏掉边框、字重、透明度、动效。
- 0/1/-1 若承载尺寸、业务规则等语义仍纳入。设计值细分已有 token、需新增 token、建议删除；等值不自动等义。

现有 token 已核对真值：`design/tokens.json:288` controls、`:306` motion、`:340` layout、`:442` text_roles、`:476` sizes、`:489` radius、`:521` spacing；运行时映射见 `src/ui/styles/theme.py:30–60`。间距 0/4/8/12/16/20/24/32、圆角 4/8/12/999、角色字重 400/600。单独借用强调字重时必须保持原有字号；只有字号和角色同时匹配，才直接改成 `font("pageTitle")` 等完整角色，参见 `theme.py:375–388`。

## 明细

分类缩写：D-E＝设计值/已有 token；D-N＝设计值/需新增 token（名称为提案，不是已存在的键）；D-X＝设计值/建议删除；B＝业务阈值；L＝局部字面量。动作不代表本次已修改代码。值列逐次列举，逗号分隔；同一源码行可以按类别拆成多行。

### components

| 文件:行号 | 值（逐次） | 上下文 | 分类 | 建议动作 | 理由/归属 |
|---|---|---|---|---|---|
| `src/ui/components/ai_panel.py:46` | `1` | `_md_to_html` code padding 垂直 | D-N | 令牌化 | 提案 `chat_code_pad_v_px`，不是算法边界 |
| `src/ui/components/ai_panel.py:46` | `4` | 同上水平 padding | D-E | 令牌化 | `SPACING.spacing_xs` |
| `src/ui/components/ai_panel.py:47` | `4` | code 圆角 | D-E | 令牌化 | `RADIUS.radius_sm`；反向引用 `\1` 不计 |
| `src/ui/components/ai_panel.py:72` | `1` | 输入框描边 | D-N | 令牌化 | 提案共享 `border_width_px`；不借用 1px 间距 |
| `src/ui/components/ai_panel.py:73` | `8` | 输入框圆角 | D-E | 令牌化 | `RADIUS.radius_md` |
| `src/ui/components/ai_panel.py:74` | `6,10` | 输入框 padding | D-N | 令牌化 | 提案输入框纵横 padding；不改成相邻网格值 |
| `src/ui/components/ai_panel.py:104` | `0,0,0,0` | 外层边距清零 | D-E | 令牌化 | `SPACING.spacing_none`，四个位置分别计 |
| `src/ui/components/ai_panel.py:105` | `0` | 外层间距清零 | D-E | 令牌化 | `SPACING.spacing_none` |
| `src/ui/components/ai_panel.py:112` | `12,12,12,8` | header 边距 | D-E | 令牌化 | `spacing_md/sm` |
| `src/ui/components/ai_panel.py:115` | `600` | 标题字重 | D-E | 令牌化 | 复用 text_roles 的强调字重，保持当前字号 |
| `src/ui/components/ai_panel.py:150` | `8` | 聊天标签 padding | D-E | 令牌化 | `spacing_sm`，与 refresh_theme 同改 |
| `src/ui/components/ai_panel.py:161` | `8,8,8,8` | 输入容器边距 | D-E | 令牌化 | `spacing_sm` |
| `src/ui/components/ai_panel.py:162` | `8` | 输入行间距 | D-E | 令牌化 | `spacing_sm` |
| `src/ui/components/ai_panel.py:173` | `8,600` | 发送按钮圆角/字重 | D-E | 令牌化 | radius_md 与强调文字角色；样式工厂迁移需保留禁用态 |
| `src/ui/components/ai_panel.py:220` | `12,8` | 用户气泡圆角/垂直 padding | D-E | 令牌化 | radius_lg、spacing_sm |
| `src/ui/components/ai_panel.py:220` | `14` | 用户气泡水平 padding | D-N | 令牌化 | 提案 `chat_bubble_pad_h_px`；14px 字号 token 不代表 padding |
| `src/ui/components/ai_panel.py:223` | `4,0` | 占位消息 padding | D-E | 令牌化 | spacing_xs/none |
| `src/ui/components/ai_panel.py:224` | `2` | 占位消息左侧线宽 | D-N | 令牌化 | 提案 `chat_rule_width_px` |
| `src/ui/components/ai_panel.py:224` | `12` | 占位消息左 padding | D-E | 令牌化 | spacing_md |
| `src/ui/components/ai_panel.py:227` | `4,0` | AI 消息 padding | D-E | 令牌化 | spacing_xs/none |
| `src/ui/components/ai_panel.py:228` | `2` | AI 消息左线宽 | D-N | 令牌化 | 与同角色 chat_rule_width_px 共用 |
| `src/ui/components/ai_panel.py:228` | `12` | AI 消息左 padding | D-E | 令牌化 | spacing_md |
| `src/ui/components/ai_panel.py:230` | `12,24` | 消息底边距/横向错位 | D-E | 令牌化 | spacing_md/xxl |
| `src/ui/components/ai_panel.py:231` | `100` | HTML max-width:100% | L | 保留 | 占满容器的比例结构，不是 100px 或业务上限 |
| `src/ui/components/ai_panel.py:283` | `8` | refresh_theme 聊天 padding | D-E | 令牌化 | 与 :150 相同规则，必须一起改 |
| `src/ui/components/main_workspace.py:134` | `0,0,0,0` | workspace 外边距 | D-E | 令牌化 | spacing_none |
| `src/ui/components/main_workspace.py:135` | `0` | workspace 外间距 | D-E | 令牌化 | spacing_none |
| `src/ui/components/main_workspace.py:256` | `600` | 占位页标题字重 | D-E | 令牌化 | pageTitle 角色正好为 20px/600 |
| `src/ui/components/main_workspace.py:263` | `8` | 占位提示顶部边距 | D-E | 令牌化 | spacing_sm |
| `src/ui/components/main_workspace.py:264` | `4,16,12` | 占位提示 padding/圆角 | D-E | 令牌化 | spacing_xs/lg、radius_lg |
| `src/ui/components/panel_factory.py:49` | `0,0,0,0` | 代理槽无边距 | D-E | 令牌化 | spacing_none；不得引入内层留白 |
| `src/ui/components/panel_factory.py:50` | `0` | 代理槽无间距 | D-E | 令牌化 | spacing_none |
| `src/ui/components/semester_text.py:25` | `1` | active 学期缺 week 时显示第 1 周 | L | 保留并说明 | 一基周编号的显示回退，不是可调学期长度；脏状态正确性未运行验证 |
| `src/ui/components/sidebar.py:50` | `600` | SectionHeader 字重 | D-E | 令牌化 | 复用强调文字角色字重，保持 SIZE_CAPTION |
| `src/ui/components/sidebar.py:51` | `8,16` | 分组标题 padding | D-E | 令牌化 | spacing_sm/lg |
| `src/ui/components/sidebar.py:75` | `36` | 缩进导航的左 padding | D-N | 令牌化 | 提案 `sidebar_nav_indent_px`；不能用同值字号/按钮尺寸 |
| `src/ui/components/sidebar.py:75` | `16` | 非缩进项左 padding | D-E | 令牌化 | spacing_lg |
| `src/ui/components/sidebar.py:76` | `13,12` | 两类导航字号 | D-E | 令牌化 | SIZE_BODY_S、SIZE_CAPTION |
| `src/ui/components/sidebar.py:83` | `500` | 普通导航字重 | D-N | 令牌化 | 提案导航中等字重角色；现有 text_roles 没有 500 |
| `src/ui/components/sidebar.py:84` | `7,7` | 导航上下 padding | D-N | 令牌化 | 提案 `sidebar_nav_pad_v_px`，保留即时切换规格 |
| `src/ui/components/sidebar.py:84` | `16` | 导航右 padding | D-E | 令牌化 | spacing_lg |
| `src/ui/components/sidebar.py:93` | `600` | 激活导航字重 | D-E | 令牌化 | 复用强调文字角色字重 |
| `src/ui/components/sidebar.py:113` | `0,0,0,0` | 分组外边距 | D-E | 令牌化 | spacing_none |
| `src/ui/components/sidebar.py:114` | `0` | 分组外间距 | D-E | 令牌化 | spacing_none |
| `src/ui/components/sidebar.py:123` | `0,0,0,0` | 子导航容器边距 | D-E | 令牌化 | spacing_none |
| `src/ui/components/sidebar.py:124` | `1` | 子导航之间的 1px 空隙 | D-N | 令牌化 | 提案 `sidebar_nav_gap_px`，不是算法边界 |
| `src/ui/components/sidebar.py:179` | `0,20,0,0` | 侧栏顶留白 | D-E | 令牌化 | spacing_none/xl |
| `src/ui/components/sidebar.py:180` | `0` | 侧栏外间距 | D-E | 令牌化 | spacing_none |
| `src/ui/components/sidebar.py:198` | `0,0,0,0` | 底栏边距 | D-E | 令牌化 | spacing_none |
| `src/ui/components/sidebar.py:199` | `0` | 底栏间距 | D-E | 令牌化 | spacing_none |
| `src/ui/components/sidebar.py:237` | `0,16,16,16` | 标题 padding | D-E | 令牌化 | spacing_none/lg |
| `src/ui/components/sidebar.py:242` | `1` | 底栏顶描边 | D-N | 令牌化 | 与共享 border_width_px 同角色 |
| `src/ui/components/sidebar.py:243` | `4` | 底栏顶 padding | D-E | 令牌化 | spacing_xs |

已排除：`ai_panel.py:43–47` 的正则反向引用、`:52` 的切片 2；`:154` 的 stretch=1；`main_workspace.py:374` 的 -1 索引；`panel_factory.py:29–30` 的字符串布尔开关；`refresh_coalescer.py:41–84` 的计数/序号 0/1 与 `singleShot(0)` 的事件队列语义。后者不能改成可配置延迟；这不是漏掉业务超时。

### widgets：审批、API 测试与课程详情

| 文件:行号 | 值（逐次） | 上下文 | 分类 | 建议动作 | 理由/归属 |
|---|---|---|---|---|---|
| `src/ui/widgets/ai_approval_dialog.py:33` | `1000` | `_TICK_MS` 倒计时刷新周期 | B | 保留模块常量 | 已有命名与 ms 单位；属于审批 UI 刷新，不是审批有效期，无需进用户配置 |
| `src/ui/widgets/ai_approval_dialog.py:69` | `600` | 审批 heading 字重 | D-E | 令牌化 | 复用强调文字角色字重 |
| `src/ui/widgets/ai_approval_dialog.py:99` | `1000.0` | 每 tick 毫秒转秒 | L | 保留 | 单位换算常数，不能与刷新周期绑定成同一个业务值 |
| `src/ui/widgets/api_test_dialog.py:43` | `1` | 输入控件边框 | D-N | 令牌化 | 共享 border_width_px，或后续委托输入工厂 |
| `src/ui/widgets/api_test_dialog.py:44` | `4` | 输入圆角 | D-E | 令牌化 | radius_sm；不得无说明改为工厂默认 8px |
| `src/ui/widgets/api_test_dialog.py:45` | `6,10` | 输入 padding | D-N | 令牌化 | 输入控件 padding 语义，保留现有几何 |
| `src/ui/widgets/api_test_dialog.py:51` | `1` | QTextEdit 边框 | D-N | 令牌化 | border_width_px |
| `src/ui/widgets/api_test_dialog.py:52` | `4` | QTextEdit 圆角 | D-E | 令牌化 | radius_sm |
| `src/ui/widgets/api_test_dialog.py:53` | `8` | QTextEdit padding | D-E | 令牌化 | spacing_sm |
| `src/ui/widgets/api_test_dialog.py:61` | `8` | 按钮圆角 | D-E | 令牌化 | radius_md |
| `src/ui/widgets/api_test_dialog.py:62` | `8,16` | 按钮 padding | D-E | 令牌化 | spacing_sm/lg |
| `src/ui/widgets/api_test_dialog.py:64` | `500` | 按钮字重 | D-N | 令牌化 | 提案 medium 文本角色，当前无 500 字重角色 |
| `src/ui/widgets/api_test_dialog.py:75` | `16` | 主布局间距 | D-E | 令牌化 | spacing_lg |
| `src/ui/widgets/api_test_dialog.py:76` | `24,20,24,20` | 主布局边距 | D-E | 令牌化 | spacing_xxl/xl |
| `src/ui/widgets/api_test_dialog.py:90` | `31` | 默认测试纬度字符串 | L | 保留并命名样例可选 | 演示测试点，不是合法纬度上下限；无需进真实位置配置 |
| `src/ui/widgets/api_test_dialog.py:95` | `121` | 默认测试经度字符串 | L | 保留并命名样例可选 | 与默认测试纬度成对的样例，不是业务阈值 |
| `src/ui/widgets/api_test_dialog.py:121` | `600` | 结果标题字重 | D-E | 令牌化 | bodyStrong（14px/600） |
| `src/ui/widgets/api_test_dialog.py:179` | `4` | 金额格式 `.4f` | D-N | 令牌化 | 提案余额展示精度；仅控制显示，不改变服务额度/存储精度；0 回退不计 |
| `src/ui/widgets/course_detail_dialog.py:40` | `8,12,8` | 列表项 padding/圆角 | D-E | 令牌化 | spacing_sm/md、radius_md；与 :154 同改 |
| `src/ui/widgets/course_detail_dialog.py:46` | `16,12,16,16` | 主布局边距 | D-E | 令牌化 | spacing_lg/md |
| `src/ui/widgets/course_detail_dialog.py:50` | `700` | 课程标题字重 | D-N | 令牌化 | 提案课程标题粗体角色；不能悄悄降为现有 600 |
| `src/ui/widgets/course_detail_dialog.py:56` | `6` | tab 纵向 padding | D-N | 令牌化 | 提案 tab_pad_v_px |
| `src/ui/widgets/course_detail_dialog.py:56` | `16` | tab 横向 padding | D-E | 令牌化 | spacing_lg |
| `src/ui/widgets/course_detail_dialog.py:57` | `600` | 激活 tab 字重 | D-E | 令牌化 | 强调文字角色字重 |
| `src/ui/widgets/course_detail_dialog.py:57` | `2` | 激活 tab 下划线 | D-N | 令牌化 | 提案 active_tab_rule_width_px，不按数字等同聊天侧线 |
| `src/ui/widgets/course_detail_dialog.py:63` | `0,8,0,0` | 日程 tab 边距 | D-E | 令牌化 | spacing_none/sm |
| `src/ui/widgets/course_detail_dialog.py:71` | `0,8,0,0` | 作业 tab 边距 | D-E | 令牌化 | spacing_none/sm |
| `src/ui/widgets/course_detail_dialog.py:83` | `8,20` | 关闭按钮圆角/横 padding | D-E | 令牌化 | radius_md、spacing_xl |
| `src/ui/widgets/course_detail_dialog.py:83` | `6` | 关闭按钮纵 padding | D-N | 令牌化 | 按钮 padding 语义，不复用同值 tab token |
| `src/ui/widgets/course_detail_dialog.py:154` | `8,12,8` | refresh_theme 列表样式 | D-E | 令牌化 | 与 :40 同一规则，不漏换主题路径 |

已排除：审批 `:93,:100` 的数值夹取零边界；课程详情 `:105` 的排序下标、`:138` 的 ISO 文本切片 16（总任务书明确排除切片结构用法）。

### widgets：课程表与通用布局

| 文件:行号 | 值（逐次） | 上下文 | 分类 | 建议动作 | 理由/归属 |
|---|---|---|---|---|---|
| `src/ui/widgets/course_table.py:58` | `255` | alpha 浮点转 QColor 通道 | L | 保留 | 8 位通道编码上限，非设计透明度；可复用 color 工具但不进 tokens |
| `src/ui/widgets/course_table.py:61` | `3` | 简写 hex 长度判断 | L | 保留 | #rgb 编码结构 |
| `src/ui/widgets/course_table.py:62` | `2` | 每个 hex 位复制两次 | L | 保留 | #rgb→#rrggbb 编码算法 |
| `src/ui/widgets/course_table.py:65` | `255` | 覆盖 alpha 转通道 | L | 保留 | 同 :58 的颜色编码换算 |
| `src/ui/widgets/course_table.py:86` | `10,7,10,7` | 课程 chip 内容边距 | D-N | 令牌化 | 提案 course_chip_pad_h/v_px，冲突块同规则 |
| `src/ui/widgets/course_table.py:87` | `2` | 课程 chip 文本行间距 | D-N | 令牌化 | 提案 course_chip_gap_px，不是索引 |
| `src/ui/widgets/course_table.py:117` | `1` | 课程 chip 描边 | D-N | 令牌化 | border_width_px |
| `src/ui/widgets/course_table.py:120` | `600` | 课程名字重 | D-E | 令牌化 | 强调文字角色字重，字号保持 |
| `src/ui/widgets/course_table.py:125` | `600` | 提醒徽章字重 | D-E | 令牌化 | 强调文字角色字重 |
| `src/ui/widgets/course_table.py:145` | `10,7,10,7` | 冲突 chip 内容边距 | D-N | 令牌化 | 与 :86 共用 chip padding |
| `src/ui/widgets/course_table.py:146` | `2` | 冲突 chip 文本间距 | D-N | 令牌化 | 与 :87 共用 chip gap |
| `src/ui/widgets/course_table.py:169` | `1` | 冲突 chip 描边 | D-N | 令牌化 | border_width_px |
| `src/ui/widgets/course_table.py:172` | `600` | 冲突标题字重 | D-E | 令牌化 | 强调文字角色字重 |
| `src/ui/widgets/course_table.py:176` | `600` | 冲突课程名字重 | D-E | 令牌化 | 强调文字角色字重 |
| `src/ui/widgets/course_table.py:235` | `96` | DAY_COL_MIN_WIDTH | D-N | 令牌化 | 已命名但仍为设计值；提案 course_day_col_min_width_px |
| `src/ui/widgets/course_table.py:236` | `56` | ROW_MIN_HEIGHT | D-N | 令牌化 | 提案 course_row_min_height_px；card_min_height_lg=56 语义不同，不直接借用 |
| `src/ui/widgets/course_table.py:264` | `5` | 默认 period_count | B | 复用模型常量 | 已核对 src/models/semester.py:25 的 DEFAULT_PERIOD_COUNT=5；course_panel.py:95 显式传模型节次。PERIOD_TIMES 在 course.py:25–32 有 6 组，不能按长度替换该默认；不新增用户配置 |
| `src/ui/widgets/course_table.py:269` | `7` | 周视图列数 | L | 保留 | 一周七天的日历结构，非可调业务配额 |
| `src/ui/widgets/course_table.py:319` | `0` | 表格单元 padding 清零 | D-E | 令牌化 | spacing_none |
| `src/ui/widgets/course_table.py:321` | `1` | 单元格底线 | D-N | 令牌化 | border_width_px |
| `src/ui/widgets/course_table.py:327` | `1` | 行头右线 | D-N | 令牌化 | border_width_px |
| `src/ui/widgets/course_table.py:328` | `1` | 行头底线 | D-N | 令牌化 | border_width_px |
| `src/ui/widgets/course_table.py:331` | `400` | 行头普通字重 | D-E | 令牌化 | 普通文字角色字重，保持 SIZE_TINY |
| `src/ui/widgets/course_table.py:346` | `7` | 高亮今日表头的列遍历 | L | 保留 | 日历结构；可由 DAY_LABELS 长度推导以表达关联 |
| `src/ui/widgets/course_table.py:404` | `6` | 星期零基最大下标 | L | 保留 | 与七日结构关联，不作为业务阈值 |
| `src/ui/widgets/course_table.py:527` | `7` | 绘制每日事项列 | L | 保留 | 同七日结构 |
| `src/ui/widgets/course_table.py:534` | `8,8` | 事项标签左右边距 | D-E | 令牌化 | spacing_sm |
| `src/ui/widgets/course_table.py:534` | `6,6` | 事项标签上下边距 | D-N | 令牌化 | 提案 course_marker_pad_v_px，独立于输入框 6px |
| `src/ui/widgets/dialog_shell.py:40` | `0.85` | MAX_HEIGHT_RATIO 屏幕限高比例 | D-N | 令牌化 | 提案 dialog_max_height_ratio；虽已常量化，仍属布局设计 |
| `src/ui/widgets/dialog_shell.py:64` | `8` | 滚动 body 间距 | D-E | 令牌化 | spacing_sm |
| `src/ui/widgets/dialog_shell.py:65` | `0,0,0,0` | 滚动 body 边距 | D-E | 令牌化 | spacing_none |
| `src/ui/widgets/dialog_shell.py:78` | `1` | 列表描边 | D-N | 令牌化 | border_width_px |
| `src/ui/widgets/dialog_shell.py:81` | `88` | form_row 默认标签宽度 | D-N | 令牌化 | 提案 form_label_min_width_px；已有 input_width_md=80 不能替代 |
| `src/ui/widgets/dialog_shell.py:102` | `0,0,0,0` | form_row 外边距 | D-E | 令牌化 | spacing_none |
| `src/ui/widgets/dialog_shell.py:103` | `8` | form_row 标签与字段间距 | D-E | 令牌化 | spacing_sm |
| `src/ui/widgets/dialog_shell.py:123` | `0,0,0,0` | action_row 外边距 | D-E | 令牌化 | spacing_none |
| `src/ui/widgets/dialog_shell.py:142` | `360` | DialogShell 默认最小宽度 | D-N | 令牌化 | 提案 dialog_default_min_width_px；weather_dialog_min_width/about_width 的同值不等义 |
| `src/ui/widgets/dialog_shell.py:149` | `20,16,20,16` | 弹窗外边距 | D-E | 令牌化 | spacing_xl/lg |
| `src/ui/widgets/dialog_shell.py:150` | `10` | 弹窗外间距 | D-N | 令牌化 | 提案 dialog_section_gap_px |
| `src/ui/widgets/empty_state.py:36` | `8` | 空态布局间距 | D-E | 令牌化 | spacing_sm |
| `src/ui/widgets/empty_state.py:41` | `600` | 空态标题字重 | D-E | 令牌化 | pageTitle（20px/600） |
| `src/ui/widgets/empty_state.py:49` | `2` | 固定正文宽度扣两侧边距 | L | 保留 | 左右两侧的几何关系；间距本身已引用 token |
| `src/ui/widgets/flow_grid.py:18` | `210` | DEFAULT_MIN_ITEM_WIDTH | D-N | 令牌化 | 提案 flow_item_min_width_px；自适应卡片的设计下限 |
| `src/ui/widgets/flow_grid.py:27` | `12` | FlowGrid 默认间距 | D-E | 令牌化 | spacing_md；业务调用方仍能覆盖 |

课程表 `_rgba:56–57` 的分组 1 排除，2/3/4 仍以 L 保守列入后补表；`:60` 切片及其余单元索引/一基转换/跨度 0/1 不计。`flow_grid.py:44–68` 的列数夹取、坐标初始化、取模、下标均为结构性 0/1，不计。`email_test_worker.py:15–29` 实际调用邮件服务，无数字字面量；文档提及的 10 秒不是该文件的新候选。`menu.py:32–91` 只有命名枚举、坐标方法及样式工厂，无候选数字。

### widgets：提示条与自绘按钮/输入

| 文件:行号 | 值（逐次） | 上下文 | 分类 | 建议动作 | 理由/归属 |
|---|---|---|---|---|---|
| `src/ui/widgets/hint_bar.py:22` | `2000` | BLINK_INTERVAL_MS 提示闪烁周期 | D-N | 令牌化 | 提案 motion.hint_blink_interval_ms；维持低频闪烁，不合并/删除托盘闪烁 |
| `src/ui/widgets/hint_bar.py:24` | `60_000` | REFRESH_INTERVAL_MS 提示重算周期 | B | 保留模块常量 | 已有名称和 ms 单位；归提示调度模块，不是展示动画，无需显示在设置界面 |
| `src/ui/widgets/hint_bar.py:36` | `6` | 提示 chip 流式间距 | D-N | 令牌化 | 提案 hint_chip_gap_px，保持现有布局密度 |
| `src/ui/widgets/hint_bar.py:83` | `8,4` | chip 圆角/垂直 padding | D-E | 令牌化 | radius_md、spacing_xs |
| `src/ui/widgets/hint_bar.py:83` | `10` | chip 横向 padding | D-N | 令牌化 | 提案 hint_chip_pad_h_px |
| `src/ui/widgets/hint_bar.py:90` | `1` | 闪烁态描边 | D-N | 令牌化 | border_width_px；亮暗半周尺寸必须一致 |
| `src/ui/widgets/hint_bar.py:91` | `8,4` | 闪烁态圆角/纵 padding | D-E | 令牌化 | 与 :83 共用 |
| `src/ui/widgets/hint_bar.py:91` | `10` | 闪烁态横 padding | D-N | 令牌化 | 与 :83 共用，不改变闪烁几何 |
| `src/ui/widgets/hint_bar.py:99` | `24` | _wrap_text 硬折行字符上限 | D-N | 令牌化 | 提案 hint_wrap_chars；是排版阈值，不是业务字符校验 |
| `src/ui/widgets/hint_bar.py:102` | `2` | 双破折号后有无剩余文本 | L | 保留 | 分隔符「——」长度；可用 len(separator) 表意 |
| `src/ui/widgets/hint_bar.py:103` | `2,2` | 保留完整双破折号的切分偏移 | L | 保留 | 同分隔符长度，不改成视觉 spacing |
| `src/ui/widgets/hint_bar.py:104` | `24,24` | 两半文本按显示阈值切分 | D-N | 令牌化 | 与 :99 必须共用 hint_wrap_chars；不是无语义下标，故纳入 |
| `src/ui/widgets/rounded_button.py:56` | `3,8` | hex 色值正则长度范围 | L | 保留 | 色值语法而非设计尺寸；字符类 0–9 的字形范围不另计 |
| `src/ui/widgets/rounded_button.py:77` | `2` | paint_focus_ring 描边宽度 | D-N | 令牌化 | 提案 focus_ring_width_px；键盘可见性必须保留 |
| `src/ui/widgets/rounded_button.py:175` | `0,0,0,0` | _state_fill 无底色时透明 QColor | D-X | 改用透明语义枚举 | 使用 Qt.GlobalColor.transparent 表达透明回退；不需四个独立色值 token，运行兼容待验证 |
| `src/ui/widgets/rounded_button.py:208` | `1,1,-2,-2` | 焦点环内缩矩形 | D-N | 令牌化后推导 | 从焦点描边宽度推导内缩，保持现有边界；不要独立命名 VALUE_2 |

`rounded_button.py:52–65,:128–129` 的分组引用与替换次数 1 排除；`:179,:192` 及 `rounded_input.py:35` 的 0/−1 属于 QRect 包含边界的像素对齐，保留结构关系。`rounded_input.py` 的圆角已走 RADIUS、外观工厂已委托 theme，无需要新增的数字候选；不要把它改回原生方框。

### widgets：日程辅助模块

| 文件:行号 | 值（逐次） | 上下文 | 分类 | 建议动作 | 理由/归属 |
|---|---|---|---|---|---|
| `src/ui/widgets/schedule_actions.py:142` | `8` | 时间输入圆角 | D-E | 令牌化 | radius_md |
| `src/ui/widgets/schedule_actions.py:142` | `6,10` | 时间输入 padding | D-N | 令牌化 | 提案日期时间输入 padding；不因同值就并入提示 chip |
| `src/ui/widgets/schedule_actions.py:144` | `8,600` | 按钮圆角/字重 | D-E | 令牌化 | radius_md、强调文字角色字重 |
| `src/ui/widgets/schedule_actions.py:144` | `6,18` | 按钮 padding | D-N | 令牌化 | 提案提醒弹窗按钮 padding；18 的字号 token 与 padding 不同义 |
| `src/ui/widgets/schedule_actions.py:145` | `0.9` | QPushButton:hover opacity | D-X | 候选删除，先验证效果 | 属性适用性和实际渲染效果未验证；本次不联网查 Qt 文档。先与 action_row 的按钮工厂核对，不新建不明语义 token，也不能借用 switch_fade_from |
| `src/ui/widgets/schedule_actions.py:148` | `12` | 弹窗布局间距 | D-E | 令牌化 | spacing_md |
| `src/ui/widgets/schedule_actions.py:177` | `30` | 同日/异常日期默认 30 分钟后提醒 | B | 抽模块常量 | 提案 DEFAULT_NOTIFY_DELAY_MIN，留 schedule_actions；与习惯时长 30 分钟不同规则 |
| `src/ui/widgets/schedule_actions.py:179` | `8,0,0` | 未来日期默认 T08:00:00（时/分/秒） | B | 抽模块常量 | 提案 DEFAULT_FUTURE_NOTIFY_TIME，留 schedule_actions；默认不进设置，[dev] 非必要 |
| `src/ui/widgets/schedule_filter.py:56` | `0,0,0,0` | 分类控件外边距 | D-E | 令牌化 | spacing_none |
| `src/ui/widgets/schedule_filter.py:57` | `4` | 分段按钮间距 | D-E | 令牌化 | spacing_xs |
| `src/ui/widgets/schedule_filter.py:94` | `8,4,12` | 分段按钮圆角/padding | D-E | 令牌化 | radius_md、spacing_xs/md |
| `src/ui/widgets/schedule_focus.py:13` | `3` | _HABIT_PREVIEW_LIMIT 名称预览数 | D-N | 令牌化 | 提案 focus_habit_preview_count；纯展示截断，不限制真实习惯数 |
| `src/ui/widgets/schedule_focus.py:35` | `0,0,0,0` | 主页聚焦卡外边距 | D-E | 令牌化 | spacing_none |
| `src/ui/widgets/schedule_slots.py:60` | `60` | 时段开始小时转分钟 | L | 保留 | 时间单位换算；切片 2/3 不计 |
| `src/ui/widgets/schedule_slots.py:61` | `60` | 时段结束小时转分钟 | L | 保留 | 同上 |
| `src/ui/widgets/schedule_slots.py:76` | `60` | 习惯提醒小时转分钟 | L | 保留 | 同上，不进配置 |
| `src/ui/widgets/schedule_slots.py:85` | `30` | 习惯 duration_minutes 缺省 | B | 上移/复用模型常量 | 与 src/models/habit.py:65 的默认时长同规则；由习惯模型提供唯一真值 |
| `src/ui/widgets/schedule_snapshot.py:18` | `1` | build_snapshot 默认天数 | B | 保留参数缺省 | 默认单日快照，调用方可显式覆盖；不是最大安排天数，无需用户设置 |
| `src/ui/widgets/schedule_snapshot.py:43` | `9999` | 无截止任务排序到最后的字符串哨兵 | L | 保留并说明 | 词典序排序哨兵，不是年份配置；不代表合法日期上限 |
| `src/ui/widgets/schedule_snapshot.py:43` | `20` | DDL 快照条数上限 | B | 抽模块常量 | 提案 SNAPSHOT_DDL_LIMIT，归快照/上下文预算；必要时才进 settings.ini [dev]，不进用户设置 UI |
| `src/ui/widgets/schedule_snapshot.py:110` | `30` | 快照中的习惯默认时长 | B | 复用模型常量 | 与 habit.py:65、schedule_slots.py:85 同改；不与提醒延迟合并 |

日程辅助模块的零基/一基时段、合法性零边界、单项删改结果 >0、快照的 ISO 字符串切片 16、安排指令列表的 1–6 文本编号，均按结构用途排除。时间字符串的 08/00/00 按 3 个数字片段计，但建议抽取的是一个完整默认时间，不能拆成三个配置键。

### widgets：日程视图、学期弹窗、开关

| 文件:行号 | 值（逐次） | 上下文 | 分类 | 建议动作 | 理由/归属 |
|---|---|---|---|---|---|
| `src/ui/widgets/schedule_view.py:97` | `8` | 次级按钮圆角 | D-E | 令牌化 | radius_md |
| `src/ui/widgets/schedule_view.py:97` | `3,10` | 次级按钮 padding | D-N | 令牌化 | 提案 schedule_toolbar_button_pad_v/h_px；三处样式同改 |
| `src/ui/widgets/schedule_view.py:117` | `0,0,0,0` | 根布局边距 | D-E | 令牌化 | spacing_none |
| `src/ui/widgets/schedule_view.py:118` | `0` | 根布局间距 | D-E | 令牌化 | spacing_none |
| `src/ui/widgets/schedule_view.py:129` | `16,8,16,8` | 工具栏边距 | D-E | 令牌化 | spacing_lg/sm |
| `src/ui/widgets/schedule_view.py:130` | `6` | 工具栏上下行间距 | D-N | 令牌化 | 提案 schedule_toolbar_row_gap_px |
| `src/ui/widgets/schedule_view.py:132` | `6` | 工具栏第一行间距 | D-N | 令牌化 | 提案 schedule_toolbar_item_gap_px，与上一条按用途区分 |
| `src/ui/widgets/schedule_view.py:134` | `6` | 工具栏第二行间距 | D-N | 令牌化 | 与 :132 共用 item gap |
| `src/ui/widgets/schedule_view.py:140` | `600` | pageTitle 后重复指定字重 | D-X | 删除重复字重声明 | :139 已用 font("pageTitle")，真值角色为 20px/600；保留 border:none，删除仅限重复属性 |
| `src/ui/widgets/schedule_view.py:174` | `100` | 日期标签最小宽度 | D-N | 令牌化 | 提案 schedule_date_min_width_px；input_width_lg/list_max_height 的同值不等义 |
| `src/ui/widgets/schedule_view.py:193` | `16,8,16,16` | 日程内容边距 | D-E | 令牌化 | spacing_lg/sm |
| `src/ui/widgets/schedule_view.py:194` | `12` | 时段卡片间距 | D-E | 令牌化 | spacing_md |
| `src/ui/widgets/schedule_view.py:231` | `8` | 激活模式按钮圆角 | D-E | 令牌化 | radius_md |
| `src/ui/widgets/schedule_view.py:231` | `3,10` | 激活模式按钮 padding | D-N | 令牌化 | 与 :97 共用 toolbar button padding |
| `src/ui/widgets/schedule_view.py:232` | `600` | 激活模式按钮字重 | D-E | 令牌化 | 强调文字角色字重 |
| `src/ui/widgets/schedule_view.py:237` | `8` | 空闲模式按钮圆角 | D-E | 令牌化 | radius_md |
| `src/ui/widgets/schedule_view.py:237` | `3,10` | 空闲模式按钮 padding | D-N | 令牌化 | 与 :97/:231 共用同一按钮规格 |
| `src/ui/widgets/schedule_view.py:274` | `60` | 当前时间小时转分钟 | L | 保留 | 单位换算 |
| `src/ui/widgets/schedule_view.py:306` | `60` | DDL 小时转分钟 | L | 保留 | 单位换算 |
| `src/ui/widgets/schedule_view.py:309` | `60` | 第一时段开始时刻转分钟 | L | 保留 | 单位换算；下标/时间切片另排除 |
| `src/ui/widgets/schedule_view.py:318` | `4,0` | 空时段文字 padding | D-E | 令牌化 | spacing_xs/none |
| `src/ui/widgets/schedule_view.py:327` | `600` | 撞课提醒字重 | D-E | 令牌化 | 强调文字角色字重 |
| `src/ui/widgets/schedule_view.py:328` | `2` | 撞课提醒纵 padding | D-N | 令牌化 | 提案 schedule_conflict_pad_v_px，非描边宽度 |
| `src/ui/widgets/schedule_view.py:328` | `0` | 撞课提醒横 padding | D-E | 令牌化 | spacing_none |
| `src/ui/widgets/schedule_view.py:346` | `16,12,16,8` | 时段卡片边距 | D-E | 令牌化 | spacing_lg/md/sm |
| `src/ui/widgets/schedule_view.py:347` | `8` | 时段卡片内间距 | D-E | 令牌化 | spacing_sm |
| `src/ui/widgets/schedule_view.py:350` | `6` | 时段卡片头部间距 | D-N | 令牌化 | 提案 schedule_slot_header_gap_px |
| `src/ui/widgets/schedule_view.py:357` | `600` | 时段时间标题字重 | D-E | 令牌化 | sectionTitle（16px/600） |
| `src/ui/widgets/schedule_view.py:388` | `12,8,12,8` | 课程内卡边距 | D-E | 令牌化 | spacing_md/sm |
| `src/ui/widgets/schedule_view.py:389` | `4` | 课程内卡间距 | D-E | 令牌化 | spacing_xs |
| `src/ui/widgets/schedule_view.py:391` | `600` | 课程名字重 | D-E | 令牌化 | 强调文字角色字重，保持 SIZE_BODY_S |
| `src/ui/widgets/schedule_view.py:402` | `600` | 课程备注字重 | D-E | 令牌化 | sectionTitle 的字重规格 |
| `src/ui/widgets/schedule_view.py:414` | `12,8,12,8` | 计划内卡边距 | D-E | 令牌化 | spacing_md/sm，与其他 item 卡同规则 |
| `src/ui/widgets/schedule_view.py:415` | `4` | 计划内卡间距 | D-E | 令牌化 | spacing_xs |
| `src/ui/widgets/schedule_view.py:422` | `600` | 计划标题字重 | D-E | 令牌化 | 强调文字角色字重 |
| `src/ui/widgets/schedule_view.py:440` | `12,8,12,8` | 习惯内卡边距 | D-E | 令牌化 | spacing_md/sm |
| `src/ui/widgets/schedule_view.py:441` | `4` | 习惯内卡间距 | D-E | 令牌化 | spacing_xs |
| `src/ui/widgets/schedule_view.py:444` | `30` | 缺 duration 的习惯显示时长 | B | 复用模型常量 | 与 habit.py:65、slots.py:85、snapshot.py:110 同规则 |
| `src/ui/widgets/schedule_view.py:466` | `600,0` | DDL 文字字重/横 padding | D-E | 令牌化 | 强调文字角色字重、spacing_none |
| `src/ui/widgets/schedule_view.py:466` | `6` | DDL 纵 padding | D-N | 令牌化 | 提案 schedule_ddl_pad_v_px，保持标签高度 |
| `src/ui/widgets/semester_dialog.py:47` | `460` | WIDTH 学期弹窗宽度 | D-N | 令牌化 | 提案 semester_dialog_min_width_px；当前真值无 460px 弹窗键 |
| `src/ui/widgets/semester_dialog.py:61` | `20,20,20,16` | 弹窗外边距 | D-E | 令牌化 | spacing_xl/lg |
| `src/ui/widgets/semester_dialog.py:62` | `12` | 弹窗节间距 | D-E | 令牌化 | spacing_md |
| `src/ui/widgets/semester_dialog.py:86` | `8` | 切换学期行间距 | D-E | 令牌化 | spacing_sm |
| `src/ui/widgets/semester_dialog.py:108` | `0` | 允许考试周为 0 的下界 | B | 对齐模型语义常量 | 零考试周是领域规则，不按算法零边界漏掉；归 semester 模型，无需独立用户设置 |
| `src/ui/widgets/semester_dialog.py:148` | `600,4` | 分区标题字重/上边距 | D-E | 令牌化 | sectionTitle（16px/600）、spacing_xs |
| `src/ui/widgets/semester_dialog.py:170` | `600` | 学期状态强调字重 | D-E | 令牌化 | 强调文字角色字重 |
| `src/ui/widgets/semester_dialog.py:203` | `3,3` | 超范围课程名最多预览 3 个 | D-N | 令牌化 | 提案 semester_issue_preview_count；两个位置同改，不限制真实课程数量 |
| `src/ui/widgets/toggle_switch.py:68` | `2` | 轨道半径=h/2 | L | 保留 | 直径转半径的几何关系 |
| `src/ui/widgets/toggle_switch.py:69` | `4` | 滑块直径比轨道高小 4px | D-N | 令牌化后推导 | 提案 toggle_knob_inset_px=2，直径扣 2×inset；不要直接把 4 换 spacing_xs |
| `src/ui/widgets/toggle_switch.py:70` | `2,2` | 滑块左右内缩 | D-N | 令牌化 | 与 :69 的 inset 同规则 |
| `src/ui/widgets/toggle_switch.py:78` | `2` | 滑块顶部内缩 | D-N | 令牌化 | 与左右内缩同规则 |
| `src/ui/widgets/toggle_switch.py:83` | `2` | 开关焦点描边宽度 | D-N | 令牌化 | 可与 rounded_button 的 focus_ring_width_px 共用，需核对两族焦点语义 |
| `src/ui/widgets/toggle_switch.py:84` | `1,1,2,2,2,2` | 焦点环内缩和可绘制直径扣减 | D-N | 令牌化后推导 | 从焦点描边宽度推导边界；这六处是几何偏移，另两个除数 2 不计入本行 |
| `src/ui/widgets/toggle_switch.py:84` | `2,2` | 焦点圆角的两个直径/2 | L | 保留 | 两个除数是几何结构，不与 inset 绑定成同一 token |

日程视图 `:52–85` 的指纹缺值、ISO 切片、计数 1，`:115,:158,:187,:215,:257–265` 的状态/索引/单日导航、`:279,:295,:310,:324,:339,:505,:508,:563,:672` 的时段与日历边界均排除。开关 `:75` 的 (0,0) 为绘制坐标原点，排除；宽高已由 TOGGLE_W/H 引用 controls，但内部滑块/焦点内缩仍有独立设计数字，不能据注释声称“全部已令牌化”。

### widgets：天气详情与 Web 原型

| 文件:行号 | 值（逐次） | 上下文 | 分类 | 建议动作 | 理由/归属 |
|---|---|---|---|---|---|
| `src/ui/widgets/weather_dialog.py:45` | `20,20,20,20` | 天气弹窗外边距 | D-E | 令牌化 | spacing_xl |
| `src/ui/widgets/weather_dialog.py:46` | `16` | 天气弹窗节间距 | D-E | 令牌化 | spacing_lg |
| `src/ui/widgets/weather_dialog.py:76` | `700` | 当前天气标题字重 | D-N | 令牌化 | 提案天气粗体标题角色；保留 700，不自动降为 600 |
| `src/ui/widgets/weather_dialog.py:81` | `8` | 更新时间左边距 | D-E | 令牌化 | spacing_sm |
| `src/ui/widgets/weather_dialog.py:92` | `4` | 刷新按钮圆角 | D-E | 令牌化 | radius_sm |
| `src/ui/widgets/weather_dialog.py:93` | `6` | 刷新按钮纵 padding | D-N | 令牌化 | 提案 weather_refresh_pad_v_px |
| `src/ui/widgets/weather_dialog.py:93` | `16` | 刷新按钮横 padding | D-E | 令牌化 | spacing_lg |
| `src/ui/widgets/weather_dialog.py:116` | `8` | 当前天气卡内间距 | D-E | 令牌化 | spacing_sm |
| `src/ui/widgets/weather_dialog.py:120` | `700` | 温度字重 | D-N | 令牌化 | 天气温度粗体角色，与标题是否共用按规则判断 |
| `src/ui/widgets/weather_dialog.py:129` | `16` | 湿度/风况间距 | D-E | 令牌化 | spacing_lg |
| `src/ui/widgets/weather_dialog.py:145` | `600` | 预报标题字重 | D-E | 令牌化 | 强调文字角色字重，保持 SIZE_BODY_M |
| `src/ui/widgets/weather_dialog.py:146` | `2` | 预报标题插入位置 | L | 保留 | 布局顺序下标，不是像素规格 |
| `src/ui/widgets/weather_dialog.py:154` | `3` | 错误提示插入位置 | L | 保留 | 布局顺序结构 |
| `src/ui/widgets/weather_dialog.py:161` | `4` | 空态插入位置 | L | 保留 | 布局顺序结构 |
| `src/ui/widgets/weather_dialog.py:167` | `3` | 预先构建 3 个预报展示行 | D-N | 令牌化 | 提案 weather_forecast_row_count；这里只约束展示，不能据此改变服务抓取跨度 |
| `src/ui/widgets/weather_dialog.py:169` | `12` | 预报行内间距 | D-E | 令牌化 | spacing_md |
| `src/ui/widgets/weather_dialog.py:197` | `5` | 预报行插入的起始偏移 | L | 保留并说明 | 前面固定五个布局条目的顺序关系；可由现有 count 表意，非配置 |
| `src/ui/widgets/weather_dialog.py:263` | `0` | 缺失降水数据默认字符串 "0" | L | 保留 | 无雨/缺值回退，未引入可调降水阈值 |
| `src/ui/widgets/weather_dialog.py:265` | `0` | 降水量 >0 时显示雨量 | L | 保留 | 零降水物理边界；若改成“明显降水”才是新业务规则 |
| `src/ui/widgets/week_web_prototype.py:27` | `3` | parents[3] 定位仓库根 | L | 保留 | 目录结构下标；路径迁移时改路径定位，不抽业务配置 |
| `src/ui/widgets/week_web_prototype.py:98` | `8` | range(1,8) 构建一周数据 | L | 保留 | Python 半开区间上界，代表七天；结构 1 不计 |
| `src/ui/widgets/week_web_prototype.py:107` | `8` | range(1,8) 输出一周列表 | L | 保留 | 同日历结构 |
| `src/ui/widgets/week_web_prototype.py:133` | `1,2,3,4` | _DAY_KEYS 的周一至周四编号 | L | 保留 | 日历枚举键；保守列入一基编号 1，不是可调业务阈值 |
| `src/ui/widgets/week_web_prototype.py:134` | `5,6,7` | _DAY_KEYS 的周五至周日编号 | L | 保留 | 同日历枚举 |
| `src/ui/widgets/week_web_prototype.py:156` | `0` | Web body margin 清零 | D-E | 令牌化 | spacing_none，以 CSS 变量注入 |
| `src/ui/widgets/week_web_prototype.py:158` | `8,16` | Web header padding | D-E | 令牌化 | spacing_sm/lg |
| `src/ui/widgets/week_web_prototype.py:159` | `100` | table width:100% | L | 保留 | 占满父容器的结构比例 |
| `src/ui/widgets/week_web_prototype.py:160` | `1` | Web 表格描边 | D-N | 令牌化 | border_width_px，通过跨栈设计数据注入 |
| `src/ui/widgets/week_web_prototype.py:160` | `4` | Web 单元格纵 padding | D-E | 令牌化 | spacing_xs |
| `src/ui/widgets/week_web_prototype.py:160` | `6` | Web 单元格横 padding | D-N | 令牌化 | 提案 web_week_cell_pad_h_px |
| `src/ui/widgets/week_web_prototype.py:162` | `600` | Web 表头字重 | D-E | 令牌化 | 共享强调文字角色字重，不复制第二套值 |
| `src/ui/widgets/week_web_prototype.py:163` | `6` | Web slot 圆角 | D-N | 令牌化 | 提案 web_week_slot_radius_px；现有 radius 4/8/12，不取相邻值替换 |
| `src/ui/widgets/week_web_prototype.py:164` | `4,0` | Web slot 纵 padding/横 margin | D-E | 令牌化 | spacing_xs/none |
| `src/ui/widgets/week_web_prototype.py:164` | `6,2` | Web slot 横 padding/纵 margin | D-N | 令牌化 | 提案 web_week_slot_pad_h_px、web_week_slot_gap_px；两种职责分开 |
| `src/ui/widgets/week_web_prototype.py:165` | `600` | Web slot 标题字重 | D-E | 令牌化 | 共享强调文字角色字重 |
| `src/ui/widgets/week_web_prototype.py:167` | `3` | Web 冲突左侧色条宽度 | D-N | 令牌化 | 提案 web_week_conflict_rule_width_px，非 padding |

Web 原型声明仍用 Qt 周视图，见 `week_web_prototype.py:3`；当前跨栈数据只返回 colors/sizes/font，见 `:30–35`，故 spacing/radius/weight 的迁移必须扩展该只读传参数据与 CSS 变量，而不是只换几个字符串。`:32,:148,:153` 的 utf-8 是编码名，`:77` 的 \\u003c 是字符转义，`:50–52` 是文档样例，均不计；模板脚本 `:173–219` 无数字字面量。

### 保守保留的正则分组结构数字

| 文件:行号 | 值（逐次） | 上下文 | 分类 | 建议动作 | 理由/归属 |
|---|---|---|---|---|---|
| `src/ui/widgets/course_table.py:56` | `2,3` | rgba 的绿色/蓝色捕获组 | L | 保留 | 正则捕获结构；组 1 按结构零一排除 |
| `src/ui/widgets/course_table.py:57` | `4` | rgba 的 alpha 捕获组 | L | 保留 | 正则捕获结构，不是透明度值 |

## 统计

下表按数字出现次数计，明细共 **257 行、411 个数字出现**。同一行重复数字逐次计；默认时间字符串中的时/分/秒计 3 次。不是 411 个不同值，也不是要新增 411 个 token。带数字的注释、样例、编码名及明确列明的结构用途不纳入。

| 目录 | D-E 已有 token | D-N 需新增 token | D-X 建议删除 | B 业务阈值 | L 局部字面量 | 合计 |
|---|---|---|---|---|---|---|
| `src/ui/components/` | 79 | 13 | 0 | 0 | 2 | 94 |
| `src/ui/widgets/` | 161 | 90 | 6 | 13 | 47 | 317 |
| 合计 | **240** | **103** | **6** | **13** | **49** | **411** |

三大类：设计值 **349**（已有 240、需新增 103、建议删除 6），业务阈值 **13**，局部字面量 **49**。D-N 计的是待收敛的出现次数，多个出现可归同一语义 token；D-X 包含待验证的删除建议，不能据统计直接批量删除。

| 文件 | 方法数 | D-E | D-N | D-X | B | L | 合计 |
|---|---|---|---|---|---|---|---|
| `src/ui/components/__init__.py` | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `src/ui/components/ai_panel.py` | 16 | 32 | 7 | 0 | 0 | 1 | 40 |
| `src/ui/components/click_label.py` | 2 | 0 | 0 | 0 | 0 | 0 | 0 |
| `src/ui/components/main_workspace.py` | 21 | 10 | 0 | 0 | 0 | 0 | 10 |
| `src/ui/components/panel_factory.py` | 8 | 5 | 0 | 0 | 0 | 0 | 5 |
| `src/ui/components/refresh_coalescer.py` | 6 | 0 | 0 | 0 | 0 | 0 | 0 |
| `src/ui/components/semester_text.py` | 2 | 0 | 0 | 0 | 0 | 1 | 1 |
| `src/ui/components/sidebar.py` | 18 | 32 | 6 | 0 | 0 | 0 | 38 |
| `src/ui/widgets/__init__.py` | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `src/ui/widgets/ai_approval_dialog.py` | 15 | 1 | 0 | 0 | 1 | 1 | 3 |
| `src/ui/widgets/api_test_dialog.py` | 6 | 12 | 6 | 0 | 0 | 2 | 20 |
| `src/ui/widgets/course_detail_dialog.py` | 6 | 22 | 4 | 0 | 0 | 0 | 26 |
| `src/ui/widgets/course_table.py` | 31 | 8 | 19 | 0 | 1 | 11 | 39 |
| `src/ui/widgets/dialog_shell.py` | 8 | 18 | 5 | 0 | 0 | 0 | 23 |
| `src/ui/widgets/email_test_worker.py` | 2 | 0 | 0 | 0 | 0 | 0 | 0 |
| `src/ui/widgets/empty_state.py` | 1 | 2 | 0 | 0 | 0 | 1 | 3 |
| `src/ui/widgets/flow_grid.py` | 12 | 1 | 1 | 0 | 0 | 0 | 2 |
| `src/ui/widgets/hint_bar.py` | 9 | 4 | 8 | 0 | 1 | 3 | 16 |
| `src/ui/widgets/menu.py` | 6 | 0 | 0 | 0 | 0 | 0 | 0 |
| `src/ui/widgets/rounded_button.py` | 10 | 0 | 5 | 4 | 0 | 2 | 11 |
| `src/ui/widgets/rounded_input.py` | 5 | 0 | 0 | 0 | 0 | 0 | 0 |
| `src/ui/widgets/schedule_actions.py` | 9 | 4 | 4 | 1 | 4 | 0 | 13 |
| `src/ui/widgets/schedule_filter.py` | 6 | 8 | 0 | 0 | 0 | 0 | 8 |
| `src/ui/widgets/schedule_focus.py` | 5 | 4 | 1 | 0 | 0 | 0 | 5 |
| `src/ui/widgets/schedule_slots.py` | 4 | 0 | 0 | 0 | 1 | 3 | 4 |
| `src/ui/widgets/schedule_snapshot.py` | 10 | 0 | 0 | 0 | 3 | 1 | 4 |
| `src/ui/widgets/schedule_view.py` | 36 | 48 | 13 | 1 | 1 | 3 | 66 |
| `src/ui/widgets/semester_dialog.py` | 14 | 9 | 3 | 0 | 1 | 0 | 13 |
| `src/ui/widgets/toggle_switch.py` | 7 | 0 | 11 | 0 | 0 | 3 | 14 |
| `src/ui/widgets/weather_dialog.py` | 12 | 12 | 4 | 0 | 0 | 6 | 22 |
| `src/ui/widgets/week_web_prototype.py` | 11 | 8 | 6 | 0 | 0 | 11 | 25 |
| 合计 | **298** | **240** | **103** | **6** | **13** | **49** | **411** |

## 业务阈值的归属与配置边界

| 规则 | 当前证据 | 建议唯一真值/动作 | 配置归属 |
|---|---|---|---|
| 审批倒计时刷新 1000ms | `ai_approval_dialog.py:33,61,99` | 保留现有 _TICK_MS；1000.0 是单位换算，另算局部常数 | 本 UI 模块；不放用户设置，也不等同 DEFAULT_TIMEOUT_S |
| 提示重算 60000ms | `hint_bar.py:24,45–47` | 保留 REFRESH_INTERVAL_MS；仅有实际调试需求时才提取调度配置 | 本提示模块；可选 [dev]，默认不新增配置 |
| 课表默认节次 5 | `course_table.py:264`；`src/models/semester.py:25` | 直接复用 DEFAULT_PERIOD_COUNT，保持 5；调用方见 `src/ui/panels/course_panel.py:95` | 学期模型所属模块，不复制到 UI 配置 |
| 习惯缺省时长 30 分钟 | `schedule_slots.py:85`、`schedule_snapshot.py:110`、`schedule_view.py:444`；`src/models/habit.py:65` | 由习惯模型提供 DEFAULT_HABIT_DURATION_MIN，三个 UI 消费点共用 | 模型共享常量；不把“缺字段回退”当成修改既有习惯的数据迁移 |
| 提醒默认延迟 30 分钟/未来日 08:00:00 | `schedule_actions.py:177–181` | 两个模块常量 DEFAULT_NOTIFY_DELAY_MIN / DEFAULT_FUTURE_NOTIFY_TIME；与习惯时长分离 | 本动作模块；不默认扩展设置 UI |
| 默认单日快照 | `schedule_snapshot.py:18,29–34` | 保留显式 days=1 参数，调用方按需覆盖 | 函数 API 缺省；不新增全局配置 |
| 快照 DDL 上限 20 | `schedule_snapshot.py:42–44` | SNAPSHOT_DDL_LIMIT；保留截断提示及排序 | 快照/上下文预算模块；若需调参可选 settings.ini [dev]，不显示在用户设置 UI |
| 允许 0 个考试周 | `semester_dialog.py:108`；`src/models/semester.py:173` | 可提取模型 MIN_EXAM_WEEKS=0，校验与输入范围共用；不能改成 DEFAULT_EXAM_WEEKS=1（`:24`） | 学期模型规则，不进 [dev]，零周是允许值 |

## 分批执行计划（本次仅出方案）

“处”指上文数字出现次数，保留零边距也在数内；不是改动行数。每批只处理列出的类别，不能顺手把 B/L 一起替换。01–09 覆盖全部 349 处设计候选且不重复；10 处理业务规则中拟收敛的 10 处，另外 3 处业务缺省/已有常量及 49 处 L 保留。

| 顺序 | 文件/限定类别 | 预计处数 | 风险、验收重点 |
|---|---|---|---|
| 01 | main_workspace、panel_factory、empty_state、schedule_filter、schedule_focus、flow_grid，仅 D-E | **30** | 低；先复用既有间距/文字 token，保持零边距与懒构造行为，不调整阈值 |
| 02 | dialog_shell、hint_bar、semester_dialog 的设计值；flow_grid/schedule_focus 剩余 D-N | **49** | 中；共享表单标签宽、屏幕限高、卡片最小宽、折行/预览数、提示闪烁先明确语义；小屏弹窗按钮仍可达，闪烁不删 |
| 03 | ai_panel、sidebar 的设计值 | **77** | 中；HTML 内联代码/消息气泡、缩进、字重和刷新主题路径一起改；保留 7/10/14/36px 的当前意图，不做网格四舍五入 |
| 04 | ai_approval_dialog、api_test_dialog、course_detail_dialog 的设计值 | **45** | 中；输入工厂/自绘控件兼容、tab 下划线、余额显示精度；长文案、审批倒计时与所有换主题路径 |
| 05 | course_table 的设计值 | **27** | 中高；课程/冲突 chip 共用内距；列宽/行高下限、窄窗滚动、跨节合并和事项行均不回归；默认节次留给 10 |
| 06 | schedule_view、schedule_actions 的设计值 | **71** | 中；工具栏/日周模式/时段内卡片共用规格；两处 D-X 中 pageTitle 重复字重可先去重，opacity 须先验证，未证实前不删 |
| 07 | weather_dialog 的设计值 | **16** | 中低；三行预报为显示数量，不改服务抓取跨度；刷新按钮禁用态、空态、长天气文字和换主题 |
| 08 | rounded_button、toggle_switch 的设计值 | **20** | 高；焦点环笔宽→内缩的推导、透明回退、轨道/滑块；需键盘焦点、鼠标/键盘切换、缩放下离屏像素验证；不要动 rounded_input 的边界算法 |
| 09 | week_web_prototype 的设计值 | **14** | 中；扩展 :30–35 的只读设计数据，向模板传 spacing/radius/weight；验证离线 HTML 与转义，不把原型接入正式周视图 |
| 10 | course_table 默认 5、三处习惯默认 30、提醒默认延迟/时间、快照上限 20、考试周下界 0，仅 B | **10** | 中；跨模型与 UI 复用同一规则，常量名带意义和单位；不改值、不迁移真实数据，不把三个不同用途的 30 合并 |

实施批次的共同验收：先用项目 venv 做相关路径 compileall，再改产品代码；有设计真值改动时仅修改 `design/tokens.json` 并运行生成器，同步生成文档。按影响补行为/顺序测试，修改快照提示时跑 `tests/test_prompt_consistency.py`；提交前 `scripts/ci_local.py --keep-going` 全绿，跨功能批次再跑 `scripts/acceptance_check.py`。测试写入必须使用 sandbox，不碰真实 data。这里列的是未来实施验收要求，本次均未执行。

回滚单位为单批提交：每批先记录源码/令牌差异、通过相关检查再单独 commit；失败则仅回滚该批产品代码及其配套 token/生成文档，保留其他人的既存改动，禁止扩大 quality_baseline。未经确认不 push。没有 `.venv` 时不开始提交或声称门禁已通过。

## 核验、边界与未验证项

- 逐方法原始提取、初筛数字行、源码 SHA-256、离线对账器均保存在 `复盘记录/xingchi-6.1sol/w60/`。对账器不导入产品模块，只读本次两目录源码和本报告，逐行检查值与次数、全 31 文件统计及设计批次的互斥覆盖。
- 复核命令（仓库根运行）：`node ./复盘记录/xingchi-6.1sol/w60/audit-check.mjs`。最终结果另存该目录 `verification-final.json`；它记录源码哈希、排除项、统计与剩余未归类数字。
- 这不是 Python AST 或 Qt 运行验证。Node 文本扫描对本次源码提供辅助对账，数字语义依人工上下文分类；不把扫描器一般化为产品门禁，也不声称任意 Python 语法均可解析。
- 本阶段不判断已存数据是否缺字段，不读取 settings.ini；`schedule_actions.py:145` 的 opacity 实效、透明枚举替代的 Qt 行为、像素/缩放/文本裁剪、Python 测试及 CI 门禁均未运行验证，已写入对应实施批次的验收条件。
- `classification-draft.json` 是保留的初轮校核记录，其中 T08 的词法误报已由对账器的时间片段处理修正；它不是最终结果，不代表产品代码缺陷。

最终离线结果：**31 文件 / 5,373 行 / 298 方法；257 条明细 / 411 次数字出现；值与次数错误 0、未归类非排除数字 0、文件统计遗漏 0、设计批次重叠或遗漏 0**。对账器另记录 164 个结构/切片/编码名排除片段，注释/文档样例/标识符及正则字符类不作为数值提取。31 个产品源码文件的 SHA-256 均与开工快照一致。此结论限于本报告的静态数字口径，不替代前述未运行的 Python/Qt/CI 验证。
