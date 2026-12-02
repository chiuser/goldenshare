# 沪深两融概览与走势 LLD v1

2026-12-02。依据 [开发方案](./market-margin-implementation-design-v1.md) 与确认后的 Figma，以下接口和执行步骤待设计评审。本轮已完成静态核查和正式 DG 有界只读对账。

## 1. 代码落点和运行边界

| 层 | 拟新增或修改 | 职责与现行依据 |
| --- | --- | --- |
| Foundation | `src/foundation/clients/local_lake/market_margin_reader.py` | 校验根和目标文件，复用 `reference_data_reader.py` 的 `LakeTradeCalendarReader`，批量投影 Parquet 并在同一截止时间内完成读取。参考 `etf_daily_reader.py` 的读取中止与错误处理。Foundation 不依赖 Biz 或 DG orchestrator Python 包。 |
| Biz | `src/biz/queries/wealth/market/market_margin/market_margin_query.py`、`src/biz/schemas/wealth/market/market_margin.py`、`src/biz/api/wealth/market/market_margin.py` | 编排每日输入，计算指标、最新快照和状态，定义 DTO 和带认证的模块路由。参考 `major_etf_monitor` 的 App 依赖注入方式。 |
| App | `src/foundation/config/market_margin.py`、`src/app/api/v1/router.py`、`src/app/web/app.py`、`src/app/exceptions/web.py` | 参照本地 ETF 入口判断显式 `APP_ENV=dev/local`，仅在启用时装配 API。`GOLDENSHARE_LAKE_ROOT` 解析后仅接受 `/Volumes/datasource/data_lake`。沿用 `require_quote_access`、`WebAppError` 和成功/异常响应的 `Cache-Control: no-store`。其他环境的 API 和详情深链接均为 404。 |
| Wealth | `wealth/src/features/market-margin/`、`wealth/src/pages/market-overview/MarketOverviewPage.tsx`、`wealth/src/pages/wealth-exploration/MarketMarginPage.tsx`、`WealthRouter.tsx`、`routerState.ts`、`explorationNavigation.ts` | 同一 feature 提供 API、状态和图表数据映射。`local-dg` 和现有开发模式可见，普通构建隐藏。首页只新增该模块的装配，详情复用 `WealthExplorationShell`。 |

代码核对使用 CodeGraph `codegraph_search`、`codegraph_explore`，覆盖本地 ETF 的 App 路由、Biz 查询与 schema、Foundation 文件读者、Wealth 路由及请求消费；再以当前 `router.py`、`reference_data_reader.py`、Web 深链接入口和真实 ETF API 测试核对。两融启用逻辑单独落位，以免一个模块的开关误控制另一个模块。行情认证使用现有依赖，行情事实读取只进入正式 DG。实现过程中不修改四份 Raw 合同、不触发 Dagster 作业或写入事件，不读 staging、退役 Lake、外部行情服务与生产行情库。

## 2. 文件与逐日计算

### 2.1 正式输入

以下路径相对于 `/Volumes/datasource/data_lake`。实际路径来自 DG `defs/paths.py`，原样留在 DG 的 `trade_date` 为 `YYYYMMDD`，路径分区用 `YYYY-MM-DD`。上海与深圳日报源字段 `ts_code` 表示市场分类。

| DG 输入 | 正式相对路径 | 读取字段与筛选 |
| --- | --- | --- |
| 融资融券交易汇总 | `raw/tushare/margin/trade_date=<D>/part-000.parquet` | `trade_date, exchange_id, rzye, rqye, rzrqye`，按 `SSE`、`SZSE` 各唯一一行。 |
| 融资融券交易明细 | `raw/tushare/margin_detail/trade_date=<D>/part-000.parquet` | `trade_date, ts_code, rzmre`，只归集有日期有效沪深股票身份的证券。 |
| 沪深市场每日交易统计 | `raw/tushare/daily_info/trade_date=<D>/part-000.parquet` | `trade_date, exchange, ts_code, float_mv, amount`，只取 `exchange=SH` 的 `SH_A`、`SH_STAR` 各一行，元值按各日亿元值合计后乘 `100,000,000`。 |
| 深圳市场每日交易概况 | `raw/tushare/sz_daily_info/trade_date=<D>/part-000.parquet` | `trade_date, ts_code, float_mv, amount`，只取「主板A股」与创业板 A 股分类，各一行。优先识别明确的「创业板A股」，兼容 DG 合同已验证的「创业板」别名，两名同日出现只使用明确行。金额单位为元。 |
| 交易日历 | `silver/calendar/trade_calendar/full/part-000.parquet` | `exchange, trade_date, is_open`，通过现有 reader 取 SSE 开市日。 |
| 股票历史生命周期 | `silver/basic/stock_lifecycle/full/part-000.parquet` | `ts_code, exchange, is_cny_stock, list_date, delist_date`，保留历史退市行并按目标日筛选。 |
| 股票证券身份映射 | `silver/basic/stock_identity_map/part-000.parquet` | `source_ts_code, latest_ts_code, valid_from, valid_to, identity_source, confidence`，用于解释历史代码，按 DG 已有身份枚举和有效期解释。 |

