# 财势探查｜主要ETF（国家队）净申赎监测 LLD v1

**第 1 阶段本机后端与 API 已完成并通过独立审计，待管理员确认。** [配套方案及已评审 Figma](./major-etf-monitor-net-subscription-product-plan-v1.md#2-已通过评审的-figma)定义新增功能。原成交额及行情字段的已验收规则见[原 LLD](./major-etf-monitor-low-level-design-v1.md)。本阶段实际结果见[§8](#major-etf-net-subscription-phase-1-audit)。

## 1. 代码落点和读写边界

| 位置 | 本次改动或复用 |
| --- | --- |
| App | 复用 `src/app/api/v1/router.py` 的 `_include_local_etf_activity`、`require_quote_access`、现有异常工厂及 `no-store`。`APP_ENV` 须显式为 `dev` 或 `local`，`GOLDENSHARE_LAKE_ROOT` 解析后只接受 `/Volumes/datasource/data_lake`。保留现行 Wealth 本地构建入口。非本地返回 404。 |
| Foundation | `src/foundation/clients/local_lake/etf_daily_reader.py` 的 `EtfDailyLakeReader` 增加 ETF 份额规模正式分区路径枚举，复用文件类型、路径约束和截止时间的已有做法。批量读复用 `query_parquet` 的字段、类型、根目录和读取截止检查。日历复用该 reader 已装配的 `LakeTradeCalendarReader.range_rows`。此层不决定 ETF 名单、方向和加总。 |
| Biz | `src/biz/queries/wealth/market/major_etf_monitor/major_etf_monitor_query.py` 编排原行情查询和同目录 `major_etf_net_subscription_query.py` 的份额查询，两者复用唯一的有序 `_WATCH_CODES` 及 `months_before`。份额 SQL 与 DTO 负责缺数、覆盖、汇总和表格合并。人工核实的份额单位变更登记在同目录 `share_unit_events.py`，随应用版本生效。 |
| HTTP | `src/biz/api/wealth/market/major_etf_monitor.py` 的 `get_major_etf_monitor` 复用现有路由和北京时间入参。扩展 `src/biz/schemas/wealth/market/major_etf_monitor.py` 中现有响应。 |
| Wealth | `wealth/src/features/wealth-exploration/major-etf-monitor/` 下的 API 类型、`useMajorEtfMonitor`、`MajorEtfMonitor`、`MajorEtfTurnoverChart`、`MajorEtfQuotes` 配套迁移。新增同模块净申购图和金额 formatter。切换状态由 `MajorEtfMonitor` 管理。上方全市场图表共享组件的默认高度、刻度和交互维持原行为。 |

CodeGraph 用 `codegraph_explore` 核对了 App 装配、Biz API/query/DTO、Foundation 本地 reader 和 Wealth 的请求、图表及表格消费者，再以当前代码、接口用例和页面用例核对结果。交付时同步更新本模块的全部已知消费者。调用不跨到 Ops、其他产品域或 Prod，DG 只读正式文件及现有 ETF 基础信息引用所需的本机 GraphQL。股票或基金的其他运营 API、Tushare、Prod 数据库、ClickHouse、远程配置、DG staging、Dagster 写操作均不进入业务链路。

## 2. 数据来源与查询步骤

以下路径以正式 Lake 根为相对基准。

| 数据 | 具体路径和投影 |
| --- | --- |
| ETF 日线 | `silver/quote/etf_daily/trade_date=YYYY-MM-DD/part-000.parquet`。沿用原 `trade_date DATE`、`ts_code VARCHAR`、`amount/close/pct_chg DOUBLE`。成交额的源单位千元，乘 1,000 转元。 |
| ETF 基础信息 | `silver/basic/etf_basic/snapshot_id=<hash>/part-000.parquet`。现有一次本机 `silver_etf_daily` 同日只读引用，校验正式日线路径及 ETF 基础信息地址。名称依次采用去空白的 `csname`、`extname`、`cname`。 |
| ETF 份额规模 | `raw/tushare/etf_share_size/trade_date=YYYY-MM-DD/part-000.parquet`。只读取 `trade_date VARCHAR`（源 `YYYYMMDD`）、`ts_code VARCHAR`、`total_share DECIMAL(24,6)`（万份）、`nav DECIMAL(18,8)`（元/份）。用文件清单关联目录日期，显式将源日期严格解析为 `DATE` 并核对两者一致。保留原 DG Raw 八列合同。 |
| 沪深 A 股交易日历 | `silver/calendar/trade_calendar/full/part-000.parquet`。投影 `exchange`、`trade_date`、`is_open`、`pretrade_date`。按 `SSE` 取所需区间。开市日位置及前值关系以此为准。 |

1. 请求入场后使用现有 `monotonic()` 截止时间，先走原行情查询。行情日 `Q` 为北京时间 `today` 及以前的最新正式 ETF 日线分区，原成交额和行情仍按[原 LLD §2](./major-etf-monitor-low-level-design-v1.md#2-后端读取聚合与异常)。原失败保留 HTTP 503。成功结果继续在同次请求读取份额。
2. 枚举份额正式文件路径元数据，仅认规范日期目录中的正式普通文件，并核对真实路径在正式份额目录内。份额数据日 `T` 取 `today` 及以前的最新正式分区。可读目录无合格文件得到 `empty`。目录不可访问或来源无效得到 `unavailable`。不使用 `Q` 给 `T` 加上限，也不从历史倒找覆盖 14 只的日期。份额文件已由 DG 逐文件原子提升，页面不查日更游标或再触发生产检查。
3. 按 `months_before(T, 3)..T` 读日历，校验窗口日历覆盖及 `T` 为开市日，取得开市日集合 `D`。每个 `t` 按日历 `pretrade_date` 确定 `P(t)`，核对窗口内相邻开市日的前值关系，并核对首日前值早于首日。批量输入路径只包含 `D ∪ {P(t) | t ∈ D}` 中存在的正式文件，即窗口内开市日文件和最多一个窗口前文件。若首日缺前值文件，保留该日位置并按缺数处理。另返回 `months_before(T, 1)` 供前端截取。
4. DuckDB 关闭 Hive 分区推断，批量扫所选文件一次。先对固定 14 个 `ts_code` 过滤，再按文件日和代码统计有效记录。同键重复或目标记录源日期无法解析、与文件日不符时，该键在对应分区不可用，并记录内部原因。校验源日期后才允许参与匹配。以 `D × 固定名单` 为左表，对同一批筛选后的份额记录分别关联当日和 `P(t)`。开市日缺文件、缺代码及重复业务键保留在预期网格中，名单外记录不参与计算。
5. 当日及前一交易日的唯一总份额均有效且为正时，求原精度份额差。只要当前有效且为正的 `nav` 存在，就用当日净值折算金额，前一交易日净值无需参与。若命中 §2.1 已确认的同代码、同跨新旧单位交易日，置空该日差和金额。先用十进制算 `(total_share[t] - total_share[P(t)]) × nav[t]`（万元），汇总仍用十进制，映射响应前再乘 10,000 转元。金额及份额方向均按未舍入的结果判断；溢出或无法表示有限金额按来源错误处理，不能截断为零。
6. 按 `t` 聚合。计算 `amountCoverageCount`、`shareChangeCoverageCount`，以及正、负、零份额差的只数。金额覆盖等于 14 才生成当日合计。按日历从 `D` 选最后最多 5 天，有整组合计的天数等于 5 才生成累计。右表在服务端按 `tsCode` 合并 `T` 各只金额和原行情，使用一次固定顺序输出。前端无需关联记录或从柱图重新计算。

并发和重试依赖 DG 已发布文件的逐文件原子替换。一次请求固定所选日期及路径并使用同一份经筛选的 Raw 输入计算全部日差；行情文件和份额文件允许各自发布。读取前已看到的路径在请求期间丢失、损坏或字段类型不符属于读取失败。手动重试重新定位源并使用新的截止时间，无续跑状态或写入。

### 2.1 每日筛查与公告复核

每日筛查在 DG 发布新的 ETF 份额交易日后独立进行。输入为已发布交易日 `t`、日历前一交易日 `P(t)` 和同一份固定 14 只名单。只读这两日的份额规模字段。两天的 `total_share` 与 `nav` 都须为唯一、有效、正值，才计算筛查比值。缺输入时记录无法比较的原因，无筛查结果。净申购额计算依然只需当日净值，按 §2 的规则执行。

| 筛查量 | 计算和用途 |
| --- | --- |
| 份额和净值的相对变化 | `total_share[t] / total_share[P(t)]`、`nav[t] / nav[P(t)]`。判断是否有明显的反向变化，允许非整数折算比例。 |
| 估算规模相对变化 | 两个比值相乘，等于两日 `total_share × nav` 的比。份额和净值明显反向且相互抵消、估算规模只小幅波动时，记录疑似拆分或折算。 |
| 辅助证据 | 在可用时读取 `silver/quote/etf_adj_factor/trade_date=YYYY-MM-DD/part-000.parquet` 的 `ts_code`、`trade_date`、`adj_factor`。对照前一、当前和后一开市日已经发布的因子。后一开市日尚无数据时先保留疑似，之后可补证据。是否同日变化不作为筛查条件。 |

待复核记录包含 ETF 代码、两个交易日、两天的源份额和净值、各变化比值，以及可用的复权因子及对应日期。待复核时页面按日常公式计算。人工用基金公司或交易所正式公告确认事件，再根据 DG 的份额序列确定跨单位比较日。确认记录以 `(ts_code, share_unit_change_trade_date)` 为键，保留公告链接和公告明确的办理日或除权日作为证据，计算键使用 DG 首次采用新单位的交易日。只有匹配确认记录才产生 `shareUnitChange`，该只不计方向和金额，下一对同单位日恢复。查询和每日自动筛查均不请求外网或 Prod。

筛查阈值用确认拆分样本、固定 14 只在验收窗中的历史大额变动及常规样本校准，记录命中、漏报和误报，未实测前不设固定值。`512810.SH` 作为名单外已确认样本，验收应发现 2025-06-20 的份额单位跳变，因子证据在 06-23 才出现。只发生份额大增、净值近乎持平且估算规模同步增大的样本不应仅凭份额幅度报疑似。独立的日筛查运行入口和待复核记录的存放方式在本步实施前细化。筛查和人工复核均独立于页面请求。

## 3. HTTP 契约和状态

`GET /api/v1/wealth/market/major-etf-monitor`，沿用本地路由、现有请求参数、行情鉴权和 `Cache-Control: no-store`。一次请求返回原成交额趋势、净申购趋势、摘要和完整表格。退出页面可取消请求，区间切换只截取已有响应。现有 `tradeDate`、`oneMonthStartDate` 和 `trend` 保持原行情语义。

| 字段 | 类型及口径 |
| --- | --- |
| 根 `status` | `ready / empty`。原行情或本次份额任一得到可展示结果即 `ready`。份额 `unavailable` 且原行情为空时根可为 `empty`，按子对象状态分别渲染。 |
| `quotes[]` | 沿用 `tsCode`、`name`、`closePrice`、`priceChangePct`、`amountYuan`，增加下述两字段。存在任一最新行情记录，或 `netSubscription.status=ready`，按固定顺序返回 14 行。只有份额时统一补齐固定代码，原行情字段为 `null`。若已取得有效基础信息快照则用其名称，否则名称为 `null`。两侧均无可用行时为 `[]`。 |
| `quotes[].netSubscriptionAmountYuan` | 有限 JSON 数字（元）或 `null`。使用 `T` 的单只结果。正、负、零有各自含义。 |
| `quotes[].netSubscriptionMissingReason` | `shareUnavailable / navUnavailable / shareUnitChange` 或 `null`。分别表示份额输入不能计算、当日单位净值不能计算、已确认计量单位变化。计量单位变更优先于份额缺数，份额缺数优先于净值缺数。有金额或整个份额来源为空／失败时为 `null`。 |
| `netSubscription.status` | `ready / empty / unavailable`。能读取并校验份额日期、日历和文件合同即 `ready`，同时允许组金额全缺。可读正式目录无已发布份额为 `empty`。路径、文件、日历、schema 或计算失败为 `unavailable`。 |
| `netSubscription.shareTradeDate`、`netSubscription.oneMonthStartDate` | `ready` 时分别为 `T` 和 `months_before(T, 1)`，ISO 日期字符串 `YYYY-MM-DD`。其余状态均为 `null`。 |
| `netSubscription.trend[]` | `ready` 时按 3 个月窗口内开市日升序。每项为 `tradeDate`、`netSubscriptionAmountYuan`、`amountCoverageCount`、`shareChangeCoverageCount`、`subscriptionCount`、`redemptionCount`、`unchangedCount`。金额为元的有限数或 `null`。只数为 0–14 的整数，三个方向只数之和等于 `shareChangeCoverageCount`。其余状态为 `[]`。 |
| `netSubscription.latest` | `ready` 时包含 `T` 的上述同型交易日数据，并附 `fiveTradeDayNetSubscriptionAmountYuan`（有限数或 `null`）和 `fiveTradeDayCoverageCount`（0–5）。其他状态为 `null`。 |

真实样本的字段节选，单位为元。受控缺净值样本中，`latest.netSubscriptionAmountYuan` 和 `fiveTradeDayNetSubscriptionAmountYuan` 均为 `null`，`amountCoverageCount=13`、`shareChangeCoverageCount=14`、`fiveTradeDayCoverageCount=4`。三项方向只数仍为 3、11、0。

```json
{
  "tradeDate": "2026-12-01",
  "oneMonthStartDate": "2026-11-01",
  "netSubscription": {
    "status": "ready",
    "shareTradeDate": "2026-11-30",
    "oneMonthStartDate": "2026-10-30",
    "latest": {
      "tradeDate": "2026-11-30",
      "netSubscriptionAmountYuan": -14332370320,
      "amountCoverageCount": 14,
      "shareChangeCoverageCount": 14,
      "subscriptionCount": 3,
      "redemptionCount": 11,
      "unchangedCount": 0,
      "fiveTradeDayNetSubscriptionAmountYuan": 68002639790,
      "fiveTradeDayCoverageCount": 5
    }
  }
}
```

源错误与空状态的可见区别：

| 状态 | 服务端和前端处理 |
| --- | --- |
| 初次加载／重试中 | 复用现有模块请求生命周期和表格骨架，骨架对齐六列。图表等待真实结果。 |
| 份额未发布／已发布且部分缺数 | 前者显示「暂无可用的ETF份额数据」、份额日期及新增列为「—」。后者保留实际份额日、有效只数与单只结果。历史缺数日保留悬停范围并报告「合计缺失」及覆盖。 |
| 份额读取失败 | 原行情成功读出时，份额子对象为 `unavailable`。显示「净申购额暂不可读取」与模块内一次重试入口。后台仅捕获明确的读取、合同或截止异常，日志按请求 ID 记录阶段、日期、异常类型、耗时和覆盖情况。UI 无文件路径或底层异常。 |
| 原行情来源失败／客户端请求失败或超时 | 原来源仍用 [MAJOR_ETF_MONITOR_SOURCE_UNAVAILABLE](../../system/exception-code-registry.md#major-etf-monitor-local-api) 的 HTTP 503。全请求出错或 5 秒内未完成时沿用现有模块错误、超时和重试。若份额读取耗尽整体预算，客户端也可能先进入超时态。无需新增异常码。 |

## 4. 桌面实现

- 1600 px Figma 基准中模块左右宽约 680／872 px，同高 448 px，间距 12 px。左侧保留原成交额标题、蓝色序列和可读数交互，新增下方净申购图及摘要。两图的水平绘图区边界对齐，数据日期和纵轴各自独立，无跨图强制对齐日或同步读数。
- 默认 1 个月，共用原区间控件。成交额用根 `oneMonthStartDate` 截取，净申购用其子对象 `oneMonthStartDate` 截取。3 个月展示对应完整序列。任一序列有可浏览日期时可切换，两边均不可浏览时停用。摘要和右表不随区间改变，表体 DOM 与滚动位置保留。悬停离开清除临时读数，已选日期出界时清除。保留原图键盘方向键，并让净申购图区支持键盘按开市日读取相同内容。
- 成交额沿用非负轴。净申购图纵轴覆盖 3 个月有效值和零，两种区间沿用同一净申购轴域。正值上方红柱，负值下方绿柱。图稿刻度为样本示意，真实值超出示例时扩展纵轴，避免裁切。全零使用含零的可用轴域，零以零线上的中性标记表示。缺值留空并可读日期、覆盖和缺失状态。轴标签 `MM-DD`，提示层日期 `YYYY-MM-DD`，在绘图区边缘避让。
- 右侧标题下用「行情日」「份额数据日」独立标注，日期分别来自 `tradeDate` 和 `netSubscription.shareTradeDate`。若没有任何当日行情行（收盘价全部为空），「行情日」显示「—」，原成交额历史仍按其原日期展示。表头高度 32 px，表内 34 px 行高和 340 px 滚动视窗，参考表宽 848 px，六列宽度 120／255／97／100／118／158 px。前两列左对齐，数值右对齐，沿用原表头与单条行线。价格保留三位小数，净申购额与成交额换算亿元后保留两位。新列和摘要采用集中格式化，非零按原数值符号上色，有效零 `0.00`，缺值「—」。有单只缺失原因时在该格读数提示及无障碍文本中说明。
- 摘要显示原型中的当日、近 5 个交易日累计、净申购／净赎回／持平及金额覆盖。金额覆盖和份额变化覆盖的分母固定 14。近 5 天合计缺失时显示有效天数；历史读数使用该日覆盖和只数。估算说明沿用图稿，用「按份额变化和当日单位净值估算」。示例稿的「示例」字样仅用于评审画板。

## 5. 性能、续用与回退

| 环节 | 预算和判定 |
| --- | --- |
| 一次初始请求 | 保留 1 次模块请求。原行情一批 ETF 日线、至多 1 次同日快照引用和 1 个快照。连续 3 个自然月日期差最多 92 天，含两端理论最多 93 个日期，故行情至多 93 个分区和 14 只对应的 1,302 个合规对象日。 |
| 份额新增读取 | 分区枚举仅文件系统元数据。每次最多 1 次有界 SSE 日历读取、1 次份额批量投影和聚合。最多 93 个窗口日期位置加 1 个前值文件，所以最多 94 个份额分区、1,316 个合规份额对象日。响应至多 93 个净申购点和 14 行表格。数字是日期上限及合规对象行数，实际扫描字节与异常重复行需测量。 |
| 既有预算 | 保留后端 5 秒共享读取截止和客户端 5 秒请求及响应体时限。历史只读独立对账选到 61 个份额文件、854 条目标记录，日历与份额/行情复核脚本本机约 0.42 秒，未经过 Web、认证和浏览器。原行情参考耗时见原方案 §5。阶段 1 记录目录、日历、文件校验、SQL、形成响应的实际时间和字节；阶段 3 以同时载入两模块、显示结果在现有客户端时限内为通过条件。 |
| 取消、重试和复核 | 切换请求数为 0。每次手动重试最多增加 1 次同范围查询，并重新取日与截止时间。页面退出和超时中止客户端处理；后端继续受原截止约束。页面请求无后台任务、自动补数或写盘；故障结束后从一次新请求开始。验收另付一次同窗独立复算和正式 API 请求的读开销。 |
| 独立每日筛查 | 每个目标交易日比较两份相邻份额文件，固定 14 只对应至多 28 条有效源记录。辅助复核最多读三个相邻开市日的复权因子文件，对应至多 42 条有效源记录。两项数字按完备的业务键计，实际文件字节和耗时须在该步实施时测量。补查复权因子使用同一候选日期，筛查不占页面的 5 秒请求预算。 |
| 回退 | 本次增量后端与 Wealth 消费者按同一版本回退，恢复五列表和原 DTO。原本地模式、认证和 DG 数据文件不需迁移或恢复。 |

## 6. 验收用例与开工检查

| 编号 | 验收与通过标准 |
| --- | --- |
| A1 日期和真数据 | 以原型快照复核 2026-08-30 至 11-30 的自然月边界，60 个开市日和 08-28 前值，1 个月从 10-30 起有 22 个开市日。验证月末、跨年、周末、休市、当日及未来分区以及 `Q=T`、`Q>T`、`T>Q` 两个窗口。最新发布仅覆盖 13 只时仍展示该日。 |
| A2 固定名单和计算 | 独立复算 14 只与所有自然月开市日。插入名单外代码且数值极大，结果保持一致。2026-11-30 的 `510300.SH` 总份额从 5,763,738.77 变为 5,566,368.77 万份，乘当日净值 4.1920，得 −8,273,750,400 元，显示 −82.74 亿元。整组 −143.32 亿元、近 5 日 +680.03 亿元、方向 3／11／0。10-29 历史日 +108.80 亿元且方向 6／8／0。验证逐只先算后加、持平、非零舍入到零以及组金额恰为零的区别。 |
| A3 缺值和事件 | 临时 Parquet 覆盖缺当日、缺前日、缺整日、重复键、源／分区日期错误、无效总份额、净值空或为零、整窗无可计算金额。前一交易日仅缺净值时，当日仍按有效份额和当日净值计算。验证 Figma 13／14、4／5 天示例，且正常输入、真实大额正负变化仍计算。已确认的拆分日验证仅该只留空，金额及方向覆盖均少一只，整组及受影响的近 5 日累计留空，下一同口径交易日恢复。 |
| A4 真路由与隔离 | 使用既有 `tests/web/test_wealth_market_major_etf_monitor_api.py` 主入口和 DG 合同构造临时 Parquet，通过真实 App 路由、读者、SQL、DTO 校验 §3 全字段和状态，本机认证/GraphQL 测试替身边界显式记录。覆盖无权限、非本地 404、非正式根拒绝、原来源 503、份额损坏仍展示原行情、一次人工重试及路由超时。阻断其他数据源／非循环地址和写操作。另用真实本机文件和已注册 API 做有界对账，按当次实际日期重算，样本推进时保留原型固定样本作为回归。 |
| A5 桌面联调 | 更新 `wealth/src/pages/wealth-exploration/MajorEtfMonitor.test.tsx`，回归 `EtfActivityPage.test.tsx` 和 `wealthApiClient.test.ts` 的同页请求及续期。浏览器用真实本机 API 对照 §3 的两个日期、两条序列、当日、累计、三类只数、金额及份额覆盖、缺数原因和 14 行顺序。实际切换 1→3→1、悬停 10-29／11-30 并用键盘读数、滚到第 14 行再切换，验证表头与滚动保留、请求增量 0、上方模块结果独立。负例用隔离 API 验证缺值、错误、超时和重试。 |
| A6 非本地构建、性能和回退 | 默认构建和 `local-dg` 构建分别核对入口。记录两模块同页首次及重试的分段耗时、状态、文件数和 5 秒时限。验证成套回退后五列表、成交额和共享客户端回归。 |
| A7 疑似筛查及人工确认 | 用方案 §4.1 的已知拆分样本，分别验证复权因子在下一开市日才变化、暂缺因子时仍可出疑似记录。验证普通波动、仅有份额大增和输入无效的反例。复核实际固定名单的历史样本并记录阈值依据。疑似记录不改变 API 金额或方向；同代码确认后只改变 DG 跨单位那一天。核对名单外记录不进正式结果。 |

后端阶段在隔离测试环境使用 `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -p no:cacheprovider tests/web/test_wealth_market_major_etf_monitor_api.py tests/web/test_wealth_market_etf_activity_api.py`。本机依照 `scripts/local-build-and-run.sh` 从仓库加载技术指标包源码。前端阶段使用 `npm --prefix wealth run typecheck`、`npm --prefix wealth run test`，并用 `npm --prefix wealth run build -- --outDir <本任务临时目录>/dist-default` 和 `npm --prefix wealth run build -- --mode local-dg --outDir <本任务临时目录>/dist-local` 验证两种构建。测试数据、报告和输出使用本任务在 `/private/tmp` 的目录。

## 7. 编码门禁矩阵

| [Wealth 通用清单](../../system/module-delivery-checklist-v1.md) | 本模块落点与验收 |
| --- | --- |
| 2.1 交付事实链 | 适用。方案 §2 已批准 Figma，§6 已记录两项确认的技术决定。按阶段确认后实施。 |
| 2.2 后端事实归一 | 适用。§2–3 一处计算、后端合表，A2/A4 核对。 |
| 2.3 状态 | 适用。§3、A3–A5 区分空、缺数、失败和 5 秒超时。 |
| 2.4 显示语义 | 适用。§4、A2/A5 验证正负、真零和缺值。 |
| 2.5 行为过程 | 适用。§4、A5 验证加载、重试、切换、滚动、退出。 |
| 2.6 文档同步 | 适用。交付时同步 Figma 指向、方案、LLD、DTO 示例及测试。 |
| 2.7 模块级交付 | 适用。§1/5、A5/A6 复用现有来源开关，原模块独立、不回退到 mock。 |
| 2.8 契约先行 | 适用。§3 落实原接口一次请求增补；A4/A5 同步覆盖后端和消费者。 |
| 2.9 图表坐标与文案 | 适用。§4、A5 核对零线、各自横轴和图稿文案。 |
| 2.10 计算和传输 | 适用。§2/5、A2/A6/A7 验证查询及筛查范围、真实端到端时限和筛查耗时。 |
| 2.11 策略中心配置 | 不适用。固定名单和事件业务规则随版本评审，无策略中心入口。原环境开关由 A4/A6 验证。 |
| 2.12 通用清单矩阵 | 适用。本节随 LLD review。 |
| 2.13 例外与语义 | 适用。日净申购额有正负号；累计只显示数值，未增加累计图。无须累计坐标例外。A5 覆盖负值、真零及缺值。 |
| 2.14 显式坐标 | 适用。§4 成交额轴从 0 起，净申购轴含 0，A5 验证全零、全负、超出 Figma 示例刻度的有效值。 |
| 2.15 双图和标签 | 标签避让适用，A5 以最长金额和完整日期检查。共用纵轴不适用，两张图上下排列且度量不同。 |
| 2.16 指标卡文案 | 无独立指标卡。摘要按图稿单行呈现并在 A5 核对不截断。 |
| 2.17 核心真实用例 | 适用。§3 字段和 §6 A4/A5 分别走真实 API 与真实页面消费。 |
| 2.18 八项原则 | 全部适用。事实统一 §2/A2，契约 §3/A4，配置 §1/A4/A6，默认 §3–4/A1/A5，排序与筛选 §2/A2/A4，预算 §5/A6，可观测和异常 §3/A4/A6，用户可见结果 §4/A5。 |

**后续验证。** 每日筛查阈值待用真实样本校准。本机整体验收前核对固定名单的适用事件，并以 A5–A7 的实际结果更新验收记录。

<a id="major-etf-net-subscription-phase-1-audit"></a>

## 8. 第 1 阶段独立审计记录

2026-12-02，用实际 App 路由注册方式在进程内请求本机接口。使用正式 DG Parquet 和真实的同日 DG ETF 基础信息引用。在本次验证中隔离账户数据库，网络访问限制为本机 `127.0.0.1:3000`，两次请求各读取一次同日元数据。用独立 DuckDB 读取和 Python 十进制公式计算预期，逐项比对返回数据。

| 项目 | 实测及结论 |
| --- | --- |
| A1 日期与路径范围 | 行情日 2026-12-01，1 个月起日 11-01。份额日 2026-11-30，1 个月起日 10-30 共 22 个开市日，3 个月共 60 个开市日、854 条名单内原始行（含 08-28 的前值基准）。实测查询打开 61 个份额文件、60 个日线文件、1 个 ETF 基础信息文件及 1 份交易日历。份额文件体积合计 4,460,065 字节，日线与基础信息文件体积合计 3,326,079 字节。行情与份额日期各自取值。 |
| A2 固定名单与数字 | 60 个净申购点（840 个单只日差）、60 个成交额点以及 14 行最新数据逐项一致。11-30 当日 −143.32 亿元，近 5 个交易日 +680.03 亿元，申购／赎回／持平 3／11／0，金额和份额变化均覆盖 14／14。10-29 历史点 +108.80 亿元，方向 6／8／0。510300.SH 的 11-30 净申购估值 −82.74 亿元，与 12-01 行情共列。 |
| A3 缺数与已确认事件 | 隔离临时 Parquet 验证缺日、坏日期、重复键、无效净值、真实零、极小非零值和整窗无可算金额。缺当日净值时金额覆盖 13／14、份额变化 14／14、累计有效 4／5 天。隔离的公告确认记录只影响对应代码跨新旧单位那天，后续同单位比较恢复。固定 14 只的版本记录目前为空，名单外示例未登记为正式产品事件。 |
| A4 真路由和隔离 | 两组 API 回归共 63 项通过，覆盖鉴权、非本地 404、来源路径限制、原行情 503、份额失败时保留行情和重试恢复。独立实测首次请求 558.20 毫秒、重试 127.19 毫秒。真实 DG 基础信息引用分别 56.52、22.54 毫秒。份额目录枚举分别 41.4、41.4 毫秒，日历分别 6.6、5.5 毫秒，份额 Parquet 核对与查询分别约 41.2、21.7 毫秒。两次响应均在 5 秒预算内。这里记录的是进程内 API 实测，浏览器端到端性能在本机整体验收时测量。 |

Ruff、文档完整性和差异检查通过。阶段范围为本机后端和 API，桌面接入、每日筛查和真实浏览器验收留待对应阶段。
