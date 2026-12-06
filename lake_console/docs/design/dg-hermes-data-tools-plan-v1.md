# Hermes 接入 DG 数据与技术指标方案 v1

**状态**　2026-12-02，阶段一至三已实施并逐阶段审计。数据 Skill、只读数据/指标 MCP 和有界正式数据读回记录见第 8 节。Hermes Profile 的安装和端到端验收保留在阶段四。

## 1. 目标与边界

让 Hermes 根据中文研究问题，自行发现 DG 数据集、读懂字段和日期口径、选择查询范围，并在需要时调用现有算子计算指标。日报等任务只规定要回答的问题和输出要求，由 Hermes 决定取哪些数据、如何比较、发现线索后查什么。本期交付数据 Skill、数据集说明和 MCP 工具，供多个研究任务共用。

管理员确认把**主要指数量化结构**和**盘中行情驱动的指标计算**放到二期。本期按 DG 已可读取的 K 线及现有算子合同计算，返回实际使用的行情截止时间。

DG 负责生产和维护数据。MCP 是本机独立的只读消费者，读取正式 Lake 中已开放的资产及必要的只读状态证据。设计沿用 DG 的资产、分区和字段合同，以及现有算子的输入、预热与输出合同。写入正式 Lake、执行 Dagster 作业和变更生产数据源均属于各自原有入口的职责。 [DG 工程规则](../../AGENTS.md) · [DG 性能治理](dagster-data-pipeline-performance-governance.md)

## 2. 对外数据集范围

### 2026-12-04 目录更正与契约验收

本次将目录型业务 Skill 更名为 `biz_dg_market_data`，并补入已核验正在维护的深圳市场每日交易概况（`sz_daily_info`）。12 月 2 日初版的 49 项是当时的清单。12 月 4 日正式实例显示实际更新 sensor 为 RUNNING，12 月 1 日至 3 日的正式分区各有 14 行。代码中的 STOPPED 是新实例默认值，运维状态以正式实例为准。目录开放后合计 50 项。保留原始历史证据，以本节及下表作为当前说明。

`sz_daily_info` 只复用现有 Raw 资产 `raw_tushare_sz_daily_info` 和正式列合同。查询使用 `scope.partition_key` 的交易日，源字段 `trade_date` 仍为 `YYYYMMDD`，`ts_code` 是市场分类代码，成交金额和市值单位为元。服务仍从 `datasets.toml` 发现数据、生成字段文档并执行同一只读查询。此步不改数据生产、sensor、引擎环境和既有工具的参数形状。

验收在本机用现有 Python 文档校验和 Node.js SDK stdio 测试。文档重新生成必须与目录、实际详情和示例一致。通过 `tools/list` 读取参数，用正式 MCP 查询一个已核实交易日并只返回分类总数，验证 `offset` 及未知字段被拒绝。一次验收读取一个已确认有 14 行的分区，不发送给模型。中断时从同样的本地校验及单分区查询重跑，正式数据无需恢复。

首次真实查询复现了日期类型冲突。DuckDB 将目录 `trade_date=2026-12-03` 推断为 DATE，并将它当成文件里的同名列，`min/max` 聚合还触发了内核异常。查询路径已经由 DG 的分区合同精确选择，读取 Parquet 时关闭目录列推断，以文件合同保留实际字段值和类型。回归测试用同名目录和 VARCHAR 日期验证原样返回、聚合和筛选。实际读回仍限上述同一分区。

复验确认文档与 50 项目录一致，DG Python 契约测试 13 项通过。以 STDIO 启动正式 MCP 脚本，搜索命中 `sz_daily_info`，详情声明源日期为 VARCHAR，12 月 3 日的查询返回 14 行计数，额外传入 `offset` 在参数校验阶段被拒绝。

### 每日涨跌停价格和名单接入

2026-12-06，管理员确认两项可以先使用已验收的历史数据，覆盖 2024-01-02 至 2026-12-04 的 708 个开市日。日更各自继续验收。查询基于目标日的实际分区，缺分区时返回 `missing_partition`。

`stk_limit`、`limit_list_d` 登记在 `datasets.toml` 的「股票行情与复权」，资产分别为 `silver_stk_limit`、`silver_limit_list_d`。登记项使用 `published = false` 表示待开放。`load_datasets` 只返回已开放项，搜索、详情、查询和文档生成沿用该清单。原有目录项默认开放。开放某项时移除该项的 `published = false`，生成字段说明和索引，并在同一次变更中通过校验；要撤下时恢复该标记，同步移除对应的生成页并更新索引。

两项按 `scope.partition_key` 查单个 ISO 交易日，Silver 的 `trade_date` 返回 ISO 日期。每日涨跌停价格以 `trade_date`、`ts_code` 为键。每日涨跌停名单再加事件字段 `limit`，筛选值为 `U`、`D`、`Z`。保留 DECIMAL 的字符串编码。服务继续使用现有查询工具和参数形状，读取单一正式分区，目录和文档生成无需读 Lake 或访问 Dagster 实例。生产 sensor、作业、Profile 配置和已安装 Skill 由各自的运行或发布流程管理。

