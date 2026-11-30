# 股票与指数 K 线指标组装架构改进方案 v1

**状态**　2026-11-27，三个阶段均已通过验收。本次架构改造完成。

2026-11-30，主要指数日线趋势通道扩展已上线并收尾。阶段 1 后端、阶段 2 页面通过隔离验收，阶段 3 的本地和 Prod 正式业务核验通过。发布时额外重启的八个服务已复核，管理员确认本次收尾。 [实施设计](technical-indicator-kline-composition-refactor-low-level-design-v1.md#major-index-daily-trend-channel-lld) · [阶段 1 验收](technical-indicator-kline-composition-refactor-low-level-design-v1.md#major-index-daily-trend-channel-stage1-audit) · [阶段 2 验收](technical-indicator-kline-composition-refactor-low-level-design-v1.md#major-index-daily-trend-channel-stage2-audit) · [阶段 3 验收及收尾](technical-indicator-kline-composition-refactor-low-level-design-v1.md#major-index-daily-trend-channel-stage3-audit)

逐行审计、文件和函数迁移对照及验收见[架构改进 LLD](technical-indicator-kline-composition-refactor-low-level-design-v1.md)。

## 1. 目标与范围

股票和指数详情的日线、周线、月线在拿到算子结果后，由各自的业务服务组装接口回包。业务服务负责选择本请求的指标、对齐行情和日期、组装分页与状态。指标组装函数只负责把已算好的结果变成业务字段，由业务服务直接调用。

- **股票**保留现有日线和周月线各自 `assemble()` 的结构。已确认将 `index_stock_calculation_results()` 改名为 `build_stock_calculation_field_map()`，函数留在原股票文件，迁移日线、周月线和对应测试的引用。股票与指数分别维护各自的结果处理。
- **指数**将已经走算子库的日线和周月线的回包组装移入各自的业务服务。指数的 `compose/` 按指标拆文件，日线和周月线调用所需函数。去掉算子指标先写进旧行情列、再从旧行情列读取的步骤。
- **行为基线**为当前工作区实现。接口地址、请求分支、算子清单与参数、算法与预热、数据来源及读取次数、单位与日期、分页游标、字段、空值、错误和诊断都按原行为验收。现有读预计算指标的指数日线入口仍沿现行逻辑运行。
- **并行事项**　暂停 Prod 股票日线九转阶段二的旧独立接口与专用能力清理。`9d7e10c04` 已在源码中完成阶段一的 Prod 股票日 K 接入，本次以此为基线。主要指数趋势通道扩展已确认方向，实施内容见 §5，属于后续功能改造。分钟线、数据集及线上部署均在本次架构改进范围之外。 [九转原方案](technical-indicator-nine-turn-plan-v1.md)

## 2. 代码依据

| 现行位置 | 行为和改造理由 |
| --- | --- |
| [股票指标映射](../../src/biz/services/wealth/market/stock_detail/stock_kline_factor_mapper.py) | `index_stock_calculation_results()` 按指标 ID 和参数建立字段字典，值引用原结果列。这里的 `index` 是建立索引。股票 `assemble()` 直接用这个字典，按当前 K 线下标取原算子字段组装。 |
| [指数日线查询](../../src/biz/queries/wealth/market/index_detail/index_detail_kline_query_service.py) | `apply_calculated_kline_factors()` 校验公共指标实例数、列及根数，再把 `hist` 等值逐根写回 `macd_bfq` 等旧字段。`_calculated_daily_response()` 用旧行情行组装公共指标。上证四轨已经按原算子字段直接组装。 |
| [指数周月线查询](../../src/biz/queries/wealth/market/index_detail/index_detail_period_kline_query_service.py)与 [App 周月线装配](../../src/app/dependencies/index_period_technical_indicators.py) | 周月线继承日线查询类，调用日线文件中的指标转换和缺失检查。App 的周月线入口也从日线查询文件导入 `SSE_DAILY_CALCULATIONS`。查本页周期和日期属于周月线，公共指标清单、校验和组装属于指数日线与周月线共用的代码。 |
| [指数行情字段映射](../../src/biz/services/wealth/market/index_detail/index_detail_field_mapper.py) | `build_kline_bar()` 和 `build_index_sse_daily_kline_bar()` 共用行情字段和四组公共指标。直接读预计算结果的日线仍会用 `build_kline_bar(row)`。算子链路可复用行情字段转换，从已校验的算子字段直接构造同一套接口类型。 |
| [股票及指数的 App 装配](../../src/app/dependencies/stock_daily_technical_indicators.py) | 指数日线和周月线从股票日线入口导入只读数据库会话。把会话移到 `src/app/runtime/technical_indicators/read_session.py`，三个入口分别引用，沿用原只读、超时和清理规则。该迁移只涉及 App 的资源管理。 |

用 CodeGraph `codegraph_explore` 查了股票日线、周月线到指标函数的调用，以及指数日线、周月线到字段映射的依赖。随后核对了 App 入口、现有查询、普通与 debug 回包、前端 K 线及历史加载消费者和相关测试。本文依据的是当前源码，图中的目标文件和函数以本次评审为准。

## 3. 股票目标流程

以下两图中，`stock_detail/` 和 `nine_turn/` 均相对于 `src/biz/services/wealth/market/`，`app/dependencies/` 相对于 `src/`。从逐根组装节点引出的各个指标函数，均由该 `assemble()` 调用并取回结果。股票业务组装只调整已确认的函数名及引用。两个 `assemble()` 各自组织原业务逻辑。需要 PostgreSQL 会话的请求由 App 入口调用 `src/app/runtime/technical_indicators/read_session.py:open_technical_indicator_read_session()`。

### 3.1 日线

```mermaid
flowchart TD
    API["src/biz/api/wealth/market/stock_detail.py<br/>get_stock_detail_kline()"] --> App["app/dependencies/stock_daily_technical_indicators.py<br/>StockDailyKlineAppBackend.work()"]
    App -->|"本地 DG"| DG["stock_detail/stock_daily_kline_service.py<br/>StockDailyKlineService.prepare_recent()<br/>calculate_with_source() 取得原行情和指标，按原规则读股票日线基础指标"]
    App -->|"Prod"| Prod["stock_detail/stock_daily_kline_service.py<br/>StockDailyKlineService.prepare()<br/>App 调用 build_calculation_request() 和 calculate()"]
    DG --> Entry["stock_detail/stock_daily_kline_service.py<br/>StockDailyKlineService.assemble()<br/>_validate_result() 按原规则检查结果"]
    Prod --> Entry
    Entry --> Map["stock_detail/stock_kline_factor_mapper.py<br/>build_stock_calculation_field_map()<br/>一次按指标 ID 与参数整理原结果列"]
    Map --> Bar["StockDailyKlineService.assemble()<br/>逐根用同一个下标读取前复权价格和技术指标"]
    Bar --> Common["stock_detail/stock_kline_factor_mapper.py<br/>build_stock_common_factors()"]
    Common --> MA["build_stock_ma_factors()<br/>按原七个周期取 MA"]
    Common --> BOLL["build_stock_boll_factors()<br/>取上轨、中轨、下轨"]
    Common --> MACD["build_stock_macd_factors()<br/>取 dif、dea、hist"]
    Common --> KDJ["build_stock_kdj_factors()<br/>取 k、d、j"]
    Bar --> Trend["stock_detail/stock_kline_factor_mapper.py<br/>build_stock_trend_channel_factors()<br/>取四轨，放入日线 factors.trendChannel"]
    Bar --> Price["stock_detail/stock_detail_field_mapper.py<br/>build_kline_bar() · 组装单根行情<br/>assemble() 构造 StockDailyKlineBarDto"]
    Bar --> Nine["nine_turn/nine_turn_response_policy.py<br/>build_nine_turn_marker()<br/>按日线交易日组装九转标记"]
    Bar --> Out["StockDailyKlineService.assemble()<br/>build_page_context()、build_data_status()<br/>放入 bars、nineTurnMarkers、meta 和原 debugInfo"]
    Out --> First["本地首屏 · build_quote_from_kline_bar()<br/>LocalStockDetailFirstKlineResponseDto"]
    Out --> Page["本地其余分页请求<br/>LocalStockDetailPagedKlineResponseDto"]
    Out --> Normal["普通日线回包<br/>StockDetailKlineResponseDto"]
```

本地首屏的报价仍从最后一根 K 线构造，原分页请求继续使用 `nextEndDate`。空结果、合同行为及响应类型分支见 [股票日线服务](../../src/biz/services/wealth/market/stock_detail/stock_daily_kline_service.py) 和 [App 日线装配](../../src/app/dependencies/stock_daily_technical_indicators.py)。

### 3.2 周线、月线

```mermaid
flowchart TD
    API["src/biz/api/wealth/market/stock_detail.py<br/>get_stock_detail_kline() · period=week 或 month"] --> App["app/dependencies/stock_daily_technical_indicators.py<br/>StockDailyKlineAppBackend.work() → _work_period()"]
    App --> Prepare["stock_detail/stock_period_kline_service.py<br/>StockPeriodKlineService.prepare()<br/>按本地或 Prod 原路径准备上下文和停牌资料"]
    Prepare --> Calc["同一文件 · StockPeriodKlineService.calculate()<br/>calculate_with_source() 返回原周月线行情、指标和周期信息"]
    Calc --> Entry["同一文件 · StockPeriodKlineService.assemble()<br/>按 source_facts 确定最新一期覆盖情况和显示日期"]
    Entry --> Map["stock_detail/stock_kline_factor_mapper.py<br/>build_stock_calculation_field_map()"]
    Map --> Bar["StockPeriodKlineService.assemble()<br/>逐根按 source_as_of 与 period_bars 读取行情和指标"]
    Bar --> Common["stock_detail/stock_kline_factor_mapper.py<br/>build_stock_common_factors()"]
    Common --> MA["build_stock_ma_factors()"]
    Common --> BOLL["build_stock_boll_factors()"]
    Common --> MACD["build_stock_macd_factors()"]
    Common --> KDJ["build_stock_kdj_factors()"]
    Bar --> Price["stock_detail/stock_detail_field_mapper.py<br/>build_kline_bar() · 组合行情与 StockKlineFactorDto"]
    Bar --> Nine["nine_turn/nine_turn_response_policy.py<br/>build_nine_turn_marker()<br/>使用与周月 K 线同一个显示日期"]
    Bar --> Out["StockPeriodKlineService.assemble()<br/>build_page_context() · 沿用周月线状态和 nextEndDate<br/>返回 StockDetailPeriodKlineResponseDto"]
```

周线和月线各自的取数范围、最新一期显示日期和 `meta.limit` 继续由原服务处理。两者都返回已经接入的九转，公共指标为 MA、BOLL、MACD、KDJ。 [股票周月线服务](../../src/biz/services/wealth/market/stock_detail/stock_period_kline_service.py)

## 4. 指数目标流程

图中 `queries/index_detail/` 指 `src/biz/queries/wealth/market/index_detail/`。`services/index_detail/` 和 `services/nine_turn/` 均位于 `src/biz/services/wealth/market/`。现有 API 与 App 入口保留，`IndexDailyKlineService`、`IndexPeriodKlineService` 和 `compose/` 是拟新增位置。

```mermaid
flowchart TD
    API["src/biz/api/wealth/market/index_detail.py<br/>query_kline_response() · 沿用现行路由选择"]
    API -->|"日线 · 已接算子路径"| DA["src/app/dependencies/index_daily_technical_indicators.py<br/>run_index_daily_kline()"]
    API -->|"周线或月线"| PA["src/app/dependencies/index_period_technical_indicators.py<br/>run_index_period_kline()"]
    API -->|"日线 · 读现有预计算结果"| Old["queries/index_detail/index_detail_kline_query_service.py<br/>query_kline() → 原 build_kline_bar(row)<br/>沿用原数据来源和回包"]
    DA --> DQ["queries/index_detail/index_detail_kline_query_service.py<br/>_build_recent_daily_kline() 或 _build_calculated_daily_kline()<br/>准备日线行情，沿原路径调用算子"]
    PA --> PQ["queries/index_detail/index_detail_period_kline_query_service.py<br/>read_page() → query_period_kline()<br/>准备周期行情，沿原路径取得算子结果"]
    DQ -->|"原行情、日期、原算子结果"| DS["services/index_detail/index_daily_kline_service.py<br/>IndexDailyKlineService.assemble()"]
    PQ -->|"原行情、周期日期、原算子结果"| PS["services/index_detail/index_period_kline_service.py<br/>IndexPeriodKlineService.assemble()"]
    DS -->|"校验后逐根调用"| Common["services/index_detail/compose/<br/>ma.py · build_index_ma_factors()<br/>boll.py · build_index_boll_factors()<br/>macd.py · build_index_macd_factors()<br/>kdj.py · build_index_kdj_factors()"]
    PS -->|"校验后逐根调用"| Common
    DS -->|"现行有四轨的上证日线"| Trend["services/index_detail/compose/trend_channel.py<br/>build_index_trend_channel_factors()"]
    DS -->|"现行内联九转的本地日线"| Nine["services/nine_turn/nine_turn_response_policy.py<br/>build_nine_turn_marker()"]
    DS --> Price["services/index_detail/index_detail_field_mapper.py<br/>build_index_kline_bar_fields() · 组装行情字段"]
    PS --> Price
    DS --> Daily["日线 assemble() 收齐各函数返回值<br/>组装原日线类型、分页、状态与缺项数"]
    PS --> Period["周月线 assemble() 收齐各函数返回值<br/>组装原周月线类型、分页、状态与缺项数"]
    Daily --> Return["普通回包或沿用现有 debug_response.kline_response()"]
    Period --> Return
```

### 4.1 取数、校验与回包由谁负责

| 位置 | 目标职责 |
| --- | --- |
| 日线、周月线查询文件 | 保留各自的行情和辅助字段读取、日期窗口及游标准备、算子调用时机。日线和周月线各自把已取得的数据交给自己的 `assemble()`。原本地周月线从 `read_page()` 接收算子结果，Prod 在 `query_period_kline()` 中取得结果，调用时机保持一致。 |
| `services/index_detail/index_daily_kline_service.py` | `IndexDailyKlineService.assemble()` 按原日线规则核对日期、实例参数、版本、字段、根数，组装指数普通日线和上证日线现有类型。本地九转、上证四轨、空页、状态和游标按现行规则得到。 |
| `services/index_detail/index_period_kline_service.py` | `IndexPeriodKlineService.assemble()` 按周月线原规则对齐 `times`、`source_as_of` 与本页周期日期，沿用原行情单位换算、状态和游标。使用公共指标组装函数，保留现行校验范围。 |
| 指数日线、周月线共同依赖的模块 | 移出 `SSE_DAILY_CALCULATIONS` 代表的原公共指标清单、两条算子路径通用的字段和缺项判定，以及周月线从日线父类借用的身份与查询依赖。公共清单保留原参数与顺序，由业务入口附加自己需要的算子。周月线去掉对日线查询类的继承和对日线文件的导入。身份和日历等沿用已有查询能力。 |
| `services/index_detail/compose/` | 各文件接收已校验的本指标结果列和当前下标，返回该指标的原接口类型。MA 按原周期取值，BOLL/KDJ 用原结果列，MACD 将 `hist` 直接写到接口对象的 `macd`，趋势通道将四轨映射到现有字段。计算、取数、接口分支、分页和整份回包都在调用方完成。 |

指数的 `apply_calculated_kline_factors()` 在算子链路同时承担校验和写入旧列。迁移时先保留它对指标实例、字段及长度的原检查，再移除向行情行写入 `macd_bfq` 等技术指标旧列的操作。缺项统计直接看已对齐的行情和算子列，原先按有效历史判断 MA、BOLL 空值的规则照用。旧列仍是直读预计算结果入口的输入，由该入口现有的 `build_kline_bar(row)` 处理。`compose/macd.py` 的目标调用关系为 `hist → build_index_macd_factors() → factors.macd.macd`。无需为此引入按周期分发的注册表或新的继承体系。

<a id="major-index-daily-trend-channel-plan"></a>

## 5. 后续功能改造：主要指数日线趋势通道

在本地和 Prod 为指数详情页现有 `majorIndices / CN_A` 名单内的十个指数提供**日线**趋势通道。股票、指数周月线和分钟线沿用各自的计算和接口合同。本功能基于已完成正式验收的指数日 K 统一计算、现有页面分页和旧独立九转接口退场版本，实施和验收独立于上文的架构改造。 [主要指数名单](../../src/biz/services/wealth/config/definitions/major_indices.cn_a.v1.json) · [现行日线方案](technical-indicator-nine-turn-plan-v1.md#prod-index-daily-source-alignment) · [九转专项收尾](technical-indicator-nine-turn-low-level-design-v1.md#index-daily-nine-turn-stage-7-prod-acceptance)

**管理员已确认的计算与展示。** 趋势通道继续由现有算子固定预热 **500 根**，到有效历史起点前置不足时用实际已有行情。中证 A500 留存样本的 `0.020596617` 点差异已接受。本次扩展以固定预热规则及同输入四轨计算正确为验收口径，保留从起点连续计算的偏差记录。原专项的 `0.01` 点不作为扩展开工或验收门槛，`0.02` 点也不设为新的统一上限。每页返回仍最多 **500 根**。上证综指有首批四轨时继续默认显示趋势通道，其他主要指数默认均线，用户可点选趋势通道。 [原算子与误差记录](technical-indicator-trend-channel-plan-v1.md#3-计算预热与返回) · [本次回放证据与验收](technical-indicator-kline-composition-refactor-low-level-design-v1.md#major-index-daily-trend-channel-precision)

| 位置 | 后续改动与验证 |
| --- | --- |
| 名单与算子 | `IndexDetailUniverseService` 继续从 `majorIndices / CN_A` 校验指数。普通和调试日线复用统一入口，在 `index_daily_calculations()` 追加 `trend_channel`。本地复用 DG 普通指数日线，Prod 复用基础指数日线服务表。盘口与日 K 沿用各自环境的同一起点，Prod 上证保留展示起点之前的价格预热。业务传截止日和期望根数，读取器按已有规则确定预热和游标。 [日线算子清单](../../src/biz/services/wealth/market/index_detail/index_kline_calculations.py) · [读数和分页 LLD](technical-indicator-nine-turn-low-level-design-v1.md#prod-index-daily-source-alignment-lld) |
| 日 K 回包 | 每次首批和续页共用一批行情、一次联合计算。每根有效日 K 的 `factors.trendChannel` 返回四个有限数值，空页照常返回空数组。行情、原指标、九转和 `nextEndDate` 沿用现有合同。同步普通、调试、OpenAPI 和前端类型。坏结果走日 K 整页失败和同参重试。 [日线组装](../../src/biz/services/wealth/market/index_detail/index_daily_kline_service.py) · [调试投影](../../src/biz/queries/wealth/market/index_detail/debug_response.py) |
| 页面 | `supportsTrendChannel` 与日线图层选项随盘口能力声明。首批和续页分别消费同页四轨，趋势通道选项只控制绘制，技术面摘要用首批最后一根，翻页和切换图层不改变摘要。换周期、换指数、失败重试继续走现有日 K 生命周期。 [四轨适配](../../wealth/src/features/index-detail/api/indexDetailViewModelAdapter.ts) · [历史加载](../../wealth/src/features/index-detail/controller/useIndexDailyHistory.ts) |

先完成后端和接口合同的隔离对照，再完成页面和普通、调试入口的隔离浏览器验收。后端与财富前端同批发布，使用固定样本做有界正式只读核验。以首批、续页、历史到头、原字段和读取次数对照判定通过。具体文件、读数和失败恢复见 [扩展 LLD §10](technical-indicator-kline-composition-refactor-low-level-design-v1.md#major-index-daily-trend-channel-lld)。

**阶段 2 实施边界。** 使用阶段 1 的后端回包，在普通与调试页面复用同一套首批、续页和四轨适配，保留上证的默认显示规则。浏览器用隔离 PostgreSQL 驱动实际盘口和日 K，核对上证、深证成指和中证 A500。其他配置代码、周期、坏回包和取消由定向回归覆盖，关键状态在浏览器复核。记录每次请求和同参重试，图层切换产生的业务请求为零。部署和正式只读验收按阶段 3 单独执行，阶段 2 的正式读取和写入均为零。 [页面实施方案](../../wealth/docs/pages/index-detail/index-detail-implementation-design-v1.md#major-index-daily-trend-channel-page-design) · [阶段 2 验收](technical-indicator-kline-composition-refactor-low-level-design-v1.md#major-index-daily-trend-channel-stage2)

**阶段 3 本地基线。** 管理员确认在切换前补齐本地三例的普通盘口、日 K 首批和实际游标续页。用扩展前的后端和本地 DG 正式行情，最多 9 次旧版业务请求。Prod 复用已有对照。此处补采与切换后验收分别记账。 [本地基线步骤及发布边界](technical-indicator-kline-composition-refactor-low-level-design-v1.md#major-index-daily-trend-channel-local-baseline)

**阶段 3 正式验收与收尾。** 已核对线上后端及财富前端均为 `43e72c650`。本地和 Prod 各完成 9 次同参只读业务请求。三例的盘口和日 K 量额、逐根四轨、原指标、九转、游标及历史起点对照通过。本次扩展没有剩余开发或验收项。 [正式验收及发布记录](technical-indicator-kline-composition-refactor-low-level-design-v1.md#major-index-daily-trend-channel-stage3-audit)

## 6. 推进与验收

本节记录架构改造当时的验收范围。阶段 1 完成只读会话迁移和股票改名，阶段 2 完成指数日线、周月线组装拆分，阶段 3 完成全阶段回归和独立对照审计。历史验收时暂缓的九转旧能力清理已在后续专项完成。主要指数日线趋势通道扩展以 §5 为准。 [架构改进验收](technical-indicator-kline-composition-refactor-low-level-design-v1.md#9-阶段-3-完整回归与独立对照审计2026-11-27) · [指数九转收尾](technical-indicator-nine-turn-low-level-design-v1.md#index-daily-nine-turn-stage-7-prod-acceptance)

| 检查 | 通过条件 |
| --- | --- |
| 股票日线、周线、月线 | 使用相同输入对照改名前后的回包。本地首屏、续页、Prod 日线以及周月线的 OHLC、单位、指标、九转、四轨、空值、报价字段、时间、游标和错误都一致。原函数名在现行调用和测试中清零。已有 [字段映射测试](../../tests/test_stock_kline_factor_mapping.py)、[日线服务测试](../../tests/test_stock_daily_kline_service.py)、[周月线服务测试](../../tests/test_stock_period_kline_service.py)及 [股票详情接口测试](../../tests/web/test_wealth_stock_detail_api.py)。 |
| 指数日线与周月线 | 分别对照本地与 Prod 的相同请求及数据。覆盖上证算子日线、非上证本地日线、仍直读预计算结果的日线入口，以及周线与月线，检查普通与 debug 的字段、空值、缺项、错误、日期和游标。核对正常短历史、空页与日期／字段不完整等反例。复用 [DG 日线接口测试](../../tests/web/test_wealth_index_detail_dg_kline.py)、[Prod 上证通道测试](../../tests/app/technical_indicators/test_index_daily_prod_trend_channel.py)、[周月线接口测试](../../tests/web/test_wealth_index_detail_weekly_monthly_api.py)及 [原指数接口测试](../../tests/web/test_wealth_index_detail_api.py)。 |
| 职责与依赖 | 逐个追踪 `compose/` 中的指标函数到真实调用方。指数周月线无需导入或继承日线查询，算子链路不写入旧指标列，原直读入口仍可按原格式返回。股票和指数没有新增相互导入。 |
| 请求与性能 | 按现行请求预算，使用相同样本、参数与环境核对源码调用、取数次数、计算次数及总请求耗时。组装层对同一请求中的已有行情与结果列做内存处理，没有额外表、文件读取、写入或指标重算。前后对比包含空页、失败及取消，回归验证费用按实际用例记录。没有数据迁移或持久化续跑步骤，验证中断时按原入口重新发起对应测试请求。 |

验收以当前输入下的原行为为基准。文档检查只证明文件和引用可用。正式开发与验收前，再确认 LLD 中的证据、样本和待核实项。
