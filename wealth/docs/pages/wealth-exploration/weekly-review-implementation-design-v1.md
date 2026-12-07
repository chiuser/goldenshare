# 财势探查｜每周复盘首期技术实施方案 v1

2026-12-07 · 本机 DG 桌面首期已实施并通过管理员验收，验收版本为 `0ea2e1451`。 [首期需求](./weekly-review-benchmark-requirement-v1.md) · [Figma 交互基准](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2339-154) · [收尾记录](./weekly-review-low-level-design-v1.md#phase-one-closeout) · [验收用例](./weekly-review-acceptance-cases-v1.md)

## 1. 目标与当前依据

在本机财势探查新增每周复盘子页面和「主要指数周走势」模块。本地后端读取正式 DG 指数日线、指数周线和交易日历，将同一展示周的 10 张卡片一次返回。

| 当前实现 | 首期采用方式 |
| --- | --- |
| 财势探查使用 `WealthExplorationShell`、`ExplorationShortcutBar` 和精确子路由。首页 `MajorIndexPanel` 点击卡片进入对应指数详情。 | 在现有导航增加子入口，复用页面外壳、指数详情跳转和可共用的行情样式。周复盘卡片和蜡烛小图放在自己的模块。 [页面外壳](../../../src/pages/wealth-exploration/layout/WealthExplorationShell.tsx) · [现有路由](../../../src/app/routes/routerState.ts) · [首页卡片](../../../src/features/market-overview/indices/MajorIndexPanel.tsx) |
| 首页模块读取策略配置 `majorIndices`，按名单顺序取一个交易日的行情。 | 共用指数名单及名称来源。本模块需要整周日线和同日周线，使用独立的批量只读查询。 [名单读取](../../../../src/biz/queries/wealth/market/major_indices/major_indices_query_service.py#L180) · [首页单日查询](../../../../src/biz/queries/wealth/market/major_indices/major_indices_query.py#L34) |
| 指数详情按单个 `tsCode` 读取周线，返回 `tradeDate`、`close`、`change`、`changePct`，并装配技术指标。 | 复用底层周线成品及字段语义。批量查询一次取本模块所需的日线和周线字段，读取路径内只有行情和日历等必要字段投影。 [现行详情入口](../../../../src/biz/api/wealth/market/index_detail.py#L119) · [周线字段映射](../../../../src/biz/services/wealth/market/index_detail/index_period_kline_service.py#L40) |
| 「ETF 动态」已有仅本机展示入口、仅本机挂载 API 和直接页面访问限制。DG 指数周线在日线就绪后更新。 | 参考现有环境判断方式装配本地周复盘功能，数据全部来自正式 DG Silver。 [本机 ETF 实施边界](./etf-activity-implementation-design-v1.md#4-本地边界与失败处理) · [DG 周线日更](../../../../lake_console/orchestrator/src/orchestrator/defs/sensors/index_period_update_job_sensors.py#L168) |

### 测过的样本

有界只读核验读取了 DG 2026-11-30 至 2026-12-04 交易周的 10 个指数周线，并对照首日、末日的日线。10 个指数的周线截至日和收盘点位均与 12 月 4 日的日线一致，周线的前收盘均与 11 月 30 日日线的前收盘一致。上证指数对应收盘 `3618.6890`、周涨跌 `+12.2022` 点、周涨幅 `+0.34%`。DG 此前也有周中更新至 2026-11-18 并物理读回的记录，可作为周中展示的依据。 [DG 周中读回](../../../../lake_console/docs/design/dagster-index-period-onboarding-plan-and-low-level-design-v1.md#L1014) · [首期验收记录](./weekly-review-low-level-design-v1.md#7-本机后端验收记录2026-12-06)

## 2. 数据、日期与读写边界

| 对象 | 本机来源 | 读取用途 |
| --- | --- | --- |
| 名单和名称 | 现有 `majorIndices` 策略、`silver/index_basic/full/part-000.parquet` | 按配置顺序取代码和名称。 |
| A 股交易日历 | 正式 DG 交易日历 Silver，`exchange=SSE` | 查本自然周的开市日及周一之前最近一个开市日，必要时查后者所在周的开市日。 |
| 指数日线 | `silver/index_daily/trade_date=YYYY-MM-DD/part-000.parquet` | 只读 `ts_code`、`trade_date`、`open`、`high`、`low`、`close`、`pre_close`，用于确认首日是否已到、绘图、确定卡片观测日期和周线晚到时的点位，并取展示周首日昨收计算振幅。 |
| 指数周线 | `silver/index_weekly/full/part-000.parquet` | 只读 `ts_code`、`period_start_date`、`trade_date`、`close`、`change_amount`、`pct_chg`。`trade_date` 是周线实际截至日，`pct_chg` 直接使用 DG 已保存的百分数。 |

DG 路径以现有正式 Lake 根目录 `/Volumes/datasource/data_lake` 为准。日线按交易日和代码查询，周线按所选自然周及代码查询。查询和响应使用 `DATE` 与 ISO `YYYY-MM-DD`。本地模块权限为只读，沿用既有行情鉴权、指数名单及 DG 数据生产链。 [日线和周线配置](../../../../packages/technical_indicators/src/goldenshare_technical_indicators/configuration/datasets.py#L37) · [现有周线单位映射](../../../../src/biz/queries/wealth/market/index_detail/index_detail_period_kline_query_service.py#L98)

### 2.1 先选一周，再一次生成卡片

1. 以服务端的 `Asia/Shanghai` 时间计算当前自然周，按交易日历找出首个实际开市日。未到该日 20:00、整周休市，或已到切换时点但首日仍无名单内有效日线时，以当前周周一之前最近一个开市日所在的自然周作为展示周，按正常周的样式显示该周日期范围和行情。
2. 首日达到切换时间且读到有效日线后，展示当前自然周。从展示周日历取得按日期升序排列的开市日，供各卡片统一对齐。行情查询只取已发生的开市日和已有正式行情，首日探测取得的记录直接复用。各指数保留能提供完整开、高、低、收的日线，日期升序。
3. 同一次响应中，右侧的小图最高与最低直接取这次返回的日线极值。左侧以同一代码、同一展示周的周线行匹配该卡片最后一根日线的 `trade_date`。同日周线完整时读取其收盘点位、周涨跌额、周涨跌幅。周线缺行、截至日不同或所需值缺失时，以最后一根日线的收盘为点位，周涨跌额和周涨跌幅同时留空，标为待更新。无有效日线的卡片由该卡片的缺数状态表达。
4. 正常迟到与读取失败分别呈现。正式日线尚未发布、当期周线暂缺是数据状态。交易日历不完整、源文件不可读或查询失败进入相应模块错误，提供重试。重试按当时时钟重新选择和查询，响应一次性替换本模块的数据。

交易日历可复用现有 SSE 查询及前一开市日能力。现有 `MarketPageContextQuery` 默认规则在每个交易日 20:00 前取前一交易日，本模块的 20:00 用于**新一周切换**，切周后以最后已取得的正式日线为准。上市状态、指数名称和行情字段沿用现有正式来源。 [市场日期处理](../../../../src/biz/queries/wealth/market/context/market_page_context_query.py#L121) · [DG 日历读取](../../../../src/foundation/clients/local_lake/index_daily_reader.py#L35)

## 3. 页面与接口

页面为 `/wealth/exploration/weekly-review`，模块接口为 `GET /api/v1/wealth/market/weekly-review/major-index-trend`。首期使用默认展示周，进入模块时取一次数据。页面沿用财势探查外壳的品牌、导航和面包屑，关闭顶部市场行情，展示周日期由模块接口返回。

快捷入口和前端子路由仅在本地开发模式或 `local-dg` 构建中启用。后端仅在 `APP_ENV` 明确设为 `dev` 或 `local` 时装配本地 DG 读源和模块接口。常规构建的快捷区按原配置展示，Prod 直接访问周复盘页面和模块接口均返回 404。 [现有本地前端判断](../../../src/features/wealth-exploration/navigation/explorationNavigation.ts#L29) · [现有页面访问限制](../../../../src/app/web/app.py#L128)

| 字段 | 页面用途与约束 |
| --- | --- |
| `weekStartDate`、`weekEndDate` | 展示周周一、周日，全部卡片共用。没有可确定的展示周时成对为空。 |
| `tradingDates` | 展示周的开市日，日期升序。所有卡片共用这组日期确定 K 线横向位置，没有可确定的展示周时为空数组。 |
| `rows` | 按 `majorIndices` 配置顺序，每个指数一行，含 `tsCode`、`name`。正式名称缺失时以代码标识该卡。 |
| `rows[].tradeDate`、`point` | 该卡片最后一根日线的实际日期、应展示的收盘点位。无日线时为空。 |
| `rows[].weekChange`、`weekChangePct`、`weekQuoteStatus`、`weekDirection` | `weekChange` 单位为点，`weekChangePct` 为百分数，例如 `0.34` 显示为 `+0.34%`。状态为 `READY`（周线就绪）、`PENDING`（周线待更新）、`NO_DAILY`（暂无日线）。后两种状态的周涨跌额与周涨跌幅均为空。周涨跌方向由周涨跌额决定。 |
| `rows[].dailyBars`、`weekHigh`、`weekLow` | `dailyBars` 含 `tradeDate`、`open`、`high`、`low`、`close` 和 `direction`，按日升序。K 线方向由该日收盘与开盘的差决定。最高最低为实际画出日线范围内的极值。无日线时数组为空、极值为空。 |
| `rows[].weekAmplitudePct` | 本机接口新增周振幅。用已画日线的最高减最低、除以展示周首个开市日日线的 `pre_close`，乘 100 得到百分数。该昨收是上一交易周最后收盘；缺这个分母或无有效日线时为 null。 |

接口由 Biz 统一决定日期、状态、业务数值和单位。前端负责格式化、K 线位置和状态文案。按最新反馈，「主要指数周走势」面板从左侧占桌面页面内容区的 50%，十卡按原稿顺序排成两行五列。

### 3.1 K 线坐标

- **纵向。** 每卡用原始 `weekHigh` 作为绘图区顶部、`weekLow` 作为底部，在两个点位之间按线性比例定位。若两者不同，任一价格 `price` 的垂直位置为 `plotTop + plotHeight × (weekHigh − price) / (weekHigh − weekLow)`。影线端点取 `high`、`low`，实体端点取 `open`、`close`。用原始价格定位。开收相等时在同一坐标画水平线；最高、最低相等时蜡烛位于中间。
- **横向。** 将 `tradingDates` 平分为等宽位置，日线按对应交易日居中。某个开市日缺日线时保留该日位置，后续蜡烛仍在其实际交易日的位置。休市日由日历排除。
- **桌面排版。** 标题、日期和十卡同属 50% 宽度的面板。两行五列间距缩到现有 8 px。卡片内容按文字量自然收拢并整体居中。点位、周涨跌幅、涨跌点数同排，报价左右留白相等。点位与三行统计共用左列，涨跌数据与 K 线共用右列。K 线对齐涨跌组水平中心和统计组垂直中心。按 1600 px 和 1840 px 桌面验收最长报价、卡内间距、四价与振幅。 [Figma 卡内对齐参考](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2339-592)
- **本轮范围。** `WeeklyIndexCard` 和模块 CSS 实现相对布局。沿用现有客户端、格式化、四价映射、页面状态、路由和环境开关。验收使用本机 DG 只读接口，接口合同、部署配置、Prod 和正式数据均无写入。验证失败时回退本轮卡片与样式即可，按原请求、重试与耗时预算复验，见 §4。

| 层级 | 实现位置 |
| --- | --- |
| 页面与导航 | `wealth/src/app/routes/` 和 `wealth/src/features/wealth-exploration/navigation/` 新增精确路由与平级入口，`wealth/src/pages/wealth-exploration/` 装配页面。 |
| 前端模块 | `wealth/src/features/wealth-exploration/weekly-review/` 承接模块请求、状态、卡片及日线小图。 |
| 后端模块 | `src/biz/{api,schemas,queries,services}/wealth/market/weekly_review` 按 Wealth 分层约定组织接口、响应、读数编排与日期规则。`src/app/api/v1/router.py` 负责装配。 |
| 底层读取 | DG 复用正式路径与字段定义，按明确的开市日文件列表一次读取所需代码，周线文件按展示周过滤。 |

## 4. 性能、失败和恢复

- **读取上限由展示范围推导。** 每次最多探测当前周首个开市日，并读取一个展示周。自然周最多有 7 个日历日。首日探测命中时复用已读行，最宽路径为探测当前周首日再回看此前交易周。DG 因此最多打开 8 个指数日线文件及一个指数周线文件，另读日历和名称所需来源。常规五日周最多展示 50 根日线，理论返回上限为 10 个指数 × 7 个日历日，共 70 根，最多 10 条周线记录。周线文件按日期和代码投影筛选，逻辑行数上限与文件实际扫描量分别核验。
- **沿用财势探查 5 秒客户端请求预算。** 预算含服务端查询、响应和前端解析。本机首次请求、隔离故障恢复后的读数和最终浏览器首进分别有验收记录。 [财势探查请求超时配置](../../../src/pages/wealth-exploration/layout/useWealthExplorationShell.ts#L18) · [性能实测与收尾记录](./weekly-review-low-level-design-v1.md#phase-one-closeout)
- **恢复和日志。** 读数只访问行情与日历。退出页面或请求超时，前端取消本次请求并忽略迟到响应，重试重新读取一份完整结果。来源不可读时返回已登记异常码，日志沿用 Web 请求标识并记录耗时与错误位置。 [本地 API 异常码](../../system/exception-code-registry.md#weekly-review-local-api)

## 5. 验收与评审顺序

| 要验证的结果 | 验收方式 |
| --- | --- |
| 切周符合口径 | 固定北京时间覆盖首日 19:59、20:00、日线先到、日线晚到、周一休市、整周休市和短周，并断言所有卡片属于同一展示周。验证首日只有部分指数有数据时其余卡片正常出状态。 |
| 周线值直接读出 | 用独立的日线、周线样本断言两端字段、百分数单位、同周同日匹配和周线晚到时的显示。样本包含单日下跌但全周上涨、同一日后续周线补齐、其他周或不同截至日的周线。 |
| K 线位置及振幅正确 | 用独立样本核对 K 线根数、影线及实体四价坐标，核对极值和上周收盘的振幅公式。覆盖周线晚到、无振幅分母、平盘、短周和中间缺日线。 |
| 本机接口与桌面浏览器一致 | 本机走真实路由和 DG 正式文件做有界读回，逐项核对日期、代码、点位、周涨跌、日线、最高、最低和振幅。桌面浏览器用真实响应核验导航、卡片、状态、重试和请求数量，回归相邻入口和指数详情跳转。 |
| 生产侧入口与路由隔离 | 在本机隔离环境使用 Prod 配置验收，确认常规构建无快捷入口，页面和 API 的直接访问均为 404。 |
| 工程检查通过 | 落地后按 [Wealth 模块验收清单](../../system/module-delivery-checklist-v1.md) 执行真实 API 集成验证、真实 API 驱动的页面验证、`npm --prefix wealth run typecheck`、`npm --prefix wealth run test` 和 `npm --prefix wealth run build`。后端用例位置和具体执行命令在 LLD 冻结。 |

本机后端先通过接口验收，随后完成桌面接入及真实 DG 浏览器验收。管理员于 2026-12-07 确认最终半宽版验收通过。 [首期收尾记录](./weekly-review-low-level-design-v1.md#phase-one-closeout)
