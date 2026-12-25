# 指数详情页技术实施方案 v1

> 2026-12-25 · 上证指数当日分时已在本地实现，未部署。入口按当日确认的生效名单开放。以[分时图实现方案](index-detail-time-share-implementation-design-v1.md)与[低层设计](index-detail-time-share-low-level-design-v1.md)为准。下文固定禁用分时属于此前版本。默认日 K、生产历史分钟路由边界与右栏口径不变。

> 2026-12-02｜本地指数详情的指数每日指标、首屏成分统计及成分股页签已接入 DG。两个阶段的隔离和正式 DG 样本只读验收均通过。见 [§19](#local-index-detail-dg-facts-plan)及 [LLD 收尾记录](index-detail-low-level-design-v1.md#local-index-detail-dg-facts-closeout)。

> 2026-11-30｜主要指数日线趋势通道已随 `43e72c650` 同批发布，正式只读验收通过，需求已收尾。页面设计见 [§18](#major-index-daily-trend-channel-page-design)，验收见[扩展 LLD §10.9](../../../../docs/architecture/technical-indicator-kline-composition-refactor-low-level-design-v1.md#major-index-daily-trend-channel-stage3-audit)。正文中的上证独立通道、旧接口参数及当时的验收要求按历史版本理解。

> 2026-11-26 趋势通道专项阶段四（源码清理，未部署）：旧股票/上证独立通道接口、上证专用计算器与缓存、股票旧成品读取器和开关、前端旧请求已删除。现行四轨随日K接口返回；首批、续页、开关、摘要及环境差异沿专项LLD。下文涉及旧独立通道读取、请求或专用测试的内容仅保留为原阶段历史记录；本文其他功能与验收记录保持。现行依据及本次验收见[专项LLD §5](../../../../docs/architecture/technical-indicator-trend-channel-low-level-design-v1.md#5-阶段四旧业务清理与总验收)。

> 2026-11-25 趋势通道第三阶段开发、技术验收及对照审计已完成，待管理员 review，未部署：按管理员确认，在趋势通道专项第三阶段先整理股票逐指标公共组装，再接入上证。上证四轨改随现有日 K 返回，普通/debug 消费者同步，页面停止旧 Quote 通道请求；DG/Prod 各保留原游标、来源和九转方式。本文旧通道调用、独立加载及局部重试记录仅描述切换前实现。具体实施见[本文后续设计](#index-trend-channel-operator-design)和[专项 LLD §4.3](../../../../docs/architecture/technical-indicator-trend-channel-low-level-design-v1.md#43-阶段三逐指标组装整理与上证日线接入)。

> 2026-11-04 成分行情缺失修订：用户验收通过，需求收尾。仅成分缺行情不再触发两处提示及 PARTIAL；完整月度 A 股名单、缺失计数与贡献 `--` 保留，其它异常照常展示。本次仅收尾提交，不执行推送或部署；生产发布及同拓扑复验独立进行。实现、技术验证和用户验收记录见[LLD §25](./index-detail-low-level-design-v1.md#index-constituent-missing-quote-20261020)。

> 状态：指数详情开发与生产验收已完成。M1～M5-B、P10、共享图表、九转 S7/M5/M6-A～M6-D 和日线最终数据/性能门禁均已闭环；bars 与 indicators 只读正式 Gold，无 Silver fallback 或 Mock。本地按 capability 开放七个分钟周期，生产只开放日线且分钟路由保持 404。
> 新增专项（2026-10-13）：上证日线及 60／90／120 分钟的徐小明 V0.1 已按批准 Figma 实现，技术验收完成，等用户验收；仅指数详情页的 1280／1440px 适配另获批准。当前证据及未确认边界见[专项实施方案与 LLD §13](./index-detail-xxm-implementation-and-low-level-design-v0.1.md#13-实施与技术验收2026-10-13)。本专项尚未部署，不改变本文既有验收记录或生产分钟门禁。
> 对应需求：[指数详情页标杆需求 v1](./index-detail-benchmark-requirement-v1.md)
> 对应门禁：[指数详情页 M2 编码前门禁 v1](./index-detail-m2-coding-gate-v1.md)
> 低层设计：[指数详情页低层设计 v1](./index-detail-low-level-design-v1.md)
> 正式 DTO：[指数详情页正式 API / DTO 合同 v1](./index-detail-api-contract-v1.md)
> M0 审计：[指数详情页 M0 生产因子审计 v1](./index-detail-m0-production-audit-v1.md)
> 分钟 DTO：[指数详情本地分钟 API / DTO 合同 v1](./index-detail-minutes-api-contract-v1.md)
> 已闭环专项：[详情页指标动态纵轴与日线成交量展示技术方案 v1](../../system/detail-chart-indicator-visible-range-and-daily-volume-display-implementation-design-v1.md)

---

## 1. 方案结论

指数详情页可以按现有交互设计实施，但不能直接复制股票详情页或直接调用旧 Quote 聚合链路。推荐落法是：

1. 在 Wealth 命名空间新增独立的 `index-detail` BFF 模块。
2. 复用市场上下文、主要指数策略配置、鉴权和通用图表能力。
3. 日线行情、指标、四轨及权重贡献由 Wealth 模块 API 输出。日线四轨与同页 K 线一起由前端转换为绘制数据。 [扩展页面设计 §18](#major-index-daily-trend-channel-page-design)
4. 将股票详情图表中的通用多面板引擎提取到 `shared/charts`，股票与指数保留各自页面适配层；禁止复制 751 行图表实现。
5. 生产只发布日线；本地分钟作为独立能力，P10 后以正式 Gold canonical bars 与本地 capability 作为 K 线路由门禁，Gold indicators 独立结算，指标失败不阻塞 Gold K 线。
6. 本文原 M1–M5-B 不纳入技术结论和九转；后续 S7/M5 已通过独立九转 API 接入客观序列，仍不返回 mock 或前端推导值。技术结论继续不在当前范围。

## 2. 跨模块抽象门禁原则

| 原则 | 本模块结论 | 设计落点 | 计划测试 |
|---|---|---|---|
| 事实源单一 | 名单、行情、因子、权重、贡献与通道各有唯一后端事实源 | query/service + DTO | 字段逐项源映射 |
| 契约先行 | 独立 DTO 合同已提升为 `1.3.1`，字段结构不变并冻结 A 股/停牌与贡献排序语义 | schema/API types | schema extra forbid + TS typecheck |
| 配置一致 | 复用 `majorIndices` 和现有 local minute 配置，不新增页面常量 | config service/capability | 10 code 与 profile 矩阵 |
| 默认显式 | 默认日线、基本行情页签；第四批页面日线请求1000根（后端省略参数仍300），权重完整批次 | schema defaults/adapter | 缺参、边界、负向测试 |
| 排序确定 | 贡献点数值降序、null 置底、weight/code 决胜；K 线时间升序 | service + query | 正/零/负/null 与同贡献样本 |
| 性能前置 | 小查询、权重全量批次与虚拟化、趋势缓存、分钟限页 | query/cache/reader | P95 与 payload 门禁 |
| 状态标准化 | 页面状态与各模块状态分开 | response dataStatus + HTTP error | 成功态 READY/DELAYED/EMPTY/PARTIAL；Error/Forbidden 走 HTTP |
| 用户结果优先 | 真实 API + 浏览器可见结果为验收 | web tests + frontend tests | 无 mock 回退、10 路由、页签 |

## 3. 当前代码与设计审计

### 3.1 前端现状

1. M3 已在 `WealthRouter.tsx` 增加 `/wealth/market/index/:tsCode` 解析，并由 `routerState.ts` 的 `buildIndexDetailPath()` 统一执行 trim、upper、encode。
2. `MajorIndexPanel.tsx` 只上报 `tsCode`，`MarketOverviewPage.tsx` 负责导航；10 张卡不再用 toast 模拟详情入口。
3. `IndexDetailPage.tsx` 只组合 TopMarketBar、页面骨架、controller、图表和右栏；真实请求生命周期位于 `features/index-detail/controller`。
4. `IndexChartWorkspace.tsx` 通过 M2 的 `DetailChartWorkspace` 适配指数数据，没有复制股票图表生命周期；股票仍由 `StockChartWorkspace.tsx` 独立适配。
5. 指数 adapter 对价格、因子和贡献严格 null-safe；MA250 等字段只根据接口实际返回决定是否为空，不按 code、日期或固定历史长度预设。
6. 上证趋势通道由 feature-local 旧合同 adapter 与 canvas primitive 绘制；其它 9 个指数既不展示入口，也不发请求。
7. `IndexInfoRail.tsx` 独立实现“基本行情 / 权重股贡献 / 技术面”三页签；权重完整批次在 400px 视窗中虚拟化，Tab 切换保留缓存和滚动位置。
8. M4 已在不重建 Loaded 页面的前提下补齐稳定四段骨架：Loading/Empty/Partial 保持双栏，Error/Forbidden/404 使用全宽 MainContent；页面级错误整页重试，趋势与权重错误局部重试，系统状态色不复用行情红绿。
9. M5-A 已新增独立指数分钟 Reader/API/controller/provider；`DetailChartWorkspace` 以显式 `daily|minute` 时间模式复用四窗格，不复制指数分钟图表生命周期。分钟切换只替换左侧图表，右栏、权重和趋势仍保持日线语义。

### 3.2 后端现状

1. `GET /api/v1/wealth/market/major-indices` 已由 `majorIndices` 策略配置驱动 10 个指数及顺序。
2. 股票详情已在 `src/biz/{api,queries,schemas,services}/wealth/market/stock_detail` 建立可参考的分层。
3. `QuoteQueryService` 能读取指数日/周/月线并临时计算指标，但它属于旧 Quote 大服务；本模块不继续扩写该服务。
4. `core_serving.index_factor_pro` 已有 ORM 与完整 bfq 指标字段；M0 已完成 10 指数当前快照覆盖、同日一致性和最终查询性能审计，MA 历史不足必须运行时按实际有效历史判断。
5. `IndexWeightDAO.get_latest_weights()` 能选最近批次，但返回按 `con_code` 排序；页面最终顺序必须在贡献点计算完成后确定，不能照搬 DAO 排序语义。
6. 现有趋势通道路由 `/api/v1/quote/detail/trend-channel` 和 schema 只接受 `000001.SH + day`，公式版本也是 SSE 专项；不能声称已覆盖其余 9 个指数。
7. 当前 local minute capability 已统一管理 `APP_ENV`、`WEALTH_LOCAL_LAKE_MINUTE_API_ENABLED`、`GOLDENSHARE_LAKE_ROOT` 和 DuckDB 依赖，无需新增第二套开关。
8. `major_index_mins` Gold bars 与 `major_index_mins_technical` Gold indicators 七频率正式物理文件已通过只读审计；P10 Web 只消费稳定物理合同，不修改对应 Dagster asset/writer/check/state。
9. 指数详情所有保留面包屑的页面状态均在右侧使用共享 `DetailReturnHomeButton`。页面调用 `returnToWealthOverview()`：当前 entry 有 `navigateWealth()` 写入的站内来源标记时执行浏览器返回；直达详情、旧 entry 或未知来源时 replace 到 `/wealth/market/overview`，不退到外部站点。

### 3.3 CodeGraph 影响面

本轮方案审计使用了 `codegraph status/files/search/impact`，索引处于 up-to-date。关键影响面：

1. `StockDetailPage` 当前只影响股票详情页面文件；图表共享提取需要额外通过 import 搜索和前端测试锁定消费者。
2. `MarketMajorIndicesQueryService` 影响主要指数 API 及其查询服务；详情页只消费同一策略配置，不修改卡片响应契约。
3. `IndexWeightDAO` 当前消费者为 DAO factory 与 DAO 测试；详情页建议建立业务查询，不改变 DAO 既有排序契约。
4. `QuoteTrendChannelQueryService` 只服务 `000001.SH + day`。本页直接消费既有响应，不修改查询、计算器、缓存和旧 SSE 契约；其余 9 个指数不发起请求。

### 3.4 指数日线基础展示字段审计

2026-08-11 对生产 `core_serving.index_daily_serving`、`core_serving.index_daily_basic`、`core_serving.index_factor_pro` 做了只读、限定 10 个 code 的字段投影审计：

1. 10 个指数最新日均为 `2026-08-10`；自 `2026-07-01` 起各有 29 行日线，`pre_close/open/high/low/vol/amount` 均为 29/29 非空。
2. `index_daily_basic` 只覆盖 `000001.SH`、`399001.SZ`、`399006.SZ`、`000300.SH`、`000905.SH`、`000016.SH`；其余 4 个指数无行。
3. 已确认基本行情固定展示：昨收、今开、总量、最高、最低、金额、市盈率、TTM 市盈率、市净率、换手率、流通市值、总市值、上涨数、平盘数、下跌数。
4. `pe/pe_ttm/pb/turnover_rate/float_mv/total_mv` 进入可空契约；没有行或字段为空时前端显示 `--`，不得把 4 个未覆盖指数伪装成 0。
5. 删除“成交状态”和“较昨日”；page-init 不再查询前一交易日成交额，也不返回 `amountChangePct`。
6. 上涨/平盘/下跌使用 `weightTradeDate <= asOfTradeDate` 的最新源权重批次，但先通过 `Security` 的证券类型、交易所和币种限定 A 股；B 股不进入页面成分范围。A 股同日 `equity_daily_bar.pct_chg` 优先，日线为空且 `equity_suspend_d.suspend_type=S` 时按 0%/FLAT，二者都不存在时才计 missing。
7. 2026-08-12 生产只读复核：10 个指数均解析到 `2026-07-31` 权重批次；上证 2224 个源权重成员中有 2184 个 A 股、40 个 B 股。页面最新日 `2026-08-11` 的 2184 个 A 股中，648 上涨、49 有效行情平盘、1485 下跌，另有 2 个确认停牌；最终 flat=51、matched=2184、missing=0。该证据证明 B 股排除和正常停牌不应触发 PARTIAL。

### 3.5 M0 指数因子审计结论（历史快照）

1. 10 个 code 各有 388 行 factor，日期范围均为 2025-01-02 ~ 2026-08-10；最新日与 daily 对齐，无重复主键。
2. 最近 300 根的 OHLC、昨收、涨跌、涨跌幅完全一致；MA/BOLL/MACD/KDJ 除 `000510.SH` 的 MA250 当前有 94 个空值外均 300/300 非空。
3. 审计时 `000510.SH` 全表 MA250 在 2025-09-30 首次可用，此前 182 行连续为空、此后 206 行无断裂；这是 2026-08-11 生产快照，不是代码中的指数/日期特例。2024 技术因子同步后应复审。
4. `399001.SZ`、`399006.SZ` 的 factor 量额自 2026-07-06 起连续 26 日与 daily 分叉。两个源文档单位相同，禁止倍率修正；产品方完成外部数据源核对后确认 factor 准确，基本行情与 Kline 的 `vol/amount` 均唯一取 factor。
5. M0 的 factor 驱动、daily 同日 LEFT JOIN 旧候选查询命中两侧主键，数据库内 P95 为 300 根 1.636ms、2000-limit 2.127ms。M1 已按最终 factor-only SQL 复测：300 根 1.681ms、2000 上限实返 630 根 1.869ms，MA 历史基数查询 2.063ms。
6. M1 复验时 9 个指数已同步到 630 根，A500 为 455 根；当时完整服务链 50 样本 P95 为 page-init 246.054ms、kline 300 211.169ms、kline 2000 上限 248.925ms、weights 271.337ms。1.2.0 于 2026-08-12 使用最终 Security A 股过滤和停牌 EXISTS 对 10 指数各复跑 5 轮：page-init P95 245.589ms、weights P95 267.319ms，最大 weights 为 2184 行/275,543B；上证最终 breadth/weights SQL 分别约 21.993ms/19.290ms。2026-08-22 最终生产复验已替代这些“当前”数值，见第 11 节。

### 3.6 最新 Figma 结构与状态审计

当前设计结构已按节点树重新核验：

1. Basic Loaded 根画板为 `417:2`，固定 `1600×1200`、纵向 Auto Layout；TopMarketBar `417:3` 复用主组件 `97:2`。
2. 根画板分为 56px TopMarketBar、42px 面包屑、44px 工具栏和 1058px 主内容区。主内容区为横向 Auto Layout，内边距 10px、栏间距 10px；左图表 `417:42` 为 `1193.1953125×1038`，右栏实例 `484:281` 为 `376.796875×1038`。
3. 图表绘图区 `417:42` 继续使用绝对坐标承载 K 线、趋势通道、九转位置、指标、坐标轴、十字线和 Tooltip；不得将这些点线改成普通流式布局。
4. 右栏实例 `484:281` 来自 Basic 组件 `414:446`；Weights/Technical 组件为 `414:447` / `414:448`。Tab 组件集为 `473:275`，三个 Tab 切换只替换右栏内容。
5. 趋势通道组件集 `413:25` 保留绝对坐标，包含四个位置示例；实际页面实例 `417:842` 只作为绘制与配色验收基线，业务颜色仍按每日收盘相对各自下轨计算。
6. 五个完整状态根画板已生成：Loading `498:516`、Empty `499:579`、Error `501:761`、Partial `502:1625`、Forbidden `504:1009`，全部为 `1600×1200` 并复用 TopMarketBar 主组件 `97:2`。
7. 交互说明根画板 `425:178` 已扩展为 `1600×1438`；验收、页面错误和模块错误卡片已下移，当前无背景叠放。
8. `425:190` 仍是旧的基本行情概述，含“振幅/较昨日”；它已被 Basic 组件 `414:446`、详细口径 `425:219` 和本文 15 项合同覆盖，禁止进入实现或测试金标。

## 4. 目标架构

```text
MarketOverview / 10 cards
  -> /wealth/market/index/:tsCode
  -> IndexDetailPage
       -> page-init
            -> index_daily_serving + index_daily_basic
            -> index_weight + security_serving + equity_daily_bar + equity_suspend_d
               (仅聚合 A 股成分涨跌三项与覆盖数)
       -> kline ----------------> index_factor_pro
       -> trend-channel (仅 000001.SH) -> 既有 Quote API
       -> weights (lazy) -------> index_weight + security_serving + equity_daily_bar + equity_suspend_d
       -> local minutes --------> Lake Gold bars/indicators (local only)
```

边界：

1. `foundation` 只提供模型、配置 capability 与本地 Lake reader，不依赖 `biz/app`。
2. `biz` 负责指数详情事实查询、贡献点计算、状态和 DTO。
3. `app` 只挂路由与鉴权依赖。
4. `wealth` 前端只消费 DTO，经 adapter 转为 ViewModel。
5. 不修改 `src/platform`、`src/operations`、Dagster 写链或生产数据表。

## 5. 目录与文件计划

### 5.1 后端

```text
src/biz/
  api/wealth/market/
    index_detail.py
    index_detail_minutes.py              # local 条件路由
  queries/wealth/market/index_detail/
    __init__.py
    index_detail_query.py
    index_detail_page_query_service.py
    index_detail_kline_query_service.py
    index_detail_weights_query_service.py
  schemas/wealth/market/
    index_detail.py
    index_detail_minutes.py
  services/wealth/market/index_detail/
    __init__.py
    index_detail_universe.py
    index_detail_field_mapper.py
    index_weight_contribution_builder.py
    index_detail_status_resolver.py
    index_detail_exception_builder.py

src/foundation/clients/local_lake/
  major_index_mins_reader.py              # 只读 Gold bars/indicators
```

现有文件修改：

1. `src/app/api/v1/router.py`：挂正式 index-detail router；local capability true 时再延迟挂分钟 router。
2. `docs/architecture/sse-daily-trend-channel-realtime-computation-low-level-design-v1.md#decisions-and-rationale`：同步页面绘制颜色和上下轨连线规则，不修改后端计算契约。
3. `wealth/docs/system/exception-code-registry.md`：编码前登记已评审的 `ID_*` / `IM_*` 异常码；趋势通道沿用既有 Quote 接口异常，不新增十指数异常码。

### 5.2 前端

```text
wealth/src/
  pages/index-detail/
    IndexDetailPage.tsx
    IndexDetailPage.test.tsx
    index-detail-page.css
  features/index-detail/
    api/
      indexDetailApiClient.ts
      indexDetailApiTypes.ts
      indexDetailViewModelAdapter.ts
      trendChannelApiClient.ts
      trendChannelAdapter.ts
      indexDetailMinuteApiClient.ts             # M5
    controller/
      useIndexDetailController.ts
      useIndexWeights.ts
    model/
      indexDetailTypes.ts
      indexDetailConstants.ts
    chart/
      IndexChartWorkspace.tsx
      TrendChannelPanePrimitive.ts
      trendChannelGeometry.ts
      IndexMinuteChartWorkspace.tsx             # M5
    layout/
      IndexBreadcrumbActionBar.tsx
      IndexChartToolbar.tsx
    sidebar/
      IndexInfoRail.tsx
      IndexBasicTab.tsx
      IndexWeightsTab.tsx
      IndexTechnicalTab.tsx
    state/
      IndexDetailLoadingSkeleton.tsx
      IndexDetailPageState.tsx
      IndexDetailModuleState.tsx
      IndexDetailPartialNotice.tsx
  shared/charts/detail-workspace/
    DetailChartWorkspace.tsx
    detailChartTypes.ts
    detailChartFormatters.ts
```

现有文件修改：

1. `WealthRouter.tsx`：解析指数详情路由。
2. `routerState.ts`：新增 `buildIndexDetailPath()`。
3. `MajorIndexPanel.tsx`：改为接受 `onIndexSelect(code)`。
4. `MarketOverviewPage.tsx`：调用 `navigateWealth(buildIndexDetailPath(code))`。
5. `StockChartWorkspace.tsx`：收敛为 stock adapter，消费 shared 图表引擎；股票页面视觉与行为不变。

页面文件仍只负责请求编排与状态，不得超过 400 行。

状态组件边界：

1. `IndexDetailLoadingSkeleton` 只负责 Figma `498:516` 的图表与右栏骨架，不携带 mock 行情。
2. `IndexDetailPageState` 承载 EMPTY 主图、ERROR、FORBIDDEN 和 404 的页面级壳；文案与动作由受限状态枚举提供，不接受任意 JSX 拼装。
3. `IndexDetailModuleState` 只替换权重 Tab、趋势图层或分钟图模块，不得覆盖不受影响区域。
4. `IndexDetailPartialNotice` 根据接口返回的真实缺失字段生成说明；Figma 的三个缺失字段只是视觉 fixture，不得写成常量。

## 6. API 设计

### 6.1 `GET /index-detail/page-init`

请求：

```ts
interface IndexDetailPageInitRequest {
  tsCode: string;
  tradeDate?: string;
  debug?: 0 | 1;
}
```

响应核心：

```ts
interface IndexDetailPageInitResponse {
  pageContext: MarketPageContextDto;
  asOfTradeDate: string | null;
  index: {
    tsCode: string;
    name: string;
    market: string | null;
    category: string | null;
    publisher: string | null;
    tags: string[];
  };
  quote: {
    tradeDate: string;
    point: number | null;
    change: number | null;
    changePct: number | null;
    direction: "UP" | "DOWN" | "FLAT" | "UNKNOWN";
    open: number | null;
    high: number | null;
    low: number | null;
    preClose: number | null;
    vol: number | null;
    amount: number | null;
  } | null;
  dailyBasic: {
    tradeDate: string;
    pe: number | null;
    peTtm: number | null;
    pb: number | null;
    turnoverRate: number | null;
    floatMv: number | null;
    totalMv: number | null;
  } | null;
  constituentBreadth: {
    tradeDate: string;
    weightTradeDate: string;
    upCount: number;
    flatCount: number;
    downCount: number;
    totalConstituentCount: number;
    matchedCount: number;
    missingCount: number;
    dataStatus: DataStatusDto;
  } | null;
  chartDefaults: {
    defaultPeriod: "day";
    availablePeriods: Array<"day" | "m1" | "m5" | "m15" | "m30" | "m60" | "m90" | "m120">;
    availableMainOverlays: Array<"MA" | "BOLL" | "TREND_CHANNEL">; // TREND_CHANNEL 仅 000001.SH
    availableIndicatorTabs: Array<"VOL" | "amount" | "MA" | "MACD" | "KDJ" | "BOLL">;
  };
  capabilities: {
    supportsTimeShare: false;
    supportsWeeklyMonthly: false;
    supportsMinute: boolean;
    minuteFrequencies: Array<1 | 5 | 15 | 30 | 60 | 90 | 120>;
    supportsTrendChannel: boolean;
    supportsNineTurn: true;
    nineTurnPeriods: Array<"day" | "5" | "15" | "30" | "60" | "90" | "120">;
    supportsTechnicalConclusion: false;
    supportsTradePlanEntry: true;
  };
  dataStatus: DataStatusDto;
  debugInfo: IndexDetailDebugInfoDto | null;
}
```

实现规则：

1. `tsCode` 必须属于当前 `majorIndices` 配置，否则 404。
2. 不在服务层根据 `sessionStatus` 再减一天；`MarketPageContextQuery.pageContext.tradeDate` 已是默认期望完成日。
3. quote 先查询 `index_daily_serving.trade_date <= pageContext.tradeDate` 的最近一行作为 `asOfTradeDate` 和价格来源，再精确读取同 code、同日 `index_factor_pro.vol/amount`；不读取 daily 量额，也不为“较昨日”读取前一日成交额。
4. 无 quote 时 `asOfTradeDate=null` 且状态 EMPTY。
5. `dailyBasic` 只读 `trade_date = asOfTradeDate` 的一行；整行或单字段缺失都保持 `null`，由前端逐字段显示 `--`。
6. `constituentBreadth` 只做最新有效源权重批次中的 A 股集合聚合，不返回成分明细。A 股由 `Security.security_type=EQUITY`、`exchange in (SSE,SZSE,BSE)`、`curr_type=CNY` 定义；B 股不进入总数和缺失数。A 股日线优先，确认停牌按 0%/FLAT；无日线且无停牌依据的 A 股计入 missing，但不单独令 breadth 或 page-init 为 PARTIAL，也不显示成分缺失提示。
7. 不在 page-init 加载 K 线、权重明细或趋势历史。
8. `supportsTrendChannel` 仅对 `000001.SH + day` 返回 true；其余指数的 `availableMainOverlays` 不包含 `TREND_CHANNEL`。
9. `supportsTradePlanEntry=true` 只表达顶部入口存在；技术结论与任何数据状态不触发交易动作。

### 6.2 `GET /index-detail/kline`

请求：

```ts
interface IndexDetailKlineRequest {
  tsCode: string;
  period?: "day";       // default day
  startDate?: string;
  endDate?: string;
  limit?: number;        // default 300, 1..2000
  debug?: 0 | 1;
}
```

明确不接受 `adjustment`。响应 bars 的日期、价格、涨跌、`vol/amount` 与 MA/BOLL/MACD/KDJ 全部从 `index_factor_pro` 同一行读取；时间升序，源空值保持 `null`。API 不返回 `MA15/MA120`，不在请求链计算源表没有的指标，不用 daily 量额 fallback 或倍率换算。

10 指数至少 300 根的当前生产快照覆盖审计已在 M0 完成；实施必须保持审计报告冻结的源选择和通用 MA 历史判断。禁止硬编码 `000510.SH`、`2025-09-30` 或任何固定 warm-up 起止日。

### 6.3 `GET /index-detail/weights`

请求：

```ts
interface IndexDetailWeightsRequest {
  tsCode: string;
  tradeDate?: string;
  debug?: 0 | 1;
}
```

响应：

```ts
interface IndexDetailWeightsResponse {
  indexRef: { tsCode: string; name: string | null };
  contributionTradeDate: string;
  weightTradeDate: string | null;
  isEstimated: true;
  rows: Array<{
    conCode: string;
    name: string | null;
    weight: number;
    changePct: number | null;
    contributionPoint: number | null;
    direction: "UP" | "DOWN" | "FLAT" | "UNKNOWN";
  }>;
  coverage: {
    totalCount: number;
    returnedCount: number;
    contributionAvailableCount: number;
    contributionMissingCount: number;
    isTruncated: false;
  };
  dataStatus: DataStatusDto;
  note: "基于最新月度权重估算，非指数公司官方归因";
  debugInfo: IndexDetailDebugInfoDto | null;
}
```

查询链：

1. 解析 page-init 同口径的 `asOfTradeDate`，作为 `contributionTradeDate`。
2. 查询指数该日 `pre_close`。
3. 查询 `MAX(index_weight.trade_date) <= contributionTradeDate`。
4. 以内连接 Security 取该批次完整 A 股子集，不截断；B 股不返回、不进入 coverage。源查询不承担最终业务排序。
5. 集合查询同日 `equity_daily_bar.pct_chg` 与 `equity_suspend_d`，禁止 N+1。日线值优先；无日线且确认停牌时使用 0%，否则保留 null。
6. 后端按已冻结公式计算贡献点；不归一化、不缩放。确认停牌的 0% 是有明确事实依据的业务值，不是对未知缺失补 0。
7. 贡献点完成四位小数舍入后，由 service 按 `contributionPoint DESC NULLS LAST, weight DESC, conCode ASC` 生成最终 rows；前端不得二次排序。

当前生产审计证据：10 个指数 raw/serving 最新批次均为 `2026-07-31`，serving 共 5274 行，无 null weight、无重复成分；批次权重和约 `99.984%~100.006%`。这说明不得对源值强制归一化，也说明当前日期基线可以使用。

### 6.4 原独立趋势通道接口（历史）

以下是上证首版独立通道实现的消费规则。主要指数日线的当前接口和阶段 2 页面规则见 [§18](#major-index-daily-trend-channel-page-design)。

消费规则：

1. 仅当 `tsCode=000001.SH`、`period=day` 且 `supportsTrendChannel=true` 时请求既有接口；其余 9 个指数不展示入口、不请求接口。
2. 继续使用既有 `sse-daily-trend-channel-v1` 响应；后端 25/90 公式、严格突破状态机、缓存与错误契约全部不变。
3. 前端按 `tradeDate` 与 kline 对齐；缺日不向前填充。
4. 每个交易日都绘制短期/长期上轨、下轨与同日竖向连接，不能抽样省略；不绘制中轴或辅助分区。
5. 页面逐交易日比较收盘与各自下轨：短期 `close < shortLower` 为绿、否则为红；长期 `close < longLower` 为蓝、否则为粉。交易日 `t` 的竖线和从 `t` 连到 `t+1` 的两段轨线使用 `t` 日颜色，到 `t+1` 重新判定。不得用趋势 `state` 选择颜色。
6. 右侧技术页签展示短期上轨、短期下轨、长期上轨、长期下轨四项；接口失败仅使上证指数趋势模块局部 ERROR/PARTIAL。

### 6.5 本地分钟接口

保持股票分钟接口的环境隔离：

1. 复用 `resolve_local_minute_capability()` 与现有两项 Settings，不新增配置。
2. prod/staging 不 import reader、不 import DuckDB、不挂路由。
3. local enabled 后：
   - bars 只读 `gold/quote/major_index_mins/freq={freq}/trade_date={date}/part-000.parquet`；
   - indicators 只读 `gold/indicator/major_index_mins_technical/freq={freq}/trade_date={date}/part-000.parquet`；
   - 不读 state 文件，不触发 Dagster，不写 Lake。
4. 默认 500 根，cursor 时间键翻页；指标 null 保持 null。
5. `899050.BJ` 等历史覆盖边界按 Lake 合同返回 EMPTY/DELAYED，不从日线或其他指数补造。
6. M5-B 前端使用真实 `/minute-indicators` provider，与 bars 传入同一 `tsCode/freq/startDate/endDate/limit`，按 `tradeTime` 一一合并；`paramsKey/indicatorVersion` 直接保留 Gold DTO 值。
7. bars 与 indicators 独立结算：Gold bars ERROR/EMPTY 决定分钟主模块 ERROR/EMPTY；bars READY 且 Gold indicators ERROR/EMPTY/身份或时间键不完整时，返回 bars-only ViewModel 和技术图层 PARTIAL。不得清空 K 线、回退 Mock 或用其它 code/frequency 缓存补齐。
8. M5-B 删除 `indexMinuteMockIndicatorProvider.ts`、`indicatorSource="mock"`、`模拟指标` 标识及专属测试；内部来源只保留 `gold|unavailable`，生产仍不挂载分钟路由。

## 7. 前端交互与状态机

### 7.1 首次加载

```text
route tsCode
  -> page-init
  -> kline
  -> if supportsTrendChannel: existing Quote trend-channel
  -> build view model
  -> render Basic tab (default)
```

权重接口在首次点击“权重股”时加载完整批次；成功后按 `tsCode + asOfTradeDate` 缓存。技术页签仅在上证指数复用已加载趋势数据；其余指数显示不支持。所有指数都不请求不存在的“技术结论 API”。

### 7.2 周期切换

1. 初始 `day`。
2. 生产：分时、周/月、所有分钟按钮都带 disabled/unsupported 状态；点击不改变 active period。
3. 本地：只解锁 `minuteFrequencies` 中存在的分钟按钮。
4. 从分钟切回日线直接使用日线缓存。
5. 权重页签始终显示日频贡献，不随分钟切换刷新。

### 7.3 右侧页签

1. 默认 `basic`。
2. `weights` 独立 loading/ready/partial/empty/error。
3. `technical` 的趋势通道仍仅上证指数展示四个客观轨道值；九转摘要按 capability 独立读取固定 day/15/30/60/90/120 六周期的 `latestMarker`，未开放、源空或无 marker 显示 `--`。技术结论继续显示 `--`，九转不得被解释为交易动作。
4. tab 切换只改本地 UI state，不改路由、不触发交易动作。
5. `weights` 表头固定；滚动视窗高度等于 10 行，使用虚拟化列表渲染完整 `rows`，不得把“只渲染可视行”误写为“只请求前 10 行”。
6. tab 切换后保留权重数据与滚动位置；重新进入同一 `tsCode + contributionTradeDate + weightTradeDate` 不重复请求。

### 7.4 交易计划边界

1. `+自选/+提醒/+交易计划` 延续股票详情当前占位行为：用户主动点击后显示“暂未开通”。
2. 技术结论、趋势通道、九转、页签切换、周期切换均不得调用这些 action handler。
3. 本轮不新增用户状态表、写 API 或交易流程。

### 7.5 五个状态的页面结构合同

所有页面级状态都保留 `TopMarketBar -> Breadcrumb -> Toolbar -> MainContent` 四段骨架。Breadcrumb 的右侧固定为“返回首页”按钮，沿用 `returnToWealthOverview()` 的站内返回/首页 fallback 语义。TopMarketBar 继续展示全局主要指数 ticker，它不是当前详情请求的旧数据，不参与清空；MainContent 内的指数专属数据必须按状态处理。

| 状态 | 根节点 | MainContent 结构 | 文案与动作 | 数据保留规则 |
|---|---|---|---|---|
| LOADING | `498:516` | 1193.195px 图表骨架 + 376.797px 右栏骨架 | “正在加载指数行情”；上证指数可显示“正在读取日线、技术指标与趋势通道”，其余指数不得声称正在读取不支持的趋势通道 | 清空上一标的 page-init/kline/weights/trend ViewModel，只保留全局 ticker |
| EMPTY | `499:579` | 左侧空态图表面板 + 右侧 Basic 信息栏实例 | “暂无指数日线数据”；“重新加载 / 查看最近交易日” | 保留指数身份、工具栏、Tab；主价格、涨跌和 15 个指标值为 `--` |
| ERROR | `501:761` | 单个 `1580×1038` 全宽系统错误面板 | “指数详情加载失败 / 行情服务暂时不可用，请稍后重试。 / ERROR · 请求未完成”；“重新加载 / 返回指数首页” | 不显示旧详情数据；重新加载执行完整 page-init -> kline -> capability trend 链 |
| PARTIAL | `502:1625` | Loaded 图表和右栏不变，右栏增加局部告警 | “部分数据缺失”；说明实际缺失字段 | 保留所有可用数据；仅真实 null/缺失项为 `--`，图层缺失绘制断点或隐藏对应层 |
| FORBIDDEN | `504:1009` | 单个 `1580×1038` 全宽权限面板 | “暂无访问权限 / 403 · FORBIDDEN”；“返回指数首页” | 不发起后续 kline/weights/trend 请求，不转换为 EMPTY，不自动重试 |

布局规则：

1. Loading、Empty、Partial 保持 Loaded 的左右栏尺寸；Error、Forbidden 使用全宽主面板，但外层四段骨架尺寸不变。
2. 页面骨架、状态内容、按钮组、右栏卡片和列表使用 Auto Layout/CSS Grid/Flex；图表绘图区内部保留坐标定位。
3. PARTIAL 和 DELAYED 提示放在当前右栏页签的滚动内容首部，正常占位并随正文滚动。
4. ERROR 使用 `--cs-color-danger-system`，PARTIAL 使用 `--cs-color-warning`，FORBIDDEN 使用 `--cs-color-info`；不得使用 `--cs-color-market-up/down` 表达系统状态。
5. 404 没有独立完整 Figma 画板，复用 ERROR 的全宽页面壳并替换为“指数不存在 / 返回指数首页”；DELAYED 没有独立完整像素稿，保留 Loaded 数据并显示实际观测日期。
6. EMPTY 的“重新加载”保留当前 URL 参数并重跑完整加载链；“查看最近交易日”移除隐藏的 `tradeDate` 查询参数后 replace 到同一指数路由，让 `MarketPageContextQuery` 重新解析最新已完成交易日。若默认查询仍为空，继续停留 EMPTY，不回填 mock 或任意旧日期。

## 8. 图表共享重构

### 8.1 拆分原则

`DetailChartWorkspace` 只负责：

1. 4 个同步面板（K 线、MACD、成交量、KDJ）。
2. crosshair、tooltip、时间轴、缩放窗口。
3. 可选 MA/BOLL 与可选趋势通道 line series。
4. null-safe line data：缺失指标跳过该点，不转换为 0。

页面/领域 adapter 负责：

1. stock/index 文案、单位和 toolbar。
2. DTO 到通用 candle 的映射。
3. period capability 和业务状态。

### 8.2 回归边界

1. 股票详情 DOM/CSS 与图表可见行为不得变化。
2. 指数详情 M2 完成时的 stock 历史基线为 90 根；当前 shared 已按[详情页 K 线缩放标杆需求](../../system/detail-chart-zoom-benchmark-requirement-v1.md)升级为 1600px 默认 120 根和 45～180 根缩放。crosshair 同步和 tooltip 定位继续保持。
3. 共享重构单独提交/里程碑验证后，再接指数趋势 overlay，避免把复用重构与业务故障混在一起定位。

### 8.3 M2 实施结果

1. 通用生命周期已收敛到 `wealth/src/shared/charts/detail-workspace/DetailChartWorkspace.tsx`，pane、types、series、formatters 与 CSS 分文件承载。
2. `StockChartWorkspace.tsx` 已成为股票领域 adapter，只负责股票 candle 映射、MA/BOLL 选择、中文文案、单位、tooltip 与底部指标 action。
3. shared series 对缺失 OHLC 过滤 candle；line 缺失点写为 whitespace 断点；histogram 缺失点省略，任何缺失值都不转换为 0。
4. shared engine 预留可选 `ISeriesPrimitive<Time>[]`，但 M2 未实现指数 adapter、趋势 geometry 或趋势请求；这些仍属于 M3。
5. 1600×1200 浏览器前后量测完全一致：图表根容器 `1193.1953125×1038`，四面板高度 `464.078125 / 179.3046875 / 179.3046875 / 179.3046875`，底部指标栏 34px；MA/BOLL、crosshair 与 tooltip 浏览器交互通过。

### 8.4 共享收敛与缩放实施结果

2026-08-12 已按[共享图表与 K 线缩放技术实施方案](../../system/detail-chart-zoom-implementation-design-v1.md)和[配套 LLD](../../system/detail-chart-zoom-low-level-design-v1.md)完成实施：

1. `b38ac20e` 将股票分钟四窗格迁入 `DetailChartWorkspace`，迁移阶段保持 90 根与现有视觉并独立验证无漂移。
2. `61a5adea` 让股票日线、股票分钟、指数日线、指数分钟统一启用 45～180 根、每次 15 根、1600px 默认 120 根和 75～150 根自适应默认。
3. 四类 adapter 使用 `stock|index + tsCode + day|m{freq}` 的稳定 `dataKey`；切标的/周期重置，切 MA/BOLL/趋势不重置。
4. 缩放只改变四 pane 共享 logical range，纵轴按可见真实数据自动适配；不修改指数日线/分钟 API、趋势 primitive 或页面状态，也不发请求或重建 chart。

## 9. 状态、异常与权限

以下异常码已登记到 [wealth 异常码注册表](../../system/exception-code-registry.md)，实现不得另造同义码：

| code | 场景 | 页面行为 |
|---|---|---|
| `ID_REQUEST_INVALID` | 非法代码/日期/limit | 400，显示请求错误 |
| `ID_NOT_FOUND` | 不属于 10 指数或基础信息不存在 | 404 页面 |
| `ID_SOURCE_EMPTY` | 日线主源无数据 | 页面 EMPTY |
| `ID_SOURCE_DELAYED` | observed 早于完成交易日 | DELAYED，显示日期 |
| `ID_FACTOR_PARTIAL` | page-init 同日 factor 量额缺失，或 Kline 因子缺行/缺列 | 基本行情量额 `--`、主图 PARTIAL，缺线不补 0 |
| `ID_BASIC_DAILY_PARTIAL` | 同日 dailyBasic 缺行/缺字段 | 对应指标 `--`，页面 PARTIAL |
| `ID_BASIC_BREADTH_PARTIAL` | 原 1.3.1 的成分行情缺失诊断 | 工作区 1.3.2 已停止产生；注册表保留历史，不删除缺失计数；未部署 |
| `ID_WEIGHT_EMPTY` | 无可用权重批次 | 权重页签 EMPTY |
| `ID_WEIGHT_CONTRIBUTION_PARTIAL` | 指数昨收缺失；成分缺行情不再触发 | 行显示 `--`，指数昨收缺失时页签仍为 PARTIAL |
| `ID_QUERY_FAILED` | 其它查询失败 | 对应模块 ERROR |
| `IM_SOURCE_NOT_READY` | 本地分钟文件未覆盖 | 分钟模块 DELAYED |
| `IM_SOURCE_CONTRACT_INVALID` | 本地 Parquet 合同错误 | 分钟模块 ERROR |
| `IM_QUERY_FAILED` | DuckDB/文件查询失败 | 分钟模块 ERROR |

鉴权统一使用 `require_quote_access`。未登录沿用 `AuthProvider` 登录跳转；已登录但无权限显示 FORBIDDEN，不将 403 伪装为空数据。

前端恢复动作固定如下：

| 失败范围 | 可见结果 | 恢复动作 |
|---|---|---|
| page-init 404 / 非法指数 | 页面未找到，停止后续请求 | 返回市场总览 |
| page-init/query fatal error | 保留 TopMarketBar 与页面错误壳 | 整页重试 page-init -> kline；上证指数再按 capability 重试 trend |
| 401 | 清理失效会话 | 跳登录并携带 redirect |
| 403 | 保留页面外壳，主内容使用 Figma `504:1009` 的整页 FORBIDDEN 面板 | 不自动重试，不转换为 EMPTY；返回指数首页 |
| 日线 EMPTY | 使用 Figma `499:579`：保留指数身份、工具栏和三 tab 壳，右栏指数专属值为 `--` | 重新加载或查看最近交易日 |
| weights loading/error/empty | 只替换权重 tab，主图保持 | 局部重试 weights |
| weights PARTIAL | 保留完整 A 股行；真实缺失贡献显示 `--`；确认停牌显示 0 | 不把未知缺失补 0；允许局部重试 |
| basic daily fields missing | 仅对应字段显示 `--`；其余基本行情保留 | 不回填、不补 0 |
| 仅成分行情缺失 | 保留已分类 A 股的上涨/平盘/下跌、完整成分行及缺失数；不计入平盘 | 不增加页面或列表提示，不单独触发 PARTIAL；其它错误照常处理 |
| trend/指标 error | 隐藏对应层或断点，基本行情保持 | 局部重试 trend/kline |
| local minute empty/delayed/error | 只替换分钟图，日线缓存保持 | 局部重试或切回日线 |

## 10. 测试与验证计划

### 10.1 后端真实 API

新增 `tests/web/test_wealth_index_detail_api.py`，至少覆盖：

1. 10 个配置 code 均可 page-init，非名单 code 为 404。
2. `MarketPageContextQuery` 默认日期、显式日期和 source delayed 三类锚点覆盖。
3. kline 只接受 day、不接受 adjustment、升序、null 不变 0。
4. page-init 与 kline 核心字段对照真实表。
5. 权重解析到 2026-07-31，完整 A 股子集、B 股排除、贡献点降序/null 置底/同值决胜、覆盖计数、不截断和不归一化正确。
6. 贡献点正常、负值、零涨跌、确认停牌、真实 A 股行情缺失、指数昨收缺失均按公式断言。
7. 权重和实际指数涨跌点不相等时不缩放。
8. page-init 的 15 个基本行情字段映射正确；日度指标缺失保持 null；成分涨跌只取 A 股，日线优先、确认停牌进入 flat、B 股不进入 coverage，真实 missing 不进入 flat。
9. 上证指数调用既有趋势 API 并逐交易日按相对下轨规则着色；每个交易日都有竖线，颜色切换点连续；其余 9 个指数断言无入口、无请求；旧 SSE Quote API 契约回归不变。
10. 权限、空、延迟、查询错误、部分缺失。
11. prod profile 分钟路由 404；local profile 真实临时 Lake 文件可查。

### 10.2 前端

新增/更新测试：

1. 10 卡点击导航到正确 index path。
2. router 解析和浏览器前进/后退。
3. initial loading、fatal error、empty、partial、forbidden。
4. 右侧三 tab 切换；权重只在首次点击加载一次，固定 10 行视窗、内部滚动、虚拟化且可到达末行。
5. 技术结论显示 `--`；九转按独立 capability/API 显示客观 marker 摘要，未开放、源空或无 marker 时显示 `--`，不存在 mock 文案。
6. prod 周期 disabled；local minute capability 解锁。
7. 页面不存在“前复权”。
8. 缺失因子不会渲染为 0。
9. 基本行情严格展示 15 项；任一缺失值显示 `--`，不存在“成交状态”和“较昨日”。
10. 技术 tab 或趋势失败不清空日线/基本行情。
11. 股票详情共享图表回归。
12. 趋势通道每天具备上下轨竖线、相邻交易日上下轨连线；颜色逐交易日判定且切换点连续；短期红/绿与长期粉/蓝四种组合都有组件测试。
13. Loading 不残留上一标的详情值；Empty 恰好将主价格、涨跌与 15 个基本行情值显示为 `--`；Error/FORBIDDEN 使用全宽主面板并保留外层页面壳。
14. Partial fixture 验证金额、TTM 市盈率、平盘数为 `--` 且其它 Loaded 数据不变；另以不同缺失字段证明提示文案由响应生成、没有写死 Figma 示例。
15. 系统 ERROR/PARTIAL/FORBIDDEN 分别使用 danger-system/warning/info token，断言未使用行情涨跌色。

### 10.3 浏览器与像素验收

1. 本地真实 API 启动后验证 `/wealth/market/index/000001.SH`。
2. 逐一点击 10 卡，至少抽检 000001/399001/399006/000300/899050。
3. 1600×1200 对比 Basic `417:2`、Weights `423:2`、Technical `423:910` 与三种 Info Rail variant。
4. 分别对比 Loading `498:516`、Empty `499:579`、Error `501:761`、Partial `502:1625`、Forbidden `504:1009`；验证文案、动作、颜色、数据保留和状态恢复。
5. 像素误差和设计漂移记录到后续独立 verification ledger，不在业务代码中硬编码补偿。
6. 普通 UI 元素相对基线偏差不超过 2px；图表、趋势通道、坐标轴、Tooltip 和十字线不得因状态组件发生位移。

执行命令：

```bash
pytest -q tests/web/test_wealth_index_detail_api.py tests/test_quote_trend_channel_query_service.py
cd wealth && npm run typecheck
cd wealth && npm run test
cd wealth && npm run build
```

## 11. 分期里程碑

| 里程碑 | 内容 | 退出条件 |
|---|---|---|
| M0 方案冻结（已完成） | 三件套/LLD、异常码、正式 DTO、生产 factor 审计、Loaded/Components/五态 Figma 节点台账 | 审计与合同已落档 |
| M1 数据与契约（已完成） | 按冻结 DTO 实现 page-init/kline/weights；趋势仍由前端后续直接接既有 SSE API | 真实 API、旧契约无漂移与实现后性能测试通过 |
| M2 图表共享（已完成） | 提取 shared 图表引擎，股票行为零回归 | stock tests + 浏览器对比通过 |
| M3 页面 Loaded（已完成） | 路由、10 卡导航、日线、三 tab、贡献点、趋势 overlay | Figma Loaded 验收、真实 API 浏览器验收、全量回归通过 |
| M4 异常状态（已完成） | 按五个 Figma 根画板实现 loading/empty/error/partial/forbidden，并补 404/delayed/module 状态变体 | 状态测试、真实浏览器逐状态截图与尺寸验收通过 |
| M5-A 本地分钟（已完成） | reader、条件路由、真实 Silver K 线、可见开发态 Mock 指标 | Silver 数据/性能、local/prod 与视觉门禁通过 |
| M5-B 准备（已完成） | 70 checks 注册、跨边界合同门禁、七频率异常 fixture、只读正式验收入口 | Definitions 发现 14 个资产/70 个 checks；合同一致；缺正式 Gold 时明确 `SOURCE_NOT_READY` |
| M5-B 正式数据验收（已完成） | Gold 物理覆盖/全量对齐/默认性能/最大响应 | 29,939 分区对零失败；630 样本 P95 通过；10000/5MB 与 5000 cursor 语义冻结 |
| M5-B 最终切换（已完成） | 真实 indicators、删除 Mock | bars/indicators 独立状态、真实 provider、Mock 引用清零、浏览器回归通过 |
| M6 最终生产验收（已完成） | prod 日线能力、分钟路由不存在、日线数据/性能、九转自然运行与全链路收口 | 构建/测试/生产 smoke、2024/MA/性能、M6-D 和用户视觉验收通过 |

M5-B 准备批次已于 2026-08-12 验收。2026-08-13 最终重跑确认 Silver/Gold technical 七频率各 4,277 个分区，29,939 个分区对全历史合同与时间键对齐零失败；Technical/state 共 59,878 个正式文件、10,150,506 行，630 个默认 500 根查询样本全部 READY，频率级 P95 为 282.243–322.982ms。10000 根按 5MB 门禁正确拒绝，固定 5000 根返回 3,181,443 bytes、cursor 有效且耗时 334.441ms。真实 provider、Mock 清零和浏览器验收已同步完成。

2026-08-15 的生产窄发布与 smoke 确认生产只提供指数日线，指数分钟路由为 404；2026-08-22 当前生产 `57ece8a3` 又完成日线数据/性能、权重排序、九转 M6-D 和固定六周期验收。至此，指数详情从数据合同、Reader/API、前端状态机、共享图表、正式 Gold、性能、视觉到环境隔离均已完成。

技术结论 API 仍不属于本方案，后续需独立立项。九转已由 S7/M5 独立合同接入并完成 M6-A～M6-D，不向指数详情核心日线/分钟 DTO 回填 marker payload。

### 11.1 2026-08-22 最终生产复验

1. 十指数 factor 最新日均为 2026-08-21、重复键为 0；九个指数 881 根，A500 464 根。2024 可用历史与 daily 双向零缺口，达到对应周期后的异常 MA null 为 0。
2. 数据库 factor-only 300/当前最大窗口 P95 为 0.799/2.326ms，MA 历史基数 P95 0.718ms；生产 Web 主机同拓扑 page-init、Kline 300、当前最大窗口 P95 为 26.649/17.373/78.741ms。
3. 正式历史尚无 2000 根，真实 2000 行按 `N/A — accepted physical limitation` 关闭；2000 继续作为 API 参数上限，未来自然达到后进入常规回归。
4. 生产 `57ece8a3` 已包含 `874f647b` 权重贡献排序和 `673161cf` 固定六周期摘要。十指数日线九转 50 次服务请求全部 200/READY、300 根完全对齐，P95 12.795ms；`000680.SH` 为 404，生产分钟 K 线、指标、九转路由均为 404。
5. 用户于 2026-08-22 完成生产页面视觉检查并批准收口。本轮未生成新的持久截图，不把已经不存在的 `/private/tmp` 历史临时文件作为当前证据。

## 12. 风险与缓解

| 风险 | 触发条件 | 缓解 |
|---|---|---|
| 趋势接口只支持 SSE | 误把通道入口暴露给其余 9 个指数 | capability 仅对 `000001.SH` 开启；其余指数不展示、不请求，不开发适配层 |
| factor 实际历史仍少于 2000 根 | 2026-08-22 九个指数 881 根、A500 464 根，无法产生真实 2000 行 payload | 按 `N/A — accepted physical limitation` 关闭；2000 保留为参数上限，当前最大历史性能已通过，未来自然达到后进入常规回归 |
| 深市两源量额分叉 | 399001/399006 自 2026-07-06 起 factor 与 daily 不同 | 外部核对确认 factor 准确；指数详情统一取 factor，禁止 daily fallback 或倍率换算 |
| 历史回填会改变 MA 可计算边界 | 把某次 A500 空值前缀固化为 code/date 规则 | 按实际有效历史根数动态判断；2024 同步后的复审已证明达到周期后的异常 null 为 0，不改代码特例 |
| Figma 与数据语义冲突 | 示例贡献点不可复算、全市场成交说明不成立 | 以冻结公式和真实源语义覆盖示例文案 |
| 图表复用导致股票回归 | 直接改 751 行组件 | 先共享重构、单独验证、再加指数 overlay |
| Gold bars/indicators 个别分区短暂未同窗就绪 | 页面误把指标缺失升级为整张分钟图失败 | capability + 独立状态结算；保留可用 bars、指标层显示 PARTIAL，prod 永不挂分钟路由 |
| 贡献缺失被当 0 | adapter 使用 valueOrZero | index adapter null-safe，API coverage 明示 |
| 全量 A 股权重导致 DOM/响应膨胀 | 直接渲染完整数组或查询逐行补名 | 单次完整 A 股子集 API + 集合查询；前端虚拟化；P95 与 1 MiB payload 门禁 |
| B 股被误报缺失 | 直接以源权重总数减日线匹配数 | 先按 Security 事实字段限定 A 股；B 股不进入 coverage，不用代码前缀判断 |
| 停牌被误报缺失或无依据补 0 | 仅 LEFT JOIN 日线，或把全部 null 当平盘 | 只在同日 `suspend_type=S` 命中时使用 0%/FLAT；无停牌依据保留 null 和缺失数，不补 0，也不单独触发 PARTIAL |
| 技术内容诱发交易含义 | 用通道自动生成建议/动作 | 客观事实与用户 action 严格分离 |
| 状态稿被当成静态样例 | 把 Partial 三个缺失字段或上证 Loading 文案写死 | 状态组件由 capability/缺失字段驱动，Figma 只冻结结构、文案模板和视觉语义 |
| Figma 旧说明误导字段实现 | 继续读取 `425:190` 的振幅/较昨日 | 以 Basic 组件 `414:446`、详细口径 `425:219` 和三件套 15 项清单为唯一合同 |

## 13. 已确认的技术口径

1. 趋势通道仅支持上证指数，直接消费既有 SSE API，不开发十指数适配层。
2. 通道按短期25、长期90各自上下轨绘制；每个交易日都有竖线，颜色按当日收盘点相对各自下轨逐日决定并允许在交易日边界切换；右侧展示四个轨道值，不展示中轴。
3. 权重 API 返回完整 A 股子集；B 股不返回、不占 coverage；前端固定 10 行视窗、表头固定、内部滚动并虚拟化，不提供任意 limit。
4. 基本行情固定 15 项；日度指标无值显示 `--`，删除“成交状态”和“较昨日”。
5. 上涨/平盘/下跌只按最新有效源批次中的 A 股聚合；日线优先，确认停牌计入平盘，只有无日线且无停牌依据的 A 股进入 missing；该缺失不再单独触发 PARTIAL 或用户提示。
6. 基本行情与 Kline 的成交量、成交额统一取 `index_factor_pro`；`index_daily_serving` 只保留日期/价格锚点职责，不提供量额 fallback。

## 14. 版本记录

| 版本 | 日期 | 变更摘要 | 负责人 |
|---|---|---|---|
| v1.25 | 2026-08-22 | 最终收口指数详情：更新生产 SHA、2024/动态 MA、数据库与 Web-host 同拓扑性能；真实 2000 行按物理限制 N/A 关闭；同步权重排序、九转 M6-D、固定六周期与用户视觉验收 | Codex |
| v1.24 | 2026-08-17 | 将权重列表最终排序职责收敛到贡献计算后的 service：贡献点数值降序、null 置底、同值按 weight/code 决胜；前端保持 API 原序渲染 | Codex |
| v1.23 | 2026-08-16 | 收敛指数分钟完成状态：M6 发布边界验收标记完成，删除“Lake 尚未 ready”的过时风险，明确正式 Gold、本地七频、生产 404 与九转后续运维阶段的边界 | Codex |
| v1.22 | 2026-08-15 | 同步 M6-0 通过：冻结生产日线/分钟路由基线和 platform-only 发布范围，修复板块测试竞态并完成 Wealth 全量回归；M6-A 待独立审批 | Codex |
| v1.21 | 2026-08-15 | 同步 S7/M5 当前实现：page-init `supportsNineTurn=true` 并返回 `nineTurnPeriods`；原“不纳入九转”仅保留为 M1–M5-B 历史范围，M6 发布仍待后续 | Codex |
| v1.20 | 2026-08-14 | 完成 P10 业务读取切换：主要指数 bars 改为正式 Gold canonical bars，无 Silver fallback；同步能力探测、状态文案与有限只读验收 | Codex |
| v1.19 | 2026-08-13 | 完成 M5-B 真实 provider、bars-only Partial、Mock 清零与浏览器回归；更新 4,277×7 分区最终只读验收和性能证据 | Codex |
| v1.18 | 2026-08-13 | 回填 M5-B 正式 Gold 全历史与性能门禁；冻结 10000/5MB 拒绝语义、5000 正常分页，以及真实指标独立结算、bars-only PARTIAL 和 Mock 彻底删除方案 | Codex |
| v1.17 | 2026-08-12 | M3 对账：共享收敛与缩放已由 `b38ac20e`/`61a5adea` 完成，四类图表统一 dataKey、45～180/15 与自适应 120；后端合同不变 | Codex |
| v1.16 | 2026-08-12 | 冻结后续图表演进：先将股票分钟迁入 shared，再统一启用 45～180 根缩放与 1600px 默认 120 根；后端合同不变 | Codex |
| v1.15 | 2026-08-12 | 完成 M5-B 准备：确认 70 checks 已注册，增加 Orchestrator/Web Reader 合同防漂移、七频率错误 fixture 与正式 Gold 只读验收入口；正式文件验收和前端切换继续待办 | Codex |
| v1.14 | 2026-08-12 | 完成 A 股成分范围与停牌解析实现；回填 10 指数最终服务链 P95、上证最终 SQL 计划、2184 行 payload 及真实页面 READY 验收 | Codex |
| v1.13 | 2026-08-12 | 统一 page-init/weights 的 A 股成分范围；B 股排除在 rows/coverage/missing 外；确认停牌按 0%/FLAT 参与 breadth 与贡献，真实 A 股缺失才触发 PARTIAL；DTO 提升为 1.2.0 | Codex |
| v1.12 | 2026-08-11 | 完成 M5-A：新增正式 Silver Reader、独立双接口与错误映射、统一 capability 路由、本地七频率 controller/cache/竞态隔离、Mock v0 provider、共享分钟图表与局部状态；正式只读 P95、10000 根、浏览器和回归通过 | Codex |
| v1.11 | 2026-08-11 | 完成 M4：controller 落地页面/模块状态优先级、请求中止防串标、Empty/404/403/500 映射、Delayed/Partial 动态提示与趋势/权重局部重试；五个 Figma 状态和 404/Delayed 通过 1600×1200 浏览器验收，100 项 Wealth 与 82 项后端相关回归通过 | Codex |
| v1.10 | 2026-08-11 | 完成 M3 Loaded：独立路由与 10 卡导航、真实 API controller、null-safe adapter、三 Tab、15 项基本行情、完整权重虚拟滚动、SSE-only 趋势 primitive；通过 1600×1200 三画板、2224 行末行、9 code 零趋势请求和全量回归验收 | Codex |
| v1.9 | 2026-08-11 | 完成 M2 shared chart 与 stock adapter；落 null-safe series、四面板同步、90 根窗口、crosshair/tooltip、可选 primitive 接口及独立回归测试，并通过全量 Wealth 测试、构建和浏览器尺寸对账 | Codex |
| v1.8 | 2026-08-11 | 完成 M1 后端三接口与严格错误映射；补 factor/daily 源负例、动态 MA 回填测试、10 code/权重/旧契约回归及生产只读 P95；同步实际目录拆分 | Codex |
| v1.7 | 2026-08-11 | 外部核对确认 factor 量额准确；基本行情与 Kline 的量额统一改取 factor，删除 Kline daily JOIN 和 fallback；DTO 提升为 1.1.0 | Codex |
| v1.6 | 2026-08-11 | 修正 MA null 口径：删除 A500/固定日期 warm-up 特例；按实际有效历史根数判断，并将 DTO 合同提升为 1.0.1 | Codex |
| v1.5 | 2026-08-11 | 完成 M0：链接正式 DTO/审计并登记异常码；记录深市量额分叉、当时 A500 MA250 空值与真实 2000 行性能待验项；量额最终来源已由 v1.7 修订 | Codex |
| v1.4 | 2026-08-11 | 按最新 Figma 节点树补齐五态完整页面合同、状态组件拆分、系统颜色与逐画板测试；登记 1600×1200 骨架尺寸和旧概述文案冲突 | Codex |
| v1.3 | 2026-08-11 | 冻结逐交易日趋势判色和每日竖线；基本行情改为 15 项并删除成交状态/较昨日；补成分涨跌聚合 DTO、缺失规则与生产复核证据 | Codex |
| v1.2 | 2026-08-11 | 趋势通道收敛为仅上证指数直接调用既有 API；删除十指数适配层与中轴设计；补双通道绘制/颜色规则、成交状态和生产字段审计 | Codex |
| v1.1 | 2026-08-11 | 权重改为完整批次与 10 行虚拟滚动；补齐页面/模块异常恢复矩阵和当前股票详情实现差距 | Codex |
| v1 | 2026-08-10 | 基于现有代码、CodeGraph、Figma 与生产权重审计形成首版实施草案 | Codex |


## 2026-10-20 右栏提示遮挡修订（编码前）

XXM 实际页面验收发现，原提示覆盖层遮住了基本行情及预测条件。提示位置按 §7.5 调整，页头、Tab、左右栏尺寸、提示文案、颜色及状态合同沿用原设计。具体范围与授权见 XXM 方案 §12.60.1 及 LLD §38.4。


<a id="index-constituent-missing-quote-plan-20261020"></a>
## 15. 成分行情缺失展示修订（2026-10-20 实施，2026-11-04 用户验收通过）

### 15.1 目标与依据

管理员已确认：成分按月更新，日行情缺失不必再提示；名单继续按不晚于页面行情日的最新成分批次展示，贡献缺失显示 `--`。不新增价格列。2026-10-20 只读复核 Prod：上证行情日为 2026-10-19，9 月 30 日权重原始表及 serving 均 2,230 行，页面 A 股子集 2,190 行，matched 2,188、missing 2；信达证券 `601059.SH`、东兴证券 `601198.SH` 仍在该批次，两者当天没有有效日线或停牌记录。这是当次审计证据，不是固定代码或日期规则。

文档修订已获确认，管理员随后授权按本方案开发；本步开始前代码会因成分缺行情令 page-init/weights 为 PARTIAL，并展示两处提示。现已完成本步代码、回归及真实只读接口和页面验收；2026-11-04 管理员确认验收通过并授权收尾提交。本次不执行推送或部署。原历史验收和已有“右栏提示遮挡修订”均保留，后者继续负责其它有效提示的位置。

### 15.2 实现范围与验收

1. 后端 page-init 与 weights 取消“仅成分缺行情”触发 PARTIAL 的判断，完整名单、null、coverage 和 debug missingCount 保留；指数昨收缺失及其它失败继续按原规则处理。
2. 前端删除成分缺失专用提示来源；后端状态同步修订，避免改成“部分基本行情”继续提示。权重页签不因成分缺行情显示提示，其它 PARTIAL/DELAYED/error 继续保留。
3. 不改月度批次选择、A 股身份过滤、排序、贡献公式或停牌解析；不按 list_status/delist_date 另删成分。保持当前三列表格及现有 `--` 格式，不新增价格、涨跌幅或缺失数量展示。
4. 不改 DatasetDefinition、自动任务、Tushare 请求、存储、生产数据或配置；不新增开关。目标合同 1.3.2 一次同步本模块全部状态消费者，不由前端另算可用性或继续兼容旧状态口径。
5. 具体代码位置、测试、读写边界、失败与重试、预算及验收见[原 LLD §25](./index-detail-low-level-design-v1.md#index-constituent-missing-quote-20261020)。本步开发已获管理员明确授权；部署仍不在本轮范围，开发与验收分别记录，不沿用旧版本完成结论。


### 15.3 本步结果（2026-10-20）

已改两个 query service、异常 builder 和前端缺失原因收集；列表直接复用原有完整行与 `--` 渲染，没有新增价格列、配置、SQL 或数据写入。后端相关 48 项、页面与状态组件 35 项通过；Wealth 全量 1,193 项通过，随后对两处夹具真实性修正又定向跑 35 项通过；typecheck/build 通过。真实只读 HTTP 20 次及 Chrome 页面已验证：上证 total=2190、matched=2188、missing=2 仍保留，页面和贡献列表不再提示，末尾两只贡献为 `--`。完整证据与本地/生产边界见 LLD §25.7。原本地 8000 进程仍加载旧代码，验收时临时进程与请求转发均已清理；长期本地生效需重新加载后端，Prod 生效需另行发布。

<a id="index-minute-kernel-integration-plan"></a>

## 16. 本地 DG 指数分钟线接入算子库（2026-11-24）

**2026-11-27｜已确认的后续修正。** 本地指数分钟行情、指标和九转接口移除 `startDate`，使用截止日、根数与现有游标。本节原参数和验收记录保留实施时语义。具体范围和验收见[读取优化方案 §7](../../../../docs/architecture/technical-indicator-read-optimization-plan-v1.md#local-minute-end-and-count)。

### 16.1 目标和范围

本地指数详情的 1、5、15、30、60、90、120 分钟 K 线与 MA、BOLL、MACD、KDJ 通过 `/minutes` 和 `/minute-indicators` 两条本地接口由算子库提供。指数名单、北证 50 空态和 Wealth 开发模式的分钟主图入口沿用现有合同。随后完成的九转接入使 5／15／30／60／90／120 分钟的标记随 `/minutes` 返回，技术面其他周期可经 `/minute-nine-turn` 按需计算。XXM 研究仍从 DG 指数分钟技术指标成品读 MACD。 [分钟 API 合同](index-detail-minutes-api-contract-v1.md) · [XXM 分钟读取](../../../../src/biz/queries/wealth/market/index_detail_xxm/source.py#L252)

指数详情分钟路由只在本地满足能力条件时挂载。早期用于独立验收的 DG 和 Prod 指数 5 分钟区间读取已于 2026-11-27 清退。本地页面使用按截止时间和根数取行情的路径。 [清退验收](../../../../docs/datasets/index-minute-volume-normalization-low-level-design-v1.md#index-minute-interval-retirement-result) · [分钟接口范围](index-detail-minutes-api-contract-v1.md#1-边界)

### 16.2 取数和合成

**传给算子库的是截止时间和要返回的根数。** 例如，业务请求「上证综指 30 分钟，截至 11 月 17 日，返回最近 500 根」。算子库自行决定需要读取哪些文件、实际要读多少基础行情和预热行情，并返回每根行情的时间和结果。业务后端直接组装接口响应，无需提前查询有哪些行情日期或逐日数根数。首屏的 `endDate` 包含当天，续页按现有游标确定截止时间，严格早于上一批第一根。若请求带 `startDate`，它只限制可返回的范围，预热可以读得更早。

**每批文件执行一条 DuckDB SQL。** 算子库从近到远选一批 Parquet 文件，把文件列表一次传给 `read_parquet`，同一条 SQL 完成标的过滤、时间排序和限量。需合成时，先在同一条 SQL 内按窗口合成，再按合成后的根数限量。只有实际结果仍不够目标、预热或下一页探测时，才对更早的一批文件执行下一条 SQL。单次查询可以扫描多份 Parquet。

- **1、5、15、30、60 分钟。** 按根数读取 DG `gold/quote/major_index_mins` 行情。接入验收已对照时间、四价、量额和历史边界。 [现行数据集配置](../../../../packages/technical_indicators/src/goldenshare_technical_indicators/configuration/datasets.py#L60)
- **量额。** 分钟算子和接口返回成交量股、成交额元。2026-11-27 完成历史修复后，五个直读周期使用已存股数，90／120 分钟直接汇总基础行情股数。页面将分钟股数除以 100，统一以手、万手或亿手展示。此前对 11-10 至 11-24 沪市数据按日期乘 100 的读时换算已撤除，保留为历史记录。 [量额历史与现行规则](index-detail-low-level-design-v1.md#index-minute-kernel-volume) · [归一化验收](../../../../docs/datasets/index-minute-volume-normalization-low-level-design-v1.md#index-minute-volume-dg-first-routine-result)
- **90、120 分钟。** 分别读取 DG 正式 `silver/quote/major_index_mins` 的 30、60 分钟。按截止时间从近到远批量读日期分区，每批按既有窗口聚合，再按合成后的时间和根数选取。`latest_rows` 数的是合成后的 K 线，预热也按合成后的根数算。取够目标、分页探测和必要预热后停止，历史不足则交付实际根数。对读到的行情直接合成。Gold 生产时的完整性审计和窗口点数检查留在数据生产环节。 [Gold 生成的起始数据](../../../../lake_console/orchestrator/src/orchestrator/defs/assets/major_index_mins_gold.py#L87) · [读取步骤和例子](index-detail-low-level-design-v1.md#index-minute-kernel-aggregation)
- **接口。** 首屏默认 500 根，续页沿用游标，现有请求上限和回包体积限制继续适用。`/minutes` 返回行情和适用周期的九转，`/minute-indicators` 返回常用指标，并按 §16.4 移除历史累计根数字段。相同标的、频率和窗口得到相同目标时间键，指标使用这批行情及其所需预热。指标请求失败时，`/minutes` 仍可独立返回行情。 [现有分钟 API 合同](index-detail-minutes-api-contract-v1.md)

### 16.3 推进与验收

| 阶段（均已完成） | 原定任务 | 通过条件 |
| --- | --- | --- |
| 1. 接入五个直接读取周期 | 落地按截止时间和根数读取 DG 的 1、5、15、30、60 分钟行情，每批一条 SQL。接入成交量兼容和指标计算。 | 用有界样本核对同批跨 2026-11-09／11-10 的成交量、指标和预热，回归已验收的 5 分钟区间指令。先在算子库内验收。 |
| 2. 单独落地 90／120 分钟合成 | 在算子库读取阶段分别用 DG Silver 30／60 分钟合成 90／120 分钟。按合成后的根数取最近 N 根并准备预热，再计算指标。 | 与现有 Gold 成品对照首根竞价、跨午休窗口和收盘，验证按实读行情合成及跨日取最近 N 根。 |
| 3. 本地两条接口切换 | 将两条本地接口切到已验收的七频算子输出，从指标回包移除 `observationCount`，同步 API 合同和前端类型。 | 用真实接口核对首屏、续页、历史到头、北证 50 空态、指标失败时行情可用及现行分页性能，并核对新回包字段。 |

**阶段 1、2 已完成算子库实现和独立审计。** 正式 DG 五个直读周期逐根核对了 K 线、量额和指标。90／120 分钟分别从 Silver 30／60 分钟合成，结果与既有 Gold 成品对照通过。两阶段的代表窗口均只执行一条 Parquet 读取 SQL。 [阶段 1 审计](index-detail-low-level-design-v1.md#index-minute-kernel-stage-1-acceptance) · [阶段 2 审计](index-detail-low-level-design-v1.md#index-minute-kernel-stage-2-acceptance)

代码接线、合成时段和验收落点见 [LLD §29](index-detail-low-level-design-v1.md#index-minute-kernel-integration-lld)。

**阶段 3 已通过本地接口独立验收。** 两条接口均接入算子库。正式 DG 验收覆盖七频的 500 根首屏和旧游标续页，并通过 5,000 根指标续页和 5 MB 限制。 [阶段 3 审计](index-detail-low-level-design-v1.md#index-minute-kernel-stage-3-acceptance)

### 16.4 第三阶段回包规则

阶段 3 从本地 `/minute-indicators` 每条指标记录中移除 `observationCount`。前端继续用 `tradeTime` 对齐行情和指标，使用原有 `paramsKey`、`indicatorVersion`。算子库按截止时间和返回根数取行情，预热由指标决定。DG 指数分钟技术指标成品中的 `observation_count` 继续供 DG 原有数据检查使用，XXM 研究沿用现有成品来源。 [实施与验收](index-detail-low-level-design-v1.md#index-minute-kernel-stage-3) · [DG 成品检查](../../../../lake_console/orchestrator/src/orchestrator/defs/io/major_index_mins_technical_writer.py#L735)

<a id="index-trend-channel-operator-design"></a>
## 17. 原趋势通道专项第三阶段设计与实施（2026-11-25，历史）

目标是让上证页面使用算子库完整计算的四轨，同时保留公共指标复用和原画法。本节是后续批准设计，覆盖前文旧通道请求及局部重试的目标行为，不改写历史实现与验收结论；阶段一算子已完成，阶段二股票接入验收后才进入第三阶段。

1. 业务后端指定算子清单，算子库返回通用 `CalculationResult`。每个指标有独立、明确的 build，公共组合复用，业务显式组合专属结果，不用笼统 special 函数、不复制公共映射、不把周期判断堆进公共函数。先整理股票日/周/月映射并审计；指数采用自己的类型与组装，不导入股票 DTO。
2. 上证日线保留 `index-detail/kline` 及 debug 入口，在日线清单中追加通道。周月线使用的公共清单及映射不加通道，其他指数和周期不新增字段。四轨随 `bars[].factors.trendChannel` 返回，字段为 `shortUpper/shortLower/longUpper/longLower` 四个必有数值；后端明确 factor/bar/response 类型，普通、debug、OpenAPI 和前端一起迁移。
3. DG 沿现有 `end/latest_rows` 读取及本批九转，Prod 沿原目标日期范围计算及原独立九转；上证两端均保留原 `nextEndDate`、每批 500 根和历史下界。固定预热 500 根、每轨绝对误差不超过 0.01 点，其他指标需求仍取最大值，不逐指标查源。
4. 首批 controller 和历史 `loadPage()` 都从各自日 K 响应转换通道点，完整转换后才保存批次和游标。历史页失败保持原图和游标，原截止日重试。图层、技术面直接使用已保存四轨，开关只控制绘制；摘要固定为首批最后一根日 K，历史页不改摘要。
5. 移除页面的旧通道请求、独立加载、专用重试及由它制造的 PARTIAL。九转、权重、分钟、识别等原行为保持；通道绘制、逐日颜色、预取、缓存和图表位置保持。页面退出旧调用与第四阶段删除无消费者旧模块分开，不清理基础指数行情。

具体函数、类型、完整消费者、失败/取消、性能预算与逐项验收以[专项 LLD §4.3](../../../../docs/architecture/technical-indicator-trend-channel-low-level-design-v1.md#43-阶段三逐指标组装整理与上证日线接入)为实施依据；[原页面 LLD 后续设计](index-detail-low-level-design-v1.md#index-trend-channel-operator-lld)记录页面交接，[API 后续合同](index-detail-api-contract-v1.md#index-trend-channel-operator-api)记录字段范围。没有新增待管理员拍板项。当前源码已按本节实现；128 项后端、104 项前端及单指数 DG 有界 HTTP/浏览器验收通过。旧 Web 夹具既有失败与环境边界见[专项 LLD §12](../../../../docs/architecture/technical-indicator-trend-channel-low-level-design-v1.md#trend-stage3-results)。未部署，不改变既有历史验收范围。

<a id="major-index-daily-trend-channel-page-design"></a>

## 18. 主要指数日线趋势通道页面接入（2026-11-30）

阶段 2 在现有指数详情页把阶段 1 的四轨展示给 `majorIndices / CN_A` 名单内十个指数。普通和调试页使用各自的盘口、日 K 地址，复用日线页面控制器和图表。日线四轨、日期、游标和诊断字段以 [API 合同 §5.9](index-detail-api-contract-v1.md#index-trend-channel-operator-api) 为准。布局、图层控件、画法和四项摘要使用现有上证页面和 [标杆需求 §2.1](index-detail-benchmark-requirement-v1.md#21-figma-依据) 的视觉基准。 [扩展方案及阶段边界](../../../../docs/architecture/technical-indicator-kline-composition-refactor-plan-v1.md#major-index-daily-trend-channel-plan)

| 交付原则 | 本阶段实施与验收 |
| --- | --- |
| 事实源单一 | 四轨只取同页日 K 的 `factors.trendChannel`。技术面仅显示首批末根，历史翻页只扩展图表。 |
| 契约先行 | 普通、调试共用日线数据类型，非空页每根必有四轨。周月线和分钟保留各自的类型。真实响应驱动页面验证。 |
| 配置一致 | 页面按后端 `supportsTrendChannel` 和当前周期决定可选图层。使用现有配置的十个指数校验，阶段 2 不新增配置。 |
| 默认显式 | 上证有四轨时默认趋势通道，其余默认均线；图层切换只绘制。校验空页、首批和续页失败、同参重试。 |
| 排序与筛选确定 | 日期升序且唯一，续页在已显示日期之前。先校验同页行情、九转和四轨，再保存本页及新游标。 |
| 性能预算前置 | 首批用盘口日期请求 500 根，续页用后端游标。到头停翻。验收记录正常、同参重试和取消请求，正式读取为零。 |
| 异常与诊断标准化 | 复用日 K 原错误流程和调试投影。首批失败保留盘口用于同参重试，续页失败保留原画面、已加载页和游标。 |
| 测试面向页面结果 | 普通生产构建与开发调试页连接隔离后端，核对四轨、主图、摘要、网络请求和切换行为。 [逐文件要求和验收矩阵](../../../../docs/architecture/technical-indicator-kline-composition-refactor-low-level-design-v1.md#major-index-daily-trend-channel-stage2) |

<a id="local-index-detail-dg-facts-plan"></a>

## 19. 本地指数详情改读 DG 每日指标和成分数据（2026-12-02）

本专项把本地指数详情首屏的估值、换手率、市值和成分涨跌统计，以及「成分股」页签的数据来源切到 DG。指数盘口的价格、量额及实际行情日期已读 DG 普通指数日线。继续沿用现有普通和调试地址、请求参数、回包、页面交互以及日 K 的日期传递。Prod 路径沿用现有 PostgreSQL 查询，本专项范围为本地指数详情业务取数。 [当前来源审计](../../../../docs/architecture/technical-indicator-local-backend-source-audit-v1.html)

两个 DG 数据集已按各自合同独立交付。指数每日指标 Raw 自 2020 年补到 2026-12-01，按实际交易日发布，源端确实缺少的行按已验收记录保留。指数成分权重 Raw 已验收到 2026 年 11 月，按指数和自然月保存，保留源端实际批次日期。两个 Sensor 的运行验收继续按各自数据集方案记录。阶段 2 按盘口最新可用交易日核对成分行情。缺口审计限于目前仍上市、样本日在有效上市期内且当天应有行情的 A 股成分。2026-12-01 十个主要指数样本符合该口径，作为阶段 2 的开工依据。 [指数每日指标 Raw](../../../../lake_console/docs/design/dagster-index-daily-basic-raw-onboarding-plan-v1.md) · [指数成分权重 Raw](../../../../lake_console/docs/design/dagster-index-weight-raw-onboarding-plan-v1.md) · [阶段 2 开工审计](index-detail-low-level-design-v1.md#local-index-detail-dg-facts-stage-2-readiness)

| 阶段 | 现有链路与修改 | 通过条件 |
| --- | --- | --- |
| 1. 首屏每日指标，已通过 | 普通和调试 `/page-init` 按该指数和 `asOfTradeDate` 读取 DG 的当天文件，组装原 `dailyBasic` 六项。无同日行、源端少行或字段为空时沿用原缺值和状态规则。 | 有覆盖的指数逐字段与同日 DG 对照，核对有覆盖、源无覆盖、休市及日期滞后场景。本地两条入口对 `core_serving.index_daily_basic` 零查询。Prod 和成分数据保持现行取数。 |
| 2. 首屏成分统计和成分页签，已通过 | `/page-init` 的 `constituentBreadth` 与 `/weights` 的成分名单、权重和贡献点共用 DG 批次选择和成分事实读取。以 DG 同口径指数日线确定实际行情日。权重选不晚于该日的最近真实批次，配上同日股票普通日线涨跌幅、证券身份、停牌依据。贡献点继续用同一根指数日线的昨收和现有公式。 | 同一个指数和实际行情日，首屏与页签使用相同权重批次、A 股范围及涨跌幅判断。分别核对没有权重批次、选中批次但筛选后没有 A 股的两种回包。普通、调试各自的请求时机不变。本地四条入口对这几项原 Prod 业务查询零调用。跨月、B 股排除、停牌、缺行情、贡献及诊断的回归见 [LLD §31.6](index-detail-low-level-design-v1.md#local-index-detail-dg-facts-stage-2-audit)。 |

本地直接读取已发布的 Raw 指数每日指标和 Raw 指数成分权重。Foundation 负责文件路径、投影和批量读，业务后端负责日期选择、成分业务规则及回包组装。每次请求只读本次需要的分区，已读出的同一批成分结果在该请求内复用。成分股页签继续在点开后加载。日 K、技术指标算子、DG 的数据生产以及通用 Quote 接口沿用原链路。 [逐文件设计、预算和验收](index-detail-low-level-design-v1.md#local-index-detail-dg-facts-lld)
