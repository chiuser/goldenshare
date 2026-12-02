# 沪深两融概览与走势 LLD v1

2026-12-02。依据 [开发方案](./market-margin-implementation-design-v1.md) 与确认后的 Figma。本地后端、市场总览两融卡片、财势探查走势详情和正式 DG 历史补录均已交付。管理员已确认页面验收结果，收尾证据见[第 10 节](#10-本机交付收尾)。

## 1. 代码落点和运行边界

| 层 | 拟新增或修改 | 职责与现行依据 |
| --- | --- | --- |
| Foundation | `src/foundation/clients/local_lake/market_margin_reader.py` | 复用 `LakeTradeCalendarReader`，为指定交易日构造并校验正式文件路径。接收 Biz 的固定 SQL 和绑定参数，负责 DuckDB 连接、参数化读取、截止中止和关闭。读者返回 SQL 结果，对市场分类、证券身份、金额和快照不作业务判断。Foundation 不依赖 Biz 或 DG orchestrator Python 包。 |
| Biz | `src/biz/queries/wealth/market/market_margin/market_margin_query.py`、同目录 `market_margin_sql.py`、`src/biz/schemas/wealth/market/market_margin.py`、`src/biz/api/wealth/market/market_margin.py` | 交易所、报表分类、证券身份、缺数规则和按日聚合 SQL 归两融查询模块所有。Biz 用固定 SQL 调用读者，组合每日聚合结果，再计算五项指标、快照和状态。API 定义 DTO 和认证路由，参考 `major_etf_monitor` 的 App 依赖注入方式。 |
| App | 阶段 1 为 `src/foundation/config/market_margin.py`、`src/app/api/v1/router.py`、`src/app/exceptions/web.py`，阶段 2 为 `src/app/web/app.py` | 参照本地 ETF 入口判断显式 `APP_ENV=dev/local`，仅在启用时装配 API。`GOLDENSHARE_LAKE_ROOT` 解析后仅接受 `/Volumes/datasource/data_lake`。沿用 `require_quote_access`、`WebAppError` 和成功/异常响应的 `Cache-Control: no-store`。其他环境的 API 和已接入后的详情深链接均为 404。 |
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

2023-12-14 四份正式文件齐全。历史代码 `300114.SZ` 的融资买入额为 `32,449,171` 元，DG 将其映射为 `302132.SZ`，有效起始 `2010-08-27`，`identity_source=namechange`、`confidence=inferred`。按日有效身份归集后，分子为 `47,912,240,031` 元，分母为 `738,651,213,055.79` 元，融资买入占比为 `6.486450%`。仅匹配生命周期现存代码的反例为 `6.482057%`。有效明细数和标准证券数均为 3,312。

2023-12-15 正式深圳报表缺失，其他三份文件存在，余额可用，三个比例缺失。该日用于验证曲线缺口。以上是正式 DG 的有界只读独立聚合，API 读回与基准对账见 §7。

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

`overview` 返回 `1m/3m` 左端点，`history` 返回 `3m/1y/3y`。缺数点以字段 `null` 表达，五项都缺仍保留该开市日。`snapshot` 只选单日五项非空的最新一行，五项值全部属于其 `tradeDate`。`ready` 表示目标日快照及窗口各日字段完整，`delayed` 表示目标日不齐但有旧快照，`partial` 表示已有数据且仍有历史字段缺口或没有可展示的齐全快照，`empty` 表示没有可用值。优先级为 `empty`、`delayed`、`partial`、`ready`。日历结果无目标交易日且读取正常时，返回 `empty`、空 `rangeStarts` 与空 `points`。源整体读取失败按已登记 [WEALTH_MARKET_MARGIN_SOURCE_UNAVAILABLE](../../system/exception-code-registry.md#market-margin-local-api) 返回 HTTP 503，沿用 `code/message/request_id` 结构。

| 用例 | 关键响应字段 |
| --- | --- |
| 2026-11-27 全部可计算 | `snapshot.tradeDate = "2026-11-27"`，两项金额字段分别为 `2107111988512`、`29483385020`，三个比例可显示 `2.41%`、`2.44%`、`7.27%`。若窗口还有历史缺数点，整体可为 `partial`。 |
| 目标日仅有余额，前一日齐全 | `status = "delayed"`，`snapshot.tradeDate` 为此前的齐全日，目标日两项余额仍出现在趋势，三个比例为 `null`。 |
| 目标日齐全，2023-12-15 深圳缺数 | `status = "partial"`，快照仍显示目标日。2023-12-15 的两个余额字段照常展示，三个比例为 `null`。 |
| 窗口有可计算点，每日均至少缺一项 | `status = "partial"`，`snapshot = null`，`targetTradeDate` 仍是目标日。`points` 保留各日可计算值和 `null`。 |
| 源目录可读，窗口内所有开市日均无法计算 | `status = "empty"`，`snapshot = null`，已知开市日期保留，值全为 `null`。 |
| 正式根无效、I/O/schema 异常或读超时 | 503，页面展示「两融数据暂不可读取，请重试」。客户端先到 5 秒截止时显示「两融数据读取超时，请重试」。 |

## 4. 前端交互与图表

1. 市场总览在现有第三排下、第四排上增加左半栏。顶部标注 `snapshot.tradeDate`，五项按设计顺序固定。默认 `financing` / `3m`，点指标只更新右侧曲线，`1m` 以 API 给出的边界筛选同一应答。图下保留日期横轴，移除重复显示最新日期和金额的读数行。图中悬停浮层展示光标所在日和该值，日期和五项快照固定。市场总览的完整走势链接携带 `?metric=financing|lending|financingShare|marginShare|buyShare`。
2. 新路由 `/wealth/exploration/market-margin`。快捷入口标题「两融走势」，面包屑一级「财势探查」，提供返回市场总览。默认 `3y`，也支持 `1y` 和 `3m`。所选指标从白名单参数读取，用于突出对应数值与图，缺失或非法参数用融资余额。聚焦指标只影响展示，不改变查询范围。四张图以 2×2 布局显示，融资余额、融券余额、两个余额占比、融资买入占比分别占一个图。四图共享交易日区间与光标日期，两条占比同轴并有明确图例。
3. 复用 `RangeSwitch`、现有 Panel 和图表 token。现行 `MiniLineChart` 用 `Number(value)` 参与绘图，会把 `null` 画成零。现行 `EtfTurnoverPlot` 支持断点，但固定为成交额元转亿元的纵轴及 ETF 配色。两融在 feature 内用一个精简绘图组件供首页、详情共用，支持数值为 `null`、金额和比例轴、以及详情跨图同步读数，现有共享和 ETF 图表继续使用各自合同。金额数值显示亿元，三个占比显示 `%`。金额和比例各用本图可见数据范围，保留合法零、展示合理轴刻度，不把 Figma 示例坐标写死。空日期保留位置且曲线两侧断开，交易休市日不生成点。若某项完全无数据，保留图框和「暂无可用数据」。
4. `snapshot = null` 时，两个版面顶部的数据日期和五项数值统一显示 `—`，日期处提示「暂无完整日数据」，已有曲线继续显示。`delayed` 使用旧快照的真实数据日，并提示「上一交易日数据待更新」。市场目标日与快照日期各有原字段，界面禁止把目标日显示为数值的数据日。空态与故障依 §3 处理。
5. 进入每页发一次请求，使用现有经过鉴权的共享 HTTP client。退出时取消客户端等待，后端由本次读取截止中止 DuckDB 并关闭连接。用户重试发一次新请求并重新计算。请求结束前仅显示骨架。原型的「示例数据」标记不进入正式界面。两个入口和详情接口由本地构建及本地 App 双边约束。

## 5. 性能预算与读写影响

测量边界为 2026-12-02 北京时间、以 12 月 1 日为窗口终点，只读 DG。本轮三年只做日历和文件存在性及字节盘点，行聚合仅测量近一月的融资交易明细与股票生命周期直连。

| 事项 | 设计预算及证据 |
| --- | --- |
| 一次入口数据量 | 近 3 月实际 59 个开市日、236 份 Raw、`13,861,785` 字节。近 3 年 725 日理论对应 `725×4=2,900` 个 Raw 文件位置，实存 2,893 份、`157,326,301` 字节。三份 DG Silver 固定文件分别供日历、生命周期及身份映射使用。三自然年最多 1,096 个自然日，因此四组候选路径至多 4,384 个，开市日数量以实际日历为准。文件大小是磁盘文件总字节，非投影扫描量。 |
| 实测及估算 | 三年 Raw 文件 `stat` 盘点耗时 118.79 毫秒。近 1 月 22 日投影的沪深明细 91,020 条，生命周期连接命中 77,888 条，三次轻量 SQL 分别 59.51、52.78、55.14 毫秒。按样本最大 `59.51×725÷22≈1,961` 毫秒外推，仅估算相同查询形态的明细段。历史分布、其余数据、身份映射、冷读和 HTTP 均须另行测量。 |
| 读取结构 | 两次有界日历查询、一次生成所需路径清单，四组非空 Raw 批次各最多一次主聚合查询，身份映射与生命周期在明细聚合中读取。SQL 尽早按交易日及代码筛选、按日期聚合，Python 只接每日统计结果。验收记录实际读取文件数、扫描行数、SQL 次数和各阶段耗时。 |
| 请求和时间 | 每页一次 API 请求，区间和指标切换零请求。现有本地模块使用 5 秒浏览器窗口，本模块同样把完整响应读取控制在 5 秒内。后端同次查询采用一个 5 秒截止，超时中止 DuckDB。阶段 1 先做近 3 月，再做近 3 年，两者按 §5.1 实测。阶段 3 用浏览器计量真实页面请求、读完响应和完成渲染的时间。 |
| 内存、磁盘与可恢复性 | 明细留在进程内 DuckDB，不把整窗逐证券数据取到 Python，不建立持久表或文件缓存。验收记录高峰内存及 DuckDB 是否发生 spill。测试和诊断临时资源在 `/private/tmp`，正式 Lake 写入、DG 事件及 Tushare 请求均为 0。手动重试最多新增一个同范围请求；计划验收的独立对账另算一次读取。读请求中止后释放连接，可直接重试。 |

### 5.1 阶段 1 的真实 API 性能验收

使用测试仓库已有的 `TestClient` 方式，在本机独立进程装配 App 的两融路由、真实 Biz、Foundation 和 DTO。仅隔离账户依赖，并在验收脚本中把北京当前日期固定为 `2026-12-02`。正式输入仍来自指定 DG 根。三个独立样本都在这次近 3 年响应内，用 §2.3 的数值对账。计时从发起 App 请求到取得完整 HTTP 响应体，鉴权替身之外包含装配后的实际查询和序列化，浏览器及实际账户链路留到阶段 3。

| 场景 | 执行方法 | 判定 |
| --- | --- | --- |
| 进程首次读取 | 分别新起独立进程，各发一次 `window=overview`、`window=history`。进程启动单列，应用启动后开始请求计时。保留操作系统自然文件缓存，记录为进程首次读取。 | 两个请求均成功，在 5 秒内取得完整响应，各窗口日期集合和可计算字段正确。 |
| 同进程重复读取 | 在各上一步进程内按同一日期和窗口再发一次。 | 两请求均在 5 秒内，比较同窗口的日期、五项值和状态，结果一致。`requestId` 独立检查。 |
| 两页并发 | 在一个独立进程内同时发一个 `overview` 和一个 `history`。并发数来自首页与详情各一请求。分别计时和核对结果。 | 每个响应均在 5 秒内并与独立请求一致，退出后连接释放。 |

三个场景各覆盖两个窗口，合计六次 App 请求。以既有清单计算，共 `3 × (236 + 2,893) = 9,387` 次 Raw 文件访问机会，涉及文件体量合计约 514 MB，实际投影读取量以测量为准。四次串行读取与一组两路并发均达标时，请求计时预算合计 25 秒，进程启动、清理和独立样本对账分别计时。任一请求超时或结果不一致，记录失败发生在目录、文件、SQL 或响应的哪一步，排除明确的临时故障后只复验受影响的场景。一个场景复验最多再发同形态的一个或一对请求。六次测量是阶段验收样本，报告逐次耗时和最大值。实测全部通过后才能进入前端阶段。

## 6. 验收和编码门禁

| 编号 | 范围与通过条件 |
| --- | --- |
| A1 范围和授权 | 当前设计与 Figma 经用户确认后再改代码。阶段 1 测试用临时 Parquet，核对非本地 API 返回 404、错误 Lake 根拒绝读取、鉴权通过前无业务查询。正式 DG 仅作有界只读核验。阶段 2 单独验证普通构建无入口、非本地详情深链接返回 404。 |
| A2 计算与字段 | 以 §2.3 的独立证据和可手算夹具校验字段、单位和分子分母。正向覆盖有效零、ETF 仍计入汇总余额、沪深 A 股资格、旧码映射、曾上市后退市和同日完整数据。反例覆盖 ETF、B 股和北交所不得进入股票明细分子；沪市亿元/深市元混淆、使用股票总计、重算两融余额代替 `rzrqye`、日期错位、重复股票、空分母和跨天补值必须被用例识别。 |
| A3 日期和缺数 | 覆盖周一、节后、周末和月末边界。以真实 DG 样本 2023-12-15 测余额保留和比例断点。隔离覆盖目标日缺一类市场但有旧快照、目标日恢复、窗口有值但始终无完整快照、窗口全空和文件损坏。验证历史缺口不影响最新齐全快照。 |
| A4 本地 API | 以真 App 路由、临时合同 Parquet、隔离鉴权执行 DTO 和错误用例，核对 `window` 白名单、HTTP 状态、关键数字、日期和时限。真实 DG 响应核对 2026-11-27 的五项、2023-12-14 的旧代码、2023-12-15 的缺口，并确认休市日 2026-11-28 未生成点。 |
| A5 浏览器 | 本地构建依 Figma 核对 1600px 桌面左半栏、两入口、全部五项、图下无重复读数、四图及选中状态。验证旧快照日期提示、无快照显示 `—` 且保留曲线、两条比例的图例、共用日期读数、空点断线、交互零新增请求、首次失败后点重试恢复、退出取消请求。普通构建和现有市场总览、财势探查回归。 |
| A6 性能 | 阶段 1 按 §5.1 完成两种窗口六次真实本地 API 只读验收，记录文件、SQL、耗时、内存和响应大小。阶段 3 用真实本地服务在浏览器计量完成状态。两阶段均检查外部数据请求、失败自动重试、Dagster 作业和事件更新次数为零。 |

| Wealth 交付检查项 | 本模块实现或验收落点 |
| --- | --- |
| 2.1、2.6 交付事实与同步 | 确认稿、开发方案、LLD 和用例按 A1、A4、A5 对齐，变更同轮维护。 |
| 2.2、2.4、2.8 事实、显示与契约 | §2–3、A2 和 A4 固定来源、字段、空值和单位，前端只格式化。 |
| 2.3、2.5、2.7 状态、交互和模块切换 | §3–4、A3–A5 检查等待、失败、重试及本地入口。 |
| 2.9、2.13–2.16 图表、刻度与标签 | §4、A5 检查长金额、百分号、两线同轴、真实零值、缺数断点及删除重复读数。图稿刻度为示例，数据范围决定实际刻度。 |
| 2.10、2.17 预算与真实链路 | §5、A4/A6 给出实际独立样本、隔离及真源读回和整页基线。 |
| 2.11、2.12、2.18 配置与矩阵 | 本模块使用现有运行环境和正式 Lake 根，不使用策略中心。此矩阵及方案 §6 覆盖对应规则，无模块级例外。 |

### 6.1 执行入口和阶段 1 通过标准

阶段 1 测试文件为拟新增的 `tests/web/test_wealth_market_margin_api.py`。它以 App 的 `_include_local_market_margin` 装配真路由，通过临时 Parquet 和账户依赖替身覆盖 A1–A4。需要断言 `window`、`status`、`targetTradeDate`、`rangeStarts`、`snapshot`、`points`、五个指标字段以及错误响应的 `code/message/request_id`。新增用例和既有本地 ETF 路由回归通过后，执行 §5.1 的单独只读验收脚本。该脚本在阶段 1 写到任务临时目录，复用正式路由的装配方式，入口与参数如下。验收过程记录 HTTP 状态、数量和计时，不输出明细数据或凭证。

```bash
# 从仓库根执行。market_margin_audit_dir 指向阶段 1 在 /private/tmp 下创建的任务目录。
GOLDENSHARE_ENV_FILE="$market_margin_audit_dir/absent.env" \
PYTHONPATH="$PWD/packages/technical_indicators/src:$PWD" PYTHONDONTWRITEBYTECODE=1 \
.venv/bin/python -B -m pytest -q -p no:cacheprovider --basetemp "$market_margin_audit_dir/pytest" \
  tests/web/test_wealth_market_margin_api.py \
  tests/web/test_wealth_market_etf_activity_api.py \
  tests/web/test_wealth_market_major_etf_monitor_api.py

GOLDENSHARE_ENV_FILE="$market_margin_audit_dir/absent.env" \
PYTHONPATH="$PWD/packages/technical_indicators/src:$PWD" \
.venv/bin/python -B "$market_margin_audit_dir/audit_local_market_margin.py" \
  --lake-root /Volumes/datasource/data_lake --shanghai-today 2026-12-02
```

两条命令通过现有技术指标源码路径满足 Web 装配的间接依赖，沿用本地启动脚本的源码加载方式。环境文件指向任务目录里的不存在路径，并显式传入测试设置，避免加载本机业务配置。第一条命令仅使用临时资源。第二条命令只在阶段 1 的有界只读验收时运行，保持四个 Raw 和三个 Silver 的路径限定。阶段 1 通过条件是隔离路由与现有回归全部通过、三个样本与 §2.3 一致、两种窗口六次真实响应都在 5 秒内。验证超时与重试时，在隔离用例注入中止条件，正式样本只按 §5.1 必要复验。阶段 1 的变更只覆盖本地配置、读者、Biz 查询/DTO、API 装配和后端测试。页面路由和前端留到阶段 2。

阶段 2 的前端回归执行以下命令，并验证普通构建入口和非本地详情深链接。详情、首页和财势探查用例分别覆盖快照与走势、指标切换与导航，以及快捷入口顺序。阶段 3 再按 A5 接真实本地服务验收。

```bash
npm --prefix wealth run typecheck
npm --prefix wealth run test -- src/pages/market-overview/MarketOverviewPage.test.tsx \
  src/pages/wealth-exploration/MarketMarginPage.test.tsx \
  src/pages/wealth-exploration/WealthExplorationLandingPage.test.tsx src/app/routes/routerState.test.ts
# market_margin_audit_dir 指向本阶段任务目录。
npm --prefix wealth run build -- --outDir "$market_margin_audit_dir/dist-default"
npm --prefix wealth run build -- --mode local-dg --outDir "$market_margin_audit_dir/dist-local"
```

回退时同一版本撤回两个前端入口和模块接口注册，重启本地 Web 按既有流程生效。数据文件、DG 事件及现有行情模块无需恢复。

## 7. 阶段 1 验收记录

2026-12-02，阶段 1 本地后端通过验收。现行 App 装配只在明确的 `dev/local` 环境挂载 `GET /api/v1/wealth/market/market-margin`，Biz 负责聚合与状态，Foundation 只读正式 DG 路径和执行绑定 SQL。临时 Parquet 真路由测试、既有两条本地 ETF 路由回归和子系统依赖边界检查共 89 项通过，修改的后端代码与测试通过 Ruff。正式 API 以隔离账户依赖和固定北京日期运行，业务路由、查询、DTO 和 DG 文件均为真实链路。正式 Lake 数据、DG 调度和事件均无写入，页面浏览器验收留到阶段 3。

首轮近 3 月返回五项指标，三年读取在 5 秒截止时返回 503。对单日文件的 DuckDB 执行计划发现，明细关联使用 3 个 `BLOCKWISE_NL_JOIN`。SQL 将无结束日期规范为无穷日期，先做直接匹配，仅对未直接命中的记录查历史映射。复查计划中这 3 个连接均变成 `HASH_JOIN`，原证券日期有效期、直接匹配优先和冲突规则不变。近 3 月首次请求中，明细段由 3,418.18 毫秒降至 111.25 毫秒。修正后重新执行三个场景，全部取得 HTTP 200，重复和并发的业务字段与首次结果一致。

| 窗口 | 交易日 / Raw 文件 | 进程首次 / 同进程重复 / 两页并发 | 响应大小 |
| --- | --- | --- | --- |
| 近 3 月 | 59 日 / 236 份 | 609.36 / 156.50 / 545.55 毫秒 | 16,168 字节 |
| 近 3 年 | 725 日 / 2,893 份 | 2,387.32 / 1,551.25 / 1,852.42 毫秒 | 192,999 字节 |

每次请求有 2 次日历查询和 4 次数据聚合。近 3 月和近 3 年明细聚合分别读入 263,739 和 2,992,127 行的有效分区数据，沪深明细中未匹配当日股票身份的分别有 34,701、309,770 行，未进入融资买入分子。三年独立验收进程峰值 RSS 为 1,500.59 MiB，双路并发验收进程为 1,087.16 MiB，均含 App 基础开销。DuckDB 禁用临时落盘，六次均完成。两个窗口的快照日都是 2026-12-01。近 3 月五项齐全，近 3 年两项余额无缺失且三项比例在 7 个深圳缺报日为 `null`。2026-11-27 五项指标、2023-12-14 旧代码占比与 2023-12-15 缺口均匹配 §2.3，2026-11-28 未生成点。阶段 1 后端验收条件全部满足。

## 8. 阶段 2 验收记录

2026-12-02，市场总览左半栏和财势探查第四个快捷入口已接入。首页默认显示近 3 月融资余额走势，五项指标取同一快照。切换指标和区间使用本次响应，完整走势入口携带所选指标。详情默认显示近 3 年，四图共享交易日和指向日期。两幅金额图各用自己的轴，两条余额占比同轴。首页图下只保留横轴，悬停时才显示对应日期和读数。

| 审计项 | 验收证据 |
| --- | --- |
| 入口和环境 | 普通构建及 `local-dg` 构建均通过。直接执行两个构建的应用代码，普通构建无首页卡片、快捷入口和两融请求。Web 路由测试确认非本地详情深链接返回 404，本地和开发环境交给 Wealth 页面。 |
| 状态与请求 | 页面测试覆盖五项值及单位、合法的零、空快照、旧快照提示、比例缺值断线、指标与区间切换、四图日期同步、失败手动重试、5 秒超时和离开取消。每个入口首次只发一次两融请求。 |
| 正式 DG 数据进入页面 | 测试进程使用实际本地 API 路由，将北京日期固定在 12 月 2 日并隔离账户依赖。近 3 月返回 59 个交易日，用时 0.595 秒，状态为 `ready`。近 3 年返回 725 个交易日，最后一次用时 1.933 秒，状态为 `partial`。两份快照都是 2026-12-01。将真实 HTTP 响应体在客户端请求边界回放给构建后的应用，验证两个页面、从首页进入时的指标选中、各窗口仅请求一次、7 个比例缺口和 2023-12-15 四图同步读数。 |

Wealth 全量测试 1,776 项通过，两融和 ETF Web 接口、子系统依赖回归合计 46 项通过。TypeScript、Ruff 和文档完整性检查均通过。正式读取只访问方案限定的 DG 数据。阶段 2 的构建验证在隔离 DOM 中执行。本机部署后的页面确认和实测证据见第 10 节。

## 9. 深市分母缺报与零值修复

2026-12-02，管理员批准使用同日深交所官网「证券类别统计」补齐 9 个已核验日期。正式数据来源与发布合同见[深圳市场每日交易概况 Raw LLD 第 13 节](../../../../lake_console/docs/design/dagster-sz-daily-info-raw-low-level-design-v1.md#13-深交所官网证券类别统计补录)。

- `market_margin_sql.py` 分别核对深市主板 A 股、创业板 A 股流通市值和成交额。每项分母只有两个板块的值都大于零时才可使用。融资融券余额字段的合法零按已有合同处理。
- `MarketMarginLakeReader` 只为有无效分母的交易日查找 DG 的同日官网分区，汇总只读正式 Parquet。一次最多新增一条批量 SQL，现有五秒请求上限不变。官网两板块分母取元值，正常 Tushare 分母优先，各分母独立选取，避免一个字段缺数影响其他有效比例。暂无有效同日分母时继续返回比例缺口。
- 9 个批准日中当前三年窗口包括 7 个原缺报点及 2026-05-12 的零值尖峰。2026-05-12 预期融资余额占比、两融余额占比、融资买入占比分别为 `2.602784%`、`2.622048%`、`9.501183%`。两项余额沿用原来源。隔离验证无官网分区时的尖峰消除、官网补入后的读数、正常 Tushare 优先及相邻交易日结果一致。正式验收在补录发布后对 9 个目标日和相邻正常日只读对账。

隔离验收在独立 Lake 使用官网作业实际产出的报表分区和 9 个日期的 DG 对照输入。9 日的三项比例逐日与官网独立复算一致，抽验 2026-05-11、2026-05-13 的全字段结果相同。两融 Web 路由回归 26 项通过。

2026-12-02 正式发布后，本机运行中的两融历史接口返回 HTTP 200、`ready`、725 个开市日，三个比例无空点。原 7 个断点逐日读回，2026-05-12 的三项比例为 2.602784%、2.622048%、9.501183%，5 月 11 日和 13 日的读数与补录前一致。另以实际 App 路由、隔离账户及固定北京日期读回正式 DG，三年请求 2.716 秒，2022-02-07 通过当时的概览窗口独立验收，请求 0.184 秒。[正式补录运行](http://127.0.0.1:3000/runs/5ded7d25-aa9c-497e-a51d-b0abd4dcbc0f)

管理员查看三年走势后确认，2026-05-12 的尖峰已修正，原有 7 个断点已恢复。正式补录与页面验收完成。

## 10. 本机交付收尾

- **页面。** 管理员已验收本地界面，并在正式补录发布后复看三年走势，确认 2026-05-12 的尖峰和原有 7 个断点均已修复。区间切换、单次请求和缺数状态的自动化证据见第 8 节。
- **接口。** 收尾时并行请求本机的概览和历史接口，各返回 HTTP 200 和 `ready`，快照日均为 2026-12-01。概览 59 个开市日，用时 0.637 秒。历史 725 个开市日，用时 2.843 秒。两个窗口的三项比例均无空点。耗时为在本机取得完整 HTTP 响应的时间，浏览器渲染耗时未单独记录。
- **正式数据。** 9 日补录及检查均已通过，运行和逐日对账见 [DG 验收记录](../../../../lake_console/docs/design/dagster-sz-daily-info-raw-low-level-design-v1.md#13-深交所官网证券类别统计补录)。2022-02-07 的独立读回见第 9 节。
