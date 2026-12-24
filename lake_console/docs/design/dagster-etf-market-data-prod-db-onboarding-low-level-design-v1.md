# ETF Basic 与历史分钟 DG 接入低层设计（LLD）v1

状态：已结案；P0-P11 全部闭合；首次 2026 年 Bootstrap 与日常链验收已完成，2025 全年正式补录又新增 243 个历史分区、1,215 个 Raw 与 1,215 个 Silver 文件、2,430 条 materialization 和 500 条 check events，2026 年及以后保护文件零变化；五个 Sensor 保持 Definitions 默认 `STOPPED`，正式实例最终均为 `RUNNING`

创建日期：2026-08-29

最近更新：2026-12-24，见[第 31 节](#etf-mins-dec23-lld)

对应技术方案：[ETF 市场数据 DG 接入技术方案 v1](./dagster-etf-market-data-prod-db-onboarding-plan-v1.md)

上游 Prod 方案：[ETF 基础信息重建与下游数据审计清理技术方案 v1](../../../docs/architecture/etf-basic-rebuild-and-downstream-data-audit-cleanup-plan-v1.md)

上游 Prod LLD：[ETF 基础信息重建与下游数据审计清理 LLD v1](../../../docs/architecture/etf-basic-rebuild-and-downstream-data-audit-cleanup-low-level-design-v1.md)

Prod 分钟维护说明（含原 LLD）：[ETF 历史分钟行情](../../../docs/datasets/etf-mins-dataset-development.md)

Basic 源文档：[Tushare ETF 基础信息](../../../docs/sources/tushare/ETF专题/0385_ETF基础信息.md)

分钟源文档：[Tushare ETF 历史分钟行情](../../../docs/sources/tushare/ETF专题/0387_ETF历史分钟行情.md)

---

## 1. 这份 LLD 要解决什么

这份文档把已经确认的技术方案下沉到可以直接编码的粒度。实现者不需要重新猜资产怎么拆、文件放哪里、Basic 如何冻结、Prod SQL 怎么写、候选如何校验、失败时能不能覆盖旧文件。

核心结论只有两条：

1. ETF Basic 由 DG 自己从 Tushare 拉取，Raw 保存源站完整快照，Silver 只保留 `.SH/.SZ`，两层都按内容 hash 保存不可变版本。
2. ETF 分钟从 Prod DB 按“交易日范围 + 频率”整批读取到 staging；Prod SQL 不按 Basic 删代码，候选通过导出完整性、字段/分区合同和最新 `silver_etf_basic` 身份校验后先落正式 Raw。应覆盖缺口、五频覆盖和分钟网格由 DuckDB 审计本地 Raw；N3B 冻结后统一落成 Raw 的第三项 blocking check，三项 Raw checks 共同决定日常 readiness 和 Silver 能否生成。

本 LLD 不改变以下业务口径：

- 历史补录只看执行时最新 Basic Silver，不寻找历史 Basic。
- 最新 Basic 只决定“这次应该检查谁”，不反向删除 Lake 中已经存在的退市 ETF 历史分钟。
- 2025 年及以前的专项补录不允许修改任何 `trade_date >= 2026-01-01` 的 ETF 分钟文件。
- Silver 是完整性审计后的准入层，不在 Silver 修价格、补 bar、改 VWAP 或重算成交量。

---

## 2. 开工状态与拍板门禁

本 LLD 已经把推荐实现写完整。N3 的执行顺序已经确认：Direct Lake Bootstrap 先完成批准范围的 Raw 物理文件，再做 N3，不因单个分区的质量结论回滚已经安全落地的 Raw。N3B 已冻结为 `etf_mins_gap_policy_v1`；日常链后续把同一规则落成第三项 Raw blocking check `bar_domain`，失败会阻断该日及后续日常连续性和 Silver。当前状态如下：

| 编号 | 结论 | 状态与阻断范围 |
| --- | --- | --- |
| N1 | Basic 使用 `snapshot_id=<Raw内容hash>/part-000.parquet` 的 content-addressed 不可变版本，不建 `current` 文件；hash 是 DG Raw 自身可复算内容身份，不要求与 Prod 一致；同时检查 Dagster 最新 Raw 与最新 Silver materialization、各自 checks、内容 hash 对齐和两层当天 freshness，失败或不新鲜不回退 | 已确认；Basic path、writer、latest-only selector 可按本文合同开发 |
| N2 | ETF 不读取 `ops.task_run`、`task_run_node` 或任何其它 Prod `ops.*`；日常只在 Sensor 做一次 Prod Raw 五频代码 coverage，Raw asset 不重复 probe、不做导出前后 fingerprint | 已关闭；不修改 `lake_console/AGENTS.md` 白名单 |
| N3 | 分钟 Raw 完整性审计拆成 N3A 观察/profile 与 N3B policy/decision | 已完成：正式 N3A、`etf_mins_gap_policy_v1`、P7B 代码与隔离验收，以及首次 Bootstrap 与 P11 的正式 decision 均已闭合；Bootstrap 不回滚 Raw，日常三项 Raw checks fail-closed |
| N4 | 首次 Bootstrap 截止日以每次执行前动态审计水位为准，不写死日期 | 已确认；具体日期在 P6 plan 时冻结 |
| N5 | 正式分钟文件只允许新增或语义相同复用；内容冲突立即停止，绝不自动覆盖 | 已确认；约束日常 writer、Bootstrap 和 repair 边界 |
| N6 | 共享交易日分区登记、两个 ETF 基础信息 Sensor 19:00 开始，两个 ETF 分钟线 Sensor 21:00 开始，窗口外须在任何资源或状态访问前 skip | P10 的原 21:00 窗口已完成启用与首日验收。19:00 调整见 [实施约束](dagster-etf-daily-data-onboarding-low-level-design-v1.md#etf-daily-window-1900)。Definitions 默认 `STOPPED` |

当前没有需要补充拍板的架构口径或剩余上线授权。首次 frozen plan、Raw apply、正式 P7A 观察、N3B policy、正式 `raw-decide`、P8 正式 Silver apply、P9 动态分区/Runless events/post-audit、P10 代码/隔离验收、五个 Sensor 的正式启用和首个自然生产日观察已按阶段完成。首次 795 个历史分区的最终结果为 585 green、210 WARN、0 blocked，全部可准入并已完成 Silver 物理验收；首次 159 个动态分区、1,590 条 materialization 和最近 20 日 500 条 blocking checks 已在正式 Dagster instance 闭合。2026-08-31 的日常链又新增并验收 `2026-08-31` 分区。

P11 的 2025 全年正式补录也已闭合：243 个交易日、1,215 个 Raw 和 1,215 个 Silver 文件均为 93,994,578 行，N3B 为 605 green、610 WARN、0 blocked；新增 243 个动态分区、2,430 条 materialization 和 500 条 checks，最终分区集为 404 个日期，2026 年及以后保护清单零变化。详细证据见第 25 节 P11 执行记录。

---

## 3. 当前代码影响面

### 3.1 已检查的主链

本轮按仓库规则先做了 CodeGraph 和当前代码核验。需要接入或复用的主链是：

```text
TushareResource
-> tushare_api_io full-file 分页
-> ETF Basic staging / hash / immutable promote
-> raw_tushare_etf_basic
-> silver_etf_basic
-> latest-only Basic selector

ProdPostgresResource(read-only)
-> daily Sensor one etf_minute_bar five-frequency coverage probe
-> Prod etf_minute_bar set-based query
-> run-scoped staging
-> Basic request-scope + file-contract validation
-> raw_etf_mins_* atomic promote
-> DuckDB local Raw N3A observation/profile
-> administrator-reviewed N3B policy freeze
-> partition decision manifest
-> raw_etf_mins_* three blocking checks
-> silver_etf_mins_* audited exact copy
```

### 3.2 可复用与禁止照搬

| 当前实现 | 可复用 | 不能照搬 |
| --- | --- | --- |
| `defs/resources.py` | `TushareResource`、`DuckDBResource`、`ProdPostgresResource.connect_readonly_transaction()`、只读 DuckDB attach 连接串 | 不新增第二套 Tushare/Postgres client，不用 write resource |
| `defs/tushare_api_io.py` | 显式字段、`limit/offset` 短页分页、空结果阻断、小快照写 Parquet；ETF 原样复用现有分页行为 | 普通 full-file helper 不能直接覆盖一个固定正式文件；ETF Basic 要把 helper 目标指向 staging，再按回读内容 hash 定位正式版本；不得增加 ETF 专属页数/行数熔断，也不得在 ETF asset 里另写一套分页循环 |
| `defs/assets/stock_basic.py` | full snapshot asset、中文 metadata、Raw→Silver 分层 | 股票 Basic 是单 current file，ETF Basic 是不可变版本；股票 Silver 筛选也不同 |
| `defs/prod_db/stk_mins.py`、`defs/asset_guards/stk_mins_prod_readiness.py` 与 `defs/assets/stk_mins.py` | 显式列、只读 attach、`postgres_query`、Sensor 五频代码物理覆盖和单次明细导出后的本地范围校验 | 当前股票链还叠加 TaskRun，并在五个 Raw asset 内各重查本频 coverage；ETF 明确不复制这两层重复门禁。股票 writer 在 Prod SQL 带代码集合，ETF 明细 SQL 也禁止带 Basic 代码条件 |
| `defs/assets/index_mins*.py` | 单日单频 staging、DuckDB set-based validation、原子提升、目标冲突停止 | 指数 active pool、fallback、90/120 分钟派生都不进入 ETF 链 |
| `defs/sensors/readiness.py` | materialization 与 blocking check 绑定、freshness、fail-closed | 不能逐日深扫 event history，不能用“文件存在”冒充 ready |
| `defs/bootstrap/stk_mins_bse_history_recovery*.py` | 一个实现模块配一个多 subcommand CLI、分段确认、批次、checkpoint | ETF 保留七个授权阶段，但只新增一个实现模块和一个 CLI；不读取旧 Lake、不用 Kopia、不把 runless event 混进物理写入 |

### 3.3 不受影响的边界

- 不修改 Prod 的 `DatasetDefinition`、planner、dispatcher、worker、schedule 或数据库表。
- 不引入 `fund_daily`、`fund_adj`、ETF 申赎、ETF 实时行情。
- 不修改股票分钟、指数分钟或它们的分区集合。
- 不读取 `core_serving.etf_basic` 作为 DG Basic 来源。
- 不建立 ETF 激活池、requestable manifest 或 current pointer。
- 不新增本地 ClickHouse serving。
- 不新增环境变量、数据库表或业务状态表。

---

## 4. 最终 Definition 与模块清单

### 4.1 Dagster 名称

Assets：

```text
raw_tushare_etf_basic
silver_etf_basic

raw_etf_mins_1m
raw_etf_mins_5m
raw_etf_mins_15m
raw_etf_mins_30m
raw_etf_mins_60m

silver_etf_mins_1m
silver_etf_mins_5m
silver_etf_mins_15m
silver_etf_mins_30m
silver_etf_mins_60m
```

Jobs：

```text
raw_etf_basic_update_job
silver_etf_basic_update_job
raw_etf_mins_update_job
silver_etf_mins_update_job
```

Sensors：

```text
etf_mins_trade_day_sensor
raw_etf_basic_update_job_sensor
silver_etf_basic_update_job_sensor
raw_etf_mins_update_job_sensor
silver_etf_mins_update_job_sensor
```

`etf_mins_trade_day_sensor` 只负责根据 `silver_trade_calendar` 注册 `cn_a_etf_mins_trade_days`，不请求 Prod/Tushare、不写 Parquet。其余四个 Sensor 与对应 Job 同名跟随。

### 4.2 需要新增的稳定模块

```text
src/orchestrator/defs/run_contracts/etf_basic.py
src/orchestrator/defs/run_contracts/etf_mins.py
src/orchestrator/defs/assets/etf_basic.py
src/orchestrator/defs/assets/etf_mins.py
src/orchestrator/defs/checks/etf_basic_checks.py
src/orchestrator/defs/checks/etf_mins_checks.py
src/orchestrator/defs/asset_guards/etf_basic_readiness.py
src/orchestrator/defs/asset_guards/etf_mins_lake_readiness.py
src/orchestrator/defs/asset_guards/etf_mins_prod_readiness.py
src/orchestrator/defs/prod_db/etf_mins.py
src/orchestrator/defs/jobs/etf_basic_update.py
src/orchestrator/defs/jobs/etf_mins_update.py
src/orchestrator/defs/sensors/etf_basic_sensor.py
src/orchestrator/defs/sensors/etf_mins_partition_sensor.py
src/orchestrator/defs/sensors/etf_mins_sensor.py
src/orchestrator/defs/bootstrap/etf_mins_bootstrap.py
src/orchestrator/defs/bootstrap/etf_mins_bootstrap_cli.py
```

### 4.3 需要修改的公共事实文件

```text
src/orchestrator/defs/paths.py
src/orchestrator/defs/partitions.py
src/orchestrator/defs/tushare_api_io.py
src/orchestrator/defs/run_contracts/asset_column_schemas.py
src/orchestrator/defs/catalog/lake_assets.py
src/orchestrator/defs/catalog/name_mapping.py
```

Definitions 使用现有 `load_from_defs_folder` 自动发现模式。实现验收必须证明上述 assets/checks/jobs/sensors 真正进入正式 Definitions，不能只做到模块可 import。

### 4.4 Asset factory 与 config 骨架

Basic 两层不使用 Dagster partition；版本由物理路径和 materialization metadata 表达：

```python
@asset(name="raw_tushare_etf_basic", group_name="etf_basic", ...)
def raw_tushare_etf_basic(
    context: AssetExecutionContext,
    tushare: TushareResource,
) -> MaterializeResult: ...

@asset(
    name="silver_etf_basic",
    group_name="etf_basic",
    deps=["raw_tushare_etf_basic"],
    ...,
)
def silver_etf_basic(
    context: AssetExecutionContext,
    config: EtfBasicSilverConfig,
) -> MaterializeResult: ...
```

```python
class EtfBasicSilverConfig(Config):
    raw_snapshot_reference: EtfBasicRawSnapshotReference
```

Basic Raw 是 no-time snapshot，不接收 `eligibility_as_of` 或任何业务输入。`observed_at` 和上海观测日由 asset 开始时的运行时钟生成；Tushare `business_params` 固定为 `{}`。`eligibility_as_of` 只属于分钟任务启动时的 `EtfBasicSilverSnapshotReference`，不能提前塞进 Basic Raw/Silver materialization。

分钟五频必须由同一个 factory 生成，禁止复制五份 writer：

```python
def build_raw_etf_mins_asset(*, minutes: int) -> AssetsDefinition: ...
def build_silver_etf_mins_asset(*, minutes: int) -> AssetsDefinition: ...

RAW_ETF_MINS_ASSETS = tuple(
    build_raw_etf_mins_asset(minutes=minutes)
    for minutes in ETF_MINS_ASSET_FREQS
)
SILVER_ETF_MINS_ASSETS = tuple(
    build_silver_etf_mins_asset(minutes=minutes)
    for minutes in ETF_MINS_ASSET_FREQS
)
```

Raw factory 固定 `partitions_def=cn_a_etf_mins_trade_days`、`deps=["silver_etf_basic"]` 和该 asset 的分钟频率；Silver factory 使用同一 partitions definition，并只依赖对应 Raw asset。分钟分区只从 `context.partition_key` 读取，频率只由 asset definition 决定，source method 固定在定义/metadata 中。只有 Raw 需要两个可序列化的小 reference：

```python
class EtfMinsRawConfig(Config):
    basic_snapshot_reference: EtfBasicSilverSnapshotReference
    prod_coverage_reference: EtfMinsProdCoverageReference
```

Sensor 只能通过共享 builder 生成 run config：

```python
def build_etf_mins_raw_run_config(
    *,
    partition_key: str,
    basic_reference: EtfBasicSilverSnapshotReference,
    prod_coverage_reference: EtfMinsProdCoverageReference,
) -> dict[str, object]: ...

```

Raw builder 为五个 op 生成同一 Basic reference 和同一次 Sensor 五频 coverage reference。测试必须证明五份 config 的 fingerprint 和观测时间一致，且没有 `partition_key`、`source_method`、`storage_id`、`ts_codes`、SQL 或可改写频率的字段。Raw asset 只校验 reference 结构、Basic hash 和 `context.partition_key`，不重新请求 Prod coverage。Silver 不需要 run config；正式 Silver job 在同一 run 内先执行五个 Raw blocking checks，通过后才运行 Silver assets。

---

## 5. 集中合同常量

### 5.1 `run_contracts/etf_basic.py`

```python
ETF_BASIC_SOURCE_API = "etf_basic"
ETF_BASIC_PAGE_LIMIT = 5_000
ETF_BASIC_DIAGNOSTIC_SAMPLE_LIMIT = 20
ETF_BASIC_LIST_STATUSES = ("D", "L", "P")
ETF_BASIC_CODE_SUFFIXES = ("OF", "SH", "SZ")
ETF_BASIC_SILVER_SUFFIXES = ("SH", "SZ")

ETF_BASIC_SOURCE_COLUMNS = (
    "ts_code", "csname", "extname", "cname", "index_code", "index_name",
    "setup_date", "list_date", "list_status", "exchange",
    "mgr_name", "custod_name", "mgt_fee", "etf_type",
)
```

同时定义并测试：

```text
normalize_etf_basic_snapshot_rows(...)
compute_etf_basic_snapshot_hash(...)
compute_etf_basic_silver_content_hash(...)
compute_etf_requestable_target_hash(...)
classify_etf_basic_requestability(...)
```

这些 helper 定义 DG 自己的内容身份，不复刻 Prod hash，也不 import `src.foundation`。固定 fixture 必须同时覆盖“相同 Raw Parquet 回读内容得到相同 hash”和“14 字段任一业务值变化都会改变 hash”。

### 5.2 `run_contracts/etf_mins.py`

```python
ETF_MINS_SOURCE_FREQS = ("1min", "5min", "15min", "30min", "60min")
ETF_MINS_ASSET_FREQS = (1, 5, 15, 30, 60)
ETF_MINS_SENSOR_WINDOW_LIMIT = 10
ETF_SENSOR_TIMEZONE = ZoneInfo("Asia/Shanghai")
ETF_SENSOR_WINDOW_START = time(21, 0)
ETF_MINS_BOOTSTRAP_BATCH_TRADE_DAY_LIMIT = 20
ETF_MINS_BOOTSTRAP_MAX_TARGET_FILES = 10_000
ETF_MINS_BOOTSTRAP_DISK_SAFETY_MULTIPLIER = 1.25
ETF_MINS_DIAGNOSTIC_SAMPLE_LIMIT = 20
ETF_MINS_HISTORICAL_PROTECTION_CUTOFF = date(2026, 1, 1)
ETF_MINS_SOURCE_COLUMNS = (
    "ts_code", "freq", "trade_time", "open", "close", "high", "low",
    "vol", "amount", "vwap", "exchange",
)
```

只保留一份 `1 <-> 1min` 双向映射。paths、asset factory、SQL builder、checks、jobs 和 catalog 全部消费这一份映射；出现第二份手写映射时静态门禁失败。

分钟 coverage 与明细读取直接复用 `ProdPostgresResource` 现有只读事务和 DuckDB conninfo，不新增 ETF 专属 timeout 或 conninfo helper。P0 记录真实耗时；若现有资源级超时确实不足，必须另做共享配置审计，不能在本数据集合同里临时加常量。

### 5.3 配置与引用审计

本方案不新增环境变量、数据库配置或页面开关。所有可变运行输入和代码常量必须只出现在下表位置：

| 名称 | 默认/来源与持久化 | 作用范围与消费者 | 依赖与生效方式 | 运维可见性与测试门禁 |
| --- | --- | --- | --- | --- |
| Tushare token/限流 | 复用现有 `TushareResource` 环境配置；本方案不复制、不新增 | 仅 Basic Raw | 由现有 resource 注入；不进 run config/metadata | 缺失时 Basic fail-closed；静态测试证明无第二套 client/config |
| Basic Raw 业务 config | 不存在 | `raw_tushare_etf_basic` | no-time snapshot；参数恒为 `{}`，观测日来自运行时钟 | Launchpad 无过滤项；测试拒绝 `eligibility_as_of/ts_code/list_status` 等输入 |
| `ETF_BASIC_PAGE_LIMIT=5_000` | `run_contracts/etf_basic.py` 代码常量 | Basic Raw 调用现有通用 full-file helper | 使用现有 `limit/offset`，直到短页；不增加 ETF 专属页数或源行数熔断 | 请求参数、短页结束、跨页重复、列漂移和请求失败在 P2 随实现测试 |
| `EtfBasicRawSnapshotReference` | latest-only Raw selector 从最新 Raw materialization 和 checks 生成；由手工/测试 builder 及后续 Sensor 共用，只随单次 run config 持久化 | Basic Silver | 精确绑定当前 Raw URI/hash/fingerprint | UI 可见短 fingerprint；禁止 storage id，漂移立即失败 |
| `EtfBasicSilverSnapshotReference` | latest-only selector 从最新 Raw、最新 Silver materialization、两层 checks 和文件复算生成；只随单次分钟/Bootstrap 计划持久化 | 分钟 Raw、Bootstrap plan/apply | 两层内容 hash 必须对齐；Raw/Silver 观测时间都必须与 `eligibility_as_of` 同属上海自然日；最新失败/不新鲜不回退 | metadata/报告显示两个 hash、两个观测时间、日期和 requestable count/hash；禁止完整代码集合 |
| `EtfMinsProdCoverageReference` | Raw Sensor 一次 coverage probe 生成；只随日常 Raw run config 持久化 | 五个分钟 Raw assets | 必须绑定同一 Basic reference/日期；asset 只复核不重查 | UI 显示五频计数、短 fingerprint；测试证明合计只有 1 次 coverage |
| `EtfMinsRawConfig` | Raw Sensor builder 生成 | 五个 Raw assets | 只含 Basic reference + coverage reference；分区来自 `context.partition_key`，频率来自 asset definition | 静态测试拒绝 partition/source method、SQL、代码全集和 storage id |
| Silver 分钟 config | 不存在 | 五个 Silver assets | 分区来自 `context.partition_key`；正式 job 先执行 Raw blocking checks | Launchpad 无额外准入参数；Raw check 失败时 Silver step 不执行 |
| `ETF_SENSOR_TIMEZONE=Asia/Shanghai`、`ETF_DAILY_SENSOR_WINDOW_START=19:00`、`ETF_SENSOR_WINDOW_START=21:00` | `run_contracts/etf_daily.py` 定义 19:00，`run_contracts/etf_mins.py` 定义 21:00 | 一个分区注册、两个 ETF 基础信息 Sensor 使用 19:00，两个 ETF 分钟线 Sensor 使用 21:00 | 每个上海自然日从对应时刻起进入判断链，次日 `00:00` 重新关闭 | 各自窗口前零资源或状态访问，达到对应时刻进入判断链 |
| `ETF_MINS_SENSOR_WINDOW_LIMIT=10` | `run_contracts/etf_mins.py` 代码常量 | Raw/Silver Sensors 与 batch readiness | 每 tick 只审计最近 10 个 expected trade dates | cursor/SQL/file count 性能测试；更早缺口交给 Bootstrap |
| `ETF_MINS_BOOTSTRAP_BATCH_TRADE_DAY_LIMIT=20`、`ETF_MINS_BOOTSTRAP_MAX_TARGET_FILES=10_000`、`ETF_MINS_BOOTSTRAP_DISK_SAFETY_MULTIPLIER=1.25` | `run_contracts/etf_mins.py` 代码常量 | plan/query budget/raw-apply/空间门禁 | 单频单批最多 20 日、单 plan 最多 10,000 个 Raw 目标，空间按 1.25 倍安全系数 | plan 报告显示批次/查询/文件/空间；任一超限拒绝 |
| `ETF_BASIC_DIAGNOSTIC_SAMPLE_LIMIT=20`、`ETF_MINS_DIAGNOSTIC_SAMPLE_LIMIT=20` | 各自 run contracts 代码常量 | checks、coverage、报告和 reason samples | 只限制诊断样本，不截断事实计数或 N3 明细合同 | 测试证明计数完整、样本有界 |
| `ETF_MINS_HISTORICAL_PROTECTION_CUTOFF=2026-01-01` | `run_contracts/etf_mins.py` 代码常量 | P11 plan/apply/protection audit | CLI 只能确认等于该值，不能改成更晚日期 | 边界正反测试；Raw/Silver 写前写后保护清单零变化 |
| `cn_a_etf_mins_trade_days` | 现有 Dagster instance 的 ETF 行情专属动态分区集合；历史名称保留 | ETF 分钟 assets/jobs/sensors/events；后续 [ETF 日线与复权因子](./dagster-etf-daily-data-onboarding-plan-v1.md)复用同一日期集合 | 仅 partitions 入口或 trade-day sensor 新增；不代表任一数据资产 ready | UI 可见；测试证明不复用股票/指数分区、不越界注册；ETF 日线接入另按其方案验证日期集合一致 |

任何实现若增加表外 config、默认值或消费者，必须先更新本表并完成全量消费者和生效方式审计；不得把常量散落到 Sensor、CLI、页面和文档各写一份。

---

## 6. 字段合同

### 6.1 ETF Basic Raw

`RAW_TUSHARE_ETF_BASIC_SCHEMA`：

| 字段 | DuckDB/Parquet 类型 | 允许空 | 说明 |
| --- | --- | --- | --- |
| `ts_code` | `VARCHAR` | 否 | ETF 代码，Raw 允许 `.SH/.SZ/.OF` |
| `csname` | `VARCHAR` | 是 | 中文简称 |
| `extname` | `VARCHAR` | 是 | 扩位简称 |
| `cname` | `VARCHAR` | 是 | 中文全称 |
| `index_code` | `VARCHAR` | 是 | 跟踪指数代码 |
| `index_name` | `VARCHAR` | 是 | 跟踪指数名称 |
| `setup_date` | `VARCHAR` | 是 | 源端 `YYYYMMDD` 字符串 |
| `list_date` | `VARCHAR` | 是 | 源端 `YYYYMMDD` 字符串 |
| `list_status` | `VARCHAR` | 否 | 只允许 `L/P/D` |
| `exchange` | `VARCHAR` | 是 | 源端交易所值 |
| `mgr_name` | `VARCHAR` | 是 | 管理人简称 |
| `custod_name` | `VARCHAR` | 是 | 托管人名称 |
| `mgt_fee` | `DOUBLE` | 是 | 源端数值，不在 Raw 舍入 |
| `etf_type` | `VARCHAR` | 是 | ETF 类型 |

Raw 不增加 `api_name/fetched_at/raw_payload/observed_at/snapshot_id` 列。运行信息只进 Dagster metadata 和物理路径。

### 6.2 ETF Basic Silver

`SILVER_ETF_BASIC_SCHEMA` 保留同名 14 字段，不裁字段：

- `setup_date/list_date` 改为 `DATE`。
- `mgt_fee` 改为稳定 `DECIMAL(12,6)`。
- 其余字段仍为 `VARCHAR`。
- 只保留 Raw 中 `ts_code` 以 `.SH` 或 `.SZ` 结尾的行。
- 不增加 `list_status='L'`、`list_date IS NOT NULL` 或 `list_date <= today` 筛选。

契约测试必须断言 Silver 字段集合完整覆盖 Raw 字段集合，且两者字段顺序一致。

### 6.3 ETF 分钟 Raw/Silver

`RAW_ETF_MINS_SCHEMA` 与 `SILVER_ETF_MINS_SCHEMA` 第一版完全一致：

| 字段 | 类型 | 入库合同 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | 非空，`.SH/.SZ` |
| `freq` | `VARCHAR` | 非空，只能是当前资产固定源频率 |
| `trade_time` | `TIMESTAMP` | 非空，属于路径交易日 |
| `open` | `DOUBLE` | Raw 保留源值，允许空；空值、非有限、非正数由 N3A 观察、N3B 决定准入 |
| `close` | `DOUBLE` | Raw 保留源值，允许空；空值、非有限、非正数由 N3A/N3B 处理 |
| `high` | `DOUBLE` | Raw 保留源值，允许空；OHLC 关系由 N3A/N3B 处理 |
| `low` | `DOUBLE` | Raw 保留源值，允许空；OHLC 关系由 N3A/N3B 处理 |
| `vol` | `BIGINT` | Raw 保留源值，允许空；空值和负数由 N3A/N3B 处理 |
| `amount` | `DOUBLE` | Raw 保留源值，允许空；空值、非有限和负数由 N3A/N3B 处理 |
| `vwap` | `DOUBLE` | Raw 保留源值，允许空；非有限或关系异常由 N3A/N3B 处理 |
| `exchange` | `VARCHAR` | 原始值原样保存；必须能按 P0 冻结映射与 `ts_code` 后缀完成 Basic 身份校验 |

`trade_date` 只在路径中表达，不加入文件。Raw/Silver 不增加 `source/fetched_at/task_run_id/basic_hash` 等治理列。

这里的“Raw/Silver schema 相同”只表示列名、顺序、物理类型相同，不表示 Silver 接受所有 Raw 分区。Raw 前只阻断文件不可读、字段或物理类型错误、主键空或重复、日期/频率错位、Basic 身份污染和未知新增代码。价格空值、负成交量、OHLC 关系、分钟网格和内部空洞全部留给 N3；Silver 只整分区复制 N3B 判定可准入的 Raw，不修值、不删行。

开发前必须对 Prod Raw 做有界样本验证：分别选择 `.SH`、`.SZ` 代码和五个频率，记录 `exchange` 的实际 distinct 值，冻结“代码后缀 -> 源分钟 exchange 值”的比较映射和反例测试。这个映射只用于比较，Parquet 中的 `exchange` 永远保存源站原值，禁止改写成 Basic 的 `SH/SZ`。

---

## 7. 路径合同

### 7.1 正式 Lake

```text
/Volumes/datasource/data_lake/raw/tushare/etf_basic/
  snapshot_id=<64位小写sha256>/part-000.parquet

/Volumes/datasource/data_lake/silver/basic/etf_basic/
  snapshot_id=<同一raw_snapshot_hash>/part-000.parquet

/Volumes/datasource/data_lake/raw/tushare/etf_mins/
  freq=<1min|5min|15min|30min|60min>/
  trade_date=YYYY-MM-DD/part-000.parquet

/Volumes/datasource/data_lake/silver/quote/etf_mins/
  freq=<1min|5min|15min|30min|60min>/
  trade_date=YYYY-MM-DD/part-000.parquet
```

`defs/paths.py` 新增：

```text
PATH_TEMPLATE_SNAPSHOT_ID = "{snapshot_id}"
raw_etf_basic_snapshot_path(root, snapshot_id)
silver_etf_basic_snapshot_path(root, snapshot_id)
raw_etf_mins_path(root, freq, partition_key)
silver_etf_mins_path(root, freq, partition_key)
etf_basic_staging_path(staging_root, run_id, layer)
etf_mins_staging_path(staging_root, operation_id, layer, freq, partition_key)
```

所有 helper 必须校验 hash、run/operation id、频率和 ISO 日期，禁止 `/`、`..` 和未登记频率。

### 7.2 Staging 与报告

候选只能位于：

```text
/Volumes/datasource/data_lake_staging/etf_basic/run_id=<run_id>/...
/Volumes/datasource/data_lake_staging/etf_mins/operation_id=<operation_id>/...
```

Bootstrap 的 frozen plan、checkpoint、候选文件清单、`finalized_raw_manifest.parquet`、`raw_final_report.json`、N3 observation/decision、`silver_work_manifest.parquet`、`finalized_silver_manifest.parquet` 和 `physical_final_report.json` 都留在对应 operation 目录。它们不是正式 asset，不得被其它数据集当作 Lake 事实源。

路径用途必须分开：P0 的探索性有界样本/profile 报告可以写 `/private/tmp`，因为它不被后续写入入口消费；P6 开始的正式 frozen plan，以及任何会被 raw-apply、raw-observe、raw-decide、silver-apply、partitions 或 events 消费的报告，必须位于 `/Volumes/datasource/data_lake_staging/etf_mins/operation_id=<operation_id>/`。正式 plan CLI 的 `--report-path` 必须校验这个边界，不能默认为 `/private/tmp`。事件补录验收完成前不自动清理 operation 目录。成功日常 run 只清理自己明确创建的候选文件和空目录，失败候选保留路径并在 metadata 中给出人工处理说明。

---

## 8. Basic 内容 hash 与不可变版本

### 8.1 Raw snapshot hash

算法只服务 DG Raw 的 content-addressed 版本，必须从写入 staging 后按 Raw schema 回读的逻辑内容计算，不依赖 Prod hash：

1. 只取 14 个业务字段。
2. 按 `ts_code` 升序排列。
3. 每行编码为按字段顺序排列的 JSON array。
4. `None -> null`；所有 `VARCHAR`（包括 `setup_date/list_date`）使用 Parquet 回读原值；`mgt_fee DOUBLE` 使用回读后 IEEE-754 值的 `float.hex()` 规范字符串，避免十进制格式和 Prod `DECIMAL` 语义影响 DG hash。
5. `json.dumps(..., ensure_ascii=False, separators=(",", ":"))`。
6. 对 UTF-8 bytes 计算 SHA-256。

`snapshot_id` 就是该 64 位小写 hash。不得用 run id、日期或抓取时间冒充内容版本，也不得把 Prod 兼容 hash 当作 DG 路径身份。若专项审计需要跨系统核对，可另算兼容 hash，但不得写入 path、run key、run config 或 completion identity。

### 8.2 Silver content hash

Silver 使用同一字段顺序和排序规则，但 `DATE` 编码为 ISO `YYYY-MM-DD`，`DECIMAL` 使用规范十进制字符串。Silver 路径仍使用 Raw `snapshot_id`，另外在 metadata 中记录 `silver_content_hash`。

### 8.3 同内容复用与冲突

- 正式目标不存在：候选全部通过校验后 `os.replace()`。
- 目标已存在且可复算出相同 hash：复用，不改文件。
- 目标已存在但 schema、行数或 hash 不同：`etf_basic_snapshot_conflict`，停止。
- 不建 `current` 文件，不扫描目录名猜最新版本。

“latest-only 版本”同时读取 Dagster 最新 Raw 与最新 Silver materialization，要求各自 blocking checks 精确绑定且通过，并要求 Silver 的 `raw_snapshot_hash` 等于最新 Raw hash；Raw/Silver 各自的 `observed_at` 都必须与本次 `eligibility_as_of` 同属上海自然日。任一层失败、两层内容未对齐或任一层不新鲜时立即 fail-closed，绝不向前搜索旧成功版本。相同内容可以复用同一物理文件，但 Basic Raw 仍必须完成当天实际源请求并产生当天 materialization。分钟任务也不得通过 `max(snapshot_id)`、目录 mtime 或文件创建时间选版本。

---

## 9. ETF Basic Raw 写入

### 9.1 请求合同

正式请求：

```python
api_name = "etf_basic"
business_params = {}
fields = ETF_BASIC_SOURCE_COLUMNS
limit = 5_000
offset = 0, 5_000, ...
```

不允许暴露 `ts_code/index_code/list_date/list_status/exchange/mgr` 为 Dagster config 或运营输入。

当前只读实测（2026-08-29）：无业务参数默认字段和显式 14 字段均返回 1,829 行；状态分布 `L=1658/P=44/D=127`，后缀 `SH=1033/SZ=793/OF=3`。这些只是本次观测，不是代码阈值。

本地源文档声明单页上限 5,000 且支持 `limit/offset`；当前 `tushareMcp` 包装没有暴露这两个参数，因此 P0 已用实际 `TushareResource` 完成受控 `limit=5000, offset=0/5000` 边界验证：第一页返回 1,829 行，第二个 offset 返回 0 行，字段顺序一致且没有重复 `ts_code`。ETF Basic 原样复用现有 full-file helper，按短页结束，不修改 helper，不增加 ETF 专属页数/行数熔断，也不得在 ETF asset 中复制 `_fetch_all_pages`。正常分页、第二页请求失败、跨页重复和列漂移在 P2 随 Basic Raw 实现测试。

### 9.2 Writer 顺序

```text
validate lake/staging roots are same filesystem
-> fetch all pages to run-scoped staging
-> exact columns / non-empty / source count validation
-> key/status/suffix/exchange validation
-> re-read staging with Raw schema
-> compute and recompute raw_snapshot_hash from that same read-back contract
-> compare immutable target
-> os.replace or reuse
-> emit materialization metadata
```

Basic 每页最多 5,000 行，使用现有 helper 继续请求直到遇到短页。当前真实规模为 1,829 行，因此允许 Python 保存这份小型 API 返回和构造参数；正式 Parquet 写入仍使用现有 DuckDB helper。任一页失败、空结果、重复 `ts_code`、未知状态/后缀或行数不一致都不能发布新版本，也不能触碰既有版本。不设置没有现实依据的 ETF 专属最大页数或最大源行数。

### 9.3 Raw materialization metadata

至少包含：

```text
dagster/uri
dagster/row_count
goldenshare/observed_columns
goldenshare/source_row_count
goldenshare/raw_snapshot_hash
goldenshare/observed_at
goldenshare/api_name = etf_basic
goldenshare/business_params = {}
goldenshare/fields
goldenshare/page_limit
goldenshare/page_count
goldenshare/status_counts
goldenshare/suffix_counts
goldenshare/list_date_null_counts
goldenshare/write_mode = write_new | reuse_existing
```

新增 metadata key 必须通过现有 `build_materialization_metadata` 命名空间和静态治理门禁，禁止裸 key。

---

## 10. ETF Basic Silver 写入

### 10.1 输入引用

Silver run 必须冻结一个 `EtfBasicRawSnapshotReference`：

```text
raw_snapshot_hash
raw_uri
raw_observed_at
reference_fingerprint
```

Sensor 只检查 Dagster 最新 Raw materialization，并在内部用其 storage id 确认 checks 精确绑定；序列化到 run config 的 reference 只含上面这些稳定内容字段。Asset 开始时重新校验 uri、文件 hash 和 reference fingerprint。运行过程中即使新 Raw 版本出现，本次 Silver 仍只消费已冻结版本。

### 10.2 Silver SQL

```sql
SELECT
  ts_code,
  csname,
  extname,
  cname,
  index_code,
  index_name,
  try_strptime(setup_date, '%Y%m%d')::DATE AS setup_date,
  try_strptime(list_date, '%Y%m%d')::DATE AS list_date,
  list_status,
  exchange,
  mgr_name,
  custod_name,
  CAST(mgt_fee AS DECIMAL(12, 6)) AS mgt_fee,
  etf_type
FROM read_parquet(<frozen_raw_path>, hive_partitioning=false)
WHERE ends_with(ts_code, '.SH') OR ends_with(ts_code, '.SZ')
ORDER BY ts_code
```

若源日期非空但转换为 `NULL`，或数值无法转成 `DECIMAL(12,6)`，整个版本失败。不得把转换失败行丢掉。

### 10.3 Silver 对账

必须用 DuckDB 集合 SQL证明：

- Silver code set 精确等于 Raw `.SH/.SZ` code set。
- `filtered_out_count` 精确等于 Raw 非 `.SH/.SZ` 行数。
- 除允许的日期/数值类型标准化外，14 字段值等价。
- `EXCEPT ALL` 两个方向都为零。
- `silver_content_hash` 回读可复算。

### 10.4 Silver materialization metadata

至少包含：

```text
dagster/uri
dagster/row_count
goldenshare/observed_columns
goldenshare/raw_uri
goldenshare/raw_snapshot_hash
goldenshare/silver_content_hash
goldenshare/raw_observed_at
goldenshare/observed_at
goldenshare/filtered_out_count
goldenshare/status_counts
goldenshare/suffix_counts
goldenshare/write_mode = write_new | reuse_existing
```

metadata 不保存 Dagster storage id。check selector 可以在一次有界状态读取中临时使用 storage id 做精确绑定，但不得把它传进正式 run config、upstream batch id 或 completion identity。

---

## 11. 最新 Basic 的 fail-closed 冻结合同

新增 `select_latest_etf_basic_snapshot_reference(...)`，只检查两层各自最新 materialization，不按“ready”向前搜索旧版本；实现只做有界 Dagster 状态读取和两个单文件校验。

输入：

```text
DagsterInstance
eligibility_as_of            # Asia/Shanghai 的任务启动日期
required_freshness_date      # 等于 eligibility_as_of
```

输出 `EtfBasicSilverSnapshotReference`：

```text
raw_snapshot_hash
silver_content_hash
raw_uri
silver_uri
raw_observed_at
silver_observed_at
eligibility_as_of
requestable_code_count
requestable_code_hash
reference_fingerprint
```

算法：

1. 分别有界读取 `raw_tushare_etf_basic` 和 `silver_etf_basic` 的最新一条 materialization；不得扫描并回退到更早成功版本。
2. 要求最新 Raw 与最新 Silver 各自的上海本地 `observed_at` 都与 `eligibility_as_of` 同日。相同内容的 Raw 仍必须有当天实际源请求产生的最新 materialization，不能靠当天重做 Silver 给旧 Raw 续 freshness。
3. selector 内部使用两条最新 materialization 的 storage id，分别要求 Basic Raw 与 Silver blocking checks 精确绑定各自最新 materialization且全部通过。storage id 只在本次有界状态读取中使用，不进入输出 reference。
4. 要求最新 Silver metadata 的 `raw_snapshot_hash` 等于最新 Raw metadata 的 `raw_snapshot_hash`。若最新 Raw 内容已经变化而 Silver 尚未物化同一内容，立即 fail-closed；相同内容的再次 Raw materialization 因 hash 相等仍视为同一快照。
5. 分别回读最新 Raw 和 Silver 文件，复算 Raw/Silver hash，并要求路径绑定同一 `snapshot_id`。
6. 用第 12 节条件计算 requestable targets 和 hash。
7. 构造不可变 reference；后续 run config 只传 reference，不传完整代码数组。

完整代码集合只在 Asset/Bootstrap 内从冻结文件重新计算，不写 cursor、run key 或 Dagster metadata。metadata 只记录 count、hash 和最多 20 个异常样本。

---

## 12. 当前可请求集合与历史日期应覆盖集合

### 12.1 当前可请求集合

对冻结 Silver：

```sql
SELECT ts_code, list_date, exchange
FROM read_parquet(<frozen_silver>, hive_partitioning=false)
WHERE list_status = 'L'
  AND list_date IS NOT NULL
  AND list_date <= CAST(<eligibility_as_of> AS DATE)
  AND (
       (ends_with(ts_code, '.SH') AND exchange = 'SH')
    OR (ends_with(ts_code, '.SZ') AND exchange = 'SZ')
  )
ORDER BY ts_code
```

`requestable_code_hash` 复刻 Prod 的 target hash：按 `ts_code` 排序，每项只含 `ts_code/list_date/exchange`，使用 `sort_keys=True` 的紧凑 JSON 计算 SHA-256。

### 12.2 历史交易日 D 的 expected 集合

```text
expected(D) = requestable_at_task_start WHERE list_date <= D
```

不根据 D 查历史 Basic，也不根据今天的退市状态删除正式历史文件。

### 12.3 六类统计

每个日期/频率候选必须输出：

| 类别 | 精确定义 | 默认处理 |
| --- | --- | --- |
| `expected` | 当前 requestable 且 `list_date <= D` | 应覆盖 |
| `present` | 候选文件实际 distinct `ts_code` | 与各类做集合对账 |
| `missing` | `expected - present` | 允许原样记录到 Raw 审计；N3 关闭前不得进入 Silver |
| `known_non_required` | 代码在最新 Silver，但不属于 expected；包括 D/P、空上市日、未来上市或 D 早于上市日 | 不要求出现；若实际出现，保留并报告，不静默删除 |
| `retained_legacy` | 代码不在最新 Silver，但在本次执行前同一正式目标文件中已经存在 | 只允许随语义相同的旧文件复用；不得借新候选新增或改写 |
| `unexplained_new` | 代码不在最新 Silver，且同一正式目标文件此前不存在该代码 | 阻断提升，人工解释 |

这里把 `retained_legacy` 限定到“同一目标正式文件在执行前已经存在”的事实，避免为判断一个日常候选而全扫所有历史文件。若目标文件不存在，Basic 无法识别的候选代码一律是 `unexplained_new`。

---

## 13. Prod DB 只读合同

### 13.1 Allowlist

```text
raw_tushare.etf_minute_bar
```

禁止读取：

```text
任何 ops.* 表
core_serving.etf_basic
任何未列出的 raw/core/ops 表
```

ETF 分钟链不修改 `lake_console/AGENTS.md` 的 Prod allowlist，也不创建 `etf_mins_task_run.py`。当前股票分钟确实是“成功 TaskRun + Prod Raw 五频代码物理覆盖”双门禁；ETF 这里只复用后半段物理覆盖检查，因为 TaskRun 是执行状态，不是数据完整性证明。

### 13.2 明细 SQL

`defs/prod_db/etf_mins.py` 集中定义表、字段和两层 SQL builder。`postgres_query` 的远端 SQL 不能使用 psycopg 的 `%s` 占位符；它必须先校验频率属于白名单、起止时间是规范 ISO 时间且组成半开区间，再由专用 PostgreSQL literal helper 生成下列纯字符串：

```sql
SELECT
  ts_code, freq, trade_time, open, close, high, low,
  vol, amount, vwap, exchange
FROM raw_tushare.etf_minute_bar
WHERE freq = <validated_and_quoted_source_freq>
  AND trade_time >= TIMESTAMP <validated_and_quoted_start_datetime>
  AND trade_time < TIMESTAMP <validated_and_quoted_end_datetime>
ORDER BY ts_code, trade_time
```

第二层 `build_prod_etf_mins_duckdb_source_sql(...)` 只把上面的已验证远端 SQL 包进：

```sql
SELECT <11 explicit columns>
FROM postgres_query(<attached_database_literal>, <remote_query_literal>)
```

禁止把操作者原始字符串直接插值进 SQL。测试必须分别覆盖允许频率、非法频率、非法日期、反引号/引号注入样本和半开区间。

时间窗口为目标日 `[00:00:00, next day 00:00:00)`。SQL 中禁止出现：

- `SELECT *`
- Basic/Serving join
- `ts_code IN/ANY`
- `api_name/fetched_at/raw_payload`
- 任意写语句、DDL 或锁表语句

DuckDB 直接使用现有 `ProdPostgresResource.duckdb_connection_string()` 并以 `TYPE POSTGRES, READ_ONLY` attach，与 `stk_mins` 保持同一资源合同。conninfo 只在内存中的 attach 语句使用，不进入远端查询、日志、异常文本、run config 或 metadata；测试用脱敏 fake conninfo 验证，不快照真实凭据。ETF 不新增专用 conninfo parser 或 timeout 注入 helper。

### 13.3 Prod Raw 五频代码物理覆盖

`defs/prod_db/etf_mins.py` 只实现一套有界 batch coverage evaluator，日常用单日期模式，Bootstrap 水位用最多 10 个日期的模式。输入是冻结 Basic 的 `requestable targets(ts_code, list_date)`、1 到 10 个 SSE 开市日和五个源频率；SQL 用参数化 `unnest` 建立日期、requestable target 和频率关系，按 `list_date <= trade_date` 形成每个日期自己的 `expected(D) × freq`，再对 `raw_tushare.etf_minute_bar` 用主键前缀条件做 `EXISTS ... LIMIT 1`。单次查询按 `trade_date + freq` 返回 expected/present/missing 数量和每组最多 20 个缺失代码，不能返回分钟明细。禁止在 Python 或 SQL 调用层展开为“日期 × 频率”多次查询。

coverage/watermark 走 `ProdPostgresResource.connect_readonly_transaction()`，数组、日期和样本上限全部使用绑定参数，结束无论成功失败都 rollback。它与第 13.2 节的 DuckDB 明细 attach 是两种明确分开的执行策略，不能把 `%s` 参数合同误套到 `postgres_query` 远端字符串，也不能为了统一形式增加重复查询。P0 只测量并记录两条现有连接路径的真实耗时；若确需新增超时能力，另按共享 resource 配置评审，不在 ETF 模块内改写连接串。

这个 probe 的边界必须说清楚：

- 它只证明“当前 Basic 要求检查的每个代码，在目标日五个频率都至少存在一行”。
- 它不证明价格正确、每个频率 bar 数正确或日内没有空洞；这些属于 Raw 落湖后的 N3。
- 日常 Sensor 只有在五频全部无缺代码时才发起 Raw run，避免在 Prod 仍在写时过早固化一个残缺的不可变文件。
- 历史 Bootstrap 允许把缺代码或缺频率的物理事实原样落 Raw，再由 N3A 统一观察；不得把这条日常调度策略误写成 Raw 字段合同。

### 13.4 Sensor coverage reference 与单次导出合同

日常 Sensor 在提交 Raw Job 前只执行一次五频 probe，并冻结 `EtfMinsProdCoverageReference`：

```text
trade_date
basic_reference_fingerprint
expected_code_count / expected_code_hash
五频 expected/present/missing counts
coverage_observed_at
coverage_fingerprint
```

Raw asset 开始时只校验 reference 的日期、Basic reference fingerprint、expected code count/hash 和五频均为 `missing=0`，并重新回读 Basic 文件确认冻结 reference 未变。它不再请求 Prod coverage，也不在导出前后重复查询同一明细 scope。

随后每个日常 Raw asset 只执行一条单日单频明细查询；Bootstrap raw-apply 每个最多 20 个交易日的单频批次也只执行一条明细查询。实际导出 relation 在同一个 DuckDB connection 内完成 source row count、字段、日期/频率、主键、代码集合、exchange 和 staging 回读对账，不再增加第二遍 Prod fingerprint。该策略与当前 `stk_mins` writer 的“一次明细导出后本地校验”一致，同时去掉股票链在每个 Raw asset 内重复 coverage 的额外查询。

---

## 14. 分钟 Raw writer

### 14.1 Run config

日常五个 Raw assets 都接收同一形状的 `EtfMinsRawConfig`：

```text
basic_snapshot_reference
prod_coverage_reference
```

`prod_coverage_reference` 只证明 Sensor 当时为何允许启动，不代表分钟网格或字段值已经验收。

分区由 `context.partition_key` 提供，频率由 asset definition 固定，source method 也是定义常量，三者都不进入 config。完整 Basic 代码列表和 Prod SQL 也不进入 config。

### 14.2 单日单频写入顺序

```text
validate partition/frequency/config fingerprints
-> assert lake and staging roots available and same filesystem
-> revalidate frozen Basic reference; validate the carried Sensor coverage reference without querying Prod
-> build explicit-column Prod SQL
-> one DuckDB read-only postgres_query
-> COPY ordered rows to run-scoped staging parquet
-> re-read staging with hive_partitioning=false
-> stable transport/schema/date/freq/key/Basic identity validation
-> Basic request-scope set comparison
-> compare existing formal target if any
-> os.replace new target or reuse equivalent target
-> emit MaterializeResult
```

Python 只做参数、路径、少量计数和样本汇总；分钟明细的读取、join、差集、聚合、排序和 Parquet 写入全部由 DuckDB SQL 完成。

### 14.3 候选关系校验

一个 DuckDB connection 内建立：

```text
basic_all
requestable_targets
expected_targets_for_date
candidate_rows
candidate_codes
existing_target_rows（仅目标已存在时）
```

至少聚合下列字段。它们都进入 Raw metadata/audit 输入，但只有稳定门禁字段参与首次 Raw 提升：

```text
source_row_count
candidate_row_count
distinct_code_count
null_key_count
duplicate_key_count
date_mismatch_count
freq_mismatch_count
exchange_mismatch_count
invalid_ohlc_count
invalid_volume_amount_count
invalid_vwap_count
off_session_time_count
expected_count / present_count / missing_count
known_non_required_present_count
retained_legacy_count
unexplained_new_count
```

每类样本最多 20 个，稳定排序。禁止 `fetchall()` 拉回明细。

首次 Raw 提升的稳定门禁固定为：单次 source relation 与 staging 行数一致、Parquet 可回读、11 字段与物理类型正确、路径/日期/频率一致、主键非空且唯一、Basic reference 可复算、代码/源 `exchange` 按 P0 冻结映射能够解释，以及 `unexplained_new_count=0`。不通过第二次 Prod 查询证明第一次查询；传输正确性由同一 relation 的 source/staging/Raw 对账证明。

日常 Raw asset 由 Sensor coverage 保证启动时五频各代码至少存在一行，因此单频明细返回零行或缺失 expected code 时停止，不生成零行文件。历史 Bootstrap 不使用这条日常启动门禁：对 frozen plan 中每个 `trade_date + freq`，即使源 relation 对该日为零行，也必须生成一份具有完整 11 字段 schema 的显式零行 Raw Parquet，记录 `source_row_count=0/present_count=0/missing_count=expected_count`，再交给 N3A 分类。

`invalid_ohlc_count`、`invalid_volume_amount_count`、`invalid_vwap_count`、`off_session_time_count`、跨频率缺失、日内网格断点和边界点差异只作为 N3 输入，不参与历史 Raw 提升；历史 `missing_count` 和零行也同样进入 N3。日常链只有一个额外的一致性门禁：候选若与本次已经冻结为全绿的 Sensor coverage reference 矛盾，出现零行或 expected 缺失，立即停止且不重查 Prod。换句话说，Raw 前不把价格、成交或网格规则提前写死；日常覆盖引用与实际候选自相矛盾属于运行稳定性失败，数据值和分钟序列是否能进入 Silver 仍由 N3 决定。

### 14.4 N3A 本地 Raw 观察与 N3B 准入决策

N3 只读正式 Raw 和冻结的 Basic/交易日历，不对 Prod 做全量统计，不修改 Raw，不写 Silver，也不写 Dagster event。它必须拆成两个入口，不能在第一次看数据时顺手把规则生效：

```python
def observe_etf_mins_raw(
    *,
    lake_root: Path,
    duckdb: DuckDBResource,
    raw_bootstrap_report_path: Path,
    output_dir: Path,
) -> EtfMinsRawObservationResult: ...

def decide_etf_mins_raw(
    *,
    observation_summary_path: Path,
    approved_policy_version: str,
    output_dir: Path,
) -> EtfMinsRawDecisionResult: ...
```

N3A 是“先把事实摊开”，不能凭股票或指数经验先写死 ETF expected time grid。它生成实测 profile：

```text
每个频率实际 distinct clock time
每个 clock time 覆盖的 code-day 数和比例
每个 code/date/freq 的 row_count、min/max time、distinct time count
按年份、交易所和频率的分布变化
整日零行、零成交 bar、边界点的出现率
```

然后只做问题分类和计数：

- 整日五频全空
- 只有部分原生频率为空
- 某频率有数据但日内中间断点
- 只缺集合竞价或收盘边界点
- 源端合法零成交 bar

同时完成 Basic 六类集合、schema、主键、数值域和 exchange 对账。所有 SQL 使用列投影、分区裁剪和集合化聚合；建议按 `freq + year/date batch` 扫描，不在 Python 中逐文件或逐代码计算。

N3A 输出全部放在本次 `/Volumes/datasource/data_lake_staging/etf_mins/operation_id=<operation_id>/raw-observe/`：

```text
raw_file_manifest.parquet
raw_code_day_freq_profile.parquet
raw_grid_profile.parquet
raw_domain_profile.parquet
raw_issue_details.parquet
raw_partition_observation_manifest.parquet
raw_observation_summary.json
proposed_policy.json
```

所有 Parquet 都必须带 `schema_version`，固定粒度和主键如下：

| 文件 | 一行代表什么 | 业务主键/排序 |
| --- | --- | --- |
| `raw_file_manifest` | 一个 frozen `trade_date + freq` Raw 文件，包括显式零行文件 | `trade_date, source_freq`；记录 path/hash/size/row_count/Basic hash |
| `raw_code_day_freq_profile` | 一个 `ts_code + trade_date + freq` 的实际分钟分布 | `ts_code, trade_date, source_freq`；记录 row/distinct time/min/max 和数值域计数 |
| `raw_grid_profile` | 一个 `freq + clock_time` 的全范围覆盖统计 | `source_freq, clock_time`；记录 code-day count/ratio 和首尾日期 |
| `raw_domain_profile` | 一个 `trade_date + freq` 的字段与数值域汇总 | `trade_date, source_freq`；记录 null、OHLC、成交、时间边界计数 |
| `raw_issue_details` | 一个 `trade_date + freq + reason_code` 的聚合问题与有界样本 | `trade_date, source_freq, reason_code`；`issue_count` + 最多 20 个稳定样本，不逐缺失 bar 展开 |
| `raw_partition_observation_manifest` | 一个 Raw `trade_date + freq` 的完整客观观察 | `trade_date, source_freq`；记录文件/Basic hash、单频与五频联合问题计数，不含 decision |

`raw_issue_details` 的行数上限为 `target_file_count × registered_reason_code_count`，绝对上限 200,000 行、256 MiB；超过任一上限时 N3A 停止并要求缩小 frozen plan，禁止静默截断。`raw_observation_summary.json`、`proposed_policy.json`、decision manifest 和 final report 也必须带 `schema_version`、输入 manifest hash 和自身内容 hash。

`raw_observation_summary` 只回答“看见了什么”，例如某分区有多少代码、各有多少时间点、哪些地方缺 bar、多少行价格为空或 OHLC 关系异常。`proposed_policy` 回答“根据这些事实，建议以后怎么判”，例如建议把“整日五频全空”设为阻断、把某种稳定存在的边界点差异设为 WARN。它只是建议，不产生 `green/warn/blocked`，也不产生 `silver_eligible`。

本文所说“blocking/WARN policy 尚未确认”，精确指 N3A 报告已经生成并交给管理员、但管理员尚未明确批准 N3B 规则的历史阶段。这个阶段 Raw 文件保留，所有分区状态都是 `unclassified`；不能把建议规则当成正式口径。该门禁已于 2026-08-31 由 `etf_mins_gap_policy_v1` 和随后生成的正式 `raw-decide` 产物共同关闭。

管理员确认后才进入 N3B：把批准的 issue→decision 映射、阈值和例外冻结为有版本的代码合同与正反测试，再由 `decide_etf_mins_raw` 生成：

```text
approved_policy_version
raw_partition_decision_manifest.parquet
raw_decision_summary.json
```

`raw_partition_decision_manifest` 每个 `trade_date + freq` 一行，至少包含 Raw path/hash、Basic hash、policy version、所有问题计数、`decision=green|warn|blocked`、`silver_eligible` 和 reason codes。N3B 只解释观察结果，不重扫 Prod，不改 Raw。明细样本另存 Parquet，JSON 只保留聚合和每类最多 20 个样本。

只有发现异常且需要区分“导出损坏还是 Prod 原始事实”时，审计报告才允许生成明确的 `trade_date + freq + ts_code` 回查清单；回查使用既有只读 allowlist 和半开时间窗口，不得自动扩成 Prod 全量扫描。

N3B policy 冻结前，Raw 物理文件可以存在，文件/身份事实也可以在最终报告中验收，但不能宣称 Raw ready；Silver writer、历史 green check event 和 P10 日常 Sensors 必须 fail closed。policy 冻结后，单个分区的 blocked decision 不回滚 Raw 文件，但正式 `bar_domain` check 失败，日常 Raw/Silver 连续性都停在该日。不能先用一个宽泛 `quality_check` 掩盖未拍板语义。

N3B policy 冻结后，日常链不再运行整套历史 profile，而是调用同一规则合同的日常 evaluator：

```python
def evaluate_etf_mins_raw_bar_domain(
    *,
    partition_key: str,
    approved_policy_version: str,
    duckdb: DuckDBResource,
) -> EtfMinsRawBarDomainResult: ...
```

执行合同固定为：

1. 一个 evaluator、一个 DuckDB connection 集中读取同日五个文件；按规则需要可发少量集合 SQL，但不能由五个 check 各自重扫一遍。
2. 一个共享 `@multi_asset_check` 或行为等价实现发出五个 `bar_domain` evaluations，不新增 asset、reference、manifest 或状态表，也不把大 observation 塞进 Dagster event。
3. `green` 和 policy 明确允许的 `warn` 令对应 check `passed=True`；`blocked` 令 check `passed=False`。每条 check 都记录当前 Raw file hash、policy version、decision、reason codes、计数和最多 20 个样本。
4. 五个 `bar_domain` specs 与其它 Raw checks 一样设置 `blocking=True`。check 失败不删除、不回滚 Raw 文件，但正式 Raw readiness 失败。
5. check event 写入失败不回滚 Raw 文件，也不改变 Lake 上可复算的质量事实；本次 run 记为观测失败，修复后可只重跑正式 checks，不重新导出 Prod 或覆盖 Raw。Sensor 仍以同一纯规则重算 Lake readiness，不把 event 缺口伪装成数据失败。

因此日常 Raw 只有一个 ready 合同：

```text
raw_ready
  = 当前五频 Raw 文件存在
  + file_contract passed
  + request_scope passed
  + 当前 policy 的 bar_domain passed
```

`request_scope` 需要每个 Raw 分区生成时已冻结的 Basic reference，而该引用只在 Raw materialization metadata 中，不在 11 字段 Parquet 内。因此 P10 允许先按五个 Raw asset 各执行一次有界 materialization metadata 批量读取，恢复最近 10 日最多 50 个 Raw 分区的冻结引用。随后 `batch_etf_mins_raw_lake_readiness(...)` 在一个 DuckDB connection 中批量复刻三项 check 语义；它只消费已恢复的小型 evidence，自身不读 Dagster instance。这段分钟连续性不读分钟 check history、不按日查询、不用当前 Basic 替换原分区引用，也不新增 sidecar、状态表或 `current` 指针。Raw 与 Silver Sensor 都消费这份结果；Silver Sensor 再叠加 Silver 自身 readiness。不再建立第二套 Silver 准入状态或引用。

### 14.5 目标文件冲突

- 目标不存在：校验通过后新增。
- 目标存在：DuckDB 用两个方向 `EXCEPT ALL` 比较 11 字段；完全相同则复用。
- 目标存在但内容不同：`etf_mins_target_conflict`，停止，不覆盖。
- 即使新候选“看起来更完整”，也不能在日常或 Bootstrap 中自动替换旧文件。

这就是 N5 的代码级表达。

### 14.6 Raw materialization metadata

每个 Raw asset 必须返回以下稳定字段；样本字段仍受 20 条上限约束：

```text
dagster/uri
dagster/row_count
goldenshare/observed_columns
goldenshare/partition_key
goldenshare/source_freq
goldenshare/source_method = prod_db_readonly
goldenshare/source_row_count / code_count
goldenshare/query_count = 1 / elapsed_ms
goldenshare/basic_raw_snapshot_hash
goldenshare/basic_silver_content_hash
goldenshare/basic_raw_observed_at
goldenshare/basic_silver_observed_at
goldenshare/basic_reference_fingerprint
goldenshare/eligibility_as_of
goldenshare/requestable_code_count / requestable_code_hash
goldenshare/prod_coverage_reference_fingerprint
goldenshare/expected/present/missing/known_non_required_present/retained_legacy/unexplained_new counts
goldenshare/file_sha256
goldenshare/write_disposition = added | reused
```

`reused` 也必须返回当前正式文件的 SHA-256 和行数；不得把候选文件 hash 冒充正式文件 hash。

---

## 15. 分钟 Silver writer

### 15.1 准入条件

Silver 只接受同日五频 Raw 三项 blocking checks 全部通过的分区。准入不放进 Silver writer 的自定义 guard：正式 `silver_etf_mins_update_job` 在同一 run 中先选择并执行五个 Raw assets 的全部 checks，再执行五个 Silver assets/checks。当前 Dagster 1.13.18 的最小定义验证已经确认：Raw writer 不在该 job selection 中；任一 Raw blocking check 失败时，下游 Silver step 不执行，全部通过时才继续。

Silver writer 只读取 `context.partition_key` 对应的 Raw 文件并完成本层确定性的类型表达、候选校验、等价复用或冲突停止。不得用额外 run config、操作者传入的 `passed=true`、第二套准入引用或 writer 内重复质量判断代替正式 Raw checks。

### 15.2 SQL

```sql
SELECT
  CAST(ts_code AS VARCHAR) AS ts_code,
  CAST(freq AS VARCHAR) AS freq,
  CAST(trade_time AS TIMESTAMP) AS trade_time,
  CAST(open AS DOUBLE) AS open,
  CAST(close AS DOUBLE) AS close,
  CAST(high AS DOUBLE) AS high,
  CAST(low AS DOUBLE) AS low,
  CAST(vol AS BIGINT) AS vol,
  CAST(amount AS DOUBLE) AS amount,
  CAST(vwap AS DOUBLE) AS vwap,
  CAST(exchange AS VARCHAR) AS exchange
FROM read_parquet(<raw_path>, hive_partitioning=false)
ORDER BY ts_code, trade_time
```

不允许 `WHERE` 删除行，不允许填空、去重、舍入、重新计算或跨频率 fallback。

### 15.3 Raw/Silver 等价性

发布前和正式 check 都必须验证：

- 行数相等。
- `(ts_code, freq, trade_time)` 主键集合相等。
- 11 字段两个方向 `EXCEPT ALL` 均为零。
- 路径日期和频率一致。

目标存在的处理与 Raw 相同：完全等价复用，内容冲突停止，不自动覆盖。

### 15.4 Silver materialization metadata

Silver 使用 `build_materialization_metadata(...)` 返回 `dagster/uri`、`dagster/row_count`、`goldenshare/observed_columns`，并在 `goldenshare/*` 下记录 `partition_key/source_freq/code_count/raw_uri/raw_sha256/silver_sha256/write_disposition`、`basic_raw_snapshot_hash/basic_silver_content_hash/basic_raw_observed_at/basic_silver_observed_at/basic_reference_fingerprint/eligibility_as_of/requestable_code_hash`，以及 `gap_policy_version/bar_domain_decision/bar_domain_reason_codes`。Basic lineage、Raw URI/hash 和 requestable 事实从目标分区最新 Raw materialization 的有界 metadata 读取并以正式文件复算；policy version、decision 和 reason codes 从本次正式 Silver job 已执行、且通过 `target_materialization_data.storage_id` 精确绑定同一 Raw materialization 的 `bar_domain` check evaluation 读取。Silver writer 不重新执行 N3 规则，也不从“今天最新 Basic”拼装历史引用；Raw metadata 缺失、check 未通过或未绑定同一 materialization、Raw 文件 hash 漂移、policy version 不可解释时全部停止。storage id 只用于运行时内部绑定验证，不写入 Silver metadata。

---

## 16. Asset Checks

### 16.1 Basic checks

全部 `blocking=True`，无 Dagster partition：

```text
raw_tushare_etf_basic_source_contract_check
raw_tushare_etf_basic_key_domain_check
raw_tushare_etf_basic_content_hash_check

silver_etf_basic_source_filter_check
silver_etf_basic_key_domain_check
silver_etf_basic_content_hash_check
```

每个 check 只表达一个稳定质量属性，使用 `build_check_metadata`，返回可读 `summary/next_action/reason_code`、计数和有界样本。

### 16.2 分钟 Raw checks

每个五频 Raw asset 各三个 checks：

```text
raw_etf_mins_<freq>m_file_contract_check
raw_etf_mins_<freq>m_request_scope_check
raw_etf_mins_<freq>m_bar_domain_check
```

- `file_contract`：文件、11 字段、日期、频率、非空主键和唯一键。
- `request_scope`：冻结 Basic reference、代码/源 exchange 比较映射、六类集合统计和未解释代码；身份污染与 `unexplained_new` 稳定阻断，`missing` 只作为 N3 输入。
- `bar_domain`：在 N3B policy 冻结后统一判定价格空值、OHLC、成交量/额、分钟网格、内部空洞和时间边界；`blocked` 失败，获准 WARN 的分区通过但写清 reason code。五个 evaluation 必须由一个共享 `@multi_asset_check` 或行为等价的单次 evaluator 产生，在同一个 DuckDB connection 中读取同日五频，不能由五个 check 各自扫描，也不能依赖 op 的偶然执行顺序。

blocking 语义固定为：

```text
file_contract  blocking=True
request_scope  blocking=True
bar_domain     blocking=True
```

Catalog 的 Raw `blocking_check_names` 登记全部三类。Raw readiness helper 必须从同一纯规则/SQL 合同批量复刻它们，不能只检查文件存在和 row count。

### 16.3 分钟 Silver checks

每个五频 Silver asset 各两个 checks：

```text
silver_etf_mins_<freq>m_file_contract_check
silver_etf_mins_<freq>m_raw_equivalence_check
```

五频 Raw 的三类 checks 和所有 Silver checks 必须写：

```python
asset=<目标asset对象>
partitions_def=cn_a_etf_mins_trade_days
blocking=True
```

测试断言全部 check 的 definition、`AssetCheckEvaluation.partition` 和 check execution partition 都等于目标日期，并断言 Raw Catalog blocking list 精确登记三项 blocking checks。

### 16.4 写前安全门禁与正式 Check 的分工

正式 Raw 文件在提升前必须先执行稳定子集的纯 DuckDB validator。这是技术方案已经明确批准的候选提升安全边界，不是用 Asset 内部逻辑替代 Dagster Checks。

- 写前 validator：只阻断传输损坏、合同错误和 `unexplained_new` 身份污染，不对尚未冻结的 gap/grid 下结论；它属于 `CODING_STANDARDS.md` 明确允许的 candidate atomic-promotion integrity validator。
- N3A 观察：在本地 Raw 上批量执行完整覆盖、数值域和网格 profiling，只生成事实与建议。
- N3B 决策：管理员批准 policy 后生成 partition decision manifest；批准前所有 Raw 分区保持 `unclassified`。
- 正式 checks：三类 blocking checks 绑定 Raw materialization并共同定义 Raw readiness；`bar_domain` 复用已冻结 N3 policy。
- Lake readiness：用同一纯 helper/SQL 合同批量复刻三项 checks，供 Raw/Silver Sensors 使用，不读取 Dagster event history。
- Silver 正式 job：选择 Raw checks 后再运行 Silver，不在 writer 内重新发明质量规则或校验第二套 reference。
- 这些入口的共同字段、分类和 SQL contract 必须从同一 helper 派生，不能维护多套不同规则。

---

## 17. Jobs

Jobs 只做 selection：

```python
raw_etf_basic_update_job
  = asset(raw_tushare_etf_basic)
  + checks_for_assets(raw_tushare_etf_basic)

silver_etf_basic_update_job
  = asset(silver_etf_basic)
  + checks_for_assets(silver_etf_basic)

raw_etf_mins_update_job
  = assets(raw_etf_mins_1m ... raw_etf_mins_60m)
  + checks_for_assets(五个Raw)

silver_etf_mins_update_job
  = checks_for_assets(五个Raw)
  + assets(silver_etf_mins_1m ... silver_etf_mins_60m)
  + checks_for_assets(五个Silver)
```

两个分钟 Job 都显式使用 `executor_def=dg.in_process_executor`，与 `stk_mins` 五频 job 保持一致，避免五个 DuckDB writer/check 在同一分区内多进程争抢本机资源。分钟 Job selection 不包含 Basic assets，Silver Job 也不包含 Raw assets，只选择 Raw checks。Basic 是 `deps=["silver_etf_basic"]` 的 lineage/readiness 依赖，并由 Raw run config 中的冻结 reference 指向具体版本；分钟 Job 不顺手重跑 Basic。Raw checks 作为 Silver 的直接上游门禁在同一 run 内执行，任一 blocking failure 都阻止 Silver steps。

---

## 18. Sensors 与 readiness

### 18.1 通用规则

- 全部 `DefaultSensorStatus.STOPPED`。
- 每 tick 最多一个 `RunRequest`。
- 共享交易日分区登记和 ETF 基础信息先检查上海时间 19:00 窗口，ETF 分钟线先检查 21:00 窗口，再访问任何资源、Dagster 状态、DuckDB、Lake 文件或 Prod；窗口外轻量 skip，查询数和文件扫描数都必须为 0。`21:00` 只利用 Prod 通常约 `20:50` 完成 Tushare 同步的时间差，不替代一次正式 coverage；源端延迟时由后续 10 分钟 tick 重试。
- 日常回看最近 10 个 expected trade dates，一次只推进最早可行动日期。
- Cursor 使用 `build_sensor_cursor`，正常目标小于 2 KB，复杂错误也不得超过 8 KB。
- Cursor 不保存完整代码、完整文件清单、SQL 或 Basic 快照内容。
- Run key 使用统一 builder，不从 run key 解析 config。
- Raw lineage loader 按五个 Raw asset 各查一次 materialization，一个 tick 固定最多 5 次；这段分钟连续性检查不读分钟 check history、不按日查询。`batch_etf_mins_raw_lake_readiness(...)` 在一个 DuckDB connection 中批量复刻三项 Raw blocking checks；`batch_etf_mins_silver_lake_readiness(...)` 复刻两项 Silver checks。两个计算 helper 都不依赖 Dagster instance。Raw Sensor 选出新目标后调用的 latest-only Basic selector 仍按第 11 节有界读取两层 Basic materialization 和各自 3 项 checks；它不是分钟 continuity 的 check-history 扫描，也不能被省略。

### 18.2 `etf_mins_trade_day_sensor`

只读 `silver_trade_calendar` 的 SSE open dates，补注册 `cn_a_etf_mins_trade_days`。不读取 Prod、不请求 Tushare、不扫描分钟文件。停机后可补注册，仍每 tick 使用有界日期范围。

### 18.3 Basic Raw Sensor

目标是上海当天。决策：

1. 上海时间早于 `19:00`：在任何资源或状态访问前轻量 skip；次日 `00:00` 后重新关闭。
2. 当天 Raw ready：skip。
3. 当天已有 materialization 但 checks 失败：skip closed，人工处理。
4. 缺失或上次成功版本不是当天：提交 `raw_etf_basic_update_job`。

### 18.4 Basic Silver Sensor

只在当天 Raw ready 且当天 Silver 尚未 ready 时提交。Run config 写入冻结 Raw reference。Silver 已 materialized 但 checks 失败时不自动重跑。

### 18.5 分钟 Raw Sensor

读取顺序：

```text
window gate
-> expected dates + registered partitions
-> 五次有界 Raw materialization metadata 批量读取
-> 10日 Raw Lake batch readiness（三项 blocking checks）
-> select earliest actionable date
-> latest-only same-day Basic reference
-> one bounded Prod Raw five-frequency code-coverage probe
-> build one RunRequest for five Raw assets
```

Sensor 不读取 TaskRun，也不为 N3 对 Prod 做价格、网格或内部空洞预审计。它只用冻结 Basic 的 `expected(D)` 对 Prod Raw 做一次五频代码存在性检查；任一 expected code/freq 缺失都 skip，避免上游仍在写时启动。Raw asset 开始时只重新验证冻结 Basic，并校验 config 携带的 coverage reference 与该 Basic/日期一致；每频只做一次明细导出，再由本地候选完成范围校验，不重复 coverage 或 fingerprint 查询。文件存在但三项 Raw checks 任一失败时不得自动覆盖或越过该日；Basic 不新鲜、物理覆盖不全或全局 N3 policy 尚未冻结，都返回人能看懂的 SkipReason。

### 18.6 分钟 Silver Sensor

只读最近 10 日 Raw/Silver Lake readiness，不访问 Prod/Tushare，不读 check history。它先通过五次有界 Raw materialization metadata 批量读取恢复冻结 Basic reference，再调用 `batch_etf_mins_raw_lake_readiness(...)`；只有同日五频三项 Raw checks 的等价语义全部通过，才调用 Silver batch readiness 并提交该日正式 Silver job。最早日期 Raw 或 Silver not-ready 时停在该日，不越过。Silver job 本身再次运行 Raw checks，从而覆盖 Sensor 与 job 触发之间的文件变化或手工从正式 job 启动的情况。

### 18.7 建议 reason codes

```text
etf_basic_not_fresh
etf_basic_materialization_missing
etf_basic_checks_failed
etf_basic_reference_changed
prod_etf_mins_code_coverage_incomplete
prod_etf_mins_source_not_ready
prod_etf_mins_source_query_error
etf_mins_partition_not_registered
etf_mins_existing_file_check_failed
etf_mins_raw_bar_domain_failed
etf_mins_raw_policy_pending
etf_mins_raw_not_ready
etf_mins_request_scope_incomplete
etf_mins_unexplained_new_code
etf_mins_grid_policy_pending
etf_mins_target_conflict
```

---

## 19. Catalog 与 definition metadata

### 19.1 新 partition models

```text
full_file_raw_etf_basic_versioned
full_file_silver_etf_basic_versioned
trade_date_partition_raw_etf_mins
trade_date_partition_silver_etf_mins
```

Basic 两个模型仍属于 `FULL_FILE` family，但 path template 包含 `snapshot_id`，notes 明确“每次 materialization 指向一个不可变单文件版本”。分钟模型属于 `TRADE_DATE_PARTITION`，物理布局为每日期/频率一个文件。

### 19.2 Catalog entries

必须 registry-first 添加 12 条 `LakeAssetCatalogEntry`。下面字段不是示意值，编码时按表逐项落地：

| 资产族 | asset key / dataset | group / domain | source / contract | ingestion | write / event |
| --- | --- | --- | --- | --- | --- |
| Basic Raw | `raw_tushare_etf_basic` / `etf_basic` | `etf_basic` / `DataDomain.BASIC_DATA` | `SourceSystem.TUSHARE` / `DataContractSource.TUSHARE_RAW_CONTRACT` / `data_contract=source_mirror_versioned` | daily/default=`IngestionSource.TUSHARE_API`；无 bootstrap source | `SINGLE_FILE_ATOMIC_REPLACE` / `DAGSTER_RUN_ONLY` |
| Basic Silver | `silver_etf_basic` / `etf_basic` | `etf_basic` / `DataDomain.BASIC_DATA` | `SourceSystem.DERIVED` / `DataContractSource.DERIVED_CONTRACT` / `data_contract=sh_sz_full_status_etf_basic` | daily/default=`IngestionSource.DERIVED_FROM_ASSETS`；无 bootstrap source | `SINGLE_FILE_ATOMIC_REPLACE` / `DAGSTER_RUN_ONLY` |
| 分钟 Raw 五频 | `raw_etf_mins_{1,5,15,30,60}m` / `etf_mins` | `quote` / `DataDomain.QUOTE_DATA` | `SourceSystem.TUSHARE` / `DataContractSource.TUSHARE_RAW_CONTRACT` / `data_contract=source_mirror` | daily/default/bootstrap=`IngestionSource.PROD_DB_READONLY` | `PARTITION_FILE_ATOMIC_REPLACE` / `SUPPORTS_RUNLESS_EVENT_BACKFILL` |
| 分钟 Silver 五频 | `silver_etf_mins_{1,5,15,30,60}m` / `etf_mins` | `quote` / `DataDomain.QUOTE_DATA` | `SourceSystem.DERIVED` / `DataContractSource.DERIVED_CONTRACT` / `data_contract=audited_exact_copy` | daily/default/bootstrap=`IngestionSource.DERIVED_FROM_ASSETS` | `PARTITION_FILE_ATOMIC_REPLACE` / `SUPPORTS_RUNLESS_EVENT_BACKFILL` |

中文名称映射固定新增：

```text
etf_basic = ETF 基础信息
etf_mins  = ETF 历史分钟行情
```

Basic Raw 的 `source_api/source_doc` 固定为 `etf_basic` / `docs/sources/tushare/ETF专题/0385_ETF基础信息.md`；分钟 Raw 固定为 `etf_mins` / `docs/sources/tushare/ETF专题/0387_ETF历史分钟行情.md`。两个 Silver family 的 `source_api/source_doc` 均为 `None`，通过 upstream asset 表达来源。

Basic 的 `SINGLE_FILE_ATOMIC_REPLACE` 表示现有 writer 能力，不表示覆盖旧版本：path 含内容 hash，每个新 hash 都落到新文件；同 path 只有“完全等价复用/内容冲突停止”两种结果。分钟 notes 也必须补充 `add/reuse/conflict-stop` 语义。

分钟 Raw 要与当前 `raw_stk_mins_*` 的 catalog 口径一致：`SourceSystem.TUSHARE` 与 `DataContractSource.TUSHARE_RAW_CONTRACT` 表达数据血缘和字段合同，`IngestionSource.PROD_DB_READONLY` 表达这次 DG 的物理传输通道。notes 必须写清真实读取位置是 `prod-raw-db.raw_tushare.etf_minute_bar`。这既不能写成 `PROD_CORE_DB`，也不能误写成 DG 直接请求 Tushare 分钟接口。

每个分钟 Raw entry 的 `blocking_check_names` 精确登记对应 `file_contract_check`、`request_scope_check` 和 `bar_domain_check`。Catalog notes 与 performance contract 说明三项共同定义 Raw readiness，且 `bar_domain` 由同日五频共享 DuckDB evaluator 产生。静态测试同时证明三项都存在、都是 blocking、没有第四套准入状态。

### 19.3 Definition metadata

每个 asset 使用：

```text
build_asset_tags(layer=..., data_domain=...)
build_asset_definition_metadata(
  dataset_id=...,
  source_system=...,
  source_api=...,
  source_doc=...,
  data_contract=...,
  column_schema=...,
  path_template=...,
)
```

`dataset_id/source_system/source_api/source_doc/data_contract/column_schema/path_template` 必须与上表和第 6、7 节的合同逐项一致。Catalog、definition metadata、path helper、schema、blocking check names 和 partition model 必须由静态测试逐项对账，禁止资产装饰器再写一套不同口径。

### 19.4 人类可读 description 合同

所有 description 使用下面的中文正文，不写 P0/P1、迁移阶段、类名或 selection 技术细节。

| Definition | description 合同 |
| --- | --- |
| `raw_tushare_etf_basic` | 从 Tushare 保存无业务过滤的 ETF 基础信息完整快照，包含沪深场内和源端其它后缀/状态；供同版 Silver 和后续分钟范围校验追溯。 |
| `silver_etf_basic` | 把指定 Raw 快照标准化为 `.SH/.SZ` 全状态 ETF 基础信息，不按上市状态或日期再筛选；供 ETF 分钟任务冻结当次请求范围。 |
| `raw_etf_mins_<freq>m` | 按交易日保存 Prod Raw 中 `<freq>` ETF 分钟物理事实；三项 blocking checks 通过后才 ready，失败不删除已经安全保存的 Raw 文件。 |
| `silver_etf_mins_<freq>m` | 按交易日保存通过当前 N3 policy 的 `<freq>` ETF 分钟完整分区，与对应 Raw 11 字段逐行等价；供下游分析消费。 |
| `raw_etf_basic_update_job` | 获取并验收当天 ETF Basic 完整源快照；相同内容复用，不同内容新建版本，失败不会覆盖旧版本，可在修复源/合同后重跑。 |
| `silver_etf_basic_update_job` | 从已验收的指定 Basic Raw 版本生成沪深场内 Silver 快照；前置 Raw/reference 不一致时停止，修复后可重跑并等价复用。 |
| `raw_etf_mins_update_job` | 为一个交易日批量导出五个原生频率 ETF 分钟 Raw，并执行三项 Raw blocking checks；冲突不覆盖，可按原分区重跑。 |
| `silver_etf_mins_update_job` | 先重跑目标日五频 Raw blocking checks，通过后生成五个 Silver 分区；Raw writer 不在 selection 中，失败时不执行 Silver。 |
| `etf_mins_trade_day_sensor` | 在上海时间 `19:00（含）—24:00（不含）` 从 SSE 交易日历补注册 ETF 行情共享动态分区；历史 sensor 名称保留；窗口外零资源访问，不请求行情、不写 Lake，默认停止。 |
| `raw_etf_basic_update_job_sensor` | 在上海时间 `19:00（含）—24:00（不含）` 检查当天 Basic Raw 是否缺失或过期，满足条件时触发 Basic Raw 更新；窗口外零资源访问，已有失败版本时不自动覆盖，默认停止。 |
| `silver_etf_basic_update_job_sensor` | 在上海时间 `19:00（含）—24:00（不含）` 且当天 Basic Raw 及其 checks 已通过后触发对应 Silver 版本；窗口外零资源访问，失败版本要求人工处理，不回退旧 Raw，默认停止。 |
| `raw_etf_mins_update_job_sensor` | 在上海时间 `21:00（含）—24:00（不含）` 检查最早 Raw readiness 缺口、最新 Basic 和一次 Prod 五频覆盖，满足后触发五频 Raw；窗口外零资源访问，任一 Raw check 失败时停在该日，默认停止。 |
| `silver_etf_mins_update_job_sensor` | 在上海时间 `21:00（含）—24:00（不含）` 检查最早未完成日期的五频 Raw/Silver Lake readiness，Raw 三项检查通过后触发 Silver；窗口外零资源访问，not-ready 时停在该日且不访问 Prod，默认停止。 |

Check description 使用稳定模板：

- Basic `source_contract/key_domain/content_hash`：分别说明源字段与全集、主键/状态/后缀、内容 hash 可复算，失败后查看数量、样本和下一步。
- Basic Silver `source_filter/key_domain/content_hash`：分别说明 `.SH/.SZ` 精确筛选、标准化键域、同版内容 hash。
- 分钟 Raw `file_contract/request_scope`：分别说明“文件/字段/主键/分区”和“冻结 Basic/代码身份/六类集合”；两者是 Raw blocking checks。
- 分钟 Raw `bar_domain`：说明“同日五频共享 N3 policy 的 Raw blocking 结果；失败不删除 Raw 文件，但该日不 ready 且禁止 Silver”。
- 分钟 Silver `file_contract/raw_equivalence`：分别说明正式文件合同和与当前 Raw 11 字段双向等价。

### 19.5 stdout 里程碑与人的排障入口

长耗时路径使用现有 stdout logger 形成运行脚印。稳定事件名固定为：

```text
etf_basic_source_fetch_started
etf_basic_source_page_completed
etf_basic_candidate_validated
etf_basic_snapshot_promoted
etf_mins_source_batch_started
etf_mins_source_batch_exported
etf_mins_candidate_validated
etf_mins_raw_promoted
etf_mins_raw_bar_domain_evaluated
etf_mins_silver_promoted
etf_mins_bootstrap_stage_completed
```

每条只写 asset/operation、partition 或日期批次、频率、行数/文件数、elapsed、结果和短 reason code。禁止打印 token/conninfo、完整 SQL、全量代码/路径列表、DataFrame 或每个文件一条刷屏日志。

| 人遇到的问题 | 第一入口 | 必须看到 | 下一步判断 |
| --- | --- | --- | --- |
| Sensor 为什么没触发 | Sensor cursor / SkipReason | target date、reason code、阻断组件、短 summary、next action | 等运行窗口/Basic/Prod，还是处理已有失败文件/check |
| Asset run 为什么失败 | Run stdout/stderr | 最后一个里程碑、asset、partition/freq、关键数量、失败动作 | 失败在源读取、候选校验、冲突、check 还是 promote |
| Raw 文件/身份 check 为什么失败 | check metadata | failed rule、数量、最多 20 个样本、URI、next action | 修源/合同或人工解释新代码；不能靠覆盖重跑 |
| N3/Raw readiness 为什么失败 | `bar_domain` metadata + observation/decision 报告 | policy version、decision、reason codes、计数、报告路径 | policy 允许 WARN、修复观测链，或回到 Prod 处理数据事实 |
| Bootstrap 为什么停止 | operation frozen plan/checkpoint/final report | stage、fingerprint、stop reason、added/reused/conflict/remaining | 按 checkpoint 续跑，或处理冲突后重新审批计划 |
| 这次实际写了什么 | materialization metadata / final report | URI、row count、hash、write disposition、Basic/policy fingerprint | 对账新增、复用和零行文件，不从少量 Dagster event 推全历史 |
| 当前能否安全重跑 | Job description + final report | 上游 reference 是否仍有效、目标 disposition、checkpoint | 只允许新增/等价复用；冲突或 reference 漂移先人工处理 |

---

## 20. Direct Lake Bootstrap

### 20.1 一个 CLI、七个受控 subcommands

```text
plan          只读 Prod/Lake/Dagster 小状态，输出冻结计划，不写正式 Lake/event
raw-apply     经显式确认后写 staging 和正式 Raw，不写 Silver/event
raw-observe   只读正式 Raw/Basic/交易日历，完成 N3A 并输出事实/profile/建议，不访问 Prod、不作准入决定
raw-decide    只消费 N3A 结果和已批准 policy version，完成 N3B decision，不访问 Prod、不写正式 Lake/event
silver-apply  只消费 N3 decision manifest，经显式确认后写 Silver并生成物理 final report，不访问 Prod、不写 event
partitions    物理验收后注册已批准的历史动态分区，不读 Prod、不写 Lake/event
events        物理对账后单独补 materialization/check event，不写 Lake
```

七个 subcommands 共用 `etf_mins_bootstrap.py` 的计划、校验、checkpoint 和报告类型，以及 `etf_mins_bootstrap_cli.py` 的参数解析；它们仍是七个单独授权阶段，不是一次命令自动跑完全链。禁止把写开关藏在只读入口。`raw-apply`、`silver-apply`、`partitions`、`events` 分别要求 `--confirm-raw-lake-write`、`--confirm-silver-lake-write`、`--confirm-partition-write`、`--confirm-event-write`。本 LLD 只设计入口，不授权执行。

当前实现已经把七个受控 subcommands 全部注册到同一个 CLI。`partitions/events` 默认只做 dry-run；写入必须分别显式传 `--confirm-partition-write`、`--confirm-event-write`，事件写后审计使用互斥的 `--post-audit`。CLI 注册和隔离测试本身不代表正式执行授权；首次正式 `silver-apply` 与 P9 分区、事件和 post-audit 已在 2026-08-31 分别获批并完成，未来历史 operation 仍须重新逐阶段授权。

对应调用形状固定为：

```text
python -m orchestrator.defs.bootstrap.etf_mins_bootstrap_cli plan \
  --start-date YYYY-MM-DD --end-date YYYY-MM-DD \
  --report-path <explicit-json-path>

python -m orchestrator.defs.bootstrap.etf_mins_bootstrap_cli raw-apply \
  --plan-path <explicit-json-path> \
  --checkpoint-path <explicit-json-path> \
  --raw-final-report-path <explicit-operation-dir>/raw_final_report.json \
  --confirm-raw-lake-write

python -m orchestrator.defs.bootstrap.etf_mins_bootstrap_cli raw-observe \
  --raw-final-report-path <explicit-json-path> \
  --output-dir <explicit-operation-dir>/raw-observe

python -m orchestrator.defs.bootstrap.etf_mins_bootstrap_cli raw-decide \
  --observation-summary-path <explicit-json-path> \
  --approved-policy-version <registered-version> \
  --output-dir <explicit-operation-dir>

python -m orchestrator.defs.bootstrap.etf_mins_bootstrap_cli silver-apply \
  --raw-decision-summary-path <explicit-json-path> \
  --decision-manifest-path <explicit-parquet-path> \
  --checkpoint-path <explicit-json-path> \
  --final-report-path <explicit-operation-dir>/physical_final_report.json \
  --confirm-silver-lake-write

python -m orchestrator.defs.bootstrap.etf_mins_bootstrap_cli partitions \
  --final-report-path <explicit-json-path>

python -m orchestrator.defs.bootstrap.etf_mins_bootstrap_cli partitions \
  --final-report-path <explicit-json-path> \
  --confirm-partition-write

python -m orchestrator.defs.bootstrap.etf_mins_bootstrap_cli events \
  --final-report-path <explicit-json-path>

python -m orchestrator.defs.bootstrap.etf_mins_bootstrap_cli events \
  --final-report-path <explicit-json-path> \
  --confirm-event-write

python -m orchestrator.defs.bootstrap.etf_mins_bootstrap_cli events \
  --final-report-path <explicit-json-path> \
  --post-audit
```

所有报告和 checkpoint 必须放在 `/Volumes/datasource/data_lake_staging/etf_mins/operation_id=<operation_id>/` 及其阶段子目录；CLI 要求绝对路径并校验 operation 边界，不能只检查“位于 staging 根下”。`plan/raw-observe/raw-decide` 没有正式 Lake/event 写参数，`raw-apply` 没有 Silver/event 参数，`silver-apply` 没有 Prod/event 参数，`partitions` 没有 source/Lake/event 参数，`events` 没有 source/Lake/partition write 参数。`raw-decide` 只接受代码中已登记且已有正反测试的 policy version，不能从命令行临时传阈值。历史专项入口另加 `--protect-from-date 2026-01-01`，其值只允许等于合同常量，不能由操作者改成更晚日期。

首次 Direct Bootstrap 发生在分钟日常 Sensors 启用前。七个 subcommands 以同一 `operation_id` 按阶段顺序单独调用；每个写入 subcommand 只允许一个进程，`raw-apply` 在该进程内串行执行各频率和日期批次。它不是长期与日常链并行的第二条写路径，因此不新增跨路径 concurrency pool 或外部锁；日常 Sensors 必须保持 `STOPPED`，直到 Bootstrap、分区、事件和最终验收分别完成并获准启用。

P11 的 2025 年及以前专项发生在日常 Sensors 已启用之后，但仍不引入跨路径锁。操作者必须在生成正式 `plan` 前暂停 `raw_etf_mins_update_job_sensor` 和 `silver_etf_mins_update_job_sensor`，并确认 `raw_etf_mins_update_job/silver_etf_mins_update_job` 没有 `QUEUED/STARTED` 运行；两条分钟 Sensor 保持暂停，直到同一 operation 的 `events --post-audit` 完成。`raw_etf_basic_update_job_sensor`、`silver_etf_basic_update_job_sensor` 和 `etf_mins_trade_day_sensor` 可以继续运行：Basic 文件按内容寻址且 plan 会冻结精确 reference，交易日 Sensor 只注册分区、不写分钟 Raw/Silver。最终 post-audit 通过后再恢复两条分钟 Sensor。

### 20.2 Frozen plan 与阶段指纹

plan 至少固定：

```text
operation_id
schema_version
created_at
requested_start_date / requested_end_date
execution_watermark_date
execution_watermark_coverage_fingerprint
expected_trade_dates + hash
frequencies + hash
plan_coverage_query_count
raw_detail_query_count
expected_remote_query_count
basic_raw_snapshot_hash
basic_silver_content_hash
basic_raw_observed_at
basic_silver_observed_at
eligibility_as_of
requestable_code_count / requestable_code_hash
target_file_count
estimated_source_rows + estimate_basis
estimated_staging_bytes
estimated_final_increment_bytes
preexisting_target_state_summary
preexisting_target_manifest_hash
historical_protection_mode
protected_file_manifest_hash
plan_fingerprint
```

所有 JSON plan/report 的自身 hash 都对“去掉自身 hash 字段后的完整 payload”做稳定键排序和 UTF-8 SHA-256；不得把文件 mtime、绝对 staging 路径或格式化空白算进身份。Parquet manifest 的 hash 对按合同主键排序后的全部逻辑字段计算，不用 Parquet 文件字节 hash 代替。实现只保留一套共享 helper，并用字段换序、行换序和任一业务值变化的正反 fixture 固定语义。

首次 2026 Bootstrap 的 `historical_protection_mode=not_applicable`，`protected_file_manifest_hash` 必须显式为 `null`；因为本次目标本来就会新增或复用 2026 文件，不能把目标范围误当成零变化保护区。只有第 21 节的 2025 年及以前专项使用 `protect_trade_date_gte_2026_01_01`，此时保护清单 hash 必填并参与 plan、apply 和 final report 对账。

`execution_watermark_date` 不能写成配置常量。plan 在提交写入审批前，使用第 11 节冻结的 latest-only Basic reference，对操作者请求上界向前最多 10 个 SSE 开市日做一条批量五频代码覆盖查询：取其中最新一个五频完整日作为水位；10 日内没有完整日就 fail-closed，不继续向历史深扫。`execution_watermark_coverage_fingerprint` 只是这次 coverage 查询输入、聚合结果和观测时间的稳定摘要，不是分钟明细内容 hash。报告必须同时展示操作者请求上界、实际水位和被水位裁掉的日期。

plan 对既有正式 Raw 只能做本地结构预检，逐目标状态只允许：

```text
missing
present_structurally_valid_uncompared
present_invalid
```

`present_invalid` 包括文件不可读、schema/分区/键合同损坏，直接令 plan `should_stop=true`。`present_structurally_valid_uncompared` 只说明旧文件可以进入 apply 比较，不代表内容等价。由于 plan 的远程查询预算只有水位 coverage，没有目标明细，它不得输出 `reusable` 或 `conflict`；这两个结论只能由 raw-apply 的本批唯一一次明细 relation 与既有文件双向 `EXCEPT ALL` 得出。

查询预算在 plan 中写死：`plan_coverage_query_count=1`，`raw_detail_query_count=5 × ceil(expected_trade_date_count / 20)`，`expected_remote_query_count` 为两者之和。`raw-apply` 只能消费管理员明确批准过的完整 `plan_fingerprint`，不能静默扩大、重算水位、改 Basic 或增加查询。

`raw-apply` 只消费 frozen plan，不能重新解释命令行范围或切换 Basic 版本。它在实际读取时为每个 `freq + date_batch` 追加：

```text
source_query_scope_hash
source_row_count
source_code_count
source_min_trade_time / source_max_trade_time
source_assigned_row_count
unexpected_trade_date_count
staging_row_count / staging_sha256
formal_raw_row_count / formal_raw_sha256
promoted_file_count / reused_file_count / zero_row_file_count
source_query_count = 1
batch_elapsed_ms
```

这些都是同一次明细导出 relation 及其本地 staging/Raw 文件的传输证据。要求 `source_assigned_row_count=source_row_count`、`unexpected_trade_date_count=0`，并按冻结日期逐文件对账；不在 Prod 对同一范围增加导出前、导出后或 coverage 重查。

### 20.3 Plan dry-run

顺序：

1. 校验日期、频率和专属交易日历。
2. 按第 11 节冻结 latest-only Basic reference，并把 Raw/Silver 两个 hash 和两个 `observed_at` 写入 plan。
3. 对请求上界向前最多 10 个 SSE 开市日执行一条 Prod Raw 五频代码 coverage 查询，动态冻结 `execution_watermark_date`；不读取 TaskRun，不在 apply 阶段重查。
4. 用日期数、五频、已有物理行数证据和经批准的小样本估计行数与空间；不得为了 dry-run 先全量扫描 Prod。
5. 批量检查正式 Raw 目标为 `missing/present_structurally_valid_uncompared/present_invalid`；Silver 只统计既有路径和结构异常，不在 Raw plan 中预判内容等价。任一 `present_invalid` 都停止。
6. 测算查询数、文件数、staging 峰值、正式增量和剩余空间。
7. 报告请求范围、水位后实际范围及被裁日期；日期、预算、冲突、Basic、水位或适用的保护模式/清单任一不关闭时 `should_stop=true`。N3 尚未执行不是 Raw plan 的停止条件。

plan 只提出 frozen plan，不授权写入。管理员批准的是这份包含动态水位的完整 plan fingerprint；批准后 Raw apply 不得自行把水位往前或往后移动。

### 20.4 Raw apply

```text
for frequency in five freqs:
  for date_batch in chunks(expected_dates, max=20):
    query one bounded frequency/date range into one DuckDB relation
    record source relation counts/bounds and reject unexpected trade dates
    assign every source row to exactly one frozen trade_date
    split to one ordered candidate parquet per frozen trade_date with DuckDB COPY
    create a schema-correct zero-row candidate for every frozen date without source rows
    re-read and run stable transport/schema/Basic identity gates
    reconcile source relation, assigned rows, staging and formal Raw locally
    compare each explicit candidate with any structurally-valid existing Raw
    classify as added / reused / conflict-stop, then promote only added
    write checkpoint after each file
stop current batch at first stable-gate failure
```

每个 `frequency + date_batch` 恰好一条 Prod 明细查询；不把整个历史范围装入 Python，不按 ETF 查询，不并行写相同目标文件。每个 frozen `trade_date + freq` 必须有一个物理结果，包括源端零行时的显式零行 Parquet。`missing`、部分频率缺失、零行和网格异常写入 metadata，不能在此阶段伪装成 N3 结论；`unexplained_new`、源行未分配、传输不一致或合同损坏仍立即停止。目标缺失时 disposition=`added`；结构有效既有目标经 11 字段双向 `EXCEPT ALL` 为零时 disposition=`reused`；否则 disposition=`conflict-stop` 并立即停止，绝不覆盖。失败后通过 checkpoint 从已验收文件后继续；重跑仍会重新验证正式文件，再做等价复用或冲突停止。

Raw apply 只有在 frozen plan 的全部目标都已通过稳定门禁并明确为 `added|reused` 后，才输出覆盖全部目标的 `finalized_raw_manifest.parquet` 和不可变 `raw_final_report.json`。报告至少绑定 `operation_id`、`plan_fingerprint`、operation 内的 frozen plan/checkpoint 相对路径、finalized manifest hash、source/staging/Raw 汇总行数、added/reused/zero-row 数量、实际远程查询数、checkpoint hash 和自身内容 hash；相对路径必须解析回同一个 operation 目录，后续 P7A 不得靠约定文件名猜输入。未完成、冲突或任一批次失败时不得生成完成报告。Raw apply 不生成 Silver、不补 Dagster event，也不宣称 Raw ready。历史全量验收在后续由 N3 decision manifest 和三项 blocking 语义完成，不以是否存在历史 check event 为唯一依据。

### 20.5 N3A Raw observation/profile

raw-observe 必须从 `raw_final_report.json` 中解析同 operation 的 frozen plan/checkpoint 相对路径，验证 plan、checkpoint、`raw_final_report.json`、`finalized_raw_manifest.parquet` 和正式 Raw 文件集合/hash 一致，然后在一个或少量 DuckDB connection 中完成第 14.4 节的本地批量观察。CLI 仍只接收 Raw 完成报告，不额外要求人再次拼接 plan/checkpoint 路径。

主扫描使用列投影：覆盖/网格阶段只读 `ts_code/freq/trade_time/exchange/vol`；数值域阶段再读取 OHLC、amount、vwap。允许按频率/年份或受控日期批次建立临时聚合，但不得逐文件重复深扫。

raw-observe 只输出 profile、issue、`raw_observation_summary` 和 `proposed_policy`。异常需要源端确认时只输出有界 Prod 回查清单，raw-observe 自身不得访问 Prod。它不得生成 decision manifest、不得给出 `silver_eligible=true`。

当前代码合同落在 `defs/bootstrap/etf_mins_raw_observation.py`。执行入口严格固定为：

1. `load_etf_mins_bootstrap_raw_evidence(...)` 从唯一输入完成报告解析同 operation 的 plan/checkpoint/manifest 路径，复算 JSON 自身 hash、checkpoint hash、manifest 逻辑 hash、Basic Raw/Silver hash、交易日历范围和每个正式 Raw 文件 hash；文件集合、行数汇总、`added/reused`、显式零行、`unclassified/false` 任一不闭合立即停止。
2. `output_dir` 必须精确等于输入 operation 下的 `raw-observe/`。先写同目录候选，8 件产物全部生成、预算通过并纳入 hash 后再原子提升；既有完整目录只允许等价复用，内容漂移不覆盖。
3. 一个 DuckDB connection 内对分钟 Raw 只做两次深扫描。第一次以 `trade_date + freq + ts_code` 和 `trade_date + freq` 两级 grouping sets 生成 code-day/数值域聚合，同时计算相邻 bar gap candidate；第二次只投影 `ts_code/freq/trade_time`，生成 `freq + clock_time` 覆盖。file/domain/issue/partition 产物都从 finalized manifest、冻结 Basic 和这两份聚合派生，不逐文件、逐代码或逐缺失 bar 展开 Python 明细。
4. Basic 集合在本地重新计算 expected/present/missing/known-non-required/nonbasic，并与 finalized manifest 对账；`retained_legacy/unexplained_new` 的拆分继续使用 P6 已绑定“执行前目标是否存在”的证据。两者合计与本地 nonbasic 不一致时停止。
5. DuckDB JSON profiling 记录两次深扫描各自的 `system_peak_temp_dir_size`，summary 同时记录 scanned file/row/byte、两次 Raw scan、分析 SQL 条数和总 elapsed。这里的隔离测试只验证指标字段和计数链；正式性能数字只能来自正式 Raw 上另行授权的运行。

P7A 的 observation reason code 登记为下列 16 类；这些只是稳定的问题命名，不是 P7B 批准后的阻断/WARN 映射：

```text
all_frequencies_empty
partial_frequency_empty
expected_code_missing
internal_grid_gap_candidate
boundary_time_variant_candidate
zero_volume_bar_observed
price_domain_anomaly
volume_amount_domain_anomaly
vwap_domain_anomaly
off_session_time_observed
known_non_required_code_present
retained_legacy_code_present
unexplained_new_code_observed
key_contract_anomaly
partition_contract_anomaly
exchange_identity_anomaly
```

边界点比较只比较跨日期可比的 clock time，不比较带日期的完整 timestamp；各频率以实测最常见的 `min_clock_time + max_clock_time` 为观察基线，出现率只进入 profile/proposal。`internal_grid_gap_candidate` 继续沿用相邻时间差大于源频率分钟数的客观候选，因此可能包含午间休市等正常结构；P7A 绝不能把它直接解释成缺失 bar 或阻断结论。

### 20.6 N3B policy freeze 与 Raw decision

管理员审阅 N3A 报告并明确批准 blocking/WARN 映射、阈值和例外后，P7B 才把 policy 写入集中合同、reason codes 和正反测试，产生不可变 `approved_policy_version`。raw-decide 只消费由 N3A summary hash 绑定的 observation/profile 产物和该登记版本，生成覆盖全部 Raw 分区的 decision manifest；观察文件或 policy hash 不一致立即停止。

这一步的输出才是 Silver 的准入依据。批准前不存在“暂定 green”，也不能因为某条建议看起来合理就自动执行。

2026-08-31 已根据正式 P7A 结果批准第一版唯一登记 policy：`etf_mins_gap_policy_v1`。冻结口径如下：

1. 五频时钟网格精确固定为正式 P7A 实测全集：`1min=241`、`5min=49`、`15min=17`、`30min=9`、`60min=5` 个时点。上午分别从 `09:30` 到 `11:30`；下午起点分别为 `13:01/13:05/13:15/13:30/14:00`，终点均为 `15:00`。上午最后一根与下午第一根之间的标准午休 gap 合法，不把 P7A 的 `internal_grid_gap_candidate` 直接当成缺 bar。
2. 任一频率出现预期时点缺失、额外时点、覆盖率不足、边界漂移或 off-session 时点，判为 `blocked`。
3. 普通或部分零成交 bar 合法，不产生 WARN；只有同一个 ETF 在同一交易日的五个源频率都存在、且各频率全部 bar 都为零成交时，才记录 `full_zero_volume_etf_day_observed`，五个对应分区均判为 `warn` 且 `silver_eligible=true`。单独一个频率全零、其余频率有成交仍按部分零成交接受，不升级 WARN。
4. `known_non_required_code_present` 与 `retained_legacy_code_present` 判为 `warn` 且可准入；它们不触发删历史数据。
5. 五频全空、部分频率空、expected code 缺失、价格/OHLC、成交量/额、VWAP、未知新增代码、主键、分区和 exchange 身份异常全部判为 `blocked`。
6. `blocked` 优先于 WARN；没有任何生效 reason 时为 `green`。只有 `green` 和获准 WARN 的分区 `silver_eligible=true`。

policy 合同集中在 `defs/run_contracts/etf_mins.py`，同时保存完整五频时钟点、blocking/WARN reason code 集合和可复算 policy hash。`raw-decide` 不接受阈值、例外或临时 reason 参数；传入未登记版本立即停止。

N3A summary 是决策入口，但 evaluator 仍需读取 summary 中逐一登记 hash 的小型 Parquet profile，才能形成逐分区计数。它会先复算 summary 自身 hash、6 个 Parquet 的文件 hash/size/row count、`schema_version/input_manifest_hash` 和业务主键，再从 partition/code-day/grid/issue profile 集合化生成 decision manifest；不会读取 795 个正式 Raw 文件，也不会访问 Prod。网格异常按 `trade_date + freq` 定位，只阻断真正受影响的分区，不能因为某一天异常而把同频其他日期一起阻断；全局 grid profile 若显示异常、但 code-day profile 无法定位到任何具体日期，则 decision 直接 fail-closed，不生成结果。

输出直接位于同一 operation 目录：

```text
raw_partition_decision_manifest.parquet
raw_decision_summary.json
```

两者先在同文件系统 candidate 中完整生成，再逐文件原子提升；summary 是完整提交证据。既有两件完整输出只允许按 observation hash、policy hash、manifest hash 和 summary hash 等价复用；只存在一件、内容冲突或任一上游证据漂移时立即停止，绝不自动覆盖。

### 20.7 Silver apply

Silver apply 必须同时冻结并验证：

```text
raw_final_report_hash
raw_observation_summary_hash
raw_decision_summary_hash
raw_partition_decision_manifest_hash
basic_raw_snapshot_hash / basic_silver_content_hash
gap_policy_version
```

从完整 `finalized_raw_manifest.parquet` 和 decision manifest 生成 `silver_work_manifest.parquet`：范围是 `silver_eligible=true`，并且 Silver 目标缺失或已有目标需要语义核验的分区。Raw disposition=`reused` 不能成为跳过 Silver 的理由。Silver 缺失则新增；已有目标与 Raw 11 字段双向 `EXCEPT ALL=0` 则复用；冲突立即停止。`blocked` 分区不写 Silver，WARN 只有在冻结 policy 明确为非阻断时才能准入；不能修值、删行、去重或补 bar。全部准入目标闭合后输出覆盖 `added|reused` 的 `finalized_silver_manifest.parquet`。

Silver apply 对全部目标完成 `added|reused|blocked` 分类后，必须先执行第 20.9 节前六项物理集合审计，全部通过才在本 operation 目录写入不可变 `physical_final_report.json`。报告至少绑定：`operation_id`、`plan_fingerprint`、`raw_final_report_hash`、N3 observation/decision hashes、finalized Raw manifest hash、Silver work/finalized manifest hashes、保护模式与保护清单 hash（仅 P11 必填，首次 2026 显式 `not_applicable/null`）、Raw/Silver 文件与行数、blocked/WARN 数量及自身内容 hash。它只是后续 `partitions/events --final-report-path` 的唯一输入证据，不是新 asset，也不进入正式 Lake；任一上游 hash、正式文件或集合发生漂移时不得生成或复用该报告。

### 20.8 历史动态分区注册

`partitions` 入口只在 Raw/Silver 物理验收完成后运行，写入 `cn_a_etf_mins_trade_days` 动态分区，不补事件、不碰 Lake 文件：

- 首次 2026 Bootstrap：候选集合固定为 `2026-01-01..execution_watermark_date` 内 `silver_trade_calendar` 标记的全部 SSE 开市日。日期依据来自交易日历，范围上界跟随本次 Prod coverage 冻结水位；不能只注册“Prod 实际有行”的日期，否则会把零行问题藏掉。
- 2025 年及以前专项：只注册该次获批 frozen plan 中的 SSE 开市日，不顺带补其它历史日期。
- dry-run 必须报告计划日期数、已存在数、待新增数、超范围日期和 partition definition 名称；出现非 SSE 开市日、超水位日期或 final report 未覆盖日期立即停止。
- apply 只新增缺失 partition key，已有 key 等价复用；写后重新读取并证明 `planned - registered = ∅`。对应 materialization/check runless event 只能在本阶段通过后执行。

动态分区是 Dagster 的可寻址索引，不是数据存在证明。注册某日不代表该日 Raw/Silver ready；物理文件、N3 decision 和对应层 check 语义共同决定状态。

### 20.9 完成对账

完成对账分两段执行。Silver apply 先完成以下前六项物理集合审计并生成 `physical_final_report.json`；`partitions` 与 `events` 再分别执行后两项状态审计。不能在物理审计未闭合时先注册分区或补事件，也不能把少量 Dagster event 当作全历史物理验收：

- Frozen plan 目标文件集合与正式 Raw 文件集合差异。
- `raw_final_report.json` 的 source/staging/Raw 行数、范围和 hash 对账。
- N3 decision manifest 是否覆盖每个 Raw `trade_date + freq`，是否存在未知 decision/reason。
- Silver 文件集合是否精确等于 `silver_eligible=true` 集合。
- Raw 与 Silver 行数、主键和 11 字段两个方向 `EXCEPT ALL` 等价性。
- 所有 candidate/staging/checkpoint 是否已结案；operation 报告链与 `physical_final_report.json` 的 hash 完整且一致。
- frozen plan 中应注册的动态分区是否全部存在，是否无越界新增。
- materialization/check event 数量、绑定和幂等状态闭合，并对少量首、中、尾日期抽样完整 blocking semantics。

---

## 21. 2025 年及以前专项补录保护

历史入口使用独立 config，硬校验：

```text
requested_end_date <= 2025-12-31
```

### 21.1 写前保护清单

枚举正式 Raw/Silver ETF 分钟中所有 `trade_date >= 2026-01-01` 文件，记录：

```text
layer
source_freq
trade_date
relative_path
row_count
size_bytes
sha256
```

Raw 与 Silver 必须同时枚举，`layer` 进入清单主键，不能只保护 Raw。行数使用一次 DuckDB `parquet_file_metadata(...)` 集合聚合获取，不逐文件深扫 11 个分钟字段；文件大小和 SHA-256 仍按物理文件计算。清单本身按 `layer/source_freq/trade_date/relative_path` 排序后计算逻辑 SHA-256 并进入 frozen plan。范围是 2026 及以后，不只保护某个固定截止日。

### 21.2 代码级拒绝

下列任一情况在任何候选提升前停止：

- 命令范围碰到 2026-01-01 或以后。
- staging 候选中存在 `trade_time::DATE >= 2026-01-01`。
- target path 解析出的日期与计划日期不一致。
- writer 收到 2026 或以后路径。
- frozen plan 与 apply 的日期/Basic/频率 hash 不一致。

### 21.3 按最终范围补齐，不按 changed-only 漏数据

- Raw target missing 才能新增；等价则 `reused`；冲突立即停止。
- Raw apply 输出完整 `finalized_raw_manifest`，同时包含 `added/reused`。如需新增文件统计，可另出 `added_raw_manifest`，但它不是下游输入边界。
- Silver work manifest 取 `finalized_raw_manifest ∩ silver_eligible` 后再判断 Silver 目标：缺失则新增，已有等价则复用，已有冲突则停止；不 glob 2026，不全范围重建。
- Event helper 消费最终验收的 Raw/Silver `added/reused` 范围，幂等补缺失事件；不能因为文件是 reused 就漏补 Dagster 历史索引。

### 21.4 写后零变化

重新计算写前 Raw/Silver 保护清单的 `layer/source_freq/trade_date/relative_path/row_count/size_bytes/SHA-256`，必须逐项完全相同。任一层新增的 `>=2026-01-01` 路径数量也必须为零，否则整次补录验收失败。

---

## 22. Runless event 补录

事件入口只消费同一 operation 的 `physical_final_report.json`、已注册动态分区集合和实际正式文件，不调用 source、不写 Lake、不写动态分区、不运行 job/sensor。若报告 fingerprint/hash 不一致或任一目标 partition key 尚未注册，整个 event apply fail-closed。Runless events 只服务 Dagster UI/历史索引，不是全历史物理 readiness 的事实源。

建议规则：

- Raw materialization 只补已经进入 finalized Raw manifest 且被 N3 decision manifest 覆盖的分区；Silver materialization 只补最终 `added/reused` 且 `silver_eligible=true` 的分区。已存在等价 event 时跳过，缺失时补录。
- 正式 checks 只补最近 20 个 `cn_a_etf_mins_trade_days`；包括 Raw 三类 blocking checks 和 Silver 两类 blocking checks。更早质量事实由 finalized manifest、N3 decision 和 Raw/Silver 等价审计报告保存，不能因没有 check event 就宣称历史不完整。
- 每条 event 显式带 asset key、partition、uri、row_count、Basic hash 和 source method。
- Check event 必须绑定对应 materialization storage id。
- 缺前置 materialization、已有同等 event、文件发生变化或 final report fingerprint 不一致时不写。

单个 frozen plan 的 Raw materialization 候选上限等于 `target_file_count`，Silver materialization 候选不超过 `target_file_count`，因此 materialization event 总上限为 `2 × target_file_count`。正式 checks 只覆盖最近 20 个交易日，五频 Raw 的 3 个 blocking 加五频 Silver 的 2 个 blocking，最多 `20 × (5×3 + 5×2) = 500` 条 check event。blocked Raw 可以补 `bar_domain passed=False` 作为真实事实，但不得补 Silver materialization 或伪造 green。dry-run 超过这两个预算中的任一个就停止，不靠放宽上限执行。

事件 dry-run、apply 和 post-audit 分开；误写默认不做数据库级删除，只能另立更正或清理方案。

---

## 23. 性能预算

### 23.1 已有量级证据

| 证据时间 | 事实 | 用途 |
| --- | --- | --- |
| 2026-08-29 | Tushare `etf_basic` 无过滤/显式字段均为 1,829 行 | Basic 当前一页、小内存处理合理 |
| 2026-08-29 技术方案基线 | 当前可请求量级约 1,647 个，Prod 分钟约 6,787 万行 | 只用于预估；说明不能 Python 明细循环或对 Prod 做 N3 全量审计，不是代码常量 |
| 2026-08-30 P0 | 实际 `TushareResource` 的 `offset=0/5000` 分别返回 1,829/0 行，字段一致且无重复代码 | 关闭真实分页边界，不引入新的分页机制或人工行数上限 |
| 2026-08-30 P2 | 实际 `TushareResource` 经正式 P2 writer 写入 `/private/tmp`：source/raw 均为 1,829 行、14 字段一致、主键和值域通过、Raw hash 回读一致，1 个短页请求 | 证明源请求、通用分页、staging、Raw schema、内容 hash 和不可变提升在临时湖闭环；未触碰正式 Lake 或 Dagster instance |
| 2026-08-30 P0 | `.SH/.SZ` 在五频分钟中分别只对应 `XSHG/XSHE`；单日五频 coverage 1 条 SQL 为 4.538 秒，10 个交易日 1 条 SQL 为 14.573 秒 | 冻结 exchange 比较映射，并证明 P4 可按同一查询形状实现单日/最多 10 日 evaluator |
| 2026-08-30 P0 | 20 个交易日按频率聚合约 1,046 万行，最大单频为 `1min` 的 7,854,190 行，聚合耗时 19.916 秒；单日 `1min` 导出并回读 396,927 行、4.44 MB、29.750 秒，DuckDB temp 增量为 0 | 冻结 P6 单频 20 日批次的真实行数量级和明细导出基线；不是正式 Lake 写入 |

所有数字都会变化。Bootstrap 前必须重新测量；Prod 侧只做经批准的小样本导出或有界状态探测，N3 的全量 profiling 在本地 Raw 上完成。

### 23.2 执行预算表

| 入口 | 读取/请求模型 | 写入模型 | 固定上限/拒绝策略 |
| --- | --- | --- | --- |
| Basic Raw asset | `ceil(source_rows/5000)` 次 Tushare 请求，直到短页；当前 1 页 | 1 staging + 0/1 新 Raw version | 不增加 ETF 专属页数/行数熔断；任一页失败、字段漂移、空结果或重复主键时整次不发布 |
| Basic Silver asset | 读 1 个冻结 Raw 文件，1 次 DuckDB set-based COPY | 1 staging + 0/1 新 Silver version | 禁止扫描所有历史 snapshot |
| 分钟 Raw 日常 | Sensor 对最早候选日 1 条五频 coverage SQL；5 个 Raw asset 各 1 条单日单频明细 SQL，Raw 内不重查 coverage/fingerprint；随后五频 `bar_domain` 共用 1 个 DuckDB connection | 最多 5 个 Raw 文件 + 5 个 blocking check evaluations | 每个自然日最多 6 条 Prod SQL；不允许 ETF×频率 N+1；五个 bar_domain 不得五次重扫 |
| 分钟 Silver 日常 | 正式 job 先执行同日五频 Raw checks，其中 `bar_domain` 必须共用 1 个 DuckDB connection/一次 evaluator；随后各读 1 个 Raw 文件做 COPY/对账 | 最多 5 个 Silver 文件 | 不访问 Prod，不跨日期扫描，不重跑 Raw writer，不使用额外 run config/reference；不得把五频 `bar_domain` 拆成五次深扫 |
| Raw Sensor tick | 分钟 continuity：五个 Raw asset 各 1 次有界 materialization metadata 批量读取 + 10 日期 batch Raw Lake readiness；选中目标后再执行既有 latest-only Basic selector；最早候选日最多 1 次五频代码物理覆盖 query | 0/1 RunRequest，小 cursor | 分钟 continuity 固定最多 5 次 materialization、0 次分钟 check-history；Basic selector 另有 2 次 Basic materialization 与 6 次 latest check 读取；一次 DuckDB connection 复刻三项 Raw checks，任一失败停在最早日期 |
| Silver Sensor tick | 五个 Raw asset 各 1 次有界 materialization metadata 批量读取 + 10 日期、Raw/Silver 最多 100 个目标路径的 true batch Lake readiness | 0/1 RunRequest | materialization 查询固定最多 5 次、check-history 0 次；1 个 Raw DuckDB batch + 必要时 1 个 Silver DuckDB batch；最早 not-ready 日不越过 |
| Bootstrap plan | 请求上界前最多 10 个 SSE 开市日的 1 条五频 coverage SQL；其它读本地日期/文件/空间证据 | 1 小 JSON 报告 | 单 plan 目标文件最多 10,000；`expected_remote_query_count=1+5×ceil(日数/20)`；证据不足停止 |
| Bootstrap Raw apply | 每个单频 20 日批次恰好 1 条明细 SQL，不重查 coverage/fingerprint | 每个 frozen 日期/频率独立 staging 和 Raw 原子提升，包括显式零行文件 | 实际查询数必须等于 plan 的 `raw_detail_query_count`；不把全历史装内存；checkpoint 逐文件；不写 Silver/event |
| N3A Raw observe | 只读本地 Raw；按频率/年份或受控日期批次列投影聚合 | staging 下 profile/detail/observation/proposed policy | 禁止访问 Prod、逐文件重复深扫或 Python 明细循环；不生成 decision |
| N3B Raw decide | 只读 N3A 结果和已批准 policy version | staging 下 decision manifest/summary | 不重扫 Prod/Raw；policy 未登记、hash 漂移或分区未覆盖时停止 |
| Bootstrap Silver apply | 只读 finalized Raw manifest、`silver_eligible` decision 和现有 Silver 目标 | 每日/频率独立 Silver staging 和原子提升/等价复用 | 不访问 Prod；blocked 分区零写入；Raw reused 不能漏掉 Silver 缺口；Raw/Silver 双向 `EXCEPT ALL` |
| Partition registration | `physical_final_report.json` + Silver 交易日历 + 当前动态分区集合 | 只新增获批缺失 partition keys | 必须先于 event；禁止按有数据日期推导、禁止越水位或顺带补历史 |
| Event backfill | 聚合文件清单 + 已注册分区 + 有界 Dagster 状态；按 10 个资产各批量查一次 materialization、按 25 个 asset/check key 各批量查一次 check history，不按日期逐条查询 | materialization 最多 `2×target_file_count`；checks 最多 500 | 先 dry-run 和 event 数上限，再单独审批；首次 795 个全准入分区的物理上限为 1,590 + 500，实际待新增数以正式 dry-run 为准 |

### 23.3 DuckDB 与磁盘

统一使用现有配置：

```text
temp_directory=/Volumes/datasource/.goldenshare_duckdb_tmp
max_temp_directory_size=512GB
memory_limit=16GB
threads=4
preserve_insertion_order=false
```

正式排序由 SQL `ORDER BY` 保证。Bootstrap 计划要求：

```text
free_bytes >= estimated_staging_peak_bytes * 1.25
           + estimated_final_increment_bytes * 1.25
```

若真实 sample 显示该公式低估，必须提高预算，不能带着超预算进入 apply。

### 23.4 P0/P6/P7 必须补齐的真实指标

```text
source_row_count
expected_trade_day_count
target_file_count
query_count
max_rows_per_20_day_frequency_batch
sample_query_elapsed_seconds
temporary_space_peak
final_space_increment
sample_elapsed_seconds
Basic Tushare request/page/quota impact
Prod detail export elapsed per frequency/date batch
N3A Raw observe scanned file/row/byte count
N3A Raw observe SQL count / spill peak / elapsed
targeted Prod anomaly probe count
```

P0 先用现有 `ProdPostgresResource` 连接路径完成有界样本并记录真实耗时。若一个 20 日批次无法在安全时间内完成，先缩小批次；只有证据表明确实需要统一超时能力时，才另立共享 resource 配置审计，不能为 ETF 写专用 conninfo/timeout 逻辑。N3 的主性能证据来自本地 Raw DuckDB 扫描。

---

## 24. 测试矩阵

### 24.1 Basic contract

```text
tests/test_etf_basic_contracts.py
tests/test_etf_basic_assets.py
tests/test_etf_basic_checks.py
tests/test_etf_basic_sensors.py
```

必须覆盖：

- 显式 14 字段、业务参数 `{}`、5000/offset 短页终止。
- 刚好 5000 行会请求第二页；第二页失败不写。
- 空结果、列漂移、跨页重复、未知状态/后缀、SH/SZ exchange 冲突失败。
- `.OF` 进入 Raw、被 Silver 精确过滤；D/P 仍进入 Silver。
- 日期标准化失败整版失败。
- DG Raw/Silver hash 固定 fixture；Parquet 回读可复算；测试不得依赖或断言与 Prod hash 算法一致。
- 同 hash 复用，不同内容生成新版本，已有 hash 路径冲突停止。
- latest-only selector 分别检查最新 Raw 与最新 Silver materialization 及各自绑定的 checks，要求两层各自 `observed_at` 都与 `eligibility_as_of` 同属上海自然日，并要求 Silver 的 `raw_snapshot_hash` 等于最新 Raw hash；旧 Raw + 当天新 Silver、最新 Raw 已变化而 Silver 未跟上、任一层失败或不新鲜时都 fail-closed，不回退旧成功版本，不按目录/mtime 选版本。
- ETF Basic 原样复用通用 full-file helper 的 `limit/offset` 短页分页，不增加专属页数/行数熔断，且不得在 asset 内复制分页循环。
- 正式 run config、Basic reference、plan identity 和 metadata 中不出现 Dagster `storage_id`。
- Sensor cursor 小、checks failed 不自动重跑。

### 24.2 Prod SQL/物理覆盖

```text
tests/test_etf_mins_prod_db.py
tests/test_etf_mins_prod_readiness.py
```

必须覆盖：

- 显式 11 列、正确表、频率和半开日期窗口。
- SQL 不含 `SELECT *`、Basic join、代码过滤和系统字段。
- attach 强制 `TYPE POSTGRES, READ_ONLY`；远端查询 SQL 不嵌连接信息，内存 attach conninfo 不进入日志/metadata。
- coverage 使用现有只读事务、psycopg 绑定参数和 rollback；明细远端 SQL 使用验证后的 literals + `postgres_query`，禁止保留 `%s` 占位符。DuckDB attach 复用现有 resource conninfo 且测试不泄露凭据；静态测试禁止 ETF 专用 conninfo/timeout helper。
- 同一个 batch coverage evaluator 同时覆盖单日期和最多 10 日期两种输入；每个日期都按自己的 `list_date <= trade_date` 形成 expected 集合，一条索引友好 SQL 按 `trade_date + freq` 返回 expected/present/missing 和有界样本，禁止日期×频率查询循环。
- 单日五频缺一或 expected code 缺一都不 ready；它不检查 OHLC、分钟网格和内部空洞。
- P5 测试五个 Raw writers 合计恰好执行 5 条单频明细 SQL，且每个 writer 只校验携带的 coverage reference 和冻结 Basic，不再发 coverage、汇总 fingerprint 或第二次明细查询；P10 再测试 Sensor 对目标日恰好执行 1 条五频 coverage SQL，最终组成日常最多 6 条 Prod SQL 的完整预算。
- `.SH/.SZ` 有界样本冻结实际源 `exchange` 比较映射，反例会阻断身份校验，同时 Raw 原值不被改写。
- 只允许读取 `raw_tushare.etf_minute_bar`；测试扫描 SQL/模块，证明没有任何 `ops.*`、Serving 或其它 Prod 表。

### 24.3 Raw/Silver writer

```text
tests/test_etf_mins_raw_writer.py
tests/test_etf_mins_silver_writer.py
tests/test_etf_mins_checks.py
```

正向：完整 expected 集合、合法 known_non_required、11 字段、五频、同目标复用、Raw/Silver 完全等价。

负向至少包括：

- 历史 Bootstrap 中 expected 缺代码、部分频率缺失能落 Raw 并进入 N3 issue；不得因此写 Silver。日常链在启动前由 coverage evaluator 返回 not-ready；`unexplained_new` 在两条链的 Raw 提升前都阻断。
- 历史 frozen `trade_date + freq` 源端零行时生成 schema 正确的显式零行 Raw 文件；日常链不会在 coverage 未完成时生成这类文件。
- 批次明细出现 frozen 日期外的行、存在未分配源行，或 source/staging/Raw 行数不闭合时停止。
- 代码在 Basic 但目标日早于上市日，不被误算 expected。
- D/P 代码不被误算 expected，实际存在时保留并报告。
- Basic 版本在 run 中途变化，仍使用冻结版本。
- duplicate/null key、date/freq/exchange mismatch。
- invalid OHLC、负 vol/amount、非有限数、越界时间、N3 网格反例。
- staging 回读失败不触碰旧文件。
- 已有目标语义不同停止，不覆盖。
- Silver 不允许 WHERE 删除、去重、填空、舍入或修值。
- Silver metadata 必须继承目标日 Raw materialization 已冻结的两个 Basic hash、两个 `observed_at` 和 reference fingerprint，并从精确绑定同一 Raw materialization 的已通过 `bar_domain` check evaluation 继承 policy version、decision 和 reason codes；必须以正式 Raw 文件复算校验，不得从执行当天最新 Basic 重新拼装历史引用，也不得在 Silver writer 内重跑 N3。
- partitioned check event 必须带正确 partition。
- 同日五频 `bar_domain` 只建立一个 DuckDB connection/共享 evaluation，发出五个 `blocking=True` checks；green/WARN passed，blocked failed，metadata 都绑定当前 Raw hash 和 policy。
- 某日 N3 blocked 后，该日 Raw 文件保留；Raw 和 Silver Sensors 都停在该日，不越过继续推进。
- 正式 Silver job selection 包含五个 Raw assets 的 checks，但不包含 Raw assets；Raw check 失败时 Silver steps 不执行，通过时才生成 Silver。
- 两个分钟 job 都使用 `in_process_executor`，测试通过正式 `Definitions` 解析 job，断言 selection 与 executor，不用只 import module 的方式冒充验收。

### 24.4 Readiness/Sensors

```text
tests/test_etf_mins_lake_readiness.py
tests/test_etf_mins_sensors.py
tests/test_etf_mins_continuity_performance.py
```

必须覆盖：

- window-before-heavy-work。
- 10 日 true batch，记录 connection/SQL/file count。
- 文件缺失可选；文件存在但 `file_contract/request_scope/bar_domain` 任一失败都 not-ready，不自动覆盖或越过。
- Basic 不新鲜、Prod 物理 coverage 不完整或 probe 异常时零 RunRequest。
- 一 tick 最多一个 RunRequest，最早日期优先，不越过空洞。
- Silver Sensor 不访问 Prod/Tushare。
- 不调用逐日 Dagster readiness；Raw lineage 只允许五次有界 materialization metadata 批量读取，禁止分钟 check history 和其它分钟 event 深扫；Raw 选中目标后允许既有 latest-only Basic selector 读取两层 Basic 最新 materialization 与各自 checks。
- cursor 小于 8 KB。
- Raw/Silver Sensors 分别调用 `batch_etf_mins_raw_lake_readiness` 与 `batch_etf_mins_silver_lake_readiness`；Raw batch 完整复刻三项 checks，只消费已批量恢复的 evidence，计算 helper 本身不依赖 Dagster instance。

### 24.5 Bootstrap/保护门禁

```text
tests/test_etf_mins_bootstrap.py
tests/test_etf_mins_bootstrap_cli.py
tests/test_etf_mins_pre2026_protection.py
```

必须覆盖：

- dry-run 无 Lake/event 写入。
- 正式 plan/report 必须在 operation staging；P0 `/private/tmp` 探索报告不能作为 apply 输入。
- 日期、文件、查询、磁盘预算超限 fail-closed。
- 首次 2026 plan 的 protection mode 必须是 `not_applicable/null`；2025 及以前 plan 必须是 `protect_trade_date_gte_2026_01_01` 且保护清单 hash 非空，反向组合全部拒绝。
- plan 使用 1 条水位 coverage；Raw apply 每个 20 日单频批次恰好 1 条明细 SQL，实际总数与 frozen query budget 一致。
- checkpoint 续跑，成功文件复用，冲突停止。
- plan 只能输出 `missing/present_structurally_valid_uncompared/present_invalid`；只有 apply 单次明细导出后才能输出 `added/reused/conflict-stop`。
- Raw apply 不要求 N3 已关闭、不写 Silver/event，也不对 Prod 做全量预审计。
- Raw apply 只有全部目标闭合才生成 `finalized_raw_manifest.parquet/raw_final_report.json`；raw-observe 遇到 operation、plan、manifest、checkpoint、文件或报告 hash 不一致时停止。
- 每个 frozen 日期/频率都有物理 Raw；零源行文件可回读、schema 正确并进入 N3，unexpected date/unassigned row 失败。
- Raw observe 只读取本地 Raw/Basic/交易日历，只生成 profile/issue/建议，不生成 decision 或 `silver_eligible`。
- Raw decide 只接受已登记并经测试的批准 policy；decision manifest 精确覆盖所有 Raw 目标。
- grid profile 先观察再分类；P7A 与 P7B 之间所有分区为 `unclassified`，不回滚 Raw，但阻断 ready、Silver 和日常 Sensors。
- Silver apply 只消费 `silver_eligible=true`，blocked/未知 decision 都零写入。
- Silver apply 只有在全部 Raw/Silver 文件集合、行数、主键和 11 字段物理对账闭合后才生成 `physical_final_report.json`；报告必须绑定 operation、plan、Raw/N3/manifests hashes，并按 protection mode 校验保护清单或显式 `not_applicable/null`，任一不匹配都停止。
- `requested_end_date=2025-12-31` 允许，`2026-01-01` 拒绝。
- 候选行或目标路径混入 2026 拒绝。
- 写前/写后保护 manifest 零变化。
- finalized Raw manifest 同时包含 `added/reused`；缺失 Silver 即使对应 Raw 是 reused 也会进入 Silver work manifest。
- 首次只注册 `2026-01-01..execution_watermark_date` 内 Silver SSE 开市日；2025 及以前只注册获批 plan 日期。分区 apply 不写 Lake/event，重复执行只复用。
- event apply 在任一目标动态分区未注册时零写入。
- partitions/events 只消费同一 operation 的 `physical_final_report.json`；operation/hash 不一致时零写入。event apply 不写 Lake，checks 只限最近 20 日。

### 24.6 Catalog 与静态门禁

扩展现有治理测试，断言：

- 12 个 asset 都在 `LAKE_ASSET_CATALOG`。
- schema、path、partition model、checks 与 Definitions 一致；分钟 Raw Catalog 精确登记三类 blocking checks，`bar_domain` 必须存在且 `blocking=True`。
- Silver Basic/分钟字段覆盖对应 Raw。
- jobs 只有 selection。
- sensors 使用统一 run key、request、cursor builder。
- 正式 defs 无裸 `duckdb.connect()`、无 Python 明细循环写 Parquet。
- ETF Prod SQL 无代码过滤；ETF 分钟代码不 import `src.foundation`、`src.ops`。
- Catalog/definition 的 dataset、domain、source、contract、ingestion、path、checks 与第 19 节完全一致；名称映射同时包含 `etf_basic/etf_mins`。
- 正式 run config、serialized reference、plan identity 和 materialization metadata 不含 Dagster `storage_id`。
- 没有 active pool、current pointer、旧 Lake 或 Kopia 字符串回流。
- asset/job/sensor/check descriptions 非空且符合第 19.4 节中文合同；长路径 stdout 只使用登记里程碑，不泄露 conninfo/SQL/全量列表。

---

## 25. 开发切片

每个切片单独 review、单独验收；不得一次性全做。

### P0：治理、源合同和性能基线（已完成）

改动：技术方案/LLD、真实 Basic 受控验证、`.SH/.SZ` 分钟 exchange 有界样本、单日/最多 10 日 coverage 只读查询原型，以及经批准的小批次 Prod Raw 只读导出 profiling。不得修改生产代码、Prod `ops.*` allowlist、正式 Lake 或 Dagster instance。

完成条件：N1/N2/N4/N5 已按本文冻结；N6 只保留为 P10 启用门禁；N3A 输入输出与 N3B 拍板边界已确认；实际 `TushareResource` 的 `offset=0/5000`、exchange 比较映射、单日/最多 10 日共用 coverage 查询形状、两类 Prod 只读查询策略、样本耗时和 batch 行数都有有界真实证据。P0 不实现分页或 coverage 生产代码，不提前要求 P2/P4 的 fake 测试。

### P1：Catalog、schema、path、partition 基础合同（已完成）

先更新 registry、schema、path helper、频率/日期/hash 纯函数和专属 dynamic partition，不写 assets。

完成条件：catalog/static/path/schema/hash tests 全绿，定义中还没有可写新 asset。

执行结果：已登记 12 条 contract-only Catalog entries 和 4 个 partition models；已落地 4 份字段 schema、6 个正式/候选路径 helper、ETF Basic 内容/请求范围 hash、分钟频率/日期/exchange 比较纯合同，以及专属 `cn_a_etf_mins_trade_days`。现有 registry-first 治理测试明确把这些条目标记为 planned，`readiness=False`；本阶段没有新增 asset/check/job/sensor，也没有加载或访问正式 Dagster instance、Prod DB、Tushare 或正式 Lake。

### P2：ETF Basic Raw（已完成）

原样复用通用 full-file helper 的 `limit/offset` 短页分页，实现 Tushare staging、全页校验、Raw hash、不可变提升、三个 Raw checks 和 Raw job。不增加 ETF 专属页数/行数熔断，不修改通用 helper，也不得在 ETF asset 复制分页循环；Sensor 统一留到 P10。

完成条件：临时目录 fixture 和经批准的最小真实 Tushare 快照完成 source/raw 行数、字段、主键、hash 对账；不写正式 Lake，除非另行授权。

执行结果：已实现 `raw_tushare_etf_basic`、`raw_tushare_etf_basic_source_contract_check`、`raw_tushare_etf_basic_key_domain_check`、`raw_tushare_etf_basic_content_hash_check` 和 `raw_etf_basic_update_job`。Raw 没有业务 config，固定以 `{}` 和显式 14 字段调用未修改的 `fetch_tushare_full_file_to_raw`；候选按 Raw schema 两次回读复算 hash 后，只允许 `write_new/reuse_existing`，同 hash 路径内容冲突使用 `etf_basic_snapshot_conflict` 停止。测试已覆盖正常短页、5,000 行边界、第二页失败、空结果、列漂移、跨页重复、状态/后缀/exchange 错误、`.OF` 保留、hash 回读、等价复用、新版本和冲突停止；三项 checks 均为非分区 `blocking=True`，Raw job 只选择该资产和三项 checks。正式 Definitions 已通过 `dg check defs`。

真实临时验收：2026-08-30 在 `/private/tmp` 通过实际 `TushareResource` 拉取 1,829 行，写入 Raw 仍为 1,829 行、字段顺序精确为 14 列，状态 `D=127/L=1658/P=44`、后缀 `OF=3/SH=1033/SZ=793`，内容 hash `1b68a978cf1fdae5f457da0c899387b8130314256ee10e0636279335f39b8b44` 可从 Parquet 回读复算。该 P2 验收未写正式 Lake、正式 Dagster instance 或 Prod DB；P3 的真实临时验收见下一节。

### P3：ETF Basic Silver 与 latest-only selector（已完成）

实现 Silver SQL、不可变版本、三个 Silver checks、Silver job 和冻结 reference；Sensor 统一留到 P10。

完成条件：`.OF` 精确过滤、D/P 保留、日期/数值标准化、Raw/Silver hash 和两层同日 freshness 全部有正反测试；最新失败、不新鲜或旧 Raw + 新 Silver 均不回退。

执行结果：已实现 `silver_etf_basic`、`silver_etf_basic_source_filter_check`、`silver_etf_basic_key_domain_check`、`silver_etf_basic_content_hash_check`、`silver_etf_basic_update_job`、`EtfBasicRawSnapshotReference`、`EtfBasicSilverSnapshotReference`、Silver run config builder，以及 `select_latest_etf_basic_raw_snapshot_reference` / `select_latest_etf_basic_snapshot_reference`。Silver asset 只接收冻结 Raw 引用，不接收上市状态、日期筛选或 `eligibility_as_of`；日期或 `DECIMAL(12,6)` 转换失败整版停止，候选通过双向 `EXCEPT ALL`、code set、过滤数和 hash 回读后才允许新增或等价复用。三项 Silver checks 均为非分区 `blocking=True`，Silver job 只选择 Silver asset 和这三项 checks。

latest-only selector 对 Raw/Silver 各有界读取一条最新 materialization，每项 blocking check 只读取一条最新终态记录并要求精确绑定当前 materialization；内部 storage id 不进入 reference、run config 或 metadata。两层各自 `observed_at` 必须与 `eligibility_as_of` 同属上海自然日，Silver 必须绑定最新 Raw hash，两个文件的路径和内容 hash 必须回读复算；任一失败都 fail-closed，不按目录、mtime 或旧成功记录回退。测试覆盖 Raw/Silver 任一不新鲜、任一层最新 check 失败、最新 Raw 已变化但 Silver 未跟上，以及 `required_freshness_date != eligibility_as_of`。

真实临时验收：2026-08-30 使用实际 Tushare 快照在 `/private/tmp` 完成 Raw→Silver 闭环，Raw 1,829 行、Silver 1,826 行、精确过滤 3 条 `.OF`；Silver 后缀 `SH=1033/SZ=793`，状态 `D=127/L=1657/P=42`。Raw hash `1b68a978cf1fdae5f457da0c899387b8130314256ee10e0636279335f39b8b44` 与 Silver hash `256ad66925266b54c25234c66acde45c9ffbf9e83ebc539a632c1625a52d9166` 均已从 Parquet 回读复算。临时目录已清理；该次 P3 验收未写正式 Lake、正式 Dagster instance 或 Prod DB，P4 的实现结果见下一节，P10 仍未实现。正式 Definitions 加载通过，orchestrator 全量回归为 2,357 passed、833 subtests passed。

### P4：Prod Raw 物理覆盖、SQL 和稳定 Raw validator

实现 P0 已验证查询形状对应的单日/最多 10 日共用 batch coverage evaluator、只读单表 allowlist、纯 SQL builder、供 Sensor 使用的单次五频代码 coverage/reference、单次明细 relation 的本地传输对账、六类集合 SQL，以及只阻断传输/合同/身份污染的 Raw validator。网格只生成诊断，不在本切片先写 blocking 结论；Sensor 本身仍到 P10 才实现。

完成条件：fake 正反样本证明同一 evaluator 同时支持单日和最多 10 日、逐日按 `list_date` 计算 expected、五频缺失返回 not-ready、缺失样本有界、输入超过 10 日拒绝且整个调用只执行 1 条 coverage SQL；其余测试证明 SQL 无 Basic 代码过滤、无日期×频率 N+1、无任何 `ops.*`，validator 对 `unexplained_new` 阻断，对 `missing/grid` 只记录历史 Raw 诊断且不准入 Silver。Raw asset 到 P5、Sensor 到 P10 才实现。

执行结果：已新增 `defs/prod_db/etf_mins.py`、`defs/asset_guards/etf_mins_prod_readiness.py` 和 `defs/asset_guards/etf_mins_lake_readiness.py`，并扩展 `run_contracts/etf_mins.py`。Prod 明细 SQL 只投影 `raw_tushare.etf_minute_bar` 的 11 个字段，按单频和半开时间区间读取，不带 Basic 代码过滤；DuckDB attach 固定 `TYPE POSTGRES, READ_ONLY`。同一 coverage evaluator 接收 1-10 个日期，使用一次参数化 SQL 返回最多 50 个 `trade_date + freq` 结果，逐日按 `list_date <= trade_date` 计算 expected，缺失样本固定最多 20 个；超过 10 日在打开 Prod 连接前拒绝。

五频全绿后生成的小型 `EtfMinsProdCoverageReference` 只绑定日期、Basic fingerprint、expected count/hash、五频计数、观测时间和自身 fingerprint，不携带代码全集、SQL 或 storage id；Raw 侧只做纯本地复核，不重新查询 Prod。稳定 Raw validator 在同一个 DuckDB connection 中对 source/candidate 做 11 字段 schema、双向 `EXCEPT ALL`、行数、主键、日期、频率、exchange 和六类 Basic 集合对账；`unexplained_new`、传输或稳定合同错误阻断，`missing`、价格/成交量、宽边界时间和相邻 bar gap 只记录为 N3 诊断。所有结果继续保持 `policy_state=unclassified`、`silver_eligible=false`，没有提前冻结 N3B。

验收：P4 与相关 ETF/治理/股票分钟复用回归共 188 passed、585 subtests passed；orchestrator 全量回归为 2,380 passed、833 subtests passed；Ruff 和 `git diff --check` 通过。没有访问 Prod、正式 Lake 或正式 Dagster instance，没有新增 Asset、Job、Sensor、Bootstrap CLI，也没有执行任何正式 Dagster 命令。

### P5：分钟 Raw writer 与稳定 validator 集成

实现五频共享 writer、staging、稳定候选 validator、冲突停止和元数据 helper，暂不把未知网格口径注册成正式 blocking check，也不启用日常 Definitions。

完成条件：临时湖 + fake/read-only source 样本通过；每个 Raw writer 只执行一次明细查询、不执行 coverage/fingerprint 查询，五频调用合计最多五条明细 SQL；`missing/grid` 被记录但不阻断 Raw，`unexplained_new` 和传输/合同错误阻断；未启用 Sensor，未写正式 Lake。

执行结果：P5 当时新增但尚未注册到 Definitions 的 `defs/assets/etf_mins.py`，提供 `write_raw_etf_mins_partition_from_prod_db(...)`、`EtfMinsRawWriteResult` 和 `build_etf_mins_raw_materialization_metadata(...)`；该模块已在 P8 注册为正式资产定义。writer 先按 content-addressed 路径回读冻结 Basic Raw/Silver，复算两层 hash、请求集合 count/hash，并在存在日常 coverage reference 时只做本地引用复核；随后复用 P4 的显式列 SQL、只读 attach 和稳定 validator，在一个 DuckDB connection 中完成一条单频明细查询、staging Parquet、`hive_partitioning=false` 回读、source/candidate 双向 `EXCEPT ALL`、六类集合和目标内容比较。正式目标不存在时只允许 `os.replace()` 新增，语义相同只复用，任何内容冲突停止且保留候选；成功后记录正式文件 SHA-256，失败不会触碰已有正式文件。

P5 同时保留了已确认的两种调用语义：日常调用必须携带全绿 coverage reference，若单次明细结果为零或仍缺 expected code，则以 reference/candidate 自相矛盾停止且不重查 Prod；历史调用不带该引用，`missing`、grid gap、数值域诊断和 schema 正确的显式零行文件均可落 Raw，但结果固定为 `policy_state=unclassified`、`silver_eligible=false`。P5 开工时还修正了 P4 validator 手写第二份 `XSHG/XSHE` 的偏差；validator 现只消费集中映射，并有静态测试阻止重复映射回流。

验收：临时湖 + fake/read-only source 证明五频合计恰好 5 条明细 SQL、每个 writer `query_count=1`，没有 coverage/fingerprint 第二次查询；正反样本覆盖 Basic 文件漂移在查询前停止、staging 回读损坏、传输/身份阻断、`unexplained_new`、等价复用、冲突停止、历史 `missing/grid` 和显式零行 Raw。专项与治理回归为 229 passed、432 subtests passed；orchestrator 全量回归为 2,388 passed、833 subtests passed；Ruff 通过。没有新增 active Asset/Check/Job/Sensor/Bootstrap CLI 或配置项，没有访问 Prod、正式 Lake 或正式 Dagster instance，也没有执行任何 Dagster 命令。

### P6：Bootstrap plan 与 Raw apply

先实现只读 frozen plan、目标冲突/空间/查询预算和 protection mode 合同；首次 2026 范围显式不启用零变化保护，P11 才生成 2026 年及以后 Raw/Silver 保护清单。单独授权后按频率/20 日批次写 staging、执行稳定门禁、提升 Raw 并逐文件 checkpoint。

完成条件：每个 20 日单频批次只有一次明细查询，source/staging/Raw 行数、范围、hash 和文件集合闭合，每个 frozen 日期/频率都有普通或显式零行 Raw；全部目标完成后才生成 `finalized_raw_manifest.parquet/raw_final_report.json`；N4 截止日确定，protection mode 与范围匹配，若为 P11 模式则 2026 年及以后 Raw/Silver 保护清单零变化；不写 Silver，不补事件，不宣称 Raw ready。

执行结果：已新增 `defs/bootstrap/etf_mins_bootstrap.py` 与 `etf_mins_bootstrap_cli.py`；P6 完成时 CLI 只开放本阶段的 `plan/raw-apply`，P7A 完成后才按阶段增加 `raw-observe`。plan 固定 latest-only Basic 双 hash/双观测时间、请求集合、动态水位、交易日、五频、目标结构预检、查询/文件/空间预算和 protection mode；水位只执行一次最多 10 个 SSE 开市日的五频 coverage，不读取 TaskRun。plan 只把既有目标分为 `missing/present_structurally_valid_uncompared/present_invalid`，不会在没有明细来源时提前声称可复用或冲突；正确 schema 的零行文件属于结构有效，逐文件缺列或类型漂移属于 invalid。P7A 开工审计补齐了报告证据链：Raw 完成报告现在同时保存 operation 内 plan/checkpoint 相对路径并纳入自身 hash，复用完成报告时要求它们与本次显式输入精确一致；不改变 plan fingerprint、动态水位或 `plan -> 审阅 -> raw-apply` 两次授权边界。

raw-apply 只消费冻结 plan，不重算水位或 coverage。它按频率和最多 20 日串行执行一条 Prod 明细查询，在 DuckDB relation 内完成范围分配，再按冻结日期 COPY 普通或显式零行 candidate；随后复用 P5 的 Basic relations、稳定 validator 和 11 字段双向 `EXCEPT ALL`，逐文件执行 `added/reused/conflict-stop`。每个文件完成后原子写 checkpoint；尚未完成批次保留 source Parquet 供续跑，整批完成后先验证 source receipt，再把该批目录原子移到 cleanup 名称并只删除本操作生成的两个临时文件，避免 staging 留下第二份全量历史。进程在查询前、批内、整批完成后或最终报告前中断都可续跑；checkpoint/receipt/hash、已完成正式文件和 Basic reference 任一漂移都会停止。

每批 checkpoint 直接保存 source/staging/Raw 行数、source scope/hash/时间范围、added/reused/zero-row、查询次数、导出耗时和临时空间峰值；finalized manifest 使用固定列序和逻辑行 hash，不依赖 checkpoint JSON 的键顺序；final report 只保存 operation 内相对 manifest 路径，并补充正式 Raw 实际空间增量。只有全部目标和批次汇总闭合、实际明细查询数精确等于 `5 × ceil(D/20)`、正式 Raw 文件 hash 未变且适用的 2026 年及以后 Raw/Silver 保护清单前后一致时，才生成不可变完成报告。

验收：临时湖 + fake/read-only source 覆盖一次 bounded coverage、21 日十批查询预算、中断续跑且不重复查询、查询前失败留下空目录后的续跑、整批临时 source 清理、最终报告前失败后的 checkpoint 收尾、显式零行、逐文件 schema 漂移、Basic 跨批漂移、等价复用、内容冲突、完成后正式文件漂移、绝对 staging 路径不进入报告身份、10,000 文件上限，以及 2025 年及以前模式对 2026 文件的 hash 保护。ETF Basic + 分钟专项与治理回归为 233 passed；orchestrator 全量回归为 2,408 passed、833 subtests passed；Ruff、格式和文档完整性检查通过。没有访问 Prod、正式 Lake 或正式 Dagster instance，没有执行 Bootstrap CLI、Dagster job、动态分区或事件写入；因此本阶段完成的是代码和隔离验收，不是正式数据搬运。

### P7A：本地 Raw N3 observation/profile

实现第 14.4/20.5 节的 profile、issue、observation summary 和 proposed policy。只读正式 Raw/Basic/交易日历，不访问 Prod；异常回查清单另行执行。

完成条件：全部 Raw 目标都被 observation manifest 覆盖；扫描文件/行/字节、SQL 数、spill 和耗时有真实报告；没有 decision、`silver_eligible` 或生效 policy。

执行结果：已新增 `defs/bootstrap/etf_mins_raw_observation.py`，并只在既有 Bootstrap CLI 中增加 `raw-observe --raw-final-report-path ... --output-dir .../raw-observe`。入口不接 Prod、Dagster instance、写湖确认或 policy 参数；CLI 的 raw-observe 分支也不构造 `ProdPostgresResource`。它先复用 P6 完成报告证据链，验证 plan/checkpoint/manifest/Raw/Basic/交易日历，再用一个 DuckDB connection 和两次分钟 Raw 深扫描生成 6 个 Parquet、observation summary 与 proposed policy；其它聚合只读小型 manifest/profile。issue 明细固定为 16 类 observation reason code、每类最多 20 个稳定样本，总行数同时受 `target_file_count × 16`、200,000 行和 256 MiB 限制，超限停止而非截断。

所有 Parquet 都带 `schema_version/input_manifest_hash`；summary 和 proposal 都带输入 hash 与自身内容 hash。partition observation 只写 `policy_state=unclassified`，不含 decision/`silver_eligible`；proposal 明确 `effective=false/requires_admin_approval=true`。输出使用同 operation 候选目录和目录级原子提升，既有完整结果按 hash 复用，冲突不覆盖。隔离验收只使用最多 2 个日期、5 个频率和极小合成 Parquet，覆盖普通行、五频显式零行、跨日期 clock boundary、数值域/网格事实、hash 漂移、路径边界和幂等；专项 CLI/观察测试为 10 passed，orchestrator 全量回归为 2,414 passed、833 subtests passed，Ruff、Definitions 加载和文档完整性检查通过。

2026-08-31 经逐阶段批准，首次正式 operation `etf-mins-bootstrap-20260831-01` 已完成 frozen plan、Raw apply 与 raw-observe：水位冻结为 `2026-08-28`，159 个交易日、5 个频率、795 个 Raw 文件全部新增，Prod 明细共 40 次有界查询，source/正式 Raw 均为 77,079,483 行，没有复用、冲突或零行文件。正式 P7A 只读这 795 个 Raw 文件，用 2 次深扫描和 17 条分析 SQL 在 44.45 秒内完成，DuckDB 临时空间峰值约 7.50 GB；6 个 Parquet profile、summary 与 proposal 全部闭合。真实观察中没有空分区、expected code 缺失、合同/身份/数值域/off-session/边界异常；五频所有时钟点覆盖率均为 100%。1,200,615 个 code-day-freq 各有一个标准午休 gap；22,404,721 根零成交 bar 占 29.067%，其中 57 个 ETF-day（33 个代码、42 个日期）在五频均为整日零成交。上述事实已经关闭 P7A 的正式报告门禁。

### P7B：N3 policy freeze 与 decision manifest

管理员审阅 P7A 真实报告并拍板后，冻结 issue→blocking/WARN 映射、阈值、例外、reason codes 和 `gap_policy_version`，实现 raw-decide 与正反测试。

完成条件：全部 Raw 目标都有确定 decision；policy/hash 可复算；blocked、WARN 和 green 样本都能解释，Silver 才可进入 P8。

执行结果：已把管理员批准的 `etf_mins_gap_policy_v1` 固化到 `defs/run_contracts/etf_mins.py`，完整登记五频精确时钟网格、blocking/WARN reason codes 和可复算 policy hash；P7A 的 16 类 observation reason code 也收敛到同一合同。新增 `defs/bootstrap/etf_mins_raw_decision.py` 和既有 CLI 的 `raw-decide` 子命令。入口只接收 `raw_observation_summary.json`、登记 policy version 和同 operation 输出目录，不构造 Prod resource、不读取 Raw、不写正式 Lake/Silver/event。

decision evaluator 先验证 N3A summary/hash 与 6 个小型 Parquet 的 hash、size、row count、schema version、input manifest hash 和业务主键，再用 DuckDB 集合 SQL 生成每个 `trade_date + freq` 一行的 decision manifest。它保留全部 16 类观察计数，并新增逐分区 `minute_grid_contract_anomaly_count`、只作对账证据的 `global_grid_contract_anomaly_count` 与 `full_zero_volume_etf_day_observed_count`；标准午休 gap 和普通零成交 bar 不升级为 decision reason。逐分区网格异常只阻断实际异常日期，同频其他日期不受牵连；全局异常无法由 code-day profile 定位时直接停止。输出先写 candidate，再原子提升；完整既有结果只允许按 observation/policy/manifest/summary hash 等价复用，部分输出、内容冲突、观察漂移或 policy 漂移全部停止。

隔离测试只使用最多 2 个日期和 5 个频率的合成分钟数据：证明精确午休网格为 green，五频整日零成交为 WARN 且可准入，单频全零仍为 green，缺少一个非午休时点只阻断实际异常日期、不会误伤同频另一日期，价格域异常 blocked；同时覆盖未知 policy、错误输出目录、operation id 错配、N3A artifact hash 漂移、policy hash 漂移、decision 文件冲突和幂等复用。P7B 落地时 ETF 专项为 30 passed，本阶段文件 Ruff 通过；orchestrator 全量回归为 2,419 passed、833 subtests passed。

2026-08-31 经单独授权，operation `etf-mins-bootstrap-20260831-01` 的正式 `raw-decide` 已完成：795 个分区中 585 green、210 WARN、0 blocked，795 个全部 `silver_eligible=true`。210 个 WARN 精确覆盖 42 个日期的五个频率，唯一 reason 是 `full_zero_volume_etf_day_observed`；对应 57 个 ETF-day，按五频展开为 285 次观察。执行未访问 Prod、未重扫 Raw，使用 16 条小型 profile 分析 SQL，耗时 0.147 秒。observation/policy/manifest/summary 内容 hash 分别为 `a1a50b12fd21108d4faf7293d37e438159cf7ed1a93bec5c50707e0e2b118f9d`、`c2ac820cdb1436f84c56c5c8bd529a8384ed95ac17ec90eaa31c89d34063bd1c`、`934494a04897907f0a61e0d0994b740157434e7a9d8bc404ca6f03de7ad8588c`、`cc7f39a7c7862944a416b157bf679d4a67bd367ac6dc0f5234541c9657c396a2`。逐频均为 117 green + 42 WARN，795 个 `trade_date + freq` 主键唯一，全部绑定同一 observation/policy hash，网格异常计数为零且没有候选目录残留。正式执行只写 operation staging 下的 decision 两件产物，未写 Silver、正式 Lake、Dagster instance、动态分区或 event。

### P8：分钟 Raw/Silver assets/checks/jobs 与 Bootstrap Silver apply

在 N3 policy 冻结后实现五频 Raw/Silver asset factories、Raw 三类 blocking checks、两类 Silver blocking checks、两个 jobs、同日五频单次 `bar_domain` evaluator，以及从 finalized Raw manifest 构造 Silver work manifest、完成物理集合审计并生成 `physical_final_report.json` 的历史入口。

完成条件：11 字段两个方向 `EXCEPT ALL=0`，没有修值或删行；blocked/未知 decision 分区零 Silver 写入且日常连续性停在该日；五个 `bar_domain` evaluations 共用一次扫描，正式 Silver job 的 Raw check 失败会阻断 Silver steps；报告链 hash 和 Raw/Silver 物理集合闭合后才生成 `physical_final_report.json`。

执行结果：已实现并由正式 Definitions 自动发现五个 Raw assets、五个 Silver assets、15 个 Raw blocking checks、10 个 Silver blocking checks和两个 in-process jobs。五个 `bar_domain` evaluations 由一个 multi-asset check 在同一 DuckDB connection 中生成；正式 Silver job 不包含 Raw writer，五个 Silver 节点分别依赖同频 `file_contract/request_scope` 和共享 `bar_domain`，任一门禁失败都会阻断对应 Silver。Silver materialization 的 Basic/Raw lineage 来自当前 Raw materialization，policy/decision/reasons 只来自精确绑定该 Raw storage id 且已通过的 `bar_domain` evaluation，Silver writer 不重跑 N3。

Bootstrap 已增加 `silver-apply`：只消费同 operation 的 Raw 完成报告、N3A summary、N3B summary/decision manifest 和已登记 policy，不构造 Prod resource；从完整 finalized Raw manifest 生成 Silver work manifest，只处理 `silver_eligible=true`，目标只允许新增或 11 字段双向等价复用，冲突不覆盖，blocked 分区要求 Silver 文件不存在。每个目标完成后原子更新 checkpoint，全部物理集合、Raw/Silver 行数与双向等价、候选清理和报告 hash 闭合后才生成 finalized Silver manifest 与不可变 `physical_final_report.json`。隔离湖只用最多 2 个日期的五频合成数据，覆盖 green/WARN/blocked、已有等价文件、冲突不覆盖、显式确认、断点复用、正式 Definitions 完整发现与 job blocking 依赖；ETF 专项测试为 146 passed，orchestrator 全量回归为 2,427 passed、833 subtests passed。该代码验收阶段没有访问 Prod、正式 Lake 或正式 Dagster instance，也没有提前执行正式 `silver-apply`。

2026-08-31 经后续单独授权，operation `etf-mins-bootstrap-20260831-01` 的正式 `silver-apply` 已完成。写前只读预检确认 159 个交易日、5 个频率、795 个 Raw/decision 分区一一对应，77,079,483 行全部 `silver_eligible=true`，正式 Silver 目标全部缺失、无冲突或残留 candidate，可用空间约 2.52 TB；执行未访问 Prod 或 Dagster instance。795 个目标全部以 `added` 原子提升，0 reused、0 blocked、210 WARN，Silver 总行数与 Raw 同为 77,079,483，总文件字节数同为 1,155,673,309；从 work manifest 生成到 final report 约 100 秒。Silver work manifest hash 为 `97838e9d7e0e8ae105249fcf24952702392ea117968de827e5f3e6efe0fbe3d5`，finalized Silver manifest hash 为 `6976a4ba45dec00f4a3130795987bd6134c1a32706c1c71d8f807d2d98c4686d`，checkpoint hash 为 `a98851757edc313bd160224bcfe5cd0df9698173a0da1a5da0b33bdbe7d14562`，physical final report hash 为 `3c0814e25b2589e829a3c7418e86f16c83a8e5983110d327c2de8e32ec434909`。独立 post-audit 复算三个报告/manifest hash 全部通过，正式文件集合 795/795、缺失/额外/hash 漂移均为 0，聚合行数闭合；抽查首、中、尾三个日期五频共 15 对 Raw/Silver 双向差集均为 0，Silver staging 残留文件为 0。此次执行未注册动态分区、未写 Dagster event、未启用 Sensor，P9 边界保持不变。

上段“未注册动态分区、未写 Dagster event”只描述 P8 `silver-apply` 刚结束时的阶段边界；当前 P9 正式结果以本节为准。

### P9：历史动态分区与 Runless events

只消费 P8 生成并验收的 `physical_final_report.json`：先单独 dry-run/授权注册历史动态分区，再单独 dry-run/授权补 materialization 和最近 20 日 checks，最后做 post-audit。任一 operation/hash 漂移或目标分区未注册时不得写入。

执行结果：P9 代码与隔离验收已完成。`partitions` 默认 dry-run，确认后只向专属 `cn_a_etf_mins_trade_days` 增加缺失日期并写后复核；`events` 默认 dry-run，确认后只补缺失的 Raw/Silver materialization 和最近 20 日正式 checks，`--post-audit` 与写确认互斥。两个入口都会从 `physical_final_report.json` 重新核验整条 P8 证据链和全部正式 Raw/Silver 文件 hash；等价事件复用，非等价事件、文件漂移、未注册分区或预算超限都在写前停止。实现不创建第二套模块、锁或状态表，不访问 Prod，不写 Lake，不运行 job/sensor，也不删除或覆盖历史事件。

隔离验收使用最多 2 个日期的五频合成文件和临时 Dagster instance，证明：分区写入需要显式确认且幂等；事件必须等待全部分区注册；全准入、blocked、等价复用、materialization/check 冲突、正式文件漂移和 post-audit 均有正反测试；旧 `raw-apply` 的负向门禁已收窄到真实 Raw 调用链，继续证明它不会登记分区或事件。ETF 专项回归为 89 passed，orchestrator 全量回归为 2,432 passed、833 subtests passed，Ruff 通过。该代码验收阶段没有读取或写入正式 Dagster instance；随后正式执行结果如下。

2026-08-31 经逐阶段单独授权，operation `etf-mins-bootstrap-20260831-01` 的 P9 正式执行闭合：

1. `partitions` dry-run 用 3.44 秒复核 1,590 个正式文件和报告链，确认计划 159 个 SSE 交易日、已存在 0、待新增 159；绑定 physical report hash `3c0814e25b2589e829a3c7418e86f16c83a8e5983110d327c2de8e32ec434909` 和 plan fingerprint `3ed987fe5ab57635124bacaefd5d5e2a374e41cbce9e3105ca10feeb8f9b1658`。
2. `partitions --confirm-partition-write` 用 3.22 秒向 `cn_a_etf_mins_trade_days` 新增 159 个日期，写后已存在 159、缺失 0；没有写 Lake 或事件。
3. `events` dry-run 用 3.46 秒验证 795 个 Raw + 795 个 Silver 文件共 2,311,346,618 字节，执行 10 次 materialization history 和 25 次 check history 批量查询，确认待补 1,590 条 materialization 与最近 20 日 500 条 checks，已有等价均为 0、无冲突。
4. `events --confirm-event-write` 用 28.27 秒追加 795 条 Raw materialization、795 条 Silver materialization 和 500 条 blocking checks，写后待补均为 0、等价数量分别为 1,590/500；没有创建 Dagster run。
5. `events --post-audit` 用 4.07 秒再次核验全部文件、分区和事件身份，确认待补为 0；首中尾抽样日期为 `2026-08-03`、`2026-08-17`、`2026-08-28`。全过程未访问 Prod、未写 Lake、未运行 job/sensor，分钟 Sensors 继续保持未启用。

### P10：分区与更新 Sensors

实现 true-batch readiness、五个默认 STOPPED Sensors，完成本地静态/隔离测试。

实现结果：五次有界 Raw materialization metadata loader 已按五个 Raw asset 各一次查询恢复最近 10 日最多 50 个分区的原始 Basic reference；`batch_etf_mins_raw_lake_readiness(...)` 在一个 DuckDB connection 中复算 file contract、冻结 request scope 和 N3 bar domain，`batch_etf_mins_silver_lake_readiness(...)` 直接从最多 50 对 Raw/Silver 文件复算 Silver 合同与双向等价。两个计算 helper 都不接收 Dagster instance，也不读取 check history。一个分区注册 Sensor、两个 Basic Sensor、两个分钟 Sensor 已进入正式 Definitions，全部默认 `STOPPED`；N6 门禁统一为上海时间 `21:00（含）—24:00（不含）`，并位于五个 Sensor 的任何资源或状态访问之前；Raw 只在窗口内选中目标后消费一次五频 coverage，Silver 路径不引用 Prod。

隔离验收只使用单日五频合成 Parquet，没有同步全量数据；正反样本覆盖原 Basic reference 恢复、10 日上限、缺 materialization、Raw/Silver ready、Silver 内容冲突、已有 Raw check 失败不覆盖、Silver 停在 Raw 失败日、单次 coverage 和小 cursor。N6 测试另覆盖 `20:59:59` 窗口外五个 Sensor 零资源/零 Dagster/零 DuckDB/零 Prod 访问、`21:00` 与 `23:59:59` 可进入，以及次日 `00:00` 重新关闭。上述表述只描述 P10 代码与隔离验收阶段；当时没有读取 Prod、正式 Lake、正式 Dagster instance，也没有运行或启用 Sensor。正式启用结果如下。

正式启用与首日验收结果：2026-08-31 经逐层授权，五个 Sensor 全部在正式实例启用。当天 Basic Raw run `cbd341b1-0f60-4001-9b80-aa182787bee8` 与 Basic Silver run `a21d7bab-cb48-4c99-a29c-0b499d78b03e` 已分别成功并通过各自三项 blocking checks；对应 Sensor 只返回 `all_ready`，没有重复请求。交易日 Sensor 将 `2026-08-31` 注册到 `cn_a_etf_mins_trade_days`，动态分区总数由 159 增至 160。

分钟 Raw Sensor 对当天执行一次五频 coverage 后触发 run `e4b97bf8-e528-40fc-af86-10f152a5452a`。该 run 为 `2026-08-31` 生成五个正式 Raw 文件：`1min=396,927`、`5min=80,703`、`15min=27,999`、`30min=14,823`、`60min=8,235`，合计 528,687 行；15 项 `file_contract/request_scope/bar_domain` blocking checks 全部通过。分钟 Silver Sensor 随后触发 run `55f90427-e3c9-4954-9798-11343e5c7e48`，生成五个正式 Silver 文件，逐频与 Raw 行数一致；同一 run 重新执行的 15 项 Raw checks 和 10 项 Silver checks 共 25 项全部通过。2026-09-01 06:59 结案反查确认五个 Sensor 均为 `RUNNING`，四类 ETF update job 活动任务均为 0。至此 P10 的“日常最多六条 Prod SQL、最近 10 日连续性、最早缺口推进、分层 fail-closed 和自然生产日观察”完成条件闭合。

### P11：2026 年以前独立补录（已完成）

在 P6-P9 主链验收后，使用第 21 节保护合同单独计划、授权和执行；下游消费完整 finalized manifest，按缺失/等价/冲突处理 Silver 与事件，并证明 2026 年及以后 Raw/Silver 文件写前写后零变化。正式 plan 前暂停两条分钟 Sensor 并确认分钟 update jobs 无活动运行，直至同一 operation 的 `events --post-audit` 完成；Basic 与交易日 Sensor 不暂停，验收通过后恢复分钟 Sensor。

单个 frozen plan 仍受 10,000 个目标 Raw 文件上限约束。若完整历史范围超限，按连续、互不重叠的日期段拆成多份 plan；每份分别冻结 Basic、水位、查询/空间预算、保护清单和 plan fingerprint，串行完成 Raw→N3→Silver→分区→事件后再进入下一份。不得让相邻计划重叠，也不得为了省审批把多个 plan 合并到一个进程并行写。全部计划完成后，对其日期并集做一次总文件集合审计，并再次证明 2026 年及以后 Raw/Silver 保护清单零变化。

2026-09-01 至 2026-09-02，经逐阶段授权，operation `etf-mins-bootstrap-2025-20260901-01` 完成 `2025-01-01..2025-12-31` 正式补录：

1. `plan` 冻结 243 个 SSE 交易日（`2025-01-02..2025-12-31`）、5 个频率、1,648 个可请求代码和 1,215 个目标文件；计划 1 次 coverage 与 65 次 Raw 明细查询，总计 66 次远程查询，plan fingerprint 为 `6f2683a8582c29944bf8b64c48336b92bf006fb00a7d6ef58ffd444ae7a67f68`。保护模式为 `protect_trade_date_gte_2026_01_01`，写前保护清单 hash 为 `e75d5a718fe8f5b1a1f147e40b4c73caf5fada09050c2cdeaa6cad8b53d908c2`。
2. `raw-apply` 实际执行 65 次明细查询，新增 1,215 个 Raw 文件和 93,994,578 行，0 reused、0 零行；正式 Raw 增量为 1,300,080,209 字节。finalized Raw manifest hash 为 `24ef49f1069779d0e88577086488478bb332c545c68b53cc4f3f8b9a40db3121`，Raw final report hash 为 `a1bbf0d3ab8823277cbf423ba6b66aa12eae715cbc2182ed0e0eb39f2afe5e4b`。写后保护清单 hash 与写前完全一致。
3. N3A 只读本地 Raw，用 2 次深扫描和 17 条分析 SQL 扫描 1,215 个文件、93,994,578 行；N3B 不读 Prod、不重扫 Raw，用已批准的 `etf_mins_gap_policy_v1` 将 1,215 个分区判为 605 green、610 WARN、0 blocked，全部 `silver_eligible=true`，唯一 WARN reason 为 `full_zero_volume_etf_day_observed`。observation summary hash 为 `33aa6badb02213aabbede5aac2c6d62d7c7eb3ecd1c7be33e7716a6ad88c5edd`，decision summary hash 为 `0f2d1171d3804e325cef4e8eb7875b8fbe716487956d31e3aa64fc8fd3ef6a9f`，decision manifest hash 为 `bca403f8e84db0018cecc65e4f88db78c844c61297d516661d9259fd197cb874`。
4. `silver-apply` 新增 1,215 个 Silver 文件、93,994,578 行，0 reused、0 blocked；Raw/Silver 11 字段逐文件等价。finalized Silver manifest hash 为 `451f14bb16210290298e0e00793744b6ac4a992f916e697852f5d2942bcb2373`，physical final report hash 为 `08168fbf92233b0f39060ead16ef7458ce8c05b71e09be6ffe467d2ccefb7f76`。独立物理验收覆盖全部 1,215 对文件，并对首、中、尾三个日期共 15 对 Raw/Silver 做双向 `EXCEPT ALL=0` 抽查。
5. `partitions` 先新增 243 个 2025 年交易日，写后计划日期缺失为 0；`cn_a_etf_mins_trade_days` 最终共有 404 个日期，其中 2025 年 243 个、2026 年 161 个。`events` 再追加 1,215 条 Raw 与 1,215 条 Silver materialization，并补最近 20 个交易日 500 条 blocking checks；post-audit 确认待补 materialization/check 均为 0，验证 2,430 个正式文件、2,600,160,418 字节。
6. 全过程没有覆盖正式分钟文件，也没有在 N3、Silver、分区或事件阶段访问 Prod。最终 2026 年及以后 Raw/Silver 保护清单 hash 仍为 `e75d5a718fe8f5b1a1f147e40b4c73caf5fada09050c2cdeaa6cad8b53d908c2`。同一 operation 完成 `events --post-audit` 后，两条分钟 Sensor 按原有正式 origin 恢复；2026-09-02 最终只读审计确认五个 ETF Sensor 各只有一个状态且均为 `RUNNING`，四个 ETF update job 均无活动运行。

---

## 26. 失败停止条件

出现以下任一情况立即停止当前阶段：

1. Basic 源字段、分页、状态、后缀或行数不能解释。
2. Basic 为空、跨页重复、hash 回读不一致或同 hash 路径内容冲突。
3. 最新 Basic Raw/Silver 任一层不是当天、任一层 checks 没有绑定对应当前 materialization、两层内容不对齐，或运行中 reference 漂移。
4. Prod SQL 需要 Basic join/代码过滤才能跑完，或 20 日批次超时/超空间。
5. 实现试图读取任何 Prod `ops.*`、Serving 表，或用执行状态代替 Prod Raw 物理覆盖。
6. 进入 Silver、补 green check event 或启用分钟日常 Sensors 前，N3 policy 未登记、正式 decision manifest 未覆盖全部 Raw 分区、observation/policy hash 漂移，或待处理分区仍为 `unclassified`；这些条件不回滚已经通过稳定门禁的 Raw 文件。正式 decision 为 `blocked` 的分区必须保留 Raw、保持零 Silver，但不阻断同一计划中其他 `silver_eligible=true` 分区继续进入 Silver；日常链的 `bar_domain` 失败仍会阻断该失败日及其后的连续推进。
7. candidate 出现 `unexplained_new`、Basic/exchange 身份污染、主键/字段/物理类型/日期/频率/路径异常；价格空值、负成交量、OHLC、网格和内部空洞不在这里提前判死，而是进入 N3。
8. 正式目标与候选不等价。
9. 2025 及以前补录触碰或改变任何 2026 及以后 Raw/Silver 文件。
10. Sensor 需要超过 10 日重扫、逐日 event history 或调高 RPC timeout 才能工作。

停止时保留旧正式文件，不删除、不覆盖、不自动重跑；输出 reason code、计数、有界样本和下一步。

---

## 27. 完成定义

只有同时满足以下条件才能说“ETF 分钟已经完整接入 DG”：

1. 12 个 assets、对应 checks、4 个 update jobs、5 个 Sensors、专属 partition 和 catalog 全部与本文一致；Raw readiness 只有三项 blocking checks 这一套正式合同。
2. Basic 无业务过滤、14 字段、不可变 Raw/Silver 版本和 latest-only 冻结可独立复算；两层最新 materialization 必须分别通过 checks 且各自满足当天 freshness，不允许回退。
3. 每次分钟 run 都记录并复核固定 Basic 两个 hash、两个 `observed_at`、eligibility date 和 requestable hash。
4. Prod 明细从 `prod-raw-db.raw_tushare.etf_minute_bar` 无 Basic 过滤读取；日常启动前做五频代码物理覆盖，候选提升前完成导出稳定性、六类集合和 Raw 前合同校验，且不访问任何 `ops.*`。
5. N3A 已用本地 Raw DuckDB 产出真实 observation/profile，N3B 的 blocking/WARN 经管理员批准并版本化；日常同日五频只做一次 `bar_domain` evaluation，五个 blocking checks 绑定当前 Raw，Silver 正式 job 在同一 run 内先执行 Raw checks。Prod 只承担 Sensor/plan 的单次有界 coverage、受控单次明细导出和异常有界回查，不做重复 fingerprint 或全量深审计。
6. Raw/Silver 在批准日期范围完成行数、主键、11 字段值和文件集合对账。
7. Bootstrap 可幂等续跑，只新增/复用，冲突停止。
8. 2025 全年正式补录已经证明 2026 及以后 Raw/Silver 文件零变化。
9. 历史动态分区先于 runless events 注册；分区、事件和物理写入分别授权，Sensors 在 Definitions 中默认 STOPPED，经单独授权后已在正式实例启用并完成首个自然生产日验收。
10. 没有 ETF 激活池、`fund_daily`、旧 Lake、Kopia、Prod N+1 或 Python 明细循环。

## 28. 2026-10-21恢复执行细节（待批准，未执行）

### 28.1 当前事实和影响面

目标与阶段依原方案第19节。只读证据 `/private/tmp/etf_mins_cause_20261021_summary.json` 显示15、16、19、20日五频Raw/Silver全部缺失，三个相关sensor为RUNNING，四日分区已注册；最新Basic为20日有效观测。Prod15、16日故障及样本、全对象请求、实际对象数量、执行限制和授权门禁见原Prod说明第11节。CodeGraph核对了创建/重试、planner、源请求及消费者；随后直接核验 `etf_mins_sensor.py`、`bounded_continuity.py`、`etf_mins_prod_readiness.py`、两个正式jobs和assets。没有代码或contract改动，不影响catalog和依赖方向。

### 28.2 正式入口与配置

- 项目目录固定 `/Users/congming/github/goldenshare/lake_console/orchestrator`，复用已安装的 `.venv`；不执行uv同步、安装或依赖下载。
- 正式实例固定 `DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`，只使用已有instance，不初始化或迁移。正常恢复不需要重新执行命令或评估sensor；已经运行的sensor在21:00窗口按现行路径提交job。
- job固定为 `raw_etf_mins_update_job` 和 `silver_etf_mins_update_job`；日期依次 `2026-10-15`、`2026-10-16`、`2026-10-19`、`2026-10-20`。Raw运行配置必须由 `build_etf_mins_raw_run_config()` 生成，包含同日五频Prod coverage和最新checked Basic reference，不手写hash或从run key反推参数。Silver仅使用正式Raw证据和checks。
- 默认不人为提交这八个job；如果正常窗口内未追赶，先查阻塞原因，再形成确切命令及run config供单独确认。不能以本节预先批准未知命令或未知reference。
- 正常窗口外立即执行并不包含在默认方案：必须先单独列两个Basic job、目标文件和事件影响，批准后完成当前日期Basic及checks，再审查分钟job配置。禁止把昨天的observed_at改成今天。

### 28.3 输入、写入与中断

每次Raw只读取已批准的Prod `raw_tushare.etf_minute_bar` 本日期本频11字段；四日预估220万源行。通过原writer生成候选，文件范围、身份和日期/频度检查通过后才原子提升。不得由临时脚本逐行处理、直接覆盖正式Parquet或访问其它工程合同。Silver使用本地Raw，逐日期五频复用正式bar_domain检查并核对原样转换。候选/staging沿用现有run-scoped路径，不改配置、不备份、不清理异常现场。

正式文件按单文件提交；中断不能声称整组回滚。已完成文件与事件继续保留，只读恢复时核对当前物理文件、当前materialization/check绑定和活动run；已有错误文件不能通过修改sensor/cursor、补绿event或删文件重新开始。任何门禁不满足则停止下一日期，交回阻塞事实，不自行启动补跑。

### 28.4 性能及验收门禁

| 维度 | 范围与预算 |
| --- | --- |
| 对象/日期/频度 | ETF代码来自正式Basic；四交易日×五频×两层=40文件；不读取全历史分钟数据 |
| Prod | 每Raw日五频coverage一次、明细五次；四日24条SQL；不在asset内重复coverage或全范围指纹扫描 |
| Lake | 读本次四日五频文件，最多40个输出；源约220万行、两层约440万行；内存、临时目录和spill沿用当前统一DuckDB资源，不能另设无界临时目录 |
| 时间 | 实际job保守15分钟；sensor最小间隔10分钟及Basic等待单列，21:00后观察90分钟；这不是每次必定完成的承诺 |
| 失败/续跑 | 不自动重复全部四日，先按缺失/等价/冲突分类；只批准缺失且门禁通过的job，重新估算该日期一次导出和检查；保留已提交成果 |
| 最终验收 | 最多四日×五频两层，预算15分钟；文件和行数、schema、日期/频度、主键、11字段等价、checks绑定、run终态均需记录 |

已有单元与隔离测试证明的writer、日期和禁止覆盖规则继续复用；本轮只准备恢复方案，未运行正式assets/checks或将静态读取冒充真实执行验收。正式执行前需重新确认活动run、Basic新鲜度、源coverage、剩余空间与目标冲突。40项全部物理和checks验收通过后，才能宣称本次四日DG恢复；Prod成功本身不构成DG验收。

## 29. 2026-10-24 七日分钟恢复执行细节（七日补齐完成）

对应原方案第20节。本节扩展第28节的日期范围，并按新发现的运行配置错误及daemon停机事实调整执行方式；第28节保留为21日方案记录，不作为本次直接执行授权。初稿完成只读审计、纯函数复现和文档，随后按29.7完成代码（29.8）；管理员再按29.9批准正式恢复，现已完成，最新结果见29.10。

### 29.1 编码前事实与代码依据

- 7日35组Prod逐代码覆盖通过，共3,838,839行；文件目标为35 Raw+35 Silver，08:56均缺失。7日分区均已注册，无ETF活动run。来源分别为 `/private/tmp/etf_mins_prod_reaudit_20261015_23.json` 和 `/private/tmp/etf_mins_dg_repair_preflight_20261024.json`。
- 23日Basic Raw/Silver最新事件分别为7721008/7721472，同一Raw内容版本 `4ce66d2b4b2d28d56d77bed53cc98f18d14b91dbf2f9e409dfb8d40c6f80794e`；6项blocking checks通过并绑定对应事件。24日必须重新真实观测，不能复用昨天的观测时间。
- `_load_window_and_lineage()` 读取SSE日历、ETF专用分区及5次有界Raw lineage查询；`select_first_not_ready_trade_date()` 不越过已有检查失败的日期。24日最近10个交易日为12、13、14、15、16、19、20、21、22、23日。
- `etf_mins_prod_source_ready_for_trade_date()` 与 `validate_etf_mins_prod_coverage_reference()` 已按 `list_date<=目标交易日` 计算正确的集合；writer会验证数量和代码hash。错误仅在 `run_contracts/etf_mins.py::build_etf_mins_raw_run_config()` 又要求 `coverage.expected_code_count == basic.requestable_code_count`，会误拦新ETF上市前的历史日期。
- 纯函数真实事实复现：23日Basic可请求数1,713，15日coverage应有且存在1,701，builder抛出 `ETF minute coverage reference expected count does not match frozen Basic.`；23日1,713通过。证据 `/private/tmp/etf_mins_historical_run_config_audit_20261024.json`。该复现不执行job，不证明正式导入完成。
- daemon最后心跳24日00:15、当前无daemon进程。不得由5个sensor持久状态RUNNING推定其仍在工作。

CodeGraph已使用 `codegraph_explore` 和 `codegraph_impact(build_etf_mins_raw_run_config, depth=2)`，覆盖builder、Raw/Silver sensor、Basic selector和影响到的sensor测试；对同名continuity helper又核对了ETF实际import的 `bounded_continuity.py`，没有把股票分钟同名函数当作ETF实现。完整文本引用审计补充writer和生产源校验中的全部实现/调用点。跨工程Prod、API和前端不消费本内部builder或本次拟迁移的纯校验；不改DatasetDefinition或共享Tushare接口契约，不需更新架构快照。

### 29.2 阶段A：先修正运行配置校验

#### 29.2.1 实现位置与合同

| 文件（相对orchestrator） | 拟实施内容 |
| --- | --- |
| `src/orchestrator/defs/run_contracts/etf_mins.py` | `build_etf_mins_raw_run_config()` 增加必填 `requestable_targets` 参数；接收冻结Basic对应的完整可请求集合，按目标日校验coverage数量和代码hash，不再与Basic总数直接相等比较 |
| 同上及 `defs/asset_guards/etf_mins_prod_readiness.py` | 将现有 `validate_etf_mins_prod_coverage_reference()` 及其Basic目标范围核验集中到纯run contract中，保持同一校验来源；guard保留Prod探测编排，删除被迁移实现，不留旧导出或兼容转发 |
| `src/orchestrator/defs/sensors/etf_mins_sensor.py` | 将已经由 `revalidate_etf_mins_basic_reference()` 得到的targets传给builder；不增加Prod查询，不改变run key、cursor、窗口或最早日期选择 |
| `src/orchestrator/defs/assets/etf_mins.py` | writer切换到共享纯校验的新所属位置；不改候选生成、写入、字段和失败处理 |

共享核验必须同时证明：targets完整匹配Basic的请求数/hash；coverage绑定相同Basic fingerprint及目标日期；目标集合来自这些targets中 `list_date<=partition_key` 的成员；coverage数量及代码hash与该集合一致；五频完整且缺失为0。只删除判断、改为小于等于、填充数量、回退Basic或伪造fingerprint均不符合方案。

运行配置输出仍只有原来的 `basic_snapshot_reference` 和 `prod_coverage_reference`，五个Raw op携带同一对reference；不变更已保存run config的字段、物理文件schema、源字段或源请求。内部函数签名和所属位置的调整需在同次批准中迁移全部消费者与测试，清零旧导入。

#### 29.2.2 测试与验收

复用并补充 `tests/test_etf_mins_contracts.py`、`test_etf_mins_prod_readiness.py`、`test_etf_mins_sensors.py`、`test_etf_mins_raw_writer.py`、`test_etf_mins_p8_assets_checks.py` 和 `test_etf_basic_readiness.py`。关键用例如下：

| 约束 | 正向依据 | 负向与防误拦 |
| --- | --- | --- |
| 历史目标集合可以小于当前Basic | 明确标为人工构造的2只ETF样本，第二只在目标日后上市，历史应有数独立写为1、同日应有数写为2；真实计数1701/1713复现作为补充证据 | 旧实现历史用例必须失败；修复后历史和当天用例均通过，不能只证明错误被拦 |
| 保留完整范围校验 | 同一冻结Basic、正确目标日及独立字面代码集合/hash可构造配置 | 数量相同但代码hash不同、少传/替换targets、错Basic fingerprint、错目标日、五频缺失或missing>0均拒绝 |
| 不扩大请求或改变写入 | sensor仍只消费一次coverage；writer不增加Prod查询；配置五个op引用一致 | 不读取Prod Ops；不引入第二套校验/旧导入；窗口外零资源访问、已有失败文件不覆盖等既有禁止项保留 |
| 真实输入边界 | Basic类型、字段及分钟11字段来自当前producer/schema与本轮真实样本；gold expected不得调用待测builder生成 | mocked网络只证明隔离逻辑；不能把测试通过称为正式Lake或DG验收 |

从项目已有 `.venv` 运行上述必要专项及本次触及的静态治理测试；不安装依赖，不执行正式Definitions/assets/checks作为测试。Ruff先跑致命错误基线，本次改动文件跑默认检查；纯函数1701/1713复现修复后重新核验。实现前后记录CodeGraph影响面和旧引用清零结果，代码结果独立接受后才进入阶段B。

### 29.3 阶段B：准备当天Basic与具体运行配置

执行目录固定 `/Users/congming/github/goldenshare/lake_console/orchestrator`，正式 `DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`。使用Bash登录环境中现有数据库/Tushare配置和项目 `.venv`；不新建配置项、不打印凭据、不安装或同步依赖。当前Python、Dagster等版本以已安装项目为准。

选择手动执行已有jobs，而非重启daemon。已核对本机 `dg launch --help`：参数是 `--job`、`--partition`、`--config`；本机没有 `--config-file`。安装版 `dagster_dg_cli/cli/launch.py` 的job路径调用 `job_execute_command_impl()`，该路径使用已设置 `DAGSTER_HOME` 的正式instance并执行指定job，不依赖daemon消费队列；因此不能拿网上“异步提交”的说明替代本机行为。先确保四个ETF更新job无活动run，且daemon未恢复；有并发时停止并重新确认，不自行启停sensor。

批准后的命令形状为：

```bash
cd /Users/congming/github/goldenshare/lake_console/orchestrator
export DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home
.venv/bin/dg launch --job raw_etf_basic_update_job
.venv/bin/dg launch --job silver_etf_basic_update_job --config /private/tmp/etf-mins-recovery-20261024/basic-silver.yaml
```

该目录下的配置文件本轮未生成，不能直接执行上述第二条job。先执行并验收Raw Basic，随后用 `select_latest_etf_basic_raw_snapshot_reference(required_freshness_date=实际执行日)` 和 `build_etf_basic_silver_run_config()` 生成真实Silver配置，保存配置摘要供核对后才执行。Raw和Silver最新版本各自的checks必须通过且精确绑定当前materialization。成功后用 `select_latest_etf_basic_snapshot_reference(eligibility_as_of=实际执行日, required_freshness_date=实际执行日)` 冻结分钟输入。

本阶段会直接请求Tushare `etf_basic` 全部14字段（当前约1,908行，预计1个短页）、只读校验对应Raw/Silver不可变快照的完整14字段；这是正式Basic job和selector必需的全量小快照操作。阶段B的执行授权必须明确包含这一范围，不能以此前仅四列读取授权替代。Raw/Silver新内容则新增版本，同内容只复用等价文件并产生真实当天观测/checks，不修改旧时间。若今天Basic改变了7日的预期代码集合，先做有界coverage核验并解释差异，不套用23日快照的历史通过结论。

### 29.4 阶段C/D：逐日Raw与Silver

固定日期为15、16、19、20、21、22、23日。15日先完成独立样本验收，得到继续确认后再处理其余6日。每日期执行：

1. 读回该日五频Raw/Silver目标、动态分区和活动run；确认没有未经处理的已有冲突或失败结果。并发检查也覆盖Basic版本变化。
2. 复用正式Basic selector及 `revalidate_etf_mins_basic_reference()`；一次调用 `etf_mins_prod_source_ready_for_trade_date()` 得到当日五频全绿coverage，再由修正后的 `build_etf_mins_raw_run_config(partition_key=该日, basic_reference=冻结reference, prod_coverage_reference=该日coverage, requestable_targets=对应targets)` 生成配置。新shared validator不追加Prod查询。
3. 将配置保存到本次临时证据目录，列清日期、五频、Basic双观测时间与hash、预期数、coverage fingerprint和输出目标。没有生成并审查真实配置前不执行命令，不手写hash或从run key反推日期。
4. 执行 `raw_etf_mins_update_job`，必须成功且该日15项Raw检查目标通过；保留N3 WARN及样本。
5. 执行 `silver_etf_mins_update_job`；该job在同一run先重做Raw checks，再生成与Raw逐行等价的五频Silver及10项Silver检查目标。通过后读回再进入下一日期。

以15日为例的待批准命令形状：

```bash
.venv/bin/dg launch --job raw_etf_mins_update_job --partition 2026-10-15 --config /private/tmp/etf-mins-recovery-20261024/raw-2026-10-15.yaml
.venv/bin/dg launch --job silver_etf_mins_update_job --partition 2026-10-15
```

本轮没有生成该配置或执行上述命令。其余6日仅替换明确批准的日期和对应配置，不用含休市日的partition range，也不循环越过失败。不得改用旧bootstrap、临时writer或只执行部分Raw资产来跳过五频N3。

### 29.5 读写与失败边界

- Prod只读白名单表 `raw_tushare.etf_minute_bar`，限定本7日、单频、11字段；每个Raw op一次明细查询，不按Basic在Prod SQL中丢行，不读取 `ops.*`、不改变Prod任务或数据。此前3,838,839行及规则核验直接复用。
- 分钟正式目标仅 `/Volumes/datasource/data_lake/raw/tushare/etf_mins` 与 `/Volumes/datasource/data_lake/silver/quote/etf_mins` 的上述7日×5频文件；Basic为现有content-addressed两层目录。staging只在 `/Volumes/datasource/data_lake_staging` 当前run目录；不使用旧Lake、Kopia、备份或新输出层。
- 每文件完整校验后同文件系统原子提升，只允许新增或等价复用；文件提交后失败不整组回滚，不删除正式文件或事件。已有目标冲突、检查失败、reference漂移、活动run、字段变化或查询上界突破均停止。取消优先结束当前run后只读核对，不领取下一日期；中断候选和失败证据保留，不擅自清理。
- 手动CLI中断可能已提交部分Raw文件；续跑先在10分钟预算内核对7日目标与当前materialization/check绑定。相同日期重跑仍使用正式五频job并按新的有效reference/coverage完整验收，内容冲突交管理员处理，不自动覆盖或重建文件。
- 不启停daemon、sensor、schedule，不注册分区，不补runless event。若运行途中daemon恢复并可能提交同日任务，停止后续手动提交并只读判断；暂停服务属于独立审批。手动恢复完成不代表整个DG自动调度已恢复。

### 29.6 性能预算与验收清单

| 项目 | 初次成功路径 | 中断与最终验收 |
| --- | --- | --- |
| 日期/频率/任务 | 7日×5频；2个Basic+14个分钟job，串行且15日先验收 | 续跑按剩余日期列清，不重跑全部；每日期重新读最多5次明细和1次coverage |
| Prod | 7次coverage+35次明细=42条；无全历史或重复fingerprint审计 | 单日期续跑至多增加6条；最终验收以本地文件及writer传输结果为主，不重扫Prod全部分钟 |
| 行与文件 | Raw3,838,839行，Silver同量，合计7,677,678行、70文件；若正式源/reference变化先解释 | 70文件全覆盖；schema/主键/日期/频率/网格及11字段双向等价；现有等价目标只复用 |
| Basic | 约1,908行Raw/1,901行Silver，14字段；新源请求预计1短页；现有writer可能按op重校验小快照 | 准备和合法selector校验预算5分钟；任何版本变化先复核引用，不重复下载旧版本 |
| 内存/磁盘 | 沿用统一DuckDB的16GiB内存/4线程及既有临时目录，不新增配置；正式文件预算2GiB、候选2GiB、临时计算4GiB | 同文件系统且剩余至少64GiB；当前约2.65TiB只是08:56观测，执行前再核对；超过预算先停下一日期 |
| 时间 | 专项测试预算5分钟；Basic5分钟；分钟jobs30分钟；单Raw>5分钟或Silver>2分钟先定位 | 续跑预检10分钟、单日期续跑8分钟、最终验收15分钟；人工阶段验收等待另计，不能许诺固定完成时刻 |
| 正式检查 | 每日15个不同Raw检查目标+10个Silver检查目标；7日共175个不同目标，另有6个Basic检查 | Raw checks在Silver job内再次执行会产生额外事件；验收必须按最新materialization精确绑定，不能按事件总条数判断 |

最终必须记录：7日覆盖完整、70个目标文件无缺失/零字节、逐日五频行数和预期代码相符、11字段schema/类型、主键和物理日期/频率、完整N3结论及WARN、Raw/Silver双向 `EXCEPT ALL=0`、70条目标materialization与175个检查目标绑定正确、全部受控job终态一致且无活动ETF run。相邻13/14日文件至少读回路径/大小/修改时间与执行前记录一致；若变化由外部任务造成先说明，不能宣称本次未改动。只读预检不写Lake canary，正式job的既有健康检查属于获批执行范围。

初稿文档验收只运行文档完整性和增量差异检查，当时未运行上述回归、正式jobs、asset checks或DG服务。后续阶段A授权、实施和验收见29.7—29.8；阶段B、C、D仍须明确正式读写范围后执行。

### 29.7 阶段A编码前的具体约束（2026-10-24获准）

管理员已批准20.5中的代码修正、必要测试和新代码只读审计。本条更新29.2/29.6中尚待批准的阶段A状态；29.3—29.6的正式数据恢复步骤仍未执行、未获本轮授权。

实现顺序与精确接口：

1. 在 `run_contracts/etf_mins.py` 增加公开纯函数 `validate_etf_mins_targets_match_basic_reference(*, basic_reference, requestable_targets)`。将guard的 `_validate_targets_match_basic_reference` 原逻辑整体迁入：校验Basic合同、归一化targets、验证完整集合的数量和 `ts_code/list_date/exchange` hash，返回归一化tuple。沿用现有Basic hash算法，不新增算法或配置。
2. 同文件接收原有 `validate_etf_mins_prod_coverage_reference(*, partition_key, basic_reference, requestable_targets, coverage_reference)`，保持原有日期、Basic fingerprint、五频、缺少数、按目标日筛选后的数量/hash检查；只将私有targets helper调用改为上述公共函数。两个函数加入本文件 `__all__`。
3. `build_etf_mins_raw_run_config(*, partition_key, basic_reference, prod_coverage_reference, requestable_targets)` 新增必填targets，调用共享coverage校验后按原格式序列化；删除原来直接比较历史数量和Basic全部数量的重复判断。完整targets只参与纯校验，不放入序列化配置。
4. `asset_guards/etf_mins_prod_readiness.py` 删除迁移的两个实现及旧coverage导出；源探测调用新的targets公共函数。保留一次五频查询及其reference构造。`assets/etf_mins.py` 改从run contract导入coverage校验；`sensors/etf_mins_sensor.py` 唯一builder调用传入刚由Basic重新校验得到的targets。
5. 文本引用核验必须证明旧guard导入、旧私有helper和遗漏targets的生产调用为0。已用CodeGraph explore/impact及逐项代码读取确认：builder只有Raw sensor一个生产调用，coverage校验只有writer一个生产调用，targets helper只有guard内部使用；没有API、前端或Prod消费者。迁移不涉及共享源接口合同、DatasetDefinition和架构边界。

测试仅修改 `test_etf_mins_contracts.py`、`test_etf_mins_prod_readiness.py`、`test_etf_mins_sensors.py`，并运行29.2.2列出的既有writer、assets/checks、Basic readiness及必要治理回归。contract人工样本使用510300.SH（2012-05-28）和159915.SZ（**人工上市日2026-09-01，非真实上市事实**），Basic截至09-30；08-28独立预期1，09-01独立预期2。预期代码hash以明确的排序JSON文本独立计算后固化字面值，不调用被测builder/helper生成expected。负向覆盖错日期、错Basic绑定、错误数量、同数错hash、少传/替换targets、不完整五频、非零missing；sensor覆盖1只和2只Basic对同一历史日都能产出一个五频RunRequest且只消费一次coverage。

既有sensor样本 `requestable_code_hash='c'*64` 与其510300.SH target不符，过去builder未验证targets，掩盖了夹具不一致。本次依据 `compute_etf_requestable_target_hash` 已确认的排序JSON合同纠正为独立字面hash；不放宽新校验，也不通过mock builder消除错误。Prod readiness测试只迁移纯validator导入，保留原有历史1/最新2的源探测测试。

真实只读验收不调用Basic selector（其当天新鲜条件仍需阶段B），而是使用真实23日观测信息和已批准四列快照构造合法reference，沿用目标日筛选规则。使用当前 `PROD_ETF_MINS_COVERAGE_SQL` 在只读事务中一次查7日×5频，超时30秒；结果仅35组统计，不读取/导出分钟全明细。逐日用新coverage校验及新builder核对五频并记录ops数量和配置一致性；不执行sensor、资产、checks、job或正式配置文件。报告必须明确这证明历史输入可匹配，不能代替当日Basic准备、正式导入及70文件验收。只读查询失败时保留结果、停止声明通过；恢复查询最多从未完成的验收重做，不补写任何业务事实。

### 29.8 阶段A实现、测试和只读验收结果（2026-10-24）

29.7的函数签名、迁移位置和全部消费者均按计划落地。硬口径对账如下：

| 硬口径 | 实现 | 验证 |
| --- | --- | --- |
| 历史数量按目标日计算，完整Basic不能缩水 | builder调用迁入run contract的coverage validator；validator调用完整targets validator后按上市日筛选 | contract人工08-28应有1、09-01应有2均通过；旧真实15日1701/1713失败复现已保存，新代码7日全部通过 |
| 完整集合、日期、Basic绑定、数量、hash和五频不能放松 | 两个共享validator及既有coverage合同 | 同数错hash、少传/换码targets、错日期、错Basic fingerprint、错数量、不全五频、非零missing均拒绝 |
| 只使用已有targets，不增加查询，不改变配置字段 | Raw sensor唯一builder调用传targets；writer只迁移导入 | sensor人工第二只上市日在08-31、目标日在08-28；Basic 1只/2只均只消费一次coverage，生成一个五频RunRequest；contract解析5个op并核对同一对reference |
| 不保留旧实现或旧导入 | guard删除两个迁移实现及旧导出 | 全项目AST核验：生产builder调用1处、测试调用4处，均传targets；旧guard导入0，旧私有helper0 |
| 不改写入、schema、规则及Prod | 只改4个实现文件和3个测试文件 | 既有Raw writer、Silver写入及checks隔离回归通过；本轮未运行正式writer、asset check或job |
| 真实核验有界且不能代替当天Basic或数据恢复 | 一次四列1901行快照读取，一次7日×5频coverage统计 | 35组missing=0，新validator和7份五频配置均通过；未调用Basic selector；70正式目标文件审计前后均缺失 |

六个ETF专项文件使用项目 `.venv/bin/python -B -m pytest -q`，87项通过，耗时6.16秒。治理的 `test_asset_governance_contracts.py`、`test_asset_check_incremental_governance.py`、`test_run_contract_static_gates.py` 按现有 `tests/stock_suspend_confirmed_test_runner.py --scope regression --suite ...` 分别完整通过12/6/113项，另有513/180/5个子断言。最终合计218项及698个子断言。首次直接跑治理文件时有1项因专用支持模块无法导入而失败；随后未修改测试，使用专用启动器重跑完整通过。启动器在外层沙箱中曾被系统拒绝嵌套 `sandbox-exec`，经工具授权在外执行原启动器后仍由它自己的系统隔离保护，未绕过隔离、未安装依赖。

Ruff全项目致命错误基线和7个改动Python文件默认规则均通过；文档完整性检查通过。已再次执行CodeGraph sync/status、impact和explore，builder影响面仍为Raw sensor及其测试；共享coverage validator消费者为builder、writer及既有Prod readiness测试。未发现需要修改的API、前端、Prod消费者或新增人工边界。完整引用扫描和当前源码hash保存在报告证据中。

真实只读验收开始09:33:26、完成09:34:08；通过 `bash scripts/psql-remote.sh -f ... -- -qAt` 在 `BEGIN READ ONLY` / `ROLLBACK` 内运行当前正式coverage SQL（30秒超时）。查询完成，无超时，无分钟明细导出。Basic维持23日真实观测与截至23日的1713个targets；7日各5频全部覆盖，并通过新代码的数量/hash校验及5个op的配置解析。未生成正式YAML或调用正式instance。该结论不包含24日Basic当天新鲜性，也不包含正式文件和materialization/check验收。

本步结论保留原方案20.6及本节；旧过程附件已清理。分钟质量深审计沿用20.1既有结论；本次新增审计仅针对coverage与运行配置，未重扫3,838,839行的全部数值。阶段B—E停在执行前，后续须按29.3—29.6独立准备与验收。

### 29.9 逐日正式执行约束（2026-10-24获准）

本次管理员明确要求按日完成补齐，批准B—E按20.7执行，取代29.4的15日后等待下一次授权要求。目标、日期、正式job/检查、失败与禁止项及预算继续使用29.3—29.6；不扩大到13/14日、其它数据集或自动调度恢复。14字段Basic小快照读取属于29.3已列明的本次正式Basic准备，不沿用阶段A的四列限制，也不扩展为其它数据集全局读取。

09:57只读预检：70目标文件仍缺失、7分区已注册、4个ETF job无活动run；5个sensor持久状态RUNNING但最新tick仍00:12附近，未发现daemon进程；Basic仍是23日观测。正式根、staging、DuckDB临时目录已存在且同文件系统，剩余约2.65TiB。证据 `/private/tmp/etf_mins_recovery_preflight_20261024.json`。原方案阶段A源码hash仍应在正式运行前核对，变动则先解释。

执行目录与环境：`/Users/congming/github/goldenshare/lake_console/orchestrator`，Bash登录环境和现有 `.venv`，`DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`；不安装依赖、不初始化临时instance、不改环境文件。正式CLI会写既有DG事件/run表，业务数据只写批准的Lake范围；Prod resource只读。临时配置和读回证据位于 `/private/tmp/etf-mins-recovery-20261024`，最终报告存 `lake_console/reports/etf_mins_recovery_20261024`。

只读辅助脚本 `/private/tmp/etf-mins-recovery-20261024/inspect_and_configure.py` 只负责编排现有selector、Basic重校验、五频coverage和修正后的builder，保存正式job配置以及有界run/check核验；不实现writer、不触发jobs、不补事件。DG读取直接使用 `PostgresRunStorage/PostgresEventLogStorage(..., should_autocreate_tables=False)`，进程内 `PGOPTIONS` 强制只读；现有selectors通过这两个storage的原生读取方法取得真实记录，不构造DagsterInstance或伪造观测。Basic全部14字段使用正式selector现有校验；targets和hash不得手写。每次配置前查4个ETF job活动run、daemon和Basic最新事件；发现外部变动停止。

按以下顺序逐条执行，任何非零退出、正式检查失败、文件冲突或超出预算均不领取下一日期：

```bash
export DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home
.venv/bin/dg launch --job raw_etf_basic_update_job
.venv/bin/python -B /private/tmp/etf-mins-recovery-20261024/inspect_and_configure.py basic-raw-config
.venv/bin/dg launch --job silver_etf_basic_update_job --config /private/tmp/etf-mins-recovery-20261024/basic-silver.yaml
.venv/bin/python -B /private/tmp/etf-mins-recovery-20261024/inspect_and_configure.py freeze-basic
.venv/bin/python -B /private/tmp/etf-mins-recovery-20261024/inspect_and_configure.py raw-config 2026-10-15
.venv/bin/dg launch --job raw_etf_mins_update_job --partition 2026-10-15 --config /private/tmp/etf-mins-recovery-20261024/raw-2026-10-15.yaml
.venv/bin/python -B /private/tmp/etf-mins-recovery-20261024/inspect_and_configure.py verify-raw 2026-10-15
.venv/bin/dg launch --job silver_etf_mins_update_job --partition 2026-10-15
.venv/bin/python -B /private/tmp/etf-mins-recovery-20261024/inspect_and_configure.py verify-silver 2026-10-15
```

15日通过后，对16、19、20、21、22、23逐日执行相同的后五条命令，每次只替换日期及对应配置，不一次提交多个日期。每job日志独立保存，10秒左右读日志进展，60秒内向管理员更新；这不是额外业务扫描。临时辅助脚本由本任务维护，验收完成后仅作为报告文本证据留存，不接入Definitions或后续自动运行。

每日验收从该job有界读取最多1000条事件，要求5个materialization、Raw job15个检查或Silver job25个检查完整通过，checks精确绑定Raw/Silver当前storage_id；保存行数、代码数、Basic fingerprint、N3 WARN和文件stat。Silver检查通过即提供本次完整11字段/主键双向等价证据，不能仅凭job退出码继续。若记录超过1000、绑定缺失或行数/代码数与已确认源证据不同则停止解释，不追加无界日志或全库扫描。

最终辅助命令 `.../inspect_and_configure.py final` 不运行正式checks或重复差集：统一核对7份每日验收、70文件大小/行数/schema、文件内容hash与materialization metadata一致、70条materialization和175个不同检查目标绑定、16个job终态（含2个Basic）及无活动ETF run。复用正式Silver checks已经执行的双向差集零结果，保存证据来源；相邻13/14日只比较执行前后stat。预计新增最终读取为70个压缩文件hash及70次仅计数/schema查询（无明细导出），不重新读取Prod分钟；仍在15分钟验收预算内。中断只重读未完成日期的有界证据，不能重跑已通过全部日期或删除文件/事件。

### 29.10 正式执行与最终验收完成（2026-10-24 10:17）

29.9已全部实施。Basic Raw run `f3ac990d-4c8c-4aa5-bc86-2ba35da3a2f8`、Silver run `4157a49b-e610-45cd-b63b-d08d1680f387` 成功，1908/1901行，分别3项检查绑定通过；真实观测为24日10:00:02/10:02:41，冻结可请求数1713。新Raw内容版本为 `1b6f63dbddec8a3fdb3e6181b15340c427f042154e87b4afef5b5496f2584856`，没有改写23日观测；所有7日目标代码hash与阶段A证据一致。

| 日期 | 每频代码数 | Raw行数 | Silver行数 | Raw/Silver文件 | 验收 |
| --- | ---: | ---: | ---: | --- | --- |
| 2026-10-15 | 1701 | 546021 | 546021 | 5/5 | 通过 |
| 2026-10-16 | 1705 | 547305 | 547305 | 5/5 | 通过 |
| 2026-10-19 | 1708 | 548268 | 548268 | 5/5 | 通过，零成交WARN |
| 2026-10-20 | 1709 | 548589 | 548589 | 5/5 | 通过 |
| 2026-10-21 | 1711 | 549231 | 549231 | 5/5 | 通过，零成交WARN |
| 2026-10-22 | 1712 | 549552 | 549552 | 5/5 | 通过，零成交WARN |
| 2026-10-23 | 1713 | 549873 | 549873 | 5/5 | 通过 |

验收与预算逐项对账：

- 先Basic，再逐日Raw→检查读回→Silver→检查读回，前一日期完整通过后才生成下一日期配置；没有并行、跳日、失败重跑或临时writer。2个Basic和14个分钟run均SUCCESS，run ID逐项存于报告。
- 7份coverage对应7次有界五频存在性查询，35个Raw materialization中的 `query_count` 合计35；单日单频11字段源明细合计3,838,839行，符合原预算，没有额外Prod分钟质量深扫。
- 每个Raw run通过15项检查，每个Silver run通过25项（含重新执行15项Raw），实际分钟检查280次，对应175个不同日期/资产/检查目标。每个检查均核对 `target_materialization_data.storage_id` 为对应当前文件的materialization；另有6个Basic检查通过。
- 35个Silver正式等价检查实际执行11字段及主键双向 `EXCEPT ALL`，通过结果 `failure_counts={}`，因此差集均为0；最终审计复用这些绑定正确的检查，不再重复差集。schema/主键/分区/频率/代码范围/N3由本次正式checks验收，没有把单纯present或退出码当成ready。
- 最终读回10:17:03至10:17:05，耗时1.748077秒；70文件非零，行数/schema/内容hash与metadata逐项一致，两层各3,838,839行，合计7,677,678行，总文件大小107,962,396字节。13/14日20文件stat不变，4个ETF job无活动run，未发现daemon进程。
- Basic jobs共12.32秒、7个Raw jobs共317.76秒、7个Silver jobs共42.07秒，单Raw最高48.79秒、单Silver最高6.53秒，均未触发停止预算；没有新增大扫描或重读Prod用于最后验收。
- 唯一中断发生在最终只读汇总脚本：调用不存在的 `PostgresRunStorage.get_run_by_id`，尚未进入文件校验。改为已核实的 `get_run_records(RunsFilter(run_ids=[id]), limit=1)` 后完成；不是正式job失败，没有重跑或补写事件。错误与纠正均已归档。
- WARN仅为全天零成交：19日159291.SZ；21日511770.SH、511820.SH；22日159642.SZ。按日去重为1/2/1只，各频相同，符合现有 `etf_mins_gap_policy_v1`；没有改值或造数据。
- 未修改正式Python实现、Prod、自动调度、分区、cursor、runless事件或配置项，未安装依赖、覆盖/删除历史业务文件、创建分支/worktree或提交Git变更。本次完成不声称自动调度已恢复。

完整证据：[完成报告](../../reports/etf_mins_recovery_20261024/README.md)、[执行汇总](../../reports/etf_mins_recovery_20261024/execution-summary.json)、[70文件最终验收](../../reports/etf_mins_recovery_20261024/final-verified.json)。配置和逐run检查记录随报告保留；临时核验脚本仅归档为文本，不进入正式入口。B—E验收已闭合，不再停留在“Prod通过但DG文件缺失”的阶段。

## 30. 2026-11-24 至 25 日 ETF 下游恢复执行细节

工作目录为 `/Users/congming/github/goldenshare/lake_console/orchestrator`，正式实例为 `/Users/congming/.goldenshare/dagster_home`。通过该实例 GraphQL 提交现有 job。请求使用正式 job 对目标交易日返回的分区标签和默认配置。分钟 Raw 另外使用 `build_etf_mins_raw_run_config()` 生成的五频同一份 ETF 基础信息和 Prod 覆盖引用。24 日覆盖沿用 26 日已核验的 1,741/1,741 五频结果，保留原观察时间并验证快照、目标对象及配置。25 日在 24 日通过后使用 `etf_mins_prod_source_ready_for_trade_date()` 按实际对象做一次覆盖查询。

逐日串行提交 `raw_etf_mins_update_job`、`silver_etf_mins_update_job`、`silver_etf_daily_update_job`、`silver_etf_adj_factor_update_job`。每一步先核对目标日期、分区已注册、最新基础信息与核验版本一致、无并发写入。分钟 Silver 需五个 Raw 文件和 15 项对应阻塞检查均通过。两项日频 Silver 的配置与验收遵循[日频原 LLD](dagster-etf-daily-data-onboarding-low-level-design-v1.md)。现有成功且可读回的目标直接验收复用。禁止更改 sensor、分区、游标、历史快照或校验规则，禁止使用 Bootstrap、runless 或直接写 Parquet。

每个目标日只读一组五频覆盖统计，24 日复用既有统计。分钟 Raw 上限为五条单日单频明细查询，Silver 只读本地 Raw。以 23 日已验收的每只 ETF 五频合计 321 行作为满格参考，24 日应有 1,741 只对应约 558,861 行。实际读取可能包含合同允许的其他源记录，参考值不作拒绝上限。10 月已验收恢复的单日分钟 Raw 最慢 48.79 秒、Silver 最慢 6.53 秒，只作同类历史耗时参考。每一步收尾查询对应 run 的物化和检查，并对目标文件做有界文件读回。每日最多 12 个输出文件，分钟等价性复用原 Silver 检查，不重复执行全字段差集或重查 Prod 明细。中断后先读回当日最多 12 个目标及当前运行状态，未完成的分钟 Raw 正常重跑至多再读取本日五频。已通过的步骤直接复用，其余按既有冲突规则停止。

每日验收要求四个 job 终态及 12 个文件与当前物化相符。分钟按五频核对文件、行数、11 字段、交易日期与频率及对应检查版本，保留 N3 诊断。日频按原检查验收并保留告警或阻塞原因。运行、验收和下一日期之间只以实际文件与检查通过为推进依据。

### 30.1 正式执行与验收

| 日期 | 五频 Raw / Silver 各层行数 | Raw 运行 | Silver 运行 |
| --- | ---: | --- | --- |
| 2026-11-24 | 559,182 | `9c6fccee-9c08-4817-996b-39d531e5c891`，47.399 秒 | `c88187e3-322e-4d59-b82d-448686aaa835`，6.421 秒 |
| 2026-11-25 | 559,182 | `82f9a2d2-1948-4561-95ae-cc837290f242`，45.736 秒 | `8b3e5b5e-9534-4fab-897d-2a94870881a3`，6.751 秒 |

两日各五频均覆盖应有 1,741 只 ETF。正式文件每频有 1,742 个代码，额外 1 个是 N3 规则允许保留的已知非必需代码。原 N3 检查同时保留全天零成交告警。每个分钟 Raw job 的 15 项检查及 Silver job 的 25 项检查全部与相应当前物化绑定并通过。逐文件复核了 schema、日期、频率、行数和 SHA-256，Silver 双向等价沿用本次正式检查。24 日覆盖查询沿用本次前置审计结果，25 日重新查询一次。两项日频结果见[日频 LLD](dagster-etf-daily-data-onboarding-low-level-design-v1.md)。

<a id="etf-mins-dec23-lld"></a>
## 31. 2026-12-23 ETF 分钟线补齐与加载失败恢复

对应[技术方案 §22](dagster-etf-market-data-prod-db-onboarding-plan-v1.md#etf-mins-dec23)。已获准进行单日五频恢复、代码修复、隔离测试、日报刷新、代码位置重载和验收。原 §13 至 §18 的生产库来源、数据合同和检查继续使用。

### 31.1 当前依据和边界

CodeGraph explore、impact 和源码核对覆盖 sensors/etf_mins_sensor.py 中的两个 evaluate 函数、jobs/etf_mins_update.py、assets/etf_mins.py、run_contracts/etf_mins.py、asset_guards/etf_mins_*、checks/etf_mins_checks.py、daily_data_audit/summary.py 的 _etf_minutes 和测试。财势 DataAuditReader 消费现有摘要。没有 API、文件格式、消费者、数据库结构、老运行键或开关迁移。两个传感器标签仍为 quote_data、raw 或 silver、asset_update。由当前目录启动的 DG 在运行进程加载 definitions.py，load_from_defs_folder 会导入其他模块。隔离开发期间不向该目录投放未完成的代码。

本机 Dagster 的 _grpc/impl.py 在 recon_job.get_definition() 抛错时报告 ENGINE_EVENT，消息为 Could not load job definition.，附序列化错误。23 日真实失败有该事件及 ImportError，未见 RUN_START 和 STEP_START，记录末尾三个引擎事件依次为进程启动、加载失败和退出。只有检查计划不等同于实际检查。_daemon/sensor.py 对同一传感器同键已启动的运行去重。不能只看传感器 cursor，也不能以通用 FAILURE 断言尚未写入。主要指数分钟线对部分频率和取消有不同处理，不直接套用。

### 31.2 单日正式补齐

工作目录 lake_console/orchestrator，DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home。先核实 23 日分区、当日运行、两层物化和文件、原运行候选及就绪名单。待原始配置五个 op 还原为相同引用后，用 revalidate_etf_mins_basic_reference 复核原 23 日 19:06 Silver 名单的文件、摘要和适用日期。复用正式 ProdPostgresResource 的回滚只读事务，按当日上市范围、代码、频率和 23 日零时至 24 日零时前的 trade_time 作一次覆盖查询。先前 00:39 实测 565 毫秒，每频 2,135 / 2,135。用本次覆盖结果和原名单通过 build_etf_mins_raw_run_config 生成相同的五份配置。若名单失效、覆盖不足、出现冲突或在途写入，停止并核实。

通过本机 GraphQL 依次提交 raw_etf_mins_update_job 及 silver_etf_mins_update_job，只带当日分区标签，不伪造传感器运行键。Raw 按现行 SQL 对 raw_tushare.etf_minute_bar 每频一次单日查询，投影 ts_code、freq、trade_time、open、close、high、low、vol、amount、vwap、exchange。每个频率用 DuckDB 处理，不增加导出脚本或临时数据库。先在 /Volumes/datasource/data_lake_staging/etf_mins 的运行目录校验，再按原有同设备原子替换和同值复用规则交付至 /Volumes/datasource/data_lake。中断后先对账原生事件、目标与候选，再决定是否恢复该层。保留异常文件，禁止绕开检查、拼接或直接覆盖。已完成的层不重采。

Raw 的文件合同、名单范围和五频分钟时点及量价联合检查共 5×3 项。Silver 作业重查 Raw，加自身文件与双向等价检查共 15+5×2 项。全日零成交、已知非必需代码等按原规则记录；缺码、未知代码、异常时点和非等价结果不得放行。按日读取十份交付，核验日期、频率、11 字段、摘要、行数、物化和同版检查，复用已实际执行的双向等价检查。仅在需要时提交 daily_data_audit_summary_job，business_date 为 2026-12-23，changed_asset_keys 为五频两层十个现有键。对照前后摘要、提醒及财势读取结果。

### 31.3 调度变更和验证

在 asset_guards/etf_mins_recovery.py 按选中作业和分区查询原生运行，最新在前。上限三次加一条截断探测。核对传感器、作业、分区、首次键、连续恢复键及终态，不从字符串解析参数。当天其他手工运行、重执行、冲突或在途均不自动接管。对本层五个目标检查是否已有文件或原运行候选，已有交付交给原检查处理。只对最新失败限定读取开始、执行或交付事件（任一命中即停止，limit=1），再查最近三个引擎事件以匹配带错误的定义加载失败。未证实加载失败时拒绝自动恢复。首次使用 build_asset_update_run_key，之后使用 build_repair_attempt_run_key，subject 分别为 raw_etf_mins_update、silver_etf_mins_update，repair_scope_id 为交易日，attempt 为 2 或 3。沿用 run_contracts/dc_board.py 三次和 600/1,800 秒冷却的已批准取值，从前次结束起算；不在评估进程中等待。保留最早缺口顺序、注册范围、21 时前不读状态、每个传感器每轮最多一个请求。先判重再取 Raw 的适用名单和五频覆盖；Silver 仅在 Raw 就绪后执行。沿用统一 cursor 表达恢复与不提交原因。

隔离测试使用原传输和状态边界的替身与本地 Dagster 临时实例。覆盖真实错误结构、初次、两次恢复、冷却、并发、手工及取消、其他失败、交付冲突、成功、上游未就绪、无额外生产库查询、窗口和两层配置。核实实际定义导入位置、两作业和检查可加载。交付前检查正式文件没有并行修改。重载只调用 reloadRepositoryLocation 选择 orchestrator，核对新说明、原开关和后续自然调度；失败先查现状，不重复重载或重启服务。

### 31.4 开销依据

23 日每只 ETF 的标准时点数分别为 241、49、17、9、5，合计 321。按 2,135 只推得每层 685,335 行参考量，不能替代实际数量或作为拒绝上限。正常一轮一次五频聚合、最多五条单频明细、十份输出，Silver 只读本地。§30.1 的 11 月 24 至 25 日单日五频 Raw 为 45.736 至 47.399 秒、Silver 为 6.421 至 6.751 秒，仅为历史参考。中断复查最多十份正式文件和对应候选。若须重新发起整层 Raw，现行 writer 仍可逐频重读五份来源作一致性比较；每轮重做按同样预算计。最终验收按两次运行各 5 项物化和 15、25 项检查、十份文件各自的元信息及摘要、一次日报提交和前后各一份日报计算，不重新导出生产库明细。恢复判断仅在原 10 日批量检查已选中缺口后查询该日运行和该层五个目标，不扫描逐日历史。恢复前从未开始的尝试不产生明细查询；Raw 每次实际申请仍只作一条覆盖聚合。

<a id="etf-mins-dec23-results"></a>
### 31.5 2026-12-24 实施与验收记录

23 日原运行的五份配置可按原名单等值还原。24 日 09:51 重新核实 23 日名单与生产库五频覆盖，单次只读聚合 516 毫秒，五个频率各应有和实有 2,135 只。正式作业按下表顺序执行，耗时按 Dagster 记录的结束时间减开始时间计算，不含排队。

| 任务 | 运行编号 | 耗时 | 验收 |
| --- | --- | ---: | --- |
| ETF 分钟线 Raw | 2c531769-8637-4560-831f-bb7de68e4a79 | 59.152 秒 | 新增五份文件，15 项检查通过 |
| ETF 分钟线 Silver | 7f972474-ee93-449a-b5b0-303809d1f8a6 | 7.576 秒 | 新增五份文件，复查 Raw 15 项和 Silver 10 项均通过 |
| 23 日数据审计日报 | b58664d9-947a-43bd-8b10-7f6a1a49c2b0 | 4.024 秒 | 仅指定这十项，财势读取相同运行的 180 行 |

| ETF 分钟线频率 | Raw 行数 | Silver 行数 | Raw 物化记录 | Silver 物化记录 |
| --- | ---: | ---: | ---: | ---: |
| 1 分钟 | 514,535 | 514,535 | 9175391 | 9175556 |
| 5 分钟 | 104,615 | 104,615 | 9175399 | 9175564 |
| 15 分钟 | 36,295 | 36,295 | 9175387 | 9175552 |
| 30 分钟 | 19,215 | 19,215 | 9175395 | 9175560 |
| 60 分钟 | 10,675 | 10,675 | 9175403 | 9175568 |

对账十份文件的日期、频率、列名、类型、行数和 SHA-256，检查均指向 23 日相应的物化版本。五频联合检查中，46 只 ETF 所有分钟的成交量均为零，按原规则保留非阻塞提示。未发现名单缺少、未知新增或两层不等价。两次检查合计 40 条执行记录，按检查名称去重为 25 项。原失败运行与两次补齐运行均无对应候选残留。财势日报 Raw 以只数显示，Silver 以行数显示。十项均已更新且齐备，均引用本次物化，其余 170 行与执行前逐项相同，提醒选择结果由十项逾期变为空。

测试先在独立工作树验证旧实现。两种名单样本在首次失败后都重复首次运行键。修改后 tests/test_etf_mins*.py 共 146 项通过。临时 Dagster 实例按本机加载失败事件结构写入测试记录，验证未启动即失败的运行可以在 600 秒后恢复。传感器测试替换了上游、文件就绪结果和运行查询，验证第二次冷却 1,800 秒、次数限制、同次重复评估、手工运行、运行中、已取消、事件不符、已有产出、候选文件、上游未齐和查询次数。未在正式实例制造失败。

完整定义在独立工作树和正式目录均可加载，两个作业各选中原有五个资产。全项目 Ruff 致命错误检查和三个改动文件默认检查均通过。test_asset_check_incremental_governance.py 与 test_run_contract_static_gates.py 在基线 4f4d79971 和改动后均为 112 项通过、7 项失败，失败用例和断言输出排序后逐项相同。既有失败涉及检查登记、元数据、DuckDB 入口、传感器决定原因、标签及运行请求规范，本次未修改这些无关实现。

24 日 10:01:04 仅重载 orchestrator 一次，确认代码位置已加载，Raw、Silver 两处传感器说明均更新，两者保持 RUNNING。10:01:37 复核日报和运行，未新增该日补齐任务。

重载后首次自然评估（上海时间）为 Raw 10:03:39、Silver 10:05:59。二者均按原规则跳过，原因是等待 21:00 运行窗口，开关仍为 RUNNING。此项验证白天不误触发。晚间实际发生加载故障后的恢复仅在隔离环境验证。
