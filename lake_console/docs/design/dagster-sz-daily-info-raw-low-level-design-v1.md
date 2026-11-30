# DG 深圳市场每日交易概况 Raw 详细设计 v1

状态：2026-11-30，按已确认方案细化，待评审。本资产镜像深交所市场分类统计在 Tushare 的返回。指标选择见[接入方案](dagster-market-margin-raw-onboarding-plan-v1.md)。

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

使用已校验 `silver_trade_calendar.SSE`。北京时间开市日 08:30 起，日期由 `pretrade_date` 得出，注册 sensor 只登记本数据集获批日期。更新 sensor 在自己分区的窗口内找最早未就绪目标；正常是上一开市日。源端观察拟通过本下载器按 `ts_code=股票` 拉一条目标日报表，该分类已在两日完整样本验证，属于本接口发布信号。它不能替代分类完整性和分页对账。源不齐或已发起本日运行时保留决策原因；符合条件时按本资产和目标日提交一个 `RunRequest`。超过自动窗口的恢复只走本资产的单日入口。窗口与采样间隔在实际耗时和发布验收后冻结。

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
