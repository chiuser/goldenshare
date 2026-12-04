# DG 每日涨跌停名单低层设计 v1

2026-12-04，待评审。依据方案提交 `499d3e852`。文中的定义和模块为拟建位置。历史范围及省略 `exchange` 已确认，正式分页、空日发布证据及 sensor 时点待验收。

[每日涨跌停名单接入方案](dagster-limit-list-d-onboarding-plan-v1.md) · [每日涨跌停价格低层设计](dagster-stk-limit-onboarding-low-level-design-v1.md) · [DG 接入模板 §7A](../templates/dagster-dataset-onboarding-template.html#source-contract-budget)

## 1. 资产与代码位置

| 位置 | 职责 |
|---|---|
| `tushare_download/contracts/limit_list_d.py`、现有 `contracts/__init__.py` 和 `dataset_transport_mapping.py` | 注册交易日请求、19 列、分页和 HTTP transport。是否按事件类型请求由开工前源验证确定为正式合同。 |
| `defs/assets/limit_list_d.py`、`defs/io/limit_list_d.py` | Raw 采集和保存三类源事件，Silver 按同交易日读取 Raw、标准化日期和数值类型。空结果语义在数据集内判断。 |
| `defs/paths.py`、`defs/catalog/lake_assets.py`、`defs/catalog/name_mapping.py`、`defs/run_contracts/asset_column_schemas.py` | 登记来源、稳定路径、资产血缘、中文名称和 19 列 schema。definition 声明字段合同，物化 metadata 记录实际结果。 |
| `defs/checks/limit_list_d_checks.py`、`defs/jobs/limit_list_d.py`、`defs/sensors/limit_list_d_sensor.py` | 定义实际检查、只做 selection 的日更 job 及独立 sensor。 |
| `defs/prod_db/limit_list_d.py`、`defs/bootstrap/limit_list_d_history.py`、`limit_list_d_history_cli.py`、`limit_list_d_history_events.py` | 冻结历史范围、Prod 有界捕获、Tushare 补充和对账、分批交付及独立历史事件补录。 |

资产为 `raw_tushare_limit_list_d`、`silver_limit_list_d`，使用 `cn_a_stock_trade_days` 的 `YYYY-MM-DD` 分区。Raw 路径为 `raw/tushare/limit_list_d/trade_date=YYYY-MM-DD/part-000.parquet`，Silver 拟按价格方案的同类目录登记为 `silver/stock/limit_list_d/trade_date=YYYY-MM-DD/part-000.parquet`。正式根为 `/Volumes/datasource/data_lake`。日更 job `raw_limit_list_d_update_job` 选择 Raw、同日 Silver 和两层检查，Silver 声明同日 Raw 依赖。价格资产供独立对账使用，两张表各自更新。

拟定检查名为 `raw_tushare_limit_list_d_partition_contract_check`、`silver_limit_list_d_partition_contract_check`。候选、日常检查和历史事件以相同的字段、交易日、事件键、分类和空分区合同验收。上游交易日历由既有链路维护，遇日历未就绪显示阻塞原因。

[公共下载器入口](../../orchestrator/src/orchestrator/tushare_download/download_api.py) · [Dagster 交易日分区定义](../../orchestrator/src/orchestrator/defs/partitions.py) · [资产字段合同](dagster-asset-schema-contract-design.md)

## 2. 请求、分页及结果判定

1. 调用的必需输入是目标交易日 `D`，日更由显式 `partition_key` 提供，补录由冻结的开市日集合提供。通过公共 `TushareDownloader` 提交 `DownloadTask(contract_name="limit_list_d", mode=BY_POINT, points=(D,))`，由现有请求 builder 把 `YYYY-MM-DD` 转为 Tushare 的 `trade_date=YYYYMMDD`。优先验收一次全类别日请求。单证券、起止区间属于源查询能力，常规日更和历史逐日期调用只用必需条件。
2. 生产请求始终省略 `exchange`，事件归属以响应的完整 `ts_code` 和 `limit` 为准。样本 `920092.BJ` 与 `920564.BJ` 在 2026-12-02 全名单中存在，`exchange=BJ` 查不到，`exchange=SZ` 反而能查到。历史对账也按输出键，不依赖 Prod 的请求扇出维度。
3. 开工前以 2026-12-01（三类均有）和 2026-12-02（零跌停、有北交所记录）为最小样本，把所有页的全类别请求与逐类 `U/D/Z`（均不传 `exchange`）对比。比较业务键双向差集、三类行数和共有字段，处理真实修订。若全类别结果漏项，正式注册使用按 `limit_type` 枚举的计划，以数据集合同固定三类请求。所有类下载完成后才封存当日结果。该选择写入合同及其测试，运行中不为某天临时换口径。
4. 策略 2 从 `offset=0` 起，`limit=2500` 是官方文档提供的初值。直连已证实 `limit=3, offset=0/3` 返回不同页。正式页长用有界真实样本补验有效满页、续页、短页和空末页，比较不同页长的键集合。重复页、任何最终页缺列、错日或业务键冲突使该日无法交付。使用 `UnitResult.observed_field_sets` 核对实际列。按名称组装已确认顺序，始终显式请求以下 19 列。

### 开市日零行和源端未发布

| 情形 | 处理和证据 |
|---|---|
| 数据完整，某一类为空 | 在当日名单发布且约定的请求均完成后允许按类计数为零，例如 2026-12-02 的 `D=0`。 |
| 三类均空，能证明该日名单已完整发布 | 接纳真正零行，按 19 列 schema 生成空 Raw、Silver。审计记录当日发布证据和响应列，物化记录行数为零。开工前确认独立证据的来源和能说明的事实。 |
| 三类均空，缺当日完整发布证据 | 保留待发布状态。HTTP 成功、到了 19:30、Prod 样本无行或其它行情已发布，各自不能作为单独的确认依据。没有可核实证据时，进入已批准的后续核验或重试。 |
| 休市日或任一请求失败 | 休市日由交易日历跳过。权限、限流耗尽、错误页或缺列返回明确失败，属于请求问题。 |

公共 downloader 应允许返回结构完整的空下载单元，以便业务层区分上表的含义。`ModeRule.allow_empty_points` 控制是否接受空日期输入，保留默认值，明确要求一个目标日。响应是否完整按每路结束证据及 `UnitResult.termination.all_scopes_complete` 核对。合法空文件的审核证据随候选和物化记录保留。检查空文件时还要核对路径日期、发布证据所指交易日与文件指纹的关联。

[本地 Tushare 名单文档](../../../docs/sources/tushare/股票数据/打板专题数据/0298_涨跌停列表（新）.md) · [分页结束判定](../../orchestrator/src/orchestrator/tushare_download/page_download.py) · [HTTP 响应解析](../../orchestrator/src/orchestrator/tushare_download/source_response.py)

## 3. 字段和单位

业务键为 `(trade_date, ts_code, limit)`，同日同证券不同类别可以同时存在。日更与 bootstrap 使用同一字段合同。必填只有日期、证券代码与事件类型，其他字段允许真实空值。以下数值物理类型是 LLD 初值，以 Prod 对应列、源数值样本和现有比例列为依据，正式固定前验证源数值无损回读，出现精度、宽度或类型偏差先重核样本。Raw 保留源单位与表示，Silver 只标准化下列类型。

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

保留三类各自有值和为空的字段。2026-12-01 的炸板记录显示 `swing` 可用，其他类别的样本为空。把空值语义纳入按类别验收，不把一次观测当成所有日期必须适用的过滤规则。格式或业务键错误定位到日期、类别和证券，无法可信修正时停在该日。金额、市值与比例的展示单位不从字段名推算。

[Prod 名单字段类型](../../../src/foundation/models/raw/raw_limit_list.py)

## 4. 补录、恢复与切换

1. 从 **2024-01-02** 起生成开市日期集合，冻结最后历史交易日 `H`、各日候选来源、Prod 查询边界、目标状态和审批范围。2024 年以前若需补录，与每日涨跌停价格统一另定范围。首次正式验收核对 2024-01-02 的日期、分类和记录键，之后由日更自 `H` 后首个开市日接手。
2. Prod 白名单为 `raw_tushare.limit_list` 的上述 18 个源列（除 `swing`）。`trade_date >= start AND trade_date < end` 使用绑定参数。源端主键为证券、日期、事件类型，现有证据未见单列日期索引。手工审计先按规定入口做有界计数与执行计划，确定能在批准成本内完成的批次。优先每批一只读事务、服务端游标、有限 fetch，列式捕获按批封存。若按日重复扫描全表，先改按经验证的有界较大日期批次流式读取，并用候选按日拆分。写入批次与 SQL 读取批次各自对账。
3. 从 Tushare 按日取得 `swing` 与源业务字段，以 `(trade_date, ts_code, limit)` 核对共有键和值。可一次取齐的日期使用完整 19 列源结果，Prod 作对账参照。分别记录键差异、共有字段变化和源端真实空值。Prod 少采 `swing` 时按已验证的源结果补齐，不用 Prod 的缺列替代源端空值。全日为空按第 2 节处理。
4. 按日将捕获、候选、执行回执放在 `/Volumes/datasource/data_lake_staging/limit_list_d/<operation_id>/`。历史、日更持同一个数据集日期写锁，候选校验通过后记录原目标及候选指纹，同文件系统逐文件原子替换并读回复核。中断在已封存之前重读当批，在已封存之后复用捕获。目标等于候选时补记提交，等于基线时续推，有外部变化时暂停该日对账。Raw 已提升而 Silver 未提升时只补 Silver。每页、fetch、候选确认、提升前后均为取消检查点。
5. 文件验收结束后单独冻结事件清单，按资产批量核对分区注册、文件指纹、物化和检查。使用现行 runless event 入口补已验收分区缺失的物化和检查，检查绑定对应物化。事件中断只续缺失部分。已有完好的当前物化不得解绑，恢复无需重新复制已验收 Parquet。

[Prod 只读导出规范](dagster-data-pipeline-performance-governance.md#prod-readonly-export) · [历史事件目标绑定参考](../../orchestrator/src/orchestrator/defs/bootstrap/major_news_history_events.py)

## 5. Sensor 和可观测性

`raw_limit_list_d_update_job_sensor` 默认 `STOPPED`。候选时点为开市日北京时间 **19:30**，用于覆盖 MCP 标注的 18:30–19:30 更新窗口。现行 `cn_a_stock_trade_days` 从 17:00 开始注册当天，实际触发仍取决于分区已注册、最早缺口和源就绪情况。启用前用真实交易日观测源端发布／补发证据。

每 tick 先检查 Lake 挂载、时间窗口、最近 10 个预期交易日和注册集合，再进行有界批量 readiness 核对。一次最多提交最早可行动日期的一个 run，前序未完成时显示阻塞原因。以 `build_asset_update_run_key(subject="raw_limit_list_d", unit_id=D)` 生成常规更新身份，传显式日期分区键。cursor 仅保存目标日、提交和阻塞摘要，源 API 分页、请求重试、合法空日和事件键校验由 job 处理。已提交失败通过既有重执行或有界修复处理，长停机缺口不扩张热路径扫描。

用 `build_sensor_tags` 设置 `goldenshare/sensor_domain=quote_data`、`goldenshare/sensor_target_layer=raw_silver`、`goldenshare/sensor_role=asset_update`。数据 sensor 仅读取分区注册状态。启用前对账历史至 `H` 的物理文件、空日证据及事件。若 `H` 和日常窗口之间仍有缺口，先走有界恢复。

运行显示目标日、下载模式、请求与重试数、三类源计数、缺字段或页的原因、发布就绪证据及两层文件已交付数量。事件 metadata 记录来源、文件指纹和该日实际字段，不增减业务列。

[股票交易日注册器](../../orchestrator/src/orchestrator/defs/sensors/stock_trade_day_sensor.py) · [DG 日常连续性规则](dagster-data-pipeline-performance-governance.md#81-日常-sensor-只推进最早可行动日期)

## 6. 性能和验收

| 项目 | 计算与边界 |
|---|---|
| 请求量 | 固定页长 `L`，无可靠总数且以短页／空页终止时，每路 `R` 行对应 `floor(R/L)+1` 次请求，含整除时的空末页。全类别为一路，核验证实需要逐类时累加三路。重试另计。119、114 行的样本低于文档 2,500 条页长，实际生产页长须验收。 |
| SQL 与缓冲 | 统计每批连接、执行计划扫描范围、实际游标取数次数、读取字节和耗时。无日期索引的样本下避免逐日重复扫描，记入预设上限，并以隔离或获准有界实测确定批次。内存预算包含单日源下载、有限捕获和 DuckDB 写出／spill。 |
| 文件与事件 | 冻结范围 `N` 个交易日且发布证据齐全时，两层各 `N` 个文件，含证据明确的合法零行文件。每层每日期一条物化和一条合同检查，历史新增事件每层至多 `2N`，用集合推导实际待补数。超过 100 个分区或分区数乘阻塞检查数超过 1,000 时，依 DG 治理禁止逐分区深扫。 |
| 中断与最终验收 | 测量未封存批次重读、封存后未提升日重建、目标读回与事件集合对账成本。用实际账号配额、单位时间请求数、空间、内存／spill 和耗时确定停止条件。超过已确认上限即停该批保留回执，按批准范围缩小批次或调整执行计划。 |

| 口径 | 正反例与验收证据 |
|---|---|
| 日期和类别 | 2024-01-02 起始日。2026-12-01 验证三类及炸板振幅，2026-12-02 验证零跌停和北交所两条记录。分区日期与文件日期一致，休市日和超范围日期不会进入批次。 |
| 交易所过滤与事件键 | 比对全类别和逐类 `U/D/Z` 的双向键差集，两边都省略 `exchange`。隔离反例覆盖日更意外携带 `exchange`、重复分页导致漏数据，以及同键异值，同证券不同事件应正常落盘。 |
| 全字段和空日 | 断言显式 19 列和顺序，覆盖振幅实际数值、合法空值、最终页缺列、空字段清单、三类都空有证据，以及三类都空但证据不足。零行文件须能读回完整 schema 并核对当日证据。 |
| 调度与恢复 | 覆盖窗口前、已到但未注册、最早缺口阻塞、已经提交、下载取消、Raw 已提升和事件重放。最终以源键、两层文件指纹及同一物化目标的检查读回为准。 |

已核对公共 downloader、现行交易日分区、Prod 模型和历史事件绑定。正式页长及是否逐类下载，合法整日空名单的独立发布证据，历史截止日和实际运行预算仍是开工前核验项。正式历史文件、历史事件和 sensor 启用分别验收。

进入代码实施时，隔离测试需覆盖 Definitions 加载、目录、路径和两层 schema，核对 sensor 标签、选日及每 tick 请求上限。代码登记后同步 [运行合同治理](dagster-run-contract-governance.html) 与 [资产和任务拓扑](../architecture/dagster-asset-job-topology.html)。
