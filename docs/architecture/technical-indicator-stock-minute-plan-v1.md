# 本地股票分钟线接入算子库方案 v1

2026-11-25，七个股票分钟周期已接入本地接口和页面，功能通过隔离 HTTP 与浏览器验收，本机 Wealth 开发入口已切换并通过验收。依据[总审计表的股票分钟规划](technical-indicator-local-backend-source-audit-v1.html#migration-roadmap)和[现行股票分钟 API](../../wealth/docs/pages/stock-detail/stock-detail-minutes-api-low-level-design-v1.md)。实现、SQL 和验收见 [LLD](technical-indicator-stock-minute-low-level-design-v1.md)。

**2026-11-28｜后续修正待实施。** 本地分钟行情、指标和九转先统一每批最多 500 根，业务仅用 `latest_rows` 交付期望根数，删除 `output_limit` 和 10,000 根特殊上限。再移除 `startDate` 和三个自然年限制，按截止日、期望根数及实际可用行情读取。原验收保留当时范围。 [读取优化方案 §7](technical-indicator-read-optimization-plan-v1.md#local-minute-end-and-count) · [普通分页 LLD](technical-indicator-read-optimization-low-level-design-v1.md#minute-page-limit-lld) · [日期边界 LLD](technical-indicator-read-optimization-low-level-design-v1.md#local-start-cleanup-lld)

## 1. 目标

本地 Wealth 股票详情用算子库生成分钟前复权 K 线、MACD、KDJ 和分钟九转。一张分钟图的一批数据只读一次原价，按各交易日的复权因子做一次价格转换。K 线和指标使用同一批前复权行情、同一组时间键，页面只负责显示。每次请求由算子库决定应补读多少预热行情。

本地股票详情的三个分钟入口已从 DG Silver 股票不复权分钟行情及股票复权因子计算。页面通过一次请求取得分钟 K 线、MACD／KDJ 和适用周期的九转。DG 成品生成、日终状态和回刷任务按各自现行消费者继续运行。交易助手仍用 DG 1 分钟前复权行情，例如它查某只股票某天的分钟收盘价和成交量时仍会打开该成品。本需求只涉及本地股票分钟历史图，Prod、指数、股票日／周／月线及分时数据维持各自现行合同。 [交易助手读取](../../src/foundation/clients/local_lake/stock_rule_minute_reader.py#L37)

## 2. 已确认的做法

- 先在算子库实现并验收 30 分钟，覆盖 K 线、MACD、KDJ 和九转。通过后将同一套读取、复权、计算和输出实现扩展到 1、5、15、60 分钟，逐频验收。
- 90、120 分钟的合成单独验收，分别从 Silver 的 30、60 分钟行情取数。先复权基础行情，再按 DG 现有时段合成，最后用合成后的 K 线算指标。返回根数和预热根数均按合成后的根数计量。
- 算子请求携带标的、目标频率、截止时间、返回根数和指标参数。按交易日匹配因子，前复权基准用 DG 中该股票最新可用的因子。成交量仍为股，成交额仍为元。两者不随复权因子变化。
- MACD、KDJ 复用算子库现有算法，沿用页面的 (12, 26, 9) 和 (9, 3, 3)。九转复用已实现的算子，只启用 30、60、90、120 分钟，内部计数到 13，页面仍显示 1–9。
- 延续页面日期锚定。用 `pageContext.tradeDate` 定股票详情的分钟日历上界，沿用默认 500 根。支持原 HTTP 游标的调用方按原合同续页。图表目前在已加载的分钟范围内拖动，本期继续使用这一交互。

## 3. 取数与回包

### 3.1 同频率取数与历史成交额差异

贵州茅台 `600519.SH` 在 2026-11-17 15:00 收盘的这根 30 分钟 K 线，Tushare 返回的成交额是 1,228,092,577 元，和对应六根 5 分钟成交额之和完全一致。该批数据当时由 Prod 的 `raw_tushare.stk_mins.amount REAL` 按各频率独立写入。30 分钟保存后少 33 元，六根 5 分钟各自保存再相加多 31 元，相差正好 64 元。DG Raw、Silver 样本承接了各频率已舍入的数值。当前 DG 前复权成品的 30 分钟成交额取六根已舍入的 5 分钟数据之和。 [核验明细](technical-indicator-stock-minute-low-level-design-v1.md#stock-minute-amount-rounding)

**1、5、15、30、60 分钟读取 DG Silver 的同频率不复权行情。** 成交额使用该周期的 Silver 原值，非 1 分钟首根按现行规则加上 09:30 竞价成交额。接受既有历史数据与旧成品之间由上游舍入引起的小额差异，历史保留已存数值。30 分钟首个样本按 Silver 输入复算量额，并对照原页面的时间、四价、成交量和指标。90、120 分钟分别用 Silver 30、60 分钟行情，先前复权，再按 DG 时段合成。 [现有 DG 时间窗口](../../lake_console/orchestrator/src/orchestrator/defs/run_contracts/cn_a_derived_minute_bars.py#L10)

Prod 的成交额精度改造已在 2026-11-25 完成切换，新写入金额使用 `amount_precise NUMERIC`，DG 输出仍为 `DOUBLE`。上游首批正式数据的精度按该专项验收。本地算子可先用已有 Silver 样本开发和验收读取、复权与指标。 [上游精度切换记录](../datasets/stk-mins-amount-precision-low-level-design-v1.md#9-阶段-2-生产切换记录)

### 3.2 一张分钟图发一次请求

按已确认口径，参考股票日线的 K 线和指标回包。页面请求现有 `/minutes` 一次，接口在同一回包返回 K 线、MACD、KDJ 及适用周期的九转。后端发一条计算指令，统一读行情、做前复权、算指标。页面切换周期、首个分钟窗口和支持游标的后续请求均使用这个完整回包，图层开关只管显示。 未缓存周期在图表区显示所选分钟行情的加载提示。

九转纳入同一批计算。整批计算失败时，页面走现有分钟图错误态。原独立指标或九转接口沿用各自查询合同，并在第三阶段接入同一套算子读数，股票详情页只消费 `/minutes`。 [日线回包](../../src/biz/services/wealth/market/stock_detail/stock_daily_kline_service.py#L198) · [分钟回包与游标](technical-indicator-stock-minute-low-level-design-v1.md#stock-minute-http)

## 4. 三个开发阶段

| 阶段 | 开发内容 | 独立验收 |
| --- | --- | --- |
| 1. 股票分钟算子 | 在隔离装配中只启用 30 分钟，打通同频取数、竞价归入、前复权和指标。通过验收后扩展到 1、5、15、60 分钟。 | 30 分钟先核对跨除权日的四价、量额、MACD／KDJ、九转和预热。扩展后逐频核对时间、开盘和收盘。 |
| 2. 补 90／120 合成 | 在同一读取和计算入口配置两个窗口，分别读取 Silver 30、60 分钟。 | 对照 DG 的竞价、跨午休窗口、收盘和量额。以合成后根数验证 500 根请求、所需预热和游标边界。 |
| 3. 本地接口和页面 | 让现有 `/minutes` 一次返回分钟图所需数据，切换股票详情。同步迁移独立指标和九转入口的读取实现。 | 正式 DG 只读 HTTP 和浏览器验收七频、旧游标、空态、大回包、请求取消和跨除权。验收后记录已迁走的成品读者及实际剩余依赖。 |

取数、预热、错误边界、现有预算和各阶段验证见 [LLD](technical-indicator-stock-minute-low-level-design-v1.md)。这里的回刷收益以最后一个实际消费者迁走为准。对本地页面的接入验收和停止某个 DG 任务分别作判断。
