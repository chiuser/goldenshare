# 市场总览板块两融榜 LLD v1

**2026-12-12，首版口径及本轮交互评审意见已对齐，复审见 §9。** 给本地财势乾坤首页增加同一交易日的行业融资买入额、行业融券卖出量、概念融资买入额、概念融券卖出量四张前 10 榜。 [技术方案](./sector-margin-implementation-design-v1.md) · [交互基准](./sector-margin-benchmark-requirement-v1.md) · [产品方案](./sector-margin-product-plan-v1.md)

## 1. 实现位置和边界

| 位置 | 拟实现内容 |
| --- | --- |
| `src/app/api/v1/router.py`、`src/app/exceptions/web.py` | 在现有本地两融装配中追加板块榜路由。沿用 `APP_ENV=dev/local`、`GOLDENSHARE_LAKE_ROOT` 只接受正式根和 `require_quote_access`。将本模块 GET 加入错误响应的 `no-store` 清单。 |
| `src/biz/api/wealth/market/sector_margin/router.py`、`src/biz/schemas/wealth/market/sector_margin/dto.py` | 新 `build_router`／`get_sector_margin` 走实际 App 装配。由路由提供北京时间和请求 ID，由 DTO 明确验证类型、日期、状态与四榜。 |
| `src/foundation/clients/local_lake/sector_margin_reader.py` | 设 `SectorMarginLakeReader` 处理两份东财文件路径和按日目录发现，复用 `MarketMarginLakeReader` 的既有交易日历、股票参考文件读取、正式路径检查与限时 DuckDB 查询能力。业务就绪条件和排名归 Biz。 |
| `src/biz/queries/wealth/market/sector_margin/` | `sector_margin_query.py` 的 `query_sector_margin` 选日并汇总响应。`sector_margin_sql.py` 对候选日读表、检查、汇总并截断四榜。`sector_margin_concepts.py` 随模块版本化存 377 个 BK，模块查询入口核对名单摘要，名单失效只影响本模块。 |
| `wealth/src/features/market-overview/sector-margin/` 与首页装配 | `api/sectorMarginApi.ts` 用 `wealthFetch`，`model/useSectorMargin.ts` 管一次请求、取消、错误及重试，`model/sectorMarginFormat.ts` 管展示单位，`ui/SectorMarginPanel.tsx` 展示日期、分类切换、两榜和股票链接。首页 `MarketOverviewPage.tsx` 在本地两融的 `.row-two` 装配，普通点击使用现有 `openStockDetail(tsCode)`。 |

