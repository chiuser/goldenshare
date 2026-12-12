# DG 同花顺板块列表低层设计 v1

2026-12-12 开发与隔离验收记录 · `ths_index` · [接入方案](dagster-ths-index-onboarding-plan-v1.md) · [源字段](../../../docs/sources/tushare/股票数据/打板专题数据/0259_同花顺概念和行业指数.md) · [Tushare 接口说明](https://tushare.pro/document/2?doc_id=259)

## 1. 资产与调用链

同花顺板块列表两层资产已在代码中登记。路径相对 [orchestrator](../../orchestrator/src/orchestrator)。复用[每日涨跌停名单](dagster-limit-list-d-onboarding-low-level-design-v1.md)的下载、单日文件和作业组织方式，按本数据集定义日期与覆盖。只写 Raw 和 Silver，不生成 Gold，不改 Prod、现有 API 或前端。

| 位置 | 实现职责 |
| --- | --- |
| [下载合同](../../orchestrator/src/orchestrator/tushare_download/contracts/limit_list_d.py)同目录 `ths_index.py`、`contracts/__init__.py`、`dataset_transport_mapping.py` | 登记 `ths_index`、固定字段和模式，绑定 `http_pro`。沿用现有连接配置和重试策略，不切换 SDK |
| [资产目录](../../orchestrator/src/orchestrator/defs/catalog/lake_assets.py)、`defs/run_contracts/ths_index.py`、`defs/paths.py` | 在 `board` 组、`QUOTE_DATA` 域登记 `raw_tushare_ths_index` 和 `silver_ths_index`，逐层登记来源、列、键、分区模型、检查、性能说明 |
| `defs/partitions.py` 和 [板块分区注册参考](../../orchestrator/src/orchestrator/defs/sensors/dc_board_partition_sensor.py) | 独立动态分区 `cn_a_ths_index_trade_days`，用交易日历注册范围内的 ISO 日期。分区存在只证明该日期已登记 |
| `defs/{assets,io,jobs}/ths_index.py`、`defs/checks/ths_index_checks.py`、`defs/sensors/ths_index_sensor.py`、`definitions.py` | 前置为上交所开市日历 `silver_trade_calendar`。`raw_ths_index_update_job` 只更新目标日两层。各层资产名加 `_partition_contract_check`，与资产使用相同分区，Raw 检查通过后再生成 Silver |

正式文件路径为 `/Volumes/datasource/data_lake/{raw,silver}/board/ths_index/snapshot_date=YYYY-MM-DD/part-000.parquet`。每层每天一个文件。`snapshot_date` 只在路径和元数据表示采集日，不给源记录加虚构交易日。用 `hive_partitioning=false` 验证实际列。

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

在上交所开市日、列表更新窗口内采集，保留上海时间的实际请求及完成时间。该日作业是唯一写入入口。同一日期已有运行不重复发起，重跑沿用该日作业。当天源请求成功且有完整列表才能生成候选。空响应不发空文件。

Raw 检查记录一次请求的返回量、各市场及分类计数、空成分个数的行数和唯一代码数。审核当日观察、列结构和重复键。Silver 与 Raw 按板块代码核对集合和六列，日期按同一语义比较。成分作业可按版本从当日 Silver 选择 `exchange='A'` 的代码，不另写一份清单。不把昨日列表或其他行情作为完整性参照。

## 4. 调度、交付和恢复

以批准的首次应采日期为起点，只能在当天请求最新值。跨日仅能使用当日已完整保存的源材料重建，不能补发历史源请求。已定义 `raw_ths_index_update_job_sensor` 和分区注册传感器 `ths_index_trade_day_partition_sensor`，初始均为 STOPPED。参照[现有日更判断](../../orchestrator/src/orchestrator/defs/sensors/limit_list_d_sensor.py#L105)，只查目标日期、上游、两层交付状态和已有运行。已完成则跳过，部分交付或已有失败运行则指向该日恢复。通过 `build_asset_update_run_key` 以 `raw_ths_index` 和日期生成运行键，`build_run_request` 绑定分区。游标说明目标日和触发或跳过原因，不充当完成证明。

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

正式写湖、登记分区和事件、启用调度分阶段另行确认。

## 2026-12-12 开发前审计

开市日自 09:30 起才允许发起当天请求，按上海时区记录开始和完成时间。`defs/run_contracts/ths_index.py` 的 `FIRST_DAY` 初值为 `None`，分区注册、自动采集和 `daily_data_audit/registry.py` 共用，正式启用时一次确定。分区注册仅查当日交易日历和该日是否已登记，避免每次读取全部动态分区。两层由 `THS_SNAPSHOT_CONTRACTS` 按首日与当日交易日历选择。既有 `NEW_DAILY_STARTS` 允许上线前的补录算作更新，列表不能回填，故单独按 `exact_as_of` 比较日期，沿用次日零点的到期规则。下载后先校验响应，再在同文件系统按根运行、日期、层保存候选与检查点。以文件摘要、采集时间和 Silver 绑定的 Raw 版本恢复，已替换的文件补记账，不覆盖无对应记录的目标。检查验证磁盘版本、事件及采集日，覆盖计数取唯一代码数。

隔离读回每个样本使用一个 DuckDB 连接，分阶段计时为解析已取得的源响应和准备独立预期、建连并用 `unnest` 显式类型写 Raw、读回比对、`strptime` 转日期写 Silver、读回。各阶段各执行一次写或读，读回关闭 Hive 路径推断。逐列比对无差异，读回后 `duckdb_memory()` 的临时存储为零。峰值为同进程累计值，单文件样本的均值和最大值相同。未计网络或正式调度，不作时限承诺。

列表 2,517 行，含 12 个空成分个数。各阶段依次 3.19、23.05、1.87、2.04、1.96 毫秒。Raw、Silver 分别 46,116 和 44,591 字节。读回后连接占用 90,112 字节，进程累计峰值 145.06 MiB。

## 2026-12-12 开发后独立复核

| 约定 | 实现及核验 |
| --- | --- |
| 一次快照、全市场六列 | [源合同](../../orchestrator/src/orchestrator/tushare_download/contracts/ths_index.py)经正式合同表、传输映射、公共下载入口发起。[读写实现](../../orchestrator/src/orchestrator/defs/io/ths_index.py)只提交无筛选快照。[隔离测试](../../orchestrator/tests/test_ths_index.py)验证相同请求重试、取消、禁止日期和市场过滤、空结果、少列、错误类型、满额无总数和重复代码 |
| 当天观察与中断恢复 | [资产](../../orchestrator/src/orchestrator/defs/assets/ths_index.py)和[传感器](../../orchestrator/src/orchestrator/defs/sensors/ths_index_sensor.py)共用首日。测试跨日请求、正常板块增删、保留旧分区、替换后未记账和 Silver 替换前中断。恢复 Raw、Silver 合计仍只下载一次，其他运行不能覆盖已有文件 |
| 两层物化和同版覆盖 | [阻断检查](../../orchestrator/src/orchestrator/defs/checks/ths_index_checks.py)对照事件、文件版本和内容摘要。隔离 [作业](../../orchestrator/src/orchestrator/defs/jobs/ths_index.py)实际写 Parquet 并生成事件。旧采集日不算更新，检查版本不同或缺失不能算齐备。迟到刷新识别两层交付，无需重新采集 |
| 无交付与查询失败 | 首轮仅登记日期规则，复核复现了查询成功但无匹配记录也被当成无法确认。[汇总](../../orchestrator/src/orchestrator/defs/daily_data_audit/summary.py)现保留列表两层实际到期状态，未查到证据本身仍为无法确认。隔离事件库验证截止前等待、截止后超期和提醒筛选，未发送外部消息 |

将 12 月 12 日取得的全市场样本装入模拟 HTTP 响应，在独立 Dagster 实例和合成开市日运行，两层均按板块代码与源记录逐列核对。公共组件实际编码 1 次请求，业务参数为空。2,517 个唯一代码全部一致，A 股 1,666 行、港股 293 行、美股 558 行，12 个空成分个数保留。一次回放的作业耗时 0.6102 秒，连同查询事件、迟到刷新和两层独立比对共 0.7641 秒。含模拟响应和测试框架的进程峰值 269.39 MiB。该结果不含网络，不证明实际发布时间或正式日更时长。

本轮定向测试 92 项通过，含列表专项 12 项。资产治理通过 12 项。两组仓库级检查未全部通过。静态检查在 `stk_limit_history_cli.py` 直接创建 DuckDB 连接处停止，增量检查登记仍缺原有 15 项资产，均未改动相关业务代码。当前只完成列表的隔离验收。首次应交付日、开市日源变化、正式分区、正式运行和传感器启用待上线阶段核实。

复核使用 CodeGraph 的 `explore`、`callees`、`callers`、`impact`，并在同步后核对索引状态。工具没有找到资产目录列表函数的调用者，已从源码追到每日目标选择、事件查询、汇总、刷新、通知筛选及其测试。目录和字段登记进入既有发现流程，未改 Prod、对外 API 或前端。首轮普通测试没有加载受保护的停牌测试支持模块，资产治理结果以仓库专用隔离启动器复测为准。全项目 Ruff 的语法和未定义名称检查通过，新增文件的 Ruff 检查通过。资产目录、列定义和资产治理测试三个已有文件仍有与 HEAD 相同的导入排序提示。

成分接入后，[列表传感器](../../orchestrator/src/orchestrator/defs/sensors/ths_index_sensor.py)的单日判断和[文件提升](../../orchestrator/src/orchestrator/defs/io/ths_index.py)供两项快照共用。列表仍独立运行，使用 `index_topic / partition / partition_registration` 和 `index_topic / raw_silver / asset_update`。列表与成分首日分别由各自合同指定。
