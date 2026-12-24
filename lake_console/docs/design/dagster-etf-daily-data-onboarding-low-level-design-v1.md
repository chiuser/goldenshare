# ETF 日线与复权因子 DG 数据湖接入 LLD v1

> 2026-12-18 补充见[深市基金精确快照收市判定与留档复核](#fund-daily-sz-close-20261218)。以下原结案记录保留。

> 状态：已结案（2026-09-04，管理员确认）；历史入湖、事件补录、四个 Sensor 启用及首个交易日日常验收已完成；不再等待剩余两个交易日观察；因子 coverage 阻断、日线 coverage 告警的规则不变
> 更新日期：2026-10-23
> 本次补充：本轮指定56代码/26日期补齐已完成并正式验收：26文件新增701行，原42,900行零改删，补后43,601行；26成功run、156项真实检查通过。最后29日/58文件验收通过，目标869条齐全。首次失败与一次获批人工恢复保留追溯，未重复新增首日物化；当前结案及实值见§11.9.18。页首原“已结案”指P1—P6建设，本补齐任务也已按本轮证据完成。
> 上位方案：`dagster-etf-daily-data-onboarding-plan-v1.md`
> P0 证据：`dagster-etf-daily-data-onboarding-p0-audit-2026-09-02.md`
> 开发目录：`lake_console/orchestrator`
> 2026-12-10 补充 [基金日线零成交查证 LLD](#fund-daily-no-trade-verification-lld)，当前为设计阶段。

---

## 1. 设计目标与硬口径

本LLD的原P1—P6为已完成的建设依据；§11.8记录512390清理，§11.9记录56只ETF指定缺行补齐、检查优化及正式执行。开发/隔离验收见§11.9.14，首次执行及失败见§11.9.17，获批修正、恢复与最终正式验收已完成，实值及当前结案见§11.9.18。各历史“未执行/停止”只描述对应时点，不能覆盖已完成事实，也不能把当时设计或开发通过冒充正式批准。若现实代码、源接口或数据与现行设计冲突，仍须停止回到方案review，不自行增加兼容或开关。

### 1.1 必须

1. 新增 `raw_tushare_fund_daily`、`silver_etf_daily`、`raw_tushare_fund_adj`、`silver_etf_adj_factor` 四个资产。
2. Raw 直接按 `trade_date` 请求 Tushare 并保存全部返回；Raw 与 ETF Basic 无依赖。
3. Silver 读取执行时冻结的最新 ready `silver_etf_basic`，只筛 `.SH/.SZ` 现行上市 ETF，并把 `trade_date` 转为 `DATE`。
4. `fund_daily` Raw/Silver 都使用 11 个源字段，保留 `change`，禁止出现 `change_amount`。
5. `fund_adj` Raw/Silver 都使用 4 个源字段，显式包含 `discount_rate`。
6. 四个资产复用 `cn_a_etf_mins_trade_days`，Bootstrap 起点为 2025 年第一个已注册日期。
7. staging 只写 `/Volumes/datasource/data_lake_staging`，正式文件只写 `/Volumes/datasource/data_lake`。
8. 普通writer／原Bootstrap：新文件原子提升；已有等价文件复用；内容冲突立即停止且不覆盖。§11.9的指定缺行追加及检查做法已确认，2026-10-23已授权按§11.9.17逐阶段执行原范围，不增加普通writer的覆盖开关。
9. 所有生产 DuckDB 连接来自 `DuckDBResource`，所有 Parquet schema 读取显式 `hive_partitioning=false`。
10. 四个 Sensor 默认 `STOPPED`，基金日线 Raw、ETF 日线 Silver 窗口从上海时间 19:00 开始，基金复权因子 Raw、ETF 复权因子 Silver 保持 21:00，每 tick 每 Sensor 最多一个 run。详见 [19:00 实施约束](#etf-daily-window-1900)。

第3项及 §9 的最新 Basic 全文件筛选用于正常生成；§11.9 只核对新增行，不重新筛选历史原有行。该区别不改变源字段合同、资产 schema 或正常生成规则。

### 1.2 禁止

- 禁止从 Prod DB、旧 Lake Root 或 `lake_console/backend` 读取这两个数据集。
- 禁止修改 `_fetch_all_pages` 或用它实现新资产。
- 禁止新增分页框架、Tushare client、数据库表、状态表或配置项。
- 禁止在 Raw 请求或写入前按 Basic、后缀或代码池删行。
- 禁止在 Silver 中改字段名、补值、修值、裁剪 `discount_rate` 或生成派生行情。
- 禁止把 `fund_daily` 与 `fund_adj` 的 Raw 代码集合强制对齐。
- 禁止让 Sensor 追赶 2025 年以来全历史。
- 禁止使用 Kopia、跨历史大事务、跨日全量 DataFrame 或并发 Tushare 请求。
- 禁止在隔离性能测试中同步全量历史，或构造无意义的超大满页 fake 数据。

### 1.3 决策状态

字段、日期、路径、资产名、Job/Sensor 名、各链路运行窗口、Raw/Silver 边界、Basic latest-only、分页 limit、请求预算、价格容差、20 日批次和 2.5 倍空间系数都已冻结。

2026-09-04 后置 review 已关闭：`fund_adj` coverage 升级 blocking/ERROR，`fund_daily` 保持 WARN。当前固定合同与编码要求见 §11.6，不再保留运行时可选策略。

2026-09-04 结案决定：四个 Sensor 获批启用并完成当日日常验收后，管理员明确要求直接结案；原连续三个交易日观察不再作为结案条件。剩余两日未执行，不宣称三日验证已通过。该决定只调整结案门槛，不改变运行窗口、readiness、coverage 或写入规则；证据见 §19 P6 与技术方案 §13 P6。

---

## 2. 当前代码复用与明确不复用

### 2.1 直接复用

| 当前能力 | 位置 | 本需求用途 |
| --- | --- | --- |
| `TushareResource` / `DuckDBResource` | `defs/resources.py` | 显式 fields 与统一 DuckDB 连接 |
| `execute_bounded_pages` / `TushareRequestPolicy` | `defs/tushare_request_policy.py` | 有界 offset 分页、重试、限速、跨页去重 |
| ETF Basic latest selector | `defs/asset_guards/etf_basic_readiness.py` | Silver 冻结最新 ready Basic |
| `EtfBasicSilverSnapshotReference` | `defs/run_contracts/etf_basic.py` | Basic 精确身份 |
| `classify_etf_basic_requestability` | 同上 | 复用现行 ETF serving 筛选语义 |
| `cn_a_etf_mins_trade_days` | `defs/partitions.py` | 四资产共享交易日 |
| metadata/tags/cursor/run-key builders | `defs/run_contracts/**` | 现有治理合同 |
| idx factor Raw/Silver writer 结构 | `defs/io/idx_factor_pro_*_writer.py` | page-bounded staging、候选校验、原子提升参考 |
| ETF mins batch readiness 结构 | `defs/asset_guards/etf_mins_lake_readiness.py` | 最近 10 日批量 readiness 参考 |
| idx factor Bootstrap 结构 | `defs/bootstrap/idx_factor_pro_bootstrap_*` | Plan/checkpoint/promotion/events 参考 |

### 2.2 不复用

1. 不复用 `fetch_tushare_partition_to_raw(...)`：它内部使用无请求次数/时间预算的 `_fetch_all_pages`，并把整日全部行累积在 Python 列表。
2. 不修改 `execute_bounded_pages(...)`：CodeGraph 显示改动会影响至少 24 个符号；新资产只传入自己的小预算策略。
3. 不复用股票 `daily/adj_factor` 的对象池与日期集合。
4. 不复用 ETF mins 的 Prod coverage reference；本需求 Raw 来源是 Tushare，且 Raw 不绑定 Basic。
5. 不复制 ETF mins 五频 N3A/N3B、零行文件和历史网格审计。

---

## 3. 最终 Definition 与 Catalog 名称

### 3.1 Asset、Job、Sensor

| Asset key | dataset_id | 中文名 | Job | Sensor |
| --- | --- | --- | --- | --- |
| `raw_tushare_fund_daily` | `fund_daily` | 基金日线行情 | `raw_fund_daily_update_job` | `raw_fund_daily_update_job_sensor` |
| `silver_etf_daily` | `etf_daily` | ETF 日线行情 | `silver_etf_daily_update_job` | `silver_etf_daily_update_job_sensor` |
| `raw_tushare_fund_adj` | `fund_adj` | 基金复权因子 | `raw_fund_adj_update_job` | `raw_fund_adj_update_job_sensor` |
| `silver_etf_adj_factor` | `etf_adj_factor` | ETF 复权因子 | `silver_etf_adj_factor_update_job` | `silver_etf_adj_factor_update_job_sensor` |

四个资产都使用 `group_name="quote"` 和 `DataDomain.QUOTE_DATA`。Job 名遵守“layer + asset family + mode + job”，不重复 Raw asset 的源系统限定词。

### 3.2 Check

```text
raw_tushare_fund_daily_source_contract_check
raw_tushare_fund_daily_partition_scope_check
raw_tushare_fund_daily_key_integrity_check
raw_tushare_fund_adj_source_contract_check
raw_tushare_fund_adj_partition_scope_check
raw_tushare_fund_adj_key_integrity_check

silver_etf_daily_contract_check
silver_etf_daily_source_filter_check
silver_etf_daily_source_parity_check
silver_etf_daily_key_integrity_check
silver_etf_daily_bar_domain_check
silver_etf_daily_basic_coverage_check          # blocking=False

silver_etf_adj_factor_contract_check
silver_etf_adj_factor_source_filter_check
silver_etf_adj_factor_source_parity_check
silver_etf_adj_factor_key_integrity_check
silver_etf_adj_factor_domain_check
silver_etf_adj_factor_basic_coverage_check     # blocking=True, severity=ERROR
```

Catalog 的 `blocking_check_names` 包含因子 coverage，不包含日线 coverage WARN。

---

## 4. 文件级改动清单

### 4.1 新增生产文件

| 文件 | 责任 |
| --- | --- |
| `defs/run_contracts/etf_daily.py` | 字段、类型、名称、请求、策略、阈值、拒绝码和纯合同 |
| `defs/io/etf_daily_raw_writer.py` | 两个 Raw 的分页、候选、审计、等价复用和原子提升 |
| `defs/io/etf_daily_silver_writer.py` | 两个 Silver 的 Basic 筛选、DATE cast、候选与原子提升 |
| `defs/assets/etf_daily.py` | 四个 asset definitions 和 materialization metadata |
| `defs/checks/etf_daily_checks.py` | 17 个 blocking checks 与 1 个日线 coverage WARN check |
| `defs/asset_guards/etf_daily_lake_readiness.py` | 最近 10 日 Raw/Silver 批量 readiness |
| `defs/asset_guards/etf_daily_source_probe.py` | 两接口 offset=0 非空发布探测 |
| `defs/jobs/etf_daily.py` | 四个单层 asset jobs |
| `defs/sensors/etf_daily_sensor.py` | 四个 stopped-by-default sensors |
| `defs/bootstrap/etf_daily_bootstrap_plan.py` | 分别生成 Raw Plan 与 Silver Plan，冻结各阶段边界、路径、空间与 hash |
| `defs/bootstrap/etf_daily_bootstrap_apply.py` | bounded sample、Raw/Silver apply 与 checkpoint |
| `defs/bootstrap/etf_daily_bootstrap_audit.py` | 全区间物理/coverage/profile/post-audit |
| `defs/bootstrap/etf_daily_raw_batch_audit.py` | 数据集/年度 Raw 结构、hash、质量和 coverage 批量审计 |
| `defs/bootstrap/etf_daily_physical_batch_audit.py` | 数据集/年度 Raw/Silver 物理验收，保持逐文件证据 |
| `defs/bootstrap/etf_daily_bootstrap_events.py` | runless event plan/apply/post-audit |
| `defs/bootstrap/etf_daily_bootstrap_cli.py` | 受控命令入口和阶段确认参数 |

### 4.2 修改生产文件

| 文件 | 修改 |
| --- | --- |
| `defs/run_contracts/asset_column_schemas.py` | 增加四套 schema |
| `defs/paths.py` | 增加四个正式 path helper 和四个 staging helper |
| `defs/catalog/name_mapping.py` | 增加四个 dataset_id 中文名 |
| `defs/catalog/lake_assets.py` | 增加四个 PartitionModel、definitions 和 catalog entries |
| `defs/sensors/etf_mins_partition_sensor.py` | 只把说明改成“ETF 行情共享交易日”，不改 Definition 名称或行为 |

### 4.3 明确不修改

```text
defs/partitions.py
defs/resources.py
defs/tushare_request_policy.py
defs/tushare_api_io.py
任何 src/foundation DatasetDefinition / DatasetExecutionPlan
任何 Prod DB、ClickHouse 或前端代码
```

Definitions 使用现有 `load_from_defs_folder(...)` 自动发现，不新增手写聚合表。

---

## 5. Run contract

### 5.1 常量

`defs/run_contracts/etf_daily.py` 冻结：

```python
FUND_DAILY_API_NAME = "fund_daily"
FUND_ADJ_API_NAME = "fund_adj"
FUND_DAILY_PAGE_LIMIT = 5_000
FUND_ADJ_PAGE_LIMIT = 2_000

ETF_DAILY_SENSOR_WINDOW_LIMIT = 10
ETF_DAILY_BOOTSTRAP_START_DATE = date(2025, 1, 1)
ETF_DAILY_BOOTSTRAP_BATCH_DAYS = 20
ETF_DAILY_BOOTSTRAP_CHECK_EVENT_TAIL_DAYS = 20
ETF_DAILY_DISK_SAFETY_FACTOR = Decimal("2.5")
ETF_DAILY_AUTOMATION_CONTRACT_REVISION = "v1"
ETF_DAILY_CHANGE_TOLERANCE = 1e-6
ETF_DAILY_PCT_CHG_TOLERANCE = 0.01
ETF_DAILY_DIAGNOSTIC_SAMPLE_LIMIT = 20
```

业务常量不得通过 env、Launchpad 或 Sensor cursor 覆盖。

### 5.2 字段与类型

```python
FUND_DAILY_SOURCE_COLUMNS = (
    "ts_code", "trade_date", "pre_close", "open", "high", "low",
    "close", "change", "pct_chg", "vol", "amount",
)
FUND_ADJ_SOURCE_COLUMNS = (
    "ts_code", "trade_date", "adj_factor", "discount_rate",
)
```

Raw 的 `ts_code/trade_date` 为 `VARCHAR`，其余为可空 `DOUBLE`。Silver 字段集合和顺序完全相同，只把 `trade_date` 改为 `DATE`。类型映射使用 `MappingProxyType`。

### 5.3 日期、offset 与请求

```python
def normalize_etf_daily_trade_date(value: str | date) -> str:
    """严格返回 YYYY-MM-DD；拒绝 datetime、非补零日期和非法日期。"""

def _validated_offset(offset: int, *, page_limit: int) -> int:
    """要求非负整数且是 page_limit 的整数倍。"""

@dataclass(frozen=True, slots=True)
class EtfDailySourceRequest:
    api_name: str
    params: Mapping[str, object]
    fields: tuple[str, ...]

def build_fund_daily_request(partition_key, offset) -> EtfDailySourceRequest: ...
def build_fund_adj_request(partition_key, offset) -> EtfDailySourceRequest: ...
```

params 精确为：

```python
{
    "trade_date": normalized_date.replace("-", ""),
    "limit": PAGE_LIMIT,
    "offset": validated_offset,
}
```

不接受 `ts_code`、`start_date`、`end_date` 或额外业务参数。

### 5.4 请求策略

```python
FUND_DAILY_REQUEST_POLICY = TushareRequestPolicy(
    minimum_interval_seconds=0.13,
    max_retries=1,
    max_requests=2,
    max_elapsed_seconds=30.0,
)
FUND_ADJ_REQUEST_POLICY = TushareRequestPolicy(
    minimum_interval_seconds=0.13,
    max_retries=1,
    max_requests=4,
    max_elapsed_seconds=30.0,
)
```

其余 backoff 沿用当前默认值。`max_requests` 包含重试；结果只要 `ready=False` 就不得生成或提升候选。

### 5.5 拒绝码

```text
NON_EXCHANGE_SUFFIX
BASIC_CODE_ABSENT
EXCHANGE_MISMATCH
STATUS_NOT_LISTED
LIST_DATE_NULL
LIST_DATE_AFTER_TRADE_DATE
```

分类纯函数输入一行 Raw、一行可选 Basic 和 `trade_date`，输出一个 reason 或 `None`。它要与 `classify_etf_basic_requestability` 的现行语义做单测对账，禁止复制漂移。

---

## 6. Asset schema contract

在 `asset_column_schemas.py` 新增：

```text
RAW_TUSHARE_FUND_DAILY_SCHEMA
SILVER_ETF_DAILY_SCHEMA
RAW_TUSHARE_FUND_ADJ_SCHEMA
SILVER_ETF_ADJ_FACTOR_SCHEMA
```

`fund_daily` 逐列为 `ts_code,trade_date,pre_close,open,high,low,close,change,pct_chg,vol,amount`。`fund_adj` 逐列为 `ts_code,trade_date,adj_factor,discount_rate`。

Raw `trade_date` 为 `VARCHAR`，Silver 为 `DATE`；其余字段名、顺序和类型不变。静态测试必须断言：`change` 存在，四个新 schema、SQL 投影和 metadata 中都没有 `change_amount`；`discount_rate` 在 Raw/Silver 中都存在且 nullable。

---

## 7. Path 与 Catalog

### 7.1 Path helpers

`defs/paths.py` 新增：

```python
raw_fund_daily_path(root, partition_key)
silver_etf_daily_path(root, partition_key)
raw_fund_adj_path(root, partition_key)
silver_etf_adj_factor_path(root, partition_key)
```

分别返回：

```text
raw/tushare/fund_daily/trade_date={date}/part-000.parquet
silver/quote/etf_daily/trade_date={date}/part-000.parquet
raw/tushare/fund_adj/trade_date={date}/part-000.parquet
silver/quote/etf_adj_factor/trade_date={date}/part-000.parquet
```

再增加四个公开 staging helper，按 `staging_root/etf_daily/operation_id=<id>/<asset_key>/trade_date=<date>/part-000.parquet` 返回。内部可共享私有函数，但公开 API 不接受任意 layer/asset 字符串。所有参数严格归一化并拒绝路径穿越。

### 7.2 PartitionModel 与 entries

新增：

```text
TRADE_DATE_PARTITION_RAW_FUND_DAILY
TRADE_DATE_PARTITION_SILVER_ETF_DAILY
TRADE_DATE_PARTITION_RAW_FUND_ADJ
TRADE_DATE_PARTITION_SILVER_ETF_ADJ_FACTOR
```

四者 family 都是 `TRADE_DATE_PARTITION`、维度 `trade_date`、布局 `PARTITION_FILE`。

Raw entries：`SourceSystem.TUSHARE`、`TUSHARE_RAW_CONTRACT`、日常和 Bootstrap 都是 `TUSHARE_API`、`PARTITION_FILE_ATOMIC_REPLACE`、`SUPPORTS_RUNLESS_EVENT_BACKFILL`、`compute_engine=TUSHARE_RESOURCE`、`python_row_loop_allowed=False`。

Silver entries：`SourceSystem.DERIVED`、`DERIVED_CONTRACT`、来源 `DERIVED_FROM_ASSETS`、`compute_engine=DUCKDB_SQL`，其余写入/event/batch 口径与 Raw 对齐。

source docs 固定为：

```text
docs/sources/tushare/ETF专题/0127_ETF日线行情.md
docs/sources/tushare/ETF专题/0199_基金复权因子.md
```

---

## 8. Raw writer

### 8.1 公开 API 与结果

`defs/io/etf_daily_raw_writer.py` 只暴露：

```python
def write_fund_daily_raw_partition(
    *, lake_root_path: Path, staging_root_path: Path,
    duckdb_resource: DuckDBResource, tushare: TushareResource,
    partition_key: str, operation_id: str,
) -> EtfDailyRawWriteResult: ...

def write_fund_adj_raw_partition(...) -> EtfDailyRawWriteResult: ...
```

私有 `_write_etf_daily_raw_partition(spec=...)` 只接受模块内冻结的两个 spec，不变成任意 API/任意 schema 的通用搬运器。

结果至少含 asset/partition、target/staging、`write_new|reuse_existing`、source/normalized/written 行数、page/request/retry、elapsed、content hash 和文件字节。

### 8.2 预检

1. Lake/staging 根必须存在、同文件系统；
2. partition 与 operation id 合法；
3. 同 operation staging 残留直接停止；
4. 正式父目录可创建；
5. 不因正式目标已存在就直接返回，必须拉当前候选判定等价或冲突。

### 8.3 page-bounded 累积

在一个 `DuckDBResource.connect()` 中创建固定 schema 临时表。`execute_bounded_pages(...)` 使用：

```python
page_size=PAGE_LIMIT
policy=FUND_*_REQUEST_POLICY
scope=f"{api_name}:{partition_key}"
row_key=lambda row: (row.get("ts_code"), row.get("trade_date"))
retain_rows=False
consume_page=consume_page
```

`request_page(offset)` 只调用对应 request builder 与 `tushare.call(...)`。`extract_rows` 对非空结果要求 columns 精确；空结果最终由整分区非空门禁阻断。

`consume_page` 只创建当前页 DataFrame，注册到 DuckDB，显式 CAST，检查 key/date 后 `INSERT ... SELECT` 到 accumulator，随后注销 relation 并释放页面。禁止跨日或跨页保留 Python 行列表。

### 8.4 候选、审计与提升

分页只有 `ready=True` 且累计行数大于 0 才能：

```sql
COPY (
  SELECT <frozen columns>
  FROM accumulator
  ORDER BY ts_code, trade_date
) TO '<staging>' (FORMAT PARQUET, COMPRESSION ZSTD);
```

Raw SQL 禁止 Basic join 或后缀过滤。

纯审计函数：

```python
audit_etf_daily_raw_relation(
    connection, *, relation_sql, spec, partition_key,
    expected_source_row_count=None,
) -> EtfDailyRawAudit
```

输出字段/类型/行数、空 key、重复 key、错误日期、内容 hash、错误码和最多 20 个样本。writer 与 checks 共用它。

内容 hash 对按 key 排序、按冻结字段顺序编码的完整 relation 做 SHA-256，不使用 Parquet 字节 hash。测试证明行物理顺序不同但值相同 hash 相同，任一字段/null/行数变化 hash 改变。

提升规则：

```text
target missing -> os.replace -> write_new
target exists -> 审计 schema/row/hash + 双向 EXCEPT ALL
  等价 -> 删除 staging -> reuse_existing
  不等价或不可读 -> 删除 staging -> conflict error，正式文件不变
```

---

## 9. Silver writer

### 9.1 公开 API

```python
write_etf_daily_silver_partition(
    *, lake_root_path, staging_root_path, duckdb_resource,
    partition_key, operation_id,
    basic_reference: EtfBasicSilverSnapshotReference,
) -> EtfDailySilverWriteResult

write_etf_adj_factor_silver_partition(...) -> EtfDailySilverWriteResult
```

结果至少含 target/staging/write mode、Raw/selected/rejected/written 行数、reason counts、Basic fingerprint/hash/URI、content hash、文件字节和有界样本。

### 9.2 Basic reference

日常 Silver asset 在调用 writer 前用上海当前日期调用：

```python
select_latest_etf_basic_snapshot_reference(
    instance=context.instance,
    lake_root_path=lake_root.root(),
    duckdb_resource=duckdb,
    eligibility_as_of=now.date(),
    required_freshness_date=now.date(),
)
```

writer 要求 reference 合同有效且 URI 对应正式 path。日常不把 reference 暴露为运营输入。历史链的 Raw Plan 和 Raw apply 不选择、不冻结、不验证 Basic；Raw 全量完成并通过审计后，Silver Plan 才冻结一次 reference。Silver apply 每次启动重新选择 latest 并要求 fingerprint 与 Silver Plan 完全一致，writer 不自行换版本。

### 9.3 分类与投影

Silver 一次打开同分区 Raw 与 `basic_reference.silver_uri`。分类优先级为：非 `.SH/.SZ`、Basic absent、exchange mismatch、非 L、list_date null、list_date 晚于行情日，最后才 selected。实现要与 `classify_etf_basic_requestability` fixture 对账。

`silver_etf_daily` 投影严格为：

```sql
SELECT
  r.ts_code,
  strptime(r.trade_date, '%Y%m%d')::DATE AS trade_date,
  r.pre_close, r.open, r.high, r.low, r.close,
  r.change, r.pct_chg, r.vol, r.amount
FROM classified r
WHERE rejection_reason IS NULL
ORDER BY r.ts_code, r.trade_date
```

`silver_etf_adj_factor` 投影严格为：

```sql
SELECT
  r.ts_code,
  strptime(r.trade_date, '%Y%m%d')::DATE AS trade_date,
  r.adj_factor,
  r.discount_rate
FROM classified r
WHERE rejection_reason IS NULL
ORDER BY r.ts_code, r.trade_date
```

禁止 `COALESCE`、`ROUND`、`ABS`、clamp、去重或字段别名变化。

### 9.4 候选 validator 与提升

候选提升前只检查文件可读、schema、日期、主键、Basic 身份、`selected+rejected=raw`、与同一 selected SQL 双向等价。价格/OHLC/复权因子/coverage 留给正式 checks。

普通 writer 提升规则与 Raw 相同；不能覆盖由旧 Basic 生成且内容不同的历史正式文件。§11.9 的指定追加是设计已确认、正式实现和执行仍待完成的独立维护入口，不改变此 writer 规则。

---

## 10. Asset definitions

`defs/assets/etf_daily.py` 定义四个 assets。Raw 函数参数为 context、lake_root、duckdb、tushare；Silver 为 context、lake_root、duckdb，并用 `deps=[同分区 Raw, silver_etf_basic]` 声明 lineage，不通过 IO manager 传 DataFrame。

Asset 函数只做 root preflight、调用 writer、结构化日志和 `MaterializeResult`，不复制 SQL。

Definition metadata 固定登记 dataset/source/contract/schema/path/source API/doc/partition set。Materialization metadata 通过统一 builder，Raw 记录 API、脱敏 params、fields、limit、page/request/retry、source/normalized/written、hash、size、write mode；Silver 再记录 Raw/selected/rejected、reason counts 和 Basic reference fingerprint/hash/URI。

metadata 不写 token、完整代码清单、完整行样本、未命名空间 key 或 `change_amount`。

---

## 11. Asset checks

### 11.1 共享审计结果

以下为普通文件规则；§11.8 已批准且验收过的旧补值文件按该节核对原验收和实际内容未变，checks/readiness 共用判断。不得将这一历史核验扩大到其他文件。checks 不重新实现 writer 逻辑。Raw checks 调用 `audit_etf_daily_raw_relation`；Silver checks 调用 `audit_etf_daily_silver_relation` 和 `audit_etf_daily_source_parity`。所有 check metadata 使用 `build_check_metadata(...)`，包含 scope、路径、检查行数、失败数、最多 20 个样本、结论和下一步。

### 11.2 Raw checks

| Check | blocking | 判断 |
| --- | --- | --- |
| `*_source_contract_check` | 是 | 文件可读、字段/类型顺序精确，materialization 中 source/normalized/written 行数一致 |
| `*_partition_scope_check` | 是 | 行数大于 0，文件内日期全部等于分区 |
| `*_key_integrity_check` | 是 | `ts_code/trade_date` 非空且联合主键唯一 |

Raw check 不读取 ETF Basic，不按代码后缀判污染，也不比较两个 Raw 的代码集合。

### 11.3 Silver contract/filter/parity/key checks

| Check | blocking | 判断 |
| --- | --- | --- |
| `*_contract_check` | 是 | 文件可读、字段/类型/顺序精确，日期等于分区 |
| `*_source_filter_check` | 是 | Basic reference 可复算；输出每行符合 suffix/exchange/status/list_date |
| `*_source_parity_check` | 是 | 普通文件与 Raw + frozen Basic + DATE cast 双向等价；selected+rejected=raw。§11.8 指定旧补值结果只核对原验收与输入输出未变，不重造补值行 |
| `*_key_integrity_check` | 是 | `ts_code/trade_date` 非空唯一 |

check 必须读取当前 Silver materialization metadata 中的 Basic reference，不能再次选择“此刻最新”的另一版 Basic，否则 check 与产出会错绑。

### 11.4 `silver_etf_daily_bar_domain_check`

一条聚合 SQL 统计：

```text
null_or_nonfinite_price_count
non_positive_price_count
ohlc_relation_failure_count
null_or_nonfinite_volume_count
negative_volume_count
change_formula_failure_count
pct_chg_formula_failure_count
```

公式：

```text
abs(change - (close - pre_close)) <= 1e-6
abs(pct_chg - (close - pre_close) / pre_close * 100) <= 0.01
```

只在 `pre_close > 0` 且参与字段有限时判断公式；前置无效值由对应计数单独失败，避免除零或 NaN 掩盖。

### 11.5 `silver_etf_adj_factor_domain_check`

统计：

```text
adj_factor_null_count
adj_factor_nonfinite_count
adj_factor_non_positive_count
discount_rate_nonfinite_count  # null 不计失败
```

禁止新增 `discount_rate` 的最大/最小阻断阈值。

### 11.6 Coverage：日线 WARN、因子 blocking

两个 coverage checks 都输出 expected、Raw matching、Silver、missing、extra 数量和有界样本。

- `silver_etf_daily_basic_coverage_check(blocking=False)` 固定为 WARN。
- `silver_etf_adj_factor_basic_coverage_check(blocking=True)`：2026-09-04 已批准升级，失败级别为 ERROR。`missing_expected_code_count > 0` 或 `silver_extra_code_count > 0` 失败；不能计算 coverage 时也失败。`raw_extra_code_count` 不参与失败。
- 现行代码的 `ETF_DAILY_COVERAGE_POLICY_REVISION = "fund_daily_warn__fund_adj_blocking_v3"`（v2 仅为 2026-09-04 历史标记；本次不改代码标记或管理员确认的规则）；因子 coverage 加入 `SILVER_ETF_ADJ_FACTOR_BLOCKING_CHECKS`，Catalog 引用同一名单。check factory 直接使用该名单，禁止再追加 coverage 导致重复注册。
- `EtfDailyCoverageAudit.error_codes` 统一缺码/多余 Silver 代码的失败事实，日常 check、因子 readiness、Bootstrap 物理验收共用。日线仍只告警。事件补录只有通过当前因子 coverage 验收后才能记录成功。
- 不改 Raw/Silver 字段、写入原子性或 source filter，不在 writer 内补值/删行/回滚；阻断的是可用性和验收。

### 11.7 历史补值与批准记录（实现已清理）

2026-09-21按当时批准恢复9月15日至18日的因子 Silver：各新增唯一人工行 `512390.SH / 对应日期 / 1.3094 / NULL`，从1649行增至1650行，各六项 blocking checks 均通过且绑定原物化。Raw、历史失败记录和sensor状态未改变。此后累计18个日期曾有批准补值；本次全部保留原文件和旧事件。

原模块、登记YAML、自动补行、源恢复冻结值限制和特许覆盖实现已删除，旧开发与退出操作说明撤下。历史批准和内容依据保留，详见方案 §8.4、§8.5及本节之后的真实核验；本段不能用于恢复运行依赖。当前覆盖合同标记继续使用代码既有v3，本次不调整合同标记或管理员规则。

2026-09-04 coverage 升级验收记录：ETF 日线定向与静态门禁共 279 项通过；`dg check defs`、Ruff、文档完整性检查通过。2/10 日因子 readiness 分别执行 4/20 次新增 coverage SQL，每资产仍只有一次 materialization 查询；缺码时不 ready，检查前后文件内容不变。07:10 正式只读复验 812 个 Raw 文件、1,460,629 行 manifest 未变，字段继承不变；当时因错误的“执行自然日必须更新”规则停止在 Silver Plan 之前。该历史阻断不代表 Basic 数据有问题，现行新鲜度口径以 §16.2.1 为准。

---

### 11.8 2026-10-21：删除补值，历史不动，统一历史检查

对应方案 §8.5，业务口径已由管理员确认。本节设计已完成代码清理与隔离验收，正式重载尚未执行；结果见 §11.8.7。此前重建 18 日历史的提案已经撤回，644 条其他 ETF 记录变化不属于本次范围；不再保留候选生成、原子替换、历史 job 重跑或历史事件补录的执行步骤。

本节“本次／本轮／历史不动”指2026-10-21的512390清理任务。随后单独确认的56只ETF缺行追加见 §11.9，正式实现和执行仍待完成；该维护不得删除或修改任何512390原有行，不得重开补值逻辑。

#### 11.8.1 开发约束与当前依据

| 已确认约束 | 清理前代码位置及事实 | 设计落点 |
| --- | --- | --- |
| 2026-10-19 起不补 `512390.SH` | `assets/etf_daily.py:silver_etf_adj_factor` 使用最新 Basic；该代码已为 D，当前未注入 | 保留最新 Basic 分类和日期转换，删除所有自动补行；不设置未来重启补值的开关 |
| 19 日之前的历史不动 | 已有 18 日物化记录包含批准补值，旧文件冻结了当时 Basic | 只读已有验收证据；Raw、Basic、Silver、物化、旧检查记录均不改；不重新以最新 Basic 生成历史候选 |
| 历史检查不依赖补值 | `checks/etf_daily_checks.py` 与 `asset_guards/etf_daily_lake_readiness.py` 当前均调用例外解析器 | 共用一个历史检查实现，证明旧验收成立且文件未变；不重新构造冻结因子、不读取 YAML、不硬编码因子值 |
| 正常规则继续有效 | source parity、coverage、schema/key/date/domain 和文件指纹核验 | 历史证据缺失、错绑、失败或文件变化仍阻断；当前应有代码缺行仍 ERROR，不降级为 WARN |
| 不扩大到其他 ETF | 旧整份重建曾测算其他记录会变化 | 删除该重建提案；不补 644 条，不改 ETF 日线、分钟线、Prod 或其他历史文件 |

CodeGraph 已使用 `codegraph_explore`、`codegraph_impact(depth=3)`；源码核对补齐 writer、checks、readiness、asset、sensor 和 bootstrap 的动态调用。只有因子补值机制及其历史检查进入清理，不改工程依赖，不引入 Prod/API/前端消费者迁移。此前[只读报告](../../reports/etf_adj_factor_workaround_retirement_audit_20261021.json)的重建数量仅为已撤回提案的历史计算，不是本次验收目标。

#### 11.8.2 新写入与历史检查分别负责什么

**新写入继续使用最新通过检查的 Basic。** 沿用现有 `classify_etf_basic_requestability` / `etf_daily_classified_select` 与常规投影，只从 Raw 筛选并转换日期。Basic 为 D 不进入新 Silver；L 且符合日期口径的代码仍要求因子覆盖。删除补值后，不再把相同冻结值作为源端数值限制；已有目标仅允许等价复用，冲突仍拒绝覆盖。本次不调用历史写入 job，不能把一次旧日期写入请求解释为重建授权。

**历史检查认可已批准、已验收且未改变的旧结果，不重新生成它。** 此次调整仅用于 19 日之前已有的批准补值文件，不将所有旧文件改成不做源对账，也不将最新 Basic 叠加到历史检查中重新定义其覆盖范围。旧 Basic 引用仅用于核对当时依据是否改变，不调用旧补值解析器或生成值的函数。

开发时的具体关联规则如下，全部从既有正式记录读取，不增加运行时名单或补值配置：

- 先保留目标 Silver 记录的编号、run_id、日期和 metadata，扩展当前只保存 metadata 的 `_MaterializationEvidence`，不能先丢弃记录身份再按日期猜测。
- 范围识别同时要求：因子资产、日期早于2026-10-19、原物化 `approved_exception_row_count=1`、`exception_sample_codes` 恰为512390.SH；原 source_parity/coverage 检查中的补值数量、代码及登记内容 hash 须与该原物化一致。登记 hash 只作为已有记录之间的身份比较，不加载已删除 YAML、不按它生成值；缺失或不匹配即拒绝。原18日批准范围的身份必须保持，不能只凭旧日期、旧成功或任意非零数量放行。
- 六项原检查按“目标物化编号 + 原 run_id + 资产 + 检查名 + 日期”匹配并检查实际 target；不得以全资产最近六条或其他日期的成功替代。原验收与清理后重查分开；后续失败或记录不明不能自动回退到某次成功，须阻断并说明。
- Raw 原依据按同资产、同业务日期，在该 Silver 原写入之前最近一次 Raw 物化取得；核对原 Raw 路径、行数、内容 hash 和现存文件。不得把 Basic 的 raw_snapshot_hash 当成 fund_adj Raw hash，不得用当前 Raw 的新版本作为历史基准。原日期批量取得这些记录；查询截断、缺项或时间顺序不明均拒绝。
- 原 Basic 直接使用 Silver 已冻结的 Raw/Silver URI 与 hash，只核对原内容；不选择此刻最新 Basic 去重算历史。比较内容指纹而不是修改时间，内容相同的文件时间变化不应误拦。

历史检查与 readiness 共用以下条件，缺一不可：

1. 目标资产、分区、物化与实际文件对应，存在当时批准补值及正式验收的可追溯事实。只读取现有记录，不新增配置/YAML/名单、历史结果表或补值数据资产；日期早于 19 日不是单独放行条件。
2. 原六项 blocking checks 已通过，且都绑定该目标物化；不能拿其他日期、其他物化或这次复查新产生的结果替代原验收依据。仅有历史 SUCCESS、物化或一条绿色检查不足以认定通过。
3. 实际 Silver 的 schema、主键、分区日期、行数、数值合同和已有内容指纹匹配原物化/验收。不能仅检查文件存在、行数或更新时间；更不能从当前输出反向生成“历史 expected”。
4. 原 Basic 引用、内容 hash、路径与历史依据相符；Raw 能对应到原验收使用的版本且内容未变。`build_check_metadata` 现有 `input_file_paths` 只记路径，不包含内容 hash；不能据此声称输入未变。必须从已有 Raw/Basic 物化、源对账和目标验收记录中追到原内容依据，再与物理文件比较；若关联或 hash 证据缺失，先停止并报告，不能现场生成新基准来补齐。
5. 原验收中存在的人工补值仍按当时批准事实保留，检查结果必须表明核验的是既有历史文件，没有声称人工行来自 Tushare、没有重新请求源或进行补值。

这明确采用“原验收记录 + 实际输入输出未变”的历史检查依据，不把旧检查通过等同于文件事实，不继续按已删除的生成逻辑重算 parity。正式 check 与日常 readiness 必须共用这些条件，符合性能治理 §5.1 的事件和文件证据边界；不能让二者各自认定通过。开发前先核验这些历史证据是否确实可读且足够；本轮18日只读核验已验证原记录和内容依据可用，见 §11.8.6；新读取实现及隔离预算验证见 §11.8.7；正式重载尚未执行。

实现位置固定为 `defs/asset_guards/etf_adj_factor_history.py`，由正式 checks 和 readiness 共用；该模块只读取证据和文件，不提供写入或补值函数。保留原物化编号和 run_id 后，使用当前 `SqlEventLogStorage.index_connection()` 与 Dagster 表定义做两次有界集合查询：一次取窗口内每项原检查及最新检查，一次取每日期原 Silver 写入之前最近的 Raw。原检查最多60项，最新检查最多60项，原 Raw 最多10项；不按日期逐条查询。仓库 `stock_period_silver_readiness.py` 已使用相同存储入口，但其“只看最新检查”不能直接替代本次“原验收 + 最新状态”的要求，因此只借鉴读取方式，不复用其业务判断。存储不支持或证据不明则明确失败，不回退到生成补值。

当前 Dagster 的检查上下文通过 `context.run.run_id` 提供本次 run 编号（不是 `context.run_id`）；以安装版本的 `AssetCheckExecutionContext.run` 实现和真实隔离检查 job 验证该交接。正式检查正在执行时，仅排除当前检查 run 自己正在产生的记录，防止把自己尚未完成的检查误当成历史失败；当前 run 的新成功也不能作为原验收。日常 readiness 不排除任何 run，后续失败、错绑或未完成记录均不自动回退。隔离测试必须覆盖当前复查与后续失败，证明没有跳过真正失败。10日窗口中原 Basic 通过现有校验后复用；不新增配置、资产、版本迁移或运行入口。

#### 11.8.3 删除、保留与实现范围

| 位置 | 删除内容 | 保留或调整内容 |
| --- | --- | --- |
| `defs/corrections/etf_adj_factor_terminal_exceptions.py` / `.yaml` | 整个补值模块、登记、缓存、有效期和冻结值 | 不用 retired 继续保留运行依赖，不另建历史补值实现；其他 corrections 不动 |
| `defs/io/etf_daily_silver_writer.py` | 例外 import/类型/入参、`_etf_adj_factor_expected_select`、`_is_approved_terminal_exception_delta`、例外生成和特许覆盖；新结果不再输出补值 metadata | 使用普通 Raw+Basic 投影；`selected + rejected = raw`，新生成文件 `written = selected`；等价复用或新建，拒绝冲突覆盖 |
| `defs/checks/etf_daily_checks.py` | 调用补值解析器、重新构造补值候选、以生成候选验证旧人工行的逻辑 | 上述历史检查与现有正常 checks；旧 metadata 只作原验收证据，不再作为生成补值的参数；不改写旧 metadata |
| `defs/asset_guards/etf_daily_lake_readiness.py` | 例外 import、解析和生成值的传参 | 与 checks 共用历史核验；最近 10 日、最早缺口和禁止越过失败保持；按窗口批量读取证据 |
| `tests/test_etf_adj_factor_terminal_exceptions.py` 及既有 ETF 回归 | 专属补值生成、登记解析、特许覆盖的测试 | 改由正常写入和历史检查回归证明停止补值、历史不变、缺证据不放行；保留正常覆盖及冲突拒绝测试 |
| 方案 §8.4、LLD §11.7 和人工批准记录 | 开发清理完成后删除旧运行操作说明，不再作为维护入口 | 保留短历史说明、管理员批准和原始审计证据；不删除正式文件和旧事件 |

唯一删除的配置是仓库本地 YAML：原来由带缓存的 `default_etf_adj_factor_terminal_exception_registry()` 加载，消费者为因子 writer/check/readiness；代码 location 重新加载后删除生效。无替代 env、运营开关、数据库配置或新例外名单。10 月 19 日是本次明确确认的业务边界，不做可调整配置；实现时仅在现有合同处维护一份，不能散落在 writer、check、sensor 中各写一遍。

现有 bootstrap `_write_silver_pair` 会同时调用 ETF 日线和因子 writer，现有日常 writer 会拒绝不等价历史目标，均不是本次历史处理入口。本次不新增迁移脚本、CLI、job、asset 或历史重建能力。共享 writer 删除补值后的变化须回归其调用方，不能因此扩大到重新执行 bootstrap。若实现审计发现合同版本或其他消费者必须改动，先说明具体依赖与范围，不能借清理自动迁移其他数据集或使历史验收失效。

#### 11.8.4 顺序、失败、中断与性能预算

1. **先核验证据。** 仅对已知 18 日批准补值记录和最多 3 个正常对照做有界只读核验，列清原物化、六项原验收和输入/输出指纹是否能对应。不做全历史扫描，不补写证据。本轮已完成18日原六项检查、Raw/Silver及共同旧Basic内容核验；开发前只重核同一有界范围是否发生新变化，不扩成全历史。
2. **再同步改检查和清退生成逻辑。** 证据足够才进入开发；checks 与 readiness 共用同一实现，之后删除生成模块、YAML、writer 分支和专属测试。不能先删除导致窗口内历史检查失败，再用重建数据补救。
3. **隔离验证后做只读验收。** 不触发历史 Silver 写入、正式 check、runless event 或历史补录；先用隔离 instance、真实合同的小样本证明规则，再以正式已有记录和文件做只读核对。上线及正式任务执行仍按独立门禁列命令，不在本轮文档修改时执行。
4. **失败只报原因。** 缺原检查、检查错绑、原验收失败、Raw 版本无法对应、文件变化都必须阻断，并指出日期、文件或缺失证据。不重建、不补值、不补绿色事件，不因历史文件难处理而重新引入例外分支。
5. **中断与续查没有历史写入状态。** 只保留临时只读报告，续查仍限定原日期/批次；不创建 Lake staging 候选或提升 checkpoint。代码尚未重载时正式运行保持现状；后续上线若验证失败，停止该次上线处理，不通过修改历史数据来推进。

| 路径 | 数量、读取及预算 | 明确不做 |
| --- | --- | --- |
| 开发前证据核验 | 18 个日期 + 最多 3 个对照，每批最多 10 日；物化和六项检查按日期集合查询；1 thread / 256 MiB，30 秒预算 | 全局读取、按日深扫 event log、下载或补数据 |
| 日常检查 | 保持 10 日窗口；每资产至多 1 次批量物化查询；历史六项检查按窗口批量读取，最多 60 个目标检查；共享 Basic 引用只校验一次 | 逐日查询检查、重新生成补值、用最新 Basic 重算旧 Silver |
| 最后只读验收 / 中断后续查 | 日期范围同开发前核验，各 30 秒预算；复用批量记录和内容 hash 核验，输入漂移立即拒绝 | 新候选、原子替换、历史 job、历史事件登记、644 条记录处理 |
| 正式数据边界 | Tushare 新请求 0；Prod 读写 0；历史 Raw/Basic/Silver 写入 0；旧物化/检查记录写入 0 | 用补数或历史事件写入替代证据门禁 |

若现有存储 API 无法按预算批量取得证据，先调整读取方案并复核，不以“历史数量少”为由逐日查询或取消检查。预算是待测门禁，不是本轮性能实测通过结论。

#### 11.8.5 测试与口径对账

| 硬口径 | 必须验证的正向和反向情况 |
| --- | --- |
| 19 日起不补值 | Basic=D 且 Raw 无记录时，Silver 不生成512390；Raw 即使返回该代码，也按正常 D 过滤；没有上一日因子复制、固定值注入或特许覆盖 |
| 当前应有代码缺失仍阻断 | L 且符合上市日期的其他代码缺因子仍 ERROR；完整源数据正常通过；合法源因子改变不再被旧冻结值拒绝 |
| 历史数据不动 | 旧 Silver 中保留已批准人工行，Raw/Basic/Silver 文件与旧记录修改前后指纹相同；不调用写入入口或产生候选/历史事件；不要求新增其他 ETF 历史行 |
| 历史不依赖生成逻辑 | 移除模块/YAML 后，原验收齐全且文件未变的旧结果可核验；输入/输出改变、缺一项原检查、错绑、失败、仅有SUCCESS或仅有行数都不能通过；不得由本次新检查自证原验收 |
| 不扩大历史放行 | 未批准或未验收的旧额外行不能因日期早于19日就被认可；旧正常文件保持原检查，历史核验不足不触发补数 |
| 日常不被旧依赖卡住 | 最近10日同时含旧补值文件和19日之后正常文件，checks/readiness 结论一致；当前真正缺数和文件改变仍阻断最早日期 |

夹具字段、日期类型、原检查绑定与 hash 的依据来自当前真实生产者和现行合同，关键 expected 使用独立字面样本，不由待测函数生成。验证范围包括 ETF writer/checks/readiness、sensor、contract、bootstrap 的定向回归和静态护栏；不以隔离测试代替原证据可用性的真实只读核验。

本轮已完成上述代码调整与隔离验收，对账见 §11.8.7；正式重载尚未执行。后续如发现无法在“历史不动”范围内满足的条件，仍须报告，不回到整份历史重建方案。

#### 11.8.6 本轮真实只读核验结果

[核验报告](../../reports/etf_adj_factor_terminal_cleanup_readonly_verification_20261021.json)：18/18 个原 Silver 写入各有原 run 的六项成功且正确绑定的 blocking checks，共108项；各日原 Raw 物化与当前最新 Raw 物化编号相同，18份 Raw 内容 hash 及18份 Silver 内容 hash 均与原记录相同，字段/键/日期/数值合同无失败。共同旧 Basic 两份快照经管理员明确批准后各完整读取一次（Raw1829行、Silver1826行），规范化内容 hash 分别与原引用匹配。只读文件计算0.461秒不含该两份Basic复核及数据库查询；不是新生产读取实现的全程性能验收。

这证明本次保留的原数据未改变，不需要重建或改旧事件。报告不是运行时名单，开发仍从正式已有记录取依据。158011的源端、Raw和Silver覆盖差异及贴水率差异仅作单对象审计记录；不能转成本次补数任务，也不能据源日期齐全就断言旧Silver齐全。


#### 11.8.7 本轮实施与验收结果

| 已确认要求 | 实现与验收 |
| --- | --- |
| 停止补值，删除workaround | 模块/YAML/原生成测试已删除；writer 删除合并补行、冻结值限制、特许覆盖和新补值metadata。D 有/无源行均排除；L 缺因子仍由正式 coverage 阻断；合法源值变化正常接受 |
| 旧历史不动 | 历史检查仅核验原六项验收、原Raw、冻结Basic和实际Silver；新模块没有写入方法、冻结因子值或外部配置。文件内容、修改时间变化、缺检查、失败、错绑、未完成、未批准及19日之后错误声称补值均有正反测试 |
| 检查和日常判断一致 | checks/readiness 共用历史核验；旧文件与19日正常文件混合窗口通过；坏文件两端均失败。真实六项检查在隔离job运行并绑定原目标，未重新物化因子文件；测试辅助资产仅提供本版本所需的分区执行上下文，无数据I/O，不进入正式Definitions |
| 小窗口和共享Basic | 10日期隔离样本的原/最新检查与原Raw读取固定2条集合SQL，无逐日查库；共享Basic按引用只校验一次；原有最多10日窗口、最早失败不越过保持 |
| 真实只读核验 | 新证据读取实现核验18日原验收及最新检查均通过，36份Raw/Silver内容hash与原记录一致；1线程、内存上限配置256MB、无spill，合计4.22秒。两份旧Basic复用本轮此前经单独批准的完整核验，不重复完整读取；这里没有声称重新运行正式六项check |

测试按现行真实字段、日期类型和事件绑定构造字面历史样本，29项专项测试包括真实检查上下文的 `context.run.run_id`。ETF定向回归207项通过（含上述29项专项），受保护资产治理12项及增量治理6项通过，共225项、无跳过；数量和结果记入[核验报告](../../reports/etf_adj_factor_terminal_cleanup_readonly_verification_20261021.json)。资产治理/增量治理分别通过仓库既有受保护启动器运行，未过滤或弱化失败项；普通pytest的启动方式缺少该套件隔离上下文，相关单项最初失败不作为通过证据。Ruff致命基线、本次Python完整规则、隔离 `dg check defs --use-active-venv --no-check-yaml` 及文档检查通过。

CodeGraph已使用explore/impact(depth=3)及最终status，覆盖writer→checks/readiness、asset/sensor、bootstrap和对应测试；本次没有Prod/API/前端消费者、没有跨工程合同迁移。正式instance、Lake、任务和sensor均未被用作测试资源；正式读取只执行有界SELECT与文件审计，没有任何正式写入。

#### 11.8.8 清理任务当时列出的正式操作（本任务未执行，须按执行时状态另审）

正式DG只读确认 `http://127.0.0.1:3000/graphql` 的location为 `orchestrator`、状态 `LOADED`。重载会重新加载整个location；工作区另有其他任务的未提交改动，因此不能把本次512390验收扩大解释为其他改动的发布批准。执行前须确认这些改动已具备发布条件；不自行切分支、另建worktree或覆盖他人文件。

获准后的唯一变更是重载该location，工作目录为 `/Users/congming/github/goldenshare/lake_console/orchestrator`，正式instance为 `DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`。使用已安装版本的 `reloadRepositoryLocation(repositoryLocationName: "orchestrator")`；不使用 `reloadWorkspace`，不执行job/check/sensor评价，不改cursor、分区、历史事件或Lake文件。完整待执行命令如下，仅作待批准操作清单：

```bash
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home curl --fail-with-body -sS --max-time 30 \
  -H 'Content-Type: application/json' \
  --data-binary '{"query":"mutation { reloadRepositoryLocation(repositoryLocationName: \"orchestrator\") { __typename } }"}' \
  http://127.0.0.1:3000/graphql
```

执行后仅只读确认location重新加载成功及因子定义可见；若返回错误或加载失败，立即停止并报告，不重启服务、不重跑历史、不恢复补值、不改其他任务。重载影响和失败原因须按当前工作区重新核验，不能用回写历史数据解决。未获此独立阶段批准前，本次结论仅为“代码清理、隔离验收及正式只读核验完成”，不是“已正式发布”。

### 11.9 2026-10-22：只补指定代码和日期的缺行

#### 11.9.1 目标、当前状态及授权

对应[方案 §8.6](dagster-etf-daily-data-onboarding-plan-v1.md#86-2026-10-22只补指定代码和日期的缺行)。管理员已确认业务口径：最新 Basic 只用于指定ETF的指定缺行，保留所有原有行；并已确认六项检查合并执行、保留六项结果，以及26日补数后真实运行检查并追加新记录。最初方案修订阶段仅改两份文档；随后完成前置读取并进入部分开发，见§11.9.10—§11.9.12。管理员2026-10-23要求严格按LLD推进开发，当前实现与隔离证据见§11.9.14。正式文件、事件、任务执行和重载仍按独立阶段批准，原直接补写检查的方式不再执行。原P1—P6和§11.8的已完成测试不作为本节已实现或已验收的证明。

本节范围只含 `silver_etf_adj_factor`。正式路径仍为 `/Volumes/datasource/data_lake/silver/quote/etf_adj_factor/trade_date=YYYY-MM-DD/part-000.parquet`；候选及执行进度只在 `/Volumes/datasource/data_lake_staging/etf_daily/` 的本次独立执行目录内。Raw、Basic、ETF日线、分钟线、Gold、Prod、调度配置和旧事件写入数均为0。保留全部512390原行，不恢复其补值或登记，不改当前源接口合同或合同版本、字段顺序、资产schema、六项检查名及 blocking 级别。

#### 11.9.2 固定代码、上市日期和缺行日期

证据为2026-10-22 00:19上海时间的[有界审计](/private/tmp/etf_56_listing_coverage_20261022.json)，使用当时最新10月21日Basic。该Basic快照编号为 `02670eabbf3993a91e5d3706006808565acd0e5a8d195dd57b89983a8b07c25f`；Raw/Silver Basic 分别观察于21:09和21:18。这里只核验56只的字段，没有完整读取这份快照计算新指纹。准备正式 Plan 时重新确认最新 ready 引用并冻结；不能把本次审计水位说成未来执行时仍是最新。

56只Raw均从本表上市日开始；截至10月21日共869条应有记录，Raw无缺失，Silver已有168条（10月19、20、21日每天56条）。新增仅为本表上市日起、至10月16日止的SSE开市日，并须逐键确认现有Silver缺失；合计701条、26文件。不得用自然日补齐，也不得把10月19日起的完整文件纳入候选。

| 旧 Basic 情况 | 代码数 | 应有记录 | Raw缺失 | Silver待追加 |
| --- | ---: | ---: | ---: | ---: |
| 无代码 | 20 | 220 | 0 | 160 |
| 上市日期为空 | 7 | 194 | 0 | 173 |
| 状态仍为P | 29 | 455 | 0 | 368 |
| 合计 | 56 | 869 | 0 | 701 |

下表是本次代码范围；不是新增运行时配置。未来执行 Plan 从本次 review 认可的表和正式数据生成；不允许CLI自由接受其他代码或日期，也不另维护一份可随意扩大的名单。

| 旧 Basic 情况 | ETF代码 | 上市日期 | 待追加行数 |
| --- | --- | --- | ---: |
| 无代码 | `158040.SZ` | 2026-10-14 | 3 |
| 无代码 | `158041.SZ` | 2026-09-17 | 16 |
| 无代码 | `158043.SZ` | 2026-10-15 | 2 |
| 无代码 | `158046.SZ` | 2026-10-12 | 5 |
| 无代码 | `158047.SZ` | 2026-10-15 | 2 |
| 无代码 | `158049.SZ` | 2026-09-22 | 13 |
| 无代码 | `158050.SZ` | 2026-09-18 | 15 |
| 无代码 | `158052.SZ` | 2026-10-16 | 1 |
| 无代码 | `158053.SZ` | 2026-09-23 | 12 |
| 无代码 | `158055.SZ` | 2026-10-16 | 1 |
| 无代码 | `158056.SZ` | 2026-09-24 | 11 |
| 无代码 | `158057.SZ` | 2026-09-23 | 12 |
| 无代码 | `158058.SZ` | 2026-10-14 | 3 |
| 无代码 | `158059.SZ` | 2026-09-30 | 8 |
| 无代码 | `158061.SZ` | 2026-09-16 | 17 |
| 无代码 | `158063.SZ` | 2026-09-24 | 11 |
| 无代码 | `515470.SH` | 2026-09-24 | 11 |
| 无代码 | `515540.SH` | 2026-09-30 | 8 |
| 无代码 | `562200.SH` | 2026-09-30 | 8 |
| 无代码 | `562420.SH` | 2026-10-16 | 1 |
| 上市日期为空 | `158011.SZ` | 2026-09-04 | 25 |
| 上市日期为空 | `158013.SZ` | 2026-09-07 | 24 |
| 上市日期为空 | `158023.SZ` | 2026-09-07 | 24 |
| 上市日期为空 | `526060.SH` | 2026-09-04 | 25 |
| 上市日期为空 | `561530.SH` | 2026-09-03 | 26 |
| 上市日期为空 | `561690.SH` | 2026-09-07 | 24 |
| 上市日期为空 | `589430.SH` | 2026-09-04 | 25 |
| 状态仍为P | `158022.SZ` | 2026-09-18 | 15 |
| 状态仍为P | `158025.SZ` | 2026-09-28 | 10 |
| 状态仍为P | `158026.SZ` | 2026-09-23 | 12 |
| 状态仍为P | `158028.SZ` | 2026-09-11 | 20 |
| 状态仍为P | `158030.SZ` | 2026-10-09 | 6 |
| 状态仍为P | `158031.SZ` | 2026-09-22 | 13 |
| 状态仍为P | `158032.SZ` | 2026-09-14 | 19 |
| 状态仍为P | `158037.SZ` | 2026-10-15 | 2 |
| 状态仍为P | `158038.SZ` | 2026-09-16 | 17 |
| 状态仍为P | `158039.SZ` | 2026-09-29 | 9 |
| 状态仍为P | `158042.SZ` | 2026-09-24 | 11 |
| 状态仍为P | `159025.SZ` | 2026-09-14 | 19 |
| 状态仍为P | `512470.SH` | 2026-09-24 | 11 |
| 状态仍为P | `512740.SH` | 2026-09-14 | 19 |
| 状态仍为P | `515440.SH` | 2026-09-10 | 21 |
| 状态仍为P | `515940.SH` | 2026-09-17 | 16 |
| 状态仍为P | `516040.SH` | 2026-09-18 | 15 |
| 状态仍为P | `526090.SH` | 2026-10-16 | 1 |
| 状态仍为P | `561070.SH` | 2026-10-13 | 4 |
| 状态仍为P | `561610.SH` | 2026-09-16 | 17 |
| 状态仍为P | `561650.SH` | 2026-09-30 | 8 |
| 状态仍为P | `562110.SH` | 2026-09-16 | 17 |
| 状态仍为P | `562150.SH` | 2026-09-14 | 19 |
| 状态仍为P | `562170.SH` | 2026-09-14 | 19 |
| 状态仍为P | `562400.SH` | 2026-10-14 | 3 |
| 状态仍为P | `562450.SH` | 2026-09-28 | 10 |
| 状态仍为P | `589480.SH` | 2026-09-24 | 11 |
| 状态仍为P | `589490.SH` | 2026-09-30 | 8 |
| 状态仍为P | `589510.SH` | 2026-09-17 | 16 |

逐日期文件的追加数固定如下；正式 Plan 还须保存每条明确的代码、日期，不能仅凭总数通过。

| 交易日 | 待追加行数 |
| --- | ---: |
| 2026-09-03 | 1 |
| 2026-09-04 | 4 |
| 2026-09-07 | 7 |
| 2026-09-08 | 7 |
| 2026-09-09 | 7 |
| 2026-09-10 | 8 |
| 2026-09-11 | 9 |
| 2026-09-14 | 14 |
| 2026-09-15 | 14 |
| 2026-09-16 | 18 |
| 2026-09-17 | 21 |
| 2026-09-18 | 24 |
| 2026-09-21 | 24 |
| 2026-09-22 | 26 |
| 2026-09-23 | 29 |
| 2026-09-24 | 35 |
| 2026-09-28 | 37 |
| 2026-09-29 | 38 |
| 2026-09-30 | 43 |
| 2026-10-08 | 43 |
| 2026-10-09 | 44 |
| 2026-10-12 | 45 |
| 2026-10-13 | 46 |
| 2026-10-14 | 49 |
| 2026-10-15 | 52 |
| 2026-10-16 | 56 |
| 合计（26日） | 701 |

旧644为上述同56只在9月15日至10月16日的缺行；9月3、4、7、8、9、10、11、14日合计57条属于上市日起的必要补齐。这个扩展已在前次只读核验中说明，本次不增加代码、不重建全市场。如准备时真实差异不是固定701键，先列差异并回到 review；同一次已批准 Plan 的断点续跑不重新定义原目标。

#### 11.9.3 当前代码依据、复用和拟议改动位置

以下是本节实现位置和边界；表中“已有/拟议”保留开发前代码依据，实施后的代码与测试对账统一见§11.9.14。当前合并检查与维护阶段已接通，尚未正式执行。

| 位置（均相对 `orchestrator/src/orchestrator/`） | 当前事实及拟议处理 |
| --- | --- |
| `defs/io/etf_daily_silver_writer.py` | `etf_daily_classified_select` 分类整份Raw，普通 writer 遇不同目标拒绝覆盖。保留公开API和普通写入规则；只复用经核对的日期投影、schema/键/数值审计和规范化内容指纹，不增加通用覆盖参数 |
| `defs/bootstrap/etf_daily_bootstrap_apply.py`、`etf_daily_bootstrap_events.py` | `_write_silver_pair` 写日线和因子；原事件校验要求四资产、尾部窗口，并拒绝不同旧物化。不能直接调用这些整段入口；不改它们来绕过原门禁，只复用无业务范围扩张的纯序列化、内容指纹和原子进度保存工具 |
| 拟新增 `defs/bootstrap/etf_adj_factor_history_completion.py`、同目录 `etf_adj_factor_history_completion_cli.py` | 仅承载本节批准范围的只读Plan、候选生成/审计、正式提升、事件登记及读回；各阶段独立，不提供一键连续执行。另写入口的原因是现有两入口会扩大资产或全文件筛选，无法满足原有行不变 |
| `defs/asset_guards/etf_adj_factor_history.py` | 当前 `audit_factor_history` 直接读整份文件对原指纹。拟拆开“从原正式记录取依据”和“对给定原有行核验”，保留未改动旧文件路径；新增行审计与正式checks/readiness共用，不能复制一套宽松判断 |
| `defs/checks/etf_daily_checks.py`、`defs/asset_guards/etf_daily_lake_readiness.py` | 已有完成记录识别的部分实现；因子仍是六个独立检查入口，各自核验。按 §11.9.12 合并为一个执行定义，共用一次核验、保留六项结果；普通及未改动历史文件的通过/失败语义不变，readiness仍要求六项结果全部正确绑定。缺记录或未知格式拒绝，不回退旧分支 |
| `defs/run_contracts/etf_daily.py`、`defs/catalog/lake_assets.py` | 仅在本工程维护追加证据的严格类型及因子资产说明；既有源字段合同、数据集名、路径、schema、六项检查和正常写入政策保持。不迁移Prod或其他资产 |
| 测试位于 `lake_console/orchestrator/tests/`（不相对本表源码目录） | 新增指定追加的隔离测试，定向回归现有writer、历史检查、正式六项检查、readiness/sensor及bootstrap调用方；不使用正式instance/Lake作测试资源 |

已通过CodeGraph explore/impact及当前代码核对writer、checks/readiness、asset/sensor、bootstrap和测试；直接引用搜索未发现本次因子资产的Gold、Prod、API或前端计算消费者。开发前复核索引和直接调用方；若发现会受本次事件字段影响的其他消费者，先列影响修订本节，不能借机改其他数据集。不新增配置项、表、数据资产、job或sensor；当前正常writer仍不能自动维护历史。

#### 11.9.4 Plan必须冻结的依据和读写边界

1. 固定本节56代码及上市日期、26日、701组明确键；SSE日历在所需日期完整且开市标志有效。每键只允许一次新增；上市前、非开市日和10月19日起均不在范围。
2. 每日记录原正式目标URI、行数、规范化内容指纹、物化记录身份及绑定它的六项成功检查；读取原 Raw 及 Basic 的真实引用和内容依据。不是用本次重新算出的指纹冒充原验收。带自动补值证据的18日沿用§11.8身份与验收条件；其余旧文件按原正常合同核对。9月10、11、14日人工修正已同时存在于Raw/Silver，保留其实际内容及当时验收，不强套18日自动补值身份，也不新造名单或补值。
3. 26日原验收与实际文件均匹配才冻结可执行 Plan。此前18日108项的核验仅覆盖§11.8，不代表另8日已验收；缺少任一原依据即停止并列原因，不自动重跑检查制造原成功。准备时若出现未解释的后续失败或错绑，不回退早期成功继续。
4. 每日现有Raw文件的URI、行数、内容指纹及正式引用；新增行必须已经存在于该Raw，允许的唯一业务转换是源 `YYYYMMDD` 到 Silver `DATE`。因子、贴水率不做四舍五入、默认值或填补，允许的NULL原样保留。
5. 准备时最新且ready的Basic引用，只投影56代码的 `ts_code/exchange/list_status/list_date` 核对新增资格；`L`、非空上市日期、后缀与市场一致且上市日期不晚于对应交易日。保存该快照引用和56行内容依据，不把这个Basic绑定给全部旧行。生成候选前确认仍是所冻结的最新ready引用；引用改变则停止重新核对，不静默换版本。候选审核后执行提升只使用已冻结引用，仍核对其内容/验收有效，不追随之后的新快照自动改范围。
6. 固定原文件与新增行的独立计数、指纹，候选路径、完整候选预期指纹、每文件预期新增键。完整候选预期指纹在Plan阶段从“原行+明确新增源行”的SQL结果计算，不提前写候选，也不在冻结后补改Plan。Plan内容hash只对业务范围、schema、Raw/Basic/原Silver内容依据及预期输出计数/hash做规范化计算；事件自增编号、run_id、观察时间、mtime、执行目录不参与完成身份。完整Plan另保存这些追溯证据，并逐项核对它们真实存在且绑定正确；不能因其不参与业务hash就免检。原物化编号只用于追溯，不放入业务 `run_key`、`run_config`、上游批次号或完成身份。
7. Plan未完整核验前只能保存不可执行草稿；全26日通过后原子冻结，任何后续内容变更都使旧批准失效。临时审计JSON只作来源说明，运行时不依赖 `/private/tmp`，也不读已撤回644测算报告来决定范围。

全局Basic内容读取沿用根规则：有界56代码投影不等于已验证整份快照内容。管理员2026-10-23已明确批准本任务新维护进程重新完整核验限定两对Raw/Silver Basic；确切文件、字节、30秒初始化与内存复用方式见§11.9.17。初始化后不再完整读取，运行中缺失/错引用立即停止；下次明确维护启动允许重新核验该有限范围，不追旧进程。超出两对或另增快照不在批准内，不能拆批绕过；必要合同/内容证据不足时Plan不可冻结。

#### 11.9.5 候选如何生成和核对

本节Plan、候选、报告和进度均须实际位于已确认的staging范围；读取或创建前检查根目录、中间目录和目标是否为符号链接，发现即停止，不跟随链接把读写带到其他位置。复用现有路径核对和原子写入，不增加可选路径参数。

每日期一个单位，经 `DuckDBResource` 连接用SQL处理；Parquet显式 `hive_partitioning=false`。保留4列顺序和类型：`ts_code VARCHAR / trade_date DATE / adj_factor DOUBLE / discount_rate DOUBLE（可空）`。不把每条记录长期装入Python对象，不跨历史累积DataFrame。

生成步骤：

1. 重核该日期原物化、原目标与Raw/Basic依据和Plan相符。原目标内有批准键时，若是同一Plan续跑，按§11.9.7识别已完成文件；其他情形不把它自动删出701键。相同键异值立即停止，不更新原值。
2. 仅从本日Raw取Plan中本日明确键，逐键验证恰好一行、日期和数值合同正确、Basic资格正确；实际来源键必须与批准键双向相等。Raw少行或多行均不能通过，也不能扩大到最新Basic中其他上市ETF。
3. 原目标全部行 `UNION ALL` 新增行，生成staging完整候选。原行不再经过Basic筛选，不改类型/值，不去重掩盖重复；出现重复键直接拒绝。文件编码、物理行序可以变化，四列的业务值必须完全保留。
4. 先核对所有原键仍在且逐字段相同；从候选排除**恰好批准新增的键**后，规范化行数/内容指纹必须等于原已验收文件。新增部分对Raw投影做双向比较，NULL使用空值相等的比较规则；全文件无重复、日期一致、schema/因子/贴水率合同通过。普通候选writer的部分校验不能代替这里的完整校验。
5. 候选总行数必须为原行数加本日批准追加数；26日总差异必须恰为新增701、修改0、删除0。保留候选及核验报告供管理员review；不因候选通过就直接提升。

例如含已批准512390人工行的9月15日文件，应完整保留该行及其他旧行，只加入当日批准的14条Raw行；不能按新Basic删除512390，也不能把它重新注入一次。未经批准的新ETF即使在最新Basic里是L且Raw有值，也不得加入。

#### 11.9.6 补后正式检查、Basic和计数

新完成物化除真实全文件URI、行数和指纹外，拟增加严格结构的 `goldenshare/history_completion` 证据。它不是运营开关或新源合同，而是说明这份文件保留了哪些原依据、具体加了哪些源行；仅因子资产接受，未知字段、缺项或范围不符拒绝。

| 证据内容 | 必须保留的实际依据 |
| --- | --- |
| 本次范围 | 已审Plan内容hash及完整冻结内容，含56代码上市日、26日和701明确键、本日期的新增数量/独立内容hash；不是只有hash或临时文件地址 |
| 原有行 | 原物化身份、run_id、原六项成功检查的真实target、原行数/hash、原Raw与Basic引用；原run_id为空就保留为空，使用物化target/日期/检查名核对，不补造run；带512390批准的原证据保持不变 |
| 新增行 | 原始Raw引用与内容hash；新增使用的冻结Basic引用及56代码字段依据；本日期新增Raw投影的行数/hash |
| 完整新文件 | 新行数/hash、正式URI；实际新物化身份在登记后读回，再供新检查绑定，不预造编号，不绑定旧物化或其他日期 |

正式检查/readiness从新物化metadata内嵌的冻结Plan核验范围和内容hash，不依赖staging、临时报告或本机文档作为运行时事实源。单份完成证据大小上限256 KiB，10日批量最多2.5 MiB；超限先调整设计，不删掉原依据或改成只有一个无法核验的文件地址。staging仅保存候选、执行报告和进度，不代替正式文件及事件。

正式检查与readiness共用文件核验顺序：先检查新完整文件自身合同与新物化一致；再排除批准新增键验证全部原有行与原验收一致；再校验新增键与冻结Raw、对应Basic资格双向一致。正式检查据此生成本次结果，不要求尚未生成的新六项已成功；readiness在相同文件核验后，额外核对新六项最新状态均通过且绑定当前新物化。补后文件不再与原整份hash直接相等，但其全部原有行仍必须与原hash相等。缺少完成证据时不能用文件形状猜测，更不能把变了的文件当作§11.8未变文件放行。

原六项检查名和阻断级别不变：schema/key/domain仍检查完整文件；filter/source_parity/coverage分别核对原已验收部分及明确新增部分。旧行不重新要求在最新Basic为L；新增行也不能只借原验收放行。不声称已符合“整份Raw按最新Basic重筛”的结果。只有本次完整通过，才能为新物化记录真实六项结果。

管理员已确认六项合并执行：一次读取并核验，随后根据这次核验的实际结果分别产出六项 `AssetCheckResult`；不在六项循环内重新读取文件或重新调用完整核验。整体通过条件为六项全部真实通过；任一项失败则检查整体失败、该日期不ready并停止。各项仍保存自己的真实结果，不能把正常项涂成失败或失败项涂成通过；缺项、未判定或读取异常不能视为整体成功。正常因子更新、本节追加文件及§11.8未改动历史文件共用这个执行定义，保留各自已有通过/失败规则和单项选择能力；不改ETF日线、Raw或其他数据集的检查。实现和测试门禁见 §11.9.12。

计数必须区分用途：新 `dagster/row_count`、`goldenshare/written_row_count` 及全文件内容hash反映新文件；原 `selected/rejected/raw` 计数和旧Basic引用保存在原证据中，新增计数单独保存。新记录不得照抄旧 `written` 或声称“新written=旧selected”；普通writer仍用 `selected+rejected=raw、written=selected`。新物化的 `goldenshare/basic_reference` 保持指向原行的旧依据，新增Basic仅在完成证据内单独绑定，所有读取此metadata的相关检查/readiness需在同次开发中同步，不让某个调用方误以为新Basic筛选过全部旧行。

对18日自动补值文件，原批准数量、代码、内容和原六项验收仍按§11.8核对，但该核对接收的是“新文件中剔除批准新增键后的原有行”。保留原Raw/Basic证据核验，不重新运行补值；9月10、11、14日人工修正按§11.9.4第2项保留。§11.8中尚未追加的旧文件继续原路径；已完成追加的日期必须先进入本节路径，不能再次拿新整份文件跑旧整份指纹判断。

原验收只向前取一层，原物化不得已经是其他追加Plan的结果；重复执行同一Plan则识别自己的完成记录。当前方案不设计无限追溯、滚动迁移或后续任意追加；若遇到另一Plan已经处理的目标，停止另审。各次复查的新成功不替代原成功；复查时只排除当前检查run自身未完成记录，readiness不排除后续失败，沿用§11.8已核验的语义。

原验收绑定原物化，补后最新检查状态绑定当前新物化，两个target分开查询。冻结前未解释的失败仍阻断；文件已提升而新事件未齐时，旧物化因实际整份指纹改变而不能通过，是尚未完成的真实状态。新物化与六项检查齐备后，按新target判断当前状态，旧target在这段期间的失败作为历史记录保留并说明，不能拿它代替新检查，也不能忽略新target之后的失败。

#### 11.9.7 提升、事件与中断续跑

**阶段独立。** CLI分别提供只读Plan、生成候选、审计候选、提升文件、登记新物化/检查、最后只读核对，已按2026-10-23开发授权实现。现行正式调用、固定Plan路径和读写量见§11.9.17；管理员已授权原范围在内部验收和独立候选总审计通过后依次执行，每次只调用一个阶段，不修改日常CLI入口行为。

**提升前：** 候选已全部通过且经review、所需共用检查代码已验收；确认正式代码状态和对应日期无在途写入/检查任务。沿用现有Lake root preflight核对正式挂载、目标权限、staging位置、同文件系统和可用空间；可用空间须满足本方案既有2.5倍候选空间预算，不创建错误挂载点或改用其他目录。每文件前重新确认原目标hash和最新物化仍为冻结原依据，候选hash未漂移；同文件系统才允许 `os.replace()`。不自动暂停sensor、取消任务或重载location；如存在冲突先停止并说明。

**进度：** Plan、26个文件的候选审核结果、逐文件实际指纹、已提升数量及最后更新时间，均在staging执行目录原子保存；文件提升后立即读回核对并保存本日进度。每文件前后检查取消；中断保留已完成文件和所有证据，不删除、不回滚，不靠Kopia或正式文件副本恢复。

| 续跑时实际文件 | 处理 |
| --- | --- |
| 仍等于冻结的原文件 | 原依据及候选仍有效才可执行该文件提升 |
| 已等于本Plan核验过的完整候选 | 读回核对、补记本日完成；包括replace成功但进度未保存的情形，不重复追加或再替换 |
| 与两者都不同／出现同键异值 | 停止并列差异，不覆盖、不重新取当前内容作基准 |

**管理员已确认改为真实检查运行；本段原直接补登记检查的方式禁止执行。** 六项合并执行及保存方式见 §11.9.12，数据目标及保留要求不变。

**文件与事件分开：** 原事件全部保留。文件提升成功但未登记新物化、检查未齐或失败时，readiness必须阻断，不能沿用原成功。按§11.9.17既有授权，在每日期文件已读回一致后追加一个新因子物化，再触发现有因子任务的检查部分；一次合并核验后由真实运行产生六项结果，全部绑定该新物化。失败结果如实保留并停止，不能预设全绿。26日成功目标为26物化+156检查=182条文件/检查事件；另有26次真实运行及其日志，182不是全部event log数量。不触发Raw、Basic、ETF日线、分钟线或sensor。

**已确认：新物化先找回并保存，再准备检查运行。** 实现仍在已列出的维护bootstrap模块/CLI内，复用现有物化查询与登记接口、`atomic_write_json`和逐日进度。只读Plan不得调用登记接口。正式事件阶段每日期追加前，以及新物化步骤中断后的续查，都先用`fetch_materializations(AssetRecordsFilter(asset_key=本因子资产, asset_partitions=[本日期]), limit=1)`取最新1条，不搜索更早历史、不跨日期探查；文件已读回且仍为审核候选是前提。

| 最新1条物化的情况 | 处理 |
| --- | --- |
| 本Plan的等价完成记录 | 核对本Plan完整内容/hash、正式URI、完整行数/written/hash、旧Basic引用及原验收依据均一致，复用实际storage_id/target；进度已有target时还须与其一致。补保存本日target，不重复追加 |
| 恰为冻结原物化的storage_id、run_id及metadata | 原依据、文件和全部正式执行门槛仍成立，且事件阶段获批，才通过Dagster正常接口首次追加1条新物化 |
| 查无、读取失败、另一Plan/target、文件或依据不符 | 停止并保留进度，不回退旧成功、不覆盖记录、不直接重发 |

真正追加后，再以相同资产/日期、`limit=1`读回最新记录，按上表的本Plan条件完整核对实际target；不能把不返回storage_id的登记接口返回值当作target。新target原子保存成功后，才进入§11.9.12的检查UUID准备与启动。追加抛错、读回不明或target保存失败都停止，实际检查启动数为0；续查仍按上表找回，不因本地没保存target就再追加。正常每日期本子步骤最多2次查询、每次最多1条，26日最多52次；已有等价记录时仅1次查询。仅处理未完成日期，恢复沿用同一上限；该计数不包含检查原依据查询，全部仍计入事件/续查各30秒预算，不自动轮询或重试。

事件阶段按日期保存新物化及拟用于真实检查的run_id、实际状态和已产出的结果。新物化中断按上表的资产/日期/Plan找回；检查运行中断才按预存run_id查回，不能混用。每日期只有一个拟用检查编号，先原子保存再调用Dagster正常创建；续跑读取已有编号，不重新生成。幂等识别按本Plan、资产、日期、全文件hash、实际新target及检查名核对；检查已完成而进度未保存时，按该编号有界查回再复用，不启动第二次。已开始或运行状态不明时不另起运行；未解释的状态即停止。具体检查状态分支与首次调用条件见 §11.9.12。出现另一Plan/另一target、更新的冲突物化或错误绑定就停止。文件完成但事件阶段中断，文件不重写；真实检查的结果由该运行产生，不用直接补写接口拼齐缺项。已记录失败的检查不得自动重发转绿，须先审计原因、另审后续操作与数量。正常成功目标不包含额外重试批准。后续重载的具体影响须另审当前工作区；§11.8.8历史命令不是本阶段批准。

#### 11.9.8 数量、资源和查询预算

| 项目 | 硬上限与方式 | 失败处理 |
| --- | --- | --- |
| 候选/提升的数据文件 | 固定26日期；1日1单位，单文件最多5000行，候选合计最多130000行；26日Raw/原Silver/候选合计最多16 MiB，实际大小先统计；只读对应文件完整行以证明旧行未变是必要范围，不扩成全部历史 | 超出行数或字节先报告，不能自行提高；0 Tushare请求、0 Prod访问 |
| 最后验收的数据文件 | 26变更日加10月19—21日，共29日；去重Raw/Silver最多58个文件，总字节单独限16 MiB，先统计再读。26日核对完整新文件和701新增键；另3日只核对56代码共168条已有行与既有正式物化中的文件指纹，不做完整六项复查、不触发检查运行；不再读其他正式对照日期 | 58是不同文件上限，不是扫描次数；实际扫描/载入次数仍须测量。超字节、范围或指纹不符即停，不新增候选或写入 |
| DuckDB | 现有Resource；1 thread、256 MiB、无spill；SQL读取与投影、逐文件COPY，不逐行Python、不跨日DataFrame；候选与正式目标同文件系统 | 超内存、spill、跨文件系统拒绝；保留证据 |
| 元数据预检/Basic初始化 | 两阶段各30秒；预检仅26日原引用3批、Basic Raw/Silver各latest 1及3项检查和4路径stat。初始化最多两对/4个Basic文件，以现有审计完整核验后冻结内存，允许审计内部有限重复扫描；实际文件字节见§11.9.17 | 超时、第三对、引用/内容/56业务字段不符即停；不读取因子准备文件，不把正常latest更新视为未冻结Plan失效 |
| 准备/总审计/续查/最后验收 | 各30秒；准备、候选及其审计仍只处理26变更日。最后26日readiness按最多10日3批，另3个完整日仅按上行只读核对；初始化后不同Basic引用共享同一已核验内存，最后验收及必要续查显式传入，每连接seed，不重新完整读取Basic | 计时含证据关联与文件核验；需要Basic而内容缺失即停，仅查运行状态不强加Basic条件。超时停止，不另扫全库补查；明确启动下一维护进程才重新初始化，不在运行内隐式重读 |
| 候选/提升/事件 | 三阶段各30秒；每文件/日期前后检查取消、保存进度；候选随生成的逐文件审计计入候选预算，独立候选总审计另计30秒；事件阶段含26个新物化、26次真实检查运行及156项结果；正式检查阶段每日期完整核验一次，共26次 | 启动、核验、保存结果、运行日志及状态查回均计时；182仅为物化/检查事件数。超时保存进度并停止领取下一日期；安全取消与续跑先经隔离验证，不靠无限重试或自行放宽预算 |
| 日常checks/readiness | 最近最多10日；每资产1次批量最新物化查询；原依据最多1层，父物化集合1次、原检查/最新检查集合1次、原Raw集合1次，最多4次证据集合查询，不逐日查库；原检查最多60项，最新检查最多60项，父物化/Raw各最多10项 | 查询截断、超限、错绑、缺项即失败；不深扫历史事件；10日窗口预算30秒 |
| 新物化保存/找回 | 仅固定26日，逐日追加前最多1次最新物化查询，确实追加后再1次；每次limit=1，正常最多52次/52条。本Plan等价记录只查1次、追加0条；新target保存成功后才准备检查run_id | 该数仅是本子步骤，不冒充检查任务或最后验收总查询数。全部计入原事件/续查30秒；失败停止，不轮询、不广搜 |
| 最后验收的证据查询 | 26日最多3批、每批沿用本表checks/readiness最多4次证据集合查询，共最多12次，包含26个新物化和156项新检查的读回；额外3日分别按Raw/Silver资产查询，每资产1次、合计最多2次，按日期分别取各自最新1条，合计最多6条目标记录。使用现有只读存储连接按partition选最新storage_id，不以3日期混合历史的总limit=3代替。不读取额外3日检查历史，最后合计最多14次证据查询 | 查询设返回上限并检测截断、缺项、重复或错绑；复用同批证据做新事件对账，不再额外发起一轮事件审计；超限即停 |

开发日志回归门禁按本机Dagster 1.13.26及既有单步骤、六结果成功路径核对：每次27条运行日志，26次合计702条，序列化UTF-8总量不超过2 MiB。该2 MiB是根据本轮约1.51 MB样本留余量的开发回归及正式预检预算，不是PostgreSQL表和索引物理占用。26条新物化另算，不能把702当作全阶段所有记录；失败/取消时也不为凑正常数量而补写。只在隔离测试中按26个实际run_id测量这些日志，不新增正式全历史读取或日志收集服务；正式阶段仍只按原六项读回和30秒预算执行。SDK、任务或metadata变化导致超过该预算时停止重新核对，不自行加量。

26个变更日与最后验收另加3日均已明确，正式写入仅26份Silver；其他对照只在隔离测试，不增加日期。原行读取用于零改删对账，额外3日指纹必须对照既有物化，不用现场新算指纹自证；禁止未批准完整Basic读取。上表预算含中断续查与最后验收，开发实测见§11.9.14，正式六阶段实测及结案见§11.9.18；不再标为当前待测。此前56只审计0.38秒、§11.8的4.22秒及原传递实验1.31秒仅证明各自范围，不能代替本轮实测。预检统计去重字节、原行数和所需事件；逐日进度显示日期、完成/总量及更新时间，ETA不可靠不展示。

#### 11.9.9 测试、真实核验和最后口径对账

| 硬口径 | 必须覆盖的证据与正反例 |
| --- | --- |
| 固定56代码、701键、26文件 | Plan逐代码/日期比对§11.9.2；56以外代码即使最新Basic为L也不能加入；非开市、上市前、10月19日起均拒绝；数量相同但换一组键也失败 |
| 只新增，所有旧行不变 | 小样本独立字面expected证明保留512390的18日自动补值及9月10、11、14日Raw/Silver人工修正，不混用两类原依据；其他D/P/旧Basic缺日期的已验收行也保留；任何删除、原值变化、未批准新增、同键异值均失败；不调用原全文件重筛writer |
| 新行确有源 | 真实合同Raw字段/类型依据、独立字面预期；因子和贴水率精确保留，合法NULL通过；缺源行、重复、日期/数值非法、Basic资格不符、冻结后内容漂移均失败，不造值不修改Raw |
| 原验收有效 | 原6项成功且正确绑定才通过；缺项、错绑、后续失败、Raw/Basic/原行变化都阻断；只改mtime但内容相同可通过；新检查不能自证原验收 |
| 新旧检查一致 | 带完成记录先进入新路径；普通文件和未改动旧512390文件保持原行为；对真实6项检查的隔离执行和readiness给相同结果，窗口混合文件也一致；新metadata所有消费者同步 |
| 六项合并、一次核验 | 真实合并执行的隔离测试断言完整核验入口只调用一次、所需Basic依据不被六项重复读取；六个check key/名称/blocking集合精确不变。逐项故障仍失败，正常变化仍通过；单项选择有效，不保留六套旧定义并行注册。任一项失败时整体检查和本次运行失败、日期不ready且停止，不能将正常分项涂红或只因步骤返回就算成功 |
| 真实检查追加记录 | 旧结果存在时更新文件、追加新物化、只执行合并检查，六项新结果均属于实际新run_id并绑定新target，旧事件/检查均未修改；用9月3日同类旧记录复现，不靠伪造run_id或辅助资产完成测试。写文件资产必须可被测试证明未调用 |
| 可恢复且无额外写入 | replace前中断、replace后进度前中断；新物化追加成功但target未保存时按本资产/日期最新1条找回，追加0条；target保存失败时检查UUID准备和运行均为0。首次追加、等价复用、查无/另一Plan/更新target停止均核对查询次数及limit=1；检查事件后进度前中断另按run_id查回。部分检查失败、重复执行不重发；只读命令正式写入0，候选命令事件/正式写入0 |
| 有界且可审计 | 10日批量查询数量、29日/58文件/16 MiB及14次最后证据查询上限，额外3日无候选/检查运行/事件；其他对照只用隔离样本。明确初始化之后，检查后3批readiness及需要Basic的续查复用同一内容、完整Basic读取0，缺失/错快照/错内容均停止，日常默认行为不变；仅查运行状态不要求Basic。各阶段30秒、256MiB/无spill；初始化限本次明确批准的两对，额外全局读取仍拒绝，不使用历史批准扩大权限 |
| 保留正常规则 | 普通writer仍拒绝覆盖，缺真实应有因子仍阻断；删除的512390生成模块不恢复；asset/job/sensor/分区/源合同版本不变 |

新单元和隔离集成使用独立小样本及真实生产者合同，不用待测代码生成expected；故意坏输入单独标明。至少通过一次真实生产者格式的小链路验证及正式已有文件/原证据的有界只读核对，再讨论候选。测试范围包括writer/checks/history/readiness/sensor/bootstrap必要回归、定义和静态治理，不为此跑全历史或正式job。

最后正式验收只读29日、最多58个Raw/Silver文件，沿用§11.9.8的独立16 MiB、30秒及最多14次证据查询预算。26个变更日完整新hash与新物化一致，原行逐字段和原指纹不变，新增701键逐字段等于冻结Raw；156项新检查全部正确绑定且真实通过，readiness按最多10日3批核对这26日，显式传入同一已核验Basic内容。10月19、20、21日只核对56代码已有的168行及既有正式物化记录中的文件指纹；该3日不运行检查、不读其检查历史、不生成候选、不重写、不登记事件。701+168=869，核对56只从各自上市日至固定10月21日完整、无上市前多余。普通文件与未改动历史文件的其他对照只在隔离测试，不额外读取正式日期。其他未触及文件以执行目标清单及写入记录证明没有写入，不扩大读取全湖来证明未改。

实际状态逐项记录：原26日验收和此前Basic读取见§11.9.10—11，开发/隔离见§11.9.14，正式重载见§11.9.15；新授权与首次执行见§11.9.17，最小修正、恢复及最终结案见§11.9.18。正式Plan、候选、文件/事件和最后验收现均已有对应真实证据，原56/26/701任务已完成；历史等待状态不能当作当前阻断，不以文档状态代替物理与新事件核验。

---

#### 11.9.10 2026-10-22前置核验记录（获批完整读取前的历史阶段）

本节保留当时尚未开发、尚待Basic完整读取批准的事实；随后已获批并完成的核验见 §11.9.11，最新设计确认和实际未完成项见 §11.9.12。

已按最多10日一批，只读查询26日原Silver、原运行绑定的六项成功检查及现有Raw记录。26日156项全部通过，全部来自各自原Silver运行且绑定正确。另核对26份Raw及26份Silver的实际字段、日期、主键、数值合同、行数和内容hash：无失败，Silver共42,900行、Raw共56,349行，52份文件合计802,735字节，1线程/256MB/无spill，文件核验0.517秒。此结果只覆盖旧文件，不包含任何候选或补后验收。

9月10、11日两条Raw物化晚于对应Silver，原因为9月12日获批修正物理文件、9月15日补登记Raw事件；[原批准记录](../../../DG_DATA_EXCEPTIONS.md)已明确记录这两个步骤。实际Raw行数2149/2150及hash匹配补登记的正式记录，Silver1650行及hash匹配原验收。本次核验仍须在Basic获准读取后，按§11.9.4第2项完成这两日的原正常合同对账；不能把事件编号晚于Silver本身当作内容变化，也不将此情况推广成任意新Raw版本均可替代原依据。

旧Basic仅一个Raw/Silver物理快照，但26日保存了20个不同引用。准备阶段必须按Raw内容hash、Silver内容hash及两条正式路径去重读取；缓存该次真实内容核验结果，并逐个核对20个引用各自的日期、可用代码数量/hash。不得仅缓存第一份引用然后跳过其他引用的合同，也不得把按引用指纹缓存误当成按实际快照去重，造成20遍完整读取。

本次需要完整核验的快照为旧版 `1b68a978cf1fdae5f457da0c899387b8130314256ee10e0636279335f39b8b44` 与最新版 `02670eabbf3993a91e5d3706006808565acd0e5a8d195dd57b89983a8b07c25f`，各自Raw/Silver共4份，分别116,508、113,155、120,495、116,661字节，合计466,819字节。单独完整读取批准尚待答复；不在等待时完整读取，不借先前的一次批准重复读取。独立证据保存在[元数据核验](/private/tmp/etf_56_completion_preflight_20261022.json)和[实际文件核验](/private/tmp/etf_56_completion_files_preflight_20261022.json)，这些临时报告不是可执行Plan或运行时输入。

本次尚未修改代码、冻结Plan、生成候选、正式提升、登记事件、重载或提交新修改。后续先完成本节未决核验，再进入对应阶段，不能将读取或原检查成功写成补齐完成。

#### 11.9.11 2026-10-22获批读取后的开发约束

本节保留当时一次完整读取及原验收的历史事实。后续不得把该次内存仍在作为当前前提；2026-10-23新维护进程、当前latest及重新核验许可按§11.9.17执行，其余原行保留、证据绑定和只读连接规则继续适用。

管理员已单独批准上述4份Basic各完整读取一次。实际按4个文件各一次读入临时内存表，Raw/Silver内容hash均匹配正式引用，两版Raw到Silver投影双向相等；20个旧引用各自的日期、可用代码数量/hash均核验通过。26日旧文件按原Basic的源对账也通过：普通日期完全相等，18日只保留原先批准且验收过的512390额外行。4份Basic后续在该次执行进程内复用，不重新完整读取或导出明细。

开发沿用§11.9.3清单，新增行及其证据审计放在 `defs/asset_guards/etf_adj_factor_history_completion.py`，与既有历史模块明确分工：旧模块保留未改动旧文件的核验；新模块供候选、正式checks和readiness共用指定追加的完整核验，复用原合同函数，不恢复生成补值。这样不把377行的旧核验继续堆入完整Plan、存储读取、候选和追加审计；不是第二套数据生成规则。维护执行仍放在已列出的bootstrap模块及CLI中。

明确以下实现细节，防止开发时再次扩大或误拦：

1. §11.9.2整份代码/上市日期/新增键清单的规范化hash为 `b42c991cbe1711316c48ad0782e9cb21d4b3944967013aa01c5288481400f76b`。在现有run contract只保存这一个已确认范围的hash，Plan内保存完整清单并对照；不另建可扩大的代码配置，也不允许CLI逐项传入新代码、日期。
2. Basic按实际快照内容缓存原审计结果，再逐个校验引用的日期和资格数量；checks/readiness复用同一缓存方式。不得把20个引用当成20个独立文件重复完整读取。当前执行可复用本次已经完整核验、仍留在内存的结果；不能把临时JSON报告当作未经校验的运行时放行名单。
3. 新物化第一次登记时，其六项检查尚不存在。检查执行必须先核对原验收及完整文件事实，再产生本次检查结果，不能要求“本次检查已经成功”才允许执行自己。readiness则必须额外核对最新六项均绑定当前新物化且通过；未齐或失败都不ready，不回退旧成功。两者对文件事实的判断完全共用。
4. 只读Plan/候选阶段使用现有正式存储配置，数据库连接强制只读，仅做有界SELECT，不初始化Dagster instance、不建表、不升级。正式事件登记仍单独批准后才允许通过现有Dagster写入接口进行。本次不新增环境变量、数据库配置或通用存储服务。

审计证据见[四份Basic及原源对账](/private/tmp/etf_56_basic_once_20261022.json)。原只读SQL差异查询有两次语法修正，均无写入；修正后的26日源对账复用已读取Basic内存表耗时0.624秒，这只是该段重查耗时，不冒充四份读取、新生产实现或整阶段性能验收。新代码、候选与正式执行仍须分别验收。

#### 11.9.12 已确认的检查合并、真实运行与追加记录

**开发时确认范围与状态：** 管理员确认“合并执行、保留六项结果”并同意26日文件补齐后按日真实检查、追加新记录；2026-10-23进入开发，合并检查、内存传递及独立维护阶段接通，隔离验收见§11.9.14。4份Basic获批读取、20旧引用及26日原核验历史不变；当时尚无正式候选/提升/新事件，开发本身不构成正式操作批准。随后正式授权、执行与当前结案见§11.9.17—§11.9.18。

**开发前已核实的现状（下列独立六次计算为开发前代码，当前实现见§11.9.14）：**

- `defs/checks/etf_daily_checks.py` 的因子六项均为独立 `@dg.asset_check`，且均为blocking；它们不是六个job。对带本节完成记录的文件，每项会分别调用完整审计并创建Basic缓存，尚未共用一次计算。
- `defs/jobs/etf_daily.py` 的既有因子job选择文件writer与全部检查，不能整段运行它完成本任务；仅选择检查的API已核对，正确日期传递及实际不调用writer仍待隔离验证。旧历史测试借助无I/O辅助资产取得日期上下文，不能拿它证明本次真正的仅检查运行已通过；本次不增加这类辅助资产。
- 安装版本的 `report_runless_asset_event` 保存检查时使用空run_id；正式表按 `(asset_key, check_name, run_id, partition)` 判重。9月3日已有6条空run_id旧检查，隔离真实SDK复现了直接新增同名同日检查失败。限制不在Parquet更新，也不表示其他25日存在同类冲突。
- `asset_guards/etf_adj_factor_history_completion.py` 按旧检查编号、旧target和原运行核对原验收。直接覆盖旧检查会破坏这条依据；正式Parquet按已审核候选替换，新文件的Dagster物化记录与新检查结果追加，旧物化/旧检查修改0、删除0。不保留旧Parquet副本，不把“保留旧记录”写成“原Parquet不改”。

上轮旧29项历史回归、新14项隔离测试及静态检查通过，只覆盖原有/部分实现和重复登记失败的反例，不能证明下面的新合并执行、正确日期、恢复或性能已通过。

**已选方案及实现位置：**

| 项目 | 已确认的做法 | 实现及影响边界 |
| --- | --- | --- |
| 合并执行 | 因子一次核验产生六项结果，保留现有六个check key、名称、分区及blocking/ERROR | 在 `defs/checks/etf_daily_checks.py` 用Dagster原生 `multi_asset_check` 合并，内部执行定义名为 `silver_etf_adj_factor_checks`，不是新增check key或job；旧六套独立定义退出，不保留并行注册或别名重复注册 |
| 复用计算 | 读取/核验与结果构造分开，先得到一份 `EtfDailySilverFileAudit`，再按规则生成各项结果；不能在结果循环里调用完整核验 | 复用 `audit_etf_daily_silver_partition`、现有规则及 `build_check_metadata`；普通、§11.8历史与本节完成文件保持原判断语义。配置 `can_subset=True` 保留单项选择，按选择准备必要输入；结果函数不读库/文件 |
| 实际运行 | 26日各一次真实检查运行，每次只执行合并步骤；新结果使用Dagster实际run_id | 维护流程仍在已列出的 `defs/bootstrap/etf_adj_factor_history_completion.py` 及CLI，复用现有job的检查选择，不新增永久job/sensor，不以整段job重写文件 |
| 原消费者 | catalog、历史验收、readiness继续读取原六项结果，六项均通过且正确绑定才ready | 本次合并不迁移为单一check、不改六项规则或覆盖政策；直接引用旧独立执行定义的测试/选择调用方同步到新合并定义，不改其他数据集 |

**已确认：分项判断保持原规则，任一失败则整体失败。** 普通文件按下表准备选中项所需输入的并集；分别保存Silver、Raw和Basic读取/核验错误，不能因Raw或Basic不可用而跳过仍可进行的Silver判断。现有 `audit_etf_daily_silver_partition` 在完整模式下遇Raw缺失会提前返回，不能不作调整就把该返回分发给六项。历史批准文件及本次追加文件仍核对原有完整依据，不借下面的普通分项依赖削弱原历史审计。

| 原检查 | 普通文件需要的输入 | 无关输入出错时的处理 |
| --- | --- | --- |
| contract | Silver、本日物化metadata | 不因Raw文件缺失或Basic文件不可用而跳过Silver自身判断 |
| source_filter | Silver、该文件引用的Basic | Raw文件缺失不替代本项实际判断 |
| source_parity | Raw、Silver、该文件引用的Basic | 任一必需输入不可用，本项失败并说明来源 |
| key_integrity | Silver | 不依赖Raw/Basic读取；继续核对自身主键 |
| domain | Silver | 不依赖Raw/Basic读取；继续核对自身数值 |
| coverage | Raw、Silver、该文件引用的Basic | 任一必需输入不可用，本项失败并说明来源 |

结果构造函数只消费已取得的结果和各项错误，不查询文件/数据库；每条 `AssetCheckResult` 明确原asset key和check name，保留blocking/ERROR及实际失败规则、数量和样本。整体通过条件为六项结果齐全且全部 `passed=True`；任一失败则整体失败、日期不ready且不领取下一日期。各项可判定的真实结果先全部产出，由Dagster现有blocking/ERROR失败处理结束本次失败运行；不得在首个普通分项失败时自行提前抛异常而漏掉其余可判定结果。公共输入不可读取或其他异常导致缺项时，同样不得报整体成功。单项选择只证明选中项的结果，不能冒充完整六项新验收已完成。

验收增加两类独立预期：以字面六个布尔值逐项构造“仅该项失败”共六例，证明整体均失败、六项全通过才成功；以正常Silver/Basic但Raw缺失的真实合同小样本证明四项仍按原规则通过、源对账和覆盖失败，整体运行失败。还须对Basic不可用、Silver不可读、部分选择及正常输入作对照，保证不扩大读取、不错报其他分项。仅检查 `readiness=False` 不够，还须验证真实运行失败、六项各自结果与绑定正确。

已用CodeGraph explore/impact，并直接核对检查构造、因子job、catalog、历史核验、readiness和现有测试。上述合并影响正常因子检查和本次历史检查的执行组织；ETF日线/Raw共享代码的行为须回归保持，不新增跨工程依赖、存储表、配置或缓存服务。

**执行顺序（正式阶段另行批准）：**

1. 按既有阶段生成并审核候选；仅为固定26份正式文件各加入批准缺行，读回确认完整hash/计数与候选一致。所有原有行零改动、零删除。
2. 只为已读回一致的日期按§11.9.7先查询最新1条物化；本Plan等价记录直接复用，仅仍为冻结原物化时才首次追加，内嵌冻结Plan、原验收及新增依据。追加后限定读回实际新target，原子保存成功才准备检查运行编号；仅表示文件已更新，不表示已通过检查。
3. 从现有因子job只选择六项检查、资产选择为空，按该日执行一次合并检查；不能触发任何writer、Tushare、其他资产或自动任务。一次核验得到六项真实结果；每项都对应本日新target，运行和结果由Dagster保存，不直接INSERT/UPDATE正式库，不手工补写检查或伪造run_id。
4. 六项齐全、全部通过、绑定正确且文件仍一致后，该日才完成；六项任一失败则整体检查及本次运行失败、该日不ready并停止，缺项/未判定也不得通过。各项真实结果保留，不将正常项改为失败，不将失败项改为通过。正常成功目标是26个新物化、156项检查结果，另有26次运行及其日志，182不是全部event log总数。

**中断、取消和续跑：** 沿用 §11.9.7 每日记录实际文件hash、新物化和运行编号；编号先保存后创建的低成本处理已获确认，详细顺序和状态表见本节末尾。尚未启动的日期才可领取；已成功且Plan/hash/target一致时复用；已经开始、失联或只保存部分结果时，先按已保存编号有界查回，不启动第二次、不补造缺项。运行中的安全取消和终态确认必须先隔离验证；未确认终态不推进后一天。真实失败不自动重试转绿，不回滚已提升文件、不改旧事件。续跑保留各阶段30秒预算，不把无限重试当恢复办法。

**性能、读取与日志门禁：** 正式检查阶段每日期完整核验入口最多一次，26日合计26次，不是156次；这不包含既有候选生成/审计及最后验收，不能把全流程说成只读26次。六项内、26次运行之间、最后验收和需要Basic的续查均复用同一已核验内容，不因阶段切换重复全局读取。原小样本传递和本轮维护接入已分别验证，26日生命周期与成本的本轮隔离证据见§11.9.14；现有一次完整读取批准不重复使用，不能以重新读取或导出明细绕过。

先在隔离环境测固定一天，分别报告启动、Raw/Silver/Basic读取及次数、核验、结果保存、运行日志条数/字节、完整总耗时；对照证明仅一次完整核验，而非只减少函数外层调用。再评估固定26日正常执行、状态查回、中断继续和最后验收；一天的结果仅是样本，不冒充26日实测。事件阶段30秒包括运行及日志成本，不擅自放宽，不新增并发或调度设施；额外运行日志的数量/字节上限须在测量后落回本节并核对，未形成有界成本或超预算不得正式执行，不能把182当日志预算。

**测试和真实边界验收：** 开发前先按真实Raw/Silver/metadata合同构造独立小样本。至少验证：一次核验产生原六项结果；各类坏输入仍阻断而合法变化不过度拦截；单项选择有效；普通/旧历史/新完成文件及readiness一致；在已有空run_id旧检查的同类场景，更新文件、追加物化、真正仅检查运行能追加六项正确绑定的新结果且旧记录未变；writer未调用、无辅助资产；中断后查回、重复执行复用、失败不自动重试；越界代码/日期、查询超量、超时和未批准完整Basic读取均拒绝。只检查API签名、手工填入新run_id、辅助资产或直接注入结果的测试均不能替代真实运行验收。现行完整调用、DAGSTER_HOME、Plan/候选路径与读写边界见§11.9.17，重载结果见§11.9.15；管理员已授权原范围按各阶段内部验收及独立候选总审计后推进，不重复请求原范围批准。

**已有数量约束与本次决定：** [模板§10A](../templates/dagster-dataset-onboarding-template.html#human-readable)禁止“为了机器方便拆出大量细碎check”，并要求合并后说明失败规则、数量和样本；Git记录表明该条已在2026-06-26存在。[性能规范§3](dagster-data-pipeline-performance-governance.md#3-开发前性能设计清单)自2026-06-21已有日期×资产×检查数量的读取模型和事件写入预算要求。当前两份文件没有统一规定每资产最多N个check，也未在这两份中找到“因PG膨胀限制为某个数量”的原文；不能因此忽略明确的数量和成本要求。本次按管理员选择保留六项结果，只消除重复核验，不宣称减少PG记录或解决历史膨胀，不顺手合成单一check、清理日志或修改模板。

**已确认：Basic复用的具体做法（2026-10-23，代码与隔离验收已完成，正式执行结果见§11.9.18）。**

1. 本轮按§11.9.17在新维护进程先完整核验两对限定Raw/Silver Basic，再形成`PreparedCompletionBasic`；维护入口 `defs/bootstrap/etf_adj_factor_history_completion.py` 在该进程持有旧版和冻结新版两份已核验Silver内存行及其引用，串行执行26次真实检查，并向最后26日readiness的3个窗口、续查中确实需要文件和Basic资格核验的环节显式提供同一份内容。对应Raw/Silver内容hash与已核验记录仍保留作依据，初始化之后不再次完整读取Basic。不是用只有指纹/计数的临时JSON报告恢复完整内容。
2. 每次检查、每批最后验收保留独立DuckDB连接。检查通过仅内存的resource传入已核验行，最后验收及需要Basic的续查通过内部参数传递；均显式交给共用核验函数，并使用现有 `CompletionBasicCache.seed(reference, rows)` 放入各自连接的临时表。调用`get()`前必需的内容及引用必须已seed；缺失、错内容或引用不在已核验集合时停止，不能进入其完整Parquet读取分支。运行/批次结束关闭自己的连接，不跨运行借用一条可能被关闭的连接，不新增永久缓存服务或落盘文件。普通日常任务和日常readiness没有本次维护输入，继续原有读取规则；维护入口必须先检查输入，不能把维护缺失输入降成普通调用绕过停止条件。
3. 物理内容仍按Raw/Silver正式路径及两种内容hash区分，不能只用“最新Basic”或日期作为缓存身份；同一物理快照的不同日期引用，逐个核对日期、可用代码数量/hash，不能只验证第一份引用。每次seed须核对Silver内容hash；不同引用共享内容，不共享未经核验的日期资格结论。
4. 管理员2026-10-23已明确允许新维护进程重新核验本任务两对Basic；此前“只能寻找旧持有进程、重读另批”的前提被替代，实际文件和字节见§11.9.17。退出时保留已有checkpoint；下次明确维护启动可以重新预检、完整核验限定两对后续查，不寻找旧Basic进程，不导出或新建缓存服务。运行中内存丢失、错引用/错内容仍停止，不隐式回退完整读取；Plan冻结后的引用变化仍按原失效规则核对，不顺手换版本或扩大快照数。
5. 隔离验证需证明同一批次连续真实运行确实收到同一份已核验内容，但各有独立连接，Basic Parquet读取不会按六项或26日增长；每个引用仍被核对。计入每次内容指纹复核、临时表导入及内存成本，不能把内存操作当作零开销。Raw/Silver每日输入也应在单次核验内复用，实测文件打开、扫描/载入、SQL及缓存未命中的次数，不能只断言完整核验入口调用一次。内存丢失、错快照、错日期引用和缺少传入内容均应停止，不能触发隐式全局读取。小样本机制见§11.9.13；维护代码、其他失败情况及26日生命周期和性能的隔离验收已完成，见§11.9.14。本轮新进程实际初始化及正式调用另按§11.9.17记录，不能以隔离测试代替。
6. 实现覆盖维护入口、`asset_guards/etf_adj_factor_history_completion.py`的共用完成审计、合并检查入口，以及`etf_daily_lake_readiness.py:_batch_readiness`和`batch_etf_adj_factor_silver_lake_readiness`之间的内部传递。后两者增加显式可选的已核验内容输入：提供时在当前连接建立缓存并seed，默认不传时保持日常行为。维护入口在调用前必须拒绝缺少必需内容，再传入全部所需内容；最后验收不能直接沿用现有每批空缓存路径。仅按运行编号查询状态、不读取文件或判断Basic资格的步骤，不额外要求Basic仍在内存；发现需要文件核验时才进入上述检查。
7. 增加隔离测试：真实检查结束后，最后3个readiness窗口及需要Basic的续查仍接收同一份内容，Basic完整读取总数保持0；分别在检查、最后验收、必要续查中验证缺失、错快照和错内容会停止，不能被普通日常默认分支掩盖。另用正常日常调用证明既有读取/失败规则不变，仅查询运行状态不因Basic缺失而被误拦。这些新增测试已按§11.9.14完成；§11.9.13的小样本实验仅保留原范围，不能代替这些测试或正式环境验收。

**本步开发的内部接口与资源核对（2026-10-23，沿用已确认的内存复用方案）：** `PreparedCompletionBasic.from_cache(cache)`仅提取当前进程中已核验的内存内容及逐日期引用，不读文件；`require_prepared_basic(value)`拒绝缺失/错类型；`seed_cache(connection, lake_root, references)`复核必需引用和内容后返回禁止完整读取的`CompletionBasicCache`。维护入口、合并检查和最后验收使用同一个对象，不把它序列化为运行配置或事件metadata。

| 内部传递或resource | 来源、默认值与消费者 | 生效和失败规则 | 读写与隔离验收 |
| --- | --- | --- | --- |
| `prepared_basic` | 合并因子检查内嵌`ResourceDefinition.hardcoded_resource(None)`，维护运行用同名resource传入已核验对象；只供本次检查及维护函数，来自进程内存，无env、数据库或文件配置，无凭据 | 日常默认None；维护入口必须先拒绝缺失。为识别resource传递丢失，在该次真实运行现有tags中复用`goldenshare/history_completion`保存本Plan hash；合并检查见此运行身份必须require内容，并核对新物化内Plan hash一致，缺失时不得进入日常读取分支。此tag由维护代码填写，不是运营开关，不包含Basic明细 | 资源初始化不访问外部系统、不写文件或事件，不使正常Definitions加载失败；在执行时报告错误。真实隔离运行验证覆盖传递丢失、错Plan及普通日常对照 |
| 维护阶段的DuckDB resource | 仍用现有`duckdb`资源key及`DuckDBResource`接口，仅维护入口提供受控连接；临时目录由既有staging执行目录确定，固定1线程/256MiB/无spill，不新增可调CLI、env或持久配置 | 复用`connect_configured_duckdb(..., temp_policy='existing_no_spill')`，扩展自动安装/加载关闭；目录/挂载/预算不符立即停止，不修改共享resource默认值，不影响其他资产 | 每次连接独立关闭；只在本阶段已获批准的路径中读写。测试目录全部在`/private/tmp`，分别断言实际设置与路径，运行检查阶段不调用writer |

合并执行通过现有`multi_asset_check(resource_defs=..., can_subset=True)`承载，不新增永久job、资产或配置。每个`AssetCheckSpec`显式绑定现因子资产对象及同一分区定义。检查运行的tag仅保存本Plan运行身份，不参与业务Plan hash，不放物化编号或Basic内容；查回既有run时也必须核对该身份。CLI每次只调用一个阶段；需要Basic的调用只接受本轮已初始化维护进程显式传入上述对象，不从JSON报告或CLI路径恢复内容。下次明确启动重新初始化按§11.9.17办理，运行中不偷偷重读。

**本步测试执行边界：** 使用现有orchestrator `.venv`、临时测试目录和隔离Dagster实例，不安装依赖、不使用`PYTHONPATH`、不读正式Lake/instance/凭据或原Basic会话。ETF专项没有现成保护启动器时，在`/private/tmp`使用当前任务负责的临时测试启动器：禁网络和正式路径访问，将测试的默认DuckDB临时目录绑定到本次临时目录，并保持受控连接实际设置；测试完成后删除该可执行文件、保留摘要。已有受保护资产治理测试继续使用其现有启动器，不另写一套替代。替换仅覆盖测试资源边界，不替代所声称验收的文件、schema、SQL、真实运行或事件存储链路。 完整26日隔离样本的原Silver为42,900行、新增701行；Raw容量按既有核验56,349行构造，差额12,748行使用明确不在两份Basic中的人工代码，验证这些原始额外行不会进入候选。仍为相同26日期、56个新增代码和701键，不读取正式资源；3个完整日另保留各56条目标行。合成文件压缩大小和临时SQLite不冒充正式Parquet或PostgreSQL成本。

**Basic复用的缺点与取舍（已确认，隔离成本见§11.9.14，正式成本逐步记录）。**

| 代价 | 对本任务的实际影响 | 建议保留的边界 |
| --- | --- | --- |
| 内存随本轮维护进程存在 | 进程退出后，逐日进度只说明做到哪里，不能恢复Basic行；下一次明确维护启动按§11.9.17重新预检及加载，再按checkpoint续查 | 不追旧Basic进程，不因方便恢复而增加Basic持久文件、跨进程缓存或后台服务 |
| 仍有计算和内存导入 | 每次独立连接的 `seed()` 仍会复核内容hash、JSON转换、建临时表和复制行；各日期资格仍需核对 | 节省的是重复完整文件读取，不宣称零计算；这些开销计入实测 |
| 运行初始化及日志仍在 | 26次真实Dagster运行及记录写入不会消失，且不等于额外启动26个操作系统进程 | 不承诺六倍提速或已满足30秒，不自行加并发来抵消 |
| 内存占用高于文件字节数 | Python行、JSON及DuckDB临时表可能同时存在，不能用压缩Parquet大小当作实际内存 | 本次只有两份有限Silver Basic内容，仍需测峰值；不推广到大型快照 |
| 冻结资料不自动追随新版 | 同批可保持一致，但相关上市日/状态后续又修正时，不能自动混入后半批 | 沿用原Plan引用和失效规则；不加入无关ETF，不自动换版本 |
| 隔离样本不能代替正式运行 | §11.9.13实验与§11.9.14合成样本只证明各自边界；随后真实Basic初始化及26日运行已按§11.9.17—18完成 | 正式结果单独列证据；运行中丢缓存仍不能悄悄完整读取 |

管理员已同意针对本次有限批次使用内存复用，并于2026-10-23明确允许新维护进程重新核验限定Basic；运行内严格复用，退出保留checkpoint、下一次明确启动重新初始化，不新增持久设施。代码接入及隔离验收见§11.9.14；正式初始化与成本逐步按§11.9.17记录，不用隔离数据冒充。

**已确认：少见运行中断的最小处理（设计已确认，当前实现与隔离证据见§11.9.14）。**

管理员明确同意把“创建运行后、编号尚未保存前退出”按低频异常处理，不开发复杂恢复。目前没有历史事故统计，不给数值概率；以下只复用已有逐日进度、原子保存和Dagster现成参数，不新增表、服务、配置、扫描全历史、自动重试或专门接续既存运行的入口。

**实现位置与进度内容：** 在既有 `defs/bootstrap/etf_adj_factor_history_completion.py` 的正式检查执行部分及已列出的CLI中实现；复用 `bootstrap/etf_daily_bootstrap_plan.py:atomic_write_json`。只在原staging执行目录的逐日进度增加拟用运行编号及其本日身份，不新增独立状态文件体系。

| 每日期必须保存/核对的内容 | 用途 |
| --- | --- |
| 既有Plan内容hash、因子asset key、交易日 | 拒绝误用另一Plan、其他资产或日期的进度 |
| 预期完整文件hash、新物化target | 确认本次检查针对已审核且已读回的同一份新文件 |
| 该日唯一的拟用run_id及已有更新时间 | 在创建前即可精确查回；编号不是已创建的证明，实际状态以Dagster查询为准 |

编号只用于执行进度及对应真实运行，不进入业务Plan内容hash、业务完成身份或业务run key，不把物化编号放入正式run config。编号及身份写入失败即停止，不能调用Dagster；不得用一个新UUID覆盖原进度中的编号。

**固定调用顺序：**

1. 前提是§11.9.7的新物化真实target已核对并原子保存；若尚未保存，先按该节有界查回，不准备UUID。随后读取并核对本日已有检查进度。已有编号则沿用；没有编号才生成一次UUID，与本日身份一起原子保存。任一原子保存失败或内容不匹配时，实际运行创建数必须为0。
2. 使用现有因子job的仅检查子集，六项全选、资产选择为空。首次新执行中，本次刚保存且确认未使用的编号可以首次调用；续跑读取的旧编号必须先按下表查询，不能直接当作未运行。
3. 首次调用使用 `检查子任务.execute_in_process(instance=指定正式实例, partition_key=本交易日, run_id=已保存编号, ...)`，其余资源及日期选择沿用已经核验的本任务入口。`instance`不能省略而落入临时实例；不得执行整段包含writer的job，不改用队列、后台提交或新的恢复入口。
4. Dagster通过内部 `create_run_for_job(run_id=该编号)` 正常创建同编号的真实运行并执行；不用UUID直接补写检查结果，不假称已有运行。本机1.13.26当前签名和内部调用链已只读核对，真实仅检查运行已按§11.9.14隔离验收；不代表正式运行已执行。
5. 执行成功后，核对六项齐全、全部通过、属于该真实run_id、绑定本日新target，且文件hash仍与审核依据一致，再保存该日完成进度。函数抛错、检查失败或证据不全就保留已保存编号并停止，不生成替代编号、不继续下一日期。可判定的六项结果按前述规则保存，不能吞异常伪造成功。

**检查运行中断后只按已保存编号查回：** 使用 `get_run_by_id(已保存编号)`；记录存在时先核对本日身份、任务与日期。成功检查的事件读回仍限定本资产、日期、run_id及六项，不扫描全运行历史。新物化写入中断不适用此编号表，按§11.9.7先找回并保存target。以下状态表同时适用于检查异常返回后与进程重启后的查回。

| 精确查回的结果 | 本任务处理 |
| --- | --- |
| `SUCCESS`且六项、target、hash及本日身份全部一致 | 复用结果，只补记完成进度；不创建运行、不改文件或旧事件 |
| `SUCCESS`但六项缺失、绑定错误、hash或身份不一致 | 停止，不能只看运行成功就完成 |
| `NOT_STARTED`，运行已创建但尚未开始 | 停下人工确认，不接入 `execute_run` 续执行 |
| `QUEUED`、`STARTING`、`STARTED`、`CANCELING` | 停止，不启动第二次；不自动取消或改状态 |
| `FAILURE`、`CANCELED`、部分结果或未知状态 | 停止，不自动重试、不手工补齐结果或改成成功 |
| 续跑旧编号查无；已确认原维护进程退出且同日无在途运行 | 允许用原编号首次创建，仍须满足原正式执行及文件/Plan门槛；不换编号 |
| 续跑旧编号查无；原进程仍在或不能确认已退出 | 停止人工确认，不能因查无就在旧进程可能随后创建时再次启动 |
| 旧进度没有预先保存编号，无法确认此前是否创建 | 停止人工核对固定日期，不自动生成编号、不扩展查询全部历史 |

`execute_in_process`总会尝试创建运行，不能把一个已存在的编号传回去当作“接着跑”。若出现 `DagsterRunAlreadyExists`，只按同编号查回并套用上表，不换新号、不覆盖运行、不删除重建。对原进程是否退出或旧进度归属无法确认时，保守停止即可；不为此增加进程监控、租约或自动恢复系统。正常查回、取消确认及结果核对仍计入既有30秒阶段/续查预算。

**最小隔离测试：** 先覆盖§11.9.7的新物化追加成功但target未保存、target保存失败及等价复用，证明不重发物化、不提前准备检查UUID。检查部分再验证启动前保存失败不调用Dagster；首次保存后未调用即退出时沿用编号；运行已创建但进度未再更新时能按编号查回；成功但完成进度未写时复用且创建次数不增；失败/未开始/仍运行时停止；查无但旧进程仍在或不明时不创建；重复编号异常不换新号。结合前述真实检查小链路核对六项与target/hash，不能只mock最终状态宣称真实运行通过。不为罕见情况增加自动接续或无限重试测试体系。

本节Basic内存复用及其代价、低成本中断处理、文件/记录修正、分项规则和整体失败规则，以及最后验收传递、新物化找回和29日只读边界均已由管理员确认，不再列为待拍板方案。开发及全阶段隔离验收见§11.9.14；§11.9.13仍只记录当时临时机制实验，不扩大其结论。正式重载与读回见§11.9.15，新的Basic初始化与原任务逐阶段正式结果见§11.9.17。

#### 11.9.13 2026-10-23获准的隔离验证：Basic跨运行内存传递

**目标与范围：** 当时仅验证同一维护进程的现成Python对象能否传入连续两次真实Dagster检查，以及缺失内容时能否在读取前拒绝；这不是正式实现接通或整个补数链路验收。该次实验授权不包含Basic方案整体确认、正式资源读取或写入；管理员随后已整体确认Basic方案，现行设计见§11.9.12，不能据后续确认扩大本实验结论或正式执行权限。

**合同与独立样本：** 依据 `assets/etf_basic.py` 的真实Silver生产者及 `run_contracts/etf_basic.py`，14字段保持不变，`setup_date/list_date`为Python `date`，`mgt_fee`为对应 `DECIMAL(12,6)` 的 `Decimal`，不是Raw字符串/浮点样本。两份内容各2行，两个日期固定为2026-09-03、09-04；状态和上市日均为刻意构造的实验值，不代表真实证券资料。以字面代码集合及日期资格构造独立预期，不调用被测分类函数生成expected；内容hash构造仅用于合法输入引用，不据此声称hash算法本身已独立验收。规范路径使用临时根拼出但不创建文件，Raw/Silver真实文件成对核验不在本步范围。

**最小执行方式：** 临时脚本位于 `/private/tmp`，从orchestrator现有 `.venv` 执行，不接入active Definitions。使用 `ResourceDefinition.hardcoded_resource` 传入同一内存对象；实验asset只代表被检查的目标，其writer若被调用立即失败，不增加无关辅助资产提供日期上下文。临时检查任务只选择检查、资产选择为空，使用显式临时实例和两个固定日期；不得调用正式六项检查或正式writer。本步临时检查验证Basic传递，不宣称六项正式业务规则通过。

**正反例与观测：**

1. 两次正常运行必须成功、run_id不同、日期正确，收到的内存对象与传入对象为同一对象；每次连接独立且运行后关闭，不能跨连接共用TEMP表。
2. 各连接分别创建现有 `CompletionBasicCache`，先seed所需样本再get；独立核对完整14字段内容/类型及两个日期引用的字面资格预期。get返回完整临时表，不把它误当成已过滤的资格清单。
3. 第三次真实运行传入缺失内容，由实验适配入口在创建缓存/get之前明确拒绝，运行必须失败，get和完整读取尝试均为0；不能用缺失时重新读文件兜底。
4. 同时用完整读取函数哨兵及本实验连接SQL记录核对：前两次和缺失负例不得调用Basic完整文件核验、不得出现Parquet/CSV等文件读取SQL。另用不seed的缓存直接get作为负向对照，必须触发完整读取尝试并在任何文件读取前被哨兵阻止；这证明现有缺缓存分支仍有隐式读取风险，也证明观测器能检测它。
5. 缺失拒绝属于临时实验适配器，不是对现有正式入口的修改；完整读取函数被替换为读取前哨兵，这个替换不冒充真实Basic文件集成。结果分别报告传递、seed/get、拒绝与基线对照，不以单个“通过”覆盖边界。

**隔离、预算和失败处理：** 所有Dagster实例、SQLite事件、日志和DuckDB临时目录均在 `/private/tmp`；显式禁用遥测，不读正式DAGSTER_HOME，不连接正式数据库，不读原Basic会话或正式Lake。0次Parquet生成/读取、0次Tushare、0次网络请求；仅2份×2行Basic、2日期、3次临时真实检查运行及1次缓存基线对照。复用现有受控连接helper，临时目录策略为 `existing_no_spill`、1线程/256MiB、扩展自动安装/加载关闭。完整实验及关闭/清理/写报告预算30秒，超时或断言失败即停止，不自动放大实验或安装依赖。

**产物与清理：** 只保存摘要、各例状态、计数及耗时，不导出Basic行。验证代码是当前任务负责的临时实验，结果记录后删除可执行脚本，不接正式入口；临时日志/摘要可保留供review。实验成功也只能支持方案可行性，正式资源注入、缺失守卫、原六项规则、26日成本及正式执行仍分别未验收。

**2026-10-23实测结果（本机Dagster 1.13.26）：**

| 情况 | 真实运行编号 | 结果与证据 | 本次运行耗时 |
| --- | --- | --- | --- |
| 2026-09-03正常传入 | `1e35c9fa-d461-4fcc-9531-36e13ed40050` | 成功，1项实验检查通过；收到原对象，独立连接已关闭；2份内容和本日引用核对通过 | 312.721毫秒 |
| 2026-09-04正常传入 | `8aae88e1-8e9b-40a1-9ddf-550ad54e133f` | 成功，1项实验检查通过；仍是同一对象，使用另一个连接并已关闭；另一天的引用分别核对通过 | 21.536毫秒 |
| 2026-09-04传入内容缺失 | `4a8055bf-414b-4613-b914-7c101192af88` | 按预期失败，原因`prepared_basic_missing_stop_before_cache_or_read`；连接创建0、get调用0、完整读取尝试0、成功检查结果0 | 11.165毫秒 |

前两次共4次`get`，完整14字段及DATE/DECIMAL类型、独立字面资格预期均通过；共12条被监测SQL，均为内存临时表创建和查询，无文件扫描SQL。两次检查各用1个独立连接，共2个；另1个连接仅用于未seed基线对照，合计3个且全部关闭。该对照确实触发1次`audit_etf_basic_silver_snapshot`调用，随即被读取前哨兵中止，没有实际读取Basic。正常传递及缺失负例均未进入这个完整读取函数。`get`计数来自脚本固定调用点及缺失前后计数对照，不是正式入口的全局监测实现。

整个实验从导入前开始，含连接/实例关闭及摘要首次写入，进程末尾计时为1,310.695毫秒，未超30秒；摘要中的`elapsed_before_report_write_ms=1310.513`专指写摘要前时间，两者不混用。实验资源未写Parquet；正式路径文件打开、Parquet打开、socket连接/地址解析尝试及writer调用的计数均为0。此处的“0读取”仅指Basic/正式资源，Python代码读取和临时运行资源不在此含义内。

结果摘要为 `/private/tmp/etf-basic-memory-20261023-rvrqk2h4/result.json`，脚本SHA-256为`daea83331929b00dca5f16944bf1122e9a30d2f7f094b254cf1c66eb7352e1b4`。临时实例是内存实例，未持久保存逐条事件；标准输出日志为空，不作为验收证据。三次真实运行的状态、检查结果和失败原因均在脚本中从运行返回值断言，摘要仅保存对应结果。脚本经两份独立只读复核后执行，核对结果后删除脚本及空日志，保留摘要，不新增可执行入口。

**结论边界：** 同进程传递原对象、现有seed/get使用内存、实验适配器缺失即停三点已验证。当前正式`CompletionBasicCache.get()`在未seed时仍会读取Basic，本步没有改变这个行为；后续正式接入必须先检查传入内容，不能照搬“直接get”作为缺失处理。临时检查的日期定义使用本机API，SDK提示其为preview；不据此批准迁移正式分区或检查定义，正式接入仍须核对现行正式任务的用法。本步未证明实际Basic已跨26次运行复用、正式六项判断及失败语义、峰值内存、正式文件绑定或26日性能；未接触正式Basic、原会话、Lake、数据库或补数任务。

#### 11.9.14 2026-10-23本步开发与隔离验收

**开发结束时状态：本步开发及所列隔离验收完成，当时正式补数未执行；后续正式结案见§11.9.18。** 管理员本轮授权按LLD开发，接通合并检查、内存复用、六个独立维护阶段及低成本中断处理；不新增job、sensor、源合同、env、缓存服务、通用覆盖开关或跨工程依赖。开发在`dev-interface`，未建分支/worktree；本步代码与文档按指令提交，不暂存或覆盖其他任务修改。

**实现与硬口径对账：** 下表源文件相对`lake_console/orchestrator/src/orchestrator/`，测试相对`lake_console/orchestrator/tests/`。既有部分实现不是本轮新增的全部；本表说明最终工作区代码如何承接本节口径，不把原依据核验重复算作本轮正式读取。

| 约束 | 当前实现 | 隔离证据 |
| --- | --- | --- |
| 固定56代码、26日和701新增键；原42,900行不改不删 | `run_contracts/etf_daily.py`固定已批准范围hash及Plan；`bootstrap/etf_adj_factor_history_completion.py`各完整阶段核对42,900→43,601，正式目标只按Plan日期生成 | `test_etf_adj_factor_history_completion.py`范围替换、原值变化/删除/多余、原依据/Raw/Basic变化等反例；execution完整容量样本 |
| 新行有源，512390旧批准记录保留 | `asset_guards/etf_adj_factor_history_completion.py`把完整文件排除批准新增键后核对原指纹；新增键与Raw投影双向相等，复用旧历史身份与原检查，不生成补值 | 原2行含512390加14条字面新行、非法源/重复/缺项、合法NULL及只改mtime的既有完成回归；不以全市场最新Basic重筛原行 |
| 六项只算一次，保留各自判断；任一失败整体失败 | `checks/etf_daily_checks.py:silver_etf_adj_factor_checks`为一个`multi_asset_check`，保留原六个spec、blocking/ERROR和单项选择；纯结果函数不读文件/库 | `test_etf_adj_factor_merged_checks.py`真实仅检查运行、一次入口、六个独立失败预期、Raw坏时其余四项仍按规则判断、Basic缺失/Silver坏/单项选择；writer调用0 |
| Basic不因六项、跨日或最后验收重复完整读取 | `PreparedCompletionBasic.from_cache/seed_cache`复制并冻结已核验内容和引用；严格缓存拒绝未seed引用；维护tag缺失内容时在连接/完整读取前停止 | `test_etf_adj_factor_completion_basic_reuse.py`不可变、错内容/引用/日期、两个真实运行、三窗口及需要Basic的续查、日常默认对照；完整容量样本各阶段及续查Basic完整重读0 |
| 文件→追加物化→真实检查，不改旧事件 | bootstrap只提升已审候选；物化按最新1条首次追加/等价复用/冲突停止；真实target先保存，然后UUID先保存再创建既有job的空资产集、精确六检查子集 | `test_etf_adj_factor_completion_execution.py`旧空run_id六项仍在、真实新run与新target绑定、保存失败不启动、重复执行不新增、非成功/错Plan/后来失败拒绝 |
| 少见中断不做复杂恢复 | 原子文件提升和逐日进度；文件已替换而进度未保存时重新证明同候选后只补进度；查已存UUID不换号、不接续既存运行、不自动重试 | 完整26日提升用例第一次replace后进度保存故意失败，续跑首日replace次数不增；真实检查期间取消后本日`SUCCESS`和结果保留，下一日物化不存在。该取消是完成当前单位后停止，未冒称把Dagster运行强制变成`CANCELED` |
| 实际读写位置和预算不能绕过 | CLI只暴露独立阶段、Plan/hash及阶段确认；只接受受控DuckDB resource；staging根/祖先/叶链接在读写前拒绝；外层30秒和用户取消沿现有回调传递，Plan亦逐文件检查 | 普通默认resource拒绝、路径链接、取消前不读Plan/数据、超时/范围/查询上限、候选与进度篡改等反例；1线程/256MiB/0B spill配置实际核对 |
| 最后只核对29日，不追加检查/事件 | `audit_completion_final`给26日3窗口显式传同一内存Basic；19—21日只比56键和既有物化指纹；复用有界证据结果 | 容量样本最终58个不同Raw/Silver文件、恰58次载入、8次证据查询（上限14）、701+168=869；无额外日期或写入 |

开发与独立复核中已修正：候选总审计/提升传给共用函数的SQL必须是完整`SELECT`；成功运行的续查还要拒绝同target后来失败/未完成的最新六项；CLI和阶段共用外层30秒；Plan取消、staging链接前置、候选进度复用已有日期校验。完成专用的新增行数字段只在确有本次完成记录及新增行时输出，不给正常ETF日线/普通因子日志额外写0。未通过的夹具曾因直接改日期却未重算引用指纹被真实合同拒绝，修正的是夹具构造，未放宽合同或预期。 UUID补充用例实际验证：查无且已确认旧进程退出时沿用预存编号首次创建；通过只让一次编号查询返回查无来模拟创建前的少见时隙，随后由SDK真实抛出重复编号异常，代码只查回同一成功运行、不换号；空临时instance中最新物化查无时事件/运行/编号写入均0。这是有界异常模拟，不声称执行了真实并发或进程强杀试验。

**必要回归及隔离方式：** ETF新增/直接消费者及既有必要回归去重后307项通过，资产治理12项、检查治理6项、静态门禁113项通过，合计438项，不重复累计多次执行，也不把治理子断言再计为独立测试。合并检查、Basic、执行专项和旧完成/检查消费者最终组合104项通过；随后执行专项37项补足单日分项、整批续查及UUID罕见分支再次通过。Ruff、格式、文档完整性和本节文档—代码审计通过；文档检查不是语义验收替代。

ETF专项启动器由操作系统禁止正式路径和网络；默认测试DuckDB只在资源边界重定向到临时受控连接，实际文件、SQL、SDK、事件存储及结果绑定均真实执行。已有治理测试沿原保护启动器运行，无安装/下载、无`PYTHONPATH`。已用CodeGraph explore/impact覆盖writer、checks、job、catalog、历史核验/readiness、bootstrap和测试，当前未发现Gold、Prod、API或前端消费者；结束时同步索引，不修改架构边界。未读取正式Basic、原内存会话、正式Lake/instance或凭据，未发Tushare请求。

**完整容量样本与性能：** 同26日Raw独立断言56,349行，旧Silver42,900行、新增701行、完成43,601行；Raw中12,748条人工代码不在两份Basic，全部未进入Silver。19—21日各保留56个目标键。样本Basic字段与DATE/DECIMAL类型依真实生产者合同构造，业务expected使用字面值，不用待测分类器生成。各阶段时间为`run_stage`完整调用，包含连接、内容核对、事件/真实检查保存与正常报告写入，均低于30秒；阶段间的量测统计不冒称正式动作。

| 阶段 | 秒 | 代理采集SQL条数 | SQL中的Parquet引用次数 | 文件载入临时表次数 | 连接数 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 只读Plan准备 | 0.950 | 1120 | 364 | 52 | 1 |
| 生成并逐文件审核候选 | 1.576 | 2004 | 156 | 104 | 1 |
| 独立候选总审计 | 1.103 | 1018 | 52 | 52 | 1 |
| 文件提升及读回 | 1.846 | 2188 | 260 | 104 | 1 |
| 新物化及26次真实检查 | 4.283 | 2240 | 260 | 104 | 27 |
| 26日成功结果续查复用 | 1.363 | 1174 | 208 | 52 | 1 |
| 最后29日只读验收 | 1.079 | 1080 | 58 | 58 | 4 |

SQL代理统计不包含受控连接helper内部两条设置核对；这些设置核对的耗时已计入整阶段。Parquet引用包括`DESCRIBE`等引用表达式，不能称作操作系统文件打开或全部行扫描次数。候选/提升有3组共78个不同输入/候选文件，仍只修改26个日期；这不与最后58文件上限混算。检查事件阶段52次完整审计为26次维护前校核加26次真实检查，正式六项内每日期仅一次；另有运行后文件指纹核对，不能把全阶段声称只读52次。最后验收恰58次实际载入，每份一次（29 Raw+29 Silver），总输入393,502字节；8次证据查询涵盖26日及额外3日，不计隔离测量时单独按run_id读取日志的统计操作。

固定首日2026-09-03的真实SDK调用103.404毫秒；从运行开始事件到步骤开始事件5.562毫秒（不代表调用前初始化的全部耗时）；内存Basic核对及seed 36.804毫秒；完整文件/证据核验22.121毫秒，其中Raw/Silver载入分别0.366/0.553毫秒。六项结果实际存储5.474毫秒，本run全部27条日志存储11.815毫秒；子项存在包含关系，不能相加代替整次103.404毫秒。单日完整核验1次、Raw/Silver各载入1次、Basic Parquet读取0。

26次真实运行产生702条日志，序列化1,506,927字节，通过702条/2 MiB开发回归门禁；26条新物化另计。整批成功后续查1.363秒，保持同一26个run_id、target及完成记录，新增物化/运行/日志均0；本地进度更新时间可更新。原Basic内存始终复用，完整重读0。DuckDB实际1线程/256MiB/0B spill、临时目录结束时为空；这不声称观测到操作系统级spill峰值。测试进程峰值745,848,832字节（约711.3 MiB），包括SDK、夹具和同进程其他用例，不能当成DuckDB独占或生产整体≤256MiB的证明。

**证据及正式边界：** [汇总](/private/tmp/etf_completion_development_acceptance_20261023.json)保存去重测试来源、当前源文件指纹、测量及最终样本报告路径；本节采用的[完整测量](/private/tmp/etf-completion-tests-20261023-93zwaylp/allowed/pytest/test_complete_26_file_pipeline0/full-stage-measurement.json)和[执行专项结果](/private/tmp/etf-completion-tests-20261023-lczp99au/allowed/result.json)保留。测试启动器完成后删除，仅保留摘要/日志。合成文件压缩率、临时SQLite、人工Basic规模和路径不等于正式PostgreSQL及原快照成本；未把隔离实测扩大为正式执行已通过。

**开发结束时未执行项及后续变化：** 当时正式Basic输入与调用、Plan路径、范围构造及资源调用尚未填实，因此不能回答“每一步均已可执行”；本轮开发未探查原会话，也不能假定其对象可用。该缺口记录见§11.9.16。随后§11.9.15完成代码加载，管理员再明确授权新维护进程重新核验限定Basic、核对后直接完成原任务；现行输入、调用与路径已写入§11.9.17，不再寻找旧进程或重复请求本次范围批准。正式Plan、候选、提升、新事件/检查和最后验收仍逐步记录真实结果；其他任务修改保持不动。

#### 11.9.15 2026-10-23正式代码加载

**目标与授权：** 管理员已明确批准加载当前工作区。仅对现有`orchestrator`代码location调用一次加载，不执行Plan、候选、提升、检查或最后数据验收。加载不依赖Basic内存，不能把加载成功当作正式维护入口已验证。

**当前代码与影响：** 当前分支`dev-interface`，本需求提交`38c7dca47cd64cdf6c8c6162f03a1e201141c6f9`。现有托管code-server从当前工作区加载`orchestrator.definitions`；加载也使9份未提交orchestrator源码变化生效：`catalog/lake_assets.py`仅格式/注释，7份moneyflow sensor文件仅说明文字，`sensors/moneyflow_update_selection.py`在Raw窗口全ready时不再因当天尚未复核而重复提交下载。后者可能改变已运行sensor下一次判断，已向管理员说明。没有启停sensor的代码，不修改已有启停状态；不把它描述成完全无运行行为变化。

| 本次固定输入 | 实值与核对依据 |
| --- | --- |
| 正式服务 | `http://127.0.0.1:3000/graphql`；现有服务只读查询已成功 |
| location / repository | `orchestrator` / `__repository__` |
| 正式instance位置 | `DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`，沿用现有webserver，不另起instance |
| 定义来源 | 模块`orchestrator.definitions`，工作目录`/Users/congming/github/goldenshare/lake_console/orchestrator/src`；当前workspace及进程参数已核对 |
| SDK及实际入口 | 本机Dagster 1.13.26；`dagster_graphql/schema/roots/mutation.py`的`GrapheneReloadRepositoryLocationMutation.mutate`核对location和权限后调用现有`reload_code_location`；不通过新写的服务入口加载 |
| 加载前定义 | location为`LOADED`，`updatedTimestamp=1792501122.9016478`；`silver_etf_adj_factor_update_job`为`silver_etf_adj_factor`加原6个独立检查步骤 |
| 证据路径 | `/private/tmp/etf_completion_formal_reload_20261023.json`，只记录代码状态、请求、定义、耗时和成功/失败，不保存Basic或数据明细 |

**准确调用：** 复用已批准的curl方式向上述端点发送JSON GraphQL请求，不安装工具、不重启webserver或daemon、不调用`reloadWorkspace`。本次mutation为：

```graphql
mutation {
  reloadRepositoryLocation(repositoryLocationName: "orchestrator") {
    __typename
    ... on WorkspaceLocationEntry {
      name
      loadStatus
      updatedTimestamp
      locationOrLoadError {
        __typename
        ... on RepositoryLocation { name serverId }
        ... on PythonError { message }
      }
    }
    ... on PythonError { message }
  }
}
```

**顺序、预算与验收：** mutation最多25秒，只尝试一次。成功后用同一端点做一次有界只读查询：location加载状态/时间，`silver_etf_adj_factor_update_job`的步骤名，以及`silver_etf_adj_factor`的6个check名称和blocking标记；只读定义，不查运行、事件或业务数据。查询最多5秒，且受加载与读回合计30秒剩余预算限制。期待location为`LOADED`、无PythonError、更新时间更新，job步骤精确为`silver_etf_adj_factor`和`silver_etf_adj_factor_checks`；六个名称仍为contract、key_integrity、source_filter、source_parity、basic_coverage、domain原名称，全为blocking。完整原名称和顺序无关的集合比较写入摘要。只收到“请求成功”或location存在不算验收通过，必须看实际新job与check定义。

**读写、失败与中断：** 本步只有代码location加载及运行服务自身必要状态更新，业务数据、分区、cursor、任务/检查/手工sensor评估、历史事件和Lake写入全部禁止；已有自动运行照其原状态继续，不宣称整个正式环境零后台写入。错误、超时、响应不明或读回不符时停止，记录已发请求和状态；不再次加载，不自动重启、回滚或启动任务。若请求超时不能认定完全未生效，后续应先只读确认，不能盲目重试。新建/修改配置、schema、API或数据合同均为0。

**首次调用结果及验收查询纠正：** 正式mutation一次成功，耗时4.778823秒，location返回`LOADED`、`updatedTimestamp=1792691955.313462`、serverId为`8fe759c4-5ca7-4657-908a-673301e9e5b6`。首次只读验收请求耗时0.009209秒、HTTP 400：查询错误地给`AssetNodeOrError`加入不支持的`PythonError`分支，接口在查询校验时拒绝，未取得定义数据；这是本次调用编写错误，不能写成验收通过。已停止原调用，不再发送mutation；在本节先记录修正，移除这一分支、用当前SDK schema本地验证后，只允许再做一次相同范围的只读定义查询，单独最多5秒，不读运行/事件/数据、不重试加载。原步骤未按最初清单一次完成，不以HTTP调用耗时相加冒充包含排错间隔的30秒完整验收。

**最终结果：加载及定义读回通过。** 修正后的查询经本机SDK schema验证，正式只读请求耗时0.045027秒。location为`LOADED`，读回`updatedTimestamp=1792691955.3272362`，serverId与mutation一致；因子job步骤精确为`silver_etf_adj_factor`和`silver_etf_adj_factor_checks`。检查名称集合仍为`silver_etf_adj_factor_basic_coverage_check`、`silver_etf_adj_factor_contract_check`、`silver_etf_adj_factor_domain_check`、`silver_etf_adj_factor_key_integrity_check`、`silver_etf_adj_factor_source_filter_check`、`silver_etf_adj_factor_source_parity_check`，恰6项且全部blocking。加载前17份本需求源码/依赖指纹与隔离验收汇总一致，另9份工作区源码已单独记录指纹。完整结果及请求、失败查询、纠正查询见上述证据文件。

本步mutation次数1，主动启动补数任务/检查、手工sensor评估、sensor启停修改、分区/cursor修改、Lake与历史事件写入、Basic读取均为0；不据此声称服务后台没有原有自动行为。正式Plan及真实Basic传入未执行，仍按§11.9.16保持未完成，不因定义加载成功而放行补数。

#### 11.9.16 正式执行缺口及逐步完成条件

**历史状态说明：** 本节记录代码加载时的遗漏及当时完成条件。之后管理员2026-10-23明确同意新维护进程重新核验所需Basic、直接完成原任务；本节“寻找原Basic进程”和“本轮除代码加载不推进”的前提已被§11.9.17替代，保留本节作审计追溯，不作为当前重复审批或暂停理由。各阶段自然产生hash/target/UUID及必须核验真实输入的要求仍适用。

**纠正审计结论：** §11.9.14证明代码及所列隔离测试，不证明实际Basic进程已接入正式维护入口。之前审计验证了测试代码传对象后能运行，却漏核对真实对象从哪里来、如何进入入口，并把“执行前再列命令”当作非阻断事项；这是审计遗漏，正式Plan目前仍被阻止。旧文两处“26日生命周期仍未验收/本轮未执行新增测试”已纠正为隔离验收完成、正式未执行。不撤回有效的开发测试，也不把文档完整性检查当作正式调用的证据。

| 步骤 | 本轮确认的缺口 | 本步骤可以开始/完成的具体条件 |
| --- | --- | --- |
| 代码加载 | 当前现场清单原未填实 | 已按§11.9.15补齐，管理员已批准；只加载与读回定义，结果单独记录 |
| 确认Basic可用及传入 | 没有确认实际持有行的原进程、对象结构及可用的同进程调用方法 | 仅在获准边界内确认原进程/对象；核对`PreparedCompletionBasic.from_cache`需要的实际snapshots/references能否由现有对象提供，并验证同进程传给入口的方法。不能先假定原会话使用该类。无法做到则停止、说明原因；不暗中重读、导出或新建缓存服务 |
| 正式Plan | 尚未确定固定范围映射的构造、实际Plan路径和资源调用 | 根据本方案已review的56代码/26日表构造scope并通过固定范围hash；不能将测试fixture或旧临时审计JSON直接用作正式许可名单。列出staging内Plan绝对路径、所用同进程调用、只读storage、受控DuckDB及Basic reference；各对象的实际来源必须明确。先做该调用的有界入口核验，再判断能否正式执行 |
| 候选及总审计 | 需承接正式Plan的真实产物，不能用临时测试产物 | Plan生成后填其真实路径/hash，再明确候选/审计报告路径、准确阶段调用和原预算；仅按已批准26日/701键生成和审核，review通过后才能提升 |
| 26文件提升 | 需承接已审候选及正式目标状态 | 填真实Plan、候选报告/hash、进度路径和准确调用；按原规则核对空间/挂载/同文件系统、目标未漂移及无冲突在途运行。先具备该阶段执行条件，再按阶段授权提升，不改原42,900行 |
| 新物化及真实检查 | 正式instance/job/resource/Basic/进度调用尚未填实 | 填上述同一Basic对象、正式instance、解析后的现有job、受控resource及真实Plan/进度路径；核对正式已加载合并检查。仍是26日各追加物化后执行六项真实检查，不改旧日志；UUID与target按既定顺序保存 |
| 最后29日验收 | 输入需来自前阶段真实结果 | 填真实Plan、完成进度和最终报告绝对路径，明确同Basic对象的阶段调用；遵守58文件、16MiB、30秒、最多14次证据查询，额外3日不追加运行/事件 |

**哪些是缺口，哪些正常在后面生成：** 真实Basic持有进程、对象如何传入、首次Plan放哪里及如何调用，应在正式Plan前明确，不能留给执行人员猜。Plan hash、候选hash、物化target及UUID由各自阶段自然生成，提前没有实值不是设计缺陷；产生后写回本清单供下一步使用，禁止预造。`main(argv, prepared_basic=..., **context)`只能由持有内容的进程传入对象；新开shell运行模块不会继承内存，不能把带路径的shell命令当作已解决传递。是否需要代码改动，须在确认真实对象和现有入口后判断，不预先增加入口或执行脚本。

**后续审计的具体交付：** 每一步分别列实际输入来源、准确调用、读写范围、原预算、失败停止方式和独立验收证据；必须核对现有代码确实接受这些输入。已验证、隔离验证和未验证分开写；有任何必需输入或调用尚未确定，即标未完成，不再用“没有待拍板设计”代表“可以执行”。本表只是明确未完成工作，不赋予新的读取、任务或写入授权；本轮除§11.9.15外不推进正式动作。

#### 11.9.17 2026-10-23：新维护进程初始化与原范围补齐

**本节保留当时获批的执行规则与首次过程；当前完成状态见§11.9.18。** 管理员明确同意重新读取本任务所需Basic、核对后直接完成原任务，不再寻找旧审计进程中的内存；此前旧进程/重读另批/仅重载的限制已被替代。授权只覆盖56代码、26日期、701新增及26文件修改，原42,900行不改不删、补后43,601行，512390及其他任务不变；各stage内部验收及独立候选总审计通过后顺序推进，不重复请求已给批准，冲突/失败/取消/超预算停止。本节“下一步/未完成/停止”均为对应时点记录，后续获批修正与恢复事实见§11.9.18，不能当作当前仍阻断或遗漏的动作。

**本节记录首次执行及当时停止状态；当前已按§11.9.18修正、恢复并完成最后验收。** 首次events失败时，26文件已提升，只为首日追加1个新物化并创建1次失败运行，六项仅planned、实际evaluation为0；当时其他25日与最后验收未执行，不能声称156项通过。26文件/checkpoint及失败日志保留，当时即停止并先审清接入修正，未自动重试。实际latest在Plan冻结前正常日更到2026-10-22，两对4份467,414字节、56资格及固定scope已核对；没有借错误扩大范围。下表及失败说明保持该时点原事实，成功恢复及当前完成状态以§11.9.18为准。

**本轮元数据预检实值。** 首次保守预检因仍要求旧`02670e...`而在内容读取前停止；已确认是正常latest更新，按当前规则核对路径后重做同范围预检，通过耗时0.048318秒，不宣称一次到位。固定scope hash符合上述56/26/701，26日仍引用20个旧日期reference，原Silver合计42,900行；Plan不存在。最新Raw物化storage_id为7717486、观测时间`2026-10-22T21:07:27.726548+08:00`、hash为`83e4d18a830c671b76571bf6095e82971efab4d0353bf6ce9bf16f8b17369293`；Silver为7717534、`2026-10-22T21:15:16.848412+08:00`、hash为`622bad0ca9bb0b9087b9c8f0abce8a886e659a6cfc914c58927a53eaa954a43e`。限定内容读取文件如下；完整结果见[本轮正式执行摘要](/private/tmp/etf_completion_formal_execution_20261023.json)，该时点`basic_initializations=0`、`stages={}`、无源请求、sensor状态或分区修改。

| 物理文件 | 字节 |
| --- | ---: |
| `/Volumes/datasource/data_lake/raw/tushare/etf_basic/snapshot_id=1b68a978cf1fdae5f457da0c899387b8130314256ee10e0636279335f39b8b44/part-000.parquet` | 116508 |
| `/Volumes/datasource/data_lake/silver/basic/etf_basic/snapshot_id=1b68a978cf1fdae5f457da0c899387b8130314256ee10e0636279335f39b8b44/part-000.parquet` | 113155 |
| `/Volumes/datasource/data_lake/raw/tushare/etf_basic/snapshot_id=83e4d18a830c671b76571bf6095e82971efab4d0353bf6ce9bf16f8b17369293/part-000.parquet` | 120774 |
| `/Volumes/datasource/data_lake/silver/basic/etf_basic/snapshot_id=83e4d18a830c671b76571bf6095e82971efab4d0353bf6ce9bf16f8b17369293/part-000.parquet` | 116977 |
| 合计 | 467414 |

**本轮初始化与Plan实测及下一调用。** 仍使用上述同一维护进程；摘要中的元数据`plan_exists=false`和`basic_contents_read=false`仅表示预检时点，后续阶段结果如下，不覆盖历史时点。

| 已执行步骤 | 实际结果和耗时 | 给下一阶段的真实输入及允许动作 |
| --- | --- | --- |
| `initialize_basic()` | 通过，0.697991秒；2个物理版本、4文件、467,414字节，完整审计调用2次，内部有限重复扫描按原设计允许。20个旧日期引用加1个新引用，共21个prepared引用；56个上市日/状态全部匹配。新引用资格日期2026-10-21，可请求代码1711，reference fingerprint为`65b6ba72ad26b74ef11d2ea9e7854abd12e6d87bb289a75544a48a67cec1d2bc` | 同进程保存`prepared_basic`及新reference；后续禁止完整读取，不从摘要重建Basic行。初始化摘要所列42,900/56,349是当时的因子元数据量，不将初始化说成已扫描因子文件 |
| `stage("plan")` | 通过，7.238582秒；按现有完整Plan核验实际扫描对应26日Raw/Silver，固定56/26/701及原42,900行通过，目标43,601行；正式Plan已冻结在上述绝对路径 | 真实Plan hash为`21d8bb72f606be1b26f1b1526ab37c6c795d17c988038c7ff16d1f21a2dbebdd`。下一步同进程分别调用`stage("candidates")`、`stage("candidate-audit")`，每次仅一个stage，各30秒，继续使用同一prepared内容、固定scope/reference、只读storage和受控resource |
| `stage("candidates")` | 通过，7.986150秒；26/26份候选已生成，逐日新增数与§11.9.2一致，合计701；只写staging，尚未提升正式文件或追加事件 | 下一调用为同进程`stage("candidate-audit")`一次，30秒，复用同一prepared内容与真实Plan；读回现有候选并生成`candidate-audit.json`，完成后才交独立子代理只读review |
| `stage("candidate-audit")` | 通过，6.602533秒；26文件、新增701、原行修改0/删除0；Raw/原Silver/候选输入合计1,152,223字节，低于16MiB。总审计报告已写入真实候选目录`candidate-audit.json` | 独立子代理已收到报告，按原固定范围、每日期结果及原行不变规则只读review；其结论未通过前不调用`promote`，不额外扩展正式读取 |
| 独立候选review | `review_run_gap`只读核对Plan、`candidates.json`、`candidate-audit.json`通过，无阻断；三者同Plan hash，scope hash独立复算一致；26日各为1650原行加批准新增，总42,900+701=43,601，修改/删除0；候选hash、总审计hash及Plan预计hash逐日相等，26路径严格落在指定候选目录，无多余日期 | 本次只读报告metadata，未重复扫描Parquet；符合提升前门槛，可以按下一段现有调用进入`promote`，仍逐文件核验正式目标与候选，不用报告review替代提升时读回 |
| `stage("promote")` | 通过，7.949846秒；26/26份正式Silver按原路径提升，逐份完整读回和`files.json`完成进度均保存 | 此阶段结束时仅文件更新，不能当作ready；随后events尝试失败如下。不要重复提升或启动writer |
| `stage("events")` | **失败并停止**，1.605481秒；首日新物化target为7718242，真实run为`eaa86d87-b837-4a2d-ad0b-fa6b1ffe1a71`，终态FAILURE。只产生该run的11条日志，其中6条check planned，实际check evaluation为0；其他25日事件未开始 | 保留1个新物化、1次失败运行及6条planned，不删除/覆盖旧新记录，不换UUID重试、不改progress。先完成下述instance接入修正与失败后处理方案审计；最后29日验收未执行，不能宣称ready |

本Plan对应真实候选目录为`/Volumes/datasource/data_lake_staging/etf_daily/operation_id=21d8bb72f606be1b26f1b1526ab37c6c795d17c988038c7ff16d1f21a2dbebdd/silver_etf_adj_factor/`，生成进度为该目录`candidates.json`。候选及总审计调用只生成/审计26份staging候选与现有报告/checkpoint，不提升正式文件、不追加事件或检查运行。总审计报告产生后由独立子代理按原标准只读review；新增701、旧行修改0/删除0、范围及候选/目标指纹全部通过后才进入既定`promote`，不以Plan或候选生成成功代替候选总验收。

**已完成提升的准确调用与读写。** 独立review通过后，在持有上述`prepared_basic`的当前进程调用`stage("promote")`一次。临时调用者使用`with daily_basic_event_instance(writable=False) as instance`，把该只读正式instance、现有只读storage、受控resource和同一prepared内容传给`run_stage("promote", plan_path=<上述固定Plan路径>, expected_plan_hash="21d8bb72f606be1b26f1b1526ab37c6c795d17c988038c7ff16d1f21a2dbebdd", approved=True, ...)`；这里`approved=True`仅承接本次已给出的原范围授权，不是新增用户开关。不得传job或写instance来做文件提升。

该阶段只处理Plan所列26个`/Volumes/datasource/data_lake/silver/quote/etf_adj_factor/trade_date=<Plan日期>/part-000.parquet`目标，日期严格取冻结Plan，不自行展开其他日。重核总审计内容、原目标/候选指纹、原依据、同日无在途运行、挂载/可写/空间和同文件系统；逐日期完整核验后`os.replace`，读回一致才保存该日完成进度。准确进度文件为`/Volumes/datasource/data_lake_staging/etf_daily/operation_id=21d8bb72f606be1b26f1b1526ab37c6c795d17c988038c7ff16d1f21a2dbebdd/silver_etf_adj_factor/files.json`，阶段每日期前后检查取消，总预算30秒（含instance建立、核验、读回和checkpoint），1线程/256MiB/无spill。不写物化或检查事件，不改Raw/Basic或原42,900行。失败保留已完成文件/进度并停止；已提升且与候选等价时只读回，不重复替换，第三种内容停止。正式readiness在新事件/检查完成前仍应阻断，不将26文件替换等同最终完成。

**本轮事件调用记录（已失败，禁止直接沿此调用重试）。** 本次在当前维护进程调用`stage("events")`一次，外层30秒从建立`daily_basic_event_instance(writable=True)`之前开始，包含最小job解析、26个固定日期的`has_dynamic_partition`只读预检、文件/原依据核验、新物化、真实检查、日志及进度；缺分区即停，不调用`add_dynamic_partitions`。解析只组合真实`silver_etf_adj_factor`、真实`silver_etf_adj_factor_checks`、现有因子job和其2个上游`AssetSpec`；不加载全局Definitions。将该真实job、写instance、同一prepared内容、受控`duckdb`/`lake_root`及只读storage传给现有`run_stage("events", plan_path=<上述固定Plan路径>, expected_plan_hash="21d8bb72f606be1b26f1b1526ab37c6c795d17c988038c7ff16d1f21a2dbebdd", approved=True, ...)`。该组合在真实检查启动时暴露下述错误，因此撤回“此instance可直接执行真实检查”的判断；不是全部26日事件执行通过。

**准确失败原因与证据边界。** 复用的`daily_basic_event_instance`原用于runless事件/只读访问，其`InstanceRef.run_coordinator_data=None`。本机Dagster 1.13.26真正的in-process检查入口，在`InstanceConcurrencyContext → event_log_storage.get_pool_config() → instance.get_concurrency_config() → instance.run_coordinator`取运行协调器时抛出`Run coordinator not configured in instance ref`，资源初始化已成功但检查步骤尚未执行。这是本次把runless helper用于真实check run的接入错误，不是因子数据错误。原438项隔离测试没有覆盖这个正式helper与真实check run的组合，不能再引用这些测试证明该组合可执行。

只按上述精确run_id、有界61条上限读回实际11条日志：6条`ASSET_CHECK_EVALUATION_PLANNED`、`PIPELINE_START`、`ENGINE_EVENT`、`RESOURCE_INIT_STARTED`、`RESOURCE_INIT_SUCCESS`、`PIPELINE_FAILURE`；没有`ASSET_CHECK_EVALUATION`。错误及堆栈保存在[本轮正式摘要](/private/tmp/etf_completion_formal_execution_20261023.json)的`stage_error`与`failed_run_diagnostics`中。未重试、未启动后续日期、未修改日志或progress。源代码调整、失败run之后如何产生新记录及相应测试，必须先落回原方案/LLD并审计；本段只记录阻断，不预先授权新增run或默认重试。

现有维护实现先确认26日`files.json`全部完成，逐日重新审计已提升文件，追加或等价找回新物化；新target持久保存后才保存UUID和运行。真实job仅取`asset_selection=set()`及该因子的6个check subset，核对资产选择为空、检查集合恰6项后`execute_in_process`；不执行资产writer。每日期1个合并核验步骤产生6项真实ERROR/blocking结果，全部通过且绑定新target才保存完成；任一项失败即停止，保留实际失败，不换UUID自动重试。运行Plan tag、错绑/后续失败核对、仅latest 1找回和中断规则仍按§11.9.7/12。

准确事件进度为`/Volumes/datasource/data_lake_staging/etf_daily/operation_id=21d8bb72f606be1b26f1b1526ab37c6c795d17c988038c7ff16d1f21a2dbebdd/silver_etf_adj_factor/events.json`。成功目标是26个新物化、26次真实检查运行、156项新检查结果及真实运行日志；旧物化/旧检查修改0、删除0，不登记其他资产，不触发sensor，不改已提升文件或Raw/Basic。仅本阶段使用写instance，其余前后阶段继续只读；Basic初始化后完整读取0，沿1线程/256MiB/无spill和原事件/恢复查询预算。每日期前后检查取消，文件/target/UUID各自既有checkpoint保留，失败不得领取下一日期。

事件阶段全部通过后，在同一进程单独调用`stage("final-audit")`，用`daily_basic_event_instance(writable=False)`、同一Plan/hash/prepared内容和受控资源。准确报告路径为`/Volumes/datasource/data_lake_staging/etf_daily/operation_id=21d8bb72f606be1b26f1b1526ab37c6c795d17c988038c7ff16d1f21a2dbebdd/silver_etf_adj_factor/final-audit.json`；只读29日/58个Raw/Silver文件、16MiB、最多14次证据查询，外层30秒含只读instance初始化及报告写入，额外3日仍无检查/运行/事件。不把事件成功替代最终869条、旧行0变化和正确新事件绑定验收。

**现有实现与调用方式。** 本次不改业务代码。临时调用脚本为`/private/tmp/etf_completion_operator_20261023.py`，仅编排现有`CompletionBasicCache`、`PreparedCompletionBasic`、`ReadonlyCompletionStorage`和`run_stage`，不重写选择、校验或写入业务逻辑。由`lake_console/orchestrator/.venv/bin/python -B -i /private/tmp/etf_completion_operator_20261023.py`启动一个本轮维护进程；启动只做下表元数据预检，`initialize_basic()`才读取Basic内容，之后通过`stage("plan")`等一次调用一个阶段。同一进程保留`prepared_basic`及上下文，摘要不包含Basic明细；完成后关闭storage/instance并删除临时调用脚本，保留执行摘要与现有进度文件。不是新增永久CLI、环境变量、缓存文件或后台服务。

| 步骤 | 目标、输入和现有入口 | 读取/写入、预算及通过条件 |
| --- | --- | --- |
| 元数据预检 | 从§11.9.2的56代码上市日表与26日表构造`scope`；校验`validate_etf_factor_completion_scope(scope)`。以`ReadonlyCompletionStorage(Path("/Users/congming/.goldenshare/dagster_home"))`读取现有配置，仅连接只读event storage。26日原因子物化中的完整Basic reference按每批最多10日、共3批取得；最新Basic Raw/Silver各取latest 1，取得对应3项检查元数据 | 只读固定26日与上述Basic元数据、4个物理路径stat，不读因子Parquet、不读取Basic内容、不读10月21日因子文件、不初始化写instance或执行job。30秒内结束；scope必须为56/26/701，固定hash为`b42c991cbe1711316c48ad0782e9cb21d4b3944967013aa01c5288481400f76b`。元数据身份、引用、路径、检查绑定或两对上限不符即停，记录实际4路径和字节后才初始化 |
| 本轮Basic初始化 | 使用受控`CompletionDuckDBResource`连接，`CompletionBasicCache(connection, lake_root, allow_full_read=True)`。旧版按一个代表reference调用`get()`完成该物理版本的完整核验；新版使用现有`audit_etf_basic_silver_snapshot`一次取得真实rows，以现有资格分类/hash和`build_etf_basic_silver_snapshot_reference`构造完整最新reference，再seed/get。其他日期reference逐个get核对各自日期资格，不再对同一物理版本完整核验 | 限预检确认的两对/4份Raw/Silver Basic；允许现有完整审计内部有限重复扫描，不将“一次调用完整审计”写成“文件绝对只扫描一次”，不为追求该说法修改共享审计。新版`eligibility_as_of=2026-10-21`是本次审计终点，观测时间使用latest元数据的真实时间，不能伪造成历史当日最新。初始化30秒、1线程、256MiB、无spill；所有完整合同、内容与资格校验通过后`PreparedCompletionBasic.from_cache(cache)`，再结束初始化连接 |
| 后续同进程调用 | `stage(name)`将已有`prepared_basic`、同一scope/reference、只读storage、受控resource及Plan路径显式传给现有`run_stage`；后续连接通过`prepared_basic.seed_cache(..., references)`取得`allow_full_read=False`缓存 | 初始化之后，26次检查、续查和最后验收均复用已核验内存；错引用、错内容、对象丢失立即停止，不能静默调用完整读取。不得从JSON报告、临时导出或原审计会话补造内容。每阶段仍30秒；不把初始化成本从本轮记录中隐藏，也不把各阶段加总误称单阶段成本 |

范围构造使用文档已review的字面表：`listing_dates`是56代码到上市日期的映射；`additions[day]`是该固定26日中上市日不晚于day的代码排序列表；同时逐行核对文档中的单日新增数与各代码新增数。不得从测试fixture或旧644条模拟JSON取得正式许可名单。固定hash校验失败即停，不改hash来适配现场。

**固定路径及资源。** 正式根为`/Volumes/datasource/data_lake`，staging根为`/Volumes/datasource/data_lake_staging`。本轮Plan绝对路径确定为`/Volumes/datasource/data_lake_staging/etf_daily/etf_adj_factor_history_completion_20261023/plan.json`；受控DuckDB临时目录为同目录`duckdb_tmp/`。创建前检查根、祖先及目标均无符号链接，沿用现有staging边界和禁止spill规则。候选仍由现有代码写入`staging/etf_daily/operation_id=<真实plan_hash>/silver_etf_adj_factor/`，不改为Plan目录或正式Lake。只读storage读取上述固定home中的现有PG配置，不打印连接凭据。`plan`、`candidates`及`candidate-audit`不创建正式instance/job。

本轮调用按原阶段逐步进行：`plan`冻结完整Plan后记录真实hash；`candidates`及`candidate-audit`只写和审计staging，并在独立总审计通过后进入`promote`。`promote`已通过现有`daily_basic_event_instance(writable=False)`取得只读正式instance；未来`final-audit`也仅只读。`events`本轮曾用该helper的`writable=True`，已暴露下述run coordinator缺失并失败，不能继续把它当作可执行真实检查的入口；修正及失败后处理尚待审清。禁止`DagsterInstance.get/from_config`或加载全局Definitions。检查job使用真实`silver_etf_adj_factor`、真实合并检查、现有job和2个上游`AssetSpec`做最小组合后`resolve_job_def`，资源仅传受控`duckdb`、`lake_root`以及现有检查所需`prepared_basic`；不创建永久job，不新增动态分区，已有分区有界核对缺失即停。具体Plan/候选/事件/最终报告与进度的真实hash、路径和逐步结果在各自产生后记录，不用占位值冒充已验收。

**中断、续跑和最后验收。** 进程退出保留现有逐日checkpoint和已经完成的文件/事件；下次明确启动本任务维护进程，允许重新预检并加载这两对必要Basic，再按现有Plan/目标指纹及进度续查，不追踪旧Basic持有进程，不增加导出或共享服务。运行期间内容丢失仍立即停止，不能以“下一次可初始化”为由偷偷回退读取。UUID续查中确认旧维护进程退出的防重复启动规则继续适用。最后仅26变更日加10月19—21日共29日、58个Raw/Silver日期文件，16MiB、30秒、最多14次证据查询；额外3日只读既定56代码已有行及文件指纹，不触发检查/运行/事件，不查全量检查历史。各阶段延续1线程/256MiB/无spill与原恢复预算；不请求Tushare、不访问Prod、不改Raw/Basic、不重刷其他日期或代码。

#### 11.9.18 首日执行接入错误的最小修正及已批准恢复

**授权与实施状态：当前已完成。** 管理员明确同意本节最小修正并继续原任务，包含仅首日失败的人工恢复例外。1个现有helper修正及1份新增测试已完成，真实同构SDK隔离8项、纯人工进度恢复隔离通过；正式人工恢复、恢复后26日events及最后29日验收均已完成，实值见下文。失败事实、26份已提升文件、冻结Plan及原56/26/701范围保留；未重做Plan/候选/提升，未增加stage或自动重试机制。

**首次失败时的状态与依据：** 当时26份Parquet已经按冻结Plan提升并读回，Plan为`21d8bb72f606be1b26f1b1526ab37c6c795d17c988038c7ff16d1f21a2dbebdd`；首日2026-09-03新物化7718242已保存，运行`eaa86d87-b837-4a2d-ad0b-fa6b1ffe1a71`失败，11条运行日志中有6条检查planned、实际evaluation为0，步骤未开始。仅按此run_id读取11条定位，未查其他历史。SDK1.13.26的`InstanceConcurrencyContext`即使步骤没有声明池，也会调用`get_pool_config→get_concurrency_config→instance.run_coordinator`；原helper实例及ref均没有coordinator，因此失败。这次将只适合读取/补事件的组合用于真实检查，是接入审计遗漏；后续修正不抹去该事实。

**只读核对过的正式配置：** `InstanceRef.from_dir("/Users/congming/.goldenshare/dagster_home")`只解析配置描述，不构造storage或写schema。实际coordinator为`dagster._core.run_coordinator.QueuedRunCoordinator`，自身config为`{}`；并发配置为`{"runs":{"max_concurrent_runs":1},"pools":{"granularity":"run"}}`。不得塞入默认coordinator、清空并发限制或修改dagster.yaml来绕过错误。

**具体开发位置与影响面。** 只修改`lake_console/orchestrator/src/orchestrator/defs/bootstrap/daily_basic_event_instance.py`，新增`lake_console/orchestrator/tests/test_etf_adj_factor_completion_instance.py`；不另建实例体系，不修改共享运行/检查/文件生成业务规则。当前源码调用方只有`defs/bootstrap/daily_basic_history_cli.py`的`daily_basic_event_instance(writable=writable)`和`moneyflow_continuation_cli.py`的无参数调用；两者保持原行为。本任务临时`/private/tmp/etf_completion_operator_20261023.py`只在events阶段调整调用，仍编排既有stage，不成为新永久入口。

| 内部参数或输入 | 默认值、来源、消费者及依赖 | 实现与禁止项 | 验收要求 |
| --- | --- | --- | --- |
| `for_execution` | 现有helper新增仅关键字内部参数，默认`False`，无env/配置文件/数据库/CLI输入；仅本次events调用显式传`True`，依赖`writable=True` | `for_execution=True, writable=False`在构造storage及任何正式读写之前拒绝。默认False沿用原helper，不解析/接入coordinator；两个既有源码调用方不修改 | 默认读取/runless模式行为不变；readonly与execution组合反例实际拒绝，不以mock提前返回替代 |
| 正式coordinator描述与concurrency | execution模式用`InstanceRef.from_dir(str(INSTANCE_HOME))`只读解析已有正式配置描述；`run_coordinator_data`必须存在。若正式settings含`concurrency`，完整deepcopy；若合法省略该可选section，保持省略并沿SDK默认。本轮实际有配置：QueuedRunCoordinator、空组件config，concurrency为runs上限1及pools按run | 只复制实际存在的这两部分到受控ref；settings保留本helper的`telemetry.enabled=False`，不复制run_monitoring等其他settings；不复制launcher、scheduler或自动构造storage，不改正式dagster.yaml。不填默认coordinator，不缩减原并发限制；合法省略concurrency时不塞空设置、不误拦 | ref和最终instance使用同一settings；`get_concurrency_config()`与`event_log_storage.get_pool_config()`保留原配置/合法缺省语义；仅缺coordinator描述或非法配置抛错，不静默兜底 |
| 现有受控PG storage和实例 | 正式home、localhost/正式库身份、SQL超时、只读/写模式及artifact检查继续复用原实现；显式构造event/run storage | 两者仍`should_autocreate_tables=False`；保持无launcher、无scheduler，不调用`DagsterInstance.from_ref/get/from_config`。只有解析ref，不实例化其其他storage；不生成另一套配置或服务 | spy核对两处False及构造参数；真实SDK执行检查时不得提交launcher、触发writer或DDL |

在同一helper中，先拒绝非法参数组合，完成既有正式配置/路径/库身份检查；execution模式再读取所需ref描述，构建包含正式`run_coordinator_data`和上述settings的受控ref。最终`DagsterInstance`与ref使用相同settings，并让instance按该ref获取正式coordinator组件；不把完整正式ref交给会自行构造其storage的入口。实例的显式storage、关闭顺序及临时资源清理沿用现有`ExitStack`。新增参数不是用户/运营可调配置，也不授权其他现有调用改成真实执行。

**测试位置、输入依据与真实边界。** 新测试使用真实`daily_basic_event_instance`函数和本机真实Dagster SDK；本任务临时artifact及SQLite只替代正式PG连接/存储，显式说明不证明正式PG成本。测试fixture来自上述已只读确认的正式配置描述合同：QueuedRunCoordinator组件config为空，完整concurrency为`{"runs":{"max_concurrent_runs":1},"pools":{"granularity":"run"}}`，telemetry关闭；不读正式home或凭据，不连网络，不安装依赖。关键预期用独立字面值，不从helper计算expected。PG构造替身同时spy确认生产构造明确传`should_autocreate_tables=False`；临时SQLite建立测试表不等于正式PG自动DDL，测试报告须区分两者。

新增测试逐项证明：原默认模式构造的真实SDK运行在检查step之前因缺coordinator失败，六项evaluation为0，能复现本次错误；execution模式通过同一真实helper构造后实际运行六项检查，六项均执行/通过，不换成另一种测试instance；ref与instance的现有concurrency完整deepcopy且修改输入不会串改输出，telemetry仍关闭，其他settings/launcher未复制；另用合法省略concurrency的正常样本，证明保留省略、可沿SDK默认取得并发配置，不误拒绝或人为增加空section；缺coordinator作为独立反例拒绝。`for_execution=True`配只读拒绝；原默认False的读取和runless行为仍通过必要回归。执行时监视禁止的网络/正式路径、storage构造、DDL、launcher及writer，不能仅断言API签名。测试可用独立小check样本验证真实执行边界，明确它不重复声称全26日生产检查已经通过；六项数据判断已有专项回归继续有效。原失败run和异常恢复通过现有progress/执行函数的隔离小样本核对：原失败记录不变、原target复用、仅首日当前UUID退役后真实新UUID正常保存并运行，其他25日不受影响；不将FAILED改为SUCCESS，不用`previous_process_exited=True`绕过失败。

新隔离片段预算30秒，仍用现有受保护测试启动方式、临时资源与已有解释器；不读正式config/Basic/Lake/instance。超时或任何上述边界未证明就停止，不能以新测试数量代替真实helper组合的验证。开发完成后先核对该helper、测试及本节硬口径一致，再允许临时调用者events使用`daily_basic_event_instance(writable=True, for_execution=True)`。`promote`/`final-audit`及两个原调用方继续默认False，不新增阶段、数据范围或并发开关。

**helper修正及真实同构SDK隔离结果（已通过）。** 源码已按本节实施，新增测试8项通过，pytest耗时1.51秒；保护执行整段1.767893秒，低于30秒。真实旧默认模式精确复现检查step前缺coordinator失败、evaluation为0；新execution模式由同一真实helper构造，六项真实check运行后从临时SQLite读回，全部通过且绑定同一个真实target。QueuedRunCoordinator与原有runs上限1/pools按run配置、合法省略concurrency的SDK默认行为均通过；默认两个caller仍不接入执行配置，readonly+execution拒绝，storage构造的`should_autocreate_tables=False`已spy核对，未使用launcher或writer。Ruff与差异空白检查通过。

该片段只用临时SQLite替代PG存储，不声称证明正式PG性能；未读正式config/Basic/Lake/instance或访问网络。保护器记录1次标准库`platform.architecture`试图通过`file`探查解释器，已被阻止、未启动子进程；此为标准库环境探查，不是Dagster launcher调用，不能把它隐去或说成成功启动。临时保护执行脚本已删除，结果保留在[保护执行摘要](/private/tmp/etf-instance-tests-20261023-gxe2yw5q/allowed/result.json)及同目录`pytest.log`。这组证据补齐本次真实helper与SDK的接入边界，仍不代表正式26日事件已成功。

**人工进度恢复的隔离结果（已通过，仅文件步骤）。** [独立验证摘要](/private/tmp/etf_manual_recovery_validation_20261023.json)记录耗时0.019520秒：只以AST提取4个具名纯函数及现有原子文件保存调用，不导入整个临时operator；输入及输出文件均在`/private/tmp`，禁止外部访问，未接触正式资源。真实执行两次原子保存，证明先保留失败依据，再退役首日当前UUID；原输入对象、首日target/hash及其他25个日期键均不变。9类反例均拒绝：错Plan、run、target、文件hash或日期，已通过、当前UUID缺失、授权依据缺失、已经记录恢复。第一次保存失败时原文件不变并停止；第二次保存失败时已持久保存恢复依据及旧UUID，不会留下“编号已删、依据没存”的状态。

该证据只覆盖纯进度内容构造及现有文件原子保存，不涉及真实DB、run、Parquet、helper真实SDK组合或外层正式恢复调用；不能据此开始正式恢复。仍须等待本节helper真实SDK集成通过，再执行授权范围内的正式动作。

**仅此失败的人工恢复（已获明确授权，开发/隔离通过后才执行）：** 保留原失败run状态、日志及6条planned；不删除、不改成功、不补造evaluation。只对上述真实hash目录现有`events.json`执行一次有界调整：先将旧UUID、日期2026-09-03、Plan hash、target7718242、文件hash、11日志/0结果及本次管理员明确同意的依据写入首日已有进度的恢复记录，原子保存成功后，再仅对该首日调用`pop("run_id")`并原子保存；target、content_hash及其他已有键全部保留，其他25日进度不变。不先清编号再补恢复依据；写失败立即停止，不领下一动作。此记录不是新数据表、缓存文件或自动重试功能。

准确人工恢复入口为临时调用者的`recover_startup_failure()`，仅处理日期`2026-09-03`、Plan hash `21d8bb72f606be1b26f1b1526ab37c6c795d17c988038c7ff16d1f21a2dbebdd`、target7718242和失败run `eaa86d87-b837-4a2d-ad0b-fa6b1ffe1a71`；不能由任意日期/run参数扩大恢复范围。重新加载修正helper及caller后先按冻结Plan恢复输入并核对上述实值，确认失败状态、11日志/0结果、文件hash及首日保存的target一致，实际验证execution实例`get_concurrency_config/get_pool_config`可用，再完成两次原子保存。外层仍30秒，任何核对/保存失败即停，不追加物化或运行。

该人工恢复返回成功后，当前维护调用者用`daily_basic_event_instance(writable=True, for_execution=True)`仅一次调用既有`stage("events")`继续。现有`execute_completion_checks`正常生成新UUID，先原子保存再创建真实run；首日`ensure_completion_materialization`必须复用7718242，不重复追加。已有失败编号不得传给`execute_in_process`当续跑，不误用`previous_process_exited=True`——该选项只用于编号查无，与本次已存在的FAILURE无关。除已批准这一次首日接入异常恢复，任何后续失败仍按原规则停止，不增加自动重试循环；人工恢复已完成，但26日新事件完成及最终验收仍未记录成功。

**正式人工恢复结果（已完成，尚未新增运行）。** `recover_startup_failure()`耗时0.122019秒。修正helper在正式既有PG实例实际读取`get_concurrency_config/get_pool_config`通过，runs上限1、pools按run均保留；旧run仍为FAILURE，其Plan/date正确，无同日在途运行，按latest 1取得首日target7718242及metadata与冻结Plan/保存进度一致。先保存完整失败恢复依据，再仅退役旧UUID，两次原子保存成功，target/hash及其他已有键保留，未修改旧run或其11条日志，新增正式事件0、run 0。实绩在[本轮执行摘要](/private/tmp/etf_completion_formal_execution_20261023.json)的`manual_recovery`；修正helper的SHA-256为`55986edfaba51e24eaeb7c6b84441f3fa02cfa44ac2e4bfb8acc3f552976c0e8`。

下一调用是在同一维护进程执行`stage("events")`一次，继续原固定26日，包括复用首日target后用正常流程生成新UUID，以及其余25日。外层30秒包含实例/并发预检、job解析、26分区有界核对、真实检查及进度，不重新写Parquet、不新增首日物化、不跳过原检查或最终验收。

**恢复输入与预算：** 使用已冻结Plan及其`original_metadata`恢复20个原日期引用和42,900行依据，不从当下latest物化重建“原42,900”基线；首日最新已是1651行，不能误当原1650行再报漂移。恢复冷启动首先读上述已冻结Plan并校核固定scope/hash，再取其`original_metadata`；不使用§11.9.17首次Plan前“26日当前latest作为原文件”的准备分支。新维护进程按§11.9.17的受控初始化方法，只重新加载此Plan冻结的旧版与新版两对Basic，不改绑恢复时的其他latest，不找旧进程，不重新生成Plan/候选或重写已提升文件。继续核对文件进度及实际target。额外允许的正式变化仅为首日一个新检查run，其余25日的25个物化/25run/150结果仍属原范围；成功后共26个新物化、156项通过结果，另保留1次启动失败，合计27次run。正常702条日志加已发生11条，目标为713条；2MiB预算不因本次错误自动放宽，正式日志不另做全局收集。恢复前先证明成本有界；事件/续查与最后验收各30秒不变，最后仍29日/58文件/16MiB/最多14次证据查询，任何后续失败停止说明。

**恢复后events实绩（已完成）。** 同一维护进程一次调用既有`stage("events")`通过，外层完整耗时28.080222秒，包含instance建立、最小job解析、26已有分区及并发配置预检、逐日文件/依据审计、新物化、真实检查和checkpoint，未放宽30秒预算。26/26日期均完成，156项实际evaluation由原函数逐日核对run SUCCESS、正确target及最新六项全部通过；不是只有planned。首日继续复用target7718242，没有再追加首日物化。全本次成功目标为26个新物化、26次成功run、156项通过结果，另保留原1次失败run及11日志；合计27个run，不删除或改写旧记录。

失败信息保留在执行摘要的`prior_stage_errors`，原首日失败run仍存在；`events`正式stage现为passed，`events.json`继续保存同Plan下的人工恢复依据及逐日target/hash/run_id。随后已按原清单在同进程单独执行`stage("final-audit")`：只读instance、29日/58个Raw/Silver日期文件、16MiB、最多14次证据查询，外层30秒包含instance与报告保存，不新增run/物化/检查；完成结果见下段，不用events成功替代最终869条及旧行零变化验收。

**最后正式验收与当前结案。** 同一维护进程单独执行既有`stage("final-audit")`通过，外层6.488283秒（报告内文件/证据核验6473.561毫秒），使用只读instance，无新run/物化/检查。实际29日、58个不同Raw/Silver日期文件、900,702字节、8次证据查询，分别低于16MiB和14次上限；58是不同文件数，不据此改称已测得58次扫描。26日完整文件/原行/701新增及新事件绑定通过；额外10月19—21日已有168条及文件指纹通过，额外3日未运行检查或写事件。目标范围869条齐全，补后26文件总43,601行、新增701、修改0、删除0，原42,900行及512390保留。

26日进度均`checks_passed=True`、26个唯一成功run、156项通过结果；首日target仍7718242，成功新run为`4181af4f-0587-4b98-87e1-57d2785725e0`。旧失败run `eaa86d87-b837-4a2d-ad0b-fa6b1ffe1a71`及11日志保留，总27run，不删改旧记录。713条日志为本节既定门禁目标，未为凑数全局收集正式日志；不将其写成已逐条统计的PG物理成本。

| 本轮完成阶段 | 实际外层耗时（秒） | 预算与范围结果 |
| --- | ---: | --- |
| Plan | 7.238582 | 26日固定范围及原依据核验通过 |
| candidates | 7.986150 | 26份staging、701新增通过 |
| candidate-audit | 6.602533 | 26份总审计，0修改/删除；另独立只读报告review通过 |
| promote | 7.949846 | 26/26文件原子提升、逐份读回/checkpoint |
| 恢复后events | 28.080222 | 26成功run、156结果；含instance/job/分区/并发预检，首日target复用 |
| final-audit | 6.488283 | 29日/58文件/8查询/900702字节，869目标行及原行零变化通过 |

六个完成阶段分别小于原30秒，未增加线程、内存、spill、读取日期或写入范围；首次events失败1.605481秒、开发修正/隔离及人工恢复0.122019秒另列，不冒充全流程一次成功或总计30秒。只修改26份指定Silver并追加获批事件/运行，Tushare请求、Prod访问、sensor状态/分区修改均0；未全湖复查，不重刷其他代码或日期。准确最终报告为`/Volumes/datasource/data_lake_staging/etf_daily/operation_id=21d8bb72f606be1b26f1b1526ab37c6c795d17c988038c7ff16d1f21a2dbebdd/silver_etf_adj_factor/final-audit.json`，实值与各产物指纹保存在[本轮执行摘要](/private/tmp/etf_completion_formal_execution_20261023.json)的`final_report`、`events_summary`及`artifacts`，总体`status=complete`。本任务已完成，不保留额外补齐/检查为待执行动作；首次失败及恢复历史继续保留。

**独立复核及收尾：** 完整正式报告已由独立子代理`review_run_gap`复核，各阶段、固定范围、原行0改删、26新物化/26成功run/156结果、失败保留和最终29日验收均对账通过。维护storage已关闭，进程exit code为0，临时operator已删除；摘要`maintenance_cleanup`记录`storage_closed=true`、`process_exit_code=0`、`operator_removed=true`，仅保留摘要及现有staging Plan/报告/checkpoint，不留下执行服务。两份本次源码Ruff/check/format通过；测试最后仅3行格式换行，AST一致，原8项测试证据有效，CodeGraph已同步到当前源码。该收尾不新增正式查询、补数或运行，不清理其他任务文件。

## 12. Readiness

### 12.1 状态模型

`defs/asset_guards/etf_daily_lake_readiness.py` 定义：

```python
@dataclass(frozen=True, slots=True)
class EtfDailyPartitionReadiness:
    asset_key: str
    trade_date: str
    ready: bool
    materialized: bool
    file_exists: bool
    checks_passed: bool
    reason_code: str
    row_count: int | None
    content_hash: str | None

@dataclass(frozen=True, slots=True)
class EtfDailyBatchReadiness:
    asset_key: str
    statuses: tuple[EtfDailyPartitionReadiness, ...]
    materialization_query_count: int
    elapsed_ms: int
```

### 12.2 批量算法

输入最多10个日期，一次完成。普通文件使用以下物理审计；符合§11.8的未改动补值文件另核对原验收。§11.9开发/隔离验收见§11.9.14，正式完成结果见§11.9.18；完成指定追加的文件必须先核对原有行和新增行，再判断ready，不能把整份文件套回旧指纹或调用补值解析器。本次维护最后验收及必要续查按§11.9.12显式传入已核验Basic，每批独立连接seed，缺失即停；日常默认行为不变：

1. 对目标 asset 一次批量读取这些 partition 的最新 materialization evidence；禁止每日期一次 event 查询。
2. 用一个 DuckDB 连接检查目标文件存在性、schema、日期、主键和数据集 blocking 规则。
3. 要求 materialization URI、row count、content hash 与物理文件一致。
4. 已有 materialization/文件但 blocking 规则失败，返回 `materialized_check_failed`，Sensor 不得自动覆盖。
5. 日线 coverage WARN 不参与 `ready`；因子复用 `audit_etf_daily_basic_coverage`，其 `error_codes` 必须计入失败，不能计算时 fail-closed。只使用 materialization 已冻结的 Basic，不在 readiness 改绑此刻最新版本。

Raw Sensor 每 tick 只加载目标 Raw；Silver Sensor 加载同分区 Raw 与目标 Silver。每个 asset 最多一次 lineage 查询，禁止加载完整历史 check event。

---

## 13. Source publication probe

`defs/asset_guards/etf_daily_source_probe.py` 只判断“当天已经开始发布”，不判断完整覆盖。

```python
@dataclass(frozen=True, slots=True)
class EtfDailySourcePublication:
    api_name: str
    trade_date: str
    ready: bool
    reason_code: str
    row_count: int
    observed_columns: tuple[str, ...]
    elapsed_ms: float

def probe_fund_daily_publication(tushare, trade_date): ...
def probe_fund_adj_publication(tushare, trade_date): ...
```

各自只调用 request builder 的 `offset=0` 一次，并验证返回非空、columns 精确、页内 key 非空唯一、所有 `trade_date` 等于目标日。

它不请求第二页、不写文件、不比较 Basic coverage，也不把 `fund_adj` 的满 2,000 行第一页当完整分区。异常转为 fail-closed status，下一次 Sensor tick 可以重新探测。

---

## 14. Jobs

四个 Job 都采用：

```python
dg.define_asset_job(
    name=...,
    selection=(
        dg.AssetSelection.assets(target_asset)
        | dg.AssetSelection.checks_for_assets(target_asset)
    ),
    partitions_def=cn_a_etf_mins_trade_days,
    executor_def=dg.in_process_executor,
)
```

每个 Job 只选一个 asset 与其 checks。Raw Job 不包含 Silver；Silver Job 不重新 materialize Raw/Basic。Job 文件禁止调用 writer、source probe、DuckDB 或 path helper。

---

## 15. Sensors

### 15.1 窗口与公共 evaluator

输入时间先归一化为 `Asia/Shanghai`；日常窗口判断为 `local_time >= run_start`，基金日线 Raw 和 ETF 日线 Silver 从 19:00 开始，基金复权因子 Raw 和 ETF 复权因子 Silver 从 21:00 开始。当日交易日进入最近 10 日窗口使用同一时间。窗口开始前直接 skip，且 DuckDB/Tushare 调用数都必须是 0。

`etf_daily_sensor.py` 可以用私有 frozen spec 共享流程，但保留四个公开 evaluator 和四个 Definition，便于独立测试与 UI 识别。

Raw evaluator：

```text
对应窗口开始前 skip
-> 从交易日历加载最近 10 个 expected ETF 行情日期
-> 校验这些日期已注册到共享 partition set
-> 批量检查目标 Raw readiness
-> all ready: skip
-> 现有文件/check 失败: fail-closed skip
-> 选最早缺失日期
-> offset=0 publication probe
-> 未发布: skip，不产生 run key
-> 已发布: 返回一个 RunRequest
```

Silver evaluator：

```text
对应窗口开始前 skip
-> 同一最近 10 日窗口与注册状态
-> 批量检查 Raw + Silver
-> 最早日期 Raw 不 ready: stop，不越过
-> Silver 已有坏文件: stop
-> 选择最早 Silver 缺失日期
-> select_latest_etf_basic_snapshot_reference(now.date)
-> Basic 不 ready: fail-closed skip
-> 返回一个 RunRequest
```

Silver Sensor 只用 selector 预防无效 run；Silver asset 运行开始时仍再次选择最新 Basic，保护 Launchpad/CLI 手工运行。两次调用间如 Basic 更新，asset 使用执行开始时的新 latest 并记录 metadata，不能回退旧版。

### 15.2 Run key

```python
build_asset_update_run_key(
    subject=JOB_NAME,
    unit_id=f"{trade_date}:{ETF_DAILY_AUTOMATION_CONTRACT_REVISION}",
)
```

publication probe 先于 run key，避免“尚未发布”的失败 run 永久占用当日稳定 key。Job 真正失败后由运营在 Dagster Run 页面人工 retry；Sensor 不创建第二个同语义 run key。

### 15.3 Cursor 与 Definition 属性

统一 `build_sensor_cursor(...)` 和 `build_cursor_details(...)`。details 只放 sensor/job/asset family/partition set、reason、blocked component、summary、next action、最早缺口、Raw/Silver/Basic/publication 摘要、window limit、contract revision、查询次数和耗时。

四个 Sensor 均：

```text
default_status = STOPPED
minimum_interval_seconds = 600
role = ASSET_UPDATE
domain = QUOTE_DATA
target_layer = RAW / SILVER
```

Raw required resources 为 `lake_root, duckdb, tushare`；Silver 为 `lake_root, duckdb`。现有 `etf_mins_trade_day_sensor` 继续唯一注册共享日期，新需求不增加分区 Sensor。

---

## 16. Direct Lake Bootstrap

### 16.1 CLI 与阶段

唯一入口：

```bash
uv run python -m orchestrator.defs.bootstrap.etf_daily_bootstrap_cli <command> ...
```

命令固定为：

```text
raw-plan
bounded-sample
raw-apply
raw-audit
silver-plan
silver-apply
physical-post-audit
events-plan
events-apply
events-post-audit
```

正式命令显式传 plan/report/checkpoint 绝对路径与阶段确认参数。确认参数只防误操作，不改变业务合同。Raw Plan、Raw apply、Silver Plan、Silver apply、events apply 分别审批。

### 16.2 Raw Plan 与 Silver Plan payload

```python
@dataclass(frozen=True, slots=True)
class EtfDailyBootstrapSourceContract:
    api_name: Literal["fund_daily", "fund_adj"]
    fields: tuple[str, ...]
    page_limit: int
    request_policy_hash: str


@dataclass(frozen=True, slots=True)
class EtfDailyBootstrapTarget:
    asset_key: str
    trade_date: str
    target_path: str
    observed_state: Literal[
        "missing", "existing_structurally_ready", "existing_invalid"
    ]
    observed_row_count: int | None
    observed_content_hash: str | None
    observed_size_bytes: int | None


@dataclass(frozen=True, slots=True)
class EtfDailyRawManifestEntry:
    asset_key: Literal["raw_tushare_fund_daily", "raw_tushare_fund_adj"]
    trade_date: str
    target_path: str
    row_count: int
    content_hash: str
    size_bytes: int


@dataclass(frozen=True, slots=True)
class EtfDailyRawBootstrapPlan:
    schema_version: str
    operation_id: str
    created_at: str
    code_revision: str
    contract_revision: str
    watermark: str
    trade_dates: tuple[str, ...]
    trade_dates_hash: str
    source_contracts: tuple[EtfDailyBootstrapSourceContract, ...]
    raw_targets: tuple[EtfDailyBootstrapTarget, ...]
    estimated_new_bytes: int
    required_free_bytes: int
    observed_free_bytes: int
    raw_plan_hash: str


@dataclass(frozen=True, slots=True)
class EtfDailySilverBootstrapPlan:
    schema_version: str
    operation_id: str
    created_at: str
    code_revision: str
    contract_revision: str
    parent_raw_plan_hash: str
    raw_manifest: tuple[EtfDailyRawManifestEntry, ...]
    raw_manifest_hash: str
    coverage_policy_revision: str
    basic_reference: EtfBasicSilverSnapshotReference
    silver_targets: tuple[EtfDailyBootstrapTarget, ...]
    estimated_new_bytes: int
    required_free_bytes: int
    observed_free_bytes: int
    silver_plan_hash: str
```

日期只来自正式 Dagster instance 的 `cn_a_etf_mins_trade_days`，过滤 `>=2025-01-01` 且 `<=max(registered)` 后排序。空集合、重复、非法日期或水位漂移都失败。

Raw Plan 中每个 Raw `asset + trade_date` 目标只记录 `missing / existing_structurally_ready / existing_invalid`。Raw Plan 不调用全历史 Tushare，因此不能提前写“内容等价”；等价在 Raw apply 拉到候选后判断。Raw Plan payload 中不得出现 Basic reference 或 Silver 目标。

Raw 全量完成、Raw audit 通过且 `fund_adj` coverage review 关闭后才允许生成 Silver Plan。`raw_manifest` 必须逐项冻结两个 Raw asset 的日期、正式路径、行数和内容 hash；Silver Plan 同时冻结该 manifest 的 hash、已确认的 coverage policy revision、生成时 latest ready Basic reference，以及两个 Silver asset 的目标状态。Silver Plan 不重新请求 Tushare。

两个 plan hash 都对去掉自身 hash 字段后的规范化 JSON 做 SHA-256。Raw apply 只接受 Raw Plan；Silver apply 只接受 Silver Plan，并验证 `parent_raw_plan_hash` 和 `raw_manifest_hash`。Basic 漂移只作废 Silver Plan，不能作废、删除或重写已经完成的 Raw。

#### 16.2.1 历史入口 Basic 新鲜度修正（2026-09-04 已批准）

`etf_daily_bootstrap_cli._latest_basic` 不再把执行自然日直接当作必须更新日期。继续使用 `etf_mins.etf_sensor_window_is_open` 的上海时间 21:00 边界：

1. 21:00 前，最新 Raw Basic 的真实观测日期必须在昨日与今日之间；21:00 起必须为今日。未来时刻、缺失/非法/无时区观测时间或过旧版本一律停止。Basic 本身每天运行，因此这里不引入交易日历或新配置项。
2. 只以 `fetch_materializations(..., limit=1)` 读取最新 Raw 的观测日期。随后以该日期同时作为 `eligibility_as_of` 和 `required_freshness_date` 调用原 selector；原 selector、日常 asset/sensor、ETF 分钟链不改。
3. 原 selector 继续验证最新 Raw/Silver 的 blocking checks、物理文件、内容 hash、URI 和两层绑定。不得遇错再尝试昨日、不得向历史搜索 ready 版本；返回 reference 的 Raw hash/观测时间必须仍与首次读取一致，否则停止。
4. reference 的资格日期与快照观测日期绑定，单纯跨零点不会改变 fingerprint；真正更新 Basic 后仍按原 fingerprint 漂移门禁停止 Silver apply。行情分区筛选继续按 `list_date <= trade_date`，不变更历史资格 SQL。
5. 适用于现有四个 Basic 消费入口：bounded sample、Raw audit、Silver Plan、Silver apply；Raw Plan/apply 仍不依赖 Basic。不给 CLI 新增手填日期、忽略新鲜度或自动刷新参数。

本轮执行与性能约束：

| 项目 | 上限、验证与读写边界 |
| --- | --- |
| Basic 读取 | 每次选择比原流程增加 1 次 `limit=1` 的 Raw materialization 读取；原 selector 的 2 次 materialization 和各 check 最新一条查询不变，无历史深扫 |
| Raw 复验 | 原 406 日、812 文件、1,460,629 行、约 30 MB，按资产/年 4 组聚合；沿用 44 次 SQL 的 Raw audit 与 20 次 SQL 的 manifest 复验模型，预计秒级；超过 60 秒停止检查读取模型 |
| 写入和配额 | 源请求 0，正式 Lake 文件写入 0，Dagster event/分区/sensor 写入 0；只生成 `/private/tmp` 下不可变审计报告和 Silver Plan，沿用 2.5 倍磁盘空间检查 |
| 正反例 | 早晨/跨零点/20:59:59 使用昨晚版本；当天提前更新使用最新版本；21:00 旧版拒绝；缺时间/无时区/未来/过旧/最新检查失败/两层不一致/选择期间变化拒绝；不回退、不改文件，旧的日常当天门禁仍有效 |

先通过隔离测试，再正式只读复验，生成原日期范围的 Silver Plan 后停止。此阶段不授权 Silver apply 或 Basic 更新。

验收结果：2026-09-04 新增的 20 个历史新鲜度场景及 ETF 日线/Basic/分钟 sensor/静态门禁合计 372 项通过；Ruff、Definitions 加载、文档检查通过。正式 Raw 复验 1,327.492 ms，Basic 仍为 9 月 3 日晚的最新合格版本，原 manifest 未变。08:50 已生成 406 日、812 个全新目标的 Silver Plan，hash 为 `2e0224254061157d86e9eb470a60a42522be9c0b45740fd4b284cecbecc69f95`；读回验证通过，未执行 Silver apply。完整证据与数量见技术方案 §13 P6。

### 16.3 空间与 bounded sample

按 P0 文件大小基线估算 Raw，Silver 不高于 Raw，并计入 manifest/report/checkpoint：

```text
required_free_bytes = ceil(estimated_new_bytes * 2.5)
```

空间不足直接拒绝，不降低系数、不换不同文件系统 staging、不引入 Kopia。

`bounded-sample` 只允许 Raw Plan 的首、中、尾最多 3 个日期；先生成两个 Raw 候选，再使用一次隔离冻结的 latest Basic 生成两个 Silver 候选，每日期最多四个候选。输出到 operation staging，不提升正式 Lake、不写 event。验证请求、行数、Basic、schema、文件大小、耗时、RSS、spill、`change` 和 `discount_rate`。样本用 Basic 只是验证 Silver 编码路径，不能写回 Raw Plan，也不能成为正式 Silver apply 的 reference。

### 16.4 Checkpoint

```python
@dataclass(frozen=True, slots=True)
class EtfDailyBootstrapCheckpointEntry:
    phase_plan_hash: str
    phase: Literal["raw", "silver", "events"]
    asset_key: str
    trade_date: str
    target_path: str
    content_hash: str
    row_count: int
    write_mode: str
    completed_at: str
```

checkpoint 使用同目录临时文件 + `os.replace()` 原子更新。每完成一个文件立即落盘；20 日 batch 不是事务。Raw entry 的 `phase_plan_hash` 必须等于 Raw Plan hash，Silver entry 必须等于 Silver Plan hash，events entry 必须等于 event plan hash。续跑逐条核验正式文件 schema/hash/row count，不能只信 checkpoint 文本。

事件阶段仍使用同一个 checkpoint 结构。materialization 的 `target_path` 写为 `dagster://materialization/<asset>`；check 的 `target_path` 写为 `dagster://asset-check/<asset>/<check>`，从而在不增加临时字段的前提下区分同一资产、同一日期的多个 blocking checks。

### 16.5 Raw apply 与 audit

- 每批最多 20 日，日期升序；同日先 `fund_daily` 后 `fund_adj`。
- 每个文件调用与日常 asset 相同的公开 Raw writer。
- 单分区失败立即停止；已完成文件/checkpoint 保留。
- Raw apply 不选择 Basic、不写 Silver、不发 event。
- Raw apply preflight 只验证 Raw Plan、冻结日期、Raw 目标状态和空间；Basic 更新、失败或缺失均不得阻断。

Raw audit 用一次或少量 DuckDB 扫描完成日期矩阵、文件/行数/schema/key/date/hash、source/write 守恒、日线/因子质量观察。随后用 review 时 latest ready Basic 计算每日 expected/present/missing/extra；这份 Basic 只服务 coverage 观察，不追溯绑定 Raw，也不改变 Raw 审计结论。报告明确两个 Raw 不要求同代码集合。

批量读取实现固定如下（2026-09-03 修正）：

1. `bootstrap/etf_daily_raw_batch_audit.py` 按 `asset + year` 组织冻结文件清单；Python 只遍历文件路径与分区级汇总，不处理业务明细。
2. 每组先用一次 `parquet_schema` 检查所有文件的字段名、顺序和类型，再用一次 `read_parquet(..., hive_partitioning=false)` 将明细装入连接内临时表；缺文件、坏 schema、空分区、空/重复主键、日期错位继续阻断，不允许批量类型合并掩盖坏文件。
3. 按文件归组计算行数、主键、日期、内容 hash；hash 与单文件 writer 共用同一 SQL 表达式，不改变既有 checkpoint/manifest identity。
4. Raw audit 复用该组扫描结果生成 manifest 和结构证据，并在同一临时表上完成质量与 Basic coverage profile。数值规则与正式单分区检查共用纯 SQL predicates；失败样本每分区最多 20 条。
5. `build_raw_manifest` 使用同一个批量入口但不读取 Basic、不计算质量/coverage；因此 Raw audit、Silver Plan 与 Silver apply 的 Raw manifest 重验不会恢复逐文件深扫。日常 writer/check/sensor 不改变读取模型。
6. 报告记录 batch 数、Raw 文件数/行数/字节、批量 SQL 次数、明细载入次数、耗时及批次结束时临时文件占用。隔离测试对照单文件结果，并证明同年日期从 2 增至 20 时查询次数不增长；跨年只按组数增长。

本次正式范围为 406 日、812 个 Raw 文件、1,460,629 行、30,053,205 bytes，形成 4 组；历史审计不调用 Tushare、不写 Lake/事件，只输出审计报告。复用统一 DuckDB 连接及其内存/spill 配置，每组结束释放临时表。先验证隔离样本与查询次数，再运行正式只读审计；出现错误即停，不降级检查、不重拉 Raw。

本次性能与验收对账：

| 项目 | 执行口径与结果 |
| --- | --- |
| 读取量 | 2 个资产 × 2 年，共 812 文件、1,460,629 行；每组一次 footer schema 检查、一次 Raw 明细载入 |
| SQL 上限模型 | 每组结构审计 5 次；带质量/coverage 为 11 次（含临时表清理），本次共 44 次，不含独立 Basic reference 验证查询 |
| 计算与内存 | 在 DuckDB 临时表上聚合、join、按文件算 hash；Python 只接收分区汇总与每分区至多 20 条样本，每组结束释放临时表 |
| 写入与配额 | Tushare 请求 0、Lake 写入 0、Dagster 事件 0；只写 `/private/tmp` 下不可变报告，无业务事务或文件提升 |
| 真实性能 | 核心审计 1,296.8 ms；4 组均在批次结束时观测到临时文件占用 0（不是过程 spill 峰值证明） |
| 拒绝策略 | 缺文件/坏 schema/key/date/空分区立即停止；checkpoint hash/行数漂移不通过；不得跳过坏文件或改变数值规则；本次未触发 |
| 隔离门禁 | 同年 2 日与 20 日查询次数相同；异常第二文件、hash 金样本、单文件语义对照、每日期样本上限、manifest 不重复扫描均有测试；ETF 定向及静态门禁共 264 passed |

2026-09-03 全区间审计结果：结构与 checkpoint 差异均为 0，两个 Raw 数据集的已定义数值异常计数均为 0；`fund_adj` 406 日 coverage 缺失为 0，`fund_daily` 166 日共 310 个代码/日期缺口，维持 WARN。2026-09-04 管理员据此确认因子 coverage 升级 blocking；执行报告和当前停止点见技术方案 §13 P6。审计通过不自动授权 Silver apply 或事件阶段。

coverage review 已关闭，Silver Plan 必须使用 `fund_daily_warn__fund_adj_blocking_v2`；旧 WARN policy Plan 拒绝。正式历史入口按 §16.2.1 要求最新 Basic 在更新窗口内合格；过期或检查失败时停止，不触发 Basic 更新、不回退、不伪造观测日期。以合格的最新 Basic 只读复验 coverage，再生成原 406 日的 Plan，不重拉 Raw。

### 16.6 Silver apply 与物理对账

- 启动时验证 Silver Plan、父 Raw Plan hash 和 Raw manifest；重新选择 latest ready Basic，要求 fingerprint 等于 Silver Plan；变化只作废旧 Silver Plan。
- 每批最多 20 日，每文件调用同一 Silver writer。
- 每份结果记录同一 Basic reference。
- conflict、Raw manifest 漂移、Basic 漂移或 coverage policy revision 不一致立即停止。

Physical post-audit 要求四资产日期集合等于 frozen list、文件数为 `4 * date_count`、无多余日期/文件、schema/keys/date/hash/Silver parity 全通过、候选目录无未解释残留。因子 coverage 的 error_codes 计入分区失败；日线同类差异只保留 coverage_warning。报告逐 Silver 文件记录 `coverage_error_codes`、`missing_expected_code_count`、`silver_extra_code_count`，并明确 `dagster_events_written=0`。

最终物理验收批量实现（2026-09-04 补齐）：

1. `run_physical_post_audit` 按现有 `etf_daily_raw_batches` 分成数据集/年度组，调用 `etf_daily_physical_batch_audit.audit_etf_daily_physical_batch`；删除逐日期 `_audit_pair` 路径。文件集合、checkpoint、staging 残留检查仍在外层，最终仍输出每个文件的证据，不把组级通过当成文件级证明。
2. 每组先复用 §16.5 的 Raw 结构/hash 批量检查（5 次 SQL），再用一次 `parquet_schema` 检查每份 Silver 的字段顺序和物理类型。禁止 `union_by_name` 或 Hive 自动补字段掩盖坏文件。
3. 将该组 Raw 与 Silver 各批量载入一份连接内临时表，保留由文件路径确定的分区日期。复用 writer 的分类 SQL、Silver hash 表达式和数值谓词；按文件分区聚合行数、主键、日期、hash、筛选失败和数值失败。Raw 仍保存全部事实，不受 Basic 筛选。
4. 批量计算 Raw 的选入数、拒绝数及各拒绝原因；以同一冻结 Basic 生成预期 Silver，针对“文件分区日期＋全部源字段”做双向 `EXCEPT ALL`，保留重复行敏感性，不能用总行数或主键集合代替逐值对账，也不能让错误日期文件相互抵消。
5. coverage 从冻结日期表展开 Basic 的预期代码，再与各文件实际 Silver 代码做差集；即使 Silver 文件为零行，也必须保留该日期的缺码判断。因子缺码/多余代码阻断，日线同类差异告警。筛选、数值、parity 等错误仍阻断；不修值、不改正式文件。
6. 每组固定 15 次 SQL（含结构、聚合、临时表清理和临时文件占用查询），其中 Raw 两次明细载入、Silver 一次：第一次 Raw 复用结构检查，第二次生成预期 Silver，不另造通用缓存框架。本次 406 日、812 个 Raw 文件约 30 MB、812 个 Silver 文件预计约 30 MB 以内，4 组共 60 次 SQL；独立 Basic reference 验证不计入此预算。无源请求、无 Lake/事件写入，只输出报告；复用统一 DuckDB 内存/spill 配置，逐组释放临时表，Python 只接收分区级摘要。
7. 报告增加批次数、SQL 次数、Raw/Silver 明细载入次数、文件数/字节、耗时、批次结束时临时文件占用（不冒充峰值）。隔离测试逐项对照单文件检查；同年 2 日和 20 日查询次数必须一致，并覆盖坏的第二文件、同键改值、重复键、错位日期、零行 Silver 和因子/日线不同的 coverage 结论。通过后再执行已批准的正式 Silver apply 和该只读验收；事件与 Sensor 仍需后续独立授权。

### 16.7 Events

`events-plan` 读取已通过且 hash 有效的物理报告，复用其中逐文件证据，不再重扫正式 Parquet；只读 Dagster instance，冻结四资产 materialization 缺口、最近 20 日 blocking check 缺口、已有事件 identity、active run 探测和 event plan hash。活动任务探测 `limit=1`，只表示有无活动任务，不是完整活动任务总量。

因子每日期包含六个 blocking check，coverage 只注册一次；最近 20 日全新事件上限为 `20 * (3 + 3 + 5 + 6) = 340` 个 check event。生成事件 Plan 必须拒绝旧 WARN policy，以及缺少明确 coverage 零缺口证据或因子 coverage 失败的物理报告，不能仅相信总 `passed=true`。

`events-apply` 要求 active run 为 0；materialization 全日期补齐，checks 只补最近 20 日，逐事件 checkpoint。已有等价事件跳过，非等价停止。事件阶段不改 Lake、不注册新分区、不启用 Sensor。

2026-09-04 11:10 正式只读验收：`events-plan.json` 已生成，hash 为 `fedd011810a665eec5e0c9e3be26f9fdae691251c5231c51800ad8fbe331536a`，沿用原 operation、Silver Plan 和物理报告。待补 1,624 条 materialization、340 条 blocking check，已有与冲突均为 0，活动任务探测为 0，`should_stop=false`。Check 日期为 `2026-08-07..2026-09-03` 共 20 日；分资产数量为 60/60/100/120。代码模型为 4 + 17 + 1 次有界批量 API 读取，实际 CLI 总耗时 1.51 秒；没有源请求、Parquet 深扫或正式写入。10 项事件模块隔离测试和 Plan hash/范围读回校验通过。该时点仅完成 Plan；正式写入结果见下段，不得把 Plan 本身当作已完成登记的证据。

2026-09-04 17:54 获批执行验收：原 Plan 的 1,624 条 materialization 和 340 条 blocking check 全部新增完成，CLI 耗时 137.15 秒；逐事件 checkpoint 共 1,964 条。`events-post-audit` 按资产/check 集合读回核对，失败 0，CLI 耗时 1.87 秒。再抽查 `2026-08-07/2026-08-20/2026-09-03` 三日、四资产，共 12 个分区全部 ready；正式 readiness helper 合计 4 次 materialization 查询，核心耗时 1,282.948 ms。10 项事件隔离测试再次通过，包含临时 Dagster instance 的两日写入/重放/验收；没有重新同步源数据、改湖文件、注册日期或启用 Sensor。执行报告、聚合验收、抽样验收及其 hash 统一记录在技术方案 §13 P6。该时点只完成历史补录，不替代日常验收；当晚另行获批的 Sensor 启用、首日验收及结案决定见 §19 P6。

---

## 17. 日志与人类可读说明

每个 asset 至少输出：

```text
source_fetch_started / silver_build_started
source_pages_completed / silver_classification_completed
candidate_validated
partition_promoted_or_reused
```

禁止每行日志。异常文字先给结论，再给分区、数量、路径、差异和下一步。Asset、Job、Sensor、Check description 必须说人话，不能只拼变量名或阶段编号。

---

## 18. 测试设计

### 18.1 新增测试文件

```text
tests/test_etf_daily_contracts.py
tests/test_etf_daily_paths.py
tests/test_etf_daily_catalog.py
tests/test_etf_daily_raw_writer.py
tests/test_etf_daily_silver_writer.py
tests/test_etf_daily_raw_checks.py
tests/test_etf_daily_silver_checks.py
tests/test_etf_daily_lake_readiness.py
tests/test_etf_daily_source_probe.py
tests/test_etf_daily_jobs.py
tests/test_etf_daily_sensors.py
tests/test_etf_daily_bootstrap.py
tests/test_etf_daily_raw_batch_audit.py
tests/test_etf_daily_physical_batch_audit.py
tests/test_etf_daily_bootstrap_events.py
tests/test_etf_daily_definitions.py
```

### 18.2 合同正反例

- 合法/非法日期，offset 非整数、负数、非 limit 倍数；
- request params/fields 精确，无 `ts_code/start_date/end_date`；
- `fund_daily` 11 字段且 `change` 保留；新范围静态扫描无 `change_amount`；
- `fund_adj` 4 字段且显式 `discount_rate`；
- Raw/Silver 只有 `trade_date` 类型不同；
- 四个 path 正确，旧 Lake Root、Kopia、路径穿越被拒绝；
- Catalog/Definition/schema/path/check/job/sensor 名全量对账。

### 18.3 Raw writer

- 一页短页、新文件写入；
- `fund_adj` 两页 `2000 + short` 合并，跨页 key 唯一；
- `158008.OF` 原样进入 Raw；
- columns 漂移、错误日期、空 key、跨页重复、零行、request budget exceeded 均不提升；
- target 等价复用且 mtime 不变；冲突停止且正式内容不变；
- staging 与 Lake 不同文件系统时拒绝；异常不删其他正式文件。

分页预算测试不构造 10,000/20,000 行 fake 页面：通用满页/预算语义由现有 `test_tushare_request_policy.py` 负责；本文件模拟 `BoundedPageRequestResult(ready=False, budget_exceeded=True)`，证明 writer 不提升。

### 18.4 Silver writer

- `.SH/.SZ` + exchange + L + `list_date<=trade_date` 正向；
- `.OF`、Basic absent、exchange mismatch、D/P、null list_date、晚于分区分别得到固定 reason；
- `selected + rejected = raw`；
- 所有数值逐项等于 Raw，只转换日期；
- `change` 保留，`change_amount` 不存在；
- `discount_rate` 的 null、负数和 9940.7 原样保留；
- Basic path/hash/fingerprint 漂移失败，最新失败不回退旧版本；
- 旧 Basic 产物与新候选冲突时不覆盖。

### 18.5 Checks

每个 check 至少一组通过和一组单一失败 fixture。公式 expected 写字面量，不调用被测 helper 生成：

- 日线价格 null/NaN/inf/非正、OHLC、负 vol/amount、change/pct 边界；
- adj_factor null/NaN/inf/0/负数；
- discount_rate null/负数/极端有限值通过，NaN/inf 失败；
- 日线缺码 check 返回 `passed=False/severity=WARN`，但不阻断 readiness；因子缺码为 `passed=False/severity=ERROR`，且 readiness 和历史物理验收失败。完整因子和 Raw 额外代码为正例；覆盖不能计算必须失败。检查不改写任何数据文件。

### 18.6 Sensor/readiness

- 日线 18:59:59、复权因子 20:59:59 均跳过且 DuckDB/Tushare 访问为 0；各自在 19:00:00 和 21:00:00 进入评估；
- 最近 10 日、最早缺口、all ready、分区未注册；
- existing bad file 阻断且不发 run；
- publication 未发布时无 run key，下个 tick 可再 probe；
- probe 只 1 请求，Raw job 才做完整分页；
- Silver Raw 未 ready 不越过，最新 Basic 失败 fail-closed；
- 每 tick 最多一个 RunRequest，稳定 run key 正确；
- cursor reason/blocked component/summary/next action 和长度预算；
- batch lineage 查询 Raw ≤1、Silver ≤2，不随 10 日线性增长。

### 18.7 Bootstrap 与静态门禁

- Raw Plan 只读，从共享分区过滤 2025+ 并冻结动态水位、Raw 目标路径和空间，不含 Basic/Silver 目标；
- Raw Plan/date hash、Raw 目标路径、空间 2.5 倍；
- Raw Plan 不调用全历史 Tushare、不提前标等价；
- Silver Plan 只在 Raw audit 和 coverage review 关闭后生成，冻结父 Raw Plan、Raw manifest、coverage policy、Basic fingerprint、Silver 目标和空间；
- Basic 或 Raw manifest 漂移只作废 Silver Plan，不回滚 Raw；
- bounded sample 最多 3 日且不提升、不发 event；
- 20 日 batch、按阶段 plan hash 的逐文件 checkpoint、停止/续跑、文件漂移；
- Raw/Silver/events 权限边界；fund_adj policy 未 review 时 Silver 拒绝；
- materialization 全量、checks 最近 20 日；事件失败不回滚 Lake。

扩展 static gates：新 assets 全在 Catalog；schema/path/checks 对账；无直接 `duckdb.connect()`、旧 Lake Root、Kopia、Prod DB、`_fetch_all_pages`、`change_amount`；Sensors 默认 STOPPED；Raw 不 import ETF Basic；Job 文件不含 Tushare/DuckDB/SQL/path；Definitions 加载 4 assets、18 checks、4 jobs、4 sensors且无同名冲突。

---

## 19. 开发与验证顺序

### P1：纯合同与共享结构

状态：已完成（2026-09-02）。

先写 run contract、schema、path、PartitionModel、中文名与静态测试；不增加 active Catalog entry，也不创建 contract-only 临时例外。

### P2：Raw

状态：已完成（2026-09-02）。隔离 fake/临时目录测试和 `2026-09-01` 两接口最小真实样本均通过；真实样本仅写 `/private/tmp`，未写正式 Lake 或 Dagster event。验收证据见 `dagster-etf-daily-data-onboarding-p2-real-sample-2026-09-02.md`。

先 writer/audit，再把 Raw Catalog entries、assets、checks、jobs 同一切片落地，最后 source probe。隔离 fake 通过后，另行申请最多一个日期、两个接口的真实临时目录验证，不写正式 Lake。

### P3：Silver

状态：已完成（2026-09-02）。仅以固定 ETF Basic fixture 和临时目录完成纯分类、DuckDB SQL、候选提升、资产检查与 Definitions 装载验证；未读取 Tushare、写正式 Lake 或补 Dagster event。

先纯分类和 SQL fixture，再把 Silver Catalog entries、writer、checks、assets、jobs 同一切片落地。固定 Basic fixture 下 source parity 为零，`change`/`discount_rate` 门禁通过。

### P4：Readiness 与 Sensor

开发状态：已完成（2026-09-02）；当时尚未授权启用，正式启用与结案见 P6。先通过最多 10 日的批量 readiness 性能测试，再落四个 evaluator 和四个默认 `STOPPED` 的 Definition。Raw 每个资产最多一次 materialization 查询，Silver 合计最多两次；已有坏文件或坏证据 fail-closed，P4 初版 Coverage WARN 不阻断。隔离测试覆盖 20:59:59 零访问、21:00 入窗、最近 10 日、最早缺口、已有坏文件、发布未就绪、latest-only Basic、稳定 run key、紧凑 cursor、查询预算和 Definitions 自动发现。正常交易日 21:00 后的源端只读发布复验是启用门禁；未经授权不启用。

上述为 P4 初版验收记录；当前因子 coverage 已按 §11.6 升级为阻断，只有日线 coverage 保持 WARN。9 月 3 日 22:29 与 9 月 4 日 21:15 的源端非空复验均通过（详见技术方案 §3.4）；四个 Sensor 已于 9 月 4 日晚单独获批启用。这些实测时点仍不代表每天 21:00 准点发布，日常 publication probe 继续保留。

### P5：Bootstrap 工具

状态：已完成（2026-09-03）。

已按 raw-plan -> bounded-sample -> raw-apply -> raw-audit（包含 profile）-> silver-plan -> silver-apply -> physical-post-audit -> events-plan -> events-apply -> events-post-audit 落地五个 Bootstrap 模块和独立 CLI。隔离 fake/临时目录验证最多 3 日；没有请求真实 Tushare、写正式 Lake、写正式 Dagster instance 或运行全量。

隔离验收覆盖：Raw 中途停止后从逐文件 checkpoint 续跑、文件已原子提升但 checkpoint 尚未落盘时通过公开 writer 重新证明等价后续跑、未完成目标与水位漂移 fail-closed、Raw audit 与 manifest 闭合、coverage review/policy 门禁、Silver Basic fingerprint 漂移拒绝、四资产物理对账、20 日 batch 调度上限、全日期 materialization、最近 20 日 blocking checks、已有等价事件复用、active run/内容冲突停止、事件重放与 post-audit。bounded sample 同时记录请求/行数、耗时、峰值 RSS、DuckDB spill、文件大小以及 `change`/`discount_rate` 字段门禁。

### P6：正式执行

状态：已结案（2026-09-04，管理员确认）。

历史建设已完成正式 Raw Plan、三日隔离样本、812 个 Raw 文件入湖、全区间批量审计、正式 Silver Plan、812 个 Silver 文件入湖及最终物理验收。2026-09-04 coverage 已拍板：因子阻断、日线告警；代码与验收要求见 §11.6。历史入口新鲜度与最终批量验收分别按 §16.2.1、§16.6 修正并通过回归。历史日线 Silver 为 539,226 行，因子为 539,536 行；物理验收 4 组、60 次 SQL、核心耗时 2,953.390 ms，1,624 个文件及 checkpoint 全部对账通过。因子缺码 0，日线 166 日共 310 个代码/日期缺口仍 WARN。当时选定的 398 项定向/静态测试、Ruff、Definitions 和文档完整性检查通过，但该测试集合未包含 `test_asset_governance_contracts.py` 与 `test_asset_check_incremental_governance.py`，因此不能证明资产治理登记已闭环。随后 §16.7 的事件 Plan、1,964 条正式事件补录、聚合写后验收和三日历史 readiness 抽样均完成，历史数据与登记记录已闭环。

日常启用与验收已完成：21:15 发布预检和最新 Basic 检查通过，共享分区已到 `2026-09-04`；管理员批准后，21:18:53 开启两个 Raw Sensor，Raw 成功后于 21:19:29 开启两个 Silver Sensor。四个正式 run 均由对应 Sensor 触发且成功，日线/因子 Raw 分别新增 2,114 / 2,145 行，两个 Silver 各 1,650 行。仅新增当天 4 个文件，未重跑或覆盖历史；日线 1 页、因子 2 页，无重试，各 run 耗时 1.165—1.980 秒。21:21 读回验收确认四个文件 ready、18 项 check 全部 passed（17 blocking、1 WARN 级检查）、当天两个 Silver 缺码均为 0；验收耗时 923.840 ms，四个 Sensor 均为 `RUNNING`。完整 run ID、筛除原因、报告路径和 hash 统一记录在技术方案 §13 P6。

管理员在首日验收后明确要求直接结案，取消剩余两个交易日观察门槛。本需求及 P6 无待开发、待启用或待观察的结案阻断；实际只完成一个交易日日常验收，不冒充连续三日验证。历史 310 个 ETF/日期缺口的 WARN 事实继续保留。四个 Sensor 进入日常维护，不改变默认 `STOPPED` 的代码定义、21:00 窗口、Basic/coverage 门禁或冲突不覆盖规则。

2026-09-05 事后治理回归发现并修复两项登记缺口：`ACTIVE_ASSET_DEFINITIONS` 补入两个 Silver asset，`ASSET_CHECK_GOVERNANCE` 补入四个 ETF 日线资产。修复提交为 `a5f995fa`，check 名称直接复用 `run_contracts.etf_daily`，没有复制字符串或改变 WARN/blocking 口径。原 5 个失败修复后，两份治理测试为 16 passed；按下方固定命令执行的 ETF 日线、治理和静态门禁扩大回归为 321 passed、609 个 subtests passed，修改文件 Ruff 通过。该修复没有修改生产 Definitions、Sensor、Check、Lake 文件或正式 Dagster 状态。

各阶段已按技术方案独立获批并交付执行证据。后续历史修复或范围扩展仍需另行审计和授权，本次结案不提供额外写入许可。

---

## 20. 验证命令

开发期必须从 `lake_console/orchestrator` 一次执行 ETF 日线专项、全局资产治理、Check governance 与静态门禁；只运行 `tests/test_etf_daily_*.py` 不构成完整验收：

```bash
uv run python -m pytest -q \
  tests/test_etf_daily_*.py \
  tests/test_asset_governance_contracts.py \
  tests/test_asset_check_incremental_governance.py \
  tests/test_run_contract_static_gates.py
uv run ruff check --select E9,F63,F7,F82 src tests
uv run ruff check <本次新增和修改的 Python 文件>
```

两份通用治理测试分别约束 active Definitions 与 Catalog、blocking check specs 与 Check governance 的精确集合关系，禁止再以数据集专项测试代替全局登记验收。

Definitions、正式 Dagster instance、真实 Tushare、正式 Lake、Bootstrap、event 和 Sensor 操作都受生产执行门禁约束，必须在对应阶段先列明命令和影响并取得授权。

文档阶段只运行：

```bash
python3 scripts/check_docs_integrity.py
git diff --check
```

---

## 21. 计划对账

| 技术方案硬口径 | 代码落点 | 测试落点 |
| --- | --- | --- |
| Raw 全源端，不读 Basic | Raw writer/assets | `.OF` 保留；静态 import 门禁 |
| Silver 只筛 ETF + DATE cast | Silver writer SQL | 全字段 parity、无派生字段 |
| 保留 `change` | contract/schema/SQL | `change` 存在、`change_amount` 清零 |
| 保留 `discount_rate` | fields/schema/SQL | null/负数/极端值穿透 |
| 共享 ETF 日期 | assets/jobs/sensors/bootstrap | partition identity 与 frozen dates |
| latest-only Basic | selector + Silver asset/Silver Plan preflight | 最新失败不回退、reference 漂移；Raw Plan/apply 不受 Basic 影响 |
| 历史 Basic 不在零点失效 | `etf_daily_bootstrap_cli._latest_basic` | 复用 21:00 窗口；早晨/跨零点/新版本/21:00 边界，时间异常及最新失败不回退；原 selector 和日常链保持不变 |
| 有界分页 | request builders/policies/raw writer | 参数、预算失败不提升 |
| 新增/等价复用/冲突停止 | Raw/Silver writer + Bootstrap preflight | checkpoint 续跑、等价重放、目标冲突不覆盖 |
| 日线 19:00、复权因子 21:00，最近 10 日 | sensor evaluator | 时间边界、最早缺口、调用次数 |
| Sensor 默认停用 | decorators | Definitions/static gate |
| 2025+ Direct Bootstrap | raw-plan/raw-apply/audit/silver-plan/silver-apply/events | 水位、范围、Raw manifest、分阶段 checkpoint 与授权 |
| 历史 Raw 审计不逐文件深扫 | `etf_daily_raw_batch_audit`、`build_raw_manifest`、`run_raw_audit` | 同年 2/20 日固定 SQL 次数；逐文件原语义对照；坏第二文件、原 hash 与只读不变门禁 |
| 最终物理验收不逐日深扫 | `etf_daily_physical_batch_audit`、`run_physical_post_audit` | 同年 2/20 日固定 15 次 SQL、3 次数据载入；逐文件全部证据与单文件检查一致；同键改值、重复/空键、错位/空日期、空 Silver、坏第二文件及只读不变门禁 |
| 因子 coverage 阻断、日线告警 | `run_contracts.etf_daily`、coverage error_codes、check/readiness/physical/events | 因子缺码/多余代码/无法计算失败，Raw 额外代码通过；日线告警仍 ready；因子 2/10 日查询预算；坏历史验收和缺证明报告不得补成功事件；旧 policy 拒绝 |
| 不使用 Prod/旧湖/Kopia | imports/paths/static gates | 全范围静态扫描 |

---

## 22. 风险与停止条件

1. 源端 fields、默认/显式字段或分页实测与 P0 不一致：停止 P2，更新源文档、技术方案和 LLD。
2. 当前 `execute_bounded_pages` 无法在不修改共享行为的情况下满足 writer：停止，不直接改共享 helper；先做 CodeGraph 影响审计并 review。
3. latest Basic selector 无法支持日常/Bootstrap 精确 reference：停止 P3，不复制一份 selector。
4. 共享动态分区不再能表达本需求：停止 P1/P5，不新建第二套日期临时绕行。
5. `fund_adj` coverage 存在缺失：按已批准的 blocking 政策停止验收或后续执行，核查源端与 Basic；不得自动退回 WARN、补值或覆盖。
6. 21:00 后当日仍未发布：停止 Sensor 启用，记录真实可用时间并修订两份文档。
7. staging/正式 Lake 非同文件系统、空间不足或 Raw Plan/目标漂移：停止 Raw apply，不降级安全门禁。
8. Silver Plan 的 Raw manifest、coverage policy、Basic 或目标漂移：停止 Silver apply，只重做 Silver Plan，不回滚 Raw。

P1—P5 的本地开发完成不授权任何正式执行动作。P6 必须按 Raw Plan、Raw apply、Raw audit/review、Silver Plan、Silver apply、物理审计、events plan/apply/post-audit 和 Sensor 启用逐阶段审批；任何现实与本文不符都必须停下来等待 review。

## 2026年11月18日基金复权因子缺口判断更正（2026-11-19，只读）

本轮14项报告中把raw_tushare_fund_adj缺少530080.SH也作为本地不全，是判断口径过宽：Raw当前合同是全源镜像，其三项原检查是字段/分区/主键；ETF对象池覆盖发生在Silver，不应把两者混为一谈。19日按原每页2,000分页规则仅取18日代码/日期，两页2,000+219=2,219个唯一代码，与本地Raw2,219个代码双向差集均0。源与Raw均无530080.SH，不能认定DG漏采了已发布代码；撤回此Raw本地缺口判断。该核验只比较代码/日期，不声称全部数值内容新旧一致或重跑全部质量检查。

仍未满足的是silver_etf_adj_factor的完整ETF覆盖：18日源站对530080.SH未返回复权因子，现行Silver覆盖检查需要完整适用ETF对象；不能仅凭当日零成交推定复权因子无需提供，也不能把历史512390.SH特批补值扩展到530080.SH或新日期。本轮没有手工补因子、改对象池/例外/门槛或启动重复Raw镜像任务；Silver尚未齐备，Tushare内部未返回的原因未获权威说明。保留原审计报告，以本更正限定其Raw结论。

## ETF 清算后的复权因子检查（2026-11-20 隔离验证通过，待正式接入）

ETF 复权因子覆盖检查按交易日读取已生效的 `fund_liquidation_started` 事实，清算生效日包含当天。缺失检查从必有代码中移除这些 ETF，多出代码检查仍以可入库名单判断。源端有有效记录时，源数据一致性检查负责发现 Silver 漏写。正式检查与运行前文件核验共用此判断，正式检查记下使用的事实版本。日常触发和重跑继续使用现有任务。本次正式补齐沿用逐日任务，失败后核对正式结果、定点清理废弃候选，再重跑失败日期。 [已确认的覆盖规则及样例](dagster-confirmed-business-facts-plan-v1.md#etf-adj-factor-coverage) · [接入、手动补齐和失败重做详细设计](dagster-confirmed-business-facts-low-level-design-v1.md)

## 2026-11-24 至 25 日日频 Silver 补齐执行细节

使用[分钟恢复 LLD](dagster-etf-market-data-prod-db-onboarding-low-level-design-v1.md) §30 的工作目录、正式实例、GraphQL 分区配置和逐日顺序。现行入口为 `silver_etf_daily_update_job` 和 `silver_etf_adj_factor_update_job`，分别引用 `raw_tushare_fund_daily` 和 `raw_tushare_fund_adj`。分区用共享的 ETF 交易日，配置按正式 job 返回的默认值。通过日频 Raw 就绪检查、分区检查及最新 ETF 基础信息选择器后提交。复权因子 job 启用现有清算事实覆盖规则和只读登记表。日期、字段、筛选和告警沿用现有代码。

恢复范围为每天两个日频 Silver 文件，发布前沿用 run 下候选、同文件系统原子提交及冲突停止。两日总计四个日频 job。24 日两份对应 Raw 合计 4,453 行，为同日读取规模的实测依据。结束后每个输出仅读文件行数及该次物化/检查，不重新跑正式检查。中断先核对本日最多两份目标和当前最新运行结果，重跑单个未完成 job最多再读其对应同日一份 Raw。阻塞检查失败停止并记录原因，既有通过的输出继续保留。验收核对分区、非空可读文件、行数、当前物化、全部阻塞检查及运行终态，日线非阻塞覆盖告警按原规则留证。

| 日期 | ETF 日线 Silver | ETF 复权因子 Silver |
| --- | --- | --- |
| 2026-11-24 | 1,739 行，`7b81ab87-bd0f-4612-8dbe-c80b64ce3192` | 1,740 行，`b3a80442-20e2-45c4-abec-70c79732afe0` |
| 2026-11-25 | 1,739 行，`4d567c39-3a98-4bfc-9729-ef55646a2209` | 1,740 行，`a1d61171-93d7-4582-8cc9-827146d8046d` |

四个 job 均成功。日线每天的 5 项和复权因子每天的 6 项阻塞检查全部通过并绑定到对应物化。两日的日线覆盖检查各对 `511820.SH`、`530080.SH` 报非阻塞缺码告警，复权因子覆盖零缺码。文件日期、schema、行数均与运行结果一致。

<a id="etf-daily-2023-2024-phase1"></a>

## 2023–2024 年历史补录阶段 1 只读核验

按照[本次历史补录方案](dagster-etf-daily-data-onboarding-plan-v1.md#etf-daily-2023-2024-backfill)，阶段 1 要判断 Prod 基金日线 Raw 能否用于本次导入，核实交易日、共享分区和复权因子覆盖，并给出阶段 2 的实施边界与可复算预算。正式历史样本取 2023-01-03 和 2024-12-31。两日分别是目标区间首末交易日，已有 Prod 日期及 ETF 代码汇总，可与本次完整按日样本交叉核对。

| 核验对象 | 读取方式与范围 | 留存结果与停止条件 |
| --- | --- | --- |
| 日历、正式文件和分区 | 读取 DG 上交所交易日历 Silver，限定目标区间。按四个正式路径检查目标文件元数据。通过 `daily_basic_event_instance(writable=False)` 查询 `cn_a_etf_mins_trade_days` 一次，计算已注册日期与 484 个目标日期的差集 | 保存开市日集合、文件存在状态和待注册日期。发现重复开市日、路径与资产不符或意外存在的文件时，先核对登记和文件身份 |
| Prod 基金日线 Raw | 通过 `bash scripts/psql-remote.sh` 在 `BEGIN READ ONLY` 事务中查看 `raw_tushare.fund_daily` 的索引和样本 SQL 的 `EXPLAIN`，不使用 `ANALYZE`。只投影 `ts_code, trade_date, pre_close, open, high, low, close, change, pct_chg, vol, amount`。业务读取只含上述两日，先确认访问计划及超时边界再执行 | 记录访问路径、返回行数、字节和耗时。现有主键为 `(ts_code, trade_date)`。若日期过滤会反复扫全表，停止该取数方式，评估单次有界范围导出或整日回源。阶段 1 不放大 Prod 明细读取范围 |
| Tushare 日线和基金复权因子 | 使用 DG 现有 `fund_daily`、`fund_adj` 请求合同，均限定上述两日。基金日线显式取 11 字段，基金复权因子显式取 `ts_code, trade_date, adj_factor, discount_rate`。沿用[日频方案](dagster-etf-daily-data-onboarding-plan-v1.md) §4.3 的分页和重试预算 | 记录每页行数、真实请求次数、耗时、空值及字段结果。逐日在统一字段表示下比对日线代码、主键和数值，同时保留原始值以识别精度损失。复权因子核对贴水率字段和样本空值，阶段 2 验证落盘保留原始空值。来源不一致时记录代码和字段样本，按主方案处理 |
| 共享分区与覆盖口径 | 核对资产和检查定义、日频和分钟线 job 与 sensor、历史入口、readiness 和日期审计。只读查询目标范围内已生效、适用于当期预计代码的 ETF 清算事实 | 列出分区注册对各消费者的影响，验证 2023–2024 年日期不会被现有分钟线日常窗口选中。核实是否有清算事实会造成现有历史批量审计与日常检查结果不同，将影响写入阶段 2 的实现及测试范围 |

两日源站样本沿用现有单日请求上限，单次样本合计最多 `2 × (2 + 4) = 12` 次 Tushare 网络尝试，包含重试。Prod 明细投影限上述两日和 11 字段。临时计数和差异证据放在 `/private/tmp` 的本次独立目录，报告仅留必要汇总及有限差异样本。若中断，利用已保存的日期、来源和对账记录接续未完成样本，剩余请求量按未完成的日期和接口计算，避免重复读取已验证结果。最后验收复用样本报告和日期集合。正式写入、全区间源端读量、续跑和最后验收的时间与空间预算均以阶段 1 的实测推导，并在阶段 3 用正式首批校准。

阶段 2 拟复用 `etf_daily_bootstrap_plan.py`、`etf_daily_bootstrap_apply.py`、`etf_daily_physical_batch_audit.py` 及现有写入器的校验与原子提升。当前计划读取已注册日期至最新水位，Raw 入口也只调用 Tushare，须为本次补录增加限定日期和明确来源的历史执行方式。Silver 当前要求重启时最新 ETF 基础信息仍和冻结引用相同。本次拟在选取最新合格快照后，续跑使用同一已冻结版本，重验原检查、文件指纹、Raw 清单和进度记录，防止名单混用。隔离验证包含 2025 年既有分区不进入执行计划、样本差异时整日回源、候选发布后登记进度前中断、同内容复用和不同内容冲突，以及有适用清算事实和无适用事实的覆盖对照。正式文件验收仍以各日源证据、Raw/Silver 对账和现行检查结果为准。

准入复核（2026-11-26）。已只读确认正式交易日历两年各 242 个开市日，共 484 个唯一日期，按四资产的正式目标路径检查均没有对应文件。正式 Lake 与候选目录位于同一文件系统，Prod 只读脚本、本机连接配置、正式 Dagster 配置和项目解释器可定位。CodeGraph 和当前代码核对了日期选择、补录执行、批量验收、事件登记及有关消费者。阶段 1 可开始做上述有界只读核验。Prod 查询计划、两日完整来源对账、正式分区差集及清算事实结果属于阶段 1 产出。阶段 2 须等结果和预算写回这两份文档并审计通过，正式写湖、注册日期和登记事件仍由对应阶段单独确认。

<a id="etf-daily-2023-2024-phase1-result"></a>

### 阶段 1 结果与阶段 2 准入（2026-11-26）

Prod 通过指定脚本进入只读事务，先查目录与索引，再执行不带 `ANALYZE` 的 `EXPLAIN`。主键 `(ts_code, trade_date)` 可以按代码走索引。仅限两日的查询计划是并行顺序扫描，完整历史区间的查询计划是一次顺序扫描，估计返回 647,723 行。实际两日样本合并为一条 `COPY TO STDOUT`，关闭会话并行扫描，SQL 超时设置为 10 秒，读取 2,603 行、240,437 字节，命令端耗时 1.404 秒。表堆大小为 386,301,952 字节，正式分批时不再按日期反复访问这张表。

| 日期 | Prod / Tushare 基金日线 | 日线对账 | Tushare 基金复权因子 |
| --- | --- | --- | --- |
| 2023-01-03 | 1,151 / 1,151 行 | 代码双向差集为 0，九项数值逐项差异为 0 | 1,211 行，应答包含贴水率，空值 1 行 |
| 2024-12-31 | 1,452 / 1,452 行 | 代码双向差集为 0，九项数值逐项差异为 0 | 1,501 行，应答包含贴水率，空值 1 行 |

两端样本业务键均无重复，交易日一致。Tushare 四次请求均为首个短页结束，无重试。使用临时目录中的样本数据，通过 DuckDB 按 DG Raw 的日期和数值类型生成并读回四个样本文件，合计 113,734 字节，耗时 0.293 秒。贴水率的两个源端空值均原样读回，样本复权因子未发现空值、非有限值或非正值。这是两日的来源与传输样本，正式导入需按实际导出结果逐日验收。

正式 Dagster 共享分区现有 460 个日期，范围为 2025-01-02 至 2026-11-26。与冻结的 484 个目标日期交集为 0。日频日常 sensor 从 2025 年起，分钟线日常 sensor 从 2026 年起，均按日历计算日常目标。分钟历史入口有独立的显式日期范围和 2026 年以后文件保护。注册后分钟资产界面也会显示这些日期的分区，可能显示为未物化。此次历史计划只生成四个日频资产的物化。DG 业务事实登记库按 ETF 清算类型和目标时间范围查询，重叠记录为 0。正式复权因子验收复用日常清算覆盖口径，若届时登记事实发生变化，按影响日期重新核验后再登记检查结果。

**阶段 2 的实施范围与预算。** 复用现有补录和写入器的候选校验、原子提升、逐文件进度与文件审计。增加本次明确的日期集合和历史来源选择。Prod 只读导出使用一条 11 字段流式查询，条件为 `trade_date >= DATE '2023-01-03' AND trade_date < DATE '2025-01-01'`。按现有写湖规则在本任务候选目录留存经校验的来源数据，然后在本地按交易日切分。导出成功后，正式首批和后续批次共用这一份来源证据。若导出中断且没有完整来源文件，仅在获准边界内重新导出冻结区间，不拿部分响应继续。逐日核对日期、主键、行数和来源。确认某日有源数据差异时改用 Tushare 整日结果。现有日频 asset job 的直接 Tushare 来源仍按原合同执行。

| 项目 | 预算依据及执行边界 |
| --- | --- |
| Prod 数据量与读取次数 | 规划器估计 647,723 行，两日样本平均约 92.37 字节/行，预计 CSV 输出约 59.8 MB。估算不是数据量上限。执行前依据真实冻结范围确认读库预算，正常为一次范围读取，只有来源文件未完整生成才重新读取 |
| 基金复权因子请求 | 两日样本各 1 页。484 日至少 484 次首请求，按现有每日期最多 4 次网络尝试计算，整轮策略上限 1,936 次。单日基金日线回源另按现行每日期最多 2 次计算。续跑只计算未完成日期和明确拟重试的请求 |
| 文件、分批和空间 | 484 日乘以四资产为 1,936 个目标，按每批 20 日共 25 批。两日两类 Raw 样本合计 113,734 字节，按样本日均估算两类 Raw 约 27.5 MB。完整 CSV 候选、Parquet 候选、Raw、Silver 及最后验收的开销分别记录，按阶段 2 的隔离实测预算预检，并在正式首批校准 |
| 审计和事件 | 逐批记录行数、指纹、筛选差异和结果，最后按冻结范围批量核对文件与进度。物化事件上限为 1,936 条，沿用现有事件方案对目标期末 20 个交易日登记阻塞检查时为 340 条。检查以实际文件验收为准，事件批次按已登记证据续跑 |

**判定。** 阶段 1 的日期、来源样本、查询方式和初步预算齐备，可以进入阶段 2 实现评审。阶段 2 实施前还要评审来源记录、冻结名单续跑以及历史批量审计与日常清算口径的一致性。全区间导出耗时、正式写入吞吐和复权因子全期间覆盖以之后批准的阶段结果为准。本次仅查询两日业务明细与有界 DG 元数据，样本文件均位于本机临时目录。

### 阶段 2 实现和隔离验收约束

在现有日频 Bootstrap 入口加入 2023–2024 年历史模式。Raw Plan 从正式日历冻结指定范围的开市日期，执行前只复核目标日期的注册情况。首批只处理计划中最早一批日期并可单独审计。后续 Raw 复用同一计划和已验收的来源文件，Silver 全范围计划继承首批冻结的基础信息，首批已完成文件按同一基础信息和内容指纹在原进度中复核。历史物理审计在本次日期范围内判断多出或缺少文件。已有 2025 年及以后的文件不进入本次核验或写入。

Prod 来源只通过已有远程 PostgreSQL 脚本执行固定 11 字段和日期范围的一次只读流式导出。候选目录中的来源文件先校验业务键、日期和字段，再保存指纹及逐日计数。续跑复验指纹。缺失日期或经计划确认的差异日期用 Tushare 同日完整结果，逐文件进度记真实来源、读取时间、计数和输出指纹。每个 Raw/Silver 文件沿用原有候选校验、同内容复用和冲突停止。进程在文件提交与进度登记之间中断时，复验候选与既有正式文件等价后补进度。

Silver 续跑以当前历史计划冻结的引用验证文件和原检查证据，基础信息日常刷新不改变同一历史计划的筛选口径。复权因子批量验收将已确认清算的代码仅从当日应有缺口判断中移除，集合合法性和字段对账继续包含有效源记录。新增模式限历史 Bootstrap 的 CLI、计划、执行和审计，复用原 Dagster 事件计划，阶段 2 仅使用隔离根目录、真实 DuckDB Parquet 和隔离数据源替身验证。

隔离预算以阶段 1 的两日规模及正式首批 20 日为依据，分别记录输入、候选、读取和对账耗时、来源读取次数和续跑情况。覆盖日期范围外文件、来源损坏及整日回源、提交前后中断、等价复用与冲突、基础信息变化后续跑及清算例外。全范围正式导出、注册、写湖和事件执行留到对应阶段另获批准。

<a id="etf-daily-2023-2024-phase2-result"></a>

### 阶段 2 实现与隔离证据（2026-11-26）

| 方案约束 | 实现及隔离验收 |
| --- | --- |
| 固定 2023–2024 年日期，先首批再续跑 | `raw-plan --history-2023-2024` 从 DG 上交所日历生成历史日期集合，正式范围要求 484 日。`raw-apply`、`raw-audit`、`silver-plan` 使用 `--first-batch` 限定首批 20 日，后续使用同一 Raw Plan。隔离样本含 21 个目标日期和一个 2025 年对照文件，首批实际只写 20 日，后续补第 21 日，2025 年文件字节一致 |
| 一次 Prod 导出与整日回源 | `history-source` 使用固定 11 列、固定日期范围的只读 `COPY TO STDOUT`，先转成本地有日期排序的 Parquet，验证后才生成来源清单。进度记录包含来源名称、读取时间、日期、行数和来源指纹。重复准备直接复验已有来源文件。缺少整日或通过 `--tushare-daily-date` 指定的差异日期调用 Tushare 同日完整结果。已发布的冲突文件按原安全规则停止。隔离验证覆盖 SQL 白名单、来源损坏、整日回源、发布后登记前中断、等价复用和不同内容拒绝覆盖 |
| 同一基础信息及检查证据 | 首批 Silver Plan 固定原 Raw/Silver 两个 ETF 基础信息物化 ID 与内容指纹。全日期的 `raw-audit` 和 `silver-plan` 传 `--first-silver-plan` 与对应 hash。续跑校验冻结物化对应的原阻塞检查和内容指纹。首批及全范围换用同一份 Silver 进度，隔离 Dagster 实例验证后续物化出现后仍可验证旧版，遗漏检查会停止 |
| 复权因子覆盖和事件 | 历史物理验收按日应用有效清算集合，适用例外只移出应有覆盖，有效源记录继续保留。隔离正反例核实缺失普通复权因子失败、适用清算例外通过且有源记录仍在。首批物理报告不能生成历史事件计划，完整报告生成的事件计划包含每个 Raw 实际来源 |

隔离容量样本按阶段 1 年末样本量构造，首批 20 日每日 1,452 行基金日线、1,501 行基金复权因子，写入并验收 80 个 Parquet 文件。来源 CSV 替身包含 21 日共 2,042,031 字节，生成稳定来源 Parquet 耗时 0.121 秒。首批 Raw 写入 0.818 秒，Raw 批量审计和 Silver Plan 共 0.261 秒，Silver 写入 3.481 秒，物理验收 0.221 秒、30 条批量 SQL。重跑已经完成的 Raw 首批耗时 0.208 秒，基金复权因子替身调用数仍为 20。该样本验证本地路径，无真实网络耗时，也不用模拟数据的压缩率外推正式空间。正式 CSV 传输和剩余批次预算用阶段 3 的真实耗时与输出体积校准。

阶段 3 提交审批时，将一次完整日期范围的 Prod 只读导出与首次写入 20 日分开说明。正式导出超时参数和空间检查按审批后的实际预算执行。首批只推进日频文件与物理验收，完整区间的正式物化和检查事件留到阶段 5。阶段 2 未操作正式 Prod、Tushare、Lake 或 Dagster 实例。

固定回归结果。包含 ETF 日频、基础信息、分钟历史保护和可收集治理用例的回归为 352 项通过、7 个子用例通过。三个失败落在本轮未修改的全局治理范围，分别涉及主要指数定量结构的检查矩阵、指数及交易日历的 readiness 检查矩阵和指数日线成交量修复入口的 DuckDB 连接。另一个治理文件 `test_asset_governance_contracts.py` 在收集时无法从指数基础信息模块导入 `INDEX_BASIC_RAW_COLUMN_TYPES`，测试文件和被导入文件在本轮开始前的提交中已经是这一状态。ETF 的隔离功能、首批容量及静态检查完成。固定治理回归未全绿，阶段 3 正式开工仍待准入评审。

<a id="etf-daily-2023-2024-phase3"></a>

### 阶段 3 正式首批执行细案（2026-11-26）

本阶段用正式数据校准历史补录，完成首批基金日线 Raw、ETF 日线 Silver、基金复权因子 Raw、ETF 复权因子 Silver 共 80 个文件。已批准的正式写入日期为 2023-01-03、04、05、06、09、10、11、12、13、16、17、18、19、20、30、31 和 2023-02-01、02、03、06。Prod 读取覆盖整个 484 日冻结范围，由后续批次复用。其余 464 日的正式分区注册与写入在阶段 4，物化及检查事件在阶段 5。阶段 3 不执行 Dagster job、asset check、sensor 或分钟线写入。

**阶段 3 启动时的准入依据。** 首批入口直接读取交易日历 Silver。正式文件有 13,527 行，必填字段空值和重复键均为 0，目标区间有 484 个唯一上交所开市日。历史 ETF 入口使用该文件和自身的检查。阶段 2 隔离验收覆盖范围外日期、整日回源、冲突、续跑、覆盖和事件边界。正式开工先重核目标路径、活动写入冲突、正式分区集、同盘可用空间和 ETF 基础信息，再核对只读业务事实连接。当时的全局治理结果见[后续复验记录](#etf-daily-2023-2024-governance-closeout)。

| 环节 | 正式读写范围、预算与验收 |
| --- | --- |
| 基金日线来源 | 由 `scripts/psql-remote.sh` 走现有 Prod 连接。一次 `BEGIN READ ONLY` 和一次 `COPY TO STDOUT`，只查 `raw_tushare.fund_daily` 的 `ts_code, trade_date, pre_close, open, high, low, close, change, pct_chg, vol, amount`，日期范围为 `[2023-01-03, 2025-01-01)`，最终回滚。查询关闭并行扫描，阶段 1 的两日查询已测 1.404 秒，预计输出 647,723 行、59.8 MB CSV。SQL 超时采用仓库同类有界 Prod 历史导出单次 120 秒上限（`MONEYFLOW_HISTORY_SQL_TIMEOUT_SECONDS`），命令自身另计 8 秒连接预算。按两日固定开销估算，120 秒内完成约需 0.51 MB/s 的平均传输速度，正式吞吐以实测为准。CSV 聚合校验和排序转换各扫描一次，成功生成 Parquet、各日计数和指纹后删候选 CSV，复用已通过的来源。超时停止，未发布来源时只在原边界内恢复一次；若需改变查询预算或读取范围，先复核方案。 |
| 基金复权因子与日线回源 | Tushare `fund_adj` 只查首批 20 日，显式取 `ts_code, trade_date, adj_factor, discount_rate`。两日实测都是短页，首批预期 20 次首请求，现有上限为每日期 4 次网络尝试，共 80 次。只在 Prod 缺整日或确认异常的首批日期整日回源 `fund_daily`，每日期至多 2 次。现有请求策略每日期每接口 30 秒，SDK 单次网络超时 30 秒，已发出的请求可能跨过单日策略窗口。中断按未完成文件计剩余请求，完成的文件走指纹复验。两日较大样本推算 20 日基金日线 Raw 约 29,040 行、基金复权因子 Raw 约 30,020 行，Silver 按冻结名单和实际来源行数对账。 |
| 空间与文件写入 | 先检查 Lake 与 staging 同文件系统。来源峰值同时有预计 59.8 MB CSV 和来源 Parquet，参考日线 Raw 文件估算 `95,801 × 484 ≈ 46.4 MB`，两项合计约 106.2 MB。全范围 Raw Plan 现有检查按全部文件缺失计算 `(95,801 + 28,088) × 484 × 2.5 = 149,905,690` 字节。首批及清点分别查空间，Silver 直接用首批实际对应 Raw 大小套同一规则。来源约 65 万行，首批两类 Raw 合计约 6 万行，来源转换、正式文件和审计串行，DuckDB 使用正式共用内存和临时磁盘设置。每个文件先验候选再原子提升，逐文件写进度。同内容可复用，不同内容或范围外文件冲突时停下并保留现场。 |
| 验收与续跑 | 同一个 Raw Plan、来源指纹和 checkpoint 贯穿全程。正式历史计划选取交易日历最早 20 日作为首批。分区写入前后各查一次共享分区、只新增缺失的 20 日差集。Raw 审计、Silver Plan 和物理验收复核 ETF 基础信息两层的物化和各 3 个阻塞检查，先固定两个物化 ID 与指纹再发布 Silver，日常刷新后续跑继续复验已冻结版本。物理验收查一次清算事实，按原语义执行四资产各 3、3、5、6 项阻塞检查口径，20 日共 340 项文件检查覆盖，另留每日日线覆盖告警。阶段 2 的同批验收用 30 条批量 SQL、0.221 秒，已完成 Raw 续跑核对 0.208 秒。正式读回记录完成 80/80、行数、日期、主键、价格和贴水率字段对账、复权因子缺口与日线告警、报告指纹和耗时。上述检查写入 0 条 Dagster 事件。 |

**运行命令。** 工作目录 `/Users/congming/github/goldenshare/lake_console/orchestrator`，解释器 `.venv/bin/python3 -B`，`DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`。只从本机 `~/.bash_profile` 注入 `TUSHARE_TOKEN`，从 orchestrator 的 `.env` 仅注入已配置的 `LAKE_META_POSTGRES_URL` 用于读取清算事实。报告和 checkpoint 位于 `/private/tmp/goldenshare-bootstrap/etf_daily/etf-history-2023-2024-phase3`，校验通过的来源位于 `/Volumes/datasource/data_lake_staging/etf_daily/operation_id=etf-history-2023-2024-phase3-prod-source`。按下列命令串行执行，同一操作持有独占锁。变量 `rhash`、`shash` 分别由对应计划自产的哈希得出，登记阶段另复验 Raw Plan 哈希和首批完整日期清单。

```bash
export DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home
L=/Volumes/datasource/data_lake
S=/Volumes/datasource/data_lake_staging
W=/private/tmp/goldenshare-bootstrap/etf_daily/etf-history-2023-2024-phase3
rev=$(git rev-parse HEAD)
cli() { .venv/bin/python3 -B -m orchestrator.defs.bootstrap.etf_daily_bootstrap_cli "$@"; }
cli raw-plan --history-2023-2024 --confirm-raw-plan --operation-id etf-history-2023-2024-phase3 --code-revision "$rev" --lake-root "$L" --staging-root "$S" --output "$W/raw-plan.json"
cli history-source --confirm-prod-export --prod-timeout-seconds 120 --raw-plan "$W/raw-plan.json" --expected-raw-plan-hash "$rhash" --lake-root "$L" --staging-root "$S"
# 使用同一 .venv/bin/python3 -B，以下文的分区登记调用登记获准日期。
cli raw-apply --confirm-raw-apply --first-batch --raw-plan "$W/raw-plan.json" --expected-raw-plan-hash "$rhash" --lake-root "$L" --staging-root "$S" --checkpoint "$W/checkpoint.jsonl" --output "$W/raw-apply.json"
cli raw-audit --first-batch --raw-plan "$W/raw-plan.json" --expected-raw-plan-hash "$rhash" --lake-root "$L" --checkpoint "$W/checkpoint.jsonl" --output "$W/raw-audit.json"
cli silver-plan --confirm-silver-plan --confirm-coverage-review --first-batch --raw-plan "$W/raw-plan.json" --expected-raw-plan-hash "$rhash" --lake-root "$L" --staging-root "$S" --raw-audit "$W/raw-audit.json" --code-revision "$rev" --coverage-policy-revision fund_daily_warn__fund_adj_blocking_v3 --output "$W/silver-plan.json"
cli silver-apply --confirm-silver-apply --raw-plan "$W/raw-plan.json" --expected-raw-plan-hash "$rhash" --silver-plan "$W/silver-plan.json" --expected-silver-plan-hash "$shash" --lake-root "$L" --staging-root "$S" --checkpoint "$W/checkpoint.jsonl" --output "$W/silver-apply.json"
cli physical-post-audit --raw-plan "$W/raw-plan.json" --expected-raw-plan-hash "$rhash" --silver-plan "$W/silver-plan.json" --expected-silver-plan-hash "$shash" --lake-root "$L" --staging-root "$S" --checkpoint "$W/checkpoint.jsonl" --output "$W/physical-audit.json"
```

分区登记在来源准备完成后执行。用 `load_etf_daily_raw_bootstrap_plan(..., expected_plan_hash=rhash)` 和 `plan.selected_dates(first_batch=True)` 验证首批，比较上文 20 日白名单。在 `daily_basic_event_instance(writable=True)` 取得 `instance.get_dynamic_partitions("cn_a_etf_mins_trade_days")`，计算首批尚未登记的差集，调用一次 `instance.add_dynamic_partitions("cn_a_etf_mins_trade_days", missing)`，再读回注册结果。已存在时复用。同一报告目录中的锁、计划及进度用于续跑，已通过的来源、计划和文件不重建。读取报表只聚合状态，新的失败验收证据使用新文件名保留原报表。

<a id="etf-daily-2023-2024-phase3-result"></a>

### 阶段 3 正式首批验收（2026-11-26）

首批 20 个交易日已登记。正式读回确认 80 个目标文件、80 条文件进度记录均与验收报告一致，后续 464 日仍无本次目标文件或新增分区。在 484 日冻结范围内查询四个资产，未查到物化记录，本次写入物化和检查事件均为 0。首批 ETF 基础信息冻结在 11 月 26 日快照，对应 Raw/Silver 物化 ID 为 `8420230` / `8420278`；首批清算事实无重叠。

| 数据集 | 文件数 | 读回行数 | 文件字节数 | 验收 |
| --- | ---: | ---: | ---: | --- |
| 基金日线 Raw | 20 | 23,277 | 810,587 | 20 日全部取自 Prod 原始基金日线，每日行数与冻结来源一致，未请求 Tushare 日线回源 |
| ETF 日线 Silver | 20 | 14,175 | 542,267 | 阻塞校验通过，18 日有覆盖告警，合计 62 个代码与交易日组合；缺口成因未逐个核验 |
| 基金复权因子 Raw | 20 | 24,329 | 215,609 | 20 日全部取自 Tushare `fund_adj`，原有 20 个贴水率空值均保存 |
| ETF 复权因子 Silver | 20 | 14,237 | 130,211 | 覆盖无缺口，贴水率值与 Raw 对账通过；Raw 中贴水率为空的 20 条记录均未进入 Silver |

Prod 一次只读导出得 618,664 行、484 日。冻结来源 Parquet 为 19,518,388 字节，`history-source` 从启动到完成为 30.187 秒，包含命令启动、读取、转换和校验。首次写入 Raw 命令 4.173 秒、Raw 审计 1.396 秒、Silver Plan 1.365 秒。临时执行脚本随后误读 Silver 计划的序列化字段，停止在 Silver 写入前。改用现有计划加载器后从原计划续跑，来源本地复验 0.991 秒，未再次读取 Prod 或请求已完成的 Tushare Raw。Silver 写入命令 5.438 秒，最终物理验收 1.387 秒，其中批量文件核验 0.293 秒、30 条 SQL。首批正式输出共 1,698,674 字节，未采集 DuckDB 临时磁盘峰值。

后续预算以本次 20 日实测为对照，阶段 4 尚有 464 日、1,856 个文件，应复用已冻结 Prod 来源。按本批同等单日规模，正式文件量基准为 `1,698,674 × 464 ÷ 20 ≈ 39.4 MB`。复权因子预计 464 次首请求，现行策略最多 1,856 次网络尝试；中断后从未完成日期重新计数。按本批核心写入耗时 2.460 秒和 4.223 秒线性换算，剩余文件写入及当期 Tushare 请求基准约 155 秒；全 484 日基础物理核验按 `0.293 × 484 ÷ 20 ≈ 7.1` 秒换算。这两个时间只用于对照，不包含更大的历史样本、完整计划验证、最终源和文件指纹读回以及进度文件增长的额外成本。现行进度每增加一份文件都会重写前面全部条目，实测首批 80 条为 53,568 字节。若条目均长与首批相同，阶段 4 重写进度的累计输出约为 `(53,568 ÷ 80) × (81 + 1,936) × 1,856 ÷ 2 ≈ 1.25 GB`，还会反复读取和校验旧条目。这是累计写出量，不是同时占用空间；阶段 4 的正式总耗时和续跑预算须据此另行确认。

阶段 4 续用同一 Raw Plan、首批 Silver Plan、checkpoint 和 Prod 来源。操作目录为 `/private/tmp/goldenshare-bootstrap/etf_daily/etf-history-2023-2024-phase3`。Raw Plan 为 `06ec5f974d50d5fb453e5d1e5072aaa86d1706571195a1be68bf464d9711c782`，Silver Plan 为 `6b63e6df5fbcb35c0ddee42e97ce16aa8caf2b41f03397863741b29e0b8fbcd0`，来源指纹为 `6d1544a91528660d33e8c5f702e8eb8f4a2c4accae7a6bf663558de8913c2f80`，物理验收报告 `physical-audit.json` 指纹为 `c30065a51ac19f0e25a4c633efc80050d90f9a26266004272515bd954a7f3537`。

<a id="etf-daily-2023-2024-governance-closeout"></a>

### 固定治理回归复验（2026-11-27）

`8ec3d20b2` 补齐主要指数定量结构的检查登记，并修正资产治理测试对指数基础信息旧常量的导入。`894377105` 校准了此前不一致的 29 项 sensor 就绪检查登记，包含主要指数分钟技术数据、指数日线技术因子和交易日历，同时将指数日线成交量修复入口切换到统一的 `connect_configured_duckdb()`。

在 `a8ab63dfa` 的代码基线上，通过专用隔离入口复跑资产治理合同 12 项、检查增量治理 6 项和运行合同静态检查 113 项，合计 131 项全部通过。ETF 日频、ETF 基础信息就绪和 ETF 分钟历史保护合计 236 项通过，交易日历更新与指数日线成交量修复共 22 项通过，Ruff 的语法及严重错误检查通过。上述治理问题已关闭。

<a id="etf-daily-2023-2024-phase4"></a>

### 阶段 4 剩余交易日执行细案（2026-11-27）

目标为正式登记并写入 2023-02-07 至 2024-12-31 的剩余 464 个交易日，共 1,856 个文件。继续使用阶段 3 的原 Raw Plan、首批 Silver Plan、checkpoint、已经冻结的 ETF 基础信息和 Prod 来源文件，四项指纹见阶段 3 验收。全量命令按原 484 日计划运行，续跑重验首批 80 个文件并按 checkpoint 跳过。每阶段按 20 日期编排，剩余日期合计 23 组 20 日和最后 4 日。最终验收范围是 2023-01-03 至 2024-12-31 全部 484 日、1,936 个文件。阶段 4 不重导 Prod，不扩至其他日期或分钟线，不执行 Dagster job、sensor 或阶段 5 物化及检查事件。

**开工依据。** 只读复核冻结日历为 484 日，首批 80 个文件的行数和指纹与进度一致，原两份 ETF 基础信息文件和对应 6 项阻塞检查复验通过。剩余 464 日未注册，1,856 个目标均未创建，无冲突运行。冻结 Prod 来源已校验，覆盖 484 日，剩余范围有 595,387 行，来源未列出需要 Tushare 整日回源的日期。当前区间无重叠的 ETF 清算登记。目标和 staging 同盘，挂载可写。定向历史续跑及治理回归 7 项通过。

| 环节 | 预算、停止条件及证据 |
| --- | --- |
| 登记和来源 | 在正式 Dagster 的 `cn_a_etf_mins_trade_days` 仅登记原计划第 21 至第 484 个日期中的缺失项，登记前后分别读回。用 `load_history_source` 校验本机 19,518,388 字节的冻结 Parquet 与来源清单及指纹，已有 484 日完整来源，预计 Prod 网络读取 0 次。指纹失配或来源缺失时停止，保留原进度。 |
| Raw 输入 | 日线逐日读取冻结 Prod 文件。Tushare `fund_adj` 仅请求剩余 464 日，显式取 `ts_code, trade_date, adj_factor, discount_rate`，预计 464 次首请求。按每日期最多 4 次网络尝试计算，单轮策略最多 1,856 次，中断后按未完成日期重新计数。源端异常按现有策略重试，超预算停止，不回退为空结果。 |
| 写入与回读 | 首批的核心写入耗时为 6.683 秒，临时目录复放前 80 条进度为 0.051 秒；复放剩余 1,856 条进度为 21.753 秒，最终进度文件 1,292,448 字节。按 `(6.683−0.051)×464÷20+21.753≈176` 秒估算剩余写入。Raw 审计、Silver 计划及执行中的两次 Raw 清单复验、最终物理审计合计约 14 秒，按首批的 0.144、0.061、0.061、0.293 秒乘 `484÷20` 推算。计入进程启动和现场核验，正常预计 3–4 分钟。Tushare 分页、响应及限流会改变实耗。 |
| 空间和续跑 | 正式文件按首批体积推算增加 39.4 MB，Raw 保持现有 149,905,690 字节空间门槛，Silver 按实际 Raw 文件尺寸用原规则复查。同盘逐文件验候选并原子提升，写入同一 checkpoint。中断后检查文件行数和指纹再用原计划续跑，发现冲突即停。接近尾段的 Raw 或 Silver 复查约 5–6 秒/阶段，按首批 40 文件 Raw 复验 0.235 秒、Silver 0.147 秒及 Raw 清单 0.061 秒按日期换算，再加未完成工作。 |
| 复权因子覆盖 | 全量 Raw 审计必须有两类 Raw 各 484 日的覆盖结果。比较冻结 ETF 名单与实际因子代码。发现缺口即停止在新 Silver 发布之前，读回缺失日期、代码及上市、清算证据，按既有规则核实适用例外；本轮预检无适用清算事实。日线覆盖缺口列为告警。 |
| 验收 | 采用全区间 `physical-post-audit` 逐日核对四资产文件集合、两个 Raw 的来源和行数、主键、字段、指纹、Raw 到 Silver 的守恒、复权因子覆盖及贴水率。记录日线告警、异常候选、注册结果、核验 SQL 次数和实测耗时。共 484 日、1,936 个文件、8,228 项现行阻塞检查对应的文件核验，阶段 4 新增 Dagster 物化及检查事件均为 0。 |

**执行命令。** 工作目录与阶段 3 相同，`.venv/bin/python3 -B`，`DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`，沿用首批只读清算事实连接和 Tushare token 注入方式。对阶段 3 目录的 `operation.lock` 持独占锁。以原计划哈希重新加载 Raw 与首批 Silver Plan，以冻结来源和交易日历目标集核准差集，然后使用 `daily_basic_event_instance(writable=True)` 的 `add_dynamic_partitions("cn_a_etf_mins_trade_days", missing)` 注册剩余日期。若两个计划、源文件、登记范围或首批指纹不一致则停止。

```bash
export DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home
W=/private/tmp/goldenshare-bootstrap/etf_daily/etf-history-2023-2024-phase3
E="$W/phase4"
L=/Volumes/datasource/data_lake
S=/Volumes/datasource/data_lake_staging
cli() { .venv/bin/python3 -B -m orchestrator.defs.bootstrap.etf_daily_bootstrap_cli "$@"; }
# rhash、firstshash 和 fullshash 分别为原 Raw、首批 Silver 和全量 Silver Plan 的已校验哈希。
# rev 为实际执行的代码版本。保留阶段 3 原计划、报告及同一个 checkpoint。
cli raw-apply --confirm-raw-apply --raw-plan "$W/raw-plan.json" --expected-raw-plan-hash "$rhash" --lake-root "$L" --staging-root "$S" --checkpoint "$W/checkpoint.jsonl" --output "$E/raw-apply.json"
cli raw-audit --raw-plan "$W/raw-plan.json" --expected-raw-plan-hash "$rhash" --first-silver-plan "$W/silver-plan.json" --expected-first-silver-plan-hash "$firstshash" --lake-root "$L" --checkpoint "$W/checkpoint.jsonl" --output "$E/raw-audit.json"
# 复核 Raw 审计通过、484 日复权因子覆盖、来源守恒及清算事实后，再执行以下命令。
cli silver-plan --confirm-silver-plan --confirm-coverage-review --raw-plan "$W/raw-plan.json" --expected-raw-plan-hash "$rhash" --first-silver-plan "$W/silver-plan.json" --expected-first-silver-plan-hash "$firstshash" --lake-root "$L" --staging-root "$S" --raw-audit "$E/raw-audit.json" --code-revision "$rev" --coverage-policy-revision fund_daily_warn__fund_adj_blocking_v3 --output "$E/silver-plan.json"
cli silver-apply --confirm-silver-apply --raw-plan "$W/raw-plan.json" --expected-raw-plan-hash "$rhash" --silver-plan "$E/silver-plan.json" --expected-silver-plan-hash "$fullshash" --lake-root "$L" --staging-root "$S" --checkpoint "$W/checkpoint.jsonl" --output "$E/silver-apply.json"
cli physical-post-audit --raw-plan "$W/raw-plan.json" --expected-raw-plan-hash "$rhash" --silver-plan "$E/silver-plan.json" --expected-silver-plan-hash "$fullshash" --lake-root "$L" --staging-root "$S" --checkpoint "$W/checkpoint.jsonl" --output "$E/physical-audit.json"
```

<a id="etf-daily-2023-2024-phase4-result"></a>

### 阶段 4 全区间物理验收（2026-11-27）

阶段 4 正式登记 464 日，复验共有 484 个目标交易日已登记。剩余 1,856 个文件写入完成，首批 80 个文件的行数和内容指纹复验一致。全区间 1,936 个文件与同一份 checkpoint 的 1,936 条进度逐项一致，文件范围、主键、字段、内容指纹和 Raw 到 Silver 对账均通过，未发现缺文件、额外文件或残留候选。正式文件共 45,574,215 字节，阶段 4 新增 43,875,541 字节。

| 数据集 | 文件数 | 读回行数 | 来源与覆盖 |
| --- | ---: | ---: | --- |
| 基金日线 Raw | 484 | 618,664 | 每日行数与冻结 Prod 来源一致，本阶段 Prod 网络读取及 Tushare 日线回源均为 0 |
| ETF 日线 Silver | 484 | 412,376 | 457 日出现覆盖告警，共 1,878 个代码与交易日组合，缺口成因未逐一核实 |
| 基金复权因子 Raw | 484 | 648,527 | 每日来源均为 Tushare `fund_adj`，包括首批与本阶段补录 |
| ETF 复权因子 Silver | 484 | 414,254 | Raw 发布后复核覆盖无缺口，Silver 读回确认覆盖无缺口，贴水率按 Raw 值对账通过 |

主要命令实耗合计 202.183 秒。Raw 续写 67.332 秒，Raw 审计 2.674 秒，Silver 计划 2.505 秒，Silver 续写 124.049 秒，最终物理验收 5.623 秒。两次批量审计的核心 SQL 部分分别用 44 条 SQL、1.215 秒及 60 条 SQL、3.291 秒，批次结束时临时磁盘占用均为 0 字节。最终 checkpoint 为 1,292,495 字节。

继续使用阶段 3 的来源指纹和 ETF 基础信息物化 ID。全区间报告及全量计划位于原操作目录的 `phase4/`。全量 Silver Plan 指纹为 `919c70825a6d00c8b2793769c34bb57f3bce14e5f4d8ea8db8f6125883d9b2e5`，Raw 审计报告为 `daddff10546d2c6f6cd290bf45af45e84169d9dd472c5353b36b8864f043823b`，全量物理验收报告为 `5a344f9dc30c46fd2b791e2c89436093f1a2edfb928af6c05665680fd81cf312`。本阶段登记物化与检查事件均为 0，四个资产在这 484 个日期内未查询到物化记录。

<a id="etf-daily-2023-2024-phase5"></a>

### 阶段 5 事件分批执行细案与首批范围（2026-11-27）

阶段 5 的目标是把阶段 4 已验收的历史文件登记到正式 Dagster。复用原 484 日物理报告和全量 Silver Plan，冻结一份完整事件计划，含四资产的 1,936 条物化和期末 20 日（2024-12-04 至 2024-12-31）的 340 条阻塞检查。日期不在期末窗口的检查证据保留在物理报告中；ETF 日线覆盖告警继续保留。此轮授权仅覆盖 **2024-12-31 的 4 条物化和 17 条阻塞检查**，四资产检查数分别为 3、3、5、6。其余事件待单独授权。本阶段不读 Prod、Tushare，不写 Lake、不注册分区、不启停 sensor、不启动 Dagster job。

**实现范围与验收。** CodeGraph 确认日频历史入口沿 `etf_daily_bootstrap_cli._run` 调用现有 `apply_events` 和 `post_audit_events`。两条命令增加可重复的 `--trade-date`，从已校验的完整计划选定日期，通过同一选择函数限制读取、写入、回执及验收。越界或重复日期在事件写入前拒绝。保留既有未传日期的行为，正式分批命令必须显式给出本批日期。计划哈希、物理报告哈希、checkpoint 归属和活动任务门禁沿用现有实现。先登记选定日期的物化并核实文件 metadata，再登记绑定同日期同资产物化 ID 的阻塞检查。已存在且等价的事件复用，冲突即停。隔离测试将验证两日期计划中只写所选日期、双向绑定、重复执行复用、未知或重复日期拒绝，以及分批后可复用同一计划和 checkpoint 写入另一个日期。代码影响限此 CLI、事件模块和对应隔离测试。

| 环节 | 预算、失败及恢复 |
| --- | --- |
| 批量预查 | 全量只读试算实测 0.804 秒，含 4 次物化集合、17 次检查历史、1 次活动任务探测和文件路径清点。正式首批冻结同一范围，另读回分区集合并复验 2024-12-31 的 4 个文件指纹。发现计划、文件、分区冲突或活动任务时停止。 |
| 首批写入与续跑 | 首批上限 21 条事件，最多 43 次事件或运行状态读取（活动任务 1 次、物化批量预读 4 次、新物化读回 4 次、检查写前和写后各 17 次）。同一进度文件目前有 1,936 条、1,292,495 字节；21 次重写的基础输出约为 `21 × 1,292,495 ≈ 27.1 MB`，另加新条目的增量和进度回读。以 2026-09-04 的 1,964 条正式事件用时 137.15 秒作为比例参考，本批写入约 `137.15 × 21 ÷ 1,964 ≈ 1.5` 秒，实际受存储往返和启动开销影响。中断后持原计划与进度复核已登记记录并续补缺项。误写保留证据，若需更正另行审批。 |
| 首批读回 | 4 次物化集合、17 次检查历史读回。另按完整计划批量查询同四资产和 17 种检查，共 21 次，核实首批绑定明细及其余日期仍为空。检查须全部通过且为阻塞类型，并逐条绑定同资产同日期物化 ID。历史全量聚合验收曾实测 1.87 秒，用于本批命令开销的参考。 |
| 后续批次参考 | 首批之后尚有 1,932 条物化和 323 条阻塞检查。余下 483 日沿用每组 20 日的处理规模可分为 24 组及尾组 3 日，获准后以原计划哈希选日期并续用原进度。历史全量实耗按全部 2,276 条比例约 159 秒，仅作参考。剩余批次预算用本轮实测校准，计入每批启动、回读和进度增长，全部完成后执行全量集合验收。 |

**命令与范围。** 工作目录 `/Users/congming/github/goldenshare/lake_console/orchestrator`，`DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`，在原操作目录的 `operation.lock` 下串行执行。计划与读回使用已存在的正式只读实例 `daily_basic_event_instance(writable=False)`，写入只在首批命令使用 `writable=True`。通过下面的 CLI 参数和相同的命令分发路径执行。

```bash
export DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home
W=/private/tmp/goldenshare-bootstrap/etf_daily/etf-history-2023-2024-phase3
E="$W/phase5"
cli() { .venv/bin/python3 -B -m orchestrator.defs.bootstrap.etf_daily_bootstrap_cli "$@"; }
cli events-plan --silver-plan "$W/phase4/silver-plan.json" --expected-silver-plan-hash 919c70825a6d00c8b2793769c34bb57f3bce14e5f4d8ea8db8f6125883d9b2e5 --physical-report "$W/phase4/physical-audit.json" --output "$E/events-plan.json"
# eh 为完整事件计划读回并校验的哈希。
cli events-apply --events-plan "$E/events-plan.json" --expected-events-plan-hash "$eh" --checkpoint "$W/checkpoint.jsonl" --trade-date 2024-12-31 --confirm-events-apply --output "$E/sample-apply.json"
cli events-post-audit --events-plan "$E/events-plan.json" --expected-events-plan-hash "$eh" --trade-date 2024-12-31 --output "$E/sample-audit.json"
```

<a id="etf-daily-2023-2024-phase5-sample-result"></a>

### 阶段 5 首批验收（2026-11-27）

分批入口在隔离 Dagster 中使用两日期计划验证。选定日期写入四资产和 17 条绑定检查，越界、重复日期均在写入前拒绝。重复执行样本新增 0 条，另一个日期沿同一计划及进度完成，证明后续可以续跑。ETF 日频隔离回归 203 项通过，改动文件的 Ruff 检查通过。

正式只读预查复核 484 个已注册日期和样本 4 个文件指纹。完整事件计划冻结时，待写入 1,936 条物化和 340 条检查，无现有冲突或活动任务。正式只写 2024-12-31，读回字段、行数、路径和指纹与物理报告一致。17 条检查均通过且为阻塞类型，逐条核对同日同资产的物化 ID、run ID 和时间戳，失败 0。

| 数据集 | 物化记录 ID | 已确认绑定的阻塞检查 |
| --- | ---: | ---: |
| 基金日线 Raw | 8426093 | 3 |
| 基金复权因子 Raw | 8426095 | 3 |
| ETF 日线 Silver | 8426094 | 5 |
| ETF 复权因子 Silver | 8426096 | 6 |

计划、样本写入、样本聚合读回实耗分别为 0.807、2.011、0.444 秒。原进度增加 21 条事件，文件大小从 1,292,495 增至 1,303,251 字节。完整计划集合复核确认尚有 1,932 条物化和 323 条阻塞检查待写。以样本写入均速估算，`2.011 × 2,255 ÷ 21 ≈ 216` 秒可用作剩余批次写入的对照，未计批次差异、进度进一步增长、批次级读回和最终验收；后续正式预算在继续前复核。

原操作目录的 `phase5/` 保存完整事件计划及样本回执。事件计划哈希 `f3c81a65b7e7352ada1671a1bef3abebd53ef9f4d510fe75cfcc774a52effabb`，样本绑定报告哈希 `d6bd7a6ec8ac642ff2bfdaa40908fd64711c82e37dcf0ac28f80e12ac69fec16`。后续批次沿用同一计划和进度，等待授权。

<a id="etf-daily-2023-2024-phase5-remaining"></a>

### 阶段 5 剩余 25 批执行细案（2026-11-27）

已授权只向正式 Dagster 登记冻结计划中剩余的 1,932 条物化和 323 条阻塞检查。沿用原事件计划哈希、原 484 日物理报告和共用 checkpoint，保留已完成的 2024-12-31。其余 483 个交易日按日期升序，每批 20 日，末批 3 日。前 23 批各 80 条物化。第 24 批是 2024-11-28 至 2024-12-25，含 80 条物化和 272 条阻塞检查。第 25 批是 2024-12-26 至 2024-12-30 的 3 个交易日，含 12 条物化和 51 条阻塞检查。阻塞检查范围沿用期末 20 日，从 2024-12-04 开始，2024-12-31 已完成。本次无 Prod/Tushare 请求、Lake 写入、动态分区写入、job 执行或 sensor 修改。

**预查和续跑。** 同一 `operation.lock` 串行处理。启动前用只读实例重验原计划与物理报告哈希、正式日期集合、已完成样本绑定及最新事件状态，只读试算须与原计划的文件及检查范围一致。每批通过 `events-apply` 显式传入选定日期，在现有活动任务及冲突门禁通过后登记，写后使用同一日期集执行 `events-post-audit`，通过才领取下一批。发生中断或发现冲突时保留已有事件与 checkpoint。续跑仍用同一计划，已经审计并有完整进度的批次跳过，当前未完批复核已有等价事件后续补。若本次命令因活动任务暂停，活动结束后重验范围和既有登记再续跑。错误登记不得删除，所需更正另行审批。每批报告使用独立文件名。

| 环节 | 执行预算与验收 |
| --- | --- |
| 预查与写入 | 只读试算实测 0.793 秒，原计划与报告本地校验约 0.055 秒。25 批上限 2,255 条新增事件。按现有接口，写前活动运行探测及物化预读 125 次，物化读回 1,932 次，检查写前后各 323 次，共 2,703 次事件或运行状态查询。样本写入实测 2.011 秒，按单事件平均推算约 216 秒；使用原进度的临时复放显示进度增长增加约 32.5 秒。单批规模和连接延迟会改变实际耗时。 |
| 续跑 | 最大批为 352 条。用接近结束的临时进度复放，已完成事件逐项复核进度平均 0.01784 秒，352 条约 6.3 秒。样本 17 次检查读回复验 0.267 秒，第 24 批 272 次按比例估算约 4.3 秒，合计约 11 秒，另加该批未完成写入和验收。 |
| 逐批及全量验收 | 逐批读回共 100 次物化查询及 34 次检查历史查询，按样本每批 0.444 秒估算约 11 秒。全部完成后以全量入口复查 4 个物化集合及 17 个检查历史，校验 1,936 条物化、340 条检查及同资产同日期绑定；独立批量读回核对物化 ID、关联 run ID 和时间戳，并抽查 2023-01-03、2024-12-04、2024-12-31 的文件指向与覆盖报告。样本和历史聚合实测给出的全量验收估计约 3–5 秒，正常总用时预计 4–5 分钟。2024-12-04 之前的日期仅按计划登记物化，其数据检查事实仍以阶段 4 物理报告为准。 |

**执行命令。** 沿用首批的项目目录、解释器、`DAGSTER_HOME` 和受控实例，只读步骤用 `daily_basic_event_instance(writable=False)`，每批写入用 `writable=True`。通过首批已经验证的 CLI 分发执行。$W、$E 和 cli 同首批，`date_args` 是本批交易日列表，对每个日期重复传入 `--trade-date <日期>`；`batch` 是从 01 到 25 的批次号。逐批和全量报告位于原操作目录的 `phase5/remaining/`。

```bash
eh=f3c81a65b7e7352ada1671a1bef3abebd53ef9f4d510fe75cfcc774a52effabb
cli events-apply --events-plan "$E/events-plan.json" --expected-events-plan-hash "$eh" --checkpoint "$W/checkpoint.jsonl" "${date_args[@]}" --confirm-events-apply --output "$E/remaining/batch-${batch}-apply.json"
cli events-post-audit --events-plan "$E/events-plan.json" --expected-events-plan-hash "$eh" "${date_args[@]}" --output "$E/remaining/batch-${batch}-audit.json"
cli events-post-audit --events-plan "$E/events-plan.json" --expected-events-plan-hash "$eh" --output "$E/remaining/full-audit.json"
```

<a id="etf-daily-2023-2024-phase5-result"></a>

### 阶段 5 全量验收与结案（2026-11-27）

原事件计划与阶段 4 物理报告哈希复验通过。继续使用首批 checkpoint，余下 25 批覆盖 483 个互不重叠的交易日。逐批读回全部通过，共新增 1,932 条物化和 323 条阻塞检查。2024-12-31 首批沿用原登记记录。写入回执确认本轮 Lake 文件、动态分区和 sensor 修改均为 0，本轮也未启动 job 或请求源数据。

| 数据集 | 全区间物化 | 期末阻塞检查 |
| --- | ---: | ---: |
| 基金日线 Raw | 484 | 60 |
| 基金复权因子 Raw | 484 | 60 |
| ETF 日线 Silver | 484 | 100 |
| ETF 复权因子 Silver | 484 | 120 |
| 合计 | 1,936 | 340 |

全区间为 2023-01-03 至 2024-12-31 共 484 个交易日。物化的文件路径、行数、字段和内容指纹与冻结报告一致。检查覆盖原定的 2024-12-04 至 2024-12-31 共 20 日，340 条全部通过，逐条核验同日同资产的物化 ID、run ID 和时间戳均匹配，失败数 0。抽查 2023-01-03、2024-12-04、2024-12-31 的四资产文件指向与覆盖报告一致，三日分别有 0、17、17 条计划内阻塞检查。期末窗口之前的检查事实保留在全量物理报告。ETF 复权因子无覆盖缺口，ETF 日线在 457 日、1,878 个代码与交易日组合的覆盖告警继续留证。

25 批写入累计 192.651 秒，逐批读回累计 4.183 秒，最终全量及抽样验收 1.491 秒，从正式预查到结案共 199.369 秒。同一 checkpoint 最终保留 968 条 Raw、968 条 Silver 及 2,276 条事件进度，事件集合和指纹与原计划逐项一致。

回执位于原操作目录的 `phase5/remaining/`。原事件计划哈希 `f3c81a65b7e7352ada1671a1bef3abebd53ef9f4d510fe75cfcc774a52effabb`。全量验收报告 `full-audit.json` 的哈希为 `36a48c32ef93c3da8bf1e1dadc48711c08f715e6a4d35aa266d7ab3afc2846ba`，全量绑定报告 `full-bindings.json` 的哈希为 `6aea6b524aee5cb66e508e1d749b76d4a6f82f2df000a7799d3c0b361b1bae7d`。

<a id="etf-daily-2023-2024-coverage-closeout"></a>

### ETF 日线覆盖告警抽查与管理员结案决定（2026-11-27）

按照补录时冻结的 ETF 基础信息，区间内预期有 414,254 个代码与交易日组合，ETF 日线 Silver 实有 412,376 条。缺少的 1,878 个组合占 0.453%，涉及 457 个交易日、91 只 ETF。逐日核对 `phase4/raw-audit.json` 和 `phase4/physical-audit.json`，基金日线 Raw 的缺失计数与 ETF 日线 Silver 一致，且 Raw 到 Silver 的数据对账通过。冻结的 Prod 基金日线同样没有这些记录。

用 2026-11-26 正式 DG ETF 基础信息的 Raw 和 Silver 快照（物化 ID 分别为 `8420230` 和 `8420278`）核对这 91 只 ETF，并于 2026-11-27 按代码逐一读回 Tushare ETF 基础信息，三份结果均为上市状态 `L`。 [Tushare ETF 基础信息](https://tushare.pro/document/2?doc_id=385)

缺口最多的 8 只均为货币 ETF，合计 1,309 个，占全部 1,878 个缺口的 69.7%。每只从 2023 年和 2024 年的缺失日期序列中间各取一日，再取 2024 年最后一个缺失日，共 24 个代码与交易日组合。

| ETF 代码 | 缺失交易日数 | 抽查交易日 |
| --- | ---: | --- |
| `511910.SH` | 253 | 2023-07-19、2024-05-31、2024-12-26 |
| `511970.SH` | 248 | 2023-07-27、2024-07-03、2024-12-30 |
| `511770.SH` | 174 | 2023-07-14、2024-06-13、2024-12-23 |
| `511950.SH` | 150 | 2023-07-04、2024-07-29、2024-12-26 |
| `511930.SH` | 141 | 2023-06-07、2024-07-29、2024-12-30 |
| `511960.SH` | 138 | 2023-07-19、2024-04-25、2024-12-30 |
| `511670.SH` | 117 | 2023-07-17、2024-07-15、2024-12-23 |
| `511820.SH` | 88 | 2023-07-20、2024-08-15、2024-12-31 |

上交所历史行情和 Tushare 基金日线在这 24 个组合上均无当日日线。上交所行情可查到各样本前后有成交的日线，同日对照的 `510300.SH` 在涉及的 18 个日期均有日线。上交所基金停复牌记录中未查到与抽查组合重合的停牌。以 `511820.SH` 为例，两边的日线均由 2024-12-30 跳至 2025-01-02，12 月 30 日的成交量均为 1,000 份（Tushare 为 10 手）。 [上交所 511820 历史行情](https://yunhq.sse.com.cn:32042/v1/sh1/dayk/511820?begin=2019&end=2022&select=date%2Cclose%2Cvolume%2Camount) · [上交所基金停复牌记录](https://www.sse.com.cn/disclosure/dealinstruc/suspension/fund/) · [Tushare 基金日线](https://tushare.pro/document/2?doc_id=127)

24 个样本的表现与当日无成交、未形成日线一致，确认的数据源漏数为 0。无成交是基于公开日线和停复牌记录的判断，未用逐笔成交数据核实。未抽查的组合成因仍未逐一核实。

管理员接受本次 ETF 日线覆盖现状。涉及 1,878 个组合的覆盖告警及原验收证据继续留存，已验收的文件和 Dagster 事件作为本次交付，2023–2024 年 ETF 日线和复权因子历史补录结案。ETF 复权因子覆盖无缺口。

<a id="etf-daily-window-1900"></a>

## 2026-11-27 ETF 日线 19:00 窗口实施约束

管理员确认以北京时间 19:00 开始自动判断交易日的日线可用性。该时间为管理员决定。27 日 Prod 18:31 原批次的 2,220 个基金代码与 20:57 Tushare 对账一致，验证该业务日的代码覆盖。源探测继续使用原字段、同日日期和主键检查，覆盖告警和原阻塞策略照旧。

| 路径与实现位置 | 实施和验收 |
| --- | --- |
| 基金日线 Raw、ETF 日线 Silver | `run_contracts/etf_daily.py` 定义日线的 19:00 窗口，`sensors/etf_daily_sensor.py` 由每条 sensor 的配置传入时间，同一时间用于 evaluator 入口及当日交易日是否进入窗口。验证 18:59:59 零访问、19:00 进入原路径并纳入已开市当天，原发布探测、日期连续性、运行键和 Silver 依赖继续执行。 |
| 基础信息和分区 | `sensors/etf_basic_sensor.py`、`sensors/etf_mins_partition_sensor.py` 统一复用日线的 19:00 常量和原上海时区归一化。登记仍只读取 SSE 交易日历，原交易日分区集合及最早缺口策略不改。验证 18:59:59 零资源访问、19:00 进入原路径。基础信息原失败停止、Raw/Silver 配对和新鲜度继续执行。 |
| 21:00 运行窗口 | ETF 分钟线继续使用 `etf_mins.etf_sensor_window_is_open`，基金及 ETF 复权因子在原日频 evaluator 使用各自 21:00 时间。历史 `etf_daily_bootstrap_cli._latest_basic` 的 21:00 边界和旧版选择规则仍按原合同。验证 20:59:59 仍跳过分钟线及复权因子，21:00 进入原路径，并回归历史 Bootstrap。 |
| 状态、资源和写入 | 保持既有 job、sensor 名、每日快照、文件路径、默认开关、临时候选与正式原子发布。无新配置、请求参数、扫描模块或数据表。11 月 27 日的早批原始键对账为一次 Prod 单交易日投影和一次 Tushare 同日两字段读取。 |
| 性能与中断 | 每个 sensor 继续至少间隔 600 秒、日频最多最近 10 个交易日、每 tick 最多提交 1 个原 run。19:00 至 21:00 是 120 分钟，常规单 evaluator 理论最多多 12 次评估，基金日线 Raw 仅在最早日期需要更新时才增加一次原发布探测。基础信息和登记 evaluator 不新增源请求。已有失败、活跃任务、游标、分区、失败恢复原规则不改。重试重新使用原预算，隔离回归和正式验证分别计。 |
| 实施及验证 | CodeGraph 核对日线 evaluator、基础信息、分区登记、分钟线及历史 Bootstrap 消费者。使用隔离 Dagster 测试验证时间、SSE 分区加入及 Basic 拦截，测试输出只在工程外。生产发布阶段另作现行代码位置和任务状态复核、按获准范围加载，首次自然窗口以 sensor tick 和四个相关任务读回验证。 |

<a id="etf-daily-20261127-manual"></a>

### 11 月 27 日现行窗口单日触发

正式 DG 仍加载 21:00 版本。在切换代码位置前完成同日基金日线 Raw 与 ETF 日线 Silver。先查询共享分区登记和当日已有 run。已排队、执行中或数据检查通过的 Job 直接跟踪。基金日线 Raw 只在 SSE 当天分区登记、Tushare 同日发布探测通过后执行。ETF 日线 Silver 只在当天基金日线 Raw 和当天 ETF 基础信息 Raw/Silver 完成原检查后执行。这次保留其他传感器自动执行，使用已加载的两个现有分区 Job。

工作目录为 `/Users/congming/github/goldenshare/lake_console/orchestrator`，正式实例为 `/Users/congming/.goldenshare/dagster_home`。按所需 Job 单次提交，选择器为 `orchestrator / __repository__`，使用执行入口返回的分区参数，空运行配置，分区标签为 `2026-11-27`。操作目录内的两个请求分别选择 `raw_fund_daily_update_job` 和 `silver_etf_daily_update_job`。

```bash
etf_today_dir=/private/tmp/dg-etf-daily-run-20261127.RxywbMjb
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home curl --fail-with-body -sS --max-time 15 \
  -H 'Content-Type: application/json' --data-binary @"$etf_today_dir/raw-daily-launch.json" \
  -o "$etf_today_dir/raw-daily-launch-result.json" http://127.0.0.1:3000/graphql
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home curl --fail-with-body -sS --max-time 15 \
  -H 'Content-Type: application/json' --data-binary @"$etf_today_dir/silver-daily-launch.json" \
  -o "$etf_today_dir/silver-daily-launch-result.json" http://127.0.0.1:3000/graphql
```

只触发当天至多两个现有 Job。基金日线 Raw 使用现行每日期最多两次请求尝试，ETF 日线 Silver 只读既有 Lake 文件。两者各写当天一个正式 Parquet 及其物化和检查，沿用候选校验、原子提升和冲突停止。若网络中断或 run 长时间排队，先用同日同 Job 查回已提交 run，按原 run 跟踪。已失败 run 原样保留，按实际错误和文件证据判断后续处理。验收按 job 成功、两层各一份同日文件、同一 run 的物化与阻断检查分别读回，并单独报告 ETF 日线覆盖告警。读回开销限两个同日分区计数及各目标 run 的事件和检查，不读取全历史。此次只读源发布复核已完成。

#### 11 月 27 日正式读回

| 正式 Job | 完成时间（北京时间） | 正式行数 | 与物化绑定的阻断检查 | Run ID |
| --- | --- | ---: | ---: | --- |
| ETF 基础信息 Raw（自动） | 21:05:13 | 1,952 | 3/3 | `4cfcd233-996b-4409-97ce-d9f9b1fbbee5` |
| ETF 基础信息 Silver（自动） | 21:06:54 | 1,943 | 3/3 | `10fb480d-daec-4cc8-9a71-d5aaec44065a` |
| 基金日线 Raw（手动） | 21:07:46 | 2,220 | 3/3 | `facf46d6-3345-450d-a91f-baf7c25f3cf2` |
| ETF 日线 Silver（手动） | 21:08:23 | 1,741 | 5/5 | `54e8e36a-ab34-4c67-867c-c17d458c6a70` |

该交易日在 21:06:58 的分区登记评估后已读回。两份日线文件计数均与物化一致，唯一代码数分别为 2,220 和 1,741。ETF 日线 Silver 使用当日 ETF 基础信息快照。快照仍将天弘上证180ETF（530080.SH）标为上市，检查目标 1,742 只中仅此一只在源端缺行。本机基金日线 Raw 样本显示该代码 11 月 12 日有一行，11 月 13 日、26 日和 27 日均无行。基金管理人公告显示基金自 11 月 13 日开市停牌，终止上市议案通过后不再复牌，故 27 日缺行符合停牌事实，保留原 WARN 记录。 [上交所披露的停牌公告](https://www.sse.com.cn/disclosure/fund/announcement/c/new/2026-11-12/530080_20261112_N1G8.pdf) [天弘基金表决结果公告](https://qcloud.fund.eastmoney.com/gonggao/530080,AN202611141831712627.html)

19:00 代码在隔离环境通过 112 项相关回归和 113 项静态门禁测试，另有 5 项子测试通过。Ruff、本次新增文档链接检查和提交前全仓文档完整性复查均通过。正式读回覆盖 11 月 27 日更新，新的运行窗口待正式代码位置加载后验收。

<a id="etf-daily-full-day-suspension-coverage"></a>

## 2026-12-04 ETF 日线全日停牌覆盖检查

2026-12-05 已确认实施、正式登记两条停牌事实、仅重跑 12 月 4 日的覆盖检查。

### 目标和业务凭据

已确认全日停牌的 ETF 在没有当日日线时不计缺失。修正前，正式的 `silver_etf_daily_basic_coverage_check` 只按物化绑定的 ETF 基础信息筛选沪深已上市 ETF。12 月 4 日的物化 `8608875` 使用的基础信息仍将下列两只标为上市。基金日线 Raw 和 ETF 日线 Silver 都没有这两只当日的记录。

| ETF | 公告确认的首个全日停牌日 | 登记依据 |
|---|---|---|
| 平安中证粤港澳大湾区发展主题 ETF（`512970.SH`） | 2026-12-03 | 表决结果确认不再复牌，12 月 7 日才进入清算。 [上交所停牌公告](https://www.sse.com.cn/disclosure/fund/announcement/c/new/2026-12-01/512970_20261201_2QI0.pdf) · [基金管理人表决结果公告](https://fund.pingan.com/nasfile/1796345021296.pdf) |
| 天弘上证180ETF（`530080.SH`） | 2026-11-13 | 计票日开市起停牌，表决通过后不再复牌，11 月 16 日才进入清算。 [上交所停牌公告](https://www.sse.com.cn/disclosure/fund/announcement/c/new/2026-11-12/530080_20261112_N1G8.pdf) · [基金管理人表决结果公告转载](https://qcloud.fund.eastmoney.com/gonggao/530080%2CAN202611141831712627.html) |

登记前只读核对时，`512970.SH` 尚无记录，`530080.SH` 只有 11 月 16 日生效的第 1 版清算事实 `30a33ad9-6684-4824-b818-b7fb05352339`。两只均独立登记全日停牌，依据各自不再复牌的公告留空结束日。

### 代码和读取边界

1. `defs/confirmed_business_facts.py` 增加 `fund_full_day_suspension`。复用现有日期区间、公告、版本、更正和撤销，无须变更表结构或连接权限。`confirmed_business_facts_cli.py` 的维护命令支持新事实类型，基金清算和退市状态查询继续只读原有两类事实。全日停牌的复牌日使用不含该日的结束边界。盘中停复牌和暂停申购赎回不登记为该类型。
2. `defs/checks/etf_daily_checks.py` 只为 ETF 日线 Silver 的现有覆盖检查绑定已注册的 `confirmed_business_facts` 只读资源，输入为 `subject_type=etf`、全日停牌类型及一个上海交易日窗口。只使用当前有效的按日事实。其检查名、分区和 WARN 级别沿用原定义，故障时报告登记库读取失败。检查结果使用现有事实版本字段记录凭据。
3. `defs/io/etf_daily_silver_writer.py` 中共用的 `audit_etf_daily_basic_coverage` 接收全日停牌代码。将公告确认全日停牌且当日 Raw、Silver 都没有日线的代码从覆盖期望中排除。任何实际已有的日线仍参与原结构及源数据一致性核验。复权因子的 `liquidating_codes` 继续按原规则处理。冻结的 ETF 基础信息、源筛选、文件生成、阻断检查和全历史 Bootstrap 统计口径继续按既有合同执行。
4. `defs/daily_data_audit/summary.py` 按被核验资产说明检查引用的是基金全日停牌还是清算事实。只重跑覆盖检查时，日审计仍要求检查指向原 Silver 物化，原一致性检查与该物化同一次运行，并要求新覆盖检查实际读取的 Raw 和 Silver 内容指纹、ETF 基础信息指纹分别与原版本相同。检查任一凭据不匹配时保留未核实状态。旧检查依照原有的同次运行证据规则读取。

### 性能与失败处理

| 项目 | 范围和依据 |
|---|---|
| 正常检查及重查 | 每次 1 个日期、1 次已有只读资源查询、无源请求和分页。沿用同一 DuckDB 连接、原覆盖计数及样本两次 SQL。新增代码名单只参与原关系的集合运算。sensor 不读取登记表。 |
| 12 月 4 日样本 | 1 个交易日、3 份现有文件。ETF 基础信息 119,679 字节、基金日线 Raw 73,879 字节、ETF 日线 Silver 58,806 字节，合计 252,364 字节。旧期望 1,745 只，基金日线 Raw 有 2,215 个不同代码，ETF 日线 Silver 有 1,743 个不同代码。 |
| 写入和续跑 | 检查本身不请求 Tushare、不生成候选、不写数据库业务表或 Lake。隔离测试使用 `/private/tmp` 的项目独立目录和隔离实例。登记事实属于单独操作，仍由现有登记命令逐只追加并以查回事实版本为验收。查不到输入文件、版本不符或登记库读取失败时当次不能给通过结论，恢复后仅重查此日。 |
| 实测和发布边界 | 隔离验证与最后复核均限一日。记录新增查询次数及耗时，按原读连接超时与单日范围约束。缺少凭据或检查结论与正常样本不符时停止发布。正式登记、代码位置刷新及正式事件产生另行按操作范围获准。 |

### 验收

隔离回归覆盖全日停牌起始日、复牌日、范围外日期、未登记、盘中停牌、撤销、登记库读取失败、Raw 有而 Silver 漏写，以及原 ETF 复权因子覆盖规则。检查资产选择验证只执行覆盖检查，并核对检查级别和使用的事实版本。日审计应将两层的覆盖差异和凭据正确归属。

实施前对 12 月 4 日正式文件做了独立的只读对账。原检查列出 2 只缺失代码，按两份全日停牌凭据处理后，应有和实有都为 1,743 只，差异为 0。对账查询中模拟移除 Raw 确有日线的沪深300ETF（`510300.SH`）的 Silver 记录，仍识别出其缺失。正式检查结果见下方。

### 2026-12-05 正式登记与 12 月 4 日检查复跑

工作目录为 `/Users/congming/github/goldenshare/lake_console/orchestrator`。使用现有项目解释器、`DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home` 及事实登记库已配置的独立读写身份。正式前确认检查通过隔离验证、代码位置无在途任务、原物化和三份文件的指纹已读回。正式任务晚于原产出，只检查该分区的一条覆盖检查。

```sh
.venv/bin/python3 -B -m orchestrator.defs.confirmed_business_facts_cli register \
  --subject-key 512970.SH --fact-type fund_full_day_suspension --effective-from 2026-12-03 \
  --reason '2026-12-03 起停牌，终止上市议案通过后不再复牌' \
  --evidence '平安基金' 'https://www.sse.com.cn/disclosure/fund/announcement/c/new/2026-12-01/512970_20261201_2QI0.pdf' \
  --evidence '平安基金' 'https://fund.pingan.com/nasfile/1796345021296.pdf'

.venv/bin/python3 -B -m orchestrator.defs.confirmed_business_facts_cli register \
  --subject-key 530080.SH --fact-type fund_full_day_suspension --effective-from 2026-11-13 \
  --reason '2026-11-13 开市起停牌，终止上市议案通过后不再复牌' \
  --evidence '天弘基金' 'https://www.sse.com.cn/disclosure/fund/announcement/c/new/2026-11-12/530080_20261112_N1G8.pdf' \
  --evidence '天弘基金' 'https://fund.eastmoney.com/gonggao/530080%2CAN202611141831712627.html' 'AN202611141831712627'
```

登记命令独立提交两次短事务，随后以只读资源查回两条有效记录。中断后按对象和事实类型读回，已登记的相同记录可复用。有冲突时停止。对正式 `http://127.0.0.1:3000/graphql` 执行现有代码位置 `orchestrator` 的 `reloadRepositoryLocation`，读回覆盖检查的登记库资源绑定及代码位置状态。使用 `executionPlanOrError` 预览 `orchestrator / __repository__ / silver_etf_daily_update_job`，`assetSelection=[]`，`assetCheckSelection=[{"assetKey":{"path":["silver_etf_daily"]},"name":"silver_etf_daily_basic_coverage_check"}]`，空运行配置，确认唯一执行步为 `silver_etf_daily_silver_etf_daily_basic_coverage_check`。然后使用同一选择调用 `launchRun`，标签 `dagster/partition=2026-12-04`，`goldenshare/operator_intent=etf_full_day_suspension_20261204`。网络中断时用这两项标签检查是否已提交，取得运行号后跟到终态。

验收要求仅产出一条检查事件，指向物化 `8608875`，包含本次两条事实的编号和版本。读回覆盖计数、原物化及三份文件的指纹。若原数据版本变更，停止运行或按实际新版本重新核对。操作读取和验收都限 12 月 4 日，保留旧告警事件以便追溯。

### 正式验收结果

| ETF | 全日停牌生效日 | 已登记事实 |
|---|---|---|
| `512970.SH` | 2026-12-03 | `c7f449f5-af89-455a-b9c8-410643fee4cc` 第 1 版 |
| `530080.SH` | 2026-11-13 | `5dd3edfa-8a49-4cf4-90b0-2629b3ffd053` 第 1 版 |

2026-12-05 00:10:56（北京时间）正式检查通过，运行耗时 0.339 秒，新增检查记录 `1934555`，指向 12 月 4 日原 Silver 物化 `8608875`。应有 1,743 只，基金日线 Raw 匹配和 ETF 日线 Silver 实有各 1,743 只，缺失及 Silver 多余均为 0。通过日审计的只读汇总再核对，Raw 和 Silver 完整性均为 `complete`。两份行情文件及冻结的 ETF 基础信息文件的 SHA-256 与运行前一致，运行未产生新物化事件。 [正式运行](http://127.0.0.1:3000/runs/653afb5c-5e14-4de7-877c-bad6cb36fa12)

隔离验证共 161 项通过，其中 7 项使用临时 PostgreSQL，另 154 项覆盖 Dagster 检查选择、停牌与缺码边界、旧复权因子规则和日审计。Dagster Definitions、Ruff 和文档完整性检查通过。正式登记后的单日只读查询含连接耗时 5.98 毫秒。代码位置刷新前后，现有 sensor 和 schedule 状态核对一致。

<a id="fund-daily-no-trade-verification-lld"></a>

## 2026-12-10 基金日线零成交查证 LLD

本节落实[零成交查证方案](dagster-etf-daily-data-onboarding-plan-v1.md#fund-daily-no-trade-verification-plan)。阶段 1 复核留存证据并完成设计。阶段 2 交付人工运行的单交易日只读工具，阶段 3 再接入正式 Check 和日报。

2026 年 12 月 10 日，管理员确认以交易所收市后的当日日线判断覆盖。沪市日线的原始成交量、成交额均为零时按零成交处理，取消大宗成交专项查询。深市仍按日报和同日精确收市快照区分精确零值与显示舍入。该口径用于基金日线 Raw 和 ETF 日线 Silver 的覆盖判断。

<a id="fund-daily-stage1-evidence"></a>

### 阶段 1 留存证据复核

| 样本 | 原始响应复核 | 判定 |
|---|---|---|
| 沪市 12 月 9 日 5 只 LOF、12 月 7 日货币 ETF `511930.SH` | 12 月 9 日样本在次日 00:07 保存，5 只 `dayk` 都有正确交易日且原始成交量、成交额均为 0。12 月 7 日样本在当日 22:32 保存，日线的两项原值也为 0。此前针对 12 月 9 日 5 只的人工补查中，上交所两类大宗成交披露均成功返回 0 条。 | 按管理员确认的日线口径判为零成交。既有大宗披露补查仅用于记录历史人工核对。 [上交所基金日线入口](https://star.sse.com.cn/assortment/fund/lof/market/) |
| 沪市 12 月 10 日盘中反例 | 当日 14:23 留存的 `501222.SH` 响应已含当日记录，成交量、成交额均为 0。同一响应没有 12 月 8 日记录。 | 区分盘中零值和目标日缺行。两者均待核实。 |
| 深市 12 月 9 日 30 只 LOF | 次日 00:07 至 00:10 留存的当日报表，`cjgs`、`cjje` 均为 `0.00`。同日快照的 `marketTime` 均为 15:00，`amount=0`、`volume=null`、`now=null`、`volumeAhT=0`、`amountAhT=0`。精确快照补足日报的量额显示精度。 | 30 只确认零成交。采集时间已越过当日适用场次。`marketTime=15:00` 是本批零成交报价记录的时间。 [深交所交易规则第 3.5、3.6 节](https://docs.static.szse.cn/www/lawrules/rule/trade/current/W020260424690713155663.pdf) |
| 深市 12 月 9 日有成交对照 `159919.SZ` | 同日快照保留 15:30 的盘后数据，`amount=456432766.557` 元和 `amountAhT=9770.4` 元之和按万元两位小数为 45,644.25，与原日报一致。其 `tradingPhaseCode1/2` 和零成交样本都为 `00/00`。沪市有成交对照 `510300.SH` 的日线量额均为正。 | 两个市场的正值能证明有成交。深市阶段码和快照时间本身不足以证明全部场次已收市。 |
| 12 月 8 日 34 只两层均缺 | 沪市 5 个公开日线响应无目标日。深市 29 份日报有当日记录，且两项都是 `0.00`，留存材料缺同日精确快照。 | 34 只待核实，扣除 0。 |

本次以留存响应中的代码、官方记录日期、成交原值及原审计抓取批次为证据，本机文件时间仅用于交叉核对批次时段。隔离用例可标注这批留存响应的采集时段，正式证据保留由发起请求的程序当时记录的查询时点。12 月 9 日正式 Check 的 20 条样本属于留存完整缺码清单的 35 只。阶段 1 曾将 5 只沪市 LOF 留待核实，随后人工补查了大宗成交披露。按管理员最终确认的日线口径，沪深合计 35 只均可从当天应有名单扣除，基金日线 Raw 和 ETF 日线 Silver 各应有、实际 2,091 只，已确认缺少和待核实均为 0。

<a id="fund-daily-audit-inputs"></a>

### 阶段 2 同版缺码算法

1. 新入口放在 `orchestrator.maintenance.etf_daily_no_trade_audit`。必填 `--date YYYY-MM-DD`、`--output-dir`，日期使用 Asia/Shanghai。线上需要显式提供单请求总超时 `--request-timeout-seconds`，有沪市候选时还需要提供近端日线的有限条数 `--sse-lookback-bars`。隔离回放用 `--evidence-dir` 读取已留存请求的原响应及捕获记录。中断续跑用 `--resume` 复用同一目录。只读正式事件、文件和业务事实，写入范围为本任务专用临时目录。
2. 复用 [Dagster 日审计证据读取](../../orchestrator/src/orchestrator/defs/daily_data_audit/evidence.py#L134) 的单分区选择和 Check 目标物化校验。冻结该日 ETF 日线 Silver 物化和覆盖 Check，读取 Silver 的 `dagster/input_event_pointer/raw_tushare_fund_daily` 定位原基金日线 Raw。记录物化和覆盖 Check 的运行号、事件 ID、源数据一致性 Check 结果、两份日线的内容指纹及冻结的 ETF 基础信息引用和版本。按该条覆盖 Check 的 `confirmed_business_fact_versions` 原样回读全日停牌事实编号与版本，一次按主键查询，空名单时为零次。事实版本、日期或适用代码无法核实就保留数据版本待核实。 [现有版本判断](../../orchestrator/src/orchestrator/defs/daily_data_audit/summary.py#L651)
3. 核对同日正式文件与发布版本后，复用 ETF 日线检查处理方式，两份行情分别固定到同一 DuckDB 会话的临时关系，用同一关系做内容指纹、结构、目标日和唯一键校验及差集计算。ETF 基础信息按原 `raw_snapshot_hash`、`silver_content_hash` 和 `reference_fingerprint` 校验冻结的 Raw/Silver 快照对，名单只用已验过的 Silver 行。文件是否被替换参考仓库的 `stat_version`，不得用当前最新的基础信息补证。获准的新版数据需要形成自己的报告。 [文件审计方式](../../orchestrator/src/orchestrator/defs/checks/etf_daily_checks.py#L526) · [ETF 基础信息快照核验](../../orchestrator/src/orchestrator/defs/io/etf_daily_silver_writer.py#L334) · [文件版本读取](../../orchestrator/src/orchestrator/defs/checks/daily_audit_coverage.py#L54)
4. 用覆盖 Check 的共同条件从冻结的 ETF 基础信息取得应有集合。代码后缀在沪深，`exchange` 与后缀一致，`list_status='L'`，且非空 `list_date` 不晚于目标日。当日有效的全日停牌事实仅在两层都无日线时扣除。基金类型不另加过滤。设排除既有停牌后的应有集合为 `E`，同日两层代码为 `R` 和 `S`。保存 `E − R`、`E − S`，只查 `E − (R ∪ S)`。单侧缺码由前两个差集各去掉共同缺码得到。与同版 Check 对账时统一使用扣除零成交前的计数。诊断样本仅用于交叉核对。源数据一致性失败仍保留原诊断，单侧差异照实报告，零成交结论不消除这类异常。 [共同覆盖条件](../../orchestrator/src/orchestrator/defs/io/etf_daily_silver_writer.py#L658)
5. 源请求前复核文件身份。结束和续跑时核对当日物化与 Check 标识、四个已绑定文件身份和本次候选名单，续跑重新计算同版名单。首次核对版本失败时停止官网请求。收尾发现版变时将本次覆盖结果标为待核实，保留原响应待新版本重新判断。

只读入口复用现有 Dagster PostgreSQL 只读实例工厂和物化证据读取器。数据库连接禁止自动建表，并以只读事务打开。两份日线用任务目录的无磁盘溢出 DuckDB 连接核验，沿用现有基金日线覆盖计算，另读该计算的完整缺码集合。精确停牌版本查询使用已确认业务事实登记库的现有只读连接。隔离测试用本机临时实例、临时 Lake 及用户已留存的官网证据，现有正式资产、作业、传感器、Check 和日报不接入新工具。

<a id="fund-daily-audit-baseline"></a>

旧覆盖 Check 直接取 `expected_code_count`、`raw_matching_code_count`、`missing_expected_code_count` 和 `silver_extra_code_count`。新版覆盖 Check 的 `verification_status=evaluated` 时，应有数取 `eligible_before_no_trade_count`，原 Silver 缺少数取顶层 `missing_expected_code_count + no_trade_count`，Raw 匹配数与 Silver 多余数沿用顶层字段。被扣除的代码两层都无记录，所以只需还原应有数和缺少数。新版元数据缺失该组字段、状态未评估、两组计数自相矛盾或与同版文件重算不符时，标为输入待核实并停止请求。验收用 12 月 9 日的 2,126、2,091 和 35 验证，旧告警和扣除后的新版结果应得到同一份候选名单。

### 阶段 2 官网请求与判定

<a id="fund-daily-same-day-capture"></a>

**日常在目标交易日收市后取证。** 运营在北京时间 15:30 后，待当天基金日线 Raw、ETF 日线 Silver 及覆盖 Check 的同版输入齐全时，用现有只读入口查询当天两层共同缺码，并将原响应、回执及报告一起保存。请求时间由工具自动记录，运营以当日在线报告办理，无需另行逐条补证。沪市日线窗口即使包含其他日期也只取目标日，深市精确快照按返回的证券代码及日期核验。官网未提供目标日或缺少合格的原值时保留待核实。后续复查优先用当日留存证据。官网可能随行情切换而停止返回此前的零成交记录，历史查询结果用于有独立证据的个案复查。正式 Check 和日报继续读取已登记结果。

| 市场 | 请求和证据 |
|---|---|
| 上交所 | 对候选调用 `https://yunhq.sse.com.cn:32042/v1/sh1/dayk/{code}`，参数 `begin=-N`、`end=-1`、`select=date,close,volume,amount`，其中 `N` 为运行者显式给定的近端日线条数。按实际返回的 `code` 和记录日期匹配唯一一行，使用原始量额。现行常规安排以北京时间 15:30 后采集的目标日日线为证据，15:30 是适用 ETF 盘后固定价格交易的结束时间。每个代码只请求这一个日线窗口。若两项精确值均为 0，按零成交处理。有效正成交值判有成交。原始量额缺失、盘中抓取或未命中目标日时保留待核实。 [上交所基金日线入口](https://star.sse.com.cn/assortment/fund/lof/market/) · [上交所交易规则第 3.7 节](https://www.sse.com.cn/lawandrules/sselawsrules2025/stocks/exchange/c/c_20260424_10816482.shtml) |
| 深交所 | 对候选调用 `https://www.szse.cn/api/report/ShowReport/data`，使用 `SHOWTYPE=JSON`、`CATALOGID=1815_stock_snapshot`、`TABKEY=tab2`、`PAGENO=1`、`txtDMorJC=code`，`txtBeginDate` 与 `txtEndDate` 均为目标日。核对报表身份、单页及唯一准确的 `jyrq/zqdm`。量额为正可确认有成交。两项均显示 `0.00` 时，再请求 `https://www.szse.cn/api/market/ssjjhq/getTimeData`，使用 `marketId=1` 和 `code`，优先复用同日已留存的收市快照。现行常规交易安排用北京时间 15:30 后的采集时点，核对 `data.code` 及 `data.marketTime`。普通 LOF 的快照须到当日 15:00，适用 ETF 盘后固定价格交易的证券须有已覆盖该场次的快照，例如当日 15:30 的完整字段。`amount=0`、`volume` 明确为 0 或 `null`、`now=null`、`volumeAhT=0`、`amountAhT=0`，且日报两项均为 `0.00` 时判零成交。明确成交的精确字段可证明有成交，包括日报舍入为零的微量成交。如果同日证据有不能由精度差异解释的冲突，则待核实。 [深交所行情入口](https://www.szse.cn/market/trend/index.html) · [深交所交易规则第 3.6 节](https://docs.static.szse.cn/www/lawrules/rule/trade/current/W020260424690713155663.pdf) |

每条请求按响应实际日期及证券代码校验。缺目标日、错误代码、无法解析的字段、空响应、请求失败以及无法确认行情已收市时，均保留待核实。现行标准时段的依据是 2026 年 7 月 6 日起生效的交易规则。目标日碰到已知临时交易安排或未验证的历史规则时，使用已核实的源证据，否则待核实。累计量额按原精度解析，字段缺失和 JSON `null` 分开。前收、今收相等、报买报卖、阶段码及其他交易日的数据不单独参与零成交判定。官网结果用于覆盖判断，Tushare 无返回只在另有授权的归因检查中解释。

深市同日有效报价的证券简称明确标有 LOF 时，采用 LOF 的收市时点。其余证券的快照按 15:30 核验收市时点。12 月 9 日的 30 只深市样本均由深交所响应的简称明确标为 LOF。

### 单日报告与恢复

请求开始前写 `report.partial.json`。每次尝试先记请求标识和开始时间，取得结果后把原响应和摘要落在 `responses/` 下，再更新草稿。摘要记录实际发送时间、取得响应时间和 SHA-256。各文件用同目录临时文件和原子替换提交。异常中断留下草稿，已开始但无完整响应的项按已尝试计入上次预算。下一次同日重建并核对输入身份、候选名单和原响应 SHA-256。原响应和摘要均已保存而草稿尚未更新时，从摘要恢复该项判定。只补缺少可用证据且仍在预算内的请求。发现输入换版时保留旧版草稿，用新目录重查。

| `report.json` 首版字段 | 约定 |
|---|---|
| `schema_version`、`trade_date`、`run_status`、`started_at`、`finished_at` | `schema_version=1`，两时间字段带时区。`run_status` 为 `complete` 或 `input_unverified`，中断仅保留草稿及 `in_progress` 状态。已尝试、证据不足的候选属于待核实，允许完整报告包含待核实。 |
| `inputs` | ETF 日线 Silver 及基金日线 Raw 物化 ID、覆盖 Check 的执行记录 ID 和运行号、源数据一致性 Check 的执行记录 ID 和结果、两份日线的内容指纹、冻结 ETF 基础信息的两份快照 URI、Raw/Silver 快照版本及引用指纹，以及分别绑定的四份文件身份、全日停牌事实版本和覆盖规则版本。 |
| `counts`、`raw_missing_codes`、`silver_missing_codes`、`candidates[]` | 保存完整排序缺码清单及各层原应有数、原实有数、单侧缺码数、多余数和各类候选数。候选逐只含 `ts_code`、`status`（`no_trade`、`traded`、`unverified`）、`reason_code`、`evidence[]`。候选集合必须等于两层缺码交集，且等于三类代码去重后的并集。两层扣除后应有数仅减去 `no_trade`。版本待核实时，无法证明的计数为 `null`。 |
| `candidates[].evidence[]` | 每个响应写入 `schema_version`、`publisher`、`url`、`request_params`、`ts_code`、`trade_date`、`queried_at`、`official_date_or_time`、`close_proof`（时段来源、适用结束时间、采集和快照时间）、`source_fields`（原字段、原类型、原值、单位）、`response_path`、`response_sha256`。响应路径以报告目录为相对根。候选状态和证据来源必须可用这些字段复算。后续登记用报告文件字节算 `report_sha256`，报告内不写自身哈希。 |
| `requests` | 保存本次请求计划、单请求超时、本次及累计实际请求次数，按市场和来源拆分。每个已尝试的请求均记录成功、超时或其他失败。默认串行，无自动重试、重定向跟随或分页补拉。官网快照滚到其他日期时本次待核实，不能以重复请求消除错日。 |

收尾从草稿和保存的原响应核对分组、计数、同版输入及摘要，原子写 `report.json`，完成后再清理草稿。版本无法验证时可写出 `input_unverified` 的诊断报告。后续正式登记只接受 `complete` 且逐项收市证据有效的报告。登记时将候选的 `status` 写入证据的 `trade_status`，附上完整报告的 SHA-256。

离线回放目录使用同日报告的证据清单和原响应。读取其中的接口、参数、采集时点和摘要，从原响应复算结果。旧留存样本可在隔离测试中用已知批次时段构造回放清单。报告以 `requests.mode` 标明线上采集 `online` 或离线回放 `replay`。离线回放的网络请求为零，回放报告用于验收。

### 正常执行、续跑和验收预算

| 环节 | 上界与依据 |
|---|---|
| DG 和文件 | 一次一个交易日，按两层分区读发布及 Check，读一对冻结 ETF 基础信息快照，合计四个正式文件路径。按需一次批量读业务事实的指定版本。两份行情每次各形成一个临时关系，复用该关系计算指纹和集合。继续执行的文件和事件范围同首轮。最后读回按同日事件与四个文件身份验证，汇总复用已保存的结果。 |
| 官网首轮 | 设沪市及深市共同缺码数分别为 `H`、`S`。沪市每只最多一次日线请求，深市每只一次日报，只有报表两项均为零且缺少保存的同日精确证据才补一次快照，合计至多 `H + 2 × S`。12 月 9 日为 `5 + 2 × 30 = 65` 次，12 月 8 日同规模估算为 `5 + 2 × 29 = 63` 次，各为首轮上界。零候选为零次。大宗成交专项请求为零次。 |
| 单次时间和续跑 | 每个 HTTP 请求整体由运行者显式给定的秒数 `T` 限制，含连接、接收和完整响应读取。串行首轮的网络等待上界为 `(H + 2 × S) × T` 秒，另计本地读写。无已测的默认超时。续跑一次的请求上界为尚未取得可用证据的沪市窗口数、深市日报数、仍可能需要的深市快照数之和，网络等待按该数乘 `T`，每次由报告单独记录。 |
| 证据验收 | 留存响应回放为零次官网请求。后续获准的单次真实合同验证可用沪市有成交样本一次请求，深市有成交且含盘后数据的样本两次请求，共至多 3 次，此项单列。12 月 9 日原文件的首尾保存时间相差约 137 秒，覆盖两市场候选和对照的 68 份响应。这是既有批次跨度，未量得单请求时延。 |

### 阶段 2 开工评审与验收

| 场景 | 应看到的结果 |
|---|---|
| 12 月 9 日留存证据回放 | 同版候选为 35 只，沪市 5 只仅凭合格的同日收市日线判定，深市 30 只用同日报道和精确快照判定。35 只均按零成交处理，两层各应有、实际 2,091 只，已确认缺少和待核实均为 0。留存回放使用完整候选清单，正式 Check 的 20 条诊断样本仅作对照。 |
| 12 月 7 日及 8 日留存证据回放 | 沪市货币 ETF `511930.SH` 的同日收市日线原始成交量、成交额均为零，按零成交处理。12 月 8 日 34 只均待核实，零扣除。两日结果均不得跨日沿用。 |
| 有成交、只缺一层、证据反例 | 分别用 `510300.SH`、`159919.SZ` 的留存正值在隔离样本移去两层日线，仍报告已确认缺少。覆盖仅缺 Raw、仅缺 Silver、月份滚动、盘中零、错日、错码、舍入零、报价未覆盖盘后、官方数据冲突和证据缺失。零成交不得消除单层差异。 |
| 同版、恢复与边界 | 隔离输入覆盖旧告警、基础信息换版、任一日线文件在读取或请求期间替换、全日停牌事实更正后按原版本重现、候选为空、截断响应、部分请求失败和中断续跑。验收检查请求次数、状态、原始证据摘要和目录写入边界。 |

管理员已确认阶段 2 的日线零成交口径并授权开发。开发范围为只读入口、同版计算及必要的证据读取与隔离测试，使用现有生产者的校验函数和 DuckDB 连接约束。12 月 9 日以 35 只均按零成交处理为验收预期。新增入口测试，并回归 [ETF 日线 Silver 检查](../../orchestrator/tests/test_etf_daily_silver_checks.py)、[ETF 日线 Silver 文件](../../orchestrator/tests/test_etf_daily_silver_writer.py)及[日审计证据](../../orchestrator/tests/test_daily_data_audit_evidence.py)。正式 Check、日报与登记库写入留在后续阶段。

<a id="fund-daily-stage2-isolated-results"></a>

### 阶段 2 隔离验收结果

单日只读入口为 [`orchestrator.maintenance.etf_daily_no_trade_audit`](../../orchestrator/src/orchestrator/maintenance/etf_daily_no_trade_audit.py)。隔离测试使用实际 Dagster 事件记录和由现有生产者合同生成的临时 Parquet。旧 Check 和新版 Check 指向同一物化时，扣除前的对账计数与候选名单一致。测试另覆盖文件替换、只缺一层、盘中零值、部分查询失败和中断续跑。临时 PostgreSQL 核验停牌事实撤销后仍可按原版本读取。 [隔离入口测试](../../orchestrator/tests/test_etf_daily_no_trade_audit.py) · [事实版本测试](../../orchestrator/tests/test_confirmed_business_facts.py)

用留存官网响应从实际命令入口回放。隔离 Lake 和 DG 事件按原日覆盖计数构造，官网原响应由工具重新解析。12 月 9 日沪市 5 只、深市 30 只均按零成交处理，两层各应有和实际 2,091 只。12 月 8 日 34 只仍待核实。12 月 7 日的 1 只按零成交处理。三次回放的新增官网请求均为零。实时官网最小验证、正式 Check 重查及事实登记尚待对应授权。

<a id="fund-daily-stage3-readiness"></a>

### 阶段 3 开工复核（2026-12-11）

**沪深交易所实时取证。** 北京时间 12 月 11 日 00:15:53 至 00:15:54，通过现有阶段 2 请求和判定逻辑查询 12 月 10 日收市行情。只发起以下 3 次请求，均收到有效响应。复核了原响应内容和 SHA-256。大宗成交专项查询为零。

| 样本 | 官网实际返回 | 预期和实际判定 |
|---|---|---|
| 上交所 `501222.SH` | `dayk` 中唯一的 12 月 10 日记录，原成交量、成交额均为 0 | 1 次日线请求，确认零成交 |
| 深交所 `160621.SZ` | 当日日报 `cjgs`、`cjje` 均为 `0.00`，因此程序继续查同一代码的精确快照。快照为 12 月 10 日 15:00，当日 LOF 收市。原值 `amount=0.0`、`volume=null`、`now=null`、`amountAhT=0.0`、`volumeAhT=0` | 先判需要精确快照，收到同日快照后确认零成交。日报、快照各 1 次 |

**12 月 9 日正式文件与留存响应对账。** 从基金日线 Raw 物化 `8645796` 和 ETF 日线 Silver 物化 `8645934` 读取原发布证据，确认 Silver 的 Raw 输入引用指向该原始物化。覆盖 Check 为 `1939606`，同批 Silver 源数据一致性 Check `1939610` 通过。用现有只读入口核对两份日线内容指纹、冻结的两份 ETF 基础信息快照和原覆盖 Check 引用的两条全日停牌事实第 1 版（`512970.SH`、`530080.SH`）。核验开始和结束时的文件身份与事件绑定一致。

| 核对项 | 读回结果 |
|---|---|
| 基金日线 Raw 内容指纹 | `bc9371212c315e6f20fe355647a7493cb63e1e88976e87ccc1fac413b88d64de` |
| ETF 日线 Silver 内容指纹 | `eb0a8c051d340742694aa59ec3df14d3079a29df8f6e8014c3866e4f06c9ecf7` |
| 冻结的 ETF 基础信息引用指纹 | `5d395963f12dc42a80a911a428750dd1b66d34695682e09db2095d0d856b6556` |
| 两层完整缺码 | 各缺 35 只，交集 35 只，单侧差异为 0。两层集合各自与原留存名单逐只相等。原 Check 展示的 20 条为诊断样本 |
| 留存响应 | 5 份沪市日线、30 份深市日报和 30 份深市精确快照。65 份回放响应均与原文件逐字节相同，SHA-256 均通过，新增官网请求为 0 |
| 重算口径 | 扣除前应有 2,126 只。扣除 35 只零成交后，两层各应有、实有 2,091 只，已确认缺少及待核实均为 0。基金日线 Raw 的 115 个名单外代码保留原诊断，ETF 日线 Silver 的多余代码为 0 |

两层共同缺码的沪市名单为 `501028.SH`、`501061.SH`、`501064.SH`、`501071.SH`、`501222.SH`。深市名单为 `160322.SZ`、`160518.SZ`、`160611.SZ`、`160616.SZ`、`160618.SZ`、`160621.SZ`、`160622.SZ`、`160641.SZ`、`160806.SZ`、`161019.SZ`、`161219.SZ`、`161232.SZ`、`161626.SZ`、`161706.SZ`、`161811.SZ`、`161908.SZ`、`162108.SZ`、`162215.SZ`、`162216.SZ`、`162712.SZ`、`164105.SZ`、`164606.SZ`、`165311.SZ`、`165511.SZ`、`165515.SZ`、`166008.SZ`、`166401.SZ`、`167001.SZ`、`169104.SZ`、`169105.SZ`。

12 月 9 日留存原响应的文件保存时段为次日 00:07:37 至 00:09:54，原批次于 00:10:17 完成。回放清单的时间来自原文件保存时间。正式 DG 同版回放用于阶段 3 隔离验收。阶段 4 采用后续获准交易日当天收市后生成的在线报告和原始响应。

阶段 3 复核通过。实时样本验证了沪深取证分支，正式同版回放验证了单日报告的完整候选名单、原响应和分组。接入开发需另获授权。实际登记和正式单日复查在阶段 4 执行。本次复核只读取正式数据，无事实登记、正式 Check 执行或日报刷新。

<a id="fund-daily-formal-coverage-check"></a>

### 正式 ETF 日线覆盖 Check 与日审计接入

让同一条覆盖 Check 明确区分正常无日线、已确认缺口和待核实。接入范围为当日基金日线 Raw 和 ETF 日线 Silver 的覆盖结果。开工前，首步须交付经过验收的单日报告合同，能够证明用的是已收市的交易所记录、同版文件的完整候选名单，并能按报告中保存的原值复算结论。接入继续使用现有 Check 名称 `silver_etf_daily_basic_coverage_check`、单交易日分区、`WARN` 及 `blocking=False`。行情生产、Raw 准入、Silver 源数据一致性、全日停牌规则、复权因子覆盖、Bootstrap 和 sensor 编排沿用现行合同。 [ETF 日线及复权因子 Check](../../orchestrator/src/orchestrator/defs/checks/etf_daily_checks.py#L1284)

#### 成交证据登记与读取

1. 复用本机 `goldenshare_lake_meta.public.confirmed_business_facts`。已确认记录使用 `subject_type=listed_fund`、`fact_type=fund_daily_exchange_trade`，`subject_key` 为含市场后缀的证券代码，ETF 和 LOF 均使用该对象类型。记录按上海日期生效，起点为交易日零点，结束为次日零点且不含次日。按阶段 2 的日线覆盖判定口径登记有足够证据的 `no_trade` 或 `traded`。证据不足时在只读报告中保留待核实。
2. 使用现有 `evidence` JSON 数组保存官网证据。每个交易所响应保留 `schema_version=1`、`trade_status`、`publisher`、`url`、`request_params`、`ts_code`、`trade_date`、`queried_at`、`official_date_or_time`、`close_proof`（可复核的收市依据及原值）、`source_fields`（用于判定的原字段、原值和单位）、`response_sha256` 及 `report_sha256`。保留原有精度，区分空值和零。精确成交字段和用于确认收市的字段须能从登记记录读回，报告校验值用于追溯提交批次。深交所确认零成交时一并保留依照首步合同使用的日报和精确收市响应字段。历史回看不依赖官网还保留同日快照或本机临时文件仍存在。 [登记库表结构](../../orchestrator/sql/create_confirmed_business_facts.sql)
3. 获准的运营人员用拟新增的 `confirmed_business_facts_cli record-fund-trade-observations --date YYYY-MM-DD --report PATH` 提交。接受一份与目标日相符且通过首步合同校验的完整报告，只入库其中已核实的候选。登记前核对报告中的分组和代码全集，按原响应摘要、原字段及收市依据复验每项结论。查询时间须能追溯到发出请求时的原记录，只有按文件时间重建的捕获清单用于隔离验收。报告有缺页、未完成、结构不一致或结论与证据不符时整份退回。报告完整但存在证据不足的代码时可登记其中已核实项。写入使用现有单独的登记库写入身份，Dagster Check 复用其只读资源。旧 ETF 公告事实的命令选项及 `fund-status` 查询范围保持现行规则。
4. 同一日同一代码只有一条事实版本链。新类型以 `uuid5(NAMESPACE_URL, "urn:goldenshare:listed-fund:fund-daily-exchange-trade:{YYYY-MM-DD}:{ts_code}")` 生成固定 `fact_id`，用现有 `(fact_id, revision)` 主键定位。每只一笔短事务，结果输出代码、编号、版本和处理状态。重复提交时，当前版本的成交结论和官方判定字段相同则复用该版本，查询时间、响应包装和报告文件哈希的变化本身不产生新版本。不同结论或判定字段有改动由运营人员核对后，用专用更正或撤销命令按 `fact_id`、`expected_revision` 追加版本。撤销后的恢复也须显式更正并附新的完整证据。日期或代码登记错时撤销原记录，再登记正确的日期和代码。重复或中断后按固定编号读回已提交版本，只继续未提交的记录。版本冲突以最新记录为依据，禁止覆盖已有版本。实际更正与撤销的入口、事务和旧类型解码兼容见[登记库 LLD](dagster-confirmed-business-facts-low-level-design-v1.md#fund-daily-trade-observation-registry)。
5. Check 只为当天两层均缺的代码构造上述编号，一次批量按主键取各编号的最新版本。在同一条查询取得本次使用的版本，先选最新版本再判断其是否撤销，并校验事实类型、代码、上海日期和收市证据。撤销、无记录、该条证据无效或读取失败的候选均为待核实。整批查失败时仍保留已由文件证实的层间差异，登记库恢复后可重查。基金全日停牌事实的已有查询和失败规则照常生效。 [现有登记库资源](../../orchestrator/src/orchestrator/defs/resources.py#L54) · [登记库连接与事务](../../orchestrator/src/orchestrator/defs/confirmed_business_facts.py#L131)

<a id="fund-daily-coverage-precedence"></a>

#### 两层计数和状态

在 [现有覆盖计算](../../orchestrator/src/orchestrator/defs/io/etf_daily_silver_writer.py#L658) 复用同批冻结的 ETF 基础信息、上市规则和全日停牌排除规则。设排除全日停牌后的应有代码集合为 `E`，实际 Raw 和 Silver 代码集合分别为 `R` 和 `S`。仅对 `E − (R ∪ S)` 查询成交证据，将它完整分为确认零成交 `Z`、确认有成交 `G`、待核实 `U`。确认零成交的代码才会从应有集合移除。两层各以 `|E − Z|` 为应有数，以本层与 `E − Z` 的交集数为实际数。

| 项目 | 基金日线 Raw | ETF 日线 Silver |
|---|---|---|
| 已确认缺少 | `G ∪ ((E ∩ S) − R)` | `G ∪ ((E ∩ R) − S)` |
| 待核实代码 | `U` | `U` |
| 应有范围外的代码 | 计入原 Raw 诊断，沿用 Raw 镜像口径 | 沿用 Silver 多余代码判断 |

每层应有数等于实际数、该层已确认缺少数、待核实数三项之和。同一日仅一层有记录的代码按缺失层计入已确认缺少，官网零成交记录不抵消差异。已有源数据一致性 Check 的结果、诊断和证据继续单独呈现。

| 本次覆盖结果 | 正式覆盖 Check | 日审计的两层分别计算 |
|---|---|---|
| 应有代码全部匹配，或缺码均已确认零成交，且无覆盖差异 | `passed=True`，说明已扣除的零成交数 | `complete / check_passed`。前提是该行原有文件、版本和适用检查已经核实 |
| 只有待核实代码 | `passed=False`、`WARN`，说明待核实数量和原因 | `pending / not_verified`（页面显示「待系统核验」），已确认缺少数为 0，说明中显示待核实数 |
| 有已确认缺少或 Silver 多余，待核实数为 0 或非 0 | `passed=False`、`WARN`，同时给出已确认差异和待核实数量 | 有已确认差异的层为 `gap / coverage_gap`，同时显示待核实数。另一层仍按自身结果判定 |
| 文件、物化或冻结名单无法绑定 | `passed=False`、`WARN`，保留原诊断或标明版本不匹配 | 本次覆盖结论为 `pending`，缺少文件证据用 `not_verified`，版本不符用 `version_mismatch`。无法证明的计数为 `null` |

**日审计按层依序判断。**

1. 保留现有不适用判断。对适用行，先核对目标日期、两层物化和输入引用、冻结的 ETF 基础信息、覆盖 Check 所指向的版本及分组是否合法。没有可用证据时为 `pending / not_verified`，版本不匹配时为 `pending / version_mismatch`。无法证明的覆盖计数填 `null`。仅有旧版覆盖结果时按下文的旧事件规则处理。
2. 同版分组有效时，先认定本层已确认的差异。该层已确认缺少大于 0，或 ETF 日线 Silver 多余大于 0，即为 `gap / coverage_gap`。同时展示本层已确认缺少和待核实数量。原阻断检查失败或缺记录时，保留已经由同版文件证实的缺口及原诊断。
3. 本层没有已确认差异且待核实数量大于 0，标为 `pending / not_verified`，`missing_count=0`。仅成交事实查询失败时，两层共同候选为待核实，单侧差异仍按上一步判定。原有全日停牌事实查询失败时按原规则保留诊断，无法证明的分组不产生覆盖计数。
4. 本层无已确认差异且待核实为 0，才检查是否满足该层原有齐备条件。基金日线 Raw 要有其适用的同版检查证据。ETF 日线 Silver 还须有原物化同批通过的源数据一致性 Check，并满足该层其余适用的阻断检查。满足时为 `complete / check_passed`，否则为 `pending / not_verified` 并展示原诊断。另一层的结果按自身判定，Silver 的一致性失败或无可用记录不会撤销 Raw 已经有证据的结论。

[现行日报](../../orchestrator/src/orchestrator/defs/daily_data_audit/summary.py#L651) 在 Silver 源数据一致性未通过或无记录时会提前结束两层覆盖判断，且现有覆盖 helper 只有齐备和缺口两种输出。阶段 3 接入须让证据绑定、各层差异和阻断检查按上述顺序求值，同时保留复权因子共用路径的现行语义。

#### Check 元数据与日报复查

1. ETF 日线覆盖 Check 先从当日 Silver 物化保存的输入引用定位 Raw，再绑定该次冻结的 ETF 基础信息。日线 Raw 和 Silver 沿用现有 ETF 复权因子 Check 的单会话临时表方式，将目标分区各读一次，同一份临时关系用于既有内容指纹计算和代码差集，避免文件替换使两次读到不同版本。ETF 基础信息使用现有按内容寻址的快照校验，覆盖名单取该次已验证的快照。比较实际读到的内容指纹和物化记录后再采用分组。当日检查后的新物化由日报的版本校验识别。 [现有文件审计与临时关系](../../orchestrator/src/orchestrator/defs/checks/etf_daily_checks.py#L526) · [ETF 基础信息快照核验](../../orchestrator/src/orchestrator/defs/io/etf_daily_silver_writer.py#L334)
2. 由 [ETF 日线 Check 结果构建](../../orchestrator/src/orchestrator/defs/checks/etf_daily_checks.py#L1003) 在这条日线覆盖 Check 写入 JSON 元数据 `goldenshare/fund_daily_coverage_verification`。首版始终包含 `schema_version=1`、`trade_date` 和 `verification_status`（`evaluated`、`not_verified` 或 `version_mismatch`）。有同版文件和可用名单时为 `evaluated`，并写入 `raw_materialization_id`、`silver_materialization_id`、`eligible_before_no_trade_count`、`no_trade_count`、`evidence_read_status`（`not_needed`、`read` 或 `unavailable`）、`raw`、`silver` 和 `evidence_refs[]`。两个层对象各含 `expected_count`、`actual_count`、`confirmed_missing_count`、`pending_count`、`extra_count` 及按原因分列的限长样本，复用现有样本上限。样本沿用 `ts_code` 和 `reason_code`，区分有成交、仅一层缺、无登记、已撤销、证据无效及登记库不可读。引用包含所有采用的 `ts_code`、`trade_status`、`fact_id` 和 `revision`。使用既有 `raw_content_hash`、`silver_content_hash`、`basic_silver_content_hash`、`basic_reference_fingerprint` 绑定同批文件。原 `confirmed_business_fact_versions` 仍记录全日停牌事实。原 `missing_expected_code_count` 记录扣除已确认零成交后的 Silver 物理缺少数，即已确认缺少加待核实。文件、物化或名单无法核实而无法分组时只写基础字段，沿用 Check 的诊断字段说明原因。
3. [现有日报 `_etf_daily`](../../orchestrator/src/orchestrator/defs/daily_data_audit/summary.py#L651) 验证当日两项物化 ID、Silver 记录中的 Raw 输入引用、Check 关联的 Silver 物化及三份覆盖输入的版本。要求原有 Raw 同版检查证据，使用与 Silver 物化同批的源数据一致性结果判定 Silver 是否可以标齐备。核对新元数据的日期、两层计数关系和证据引用，零成交的引用数须等于 `no_trade_count`，有成交的引用数不得超过任一层已确认缺少数，引用按代码去重。覆盖 Check 只重跑时同样验证实际读取指纹，旧版文件的结果不能用于新物化。公告停牌与交易所成交事实均记录使用的版本。新 Check 使用当前事实版本，历史 Check 和日报依靠原 `fact_id:revision` 回看当时证据。日报仅消费 Check 当时写下的版本，不另取事实当前版本修改历史解释。
4. 日报沿用现有 `completeness` 结构。各行 `reason.message` 写明基于 ETF 基础信息名单核对，给出已确认缺少和待核实两类数量。把 `confirmed_missing_count` 写入 `missing_count`，基金日线 Raw 继续按现有镜像口径输出覆盖 `extra_count=0`，保留 Check 中的 Raw 额外代码诊断。样本分原因展示，`exceptions` 保留采纳的零成交事实版本，`evidence` 指向覆盖 Check。更新状态仍按实际交付时间判断。已有日报和 Check 事件保留，按当时规则展示。新汇总若只有旧 Check，旧通过结果可在原版本验证后继续使用。旧缺码告警没有证据分组时，缺少部分标待核实，已能从原同版检查独立确认的差异保留。新版 Check 的分组缺失或校验失败时按本次诊断标待核实。 [日报字段与接入](dagster-daily-data-audit-low-level-design-v1.md#fund-daily-coverage-audit) · [现有详情页](../../../wealth/src/pages/data-center/DataAuditPage.tsx#L205)
5. 事实登记、更正或撤销之后，先读取已有运行，获准时仅在 `silver_etf_daily_update_job` 为目标日期重查上述覆盖 Check。使用空资产选择，先预览执行计划确认唯一一步。新 Check 成功生成后，由现有刷新传感器在其已启用且目标日在现有范围内时发现结果，或在已有当天日报时按授权运行 `daily_data_audit_summary_job`，填写该日 `business_date` 和 `changed_asset_keys=["silver_etf_daily"]`。现有依赖展开会同时复查 Raw 和 Silver，其余行按既有依赖规则处理。无当天日报时使用现有单日补生成流程。中断先查本日 Check 记录和最新成功日报所引用的检查事件，已完成相同步骤可复用。正式文件改版时以新版本重查，保留此前 Check 和日报。 [现有日报配置及刷新](../../orchestrator/src/orchestrator/defs/daily_data_audit/jobs.py#L144)

#### 读取预算和验收

阶段 3 按已确认设计开发。登记 CLI 复用阶段 2 的响应解析和原请求回执，校验完整报告后通过 `confirmed_business_facts.py` 逐代码提交。共用的交易所字段判定放在独立模块，现有请求入口仍由维护工具调用。Check 在 `etf_daily_checks.py` 绑定发布版本、复用覆盖 SQL 和登记库只读资源，日审计在 `daily_data_audit/summary.py` 校验事件字段并按层判定。现有作业和资产生产路径保持原选择和原字段合同。报告回执读回须核对代码、来源、请求参数、实际发出及收到的时点和原响应摘要。缺失原请求记录的回放用于隔离样本。

Check 限一个交易日的两份行情分区文件和一对冻结的 ETF 基础信息快照。基础信息 Raw 只用于现有快照校验，基础信息 Silver 参与覆盖计算。会话临时表行数等于当日两份行情文件的行数之和，分组只读完整的两层均缺代码。空集合时增加零次登记库查询，非空时增加一次批量查询，返回版本数不超过候选数。正式 Check 和日报的新增官网请求均为零。12 月 9 日有 35 只候选，获准登记时上界为 35 笔逐代码事务，Check 上界为查询 35 个编号、读回 35 条有效版本。中断后读回已提交版本，再提交剩余项。一次重查的文件、查询和返回范围与首轮相同。最终验收读回当日已保存的证据版本、一条新 Check 和一份最新成功日报，核对原文件身份。沿用登记库现有 10 秒连接超时。批量查询的耗时、Check 用时和输出大小在隔离测试记录空集合、35 项和中断恢复三个样本，以原 Check 的同日耗时作对照。现阶段只有范围和次数预算，实际耗时待验证。

| 验收场景 | 独立证据和预期 |
|---|---|
| 2026-12-09 按同日收市行情验收 | 采用 35 只与原物化日期相符的行情证据。原应有 2,126，扣除后两层应有、实际均为 2,091，已确认缺少和待核实均为 0。Check 通过，引用 35 条证据版本，日报两层显示齐备。 |
| 2026-12-08 证据不足 | 用当日 34 只缺码及已留存的来源响应验证。缺目标日或只有舍入值而无同日精确证据时，待核实 34，只扣除有有效证据的代码，本样本扣除 0。Check WARN，日报两层待核实。 |
| 有成交及混合情况 | 用已证实有成交的 `510300.SH` 的同日官网记录，隔离移去两层日线，断言两层各缺 1。再加入一只证据不足的候选，两层仍报缺口，各显示已确认缺 1、待核实 1。只加入待核实候选时两层均待核实，`missing_count=0`。 |
| 仅缺基金日线 Raw | 两只应有代码中只移去 Raw 的一只，Silver 保留。即使该代码已有零成交证据，Raw 仍报缺口，已确认缺 1。Silver 原源数据一致性失败或缺记录时显示待系统核验并保留诊断，该层缺少为 0。 |
| 仅缺 ETF 日线 Silver | 两只应有代码中只移去 Silver 的一只，Raw 保留。Silver 即使源数据一致性失败仍报缺口，已确认缺 1，并保留原诊断。Raw 同版检查通过时齐备。 |
| 覆盖无差异但有检查未通过 | 两层名单均齐或共同缺码全部确认零成交。覆盖 Check 可通过。Silver 源数据一致性失败、缺失或只读到其他物化的结果时，Silver 待系统核验，Raw 自身证据齐全时仍齐备。另验证任一层适用的其他阻断检查失败、缺失或不匹配时，该层不能标齐备。 |
| 版本不符、旧事件及查询故障 | 故意使用错误的 Raw 引用、文件指纹、冻结名单或分组计数，断言结果待核实且不采信计数。旧通过结果仅在原版本核实后采用。只有旧缺码告警时，未独立证实的缺码为待核实。仅成交证据查询失败时保留已证实的单层缺口。原全日停牌和复权因子路径通过回归。 |
| 报告可以复核 | 用实际线上请求保存的查询时点和原响应验证证据字段。用 12 月 9 日同版回放完整复算 35 只。将任一响应摘要、代码、日期、查询时点或分组改错，以及仅用文件保存时间作为原查询记录的报告，均不能用于正式登记。 |
| 证据和版本 | 盘中零值、舍入零值、错日、错代码、矛盾证据、登记库故障分别覆盖。验证重试复用、回滚后续跑、撤销与恢复只影响该代码该日。更正后已保存 Check 仍能读回原版本，当前 Check 使用新版本。验证新日报拒绝重复、残缺或版本不符的元数据，文件换版后不沿用旧结论，候选为空无额外查询。 |
| 正式最小验收，另行授权 | 选后续一个有共同缺码的获准交易日。当天收市后先核对同版文件及完整缺码，再在线取证。根据当日原响应复算零成交、有成交和待核实数量，登记已确认结果，只重查覆盖 Check，刷新该日基金日线 Raw 和 ETF 日线 Silver 两行。读回新 Check 和日报，对照本次应有、实有和两类缺码数，并核对原源数据一致性记录与文件指纹。正式 Check 重查应只生成覆盖 Check 记录，原告警继续可查。 |

对应隔离测试在 [业务事实](../../orchestrator/tests/test_confirmed_business_facts.py)、[ETF 日线覆盖](../../orchestrator/tests/test_etf_daily_silver_checks.py) 和[日报证据](../../orchestrator/tests/test_daily_data_audit_evidence.py) 中补齐。用已核实的官网记录和独立的预期计数验证，隔离 PostgreSQL 用于验证实际版本读写，隔离 DG 实例用于验证 Check 选择与日报生成。

<a id="fund-daily-stage3-validation"></a>

### 阶段 3 实现与隔离验收（2026-12-11）

- [登记入口](../../orchestrator/src/orchestrator/defs/confirmed_business_facts_cli.py) 从阶段 2 在线报告及原请求回执复算收市结论，通过现有登记库按日和代码追加版本。隔离 PostgreSQL 验证逐代码提交中断后续跑、重提复用、预期版本冲突、撤销后须显式恢复和历史版本读取。留存回放用来验收读取与判定，原始查询时点无法追溯时无法通过登记入口。
- [覆盖 Check](../../orchestrator/src/orchestrator/defs/checks/etf_daily_checks.py) 核对原物化、输入指纹和冻结名单，在单会话中复用两份日线，只为共同缺码读取成交证据。Check 使用原名称、分区及非阻断级别。隔离 DG 的空资产选择实跑只生成覆盖 Check 记录，无物化。
- [日审计](../../orchestrator/src/orchestrator/defs/daily_data_audit/summary.py) 按层采用覆盖分组并单独核对原阻断检查。隔离 DG 用既有日报入口刷新同日 Raw 和 Silver，验证零成交时两层齐备、撤销后待核实、改判有成交后两层各报缺少 1 只。旧 Check 无完整名单时，两层缺码总数之差只用于证明单侧差异的下界，剩余缺码保留待核实。

使用临时 PostgreSQL、临时 Dagster 实例和符合现有合同的隔离文件测量。35 只样本复用 12 月 9 日的真实留存响应及原应有和实际行数，正式文件没有被用于测试。旧版和新版各执行一次相同隔离输入的覆盖检查，从开始读取证据到构造 Check 结果计时。

| 情况 | 基金日线 Raw / ETF 日线 Silver 行数 | 原 Check / 新 Check | 新增成交证据读取 |
|---|---:|---:|---|
| 无共同缺码 | 2,241 / 2,126 | 101.626 / 98.217 毫秒 | 0 次，覆盖 JSON 1,725 字节 |
| 有 35 只共同缺码 | 2,206 / 2,091 | 103.652 / 120.287 毫秒 | 1 次批量查询 35 个编号，读回 35 个版本，含连接 6.296 毫秒，覆盖 JSON 4,740 字节 |

35 只样本在隔离环境先提交 1 只，重提时复用 1 只、追加 34 只，耗时 150.294 毫秒。新版 Check 扣除 35 只零成交后，两层各应有和实际均为 2,091 只，已确认缺少和待核实均为 0。上述耗时为本机单次样本。Check、日报及收尾验收的新增官网请求为零。

九组 ETF 日线和日审计回归共通过 175 项。补充旧告警的单侧差异判断后，针对覆盖复查的 30 个用例通过。隔离 PostgreSQL 的 8 项测试和 Dagster Definitions 加载验证通过。

阶段 3 完成隔离实现和验收。正式登记、覆盖 Check 重查与正式日报刷新由阶段 4 执行，以后续一个获准交易日的收市后在线报告为依据。

<a id="fund-daily-stage4-20261211"></a>

### 阶段 4 正式单日验收（2026-12-11）

管理员授权本次定时任务在条件齐备后验收 12 月 11 日。北京时间 23:46 读回新版 ETF 日线覆盖 Check `1940525`，绑定基金日线 Raw 物化 `8658708`、ETF 日线 Silver 物化 `8658963`，Silver 源数据一致性 Check `1940529` 通过。只读重算了两份行情和原冻结 ETF 基础信息快照，四个文件合计 450,110 字节。两层各应有 2,126、实有 2,085，只缺一层的代码为零。共同缺码 41 只，沪市 10、深市 31。两个原行情作业在本日均无在途运行。

工作目录为 `/Users/congming/github/goldenshare/lake_console/orchestrator`，正式实例为 `DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`，使用现有 `.venv/bin/python3 -B`。请求和读回文件放在 `/private/tmp/dg-fund-phase4-20261211.Wkw5Zs`。执行清单如下。

1. 使用原 `orchestrator.maintenance.etf_daily_no_trade_audit --date 2026-12-11 --output-dir /private/tmp/dg-fund-phase4-20261211.Wkw5Zs/capture --request-timeout-seconds 10 --sse-lookback-bars 5`，装载本机登记库只读连接。官网最多 10 + 2 × 31 = 72 次，串行网络等待上界 720 秒。10 秒与沪市近 5 条沿用已验收的实时样本。恢复时复用已保存的有效响应并核算剩余请求预算，换版或错日时停止采用旧证据。
2. 使用 `orchestrator.defs.confirmed_business_facts_cli record-fund-trade-observations --date 2026-12-11 --report /private/tmp/dg-fund-phase4-20261211.Wkw5Zs/capture/report.json`，复用现有维护身份。只为通过原回执验证的证据生成追加事务，上界为 41 只。复提读回已提交版本，冲突或结果不明须先查询实际记录。
3. 使用 `.venv/bin/python3 -B /private/tmp/dg-fund-phase4-20261211.Wkw5Zs/control.py preview-check|launch-check` 调现有 `http://127.0.0.1:3000/graphql`。目标为 `orchestrator / __repository__ / silver_etf_daily_update_job`，空资产选择且只选 `silver_etf_daily_basic_coverage_check`，预览必须只有该覆盖 Check。运行标签为分区 `2026-12-11` 和意图 `fund_daily_exchange_trade_phase4_20261211`。本日同意图只提交一次。先读回原物化和新 Check，确认正式文件身份不变。
4. 使用同一控制脚本 `preview-summary|launch-summary`。优先复用已消费新 Check 的正常日报与正在生成的日报。确需刷新时只对 `daily_data_audit_summary_job` 传入 `business_date=2026-12-11`、`changed_asset_keys=["silver_etf_daily"]`。以日报引用的新覆盖 Check、两层计数和原源数据一致性为验收依据。前半段中断先查报告、事实和同意图运行，刷新中断先读最新成功日报和在途运行。执行和验收不运行业务数据生产，正式日线文件继续供原消费者读取。

**盘后取证与登记读回。** 取证从北京时间 23:48:21 开始，23:48:51 完成。实际请求 72 次，包含沪市日线 10 次、深市日报 31 次及深市同日精确快照 31 次。大宗成交查询为零。报告 SHA-256 为 `76f6d66136e7ff79047dba06036b0cb01c1c3ea8f142cb694eeed88fa37543e2`。沪市 10 只及深市 30 只确认为零成交，40 条事实均已用独立只读连接读回第 1 版。`160515.SZ` 的精确快照只有当日 15:00。按现行规则该次响应需要覆盖至 15:30，保留待核实。未发现有成交却两层缺日线的证券。

**正式覆盖 Check 读回。** 预览只有 `silver_etf_daily_silver_etf_daily_basic_coverage_check` 一步，资产选择为空。运行 `8ab1e1f9-d312-4f97-b0ed-e5e72340f1d3` 成功，生成一条覆盖 Check 记录 `1940618`，无物化事件。该 Check 引用 40 条已读回的事实版本，两层各应有 2,086 只、实有 2,085 只、已确认缺少 0 只、待核实 1 只，结果为 WARN。四份正式输入的文件身份、两层物化 ID 和原源数据一致性 Check 与取证前相同。原覆盖 Check `1940525` 保留。 [正式覆盖 Check 运行](http://127.0.0.1:3000/runs/8ab1e1f9-d312-4f97-b0ed-e5e72340f1d3)

**正式日报读回。** 覆盖 Check 于 23:57:36 完成，午夜正常日报运行 `26a12f5b-4201-4db2-85cb-7ee6adb5bf14` 于次日 00:05:02 成功，直接复用该自动结果。日报两行均引用覆盖 Check `1940618` 和 40 条零成交事实版本，显示「待系统核验」，各应有 2,086 只、实有 2,085 只、已确认缺少 0 只、待核实 1 只，文件版本与原物化一致。阶段 4 单日正式验收完成。 [正式日报运行](http://127.0.0.1:3000/runs/26a12f5b-4201-4db2-85cb-7ee6adb5bf14)

<a id="fund-daily-lof-basic-identity"></a>

### 2026-12-12 深市 LOF 收市依据与单证券证据复核

以同日日线发布绑定的 ETF 基础信息 Silver 快照识别 LOF。仅对两层共同缺码中的深市证券投影 `ts_code, cname, csname, extname`。任一名称有独立 LOF 标记时，精确快照日期正确且时间达到 15:00 可进入成交原值判断。无明确标记时仍要求 15:30。日报的查询日期、所有交易方式汇总和盘后采集要求沿用现有合同。行情原值、精确零值、正值、错日和提前取证的判定保持现行规则。现行生效日期和上交所分支沿用原值。新证据在 `close_proof` 保存查实的三个名称和冻结快照引用指纹，交易所简称和原响应不改写。旧在线报告及已登记记录按原证据判定。新登记证据在覆盖 Check 使用时校验与这两层物化绑定的是同一基础信息引用。

`etf_daily_no_trade_inputs.py` 在正式文件和名单校验后一次读取候选名称，`etf_daily_no_trade_audit.py` 将其传给精确快照判定。正式登记工具保留原入口，为单个已留存的待核实证券增加显式复核参数。它先用 `fund_daily_trade_report.py` 校验全套原在线报告、摘要、分组、请求记录和旧结论。单证券复核限原报告两层共同缺码且旧结论待核实的证券，再核对原四个文件的身份和快照内容，使用同一份原始日报和精确快照及其原回执产生新的登记证据。登记继续走原固定事实编号、短事务和幂等读回。覆盖 Check 仍执行同一条现有检查，按目前的文件和物化反证行情版本是否改变。登记前条件不满足时停止，重复时先读回既有版本，覆盖 Check 出错时保留证据记录并只复查该 Check。

本次已实测原报告有 41 只共同缺码和 72 份请求，已登记 40 只，等待复核 1 只；四份正式输入合计 450,110 字节。单证券复核复用同一批留档，新增官网请求为 0，新增登记上限 1 条。登记端一次校验冻结快照，按缺码范围投影名称，原先生成报告时的两份行情及冻结快照版本必须一致。验收复用一次正式覆盖 Check 的常规日线和基础信息读取、一次单事实独立读回、一次核对四份文件身份和两层物化。登记中断重试以同一份证据和固定事实编号为准，至多重复本次一次同日原报告和快照的读取，已登记成功时无需重做取证。

验证样本包括同日 `160515.SZ`（只有交易所简称省略 LOF）、`161216.SZ` 和 `164105.SZ`（基础信息中文全称省略 LOF）、有盘后成交的 `159919.SZ` 对照，以及缺少标记、提前快照、错日、快照版本变更、只缺一层和旧证据读取。正式运行限定登记 12 月 11 日的 `160515.SZ`，通过原资产选择预览确认只执行 ETF 日线覆盖 Check。读回事实版本和 Check 的两层计数，两层应有、实有均为 2,085 只，确认缺少和待核实均为 0。

**正式登记和覆盖复验结果。** 使用原在线报告及原回执复核 `160515.SZ`，新增官网请求为 0。通过正式入口 `record-fund-trade-observations --date 2026-12-11 --report <原在线报告> --recheck-code 160515.SZ` 只登记这一只基金。独立只读连接读回事实编号 `e3f5f333-0e79-50ba-b61c-a6f2704cb7ff` 第 1 版，结论为零成交。覆盖 Check `1940798` 通过，采用 41 只零成交事实，两层各应有、实有 2,085 只，确认缺少和待核实均为 0。基金日线 Raw 物化 `8658708`、ETF 日线 Silver 物化 `8658963` 及四份正式输入文件身份与原取证一致。本次检查计划为空资产选择，原作业只执行覆盖 Check。 [正式覆盖检查](http://127.0.0.1:3000/runs/871305f0-140d-4833-bdf8-932120863949)

<a id="fund-daily-sz-close-20261218"></a>
### 2026-12-18 深市基金精确快照的收市判定与留档复核

**目标与输入。** 依据[原方案的交易规则、代码表和基金公告](dagster-etf-daily-data-onboarding-plan-v1.md#fund-daily-sz-close-20261218)，消除三个名称没有 LOF 标记导致的误判。基金日线 Raw 物化 9095923、ETF 日线 Silver 物化 9095968、覆盖检查 2155695 绑定的同日候选为两层共同缺少 56 只，单层缺少各 0 只。原在线报告 SHA-256 为 `53d121f08811b2238a6c9351baf0fab0aeeca2ca98738a7472c0cdf96c8f1997`。深交所日报中三只目标的成交量、成交额均为 0.00，仍须核对精确快照。精确快照的成交量、现价为空，成交额、盘后成交量和盘后成交额均为零，旧判定在时间检查处提前返回。

**实现和影响。**

- `fund_daily_exchange_evidence.py` 的 `_matching_sz_snapshot` 先核对响应代码和目标日。共用的 `_snapshot_close` 对完整的 `16xxxx.SZ` 取 15:00，其他深市基金取 15:30。新证据在 `close_proof` 记录 `snapshot_close_rule=szse_code_range_202603`、快照适用收市时间、原名称及冻结引用。名称只供核验。原 `RULE_EFFECTIVE_DATE`、采集时点、日报后再核快照的顺序、精确原值及冲突判断不变，不增加请求或查询。沪市不写入深市规则。
- `etf_daily_no_trade_audit.py` 的在线取证、续跑和离线重判沿用 `classify_response`。原在线报告由 `fund_daily_trade_report.py` 的 `_read_capture` 按留档规则重新计算并逐项核对原响应、回执和收市依据。未带规则的历史证据沿用原冻结名称判定，更早未带冻结名称的沿用原交易所简称判定。标有新规则的证据须绑定冻结基础信息，未知规则不接受。完整报告验证通过后，只有显式 `--recheck-code` 指定的原两层共同缺码、因 `snapshot_before_close` 待核实的深市证券可用新规则复核，且必须确认零成交。禁止改写原报告或把离线报告用于登记。
- `_stored_finding` 和 `registered_trade_status` 依据同一规则复算收市时间，并核对冻结引用。覆盖检查继续从已确认业务事实读取。登记命令、事实编号和幂等规则、检查入口、日报、数据集定义和配置均不变。CodeGraph 的入口、调用方、被调用方和影响面分析与源码交叉核对，未发现前端或 API 自行解释该时间的路径。

**范围、开销和中断。** 本步只改判定、原报告读取和回归测试。测试使用临时目录、独立数据库及隔离的 Dagster 实例。真实验收限原留档及当日绑定的四份正式文件，文件大小合计 72,190 + 69,378 + 157,098 + 152,779 = 451,445 字节，非实测读取量。一次完整报告校验核对 8 份沪市日线、48 份深市日报、48 份深市快照及各自回执，共 104 组。每次指定证券复核另核对其日报和快照两组。普通读回一次加三次复核共 104 + 3 × 106 = 422 组核对，每次调用前后检查四份文件身份，校验一次绑定的基础信息并按 48 个深市候选投影名称。另按新规则从 104 份原响应独立重判一次。复用原缺码清单核对两层覆盖结果，不扫其他日期，新增官网请求为 0。版本变化、摘要不符或结论不符即停，保留原件。中断后只重做未完成的调用，单次开销同上，完整重验按同一范围重做。

**验收。** 先用原实现复现三只误判，再验证三只 15:00 零成交、16 开头的 ETF 联接基金、14:59 提前快照、158 和 159 开头的 ETF（含 159895.SZ）、未扩展区间、盘后正值、缺字段、错日、错码、取证过早及历史有无冻结名称的两种证据。既有测试把 ETF 名称放在 160322.SZ 上，只用于验证旧规则。新测试使用真实区间，覆盖证据被改、引用变化、旧结论读回及显式复核。用隔离环境验证登记、覆盖检查和日报，再读回原报告并分别复核 160143.SZ、160926.SZ、166027.SZ，核实原件不变。应得到 53 + 3 = 56 只零成交，有成交及待核实各 0 只。两层均应有、实有 2,078 只，确认缺少和待核实各 0 只。基金日线 Raw 的名单外 113 只不计入名单内实有数。

**正式边界。** 正式操作需另获授权并确认 DG 已加载修复。执行前重新核对当日原物化、检查、文件及登记现状。沿用普通登记一次及三次单证券复核的上述校验范围，合计至多 56 条当日事实。中断后按原报告与固定事实编号读回并复用已提交版本，冲突停止。成功后只运行一次原覆盖检查、刷新当日日报并读回当日事实、检查结果、两层日报及输入版本。检查或日报失败只重做未完成的步骤。不得重做物化、补写空行情或修改历史记录。

**修复与验收记录。** [收市判定和登记读回](../../orchestrator/src/orchestrator/defs/fund_daily_exchange_evidence.py)与[在线报告校验和指定证券复核](../../orchestrator/src/orchestrator/maintenance/fund_daily_trade_report.py)已采用上面的规则。修改前用三只基金的冻结名称和同形快照运行，3 项均因 `snapshot_before_close` 失败。修改后[取证与复核测试](../../orchestrator/tests/test_etf_daily_no_trade_audit.py)和[登记到日报的隔离测试](../../orchestrator/tests/test_confirmed_business_facts.py)共 42 项通过。临时 PostgreSQL 及隔离 Dagster 实例使用合成行情和模拟交易所响应，实际执行了提交中断、重提复用、单独覆盖检查与日报刷新，验证两层从待核实转为完整，撤销或改为有成交时分别恢复待核实或显示缺口。

12 月 18 日真实只读复核使用上述原在线报告及其原回执。普通读回 53 只，显式复核三只都在 15:00 达到收市要求。共 56 只均通过登记证据读回函数。另按新规则独立重判 104 份响应，沪市 8 只、深市 47 只 15:00 和 1 只 15:30 均为零成交，改变的只有上述三只。`159895.SZ` 仍要求并实际达到 15:30。原报告摘要未变，新增官网请求 0。将核实的证据在内存中代入现有覆盖计算，基金日线 Raw 和 ETF 日线 Silver 各应有 2,078、实有 2,078、确认缺少 0、待核实 0。此处没有写入登记库。

正式只读查回原物化、检查和四份文件身份均未变，源数据一致性检查 2155699 通过。目标日 56 个事实编号均无登记，覆盖检查 2155695 采用零成交事实 0 条，正式日报两层均为应有 2,134、实有 2,078、确认缺少 0、待核实 56。

**正式执行清单（已授权并执行）。** 工作目录 `/Users/congming/github/goldenshare/lake_console/orchestrator`，`DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`。确认管理员已重载 DG 并核实代码位置、原物化及检查版本，使用[现有独立维护身份和只读身份](dagster-confirmed-business-facts-low-level-design-v1.md#42-第一阶段的正式执行清单)。先核验报告摘要和四份文件版本。下列四次调用按顺序执行，任何一步失败即停，逐次核对结果。

```sh
report=/private/tmp/dg_fund_20261218.CZYqC8oL/capture/report.json
.venv/bin/python3 -B -m orchestrator.defs.confirmed_business_facts_cli record-fund-trade-observations --date 2026-12-18 --report "$report"
.venv/bin/python3 -B -m orchestrator.defs.confirmed_business_facts_cli record-fund-trade-observations --date 2026-12-18 --report "$report" --recheck-code 160143.SZ
.venv/bin/python3 -B -m orchestrator.defs.confirmed_business_facts_cli record-fund-trade-observations --date 2026-12-18 --report "$report" --recheck-code 160926.SZ
.venv/bin/python3 -B -m orchestrator.defs.confirmed_business_facts_cli record-fund-trade-observations --date 2026-12-18 --report "$report" --recheck-code 166027.SZ
```

只读查回 56 个编号及证据版本，确认无冲突后，沿用本节之前的正式 GraphQL 操作。端点 `http://127.0.0.1:3000/graphql`，位置和仓库 `orchestrator / __repository__`。每项先用 `executionPlanOrError` 预览，再用同一选择及配置调用 `launchRun`。中断按意图标签查回在途或成功运行，不重复提交。

1. `silver_etf_daily_update_job` 空配置，`assetSelection=[]`，`assetCheckSelection=[{"assetKey":{"path":["silver_etf_daily"]},"name":"silver_etf_daily_basic_coverage_check"}]`。预览仅含 `silver_etf_daily_silver_etf_daily_basic_coverage_check`。标签为 `dagster/partition=2026-12-18` 与 `goldenshare/operator_intent=fund_daily_exchange_trade_20261218`。要求无物化、登记引用一致、两层计数与试算相符。
2. 优先复用已处理新检查的日报或等待在途刷新。确需刷新时运行一次 `daily_data_audit_summary_job`，配置 `{"ops":{"generate_data_audit_summary":{"config":{"business_date":"2026-12-18","changed_asset_keys":["silver_etf_daily"]}}}}`，意图标签 `goldenshare/operator_intent=fund_daily_summary_20261218`。读回当日日报两层完整性，核对新检查引用、原物化和文件身份。

<a id="fund-daily-sz-close-accepted-20261218"></a>
#### 12 月 18 日正式验收结果

2026 年 12 月 20 日，管理员完成 DG 重载并授权执行。核对 `orchestrator` 于北京时间 07:01:04 加载，晚于本轮修复。原报告摘要、四份文件、两层物化、覆盖检查 2155695 及源数据一致性检查 2155699 与取证时一致。原报告确认的 53 条和三次单证券复核各 1 条均为新增登记。独立只读查回全部 56 个编号，均为第 1 版零成交，原报告摘要与冻结引用通过校验。三条复核对应的事实编号如下。

| 基金代码 | 事实编号 |
| --- | --- |
| 160143.SZ | `02401075-5d4c-5c0c-ae8c-d212cad28053` |
| 160926.SZ | `4dd92fdd-0b5b-5098-9b8e-508231563451` |
| 166027.SZ | `8bcd4439-3e90-5f6f-8c56-217c23e0daa0` |

首次执行计划预览漏传 `mode`，查询被拒绝，未发起运行。补齐 `mode=default` 后预览仅含指定检查。[覆盖检查运行](http://127.0.0.1:3000/runs/bb1dcc93-de8c-478e-977d-20c109f5eb6c) 成功，1 步、0 次物化。新检查 2156167 通过，引用的 56 个编号、版本和结论逐一与登记一致。2,134 只扣除 56 只零成交后，基金日线 Raw 和 ETF 日线 Silver 各应有、实有 2,078 只，确认缺少、待核实均为 0。名单外分别为 113 和 0 只。原物化 9095923、9095968、源数据一致性检查 2155699 及四份文件身份均未改变。

刷新前两行仍引用 2155695，未见在途刷新。按清单提交[单日日报增量刷新](http://127.0.0.1:3000/runs/b1ac0600-8215-45ec-a90c-17922f7cfbf9)，北京时间 07:03:59 生成新日报。与[刷新前日报](http://127.0.0.1:3000/runs/d1c12ec5-96db-4084-bdeb-249d4759219c)逐行对照，179 行中只有基金日线 Raw 和 ETF 日线 Silver 两行发生变化，均已引用 2156167 和 56 条零成交证据，齐备状态从待核实转为完整。全部更新状态保持原值。齐备 150 项增至 152 项，待核实 14 项减至 12 项，确认缺口仍为 0 项，不适用仍为 15 项。

<a id="fund-auto-1224"></a>
## 2026-12-24 历史成交核验、受限自动登记与覆盖复查

以[同日方案及基线](dagster-etf-daily-data-onboarding-plan-v1.md#fund-auto-1224)为准。原维护工具支持保留请求、部分结果和整份报告复验，尚无日常调度。原覆盖检查已绑定同版文件且按两层分别计数，不更改其名单和发布合同。

1. 历史取证在 lake_console/orchestrator 用本机 .venv、正式 DAGSTER_HOME 和只读登记资源调用 maintenance/etf_daily_no_trade_audit.run_audit。按日核对 read_coverage 的候选与上表及三日清单一致，串行联网。沿用 12 月 11 日验收的 10 秒单次超时、沪市近 5 条。21、22、23 日分别至多 101、79、77 次，合计 39 + 109 × 2 = 257 次，单次超时预算合计 2570 秒，另计文件处理及本机开销。存放于 DAGSTER_HOME 同级 dagster_artifacts/fund_daily_trade 下，历史与自动任务分目录。原件、摘要、回执与报告一并保留。按目录加独占锁，完整报告不重取，草稿按原版本复用已验证响应，中断时剩余预算逐次扣除可复用的请求。核验范围为三日各两份行情和冻结名单的一对文件，不查全湖。
2. 依次比对物化、检查、文件身份、完整缺码交集，按 maintenance/fund_daily_trade_report.read_fund_trade_report 重验原件。历史通过 confirmed_business_facts_cli record-fund-trade-observations 逐日登记已证实项，按前节的独立维护身份和只读连接核验。身份变化即停止。逐代码事务数不超过核实数，上限 148。冲突不覆盖，中断按日期和代码读回已提交版本后续跑。同日查询和复查各只涉及该日候选编号。未经证实的成交不进入登记。
3. defs/sensors 和 defs/jobs 新增 silver_etf_daily_trade_evidence_job_sensor 及 silver_etf_daily_trade_evidence_job、silver_etf_daily_trade_register_job 和 silver_etf_daily_coverage_job。传感器默认关闭，重载后单独启用。仅取当日两层最新物化、对应检查及各阶段运行状态，不读行情明细、不联网取证。复用 19:00 日线窗口。匹配覆盖检查、发布和源数据一致性，排除在途、已完成和无待核实。同一交易日和同一对发布编号各阶段只发起一次首轮。失败或取消保留进度，按相同版本恢复，禁止无限重发。版本变化需重新核验，复查产生的新检查编号本身不触发新取证。运行标识使用共享构造器。
4. 执行逻辑放在独立模块。任务在原分区重算共同缺码，原件按日期和两层发布编号隔离。取证预算为沪市候选数加两倍深市候选数，复用第 1 项的超时和恢复规则。登记批次复用第 2 项全报告原件校验，不接受外部指定文件、结论、代码、历史日期或版本更正。仅在此步骤用本机现有维护凭据构造短连接，不写环境配置，限制在程序入口，不修改数据库授权。只允许有效同日成交事实首版，已撤销或冲突不得恢复。只读查回编号版本。每日写入次数不超过共同缺码数，读回一次同日编号集合。登记库不可用保留原件。仅选 silver_etf_daily_basic_coverage_check，零次物化。每次复验使用同日四份输入和相同范围的登记查询。日常交由已有日报任务消费。
5. 隔离回归包含已收市与未收市、量额不足、不同日期、报告篡改、文件换版、登记冲突与撤销、失败恢复、无待核实、调度幂等、纯检查执行计划和日报重复。正式操作先预览，按意图读回在途运行。仅重载 orchestrator 和启用新传感器。历史每日一次覆盖复查和一次 daily_data_audit_summary_job 按基金日线与 ETF 日线增量刷新，优先复用同版已成功结果。末次读回三份日报逐行对照、检查和事实版本、四份文件、原物化及新传感器状态。每层应有为上表基数减已证零成交数，实有不变，差额等于确认缺少加待核实。验证旧报告与新报告均只显示一次同一检查。只读或模拟验收与实际发生的日常运行分开记录。

**历史可用性验证。** 对已切换的深市分时快照，另用首日候选 160135.SZ 检查按代码和目标日下载的日报表格原始单元格、官网行情图数据及其公开页面定义。先用一个证券验证，每种公开展示只取一份，按现有单次 10 秒限制。沪市原日线缺日期时同样先核对单个证券的官网历史资料。只保存样本，不将图表缺行或舍入值作为事实。

**调度细节。** 发布编号只供核验证据，任务去重和完成判断用交易日、两份内容摘要和冻结名单指纹。传感器沿用 ETF 日线 600 秒评估间隔。按 ETF 分钟线失败恢复的 600、1800 秒间隔，每步失败后最多两次续跑，取消停止。同日每步最多三次运行记录查询，每次限定对应运行键并只取一条。首轮或首次续跑若网络失败，保存草稿，恢复只重问未取得响应的来源，末轮保留未核实项并处理已核实项。含两次重试最坏请求次数为 3 ×（沪市候选数 + 2 × 深市候选数），各步最多重读同日输入两次，已成功的原件及事实版本复用。最末只做一次成功的覆盖复验。已无待核实或未通过同版阻断检查均不启动新取证。同一交易日取证和登记的作业只接受内容标识，取证额外接受是否为最后一次尝试，运行前重验当日与匹配版本，原件目录以同一内容标识区分。

**仅检查任务的分区验收。** 隔离加载发现单独选择检查时，仅声明 partitions_def 会使作业解析后丢失分区，传感器第三步提交失败。在 silver_etf_daily_coverage_job 显式配置 cn_a_etf_mins_trade_days 的 PartitionedConfig，返回空运行配置。验证真实传感器三步评估均解析相同交易日，末步执行计划保持只有原覆盖检查。

<a id="fund-auto-results-1224"></a>
### 2026 年 12 月 24 日三日正式验收

现有 90 个不同代码，按交易日和代码计 148 条。三次取证于上海时间 14:11:19 至 14:18:48 完成。每份完整在线报告、全部回执、原件以及逐项原因清单 20261221-23-fund-daily-evidence.csv 留存于本机 ~/.goldenshare/dagster_artifacts/fund_daily_trade/history-20261224/。日报复查前再次核对报告摘要、名单交集、四份输入、登记库与物化版本。正式 record-fund-trade-observations 三次均返回空列表，未写入任何版本。

| 12 月交易日 | 正式请求数 | 原始报告 SHA-256 | Raw / Silver 物化 | 原检查 → 新检查 | 日报结果（两层各自） |
| --- | ---: | --- | --- | --- | --- |
| 21 日 | 101 | `7c3083cbb9c90d3ef8067dd51d472d6734c701240856b914d71bc605a0842c75` | 9110696 / 9110808 | 2156635 → [2176188](http://127.0.0.1:3000/runs/b1dc931a-d0db-4e32-b1a9-a2ad24aeccc2) | [实有 2079，应有 2136，待核实 57](http://127.0.0.1:3000/runs/ea7fb5ea-2551-4102-be39-701b3386a5e3) |
| 22 日 | 79 | `aa70243bc7992c690271c38ae0006d20c50c2899cd31c329cff865fc6980ca54` | 9135617 / 9135739 | 2164108 → [2176189](http://127.0.0.1:3000/runs/435c6fad-e5b9-4b22-9d6f-80788212d096) | [实有 2090，应有 2135，待核实 45](http://127.0.0.1:3000/runs/0141f7fa-ed30-4aab-ba9e-1a223ed68a8e) |
| 23 日 | 77 | `e789490e167ac276484904985234a5d055386b368cd34bfc84b9eb85c3a0a65b` | 9157068 / 9157242 | 2170322 → [2176190](http://127.0.0.1:3000/runs/ae31930d-b9ce-446f-9d93-352db9c58aa0) | [实有 2089，应有 2135，待核实 46](http://127.0.0.1:3000/runs/d5a91218-a714-491d-b12f-354859fcc71c) |

沪市 39 份日线的最早和最迟日期分居目标日前后，均没有目标日记录。深市 109 份日报均有对应日期和证券，成交量、成交额都显示 0.00。108 份精确快照已切到 24 日，21 日 159895.SZ 返回行情不可用。额外检查公开展示不计入表中 257 次取证。160135.SZ 的 21 日 Excel 成交两列是文本 0.00。首次探查的图表路径未命中，核对[深交所公开行情页面](https://www.szse.cn/market/trend/index.html)后按实际日线请求 getHistoryData，返回 18、22、24 日，未给出该基金缺少的 21、23 日。此类缺行不能证明零成交。另用 18 日已留存的 104 份原件复核摘要和请求，现行规则确认沪市 8 只和深市 48 只零成交，无新请求和登记。

**开发及隔离验证。** CodeGraph 影响分析、当前调用链、[Dagster RunRequest](https://dagster.io/docs/api/dagster/schedules-sensors)和本机 1.13.26 的分区解析实现共同用于核对取证、登记、覆盖检查和财势消费。实现见 [传感器](../../orchestrator/src/orchestrator/defs/sensors/fund_daily_trade_sensor.py)、[判断](../../orchestrator/src/orchestrator/defs/asset_guards/fund_daily_trade.py)、[运行配置](../../orchestrator/src/orchestrator/defs/run_contracts/fund_daily_trade.py)、[作业](../../orchestrator/src/orchestrator/defs/jobs/fund_daily_trade.py)、[取证登记](../../orchestrator/src/orchestrator/maintenance/fund_daily_automation.py)和[隔离验证](../../orchestrator/tests/test_fund_daily_automation.py)。未改变资产、资源、检查定义、分区、定时计划、回填或 Lake 路径。自动登记使用独立步骤复用本机维护连接。正式只读事务核对该身份有追加权限，无更新和删除权限，未向 DG 环境提供通用写入连接。首次登记限制由代码实施。

临时 PostgreSQL、临时 DG、真实文件生产者和模拟官网响应验证三步自动传递、两份零成交事实均只写首版、中断后只重取缺失响应、版本变化被拒、仅检查运行无物化、复查完成后停止。登记与 ETF 日线相关 91 项、原日线传感器 17 项、日报证据 89 项、财势 API 21 项和页面 36 项通过。页面类型、构建与 Python Ruff 通过。两份跨项目治理测试在基线 d20d6f485 与本次均为 112 通过、7 失败，逐项比较失败名称和诊断相同，涉及既有增量检查覆盖、涨跌停检查元数据、旧 DuckDB 调用、传感器登记及运行约束。未改无关实现。

**正式验证。** 14:23:47 重载 orchestrator 后仅启用新传感器，14:24:11 首次自然评估正确等待 19:00。当晚首轮自动运行的记录见下一节。正式预览开始时误用提交参数，预览拒绝后按本机定义改用 pipeline、pipelineName 和 mode，未误触发运行。六份预览分别只有指定步骤，复核操作意图后提交。三次覆盖检查运行和三次增量日报运行均成功，均无物化。三条检查均已评估且能读取登记库，因待核实仍告警，已确认缺少均为 0。新旧每份 180 行仅上述两行变动，四份输入和源数据一致性检查身份不变。财势通过实际读取服务与进程内路由读回三个正式日报运行和六份详情，登录身份使用替身。详情各只引用一次新检查。仍需同日官方原件或能给出精确量额的合法历史来源才能补登。

<a id="fund-auto-live-1224"></a>
### 2026 年 12 月 24 日首轮自动取证、登记及覆盖复查验收

以下三步在正式 DG 由新传感器自然触发，各一次、各一个步骤、无物化。未手动触发日常任务，未提前生成 24 日的日报。

| 上海时间 | 实际结果 |
| --- | --- |
| [19:25:37 至 19:26:26 取证](http://127.0.0.1:3000/runs/66fdd27e-a8ee-4fdf-b69a-f207fe17b6e5) | 绑定 Raw 物化 9179266、Silver 物化 9179302、源数据一致性检查 2176420 和原始覆盖检查 2176416。沪市 13 份日线，深市各 45 份日报和精确快照，合计 103 次请求。58 只零成交，有成交和待核实各 0 只。 |
| [19:35:39 至 19:35:40 首次登记](http://127.0.0.1:3000/runs/2df1d8f6-035b-4969-9fd7-be4f437c58c8) | 独立只读连接核对 58 个编号，均为当日 confirm 第 1 版，登记身份为本机具名维护账号。每条保存字段与原始响应复验所得证据一致。 |
| [19:45:43 至 19:45:44 复查](http://127.0.0.1:3000/runs/b6366a22-821d-4bba-8227-697d6296f898) | 新覆盖检查 2176463 通过。采用的 58 条代码、事实编号、版本和结论全部一致。2141 减 58 后两层各应有、实有 2083 只。确认缺少、待核实为 0，名单外 Raw 114、Silver 0。原两层物化、基础信息引用、源数据一致性检查和四份文件身份不变。只读核对当前判断，已无待核实候选。 |

原报告存于 DAGSTER_HOME 同级 `dagster_artifacts/fund_daily_trade/2026-12-24/199d3b5e1d2afd088dc06964682f55b86bccf839c50de3cef362d4f69922d156/report.json`，SHA-256 为 `6b9877492155fa54613f7ad317b9c2ba52a13905144ce4cd24655dccf3ac9ef2`。本次当日实测证明取证、登记、复查生效。21 日至 23 日的历史缺口仍依各自证据判断。

<a id="fund-min-history"></a>
## 2026-12-24 历史分钟线判定零成交的三日核验

[范围与依据](dagster-etf-daily-data-onboarding-plan-v1.md#fund-min-history)仅适用于 2026 年 12 月 21 至 23 日。CodeGraph 和源码显示原入口 read_fund_trade_report 只接受交易所证据，不能把历史分钟线包装成交易所响应。新增独立维护命令 `python -m orchestrator.maintenance.fund_daily_minute_history --date YYYY-MM-DD`，默认只读，显式加 `--apply` 才使用维护写连接。不得传入自选代码、结论、行情路径或报告。只读正式 Lake，临时计算在 /private/tmp。原传感器、执行任务、行情数据集及文件格式不变。

1. 使用 history-20261224 下三份只读报告，分别绑定 SHA-256 7c3083cbb9c90d3ef8067dd51d472d6734c701240856b914d71bc605a0842c75、aa70243bc7992c690271c38ae0006d20c50c2899cd31c329cff865fc6980ca54、e789490e167ac276484904985234a5d055386b368cd34bfc84b9eb85c3a0a65b。先复验原始响应及日期，复用 read_coverage 复算冻结名单、停牌及两层共同缺码。比对原报告输入和候选，只允许重跑覆盖检查产生的记录号和运行号变化。两层发布版本、同版源数据一致性、原报告和当前登记任一不符合，禁止覆盖原事实。只取报告中 target_day_missing 且属于上述 15:00 范围的代码。
2. 逐日批量读取正式分钟线最新发布事件和绑定该版本的检查。每频 Raw 三项、Silver 两项须通过，按目标物化编号匹配，允许不同运行的同版复查。核对冻结基础信息指纹、文件 SHA-256 和 Silver 输入的 Raw 摘要。按原生 1、5、15、30、60 分钟合同核对完整时间序列，含 09:30、午休边界和 15:00。两层分别要求每条频率、时刻正确，成交量、成交额显式为零。拒绝重复、错日、缺时点、空值、负值和任何实际成交。价格不参与。登记前复核文件版本。检查不满足的代码不能据此扣除。
3. [事实登记](dagster-confirmed-business-facts-low-level-design-v1.md#fund-min-history)保留源文件、日期、版本、时点规则和逐频零值核验依据。覆盖检查按共同缺码一次批读，使用登记时核实的历史凭据及当前两层日线物化编号、基础信息指纹，不在每次日报查询重新扫描分钟线。变动或撤销后复查。按[日报设计](dagster-daily-data-audit-low-level-design-v1.md#fund-min-history)更新两行。
4. 每日预演或执行分别复算一次原日线输入和交易所报告，按频率逐文件读取和校验 2 × 5 份分钟文件，三日共 30 份、75 项检查。五频为 241+49+17+9+5=321 行，每层最多核对 (57+45+46) × 321=47,508 行候选，非物理扫描行数。以日为单位中断重验，当天同证据复用，已登记冲突停止，不能替代撤销。最终验收再次核对三日原证据、事实和物理版本，重载一个代码位置，逐日各执行一次覆盖检查和必要的局部日报刷新，读回三份各 180 行及六份详情，复用已成功的阶段。失败按运行记录定位，不能盲目重发。
5. 隔离用例覆盖完整时点、错误和缺失输入、盘后排除、版本错配、单层缺失、重复执行、撤销更正、两种证据展示。真实对照用 12 月 11、18 日交易所确认的 41+56 条及本批有成交日线，含 12 月 22 日 160716.SZ 仅成交 4 份的反例。正式预期应有 2,136−55、2,135−41、2,135−41，实际分别为 2,079、2,090、2,089。存在待核实时覆盖检查仍应报告差异。

<a id="fund-min-history-results"></a>
### 2026 年 12 月 24 日登记与日报验收结果

本节更新此前三日均未取得交易所直接证据的处理结果。原报告和此前的检查保留。三日分别核验 101、79、77 份交易所请求记录，覆盖检查与原报告相比仅检查编号和运行编号因复查改变。30 份分钟文件、75 项同版检查和三日冻结名单均匹配。正式预演、登记和最终复算的证据一致。正式库逐条读回 137 条首次确认，涉及 80 只基金，修订均为 1。未登记其余 11 条。没有写入任何行情文件。

| 交易日 | 依据历史分钟线判定零成交（条） | 两层各自实际 / 应有（只） | 共同待核实（条） | 覆盖检查编号 | 覆盖复查运行 | 日报运行 |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| 12 月 21 日 | 55 | 2079 / 2081 | 2 | 2183369 | `c5ec049f-69ad-443c-87de-216679207776` | `c8bb9bb8-0f57-40e8-b85e-3f7514e6ee71` |
| 12 月 22 日 | 41 | 2090 / 2094 | 4 | 2183370 | `43674e1b-1539-4a8d-9e6d-0041222da44b` | `9fb706f3-6f4b-44db-8f58-fb4d20d127d6` |
| 12 月 23 日 | 41 | 2089 / 2094 | 5 | 2183371 | `621e6cb9-3baa-4f39-b055-ccfdbf16dced` | `11242152-14e5-4a9b-acd1-0a4db7167ff0` |

三次复查和三次日报作业均成功，每次仅执行对应单步，资产物化数均为零。覆盖检查判定仍有差异，原因是以下 11 条尚未核实。两层已确认缺少均为 0。基金日线 Raw 文件中另有 113、114、115 条在考察名单之外，不计入名单内实际数，ETF 日线 Silver 多出均为 0。

| 日期 | 仍待核实的基金代码 |
| --- | --- |
| 12 月 21 日 | 159895.SZ、511670.SH |
| 12 月 22 日 | 511670.SH、511920.SH、511950.SH、511970.SH |
| 12 月 23 日 | 511830.SH、511910.SH、511930.SH、511960.SH、511980.SH |

按当日冻结证券简称，沪市 9 只均为货币 ETF，共 10 条。上交所原始日线在目标日期前后有记录，目标日缺行。另查 511670.SH 更长窗口仍从 18 日跳至 23 日。511930.SH 的同一响应有 24 日双零，但没有 23 日，不能跨日使用。深市 159895.SZ 属于交易型开放式指数基金。深交所日报只给出万份、万元各 0.00，同日精确快照缺失，历史行情请求返回获取失败。未取得能逐笔覆盖盘后时段的证据。若取得同日收市后全日精确成交量和成交额，再按原交易所取证规则核实，不能直接使用 15:00 的零值。

对照 12 月 11、18 日交易所已确认的 97 条，五频分钟线均完整且量额全零。三日有成交且能匹配五频的日线 2,079+2,090+2,089=6,258 条，成交量由手转成整数份后与每频汇总一致，没有误判。160716.SZ 在 22 日 10:09 的 4 份、8.52 元能检出。

隔离 PostgreSQL、登记和自动任务测试 17 项，日报证据、日线合同、复查、任务与调度测试 201 项均通过。静态检查及隔离 Definitions 加载通过。正式重载后当日自动取证传感器为 RUNNING。财势列表与锁定版本详情验收见[日报 LLD 第 34 节](dagster-daily-data-audit-low-level-design-v1.md#fund-min-history)。

<a id="fund-dec-remaining"></a>
## 2026-12-24 对最后 11 条执行当次管理决定

依据[补充方案](dagster-etf-daily-data-onboarding-plan-v1.md#fund-dec-remaining)。CodeGraph explore 和 impact 及当前源码确认原历史入口仅接受 15:00 结束的基金。沿用原三日专用命令和证据表，不新增通用手工豁免入口。

1. 复用基金全日停牌登记 register_fact，证据为易方达基金管理有限公司公告 1225729732，仅登记 159895.SZ 在 2026-12-21 当天全日停牌，生效截止 22 日零点。检查先扣停牌，再计算共同缺码。原报告及旧检查保留。重新复算时，除已有的检查编号变化，只允许 21 日同一停牌事实已生效导致两层同时少这一只，须有对应停牌引用，其他输入一致。
2. fund_daily_minute_evidence 固定枚举 2026-12-21 的 511670.SH，22 日的 511670.SH、511920.SH、511950.SH、511970.SH，23 日的 511830.SH、511910.SH、511930.SH、511960.SH、511980.SH。fund_daily_minute_history 仍按原报告摘要、未核实原因、共同缺码、五频两层完整零量额和同版检查生成凭据。仅这 10 条允许盘后未核实，单列管理员决定的来源，严禁用于有成交或证据冲突的记录。原 137 条保持原来源。
3. [登记规则](dagster-confirmed-business-facts-low-level-design-v1.md#fund-dec-remaining)及[日报来源说明](dagster-daily-data-audit-low-level-design-v1.md#fund-dec-remaining)同批加载。仅在此前授权的三日登记、DG 代码位置重载、覆盖检查及日报范围内执行，不修改配置、日常登记及文件。逐日对照原版本，有冲突即停。先复算，按日仅对新增对象调用原登记事务。中断后已成功记录逐项比对复用，撤销或存在不同内容则拒绝，复查及日报按运行编号续查。
4. 预算沿用前节三日范围。预演、执行、验收每轮最多 30 份分钟文件、75 项检查，每层候选最多 148 × 321 行。续跑单日最多 10 份文件、25 项检查。新写 1 条公告和 1+4+5 条管理决定，每条独立提交。重载一次、覆盖检查三次、定向刷新日报三次。隔离测试验证日期代码交叉、错误来源、缺时点、成交非零、停牌差异及日报三类来源。正式验收核对原 137 条及新增记录、原文件、三份各 180 行、六份详情，名单内实际与应有分别为 2079、2090、2089，其他 178 行逐日比对。

<a id="fund-dec-remaining-results"></a>
### 2026 年 12 月 24 日最后 11 条正式验收

前次待核实 11 条已按本次口径处理完毕。下表的新增停牌列仅计本轮公告，不含原已排除的停牌。沪市 10 条的管理决定没有补出盘后成交数据。按一轮检索结果停止外查。

| 交易日 | 新增停牌 | 分钟线判定 | 管理员决定 | 两层各自实际 / 应有 | 检查编号 | 覆盖复查运行 | 日报运行 |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| 12 月 21 日 | 1 | 55 | 1 | 2079 / 2079 | 2183374 | `6512a1b8-239a-47a2-afd3-9dd4fd3b751f` | `8ac93fc3-9330-4405-a377-18e64168f29e` |
| 12 月 22 日 | 0 | 41 | 4 | 2090 / 2090 | 2183375 | `aa6617ae-6870-4fd7-bc4b-ea8e836c5518` | `f7e4798f-4357-4235-bb98-6322d8018197` |
| 12 月 23 日 | 0 | 41 | 5 | 2089 / 2089 | 2183376 | `e4728efa-cb60-49b4-8ddb-13445e68506d` | `a4ff7ac0-bce1-4b47-ac77-6b8640ab0354` |

检查全部通过。三日共 147 条零成交登记，其中 137 条历史凭据保持原样，10 条为管理决定。159895.SZ 仅采用公告停牌事实。重新核对 30 份分钟线、75 项检查和原报告，登记内容与预演逐项相符。DG 重载成功，三次复查与三次日报运行每次只执行对应一步，行情物化均为零。原行情文件及每日自动登记规则不变。隔离数据库及自动任务 20 项、日报及日线 201 项测试通过，Ruff 与隔离 Definitions 加载通过。[财势日报验收](dagster-daily-data-audit-low-level-design-v1.md#fund-dec-remaining)