当前服务窗口从上线时往前最多三年，始终处于科创板上线、深市主板及中小板合并之后。深圳股票总计及沪市市场总计不进入求和。早于首版窗口的历史板块映射不属于本接口的计算范围。

### 2.2 日期与 SQL 草案

`targetTradeDate` 取 `Asia/Shanghai` 当前自然日之前最近一个 SSE 开市日。窗口以该目标日为右端点，左端点由该日减 1/3 个自然月或 1/3 个自然年得到，遇没有同一日号的月份夹到月末。日序列采用左开右闭。上一交易日暂缺不改变窗口端点。首页模式只读取近 3 月，详情模式只读取近 3 年。

1. 用 `LakeTradeCalendarReader.recent_open_rows` 取目标日，`range_rows` 一次取窗口内开市日。每个开市日根据 §2.1 构造路径，读取清单只包含正式根内存在的分区文件。显式关闭 Hive 分区推断，读取文件的 `trade_date` 和对应文件名并核对日期。日期错位或所在业务键重复的当日相关源不参与计算。空分区按缺数处理，路径权限、文件损坏或必需 schema 不能读取统一报源错误。正式文件由 DG 经候选检查和原子提升发布，模块按业务输入校验是否可计算，结果不作为 Dagster 物化或检查的证明。
2. 按日期用条件聚合取两所汇总字段及两份报表分类。统计有效记录、非空且有限的业务值，验证项目齐全后才合计。校验按字段独立，金额和余额有效为非负，两个比例的分母须为正。有效的 `0` 保留，缺报表或字段值以 `NULL` 保留。用 `DECIMAL(28,2)` 归一金额至元并做条件求和，计算比例时保留中间精度，API 的比例已乘 `100`，页面只格式化。
3. 明细按 `(D, ts_code)` 唯一。先匹配同代码生命周期，要求 `exchange IN ('SSE','SZSE')`、`is_cny_stock`、`list_date <= D` 且 `(delist_date IS NULL OR D < delist_date)`。直连缺少当日身份时，用 DG 的 `source_ts_code -> latest_ts_code` 有效映射解释原代码，同样核对标准代码的生命周期和交易所；`valid_from <= D` 且 `(valid_to IS NULL OR D < valid_to)`。接受 DG 的 `namechange/inferred` 已登记映射，同一行优先直连，映射不得让记录倍增。没有股票身份的记录不进入股票分子，记录剔除数量供对账，不将无法识别的代码直接命名为 ETF。首版沿用 DG 人民币股票分类，包含其认定为人民币股票的存托凭证，样本 `689009.SH` 属此类。有效股票分组有空金额、无股票记录、同一源代码有冲突映射或两个源代码归到同一标准代码并同时入选时，该日期融资买入占比留空，避免少算或重算。历史证券无需满足今天的上市状态。
4. 各来源先压到每天一行，再以 SSE 日期表为主键 `LEFT JOIN`。业务条件等价于下式，具体 SQL 使用文件列表参数和字段投影，禁止每日重连执行 SQL。

```text
daily_margin[D] = 条件聚合 SSE、SZSE 两行的 rzye、rqye、rzrqye
daily_denominator[D] = 上海适用分类 × 1e8 + 深圳适用分类
daily_finance_buy[D] = SUM(当日唯一且身份有效的 A 股明细.rzmre)
point[D] = 日历 LEFT JOIN daily_margin LEFT JOIN daily_denominator LEFT JOIN daily_finance_buy
point[D].融资余额占比 = 100 × rzye / float_mv
point[D].两融余额占比 = 100 × rzrqye / float_mv
point[D].融资买入占比 = 100 × 股票 rzmre / amount
```

