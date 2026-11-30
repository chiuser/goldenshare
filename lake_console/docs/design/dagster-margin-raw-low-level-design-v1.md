# DG 融资融券交易汇总 Raw 详细设计 v1

状态：2026-11-30，按已确认方案细化，待评审。业务范围及指标公式见[接入方案](dagster-market-margin-raw-onboarding-plan-v1.md)。本项可单独开发、启用、补取和验收。

## 1. 资产与独立执行入口

| 对象 | 设计 |
| --- | --- |
| 数据集、资产、分区 | `margin`，`raw_tushare_margin`，`cn_a_margin_trade_days`，`trade_date_partition_raw_margin`。每个交易日一个分区。 |
| job 和 sensors | `raw_tushare_margin_update_job` 只选择此资产及两个检查。`margin_trade_day_sensor` 只登记本资产分区，`raw_tushare_margin_update_job_sensor` 只调度本 job。 |
| 代码落点 | 独立的 `tushare_download/contracts/margin.py`、`defs/assets/margin.py`、`defs/io/margin_raw.py`、`defs/checks/margin_checks.py`、`defs/jobs/margin_update.py` 和 `defs/sensors/margin_trade_day_sensor.py`、`defs/sensors/raw_tushare_margin_update_job_sensor.py`。路径、目录、分区和传输绑定按现有入口登记。 |

本资产登记为行情数据 `quote`、Tushare Raw 源镜像，直接从 Tushare 取数，目录写入策略为 `PARTITION_FILE_ATOMIC_REPLACE`，事件策略为 `DAGSTER_RUN_ONLY`。字段 schema 由本数据集合同声明，再登记到 `LAKE_ASSET_CATALOG` 与资产定义元数据。两类 sensor 分别通过现有 `build_sensor_tags` 标为 `quote_data/partition/partition_registration` 与 `quote_data/raw/asset_update`。其它三项资产、文件、sensor、check 和运行结果均不进入本 job 依赖。代码范围以 `orchestrator` 为根，不使用 Prod 的调度、数据库或 `DatasetDefinition`。

## 2. 下载与字段合同