验收包括未开放时关键词和精确 ID 均不可用、只开放一项时另一项仍不可用、已开放项的搜索、详情、字段说明及严格参数校验。回归通过临时目录切换目录标记，真实只读抽查使用 2026-12-02 的两个 Silver 分区和当日未复权日线，按证券代码投影必要字段。每个查询最多读一个对应分区。同日抽样已有 5,659 条每日涨跌停价格记录和 114 条每日涨跌停名单记录。中断时可重跑相同隔离测试和读回，无需恢复正式数据。

开放前的本地验收通过。隔离目录开启两项后，52 项目录和字段文档通过生成校验。通过 stdio MCP 读取 2026-12-02 的四个样本，`920092.BJ` 收盘价和涨停价均为 39.94 元且名单有 `U`，`000892.SZ` 收盘 3.59 元低于 3.61 元涨停价，`688845.SH` 是已核实的无涨跌幅限制样本，`002055.SZ` 收盘价和涨停价均为 5.08 元且名单无 `U`。隔离测试覆盖两项各自独立开放。

本次移除两项的待开放标记，随目录重新生成各自的字段文档和索引。发布前在隔离目录运行文档、Python、stdio 契约测试，再通过实际 `dg` 入口核对两项的搜索、详情和 2026-12-04 的查询结果。只读验收查询限定同一交易日，最多读取两份不同的 Silver 分区文件。每次聚合或样本查询读取其中一份，缺分区查询只检查目标路径。中断可按相同过程重新检查或重新生成文档。

开放验收通过。52 项文档与目录一致，14 项 Python 测试和两项数据 stdio 测试通过。实际 `dg` 的搜索和详情均能返回两项；2026-12-04 读回每日涨跌停价格 5,659 条、每日涨跌停名单 121 条，其中 `U` 37 条、`D` 57 条、`Z` 27 条。休市日 2026-12-06 的两个查询均返回 `missing_partition`。

### 收盘封板口径和取数顺序

管理员确认，收盘封板以每日涨跌停名单 `limit_list_d` 的 `U`、`D` 事件为准，每日涨跌停价格 `stk_limit` 回答当日限价。两者用途分别写入公开目录的业务说明，并由 `describe_dataset` 与 Skill 生成文档共用。已有字段满足报告口径时直接使用，只计算需要的变化率、占比和明细排名。候选板块优先复用东方财富的板块行情、板块分类和源端涨跌家数。

本次只更新模型可见的字段说明、查询示例和工作区取数指引。详细计算工具的启用沿用 SmartResearch 的验收流程。既有 MCP 参数和读数路径继续使用。验证包括生成文档一致性、Python 和 stdio 契约，以及 2026-12-04 的 `dc_daily`、`dc_index`、`dc_member`、`limit_list_d` 分区只读样本。关联结果只返回统计和必要的股票代码，每次查询限定一个分区，重复验收沿用相同范围。成交量占比跨源比较前先核对单位和统计范围。验收不调用模型，具体 token 变化留给相同输入的新会话对照。

### 概念板块成交量占比

DG 保留东方财富板块行情 `dc_daily.vol` 的源值。Tushare 官方字段文档标为股。2026-12-03、2026-12-04 的可比概念板块对账表明该数值按手计。财富市场成交额快照 `wealth_market_turnover.total_vol` 按股计，使用沪深北 A 股收盘汇总。两日按各自交易日取 `type=stock`、`market=CN_A`、`build_status=READY`、`freq=15` 的一条记录，核对 `latest_trade_time` 到 15:00。概念占比为板块成交量乘 100 除以同日全市场成交量。以 15 分钟为约定，是因为两日该频率的收盘总量均与 A 股日线总量对账一致。

将单位写入 `datasets.toml`，由 `describe_dataset` 和生成的字段说明共用，并更新查询示例和 SmartResearch 的复盘 Skill。正常流程复用已有的两日板块行情，只增加每个交易日一条市场汇总，不为占比另查日线。汇总缺失、覆盖不到收盘或任务要求的证券范围不同，才按所需范围补算或注明缺口。证据可用时直接复用，中断可重跑同一单分区请求。验收运行生成文档、Python、stdio 和 SmartResearch 本地契约测试，并以已核对的两日氦气概念结果复算。正式 Skill 的发布沿用原审批流程。

### 按多个代码读取同一分区

`query_dataset.filters` 各项同时成立。2026-12-04 的领跌复盘曾对 `dc_index.ts_code` 同时提交六个不同的 `eq`，因此空查后又查了一次。给同一字段新增 `op=in`，用非空标量列表 `value` 做一次筛选。仍由现有 MCP 参数定义校验形状、现有 Python Worker 绑定参数并读取一个已授权分区。不同字段的条件仍可同时使用。快照原有精确对象键要求、排序和 `limit` 继续适用。

同一字段的多个 `eq` 能确认互斥时，读取文件前指出字段和 `in` 写法。文本字段按字符串判断，其他字段按列类型判断，保留等价日期、数值等写法。正常请求仍只读一个分区，参数仅随传入列表增长。冲突无需读取分区，修正后的请求或重试仍只读取对应的一个分区。验收用临时 Parquet 验证多代码命中、组合筛选、互斥等值、等值兼容与无匹配，经过 stdio 核对模型可见的参数和值形状。正式只读核验限定 2026-12-03、2026-12-04 的三个概念以及两条收盘市场汇总。

### 2.1 核对口径

