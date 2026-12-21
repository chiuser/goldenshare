# Dagster 股票涨跌停资产接入方案

状态：保留资产族接入设计与历史调研。旧湖初始化路线已撤回。

2026-12-21 · M11.4 已通过[东方财富最强板块统计专项方案](dagster-dc-board-strength-plan-v1.md)和[低层设计](dagster-dc-board-strength-low-level-design-v1.md)评审。管理员已确认 2026-05-27 为历史起点，首批用概念分类 v3 和行业层级 v2 回看当日成分。三日成分修订与[八项历史检查复核](dagster-dc-board-data-onboarding-plan.md#dc-history-review-formal)已验收。第 17、18 节保留当时试算与修订前证据。最强板块统计已通过 [M11.5 单日计算与隔离验收](dagster-dc-board-strength-low-level-design-v1.md#10-m115-开发与独立验收)和 [M11.6 DG 接入与每日审计隔离验收](dagster-dc-board-strength-low-level-design-v1.md#strength-dg-acceptance)。首日仍未设定，尚未回填历史或启用调度。

2026-12-13 · M9 的[同花顺涨跌停榜单专项方案](dagster-limit-list-ths-onboarding-plan-v1.md)和[低层设计](dagster-limit-list-ths-onboarding-low-level-design-v1.md)已通过，开发和隔离验收已完成。通过 DG 公共下载组件按交易日和五类榜单直接取数，M9.3 已完成 2023-11-01 至 2026-12-11 的两层历史文件写入和独立验收，M9.4 已登记并独立核验 756 个分区、1,512 条物化和 1,512 条成功检查，M9.5 已启用分区登记与 19:30 日更，从 12 月 14 日起纳入每日审计，待交易日验收。本文中该接口的 Prod 日更、按三个市场分拆为 15 路、查询辅助键及覆盖规则仅保留为历史依据。M9 未新增连板天梯和最强板块统计接口。

2026-12-13 · M10 以[收盘封板与连板天梯自主计算方案](dagster-stock-limit-streak-plan-v1.md)和[低层设计](dagster-stock-limit-streak-low-level-design-v1.md)为准。M10.2 已完成 713 个交易日的两轮核对，`limit_step` 仅作独立对照。官方 14,246 条全部复现，自主计算另有 2025-10-22 ST华通 2 板，管理员已核实该股确为 2 连板。M10.3 已实现自主计算。M10.4.2 已写入并独立核验 713 份正式 Gold 文件，14,247 条天梯明细的排序摘要与 M10.2 一致。M10.4.3 的 713 条物化与 713 条绑定检查已独立验收。M10.5 已完成 12 月 14 日起的日更和每日审计配置及隔离回归，管理员重载后已启用连板天梯传感器，待首两个开市日验收。下文的连板天梯源表、日更和双层接入设计保留为历史调研，未作为 M10 实现。最强板块统计另行评估。

2026-12-13 · [M11 最强板块统计独立审计](#16-m11-最强板块统计独立审计2026-12-13)完成单日全板块核对及 47 日榜单抽查。[M11.1 最强板块统计双排名试算](#17-m111-最强板块统计双排名试算)已用 112 个交易日比较东方财富概念和二级行业两种排名。DG 采用自主计算方向，暂不接入同花顺最强板块统计，[M11.2 历史板块成分与分类审计](#18-m112-历史板块成分与分类审计)建议从 2026-05-27 起试算，正式历史范围和成分修正待确认。

2026-12-04 专项评审入口：每日涨跌停价格和每日涨跌停名单分别以[每日涨跌停价格专项方案](dagster-stk-limit-onboarding-plan-v1.md)和[每日涨跌停名单专项方案](dagster-limit-list-d-onboarding-plan-v1.md)讨论。下文关于这两项的 Prod 日常来源、字段投影、名单按交易所分批、零行规则和 sensor 意见均为历史口径。其余接口参见上方更新及后文历史记录。

2026-09-05 的 M5 清退纠偏沿用当时调研。M9 至 M11 的实际进度以上方记录和相应专项方案为准。

## 1. 目标

把股票涨跌停相关 Tushare 数据集接入 Dagster 新湖，先完成 raw / silver 两层资产设计：

| 业务数据集 | 计划 raw 资产 | Tushare 接口 | 旧湖目录 |
|---|---|---|---|
| 每日涨跌停价格 | `raw_tushare_stk_limit` | `stk_limit` | `raw_tushare/stk_limit` |
| 连板天梯 | `raw_tushare_limit_step` | `limit_step` | `raw_tushare/limit_step` |
| 涨跌停列表（新） | `raw_tushare_limit_list_d` | `limit_list_d` | `raw_tushare/limit_list_d` |
| 涨跌停榜单（同花顺） | `raw_tushare_limit_list_ths` | `limit_list_ths` | `raw_tushare/limit_list_ths` |
| 最强板块统计 | `raw_tushare_limit_cpt_list` | `limit_cpt_list` | `raw_tushare/limit_cpt_list` |
| 开盘啦榜单 | `raw_tushare_kpl_list` | `kpl_list` | `raw_tushare/kpl_list` |

本方案只定义资产接入路线和关键口径，不实现代码、不注册 Dagster Definitions、不写新湖、不触发 job/sensor/backfill。

核心目标：

1. 历史初始化禁止读取旧湖；从获准 prod 只读源或 Tushare 重新审计完整历史可达性、分页/配额和读取预算，缺失来源不能假定可用。
2. 日常 prod DB 来源方向保留；历史起止范围及来源切分必须重新确认，不再使用 2026-05-15/16 作为旧湖与 prod 的固定接缝。
3. Tushare API 保留为人工备用和受控修复入口，不作为日常默认来源。
4. raw 层保持 Tushare 源字段契约，不做业务过滤。
5. silver 层负责日期标准化、类型标准化、去重和业务质量 checks。
6. 不把来源路径、source method 或系统 metadata 写入 Parquet 业务字段；新事件只使用当前代码支持的来源，禁止恢复旧湖来源枚举。

## 2. 依据

### 2.1 代码与规范依据

已阅读并对齐：

| 文件 | 结论 |
---|---|
| `AGENTS.md` | 新增数据集必须先做源接口真实行为验证；禁止猜测式编码。 |
| `lake_console/orchestrator/AGENTS.md` | Dagster 设计必须先确认方案；正式资产必须走长期命名、schema contract、checks、job/sensor 边界。 |
| `lake_console/orchestrator/CODING_STANDARDS.md` | 正式 asset 必须注册 definition column schema；materialization metadata 只记录 observed columns。 |
| `lake_console/docs/design/dagster-asset-schema-contract-design.md` | 新增 raw/silver asset 必须在 `asset_column_schemas.py` 注册字段契约。 |
| `lake_console/docs/design/dagster-run-key-governance-low-level-design.md` | 后续如新增 sensor，run key 只做幂等身份，必须使用统一 builder；禁止从 run key 反推执行参数。 |
| `lake_console/docs/templates/dagster-dataset-onboarding-template.html` | 新数据集接入先审计获准来源、Tushare 文档与 MCP 实测，完成分区/路径/checks/job/sensor 及模板 7A 预算。 |

当前代码审计结论：

1. `lake_console/orchestrator/src/orchestrator/defs/assets/**` 中尚无上述 6 个涨跌停相关 Dagster asset。
2. 已有通用能力可复用：
   - 正式历史构建 / event 补录经验：`defs/bootstrap/**` 只复用经过语义审计的现行 helper，旧 spec/executor 已删除
   - Tushare 分页拉取写 raw：`defs/tushare_api_io.py`
   - prod DB 只读资源：`ProdPostgresResource`
   - schema contract：`defs/run_contracts/asset_column_schemas.py`
   - asset/check/job/sensor 分层组织。
3. 分钟线 `stk_mins` 已实现“双来源写同一套 raw asset”的长期模式：默认日常从 prod DB 只读抽取，Tushare 作为人工备用；涨跌停资产族可以复用这个模式，但不能新建 `*_from_prod` 平行资产。
4. 历史大批量可参考 `adj_factor` / `stk_mins` 的 runless event 补录经验；正式实现时必须新增涨跌停资产族自己的专用 helper / CLI，不能把已有数据集专属函数当通用入口硬套。

### 2.2 Prod DB 生产代码审计依据

已按当前代码审计旧 prod DB 生产链路，后续 Dagster 接入必须完全参考这些事实，不允许重新猜 fanout、分页或去重策略：

| 数据集 | DatasetDefinition | request builder | fanout / 参数来源 | page limit | 旧 prod 去重主键 |
|---|---|---|---|---:|---|
| `stk_limit` | `src/foundation/datasets/definitions/market_equity.py` | `_stk_limit_params` | `trade_date`，可选 `ts_code` | 5800 | `(ts_code, trade_date)` |
| `limit_step` | `src/foundation/datasets/definitions/market_equity.py` | `_limit_step_params` | `trade_date`，可选 `ts_code/nums` | 2000 | `(ts_code, trade_date, nums)` |
| `limit_list_d` | `src/foundation/datasets/definitions/market_equity.py` | `_limit_list_params` | `limit_type in ('U','D','Z')`，`exchange in ('SH','SZ','BJ')` | 2500 | `(ts_code, trade_date, limit)` |
| `limit_list_ths` | `src/foundation/datasets/definitions/market_equity.py` | `_limit_list_ths_params` | `limit_type in ('涨停池','连板池','冲刺涨停','炸板池','跌停池')`，`market in ('HS','GEM','STAR')` | 4000 | `(trade_date, ts_code, query_limit_type, query_market)` |
| `limit_cpt_list` | `src/foundation/datasets/definitions/market_equity.py` | `_limit_cpt_list_params` | `trade_date`，可选 `ts_code` | 2000 | `(ts_code, trade_date)` |
| `kpl_list` | `src/foundation/datasets/definitions/board_hotspot.py` | `_kpl_list_params` | `tag in ('涨停','炸板','跌停','自然涨停','竞价')` | 8000 | `(ts_code, trade_date, tag)` |

旧 prod 去重事实：

1. 旧系统写入使用 `raw_core_upsert`。
2. DAO 在入库前按 conflict key 去重，`deduped_by_key[key] = row`，同一 key 后到行覆盖先到行。
3. 未显式配置 `conflict_columns` 时，conflict key 来自 SQLAlchemy model primary key。
4. PostgreSQL 最终使用 `ON CONFLICT DO UPDATE`，所以旧 prod DB 中保留的是每个主键的最终版本。
5. 新湖实现不得改成凭空设计的“全字段 distinct 作为主去重策略”；应按上表主键复刻旧 prod upsert 语义，再用 exact duplicate check 防止投影或 fanout 合并后产生完全重复行。

### 2.3 计算与审计门禁

本资产族涉及历史分区、日常分区、fanout 合并和字段校验，所有耗时计算必须走 SQL 引擎：

1. parquet 文件校验、字段校验、行数统计、分区日期校验、去重审计、样本差异统计必须用 DuckDB SQL。
2. prod DB 表结构、行数、日期范围、字段投影、重复审计必须用 PostgreSQL SQL。
3. Python 只做编排、参数校验、路径拼接、SQL 结果汇总和 Dagster metadata 组装。
4. 禁止在正式链路里用 Python 对大体量明细行做循环计算、逐行校验、逐行合并或逐行写 parquet。

### 2.4 Dagster 与 DuckDB 实现依据

本方案涉及 asset、checks、jobs、直写补录和 DuckDB 批量写 parquet，开发前必须继续按以下事实对账：

1. Dagster asset job 只做 asset selection 和 check selection；具体 prod DB 抽取、Tushare fanout、DuckDB 写 parquet、字段 cast、去重和质量判断都必须落在 asset / helper / checks 中，不能写进 job 文件。
2. 稳定字段契约只写入 asset definition metadata 的 `dagster/column_schema`；materialization metadata 只能记录 `dagster/uri`、`dagster/row_count`、`goldenshare/observed_columns`、source method、审计报告路径和运行统计。
3. runless event 补录必须使用 `DagsterInstance.report_runless_asset_event(...)` 写 `AssetMaterialization` 和 `AssetCheckEvaluation`；check event 必须绑定刚补录的 materialization 的 `target_materialization_data`。
4. DuckDB 可以用 `read_parquet(...)` 批量扫描旧湖 / 新湖 parquet，也可以用 `COPY (...) TO ... (FORMAT parquet)` 写 parquet；但 DuckDB 分区写可能为同一分区产生多文件，正式 lake 目标仍要求每个分区稳定为 `part-000.parquet`，因此必须通过 staging 目录、审计和原子替换控制输出形态。
5. 大批量历史写入不使用 Dagster backfill。它是“Direct Lake Bootstrap + Runless Event Backfill”：先生成/审计 parquet 文件，再补 Dagster event 事实；日常增量才走正式 asset job。

### 2.5 本地 Tushare 文档依据

| 接口 | 本地文档 |
---|---|
| `stk_limit` | `docs/sources/tushare/股票数据/行情数据/0183_每日涨跌停价格.md` |
| `limit_list_d` | `docs/sources/tushare/股票数据/打板专题数据/0298_涨跌停列表（新）.md` |
| `limit_list_ths` | `docs/sources/tushare/股票数据/打板专题数据/0355_涨跌停榜单（同花顺）.md` |
| `limit_step` | `docs/sources/tushare/股票数据/打板专题数据/0356_连板天梯.md` |
| `limit_cpt_list` | `docs/sources/tushare/股票数据/打板专题数据/0357_最强板块统计.md` |
| `kpl_list` | `docs/sources/tushare/股票数据/打板专题数据/0347_开盘啦榜单数据.md` |

### 2.6 Tushare MCP 实测依据

已用 `tushareMcp` 做样本核验：

| 接口 | 样本参数 | 实测结论 |
---|---|---|
| `stk_limit` | `trade_date=20260515, ts_code=000001.SZ`，显式请求 `trade_date/ts_code/pre_close/up_limit/down_limit` | 字段与旧湖匹配；`pre_close` 必须显式请求。 |
| `limit_step` | `trade_date=20260515, ts_code=000669.SZ` | 字段与旧湖匹配。 |
| `limit_list_d` | `trade_date=20260515, ts_code=000695.SZ`，显式请求旧湖全字段 | 字段与旧湖匹配；接口响应较慢。 |
| `limit_list_ths` | `trade_date=20260515, ts_code=000010.SZ, limit_type=炸板池, market=HS` | 字段与旧湖匹配；默认不传 `limit_type/market` 会漏类别。 |
| `limit_cpt_list` | `trade_date=20260515, ts_code=881109.TI` | 字段与旧湖匹配；`cons_nums/rank` 的返回类型与旧湖 parquet 类型存在差异，需要设计时统一。 |
| `kpl_list` | `trade_date=20260515, ts_code=000010.SZ, tag=炸板` | 字段与旧湖匹配；必须按 `tag` 枚举拉取。 |

## 3. 旧湖历史调研（禁止用作当前来源）

以下为原 2026-06-17 方案中的旧湖取样结果，仅解释当时设计判断；不要求重新读取旧湖，也不证明当前历史来源可用。

旧湖根路径：

```text
/Volumes/datasource/goldenshare-tushare-lake/raw_tushare
```

只读审计结果：

| 数据集 | 旧湖目录 | 起始日 | 最新日 | 分区数 | 行数 | 旧湖字段 |
|---|---|---:|---:|---:|---:|---|
| `stk_limit` | `stk_limit` | 2024-01-02 | 2026-05-15 | 570 | 4,039,398 | `trade_date, ts_code, pre_close, up_limit, down_limit` |
| `limit_step` | `limit_step` | 2023-11-13 | 2026-05-15 | 605 | 12,426 | `trade_date, ts_code, name, nums` |
| `limit_list_d` | `limit_list_d` | 2020-01-02 | 2026-05-15 | 1540 | 153,214 | `trade_date, ts_code, industry, name, close, pct_chg, amount, limit_amount, float_mv, total_mv, turnover_ratio, fd_amount, first_time, last_time, open_times, up_stat, limit_times, limit` |
| `limit_list_ths` | `limit_list_ths` | 2023-11-01 | 2026-05-15 | 613 | 95,835 | `trade_date, ts_code, name, price, pct_chg, open_num, lu_desc, limit_type, tag, status, first_lu_time, last_lu_time, first_ld_time, last_ld_time, limit_order, limit_amount, turnover_rate, free_float, lu_limit_order, limit_up_suc_rate, turnover, rise_rate, sum_float, market_type` |
| `limit_cpt_list` | `limit_cpt_list` | 2023-11-13 | 2026-05-15 | 605 | 12,133 | `trade_date, ts_code, name, days, up_stat, cons_nums, up_nums, pct_chg, rank` |
| `kpl_list` | `kpl_list` | 2025-01-02 | 2026-05-15 | 328 | 117,203 | `trade_date, ts_code, name, lu_time, ld_time, open_time, last_time, lu_desc, tag, theme, net_change, bid_amount, status, bid_change, bid_turnover, lu_bid_vol, pct_chg, bid_pct_chg, rt_pct_chg, limit_order, amount, turnover_rate, free_float, lu_limit_order` |

唯一性观察：

| 数据集 | `trade_date + ts_code` 是否应唯一 | 旧湖观察 |
---|---|---|
| `stk_limit` | 是 | 无重复。 |
| `limit_step` | 是 | 无重复。 |
| `limit_list_d` | 是 | 无重复。 |
| `limit_list_ths` | 否 | 同一股票同日可同时落入不同榜单类别，旧湖存在多行是正常业务事实。 |
| `limit_cpt_list` | 是 | 无重复。 |
| `kpl_list` | 否 | 同一股票同日可对应不同标签或状态，旧湖存在多行是正常业务事实。 |

## 4. Prod DB 历史调研（需在开工前刷新）

prod DB 只读审计确认，6 张目标表都存在于 `raw_tushare` schema：

| 数据集 | prod 表 | 起始日 | 最新日 | 行数 | 结论 |
|---|---|---:|---:|---:|---|
| `stk_limit` | `raw_tushare.stk_limit` | 2024-01-02 | 2026-06-01 | 4,123,166 | 可作为日常来源。 |
| `limit_step` | `raw_tushare.limit_step` | 2023-11-13 | 2026-06-01 | 12,622 | 可作为日常来源。 |
| `limit_list_d` | prod DB 既有只读来源表 | 2020-01-02 | 2026-06-01 | 154,603 | 可作为日常来源；prod 物理表名不进入本方案命名口径，新湖 asset/path/API/check/job/sensor 一律使用 `limit_list_d`。 |
| `limit_list_ths` | `raw_tushare.limit_list_ths` | 2023-11-01 | 2026-06-01 | 97,937 | 可作为日常来源。 |
| `limit_cpt_list` | `raw_tushare.limit_cpt_list` | 2023-11-13 | 2026-06-01 | 12,353 | 可作为日常来源。 |
| `kpl_list` | `raw_tushare.kpl_list` | 2025-01-02 | 2026-06-01 | 122,489 | 可作为日常来源；prod DB 已更新到 2026-06-01，更新时间与其它表不同，按接口文档单独设置触发窗口。 |

2026-05-15 样本行数与旧湖对应分区一致：

| 数据集 | 旧湖 2026-05-15 行数 | prod DB 2026-05-15 行数 |
|---|---:|---:|
| `stk_limit` | 7,599 | 7,599 |
| `limit_step` | 13 | 13 |
| `limit_list_d` | 107 | 107 |
| `limit_list_ths` | 185 | 185 |
| `limit_cpt_list` | 20 | 20 |
| `kpl_list` | 426 | 426 |

prod DB 与新湖 raw 的边界：

1. prod DB 表包含系统字段 `api_name/fetched_at/raw_payload`，这些字段不得进入新湖 raw parquet。
2. `limit_list_ths` prod 表包含 `query_limit_type/query_market`，它们不是 Tushare 输出字段，只是 prod DB 为记录 fanout 请求参数保存的查询维度；不得进入新湖 raw parquet。
3. Tushare `limit_list_ths` 输出字段中有 `limit_type` 和 `market_type`，这两个才是源接口业务字段。
4. prod DB 投影到新湖目标字段后，本轮审计未发现 exact duplicate。
5. prod DB 的 `trade_date` 是 `DATE`；新湖 raw 如果保持 Tushare 源镜像，写入 parquet 前必须 cast 成 `YYYYMMDD` 字符串。

## 4.1 历史初始化性能门禁待重设

原“旧湖分区 + prod gap”测算模型已撤回，不能用旧数据量授权全历史读取。
开工前按正式 onboarding 模板 7A 与性能治理 §6.4，逐数据集重新记录：合法来源覆盖、对象/日期/频度范围、
SQL/连接/请求/分页次数、fetch/write batch、内存/spill、文件数、预计耗时、失败重跑 unit、超预算行为及最小真实样本。
人工作业允许较宽松耗时，但范围、只读、完整候选校验和行数/字段对账不能放宽。本轮没有验证替代来源可达完整历史。

## 5. 固定命名口径

### 5.1 `limit_list_d`

已拍板：新湖 asset、路径、字段契约和文档统一使用 `limit_list_d`。旧湖和本地文档事实是：

```text
旧湖物理目录：raw_tushare/limit_list_d
Tushare 接口：limit_list_d
本地文档：0298_涨跌停列表（新）
```

设计要求：

1. 正式 asset 使用 `raw_tushare_limit_list_d` / `silver_limit_list_d`。
2. 正式路径使用 `limit_list_d`。
3. Tushare source API 使用 `limit_list_d`。
4. prod DB 现有物理表名只作为只读来源映射事实，不进入新湖 asset/path/check/job/sensor 命名。
5. 除了只读来源映射事实，不再使用其它名称指代本数据集。

## 6. Tushare 接口拉取口径

正式实现必须完全参考旧 prod DB 的 request builder 和 fanout 方式：

1. 参数生成以 `src/foundation/ingestion/request_builders.py` 的对应函数为准。
2. fanout 枚举以 `src/foundation/ingestion/constants.py` 和 `DatasetDefinition.planning.enum_fanout_defaults` 为准。
3. page limit 以旧 `DatasetDefinition.planning.page_limit` 为准。
4. Tushare 备用入口只允许复刻旧 prod 请求方式，不允许重新发明“无 fanout 拉全集”“只拉部分市场”等新策略。

### 6.1 单接口请求形态

| 接口 | 日常主参数 | 分页 | 特殊要求 |
---|---|---|---|
| `stk_limit` | `_stk_limit_params` 生成 `trade_date=YYYYMMDD`，可选 `ts_code` | `limit/offset`，`limit=5800` | 显式请求 `pre_close`。 |
| `limit_step` | `_limit_step_params` 生成 `trade_date=YYYYMMDD`，可选 `ts_code/nums` | `limit/offset`，`limit=2000` | 无枚举 fanout。 |
| `limit_list_d` | `_limit_list_params` 生成 `trade_date/limit_type/exchange`，可选 `ts_code` | `limit/offset`，`limit=2500` | 按旧 prod 口径固定 fanout，不再重新评估是否 fanout。 |
| `limit_list_ths` | `_limit_list_ths_params` 生成 `trade_date/limit_type/market`，可选 `ts_code` | `limit/offset`，`limit=4000` | 必须按 `limit_type` 与 `market` fanout。 |
| `limit_cpt_list` | `_limit_cpt_list_params` 生成 `trade_date=YYYYMMDD`，可选 `ts_code` | `limit/offset`，`limit=2000` | 响应较慢，日更任务需考虑超时与重试。 |
| `kpl_list` | `_kpl_list_params` 生成 `trade_date/tag`，可选 `ts_code` | `limit/offset`，`limit=8000` | 必须按 `tag` fanout。 |

### 6.2 需要保留的 fanout 口径

从旧 prod `DatasetDefinition` 审计到的历史 fanout 口径，已作为新湖 Tushare 备用入口的正式口径：

| 接口 | fanout 参数 |
---|---|
| `limit_list_d` | `limit_type in ('U','D','Z')`，`exchange in ('SH','SZ','BJ')` |
| `limit_list_ths` | `limit_type in ('涨停池','连板池','冲刺涨停','炸板池','跌停池')`，`market in ('HS','GEM','STAR')` |
| `kpl_list` | `tag in ('涨停','炸板','跌停','自然涨停','竞价')` |

设计结论：

1. 需要 fanout 的接口，raw asset 内部必须显式遍历全部枚举并合并结果。
2. fanout 参数是请求过程信息，不应写入 parquet 字段，除非 Tushare 输出字段本身包含对应业务字段。
3. 对 prod DB 来源，fanout 查询维度只允许作为抽取过程统计，不允许作为 raw parquet 正式字段。
4. `limit_list_ths` 的 `query_limit_type/query_market` 可在内部 staging 中用于复刻旧 prod 主键语义，但最终 raw/silver parquet 必须丢弃这两个查询字段。
5. `limit_list_d` 不再保留“是否需要 fanout”的待确认项，正式按旧 prod `limit_type × exchange` fanout 实现。

fanout 合并后不应产生完全重复行，指的是同一条源业务记录不应因为多组请求参数被重复写入。例如 `limit_list_d` 按 `exchange=SH/SZ/BJ` 扇出时，请求 `exchange=SH` 和请求 `exchange=SZ` 不应该同时返回完全相同的 `000001.SZ, 20260601, U, ...` 行。正式写入时先按旧 prod 主键 upsert 语义取每个 key 的最终版本，再用 exact duplicate check 防止投影后出现完全相同的重复行。这个 check 防的是“多路请求合并造成重复写入”，不是禁止 `limit_list_ths/kpl_list` 的同股同日多类别业务事实。

### 6.3 开发参考：`limit_list_d` 请求方式

`limit_list_d` 的旧 prod 生产口径是：单个交易日不能只请求一次，必须按“涨跌停类型 × 交易所”拆成 9 路请求，再分页合并。

参数含义：

| 参数 | 含义 |
|---|---|
| `trade_date` | 目标交易日，格式 `YYYYMMDD`。 |
| `limit_type` | 榜单类型，`U` 为涨停相关，`D` 为跌停相关，`Z` 为炸板相关。 |
| `exchange` | 交易所市场，`SH` 上交所，`SZ` 深交所，`BJ` 北交所。 |

以 `2026-05-15` 为例，必须请求：

```text
limit_list_d(trade_date=20260515, limit_type=U, exchange=SH)
limit_list_d(trade_date=20260515, limit_type=U, exchange=SZ)
limit_list_d(trade_date=20260515, limit_type=U, exchange=BJ)

limit_list_d(trade_date=20260515, limit_type=D, exchange=SH)
limit_list_d(trade_date=20260515, limit_type=D, exchange=SZ)
limit_list_d(trade_date=20260515, limit_type=D, exchange=BJ)

limit_list_d(trade_date=20260515, limit_type=Z, exchange=SH)
limit_list_d(trade_date=20260515, limit_type=Z, exchange=SZ)
limit_list_d(trade_date=20260515, limit_type=Z, exchange=BJ)
```

每一路请求都按旧 prod `page_limit=2500` 分页：

```text
limit=2500, offset=0
limit=2500, offset=2500
limit=2500, offset=5000
...
```

直到返回空页或不足一页。

写入规则：

1. raw parquet 保留 Tushare 输出字段 `limit`。
2. 请求参数 `limit_type/exchange` 不写入 raw parquet。
3. 旧 prod 的 `_limit_list_row_transform` 会把输出字段 `limit` 复制成内部 `limit_type` 用于 core 表；新湖 raw 层不要沿用这个内部字段名，仍保持源字段 `limit`。
4. 合并 9 路请求后，按旧 prod raw 主键 `(ts_code, trade_date, limit)` 复刻 upsert 语义，同 key 后到行覆盖先到行。
5. `trade_date + ts_code` 不能作为唯一性判断，因为同一股票同日可能对应不同 `limit` 类型。

### 6.4 开发参考：`kpl_list` 请求方式

`kpl_list` 与 `limit_list_d` 类似，也是 fanout + 分页 + 合并，但它只有一个 fanout 维度：`tag`。

旧 prod 固定请求 5 个 `tag`：

```text
涨停
炸板
跌停
自然涨停
竞价
```

以 `2026-05-15` 为例，必须请求：

```text
kpl_list(trade_date=20260515, tag=涨停)
kpl_list(trade_date=20260515, tag=炸板)
kpl_list(trade_date=20260515, tag=跌停)
kpl_list(trade_date=20260515, tag=自然涨停)
kpl_list(trade_date=20260515, tag=竞价)
```

每一路请求都按旧 prod `page_limit=8000` 分页：

```text
limit=8000, offset=0
limit=8000, offset=8000
limit=8000, offset=16000
...
```

直到返回空页或不足一页。

`kpl_list` 和 `limit_list_d` 的关键差异：

| 对比项 | `limit_list_d` | `kpl_list` |
|---|---|---|
| fanout 维度 | `limit_type × exchange`，3×3 共 9 路 | 只有 `tag`，共 5 路 |
| 请求参数是否进输出字段 | `limit_type/exchange` 不直接进 raw parquet；输出里保留源字段 `limit` | `tag` 本身就是 Tushare 输出字段，要保留进 parquet |
| 去重 key | `(ts_code, trade_date, limit)` | `(ts_code, trade_date, tag)` |
| 同股同日多行 | 不同 `limit` 可以多行 | 不同 `tag` 可以多行 |
| 禁止的唯一性判断 | 不能只用 `trade_date + ts_code` 判唯一 | 不能只用 `trade_date + ts_code` 判唯一 |

`kpl_list` 的实现注意点：

1. `tag` 既是请求参数，也是 Tushare 输出业务字段，必须进入 raw/silver parquet。
2. 合并 5 路请求后，按旧 prod raw 主键 `(ts_code, trade_date, tag)` 复刻 upsert 语义。
3. 同一股票同一交易日可以因为不同 `tag` 保留多行，这不是重复。
4. exact duplicate check 只防止完全相同的行被重复写入，不应阻断不同 `tag` 的正常业务事实。

### 6.5 源站 ready 时间差异

| 接口 | 文档/观察到的更新时间口径 | 对 sensor 的影响 |
---|---|---|
| `stk_limit` | 文档写每日约 8:40 更新当日涨跌停价格。 | 可早于收盘更新；不应和收盘后榜单强绑。 |
| `limit_list_ths` | 文档写每日约 16:00 更新。 | 适合收盘后 readiness 探测。 |
| `kpl_list` | 文档写次日约 8:30 更新。 | 不能要求当日收盘后一定 ready。 |
| `limit_step` | 本轮未确认精确更新时间。 | 开发前需要单独 readiness 样本验证。 |
| `limit_list_d` | 本轮未确认精确更新时间。 | 开发前需要单独 readiness 样本验证。 |
| `limit_cpt_list` | 本轮未确认精确更新时间。 | 开发前需要单独 readiness 样本验证，且响应较慢。 |

设计结论：

1. 这 6 个接口不应默认绑定到同一个 sensor 触发窗口。
2. 第一版只保留手动独立 job；历史初始化按第 12 节批量迁移，不用 UI backfill 搬运历史。
3. 若要日更自动化，应该按接口 readiness 分组，而不是简单“一个涨跌停 sensor 跑全部”。

## 7. Raw 层设计口径

### 7.1 路径

正式路径：

```text
raw/tushare/stk_limit/trade_date=YYYY-MM-DD/part-000.parquet
raw/tushare/limit_step/trade_date=YYYY-MM-DD/part-000.parquet
raw/tushare/limit_list_d/trade_date=YYYY-MM-DD/part-000.parquet
raw/tushare/limit_list_ths/trade_date=YYYY-MM-DD/part-000.parquet
raw/tushare/limit_cpt_list/trade_date=YYYY-MM-DD/part-000.parquet
raw/tushare/kpl_list/trade_date=YYYY-MM-DD/part-000.parquet
```


### 7.2 字段类型

raw 层原则：

1. Tushare 日期字段保留 `YYYYMMDD` 字符串。
2. raw 字段名保持源字段名，不把 `change` 一类字段改成 silver 名。
3. 历史初始化按获准来源显式投影到经确认的 Raw schema；旧湖类型仅是历史对照，不得作为来源或当前 schema 依据。

当前特殊风险：

```text
limit_cpt_list
```

旧湖 parquet：

```text
cons_nums BIGINT
rank VARCHAR
```

MCP 样本：

```text
cons_nums 可能返回字符串 "1"
rank 可能返回数字 20
```

设计要求：

1. `limit_cpt_list.cons_nums` 按 `INTEGER` 注册和写入，不使用 `BIGINT` 或 `VARCHAR`。
2. `limit_cpt_list.rank` 按 `INTEGER` 注册和写入，不使用 `BIGINT` 或 `VARCHAR`。
3. bootstrap、prod DB、Tushare API 三条写入路径必须使用同一 schema contract。
4. 若来源返回类型不稳定，raw 写入 helper 应按字段契约显式 cast，避免同一 asset 不同分区 parquet schema 漂移。

### 7.3 Prod DB 字段白名单和 cast 规则

prod DB 字段白名单的含义：

1. 只从 prod DB 读取新湖 raw 需要的 Tushare 业务字段。
2. 不读取、不写入、不暴露 prod DB 系统字段。
3. 不使用 `SELECT *`。
4. 每个 prod DB helper 必须像 `prod_db/stk_mins.py` 一样定义固定 `SOURCE_COLUMNS` 和固定 SQL。

明确禁止进入新湖 raw parquet 的字段：

```text
api_name
fetched_at
raw_payload
query_limit_type
query_market
```

说明：

1. `api_name/fetched_at/raw_payload` 是 prod DB 采集系统字段。
2. `query_limit_type/query_market` 是 `limit_list_ths` prod 表记录请求参数的查询维度，不是 Tushare 输出字段。
3. `limit_list_ths` 的 Tushare 输出字段是 `limit_type/market_type`，它们应保留。

cast 规则：

| prod DB 类型 | 新湖 raw 写入规则 |
|---|---|
| `DATE trade_date` | cast 为 `YYYYMMDD` 字符串。 |
| `numeric` | 按 schema contract cast 为 `DOUBLE` 或约定整数类型。 |
| `integer` | 按 schema contract cast 为 `INTEGER` / `BIGINT` / `VARCHAR`，不得让不同来源产生 parquet schema 漂移。 |
| `varchar/text` | cast 为 `VARCHAR`。 |
| null | 保持 null，不用哨兵值。 |

### 7.4 Raw checks

正式 raw blocking checks：

| check | 说明 |
---|---|
| file exists | 目标分区文件必须存在。 |
| required columns and types | 字段和 raw schema contract 一致。 |
| partition date matches | 文件内 `trade_date` 必须等于分区日期。 |
| row count positive | 在该数据集目标日期范围内，`stk_limit` 开市日必须非空；榜单类数据集也不允许 0 行。 |
| prod key uniqueness / upsert result | 按旧 prod 主键语义确认同一 key 只保留最终版本。 |
| exact duplicate absent | 多路请求或 prod DB 投影后不应产生完全重复行。 |

对 `limit_list_ths` 和 `kpl_list`：

1. 不允许用 `trade_date + ts_code` 做唯一性 blocking check。
2. `limit_list_ths` 的旧 prod 主键包含 `query_limit_type/query_market`，这两个字段只能在 staging/dedup 中使用，不进入最终 parquet。
3. `kpl_list` 的旧 prod 主键是 `ts_code + trade_date + tag`。

各数据集 raw 去重 / key 门禁：

| 数据集 | 去重 / key 口径 |
|---|---|
| `stk_limit` | `(ts_code, trade_date)` |
| `limit_step` | `(ts_code, trade_date, nums)` |
| `limit_list_d` | `(ts_code, trade_date, limit)` |
| `limit_list_ths` | staging 中按 `(trade_date, ts_code, query_limit_type, query_market)` 复刻旧 prod 语义；最终 parquet 丢弃 query 字段后检查 exact duplicate absent。 |
| `limit_cpt_list` | `(ts_code, trade_date)` |
| `kpl_list` | `(ts_code, trade_date, tag)` |

`limit_list_ths` 必须采用两阶段 staging，不允许直接把 prod DB 行投影成最终 parquet 后再想办法解释差异：

1. 第一阶段 staging 保留 `query_limit_type/query_market`，按旧 prod 主键 `(trade_date, ts_code, query_limit_type, query_market)` 复刻旧 prod upsert 语义，同 key 后到覆盖先到。
2. 第一阶段审计通过后，第二阶段才投影到新湖 raw contract，删除 `query_limit_type/query_market`。
3. 第二阶段必须检查投影后的 exact duplicate。若删除 query 字段后出现完全重复行，说明不同查询维度返回了同一条最终业务记录，必须停止并输出样本，不能静默 distinct。
4. `query_limit_type/query_market` 可进入 staging 审计报告和 materialization metadata 的统计字段，但不得进入 raw/silver parquet 字段，也不得成为 asset schema contract。

## 8. Checks 定义口径

checks 必须按职责分层，不允许把所有问题塞进一个大 check：

### 8.1 Raw blocking checks

raw blocking checks 用来证明“本分区源数据可以进入标准化”：

| check 类型 | 说明 |
|---|---|
| 文件存在 | 目标 parquet 文件必须存在。 |
| 行数策略 | 在该数据集目标日期范围内，`stk_limit` 开市日必须非空；榜单类数据集也不允许 0 行。 |
| 字段和类型 | 文件 schema 必须等于 raw schema contract。 |
| 分区日期 | 文件内 `trade_date` 必须等于 Dagster partition key。 |
| exact duplicate | 投影到新湖 raw 字段后不允许完全重复行。 |
| prod key uniqueness / upsert result | 按旧 prod 主键语义确认同一 key 只保留最终版本；`limit_list_ths` 的 query key 只在 staging 中参与，不进入 parquet。 |
prod DB 字段白名单不单独设计为 runtime asset check。它属于 helper 的静态 SQL 合同和单元测试门禁：SQL 只能列出业务字段，禁止 `SELECT *`，禁止出现 `api_name/fetched_at/raw_payload/query_limit_type/query_market`。如果代码真的把这些字段写进 parquet，`字段和类型` raw blocking check 会因为 schema 不等于 raw contract 而失败。因此不再额外设计“prod 投影字段匹配契约”这类独立 check，避免重复检查同一件事。

### 8.2 Silver blocking checks

silver blocking checks 用来证明“标准事实表可被下游消费”：

| check 类型 | 说明 |
|---|---|
| 文件存在 | 目标 silver parquet 必须存在。 |
| 字段和类型 | 文件 schema 必须等于 silver schema contract。 |
| 分区日期 | `trade_date` 必须等于 partition key。 |
| exact duplicate | 标准化后不允许完全重复行。 |
| 业务键唯一性 | 只对业务上应唯一的数据集启用。 |
| 数值 sanity | 价格、成交额、换手率、封单等数值按字段语义校验。 |
| 枚举合法性 | 对 `limit/tag/limit_type/market_type/status` 等字段做合法性检查。 |

### 8.3 WARN checks

第一版不设计 WARN checks。只保留能阻断错误数据入湖的 checks；不会改变生产决策的观测项暂不进入 Dagster checks。

## 9. Silver 层设计口径

### 9.1 通用原则

silver 层负责标准化，不负责改变源站业务含义：

1. `trade_date` 转为 `DATE`。
2. 数值字段统一为稳定数值类型。
3. 时间字段保持字符串，除非明确需要计算。
4. 空值保持真实空值，不用哨兵值。
5. 不过滤当前上市股票，保留源站榜单事实。
6. 不因为股票已退市、未上市或不在当前 `stock_basic` 中就丢弃源榜单记录。

### 9.2 Silver 资产

| raw asset | silver asset | 分区 | 主要处理 |
---|---|---|---|
| `raw_tushare_stk_limit` | `silver_stk_limit` | `cn_a_stock_trade_days` | 日期转 DATE，价格字段数值化，唯一性。 |
| `raw_tushare_limit_step` | `silver_limit_step` | `cn_a_stock_trade_days` | 日期转 DATE，`nums` 类型归一。 |
| `raw_tushare_limit_list_d` | `silver_limit_list_d` | `cn_a_stock_trade_days` | 日期转 DATE，数值字段归一，涨/跌/炸板类型保留。 |
| `raw_tushare_limit_list_ths` | `silver_limit_list_ths` | `cn_a_stock_trade_days` | 日期转 DATE，保留榜单类别、市场类型，允许同股同日多行。 |
| `raw_tushare_limit_cpt_list` | `silver_limit_cpt_list` | `cn_a_stock_trade_days` | 日期转 DATE，`cons_nums/rank` 转 `INTEGER`，板块统计字段数值化。 |
| `raw_tushare_kpl_list` | `silver_kpl_list` | `cn_a_stock_trade_days` | 日期转 DATE，保留标签、主题、竞价/封单字段。 |

分区定义已拍板：6 个数据集 raw/silver 全部使用 `cn_a_stock_trade_days`。即使 `kpl_list` 是次日才更新前一交易日数据，分区仍是数据所属 `trade_date`，不是运行自然日。

### 9.3 Silver checks

正式 silver blocking checks：

| check | 说明 |
---|---|
| file exists | silver 分区文件存在。 |
| row count positive | 6 个数据集在各自目标日期范围内都不允许 0 行。 |
| required columns and types | 字段与 silver schema contract 一致。 |
| partition date matches | `trade_date` 等于分区日期。 |
| exact duplicate absent | 禁止完全重复行。 |
| key uniqueness | 只对业务上应唯一的数据集启用。 |
| numeric sanity | 价格、成交额、换手率等字段按接口语义做非负或合理范围检查。 |
| enum value valid | 对 `limit/tag/limit_type/market_type/status` 等枚举字段做合法性 blocking 校验。 |

## 10. 历史初始化：旧路线已撤回

不能再执行旧湖迁入新湖的方案，也不能恢复已删除的 bootstrap spec/executor/source enum。
替代路线只允许在 prod 只读源或 Tushare 中审计后选择；是否能取得目标全历史、代价是否可接受，本轮未验证。
需要先完成 §4.1，再明确 source manifest、候选完整校验、逐文件原子提升、checkpoint/续跑和独立事件补录审批。
字段、业务键和枚举语义仍参考 §6–9，但开工前必须以当前代码和源实测重新核对，不因移除旧路线自动视为通过。

### 10.1 仍需保留的来源无关风险

| 风险 | 影响 | 处理策略 |
---|---|---|
| `limit_list_d` 只读来源映射 | prod DB 现有物理表名与新湖正式命名不同。 | asset、path、check、job、sensor 统一使用 `limit_list_d`；prod 物理表名只在 prod DB helper 中作为只读来源映射。 |
| `limit_cpt_list` 类型漂移 | 历史分区和 API 新分区 schema 可能不一致。 | raw 写入显式 cast 到 schema contract。 |
| 多路请求合并重复 | 多组请求参数可能返回同一条源业务记录。 | raw helper 做完整字段 exact duplicate 处理或阻断，不做额外观测型 check。 |
| 不同接口 ready 时间不同 | 一个 sensor 跑全部会出现部分接口未 ready。 | 第一版先手动 job；自动化分组设计。 |
| `limit_list_ths/kpl_list` 主键复杂 | 错用 `trade_date+ts_code` 会误报重复。 | 只做 exact duplicate，或设计包含类别字段的业务键。 |
| prod DB 系统字段污染 raw | 把 `api_name/fetched_at/raw_payload/query_*` 写进 parquet 会破坏 Tushare 源镜像。 | prod DB helper 必须字段白名单 + schema cast。 |

## 11. 日常 prod DB 默认更新方案

已拍板口径：

1. 日常默认从 prod DB 更新到新湖 raw。
2. Tushare API 不作为日常默认入口，只保留为人工备用或受控修复入口。
3. prod DB 来源和 Tushare 来源写同一套 raw asset、同一路径、同一组 checks。
4. 不新增 `raw_tushare_xxx_from_prod` 平行资产。
5. 同一次 run 只能选择一个来源，禁止 prod DB 与 Tushare 混用。
6. prod DB 抽取必须参考旧 prod 生产代码的请求/fanout/去重语义，不允许自己猜。

### 11.1 Job 入口

job 已拍板为独立入口：

```text
stk_limit_update_job
limit_step_update_job
limit_list_d_update_job
limit_list_ths_update_job
limit_cpt_list_update_job
kpl_list_update_job
```

设计要求：

1. 每个数据资产一个独立 job。
2. 第一版不做组合 job。
3. job 只做 asset selection，不写请求逻辑、不写 SQL、不做 fanout。
4. 默认来源为 prod DB。
5. Tushare 备用修复能力不通过组合 job 暴露；后续如需要专门 repair 入口，单独设计。

### 11.2 Sensor / readiness

sensor 先不做，后续再讨论。

后续如果设计 sensor，必须按接口文档中的数据更新时间设置触发窗口，不能一刀切。

prod DB 日常 sensor 不直接探测 Tushare，而是检查 prod DB 是否已经出现目标 `trade_date` 数据。

建议后续按数据集独立 readiness：

| 数据集 | readiness 口径 |
|---|---|
| `stk_limit` | prod DB 有目标 `trade_date` 行后触发。 |
| `limit_step` | prod DB 有目标 `trade_date` 行后触发。 |
| `limit_list_d` | prod DB 只读来源表有目标 `trade_date` 行后触发；asset/path 仍统一叫 `limit_list_d`。 |
| `limit_list_ths` | prod DB 有目标 `trade_date` 行后触发；`query_limit_type/query_market` 只允许作为抽取过程统计，不进入 parquet。 |
| `limit_cpt_list` | prod DB 有目标 `trade_date` 行后触发。 |
| `kpl_list` | 独立判断；由于更新时间不同，prod DB 未出现目标日时只 skip，不拖累其它数据集。 |

所有 sensor 必须默认 `STOPPED`，上线前先 preview / 小范围验证。

### 11.3 Tushare 备用入口

Tushare 备用入口仍需保留：

1. 源站字段实测仍以 Tushare MCP 为准。
2. Tushare helper 负责 fanout 和分页。
3. Tushare 与 prod DB 写入相同 raw schema。
4. 受控修复必须明确日期、接口、来源和覆盖/替换策略。
5. Tushare 请求方式必须复刻旧 prod request builder 和 fanout 口径。

## 12. 历史初始化执行约束（等待来源审计）

当前只确认流程边界，不提供尚未验证的全历史执行命令：

1. 只读审计获准来源，冻结日期/对象/字段/行数与成本；没有可行来源则停止。
2. 单样本通过后，在独立 `data_lake_staging` 分批生成候选，完整验证 schema、分区、业务键、行数和拒绝原因。
3. 同文件系统逐文件原子提升，记录 checkpoint 并核验实际文件续跑；不使用 Kopia/文件备份，不清理异常现场。
4. 文件验收与 Dagster runless event 补录分开审批；不能以文件存在直接写绿色事件，也不把一次历史补录接入日常 sensor。

详细预算与采样记录按 [正式模板](../templates/dagster-dataset-onboarding-template.html#source-contract-budget) 和
[性能规范](dagster-data-pipeline-performance-governance.md#prod-readonly-export) 填写。
原旧湖写入、prod gap 接缝及旧湖样本推算出的 event 总数已失效，不保留为可执行步骤。

下列来源无关审计字段、事件目标绑定、幂等重放与计数门禁继续保留；不是本轮已经实现或执行的结果。原 §12.2–12.3 旧路线删除，保留小节编号便于追溯。

### 12.4 批量审计输出

每个数据集至少输出一份审计结果，建议写入：

```text
lake_console/reports/stock_limit_<dataset>_migration_audit_<date>.csv
lake_console/reports/stock_limit_<dataset>_migration_summary_<date>.md
```

审计指标：

| 指标 | 来源 |
|---|---|
| `source_partition_count` | 经批准并实测的正式来源 |
| `source_row_count` | 经批准并实测的正式来源 |
| `target_partition_count` | 新湖 raw |
| `target_row_count` | 新湖 raw |
| `schema_mismatch_count` | DuckDB |
| `partition_date_mismatch_count` | DuckDB |
| `duplicate_key_count` | DuckDB |
| `exact_duplicate_count` | DuckDB |
| `zero_row_partition_count` | DuckDB |
| `failed_partition_samples` | DuckDB |

验收要求：

1. `target_partition_count` 必须等于该数据集目标日期范围内的 `cn_a_stock_trade_days` 分区数；目标日期范围以该数据集实际源数据起始日和本轮迁移/补数终止日为准。
2. `target_row_count` 必须能解释到已批准源端行数；差异必须有原因。
3. `schema_mismatch_count = 0`。
4. `partition_date_mismatch_count = 0`。
5. `duplicate_key_count = 0`。
6. `exact_duplicate_count = 0`。
7. `zero_row_partition_count = 0`。

### 12.5 Dagster event 补登记步骤

只有在批量写入和审计通过后，才允许补 Dagster event。

补登记内容：

1. 对每个 raw asset / partition 写 materialization event。
2. metadata 必须包含：
   - 来源 provenance：按当前 metadata 治理 helper 和获准来源登记，不恢复旧来源 enum/spec
   - `partition_key`
   - `row_count`
   - `dagster/uri`
   - `goldenshare/observed_columns`
   - `audit_report_path`
3. 对每个 raw check 写 check event，结果必须来自 DuckDB 批量审计。
4. event 补登记不得重新读取 Tushare，不得重新搬运 parquet。
5. event 补登记失败不能污染 parquet；修复后可以重放 event 补登记。

幂等规则：

1. 同一分区 parquet 重跑使用 replace 语义。
2. 同一批次 event 补登记必须有 batch id 或 audit report path 可追踪。
3. 如果 parquet 已写入但 event 未补齐，允许只补 event。
4. 如果 event 已补但 parquet 审计发现问题，必须先修 parquet，再重写对应 materialization/check event。

### 12.6 Runless event helper 设计门禁

本资产族不能只在文档里写“补 event”，正式 SL-3D 必须新增涨跌停资产族专用 helper / CLI，并按现行 `stk_mins` Silver/Gold 的 runless event 模式（不复用已删除的 adj-factor 旧迁移事件 helper）实现。建议命名按长期职责表达，例如：

```text
defs/bootstrap/stock_limit_migration_events.py
defs/bootstrap/stock_limit_migration_cli.py
```

最终文件名可在 SL-1 设计中确认，但必须满足：

1. 文件名表达 `stock_limit` 资产族和 `migration/events` 职责，不得使用 `temp`、`phase`、`slice`、`helper` 这类临时或宽泛命名。
2. helper 分为 `plan`、`report`、`audit` 三类入口：`plan` 只做集合和计数规划；`report` 在 dry-run 时不写 event；`audit` 用 DuckDB 聚合结果判断能否补绿。
3. 补 materialization 时使用 `DagsterInstance.report_runless_asset_event(AssetMaterialization(...))`。
4. 补 check 时使用 `DagsterInstance.report_runless_asset_event(AssetCheckEvaluation(...))`。
5. 每个 check event 必须带 `target_materialization_data`，并指向刚补录的同 asset / partition materialization；禁止补没有目标 materialization 的孤立 check event。
6. check event 的 `passed=True` 必须来自同一批 DuckDB 审计结果，不能由文件存在或人工判断代替。
7. `blocking=True` 必须与正式 raw blocking checks 口径一致；不允许为了补录方便把 blocking check 降级。
8. event 补录不产生 Runs 页面记录，不触发 run status sensor；文档和操作说明不得把它描述成 Dagster backfill。
9. event 补录失败不得回滚或污染 parquet 文件；修复后可以只重放 event 阶段。

### 12.7 Runless event 规模估算

第一版 raw blocking checks 按 6 类估算：

```text
file exists
row count positive
required columns and types
partition date matches
prod key uniqueness / upsert result
exact duplicate absent
```

因此每个 raw partition 预计补录：

```text
1 个 materialization event + 6 个 asset check events = 7 个 runless events
```

历史 raw event 量估算：

```text
raw_event_count = sum(target_partition_count_by_dataset) * 7
```

其中 `target_partition_count_by_dataset` 必须由 SL-3 dry-run 读取 `cn_a_stock_trade_days` 与新批准来源日期范围交集得到；不得沿用旧湖 4,261 分区下限或固定 prod gap 接缝。此处 6 类 checks 是原设计估算，开工时还须与实际注册的 checks 对齐。

SL-3D 必须在 dry-run 输出 `planned_materialization_count`、`planned_check_event_count`、`planned_event_count`、`already_materialized_count`、`already_green_check_count`。如果计划 event 数与分区数、check 数无法对账，禁止进入 report。

## 13. 开发切片建议

### SL-0：设计确认与命名拍板

目标：

1. `limit_list_d` 命名口径已拍板：asset/path/API 统一使用 `limit_list_d`。
2. raw/silver 分区已拍板：6 个数据集全部使用 `cn_a_stock_trade_days`。
3. silver 股票池口径已拍板：不过滤当前上市股票，保留源站榜单事实。
4. `limit_cpt_list.cons_nums/rank` 已拍板：按 `INTEGER` 注册和写入。
5. 历史初始化边界须重新确认：不读旧湖，先验证合法来源的全历史可达性与成本。
6. job 口径已拍板：每个数据资产一个独立 job，不做组合 job。
7. sensor 已拍板：第一版不做。

### SL-1：字段契约、路径、migration specs

目标：

1. 新增 raw/silver schema contract。
2. 新增 paths。
3. 根据获准来源设计本数据集的有界执行计划，不恢复旧湖 spec/executor。
4. 新增历史初始化性能门禁表的代码侧 specs：每个数据集必须能输出源范围、分区数、行数、fanout 数、预计文件数、预计 runless event 数。
5. 新增 prod DB 字段白名单 specs：每个数据集必须固定 `SOURCE_COLUMNS`、源表映射、cast 规则和 forbidden columns；禁止 `SELECT *`。
6. 新增 staging/dedup specs：特别是 `limit_list_ths` 必须明确 staging query key 与最终 parquet 字段投影。
7. 新增 runless event 补录 specs：明确 raw materialization/check event 名单、event 数公式、dry-run/sample/full 入口。
8. 不新增 asset/job/sensor。

### SL-2：raw assets 与 raw checks

目标：

1. 实现 prod DB 默认拉取 helper。
2. 实现 Tushare 备用拉取 helper。
3. 实现 raw checks。
4. 实现 fanout helper 和 prod DB 字段白名单校验。
5. 实现按旧 prod 主键语义的 dedup/upsert 结果写入。
6. 单日验证每个接口。
7. 单元测试必须覆盖：
   - prod DB SQL 不含 `SELECT *` 和 forbidden columns。
   - `limit_list_d` 9 路 fanout 参数完整。
   - `limit_list_ths` 15 路 fanout 参数完整，且 query 字段只在 staging 中出现。
   - `kpl_list` 5 路 fanout 参数完整，且输出字段 `tag` 保留进 parquet。
   - 同 key 后到覆盖先到。
   - 投影后 exact duplicate 会失败。
   - `limit_cpt_list.cons_nums/rank` 非整数时失败，不能静默写 null。

### SL-3：historical migration

目标：

1. `SL-3A`：先完成合法来源覆盖和成本审计，确认完整历史可行；未通过不能写湖。
2. `SL-3B`：按新批准的范围和来源分批生成、校验、提升 Raw 候选；不存在旧湖/prod 固定接缝。
3. `SL-3C`：用 DuckDB 批量审计新湖 raw。
4. `SL-3D`：统一补 Dagster materialization/check events。
5. 不通过 Dagster backfill 搬运历史数据。
6. 不生成 silver。
7. SL-3 必须分成 dry-run、sample、full file generation、full audit、event dry-run、event sample、event full report、final audit，不能一步直接全量。
8. SL-3D 必须用专用 helper / CLI 补 runless events；禁止在迁移脚本里临时拼 `DagsterInstance` 调用。
9. SL-3D 只能给审计通过的分区补绿 event；任何 check 失败都必须先修文件事实，再补 event。

### SL-4：silver assets 与 silver checks

目标：

1. 从 raw 生成 silver。
2. 标准化日期和类型。
3. 完成 silver checks。

### SL-5：jobs

目标：

1. 新增 6 个独立 update jobs。
2. 每个 job 只 selection 对应数据资产和自身 checks。
3. 不新增组合 job。
4. job 只做 selection。

### SL-6：sensor / automation

目标：

1. 第一版不实现 sensor。
2. 后续根据接口文档中的接口数据更新时间设计 sensor 更新时机。
3. 所有 sensor 默认 `STOPPED`。
4. 不在 sensor 里做重 IO 或大量历史扫描。
5. 后续 sensor 必须按 `dagster-run-key-governance-low-level-design.md` 使用统一 run key builder；run key 只做幂等，不承载 `trade_date` 之外的隐藏执行参数。
6. prod DB 日常 sensor 只能检查 prod DB 目标日期是否 ready；不能把 Tushare readiness 和 prod DB readiness 混成一个门禁。
7. `kpl_list` 更新时间不同，未来 sensor 必须独立处理，不得因为其它 5 个数据集 ready 就强行触发它。

## 14. 开发前技术门禁

当前关键业务口径已拍板，不再保留“待拍板问题”。后续进入开发前，只剩必须执行的技术门禁：

| 技术确认项 | 说明 |
|---|---|
| Tushare 备用入口实测 | 虽然请求方式参考旧 prod 代码，但真正实现前仍需用 `tushareMcp` 对显式字段、分页、fanout 样本再次做最小实测。 |
| prod DB helper SQL | 每个 helper 必须只读字段白名单，不得 `SELECT *`，不得把系统字段和查询字段写入 parquet。 |
| `limit_list_ths` staging key | `query_limit_type/query_market` 只用于内部 staging/dedup，不进入 parquet；开发时需用单测锁住。 |
| 性能门禁 dry-run | SL-1/SL-3 必须输出第 4.1 节所有规模指标；如果源行数、目标文件数、runless event 数无法对账，停止开发或执行。 |
| runless event helper | SL-3D 必须先实现专用 plan/report/audit helper 和测试；不得用临时脚本直接补正式 events。 |
| DuckDB 写入形态 | 历史写入必须验证每个分区最终只有 `part-000.parquet`；DuckDB 分区写导致多文件时必须在 staging 修正后才能替换目标。 |
| run key / sensor 边界 | 第一版无 sensor；未来 sensor slice 必须先列最终 sensor 名称、definition tags、run key builder 调用和 run_config 来源。 |

后续 sensor 更新时间不属于本轮待拍板项。第一版明确不做 sensor；如果未来进入 sensor slice，再根据接口文档更新时间单独设计和拍板。

## 15. 结论

本轮调研结论：

1. 保留 6 个数据集的接入设计，不代表当前具备开工条件。
2. 旧湖初始化已禁止且旧适配器已删除，不再判断为可行。
3. prod DB 日常来源方向保留，但完整历史与预算必须重新实测，不能沿用旧湖接缝。
4. Tushare API 备用更新可行，但必须复刻旧 prod request/fanout 方式。
5. 主要风险不是“能不能拉到数据”，而是 fanout 漏数、类型漂移、主键误判、prod DB 系统字段污染和 readiness 时间不一致。
6. `limit_list_d` 命名已收紧；`limit_list_ths/kpl_list` 的正常多行不能被误判成重复数据。

## 16. M11 最强板块统计独立审计（2026-12-13）

**目标。** 判断同花顺板块列表、成分、行情和涨跌停榜单能否复现 `limit_cpt_list`，并明确自主计算可以回答什么问题。上文该接口的 Prod 来源、历史迁移和调度仅为早期设想。本轮完成只读核对，未决定接入，未改 DG 或 Prod。

**样本与限制。** CodeGraph explore 定位 [Prod 数据集定义](../../../src/foundation/datasets/definitions/market_equity.py)和[请求构造](../../../src/foundation/ingestion/request_builders.py)。当前 Prod 按开市日、可选板块代码发起请求，DG 尚无这个资产。未用 Prod 库作为验证样本。Tushare MCP 核对无参数、仅代码、日期、日期和代码及主要样本区间（2026-10-01 至 11-30、12-01 至 12-11）。两段各 761、180 行，均未到 2,000 行。941 条样本中，MCP 返回的连板家数均为字符串、排名均为数值，与[本地接口文档](../../../docs/sources/tushare/股票数据/打板专题数据/0357_最强板块统计.md)标注的类型相反。未验证公共组件的实型、分页和日更实际可用时间。获批的 DG 板块列表及成分分别是 2,517 条、311,991 条，只有 12 月 11 日一日，由管理员指定 12 月 12 日实际采集结果归属前一日。不得用这份快照反推历史。

**起点抽查。** 对 2023-10-09 至 11-15 作有界请求，返回 11 月 13 至 15 日共 60 条，11 月 10 日单查为空。11 月 13 日华为概念上榜天数已是 49。若要保存官方上榜天数，不宜将取得的第一日强制计为 1。以上不能证明更早历史不存在。

### 当日统计能复现哪些字段

1. 当天同花顺涨停池有 61 只。按 A 股概念（`exchange=A, type=N`）的板块代码连接成分，以成员股票代码匹配涨停池。官方榜上 20 个板块的涨停家数均吻合。以同花顺标签的板数至少 2 计算连板家数，20 个均吻合。按板数最多、相同时标签跨度更长取连板高度，20 个也均吻合。这是单日观察，不能据此认定官方的同分规则。
2. 改用个股严格连续封板或自算天梯，分别只有 9 个板块的家数相同。按板块分别计数再相加，官方 66，后两种各 52，均含跨板块重复的股票。人工智能涨停 14 只，电子城、浙大网新连续两板，另有长虹美菱 6 天 5 板、国光电器 4 天 2 板。官方连板家数为 4。M10 的连续次数与本统计的多日多板须分开使用。
3. 板块列表的 395 个 A 股概念中，394 个有可用成分及当日行情。2026 一季报预增两者都没有。394 个中有 274 个的列表成分数与实际成员数不同，含全部 20 个上榜板块。人工智能列表为 1,082，成分有 1,089。只凭数量差异无法得出哪边滞后或影响了当日涨停数。

### 为什么不能宣称复现官方榜

| 核对方式 | 实际结果 |
|---|---|
| 只将官方入选的 20 个概念按涨停家数降序、再按涨跌幅降序 | 当日 20 个排名均一致。这种比较预先知道入选名单 |
| 对全部 394 个可算概念用同样规则，最后用代码确定顺序 | 自排前 20 与官方重合 15 个。官方榜外的融资融券、国企改革、沪股通、深股通分别有 30、25、19、17 只涨停，人民币贬值受益 7 只且涨 0.3453%。不能据此硬编码排除名单 |
| 同时纳入 A 股概念和行业 | 47 天的上榜代码中，按 12 月 11 日列表分类有 132 个概念、13 个行业、1 个没有对应记录。25 天出现这 13 个行业之一，共 28 条，例如 12 月 3 日化学制品排第 6。若直接纳入当日全部有成分和行情的概念及行业，12 月 11 日共 1,120 个候选，自排前 20 只命中 11 个。当前分类只用于辨认代码，不能当作历史成分 |
| 2026-10-01 至 12-11，47 个开市日，146 个代码，941 个日期和代码组合 | 没有重复业务键。11 月 6 日按单日重取仍有 21 条，跨境电商、充电桩同为第 11 名。不得固定 20 行或用名次作唯一键 |
| 用前一开市日是否上榜推算上榜天数 | 排除首日后，921 条中 9 条不符。智慧政务 12 月 2 日不在返回名单内，12 月 3 日上榜天数为 2。仅靠前一日公开榜单不能完整推算 |
| 逐日按代码与 DG 同花顺板块日线行情核对涨跌幅 | 939 条匹配且数值一致。2026 三季报预增（`886113.TI`）10 月 14、15 日有上榜记录但缺日线。用相同区间按代码回查行情源，该代码返回空，人工智能返回两日。无法据此断定 DG 漏采或还原源站当时状态 |

**建议。** 若要研究同花顺公布的历史排名及上榜天数，保留直接接入的价值。若目标是研究各板块的涨停数量和强度，优先从有当日成分的日期开始自算，明确板块范围、股票范围、连板含义及排序，保留明细供核对。两种结果不互相替代。先用后续开市日的同时点快照复查统计和选板差异，再决定是否正式采集。若决定接入，重新审计最早可用日期、字段实型、单日完整性、公共下载、历史来源和每日审计，另行确认方案与低层设计。

## 17. M11.1 最强板块统计双排名试算

**2026-12-13，DG 只读试算完成。** 管理员同意用东方财富概念板块和二级行业分别自算，保留封板家数和超额封板家数两种排名，暂不直采 `limit_cpt_list`。本节评估两种排名反映当日板块强度的效果。未新增资产、改调度或切换现有页面。

### 样本和计算

使用 2026-07-01 至 12-11 的全部 112 个沪深开市日。这段时间每天都有 128 个东财二级行业。按 [DG 路径](../../orchestrator/src/orchestrator/defs/paths.py)核对股票收盘封板与连板天梯、股票未复权日线行情、东方财富板块列表、板块成分和板块日线行情，五项各 112 份，文件大小合计 99,307,718 字节。用公共 DuckDB 连接在内存按月汇总成分，共 10,890,799 条日期、板块和股票组合，无重复键。没有回源。

1. 当日股票以[收盘封板与连板天梯](../../orchestrator/src/orchestrator/defs/io/stock_limit_streak.py)为准，含 ST。排除全日停牌 851 股次后共 621,792 股次，均匹配同日股票日线且收盘价相同。仅 `seal_status='封板'` 的 8,317 股次计入分子。炸板 3,097 股次、状态未知 76 股次均保留在交易股票分母中，证据冲突为零。
2. 按当日板块和成分代码关联。行业只取东财二级行业。源目录的概念须经[东方财富概念分类 v2](dagster-dc-concept-classification-plan-v1.md)确认为概念，风格、特殊及未映射项分开。先取两榜各前 20 的候选，过滤后按顺位补查，直至把尚未查询的代码全视作概念也无法进入任一前 20。合计核对 409 个候选代码，其中 311 个概念、87 个风格、4 个特殊、7 个未映射。按代码沿用 12 月版本，显示当日名称，未用最新成分倒推。**这是按当前分类回看历史，不能证明交易日当时已有该分类。**
3. 分别记全市场交易、封板家数为 N、F，板块内为 n、f。只对 f 大于零的板块排榜。家数榜按 f 降序，超额榜按 `f − n × F / N` 降序，用整数 `f × N − n × F` 比较，超额相同先比 f。其后均按板块日线涨跌幅降序、缺值最后、板块代码升序。排名不足时不补零封板板块，行业榜 10 月 22 日有 17 项、11 月 19 日有 19 项。
4. 取当日上榜板块的平均涨跌幅，再逐日等权平均。另算每个板块中已确认未封板的股票（含炸板，排除未知）的上涨比例，衡量其他股票是否跟涨。封板股覆盖率为榜内去重封板股票数除以当日全市场封板数，再按日平均。11 月 12 日超额概念榜第 12 名福建自贸区、第 19 名民营医院缺行情，保留家数，涨跌幅只取有价项。两榜前五均不缺行情。

### 概念榜在不同市场环境下的表现

按当日全市场交易股票的上涨占比从低到高分成三组。区间是样本实际范围，不作为日更参数。表内均为**家数榜 → 超额榜**。

| 上涨股票占比 | 交易日 | 前五板块平均涨跌幅 | 其他股票上涨比例 | 去重封板股覆盖率 |
|---|---:|---:|---:|---:|
| 5.62% 至 31.50% | 38 | −1.26% → −0.77% | 25.41% → 30.08% | 64.74% → 52.09% |
| 31.66% 至 61.07% | 37 | +0.79% → +1.50% | 54.35% → 59.94% | 63.25% → 52.85% |
| 61.19% 至 96.52% | 37 | +2.86% → +3.75% | 82.08% → 86.56% | 62.06% → 48.93% |
| 全部前五 | 112 | +0.78% → +1.47% | 53.69% → 58.61% | 63.36% → 51.30% |
| 全部前二十 | 112 | +0.74% → +1.21% | 53.14% → 56.16% | 86.00% → 76.87% |

- 超额榜前五的板块涨跌幅有 103 天更高，其他股票上涨比例有 99 天更高。两榜前五平均重合 2.84 个，第一名仅 33 天相同。央国企改革在家数榜居首 82 天，在超额榜居首 13 天。只看两榜各自独有的 242 个前五席位，其他股票上涨比例分别为 49.59% 和 60.97%。
- 11 月 27 日有 426 只封板，华为概念 129/671，超额 77.74 家，半导体概念 126/556，超额 83.52 家，第一名因此互换。11 月 20 日仅 5.62% 的股票上涨，超额榜前五全部下跌，平均跌 5.02%。强弱是相对的。
- 在 111 对相邻开市日中，概念前五次日仍在前五的平均数量为 1.97 → 0.73。按当天名单跟踪次日同代码板块，平均涨跌幅为 −0.1704% → −0.1738%。不能从当日强度推断次日有优势。

### 二级行业榜为何要区分前五和前二十

| 范围 | 板块平均涨跌幅 | 其他股票上涨比例 | 去重封板股覆盖率 |
|---|---:|---:|---:|
| 前五 | +2.03% → +2.24% | 64.11% → 64.92% | 35.42% → 33.98% |
| 前二十 | +1.35% → +1.25% | 59.30% → 56.78% | 75.71% → 71.64% |

两榜第一名有 92 天相同。超额榜前二十独有的 455 个席位中，394 个只有一只股票封板，家数榜独有席位中为 177 个。以 7 月 17 日为例，厨卫电器 9 只中 1 只封板，其他 8 只均未上涨，行业跌 1.72%，超额仍排第三。

112 天中有 105 天的行业家数榜第 20 和第 21 名同家数。此时优先选当日涨幅较高的行业，本身就会影响比较。只在试算中改为同分按代码排，前二十超额榜相对家数榜的涨跌幅差从 −0.10 变为 +0.39 个百分点。另按原同分规则剔除单股封板行业后重排，差距缩至 −0.01 个百分点，只有 24 天够 20 个行业。两项均为敏感性核对，未改变正式口径。

### 复核及下一步

- 把 7 月 17 日、11 月 20 日、11 月 27 日和 12 月 11 日的板块成分重新按股票代码去重，以股票日线与封板状态交集复算。两类板块、两种排名的前二十共 320 个位置，代码、交易家数、封板家数、超额和其他股票上涨比例均一致，前五去重覆盖数 16 组均一致。
- 每个封板股次都只匹配一个二级行业。全部交易股票中 55 股次未匹配、4 股次匹配多个，涉及 16 天。仅取其余 96 天，概念前五超额榜平均涨跌幅仍高 0.69 个百分点，其他股票上涨比例高 4.95 个百分点。仅取无未知封板状态的 54 天，两项仍高 0.66 和 4.68 个百分点。无法由此证明更早的历史成分完整。
- **建议**用超额榜看概念当日强度，家数榜看封板覆盖。二级行业保留两种排名，前五可用超额，展开到前二十同时展示封板家数和交易家数，避免把单股封板解释成整个行业走强。暂不增加硬性家数门槛或分数权重。M11.2 再审计历史成分、分类版本与可用起点。

## 18. M11.2 历史板块成分与分类审计

**2026-12-13，只读审计完成。** 为了让两个榜单能按同一段历史比较，建议把 **2026-05-27** 作为首版共同试算起点。此后行业范围稳定，已知封板股票都能落到唯一二级行业。概念成分仍存在会改变名次的差异，正式生成历史榜前应先处理下列样本。起点和修正办法待确认。本轮没有修改正式数据或调度。

### 历史覆盖

按 SSE 开市日核对 2024-12-20 至 2026-12-11。经批准按月只读核对东方财富板块列表、成分、日线行情、股票收盘封板与连板天梯各 479 份，以及概念分类、行业层级、股票身份映射和股票生命周期四份快照。共 1,920 份，文件大小合计 249,810,130 字节。公共 DuckDB 连接只在内存计算，禁用磁盘溢写。四项分别有 348,603、35,414,561、478,721、2,621,148 行。分区日期符合，前三项分别按日期和板块、日期和板块及股票、日期和板块，最后一项按日期和股票检查，未见重复键。成分表中的板块都在同日目录内。文件齐备并不能证明每个板块的成分齐备。

| 时间段 | 开市日 | 目录二级行业数 | 主要证据 |
|---|---:|---:|---|
| 2024-12-20 至 2025-05-29 | 104 | 0 | 11 天有已归类概念整板没有成分，不能从行情补出关系 |
| 2025-05-30 至 2026-02-13 | 177 | 61 | 8 天有已归类概念整板没有成分。按有效期试用股票身份映射，13,133 次封板中仍有 3,651 次无法对应唯一二级行业。旧行业划分不宜套用今天的 128 个行业 |
| 2026-02-24 至 05-26 | 62 | 128，3 月 6 日为 80 | 13 天共 133 次封板无法对应唯一二级行业。4 月 9 日只有 100 个源目录概念，前后两个开市日各有 484、494 个 |
| 2026-05-27 至 12-11 | 136 | 128 | 17,408 个二级行业日、55,162 个已归类概念日均有成分，10,883 次封板全部对应唯一二级行业。仍有 72 股次无行业、4 股次属于两个行业，均未封板 |

- 旧代码按[连板天梯的日期条件](../../orchestrator/src/orchestrator/defs/io/stock_limit_streak.py)先直接匹配，找不到时再使用当日生效的身份映射，同板块同股票去重。这项对照包含推断的改名记录，只用于估算旧代码影响。2026-02-24 起两类榜单均未因映射而改变。生命周期核对发现 245 股次在退市日或其后仍在连板天梯中，全部是全日停牌，均已排除。
- 选择 5 月 27 日的依据是 5 月 26 日仍有 364 只交易股票没有二级行业，48 个已归类概念和 4 个二级行业的目录涨跌家数之和大于成分行数。当天全市场 5,504 只交易、64 只封板。新能源车在 DG 有 250 只交易、6 只封板，当前按当天板块回查有 677 只交易、仍为 6 只封板。只替换该板块重算，超额从 +3.09 降到 −1.87，名次由 14 变为 158。电池技术的封板数则从 0 变为 6。
- 此后 136 天共 754,040 个交易股次，23 天有未匹配或多重行业归属。11 月 12 日能辉科技同时出现在电力、专业工程，按股票回查仍有两条。12 月 2 日博瑞传播同时出现在教育、软件开发，当前回查只见软件开发。保留原始关系和待核原因，不任意指定唯一行业。另有 103 次封板没有入选范围内的概念，概念无需覆盖每只股票。

### 分类版本与行情

以交易日、板块代码连接当日目录和成分。按[概念分类 v2](dagster-dc-concept-classification-plan-v1.md)的 12 月 9 日参考目录区分 433 个概念、121 个风格、13 个特殊板块。按当日目录的行业层级取二级行业，再对照[行业层级 v1](dagster-dc-industry-hierarchy-low-level-design.md)的 7 月 31 日基准。5 月 27 日起每日的 128 个二级行业代码和名称都与基准相符。

建议把概念历史标明为按指定版本回看，保留当日名称和所用分类版本。136 天中有 12 个已归类概念的历史名称与参考名不同，例如国产芯片后来叫芯片概念。另有 14 个代码未映射，分别是 6 个早期业绩类板块及 12 月 11 日的 8 个新板块。保留待分类记录，未确认前不入概念榜。不要把指定版本回看当作当日已知分类。

11 月 12 日新见的 23 个概念次日才首次出现行情，8 个当天有封板股。保留家数和空涨跌幅，按第 17 节的同分规则处理。其余已归类概念和全部二级行业在建议时段均有行情。

### 成分问题怎样改变排名

用[东方财富板块列表](../../../docs/sources/tushare/股票数据/打板专题数据/0362_东方财富概念板块.md)、[板块成分](../../../docs/sources/tushare/股票数据/打板专题数据/0363_东方财富板块成分.md)和[板块行情](../../../docs/sources/tushare/股票数据/打板专题数据/0382_东财概念板块行情.md)做定点核对。Tushare MCP 按日期和板块查看 19 天的 42 组板块成分，16 组当前返回更多股票。对其中 16 组和 3 组对照再核 Raw、Silver，9 天合计 6,451 个成分键，两层完全相同。样本按问题选择，不能用 16/42 估计全市场出错概率。

1. **可从当前源站取到更多成分。** 建议时段内抽查的 29 组中有 8 组出现这种差异。分别用默认和显式字段请求，两次按交易日期、板块代码、股票代码、名称核对一致。10 月 20 日毫米波概念从 6 只变为 56 只，封板数从 0 到 1，新增移远通信。11 月 13 日汽车电子从 200 到 332 只。11 月 26 日涉及央国企改革、华为概念、机器人概念、人工智能、半导体概念、电池技术。
2. **11 月 26 日榜首会变。** 当日全市场 5,578 只交易、68 只封板。央国企改革在 DG 有 1,370 条成分，当前同日源站有 1,451 条，多出的 81 条也都在相邻两天 DG 中。交易股由 1,370 到 1,450，封板仍为 23，超额从 6.30 降到 5.32。将当日复查的 9 个板块按本次结果重算，其余板块不动，前三由央国企改革、华为概念、海洋经济变为华为概念、海洋经济、央国企改革，前五名单不变。第 17 节的居首 13 天仅描述原 DG 文件，这次局部替换会变成 12 天。未做全板块回源。
3. **源站自身仍有冲突。** 10 月 15 日大数据的领涨股吉大正元、10 月 20 日无人机的领涨股日海智能，当天都确认封板。源站目前的目录仍列这两只股票，按板块、按股票双向查成分却都没有该关系，DG 两个板块均算出零封板。重取同一份成分未能解释冲突，不用前后日或领涨字段补造关系。
4. **为何既有检查未拦截。** [成分写入](../../orchestrator/src/orchestrator/defs/assets/dc_board.py)按板块取数，与 Prod 成分键有差异时才针对差异板块复查。[关联检查](../../orchestrator/src/orchestrator/defs/asset_guards/dc_board_relations.py)只核对成分表出现的板块是否在目录中。10 月 20 日和 11 月 26 日的正式采集记录显示，当晚与 Prod 的成分键差为零，复查请求为零。现有证据不能认定 DG 当晚漏下载，也不能确定之后的具体修订时间。

### 对 M11.1 的复核与建议

建议时段内，54 个概念日的目录上涨加下跌家数超过成分行数，4 个概念日的领涨股未落在成分中。另查前后开市日都有同一成分、当日却缺失且股票封板的情况，共 6 个概念日、12 条关系。这个比较仅作事后核查，不能用于当天选板。三项与缺行情合并去重，共 29 天、81 个概念日需要解释，不能将其一律视作缺数。

用本次分类全表重算第 17 节的 112 天，概念两榜前五重合 318 席、首位相同 33 天，平均涨跌幅与原试算一致。剔除其中触及上述四项的 21 天，剩余 91 天的家数榜、超额榜前五平均涨跌幅分别为 0.92%、1.60%，超额榜有 84 天更高。支持保留双排名，单日名次仍取决于成分版本。

**下一步建议。** 先处理上述 3 天 8 个有补充证据的板块，修正应落在上游成分，核对受影响的下游后再发布。无法解释的源站冲突需在结果和每日审计中明确显示，避免将有冲突的零封板当成确认无封板。日常从当日已读的目录和成分统计差异，仅对疑点板块复查。更早的历史另行评估，无需为此推迟首版。正式修正、生成历史和启用日更均未执行。
