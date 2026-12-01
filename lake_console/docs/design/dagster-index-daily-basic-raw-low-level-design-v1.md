# DG 指数每日指标 Raw 详细设计 v1

更新日期 2026-12-01。配套 [接入方案](dagster-index-daily-basic-raw-onboarding-plan-v1.md)。2020 和 2021 两年已通过正式对账。单个年度 Dagster 作业已完成开发和全年规模隔离验收，2022 年正式补录待执行。已完成批次的操作和记录保留供追溯。

## 1. 执行对象和代码落点

日常更新继续使用现行单日作业。年度历史补录新增独立作业，一次运行完成一个自然年的取数、候选、发布和终验。日常与历史共用本资产、两项检查口径及每日 Raw 文件合同。下表路径相对于 [orchestrator 工程](../../orchestrator/README.md)。

| 位置 | 计划改动 |
| --- | --- |
| `src/orchestrator/tushare_download/contracts/index_daily_basic.py` | `contract_name="index_daily_basic"`、`version="1"`、`source_api_name="index_dailybasic"`。登记 `BY_POINT` 和 `BY_OBJECT_RANGE`，时间规则按日转换。源参数按模式使用，注册到 `contracts/__init__.py` 和 `dataset_transport_mapping.py` 的 `http_pro` 绑定。 |
| `src/orchestrator/seeds/market/index_daily_basic_history_indices.csv`、`pyproject.toml` | 用 `ts_code,list_date` 随构建包发布此数据集专用的 15 个历史代码。校验代码唯一、日期合法。计划记录清单内容摘要，运行时按该版本复用。 |
| `src/orchestrator/defs/index_daily_basic_contract.py` | 定义本数据集身份、键名、历史下限和日期解析。引用源契约的字段顺序和稳定 Parquet 字段定义，生成写入类型映射。 |
| `src/orchestrator/defs/partitions.py`、`paths.py` | 复用 `cn_a_index_daily_basic_trade_days` 和现有日文件路径。年度 staging 由 `index_daily_basic_history_staging_path()` 管理，日候选沿用 `raw_index_daily_basic_staging_path()`。 |
| `src/orchestrator/defs/io/index_daily_basic_raw.py`、`assets/index_daily_basic.py` | 单日资产继续调用 `download_index_daily_basic_day()`。从 `publish_index_daily_basic_day()` 提取两条入口共用的单文件核验和原子提升逻辑。年度调用传已读年度清单、当日候选和已有连接。与年度作业同批移除单日配置的旧 `history_batch_id` 分支，保留 `max_source_requests` 的单日语义。 |
| `src/orchestrator/defs/bootstrap/index_daily_basic_history.py` | 现有 CLI 保留只读预演。改造 `plan_index_daily_basic_history()` 和 `prepare_index_daily_basic_history()` 以复用年度作业传入的 DuckDB 连接及已读清单。年度作业调用准备逻辑，复用现有 15 个区间的下载、页账、缺口处理及日候选。与年度作业同批退场旧 CLI 的 `--prepare` 写入口。 |
| `src/orchestrator/defs/jobs/index_daily_basic_history_backfill.py`、`index_daily_basic_contract.py` | 新增 `raw_tushare_index_daily_basic_history_backfill_job` 及 `index_daily_basic_history_backfill_op()`。一个 `in_process_executor` 原生作业串起当前批次的计划、准备、批量登记、逐日发布、事件和终验。注册独立作业名，继续使用原资产键和分区定义。 |
| `src/orchestrator/defs/checks/index_daily_basic_checks.py`、`jobs/index_daily_basic_update.py` | 保留两个检查键及单日作业的 asset selection。将 `index_daily_basic_raw_checks()` 中的文件事实和物化证据比对提为共用判定，单日和年度使用同一返回口径。 |
| `src/orchestrator/defs/catalog/lake_assets.py`、`catalog/name_mapping.py`、`run_contracts/asset_column_schemas.py` | 注册分区模型 `trade_date_partition_raw_index_daily_basic` 和资产条目，中文名「指数每日指标」。登记 Raw、行情分组、Tushare、源契约、物理字段、路径和两项检查。写入策略为 `PARTITION_FILE_ATOMIC_REPLACE`，事件策略为 `DAGSTER_RUN_ONLY`。 |
| `tests/test_index_daily_basic_raw.py`、`tests/test_asset_governance_contracts.py` | 验证实际年度作业、分区事件、全年规模和续跑。保留单日作业和两个检查的回归，覆盖退场后的入口和 Catalog 一致性。 |

使用 CodeGraph 的 `codegraph_explore` 和源码核对历史入口、发布函数、两项检查和同进程原生作业示例。日作业选择本 Raw 资产和两项检查，按单个交易日从源更新。年度作业使用同进程执行、按分区发事件并绑定物化的方式。取数使用本数据集自己的 `BY_OBJECT_RANGE` 契约与 `TushareDownloader`，共用 `silver_trade_calendar`、`DuckDBResource`、候选写入及文件校验。 [单日作业](../../orchestrator/src/orchestrator/defs/jobs/index_daily_basic_update.py) · [年度历史准备](../../orchestrator/src/orchestrator/defs/bootstrap/index_daily_basic_history.py) · [年度作业](../../orchestrator/src/orchestrator/defs/jobs/index_daily_basic_history_backfill.py)

## 2. 下载合同和物理字段