2026-12-02 已重新枚举现行 `LAKE_ASSET_CATALOG`，其中 188 个带正式湖路径的 Raw、Silver、Gold 资产对应 74 个 `dataset_id`。一个业务数据集可能有多个层、频率或原始与标准版本。17:28（北京时间）只读复核了正式 Dagster 的 sensor、schedule、目标作业和资产关联。初版 49 项是已确认方向下的对外候选，其中 47 个关联运行中的自动更新链，另有交易日历和按需维护的东方财富行业层级。具体可查的层、对象、日期和质量状态，在各项开放前核验。 [DG 资产目录](../../orchestrator/src/orchestrator/defs/catalog/lake_assets.py) · [DG 与 Prod 历史对照表](../../../docs/datasets/dg-prod-dataset-inventory-2026-11-18.md) · [交易日历更新作业](../../orchestrator/src/orchestrator/defs/jobs/calendar_update.py) · [东方财富行业层级维护说明](dagster-dc-industry-hierarchy-low-level-design.md)

### 2.2 候选清单

| 业务分类 | 对外候选数据集 ID |
| --- | --- |
| 证券资料与交易日历 | `trade_cal`、`stock_basic`、`stock_lifecycle`、`namechange`、`stock_identity_map`、`suspend_d` |
| 股票行情与复权 | `daily`、`stk_limit`、`limit_list_d`、`daily_basic`、`adj_factor`、`stock_weekly`、`stock_monthly`、`stk_period_bar_adj_week`、`stk_period_bar_adj_month`、`stk_mins` |
| 指数资料与行情 | `index_basic`、`index_daily_basic`、`index_weight`、`index_daily`、`index_weekly`、`index_monthly`、`index_global`、`index_mins`、`major_index_mins`、`market_major_indices_daily` |
| 基金与 ETF | `etf_basic`、`etf_share_size`、`etf_daily`、`etf_mins`、`etf_adj_factor`、`fund_daily`、`fund_adj` |
| 市场统计 | `daily_info`、`sz_daily_info`、`market_breadth`、`stock_return_distribution`、`wealth_market_turnover` |
| 板块与行业 | `dc_index`、`dc_member`、`dc_daily`、`dc_industry_hierarchy` |
| 资金流向 | `moneyflow`、`moneyflow_dc`、`moneyflow_ths`、`moneyflow_mkt_dc`、`moneyflow_ind_dc`、`moneyflow_ind_ths`、`moneyflow_cnt_ths` |
| 融资融券 | `margin`、`margin_detail` |
| 上市公司公告 | `anns_d` |

一个 ID 的各层、频率和来源可以在同一篇说明中并列。对外开放要明确到资产及可读取字段。例如，`daily` 的股票日线查询优先选择已有标准合同的 `silver_stock_daily`，`suspend_d` 使用合并后的 `silver_stock_suspend_daily`。只有 Raw 的候选也按其实际合同核验，例如 `index_weight` 须说明支持的指数、存储分区与权重记录日期。

### 2.3 公开目录排除项

| 原因 | 数据集 ID |
| --- | --- |
| 对应的更新链已关闭 | `stock_daily_qfq`、`stk_mins_qfq`、`top10_floatholders`、`stock_top10_floatholders`。前十大流通股东 Silver 依赖已关闭自动更新的 Raw，近期物化记录不改变该维护结论。 |
| 技术指标及量化结构 | `stk_nineturn`、`stock_nineturn_daily`、`stock_daily_qfq_nineturn`、`stk_mins_qfq_nineturn`、`major_index_daily_nineturn`、`major_index_mins_nineturn`、`stock_daily_trend_channel`、`stk_mins_qfq_macd_kdj`、`major_index_mins_technical`、`dc_daily_technical`、`stk_factor_pro`、`stock_factor_pro`、`idx_factor_pro`、`index_factor_pro`、`major_index_quantitative_structure`。本期通过算子提供经核验的技术指标。主要指数量化结构二期再设计。 |
| 计算中间状态 | `stock_daily_trend_channel_state`、`stk_mins_qfq_macd_kdj_state`、`major_index_mins_technical_state` |
| 专项补录与合并用事实 | `szse_security_category_statistics` 是批准日期的专项补录。历史确认全日停牌 `stock_suspend_confirmed` 已由正式资产合入 `suspend_d`。 |

以上 24 个 ID 留作工程审计记录。Hermes 随包文档、搜索、详情及查询共用对外清单，不能通过直接传 ID 或别名绕过范围。正式关闭更新链或恢复维护时，复核实际生产入口及上游依赖后更新清单。分区注册、修复和通知 sensor 各有职责，判断维护状态要核对实际写出目标数据的链路。交易日历、分类等非每日快照按自身合同核对，单次漏跑、迟到或历史补录分别记录。 [深交所专项补录](dagster-sz-daily-info-raw-low-level-design-v1.md) · [停复牌事实规则](../../AGENTS.md)

## 3. 数据 Skill 文档

参考 Tushare Skill 的用法设计。先找数据集，再读口径和字段，最后查询和分析。文档作为独立安装内容交付，模型按需读取。

