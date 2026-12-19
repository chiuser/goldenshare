# Dagster Adj Factor 资产设计

> 2026-12-19 [股票复权因子日更自动补齐](#adj-daily-completion)已在正式 DG 加载。[重载后首次自然评估](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-reload-20261219)确认数据齐备时不会重复提交。真实缺股时的自动补齐仍待观察。其他模块的全局静态检查既有失败见[详细设计第 32 节](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-daily-completion-lld)。

> 2026-12-14 [T+14 之后的历史复查 §19.8](#adj-revision-older-plan)步骤 1 至 4 的开发、隔离验收及性能验证已完成。首批只查 2026 年 11 月。管理员已确认按条件启用，待核实 12 月 15 至 18 日的实际运行。当前运行仍按 §19.7 执行。

> 2026-12-14 [首次正式交接 §19.7](#adj-revision-live-20261214)已完成，未结 0 项。定时复查已开启，首次自动触发预计为北京时间 12 月 15 日 00:14，届时按实际回执验收。

> 2026-12-13 [第一步 §18.4](#adj-revision-published-20261213)已发布并验收通过，17 个交易日无未结事项。[第二步 §19.4](#adj-revision-development-plan-20261213)的常规复查、改值和复验已通过隔离验证，尚未启用。[跨日跟踪和恢复 §19.5](#adj-revision-tracking-plan-20261213)中的步骤 1 至 5 已通过隔离验收，尚未启用。[§19.6](#adj-revision-report-stage) 的日报生成、刷新、本机 Wealth 展示及飞书提醒已通过隔离验收，未部署。

> 2026-11-25 股票复权因子历史重刷已正式发布并完成读回，覆盖 2014-01-02 至 2026-11-24 的 3,134 个交易日。Raw 和 Silver 各替换 3,133 份文件，阻塞日期为 0。执行口径见 [§16](#adj-factor-history-refresh-plan-20261125)，结果见 [§16.6](#adj-factor-history-refresh-published-20261125)。

> 2026-10-29 专项已完成。九个旧日仅补 301139.SZ 的九条记录，28 日 Silver 更新为 5,580 行，10 次原作业成功、40 项原检查通过。§15 和[修复 LLD §25](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-factor-retired-retention-20261028)保留该批次及随后分钟链收尾证据。

> 2026-10-13决定及迁移（历史）：当时Raw保留源全集，Silver仅保留当前上市CNY股票，并完成退市历史清退。Prod未改。其实施顺序、范围和验收保留在§14及[修复LLD §18](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-factor-current-listed-migration)，不再指导本次及后续因子保留；现行规则见§15。

> M5 清退边界（2026-09-05）：§2的迁移和事件数字、§12的A2/A5/A6阶段只作历史记录；M4已删除旧迁移适配器。Raw/Silver schema及日常入口保留，不按旧spec再次初始化；因子Silver保留和readiness当前按§15执行。

状态：Raw 和 Silver 日更、正式检查及最近交易日补缺已实现。初始化及阶段性验收见 §2、§12。11 月股票复权因子历史改值与补齐已完成文件发布和读回。

本文只定义 `adj_factor`（复权因子）这个数据资产在新 Dagster lake 中的正式口径。分钟线前复权、受影响股票回刷、指标重算等下游设计不放在本文中。

> 2026-10 的 25 股因子和下游修复是已结束的独立专项。[历史方案](dagster-stock-adj-factor-history-repair-plan-v1.md)及[完成记录](dagster-stock-adj-factor-history-repair-low-level-design-v1.md)保留当时的范围和结果。

相关下游设计：

- `dagster-stk-mins-asset-design.html`：股票分钟线前复权、qfq factor repair、MACD/KDJ 下游修复口径。
- `dagster-stock-daily-qfq-asset-design.md`：股票日线前复权 `gold_stock_daily_qfq` 的字段、物理布局、日常生成与 repair 关系口径。

## 1. 目标

把复权因子作为股票行情域的日频基础事实资产接入新 Dagster lake：

- `raw_tushare_adj_factor`：Tushare `adj_factor` 源站镜像。历史初始化已经完成；日常按交易日从 Tushare 更新。
- `silver_adj_factor`：从 Raw 和股票生命周期生成的标准层复权因子。自 2026-10-28 起，保留符合 §15.3 的上市及退市股票源记录。11 月历史补齐的范围见 §16。

核心原则：

1. raw 层保存 Tushare 源字段契约，不把旧湖物理类型当成新湖 raw 契约。
2. Silver按已知CNY、L/D及不早于上市日判断允许保留；退市日期不再作为因子存储上界。必须覆盖集合和repair计算对象与允许保留集合分开，统一依§15及LLD §25判断，日期、类型和质量门禁不放宽。
3. 分区模型按交易日，与 `raw_tushare_suspend_d` / `silver_stock_suspend_daily` 一致。
4. bootstrap 只是历史迁移来源，不进入 asset 命名；正式 asset 仍以长期来源和业务语义命名。
5. 不设计复权因子历史版本资产；新湖维护一套最新口径复权因子事实。

## 2. 依据

### 2.1 当前代码依据

- `lake_console/orchestrator/AGENTS.md`：新 Dagster lake 只允许 `data_lake/raw|silver|gold` 三层路径；新增数据集前必须形成设计记录。
- `lake_console/orchestrator/src/orchestrator/defs/partitions.py`：Raw、Silver 股票复权因子使用现有独立动态分区 `cn_a_stock_current_trade_days`，支持早盘更新。
- `lake_console/orchestrator/src/orchestrator/defs/paths.py`：股票行情 raw/silver 路径已收敛为 `raw/tushare/.../trade_date=...` 与 `silver/quote/.../trade_date=...`。
- `lake_console/orchestrator/src/orchestrator/defs/assets/suspend_d.py`：停复牌资产是本设计的分区和日更形态参考。
- `lake_console/orchestrator/src/orchestrator/defs/bootstrap/**`：仅保留正式历史构建/恢复工具；旧 spec/executor 已在 M4 删除，不能复用。
- `lake_console/orchestrator/src/orchestrator/defs/tushare_api_io.py`：已有 Tushare 分页拉取并写 raw parquet 的通用 helper。
- `lake_console/orchestrator/src/orchestrator/defs/run_contracts/**`：asset tags、definition metadata、column schema、materialization metadata 已有治理入口，新资产必须使用这些入口。

### 2.2 Tushare 文档依据

本地文档：`docs/sources/tushare/股票数据/行情数据/0028_复权因子.md`

确认口径：

- 接口名：`adj_factor`
- 更新时间：盘前 9:15~9:20 完成当日复权因子入库
- 支持取法：
  - 单只股票全部历史复权因子：`ts_code`
  - 单日全部股票复权因子：`trade_date`
  - 日期区间：`start_date/end_date`
  - 分页：`limit/offset`
- 输出字段：
  - `ts_code`
  - `trade_date`
  - `adj_factor`

本地文档：`docs/sources/tushare/股票数据/行情数据/0146_A股复权行情.md`

确认口径：

- 前复权公式在下游 qfq 中表达为 `original_price * adj_factor(row_trade_date) / adj_factor(as_of_trade_date)`。
- 日常 qfq 的 `as_of_trade_date` 等于目标分区交易日；factor repair 的 `as_of_trade_date` 等于 run config 中的 `trade_date`。这里的 as-of 是本次计算显式选择的基准交易日，不是运行当天的自然日期。
- Tushare 说明行情软件通常以最近交易日作为前复权基准。
- 该公式是下游分钟线 qfq 设计依据，不改变本文对 `adj_factor` 自身的资产定义。

### 2.3 Tushare MCP 轻量实测

已用 `tushareMcp.adj_factor` 做轻量核验：

- `trade_date=20260526` 且显式请求 `ts_code/trade_date/adj_factor`，返回单日多股票复权因子。
- `ts_code=000001.SZ, start_date=20260525, end_date=20260526`，返回指定股票指定区间两行。
- `ts_code=000001.SZ` 不传日期，返回该股票历史序列；样本中可观察到因子在若干日期发生阶跃变化。

说明：

- 分页按现有 `fetch_tushare_partition_to_raw(...)` 通用 helper 复用。Tushare 文档确认 `adj_factor` 支持 `limit/offset`，实现时不为 `adj_factor` 单独发明分页逻辑。
- 本次没有执行 Dagster job、sensor、backfill 或 materialization。

### 2.4 旧湖审计依据

此前只读审计旧湖 `/Volumes/datasource/goldenshare-tushare-lake/raw_tushare/adj_factor` 得到的关键结论：

- 旧湖 `adj_factor` 覆盖完整交易日分区，没有整日交易日分区缺失。
- 当时若按 `list_status='L'` 当前上市股票口径统计，上市日之后交易日复权因子缺失为 0。
- 当时若把全部退市股票历史生命周期也纳入，仍存在部分退市股票缺口；这是历史审计记录，不代表当前 `silver_stock_lifecycle` 日更口径。

这些是历史审计记录，不冒充当前实时状态。后续开发只审计获准正式来源；不再以旧湖复核作为准入。

### 2.5 M5 历史 raw bootstrap 执行记录

M5 已经按一次性直接迁移口径完成旧湖 raw 到新湖 raw 的 bootstrap，并注册 `cn_a_stock_current_trade_days` 历史分区：

- 读取旧湖：`/Volumes/datasource/goldenshare-tushare-lake/raw_tushare/adj_factor`
- 写入新湖 raw：`/Volumes/datasource/data_lake/raw/tushare/adj_factor`
- 分区数：`4215`
- 范围：`2009-01-05` 至 `2026-05-15`
- 行数：`14,959,706`
- 新湖 raw 字段：`ts_code VARCHAR`、`trade_date VARCHAR`、`adj_factor DOUBLE`
- 注册分区：`cn_a_stock_current_trade_days` 从 `0` 增至 `4215`
- 审计结论：无分区日期错配、无重复 `(ts_code, trade_date)`、无空或非正因子、无缺失或额外 SSE 开市日；注册分区覆盖全部目标日期。

注意：M5 是文件 bootstrap 与 dynamic partition 注册，不是 Dagster asset materialization，也没有生成 raw asset check event。

### 2.6 M6B Dagster 事件补录口径

Dagster UI 和 readiness 看的是 Dagster event log，不会主动扫描 `data_lake/raw/...` 下是否已有 parquet 文件。因此 M5 完成后，`raw_tushare_adj_factor` 在 UI 中仍会显示没有 materialization，这是预期行为，不表示文件不存在。

M6B 使用 Dagster 官方 `DagsterInstance.report_runless_asset_event(...)` 补录 runless asset events：

- 对 M5 raw 分区逐个只读审计。
- 只对审计通过的分区补录 `raw_tushare_adj_factor[date]` materialization。
- 随后补录 raw blocking check evaluation，并绑定到刚补录的 materialization storage id。
- 不运行 `raw_adj_factor_update_job / silver_adj_factor_update_job`，避免重新请求 Tushare 或覆盖 M5 raw。
- 不产生 Runs 页面记录，也不会触发飞书 run status 通知。

M6B 已按 dry-run、小样本、全量三步完成：

- dry-run：raw 分区 `4215`，注册分区 `4215`，范围 `2009-01-05` 至 `2026-05-15`，raw-only/partition-only 差异 `0`，审计失败 `0`。
- 小样本：补录 `2009-01-05`、`2017-09-01`、`2026-05-15` 三个分区，共 `27` 条 event；三者 readiness 均为 ready。
- 全量：补录剩余 `4212` 个分区，共 `37908` 条 event。
- 最终核验：`raw_tushare_adj_factor` materialized 分区数为 `4215`；8 个 raw blocking checks 均为 `succeeded=4215, failed=0`。

M6B 只解决 raw asset 在 Dagster UI/readiness 中不可见的问题，不补 silver 事件；silver 文件和 silver event 仍是 M6C/M6D 单独步骤。

### 2.7 M6C 历史 silver 文件生成执行记录

M6C 已按 dry-run、小样本、全量三步完成：

- dry-run：raw materialized 分区 `4215`，8 个 raw blocking checks 均为 `succeeded=4215, failed=0`；raw 分区 `4215`，注册分区 `4215`，raw-only/partition-only 差异 `0`。
- 目标检查：执行前已有 silver 分区 `0`，计划写入 `4215` 个分区，`silver_stock_basic` 文件存在。
- 小样本：生成 `2009-01-05`、`2017-09-01`、`2026-05-15` 三个分区；样本 silver checks 审计失败分区数 `0`。
- 全量：跳过已存在样本分区 `3` 个，生成剩余 `4212` 个分区。
- 最终只读审计：`silver_adj_factor` 文件分区 `4215`，注册分区 `4215`，范围 `2009-01-05` 至 `2026-05-15`，silver-only/partition-only 差异 `0`，审计失败分区数 `0`。
- silver 总行数：`13,908,872`。

注意：M6C 只写 `silver_adj_factor` parquet 文件，不补 Dagster event。M6C 完成后，Dagster UI/readiness 仍不会把 silver 视为 ready；必须继续执行 M6D silver runless event 补录。

### 2.8 M6D 历史 silver event 补录执行记录

M6D 已按 dry-run、小样本、全量三步完成：

- dry-run：执行前 `silver_adj_factor` materialized 分区 `0`，10 个 silver blocking checks 均为 `succeeded=0, failed=0`；silver 文件分区 `4215`，注册分区 `4215`，silver-only/partition-only 差异 `0`，审计失败分区数 `0`。
- 计划事件数：`4215 * (1 materialization + 10 checks) = 46365`。
- 小样本：补录 `2009-01-05`、`2017-09-01`、`2026-05-15` 三个分区，共 `33` 条 event；三者 `silver_adj_factor` readiness 和 `adj_factor_ready_for_trade_date(...)` 均为 ready。
- 全量：排除已补录样本分区 `3` 个，补录剩余 `4212` 个分区，共 `46332` 条 event。
- 最终核验：`raw_tushare_adj_factor` 和 `silver_adj_factor` materialized 分区数均为 `4215`；raw 8 个 blocking checks、silver 10 个 blocking checks 均为 `succeeded=4215, failed=0`。

M6D 使用批量审计口径执行：只在样本和最终抽样阶段调用 readiness，不在 4215 分区 dry-run 或全量补录中逐分区深扫 `asset_readiness_status(...)`。

### 2.9 A7 `2026-05-15` 后缺口补齐记录

M6D 完成后，历史 bootstrap 与 event 补录覆盖到 `2026-05-15`。随后先补注册 `2026-05-15` 之后、截至 `2026-05-29` 的股票开市日分区，再由人工启动 `raw_adj_factor_update_job / silver_adj_factor_update_job` 补齐这些分区的 raw/silver 与 checks。

本次只读核验结果：

- `cn_a_stock_current_trade_days` 注册分区数：`4225`，范围 `2009-01-05` 至 `2026-05-29`。
- `raw_tushare_adj_factor` 文件分区数：`4225`，范围 `2009-01-05` 至 `2026-05-29`。
- `silver_adj_factor` 文件分区数：`4225`，范围 `2009-01-05` 至 `2026-05-29`。
- `raw_tushare_adj_factor` materialized 分区数：`4225`，范围 `2009-01-05` 至 `2026-05-29`。
- `silver_adj_factor` materialized 分区数：`4225`，范围 `2009-01-05` 至 `2026-05-29`。
- `2026-05-18` 至 `2026-05-29` 的 10 个补齐交易日均已注册、raw 文件存在、silver 文件存在，且 `adj_factor_ready_for_trade_date(...)` 返回 ready。
- raw 8 个 blocking checks 均为 `succeeded=4225, failed=0`。
- silver 10 个 blocking checks 均为 `succeeded=4225, failed=0`。

上述补齐不是历史 bootstrap 重跑，也不是 sensor 自动触发验收；它是对 M6D 之后缺口分区的一次人工旧混合 job 补齐。后续日常自然闭环改由 `raw_adj_factor_update_job_sensor` / `silver_adj_factor_update_job_sensor` 承接。

## 3. 资产边界

| 项 | raw | silver |
| --- | --- | --- |
| Asset key | `raw_tushare_adj_factor` | `silver_adj_factor` |
| 中文名 | 复权因子 | 复权因子 |
| 所属层级 tag | `raw` | `silver` |
| 数据域 tag | `quote_data` | `quote_data` |
| 分区 | `cn_a_stock_current_trade_days` | `cn_a_stock_current_trade_days` |
| 分区键 | `YYYY-MM-DD` 交易日 | `YYYY-MM-DD` 交易日 |
| 来源 | 当前为 Tushare `adj_factor`；已结束的旧湖初始化见 §2.5 | `raw_tushare_adj_factor` + `silver_stock_lifecycle` |
| 写入策略 | 日更按日整文件更新 | 日更按日整文件更新，旧日期入口仅按显式键补缺，历史改值设计见 §16 |
| 路径 | `data_lake/raw/tushare/adj_factor/trade_date={partition_key}/part-000.parquet` | `data_lake/silver/quote/adj_factor/trade_date={partition_key}/part-000.parquet` |

命名说明：

- 不使用 `raw_legacy_adj_factor`。旧湖只曾用于已结束的初始化；资产长期来源和字段契约仍是 Tushare `adj_factor`。
- 不使用 `silver_adj_factor_latest` 或 `silver_adj_factor_basis_snapshot`。同一天同一股票的因子值不应拆成两个业务资产；前复权使用哪个 `as_of_trade_date` 作为基准，是下游 qfq run 的显式输入选择，不是 `adj_factor` 本身的第二套事实。
- `cn_a_stock_current_trade_days` 承载历史分区和日常分区：当时历史初始化按旧湖覆盖范围注册股票开市日，结果已保存在正式实例；日常注册与停机补缺见 §9。

## 4. 字段契约

### 4.1 Raw 字段契约

`raw_tushare_adj_factor` 保持 Tushare 源站镜像口径：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | 股票代码 |
| `trade_date` | `VARCHAR` | Tushare 原始交易日，`YYYYMMDD` 字符串 |
| `adj_factor` | `DOUBLE` | 复权因子 |

注意：

- 旧湖或旧 prod-raw-db 导出方案里可能把 `trade_date` 写成 Parquet `DATE`。迁入新 Dagster raw 时必须归一成 `YYYYMMDD` 字符串，保持当前新湖 raw 层“源站镜像”的统一口径。
- raw 不过滤退市股票，不按当前上市股票池裁剪。raw 只做字段、类型、分区和基础质量校验。

### 4.2 Silver 字段契约

`silver_adj_factor` 是标准层可计算事实：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | 股票代码 |
| `trade_date` | `DATE` | 交易日 |
| `adj_factor` | `DOUBLE` | 复权因子 |

Silver 的保留范围、必需覆盖和下游计算对象见 §15.3。2026-10-28 起，Silver 的键和值须与按该规则筛选后的同日 Raw 一致。普通旧日入口只允许显式补缺。全市场历史改值及本次批准的退市前补齐见 §16。

## 5. 数据流

```text
Tushare adj_factor(trade_date=YYYYMMDD)
  -> 日常更新 raw_tushare_adj_factor[trade_date]

raw_tushare_adj_factor[trade_date]
silver_stock_lifecycle
  -> silver_adj_factor[trade_date]
```

## 6. 历史初始化已结束

旧 spec/executor 已清退，不再提供可执行迁移流程。历史 Raw/Silver 行数和事件记录保留在 §2.5–2.9，摘要见 [单一历史总账](dagster-bootstrap-legacy-links.md)。
后续仍可从正式 Raw 和生命周期事实生成 Silver；不能重新读取旧湖或调用已删除的专用事件 helper。

## 7. 日常更新设计

日常更新按交易日分区执行，但不与 `suspend_d` 共用 `cn_a_stock_trade_days`。`adj_factor` 使用独立的 `cn_a_stock_current_trade_days`：

```text
api_name = "adj_factor"
api_params = {"trade_date": partition_key.replace("-", "")}
fields = ("ts_code", "trade_date", "adj_factor")
allow_empty = false
write_mode = replace partition
```

运行边界：

- 只处理已注册的 `cn_a_stock_current_trade_days` 分区。
- 不提供按 `ts_code` 局部覆盖作为主入口。按股票历史补洞或修复属于 repair/backfill 专项，不能污染日常更新入口。
- 如果 Tushare 当日返回 0 行，raw asset 应失败或 skip，不覆盖已有正式分区。
- 分区注册必须在每天早上 6:00 后执行；如果当天是股票开市日，则把当天日期注册到 `cn_a_stock_current_trade_days`。
- `raw_adj_factor_update_job_sensor` 与 `silver_adj_factor_update_job_sensor` 触发必须晚于 Tushare 文档说明的 9:15~9:20 入库窗口，正式口径为最早 9:30 后处理当天分区。

## 8. 正式阻断检查

| 资产 | Check | 检查内容 |
| --- | --- | --- |
| Raw | `raw_adj_factor_contract_check` | 文件存在、非空、字段和类型符合源契约、文件内日期与分区一致 |
| Raw | `raw_adj_factor_key_value_integrity_check` | 股票代码与交易日唯一，因子为有限正数 |
| Raw | `raw_adj_factor_partition_allowed_check` | 日期属于正式复权因子分区 |
| Silver | `silver_adj_factor_contract_check` | 文件存在、非空、字段和类型符合 Silver 契约、文件内日期与分区一致 |
| Silver | `silver_adj_factor_key_value_integrity_check` | 股票代码与交易日唯一，因子为有限正数 |
| Silver | `silver_adj_factor_lifecycle_coverage_check` | 按 §15.3 判断允许保留和必需覆盖，2026-10-28 起还核对同日 Raw 与 Silver 的键和值 |
| Silver | `silver_adj_factor_partition_allowed_check` | 日期属于正式复权因子分区 |

## 9. 日常作业与就绪判断

- `stock_current_trade_day_sensor` 从 SSE 交易日历取最近 10 个目标交易日，每次最多注册 2 个最早缺失的 `cn_a_stock_current_trade_days` 分区。当日分区可在上海时间 06:00 后注册。注册任务只管理分区，股票盘后日频数据仍使用独立的 `cn_a_stock_trade_days`。
- `raw_adj_factor_update_job` 写 Tushare 的同日 Raw 文件并执行 Raw 阻断检查。其 sensor 在上海时间 09:30 后按最近 10 个目标交易日的物理文件检查选择最早未就绪日期。已有文件的检查失败时由现行逻辑阻断。
- `silver_adj_factor_update_job` 读同日 Raw 及股票生命周期，生成 Silver 并执行 Silver 阻断检查。其 sensor 在上海时间 09:30 后检查最近 10 个目标交易日的 Raw、Silver 文件。提交前检查股票基础信息就绪及生命周期满足目标日期。仅在现行生命周期安全重建条件成立时自动重建已有 Silver 文件。2026-10-28 前的旧日期由显式补缺入口处理。
- 股票日线前复权日更的传感器核对 DG 物化及对应检查，再查同日股票日线是否都有复权因子。股票分钟线前复权日更按实际湖文件核对因子就绪。历史修订及按需 DG 登记见 §16。

## 10. 下游计算边界

前复权计算使用明确的基准日期及对应 Silver 股票复权因子文件。日常任务检测相邻两日的因子变化。历史修订用 §16 交付的差异清单核对实际落盘结果。

## 11. 风险与待确认点

1. 历史初始化曾将旧输入的 `DATE` 或字符串归一为 Raw 的 `YYYYMMDD` 字符串；这是已结束的类型纠偏记录，不要求恢复已删除的 bootstrap SQL 或测试。
2. 旧湖迁移已结束，后续历史重建须审计正式来源，不把此前行数当当前实时事实。
3. `silver_adj_factor`继续读取`silver_stock_lifecycle`，按§15保留已知CNY上市及退市源因子；不修改生命周期事实，不将本因子保留规则扩展成其他Silver行情的退市后生成要求。
4. 分页必须复用现有 Tushare 通用拉取 helper，不新增 `adj_factor` 专用分页实现。
5. `cn_a_stock_current_trade_days` 同日分区必须在早上 6:00 后才允许注册，同时支持最近 10 个 expected trade dates 内的停机补洞；两个 adj_factor update job sensor 必须晚于 Tushare 当日因子入库窗口，正式不早于 9:30。

## 12. 初始化和早期日更的历史切片

本节保留已完成或已清退阶段的开发及验收记录。日更现状见 §9，历史修订方案见 §16。

### A1：契约与路径

- 增加 `adj_factor` 中文名映射。
- 增加 `cn_a_stock_current_trade_days` 动态分区定义。
- 增加 raw/silver column schema。
- 增加 raw/silver path 函数。
- 增加 DuckDB SQL 常量和 select helper。
- 不接入 active Definitions。
- 状态：已完成。

### A2：Bootstrap raw（已结束的历史切片，不重新实施）

- 增加 `adj_factor_bootstrap_spec(...)`。
- 增加 bootstrap 纯函数/静态测试。
- 用临时 parquet 测试 `DATE` / `YYYYMMDD` 两种旧湖输入都能生成新湖 raw 契约。
- 状态：当时 M5 已完成正式旧湖 raw bootstrap 与历史分区注册；本专项 M4 已删除上述 spec 和专属测试，历史结果保留。

### A3：Assets 与 checks

- 增加 `raw_tushare_adj_factor`、`silver_adj_factor`。
- 增加 raw/silver blocking checks。
- 只做静态编译、单元测试和临时 DuckDB 文件测试。
- 状态：已完成；assets/checks 已接入 active definitions，历史与补齐分区的 materialization/check event 已对齐到 `2026-05-29`。

### A4：Job 与 sensor

- 增加 `stock_current_trade_day_sensor`，只注册 `cn_a_stock_current_trade_days`，不触发数据更新任务。
- `stock_current_trade_day_sensor` 每天 6:00 后按最近 10 个 expected trade dates 补最早缺失的股票开市日分区，每 tick 最多 2 个；同日分区仍受 06:00 窗口约束。
- 增加 `raw_adj_factor_update_job` 与 `silver_adj_factor_update_job`。
- 增加 `raw_adj_factor_update_job_sensor` 与 `silver_adj_factor_update_job_sensor`。
- 接入 readiness helper。
- 不运行正式 Dagster，先做代码与静态门禁验证。
- 状态：已完成；job/sensors 已接入 active definitions，历史分区已注册到 `2026-05-29`；旧混合入口已退役。

### A5：历史 raw bootstrap 与分区注册

- 已完成一次性直接迁移，不新增 migration-only job/asset。
- 迁移范围：`2009-01-05` 至 `2026-05-15`，共 `4215` 个分区。
- 写入范围：仅新湖 raw，不直接写 silver。
- 注册范围：`cn_a_stock_current_trade_days` 历史分区。
- 状态：已完成。

### A6：历史 silver 文件生成与完整性审计

- 新增非 Dagster 执行 helper，发现 M5 raw 分区并生成对应 `silver_adj_factor` 文件。
- 正式 asset `silver_adj_factor` 与历史 helper 共用同一套写入函数、SQL、路径和过滤规则。
- 默认不覆盖已存在 silver 分区；正式全量写入前必须单独列命令、读写路径和回滚方式，并获得明确批准。
- M6 必须拆成两段执行：M6C 生成 silver 历史文件，M6D 补录 silver runless materialization/check events；只写文件不补 event 会导致 Dagster UI/readiness 仍不可见。
- 状态：已完成；正式历史 silver 文件写入和 silver event log 补录均已执行，最终历史范围覆盖 `2009-01-05` 至 `2026-05-15`。

### A6C：Silver 历史文件生成

- 使用非 Dagster 执行 helper 从已迁移 raw 和 `silver_stock_lifecycle` 生成 `silver_adj_factor` 文件。
- helper 支持 dry-run plan、raw readiness 前置确认、默认跳过已存在 silver 文件。
- 正式执行必须按 dry-run、3 分区样本、全量剩余分区推进。
- 状态：已完成；`4215` 个历史 silver 分区已生成并通过全量只读审计。

### A6D：Silver bootstrap event 补录

- 新增非 Dagster component helper，使用 `DagsterInstance.report_runless_asset_event(...)` 补录 `silver_adj_factor` materialization 与 10 个 silver blocking check events。
- event 补录前逐分区只读审计 silver 文件、`silver_stock_lifecycle` 和 registered partitions。
- 正式执行必须按 dry-run、3 分区样本、全量剩余分区推进。
- runless events 不产生 Runs 页面记录，也不触发飞书 run status 通知。
- 状态：已完成；最终 `4215` 个 silver 分区可被 Dagster UI/readiness 识别，10 个 silver blocking checks 均全绿。

### A6B：Raw bootstrap event 补录

- 新增非 Dagster component helper，使用 `DagsterInstance.report_runless_asset_event(...)` 补录 M5 raw 文件对应的 materialization 与 raw blocking check events。
- 正式补录前必须 dry-run，并确认 raw 文件集合与 `cn_a_stock_current_trade_days` 注册集合对齐。
- 正式补录先做 3 个分区小样本，再全量补录。
- runless events 不产生 Runs 页面记录，也不触发飞书 run status 通知。
- 状态：已完成；最终 `4215` 个 raw 分区可被 Dagster UI/readiness 识别，8 个 raw blocking checks 均全绿。

### A7：日常更新验收与 sensor 启用

- 日常 Tushare 更新先用单日分区验收，再启用 sensor。
- 只处理 M5 范围之后的 current-day/catch-up 分区，不重跑历史 raw bootstrap。
- `2026-05-18` 至 `2026-05-29` 缺口曾通过人工旧混合 job 补齐并通过只读核验。后续自动入口拆为 Raw 和 Silver 两个日更 sensor，见 §9。

## 13. 生命周期日内刷新后的依赖顺序与安全重建方案

> 本节保留生命周期日内刷新专项的实现与验收历史。当前日更依赖见 §9，Silver 保留和覆盖规则见 §15.3，历史修订见 §16。

### 13.1 要解决的问题

`silver_adj_factor[trade_date]` 的实际内容由两份输入共同决定：同日
`raw_tushare_adj_factor` 与全量快照 `silver_stock_lifecycle`。后者不是分区资产，
一次 `silver_stock_basic_update_job` 成功会原地替换整份生命周期文件。

这会产生一个真实而可重复的顺序问题：早上 factor 文件先按旧生命周期写出；盘后或
日内基础事实刷新后，某只新上市、退市生效或更正生命周期的股票进入/退出目标日应覆盖集合。
此时旧 factor 文件与当前生命周期不一致，但它仍可能绑定着早些时候的绿色 Dagster
check event。

`batch_silver_adj_factor_lake_readiness(...)` 已经正确地按当前文件事实发现这种不一致。
问题出在下一步：通用 `select_first_not_ready_trade_date(...)` 对任何“文件已存在、
但 checks 不通过”的分区都返回 `materialized_check_failed`，sensor 随即 skip。这个
保守默认对文件损坏、重复键、日期错位等情况正确，却错误地把“生命周期刷新造成的、
可由同一确定性 writer 重建的失配”也卡住了。下游 QFQ 和 factor repair 只能持续等待。

本节的目标是消除这条正常日更依赖竞态，并让这一种可证明安全的失配自行闭环；不把
任意失败分区改成自动重跑。

### 13.2 当时核实的实现

| 事实 | 当前代码锚点 | 结果 |
| --- | --- | --- |
| silver writer 使用当前生命周期过滤同日 raw factor | `defs/assets/adj_factor.py::write_silver_adj_factor_partition`、`defs/duckdb_sql.py::silver_adj_factor_select` | 重跑同一分区会以当前生命周期确定性原子替换文件。 |
| 生命周期有效范围 | `list_date <= trade_date < delist_date` | 新上市、退市生效及更正均会影响同日应覆盖代码集合。 |
| physical readiness | `defs/asset_guards/adj_factor_lake_readiness.py::_silver_status_for_trade_date` | 已同时检查 schema、键、日期、正值、生命周期有效性及当前 expected/actual code coverage。 |
| 通用 fail-closed 选择 | `defs/asset_guards/bounded_continuity.py::select_first_not_ready_trade_date` | materialized 但未 ready 时不返回可提交日期。 |
| 当前 silver sensor | `defs/sensors/stock_adj_factor_sensor.py::silver_adj_factor_update_job_sensor` | 对选中的候选日期先要求 `silver_stock_lifecycle_ready_for_trade_date(instance, D)`；仅在 materialized failure 满足窄范围白名单时评估安全重建，否则继续 skip。 |
| RunRequest 幂等 | `build_asset_update_run_key(subject="silver_adj_factor_update", unit_id=trade_date)` | Dagster 以 sensor + run key 去重；同一个已完成的日常 run key 不能再次用于同日重建。 |

因此，单纯把 `materialized_check_failed` 改成“允许提交”，既会误重跑坏文件，也会被
原日常 run key 去重而没有实际效果，不能采用。

### 13.3 目标依赖模型

```text
raw_tushare_adj_factor[D] -----------------------------+
                                                        |
silver_stock_basic[D] -> silver_stock_lifecycle[D fresh] -> silver_adj_factor[D]
                                                        |
silver_adj_factor[D] -> gold_stk_mins_qfq[D] -> factor repair[D] -> MACD/KDJ[D]
```

这里的 `silver_stock_lifecycle[D fresh]` 的含义是：最新生命周期 materialization 的
上海日期不早于目标交易日 `D`，并且其 blocking checks 通过。它不是新增版本文件，
也不是把 5,000 多只股票复制进每个交易日的 sidecar。

日常顺序调整为：

1. raw factor 仍可在 09:30 后按源站可用性写入，完全不等待基础事实。
2. silver factor 对每个候选日期必须先等待 `silver_stock_lifecycle` 对该日期 fresh 且 ready。
3. 生命周期尚未完成时，silver sensor skip 并明确说明“等待当日 lifecycle”，不生成
   factor 文件，也不让下游误以为因子已可消费。
4. 生命周期完成后，若 silver 文件缺失，走既有日常更新 run；若文件只是由于本次
   lifecycle 刷新而失配，走第 13.4 节的窄范围重建。
5. QFQ 仍保留现有的两文件代码覆盖门禁。它是最后一道保护，不承担唤醒或重建 factor
   的职责。

### 13.4 唯一允许自动重建的条件

自动重建不是“check 失败就重跑”。仅当目标分区同时满足下表全部条件时才允许：

| 条件 | 为什么必须有 | 不满足时的行为 |
| --- | --- | --- |
| `silver_adj_factor` 文件存在，且它是最早的未就绪分区 | 保持 first-not-ready 与每 tick 最多一个 run 的既有顺序。 | 保持普通连续性选择。 |
| 同日 raw factor 通过完整 physical readiness | 不能用坏 raw 覆盖已有 silver。 | `skip`，阻断组件 `raw_adj_factor`。 |
| `silver_stock_lifecycle_ready_for_trade_date(instance, D)` 为 ready | 保证目标 writer 使用的是该日已完成的生命周期事实。 | `skip`，阻断组件 `stock_lifecycle`。 |
| silver failed rules 为非空子集 `{listed_stock_only, coverage_complete}` | 这两条是当前生命周期变化能够确定性修复的语义；不包含任何文件/键/日期/正值/分区失败。 | 保持通用 `silver_materialized_check_failed`，人工处理。 |
| 同日 raw code set 覆盖当前 lifecycle 对 `D` 的全部 expected code set | 若 raw 根本没有新增应覆盖代码，重跑必然再次失败，不能制造循环。 | `skip`，阻断组件 `raw_adj_factor`，记录缺口数量和最多 5 个代码。 |
| rebuild 请求携带当前 lifecycle materialization 身份 | 每份生命周期快照必须生成稳定且可区分的重建意图，不能被旧日常 run key 吞掉。 | 使用 `silver_adj_factor_lifecycle_rebuild:<date>:lifecycle:<storage_id>`；Dagster 按 sensor + run key 去重，等待该 run 的结果。 |

`listed_stock_only` 与 `coverage_complete` 两者都允许，是因为 writer 本身以同一份
lifecycle 做 inner join 和有效日期过滤：生命周期新增代码时补入；生命周期收紧时剔除。
它们不包含任何对因子数值的猜测或修正。任何 schema、空文件、重复键、日期不一致、
非正因子、未注册分区或 raw 缺覆盖，仍严格 fail closed。

### 13.5 精确代码改动

本轮实现仅改动以下位置：

| 文件 | 精确改动 | 不改什么 |
| --- | --- | --- |
| `defs/sensors/stock_adj_factor_sensor.py` | `silver_adj_factor_update_job_sensor` 从 `silver_stock_lifecycle_ready_without_freshness` 切到 `silver_stock_lifecycle_ready_for_trade_date(instance, D)`；将 lifecycle gate 放在 silver 缺失分区与 materialized-check-failed 分支共同的提交前位置。 | 不改 raw sensor、日期窗口、动态分区、job selection、正常日常 run key。 |
| `defs/asset_guards/adj_factor_lake_readiness.py` | 新增只读 `assess_silver_adj_factor_lifecycle_rebuildability(...)` 及小型结果 dataclass；它只评估一个已 materialized 的目标日期是否满足第 13.4 节。 | 不改变 `batch_silver_adj_factor_lake_readiness(...)` 的 ready 语义，不放宽任何现有 check。 |
| `defs/sensors/stock_adj_factor_sensor.py` | 新增私有 rebuild RunRequest builder：继续使用 `build_run_request(...)` / `build_asset_update_run_key(...)`，但 subject 固定为 `silver_adj_factor_lifecycle_rebuild`，unit id 为 `<trade_date>:lifecycle:<materialization_storage_id>`。 | 不手写 `dg.RunRequest`，不解析 run key，不改正常 `silver_adj_factor_update:<date>`。 |
| `defs/run_contracts/run_keys.py` | 不新增新的通用 builder；只复用现有 builder。 | 不修改既有 run key 格式或消费者。 |
| `tests/test_adj_factor_m4_contracts.py`、新增/现有 adj-factor readiness tests | 锁定正常日常路径不变、freshness gate、可重建白名单、raw 缺覆盖拒绝、非 lifecycle 失败拒绝、rebuild run key 身份及 cursor。 | 不把 test fixture 接到真实 Dagster/Lake。 |
| `tests/test_run_contract_run_keys.py` | 为 `silver_adj_factor_lifecycle_rebuild:<date>:lifecycle:<storage_id>` 增加精确 contract 断言，证明它与日常 key 不冲突且仍由统一 builder 生成。 | 不接受随机时间戳、手写字符串或解析旧 run key。 |
| `tests/test_batch_readiness_hotpath_performance.py`、`tests/test_run_contract_static_gates.py` | 锁定正常 tick 无额外扫描；重建评估仅命中一个日期；禁止把 generic `materialized_check_failed` 自动重跑或把完整 status 写 cursor。 | 不改变其它 asset family 的 selector。 |

`assess_silver_adj_factor_lifecycle_rebuildability(...)` 的 SQL 只读一个目标日的 raw
factor 与生命周期，只投影 `ts_code`、`trade_date`。成功时一条聚合 query 给出
expected code 数和 raw missing code 数；只有缺失时才追加一条 `ORDER BY ts_code LIMIT 5`
诊断 query。它不得重新读 10 日期窗口、不得读取 OHLC 或 factor 数值、不得查询
Dagster 全历史 event/check。

### 13.6 Run key 与状态语义

日常更新和生命周期重建是不同的调度意图：

```text
日常首次写入: silver_adj_factor_update:2026-07-21
生命周期重建: silver_adj_factor_lifecycle_rebuild:2026-07-21:lifecycle:123456
```

第二个 key 的最后一段来自最新 lifecycle materialization storage id，而不是时间戳。
同一份生命周期快照会产生同一个 rebuild key，Dagster 的 sensor run-key 去重会阻止重复
启动；当 lifecycle 又有一份新的 materialization 时，它代表新的事实输入，才会生成新的
rebuild key。sensor 不查询或维护 run history。这样既不会被旧日常 run 去重吞掉，也不会
为了“强行重跑”删除 run、清 cursor 或绕过 Dagster 幂等。

rebuild 仍使用既有 `silver_adj_factor_update_job` 和同一分区 replace writer。成功后新的
materialization 与 checks 自然成为当前状态；不补 runless event、不新增 repair job、
不新增 check 或 dynamic partition。

### 13.7 Cursor 与人的可读性

新增/调整的 cursor 仅保留本次选择理由：

| 情形 | `reason_code` | `blocked_component` | 必要 evidence |
| --- | --- | --- | --- |
| 生命周期未完成 | `stock_lifecycle_not_fresh` | `stock_lifecycle` | target date、lifecycle materialization date、freshness passed。 |
| 可安全重建并提交 | `request_lifecycle_rebuild` | `none` | target date、lifecycle materialization storage id、允许的 failed rule names、expected/raw code counts。 |
| raw 缺当前 lifecycle 代码 | `raw_missing_lifecycle_coverage` | `raw_adj_factor` | missing count、最多 5 个代码。 |
| 其它已 materialized check 失败 | 保持 `silver_materialized_check_failed` | `silver_adj_factor` | failed rule names；不塞完整 batch status。 |

普通 cursor 预算不超过 2 KiB，重建拒绝分支不超过 3 KiB，硬上限 8 KiB。

### 13.8 性能预算

| 路径 | 日期/文件 | DuckDB 工作量 | 额外 Dagster 读取 | 预算 |
| --- | --- | --- | --- | --- |
| 正常 silver tick | 保持既有最近 10 个交易日 batch | 不新增 query/文件扫描 | lifecycle readiness 仅读取该 asset 最新 materialization 与 blocking checks。 | 不得劣于现有 10 日基线。 |
| 等待 lifecycle | 0 个额外 Parquet | 0 | 同上。 | 常量级。 |
| 生命周期安全重建评估 | 1 日 raw + lifecycle | 正常 1 条 aggregate SQL；raw 缺覆盖时额外 1 条 `LIMIT 5`。 | 无全历史 event scan。 | 只在已 materialized 且 lifecycle-only 失配时运行。 |
| 实际重建 run | 1 个 silver partition | 复用现有单分区 DuckDB select/atomic replace。 | 复用既有 materialization + 4 aggregate checks。 | 与人工重跑同一 job 等价。 |

本方案不新增 per-date lifecycle sidecar、数据库表、manifest、asset/check、event 或历史扫描。
它解决的是正确的执行顺序，不通过堆积细碎状态来掩盖顺序问题。

### 13.9 测试、发布与停止条件

实现已通过以下本地测试约束：

1. 生命周期 materialization date 早于目标日期时，silver sensor 不提交 run，cursor 明确等待 lifecycle。
2. normal silver missing partition 且 lifecycle fresh/ready 时，现有日常 run key、job、partition 与每 tick 一个 run 不变。
3. 已 materialized 分区仅失败 `coverage_complete`、raw 覆盖当前 lifecycle 时，提交一次 lifecycle rebuild key。
4. 仅失败 `listed_stock_only`、或两者同时失败且 raw 覆盖时，也可重建；任何其它 failed rule 都必须 skip。
5. raw 缺一个当前 expected lifecycle code 时，绝不提交 rebuild；cursor 样本至多 5 个。
6. 同一 lifecycle storage id 必须生成相同 rebuild key，并由 Dagster 的 sensor run-key
   去重阻止重复启动；新 lifecycle storage id 必须生成不同 key 并可重新评估。
7. QFQ sensor 的实时两文件 coverage gate 保持不变：factor 重建前 skip，重建成功后自然恢复；不直接由 QFQ sensor 提交 factor job。
8. 10 日期 normal batch 性能不回退；rebuild helper 不得在正常路径调用，不得逐日循环或读取 Dagster history。

发布顺序必须是：代码与本地测试 -> `dg check defs` 的单独审批 -> 正式 instance 只读
sensor evaluate/plan 复核 -> 单独批准启用后的首个交易日观察。任何一步发现新 run key
无法被 Dagster 去重、raw 缺覆盖、非生命周期规则失败、batch 性能回退或 lifecycle
freshness 语义与实际 materialization 时间不一致，立即停止，不自动写 lake。

本节当前状态：**代码与本地测试已完成；未执行 `dg check defs`，未操作正式 Dagster
instance、Lake、prod 或动态分区。**

<a id="adj-factor-current-listed-asset-policy"></a>

## 14. 当前上市股票规则迁移（2026-10-13，已完成并正式验收）

本次范围仅为复权因子。Raw 保留全部已采集源记录；Silver 只保留当前上市 CNY 股票的合法历史记录；Prod Raw/Core、其他 Silver、Gold 行情、指标和 state 均不在本次改写范围。当前上市状态读取已通过检查的 `silver_stock_lifecycle.list_status`，不修改该生命周期表或共享历史生命周期选择函数。

2026-10-13只读盘点：Raw 4,315文件/15,514,363行，末端10月13日；Silver 4,314文件/14,457,307行，末端10月12日。Raw含277只退市股票802,616行，其中64股20,099行在退市生效日及之后；Silver仍含14只退市股票45,997行，其中6条为退市生效日记录。按当前上市规则对Raw标准化后，与同日既有Silver双向逐字段集合比较：仅需移除45,997行，没有当前上市股票需新增或改值；差异涉及4,267文件、2009-01-05—2026-07-29。执行时重新冻结，不能把这些快照数字当作永久范围。

迁移前代码按历史生命周期生成和校验，历史文件又混有更早的当前上市筛选结果；不能仅改文案或重跑旧writer。S0代码已经统一当前上市集合，S1—S4正式迁移及验收均完成，证据见修复LLD §18.10。执行顺序为：

1. **S0：代码与契约统一。** 因子专属选股 SQL、writer/filter counts、四项聚合 checks、physical readiness、安全重建评估、metadata和相关测试统一使用当前上市集合。保留asset/check/job名称及schema，通用生命周期和其他数据集不改。
2. **S1：只读冻结。** 对既有Silver分区按新规则从Raw生成预期集合，批量核对差异，冻结股票名单、输入指纹和确切目标文件。仅覆盖冻结时已有Silver；10月13日若尚未生成不作历史缺口，实际执行时已生成则校验并保留，不调用Tushare，不补退市数据。
3. **S2：候选和隔离验收。** 使用与日常writer相同的选择SQL，在正式staging中逐文件生成候选；校验新规则、当前上市记录逐字段不变及Raw未变。差异文件才生成候选。
4. **S3：正式文件提升。** 候选完整通过后，在因子writer维护窗口逐文件原子替换并记录续跑点；读回对账一次。不是全历史事务，不创建备份，不重建其他数据集。
5. **S4：事件与收尾。** 保留旧事件，为实际变化分区登记本次物化，执行既有检查的真实运行并绑定新物化；事件失败可独立续跑，不回滚文件。事件消费者、运行量和耗时先预览，不触发下游重算，不清水位或cursor。

当时设计规定新分区随最新上市集合生成，历史差异通过受控重建清退。该L-only保留和删除型工具已由§15及LLD §25替代；本节保留当时执行证据，不再作为今后删除退市历史或全历史重建的依据。

方案、实现映射、预算、测试和正式验收统一见[修复方案§10](dagster-stock-adj-factor-history-repair-plan-v1.md#adj-factor-current-listed-plan)与[修复LLD§18](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-factor-current-listed-migration)。文档初版提交`a6a75cc6`，规则与工具提交`a3ad9b84`，同预算规划优化提交`60978af9`。正式冻结、候选校验、Silver迁移、物化和真实检查全部完成；4,267文件移除14只退市股票45,997行，48文件未变，最终14,416,884行；4,267条新物化/4,267成功run/17,068检查全部通过并正确绑定。Raw及Prod保持现状，本次没有行情、指标或state写入。

2026-10-13正式预检发现规划SQL在连续多批查询中超出原RSS预算；已在同64日/512MiB/1GiB预算内改为每批临时结果只计算一次，完整只读规划19.18秒、峰值663.5MiB通过。当前Silver日更已生成10月13日，实际范围变为4,315文件、14,462,881行；仍仅4,267文件移除45,997行，新规则总计14,416,884行。这是S1预检记录，详见修复LLD §18.9；随后正式S2—S4已完成，结果见§18.10。

<a id="adj-factor-retired-retention-plan-20261028"></a>

## 15. 退市因子保留及九条记录恢复（2026-10-29 专项记录）

本节的九条是 10 月专项执行范围。§15.3 记录现行保留和覆盖规则，11 月历史重刷及退市前补齐的范围见 §16。

### 15.1 目标、已确认范围和不做的事情

管理员决定：Raw继续保留源记录；从业务日期2026-10-28起，Silver也保留符合股票身份要求的退市因子，包括退市日及之后源端实际提供的记录。不再因为股票的当前状态变为D而删除已经存在的历史因子。10月28日前不全量重建、不补齐此前已退市股票的全部旧历史。

管理员已明确允许：只补回本次被过滤的301139.SZ、2026-10-15至2026-10-27九个交易日的因子，其他历史记录不动。方案评审后又批准严格按LLD开发并完成此处Silver修正，停在股票分钟链补数前；先开发和隔离验证，再依执行卡推进因子正式步骤。

本轮不改Raw请求、源字段、Prod、生命周期事实、行情股票池、价格公式、频率、asset/job/check名称或分区；不重跑已完成的行情和指标，不扫历史分钟价格，不恢复10月13日已经清退的全部退市历史。§14及原LLD §18保留为当时的设计、执行和验收记录；本方案实现后，现行保留规则改以本节为准。

### 15.2 已核实原因与准确恢复清单

301139.SZ的生命周期为2022-07-08上市、2026-10-28退市，当前状态D。Raw中15、16、19、20、21、22、23、26、27日各有一条1.0079，Silver对应九条均已缺失。28日Raw还实际提供1.1319；保留该值不代表允许在退市日生成行情或自动重算该股历史价格。

28日自动`silver_adj_factor_update_job`按当前L名单重写历史分区，已核15/22/27日各少一行。QFQ sensor随后在22日被源覆盖检查挡住；repair sensor在15日被同类问题挡住。27日晚两者仍正常。现有QFQ检查发现缺因子后停止是正确保护，不删除或放宽它。

九条恢复均从正式Raw取得，不请求Tushare；只能插入缺失键`(301139.SZ, trade_date)`。目标已存在且同值时无需修改，异值、重复键或Raw缺行时停止，不能自行覆盖。每份旧Silver中其他股票的三列及行数必须保持原样。准确日期为：2026-10-15、16、19、20、21、22、23、26、27。

只读证据：[原因及运行记录](/private/tmp/dg_stock_mins_20261028_blocker_report.json)、[九条源记录及文件规模](/private/tmp/dg_adj_factor_retention_plan_20261029_scope.json)。这些是本次已取得的有界证据，不作为运行时依赖。

### 15.3 保留、必须覆盖和计算对象分开说明

| 对象 | 修改后的规则 |
| --- | --- |
| Raw | 完整保留已经采集的源因子，不因退市删行；请求和字段不改。 |
| Silver允许保留 | 已知CNY股票、状态L或D、日期不早于上市日；D的退市日及之后有真实Raw记录也可保留。不顺手扩大P、未知身份和非CNY的范围。 |
| 28日及以后Silver | 从同日Raw标准化后，完整保留上述允许记录；逐键、逐值匹配。不能把合法D记录判为多余，也不能要求源端没有提供的退市因子每天出现。 |
| 28日前Silver | 原有合法记录保留，本轮仅插入上述九键。每日最低覆盖继续包括原要求的在市股票；28日起新退市股票在其退市前的有效历史因子也不得因状态变化被判多余或删除。日常检查不要求补齐 28 日前已退市股票的旧缺口。本次经批准的历史补齐另按 §16。 |
| 日线及分钟repair对象 | 仍限目标业务日处于上市有效期的CNY股票；L无退市日期可视为无上界，D须有真实退市日期且目标日早于它。不能用当前D状态一律排除退市前历史，也不能将D缺退市日期视为永不退市。保留退市后的源因子不自动扩大repair名单。 |

新日期的“完整保留Raw中允许的记录”与“目标日在市股票必须有因子”同时校验。对旧日期，不能用新的全量Raw保留要求倒逼恢复全部旧退市历史；QFQ读取任何实际历史行情时，仍须检查其所需因子，不能以因子分区已有其他股票数据就放行。

当前生命周期合同允许D且退市日期为空。此类真实源因子仍可保留，但日期范围无法确定，不自动进入repair；计划必须单列代码和无法判断的原因，不能把它当作正常在市、因子未变或历史修复完成。若人工明确要求修复该码，先核清退市日期，再允许计算；不伪造日期，也不因此要求恢复所有旧历史。

### 15.4 必须一并修改的代码与影响面

1. `duckdb_sql.py`及`assets/adj_factor.py`：因子专属保留SQL、写入、过滤统计、说明元数据统一。普通更新只处理28日起分区；28日前普通整分区重建拒绝执行，九键恢复走原Silver job的明确配置。不能继续保留L-only writer，亦不能把旧日重跑变为恢复所有Raw退市数据。
2. `stock_factor_price_checks.py`、`checks/adj_factor_checks.py`及`asset_guards/adj_factor_lake_readiness.py`：正式检查、候选检查、batch readiness和生命周期重建判断统一区分允许保留与必须覆盖；不得因新退市状态回头删除旧行。保留四个正式检查及真实失败保护。
3. `stk_mins_qfq.py`、`stk_mins_qfq_factor_repair.py`、`stock_daily_qfq.py`和对应调用方：在比较相邻日因子前限定目标日计算对象。分钟repair原来比较全部因子，新保留的旧退市代码若无前日因子会使整批报`missing_previous_factor`；必须防止此新阻断。日线repair同样不能因D记录新增而扩大名单。周/月已有`changed & listed`的收口继续保留，迁移共享builder参数时核对其结果不变。
4. `bootstrap/adj_factor_silver_history.py`及相关CLI/测试：不能继续执行旧的“只允许删除退市行”方案。旧计划身份不接受新写入；本轮不运行全历史工具，28日前的正式修复仅限九键配置。原入口名称保留，不新增另一套删除规则或隐式兼容路径。
5. 因子Silver当前`_replace_parquet_from_query`把`.tmp`写在正式文件旁，并在完整候选检查前替换。此处必须改为正式staging中生成、完整检查后逐文件原子提升；范围只限本因子Silver writer，不借机改造其他数据集或Raw通用下载器。

CodeGraph已使用`status`、`explore`、`impact`、`callers`核对共享SQL及repair调用；再按当前代码补齐路径消费者，覆盖日线QFQ、分钟QFQ/repair、周月因子变化、候选/历史工具、catalog与测试。本变更限DG；没有为Prod、前端或API引入新接口或跨工程依赖。字段仍为`ts_code VARCHAR / trade_date DATE / adj_factor DOUBLE`。

### 15.5 实施顺序、停止条件和预算

1. 评审本方案及LLD §25，确认全部代码、测试和调用方清单。
2. 只开发并做隔离测试；先验证存储、检查、九键恢复和repair名单，再对账原方案。不用正式Lake做测试，不做性能样本，不触发正式job。
3. 获准正式执行后，先保存相关sensor原开关并隔离受影响writer；明确维护范围及代码生效方式，不改变其他数据集的并发、配置或限制。
4. 用原`silver_adj_factor_update_job`逐日定点补回九键，完成原检查；再更新28日Silver因子。每个分区检查通过才进入下一分区，不重下Raw，不全局审计。
5. 只核九键、28日因子保留集合及目标日repair名单。恢复股票分钟链时，再按QFQ日更→因子repair→MACD/KDJ日更→指标repair→九转的原job顺序推进；名单由job生成。年度/历史行情读取范围单独核清和获准，本方案不提前授权其读写。

九个旧日Raw/Silver、28日Raw/Silver及生命周期合计21个文件、1,242,729字节，约1.19MiB；日期与键已核实，不再扫描其他历史分区。因子正式处理含候选检查、逐日对账、最多一次仅未完成分区的续跑及最后验收，合计预算读32MiB、写4MiB、额外空间4MiB；不含下游年度行情重算。预算是执行估算，不新增资源限额或自动中断参数。无新增源请求、分页或配额开销。出现清单外差异、异值、输入变化、并发writer、候选校验失败或提交状态不清即停止，保留正式已完成结果及staging，不自动重跑整批。

验收必须证明：九键仅增加九行；其他历史记录不变；28日起真实退市源记录可保留；以后再次退市不会删除已有历史；合法D缺少源日记录不被要求每天补齐；当日在市股票缺因子仍拒绝；新增D不扩repair名单、不遮蔽在市股票缺前日因子的错误。具体实现与反例见LLD §25。

### 15.6 本轮完成结果及停点

2026-10-29 08:32—08:35，按上述顺序通过原`silver_adj_factor_update_job`完成10次正式运行，全部SUCCESS；每次一条真实Silver物化及4项原检查，合计40项通过且绑定各自物化。15、16、19、20、21、22、23、26、27日各仅补回301139.SZ一条1.0079，其他旧行在提升前逐字段核对保持原样；28日Silver由5,576变为5,580行，该股源值1.1319保留。28日新增4行均来自当日Raw，不代表扩大旧历史恢复范围。10份Raw和生命周期文件摘要未变。

只用27/28日小因子和生命周期核对repair对象：日线与分钟的因子变化名单相同，均16股，无缺前日因子、新上市或无法确定退市日期的代码；301139.SZ在28日已经退市，不因保留其源因子而进入当日repair。此项只是名单只读核验，没有启动repair或读取历史行情，不能据此宣称分钟链已恢复。

原方案、代码和测试对账见 LLD §25.10，逐日运行及当时停点见[完成报告](../../reports/dg_adj_factor_retention_20261029/README.md)。因子和日线 3 项 sensor 在该阶段已恢复，5 项分钟链 sensor 当时暂缓。随后 28 日分钟链补齐并恢复这 5 项 sensor，后续记录见[修复 LLD §25.12](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-factor-20261028-minute-followup)。

本轮合成测试目录及临时触发脚本已按精确清单清理，脚本文本和验收证据已归档；正式staging的提交及恢复记录保留。没有触发股票分钟链job，没有扫描分钟年度文件，没有重跑已完成周/月数据，没有调整运行限制。管理员随后已批准提交本轮实现、测试和执行材料；仅归档当时因子修正阶段的材料。

<a id="adj-factor-history-refresh-plan-20261125"></a>

## 16. 股票复权因子历史重刷方案（2026-11-25，正式文件验收完成）

### 16.1 范围和数据处理口径

按正式上交所交易日历，从 `2014-01-02` 至 `2026-11-24` 全市场逐日对账。对象是 DG 正式湖的 Raw 股票复权因子 `raw_tushare_adj_factor` 和 Silver 股票复权因子 `silver_adj_factor`。以 `(ts_code, trade_date)` 为键，分别与同日 Tushare 原始记录和按 §15.3 筛选后的记录对比。

| 对账结果 | 处理 |
| --- | --- |
| 本层和源端都有，值不同 | 用通过校验的同日 Tushare 值替换，记录旧值和新值。 |
| 本层和源端都有，值相同 | 沿用原值。 |
| 本层本地有，源端此次少返回 | 保留本层原值并记录少返回。上市日前的旧 Raw 记录依此保留，来源质量暂缓处理。源请求失败或没有取完分页的日期待重新取数。 |
| Tushare 和旧 Raw 都有、旧 Silver 缺少，确认属于旧规则筛掉的退市前记录 | 将同日 Tushare 的最新值补入 Silver。已有 Raw 键，如值不同，按第一行更新。在清单中记录股票、因子日期、新值、上市日、退市日和来源。 |
| 其余源端有而本层缺少的记录 | 按股票、日期逐键列出待审，确认之后再补。Silver 先按现行规则筛选源端记录，再判断可直接补齐与待审。 |

**直接补入的判定。** 同一股票代码及日期在通过校验的 Tushare 响应和重刷前的同日 Raw 均存在，原 Silver 缺少该键，而且生命周期表记录为已知人民币股票、当前状态为退市。因子日期在上市日当天或之后、实际退市日之前，并且退市发生在 `2026-10-28` 保留规则切换前。这样覆盖的就是此前「只保留仍上市股票」留下的历史缺口。按日期和股票全范围筛出符合条件的记录；13 日样本已辨认的股票名单仅用于校验。

### 16.2 工作量及实施方式

此前对 202 只股票只读对账，确认 2,743 个日期存在因子差异，占本次 3,134 个目标交易日的 87.5%。复权因子按日期存放，全市场对账能够在同一次逐日取数中找出应改值、应补齐和待审计的记录。两层各 3,134 份文件，现有合计约 225.85 MiB。首遍至少 3,134 次源请求。耗时、空间、续跑及事件量见 [LLD §26.5](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-factor-existing-keys-cost-20261125)。

现行 Raw 日更会直接写目标，Silver 历史补缺入口会拒绝已有值不同的记录。已实现人工历史修订入口，复用现有分页、生命周期筛选、候选校验和文件身份及回执能力。此入口承担本方案的历史改值与已确认的 Silver 回补。入口、候选、发布及验收详见 [LLD §26](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-factor-history-refresh-lld-20261125)。

### 16.3 执行顺序和验收

1. **逐日准备候选。** 取得并校验完整分页，在正式 staging 内记录改值、退市前缺口回补、少返回保留、其余待审项及每层文件状态。按文件内容决定是否替换，单独增加 Silver 退市前记录的文件也列入发布。
2. **校验后发布。** 确认相关任务实际停更和输入文件版本。按日先发布变更的 Raw，再发布变更的 Silver。逐文件原子替换、读回及记录检查点，续跑只接着完成未提交的工作。核对 Raw 键集合与原文件相同、Silver 键集合等于原集合加已确认应补集合，所有改值和新增值与同日源及合并后 Raw 对账，少返回的旧值如实保留。现行生命周期、必需覆盖和 `2026-10-28` 起的同日 Raw 一致性检查照常执行。
3. **按文件验收及交付。** 文件读回和校验结果是历史补数验收依据。保留原 DG 物化和 Check。只有确实需要 DG 或日报确认新版发布的资产和日期，在指定范围内追加本次物化及实际通过的 Check。交付两层改值、Silver 实际补齐、少返回保留、待审及未完成清单，并记录文件验收和按需登记的结果。全量明细准备、正式文件发布及确有需要的事件登记分别按已批准范围推进。
4. **下游对账。** 用同一复权基准比较新旧因子比值，再核对已落盘的日线、分钟线及其指标。先核实 11 月 24 日日线和已确认异常的历史文件。下游历史修复使用核定的股票和日期范围，单靠相邻两日的因子差分无法识别本次历史改值。股票复权周月线和 Prod 股票技术面因子（专业版）分别与 Tushare 成品对账，正式回刷另行确认。

### 16.4 样本证据

复用 13 个交易日已取得的源数据，逐键识别出符合上述条件的 Silver 缺口 **1,883 条，涉及 11 个交易日、257 只股票**。其中 2014-01-02 有 217 条，例如 `600832.SH` 的 Silver 缺口应补最新值 `17.1552`。同日 Tushare 未返回 `000751.SZ`，继续保留 Silver 的原值 `3.371`。样本候选通过适用的必需覆盖和 Raw 一致性核对。全区间实际补齐量和其余待审量由全市场逐日对账确定。[核对结果及旧记录来源](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-factor-existing-keys-sample-20261125)

新增离线入口已在三个真实交易日副本上完成逐日准备、正式格式候选校验、隔离文件替换和读回。故障模拟覆盖准备中断、Raw 替换后回执缺失和成功后的重复提交。该次验收只读取六个指定交易日因子文件及必要的日历和生命周期，复用已保存的三个源响应。[隔离结果和 16:00 窗口判断](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-factor-history-refresh-isolated-20261125)

### 16.5 已审定的六项历史缺口

全量准备完成后，六个待审的股票日期键均通过现行 Silver 筛选。单独处理这六个键，新增值使用已封存的同日 Tushare 响应，与补数后的同日 Raw 逐键一致。2026-02-03 的四个键先补 Raw 再补 Silver。管理员确认 2015-05-20 先修正两个既有 Raw 值，再补入同值的 Silver 记录。每个日期只处理明细清单中的键，沿用历史补齐、候选校验、原子替换和逐文件读回。两天的专项补数独立记录，旧全量清单保留作原对账证据，后续发布前重新准备受影响日期。[执行范围、明细及验收](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-factor-reviewed-keys-20261125)

北京时间 2026-11-25 14:33，专项补数已正式发布并读回。Raw 新增 4 条、改值 2 条，Silver 新增 6 条。四份正式文件均与审核过的候选摘要一致。专项补数结束时保留了原全量准备清单，§16.6 记录了随后对这两个交易日的候选和目标文件身份的更新。

<a id="adj-factor-history-refresh-published-20261125"></a>

### 16.6 沿用现有暂存区发布全量候选

按管理员确认的范围，在原执行目录补齐 2015-05-20 的 Silver 候选和 2026-02-03 的 Raw、Silver 候选。2015-05-20 的 Raw 候选已含核定值。更新这两天的逐日回执、候选校验结果及封存摘要后，沿用原执行标识发布。其余日期直接使用原候选。文件发布按日先 Raw 后 Silver，逐份原子替换并读回。[本次发布方式和恢复](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-factor-refresh-publish-20261125)

北京时间 2026-11-25 14:53，正式发布和读回完成。覆盖 3,134 个交易日，Raw 和 Silver 各替换 3,133 份文件，各核验一份同值文件，阻塞日期为 0。复查专项补齐的六个键，两层值与已核定源值一致。DG 事件写入为 0。

## 17. 2026年12月3日天广实复权因子补齐

管理员授权在 Tushare 返回同日真实值后先补 Raw，再重跑原 Silver job。单代码查询确认 `920319.BJ` 当日复权因子为 `1.0`。单日整分区对账显示源端新增这一条，同时修订 5,401 条已有值。按[修复 LLD §28](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-factor-20261203-one-key)只补已确认的一条 Raw，再以完整覆盖和两层值一致验收。

北京时间 12 月 4 日 00:22:01 验收通过。Raw 新增天广实一条，原有 5,587 条逐值保留。Raw、Silver 各 5,588 行，天广实的因子均为 `1.0`，两层合计七项原检查通过。

<a id="adj-revision-plan-20261213"></a>

## 18. 修正已发布的股票复权因子（第一步）

**目标。** 让本地股票日线、分钟线用到的股票复权因子与核定的 Tushare 同日数据相符。仅处理 DG 的 `raw_tushare_adj_factor` 与 `silver_adj_factor`。管理员于 2026-12-13 确认本节的处理范围和 §19 的维护原则。§16、§17 记录的是当时取数和验收的结果，保留原文。

### 18.1 为什么需要修正

股票详情按「不复权价格 × 行情当天的股票复权因子 ÷ 该股最新可用的股票复权因子」换算价格。以宁德时代 `300750.SZ` 为例，2026-12-03 不复权收盘价为 211.65 元。固定 12 月 11 日的基准值 1.9568，湖中 12 月 3 日的 1.8928 会算出 204.73 元，按本次源值 1.9568 算出 211.65 元。两者相差 6.92 元。这里只把结果展示到分，计算不提前舍入。

[日线和分钟线的读取入口](../../../src/foundation/clients/local_lake/technical_indicator_price_locator.py)与[价格换算](../../../packages/technical_indicators/src/goldenshare_technical_indicators/sources/price_adjustment.py)直接使用 Silver。日常任务检查文件、股票覆盖和两层是否一致。两层保存了同一批旧值时，这些检查仍可能通过。§17 当时只批准补天广实一条，12 月 4 日观察到的 5,401 项源值变化没有一并写回。12 月 13 日再次取数，12 月 3 日已有 5,402 项差异。两次观察分别保留，无法仅凭数量判断某个值具体何时被修订。

### 18.2 修哪些、保留哪些

以正式交易日历选取 **2026-11-19 至 2026-12-11 共 17 个交易日**。覆盖 11 月 25 日历史修复前后的交界、两只股票连续差异的起点和 12 月 10 日、11 日的对照。12 月 13 日按股票和日期核对的结果如下。Raw 与 Silver 分别核对，表中同一股票同一日只计一次。

| 交易日期 | 同日都有、数值不同 | 本地有、源端此次少返回 | 拟处理 |
|---|---:|---:|---|
| 11 月 19 日、20 日 | 0 | 5 + 10 | 原值保留，记录原因 |
| 11 月 23 日至 12 月 2 日，8 个交易日 | 8 × 2 = 16 | 0 | 核对 `600185.SH`、`600567.SH` |
| 12 月 3 日 | 5,402 | 0 | 核对当日全部差异，包含上述两股 |
| 12 月 4 日至 9 日，4 个交易日 | 4 × 2 = 8 | 0 | 核对上述两股 |
| 12 月 10 日、11 日 | 0 | 0 | 验证同值文件保持原样 |
| 合计 | **5,426** | **15** | 以正式准备时的逐键差异确定发布清单 |

### 18.3 休市期间如何修正和验收

1. 按[原历史维护流程](#adj-factor-history-refresh-plan-20261125)办理这次修正。12 月 12 日、13 日休市，计划利用本轮休市剩余时间。发布前看一遍同日写入任务，确认没有冲突就按原流程执行，不新增并发控制或停用日更。若跨到开市日，重新核实当时的任务和文件，按已有检查点接续。
2. 正式准备时按日重新取数。只改双方都有且值不同的键，少返回的保留原值，新增和身份冲突单列。按本次观察预计两层各换 13 份、各保留 4 份。先核对实际清单再发布，不能按预计数量凑数。这次一次性修正与第二步启用后的自动维护分别执行。
3. **保留原 DG 物化、检查事件和原业务日的日报。** 用本次差异清单和正式文件读回证明修正结果，不登记替代历史的事件，不让旧日报为新文件背书。12 月 3 日与 11 日原日报引用的股票生命周期版本不同，事后按最新版本补登记无法保证与当时的输入相符。
4. **每个目标日分别回答两个问题。** 第一，正式文件是否按本次核定的源数据正确写入。第二，写完后重新获取的同日源数据是否又有变化。后者若变化，保留第一次发布成功的记录，将新差异另行处理。若复查失败，显示「最新源值未核实」。不得把失败等同于同值，也不得在同一次运行中反复改写。
5. 按同一基准复算日线、分钟线和五日均价，复核未变化股票、正常除权及少返回样本。详见[详细设计 §29](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-revision-fix-20261213)。

<a id="adj-revision-published-20261213"></a>

### 18.4 第一步正式结果（2026-12-13）

**文件验收通过。** 2026-11-19 至 2026-12-11 共 17 个交易日，正式准备时逐键确认了 §18.2 的全部差异。Raw、Silver 各修正 5,426 条，涉及同一批股票和日期。两层各替换 13 份文件、保持 4 份原样，34 份均已读回。没有增删记录。11 月 19 日和 20 日源端少返回的 15 条按原值保留，不能据此认定源端确认了这些值。

**发布后复查通过。** 对改动的 13 天重新取得 72,631 条同日源记录，与两层正式文件逐键一致。其余 4 天未安排第二次请求。以 12 月 11 日为基准，宁德时代 12 月 3 日日线和最后一分钟前复权收盘价均为 211.65 元，五日均价为 215.828 元。

逐日结果、执行标识、检查及行情读回见[修复 LLD §29.5](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-revision-accepted-20261213)。本批没有遗留修正或复验任务。第二步启用前仍要按实际启用日期核对期间应查的交易日。

<a id="adj-revision-monitor-plan-20261213"></a>

## 19. 持续复查和自动修正（第二步）

**目标。** 在 DG 中发现同一股票、同一交易日的复权因子后来发生的修订，自动改正已有合法数值，把需要人工判断或未能修好的事项交给运营。保留 §7–9 当日更新、最近 10 个交易日补缺和原检查。相邻交易日的复权因子不同可以是正常除权，只有重新取得**同一天**的值才能判断是否发生历史修订。

### 19.1 什么时候查

以下 T 指股票复权因子的原交易日，间隔按正式上交所交易日历计算。

| 已确认的安排 | 目的与证据 |
|---|---|
| T+1 复查 | 捕捉初次发布后很快发生的变化。12 月 3 日的数据到 12 月 4 日凌晨已有大量差异。 |
| T+14 再查 | 11 月 25 日封存的 11 月 24 日响应中，`600185.SH` 和 `600567.SH` 分别为 7.3040 和 4.2141，12 月 13 日再查分别为 7.3041 和 4.2138。仅查 T+1 会漏掉这种后续修订。14 为本次样本 11 月 23 日至 12 月 11 日相隔的交易日数，作为较晚复查的初值。 |
| 定期核对更早历史 | 14 个交易日之后仍可能有变化。建议按自然月安排一次较晚核对，在每个交易日分摊取数。具体日期范围、频率、请求额度和运行时间在有界测量后确定，见[详细设计 §30.1](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-revision-monitor-20261213)。 |

两个取数时点只能说明这段时间内源值发生过变化，无法确定具体修改日。定期核对的具体参数尚未批准，不默认扫描全历史。统计各次首次发现、再次修订、请求和耗时，核对不足时再调整覆盖范围。

### 19.2 哪些自动修，哪些交给人

| 当日完整核对结果 | 处理 |
|---|---|
| 同一键已存在，源值合法、身份相符且数值不同 | 自动核定差异、生成候选、逐层校验、发布及复验。保存旧值、新值、来源、时间和版本。没有按股票数或变化比例另设人工门槛。 |
| 源端少返回本地已有键 | 保留原值，记录退市、停牌等已核实的事实及未核实原因。沿用决定的条件见 §19.5。不能推定原值正确，也不跨日填值。 |
| 源端新增、本地缺键或生命周期冲突 | 逐键转人工，不擅自插行或删除。若未决项影响正式文件通过原有检查，保留该日候选并说明原因。 |
| 空日、分页不完整、日期错误、重复、非有限或非正数 | 不发布该日，说明是哪一页或哪条记录不合格。 |
| 文件身份变化、校验或发布失败 | 停在已确认的步骤，保留回执，先核实已提交的层。股票生命周期文件换版时按 §19.5 重新核定，禁止强行发布旧候选。 |

**验收沿用 §18.3。** 写入成功后源端再改，建立下一次处理事项。源端恢复到原值且本地无需写入时，直接记录同值核验。修正作业保留自身运行记录，不补写原资产历史事件。下游是否需要重算另行决定。

### 19.3 跨日跟踪、展示和通知

**只带着未解决的问题往后走。** 例如 12 月 4 日发现 12 月 3 日宁德时代复权因子需要处理，12 月 7 日日更通过不代表 12 月 3 日已经修好。12 月 7 日仍可看到原交易日、首次发现日、当前进度和上次失败原因。再次发现同一问题时更新进度，不多记一次。解决后在当次报告保留处理结果，下次不再带入未结清单。原日报仍保留它生成时看到的情况。

- [Wealth 数据审计](dagster-daily-data-audit-wealth-data-center-plan-v1.md#adj-revision-wealth-plan)在股票复权因子条目显示复查目标日、差异股票数、自动修正数、待人工、修正失败和复验未完成数。区分当天交付与历史问题，不用历史差异改变当天的齐备结论。
- [飞书提醒](dagster-daily-data-audit-feishu-notification-plan-v1.md#adj-revision-feishu-plan)只涵盖需人工处理、修正失败、复查失败及已送达异常的恢复。正常自动改值不发消息。未解决问题不会因为重复复查、跨日或日报重算重复通知。
- 清单按原交易日、股票代码和具体事项跟踪。处理结果取自核对与发布回执，飞书发送成功只证明消息已送达。清单与恢复见[§19.5](#adj-revision-tracking-plan-20261213)，展示和通知按[详细设计 §30](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-revision-monitor-20261213)后续接入。

**交付顺序。** [第一步](#adj-revision-published-20261213)已验收。第二步按[修复 LLD §30](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-revision-monitor-20261213)先核对开发前提，再按批准范围开发与隔离验证。第一步的执行授权仅覆盖本批，第二步正式写入、启用自动维护或发送飞书均需另行授权。本次不改变 Prod、周月线、交易助手、旧预计算任务或股票技术指标文件。

<a id="adj-revision-development-plan-20261213"></a>

### 19.4 常规复查、改值和复验（2026-12-13，已通过隔离验证）

本轮已实现 T+1、T+14 的复查、自动改值、发布读回及独立复验。作业按计划复查日分别保存两个目标日的处理结果，单日取源或发布失败不取消另一日的核对。隔离测试验证了源端少返回时保留原值、缺键转人工、集中修正 5,402 条及中断后只恢复未完成步骤。跨日跟踪见 §19.5。日报与 Wealth、飞书、较早历史分摊及正式启用随后推进。

§18.4 已证实正式账号能完成这批单日请求，未测出日更时段的共享剩余额度。当前股票复权因子请求入口没有返回账号余量，周月线专项的限频参数不适用于这里。正式时刻待核定，本轮只验证默认关闭的调度定义，未核定时间前不注册定时触发。实施和验收见[修复 LLD §30.6](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-revision-development-20261213)。

<a id="adj-revision-tracking-plan-20261213"></a>

### 19.5 跨日跟踪和恢复（2026-12-13，步骤 1 至 5 已通过隔离验收）

**目标。** 复查作业下次运行时，能找到此前漏查、只修了一部分或仍需人工判断的事项，接着上次完成的步骤处理。运营能分清本次做了什么、哪些已经解决、还剩什么。沿用 §19.1–19.3 的业务规则，具体实现和测试见[修复 LLD §30.7](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-revision-tracking-20261213)。

**每次怎样处理。** 复用现有股票复权因子复查作业，在 DG 作业结果中分别保存最近一次确认的未结清单和仍可沿用的保留决定引用，并保留每次处理的证据。一次运行可以有一天失败、另一天已修好，也可以有同一天一只股票修好、另一只仍需人工判断。逐日、逐股合并，不能用整个作业的成败替代这些结论。

| 上次停在哪里 | 本次处理 | 何时移出未结清单 |
|---|---|---|
| 漏查或取数失败 | 按原计划日补查。无法确定股票范围时只记整日问题，数量未知。 | 该次完整核对已经完成。发现的股票问题逐项接着跟踪。 |
| 只完成部分写入 | 核实 Raw、Silver 的实际写入情况。原条件仍成立就接续。股票生命周期文件已换版时按下文重新核实。 | 已写对的层不重复替换。两层读回通过后，保留原事项直到最新源值复验有结论。 |
| 文件已修好，最新源值未核实 | 只复验原交易日，不重复改写。 | 确认同值就结案。若源端再改，保留原修正成功记录，新差异留给下一轮。 |
| 缺键、身份冲突或少返回 | 缺键和身份冲突交人工。少返回保留原值，按下文判断能否沿用原决定。 | 已核定保留的事项单列，不算源值一致。缺少处理依据的仍待核实。 |

**股票生命周期文件换版后怎样恢复。** 例如 Raw 已修好，Silver 尚未完成，期间股票基础信息日更替换了股票生命周期文件。先查明两层实际提交了什么。能够确认时，按最新生命周期重新核实原交易日的股票范围，重新取该日源数据，另做修正计划。仍符合 §19.2 的已有记录自动改值，只修仍有差异的层。缺键、身份冲突或此前写入无法查清的交人工。两层已经发布、读回且版本未变，只欠复验的，仍只补复验。

**何时沿用人工保留决定。** 同一交易日、同一只股票持续少返回，缺失情况、两层原值及核定依据均未变时，沿用原决定，不再请运营审核。源端恢复返回时，按同值或差异分别处理，原决定停止沿用。恢复后又缺失，另记新问题。原值、身份或相关事实变化时重新核对，证据不足时保留原值待核实。

**恢复顺序和范围。** 先找回中断前已经完成但还没汇总的结果，再核实未完成的发布、补复验，最后处理其余补查和当次到期日期。同一原交易日有多个复查理由时合并处理。指定单日续跑只处理该日。某天未解决不拖住其他有完整依据的日期。

**运营输入已确认。** 两项均按需提供，日常运行自动接续。

- `first_planned_date` 取 **2026-12-14**，是首个应查的计划日。首次交接从 §18.4 的零未结事项接续，合并交接前的单日补查，逐项查漏。即使正式启用较晚也保留这个起点。当天应查 12 月 11 日和 11 月 24 日，均按原计划复查，不重刷整批 17 天。
- `manual_decision` 每次只登记一项人工决定和依据。处理同一天的一只股票，其他股票和同一只股票的其他事项均保持原状。

**本步验收。** 在隔离环境验证换版后重新核实、保留决定沿用与失效、首次交接、单项结案和中断恢复。重复或迟到的回执不能重复计数或误结案。清单合并按前次摘要和本次涉及日期读取证据，不扫描全部历史。起点不代表已启用调度。本步不执行正式修正，不改日更、日报、Wealth、飞书、股票周月线或更早历史的定期核对安排。

**步骤 1 已通过隔离验收（2026-12-13）。** 复查作业已能保存每次执行范围、逐日回执和未解决问题清单。周五文件修正成功但复验失败，周一处理其他日期时仍能看到原问题。指定原交易日补验后，问题从清单移出，周五的记录仍可查。重复提交原补验不会再次结案。详见[修复 LLD §30.7.7](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-revision-tracking-step1-20261213)。

**步骤 2 已通过隔离验收（2026-12-13）。** 首次常规交接显式传入 `first_planned_date=2026-12-14`。交接后，常规复查先接续未完成的发布，再补复验，最后处理需要重新取数的日期及当天到期日期。指定补查只处理指定交易日。同一交易日有多个复查理由时，核对过日期、范围和文件版本的一套新响应可同时交代这些理由。

隔离模拟 12 月 16 日首次交接，应查 6 组。此前已查过 12 月 14 日计划中的 12 月 11 日，扣除后还需 5 组。本次处理当天到期的 2 组，另 3 组按原计划日和交易日登记待补。停机期间的集中补查范围和共享额度未核定，未集中取源。详见[修复 LLD §30.7.8](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-revision-tracking-step2-20261213)。

**步骤 3 已通过隔离验收（2026-12-13）。** 模拟 12 月 11 日的股票复权因子 Raw 文件刚替换就中断，随后股票生命周期文件换版。恢复时核实 Raw 已经写对，重新取数后只替换 Silver，再独立复验。若日更已经修好 Silver，核实日更凭证和文件后只需重新比较一次。两层都已按原计划写好并读回的，只补欠缺的汇总和复验。无法证实旧提交的日期保留待人工核实，其他日期继续。详见[修复 LLD §30.7.9](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-revision-tracking-step3-20261213)。

**步骤 4 已通过隔离验收（2026-12-13）。** 运营指定原计划日、交易日和一项已核定的股票问题。登记保留原值、核定无须改动或另行修正已验收的结论。只改这项的状态，保留其他待办和依据。后续按首次比较和独立复验的先后逐股核对，证据缺失先保留待核，源端恢复后再次少返回另记新事项。模拟 11 月 20 日的 10 项原保留决定，其中一只恢复返回后另外 9 项继续有效。人工登记、中断和接续都没有请求源数据或改写股票复权因子文件。具体输入和验收见[修复 LLD §30.7.10](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-revision-tracking-step4-20261213)。

正式环境未交接、未注册定时复查。首次复查仍从 2026-12-14 算起。

**步骤 5 的验收范围。** 以步骤 4 提交后的复查作业为准。在同一个隔离实例中连续验证首次交接、同日多股、人工决定、未完成发布、生命周期换版和连续中断后的恢复。另按 §18.4 的单日规模验收常规比较、两日改值、集中改值后复验失败、跨日恢复和独立读回。按次核对请求、替换、清单和成本，不启用正式复查。验收方法见[修复 LLD §30.7.11](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-revision-tracking-step5-20261213)。

**步骤 5 已通过隔离验收（2026-12-13）。** 修复 LLD §30.7.6 的八组要求均通过。连续两次中断后，已经完成的复验只结案一次，已修好的 Raw 保持不变，只补修 Silver。同一天另一只股票的待办和已核定的保留决定均未丢失。两批各 5,402 项均在下一计划日完成自动补验，其中一批在补合并中断后重启。逐股核对后未结 0 项，未重复替换文件。

每个目标日合成 5,588 条，两个目标日同值时耗时 0.2417 秒、取源 2 次。两日各改一只时耗时 0.3664 秒、取源 4 次、替换 4 份文件。补验一批 5,402 项并处理两个新日期耗时 0.3961 秒、取源 3 次、替换 0 份。每种情况单次隔离实测，使用替代源。正式接口余量、补查范围和运行时刻仍须单独核定。这次验收只覆盖复查作业，日报接入另见 §19.6。

<a id="adj-revision-report-stage"></a>

### 19.6 日报、Wealth 和飞书接入顺序（2026-12-13，方案已确认）

运营要能从同一份日报判断股票复权因子当天有没有交齐、历史文件有没有修好、最新源值有没有核实。前一项仍由资产交付和质量检查判断，后两项由 §19.5 的复查作业提供依据。比如文件已修好但复验请求失败，当天仍可齐备，历史问题显示「文件已修正，复验失败」，下一步只补复验。

| 顺序 | 本步交付和进入下一步的条件 |
|---|---|
| 1. 日报取证和刷新 | 同一处理日多次复查、跨日待办、部分失败和迟到回执均进入同一版日报。先核对原有资产行和统计不受影响，再验收中断、重复刷新和成本。见[日报方案 §13.1](dagster-daily-data-audit-wealth-data-center-plan-v1.md#adj-report-plan-details)。 |
| 2. 本机 Wealth | 日报列表和两层详情读取相同版本。验收旧日报、授权、未知数量和刷新切换，页面只读。见[日报 LLD §23](dagster-daily-data-audit-low-level-design-v1.md#adj-revision-wealth-lld)。 |
| 3. 飞书隔离回放 | 使用同版日报按原交易日合并，核对持续、撤回、已送达后的恢复和再次发生。见[提醒方案 §6.1](dagster-daily-data-audit-feishu-notification-plan-v1.md#adj-notice-plan-details)。 |

已确认休市归属、当天齐备与历史结论分别展示、按原交易日和类别判重。步骤 1 已通过[日报生成、刷新和恢复的隔离验收](dagster-daily-data-audit-low-level-design-v1.md#adj-report-acceptance)。步骤 2 已通过[本机 Wealth 读取和页面隔离验收](dagster-daily-data-audit-low-level-design-v1.md#adj-report-wealth-acceptance)。步骤 3 已完成[飞书隔离回放](dagster-daily-data-audit-feishu-notification-low-level-design-v1.md#adj-notice-acceptance)，未向飞书发送消息。此次不改变原计划复查日、源请求、自动修正条件或正式运行状态。正式交接、启用复查、真实试发和配置定时投递均另行批准。

<a id="adj-revision-live-20261214"></a>

### 19.7 股票复权因子正式交接和定时复查（2026-12-14 已启用）

**先保证已交付的股票复权因子能持续复查。** 以 §18.4 的验收结果为起点。12 月 14 日已通过[首次正式交接](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-revision-handoff-20261214)。重新向 Tushare 查询的 12 月 11 日 5,590 条和 11 月 24 日 5,586 条均与 Raw、Silver 一致，4 份正式文件均未改写。原 15 项保留决定继续单列，未结事项为零。日更照常运行。

**定时复查安排已确认。** 从 12 月 15 日起，每个上交所开市日北京时间 00:14 复查。只查该日之前第 1、第 14 个交易日，按原顺序最多另续办 1 个未完成日期。每次定时作业最多发起 6 次源请求，含分页、失败请求和独立复验。未处理完的保留为待办。停机漏掉且从未查过的日期仍按 §19.5 登记，未经核准不批量取数。选择时间和额度的依据、故障恢复及验收见[修复 LLD §30.10](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-revision-schedule-20261214)。

**分别验收。** 复查作业按 §19.2 核对、发布、复验和登记待办，完成与否以正式运行和逐日回执为准。日报、Wealth 和飞书读取已有结果，单独处理漏跑提示和通知启用。股票周线、月线历史行情重刷及 T+14 之后的定期复查另行安排。上述工作均不作为本次定时复查的启用条件。

<a id="adj-revision-older-plan"></a>

### 19.8 T+14 之后的股票复权因子复查（2026-12-14，隔离验收通过，未启用）

**要解决的问题。** 例如 11 月 30 日的股票复权因子按当前计划在 12 月 1 日和 12 月 18 日各查一次。假如源端在 12 月 18 日核对后又改了值，Raw 和 Silver 可能同时保留旧值，现行日更和两层互查都无法发现。在整月都过了 T+14 后，再按原交易日取一次同日数据。每个获准的交易日只追加这一轮。之后收到明确更正线索再单独核实，不每月重读全部历史。

**证据的限度。** 12 月 13 日修正的 17 个交易日里，11 月 19 日和 20 日距原交易日分别已经过 16、15 个开市日。这两天没有改值，但有 15 条因退市或全日停牌等原因核定保留，不能说所有值都得到了最新源确认。11 月 23 日距原交易日恰好 14 个开市日，查到 2 条改值。以上没有一组是先在 T+14 核对同值、之后才发现改值的配对样本。更晚修订的发生率和收益都还不知道，不能据此要求全历史重刷。11 月的 21 个交易日中，只有 11 月 24 日至 30 日的 5 个交易日能对应到正式交接以来的 T+14 计划。截至 12 月 14 日，只有 11 月 24 日已经核实。首批可以核对全月的文件差异，判断 T+14 之后有没有再改值时，只统计能找到前次源值的同日同股记录。详见[修复 LLD §30.11](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-revision-older-lld)。

**2026-12-14 管理员已确认以下三项。**

| 决定 | 执行范围及理由 |
|---|---|
| 从哪天开始、以后查几次 | 首批只查 2026 年 11 月 2 日至 30 日的 21 个交易日，各追加一轮。这个月跨越修复 LLD §26.12 历史维护和 §29.5 近期修正的交接，既有改值也有核定保留。分区均已登记且两层文件存在。按现有日历，最早可从 2027 年 1 月 4 日开始。查完即停，评审结果后再决定是否按月继续。 |
| 什么时候查、每轮查多少 | 沿用开市日 00:14 的原作业。先完成原有常规工作和获准续办，再用余量查最多 2 个历史日期。全轮最多主动处理 4 个不同日期，仍只允许合计 6 次源请求。若原有工作占 3 日，至多追加 1 日。额度不足的顺延，不承诺月底清零。这样无需新增定时项，也不挤占原有核对。 |
| 发现差异怎么办 | 首批只读比较，给出各日结果、请求量和有无既往同日依据，不从首批直接自动改值。核实收益及误判后再单独批准历史自动修正。届时沿用现有合法值修正、独立复验和人工处理规则。历史任务不自动重刷股票周线、月线。 |

**为什么有时要多查第 2 天。** 按 12 月 14 日本机上交所日历，11 月有 21 个交易日，次年 1 月可用 20 天。每天只多查 1 个日期，1 月末就会余下 1 天。如果后续按月继续，12 月的 23 个交易日分给次年 2 月的 14 个开市日，到 2 月末合计余下 10 天。假设每天常规用 2 次请求、每个历史日期只用 1 页，1 月有 1 天、2 月有 9 天多查第 2 个历史日期即可完成这两批。后续月份仅作测算。实际发生分页、修正或续办时按剩余额度重新计算。

**与现有审计的关系。** 月度排期只决定哪天再向源端核对，进度和结果保留在复查作业内。首批只读观察不改变原日报、待办、人工保留决定或飞书状态。今后即使批准自动修正，历史复查也不能被当成常规复查已执行或已恢复的证明。实际需要处理的异常沿用原交易日归属。暂未排到的日期不报「应查未运行」。

**当前状态。** [步骤 1 日期和上限](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-revision-older-step1)已实现。用正式日历回放 2027 年 1 月，在每天按计划完成的假设下，20 个开市日分配完 11 月的 21 个交易日，没有漏选或重复。[步骤 2 只读比较](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-revision-older-step2)已接入，隔离作业验证了常规日期照常修正和复验、历史日期只留核对结果。首次取数失败的历史日仍待查，已完整比较的日期不重复取数。[步骤 3 中断恢复](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-revision-older-step3)已通过隔离验收。中断后保留完整回执，未写完的日期从第一页重查，证据损坏时只暂停相关日期。连续四个业务日的隔离回放确认，历史结果不抵漏跑，原计划的两日都补齐后才生成恢复卡。

**[步骤 4 整体验收和性能对照](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-revision-older-step4)。** 复核 12 月 14 日正式交接，11 月 24 日的 5,586 只股票、12 月 11 日的 5,590 只股票在 Raw 和 Silver 两层重算的数值摘要都匹配当时的源响应。11 月只有 24 日已有 T+14 依据。其余四次可供对照的原计划在 12 月 15 至 18 日，均未到期。当前还无法判断 T+14 以后实际有多少改值。

三组隔离对照均在模拟 1 月的 20 个开市日完成 21 日历史核对。常规工作用完 6 次时历史日期顺延。写完历史回执后中断，重试没有重新请求源。每组多 21 次替代源调用，1 月累计增加耗时的中位数为 0.901 秒。数字不含真实网络等待。历史复查仍关闭。§19.7 继续生效。若首批核实后不继续，保留结果，原有日更、常规复查和续办照常执行。

**首批启用确认（2026-12-14）。** 管理员已确认请求额度够用，同意按上述范围推进。核实 12 月 15 至 18 日常规复查的实际运行和逐日回执，复核日历、分区和请求使用情况后，计划从 2027 年 1 月 4 日起随原作业只读复查 11 月。按每天运行一次、每个日期一页、没有额外续办或复验估算，1 月常规 40 次，历史新增 21 次，共 61 次。6 次是单次作业合计上限，不能据此推算其他作业共享的每分钟可用额度。生效日尚未写入，详见[启用前核对](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-revision-older-activation)。

## 20. 2026-12-18 泓毅股份复权因子补齐

管理员要求先补数据。按 §17 同类单键修复和[修复 LLD 第 31 节](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-recovery-20261218)处理。泓毅股份 `920097.BJ` 当日上市且有成交，Tushare 单股单日返回唯一复权因子 1.0。仅补这条原始记录，保留其余 5,582 条，再生成同日 Silver。验收看两层键值、当日覆盖和全部七项原检查。不重抓整日、不处理其他改值、不启用停用的下游。

12 月 19 日，单键补齐和 Silver 生成完成。原始文件仅增加泓毅股份当日复权因子 1.0。两层各 5,583 行，逐股日期和值一致，七项原检查通过。

<a id="adj-daily-completion"></a>

## 21. 股票复权因子日更自动补齐（2026-12-19）

管理员确认先补设计、再开发及隔离验收。正式环境启用单独执行。第 9 节的早盘下载、上海时间 09:30 起检查、最近 10 个目标交易日、分区注册及第 8 节的七项检查保持。第 19 节的历史修订继续处理已交付数据。以下仅处理日更尚未生成 Silver 的交易日。

12 月 18 日 09:35 原始下载成功，5,582 行。盘后生命周期确认应有 5,583 只，缺少当日上市的泓毅股份。17:13 首次生成 Silver 失败，之后 40 次评估均沿用原日期运行键，没有新运行。12 月 3 日天广实同类补齐时重新下载整日还发现 5,401 条已有值发生变化。早盘之后源端具体何时补齐无法从这两次复查推断，保持早盘时点，逐股补缺并保留原值。

1. 原始文件通过原检查、股票基础信息及目标日生命周期就绪后，按第 15 节核对当日应有股票。对正常股票、当日新股、多只缺失使用同一规则。没有缺失时不增加源请求。
2. 原始作业单独查询缺失股票的当日真实值。全部取得、校验原值逐条不变且缺失清零后才原子发布。空返回继续等待，非法响应、重复、身份或日期冲突均不发布。禁止默认填 1、跨日取值、覆盖整日下载结果或借机修订已有值。
3. 原始作业完成后由标准层传感器继续提交同日作业。旧失败运行不吞掉补齐后的新请求。在途不重复提交。逾期时日报说明补数时发现的缺口。保留已有 Silver 的安全重建规则、旧日人工规则及下游前复权、历史复查和报表状态合同。

执行范围、请求量推导及回归清单见[详细设计第 32 节](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-daily-completion-lld)。

管理员于 12 月 19 日重载正式 DG。两个传感器首次自然评估均确认截至 12 月 18 日的最近 10 个目标交易日齐备，没有重复提交作业。12 月 18 日两层股票复权因子文件均与补齐时一致。此次没有遇到缺股，详见[重载验收记录](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-reload-20261219)。
