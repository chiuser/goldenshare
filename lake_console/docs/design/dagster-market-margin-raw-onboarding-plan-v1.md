# DG 两融与市场交易统计接入方案 v1

日期 2026-11-30。四个数据集只接入 DG、只产出 Raw、统一使用 DG 共享下载器，接入方案和五项指标口径已确认。四个数据集按各自的详细设计独立开发和验收。

截至 2026-12-02，四个数据集的历史交付和正式自动日更均已验收，八条 DG sensor 已启用。沪深两融概览与走势也已完成本地交付和页面验收。正式运行及历史源异常见[收尾验收](#market-margin-raw-closeout)。

## 第一部分　接入数据集

### 1. 目标与当前基础

让 DG 每个交易日北京时间 08:30 开始更新上一交易日的两融数据，并取得同一交易日的沪深市场交易统计。交付物是四个独立的 Raw 数据集。Silver、Gold、指标计算代码、产品服务和页面留待本批数据接入验收后讨论。Prod 的数据集、维护任务和数据库属于另一条链路。

开工前核对 DG 资产目录、下载器登记和 Tushare Raw 目录时，四个接口均尚未接入。现有 `silver_trade_calendar` 提供开市日和上一交易日。Prod 已有两融数据集，其字段与历史分页证据可供核对，DG 运行时直接从 Tushare 下载。

| 数据集 | 独立详细设计 |
| --- | --- |
| 融资融券交易汇总 `margin` | [汇总 Raw LLD](dagster-margin-raw-low-level-design-v1.md) |
| 融资融券交易明细 `margin_detail` | [明细 Raw LLD](dagster-margin-detail-raw-low-level-design-v1.md) |
| 沪深市场每日交易统计 `daily_info` | [沪深市场统计 Raw LLD](dagster-daily-info-raw-low-level-design-v1.md) |
| 深圳市场每日交易概况 `sz_daily_info` | [深圳市场概况 Raw LLD](dagster-sz-daily-info-raw-low-level-design-v1.md) |

四项共用现有 `TushareDownloader`。DG 交易日历、DuckDB 连接、日志、分区标记和 run key 等沿用现有基础设施。每项的源字段合同、分区、job、sensors、覆盖判断、写入和恢复分别实现。禁止为这四项新增公共接入框架、公共发布状态、组合 job 或彼此的运行依赖。某项源延迟、检查失败或停用，仅影响该项。核对时 DG 的 `max_concurrent_runs` 为 1，正式写入均走各自的 Dagster job，按现有队列顺序执行。

依据见 [DG 正式资产目录](../../orchestrator/src/orchestrator/defs/catalog/lake_assets.py)、[下载器契约登记](../../orchestrator/src/orchestrator/tushare_download/contracts/__init__.py)、[传输登记](../../orchestrator/src/orchestrator/tushare_download/dataset_transport_mapping.py)、[Prod 两融汇总说明](../../../docs/datasets/margin-dataset-development.md)和 [Prod 两融明细详细设计](../../../docs/datasets/margin-detail-low-level-design-v1.md)。

### 2. 源契约与 Raw 文件

拟按源接口日期接入，每个数据集以一个交易日为一个下载单元和一个 Raw 分区。日更及单日补取使用共享下载器的 `BY_POINT` 模式，业务输入由 Dagster 分区确定，源请求以 `trade_date=YYYYMMDD` 表达。拟保留在该日源端返回范围内的全部证券和分类，包括有数据的北交所、ETF、B 股和基金分类。沪深 A 股筛选属于第二部分的计算口径。

| 数据集及本地源文档 | 拟新增 Raw 资产 | 单日文件内业务键 | 单次响应上限与分页设计 |
| --- | --- | --- | --- |
| 融资融券交易汇总 `margin`，[doc_id 58](../../../docs/sources/tushare/股票数据/两融及转融通/0058_融资融券交易汇总.md) | `raw_tushare_margin` | `trade_date, exchange_id` | 文档上限 4,000 行。单日样本返回沪、深、北各一行。 |
| 融资融券交易明细 `margin_detail`，[doc_id 59](../../../docs/sources/tushare/股票数据/两融及转融通/0059_融资融券交易明细.md) | `raw_tushare_margin_detail` | `trade_date, ts_code` | 文档上限 6,000 行。拟按 1,000 行分页，沿用已有真实分页样本的页长作为验证起点。单日完成所有页后才可交付。 |
| 沪深市场每日交易统计 `daily_info`，[doc_id 215](../../../docs/sources/tushare/指数专题/0215_市场交易统计.md) | `raw_tushare_daily_info` | `trade_date, exchange, ts_code` | 文档上限 4,000 行。保留沪、深源分类，保留接口返回的合计行和分项行。 |
| 深圳市场每日交易概况 `sz_daily_info`，[doc_id 268](../../../docs/sources/tushare/指数专题/0268_深圳市场每日交易概况.md) | `raw_tushare_sz_daily_info` | `trade_date, ts_code` | 文档上限 2,000 行。保留原分类文本、合计行和分项行。 |

正式路径统一为 `/Volumes/datasource/data_lake/raw/tushare/<接口名>/trade_date=YYYY-MM-DD/part-000.parquet`。目录日期用于定位，Parquet 内的 `trade_date` 保留源端 `YYYYMMDD` 字符串。`exchange_id`、`exchange`、`ts_code` 和名称字段保留字符串，证券代码前导零和中文分类原样保存。

**完整字段合同**在 DG 共享下载器本地登记。每个接口都按完整字段显式请求，Raw 保存全部业务字段，每个源字段对应一个同名的 Parquet 物理列，按合同顺序写入。产品暂时用不到的字段也保留。Raw 保留源单位、合法空值和小数。完整列名已核对源站文档和有界样本，物理类型、精度及各分类的可空矩阵在共享下载器的真实验证后冻结。

| 接口 | 字段数 | 完整业务字段 |
| --- | ---: | --- |
| `margin` | 9 | `trade_date, exchange_id, rzye, rzmre, rzche, rqye, rqmcl, rzrqye, rqyl` |
| `margin_detail` | 11 | `trade_date, ts_code, name, rzye, rqye, rzmre, rqyl, rzche, rqchl, rqmcl, rzrqye` |
| `daily_info` | 14 | `trade_date, ts_code, ts_name, com_count, total_share, float_share, total_mv, float_mv, amount, vol, trans_count, pe, tr, exchange` |
| `sz_daily_info` | 9 | `trade_date, ts_code, count, amount, vol, total_share, total_mv, float_share, float_mv` |

两融金额字段用元，融券数量依证券类别保留源单位。`daily_info.float_mv` 和 `daily_info.amount` 用亿元，`sz_daily_info` 的对应字段在实样中按元与市场汇总对账。

2026-11-30 通过 `tushareMcp` 对 2026-11-27 的单市场、单证券或单分类样本发起默认字段、完整显式字段和关键字段请求。首次样本为上交所汇总、沪市 `510300.SH`、沪市 `SH_A`、深市「主板A股」。随后换用四个样本复核，显式响应的列名和顺序均与上表一致。

| 接口 | 复核样本 | MCP 省略 `fields` | 显式请求全部文档列 | 复核发现 |
| --- | --- | ---: | ---: | --- |
| `margin` | `SZSE` | 9 | 9 | 列名一致。 |
| `margin_detail` | `000001.SZ` | 10 | 11 | 省略 `fields` 时没有 `name`。完整显式请求有 `name`，且单独请求 `trade_date, ts_code, name` 也返回平安银行。 |
| `daily_info` | `SH_STAR` | 14 | 14 | 列名一致。 |
| `sz_daily_info` | `ETF` | 9 | 9 | 列名一致。 |

默认列数指 MCP 入口省略 `fields` 时观测到的结果。此次复核发现需要额外显式请求的字段是 `margin_detail.name`。四个正式 Raw 下载均通过共享下载器显式发送完整 `fields`，DG 原生 HTTP 实际响应在接入验证时核对。已有样本也确认了以下字段处理。

- `margin_detail.name` 在默认请求时缺列，显式请求会返回。2018-08-02 的 `000001.SZ` 显式请求返回该列且值为 `NULL`。`510300.SH` 样本的 `rqye`、`rzrqye` 有小数，Raw 保留小数。
- `daily_info` 沪市 A 股样本的 `total_share`、`float_share`、`trans_count` 为 `NULL`，沪市 ETF 分类已有 `float_mv` 为 `NULL` 的实样。上述列均保留。
- `sz_daily_info.vol` 的源文档类型为整数。2026-11-27 主板 A 股样本的 `vol`、`total_share`、`float_share` 为 `NULL`，2020-03-20 ETF 样本的 `vol` 为 8,003,777,630，超过 32 位有符号整数范围，Raw 的 `vol` 拟用可空 `BIGINT`。

### 3. 下载、日更和写入

1. **共享下载器。** 四份契约分别登记到 `orchestrator.tushare_download.contracts` 的 `CONTRACTS`，四个传输绑定登记到 `BINDINGS`。拟使用既有公共 HTTP 绑定，逐接口验证成功后冻结。资产将单日任务交给 `TushareDownloader.download(...)`，按完整 `UnitResult` 消费。请求构造、分页、限频、有限重试、取消和页级统计由下载器处理。权限、凭据和地址走 DG 现行配置。资产负责校验、候选文件和发布。`exchange_id`、`exchange`、`ts_code` 等可选源参数先用于拟定的有界验证；日更下载以该数据集完整日期为目标，运营单日入口只接受已登记的日期。
2. **触发和日期。** 各资产独立执行，使用已校验的 `silver_trade_calendar` 的 `SSE` 日历。两融接口从北京时间开市日 08:30 开始检查上一交易日，按当天的 `pretrade_date` 确定日期。两份市场统计从北京时间开市日 19:00 起检查当天报表，各自的必需分类齐备后提交作业。四个资产各使用自己的日期分区集合、注册 sensor 和更新 sensor，见下表。更新 sensor 按获准方式做本接口目标日源端探测，每轮最多提交一个本资产 `RunRequest`，用 `build_asset_update_run_key` 按资产和目标日期去重。探测间隔与截止时间见各自 LLD，停机恢复按 [DG 日常连续性规则](dagster-data-pipeline-performance-governance.md#8-历史补洞与日常连续性规则)处理。
3. **源端是否齐备。** Tushare 公告写明两融汇总约 08:30 起有数据、最晚 09:05 更新完，深市和北交所周五数据在下周一上午更新。明细没有同一项 09:05 完成承诺。汇总按目标日应有交易所检查唯一键和覆盖。明细用分市场有界样本辨认是否开始发布，再核对完整单日分页和源端覆盖证据。样本有行与各市场已齐备分开判断。市场统计按对应接口的目标日分类覆盖核对，源端合法缺失的分类和数值仍按已核实合同处理。源端未齐、分页失败、强制字段缺失、错日和重复业务键都没有可提升的候选。交易所汇总会保留已调出标的的未结余额，汇总与明细余额相等不能用作强制检查。 [汇总发布时间](https://tushare.pro/document/2?doc_id=58) · [明细发布时间](https://tushare.pro/document/2?doc_id=59) · [上交所汇总与明细说明](https://www.sse.com.cn/market/othersdata/margin/detail/index.shtml)
4. **写入与续跑。** 路径和可用空间预检后，在 `/Volumes/datasource/data_lake_staging/<接口名>/run_id=<run_id>/trade_date=<日期>/` 写本资产的候选和 checkpoint。用 DuckDB 核对物理 schema、日期、业务键和源端交付行数，按同文件系统逐文件原子提升并读回正式文件。下载或候选阶段中断，从该接口该日第一页续跑。提升后中断时先核对本文件 checkpoint 和正式文件指纹，匹配时复用文件并补齐本作业正常记录。原结果发生变化或检查失败时，由运营确认后通过对应 job 有界重跑。正式事件和检查结果按对应资产、日期和本次 materialization 记录。

### 4. 定义与影响面

四个资产拟统一登记为 Tushare 源镜像、Raw、行情数据、`quote` 组，接入来源使用 Tushare 直取。每个资产独立登记数据集名称、字段合同、路径模板和日期分区模型，写入采用逐文件候选校验与原子提升，使用原生日常 materialization 和 blocking check。两融汇总和明细的历史起点见第 7 节。已有交易日历由原有流程维护，新作业只读。资产层负责数据生产，job 只选择对应 Raw 资产和 checks。

| 资产 | 独立分区和注册 sensor | 拟定更新 job 和 sensor |
| --- | --- | --- |
| `raw_tushare_margin` | `cn_a_margin_trade_days` / `margin_trade_day_sensor` | `raw_tushare_margin_update_job` / `raw_tushare_margin_update_job_sensor` |
| `raw_tushare_margin_detail` | `cn_a_margin_detail_trade_days` / `margin_detail_trade_day_sensor` | `raw_tushare_margin_detail_update_job` / `raw_tushare_margin_detail_update_job_sensor` |
| `raw_tushare_daily_info` | `cn_a_daily_info_trade_days` / `daily_info_trade_day_sensor` | `raw_tushare_daily_info_update_job` / `raw_tushare_daily_info_update_job_sensor` |
| `raw_tushare_sz_daily_info` | `cn_a_sz_daily_info_trade_days` / `sz_daily_info_trade_day_sensor` | `raw_tushare_sz_daily_info_update_job` / `raw_tushare_sz_daily_info_update_job_sensor` |

两份市场统计的触发条件和正式验收见[沪深市场每日交易统计](dagster-daily-info-raw-low-level-design-v1.md#daily-info-evening-update-plan)和[深圳市场每日交易概况](dagster-sz-daily-info-raw-low-level-design-v1.md#sz-daily-info-daily-activation)。

#### 拟定的八项阻断检查

字段合同检查核对文件的完整物理列、列序、类型和可空规则。写候选前，资产用 `UnitResult.observed_field_sets` 校验同次下载所有已接收页的字段集合。响应真正少列或多出未登记的列时停止发布并记录字段差异。合法 `NULL` 保留原值，列仍必须存在。

日分区覆盖检查均核对目标交易日、业务键非空且唯一、完成分页交付的记录数与文件行数一致，再按数据集执行表中的覆盖检查。分页完成和源交付行数来自同次 `UnitResult`，正式 check 按分区读取与该次 materialization 对应的记录，再核对文件。交易所和分类的具体覆盖合同以获批的实样核验冻结。

| Check | 具体检查内容和失败示例 |
| --- | --- |
| `raw_tushare_margin_source_contract_check` | 核对汇总的全部 9 列，如 `exchange_id`、融资偿还额 `rzche`、融券余量 `rqyl`。任何一列缺失、字段类型或可空规则不符即失败。 |
| `raw_tushare_margin_partition_coverage_check` | 键为 `trade_date, exchange_id`。目标日应发布的每个交易所应有且仅有一条汇总。漏掉一个应发布的交易所、同一交易所重复、日期错误或文件行数与下载结果不一致即失败。 |
| `raw_tushare_margin_detail_source_contract_check` | 核对逐证券明细的全部 11 列。特别检查显式请求的 `name`、融券偿还量 `rqchl` 以及可带小数的融券余额 `rqye`。`name` 缺列即失败，已确认可空的历史 `name` 保留 `NULL`。 |
| `raw_tushare_margin_detail_partition_coverage_check` | 键为 `trade_date, ts_code`。检查属于目标日的逐证券明细完整分页交付，并核对目标日应发布的市场。分页未完成、错日、证券键重复、文件漏行或缺少应发布的市场即失败。代表证券只证明该市场已有返回，不能证明全市场逐证券齐备。 |
| `raw_tushare_daily_info_source_contract_check` | 核对沪深市场统计的全部 14 列，包括 `exchange`、`trans_count`、`tr`、`float_mv` 和 `amount`。源端已确认可空的分类字段仍占物理列，如某分类的 `trans_count` 或 `float_mv` 为 `NULL`。 |
| `raw_tushare_daily_info_partition_coverage_check` | 键为 `trade_date, exchange, ts_code`。按交易所核对该日应有分类，并核对下载交付与文件行数。错日、同一交易所内分类重复或缺少已确认必须出现的分类即失败。源文档列出的分类可能不适用于每个日期，例如实样未返回 `SZ_A`，不能仅凭分类目录要求非空。 |
| `raw_tushare_sz_daily_info_source_contract_check` | 核对深圳市场统计的全部 9 列。`vol` 必须有物理列，拟按可空 `BIGINT` 保存。`vol=NULL` 可以通过，缺列或物理列类型不符即失败。大整数是否原值保留另在逐值验收中核对。 |
| `raw_tushare_sz_daily_info_partition_coverage_check` | 键为 `trade_date, ts_code`，`ts_code` 为深市分类。核对目标日应有分类和文件行数，保留下载结果中的合计行及分项行。错日、分类重复或确认应存在的分类缺失即失败。 |

逐证券明细加总与交易所汇总存在已调出标的未结余额等口径差异。日分区覆盖检查不以两者余额相等为条件。产品使用的分类和字段口径见第二部分。

实现范围是 DG 共享下载器的独立契约及绑定、`defs/paths.py`、字段和分区定义、`LAKE_ASSET_CATALOG`、各自的资产、checks、jobs、sensors 和隔离测试。每项的候选校验与正式 checks 使用该项相同的校验语义。定义元数据说明字段合同和单位，运行元数据记录实际源日期、请求数、页数、行数、覆盖、路径和失败原因。每项实现其 sensor 时同步对应 [运行合同与 sensor 分类](dagster-run-contract-governance.html)和 [资产与任务拓扑](../architecture/dagster-asset-job-topology.html)。通过 CodeGraph 核对了 `TushareDownloader.download`、`UnitResult`、既有分区登记入口和 run key 生成函数及相关测试。 [共享下载器业务说明](../architecture/tushare-download-component-usage-v1.html) · [DG 接入模板](../templates/dagster-dataset-onboarding-template.html)

### 5. 成本依据及验收

2026-11-30 经批准通过 `tushareMcp` 完成四次指定交易日的只读请求。2026-11-27 `margin_detail` 返回 4,492 行、4,492 个唯一键，沪 2,019、深 2,119、北 354。`daily_info` 在 11-26 返回 12 行，前一轮的 11-27 样本为 11 行。`sz_daily_info` 在 11-26 和 11-27 各返回 14 行。四次共返回 4,532 行。既有 11-27 `margin` 样本为三所各一行。明细的 Prod 历史证据包含 2026-07-30 按 1,000 行取得 5 页共 4,418 行的对账。各 LLD 分别记录实测范围、页数推算和未实测内容。这些结果用于单日规模与覆盖设计，DG 共享下载器的真实 HTTP 分页、自然发布时点、Parquet 大小、运行及恢复耗时仍要复核。现有样本行数不作为每日通过阈值。

融资融券交易汇总已用共享下载器完成 2026-11-27 的一次真实 HTTP 核验，1 页 3 行，9 列齐全，耗时 0.135 秒。隔离作业读回文件 1,338 字节，全部字段逐值一致。正式环境单跑该日一次，读回沪深北各一行、9 个物理列，两项检查均通过。开市日自 08:30 探测，初始间隔 300 秒，至 09:30，源端齐备后提交单日独立作业。 [融资融券交易汇总正式验收](dagster-margin-raw-low-level-design-v1.md#7-2026-11-27-正式单分区验收)

融资融券交易明细已完成 DG Raw 隔离验收和 2026-11-27 正式单分区验收。共享下载器真实验证为 5 页、4,492 个唯一键、11 列，分页键集与独立的同日键查询一致。正式单跑一次，读回同样的沪深北分布和全部物理列，两项检查通过。 [融资融券交易明细正式验收](dagster-margin-detail-raw-low-level-design-v1.md#7-2026-11-27-正式单分区验收)

| 场景 | 可复算工作量与验收要求 |
| --- | --- |
| 正常日更 | 每项独立处理一个目标日、一个下载单元和一个正式 Parquet。核准分页且实际行数为 `N`、页长为 `P` 时，满页续拉、短页结束的页数为 `⌊N/P⌋+1`，含整页边界的终止空页。源探测、下载页、同页重试分别记录。每个单元验证一份候选、读回一份正式文件。 |
| 上游等待 | 每个更新 sensor 先查窗口和已提交状态，再对选中日期执行有界探测。设计评审时按每轮探测次数乘以窗口内最大轮数计算实际源请求上限，并记录每 tick 的 Dagster 查询、日历和文件读取次数。每 tick 扫描单一目标日期的数据，日历只读一份正式文件。 |
| 中断或失败后恢复 | 下载器交付前中断，重跑该未完成单元的全部分页；候选或发布中断，优先读取该文件的 checkpoint 与实际状态，发生冲突时停止并保留现场。已完成文件用指纹和内容复核，最终验收按获批数据日逐个核对四个正式文件。 |
| 写入、时长及配额 | 最多在单个下载会话内持有一个接口的一日数据，DuckDB 仅处理该日候选。用获批实样测量单页字节、单日峰值内存、Parquet 字节、全部请求、正常耗时、失败恢复耗时、读回耗时和账号可用请求量。以实测确定请求、超时、内存及 spill 上限和拒绝条件，再进入开发。现阶段没有这四项 DG 的实测资源预算。 |

共享下载器的现有默认值包括单次 HTTP 45 秒、同页至多重试 3 次、响应上限 64 MiB 和单元内存上限 2 GiB。这些是组件配置，不能当作单个 sensor 的耗时或账号配额。每个更新 sensor 的样本探测单独测量。按实际 Dagster sensor RPC 时限和现有 HTTP 单次阻塞行为计算可用余量，在开启下一次探测前检查预算，并使用下载器现有 `DownloadControl` 结束后续等待和请求。隔离验收须覆盖慢响应和重试，证明确有余量返回本轮决策。超出预算时先调整该数据集的探测设计，不能通过抬高整个 DG 的全局时限解决。 [下载器默认配置](../../orchestrator/src/orchestrator/tushare_download/configuration.py) · [现有 sensor 时限用法](../../orchestrator/src/orchestrator/defs/sensors/moneyflow_update_selection.py)

验收按以下顺序进行。两融汇总和明细的历史起点见第 7 节，正式环境操作按确认后的执行计划安排。

1. **来源核验。** 复用已获批的单日样本作为独立对账依据。各 LLD 在获批范围内以隔离入口验证 DG 共享下载器的完整字段、物理类型、过滤和分页行为。正式 DG 凭据和正式湖不得作为隔离测试资源。校验更多自然发布时点和分页前先明确日期、请求与开销，不复做已经取得的 MCP 全日对账。市场统计的覆盖范围和互斥分类分别按该接口复核。
2. **隔离验收。** 用真实样本作输入依据，覆盖同日成功、休市及节后日期、每个必需市场或分类分批到达、整页与短页、缺列、错日期、重复键、合法空值、取消、原子提升前后中断和幂等续跑。缺列反例须覆盖产品当前用不到的字段，例如 `margin_detail.rqchl`。合法样本须证明 `name=NULL`、八十亿级 `vol` 和带小数的融券余额均可按原值读回。通过下载器隔离集成、Dagster 定义以及 Catalog 静态门禁。断言交付范围为这四个 Raw，每个 job 独立选择资产，运行时使用共享下载器。
3. **最小正式验收。** 获准后选一个正常交易日和一个覆盖周五到周一的发布样本，核对目标日、各接口的行数及覆盖、实测分页、每个分区的 materialization 和 blocking checks，以及各接口约定的检查起点与实际到齐时间。用 `hive_partitioning=false` 读回四个正式 Parquet 文件，分别核对全部 9、11、14、9 个物理列，并按业务键将所有字段值与同次下载的记录逐列对账。记录正常执行、中断续跑和最终复核各自开销。更大历史范围需要另列日期、预计请求数、文件数和分批计划。

### 6. 启用汇总和明细的四条 sensor

2026-11-30 管理员批准启用融资融券交易汇总和明细各两条 sensor。只启用 `margin_trade_day_sensor`、`raw_tushare_margin_update_job_sensor`、`margin_detail_trade_day_sensor`、`raw_tushare_margin_detail_update_job_sensor`。两项各自保留专属分区与作业。启用前核对现有 11 月 27 日认证文件指纹、已通过的运行、四条开关、传输与 Lake 条件和明细探测样本。11 月 30 日数据没有正式文件或运行，正式日历显示需在 12 月 1 日开市后对应前一交易日处理。

工作目录 `/Users/congming/github/goldenshare/lake_console/orchestrator`。使用既有 `http://127.0.0.1:3000/graphql` 的 `orchestrator/__repository__`，先启用两个登记 sensor，再启用两个更新 sensor，各发送一次 `startSensor`。本次开启在北京时间日更窗口之外，当晚两个登记 sensor 查到上一交易日已登记，两个更新 sensor 等待下一次窗口。正式运行仅由已有自动流程按窗口发起，按第 5 节及各 LLD 的请求与回读预算执行。

```sh
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-margin-enable.yZwloNVM/control.py start
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-margin-enable.yZwloNVM/control.py observe <启用时间戳>
```

读取四条 sensor 的实际状态，必要时读取当次自然 tick。若请求结果不明，先读回状态，续做时只处理确认为停止的原目标。保留游标、已有分区和文件，由原 job 与两项检查验收下一开市日上午的自动交付。临时执行文件在收尾后清理。

北京时间 20:42 四条均已启用并读回 `RUNNING`。首次自然检查均无错误，两条登记 sensor 确认上一交易日已登记，两条更新 sensor 因不在探测窗口内跳过，当轮没有提交作业。此时两项正式 Raw 和分区登记各 1 天，均为 2026-11-27。首次自动日更面向 2026-11-30，历史范围见第 7 节。

### 7. 两融历史回补起点

管理员确认融资融券交易汇总 `margin`、融资融券交易明细 `margin_detail` 自 2013 年起回补。正式 DG 的 SSE 交易日历确认首个开市日是 2013-01-04。以已正式验收的 2026-11-27 为衔接点，历史缺口为 2013-01-04 至 2026-11-26 的 3,374 个开市日，每个数据集各 3,374 个单日分区。2026-11-27 已通过正式验收，就保留既有文件和事件。

| 日期 | Tushare 只读证据 |
| --- | --- |
| 2013-01-04 | 汇总沪、深各 1 条。明细 276 个唯一证券键，沪 180、深 96，显式请求的 `name` 全部为 `NULL`。 |
| 2023-02-10 | 汇总单独查询北交所返回空。 |
| 2023-02-13 | 汇总单独查询北交所返回 1 条，明细查询 `835185.BJ` 返回 1 条。明细这一条证明边界日有北交所源记录，逐证券覆盖仍由整日分页交付判断。 |

北交所于 2023-02-13 开始接受融资融券交易申报。历史覆盖将按交易日判断，启动日前校验沪深，启动日起按沪深北校验。DG 日历分段为启动日前 2,454 个开市日、启动日起 920 个开市日。正式提交前分别校验各数据集在这两个日期段的同日覆盖，保留早期明细的合法空名称。 [北交所启动公告](https://www.bse.cn/important_news/200015060.html) · [Tushare 明细字段说明](https://tushare.pro/document/2?doc_id=59)

历史回补按数据集独立设计。每个交易日仍各有一份 Raw 文件、一个分区、一条物化和两项检查。融资融券交易明细原按自然月提交作业，作业内最多三个开市日一次区间分页，已连续验收到 2023-03-03。3 月 6–8 日的跨日分页出现重复证券键，单日单次请求已通过三日只读对账。管理员确认剩余历史改为单日请求，仍按自然月提交作业。正式代码改法、影响范围及验收步骤见明细 LLD。 [明细单日请求 LLD](dagster-margin-detail-raw-low-level-design-v1.md#margin-detail-history-single-day-request)

融资融券交易汇总的原逐日回补已按管理员指令停止。正式读取确认 2013 年 1 月首批完成 19 日，第二批完成 29 日、取消 189 日。含三个历史验收样本，历史范围内 51 日已有正式文件、物化和两项通过的检查，正式 DG 已无在途汇总历史批次，剩余 3,323 日。 [原回补执行记录](dagster-margin-raw-low-level-design-v1.md#12-融资融券交易汇总正式历史回补)

融资融券交易汇总改为一个区间一次下载、一个 DG 作业处理该区间多个待补日期。按自然年分批，区间内逐日校验交易所、写入同一 Raw 资产并记录原有两项检查。先选两个尚未完成的交易日做正式样本，再提交各年剩余缺口。按当前清单合计 15 个批次和 15 次正常源请求，最大单批预计 729 行，已完成日期直接保留。先测样本和第一个自然年批次的实际用时，再确认后续执行窗口。 [汇总区间回补 LLD](dagster-margin-raw-low-level-design-v1.md#margin-range-history-backfill)

2026-11-30 22:45 北京时间，融资融券交易汇总历史回补终验通过。15 个区间作业共发出 15 次源请求，补齐 3,323 个交易日。2013-01-04 至 2026-11-26 的 3,374 个开市日均已登记、落盘和物化，各有两项检查通过。 [正式回补验收](dagster-margin-raw-low-level-design-v1.md#margin-range-history-accepted)

2026-12-01 19:17 北京时间，融资融券交易明细 DG Raw 开发和正式验收完成。以单日单次请求补齐余下 905 个开市日。2013-01-04 至 2026-11-26 的 3,374 个历史交易日全部登记、落盘及物化，各有两项检查通过。与已验收的自动日更衔接后连续覆盖至 2026-11-30。 [明细正式回补验收](dagster-margin-detail-raw-low-level-design-v1.md#margin-detail-single-day-history-accepted)


### 8. 两个市场统计数据集的历史回补

2026-12-01 审计发现，两份原 LLD 只覆盖日更和单日手工恢复。若将单日入口用于全历史，每个开市日都要发源请求、提交 DG 作业并查询文件和事件，排队及重复查询都会随交易日增长。本节和两份 LLD 记录修订后的历史方案，开发与正式回补分阶段验收。

- **分批取数。** 两个数据集各自用共享下载器按闭区间取数。以自然季为验证单位，优先在源端单次回包内取得整窗。2026 年第三季度的 Tushare MCP 实样，各一次请求覆盖正式 SSE 日历的全部 65 个开市日，`daily_info` 得 771 个唯一键，`sz_daily_info` 得 910 个唯一键。2026-11-26 至 11-27 的另两次区间请求分别返回 23 行 14 列和 28 行 9 列，逐日行数与既有单日实样一致。正式区间、页长与历史覆盖以两份 LLD 中的 DG HTTP 对照验收冻结。
- **年度发布。** 每个数据集每个有缺口的自然年提交一个原生 DG 作业，在作业内完成取数、候选校验和发布。候选在正式 staging，正式 Raw 每日一份 Parquet。发布阶段只处理已通过校验的本批候选。每年将待登记日期一次批量登记，年度作业内按发布组批量读取新物化 ID，逐日记录原生物化和两项检查，检查绑定当天文件、物化 ID 和运行。终验按年度核对日期集合与计数，抽样读文件。两个资产按两份 LLD 所定的 `DAGSTER_RUN_ONLY` 策略登记。
- **同范围的成本比较。** 用已验收的两融历史日历 2013-01-04 至 2026-11-26 作估算参照，共 3,374 个开市日、14 个自然年、56 个自然季度。若每季在单次响应内完整交付，每个数据集约 56 个逻辑请求、14 个年度作业，生成 3,374 份日文件、3,374 条物化和 6,748 条检查。分窗重取及同请求重试另计。沪深市场每日交易统计（`daily_info`）的历史范围和日更衔接见[阶段 4](dagster-daily-info-raw-low-level-design-v1.md#daily-info-stage4)。

- **沪深市场每日交易统计的历史范围。** 从 2013 年首个 SSE 交易日 **2013-01-04** 到 **2026-12-01**，包含两端。首个日更数据日为 **2026-12-02**。3,377 个历史交易日已全部回补并通过 DG Raw 正式验收。 [阶段 3 验收](dagster-daily-info-raw-low-level-design-v1.md#daily-info-2013-trial-accepted) · [阶段 4 范围与衔接](dagster-daily-info-raw-low-level-design-v1.md#daily-info-stage4)

- **深圳市场每日交易概况的历史范围和推进顺序。** 历史范围为 **2013-01-04 至 2026-12-01**，首个日更数据日为 **2026-12-02**。阶段 4 的批量回补和终验共验收 3,369 份 Tushare Raw、3,369 条物化和 6,738 项检查，并记录 8 个 Tushare 源缺报日。正式日更验收见该数据集 LLD 第 12 节，两融使用的深交所官网补录见文末。 [阶段 3 正式验收](dagster-sz-daily-info-raw-low-level-design-v1.md#sz-daily-info-phase-three-evidence) · [阶段 4 终验](dagster-sz-daily-info-raw-low-level-design-v1.md#sz-daily-info-phase-four-accepted)

已有 ETF 份额规模按年发布的隔离实测，一次作业发布 243 份文件、243 条物化和 486 条检查，用时 11.84 秒。该数据仅用于证明年度发布与事件登记做法可行，两项市场统计分别测量自己的源下载、年度发布和终验耗时后再扩大范围。 [沪深市场每日交易统计 LLD](dagster-daily-info-raw-low-level-design-v1.md#daily-info-history) · [深圳市场每日交易概况 LLD](dagster-sz-daily-info-raw-low-level-design-v1.md#sz-daily-info-history) · [ETF 年度发布实测](dagster-etf-share-size-raw-low-level-design-v1.md#phase-3-isolated-acceptance)

<a id="market-margin-raw-closeout"></a>

### 9. 正式日更与收尾验收

2026-12-02 核对正式 DG。下列四个作业均由各自更新 sensor 自动提交并成功结束。独立读回四份正式 Parquet 的行列数，文件内的交易日均与分区相符。八项阻断检查均通过，每份文件的两项检查都绑定同一次物化。四项各自的登记和更新 sensor 均为 `RUNNING`。

| 数据集 | 数据日期 | 作业完成时间（北京时间） | 正式 Raw | 物化 ID 与运行 |
| --- | --- | --- | --- | --- |
| 融资融券交易汇总（`margin`） | 2026-12-01 | 08:56:55 | 3 行、9 列 | `8588901` · [DG 运行](http://127.0.0.1:3000/runs/325c394e-84f5-40c3-a6a8-072a98721095) |
| 融资融券交易明细（`margin_detail`） | 2026-12-01 | 08:56:16 | 4,492 行、11 列 | `8588863` · [DG 运行](http://127.0.0.1:3000/runs/4094ccd5-e25c-476c-b3bc-8883ec022358) |
| 沪深市场每日交易统计（`daily_info`） | 2026-12-02 | 19:06:13 | 12 行、14 列 | `8591792` · [DG 运行](http://127.0.0.1:3000/runs/aee4f237-a5ea-4e2c-9c28-2dcec472e821) |
| 深圳市场每日交易概况（`sz_daily_info`） | 2026-12-02 | 23:31:57 | 14 行、9 列 | `8593400` · [DG 运行](http://127.0.0.1:3000/runs/2467b0bd-ac04-4c48-8036-d08311c59003) |

深市 Tushare Raw 保留第 8 节所列历史源缺报状态。两融计算所需字段已用深交所官网独立 Raw 补齐 9 个异常日，管理员已复看走势并确认 2026-05-12 尖峰和原有断点修复。 [产品收尾验收](../../../wealth/docs/pages/wealth-exploration/market-margin-low-level-design-v1.md#10-本机交付收尾)

## 第二部分　产品业务指标口径

五项指标统一使用同一个上一交易日。这里的「沪深」只统计上交所和深交所。沪深 A 股流通市值覆盖全部沪深 A 股的非限售股份，包含未纳入两融标的的股票，按两所的 A 股分类统计合计。

| 指标 | 计算方法 |
| --- | --- |
| **沪深融资余额** | 加总 `margin` 中 `exchange_id=SSE` 和 `exchange_id=SZSE` 的 `rzye`，包含官方汇总中的 ETF。 |
| **沪深融券余额** | 加总两所 `margin.rqye`，包含官方汇总中的 ETF，按金额展示。 |
| **沪深融资余额占 A 股流通市值** | 沪深融资余额 ÷ 同日沪深 A 股流通市值。 |
| **沪深两融余额占 A 股流通市值** | 加总两所的 `margin.rzrqye`，再除以同日沪深 A 股流通市值。分子等于沪深融资余额与融券余额之和。 |
| **沪深 A 股融资买入占比** | 从 `margin_detail` 按当日证券身份筛出沪深 A 股股票，加总 `rzmre`，除以同日沪深 A 股股票成交额。分子和分母均按 A 股股票统计，ETF 和 B 股排除在外。 |

**沪深 A 股流通市值（元）** = `daily_info` 中 `SH_A` 和 `SH_STAR` 的 `float_mv` 之和 × 100,000,000 + `sz_daily_info` 中「主板A股」和「创业板A股」的 `float_mv` 之和。

**沪深 A 股成交额（元）** = `daily_info` 中 `SH_A` 和 `SH_STAR` 的 `amount` 之和 × 100,000,000 + `sz_daily_info` 中「主板A股」和「创业板A股」的 `amount` 之和。

沪市字段单位为亿元，深市字段和两融金额字段统一按元参与计算。三个比例乘以 100 后按百分比表达。两融余额占比的分子保留官方两融汇总范围，分母是 A 股市场规模。融资买入占比的证券身份以当日沪深 A 股为准。

### 深交所官网历史数据补录

2026-12-02，深交所官网「证券类别统计」的 9 个交易日已发布到独立来源的正式 DG Raw 并通过检查。每项深市分母优先取同日 Tushare 两个 A 股板块的有效值。缺失或无效时，使用官网同日同板块的值。2022-02-07 同批补录，当前三年走势覆盖另外 8 日。正式发布证据见[深圳市场每日交易概况 Raw LLD 第 13 节](dagster-sz-daily-info-raw-low-level-design-v1.md#13-深交所官网证券类别统计补录)。页面验收见[沪深两融概览与走势 LLD 收尾记录](../../../wealth/docs/pages/wealth-exploration/market-margin-low-level-design-v1.md#10-本机交付收尾)。
