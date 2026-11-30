# DG 指数每日指标 Raw 详细设计 v1

更新日期 2026-11-30。配套 [接入方案](dagster-index-daily-basic-raw-onboarding-plan-v1.md)。历史起点已经确认。文中代码为拟新增或拟登记项，已完成的是源端取样、分页对照和日期预算核验。

## 1. 执行对象和代码落点

唯一正式 Raw 写入作业处理一个交易日。手动日更由它直接下载。历史入口按自然月批量下载到 staging，再由同一作业发布各日候选。下表路径相对于 [orchestrator 工程](../../orchestrator/README.md)。

| 位置 | 计划改动 |
| --- | --- |
| `src/orchestrator/tushare_download/contracts/index_daily_basic.py` | 声明 `index_daily_basic@1` 完整源契约，源接口名 `index_dailybasic`。在 `contracts/__init__.py` 和 `dataset_transport_mapping.py` 分别登记此契约和 `http_pro` 绑定。 |
| `src/orchestrator/defs/index_daily_basic_contract.py` | 定义本数据集身份、键名、历史下限和日期解析。引用源契约的完整字段顺序，提供写入类型映射。 |
| `src/orchestrator/defs/partitions.py`、`paths.py` | 新增 `cn_a_index_daily_basic_trade_days`。新增 `raw_index_daily_basic_path()`、`raw_index_daily_basic_staging_path()`。分区键 `YYYY-MM-DD`，运行前用既有 SSE 交易日历核验。 |
| `src/orchestrator/defs/io/index_daily_basic_raw.py`、`assets/index_daily_basic.py` | 独立的 `download_index_daily_basic_day()`、`audit_index_daily_basic_file()` 和 `publish_index_daily_basic_day()`。资产 `raw_tushare_index_daily_basic` 组织单日下载、校验和发布。 |
| `src/orchestrator/defs/bootstrap/index_daily_basic_history.py` | 新增手动历史入口 `prepare_index_daily_basic_history()`，读取已冻结的待补交易日，复用同一下载契约、校验和候选写入函数。输出逐日 checkpoint，供单日作业按批次号接续。 |
| `src/orchestrator/defs/checks/index_daily_basic_checks.py`、`jobs/index_daily_basic_update.py` | 定义下文两项 blocking check，绑定同一动态分区。 `raw_tushare_index_daily_basic_update_job` 只选本 Raw 资产及两项检查。 |
| `src/orchestrator/defs/catalog/lake_assets.py`、`catalog/name_mapping.py`、`run_contracts/asset_column_schemas.py` | 注册分区模型 `trade_date_partition_raw_index_daily_basic` 和资产条目，中文名「指数每日指标」。登记 Raw、行情分组、Tushare、源契约、物理字段、路径和两项检查。写入策略为 `PARTITION_FILE_ATOMIC_REPLACE`，事件策略为 `DAGSTER_RUN_ONLY`。 |
| `tests/test_index_daily_basic_raw.py` | 覆盖实际资产作业、独立分区、检查、临时文件和请求边界。另补下载器注册与 Catalog 静态断言。 |

