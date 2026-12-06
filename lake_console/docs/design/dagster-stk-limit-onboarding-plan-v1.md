# DG 每日涨跌停价格接入方案 v1

2026-12-06，开发已完成，正式历史文件和 Dagster 事件均已验收。Raw、Silver 各覆盖 2024-01-02 至 2026-12-04 的 708 个开市日、3,900,121 条股票记录。首日日更待 12 月 7 日早盘实测。

## 1. 目标与范围

将 Tushare 每日涨跌停价格（`stk_limit`）接入 DG。Raw 和 Silver 的历史、日更都只存股票。股票记录保留源接口全部七个已确认字段，Silver 提供按交易日查询的标准价格记录。基金记录留在原来源，如需接入 ETF 涨跌停价格，单独设计 `etf_limit`。

本方案覆盖 Raw、Silver、历史初始化、日更 job、sensor 和验收。DG 日更直接读 Tushare，Prod 仅用于获准的历史抽取和对账。收盘涨跌停可用同日同股未复权收盘价和当日限价计算，并用每日涨跌停名单交叉核对。两张表独立交付。

[每日涨跌停价格低层设计](dagster-stk-limit-onboarding-low-level-design-v1.md) · [每日涨跌停名单方案](dagster-limit-list-d-onboarding-plan-v1.md) · [原涨跌停资产族设计](dagster-stock-limit-assets-design.md)

## 2. 源接口与字段

Tushare doc_id 183 的查询参数为 `trade_date`、`ts_code`、`start_date`、`end_date`。实测指定 `trade_date` 取日数据，指定证券和起止日取该证券在区间内的记录。省略业务参数、只传小页限制的实测返回了近期日期，因此日更和补录均显式指定目标交易日。日更不依赖 MCP 列出的可选请求参数 `asset_type`，完成分页后按已验证的证券类别确定股票落湖范围。当前确认股票的源端类型为 `STK`。基金排除量和类别待核项单独记入对账，类别以源字段和可核实的证券类型为准。

每个请求显式传以下七列。默认响应样本只返回 `trade_date`、`ts_code`、`up_limit`、`down_limit`。直连验证七列齐全，并验证了 `limit=3`、`offset=0/3` 两页返回不同证券。日更以文档的 5,800 条／页为起始值，正式页长及满页续取进入验收。遇到重复页、日期范围错误或分页中断，目标日保持未完成。

| 源字段与 Raw 字段 | 含义与落湖口径 |
|---|---|
| `trade_date` | 交易日。Raw 为 `YYYYMMDD` 字符串，Silver 为 `DATE`。 |
| `ts_code` | 带交易所后缀的完整证券代码，保留源字符串。 |
| `pre_close` | 接口返回的昨收价，保留原数值和空值。 |
| `up_limit` | 涨停价，保留原数值和空值，包含已观察到的极值。 |
| `down_limit` | 跌停价，保留原数值和空值。 |
| `exchange` | 源端交易所原值。样本有 `SSE`、`SZSE`、`BSE`，也有代码后缀为 `.BJ` 而源端值为 `SSE` 的记录。取值原样保存。 |
| `asset_type` | 源端证券类型原值。已核样本为 `STK`。 |

业务键为 `(trade_date, ts_code)`。数值以源精度为准，避免用二进制浮点直接比较收盘价和限价。Raw 和 Silver 的数值物理类型、精度与可空性在 LLD 按实测样本确定。历史与日更使用相同字段合同，表结构注册到 asset definition，物化记录报告实际字段、路径、行数和来源。