由 CodeGraph 核对首页装配、`useMarketMargin`、现有两融路由、查询与本地 Lake 读取位置。旧接口和历史两融页继续走原入口。新增链路读取正式 DG 文件，不提交作业或写 Lake、Prod、Dagster 运行事件。概念行业标签发布与日榜可独立推进。 [首页装配](../../../src/pages/market-overview/MarketOverviewPage.tsx#L1061) · [现有本地路由装配](../../../../src/app/api/v1/router.py#L242) · [本地 Lake 两融读取器](../../../../src/foundation/clients/local_lake/market_margin_reader.py)

`wealth/src/features/market-overview/api/moduleSources.ts` 仅新增 `sectorMargin` 模块键，该键可为 `real` 或 `disabled`，交付后配置值为 `real`。只有该键为 `real` 且 `isMarketMarginEnabled()` 为真才挂载此卡并请求真实 API。常规构建的生效状态为 `disabled`，`local-dg` 构建及本地开发模式的生效状态为 `real`。模块级回退将该键设为 `disabled` 后按既有流程重建页面，完整回退同时撤下新增路由和异常头登记。没有新的运营配置或用户开关。测试和构建验收记录生效状态，旧两融和其他模块源不受此键控制。 [现有模块源配置](../../../src/features/market-overview/api/moduleSources.ts) · [既有本地构建开关](../../../src/features/market-margin/model/marketMargin.ts#L23)

## 2. 交易日与读取状态

1. 使用 `Asia/Shanghai` 的当前日期，读取 `silver/calendar/trade_calendar/full/part-000.parquet` 的 `SSE` 开市记录，找今天之前最近的开市日作为目标 `D`。周六、周日和休市日按同一规则处理。即使今天已有部分文件，也以这个目标为准。
2. 先检查 `D` 的三条正式路径，三份都存在才打开。需要回退时，在三个数据集目录各枚举一次分区名，与交易日历取交集。仅检查早于 `D` 的开市日，按日期降序核对各候选日的三份明确路径。正式根和参考文件正常时，尚无数据集目录或缺少单日文件均表示没有该日期的输入。没有文件或未通过业务有效性检查的候选继续向前找。遇到 I/O、必需列结构或读取超时按错误合同返回。找到第一个可用日 `T` 后结束选日，四榜全用 `T`。每次请求只尝试一次同一日期。
3. 首页请求在四榜完成后直接返回。上一日变化在研发核算和验收中单算。以 `T` 和紧邻的上一开市日 `P` 各自的成员和明细算合计，再按同一 BK 相减。`P` 缺数据或该板块无可比值时留空。即使板块在 `P` 未上榜，仍可按它的合计比较。

| 正式目录（相对于 `/Volumes/datasource/data_lake`） | 字段和就绪判断 |
| --- | --- |
| `raw/tushare/margin_detail/trade_date=<日>/part-000.parquet` | `trade_date` 为 `YYYYMMDD`，需与分区同日。`ts_code` 非空且唯一。读取 `rzmre`、`rqmcl` 和可空的股票名称 `name`。依赖上游正式发布前的全分页、交付行数和应发布市场核对。读端按生命周期核对当天沪市与深市各有可解析的 A 股明细。 |
| `silver/board/dc_index/trade_date=<日>/part-000.parquet` | 读取 `trade_date`（`DATE`）、`ts_code`、`name`、`idx_type`、`level`。核对日期、唯一板块代码及所选板块名称。当天同时有符合行业和概念范围的板块。历史只含概念的日期不作为四榜数据日。 |
| `silver/board/dc_member/trade_date=<日>/part-000.parquet` | 读取 `trade_date`（`DATE`）、`ts_code`、`con_code` 和作为股名备选的 `name`。核对日期、板块和成分原始键非空且唯一、成分板块代码属于当天目录。继续接受上游合同定义的合法空板块。行业和概念各自须有可与沪深 A 股两融明细计算的板块。 |
| `silver/basic/stock_lifecycle/full/part-000.parquet`、`silver/basic/stock_identity_map/part-000.parquet` | 复用现有股票参考文件检查和交易日身份判定。文件不可读或身份结果产生歧义时，按下方状态处理。 |

以 DG 正式发布的三份文件及读端检查作为可用依据。融资融券交易明细的分页、预期市场和行数由上游发布前校验。东方财富板块成分按现有 `member ⊆ index` 规则检查。单板块合法无成分、当天缺少某些已批准概念、正常行业数量变化，都继续计算当天的可用板块。日期错配、原始重复键、成分板块不在同日目录、两融单边缺失、没有两类可计算板块或参算明细缺指标时，候选日整体待齐。分区已发布但源端内部少报一部分、且文件无法识别的缺口由上游负责核对，首页请求不查询 Dagster 事件。128、377 和试算行数用于核对样本和名单。 [明细发布合同](../../../../lake_console/docs/design/dagster-margin-detail-raw-low-level-design-v1.md#3-日更与覆盖判断) · [板块成分子集检查](../../../../lake_console/orchestrator/src/orchestrator/defs/asset_guards/dc_board_relations.py#L82) · [Silver 核心检查](../../../../lake_console/orchestrator/src/orchestrator/defs/checks/dc_board_silver_checks.py#L306)

| 结果 | API | 首页 |
| --- | --- | --- |
| `T = D` | `ready`，日期均为 `D` | 展示 `D` 的四榜。某项齐备但全部为零时该项显示「当日无上榜板块」。 |
| `T < D` | `delayed`，返回目标日 `D` 和实算日 `T` | 四榜统一标 `T`，提示「上一交易日数据待更新」。 |
| 有效日历无可选开市日，或全部候选已查完仍不可用 | `empty`，实算日为空，四榜为空。目标日仅在有效日历无此前开市日时为空 | 「暂无板块两融数据」。 |
| 根目录、文件、日历或查询无法正常读取，或预算结束仍无法得出结论 | 503，按登记的错误码返回并记录原因 | 「板块两融榜加载失败」，可重试。 |

到齐后下一次打开或刷新页面直接从目标日重查。首页请求中断只影响该次读取。重试或应用重启后重新寻找当前最近可用日，无需恢复文件或人工补账。缺文件、缺数据、读取失败记为不同原因。在已完成日期的响应里，显示日期、四榜、名称和各项合计一起返回。没有新增时钟调度或固定回退天数。 [现有两融目标日实现](../../../../src/biz/queries/wealth/market/market_margin/market_margin_query.py#L63)

## 3. 汇总、排序与接口

1. **锁定概念范围。** 以 `eastmoney_dc_concept_classification.cn_a.v1` 的 433 个概念代码减去产品方案列出的 56 个，做一次双向集合核对。检查 377 个唯一代码，按升序每码一行并以 LF 结尾的 UTF-8 SHA-256 为 `1634b39741ef736796b66bbc5e2dd7794cf4d40462bf88fd7ebb6dbbf29c20ad`。当日两榜共用这份清单与当天东财概念的交集。行业筛选表达式为 `idx_type = '行业板块' AND level = '东财二级行业'`。
2. **判定成分及明细的同股身份。** 对股票后缀 `.SH`、`.SZ`，先找 `is_cny_stock` 为真的沪深生命周期记录，按 `list_date ≤ 交易日 < delist_date` 判定。直接命中优先，未命中才按有效期读现有身份映射，接受现行规则中的 `stock_lifecycle/confirmed` 和 `namechange/inferred`。成分规范为 `(交易日, 板块代码, 有效股票代码)` 后去重。明细规范为 `(交易日, 有效股票代码)`，重复或映射歧义的已入选股票会使当天不可比。无法认定为当日沪深 A 股的证券排除，记录计数便于核查。 [现有身份规则](../../../../src/biz/queries/wealth/market/market_margin/market_margin_sql.py#L75)
3. **汇总交易指标。** 对有效成分按日、股票代码关联两融明细，按日及板块代码分别加总。无个股明细的成分无可汇总值，有明细的合法 `0` 参与汇总。参与汇总的值为空、非有限或为负时，该日四榜按数据未齐处理。融资买入额沿用现有元和分精度，融券卖出量按股保留有效数值精度。按正式源字段处理数量的小数，显示单位换算只发生在排序之后。 [现有融资买入额精度](../../../../src/biz/queries/wealth/market/market_margin/market_margin_sql.py#L22) · [正式明细字段合同](../../../../lake_console/docs/design/dagster-margin-detail-raw-low-level-design-v1.md#2-下载单元与字段合同)
4. **分别排序。** 按「行业／概念 × 两个指标」分别筛 `> 0`，以原单位数值降序、BK 代码升序取前 10，从 1 编连续名次。同一股票跨概念分别计入。金额使用现有 `DECIMAL(28,2)` 口径，数量在 SQL 以固定股票代码顺序汇总源 `DOUBLE`，保留可用小数。页面显示精度与浮点传输均在后端排序后应用。
5. **取概念第一名股票。** `sector_margin_sql.py` 用步骤 2、3 去重后且有同日个股明细的概念成分，与合计在同一次查询中聚合。融资按个股 `rzmre` 的分精度结果降序，融券按个股 `rqmcl` 的源股数降序；各自筛正值，并列按有效股票代码升序。先确定股票，再取其去掉首尾空白后的当日明细 `name`。明细缺名时取同日该概念成分 `name`；历史代码合并时先用有效代码直接命中的非空名称，余下按原 `con_code` 升序取非空名称。两处均缺时仍保留这一名次，返回 `null`。榜首股名不参与板块排序，名称缺失不阻塞当日出榜。 [成分名称字段](../../../../lake_console/orchestrator/src/orchestrator/defs/run_contracts/asset_column_schemas.py#L987)

### 3.1 请求、DTO 和错误合同

`GET /api/v1/wealth/market/sector-margin` 无业务参数，日期由后端日历确定。响应为模块 JSON 对象，沿用现有本地两融 API 的单对象形式。成功和该 GET 路径的统一错误响应均带 `Cache-Control: no-store`。

| 字段 | 类型 | 含义 |
| --- | --- | --- |
| `status` | `ready`、`delayed` 或 `empty` | 业务状态，日期关系见 §2。 |
| `targetTradeDate`、`dataTradeDate` | `YYYY-MM-DD` 或 `null` | 目标开市日和实算开市日。`ready` 为同日，`delayed` 实算日早于目标日，`empty` 实算日为空。 |
| `industry`、`concept` | 必有对象 | 均包含 `financingBuy`、`securitiesLendingSell` 两个必有数组。各 0 至 10 行，`empty` 时四个数组均为空。 |
| `rank`、`boardCode`、`boardName` | 每行必有 | 连续整数名次、唯一 `BKxxxx.DC`、当日东财名称。 |
| `amountYuan`／`shares` | 每行对应一个有限正数 | `financingBuy` 只有 `amountYuan`（元），`securitiesLendingSell` 只有 `shares`（股），均为 JSON number。 |
| `leadingStockName` | 非空字符串或 `null`，概念行必有 | `concept.financingBuy` 为买入第一股票简称，`concept.securitiesLendingSell` 为卖出第一股票简称。两个行业榜沿用原行字段。 |
| `leadingStockCode` | 有效沪深股票代码，概念行必有 | 取与 `leadingStockName` 同一领先记录的有效 `ts_code`，例如 `688256.SH`。它来自用于个股排序的有效身份。缺名仍返回该代码供核对。 |
| `requestId` | 字符串或 `null` | 复用 Web 请求追踪 ID。 |

下面的 `delayed` 示例只展示每榜一行。首版响应止于实算日四榜，独立核算的日变化不属于 DTO。

```json
{
  "status": "delayed",
  "targetTradeDate": "2026-12-10",
  "dataTradeDate": "2026-12-09",
  "industry": {
    "financingBuy": [{"rank": 1, "boardCode": "BK1036.DC", "boardName": "半导体", "amountYuan": 19378206690}],
    "securitiesLendingSell": [{"rank": 1, "boardCode": "BK0475.DC", "boardName": "银行Ⅱ", "shares": 4138000}]
  },
  "concept": {
    "financingBuy": [{"rank": 1, "boardCode": "BK0891.DC", "boardName": "芯片概念", "leadingStockCode": "688256.SH", "leadingStockName": "寒武纪", "amountYuan": 30554298978}],
    "securitiesLendingSell": [{"rank": 1, "boardCode": "BK0854.DC", "boardName": "华为概念", "leadingStockCode": "000725.SZ", "leadingStockName": "京东方Ａ", "shares": 8528851}]
  },
  "requestId": "example-request-id"
}
```

可识别的读源或超时错误返回 HTTP 503，采用 `{ "code": "WEALTH_SECTOR_MARGIN_SOURCE_UNAVAILABLE", "message": "板块两融榜加载失败", "request_id": "example-request-id" }`。现有 `require_quote_access` 在要求登录且没有认证用户时返回 `401 auth_required`，在允许匿名行情的环境沿用该规则；该分支先于读取。非本地 App 环境的路径未注册，返回 404。其它异常由 Web 通用处理。 [现有鉴权](../../../../src/app/auth/dependencies.py#L128) · [异常注册](../../system/exception-code-registry.md#sector-margin-local-api) · [统一错误响应](../../../../src/app/exceptions/web.py#L21)

### 3.2 页面状态和请求生命周期

`SectorMarginPanel` 复用 `Panel` 和现有数值样式，按交互基准以卡片宽度决定两榜排列。`useSectorMargin` 挂载和重试各发一次 GET，卸载时使用 `AbortController` 取消等待。请求代际和取消状态隔离旧响应，遵循现有 `useMarketMargin` 对 Strict Mode 的一次请求行为。区分加载中、服务端 `ready`／`delayed`／`empty`、请求异常或浏览器超时。展示日期读取 `dataTradeDate`，用户切换分类只换已返回的对应两榜。名次和名称直接渲染后端字段，展示层将元除以 `100000000`、股除以 `10000`。两位小数、极小正值及空榜按交互基准。 [交互基准](./sector-margin-benchmark-requirement-v1.md) · [现有请求与取消方式](../../../src/features/market-margin/model/useMarketMargin.ts)

桌面同排高度由左侧概览的正常布局决定，右侧槽位等高。桌面 Figma 样本的两卡均为 303px，开发时使用左卡的实际高度。右卡标题、日期、分类切换以及两张榜的榜名、表头和单位保留在滚动容器外。各榜使用独立的纵向 `overflow-y: auto` 正文区域，保留响应的 0 至 10 条。固定区域和正文滚动区共同占用右卡可用高度。窄栏纵排时两榜仍分别滚动。 [桌面等高及滚动评审稿](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2384-254) · [现行榜单滚动区](../../../src/pages/market-overview/market-overview-page.css#L2127)

表头的单位和数据行的数值用同一条右对齐线。滚动区和表头使用同一组可用列宽，数值列右边缘距正文滚动视口右边缘至少 `--cs-space-12`，滚动条槽位和 `--cs-space-8` 间隔在正文可读区域之外。宽度不足时让概念名或股名换行，数值列及其右侧留白继续完整保留。滚动到第 10 名时，校验两位小数完整可见。 [板块速览滚动样式](../../../src/pages/market-overview/market-overview-page.css#L2127) · [设计间距变量](../../../src/styles/design-tokens.css#L50)

概念视图消费每行 `leadingStockName`，桌面在概念与合计数值之间加「买入第一」或「卖出第一」。宽度不足时将股名置于概念名称下方，表头提示对应指标。该行可随长名折行并随列表滚动。`null` 显示 `—`。行业视图走原三列。新增股名不增加页面请求，概念切换到旧实算日时合计和股名一并使用旧实算日。

融资榜的 `amountYuan` 展示使用 `--cs-color-market-up`，融券榜的 `shares` 展示使用 `--cs-color-market-down`，行业与概念一致。颜色绑定到对应合计数值列，依据为指标类型。单位表头、名称和其他状态文字各用既有样式。 [现行行情颜色](../../../src/styles/design-tokens.css#L20)

有名称的榜首股渲染为带 `href` 的语义链接，使用 `--cs-color-info` 和现有可见焦点样式。链接地址由 `buildStockDetailPath(leadingStockCode)` 生成，例如 `/wealth/market/stock/688256.SH`。普通点击及 Enter 使用首页现有 `openStockDetail` 走同标签路由，修饰键和中键点击沿用链接原生行为。与「榜单速览」的股票入口使用同一详情路由，详情沿用现有初始页面及回首页导航。点击范围只在股票名，概念名、合计及 `—` 使用普通文本。 [首页详情回调](../../../src/pages/market-overview/MarketOverviewPage.tsx#L940) · [详情路由构造](../../../src/app/routes/routerState.ts#L88) · [股名跳转原型](https://www.figma.com/proto/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2384-701&page-id=2384%3A171&starting-point-node-id=2384%3A701)

## 4. 读取量、超时和诊断

目标日可用时，打开该日三份按日文件以及日历、两份股票参考文件。每个候选日的一轮查询做字段投影、读取校验、股票关联、聚合和四榜截断，返回最多 40 条榜单行及必要诊断。晚到时只枚举三个目录的分区名，按 §2 由新到旧逐日打开可读候选，查出一个可用日后停止。在开始路径发现、打开下一候选和执行 SQL 前检查统一后端截止。现有日期的文件数与真正打开的候选日期数分别记录。隔离重试从目标日重新计算，逐次计量。 [现有本地读端限时](../../../../src/foundation/clients/local_lake/market_margin_reader.py#L26)

浏览器从发起请求起等待最多 5 秒。后端从进入本模块查询起使用既有的 5 秒读取截止，覆盖目录枚举、选日和 DuckDB 查询；DuckDB 到期中止。浏览器的计时包含请求传输和处理，因此可能先取消。两条路径均显示同一加载失败及重试状态。验收分别注入快速到达的 503 和浏览器先到期，既检查统一状态，也实测正常及回退的真实端到端响应在浏览器窗口内。 [现有后端限时](../../../../src/biz/queries/wealth/market/market_margin/market_margin_query.py#L27) · [现有页面限时](../../../src/features/market-margin/model/useMarketMargin.ts#L5)

| 场景 | 样本文件范围和计量基准 |
| --- | --- |
| 12 月 9 日直接命中 | 三份 12 月 9 日文件共 751,972 字节。日历、生命周期和股票历史代码映射共 327,746 字节。按输入文件大小计 1,079,718 字节。 |
| 12 月 9 日缺一份文件，回退到 8 日 | 9 日只检查路径。三份 8 日文件共 750,993 字节，参考文件范围同上，按投入文件大小计 1,078,739 字节，另计目录发现。 |
| 9 日文件存在但业务检查未通过，回退到 8 日 | 两日三件套各检查一次，六份按日文件共 1,502,965 字节。参考文件为同一组路径，逐日 SQL 可能重读，计量时按实际尝试次数记录参考文件打开和查询耗时。 |

12 月 8 日与 9 日的独立只读试算分别约 1.25 秒和 0.34 秒，包括独立连接、按日检查和排序。尚未包含日历寻址、HTTP 和页面开销。用实际前后端链路验收直接命中、缺一份的回退、完整文件但业务校验不过、应用重启后首次加载和手动重试。诊断按 `requestId` 记录目标日、实算日、候选日期与失败原因、检查的文件数、两类候选数、有效股票和参算数、两项入榜数及阶段耗时。最终验收以浏览器完成状态和接口记录为准。

按请求记录目标日、实算日、候选尝试原因、检查到的分区和各阶段耗时。诊断核对两类候选数、有效股票数、明细覆盖数、两项入榜数，以及无法解析或缺指标数。最终验收测目标日直接命中、目标日缺一份文件后回退、应用重启后首次加载及失败后的再次加载。每种情形分别记录日期、文件读取量、接口和页面耗时。

## 5. 验收步骤

| 检查 | 做法和通过标准 |
| --- | --- |
| 名单和行业 | 逐码对账 433 减 56 等于 377，并核对 SHA-256。准备风格、特殊、被排除的概念、未审批新增概念、非二级行业和已批准但当天无该代码的样本，确认不入榜。已批准并改名的 BK 以当日名展示。出现正常行业数变化或合法空成分板块时，仍可计算其余板块。 |
| 核算和排序 | 小样本独立手算，再按 §6 对账四张榜全部 40 行的名次、代码、名称和元／股合计，以及 20 个上榜概念位置的第一名股票。手算覆盖同一板块去重、跨概念重叠、ETF 和北交所排除、同值按代码排序、显示同值而底层数值不同、不到十项、全零、有效小数及有明细但指标缺值。验证两项字段互不串用。 |
| 交易日与晚到 | 以 12 月 10 日作为请求日，分别去掉 12 月 9 日的任一输入，确认四榜统一返回 12 月 8 日和待更新提示。放回后下一次请求四榜统一切到 12 月 9 日。测试周末、节假日、错日记录、重复键、单边明细、权限或 I/O 错误、超时和无可用日。 |
| 日变化独立核算 | 按 12 月 8 日和 9 日各自成员独立核算。行业半导体融资减少 2,635,175,387 元，银行Ⅱ融券卖出增加 1,096,800 股。概念芯片概念融资减少 3,138,314,780 元，华为概念融券卖出增加 128,249 股。前日未上榜仍可比较，紧邻前日缺数据则差值为空。真实首页 API 用例确认无差值字段，目标日命中时只读取该日明细。 |
| 真实入口 | 用可访问行情的本地账号验四榜、默认行业、一次请求、切换日期不变、两种展示单位、延迟提示、失败重试和原两融概览及走势入口。在要求登录的环境核对未登录 401 且无 DG 读取，在默认构建和非本地环境核对原访问边界。 |

隔离验收使用临时目录和独立样本。真实验收只读取批准日期的正式文件，按本地 API 与页面入口记录结果。需要追查来源时，可在验收中独立核对同日物化和核心检查。实际耗时和界面行为在开发验收阶段记录。

## 6. 12 月 9 日四榜验收基准

使用已确认的 377 个概念和正式 DG 2026 年 12 月 9 日文件独立只读试算。原始两融明细 4,493 条，识别到 3,541 只当日有效的沪深 A 股，每只在二级行业恰好匹配一次。东财目录 1,094 行、成分 108,682 行，候选目录覆盖 128 个二级行业及全部 377 个已批准概念。下表为原始单位合计。本样本融资买入额的分位均为 `.00`。

| 名次 | 行业融资买入额（元） | 行业融券卖出量（股） | 概念融资买入额（元） | 概念融券卖出量（股） |
| ---: | --- | --- | --- | --- |
| 1 | 半导体 `BK1036.DC` 19,378,206,690 | 银行Ⅱ `BK0475.DC` 4,138,000 | 芯片概念 `BK0891.DC` 30,554,298,978 | 华为概念 `BK0854.DC` 8,528,851 |
| 2 | 通信设备 `BK0448.DC` 8,455,359,299 | 证券Ⅱ `BK0473.DC` 2,456,900 | 半导体概念 `BK0917.DC` 29,929,751,119 | 互联网金融 `BK0637.DC` 6,817,100 |
| 3 | IT服务Ⅱ `BK1238.DC` 5,848,044,205 | 工业金属 `BK1287.DC` 2,169,000 | 华为概念 `BK0854.DC` 28,751,003,602 | 人工智能 `BK0800.DC` 6,508,527 |
| 4 | 元件 `BK0459.DC` 4,270,572,610 | 光学光电子 `BK1038.DC` 2,043,611 | 人工智能 `BK0800.DC` 26,823,450,448 | 新能源车 `BK0900.DC` 5,948,603 |
| 5 | 通用设备 `BK0545.DC` 4,189,097,056 | 房地产开发 `BK0451.DC` 1,374,300 | 机器人概念 `BK1090.DC` 22,341,849,267 | 机器人概念 `BK1090.DC` 5,940,704 |
| 6 | 软件开发 `BK0737.DC` 4,120,436,921 | 航运港口 `BK0450.DC` 1,330,554 | 通信技术 `BK1650.DC` 21,067,139,192 | 区块链 `BK0830.DC` 5,792,093 |
| 7 | 计算机设备 `BK0735.DC` 3,541,938,458 | 电力 `BK0428.DC` 1,241,300 | 5G概念 `BK0714.DC` 18,115,215,174 | 电池技术 `BK1648.DC` 5,145,580 |
| 8 | 银行Ⅱ `BK0475.DC` 3,067,513,681 | IT服务Ⅱ `BK1238.DC` 1,019,300 | 新能源车 `BK0900.DC` 16,277,896,403 | 数据中心 `BK0922.DC` 4,656,090 |
| 9 | 汽车零部件 `BK0481.DC` 2,905,792,386 | 通信服务 `BK0736.DC` 945,000 | 算力概念 `BK1134.DC` 16,110,874,156 | 物联网 `BK0554.DC` 4,419,703 |
| 10 | 消费电子 `BK1037.DC` 2,695,808,133 | 煤炭开采 `BK1250.DC` 867,700 | 汽车电子 `BK1783.DC` 16,088,803,815 | 芯片概念 `BK0891.DC` 4,288,394 |

### 6.1 概念榜第一名股票基准

对 2026 年 12 月 9 日的两个概念榜只读复算，20 个上榜位置均有第一名股票名称。以下行号分别对应上表各自概念榜的名次，股票代码用于验收同一个股身份。

| 板块名次 | 融资榜买入第一 | 融券榜卖出第一 |
| ---: | --- | --- |
| 1 | 寒武纪 `688256.SH` | 京东方Ａ `000725.SZ` |
| 2 | 寒武纪 `688256.SH` | 农业银行 `601288.SH` |
| 3 | 拓维信息 `002261.SZ` | 京东方Ａ `000725.SZ` |
| 4 | 寒武纪 `688256.SH` | 京东方Ａ `000725.SZ` |
| 5 | 拓维信息 `002261.SZ` | 欧菲光 `002456.SZ` |
| 6 | 中际旭创 `300308.SZ` | 农业银行 `601288.SH` |
| 7 | 中际旭创 `300308.SZ` | 南山铝业 `600219.SH` |
| 8 | 宁德时代 `300750.SZ` | 中国联通 `600050.SH` |
| 9 | 中际旭创 `300308.SZ` | 京东方Ａ `000725.SZ` |
| 10 | 中际旭创 `300308.SZ` | 京东方Ａ `000725.SZ` |

晚到样本选用 12 月 8 日。「芯片概念」的融资买入第一为摩尔线程 `688795.SH`，12 月 9 日恢复后为寒武纪 `688256.SH`。「机器人概念」的融券卖出第一也由四维图新 `002405.SZ` 切为欧菲光 `002456.SZ`。可用这两个例子断言日期、合计和股名同步切换。

## 7. 核心验收用例与命令

| 用例 | 核心断言 |
| --- | --- |
| A1 正常真实路由 | 从 App 的本地装配进入真实路由、Biz 查询和 DuckDB。断言 `status`、两个日期、`requestId`、四数组、每行名次／BK／当日名称／对应原单位正值、概念 `leadingStockCode`／`leadingStockName` 和 `no-store`。与 §6 逐项对账。行业行无股票字段，目标日命中只打开该日的三份业务文件，响应不含前日变化。 |
| A2 有界汇总 | 使用来源明确的临时 Parquet 和独立字面预期。覆盖当日行业变动、合法空板块、历史代码有效期、直接码优先、身份歧义、同概念去重、跨概念重叠、非沪深 A 股排除、两项榜首分别取值、同值按有效股票代码排序、明细名称优先、同日成分名称补充和第一名两处都缺名时仍返回 `null`。板块合计继续覆盖分精度、小数股数、同值、全零、少于 10 项以及负数／空值。原始数量 `1.25 + 0.75` 与另板块的 `2` 同值，按 BK 排序。 |
| A3 选日、失败和恢复 | 固定北京时间 12 月 10 日。移除任一 9 日业务文件，真实路由返回 `delayed` 和 8 日四榜；恢复后返回 `ready` 和 9 日四榜。注入错日、成分越出同日目录、缺单边明细、原始重复键或参算指标空区别于故障。读取错误、结构缺列和后端到期断言 503 及注册的错误码、`request_id`、`no-store`。枚举穷尽断言 `empty`，超时未穷尽为 503。验证周末和节假日、启动后的首次加载、恢复后的重试。 |
| A4 真实页面 | 在本地构建打开 `/wealth/market/overview`，网络面板核实真实 GET 与实际响应。逐项比对 `dataTradeDate`、四组 `rank`／`boardCode`／`boardName`、格式化后的红色融资合计和绿色融券合计、概念股名与对应股票代码。点击寒武纪打开 `/wealth/market/stock/688256.SH`，以 Enter 打开京东方Ａ对应的 `/wealth/market/stock/000725.SZ`，核对返回首页、行业无榜首股链接、缺名 `—` 无动作。桌面核对左右两卡等高，滚动到第 10 名检查表头固定、另一榜的滚动位置、股票名称和数值右侧留白。核对窄栏换行、切换无新增请求。以隔离真实路由提供延迟、503 和恢复样本，另在 UI 用例覆盖浏览器先到期、重试和拒绝旧响应。 |
| A5 访问边界及原入口 | 普通构建无模块挂载与请求，`dev/local` App 才注册新路由。启用行情登录时匿名访问返回 401 且未读 DG，关闭要求登录时按现行行情规则访问。本地根配置错误或模块名单摘要不符时，板块榜返回 503，原两融接口不受影响。原沪深两融概览和走势入口、原两融 HTTP 合同各做回归。回退控制只涉及 `sectorMargin`。 |
| A6 真实耗时和失败重试 | 端到端记录目标日直接命中、缺一份的回退、首次冷请求和重试的浏览器完成状态与时间。记录 SQL、路径扫描、文件数和响应大小来解释结果，验证浏览器 5 秒以内完成正常或回退请求，以及两种超时路径的失败状态。 |

开发后端隔离集成测试从仓库根按下列命令执行。`sector_margin_audit_dir` 指向本任务在 `/private/tmp` 的专用目录。用与现有两融集成测试相同的真实路由装配、独立物理格式夹具及登录依赖隔离方式，生产样本另做有界读回。 [现有两融集成测试](../../../../tests/web/test_wealth_market_margin_api.py)

```bash
GOLDENSHARE_ENV_FILE="$sector_margin_audit_dir/absent.env" \
PYTHONPATH="$PWD/packages/technical_indicators/src:$PWD" PYTHONDONTWRITEBYTECODE=1 \
.venv/bin/python -B -m pytest -q -p no:cacheprovider --basetemp "$sector_margin_audit_dir/pytest" \
  tests/web/test_wealth_sector_margin_api.py \
  tests/web/test_wealth_market_margin_api.py \
  tests/architecture/test_subsystem_dependency_matrix.py

npm --prefix wealth run typecheck
npm --prefix wealth run test -- src/features/market-overview/sector-margin/ui/SectorMarginPanel.test.tsx \
  src/pages/market-overview/MarketOverviewPage.test.tsx \
  src/pages/wealth-exploration/MarketMarginPage.test.tsx
npm --prefix wealth run build -- --outDir "$sector_margin_audit_dir/dist-default"
npm --prefix wealth run build -- --mode local-dg --outDir "$sector_margin_audit_dir/dist-local"
```

真实页面验收使用获准的本地 Web 和 DG 读取环境。使用既有代理时，后端就绪后执行 `npm --prefix wealth run dev -- --host 127.0.0.1`，打开实际财富行情入口 `/wealth/market/overview`。浏览器用真实网络响应核对 A4，覆盖 `delayed` 和失败恢复时换用隔离真实 App 路由和临时 Lake 文件。测试通过需同时具备真实路由响应和真实页面证据，Vitest 的模拟状态作为补充。 [同类页面本地验收方式](../wealth-exploration/major-etf-monitor-low-level-design-v1.md) · [现有 Vite 代理路径](../../../vite.config.ts)

## 8. 编码门禁矩阵

| 通用清单 | 适用性、落点及验证 |
| --- | --- |
| 2.1 交付事实链 | 适用。独立交互基准、技术方案、本 LLD 和本矩阵齐备，§9 对照复审。 |
| 2.2 后端事实归一 | 适用。§3 的 Biz 查询和 DTO 给出日期、四榜、名次、原单位值及概念榜首股名称与代码。A1、A4 验证页面按字段展示、切换和导航。 |
| 2.3 状态机 | 适用。§2、§3.2、§4 定义加载、正常、待更、无数据、失败和 5 秒。A3、A4、A6 验证。 |
| 2.4 显示语义 | 适用。板块名称、原单位及格式来自明确字段。颜色按指标固定为融资红、融券绿，股名作为详情链接使用信息蓝。A4 验证展示值、颜色、空榜和跳转。 |
| 2.5 行为过程 | 适用。A3、A4 验证加载、返回旧日、数据到齐后再加载、读错、重试及两种布局。 |
| 2.6 文档与实现同步 | 适用。提交时对照交互基准、方案、LLD、异常注册、DTO 和示例，按 A1、A4 复查。 |
| 2.7 渐进替换 | 适用。§1 `sectorMargin` 源键，记录本地 `real`、常规构建 `disabled`，A5 验证无其它源改动及回退。 |
| 2.8 契约和消费者 | 适用。§3.1 的字段、日期可空与成功／失败响应，A1、A3、A4 逐项对照。 |
| 2.9 图表坐标和说明 | 不适用图表坐标规则。模块由表格和日期状态构成，状态文案按交互基准及 A4。 |
| 2.10 统计与传输 | 适用。§3、§4 单候选日 DuckDB 下推，返回至多 40 行。A1 至 A3 用正式格式临时 Parquet，A6 测真实链路。 |
| 2.11 策略配置 | 不适用。没有策略中心配置。构建模式、根目录和模块源生效由 §1、A5 覆盖。 |
| 2.12 清单映射 | 适用。本表与下表逐条覆盖，开工复审核对编号、链接及对应验收。 |
| 2.13 例外与语义断言 | 适用。下方登记评审确认的数值颜色例外。A1 至 A4 对日期、正值、顺序、空榜、颜色、股名跳转和错误做可执行断言。 |
| 2.14 图表参数优先级 | 不适用。模块无图表或坐标参数。 |
| 2.15 双图对齐 | 不适用图表规则。两榜的列对齐和长名避让由交互基准和 A4 验证。 |
| 2.16 文案长度与单行 | 适用。交互基准规定名次、日期、数列完整显示并允许长名折行。A4 记录桌面、容器缩窄后的浏览器结果。 |
| 2.17 真实 API 与展示 | 适用。A1、A3、A4 的核心字段、命令和通过标准在 §7。 |
| 2.18 跨模块原则 | 适用。下表映射 8 条，技术方案 §4 记录统一口径。 |

| 跨模块原则 | 对应落点与用例 |
| --- | --- |
| 事实源单一 | §1、§3 的正式 DG 来源和 SQL，A1 与 A4 对账。 |
| 契约先行 | §3.1 的 DTO、成功和 503 示例，A1、A3、A4。 |
| 配置一致 | §1 的本地开关、正式根、模块键和生效记录，A5。 |
| 默认行为显式 | §2、§3.2 与交互基准的默认行业、日期、状态，A3、A4。 |
| 排序筛选确定 | §3 的候选、同股身份、正值及 BK 次序，A1、A2。 |
| 性能预算前置 | §4 的单日主路径、逐日回退、统一截止及费用，A6。 |
| 异常与可观测 | §3.1、§4 的注册异常、用户文案和后台诊断，A3、A4、A6。 |
| 用户可见结果 | §7 的真实 HTTP 字段及页面展示比对，A1、A4。 |

**数值颜色例外。** 按本功能评审意见，行业及概念两组榜单的融资买入额合计固定用行情红、融券卖出量合计固定用行情绿。这条显示规则限于本模块两个合计数值列，由 A4 核对。错误结构使用现行 Wealth 本地 API 形式。 [通用交付清单](../../system/module-delivery-checklist-v1.md) · [现有沪深两融 API](../../../../src/biz/api/wealth/market/market_margin.py)

## 9. 开工复审

**2026-12-12，已对齐产品、技术方案、LLD 与 Figma 评审口径。** 原选日和首版四榜范围的决定继续有效。实际代码、浏览器行为和性能仍以开发后 §7 为验收标准。

| 核对项 | 证据和结论 |
| --- | --- |
| 齐备与晚到 | 核对融资融券交易明细发布前分页和市场校验、东财 Silver 成分子集检查、Wealth 正式根边界。首页用三份当日正式文件与本地核验，不等待 DG 事件。LLD 区分合法空板块、分区晚到与读取失败。 |
| 名单、交易日和四榜 | 用版本化分类 CSV 减去 56 个批准排除代码，重算 377 个唯一代码和摘要。读取正式日历确认 12 月 10 日的目标日为 12 月 9 日。只读复算 8 日和 9 日，两日各 3,541 只有效沪深 A 股且沪深两市均有明细。12 月 9 日四榜的 40 个代码、名称、顺序及原单位值与 §6 一致。 |
| 首版接口范围 | 日变化四个核算样例均复算一致。首版只在选日所需时触及旧日，DTO 无变化字段。本轮两个榜首股字段只属于概念行，12 月 9 日的 20 个概念榜位置已有代码和名称对账基准，12 月 8 日的晚到样本覆盖切日后股名变化。 |
| 交互评审对照 | 桌面两卡顶部和底部对齐，融资及融券榜正文独立滚动，表头固定。用 12px 数值内边距和独立滚动槽解决末位遮挡。桌面概念列和窄栏股名已落稿，融资红、融券绿及股名跳转目标已在 Figma 逐项核对。 [等高和滚动评审稿](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2384-254) · [概念榜交互原型](https://www.figma.com/proto/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2384-701&page-id=2384%3A171&starting-point-node-id=2384%3A701) |
| 实现、页面和异常 | 用 CodeGraph 和现有代码核对首页、现有两融 hook、App 装配、Foundation 读取及真实路由测试。普通构建继续隐藏，鉴权从实际 `require_quote_access` 继承。补齐独立交互基准、503 注册、响应示例、核心用例和门禁。 |
| 验收边界 | 已核对文件范围、占用列、状态、计划命令和验证点。正常、回退和两种超时的真实耗时在实现后记录。没有新增 DG 资产、调度或事件依赖。 |

本次复审只更新文档和做有界只读核算。实现和端到端验收均未执行。

## 10. 开发后审计

**2026-12-12。** 按 §2 至 §4 逐项对照代码、隔离测试和 12 月 9 日样本。实现已达到提交页面验收的条件。实际浏览器验收由管理员完成。

| 核对项 | 代码和证据 |
| --- | --- |
| 范围、身份和排名 | 版本化映射的 433 个概念减去已批准的 56 个，逐码核对 377 个及摘要。真实 DuckDB 隔离用例覆盖二级行业筛选、成分按有效代码去重、跨概念分别计入、两项榜首股独立计算、原单位及并列排序。经本地 App 装配用单个正式交易日的只读文件核算，与 §6 的 40 条板块名次、原值和 §6.1 的 20 条榜首股代码、名称一致。 [榜单 SQL](../../../../src/biz/queries/wealth/market/sector_margin/sector_margin_sql.py) · [接口测试](../../../../tests/web/test_wealth_sector_margin_api.py) |
| 日期、晚到与错误 | 目标日齐备时只检查并读取该日的三份业务文件。隔离测试分别移除三份文件，验证晚到返回同一个前日的榜单和股名，恢复文件后下一次请求回到目标日。另核对合法空榜、无可用日、不完整业务日、坏文件、缺列、超时和 503。 [选日和查询](../../../../src/biz/queries/wealth/market/sector_margin/sector_margin_query.py) · [只读文件入口](../../../../src/foundation/clients/local_lake/sector_margin_reader.py) |
| 接口与既有入口 | CodeGraph 开工和完工各核对一次本地 App 装配、榜单路由、查询、读取器、首页组件和请求调用。真实路由隔离测试验证匿名需登录时先返回 401、非本地环境不注册、成功和错误均有 `no-store`，以及原两融入口回归。正式 DG 仅作有界只读复核。 [本地 App 装配](../../../../src/app/api/v1/router.py) |
| 首页自动化检查 | 覆盖默认行业、概念切换不额外发起请求、单位和颜色样式、收到旧日数据时的日期、空榜、重试、5 秒取消、旧响应丢弃以及股名到既有个股路由。配对时左卡的加载内容沿用现有错误态的 197px 内容高度下限，使右卡先收到榜单时仍有可滚动空间。榜单关闭时沿用原左卡布局。 [页面组件](../../../src/features/market-overview/sector-margin/ui/SectorMarginPanel.tsx) · [首页测试](../../../src/pages/market-overview/MarketOverviewPage.test.tsx) |
| 测试和构建 | 定向后端及依赖边界 56 项、前端 83 项通过，TypeScript 类型检查、默认和 `local-dg` 两种构建通过。正式 12 月 9 日文件经同进程测试客户端调用约 0.42 秒，响应 4,909 字节。 |
| 页面验收 | 按 §7 A4 和 A6 在真实浏览器核对等高、滚动到底、数值右边距、红绿字、窄栏折行、鼠标和 Enter 跳转，以及首次加载、延迟和重试的端到端时间。同进程接口计时只用于开发审计。 |
