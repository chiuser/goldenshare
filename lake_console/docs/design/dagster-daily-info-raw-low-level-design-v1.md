# DG 沪深市场每日交易统计 Raw 详细设计 v1

状态：2026-12-01，日更设计及修订后的[历史回补设计](#daily-info-history)待评审。本资产镜像 `daily_info` 返回的沪深市场和证券类别统计。产品使用哪些分类见[接入方案](dagster-market-margin-raw-onboarding-plan-v1.md)。

## 1. 资产与独立执行入口

| 对象 | 设计 |
| --- | --- |
| 数据集、资产、分区 | `daily_info`，`raw_tushare_daily_info`，`cn_a_daily_info_trade_days`，`trade_date_partition_raw_daily_info`。 |
| job 和 sensors | `raw_tushare_daily_info_update_job` 仅包含本资产和两项检查。`daily_info_trade_day_sensor` 负责本资产分区，`raw_tushare_daily_info_update_job_sensor` 负责本 job。 |
| 代码落点 | 独立的 `tushare_download/contracts/daily_info.py`、`defs/assets/daily_info.py`、`defs/io/daily_info_raw.py`、`defs/checks/daily_info_checks.py`、`defs/jobs/daily_info_update.py`、`defs/sensors/daily_info_trade_day_sensor.py`、`defs/sensors/raw_tushare_daily_info_update_job_sensor.py`。 |

登记为 `quote` 行情、Tushare Raw 源镜像。Catalog 使用本数据集完整 schema、单日路径和独立分区模型，写入 `PARTITION_FILE_ATOMIC_REPLACE`，事件 `DAGSTER_RUN_ONLY`。sensor tags 分别为 `quote_data/partition/partition_registration` 和 `quote_data/raw/asset_update`，默认 `STOPPED`。即便深圳市场每日交易概况也发布深市数据，本资产仍独立保存此接口的沪深原始汇总，不读取或等待 `sz_daily_info`。其它三个资产的状态不影响本 job。

## 2. 请求和字段

登记 `daily_info` v1 与独立 `http_pro` 绑定。使用共享 `TushareDownloader` 的 `BY_POINT`，传一个日期，源 `trade_date=YYYYMMDD`。正式拉取不填 `exchange` 或 `ts_code`，保留返回的两所、板块和其他分类。内置样本探测限定指定市场分类，源端可选过滤参数不进运营业务参数。日更、最小手工重跑都是一个已登记日。 [Tushare 本地说明 215](../../../docs/sources/tushare/指数专题/0215_市场交易统计.md) · [线上说明](https://tushare.pro/document/2?doc_id=215)

显式字段顺序 `trade_date, ts_code, ts_name, com_count, total_share, float_share, total_mv, float_mv, amount, vol, trans_count, pe, tr, exchange`。`trade_date`、`ts_code`、`exchange` 是非空 `VARCHAR`；`ts_name` 为 `VARCHAR`，依源合同校准可空性。`com_count`、`trans_count` 按文档整数拟用 `BIGINT`，其余八个字段是文档浮点类型，拟用 `DOUBLE`。市值与成交额用亿元，股本与成交量使用源端的亿股，`trans_count` 在源文档为万笔，`tr` 保留百分数。原有 `NULL`、0、名称和分类代码全部保存。数值类型在 DG HTTP 样本逐列核验后冻结；若整数列实际返回小数须先核实本字段语义再定类型。

拟保留 `offset/limit` 分页合同，文档单页上限 4,000，初步按该页长执行，需验证 `limit/offset` 确实被源端采用。已获批 2026-11-26 全日样本为 12 行、12 个唯一键，沪 9 行、深 3 行，14 列齐全；2026-11-27 既有样本为沪 8 行、深 3 行。11-26 比 11-27 多 `SH_REP`，两日都没有 `SZ_A`。11-26 的 `trans_count` 全部为空。用合同规定可空列的实际物理类型保存，保留各日分类变化。已观察到的最大行数不作为日更上限或每类必到门槛。

## 3. 日更和发布范围

拟在北京时间开市日 08:30 起检查上一交易日，复用已校验的 `silver_trade_calendar.SSE`，本数据集的分区只在获批日期范围内注册。先看本资产 readiness 和活动运行，再以 `SH_MARKET`、`SZ_MARKET` 各一个同日源样本候选判断两所是否开始返回。仍通过共享下载器发送，各样本参数与实际 HTTP 行为须获准验证。任何样本缺失先记源端待核，不把合计行存在当成所有分类齐备。单 tick 最多提交一个本 job，用统一 run key builder 按本资产和显式目标日期去重。cursor 记录本资产目标日和最近一次源观察。窗口间隔以实测和前一交易日统计可用时间冻结。单日手工修复沿用本入口，长停机形成的历史缺口按第 6 节批量处理。

## 4. 校验、发布和恢复

| Check | 对账要求 |
| --- | --- |
| `raw_tushare_daily_info_source_contract_check` | 14 个物理列、顺序、类型与合法空值，包含 `exchange`、`ts_name`、`trans_count` 和 `tr`；同次 `UnitResult.observed_field_sets` 中任一页缺列不能写候选。所有值为 `NULL` 时仍保留原列类型。 |
| `raw_tushare_daily_info_partition_coverage_check` | `trade_date, exchange, ts_code` 非空且唯一，列中日期等于分区。下载完成交付记录数等于文件记录数，按所检查当前日期应有的分类。`SH_REP` 的合法出现或缺失、当前样本中缺 `SZ_A` 不得用固定行数误拦。候选和正式检查使用同一已核实覆盖规则。 |

正式文件 `/Volumes/datasource/data_lake/raw/tushare/daily_info/trade_date=<D>/part-000.parquet`。一个单元完成后，在 `/Volumes/datasource/data_lake_staging/daily_info/run_id=<run_id>/trade_date=<D>/` 写候选和同文件 checkpoint。通过既有 DuckDB 验证后同设备 `os.replace()`，并读回文件 schema、键和指纹。失败只触及本资产。本日未交付或未生成候选可从第 0 页重取；提升后中断依据本文件的 checkpoint 和完整检查复用，再恢复本次分区事件，冲突停止。运行元数据记完整分页、交付行数、分类分布、文件路径与指纹。

## 5. 预算和验收

- 两个已核实开市日为 11 和 12 行 × 14 列。单页容量验证通过时，各样本为 1 个正式下载逻辑请求。以 2 个精确市场样本计算，双方当天已发布时为 `2+1=3` 个逻辑请求。正常结果一份候选、一份正式文件；中断重下载增加相同范围的一日单元；可复用发布时只读一个 checkpoint 和一份文件。
- 每 tick 最多 2 个市场样本任务，先查本资产注册、活动运行、当前 materialization 和同一分区两项 checks，只读 1 份日历文件。单日写入只处理本接口这个日期。用公共 HTTP 限制并实测探测到首个正式可用响应时间、失败重跑、候选/读回、字节与 spill，计算各轮请求与重试。11-26 样本文本 3,324 字节，只作为 MCP 响应体量参照。
- 测试用 11-26 有 `SH_REP` 与 11-27 无 `SH_REP` 两种正常输入；覆盖缺 `tr` 或 `trans_count`、全列空但含正确列、过滤字段串台、同日跨所正常分类、重复分类、满页边界、候选失败及无其它资产可用时的独立运行。
- 获准用 DG HTTP 验证分页、沪深范围及样本读取行为后冻结源合同，按源交付与结果逐列读回验收。汇总与明细等其它数据源仅供后续业务取数，产品计算结果不作为本 Raw 的验收条件。

<a id="daily-info-history"></a>

## 6. 历史取数、年度发布与事件

本节是历史入口。§2 至 §5 的点请求、探测和单日作业负责日更与个别日期的手工修复。历史范围由管理员确认上下界后按正式 SSE 日历冻结，开工前对照早期沪深及分类覆盖。来源目录中 `SH_A`、`SH_MARKET`、`SH_STAR` 的起始日期不同，历史按交易日适用分类验收。

2026-12-01 的 Tushare MCP 实样按闭区间 `20260701` 至 `20260930` 发一次请求，返回 771 个唯一 `(trade_date, exchange, ts_code)` 键，对应正式日历全部 65 个开市日，每日 11–12 行且两所都有返回。另一次请求 `20261126` 至 `20261127` 得 23 行 14 列，两日分别为 12 和 11 行，与既有单日实样一致。MCP 证明样本的区间覆盖和字段返回。正式合同须用共享下载器的真实 HTTP 核对上限、字段类型和拆窗对账。 [Tushare 接口说明](https://tushare.pro/document/2?doc_id=215)

| 步骤与代码落点 | 执行及验收 |
| --- | --- |
| **年度预演**，`defs/jobs/daily_info_history_backfill.py` | 从正式交易日历取一个自然年内获批日期，按年度批量读取已登记日期、最新物化、两项检查与 Raw 文件存在性，形成待补、已通过、异常三个集合。提交配置包含年份和明确的目标日期，作业启动复核差集。已通过日期跳过。 |
| **区间下载**，`tushare_download/contracts/daily_info.py` | 经本接口独立验收后登记历史区间请求，传闭区间 `start_date/end_date`，全取 14 列，历史合同以 `limit=4000` 的单次响应校验完整性。拟按自然季划窗，正式冻结前检查早期和近期整窗，选代表窗口与短窗回包比较业务键及全部字段。返回触顶、缺日、重键或与短窗不一致时暂停该窗，缩短取数范围后重新核验。跨日翻页重叠不能以去重当成完整。 |
| **候选与年度发布**，`defs/io/daily_info_raw.py`、历史作业 | 年度作业中按已验收的区间逐窗准备。在本资产批次的正式 staging，用一个 DuckDB 连接分窗验收源日期、分类、键、列和行数，按日写候选和校验记录。候选通过后同盘原子提升，每日仍交付一份 §4 的正式 Parquet。源窗可覆盖已验收日期，正式写入只处理冻结待补日。历史上界之后的日期交给本资产日更。 |
| **批量登记与事件**，历史作业、`defs/checks/daily_info_checks.py` | 一个自然年提交一个原生作业，按年一次批量登记尚未注册的待补日期。落盘后逐日发原生物化，记录源窗、短回包证明、窗总行数、当日源行数、正式路径和文件指纹。每个发布组一次批量定位新物化 ID、一次按 ID 读回记录。覆盖检查用当日源行数对账当日文件。复用同一次文件审计执行 §4 两项检查，两条检查都绑定该日物化 ID 及本次运行。保持 `DAGSTER_RUN_ONLY`。 |
| **终验及失败处理** | 年度比对日历、注册、正式文件、物化与两项通过检查的日期集合。抽读首末和异常日期。状态以日期集合批量查询，完整性以文件和绑定检查共同判断。遇到异常停止当前组、保留文件和事件，核对失败范围及指纹后处理；有效候选可用于再发布，拉源仅针对尚未完整验证的区间。发布、事件登记和终验阶段源请求为零。 |

**成本和验收标准。** 若取数窗为 `Q` 个自然季、正式待补日期 `D` 天、涉及 `Y` 个年份，每季短回包完整的情况下是 `Q` 个逻辑源请求、至多 `Y` 个年度 Run、`D` 份正式文件及物化、`2D` 条检查。以两融范围作比较，`Q=56、Y=14、D=3374`，该计算不用于决定本接口历史起点。正常工作集为当前下载区间（单次完整响应低于 4,000 行）及单日候选，全部已生成候选留在本资产 staging。额外请求、候选与正式字节、峰值内存、排队、事件读写和终验耗时由样本和一个代表年实测。隔离用例同时验证跨所分类变动、休市日、冲突目标、错误物化绑定及状态批量查询；正式按获批小样本、代表年、余下年份推进。 [年度发布实现参照](../../orchestrator/src/orchestrator/defs/jobs/etf_share_size_history_publish.py)
