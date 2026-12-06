# 财势探查｜每周复盘首期低层设计 v1

2026-12-06 · 最新桌面 Figma 和本机接口新增振幅已由管理员确认。适用范围为本机 DG 桌面版。[首期需求](./weekly-review-benchmark-requirement-v1.md) · [技术实施方案](./weekly-review-implementation-design-v1.md) · [桌面 Figma 确认稿](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2339-154) · [验收用例](./weekly-review-acceptance-cases-v1.md)

## 1. 范围和拟改动位置

首期为本机 DG 桌面版。在财势探查新增「每周复盘」快捷入口和独立子页，第一个模块「主要指数周走势」按现有首页顺序展示 10 张卡片。目标是一次请求确定一个展示周，使用正式 DG 日线画右侧 K 线，使用同日指数周线显示左侧周涨跌。业务读取仅限本机 DG Silver 和现有指数名单配置。Prod 环境的页面与模块 API 均验收为 404。

开工审计使用 CodeGraph `codegraph_explore` 核对本地路由、Web 直达、鉴权装配、SSE 日历和现有主要指数读取链。确认当前 `dev-interface` 的相关后端部位、隔离测试环境和 DuckDB 读取能力可用。正式 DG 有界核对了 11 月 23 日至 12 月 6 日共 14 条 SSE 日历行，其中 10 个开市日；这 10 个日线文件可读。日线批量查询需要按文件核对投影物理类型，再绑定文件名与具体交易日，防止批量读取自动转换掩盖源类型错误。阶段验收在本机读取正式行情并在隔离目录复现到达先后。读数和恢复开销沿用 §5，业务写入和上游请求均为零。