### 2.3 独立样本

2026-11-27 正式 DG 样本，沪深融资余额 `2,107,111,988,512` 元，融券余额 `29,483,385,020` 元，两融余额 `2,136,595,373,532` 元。沪深四个报表分类合计流通市值 `87,460,489,612,981.21` 元、成交额 `2,001,596,402,973.86` 元。4,138 条沪深明细中，3,541 条命中当日人民币股票生命周期，样本融资买入额 `145,439,858,961` 元。独立用上列金额计算，三个比例到六位小数为 `2.409216%`、`2.442926%`、`7.266193%`。

2023-12-15 正式深圳报表缺失，其他三份文件存在，余额可用，三个比例缺失。该日 `300114.SZ` 在明细中有 `37,809,661` 元融资买入，DG 映射到 `302132.SZ`，有效起始 `2010-08-27`，`identity_source=namechange`、`confidence=inferred`。该记录用于验证真实历史映射，避免只按今天的股票代码匹配。上述样本是读现有 DG 文件和执行独立聚合所得，尚未通过本模块 API。

## 3. HTTP 契约与状态

`GET /api/v1/wealth/market/market-margin?window=overview|history`。省略 `window` 为 `overview`，非法值按现有 `validation_error` 返回 422。请求不接受客户端指定任意历史日期。新路由使用 `no-store`，账户无行情权限时走现有 401/403。

```ts
type Window = "overview" | "history";
type Period = "1m" | "3m" | "1y" | "3y";

interface MarketMarginPoint {
  tradeDate: string; // ISO 日期
  financeBalanceYuan: number | null;
  securitiesLendingBalanceYuan: number | null;
  financeBalanceToFloatMarketCapPct: number | null;
  marginBalanceToFloatMarketCapPct: number | null;
  financeBuyToStockTurnoverPct: number | null;
}

interface MarketMarginResponse {
  window: Window;
  status: "ready" | "delayed" | "partial" | "empty";
  targetTradeDate: string | null;
  rangeStarts: Partial<Record<Period, string>>; // 左端点，不含当天
  snapshot: MarketMarginPoint | null; // 区间内五项齐全的最新点
  points: MarketMarginPoint[]; // SSE 开市日，升序且每日期最多一行
  requestId: string | null;
}
```

`overview` 返回 `1m/3m` 左端点；`history` 返回 `3m/1y/3y`。缺数点以字段 `null` 表达，五项都缺仍保留该开市日。`snapshot` 只选单日五项非空的最新一行，五项值全部属于其 `tradeDate`。`ready` 表示目标日快照及窗口各日字段完整，`delayed` 表示目标日不齐但有旧快照，`partial` 表示已有数据且仍有历史字段缺口或没有可展示的齐全快照，`empty` 表示没有可用值。优先级为 `empty`、`delayed`、`partial`、`ready`。日历结果无目标交易日且读取正常时，返回 `empty`、空 `rangeStarts` 与空 `points`。源整体读取失败时走 HTTP 503，返回现有 `code/message/request_id` 结构，并在接入阶段先把拟议 `WEALTH_MARKET_MARGIN_SOURCE_UNAVAILABLE` 登记至 [异常码注册表](../../system/exception-code-registry.md)。

| 用例 | 关键响应字段 |
| --- | --- |
| 2026-11-27 全部可计算 | `snapshot.tradeDate = "2026-11-27"`，两项金额字段分别为 `2107111988512`、`29483385020`，三个比例可显示 `2.41%`、`2.44%`、`7.27%`。若窗口还有历史缺数点，整体可为 `partial`。 |
| 目标日仅有余额，前一日齐全 | `status = "delayed"`，`snapshot.tradeDate` 为此前的齐全日，目标日两项余额仍出现在趋势，三个比例为 `null`。 |
| 目标日齐全，2023-12-15 深圳缺数 | `status = "partial"`，快照仍显示目标日。2023-12-15 的两个余额字段照常展示，三个比例为 `null`。 |
| 源目录可读，窗口内所有开市日均无法计算 | `status = "empty"`，`snapshot = null`，已知开市日期保留，值全为 `null`。 |
| 正式根无效、I/O/schema 异常或读超时 | 503，页面展示「两融数据暂不可读取，请重试」。客户端先到 5 秒截止时显示「两融数据读取超时，请重试」。 |

