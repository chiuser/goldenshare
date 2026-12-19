# 技术指标算子库读取优化方案 v1

**Prod 股票日线的上市日边界。** 个股详情从上市当天开始展示日 K。所有使用 Prod 股票日线的指标也只用上市当天起的行情预热。历史不够就用实际根数，截止日在上市前返回空页。[实施与验收见 LLD §18](technical-indicator-read-optimization-low-level-design-v1.md#prod-stock-listing-date)。

**2026-11-23｜原轮交付完成。** 阶段 1 至 4 已在 `dev-interface` 提交并通过复核，阶段 5 已完成 Prod 只读评估。评估结论和验收只代表当时范围。 [本地交付记录](technical-indicator-read-optimization-low-level-design-v1.md#local-read-optimization-closeout) · [Prod 评估结果](technical-indicator-read-optimization-low-level-design-v1.md#prod-read-optimization-evaluation)

**2026-11-30｜后续七阶段已完成。** 本地普通分钟每页默认和最多 500 根。股票、指数详情 K 线按截止日和根数选页，旧 HTTP 输入 `startDate` 和算子库 `CalculationRequest.start` 已退场。主要指数日 K 在本地和 Prod 均由算子库同批计算，页面读取日 K 回包中的九转，旧独立指数日线九转接口已下线并通过正式验收。主要指数日线趋势通道扩围在独立专项上线并收尾。 [七阶段交付记录](#remove-calculation-request-start) · [九转正式收尾](technical-indicator-nine-turn-low-level-design-v1.md#index-daily-nine-turn-stage-7-prod-acceptance) · [趋势通道扩围正式验收](technical-indicator-kline-composition-refactor-low-level-design-v1.md#major-index-daily-trend-channel-stage3-audit)

本专项减少已接算子库链路的重复读取。本地股票日线、指数日线和指数周月线按截止日和根数取数。本次也曾优化独立指数 5 分钟区间读取，该入口于 2026-11-27 清退。现行指数分钟详情按截止时间和根数读取。原基线见[股票首屏验收](../../wealth/docs/pages/stock-detail/stock-detail-first-screen-and-local-dg-read-low-level-design-v1.md)、[指数日线验收](../../wealth/docs/pages/index-detail/index-detail-low-level-design-v1.md#local-index-daily-history-browser-acceptance)和[上一次股票日线读取修复](technical-indicator-stock-period-low-level-design-v1.md#stock-daily-read-repair)。

## 1. 范围

| 链路 | 优化前 | 本次优化 |
| --- | --- | --- |
| 本地股票日线首屏和续页 | 业务先逐日查找本页日期，再读日线展示字段。算子库另读同一批日线取价，并逐日查停牌做缺口检查。 | 算子库接收截止日和根数，直接读日 K 和所需预热，当次返回同源展示字段。缺口检查交给 DG。 [股票日线接线](../../src/app/dependencies/stock_daily_technical_indicators.py#L181) · [按根数读取](../../src/foundation/clients/local_lake/technical_indicator_price_locator.py#L633) |
| 本地指数日线首屏和续页 | 业务先按开市日选页。算子库读日期和四价，业务随后另读同一行情来源的量额、昨收及涨跌字段。 | 直接按截止日和根数取实际行情，复用同次取数。整页的行情更新判断由 `/page-init` 负责。 [现行指数选页和组装](../../src/biz/queries/wealth/market/index_detail/index_detail_kline_query_service.py#L231) · [现行定位](../../src/foundation/clients/local_lake/technical_indicator_price_locator.py#L343) |
| 本地指数周线和月线 | 业务先读成品选页和取展示字段，内核再读同一个成品文件的日期和价格。部分空页或延迟还会另查成品首尾。 | 选页、预热、价格和展示字段复用同一次读数，组装时复用该次取得的截止日和必要的范围信息。 [业务选页](../../src/biz/queries/wealth/market/index_detail/index_detail_period_kline_query_service.py#L35) · [内核定位](../../src/foundation/clients/local_lake/technical_indicator_price_locator.py#L539) |
| 独立指数 5 分钟区间读取（历史） | DG 和 Prod 当时均支持该入口，DG 先定位时间，再读取行情列。 | 当时优化了 DG 按分区取数，定位与计算共用行情。现行指数详情使用七频按根数读取，独立区间入口已清退。 [清退记录](../datasets/index-minute-volume-normalization-low-level-design-v1.md#index-minute-interval-retirement-result) |
| Prod 读取评估 | 样本包括股票日线、上证综指已接入的日线分支、指数周月线和当时的独立指数 5 分钟算子。 | 已用有界只读样本量化合并查询的收益，评估已完成。Prod 通用读取扩围由各接口另定范围。 [评估结果](technical-indicator-read-optimization-low-level-design-v1.md#prod-read-optimization-evaluation) |

**2026-11-24｜股票周月线专项也已交付。** `e4dec25ee` 已把 DG 和 Prod 的股票前复权周月线接入同一个股票详情 `/kline`。本地读取 DG 发布的前复权周月线成品，Prod 读取 `core_serving.stk_period_bar_adj`。算子库用同一批成品计算 MA、BOLL、MACD、KDJ 和九转，并交付行情、指标及续页所需的日期。周线每批最多 100 根，月线在现有输出上限内一次返回可用历史。股票周月线至此完成，继续沿用成品取价。 [专项方案](technical-indicator-stock-period-plan-v1.md) · [接口及浏览器验收](technical-indicator-stock-period-low-level-design-v1.md#stock-period-phase-three-acceptance)

复查平安银行 `000001.SZ` 截至 2026-11-23 的数据。DG 通过算子游标连续翻了七页，前六页各 100 根，最后一页 62 根，最早一根为 2014-01-03。Prod 只读核对同一业务范围为 662 根，起点一致。月线 DG 一次返回 155 根，Prod 样本有 201 根，两端按各自成品覆盖范围交付，最新月均已覆盖 2026-11-23。

**2026-11-27｜衔接事项已核对。** 本地股票分钟线、指数七频分钟行情和指标、指数日线与分钟九转均已接入并按各自范围验收。股票和上证的趋势通道已在独立专项验收收尾。原读取优化阶段均已结束，后续请求调整见 §7–9。已确认的 `majorIndices` 日线趋势通道扩展见原架构改进方案 §5。 [股票分钟验收](technical-indicator-stock-minute-low-level-design-v1.md#stock-minute-phase-three-acceptance) · [指数分钟验收](../../wealth/docs/pages/index-detail/index-detail-low-level-design-v1.md#index-minute-kernel-stage-3-acceptance) · [指数日线九转验收](technical-indicator-nine-turn-low-level-design-v1.md#local-index-nine-turn-phase-two-audit) · [指数分钟九转验收](technical-indicator-nine-turn-low-level-design-v1.md#local-index-nine-turn-phase-three-audit) · [主要指数日线趋势通道方案](technical-indicator-kline-composition-refactor-plan-v1.md)

## 2. 通用取数方式

1. **业务传截止日和根数。** 分页计算的调用方传标的、周期、复权口径、指标、包含该时刻的截止点和期望返回的根数。算子库决定读取范围及所需预热。旧代码仍有调用者给出的 `start`，按 §9 迁移后从公共请求删除。股票月线一次交付可用历史的现有行为另按其合同执行。 [计算请求](../../packages/technical_indicators/src/goldenshare_technical_indicators/contracts.py#L48) · [股票周月线请求](../../src/biz/services/wealth/market/stock_detail/stock_period_kline_service.py#L75)
2. **从截止点向前选目标记录。** 只计入当前标的符合该行情源合同的 K 线。达到目标根数就确定本页。到数据历史起点时，返回实际可用根数。每个行情源内部继续按其已确认的历史边界及缺数规则处理。本地股票日线采用 §8 的 DG 实际行情边界。预热行情只用于计算。期望根数和接口上限各有用途，分钟上限见 §7.3。 [前端日 K 页大小](../../wealth/src/shared/charts/dailyChartRequestLimits.ts) · [股票日 K 请求校验](../../src/biz/services/wealth/market/stock_detail/stock_daily_kline_calculations.py#L50)
3. **DG 按批查实际文件。** 按截止点和候选分区的目录日期形成一批路径，交给 DuckDB 批量读取所需字段。按标的和日期或时间过滤，倒序取所需记录。日线批量读取直接使用 DG 已发布的数据，按现有字段读取，省掉读取前逐文件检查表头和查找证券。候选范围内根数不足时，向更早的分区补读，复用已取得的记录。对单个周线或月线成品文件，用标的和周期范围读取所需数据。`LIMIT` 约束查询返回行数，候选文件范围、实际打开次数和内存开销分别验收。现有股票复权因子读取已经使用多文件查询，见 [DG 读取器](../../src/foundation/clients/local_lake/technical_indicator_price_source.py#L383)。
4. **同一批数据交给算子与组装层。** 记录按时间升序交付。计算结果提供每根的实际时间、现有行情和指标结果，读取层同时交付同源展示字段。按实际行情翻页的路径，在本页之前还有更早一根时用该根日期组装 `nextEndDate`。预热已经读到那一根时直接复用，读到尽头则结束翻页。各 Prod 路径的现有游标或按截止日请求规则见 §9.1。业务负责首屏、续页和 HTTP 字段。
5. **沿用现有计算和错误口径。** 一次请求中的算子共用同一批标准行情。股票日线不复权行情与股票复权因子仍是前复权计算输入，复权基准与价格计算规则沿用现有实现。既有的单位、预热精度、指标公式、九转显示、日期时区、数据源归属、输出上限、取消和错误分类均按对应合同验收。业务正常空页与数据读取故障分别处理。一次调用的行情、预热和交接数据随请求释放，失败或取消后相同参数重新执行。

## 3. 本地日线接口

### 3.1 股票日线

- `/kline` 把截止日和根数交给算子库。DG 股票不复权日线同次读出计算用价，以及昨收、涨跌额、涨跌幅。业务使用返回的实际日期从 DG 股票每日指标补换手率、量比。两项每日指标由业务组装。
- **缺口由 DG 检查。** DG 的 Silver 股票日线覆盖检查按上市退市状态和全日停牌，核对当日应有的股票是否齐备。算子库按实际日 K 计数，取消本地股票日线请求中的逐日停牌查询及用交易日历、上市退市区间重建应有日期的历史缺口检查。字段、价格和复权因子错误仍按现有合同报告。页面确定日期所需的交易日历另有业务用途。 [DG 股票日线覆盖检查](../../lake_console/orchestrator/src/orchestrator/defs/checks/stock_daily_checks.py#L1135) · [当前内核检查](../../src/foundation/clients/local_lake/technical_indicator_price_source.py#L338)
- **股票首屏的行情状态由 `/kline` 生成。** `/page-init` 确定页面日期和股票身份。首屏 `/kline` 用请求的截止日与末根实际日 K 日期生成行情状态，盘口也从同一根行情组装。比如请求截至周五、末根为周四，页面日期仍为周五，盘口日期为周四。这项比较直接用已有日期，无需再查交易日历。日 K 首屏和续页沿用现有 `tradeDate`、`endDate` 和 `nextEndDate`，续页更新本批 K 线和指标。九转随本批日 K 返回，前端仍只显示 1–9。 [股票初始化](../../src/biz/queries/wealth/market/stock_detail/stock_detail_query_service.py#L60) · [日 K 状态与盘口](../../src/biz/services/wealth/market/stock_detail/stock_daily_kline_service.py#L150)
- 两个接口都读取股票身份和市场日期上下文。`/kline` 用这些信息校验标的和组装 `pageContext`。阶段 2 已取消首批和续页补传上市日，现以 DG 实际可用行情为历史边界。 [日 K 请求准备](../../src/biz/queries/wealth/market/stock_detail/stock_detail_query_service.py#L151) · [本地股票日线方案 §8](#local-stock-daily-dg-history-boundary)

### 3.2 指数日线

**本地日线参数修正（2026-11-27）。** 管理员确认本地指数日线没有调用方使用 `startDate`，日线不提供指定起始日的查询。普通和调试日 K 只接受截止日与期望根数，传入 `startDate` 按现有未知参数规则报错。后端移除自动填入指数历史起点的逻辑，由 DG 读取器按既有指数起点、实际行情和预热规则决定读取范围及下一批日期。同一条 HTTP 路径也承载周月线，参数说明需标明适用周期。验收范围和文件见[LLD](technical-indicator-read-optimization-low-level-design-v1.md#local-index-daily-end-and-count)。

- **首次 `/page-init` 判断整个页面的行情更新情况。** 业务按交易日历确定应更新日期，从普通指数日线取到实际可用的行情，并把 `asOfTradeDate` 返回给前端。比如周五晚上应有周五行情而 DG 最新到周四，首屏就以周四为此次页面的实际截止日，更新状态仍由这一环节确定。 [指数初始化](../../src/biz/queries/wealth/market/index_detail/index_detail_page_query_service.py#L76)
- **常规 `/kline` 首屏和续页省掉第二次查日历选页和重判整页最新状态。** 首屏根据 `asOfTradeDate`，续页根据上批 `nextEndDate`，直接取最近 N 根实际指数日 K。同次带回四价、量额、昨收及涨跌字段。依据实际行情决定下一批从哪天开始，`meta.endDate` 继续反映调用方请求的截止日。`/kline` 按本批真实结果报告空页或部分指标缺失，前端仍使用这些状态。 [前端首屏](../../wealth/src/features/index-detail/controller/useIndexDetailController.ts#L99) · [前端续页](../../wealth/src/features/index-detail/controller/useIndexDailyHistory.ts#L162) · [状态消费](../../wealth/src/features/index-detail/model/indexDetailState.ts#L39)
- 现行 API 还允许直接传休市日或省略截止日。仓库里常规页面和调试页均明确传截止日。保留已有直接请求的日期与状态口径，所需日期由业务按对应请求解析。例如直接请求截至周日，回包 `meta.endDate` 仍是周日，周五开市且数据到齐时，期望和实际日期均为周五。保留现有 `pageContext` 与 `dataStatus` 字段。处理这些日期语义时，以所需日期为范围。 [休市日回归](../../tests/app/technical_indicators/test_index_daily_kline_integration.py#L138)
- 指数历史行情完整性是现有的另一项检查。代码级设计单独对账 DG 指数日线覆盖检查和内核已有缺数行为，沿用现行的缺数处理口径。股票日线已确认的停牌检查调整只适用于本地股票日线。 [DG 指数日线检查](../../lake_console/orchestrator/src/orchestrator/defs/checks/index_daily_checks.py#L1101) · [内核日期对齐](../../packages/technical_indicators/src/goldenshare_technical_indicators/sources/session.py#L141)
- **指数首屏沿用现有接口分工。** `/page-init` 取截止日及以前最新的一根普通指数日 K，组装盘口，并用其实际日期查询估值、换手率和成分股涨跌统计。当天无行情时，读取器会向前查到最近有记录的一天，最终只使用一根日 K。首批 `/kline` 按这根的日期查整批行情，允许两个接口读到同一根。本轮消除的是同一次 `/kline` 内重复选页和读取同批行情。 [指数首屏取数](../../src/biz/queries/wealth/market/index_detail/index_detail_page_query_service.py#L76) · [查最新一根](../../src/foundation/clients/local_lake/index_daily_reader.py#L98) · [按实际日期查每日指标和成分数据](../../src/biz/queries/wealth/market/index_detail/index_detail_page_query_service.py#L106)

## 4. 指数周月线和 5 分钟线

### 4.1 指数周线、月线

运行时继续读取 DG 正式指数周线和月线成品。页面首批和续页按截止日和根数取数，阶段 2 已清理本地 `startDate` 输入，Prod 的同名输入按 §9 阶段 3 退场。算子复用成品字段完成行情、预热与指标组装。自然周期起始日用于排序和对齐，实际行情截止日用于回包显示和更新状态。遇到空页、节假日短周、当周或当月尚未更新时，沿用已有的预期日期、历史分页和状态规则。若有业务需要用到最早或最新成品的日期，由读数结果提供或按需核对，避免再扫一遍同一批价格。 [原指数周月线方案](technical-indicator-index-period-plan-v1.md) · [当前周月线回包](../../src/biz/queries/wealth/market/index_detail/index_detail_period_kline_query_service.py#L71)

### 4.2 独立指数 5 分钟区间读取（历史）

阶段 4 当时核对了预热、跨日和 09:35 附近的读数边界，减少重复定位。2026-11-27 清退独立区间读取及对应测试，现行分钟详情继续使用已验收的七频读取。 [阶段 4 历史验收](technical-indicator-read-optimization-low-level-design-v1.md#stage-4-read-acceptance) · [清退与现行回归](../datasets/index-minute-volume-normalization-low-level-design-v1.md#index-minute-interval-retirement-result)

## 5. 阶段交付记录

| 阶段（均已完成） | 原定任务 | 验收标准 |
| --- | --- | --- |
| 1. 通用取数与本地股票日线 | 新增算子库按截止日和根数取行情的能力，打通股票首屏、历史页和组装。按已确认的范围取消请求内历史缺口和停牌查询。 | 首屏、续页、历史不足正常。日期、前复权价格、指标、九转、盘口与同口径基线一致。请求跟踪确认同一批日线用于选页和计算，业务只补独立的每日指标。 |
| 2. 本地指数日线 | 复用新取数能力，省掉业务日历选页和整页最新状态的二次判断，合并普通指数日线字段读取。 | 上证综指、深证成指、北证 50 和中证 A500 的首屏与续页可正常使用。校对页边界、空页、部分指标状态及直接请求休市日的语义。 [原验收记录](../../wealth/docs/pages/index-detail/index-detail-low-level-design-v1.md#local-index-daily-history-browser-acceptance) |
| 3. 本地指数周月线 | 合并周期成品的选页、预热和字段读取。实际截止日与行情一起交付业务。 | 分别核对周、月的首批、续页、历史起点和当期未齐场景。数据状态和日期与原合同一致，同一批成品服务于计算和组装。 |
| 4. 本地指数 5 分钟算子 | 优化已启用的分钟取数与定位，安排在日线和周月线之后，可与后续指数分钟详情迁移衔接。 | 相同输入的时间、开盘规则、量额、预热和指标一致，记录重复读取的减少量。验收范围是算子库调用。 |
| 5. Prod 只读评估（已完成） | 对股票日线、上证综指日线、周线、月线和 5 分钟的有界样本对照查询结果和执行计划。 | 已记录查询次数、扫描行次、返回根数及耗时，并确认复用股票复权基准因子只省读取一条记录。 [评估与开发建议](technical-indicator-read-optimization-low-level-design-v1.md#prod-read-optimization-evaluation) |

## 6. 性能和验收

- 用相同标的、截止日期、根数和指标做优化前后对照。股票日线复用平安银行首批和向前一批的样本。现有参考样本每批返回 500 根、另外用 500 根前置行情计算。后者是该样本和现有指标组合的记录，其他请求按自身指标所需预热计算。 [股票日线历史实测](technical-indicator-stock-period-low-level-design-v1.md#stock-daily-read-repair)
- 分开计量 DG 文件实际打开次数、唯一文件数、执行查询次数、返回根数、预热根数和端到端耗时。首屏验收分开记录 `/page-init` 与 `/kline`，分别识别同一请求内的重复读取和两个接口间的行情重叠。查询条数减少仍要核对实际文件读取范围。对比采用可说明的相同缓存条件。按现行部署的输出、内存、输入和文件限制验收。默认总时限 8 秒含 2 秒清理预留，从请求到达起的工作时限为 6 秒。 [部署配置](../../src/foundation/config/settings.py#L76) · [时限计算](../../packages/technical_indicators/src/goldenshare_technical_indicators/execution_control.py#L21)
- 新增回归集中在实际使用的路径。涉及页面的阶段验收首屏、向左翻页和历史到头，对照同一批 K 线的日期、价格、量额、指标值及空值位置和回包状态。复用股票与指数既有路由和分钟、周月算子测试，按阶段用有界正式样本核对。
- 对可能跨批读取的请求，记录取消前已读取的范围和条数、释放资源的时间、用相同参数重试的总开销。正常执行、取消清理和重试都沿用当前资源配置。
- 各阶段开工前在专项 LLD 明确具体方法、查询边界、结果字段、调用方和基线。验收完成后将相应结果回写既有设计和 本地后端技术指标来源审计表，便于核对实际运行状态。

<a id="local-minute-end-and-count"></a>

## 7. 本地指数和股票分钟线只按截止日和根数取行情

### 7.1 已确认的行为

本地指数详情和股票详情各自的 `/minutes`、`/minute-indicators`、`/minute-nine-turn` 去掉 HTTP 查询参数 `startDate` 及其 OpenAPI 声明。请求带该参数时使用各入口现有的参数错误响应。业务后端交给算子库的时间参数只有截止时间，另传期望根数、标的、周期和现有指标清单。现有 `cursor` 继续用于续取更早的一批，由后端换算为下一次计算的截止时间。六个入口的输出上限见 §7.3，公共请求字段的最终清理见 §9。

| 对象 | 阶段 2 改造前的代码证据 | 方案 |
| --- | --- | --- |
| 指数分钟 | 指数分钟图与指标请求只传截止日和根数，技术面的独立分钟九转也按此请求。接口接受显式起始日期，只有调用方传入后，`IndexMinuteCalculationReader` 才把它传给算子库。 | 清理三个入口的参数、分钟请求组装和前端分钟请求类型。共享九转客户端按周期区分合同，日线补查按[九转专项退场顺序](technical-indicator-nine-turn-plan-v1.md#index-daily-nine-turn-retirement)退出。 [页面调用](../../wealth/src/features/index-detail/controller/useIndexMinuteSeries.ts#L69) · [技术面九转](../../wealth/src/features/nine-turn/controller/useNineTurnSeriesRegistry.ts#L103) · [读取装配](../../src/biz/queries/wealth/market/index_detail_minutes/index_minute_calculation_reader.py#L65) |
| 股票分钟 | 页面只传截止日和根数。`StockMinuteCalculationReader` 在没有起始日时仍会补截止年往前两年的 1 月 1 日，并阻止返回更早行情。 | 清理三个入口的 `startDate` 和与三年限制有关的日期计算、校验、游标提前截断。相同标的、周期和截止时间下，读取器从近到远取实际有效分钟 K 线，有 500 根时返回 500 根。预热由算子库按当批指标决定，90／120 分钟以合成后的根数计。 [页面调用](../../wealth/src/pages/stock-detail/StockDetailPage.tsx#L196) · [自动补日期及游标](../../src/biz/queries/wealth/market/stock_detail_minutes/stock_minute_calculation_reader.py#L61) · [按根数读取](../../src/foundation/clients/local_lake/technical_indicator_price_locator.py#L794) |

现有回包的实际第一根时间继续由 `observedStartDate` 及行情时间表达。为当前按截止日和根数的调用保留 v1 游标合同，游标内部原有 `startDate` 槽位取固定的 `null`，有起始日期的旧游标按参数不匹配处理。回包如有 `meta.startDate`，仍是空值。保留现行时区、周期、合成、复权和指标计算。同一计算复用已选行情，翻页严格早于上一批第一根，且只在确有更早可返回行情时给下一页游标。

### 7.2 实施前核对与验收

1. 先在 LLD 列明六个入口、两类分钟读取装配、共用游标和前端各消费者的具体改动及测试。确认股票分钟读取器中另有 `2014-01-01` 的分区起点是否确为已核实的有效源覆盖边界。真实覆盖更早且本次取数需要时，要按实际有效行情处理，不能沿用一个日期把结果提前截短。 [分区选择](../../src/foundation/clients/local_lake/technical_indicator_price_source.py#L120) · [读取器日期常量](../../src/foundation/clients/technical_indicator_stock_minutes.py#L6)
2. 用真实路由测试覆盖六个入口。普通请求和游标续页抓算子入参，确认 `start` 为空；显式 `startDate` 和带起始日的旧游标走现有参数错误。现有无起始日游标的下一批与上一批逐根核对时间，验证无重叠、到头停止和合法空页。
3. 股票分钟用同一截止日构造当三年内只有 499 根、此前还有一根有效行情的隔离样本，断言返回最近 500 根，最早一根位于原界线之前。另验确实不足 500 根时返回实际根数，覆盖 90／120 分钟合成、复权、指标及九转的同批对齐。正式 DG 只读验收用有界样本核对实际覆盖和返回根数。
4. 按 §7.3 的返回上限和现行的文件、内存、时限预算运行。记录正常读取、历史较短和跨旧日期限制时的实际读文件数、查询数、目标和预热根数。取消时沿现有流程释放资源，同参重试重新执行当批请求。资源超限或行情合同错误使用现有错误响应。LLD 须把正常请求、取消、重试和最后验收的开销分别列清。

<a id="minute-page-limit-plan"></a>

### 7.3 分钟每批最多 500 根，删除 10,000 根特殊上限

1. **已确认的接口目标。** 本地股票、指数各三个分钟入口默认请求最近 500 根，接受 `1–500` 根。请求 501 根及以上在读行情前按对应入口的现有参数错误规则拒绝，更多历史通过续页取得。业务只用 `latest_rows` 传实际期望根数，例如 `limit=300` 对应 `latest_rows=300`。页大小和预热仍各有职责，算子自行计算预热。指标、合成周期、复权和现有回包大小限制各按其合同执行。 [股票页面请求](../../wealth/src/pages/stock-detail/StockDetailPage.tsx#L196) · [指数页面请求](../../wealth/src/features/index-detail/controller/useIndexMinuteSeries.ts#L69)
2. **方案落点。** 删除业务传给 `calculate_index_minutes_recent()` 和 `calculate_stock_minutes_recent()` 的 `output_limit`，以及算子解析中的两条特殊上限分支。分钟来源按现有本地启用配置、标的类型、分钟周期和复权口径选择，复用 `calculate_with_source()` 返回行情位置和翻页所需信息。LLD 核定原入口调用方清零后删掉两层包装。同步修改六个 HTTP 入口、专用常量、参数说明、错误文案与回归。旧指数分钟审计脚本退出 5,000／10,000 根回包验收，数据完整性检查按原职责保留。改由实际 HTTP 路由验证每批 500 根正常续页、501 根在读行情前拒绝。历史已执行记录按当时合同保留。 [算子入口及上限](../../packages/technical_indicators/src/goldenshare_technical_indicators/service.py#L86) · [分钟特殊解析](../../packages/technical_indicators/src/goldenshare_technical_indicators/request_parser.py#L31) · [旧验收脚本](../../src/scripts/audit_index_minute_gold.py#L455)
3. **已确认保留量化结构和顶底识别。** 指数图的「量化结构(12,26,9)」与代码和原产品文档称的「顶底识别」是同一套 XXM 功能在本仓库的两个名称。本轮保留其页面、识别算法、预测、调试和 DG 生产。DG 日更和历史补录使用同一识别算法，把钝化、结构形成和消失事件写入「主要指数量化结构」数据集 `gold_major_index_quantitative_structure`，普通信号接口读取这份成品。2026-11-28 只读抽查 11 月 27 日分区，文件记录成功及 31 条事件。该抽查只核实分区内容，未查询 sensor 运行状态。 [页面名称与提示](../../wealth/src/features/index-detail/xxm/XxmLayerUi.tsx#L7) · [DG 计算和结果字段](../../lake_console/orchestrator/src/orchestrator/defs/io/major_index_quantitative_structure.py#L179) · [普通信号读取](../../src/biz/queries/wealth/market/index_detail_xxm/gold_query.py#L103)
4. **删共用的 10,000 根校验。** 量化结构的普通页面读取 DG 已生成事件；预测和调试会加载识别状态，默认展示 500 根时，历史输入最多 1,500 根。两者通过基础层共用参数检查，历史读取实际另按时间窗口、`max_rows`、分区和时限执行。删除共用的根数校验后，普通分钟的 500 根上限由普通分页入口及算子合同负责，量化结构仍用自身原有边界。验收覆盖普通分页的 500／501 和量化结构历史签名、实际读取的 1,500 根。 [识别取数计划](../../src/biz/queries/wealth/market/index_detail_xxm/source.py#L102) · [历史读取实际限制](../../src/foundation/clients/local_lake/major_index_mins_reader.py#L165) · [旧上限检查](../../src/foundation/clients/local_lake/major_index_mins_reader.py#L324)
5. **按两步落地本地修改。** 先实施本节，仅调整页大小、调用方式及旧上限。再执行 §7.1–7.2 的分钟起始日、三年限制和 §8 的股票日线修正，连同 §9 的本地指数周月线 `startDate` 整理。两步分别做对照验收，以便直接判断分页变化来自根数还是历史边界。 [分钟根数实施 LLD](technical-indicator-read-optimization-low-level-design-v1.md#minute-page-limit-lld) · [本地起始日实施 LLD](technical-indicator-read-optimization-low-level-design-v1.md#local-start-cleanup-lld)

<a id="local-stock-daily-dg-history-boundary"></a>

## 8. 本地股票日线以 DG 实际可用行情为历史边界

**2026-11-27 已确认。** 本地股票日线首批和续页以通过 DG 完整性审计的已发布行情为依据。业务后端把截止日和期望根数交给算子库，移除从股票身份补传 `list_date` 的逻辑。读取器按股票代码从截止日往前找实际有效日 K，有足够行情时取满请求根数。正常读到 DG 可用历史尽头仍不足时，返回实际根数并结束翻页。最早一根 DG 行情就是此功能使用的历史边界，无需比较是否等于证券上市日，也无需单独读取上市日、退市日、停牌或重建应有行情日历。当前本地日线页面仍通过算子返回的实际日期组装 `nextEndDate`。 [现行业务传参](../../src/biz/services/wealth/market/stock_detail/stock_daily_kline_service.py#L60) · [按根数向前读取](../../src/foundation/clients/local_lake/technical_indicator_price_locator.py#L951)

旧的按起止日期计算分支源于算子库最初的缺口检查设计。它用交易日历、股票存续和全日停牌推导一个日期区间内哪些日子本应有行情，再检查缺数。现行本地股票日线均走按根数路径，读取器直接采用已取得的实际行情日期。本阶段删除首批和续页的上市日注入和关联的提前返回，同时清理本地股票日 K 显式接受 `startDate` 后转成算子 `start` 的路径。旧区间分支在 §9 的消费者迁移完成后清理。 [原缺口检查设计](technical-indicator-operator-library-low-level-design-v1.md#L462) · [股票日 K 请求入口](../../src/biz/api/wealth/market/stock_detail.py#L86) · [现行读取分支](../../src/foundation/clients/local_lake/technical_indicator_price_source.py#L334)

验收直接检查首批、续页的算子参数及数据读取。既要验证 DG 有足够历史时返回请求根数，也要覆盖 DG 只有三根时返回三根并结束、首条 DG 行情晚于上市日时按 DG 到头、无可用行情时正常空页。恰好满页时，是否给出下一页游标取决于还有没有更早的实际行情。确认读取器无需为判断历史边界单独查生命周期或停牌数据，既有文件读取和复权错误继续按原规则报告。开工前 LLD 应列明现有数据读取、历史不足时的文件耗时、取消与同参重试，以及有界样本的最后验收。

<a id="remove-calculation-request-start"></a>

## 9. 公共 `CalculationRequest.start` 退场与实施顺序

**已确认的目标。** 本地和 Prod 的股票、指数 K 线均以截止时间为查询边界，分页按期望返回根数向前取历史。HTTP 请求中的 `startDate` 统一拒绝。业务查询一批 K 线时只把截止时间和期望返回根数交给算子库。先迁移仍使用 `start` 的调用方，再删除公共请求字段和只服务旧区间计算的代码。内部仍根据已选行情取得首根日期、预热起点和必要的查询边界。算子回包保留现有 `requested.start` 字段，新的计算结果固定为 `null`，实际首根使用 `range.actual_start`。股票月线原有的整段可用历史回包保持现有行为。

| 阶段 | 交付和验收结果 |
| --- | --- |
| 1. 普通分钟分页 | 六个入口每批最多 500 根，通过 500 根续页和 501 根读行情前拒绝的验收。量化结构的 1,500 根内部读取通过回归。 [阶段 1 复核](technical-indicator-read-optimization-low-level-design-v1.md#minute-page-limit-audit) |
| 2. 本地起始日清理 | 已清理分钟起始日和股票分钟三年限制、股票日线补传上市日和本地指数周月线起始日。首批、续页、短页、空页和未完成周期通过对照。 [阶段 2 复核](technical-indicator-read-optimization-low-level-design-v1.md#local-start-cleanup-audit) |
| 3. Prod 选页迁移 | 股票日线、当时走算子的上证日线和指数周月线改为从 PostgreSQL 同批选页、计算和组装。候选使用正式数据做只读回包和 SQL 对照。普通、调试及当时的指数成品日 K 分支均已退场 HTTP `startDate`。 [阶段 3 复核](technical-indicator-read-optimization-low-level-design-v1.md#prod-kline-stage3-audit) |
| 4. 删除公共 `start` | `CalculationRequest.start` 及旧区间读取分支已删除，日期、预热、翻页和回包合同的隔离对照通过。 [LLD §17.7 阶段 4 实施验收](technical-indicator-read-optimization-low-level-design-v1.md#remove-calculation-start-lld) |
| 5. 指数日 K 带九转并统一计算 | 主要指数普通和调试日 K 统一由算子同批计算，单页最多 500 根，首屏盘口改读已核实的基础行情。正式只读补充验收通过。 [后端正式验收](technical-indicator-nine-turn-low-level-design-v1.md#prod-index-daily-alignment-formal-audit) |
| 6. 指数页面切换 | 日线图、续页和技术面改读日 K 同批九转，前后端同批发布。正式业务请求通过，核对窗口内旧日线九转请求为零。 [阶段 6 正式验收](technical-indicator-nine-turn-low-level-design-v1.md#index-daily-nine-turn-stage-6-prod-acceptance) |
| 7. 独立日线九转退场 | 旧路由、专用查询和页面补查已清理。线上旧地址返回 404，OpenAPI 无该路径，上证同参 500 根日 K 回包对照通过。 [阶段 7 正式验收](technical-indicator-nine-turn-low-level-design-v1.md#index-daily-nine-turn-stage-7-prod-acceptance) |

实施依赖、读数预算和回归条件见 [本地起始日 LLD](technical-indicator-read-optimization-low-level-design-v1.md#local-start-cleanup-lld)、[Prod 选页迁移 LLD](technical-indicator-read-optimization-low-level-design-v1.md#prod-recent-kline-lld)和[公共请求退场 LLD](technical-indicator-read-optimization-low-level-design-v1.md#remove-calculation-start-lld)。旧 Prod 成品日 K 和 2,000 根单页对照属于阶段 3 的历史记录。主要指数趋势通道扩围已复用统一后的日线计算和分页，正式发布验收见[趋势通道扩围 LLD](technical-indicator-kline-composition-refactor-low-level-design-v1.md#major-index-daily-trend-channel-stage3-audit)。

### 9.1 阶段 3 的改动边界

以下记录阶段 3 交付时的行为。旧 Prod 成品日 K、无游标回包及 2,000 根单页，在统一日线阶段按 [九转方案 §7.1](technical-indicator-nine-turn-plan-v1.md#prod-index-daily-source-alignment)退场。

阶段 3 的算子取数迁移限于 Prod 股票日线、上证走算子的日线、指数周线和指数月线。沿用算子库现有的 `PriceSource` 接口，本地继续由 DG 读取器读文件，Prod 由 PostgreSQL 读取器查表，两套业务后端各自沿用现有的业务规则。改动集中在 Prod 选页、同批行情复用及对应的回包接线。HTTP 起始日退场覆盖所有股票、指数普通和调试 K 线入口的相应分支。 [数据源接口](../../packages/technical_indicators/src/goldenshare_technical_indicators/sources/contracts.py#L196) · [运行时装配](../../src/app/runtime/technical_indicators/composition.py#L58)

业务后端给算子库传 `end` 和 `latest_rows`，分别表示截止日和本批期望返回根数。业务先确定证券身份和截止日，PostgreSQL 读取器在自己的只读可重复读事务里选本页、取预热并核对与本批行情有关的完整性。算子库再把同一批行情、指标和业务所需日期交给组装，业务无需再读本页行情。 [实现及读取边界](technical-indicator-read-optimization-low-level-design-v1.md#prod-recent-kline-lld)

- **股票日线。** 计算和回包复用本页股票日线。换手率、量比和股票复权因子从各自来源取得。缺数检查覆盖本页实际行情及预热范围，沿用交易日历、股票存续和全日停牌规则。保留以请求截止日判断的延迟和空页状态。仍可用更早的截止日请求一批，Prod 股票日线的回包无 `nextEndDate`。
- **上证算子日线。** 按应有开市日选页，页面目标起点仍是 2010-01-04，更早行情供现行预热使用。复用同批的四价、量额、昨收和涨跌，保留原游标。价格输出由业务明确指定，取数根数与九转清单各自独立。Prod 指数日 K 随页增加九转归阶段 5。 [现行目标起点和接线](../../src/app/dependencies/index_daily_technical_indicators.py#L24) · [九转阶段 5](technical-indicator-nine-turn-low-level-design-v1.md#index-daily-nine-turn-stage-5)
- **指数周线和月线。** 从同一批周期行情取得本页内容、指标输入和下一页截止日，按原规则处理实际收盘日、未完成周期和后发版本。
- **Prod 指数成品日 K。** 其他指数日线和上证 `501–2,000` 根请求仍读 `core_serving.index_factor_pro`，按截止日倒序取最近的期望根数。删除 HTTP 起始日绑定、由该参数产生的查询下界，以及调用方的 K 线请求字段。历史通过现有截止日和根数请求，日线成品路径的 2,000 根上限继续有效。 [成品查询](../../src/biz/queries/wealth/market/index_detail/index_detail_query.py#L229) · [指数普通与调试接口规则](technical-indicator-read-optimization-low-level-design-v1.md#prod-kline-start-date-retirement)

既有 Prod 只读 SQL 对照用于选择样本。开工前冻结当前交付版的正式只读 HTTP 基线。按同一标的、截止日和根数核对候选回包、原错误和游标，记录业务 SQL 次数及同一批行情的重复读取情况。样本、取消重试及读取预算以 LLD §16.3 为准。阶段 3 候选已通过独立审计，正式读数及管理员批准的四次补测见 LLD §16.4。 [旧 SQL 评估](technical-indicator-read-optimization-low-level-design-v1.md#prod-read-optimization-evaluation) · [正式对照与开工条件](technical-indicator-read-optimization-low-level-design-v1.md#prod-kline-baseline-acceptance) · [实际验收结果](technical-indicator-read-optimization-low-level-design-v1.md#prod-kline-stage3-audit)

### 9.2 算子库遗留回归清理

恢复算子库测试目录的完整收集和运行。将仍依赖旧请求、旧结果类型和历史验收执行状态的测试迁到当前算子及数据源合同，保留有效的公式、分页、失败和资源释放覆盖。历史报告保留为原轮证据。范围限算子库回归与说明，验收使用隔离数据，先跑算子库目录，再核对仓库全量结果。 [测试修复 LLD](technical-indicator-read-optimization-low-level-design-v1.md#operator-legacy-test-repair)

## 10. Prod 股票日 K 展示和指标预热从上市日开始

田野（920023.BJ）于 2023-02-02 上市。查询截至 2026-12-17 的 500 根日 K 时，旧查询另外取了 500 根预热，其中 60 根早于上市日。日期检查正确拒绝了这些记录，个股详情日 K 请求因此返回 500。

在 PostgreSQL 股票日线读取器中，把原有的股票生命周期查询提前到选页之前。按同一个上市日限制展示、预热和判断是否还有更早行情的查询。沿用原有指标公式、复权和上市后缺口检查。DG 在[生成股票日线](../../lake_console/orchestrator/src/orchestrator/defs/duckdb_sql.py#L316)时已按上市日过滤，沿用 §8。指数、其他周期、资金统计、配置和正式数据均不改。

本步只做代码和隔离回归。按 [LLD §18](technical-indicator-read-optimization-low-level-design-v1.md#prod-stock-listing-date) 的查询预算和失败处理验证短页、预热不足、空页与真实缺口。田野应展示 500 根，另用 440 根预热。上线后单独复验页面。
