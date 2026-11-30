# DG 融资融券交易汇总 Raw 详细设计 v1

状态：2026-11-30，融资融券交易汇总 DG Raw 已实现，2026-11-27 正式单分区和首批三个历史样本均已通过验收。两个 sensor 已启用，首次自动日更待观察。业务范围及指标公式见[接入方案](dagster-market-margin-raw-onboarding-plan-v1.md)。

## 1. 资产与独立执行入口

| 对象 | 设计 |
| --- | --- |
| 数据集、资产、分区 | `margin`，`raw_tushare_margin`，`cn_a_margin_trade_days`，`trade_date_partition_raw_margin`。每个交易日一个分区。 |
| job 和 sensors | `raw_tushare_margin_update_job` 只选择此资产及两个检查。`margin_trade_day_sensor` 只登记本资产分区，`raw_tushare_margin_update_job_sensor` 只调度本 job。 |
| 代码落点 | 独立的 `tushare_download/contracts/margin.py`、`defs/assets/margin.py`、`defs/io/margin_raw.py`、`defs/checks/margin_checks.py`、`defs/jobs/margin_update.py` 和 `defs/sensors/margin_trade_day_sensor.py`、`defs/sensors/raw_tushare_margin_update_job_sensor.py`。路径、目录、分区和传输绑定按现有入口登记。 |

本资产登记为行情数据 `quote`、Tushare Raw 源镜像，直接从 Tushare 取数，目录写入策略为 `PARTITION_FILE_ATOMIC_REPLACE`，事件策略为 `DAGSTER_RUN_ONLY`。字段 schema 由本数据集合同声明，再登记到 `LAKE_ASSET_CATALOG` 与资产定义元数据。两类 sensor 分别通过现有 `build_sensor_tags` 标为 `quote_data/partition/partition_registration` 与 `quote_data/raw/asset_update`。其它三项资产、文件、sensor、check 和运行结果均不进入本 job 依赖。代码范围以 `orchestrator` 为根，不使用 Prod 的调度、数据库或 `DatasetDefinition`。

## 2. 下载与字段合同