日常运行 `DownloadTask("index_daily_basic", BY_POINT, points=(partition_key,))`，源参数为 `trade_date=YYYYMMDD`。历史运行 `DownloadTask("index_daily_basic", BY_OBJECT_RANGE, object_ranges=...)`，现有 `UnitPlanner` 为每个代码和年份生成一个下载 unit，源参数为 `ts_code`、`start_date/end_date=YYYYMMDD`。可在一个 session 内依次取完当年的多个代码。两种方式都显式请求 12 列，发送 `limit=3000` 并从 `offset=0` 开始。满页增加 3,000 继续，直到短页或空尾页。 [下载 unit 展开](../../orchestrator/src/orchestrator/tushare_download/unit_planner.py#L33)

| 方式 | 第一次源请求示例，另带下表 12 列 `fields` |
| --- | --- |
| 单日更新 | `trade_date=20200723, limit=3000, offset=0` |
| 2020 年上证综指 | `ts_code=000001.SH, start_date=20200102, end_date=20201231, limit=3000, offset=0` |
| 2020 年科创 50 | `ts_code=000688.SH, start_date=20200723, end_date=20201231, limit=3000, offset=0` |
| 2026 年上证综指补到 11 月 27 日 | `ts_code=000001.SH, start_date=20260101, end_date=20261127, limit=3000, offset=0` |

下载器的 `RequestBuilder` 按模式生成参数。按日模式只有 `trade_date`，年度模式只有单个 `ts_code` 和闭区间。业务层校验代码清单、发布日和年度边界，不改变公共下载器。 [源参数构造](../../orchestrator/src/orchestrator/tushare_download/request_builder.py#L65)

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

正式文件为 `/Volumes/datasource/data_lake/raw/tushare/index_daily_basic/trade_date=<YYYY-MM-DD>/part-000.parquet`。单日候选和 checkpoint 放在 `/Volumes/datasource/data_lake_staging/index_daily_basic/run_id=<run_id>/trade_date=<YYYY-MM-DD>/`。年度使用 `/Volumes/datasource/data_lake_staging/index_daily_basic/history_batch_id=<history_batch_id>/` 保存冻结清单、区间和每日候选及 checkpoint。隔离验收采用同结构的临时根和临时 instance。

<a id="index-daily-basic-year-history"></a>

### 年度历史补录执行

**一个自然年、一次提交、一个 Dagster 运行。** `raw_tushare_index_daily_basic_history_backfill_job` 使用 `in_process_executor`。同一 op 持有一个通过 `DuckDBResource` 获取的连接，依次完成下列步骤。一个日分区仍对应一份 Raw 文件及该日的物化和两项检查。

1. **冻结清单。** 只读 CLI `orchestrator.defs.bootstrap.index_daily_basic_history` 接收 `--lake-root`、`--year`、`--through`、`--partition-file`。日期文件每行一个 ISO 日期，清单只覆盖同一年及获批截止日以内的 SSE 开市日。批量比对正式文件、最新物化及两项检查，输出待补、已通过、冲突、各代码有效区间和预期键，计算 `history_batch_id`。预演写出的清单和日志放在 `/private/tmp`。正式运行首次按原输入重验清单，指纹、日期、源契约或范围不符时停止。续跑打开原批次的冻结清单。
2. **按代码取数。** 复用现有 `_download_year()`，每个待补代码传一次年度区间请求，正常 15 个代码共 15 次。满页按原分页合同取齐，重试计入获批发送上限。完整校验后逐代码留存 `units/<ts_code>/source.parquet` 和 checkpoint，记录区间、页 offset、行数、结束原因、实际发送次数、日期覆盖和文件指纹。通过核验的区间直接复用。已验收日期仍可落在源区间内，正式写入仅选冻结的待补日期。
3. **准备每日候选。** 一条 DuckDB 查询合并年度区间，按 `(ts_code, trade_date)` 对照预期集合，按交易日生成 12 列候选。使用现有候选写入和逐值校验，保持源端空值和精度。候选缺行时记录日期及代码。候选集合、预期行数、来源和指纹核对齐全后进入发布。单日缺口复核使用另获批准的 `gap_days`，只补该日缺少的键，计入当次发送预算。源端也无该键时保留待核证据。
4. **登记、发布和检查。** 对冻结清单中尚未登记的待补日一次批量登记。逐日验证候选和原目标状态，原子提升文件，并在同进程内检查正式文件的字段、键、覆盖和指纹。立即记录该日 `AssetMaterialization`，按自然月批量取回这些物化的 ID，将两项 `AssetCheckEvaluation` 绑定到该日物化。检查结果复用同一进程已得到的文件事实。月度分组只用于取物化 ID 和关联检查，全年仍是同一个运行。物化和检查都由年度作业的原生运行产生。
5. **年度终验。** 复用冻结日期、页账和逐日交付证据，批量对照动态分区、正式目录、最新物化及已绑定的两项检查。按代码与日期核对全年记录数，抽读新增首尾和异常日期。证据齐全后运行才能成功。发布和终验阶段的源请求为零。

正式调用仍从 `/Users/congming/github/goldenshare/lake_console/orchestrator` 操作，现有 `DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home` 及 Dagster GraphQL 地址沿用阶段 2。采用 `launchPipelineExecution`，代码位置 `orchestrator`、仓库 `__repository__`、作业 `raw_tushare_index_daily_basic_history_backfill_job`，运行标签 `goldenshare/operation` 为年度批次号。提交前核对正式版本、空闲队列、候选和目标设备、日期清单及运行冲突。年度运行配置如下，`requested_dates` 使用预演的完整输入日期序列，正式执行前填入当批真实值。

```yaml
ops:
  index_daily_basic_history_backfill_op:
    config:
      year: 2022
      through: "2022-12-31"
      requested_dates: [<本批预演的 ISO 日期列表>]
      history_batch_id: "<本批预演的批次号>"
      max_source_requests: 60
```

作业每个代码区间和交易日输出进度，记录当前阶段、代码或日期、发送次数、区间数、候选数、已发布与已验收日期、耗时。出现失败时记录所在阶段及最后一个完成单元。正式调用用全年批次号确认原运行，提交超时先读回原运行。单日作业负责日常按交易日请求。隔离验收确认新入口及续跑通过后，同批交付年度作业和旧历史写入口退场。已验收的 2020、2021 年以现有文件和事件为准。

### 文件发布与接续

1. 两条入口共用 `write_verified_tushare_raw_candidate(..., target_path=candidate_path)` 和物理校验，读取物理字段时用 `hive_partitioning=false`。逐日 checkpoint 记录分区、目标原状态、源行数和代码、候选 SHA-256。历史记录引用已完成的代码年度区间及缺口补充证据，源发送次数按区间和续跑实际发生的请求计数。多个日候选引用同一年度区间时只计一次。
2. 逐文件核验同设备、候选指纹和原目标状态后使用 `os.replace()`。年度提升后把正式文件的一次指纹核对与字段、键及覆盖检查合并到同一阶段，物化与检查沿用这些结果。目标与冻结状态或本批交付指纹冲突时停止并保留文件。现行队列并发为 1，单日与年度写入共用该队列，以 `trade_date` 为文件冲突维度。
3. 续跑使用原批次号。未完成的源区间按批准的剩余额度续取，完整区间复用。候选组装中断后复用完整区间和日候选，续跑先批量核对哪些日期已通过。正式文件已提升且匹配 checkpoint、当日物化或检查仍不全时，使用已落盘文件重新核验，接续一条物化及绑定的两项检查。保留原运行记录。已经对齐文件、物化和检查的日期直接跳过。正式文件与 checkpoint 不一致时保留现场，从冲突日期核对。年度恢复期间只有明确批准的未完整区间重取或缺口复核可以产生新源请求。

| Blocking check | 作用 |
| --- | --- |
| `raw_tushare_index_daily_basic_source_contract_check` | 检查正式文件 12 个物理列的名称、顺序、类型及键列非空。 |
| `raw_tushare_index_daily_basic_partition_coverage_check` | 日期与分区一致，一日每代码一行且文件非空。实际代码、行数和指纹与同次物化的源证据一致。历史模式还检查是否覆盖冻结清单批准的该日代码。 |

候选和正式检查共用判定逻辑。Catalog 登记稳定 schema，物化和检查 metadata 记录观察列、分区日期、代码数量、行数、页数、文件路径及指纹。日志说明下载、校验、提升、恢复或检查的阶段及失败原因，区分逻辑页和实际发送计数。

## 4. 历史和验收预算

正式批次按获批截止日冻结一年，扣除已验收日，只规划所需代码区间。每年提交一次作业，作业内按真实日分区写文件和事件。2020-01-02 至 2026-11-27 的 1,673 个开市日和 105 个代码年度区间是此前的全范围估算。各年以各自预演清单和实际预算为准。

| 项目 | 预算与依据 |
| --- | --- |
| 正常源请求 | 每代码每开市日最多 1 个合法键，年度区间最多 366 行，少于 3,000。正常一年 15 个逻辑页和 15 次发送。年度作业使用一个下载 session。仅取尚缺完整记录的代码区间。 |
| 重试和续跑 | 每逻辑页首发加最多 3 次瞬时重试，正常单页场景首轮上限为 `15×4=60` 次。超出本次授权额度停止发送。中断后先汇总已有页账和实际发送记录，再按获批剩余额度核算未完成区间和异常缺口。完整区间、候选及已验收日期直接复用。已全部取齐时，发布、续跑发布和终验的新增源请求为零。 |
| 连接、文件和数据量 | 正式作业内复用一条 DuckDB 连接。首次读取本年度日历一次，冻结清单每次运行读取或构建一次。最多 15 份区间 Parquet，合并查询的合法键上界为 `15×366=5,490`。若待补 `N` 日，最多新增 `N` 份日候选及正式文件。逐文件原子提升，逐日保存 checkpoint。2021 年 3,645 行的区间和候选文件实测约 249 KB、793 KB，准备峰值约 422 MiB。新流程记录全年合并、发布时的峰值内存、临时空间、是否发生 spill 和文件大小。 |
| Dagster 事件 | 一个年度作业、一个资产、每个待补日一条物化、两项检查。正常新增 `N` 条物化和 `2N` 项通过检查。按现有 243 日规模为 243 条和 486 项。一次批量登记缺少的日期。批量查询事件的预算为启动或续跑最多 3 次查询、发布每个有待补日期的自然月最多 1 次查询、终验最多 3 次查询，正常一年合计最多 18 个逻辑查询。候选对应的正式文件逐日检查，终验通过目录和批量证据对账，抽读首尾及异常日期。 |
| 耗时与验收依据 | 2021 年实际候选准备 8.96 秒，旧发布链路耗时 48 分 13 秒，其中成功作业累计运行约 21 分 33 秒，排队约 21 分 05 秒。抽查日作业的实际写入及检查耗时约 0.23–0.28 秒，按 243 日估算约 56–68 秒。这是原业务操作的估算，年度作业整体耗时须实测。目标为**从提交唯一年度作业到终验通过不超过 5 分钟**，含实际排队、下载、候选、发布、检查及终验。 |

每个阶段分别记录实际耗时。代表性的正常源回包、空闲正式队列下仍超出 5 分钟时，按记录定位超时环节，性能验收未通过前暂停向后续年份扩展。来源异常或进程中断时按原批次恢复，并记录恢复耗时和增量开销。正式执行仍由操作者提交。

## 5. 分阶段验收对账

| 要求 | 阶段 1 隔离用例 | 阶段 2–3 正式证据 |
| --- | --- | --- |
| 从 2020 开始按开市日取 | 2020-01-02 可运行。前一日、休市、未覆盖日拒绝且源读取零次 | 2020-01-02 有 14 行，2020-12-31 有 15 行且包含科创 50，2026-11-27 有 15 行 |
| 翻页取齐 | 满页续取、空页结束和短页结束，重复、缺列及途中失败时保留旧目标 | 记录样本每页 offset、行数、键与 12 列读回。批量按应有日历对账 |
| 源值保留 | 双行情代码、合法空值、负数均保存。错日、重复键、超精度拒绝 | 对照正式样本源数据和 Raw 文件逐列值 |
| 历史速度与取全 | 一次真实的隔离 Dagster 年度运行，使用独立的 243 日 × 15 代码数据夹具，通过实际下载器、DuckDB 写入和 Dagster 事件链路。断言实发年度参数、15 次成功单页请求、发布源请求为零，243 份文件、3,645 行及 486 项通过检查。同批只提交一个作业，检查查询和连接数量符合预算 | 2022 年的批准范围预演后执行。以正式记录核对实际日期与代码覆盖、发送次数、全年同一作业、物化和检查绑定，首末日读回 12 列。记录从提交到终验的总用时，验收 5 分钟目标 |
| 取数边界和恢复 | 覆盖跨年和截止边界、科创 50 生效前后、沪深双代码、满页续取、超预算或缺行、批次不符、候选改变、目标冲突、中断后仅续未完成区间、已提升但检查未齐。恢复测试验证原文件与已通过事件保留，完成的区间和日期跳过 | 核对恢复所用批次号、实际发送次数、候选或目标复用，以及最新物化和两项检查逐日绑定 |
| 单日回归 | 原单日作业按 `trade_date` 正常更新，检查键、物理字段、分区及发送预算行为一致。验证年度运行配置不会进入单日下载分支 | 复用已验收的单日正式证据，年度改造的单日回归使用隔离测试 |

年度作业先完成开发、专项回归、隔离定义加载及全年负载验收。隔离使用临时 Dagster 与 Lake，并以正式历史回包所确认的字段与日期构造源传输夹具。隔离通过后，冻结 2022 年实际范围和正式预算，按第 3 节在一次原生作业内正式运行。2022 年的完整性和性能通过后再继续后续年份。下列阶段 2 和阶段 3 已执行的口径与记录用于追溯，2022 年起以第 3 节年度执行方式为准。 [DG 接入 7A](../templates/dagster-dataset-onboarding-template.html#source-contract-budget) · [历史回补规范](../templates/dagster-dataset-onboarding-template.html#backfill)

<a id="index-daily-basic-annual-isolated-acceptance"></a>

### 年度作业全年规模隔离验收

2026-12-01，使用临时 Dagster instance、临时 Lake 和按 2021 年已验证规模构造的 243 个开市日、15 个指数。测试替换源传输，实际执行下载器、年度作业、DuckDB 写入和持久化 Dagster 事件。验收用例由工程的 Definitions 解析年度作业。 [全年验收与恢复测试](../../orchestrator/tests/test_index_daily_basic_raw.py)

| 核对点 | 结果 |
| --- | --- |
| 年度作业与取数 | 首次仅发起 1 次年度运行，15 个年度区间请求均为首发单页，发布和终验新增源请求为零。只建立 1 条 DuckDB 连接，日历读取 1 次，缺少的 243 个动态分区一次登记。 |
| 文件和事件 | 243 份 Raw 文件、3,645 行，12 列逐值与夹具一致。243 条物化和 486 项通过检查来自同一年度运行，两项检查都绑定到对应交易日的物化。 |
| 读取和空间 | 首次运行 16 次逻辑事件读取，预检 1 次、12 个自然月各 1 次、终验 3 次。年度合并一次读取 15 份区间文件。隔离 Raw 约 0.57 MiB，区间文件约 78 KiB，含检查点的隔离 staging 约 1.73 MiB。DuckDB 禁用磁盘溢写的条件下通过，本次回归测试进程峰值约 447 MiB。 |
| 零请求续跑 | 全年重放使用 `max_source_requests=0`，新增请求、文件、物化、检查均为零。候选组装中断后复用已取齐区间。模拟文件已提升、物化缺失和已有物化但检查未齐，续跑保留原文件及已验收月份，接续尚未完成的日期，源请求为零。已有日常作业的有效物化也保留。 |
| 耗时 | 本机从调用隔离年度作业到运行结束 9.63 秒，其中计划、下载及日候选准备 4.87 秒，逐日发布及物化 1.95 秒，检查 2.61 秒，终验 0.07 秒，余下为运行初始化和收尾。零额度重放 0.28 秒。正式执行从提交到终验的计时还包含正式队列和 Tushare 网络耗时，留到获批的 2022 年批次实测。 |

独立复核直接读取隔离 SQLite 运行和事件表，将 486 项检查按物化 ID 与分区逐项关联，并将 243 个 Parquet 文件的 SHA-256 与检查点和物化记录对照。旧 CLI 的写入选项和单日作业的历史批次配置均已移除，单日更新仍可按交易日运行。指数每日指标、指数成分权重与无网络的下载器回归共 186 项通过，隔离定义加载和静态检查通过。正式 Dagster、正式 Lake 和 Tushare 均未用于本轮验收。

### 阶段 2 正式样本执行

1. 只登记并逐个执行 `2020-01-02`、`2020-12-31`、`2026-11-27`。使用 `raw_tushare_index_daily_basic_update_job` 的单日源入口，普通作业配置增加可选的 `max_source_requests`，本次显式设为 `4`。`assets/index_daily_basic.py` 将其传到 `io/index_daily_basic_raw.py` 的单日下载分支，复用已有发送预算。未指定该配置的日常作业使用原行为。历史发布由准备好的日候选供数，发送次数为零。
2. 每个样本预期一页。4 次来自首次发送及最多 3 次失败重试，三个样本总预算为 12 次。成功接受第 4 次发送的短页可以交付。预算用尽且仍需下一页或重试时停止，未取齐的日期不发布。源权限在首个获批样本内验证。比较源数据采用本次响应和候选的 12 列双向差集，提升后核对文件指纹及正式文件字段，无额外源请求。
3. 正式控制入口为工作目录 `/Users/congming/github/goldenshare/lake_console/orchestrator` 对应的 `DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`，通过 `/usr/bin/curl -fsS --max-time 30 -H 'Content-Type: application/json' --data-binary @<本次操作JSON> http://127.0.0.1:3000/graphql` 提交。核对正式 SSE 日历、目标路径、同设备及空间、已有运行、代码位置和队列。加载预算配置时只刷新 `orchestrator` 代码位置，确认无在途运行以及没有本任务以外的待加载代码改动。

| 操作 | GraphQL 入口及范围 |
| --- | --- |
| 加载预算配置并读回 | `reloadRepositoryLocation(repositoryLocationName: "orchestrator")`，再用 `isPipelineConfigValid` 核对下面的作业配置。 |
| 登记分区 | `addDynamicPartition`，代码位置 `orchestrator`，仓库 `__repository__`，分区定义 `cn_a_index_daily_basic_trade_days`。逐个登记上述三个日期。 |
| 单日执行 | `launchPipelineExecution`，代码位置及仓库同上，作业 `raw_tushare_index_daily_basic_update_job`，`mode=default`，tag `dagster/partition=<样本日>`，配置 `{"ops":{"raw_tushare_index_daily_basic":{"config":{"max_source_requests":4}}}}`。保存 run ID 后等该日成功、文件和检查核对通过，再提交下一日。 |

每次正式作业读取一个日历日期和对应源行情，期望总共写入 44 条记录、3 份正式文件，记录 3 条物化及 6 项检查。文件先写同设备候选，逐文件校验并原子提升。遇到请求超时、运行失败、文件或检查异常时停止后续提交。先按 run ID 检查运行状态和候选记录，保留已通过分区。已经提升但未登记物化的日期可使用原运行记录接续。需要重新发源请求时另行核对预算，经批准后处理。只核验这三个分区。

2026-11-30 开工核对。管理员重载后，正式 Dagster 已显示阶段 1 作业和两项检查，队列并发为 1。本次核对的三个日期均开市，独立分区尚未登记，正式文件尚未生成。预算配置已在隔离环境验证，下载器及数据集回归共 205 项通过。第 4 次收到短页可交付，第 4 次收到满页而仍需下一页时停止，无物化或正式文件。本轮发现工程中有本任务之外的融资融券明细定义改动，保留当前正式代码位置，等待可单独加载本次预算配置或该批并行改动已明确可加载。正式样本暂未启动。

<a id="index-daily-basic-stage-2-acceptance"></a>

### 阶段 2 正式样本验收记录

管理员再次重载后，正式 Dagster 已接受 `max_source_requests=4`，确认作业挂载了两项检查，队列并发为 1 且空闲。预算改动已提交为 `3d4441004`。正式作业按日期逐个登记、运行和验收，前一个样本通过后提交下一个。

| 样本交易日 | Raw 行数 | 源发送次数 | 同次物化和检查 | 运行耗时 | 正式 Dagster 运行 |
| --- | ---: | ---: | --- | ---: | --- |
| 2020-01-02 | 14 | 1 | 物化 8484464，2 项通过 | 5.508 秒 | [a7a439dd](http://127.0.0.1:3000/runs/a7a439dd-97f9-4274-9f9b-09512a110edd) |
| 2020-12-31 | 15 | 1 | 物化 8484498，2 项通过 | 5.601 秒 | [f0920572](http://127.0.0.1:3000/runs/f0920572-fc00-4007-b829-9322595568dd) |
| 2026-11-27 | 15 | 1 | 物化 8484536，2 项通过 | 5.803 秒 | [a1f07657](http://127.0.0.1:3000/runs/a1f07657-a859-4e70-a75b-b9dccc73845c) |

三个运行从北京时间 2026-11-30 23:59 起依次完成，最后一次在 2026-12-01 00:00:08 完成。三次首发都从 offset 0 返回短页，未重试或补发源请求。候选写入逐列核对同次源回包，随后读回三个正式 Parquet，核对 12 列的顺序和类型、交易日、全部 44 个键以及科创 50 覆盖。每个分区的文件指纹同时与本次物化和候选记录一致。六项检查的对象和物化绑定逐条对齐。阶段 2 通过，阶段 3 待独立推进。

<a id="index-daily-basic-stage-3-first-batch"></a>

### 阶段 3 的 2020 年首批执行清单（历史）

本节保留 2020 年实际使用的操作。后续正式年度批次使用 [年度作业](#index-daily-basic-year-history)。

首批只处理 2020-01-02 至 2020-12-31 的指数每日指标 Raw。12 月 1 日的只读审计确认 SSE 银层日历有 243 个开市日，科创 50 发布日起有 110 个。阶段 2 的 2020-01-02、2020-12-31 已有正式文件、物化和两项通过检查，文件指纹与验收记录一致。Dagster 接受历史批次配置，核对时队列并发为 1 且空闲，正式 Raw 和 staging 在同一文件系统，尚无历史批次目录。执行前复核这些前提。

| 项目 | 首批口径和依据 |
| --- | --- |
| 目标日期与记录 | 以 243 个开市日作为规划输入。保留两个已通过日期及其 29 行，待补 241 日。年度源证据为 `14 × 243 + 110 = 3,512` 个键，扣除 29 行后，预计候选及新增正式 Raw 合计 3,483 行。 |
| 源请求 | 15 个代码各取一个年度闭区间，科创 50 从 2020-07-23 开始。正常预计 15 页和 15 次发送。首轮按 15 页、每页首发加最多 3 次重试，设置 `--max-requests 60`。首轮不指定 `--gap-date`。发布和终验的源请求为零。 |
| 读写和耗时 | 准备时最多保存 15 份年度区间文件，合并时用一条 DuckDB 查询读取本批区间，写出最多 241 份日候选。正式队列一次提交一个日分区，候选逐文件原子提升。先前年度源下载实测 3.32 秒。用阶段 2 的三次运行平均 5.64 秒推算，241 个作业的运行时间合计约 23 分钟。排队、组装、核对和中断恢复单独记录。 |
| 可见进度 | 准备时记录当前代码、页 offset、发送次数、年度区间完成数、已准备日和待核日。发布时记录日期、批次号、run ID、状态、已验收日数及耗时。首批收尾分别记录源下载、候选组装、运行、排队和抽验耗时，并记录候选准备峰值内存和文件大小。 |

#### 冻结和准备

1. 工作目录为 `/Users/congming/github/goldenshare/lake_console/orchestrator`，正式实例为 `DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`。准备前用正式 GraphQL 只读核对代码位置、分区、相关已有运行及在途作业。核对 SSE 银层日历、目标冲突、正式挂载、权限和空间。
2. 在 `/private/tmp` 下建本批临时目录，将下列查询结果按顺序写入 `sse-2020.txt`，每行一个 ISO 日期。清单含两个已通过日期，由现有规划函数核验并跳过。预演前确认正式实例存储和现行 DuckDB 临时目录已存在。若无法确认，先用只读 GraphQL 与下列查询完成核对。预演输出与执行日志都放在该临时目录。

```sql
SELECT CAST(trade_date AS VARCHAR)
FROM read_parquet('/Volumes/datasource/data_lake/silver/calendar/trade_calendar/full/part-000.parquet')
WHERE exchange = 'SSE' AND is_open
  AND trade_date BETWEEN DATE '2020-01-02' AND DATE '2020-12-31'
ORDER BY trade_date;
```

3. 将 `INDEX_DAILY_BASIC_STAGE3_TMP` 指向实际临时目录，使用现有命令预演。验明 `requested_dates` 243 日、`ready` 为 2020-01-02 和 2020-12-31、`dates` 241 日、`requests` 15 和 `conflicts` 为空，再保存本次预演给出的 `batch_id`。退出码为 0 时仍需检查这些字段。

```bash
cd /Users/congming/github/goldenshare/lake_console/orchestrator
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home \
  .venv/bin/python3 -B -m orchestrator.defs.bootstrap.index_daily_basic_history \
  --lake-root /Volumes/datasource/data_lake \
  --year 2020 --through 2020-12-31 \
  --partition-file "${INDEX_DAILY_BASIC_STAGE3_TMP:?}/sse-2020.txt" \
  > "${INDEX_DAILY_BASIC_STAGE3_TMP:?}/plan.json"
```

4. 本批正式执行获批后，把预演返回的批次号填入 `INDEX_DAILY_BASIC_STAGE3_BATCH_ID`，用当前执行环境中的 Tushare 凭据运行准备。准备只写该历史批次的 staging。核对 15 个区间的请求参数、完整页账及各代码日期覆盖。日候选需有 241 个，合计 3,483 行，`pending` 和 `conflicts` 均为空后进入发布。保存准备过程和本次发送次数的输出，续跑沿用同批次号并另存日志。

```bash
set -o pipefail
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home \
  /usr/bin/time -l .venv/bin/python3 -B -m orchestrator.defs.bootstrap.index_daily_basic_history \
  --lake-root /Volumes/datasource/data_lake \
  --year 2020 --through 2020-12-31 \
  --partition-file "${INDEX_DAILY_BASIC_STAGE3_TMP:?}/sse-2020.txt" \
  --prepare --batch-id "${INDEX_DAILY_BASIC_STAGE3_BATCH_ID:?}" --max-requests 60 \
  2> "${INDEX_DAILY_BASIC_STAGE3_TMP:?}/prepare-stderr.log" \
  | tee "${INDEX_DAILY_BASIC_STAGE3_TMP:?}/prepare.jsonl"
```

#### 样本发布与年度对账

1. 先发 2020-07-22 和 2020-07-23。核对两天分别为 14、15 行，第二天含科创 50。对照已核实的源代码范围、候选和正式文件的 12 列、文件指纹及同一物化关联的两项检查。确认两个作业都从本批候选供数，发布阶段发送零次源请求。
2. 样本通过后，把其余 239 日按日期排序发布，始终使用同一个 `history_batch_id`。沿用阶段 2 的本机 GraphQL 入口和仓库 `__repository__`。用 `addDynamicPartition` 登记本批尚未登记的日期，再用 `launchPipelineExecution` 提交 `raw_tushare_index_daily_basic_update_job`。每次标签 `dagster/partition` 对应该日，`goldenshare/operation` 使用本批次号，`runConfigData` 固定为 `{"ops":{"raw_tushare_index_daily_basic":{"config":{"history_batch_id":"<本批次号>"}}}}`。等待当前日期的作业和两项检查通过后，再提交下一日。提交前核对日期与候选均在冻结清单内。
3. 源超预算、候选缺行、冲突或发布失败时暂停后续操作，保留本批状态。源准备中断时用原批次号继续，复用已核验的区间或日候选。需要重取未完成区间或用单日接口核验缺口时，按已发送记录核算并另批授权，续跑时传新的获批发送额度。发布提交超时先按批次号和日期找原运行。已通过的日期跳过，已登记的日期保留分区，确需恢复的日期沿用原候选。文件已提升但事件未齐的日期，核对指纹后用原批次号接续物化和检查。
4. 收尾批量对照 243 个开市日的正式目录与 Dagster 的最新物化、绑定该物化的两项通过检查。预期新增 241 份文件、241 条有效物化、482 项通过检查，合并原有 2 日后，全年有 243 份文件及 3,512 行。统计使用物化行数和已逐日验过的文件记录，抽读新增首尾日期、科创 50 两个样本和需核对的异常日。终验复用本批源页账，按代码年度区间去重统计发送次数。2020 年通过后，再按下一自然年的范围推进。

<a id="index-daily-basic-stage-3-2020-acceptance"></a>

#### 2020 年首批执行记录

本批冻结为 `540e932dd67efbc2a609e91afbfc0719dba73467988332aff7b81ed580f6688d`。预演核对 243 个开市日、2 个已验收日、241 个待补日，冲突为零。年度区间实际发送 15 次，均为首发短页，共 3,512 行。合并后有 241 个候选、3,483 行，缺口与冲突为零。下载及保存 15 个区间用了 4.001 秒，随后合成日候选用了约 3.165 秒。含启动与正式实例读取在内，准备命令耗时 8.82 秒，峰值常驻内存约 416 MiB。年度区间和日候选的 Parquet 分别为 241,690 和 775,247 字节。

| 边界样本 | 正式 Raw 行数 | 物化与检查 | 发布源请求 | 正式 Dagster 运行 |
| --- | ---: | --- | ---: | --- |
| 2020-07-22 | 14 | 物化 8486889，两项通过 | 0 | [82356c50](http://127.0.0.1:3000/runs/82356c50-6d96-484d-b117-3952b1e40d53) |
| 2020-07-23 | 15，含科创 50 | 物化 8486922，两项通过 | 0 | [7961bbc2](http://127.0.0.1:3000/runs/7961bbc2-8c02-40d5-81f8-755535922e49) |

两个样本的正式文件与本批区间结果 12 列逐值一致，指纹与各自的候选记录及物化一致。新增首日 2020-01-03、末日 2020-12-30 也通过同样的抽验。四个样本的文件读回合计用时 0.261 秒。 [2020-01-03 运行](http://127.0.0.1:3000/runs/285c803f-8d60-4c87-ad01-5839899bcf84) · [2020-12-30 运行](http://127.0.0.1:3000/runs/3809d441-9743-46e0-abd4-ecfa5e44f800)

北京时间 2026-12-01 14:36:23 提交首个样本，15:18:57 验完最后一日。发布及随批核对合计约 42 分 34 秒，作业运行累计 21 分 19 秒，排队累计 17 分 50 秒。241 个作业均首次提交通过，发布和验收的源请求为零。

批量对照 SSE 开市日、正式目录、最新物化及检查关联后，本批新增 **241 份 Raw 文件、3,483 行、241 条物化、482 项通过检查**，正式文件共 775,247 字节，两份已有样本保持原文件指纹和物化。全年 **243 个开市日、243 份 Raw 文件、3,512 行、486 项通过检查**。14 个代码各覆盖 243 日，科创 50 覆盖 110 日。缺日、额外分区、文件冲突和检查不通过的日期均为零。2020 年首批通过。

<a id="index-daily-basic-stage-3-2021"></a>

#### 2021 年批次执行清单（历史）

本轮只做 2021 年，验完后先汇报。现行 SSE 银层日历确认 2021-01-04 至 2021-12-31 有 243 个开市日，15 个代码均已发布。正式目录和 Dagster 分区中均无 2021 年指数每日指标，历史发布配置和两项检查已加载。

1. 沿用 2020 年执行命令的工作目录、正式实例和 [年度历史入口](#index-daily-basic-year-history)。取 SSE 日历的 `2021-01-01` 至 `2021-12-31` 开市日写入本批临时目录的 `sse-2021.txt`。预演和准备传 `--year 2021 --through 2021-12-31 --partition-file "${INDEX_DAILY_BASIC_STAGE3_TMP:?}/sse-2021.txt"`。预演应有 243 个待补日、15 个年度区间，`ready` 和 `conflicts` 均为空。保存输出的批次号。
2. 冻结后使用原 `--prepare --batch-id <本批次号> --max-requests 60` 入口。15 个代码各查一个自然年闭区间，正常预计各一页，共 15 次源发送。60 次含首发和每页最多 3 次重试，首轮不启用 `--gap-date`。验收 15 个完整区间、243 个日候选、3,645 行，缺口与冲突均为零。
3. 先发布 2021-01-04，确认正式文件 15 行、12 列与年度区间逐值一致、物化和两项检查通过。随后按日期逐个登记和提交其余 242 日，继续使用同一 `history_batch_id`、正式队列及 2020 年的中断恢复规则。发布、续用完整候选和终验的源请求均为零。按 2020 年发布实测与日期数量推算，预计全批发布约 43 分钟，实际排队及验收耗时单独记录。
4. 终验核对 243 个开市日的正式文件、最新物化及各自两项通过检查，预期共 3,645 行、486 项通过检查。复核首末日及所有异常日期，核对 15 个代码均覆盖全部交易日，并按区间页账对账源请求。以上范围以外的年度单独冻结和执行。

<a id="index-daily-basic-stage-3-2021-acceptance"></a>

#### 2021 年批次执行记录

本批冻结为 `378298a4b169e79ff76e3204ce99750a0af76990af1beab7b6b3c66d618c0c4e`。15 个年度区间各取一页，实际发送 15 次，无重试，累计 3,645 行。243 个日候选均通过，缺口和冲突为零。下载与区间保存耗时 4.051 秒，候选合成约 3.052 秒。准备命令耗时 8.96 秒，峰值常驻内存约 422 MiB。区间文件合计 248,897 字节，候选文件合计 792,989 字节。

首日 2021-01-04 和末日 2021-12-31 各发布 15 行，正式文件与年度结果的 12 列逐值一致，物化 8510476、8519706 及各自的两项检查均通过。两日的文件读回合计 0.416 秒。 [首日运行](http://127.0.0.1:3000/runs/14fbde1e-efae-4f3c-8cd2-06ed1f85a01b) · [末日运行](http://127.0.0.1:3000/runs/c13e902e-a474-4ce0-98dc-38c23c8d54d8)

2021-05-19 的首次运行已提升文件，检查进程因同一工程中并行开发的 ETF 份额字段定义暂时无法导入而退出。对照原 checkpoint 和年度区间，正式文件的指纹与 15 行、12 列逐值一致。现有定义通过隔离加载后，使用同一历史批次复用正式文件并接续物化。两项检查通过并绑定新物化 8513652，接续源请求为零。原失败运行和物化记录保留。 [原运行](http://127.0.0.1:3000/runs/5c6ee0d6-ae63-4278-be77-f54e280d1a8f) · [恢复运行](http://127.0.0.1:3000/runs/ff2a8d8b-2a2a-4106-b466-2e9d62a51e2f)

北京时间 2026-12-01 17:26:56 提交首日，18:15:09 验完末日。从首日提交到末日验收约 48 分 13 秒，包含上述中断及恢复。成功作业累计运行约 21 分 33 秒，排队累计约 21 分 05 秒。共提交 244 次，其中 1 次失败并已恢复。发布和终验的源请求均为零。

年度终验通过。SSE 开市日、正式目录、最新物化及关联检查覆盖的日期集合一致，共 **243 份 Raw 文件、3,645 行、243 条有效物化、486 项通过检查**，15 个指数均覆盖全年 243 日。正式文件共 792,989 字节。缺日、额外日期、未完成检查均为零。2022 年及以后未启动。

### 阶段 1 隔离验收记录

- 在临时 Dagster instance 和 Lake，用独立样本执行实际下载器、发布作业、两项检查及 Parquet 读回。源传输层由测试响应替代。单日作业读回 2020-01-02 的 14 行。年度样本发送 15 次模拟请求，科创 50 从 2020-07-23 请求，7 月 22 日和 23 日的候选发布后分别读回 14 行和 15 行，12 列逐值一致。发布和重放额外发送次数均为零。
- 满页后继续请求下一页，空尾页正常结束。缺行时仅对应日期待核，额外单日对照须显式指定日期。已保存区间续跑不重取，途中失败的区间从 offset 0 重取。候选或正式文件发生冲突、区间凭据被更改均停止发布。在提升后但未登记物化时，重跑用原文件补记物化和检查。
- 本数据集、指数成分权重和下载器回归共 203 项通过。资产目录和运行合同回归 12 项通过，覆盖 552 个子检查。Dagster 定义加载、Ruff 和文档检查通过。正式分区、正式 Lake、Prod 和 Tushare 调用在本阶段均未发生。阶段 2 仍须核对正式源、文件及 Dagster 事件。
