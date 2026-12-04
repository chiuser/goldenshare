# DG 每日涨跌停价格低层设计 v1

2026-12-04，待评审。依据方案提交 `499d3e852` 及后续确认的早盘分区修订。历史和日更的 Raw、Silver 都只存股票。文中的定义和模块为拟建位置。已有接口小样本支持字段和分页设计，未执行历史导入或启用 sensor。

[每日涨跌停价格接入方案](dagster-stk-limit-onboarding-plan-v1.md) · [每日涨跌停名单低层设计](dagster-limit-list-d-onboarding-low-level-design-v1.md) · [DG 接入模板 §7A](../templates/dagster-dataset-onboarding-template.html#source-contract-budget)

## 1. 资产与代码位置

| 位置 | 职责 |
|---|---|
| `tushare_download/contracts/stk_limit.py`、现有 `contracts/__init__.py` 和 `dataset_transport_mapping.py` | 注册 `stk_limit` 的单交易日合同、全字段和 HTTP transport。Prod 的 `DatasetDefinition` 保持独立。 |
| `defs/assets/stk_limit.py`、`defs/io/stk_limit.py` | Raw 负责采集、识别股票、候选和提升。Silver 只读同日 Raw 并转换。数据库抽取和历史、日更共用的字段校验归入数据集实现。 |
| `defs/paths.py`、`defs/catalog/lake_assets.py`、`defs/catalog/name_mapping.py`、`defs/run_contracts/asset_column_schemas.py` | 登记长期路径、来源、同日血缘、中文资产名称和 schema。字段合同在 definition 的 `dagster/column_schema`，运行 metadata 记录实际字段和计数。 |
| `defs/checks/stk_limit_checks.py`、`defs/jobs/stk_limit.py`、`defs/sensors/stk_limit_sensor.py` | 注册检查、只做资产和检查选择的 job，以及按交易日选择目标的 sensor。 |
| `defs/source_readiness/stk_limit.py` | 发出目标日的单条源端探测，记录空结果、有效记录、错日或源错误。复用公共 HTTP transport 的单次请求。 |
| `defs/prod_db/stk_limit.py`、`defs/bootstrap/stk_limit_history.py`、`stk_limit_history_cli.py`、`stk_limit_history_events.py` | 有界 Prod 只读投影、冻结历史计划、候选分批交付、物理审计及独立的历史事件入口。 |

资产为 `raw_tushare_stk_limit`、`silver_stk_limit`，共同复用现行早盘分区 `cn_a_stock_current_trade_days`，两层键均为 `YYYY-MM-DD`。Raw 路径 `raw/tushare/stk_limit/trade_date=YYYY-MM-DD/part-000.parquet`，Silver 路径按方案采用 `silver/stock/stk_limit/trade_date=YYYY-MM-DD/part-000.parquet`，均相对正式 Lake 根 `/Volumes/datasource/data_lake`。同一更新 job `raw_stk_limit_update_job` 选择 Raw、Silver 和各自检查，Silver 声明同日 Raw 血缘，上游文件校验失败则停在 Raw。交易日历用于确定应有日期，早盘可核实的证券信息用于校验股票覆盖。未复权收盘日线、当日盘后停牌资产及每日涨跌停名单用于后续对账。

建议登记并复用两层的分区文件合同检查 `raw_tushare_stk_limit_partition_contract_check`、`silver_stk_limit_partition_contract_check`。与候选共用字段、日期、业务键和股票范围的校验规则。日更按当前 run 记录正式检查，历史事件按同一语义补录。

[公共下载器](../../orchestrator/src/orchestrator/tushare_download/download_api.py) · [交易日分区定义](../../orchestrator/src/orchestrator/defs/partitions.py) · [资产字段合同](dagster-asset-schema-contract-design.md)

## 2. 源请求和字段映射

1. 历史和日更都以交易日 `D` 作为输入。日更来自 `partition_key`，历史从冻结的交易日集合逐日生成请求。通过公共 `TushareDownloader` 提交 `DownloadTask(contract_name="stk_limit", mode=BY_POINT, points=(D,))`，由现有请求 builder 把 `YYYY-MM-DD` 转成 `trade_date=YYYYMMDD`。日请求不传 `ts_code`、`asset_type` 或区间参数。省略日期会落到源端近日期，日期区间用于源合同核验和历史规划，正式补录仍拆成按日请求。
2. 策略 2 以 `offset=0` 起步，满页按已验收页长推进，短页或空末页完成传输。初值 `limit=5800` 来自接口文档和现行 Prod 口径，真实直连目前只证实 `limit=3, offset=0/3` 两页有不同证券。正式开发前用同日样本对比不同页长的完整键集合，验证实际满页、续页、末页、排序稳定性。短页提前截断、重复页和冲突业务键会导致该日重取或阻塞。源端请求失败依公共 downloader 的失败分类处理。job 单日仅消费已完整交付的 `UnitResult`。
3. 显式请求下面七列，用 `observed_field_sets` 核对最终接收的页。列顺序不同按字段名对应后按合同落盘。列缺失和某一行该列为空是不同情形。以 HTTP transport 保留源数值的 `Decimal` 语义，候选读回要能逐值还原源端价格及真实空值。

| 字段 | 源类型 | Raw → Silver 物理类型 | 空值与语义 |
|---|---|---|---|
| `trade_date` | string | `VARCHAR → DATE` | 必填，实际日期须等于分区。 |
| `ts_code` | string | `VARCHAR → VARCHAR` | 必填，完整代码不改写。与日期联合唯一。 |
| `pre_close` | number | `DECIMAL(18,4) → DECIMAL(18,4)` | 可空，源昨收价。 |
| `up_limit` | number | `DECIMAL(18,4) → DECIMAL(18,4)` | 可空，源涨停价，保留原值和极值。 |
| `down_limit` | number | `DECIMAL(18,4) → DECIMAL(18,4)` | 可空，源跌停价，保留原值和极值。 |
| `exchange` | string | `VARCHAR → VARCHAR` | 保留源值和真实空值。不能从后缀重建，已有 `.BJ` 对应源值 `SSE` 的样本。 |
| `asset_type` | string | `VARCHAR → VARCHAR` | 股票已确认的源值为 `STK`，按识别结果限定入库对象，原字段仍保存源值。 |

价格精度以 Prod 三个 `NUMERIC(18,4)`、DG 未复权日线价格合同及现有样本为设计初值。用独立的十进制源值逐项做无损往返，若发现超精度、超宽或未识别的证券类型，保留日期、键和原因，核实后再冻结类型与处理规则。已知基金行单列排除计数，股票行一律保留七列。无法确认类别时不能按代码前缀猜测。

候选先检查物理 schema（`hive_partitioning=false`）、日期一致、键唯一、行数、股票范围及差异。开市日价格结果预期非空。用早盘已可核实且对目标日有效的上市、退市信息解释覆盖差异，记录依据版本和缺项。已确认停牌可用于解释差异，当日盘后停牌资产用于后续复核。以当期已验证的源范围为基准，不能套用固定数量。历史样本显示 `688845.SH` 的 `99999.999` 和 `0.01` 都须原样保留。结合当期交易规则判断无涨跌幅限制是消费语义，价格极值不触发丢弃。

[源字段文档](../../../docs/sources/tushare/股票数据/行情数据/0183_每日涨跌停价格.md) · [Prod 价格模型与索引](../../../src/foundation/models/raw/raw_stk_limit.py) · [HTTP 数值解析](../../orchestrator/src/orchestrator/tushare_download/source_response.py)

## 3. 历史冻结、写入与事件

1. 历史计划从 **2024-01-02** 起，最后历史交易日 `H` 由源覆盖、交易日历和切换计划冻结。计划登记应有日期，与 `cn_a_stock_current_trade_days` 比对缺少的分区键，并登记源和目标现状、候选规模、目标旧指纹与批准范围。日常注册器只看最近 10 个预期交易日，历史缺键先核对共享分区的股票复权因子及其历史验收，再按批准的日期补登记。范围外日期留待以后两张表统一规划。日更从 `H` 后第一个开市日接手。正式执行前的手工基线用本机规定的 Prod 只读审计入口复核。
2. 导出白名单只读 `raw_tushare.stk_limit` 的 `trade_date, ts_code, pre_close, up_limit, down_limit`，按绑定参数 `trade_date >= start AND trade_date < end` 筛选且限定在获批批次。利用日期索引评估计划，以一批一只读事务、一服务端游标、有限 `fetchmany` 流式封存，不为每个交易日重复建连接。按 `(trade_date, ts_code)` 和 Tushare 对应股票核对五列、补齐另外两列。Tushare 能提供完整七列时，直接使用当天源结果，Prod 作对账。以集合差异记录 Prod 多出的基金、待确认类别和共有字段修订。可交付的 Raw 仍受第 2 节约束。
3. 作业在 `/Volumes/datasource/data_lake_staging/stk_limit/<operation_id>/` 按批次、日和层封存捕获、候选文件和执行回执。历史与日更使用同一日期写入锁。DuckDB 按日列式生成 Raw 和 Silver 候选，校验通过且候选与目标同设备后，记录候选及原目标指纹，逐文件原子替换，再读回并确认 checkpoint。两层文件各自提交。取消点设在页、Prod fetch、候选验收和每次提升前后。目标指纹等于候选时补记提交，等于原目标时可以续推，目标已被其他写者改动时先对账。Raw 已提交而 Silver 失败时，从同一 Raw 重建 Silver。
4. 文件完成后按批准范围执行独立事件补录。先按 asset 批量取物化、检查、已注册早盘分区和物理文件集合，冻结实际待补项。验收后的文件每层每日期只补缺失的物化和对应合同检查。runless check 绑定该物化，回执保留事件识别信息，重放前核对当前物化、检查及目标文件指纹。数据文件已完成而事件中断时只续事件。日常 job 走本次 run 的物化和检查。

[Prod 只读导出规范](dagster-data-pipeline-performance-governance.md#prod-readonly-export) · [公告流式历史读取参考](../../orchestrator/src/orchestrator/defs/prod_db/anns_d.py) · [复权因子历史分区检查](../../orchestrator/src/orchestrator/defs/bootstrap/adj_factor_silver_history.py) · [历史事件目标绑定参考](../../orchestrator/src/orchestrator/defs/bootstrap/major_news_history_events.py)

## 4. Sensor、补跑与观测

`raw_stk_limit_update_job_sensor` 默认 `STOPPED`。开市日从北京时间 **09:00** 起评估。既有 `stock_current_trade_day_sensor` 从 **06:00** 起管理 `cn_a_stock_current_trade_days` 的同日注册。价格 sensor 首先确认分区、前序日期和交付状态，再探测源端。探测通过后提交当日 job，整日数据校验通过后发布两层。

每 tick 先判断 Lake 挂载和 09:00 时间门槛，再从 DG 交易日历取最近 10 个预期交易日（开市时包含当天），与已注册的 `cn_a_stock_current_trade_days` 批量核对。按同日文件和检查状态找最早可行动日期 `D`。目标已交付、已有运行或分区未注册时不调用源端。前序缺口显示原因，按连续性规则处理。只有值为「源端已返回目标日有效记录」时才通过 `build_asset_update_run_key(subject="raw_stk_limit", unit_id=D)` 提交一个 run，显式传 `partition_key=D`。cursor 保存选中日期、最近探测及原因、上次提交和阻塞摘要。已提交或运行中的日期依然以运行事实去重。

探测借鉴既有股票日线 `limit=1` 的判定方式。为与正式下载命中同一源地址，复用 `HttpProTransport.fetch_page` 和当前 HTTP binding。数据集内构造探测用页长为 1 的请求，显式传 `trade_date=D`（转换为 `YYYYMMDD`）、`limit=1`、`offset=0`，通过 `RequestBuilder` 只投影 `trade_date,ts_code`。`fetch_page` 只调用一次，关闭传输资源，不进入分页和重试循环。探测用限制不改变正式下载合同。单次请求预算取现有 HTTP 请求时限与本 tick 剩余时限的较小值，开始前预算耗尽则跳过。具体实现参考现有每日指标只取一页的方式。

| 探测响应 | Sensor 行为 |
|---|---|
| 恰好 1 条，日期与 `D` 相等，证券代码有效 | 提交目标日作业。保留探测时间和响应行数。 |
| 成功且声明了预期两列，但为零行 | 记录待发布，下一 tick 可重新探测。 |
| 超时、限流、鉴权、字段错误、超出约定一条或错日 | 记录具体错误。本 tick 不提交，限流按源端重试提示等待。 |

Sensor 最小间隔沿用股票日线的 **600 秒**，每 tick 对一个目标发一次请求，09:00–10:00 的半开窗口最多六次探测，实际可能更少。10:00 仍未交付须记录错过早盘目标的环节，已选日期依原有规则继续处置。

Job 独立完整下载七列，按第 2 节确认页、日期、唯一键及已核实股票覆盖。首条出现后，整日结果仍可能为空或只有部分股票。对这些结构有效但未齐备的响应，在同一 run 内按既有 600 秒间隔重新判定，早盘自动重查只在 10:00 前发起。超过窗口仍缺数据时保留未交付和原因，后续采用现有重执行或有界恢复。缺列、错日、鉴权等协议错误按公共失败合同处理。重复 tick 不更换常规 run key。超窗历史缺口沿用有界恢复。

用 `build_sensor_tags` 设置 `goldenshare/sensor_domain=quote_data`、`goldenshare/sensor_target_layer=raw_silver`、`goldenshare/sensor_role=asset_update`。数据 sensor 仅读取分区注册状态。正式首次启用前，验收从 2024-01-02 至 `H` 的文件及事件，并对账 `H` 与日常回看窗口之间的日期，先解决超窗缺口。

运行可见字段含目标日、来源、已完成页数、请求／重试数、股票和排除数、两层写入与读回行数及阻塞原因。文件身份与源合同版本写入审计或物化 metadata，保持业务列七列。

[早盘股票交易日注册器](../../orchestrator/src/orchestrator/defs/sensors/stock_current_trade_day_sensor.py) · [股票日线单条探测](../../orchestrator/src/orchestrator/source_readiness/tushare/stock_daily.py) · [每日指标单次 HTTP 请求参考](../../orchestrator/src/orchestrator/defs/source_readiness/daily_basic.py) · [连续性治理](dagster-data-pipeline-performance-governance.md)

## 5. 预算与开工验收

| 资源 | 预算计算与证据 |
|---|---|
| Tushare | 探测单 tick 一次，按 600 秒最小间隔每早盘目标小时最多六次。Job 一次只处理一日，无可靠总数且短页／空页结束时，行数为 `R`、页长为 `L` 的单次完整下载需 `floor(R/L)+1` 次有效请求，传输重试按现有配置另计。5,596 和 5,659 行的历史样本均证实 `L=5800` 时为一页。早盘结构有效但未齐的整日重试按 600 秒间隔和 10:00 前的窗口计算。 |
| Prod | 一批次一个读取事务，记录实际连接、SQL、扫描、fetch、传输和耗时。候选批次按日期索引执行计划和已批准范围确定。最坏恢复费用包含重读一批未封存捕获，封存后的重试只重做未完成日。 |
| 文件和事件 | 若冻结范围为 `N` 个交易日，两层各 `N` 个目标文件。当前设计每层每日期一条物化和一条合同检查，历史新增事件每层至多 `2N`，实际扣除已存在且与同一文件绑定的记录。最终验收用日期、文件回执和事件集合对账，另做少量内容读回。超过 100 个分区或分区数乘阻塞检查数超过 1,000 时，依 DG 治理禁止逐分区深扫。 |
| 限额 | 隔离开发要求测量一日 HTTP 形状、候选字节、读回和恢复开销。既有 downloader 配置提供请求时限和 unit 内存保护。正式 sensor 启用前核对共享账号分钟配额、实际调用频率与早盘时点。批量历史执行前再按实测冻结分页次数、Prod 日期批次及 fetch、空间和耗时上限。超过经确认的边界时停止该批并保留进度。 |

### 验收样本

| 口径 | 正反例与验收证据 |
|---|---|
| 2024-01-02 起、早盘同日分区 | 用首日、休市日和范围外日期校验计划。验证历史日期集合、早盘分区键和交付范围一致。隔离覆盖 06:00 后已注册、09:00 前不提交、09:00 后可提交且无需等盘后分区，以及当天未注册时明确阻塞。 |
| 股票和全字段 | 用 2026-05-15 的 Prod/Tushare 范围差异核对基金排除与共有字段。用 `920092.BJ` 正常涨停、傲拓科技无涨跌幅限制、已证实停牌及行情缺项样本校验字段保真和语义。反例为基金混入、类别无法确认、出现缺列或转换损值。 |
| 轻量探测与触发 | 隔离覆盖 09:00 前、休市、未注册或已有运行时零请求，09:00 后单条探测先空后有时只提交一次，以及错日、缺列、超过一条、超时或限流时跳过。输入日期和运行键分别验证。 |
| 下载完整及早盘发布 | 隔离覆盖正式分页、重复页、错日、缺列，以及单条探测通过但整日响应未齐时保留原文件，补齐后在同一 run 发布。上线目标为开市日北京时间 09:00 至 10:00 前完成两层发布。记录分区注册、首次有效探测、整日取齐和两层实际发布时间，以及迟于目标的阻塞环节。 |
| 文件和事件恢复 | 隔离模拟页失败、取消、中途提升、Raw 单层成功、目标冲突、补事件后重放。最终按日期核对源键、两层文件指纹与物化／检查，恢复不能双写已完成的文件或事件。 |

已审阅公共 downloader、现行早盘交易日注册、只读来源、路径与运行键实现。真实早盘发布时间及账号配额在启用前验收。正式历史截止日与批量资源上限按历史阶段确认。全范围明细读取、正式文件提升、事件登记以及 sensor 启用按批准阶段执行。

进入代码实施时，隔离测试需覆盖 Definitions 加载、目录、路径及两层 schema，核对 sensor 标签、选日和每 tick 请求上限。代码登记后同步 [运行合同治理](dagster-run-contract-governance.html) 与 [资产和任务拓扑](../architecture/dagster-asset-job-topology.html)。

## 6. 首次开工审计（2026-12-04，探测设计修订前）

结论为部分证据通过，整体开工门禁待早盘源端观察和重查预算。审计使用本机现有代码、指定日期 Tushare 只读请求、本机规定的 Prod 只读入口、DG 现有 Parquet 与 Dagster 存储只读查询。未执行正式资产、历史补录或 sensor 变更。

| 核验项 | 实测与结论 |
|---|---|
| 源请求和分页 | 2026-05-15 用 5,800 页长取到 5,596 条，2,800 页长取到 2,800 + 2,796 条。2026-12-02 两路分别取到 5,659 条和 2,800 + 2,800 + 59 条。两日分别按七列逐键比对，一致且无重复。补探测 `offset=5800` 均为空，两日重复请求小页结果稳定。两日无价格精度或宽度越界，5 月样本有 101 个真实空昨收。返回 5,659 条的 HTTP 响应约 306 KB，单次耗时约 0.44 秒。 |
| Prod 取数 | 本机规定的 Prod 审计入口读到 2024-01-02、2026-05-15、2026-12-02 分别 6,716、7,599、5,659 个唯一证券键。执行计划显示日期索引作用于有界日期条件。已在事务内断言只读，复核 2026-12-02 两只关键股票价格。现有值支持历史捕获按日期分批设计，正式批次成本和开销另行验证。 |
| 股票覆盖 | 用三天核对源端 `STK` 与 DG 人民币股票生命周期。2026-05-15 为 5,596 对 5,517，2026-12-02 和 2026-12-04 均为 5,659 对 5,582。三个样本的生命周期预期键全都在 Tushare，源端额外股票行不能按生命周期不匹配自动剔除。2026-12-02 有 36 条 `20….SZ`、41 条 `90….BJ`，后者的源交易所为 `SSE`。已独立确认示例 `900901` 是上交所 B 股。Raw 保留源键，用生命周期验证其实际覆盖的人民币股票范围，其他股票和源键差异显式记录。 |
| 隔离文件样本 | 2026-12-02 的 5,659 条真实源记录经过一次临时 DuckDB 写入和读回。Raw 七列逐值一致，Silver 除交易日转为 `DATE` 外逐值一致。Raw 94,111 字节，Silver 94,087 字节，单次构建和读回约 0.24 秒。该样本验证物理类型可行性，未覆盖正式实现、崩溃续跑或实例事件。 |
| 早盘分区 | DG 存储只读确认 `stock_current_trade_day_sensor` 为 `RUNNING`。2026-12-02 与 2026-12-04 的早盘分区分别约北京时间 06:04、06:07 注册，2024-01-02 历史键也已注册。三个日期样本不能代替整段历史键验收。 |
| 早盘源端、重查和预算 | 本轮已在 2026-12-04 约北京时间 17:00 后确认该日源数据存在。未观测到 09:00–10:00 的首次完整响应，也未核实该账号的分钟配额和可用重查上限。现有 HTTP 与 Parquet 单样本耗时无法推出发布滞后上限或同日重查次数。DG 交易日历的下一开市日为 2026-12-07。 |

当时的设计由作业主动等待早盘数据，因此未核实的早盘重查预算列为开工待办。采用单条探测触发后的复审见第 7 节。

[上交所证券代码核查](https://www.sse.com.cn/assortment/stock/list/info/company/index.shtml?COMPANY_CODE=600602&bt=%E5%85%A8%E9%83%A8&productId=600602&static=t) · [本机规定的 Prod 只读入口](../../../scripts/psql-remote.sh)

## 7. 单条探测方案开工复审

**结论为可以开始隔离开发。** 早盘可用性的判断已转为运行时的一次轻量请求，代码可以用独立输入验证「还未发布」「有当日记录」和「整日未齐」三条路径。源端某天实际几点开始返回数据，作为启用验收的观测值。

| 核验项 | 证据及结论 |
|---|---|
| 单条请求与空响应 | 使用 `limit=1, offset=0, fields=trade_date,ts_code` 只读请求。2026-12-02 和 2026-12-04 都恰好返回一条目标日记录。2026-11-29 为休市日，接口成功、仍声明两列并返回零条。休市日样本验证源端零行响应格式，开市日先空后有由隔离测试模拟。 |
| 复用现有 HTTP transport | 以临时合同按当前 `RequestBuilder` 和 `HttpProTransport.fetch_page` 重新读取 12 月 2 日与 11 月 29 日。各只发一次请求，返回 1 条和 0 条，字段与日期检查通过，实际耗时约 257 ms 和 115 ms。两次均未调度资产或写文件。股票日线已有单条探测及 600 秒 sensor 配置可作调度行为的实现参考。 |
| 整日下载与候选文件 | 复用第 6 节的 5,800／2,800 两种页长逐键一致证据、早盘分区 06:04／06:07 实例证据，及 12 月 2 日 5,659 条记录的临时 Raw、Silver 保真证据。全日发布仍由正式 job 校验，探测响应不会参与候选。 |
| 开工边界 | 先实现独立的单条探测和请求合同，再做两层资产和单日 job，接着做 sensor 及历史入口的隔离验证。每一步按本 LLD 的正反例测试。日更用已知单日体量和公共下载器的请求时限、内存上限保护。正式启用前验收共享账号配额、实际探测时延与发布时点。正式历史执行前验收冻结范围、批次预算、断点恢复和文件／事件对账。 |

复审只覆盖源码核对、两次 transport 演练和有界只读样本。当前尚无涨跌停价格的正式资产实现，未执行正式 sensor 或历史补录。

## 8. 开发后独立审计

方案及 LLD 的单条探测修订已提交为 `fbd647973`。本节对应实现后的源码、定义图和单元审计，阶段停在试跑前。

| LLD 要求 | 实现与独立验证 |
|---|---|
| 源请求和探测 | 检查资料中的七列和源码注册一致。单条探测与整日下载分别得到 `limit=1` 和 `limit=5800`。用隔离响应验证同日有一条、合法空、错日、缺列或超过一条。探测经已注册的 HTTP binding，单次 fetch 不进入 downloader 分页重试循环。 |
| 早盘触发和去重 | 定义图确认使用 `cn_a_stock_current_trade_days`，价格 sensor 默认 `STOPPED`，最小间隔 600 秒。模拟 09:00 前、分区未注册、已有作业以及探测空结果均不发 job，合格探测只构造目标日统一 run key。真实早盘发布时点仍待正式启用验收。 |
| Raw、Silver、覆盖及恢复 | 正式日更只依赖已通过检查的既有生命周期事实，核对该日有效的人民币股票覆盖。上市日极值、确认 ETF 排除、未知类型阻塞、字段精度及股票键通过独立例子验证。隔离文件测试验证部分覆盖不生成正式文件、原子替换后可恢复以及目标冲突时拒绝覆盖。定义图解析出两层资产和两层 blocking check。 |
| 历史与事件 | 明示 `plan`、`publish`、`audit`、`events` 四个入口。计划按日历冻结开市日和目标指纹，列出缺少的早盘分区。Prod 投影保持五列和半开日期区间，文件发布要求明确行数、游标取数批次、SQL 超时、封存字节和 spill 预算。通过纯单元测试核对日期范围、Prod／Tushare 业务键差异，以及通过替身核对事件检查绑定及重复执行结果。 |

CodeGraph 审计覆盖了现行单条 HTTP 探测、早盘分区、路径与运行键、日更和历史事件调用链。新代码 Ruff 检查通过，定向单元及定义治理共 29 项通过。包含既有停牌专用测试的扩大治理测试在支持模块导入处失败，定向治理检查单独验证了本次目录、字段及阻塞检查登记。

本轮未执行日更 job、真实源试跑、历史应用、正式写湖、事件补登记或 sensor 启用。历史分区缺项、正式批次预算和早盘时点按各阶段验收。
