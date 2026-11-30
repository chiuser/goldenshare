# DG 指数每日指标 Raw 详细设计 v1

更新日期 2026-11-30。配套 [接入方案](dagster-index-daily-basic-raw-onboarding-plan-v1.md)。已确认 15 个历史代码、对应发布日和按年取数方式。文中代码为拟新增或拟登记项。

## 1. 执行对象和代码落点

唯一正式 Raw 写入作业处理一个交易日。手动日更由它直接下载。历史入口按指数、自然年下载到 staging，按交易日合成候选，再由同一作业发布。下表路径相对于 [orchestrator 工程](../../orchestrator/README.md)。

| 位置 | 计划改动 |
| --- | --- |
| `src/orchestrator/tushare_download/contracts/index_daily_basic.py` | 声明 `index_daily_basic@1`，同时登记 `BY_POINT` 和 `BY_OBJECT_RANGE`。源接口名 `index_dailybasic`。在 `contracts/__init__.py` 和 `dataset_transport_mapping.py` 分别登记此契约和 `http_pro` 绑定。 |
| `src/orchestrator/seeds/market/index_daily_basic_history_indices.csv`、`pyproject.toml` | 登记此数据集专用的 15 个代码和已核实的发布日，随构建包发布。导入校验代码唯一、日期合法。 |
| `src/orchestrator/defs/index_daily_basic_contract.py` | 定义本数据集身份、键名、历史下限和日期解析。引用源契约的完整字段顺序，提供写入类型映射。 |
| `src/orchestrator/defs/partitions.py`、`paths.py` | 新增 `cn_a_index_daily_basic_trade_days`。新增 `raw_index_daily_basic_path()`、`raw_index_daily_basic_staging_path()`。分区键 `YYYY-MM-DD`，运行前用既有 SSE 交易日历核验。 |
| `src/orchestrator/defs/io/index_daily_basic_raw.py`、`assets/index_daily_basic.py` | 独立的 `download_index_daily_basic_day()`、`audit_index_daily_basic_file()` 和 `publish_index_daily_basic_day()`。资产 `raw_tushare_index_daily_basic` 组织单日下载、校验和发布。 |
| `src/orchestrator/defs/bootstrap/index_daily_basic_history.py` | 新增手动历史入口 `prepare_index_daily_basic_history()`，为指定自然年、获批截止日和待补交易日生成各代码请求。保存完整区间的证据和行数据，待本年度需用的代码区间取齐后组装日候选，发布仍交给单日作业。 |
| `src/orchestrator/defs/checks/index_daily_basic_checks.py`、`jobs/index_daily_basic_update.py` | 定义下文两项 blocking check，绑定同一动态分区。 `raw_tushare_index_daily_basic_update_job` 只选本 Raw 资产及两项检查。 |
| `src/orchestrator/defs/catalog/lake_assets.py`、`catalog/name_mapping.py`、`run_contracts/asset_column_schemas.py` | 注册分区模型 `trade_date_partition_raw_index_daily_basic` 和资产条目，中文名「指数每日指标」。登记 Raw、行情分组、Tushare、源契约、物理字段、路径和两项检查。写入策略为 `PARTITION_FILE_ATOMIC_REPLACE`，事件策略为 `DAGSTER_RUN_ONLY`。 |
| `tests/test_index_daily_basic_raw.py` | 覆盖实际资产作业、独立分区、检查、临时文件和请求边界。另补下载器注册与 Catalog 静态断言。 |

