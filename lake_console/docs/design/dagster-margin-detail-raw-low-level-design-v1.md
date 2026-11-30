# DG 融资融券交易明细 Raw 详细设计 v1

状态：2026-11-30，按已确认方案细化，待评审。原始数据范围与业务指标见[接入方案](dagster-market-margin-raw-onboarding-plan-v1.md)。本项维护逐证券原始明细，独立运行和验收。

## 1. 资产与独立执行入口

| 对象 | 设计 |
| --- | --- |
| 数据集、资产、分区 | `margin_detail`，`raw_tushare_margin_detail`，`cn_a_margin_detail_trade_days`，`trade_date_partition_raw_margin_detail`。同一交易日内全部证券完成分页后提交一个文件。 |
| job 和 sensors | `raw_tushare_margin_detail_update_job` 只选本资产与两项 checks。`margin_detail_trade_day_sensor` 注册本分区，`raw_tushare_margin_detail_update_job_sensor` 只调度本 job。 |
| 代码落点 | 独立的 `tushare_download/contracts/margin_detail.py`、`defs/assets/margin_detail.py`、`defs/io/margin_detail_raw.py`、`defs/checks/margin_detail_checks.py`、`defs/jobs/margin_detail_update.py`、`defs/sensors/margin_detail_trade_day_sensor.py`、`defs/sensors/raw_tushare_margin_detail_update_job_sensor.py` 和 `defs/source_readiness/margin_detail.py`。 |

登记为行情数据 `quote`、Tushare Raw 源镜像，来源为 Tushare 直取，写入与事件策略分别为 `PARTITION_FILE_ATOMIC_REPLACE`、`DAGSTER_RUN_ONLY`。Catalog、schema metadata、分区和路径在本资产的开发提交内同步登记。注册与更新 sensor 使用 `quote_data/partition/partition_registration`、`quote_data/raw/asset_update` 两组既有 tags。认定明细完成只依赖本接口的源响应、覆盖和本资产记录，汇总 `margin` 和其余两项均无运行依赖。Prod 历史证据只供文档对照。

## 2. 下载单元与字段合同

