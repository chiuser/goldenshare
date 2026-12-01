# DG 深圳市场每日交易概况 Raw 详细设计 v1

状态：2026-12-01，日更设计及修订后的[历史回补设计](#sz-daily-info-history)待评审。本资产镜像深交所市场分类统计在 Tushare 的返回。指标选择见[接入方案](dagster-market-margin-raw-onboarding-plan-v1.md)。

## 1. 资产与独立执行入口

| 对象 | 设计 |
| --- | --- |
| 数据集、资产、分区 | `sz_daily_info`，`raw_tushare_sz_daily_info`，`cn_a_sz_daily_info_trade_days`，`trade_date_partition_raw_sz_daily_info`。 |
| job 和 sensors | `raw_tushare_sz_daily_info_update_job`；`sz_daily_info_trade_day_sensor`；`raw_tushare_sz_daily_info_update_job_sensor`。job 只执行本 Raw 和两项 checks。 |
| 代码落点 | 独立的 `tushare_download/contracts/sz_daily_info.py`、`defs/assets/sz_daily_info.py`、`defs/io/sz_daily_info_raw.py`、`defs/checks/sz_daily_info_checks.py`、`defs/jobs/sz_daily_info_update.py`、`defs/sensors/sz_daily_info_trade_day_sensor.py`、`defs/sensors/raw_tushare_sz_daily_info_update_job_sensor.py`。 |

登记为 `quote` 行情、Tushare Raw 源镜像。Catalog 字段、独立日分区、路径与写入和事件策略 `PARTITION_FILE_ATOMIC_REPLACE / DAGSTER_RUN_ONLY` 同步维护。两 sensor 用 `quote_data/partition/partition_registration`、`quote_data/raw/asset_update`，默认 `STOPPED`。不依赖 `daily_info` 或其任何行和事件。同名深市统计值只能作为获准离线对账的旁证。

## 2. 下载与字段

登记本数据集 `sz_daily_info` v1、独立 `http_pro` 绑定，使用已有 `TushareDownloader` 的 `BY_POINT`，一个日期进入 `trade_date=YYYYMMDD`。正式更新不传 `ts_code`，保留源端股票、ETF、基金、债券、期权和当日返回的合计、分项。单分类过滤仅供发布观察和获准核验。支持 `limit/offset` 为源文档事实，拟以单页上限 2,000 接入，实际小页续拉和终止条件由 DG 真实下载验证。 [Tushare 本地说明 268](../../../docs/sources/tushare/指数专题/0268_深圳市场每日交易概况.md) · [线上说明](https://tushare.pro/document/2?doc_id=268)

显式字段顺序为 `trade_date, ts_code, count, amount, vol, total_share, total_mv, float_share, float_mv`。日期和源分类为非空 `VARCHAR`。`count` 和 `vol` 按源文档整数拟用 `BIGINT`，`vol` 可空；其它五个数值字段按源文档浮点拟用 `DOUBLE` 并在 DG HTTP 验证后冻结。`amount`、`total_mv`、`float_mv` 依据已做的深市合计对账以元保存。分类称谓原样保存，实样中的「不动产基金」保留原文。值为 0 的「封闭式基金」仍保存。

- 2026-11-26、2026-11-27 两个完整单日样本各 14 行、14 个唯一键、9 列。每个样本的 `vol`、`total_share`、`float_share` 整列为 `NULL`，`total_mv`、`float_mv` 各有 3 行为 `NULL`。全空列必须保留预期类型。14 是实测规模，不能作为固定覆盖数量。
- 2020-03-20 ETF 的 `vol=8003777630`，超过有符号 32 位整数，采用可空 `BIGINT`。金额等浮点字段按原单位直接写入并用于逐值核验，不能使用本地表的业务归一化改写源端历史。2026-11-27 样本 `total_mv` 最大约 110.93 万亿元，类型验收覆盖这一量级和源端小数。

## 3. 更新目标与源端观察

使用已校验 `silver_trade_calendar.SSE`。北京时间开市日 08:30 起，日期由 `pretrade_date` 得出，注册 sensor 只登记本数据集获批日期。更新 sensor 在自己分区的窗口内找最早未就绪目标；正常是上一开市日。源端观察拟通过本下载器按 `ts_code=股票` 拉一条目标日报表，该分类已在两日完整样本验证，属于本接口发布信号。它不能替代分类完整性和分页对账。源不齐或已发起本日运行时保留决策原因；符合条件时按本资产和目标日提交一个 `RunRequest`。单日手工修复走本资产单日入口，长停机形成的历史缺口按第 6 节批量处理。窗口与采样间隔在实际耗时和发布验收后冻结。

## 4. 校验、落盘与恢复

| Check | 对账要求 |
| --- | --- |
| `raw_tushare_sz_daily_info_source_contract_check` | 核对 9 列物理 schema、顺序、类型与可空性。用 `UnitResult.observed_field_sets` 写候选前核对源响应。`vol` 缺列或用不符的整数类型即失败，`vol=NULL` 合法。 |
| `raw_tushare_sz_daily_info_partition_coverage_check` | `trade_date, ts_code` 唯一且非空，日期等于目标分区。核对下载完成和逐类交付、文件行数、当日该接口适用分类。源返回的合计和分项都保留，已证实可为零或合法缺失的行不会误拦。 |

写 `/Volumes/datasource/data_lake_staging/sz_daily_info/run_id=<run_id>/trade_date=<D>/` 的候选和 checkpoint，再同设备提升到 `/Volumes/datasource/data_lake/raw/tushare/sz_daily_info/trade_date=<D>/part-000.parquet`。写入使用现有 DuckDB 连接。读回按同一次源单元的 schema、键、行、指纹核对，保持 `NULL` 与 0 可区分。提升前失败重取该日；提升后失败按本文件 checkpoint 核对源及目的指纹，匹配后复用结果并恢复正常事件及 checks，冲突由运营处理。不存在与沪深市场统计共用的候选、检查或恢复状态。

## 5. 预算与验收

- 两个单日都是 14 行 × 9 列，正常预计 1 个下载逻辑页。目标日探测 1 次且齐备时为 `1+1=2` 个逻辑请求，另计下载器的有界同页重试。一个导入日包含一份候选和一份正式文件。2026-11-26、27 MCP 返回文本分别 2,772、2,776 字节。Parquet 大小、真实传输时延、失败重跑与只读验收耗时在获准样本中测量。
- update sensor 每 tick 只读 1 份日历，查本资产分区、近期活动运行、同分区 materialization 和 2 项 checks；通过轻量判断才执行最多 1 个探测任务。候选前重新运行再计一日的全部分页；已提升匹配只核对一个 checkpoint 与一个目标文件。按现行下载器限额及测量数据确定自动窗口、每轮上限和暂停条件。
- 隔离验收覆盖 14 分类样本的完整写入、合法零行值、全空 `vol` 列、历史八十亿级非空成交量、原名保留、错日、重复分类、缺列、跨页及原子提升前后中断。用同次下载逐业务键逐列读回，金额用元对账。验证本作业、检查与 sensor 在另外三个新资产不存在时可单独运行。
- 开发前验证私有分类样本过滤和正式点请求，确认完整日覆盖、整数和浮点类型及预算。首次获准的自然运行中记录源可用与实际更新时点，按独立分区验收后再启用常态调度。

<a id="sz-daily-info-history"></a>

## 6. 历史取数、年度发布与事件

历史上下界由管理员确认后，按正式 SSE 日历和深市各阶段实样冻结目标。历史保留深市源分类、合计、分项以及 `NULL` 和 0。2013 年的两融起点只用于成本比较。§2 至 §5 的单日入口继续负责日更和个别日期的手工恢复。

2026-12-01 的 Tushare MCP 实样按闭区间 `20260701` 至 `20260930` 发一次请求，返回 910 个唯一 `(trade_date, ts_code)` 键，覆盖正式日历全部 65 个开市日，每天 14 行。另一次区间请求 `20261126` 至 `20261127` 得 28 行 9 列，两日各 14 行，与既有单日实样一致。14 行只用于样本预算，历史覆盖依据当日适用分类。正式区间合同须用共享下载器实际 HTTP 验证。 [Tushare 接口说明](https://tushare.pro/document/2?doc_id=268)

| 步骤与代码落点 | 执行及验收 |
| --- | --- |
| **年度预演**，`defs/jobs/sz_daily_info_history_backfill.py` | 按获批自然年及日期范围批量读取日历、动态分区、正式文件、最新物化和两项检查。明确输出待补日期及冲突。历史作业接收年份和目标日，启动时核对与实际缺口一致。已通过日期保留。 |
| **区间下载**，`tushare_download/contracts/sz_daily_info.py` | 独立登记本历史区间合同，传 `start_date/end_date`，明确请求全部 9 列，以 `limit=2000` 的单次响应验收短结果。按自然季作为候选窗口，先核对早期、近期及完整季度的返回，代表窗用切成较短区间的回包做键、分类、9 列逐值和重复次数对账。触顶、缺日期、键重复或拆窗不一致时停止该窗，缩短区间后重新验证。历史不按板块过滤，历史分类的合法变化单独确定。 |
| **候选和正式文件**，`defs/io/sz_daily_info_raw.py`、历史作业 | 复用本数据集一份日 Raw 的写入与检查，年度作业内用一个 DuckDB 连接按窗读取源，用日期分组写入候选。核验本窗日期、键、9 列、原值和 `BIGINT` 精度后逐日同盘原子提升。候选及记录留在本资产 staging；正式写入限年度获批且待补的日文件。历史上界之后的日期由本资产日更生成。 |
| **登记与事件**，历史作业、`defs/checks/sz_daily_info_checks.py` | 每个有缺口的自然年一个原生 DG 作业。动态分区按年一次批量登记待补日期。物化按成功发布日期发出，记录源窗、短回包证明、窗总行数、当日源行数、正式路径和文件指纹。每个发布组批量取得本次物化 ID 和记录。覆盖检查按该日源行数核对该日文件。两条原生检查复用共同的文件审计结果，并分别绑定该日与本次运行的物化。保持 `DAGSTER_RUN_ONLY`。 |
| **异常处理和终验** | 按年度批量对账分区、文件、物化与两项通过检查的日期集合，并抽查首末及异常日。核对日文件原值、物化来源和检查绑定。遇到冲突或缺失来源停在该组并保留现场。经指纹及来源确认的候选可用于再发布，未通过的取数窗才重取。发布、事件写入及终验均从现有 Lake 与 DG 证据取数。 |

**成本和验收标准。** 若自然季数为 `Q`、待补交易日数为 `D`、涉及年份数为 `Y`，季窗一次完整返回时是 `Q` 个逻辑请求、至多 `Y` 个年度 Run、`D` 份日 Parquet 与物化、`2D` 条检查。用两融历史日期作参照为 56 个季窗、14 个年度 Run、3,374 个交易日。运行时只保留当前区间（短响应低于 2,000 行）和单日写入工作集。先用隔离测试证明满上限、分类合法变化、精度、同一范围重复提交、错误物化绑定及批量状态查询，再用获批小样本和代表年测源实际发送、候选、发布、事件读写及验收用时。正式补齐按实测核准后的范围推进。 [年度发布实现参照](../../orchestrator/src/orchestrator/defs/jobs/etf_share_size_history_publish.py)