作业只读 `silver_trade_calendar`。它是日历依赖，作业 selection 只有本 Raw 资产及两项检查。复用现有 `TushareDownloader` 与 `DuckDBResource`。CodeGraph 和源码核对覆盖下载器、候选 writer 和同类单日作业，公共注册只增加此数据集的条目。 [下载器 API](../../orchestrator/src/orchestrator/tushare_download/download_api.py#L16) · [候选 writer](../../orchestrator/src/orchestrator/defs/tushare_api_io.py#L632) · [单日作业范例](../../orchestrator/src/orchestrator/defs/jobs/margin_update.py#L8)

## 2. 下载合同和物理字段

日常运行 `DownloadTask("index_daily_basic", BY_POINT, points=(partition_key,))`，源参数为 `trade_date=YYYYMMDD`。历史运行 `DownloadTask("index_daily_basic", BY_OBJECT_RANGE, object_ranges=...)`，现有 `UnitPlanner` 为每个代码和年份生成一个下载 unit，源参数为 `ts_code`、`start_date/end_date=YYYYMMDD`。可在一个 session 内依次取完当年的多个代码。两种方式都显式请求 12 列，发送 `limit=3000` 并从 `offset=0` 开始。满页增加 3,000 继续，直到短页或空尾页。 [下载 unit 展开](../../orchestrator/src/orchestrator/tushare_download/unit_planner.py#L33)

### 历史代码和起点

范围来自 2026-11-26 和 27 两次单日回包的相同代码集合。发布日按 Tushare `index_basic.list_date` 查询，科创 50 另核对上交所公告和每日指标实际首日。运行时使用版本化清单，无需为每次回补再次查询基本信息。 [指数基本信息字段](../../../docs/sources/tushare/指数专题/0094_指数基本信息.md) · [科创 50 发布公告](https://www.sse.com.cn/aboutus/mediacenter/hotandd/c/c_20200619_5130648.shtml)

| Tushare 代码 | 名称 | 发布日 | 本次取数首日 |
| --- | --- | --- | --- |
| `000001.SH` | 上证综指 | 1991-07-15 | 2020-01-02 |
| `000005.SH` | 上证商业指数 | 1993-05-03 | 2020-01-02 |
| `000006.SH` | 上证地产指数 | 1993-05-03 | 2020-01-02 |
| `000016.SH` | 上证 50 | 2004-01-02 | 2020-01-02 |
| `000300.SH` | 沪深 300 上海代码 | 2005-04-08 | 2020-01-02 |
| `000688.SH` | 科创 50 | 2020-07-23 | 2020-07-23 |
| `000852.SH` | 中证 1000 | 2014-10-17 | 2020-01-02 |
| `000905.SH` | 中证 500 上海代码 | 2007-01-15 | 2020-01-02 |
| `399001.SZ` | 深证成指 | 1995-01-23 | 2020-01-02 |
| `399005.SZ` | 中小 100 | 2006-01-24 | 2020-01-02 |
| `399006.SZ` | 创业板指 | 2010-06-01 | 2020-01-02 |
| `399016.SZ` | 深证创新 | 2016-12-01 | 2020-01-02 |
| `399300.SZ` | 沪深 300 深圳代码 | 2005-04-08 | 2020-01-02 |
| `399673.SZ` | 创业板 50 | 2014-06-18 | 2020-01-02 |
| `399905.SZ` | 中证 500 深圳代码 | 2007-01-15 | 2020-01-02 |

用 DG SSE 日历限定待补开市日。年度请求起点取年初、2020-01-02、代码发布日三者中最晚一天，结尾取年末、获批截止日二者中较早一天。区间内没有该指数的待补日时跳过该请求。同一指数的沪、深代码分别处理。年初和年末可能休市，日期上界和下界以闭区间传源，分区按实际开市日生成。

用项目下载器以 `limit=3000` 对 2020 年验证全部 15 个代码，15 个区间各发一页。上证综指等 14 个代码各返回 243 个唯一日期，核对 DG SSE 日历的开市日集合相同。科创 50 从 2020-07-23 开始，返回 110 个唯一开市日，合计 `14×243+110=3,512` 条。年度结果与单日接口的 2020-07-22 和 2020-07-23 共 29 条记录按键及 12 列逐值一致。此样本的下载耗时 3.32 秒，包含源请求及下载器返回完整区间，不含文件处理或正式发布。

### 物理字段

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

1. 单日作业直取要求 session 成功且仅有一个完成 unit，所有行日期等于分区。历史要求每个代码年度 unit 的 `all_scopes_complete=true`，核对源请求和实际代码、日期处于该代码实际区间且属于开市日。逐页字段集合须符合合同，重复页或重复键均报错。
2. 记录每一页的 offset、行数和结束原因。失败沿用下载器的同页重试，接收成功后才前移 offset。开市日合计零行留待核查，既有分区结果被保留。
3. 已测 2026-11-27 用 5 行页长返回 `5/5/5/0`，15 行与独立整页数据逐列一致。用拟上线的 3,000 行实际页长测 2020-01-02 和 2026-11-27，各发一页取得 14、15 行，下载耗时约 0.143、0.103 秒，两天数值均可无损写入规定类型。
4. 历史先对照日历和每个指数的起点生成预期键，再和按日期合并的源键做差集。科创 50 发布前不产生该代码的预期键。异常缺口进入待核，可按批准范围用单日请求复核。年度回包漏行时停在对应日，单日同样无记录时留源端确认的缺口证据。既有日分区不因本次补录而被删行。日常保存当日实际返回的代码，使用源行数和代码清单进行核对。

## 3. 发布、检查和失败恢复

正式文件为 `/Volumes/datasource/data_lake/raw/tushare/index_daily_basic/trade_date=<YYYY-MM-DD>/part-000.parquet`。候选和 checkpoint 放在 `/Volumes/datasource/data_lake_staging/index_daily_basic/run_id=<run_id>/trade_date=<YYYY-MM-DD>/`。隔离验收采用同结构的临时根和临时 instance。

1. 全页下载和写前校验完成后，用 `write_verified_tushare_raw_candidate(..., target_path=candidate_path)` 写候选并逐列读回。物理列检查用 `hive_partitioning=false`。准备 checkpoint 记录分区、目标、源行数、逻辑页、实发次数、候选 SHA-256 与提升前目标指纹或缺失状态。
2. 核验同设备、指纹和目标状态后经 `os.replace` 提升，读回正式文件指纹并记录完成。正常单日直取若在候选形成前中断，重取该日。已准备候选时，验证后接续提升。若正式文件匹配准备记录且尚缺物化或检查，使用原运行关联的 checkpoint 恢复事件和检查，免再请求 Tushare。
3. 历史 staging 使用 `history_batch_id=<history_batch_id>` 代替 `run_id`。批次号绑定年份、已冻结日期、代码与发布日版本、源契约及目标原状态。按代码记录完整页账、区间结果及指纹，逐日候选引用对应区间记录，区间请求数按唯一下载记录统计。单日作业核验候选、版本、分区、页账和目标原状态再发布，源请求为零。
4. 续跑按批次号核对现存区间、合格逐日候选、正式文件和事件。分页中断重取未完整的代码年度区间，已完整区间保留。日候选中断时复用合格区间组装，已发布日核对后跳过。同一分区的手动更新与历史回补按现有队列分开提交。

| Blocking check | 作用 |
| --- | --- |
| `raw_tushare_index_daily_basic_source_contract_check` | 检查正式文件 12 个物理列的名称、顺序、类型及键列非空。 |
| `raw_tushare_index_daily_basic_partition_coverage_check` | 日期与分区一致，一日每代码一行且文件非空。行数、指纹与对应物化的完整下载证据一致。 |

候选和正式检查共用判定逻辑。Catalog 登记稳定 schema，物化和检查 metadata 记录观察列、分区日期、代码数量、行数、页数、文件路径及指纹。日志说明下载、校验、提升、恢复或检查的阶段及失败原因，区分逻辑页和实际发送计数。

## 4. 历史和验收预算

正式 SSE 银层交易日历中，2020-01-02 至 2026-11-27 有 **1,673 个不同开市日**。按 7 个自然年、每年 15 个代码测算，完整范围有 **105 个代码年度区间**。正式批次用获批截止日冻结一个自然年的待补日期，扣除已验收日，仅规划仍需要的代码区间。下载使用单个 session 依次处理年度代码区间，发完并读回一项就保存区间证据。正式队列仍按一个日分区一个原生运行发布。

| 项目 | 预算与依据 |
| --- | --- |
| 正常源请求 | 每代码年度区间每开市日最多 1 个合法键，合法区间最多 366 行，少于 3,000。正常约 105 次源请求，原逐日方案约 1,673 次。代码或重复键异常时停止该区间，分页按真实回包记账。 |
| 重试和续跑 | 下载器每逻辑页首发加最多 3 次同页瞬时重试。以正常一页计算，完整范围首轮最多发送 420 次。正式批次按实际范围批准。未完成代码年度重取、异常缺口对照和终验分别计量，已通过区间和候选直接接续。 |
| 文件、资源和事件 | 一次处理一个年份。下载器只持有当前代码年度单元，年度合并最多处理 `15×366=5,490` 个合法键，逐日候选走 DuckDB 校验和写入。按参考范围有 1,673 份文件、1,673 条物化和 3,346 条检查通过记录。单独计下载、组装、发布排队、恢复、抽验的耗时和空间，供正式首批实测。 |
| 收尾 | 按批核对日历、待补计划、物化、两个通过检查和正式目录集合。每批抽读首尾日及异常日期。最终按日期集合和已验收批次对账，不为收尾重新下载历史。 |

实际使用量超出获批样本或批次预算时暂停核对。通常手动提交单日 job。自动触发需单独确认源发布时刻和重试窗口，当前设计无自动提交入口。

## 5. 分阶段验收对账

| 要求 | 阶段 1 隔离用例 | 阶段 2–3 正式证据 |
| --- | --- | --- |
| 从 2020 开始按开市日取 | 2020-01-02 可运行。前一日、休市、未覆盖日拒绝且源读取零次 | 2020-01-02 有 14 行，2020-12-31 有 15 行且包含科创 50，2026-11-27 有 15 行 |
| 翻页取齐 | 满页续取、空页结束和短页结束，重复、缺列及途中失败时保留旧目标 | 记录样本每页 offset、行数、键与 12 列读回。批量按应有日历对账 |
| 源值保留 | 双行情代码、合法空值、负数均保存。错日、重复键、超精度拒绝 | 对照正式样本源数据和 Raw 文件逐列值 |
| 历史速度与取全 | 按代码和自然年生成请求，测试跨年剪裁、科创 50 生效前后、沪深代码同日存储、满页续取和本年缺代码或日期。完成的区间和候选原样接续 | 对照 2020 年度取数实测和两个边界日的单日回包。正式首批核对该年有效日期，发布候选时源请求为零 |
| 独立发布与恢复 | 作业仅选本资产及两检查。验候选批次不匹配、提升前中断、提升后缺事件和目标冲突 | 物化、检查、文件绑定同一个分区。核对恢复是否复用候选或目标 |

阶段 1 在现有虚拟环境使用临时 DG 与 Lake 跑数据集测试、下载器注册、Catalog／运行合同回归，并做既有 Ruff 和隔离定义检查。阶段 2 经批准运行三个单日样本，预计 3 个逻辑页，现有重试上限下最多 12 次发送，恢复重取另计。阶段 3 先处理 2020 年未通过的交易日，经完整对账后按年推进。正式写入前核对 Dagster 版本、队列配置和正式执行授权。 [DG 接入 7A](../templates/dagster-dataset-onboarding-template.html#source-contract-budget) · [历史回补规范](../templates/dagster-dataset-onboarding-template.html#backfill)