| 文件 | 内容 |
| --- | --- |
| `SKILL.md` | 使用场景、选择数据集、对齐日期与对象、解释查询结果，以及何时调用技术指标。 |
| `references/数据集索引.md` | 按业务分类列出已开放的数据集，包含中文名、ID、别名、粒度和逐项说明入口。 |
| `references/日期与数据口径.md` | 交易日、自然日、周期锚点、报告期、历史快照、复权基准、金额单位，以及空结果与待更新的区别。 |
| `references/查询工具说明.md` | 查询和发现工具的参数、筛选、返回字段、错误和范围限制。 |
| `references/查询示例.md` | 板块普涨、放量比较、市场宽度、不同来源的资金流比较及技术指标自选参数。 |
| `references/数据集/<数据集ID>.md` | 每个开放数据集说明对应资产、单行粒度、主键、字段与单位、可用日期和筛选、连接键及适用范围。 |
| `references/技术指标索引.md` | 已接通的公开算子、功能说明和能力发现入口。详细参数和默认值从注册表读取。 |

数据集编号、资产层、字段类型和分区语义以 DG 现行代码为准。现有接口文档和 LLD 用来解释来源、单位、股票池、空值等业务语义。若与代码不一致，先按原说明和真实证据核对。一份对外清单生成索引、字段表和 MCP 查询允许项。文档示例须能回到真实计算。例如市场宽度的 `total_count` 是目标日在股票日线 Silver 中参与统计的行数，`red_rate` 是 `up_count / total_count × 100`，保留两位小数。 [DG 字段契约](../../orchestrator/src/orchestrator/defs/run_contracts/asset_column_schemas.py) · [市场宽度 SQL](../../orchestrator/src/orchestrator/defs/duckdb_sql.py) · [DG 资产契约设计](dagster-asset-schema-contract-design.md)

## 4. 数据 MCP 工具

| 工具 | 请求与返回 |
| --- | --- |
| `search_datasets` | 接收中文关键词或数据集 ID，可以按分类等条件缩小范围。返回中文名、数据集 ID、粒度、来源、匹配理由和文档入口。 |
| `describe_dataset` | 接收数据集 ID。返回开放资产、日期含义、字段、单位、可用筛选、关联键、覆盖说明及参考文档。 |
| `query_dataset` | 接收数据集 ID、字段选择和符合该数据合同的日期、对象与频率。支持结构化筛选、排序、分组和约定的聚合。返回数据、实际日期范围、来源、单位、缺失或截断情况。 |

### 4.1 中文发现

每个数据集有一个主分类和多个标签。对象、指标、来源、频率、复权方式和常用中文别名由目录登记。用固定规则排序，精确 ID 或全名优先，其次是经核对的别名，再返回能解释相关性的候选。用户明确指定「同花顺」「ETF」「前复权」等条件时按实际支持情况匹配。有歧义时提示不同口径，确实无匹配时直接说明。

| 测试问题 | 预期结果 |
| --- | --- |
| 今天开市吗 | 命中 `trade_cal`。 |
| 红盘率、上涨家数 | 优先命中 `market_breadth`。 |
| 赚钱效应 | 推荐 `market_breadth` 和 `stock_return_distribution`，说明分别反映上涨范围和涨跌幅分布。 |
| 某概念板块有哪些股票 | 优先命中 `dc_member`，提示可用 `dc_index` 找板块代码。 |
| 行业上涨家数 | 区分上涨的行业板块数量和单个行业内上涨的股票数量。前者可用 `dc_daily`，后者有 `dc_index.up_num`。 |
| 同花顺概念板块净流入 | 优先命中 `moneyflow_cnt_ths`，匹配来源、对象和指标。 |
| 北向资金净流入 | 当前对外候选无该口径，返回无匹配。 |
| 前复权分钟线 MACD | 引导查阅算子能力目录，数据工具查不到已停更的前复权分钟资产或已落湖 MACD 文件。 |

### 4.2 读数、关联与返回

服务端按公开资产的实际分区模型确定文件，按字段投影和合法筛选参数执行 DuckDB 查询。客户端只传业务参数。筛选项、列、排序和聚合操作由合同校验，文件位置从服务侧资产清单解析。金额和比率保留合同的单位、空值和精度。单表查询结果可由模型顺序组合，跨表关联的文档必须写明主键、对象口径和对应日期。

板块普涨示例中，先按交易日从 `dc_index` 确认同一分类下的板块代码，再从 `dc_member` 查该日成分股票，以 `trade_date` 和 `con_code` 对齐 `daily` 的 `trade_date` 和股票代码 `ts_code`。分别记录有行情的成分和没有行情的成分，有关停牌、上市状态或覆盖原因按已有数据确认。检索与关联中的板块分类依各表合同，`dc_index.idx_type` 与 `dc_daily.category` 的含义分别记录。 [板块字段契约](../../orchestrator/src/orchestrator/defs/run_contracts/asset_column_schemas.py) · [板块行情可用性规则](dagster-dc-board-quote-availability-low-level-design-v1.md)