| 层级 | 文件或符号 | 职责 |
| --- | --- | --- |
| 本地启用 | `src/foundation/config/weekly_review.py` 的 `weekly_review_enabled`；`src/app/api/v1/router.py` 的 `_include_local_weekly_review`；`src/app/web/app.py` 的 `wealth_app_subpath` | API 装配和页面直达使用同一个显式本地环境判断。App 注入行情鉴权、Web 错误构造、正式 DG 根和时钟。现有 ETF 动态提供对应模式。 [API 装配](../../../../src/app/api/v1/router.py#L208) · [静态页直达](../../../../src/app/web/app.py#L120) |
| 模块 API 与响应 | `src/biz/api/wealth/market/weekly_review.py` 的 `build_router`；`src/biz/schemas/wealth/market/weekly_review.py` 的 `WeeklyIndexTrendResponse` | 提供 GET 路由、鉴权注入点、DTO 序列化和只读错误映射。 |
| 查询与业务规则 | `src/biz/queries/wealth/market/weekly_review/major_index_trend_query.py` 的 `query_major_index_trend`；`src/biz/services/wealth/market/weekly_review/major_index_trend.py` | 查询编排和组装。业务规则负责展示周选择、逐卡周线匹配、日线极值与方向。 |
| DG 只读访问 | `src/foundation/clients/local_lake/index_weekly_review_reader.py` 的 `IndexWeeklyReviewReader` | 复用 `LakeTradeCalendarReader`，批量投影 10 码名称、指定开市日日线、一个自然周周线，返回供 Biz 使用的原始字段。现有 `IndexDailyLakeReader.latest_daily_quote` 是单码末日查询，这里的批量投影覆盖整周读取。 [现有单码读取](../../../../src/foundation/clients/local_lake/index_daily_reader.py#L98) · [日历读取](../../../../src/foundation/clients/local_lake/reference_data_reader.py#L131) |
| 页面入口与壳 | `wealth/src/features/wealth-exploration/navigation/explorationNavigation.ts`、`wealth/src/app/routes/routerState.ts`、`WealthRouter.tsx`；新增 `wealth/src/pages/wealth-exploration/WeeklyReviewPage.tsx` | 增加平级快捷卡片与精确路由，子页选中「每周复盘」。复用 `WealthExplorationShell` 和 `Panel`，对本页传 `showMarketContext={false}`，使用既有 `buildIndexDetailPath` 跳转。 [现有壳](../../../src/pages/wealth-exploration/layout/WealthExplorationShell.tsx) |
| 前端模块 | `wealth/src/features/wealth-exploration/weekly-review/` 下的 `api/weeklyReviewApi.ts`、`model/useWeeklyIndexTrend.ts`、`ui/WeeklyIndexTrendPanel.tsx`、`ui/WeeklyIndexCard.tsx` 和 `ui/WeeklyIndexCandles.tsx` | `wealthFetch` 请求模块接口，组件消费日期和数值，60% 宽度的面板按两行五列展示卡片。`WeeklyIndexCandles` 将价格和交易日映射到绘图区。 |

### 1.1 入口与配置

| 现有配置 | 来源、生效及约束 |
| --- | --- |
| `APP_ENV` | 复用现有 Settings。进程启动时明确设为 `dev` 或 `local` 才挂载模块；使用现有本地 Web 入口运行。Prod、环境缺省及其它环境的直接访问返回 404。 |
| `GOLDENSHARE_LAKE_ROOT` | 复用现有 Settings。启动时解析路径，对正式根 `/Volumes/datasource/data_lake` 做同一路径核对。显式本地环境下，根配置无效属于来源不可读，API 返回 503。隔离验收替换注入的正式根常量，实际路径为临时目录。 |
| `majorIndices` / `CN_A` | 复用 `src/biz/services/wealth/config/definitions/major_indices.cn_a.v1.json`、现有注册键和 `MajorIndicesStrategyPayload`。每请求读取一次 `StrategyConfigService` 的已校验记录，按原顺序取 `indexCodes`。读取服务实例的缓存范围限定在本次请求，下次请求重新获取记录。缺文件、无效配置按本模块 503 处理，配置和版本证据可在本地日志核对。 [现有策略读取与缓存](../../../../src/biz/services/wealth/config/strategy_config_service.py#L34) |
| Vite 构建模式 | 用现有 `development` 配合开发标志，或显式 `local-dg` 构建，启用本地快捷入口和客户端子路由。由构建产物决定，随构建重新生效。常规构建验收入口不可见。 |

## 2. 正式 DG 读取

下面路径均相对正式 Lake 根。已在 2026-12-04 文件和对应周线、日历文件上核对以下物理类型，并有界读回了 10 个代码的中文名称。

| 正式文件 | 投影及读取范围 |
| --- | --- |
| `silver/calendar/trade_calendar/full/part-000.parquet` | `exchange VARCHAR`、`trade_date DATE`、`is_open BOOLEAN`、`pretrade_date DATE`，仅用 `SSE`。调用 `range_rows` 读取当前周完整的 7 个自然日。回看时用 `recent_open_rows(bound=当前周周一, include_bound=False, limit=1)` 找上一开市日，再读其自然周 7 日。逐周核对日历覆盖后才解释休市。 |
| `silver/index_basic/full/part-000.parquet` | `ts_code`、`name`，仅取已配置代码。单只名称缺失时在后端以该代码作为最终显示名。 |
| `silver/index_daily/trade_date=YYYY-MM-DD/part-000.parquet` | `ts_code VARCHAR`、`trade_date DATE`、`open/high/low/close/pre_close DOUBLE`，仅取候选首日及最终展示周已发生的开市日、名单内代码。用明确的日期到文件路径绑定校验文件内 `trade_date`。同一 `(ts_code, trade_date)` 的日线唯一。振幅分母只使用最终展示周首个开市日的 `pre_close`。 |
| `silver/index_weekly/full/part-000.parquet` | `ts_code VARCHAR`、`period_start_date/trade_date DATE`、`close/change_amount DECIMAL(18,4)`、`pct_chg DECIMAL(12,4)`。按名单及 `period_start_date` 所在展示自然周筛选，`trade_date` 是实际截至日。涨跌幅已经是百分数。 |

日线按本次交易日列表构造精确文件路径，从同一次结果得到合法交易日的全部目标代码；首日读取结果在切入新周时直接复用。日线 OHLC 四个数值有限且满足 `low ≤ open/close ≤ high` 时可用于切周和绘图。单码行缺失或 OHLC 无法组成有效蜡烛时，该日位置留空。目录可读但目标日尚无正式日线文件视为日线未发布。正式根不可用、日历缺日期、已存在的目标文件不可读、物理投影类型错误、日期与分区不符或主键冲突走错误状态。周线文件可读但某码无目标周期的记录、实际截至日不同或必要字段为空，属于该卡的周线待更新。以同一自然周范围过滤 `period_start_date`，短周的周期起点可以是周二或更晚。

## 3. 后端行为与接口契约

### 3.1 每次请求选择一次展示周

1. 读取一次带时区的服务端时间并转换到 `Asia/Shanghai`。以本地日期定位自然周周一和周日，从该周 SSE 日历确定首个实际开市日。
2. 有首个开市日且当前时间已达到该日 `20:00:00` 时，只探测这一天。名单内任一指数有有效正式日线，选当前自然周。即使周线或后续交易日的日线先有行，切换仍以首日有效日线的到达为准。
3. 首日 20:00 前、首日的有效日线尚未到达、或本自然周整周休市，选当前周周一之前最近开市日所在的自然周。上一开市日查不到且来源可读时，返回空态契约。已选上一周但全部日线暂缺时仍使用该周日期并显示空态。回看条件成立时，仍使用和正常周相同的标题、日期范围与卡片布局。
4. 在唯一选中的自然周内批量读取日线，开市日超过请求本地日期时只作为图上的日期位置。当前周一旦满足切换条件，后续开市日有正式日线即可在打开、刷新或重试时显示。20:00 的比较只针对首个开市日。日线按日期升序，各卡的线均属于响应日期范围。

### 3.2 逐卡选择左侧数值

| `weekQuoteStatus` | 判定 | `tradeDate` / `point` | 周涨跌与方向 |
| --- | --- | --- | --- |
| `READY` | 本卡有有效日线，且同代码、同展示周的周线实际截至日等于本卡最新日线日期，周线 `close`、`change_amount`、`pct_chg` 均为有限数值 | 最新日线的日期 / 周线 `close` | 直读周线 `change_amount` 和 `pct_chg`。`weekDirection` 按涨跌额正、负、零返回 `UP / DOWN / FLAT`。 |
| `PENDING` | 本卡有有效日线，所需周线缺行、日期不一致或数值不齐 | 最新日线的日期 / 该日日线 `close` | 两个周涨跌值均为 null，`weekDirection=UNKNOWN`。右图照常画已到日线，左侧显示「周涨跌待更新」。 |
| `NO_DAILY` | 本卡无有效日线 | 两者均为 null | 两个周涨跌值均为 null，`weekDirection=UNKNOWN`。空 K 线数组、空极值，卡片显示「暂无日线」。 |

不同指数按各自的实际截至日匹配。同一次请求内先固定右侧日线集合，再读取周线成品。现有日线和周线各自发布，周线比本次所读日线较旧或较新都表达为 `PENDING`，下一次请求重新读两份事实。整页是否切周只看首日正式日线，周线迟到不影响这个判断。

振幅在 Biz 以同一批日线极值和展示周首日昨收计算，周线补齐前后使用同一分母。已核对 11 月 23 日、11 月 30 日两个展示周各十个指数的首日 `pre_close`，分别与 11 月 20 日、11 月 27 日最后收盘一致，物理类型为 DOUBLE。首日记录缺失、昨收为空或无有效分母时，只将振幅置空，后续日线和周涨跌仍按原规则展示。新增投影随现有日线查询完成；每次请求、失败后重试都沿用现有文件上限及 5 秒预算，接口调用次数不变。

### 3.3 API 和字段

`GET /api/v1/wealth/market/weekly-review/major-index-trend`。首期无业务参数，浏览器的时间、日期和代码参数均不参与选周。行情访问沿用 `require_quote_access`。成功与模块错误响应均使用 `Cache-Control: no-store`，失败返回现有 Web 错误结构 `{code, message, request_id}`。来源异常为 503，使用 [异常码注册表](../../system/exception-code-registry.md#weekly-review-local-api)；鉴权失败沿用现行 401，非本地部署路由按 404 验收。

| 字段 | 类型、单位及约束 |
| --- | --- |
| `weekStartDate`、`weekEndDate` | `YYYY-MM-DD` 日期或 null，成对存在，分别是展示周周一和周日。 |
| `tradingDates` | ISO 日期数组，展示周全体开市日升序，包括同周尚未到达数据的开市日。无可确定的展示周时为空。 |
| `rows` | 10 个指数，按策略顺序。`tsCode`、`name` 为非空字符串。有效配置下的全模块空态仍有 10 个 `NO_DAILY` 行。 |
| `rows[].tradeDate`、`point`、`weekChange`、`weekChangePct`、`weekQuoteStatus`、`weekDirection` | 日期或 null，点位和涨跌额以点为单位，涨跌幅以百分数为单位，值和方向依 §3.2。数值使用 JSON number，业务零值保留。 |
| `rows[].dailyBars` | 日线按 `tradeDate` 升序。每根含 `tradeDate`、`open`、`high`、`low`、`close` 和 `direction`，四价为有限 JSON number。`direction` 按收盘与开盘之差取 `UP / DOWN / FLAT`。 |
| `rows[].weekHigh`、`weekLow` | `dailyBars` 中最高价的最大值和最低价的最小值，单位为点。日线数组为空时两者均为 null。 |
| `rows[].weekAmplitudePct` | 有限 JSON number 或 null，单位为百分数。按 `(weekHigh − weekLow) ÷ 上周收盘 × 100`，保留原始精度与零值。无有效日线或上周收盘不可用时为 null。 |

`weekDirection` 和日线 `direction` 分别驱动周涨跌颜色与蜡烛颜色，显示层只消费结构化方向。示例节选一张 `PENDING` 卡片，完整响应维持 10 行。下面使用独立测试用例中便于手算的 A 指数数值。

```json
{
  "weekStartDate": "2026-11-30",
  "weekEndDate": "2026-12-06",
  "tradingDates": ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"],
  "rows": [{
    "tsCode": "000001.SH", "name": "上证指数", "tradeDate": "2026-11-30",
    "point": 110, "weekChange": null, "weekChangePct": null,
    "weekQuoteStatus": "PENDING", "weekDirection": "UNKNOWN",
    "weekHigh": 115, "weekLow": 95, "weekAmplitudePct": 20,
    "dailyBars": [{"tradeDate": "2026-11-30", "open": 100, "high": 115, "low": 95, "close": 110, "direction": "UP"}]
  }]
}
```

## 4. 桌面渲染与坐标实现

| Figma 画板 | 浏览器要对齐的内容 |
| --- | --- |
| [入口](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2339-161) · [完整交易周](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2339-247) | 快捷区平级入口、进入后选中、面包屑返回。卡高 114 px，点位与两行周涨跌并列，左下三行统计，右下画 K 线。点击卡片沿用指数详情跳转。 |
| [沿用上一交易周](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2339-592) | 使用正常周的标题、日期和行情卡片。 |
| [首根日线已到](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2339-938) · [同日周线已到](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2339-1128) | 同日周线待更新时显示日线收盘及待更新文案。更新后左侧点位、涨跌额、涨幅一起随周线填入。同一日线集的图形不因左侧更新而变化。 |
| [界面反馈](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2339-1350) | 初次骨架、可读空结果、不可读及可重试。 |

`useWeeklyIndexTrend` 在进页或重试时用 `wealthFetch` 取一次模块响应。取消前一次请求后才开始重试，卸载取消，用本次请求身份防止旧响应覆盖新响应。进入显示骨架，有日线时渲染 10 卡，全体无日线显示模块空态，有明确日期时保留日期。读取失败或客户端超时显示「主要指数周走势暂不可读取」和「重试」。客户端 5 秒计时覆盖请求到 JSON 解析完成。共享行情认证依现行行为处理；其授权刷新导致的重放在性能记录中单列。

按最新评审，`weekly-index-trend.css` 将整个面板（标题、日期、十卡）设为页面内容区的 60%，保持两行五列。1600 px 桌面内容区宽 1564 px，面板宽 938.40 px，卡宽 `(938.40 − 2 × 18 − 4 × 12) ÷ 5 = 170.88 px`。顶部名称和代码沿用，点位与周涨幅、涨跌点数分左右；上区与下区间距 6 px。下区最高、最低、振幅各一行，与右下小图垂直居中。

按照画板，绘图区为 34 × 40 px，卡内右距 10 px，左边为 `170.88 − 10 − 34 = 126.88 px`，Y 边界为 62 px 和 102 px；统计与图形中心均为 82 px。K 线无可见坐标刻度，实体宽取绘图区的 13%（即 4.42 px）。公式如下。

- `y(price) = top + height × (weekHigh − price) / (weekHigh − weekLow)`。影线取 `y(high)` 至 `y(low)`，实体取 `y(max(open, close))` 至 `y(min(open, close))`。两端直接使用小数坐标，实体高度只来自开收差。开收相等时用水平线表示，其中心落在开收价。该卡最高与最低相等时，价格坐标取绘图区中点。
- 若 `tradingDates` 的日期下标为 `i`（从 0 开始）、总数为 `n`，对应蜡烛中心为 `left + width × (i + 0.5) / n`。各卡共用交易日顺序。某个开市日没有日线时该位置留空，休市日没有位置。无日线卡片使用「暂无日线」。
- 图形由卡片内定位的细线和实体组成，样式高度接受亚像素值。显示层直接格式化周涨跌、最高、最低、振幅。详细手算与浏览器比对在 [K 线比例用例](./weekly-review-acceptance-cases-v1.md#k-line-geometry)。

## 5. 读取预算、重试与阶段

- 每请求最多读取当周首日探测加一个展示周，故日线最多 `1 + 7 = 8` 个文件，首日命中时复用。成功响应最多 `10 × 7 = 70` 根日线和 10 条周线对应值。一份周线文件、一份名称文件，各至多选一次；日历读取同一文件，按第 2 节最多三次语句、最多 `7 + 1 + 7 = 15` 条日历返回行。以上是逻辑查询范围，Parquet 实际扫描量及文件打开次数单独记录。
- 使用财势探查已有 5 秒客户端预算。后端从模块请求处理起，日历、名称、日线、周线读取共用该请求剩余时间，沿用现有本地 DuckDB 读取超时与连接关闭方式。客户端超时或离开即中止本次界面更新。每次首次读取、一次人工重试、最终真实页面验收分别记录路由总耗时、查询阶段、文件和响应大小。一次失败后再读为至多两次有界读取，最终验收另计一次。5 秒是目标预算，验收实测值单独记录。 [现有前端预算](../../../src/pages/wealth-exploration/layout/useWealthExplorationShell.ts#L18) · [DG 连接的超时方式](../../../../src/foundation/clients/local_lake/index_daily_reader.py#L157)
- 来源错误日志随既有 `request_id` 记录失败阶段、展示周（如已确定）及耗时。读取没有业务写入和续跑状态。复验失败时撤回本模块入口和装配，恢复上一版桌面构建及本机 Web，复用原 DG 数据。验收分为 LLD 与用例评审、隔离回归、真实 DG API 对账、桌面展示确认。

## 6. 编码门禁矩阵

命令、夹具边界和通过标准见[验收用例 §5](./weekly-review-acceptance-cases-v1.md#commands-and-gates)。本机后端和桌面验收分节记录。

| [通用清单](../../system/module-delivery-checklist-v1.md) | 适用性、落实点和验证 |
| --- | --- |
| 2.1 交付事实链 | 适用。首期需求、实施方案和已确认桌面 Figma 均可追溯。LLD 及用例评审后进入编码。 |
| 2.2 后端事实归一 | 适用。§3 后端给出展示周、日线集合、周涨跌、方向、极值和振幅。用例 D1、W1–W5 和 R1。 |
| 2.3 模块状态机 | 适用。§3.2 逐卡状态、§4 模块骨架／空／错／重试和 5 秒处理。用例 W1–W4、E1–E3。 |
| 2.4 显示语义绑定 | 适用。§3.3 `weekDirection`、`dailyBars[].direction` 分别控制颜色，零值保留。用例 W3、K1、R2。 |
| 2.5 测试覆盖行为过程 | 适用。切周前后、日线先到、周线补齐和错误重试均按顺序触发请求。用例 D1–D5、W1、E2、R2。 |
| 2.6 文档与实现同步 | 适用。§3 示例、状态与两份原方案及 Figma 一起审查，实际字段与用例逐项核对。用例 R1、R2。 |
| 2.7 模块级渐进替换 | 适用。周复盘模块接本地 DG 真源，范围由显式环境和本地构建入口限定；上线前后本机模式的来源、相邻入口行为和必要时回退路径按 §1、§5 核对。用例 E4、R2。 |
| 2.8 契约与消费者对齐 | 适用。§3.3 核对字段、类型、null 和方向枚举。用例 W1–W4、R1、R2。 |
| 2.9 图表坐标与文案 | 适用。§4 用每卡实际最高最低设轴，共用开市日位置。用例 K1–K4。 |
| 2.10 统计与传输边界 | 适用。§2 精确文件、日期、列和代码投影，§5 记录范围与耗时；同响应一批日线含最多 70 根。用例 R1、P1。 |
| 2.11 配置生效 | 适用。读取现有 `majorIndices/CN_A` 注册键及本机 Settings，按 §1.1 的作用域和生效时间复核。用例 E1、E4、R1。 |
| 2.12 通用清单映射 | 适用。本表和下表逐条给出落实点与测试，已随本 LLD 确认。 |
| 2.13 例外白名单与语义断言 | 适用。见下方说明。价格坐标与无最小实体高度用 K1–K4 断言。 |
| 2.14 显式图表参数优先 | 适用。`weekHigh/weekLow` 输入直接确定 Y 轴端点，`tradingDates` 决定日期位置。用例 K1、K3、K4。 |
| 2.15 并列图对齐和标签避让 | 适用。每张卡只画自己指数，Y 轴按自己的价格区间。各卡绘图区和日期位置对齐，右侧保留刻度宽度。用例 K3、R2。 |
| 2.16 卡片文案可读性 | 适用。确认稿的顶部名称代码、左侧数值及右侧刻度按既定列宽和数字字体展示，按最长样本验收。用例 R2。 |
| 2.17 真实 API 和真实展示 | 适用。以 R1、R2 和 §5 的对应命令及浏览器步骤对账真实 DG。 |
| 2.18 跨模块原则 | 适用。见下一表。 |

**模块例外白名单。** 当前为空。并列卡片各自展示独立指数点位范围，本模块符合按各自数据定义 Y 域、按共同交易日对齐 X 轴的适用条件。累计值图表的零轴约束在本模块无对应图形。

| 2.18 原则 | 落实点和用例 |
| --- | --- |
| 1. 单一事实源 | 正式 DG 数据、Biz 输出契约。§2–3，R1、R2。 |
| 2. 契约先行 | §3.3 先评审字段、null 与示例。W1–W4、R1。 |
| 3. 配置一致 | §1.1 的现有注册键、环境和启动生效。E1、E4、R1。 |
| 4. 默认行为明确 | §3.1 默认展示周、§3.2 逐卡待更新、§4 页面空与错。D1–D5、W1–W4、E1–E3。 |
| 5. 排序筛选可复现 | §2–3 以名单顺序、开市日升序、同周同日匹配。D1–D5、W2、K3。 |
| 6. 性能预算 | §5 读取上限、请求时间与重试，P1 真实测量。 |
| 7. 可观测与异常统一 | §3.3、§5 的 HTTP 状态、注册异常码及请求标识。E1–E4。 |
| 8. 以实际展示验收 | §4 对齐 Figma，R1 核对接口字段、R2 核对浏览器真实响应和图形。 |

## 7. 本机后端验收记录（2026-12-06）

本机后端实现和验收结果已由管理员确认。真实读取使用正式 DG 文件。本地回放把 2026-11-23 至 12-06 的 SSE 日历及两周所需行情按日期和十码投影到 `/private/tmp` 隔离目录，通过本地真实 API 路由控制时钟和文件到达顺序。回放只改变隔离目录中的到达状态。

| 确认项 | 本次实际证据 |
| --- | --- |
| 切周 D1–D5 | 11 月 30 日 `19:59:59` 已有真实上证首日日线，接口仍显示 `11-23` 至 `11-29` 的 50 根日线。`20:00:00` 在首日文件未到的情况下返回完全相同的旧周响应。只有上证首日日线到达后整页切为 `11-30` 至 `12-06`，上证返回 `3674.4922`、一根日线、`PENDING`，其余九码 `NO_DAILY`。周一休市、整周休市、后续开市日提前已到和无效首日的分支由隔离回归验证。 [选周与批量读取](../../../../src/biz/queries/wealth/market/weekly_review/major_index_trend_query.py#L30) |
| 周线晚到 W1–W4 | 周五日线齐备但本周周线尚未放入时，10 码均为 `PENDING`。放入正式同日周线后 10 码为 `READY`；50 根日线和十组最高最低值逐项不变。上证收盘 `3618.6890`，周涨跌从两项 null 变成 `+12.2022` 点和 `+0.34%`。错周、错截至日、缺值、零值及逐卡状态由隔离回归覆盖。 [逐卡同日匹配](../../../../src/biz/services/wealth/market/weekly_review/major_index_trend.py#L35) |
| 正式 DG 对账 R1 | 12 月 6 日 16:19:21（北京时间），本机 Web App 按实际时钟返回 HTTP 200，展示 `11-30` 至 `12-06`，10 卡、50 根日线。固定同一展示周直接读取正式根并逐字段对账，十条周线与五个交易日的 50 条日线均一致。上证原始图轴范围为 `3592.5087` 至 `3685.6220`。 [GET 路由](../../../../src/biz/api/wealth/market/weekly_review.py#L20) |
| 验收预算 P1 | 本机 Web App 进程内请求从发起到收到完整响应为 `389.25 ms`。同环境的正式根固定时钟读回含响应解析为 `43.02 ms`、响应 `8078` 字节。选取 5 个日线文件，另取名称、周线和日历各一个。日线对所选文件先投影字段类型元数据，再发价格查询。隔离回放缺日历时 `10.18 ms` 返回 503，恢复后重试 `40.29 ms` 返回相同完整结果。本次时间为本机样本，最终浏览器耗时随前端验收记录。 |
| 环境、失败和 K 线数据输入 | 隔离回归验证非本地 API 和页面直达返回 404、鉴权失败返回 401、源破坏返回 503、缺日线仍可正常返回。后端原始四价、极值和缺日线的交易日位置通过对账和精度用例。桌面卡片、K 线实体和影线的坐标验收留到前端阶段。 |

`tests/web/test_wealth_weekly_review_api.py` 与相邻 ETF、两融 API 及后端依赖护栏合计通过 84 项。两条依赖弃用提示来自现有 FastAPI 测试客户端及两融回归。后端装配继续遵守 App → Biz / Foundation、Biz → Foundation 的方向。 [回归用例](../../../../tests/web/test_wealth_weekly_review_api.py)

## 8. 本机 DG 桌面验收记录（2026-12-06）

北京时间 16:49 在 1600 × 620 px 的 Chromium 窗口验收。CodeGraph `codegraph_explore` 核对了财势探查外壳、快捷入口、客户端路由、指数详情跳转、共享行情请求和相邻 ETF 页面。本次只交付该子页、入口和前端组件。浏览器使用隔离会话，由正式 Web 路由直接读取 DG。切周和周线到达顺序使用同一接口、从正式 DG 按两周与十码选取的行情及隔离时钟回放。K1–K4 另外使用用例中的独立四价样本走同一路由。

| 验收项 | 浏览器实测 |
| --- | --- |
| 切周 D1–D3、R2 | 11 月 30 日 19:59:59 首根已存在，20:00:00 首根尚缺，两次均显示 11 月 23 日至 29 日和 50 根。20:00:00 仅上证指数首根可用时，日期切到 11 月 30 日至 12 月 6 日，显示 3674.49 和一根 K 线，其余九卡显示「暂无日线」。旧周界面直接显示日期及行情。D4、D5 继续由真实路由的隔离回归覆盖。 |
| 周线晚到 W1–W4 | 回放周五日线齐备时，10 卡显示「周涨跌待更新」。同日周线补齐后 10 卡切换到周线数据，上证指数显示 3618.69、+12.20 点、+0.34%。前后逐项比对 50 根 K 线的元素坐标、数量及全部刻度，完全一致。周线点位与日线点位人为设不同的来源判别、方向独立、可读空结果由组件和后端回归覆盖。 |
| K1–K4、R2 | 正式完整周逐根量测 50 根的开、高、低、收端点，核对交易日中心和十组最高最低刻度。坐标与原始四价的线性投影相比最大差为 0.0311 CSS px，在浏览器分别计算顶边和高度产生的两个 1/64 CSS px 单位内。独立样本的 10 点实体为 21.00 px，0.20 点实体为 0.40625 px（理论 0.42 px）。同日中心均为 188 px，缺失交易日留空，三个开市日的短周实测第一、第三个中心为 157.328125、218.65625 px。全平单根居中于 78.50 px，两端标签都舍入成 100.00 的原始精度样本仍绘出 Y=68.00 至 89.00 px 的实体。 |
| 入口、环境 E4、R2 | 从财势探查快捷入口进页，每次打开或重试只发一次模块 GET。核对两融和 ETF 相邻入口、品牌及一级导航、面包屑返回、指数卡进入详情和两行五列。常规构建无快捷入口，隔离 Prod 与环境缺省 Web 的页面和 API 直达均为 404，鉴权 401 由本地后端回归覆盖。 |
| 状态与预算 E1–E3、P1 | 正式读取使用 5 个交易日的日线分区和各一份日历、名称、周线文件，对账 10 条周线和 50 根日线。正式首进从点击到浏览器读完整响应为 119 ms、8078 字节，编号 `12faed9f-210c-4eee-bece-72b0ed0ac98a`。隔离日线文件损坏后，浏览器 33 ms 收到 503 响应头，声明长度 151 字节，显示错误及重试。后端在日线读取阶段记录 15.4 ms。重新读取正式数据后一次点击重试为 71 ms、8078 字节。5 秒超时、旧响应和离开取消由组件回归覆盖。 |

Wealth 类型检查、194 个测试文件共 1785 项、常规与本机 DG 构建通过。另重跑周复盘后端 25 项。构建报告了现有大包体积提示。截图覆盖正式完整周、20:00 首根未到、仅上证首根已到、五根齐备且周线待更新。 [浏览器接入回归](../../../src/pages/wealth-exploration/WeeklyReviewPage.test.tsx) · [K 线坐标回归](../../../src/features/wealth-exploration/weekly-review/ui/WeeklyIndexCandles.test.tsx)

### 紧凑版桌面预览

上一轮紧凑预览中，Chromium 用隔离会话直读正式 DG 接口，1600 px 与 1840 px 视口下的卡片宽分别为 296 px 和 344 px，绘图区均为 46 px。连续实体实测间隔 3.1875 至 3.203125 CSS px，两种视口各核对 50 根 K 线的四价端点、交易日中心和十组高低刻度。坐标最大偏差 0.0311 CSS px。每次进页发出一次模块请求。类型检查、1785 项前端测试、常规和本机 DG 构建通过。后续评审将改动落在面板及卡片排版，见下节。

### 半页桌面预览

Chromium 用隔离会话直读正式 DG 接口。1600 px 下页面内容区宽 1564 px，面板实测 782 px。1840 px 下页面内容区宽 1804 px，面板实测 902 px。两种宽度均为两列五行，卡内两列间隔 12 px、两侧边距相等。两种宽度各核对 50 根 K 线的四价端点、交易日中心、十组最高最低刻度及连续实体间距，最大坐标偏差为 0.0311 CSS px。进页各发一次模块请求。类型检查、194 个前端测试文件共 1785 项、常规和本机 DG 构建通过。

### 半页两行五列预览

Chromium 在 1600 px 与 1840 px 两种桌面宽度直读正式 DG。面板仍分别宽 782 px 和 902 px，十卡恢复两行五列。两种宽度下逐卡核对点位、上方代码和上下刻度完整显示，点位所在列距小图 8 px。每次都用正式响应逐根核对 50 根 K 线的四价端点和交易日位置，坐标最大偏差为 0.0311 CSS px。进页各发一次模块请求。

类型检查和两种构建通过。两轮全量前端测试各通过 1784 项，各有一项现有测试出现等待请求的时序问题，分别涉及市场总览涨跌分布和板块分析量价页面。将这两个测试文件连同周复盘、财势探查入口及路由测试串行复验，6 个文件共 84 项通过。

### 60% 宽度桌面预览

本机 Chromium 从正式 DG 接口读取完整周。1600 px 与 1840 px 桌面的面板实测分别为 938.39 px 和 1082.39 px，对应 60% 内容宽度。两种视口均核对十张卡的周涨跌同一行，最宽一组实测占 74.44 px，在 88 px 报价列内。刻度为 10 px，绘图区高 51 px，各以正式响应核对 50 根 K 线的四价和交易日位置，最大坐标偏差为 0.0292 CSS px。类型检查、194 个前端测试文件共 1785 项、常规和本机 DG 构建通过。

### 最高、最低与振幅预览

按本轮评审，将最高、最低并排放在点数与涨跌幅下方，下一行显示振幅。右侧仅画 K 线，与左侧报价整体垂直居中，名称和代码沿用顶部一行。维持 60% 面板宽度、两行五列。最高、最低使用接口原有的 `weekHigh/weekLow`，K 线仍使用原始四价投影。振幅沿用指数详情口径，分母取展示周首个交易日日线的昨收，即上一交易周最后收盘。缺首日昨收时振幅显示占位。正常、周线补齐及周线晚到都按同一分母。

这次隔离视觉预览按展示周首日和十码只读投影 `pre_close`，当时以临时数据展示振幅。已对账 2026-11-30 的十条指数日线 `pre_close` 与同周十条指数周线 `pre_close`，上证指数振幅预览为 2.58%。1600 px 和 1840 px 桌面中，十张卡的最高最低均在同一行，左右内容垂直中心对齐。逐根核对 50 根 K 线的四价和交易日位置，最大坐标偏差 0.0292 CSS px。预览的类型检查和本机 DG 构建通过。 [指数详情振幅公式](../../../../src/biz/services/wealth/market/index_detail/index_detail_field_mapper.py#L37)

### 最新确认稿与振幅正式接入

用 CodeGraph `codegraph_explore` 与文件引用检索核对本机路由、查询、振幅计算、DG 文件读取、响应类型、桌面卡片及测试。现有周复盘接口新增 `weekAmplitudePct`，由 Biz 复用指数详情振幅公式，Wealth 直接格式化显示。页面与接口的本机环境装配沿用原规则。

| 核对项 | 实测 |
| --- | --- |
| 真实 DG 完整周 | 展示 2026-11-30 至 12-06。按两个展示周、固定十码，只读对账首日昨收与上周最后交易日收盘。正式完整周的十个振幅都用各自上周收盘与本周极值独立复算。上证指数最高 3685.6220、最低 3592.5087、上周收盘 3606.4868，接口返回 2.581828387670793%，显示 2.58%。 |
| 到达时序回放 | 用两个展示周的正式文件有界投影到临时目录，固定北京时间回放。19:59:59 首根已到和 20:00 首根未到都保留旧周。只有上证首根已到时整页切周，该卡待更新同时显示振幅 2.27%。周五 50 根日线齐备后，补周线前后的振幅、极值、四价和几何位置逐项一致，上证均显示 2.58%。 |
| 桌面与请求数 | 1600 px 和 1840 px 分别实测面板宽 938.39 px 和 1082.39 px，均为内容宽度的 60%。十张卡每张高 114 px，上下区间隔 6 px，右下 34 × 40 px 小图和左下三行垂直居中。正式每次进页一次模块 GET。逐根核对 50 根 K 线的四价及交易日中心，实际坐标最大偏差 0.0279 CSS px。指数卡可跳转详情。 |
| 成本与环境 | 1600 px 评审的正式首进含点击和解析 333 ms，响应 8451 字节，请求号 `d86d4f9b-4b5b-4733-acd2-12c24c0d1ffc`。正式完整周仍读五个日线分区及各一份日历、名称、周线。隔离 Prod 配置下页面和模块接口均返回 404。浏览器验收使用本机会话隔离。 |

Wealth 类型检查、195 个文件共 1794 项测试、常规和本机 DG 两种构建通过。周复盘、相邻 ETF 与两融接口及依赖护栏合计 74 项通过。
