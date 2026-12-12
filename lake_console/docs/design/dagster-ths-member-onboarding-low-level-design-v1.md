# DG 同花顺板块成分低层设计 v1

2026-12-12 评审稿 · `ths_member` · [接入方案](dagster-ths-member-onboarding-plan-v1.md) · [源字段](../../../docs/sources/tushare/股票数据/打板专题数据/0261_同花顺概念板块成分.md) · [Tushare 接口说明](https://tushare.pro/document/2?doc_id=261)

## 1. 拟新增的资产与调用链

本稿用于评审同花顺板块成分的独立接入，尚未注册资产。路径相对 [orchestrator](../../orchestrator/src/orchestrator)。复用[每日涨跌停名单](dagster-limit-list-d-onboarding-low-level-design-v1.md)的下载、单日文件和作业组织方式，按本数据集定义日期与覆盖。只写 Raw 和 Silver，不生成 Gold，不改 Prod、现有 API 或前端。

| 位置 | 拟实现的职责 |
| --- | --- |
| [下载合同](../../orchestrator/src/orchestrator/tushare_download/contracts/limit_list_d.py)同目录 `ths_member.py`、`contracts/__init__.py`、`dataset_transport_mapping.py` | 登记 `ths_member`、固定字段和模式，绑定 `http_pro`。沿用现有连接配置和重试策略，不切换 SDK |
| [资产目录](../../orchestrator/src/orchestrator/defs/catalog/lake_assets.py)、`defs/run_contracts/ths_member.py`、`defs/paths.py` | 在 `board` 组、`QUOTE_DATA` 域登记 `raw_tushare_ths_member` 和 `silver_ths_member`，逐层登记来源、列、键、分区模型、检查、性能说明 |
| `defs/partitions.py` 和 [板块分区注册参考](../../orchestrator/src/orchestrator/defs/sensors/dc_board_partition_sensor.py) | 独立动态分区 `cn_a_ths_member_trade_days`，用交易日历注册范围内的 ISO 日期。分区存在只证明该日期已登记 |
| `defs/{assets,io,jobs}/ths_member.py`、`defs/checks/ths_member_checks.py`、`defs/sensors/ths_member_sensor.py`、`definitions.py` | 前置为同日 `silver_ths_index` 及其通过的检查。`raw_ths_member_update_job` 只更新目标日两层。各层资产名加 `_partition_contract_check`，与资产使用相同分区，Raw 检查通过后再生成 Silver |

正式文件拟为 `/Volumes/datasource/data_lake/{raw,silver}/board/ths_member/snapshot_date=YYYY-MM-DD/part-000.parquet`。每层每天一个文件。`snapshot_date` 只在路径和元数据表示采集日，不给源记录加虚构交易日。用 `hive_partitioning=false` 验证实际列。

## 2. 范围与字段

读取指定采集日的 Silver 列表一次，固定文件版本，选出 `exchange=A` 的板块，核对代码唯一性。应纳入 N、I、R、S、ST、TH、BB 七类，不用 `count` 排除任何板块。板块代码或股票代码各自都可以重复，分区内唯一键是两者组合。市场按板块判定，目录外代码不猜分类。以列表和成分当日实际采集时间说明数据时点，不回填历史成分。

| 字段 | 源类型 | Raw → Silver | 业务处理 |
| --- | --- | --- | --- |
| 板块代码 `ts_code` | 字符串 | VARCHAR → VARCHAR | 必填，保留 .TI 后缀 |
| 成分证券代码 `con_code` | 字符串 | VARCHAR → VARCHAR | 必填，保留交易所后缀 |
| 成分名称 `con_name` | 字符串 | VARCHAR → VARCHAR | 可空，保留源名称 |
| 权重 `weight` | 数值 | DECIMAL(12,6) → 同型，待验证 | 可空，不填零、不换单位 |
| 纳入日 `in_date`、剔除日 `out_date` | 日期文本 | VARCHAR → DATE | 各自可空，非空按 YYYYMMDD 转换 |
| 是否最新 `is_new` | 字符串 | VARCHAR → VARCHAR | 可空，保留 Y/N，不据此过滤 |

默认只返回前三列，显式取七列。追加市场、交易日、名称和分类未增加列。源没有历史日期或区间输入。权重宽度参考 [Prod 模型](../../../src/foundation/models/raw/raw_ths_member.py)，当前空值不能证明非空精度，核实前不作无损承诺。正式合同需覆盖空列类型和非空值无损转换。

## 专项验证

**时点为本节评审后、确定成分下载合同前。** 这是一次独立只读验证。用可支持较大偏移的 Tushare HTTP 通道和获准的隔离凭据。只读当次接口响应，不使用正式服务配置做测试，不启动 Dagster，不读取 DG 或 Prod 全量明细，不写正式文件。临时核验数据仅存本次独立临时目录，结论写回本节后清理。若没有可用的验证通道，保留逐板块方案。

1. 选择同一上海自然日的稳定时段，避开源更新与共享配额高峰。请求一次全市场列表并固定 A 股集合。所有成分请求指定同一七列。记录时间、页号、偏移、行数、键与页间重叠、重试及耗时，不记录凭据。
2. 先查第 10 页 `offset=54000` 和按上次规模推算的第 57 页 `offset=336000`，页长 6,000。检查通道能否接受大偏移、是否忽略偏移或返回同一页。页长和规模变化都可能使预计末页为空，不能据此推出漏页。确认偏移失效就停，不再为这次比较逐板块全取。
3. 重新从偏移 0 开始，完整拉取不指定板块的结果。无可信总数时满页加 6,000，直到短页或空页。若恰好整除，要再取终止页。逐页、跨所有页检查重复键，同一板块可在不相邻的页重现。保留页号以定位首个冲突。查到确切重复即判此次分页不通过，禁止去重后交付。
4. 统计目录内 A 股、其他市场、目录外记录，三者合计应等于原始返回量。前九页曾出现目录外的 886113.TI 共 104 条，单代码请求也有 104 条。只用固定 A 股集合做对照。逐板块按完整代码独立取七列，空结果也登记成功。使用相同页长，满页仅继续该板块。实测两个代码用逗号拼接返回空，不采用合并请求。
5. 在独立对账查询中先检查两侧每个键的出现次数，再对两侧按板块代码和成分证券代码做全外连接。逐板列出缺键、多键、重键、字段差异和无行板块。比较原值，区分空字符串、NULL 和零。单板请求必须返回指定板块。全市场中没有行的目标板块须在单查中成功返回空。逐板块对照已含这些请求，不重复再发一遍。
6. 对差异仅复核有关页和板块，区分源在期间变更、接口限制和分页故障。记录两种方式的请求数、限流等待、传输量、总耗时、内存峰值与异常样本。中断导致结果跨日或源版本变化时，不把两批拼成通过证据。两边键及七列全部一致、无重复、所有板块都有解释、实际节省明显且资源可承受，才选全市场分页。否则选逐板块。一次通过只证明该次样本。

**预算。** 若目标 1,666 个板块且每板一页，全市场又为 341,580 行，则完整对照需 1,666 + 57 = 1,723 次成分请求。加 2 次大偏移预检为 1,725 次，另有列表 1 次。不含差异复核和重试。按每分钟 200 次折合 517.5 秒成分配额，不能据此承诺完成时间。遇到深分页不可靠时省去后续对照。若整轮中断且需重验，按新目录和页数重新核算完整一轮，最终对账读取两组当次响应，不再完整调用接口。

## 3. 日更只实现选定的取数方式

[单元规划](../../orchestrator/src/orchestrator/tushare_download/unit_planner.py#L42)和[请求构造](../../orchestrator/src/orchestrator/tushare_download/request_builder.py)负责展开和传参。分页策略 2，起点 0、页长与步长均 6,000，依据为实测可返回 6,000 行。不是永久页数保证。[当前下载器](../../orchestrator/src/orchestrator/tushare_download/page_download.py#L27)在每次尝试时调用传输组件。现有失败重试不能保证主动限速。[其他请求路径的限速逻辑](../../orchestrator/src/orchestrator/defs/tushare_request_policy.py#L261)按请求开始时间计算间隔，尚未证明已接入此下载路径。拟按成分接口配额控制该路径的每次实际请求，包括重试。独占配额时起点间隔按 60/200 = 0.30 秒折算。共享配额需核对实际可用量，先实测再确定复用位置，不改其他接口策略。

- **若逐板块。** 采用 `BY_OBJECT`，只传一个 `ts_code`。同日同列表版本下，将完成的板块按批暂存并登记返回行数、页数、成功空结果和未完成代码。只重做未持久化部分。当前实测最大板块 883957.TI 为 5,585 行，另用每页 600 行拉到第 10 页，末页 185 行，七列一致。该实验不能代替全市场分页验证。
- **若全市场分页。** 采用 `SNAPSHOT`，不传板块，取完再按固定目录选 A 股进 Raw。对目标中完全没有返回记录的板块逐一单查确认空结果。若单查有行，说明整批依据不一致，停止当日交付，不能拼补或自动改跑全部板块。按方案样本推算 57 + 56 = 113 次。该方式无法仅靠每日检查识别单板内部的无重复漏行，须在定稿中保留这个限制。
- **两种方式的共同要求。** 单板成功空结果不生成假行。板块未完成、返回错板、组合键重复或页未取完，均不得交付。产出清单记录应取板块数、有行数、已确认空板块数、未完成数以及列表版本。实际交付行与同范围源行、Silver 逐键逐字段核对，日期按类型转换。归档完成清单的版本和统计，供每日审计检查。

## 4. 调度、交付和恢复

以批准的首次应采日期为起点，只能在当天请求最新值。跨日仅能使用当日已完整保存的源材料重建，不能补发历史源请求。拟设 `raw_ths_member_update_job_sensor` 和分区注册传感器，初始均为 STOPPED。参照[现有日更判断](../../orchestrator/src/orchestrator/defs/sensors/limit_list_d_sensor.py#L105)，只查目标日期、上游、两层交付状态和已有运行。已完成则跳过，部分交付或已有失败运行则指向该日恢复。通过 `build_asset_update_run_key` 以 `raw_ths_member` 和日期生成运行键，`build_run_request` 绑定分区。游标说明目标日和触发或跳过原因，不充当完成证明。

按[性能治理](dagster-data-pipeline-performance-governance.md)把每次运行的候选文件单独存入 `/Volumes/datasource/data_lake_staging`。提交前核对实际字段、分区、键、行数及下述业务条件。同一文件系统逐文件 `os.replace()`，逐文件记录路径、版本、计数和完成状态。两层分别提交。中断后先对照实际文件和记录，已替换但没记账的先验文件，仅恢复未完成部分。已通过的 Raw 可供 Silver 重做，检查或事件缺失单独处理。显示中文数据集名、日期、当前阶段、进度、请求及重试数、耗时、输入输出行数和失败位置。

## 5. 每日审计与证据

[目标选择](../../orchestrator/src/orchestrator/defs/daily_data_audit/registry.py#L229)为两层指定首日、开市日、目标分区和到期时间。沿用交易日次日上海时间零点汇总及[迟到刷新](../../orchestrator/src/orchestrator/defs/daily_data_audit/jobs.py#L388)。保留日期分区，设置 exact_as_of，实际采集日写入 as_of_trade_date，不能只读分区名。同步核对现有[每日审计设计](dagster-daily-data-audit-low-level-design-v1.md)、告警筛选与展示。

按[分区检查](https://docs.dagster.io/guides/test/asset-checks)定义阻断检查，使用 `build_check_metadata` 记录检查范围和结果。检查对照文件与物化版本，Silver 记录对应 Raw 版本。[汇总](../../orchestrator/src/orchestrator/defs/daily_data_audit/summary.py#L1055)分别核对更新和覆盖。`audit_file_version` 和 `audit_coverage.file_version` 必须对应同版文件，所需检查通过且覆盖有效才能认定齐备。未到期显示等待，已确认缺失与证据不足分开。每日审计复用生产检查，不回源或逐日重扫历史。

覆盖检查对照当日列表版本。有行与已确认空的板块互斥、并集等于目标集合，未完成集合为空。无返回且未经单查不能算已完成。跨日不再重取最新值拼入原批次。日线行情和成分数量字段都不参与这个判断。

## 6. 资源、续跑与测试

[下载组件](../../orchestrator/src/orchestrator/tushare_download/page_download.py#L118)在单元内累计已接收的页。逐板块只缓冲一个板块，全市场方式会累计整批，不能按单页估算峰值。对照[现有默认配置](../../orchestrator/src/orchestrator/tushare_download/configuration.py#L47)的单元 2 GiB、单响应 64 MiB、工作预留 128 MiB 做实测。正式按日合并为两份文件，不按板块建数千个资产或正式文件。每页和每批交界检查取消。全市场中断时未完整保存的整批从头重取，不从漂移的偏移续取。已完整保存时仅恢复未完成的空板块确认或下游写入。最后读取当日列表、清单和两层文件，按集合对账。日更不连接 Prod。

用源七列和真实空板块样本验证。人工反例包括第六页重复更早页并等量漏键、无重复但缺一个键、恰满页后空页、空请求失败、同码跨板块、目录外板块、错板、权重为空、列表数量不符、列表版本变化、跨日恢复与旧检查。验证正常增删、不同板块共享股票及不连续页均可通过。专项核查能发现等量替换或漏键，不把这些能力误写成日常单路检测能力。

### 验证时记录的用量和证据

| 核对项 | 依据与方法 |
| --- | --- |
| 成分采集 | 不展开七次分类请求。按样本估算逐板块约 311,991 行，或全市场约 341,580 行关联当日目录后约 311,991 行。按实际目录统计过滤原因，Raw、Silver 各写一份保留结果 |
| 每日审计输入 | Raw 绑定 Silver 列表版本，Silver 绑定 Raw 成分版本。覆盖按目标板块集合核对，另按组合键核对成员。核对时使用本次实际读取的列表，不追溯改绑之后发布的列表 |
| 下载与写入 | 检查 `UnitResult.observed_field_sets`、`termination.all_scopes_complete` 和实际行数。用 DuckDB 按分区批量比对并写 Parquet。暂存按本次实际批次大小和未完成分区测量，不能直接套用内存上限 |
| 内存和临时空间 | 复用[连接配置](../../orchestrator/src/orchestrator/defs/duckdb_connection.py#L12)。默认内存 16GB、4 线程，临时目录 `/Volumes/datasource/.goldenshare_duckdb_tmp` 上限 512GB。它们是连接配置，实际占用和可用空间另测。隔离验证只用独立临时资源 |

[生产覆盖证据](../../orchestrator/src/orchestrator/defs/daily_data_audit/summary.py#L1055)在 `audit_coverage` 中提供 `status`、`file_version`、`rule_version` 和 `inputs`。状态使用 `complete`、`gap`、`pending`。现有通用汇总会展示输入版本，不能假定它已自动校验这些新增资产的上游版本。由本次生产检查核对实际输入和输出，使用同版检查结果做日审计。

正式开发前把实测结果补回本稿并复审。用隔离环境按源响应、归一化、写入、读回顺序核对行数、字段、空值和差异，记录各阶段耗时、实际 SQL 与连接次数、DuckDB 内存与临时空间、进程峰值和文件平均及最大字节数。当前没有这些实测，不设固定耗时或文件阈值。若容量或执行时间不能满足交付窗口，先复核批次与取数方法。正式写湖、登记分区和事件、启用调度分阶段另行确认。