## 4. 前端交互与图表

1. 市场总览在现有第三排下、第四排上增加左半栏。顶部标注 `snapshot.tradeDate`，五项按设计顺序固定。默认 `financing` / `3m`，点指标只更新右侧曲线，`1m` 以 API 给出的边界筛选同一应答。图下保留日期横轴，移除重复显示最新日期和金额的读数行。图中悬停浮层展示光标所在日和该值，日期和五项快照固定。市场总览的完整走势链接携带 `?metric=financing|lending|financingShare|marginShare|buyShare`。
2. 新路由 `/wealth/exploration/market-margin`。快捷入口标题「两融走势」，面包屑一级「财势探查」，提供返回市场总览。默认 `3y`，也支持 `1y` 和 `3m`。所选指标从白名单参数读取，用于突出对应数值与图，缺失或非法参数用融资余额。聚焦指标只影响展示，不改变查询范围。四张图以 2×2 布局显示，融资余额、融券余额、两个余额占比、融资买入占比分别占一个图。四图共享交易日区间与光标日期，两条占比同轴并有明确图例。
3. 复用 `RangeSwitch`、现有 Panel 和图表 token。现行 `MiniLineChart` 用 `Number(value)` 参与绘图，会把 `null` 画成零。现行 `EtfTurnoverPlot` 支持断点，但固定为成交额元转亿元的纵轴及 ETF 配色。两融在 feature 内用一个精简绘图组件供首页、详情共用，支持数值为 `null`、金额和比例轴、以及详情跨图同步读数，现有共享和 ETF 图表继续使用各自合同。金额数值显示亿元，三个占比显示 `%`。金额和比例各用本图可见数据范围，保留合法零、展示合理轴刻度，不把 Figma 示例坐标写死。空日期保留位置且曲线两侧断开，交易休市日不生成点。若某项完全无数据，保留图框和「暂无可用数据」。
4. 进入每页发一次请求，使用现有经过鉴权的共享 HTTP client，退出时取消，重试发一次新请求并重新计算。超时之外的状态有加载、就绪、旧快照待更新、局部缺数、空态、失败。请求结束前仅显示骨架。原型的「示例数据」标记不进入正式界面。两个入口和详情接口由本地构建及本地 App 双边约束。

## 5. 性能预算与读写影响

测量边界为 2026-12-02 北京时间、以 12 月 1 日为窗口终点，只读 DG。本轮三年只做日历和文件存在性及字节盘点，行聚合仅测量近一月的融资交易明细与股票生命周期直连。

| 事项 | 设计预算及证据 |
| --- | --- |
| 一次入口数据量 | 近 3 月实际 59 个开市日、236 份 Raw、`13,861,785` 字节。近 3 年 725 日理论对应 `725×4=2,900` 个 Raw 文件位置，实存 2,893 份、`157,326,301` 字节。三份 DG Silver 固定文件分别供日历、生命周期及身份映射使用。三自然年最多 1,096 个自然日，因此四组候选路径至多 4,384 个，开市日数量以实际日历为准。文件大小是磁盘文件总字节，非投影扫描量。 |
| 实测及估算 | 三年 Raw 文件 `stat` 盘点耗时 118.79 毫秒。近 1 月 22 日投影的沪深明细 91,020 条，生命周期连接命中 77,888 条，三次轻量 SQL 分别 59.51、52.78、55.14 毫秒。按样本最大 `59.51×725÷22≈1,961` 毫秒外推，仅估算相同查询形态的明细段。历史分布、其余数据、身份映射、冷读和 HTTP 均须另行测量。 |
| 读取结构 | 两次有界日历查询、一次生成所需路径清单，四组非空 Raw 批次各最多一次主聚合查询，身份映射与生命周期在明细聚合中读取。SQL 尽早按交易日及代码筛选、按日期聚合，Python 只接每日统计结果。验收记录实际读取文件数、扫描行数、SQL 次数和各阶段耗时。 |
| 请求和时间 | 每页一次 API 请求，区间和指标切换零请求。现有本地模块使用 5 秒浏览器窗口，本模块同样把完整响应读取控制在 5 秒内；后端同次查询采用一个 5 秒截止，超时中止 DuckDB。第一轮先测近 3 月，再测近 3 年冷读、暖读与首页和详情同时打开，记录实测 P95。三年冷读或并发超预算时，定位目录、Parquet、SQL 和响应阶段，暂缓发布该路径，保留范围与口径待复审。 |
| 内存、磁盘与可恢复性 | 明细留在进程内 DuckDB，不把整窗逐证券数据取到 Python，不建立持久表或文件缓存。验收记录高峰内存及 DuckDB 是否发生 spill。测试和诊断临时资源在 `/private/tmp`，正式 Lake 写入、DG 事件及 Tushare 请求均为 0。手动重试最多新增一个同范围请求；计划验收的独立对账另算一次读取。读请求中止后释放连接，可直接重试。 |