作业只读 `silver_trade_calendar`。它是日历依赖，作业 selection 只有本 Raw 资产及两项检查。复用现有 `TushareDownloader` 与 `DuckDBResource`。CodeGraph 和源码核对覆盖下载器、候选 writer 和同类单日作业，公共注册只增加此数据集的条目。 [下载器 API](../../orchestrator/src/orchestrator/tushare_download/download_api.py#L16) · [候选 writer](../../orchestrator/src/orchestrator/defs/tushare_api_io.py#L632) · [单日作业范例](../../orchestrator/src/orchestrator/defs/jobs/margin_update.py#L8)

## 2. 下载合同和物理字段

`DownloadTask("index_daily_basic", BY_POINT, points=trade_days)`。单日更新的 `trade_days` 仅有该分区，历史下载可传一组已确认交易日。现有 `UnitPlanner` 每日展开一个下载 unit，将日期转为 `trade_date=YYYYMMDD`，显式请求 12 字段及 `limit/offset`。页长 3,000，`offset` 从 0 起每次加 3,000。满页继续，空页或少于 3,000 行的短页结束。取数前拒绝早于 2020-01-02、休市和日历未覆盖的日期。实测不带指数代码的区间请求被源拒绝，逗号合传日期或代码均为空。逐日全代码有两个相邻开市日各 15 行的对照。 [下载 unit 展开](../../orchestrator/src/orchestrator/tushare_download/unit_planner.py#L33)

| 物理列与顺序 | 源类型与含义 | Parquet 类型 | 空值 |
| --- | --- | --- | --- |
| 1 `ts_code` | 字符串，含交易所后缀的指数代码 | `VARCHAR` | 必有、非空 |
| 2 `trade_date` | 字符串，`YYYYMMDD` | `VARCHAR` | 必有、非空 |
| 3 `total_mv` | 数值，总市值（元） | `DECIMAL(20,4)` | 可空 |
| 4 `float_mv` | 数值，流通市值（元） | `DECIMAL(20,4)` | 可空 |
| 5 `total_share` | 数值，总股本（股） | `DECIMAL(20,4)` | 可空 |
| 6 `float_share` | 数值，流通股本（股） | `DECIMAL(20,4)` | 可空 |
| 7 `free_share` | 数值，自由流通股本（股） | `DECIMAL(20,4)` | 可空 |
| 8 `turnover_rate` | 数值，换手率，源单位 | `DECIMAL(12,4)` | 可空 |
| 9 `turnover_rate_f` | 数值，自由流通股本口径换手率，源单位 | `DECIMAL(12,4)` | 可空 |
| 10 `pe` | 数值，市盈率 | `DECIMAL(18,4)` | 可空 |
| 11 `pe_ttm` | 数值，滚动市盈率 | `DECIMAL(18,4)` | 可空 |
| 12 `pb` | 数值，市净率 | `DECIMAL(18,4)` | 可空 |

精度与可空性参考 [Prod Raw 字段](../../../src/foundation/models/raw/raw_index_daily_basic.py#L15)。下载器 HTTP 数值用 `Decimal`。写入前验证可无损表示，保留合法空值和负数。源返回缺列、非法日期或超精度时保留错误证据，停止该分区。类型、键和日期校验由 Raw 业务层执行。

### 分页和行覆盖

1. 单日作业直取要求 session 成功且仅有一个完成 unit。历史下载逐一处理已交付 unit，要求当天的 `all_scopes_complete=true` 才可写该日候选。逐页字段集合须符合合同，各行日期均等于分区。同日合并后每个 `(ts_code, trade_date)` 只出现一次，重复页或重复键均报错。
2. 记录每一页的 offset、行数和结束原因。失败沿用下载器的同页重试，接收成功后才前移 offset。开市日合计零行留待核查，既有分区结果被保留。
3. 已测 2026-11-27 用 5 行页长返回 `5/5/5/0`，15 行与独立整页数据逐列一致。用拟上线的 3,000 行实际页长测 2020-01-02 和 2026-11-27，各发一页取得 14、15 行，下载耗时约 0.143、0.103 秒，两天数值均可无损写入规定类型。
4. 日历确认应取哪些日，源端实际记录决定当日代码。metadata 保留代码数量和代码清单用于核验覆盖变化。当前页面名单和 15 行实测值均不用作固定完整性条件。近期分区的源端发布状态有疑问时先做定点核验。

## 3. 发布、检查和失败恢复

正式文件为 `/Volumes/datasource/data_lake/raw/tushare/index_daily_basic/trade_date=<YYYY-MM-DD>/part-000.parquet`。候选和 checkpoint 放在 `/Volumes/datasource/data_lake_staging/index_daily_basic/run_id=<run_id>/trade_date=<YYYY-MM-DD>/`。隔离验收采用同结构的临时根和临时 instance。

1. 全页下载和写前校验完成后，用 `write_verified_tushare_raw_candidate(..., target_path=candidate_path)` 写候选并逐列读回。物理列检查用 `hive_partitioning=false`。准备 checkpoint 记录分区、目标、源行数、逻辑页、实发次数、候选 SHA-256 与提升前目标指纹或缺失状态。
2. 核验同设备、指纹和目标状态后经 `os.replace` 提升，读回正式文件指纹并记录完成。若未生成合格候选就中断，重取一天。已准备候选时，验证后接续提升。若正式文件匹配准备记录且尚缺物化或检查，使用原运行关联的 checkpoint 恢复事件和检查，免再请求 Tushare。
3. 历史候选在本数据集 staging 中使用 `history_batch_id=<history_batch_id>` 代替 `run_id`，按日记录完成证据。单日作业在历史模式使用批次号与实际分区锁定候选，复核冻结清单、契约版本、分区、页账、候选和原目标指纹，再采用同一发布函数。消费候选期间源请求为零。候选缺失或不符时该运行报出原因，回到历史下载阶段处理该日。
4. 续跑先按批次清单和分区核对准备记录、已有运行、文件和事件。Dagster 重试关联原 `run_id` 或原历史批次号。新一轮只领取未准备、未通过的日期。中断保留逐日合格候选和已发布结果。核验现有正式 Dagster 队列串行配置，同一分区的手动更新与历史回补分开提交。

| Blocking check | 作用 |
| --- | --- |
| `raw_tushare_index_daily_basic_source_contract_check` | 检查正式文件 12 个物理列的名称、顺序、类型及键列非空。 |
| `raw_tushare_index_daily_basic_partition_coverage_check` | 日期与分区一致，一日每代码一行且文件非空。行数、指纹与对应物化的完整下载证据一致。 |

候选和正式检查共用判定逻辑。Catalog 登记稳定 schema，物化和检查 metadata 记录观察列、分区日期、代码数量、行数、页数、文件路径及指纹。日志说明下载、校验、提升、恢复或检查的阶段及失败原因，区分逻辑页和实际发送计数。

## 4. 历史和验收预算

正式 SSE 银层交易日历中，2020-01-02 至 2026-11-27 有 **1,673 个不同开市日**。正式批次用获批截止日重新计算，扣除文件和事件已通过的日期。每批冻结一个自然月的待补日期，只登记必要分区。一个下载实例只开一个活动 session，每个并行下载实例领取互斥日期组，返回一个完整日期就写候选并释放行数据。HTTP transport 当前每次发送单独打开和关闭连接。加速来自并行处理不同日期，以及把源下载移到单日发布作业之前。官方队列仍按现有配置发布一个分区一个原生运行。 [下载 session](../../orchestrator/src/orchestrator/tushare_download/download_session.py#L134) · [HTTP 连接生命周期](../../orchestrator/src/orchestrator/tushare_download/http_transport.py#L132)

| 项目 | 预算与依据 |
| --- | --- |
| 正常源请求 | 每日实际 `R` 行，逻辑页数按 `floor(R/3000) + 1` 计。按已观测的一页估算，1,673 日对应 1,673 个逻辑请求。 |
| 重试和续跑 | 公共下载器当前每逻辑页首发加最多 3 次同页瞬时重试。若全部为一页，首轮发送最多 6,692 次，分月使用。恢复已提升文件只需原 checkpoint、正式文件和缺失检查；重新下载另计该日的逻辑页及重试。 |
| 下载并发与耗时 | 现有两天下载耗时约 0.143、0.103 秒，仅代表单日源端测量。首批先用获批日期、账号额度及隔离压测确定并发候选，在首批互不重叠的日期组比较串行与有界并行，记录实际发送、重试、限流、每秒完成日期和内存。择吞吐提升且符合账号额度的并发数，源端限流时停止增加并发并按现有失败策略恢复。 |
| 文件、资源和事件 | 同时持有的下载结果受并发实例数和每实例一个日 unit 约束，单个正式作业只消费一个日分区。该范围对应 1,673 份文件、1,673 条物化和 3,346 条检查通过记录。分别计下载、发布排队、恢复和抽验耗时，并记录响应字节、候选字节和峰值内存，用于冻结后续批次预算。 |
| 收尾 | 按批核对日历、待补计划、物化、两个通过检查和正式目录集合。每批抽读首尾日及异常日期。最终按日期集合和已验收批次对账，不为收尾重新下载历史。 |

实际使用量超出获批样本或批次预算时暂停核对。通常手动提交单日 job。自动触发需单独确认源发布时刻和重试窗口，当前设计无自动提交入口。

## 5. 分阶段验收对账

| 要求 | 阶段 1 隔离用例 | 阶段 2–3 正式证据 |
| --- | --- | --- |
| 从 2020 开始按开市日取 | 2020-01-02 可运行。前一日、休市、未覆盖日拒绝且源读取零次 | 2020-01-02 有 14 行，2020-12-31 有 15 行且包含科创 50，2026-11-27 有 15 行 |
| 翻页取齐 | 满页续取、空页结束和短页结束，重复、缺列及途中失败时保留旧目标 | 记录样本每页 offset、行数、键与 12 列读回。批量按应有日历对账 |
| 源值保留 | 双行情代码、合法空值、负数均保存。错日、重复键、超精度拒绝 | 对照正式样本源数据和 Raw 文件逐列值 |
| 历史速度与取全 | 多日任务展开正确，日期互斥、满页续取。经过失败或取消后，已校验日期原样接续，未完成日期才重下 | 实测首批下载吞吐和实发次数，覆盖完整日历集合，发布候选时源请求为零 |
| 独立发布与恢复 | 作业仅选本资产及两检查。验候选批次不匹配、提升前中断、提升后缺事件和目标冲突 | 物化、检查、文件绑定同一个分区。核对恢复是否复用候选或目标 |

阶段 1 在现有虚拟环境使用临时 DG 与 Lake 跑数据集测试、下载器注册、Catalog／运行合同回归，并做既有 Ruff 和隔离定义检查。阶段 2 经批准运行上述三个样本，一页每分区预计 3 个逻辑页，现有重试上限下最多 12 次发送，恢复重取另行计量。阶段 3 先以 2020 年 1 月未通过的交易日为首批，经完整对账后按月推进。官方 Dagster 版本及队列配置在正式执行前核验。 [DG 接入 7A](../templates/dagster-dataset-onboarding-template.html#source-contract-budget) · [历史回补规范](../templates/dagster-dataset-onboarding-template.html#backfill)