使用共享 `TushareDownloader`，登记 `margin_detail` v1 和独立 `http_pro` 绑定。正式单元为 `BY_POINT` + 一个 `YYYY-MM-DD`，实际 `trade_date=YYYYMMDD`。正式更新不按 `ts_code` 筛选，保留现行源端返回的沪深京股票和 ETF 等证券。`ts_code` 只供私有发布样本及获批验证使用，不进入运营补录入口。长日期区间仅可经获批历史方案拆成单日，未确定回补起始日。 [Tushare 本地说明 59](../../../docs/sources/tushare/股票数据/两融及转融通/0059_融资融券交易明细.md) · [线上说明](https://tushare.pro/document/2?doc_id=59)

- 字段严格按 `trade_date, ts_code, name, rzye, rqye, rzmre, rqyl, rzche, rqchl, rqmcl, rzrqye` 显式请求。`trade_date` 和 `ts_code` 是非空 `VARCHAR`，`name` 可空 `VARCHAR`。八个数值字段采用与源文档浮点类型相符的 `DOUBLE` 草案，保留原单位、合法空值和小数。`rzye`、`rqye`、`rzmre`、`rzche`、`rzrqye` 用元，`rqyl`、`rqchl`、`rqmcl` 保存源数量。`name` 列缺失、`name=NULL` 两种情况分别验收。
- 分页拟用 `limit=1000`、`offset` 从 0 递增 1000。该页长已有 [2026-07-30 真实分页对账](../../../docs/datasets/margin-detail-low-level-design-v1.md#7-2026-08-0203-历史证据)。DG 共享下载器验证用 11-27 同日的键集重新对账。缺列或未完整分页的单元不能进入候选。完整分页检查依赖 `UnitResult.termination.all_scopes_complete` 及实际接收行数，短页／整页后空页结束行为另用真实 HTTP 验证。
- 2026-11-27 已获批全日请求返回 4,492 行、4,492 个唯一业务键，沪 2,019、深 2,119、北 354，日期一致、11 列齐全。MCP 文本约 1.01 MB，数值不是 Parquet 字节数或 DG 稳态内存。未分批的一次 MCP 结果不能证明同一日 `limit/offset` 无漏页，当期分页须用该获批样本作为键对账目标。

## 3. 日更与覆盖判断

本资产的独立更新 sensor 从北京时间 08:30 起检查开市日。日期来自已有 `silver_trade_calendar` 的 `SSE pretrade_date`，先登记本资产目标分区，再按批准范围取最早未就绪日期。正常开市日只更新上一交易日。已匹配当前分区成功证据、存在活动本 job、尚未到窗口均结束当轮，无外部 API 请求。自动提交使用 `build_asset_update_run_key(subject="raw_tushare_margin_detail", unit_id=D)`，每 tick 最多发一个本 job。cursor 保留该日期最近的探测时间与市场状态。两 sensor 初始 `STOPPED`。

以 2026-11-27 已核实的沪、深、北代表证券 `600000.SH`、`000001.SZ`、`920992.BJ` 作为首批探测候选。探测通过同一下载器的私有 `ts_code` 过滤，核对日期、证券代码与字段。启用前复核样本仍可用于该市场发布观察；样本资格变化交由本任务单独核实，样本缺失不直接等于市场缺失或可发布零行。实测尚未给出明细 09:05 完成的保证，轮询与截止由自然发布时间及开销决定。

市场探测只判断各市场是否开始返回。正式资产独立完成所有分页，核对目标日、唯一键、应发布市场和源端交付数。若全日仍缺应有市场，本日文件不发布。4,492 行只用于预算及验收样本。交易所汇总可能包含已调出标的余额，不能要求本明细加总与汇总相等。若以后出现市场内部晚补数据，须取得同日完整源证据再制定扩大覆盖规则。

## 4. 校验、写入和恢复

| Check | 对账要求 |
| --- | --- |
| `raw_tushare_margin_detail_source_contract_check` | 检查 11 个物理列、顺序、类型及可空规则。利用 `UnitResult.observed_field_sets` 写候选前检查每页字段。`rqchl` 或 `name` 缺列失败，历史 `name=NULL` 保留。`rqye`、`rzrqye` 的小数按源浮点类型逐值对账。 |
| `raw_tushare_margin_detail_partition_coverage_check` | 核对 `trade_date, ts_code` 非空且唯一、日期等于分区、同次下载的分页结束证明和交付行数、应发布市场是否出现，并与正式文件行数对账。应用业务 A 股过滤不进入 Raw。 |

正式文件 `/Volumes/datasource/data_lake/raw/tushare/margin_detail/trade_date=<D>/part-000.parquet`，候选和 checkpoint 位于 `/Volumes/datasource/data_lake_staging/margin_detail/run_id=<run_id>/trade_date=<D>/`。一日结果交付后通过现有连接写一份候选，用 DuckDB 集合操作检查字段、日期、重复键和行数，同设备原子提升。checkpoint 保存该文件的候选指纹、发布前意图、实际读回指纹和行数。下载或候选中断从本日第 0 页重新取数；提升后中断先读回并核对匹配的 checkpoint 后复用，指纹冲突停止。独立 job 允许重跑一个已登记交易日。正式元数据记录页、行、市场、路径和指纹，同分区的 checks 对应本次 materialization。

## 5. 预算和验收

- 4,492 行 × 11 列，1,000 行页长的预算为 `1000×4+492`，即 5 页。每轮发布探测最多 3 个精确证券样本，三样本都到时日更路径为 `3+5=8` 个逻辑请求。每个逻辑页默认最多 4 次发送，样本负载下 5 页最多 20 次正式下载发送，另计有界探测。超过 5 页属于可测的数据增长并继续按合同分页；每个运行的请求预算、峰值内存、Parquet 字节和 deadline 用获准实际 HTTP 样本冻结。仅在单日 `UnitResult` 与该日候选内占用内存。当前留存的 MCP 文本大小不充当 spill 或磁盘上限。
- 每个 tick 只读已有日历文件和本资产目标分区、最近活动运行、同分区最新 materialization 和 2 项 checks；缺上游或日历不明时无源请求。以单个待行动日期计算，每次最多 3 个样本任务的上限，测量每 tick 用时及各轮发送后再冻结间隔。中断前没有正式文件时，重来约 5 个逻辑页和一份候选；已提升匹配时恢复只读 1 个 checkpoint 和 1 个文件。正常验收再核对源记录和正式文件的全列值。
- 隔离测试覆盖满页续取、正常短页、整页终止空页、页字段漂移、少 `name` 或 `rqchl`、2018 年 `name=NULL`、ETF 带小数、交易所单边提前发布、重键、错日、零结果、取消与同日续跑。明确检查 4,492 行样本全部列能按键读回，市场分布和键值与独立样本对账。
- 开发前以获准 DG HTTP 小页样本与已有单日 4,492 键对账，确认价格和金额小数的浮点读回语义，测量探测时间、完整性核验和恢复预算。已获批的 MCP 全日只读核验和首次正式写入分别记证。
