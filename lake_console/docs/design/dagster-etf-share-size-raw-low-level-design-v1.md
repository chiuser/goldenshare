# DG ETF 份额规模 Raw 低层设计 v1

**第 1 阶段已实现，隔离验收通过。** 依据 [DG ETF 份额规模 Raw 接入方案](./dagster-etf-share-size-raw-onboarding-plan-v1.md)。本项目交付 Tushare 全市场 ETF 份额规模的 DG Raw 资产、历史补录、日更和检查。首批历史为 **2020-01-02 至 2026-11-30**，含两端。依赖 DG 现有沪深 A 股交易日历，只向 Tushare 取源。交付范围止于 DG Raw，Silver、Gold、Prod、财势探查指标、API 和页面属于后续工作。

## 1. 数据集、分区和作业

| 定义项 | 设计和实现位置 |
| --- | --- |
| 数据集 | `etf_share_size`，中文名「ETF 份额规模」，数据来源 Tushare `etf_share_size`。新增 DG 源契约 `etf_share_size@1`，登记在 `tushare_download/contracts/etf_share_size.py`、`contracts/__init__.py` 和 `dataset_transport_mapping.py`，绑定共享 HTTP Pro transport。复用 DG 独立契约和配置，登记前核对已有数据集名称映射。 |
| 资产 | `raw_tushare_etf_share_size`，`Raw / quote_data / quote`，实现于 `defs/assets/etf_share_size.py`。声明依赖 `silver_trade_calendar`，只读该日历的 `exchange = 'SSE'`、`is_open = true`、`trade_date`。交易所条件只用于日历，ETF 份额规模取数不加市场过滤。资源复用 `lake_root` 和 `duckdb`。 |
| 分区 | `defs/partitions.py` 登记动态分区集合 `cn_a_etf_share_size_trade_days`。Catalog 登记 `trade_date_partition_raw_etf_share_size` 及其与集合的映射。分区键为 `YYYY-MM-DD`，一开市日一分区。注册只说明日历允许该日期执行，数据是否齐备由正式文件和检查判定。 |
| Catalog 与元数据 | `defs/catalog/lake_assets.py` 登记 `LakeAssetCatalogEntry`、两项 blocking check 和固定路径模板。`defs/run_contracts/asset_column_schemas.py` 声明八条 `ColumnContract`。资产用 `build_asset_definition_metadata` 登记源接口、来源分类「ETF专题」、源文档、分区路径和稳定列契约。物化结果与检查分别复用 `build_materialization_metadata`、`build_check_metadata`。 |
| Raw Job | `raw_tushare_etf_share_size_update_job`，在 `defs/jobs/etf_share_size_update.py` 注册。选择本资产及其两项检查。每个 run 提供一个分区键。日更通过同一资产操作的默认配置取单日，历史通过 `history_batch_id` 发布已封存的日候选。作业选择不包含日历物化。 |
| 自动化 | `etf_share_size_trade_day_sensor` 注册日常分区，`raw_tushare_etf_share_size_update_job_sensor` 提交单日作业。分别放入 `defs/sensors/`，都使用 `DefaultSensorStatus.STOPPED`，按 §6 启用。历史分区通过获批批次登记。 |
| 注册和取证 | 沿用 `definitions.py` 的 `load_from_defs_folder`。文件模板在 `defs/paths.py`，下载结果校验、写候选、发布与读回在 `defs/io/etf_share_size_raw.py`，检查在 `defs/checks/etf_share_size_checks.py`，历史准备入口在 `defs/bootstrap/etf_share_size_history.py`。资产、Job、sensor 共享 `defs/etf_share_size_contract.py` 的数据集局部定义，包括首批历史上界和试运行放行时刻。 |