[本地源文档](../../../docs/sources/tushare/股票数据/行情数据/0183_每日涨跌停价格.md) · [Tushare 官方文档](https://tushare.pro/document/2?doc_id=183) · [DG 字段合同](dagster-asset-schema-contract-design.md)

### 收盘涨跌停的使用口径

1. 判断收盘涨跌停时，先根据证券上市日期、板块和当日有效的交易规则判断是否适用涨跌幅限制，再按 `trade_date + ts_code` 连接 DG 股票未复权日线。对适用且数据齐备的证券，用同等价格精度比较收盘价和涨停价、跌停价，分别统计收盘涨停、收盘跌停。
2. 已确认保留上市首日源端极值。2026-12-02，傲拓科技（`688845.SH`）科创板首次上市，当日不设涨跌幅限制，Tushare 返回 `up_limit=99999.999`、`down_limit=0.01`。Raw 保留两项原值。该证券按当日适用规则识别为「无涨跌幅限制」，极值本身仅用于辅助核查。历史各板块上市初期、复牌等情形适用对应时期的交易规则。
3. 没有足够的价格、行情或规则事实时标记具体缺项。对已证实全日停牌的证券按停牌处理。可用名单复核源端覆盖内的证券，ST 或名单缺项仍按价格和当日规则判断。

[股票未复权日线实现](../../orchestrator/src/orchestrator/defs/assets/stock_daily.py) · [上交所上市记录](https://www.sse.com.cn/aboutus/mediacenter/ceremony/flashback/details/index.shtml?companyId=688845) · [上交所交易规则](https://www.sse.com.cn/lawandrules/sselawsrules2025/stocks/exchange/c/c_20260424_10816482.shtml)

## 3. 历史初始化与交接

已接入 `raw_tushare_stk_limit` 与 `silver_stk_limit` 两个资产，两层复用早盘股票交易日分区 `cn_a_stock_current_trade_days`。Raw 路径为 `raw/tushare/stk_limit/trade_date=YYYY-MM-DD/part-000.parquet`，两层正式路径由 DG 路径表统一登记。

截至 2026-12-04 的有界调研，Prod `raw_tushare.stk_limit` 可查日期从 2024-01-02 到 2026-12-03，业务列只有 `trade_date`、`ts_code`、`pre_close`、`up_limit`、`down_limit`。2026-05-15 Prod 有 7,599 行，当前 Tushare 有 5,596 行，2,003 行差额均落在沪深基金相关代码段，直连同日 `offset=5800` 无后续记录。2026-12-02 两侧各 5,659 行，行数相同仍需核验逐键与价格。同日 `510300.SH` 可通过独立的 ETF 每日涨跌停价格接口 `etf_limit` 查询。

1. **冻结范围。** 两张表首批历史统一从 **2024-01-02** 开始。如需补 2024 年以前的历史，再一起确定范围。执行前按交易日历生成应有日期，核实 Prod 和 Tushare 的股票覆盖，并冻结最后一个历史交易日。
2. **补齐并对账。** Prod 只读投影限定为上述五个业务列。按日期与证券键核对 Tushare 原始记录，补齐 `exchange`、`asset_type`，使用与日更相同的股票范围。Tushare 可一次完整取齐的日期直接使用源端七列，并用 Prod 对账。仅在证券类别、键和值对得上时使用 Prod 的五列。补录 2026-07-13 至 2026-12-04 时，共有股票的证券键及涨停价、跌停价一致，且差异仅为 Prod 昨收价为空、Tushare 昨收价有值，经管理员确认直接保留 Tushare 原值并单独计数。其他异常停止本批。对仅存在于某一侧的记录、共有字段差异和源端真实空值分别取证。基金记录、类别待核项及其他差异的依据留在执行记录。
3. **逐日交付。** Raw 资产为 `raw_tushare_stk_limit`，路径为 `raw/tushare/stk_limit/trade_date=YYYY-MM-DD/part-000.parquet`。Silver 资产为 `silver_stk_limit`，路径为 `silver/stock/stk_limit/trade_date=YYYY-MM-DD/part-000.parquet`。正式路径以 `/Volumes/datasource/data_lake` 为根。候选放在 `/Volumes/datasource/data_lake_staging` 的执行专属目录，用 DuckDB 校验物理字段、分区日期、唯一键、行数和范围后，同文件系统逐文件原子替换。文件各自记录完成状态，恢复时比对目标文件与 checkpoint。Raw 已提升、Silver 未完成时只续后者。
4. **补登记 Dagster 事件。** 先验收文件，将冻结交易日与早盘分区的已注册日期对账。早盘注册器只处理近期缺口，更早的历史缺键先单独审计，与共享该分区的股票复权因子核对后再按批准范围补注册。随后补登记物化和对应检查事实。事件阶段中断只重放缺失事件。日更从历史截止日后的首个开市日接手。

[Prod 字段和分页配置](../../../src/foundation/datasets/definitions/market_equity.py) · [Tushare ETF 每日涨跌停价格](https://tushare.pro/document/2?doc_id=491) · [DG 历史补录规范](dagster-data-pipeline-performance-governance.md)

Prod 数字是前次有界调研样本。正式基线由本机规定的 Prod 只读审计入口复核，历史批量抽取按 DG 的来源白名单和批准范围执行。日期范围之外的明细读取、正式写湖和事件登记分别授权。

## 4. 日更、阻塞与恢复

复用 `major_news` 使用的公共 `TushareDownloader` 及其分页、请求重试、取消能力。日更 job 接收显式交易日，按日下载完整源响应，按股票范围校验后写 Raw，再转入 Silver。公告专用 `ann_date` 和自然日回看窗口属于公告的取数策略。

开市日按北京时间从 **09:00 起**探测。既有 `stock_current_trade_day_sensor` 从 **06:00** 起按交易日历注册早盘分区 `cn_a_stock_current_trade_days`。价格 sensor 默认停止，启用后先检查交易日、分区和已有交付或运行状态，再对最近 10 个预期交易日里最早可行动的日期做一次轻量源请求。只传该日 `trade_date`、`limit=1` 和 `offset=0`，只取 `trade_date`、`ts_code`。有效当日记录触发一次作业，空结果等下轮。超时、限流、错日或缺字段记录原因并跳过当轮。

探测收到一条记录表示源端已开始提供该日数据。Job 重新下载完整七列和所有页，核对日期、唯一键及股票覆盖后写入 Raw、Silver。如果首条探测通过但全日响应仍缺数据，保持未交付，由同一 run 在早盘预算内重取。每个交易日用统一的更新 run key 去重。

价格表开市日预期非空。早盘用届时可核实的证券范围和有效的上市／退市信息核对覆盖，当日收盘行情和盘后停牌资产供后续对账使用。业务预期及来源范围应先用正常、停牌和缺数样本确认，避免固定行数门槛误挡。失败、不完整或不符合字段合同的响应不发布。重试优先复用已封存的成功结果，未封存的日期重新下载。UI 显示选中日期、阶段、已处理页数、行数和失败原因。更早缺口超出日常窗口时进入有界恢复。

[股票日线单条探测](../../orchestrator/src/orchestrator/source_readiness/tushare/stock_daily.py) · [公共下载器现有调用](../../orchestrator/src/orchestrator/defs/assets/major_news.py) · [早盘股票交易日分区注册](../../orchestrator/src/orchestrator/defs/sensors/stock_current_trade_day_sensor.py)

## 5. 性能与验收

| 项目 | 已有证据和确定预算的办法 |
|---|---|
| 请求和记录数 | 一个交易日一个下载单元，当前主请求没有证券或枚举扇出。页数为逐日实际页数之和，恰好满页时另计结束确认请求，重试另计。已观察的 5,596、5,659 行均小于 5,800 条的文档页长。历史总日数和行数以冻结清单统计为准。 |
| Prod 抽取 | Prod 已有 `trade_date` 索引。先做有界计数和执行计划核对，再以获批的日期批次做只读流式投影。用试样记录连接数、扫描、fetch 批次、耗时和失败重读代价。 |
| 磁盘和续跑 | 若首批覆盖 `N` 个交易日，Raw、Silver 各 `N` 个正式文件，各至多 `N` 条新物化。新增检查事件按已验收资产的正式检查集合计数。列式扫描、写出字节数、最大候选占用、取消后重跑和最终对账开销由隔离试样测量。 |
| 开工与启用验收 | 隔离开发以已核实的请求合同、单日样本、现有调用间隔和 LLD 的停止条件为边界。正式启用前核对共享账号配额、早盘真实发布时间、运行耗时及空间。正式历史补录另验收真实批次、内存／spill、空间和恢复开销。 |

验收覆盖满页续取及末页为空、重复页与冲突键、缺字段、分区日期错误、非交易日、同一交易日重跑、文件与事件分阶段中断，以及报价正常、当日不设限制、停牌和缺行情的样本。历史和日更都核对股票保留七列、已识别基金未入库、类别待核记录可追查。2026-12-02 用 `920092.BJ` 的收盘价与涨停价均为 `39.94` 验证收盘涨停，用傲拓科技验证极值保留及无涨跌幅限制时的判断。通过条件为冻结股票范围的源键、物理文件和事件一致，合法来源差异有记录，sensor 通过观察后才能另行启用。

[接入模板 §7A](../templates/dagster-dataset-onboarding-template.html#source-contract-budget)

## 6. 分阶段验收

开工前实测指定日单条探测、合法空响应、正式分页和文件字段保真，再用隔离环境验证先空后有、重复 tick 只提交一次、部分数据无法落湖。上线验收再记录早盘分区注册、第一条有效响应和当天数据完整的时间，验证账号配额及实际调用开销。上线目标是开市日北京时间 09:00 至 10:00 前完成两层发布。正式历史补录前另冻结历史截止日和执行预算。

开发收尾时，正式 Raw、Silver 各有 708 条物化、708 条通过的合同检查，均与同日同资产的物化正确绑定。日更已完成早盘交接预检，目标 sensor 当前为 `STOPPED`。北京时间 2026-12-07 08:55 的一次性验收已安排，09:00 后由当天的源探测和分区状态决定是否启用，首日日更实测记入 LLD。[首个交易日启用及观测](dagster-stk-limit-onboarding-low-level-design-v1.md#13-首个交易日启用及观测)