使用 `TushareDownloader.download(DownloadTask(...))`，本地登记 `margin` v1 和独立 `http_pro` 绑定。`BY_POINT` 的 `points` 传一个 `YYYY-MM-DD`，下载器转成 `trade_date=YYYYMMDD`，显式发送完整字段。正式更新与单日补取不传 `exchange_id`，保留已发布的上交所、深交所和北交所汇总。接口虽支持交易所过滤、日期区间和页参数，更新入口只接收一个交易日。无交易日或发布尚未齐备的响应不得生成空分区。 [Tushare 本地说明 58](../../../docs/sources/tushare/股票数据/两融及转融通/0058_融资融券交易汇总.md) · [线上说明](https://tushare.pro/document/2?doc_id=58)

字段顺序固定为 `trade_date, exchange_id, rzye, rzmre, rzche, rqye, rqmcl, rzrqye, rqyl`。前两列是非空 `VARCHAR`，日期保留源字符串。其余七列按源文档使用可空 `DOUBLE`，保留源值单位和合法空值。`rzye`、`rzmre`、`rzche`、`rqye`、`rzrqye` 单位为元，`rqmcl`、`rqyl` 保留源证券数量单位。写前按同次 `UnitResult.observed_field_sets` 核对响应字段集合，按字段名投影到固定物理顺序。数值不按固定小数位舍入。

2026-11-30 用 DG 共享下载器原生 HTTP 读取 2026-11-27。实际发送 1 次，仅传交易日期 `20261127` 和显式 9 列，完成 1 页，沪深北各 1 行，全部数值由 HTTP 按十进制解析且在样本中通过 `DOUBLE` 往返对账。实测请求和本次解析合计 0.135 秒。正式下载采用单请求策略，以源文档 4,000 行作为截断保护。适用范围为按现行规则有沪深北汇总的交易日，早期历史范围另行核实。

## 3. 开市日、源端可用性与触发

北京时间开市日从 08:30 开始。读取已有 `silver_trade_calendar` 中 `SSE` 的 `is_open/pretrade_date`。初次从上一个开市日开始注册。此后以 2026-11-27 为日更起点，与最近 10 个开市日取交集检查漏登记与未就绪日期，先处理最早的一天。注册 sensor 每轮只登记一个本资产分区。历史日期登记不改变日更起点。超出 [DG 日常连续性范围](dagster-data-pipeline-performance-governance.md#82-长停机和历史空洞走专项恢复) 的历史缺口由本资产独立补取。

进入时间窗口、查分区事件、两项 check 和本 job 状态后，通过共享下载器探测目标日。须收到 `SSE`、`SZSE`、`BSE` 各一条。源端未齐时记录原因并在窗口内重查。探测从 08:30 开始，初始间隔 300 秒，窗口至 09:30，依据是 [Tushare 说明](https://tushare.pro/document/2?doc_id=58) 的 09:05 以及同一接口 [已有运行窗口和轮询间隔](../../../docs/datasets/margin-dataset-development.md#2-自动探测与时间规则)。周五深市和北交所汇总在周一上午更新。日更到窗口外仍未齐时，下一开市日继续检查，运营也可独立补取。未形成正式投递且无运行时，最多提交一个 `RunRequest`，由 `build_asset_update_run_key(subject="raw_tushare_margin", unit_id=D)` 生成，日期仍取显式分区。已提交的作业失败或取消时由运营在 Dagster 中重试。cursor 记录选择日期、判断和证据。两个 sensor 初始为 `STOPPED`。

## 4. 校验、落盘和恢复

| Check | 对账要求 |
| --- | --- |
| `raw_tushare_margin_source_contract_check` | 检查 9 个物理列（`hive_partitioning=false`）、顺序、类型及可空规则。即使产品暂不使用，`rqyl` 和 `rzche` 也必须保存。写入前每个源响应的列集合须符合合同。 |
| `raw_tushare_margin_partition_coverage_check` | `trade_date, exchange_id` 都应非空且唯一，日期等于分区，实样确认应发布的交易所各一条，完成下载交付的行数与文件行数一致。源端缺市场、重复或者错日均不可发布。 |

候选和 checkpoint 在 `/Volumes/datasource/data_lake_staging/margin/run_id=<run_id>/trade_date=<D>/`，正式文件为 `/Volumes/datasource/data_lake/raw/tushare/margin/trade_date=<D>/part-000.parquet`。写入前检查两个目录所在设备一致且有可用分配块。现有 DuckDB 候选写入器逐值核对，经同设备 `os.replace()` 提升。候选提交前中断重取一天。提升前记录候选所属运行、指纹、源端行数与目标，提升后以正式文件读回验证并记录完成。如果中途失败，通过 Dagster 的原运行重试读取 checkpoint。已发布日再次执行时可以从同日期最近的 materialization 找到 checkpoint。匹配的候选用于继续提升，匹配的正式文件用于恢复事件和 checks。未知或冲突文件交由运营确认。写前和正式 checks 使用同一套校验。事件记录业务日期、交易所集合、源行数、请求数、页数、完成状态和指纹。

## 5. 预算与验收

- 2026-11-27 实样为 3 行 × 9 列，正常每轮发布探测 1 个逻辑请求，发布作业另 1 个，候选 1 份、正式 1 份。若本轮一开始即齐备，源请求为 `1+1`。共享下载器现有每逻辑请求最多 1 次首发加 3 次瞬时失败重试；完整下载正常 1 页，最多 4 次发送，另计探测。恢复匹配已有文件时只读 1 个 checkpoint 和 1 份正式文件即可，重新下载时再计一个单日单元。
- 每个 sensor 每轮最多读取 1 份日历。update sensor 最多查询 10 个分区的最近 materialization，每个对应 2 个 checks 和 1 个文件指纹，并只探测首个待发布日，查询该日最近 1 次运行。08:30 至 09:30 以 300 秒间隔计算，同一自然日最多 13 次探测任务，实际轮次可能更少。探测在 Dagster 的 sensor 超时前为一次公共 HTTP 请求预留 `ConfigurationSnapshot.request_timeout_seconds`，超时前主动停止继续下载或重试。实际等源时长须在正式运行时观测。
- 隔离测试覆盖周一 11-30 取 11-27、08:30 前无任务、齐备三交易所、暂缺深市或北交所、错日、重复键、缺不常用列、有合法空值、读回与下载九列逐值对账。故障测试覆盖下载取消、提升前中断、提升后恢复和已完成重跑。断言 job 的唯一目标及两项 check 的分区与本资产一致，独立断开其余三项仍可运行。
- 正式运行获批后，再用正常开市日和周五发布样本对账自然到齐时间、运行耗时和正式分区。隔离写入只使用临时 Lake 和临时 Dagster instance。

## 6. 开发审计

| 验收项 | 结果 |
| --- | --- |
| 真实来源和字段 | 共享下载器一次真实请求，获得 2026-11-27 的沪深北三条数据。隔离测试复用实样，经正式下载器登记和请求构造、临时 DG 作业、DuckDB 写入和 Parquet 读回，9 列逐值一致。该文件为 1,338 字节。 |
| 独立日更 | 全项目定义通过加载校验，作业只选择融资融券交易汇总 Raw 和两个检查。周一选中上周五，08:30 前和休市日无源请求，交易所尚未齐备时等待。两 sensor 均默认停止。 |
| 质量和恢复 | 隔离测试核对缺市场、重复、错日期、缺列、物理类型错误、合法空值、取消和探测超时。候选前中断重新下载一次，提升前已有记录或提升后未发事件的重试均复用文件。原文件来源不明时保留现场。 |
| 正式验收 | 开发阶段在隔离环境完成，正式单分区验收见第 7 节。 |

22 项融资融券交易汇总隔离用例和 8 项下载器注册回归通过。资产目录 12 项、运行合同 113 项均通过仓库隔离入口。隔离测试入口为 `orchestrator/tests/test_margin_raw.py`。正式运行时长见第 7 节，正式源响应字节和进程峰值内存未测。

## 7. 2026-11-27 正式单分区验收

管理员重载正式 DG 后批准单跑 2026-11-27。只读预检确认 `orchestrator/__repository__` 已加载、专属 job 只含此 Raw 资产、两项 blocking check 绑定同一分区，两个 sensor 均处于 `STOPPED`。SSE 正式日历确认该日开市，该分区尚未登记，未发现同日运行或目标文件，候选目录与 Raw 位于同一设备且有可用空间。

工作目录为 `/Users/congming/github/goldenshare/lake_console/orchestrator`，通过现有 `http://127.0.0.1:3000/graphql` 提交至正式队列。使用 job 返回的单日原生配置和标签。操作命令如下，临时文件验收后移除。

```sh
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-margin-accept-20261127.oSimw7pM/control.py register
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-margin-accept-20261127.oSimw7pM/control.py launch
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-margin-accept-20261127.oSimw7pM/control.py verify <run_id>
```

只登记 `cn_a_margin_trade_days` 的一个日期并提交一次原 job。读取该次运行、对应物化与两项检查，打开一份正式 Parquet 核对沪深北各一行、全部 9 个物理列及其指纹。正常下载一页，同页瞬时错误重试沿用共享下载器预算。两个 sensor 保持停止。若提交响应不明，先查询正式同日运行记录。若运行失败，本轮保留现场，恢复依据见第 4 节。

正式验收通过。同日只找到一个运行，状态 `SUCCESS`，自运行开始至结束 5.551 秒。共享下载器发送 1 次请求，完成 1 页。正式 Parquet 为 1,338 字节，沪深北各一行，9 个物理列的字段名、顺序和类型均符合第 2 节，文件 SHA-256 与本次物化记录一致。源字段检查和分区覆盖检查均通过，均关联 2026-11-27 的同一物化记录 `8464303`。复核时两个 sensor 仍为 `STOPPED`。 [正式运行](http://127.0.0.1:3000/runs/58210cf2-24a3-4df5-a656-013794e7c49d)

## 8. 正式 sensor 启用

管理员批准启用融资融券交易汇总的两条 sensor，按[接入方案第 6 节](dagster-market-margin-raw-onboarding-plan-v1.md#6-启用汇总和明细的四条-sensor)的原生入口执行。启用预检复核 11 月 27 日的正式文件和运行，下一开市日 12 月 1 日北京时间 08:30 起检查 11 月 30 日分区。

北京时间 20:42 启用后读回两条均为 `RUNNING`。首次自然检查中分区已登记，更新检查处于探测窗口之外。盘点时 DG Raw 和正式分区登记均只有 2026-11-27 一天。

## 9. 历史回补范围

管理员确认从 2013-01-04 开始，衔接已正式验收的 2026-11-27，当前历史缺口 3,374 个开市日。2013-01-04 源汇总实测沪深各一条，北交所汇总在 2023-02-10 的有界查询为空，2023-02-13 返回一条。历史回补独立按日期校验当时应有交易所，沿用按日下载及一分区一个文件的合同。日期分段校验已开发，正式批量方案见第 10 节的验收顺序。 [历史范围与源样本](dagster-market-margin-raw-onboarding-plan-v1.md#7-两融历史回补起点)

## 10. 历史回补第一步

管理员已确认第一阶段。先完成融资融券交易汇总的历史覆盖校验，再用原独立 job 验收三个指定交易日。范围为 DG Raw、该资产的两项检查和两个汇总 sensor 的日更日期选择。融资融券交易明细后续独立推进。

| 样本交易日 | 共享下载器实测 | 改动前的 DG 覆盖判断 |
| --- | --- | --- |
| 2013-01-04 | 1 次请求、1 页、9 列，沪深各 1 行，用时 0.107 秒 | 因缺北交所拒绝 |
| 2023-02-10 | 1 次请求、1 页、9 列，沪深各 1 行，用时 0.365 秒 | 因缺北交所拒绝 |
| 2023-02-13 | 1 次请求、1 页、9 列，沪深北各 1 行，用时 0.113 秒 | 覆盖通过 |

三份响应都通过数值的 `DOUBLE` 往返核对。按北交所上线日期，在 `defs/io/margin_raw.py` 的源校验、候选和正式文件校验共用同一日期口径。2023-02-13 前应有沪深，上线日起应有沪深北，各市场一条。资产事件根据实际覆盖记录交易所集合，不给 2023-02-13 前的记录补北交所空行。九字段、源参数、日期唯一键、单文件路径、指纹和原子提升继续使用既有合同。 [北交所启动公告](https://www.bse.cn/important_news/200015060.html)

两个汇总 sensor 原先在 `load_margin_window` 中以最早登记的分区作为日更起点。使用正式交易日历复算，12 月 1 日本来只选 11 月 27 日、11 月 30 日。若先登记 2013-01-04，原查询会扩到 11 月 17 日至 11 月 30 日，把八个历史缺口提到 11 月 30 日前处理。回补前将汇总日更起点固定为原正式生效日 2026-11-27，让历史登记独立于日更选择。尚无日更分区时，沿用从上一开市日登记的初始行为。已有日更分区时，在该起点和最近 10 个开市日之间补日更缺口。两个 sensor 已有的启动时间、间隔、run key 和游标沿用现行定义。

只在新版本隔离通过并由管理员重载后，按批准的范围登记并运行表中的三个日期。每个日期只走 `raw_tushare_margin_update_job`，预计 3 个分区、3 个正常源请求、3 份候选和 3 份正式文件，原生运行产生 3 条物化及 6 条检查通过记录。每个日单元原子发布，失败或中断按第 4 节的 checkpoint 处理。已成功的同日文件和事件复核后跳过；读取结果不明时先查正式运行，再决定续做。覆盖不符的分区留待复核。历史写入沿用正式安装实例、Lake 与 staging，使用原 job 的单分区配置。执行前补记精确操作命令和该次运行的监控与恢复条件。

隔离验收覆盖两个历史日期段的成功样本、同段缺市场、重复市场、错日期、后段缺北交所、正式 check 与事件覆盖一致。加登记 2013-01-04 的反例验证两个日更 sensor 仍选 11 月 27 日、11 月 30 日。正式三个样本逐日检查物理九列、各市场一行、文件与事件指纹、两项检查及已开启的两个 sensor 状态。额外核对现有 11 月 27 日成功结果。

全范围 3,374 日预期 3,374 个成功单日运行、3,374 份正式文件、3,374 条物化及 6,748 条检查通过记录。用日历、物理文件、登记和物化日期集合对账，检查结果按批量统计及异常日期抽查。当前正式队列并发上限为 1。仅以 11 月 27 日单次运行 5.551 秒机械外推，3,374 次运行的执行时间合计约 5 小时 12 分钟，排队、重试、故障续跑和验收额外计入。正式样本测量这几项开销后再确定每批规模和时间段，并在日更窗口及在途任务约束下推进。正式批次本轮尚未启动。

隔离验收通过。三个历史样本都写出 9 列并通过两项检查，错日、重复市场、缺市场和北交所上线前出现北交所记录均被拦截。登记 2013-01-04 后，两个日更 sensor 的测试仍选择 11 月 27 日、11 月 30 日。汇总、明细和共享下载器回归 73 项通过，资产目录 12 项及运行合同 113 项通过。新校验器只读核对既有正式 11 月 27 日文件，仍为沪深北三行，字段和文件指纹一致。正式样本验收见第 11 节。

## 11. 历史三个样本的正式验收

管理员已重载并批准验收。加载结果包含按日期校验交易所的汇总资产和检查，原独立 job 只选择汇总 Raw，两项检查均属同一动态分区。三天均开市，均无已登记分区、同日运行和正式文件。11 月 27 日原文件指纹一致。四条 sensor 均为 `RUNNING`，保留现有状态和日更日期范围。

在 `/Users/congming/github/goldenshare/lake_console/orchestrator` 工作目录通过正式 `http://127.0.0.1:3000/graphql` 的 `orchestrator/__repository__` 执行。逐日确认目标仍为空、登记该日、取原生分区配置和标签、只提交一次，再按返回的运行 ID 验证。当前日通过后才执行下一日。

```sh
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-margin-history-accept.h3dZGeIm/control.py preflight
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-margin-history-accept.h3dZGeIm/control.py submit 2013-01-04
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-margin-history-accept.h3dZGeIm/control.py verify 2013-01-04 <run_id>
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-margin-history-accept.h3dZGeIm/control.py submit 2023-02-10
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-margin-history-accept.h3dZGeIm/control.py verify 2023-02-10 <run_id>
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-margin-history-accept.h3dZGeIm/control.py submit 2023-02-13
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-margin-history-accept.h3dZGeIm/control.py verify 2023-02-13 <run_id>
```

预算为 3 个分区、3 个成功运行、3 次正常源请求和 3 份正式 Parquet，重试依共享下载器配置。终验读取同日运行、物化、两项检查、正式 Parquet 日期和交易所键及文件指纹。若提交结果不明，先查询该日运行，按已创建的运行继续读回。失败按第 4 节保留现场，本次不重复提交。结束后复核四条 sensor 状态、11 月 27 日文件和三个日期的单次运行，并清理临时控制文件。

| 交易日 | 正式文件覆盖 | 行数 | 物理列数 | 运行用时 | 正式运行 |
| --- | --- | ---: | ---: | ---: | --- |
| 2013-01-04 | SSE、SZSE | 2 | 9 | 6.101 秒 | [53aa8bd0](http://127.0.0.1:3000/runs/53aa8bd0-44a0-4dfc-a763-383c7d15e2bd) |
| 2023-02-10 | SSE、SZSE | 2 | 9 | 5.619 秒 | [f383a24f](http://127.0.0.1:3000/runs/f383a24f-29c4-4bfe-87c8-e79dffec4137) |
| 2023-02-13 | BSE、SSE、SZSE | 3 | 9 | 5.878 秒 | [637c461e](http://127.0.0.1:3000/runs/637c461e-e94e-4c32-afea-9d1537d1cdd0) |

三个分区各成功运行一次、各用 1 次源请求并完成 1 页，3 份文件共 7 行。6 条检查均通过，每日两项关联当天同一次物化。独立读回核对交易日期、交易所唯一键、全部物理列和文件指纹。收尾复核四条 sensor 仍为 `RUNNING`，2026-11-27 原文件指纹一致。汇总在既定历史范围内剩余 3,371 个日期待补，正式批次仍需按共用队列安排。
