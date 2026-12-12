# DG 同花顺板块列表低层设计 v1

2026-12-12 评审稿 · `ths_index` · [接入方案](dagster-ths-index-onboarding-plan-v1.md) · [源字段](../../../docs/sources/tushare/股票数据/打板专题数据/0259_同花顺概念和行业指数.md) · [Tushare 接口说明](https://tushare.pro/document/2?doc_id=259)

## 1. 拟新增的资产与调用链

本稿用于评审同花顺板块列表的独立接入，尚未注册资产。路径相对 [orchestrator](../../orchestrator/src/orchestrator)。复用[每日涨跌停名单](dagster-limit-list-d-onboarding-low-level-design-v1.md)的下载、单日文件和作业组织方式，按本数据集定义日期与覆盖。只写 Raw 和 Silver，不生成 Gold，不改 Prod、现有 API 或前端。

| 位置 | 拟实现的职责 |
| --- | --- |
| [下载合同](../../orchestrator/src/orchestrator/tushare_download/contracts/limit_list_d.py)同目录 `ths_index.py`、`contracts/__init__.py`、`dataset_transport_mapping.py` | 登记 `ths_index`、固定字段和模式，绑定 `http_pro`。沿用现有连接配置和重试策略，不切换 SDK |
| [资产目录](../../orchestrator/src/orchestrator/defs/catalog/lake_assets.py)、`defs/run_contracts/ths_index.py`、`defs/paths.py` | 在 `board` 组、`QUOTE_DATA` 域登记 `raw_tushare_ths_index` 和 `silver_ths_index`，逐层登记来源、列、键、分区模型、检查、性能说明 |
| `defs/partitions.py` 和 [板块分区注册参考](../../orchestrator/src/orchestrator/defs/sensors/dc_board_partition_sensor.py) | 独立动态分区 `cn_a_ths_index_trade_days`，用交易日历注册范围内的 ISO 日期。分区存在只证明该日期已登记 |
| `defs/{assets,io,jobs}/ths_index.py`、`defs/checks/ths_index_checks.py`、`defs/sensors/ths_index_sensor.py`、`definitions.py` | 前置为上交所开市日历 `silver_trade_calendar`。`raw_ths_index_update_job` 只更新目标日两层。各层资产名加 `_partition_contract_check`，与资产使用相同分区，Raw 检查通过后再生成 Silver |

正式文件拟为 `/Volumes/datasource/data_lake/{raw,silver}/board/ths_index/snapshot_date=YYYY-MM-DD/part-000.parquet`。每层每天一个文件。`snapshot_date` 只在路径和元数据表示采集日，不给源记录加虚构交易日。用 `hive_partitioning=false` 验证实际列。

### 公共下载组件

正式取数统一参照[每日涨跌停名单的调用](../../orchestrator/src/orchestrator/defs/io/limit_list_d.py#L115)，从 [TushareDownloader.load()](../../orchestrator/src/orchestrator/tushare_download/download_api.py) 取得下载器，在 `with downloader.download(task, control=…, on_progress=…) as stream` 内消费 `UnitResult`。首采、日更和同日恢复均提交一个 `DownloadTask("ths_index", DownloadMode.SNAPSHOT)`。无时间输入，采集日只决定交付目标。

按[公共组件的设计](dagster-tushare-download-component-low-level-design-v1.html)复用合同注册、参数构造、分页、HTTP 请求、同页重试、取消和进度报告。业务层只决定范围与调度，校验交付结果并写入文件。不得自行调用 HTTP、SDK 或另写下载循环。验收要验证正式注册可解析、真实请求参数和次数、重试时的偏移与取消后无新请求。隔离验证的临时合同和计量代码不进入正式任务。

## 2. 源合同与物理列

一个目标日只生成一个 `SNAPSHOT` 单元。[请求构造](../../orchestrator/src/orchestrator/tushare_download/request_builder.py)显式传下表六列，不传代码、市场、分类、日期或分页参数。[分页判断](../../orchestrator/src/orchestrator/tushare_download/page_download.py#L71)采用策略 1，`truncation_limit=5000`，满额且没有一致的源总数就不能确认完整。不按板块循环。源没有可用的历史时点或区间输入。采集日在调度和文件中表达。

| 业务含义与字段 | 源类型 | Raw → Silver | 约束及用途 |
| --- | --- | --- | --- |
| 板块代码 `ts_code` | 字符串 | VARCHAR → VARCHAR | 必填，保留完整代码，分区内唯一 |
| 板块名称 `name` | 字符串 | VARCHAR → VARCHAR | 可空，保留当日名称 |
| 成分个数 `count` | 整数 | INTEGER → INTEGER | 可空，保留源值，仅展示 |
| 市场 `exchange` | 字符串 | VARCHAR → VARCHAR | 用于选取 A 股。未标明市场的记录保留并单列，不猜市场 |
| 上市日期 `list_date` | 日期文本 | VARCHAR → DATE | 可空，按 YYYYMMDD 转换，不控制请求 |
| 板块类型 `type` | 字符串 | VARCHAR → VARCHAR | 可空，保留分类原码，不按枚举删行 |

默认、单代码显式请求都返回六列。补请交易日和进出日期未新增列。全市场一次请求的 A 股子集与单独查 A 股逐列一致。Silver 只转换日期。板块代码在不同日期可重复，跨日键为采集日和板块代码。

## 3. 采集与检查

在上交所开市日、经实测确认的列表更新窗口内采集，保留上海时间的实际请求及完成时间。缺少可靠发布时间证据，暂不指定时刻。该日作业是唯一写入入口。同一日期已有运行不重复发起，重跑沿用该日作业。当天源请求成功且有完整列表才能生成候选。空响应不发空文件。

Raw 检查记录一次请求的返回量、各市场及分类计数、空成分个数的行数和唯一代码数。审核当日观察、列结构和重复键。Silver 与 Raw 按板块代码核对集合和六列，日期按同一语义比较。输出供成分作业绑定的 Silver 文件版本及 A 股代码清单。不把昨日列表或其他行情作为完整性参照。

## 4. 调度、交付和恢复

以批准的首次应采日期为起点，只能在当天请求最新值。跨日仅能使用当日已完整保存的源材料重建，不能补发历史源请求。拟设 `raw_ths_index_update_job_sensor` 和分区注册传感器，初始均为 STOPPED。参照[现有日更判断](../../orchestrator/src/orchestrator/defs/sensors/limit_list_d_sensor.py#L105)，只查目标日期、上游、两层交付状态和已有运行。已完成则跳过，部分交付或已有失败运行则指向该日恢复。通过 `build_asset_update_run_key` 以 `raw_ths_index` 和日期生成运行键，`build_run_request` 绑定分区。游标说明目标日和触发或跳过原因，不充当完成证明。

按[性能治理](dagster-data-pipeline-performance-governance.md)把每次运行的候选文件单独存入 `/Volumes/datasource/data_lake_staging`。提交前核对实际字段、分区、键、行数及下述业务条件。同一文件系统逐文件 `os.replace()`，逐文件记录路径、版本、计数和完成状态。两层分别提交。中断后先对照实际文件和记录，已替换但没记账的先验文件，仅恢复未完成部分。已通过的 Raw 可供 Silver 重做，检查或事件缺失单独处理。显示中文数据集名、日期、当前阶段、进度、请求及重试数、耗时、输入输出行数和失败位置。

## 5. 每日审计与证据

[目标选择](../../orchestrator/src/orchestrator/defs/daily_data_audit/registry.py#L229)为两层指定首日、开市日、目标分区和到期时间。沿用交易日次日上海时间零点汇总及[迟到刷新](../../orchestrator/src/orchestrator/defs/daily_data_audit/jobs.py#L388)。保留日期分区，设置 exact_as_of，实际采集日写入 as_of_trade_date，不能只读分区名。同步核对现有[每日审计设计](dagster-daily-data-audit-low-level-design-v1.md)、告警筛选与展示。

按[分区检查](https://docs.dagster.io/guides/test/asset-checks)定义阻断检查，使用 `build_check_metadata` 记录检查范围和结果。检查对照文件与物化版本，Silver 记录对应 Raw 版本。[汇总](../../orchestrator/src/orchestrator/defs/daily_data_audit/summary.py#L1055)分别核对更新和覆盖。`audit_file_version` 和 `audit_coverage.file_version` 必须对应同版文件，所需检查通过且覆盖有效才能认定齐备。未到期显示等待，已确认缺失与证据不足分开。每日审计复用生产检查，不回源或逐日重扫历史。

## 6. 执行预算及验收

- 首采与日更同路。按样本每次 1 个单元、1 次请求、2,517 行，Raw 和 Silver 各 1 个文件、各 1 次检查。若有 D 个应交付日，正常共 D 次请求、2D 个文件。使用现有[配置](../../orchestrator/src/orchestrator/tushare_download/configuration.py)，单元处理后释放。当日源材料未保存则重取一次，已形成可靠的 Raw 则不再请求。最后只读当日两份文件和对应证据。运行不连接 Prod。
- 用真实字段样本覆盖 A、HK、US 共存，A 股七类、空成分数量、正常新增或退出。反例覆盖重复代码、空响应、满额无总数、缺列、旧日期冒充当日、检查与物化版本不匹配。模拟替换后中断、Silver 失败和迟到刷新，验证恢复不多抓一次，也不改写其他日期。
- 检查注册后的资产、检查、任务、传感器及每日审计选择结果。确认切换采集日时上一日文件仍可按日期读取，成分任务只读指定日期。

### 验证时记录的用量和证据

| 核对项 | 依据与方法 |
| --- | --- |
| 全市场列表 | 单日不分市场和分类，样本 2,517 行，原样写入两层，各 2,517 行。按板块代码核对两层，不扫描历史 |
| 每日审计输入 | Raw 提供请求完成和采集日证据，Silver 提供本次 Raw 版本。覆盖单位为当次列表的唯一板块代码 |
| 下载与写入 | 检查 `UnitResult.observed_field_sets`、`termination.all_scopes_complete` 和实际行数。用 DuckDB 按分区批量比对并写 Parquet。暂存按本次实际批次大小和未完成分区测量，不能直接套用内存上限 |
| 内存和临时空间 | 复用[连接配置](../../orchestrator/src/orchestrator/defs/duckdb_connection.py#L12)。默认内存 16GB、4 线程，临时目录 `/Volumes/datasource/.goldenshare_duckdb_tmp` 上限 512GB。它们是连接配置，实际占用和可用空间另测。隔离验证只用独立临时资源 |

[生产覆盖证据](../../orchestrator/src/orchestrator/defs/daily_data_audit/summary.py#L1055)在 `audit_coverage` 中提供 `status`、`file_version`、`rule_version` 和 `inputs`。状态使用 `complete`、`gap`、`pending`。现有通用汇总会展示输入版本，不能假定它已自动校验这些新增资产的上游版本。由本次生产检查核对实际输入和输出，使用同版检查结果做日审计。

正式开发前把实测结果补回本稿并复审。用隔离环境按源响应、归一化、写入、读回顺序核对行数、字段、空值和差异，记录各阶段耗时、实际 SQL 与连接次数、DuckDB 内存与临时空间、进程峰值和文件平均及最大字节数。当前没有这些实测，不设固定耗时或文件阈值。若容量或执行时间不能满足交付窗口，先复核批次与取数方法。正式写湖、登记分区和事件、启用调度分阶段另行确认。