历史入口只负责计划、取数、登记和准备。正式写入统一由 Raw Job 承担。代码落点以现行[指数每日指标 Raw 资产](../../orchestrator/src/orchestrator/defs/assets/index_daily_basic.py)、[历史入口](../../orchestrator/src/orchestrator/defs/bootstrap/index_daily_basic_history.py)、[检查](../../orchestrator/src/orchestrator/defs/checks/index_daily_basic_checks.py)和 [DG Catalog](../../orchestrator/src/orchestrator/defs/catalog/lake_assets.py)为参照。设计清单沿用 [DG 数据集接入模板](../templates/dagster-dataset-onboarding-template.html)及 [Dagster 分区和回补](https://docs.dagster.io/guides/build/partitions-and-backfills)。

## 2. 源字段和公共下载器

源请求每次显式传递同一顺序的八列。解析后按字段名映射，检查每页都恰好返回八个字段，Raw 固定按表中顺序写入。源字段的空值和缺列有不同含义。四个数值字段用下载组件返回的十进制数值精确校验位数，能无损表示才写入声明类型。舍入会改变数值时保留问题记录并暂停该单元。

| 顺序 | 字段 | 源类型 → Raw 类型 | 值与约束 |
| --- | --- | --- | --- |
| 1 | `trade_date` | 字符串 → `VARCHAR` | 交易日，必填，完整保留 `YYYYMMDD`。核对为合法日期、属于请求内预期开市日且等于日候选分区。 |
| 2 | `ts_code` | 字符串 → `VARCHAR` | ETF 代码与交易所后缀，必填且非空白，保存原值。与交易日组成唯一键。 |
| 3 | `etf_name` | 字符串 → `VARCHAR` | 基金名称，保留文本和 `NULL`。 |
| 4 | `total_share` | 数值 → `DECIMAL(24,6)` | 总份额，万份，保留原单位和 `NULL`。 |
| 5 | `total_size` | 数值 → `DECIMAL(24,6)` | 总规模，万元，保留原单位和 `NULL`。 |
| 6 | `nav` | 数值 → `DECIMAL(18,8)` | 单位净值，元/份，显式请求，保留 `NULL`。 |
| 7 | `close` | 数值 → `DECIMAL(18,8)` | 收盘价，元，显式请求，保留 `NULL`。 |
| 8 | `exchange` | 字符串 → `VARCHAR` | 源交易所标记，保留文本和 `NULL`。 |

调用 `TushareDownloader.load().download(DownloadTask(...), control=..., on_progress=...)`，消费完整的 `UnitResult` 和最终会话状态。沿用公共请求构造、凭证、HTTP transport、响应解析、重试、计数器和取消。日报或历史边界调用都使用同一数据集契约。源契约使用策略 2（OFFSET 分页），从 0 开始，页大小和步长均为 5,000，以短页或空尾页结束。源未提供可信总数，范围按闭区间处理。所有正式请求都省略 `ts_code` 和 `exchange`，覆盖源实际返回的 ETF。

| 入口 | 公共任务 | 发给 Tushare 的参数 |
| --- | --- | --- |
| 日更 | `DownloadTask("etf_share_size", DownloadMode.BY_POINT, points=(day,))` | `trade_date=YYYYMMDD`、八字段、`limit=5000`、`offset`。日期仅取分区键。 |
| 历史、缩窗及缺口复核 | `DownloadTask("etf_share_size", DownloadMode.BY_RANGE, time_range=TimeRange(start, end))` | `start_date` 和 `end_date` 同一窗口各页恒定、八字段、`limit=5000`、`offset`；每窗口一会话。 |

历史入口发起 `BY_RANGE` 前，用该窗口冻结的开市日清单确认覆盖 2 至 5 个连续开市日。公共下载器使用当前的接口和控制参数，依源分页终点决定何时结束。页数和发送次数用于对账与估算。进度观察只收集页位置、行数等证据。

- 公共下载器按现有规则处理源错误、无效 JSON、行宽与响应字段清单不匹配、单页超出源请求大小等协议问题。公共层报错时，记录日期区间、失败位置、错误原因和实际发送次数，整个窗口进入待核状态。
- 本数据集在整窗返回后核对已观察字段集合、页账与结束条件，逐行校验开市日期、非空业务键、唯一性和数值无损精度。收到完整分页和会话成功结果后才进入日候选准备。发现异常或页账不足以证明完整结束时，由整窗校验拦住，保留错误及可用源证据供运营核验。验收关注异常窗口能否在写候选前被拦住。
- 回包结构和键都合法时，仍可能少返回某日的部分记录。用代表性的五日窗口与覆盖相同日期的较短窗口按八列对账，发现疑似缺失时按 §3 做有界核对。正式文件与本次源回包一致是 Raw 检查结论，源端是否漏返由有独立参照的样本验证或专项核对判断。

现行接口按 [Tushare ETF 份额规模](https://tushare.pro/document/2?doc_id=408)和[仓库源文档](../../../docs/sources/tushare/ETF专题/0408_ETF份额规模.md)核对。公共实现见 [下载规范](../architecture/tushare-download-component-usage-v1.html)、[入口](../../orchestrator/src/orchestrator/tushare_download/download_api.py)、[分页发送](../../orchestrator/src/orchestrator/tushare_download/page_download.py)、[进度观察](../../orchestrator/src/orchestrator/tushare_download/download_progress.py)、[HTTP 计数](../../orchestrator/src/orchestrator/tushare_download/http_transport.py)及[当前同类接入](../../orchestrator/src/orchestrator/defs/io/index_daily_basic_raw.py)。

## 3. 历史批次、日候选与续跑

1. **只读预演。** 给定首末日期、目标配置及交易日历，按年生成升序开市日，每 5 日一组。若最后剩 1 日，将最后两组划成 4 日加 2 日，固定每个窗口的单位日期、闭区间及待写日期。预演汇报日历版本或摘要、已有文件及交付证据、预计窗口/页数、剩余空间及获批日期范围。专项补缺以获批范围内覆盖缺口的多日窗口为单位，已交付的邻日只作对账。
2. **冻结与登记。** 批次标识由冻结清单的摘要生成，绑定范围、开市日、窗口、源契约版本和上一个接续点。正式批次将清单写入 `/Volumes/datasource/data_lake_staging/etf_share_size/history/<history_batch_id>/`，并用现行 Dagster instance 动态分区授权流程登记清单内尚未登记的日期。每次只处理有待补日期的窗口。历史批次清单和续跑记录变更只写 staging。
3. **开始窗口。** 检查取消、冻结的开市日清单和 staging。每次开启一个窗口会话，留存请求日期、页位置、每页行数、实际发送数、重试数和接收时点。会话结束按公共计数记账。进程异常退出时，保留已取得的记录，无法回溯的发送次数记为未知。
4. **异常处理和复核。** 公共下载失败或整窗校验失败时暂停对应窗口，报告起止日期、原因和可用证据，并保留已完成窗口。缺少预期开市日、发现覆盖差异或有证据怀疑源端区间回包有误时，在批准范围内重取原窗口或用较短多日窗口复核。五日窗可拆成 2 日和 3 日，两日窗可调整两端或重查原窗。对重叠日期做八列多重集比对，记录漏行及差异。持续为空时提交运营确认，记录为证实源无数据。补录和复核均为多日区间。
5. **完整窗口才写日候选。** 会话成功并且页账从 0 开始连续、最后一页短或空、页行数合计等于结果行数。校验日期落在预期开市日清单、主键非空且唯一、八列类型和数值可无损写入。日期、键、列或精度异常即封存可取得的源/异常记录及页账，暂停发布窗口，保留发生异常的原始值。有效结果以 DuckDB 连接和列式数据按日写候选，候选排序 `trade_date, ts_code`，`hive_partitioning=false` 读回。读回逐日按八列对源列式表进行双向 `EXCEPT ALL`，并核对计数与类型。只为待补且有值的日期生成日候选。
6. **批次记录与续跑。** 窗口记录区间、预期开市日、页账、用量、源每日期行数、状态和缺口结论。日记录包括源窗口标识、契约版本、分区键、源日行数及内容摘要、候选路径及文件 SHA-256。先写记录和候选，完整窗口最后原子写完成标记。只有完整封存的记录才交给 Raw Job。未完整窗口按原边界从第一页重启；已记录的子窗口边界复用；已校验候选按摘要复用。当前窗口之前已有的完成记录继续有效。

逐日状态采用 `待取数 → 候选通过 → 已提升 → 两项检查通过`。确认源为空单独记录，失败需要保留日期及原因。已提升、检查尚未齐备的分区按 §4 恢复。当已交付邻日在重叠窗口中出现变化时停止并审核差异，正式历史保持原证据。日常窗口外的历史缺口使用同一入口。

## 4. Raw Job 发布和幂等边界

| 参数或输入 | 日更 | 历史发布 |
| --- | --- | --- |
| `partition_key` | 已注册的 ISO 日期，依 §6 开放 | 已注册且在批次清单内的 ISO 日期 |
| `history_batch_id` | 留空 | 必填，与冻结清单摘要和日期绑定 |
| 候选位置 | staging 根下 `etf_share_size/runs/<run_id>/trade_date=YYYY-MM-DD/` | staging 根下 `etf_share_size/history/<history_batch_id>/trade_date=YYYY-MM-DD/` |

候选与正式文件均为 `part-000.parquet`。正式落点为 **`/Volumes/datasource/data_lake/raw/tushare/etf_share_size/trade_date=YYYY-MM-DD/part-000.parquet`**。复用 `copy_query_to_parquet` 和 `read_parquet`，沿用现有列式候选的 DuckDB 流程。在一个窗口的连接内注册列式输入，先校验 Decimal 精度、日期和页账，再以声明类型投影八列，`ORDER BY trade_date, ts_code` 写入日候选。现行 `write_verified_tushare_raw_candidate` 内部逐行绑定参数，且没有排序参数，因此采用共同的 COPY 和读回工具。内容摘要对排序后的八列逐行计算 SHA-256。编码采用 UTF-8 JSON 行、固定列序、数字用对应 DECIMAL 的固定小数位字符串、空值用 JSON null，防止空串、数值字符串和空值混算。摘要版本通过源契约绑定。另存文件 SHA-256 用于确认提升、重放和检查对象。

分区日期处在已冻结的首轮历史范围时，Raw Job 须提供 `history_batch_id`，启动前校验参数，缺失时在发出任何源请求之前停止。历史上界之后的日常处理和获批日更试运行走单日模式；后续续批或日常窗口外的专项补录提供批次标识，仍以多日取数后逐日发布。历史重取和更正遵循多日窗口及原批次证据约束。

历史发布使用冻结的 `plan.json`，其中记录首末日期、契约版本、接续点和按窗口标识索引的开市日及待发布日期。批次标识为该文件内容摘要。窗口只在候选准备完毕后写 `windows/<window_id>.json`，含批次标识、窗口标识和逐日交付记录摘要。分区目录内的 `delivery.json` 在提升前封存，包含分区日期、批次和窗口、候选文件 SHA-256 及源证据。作业校验三者绑定。日更用同样的日交付记录，批次和窗口标识留空。提升后另写 `checkpoint.json`。隔离测试按已确认样本创建已封存的历史候选，历史准备入口本身在第 2 阶段开发。

1. 日更分页完整后生成、读回并封存日候选及源证据。历史发布在取候选前校验冻结批次摘要、完成标记、日记录和来源窗口边界。
2. 用 DG 现有 staging 文件锁方式按数据集和分区日互斥。持锁后查看目标、校验候选文件和内容摘要、检查取消及候选与目标目录的 `st_dev`。新目标用一次同文件系统 `os.replace` 原子提升；读回正式文件，核对文件 SHA-256，原子记载该日期的发布 checkpoint。释放锁前封存本次物化所需事实。
3. 已有正式文件与候选的八列内容一致且本次核对通过时复用已有正式文件，记录实际文件 SHA-256。已通过的分区在计划或 sensor 中直接跳过。不同内容的已有目标按冲突处理，保留两侧摘要及差异。源更正由运营按已确认的日期和差异批准后才进入替换流程，仍走同一写入和检查边界。
4. 文件已提升但 checkpoint 或事件缺失时，由运营重放同日发布。优先读回原运行或冻结批次在提升前已封存的记录，核对目标字节和内容，再补同一次重放 run 的物化及两项检查。缺少可验证记录或正式内容冲突时停留在待核状态。恢复时禁止仅凭文件存在补事件。

物化事件记录正式 URI、真实行数、实际读回列、交易日、正式文件 SHA-256 和 `goldenshare/audit_file_version`，后者用现有 `stat_version` 获取设备、inode、字节数及修改/状态变更时间。复用 `goldenshare/source` 记录契约版本、取数模式、范围、接收时点、页位置/行数/终止证据、源日行数和八列摘要。历史另带 `goldenshare/history_batch_id`。异常回包具体行只存在 staging 的诊断证据。作业内检查绑定本 run、目标分区的物化事件及已封存摘要。参照 [DuckDB 工具](../../orchestrator/src/orchestrator/defs/duckdb_sql.py)、[现行列式候选](../../orchestrator/src/orchestrator/defs/io/stk_factor_pro_candidates.py)、[正式文件加锁方式](../../orchestrator/src/orchestrator/defs/daily_basic_raw_io.py)、[文件身份](../../orchestrator/src/orchestrator/defs/checks/daily_audit_coverage.py)和[元数据构建器](../../orchestrator/src/orchestrator/defs/run_contracts/metadata.py)。

## 5. 两项 Blocking Check

用同一分区上的两个 `AssetCheckSpec(blocking=True)`，复用同类 `multi_asset_check`，一次打开正式文件并共享审计结果，正常 job 选择两项。正式视图用 `hive_partitioning=false`，防止路径分区键覆盖源字段。检查只读正式文件与同分区交付事实，源 HTTP 为零。

| 检查 | 通过条件 | 失败证据 |
| --- | --- | --- |
| `raw_tushare_etf_share_size_source_contract_check` | 文件可读，恰好八列，列顺序和物理类型为 §2 所列。每条交易日字符串合法、代码非空且两列组合唯一。合法源 NULL 保留。 | 缺文件或读失败、列/类型不符、非法日期、空键、重复键。记录路径、受影响数量和有限错误样本。 |
| `raw_tushare_etf_share_size_partition_coverage_check` | 正式文件只含目标日，行数与封存的源日行数相等，八列内容摘要和正式文件 SHA-256 匹配。来源账证明相同契约与模式、连续页和短页或空尾页，历史窗覆盖目标日期且符合 2 至 5 个开市日的要求。校验事件指向同一物化记录与正式路径。 | 历史/日更日期绑定、摘要、行数、分页凭据、物化归属或文件路径不符。记录差异原因及实际/预期行数。 |

一项失败即该日待核。正式交付验收需同一有效物化对应两项通过及实际文件相符。作业失败或检查缺失时，文件及来源证据保留供复核。参考 [Dagster Asset Checks](https://docs.dagster.io/guides/test/asset-checks)和[现行同类检查](../../orchestrator/src/orchestrator/defs/checks/index_daily_basic_checks.py)。

## 6. 分区注册、日更时间和诊断

| 阶段 | 时间、输入和行为 |
| --- | --- |
| 历史注册 | 运营批准历史批次后，按冻结清单注册缺失分区。注册结果和候选/发布状态分开记录。 |
| 日常注册 sensor | `etf_share_size_trade_day_sensor` 复用 `build_trade_day_partition_registration_result`，用已验收历史上界后的第一日作下界，按现有日历默认当日北京时间 **16:00** 后可登记，每个 tick 最多注册 **2 日**。16:00 来自共享日历注册规则，注册本身不取源或提交 Job。 |
| 日更 update sensor | `raw_tushare_etf_share_size_update_job_sensor` 采用北京时间 `Asia/Shanghai`，试运行最早放行 **T+1 自然日 08:35**。按截至当前的最近 10 个已到门槛、晚于冻结历史上界的开市日判断。最小评估间隔取同类 Raw 日更 sensor 的 **300 秒**，实际提交时间受 daemon 调度影响。 |
| 试运行与正式启用 | 上下游分区接续和历史交付经确认后做有界日更样本。对同一数据日的 08:35 与较晚已稳定样本比较全市场代码、行数与八列覆盖，另验周五数据在周六的接续，包含北京时间日界。08:35 是试运行起点。正式启用前记录实测后的放行时间、迟到补跑安排及运营启用决定。 |

例子为周五数据在周六 08:34 仍未达到该日试运行门槛，08:35 起若分区已注册且证据齐备条件允许即可提交周五；周末无新增休市分区。下一开市日按同一自然日规则计算。历史上界采用该批次的已验收日期，首批是 2026-11-30。续批交付、日常窗口之外的过渡缺口和自动化重启由运营核对同一接续点。

update sensor 先用轻量日历查询取最近预期日期，到点后才读取交付状态。北京时间早于 08:35 时取截至前天的开市日，08:35 起取截至昨天的开市日。动态分区集合一次取值。事件读取沿用现行历史作业的批量接口：

1. 用 `get_latest_storage_id_by_partition(..., partitions=set(days))` 获取每个分区的最新物化 ID，再用 `fetch_materializations` 精确读取这些 ID。两次调用各返回至多 10 条目标记录。同一日多次重放不会挤掉隔日记录。日期或 ID 集合为空时直接跳过对应事件查询。
2. 用 `get_asset_check_partition_info(..., partition_keys=days)` 一次查询两项检查，每项在每个日期最多一条。通过状态须明确指向该日最新物化 ID，并与生产物化的 run 一致。
3. 用 `get_run_partition_data(RunsFilter(job_name=..., tags={PARTITION_NAME_TAG: days}))` 批量读取各日最近运行，返回至多 10 个分区状态。选中最早未就绪日期后，增加一次按同一 job、日期和活跃状态过滤的单条查询，排除同日尚在执行的尝试。以正式文件存在性和物化记录的 `stat_version` 轻量核对。摘要复查转到单日 Job 或离线核对。

热路径无 Tushare 请求及 Parquet 内容扫描。批量物化和检查查询见[融资融券交易明细历史核验](../../orchestrator/src/orchestrator/defs/jobs/margin_detail_history_backfill.py)。`get_run_partition_data` 的过滤和按分区合并已核对本项目锁定的 Dagster 1.13.26 源码，隔离回归须同时记录运行查询的实际扫描量。

| 从最早的预期日期判断 | 动作 |
| --- | --- |
| 两项检查、物化和实际文件一致 | 跳过该日，继续检查窗口内下一日。 |
| 日期尚未注册、日历缺失或上一状态缺证 | 记录阻塞日期与原因，等待分区登记或运营核实。 |
| 日期已有 Raw Job 正在排队/运行 | 等待该次运行，避免同日重复提交。 |
| 日期首次到期、已注册且无交付或尝试 | 使用 `build_asset_update_run_key(subject="raw_tushare_etf_share_size", unit_id=day)` 以及 `build_run_request` 提交该分区，单 tick 至多 1 个。 |
| 源为空、持续限流、已知未到齐、失败或物化缺检查 | 保留最早待核日期及阶段，由运营在已记录的补跑时点重提同日。使用 `build_repair_attempt_run_key(subject="raw_tushare_etf_share_size", repair_scope_id=day, attempt=获批尝试序号)`。尝试序号从 1 开始按该日递增。正式文件已发布时优先走 §4 的证据恢复。 |

取消和失败沿用 Dagster 终态。日更开市日空回包留待核对，不生成空 Parquet。源站已确认的合法 NULL 正常交付。日更完整性以分页终点、同日字段证据及试运行对账为准，每日 ETF 只数自然变化。cursor 走现有构建器，仅保存评估时间、目标日期、选中/阻塞数、小样本、原因及下一动作。参照[日历注册](../../orchestrator/src/orchestrator/defs/sensors/cn_a_trade_day_sensor.py)、[同类日更间隔](../../orchestrator/src/orchestrator/defs/margin_detail_contract.py)、[运行请求](../../orchestrator/src/orchestrator/defs/run_contracts/requests.py)、[run key](../../orchestrator/src/orchestrator/defs/run_contracts/run_keys.py)、[性能治理](./dagster-data-pipeline-performance-governance.md)和 [Dagster Sensors](https://docs.dagster.io/guides/automate/sensors)。

## 7. 源契约、执行预算及实测依据

| 项目 | 预算和计算依据 |
| --- | --- |
| 历史首轮 | 1,674 个 SSE 开市日，2020 至 2025 年分别为 243、243、242、242、242、243 日，2026 年截至 11-30 为 219 日。每年独立切窗，原始窗口为 `6 × 49 + 44 = 338`。最多 1,674 份正式日文件，实际以源有值日期为准。 |
| 逻辑页 | 在无可信源总数、短页或空页作终点时，含 `N` 行的区间预计需要 `floor(N / 5000) + 1` 页。按近期五日实测两页作情景估算，338 个原始区间是 `338 × 2 = 676` 页。正式批次用有界样本校准估算，较短窗口对账、缺日复核和续跑的页数分别记账。 |
| 实际发送 | 公共下载器默认对可重试错误同页重试最多 3 次，一页最多 4 次发送。会话按实际页数和重试数记账，续跑只重取未完成窗口，异常退出无法回溯的发送次数单列为未知。日更验收也记录实际页数和发送数。 |
| 日更热路径 | 一次日历查询，最多 10 日、1 个资产和 2 项检查，一次读取分区集合，最多 2 次物化、1 次批量检查和 2 次运行查询调用，10 次目标文件存在/身份核验，最多 1 个运行请求，零源请求、零 Parquet 内容扫描。批量检查调用由 Dagster 内部按 check 分别查库，实现回归记录实际 SQL 次数和行数。 |
| 候选、发布、恢复、终验 | 每次持有一个下载窗口，沿用公共 `unit_memory_limit_bytes`、`max_response_bytes` 和超时设置。每个有值日期写一份候选，每次 job 最多提升一份正式文件。候选读回对源、提升后文件摘要和 blocking checks 分别记录扫描量和最慢阶段。终验遍历冻结的 1,674 日期证据，抽样复核正式文件；历史发布、已封存日恢复及终验使用本地事实，源请求均为零。Parquet 字节、峰值内存、临时空间、扫描次数、耗时和恢复开销在隔离试运行记录后转成正式批预算。 |

方案已核实 2026-11-23 至 27 的五日区间，收到 5,000 + 3,715 = 8,715 行，响应体共 865,198 字节；八列多重集与独立五个单日的探查结果一致。LLD 阶段另用 Tushare MCP 按区间请求八列核对历史起点与跨周末。结果用来确定验收样本，正式补录以同一次下载的源回包和读回数据对账。

| 区间 | 当日源记录（沪 / 深） | `nav` 空值 | 业务键 |
| --- | --- | --- | --- |
| 2020-01-02 至 03 | 01-02 为 473（191 / 282），01-03 为 476（193 / 283），合计 949 | 1、1 | 两日分别 473、476 个 |
| 2026-11-27 至 30 | 11-27 为 1,744（962 / 782），11-30 为 1,743（962 / 781），合计 3,487，中间周末无记录 | 29、70 | 两日分别 1,744、1,743 个 |

以上是接口回包样本，正式运行账号额度、文件容量和运行耗时以隔离与有界正式试运行记录为准。参考[公共下载配置](../../orchestrator/src/orchestrator/tushare_download/configuration.py)和[接入模板 §7A](../templates/dagster-dataset-onboarding-template.html#source-contract-budget)。

## 8. 开发与验收矩阵

第 1 阶段按 §1、§2、§4 和 §5 实现并隔离验证。验证覆盖数据集登记、动态分区解析、公共下载器单日与区间请求、完整回包和异常拦截、目标冲突、同日互斥、按日提升、原作业事件缺失时重放，以及两项检查分别绑定正确的物化及分区。日更单次运行读取一个 SSE 开市日和源端当日全部记录，一份候选、一次正式提升及一次两项检查；日更源样本日为 1,743 行、一个短页，最多三次同页重试。实际无限定 ETF 数，容量和超时沿用公共下载器实测与配置。历史发布隔离用例只读已封存候选，源请求数为零。源响应、候选读回、提升后读回和检查的开销独立记录。测试文件落在临时目录，无正式 Lake、网络、服务、配额或自动触发变更。历史准备与小样本、正式历史回补、日更自动化和验收由第 2 至第 4 阶段分别完成。

| 顺序 | 验收证据 |
| --- | --- |
| 1．公共下载器与定义 | 通过现有下载器验证同窗各页日期参数一致、满页继续、短页或空尾页正常结束、合法窗口出现三页以上仍可完成、同页重试和公共协议错误上报。整窗异常时无日候选发布。隔离验收 Catalog、源字段、绑定、动态分区、Job 选择、blocking checks 和默认 sensor 状态。 |
| 2．历史准备和恢复 | 校验每窗 2 至 5 个连续开市日、日历尾窗 1 日重分为 4+2、跨周末请求保持正确起止日期。首批历史分区缺批次标识时在源发送前拒绝，历史补缺与更正使用多日区间。覆盖日期越界、缺列、合法 NULL、数值溢出、跨页重复键、整窗校验前写入为零、重叠范围查到漏行、窗口取消、只重取未完成窗口和已通过日期幂等。 |
| 3．候选、发布与检查 | 用已验证源结构构造字面金样本，精确核对八列、多重集、NULL、DECIMAL 和实际物理 schema。覆盖发布前后中断、事件缺失但文件正确、目标冲突、同日竞争、同内容重跑。反例覆盖只篡改一个数值但行数相同、物化证据来自别的日、缺短/空收尾、文件被替换和检查不完整。历史发布和恢复的 transport 发送数为零。 |
| 4．日更与热路径 | 验证北京时间 08:34/08:35、星期六接星期五、早晨/节假日、日历/分区缺失、首次运行和已通过/运行中/失败、迟到重试区分 run key、10 日边界及每 tick 一次请求。制造同一日期存在多个 run/物化的分区窗口，证明最新证据按日期和物化归属读取，记录批量查询真实调用次数。 |
| 5．获批有界样本 | 走正式共享 downloader 与 Raw Job 的最小链路。取 2020-01-02 至 03、2026-11-27 至 30 的八列区间样本并逐日读回；另将同一近期 5 日分别用原窗、2 日和 3 日窗取源，双向 `EXCEPT ALL` 对账。容量记录分开标明源回包、staging、正式 Parquet、DuckDB 和回读。 |
| 6．历史执行与日更启用 | 按批准日期范围回补，逐日对账冻结清单、物化、实际文件和两项 check，记录实际请求量。标明确认无数据与待核日期。用获批采集时点验证日更源覆盖、迟到后补跑、周末与接续点，冻结实测时刻和补跑安排后启用 sensors。 |

接入使用现有公共下载器的调用、分页、重试和取消接口。共享源契约及绑定只新增 ETF 份额规模条目。正式样本、历史批次、日更自动化启用分别按原方案审核批准。

## 9. 方案一致性复核

复核以 Raw 接入方案、当前 DG 代码和有界源样本为准。文档校验覆盖两份文档的本地链接及模板锚点，并对照八字段、物理类型、首尾日期、Job 和 check 名称、分区及发送预算。

| 对照项 | 结论 |
| --- | --- |
| 数据边界 | 和方案一致。完整保存 Tushare ETF 份额规模八列，范围由全市场回包决定。文件目标和发布均限于 DG Raw。 |
| 历史口径 | 和方案一致。历史只发 2 至 5 开市日的区间请求，按源分页契约读完。校验通过才生成候选，异常按整窗保留证据并核查。历史发布和空缺事件恢复不重新请求源。 |
| 独立 Job 和日更 | 和方案一致。单日更新、历史候选发布走同一正式作业，日更从已验收历史上界接续，日常窗批量判断，单 tick 最多提交 1 个。现行 DG 有按分区精确找最新物化及其检查的接口。 |
| 验收 | 两项 blocking check 分别确定物理契约和本次源覆盖。正式验收还需实际文件、来源证据、物化和两项检查一致。本文完成设计与有界源只读核对，候选写入、正式作业和日更时间仍需按 §8 试运行验证。 |
| 评审事项 | 分页调整已落实为按开市日控制区间、复用公共下载、整窗校验后发布。暂无新增拍板事项。日更正式放行时间、迟到补跑安排及执行预算按试运行取证后确定。 |

<a id="phase-1-audit"></a>

### 9.1 第 1 阶段独立审计

| 约束 | 代码与验收证据 |
| --- | --- |
| 范围与入口 | 通过项目 `definitions.py` 加载实际定义。Raw Job 只选 ETF 份额规模资产和同分区的两项 blocking check，日历只读。代码注册一个资产、一个作业和一个动态分区集合，ETF 份额规模 sensor 属于后续阶段。 |
| 公共取源 | 用原有下载器、HTTP 回包解析、分页及同页重试。请求参数测试证明日更只传日期和分页参数，历史范围模式的日期每页一致，合法第四页能取回，错误区间在发送前拒绝。协议错误保留失败 offset，跨页重复键在整窗检查中拦住。 |
| Raw 物理结果 | 以独立构造的 1,743 行缩放样本验证标准 Definitions 中的作业，替换源传输，实际运行公共 JSON 解析、DuckDB、Parquet 与隔离 Dagster。八列逐行精确读回，70 条 `nav` 空值保留，两项检查指向同一物化与交易日。负例确认字段、日期、键、精度、仅改一列值、列式输入转换偏差均能拦住。 |
| 发布与恢复 | 同日文件锁在取数前排除竞争。候选和目标都用八列摘要、文件指纹和物理 schema 对账。隔离用例覆盖相同目标复用、冲突保留原文件、提升前后中断重跑、封存历史候选发布与恢复零源请求。 |
| 规模和边界 | 合成样本一次源发送，JSON 146,906 字节，目标 Parquet 21,243 字节，解析约 0.029 秒，隔离作业约 0.256 秒。这是含真实解析及本地读写的单次样本，网络、正式排队和正式磁盘耗时在第 2 阶段另测。 |

验收共通过 129 项测试，其中 ETF 份额规模 21 项、公共下载器 85 项、指数每日指标 Raw 18 项、Catalog 与字段治理 5 项。Ruff 和文档完整性检查通过。真实源字段和分页依据来自方案 §2 的既有实测，本轮未访问正式源账号、正式 DG 或 Prod。第 2 阶段验收需完成历史候选生成和有界真源对账，正式回补与日更按后续阶段批准。
