# DG 每日涨跌停名单低层设计 v1

2026-12-05，口径已确认，待开发。原方案提交为 `499d3e852`，本 LLD 与当前接入方案同步。下列名单专用定义和模块为拟建位置。

[每日涨跌停名单接入方案](dagster-limit-list-d-onboarding-plan-v1.md) · [每日涨跌停价格低层设计](dagster-stk-limit-onboarding-low-level-design-v1.md) · [DG 接入模板 §7A](../templates/dagster-dataset-onboarding-template.html#source-contract-budget)

## 1. 资产与代码位置

| 位置 | 职责 |
|---|---|
| `tushare_download/contracts/limit_list_d.py`、现有 `contracts/__init__.py` 和 `dataset_transport_mapping.py` | 注册单交易日、全类别、显式 19 列、2,500 条一页的 HTTP 下载合同。 |
| `defs/assets/limit_list_d.py`、`defs/io/limit_list_d.py` | Raw 采集和保存三类源事件，Silver 按同交易日读取 Raw、标准化日期和数值类型。空结果语义在数据集内判断。 |
| `defs/paths.py`、`defs/catalog/lake_assets.py`、`defs/catalog/name_mapping.py`、`defs/run_contracts/asset_column_schemas.py` | 登记来源、稳定路径、资产血缘、中文名称和 19 列 schema。definition 声明字段合同，物化 metadata 记录实际结果。 |
| `defs/checks/limit_list_d_checks.py`、`defs/jobs/limit_list_d.py`、`defs/sensors/limit_list_d_sensor.py` | 定义实际检查、只做 selection 的日更 job 及独立 sensor。 |
| `defs/prod_db/limit_list_d.py`、`defs/bootstrap/limit_list_d_history.py`、`defs/bootstrap/limit_list_d_history_cli.py`、`defs/bootstrap/limit_list_d_history_events.py` | 冻结历史范围、按月只读封存 Prod、按日取得完整 Tushare 数据及对账和交付，单独补录历史事件。 |

资产为 `raw_tushare_limit_list_d`、`silver_limit_list_d`，使用 `cn_a_stock_trade_days` 的 `YYYY-MM-DD` 分区。Raw 路径为 `raw/tushare/limit_list_d/trade_date=YYYY-MM-DD/part-000.parquet`，Silver 路径为 `silver/stock/limit_list_d/trade_date=YYYY-MM-DD/part-000.parquet`。正式根为 `/Volumes/datasource/data_lake`。日更 job `raw_limit_list_d_update_job` 选择 Raw、同日 Silver 和两层检查，Silver 只读同日 Raw。历史文件入口和日更 job 各按批准的日期范围写两层。每日涨跌停价格资产可独立对账，两套任务各自更新。

两层 blocking check 为 `raw_tushare_limit_list_d_partition_contract_check`、`silver_limit_list_d_partition_contract_check`。候选、日常检查和历史事件统一验收 19 列及类型、分区日期、事件键唯一、事件类别、非零行和类别计数。Silver 对同日 Raw 核对全部业务值，按约定标准化交易日。物理 schema 校验关闭路径分区列推断。历史另查 Tushare 源记录和 Prod 差异记录。交易日历由既有链路维护，日历未就绪时显示阻塞原因。下游可用要求同日文件和其物化对应的检查通过。

[公共下载器入口](../../orchestrator/src/orchestrator/tushare_download/download_api.py) · [Definitions 自动加载入口](../../orchestrator/src/orchestrator/definitions.py) · [Dagster 交易日分区定义](../../orchestrator/src/orchestrator/defs/partitions.py) · [资产字段合同](dagster-asset-schema-contract-design.md)

## 2. 请求、分页及结果判定

1. 唯一业务参数是目标交易日 `D`。日更由显式 `partition_key` 提供，补录由冻结的开市日集合提供。通过公共 `TushareDownloader` 提交 `DownloadTask(contract_name="limit_list_d", mode=BY_POINT, points=(D,))`，由现有请求 builder 把 `YYYY-MM-DD` 转为 `trade_date=YYYYMMDD`。日更与历史均每个 unit 一个交易日，请求全部事件类别，省略 `limit_type`、`exchange`、证券和起止区间过滤条件。
2. 事件归属以响应的完整 `ts_code` 和 `limit` 为准。2026-12-01（65 涨停、16 跌停、38 炸板）、2026-12-02（85、0、29）和 2025-04-07（24、2,804、8）的全类别结果，与逐类 `U/D/Z` 并集的事件键、各类计数和字段值一致。2026-12-02 的 `920092.BJ`、`920564.BJ` 在全名单和 `exchange=SZ` 的结果中出现，`exchange=BJ` 返回零条。逐类与交易所查询仅保留为源合同的有界核验样本。
3. 使用策略 2，`offset=0` 起，`limit=2500`，`offset_step=2500`。满页必续取，短页或结构完整的空末页结束。2025-04-07 的 `offset=0/2500/5000` 分别为 2,500／336／0 条，前两页无重叠，与用 6,000 条页长取得的同日结果及逐类并集一致。正常运行第二页已结束，第三个偏移量只用于验证。2,500 是经实测采用的页长。测试另覆盖结果恰好满页后空末页。
4. 使用 `UnitResult.observed_field_sets` 核对每页实际字段集合，按字段名重排为 §3 顺序，始终显式请求 19 列。重复页、任何页缺列、日期不符或事件键重复均使当日无法交付。下载必须正常结束且 `UnitResult.termination.all_scopes_complete` 成立。空末页也须带齐源字段。

### 开市日零行和源端未发布

| 情形 | 处理和证据 |
|---|---|
| 同日有记录，一类为空 | 全类别分页完成且数据合同检查通过时，允许单类计数为零，例如 2026-12-02 的 `D=0`。 |
| 开市日三个类别合计零行，响应结构完整 | 首版一律记为待发布。日更在生成 Raw 候选前终止本次运行，报告日期和待发布原因。历史回执记该日待发布，不进入文件验收和发布。不产出两层零行文件、物化或通过的检查，保留该日缺口。 |
| 休市日 | 根据交易日历跳过，不发源请求。 |
| 权限、限流重试耗尽、错页、错日或缺列 | 保持明确的请求或合同错误。响应字段清单为空属于结构错误。 |

公共 downloader 已能解析字段齐全的零行响应。`ModeRule.allow_empty_points` 控制输入日期集合是否允许为空，名单继续要求目标日。提前查询未来开市日 2026-12-07，与直接查询休市日 2026-11-29，源端都曾成功返回相同的 19 列和零行。HTTP 成功、当前时点、Prod 零行或其他行情已更新均无法区分当日名单状态。恢复待发布日时重新下载该日，后续按非零的完整源结果验收。

[本地 Tushare 名单文档](../../../docs/sources/tushare/股票数据/打板专题数据/0298_涨跌停列表（新）.md) · [分页结束判定](../../orchestrator/src/orchestrator/tushare_download/page_download.py) · [HTTP 响应解析](../../orchestrator/src/orchestrator/tushare_download/source_response.py)

## 3. 字段和单位

业务键为 `(trade_date, ts_code, limit)`，同日同证券不同类别可以同时存在。日更与历史直写使用同一字段合同。必填只有日期、证券代码与事件类型，其他字段保留 Tushare 返回的真实空值。Raw 保留源单位和文本表示，Silver 只执行下表的类型规范化。采用下列物理类型，2024-01-02、2024-10-08、2025-04-07 的有界本地样本已完成双层无损读回。任何格式、精度或宽度越界先定位并停止该日，不静默舍入或填充值。

| 字段 | 源类型 | Raw → Silver 物理类型 | 含义与落盘规则 |
|---|---|---|---|
| `trade_date` | string | `VARCHAR → DATE` | 开市日期，必填。Raw 值为 `YYYYMMDD`，与分区日对应。 |
| `ts_code` | string | `VARCHAR → VARCHAR` | 完整证券代码，必填。 |
| `industry` | string | `VARCHAR → VARCHAR` | 源所属行业。 |
| `name` | string | `VARCHAR → VARCHAR` | 源证券名称。 |
| `close` | number | `DECIMAL(18,4) → DECIMAL(18,4)` | 收盘价。 |
| `pct_chg` | number | `DECIMAL(10,4) → DECIMAL(10,4)` | 源涨跌幅数值。 |
| `amount` | number | `DECIMAL(20,4) → DECIMAL(20,4)` | 成交额，保持源口径。 |
| `limit_amount` | number | `DECIMAL(20,4) → DECIMAL(20,4)` | 板上成交金额，保留类型相关的空值。 |
| `float_mv` | number | `DECIMAL(20,4) → DECIMAL(20,4)` | 流通市值，保持源口径。 |
| `total_mv` | number | `DECIMAL(20,4) → DECIMAL(20,4)` | 总市值，保持源口径。 |
| `turnover_ratio` | number | `DECIMAL(12,4) → DECIMAL(12,4)` | 源换手率数值。 |
| `fd_amount` | number | `DECIMAL(20,4) → DECIMAL(20,4)` | 封单金额，保持源口径。 |
| `first_time` | string | `VARCHAR → VARCHAR` | 首次封板时间，保留源表示。 |
| `last_time` | string | `VARCHAR → VARCHAR` | 最后封板时间，保留源表示。 |
| `open_times` | integer | `INTEGER → INTEGER` | 开板次数，按事件类型解释。 |
| `up_stat` | string | `VARCHAR → VARCHAR` | 涨停统计，保留 `N/T` 表示。 |
| `limit_times` | integer | `INTEGER → INTEGER` | 连续封板次数。 |
| `limit` | string | `VARCHAR → VARCHAR` | 必填，原始输出 `U`、`D` 或 `Z`。 |
| `swing` | number | `DECIMAL(12,4) → DECIMAL(12,4)` | 源振幅数值。以同接口比例列作初始容量依据，保留源值和真实空值。 |

保留三类各自有值和为空的字段。2026-12-01 的 38 条炸板和 2026-12-02 的 29 条炸板有 `swing` 实值，这两天的涨跌停记录对应字段为空。按样本验收空值和实值，字段合同不按事件类型改写其值。金额、市值与比例保留源单位。

[Prod 名单字段类型](../../../src/foundation/models/raw/raw_limit_list.py)

## 4. 补录、恢复与切换

1. **冻结日期。** 从 **2024-01-02** 起生成开市日集合，正式补录前冻结最后历史交易日 `H`、Prod 月查询边界、目标基线和审批范围。截至审计，2024-01-02 至 2026-12-04 的候选范围对上 708 个开市日，Prod 聚合为 82,890 行。该范围用于本次设计测量，`H` 在正式接续前重新核对。首个正式样本日为 2024-01-02。日更从最终 `H` 之后的首个开市日接手。
2. **Prod 按月只读封存。** 一个读取批次为一个自然月与冻结范围的交集，`trade_date >= start AND trade_date < end` 两端使用绑定参数。固定投影 `raw_tushare.limit_list` 的 18 个共有业务列，SQL 引用事件类型列时写作 `"limit"`。每月一条明细查询，同一连接中的只读 `REPEATABLE READ` 事务先取逐日与逐类别计数，再用服务端游标有限 `fetchmany`，按 `(trade_date, ts_code, limit)` 稳定排序并流式写入月度 staging 捕获。逐日汇总回执、行数、列合同、业务键、范围和捕获指纹核对通过后才封存。封存文件及回执作为同一批次的续跑依据，未封存的部分不进入按日发布。Prod 的证券优先主键不能以交易日作索引前缀，2024 年 2 月样本执行计划为并行顺序扫描。按月读取为避免逐日重复扫描，Prod 表和索引保持现状。
3. **以 Tushare 按日对账。** 从封存捕获取该日 Prod 记录，用同日完整分页的 Tushare 19 列作 Raw、Silver 的唯一输入。先比较 `(trade_date, ts_code, limit)` 两侧键集合，再逐字段比较共有的 18 列。对账记录独立于业务 Parquet，包含目标日期、事件键、差异类别、字段名、Tushare 值、Prod 值及处置状态，并关联当日源和月度捕获指纹。实测 2024-01-02 `688525.SH / D` 的 Tushare 板上成交金额为空、Prod 为 `3383224881`。2024-01-02 和 2025-04-07 分别有 1 条和 317 条同类差异。共有值其余一致时，该已核实情形可验收，两层仍保存源空值。其他源空值也按原值保留，差异照实登记。未解释的单边键、两边非空仍异值等中止该日发布。Prod 缺振幅列是已知结构差异，单列说明，逐值拿 Tushare 和两层读回结果核对。开市日整日零行按 §2 记待发布。
4. **验收和发布按日，恢复按文件。** 捕获、每日源结果、差异记录、候选和回执位于 `/Volumes/datasource/data_lake_staging/limit_list_d/<operation_id>/`。按日期顺序检查日候选，未通过的日期停下处理，之前已验收的文件保留。月捕获未封存时重读当月，已封存且指纹仍匹配时从该批次续跑。历史入口与日更沿用同一日期写入保护。用统一 DuckDB 连接生成并校验完整候选，记录原目标与候选指纹，同文件系统分别 `os.replace()`，每层读回后记 checkpoint。目标等于候选时只补回执，等于基线时续推，其他变化暂停对账。Raw 已发布而 Silver 未发布时只补 Silver，已通过的日期不重下载、不重写。月度源抓取前后、每次 fetch、Tushare 每页和各次提升前后检查取消。
5. **事件单独登记。** 先对文件及差异记录做最终集合审计，再另行审批并冻结事件清单。dry-run 按资产批量核对注册日期、文件指纹、已有物化和对应检查，列出待补数量。使用现行 runless event 入口，只补已验收文件缺失的物化和检查，检查绑定对应物化。事件中断只续缺失部分。误登记按现行治理追加更正事实。待发布日期从事件清单排除。

[Prod 只读导出规范](dagster-data-pipeline-performance-governance.md#prod-readonly-export) · [现有价格历史的只读游标](../../orchestrator/src/orchestrator/defs/prod_db/stk_limit.py) · [历史事件目标绑定参考](../../orchestrator/src/orchestrator/defs/bootstrap/major_news_history_events.py)

## 5. Sensor 和可观测性

`raw_limit_list_d_update_job_sensor` 默认 `STOPPED`。候选时点为开市日北京时间 **19:30**，依据 MCP 标注的 18:30–19:30 更新窗口。现行交易日注册器从 17:00 开始注册当天，分区先注册，名单 job 再验证真实源结果。启用前用真实交易日观察何时能取到完整名单及是否补发，据此确认时间。

每 tick 先检查 Lake 挂载、时间窗口、最近 10 个预期交易日和注册集合，再批量核对两层资产物化及关联的两项 blocking check。一次最多提交最早可行动日期的一个 run。以 `build_asset_update_run_key(subject="raw_limit_list_d", unit_id=D)` 生成常规更新身份，传显式日期分区键。cursor 保存目标日、提交和阻塞摘要。源 API 请求、重试、待发布判定及事件键校验都在 job 内。已提交但待发布或失败时，显示原因，由既有重执行或获准的有界修复处理该日。保持原常规 run key，不在后续 tick 反复提交，也不越过待发布日。长停机缺口进入有界恢复。

用 `build_sensor_tags` 设置 `goldenshare/sensor_domain=quote_data`、`goldenshare/sensor_target_layer=raw_silver`、`goldenshare/sensor_role=asset_update`。分区仍由现有注册器维护。启用前对账历史至 `H` 的物理文件、检查和事件，确认没有待发布缺口。若 `H` 和日常窗口之间仍有缺口，先走有界恢复。

运行显示目标日、下载模式、请求与重试数、三类源计数、字段或页错误、待发布原因及两层交付状态。历史回执再记录月度查询行数、游标取数次数、封存指纹、逐日差异计数与发布耗时。物化 metadata 记录来源、文件指纹和实际字段，业务列保持 §3 的定义。

[股票交易日注册器](../../orchestrator/src/orchestrator/defs/sensors/stock_trade_day_sensor.py) · [DG 日常连续性规则](dagster-data-pipeline-performance-governance.md#81-日常-sensor-只推进最早可行动日期)

## 6. 性能和验收

| 项目 | 计算与边界 |
|---|---|
| Tushare 请求与缓冲 | 串行下载，每个 unit 只保留一个交易日。无可靠总数时，`R` 行用 `floor(R/2500)+1` 次请求，含整除时的空末页，重试另计。2025-04-07 的正常两页响应共 463,201 字节。沿用公共 downloader 的每页最多 3 次重试、单次请求 45 秒、原始响应 64 MiB 和单 unit 2 GiB 下载器计量上限。配额超限走现有错误及退避机制，实际账号限额与可用余量在正式运行前确认。 |
| Prod SQL 与缓冲 | 每月一个只读连接和事务，一次计数查询和一次游标明细查询。每次最多取 `min(当月计数, 10,000)` 行，10,000 采用现有公告 Prod 流式读取的缓冲上限。月度明细行数以同一只读事务中的计数为核对边界，空月不打开明细游标。2024 年 2 月样本实际 4,161 行，数据库端执行 18.607 毫秒，读取 4,184 个 8 KiB 共享缓冲块，不含网络与本地封存。隔离月度试跑记录实际 fetch 次数、捕获字节、耗时和峰值内存。正式批次使用执行计划确认的 SQL 超时与行数预算。 |
| Sensor 热路径 | 日常窗口至多 10 个预期交易日、2 个资产、2 个检查，结果分别至多 20 个当前物化和 20 个对应检查。按资产、检查和窗口过滤并批量读取，取证不足时该日保持阻塞。每 tick 源请求为 0，run 请求至多 1。隔离回归记录实际 Dagster 查询次数、返回记录数及耗时，验证没有逐日深扫。 |
| 写出与磁盘 | DuckDB 按月保存 Prod 捕获，正式候选按日分别生成和验收。2025-04-07 的 2,836 行本地样本，Raw 与 Silver 合计 394,546 字节，双层写出及读回约 0.634 秒。这是单日隔离样本。正式批次开始前用代表性月份实测捕获、候选、差异回执和读回所需空间、内存及 spill，在执行计划中记录上限与可用空间，超出确认上限即停并保留回执。 |
| 文件与事件 | `N` 为通过文件验收的交易日数，两层各 `N` 个文件，每层每日期一条物化和一条合同检查，待补事件合计至多 `4N`。实际待补数用集合差异推导，排除待发布日期。超过 100 个分区或分区数乘阻塞检查数超过 1,000 时，遵循 DG 治理，不逐分区深扫。 |
| 中断与最终验收 | 量测封存前最多重读一个月、封存后最多重做一个未完成日期或其未完成层的成本。最终以批量日期、行数与回执集合核对两层文件，再独立核对已登记事件和代表日期的检查绑定。正式补录预算计入这些步骤。超过确认上限时暂停对应批次，保留原文件、已验收结果和回执。 |

| 口径 | 正反例与验收证据 |
|---|---|
| 日期和类别 | 2024-01-02 核对起始日及 75 个实际事件。2026-12-01 验证三类及炸板振幅，2026-12-02 验证零跌停和北交所两条记录。休市日不请求，错日和超范围日期不交付。 |
| 请求与事件键 | 2025-04-07 验证 2,500＋336 条的续页，另用隔离夹具验证满页后的空末页。测试意外携带交易所或事件过滤、重复页和重复事件键，并验证同证券不同类别可分别落盘。 |
| 全字段、空值和差异 | 双层读回显式 19 列、列顺序、振幅实值和源空值。用已核样本验证板上成交金额空值留存且差异独立记账，另测单边事件键、未知值差异和缺列能阻止该日发布。 |
| 待发布与调度 | 验证整日零行只有待发布回执，结构错误明确失败，两种情形均无候选和通过事件。覆盖窗口前、已到但未注册、首个待发布日阻塞、已提交身份以及后续同日有完整结果时的恢复。 |
| 封存、发布和恢复 | 月封存前中断只重读该月，封存后恢复复用捕获。跨月裁剪、取消、Raw 已发布只补 Silver、目标外部变化和事件补登记续跑均有正反例。最终对照源键、差异记录、两层文件指纹及同一物化的检查。 |

**开发准入。** 公共 downloader 的分页和零行解析、现行交易日分区、Prod 模型及历史事件绑定已有代码依据。真实分页、共同字段差异和物理类型有样本。允许据此开发下载合同、资产、检查、日更和历史工具及隔离测试。代码落地后，隔离试跑须记录每月 SQL 和读回、日候选、续跑及最终对账的成本，测试结果须覆盖上表。

**正式执行准入。** 正式历史补录前，另行确认 `H`、账号可用配额和月度执行预算，先 dry-run，再按批准范围做正式首日。其余批次在首日验收后执行。事件登记在文件验收后单独 dry-run 和批准。启用 sensor 前另验历史接续和真实交易日晚间发布时点，确认待发布缺口处理路径。

进入代码实施时，隔离测试需覆盖 Definitions 加载、目录、路径和两层 schema，核对 sensor 标签、选日及每 tick 请求上限。代码登记后同步 [运行合同治理](dagster-run-contract-governance.html) 与 [资产和任务拓扑](../architecture/dagster-asset-job-topology.html)。

## 7. 隔离试跑与独立审计

2026-12-05 使用提交 `b51c4e6bb` 的源码。仅在本机临时目录封存 Prod 参照、生成候选和发布文件。股票交易日历只读投影三个查询窗口的 SSE 日期、交易所和开市标志。Prod 使用 `ProdPostgresResource.connect_readonly_transaction()`，预检确认事务只读，实际封存同一事务内先取日期和类别计数，再用服务端游标只读取得 `raw_tushare.limit_list` 的 18 个共有字段。每月以预检计数限制明细行数，单次 fetch 至多 10,000 行，SQL 超时沿用同类试跑的 15 秒。生产历史截止日仍待单独冻结。

| Prod 封存区间，结束日不含 | 交易日 | 行数 | 封存文件 | 只读事务耗时 | 含读回复核的封存耗时 |
|---|---:|---:|---:|---:|---:|
| 2024-01-02 至 2024-02-01 | 22 | 1,757 | 119,447 字节 | 0.485 秒 | 0.491 秒 |
| 2025-04-01 至 2025-05-01 | 21 | 5,219 | 350,818 字节 | 0.626 秒 | 0.636 秒 |
| 2026-12-01 至 2026-12-03 | 2 | 233 | 21,317 字节 | 0.514 秒 | 0.521 秒 |

三个窗口均为一次明细 fetch 加一次空 fetch。独立读回核对了交易日范围、日期与类别计数、事件键唯一性、18 列类型和封存指纹。2024 年 1 月在候选写好、封存前注入中断，耗时 0.688 秒。续跑重新读取该月并封存。每月再次尝试捕获均直接复用，未新建 Prod 连接，单次用时不到 0.001 秒，文件指纹、修改时间和文件编号一致。

| 样本日 | 涨停／跌停／炸板 | Tushare 各页行数 | 板上成交金额源空值／其中 Prod 有值 | Tushare 下载 | 日交付 | 独立逐日审计 |
|---|---|---|---|---:|---:|---:|
| 2024-01-02 | 52／2／21 | 75 | 74／1 | 0.124 秒 | 0.210 秒 | 0.240 秒 |
| 2025-04-07 | 24／2,804／8 | 2,500＋336 | 349／317 | 0.570 秒 | 0.802 秒 | 0.380 秒 |
| 2026-12-02 | 85／0／29 | 114 | 114／0 | 0.201 秒 | 0.285 秒 | 0.021 秒 |

2025-04-07 的日交付为中断前 0.718 秒与恢复 0.084 秒之和。在 Raw 原子替换后、完成回执落盘前中断，随后补齐 Raw 回执并发布 Silver。恢复未发 Tushare 请求，也未重写 Raw，Raw 的指纹、修改时间和文件编号一致。三个已交付日期再次执行均复用现有文件，未访问 Tushare，逐日复核耗时分别为 0.028、0.041、0.031 秒。

独立审计直接使用下载器收到的源响应、封存 Parquet 和交付文件逐值比较。共四次 Tushare 分页请求，零重试。2025-04-07 的偏移量为 0 和 2,500，第二页短页正常结束。两层各 3,025 条记录，三天共六个文件、439,750 字节。Raw 的日期为原字符串，Silver 为 `DATE`，其余 18 列的值与源一致。三天炸板振幅非空数分别为 21、8、29。2026-12-02 跌停零条且保留 `920092.BJ` 和 `920564.BJ` 两条北交所证券记录。Prod 和 Tushare 的事件键集合逐日一致。318 条共同字段差异均为板上成交金额在 Tushare 为空、Prod 有值，差异单独记录，双层保留源空值。以单证券 Tushare MCP 请求另核实了 2024-01-02 的 `688525.SH`、2025-04-07 的 `000016.SZ` 和 2026-12-02 的 `920092.BJ`。

Prod 预检三次只读事务累计 0.882 秒。试跑主流程 3.824 秒，包含月封存、两次模拟中断及续跑、重放和 0.078 秒的程序内集合审计。另起进程的独立审计耗时 0.661 秒。试跑主进程峰值约 414 MiB，DuckDB 未发生磁盘 spill。以上为三个样本的实测。正式历史补录、Dagster 事件登记和 sensor 启用均未执行。正式批次预算、账号可用配额和晚间实际发布时点仍待对应阶段确认。
