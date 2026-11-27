# 技术指标算子库读取优化方案 v1

**2026-11-23｜本轮已完成。** 阶段 1 至 4 已在 `dev-interface` 提交并通过复核，阶段 5 已完成 Prod 只读评估。现有 Prod 路径继续使用。若后续确认要改 Prod，建议优先做上证综指日线和股票日线。 [本地交付记录](technical-indicator-read-optimization-low-level-design-v1.md#local-read-optimization-closeout) · [Prod 评估结果](technical-indicator-read-optimization-low-level-design-v1.md#prod-read-optimization-evaluation)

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

**2026-11-27｜衔接事项已核对。** 本地股票分钟线、指数七频分钟行情和指标、指数日线与分钟九转均已接入并按各自范围验收。趋势通道已在独立专项验收收尾。ETF 和 Prod 扩围按独立需求决定，本读取优化专项已无待开发阶段。 [股票分钟验收](technical-indicator-stock-minute-low-level-design-v1.md#stock-minute-phase-three-acceptance) · [指数分钟验收](../../wealth/docs/pages/index-detail/index-detail-low-level-design-v1.md#index-minute-kernel-stage-3-acceptance) · [指数日线九转验收](technical-indicator-nine-turn-low-level-design-v1.md#local-index-nine-turn-phase-two-audit) · [指数分钟九转验收](technical-indicator-nine-turn-low-level-design-v1.md#local-index-nine-turn-phase-three-audit) · [趋势通道专项](technical-indicator-trend-channel-low-level-design-v1.md#trend-channel-closeout)

## 2. 通用取数方式

1. **业务传截止日和根数。** 算子库增加「截至某个日期或时间，取最近 N 根」的内部调用方式。调用方传标的、周期、复权口径、指标、包含该时刻的截止点和返回根数。上游明确给出起始日期时，用它限制可返回的目标行情。已有明确起止范围的计算调用继续用原合同。当前 `output_rows` 是上限，只改上限无法替代本次取数能力。 [计算请求](../../packages/technical_indicators/src/goldenshare_technical_indicators/contracts.py#L48) · [现有根数上限](../../packages/technical_indicators/src/goldenshare_technical_indicators/service.py#L78)
2. **从实际行情选中目标记录。** 从截止点往前按时间排序，匹配该标的的记录才计一根。达到目标根数就确定本页。到数据历史起点时，返回实际可用根数。已有的业务历史下限仍约束返回范围。算子库按原有指标预热规则读取目标之前的记录，预热行情只用于计算。500 根是现有日 K 页的返回上限，部署给出较低上限时按现行限制执行。请求超限按对应接口的既有规则处理。 [前端日 K 页大小](../../wealth/src/shared/charts/dailyChartRequestLimits.ts) · [股票日 K 请求校验](../../src/biz/services/wealth/market/stock_detail/stock_daily_kline_calculations.py#L42)
3. **DG 按批查实际文件。** 按截止点和候选分区的目录日期形成一批路径，交给 DuckDB 批量读取所需字段。按标的和日期或时间过滤，倒序取所需记录。日线批量读取直接使用 DG 已发布的数据，按现有字段读取，省掉读取前逐文件检查表头和查找证券。候选范围内根数不足时，向更早的分区补读，复用已取得的记录。对单个周线或月线成品文件，用标的和周期范围读取所需数据。`LIMIT` 约束查询返回行数，候选文件范围、实际打开次数和内存开销分别验收。现有股票复权因子读取已经使用多文件查询，见 [DG 读取器](../../src/foundation/clients/local_lake/technical_indicator_price_source.py#L383)。
4. **同一批数据交给算子与组装层。** 记录按时间升序交付。计算结果提供每根的实际时间、现有行情和指标结果，读取层同时交付同源展示字段。本页最早记录之前如有更早一根，其实际时间供业务生成 `nextEndDate`。预热已经读到那一根时直接复用。没有更早可返回的行情时，业务返回空游标。算子库提供行情日期，业务负责首屏、续页和 HTTP 字段。
5. **沿用现有计算和错误口径。** 一次请求中的算子共用同一批标准行情。股票日线不复权行情与股票复权因子仍是前复权计算输入，复权基准与价格计算规则沿用现有实现。既有的单位、预热精度、指标公式、九转显示、日期时区、数据源归属、输出上限、取消和错误分类均按对应合同验收。业务正常空页与数据读取故障分别处理。一次调用的行情、预热和交接数据随请求释放，失败或取消后相同参数重新执行。

## 3. 本地日线接口

### 3.1 股票日线

- `/kline` 把截止日和根数交给算子库。DG 股票不复权日线同次读出计算用价，以及昨收、涨跌额、涨跌幅。业务使用返回的实际日期从 DG 股票每日指标补换手率、量比。两项每日指标由业务组装。
- **缺口由 DG 检查。** DG 的 Silver 股票日线覆盖检查按上市退市状态和全日停牌，核对当日应有的股票是否齐备。算子库按实际日 K 计数，取消本地股票日线请求中的逐日停牌查询及用交易日历、上市退市区间重建应有日期的历史缺口检查。字段、价格和复权因子错误仍按现有合同报告。页面确定日期所需的交易日历另有业务用途。 [DG 股票日线覆盖检查](../../lake_console/orchestrator/src/orchestrator/defs/checks/stock_daily_checks.py#L1135) · [当前内核检查](../../src/foundation/clients/local_lake/technical_indicator_price_source.py#L338)
- **股票首屏的行情状态由 `/kline` 生成。** `/page-init` 确定页面日期和股票身份。首屏 `/kline` 用请求的截止日与末根实际日 K 日期生成行情状态，盘口也从同一根行情组装。比如请求截至周五、末根为周四，页面日期仍为周五，盘口日期为周四。这项比较直接用已有日期，无需再查交易日历。日 K 首屏和续页沿用现有 `tradeDate`、`endDate` 和 `nextEndDate`，续页更新本批 K 线和指标。九转随本批日 K 返回，前端仍只显示 1–9。 [股票初始化](../../src/biz/queries/wealth/market/stock_detail/stock_detail_query_service.py#L60) · [日 K 状态与盘口](../../src/biz/services/wealth/market/stock_detail/stock_daily_kline_service.py#L150)
- 当前两个接口都读取股票身份和市场日期上下文。`/kline` 用这些信息校验标的、限定上市起点和组装现有 `pageContext`。LLD 要将这些业务所需信息与行情选页、历史缺口检查的读取分开核算。 [日 K 请求准备](../../src/biz/queries/wealth/market/stock_detail/stock_detail_query_service.py#L156)

### 3.2 指数日线

**本地日线参数修正（2026-11-27）。** 管理员确认本地指数日线没有调用方使用 `startDate`，日线不提供指定起始日的查询。普通和调试日 K 只接受截止日与期望根数，传入 `startDate` 按现有未知参数规则报错。后端移除自动填入指数历史起点的逻辑，由 DG 读取器按既有指数起点、实际行情和预热规则决定读取范围及下一批日期。同一条 HTTP 路径也承载周月线，参数说明需标明适用周期。验收范围和文件见[LLD](technical-indicator-read-optimization-low-level-design-v1.md#local-index-daily-end-and-count)。

- **首次 `/page-init` 判断整个页面的行情更新情况。** 业务按交易日历确定应更新日期，从普通指数日线取到实际可用的行情，并把 `asOfTradeDate` 返回给前端。比如周五晚上应有周五行情而 DG 最新到周四，首屏就以周四为此次页面的实际截止日，更新状态仍由这一环节确定。 [指数初始化](../../src/biz/queries/wealth/market/index_detail/index_detail_page_query_service.py#L76)
- **常规 `/kline` 首屏和续页省掉第二次查日历选页和重判整页最新状态。** 首屏根据 `asOfTradeDate`，续页根据上批 `nextEndDate`，直接取最近 N 根实际指数日 K。同次带回四价、量额、昨收及涨跌字段。依据实际行情决定下一批从哪天开始，`meta.endDate` 继续反映调用方请求的截止日。`/kline` 按本批真实结果报告空页或部分指标缺失，前端仍使用这些状态。 [前端首屏](../../wealth/src/features/index-detail/controller/useIndexDetailController.ts#L99) · [前端续页](../../wealth/src/features/index-detail/controller/useIndexDailyHistory.ts#L162) · [状态消费](../../wealth/src/features/index-detail/model/indexDetailState.ts#L39)
- 现行 API 还允许直接传休市日或省略截止日。仓库里常规页面和调试页均明确传截止日。保留已有直接请求的日期与状态口径，所需日期由业务按对应请求解析。例如直接请求截至周日，回包 `meta.endDate` 仍是周日，周五开市且数据到齐时，期望和实际日期均为周五。保留现有 `pageContext` 与 `dataStatus` 字段。处理这些日期语义时，以所需日期为范围。 [休市日回归](../../tests/app/technical_indicators/test_index_daily_kline_integration.py#L138)
- 指数历史行情完整性是现有的另一项检查。代码级设计单独对账 DG 指数日线覆盖检查和内核已有缺数行为，沿用现行的缺数处理口径。股票日线已确认的停牌检查调整只适用于本地股票日线。 [DG 指数日线检查](../../lake_console/orchestrator/src/orchestrator/defs/checks/index_daily_checks.py#L1101) · [内核日期对齐](../../packages/technical_indicators/src/goldenshare_technical_indicators/sources/session.py#L141)
- **指数首屏沿用现有接口分工。** `/page-init` 取截止日及以前最新的一根普通指数日 K，组装盘口，并用其实际日期查询估值、换手率和成分股涨跌统计。当天无行情时，读取器会向前查到最近有记录的一天，最终只使用一根日 K。首批 `/kline` 按这根的日期查整批行情，允许两个接口读到同一根。本轮消除的是同一次 `/kline` 内重复选页和读取同批行情。 [指数首屏取数](../../src/biz/queries/wealth/market/index_detail/index_detail_page_query_service.py#L76) · [查最新一根](../../src/foundation/clients/local_lake/index_daily_reader.py#L98) · [按实际日期查每日指标和成分数据](../../src/biz/queries/wealth/market/index_detail/index_detail_page_query_service.py#L106)

## 4. 指数周月线和 5 分钟线

### 4.1 指数周线、月线

运行时继续读取 DG 正式指数周线和月线成品。请求按标的、周期和日期范围取得目标及预热记录，复用成品字段完成行情与指标组装。自然周期起始日用于排序和对齐，实际行情截止日用于回包显示和更新状态。遇到空页、节假日短周、当周或当月尚未更新时，沿用已有的预期日期、历史分页和状态规则。若有业务需要用到最早或最新成品的日期，由读数结果提供或按需核对，避免再扫一遍同一批价格。 [原指数周月线方案](technical-indicator-index-period-plan-v1.md) · [当前周月线回包](../../src/biz/queries/wealth/market/index_detail/index_detail_period_kline_query_service.py#L95)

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
