# DG 同花顺涨跌停榜单低层设计 v1

2026-12-13 · M9.4 历史登记及独立验收完成，M9.5 日更已启用，待交易日验收 · [接入方案及实测表](dagster-limit-list-ths-onboarding-plan-v1.md) · [本地源文档 0355](../../../docs/sources/tushare/股票数据/打板专题数据/0355_涨跌停榜单（同花顺）.md) · [官方文档](https://tushare.pro/document/2?doc_id=355)

## 1. 实现范围

目标是让日更和历史使用相同的请求、文件与检查逻辑。`limit_list_ths` 已在 DG 源码中登记，尚未重载正式环境。下表列出实现和复用依据。源码位置以 `lake_console/orchestrator/src/orchestrator` 为起点。

| 位置 | 变更与依赖 |
|---|---|
| `tushare_download/contracts/limit_list_ths.py`、[合同注册](../../orchestrator/src/orchestrator/tushare_download/contracts/__init__.py)、[传输绑定](../../orchestrator/src/orchestrator/tushare_download/dataset_transport_mapping.py) | 新增 `LIMIT_LIST_THS_CONTRACT`，接口、数据集与合同名均为 `limit_list_ths`，版本 1，使用现有 `http_pro`。不改组件协议和现有合同 |
| `defs/run_contracts/limit_list_ths.py`、[列定义](../../orchestrator/src/orchestrator/defs/run_contracts/asset_column_schemas.py)、[资产目录](../../orchestrator/src/orchestrator/defs/catalog/lake_assets.py)、`defs/catalog/name_mapping.py` | 行情域 `QUOTE_DATA`，组 `quote`，中文名“同花顺涨跌停榜单”。登记两层分区布局、来源、字段、说明、检查、逐文件原子替换、历史事件策略。Raw 仅 Tushare，Silver 仅从 Raw 派生 |
| [路径](../../orchestrator/src/orchestrator/defs/paths.py)、[分区](../../orchestrator/src/orchestrator/defs/partitions.py) | 新增 `raw_limit_list_ths_path`、`silver_limit_list_ths_path`，共用专属动态分区 `cn_a_limit_list_ths_trade_days`，避免提前改变其他资产的分区 |
| `defs/{assets,io,jobs}/limit_list_ths.py`、`defs/checks/limit_list_ths_checks.py` | 资产 `raw_tushare_limit_list_ths`、`silver_limit_list_ths`。检查 `raw_tushare_limit_list_ths_partition_contract_check`、`silver_limit_list_ths_partition_contract_check`。作业 `raw_limit_list_ths_update_job` 仅选择两层及关联检查。共享日历为只读前提 |
| `defs/sensors/limit_list_ths_sensor.py`、[每日审计登记](../../orchestrator/src/orchestrator/defs/daily_data_audit/registry.py) | `limit_list_ths_trade_day_partition_sensor` 和 `raw_limit_list_ths_update_job_sensor` 默认 STOPPED。登记双层审计，在隔离 Definitions 中验证加载、检查绑定与任务选择 |
| `defs/bootstrap/limit_list_ths_history.py`、`defs/bootstrap/limit_list_ths_history_events.py` | 按[板块日线历史入口](../../orchestrator/src/orchestrator/defs/bootstrap/ths_daily_history.py)区分计划、写文件、月度验收、事件预演和正式登记。只复用经核实的公共能力，不调用其他数据集的发布入口 |

[Prod 数据集定义](../../../src/foundation/datasets/definitions/market_equity.py)使用五类乘三个市场。[请求构造](../../../src/foundation/ingestion/request_builders.py)将连板池改成连扳池。[Prod 原始表](../../../src/foundation/models/raw/raw_limit_list_ths.py)使用请求类别和请求市场作为键的一部分。M9 直连源接口，不导出 Prod，不生成查询辅助列。原资产族的两阶段 Prod 投影规则只适用于那条历史路线。现有[涨停概览](../../../src/biz/queries/wealth/market/limit_up/limit_up_summary_query.py)和[涨停结构](../../../src/biz/queries/wealth/market/limit_up/limit_up_structure_query.py)继续读原服务表，不改变数据源、展示、API 或调度。

## 2. 一日五类的请求与分页

以 [每日涨跌停名单](../../orchestrator/src/orchestrator/defs/io/limit_list_d.py) 为公共下载入口参考。[任务校验](../../orchestrator/src/orchestrator/tushare_download/task_input.py)、[单元展开](../../orchestrator/src/orchestrator/tushare_download/unit_planner.py)、[请求构造](../../orchestrator/src/orchestrator/tushare_download/request_builder.py)已支持将枚举分别作为单元。每个日期调用一次 `TushareDownloader.load()` 取得下载器，在一个 `download(task, control=…, on_progress=…)` 会话里顺序消费五份 `UnitResult`。历史进程可在会话之间复用已加载的下载器。

- 业务入口只传 ISO 开市日 D。构造 `DownloadTask("limit_list_ths", DownloadMode.BY_POINT, points=(D,), enum_values={"limit_type": CATEGORIES})`。`CATEGORIES` 按涨停池、连扳池、冲刺涨停、炸板池、跌停池排列。合同以 `EnumRule` 声明五个值，`unit_enum_dimensions=("limit_type",)`。缺省枚举不允许静默只取涨停池。
- `trade_date` 由 `TimeRule` 转 `YYYYMMDD`。`limit_type` 单值必传。两参数均为字符串。日更不传市场、股票、日期区间，不提供运营侧分类筛选。源接口可选参数不自动成为业务入口。
- [分页实现](../../orchestrator/src/orchestrator/tushare_download/page_download.py)用策略 2，`limit=4000`，每类 `offset` 从 0 起、步长 4,000。无总数时短页或空页结束，整页继续。重试、取消、分页、HTTP 和进度走组件。不得手写下载循环。
- 由单元的枚举、`request_inputs` 与完成标志确认每个类别，不能从返回的非空行反推请求是否发出。接受五类各一次成功结果，包含成功且字段齐全的空类。空响应体、无字段无记录按[组件协议](../../orchestrator/src/orchestrator/tushare_download/source_response.py)处理，禁止伪装成功。每类保存结果行数、接受页数、末偏移、请求数和重试数，记录采集起止时间。五类齐备且合计非空后一起交付。
- 仅比较同日相同榜单内的股票。源行日期和类别应与请求一致，分区业务键 `(trade_date, ts_code, limit_type)`。同股跨榜保留，跨页重复或同键冲突停止，不能用后页覆盖、按代码去重或自动改成分市场下载。市场保留源值，不按后缀推算。出现同键跨市场的真实反例先复核合同。

### 2026-12-13 只读证据

| 核验对象 | 结果及含义 |
|---|---|
| 不指定日期、只传股票 | 指定身份四列且无业务参数返回 5,000 条涨停池记录，跨日期。只传 003018.SZ 返回 39 条。均不能用于指定日五类交付 |
| 点、区间和休市 | 2026-05-15 指定金富科技炸板池返回 1 行。该股 5 月 14 至 18 日默认池只返回 14 日和 18 日。12 月 12 日默认池返回空。日期由日历决定 |
| 默认与显式字段 | 12 月 11 日默认 61 行、18 列。显式 24 列补齐四个时刻、涨速和总市值。额外请求 `query_market`、`query_limit_type`、`ts_name` 未返回这些列。源实际字段为 `limit_type` 和 `market_type` |
| 类别 | 12 月 11 日传“连板池”返回 0 行，传“连扳池”返回 20 行。000721.SZ 同时有涨停池和连扳池，前者有原因，后者原因为空。两条都要保留 |
| 正常空类 | 2024-02-20 是开市日，五类分别为 154、88、19、26、0 行。跌停池按 HS、GEM、STAR 分查也都返回空。实际验收需区分带字段的空数组和无有效响应，MCP 只能看到结果数组 |
| 深分页 | 见方案五日及 8 页对照。额外在无日期默认池显式使用偏移 0 和 4,000，各得 4,000 行，两个页面的交易日和股票组合共 8,000 个，未发现重复。只取两页，不能推断全历史无漏行 |

## 3. 物理合同

下表按请求顺序保留所有列，数值精度取自 [Prod 已有字段类型](../../../src/foundation/models/raw/raw_limit_list_ths.py)，按本次 5,697 行 MCP 样本核过范围。已按第 8 节的五日取数核对公共组件解析值与两层文件。没有依据将空值补为 0、按比例换算、修正原因或替换标签。

| 业务名称及字段（按顺序） | 源类型 | Raw → Silver | 可空与处理 |
|---|---|---|---|
| 交易日 `trade_date` | 字符串 | VARCHAR → DATE | 必填，按八位年月日严格转换 |
| 股票代码 `ts_code` | 字符串 | VARCHAR → VARCHAR | 必填，保留后缀 |
| 股票名称 `name` | 字符串 | VARCHAR → VARCHAR | 可空，原文 |
| 价格 `price` | 数值 | DECIMAL(18,4) → 同型 | 可空，元 |
| 涨跌幅 `pct_chg` | 数值 | DECIMAL(10,4) → 同型 | 可空，百分数 |
| 打开次数 `open_num` | 整数 | INTEGER → INTEGER | 可空，校验整数值，不截断 |
| 涨停原因 `lu_desc` | 字符串 | VARCHAR → VARCHAR | 可空 |
| 榜单类别 `limit_type` | 字符串 | VARCHAR → VARCHAR | 必填，源值 |
| 涨停标签 `tag`、涨停状态 `status` | 字符串 | VARCHAR → VARCHAR | 均可空 |
| 首次涨停 `first_lu_time`、最后涨停 `last_lu_time`、首次跌停 `first_ld_time`、最后跌停 `last_ld_time` | 字符串 | VARCHAR → TIMESTAMP | 均可空，样本非空值 7,702 个，均为包含日期的本地时刻，按上海时间解析到秒，不截为日期 |
| 封单量 `limit_order`、封单金额 `limit_amount` | 数值 | DECIMAL(20,4) → 同型 | 均可空，分别保留 |
| 换手率 `turnover_rate` | 数值 | DECIMAL(12,4) → 同型 | 可空 |
| 实际流通 `free_float`、最大封单 `lu_limit_order` | 数值 | DECIMAL(20,4) → 同型 | 均可空。五日最大封单全为空，保留列，不能承诺有值 |
| 近一年涨停封板率 `limit_up_suc_rate` | 数值 | DECIMAL(10,4) → 同型 | 可空，保留源比例 |
| 成交额 `turnover` | 数值 | DECIMAL(20,4) → 同型 | 可空 |
| 涨速 `rise_rate` | 数值 | DECIMAL(10,4) → 同型 | 可空 |
| 总市值 `sum_float` | 数值 | DECIMAL(20,4) → 同型 | 可空 |
| 市场类型 `market_type` | 字符串 | VARCHAR → VARCHAR | 保留实际返回。五日均有值，市场取值不作排除条件 |

除键列外允许源空值。样本数值最多四位小数，不能据此猜测未观测字段的精度。时间和数值格式不符时保留错误位置并停止，不能静默舍入或转空。Raw、Silver 都不引入 `query_limit_type`、`query_market` 或 Prod 系统列。

## 4. 单日交付、恢复与审计

1. 校验目标日属于已批准范围且日历开市。历史与日更使用同一按日函数。无同日板块、其他涨跌停资产或 Prod 依赖。以[同花顺板块日线发布](../../orchestrator/src/orchestrator/defs/io/ths_daily.py)核对数据流，复用现有路径安全、指纹、检查点写入和[文件提升](../../orchestrator/src/orchestrator/defs/io/ths_index.py)能力。板块日线按单一代码查重、整日只算一个分页序列，这两项不适用于多榜单。
2. 约定 `D` 为 `YYYY-MM-DD`。正式路径分别为 `/Volumes/datasource/data_lake/raw/tushare/limit_list_ths/trade_date=D/part-000.parquet`、`/Volumes/datasource/data_lake/silver/stock/limit_list_ths/trade_date=D/part-000.parquet`。仅在 `/Volumes/datasource/data_lake_staging/limit_list_ths/<原运行或历史计划标识>/<D>/<层>/` 放候选与逐文件检查点。用配置化 DuckDB，按 `limit_type,ts_code` 排序，`hive_partitioning=false` 核对文件实际列。
3. 五类全部成功后写 Raw 候选。逐列核对类型、业务键、分区、各类行数及与本次输入的双向差集，保留重复次数。候选完整并持久化目标、日期、合同、采集证据、摘要和提升状态后，同文件系统 `os.replace` 原子提升，回读并更新检查点。每次只提升一份。日更 Raw 检查通过后，Silver 只读此版本 Raw，转换日期及四个时刻，逐键逐列核对后同法发布，记录 Raw 的 SHA-256。历史入口以对应文件验收替代调度前置，正式事件再单独登记。
4. 下载或校验中断且没有完整 Raw 候选时从该日首类开始。已验证候选按检查点继续。若提升后未记完成，按目标文件与摘要核实后续记。Raw 已完成时只补 Silver，不回源。正式文件已有但无匹配证据、版本冲突或校验失败时停止，保留现场。检查或事件中断只从原运行或原计划续办未完成部分，不删除成功事件。历史写入期间日更保持关闭，同日不配置第二个写入口，不新增常驻锁或状态表。
5. 两层各有同分区、阻断式的合同检查。Raw 核对本次五份成功单元、请求类别、各自分页终止、分类计数与文件。Silver 核对固定 Raw 版本、两层计数及转换后双向差集。按日检查目标文件，不扫别日，不回源重算。字段名、物理类型和中文说明登记在定义，物化只记日期、采集区间、路径、源行数、分类计数、请求统计、摘要与 `audit_file_version`。检查失败报告具体类别及差异样例，不将源端分类解释为盘口真值。
6. 按[日线检查](../../orchestrator/src/orchestrator/defs/checks/ths_daily_checks.py)写 `audit_coverage`。`rule_version=limit_list_ths_v1`，`file_version` 指向被检文件，`inputs` 在 Silver 绑定 Raw 摘要。`expected_count` 为实际收到的五类行数合计，`actual_count` 为落地唯一键数，缺、多和样例按核对结果填写。检查完整的含义限于源响应交付。两层均在 `test_asset_check_incremental_governance.py` 登记检查及 readiness，避免遗漏。
7. 在 `THS_TRADE_DAY_CONTRACTS` 增加本合同。日更交接前 `FIRST_DAY=None`。交接后从指定开市日开始要求当日精确分区与业务日期，次日 00:00 到期。[证据加载](../../orchestrator/src/orchestrator/defs/daily_data_audit/evidence.py)与[摘要](../../orchestrator/src/orchestrator/defs/daily_data_audit/summary.py)走现有分支。检查必须绑定相应物化，覆盖信息要与当前文件版本一致。测试物化后未检查、错绑、文件替换、检查失败、迟到刷新和通知，不能用旧成功记录放行。历史补登不追溯要求旧日报。

8. M9.2 隔离反例中，更新 Raw 文件时间后传感器停止请求，但只比较物化与检查事件的日报仍判齐备。为落实第 7 条，在 [日报任务](../../orchestrator/src/orchestrator/defs/daily_data_audit/jobs.py) 对该榜单任一层的迟到刷新同时选取两层，在 [摘要](../../orchestrator/src/orchestrator/defs/daily_data_audit/summary.py) 按 Raw、Silver 顺序复核各自物化路径的当前版本，并比对 Silver 引用的 Raw 摘要。只核对本次计算的榜单，两层最多各一次文件属性核对，复用同批事件，不扫 Parquet、不改变其他资产。已换版、文件不可用或引用错版时对应层待复核，不能用已失效的 Raw 把 Silver 判齐。缺检查、检查失败时沿用现有待核验状态。测试正常迟到、换版、错绑和告警。此检查在日报计算时生效，不增加文件系统监听。

## 5. 调度与开销

参考[同花顺板块日线调度](../../orchestrator/src/orchestrator/defs/sensors/ths_daily_sensor.py)和[性能规范](dagster-data-pipeline-performance-governance.md)。分区、日更使用现有标签与游标构造器，域 `QUOTE_DATA`，分别采用 `PARTITION_REGISTRATION`、`ASSET_UPDATE`。通过 `build_asset_update_run_key` 与 `build_run_request` 传递目标。先判断交接日、上海时间和日历，再选最近 10 个应交付日，限制在历史下限和交接日起。分区单次最多登记 2 日，日更自 19:30 起每轮只选最早可行动的 1 日。

- 热路径不请求源，不读行情内容。一次窗口查已登记分区。日更按两层合查两项检查，分层批查最新物化 ID，按非空 ID 批次每层最多读 10 条物化。至多核对 20 个正式文件的版本，遇首个未齐日只查该日最近一次运行。遵循现有作业恢复规则，已有运行、部分交付或冲突时指明原运行及缺项，不另发重复作业。连续缺口超过窗口由历史入口按批准范围处理。
- 每日五类各一单元。没有可信总数时第 i 类有 `nᵢ` 行，成功页数为 `floor(nᵢ / 4000) + 1`，包含满页后的结束页。各类相加再加实际重试。整类零行仍要有成功响应。五个样本日均为 5 页。页数完整性核对按类计算，不能用合计行数除以页长。
- 历史按日串行，日更与历史不重叠。公共组件负责有限同页重试，业务侧按[成分下载节奏控制](../../orchestrator/src/orchestrator/defs/io/ths_member_download.py)的方式在会话之间、单元与页之间约束请求节奏，重试计入配额。以官网每分钟 500 次计算，连续请求起点间隔按 60/500 秒，考虑同凭据的其他调用。不得直接复用板块成分每分钟 200 次的数值。以回调观察分页与重试，取消由 `DownloadControl` 负责，观察回调不能决定成功或吞掉主流程异常。
- 使用[公共配置](../../orchestrator/src/orchestrator/tushare_download/configuration.py)已有单元内存 2 GiB、单响应 64 MiB 上限。这些限制不代表实际内存使用。会话只持有当类结果并将必要列转入当日缓冲，逐日释放。DuckDB 沿用[连接配置](../../orchestrator/src/orchestrator/defs/duckdb_connection.py)，默认 4 线程、16 GB 内存、临时空间配置上限 512 GB。不得自行直连或修改机器配置。
- 每日两份正式文件和两份检查点。候选验收各读本层一次并核对输入，Silver 另读当天 Raw。发布后正式检查分别只读 Raw、Raw 与 Silver。单日合并关系尽量在连接内复用。记录真实连接数、逻辑校验与实际扫描、文件字节、峰值内存、临时空间、等待时间和总耗时。五日样本按紧凑 JSON 数组 UTF-8 编码为 43,611 至 1,465,137 字节，仅为体积参照，不能当作 HTTP 流量、内存或 Parquet 大小。

## 6. 历史初始化和交接

以 2023-11-01 至 2026-12-11 为**测算范围**。已只读核实日历有 1,137 个自然日、日期不重、开市标志无空，38 个月，单月最多 23 个开市日。

| 年份 | 开市日 | 每类一页时请求 | 两层文件 |
|---|---:|---:|---:|
| 2023 年 11 月起 | 43 | 215 | 86 |
| 2024 | 242 | 1,210 | 484 |
| 2025 | 243 | 1,215 | 486 |
| 2026 年至 12 月 11 日 | 228 | 1,140 | 456 |
| 合计 | 756 | 3,780 | 1,512 |

- 以每类一页且无重试计算。原 15 路需 11,340 次，本方案少 7,560 次。3,780/500 = 7.56 分钟为配额折算，不是耗时保证。中断后已验文件不再请求，未生成完整 Raw 候选的当日重新执行五类，常规多 5 次请求，实际按页数公式计算。
- 只读计划先核对日历逐日完整、正式路径、独占窗口、同设备和空间。冻结实际首末日、日期集合及合同摘要。首日验收后按月继续，正常每月最多 23×5 = 115 次基础请求、46 份文件。按日期、类别、页码、请求、重试和已完成天数报告进度。逐页及逐日检查取消，每层提升前再次检查。跨月恢复先验已有月份，只写剩余层，不能仅凭游标跳过。
- 历史文件写后按月核对目录日期、物理列、每类计数、唯一性、摘要、两层完整内容与检查点。完整续跑核验、写后独立验收、事件预演、正式登记读回、最终独立验收每轮分别按最多 1,512 份文件计，五轮都覆盖整段时合计 7,560 文件次，不含正常写入校验。单轮按月处理，除当日样本外不在内存攒全历史。月底验收按月批读和聚合，不逐日深查 Dagster 事件库。
- 历史总行数、压缩后体积及耗时尚未实测，不将极端样本均值外推。正式批量前以获准的样本记录每层字节、行数、连接、请求和读回耗时，日均体积乘实际开市日数作为估算，另列峰值日。逐月按实测更新剩余空间及每轮验收预算。预算或来源冲突时停在当前月，不先启动全历史。
- 正式事件参照[板块日线登记](../../orchestrator/src/orchestrator/defs/bootstrap/ths_daily_history_events.py)。预演只读，正式登记初始全空时为 756 个分区、1,512 条物化、1,512 条成功检查。按月批量读取现存证据，按分区先 Raw 后 Silver，先物化后检查。仅对已验文件登记，验证资产、日期、检查名、文件版本和目标物化 ID。缺检查只补已验对应检查，错版或失败停止，不删事件，不改行情文件。
- 正式交接另行批准，届时重新核对日历、历史末日、全量验收、现有部署差异和运行冲突。只启用本数据集两个传感器。暂停时先停新申请，保留已经发布的文件和事件。首两次真实运行核对五类完成、用时及两层检查，第二日再核实首日日报。

## 7. 开工及验收清单

管理员已批准 M9.2 的 DG 专项开发、隔离测试和以下有界取数。仅此步使用现有凭据，通过公共组件读取 2023-11-01（起点）、2024-02-20（空类）、2025-04-07（最大单类样本）、2026-05-15（金富科技炸板）和 2026-12-11（同股多榜及 ST）五日，各五类。按现有样本各类均未满页，合计 25 次基础请求、3,646 条预期对照记录，重试另计。源端如有修订应逐条归因，不能把原数量硬编码成门槛。另在隔离环境回放 400 行一页的深分页样本，不改变正式页长。隔离文件在 `/private/tmp` 本次专用目录，验收后清理。正式凭据只用于指定源请求，隔离测试不连接正式 DG，不使用正式湖目录。M9.3 及以后另行批准。

| 目标 | 开发与隔离回归 | 真实验收 |
|---|---|---|
| 合同与请求 | 新增 `tests/test_limit_list_ths_contract.py`。核验注册、绑定、24 列顺序、五单元实际请求、无市场参数。错别字、遗漏一类、一个空类、全空、空响应体、整页后空页、第六页重复、同页重试和取消。正常多页与同股多榜必须通过 | 先获准使用正式凭据，经组件只下载到隔离目录。复核 12 月 11 日五类、金富科技、五日表中最大单类和实际合法空类的原始字段。直连类型或字段有差异时先复核设计 |
| 文件与质量 | 新增 `tests/test_limit_list_ths_files.py`。用实测字段及独立字面值核对跨榜、ST、空标签、四时刻、数值和零值。错日、缺列、错误类别、同键重复、精度损失、正式文件换版和两次提升前后中断均能暴露。正常重启不重复请求已验 Raw | 隔离读回比对源、Raw、Silver 的各类数量和 24 列，测试时间归一化。记录不通过的字段和样本，不能用模拟下载宣称真实接口通过 |
| 调度与每日审计 | 新增 `tests/test_limit_list_ths_sensor.py`，覆盖未交接、休市、未到时点、当日可运行、已交付、超窗、失败续办、缺失与迟到。同步 `test_asset_governance_contracts.py`、`test_asset_check_incremental_governance.py`、`test_run_contract_static_gates.py` 及相关日报回归 | 核对首次自动采集、次日汇总和第二次自动更新。既有资产审计范围与起点保持不变 |
| 历史与事件 | 新增 `tests/test_limit_list_ths_history.py`，覆盖无授权预演不写、日期缺口、空月处理、跨月中断、已完成月份复用、补检查不重复物化、错误绑定、额外分区和全范围终验 | 按方案分开批准首日文件、分月写入及读回、正式事件、日更交接。每步通过后再进行下一步 |

## 8. M9.2 隔离验收记录

2026-12-13，按第 7 节批准范围，仅通过 [DG 公共下载组件](../../orchestrator/src/orchestrator/tushare_download/contracts/limit_list_ths.py)调用 5 日 × 5 类。25 次请求全部成功，重试 0 次，成功空类也保留 24 列。再次按 3,646 个业务键逐列对照已取的 MCP 样本数据，缺键、多键、字段差异均为 0。未再次使用凭据获取样本。下表先列真实请求耗时，再列基于本次真实返回的隔离回放结果，两段单独计时。

| 交易日 | 源行数 | 取数会话秒数 | Raw 字节 | Silver 字节 | 隔离作业秒数 |
|---|---:|---:|---:|---:|---:|
| 2023-11-01 | 86 | 2.30 | 11,328 | 10,929 | 0.357 |
| 2024-02-20 | 287 | 2.38 | 23,147 | 22,717 | 0.354 |
| 2025-04-07 | 2,952 | 2.88 | 128,876 | 127,585 | 0.756 |
| 2026-05-15 | 202 | 2.26 | 19,229 | 18,721 | 0.296 |
| 2026-12-11 | 119 | 2.28 | 14,378 | 13,959 | 0.289 |

- [按日写入](../../orchestrator/src/orchestrator/defs/io/limit_list_ths.py)和[两层检查](../../orchestrator/src/orchestrator/defs/checks/limit_list_ths_checks.py)复用了本次 25 个下载结果。独立读回按交易日、榜单和股票排序，日期及四时刻用 Python 独立解析，比对所有列，3,646 行均一致。金富科技 5 月 15 日在炸板池。12 月 11 日西安饮食两榜均保留，涨停原因一条有值、一条为空，*ST开元在涨停池。
- 4 月 7 日跌停池 2,902 行再次由脚本模拟分页传输，公共下载组件按 400 行一页回放，末偏移 2,800，合计 8 页，结果与单页一致。第六页重复样本阻止发布，正常六页样本通过。此项与第 2 节已完成的真实分页取数分开统计，不推断所有历史日均完整。
- [日更作业](../../orchestrator/src/orchestrator/defs/jobs/limit_list_ths.py)在独立实例、临时日历和临时湖中消费真实响应，模拟已交接。5 次运行均成功，10 份物化、10 项同分区检查及每日审计均通过。单日 4 个 DuckDB 连接。另一次相同回放统计行情 Parquet 读取入口，每日候选 Raw、Silver 各一次，已提升 Raw 4 次、Silver 1 次。包含 Silver 生成、候选核对和正式路径的检查，不含日历、文件摘要或操作系统缓存。没有把调用次数当作物理磁盘读取量。
- 独立文件读回试验复用 1 个连接，单日两层校验 0.009 至 0.042 秒。该进程含导入、写入、读回及分页回放的峰值常驻内存 274,382,848 字节，结束检查时 DuckDB 临时目录内文件共 0 字节。真实会话耗时合计约 12.10 秒，含验证脚本主动间隔，组件统计的重试等待为 0 秒。隔离作业未计网络耗时。正式执行的临时空间峰值、实际磁盘流量和端到端耗时仍待首日核实。
- 两层合计 390,869 字节，最大样本日 256,461 字节。若套用五日均值，按 756 日估算两层共 390,869 ÷ 5 × 756 ≈ 59.10 MB，按十进制计算，仅计 Parquet。样本刻意包含极端日，不能据此冻结正式预算。

### 回归与独立复核

- [下载合同](../../orchestrator/tests/test_limit_list_ths_contract.py)、[文件](../../orchestrator/tests/test_limit_list_ths_files.py)、[调度及日报](../../orchestrator/tests/test_limit_list_ths_sensor.py)、[历史与事件](../../orchestrator/tests/test_limit_list_ths_history.py)合计 34 项通过。连同公共下载组件、每日涨跌停名单、同花顺板块日线行情和每日审计相关回归共 252 项通过。日报测试在独立实例执行摘要任务并验证告警选择，不向外部发送消息。
- [分月文件](../../orchestrator/src/orchestrator/defs/bootstrap/limit_list_ths_history.py)与[事件登记](../../orchestrator/src/orchestrator/defs/bootstrap/limit_list_ths_history_events.py)使用合成日历和隔离事件库。覆盖预演无写入、日期缺口、首日与跨月中断、续跑不重取、缺检查只补检查、检查失败、物化错绑、版本变化、额外分区。复核时发现没有开市日的月份可能漏查额外分区，现全范围核对由前一批覆盖中间空月，不增加下载请求。该反例已先失败再通过。
- 日报换版反例按第 4 节第 8 条修正。重新汇总及单层触发的迟到刷新都已验证。日更传感器核对同日 Raw 摘要，已交付、未交接、休市和未到 19:30 时不申请下载。
- 首次将三组治理测试误放入普通 pytest，导致停牌测试支持模块未加载。按专用隔离启动器重新执行，资产治理 12 项通过。另两组仍分别在已有的 `stk_limit_history_cli.py` 直连 DuckDB 及 15 个既有资产缺增量检查登记处停止，未将整组计为通过。两项新资产均已登记。其余历史治理问题留待 M7 处理。

M9.2 期间正式湖、正式分区、物化、检查、传感器、日报和 Prod 均未修改。M9.3 开始前另行核对当时的开市日范围、资源、工作区和授权。

## 9. M9.3 历史文件执行与验收

**范围和预演。** 2026-12-13，在 `lake_console/orchestrator` 使用提交 `7d6d16b38`。正式日历经 [plan_history](../../orchestrator/src/orchestrator/defs/bootstrap/limit_list_ths_history.py) 校验，12 月 11 日开市，12、13 日休市，14 日开市。按 2023-11-01 至 2026-12-11 取 756 日，分年 43、242、243、228 日，38 个月，单月最多 23 日。首日和全范围预演均无冲突，已有文件 0 份，预计新增 1,512 份。初查目标与暂存根同设备，可用约 2.71 TB。未发现同名历史进程。正式 DG 的该作业运行、分区、资产键和检查均为 0，唯一活动作业同步市场宽度到 ClickHouse，与本次无写入交集。

**执行边界。** 计划标识为 `2000e59fab75ed16bb11f161b8f88a12dfccaa9f8d9022b985111eed37852c59`，合同摘要为 `7def35cacb16408e023c7af039f63c72fe82f871c6cf0a6fd382f0368da01f8d`。第 4 节两层目录以外仅在 `/Volumes/datasource/data_lake_staging/limit_list_ths/history-20231101-20261211/` 留存计划和逐层检查点。正式执行前核实单写者，首日写入先冻结计划。命令不设置 Dagster 实例，不执行事件、调度、正式资产检查或 Prod 操作。仅发布命令使用已有凭据。审核命令走同一日期和文件清单，关闭凭据，逐月重新读取文件。临时观测日志放本任务的 `/private/tmp` 独立目录。

```sh
env -u DAGSTER_HOME .venv/bin/python3 -I -B -m orchestrator.defs.bootstrap.limit_list_ths_history publish --end 2026-12-11 --first --apply 2000e59fab75ed16bb11f161b8f88a12dfccaa9f8d9022b985111eed37852c59
env -u DAGSTER_HOME -u TUSHARE_TOKEN -u TUSHARE_BASE_URL .venv/bin/python3 -I -B -m orchestrator.defs.bootstrap.limit_list_ths_history audit --end 2026-12-11 --first
env -u DAGSTER_HOME .venv/bin/python3 -I -B -m orchestrator.defs.bootstrap.limit_list_ths_history publish --end 2026-12-11 --all-months --apply 2000e59fab75ed16bb11f161b8f88a12dfccaa9f8d9022b985111eed37852c59
env -u DAGSTER_HOME -u TUSHARE_TOKEN -u TUSHARE_BASE_URL .venv/bin/python3 -I -B -m orchestrator.defs.bootstrap.limit_list_ths_history audit --end 2026-12-11 --all-months
```

**开销和验收。** 正常首日 5 次基础请求，剩余 755 日合计 3,775 次。按第 5 节逐类处理满页，公共组件默认同页最多 3 次重试，退避 1、2、4 秒，实际等待还取决于源响应。5 个样本会话共 12.10 秒，若同速，756 × 12.10 ÷ 5 ≈ 1,830 秒，未计文件、网络变化、重试和中断。按第 8 节估算，单轮全范围文件约 59.10 MB。首日单独核对两层 24 列、分类计数、摘要、交易日和检查点。其余月份使用同一份计划，首日已验只读，不重新取数。逐月读回两层，多日按日期、代码和类别全连接核对所有列，再单独执行全范围审计。每轮读回按 1,512 份文件计，另有首日复核、文件摘要和元数据读取，不将文件体积等同实际磁盘流量。历史命令每次使用一个配置化 DuckDB 内存连接，禁止临时落盘。按第 4、6 节取消并用相同命令续跑，先复核已完成的月份，验证通过的候选或已交付的 Raw 不重复请求。出现时间格式、精度、分页、重复、文件版本或计划冲突时停止并保留现场。

**首日通过。** 管理员批准本次首日正式采集、写入、独立读回，首日通过后按月写入其余 755 日、按检查点续跑及全范围读回。写入前复核正式 DG 无活动运行，首日日历、计划与预演一致。2023-11-01 五类依次为 37、14、9、21、5 行，5 次请求，重试 0 次。两层各 86 行，正式 Raw 11,328 字节，Silver 10,929 字节。发布含月度核对 1.913 秒，单独审核 0.009 秒，均为入口内计时。另用此前 MCP 样本独立比对两层 24 列，差异 0。首日共 22,257 字节，和隔离样本一致。若其余 755 日均为首日规模则约 16.80 MB，若按五个样本均值则约 59.02 MB。两者为场景估算，仍按月观察真实规模。

### 9.1 正式写入与独立验收结果

2026-12-13 先按首日命令实施并复核，通过后再执行全部月份。首日没有重复请求。正常退出后移除源凭据，用相同计划单独执行 `audit --all-months`。独立审核前复核提交 `7d6d16b38` 所涉榜单实现未变化。分月发布与独立验收的月份集合、开市日数和每层行数逐月一致。

| 历史范围 | 开市日 | Raw 行数 | Silver 行数 | 两层文件 |
|---|---:|---:|---:|---:|
| 2023-11 至 12 月 | 43 | 4,350 | 4,350 | 86 |
| 2024 年 | 242 | 51,302 | 51,302 | 484 |
| 2025 年 | 243 | 41,780 | 41,780 | 486 |
| 2026 年至 12 月 11 日 | 228 | 41,480 | 41,480 | 456 |
| 合计 | 756 | 138,912 | 138,912 | 1,512 |

逐日对照冻结的日历与采集日志，756 日均收到五类，逐日各类合计等于交付行数。单日最高为 2025-04-07 的 2,952 行。所有请求偏移均为 0，共 3,780 个成功页，重试 0 次。该历史范围没有触发翻页，深分页的独立证据见第 2、8 节。

| 源类别 | 每层总行数 | 单日最大行数 | 最大值日期 | 成功空榜日数 |
|---|---:|---:|---|---:|
| 涨停池 | 58,764 | 731 | 2024-10-08 | 0 |
| 连扳池 | 19,922 | 372 | 2024-10-08 | 0 |
| 冲刺涨停 | 15,003 | 1,382 | 2024-09-30 | 2 |
| 炸板池 | 22,567 | 668 | 2024-10-08 | 0 |
| 跌停池 | 22,656 | 2,902 | 2025-04-07 | 18 |

- 冲刺涨停零行日期为 2023-11-03、2024-02-05。
- 跌停池零行日期为 2023-11-07，2024-02-20、02-21、03-11、08-30、10-18、10-21、10-22，2025-05-19、11-13，2026-07-31、08-12、09-01、09-08、11-05、11-10、11-27、11-30。以上仅指源成功返回空榜，不能推出当日市场一定没有相应股票。
- 核对两层正式目录与交易日清单，均无缺失或多余文件，文件摘要与 1,512 份检查点相符，暂存区无残留候选 Parquet。Raw 共 13,571,143 字节，Silver 共 13,235,250 字节，两层合计 26,806,393 字节。体积低于第 8 节按含极端日的样本均值所作估算。后续事件预演与终验按每轮 1,512 份、约 26.81 MB 的行情文件安排，另计摘要、检查点和事件读取。
- 首日发布后继续 38 个月，按月计时合计 1,267.085 秒。连同首日 1.913 秒，共 1,268.998 秒，约 21 分 9 秒。独立全范围审核的 38 个月内计时合计 0.923 秒，不含进程启动、首次目录核对和日历校验，不代表冷缓存耗时。未将文件大小当作物理 I/O。
- 额外按股票和交易日抽查两层。2026-05-15 金富科技仅在炸板池，05-18 在涨停池、连扳池均标注“3天2板”。12-08 的 `002542.SZ`、`600735.SH` 在涨停池，`603828.SH` 在炸板池。12-11 的 `000721.SZ` 保留两榜。01-05 的 `002076.SZ` 仍未出现，与方案记载的源端缺项一致，没有用价格推断分类。
- 复跑下载合同、文件与历史测试 30 项通过。正式 DG 使用 PostgreSQL 只读事务核对，结束时本榜单作业运行、分区、资产键和检查记录仍为 0。未启动调度、重载、登记事件或改写日报，未操作 Prod。第 6 节的正式事件数量仍为计划值，M9.4 需另行批准。

## 10. M9.4 正式登记与验收

**范围与依据。** 以第 9 节冻结的计划为准，目标是为正式 DG 补齐 2023-11-01 至 2026-12-11 的同花顺涨跌停榜单历史登记。复核 [execute](../../orchestrator/src/orchestrator/defs/bootstrap/limit_list_ths_history.py)、[event_batch](../../orchestrator/src/orchestrator/defs/bootstrap/limit_list_ths_history_events.py) 和[实例选择](../../orchestrator/src/orchestrator/defs/bootstrap/ths_daily_history.py)，相关实现沿用 `7d6d16b38`。日期、列或合同变化导致计划不符即停。预检有 1,512 份正式文件，无遗漏或冲突。首日只读预演两层各 86 行，待登记 1 个分区、2 条物化和 2 条检查。初查未发现相同历史进程或活动运行，本榜单的分区、物化、检查均为 0。

**执行边界。** 在 `/Users/congming/github/goldenshare/lake_console/orchestrator` 使用本项目虚拟环境。正式实例为 `/Users/congming/.goldenshare/dagster_home`，使用本机 PostgreSQL 的 `goldenshare_dagster`。预演和终验通过只读连接读取，只有带 `--apply` 的两条命令使用正式 Dagster 实例写入。仅登记 `cn_a_limit_list_ths_trade_days` 以及 `raw_tushare_limit_list_ths`、`silver_limit_list_ths` 的物化与检查，历史结果将在 DG 中可见。只读正式湖、暂存计划和检查点，不下载、不写行情、不改 Prod、日报、作业或传感器。以下命令按授权阶段执行，全范围预演无冲突才登记首日，首日独立验证通过才分月继续。

```sh
env -u DAGSTER_HOME -u TUSHARE_TOKEN -u TUSHARE_BASE_URL .venv/bin/python3 -I -B -m orchestrator.defs.bootstrap.limit_list_ths_history plan --end 2026-12-11
env -u TUSHARE_TOKEN -u TUSHARE_BASE_URL DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -I -B -m orchestrator.defs.bootstrap.limit_list_ths_history events --end 2026-12-11 --first
env -u TUSHARE_TOKEN -u TUSHARE_BASE_URL DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -I -B -m orchestrator.defs.bootstrap.limit_list_ths_history events --end 2026-12-11 --all-months
env -u TUSHARE_TOKEN -u TUSHARE_BASE_URL DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -I -B -m orchestrator.defs.bootstrap.limit_list_ths_history events --end 2026-12-11 --first --apply 2000e59fab75ed16bb11f161b8f88a12dfccaa9f8d9022b985111eed37852c59
env -u TUSHARE_TOKEN -u TUSHARE_BASE_URL DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -I -B -m orchestrator.defs.bootstrap.limit_list_ths_history verify --end 2026-12-11 --first
env -u TUSHARE_TOKEN -u TUSHARE_BASE_URL DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -I -B -m orchestrator.defs.bootstrap.limit_list_ths_history events --end 2026-12-11 --all-months --apply 2000e59fab75ed16bb11f161b8f88a12dfccaa9f8d9022b985111eed37852c59
env -u TUSHARE_TOKEN -u TUSHARE_BASE_URL DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -I -B -m orchestrator.defs.bootstrap.limit_list_ths_history verify --end 2026-12-11 --all-months
```

**读回与成本。** 每轮按 38 个月串行核对，每月最多 23 日、46 份文件。沿用单个配置好的 DuckDB 连接，禁止溢写。按月核对文件摘要、列和类型、业务键、分类数量、两层内容及 Silver 使用的 Raw 版本，批量读取该月已有分区、物化和检查。全范围预演、登记、终验各覆盖 1,512 份文件，按第 9 节文件大小合计 3 × 26,806,393 = 80,419,179 字节。首日预演、首日登记、首日独立验收、分月登记前复核各另计 2 份文件，共 4 × 22,257 = 89,028 字节。这是按文件大小折算的覆盖量，不能作为物理磁盘读量。另计日历、目录、检查点、摘要核对及事件查询。中断后按同一计划续跑，完整重走分月入口每次另计一轮和一次首日复核，单月复核只读该月的两层文件及首日。

**验收条件。** 先运行隔离历史测试，覆盖中断续跑、失败检查、跨版本绑定和多余分区。正式执行前确认没有并发写入。按月仅补缺项，先分区、再物化、再检查，每步读回。分区越界、版本冲突、检查失败、重复或错绑即停，保留已登记事实。按原计划复核后可继续未完成项，不删改事件。最终用独立只读命令核实每月均无待补项、两层各 138,912 行，并以 PostgreSQL 只读查询交叉核对分区数、物化数、检查成功数及其对应日期、资产和物化 ID。

**执行前核验。** 2026-12-13 复跑 `tests/test_limit_list_ths_history.py`，9 项通过。隔离实例模拟只写完物化便中断，恢复时只补检查，再执行没有待补项。测试还核对了每日审计对正确绑定及 Silver 引用旧 Raw 的不同判断。编排项目 Ruff 致命错误检查、两个历史模块及相关测试的默认检查通过。正式库以只读事务复查 2023-11-01，分区数 0，尚无物化和检查记录。以上覆盖隔离测试与首日预演，当时全范围预演和正式登记尚待授权。

### 10.1 正式执行结果

2026-12-13，管理员批准全范围预演、首日登记和首日验收通过后的分月登记、复核续跑及独立终验。按提交 `5585d6e83` 所列命令和原交易日清单执行。复跑历史、传感器和每日审计相关隔离测试共 13 项通过，包含前述 9 项。正式登记前仅有市场宽度同步任务排队，核对其作业范围只写市场宽度资产，未发现本榜单的并发写入。

| 阶段 | 覆盖交易日 | 每层行数 | 分区 | 物化 | 检查 | 入口内计时 |
|---|---:|---:|---:|---:|---:|---:|
| 全范围预演待补 | 756 | 138,912 | 756 | 1,512 | 1,512 | 1.637 秒 |
| 首日实际新增 | 1 | 86 | 1 | 2 | 2 | 0.192 秒 |
| 首日只读验收待补 | 1 | 86 | 0 | 0 | 0 | 0.040 秒 |
| 分月登记实际新增 | 756 | 138,912 | 755 | 1,510 | 1,510 | 57.679 秒 |
| 全范围只读终验待补 | 756 | 138,912 | 0 | 0 | 0 | 3.401 秒 |

分月登记复核了首日，没有再次写入首日事件。全范围各轮计时取 38 个月输出之和，不含进程启动、日历和目录预检，也不含分月登记前单独复核首日的耗时。各轮逐月对照冻结的日期和层，核对新增清单与第 9 节分年行数。全程未中断，未执行续跑。

- 首日独立检查及 PostgreSQL 只读核对均通过。2023-11-01 的 Raw、Silver 物化记录 ID 分别为 `8697086`、`8697087`，对应检查均成功且指向上述记录。全范围登记后复查，首日 ID 未变。
- 另起只读进程按月复核全部 1,512 份文件、检查点与正式事件，38 个月均无待补项。正式数据库独立核对得到 756 个不同分区，Raw 和 Silver 各有 756 个不同交易日、756 条不同物化和 756 条检查。按目标物化 ID 关联，逐项核对资产、交易日、检查名称与成功状态，两层各 756 条匹配，错绑和未匹配均为 0。
- Dagster 提示分区检查的 `AssetCheckSpec.partitions_def` 仍处于预览阶段。本次现有版本已完成实际登记和读回，后续升级时需复核绑定。该榜单日更作业运行数仍为 0。未回源、改写行情、回填日报、操作 Prod、重载或启用传感器。
- 只读检查正式上交所交易日历，12 月 11 日开市，12、13 日休市，14、15 日开市。代码中 `FIRST_DAY` 仍为空，分区和日更传感器默认关闭。M9.5 交接后才可验收 19:30 后的自动采集和次日审计，历史事件验收未覆盖这两项。

## 11. M9.5 日更交接

### 11.1 实施前审计

2026-12-13，复用第 10 节终验与正式库计数，分区末日为 12 月 11 日，756 个分区、1,512 条物化、1,512 条检查。只查正式上交所日历 12 月 11 至 15 日，开市日为 11、14、15 日。11 日两层文件在位，14、15 日尚无文件和分区。Raw、Silver、暂存目录在同一设备，本机进程有写权限。无需重读全部历史。

- CodeGraph 的 explore、callers、callees 和 impact 定位两个传感器和测试。沿当前代码核对[交易日选择](../../orchestrator/src/orchestrator/defs/sensors/limit_list_ths_sensor.py)、[历史日期限制](../../orchestrator/src/orchestrator/defs/bootstrap/limit_list_ths_history.py)、[每日审计登记](../../orchestrator/src/orchestrator/defs/daily_data_audit/registry.py)和[零点汇总](../../orchestrator/src/orchestrator/defs/daily_data_audit/jobs.py)。唯一正式配置变化是[运行合同](../../orchestrator/src/orchestrator/defs/run_contracts/limit_list_ths.py)的 `FIRST_DAY` 设为 `date(2026, 12, 14)`。历史入口只允许在该日前结束，两项传感器仍默认停止。共用此日期的两层日报从 14 日起按当日精确分区检查，15 日零点汇总 14 日，保留原有迟到刷新。没有新增接口、前端参数或列变化。
- 本机 Web、守护进程及代码服务使用同一正式实例，虚拟环境为 Dagster 1.13.26。检查时 `orchestrator` 显示上海时间 00:27:48 更新，尚未加载本榜单资产、作业及两个传感器。既有同花顺六项传感器、每日审计计划及刷新传感器均在运行。重载会读取整个代码位置，包括股票日线下游、分钟缓存、股票复权因子复查作业等改动。复查计划仅有构造函数，未调用。操作前复核变更和运行情况，不启用其他调度。
- [隔离测试](../../orchestrator/tests/test_limit_list_ths_sensor.py)沿用 12 月 11 日的源样本，明确替换交易日和四个时刻的日期以模拟 14、15 日。通过临时湖和临时实例，验证首日前跳过、19:30 前不采集、登记后两日分别只取当天五类、检查和日报通过、重复评估不重取。未交接用例显式模拟空首日。回归历史入口、下载合同和文件测试，隔离加载完整定义。模拟数据不证明未来源响应或交付时间。
- 沿用第 4、5 节成本和恢复方式。首日前两项评估在读日历前跳过。交接后每轮最多查 10 个开市日，登记最多 2 个分区，日更最多申请 1 日。每个交易日按五类各一页、无重试为 5 次基础请求，首两日合计 10 次，翻页和重试另计。每天 Raw、Silver 各一份，12 月 11 日隔离实测两层合计 14,378 + 13,959 = 28,337 字节，仅作参照。完整 Raw 已发布后补 Silver 不回源，无完整 Raw 候选则从五类重新采集。首两日验收各查本日运行、两层文件版本与两条绑定检查，另查首日日报两项，不扫历史、不重复下载。

### 11.2 正式操作与验收

管理员已批准首日配置及隔离回归通过、无运行冲突后的单次重载和两项传感器启用。在 `/Users/congming/github/goldenshare/lake_console/orchestrator` 对本机 Web 执行下列命令。服务使用 `DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`。先确认无排队、启动中、运行中或取消中的冲突作业，检查代码位置及守护进程。沿用[板块日线交接方式](dagster-ths-daily-onboarding-low-level-design-v1.md)及本机 GraphQL 定义，依次操作，每次单独读回。

```sh
curl -fsS -H 'Content-Type: application/json' --data-binary '{"query":"mutation { reloadRepositoryLocation(repositoryLocationName:\"orchestrator\") { __typename ... on WorkspaceLocationEntry { name loadStatus updatedTimestamp locationOrLoadError { __typename } } } }"}' http://127.0.0.1:3000/graphql
curl -fsS -H 'Content-Type: application/json' --data-binary '{"query":"mutation { startSensor(sensorSelector:{repositoryLocationName:\"orchestrator\",repositoryName:\"__repository__\",sensorName:\"limit_list_ths_trade_day_partition_sensor\"}) { __typename ... on Sensor { name sensorState { status } } } }"}' http://127.0.0.1:3000/graphql
curl -fsS -H 'Content-Type: application/json' --data-binary '{"query":"mutation { startSensor(sensorSelector:{repositoryLocationName:\"orchestrator\",repositoryName:\"__repository__\",sensorName:\"raw_limit_list_ths_update_job_sensor\"}) { __typename ... on Sensor { name sensorState { status } } } }"}' http://127.0.0.1:3000/graphql
```

重载一次并确认 `LOADED`、单日作业、两层资产和两项阻断检查可见。先启用分区登记，确认 `RUNNING` 后再启用日更。若结果不明确，先读回现状。失败则停止后续动作，保留文件、分区和事件，只继续仍获准且未完成的步骤。需要暂停时先停新申请。重载及启用不手工建分区、触发作业、回源、写湖、重算日报或写 Prod。启用后允许调度按第 4 节经公共下载组件正常采集、写湖和检查。

周末验收两项状态、最新自动评估的跳过原因、无新分区和无作业申请，复核既有同花顺传感器及每日审计状态。真实交付另验 12 月 14 日和 15 日 19:30 后的五类请求、分页与重试、用时、版本和检查绑定，15 日零点后核对 14 日的日报结果。

### 11.3 2026-12-13 交接结果

1. **隔离回归。** 新增首两个开市日测试先在原配置下失败，原因为首日为空。按获批日期切换后通过。12 月 11 至 13 日不登记、不申请，14 和 15 日各登记当天分区，19:29:59 不申请，19:30 已登记时只申请当天。模拟传输共收到 2 × 5 = 10 次请求，日期、类别、页长 4,000 和起始偏移 0 均与预期相符。两日重复评估均已交付，两层日报均更新且完整。
2. **静态及集成检查。** 同花顺涨跌停榜单、板块列表、板块成分、板块日线、每日审计证据和告警相关测试合计 173 项通过。编排项目 Ruff 致命错误检查和两个改动文件的默认检查通过。隔离进程加载完整定义，确认单日作业只选中榜单两层资产及对应检查，两个传感器默认停止，零点审计计划保留。
3. **正式启用。** 重载前无排队、启动中、运行中或取消中的作业。上海时间 02:08:00 重载一次，位置返回 `LOADED`。读回两层资产、两项阻断检查、日更作业和两个停止的传感器。按顺序启用分区和日更并分别读回 `RUNNING`。股票复权因子复查作业可见，未加载其定时计划。未变更其他调度。
4. **独立读回。** 日更传感器在 02:08:16 和 02:08:50、分区传感器在 02:08:17 和 02:08:53 自动评估，均显示“2026-12-13 同花顺涨跌停榜单尚未交接日更”，运行 ID 列表为空。正式库只读核对两项运行中，本榜单作业运行数为 0，分区仍为 756 个，物化和检查仍各 1,512 条，12 月 11 日以后无分区或事件。14、15 日两层目录均未创建。其他三项同花顺数据集的六个传感器、零点每日审计计划和刷新传感器仍在运行，所需守护进程健康。

以上验收覆盖配置生效、正常跳过和隔离模拟。首两个开市日的真实运行和首日日报仍按第 11.2 节另验，不将周末跳过计作首日交付。


## 2026-12-25 数据盘重挂载后的版本核验

同花顺涨跌停榜单两层分别核对文件，Silver 仍须对应本次 Raw 摘要，传感器与日报使用同一证据。适用[统一方案](dagster-lake-file-version-plan-v1.md)和[文件版本 LLD](dagster-lake-file-version-low-level-design-v1.md)，仅覆盖本处跨运行的设备号判定。历史执行结果不变。