返回区分目录登记、物理覆盖和已知质量状态。目标分区缺失、合同允许的空结果、该来源待更新和已知检查问题应有相应说明。把上一交易日数据冒作请求日期，或从物化事件直接推断全部对象齐备，会产生错误分析。就绪依据沿用各资产已定规则，独立来源按各自日期与发布进度返回。 [DG 就绪规范](dagster-data-pipeline-performance-governance.md#51-ready-的最低定义)

## 5. 技术指标 MCP 工具

| 工具 | 请求与返回 |
| --- | --- |
| `list_indicators` | 从公开算子注册表发现可计算指标，返回在该 MCP 中接通的标的类型、周期和复权组合。 |
| `describe_indicator` | 接收算子 ID，返回算法版本、参数名与默认值、输入与输出字段、单位、有效样本和预热说明。 |
| `calculate_indicators` | 接收标的类型、证券代码、周期、复权方式、带时区的截止时间、所选请求形态需要的根数及一组算子参数。返回按 K 线时间对齐的结果、实际最后一根 K 线时间、输入来源、复权基准、内核和算法版本。 |

采用现有 `CalculationRequest`、`CalculationResult`、`TechnicalIndicatorService` 和 DG 只读行情适配器。多指标同请求复用同一批 K 线和相同的计算依赖。生命周期、停复牌、复权因子、已确认的周期语义和预热取数继续由现有读数链和算子处理。MCP 负责翻译请求、公开可用组合及返回结果，不新写同名公式。 [算子请求与结果合同](../../../packages/technical_indicators/src/goldenshare_technical_indicators/contracts.py) · [计算服务](../../../packages/technical_indicators/src/goldenshare_technical_indicators/service.py) · [DG 行情适配器](../../../src/foundation/clients/local_lake/technical_indicator_price_source.py)

公开能力以实际装配和解析通过的组合为准。现有 `list_calculations` 只枚举 `market_datasets`，DG 最近分钟线由带源事实的请求走专用选源分支，不能直接把现有发现结果当成完整的 Hermes 能力表。实施前对照注册表、配置、`CalculationRequestParser` 和实际数据读数，覆盖可用的指数分钟线、开关开启后的股票前复权分钟线，以及股票月线与其他周期请求形态的差异。内部算子由现有公开标志排除。 [算子发现](../../../packages/technical_indicators/src/goldenshare_technical_indicators/discovery/catalog.py) · [请求解析和分钟选源](../../../packages/technical_indicators/src/goldenshare_technical_indicators/request_parser.py) · [现有本地运行配置](../../../src/app/runtime/technical_indicators/composition.py)

这里的实时是收到请求就计算。行情截止时间以 DG 实际读到的 K 线为准。对尚未到达的行情说明实际截止点。股票前复权可以用仍在维护的股票行情和复权因子计算，算子工具按已接通的周期、来源和规则提供。盘中行情源与未完成 K 线的口径留到二期。已排除的落湖指标和已停更的前复权行情不作为替代输入。

## 6. 安装、实施及验收

### 6.1 安装方式

本机首版使用专用 Hermes Profile。通过 `skills.external_dirs` 接入版本化的 Skill 和参考文档，通过 `mcp_servers` 启动本机只读 `stdio` 子进程。交付件包含 Skill、文档、MCP 入口及可核对的版本信息。安装后用 Hermes 实际启动的解释器核对算子版本、公开能力和数据读取入口。需要多机分发时，同一内容可封装为 Hermes 支持的便携插件。 [Hermes 路径配置](https://hermes-agent.nousresearch.com/docs/user-guide/features/skills#external-skill-directories) · [Hermes MCP 接入](https://hermes-agent.nousresearch.com/docs/guides/use-mcp-with-hermes) · [Hermes 便携插件](https://hermes-agent.nousresearch.com/docs/developer-guide/plugins#portable-agent-plugins-v1-packages)

### 6.2 实施顺序

| 阶段 | 完成条件 |
| --- | --- |
| 1. 先定数据合同和文档 | 根据第 7 节的样本整理 49 个候选的字段、来源、日期和对象口径。先以交易日历、股票日线、市场宽度及板块分类、成分、行情六项编写参考文档，验收中文搜索、同日关联和结果解释。逐项记录已知覆盖和待验证范围。 |
| 2. 实现只读数据工具 | 先用上述六项完成搜索、文档和查询的完整链路，再验证 ETF 快照、股票周月分区、指数周月全量文件、指数权重的指数和月份组合分区、公告自然日和资金流缺日。各类正式样本通过只读对账后，按同样规则逐项开放其余候选。覆盖合法空结果、未知字段、排除项直接传 ID 和过宽查询。 |
| 3. 接入按需算子 | 用实际调用的配置和请求解析生成公开能力，复用现有算子服务。先验证股票日线及指数、股票分钟线，再按支持矩阵验证周月线。在相同来源、标的、周期、复权、截止点和参数下，将 MCP 输出与现有内核逐时间点对账。覆盖未接通组合、分钟频率限制和预热不足。 |
| 4. 在 Hermes 验收 | 从一条未指定数据集的中文问题开始，由 Hermes 找到并阅读说明，完成跨数据集核对及一次按需计算。记录选择的 ID、实际日期、返回数字和数据或算子版本，并能复核结论。用另一个缺日问题验证结果会说明缺失原因。 |

### 6.3 读取成本与失败边界

期望文件集合按现行分区模型逐项推导。例中单日板块代码、成分及股票日线分别是三个数据集的单日 Silver 文件，预期三份文件。全量文件和按对象或月份分区的来源分别测量，行数限制不能代替扫描成本评估。算子测量应包含目标 K 线、预热输入和复权因子。按实施阶段记录读取的文件数与字节、行数、耗时、内存和临时空间。具体超时、并发及返回上限在有界实测后写入本方案。 [正式路径函数](../../orchestrator/src/orchestrator/defs/paths.py) · [DG 读取成本规范](dagster-data-pipeline-performance-governance.md#6-duckdbparquet-与大数据量计算规则)

查询和计算均是只读调用。缺失、超预算和无法验证的状态分别返回原因。取消时回收当前调用资源；经用户重新选择范围后，以同样的请求规则重新执行，无需业务续跑状态。性能验收包括失败或取消后的重试，以及 Hermes 最终复核数字的额外查询开销。若确需读取数据全集，按仓库的全局读取审批规定另行处理。

数据查询实施前，复用第 7 节结果定出每一阶段的用例范围和验收依据。算子接入进入开发前另补该步的工具参数、实际装配位置和有界只读验收。正式开放以文档、MCP 实际返回和数据或算子结果一致为验收条件。

## 7. 2026-12-02 有界核验记录

### 7.1 代表文件与字段

每个候选选一个代表资产，通过正式路径和该资产最近一条既有物化记录定位文件。已读取 **49 份 Parquet** 的字段和类型，并抽取日期或业务键。49 份文件均可读，字段名称和类型均与现行资产合同一致。主样本中的公告文件允许为空，另外核对了一个已公告的自然日。下表记录实取范围，可作为第一轮文档和查询测试的真实依据。 [资产字段合同](../../orchestrator/src/orchestrator/defs/run_contracts/asset_column_schemas.py) · [正式 Lake 路径](../../orchestrator/src/orchestrator/defs/paths.py)

| 本次样本范围 | 数据集 ID |
| --- | --- |
| 2026-12-01 单日文件 | `daily`、`daily_basic`、`stk_mins`（Silver 30 分钟）、`index_daily`、`index_global`、`market_major_indices_daily`、`etf_share_size`、`market_breadth`、`stock_return_distribution`、`wealth_market_turnover`、`dc_index`、`dc_daily`、`moneyflow`、`moneyflow_dc`、`moneyflow_mkt_dc`、`moneyflow_ind_dc`、`moneyflow_ind_ths`、`moneyflow_cnt_ths`、`margin`、`margin_detail` |
| 2026-12-02 单日文件 | `suspend_d`、`adj_factor`、`index_daily_basic`、`index_mins`（Gold 30 分钟）、`major_index_mins`（Gold 30 分钟）、`etf_daily`、`etf_mins`（Silver 30 分钟）、`etf_adj_factor`、`fund_daily`、`fund_adj`、`daily_info`、`dc_member` |
| 固定文件或快照 | `trade_cal`、`stock_basic`、`stock_lifecycle`、`namechange`、`stock_identity_map`、`index_basic`、`etf_basic`（带快照 ID）、`dc_industry_hierarchy` |
| 2026-12-04 周分区及 2026-12 月分区 | `stock_weekly`、`stock_monthly`、`stk_period_bar_adj_week`、`stk_period_bar_adj_month`。股票周线和月线的已读行实际截到 12 月 2 日。 |
| 全量文件中的本周、本月记录 | `index_weekly`、`index_monthly`，两者均读到上证综指 2026-12-01 的记录。 |
| 指数和月份组合分区 | `index_weight` 的 `000510.SH`、2026-11 文件有 500 条记录。抽样行的权重观察日为 2026-11-30。 |
| 独立日期样本 | `moneyflow_ths` 的 2026-11-27 Silver 文件及 `anns_d` 的 2026-12-03 空文件。另外读取 2026-12-01 的公告文件，有 2,098 条公告，抽样行的公告日期为该日。 |

本轮只核对上述文件和选定样本，未据此认定全部频率、标的、历史日期或质量检查均已通过。字段及分区的完整开放范围须逐项核对。

### 7.2 会影响工具设计的发现

- **同花顺个股资金流向仍在维护，有两天实际缺失。** 交易日历确认 11 月 30 日和 12 月 1 日均开市。两天对应的 Raw、Silver 文件均未找到。读取的 Raw 更新 sensor 在运行，两日已有记录因源端覆盖预检不通过而跳过。11 月 30 日 21:54 的记录缺少预期对象 528 只，12 月 1 日 21:51 缺少 102 只。该数据集留在候选范围，工具按日期报告缺失和已查到的状态。 [现行资金流更新规则](../../orchestrator/src/orchestrator/defs/sensors/moneyflow_ths_sensor.py)
- **市场宽度可以逐项对回当日股票日线。** 12 月 1 日独立统计得上涨 1,533 只、下跌 3,904 只、平盘 136 只，合计 5,573 只，红盘率 27.51%，与 Gold 文件逐项一致。 [市场宽度计算](../../orchestrator/src/orchestrator/defs/duckdb_sql.py)
- **板块源统计和按成分复算要各自交代范围。** 12 月 1 日东方财富农林牧渔板块（`BK0433.DC`）有 114 个成分。按同日股票日线统计，上涨 30、下跌 75、平盘 6，另有 3 个成分没有 A 股日线。经查，这三个成分的板块记录名称为深粮 B、京粮 B、中鲁 B，均不在 DG 的人民币股票生命周期集合。板块分类原表的源统计为上涨 30、下跌 78。Hermes 应同时说明所采用的表和统计对象，保留无行情的成分，避免混用两组数字。 [板块及成分合同](../../orchestrator/src/orchestrator/defs/run_contracts/asset_column_schemas.py) · [人民币股票生命周期资产](../../orchestrator/src/orchestrator/defs/catalog/lake_assets.py)

### 7.3 现有算子读数与计算

以已提交源码 `cb625bcd4` 做隔离核验。注册表读取到 23 个公开计算 ID，包含价格序列。以股票 `600519.SH` 和上证综指 `000001.SH` 分别核对周期、复权方式和分钟开关。

| 对象 | 请求解析核验结果 |
| --- | --- |
| 股票 | 日线可选未复权或前复权，周线和月线走前复权。股票分钟开关开启后，前复权分钟组合可解析，关闭后相应请求不接通。股票月线沿用现有请求形态。 |
| 指数 | 上证综指的日、周、月及受支持分钟周期以未复权方式解析。分钟来源和指数对象继续按正式读数合同核对。 |
| 算子差异 | MACD 在已接通的分钟选源上可解析，但现有发现接口遗漏分钟能力。九转的股票分钟支持 30、60、90、120 分钟，指数分钟支持 5、15、30、60、90、120 分钟。 |

复用了股票日线、股票分钟和指数分钟的隔离回归，共 **43 项通过**，其中包括按请求取 K 线、前复权、预热与多指标公用输入的用例。以上证明当前源码与隔离读数链的行为。正式 DG 样本上的数值对账、MCP 协议和 Hermes 解释器的实际能力仍在实施阶段验收。 [算子注册表](../../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/__init__.py) · [股票分钟测试](../../../tests/foundation/technical_indicators/test_stock_minutes_recent.py) · [指数分钟测试](../../../tests/foundation/technical_indicators/test_index_minutes_recent.py)

## 8. 分阶段实施与审计

### 8.1 数据 Skill 和目录实施细则

在 `lake_console/hermes` 放独立消费端。数据 Skill 位于 `skills/biz_dg_market_data`，Hermes 可独立阅读或安装其中的 Markdown。目录文件 `datasets.toml` 保存经批准的数据集 ID、主分类、中文别名、来源、业务粒度和拟使用的正式资产。每条明确列出资产名。第一组用交易日历、股票日线、市场宽度和东方财富板块三表补齐字段单位、业务键和关联说明。其余候选的文档标记查询待验收，按正式字段合同生成参考，实施查询时逐项补齐筛选和可用范围。查询实际开放以服务端完成接入的集合为准。

`render_dataset_docs.py` 从当前 `LAKE_ASSET_CATALOG` 读取资产和字段，生成数据集索引及逐项字段说明。中文别名和业务补充由目录维护，正式字段类型只引用现有合同。生成器对数据集和资产归属、正式路径、非空字段合同进行核对，且检查同一业务键字段适用于已登记的资产。手写 Skill 只用相对链接引用同一目录内的文件。发布包不依赖原仓库路径阅读说明。原有数据生产、字段、目录及 API 保持现行合同。

本阶段只读取已登记的元数据，验收 49 个目录条目和 49 份字段说明，不读取任何数据全集。样本数与候选数相同，每个候选已有一份第 7 节的代表样本。重新生成只写本项目的文档；文件失败可用相同源重跑，安装件以生成后检查完整通过的版本为准。核验索引和逐项文档的链接、49 个候选与 25 个排除项、六项业务键与字段单位、中文命中依据及同日关联示例。运行生成器的检查模式及仓库文档完整性检查后，才进入查询实现。

阶段一审计结果：49 个 ID 与方案逐项一致，25 个排除项未进入目录，55 份随包 Markdown 的内部链接均有效。七组中文词表正反例通过。用 2026-12-01 六份正式文件核对开市、市场宽度、板块分类、成员、板块行情及股票日线关联，结果与第 7 节一致。该阶段仅核对了源接口文档的单位标注，其中东方财富板块成交量标为股。实际数值单位的核验见「概念板块成交量占比」。该阶段验收了中文词表，搜索排序和 MCP 调用属于阶段二。

### 8.2 只读查询 MCP 实施细则

`server.cjs` 使用官方 MCP TypeScript SDK 的 stdio 服务。通过标准子进程调用 `data_tools.py`，后者使用 DG 已有解释器、资产目录和 DuckDB。进程间只传 JSON，并有取消、超时和标准输出容量边界。工具层以只读、无破坏性方式登记，输入不接受 SQL、路径、连接字符串及可执行脚本。单次查询只访问明确选中的一个正式 Parquet，使用内存连接、一个 DuckDB 线程和禁止落盘的配置。子进程结束后释放文件句柄和内存。本机已有 SDK 1.29.0 和 Zod 4.3.6 可做协议验证，发布用标准 Node 依赖解析，不依赖本机缓存路径。

搜索以公开 ID、正式中文名、别名和标签描述匹配。排名优先精确 ID、精确名称、精确别名，其余按命中词优先返回能解释原因的结果。显式供应商和 ETF 等对象词参与筛选。遇到同名业务口径保留多项说明。详情和查询按同一个目录查 ID。指标词转到算子工具，停更资产及北向资金反例应查无匹配。

查询必须提供字段和返回行数，按数据集要求给日期、周月锚点、指数代码、快照 ID 或分钟频率。单文件快照要求证券等对象条件，日历用明确日期，指数周月单文件用日期条件。在日期和资产合同内可投影、过滤、排序以及按列分组。列标识符只允许与正式合同匹配，值通过参数绑定。分页由结果排序加筛选继续缩小范围。扫描对象由请求的一个分区或有界逻辑窗口决定，返回行数不作为扫描范围。在用到技术指标时，算子的预热读数另按算子合同核算。

数据日期、分区锚点、文件缺失、合法零行、筛选未命中和截断分别返回。文件状态仅表明正式路径与查询结果，未读到质量检查时明确标为未核查。在查询无结果时，对同一文件做一次行数统计区分空文件与筛选无匹配。查询供研究复查，不提交 Dagster 运行、补录或写表。ETF 快照先以明确快照 ID 查历史版本，快照时间由正式发布记录确认。

文件上界由“一次一个分区文件，或受限的单一固定文件”决定。已有样本中股票 1 分钟单文件 21,552,383 字节，指数周线和月线的固定文件分别为 551,264 和 127,474 字节，仅用于实测规模参考。运行以工具调用期限作为子进程截止点，以 Node `execFile` 的标准输出缓冲作为单请求响应容量边界。超限或取消时结束当前子进程，按缩小范围的请求重试，最多再读一份明确选中的文件。验收以真实样本测量耗时、返回行数及源文件大小，并独立复算常规、空、缺失和拒绝结果。Hermes Profile 验收仍在阶段四。

阶段二审计结果：11 项隔离测试通过。49 项各做了一次正式单文件、有界字段查询，均取得目标记录。整体核验单项最慢约 0.33 秒，包含第一次打开 DuckDB 的成本，不包含 Node 和 Python 进程启动。四类分钟行情另在 2026-12-01 用单标的核验 24 种资产、频率组合，最大输入文件为上述股票 1 分钟文件。官方 SDK 客户端经真实 stdio 核验搜索排序、详情、东方财富板块成员计数、公告空文件、资金流缺文件、过滤无匹配，以及拒绝未知字段、全快照、任意 SQL 和已排除 ID。样本覆盖和最近日期以第 7 节及上述抽取范围为限。

### 8.3 按需指标实施细则

给 MCP 增加 `list_indicators`、`describe_indicator` 和 `calculate_indicators`。配置 `DG_HERMES_INDICATOR_COMMIT` 后，服务使用 `git archive` 从精确的已提交源码导出内核和 DG 读取适配器到 `/private/tmp`，每个服务进程导出一次，退出时清理。根项目 Python 提供已有 DuckDB、PyArrow 等依赖，内核与适配器从同一个导出目录加载。回传 Git 提交、包版本、内核版本和每个算子的算法版本。没有提交配置时只打开数据工具。

`indicator_tools.py` 复用现有本地运行配置的构造函数、公开注册表、`CalculationRequestParser`、`LakeTechnicalIndicatorPriceSource`、`TechnicalIndicatorService.calculate_with_source` 和内核编码器。工作进程只装配 DG 来源，股票前复权分钟开关按同一配置传到发现和实际计算。发现对注册表中的公开指标试解析定长请求，可选实际股票或指数代码；其通过表示配置和算子支持该组合，文件覆盖和预热仍由实际计算说明。主要指数量化结构和未完成 K 线的盘中行情仍在二期。

MCP 原样传入带时区截止时间、参数和根数。股票前复权月线沿用内核不传根数的合同。按请求一次读取并计算多指标，响应返回实际 K 线范围、来源、前复权基准和预热输入行数。调度以独立子进程生命周期隔离，复用内核源文件、行数、内存和计算截止限制。按请求的 `statistics` 核算源文件数、字节、输入行及耗时。取消或失败后无持久化结果，用相同请求重新计算或根据返回原因缩小范围。验收使用正式单标的样本与直接调用相同已提交内核的结果对账，并覆盖不支持的组合和未预热的空值。该阶段不会修改现有算子包或注册表。

阶段三审计结果：用已提交的 `1db7fa012cf0e1b8f2585ed63f720b22adcf0658`（包 0.2.0，内核 4.0.0）读回 25 个公开计算 ID，含价格序列。两项 MCP stdio 隔离回归、60 项同提交内核回归通过。MCP 实测与直接内核的七组正式样本逐点一致，包括股票日线未复权/前复权、股票前复权 30 分钟线、上证综指 5 分钟线、指数周线、股票前复权周线和月线。上证综指 1 分钟九转和无时区截止点按合同拒绝。

对账以 2026-12-01 15:00 北京时间和贵州茅台、上证综指为样本，采用下表记录的内核统计。源文件大小为内核报告的累计文件长度，耗时为一次直接计算实测。正式 DG 只读，未运行作业或修改数据。算子工具按启动配置启用，更新 Git ID 后需重新启动 MCP 进程。

| 请求 | 返回 / 前置 K 线 | 源文件数 | 源文件大小（字节） | 内核耗时（毫秒） |
| --- | ---: | ---: | ---: | ---: |
| 股票未复权日线 MA、MACD、PSY | 3 / 500 | 503 | 129,796,060 | 1,066 |
| 股票前复权日线 MA、BRAR | 3 / 26 | 59 | 8,836,097 | 651 |
| 股票前复权 30 分钟 MA、MACD | 3 / 500 | 127 | 76,578,201 | 807 |
| 指数 5 分钟 MA、MACD、九转 | 3 / 500 | 11 | 261,542 | 194 |
| 指数周线价格、MA | 3 / 4 | 2 | 643,325 | 20 |
| 股票前复权周线价格、MA | 3 / 4 | 7 | 2,138,302 | 34 |
| 股票前复权月线价格、MA | 156 / 0 | 156 | 33,761,125 | 230 |
