# 股票详情页｜真实 API 接入技术实施方案 v1

**2026-12-20 单日资金统计。** 右侧资金按[专项方案](stock-detail-money-flow-plan-v1.md)与[专项 LLD](stock-detail-money-flow-low-level-design-v1.md)独立接入。下文首期约束保留其原始适用范围。日 K 和初始化接口仍不读取资金表。

**2026-11-30，股票首屏盘口对齐已发布。** 本地和 Prod 均从首批日 K 末根组装盘口，初始化只提供页面日期、股票身份和图表选项。接口合同见 §3.1 和 [§3.2](#stock-daily-kline-contract)，[正式 Prod 验收](stock-detail-first-screen-and-local-dg-read-low-level-design-v1.md#prod-stock-daily-quote-prod-acceptance)已通过。

**2026-11-27阶段1更新。** 后端各环境日线已在同次算子计算中返回必有 `nineTurnMarkers`，Python/TypeScript及OpenAPI已同步；后端106项、前端52项限定测试、类型检查及隔离生产构建通过。阶段2的页面切换和旧接口删除、阶段3的真实Prod来源与浏览器验收尚未开展，未部署。执行及另一次自审见[九转LLD §12.8](../../../../docs/architecture/technical-indicator-nine-turn-low-level-design-v1.md#prod-stock-nine-turn-stage1)。

> 2026-11-27设计冻结记录：Prod股票日线九转并入现有日K算子请求，`nineTurnMarkers`在各环境日线回包中必有；管理员批准删除旧 `/stock-detail/nine-turn` 及专用查询代码。普通本地日线也采用同一输出合同，Prod不新增本地式分页。具体口径见[本页日线补充合同](#prod-stock-nine-turn-contract)及[九转专项LLD §12](../../../../docs/architecture/technical-indicator-nine-turn-low-level-design-v1.md#prod-stock-nine-turn-lld)。以下原阶段“Prod合同不变、独立九转请求”的限制不再适用于本次已批准变更，现有实现及历史验收不改写为本次已完成。

> 2026-11-26 趋势通道专项阶段四（源码清理，未部署）：旧股票/上证独立通道接口、上证专用计算器与缓存、股票旧成品读取器和开关、前端旧请求已删除。现行四轨随日K接口返回；首批、续页、开关、摘要及环境差异沿专项LLD。下文涉及旧独立通道读取、请求或专用测试的内容仅保留为原阶段历史记录；本文其他功能与验收记录保持。现行依据及本次验收见[专项LLD §5](../../../../docs/architecture/technical-indicator-trend-channel-low-level-design-v1.md#5-阶段四旧业务清理与总验收)。

> 2026-11-04数量合同修订：股票日线 `/api/v1/wealth/market/stock-detail/kline` 默认 `limit=500`，合法范围 `1～500`；超限沿原参数错误 HTTP 400、`code=400001`，不截断、不拆多次计算。现页面显式传300仍合法，本轮不改页面、请求时机或其他接口。其余技术指标内核与后续产品工作的状态以[股票日线专项LLD](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-kernel-stock-daily-api-integration-low-level-design-v1.html)为准。

> 2026-11-24｜股票前复权周、月线已接入股票详情并完成验收。接口增量合同见[§3.2.1](#stock-period-contract)，其余内容记录日线的实施口径。

> 用途：把股票详情页真实 API 接入需求转成可实施的前后端工程方案。
> 阶段：编码前。  
> 产物性质：实现设计基线。

关联文档：

1. [股票详情页标杆需求 v1](/Users/congming/github/goldenshare/wealth/docs/pages/stock-detail/stock-detail-benchmark-requirement-v1.md)
2. [股票详情页 M2 编码前门禁 v1](/Users/congming/github/goldenshare/wealth/docs/pages/stock-detail/stock-detail-m2-coding-gate-v1.md)
3. [股票详情页真实 API 对接方案 v1](/Users/congming/github/goldenshare/wealth/docs/pages/stock-detail/stock-detail-real-api-stk-factor-pro-integration-plan-v1.html)
4. [stk_factor_pro 数据覆盖审计 v1](/Users/congming/github/goldenshare/wealth/docs/pages/stock-detail/stk-factor-pro-data-coverage-audit-v1.md)
5. [详情页指标动态纵轴与日线成交量展示技术方案 v1](/Users/congming/github/goldenshare/wealth/docs/system/detail-chart-indicator-visible-range-and-daily-volume-display-implementation-design-v1.md)

---

## 1. 本轮实现目标

1. 新增财富系统股票详情 API：
   - `/api/v1/wealth/market/stock-detail/page-init`
   - `/api/v1/wealth/market/stock-detail/kline`
2. 前端股票详情页接入真实 API。
3. 保留未接真实数据区域的现有 mock / disabled / toast。
4. 不复用旧 `/api/v1/quote/detail/*`。
5. 不删除旧 quote 代码。

---

## 2. 代码落点

### 2.1 后端目录

```text
src/biz/
  api/
    wealth/
      market/
        stock_detail.py
  queries/
    wealth/
      market/
        stock_detail/
          __init__.py
          stock_detail_query.py
          stock_detail_query_service.py
  schemas/
    wealth/
      market/
        stock_detail.py
  services/
    wealth/
      market/
        stock_detail/
          __init__.py
          stock_detail_field_mapper.py
```

约束：

1. 不放到 `src/biz/api/quote.py`。
2. 不在 `src/biz/queries/quote_query_service.py` 上继续堆逻辑。
3. 不扁平堆到 `src/biz/queries/wealth/market` 根下。
4. 不改 `platform` / `operations`。

### 2.2 前端目录

```text
wealth/src/
  app/
    routes/
      routerState.ts                     # 站内返回或首页 fallback 的唯一判断点
  shared/
    ui/
      detail-return-home/
        DetailReturnHomeButton.tsx
        detail-return-home-button.css
  features/
    stock-detail/
      api/
        stockDetailApiClient.ts
        stockDetailApiTypes.ts
        stockDetailViewModelAdapter.ts
      model/
        stockDetailTypes.ts
        stockDetailConstants.ts
      chart/
      sidebar/
      layout/
  pages/
    stock-detail/
      StockDetailPage.tsx
      stock-detail-page.css
      StockDetailPage.test.tsx
```

约束：

1. 页面文件只做编排。
2. API response 到 UI view model 必须经过 adapter。
3. 组件内禁止散落真实字段映射。
4. 资金统计单独请求。右侧板块和用户动作各自沿用现有来源，均不混入 K 线对象。
5. 已加载详情的 `StockBreadcrumbActionBar` 右侧使用共享 `DetailReturnHomeButton`。按钮不自行判断浏览器历史；页面调用 `returnToWealthOverview()`，仅对 `navigateWealth()` 写入的站内来源标记执行 `history.back()`，其它情况 replace 到市场总览，避免直达详情时离开行情系统。
6. 股票 loading/error 壳当前没有面包屑，保持既有 Figma 骨架，不在本轮新增返回按钮。

---

## 3. 后端 API 设计

### 3.1 `GET /api/v1/wealth/market/stock-detail/page-init`

参数：

| 参数 | 必填 | 类型 | 说明 |
|---|---|---|---|
| `tsCode` | 是 | string | 股票代码，例如 `603806.SH`。 |
| `tradeDate` | 否 | date | 页面期望交易日；不传时复用 `MarketPageContextQuery` 默认规则。 |
| `debug` | 否 | boolean | 返回调试信息，默认 false。 |

后端解析页面交易日，并按股票代码取证券身份。本地读取 DG 股票基础信息和上交所交易日历，Prod 使用 `core_serving.security_serving` 和 `core_serving.trade_calendar`。初始化的职责限于这两类查询及图表选项组装。

回包为 `pageContext`、`stock`、`chartDefaults`、`capabilities` 及调试信息 `debugInfo`。盘口和行情状态由首批日 K 回包提供。 [初始化组装](../../../../src/biz/queries/wealth/market/stock_detail/stock_detail_query_service.py#L54)

<a id="stock-daily-kline-contract"></a>

### 3.2 `GET /api/v1/wealth/market/stock-detail/kline` 日线

参数：

| 参数 | 必填 | 类型 | 说明 |
|---|---|---|---|
| `tsCode` | 是 | string | 股票代码。 |
| `period` | 否 | string | 日线使用 `day`，省略时默认 `day`。 |
| `adjustment` | 否 | string | 首期只允许 `forward`。 |
| `tradeDate` | 否 | date | 页面交易日。首批同时将此日期用作 `endDate`。 |
| `endDate` | 否 | date | 截止日期。 |
| `limit` | 否 | int | 默认 500，合法范围 1～500。 |
| `debug` | 否 | boolean | 返回调试信息。 |

本地和 Prod 的股票日、周、月 K 线请求传入 `startDate` 均返回 HTTP 400 / `400001`。回包 `meta.startDate` 保留为 `null`。Prod 日线可用更早的 `endDate` 单独取一批历史。 [起始日退场设计](../../../../docs/architecture/technical-indicator-read-optimization-low-level-design-v1.md#prod-kline-start-date-retirement)

按截止日取最近 `limit` 根并按日期升序返回。Prod 日线从 `core_serving.equity_daily_bar` 读取不复权行情，与 `core.equity_adj_factor` 的股票复权因子一并交给算子库。股票每日指标表 `core_serving.equity_daily_basic` 按同批日 K 的交易日提供换手率和量比。本地沿用 DG 同类数据源。前复权行情和指标随该批返回。

返回：

1. `pageContext`
2. `stockRef`
3. `period`
4. `adjustment`
5. `sourceAdjustment`
6. `bars[]`
7. `meta`
8. `dataStatus`
9. `nineTurnMarkers[]`
10. `quote`（仅当显式的 `tradeDate` 与 `endDate` 相同，空批次返回 `null`）

页面先取得 `pageContext.tradeDate`，再把它同时传为日 K 首批的两个日期。末根早于页面日期时，盘口显示末根日期，行情状态为 `DELAYED`，页面锚点保持为初始化给出的日期。本地由 `meta.nextEndDate` 驱动续页，Prod 首批回包省略该游标。

性能要求：

1. 默认最多 500 根，历史不足返回实际数量。
2. 最大不超过 500 根；超限返回原参数错误，不截断为500根。
3. 只查询页面首期所需字段。
4. 不查询分钟线、不查询板块、不查询资金。

<a id="prod-stock-nine-turn-contract"></a>

#### 日线九转的已确认合同（2026-11-27，阶段1后端已实现）

各环境股票日线统一从同次算子计算取得九转，`GET /api/v1/wealth/market/stock-detail/kline`返回必有 `nineTurnMarkers`。每项沿用 `tradeDate`、`tradeTime`、`direction`、`sequenceNumber`、`completed`，按该批日K日期升序，日线 `tradeTime=null`；图上只显示1—9，第9根保留完成样式。正常无标记及合法空日K返回 `[]`，缺失字段或错误结果不能按空数组处理。

Prod继续读取自己的股票普通日线和股票复权因子，九转与价格、原指标和趋势通道共用已准备的前复权输入。股票日线的计算和结果校验与本地分页标志分开，普通本地日线也返回该数组。日线上限仍为 500 根，本地通过日期游标翻页，Prod 页面加载首批。盘口合同见 §3.2。周月线沿用原有同名数组。

页面首屏直接校验、保存同批标记，本地续页仍与该批K线一起提交；开关只控制绘制。九转失败、取消、错误结果及重试跟随日K，不再保留独立加载和专用重试。前后端类型、OpenAPI及全部测试输入同时迁移，股票页原独立九转请求清零。

旧 `GET /api/v1/wealth/market/stock-detail/nine-turn`及专用查询代码按管理员决定删除，原2000根、独立日期窗口和游标合同一并退出，旧路由和OpenAPI不保留，也不转发成500根日K。指数九转、股票分钟/周月线及共用绘图保持；DG生成、同步、sensor、数据文件、Prod股票日线前复权九转表及运营统计不在本期。具体删除、保留、预算及验收清单以[九转专项LLD §12](../../../../docs/architecture/technical-indicator-nine-turn-low-level-design-v1.md#prod-stock-nine-turn-lld)为准。

<a id="stock-period-contract"></a>

#### 3.2.1 股票前复权周线、月线

DG 和 Prod 使用同一套接口字段。`/page-init` 按当前环境的算子能力在 `chartDefaults.availablePeriods` 和 `capabilities.nineTurnPeriods` 追加 `week`、`month`，默认仍展示日线。已启用周月线时 `supportsWeeklyMonthly` 为 `true`。

| 操作 | `/kline` 参数 | 回包 |
| --- | --- | --- |
| 打开周线 | `period=week`、`adjustment=forward`，以 `pageContext.tradeDate` 同作 `tradeDate` 和 `endDate`。`limit` 默认 100，合法范围 1～100。 | 最多请求根数，`meta.nextEndDate` 给出更早一批的截止日。 |
| 周线左拖 | 原 `tradeDate` 和 `limit`，把上次的 `meta.nextEndDate` 带作 `endDate`。 | 更早的一批，历史到头时 `meta.nextEndDate` 为 `null`。 |
| 打开月线 | `period=month`、`adjustment=forward`，以页面日期作 `tradeDate` 和 `endDate`，省略 `limit`。 | 截至该月的全部可用成品，受算子现有输出上限约束，`meta.nextEndDate` 为 `null`。 |

直接请求省略日期时沿用现有 20:00 规则，周月线页面使用初始化日期或后端给出的续页截止日。周月响应沿用 `pageContext`、`stockRef`、`bars`、`meta` 和 `dataStatus`，同批返回 `nineTurnMarkers`。每根 `bars[].tradeDate` 同时用于横轴、指标和提示框，九转标记用相同日期。`amplitude`、`turnoverRate` 首期返回 `null`，周月线提示框省略两项。首屏数据延迟时，保留可用数据并用 `dataStatus.note` 提示；续页沿用首屏提示。阶段三详细状态、字段和测试见[股票周月线 LLD](../../../../docs/architecture/technical-indicator-stock-period-low-level-design-v1.md#stock-period-page)。

按 [Wealth 交付清单 §2.18](../../system/module-delivery-checklist-v1.md)核对八项原则。

1. DG 与 Prod 分别使用已发布的股票前复权周月线成品，算子每次读取的成品同时供行情、指标、九转和提示框使用。
2. 复用 `/kline`，周月回包合同和日期规则固定后接入前端。
3. 周线首期 100 根配置和 `0.00001` 预热精度独立传入，同一环境的首批与续页使用同一组指标和配置。
4. 日线缺省 500 根，周线缺省 100 根，月线一次返回可用历史。页面锚沿用 20:00 规则。
5. 算子按截止周期从新到旧选出一页，按时间升序交付。续页以算子给出的截止日取数，页面按原顺序追加。
6. 周线最多用 `100 + 359` 根计算，月线按实际成品根数。接口与浏览器分开记录耗时和实际读取，使用[专项 LLD 的预算](../../../../docs/architecture/technical-indicator-stock-period-low-level-design-v1.md#stock-period-performance)。
7. 正常、延迟和空结果由接口提供状态，失败沿用已有错误和重试流程。调试信息来自同次执行。
8. 用真实接口和页面验收日期、指标、九转、切换周期、左拖与延迟恢复，并回归股票日线和分钟线。

---

## 4. DTO 设计

### 4.1 `StockDetailPageInitResponseDto`

包含：

1. `pageContext: MarketPageContextDto`
2. `stock: StockIdentityDto`
3. `quote: StockQuoteSnapshotDto | null`
4. `chartDefaults: StockChartDefaultsDto`
5. `capabilities: StockDetailCapabilitiesDto`
6. `dataStatus: DataStatusDto`
7. `debugInfo?: StockDetailDebugInfoDto`

### 4.2 `StockDetailKlineResponseDto`

包含：

1. `pageContext: MarketPageContextDto`
2. `stockRef: StockRefDto`
3. `period: "day"`
4. `adjustment: "forward"`
5. `sourceAdjustment: "qfq"`
6. `bars: StockKlineBarDto[]`
7. `meta: StockKlineMetaDto`
8. `dataStatus: DataStatusDto`
9. `debugInfo?: StockDetailDebugInfoDto`
10. `nineTurnMarkers: NineTurnMarkerDto[]`（阶段1已实现；日线、本地分页与周月线统一为必有数组）

### 4.3 `StockChartDefaultsDto`

固定值：

```json
{
  "defaultPeriod": "day",
  "defaultAdjustment": "forward",
  "sourceAdjustment": "qfq",
  "availablePeriods": ["day"],
  "availableAdjustments": ["forward"],
  "availableMainOverlays": ["MA", "BOLL"],
  "availableIndicatorTabs": ["VOL", "amount", "MA", "MACD", "KDJ", "BOLL"]
}
```

说明：

1. 对外 API 统一 `forward`。
2. 底层字段映射到 `*_qfq`。
3. 不返回 `qfq` 作为前端枚举值。

### 4.4 `StockTechnicalFactorsDto`

字段：

| 子对象 | 字段 | 来源 |
|---|---|---|
| `ma` | `ma5/ma10/ma20/ma30/ma60/ma90/ma250` | `ma_qfq_*` |
| `boll` | `upper/middle/lower` | `boll_upper_qfq/boll_mid_qfq/boll_lower_qfq` |
| `macd` | `dif/dea/macd` | `macd_dif_qfq/macd_dea_qfq/macd_qfq` |
| `kdj` | `k/d/j` | `kdj_k_qfq/kdj_d_qfq/kdj_qfq` |

禁止：

1. 不返回 `MA15`。
2. 不返回 `MA120`。
3. 不做临时计算。
4. 不让前端计算。

---

## 5. 字段映射规则

### 5.1 价格字段

| DTO 字段 | 来源字段 |
|---|---|
| `price.open` | `open_qfq` |
| `price.high` | `high_qfq` |
| `price.low` | `low_qfq` |
| `price.close` | `close_qfq` |
| `price.preClose` | `pre_close` |
| `price.change` | `change` |
| `price.pctChg` | `pct_chg` |

说明：首期图表价格用前复权 qfq；涨跌额与涨跌幅承接源表字段，不在前端重新计算。

### 5.2 量额字段

| DTO 字段 | 来源字段 | 源单位 |
|---|---|---|
| `volume.vol` | `vol` | 手 |
| `volume.amount` | `amount` | 千元 |

展示格式由前端 formatter 处理，API 不返回中文格式化字符串。

### 5.3 盘口摘要字段

| DTO 字段 | 同一回包的末根日 K |
|---|---|
| `quote.tradeDate`、`open`、`high`、`low`、`close`、`preClose` | 逐项复制同名字段 |
| `quote.change`、`changePct` | 逐项复制同名字段 |
| `quote.vol`、`volDisplay`、`amount`、`turnoverRate`、`volumeRatio` | 逐项复制同名字段 |
| `quote.price` | 末根 `close` |
| `quote.direction` | 按末根 `changePct` 计算 |

盘口摘要展示首批实际日 K 末根的日频行情。 [字段组装](../../../../src/biz/services/wealth/market/stock_detail/stock_detail_field_mapper.py#L72)

---

## 6. 前端接入设计

### 6.1 API client

新增：

```text
wealth/src/features/stock-detail/api/stockDetailApiClient.ts
wealth/src/features/stock-detail/api/stockDetailApiTypes.ts
```

职责：

1. 请求 page-init。
2. 请求 kline。
3. 处理超时与 HTTP error。
4. 不做字段业务解释。

### 6.2 ViewModel adapter

新增：

```text
wealth/src/features/stock-detail/api/stockDetailViewModelAdapter.ts
```

职责：

1. 把 API DTO 转为页面现有 `StockDetailViewModel`。
2. 把源表已有 MA 档位转为图表显示项。
3. 禁止补造 MA15/MA120。
4. 移除资金示例，其他未接真实的模块保留各自的独立示例。

### 6.3 页面状态

1. loading：page-init 或 kline 未返回。
2. error：API 返回错误或请求超时。
3. ready：page-init 与 kline 均可用。
4. delayed：`dataStatus.status == "DELAYED"` 时在 debug/状态区展示，不阻断页面。

---

## 7. 测试设计

### 7.1 后端测试

1. `page-init`：
   - 返回 `pageContext`。
   - 返回 `stock`。
   - 返回 `quote`。
   - 返回 `chartDefaults.defaultAdjustment == "forward"`。
   - 返回 `chartDefaults.sourceAdjustment == "qfq"`。
2. `kline`：
   - `period=day` 成功。
   - 非 day 周期失败。
   - `adjustment=forward` 成功。
   - 非 forward 失败。
   - bars 中不含 MA15/MA120。
   - bars 中含 `ma5/ma10/ma20/ma30/ma60/ma90/ma250`。
3. 旧 quote：
   - 本轮不新增依赖旧 quote 的测试。

### 7.2 前端测试

1. 股票详情页能调用真实 API client。
2. loading 不展示 mock 行情。
3. error 显示错误态。
4. ready 显示真实日 K 与盘口摘要。
5. 未接真实模块仍保持 mock 或 disabled/toast。
6. MA 选项只来自 API 返回能力，不出现 MA15/MA120。

### 7.3 命令

```bash
cd wealth
npm run typecheck
npm run test
npm run build
```

后端：

```bash
pytest -q tests/web/test_wealth_stock_detail_api.py
```

---

## 8. 实施里程碑

### M1：后端 DTO 与路由骨架

目标：

1. 新增 schema。
2. 新增 API router。
3. 挂载到 wealth market 路由。

验收：

1. 路由存在。
2. 空实现不可上线，必须尽快进入 M2。

### M2：page-init 查询实现

目标：

1. 查询 `security_serving`。
2. 查询最新可用 `equity_factor_pro`。
3. 返回 `pageContext`、`stock`、`quote`、`chartDefaults`。

验收：

1. 真实样本能返回。
2. 日期状态正确。

### M3：kline 查询实现

目标：

1. 查询日 K bars。
2. 映射 qfq 价格。
3. 映射 MA/BOLL/MACD/KDJ。

验收：

1. bars 顺序正确。
2. limit 生效。
3. 不返回源表没有的指标。

### M4：前端接入

目标：

1. 新增 API client。
2. 新增 adapter。
3. 股票详情页使用真实 page-init + kline。
4. 未接模块继续 mock。

验收：

1. 页面打开能看到真实日频数据。
2. loading/error/ready 可测。

### M5：quote legacy 下线计划另开

目标：

1. 不在本轮执行。
2. 单独审计旧引用后再做。

---

## 9. 风险与约束

1. `quote.py` / `quote_query_service.py` 当前仍被使用，不能本轮删除。
2. `stk_factor_pro` 是日频数据，不可表达实时行情。
3. `stk_factor_pro` 不覆盖分钟、周月、资金、板块、用户动作。
4. MA 档位必须尊重源表，不补造。
5. `defaultAdjustment` 必须对外 `forward`，底层 `qfq`。

---

## 10. 实现对账记录

### 10.1 后端实际落点

本轮实际落地文件为：

```text
src/biz/api/wealth/market/stock_detail.py
src/biz/schemas/wealth/market/stock_detail.py
src/biz/queries/wealth/market/stock_detail/
  __init__.py
  stock_detail_query.py
  stock_detail_query_service.py
src/biz/services/wealth/market/stock_detail/
  __init__.py
  stock_detail_field_mapper.py
```

说明：

1. `stock_detail_query.py` 负责最小 SQL 查询，不 `select *`。
2. `stock_detail_query_service.py` 负责参数校验、上下文解析和响应组装。
3. `stock_detail_field_mapper.py` 负责 qfq 字段到 DTO 的映射、数值规整与数据状态构造。
4. 本轮没有修改旧 `src/biz/api/quote.py` 与 `src/biz/queries/quote_query_service.py`。

### 10.2 前端实际落点

本轮实际落地文件为：

```text
wealth/src/features/stock-detail/api/
  stockDetailApiClient.ts
  stockDetailApiTypes.ts
  stockDetailViewModelAdapter.ts
wealth/src/features/stock-detail/model/stockDetailTypes.ts
wealth/src/features/stock-detail/api/stockDetailMockAdapter.ts
wealth/src/features/stock-detail/chart/StockChartWorkspace.tsx
wealth/src/features/stock-detail/layout/StockChartToolbar.tsx
wealth/src/pages/stock-detail/
  StockDetailPage.tsx
  StockDetailPage.test.tsx
  stock-detail-page.css
```

说明：

1. `StockDetailPage` 先请求 `page-init`，再使用 `pageContext.tradeDate` 作为 `kline.endDate` 请求 K 线。
2. API DTO 必须经 `stockDetailViewModelAdapter` 转成页面 ViewModel。
3. loading/error 阶段不展示 mock K 线和 mock 盘口摘要。
4. 未接真实能力的区域仍由独立 mock 或 disabled/toast 承接。

### 10.3 字段口径对账

1. 对外复权口径仍为 `forward`，响应中保留 `sourceAdjustment="qfq"` 说明底层字段。
2. KDJ 的 `j` 明确来自 `kdj_qfq`。
3. MA 只保留 `ma5/ma10/ma20/ma30/ma60/ma90/ma250`，不返回、不展示 `ma15/ma120`。
4. `kline` 返回按日期升序排列的 bars，默认最近 500 根，最大 500 根；显式1～500均合法。

<a id="top-market-indices-bugfix"></a>

## 11. Bugfix（2026-11-05）股票详情页顶部指数行情

**状态** 已修复，用户验收通过，本项关闭。

股票详情页接入个股报价与 K 线时，页面模型保留了首版示例中的 `topMarketTickers`，加载中和加载完成后都把固定数字传给顶部栏。从「我的自选」按默认方式打开股票详情时，同一顶部栏因此由接口行情切成示例行情。

股票详情页和自选页共用主要指数模块的取数逻辑。股票详情页按默认口径请求现有 `GET /api/v1/wealth/market/major-indices`，由接口决定交易日，并将指数名称、点位、涨跌幅和涨跌方向通过现有映射传给 `TopMarketBar`。指数请求独立于个股报价和 K 线。等待响应、接口失败或没有可用数据时，顶部栏保留导航，指数区域留空。个股页面加载失败时，顶部栏仍可独立显示已返回的指数。

本次范围限于股票详情的顶部指数取数和共用逻辑的归属调整。沿用现有 API、鉴权、配置与指数点击行为。路由、历史日期、个股行情、右侧模块和样式均在本次范围之外。实现与验收见[编码门禁补记](./stock-detail-m2-coding-gate-v1.md#top-market-indices-bugfix)。
