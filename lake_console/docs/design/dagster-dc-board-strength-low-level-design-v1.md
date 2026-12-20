# 东方财富最强板块统计低层设计 v1

2026-12-20 · M11.4 设计已通过 · [业务方案](dagster-dc-board-strength-plan-v1.md) · [接入模板 §7A](../templates/dagster-dataset-onboarding-template.html) · [性能治理](dagster-data-pipeline-performance-governance.md)

本文给出拟实施的合同、步骤和验收依据。**当前没有这项 Gold 资产**。M11.5 只开发内存计算、单日文件及其隔离验证。M11.6 才接 DG，默认停用。正式操作还需按 §7 更新实际清单及审批。M11.4 无业务写入。

## 1. 代码依据与修改范围

CodeGraph `codegraph_explore` 跟踪了 `gold_stock_limit_streak → production_inputs → checked_id`、历史成分修复的 `_impact`、分类配置加载和每日审计依赖。索引未完整列出动态装载、传感器、测试与页面。另对照下表实现、[股票涨跌停总方案 §17–18](dagster-stock-limit-assets-design.md#17-m111-最强板块统计双排名试算)及 §8 的实际样本。

| 当前实现 | 能复用的部分及差异 |
| --- | --- |
| [成分修复](../../orchestrator/src/orchestrator/defs/bootstrap/dc_member_history_repair.py) 的 `_impact` | 参考交易股票口径、行情三列连接和两种排序。它要求修订新增名单，比较新旧结果，固定当时 v2 分类，按需核对前二十，且从有交易成分的板块出发。直接调用会漏行。旧修复与历史审计不改 |
| [连板天梯写入](../../orchestrator/src/orchestrator/defs/io/stock_limit_streak.py)、[检查](../../orchestrator/src/orchestrator/defs/checks/stock_limit_streak_checks.py) | 参考单日候选、检查点和输入版本。天梯需要前日状态、代码映射和五份日数据。本统计只消费其当天股票结果，不沿用前日依赖，不复制其重算逻辑 |
| [东财标准层检查](../../orchestrator/src/orchestrator/defs/checks/dc_board_silver_checks.py)、[关联检查](../../orchestrator/src/orchestrator/defs/asset_guards/dc_board_relations.py) | 成分检查验证出现的板块属于目录，不能证明目录每个板块都到齐了成分。行情检查允许经确认的首次报价前缺行。生产只用检查结论及同版依据，不重复执行历史报价搜索 |
| [股票交易日登记](../../orchestrator/src/orchestrator/defs/sensors/stock_trade_day_sensor.py)、[天梯传感器](../../orchestrator/src/orchestrator/defs/sensors/stock_limit_streak.py)、[证据批读](../../orchestrator/src/orchestrator/defs/daily_data_audit/evidence.py) | 复用股票分区、批量查物化与检查、运行去重和公共游标。板块和股票分区集合名称不同，只按同一日期匹配。不要套用天梯的前态、同花顺交付时间或休市日直接返回 |
| [日报依赖](../../orchestrator/src/orchestrator/defs/daily_data_audit/dependent_evidence.py)、[汇总与刷新](../../orchestrator/src/orchestrator/defs/daily_data_audit/jobs.py) | 加入依赖表及两条刷新路径。既有[财势涨停结构](../../../src/biz/queries/wealth/market/limit_up/limit_up_structure_query.py)用 Prod 排名，不改查询与展示。无新增服务、下载组件、数据库表或跨子系统合同 |

设计查阅 Dagster 官方[资产](https://docs.dagster.io/guides/build/assets)、[外部资源](https://docs.dagster.io/guides/build/external-resources)、[分区与回填](https://docs.dagster.io/guides/build/partitions-and-backfills)、[资产检查](https://docs.dagster.io/guides/test/asset-checks)及[传感器](https://docs.dagster.io/guides/automate/sensors)。本项目分区检查、历史登记及验收按 [orchestrator 规则](../../orchestrator/AGENTS.md)及安装版本的隔离回归执行。

### 1.1 唯一入口与配置

以下路径相对于 [orchestrator/defs](../../orchestrator/src/orchestrator/defs)。新增文件名为计划，不表示文件已存在。

| 阶段 | 位置 | 定义和责任 |
| --- | --- | --- |
| M11.5 | `run_contracts/dc_board_strength.py`、[列合同](../../orchestrator/src/orchestrator/defs/run_contracts/asset_column_schemas.py)、[路径](../../orchestrator/src/orchestrator/defs/paths.py) | 统一 `DATASET=dc_board_strength`、四个输入键、规则版本、分类版本、`HISTORY_START=2026-05-27`、`FIRST_DAY=None`、`GOLD_DC_BOARD_STRENGTH_SCHEMA`、`gold_dc_board_strength_path(root, day)` |
| M11.5 | `io/dc_board_strength.py`、`asset_guards/dc_board_strength.py` | 单日计算和文件发布，纯文件完整性核对与结果检查分别定义。由资产或历史入口传入日期、四条路径、配置和版本依据，不访问 DG，不解析运行键 |
| M11.6 | [资产目录](../../orchestrator/src/orchestrator/defs/catalog/lake_assets.py)、[名称](../../orchestrator/src/orchestrator/defs/catalog/name_mapping.py) | 通过 `_derived_entry` 登记“东方财富最强板块统计”，资产 `gold_dc_board_strength`，Gold、DERIVED、`derived_metric`、分组 `board`。合同 `dc_board_strength`，交易日粒度，`TRADE_DATE_PARTITION_GOLD_DC_BOARD_STRENGTH` 并入交易日模型族，`PARTITION_FILE_ATOMIC_REPLACE`。唯一阻断检查见下行 |
| M11.6 | `assets/dc_board_strength.py`、`asset_guards/dc_board_strength.py` 中的输入取证调用、`checks/dc_board_strength_checks.py` | 资产只读依赖 §2 四项。使用 `LakeRootResource`、公共连接及 asset tags、definition/materialization/check metadata 构造器。`gold_dc_board_strength_partition_contract_check` 显式绑定资产对象、`blocking=True`，与资产同用 `cn_a_stock_trade_days` |
| M11.6 | `jobs/dc_board_strength.py`、`sensors/dc_board_strength.py` | `gold_dc_board_strength_update_job` 只选该资产及其检查。`gold_dc_board_strength_update_job_sensor` 默认 STOPPED，`build_sensor_tags` 对应 `goldenshare/sensor_domain=derived_metric`、`goldenshare/sensor_target_layer=gold`、`goldenshare/sensor_role=asset_update`。同阶段更新[运行合同](dagster-run-contract-governance.html)、[拓扑](../architecture/dagster-asset-job-topology.html)及静态测试 |
| M11.6–9 | `daily_data_audit/`、拟增 `bootstrap/dc_board_strength_history.py` 及历史登记模块 | 日报按 §5，离线操作按 §7。不上线新分区注册器、定时计划、外部资源或独立运行台账。历史不通过日更作业启动 |

正式文件为 `/Volumes/datasource/data_lake/gold/board/dc_board_strength/trade_date=YYYY-MM-DD/part-000.parquet`。每个日期最多一份有效文件。没有第二套原始层或标准层。业务分区只有开市日，不接受股票代码、板块代码、榜单种类、权重和数量作为运行参数。日更从 `context.partition_key` 取日，首日未配置或早于首日不允许手动通过日更入口覆盖历史。

稳定列、路径模板和来源进资产定义 metadata，运行时只记录本次文件和数据。按股票封板统计使用 `cn_a_stock_trade_days`，其登记起点为 2014-01-01，已覆盖所需区间，不调整注册范围。用项目 `load_from_defs_folder` 发现新定义。检查按[增量治理规则](../../orchestrator/tests/test_asset_check_incremental_governance.py)列入 `KEEP_BLOCKING_DAGSTER`，用于 readiness，不放开事件清退。以后如退场先停传感器、核对消费者、撤销新日期应交付范围，单独审议历史保留，不能连带删除共享分区。

## 2. 输入合同和业务范围

### 2.1 四份按日文件

文件由现有 [paths.py](../../orchestrator/src/orchestrator/defs/paths.py) 生成。所有文件均显式按物理 `trade_date DATE` 取 D，`hive_partitioning=false`。类型来自[现有合同](../../orchestrator/src/orchestrator/defs/run_contracts/asset_column_schemas.py)。表内未注明类型的文字字段均为 VARCHAR。字段投影是本任务所需列，其他列继续由原生产者维护。

| 当日资产及唯一日更作业 | 按原合同读取 | 生产门槛和用途 |
| --- | --- | --- |
| `silver_dc_index` · `silver_dc_index_update_job` | `ts_code, name, idx_type, level, leading_code, up_num, down_num`。后两列 INTEGER | `cn_a_dc_index_trade_days`，`silver_dc_index_core_check`。日、代码唯一。名称取当日。层级非行业可空。领涨代码或涨跌家数缺失不推断异常 |
| `silver_dc_member` · `silver_dc_member_update_job` | `ts_code, con_code` | `cn_a_dc_member_trade_days`，`silver_dc_member_core_check`。日、板块、成分代码唯一。成分名称不参与股票匹配 |
| `silver_dc_daily` · `silver_dc_daily_update_job` | `ts_code, category, pct_change DOUBLE` | `cn_a_dc_daily_trade_days`，`silver_dc_daily_core_check`。按日、代码、`category=idx_type` 匹配。涨跌幅为百分比，可空。不能用目录同名列或用“二级行业”作为行情类别 |
| `gold_stock_limit_streak` · `gold_stock_limit_streak_update_job` | `ts_code, is_suspended BOOLEAN, seal_status` | `cn_a_stock_trade_days`，`gold_stock_limit_streak_partition_contract_check`。日、股票唯一。使用当日直接代码。`source_ts_code` 是榜单来源代码，不能再用它连接成分 |

调度通过 `calendar_update_job` 维护的 `silver_trade_calendar` 取 `exchange='SSE'`、`is_open=true` 的 `trade_date`。`stock_trade_day_sensor` 担任股票分区登记。四项上游的对应分区、最新物化和原阻断检查须匹配。读取最新绑定结果，不以当初作业终态盖过后来绑定同一物化的复核。历史唯一缺检查例外见 §7。时间以北京时间解释。

### 2.2 固定分类，按当天目录决定是否存在

1. 概念用[当前已批准的配置加载器](../../orchestrator/src/orchestrator/seeds/board/eastmoney_dc_concept_classification.py) `load_classification_seed(V3)`。先取当日 `idx_type='概念板块'`，按 `ts_code` 匹配 `board_type='概念板块'`。配置中 576 条含 433 个概念、125 个风格、18 个特殊。风格、特殊与未映射分开计数。未映射不入概念榜，列代码供复核。成员数 CSV、行业标签和概念对应行业不参与计算。
2. 二级行业按[行业层级生产者](../../orchestrator/src/orchestrator/defs/assets/dc_industry_hierarchy.py)的层级、名称对应方式，取当日 `idx_type='行业板块'` 且 `level='东财二级行业'`。用[层级加载器](../../orchestrator/src/orchestrator/seeds/board/eastmoney_dc_industry_hierarchy.py)的 v2 中 `industry_level=2` 和去首尾空格的名称核对。v2 的 CSV 没有 BK 代码，板块代码来自当日目录。128 个名称为分类基准，不把每天恰有 128 行设作硬门槛。日目录明确为二级但名称变化时保留该行并列出差异供核对，不按相似名称合并。不能将 v2 缺席的板块补到旧目录。
3. 两份配置沿用正式生产者已经核准的静态版本，不另建名单，不把每日审计中按当日截取的快照替换为今天的快照。记录 `eastmoney_dc_concept_classification.cn_a.v3` 与 `content_sha256`、`eastmoney_dc_industry_hierarchy.cn_a.v2` 与 `seed_sha256`，参照日均为 2026-12-17。分类配置是随代码发布的规则，不是两项额外的每日物化依赖。批处理进程只加载一次。加载器若已切到其他版本，不允许沿用旧标签算新内容。换版前保留旧配置的可重现读取方法，列出变化及生效日，单独评审历史是否重算。
4. [历史审计](dagster-stock-limit-assets-design.md#18-m112-历史板块成分与分类审计)在建议时段内试用身份映射没有改变名次。因此不新增映射、生命周期或股票日线扫描，不把同一股票强制指定给某个行业。已确认的 [v3 变更](dagster-dc-concept-classification-plan-v1.md#concept-v3)只新增风格和特殊项。v2 行业修订集中在三级。两项变更均不要求改写早期修复工具。

## 3. 文件字段和计算

### 3.1 物理列顺序

主键为 `(trade_date, ts_code)`，当日目录的代码跨类别唯一。按下表从上到下、每行从左到右声明列。除明确可空列外，其余不得为空。版本、输入摘要和抽样放在物化记录和检查点中，避免每行重复一串运行信息。

| 字段 | DuckDB 类型 | 定义 |
| --- | --- | --- |
| `trade_date`, `ts_code`, `name`, `board_type` | DATE，后三列 VARCHAR | 开市日、当日板块代码与名称、榜单分组。`board_type` 只取“概念”或“二级行业” |
| `market_traded_count`, `market_sealed_count` | INTEGER | 当日全市场交易股票数 N、确认封板数 F。每板块重复这两个值，便于解释得分 |
| `member_count`, `suspended_count`, `unmatched_count` | INTEGER | 当日原始成分关系数、匹配全日停牌数、未在当日天梯股票集合匹配的数量。没有关系时均为零 |
| `traded_count`, `sealed_count`, `unknown_count`, `conflict_count` | INTEGER | n、f 及其中状态为“未知”“证据冲突”的交易家数。`n + suspended_count + unmatched_count = member_count` |
| `quote_missing`, `pct_change` | BOOLEAN，DOUBLE | 前者表示未匹配到相应行情行。后者原样保留，缺行或值空均可为 NULL，零涨跌幅是有效值 |
| `excess_numerator`, `excess_sealed_count` | BIGINT，DOUBLE | 先以 BIGINT 乘减算 `f*N − n*F`，再除以 N。存未展示舍入的家数，允许负值 |
| `sealed_rank`, `excess_rank` | INTEGER | 各榜从 1 开始，f=0 时两项均为 NULL。无截断，不设并列名次 |
| `reported_count_exceeds_members`, `leader_missing` | BOOLEAN | 两个目录家数均已知时比较 `up_num + down_num > member_count`。领涨代码已知时比较是否缺于全部成分。缺必要依据时相应列为 NULL |

### 3.2 一次关联，两次小表排序

使用[公共 DuckDB 连接](../../orchestrator/src/orchestrator/defs/duckdb_connection.py)的 `existing_no_spill`，复用项目 Parquet 读写 SQL。一个日期一个工作集，表名仅在连接内有效。Python 传路径、参数、配置小表，取计数、错误样本和检查点，不逐行处理股票或排名。

1. 对当天股票状态投影成小表，保留停牌行用于解释成分。先独立统计非全日停牌的 N 和其中 `seal_status='封板'` 的 F。市场只算一次，不对板块家数求和。N 必须大于零。ST、炸板、未知、冲突留在交易股票中，后三者不算封板。`F=0` 合法。
2. 当日目录关联分类配置，保留 §2.2 确认的板块及目录诊断字段。先形成预期输出的板块代码集合。未入选的代码按分类汇总。行情按 §2.1 的三个字段左连接到板块，杜绝因行情带来成分行数膨胀。
3. 成分只读一次，按日期、板块筛选，按日期、`con_code=股票 ts_code` 左连接股票小表。将本日入选关系保留在内存，用同一份关系计算板块聚合、领涨股在籍情况和交易股票对应的二级行业数。后者从交易股票出发左连行业归属，零个和多个分别计数，封板股再单列。不同板块的同一股票不跨板去重。不做 `DISTINCT` 掩盖源内重复键。
4. 从预期输出的板块出发左连聚合。空板块计数归零，单列 `member_count=0`，不把空连接占位行计成一只股票。只有成分股票匹配且明确非停牌才累计 n。领涨和涨跌家数核查都使用全部已报成分。只有一个板块汇总结果参与两种排序。
5. 仅取 f>0 的行，分别按 `trade_date, board_type` 分组执行两次 `row_number()`，再按主键把名次左连回所有行。家数榜按 `sealed_count DESC, pct_change DESC NULLS LAST, ts_code ASC`。超额榜在上述顺序之前加 `excess_numerator DESC`。整数完全相同才用家数决胜，禁止先舍入或设置浮点容差。输出按 `board_type, ts_code` 排列。消费者取 `sealed_rank <= 20` 或 `excess_rank <= 20` 后按对应名次排序。

## 4. 单日发布与检查

### 4.1 只写一份结果

- 生产前按 §5 的同日证据重读四项输入，记录实际物化编号、检查编号、文件路径及 [`stat_version`](../../orchestrator/src/orchestrator/defs/checks/daily_audit_coverage.py) 的设备、文件编号、字节数、修改与状态变动时间。版本数组保留整数精度。核对已有的物化路径、行数和可用文件版本。列表检查的 `audit_board_classification_file_version` 对应列表本身，行情检查中的同名字段也指向**列表**，不能拿它和行情文件做比较。成分检查及天梯物化的 `audit_file_version` 对应各自文件。没有原始摘要时如实注明证明范围。
- 用公共 `dc_board_staging_root` 和 `assert_dc_board_candidate_can_promote` 处理[暂存和文件系统](../../orchestrator/src/orchestrator/defs/io/dc_board_candidate.py)。按本次运行或批准的历史批次使用固定路径 `/Volumes/datasource/data_lake_staging/dc_board_strength/<operation>/<D>/`。已有 `dc_board_candidate_path` 每次生成随机目录，不能凭它恢复同一候选。沿用现有检查点持久化方式，不增加全局状态表。
- 单日一个 `part-000.parquet` 和 `checkpoint.json`。先记录操作、D、输入、分类和规则版本、原目标状态及路径。列式 `COPY` 后校验候选，保存候选摘要、独立预期板块集合摘要、行数、两组有名次行数及统计。复核输入和目标未变、未收到取消、两目录同设备后逐文件 `os.replace`。读回正式文件并记新文件版本，完成后才返回物化。不得绕过检查直接写目标。
- 首版只新增不存在的日期。本机正式配置使用 `QueuedRunCoordinator`、`max_concurrent_runs=1`。同一日更作业内只有一个资产写文件，检查在物化后执行。日更和历史按首日分界。离线历史在启用前串行办理，不能假定它受 DG 队列控制。未授权并行写入入口，不增加锁或自动补偿。若已有相同操作的检查点，核实原文件和阶段后续跑。无匹配依据的现存目标或版本冲突停在该日，保留现场。更正已有发布另列日期及影响、取得授权。

| 中断位置 | 继续方式 |
| --- | --- |
| 候选未写好 | 确认原输入与目标，重做该日。已完成日期只核对检查点 |
| 候选已验收、未提升 | 读回同一候选、核对摘要、输入及目标后提升，无需重新关联成分 |
| 提升成功、检查点落后 | 目标与已验候选摘要相同且同一输入时补做读回并推进检查点。重命名后按新目标重新取文件属性 |
| 已有文件但事件不完整 | 先查最新物化、检查、运行及绑定。日更走原作业恢复或获批的检查修复。历史只在 §7 登记阶段续办。没有重写文件、删除事件或跨错版自动补绿的路径 |

### 4.2 如何判断一份文件可以使用

**提升前仅核文件完整性。** 遵守[写前检查边界](../../orchestrator/CODING_STANDARDS.md)。预期主键集合从已分类目录独立取得，比较候选与该集合的双向差集、物理列顺序和类型、分区日期、主键非空与唯一、传输行数及实际输入版本。提升后读回复用相同函数。不能把业务公式、行情完整性、排名判断再写进候选校验。

**正式阻断检查。** 读本次实际分区和四份输入的最新发布记录，确认目标物化、输入编号、文件版本、规则和配置与发布时相符。复用文件完整性函数，再核对 §3 的分组和可空条件、市场计数、`0 ≤ f ≤ n ≤ N`、`f ≤ F ≤ N`、未知与冲突及封板互斥的数量约束、三项成分去向合计和目录键摘要。每组有 r 个正封板行时，两个排名各为连续唯一的 1 到 r，零封板行无名次，r=0 按空集合验收。市场预期取自关联前的股票统计，板块预期取自目录，禁止从已写结果反推。只扫当日结果，不重复关联股票、成分和行情。公式和顺序由 §8 独立预期验证。检查失败保留文件及失败事实，停止下游。历史写后验收和无作业登记也须通过相同的检查函数。

**可解释性。** 资产说明写清两类板块、双排名、真实成分日期和已批准分类。作业说明写清只新增当日结果及恢复入口。传感器说明写清最早缺口、四项依赖和默认停止。物化和检查用公共元数据构造器记录日期、路径、行数、输入版本、配置、N/F、两组行数与入榜数、各项异常计数。错误先显示日期、资产、期望与实际、下一步和首个可复核代码，详细信息在同次运行。样本合计沿用 `DC_BOARD_FAILURE_SAMPLE_LIMIT=20`，只存必要代码及原因。成分中重复出现的未知股票按板块统计，市场未知股数另算，不对板块计数求和。日志记录读取、汇总、校验、提升、读回、每月累计完成数与耗时，不逐股刷屏。

## 5. 日更和每日审计

### 5.1 触发

1. `FIRST_DAY` 未设或未到直接跳过。使用上海时区、[开市日选择](../../orchestrator/src/orchestrator/defs/asset_guards/bounded_continuity.py) `load_expected_trade_date_window`，传 `min_trade_date=FIRST_DAY` 和现有十日窗口。仅当天遵守东财现有 `DC_BOARD_CURRENT_DAY_REFERENCE_NOT_BEFORE`（21:15）作为最早应交付候选的筛选条件，**不把时间当作齐备**。更早日期不受此条件限制，休市不生成当天分区，仍能处理上个开市日迟到。沿用东财日更评估最短间隔 600 秒。上线窗口和首日不在本次写死。
2. 先批查股票分区，再按窗口一次请求 Gold 最新物化及绑定检查。按交易日升序检查。最早缺分区等注册，最早已有物化但无检查或检查失败时给出处理提示，不重提、不越过。窗口内全齐直接结束。已知未解缺口滑出窗口，提示专项恢复，禁止扩大日常窗口深扫。长期停机无法从十天内判断全历史，恢复前另做集合差异。
3. 只为最早尚无物化的 D 先查该作业同日运行（按分区标签取最新一条），已有运行先返回运行编号并核对进度或检查点，不自动重提。无运行才查三个东财分区集合和四项输入。用 `load_partition_evidence` 按键和分区一次批读，使用目录声明的检查名。按绑定物化取最新完成的检查，按原有证据规则识别旧的空检查分区。`require_unambiguous_checks=True` 检出的跨物化冲突停下核对。缺输入等待原作业，失败提示查看原检查。
4. 符合要求才用 `build_asset_update_run_key(subject=资产键, unit_id=D)` 和 `build_run_request(partition_key=D, …)` 提交一次。`build_sensor_cursor` 只留评估时间、决策、目标日、数量、阻断对象、原因和下一步。判断来自当前登记、物化和检查，不以游标代替成功事实。调度期间不写文件、不拉源、不扫成分。
5. 本项涉及四种交易日分区集合。声明依赖时保留四条资产边，按相同日期键映射，不从股票分区推断东财分区已登记。在隔离环境显式验证各上游依赖落到 D。日报以作业实读的 `input_publications` 判定，不凭相近时间推断。

### 5.2 交付、修订与每日审计

- [`registry.py`](../../orchestrator/src/orchestrator/defs/daily_data_audit/registry.py) 与日更共用 `FIRST_DAY`，未配置、首日前和休市日无需交付。其余日按 `_new_daily_deadline` 在次日 00:00 考核 D。历史登记不扩大日报应交付范围。`summary.py` 区分已更新、未交付、待核验和确认齐备，沿用原日报结构。只要有当日发布就按现行规则记录更新情况，不能据此直接置为齐备。
- 在 `DEPENDENT_INPUTS` 内把四项直接输入列在各自依赖之后，特别是 `silver_dc_daily` 和 `gold_stock_limit_streak` 后。`apply_dependent_evidence` 对本资产按实际记录的四个物化编号核对，不能只沿用通用指针或只比较时间。`summary._row` 先置齐备待核验，不能登记为仅凭自身检查即齐备的资产，否则依赖核对会被跳过。须有自身绑定检查通过、四项同日同版输入通过且对应日报已齐备。把直接输入编号写入原 `version.inputs`。分类使用本次物化的固定版本，不能要求历史当日日报已经有 v3。警告写入既有说明、样本和检查证据，保留成分复查栏目原义。
- 普通增量沿用 `expand_dependent_changes`、`dependent_read_keys`。板块标准集确认走 `_refresh_board_summary → refresh_board_dependents → apply_dependent_evidence`。只刷新已发布的关联项。确认路径不额外重算天梯，消费其已核实的行并核对本次读取的物化编号。天梯自身变更仍走其原有含前日的普通复核。成分复查单独刷新只改其栏目。相关[历史问题和修正](dagster-daily-data-audit-low-level-design-v1.md#dc-board-dependent-result)说明了为什么必须验证两条汇总路径。
- 输入未齐时指出哪项未到。上游重发、与保存的编号不符时标出资产及旧新编号，不把旧结果视为新版齐备。同一物化仅补正确的检查无需重算排名。以现有刷新覆盖的业务日为限，较早历史修订另按影响日核对。单日本身没有前日排名依赖。如天梯修正导致多日重新发布，逐个评估实际换版日期。绝不由日报直接发起回源或重写。

<a id="budget"></a>
## 6. 性能测算与停止条件

### 6.1 规模依据

2026-12-20 只读核对。文件字节为文件系统大小，不等于实际读盘量。以下区分样本、推算和拟实施的读取次数，未运行新作业。

| 观察范围 | 当前依据及预算 |
| --- | --- |
| 日常 | 12 月 14 至 18 日每天一组四份文件，合计 670,936 至 671,771 字节。每天目录及行情各 1,102 至 1,103 行，成分 111,289 至 111,724 行，股票状态 5,582 至 5,583 行。另有交易日历 92,061 字节用于选日。冷启动分类加载含概念 CSV 20,797、行业 CSV 35,365、行业原图校验 531,517 字节，合计 587,679 字节，传感器不加载 |
| 12 月 18 日逐项 | 输入 1,102 + 111,294 + 1,102 + 5,583 = 119,081 行。股票去掉 5 条全日停牌，N=5,578、F=57。目录剔除 31 个地域、31 个一级、336 个三级、125 个风格和 18 个特殊，余 433 + 128 = 561 行。219 个概念、35 个二级行业有两项名次。其余 307 行均须保留。按该日数据仅在 561 行内做两种排序 |
| 历史量级 | 沪市日历 2026-05-27 至 12-18 共 141 日，按自然月分别为 3、21、23、21、21、17、21、14 日。按路径取属性，564 份业务文件合计 87,280,110 字节，最大月合计 13,859,184 字节。首日四份为 593,564 字节。未在本步全范围读明细 |
| 结果行数 | 依据[前 136 日审计](dagster-stock-limit-assets-design.md#18-m112-历史板块成分与分类审计)、三日仅修订成员关系、分类变化和最近五日核对，预计 `55,162 + 17,408 + 5 × 561 = 75,375` 行、141 份。假设每日不超过当前两类名单，月示例 `23 × 561 = 12,903` 行，全年 K 个开市日为 `K × 561` 行和 K 份。均为估算，不以此代替预演逐日清单 |
| 结果空间 | 以 4 字节日期、11 个 4 字节整数、两个 DOUBLE、一个 BIGINT、三个按 1 字节计的布尔值，以及样本代码 9、12 月 14 至 18 日全目录名称最长 30、分组最长 12 个 UTF-8 字节估算，约 `4+44+16+8+3+9+30+12=126` 字节/行。日约 70,686、23 日约 1,625,778、该历史范围约 9,497,250 字节，全年按 K 日乘单日量级。仅为列值体积，未计字符串索引、空值位图、压缩、页头、检查点。正式申请须用 M11.5 实测文件均值、最大值与检查点大小重估。每次提升同一文件，不会额外复制一份全历史 |
| 计算资源 | 复用默认配置的 4 线程、16GB 连接内存上限、现有 `/Volumes/datasource/.goldenshare_duckdb_tmp`，`existing_no_spill` 设可溢写空间为零。一个连接同时处理一个交易日的关系和汇总，处理完释放当日表。历史事件按月取证，不把各月成分积在内存。Tushare 请求、枚举拆分、分页、Prod SQL、额外下载和相关配额占用均为零 |

### 6.2 日更的读取次数

| 阶段 | 最大计划工作量与依据 |
| --- | --- |
| 传感器 | 首日未配置零读取。否则一个日历文件、一条业务 SQL、一个只读连接。现有日历函数查首日至评估日的开市日后取末十个，不能把十天当成物理扫描十行。查询股票分区集合一次，缺日期时再按三个独立东财集合各查一次。物化、检查分别按一批十日输出和一批单日四输入查询，最多 4 条事件 SQL。每个资产分区只取最新一份物化及每个检查名最近一条结论，全齐时最多各 10 条。执行第二批须至少缺一日输出，因此两批最多各反序列化 9 + 4 = 13 条。运行按作业及日期查一次 `limit=1`。共至多 4 次分区调用、2 次批读、1 次运行查询，提交 0 或 1 个请求。窗口全齐省去输入批、三次东财登记查询与运行查询。只读日历，不读四项业务文件或排名结果 |
| 计算和发布 | 单个连接。计划 4 条业务建表 SQL（股票、目录带行情、选中关系、汇总名次），1 次取汇总证据，1 次 COPY。候选与提升后各一次物理 schema 读取、一次聚合校验，共 10 次业务 SQL。关系表入内存后可复用。检查执行计划，四个输入各出现一次业务文件扫描。候选核验和目标读回只扫本日结果。计算期间不为同一输入另做全文件哈希。候选和目标摘要各读一次相应结果文件。生产开始时批查一次四输入，最多 2 条证据 SQL。提升前只核对文件版本，事件由独立检查复核。分区登记按四集合各查一次。日更运行状态按开始、提升前各查一次取消。连接初始化和文件属性单列计时 |
| 生产检查 | 独立连接，批查四项输入及本资产一批，最多 2 条证据 SQL、5 份物化和 5 条检查。一次目标 schema 与一次文件聚合核对。上游只核对版本，不重复查询业务数据。日更正常路径只写一次候选，正式结果额外独立读回和检查各一次 |
| 每日审计 | 初次整份日报沿用原批次，新增一个资产和一个检查，四项输入已在原日报中。单独刷新本项最多在原证据批次加入该日五个键。天梯触发前日核对时沿用现有一批最多两条 SQL，不为本项另查前日成分。日报不重新计算排名 |
| 失败恢复和终验 | 未产生合法候选最多重做一个日期的计算发布。已验收的候选在续跑时与目标各读一次，仍须做正式检查。已提升先核对目标和事件。每次独立样本终验再读该日四份输入和一份结果，核对一次，不并入常规生产检查 |

SQL 数为面向业务的设计预算，不含公共连接参数核验与清除当日临时表。实际计数、文件扫描、DuckDB 峰值、最慢查询、解释器峰值、取消检查次数均随 M11.5、M11.6 验收。单次耗时按日期选择、事件读取、配置加载、计算、写入、读回及检查分段相加，排队另计。[天梯隔离记录 §5](dagster-stock-limit-streak-low-level-design-v1.md)可供选择测量项，不能将其速度用于本统计。目前没有新作业秒数实测。日更从上游最后通过到下一轮评估再启动，600 秒仅是最短评估间隔。首样本测出各段时间后用逐日测量总和或分组均值乘各组天数估算历史时长，续跑和复验另计。

**停止扩大范围的条件。** 发现重复读成分、按板块发查询、无界查事件、引入外部请求、超过上述访问预算、需要溢写、磁盘不能容纳预计正式文件加在途候选及检查点、无法解释的版本或计数差异，先核实再修订设计。数量预算用于评审和实测，不给正式作业增加与样本规模绑定的异常分支、额外定时器或重试循环。

## 7. 历史和上线

### 7.1 M11.7 文件

1. **预演。** 起点固定。正式结束日待批准，按日历与现有登记集合对齐。按月取得四项最新发布及绑定检查，核实分区、文件、物理列、日期、版本和预期板块集合，列出现有目标、可续办、缺口与冲突。只读命令与执行命令分开。按获准清单固定日期、四输入编号与文件版本、规则及配置摘要、日行数和目标位置，不能由执行端自行扩大。文件错版、真实失败或缺物化不进入缺检查处理。
2. **仅处理确知的历史缺检查。** [原专项 §19](dagster-dc-board-data-onboarding-low-level-design.md#dc-history-review-accepted)中 5 月 27 日至 7 月 21 日三项各 39 份，合计 3,649,616 行、20,299,483 字节。核对仍为对应物化、没有相反结果或错绑。用[原质量合同](../../orchestrator/src/orchestrator/defs/asset_guards/dc_board_silver_quality.py)及[批量文件核验](../../orchestrator/src/orchestrator/defs/asset_guards/dc_board_silver_lake_readiness.py)复核每份列、日期、行数、非空业务键、唯一性、身份、数值、板块关系与行情覆盖。逐文件核对实际物理列，不能只看多文件合并后的首份 schema。该范围上次无目录缺行情，先做同月按日期的代码差集。若出现新缺口，先定位再评估所需历史读取，不自动扩到全部行情历史。保留复核版本、规则、日期、摘要、预期与实际行数和原检查缺失原因。没有早期摘要时只能确认当前文件通过。不得给上游补登记或把例外用于新日更。
3. **生成。** 先单独处理 5 月 27 日，独立读回后按月继续（首月排除已完成首日）。每月批取元数据、按日执行同一计算和发布，持久化逐文件检查点。输入校验结果仅在版本未变时复用。按日期及每月结束报告成功、跳过、失败、剩余和耗时。批前、每日前、提升前检查取消。中断后按原计划复核已写文件，不重算已通过日期。版本变化先列差异。无历史成分回源，无前序日计算依赖。
4. **终验。** 独立进程按月比对交易日、文件、检查点集合和输入版本，汇总行数、主键、空值、分组、排名及异常计数，按 §8 另做样本对照。出错停在文件阶段，不登记。不能由“文件存在”推断可以登记。

### 7.2 M11.8 事件与 M11.9 日更交接

复用[天梯登记的分步做法](../../orchestrator/src/orchestrator/defs/bootstrap/stock_limit_streak_history_events.py)，不继承前一天梯状态要求。按月核对已登记的 `cn_a_stock_trade_days`，已核范围新增动态分区 **0 个**。共享分区缺失交回原登记流程。若以 12 月 18 日结束且目标全新，计划 141 次无作业物化、141 次通过检查，历史不运行 141 个日更作业。

- 分开批准只读预演、首日、余下各月及独立终验。预演按月比对文件、版本、既有物化、绑定检查及无运行编号检查位置的占用。只为当前同版且按 §4 核验通过的结果登记。首日读回无误后，余下 140 日按月办理。
- 先报告物化，读回真实存储编号后才可绑定检查。无需推断未来编号。已有同版物化且事件与检查执行记录均无对应检查时才补其检查，已经齐备直接跳过。错绑、失败、响应不明或检查位置被占用先停，核对事件和执行记录再续办。误记保留原事件，单独设计更正，不直接删除。日更不使用此入口。 参照[补记工具](../../orchestrator/src/orchestrator/defs/bootstrap/dc_board_check_reconciliation.py)的 `_check_recording`，核对本批检查事件和检查执行记录。若已经有检查事件但检查执行记录尚不存在，必须停下核查，禁止再次报告。
- 终验按月比较文件、分区、物化、成功检查四个日期集合，读取事件的资产、日期和目标编号。首日、末日、缺检查边界、修订样本做定点 readiness 核验，不做 141 次逐分区事件深查。再次只读预演须为零待办。
- 上线前按实际结束日补齐历史尾段，选下一个开市日为 `FIRST_DAY`，确认前后没有空档或重复。完成隔离回归后另行批准重载、启用本传感器及核验。首两个开市日各见一次有效交付、日更检查和次日同版日报。异常时暂停本传感器，保留文件和事件，不影响上游。

### 7.3 历史阶段的增量成本

以 141 日、8 个自然月为例。用 I 表示四项文件合计 87,280,110 字节，G 表示实测结果总字节数。按文件集合估算，重复读取按轮列出。检查点、日志、文件头及日历另计。尚未批准全范围读取。

| 动作 | 预期访问和量级 |
| --- | --- |
| 文件预演 | 每月一次四输入及目标事件批读，8 批最多 16 条物化与检查 SQL，登记按四集合每月各查一次。同批检查目标冲突。至多一轮 I 的输入集合。早期三项单独复核见下行 |
| 39 日复核 | 涉及 5、6、7 月。三类每月各一次[批量核验](../../orchestrator/src/orchestrator/defs/asset_guards/dc_board_silver_lake_readiness.py)，合并 schema、分日行数、质量聚合共 `3 × 3 × 3 = 27` 条。按现有实现，成分差集、行情缺码和覆盖计数在无缺口时各 39 条。另按月预查是否有缺码 3 条、按月用 `parquet_schema` 按文件名核实物理列 3 条，共 `27 + 3 × 39 + 3 + 3 = 150` 条业务 SQL。仅用于一次性离线复核 |
| 写入及文件终验 | 生成最多一轮 I、141 份候选、各一次候选和目标核验。独立终验至多 I + G，按月核对当日预期。历史使用独立批量取证，不循环调用 §6.2 日更查询。每月生成前后各批查一次四输入及目标的事件，首日拆出后 9 批 × 2 轮 × 2 条，至多 36 条 SQL。每日前后按清单核文件版本。终验按 8 个月各查一批，最多 16 条。按日写入及读回按 `141 × 10` 条业务 SQL 测算，另计写后检查 `141 × 2` 条（schema、聚合）。终验按月汇总，逐日额外查询仅限具名样本 |
| 事件预演、登记、终验 | 每轮按月核验列与检查事实（每月按文件名查 schema 一次、按日期聚合一次，登记拆出首日为 9 批），另按文件摘要核验一轮。每轮涉及的输出文件累计体积为 2G（schema 只计元数据）和逐日检查点，核对输入版本与已有复核依据，文件变化停下。五项的最新物化及其绑定检查合计两条、`occupied_runless_checks` 一条、检查事件与执行记录对账一条，每批 4 条查询，预演与终验各 `8 × 4` 条。登记首日拆出共 9 批，批前批后各查一次 `9 × 2 × 4` 条，另最多 141 次精准读回新物化编号、282 次事件写入。分区集合另按四个集合每批各查一次。框架内部存储往返与上述业务调用分别测量 |
| 中断及扩大范围 | 单日未完成最多另算该日四文件及候选，再按 §6.2 验收。按月续办时多核对当月已完成目标、检查点和相应来源，最多一个月 23 日、92 个输入文件和 23 个输出文件。若审批要求整段再验，每多一轮文件终验另计 I + G 和检查点，事件终验另计 2G 及检查点。尾段按新增 K 日增加 4K 个输入、K 份结果、K 次物化及 K 次检查，先重新测算并授权 |

39 日三项文件分别为列表 2,013,605、成分 16,002,163、行情 2,283,715 字节。按每次 SQL 涉及的文件集合计，行数及质量两轮为 `2 × 20,299,483`，成分与列表关系一轮 18,015,768，行情与列表三轮（预查、缺码、覆盖计数）为 `3 × 4,297,320`，合计 71,506,694 字节，另有 schema 元数据及按需的摘要读取。这是无缺口时累计涉及的文件体积，不是实际 I/O，也不能与首轮已经包含的读取重复计量。复核结果只随原计划的未变版本复用。若另起一轮完整复核，须另计本项。

M11.7、M11.8 正式操作前在本节补上实际截止日、分批清单、执行入口及完整命令、磁盘与时长实测、取消和恢复演练、实际 SQL 计数、申请读取轮次与操作授权。此表不是可运行的发布清单。

## 8. 回归与验收

### 8.1 已有真实依据

设计核验用公共只读连接和物理列，取下列 8 日的四份上游及仓库已批准配置。另核 12 月 14 至 18 日规模和生产证据。表中“有名次”按两组 f>0 的板块相加，一个板块只计一次。数据不是正式 Gold 发布记录。

| 2026 年开市日 | N / F | 应输出 / 有名次 | 独立核对重点 |
| --- | ---: | ---: | --- |
| 05-27 | 5,506 / 61 | 527 / 240 | 399 个概念，128 个行业。首日没有三项历史检查，不能以今日 433 个概念补齐 |
| 10-15 | 5,565 / 36 | 528 / 165 | 大数据 244 家交易、0 家封板，领涨股缺席 |
| 10-20 | 5,568 / 56 | 528 / 251 | 无人机 183 只成分、182 家交易、0 家封板，领涨股缺席。修订后毫米波概念 56 家交易、1 家封板，分子 2,432 |
| 11-12 | 5,573 / 37 | 561 / 171 | 23 个缺报价。福建自贸区 n=126、f=3、分子 12,057，民营医院 n=43、f=2、分子 9,555，超额名次 12、19 |
| 11-13 | 5,571 / 38 | 561 / 185 | 修订后的汽车电子 332 只成分、332 家交易、3 家封板，分子 4,097，家数第 35、超额第 67 |
| 11-26 | 5,578 / 68 | 561 / 279 | 概念超额前三分子 32,464、31,226、29,694，分别为华为概念、海洋经济、央国企改革。家数名次 3、10、1 |
| 12-16 | 5,576 / 34 | 561 / 202 | 1 只未知。西部大开发 609/4、海南自贸 87/0、农产品加工 26/0，三行各 1 个未知，不把次日名单带回 |
| 12-18 | 5,578 / 57 | 561 / 254 | 海南自贸分子 `13 × 5578 − 88 × 57 = 67498`，央国企改革 `20 × 5578 − 1448 × 57 = 29024`。电力、IT服务Ⅱ均 4 家，日线涨跌幅 +1.10% 和 −1.02%，家数榜分列一二 |

12 月 17、18 日列表均先于成分和行情提交并通过，两天三项各自仅一次自动运行。此前 [M11.3.1](dagster-dc-board-data-onboarding-plan.md) 的晚到反例仍是隔离证据。这两次没有重现晚到，不能据此证明线上等候分支已经运行。12 月 14 至 17 日旧日报仍有行情“待核验”，本轮核对两层行情所指列表版本和标准层所指原始层物化一致。12 月 18 日经已批准的日报刷新后四项齐备。[每日审计 §31.7](dagster-daily-data-audit-low-level-design-v1.md) 另已确认 12 月 18 日映射保留当时 v2 的 567/576，后续 v3 补齐 9 个代码。这个后续标记不能替代排名版本。M11.4 没有刷新日报。

### 8.2 拟实施的独立验证

| 阶段与测试位置 | 正向样本和反例 | 判定依据 |
| --- | --- | --- |
| M11.5 · `tests/test_dc_board_strength.py` | N=10、F=2。甲 n=8、f=2。乙 n=2、f=1。丙 n=7、f=1。允许交叉成分。另用同一市场的丁 n=3、f=1 与甲均得 4，甲优先。再造同分同涨幅、同分缺价、无名次、F=0、无交易股、市场全停牌 | 超额分子依次 4、6、−4。家数榜甲第一，超额榜乙、甲、丙。零封板空名次。N=0 不能算。分子相同而 f 不同先比 f，NULL 和零严格区分 |
| M11.5 · 同一测试模块 | 多概念、双行业、无行业、ST、全停、炸板、未知、冲突、代码未匹配。目录有板块但成分为空、全部成分停牌或全部未匹配。风格、特殊和未映射。新增及改名。行情同代码不同类别、合法缺行、错误日期、错误类型、重复主键 | 按 §2 真实生产者列型造小样本，单独写死预期主键、计数和结果。已知上游非法数据在原合同检查或历史复核处拒绝，不在计算内重复实现上游清洗。无成分与停牌全部匹配应可区分 |
| M11.5 · 单日文件和性能 | 已获准范围的日期按 §8.1 独立对照。另注入写前取消、候选主键丢失、原子提升后中断、目标错版、检查点重放。记录单日执行计划、峰值、字节数和各段时间 | 结果双向差集为空，合法空排名仍有文件。结构或键不符的候选不覆盖，业务检查失败不交付，恢复文件版本不变。日更不读前后交易日、股票日线或外部接口 |
| M11.6 · `tests/test_dc_board_strength_dg.py` | 参照[天梯真实隔离作业](../../orchestrator/tests/test_stock_limit_streak.py)，从正式定义发现入口解析资产与检查，在临时实例注册四个集合、按日期运行完整资产作业。覆盖首日未设、十日齐备、同日缺分区、等待后恢复、跨周末、检查晚到或错绑、已有失败运行、无重复提交 | 断言定义对象、作业选集、分区键、`AssetCheckEvaluation.partition`、`asset_check_executions.partition`、目标物化编号与输入编号。隔离计数核对 §6 的空闲和可提交路径。替代事件不能证明正式数据库时延 |
| M11.6 · 每日审计与治理 | 初次、普通增量、板块确认、仅刷新成分复查、上游重发、后来补同版检查、历史日前置排除、规则版本变更 | 增加名次不连续、零封板误上榜和计数不符的真实文件反例，断言正式检查失败。旧版结果不能因上游新版通过而变齐备。异常摘要保留，无关行和通知规则不变。补[日报测试](../../orchestrator/tests/test_daily_data_audit_evidence.py)、资产目录、`test_asset_check_incremental_governance.py` 和 `test_run_contract_static_gates.py`，既有失败独立列明 |
| M11.7–8 · `tests/test_dc_board_strength_history.py` | 7 月 21、22 日缺检查与正常日期边界、错版、其他日期无检查、失败未补、同版复核已通过、登记中断和占位、取消续跑 | 仅限批准的缺记录清单。按[历史复核反例](../../orchestrator/tests/test_dc_board_check_reconciliation.py)和[天梯登记](../../orchestrator/tests/test_stock_limit_streak_history.py)验证，零重复事件，不改上游和旧日报 |

所有测试在隔离环境运行，输入、日志和临时结果位于 `/private/tmp` 任务目录。使用已经安装的 orchestrator 项目解释器，不自动同步依赖。不调用正式作业做测试。真实有界样本核验与测试分开记录。M11.5 的单日文件和计算测试通过后，才进入 DG 接入。日更性能按 §6 区分无业务数据扫描的评估、事件读取、实际文件计算和独立验收。入口、正常路径和中断恢复均需实测。

## 9. M11.4 独立设计审计

2026-12-20，再从来源、发布、消费三条路径复核。结论适用于拟议设计，管理员已通过并批准 M11.5 开发及隔离验证。

- **计算依据。** 另按板块分别统计去重的交易代码和封板代码，直接用当日行业级别取二级行业，对比 v2 名称，8 日有 1,024 个行业日，未出现名称差异。用“同日同组内排在本行之前的板块数加一”逐项核对窗口排序。8 日共 4,388 行，1,747 行有名次，两列各 1,747 个名次差异均为零。两种算法共用已确认的来源，不能由此证明源站没有漏报个股。10 月 20 日无人机 183 只成分只有 182 家交易，核对目录涨跌家数必须使用成分总数。
- **读取和检查。** 已区分行情检查引用的列表版本与行情自身文件版本。按本机单并发和候选校验规范，取消提升前重复查事件，文件传输和身份在提升前核对，业务计数及名次连续性由正式阻断检查负责。重新核算缺日分支最多返回 13 份物化及 13 条检查。早期文件核验中的单日关系查询仅放在历史阶段。复核了检查事件已写入、检查执行记录缺失时禁止重复报告的处理方式。
- **后续门槛。** 尚无新增实现、计时、正式文件或调度结果。M11.5 先验证计算和发布，再按实测填写 §6。M11.6 需在届时的日报代码上复核依赖刷新与分区绑定。批准这两份文档不会授权历史全范围读取或正式操作。
