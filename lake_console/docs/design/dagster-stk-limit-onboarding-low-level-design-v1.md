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

`raw_stk_limit_update_job_sensor` 默认 `STOPPED`。开市日从北京时间 **09:00** 起评估，满足分区和前序日期条件即提交当日 job，源端数据通过校验后在早盘发布。使用既有 `stock_current_trade_day_sensor` 管理 `cn_a_stock_current_trade_days`，它从 **06:00** 起注册当天，代码默认也是 `STOPPED`。上线前须核验实例中的启用状态及当天分区注册结果。实际启动时间以日期登记、调度和源端就绪为准。

每 tick 先判断 Lake 挂载和 09:00 时间门槛，再从 DG 交易日历取最近 10 个预期交易日（开市时包含当天），与已注册的 `cn_a_stock_current_trade_days` 批量核对。按同日文件和检查状态找最早可行动日期，每次至多提交一个 run。前序未完成或目标日未注册时记录明确原因。通过 `build_asset_update_run_key(subject="raw_stk_limit", unit_id=D)` 形成常规更新身份，显式传 `partition_key=D`。cursor 只保存选中日期、上次提交和阻塞摘要。

当日下载使用公共下载器。如果结构完整的当日请求暂时为空，在同一日期 job 内按照实测确定的早盘重查窗口重试，并记录各次尝试。源端延迟和缺列、错日、鉴权错误分别处理，后者按已有协议和失败合同暴露。达到等待边界仍无有效数据则报告未发布，后续走现有重执行或有界恢复。重复 tick 不更换常规 run key。超窗历史缺口沿用有界恢复。

用 `build_sensor_tags` 设置 `goldenshare/sensor_domain=quote_data`、`goldenshare/sensor_target_layer=raw_silver`、`goldenshare/sensor_role=asset_update`。数据 sensor 仅读取分区注册状态。正式首次启用前，验收从 2024-01-02 至 `H` 的文件及事件，并对账 `H` 与日常回看窗口之间的日期，先解决超窗缺口。

运行可见字段含目标日、来源、已完成页数、请求／重试数、股票和排除数、两层写入与读回行数及阻塞原因。文件身份与源合同版本写入审计或物化 metadata，保持业务列七列。

[早盘股票交易日注册器](../../orchestrator/src/orchestrator/defs/sensors/stock_current_trade_day_sensor.py) · [连续性治理](dagster-data-pipeline-performance-governance.md)

## 5. 预算与开工验收

| 资源 | 预算计算与证据 |
|---|---|
| Tushare | 一次只处理一日，固定页长 `L` 时请求数为有效页加末页确认，重试另计。无可靠总数、短页／空页结束时，行数为 `R` 的单日请求数为 `floor(R/L)+1`，包括整除时的空末页。5,596 和 5,659 行是有界样本，只有验证正式页长后才作为单页预算依据。 |
| Prod | 一批次一个读取事务，记录实际连接、SQL、扫描、fetch、传输和耗时。候选批次按日期索引执行计划和已批准范围确定。最坏恢复费用包含重读一批未封存捕获，封存后的重试只重做未完成日。 |
| 文件和事件 | 若冻结范围为 `N` 个交易日，两层各 `N` 个目标文件。当前设计每层每日期一条物化和一条合同检查，历史新增事件每层至多 `2N`，实际扣除已存在且与同一文件绑定的记录。最终验收用日期、文件回执和事件集合对账，另做少量内容读回。超过 100 个分区或分区数乘阻塞检查数超过 1,000 时，依 DG 治理禁止逐分区深扫。 |
| 限额 | 单隔离样本记录 HTTP/SQL 耗时、捕获／候选字节、峰值内存、DuckDB spill、暂停续跑和最终审计开销。已有 downloader 配置提供请求时限和 unit 内存保护。根据实测和账号配额冻结分页次数、Prod 日期批次及 fetch、空间、耗时上限。超过任一经确认边界时停止该批，保留进度，缩小或重新批准后再执行。 |

### 验收样本

| 口径 | 正反例与验收证据 |
|---|---|
| 2024-01-02 起、早盘同日分区 | 用首日、休市日和范围外日期校验计划。验证历史日期集合、早盘分区键和交付范围一致。隔离覆盖 06:00 后已注册、09:00 前不提交、09:00 后可提交且无需等盘后分区，以及当天未注册时明确阻塞。 |
| 股票和全字段 | 用 2026-05-15 的 Prod/Tushare 范围差异核对基金排除与共有字段。用 `920092.BJ` 正常涨停、傲拓科技无涨跌幅限制、已证实停牌及行情缺项样本校验字段保真和语义。反例为基金混入、类别无法确认、出现缺列或转换损值。 |
| 请求完整及早盘发布 | 校验不传日期、指定日期、单证券及指定区间的实测区别。隔离覆盖重试后同一 offset、重复页、日期串页、缺列，以及 09:00 后先空后齐时在同一 run 完成发布。正式页长和早盘重查边界用有界真实样本补验。上线验收目标为开市日北京时间 09:00 至 10:00 前完成 Raw、Silver 发布。记录分区注册时点、源端就绪时点、两层实际发布时间，以及迟于目标的阻塞环节。 |
| 文件和事件恢复 | 隔离模拟页失败、取消、中途提升、Raw 单层成功、目标冲突、补事件后重放。最终按日期核对源键、两层文件指纹与物化／检查，恢复不能双写已完成的文件或事件。 |

已审阅公共 downloader、当前两种交易日注册、只读来源、路径与运行键实现。正式历史截止日、运行时间实测和资源上限仍需确认。全范围明细读取、正式文件提升、事件登记以及 sensor 启用按批准阶段执行。

进入代码实施时，隔离测试需覆盖 Definitions 加载、目录、路径及两层 schema，核对 sensor 标签、选日和每 tick 请求上限。代码登记后同步 [运行合同治理](dagster-run-contract-governance.html) 与 [资产和任务拓扑](../architecture/dagster-asset-job-topology.html)。
