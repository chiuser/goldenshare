# Dagster `dc_index` / `dc_member` / `dc_daily` 低层设计（LLD）

> 2026-12-20 [M11.3.2 历史检查复核](#dc-history-review-lld)已完成[正式预演](#dc-history-review-formal-lld)、首批及其余六项补记和[独立验收](#dc-history-review-accepted)。8 项均绑定既有物化，原失败事件保留。

> 2026-12-16 [M11.3.1 标准层板块列表的提交前核对](#dc-silver-index-before-submit-lld)已完成开发和[隔离验证及独立审计](#dc-silver-index-isolated-verification)。正式 DG 重启后已完成首次自动评估，下一开市日的实际提交和次日日报待验收。下文保留各阶段的原始记录。

> 2026-12-16 [东方财富板块成分首次自动复查](#dc-member-review-cutover-lld)通过验收。12 月 15 日的输入版本、自动派发、日报合并、同版去重及本机 Wealth 开发页面均已核实。首日没有回源请求。

> 2026-12-14 [东方财富板块成分日更复查低层设计见第 16 节](#dc-member-daily-review-lld)，本地筛选和独立作业已通过[隔离验收](dagster-dc-board-data-onboarding-low-level-design.md#dc-member-review-isolated)及[三个交易日真实接口验证](dagster-dc-board-data-onboarding-low-level-design.md#dc-member-review-live-result)。差异仅供核实。已完成[日报与数据中心隔离验收](dagster-daily-data-audit-low-level-design-v1.md#dc-member-audit-acceptance)，未重载或启用。

> 截至 2026-12-14，东方财富板块成分 10 月 20 日、11 月 13 日和 11 月 26 日三日指定范围的正式文件、物化和检查均已修复并通过独立验收，合计补入 507 条成分关系。历史修复范围见[方案第 15 节](dagster-dc-board-data-onboarding-plan.md#dc-member-history-plan)和[低层设计第 15 节](dagster-dc-board-data-onboarding-low-level-design.md#dc-member-history-lld)。日更、每日审计规则和历史报告未改动。

> 2026-10-09 当前实施口径：[DC 板块暂未形成行情的处理 LLD v1](./dagster-dc-board-quote-availability-low-level-design-v1.md)。条件覆盖判定、三类源冻结/复核、Raw/Silver 核心 check metadata 与 staging 原子提升已在工作区落地，354项隔离回归通过，正式 Lake 历史存在性只读容量验证通过。23:25两日真实源双快照只读预检已通过；正式code location仍为旧代码，正式写入和上线验收未执行；下文历史集合门禁及阶段记录保留，当前代码对账以补充 LLD §8.1 为准。

> 2026-10-09 开发前补齐：补充 LLD §4.2.1 已记录只读容量测量及64文件批次、512MiB/2线程、SQL1秒/总5秒等资源拒绝合同；§4.4 明确三类Raw统一冻结配置、独立下游观察、writer重验与既有bootstrap内的确认协议。该条记录开发前两项缺口补齐时的状态；后续代码实施见补充 LLD §8.1，仍未执行生产任务；证明不得从历史事件或旧报告推定。

> 补充设计对下文“check 只读当前分区/不读历史文件”的限定调整：仅当目标日有 index-only 代码时，允许共用有界、列裁剪的历史存在性举证；不允许历史完整 core check、数值宽表或全历史深度质量扫描。具体规则以补充 LLD §4.2 为准，历史阶段记录保持原样。

> 本文基于 [`dagster-dc-board-data-onboarding-plan.md`](./dagster-dc-board-data-onboarding-plan.md)。
> 方案文档冻结业务口径；本文冻结文件、函数、SQL、事务、测试和推进顺序。
>
> 当前状态：M3 Raw-only writer/staging、M4 Raw Dagster definitions、M5 Silver writer/asset/check、M6 Silver Dagster 接入、M7A 只读 Bootstrap dry-run、M7E 临时 lake 样本联调、M7F-M7I 正式 Raw/Silver Bootstrap 与对账、M8 Dagster 事件补录与验收均已实现并通过验证。M9-R 的专属分区、Lake core check、同日关系和基础 writer closure 已落地；其 `limit=1` 小页 source probe 已退出正式触发语义。M10/M10.1 已完成代码、本地验证、2026-07-24 正式历史恢复及 2026-07-27 当前日 Raw 启动验证。2026-08-19 已完成 M10.2“源事实权威纠偏”的代码与本地验证：当前 definitions 已将 Tushare 作为日常 Raw 唯一内容权威，prod 只承担完成时机和差异诊断；尚未执行 `dg check defs`、正式只读演练、sensor 启停或实际生产 run。

> **当前阅读口径**：M3-M8 章节中的共享 `cn_a_index_trade_days` 是阶段性历史实现记录，不是
> 当前板块链路的目标。专属 partition set、日历注册、Lake core check 和同日关系以 M9-R 为准；日常
> Raw 触发的当前代码事实以 M10.2 为准。任何出现的“小页 source probe 可触发 run”或“prod identity 必须与
> Tushare 精确相等”仅是历史证据，不能被解释为当前门禁。

## 1. LLD 约束

### 1.1 硬约束

1. 三个数据集都按 `trade_date` 分区，但不再共享 `cn_a_index_trade_days`：Raw/Silver 分别使用 `cn_a_dc_index_trade_days`、`cn_a_dc_member_trade_days`、`cn_a_dc_daily_trade_days`；Gold daily technical 跟随 `cn_a_dc_daily_trade_days`。
2. `dc_index` / `dc_member` 起点 `2024-12-20`；`dc_daily` 起点 `2024-01-02`。
3. `dc_index` / `dc_daily` 的 Raw bootstrap 和日常更新都请求 Tushare；`dc_member` 历史 Bootstrap 使用 prod DB 只读导出，日常更新使用 Tushare 按交易日 + `ts_code` 请求。两者共用同一 Raw schema/path/key，但必须在 metadata 中区分来源。
4. M1 实测已否决 `dc_member` 按日期全市场分页作为成员事实源；日常按日期+板块代码是当前已验证的完整性方向。M1B 已完成 prod Bootstrap 覆盖、流式导出和有限 Tushare 对照验证；M1C 原始无界路径曾触发真实 `500 requests/minute` 限制，整改后的有界请求策略已通过只读重测。
5. `dc_daily` 保留 `category`，业务主键固定为 `(ts_code, trade_date, category)`。
6. 每个资产只有一个合并核心 blocking check，但 check 必须是 partitioned、单分区可归因、当前文件 set-based 检查。
7. 分页、行数、请求耗时和空结果属于写入前安全门禁与 materialization metadata，不再拆出额外 check event。
8. 专属 partition registration sensor 只读交易日历并幂等注册，不以 Tushare 更新时间作为注册条件。M10 落地后，只有 `raw_tushare_dc_index_update_job_sensor` 可以做完整源端可用性判定；所有 sensor 不扫描 Dagster event history，每 tick 最多 1 个 run request。
9. 任何 source/row/key/date 不一致都 fail closed，不用“已有文件”冒充 ready。
10. 不新增用户可见配置项、状态表、manifest 或 summary asset。M10 的观察起点、稳定间隔和 run-scoped reference fingerprint 是明确 contract，不在 cursor、run key 或 Lake 文件中隐式承载。
11. Tushare 是日常 Raw 唯一业务数据来源；不得用 prod 行替换、补齐或删除 Tushare 行，不得使用 `ProdPostgresWriteResource`。M10.2 已将 prod identity 收敛为完成时机证据和差异诊断，不再逐条裁决 Tushare 内容。
12. 当前交易日的 prod 基线必须经过两次间隔至少 5 分钟、fingerprint 一致的快照确认；冻结发生在第二次快照完成时。现有 Raw sensor 间隔为 600 秒，因此首轮在 21:15 时，最早冻结约为 21:25。
13. prod 精确内容权威的旧消费者已一次性清零；禁止在 index、daily 或 member 任一路径恢复 prod-equality promote 门禁。

### 1.2 依赖边界

```text
silver_trade_calendar / 专属 partition registration sensors
          |
          v
TushareResource / ProdPostgresResource(read-only Bootstrap + M10 reference)
          |
          v
run_contracts/dc_board.py + assets/dc_board.py + bootstrap/dc_board_bootstrap.py
          |
          v
raw_tushare_dc_*  --partitioned-->  silver_dc_*
          |                              |
          +--> dc_board_checks.py <------+
                         |
                         v
          bounded lake readiness + M10 source-finalization gate -> sensors -> jobs
```

`dc_index`、`dc_member`、`dc_daily` 的历史非等集关系仍进入离线审计；日常自动链路只对同日 `dc_index` 基准、`dc_daily` 代码集合和 `dc_member` 请求终态做有界闭环校验，不扫描历史 event，不把历史 Bootstrap 差异带入 sensor。

## 2. 代码文件清单

### 2.1 M3 已实现文件

| 文件 | 职责 |
| --- | --- |
| `orchestrator/defs/run_contracts/dc_board.py` | 字段、起点、主键、分页和请求预算 contract 常量 |
| `orchestrator/defs/tushare_request_policy.py` | 共享有界分页、重试、限流、预算和重复键保护 |
| `orchestrator/defs/assets/dc_board.py` | 三个 Raw-only writer、DuckDB staging、回读校验和原子替换；无 Dagster decorator |
| `orchestrator/defs/bootstrap/dc_board_bootstrap.py` | `dc_member` Prod 只读 named cursor/`fetchmany` Bootstrap 入口；无 sensor 入口 |
| `orchestrator/defs/resources.py` | 独立 `connect_readonly_transaction()`，保持既有 `connect()` 语义不变 |
| `orchestrator/tests/test_tushare_request_policy.py` | 分页、重试、预算、跨页重复和空结果测试 |
| `orchestrator/tests/test_dc_board_raw_io.py` | 三类 Raw writer 正常/失败不覆盖/字段和主键校验 |
| `orchestrator/tests/test_dc_board_bootstrap.py` | Prod 投影、fetchmany、chunk 边界、跨 chunk 重复和 rollback 约束 |
| `orchestrator/tests/test_dc_board_performance.py` | 1,022 代码 fake staging 性能样本 |

### 2.2 修改文件

| 文件 | 变更 |
| --- | --- |
| `orchestrator/defs/paths.py` | 已新增三类 Raw/三类 Silver 按交易日路径 helper |
| `orchestrator/defs/run_contracts/asset_column_schemas.py` | 已新增三类 Raw/三类 Silver 字段 schema |
| `orchestrator/defs/catalog/lake_assets.py` | 已新增六个 catalog entry、partition model 和性能契约 |
| `orchestrator/defs/catalog/name_mapping.py` | 已增加板块数据集中文名 |
| `orchestrator/tests/test_run_contract_static_gates.py` | 已增加 M3 bounded writer、只读 Bootstrap、无 active definition 静态门禁 |

M4 已创建并验证以下文件；M5 的 Silver 文件仍未创建：`defs/assets/dc_board_raw.py`、`defs/checks/dc_board_checks.py`、`defs/asset_guards/dc_board_lake_readiness.py`、`defs/sensors/dc_board_sensor.py`、`defs/jobs/dc_board.py`。M3 writer 文件 `defs/assets/dc_board.py` 仍保持无 Dagster decorator。

不修改 `src/foundation/datasets/definitions/board_hotspot.py` 的既有 DatasetDefinition，除非后续确认 foundation 事实源需要同步；本次目标是新增 Dagster lake contract，不把两个系统的定义混为一谈。

### 2.3 M9-R 文件与职责（历史实施基线）

以下是 M9-R 已覆盖的代码面。它解释专属分区、Lake relation 和现有小页 probe 的来源；其中小页 probe
不再是 M10 的目标设计：

| 文件 | 修复职责 |
| --- | --- |
| `defs/partitions.py` | 增加三个板块专属 `DynamicPartitionsDefinition`，保留旧集合仅作历史兼容审计，不再作为新链路事实源 |
| `defs/run_contracts/dc_board.py` | 起点到 partition set 映射、probe 请求上限、probe 总耗时、source closure 字段和 ASCII reason code |
| `defs/sensors/dc_board_partition_sensor.py` | 三个 calendar-only 分区注册 sensor，不访问源站和事件历史 |
| `defs/assets/dc_board_raw.py` / `defs/assets/dc_board_silver.py` | 切换对应的专属 partition set，保持单分区 asset 语义 |
| `defs/checks/dc_board_checks.py` / `defs/checks/dc_board_silver_checks.py` | 增加 completeness、同日关系和失败规则映射，仍每资产只保留一个 blocking check |
| `defs/asset_guards/dc_board_lake_readiness.py` / `dc_board_silver_lake_readiness.py` | 读取专属 registered set，区分文件缺失、source closure 未完成和已 materialize check failure |
| `defs/sensors/dc_board_sensor.py` / `dc_board_silver_sensor.py` | source probe、first-not-ready、Raw frontier 和专属 partition set 切换 |
| `defs/assets/dc_daily_technical_asset.py`、相关 checks/jobs/sensors | 跟随 `cn_a_dc_daily_trade_days`，保持 Gold technical 与 `dc_daily` 日期域一致 |
| `tests/test_dc_board_partition_sensors.py`、`test_dc_board_completeness.py`、`test_dc_board_source_probe.py` | 专属注册、完整请求闭环、部分返回、空响应、集合不一致和负向门禁 |
| `tests/test_run_contract_static_gates.py` | 禁止旧共享 partition set 回流到板块正式链路、禁止 source probe 进入完整请求循环 |

M9-R 不新增状态表、manifest asset、summary asset、Dagster event history 扫描或用户可见配置项。

### 2.4 M10 已修改文件与职责

M10 只改日常 Raw 完整性门禁；不改资产身份、schema、路径、分区、job selection、check 数量、Silver/Gold
计算或历史 Bootstrap。正式实现必须先完成 5.5.6 的 prod identity 审计，确认后才可修改下列文件：

| 文件 | M10 精确职责 |
| --- | --- |
| `defs/run_contracts/dc_board.py` | 新增 `DC_BOARD_CURRENT_DAY_REFERENCE_NOT_BEFORE=21:15`、`DC_BOARD_REFERENCE_STABILITY_SECONDS=300`、身份 hash 规则、M10 reason code 和轻量 reference dataclass；不放完整 code set。 |
| `defs/run_contracts/configs.py` | 新增 `DcBoardIndexReferenceConfig` 与 `build_raw_dc_index_update_job_run_config(...)`；只传 `reference_trade_date`、`reference_observed_at`、`reference_fingerprint`。 |
| `defs/asset_guards/dc_board_source_probe.py` | 删除 `limit=1` 即 ready 的正式用途，改为 `load_prod_dc_board_reference(...)`、`compare_tushare_index_daily_to_reference(...)` 和紧凑结果模型；所有 prod SQL 显式字段投影。 |
| `defs/sensors/dc_board_sensor.py` | `raw_dc_index` 保留 600 秒最小间隔和 first-not-ready 选择，但增加当前日 21:15 后的两轮 prod snapshot、完整 Tushare 对照和最小 runtime cursor state；`dc_daily`/`dc_member` 删除独立小页 probe，只等待同日 Raw index ready。 |
| `defs/assets/dc_board.py` | 三个 writer 的 staging promote 前增加 reference closure：index 校验冻结 fingerprint，daily 校验 raw index + prod daily，member 校验 prod `(ts_code, con_code)` 双向差集；失败一律不 promote。 |
| `defs/assets/dc_board_raw.py` | 三个 Raw asset 注入既有 `prod_postgres` 只读 resource；`plan_dc_member_candidate_codes(...)` 删除上一日 member 并集和相关 fallback，仅返回同日 raw index code set。 |
| `defs/jobs/dc_board.py` | job selection 保持不变；仅让 `raw_tushare_dc_index_update_job` 接受既有 run-config 形状中的 reference config，不在 job 内访问 Tushare、DuckDB 或 prod。 |
| `defs/resources.py` / definitions 装配 | 不新增 resource；复用已有 `prod_postgres`，但将它列入三个 Raw asset 和 index Raw sensor 的 required resource 集合。 |
| `tests/test_dc_board_source_probe.py`、`test_dc_board_raw_io.py`、`test_dc_board_sensor.py` | 覆盖双 snapshot、部分源响应、writer execution-time reference 变化、daily/member identity mismatch、member 当天目录和人类可读 cursor。 |
| `tests/test_dc_board_completeness.py`、`test_run_contract_static_gates.py`、性能测试 | 锁定不新增 check/event、禁止 `limit=1` source-ready、禁止 previous-member fallback、禁止 `SELECT *`、禁止 member 全量请求进入 sensor 热路径。 |

`ProdPostgresResource` 的既有连接 env 是唯一外部连接配置；M10 不新增 env。`21:15` 与 300 秒是
`run_contracts/dc_board.py` 的静态运行 contract，不是用户开关：改动它们必须连同本 LLD、性能测算和测试一起复审，不能
在 sensor 文件散落字面量。

## 3. Contract 常量与数据模型

### 3.1 常量

`run_contracts/dc_board.py` 固定：

```python
DC_INDEX_HISTORY_START_DATE = "2024-12-20"
DC_MEMBER_HISTORY_START_DATE = "2024-12-20"
DC_DAILY_HISTORY_START_DATE = "2024-01-02"
DC_INDEX_TYPES = ("行业板块", "概念板块", "地域板块")
DC_DAILY_CATEGORIES = DC_INDEX_TYPES
DC_INDEX_PAGE_LIMIT = 5_000
DC_MEMBER_PAGE_LIMIT = 5_000
DC_DAILY_PAGE_LIMIT = 2_000
DC_BOARD_SENSOR_WINDOW_LIMIT = 10
DC_BOARD_MAX_REQUESTS_PER_PARTITION = ...  # 按 P0 实测后固化
DC_BOARD_MAX_ELAPSED_MS = ...             # 按 P0 实测后固化
DC_BOARD_CURRENT_DAY_REFERENCE_NOT_BEFORE = time(21, 15)
DC_BOARD_REFERENCE_STABILITY_SECONDS = 300
```

最后两个值不能凭经验填写。P0 必须用真实 `TushareResource.call` 测量最近交易日，得到 p50/p95 后再定拒绝阈值。
M10 的两个时间常量来自 2026-07-10 至 2026-07-23 prod DC 只读审计：该窗口最晚观测到的最终
`updated_at` 是 21:12 左右。它们不是“源站 21:15 必然完整”的假设，而是第一轮观察下限与两次快照最小
间隔；第二轮 fingerprint 不一致时必须继续等待。常量只在 `run_contracts/dc_board.py` 定义，禁止在 sensor、
writer 或测试中散落同义字面量。

### 3.2 Raw schemas

Raw 字段名称与 Tushare 显式 fields 一致，日期存 `VARCHAR(8)`：

```text
raw_tushare_dc_index:
ts_code, trade_date, name, leading, leading_code, pct_change,
leading_pct, total_mv, turnover_rate, up_num, down_num, idx_type, level

raw_tushare_dc_member:
trade_date, ts_code, con_code, name

raw_tushare_dc_daily:
ts_code, trade_date, close, open, high, low, change, pct_change,
vol, amount, swing, turnover_rate, category
```

数值字段按现有 `ColumnContract` 类型映射：价格/比例/金额/成交量为 `DOUBLE`，上涨/下跌家数为 `INTEGER`，文本为 `VARCHAR`。

### 3.3 Silver schemas

Silver 复用业务字段，不新增业务列：

- `trade_date` 转 `DATE`。
- 代码、名称、类型 trim；代码统一大写。
- `dc_index` key：`(ts_code, trade_date)`；`idx_type` 为身份字段。
- `dc_member` key：`(trade_date, ts_code, con_code)`。
- `dc_daily` key：`(ts_code, trade_date, category)`，`category` 禁止删除、合并或从 key 中移除。

## 4. Path 与 Catalog 设计

### 4.1 Path helpers

在 `paths.py` 中新增：

```python
def raw_dc_index_path(root: Path, trade_date: str) -> Path: ...
def raw_dc_member_path(root: Path, trade_date: str) -> Path: ...
def raw_dc_daily_path(root: Path, trade_date: str) -> Path: ...
def silver_dc_index_path(root: Path, trade_date: str) -> Path: ...
def silver_dc_member_path(root: Path, trade_date: str) -> Path: ...
def silver_dc_daily_path(root: Path, trade_date: str) -> Path: ...
```

函数内部只接受 ISO 日期，使用统一 `lake_path`，不得在 asset 文件拼接字符串。推荐路径：

```text
raw/board/{dataset}/trade_date={date}/part-000.parquet
silver/board/{dataset}/trade_date={date}/part-000.parquet
```

### 4.2 Catalog entry

在 `lake_assets.py` 中新增：

- `TRADE_DATE_PARTITION_RAW_DC_INDEX`
- `TRADE_DATE_PARTITION_RAW_DC_MEMBER`
- `TRADE_DATE_PARTITION_RAW_DC_DAILY`
- `TRADE_DATE_PARTITION_SILVER_DC_INDEX`
- `TRADE_DATE_PARTITION_SILVER_DC_MEMBER`
- `TRADE_DATE_PARTITION_SILVER_DC_DAILY`

六个 entry 必须显式登记：

```text
asset_key
dataset_id
layer/data_domain/group
source_system / data_contract / source_api / source_doc
column_schema / path_template / partition_model
ingestion_sources / bootstrap_sources / default_daily_ingestion_source
blocking_check_names
write_policy / event_policy
performance_contract
```

建议：

- `dc_index` / `dc_daily` Raw：`source_system=SourceSystem.TUSHARE`，`ingestion_sources=(TUSHARE_API,)`，`bootstrap_sources=(TUSHARE_API,)`，`default_daily_ingestion_source=TUSHARE_API`。
- `dc_member` Raw：`source_system=SourceSystem.TUSHARE` 表示数据集/API 契约族；`ingestion_sources=(TUSHARE_API, PROD_DB_READONLY)`，`bootstrap_sources=(PROD_DB_READONLY,)`，`default_daily_ingestion_source=TUSHARE_API`。历史分区必须通过 metadata 标明 prod 只读来源，不能伪装成 Tushare 直接抓取。
- Silver 三个 entry：`source_system=SourceSystem.DERIVED`，`bootstrap_sources=(DERIVED_FROM_ASSETS,)`，不把 prod DB 或 Tushare 登记为 Silver 的直接 Bootstrap source。
- `event_policy` 使用现有正式 run 事件；bootstrap 需要 runless 事件时必须另列审批和范围，不能隐式执行。

## 5. Raw 写入实现

### 5.1 Tushare 分页接口

在 `assets/dc_board.py` 使用共享 bounded policy 实现 Raw fetch/write 流程：

```text
validate fields/types
  -> build first page params
  -> TushareResource.call(api, params, fields)
  -> validate returned columns
  -> append current page to bounded rows/staging
  -> check page key/date scope and duplicate keys
  -> offset += page_size
  -> continue until source page contract says complete
  -> reject empty/partial/duplicate result
  -> atomically write target parquet
```

禁止在 asset 中直接调用 `pro.xxx`、禁止在 sensor 中调用 Tushare、禁止把分页状态写入 cursor。

### 5.2 `dc_index` 请求计划

对一个 `partition_key` 依次执行：

```python
for idx_type in DC_INDEX_TYPES:
    fetch_all_pages(
        api_name="dc_index",
        api_params={"trade_date": compact_date, "idx_type": idx_type},
        fields=DC_INDEX_FIELDS,
        limit=DC_INDEX_PAGE_LIMIT,
    )
```

合并前验证：

- 每页列集合完全一致。
- 每行 `trade_date == compact_date`。
- 每行 `idx_type == requested idx_type`。
- 单类型内 `(ts_code, trade_date)` 不重复；三类型合并后仍不重复。
- 三类型合计为空才失败；单类型为空记录 `empty_idx_type`，不把 2024-12-20 的合法历史缺类型误判为失败。

### 5.3 `dc_member` Bootstrap：prod DB 只读导出

Bootstrap 不调用 Tushare `dc_member` 全市场分页。它使用现有 `ProdPostgresResource` 的只读连接，按 expected `trade_date` 流式投影：

```sql
SELECT trade_date, ts_code, con_code, name
FROM raw_tushare.dc_member
WHERE trade_date = %(trade_date)s
ORDER BY ts_code, con_code
```

实现约束：

- 禁止 `SELECT *`、禁止 `ProdPostgresWriteResource`、禁止在 sensor 中访问 prod DB。
- 每个日期使用 server-side cursor 或等价分块读取，单次只保留有限 rows；不把约 2,500 万历史行一次性加载到 Python。
- 每个分区验证列集合、日期等于 partition、主键非空唯一、代码格式和 source/written row count；结果通过后才写临时 Parquet 并原子 promote。
- metadata 必须写 `source_method=prod_db_readonly_export`、`source_row_count`、`written_row_count`、`duplicate_key_count`、`invalid_code_count`、`elapsed_ms`。
- 先验证起始日、2025-05-30、最近交易日和随机日期；prod 日期缺失、重复、日期越界、代码非法或行数不一致时该日期 fail closed。
- Tushare 只做有限样本 reconciliation，不作为这批历史成员事实的全集基准；差异进入审计报告，不静默覆盖 prod 导出结果。

### 5.4 `dc_member` 日常：Tushare 按代码请求

日常只处理一个 expected `trade_date`。候选 `ts_code` 必须严格等于同日已 ready 的
`raw_tushare_dc_index` 三类代码并集；昨天或更早 member 文件不参与候选规划。此前“当天目录与最近 member
分区并集”的代码是为了连续性而引入的历史实现，但它会把今天已经不在目录中的板块重新带回请求，并与当天
目录的完整性检查自相矛盾，M10 必须删除。

```python
for ts_code in candidate_ts_codes:
    fetch_all_pages(
        api_name="dc_member",
        api_params={"trade_date": compact_date, "ts_code": ts_code},
        fields=DC_MEMBER_FIELDS,
        limit=DC_MEMBER_PAGE_LIMIT,
    )
```

实现约束：

- 每个 `ts_code` 单独请求；逗号拼接代码已实测返回空结果，禁止用它降低请求量。
- 单个代码空结果是合法事实；所有候选代码都为空才触发 open-date 空结果保护。
- 每行必须回验 `trade_date == partition` 且 `ts_code == requested_ts_code`；每个代码内部和合并结果都要检查 `(trade_date, ts_code, con_code)` 唯一。
- 每日 metadata 必须写 `source_method=tushare_api_by_ts_code`、`request_count`、`empty_code_count`、`source_row_count`、`written_row_count`、`elapsed_ms` 和失败代码样本。
- M1C 通过后才允许进入 Raw writer；正式 writer 仍受固定 request/elapsed budget 约束，超过预算 fail closed，不回退全市场分页。
- promote 前从 prod 只读投影当天 `(ts_code, con_code)`，用 DuckDB 对 Tushare staging 做双向 set difference；
  pair 缺失、额外、重复、空 key、日期不符或任一请求失败都 fail closed。该对照只在实际 member run 内进行，
  不能移入 sensor。

完整性规则：

- 页响应列集合完全一致，offset 严格递增；单代码分页主键不重复。
- 交易日、请求代码和输出行数逐项对账；任一失败代码、重复主键或行数不一致阻止整日写入。

### 5.5 `dc_daily` 请求计划

```python
fetch_all_pages(
    api_name="dc_daily",
    api_params={"trade_date": compact_date},
    fields=DC_DAILY_FIELDS,
    limit=DC_DAILY_PAGE_LIMIT,
)
```

验证：

- `trade_date` 全部等于 partition。
- `category` 非空且属于 `DC_DAILY_CATEGORIES`。
- `(ts_code, trade_date, category)` 跨页唯一。
- SSE open date 全量空结果失败。
- 不把 `category` 丢失或按 `ts_code` 聚合。
- promote 前必须读取同日 `raw_dc_index`，将双方去重后的 `ts_code` 做双向集合比较。缺 index
  文件、index 集合为空、daily 缺 index 代码或 daily 出现额外代码均为 source closure 失败；
  不写正式目标文件，也不产生成功 materialization。这一闭环不新增 Dagster check，现有合并
  core check 继续作为写入后的最终文件防线。
- M10 额外读取 fresh prod `core_serving.dc_daily` 的 `(category, ts_code)` identity，并要求它与同日
  `raw_dc_index` 的 `(idx_type, ts_code)` 映射以及 Tushare staging 三者严格相等。仅代码数相等不足以通过。

2026-07-19 对源站的只读复核显示，`dc_daily` 与三个 `dc_index` 类型当日均为 1,022 个代码，
集合差异为 0。此前 277 行 `dc_daily` 响应因此按部分源响应处理，而非合法板块关系差异。

### 5.6 原子写入和 metadata

`write_dc_raw_partition(...)` 只负责一个日期：

1. 在 `/Volumes/datasource/data_lake_staging` 的 run-scoped DC 候选目录写文件；不得在正式 Raw/Silver 分区旁创建临时文件。2026-10-09 的路径校准与末次复核见 [行情可用性 LLD](./dagster-dc-board-quote-availability-low-level-design-v1.md#5-写入与恢复)。
2. 完成 DuckDB schema/key/domain/page checks。
3. `os.replace` 覆盖正式文件。
4. 返回 `DcPartitionWriteResult`。

materialization metadata 使用 `build_materialization_metadata`，额外字段限定为：

```text
partition_key
source_api / source_table
source_method
source_params
requested_fields
page_count / request_count
source_row_count / written_row_count
duplicate_key_count
empty_result_guard
elapsed_ms
write_mode
```

`source_table` 只在 `dc_member` prod Bootstrap 时填写；`source_method` 使用 `prod_db_readonly_export` 或 `tushare_api_by_ts_code` 等受控值。不把 `source_method`、旧路径和 bootstrap 说明写进 parquet 业务列。

## 6. Bootstrap 实现与来源分流

### 6.1 `dc_index` / `dc_daily` Tushare Bootstrap

`bootstrap/dc_board_bootstrap.py` 使用 `TushareResource` + `DuckDBResource`，`dc_index` / `dc_daily` 使用明确 fields；禁止使用默认字段或 `select *`。

### 6.2 `dc_member` prod Bootstrap

`dc_member` Bootstrap 使用 `ProdPostgresResource` + `DuckDBResource`，不使用写资源，不把 prod 表注册成 Dagster asset。具体的按日期流式导出、临时文件、四字段投影和 fail-closed 规则见 5.3。

所有 Bootstrap staging 文件都必须通过：

- 明确 fields 与返回列集合检查。
- `trade_date` 范围过滤。
- 主键字段 non-null 检查。
- `GROUP BY` 主键重复检查。
- Tushare 资产的页间 offset 进展和跨页重复检查；`dc_member` prod 导出的分块/游标进展和跨块重复检查。
- 行数和日期分区对账。

不得把 2,500 万成员行一次性拉入 Python；采用日期批次、分页缓冲和分批 staging。一个日期完成并原子 promote 后才释放该日期的 rows/staging 资源。

### 6.3 prod / Tushare 对照审计

`reconcile_dc_partition_with_prod_audit(...)` 只在 bootstrap staging 阶段运行：

- `dc_index` / `dc_daily` 的 Tushare staging 是唯一写入事实；`dc_member` Bootstrap 的 prod staging 是历史写入事实，Tushare 只做有限样本对照；日常 `dc_member` 则以 Tushare 结果为事实。
- 对已知 `dc_daily` 12 代码/177 日期记录 prod-only 分类差异，最终以 Tushare staging 为准，不用 prod 行修复 Tushare 行。
- 对 `dc_index` 的非交易日行不发布到本专项 domain；不把周末差异解释为开市日修复。
- `dc_member` 对起始日 `2024-12-20`、`2025-05-30`、最近交易日和随机抽样日期，从 prod 确定性抽取板块代码，按 `trade_date + ts_code` 请求 Tushare 并比较行数与 `(trade_date, ts_code, con_code, name)` 四字段集合；发现差异时报告 `prod_bootstrap_vs_tushare_sample`，不静默替换 Bootstrap 事实，也不回写 prod。
- prod/Tushare 对照查询失败不改变 staging，但报告必须标记 `audit_incomplete`；审计未完成时不能把 Bootstrap 标记为最终验收通过。

对照报告输出 JSON 到 `/private/tmp`，但报告不是业务事实源；各来源 staging 的分页/游标、主键、日期和空结果阻断项为 0 才允许 promote，来源对照状态单独记录为 `matched`、`source_diff` 或 `audit_incomplete`。

### 6.4 promote 事务边界

- 数据湖文件不是数据库事务；先写 staging，后逐文件原子 rename。
- 每个日期的三个 Raw 文件作为一个 promote unit；任一文件失败不标记该日期完整。`dc_member` 的 Bootstrap 和日常可以使用同一 promote 函数，但 source metadata 必须不同。
- Silver 只在对应 Raw 文件全部存在且 Raw core check 通过后生成。
- Dagster event 补录是最后一步，失败不得删除或回滚已经通过校验的 parquet。

## 7. 高质量 Tushare 请求能力

### 7.1 统一分页 fetcher

`assets/dc_board.py` 的分页调用服务日常 `dc_index`/`dc_daily` 和 `dc_member` 代码请求；`dc_member` 的 prod Bootstrap 使用 `bootstrap/dc_board_bootstrap.py` 独立的只读分块导出器，不能强行复用 Tushare 分页语义。内部结果对象是 `DcBoardRawWriteResult`：

```python
@dataclass(frozen=True, slots=True)
class TusharePageResult:
    api_name: str
    params: Mapping[str, object]
    fields: tuple[str, ...]
    rows: tuple[Mapping[str, object], ...]
    request_index: int
    offset: int
    limit: int
    elapsed_ms: float


@dataclass(frozen=True, slots=True)
class TushareFetchSummary:
    api_name: str
    request_count: int
    page_count: int
    source_row_count: int
    duplicate_key_count: int
    empty_page_count: int
    retry_count: int
    elapsed_ms: float
```

`fetch_dc_pages(...)` 的硬行为：

1. 每次请求显式传 `limit`、`offset` 和 fields；不依赖默认字段。
2. 返回列集合变化、offset 不前进、重复主键、日期越界立即失败。
3. 只对幂等请求重试，最多 3 次；限流/网络瞬态错误使用 `1/2/4s` 指数退避，单次最多 `8s`，不得无限等待；权限、参数、字段和业务契约错误不重试。
4. 每次重试和分页记录耗时；不把完整 rows 写入 cursor。
5. 连续空页是结束条件，但 page 0 空结果由资产语义决定；`dc_index` 允许单类型空，`dc_member`/`dc_daily` 的 open date 全空失败。
6. 单 partition 超过 `1,200` 次请求或 `600s` elapsed budget 时停止该 partition，输出预算原因和失败/未尝试代码清单，整日不写 Raw，避免重试风暴。

### 7.2 并发、恢复和幂等

- 首版 bootstrap 按日期串行执行，优先保证配额、顺序和错误可定位；不使用无界并发。
- 只有完成串行性能测试后，才允许增加固定上限的 dataset-level bounded concurrency；并发上限不是运营配置，不暴露给 UI。
- 每个日期独立 staging/report；失败日期可从临时报告恢复，不重新请求已成功 promote 的日期。
- 同一 API/date/type 的 staging 路径带稳定请求摘要；重复执行先验证 staging 合同，不能直接追加造成重复。
- 正式文件只通过原子 rename 生成；请求失败或校验失败不得覆盖已有文件。

### 7.3 全量请求量预算

按当前审计规模估算，未计额外重试和分页超限：

| 数据集 | 历史日期 | 基础请求估算 |
| --- | ---: | ---: |
| `dc_index` | 376 | `376 * 3 = 1,128` 类型请求，超 5,000 行再分页 |
| `dc_member` Bootstrap | 376 | 376 个 prod 只读日期导出；请求次数由 DB cursor/chunk 决定，必须实测单日 rows、chunk 数、耗时和总吞吐 |
| `dc_member` 日常 | 每个交易日 | 当前观测约 1,023 个代码请求；使用 `0.13s` 最小间隔、最多 1,200 请求、最多 600s；超过预算整日 fail-closed |
| `dc_daily` | 610 | 约 610 个日期请求，超 2,000 行再分页 |

旧的 8,882 次全 Tushare 估算已失效，也不再用于 `dc_member` Bootstrap。新预算拆开计算：`dc_member` Bootstrap 由 prod DB 流式导出吞吐决定；`dc_member` 日常由 M1C 的代码请求预算决定；`dc_index` / `dc_daily` 仍按 Tushare 请求量计算。不能因为 Bootstrap 使用 prod 就取消日常 Tushare 的请求、配额、空结果和失败恢复门禁。

## 8. Silver 实现

`assets/dc_board.py` 中 Silver asset 调用 `write_silver_dc_*_partition(...)`，不在 decorator 函数中堆积 SQL。

每个 writer 使用 DuckDB set-based SQL：

```text
read raw partition
  -> cast/trim/upper
  -> filter partition date and SSE open date
  -> validate allowed identity domains
  -> group by business key to detect duplicate/conflict
  -> copy to temporary parquet
  -> atomic replace silver partition
```

具体过滤：

- `silver_dc_index`：保留有效 `idx_type`，同日 key 唯一；不因为没有成员而删板块。
- `silver_dc_member`：保留合法板块/股票代码格式，同一 `trade_date/ts_code/con_code` 只保留一条；业务值冲突 fail closed。
- `silver_dc_daily`：保留三种 `category`；`category` 参与唯一性和输出；不按 `dc_index` 的当前集合裁剪。

Silver writer 返回：source rows、output rows、removed duplicates、rejected rows、reject reason samples、elapsed ms。大批 reject 不是正常现象，必须阻断并报告。

## 9. Core checks 的代码结构

`checks/dc_board_checks.py` 使用同一个内部执行器：

```python
def evaluate_dc_board_core_check(
    *, asset_kind: DcBoardAssetKind, partition_key: str, lake_root: Path,
    connection: DuckDBConnection,
) -> DcBoardCheckEvaluation: ...
```

它先做 bounded file/schema checks，再做一条或少量 set-based SQL：

```sql
WITH rows AS (... current partition parquet ...),
key_counts AS (... GROUP BY business key ...),
violations AS (...)
SELECT rule_code, violation_count, sample_json
FROM violations;
```

最后由六个正式 `@dg.asset_check` wrapper 返回一个 `AssetCheckResult`：

- `asset=...`
- `blocking=True`
- `partitions_def=对应数据集的专属 partition set`
- `metadata=build_check_metadata(...)`

metadata 至少包含：

```text
check_scope=partition
partition_key
checked_row_count
failed_rule_count
failed_rules
failure_samples
input_file_path
elapsed_ms
```

check 不查询 Dagster event history，不调用 `get_event_records`，不做跨日期扫描，不把一个函数返回多个分区结果。

## 10. Readiness、sensor 和 cursor

### 10.1 Batch readiness

`asset_guards/dc_board_lake_readiness.py` 定义内存态 `DcBoardDateReadiness`、`DcBoardBatchReadiness`：

- 输入：DuckDB connection、lake root、最近 10 个 expected dates、asset kind、对应专属 registered partitions。
- 一次规划当前窗口文件；按文件存在、目标日 row count、schema/key/domain 做 set-based SQL。
- 返回 `ready/materialized/checks_passed/reason/failed_rules/elapsed_ms`。
- 文件存在但 check 失败：`materialized=True, checks_passed=False`，sensor 不自动覆盖，要求人工处理。
- 文件缺失或目标日 0 行：`materialized=False`，允许 first-not-ready 自动触发。
- readiness 不把文件存在或 row count>0 当作成功；source closure 未通过、同日代码集合不一致、核心 check 失败都必须是 not-ready。
- 批量读取只覆盖最近 10 个 expected dates；不逐日读取 Dagster event/check history，不调用 Tushare/Prod DB。

### 10.2 M10 Sensor 流程

小页 `limit=1` probe 已冻结为历史实现，不得继续作为正式触发口径。M10 在保留现有 10 日 DuckDB
readiness、first-not-ready、注册缺口和单 RunRequest 约束的前提下，将 Raw 提交流程替换为：

```text
calendar-only partition registration
 -> dataset-specific expected window (10)
 -> registered gap + one DuckDB batch lake readiness
 -> first missing/not-ready target
 -> raw_dc_index only: prod reference snapshot t1 / t2
 -> current-day t2 stable: full Tushare index+daily identity compare
 -> build one raw_dc_index RunRequest with frozen reference config
 -> raw_dc_daily/raw_dc_member wait for same-day raw_dc_index ready
 -> respective writer performs full own reference closure before promote
```

分区注册 sensor：

- 每个数据集一个独立 sensor，只从 SSE open calendar 计算日期并补注册自己的 dynamic partition set。
- 不设置“每天固定时刻注册”条件；轮询周期是调度间隔，不是源站 ready 判定。
- 不读取业务 Parquet、Tushare、Prod DB 或 Dagster event history。

`raw_tushare_dc_index_update_job_sensor` 的 M10 分支：

1. 对 `target_trade_date == evaluated_at.date()`，`evaluated_at < 21:15 Asia/Shanghai` 时立即 skip，且不访问
   prod 或 Tushare；cursor 为 `before_prod_reference_window`。
2. 到达观察窗口后，读取 prod `dc_index`、`dc_daily` 的完整 identity（约千级行）和 `dc_member` 的 aggregate
   closure，得到 `DcBoardProdReferenceSnapshot`。SQL 必须只投影 `trade_date`、identity 字段、计数和
   `updated_at` 观测字段，禁止 `SELECT *`。
3. cursor 没有同 target 的 provisional snapshot 时，只保存其 fingerprint 与 `observed_at` 并 skip；原因是
   `prod_reference_pending_confirmation`。若不足 300 秒，继续 skip，不重复做完整 Tushare 请求。
4. 满足间隔后读取第二个 prod snapshot。只有两个 fingerprint 完全相同且两者内部闭合，才冻结第二个
   snapshot；否则用新的 snapshot 覆盖 provisional state 并以 `prod_reference_changed` skip。
5. 基线冻结后，完整请求 Tushare 的三个 `dc_index` 类型与 `dc_daily`，验证字段、日期、空/重复 key、
   `(idx_type, ts_code)`、`(category, ts_code)`、行数和 sorted hash 均等于冻结基线。失败为
   `tushare_reference_mismatch`，不提交 run。
6. 通过后只提交一个 `raw_tushare_dc_index` partition run，并经 `build_raw_dc_index_update_job_run_config(...)`
   显式传入最小 reference config；run key 和 partition key 格式保持不变。

若 `target_trade_date < evaluated_at.date()`，它已不是同日发布窗口：不适用 21:15 时间下限与跨 tick 等待，
但仍必须读取一次内部闭合的 prod reference、完整读取 Tushare index/daily 并做严格 identity 对照。这样历史
补洞不会被当天时钟卡住，也不会允许部分源响应写入。

`raw_tushare_dc_daily_update_job_sensor` 与 `raw_tushare_dc_member_update_job_sensor` 不再做任何 Tushare
小页 probe。它们继续先判断同日 `raw_tushare_dc_index` ready；未 ready 时 skip，ready 后最多提交一个 run。
这两个 writer 自己执行完整 source/prod closure，因此手工 Launchpad、CLI 或 sensor 都不能绕过写前门禁。

所有 Raw sensor 的共同规则：当前日期不得超出 history start date 与 SSE open calendar；目标日期早于窗口内
更早缺口时不得越过；已 materialized 但 core check failure 时不得自动覆盖。

Silver sensor 只在同日 Raw **完整成功** 后提交 Silver run；Raw first-not-ready 早于或等于 Silver target 时阻断。Silver 文件存在但 core check 失败时不自动覆盖。

成分与行情还需用同日标准层板块列表做关联检查。新增的自动提交条件见[第 18 节](#dc-silver-index-before-submit-lld)，上线前仍按原实现执行。

### 10.3 “更新成功”的可核验条件

一个日期只有同时满足以下三层条件，才允许 readiness 返回 `ready=True`，并允许下游 Silver/Gold 继续：

#### A. Source / prod reference closure

source closure 在 Raw writer promote 前完成，结果进入本次 materialization metadata 和内存态 writer result；它不是新的持久化状态实体，也不拆成额外 check event。

| 数据集 | 必须通过的闭环 |
| --- | --- |
| `dc_index` | run config reference fingerprint、writer fresh prod fingerprint 与 sensor 冻结 fingerprint 三者相等；三个 `idx_type` 和 `dc_daily` identity 均与冻结基线相等；无失败/未尝试请求、空/重复 key、分页或日期错误 |
| `dc_daily` | 日期分页全部完成；无失败/未尝试页；`(category, ts_code)` 同时等于同日 raw index 映射与 fresh prod daily identity；category、日期、列、主键、源/写入行数一致 |
| `dc_member` | candidate code set 精确等于同日 raw index code set；`requested = success + valid_empty`、failed=0、unattempted=0；Tushare `(ts_code, con_code)` 与 fresh prod member identity 双向相等；日期、主键、源/写入行数一致 |

source closure 任一失败时：不 promote、不产生成功 materialization；已有目标保持不变，下一次 sensor 仍可针对 missing target 重试。

`dc_member` 日常候选规划读取的 Silver 交易日历真实列名为 `trade_date`；不得使用历史命名
`cal_date`。它也不得再读取最近 member 文件或用前一日 code fallback。当天 raw index 缺失、为空或尚未
ready 时必须阻断；不能用空候选、旧目录或其他 fallback 掩盖。

#### B. 当前湖文件 core check

- 文件、schema、分区日期、非空、主键、身份字段和数值域通过。
- `dc_index` 的类型覆盖和 `dc_daily` 的 category 覆盖符合正式 contract。
- 每个资产仍只有一个合并 blocking check，失败通过 `failed_rules`、`reason_code`、有限样本解释；不增加逐页/逐请求 check event。

#### C. 同日板块族关系闭环

- `dc_daily` 的同日 `(category, ts_code)` 集合与 `dc_index` 的 `(idx_type, ts_code)` 基准集合一致。
- `dc_member` 的请求候选集合精确来自同日 `dc_index`；每个候选请求必须有成功或合法空终态，且产物 identity
  已与 prod 同日 member 基线对照。合法空响应不能通过 member 文件缺行推断。
- 关系 SQL 只读同日/当前窗口文件，不扫描历史 Dagster event；历史 Bootstrap 的非等集差异只保留为离线审计事实。

因此，小页 probe、文件存在或 row count>0 均不能单独判定更新成功。

### 10.4 Cursor 字段

使用 `build_sensor_cursor` / `build_cursor_details`，只写：

```text
reason_code
blocked_component
summary
next_action
expected_start/end/count
registered_count
first_missing_registered_date
first_not_ready_trade_date
ready_through_trade_date
batch_elapsed_ms
request_count/page_count/row_count 摘要
```

跨 tick 只允许 `runtime_state.dc_board_prod_reference` 保存 `trade_date`、`fingerprint` 和
`observed_at`。禁止写每个板块代码的完整列表、每一页的明细、完整 prod/Tushare 报告或 member pairs。

M10 正式 ASCII reason code：

```text
partition_not_registered
before_prod_reference_window
prod_reference_pending_confirmation
prod_reference_not_closed
prod_reference_changed
prod_reference_unavailable
tushare_reference_mismatch
source_request_incomplete
source_request_budget_exceeded
lake_file_missing
materialized_check_failed
cross_dataset_code_set_mismatch
all_ready
```

## 11. Job 和 Definitions 装配

每个 job 只写 selection。以下以 `dc_index` 为例，展示 M10 下仍不变的 job 边界；其余 job 使用各自对应的
专属 partition set 和 asset/check：

```python
raw_tushare_dc_index_update_job = dg.define_asset_job(
    name="raw_tushare_dc_index_update_job",
    partitions_def=cn_a_dc_index_trade_days,
    selection=(
        dg.AssetSelection.assets(raw_tushare_dc_index)
        | dg.AssetSelection.checks_for_assets(raw_tushare_dc_index)
    ),
)
```

其他五个 job 同形，不在 job 中调用 Tushare、DuckDB、prod 或 check helper。M10 只为
`raw_tushare_dc_index_update_job` 增加 asset config：

```python
class DcBoardIndexReferenceConfig(dg.Config):
    reference_trade_date: str
    reference_observed_at: str
    reference_fingerprint: str  # lowercase SHA-256, 64 chars
```

sensor 通过 `build_raw_dc_index_update_job_run_config(...)` 将该最小 config 放入
`ops.raw_tushare_dc_index.config`。`reference_trade_date` 必须等于 partition；asset 在写入前重新读取 prod，
不允许仅因 config 存在就信任已过期基线。`dc_daily` / `dc_member` 不携带跨 sensor snapshot，而是在 writer 内
从同日 raw index 和 fresh prod 做自己的对照。

Definitions 装配必须同时包含：

- 六个 asset。
- 六个 core check。
- 六个 job。
- 六个 Raw/Silver update sensor，以及三个专属 calendar-only partition registration sensor。
- 三个板块专属 partition set 和必要 resources。

M10 追加既有 `prod_postgres` 到三个 Raw asset 的资源依赖，并追加到 raw index sensor 的
`required_resource_keys`。它只能建立 readonly transaction；Definitions 不增加新 resource key、job、check、
asset 或 sensor。

正式 check 不允许通过多 partition run 只返回一条聚合结果；正式执行路径单 run 单 partition。

## 12. 测试矩阵

### 12.1 Source/contract

- 默认字段、显式字段、业务关键字段三组请求结果。
- `dc_index` 三 `idx_type` 请求和合并。
- `dc_daily` `category` 必须返回并进入字段契约。
- `dc_member` 全市场 `limit/offset` 页边界、空页、重复页、列漂移、offset 不前进；该路径只作为拒绝性回归样本。
- `dc_member` prod Bootstrap 的只读 SQL 投影、日期覆盖、游标/分块边界、跨块重复和源/写入行数对账。
- `dc_member` 日常按 `trade_date + ts_code` 的单代码分页、空代码语义、请求代码回验和 request/elapsed budget。
- 页数、请求数、行数和耗时 metadata 正确。
- 专属 partition set 与各自 history start date 一一对应；旧 `cn_a_index_trade_days` 不得出现在新板块正式 job/sensor/check 定义中。
- prod reference snapshot 只显式读取千级 index/daily identity 与 member aggregate；当前日必须两次 snapshot
  一致才允许完整 Tushare 对照，历史补洞仍必须做一次 prod/Tushare identity 对照。
- M10 的 index sensor 完整对照只请求三个 `dc_index` 类型和一个 `dc_daily` 分页；不得调用 member
  candidate loop，`dc_daily` / `dc_member` sensor 不得保留 `limit=1` source-ready probe。

### 12.2 Raw writer

- 正常单日完整写入。
- 任何页失败不覆盖正式文件。
- open date 全空失败；`dc_index` 单类型为空但总结果非空可通过。
- trade_date 越界、未知 idx_type/category、重复主键、源/写入行数不等失败。
- source closure 覆盖失败请求、未尝试请求、合法空响应、分页终态和源/写入行数对账；任一失败不得 promote。
- 2,124 条已知 prod/source `dc_daily` 差异不进入最终 Tushare staging；最终事实只来自 Tushare。
- `dc_index` writer 的 config fingerprint 缺失、日期不一致、格式非法、fresh prod fingerprint 改变，或 Tushare
  index/daily identity 不等于冻结基线时不得 promote。
- `dc_daily` writer 的 raw-index/Tushare/prod 三方 `(type, ts_code)` identity 任何双向差集非零时不得 promote。
- `dc_member` writer 的 candidate 不等于同日 raw index、Tushare/prod `(ts_code, con_code)` 双向差集非零，或
  发现前一日 fallback 仍被调用时不得 promote。

### 12.3 Silver writer

- 类型转换和交易日过滤。
- `dc_daily` category 保留并参与 key。
- duplicate key fail closed，不 silently drop conflict。
- 不因 `dc_index` / `dc_member` / `dc_daily` 的历史覆盖差异误阻断。

### 12.4 Checks and sensors

- 每个 core check 使用对应的专属 partition set；Raw/Silver/Gold technical 的 partition set 对齐同一数据集日期域。
- check 只针对当前 partition，event 归属正确。
- check 同时验证当前湖文件和同日板块族关系；source closure 未通过时不产生成功 materialization，不能只靠文件存在判定 ready。
- materialized check problem 不自动重跑；missing file/0 rows 选择 first-not-ready。
- 分区注册 sensor 只读 calendar 并幂等注册；Raw index sensor 先完成 M10 prod 双 snapshot 和完整
  Tushare 对照，Raw daily/member 只等待同日 raw index ready，再最多提交一个 request。
- sensor 使用统一 run key/cursor builder；cursor 使用稳定 ASCII reason code、中文 `summary/next_action`、
  frontier 和最小 count/hash 摘要，不承载 source/prod 报告。
- 禁止直接 `dg.RunRequest`、手写 run key、解析 event history。

### 12.5 Bootstrap

- `dc_index` / `dc_daily` 的 Tushare Bootstrap 不把全历史分页结果一次性 `fetchall` 到 Python；`dc_member` Bootstrap 不把 prod 的全历史结果一次性 `fetchall` 到 Python。
- `dc_member` Bootstrap 只使用 read-only prod resource，不能误用 write resource；M10 的 index sensor 和三个
  Raw writer 可访问 prod，但只用于明确字段投影的 reference closure，不能读取历史 event 或写 prod。
- staging/promote 失败不污染正式路径。
- source reconcile 报告为阻断时不 promote。
- event 补录失败不删除 parquet、不回滚业务文件。

## 13. 性能验收与停止条件

### 13.1 必测指标

对最近交易日和 2024-12-20 起始日样本记录：

- API request/page count。
- source/output row count。
- DuckDB SQL elapsed ms。
- parquet 写入 elapsed ms。
- 单个 sensor tick elapsed ms。
- 分区注册 sensor 的 calendar scan elapsed、注册数量和重复注册数量。
- M10 每轮 prod snapshot 的行数、3 个查询耗时、fingerprint、内部闭环结果和两轮间隔。
- M10 完整 Tushare 对照的固定 4 个请求、页数、elapsed、identity 差异计数、skip 比例和完整 run 命中比例。
- source closure 的 requested/success/valid-empty/failed/unattempted 计数。
- daily/member writer 的 prod identity 读取行数、DuckDB 双向差集耗时和差异计数。
- bootstrap 峰值内存和单日期耗时。

### 13.2 不可接受

- `dc_member` 全市场分页无法证明完整，却直接上线。
- 单个 sensor tick 超过 Dagster RPC 的安全预算，或稳定态进入秒级/十秒级深扫而没有拆分计划。
- M10 当前日 path 在两轮 prod snapshot 合计超过 6 个只读查询、完整 Tushare 对照超过 4 个请求，或稳定
  sensor tick 超过 10 秒；不得通过调大 RPC timeout 掩盖。
- 任一 sensor 对 member 执行全量 code loop、读取约九万 member pairs，或保留 `limit=1` 即 source ready 的判断。
- check 读取全历史文件、Dagster event history 或用 Python 行循环。
- 为解决数据量新增 summary asset、manifest 或数据库实体。
- 为追求通过率把空结果、重复主键、源/写入不一致降级为 WARN。

任何停止条件触发，停在当前阶段，不继续写代码或执行正式同步。

## 14. Milestone 执行顺序与交付门

### M0：口径冻结

核心任务：冻结日期范围、交易日 domain、Raw/Silver 边界、业务主键、合并 check、事件保留，以及三类资产各自的 Bootstrap/日常来源口径。

产出：本方案和本 LLD；已完成的 prod/Tushare 只读审计结论。

进入 M1 的条件：不存在未决的日期、主键、来源和事件保留冲突。

### M1A：Tushare 请求能力验证（已完成只读验证）

核心任务：用真实 `TushareResource.call` 验证 `dc_index` / `dc_daily` 的显式 fields、分页和耗时，并验证 `dc_member` 全市场分页为什么不能作为事实源、按代码请求的正确性方向。

产出：分页测试报告、实际 request/page/row/elapsed 统计、字段核验和请求预算；报告位于 `/private/tmp/dc_board_m1_tushare_validation_report_20260714.json`，并明确停止使用 `dc_member` 全市场分页。

### M1B：dc_member prod Bootstrap 只读验证（已通过）

核心任务：只读审计 prod 日期覆盖、字段/主键质量、按日期流式读取吞吐和分块边界，并完成起始日、固定历史日、最新日和中间样本日的有限 Tushare 代码级对照；本轮不写正式湖、不写 staging、不写 Dagster，以全历史聚合行数和抽样流式行数对账代替 written rows。

验证结果：`raw_tushare.dc_member` 共 `25,326,662` 行，覆盖 `2024-12-20` 至 `2026-07-13` 的 `376` 个 expected SSE open dates；缺日期、范围外日期、重复主键、空主键、非法代码和空名称均为 `0`。起始日、`2025-05-30`、最新日和中间样本日的流式行数均与聚合行数一致。全历史聚合耗时约 `110,930.151 ms`，报告为 `/private/tmp/dc_board_m1b_prod_bootstrap_validation_20260714.json`。

有限 Tushare 对照结果：四个日期分别从 prod 确定性抽取板块代码，每日至多 20 个代码；使用 Tushare MCP `dc_member` 显式请求 `trade_date,ts_code,con_code,name`，共 69 个 `trade_date + ts_code` 请求。prod 与 Tushare 的行数和排序后的四字段行集合 `69/69` 一致，差异 `0`。报告为 `/private/tmp/dc_board_m1b_prod_bootstrap_reconciliation_20260714.json`。

M1B 结论：**通过**。本轮没有写 staging，因此不把 source rows 伪装成 written rows；正式 staging 的写入耗时、磁盘和原子 promote 恢复仍需在后续临时 lake 验证。Tushare 全市场分页仍保持被拒绝；M1C 整改后的日常按代码请求结果见下节。

### M1C：dc_member 日常 Tushare 代码循环验证与策略整改

核心任务：只读实测最近交易日和历史抽样日的候选代码集合、单代码分页、空代码、请求次数、配额、失败重试和 p50/p95 耗时；先验证有界请求策略，再确认不写正式 Raw。

profiling 结果（2026-07-14）：候选集合来自当日 `dc_index` 三类代码并集；由于当前没有已完成 Raw `dc_member` 分区，未额外并入 member-only 代码。四个日期候选数为 `2024-12-20=458`、`2025-02-19=462`、`2025-05-30=552`、`2026-07-13=1,022`。每日期抽取 80 个确定性代码，使用工程 `TushareResource.call`、显式字段和 `limit=5000/offset` 做 320 个单代码请求。

- 原始无界连续请求约 `10.2 req/s` 时真实触发 Tushare `dc_member` 频率超限；这个失败事实保留为反例，不能回流。
- 2026-07-14 的 profiling 版本新增 `orchestrator/defs/tushare_request_policy.py`，提供 `0.13s` 最小间隔、最多 3 次重试、`1/2/4s` 指数退避、单次退避最多 `8s`、单分区最多 `1,200` 次请求、单分区最多 `300s`。权限/参数/字段等确定性错误不重试；限流和网络瞬态错误才重试。分页每一页共用同一预算。
- 安全重测共 323 个分页请求，其中 3 次重试全部恢复；成功/空结果/失败/未尝试代码为 `286/37/0/0`，多页代码 `0`，日期/代码/空主键/重复业务主键错误为 `0`。请求 p50 `46.112ms`、p95 `136.134ms`、最大 `1,382.451ms`，墙钟 `59,507.589ms`；最近日 1,022 个候选的硬下限仍为 `122.64s`。
- 空结果探针正常返回 0 行；合成超时后第二次真实请求返回 444 行；两者均通过有界策略且没有任何正式写入。
- 报告：`/private/tmp/dc_board_m1c_validation_20260714.json`；详情：`/private/tmp/dc_board_m1c_member_request_profile_throttled_20260714.json`。

M1C 结论：**整改后通过**。进入 M2 的条件已满足，但正式 Raw writer 必须复用该策略：任何失败代码、预算超限或分页未完成都整日 fail-closed，并把失败/未尝试代码写入本次 run metadata，而不是写入 cursor 或伪装成空结果。

### M1C 后续预算校准（2026-07-24）

上述 300 秒是 M1C profiling 的历史事实。正式运行 `raw_tushare_dc_member_update_job[2026-07-23]` 证明当前源端延迟可以使 `802 / 1,022` 个无重试请求耗尽 `300.070s`，剩余 220 个代码未尝试；writer 在对账和 promote 前停止，既有 Lake 文件未受影响。管理员已确认把当前 `DC_BOARD_MAX_ELAPSED_MS` 改为 **600,000ms / 600s**。

该调整不改变共享 `TushareRequestPolicy` 的默认 300 秒，也不改变 300 秒的 prod reference stability 间隔。DC member 仍受 `1,200` 次请求硬上限、`0.13s` 限速、3 次重试和 source/prod 完整 pair 对账保护；600 秒耗尽时仍返回 `max_elapsed_seconds_exceeded`，整日 fail-closed。

### M2：Contract / Catalog 基础

核心任务：增加 schema、字段常量、路径 helper、partition model、catalog entry、中文名和静态门禁。

产出：contract/path/catalog 代码和本地测试；不写正式 lake。

进入 M3 的条件：M2 contract/path/catalog/schema 通过本地测试；六个 active asset/check/job/sensor 不属于 M3，留到 M4/M5。

### M3：Raw 写入能力

M3 已完成。实际入口和边界如下：

- `write_dc_index_partition(...)` 将三个 `idx_type` 放在同一 bounded code-page batch 中，共享单分区请求/重试/时间预算；单类型为空允许，三类全空失败。
- `write_dc_daily_partition(...)` 使用日期分页，保留 `category` 并以 `(ts_code, trade_date, category)` 做重复校验。
- `write_dc_member_partition(...)` 只接受外部给定的 `candidate_codes`，每次只请求一个 `ts_code`，空代码可记录，全部为空失败；请求失败、未尝试代码、预算超限均不 promote。
- `_promote_table(...)` 在 DuckDB 临时表上完成字段/日期/代码/名称/主键校验，使用唯一 staging 文件，显式回读 schema 和行数后才 `os.replace`。
- `export_dc_member_partition_from_prod_db(...)` 只投影 `trade_date, ts_code, con_code, name`，使用 named cursor 和 `fetchmany`，上下文结束 rollback；目标文件失败时保持原样。

本地验证命令：

```bash
PYTHONPATH=src uv run --project . --with pytest python -m pytest \\
  tests/test_tushare_request_policy.py \\
  tests/test_dc_board_raw_io.py \\
  tests/test_dc_board_bootstrap.py \\
  tests/test_dc_board_performance.py \\
  tests/test_run_contract_static_gates.py
```

结果：`96 passed` 的核心回归，另有 1 个 1,022 代码性能样本通过；报告为 `/private/tmp/dc_board_m3_performance_20260714.json`。测试只使用临时/内存数据，未运行 `dg`、未写正式湖、未写正式 Dagster DB。

进入 M4 的条件已满足：单日临时 writer、失败不覆盖、分页/预算/回读校验和只读 Bootstrap 流式边界全部通过。

### M4：Raw Dagster 接入（历史基线，M9-R 待迁移）

M4 已完成，实际实现如下：

- `assets/dc_board_raw.py` 的三个 asset 当时使用 `cn_a_index_trade_days`，只处理 `context.partition_key`，调用 M3 writer 并写入结构化 materialization metadata。M9-R 将其分别迁移到三个专属 partition set。
- `raw_tushare_dc_member` 的 candidate planner 只读取目标日 raw `dc_index` 与最近存在的历史 member 分区；第一个 expected 日期允许无历史 baseline，后续日期缺 baseline 或 candidate 超过 `DC_BOARD_MAX_REQUESTS_PER_PARTITION` 直接 fail closed。
- `checks/dc_board_checks.py` 的三个 core check 历史上显式声明 `partitions_def=cn_a_index_trade_days`、`blocking=True`，正式路径禁止多分区聚合结果；M9-R 迁移后必须改为对应专属 partition set，并在当前文件检查之外接入 source closure/同日关系门禁。
- `asset_guards/dc_board_lake_readiness.py` 复用 `ContinuityBatchReadiness`/`ContinuityDateReadiness`，缺文件为 `materialized=False`，文件存在但语义失败为 `materialized=True, checks_passed=False`；一个 batch 调用最多扫描最近 10 日文件。
- `sensors/dc_board_sensor.py` 的每个 sensor tick 只打开一个 DuckDB connection，先做 expected calendar/registered partition 门禁，再做 batch readiness；`dc_member` 先要求 raw `dc_index` 窗口连续，不在 sensor 热路径计算 candidate 或请求 Tushare。三个 sensor 默认 `STOPPED`，每 tick 最多一个 `RunRequest`。
- `jobs/dc_board.py` 的三个 job 只选择各自 Raw asset 与 checks，不选择 Silver，不加入多分区 check。

M4 本地验证：M3 + M4 scoped suite `112 passed`；完整 definitions load 可见三资产、三 check、三 job、三 sensor。验证未运行 `dg launch`、未启动 daemon/webserver、未启用 sensor、未访问正式 lake/DB。

产出：Raw definitions、sensor 测试、单分区 check event 归属测试。

进入 M5 的条件已满足：sensor 每 tick 最多提交一个 first-not-ready 分区；不读 Dagster event history；默认 sensor 仍为 `STOPPED`；M3 writer/static gate 未回退。

### M5：Silver 写入与核心 check（历史基线，M9-R 待迁移分区与关系门禁）

#### M5.1 实际代码边界

- Silver writer 与 asset 位于 `defs/assets/dc_board_silver.py`，没有把 Dagster decorator 加回 M3 的 `defs/assets/dc_board.py`。
- `_SPECS` 为三类数据冻结 Raw schema、Silver schema、物理路径、业务主键和规范化/rejection SQL：`dc_index` 使用 `(ts_code, trade_date)`，`dc_member` 使用 `(trade_date, ts_code, con_code)`，`dc_daily` 使用 `(ts_code, trade_date, category)`。
- 每个 writer 先验证 Raw 文件存在、schema 与 Raw contract 一致、目标日期是唯一 SSE open date、源行数大于 0；再用 DuckDB 集合 SQL 完成日期解析、trim/uppercase、身份字段和数值域验证。
- 同一业务主键的完全相同行通过 `SELECT DISTINCT` 去重；同一业务主键存在不同业务值时抛 `DcBoardSilverValidationError`。拒绝行、重复数、冲突数写入内存态结果与 materialization metadata，不写入业务列。
- 输出使用 `target.parquet.m5-<uuid>.tmp`，DuckDB `COPY` 后回读 schema 和行数，全部通过后才 `os.replace`；任意异常删除 staging 并保持已有 target 不变。
- `silver_dc_index`、`silver_dc_member`、`silver_dc_daily` 历史上均使用 `cn_a_index_trade_days`、`deps=[对应 raw asset]`、同一 partition 单次执行；M9-R 必须分别迁移到对应专属 partition set，并将同日关系审计纳入正式成功门禁。

#### M5.2 Core check 实现

`defs/checks/dc_board_silver_checks.py` 提供三个 check：

```text
silver_dc_index_core_check
silver_dc_member_core_check
silver_dc_daily_core_check
```

每个 check 在历史实现中显式设置 `partitions_def=cn_a_index_trade_days`、`blocking=True`，并通过 `additional_deps` 绑定对应 Raw asset。M9-R 必须改为对应的专属 partition set，并把同日关系纳入正式成功门禁。check 只读取当前 Silver Parquet，使用 DuckDB set-based SQL 检查文件/行数、schema、分区日期、业务主键非空唯一、板块/股票身份字段和数值域。失败 metadata 固定包含 `failed_rules`、`reason_code`、`partition_key`、`checked_row_count`、`failed_row_count`、文件路径和最多 5 条样本。不存在 Dagster event history、Tushare 或 Prod DB 读取。

#### M5.3 联调与验证

- `tests/test_dc_board_silver.py` 覆盖三类 Silver writer、日期规范化、`category` 主键保留、完全重复去重、冲突主键拒绝、分区日期错误和失败不覆盖。
- `tests/test_dc_board_silver_definitions.py` 与静态门禁覆盖三个 asset/check 的分区和依赖边界，并确认 M5 没有新增 job/sensor。
- M3/M4/M5 scoped suite 结果为 `123 passed`；定义加载可见 66 个 asset 和新增三个 Silver check。仅使用临时/内存 lake，未运行 `dg launch`、未启动 daemon/webserver，未写正式湖、Dagster DB 或事件。
- 临时性能样本 `/private/tmp/dc_board_m5_performance_20260714.json` 使用每类 3,000 行：`dc_index=24.094ms`、`dc_member=20.839ms`、`dc_daily=21.587ms`；三类 source/output 均为 3,000 行，重复删除为 0。该样本不替代 M7 全量 Bootstrap 的磁盘、日期循环和总耗时验证。

进入 M6 的条件已满足：同日 Raw ready 后 Silver 能生成正确分区；失败不覆盖已有文件；跨数据集历史非等集不误阻断；三个 check 都是单分区可归因 check。

### M6：Silver Dagster 接入（历史基线，M9-R 待迁移分区与 Raw 完整成功门禁）

#### M6.1 文件与共享规则

新增或修改：

| 文件 | 责任 |
| --- | --- |
| `defs/asset_guards/dc_board_silver_quality.py` | Silver core check 与 readiness 共用的 schema、主键、身份和数值域规则 |
| `defs/asset_guards/dc_board_silver_lake_readiness.py` | 三个 Silver batch readiness，返回内存态 `ContinuityBatchReadiness` |
| `defs/jobs/dc_board_silver.py` | 三个只选择 Silver asset/check 的单分区 job |
| `defs/sensors/dc_board_silver_sensor.py` | 三个默认停止的 Silver sensor、Raw/Silver frontier 门禁和 cursor |
| `defs/checks/dc_board_silver_checks.py` | 复用共享质量规则，保持 check 名称和单分区归属不变 |

三个 job/sensor 名称固定为：

```text
silver_dc_index_update_job
silver_dc_member_update_job
silver_dc_daily_update_job
```

#### M6.2 Readiness SQL 语义

历史实现每个 sensor tick 使用一个 DuckDB connection 加载 `silver_trade_calendar` 和最近 10 个 expected `cn_a_index_trade_days`，然后批量计算同窗口的 Raw/Silver 状态。M9-R 迁移后改为读取对应专属 partition set，并在 Silver 提交前要求 Raw source closure 完整成功。

Silver readiness 复用 core check 的完整规则：

1. `DESCRIBE` 校验列顺序和类型。
2. 按路径提取分区日期，检查 `trade_date` 和行数。
3. 按业务主键聚合，检查空键和重复键。
4. 检查板块代码、股票代码、`idx_type`、`category` 和名称规则。
5. 检查价格、数量、比例和金额数值域。

文件缺失返回 `materialized=False`；文件存在但为空或任一规则失败返回 `materialized=True, checks_passed=False`，进入人工处理分支，不自动覆盖已有 Silver 文件。

#### M6.3 Sensor 选择与 Raw frontier 门禁

```text
registered partition gap
    -> Raw batch readiness
    -> Silver batch readiness
    -> Silver first-not-ready
    -> Raw frontier comparison
    -> one RunRequest or SkipReason
```

Raw first-not-ready `<` 或 `==` Silver target 时 skip；Raw first-not-ready `>` Silver target 或 Raw 全 ready 时，允许提交 Silver target。Silver materialized check failure 始终 skip，不重跑。

每次最多返回一个 RunRequest，run key 由 `build_asset_update_run_key` 生成：

```text
silver_dc_index_update:{trade_date}
silver_dc_member_update:{trade_date}
silver_dc_daily_update:{trade_date}
```

Sensor 不调用 `get_event_records`，不访问 Tushare/Prod DB，不解析 run key。cursor 只保存 ASCII reason code、阻断组件、日期 frontier、文件数、耗时和有限样本。

#### M6.4 测试与性能结果

- 新增 readiness、sensor、definition/static gate 测试，覆盖 Raw 阻断、Silver 首个缺口、Raw 较晚缺口、materialized check failure、注册分区缺口、单连接和单 RunRequest。
- M3-M6 scoped suite：`137 passed`。
- 定义加载可见 66 个 asset、162 个 asset checks，以及三组新增 Silver job/sensor。
- 临时性能报告：`/private/tmp/dc_board_m6_readiness_benchmark_20260715.json`；10 日 × 3 数据集共扫描 30 个 Silver 文件，三个 helper 均 10/10 ready，耗时约 4.972ms、5.352ms、5.578ms。
- 本阶段没有正式 lake 写入、Dagster DB 写入、event backfill、`dg launch` 或 sensor 启用。

产出：Silver batch readiness、三个 job、三个 sensor、cursor/frontier 回归测试和临时 lake 性能报告。

进入 M7 的条件已满足：Raw ready 可触发 Silver；Raw 未 ready 阻断 Silver；materialized check problem 不自动覆盖；最近 10 日、单连接、单分区、无 event history 扫描的性能门禁通过。

### M7：全量 Bootstrap

核心任务：`dc_index` / `dc_daily` 从起始日期开始请求 Tushare；`dc_member` 从 prod DB 只读导出历史分区。按日期生成 staging，执行各自来源的字段/日期/主键/行数门禁和有限对照，全部通过后原子 promote Raw，再生成 Silver。

#### M7A：只读 Planner/CLI 与源/目标审计（已完成）

新增文件：

- `orchestrator/defs/bootstrap/dc_board_bootstrap_plan.py`
- `orchestrator/defs/bootstrap/dc_board_bootstrap_cli.py`
- `orchestrator/tests/test_dc_board_bootstrap_plan.py`

实现细节：

1. CLI 只注册 `dry-run` 子命令，没有 `apply`、`os.replace`、Dagster event 或动态分区写入路径。
2. 日期计划从 `silver_trade_calendar` 的 `exchange='SSE' AND is_open=true` 生成，按数据集起点裁剪，并输出日期 fingerprint；不读取 Dagster dynamic partition 作为日期事实。
3. 默认拒绝未来日期。实际全量审计显式固定到 `2026-07-14`，因为日历含未来日期且当日 `2026-07-15` 在审计时尚未完成源数据。
4. `dc_index` 复用有界代码分页，`dc_daily` 复用有界日期分页；列漂移、分页失败、空结果、主键重复、日期越界和身份错误都进入 fail-closed 报告。
5. `dc_member` dry-run 使用 Prod 只读事务、named cursor、`fetchmany` 和数据库侧 set-based 聚合，按日期返回行数、重复主键、代码/名称/日期错误；正式 member writer 仍使用 `fetchmany` 流式导出，不把全历史装入 Python。
6. Raw/Silver 目标通过已有 batch readiness 检查：缺失是待生成，存在但核心语义错误是冲突，默认禁止覆盖。

最终只读报告：`/private/tmp/dc_board_m7_bootstrap_dry_run_20260715_v7.json`。

- `should_stop=false`，有效结束日 `2026-07-14`。
- expected dates：`dc_index=377`、`dc_member=377`、`dc_daily=611`；Raw/Silver 预计文件 `2730` 个。
- source rows：`dc_index=241,948`、`dc_member=25,418,099`、`dc_daily=596,200`。
- source elapsed：`dc_index=232,424.293ms`、`dc_member=86,700.496ms`、`dc_daily=75,199.453ms`；总耗时 `394,717.231ms`。
- Tushare requests：`dc_index=1,131`、`dc_daily=612`；Prod member aggregate cursor chunks `377`。
- Raw/Silver 目标均 missing，invalid conflict `0`，existing bytes `0`；没有正式 lake 写入。

#### M7E：临时 lake 联调（已完成）

`tests/test_dc_board_m7_sample.py` 使用起始、中间、最新三个代表日期，在唯一临时目录中完成：

```text
Tushare fake / Prod-style member stream
    -> Raw staging + atomic promote
    -> Raw file read-back
    -> Silver DuckDB set-based writer
    -> Silver file read-back
```

测试确认 Raw/Silver 文件非空、schema 可读、日期分区正确、失败不覆盖既有目标，且无 staging 残留。M7A/M7E 与 M3/M5 相关测试合计 `25 passed`。

#### M7F-M7I：正式写入与全量对账（已完成；事件/分区为历史 Bootstrap 基线）

M7F 已按最多 20 个交易日批次串行生成 Raw，M7G 已完成 DuckDB 全量对账。首次对账发现 `dc_index[2026-06-23]` 少 `496` 行后立即停止；批准后使用已经过 Tushare 重查和临时 writer 验证的 `1,021` 行 staging 做定点原子重发布。旧文件备份为 `/private/tmp/dc_board_m7_dc_index_2026-06-23_before_republish_20260715T053028Z.parquet`，重发布报告为 `/private/tmp/dc_board_m7_dc_index_republish_20260715T053028Z.json`。

重发布后的 Raw 对账 `/private/tmp/dc_board_m7_raw_audit_20260715.json` 通过：`dc_index=377/377`、`dc_member=377/377`、`dc_daily=611/611`，Raw 实际行数分别为 `241,948`、`25,418,099`、`596,200`，与 v7 源审计一致，missing/invalid/staging residue 均为 `0`。

M7H 已按相同日期计划和最多 20 日串行批次生成 `1365` 个 Silver 文件，M7I 对账 `/private/tmp/dc_board_m7_silver_audit_20260715.json` 通过。最终汇总 `/private/tmp/dc_board_m7_final_reconciliation_20260715.json` 为 `should_stop=false`；正式 Raw/Silver 共 `2730` 个文件，无 staging 残留。

### M8：Dagster 历史事件与验收

#### M8.1 实现边界

新增 `bootstrap/dc_board_events.py` 和 `bootstrap/dc_board_events_cli.py`。历史事件计划读取
M7 v7 日期 fingerprint、Raw/Silver 对账报告和当时的 `cn_a_index_trade_days` 已注册分区；不从
Dagster event history 推导湖事实。六个资产共用一次 plan 中的 DuckDB connection，分别执行
完整 Raw/Silver core readiness，Python 只汇总状态，不逐文件重扫。

- 全量 materialization：`dc_index` Raw/Silver 各 `377`，`dc_member` Raw/Silver 各 `377`，
  `dc_daily` Raw/Silver 各 `611`，共 `2730` 条。
- 最近 20 日 check：六个资产各 `20` 条，共 `120` 条；每条 check 显式带
  `partition=trade_date`、`blocking=True` 和 target materialization data。
- apply 必须显式传入 `--confirm-event-write`；dry-run 不调用 event 写入 API。apply 不写
  Parquet、不运行 job/sensor、不请求 Tushare/Prod DB、不注册动态分区。
- `raw_tushare_dc_member` catalog event policy 为 `supports_runless_event_backfill`，因为其
  历史事实来自 Prod DB 直写湖文件，不能把该分区描述成只能由 Dagster run 产生。

#### M8.2 实际执行与验收

- dry-run：`/private/tmp/dc_board_m8_events_dry_run_20260715.json`，`should_stop=false`，
  计划 materialization `2730`、check `120`、总事件 `2850`。
- apply：`/private/tmp/dc_board_m8_events_apply_20260715.json`，实际报告
  materialization `2730`、check `120`、总事件 `2850`，无跳过、无失败。
- post verify：`/private/tmp/dc_board_m8_events_post_verify_20260715.json`，六个资产的
  materialization 全部达到各自 expected 日期数；每个核心 check 的
  `asset_check_executions.partition` 正好覆盖最近 20 个交易日，target materialization
  storage id 非空，最近 20 日 readiness 全部通过；动态分区 `6427` 不变。
- post dry-run：`/private/tmp/dc_board_m8_events_post_dry_run_20260715.json`，所有资产
  `planned_event_count=0`，证明重复执行不会重复补录。

产出：事件对账报告和数据集验收报告。

该 M8 验收只证明历史 Bootstrap event 的分区归属和最近 20 日旧 readiness 可读；它不证明旧共享分区适合日常自动触发。进入 M9-R 的前置条件满足，不能据此启用旧 sensor。

### M9-R：板块分区与完整性门禁修复（历史实施记录）

M9-R 是当时日常启用前的必要修复专项。以下记录保留其代码和本地验证时的事实；不描述当前
Dagster instance 的 sensor 状态。其专属分区、Lake core check、同日关系和 writer 基础 closure 继续有效，
但 Raw availability 小页 probe 已被 M10 替代：

1. **R0 影响面审计**：核对 `cn_a_index_trade_days` 的所有消费者，特别是 Raw/Silver asset、core check、job、sensor、Gold daily technical 和相关测试；形成旧分区口径清单。
2. **R1 Contract**：在 `partitions.py` 和 `run_contracts/dc_board.py` 增加三个专属分区、起点映射、probe 上限、source closure 计数模型和 ASCII reason code；不新增状态实体。
3. **R2 分区注册**：新增三个 calendar-only registration sensor。通过临时 calendar fixtures 验证三类起点不同、未来日期不注册、重复注册幂等、源站不可用不影响注册。
4. **R3 Writer source closure**：在 Raw writer 结果中补齐请求终态、失败/未尝试、合法空响应、分页和源/写入行数对账；任何异常都在 promote 前 fail closed。
5. **R4 Core check / relation audit**：扩展合并核心 check 和 readiness，验证文件质量、类型/category 覆盖、`dc_daily` 与 `dc_index` 同日代码集合、`dc_member` 请求终态闭环；保持每资产一个 blocking check。
6. **R5 Trigger sensors**：Raw sensor 接入 bounded source probe 和专属 partition set；Silver sensor 接入新的 Raw 完整成功 gate；Gold technical normal/repair 跟随 daily 专属分区。
7. **R6 临时 lake 验证**：覆盖起始日、中间日、最新日、源部分返回、合法空响应、失败代码、未尝试代码、跨表集合不一致和旧目标不覆盖。
8. **R7 性能回归**：验证最近 10 日 batch readiness 单连接、单次 source probe ≤8 秒、event history=0、每 tick ≤1 request、cursor 小且 ASCII；任何接近 RPC deadline 的场景停止。
9. **R8 正式切换前审计**：definitions 静态检查、专属动态分区只读核对、旧 sensor 停止、备份当前 cursor/active run 状态；正式切换和启用另行批准。

#### R5.1 上游 frontier 比较规则

Raw `dc_daily` 和 `dc_member` 依赖同日 `raw_dc_index`，但依赖关系不能实现为“只要上游窗口存在任何未就绪日期就阻断”。每个 sensor 必须先计算自身的
`first_not_ready_trade_date`，再计算上游 `raw_dc_index` 的首个未就绪日期，并按日期比较：

| 上游 `raw_dc_index` 首个未就绪日期 | 自身目标日期 | 处理 |
| --- | --- | --- |
| 早于自身目标 | 任意 | 阻断自身 run |
| 等于自身目标 | 任意 | 阻断自身 run |
| 晚于自身目标 | 已存在更早缺口 | 允许提交自身目标 |
| 无上游缺口 | 已存在自身缺口 | 允许提交自身目标 |

自身 materialized 但 blocking check 失败时，优先按自身失败语义停止，不能被上游状态覆盖。该规则保证上游较晚日期的缺口不会阻断下游较早日期的补洞，同时仍保证不会越过上游尚未覆盖的同日或更早日期。

2026-07-17 的只读运行审计曾观察到：`raw_dc_index` 首个缺口为 `2026-07-17`，而 `raw_dc_daily` / `raw_dc_member` 自身首个缺口为 `2026-07-15`。旧实现只要发现上游有缺口就直接 skip，导致 `2026-07-15` 无法提交；这属于共享 sensor 的 frontier 门禁实现错误，不是源数据缺失或分区注册错误。实现必须在同一个 DuckDB connection 内完成自身和上游最近 10 日 batch readiness，不能回流 Dagster event history、Tushare 请求或 Prod DB 读取。

事件边界：M8 已写入的历史 event 作为审计事实保留，不删除、不自动改写、不用于 source readiness；新定义切换后的事件使用专属 partition set。旧事件如需迁移，另开事件对账/补录专项，不能由 M9-R 隐式完成。

M9-R 的 source closure 当时分为两层，不能混为一谈：

1. **可用性层（已由 M10 取代）**：Raw sensor 只对最近窗口的 first-not-ready 缺失文件做有界 source probe。该 probe 曾只回答“当前是否值得尝试一次 run”；它不请求全量，因而不能证明源端完整。
2. **事实层**：asset writer 在 run 内使用完整 bounded request/streaming export，并在 staging promote 前验证请求终态、分页、日期、列、主键、类别覆盖、源/写入行数和失败/未尝试集合。通过后才原子替换湖文件。随后 core check/readiness 用 DuckDB 复核已落湖文件和同日板块关系，只有三层都通过才返回 `ready=True`。

因此，“成功更新”不是 `source probe ready`、文件存在或 row count > 0；而是 **writer source closure + lake core check + same-day relation gate** 全部通过。Dagster 的事件顺序可能先记录 materialization、再记录 blocking check failure；本专项用 ready frontier 作为自动链路的成功标准，materialization event 不能单独放行下游。

M9-R 通过条件：

- 三类资产使用正确的专属 partition set；旧 `cn_a_index_trade_days` 不再参与正式板块链路。
- 小页 source probe 只属于历史筛选策略；M10 以稳定 prod reference + 完整 Tushare 对照替代。更新成功仍必须同时满足 source closure、core check 和同日关系闭环。
- 任一 partial response、failed/unattempted request、source/output row mismatch、code set mismatch 都不能进入 ready frontier。
- 不自动覆盖已 materialize 但 check 失败的文件，不读取 Dagster event history，不扩大 sensor 窗口。

本轮本地回归：板块 Raw/Silver/Gold 定义、readiness、source probe、分区注册、关系审计、临时 lake 和静态门禁共 `155 passed`；未运行 `dg`、未启用 sensor、未写正式 lake 或 Dagster event。

### M10：稳定 prod 基线与完整 Tushare 对照（M10/M10.1 代码完成，2026-07-24 历史恢复已验证）

M10 是本 LLD 当前唯一的 Raw 日常 source-finalization 方案。它的目标是拒绝“源端能返回少量行但尚未
发布完整当天目录”的中间状态；不增加 Dagster 事件、check、资产、job、sensor、分区或 Lake 状态文件。

执行顺序固定：

1. **T0 只读 identity 审计（已完成）**：用 prod readonly transaction 核实 `core_serving.dc_index`、`dc_daily`、
   `dc_member` 的列、主键、当前日 `(type, code)` 与 `(ts_code, con_code)` identity 对照可行性，并记录
   读行数、耗时和查询计划。若 prod 语义与 Tushare Raw schema 不可直接对齐，停止，不猜测映射。
2. **T1 Contract / config（已完成）**：实现 2.4 中的单一 policy contract、紧凑 reference dataclass、run-scoped
   `DcBoardIndexReferenceConfig` 和统一 run-config builder。禁止在 run key、cursor 人可见字段或 Lake
   文件写入完整参考集合。
3. **T2 Raw index gate（已完成）**：把当前 `limit=1` probe 替换为当前日双 prod snapshot、稳定后的一次完整
   Tushare index/daily identity 对照；保持 600 秒 sensor 间隔、最近 10 日 window 和每 tick 最多一个 run。
4. **T3 Writer closure（已完成）**：三个 Raw writer 注入 readonly prod reference，index 校验冻结 fingerprint，daily
   做 raw-index/Tushare/prod 三方闭环，member 做同日候选与 pair 差集。任何失败保留正式 Parquet 原样。
5. **T4 本地验证（已完成）**：全部 fake prod/Tushare 正负向测试、静态门禁和性能测试通过；M10 定向回归 `99` 条，资产治理与 cursor contract 回归 `18` 条，Bootstrap/M7 样本调用通过。确认没有新 check、
   event、asset、job 或 member sensor 全量请求。
6. **T5 正式历史恢复验证（2026-07-26 已完成）**：`dg check defs` 成功；对 2026-07-24 读取 prod reference 与完整 Tushare index/daily 对照，均为零 identity 差异。随后只重建缺失的 Raw/Silver member，并以全链路文件、check、code-set 与 prod pair 双向差集审计收口。该验证写入 Lake 和 Dagster event，但没有写 prod 或动态分区。
7. **T6 当前日启动验证（2026-07-27 已完成）**：先用正式 `raw_tushare_dc_member_core_check` 的同一函数复核 2026-07-23 当前文件事实，确认 member/index 同日关系差异为零后，只补录一条绑定既有 materialization `6815686` 的 runless passed check event。随后通过当前存活 code server 启动 raw index sensor；第一、二份 prod 快照相隔超过 300 秒且 fingerprint 均为 `58ff4253...564d8d4`，完整 Tushare index/daily 对照通过，才自然提交 `raw_tushare_dc_index_update_job[2026-07-27]`。该 index run、依赖的 raw daily run 和 raw member run 均成功；member 产出 91,581 行、1022 次请求、零 pair 差异、零定向重试，核心 check passed。没有 prod 写入或手工提交日常 run。

#### M10.1：`dc_member` 成功但不完整响应的一轮定向重试（代码与本地验证已完成）

**问题边界。** 当前 `write_dc_member_partition(...)` 使用 `execute_bounded_code_pages(...)` 完成当天全部
板块请求，再把 DuckDB 临时表 `dc_board_rows` 与 prod `(ts_code, con_code)` 做双向差集。2026-07-24 的两次
正式 run 证明：Tushare 可能在没有抛出网络异常的情况下少返回成员关系；现有 policy 将这类调用视为成功，
最终只能在 pair 差集阶段 fail closed。该行为没有写坏 Lake，但也没有在同一 run 内恢复瞬时少返回。

**必须保持的硬口径。**

1. Tushare 仍是日常 member 的唯一业务来源；prod 只提供同日只读 identity 基线，严禁用 prod 行填补
   Tushare 缺行。
2. 首轮请求、分页、字段验证、候选集合、staging、原子 promote、资产键、check、job、sensor、分区、run key
   和 Lake schema 全部保持不变。
3. 只有“首轮请求全部完成、无请求/字段/日期/key 错误，且 pair 差异仅为 missing”才能进入一轮定向重试。
   extra pair、重复/空 key、日期错误、跨请求代码响应、列漂移、failed/unattempted code 一律直接失败。
4. 首轮和定向重试必须共享**同一个** request runner：最小间隔 `0.13s`、最多 3 次网络异常重试、
   `1/2/4s` 退避（单次最多 `8s`）、总请求最多 `1,200`、总耗时最多 `600s`。禁止第二轮重新构造 policy
   而获得新的计数或时间预算。
5. 只允许一轮：将 missing pair 按 `ts_code` 去重、排序，逐板块重新分页请求；用该板块的完整第二轮行替换
   临时表中的第一轮行，再做一次完整 pair 双向差集。最终 diff 非零或预算停止时不 promote。
6. member 全量请求和 pair 对照仍只在 asset run 内完成。sensor 仍只做最近 10 日期 readiness 与同日 raw index
   frontier，不允许把成员请求或约九万级 pair 对照搬入热路径。

**精确代码落点。**

| 位置 | 变更 |
| --- | --- |
| `defs/tushare_request_policy.py` | 保留 `execute_bounded_code_pages(...)` 的既有调用者语义；抽出一个由 session 持有 `_BoundedRequestRunner` 的公开、有界分页执行入口，使同一 writer 可以先执行首轮、再执行定向轮，而不重置 request count、elapsed time 或 rate limiter。不得把 DC 业务差集逻辑放入通用 policy。 |
| `defs/assets/dc_board.py` | 将 `_validate_dc_member_pairs_against_prod(...)` 收敛为可返回 missing/extra counts、排序后的 repair code scope 和有限样本的内部 diff helper；`write_dc_member_partition(...)` 在 missing-only 时调用同一 session 的第二轮，删除临时表内这些 `ts_code` 的首轮行并写入第二轮行，然后复用最终校验与既有 `_promote_table(...)`。 |
| `defs/assets/dc_board.py` 的结果/metadata 路径 | 只增加聚合诊断字段：首轮 missing pair 数、repair code 数、repair request/page/retry 数、最终 pair diff 和总耗时。失败异常最多附 20 个样本；禁止把完整 code/pair 集合写入 metadata、cursor 或 run config。 |
| `defs/asset_guards/dc_board_source_probe.py`、`defs/sensors/dc_board_sensor.py` | 不改 member sensor 的请求范围、最小间隔、cursor runtime state、run key 或 run request。M10.1 不增加 sensor source probe。 |

现有 `execute_bounded_code_pages(...)` 每次调用都会新建 `_BoundedRequestRunner`；因此实现不能在 pair diff 后简单再调用一次同名 helper。若这样做，会错误地重新获得 1,200 次和 600 秒预算，违反本 LLD。新 session/continuation 入口必须让两轮共享同一计数器、时钟和 rate limiter，并在测试中直接断言总计数和总 elapsed 边界。

**测试与性能门禁。**

1. `tests/test_tushare_request_policy.py`：验证两轮 session 的请求间隔、retry/backoff、分页和累计
   request/time budget；第二轮不能重置首轮额度。
2. `tests/test_dc_board_raw_io.py`：覆盖首轮无差异不发第二轮、单/多板块 missing-only 成功恢复、第二轮
   replace 而非 append、重试仍缺失不 promote、extra/重复/空 key/日期错误/请求错误不进入 repair、已有目标文件
   在任意失败下保持原样。
3. `tests/test_dc_board_performance.py`：记录首轮、定向轮与合计的 request/page/retry/elapsed；正常路径额外
   请求必须为 0，异常路径只等于 repair scope 的分页请求。用 1,022 代码首轮和临界剩余额度验证超过
   `1,200` 或 `600s` 时 fail closed。
4. `tests/test_dc_board_sensors.py`、`tests/test_run_contract_static_gates.py`：锁定 member sensor 不导入或调用
   member 全量 request/pair diff，run key 和 600 秒 sensor 间隔不变；静态禁止“第二轮新 policy/new budget”。
5. 本地测试全绿后，先做正式 instance/read-only 的请求量和失败样本审计，再另行审批任何正式 run；本开发阶段
   不写 Lake、prod、Dagster DB、dynamic partition 或 event。

实现结果：`BoundedCodePageRequestSession` 让首轮与定向轮复用同一个 `_BoundedRequestRunner`；既有
`execute_bounded_code_pages(...)` 保持单轮 API 与调用方行为不变。member writer 在进入 pair diff 前复用既有
结构校验，pair 仅 missing 时以临时 repair-code 表替换受影响板块的首轮行，最终差异归零才调用既有 promote。
成功 materialization 新增的都是聚合诊断字段，失败文本最多包含 20 个 pair 样本。定向回归
`120 passed`。2026-07-26 的正式历史恢复中，Raw member run `f1071ca3-2868-4265-81c4-3b992c2aa010` 首轮仅缺
`38` 个 pair，定向重试 `BK0477.DC` 一次后差集归零；Silver member run
`3e4acedd-13ab-4ac8-a993-1fd1ede4b066` 成功，最终全链路审计报告为
`/private/tmp/dc_20260724_m10_recovery_final_audit_20260726_195812.json`。

**明确不做。** M10.1 不提升 `1,200` 次或 `600s` 限额，不把 prod 作为 fallback source，不做全量第二遍
扫描，不新增 production check/event/状态表，也不改变同日失败 run 的 run-key 去重语义。若一轮定向重试仍因
源端不完整失败，后续自动重试必须作为独立 M10.3 设计，单独决定次数、间隔、cursor/runtime state 和
`build_repair_attempt_run_key(...)` 是否适用；本轮不得隐式实现。

停止条件：prod 表缺列/主键或同日内部闭环不成立；Tushare 与已稳定 prod reference identity 不一致；完整
index sensor 超过 10 秒；需要让 member sensor 逐代码请求；需要新增 manifest/summary asset；M10.1 需要
重置请求预算、增加第二轮全量扫描或用 prod 填补 Tushare 缺行；或任何路径试图用 `limit=1`、文件存在、row count
或历史 event 代替完整 source closure。

#### M10.2：Tushare 源事实权威纠偏（代码与本地验证完成）

##### M10.2.1 当前缺陷与修正边界

当前代码虽然把三个日常 Raw asset 的 `source_system` 和 `source_method` 定义为 Tushare，却在四处让 prod
identity 成为不可绕过的内容裁决：

| 当前位置 | 当前行为 | 缺陷 |
| --- | --- | --- |
| `dc_board_sensor.py::_evaluate_raw_index_sensor(...)` | 两份 prod snapshot 稳定后，Tushare index/daily 必须与 prod identity 完全相等才提交 run | 把完成时机和内容权威混成同一件事 |
| `dc_board.py::write_dc_index_partition(...)` | writer 重新要求 prod fingerprint 不变，并要求完整 Tushare index/daily 等于 prod | Tushare 已通过结构检查仍可能因版本差异被永久拒绝 |
| `dc_board.py::write_dc_daily_partition(...)` | Tushare daily identity 必须等于 fresh prod daily identity | prod 实际裁决 Raw 行集合 |
| `dc_board.py::write_dc_member_partition(...)` | Tushare/prod pair 双向差集必须归零；extra pair 立即失败 | prod 稳定落后时，定向重试也无法进入 |

CodeGraph 影响面已核对：`require_closed_prod_dc_board_reference(...)` 直接影响三个 Raw writer 和
`test_dc_board_raw_io.py`；`compare_tushare_index_and_daily_to_reference(...)` 影响 index sensor、index writer
和 source-probe 测试；`load_prod_dc_member_pairs(...)` 影响 member writer 及其 pair-diff 测试；
`DcBoardIndexReferenceConfig` 还被 Raw index asset、run-config builder、M7 sample 和历史 bootstrap apply
调用。M10.2 必须一次性切换这些消费者，不保留旧 prod-authoritative helper 或 config alias。

2026-08-18 的正式证据如下：初次 run `d649d644-48b9-48c2-a7b5-120ef1229bf1` 为
`missing=36/extra=18`，重放 run `0b86e5de-dd2a-487f-9b97-ac75ad1d65bd` 为
`missing=5/extra=18`；两次均在 `_promote_table(...)` 前失败，目标 Parquet 不存在。第二次的 5 个 missing
pair 全部属于 `BK1516.DC`，18 个 extra pair 与第一次完全相同，共涉及 15 个唯一异常板块。这证明当前门禁
观察到了两个不同版本，不能证明 prod 内容比 Tushare 更正确。

M10.2 只修正日常 source-finalization 和 writer closure。以下边界不变：

1. 历史 `dc_member` Bootstrap 已从 prod 只读导出的文件和 metadata 不重写。
2. asset/job/sensor/check/partition/run key/Lake path/schema 不改名，不新增状态实体。
3. prod 继续只读，任何 prod 行不得进入日常 Raw staging。
4. Raw/Silver core check 与 lake readiness 不改语义。当前 check 已验证 schema、分区日期、空/重复 key、
   identity/value domain 和 `member_subset_index` / `index_subset_daily`，没有读取 prod，不需要新增 check。

##### M10.2.2 新 contract

`defs/run_contracts/dc_board.py` 保留观察时间下限、稳定间隔和请求预算，但拆分两种 fingerprint：

```text
prod_completion_fingerprint
  只证明 prod 当天 index/daily/member 聚合状态在两次观察间没有继续变化

tushare_source_fingerprint
  由通过结构检查的完整 Tushare index/daily 请求字段行规范化、排序后计算
  决定本次 raw_tushare_dc_index 实际允许写入的源快照
```

将 `DcBoardProdReferenceSnapshot` 重命名为 `DcBoardProdCompletionSnapshot`，其 identity 仅用于内部闭合、
计数、差异诊断和 completion fingerprint；删除“内容基线”文案。新增
`DcBoardTushareSourceSnapshot`，字段固定为 `trade_date`、index/daily identity、行数、source fingerprint；
source fingerprint 覆盖 `DC_INDEX_FIELDS` 和 `DC_DAILY_FIELDS` 的完整规范化业务行，不只覆盖 identity，避免
代码集合不变但行情值仍变化时误判为同一源快照；
完整业务行继续只停留在单次请求结果中，不进入 cursor 或 run config。

`defs/run_contracts/configs.py` 以 `DcBoardIndexSourceSnapshotConfig` 替换
`DcBoardIndexReferenceConfig`，run config 固定为：

```text
trade_date
prod_completion_observed_at
prod_completion_fingerprint
tushare_source_observed_at
tushare_source_fingerprint
```

五个字段都必须显式传入并校验日期、带时区时间和 lowercase SHA-256。删除旧
`reference_trade_date/reference_observed_at/reference_fingerprint` schema，不提供兼容解析。历史 bootstrap apply
和 M7 sample 只更新调用签名，不改变它们的写入来源、范围或执行方式。

##### M10.2.3 Source probe 与 sensor

`defs/asset_guards/dc_board_source_probe.py` 将当前
`compare_tushare_index_and_daily_to_reference(...)` 拆成两个职责清晰的 helper：

1. `load_prod_dc_board_completion_snapshot(...)`：沿用三次只读查询和内部闭合检查，只返回 completion 状态。
2. `load_tushare_dc_index_daily_source_snapshot(...)`：执行三类 index + daily 完整分页，验证字段、日期、
   请求终态、空/重复 key、三类 coverage 和 `index code set ⊆ daily code set`，计算 source fingerprint；同时
   可返回与 prod 的聚合差异，但 `ready` 不由 prod 差异决定。

删除 `require_tushare_index_and_daily_reference_match(...)` 和 `assert_dc_daily_rows_match_reference(...)` 的
prod-authoritative 语义。若需要差异 helper，只能命名为 audit/diagnostics，且返回值不能直接作为 promote
布尔门禁。

`defs/sensors/dc_board_sensor.py` 保留当前 21:15、prod 两轮稳定确认、最近 10 日窗口、每 tick 一个 run 和
600 秒 sensor 间隔。runtime state 从单一 `_PROD_REFERENCE_STATE_KEY` 拆为：

```text
dc_board_prod_completion: trade_date / fingerprint / observed_at
dc_board_tushare_source: trade_date / fingerprint / observed_at
```

处理顺序固定为：

1. prod completion 未闭合或仍变化，skip。
2. 第一份 Tushare source snapshot 结构不合法，skip。
3. Tushare 与 prod 内容相同，独立副本已经互相印证，立即提交 run。
4. 内容不同，保存 Tushare source fingerprint；下一 tick 再请求一次。
5. 第二份 Tushare source fingerprint 相同且结构仍合法，按 Tushare 提交；不同则以新 fingerprint 重新观察。

cursor 人可见 evidence 只保留 prod/source fingerprint 的短摘要、四个 identity diff count、观察时刻和简短中文
下一步。禁止完整 identity、board code、pair、分页明细或 prod 行。新增 reason code 固定为
`tushare_source_pending_confirmation`、`tushare_source_changed`；现有 `tushare_reference_mismatch` 退出 active
路径，只能作为历史 event/cursor 文本保留。

##### M10.2.4 Writer closure

`write_dc_index_partition(...)`：

1. 验证新 config。
2. 重新读取 prod completion snapshot，要求 completion fingerprint 未继续变化；该检查只防止在 prod 尚未
   稳定时执行，不比较 Tushare/prod 内容是否相等。
3. 重新完整请求 Tushare index/daily；结构必须闭合，source fingerprint 必须等于 config。
4. 只把本次 Tushare index 行写入 DuckDB staging，回读通过后原子 promote。

`write_dc_daily_partition(...)`：完整请求 Tushare daily 后，只执行 source 自身结构检查、三类 category、
同日 raw index identity 仍在当前 daily code set 中以及既有 staging 校验。prod 差异只形成聚合 diagnostics，
不得参与 promote 布尔值。

`write_dc_member_partition(...)`：首轮保持约千板块有界请求和结构校验；prod pair 只用于定位异常范围。算法固定为：

```text
diagnostic_diff = Tushare first round <-> prod pairs
affected_codes = sorted(unique(missing.ts_code union extra.ts_code))

affected_codes 为空
  -> 正常 promote

affected_codes 非空
  -> 使用同一个 BoundedCodePageRequestSession 重抓这些板块
  -> 第二份每板块完整规范化 Tushare raw row set 与第一份同板块结果比较
  -> 全部相同：用第二份替换临时表对应板块，允许保留 prod diff，继续 promote
  -> 任一变化、失败、未尝试、结构错误或预算不足：fail closed
```

M10.1 的 `missing-only` repair scope 被上述“双向差异板块稳定确认”完整替换，不保留 extra 立即失败或旧
missing-only 分支。首轮与第二轮继续共享 `0.13s / 1,200 requests / 600s` 预算；禁止构造第二个 runner，禁止
全市场重抓。materialization metadata 只增加聚合字段：prod missing/extra count、affected code count、source
stability request/page/retry count、stable source fingerprint；不写完整样本。

##### M10.2.5 性能模型

| 入口 | 稳态读取 | 差异路径最大增量 | 拒绝阈值 |
| --- | ---: | ---: | --- |
| index sensor | 两轮 prod completion 观察；确认 tick 4 个 Tushare 逻辑请求 | 下一 tick 再做 4 个，不在同一 tick 叠加 | 单 tick `<10s`，零 member 请求 |
| index writer | 3 个 prod completion 查询 + 4 个 Tushare 逻辑请求 | 仅 hash/diff CPU | source fingerprint 不同即拒绝 |
| daily writer | 3 个 prod completion查询 + 1 个 daily 分页流 | 仅 hash/diff CPU | 结构或 index coverage 不绿即拒绝 |
| member writer | 约 1,022 个板块请求 | 只请求 affected codes 及分页 | 合计 `<=1,200` 且 `<=600s` |

正式开发前的 P0 profiling 必须对 2026-08-18 的 15 个异常板块连续读取两份 Tushare 结果，记录每板块完整
raw row hash、pair count、页数、请求数、间隔和耗时；同时对最近实际日期批量统计 index/daily
prod/source diff。profiling 只读，
报告写 `/private/tmp`。若差异板块在有界间隔内不能稳定，或新增请求使 member 超预算，停止开发，不允许通过
提高限额、删除结构门禁或把 prod 行写入 Lake 解决。

P0 已完成，报告为 `/private/tmp/dc_board_m102_p0_profile_20260819_011903.json`。15 个异常板块的两份
完整 Tushare member 快照间隔 300 秒，全部 source fingerprint 稳定；两轮共 30 次请求，实际请求耗时约
4.309 秒（不含固定等待）。最近 5 个实际日期 `2026-08-12/13/14/17/18` 的 index/daily 每日使用 4 个
Tushare 逻辑请求完成审计，聚合 prod/source 差异均为 0。P0 `should_stop=false`。

##### M10.2.6 测试、静态门禁与推进顺序

| 测试文件 | 必须新增或修改的断言 |
| --- | --- |
| `tests/test_dc_board_source_probe.py` | source 自身结构闭合与 source fingerprint；prod 差异只产生 diagnostics；列漂移、分页失败、日期/key 错误仍 fail closed |
| `tests/test_dc_board_sensors.py` | prod 相同立即提交；prod 不同后两份 Tushare 相同才提交；source 变化重新观察；cursor 小于既有预算且无完整集合 |
| `tests/test_dc_board_raw_io.py` | index 按 source fingerprint 写；daily 不被 prod diff 否决；member missing/extra 双向差异都进入 affected-code 稳定确认；source 不稳定不覆盖目标 |
| `tests/test_tushare_request_policy.py` | member 两轮继续共享 limiter、retry、request/time budget |
| `tests/test_dc_board_performance.py` | 正常日零新增 member 请求；差异日只请求 affected codes；index sensor 单 tick 不做两轮 source 请求 |
| `tests/test_run_contract_configs.py` | 新五字段 config 严格校验；旧三字段 schema 被拒绝 |
| `tests/test_run_contract_static_gates.py` | 禁止 prod identity equality 作为 Tushare promote 条件；禁止 member 全市场第二轮；禁止 prod 行进入日常 Raw |
| `tests/test_dc_board_m7_sample.py`、bootstrap tests | 更新 config 消费者，证明历史 bootstrap 行为不变 |

推进顺序固定为：P0 只读 profiling；P1 contract/source helper；P2 sensor；P3 三个 writer；P4 测试与静态门禁；
P5 文档对账；P6 单独审批 `dg check defs` 和正式只读演练。M10.2 开发不触发 run、不写 Lake/prod/Dagster
DB、不启停 sensor。正式启用后先观察一个实际交易日；失败 run 自动重放仍属于 M10.3，不得混入本专项。

实际实施结果：P1-P5 已完成。`DcBoardProdCompletionSnapshot` 与 `DcBoardTushareSourceSnapshot` 已分离；
run config 已替换为 `DcBoardIndexSourceSnapshotConfig` 的五字段契约；index sensor 已实现“prod 完成稳定后，
prod/source 相同直接提交、不同则跨 tick 确认 Tushare source fingerprint”；三个 Raw writer 均只把 prod 差异
作为 diagnostics，member 只对双向差异涉及的板块做同 session 稳定确认。旧 reference helper/class/config
alias 在 active production source 中为零。定向 unittest `128` 条、bootstrap pytest `3` 条及 Ruff 定向检查
通过。P6 的 `dg check defs`、正式只读演练和生产启用尚未执行，仍需单独审批。

### M9：日常切换与观察（M10 完成后，待单独批准）

正式切换前先做只读 definitions、专属 dynamic partition、active run 和 cursor 审计；通过后才在 M10 代码下
启用或恢复对应的 Raw/Silver update sensors。连续观察至少 3 个实际交易日后，再单独决定是否启用 Gold
technical normal/repair sensor。观察记录必须包含 prod snapshot 计数/hash、完整 Tushare 对照结果、source
closure 计数、check reason、frontier、cursor、tick elapsed 和下游链路状态。M10 本轮不执行任何 sensor
enable 或正式 run。

### 阶段合并边界

- M2 + M3 可以合并开发，但必须先通过 M1B 的 prod Bootstrap 门禁和 M1C 的日常 Tushare 代码请求门禁。
- M4 + M5 可以在临时 lake 上联调，正式 sensor 和 event 验收仍要分别通过。
- M6 只能在 Raw/Silver 单日正确性已确认后推进。
- M7、M8、M9-R、M10、M9 必须分开执行，不能把全量请求、文件发布、事件补录、分区迁移、source-finalization
  修改和 sensor 启用合成一个不可回滚动作。

### 全局停止条件

任一阶段发现 Tushare 分页不完整、请求量超预算、单 tick 超过 Dagster RPC 安全预算、check 归属不正确、数据湖文件被部分覆盖或需要依赖历史 event 才能判断 ready，立即停在当前 milestone，不继续扩范围。

#### M10.3：已知源端占位行治理（代码完成）

2026-08-27 的只读审计发现，`BK1675.DC` 曾返回一条“历史新高”占位行：`leading` 为空或为 `-`、`leading_code` 为空，`pct_change`、`leading_pct`、`total_mv`、`turnover_rate` 为 0，`up_num`、`down_num` 为空。该行不是有效板块业务事实。不能按名称单独过滤，因为其它日期存在带真实领先股票和统计值的正常“历史新高/历史新低”记录。

占位行的唯一识别条件是上述字段与名称条件同时成立，并且实现时必须对所有 `AND/OR` 分组加括号。该规则集中在 `defs/run_contracts/dc_board.py`，由以下路径共同使用：

| 路径 | 行为 |
| --- | --- |
| `asset_guards/dc_board_source_probe.py` | Tushare `dc_index` 通过结构校验后过滤占位行，再做类型覆盖和 source fingerprint |
| `assets/dc_board.py` | Raw index 记录过滤数；`dc_daily` 覆盖和 member 诊断只按有效 index 集合 |
| `assets/dc_board_silver.py` | Silver index 在既有拒绝、冲突和原子 promote 前再次过滤 |
| `asset_guards/dc_board_raw_quality.py` / `dc_board_silver_quality.py` | Raw/Silver core check 和 readiness 将占位行判为身份不合法 |
| `asset_guards/dc_board_relations.py` | `index_subset_daily` 使用有效 index 集合，避免无效占位行制造假缺口 |

Tushare 仍是日常 Raw 的内容来源；prod 仍只提供完成时机与差异诊断，不会成为内容裁决源，也不会把 prod 行写入 Lake。当前本地 2026-08-27 四个相关目标文件均不存在，所以不做物理删除、不创建空文件、不写 Dagster event；后续重建会在现有 staging/原子替换边界内自动排除占位行。

验收要求：正常“历史新高/历史新低”保留；精确占位行在 source probe、Raw/Silver check 和 Silver writer 中得到预期结果；三类 index 类型过滤后仍齐全，否则 fail closed；正常路径请求次数、分区、schema、job/sensor 和 prod 只读语义不变。

实施结果：规则已在当前代码中完成，并通过 DC 专项测试 `99 passed`。只读审计报告 `/private/tmp/dc_board_20260827_placeholder_correction_audit.json` 显示，2026-08-27 的 raw/silver `dc_index` 与 `dc_daily` 目标文件均不存在，因此没有需要删除的物理行，本次修正为 no-op；没有写 Lake、prod、Dagster event 或动态分区。后续该日期若按现有链路重建，会在 source probe 和 Silver writer 两道边界排除精确占位行。

#### M10.3-P：prod 历史错误行清理（已完成）

当前代码只负责阻止占位行进入新的 DG Raw/Silver；prod 历史错误行已通过独立的数据修正操作清理，不能由日常 writer 顺手删除。执行前的只读证据为 `/private/tmp/dc_board_prod_cleanup_preflight_20260829.json`：

- `core_serving.dc_index` 在 `2026-08-27 + BK1675.DC` 命中 1 条完整占位行；
- `core_serving.dc_daily` 同范围为 0 条；
- `core_serving.dc_member` 同范围命中 1 条 `BK1675.DC - 688835.SH` 成员关系。

因此，修正单元固定为“删除 1 条 `dc_member` 孤立关系 + 删除 1 条满足完整占位条件的 `dc_index` 行”。只删除 index 会留下 member 对不存在板块的孤儿关系，并使 prod 完成闭环失效。`dc_daily` 没有目标行，不执行删除。

执行契约如下：

1. 执行前重新做精确只读复核，目标行数必须仍为 `dc_index=1`、`dc_member=1`、`dc_daily=0`，字段必须与 preflight 一致；否则停止。
2. 将两条目标记录做精确字段备份并生成 SHA-256 manifest；不做全表备份，不使用 Kopia，不记录密码。
3. 单事务锁定目标行，重新验证完整占位谓词；先删除 `dc_member`，再删除 `dc_index`，通过 `RETURNING` 确认删除数正好为 2。删除条件必须包含日期、板块代码和完整占位字段，禁止按名称或整日范围粗删。
4. 事务内验证目标两表均无记录、`dc_daily` 仍无记录、同日 prod 三表没有新孤儿关系；失败即回滚。
5. 提交后只读审计 prod 目标消失、非目标事实未变、完成快照不再出现 BK1675；DG Lake、Dagster 和 Tushare 均不写入。

该操作已获得 prod 数据写入批准并完成。提交后如需恢复，使用精确备份另起恢复操作；不会在日常同步代码中加入删除逻辑。由于本地 2026-08-27 目标文件不存在，prod 修正完成后也不生成 DG 历史文件，后续重建继续由现有 source probe/Silver writer 过滤占位行。

#### M10.3-P 实施结果（2026-08-29）

- 按 `AGENTS.local.md` 规定，使用 `bash scripts/psql-remote.sh` 连接远程业务库；未使用无权限的 `lake_raw_writer` 账号，也未绕过受控入口。
- 执行前重新复核仍为 `dc_index=1`、`dc_member=1`、`dc_daily=0`；精确备份 manifest 为 `/private/tmp/dc_board_prod_cleanup_backup_20260829/manifest.json`。
- 单事务删除严格为：`core_serving.dc_member` 1 条、`core_serving.dc_index` 1 条，`core_serving.dc_daily` 0 条。事务内删除数和闭环校验均通过。
- 提交后目标记录均为 0；同日剩余 `dc_index=1030`、`dc_member=93176`、`dc_daily=1030`，成员孤儿数为 0，占位行数为 0。
- 提交后审计报告为 `/private/tmp/dc_board_prod_cleanup_post_audit_20260829.json`。本次没有修改 Lake、Dagster、Tushare 或动态分区。

## 2026年11月18日板块成分恢复登记

本步原方案§13及quote-availability LLD§11完整规定目标、当前实现、同日范围、原任务/配置、读写、失败重跑、资源和验收。只恢复当日成分Raw/Silver，不修改源契约、代码、Prod或历史；执行结果落回该LLD第11节。

**18日成分恢复结果。** 原Raw/Silver均SUCCESS且核心检查绑定通过，100,425行与同日参照成分键一致，原两条sensor恢复。完整结果与运行ID见quote-availability LLD第11节执行结果。

<a id="dc-member-history-lld"></a>

## 15. 东方财富板块成分历史修复低层设计（2026-12-14，已确认设计）

本节落实[方案第 15 节](dagster-dc-board-data-onboarding-plan.md#dc-member-history-plan)。下文将正式文件和 DG 记录的只读核验结果与拟开发的行为分开。第 15.1 至 15.8 节为设计时证据，第 15.9 节记录隔离回放，第 15.10 节记录真实取数验证，第 15.11 至 15.14 节记录 10 月 20 日和 11 月 13 日的正式文件和事件验收，第 15.15 至 15.18 节记录 11 月 26 日的只读复核、候选验收、正式文件发布和事件验收。日期均指 2026 年上海交易日，实际采集与修订时间另记。

### 15.1 已核实的输入与候选

交易日以沪深共用的 SSE 日历为准。下列三个键均已登记在 `cn_a_dc_member_trade_days`。2026-12-14 按资产和分区读取最新物化及对应检查，六条检查均成功且对应同一运行与物化，六个无运行编号的检查位置均未占用。表中数字为物化和检查的事件存储编号。

| 日期 | 前后开市日 | 原始层物化 / 检查 | 标准层物化 / 检查 | 每层行数 |
|---|---|---|---|---:|
| 10-20 | 10-19 / 10-21 | 7684976 / 7684985 | 7686517 / 7686526 | 98,858 |
| 11-13 | 11-12 / 11-16 | 8090555 / 8090564 | 8090611 / 8090620 | 104,011 |
| 11-26 | 11-25 / 11-27 | 8425223 / 8425232 | 8425351 / 8425360 | 104,453 |

旧物化未携带文件 SHA-256 或 `audit_file_version`。按[原始层实现](../../orchestrator/src/orchestrator/defs/assets/dc_board.py)的 `_dc_member_rows_fingerprint` 对三日原文件分别重算四字段摘要，均吻合当时的 `tushare_source_fingerprint`。按日期标准化后，两层各日逐键、逐名称一致，无重复和错日，物化行数与文件相同。已有检查不单独充当文件版本。正式预演重取同一范围的当前证据，旧物化已变时重新评审受影响日，不能把此表当作执行时的查询结果。

下表使用方案第 14 节专项审计时的两次响应交叉核对。最后一列是该板块**完整源响应**的 SHA-256。依次取 `trade_date, ts_code, con_code, name`，日期用八位文本，字段去首尾空格，按四元组排序，序列化成不转义中文、逗号和冒号后不加空格的 JSON 数组，取 UTF-8 字节摘要，与上述函数一致。它限定本次候选内容，不能替代独立佐证或正式文件摘要。

| 日期 | 板块 | 成分数 | 新增 | 上涨 / 下跌 / 无日线 | 四字段摘要 |
|---|---|---:|---:|---:|---|
| 10-20 | BK1124.DC 毫米波概念 | 6 → 56 | 50 | 42 / 14 / 0 | `88ef1419832c1e1210d9dd8084ac4bec586235b5de2d27fdd13a000a0d8a288a` |
| 11-13 | BK1783.DC 汽车电子 | 200 → 332 | 132 | 33 / 298 / 0 | `cf1990f5cb29c73a88fae38c142b7725fcde227a67ece73a75ccc6f63d66d87c` |
| 11-26 | BK0683.DC 央国企改革 | 1370 → 1451 | 81 | 587 / 784 / 1 | `b2c23092fa1d809bb07d0eb939cad723fb52320453a22a8b944c4efc111a16ef` |
| 11-26 | BK0854.DC 华为概念 | 665 → 672 | 7 | 236 / 421 / 1 | `7232d8abaf7c5e7d3a8bc42d5e13e139468179cd4c21d17db70937492d2d69ac` |
| 11-26 | BK0800.DC 人工智能 | 758 → 760 | 2 | 217 / 528 / 0 | `d8795358a75ed06457e4a412f45f871f1dc65c55d5b2f299df2e0c4efceb2e66` |
| 11-26 | BK0917.DC 半导体概念 | 549 → 557 | 8 | 200 / 350 / 1 | `fd1206a3c2305958f8d417fab39f2dae4e1e0f67b7e221d3a670bc5acd958776` |
| 11-26 | BK0164.DC 山东板块 | 317 → 319 | 2 | 114 / 195 / 0 | `849deb79af5616e8265dac47134564f5a79ac6cf9ce1fb06d97419f0ea508ec4` |
| 11-26 | BK0590.DC 西部大开发 | 598 → 610 | 12 | 220 / 369 / 0 | `817105382219fc7b8fafd6571b74399f3ba22541b1c0bbff553a2a0067536bd9` |
| 11-26 | BK0707.DC 沪股通 | 1606 → 1652 | 46 | 583 / 1008 / 0 | `e0a6ba55b53e918dd5ef9ef3ae676578adaaaf3ad17a7186da0015e07f819089` |
| 11-26 | BK0588.DC 光伏概念 | 485 → 496 | 11 | 176 / 299 / 0 | `59f986b17f494c165c06e511cdc9ac9202a4b5a917cf99376fe68271de8d3d5e` |
| 11-26 | BK0804.DC 深股通 | 1743 → 1897 | 154 | 692 / 1152 / 0 | `f405ea882239a90331010be79214dddb3fa5a733df29649e9b533568e01dadb2` |
| 11-26 | BK0457.DC 电网设备 | 141 → 143 | 2 | 56 / 85 / 0 | `1263cd7aba7591359d2ec4e68bc6b54d96281e99436a72600c5725743de97247` |

### 15.2 离线入口及边界

拟在 `lake_console/orchestrator/src/orchestrator/defs/bootstrap/` 中加入 `dc_member_history_repair.py` 及同名 `_cli.py`。只允许按表中单日执行，代码清单由日期确定。默认只读预检，禁止接受任意目标路径、任意日期区间或手填股票。使用现有资源与正式根目录，测试注入隔离根和临时实例。各阶段打印日期、板块、完成数、耗时、请求与重试、文件行数和字节、差异数、停止原因和可续步骤，不输出凭据或整表。

| 阶段 | 输入与完成条件 | 允许的变化 |
|---|---|---|
| `inspect` | 查当日分区、两层原文件、登记、检查占用与相关写入任务。确认表中旧版和同日目录，列预算 | 只读，无源请求 |
| `prepare` | 指定操作编号和日期。按 15.3 取数、合并、核对、生成预览及内容摘要 | 仅在获准的暂存区写当日计划、源响应与候选。正式湖、DG 记录不动 |
| `publish` | 确认当日预览摘要，复核两层和待登记条件，按 15.4 发布并读回 | 仅改两个同名正式文件和暂存检查点，不写事件 |
| `preview-events` / `register` | 复核当日文件和待补事件，后者须确认最新事件预览摘要 | 预览不登记。正式登记仅追加缺少的本次物化和阻断检查 |
| `verify` | 只读重查两层、物化、检查、每日审计判定和统计差异，第二次预览待办为零 | 不回源、不改日报，不以再次发布代替验收 |

每次操作按[路径定义](../../orchestrator/src/orchestrator/defs/paths.py)定位 `/Volumes/datasource/data_lake/{raw,silver}/board/dc_member/trade_date=YYYY-MM-DD/part-000.parquet`。计划和检查点放在 `/Volumes/datasource/data_lake_staging/dc_member_history_repair/run_id=<操作编号>/trade_date=<日期>/`，两层按资产名分目录。隔离验证只用 `/private/tmp` 的任务目录。原始层只认源站记录，按板块成分的原交易日修订指定分区，不把重新请求日当成交易日。操作编号只供恢复和审计，不冒充正式运行编号。

### 15.3 取数与生成

1. **冻结旧版。** 使用[每日审计取证](../../orchestrator/src/orchestrator/defs/daily_data_audit/evidence.py)的 `load_partition_evidence` 按两项资产和当日分区一次取证，开启绑定歧义检查。用 `occupied_runless_checks` 检查待写位置。读取现有登记，禁止创建、删改分区。预览记录两层旧文件路径、物化与检查编号、文件 SHA-256、文件属性、两层原始行数、目录与业务输入版本、源合同、候选清单和规则版本。文件属性用 `stat_version` 的设备、文件编号、大小、修改及状态变更时间。相同操作只接受原计划。同一日如已有其他写入在途先等其结束再预检，不停全局传感器。
2. **按板块取数。** [本地接口文档](../../../docs/sources/tushare/股票数据/打板专题数据/0363_东方财富板块成分.md)允许板块、日期、股票、起止日期和分页参数。本次只用[公共成分合同](../../orchestrator/src/orchestrator/tushare_download/contracts/dc_board_review.py) `DC_MEMBER_REVIEW_CONTRACT` 和 `TushareDownloader`。每次以 `BY_OBJECT_POINT` 传一个板块和一个 ISO 日期，由组件生成 `ts_code`、八位 `trade_date`、四字段及 `limit=5000, offset=0`，分页由组件完成。禁止跨板块用全市场偏移。沿用[现有复查](../../orchestrator/src/orchestrator/defs/daily_data_audit/board_jobs.py)的限速、取消、会话完成检查及 `_checked_rows` 的字段、日期、代码、唯一键校验。现有 `_request_source` 只返回成员数。在 `daily_data_audit/board_jobs.py` 提取同一请求中的已校验记录供修复工具复用，原手工复查仍返回原摘要，不改变入口和检查规则。保留每板块完整响应、时间和请求统计。两次独立完成的结果均匹配表中摘要才接受。源站空响应或版本改变只影响本次预览，不改日更合法空值政策。MCP 两次观察确认了内容，未验证真实 HTTP 翻页。
3. **保留差异证据。** 原始层四列均为文本，关闭 Hive 分区推断，主键为交易日、板块代码、股票代码。旧目标板块与新响应按这三列双向比较，旧键丢失、同键名称变化或新增量不符均不发布。用新增键分别查前后开市日标准层成分，两边都须有同一关系。按当日 `silver_stock_daily.pct_chg` 正负分别统计上涨、下跌，零为平盘，未匹配的股票另列。与 DG 保存的同日 `silver_dc_index.up_num/down_num` 及领涨股核对，按表保留三组各一只未匹配日线的正常样本。11 月 26 日对所有入选板块展示已知跨日疑点，不将回源稳定直接解释为可补。计划保留新增键与原始层观测时间，供发布后反向扣除新增关系核对旧版。
4. **一次合并。** 用公共 DuckDB 连接将已确认响应按列装入，旧原始层按目标代码作反连接，再与源响应做 `UNION ALL`，按主键排序，以 `COPY` 写当日一个候选。不得循环改同一分区。由原始层候选复用[标准层](../../orchestrator/src/orchestrator/defs/assets/dc_board_silver.py)的 `_dc_member_normalized_sql`、`_dc_member_rejection_sql` 和冲突检查。日期转 DATE，两类代码去空格并大写，名称去首尾空格，按原合同排序、去重。旧 `_stage_silver_partition` 直接取正式原始层，不能在此提前调用。两层均需满足每日正式列顺序、类型、日期与主键要求。候选之外的原始记录及标准记录分别与各自旧版做全字段双向差集，再将规范化后的原始层与标准层整日比对。差集均须为空。
5. **复算影响。** 用[最强板块试算第 17、18 节](dagster-stock-limit-assets-design.md)的分类和同分顺序，在同一批当日目录、板块日线、股票收盘封板与连板天梯和概念分类 v2 上分别替换前后成分。行业取当日二级行业，概念排除风格、特殊及未分类板块。交易家数剔除全日停牌，封板只认已确认封板，分母不随板块改变。复算家数榜和超额榜前二十，保留排序输入与逐位变化。行业和概念分别取有封板的板块。以全市场交易家数 N、封板家数 F、板块交易家数 n、封板家数 f 计，家数榜按 f 降序，超额榜按 f × N − n × F 降序再按 f 降序。其后均按板块当日涨跌幅降序、缺值最后、板块代码升序。按方案第 15 节核对示例及未选板块的基础统计，不要求未选板块的名次不动。核对[板块两融的范围](../../../src/biz/queries/wealth/market/sector_margin/sector_margin_sql.py)和对应成分差集，不额外读取融资融券明细。

### 15.4 逐文件发布与中断恢复

[当日原始层写入](../../orchestrator/src/orchestrator/defs/assets/dc_board.py)在 `_promote_table` 内直接替换，且完整源证明覆盖整个当日任务。历史导入入口也会直接发布。二者都不适合作为本次两份候选生成入口。保持日更实现不动，复用现有的规范化查询及以下离线能力。

1. **先验证两份候选。** 目录按 `trade_date=YYYY-MM-DD/<资产名>/candidate.parquet` 组织，路径保留业务日期，满足批量检查从文件名提取日期的要求。复用[原始层](../../orchestrator/src/orchestrator/defs/asset_guards/dc_board_lake_readiness.py)和[标准层](../../orchestrator/src/orchestrator/defs/asset_guards/dc_board_silver_lake_readiness.py)各自的 `_scan_existing`，显式传入当日候选路径。两者都要补调用[关联检查](../../orchestrator/src/orchestrator/defs/asset_guards/dc_board_relations.py)的对应函数，以 `member_subset_index` 核对同日同层正式目录。单独检查列顺序、物理类型、正行数、单日、非空唯一键、合法代码和名称、行数及 15.3 的两层差集。没有候选的两项成功结果就不进入发布。
2. **冻结两个文件。** 复用[逐文件发布](../../orchestrator/src/orchestrator/defs/bootstrap/stock_daily_downstream.py)的 `seal_candidate`、`promote` 和原子检查点，不调用股票日线的批次选择器。每层的 `prior.json` 保存原物化编号 `previous`、候选文件 `sha256` 和与 `file.json.result.input` 相同的计划摘要。输入摘要含两层旧文件版本及源证据，另记标准层使用的原始层候选摘要。检查点 `sources` 只放发布期间不会被替换或移动的必要输入。旧目标放 `before`，不能将旧原始层或即将移动的候选路径放进标准层的 `sources`。两个文件都已验证并记录后才生成可确认的发布预览。
3. **按原始层、标准层顺序发布。** 复查同日运行、旧物化、检查位置和目录版本，按[同设备约束](../../orchestrator/src/orchestrator/defs/io/dc_board_candidate.py)验证两份候选。一次只运行一个本日修复进程，在正式暂存区按交易日共用同一个锁目录，复用 `stock_silver_publication._writer_lock`，不同操作编号也用同一把锁。该锁仅协调本工具，不宣称可阻止日更。每次替换前核对本层旧版和候选摘要。发布标准层前还要核实正式原始层就是已发布的配对版本。以 `os.replace` 原子替换单文件，同步目录并读回摘要。两层都完成后按正式路径重跑两项批量检查及关联核对。读回两层的四字段差集，从新原始层排除计划中新增键后重算原始层旧摘要，确保能逐项解释旧版和新版差异。
4. **完成以实际文件为准。** 未生成两份有效候选前中断，保留已完整确认的板块响应，仅重取未完成板块。未确认的半轮不能算两次一致。已冻结预览后不再回源。若写入 `promoting` 后中断，沿用原工具判定，目标仍为旧版且候选有效则继续。若目标设备、文件编号、大小、修改时间与候选相符且 SHA-256 相同，只补完成记录。只发布了原始层时继续标准层。两层都已发布时复核文件和待补事件。落入其他版本、剩余候选缺失或摘要冲突时停止，保留现状和证据，不自动回滚或覆盖未知文件。

### 15.5 事件登记与每日审计

[原板块事件工具](../../orchestrator/src/orchestrator/defs/bootstrap/dc_board_events.py)按分区存在性跳过已有物化，检查只面向近期范围，不能登记修订版。三个日期均已有正式运行记录，因此需新增各自的物化及检查，同一分区不可把原检查改绑到新文件。

- 原始层 `raw_tushare_dc_member` 对应 `raw_tushare_dc_member_core_check`，标准层 `silver_dc_member` 对应 `silver_dc_member_core_check`。按[原始层正式检查](../../orchestrator/src/orchestrator/defs/checks/dc_board_checks.py)和[标准层正式检查](../../orchestrator/src/orchestrator/defs/checks/dc_board_silver_checks.py)分别采用 `RECONCILIATION`、`VALUE_SANITY`。须由隔离等价测试证明离线结果与正式检查一致。任何层失败或上一层未读回，均不得登记成功。
- 复用[逐项事件登记](../../orchestrator/src/orchestrator/defs/bootstrap/stock_daily_downstream_events.py)的 `inspect_records` 和 `register_records`。按单日构造两份已发布文件的回执，使用 `monthly=True` 对应的精确范围取证及占用检查分支。该参数不扩展日期，传入的 `pairs` 只有一天。注意 `inspect_records` 的 `check_ids` 取检查执行表的主键，不能与 15.1 表中的检查事件存储编号直接比较。例如首日原始层检查执行编号为 1650217、检查事件编号为 7684985、绑定的物化编号为 7684976。按各自字段核验，回执中的执行编号用于续跑，检查实际目标与本次物化编号对应。提供本次资产的事件构造和读回核对函数，不用该模块固定为一行的市场宽度事件。两层同组，任一项被标为 `blocked` 时拒绝当天登记，不能把跳过当作成功。
- 用 `build_materialization_metadata`、`build_check_metadata` 记录正式路径、真实列和行数、日期、`file_sha256`、`audit_file_version`、`history_receipt`、原物化编号、计划摘要、修订原因、板块代码与新增量、源观察时间。标准层再记原始层文件摘要。明确来源为既有文件加指定板块修订，不复用日更整日取数证明，不填虚假的 Prod 或全日源指纹。明细留在操作记录内，不写入事件正文。
- 先追加缺少的物化，读回核对回执，再发送阻断检查，绑定实际新物化的存储编号、运行编号和时间。每次发送前写意图。中断后按当天最新物化、回执摘要和已绑定检查重新预览，已落地的本次事件不重发。发送结果不明且未读回、检查位置被其他记录占用、已有失败或绑定错版时停下核实，不盲重试或删除事件。只有本次尚缺的检查需要空位。
- 终验用独立读取核对两个物化编号均已更新、两个检查均通过且精确绑定，登记预览再次执行无待补项。使用当日分区、原检查名和当前观察时间按[每日审计](../../orchestrator/src/orchestrator/defs/daily_data_audit/summary.py)的 `_row` 只读复核两行。检查业务日、目标版本、引用的物化及 `completeness.status=complete`，不执行日报作业。原始层使用新文件 SHA-256，标准层须证明同次检查通过。未实际刷新历史报告时不得声称页面已更新。不触发通知、手工板块标准集确认、传感器、作业或重载。

### 15.6 性能预算和拒绝条件

按单日串行，任何阶段都不扫 136 日历史。以下为正式源文件的有界只读测量，单位为字节。每行有 9 份日期文件，分别为旧成分两层 A、同日目录两层 I、前后开市日成分标准层、当日股票未复权日线、股票收盘封板与连板天梯及板块日线。B 再计入沪深交易日历 92,061 和东方财富概念分类 54,787。表中行数为 9 份文件行数之和，B 按每个日期独立运行计，不能据此声称实际磁盘读取量。

| 日期 | 9 份输入行数 | A | I | B | 原板块行数 → 每轮源行数 | 两层分别写入 |
|---|---:|---:|---:|---:|---:|---:|
| 10-20 | 409,533 | 874,869 | 105,884 | 2,398,050 | 6 → 56 | 98,908 |
| 11-13 | 430,760 | 908,239 | 107,670 | 2,472,872 | 200 → 332 | 104,143 |
| 11-26 | 436,078 | 911,269 | 109,159 | 2,488,067 | 8,232 → 8,557 | 104,778 |

- **取数。** 1、1、10 个板块各两轮，无额外枚举。最大样本 1,897 行，按单页短页结束是 2、2、20 次，共 24 页、17,890 行次。按[公共配置](../../orchestrator/src/orchestrator/tushare_download/configuration.py)每页最多重试 3 次，仍为单页时最多 96 次尝试。按[板块现有预算](../../orchestrator/src/orchestrator/defs/run_contracts/dc_board.py)同日两轮共享 1,200 次及 600 秒，分页、重试一并计入，下一次含等待及 45 秒请求时限放不下就停。成功单页无重试时，仅请求间隔为 (24 − 3) × 0.13 = 2.73 秒，网络耗时另计。未完成的一组最多重新做两轮，最坏未保留完整组时重做当日 2 或 20 次基础请求，续跑前列出已耗及剩余预算，不隐式刷新额度。
- **本地计算。** 复用 `connect_configured_duckdb(temp_policy="existing_no_spill")`，当前配置 4 线程、16 GB，禁用溢写。单日最多 104,778 条候选成分，按板块和股票代码关联，禁止两份成分直接只按股票做多对多连接。股票与板块行情先限定同日主键，汇总后排序。交易日历只查相邻日期，概念分类复用第 17 节按排名候选代码查询、按需补查的办法，冻结实际用到的分类版本。若需读取完整分类快照，按全范围读取规则另行确认。每次处理一个板块的下载响应，整日合并、检查、比对和 Parquet 写入用列式 SQL。
- **文件与空间。** 记 C 为当日两份实际候选大小，P 为本次源记录和计划、回执、临时检查点所用空间。预检文件范围 A + I，生成 B + 源响应并写 C，候选验证涉及 C + A + I。发布重新核对 A、C 和必要输入版本。发布读回以及每轮事件预览、登记前、独立终验均核对 C + I，终验复算排名时范围扩大到 B − A + C。各阶段另计计划和回执的读写，校验、差集和散列会重复访问同一文件。单层中断后把已发布目标和未移走候选合起来核对 C，另核未改旧层和 I。候选不完整重做当日生成和验证，登记中断只复核文件与事件。正式替换与候选在同一设备，峰值新增文件空间按 C + P 实测，不能按旧文件大小推定压缩后上限。隔离预演记录各日 C、P、可用空间、峰值内存和各阶段耗时，正式发布前按实际候选和检查点核实空间，不保留一套原文件副本。
- **DG 取证。** 每次检查当日两项资产的最新物化和检查用两次集合查询，加一次待写位置查询，返回最多两条物化、两条检查和两个占用键。登记重读预览、发送后一次批量取新物化、最终重读绑定，按现有实现最多 3 + 1 + 3 次此类查询，另计开始前当日分区及运行冲突查询。每次恢复先重做预览，最多再做该日登记核验，已确认事件不再写。三个日期共 6 条新物化、6 条新检查，无新分区。
- **停止条件。** 超出表中代码和日期、旧版或源响应不符、缺少成对候选、检查冲突、资源不足或不能确定一次登记结果均停止当前日。隔离验证须提供成功、中断续跑及独立终验实际耗时和空间，再决定正式执行，不能把第 14 节本地筛选耗时当作修复耗时。没有获准的执行范围不得扩大。

### 15.7 开发与验收次序

1. **设计获批后才开发。** 在 `lake_console/orchestrator/tests/` 增加对应修复用例。沿用 `test_dc_board_raw_io.py`、`test_dc_board_silver.py`、`test_dc_board_checks.py`、`test_dc_board_events.py` 和 `test_stock_daily_downstream_monthly.py` 的真实合同与隔离实例验证方式。普通日更、目录及历史导入回归保持原入口和结果。仅隔离环境运行，不加载正式配置。
2. **来源与业务反例。** 用独立记录的第 15.1 节样本判定。首日新增 50 条及唯一封板股必须准确，汽车电子封板数不变，11 月 26 日三处未匹配日线仍可通过。覆盖空、重复、错误日期、换股不换数量、仅改名称、分页未完成、第二次返回变化、领涨股在成分外和前后日缺证。验证两次均为 193 只的昨日涨停_含一字不能入选，机器人概念和电池技术不被连带替换。验证板块数减少本身不影响正常日更。
3. **文件与事件反例。** 比较候选扫描和正式两项检查对错误日期、错误类型、重复键、目录外板块及正常文件的结论。故意改未选板块、交换两层版本、占用检查位置，均须在首个正式替换前拒绝。分别模拟替换前、替换后未记完成、两层之间、事件发送前后和检查未齐中断。检查重启无重复下载已完成组、无越界写入、旧版和失败检查不被当成新成功、第二次完整重放零新增。用保留旧事件的隔离实例核验真实绑定与日报两行。
4. **真实验收另行批准。** 先在隔离区用公共组件验证首日及其余候选，区别于已完成的 MCP 抽查。正式执行按 10 月 20 日文件、首日事件、其余两日逐日文件和事件的顺序逐步验收。最终逐日核对三份成分差异、未选板块、统计影响、所有文件和事件摘要，并回填耗时、请求量、续跑开销与未解决项。保留冻结计划及逐文件、逐事件凭据供审计，清理无用隔离产物，不清理正式记录。

### 15.8 设计后的独立审计（2026-12-14）

- 直接从本节表格提取日期、代码、数量与摘要，换用专项审计中另一轮源响应，经独立 SQL 排序和散列，再关联现存标准层、相邻交易日、当日目录、股票日线与封板记录。12 组摘要全部相符，原有 8,438 条关系保留，候选 8,945 条。新增 507 条全部得到前后两日支持，12 组涨跌家数分别吻合、领涨股均在候选中。只有毫米波概念的封板家数由 0 到 1，其余 11 组封板家数未变。此次没有重新请求源站。
- 从发布和验收两端复核了现有代码。已明确候选路径需保留交易日目录、标准层不能绑定已移走的原始层候选路径、旧版已有物化不能沿用首次导入的跳过条件、检查执行编号和事件编号不能混用。正式登记预检仍要读当时的最新状态。
- 结论限于候选证据和方案可行性。源站跨日混合的原因与修订时间仍未知，尤其需单独确认 11 月 26 日。未实施开发、隔离故障测试、两榜完整重算、正式写入和新事件登记。上述运行结果必须按 15.7 另行验收。

<a id="dc-member-history-isolated"></a>

### 15.9 开发和隔离验证（2026-12-14）

**验证目标。** 用第 15.1 节的 12 组独立证据，逐层确认只能增加已审核的关系，计算第 15.3 节的排名，验证发布、登记和中断后恢复。以下结果均来自隔离验证，不能作为正式发布记录。

**实现与运行范围。** [离线入口](../../orchestrator/src/orchestrator/defs/bootstrap/dc_member_history_repair_cli.py)只接受表列单日，缺省执行 `inspect`。使用 `--day` 指定交易日，`--storage` 用于比对现有本地存储地址，参数中不传密码。除预检外各步使用相同 `--operation`。确认文件用 `prepare` 输出的摘要，确认事件用最新 `preview-events` 的摘要，两者分别作为对应步骤的 `--confirm`。两个操作编号同一日共用一个写锁。没有新增正式资产、调度、分区、运行或日报任务。

- [历史修复实现](../../orchestrator/src/orchestrator/defs/bootstrap/dc_member_history_repair.py)固定候选清单，按日保存 `inputs.json`、`budget.json`、按板块代码命名的响应和 `preview.json`，两层各自记录候选、旧物化、文件与事件回执。已完成板块保留同一份完整记录和两次核验时间，摘要随计划保存。仍需取数时沿用原截止时间和已用请求次数。每次发送前计入即将发出的请求，正常退出时按公共组件实际统计更新。进程突然退出，未确认是否已发送的最后一次仍计入额度。复用[板块复查的取数函数](../../orchestrator/src/orchestrator/defs/daily_data_audit/board_jobs.py)，手工复查继续只返回原有摘要。
- 输入取自三日各自的 9 份文件，仅截取相邻开市日范围的 SSE 日历。概念分类按原名单和候选分别计算排名后分组查前 20 名所需代码，三日分别查询 67、75、64 个不同代码。实际隔离运行只读这些临时输入。没有读取整份分类明细。仅替换公共下载器的网络传输，用第 15.1 节留存响应回放，内容相同的两轮共用同一份明细。未使用真实凭据，未验证当前源站响应、实际网络耗时和真实分页。回放时间不能填进正式事件。
- 临时 DG 实例按原始行数及原始层摘要另建两层已有物化和绑定检查，只替换测试使用的旧物化编号。按日执行预检、生成、文件发布、事件预览、登记及只读终验。没有把正式 DG 当作测试实例。隔离结果不能证明正式 PostgreSQL 上的待写位置仍为空，正式执行时必须重新预检。

**独立核对。** 从修订前的标准层和留存的完整板块响应分别组装两份成分，以单独的 SQL 聚合、按第 15.3 节规则在内存排序，和工具从候选撤去新增键复原的两版结果逐位核对。每个日期、每份榜单都返回 20 项，3 日 × 2 类板块 × 2 种排名 × 2 个版本 × 20 个位置共 480 个位置的代码、交易家数、封板家数、整数分数和涨跌幅一致。11 月 26 日市场交易 5,578 家，封板 68 家，概念超额榜有以下变动。

| 板块 | 交易家数 | 封板家数 | 整数分数变化 | 名次 |
|---|---:|---:|---:|---:|
| 央国企改革 | 1,370 → 1,450 | 23 | 35,134 → 29,694 | 1 → 3 |
| 华为概念 | 664 → 671 | 14 | 32,940 → 32,464 | 2 → 1 |
| 海洋经济 | 115 → 115 | 7 | 31,226 → 31,226 | 3 → 2 |

其余前 20 名位置的板块代码未变。央国企改革分数下降 80 × 68 = 5,440，新增中唯一未匹配当日股票日线的 *ST岭南在股票收盘封板与连板天梯中为全日停牌。11 月 13 日有 1 只封板状态未知，按第 15.3 节计入交易家数、不计入封板家数。对三日两层原文件与隔离替换结果独立做双向全字段差集，均无删除，每层依次新增 50、132、325 条。12 个板块逐股、逐名称等于留存响应，其他板块无变化。只有 10 月 20 日毫米波概念新增的移远通信为封板。三日各自只在临时实例追加两项物化、两项阻断检查，按新物化验证每日审计两行，重新预览和再次登记均零新增。

**隔离开销。** 各日独立进程单次实测，秒为阶段经过时间，字节为文件逻辑大小或系统返回值。C 为两层候选总大小。P 为暂存区内三个阶段结束时取到的最大 JSON 总大小，不含写入期间的临时文件、实例、输入副本或文件系统分配开销。可用空间取终验和重放后所在临时卷返回值。峰值常驻内存为本机进程 `ru_maxrss`，包含隔离实例和测试依赖。下表均不能作为正式环境上限。

| 日期 | 预检 / 生成 / 发布（秒） | 事件预览 / 登记 / 终验（秒） | 再次预览 / 重放（秒） | C / P（字节） | 可用空间 / 峰值常驻内存（字节） |
|---|---|---|---|---|---|
| 10-20 | 0.127 / 0.623 / 0.358 | 0.153 / 0.435 / 0.272 | 0.156 / 0.136 | 871,279 / 25,460 | 218,564,747,264 / 584,826,880 |
| 11-13 | 0.143 / 0.672 / 0.259 | 0.131 / 0.204 / 0.154 | 0.147 / 0.129 | 904,413 / 58,712 | 218,554,621,952 / 645,251,072 |
| 11-26 | 0.154 / 4.705 / 0.269 | 0.123 / 0.259 / 0.143 | 0.125 / 0.118 | 908,983 / 995,139 | 218,546,814,976 / 653,508,608 |

另起三次隔离进程，分别在原始层替换后、完成标记前中断，并在第三条事件已写但发送结果未记下时再次中断。各日依次回放 2、2、20 个请求，无重试，文件与登记续跑都不再取数。下表为各步骤实测时间，均以秒计。

| 日期 | 发布中断 / 续跑 | 登记中断 / 重查 / 续跑 | 终验 | 再次预览 / 重放 |
|---|---|---|---|---|
| 10-20 | 0.150 / 0.270 | 0.190 / 0.122 / 0.129 | 0.139 | 0.118 / 0.114 |
| 11-13 | 0.156 / 0.268 | 0.246 / 0.142 / 0.139 | 0.160 | 0.124 / 0.116 |
| 11-26 | 0.204 / 0.301 | 0.214 / 0.144 / 0.141 | 0.161 | 0.126 / 0.129 |

**回归结果。** [修复专项测试](../../orchestrator/tests/test_dc_member_history_repair.py)及板块日更、原有手工复查、历史导入、检查、登记和复用的逐文件工具共 14 个测试文件，164 项通过。原始层和标准层分别用正常、错误类型、错日、重复、目录外板块和空名称数据与正式检查函数对照。单独验证了旧位置被占用、最新检查错绑、未选板块在两层同时被改、换股不换数量、半轮取数、翻页失败、重试、预算续用、事件发送结果不明、原始层已完成而标准层未完成等路径。本次修改文件 Ruff 检查和全项目致命错误检查通过。本次回放没有访问源站或改动正式湖、事件、历史报告和调度。

<a id="dc-member-history-source"></a>

### 15.10 公共下载组件真实取数验证（2026-12-14）

**目标和范围。** 核实第 15.1 节的 12 份完整板块响应能否由已提交的修复工具（`22c0fc182`）重现，以及实际取数后成分、统计与排名是否仍符合预期。按交易日先后每次只做一日，通过独立核对后再进入下一日。使用隔离实例中的原物化和检查、仅含本次范围的临时输入，执行 `inspect` 和 `prepare`。沿用第 15.9 节的本地输入范围和分类选取规则。本轮没有调用发布或登记步骤。

**请求和结果。** [公共成分合同](../../orchestrator/src/orchestrator/tushare_download/contracts/dc_board_review.py)按[接口 363](../../../docs/sources/tushare/股票数据/打板专题数据/0363_东方财富板块成分.md)生成单个板块和交易日请求。首日参数为 `ts_code=BK1124.DC`、`trade_date=20261020`、`limit=5000`、`offset=0`，字段为 `trade_date,ts_code,con_code,name`。使用现有凭据和原限速，真实传输未替换。此前两轮 MCP 样本仅作独立对照。表中为上海时间的首末响应核验完成时刻，精确到秒。耗时为本次 `prepare` 调用的经过时间，含网络、限速、合并、校验及生成两层候选，未计进程启动、预检和事后独立验收。

| 交易日 | 观测时段 | 板块数 | 请求 / 重试 | 每轮成分行数 | 每层候选总行数 | 耗时（秒） | 两层候选 / 暂存 JSON（字节） |
|---|---|---:|---:|---:|---:|---:|---:|
| 10-20 | 07:54:28 至 07:54:29 | 1 | 2 / 0 | 56 | 98,908 | 0.948 | 871,279 / 24,678 |
| 11-13 | 07:55:15 至 07:55:16 | 1 | 2 / 0 | 332 | 104,143 | 0.975 | 904,413 / 57,932 |
| 11-26 | 07:55:31 至 07:55:38 | 10 | 20 / 0 | 8,557 | 104,778 | 8.007 | 908,983 / 994,359 |

每轮 8,945 行，两轮共 17,890 行次。每板块最多 1,897 行，都在首个短页结束，未实测多页请求。三次生成合计 9.930 秒。每次生成后所在临时卷可用空间依次为 218,758,447,104、218,718,298,112、216,561,037,312 字节，三个进程的峰值常驻内存依次为 443,170,816、483,033,088、461,062,144 字节。仅反映本次隔离运行。

**独立验收。** 两轮源响应分别通过已冻结的四字段摘要。再从暂存响应逐股比对两轮 MCP 样本，独立核对原始层与标准层每个候选的文件摘要、行数、完整板块及双向全字段差集。每层仅增加 507 条关系，全部在相邻两个开市日存在，12 个板块的领涨股和涨跌家数均与当日目录一致。只有 10 月 20 日新增了封板的移远通信。按独立排序结果复核第 15.9 节的 480 个位置，仍只有 11 月 26 日概念超额榜前三名顺序变化。

独立复核脚本初次误读了旧审计结果中的统计列，将无日线的预期数读为零。改为直接从第 15.1 节表格读取该列后重新核验三日，3 条关系均与既定预期一致。11 月 26 日的央国企改革和华为概念均含 *ST岭南（002717.SZ），当日停复牌记录与股票收盘封板与连板天梯均确认全日停牌。半导体概念原名单已有猎奇智能（301661.SZ），股票生命周期记录的上市日为 12 月 8 日。这三条中仅央国企改革下的 *ST岭南是本次新增。没有改变修复规则或调整候选。

**正式边界。** 隔离验收后只读复核了 6 份正式成分文件，均与本轮开始时的输入摘要一致。未查询或变更正式实例的当次登记状态，不将临时实例的编号用于正式发布。11 月 26 日的历史修订时间和跨日原因仍未核实。正式执行仍按第 15.2 至 15.7 节另行确认。

<a id="dc-member-first-day-files"></a>

### 15.11 首日正式文件发布与独立读回（2026-12-14）

**范围。** 管理员批准首日正式文件替换。工作目录为 `lake_console/orchestrator`，工具版本 `22c0fc182`，正式实例 `/Users/congming/.goldenshare/dagster_home`。使用 `dc_member_history_repair_cli` 的 `inspect`、`prepare`、`publish` 和只读 `preview-events`。操作编号 `dc-member-20261214-01`，单日 `2026-10-20`。暂存记录位于 `/Volumes/datasource/data_lake_staging/dc_member_history_repair/run_id=dc-member-20261214-01/trade_date=2026-10-20/`。同日分区、旧物化与阻断检查、待登记位置均符合第 15.1 节，未发现同日写入冲突。

**执行。** 本次重新通过公共下载组件取数，上海时间 10:04:30 两次均为 56 只，零重试，四字段与第 15.1 节一致。仅取毫米波概念。预检的两份旧文件共 874,869 字节，候选共 871,279 字节，发布前暂存 JSON 合计 23,578 字节，同一设备可用 2,632,637,935,616 字节。按预览摘要 `0e8405363a6ca36dad21278c45d835dcc8f976a73c0eb98073a1cdd38d07e40e` 先原始层、后标准层替换。10:05:33 两层文件检查点均已写入完成，状态为 `promoted`。保留源响应、计划和回执。

| 10 月 20 日成分文件 | 原 SHA-256 | 新 SHA-256 | 新文件字节 |
|---|---|---|---:|
| 原始层 | `18014738c966611f8e2344c81d7264a57ae70e1c1ed1852ad7b00832cef02b34` | `a7fcd3394ee212b754f5efef75a6627b65f4165bdec42f2552bd87c475bf8dee` | 435,652 |
| 标准层 | `88bbe0ef23dd80013759a87b2621bb5ec05bc2e4d7c4f3f54f671e99b6635ef5` | `7dfc3e6b919d8680749fb2442bceb560177d039cfdf6283a2a7bd963e5cc6111` | 435,627 |

**独立核验。** 发布前逐层做全字段双向差集，旧记录无缺失，新增恰为计划中的 50 个键。发布后重新打开两份正式文件，每层 98,908 行、98,908 个唯一键，逐层核对文件摘要、检查点版本并排除新增键，各自复原 98,858 行及旧四字段摘要 `395a282143bcf7ca1cf0fee48720c61869a8051880650637e0110d3d4c4f295e`。板块 56 只与独立样本逐股、逐名称一致，另有 98,852 行未选板块成分。逐键核对 10 月 19 日及 21 日均覆盖新增的 50 条。10 月 20 日上涨 42 家，下跌 14 家，领涨股移远通信（603236.SH）是唯一封板股，四榜前 20 名顺序不变。

工具阶段耗时依次为预检 0.669 秒、生成 1.481 秒、发布 0.803 秒、事件预览 0.452 秒，均不含进程启动。另行独立核验发布前 0.536 秒、发布后 0.447 秒。没有中断或重试。发布后的预览显示旧物化编号仍为 7684976 和 7686517，各缺本次新版物化和对应的阻断检查。预览摘要 `39afa7c01769f30142b087a3b0dc54a33cd31dd97fb29d3c6f8018415f0b5ac6`，登记前须复核。此次只确认文件，不代表事件或日报已更新。

<a id="dc-member-first-day-events"></a>

### 15.12 10 月 20 日正式事件登记和独立验收（2026-12-14）

**目标。** 将毫米波概念修订后的两份正式文件与 DG 记录对应起来。按第 15.11 节的操作编号和交易日重新预览，摘要与上次一致。经管理员批准于上海时间 10:34:58 追加两条物化和两项阻断检查，登记时保留原物化和检查。未新增分区、回源或再次替换正式文件。

| 东方财富板块成分 | 旧物化 / 旧检查事件 | 新物化 / 新检查事件 | 新检查执行编号 |
|---|---|---|---:|
| 原始层 | 7684976 / 7684985 | 8978193 / 8978195 | 2119415 |
| 标准层 | 7686517 / 7686526 | 8978194 / 8978196 | 2119416 |

**独立验收。** 使用正式 PostgreSQL 只读事务直接核对当日分区、事件表和检查执行表。分区仍为一个，两项资产各有一条旧物化与一条新物化，各自对应的检查均通过且为阻断检查。逐条比对资产、日期、物化编号、运行编号、时间与检查目标。新事件的文件路径、SHA-256、文件版本、旧物化编号和修订回执均与正式文件及检查点相符。两个文件各 98,908 行、98,908 个唯一键，排除新增 50 条后分别重现 98,858 行及第 15.11 节的旧内容摘要。重新核对 56 只成分股、前后日、涨跌和封板统计及四榜名次均与预览一致。

`verify` 用新的物化和检查只读复核每日审计两项，业务日均为 2026-10-20，各自目标版本与新文件一致，齐备状态均为 `complete`。再次执行 `preview-events`，两层待补项均为空。未重跑或改写历史日报。工具内登记前预览、登记、终验和再次预览依次耗时 1.208、0.956、0.473、0.476 秒，无中断。

<a id="dc-member-nov13-files"></a>

### 15.13 11 月 13 日汽车电子正式文件发布与独立读回（2026-12-14）

**目标和范围。** 在第 15.12 节首日验收通过后，只修复 2026-11-13 的汽车电子（`BK1783.DC`）。沿用首日工具和正式实例，操作编号 `dc-member-20261214-02`。暂存记录为 `/Volumes/datasource/data_lake_staging/dc_member_history_repair/run_id=dc-member-20261214-02/trade_date=2026-11-13/`。预检核实原物化仍为 8090555 和 8090611，检查通过，无位置占用和同日写入冲突。

**执行。** 上海时间 10:37:30 通过公共组件重取两次，均为 332 行，零重试，四字段与第 15.1 节一致。旧文件共 908,239 字节。两层候选共 904,413 字节，发布前暂存 JSON 合计 56,828 字节，同一设备可用 2,632,636,612,608 字节。按预览摘要 `aa8ccb87491196f3fdd105de83914c04deae3581d02a17bd4b90abff603f411a` 依次替换原始层和标准层，10:38:08 两份文件的检查点均已完成。

| 11 月 13 日成分文件 | 原 SHA-256 | 新 SHA-256 | 新文件字节 |
|---|---|---|---:|
| 原始层 | `3bd0cb65db90bf02ef1fb955d970ec69afb4a1211f98c77a1f5ef70baf469a40` | `7d38a77dd4195ffca36afde0e29afa093adf9e2d9f07d19ac3d0062255632986` | 452,219 |
| 标准层 | `b6a572908167ec6d1a489beb0d205619ef684107a8376bd099e67555f6926b9e` | `afab7a8c7faf9846ede532ae3285938ad5c47a6b0ba63d71b503e11055b936b6` | 452,194 |

**独立验收。** 发布前比较两层全字段双向差集，分别只增加计划内 132 条，无删除或改名。发布后重新打开两层正式文件，各有 104,143 行、104,143 个唯一键。逐层排除本次新增键后，均复原 104,011 行及旧四字段摘要 `8416f24e1834ae558d3ef671cf3d42a6f8237360c924e3e5ef31c4cda5904b20`。其他板块 103,811 行保持不变。

汽车电子的 332 只成分逐股、逐名称与独立样本一致。新增的 132 条关系均在 11 月 12 日和 16 日存在。当日股票日线覆盖 332 只，上涨 33 家、下跌 298 家、平盘 1 家。目录领涨股东方中科在名单内。按同日股票收盘封板与连板天梯，东方中科、飞乐音响、日盈电子 3 只封板，另有 1 只炸板、328 只未封板。新增成分无封板，四榜前 20 名顺序不变。

预检、生成、发布和事件预览在工具内依次耗时 0.669、1.639、1.488、0.639 秒，另行独立核验发布前 0.575 秒、发布后 0.473 秒。无中断。事件预览摘要为 `db81e2842191054044f4b374c4458dacfac85f60bedfd5818c56ec7a85262500`，当时两层各待追加一项物化和一项阻断检查。

<a id="dc-member-nov13-events"></a>

### 15.14 11 月 13 日汽车电子事件登记和独立验收（2026-12-14）

**目标和执行。** 将 11 月 13 日修订后的东方财富板块成分与 DG 的物化和检查对应起来。按操作编号 `dc-member-20261214-02` 重新预览，确认摘要与第 15.13 节一致。经管理员批准，上海时间 10:41:22 追加两条物化和两项阻断检查。保留原事件，未新增分区、回源或改写正式成分文件。

| 东方财富板块成分 | 旧物化 / 旧检查事件 | 新物化 / 新检查事件 | 新检查执行编号 |
|---|---|---|---:|
| 原始层 | 8090555 / 8090564 | 8978197 / 8978199 | 2119417 |
| 标准层 | 8090611 / 8090620 | 8978198 / 8978200 | 2119418 |

**独立验收。** 通过 PostgreSQL 只读事务核实当日分区仍为一个，四条物化各有一项通过的阻断检查。逐条核对资产、分区、物化编号、运行编号和目标时间。两项新检查各覆盖 104,143 行，失败行数均为零。新物化和检查所记路径、文件摘要、文件版本、前次物化编号、修订回执和新增数量与文件及检查点一致，标准层记录的原始层摘要也与实物一致。

重新打开两份正式文件，各有 104,143 个唯一键。分别扣除汽车电子新增的 132 条关系后，均还原出 104,011 行和原四字段摘要。复核 332 只成分、相邻交易日、涨跌家数、收盘封板及四榜前 20 名，结果与第 15.13 节一致。

`verify` 只读复核 2026-11-13 每日审计，两层均为 `complete`。再次执行 `preview-events`，两层待补项均为空。没有重跑或改写历史日报。工具内登记前预览、登记、终验和再次预览依次耗时 0.855、0.608、1.161、0.442 秒，登记后独立文件及绑定核验耗时 0.563 秒，未中断。

<a id="dc-member-nov26-preflight"></a>

### 15.15 11 月 26 日十个板块修复前只读复核（2026-12-14）

**目标。** 判断第 15.1 节列出的十个完整板块能否进入正式取数和预览。第 15.14 节已通过。此次只运行 `inspect` 和独立只读核对，复用第 14 节专项审计留存的两轮样本。没有重新请求源站、生成正式候选、替换成分文件或登记事件。

**正式状态。** 两层旧文件各 104,453 行，原始层和标准层最新物化仍为 8425223、8425351，对应阻断检查通过。预检时未发现当日写入冲突或待用检查位置被占用。原始层 457,638 字节，SHA-256 为 `acf0fac8a04f13be0c29efe3751a386efc3ba1bbe559742e33ab0d3041794cd9`。标准层 453,631 字节，SHA-256 为 `a9cd190104cd0ffe7fba4f317e864b20ab1df467315ac1def6e0c8b3b8afdecf`。预检工具内耗时 0.482 秒。正式取数和发布前仍按第 15.3、15.4 节重新核对。

**核对跨日差异。** 十个板块的两轮样本逐键、逐名称一致，均匹配第 15.1 节摘要，合计 8,557 条，包含 DG 同日原有 8,232 条。逐板块比较，样本等于 24 日与 26 日名单的并集。再单独求 25 日和 27 日共同存在、26 日缺少的关系，结果与样本新增的 325 条双向差集均为空。用 24、25、27 日各自记录的名称复核新增关系，三次均与样本相符。仅据此核验证据，正式原始层仍须使用公共组件重新取得的完整板块响应。

下表只统计新增关系，同一股票可属于多个板块。每个板块补后按当日股票未复权日线计算的上涨、下跌家数均与 DG 当日目录相符，十个板块的领涨股均已在各自原名单中。

| 板块 | 新增关系 | 上涨 | 下跌 | 平盘 | 全日停牌 |
|---|---:|---:|---:|---:|---:|
| 央国企改革 | 81 | 15 | 49 | 16 | 1 |
| 华为概念 | 7 | 0 | 7 | 0 | 0 |
| 人工智能 | 2 | 0 | 2 | 0 | 0 |
| 半导体概念 | 8 | 1 | 6 | 1 | 0 |
| 山东板块 | 2 | 0 | 2 | 0 | 0 |
| 西部大开发 | 12 | 0 | 12 | 0 | 0 |
| 沪股通 | 46 | 0 | 46 | 0 | 0 |
| 光伏概念 | 11 | 0 | 11 | 0 | 0 |
| 深股通 | 154 | 32 | 119 | 3 | 0 |
| 电网设备 | 2 | 0 | 1 | 1 | 0 |
| 合计 | 325 | 48 | 255 | 21 | 1 |

**适用范围。** 新增关系涉及 319 只股票，均处在上市有效期内。股票收盘封板与连板天梯对应 324 条未封板、1 条全日停牌。目录涨跌家数不能单独证明逐股归属，尤其是 21 条平盘及央国企改革下全日停牌的 *ST岭南。它们均有上述跨日和同日源响应支持。第 15.10 节其余两条无日线关系原本已存在。电网设备新增的科陆电子（002121.SZ，平盘）、长缆科技（002879.SZ，下跌）均有日线，当日原名单中两只股票均无东财二级行业。

**反例。** 昨日涨停_含一字（BK1050.DC）的留存响应也等于 24 日与 26 日的并集。原有 57 只恰好对应 25 日全部封板股，当日上涨 36 家、下跌 21 家，与目录一致。响应多出的 136 只中，仅 1 只同时出现在 25、27 日该板块，全部未在 25 日封板。若照单接收，统计结果会变成上涨 95 家、下跌 97 家、平盘 1 家。本日第 14 节 23 组差异中，十个板块之外的 13 组共 735 − 325 = 410 条不纳入本次修复。

**排名影响。** 沿用第 15.9 节四榜回放，另行复核市场交易 5,578 家、封板 68 家和概念超额榜前三名。华为概念修订后得分 32,464，海洋经济仍为 31,226，央国企改革由 35,134 降至 29,694。即使单独假设不计央国企改革新增的 16 条平盘，得分也只有 29,694 + 16 × 68 = 30,782，仍低于海洋经济。该假设仅用于判断前三名变化是否依赖平盘归属，正式口径仍按完整板块计算。

**结论。** 可以按原名单进入 `prepare` 预览。十个板块各取两轮，若均如第 15.10 节在首个短页结束且无重试，合计 20 次请求。任一完整响应与已核实内容不符，停止该日并列出差异。仍无法判断源站何时、为何形成跨日并集。正式文件发布、事件登记分别按预览确认。

<a id="dc-member-nov26-preview"></a>

### 15.16 11 月 26 日十个板块正式候选和独立验收（2026-12-14）

**范围。** 仅生成 2026-11-26 东方财富板块成分的原始层、标准层候选与排名预览。操作编号 `dc-member-20261214-03`，暂存目录为 `/Volumes/datasource/data_lake_staging/dc_member_history_repair/run_id=dc-member-20261214-03/trade_date=2026-11-26/`。生成前后各运行一次 `inspect`，两次结果与第 15.15 节一致。旧文件摘要、原物化、阻断检查及相关输入版本未变，未发现同日写入冲突。

**采集。** 上海时间 13:52:20 至 13:52:29，公共下载组件按第 15.1 节名单逐板块各采集两次。共 20 次请求，零重试，每轮 8,557 条，最大板块为深股通 1,897 条，均在首个短页结束。每次响应均通过原定四字段摘要验证。每个板块保留两次观察时间和一份核对一致的完整名单。独立读取十份记录重新计算摘要，全部与专项审计样本一致。

| 东方财富板块成分 | 旧版行数 | 候选行数 / 唯一键 | 候选字节 | 候选 SHA-256 |
|---|---:|---:|---:|---|
| 原始层 | 104,453 | 104,778 / 104,778 | 454,504 | `6712a61ac24b0e86b1c9e743048d7000e400fedba8ff3a88734519c955c4cf27` |
| 标准层 | 104,453 | 104,778 / 104,778 | 454,479 | `e69582e4dd198e7ac32ca5cb0af1598e8a84652b05ab76ebb115d6605af3ad89` |

**独立文件核验。** 在独立进程用 DuckDB 读回正式文件和候选。逐层核对列顺序、类型、交易日、唯一键、文件属性、摘要和检查点。两份候选均为 `validated`，位于正式目标所在卷。每层与旧版做双向全字段差集，仅新增预览内 325 条，未删除或改名。入选板块 8,232 条变为 8,557 条，逐股逐名称吻合本次源响应。其他板块的 96,221 条记录完全一致。统一日期表示后，两层候选全字段一致。

**独立业务核验。** 复核第 15.15 节十个板块的新增关系、前后交易日、涨跌家数和领涨股，结果不变。325 条关系涉及 319 只股票，其中 48 条上涨、255 条下跌、21 条平盘、1 条全日停牌。股票收盘封板与连板天梯确认 324 条未封板、1 条为全日停牌的 *ST岭南。电网设备补入科陆电子、长缆科技，两只股票由没有东财二级行业变为各有一个。十个板块的留存名单仍符合 24 日与 26 日并集的现象，来源时间和成因未查明。其余 13 组差异未纳入。

**排名影响。** 对正式标准层和候选分别按第 15.3 节独立汇总、排序，按需核对 64 个概念分类代码。市场交易 5,578 家、封板 68 家。十个板块的统计与预览一致，其他板块的基础统计不变。四榜 × 两版 × 前 20 名共 160 个位置逐项吻合，仅概念超额榜前三名换位。

| 板块 | 交易家数 | 封板家数 | 超额得分 | 名次 |
|---|---:|---:|---:|---:|
| 华为概念 | 664 → 671 | 14 | 32,940 → 32,464 | 2 → 1 |
| 海洋经济 | 115 → 115 | 7 | 31,226 → 31,226 | 3 → 2 |
| 央国企改革 | 1,370 → 1,450 | 23 | 35,134 → 29,694 | 1 → 3 |

对照板块两融查询采用的 377 个概念代码和东财二级行业范围，光伏概念、半导体概念、华为概念、人工智能、电网设备分别新增 11、8、7、2、2 条关系。只有查询选用该日成分才涉及这些差异。未读融资融券明细，未核算两融排名。

**预览和边界。** 独立重算预览摘要为 `91488c9e0216157cc56d74132e1f6c21f08e2ffee8b5a81f5b10ba8a1aa6884e`。实测两份候选合计 908,983 字节，暂存 JSON 合计 993,259 字节，验收时同卷可用 2,632,568,389,632 字节。工具内预检、生成、生成后复核分别耗时 0.738、10.865、0.493 秒，独立进程完整核验一轮耗时 0.708 秒。没有中断。未替换正式文件、登记事件、重跑历史日报或改变调度。发布前需再次核对预览摘要、输入和旧版，正式文件发布与 DG 事件登记分别确认。

<a id="dc-member-nov26-files"></a>

### 15.17 11 月 26 日正式文件发布与独立读回（2026-12-14）

**范围与执行。** 仅发布第 15.16 节操作 `dc-member-20261214-03` 的两份候选。发布前再次核对输入版本、原物化和检查、写入冲突、两层全字段差集及排名，重算预览摘要为 `91488c9e0216157cc56d74132e1f6c21f08e2ffee8b5a81f5b10ba8a1aa6884e`，与批准版本一致。未重新取数。按原始层、标准层顺序逐份在同一卷上原子替换。两份检查点文件均在上海时间 13:57:46 写入完成，状态均为 `promoted`。

| 东方财富板块成分 | 原文件 SHA-256 | 正式读回 SHA-256 | 新文件字节 |
|---|---|---|---:|
| 原始层 | `acf0fac8a04f13be0c29efe3751a386efc3ba1bbe559742e33ab0d3041794cd9` | `6712a61ac24b0e86b1c9e743048d7000e400fedba8ff3a88734519c955c4cf27` | 454,504 |
| 标准层 | `a9cd190104cd0ffe7fba4f317e864b20ab1df467315ac1def6e0c8b3b8afdecf` | `e69582e4dd198e7ac32ca5cb0af1598e8a84652b05ab76ebb115d6605af3ad89` | 454,479 |

**独立核验。** 另起进程从正式路径读取两份文件。文件属性与发布检查点相符，字节摘要均与候选一致。按列顺序、类型、业务日期及主键核对，每层 104,778 行、104,778 个唯一键，统一日期格式后四字段双向差集为空。十个板块 8,557 条关系逐股、逐名称与源响应一致。

按第 15.1 节四字段口径在发布前保留旧版和未选板块的内容摘要。发布后分别扣除预览中的 325 个新增键，两层均还原出 104,453 行和旧摘要 `2d7626fbb1adb31f27e08b541060e70bb6038bc09b2307915ed5c3b5fb7a7005`。未选板块 96,221 行，发布前后两层摘要均为 `dd472159c212df8a47a904dc4594827d93afa55e075bd99c8b5b11b475093a85`。

新增关系涉及 319 只股票，均在 11 月 24、25、27 日的同一板块存在。十个板块的涨跌家数、领涨股、停牌及封板核对结果与第 15.15、15.16 节一致。重新计算四份榜单修订前后各 20 名，160 个位置与预览逐项相符。仅概念超额榜前三名换位，依次为华为概念、海洋经济、央国企改革。

**事件预览。** 原物化仍为 8425223 和 8425351。两层各待登记一项新版物化和一项阻断检查，事件预览摘要为 `2d01975b94389fd02b68ae5ae66ffdee41a528b17f2529e2088b85948c207ed8`。文件发布阶段只读预览，未写 DG 事件、重跑历史日报或调整调度。后续登记和每日审计判定见第 15.18 节。

工具内预检、发布、事件预览分别耗时 0.577、0.644、0.495 秒。独立核验发布前一轮 0.708 秒、发布后读回一轮 0.935 秒，未中断。

<a id="dc-member-nov26-events"></a>

### 15.18 11 月 26 日事件登记与独立验收（2026-12-14）

**执行范围。** 使用操作编号 `dc-member-20261214-03` 复核正式文件和预览，确认摘要与第 15.17 节一致。经管理员批准，上海时间 14:04:16 在 2026-11-26 原分区追加两条物化和两项阻断检查。未重新取数、写湖、新增分区、重载或调整调度。

| 东方财富板块成分 | 旧物化 / 旧检查事件 | 新物化 / 新检查事件 | 新检查执行编号 |
|---|---|---|---:|
| 原始层 | 8425223 / 8425232 | 8980066 / 8980068 | 2119661 |
| 标准层 | 8425351 / 8425360 | 8980067 / 8980069 | 2119662 |

**独立验收。** 通过 PostgreSQL 只读事务核对当日动态分区、事件和检查执行记录。分区仍为一个。四条物化各自对应一项通过的阻断检查，逐条比对资产、交易日、检查名、运行编号、目标物化编号和时间。两项新检查各覆盖 104,778 行，失败均为零。新事件中的文件路径、SHA-256、文件版本、原物化编号、计划与回执摘要、十个板块的新增数量及两次观察时间均与正式文件和操作记录一致，标准层引用的原始层摘要也与实物相符。

登记后另起进程重新读回正式文件。两层各 104,778 个唯一键，四字段逐项一致。扣除新增 325 条关系后，两层均复原出 104,453 行和原内容摘要。未选板块 96,221 行的摘要未变。重新核对相邻交易日、股票交易状态、涨跌与封板家数，重算四份榜单的 160 个位置，均与第 15.16、15.17 节一致。

`verify` 只读复核每日审计，业务日均为 2026-11-26，引用的新物化和目标文件版本对应，两层均为 `complete`。再次运行 `preview-events`，两层待补项均为空。未重跑或改写历史日报。工具内登记前预览、登记、终验和再次预览依次耗时 0.473、0.965、0.589、0.431 秒。登记后独立文件及绑定核验耗时 0.919 秒，未中断。

<a id="dc-member-v2-review-lld"></a>

### 15.19 使用原概念分类 v2 复核三次历史修复（2026-12-19）

落实[方案第 15.11 节](./dagster-dc-board-data-onboarding-plan.md#dc-member-v2-review)。CodeGraph 追踪和代码复核确认，`dc_member_history_repair.py` 的 `_impact` 供预览、发布前成对复查及事件验收使用。原来从当前正式分类文件取排名涉及的代码，并要求版本等于 v2。分类 v2 沿用 v1 的全部 567 项分类，仅新增标签，故直接用 `load_classification_seed(V2)` 校验其登记的 `eastmoney_dc_concept_classification.cn_a.v1.csv` 表头、行数、类别和内容摘要。无需读取标签或当前正式分类文件。

仅改变这三天分类的读取位置。保留每批 20 项的排名顺序、停止条件、仅对查到的批次生成分类摘要的规则及 v2 版本号。v2 未收录的代码仍以空值参与摘要并排除在概念榜外。CLI、配置、候选、回执、发布和中断续跑规则不变。每次计算排名读取一次 20,452 字节的仓库 CSV，最多建立 567 项映射。中断后重新计算和最终复核各次开销相同。文件丢失或内容校验失败即停止，修复原依据后按原回执复核，不切换到其他分类版本。

在 `tests/test_dc_member_history_repair.py` 用临时实例和模拟源，验证无当前分类文件仍能预览、当前文件升级到 v3 后仍能按原摘要续跑和验收、v2 未收录项不入榜、原依据损坏或缺失时不能发布。只在隔离目录操作，不重放正式批次或登记正式事件。

**隔离验收。** 旧代码在临时目录中遇到 v3 报“概念分类版本变化”，没有当前文件时报文件缺失。修改后 41 项测试通过，覆盖升级后续跑、无当前文件、v2 未收录项、排名输入变化，以及原分类文件丢失或其中的板块名称被改动的情况。原依据无效时未替换原始层文件。

另用两份真实参考目录副本生成九列 v2，再升级至 v3。在三个操作日分别用模拟排名核对。首批 20 项含一个 v3 才有的代码和 19 个非概念代码。第一组随后排列 21 个概念。第二组在最后一个概念前插入一个非概念代码，其中修复前的前 40 项只有 19 个概念，查到第三批才能取满 20 个。模拟增加一只封板成分后，前两批可取满 20 个。对照 `ae28275c5` 使用 v2 文件的结果，新工具在升级前后计算的入选板块统计、两种前 20 名、版本和分类摘要均与原结果一致。未读取正式三日成分或改写回执。

<a id="dc-member-daily-review-lld"></a>

## 16. 东方财富板块成分日更复查低层设计（2026-12-14，设计已确认）

本节实现[方案第 16 节](dagster-dc-board-data-onboarding-plan.md#dc-member-daily-review-plan)的只读复查。下文均为拟改内容，生产现状和本次只读样本另行标明。工作目录为 `lake_console/orchestrator`，下文 `defs/` 指 `src/orchestrator/defs/`。

### 16.1 保留生产链，分开复查与汇总

| 位置 | 现状和拟改内容 |
|---|---|
| [东方财富板块采集](../../orchestrator/src/orchestrator/defs/assets/dc_board.py)、[标准化](../../orchestrator/src/orchestrator/defs/assets/dc_board_silver.py) | 保留原日更、Prod 差异复核、分区、文件、检查和依赖。这里不发新增请求 |
| [标准层检查](../../orchestrator/src/orchestrator/defs/checks/dc_board_silver_checks.py) | 仅给 `silver_dc_member_core_check` 增加已检查的文件版本，见 §16.2。不改通过条件，不新增检查 |
| [每日审计作业](../../orchestrator/src/orchestrator/defs/daily_data_audit/jobs.py) | 保留零点 `daily_data_audit_summary_schedule` 和原汇总作业。扩展 `daily_data_audit_summary_refresh_sensor`，用现有日历、日报和刷新队列派发复查或合并结果。汇总不等待源站 |
| 拟在 `defs/daily_data_audit/dc_member_review.py` 实现 | 新增只读作业 `silver_dc_member_review_job`，单个操作 `review_dc_member`。对标准层成分复查，输出 Dagster 运行摘要。随现有 `load_from_defs_folder` 加载，不建资产或新传感器 |
| [现有板块复查](../../orchestrator/src/orchestrator/defs/daily_data_audit/board_jobs.py) | 复用 `download_checked_rows` 和 `_RecheckBudget`，仅将现有请求上限做成可传入的参数，原调用默认仍为 1,200。概念分类人工复查及第 15 节修复均保持原行为 |
| [每日审计 LLD](dagster-daily-data-audit-low-level-design-v1.md#dc-member-review-audit-lld) | 在同一份报告分开展示。运营查看已保存的结论，页面打开、导出或重读历史结果均不触发回源 |

不调用历史修复入口。该入口需要明确的板块清单、修订依据、候选文件及发布授权，超出一次只读比对的需要。不新增数据库表、配置中心开关、游标字段、清单文件、缓存服务或第二套分页器。

### 16.2 取哪个交易日，如何核实交付

零点调度仍取上海当地前一自然日，休市日不生成生产日报。后续从 [registry.py](../../orchestrator/src/orchestrator/defs/daily_data_audit/registry.py) 的 `audit_refresh_dates(today, calendar)` 取 `previous` 为 D，按同一 SSE 交易日历取 D 之前最近的开市日 P。例，周五的成分周六首查，周日仍对应周五。周一业务日的 P 取上个开市日，不能直接减一天。日历断档不猜测。只处理已启用日期范围内有首版日报的 D，月末、ETF 或人工历史刷新不顺带发起历史复查。

复用 `targets_for_day` 中的生产检查清单。一次调用 [load_partition_evidence](../../orchestrator/src/orchestrator/defs/daily_data_audit/evidence.py) 读取下列六对资产与分区，按二元组保留两个日期的成分。不能改用只按资产名返回的 `load_evidence`。每对取截至观察时点最新物化及绑定该物化的每项必需检查的最新结论。检查须通过，不能退回更早一次成功物化。只接受原生目标物化对应的检查，沿用允许检查自身分区为空且目标精确绑定的规则。按现行注册清单读取，表中的数目用于算成本，禁止硬编码成通过条件。

| 日期与资产 | 检查数 | 用途和版本来源 |
|---|---:|---|
| D 东方财富板块成分原始层 `raw_tushare_dc_member` | 1 | 只核交付及标准层来源，不读原始文件 |
| D 东方财富板块成分标准层 `silver_dc_member` | 1 | 本日名单。日常由本节增加的检查字段 `audit_file_version` 提供，修复事件取物化中的同名字段 |
| D 东方财富板块列表 `silver_dc_index` | 1 | 目录及涨跌、领涨信息，取检查的 `audit_board_classification_file_version` |
| D 股票未复权日线行情 `silver_stock_daily` | 6 | 股票涨跌幅，取物化的 `audit_file_version` |
| P 东方财富板块成分标准层 `silver_dc_member` | 1 | 上次成分数量，版本同 D 日成分 |
| P 股票收盘封板与连板天梯 `gold_stock_limit_streak` | 1 | 对照封板股票，取物化的 `audit_file_version` |

**当前证据。** 12 月 11 日原始层物化 8660557 与标准层 8660713 通过 `dagster/input_event_pointer/raw_tushare_dc_member` 对应。11 日标准层物化 8660713 和 10 日标准层物化 8652040 对应的日常检查都没有文件版本。11 月 26 日修复后的标准层物化 8980067 则有 `audit_file_version`、`raw_sha256`。日常模式用上述输入指针核对最新原始层，修复模式用标准层记录的 `raw_sha256` 对原始层 `file_sha256`。两者按各自生产方式核对，不要求修复事件具备日常作业运行号。事件编号只用于查证绑定。

**补记方式。** [现有版本函数](../../orchestrator/src/orchestrator/defs/checks/daily_audit_coverage.py) `stat_version` 返回设备号、文件号、大小、修改与状态变更的纳秒时间。给 `_core_check` 的 `member_subset_index` 分支在原查询前后各取一次版本，检查成功且前后一致才随原结果记录，不多读 Parquet。缺版、版本矛盾、检查失败或两层尚未对应时复查栏显示等待及具体原因。已有生产结论按原合同展示。首日明确选在 P 和 D 已按此规则记录版本之后，既有历史不补写检查。切换日期在启用前填入现有日报代码的业务日期判断处，未确认时不派发。

### 16.3 派发、去重和日报刷新

1. 保留现有传感器名称、代码位置、默认停止状态、原游标和 600 秒最小评估间隔。分类沿用平台审计取值，`goldenshare/sensor_domain` 为 `platform_observability`，`goldenshare/sensor_target_layer` 为 `platform`，`goldenshare/sensor_role` 为 `asset_update`。改为声明原汇总和新复查两个目标，原 `_request` 各出口明确指向 `daily_data_audit_summary_job`，包括板块确认、分钟行情提前返回等路径。零点 schedule 仍只运行原汇总。保留原有请求和优先级，每次评估为本功能最多增加一个请求，不登记分区。
2. 复用传感器常规分支已有的日历和 `reports[D]`。无日报或未到切换日不加查询。若同版结果已纳入且运行已结束，先用下述变更查询。首次、等待中或发现变化时，才批量读取 §16.2 的证据。等待时仅在报告的等待原因改变后请求刷新。不能以日报总状态、概念标准集、首次导入时间、文件存在或行数代替六项交付判断。
3. 定义本轮版本 V 为规则版本、D、P 和五个具名文件版本按固定顺序编码后的 SHA-256，采用已有 `version_string` 的紧凑 JSON 编码。生产检查重评、日报刷新、运行时间和源站响应均不改变 V。用[通用构造函数](../../orchestrator/src/orchestrator/defs/run_contracts/run_keys.py) `build_asset_update_run_key`，复查的 `subject` 为新作业名，`unit_id` 为 D 与 V。这里按日和输入判重，不使用要求批次生产运行号的 `build_batch_id`。按 [Dagster 传感器文档](https://docs.dagster.io/guides/automate/sensors) 同一传感器对同一运行键只自动提交一次。运行配置显式传 `business_date`、`previous_trade_date`、`review_version`，标签复用业务日和复查版本。禁止解析运行键，事件存储编号不进运行键、运行配置、版本或完成判断。
4. 按复查作业名、D 和 V 取最新一次运行，限一条。无记录才发起复查。若此时要作废报告中的旧版结果，先刷新为等待，再由下轮派发。已排队或运行中不再派发。成功时按该运行号取一条 `STEP_OUTPUT` 中的 `dc_member_review`，核对 D、P、V。失败、取消、无可核实输出或报告中已有旧版本时不得展示旧版为当前结论。同版已纳入的运行无需每次重读输出。仅有运行成功不足以判定全部板块核对完毕。
5. 需要更新日报时复用 `_request`，以独立原因、D、目标复查版本与结果运行号或等待原因、被更新日报的 `generated_at` 判重。等待原因只取缺失项或未完成状态，不带本次观察时间。旧报告被其他汇总覆盖时可以重新合并，不能借此重新采集。新增可选 `SummaryConfig` 参数 `dc_member_review_refresh`，只用于读取并刷新已有日报。现有同日汇总请求可以带入最新结果。只生成了可能已被去重的旧请求，不能视作复查已纳入。下一次仍以成功日报为准。单独提交前按汇总作业名和请求键查一条已有运行，失败则提示人工处理。复查与汇总不能共用一个运行键。
6. 从 `generate_data_audit_summary.emit` 提取共用的复查栏合并步骤，按同一业务日重新匹配证据和结果，覆盖首版、全量重算、局部刷新以及板块分类、股票复权因子提前返回的路径。单独刷新读最新成功日报，直接使用该步骤，跳过 `emit` 现有的股票复权因子重算，只替换本栏和生成时间，保留原各行和其他独立复查栏。首版和普通刷新不等待下载。当前证据不可读时标为待核实，不清空已存历史。P 日单独换版也能由第 2 步发现，不能只依赖原来面向 D 日各行的查询。
7. 作业开始时重读 §16.2，核对 V。按 [paths.py](../../orchestrator/src/orchestrator/defs/paths.py) 定位 `/Volumes/datasource/data_lake` 下五个具体分区文件，在本地读取前和输出前核对实际文件版本。遇替换停止使用旧结果，不发布为当前版，等待新交付。报告合并时再次比对事件中的版本，不在每次轮询中打开数据文件。超出当前 D 的未完成项保留原报告，需单独批准处理，不扫描历史。

**已完成后只查变化。** 复用 `find_audit_changes`，给本栏单独传五个资产的目标和原始检查清单，用 `partitions_by_asset` 明确成分为 D、P 两个分区，天梯只取 P，另外三项各取 D。按复查栏每次取证的截止时间 `observed_at` 查有无更新的物化或绑定检查。不得用更晚的报告生成时间或其他栏目刷新时间代替。此处只需知道是否有变化，按资产聚合不会丢掉 P 的变化。无变化且最新同版运行未换时直接结束，有变化才重新核实六对证据。同版重评通过时只由汇总更新观察时间，不重新下载。查询失败不能当作无变化。

### 16.4 一次本地计算

使用现有 `DuckDBResource` 和 `read_parquet`，关闭 Hive 分区推断，显式给出每个受检查的分区文件和交易日。只投影下列字段。同一次连接把当日成分需要的四列读入临时关系，供汇总和取候选名单共用。其余四份各扫一次，先按板块聚合 P 日名单，再与 D 日统计连接。禁止用当日明细直接连接前日明细，禁止按板块重开文件或把全部成分转成 Python 字典。只为本轮可能发出请求的前 `min(K, 112)` 个板块一次取出名单，按计划顺序和股票代码排序。每块至少消耗一次请求，故后续板块只需统计数量和样例。回源前关闭数据文件读取，不在等待网络时持有数据库事务。

| 文件 | 投影及处理 |
|---|---|
| D 东方财富板块列表 | `trade_date, ts_code, name, idx_type, up_num, down_num, leading_code`。使用标准层清理占位行后的全部三类，计算以日期和板块代码为单位 |
| D 东方财富板块成分 | `trade_date, ts_code, con_code, name`。其中 `ts_code` 是板块，`con_code` 是股票，`name` 是股票名称。由目录左连接，成分数 M 用 `count(con_code)`，空板块应为零 |
| D 股票未复权日线行情 | `trade_date, ts_code, pct_chg`。用当日股票代码与成分股票左连接，只统计确有行情且涨跌幅分别大于、小于、等于零的 U、L、F。其余为未知，数量为 M − U − L − F。无行情时原成分仍计入 M |
| P 东方财富板块成分 | `trade_date, ts_code, con_code`。分板块计数 N。前日无这一板块的行时不推断发生缩减 |
| P 股票收盘封板与连板天梯 | `trade_date, ts_code, seal_status`。只取 `seal_status = '封板'`，不按收盘价等于涨停价或 `sealed_days > 0` 推定。全日停牌可以沿用前值，见[连板天梯计算](../../orchestrator/src/orchestrator/defs/io/stock_limit_streak.py) |

只有目录上涨、下跌两数都可用才计算合计 T。保留所有命中原因，每个板块只加入一次。

| 判断 | 动作 | 正常反例 |
|---|---|---|
| M = 0 | 核对空名单 | 两侧均空、无有效领涨股且目录涨跌家数均为零时不判漏股。两侧均空但目录数字缺失时保留待核实提示 |
| T > M | 核对数量不足 | T 为空不补零，T = M 不触发本项 |
| 标准层有效领涨股在该板块匹配数为零 | 核对领涨股 | 无领涨股不触发。源站也缺时只留矛盾，不推补 |
| 有 N 且 M < N 且 T > M − F | 核对缩减后的容量 | 仅减少或缺报价均不能替代第二个不等式。例如 N=6、M=5、T=5，确认平盘一只会选中，缺一只报价而无已知平盘不会选中 |
| U + L > T | 只作本地统计 | 不能由此确定哪只股票多余，若还命中前四项仍只查一次 |

当日目录有 `BK1050.DC` 时，对本地名单与 P 日封板集合做双向差集。若已回源，再用源名单与同一封板集合比较。区分“在板块中但未确认封板”和“已封板但不在板块中”。未知、证据冲突、股票资格变化和源站分类差异均可能影响对照，不用差集自动删补。目录没有该代码则明示无法对照，不假造空板块或额外请求。前三类加缩减条件的并集记为 C。C 为空即结束本地核对，否则计划为 C 与目录中该对照代码的并集。将对照放在首位，其余按板块代码升序，计划大小记为 K。

### 16.5 源站复查与结果

- K 为零时不加载凭据或下载器。其余只加载一次 `TushareDownloader.load()`。无法加载时整轮未完成，所有计划项均未开始。每个板块第一次实际请求发出才计为已尝试。逐板块调用 `download_checked_rows(downloader, DC_MEMBER_REVIEW_CONTRACT, D, code, budget)`，沿用[公共合同](../../orchestrator/src/orchestrator/tushare_download/contracts/dc_board_review.py) 的 `BY_OBJECT_POINT` 模式。只传单个 `ts_code` 和单日 `trade_date`，组件负责将日期转成 YYYYMMDD。不传概念类型、个股过滤或起止日，不重查整个目录或 Prod。
- 依据[接口资料](../../../docs/sources/tushare/股票数据/打板专题数据/0363_东方财富板块成分.md)和当前合同，明确选择 `trade_date, ts_code, con_code, name`。第一页 `offset=0`，每页 5,000，满页继续，短页或空页收尾。必须会话成功且分页完成。复用现有字段集合、日期、板块、证券代码格式和整次返回重复键检查。跨页重复、错日、错板、字段缺失或中途失败的整块不作差异计算，不能先去重或拿不完整页对账。
- 复用标准层的日期、代码和名称处理，按日期、板块、股票匹配。名称去首尾空白。公共合同要求名称非空值，标准层还要求去空白后有内容。空白名称按无效响应报告，不能作为改名。分别计源端独有、正式独有、同键名称变化，三者可同时发生。只报一个“有差异”板块，不能把同键改名算作一增一减。现有 `_dc_member_rows_fingerprint` 可作复查证据，不能用它代替双向差集。源端空、本地非空照实列出，禁止自动清空。对照板块源端多出股票时不能把新名单认作正确答案。
- 对无增减改名的板块，区分对照一致、两边同空且未发现矛盾、仍有数量或领涨股矛盾。有效空响应与请求失败分开。某块未核实只影响该块，有预算则继续其余板块。预算耗尽停止，尚未开始的单列。实际查完数、失败数、未开始数之和等于 K，额外对照计入 K，不计入 C。疑点统计与请求结果分开，不把一次成功请求当作一次成功核查。
- 输出为单次操作的 JSON 摘要。保存业务日期、前一开市日、规则与输入版本、运行号、观察时间、核实完成时间、原因计数、计划及处置计数、对照两方向数量、请求数、重试数与各阶段耗时。逐板块保存代码、名称、命中原因、两侧数量、差异数量及结论，明细仅覆盖已尝试的板块。未开始和只在本地提示的板块保存总数与样例。整份摘要的股票差异样例、未开始和本地提示的板块样例分别按稳定代码顺序最多取现有 `DC_BOARD_FAILURE_SAMPLE_LIMIT` 的 20 条，注明截断。无完整源名单、无凭据、无原始异常响应。日报只投影展示所需字段。

### 16.6 成本、中断与恢复

**调度读数。** 以下为新增开销，既有日历、首版报告、原传感器本身的查询另计。六个分区共 1 + 1 + 1 + 6 + 1 + 1 = 11 项检查。`load_partition_evidence` 每批最多两条 SQL，各分区和每项检查分别取最新一条，最多解析 6 条物化、11 条检查。禁止按分区、板块或检查逐一拉取事件历史。若一个完整自然日每 600 秒评估一次且版本始终未变，按 86,400 ÷ 600 = 144 次估算。与每轮加载六对证据相比，变更查询可省去最多 144 × 17 = 2,448 条物化和检查记录的反序列化，未计实际排队及提前返回。

| 场景 | 增量查询和读写 |
|---|---|
| 已纳入结果且无变化 | 一次 `find_audit_changes`，按五个资产名分组，返回零行，不反序列化物化与检查。另按同版取最新运行一条，以发现人工重做。既无新增文件读取也不回源 |
| 传感器首次、等待或有变更 | 只处理一个 D 及其 P。变更查询至多一次，最多返回五行。另最多一批证据。变更时先核实新版本，再查一次该版最新运行，未变更时沿用已查的运行。必要时读其输出一次，需单独汇总时再查一次已有请求，均限一条。每次最多一条变更 SQL、两条证据 SQL 和三次限一条的 Dagster 读取。没有新增文件读取、DuckDB 查询或源请求 |
| 首版、迟到合并、最后日报验收 | 每次重新确认版本最多一批证据、一次运行及一次输出。独立读回另取对应的成功日报运行和输出各一条。复用摘要核对版本、计数与状态，不重取源站 |
| 独立复查作业 | 开始核对一批证据。五份文件各取读取前、输出前两次版本，共十次版本核对。单轮五次文件扫描。成分生产检查另增两次版本核对，无附加行情文件扫描 |
| 重新执行 | 仅日报缺结果时重做合并。复查作业本身被中止、失败或需要重取时，按下述规则单独批准。同版再做一轮，新增上述一轮读取和本轮独立源预算。旧运行保留，不能将两次不同时点的名单拼成一个快照 |

**本地规模。** 12 月 11 日和前一开市日 10 日的五份正式文件，按 §16.4 顺序分别为 1,102、111,704、5,579、107,951、5,583 行，合计 231,919 行。文件大小为 55,385 + 477,273 + 270,975 + 464,906 + 78,307 = 1,346,846 字节。文件大小不是实际读盘量或内存占用。方案第 14 节六个样本的本地筛选实测 8.72 至 73.32 毫秒，仅指已打开连接的查询。开发验收须分开测量当前轮询、批量证据、五文件查询、网络和最终汇总，记录最慢日期、请求数、文件扫描计划、峰值内存和是否触及预算。不能据此给整项作业承诺毫秒耗时。

**请求预算。** 建议本作业传入 112 次实际请求上限，来源为方案第 14 节单日峰值。按[原板块合同](../../orchestrator/src/orchestrator/defs/run_contracts/dc_board.py)、[公共默认配置](../../orchestrator/src/orchestrator/tushare_download/configuration.py)和现有复查实现，每轮共用一个预算，从操作开始计 600 秒，串行。下一板块或下一页间隔 0.13 秒，重试由公共组件执行，每页最多重试三次，基础退避 1、2、4 秒，按[公共重试策略](../../orchestrator/src/orchestrator/tushare_download/retry_policy.py)取源端要求和基础退避中较晚的时间。沿用单次 45 秒超时与发起前剩余时间判断。首次、翻页、重试均扣实际次数，启动下一次前把本会话已用次数计入，不能在第 112 次满页后再请求。无重试的 112 次串行请求仅间隔就有 111 × 0.13 = 14.43 秒，不含网络。600 秒用于停止继续发请求，不能保证运行包含排队及收尾在内的墙钟时间。上限针对单次复查，换版或经批准再执行单独计费。

**失败处理。** 输入未齐不消耗源预算。下载未完仍输出可核实部分和未查原因，复查栏显示未完成。作业硬中断且没有成功输出时只认运行状态，不猜测已完成数量。复查不生产正式文件，不为进程中断引入逐板块落盘和恢复协议。一个业务日的一版为最小重做单位，同版失败不自动重投。人工确需重做前核对无同版在途运行，优先只重做汇总。若须完整重做，一次原运行加一次重做最多 224 次源请求和两轮五文件读取，合并及终验零回源。预算耗尽导致的缺项禁止原样循环重跑，先确认未查板块和所需成本，再决定是否单独取数。正式修订沿用第 15 节的文件检查点和发布流程。

### 16.7 开发顺序、隔离验证和切换

| 步骤 | 实现与验证 | 必须能发现的错误 |
|---|---|---|
| 版本与筛选 | 扩展现有成分检查测试和 `tests/test_daily_data_audit_dc_index.py` 所用的隔离日报输入，按真实五文件字段单列成分复查测试。构造可人工核算的数量、平盘、停牌和领涨股。以 §16.8 的定点读数复核 | 把空板块算成一行、把无行情当平盘、两天明细相乘、成分正常缩减误报、停牌沿用连板天数误入封板、只按板块类别筛掉行业或地域 |
| 公共下载与预算 | 隔离下载传输，走真实合同、分页、校验和计数。覆盖同空、仅改名、增减并存、重复对照、整页后空页、跨页重复、部分失败、预算最后一页、退避超时和取消。核对原人工复查及历史修复测试 | 多发第 113 次、候选为空加载凭据、错板错日被过滤后当成功、重复页被去重、下载失败被当作空名单、原 1,200 次上限被改小 |
| 调度与日报 | 在隔离实例用真实物化和检查生成 D、P 的版本，含缺版、合规空分区检查、错误目标、最新失败、原始层先换、修复事件、周末和节假日。核对刷新传感器两项目标、分类、原游标、原有板块与分钟提前返回、股票复权因子刷新和同版重评。依[日报 LLD 第 24 节](dagster-daily-data-audit-low-level-design-v1.md#dc-member-review-audit-lld)核实使用方 | 只看 D、同名资产覆盖 P、同一版重发、失败自动重试、旧结果写入新版、只刷新本栏重跑其他复查、列表泄漏明细、通知或原生产状态被改变 |
| 性能及最终验收 | 记录 `load_partition_evidence` 调用数及每批返回记录，检查传感器没有新增文件扫描或回源，核实五文件查询计划。对照原作业做零候选、有候选和未完成三种隔离执行，独立读取对应报告 | 同版无变更仍解析全部事件、每板块重复扫描、每项检查逐个查询、同版刷新重新下载、部分完成标为全部通过 |

正式执行须先核对代码、配置和目标实例，按阶段报批。首次只让已有成分检查记录版本，确认 P 可用后再约定首个 D 及复查启用范围。正式加载会影响已运行的日报刷新传感器，开发验证不等于允许派发。对首次运行核实主采集无新增请求、日报先出、复查运行与五份文件对应、计数相符、同版后续评估未再请求。若须停止，撤下新增派发分支并按批准流程重载，保留既有日报刷新和历史运行。不为停复查关闭共用传感器。变更代码、使用正式凭据、重载、触发任务和修订文件均不在本轮范围内。

### 16.8 设计完成后的独立审计（2026-12-14）

**核对业务结果。** 另用只读 DuckDB 聚合按日期和股票代码核算，分别取四个业务日和其前一开市日的五份文件，先左连接保留无报价成分，以两个方向的反连接核对封板。只计数，不启动任务或请求下表计划中的全部板块。使用第 15 节修复后的正式文件，不能与第 14 节修复前的 136 日统计直接相加。

| D / P（2026 年） | 目录板块数 | 四项去重 C | 本地涨跌家数过多 | 对照中未确认封板 / 封板未在对照 | 预计 K，单页无重试 |
|---|---:|---:|---:|---:|---:|
| 10-20 / 10-19 | 1,043 | 1 | 0 | 0 / 0 | 2 |
| 11-13 / 11-12 | 1,081 | 0 | 45 | 74 / 0 | 0 |
| 11-26 / 11-25 | 1,081 | 45 | 0 | 0 / 0 | 46 |
| 12-11 / 12-10 | 1,102 | 0 | 0 | 0 / 0 | 0 |

四天目录都有对照且对照均不在 C。第 15 节已修复的 12 个板块在各自修复日均未再次触发四项规则。11 月 13 日对照成分有 111 个不同股票代码，12 日封板 37 只全部在内，另有 57 只未封板、17 只炸板。目录上涨 14 家、下跌 23 家。仅凭这些事实不能判定多出的关系应当删除。该日应在零回源的情况下显示待核实，12 月 11 日则应显示本地未发现疑点。11 月 26 日的 45 个疑点也不能称为 45 个已确认错误。

**核对接口。** 本次 4 次 Tushare MCP 单日单板块只读请求。10 月 20 日 `BK1124.DC` 毫米波概念按默认字段、指定四字段、调整四字段顺序各取一次，均 56 条，与正式标准层逐键逐字段一致。上涨 42 只、下跌 14 只，领涨股 `603236.SH` 在内。11 月 26 日 `BK1050.DC` 指定四字段返回 193 条，正式 57 条全部在内，另有 136 条。正式 57 只与 25 日封板集合相同。若当日只信最新源名单，会改掉已有对照支持的记录。MCP 描述标称上限 8,000，未提供分页参数。沿用已有公共合同的 5,000，未据此调大页长。本次小样本不能证明真实满页、超时恢复或源站在次日零点已修订。

**核对实现边界。** 用 CodeGraph 定位采集、修复和日报入口，再按生产者、检查、日报输出、读取服务和页面反向核对。发现现有成分日常检查缺文件版本，按 §16.2 只补原检查的元数据。现有 `load_evidence` 按资产合并会丢掉同一资产的另一个日期，故选用按资产与分区返回的批量入口。现有人工板块复查只读取成功运行，不能直接复用该筛选条件判断失败。稳定期用现有变更索引跳过重复读取，只有检测到变化后才重核完整证据。原汇总的 `emit` 会重新计算股票复权因子复查栏，故新增的单栏合并路径只调用共同的成分复查部分。路由列表原样展开读取结果，必须按每日审计 LLD §24.2 限制展示。

**结论。** 已通过设计确认。四日样本支持将生产状态、本地疑点和回源覆盖分开展示。现有证据不支持自动替换或声称可发现全部错误。先开展作业开发与隔离验证，真实调度、日报展示和首次交付另行验收。

<a id="dc-member-review-isolated"></a>

### 16.9 本地筛选和独立作业的隔离验收（2026-12-14）

本轮范围为 §16.2 的版本与取证、§16.4 至 §16.6 的计算和独立作业。§16.3 中传感器派发、日历选日和日报合并尚未接入。作业使用显式提供的 D、P 和版本，派发前的开市日选择由下一步负责。正式环境未重载，未执行作业或变更调度，未使用正式凭据。前一轮 §16.8 的真实样本仅用于核对合同与构造反例。

**代码与验收对账**

| 要求 | 实现及结果 |
|---|---|
| 原检查通过条件不变，版本可核实 | [成分标准层原检查](../../orchestrator/src/orchestrator/defs/checks/dc_board_silver_checks.py)只记录前后一致且检查通过的文件版本。失败或检查中换版不记录，后者不改变原生产结论 |
| 已交付且匹配的输入才可使用 | [复查作业](../../orchestrator/src/orchestrator/defs/daily_data_audit/dc_member_review.py)的 `review_inputs` 批量取六对资产分区、十一项检查。隔离实例验证真实输入指针、旧检查无版本、只发布新原始层、旧版检查不能补新版、前一日换版及下载期间文件替换。使用历史修复工具的事件构造函数在临时实例登记物化，绑定检查前拒绝使用，通过后可用。作业自身遇错版会失败并停止，不在作业内等待或补上游 |
| 五文件筛选及封板核对 | `_screen` 保留三类板块、无行情成分和空名单。独立按 §16.8 的数量关系用合成股票重现两个例子。11 月 13 日对照 111 只与封板 37 只，零请求并提示 74 只未确认封板。11 月 26 日给另一个板块构造空名单触发对照，正式样例 57 只、源端样例 193 只，正确报出新增 136 只，输入文件未改动 |
| 下载及停止 | [公共调用入口](../../orchestrator/src/orchestrator/defs/daily_data_audit/board_jobs.py)沿用原分页、重试和限速。隔离传输实际通过请求构造和会话计数。首板块发生一次重试，第 112 次请求正好满 5,000 条时停止，110 个板块完成、1 个失败、30 个未开始，合计 141 个计划项。无第 113 次请求，未把失败板块的第一页用作完整结果 |
| 部分失败与输出 | 错日、错板、重复键、跨页重复、无效名称只使对应板块核实失败。核对运行输出和文件版本，作业只有一份 `dc_member_review` 摘要，不生成资产物化。原日报调度和刷新传感器目标保持不变 |

**独立审计修正。** 初版假设下载器会依据字段声明拒绝空值或数字类型的名称，直接对名称去掉空白。传输替身分别返回空值、整数时，两项反例都复现了整轮异常退出。四字段和代码检查不能保证名称已经满足标准层要求。现改为在该板块比对前按现行标准层合同判断非空字符串，异常板块记为失败，其他板块继续。两项回归均通过。未增加外层通用异常捕获。

**隔离实测。** 按 §16.6 的五个行数生成 231,919 行合成输入。按目录顺序分别构造 0、45、111 个领涨股不在名单的板块，后两组各加一次对照，最后一组另模拟一个请求失败。使用隔离 SQLite 事件、公共下载器及脚本传输，跳过真实等待。下表为修正后最后一轮，各场景一次。独立筛选计时在已打开连接上测量，查询分析和作业执行分别运行，不能将各列相加。

| 计划请求 | 批量证据及文件核对 | 独立筛选 | 操作内总耗时 | 筛选期 DuckDB 缓冲峰值 | 结果 |
|---:|---:|---:|---:|---:|---|
| 0 | 15.838 毫秒 | 28.105 毫秒 | 59.196 毫秒 | 40,574,976 字节 | 未发现疑点，未加载下载器 |
| 46 | 11.638 毫秒 | 30.855 毫秒 | 658.472 毫秒 | 49,215,488 字节 | 46 个比对完成，45 个仍有疑点 |
| 112 | 12.199 毫秒 | 30.610 毫秒 | 1,478.936 毫秒 | 51,853,312 字节 | 111 个比对完成，1 个失败 |

三组查询分析中均为五个 Parquet 扫描，每个读取一个文件，临时磁盘用量零。缓冲峰值只计 DuckDB，不代表进程总内存。上述总耗时不含排队、真实网络及限速等待。不能据此判断生产作业的完成时间。

[新增测试](../../orchestrator/tests/test_daily_data_audit_dc_member.py)与概念板块日报、[历史修复](../../orchestrator/tests/test_dc_member_history_repair.py)、标准层写入检查及定义共五份测试，97 项通过。复查入口单独做定义加载验证。项目静态错误检查、五份 Python 文件的 Ruff 检查通过。真实源分页稳定性、生产轮询耗时、真实日报及页面展示不在本轮验收范围内。

<a id="dc-member-review-live"></a>

### 16.10 三日真实接口验证的执行范围（2026-12-14，已批准）

**验证边界。** 仅核实提交 `424abdd8d` 的本地筛选、实际下载、对照和汇总。已按 SSE 日历定点核对 D / P，分别是 11-13 / 11-12、11-26 / 11-25、12-11 / 12-10。只读取得 `_files` 定位的五份正式文件各一份，分日实测 1,303,518、1,303,580、1,346,846 字节，共 3,953,944 字节。隔离目录置于 `/private/tmp`，记录正式文件版本，逐份核对副本摘要和读回结果。使用项目解释器、公共 DuckDB 连接及禁止溢写的临时设置。没有正式 Dagster 实例调用、补登记、作业启动、部署或写湖。历史事件形态见 §16.2，生产取证入口和正式检查留待真实切换验收。

1. 先按日独立聚合三类板块、涨跌、平盘、领涨股和前日名单数量，再与 `_screen` 比对所有候选和原因。按 §16.8 只允许三日分别 0、46、0 个计划项。计划、文件版本或日期不符先查明，禁止自动扩大回源。
2. 以 [接口 363](../../../docs/sources/tushare/股票数据/打板专题数据/0363_东方财富板块成分.md) 为依据。Tushare MCP 每日只取 `BK1050.DC` 一次，三日分别使用默认、显式四字段、指定关键字段顺序。实际复查执行 `_recheck` 和 `_finish`，使用进程现有凭据及公共下载组件真实传输。两天零候选在单独核对时通过同一 `download_checked_rows` 请求对照板块，不并入复查结果。共 46 + 2 次基础请求，MCP 另 3 次，公共组件逐日沿用 112 次及 600 秒上限、每页 5,000 条、0.13 秒间隔和原重试政策。保持串行，首末时间、实际发送、偏移、重试、响应及完整性按日期归集，不输出凭据。
3. 独立核验实际发送的日期、板块、字段、分页和数量。只在本轮临时区使用四列结果，按日核对源端唯一键、名称、双向差集、逐板块状态及对照集合。抽查结果与下载结果分开记录。对照名单若有差异只调查，不更改正式数据。核对全部输入版本未变后才给出结论。
4. 每日先验收再推进。中断时保留该日实际请求记录，已完成的日期不重取，不拼接不同时间的半份响应。预算耗尽、请求失败或无法核实完整性时报告原因，不自动重跑。确需重做失败日期先核对剩余授权。复算和终验仅重读相应临时输入和响应，不再回源。对全部副本每轮读回的文件逻辑大小为 3,953,944 字节，另加本轮实际响应。源站时间和行数以实测为准。结论回填原文档，验收后清理临时目录。

<a id="dc-member-review-live-result"></a>

### 16.11 三日真实接口验证及独立审计（2026-12-14）

**验收结论。** 提交 `424abdd8d` 的本地筛选、定点下载、差异和状态汇总通过本轮有界验证。样本取自 §16.10 约定的 15 份正式文件副本。三日均先独立计算计划，再按日执行 `_screen`、`_recheck`、`_finish`，当日请求和结果核实通过才继续。下表耗时为隔离进程从建立连接前到汇总结束的实测，包含真实下载及临时记录开销，不含另查对照、进程启动、Dagster 证据读取、排队和调度。

| 交易日 | 目录板块 | 疑似缺项 | 已知涨跌合计超过目录 | 自动逻辑实际请求 | 其中额外对照 | 筛选毫秒 | 自动逻辑秒 | 结果 |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| 11-13 | 1,081 | 0 | 45 | 0 | 0 | 411.390 | 0.419 | 待核实 |
| 11-26 | 1,081 | 45 | 0 | 46 | 1 | 335.775 | 84.100 | 待核实 |
| 12-11 | 1,102 | 0 | 0 | 0 | 0 | 328.031 | 0.335 | 本地未发现疑点 |

**请求和响应。** 上海时间 20:58 至 21:02 实测。三日公共组件分别实际发送 1、46、1 次，含两次零候选日汇总结束后独立执行的对照。共 48 次，失败和重试均为零。逐次核对 `dc_member` 请求的单日、单板块、四字段、`limit=5000` 和 `offset=0`。11 月 26 日相邻两次传输从上次结束到下次开始最短 0.139591 秒。最大响应为融资融券 3,895 行，均在首个短页结束。三日分别返回 111、27,828、60 行，共 27,999 行，临时四列 JSON 文件合计 1,555,344 字节，不是网络流量。未发现跨日、串板块、同板块重键或空名称。MCP 另查三次对照，111 + 193 + 60 = 364 行，按字段名还原交易日期、板块代码、股票代码、股票名称后与公共组件逐行一致。两个入口查的是同一数据源，只证明取数一致。

**独立复算。** 逐日按板块先聚合再连接，独立核对四项规则、去重名单、顺序、仅本地提示的数量及样例、前一日封板差集。独立用 SQL 双向差集、同键名称比较和股票代码集合复核实际返回。每个板块的数量、处置状态、汇总状态、请求数、样例均可对上。终验只重读副本和本次响应，逐份复核副本 SHA-256 和正式文件版本，15 份均未变。未额外请求接口。

- 11 月 13 日，“昨日涨停_含一字”在两侧均为 111 只。前一交易日封板 37 只全在名单，另有 57 只未封板和 17 只炸板。45 个板块的已知涨跌家数之和高于目录，按设计仅本地提示，样例 20 个。
- 11 月 26 日，43 个命中缩减条件，9 个命中数量不足，7 个重叠，合计 45 个，含 40 个概念和 5 个行业。第 15.15 节修复的十个板块均未再次命中。加上首位对照，共比对 46 个板块，全部完成。正式 26,392 条关系全部在源端且名称相同，源端另有 1,436 条。其中 45 个疑似板块多出 1,300 条，涉及 1,180 只不同股票，对照另多出 136 条。
- 12 月 11 日，另查的对照与正式 60 只逐键逐名称相同，与前一交易日封板名单双向差集均为空。未重拉其余板块，不能由此推断所有名单正确。

**11 月 26 日的差异能否采信。** 用当日股票未复权日线行情对源端名单分别数上涨和下跌家数。下表仅含 45 个疑似板块，不含对照。“前日也有”按板块和股票代码成对计数。未知是名单中无法按当日涨跌幅分类的关系，未据此判定停牌。

| 与同日东方财富板块列表比较 | 板块数 | 源端多出的关系 | 其中前日也有 | 源端名单涨跌未知 |
|---|---:|---:|---:|---:|
| 涨跌分别相符，行情齐全 | 26 | 276 | 272 | 0 |
| 涨跌分别相符，仍有未知 | 7 | 199 | 199 | 10 |
| 已知上涨或下跌家数偏少，仍有未知 | 6 | 32 | 32 | 24 |
| 已知上涨或下跌家数偏多 | 6 | 793 | 201 | 0 |

第一组中，融资融券多出 125 条，其中 4 条在前日也没有。其余 25 个板块多出的 151 条在前日都存在，可优先核实。尚未验证后一交易日归属、历史修订时间及全部修复条件。第三组为互联网服务、化学制药、通用设备、电子、汽车、医药生物。第四组为芯片概念、机器人概念、昨日高振幅、小盘股、电池技术、小盘成长。仅昨日高振幅就多出 731 条，按新名单数出上涨 738 家、下跌 1,241 家，目录为 505 家和 803 家。不能把新增关系全判为漏采。

另查的“昨日涨停_含一字”，正式 57 只正好等于前一交易日封板集合，当日上涨 36 家、下跌 21 家，与目录相符。源端 193 只则为上涨 95 家、下跌 97 家、平盘 1 家。多出的 136 只在前一交易日有 130 只未封板、5 只炸板、1 只未知。没有证据支持覆盖正式对照。

**样例和验收限制。** 复核脚本最初将无差异时的空聚合当作数值零，又误将股票样例按板块代码全局排序。改为直接计数及按 §16.4 的对照优先顺序复验，沿用原始响应，不修改作业。11 月 26 日的 20 条差异样例全部来自对照。作业保留了所有已尝试板块的数量，未单列样例截断标志。日报接入时应以逐板块数量合计与实际样例数标明“共 1,436 条，仅展示 20 条，均为对照板块”，并分别展示 45 个疑似板块和对照的统计。不能只列样例或把 46 个有差异的板块都称为漏采。

真实请求未触发满页、翻页、重试、预算耗尽及中断续跑，不能据此保证这些场景或 112 次请求的真实耗时。三日均为历史回查，不能推断次日零点能得到同样响应。正式交付证据绑定、传感器、日报和页面留待后续验收。未写正式湖或登记事件，未重载或启用调度。

### 16.12 日报和数据中心接入结果（2026-12-14）

已按本节方案实现双目标刷新及单栏合并，实际开发和独立验收见[每日审计低层设计 §24.5](dagster-daily-data-audit-low-level-design-v1.md#dc-member-audit-acceptance)。复查栏默认未切换。两次无变化轮询各查询一次变更、一次最新运行，没有重新取数。日报列表显示标准层摘要，同版详情区分疑似板块、额外对照、总差异和有限样例。未执行正式重载、历史修订或启用。

<a id="dc-member-review-cutover-lld"></a>
### 16.13 首次启用与验收（2026-12-15 至 16 日）

对应[方案 §16.10](dagster-dc-board-data-onboarding-plan.md#dc-member-review-cutover)。已批准的首日为 12 月 15 日，前一开市日为 14 日。15 日 19:09 只读核对时，14 日标准层成分物化 9008096 对应原始层 9008043，检查版本与文件一致。14 日收盘封板与连板天梯及 15 日股票未复权日线行情的版本、绑定检查均相符。按[板块更新传感器](../../orchestrator/src/orchestrator/defs/sensors/dc_board_sensor.py)及[运行合同](../../orchestrator/src/orchestrator/defs/run_contracts/dc_board.py)，当日 21:15 前不核对列表更新条件，成分继续等当日上游。该时间不保证已经交付。

1. 仅按 §16.2 的六个分区取最新物化和十一项对应检查，以物化编号核对绑定，允许检查自身分区为空。核实成分原始层与标准层对应和五份文件的实际版本。缺交付时等待正常更新，失败或错版先查原因，不设首日、不补写旧检查。每次预审及中断后复核各至多一轮同范围取证和五次文件版本读取，不扫描明细或回源。
2. 条件满足并获准后仅设置 [dc_member_refresh.py](../../orchestrator/src/orchestrator/defs/daily_data_audit/dc_member_refresh.py) 的 `FIRST_DAY`，用[复查测试](../../orchestrator/tests/test_daily_data_audit_dc_member.py)核实首日前不启用、首日及下一开市日启用。隔离验证两项目标、零点仅汇总、同版去重、换版及失败，沿用[日报低层设计 §24](dagster-daily-data-audit-low-level-design-v1.md#dc-member-review-audit-lld)回归。本次不新增作业、传感器、开关或分区。
3. 通知管理员重载前核对正式代码位置、上次加载后的其他变更、关联运行及后台服务状态。由管理员在本机 DG 的代码位置页面只重载 `orchestrator`，沿用现有正式实例与运行中的日报刷新传感器，不手工提交或启停。重载会一并加载该位置其他改动。重载后读回加载时间、两项目标及评估状态。若需停用，按审批撤回首日配置并重载，保留既有运行和通用刷新。
4. 12 月 16 日零点后按 15 日正式报告、独立复查运行、结果合并及同版后续评估核对。若重载时已有日报，由刷新传感器在该日仍为上一开市日时接续。错过窗口不自动补历史。核对五份输入版本、计划、请求及差异，区分没有疑点、待核实和未完成。对照同一报告的标准层摘要及详情，验证原交付和通知结论不变。独立作业、失败重做及终验成本按 §16.6，复查每版自动一次，最多 112 次请求，600 秒后不再发起新请求。终验只读现有事件、报告及版本，不重取源站，不因失败自动重做。

**重载前只读核验。** 15 日 21:43:01 标准层成分自动更新完成。21:46 按上述范围读回 15 日成分原始层 9034187、标准层 9034268、列表标准层 9034156、股票未复权日线行情 9008777，以及 14 日成分标准层 9008096 和收盘封板与连板天梯 8984452。十一项检查均通过且绑定正确，两层成分来源对应。五份输入文件的版本均与生产记录相符，尚无当日复查运行。此处未读取成分明细，未请求 Tushare。

**配置与隔离验收。** 在提交 `86bef8257` 的基础上，只把首日从未配置改为 2026-12-15。原配置下新增的 15 日启用断言确实失败。改后 14 日关闭、15 日和 16 日开启。复查、日报证据、指数分钟行情及股票复权因子四个测试文件共 176 项通过，含项目定义加载、双目标、同版去重、换版及失败处理。数据中心接口另有 20 项通过。上次加载后另有资金流向检查按交易日筛选的改动 `85a7452dd`。正式重载由管理员执行，首份复查结果及页面尚未验收。

**重载后只读核验。** 正式 `orchestrator` 于 15 日 21:50:35 加载成功。零点汇总计划与原刷新传感器均为运行中。传感器目标为 `daily_data_audit_summary_job` 和 `silver_dc_member_review_job`，最短评估间隔 600 秒。21:56:19 自动评估因没有晚到交付或检查而跳过。此时六项物化、十一项检查绑定和五份文件版本仍与重载前相符。尚无 15 日的日报或复查运行，符合次日零点前的预期。

**正式首日验收（2026-12-16，上海时间）。** 按提交 `68325be1e` 的配置核对 12 月 15 日业务日。仅读取既有运行、事件、文件版本和日报，未手工触发或重新请求源站。

| 时间 | 正式 DG 记录 | 核对结果 |
| --- | --- | --- |
| 00:00:23 | 零点日报 `05aff7db-4e42-47df-9488-4c18afa19d11` | 两层成分均已交付且齐备，复查栏等待派发 |
| 00:06:59 | `daily_data_audit_summary_refresh_sensor` 评估记录编号 `5031482` | 派发独立复查和常规日报刷新。00:07:37 的日报尚在等待复查完成 |
| 00:07:44.804 至 00:07:47.983 | `silver_dc_member_review_job` 运行 `b8f8fb11-1cd5-4a8b-8a60-2afee2f6d623` | 自动运行成功，全程 3.179 秒。作业内处理 118.724 毫秒，其中本地筛选 39.937 毫秒 |
| 00:17:47 | 日报 `bf4d616b-2c45-45ed-956a-e47452a381c0` | 合并为已复查。与 00:07:37 的报告相比，仅生成时间和成分复查栏变化，告警对象未变 |
| 00:27:01、00:37:33 | 同版评估跳过，随后常规刷新生成日报 `b69f7b94-4f7c-4c80-a5a8-d7be76a54bab` | 仍引用同一次复查。复核至 22:00，复查作业仅运行一次 |

上文列出的六项物化均与首日输入对应，十一项检查通过且绑定正确，五份文件版本与记录相符。按输入重算的复查版本 `c9e32f4512a45a368b66892e713f5b6dc6f5812cad6c2d55d6e9bdf95b306565` 与运行标签、作业输出及日报一致。

当日东方财富板块成分原始层、标准层各 111,718 条。“昨日涨停_含一字”与 14 日股票收盘封板与连板天梯的封板集合双向差集均为空。疑似缺项、额外回源对照、计划、已核对、名单差异、仍有疑点、失败及未开始的板块数均为 0。请求和重试均为 0，未触及 112 次请求或 600 秒后停止发起新请求的限制。本次验证了无疑点时跳过下载，不能据此判断源站全部成分一致或有疑点时的正式回源耗时。

在本机 Wealth 数据中心（5174）打开 15 日的每日审计，标准层摘要和详情均显示“本地未发现疑点，未回源”。详情的观察时间 00:37:33、完成时间 00:07:47、板块计数及封板对照与该版日报一致。8000 端口仍使用旧版前端，未验收该入口的新版展示。本次未部署页面，未改动正式文件、事件或调度。

<a id="dc-member-dec14-recovery-lld"></a>
## 17. 2026 年 12 月 14 日东方财富板块成分单日恢复（两层已补齐）

1. 对应[原方案第 17 节](dagster-dc-board-data-onboarding-plan.md#dc-member-dec14-recovery)。当日原任务 `8f033e39-55f4-4af6-874c-0010a1b840d7` 超时，重试次数为零，请求次数含前置核对。12 月前九个交易日的物化元数据依次为 1,097、1,097、1,097、1,102、1,102、1,102、1,102、1,102、1,111 次，耗时按毫秒换算约 180、189、183、185、196、486、291、200、232 秒。没有足够证据需要改变 600 秒上限。
2. 使用本机服务，`DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`，工作目录及命令如下。请求为 GraphQL `launchRun`，选择 `orchestrator/__repository__` 中请求文件名加 `_update_job` 的完整作业，只标记 `dagster/partition=2026-12-14`。Raw 按 `defs/run_contracts/configs.py` 从原任务仅取同日 `source_proof`，不沿用自动运行身份及 sensor 标签。`dc_board_run_recovery.py` 和 `dc_board_raw.py` 按原手动任务合同验证。Silver 使用空配置。执行前查分区、目录、上游文件、现有运行及检查，已有同层在途或成功任务时不再提交。
3. `defs/assets/dc_board.py` 从当日 Raw 目录文件取板块候选，按板块从 Tushare 分页下载。按现行 `dc_board_source_freeze.py` 在取数前和提升前各核对同日 Prod 只读参照和源端目录、日线及覆盖证明。原证据无缺行情代码、无历史文件。若新出现缺行情代码，按原规则仅对缺码核对 2024 年 1 月 2 日至目标日前的交易日和板块日线，最多每批 64 文件、合计文件大小上限 128 MiB、投影行数上限 200 万、时限 5 秒，证据变化阻断。成分与参照不一致时只复取受影响板块，仍执行稳定性检查。各轮共用 1,200 次请求、600 秒取数时限，含分页和重试，末次来源核对预留 16 次，不能保证作业墙钟时长。超时或来源变化不重发，已消费次数按运行记录核对，若另行批准重做失败 Raw 要重新获取该日期，最多另用 1,200 次请求。
4. 现行任务产生 Dagster 运行和事件，可能触发已有下游自动接续。候选位于 `/Volumes/datasource/data_lake_staging`，正式仅为 `/Volumes/datasource/data_lake` 下 `raw/board/dc_member` 和 `silver/board/dc_member` 的 `trade_date=2026-12-14/part-000.parquet`。每步核对运行成功、物化及其对应的核心检查、当日文件行数、日期和主键，再接续下一步。Silver 优先观察原传感器，若尚未提交且条件满足才手动补一次。两份文件终验只读同日，比较成分键，记录实际文件大小，耗时与行数不预设，不再回源。中断先读运行状态和两层文件，已有成果不重做，文件与事件冲突时停止。与板块成分日报复查作业分开，不人工触发复查。

```bash
cd /Users/congming/github/goldenshare/lake_console/orchestrator
curl --fail-with-body -sS http://127.0.0.1:3000/graphql -H 'Content-Type: application/json' --data-binary @/private/tmp/dg-recover-20261214.teP705/raw_tushare_dc_member.json
curl --fail-with-body -sS http://127.0.0.1:3000/graphql -H 'Content-Type: application/json' --data-binary @/private/tmp/dg-recover-20261214.teP705/silver_dc_member.json
```

**正式只读复核。** 12 月 15 日核实，目标分区已登记。同日原始层与标准层的板块目录和板块日线四项产出均有匹配版本的成功核心检查，原始层目录 1,103 行、1,103 个不同板块代码。同日板块成分仍缺两层文件。按现行作业逐个板块取数，1,103 是候选数，实际请求还包括首末来源核对、翻页、受影响板块确认和重试。

<a id="dc-member-dec14-new-proof"></a>
### 17.1 首次执行结果与重新核对（已另行批准一次）

12 月 15 日 16:00:08，手动运行 `7a88f646-ef76-4a92-a961-9967a62568e3` 在首次复核报 `source_changed_after_freeze`，事件 9007936。未发布，未提交标准层。此处只说明 Prod 参照、源端目录及日线、历史覆盖证明中至少一项已变化。原 sensor 在人工运行失败后不会自动生成新证明。

建议在同一工作目录使用 `dc_board_source_freeze.py` 的原观察和确认函数独立核对一次。须明确批准本次调用 DG 原只读资源，采用与日更相同的 `ProdPostgresResource.connect_readonly_transaction`，只读三次目标日查询，结束回滚。经原 Tushare 资源重取同日目录和日线，按每次观察上限 16 次请求，沿用原预算。必要时按第 17 节核对缺行情代码，不做全局明细导出。只比较新旧证明的变化项、当日源端与正式目录的板块代码。无法确认、目录代码有差异或发生错误就停，不人为填入证明。临时请求只写任务目录，不写 DG 状态。

满足条件后复核无同日成功或在途任务、文件仍缺，使用新证明对该日另提交一次完整 Raw，取数前及提升前继续按第 17 节核验。新证明观察加作业合计最多 16 + 1,200 = 1,216 次请求。若已通过则只接续尚未运行的 Silver。检查、影响、终验沿用第 17 节。再次失败即停，不能使用旧候选或擅自重试。下列命令分步执行。

```bash
cd /Users/congming/github/goldenshare/lake_console/orchestrator
.venv/bin/python3 -B - <<'PY'
import json
from datetime import datetime
from pathlib import Path
import dagster as dg
from orchestrator.defs.resources import LakeRootResource, DuckDBResource, ProdPostgresResource, TushareResource
from orchestrator.defs.asset_guards.dc_board_source_freeze import observe_dc_board_source, confirm_dc_board_source
from orchestrator.defs.run_contracts.configs import build_raw_dc_board_update_job_run_config
from orchestrator.defs.paths import raw_dc_index_path
root = LakeRootResource().root()
day, asset = "2026-12-14", "raw_tushare_dc_member"
folder = Path("/private/tmp/dg-recover-20261214.teP705")
payload = json.loads((folder / "raw_tushare_dc_member.json").read_text())
params = payload["variables"]["p"]
old = params["runConfigData"]["ops"][asset]["config"]["source_proof"]
duck = DuckDBResource()
obs = observe_dc_board_source(lake_root=root, duckdb_resource=duck,
    prod_postgres=ProdPostgresResource(), tushare=TushareResource(token=dg.EnvVar("TUSHARE_TOKEN").get_value()),
    trade_date=day)
proof = confirm_dc_board_source(obs, asset_name=asset, prior=None,
    now=datetime.fromisoformat(obs.source_observed_at))
with duck.connect() as db:
    local = {row[0] for row in db.execute("SELECT DISTINCT upper(trim(ts_code)) FROM read_parquet(?,hive_partitioning=false)",[str(raw_dc_index_path(root,day))]).fetchall()}
source = {code for _,code in obs.source.snapshot.index_identity}
print("requests",obs.source.request_count,"gaps",obs.coverage.gap_count,"directory",len(local),len(source),"code differences",len(local ^ source))
if proof is None or local != source:
    raise SystemExit("No verified source proof for the current directory")
fresh = proof.model_dump()
print("changed evidence",[key for key in old if old[key]!=fresh[key] and "observed_at" not in key])
params["runConfigData"] = build_raw_dc_board_update_job_run_config(asset_name=asset,partition_key=day,proof=proof)
with (folder / "member-current.json").open("x") as stream:
    json.dump(payload,stream,sort_keys=True)
PY
curl --fail-with-body -sS http://127.0.0.1:3000/graphql -H 'Content-Type: application/json' --data-binary @/private/tmp/dg-recover-20261214.teP705/member-current.json
curl --fail-with-body -sS http://127.0.0.1:3000/graphql -H 'Content-Type: application/json' --data-binary @/private/tmp/dg-recover-20261214.teP705/silver_dc_member.json
```

**现场核对。** 北京时间 2026 年 12 月 15 日 16:03:40，重新核对 12 月 14 日。实际发生 4 次 Tushare 请求。源端和正式原始层目录各有 1,103 个不同板块代码，两边差集均为空，目录与行情之间无缺码。与昨晚证明相比，除两处观测时间外，只有 Tushare 目录和日线的联合摘要 `source_fingerprint_second` 发生变化，Prod 完成参照及覆盖证明未变。无法由联合摘要判断哪一行或哪一列发生了修订。新旧请求除来源证明外完全相同。未修改目录、日线或检查逻辑。

**原始层验收。** 12 月 15 日 16:08:58，运行 `7170d582-9479-4df0-9417-f7690f8fd642` 成功，物化 9008043，阻断检查匹配该次产出并通过。作业记录 1,111 次请求、零重试，取数和写入计时 224.967 秒。加上准备新证明的 4 次，本次重新核对及原始层共 1,115 次请求，不含先前已停止的任务。原始层文件 476,308 字节。共 111,724 条互不重复的板块与股票组合，包含 5,664 个股票代码，当日目录的 1,103 个板块均有成分，未多出板块。作业记录与 Prod 参照相比，缺少和多出的成分组合均为零。

**标准层验收。** 12 月 15 日 16:10:49，原 `silver_dc_member_update_job_sensor` 自动提交运行 `6d14b6e5-5a31-43c5-8c35-dc32b85b3452`，16:11:04 成功，物化 9008096。未手动执行上述标准层命令。核心检查通过，目标编号及运行匹配。文件 476,283 字节，两层合计 952,591 字节。标准层 111,724 行，拒绝行数为零。对当日两份文件按现行日期转换、代码去空格和大写、名称去空格规则逐字段双向比对，差集为零，板块代码与当日目录一致。以上临时命令仅用于记录本次操作，后续不得重放旧证明。

<a id="dc-silver-index-before-submit-lld"></a>
## 18. M11.3.1 标准层板块列表的提交前核对（2026-12-16，已通过）

### 18.1 目标和现有执行顺序

对应[方案 §18](dagster-dc-board-data-onboarding-plan.md#dc-silver-index-before-submit)。目标是避免东方财富板块列表晚到时，板块成分、板块日线行情自动作业先写入再检查失败。以下代码依据为 `1ca1ca66c`，本机 Dagster 1.13.26。按[传感器文档](https://dagster.io/docs/guides/automate/sensors)和本机 `run_request.py`，列表未就绪时本轮只返回跳过原因和游标，不产生运行请求。下轮重新判断，正常提交仍使用该传感器原有的去重键。

| 核对位置 | 当前行为及本次边界 |
| --- | --- |
| [三个标准层传感器](../../orchestrator/src/orchestrator/defs/sensors/dc_board_silver_sensor.py) | 共用 `_evaluate_silver_sensor`。本次只对 `silver_dc_member_update_job_sensor` 和 `silver_dc_daily_update_job_sensor` 增加判断。`silver_dc_index_update_job_sensor` 的条件、查询和提交不变 |
| [分区注册](../../orchestrator/src/orchestrator/defs/sensors/dc_board_partition_sensor.py)和[原始层传感器](../../orchestrator/src/orchestrator/defs/sensors/dc_board_sensor.py) | 板块列表、成分、行情各有独立分区集。原始层已有依赖列表的判断，读取的是原始层列表，不能用来证明标准层列表就绪。原始层的整窗读取不复制到本次判断 |
| [标准层作业](../../orchestrator/src/orchestrator/defs/jobs/dc_board_silver.py)和[文件写入](../../orchestrator/src/orchestrator/defs/assets/dc_board_silver.py) | 三项作业各自选择本项资产和检查。列表仍只由 `silver_dc_index_update_job` 日更。候选校验后以 `os.replace` 整文件发布。当前正式队列允许同时运行 1 项，排队顺序仍取决于各自提交。无需增加锁或把列表并入下游作业 |
| [标准层检查](../../orchestrator/src/orchestrator/defs/checks/dc_board_silver_checks.py)和[关联校验](../../orchestrator/src/orchestrator/defs/asset_guards/dc_board_relations.py) | 成分校验出现的板块是否在同日列表中。日线行情校验同日列表的行情覆盖，沿用新板块等待首份行情等规则。两项检查声明的 `additional_deps` 未让三个传感器按顺序提交。列表文件不存在时返回 `index_partition_missing` |
| [每日审计](../../orchestrator/src/orchestrator/defs/daily_data_audit/dependent_evidence.py)和[成分复查](../../orchestrator/src/orchestrator/defs/daily_data_audit/dc_member_review.py) | 仍按原规则读取实际交付、检查及版本。提交前的文件校验不产生正式检查记录，不替代交付验收。无新增 API、页面、数据列、资产、分区、作业或传感器 |

**只读核对。** 以业务日期和最新物化编号关联运行、传感器标签、核心检查和列表物化。时间为 2026 年上海时间，表中精确到秒。每行的下游检查均记录列表文件缺失，同日列表随后物化并检查通过。

| 日期 | 标准层作业 | 下游物化编号 | 作业创建 | 检查失败 | 列表物化 |
| --- | --- | ---: | --- | --- | --- |
| 09-11 | 板块日线行情 | 7345824 | 21:51:49 | 21:54:18 | 21:54:26 |
| 10-21 | 板块日线行情 | 7713536 | 21:39:48 | 21:43:19 | 21:43:26 |
| 11-20 | 板块日线行情 | 8294805 | 21:42:48 | 21:42:56 | 21:43:05 |
| 12-02 | 板块成分 | 8592754 | 21:35:55 | 21:36:05 | 21:39:22 |
| 12-03 | 板块成分 | 8599169 | 21:31:38 | 21:31:47 | 21:36:01 |
| 12-03 | 板块日线行情 | 8599225 | 21:35:11 | 21:35:23 | 21:36:01 |
| 12-07 | 板块日线行情 | 8632530 | 21:42:00 | 21:42:13 | 21:43:47 |
| 12-09 | 板块日线行情 | 8647124 | 21:34:28 | 21:34:36 | 21:37:03 |

另核对 12 月 15、16 日两个作业各一次及 15 日补 14 日成分一次，共 5 次正常提交，所选日期的列表在下游创建前已通过检查。上述 13 次创建前，列表分区均已登记。仅查分区无法识别 8 次失败。12 月 3 日列表只有一次物化，当前列表文件修改时间为 21:36:01，晚于两次失败。判断依据还包括实际缺文件的失败样例，不能只凭物化先后推定文件当时不可读。

### 18.2 实现位置和判断顺序

正式代码改动拟限于 `defs/sensors/dc_board_silver_sensor.py`。沿用文件校验方式，复用[当前窗口和日期选择](../../orchestrator/src/orchestrator/defs/asset_guards/bounded_continuity.py)、[已有运行判断](../../orchestrator/src/orchestrator/defs/asset_guards/dc_board_run_recovery.py)及[标准层批量校验](../../orchestrator/src/orchestrator/defs/asset_guards/dc_board_silver_lake_readiness.py)。

1. 保留 `_load_window` 按上交所交易日历选取的最近 10 个开市日和目标资产自己的分区登记判断。缺登记时仍在批量读取前返回。其余情况沿用原始层与标准层批量读取，各调用一次 `select_first_not_ready_trade_date`。记标准层选中的最早缺失日 `silver_target` 为 D。已写标准层文件校验失败、没有目标、原始层首个缺口早于或等于 D 时直接返回。
2. 保留 `dc_recovery_decision(..., allow_recovery=False)` 及其返回原因。运行中、排队中、失败、取消、成功但文件缺失、运行证据不足等原本禁止提交的情况不再向下查询。不要把旧失败改成自动重试。
3. 仅当 `partition_set` 是 `cn_a_dc_member_trade_days.name` 或 `cn_a_dc_daily_trade_days.name`，在构造请求前用 `context.instance.has_dynamic_partition(cn_a_dc_index_trade_days.name, D)` 查询一次。没有登记即等待 `dc_index_trade_day_partition_sensor`，不创建分区，不借用成分或行情的登记结果。不能把评估当天、窗口末日或列表最新日期代入 D。
4. 查到登记后，用原连接和原湖根调用 `batch_silver_dc_index_lake_readiness` 一次，`expected_trade_dates` 和 `registered_trade_days` 均只传已核实的 `(D,)`。读取 `status_for_trade_date(D)`。只认其 `ready`。无需再查文件是否存在或重复调用生产检查。列表自身不进入第 3、4 步。
5. 通过后沿用 `build_asset_update_run_key` 和 `build_run_request`。每个传感器每轮最多提交一个请求，分区为 D，运行键仍为 `silver_dc_member_update:D` 或 `silver_dc_daily_update:D`。等待时不生成运行键，不把 D 记作已提交，不越过 D 选择下一日。

**连接和异常。** 原先在读取两个批次后关闭连接，拟将同一 `duckdb_resource.connect()` 作用域延长至完成上述判断，提前返回同样释放连接。代价是持有连接期间要等已有的运行查询和新增的分区查询完成。新增判断不开第二条连接，不重复执行日期选择或运行查询。只对读取沿用已有扫描错误处理，不把选日、运行判断或请求构造错误吞成等待，不增加重试、缓存、外部状态或新配置。

**列表校验范围。** 标准层列表的核心检查及批量读取共用 [`SILVER_DC_INDEX_QUALITY`](../../orchestrator/src/orchestrator/defs/asset_guards/dc_board_silver_quality.py)。核对列顺序和类型、非空文件、物理交易日、板块代码与交易日组成的主键非空且唯一、身份字段及数值范围。板块列表自身不做跨表行情覆盖扫描。生产检查附带的分类清单和版本信息仍由原作业生成。文件已完整发布且校验通过时，传感器不再等待另一条事件或日更复查结果。

### 18.3 等待、失败和中断

列表未就绪时，沿用现有 `skip_reason` 和 `_cursor`。保留成分或行情自己的 `partition_set`、原始层和标准层的扫描结果。指定 `blocked_component="silver_dc_index"`、`target_date=D`、`selected_trade_date=None`，由原逻辑产生 `SKIP`、选中 0、阻塞 1。用简短中文写明日期、原因和下一步，不增加游标字段，不放入明细、SQL 或文件路径列表。

| 观察到的情况 | 原因码 | 处理 |
| --- | --- | --- |
| 列表分区未登记 | `missing_registered_partition` | 等列表分区登记，跳过文件读取 |
| 已登记、列表文件尚未发布 | `upstream_index_not_ready` | 等标准层板块列表发布 |
| 列表校验返回 `summary["scan_error"]` | `scan_error` | 提示核实读取错误，不误报为文件缺失或数据错误 |
| 列表文件存在、校验规则未通过 | `materialized_check_failed` | 提示核实该日板块列表，不覆盖上游或提交下游 |

分区查询或路径读取本身异常时沿用扫描错误处理，不将异常当作未登记。每次评估只判断一次，等待期间不占用作业队列。下轮从现有窗口重新选日，不从游标恢复运行。中断在提交前时，下一轮仍按同样顺序判断。中断在提交后时，沿用原运行记录判断及同一运行键去重。已写出的成分或行情仍按现有文件判断，不因后来补齐的列表而重发旧检查。超出既有窗口的缺口交原有历史处理流程，不扩大窗口。

### 18.4 每轮开销与验收预算

**已有开销。** 每个传感器调用一次 `get_dynamic_partitions` 读取本项完整登记集合，最近至多 10 个交易日的原始层和标准层各批量读取一次，继续使用现有交易日历和关联检查。到达运行判断时，按作业查活动运行至多 2 条，必要时再按作业和日期查至多 21 条（原限制 20 加 1 条判定截断）。计入新增的列表分区查询，单次评估上述实例方法最多调用 4 次（1 + 2 + 1）。不增加运行历史、物化或检查历史查询。

| 每个传感器每次评估 | 新增列表分区查询次数 | 新增列表文件校验 | 新增 DuckDB 语句数 |
| --- | ---: | ---: | ---: |
| 列表传感器，或原有逻辑已决定跳过 | 0 | 0 | 0 |
| 成分或行情可提交，列表未登记 | 1 | 0 | 0 |
| 已登记、文件缺失 | 1 | 检查 1 个路径，读 0 份文件 | 0 |
| 已登记、文件存在 | 1 | 1 份 | 至多 3 |

分区查询按 `has_dynamic_partition` 调用计，返回布尔值。本机 Dagster 的 SQL 存储按分区集与键限取 1 条，另可能检查表结构。上述次数不等于数据库底层语句数。列表文件的 3 条语句来自 `_scan_existing` 的结构描述、分文件行数和含重复键检查的汇总。只返回列定义和单日统计，不把成分或列表明细装入 Python。1 份文件不代表只扫描一遍。两个传感器同轮都走到这里时，合计至多 2 次分区查询、2 次单日校验、6 条 DuckDB 语句。新增连接、回源请求、分页、文件写入和事件登记均为 0。原有行情覆盖举证涉及的历史读取另计，不受本改动影响。

**实测基线。** 12 月 16 日上海时间按 DG 评估结束减开始计时，四舍五入至毫秒。成分和行情在 21:30 原始层未就绪时分别为 443、873 毫秒，21:40 发出请求时为 1,205、997 毫秒，21:50 全部就绪时为 610、977 毫秒。对应评估编号依次为 5098354、5098369、5098839、5098851、5099292、5099313。仅中间两次会新增核对。提交时各自窗口有 10 份原始层和 9 份标准层主文件，不含关联校验读取。12 月 3 日至 16 日的 10 份标准层板块列表共 10,969 行、549,723 字节，本次只需目标日一份。以 16 日为例，每次校验 1,102 行、文件大小 55,716 字节。

现有列表传感器读取这 10 份文件的批量校验耗时为 12 和 13 毫秒（评估 5099067、5099539）。该记录仅供判断量级，不能按比例推出单日耗时，也未涵盖新增分区查询。隔离回归须用相同输入前后对照，记录整轮、分区查询、单日校验耗时及最慢 SQL、调用次数、文件数和游标大小。等待或中断后每重评一次按表再计一次，等待总轮数取决于列表到达时间。不增加超时参数。若超出表中读取范围或出现评估超时，先定位原因并复核设计，不放宽校验或延长超时上线。

### 18.5 开发后验证及正式验收

**隔离回归，设计确认后执行。** 使用 orchestrator 现有虚拟环境和工程外的临时目录。重点扩展[标准层传感器测试](../../orchestrator/tests/test_dc_board_silver_sensors.py)。现有 `_evaluate` 固定传入列表作业，不能证明另外两个传感器的行为。分别从成分、行情的实际传感器入口验证下表，保留列表自身的回归。以现行生产者、[文件质量合同](../../orchestrator/src/orchestrator/defs/asset_guards/dc_board_silver_quality.py)和第 18.1 节样本确定输入，运行键、日期和是否提交用独立预期断言。

| 样本 | 应观察到的结果 |
| --- | --- |
| 复现 12 月 3 日，目标日成分或行情原始层可用、标准层缺文件，列表已登记但无文件，无既有运行 | 改前两个入口各返回一个请求，改后都等待 D。随后发布合格列表，下一轮各仅请求 D，作业名、分区、运行键不变。已有同键运行时不再提交 |
| 未登记但已存在文件、仅有前日或次日列表、列表为空或日期错、主键重复、文件不可读 | 不提交，不绕过分区和校验，按第 18.3 节区分原因。日历选日和分区查询异常不触发请求。沿用批量读取对未知日期的拒绝 |
| 15 日补 14 日成分，15 日列表仍缺，或原始层缺口晚于 D | 仅核对 14 日。该日列表可用就提交，不要求整窗列表齐全，不受另一项作业是否到达影响 |
| 列表自己缺文件、本项分区缺失、已全部完成、原始层缺口不晚于 D、本项文件检查失败、运行判断已阻止 | 列表作业照原规则独立提交，其余按原原因跳过。以上均不新增列表查询。已有文件后来通过关联检查也不重发历史事件 |
| 正常新增板块等待首份行情，另构造实际缺行情或成分引用不存在的板块 | 传感器不自建覆盖规则。原作业检查继续放过合法等待并识别真实差异 |

至少一组按实际 10 个交易日窗口使用临时 Parquet 和真实批量读取，从列表缺失到补齐逐轮核对。隔离替代正式实例、运行和分区登记，不以模拟的 `ready` 证明文件校验有效。计数区分原有窗口关联检查和本次单日读取，验证同一连接正常释放、每次至多一个请求、游标沿用现有测试的 ASCII 编码小于 8,192 字节。同步回归[文件校验](../../orchestrator/tests/test_dc_board_silver_lake_readiness.py)、[作业及检查](../../orchestrator/tests/test_dc_board_silver.py)、[运行判断](../../orchestrator/tests/test_dc_board_run_recovery.py)、[定义](../../orchestrator/tests/test_dc_board_silver_definitions.py)和[禁止深查历史事件的静态检查](../../orchestrator/tests/test_run_contract_static_gates.py)。

**正式验收，单独批准后执行。** 检查运行和排队情况，确认重载范围。只更新代码定义，保持三个传感器原状态，不手工触发、不清游标。重载前已提交的作业单列。选重载后的正常开市日，核对成分、行情各自首次提交和随后一次评估，共 4 条评估记录。若发生等待，分别追加对应的等待记录。按作业和日期统计运行及去重键，核对列表、成分、行情各自的运行和最新物化，并按物化编号逐一核对 3 项核心检查。次日只读对应的 1 份每日审计报告，核对交付及成分复查状态。无需重扫历史文件、另行回源或重算日报。中断后按相同日期和编号继续核实，整轮重核的范围相同。

以同日列表可用、无错误拦截或重复提交、三项正式检查通过、日报反映实际结果为准。列表的物化时间晚于提交时间时，还须核对实际文件发布时间和该次评估，不能仅凭事件先后判失败。没有真实晚到样本时分别记录隔离和正式覆盖范围。异常先核实目标日、分区、文件和运行，不自动重投。若需撤回，另经批准恢复本次传感器改动并重载，保留已发生的运行、文件、物化和检查。旧检查缺失和失败另按 M11.3.2 处理。

### 18.6 设计独立审计（2026-12-16）

**复核失败原因。** 另从列表运行的实际启动时间反查第 18.1 节对应的下游检查。8 次失败时列表作业均尚未启动，且均明确报告缺少列表文件，排除了仅因列表物化事件记录较晚造成的误判。12 月 3 日列表作业于 21:35:59 启动，晚于成分和行情的两次失败。原 5 次成功样本的列表均早于下游作业创建就已检查通过。13 次运行键均与第 18.2 节一致。

**核对正常路径。** 另抽 12 月 1、4、8、10、11 日，两项各 5 次，10 次均在同日列表登记和物化后创建，下游检查通过、运行键吻合。11 日的行情和成分分别到 12 日 00:04:25、00:05:46 才创建，仍使用 11 日分区。故按 D 查询，无需增加时钟限制、整窗列表检查或改动去重键。15 次正常样本只说明实际顺序与方案相符，未运行修改后的传感器。

**核对改动边界。** 对照三个入口、文件生产者、两种关联检查、运行记录判断、每日审计与现有测试，未发现阻止进入开发的设计问题。历史板块日线行情从 2024-01-02 开始，板块列表从 2024-12-20 开始，见[各自历史起点](../../orchestrator/src/orchestrator/defs/run_contracts/dc_board.py)。新判断仅用于现行日更窗口，不能据此要求早期行情补齐当时没有的列表。列表完整发布后若被另行替换，仍以作业实际读取的文件和正式检查为准。第 18.5 节隔离性能、去重和正式运行验收均未执行。

<a id="dc-silver-index-isolated-verification"></a>

### 18.7 开发、隔离验证和独立审计（2026-12-16）

**实施范围。** [标准层传感器](../../orchestrator/src/orchestrator/defs/sensors/dc_board_silver_sensor.py)在 `dc_recovery_decision` 允许提交后，只有成分和行情调用 `_index_blocker`。用 `ExitStack` 保留同一连接至核对结束，使选日、运行判断和构造请求的错误不会被归为列表等待。读取异常继续按扫描错误跳过。对照设计提交 `0a09e1f8a` 的语法树，三个入口、窗口和游标函数未变。原两次选日、运行判断及请求构造的参数未变。没有新增实例状态、写入、回源、自动重试、文件格式或下游接口。

**隔离回归。** [传感器测试](../../orchestrator/tests/test_dc_board_silver_sensors.py)用临时交易日历、原始层文件、真实标准层生成函数、隔离实例及两个入口的 `evaluate_tick`。先在旧代码验证，分区已登记但文件缺失时两个入口都返回运行请求，新增的等待断言均失败。改后按 §18.3 区分未登记、未发布、不可读和校验失败，覆盖空表、错日、重复主键及分区查询异常。列表补齐后，用实际请求键在隔离实例创建未启动的运行，再评估时均因已有运行跳过。其他提前退出分支用替身直接监视是否发生多余查询。请求构造异常仍向上抛出。等待游标含中文，按公共构造器的实际 UTF-8 长度和转义后 ASCII 长度分别核对，请求游标直接核对 ASCII 长度。

本项目虚拟环境执行 §18.5 所列回归，另含原始层文件校验、板块关联、首份行情等待与传感器检查登记等相关用例，合计 186 项通过。测试的默认 DuckDB 临时目录也改指本次工程外临时目录。112 条警告涉及现有 Dagster 预览、测试中使用的弃用接口及 Pydantic 兼容提示。orchestrator 的 `src` 和 `tests` 致命错误检查、本次两个 Python 文件默认 Ruff 检查及差异空白检查通过。未据此判定全仓所有检查通过。

**性能对照。** 比较旧版和本轮实现。按 12 月 3 日至 16 日的 10 个开市日构造临时原始层数据，使用正式生成函数写入临时标准层。每层板块列表 10,969 行，成分 1,095,889 行（前 9 日各 109,589 行、末日 109,588 行）。行情取与模拟列表相同的 10,969 行，特意不引入额外的历史行情举证。正式同期行情有 10,956 行，差异场景单独验证。未复制正式明细。对每个传感器、每种状态和版本各预热一次，再交替执行 6 次，重复两轮，共 2 × 4 × 2 × 6 × 2 = 192 次计时评估，预热另计。

下表时间为中位数，单位毫秒。整轮包含 Dagster 在隔离实例中解析请求的时间。新增耗时按每次实际分区查询与列表校验耗时之和取中位数。SQL 计数为传感器在连接上执行的查询，含交易日历和已有关系检查，不含连接初始化及实例数据库内部语句。

| 目标及状态 | 整轮改前 | 整轮改后 | 新增核对 | DuckDB 语句改前 → 改后 |
| --- | ---: | ---: | ---: | ---: |
| 板块成分，原始层未就绪 | 269.32 | 269.32 | 0 | 24 → 24 |
| 板块成分，列表缺文件 | 281.81 | 292.50 | 0.29 | 25 → 25 |
| 板块成分，列表可用 | 328.65 | 293.28 | 4.22 | 25 → 28 |
| 板块成分，已完成 | 308.69 | 296.44 | 0 | 26 → 26 |
| 板块日线行情，原始层未就绪 | 78.10 | 81.48 | 0 | 42 → 42 |
| 板块日线行情，列表缺文件 | 73.80 | 68.80 | 0.30 | 44 → 44 |
| 板块日线行情，列表可用 | 66.34 | 73.22 | 3.82 | 44 → 47 |
| 板块日线行情，已完成 | 55.72 | 58.58 | 0 | 46 → 46 |

- 列表可用时，每轮额外校验目标日 1 份、1,102 行。分区查询中位数均为 0.24 毫秒，列表校验中位数分别为 3.97、3.57 毫秒，合计最大值分别为 7.78、4.81 毫秒。新增最慢单条 SQL 为标准层列表汇总和重复键检查，3.67 毫秒。原有最慢单条为原始层板块成分汇总，178.04 毫秒。整轮时间受原有扫描波动影响，不能将前后差值当作新增耗时。
- 两版每轮各开关 1 次连接，游标最大 2,267 字节。无超时、无额外提交、未超出 §18.4 的读取预算。可提交时，传感器内有 4 次实例调用，读 10 个本项登记键、两次查询均无运行、查 1 个列表登记键。Dagster 解析请求时另查本项分区 1 次，两版都有，计入完整评估共 5 次。未发布时不走请求解析。隔离实例的查询耗时不代表正式 PostgreSQL。

**独立复验。** 另建临时湖和隔离实例，按 12 月 3 日的先后次序，预放 4 日列表，缺 3 日列表。旧版两个入口都请求 3 日。新版分别在 3 日和 4 日评估均等待 3 日，即使丢失游标也不跳日。由列表传感器正常发出请求，实际运行标准层列表作业后，按 4 日时钟和此前等待游标，行情和成分分别只请求 3 日。隔离执行三个实际作业，每个均产生一项物化，阻断检查通过且绑定本次运行。独立读回列表 1,089 行、行情 1,089 行、成分 109,589 行，日期正确、行数与对应临时原始层相等、两项下游均未出现列表外板块。重复评估转为等待 4 日原始层，没有重复请求 3 日。

另以合成板块验证原标准层核心检查与批量校验。成分含列表外代码、此前已有行情的板块缺报，两种校验均拒绝。首次出现且此前确无行情的板块允许等待，两种校验均通过。独立审计未发现偏离已批设计的事项。未重载、未触发正式运行，真实自动提交、排队时间与次日日报仍按 §18.5 验收。

**正式启动后只读核验（2026-12-16）。** 23:25 正式 DG 重启，工作区加载成功，7 个后台服务心跳正常。标准层板块列表 23:26:00（5103981）、板块日线行情 23:31:08（5104208）、板块成分 23:31:16（5104216）均因最近 10 个开市日文件就绪而跳过。这只验证了无需提交的路径。下个开市日仍需按 §18.5 核对实际请求、物化、检查和次日日报。

<a id="dc-history-review-lld"></a>
## 19. M11.3.2 东方财富板块历史检查复核（2026-12-16，设计已通过）

### 19.1 目标与证据

按[方案 §19](dagster-dc-board-data-onboarding-plan.md#dc-history-review)区分“当时列表尚未交付”和“没有历史检查结果”。本工具仅处理下表 8 项标准层核心检查。日期均在 2026 年。编号分别来自 DG 物化事件和检查执行记录，不能互换。

| 月日 | 东方财富板块数据集 | 原始层物化编号 | 标准层物化编号 | 失败检查执行编号 | 标准层行数 |
| --- | --- | ---: | ---: | ---: | ---: |
| 09-11 | 日线行情 | 7345765 | 7345824 | 1575606 | 1,031 |
| 10-21 | 日线行情 | 7713477 | 7713536 | 1661193 | 1,043 |
| 11-20 | 日线行情 | 8294596 | 8294805 | 1861306 | 1,081 |
| 12-02 | 成分 | 8592726 | 8592754 | 1929554 | 110,668 |
| 12-03 | 成分 | 8599141 | 8599169 | 1930023 | 107,275 |
| 12-03 | 日线行情 | 8599197 | 8599225 | 1930025 | 1,089 |
| 12-07 | 日线行情 | 8632446 | 8632530 | 1938732 | 1,094 |
| 12-09 | 日线行情 | 8647096 | 8647124 | 1939726 | 1,094 |

**只读核验。** 上交所交易日历和 DG 股票交易日分区在本段均为 139 日。按三项东财专属分区和最新物化查询，不按最近若干条全局检查推断。兼顾旧检查自身无分区、目标指向该物化的情况。按检查事件编号取最新，核对 8 项失败与 7 项同日列表的目标物化编号、运行编号、行数，均吻合。8 项失败均只有 `same_day_board_relation_integrity`，样本原因均为 `index_partition_missing`，对应资产、日期和检查名下都没有已登记的无运行检查。

共核对 46 天的 132 份标准层文件。39 天的 117 份合计 3,649,616 行，20,299,483 字节。另 8 份失败目标和 7 份列表合计 231,896 行，1,676,409 字节。逐文件核对实际列顺序和类型、路径与物化行数、非空业务键、重复键、交易日期、身份字段和数值，并用独立集合比较核对关联。成分没有列表外板块，列表没有缺行情的板块。按[标准层写入规则](../../orchestrator/src/orchestrator/defs/assets/dc_board_silver.py)独立还原 8 份原始层的日期、代码、文字和数值，保留重复次数双向比较，差异为零。另核实 7 次列表检查中 12 月的 4 次记录了文件版本，按整数逐项比对一致，其余 3 次没有该字段。物化路径与行数、当前内容核验不能替代缺失的历史摘要。

### 19.2 实现边界

[离线工具](../../orchestrator/src/orchestrator/defs/bootstrap/dc_board_check_reconciliation.py)实现仅供离线使用的预演、按批补记及读回。与现有 bootstrap 工具同目录，使用现有正式实例和湖路径配置，不接入 Definitions、作业、传感器或页面，不新增配置、常驻任务或数据表。正式工具只读已批准的分区和文件。预演和验收仅输出报告，正式补记只写获准的检查事件。清单和报告存入本任务指定的 `/private/tmp` 子目录。预演入口不接受写入事件的参数。模块入口使用 `preview`、`apply`、`verify`，沿用板块成分修复的本机实例身份校验。`preview` 给出两个批次各自的输入摘要。只有 `apply` 接受批次和对应确认摘要，不提供任意日期、资产或跳过检查选项。外部调用者保存标准输出，无进度库。

- [东财初始化工具](../../orchestrator/src/orchestrator/defs/bootstrap/dc_board_events.py)依赖 M7 报告，按全历史物化和最近 20 日检查执行。[板块成分历史修复](../../orchestrator/src/orchestrator/defs/bootstrap/dc_member_history_repair.py)面向文件替换后重建物化及检查。[股票日线下游登记](../../orchestrator/src/orchestrator/defs/bootstrap/stock_daily_downstream_events.py)的登记流程要求发布凭证和新物化归属。三者都不能直接对既有失败物化仅追加复核结果。
- 复用上述下游工具的 `scoped_evidence`，按实际日期与资产组合批量读取最新物化和检查。复用[每日审计取证](../../orchestrator/src/orchestrator/defs/daily_data_audit/evidence.py)的 `occupied_runless_checks` 查询占用，含指向旧物化的记录。与正式写入前已有运行冲突检查同口径，按日期和资产核对排队及运行中的写入任务。
- [每日审计刷新](../../orchestrator/src/orchestrator/defs/daily_data_audit/jobs.py)的常规刷新面向上一开市日。[板块专项刷新](../../orchestrator/src/orchestrator/defs/daily_data_audit/board_summary.py)监听两层列表和原始层板块资金流向，不含这里的检查。成分日更复查从 12 月 15 日开始。本工具不重算旧日报，不触发日更、技术指标修复或最强板块计算。后续另行查看历史数据时，应明确区分当日状态和事后复核。

### 19.3 预演、补记和中断恢复

1. 按表列范围读取三类专属分区、8 项原始层、8 项标准层和 7 项同日标准层列表的物化及检查。逐项列出原失败、已通过、缺物化、缺检查、冲突及待补数量。原始层和同日列表须已有正确绑定的成功检查，标准层的原始层输入指针须对应表中原始层物化。失败原因须与 §19.1 相同。缺结果永不转成待补。
2. 在同一受管 DuckDB 连接中按[质量定义](../../orchestrator/src/orchestrator/defs/asset_guards/dc_board_silver_quality.py)核对单份文件的字段与类型，复用[批量检查](../../orchestrator/src/orchestrator/defs/asset_guards/dc_board_silver_lake_readiness.py)和[关联检查](../../orchestrator/src/orchestrator/defs/asset_guards/dc_board_relations.py)。按资产和日期传精确路径。成分板块须属于当日列表，不要求反向相等。行情允许多出代码。本批预审无行情缺口，用现有 `quote_gap_codes` 确认这一前提，若变化先报告，不自动扩大到全部历史行情查询，也不将正常等待首份行情判成数据错误。用写入方 `_SPECS` 的标准化 SQL 与标准层做双向 `EXCEPT ALL`。本批对账未发现需要去重或过滤的行。若后续产生差额，先核对来源，不自行改变转换规则。
3. 预演时用事件表主键取当前最大编号，连同批次输入计算确认摘要。预演清单记录日期、三项输入的路径、行数、物化及检查编号、已有版本、当前文件版本与 SHA-256、检查规则和结论。文件版本使用[现行函数](../../orchestrator/src/orchestrator/defs/checks/daily_audit_coverage.py)，保留纳秒整数精度。检查和物化已有文件版本的逐项比对，历史缺版本则单列本次实测值。预演与补记间若文件内容、物化或检查归属改变，停止并重新核实。写前核对当前文件版本与清单，发生变化时不得沿用旧结论。
4. 审批后按 12 月 3 日两项、其余六项分批，批前重新核对本批输入、冲突及登记位置。按[现有单分区检查](../../orchestrator/src/orchestrator/defs/checks/dc_board_silver_checks.py)保留原资产、检查名和阻断属性。用 [Dagster 的事件接口](https://dagster.io/docs/api/dagster/external-assets-instance-api)逐项提交 `AssetCheckEvaluation`，使用现有物化的存储编号、运行编号和时间戳作为目标，检查时间为实际复核时间。用 `build_check_metadata` 标注复核、清单摘要、原失败编号、实际文件和行数、同日列表依据。成分附 `audit_file_version`，行情附列表版本 `audit_board_classification_file_version` 和行情覆盖信息。只追加检查，禁止写物化、分区、文件或修改旧记录。
5. 每条发送前响应停止请求。中断或提交结果不明时先读回，续跑必须使用原批准的完整确认信息，禁止重新预演替代原确认。Dagster 的 PostgreSQL 存储先提交事件，再登记检查结果。隔离实例已复现只有事件、没有检查结果时重复发送的问题。补记前只统计预演编号之后、包含该批确认信息的无运行检查事件，与同一确认信息下已正确绑定的结果数比较。两者不同立即停下，不再发送，不自动删除或重建。结果完整时，按目标物化、日期、检查名、原失败编号及输入摘要识别已成功项。原失败仍是最新且位置未占用时才可继续。其他来源已通过时单列并跳过，不认作本工具成果。不同目标、重复占位或无法解释的变化停止。按批准的原批次复核后仅补剩余项，不依赖本地进度推断发送成功，不删事件。

### 19.4 开销

| 范围 | 原始层文件 | 标准层目标 | 同日列表 | 独立文件合计字节 |
| --- | ---: | ---: | ---: | ---: |
| 12 月 3 日两项 | 2 | 2 | 1 | 1,107,814 |
| 其余六天 | 6 | 6 | 6 | 1,875,172 |
| 两批合计 | 8 | 8 | 7 | 2,982,986 |

按本次文件大小计算。全批原始层及标准层目标各 224,375 行，同日列表 7,521 行。预演、两批写前复核合计、独立终验各覆盖一轮 23 份文件，三轮累计 8,948,958 字节的文件规模。每次续跑另计对应批次一轮。摘要顺序读取每份文件一次，列类型核对读取文件头尾信息，质量聚合、板块关系和两层差集各按所需列查询。表中数字不代表实际磁盘流量。只读核验中逐份标准层查询与关联比较约 0.88 秒，8 项两层比较约 0.15 秒，均未计进程启动和 DG 查询，不能作为正式执行时限。

每批输入证据按实际组合做两次集合查询，另一次查询无运行检查占用。一次最多读回 23 条物化、23 条对应检查及 8 个占用键。另按三个专属分区集合各核对一次，写前查一次活动运行。每次复核另用一次查询按编号核对原失败。预演多一次最大编号查询，每批写前多一次预演之后同一确认信息的事件计数，不按分区查全量历史。写前复查一次目标事件和占用，写后按批再读物化、最新检查和原失败。第二批写前在同批事件读取中额外核对首批两项已补记，仍不超过 23 个资产分区。首批另核对 5 份文件的版本和摘要，增加 1,107,814 字节的摘要输入。终验另对 417 项做集合统计。续跑按所属批次重复上述检查。最多写 2 加 6 条，无网络取数、无持续日更开销。正式耗时、查询计数和中断续跑耗时在隔离验证和正式预演分别记录。

### 19.5 隔离验证和验收

- [隔离回归](../../orchestrator/tests/test_dc_board_check_reconciliation.py)使用临时湖及隔离实例，按真实生产者字段和 §19.1 还原先缺列表、后到列表及同日两种检查失败。用独立字面预期核对原始层与标准层转换、目标三项绑定信息和读回结果。首批同日两项须能分别绑定，原失败及原物化保留。
- 反例包含缺检查、旧物化已占用、指向其他物化、原始层指针不符、另有失败规则、同样行数但字段改变、同批后续文件类型错误、重复键、列表外成分和版本变化。正常的行情额外板块、历史列表缺版本但通过本次复核、已有成功均应按各自口径处理。无行情缺口时不查询前序行情。验证预演写入为零、发送前后中断、部分成功续跑、并发变更和再次运行零新增。
- 通过独立查询从检查事件反查物化和原失败，核对文件摘要及双向差异、原运行状态、登记数量与每日审计取证。前两项通过后才能进入其余六项。最终对照方案 §19.2 核对状态分布，不能用当前文件合格代替检查已登记。实际批准前不执行正式补记。
- **设计独立复核。** 已从历史登记、当前生产者、文件合同和每日审计消费者反向核对。117 项没有现存检查结果，不能并入本工具。未来最强板块历史计算如需使用这 39 天，须在其自身方案中明确逐日复核及输入版本记录，不能直接假定通过。设计时只做静态核对和有界只读核验。获批后的结果见 §19.6。

<a id="dc-history-review-isolated"></a>
### 19.6 开发、隔离验证与独立复核（2026-12-17）

本项目虚拟环境在工程外临时目录运行 8 份测试文件，含本工具 10 项及原有板块初始化事件、文件检查、写入、行情覆盖、提交顺序和历史成分修复回归，共 128 项通过。423 条警告主要为 Dagster 预览、弃用接口及 Pydantic 兼容提示。全项目 `src` 和 `tests` 的 Ruff 致命错误检查、两个新增 Python 文件的默认检查与格式检查通过。

**验证范围。** 在本地临时 Dagster 实例中用真实分区、输入事件指针和现有标准层成分、日线行情核心检查生成“列表晚到”失败。原始层及列表发布使用测试资产，价格、代码和名称为合成数据。按 §19.1 的行数生成 23 份文件共 2,311,499 字节。原始层与标准层目标各 224,375 行，列表 7,521 行。未请求源站，未读正式湖做测试。实际存储为临时 SQLite，不代表正式 PostgreSQL 的耗时。

| 单次隔离测量 | 耗时（秒） | 事件索引连接读查询数 | 新增检查 |
| --- | ---: | ---: | ---: |
| 全批预演 | 0.1978 | 8 | 0 |
| 12 月 3 日两项 | 0.1537 | 15 | 2 |
| 其余六项 | 0.2100 | 15 | 6 |
| 全批验收 | 0.2117 | 8 | 0 |
| 再执行其余六项 | 0.1941 | 15 | 0 |

测量从各阶段函数进入到返回，不含解释器与隔离实例启动、构造输入、生成原失败。查询数由 `index_connection` 的 SQL 监听统计，只计 SELECT 和 WITH，不含独立的运行库查询、写入和 DuckDB 查询。预演或验收为最大编号、物化与检查两次、占用、原失败、三类分区，合计 8 次。补记时不重新取最大编号，另加写前四次核对、一次事件计数和写后三次读回，共 15 次。没有连接前序行情历史。另用成分 1 行、行情 2 行、列表 1 行的小样本模拟第一条提交后中断，按原确认信息续跑 0.0553 秒，只补第二项。以上均为本次实测，不作为运行时限。

**中断验证。** 最初只读检查执行表。按当前 Dagster 的 PostgreSQL 和 SQLite 存储代码，事件提交和检查结果登记分两步。在隔离实例中让第二步中断，直接查询得到 1 条事件、0 条检查结果。修复前重复执行会再次发送，反例失败。现按 §19.3 把预演时的事件编号纳入批准信息，发送前对照该批事件数与已绑定的结果数。原反例现在停止，无新增。两步均完成再中断时跳过已成功项。续跑须保留原批准信息，若丢失或不一致先核实，不用新的预演结果覆盖疑点。

**独立复核。** 另用只读 SQL 联结隔离实例的事件、最新检查、目标物化及原失败，逐项核对资产、检查名、日期、物化编号、目标运行、原失败编号和事件正文。7 个日期新增 8 条相互独立的成功检查，保留 6 条日线行情和 2 条成分失败。首批另核对目标时间及每日审计需要的成分版本、列表版本。覆盖缺物化、缺检查、错误目标、占用、外部通过、同样行数但内容不同、后续文件类型错误、重复键、列表外成分、额外行情、缺版本、输入更换与写入冲突。原事件、其他日期和日更均不由本工具修改。

本阶段授权止于开发和隔离验证。正式环境最新状态及文件须另做只读预演，保存两批确认信息。首批补记、其余补记及按 §19.1 全段独立验收尚未执行。

<a id="dc-history-review-formal-lld"></a>
### 19.7 正式预演及分批验收（2026-12-17）

目标是纠正 §19.1 的 8 条检查状态，保持物化、文件、既有失败及历史日报不变。采用 `ffdfd76ff` 的离线入口，沿用 §19.2 至 §19.5 的范围、开销、恢复及验收要求。复核前 DG 工作区已加载，7 项后台服务心跳正常。未发现相关东财作业运行或排队。

正式预演在只读数据库连接上耗时 0.676 秒。23 份文件合计 2,982,986 字节，原始层和标准层目标各 224,375 行，同日列表 7,521 行。八项物化、失败编号与 §19.1 逐项吻合，8 项待补，已通过、缺物化、缺检查、登记冲突均为零。预演起始事件编号 `9063461`，报告 SHA-256 为 `aab33ca409868f6e4ba444077c6cea980b005244d43c743e6c0521b502802674`。两批确认信息来自该次预演。

工作目录为 `/Users/congming/github/goldenshare/lake_console/orchestrator`。目标 `DAGSTER_HOME` 为 `/Users/congming/.goldenshare/dagster_home`，实例适配器核实既有本机存储身份并禁止自动建表。命令按批准阶段分别执行，临时目录仅存本次报告。首批通过工具读回和独立核验后才可执行第二批。

```bash
PGOPTIONS=-cdefault_transaction_read_only=on .venv/bin/python3 -B -m orchestrator.defs.bootstrap.dc_board_check_reconciliation --storage postgresql://congming@localhost:5432/goldenshare_dagster preview > /private/tmp/gs-dc-checks-m1132.ScO7HL3M/preview.json
.venv/bin/python3 -B -m orchestrator.defs.bootstrap.dc_board_check_reconciliation --storage postgresql://congming@localhost:5432/goldenshare_dagster apply --batch pilot --confirm 9063461-efab94315f79737be7a090f59167a41f2b0a545c0d0501d34ecd277ae09f9bba > /private/tmp/gs-dc-checks-m1132.ScO7HL3M/pilot.json
.venv/bin/python3 -B -m orchestrator.defs.bootstrap.dc_board_check_reconciliation --storage postgresql://congming@localhost:5432/goldenshare_dagster apply --batch remaining --confirm 9063461-b75cbd92de16d5d1d2deaf37e25efdc62554d739a6ed4d840889731a5beef3a9 > /private/tmp/gs-dc-checks-m1132.ScO7HL3M/remaining.json
PGOPTIONS=-cdefault_transaction_read_only=on .venv/bin/python3 -B -m orchestrator.defs.bootstrap.dc_board_check_reconciliation --storage postgresql://congming@localhost:5432/goldenshare_dagster verify > /private/tmp/gs-dc-checks-m1132.ScO7HL3M/verify.json
```

两批均在提交前核对活动作业、物化、检查占用和文件。按 §19.3 发生中断只使用原批确认信息，已完整登记则跳过，状态不明立即停止，禁止删事件或用新预演覆盖原批准。首批独立核对新检查的绑定及文件版本。终验复核全部 23 份文件，比对预演清单，并按原 139 天统计最新检查、分区和物化。正式验收以实际新增事件和绑定为准，不启动调度或刷新旧日报。

<a id="dc-history-review-accepted"></a>
### 19.8 正式补记与独立验收（2026-12-20）

在正式 DG 只追加 §19.1 确认的 8 项检查。执行前重验 §19.7 的预演报告摘要、23 份文件版本和原失败编号，均未变化。使用原批准的两批确认信息，未重新生成预演。离线入口与 `ffdfd76ff` 一致。以下耗时为工具报告的单次实测，含连接、批量复核及相应操作，不含进程启动和另行独立查询。

| 步骤 | 复核文件数 | 文件合计字节 | 标准层目标行数 | 新增检查 | 耗时（秒） |
| --- | ---: | ---: | ---: | ---: | ---: |
| 12 月 3 日首批 | 5 | 1,107,814 | 108,364 | 2 | 0.585 |
| 其余六天 | 18 | 1,875,172 | 116,011 | 6 | 0.673 |
| 全批只读终验 | 23 | 2,982,986 | 224,375 | 0 | 0.417 |

**首批验收。** 先从数据库独立关联两条新检查、原失败、运行和目标物化，另对 5 份文件逐份重算 SHA-256、比对版本和预演清单。首次查询将 Python 属性 `passed` 当成事件存储字段，成功标记读为空。核实本机 Dagster 序列化定义和两条实际事件正文后改用 `success`，重查所有条件均通过，未重复写入。此时两个批次分别查到 2、0 条事件，随后才执行第二批。

| 交易日 | 东方财富标准层数据集 | 原物化编号 | 原失败检查执行编号 | 新检查执行编号 | 新检查事件编号 |
| --- | --- | ---: | ---: | ---: | ---: |
| 2026-12-03 | 板块成分 | 8599169 | 1930023 | 2156267 | 9105322 |
| 2026-12-03 | 板块日线行情 | 8599225 | 1930025 | 2156268 | 9105323 |
| 2026-09-11 | 板块日线行情 | 7345824 | 1575606 | 2156269 | 9105324 |
| 2026-10-21 | 板块日线行情 | 7713536 | 1661193 | 2156270 | 9105325 |
| 2026-11-20 | 板块日线行情 | 8294805 | 1861306 | 2156271 | 9105326 |
| 2026-12-02 | 板块成分 | 8592754 | 1929554 | 2156272 | 9105327 |
| 2026-12-07 | 板块日线行情 | 8632530 | 1938732 | 2156273 | 9105328 |
| 2026-12-09 | 板块日线行情 | 8647124 | 1939726 | 2156274 | 9105329 |

**全批验收。** 只读终验重新核对两层数据与同日列表，8 项均已完成，待补为零。独立复算 23 份文件的摘要及版本，均与预演相同。数据库按两批确认信息分别查到 2 和 6 条新事件。逐条核实事件正文与检查执行记录一致，资产、分区、检查名、阻断属性、目标物化编号、原运行编号与时间戳、上游引用、行数、文件摘要、成分版本或行情所用列表版本均匹配。原 8 条失败记录和事件仍在，原运行仍为失败，最新绑定检查均为成功。

**原范围对账。** 2026-05-27 至 12-16 的 139 天内，三项资产各有 139 个已登记分区和最新物化。按资产、日期排序，比对操作前后分区和物化编号集合摘要，再排除本次 8 项比对其余 409 项的最新检查编号和状态摘要，均未变化。最新检查从 292 项通过、8 项失败、117 项缺结果变为 300 项通过、0 项失败、117 项缺结果。三项全部通过的日期由 93 天增至 100 天。没有对缺记录日期补记，也未重算或改写历史日报。结论仅适用于本次范围和当前文件，不证明源站历史成分无漏报。

<a id="dc-member-resume-20261223"></a>
## 20. 东方财富板块成分整日恢复和续采（2026-12-23，设计与执行范围已确认）

### 20.1 正式补齐与验证

管理员授权真实测速、补齐 2026-12-21、22 及修复验收。正式目录和 instance 同 §17。先用两个日期的 Raw 目录计数，核对两层目录、行情、检查及在途运行。按类型各抽一个板块（行业、概念、地域），每天最多三次真实资源单页请求。另用 MCP 对一个当日板块核实默认、显式四列和关键身份三列，MCP 无分页参数，不用它测 DG 耗时。沿用 §4 源合同，DG 指定 trade_date、ts_code、limit=5000、offset=0 和四列。只统计响应时间、板块、日期、行数与键异常。以当日样本平均耗时乘应采板块数判别是否明显超过 600 秒，仅作是否先修复的参考，不能证明全日可用。

目标为同日目录全部代码，正式采集沿用 §17.1 现取来源证明、自动证明等待、采集首末复核和差异板块复取。21 日只手动发起原 Raw 作业一次，不复用旧证明或旧运行身份。22 日及两天 Silver 均优先用正常传感器，已有运行不重复；若补采发生新的超时，查现状再按本节修复恢复，不循环重试。手工正式提交只用原 launchRun 对应分区，明确手工身份。每次前置证明观察最多 16 次请求，正常每日期一次观察和一次作业至多 16+1,200 次，第二次稳定观察另记，单日独立复查按 §16 至多 112 次。Prod 观察每次同日三条只读查询，另在成分比对读同日成分键。采集、自动传感器观察、测速与复查分别报实耗。正式文件仍为两层各日各一份。失败后先复核实际文件、运行、物化、检查、源证据。发现冲突、版本变化、确定性错误停止，不伪造事件、不替换已发布文件。

对 21、22 日逐日读回新版物化和绑定核心检查。按 §17 转换规则对当日两层四列双向比较，核对目录、合法空板块、日期和唯一键。先后取 18→21、21→22 成分版本，复用 dc_member_review.review_inputs、silver_dc_member_review_job 及日报合并路径。刷新 sensor 只自动处理前一交易日，历史缺项显式按业务日及版本补齐，不重复同版作业。日报只刷新有关两行和成分复查，核对其他行未受影响及告警选择，不补发消息。按 22、23 日分别查询面向上个交易日的板块两融榜。业务验收最多比较四份目标文件，两份目录、两天两融查询及 §16 两次五文件本地复查；单次复查 600 秒，榜单每次原 5 秒，真实开销按运行记录回填。

### 20.2 采集、恢复和写入

原 defs/assets/dc_board_raw.py 取同日 raw_dc_index 的代码。defs/assets/dc_board.py 的 write_dc_member_partition 现在等整个 execute 结束才处理，超时后 rows_by_code 随进程丢失。保留同一 BoundedCodePageRequestSession 的串行请求、0.13 秒最小间隔、每页最多三次网络重试与 1/2/4 秒退避。按单个代码执行至末页，完成后校验板块、日期、主键和字段，连同合法空结果、页数、请求和重试计数、时间、目录及原来源证明概要、摘要写入 data_lake_staging 下 dc_member 的交易日及运行目录。逐板块持久化进度，未完成整板从该板第一页重取。启动仅从明确的上一运行恢复，不查找其他同日暂存结果。进程意外退出、手动取消只准人工核对后指明失败运行恢复，不能凭旧游标自动执行。已有目标或版本不同停止。失败中断不记作空板块。为防中断漏计，未完成的请求也占用额度。

首轮与差异定点复取共享会话，按阶段分开保存和恢复，全部完成才以原规则比较，保留原 Prod 双向差异、定点稳定性、整天非空、最终来源核对和候选校验，再由唯一 writer 原子提升整日文件。来源证明比较日期、目标、版本、Prod、源目录和行情摘要、覆盖证据、目录代码与文件身份，忽略观察时刻。不能仅凭目录证明成分未变。传感器不读成分明细。定期在运行日志显示阶段、板块、已完成/剩余、累计请求/重试、耗时、失败原因及进度，无法可靠估算时注明。正式文件、schema、检查、Silver 作业不变。

### 20.3 预算、调度及反例

按 21 日速度推算 1,102×600/301≈2,197 秒，相当于向上取整 4 个 600 秒执行段。将此作为本轮的自动续采上限（首次加三次有进展续采），用实际测速及隔离回放复核。不是完成时间承诺。网络失败仍至多三次自动尝试，独立冷却 600、1,800 秒，故两种合计至多 1+3+2=6 次运行，原查询最多 20 条历史。所有续采累计不超过 1,200 次作业内请求，含每次首末来源检查、分页、定点复取和重试，最后核对预留 16 次。每次提交前的来源观察单独计数如 §20.1。无进展、额度不足、未知失败、错误键/字段、取消或检查失败停止。额外读写只涉及目标日，按已完成的板块数及其行数增长。每个阶段只请求尚未完成的板块，恢复时逐条校验和复制上一运行的完整记录到新运行，不扫描其他日期，重放与末次检查共用现有当日数据范围。实际暂存空间、重放耗时及支持规模按隔离回放记录。

仅该 Raw 将有明确阶段、已完成工作、剩余额度的时间用尽单独记录在 STEP_FAILURE。dc_board_run_recovery.py 结合前次自动身份、失败事实和分区判断。沿用原作业、原传感器、原重新观察和执行前再次验证。身份增加独立续采序号，原 attempt 只计算网络失败，前次必须为紧邻的同日失败运行。复用 build_repair_attempt_run_key 的 attempt_scope 区分续采序号，不从键解析参数。旧失败没有新凭证则不自动恢复。回归覆盖正常单段、21 日速度、断页、断进程、空板块、重复启动、跨日、定点复核、总预算、源变化、错误日期、重复键、取消、错误身份和无进展。验证仅在隔离环境注入异常。正式验收用真实补齐和后续自然运行，不制造线上故障。

### 20.4 21 日检查单独执行

21 日物化 9171600 成功，检查进程导入 request_failure_facts 的模块名写错，已改为 dc_board_failures。正式 executionPlanOrError 预览同一 raw_tushare_dc_member_update_job 的 assetSelection 为空、assetCheckSelection 指定 raw_tushare_dc_member_core_check，唯一执行步 raw_tushare_dc_member_raw_tushare_dc_member_core_check。核对无检查交付且文件与原产出一致后按 §20.1 提交一次该选择，空配置，分区 2026-12-21。只读目标日原文件和原检查依赖，写 DG 检查记录，无新增物化或外部请求。中断读回原物化编号、检查绑定和文件摘要，只有同版通过才验收。

### 20.5 预算边界与实现细节

run_contracts/dc_board.py 中 DC_INDEX_TYPES 有三类，dc_board_source_probe 的目录按类型取、日线整日取，实测首次成功观察为 4 次。传感器检查失败记录和写入方判断有无续采额度时使用同一公式，已计请求 + 3 + 1 + 未完成板块数 + 16 ≤ 1,200。恰好相等可以续采。若仅剩最终核对，允许首轮和定点复取已全部完成，采集请求余额为 0 时不再请求成分。首轮剩余板块不包含还不能确定的差异复取，实际确定差异板块后仍检查剩余额度。每段计时含读取上一运行的完整记录，末次观察期间仅时间用尽、无失败对象且本段有进展，按最终核对阶段处理。来源有变化、额度耗尽或失败原因混杂均不得据此自动续采。

逐板块记录按交易日、运行编号存放为 dc_member/<交易日>/<运行编号>.jsonl。前一运行编号和摘要由原生失败事件关联，人工恢复用 resume_from_run_id 仅允许该日最近失败或取消且无其他活动运行。检查前缀时逐条计算摘要并复核目标、来源、目录文件摘要和列表。明确人工恢复意外中断时只能丢弃末尾尚未写完的单条记录。每次请求先持久化计费记录，来源观察先预留本次最多请求数再按实际结算。阶段内第一个完成板块、每跨越一个整数百分比与失败时写进度，完整记录仍逐板块保存。

<a id="dc-member-recovery-accepted-20261223"></a>
### 20.6 2026-12-23 正式结果与隔离验证

**测速与选择。** 21、22 日目录分别各有 31 个地域、576 个概念、495 个行业板块。MCP 对 21 日 BK0420.DC 三次只读核实，三种字段组合返回相同的 14 个成分代码。正式资源测速用六个请求，每次一页，按地域 BK0145.DC、概念 BK0425.DC、行业 BK0420.DC 排列，两日均为 447、73、14 行。21 日分别 0.2654、0.2126、0.2584 秒，22 日分别 0.1927、0.0752、0.1453 秒。按三个样本的算术平均值乘以 1,102 个板块，首轮估算为 270.5、151.8 秒，未计重试、限速等待和其他步骤。选择先用现有作业。21 日人工、22 日传感器的提交前来源核对各 4 次请求，不计入作业内次数。

**正式执行。** 21 日旧失败 83eeb67f-7300-4ca8-8d73-31597df9f859 无可续文件。以下两次 Raw 采集均在新续采流程接入之前完成，每日 1,111 次请求，含 1,102 个板块各一页、首末来源各 4 页、重试 1 次。最终空板块、失败、生产库成分键双向差异均为 0，没有触发差异复取。源站短时变慢与原 600 秒超时相符，无法据此确定源站内部原因。

| 日期 | 层 | 物化编号 | 物化运行 | 绑定检查记录编号 | 行数 | 写入方计时 |
| --- | --- | --- | --- | --- | ---: | ---: |
| 12-21 | Raw | 9171600 | 9e333888-9f0e-4a04-8931-ee76be810af3 | 2175979 | 111,365 | 244.244 秒 |
| 12-21 | Silver | 9171644 | 4ec79dc5-92c5-4d51-ba03-95362987505d | 2175980 | 111,365 | 70.977 毫秒 |
| 12-22 | Raw | 9171673 | 80dac483-7eaa-4c9d-b451-0c76242dd153 | 2175981 | 111,458 | 230.772 秒 |
| 12-22 | Silver | 9171733 | 0c1ba4f6-7f4c-4e72-96e2-e618c7ca10b8 | 2175982 | 111,458 | 50.929 毫秒 |

21 日 Raw 物化运行最终状态 FAILURE。写入后启动检查进程时加载到开发中的模块，因错误导入失败。修正导入后仅运行检查 30a331b1-90d2-48b8-9af3-c88327de9ed1，状态 SUCCESS，指向 9171600 及原运行，Raw 文件 SHA-256 仍为 10679f4962f2caab8df6bc2200d40f8ec70163d68b428d7d9c5661d4e065876a。其余三项作业由传感器提交，均 SUCCESS。四项检查已逐一读回目标物化编号和运行编号，均匹配且通过。实读每个文件的不同板块数均为 1,102，目录双向差异、重复成分键、日期异常均为 0。对交易日、板块代码、成分代码、成分名称按 §17 转换后逐日 EXCEPT ALL 双向均为 0。

**复查、日报与消费者。** 18→21 和 21→22 的独立复查分别为 7fb42092-0bcc-457c-ab7d-b649c41ec660（3.36 秒）、e2bc73eb-1ea5-4347-acd5-b3176e7ac454（3.41 秒）。两日均为 checked，疑点 0、未解决 0、追加源请求 0。日报 85c86093-2193-4ebc-b11d-deb609cb28a7（3.47 秒）、289b75d9-60ee-4c5c-833c-a769019bbad4（5.20 秒）已读取对应版本。分别与旧版逐行比较，各 180 行，仅东方财富板块成分两行变化，均为 updated、complete。按原提醒程序 _asset_findings 判为 recovered，剩余告警为同花顺板块成分两层逾期。未主动发送提醒，未核实飞书客户端收件状态。

财势 DataAuditReader 从正式 DG 取回上述两份日报，读取分别约 0.121、0.038 秒。通过正式 Lake 和现行 query_sector_margin，按 22、23 日查询上个交易日，实际日期分别为 21、22 日，均为 ready，耗时约 0.640、0.075 秒。行业与概念的融资买入、融券卖出各 10 条。验证范围为读取服务和查询层，未做浏览器截图。

**修复验证。** CodeGraph 的 codegraph_explore 与实际调用核对覆盖 Raw、核心检查、自动恢复、Silver、日报及两融读取。无新增作业、传感器、表或文件列。tests/test_dc_member_resume.py 在隔离 DG instance 经过正式资产函数、真实本地目录、运行配置、失败事件、下一次身份校验、写入和原子提升。源接口及生产库由替身提供，未在线上制造超时。慢速回放用 1,102 个板块，每个 101 行、前 63 个各多一行，共 111,365 行模拟成分。每次模拟 1.995 秒，第 301 个完成后超过 600 秒，三次剩余 801、500、199 个，最后一段交付。取成分 1,102 次，无重复，含四次首核和一次末核共 1,122 次请求。一次隔离实测四份记录共 28,232,198 字节，四段墙钟合计 21.47 秒，末段含读取、核对及发布 20.99 秒。该时间不含真实网络等待，不代表线上上限。tests/test_dc_board_run_recovery.py 检查续采序号、网络冷却、次数、重放与失败凭证。两文件与原始层、标准层、来源、请求、配置、运行键和日报相关测试共 359 项和 35 项子测试通过。隔离 Definitions 加载及 E9、F63、F7、F82 检查通过。

**其他检查和上线范围。** 单独执行 test_run_contract_static_gates.py，107 项及 5 项子测试通过，6 项失败均落在原有每日涨跌停名单、每日涨跌停价格、股票连续涨停的检查、历史工具及传感器。对应文件和测试相对 e75eceda9 没有变动。全规则 Ruff 在 run_contracts/configs.py 的旧代码仍有 4 条 DTZ007、7 条 TRY004，与同一提交逐条核对一致。本次未改这些逻辑。财势再次读回的两日状态均为 ready。2026-12-23 21:30 正式 DG 的 runConfigSchemaOrError 仍只列出原有配置，隔离加载已能看到 resume_from_run_id。尚未重载正式代码位置，不能把本次原作业数据恢复算作新传感器上线验收。

<a id="dc-member-reload-accepted-20261223"></a>
### 20.7 代码重载及自然调度验收（2026-12-23 夜间）

管理员已重载 DG。正式 orchestrator 的配置查询可见 resume_from_run_id、continuation 和 checkpoint_digest，原始层与标准层传感器均为 RUNNING。12 月 23 日 21:34:48 原始层传感器提交 99a8124f-1c42-4b76-9491-524a27837017，21:44:36 标准层传感器提交 4f20d953-e584-43cd-8442-cb2689ef48df，均 SUCCESS，耗时分别为 259.47 秒和 6.18 秒。两项核心检查通过，各自绑定物化 9171959 与 9172087。

读取当天原始层运行的 10,933,595 字节进度文件，逐条摘要校验通过，首条目录文件摘要与当日 Raw 板块目录匹配，1,102 个目录代码对应 1,102 个不同板块的完成记录，合计 111,414 行。采集请求记录 1,103 次含 1 次重试，另有首末来源检查共 8 次，累计 1,111 次。实际运行日志显示 1,102/1,102 和 100% 完成。21、22、23 日逐日复核，成分组合键分别为 111,365、111,458、111,414 个，均等于对应行数，日期错误、目录双向差异、规范化后原始层和标准层四列双向差异均为零。21、22 日原物化和日报仍为通过。以上核实正常采集、进度落盘和发布。实际作业一次完成，未在线上制造失败或重复运行，跨运行续采的证据见 §20.6。


## 2026-12-25 数据盘重挂载后的版本核验

东方财富板块分类、行情和成分复查沿用正式发布与检查绑定。卷身份保持稳定，复查版本不能因重新挂载而改变。适用[统一方案](dagster-lake-file-version-plan-v1.md)和[文件版本 LLD](dagster-lake-file-version-low-level-design-v1.md)，仅覆盖本处跨运行的设备号判定。历史执行结果不变。

<a id="dc-member-volume-review"></a>

## 21. 2026-12-26 旧文件的复查证据

### 21.1 版本与影响范围

沿用 §16。CodeGraph 的 explore、callers、impact 和源代码对应到 dc_member_review.review_inputs、review_dc_member、dc_member_refresh 的派发与合并、jobs.py、财势 DataAuditReader 和 test_daily_data_audit_dc_member。原 _verify_files 比较的是已发布版本与当前版本，卷标识切换会把同一文件判成换版。传感器和日报继续一次批读 6 对资产分区和 11 项检查，只按原先的 5 份历史版本计算 review_version。只有独立作业持有该批已绑定的发布证据并核对磁盘文件，在首次筛选前完成核验。保留原 input_versions，筛选前和输出前用本次实际文件身份比对。禁止改写原事件、复查标识、检查、业务文件、前端字段、报警口径及调度。

### 21.2 在原始证据上核验

1. 在 daily_data_audit/dc_member_review.py 与同目录的 dc_member_files.py 中复用 lake_file_version。版本完全一致不额外取证。只允许 legacy_candidate 判断确属旧设备号且文件编号、大小、两项时间一致的文件补证。新卷不同、缺文件、替换或变更不能放行。文件有物理摘要时使用 matches_file，摘要失败不得改走内容推断。股票日线复用 verified_stock_version 的原运行及 promoted 回执。当前和上日成分已有历史修复摘要时也走物理核对。
2. 对无物理摘要的旧日更成分，沿用当日 Raw 证据，必要时一次批取上日 Raw 成分和当日 Raw 板块分类及其各自一项核心检查，只取需要的分区。核对实际 Silver 输入事件编号与已通过检查的 Raw 发布。按 assets/dc_board._dc_member_rows_fingerprint 与 run_contracts/dc_board.DC_MEMBER_FIELDS 顺序，将标准层日期恢复为 YYYYMMDD，按交易日、板块代码、股票代码、名称排序，用 DuckDB 对紧凑 JSON 求 SHA-256，和原始层发布时记录的 tushare_source_fingerprint 对账。只把摘要带回 Python。无法还原或证据不足拒绝。它仅证明复查使用的所有字段内容，不冒充物理摘要。
3. 旧分类使用 dc_index_review 已有读取方法，按原合同将 Raw 板块分类和板块日线恢复为联合来源摘要，对应原始分类发布。仅有分类代码与名称无法判断复查用到的 up_num、down_num、leading_code。按 dc_board_silver 的正式规范化、占位过滤和去重 SQL，双向 EXCEPT ALL 核对分类全部 13 列，不能只比行数。读取原始文件前后核对身份。保持 §16 的五份业务输入和实际筛选规则。
4. 任一项失败在回源前停止。读取期间发现变化使本轮复查无效。失败、取消或中断保留历史，同版本不自动重试。经批准重做时自本步骤开头重新核对，不能沿用中断时的临时证明。新发布仍写卷 UUID。

### 21.3 开销与验收

正常路径保持 §16 的事件查询、五文件筛选与请求上限。旧文件的补证仅在作业内发生，可增加一批最多两对 Raw 发布和对应检查、一次股票日线生产运行查询和一份回执。五份输入各自至多补核一次，分类另读取当日 Raw 分类和板块日线，原始分类先用于联合摘要再用于投影。无全历史扫描。25 日只读实测，24、25 日两份成分各 111,580、111,708 行，约 0.056、0.047 秒，完整内容摘要均命中。25 日两份 Raw 各 1,102 行，54,675 与 61,693 字节，联合摘要及分类双向对账约 0.046 秒，两个方向差异均 0。仅为这次本地计算实测，不含排队、数据库查询和下载。重做按同一范围重算，正式终验按原运行输出、摘要与日报读回，不再下载。原 §16 复查作业仍在 600 秒后停止发新请求，含重试最多 112 次，不为补证增加额度。

以 tests/test_daily_data_audit_dc_member.py 等隔离用例验证正常五文件路径、旧设备号同版、原始层指针错误、缺检查、原始摘要错误、相同键但业务字段或数量改变、换卷、文件替换、取证或回源中途变化。用原生产者的源摘要和独立小样本核对 SQL，临时实例和临时文件不访问正式资源。静态检查与真实只读对账和正式任务分别报告。

### 21.4 隔离验证与只读核对

改动前，临时实例中相同发布与检查在模拟重挂载后复现“复查文件与已检查版本不一致 index”。最初夹具中 DuckDB 的 name 别名缺少 AS，已更正后才进行上述复现。改动后完整复查通过，原复查标识和输入版本保持不变，未请求真实接口。模拟不同卷、故意改动成分名称、指向其他发布、上游检查未通过、缺少回执、物理摘要错误、分类涨跌家数或领涨股变化、重复行、核验和回源期间文件变化均不能借旧版本通过。

本机现有项目环境使用临时 Lake、DuckDB、Dagster 实例和替代下载，运行 test_daily_data_audit_dc_member.py、test_daily_data_audit_dc_index.py、test_lake_file_version.py 及 test_daily_data_audit_evidence.py 的 test_dc_coverage_after_device_change_requires_original_publication，最终一次 71 项通过，用时 28.57 秒。先前子集不重复计数。Ruff 全工程致命项及改动文件默认规则通过。没有新增资产、作业、检查、传感器、资源、分区或数据路径。

另用只读 SQL 统计 25 日正式数据，1,102 个板块中疑点 0、本地涨跌数超过公布值 0。昨日涨停对照板块与 24 日封板各 65 只，双向差集均为 0。按第 16 节预计无须回源，正式结论仍由作业重新核实。未重载、未启动正式复查时，旧失败结果继续保留。

<a id="dc-review-accepted-20261225"></a>

### 21.5 2026-12-26 正式复查

重载后仅重做 25 日原失败版本。09:09:08 复查运行 `2a9555a5-66a7-414d-bb16-e2f52cd0d905` 通过，耗时 3.01 秒。复查标识与[正式命令](dagster-lake-file-version-low-level-design-v1.md#dc-review-retry)一致，五份输入版本与执行前逐项相同。原失败运行 `ad388093-196b-4e52-b68b-028c86ca68ab` 保留。

结果为 `checked`。疑点、本地超出、计划回查、实际请求、重试、已回源比较、失败、未开始、变化、未解决均为 0。昨日涨停对照可用，双方差异均为 0。未重新采集或改写东方财富板块成分。09:09:29 的[自动日报](dagster-lake-file-version-low-level-design-v1.md#dec25-deliveries)引用本次复查运行，除日报观察时间外，原复查结果逐项一致。财势公开的复查时间、状态、原因、计数和对照结果均与该日报一致。