使用 `TushareDownloader.download(DownloadTask(...))`，本地登记 `margin` v1 和独立 `http_pro` 绑定。`BY_POINT` 的 `points` 传一个 `YYYY-MM-DD`，下载器转成 `trade_date=YYYYMMDD`，显式发送完整字段。正式更新与单日补取不传 `exchange_id`，保留已发布的上交所、深交所和北交所汇总。接口虽支持交易所过滤、日期区间和页参数，更新入口只接收一个交易日。无交易日或发布尚未齐备的响应不得生成空分区。 [Tushare 本地说明 58](../../../docs/sources/tushare/股票数据/两融及转融通/0058_融资融券交易汇总.md) · [线上说明](https://tushare.pro/document/2?doc_id=58)

字段顺序固定为 `trade_date, exchange_id, rzye, rzmre, rzche, rqye, rqmcl, rzrqye, rqyl`。前两列是非空 `VARCHAR`，日期保留源字符串。其余七列按源文档的浮点数，拟存 `DOUBLE`，源值单位和合法空值保留。`rzye`、`rzmre`、`rzche`、`rqye`、`rzrqye` 单位为元，`rqmcl`、`rqyl` 保留源证券数量单位。写前按同次 `UnitResult.observed_field_sets` 核对每个响应字段集合，按字段名投影到固定物理顺序。浮点类型以真实 HTTP 值和 Parquet 读回对账确定，不对源值做固定小数位舍入。

源文档枚举三家交易所，2026-11-27 实测各一行，业务键唯一。每交易所只有一条汇总，单日正常一份响应即可覆盖这个固定范围。拟使用单请求模式并按接口 4,000 行上限做截断保护。新增交易所或源端键与日期合同变化时，先校准本数据集合同。不会由汇总记录推导逐证券覆盖。

## 3. 开市日、源端可用性与触发

北京时间开市日从 08:30 开始。读取已有 `silver_trade_calendar` 中 `SSE` 的 `is_open/pretrade_date`，只使用本数据集已批准范围内的开市日。注册 sensor 注册自己的分区，不提交业务 job。更新 sensor 优先选择获批日更范围内最早未就绪的日期，正常每日对应上一个开市日。长停机超出 [DG 日常连续性范围](dagster-data-pipeline-performance-governance.md#82-长停机和历史空洞走专项恢复) 时由本资产独立补取。

进入时间窗口、检查分区和本 job 运行状态后，做一次经共享下载器的目标日汇总探测。当前日期范围中须核对 `SSE`、`SZSE`、`BSE`；北交所历史资格和异步发布时间以真实证据定稿。若源响应只有一部分应发布的交易所，保留等待原因，下一次符合窗口时重查。同一日只有待发布且无活动运行时提交一个 `RunRequest`，由 `build_asset_update_run_key(subject="raw_tushare_margin", unit_id=D)` 生成，业务日期仍取显式分区。cursor 只记录本 sensor 的目标日、最近探测时间和结果。Tushare 文档称汇总最晚 09:05 更新完，深市和北交所周五数据在周一上午更新。窗口结束、轮询间隔和失败重跑条件以自然发布时间及实际请求耗时定稿。两个 sensor 初始为 `STOPPED`。

## 4. 校验、落盘和恢复

| Check | 对账要求 |
| --- | --- |
| `raw_tushare_margin_source_contract_check` | 检查 9 个物理列（`hive_partitioning=false`）、顺序、类型及可空规则。即使产品暂不使用，`rqyl` 和 `rzche` 也必须保存。写入前每个源响应的列集合须符合合同。 |
| `raw_tushare_margin_partition_coverage_check` | `trade_date, exchange_id` 都应非空且唯一，日期等于分区，实样确认应发布的交易所各一条，完成下载交付的行数与文件行数一致。源端缺市场、重复或者错日均不可发布。 |

候选和 checkpoint 在 `/Volumes/datasource/data_lake_staging/margin/run_id=<run_id>/trade_date=<D>/`，正式文件为 `/Volumes/datasource/data_lake/raw/tushare/margin/trade_date=<D>/part-000.parquet`。通过现有 DuckDB 连接、候选校验与同设备 `os.replace()` 完成逐文件提升。只由本资产写自己的文件。候选前中断重取一天。提升前记录候选指纹和目标，提升后记录读回指纹和行数。提升后未出事件时核对 checkpoint 和正式文件，匹配才复用并恢复本分区的正常事件和 checks；未知文件或冲突交由运营确认。写前和正式 checks 用相同的本数据集校验语义。事件元数据记录业务日期、交易所集合、源行数、分页完成状态和文件指纹。

## 5. 预算与验收

- 2026-11-27 实样为 3 行 × 9 列，正常每轮发布探测 1 个逻辑请求，发布作业另 1 个，候选 1 份、正式 1 份。若本轮一开始即齐备，源请求为 `1+1`。共享下载器现有每逻辑请求最多 1 次首发加 3 次瞬时失败重试；完整下载正常 1 页，最多 4 次发送，另计探测。恢复匹配已有文件时只读 1 个 checkpoint 和 1 份正式文件即可，重新下载时再计一个单日单元。
- update sensor 每轮只查本分区和最近一条相关活动运行、目标 materialization（如存在）及对应 2 个 checks；只读 1 份日历文件。未就绪轮次用最终批准的时段和间隔复算，当轮最多一次样本任务。真实首发、等源、候选、读回及恢复耗时和空间基准待隔离样本测量，公共 HTTP 超时与重试以 `ConfigurationSnapshot` 为边界，不拿它充当每个 tick 的用时承诺。
- 隔离测试覆盖周一 11-30 取 11-27、08:30 前无任务、齐备三交易所、暂缺深市或北交所、错日、重复键、缺不常用列、有合法空值、读回与下载九列逐值对账。故障测试覆盖下载取消、提升前中断、提升后恢复和已完成重跑。断言 job 的唯一目标及两项 check 的分区与本资产一致，独立断开其余三项仍可运行。
- 开发前确认本数据集正式 HTTP 单日响应和字段类型，记录自然时段的沪深北到齐时间与探测预算。正式运行经批准后，用正常开市日和周五发布样本分别对账；初始生效日和历史补取范围另定。