## 6. 验收和编码门禁

| 编号 | 范围与通过条件 |
| --- | --- |
| A1 范围和授权 | 当前设计与 Figma 经用户确认后再改代码。局部测试用临时 Parquet；正式 DG 仅作已授权的有界只读核验。普通构建无入口，非本地 API、详情深链接返回 404；不正确的 Lake 根拒绝读取。鉴权通过前业务查询不发生。 |
| A2 计算与字段 | 以 §2.3 的独立证据和可手算夹具校验字段、单位和分子分母。正向覆盖有效零、ETF 仍计入汇总余额、沪深 A 股资格、旧码映射、曾上市后退市和同日完整数据。反例覆盖 ETF、B 股和北交所不得进入股票明细分子；沪市亿元/深市元混淆、使用股票总计、重算两融余额代替 `rzrqye`、日期错位、重复股票、空分母和跨天补值必须被用例识别。 |
| A3 日期和缺数 | 覆盖周一、节后、周末和月末边界。以真实 DG 样本 2023-12-15 测余额保留和比例断点；构造「目标日缺一类市场、前一天齐全」「目标日恢复」「窗口全空」「文件损坏」状态。验证已知历史缺口不影响最新齐全快照。 |
| A4 本地 API | 以真 App 路由、临时合同 Parquet、隔离鉴权执行 DTO 和错误用例，核对 `window` 白名单、HTTP 状态、关键数字、日期和时限。再用真实正式 DG 文件做有界 API 读回，核对非交易日、一个最新完整日及一个历史缺口，记录观察日期、耗时与数量。 |
| A5 浏览器 | 本地构建以确认设计稿核对 1600px 桌面左半栏、两入口、五项固定数值、图下无重复读数、四图及选中状态。验证日期提示、两条比例的图例、共用日期读数、空点断线、交互零新增请求、首次失败后点重试恢复、退出取消请求。普通构建和现有市场总览、财势探查回归。 |
| A6 性能 | 在本机用批准的有界窗口记录冷暖读取和并发，核对 §5 的文件、SQL、读取时长、内存和响应大小。断开外部数据、验证失败后不自动重试，确认正式目标的读取不执行写入、Dagster 作业或事件更新。 |

| Wealth 交付检查项 | 本模块实现或验收落点 |
| --- | --- |
| 2.1、2.6 交付事实与同步 | 确认稿、开发方案、LLD 和用例按 A1、A4、A5 对齐，变更同轮维护。 |
| 2.2、2.4、2.8 事实、显示与契约 | §2–3、A2 和 A4 固定来源、字段、空值和单位，前端只格式化。 |
| 2.3、2.5、2.7 状态、交互和模块切换 | §3–4、A3–A5 检查等待、失败、重试及本地入口。 |
| 2.9、2.13–2.16 图表、刻度与标签 | §4、A5 检查长金额、百分号、两线同轴、真实零值、缺数断点及删除重复读数。图稿刻度为示例，数据范围决定实际刻度。 |
| 2.10、2.17 预算与真实链路 | §5、A4/A6 给出实际独立样本、隔离及真源读回和整页基线。 |
| 2.11、2.12、2.18 配置与矩阵 | 本模块使用现有运行环境和正式 Lake 根，不使用策略中心。此矩阵及方案 §6 覆盖对应规则，无模块级例外。 |

回退时同一版本撤回两个前端入口和模块接口注册，重启本地 Web 按既有流程生效。数据文件、DG 事件及现有行情模块无需恢复。后端、前端、整体验收分阶段记录，设计评审和真实 API 验收均尚待执行。
