# DG 东财概念、风格与特殊板块映射低层设计 v1

**2026-12-19，v3 已正式发布并通过全量验收。** 正式文件中 576 个板块的分类、433 个概念的成分股数和 3,000 条行业标签均与确认结果相符。[隔离验收及既有检查缺项](#concept-v3-isolated) · [正式验收](#concept-v3-accepted) · [正式运行](http://127.0.0.1:3000/runs/401eda0d-9242-42c9-8f8a-b6a401214118)

**2026-12-12，概念行业标签 v2 已正式发布，读回和核心检查通过。** 本设计落实 [映射方案](./dagster-dc-concept-classification-plan-v1.md)。正式文件保留首版 567 个 BK 代码及分类，并为 433 个概念增加两级行业标签。并发与恢复沿用现有 Dagster 串行队列和同版完整作业重跑。 [v1 发布验收](#8-首次正式发布) · [管理员隔离验收](#97-本轮验收与收尾) · [v2 正式发布](#98-正式-v2-切换)

## 1. 现有实现和本阶段改动

已用 CodeGraph `codegraph_explore` 追到三级行业的 CSV 读取、指定日期 `silver_dc_index` 对照、Silver 写入、核心检查和手动作业，并用真实文件核对。当前行业种子使用名称和行业层级补齐代码。新映射在审核时已经按代码对应，运行时使用 `BK` 代码对账。新资产沿用版本化 CSV 和 Silver 单文件快照，候选放到现行规则规定的独立 staging。 [三级行业种子](../../orchestrator/src/orchestrator/seeds/board/eastmoney_dc_industry_hierarchy.py#L12) · [行业写入和校验](../../orchestrator/src/orchestrator/defs/assets/dc_industry_hierarchy.py#L473) · [DG 写湖规则](../../orchestrator/AGENTS.md#L303)

| 实施位置 | 职责 |
| --- | --- |
| `src/orchestrator/seeds/board/eastmoney_dc_concept_classification.cn_a.v1.csv` 和同目录版本定义 | 完整映射、来源证据、参考日期和各版固定校验值。以批准版本号查找，配置接受版本号。 |
| `defs/assets/dc_concept_classification.py`、`defs/io/dc_concept_classification_publication.py` | 读取参考目录、准备并校验映射、生成候选、单文件发布和续跑。 |
| `defs/checks/dc_concept_classification_checks.py`、`defs/jobs/dc_concept_classification.py` | 发布后阻塞检查和唯一手动更新作业。 |
| `defs/paths.py`、`defs/run_contracts/asset_column_schemas.py`、`defs/catalog/lake_assets.py`、`defs/catalog/name_mapping.py` | 正式路径、字段合同、资产目录及中文名称。 |
| `tests/test_dc_concept_classification.py`、相关资产目录治理测试 | 分类和发布验证，包括对照独立的首版固定值。 |

路径相对于 `lake_console/orchestrator/`，表中的 `defs/` 位于 `src/orchestrator/` 下。现有 `silver_dc_index` 只读，参考日期由版本指定。`silver_dc_member`、已有行业层级资产、其生产发布链路和现有 API 均在本阶段写入范围之外。新资产随当前 Definitions 发现方式注册。 [现有 Definitions 入口](../../orchestrator/src/orchestrator/definitions.py#L6) · [现有行业资产登记](../../orchestrator/src/orchestrator/defs/catalog/lake_assets.py#L2634)

## 2. 首版 567 个代码的确定方式

参考文件为 `silver/board/dc_index/trade_date=2026-12-09/part-000.parquet`，相对正式 Lake 根定位。只用物理列 `trade_date`、`idx_type`、`ts_code`、`name`，读取时关闭 Hive 路径列推断。该文件共有 1,094 行，其中行业 496 行、地域 31 行、`idx_type=概念板块` 567 行。首版只接收最后这 567 个唯一代码。

1. 概念截图中的 435 个可见名称对上 433 个代码，风格截图的 121 个名称对上 121 个代码。对照时只归一化空白、括号等展示写法，截断名称经人工确认且前缀唯一才归入。例如「抖音概念(字节…)」对应 `BK0923.DC`，「昨日打二板以…」对应 `BK1645.DC`。CSV 用 DG 参考文件上的完整名称。两条未匹配的截图名称由管理员排除在首版之外。
2. 审核过的 121 个风格代码和 13 个特殊代码见下文。冻结参考目录减去这两组，得到 433 个概念代码，并与概念截图的 433 个匹配代码独立对照。两者须完全一致。发布时 CSV 明列全部 567 行，运行时直接读每行已确认分类。
3. 首版 CSV、版本记录和来源证据随代码保留。来源目录中 concept-1.png 至 concept-5.png 是概念截图，style-1.png 至 style-2.png 是风格截图。管理员对特殊板块的裁定见下表。截图只在制作或复核版本时使用。 [首版 CSV](../../orchestrator/src/orchestrator/seeds/board/eastmoney_dc_concept_classification.cn_a.v1.csv) · [首版版本定义](../../orchestrator/src/orchestrator/seeds/board/eastmoney_dc_concept_classification.py) · [截图原件](../../orchestrator/src/orchestrator/seeds/board/eastmoney_dc_concept_classification.cn_a.v1.source)

### 风格板块 121 个代码

```text
BK0498.DC BK0499.DC BK0500.DC BK0505.DC BK0511.DC BK0520.DC BK0528.DC BK0535.DC BK0536.DC BK0552.DC BK0567.DC BK0568.DC
BK0596.DC BK0600.DC BK0610.DC BK0611.DC BK0612.DC BK0636.DC BK0638.DC BK0685.DC BK0701.DC BK0705.DC BK0707.DC BK0718.DC
BK0742.DC BK0743.DC BK0803.DC BK0804.DC BK0815.DC BK0816.DC BK0817.DC BK0821.DC BK0823.DC BK0867.DC BK0868.DC BK0879.DC
BK0999.DC BK1000.DC BK1001.DC BK1005.DC BK1050.DC BK1051.DC BK1053.DC BK1059.DC BK1112.DC BK1139.DC BK1197.DC BK1630.DC
BK1631.DC BK1632.DC BK1633.DC BK1635.DC BK1636.DC BK1637.DC BK1638.DC BK1639.DC BK1640.DC BK1641.DC BK1642.DC BK1643.DC
BK1644.DC BK1645.DC BK1661.DC BK1662.DC BK1663.DC BK1664.DC BK1665.DC BK1666.DC BK1667.DC BK1668.DC BK1669.DC BK1670.DC
BK1671.DC BK1672.DC BK1673.DC BK1674.DC BK1675.DC BK1676.DC BK1680.DC BK1681.DC BK1682.DC BK1684.DC BK1685.DC BK1686.DC
BK1688.DC BK1689.DC BK1690.DC BK1692.DC BK1693.DC BK1694.DC BK1695.DC BK1696.DC BK1697.DC BK1698.DC BK1699.DC BK1700.DC
BK1710.DC BK1711.DC BK1712.DC BK1713.DC BK1714.DC BK1715.DC BK1716.DC BK1717.DC BK1718.DC BK1719.DC BK1721.DC BK1722.DC
BK1723.DC BK1724.DC BK1725.DC BK1733.DC BK1743.DC BK1749.DC BK1750.DC BK1751.DC BK1752.DC BK1754.DC BK1755.DC BK1756.DC
BK1757.DC
```

### 特殊板块 13 个代码

| BK 代码 | 参考名称 | BK 代码 | 参考名称 |
| --- | --- | --- | --- |
| `BK1687.DC` | 北上重仓 | `BK1730.DC` | 增发募集指数 |
| `BK1705.DC` | 风险提示 | `BK1734.DC` | 减持计划 |
| `BK1709.DC` | 海外业务 | `BK1735.DC` | 股东户数减少 |
| `BK1726.DC` | 定增破发 | `BK1736.DC` | 股东户数增加 |
| `BK1727.DC` | 定增股 | `BK1737.DC` | 回购计划 |
| `BK1728.DC` | 定增预案 | `BK1742.DC` | 控制权变更 |
| `BK1729.DC` | 增发预案指数 | | |

### 可独立复算的首版固定值

SHA-256 按 `ts_code` 升序取记录，UTF-8 编码，无表头，字段以 Tab 分隔，每行末尾一个 LF。名称用参考文件的原值。代码集合只取 `ts_code` 一列。整表内容取 `ts_code`、`name`、`board_type` 三列。物理文件指纹只记录本轮看到的文件字节，不参与同内容重写的判定。

| 核验对象 | 数量 | SHA-256 |
| --- | ---: | --- |
| 参考目录 `ts_code`、`name` | 567 | `90492722ea1375d598c85b37c91b602bf7fd93c2bb0b33740c4a7fa1b0b12d43` |
| 概念代码集合 | 433 | `5624fbf1e99240d8661d8dcb3918a3d92ff4486fc98f9602e9505a65c3f0a05e` |
| 风格代码集合 | 121 | `46d3714112dcde8c0d3bc7dd18a35f65af8373e3ab3024f22f2246815997a3e0` |
| 特殊代码集合 | 13 | `082615962da156a818cf4c6c48f8e6e12f28368e243d40b3697837b0d6ce9c7c` |
| 完整分类内容 | 567 | `f613bb578884ef2ea78647adeb2966a6591f289d5e4f96a42a2a62d12424c8d4` |
| 本轮参考 Parquet 物理文件 | 54,784 字节 | `8b0c12ec68311c3c28a229f09f1f8515889cd08655c6a2dcb46c0235883e1047` |

## 3. 字段、路径与资产合同

Git CSV 使用 UTF-8、LF、`ts_code,name,board_type` 表头，按代码升序，三列必填。同目录版本定义记录 `baseline_version`、前序批准版本、`code_reference_trade_date`、三类计数、参考内容指纹、映射内容指纹和来源。v1 的版本名为 `eastmoney_dc_concept_classification.cn_a.v1`。`baseline_version` 是唯一运行参数，无默认值，仅接受版本定义中已存在的版本。参考日期和分组固定值从所选版本取得。

| Silver 字段 | 类型 | 写入规则，均不可空 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | `BK` 加四位数字和 `.DC` 后缀，来自参考目录，单文件内唯一。 |
| `name` | `VARCHAR` | 参考日东方财富板块正式名称，须和批准 CSV 同代码上的名称一致。 |
| `board_type` | `VARCHAR` | 批准 CSV 中的 `概念板块`、`风格板块` 或 `特殊板块`。 |
| `baseline_version` | `VARCHAR` | 本文件统一使用同一批准版本。 |
| `code_reference_trade_date` | `DATE` | 本文件统一使用该版的目录参考交易日，表示校验依据。 |

| Catalog 事实 | 实施值 |
| --- | --- |
| 数据集与资产 | `dc_concept_classification` / `silver_dc_concept_classification`，中文名「东方财富概念、风格与特殊板块映射」，`board` 组、Silver、基础数据。 |
| 来源 | `SourceSystem.SEED` / `SEED_CONTRACT`，合同 `eastmoney_dc_concept_classification_full_snapshot`。版本化 CSV 是三类取值依据，`silver_dc_index` 是经指定日期的代码和名称依据。Definitions 装载只读取定义。本资产手动读取一个参考日，目录声明走 `code_reference_asset` metadata。 |
| 分区与持久化 | 无分区，单文件，Catalog 登记本资产的 full-file 模型。正式路径 `/Volumes/datasource/data_lake/silver/board/dc_concept_classification/full/part-000.parquet`。 |
| 候选和 checkpoint | `/Volumes/datasource/data_lake_staging/dc_concept_classification/run_id=<run_id>/` 下的候选和 `publication.json`。每次运行使用新目录，旧运行的候选和 checkpoint 留作诊断。 |
| 写入、事件和作业 | `SINGLE_FILE_ATOMIC_REPLACE`、`DAGSTER_RUN_ONLY`。`silver_dc_concept_classification_update_job` 只选择新资产及 `silver_dc_concept_classification_core_check`。只手动执行。 |
| 依赖与消费者 | 复用 `LakeRootResource` 和仓库已有 DuckDB 连接配置，按路径读取一份参考日。下游通过 `ts_code` 和分类版本消费。当前阶段无现成消费者切换，也不写入生产数据库。 |

配置来源是 Dagster 手动作业的单个版本参数和 Git 版本定义。Dagster 的运行配置可见请求版本，物化和检查 metadata 记录实际版本。后续开发验证候选和计划路径均使用现有 `paths.py` 边界，并检查 staging 与目标在同一文件系统。 [Dagster 资产](https://dagster.io/docs/guides/build/assets) · [资产作业](https://dagster.io/docs/guides/build/jobs/asset-jobs)

## 4. 写入前校验、发布和检查

1. **载入批准版本。** 校验 CSV 表头、必填值、代码格式、允许的分类，以及每个代码恰好一行。核对版本定义的计数及分类指纹。通过之前无需创建候选。名称或类别含 Tab、换行符时，固定格式的核验无法无歧义复算，应交由源证据复核。
2. **只读指定交易日。** 对 `silver_dc_index` 核对所需物理列及类型，并读取 `idx_type=概念板块` 的四列。先检查所有入选记录的物理交易日与版本参考日一致。验证代码及参考名称非空、代码唯一。用 `ts_code` 做双向差集，再逐码比较名称。参考内容指纹、入选代码集合和 CSV 行全部对齐才进入发布。记录参考文件身份，读取完成及提升前确认引用文件未被替换。对账只读此一日，整个目录中的行业和地域从分类范围里过滤。
3. **准备候选。** 使用已有的 DuckDB 连接和列式 SQL，将已校验的有限行集一次写为候选 Parquet。读取候选的物理 schema 与五列，核对唯一代码、三类分布、内容摘要及单一版本、单一参考日。此处和正式检查复用同一组文件校验规则。独立的批准 CSV 和固定值提供比对依据。
4. **单文件发布。** 正式写入仅由本资产的完整更新作业经已有 Dagster 队列执行。首次发布允许目标不存在，有前序版本时先核对实际内容等于已批准前序。目标已是本版且内容一致则走复验。其它目标状态停止。发布时原子记录候选字节指纹与旧目标身份，核对同一文件系统和目标身份后执行 `os.replace`，读取正式文件字节指纹并完成 checkpoint。失败保留相关记录和仍存在的候选供诊断。 [同仓 checkpoint 与替换示例](../../orchestrator/src/orchestrator/defs/io/adj_factor_silver_publication.py#L150)
5. **记录此次发布和检查。** 物化记录带版本、参考文件与参考日、读入及输出行数、三类计数、内容指纹和正式文件指纹。核心阻塞检查按本次更新作业的物化记录绑定版本及文件身份，读取正式 Parquet，按同一校验规则核对批准内容。一个参考日、一个目标文件、一条物化和一项核心检查为正常发布范围。通过 `build_materialization_metadata` 和 `build_check_metadata` 记录摘要，差异示例有界。检查失败时保留现场并标为尚未验收，以实际文件和同次运行证据核实后续处置。 [Dagster 阻塞检查](https://dagster.io/docs/guides/test/asset-checks#blocking-downstream-materialization) · [现有三级行业核心检查](../../orchestrator/src/orchestrator/defs/checks/dc_industry_hierarchy_checks.py#L132)

只读核验本机运行实例得到 `runQueuingSupported=true`、`maxConcurrentRuns=1`。唯一正式作业在该队列串行运行，写入入口校验作业名和本次执行包含核心检查。沿用现行队列配置，无额外文件锁。检查以本次 `run_id` 查询当前资产的物化，要求唯一记录并匹配正式文件指纹。只有检查的运行缺少同次物化时明确失败并提示走完整作业。 [Dagster 队列限制](https://dagster.io/docs/guides/operate/managing-concurrency/run-queue-limits) · [仓库并发规范](../../orchestrator/AGENTS.md#L314)

## 5. 版本更新和恢复

| 情况 | 处理方式 |
| --- | --- |
| 东财新增或撤下代码 | 选定新参考交易日，按代码列出新增和撤下。新代码经管理员确认类别后写入新版本 CSV，撤下代码从新版本移除。当前发布版本的老 CSV 保留。 |
| 同代码改名 | 保留代码，核实名称变化和板块身份，更新新版本参考名称。每日业务展示可读取查询日 `silver_dc_index.name`。 |
| 换代码或改类 | 列出旧代码、新代码及依据，核实是否同一板块。以管理员确认的分类录入新版本，按代码追溯差异。新日目录里未收录于当前版本的代码仍为待确认。 |
| 停在发布前 | 用同一批准版本重新提交完整作业。目标仍为合格前序，或首次发布目标仍不存在时，在新运行目录重建候选。原候选和 checkpoint 留作核对失败原因。 |
| 文件已替换，随后退出或检查失败 | 用同一批准版本重新提交完整作业。对实际目标核对 schema、内容、版本及指纹。完整一致时复验现有文件，并在新运行中发出同次物化与阻塞检查。 |
| 重复提交同版或目标冲突 | 相同版本和一致内容走复验。版本或内容与当前批准状态不符时停止。要恢复旧分类内容，经审核后将它作为下一批准版本发布。 |

恢复入口统一为同版完整作业。Dagster 的「从失败处重跑」可能只运行检查，不能建立同次物化证据。checkpoint 原子记录版本、参考内容、候选、发布前后身份和状态。人工诊断结合原记录及实际目标，新运行依据批准输入独立核对实际文件。Git 保留版本化输入，正式 Silver 保存当前快照。参考文件内容变化需先审核。 [Dagster 重跑模式](https://dagster.io/docs/deployment/execution/run-retries#retry-strategy)

## 6. 执行预算和核验记录

| 步骤 | 首版边界及依据 |
| --- | --- |
| 来源和执行范围 | 每次一版 CSV、一个指定目录日期、一个 Silver Parquet。目录物理 1,094 行，分类投影 567 行，应用内分类输入与候选输出各 567 行。按本文约定的 CSV 列和 LF 在内存序列化为 20,452 字节。运行时源站请求、分页、数据库连接和历史日期扫描均为 0。 |
| 正常发布 | 一条 DuckDB 发布连接。参考文件 schema 和指定投影各一次，候选写入一次，候选 schema 和内容各读一次，共 5 条数据 SQL。已有正式版本时增加目标 schema 和内容核验各一次，共 7 条数据 SQL。流式字节指纹读取参考、候选和替换后的文件各一次，更新时另读替换前的文件一次。输出为一个候选、一个正式文件及单文件 checkpoint。 |
| 正式检查和最终验收 | 核心检查用一条连接，正式文件的 schema 和内容各读一次，共 2 条数据 SQL，另核对一次正式文件的字节指纹。最终只读对账用一条连接，分别读取参考和正式文件的 schema 与内容，共 4 条 SQL，另核对正式文件字节指纹。首次完整交付最多 `5 + 2 + 4 = 11` 条数据 SQL，已有文件的更新为 `7 + 2 + 4 = 13` 条。配置自检 SQL 和文件指纹流式读取分别记录。 |
| 恢复开销 | 以一次原尝试、一次完整重试和一次最终验收估计，最多 `2 × (7 + 2) + 4 = 22` 条数据 SQL。两次写入尝试按各 4 次字节指纹读取、两次正式检查按各 1 次、最终验收 1 次估计，共 11 次。实际发布的同版文件若已通过核验，可跳过候选生成和替换。 |
| 内存、溢写及停止条件 | 以一个参考文件和一版有限 CSV 为缓冲范围。DuckDB 使用一线程、禁止磁盘溢写，沿用现有连接的内存设置，临时路径限在本次 staging。每版实际读入量由批准的目录投影和映射行数约束。遇到目录或输出规模与本版不符、跨文件系统或溢写需求时停止发布。 |
| 方案期的参考读取实测 | 正式参考文件实存 54,784 字节。单连接用一线程、不溢写执行三次只读投影和代码排序，耗时 454.71、0.83、0.55 毫秒，包含首次查询初始化差异。Lake 与 staging 根在本机读取到相同设备号，提升前仍须检查实际目录。隔离环境中的候选体积、完整作业和恢复测量见下表。 |

上述对象数量、SQL 和文件数是执行规模预算。实测中的 Parquet 读取次数按包含 Parquet 的 SQL 语句计数，含读取 schema 的语句。这不代表磁盘物理读取次数。 [共享 DuckDB 连接设置](../../orchestrator/src/orchestrator/defs/duckdb_connection.py#L12) · [接入模板 §7A](../templates/dagster-dataset-onboarding-template.html#source-contract-budget) · [性能治理](./dagster-data-pipeline-performance-governance.md)

### 2026-12-10 隔离实测

将 54,784 字节的 12 月 9 日参考 Parquet 复制到临时 Lake，复制前后的参考文件身份按字节指纹核对。由当前仓库的 Definitions 发现并加载资产和作业，在独立 Dagster 实例执行。作业读写仅使用临时 Lake 及临时 staging。读取一份参考日文件，DuckDB 使用一线程且禁止落盘溢写。未发出源站请求。

| 场景 | 耗时（毫秒） | 数据 SQL | Parquet 读取语句 | Parquet 写入 | 字节指纹读取 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 首次完整发布及核心检查 | 45.6 | 7 | 6 | 1 | 4 |
| 候选校验完成后、替换前中断 | 90.7 | 5 | 4 | 1 | 2 |
| 同版完整重跑，在新目录重建候选并替换后中断 | 29.2 | 5 | 4 | 1 | 3 |
| 替换后用同一版本重跑完整作业 | 44.4 | 6 | 6 | 0 | 3 |
| 同一版本再次完整运行 | 43.6 | 6 | 6 | 0 | 3 |
| 独立读回验收 | 10.4 | 4 | 4 | 0 | 1 |

隔离输出 **10,503 字节**，读回 567 个唯一 BK 代码。分类为 433／121／13，三类代码和整表指纹与首版固定值一致。隔离目标 Parquet 的字节指纹为 `7e135ad7874c65dc35938fb211ae1a60fea5b65e2a50e239180c533d7b3bb287`。替换前中断的候选和 checkpoint 留在原运行目录，恢复使用新目录。替换后复验过程中文件 inode 保持一致，核心检查绑定新运行自己的物化记录。每条 DuckDB 连接另执行 2 条设置核验 SQL。实测整个验收进程的峰值常驻内存为 282,476,544 字节，包含 Dagster Definitions 装载、所有运行和读回。耗时和内存是本次隔离实测值。

## 7. 评审与验收矩阵

| 约束 | 正向对账 | 反例与预期 |
| --- | --- | --- |
| 固定参考日期与字段类型 | 用本轮真实目录的投影、日期、路径和指纹锚定夹具。测试独立断言参考字段及固定值。 | 错文件、错物理交易日、缺列、错类型、空代码、空名称，候选或发布前核对失败。 |
| 一个代码一类，首版完整覆盖 | 独立对照本节前的三组代码摘要和整表摘要。用 `人形机器人`、`反内卷概念`、`回购计划` 分别核对三类。 | 缺少代码、额外代码、同码两行、同码异名、非法类别、交换两项类别使总数保持一致，面向实际候选的校验均拒绝。 |
| 完整候选及原子发布 | 隔离读取批准输入、写独立 staging、读回候选和正式目标，一次完整替换。 | 候选损坏、目标身份变化、文件系统不同，替换前停止。保留原正式文件和异常证据。 |
| 可恢复和可幂等复验 | 发布前中断、替换后退出或检查失败后，提交同一版本完整作业，分别核对重建与复验表现。 | 目标内容不符、旧版试图覆盖后续版本、重跑时参考内容漂移，停止且保留现有文件。 |
| 同次物化绑定和单一作业 | 只注册目标作业、资产和对应检查，检查绑定实际文件的版本与指纹。 | 只重跑检查、使用其它运行的物化、目标被换版，均不能通过；验证其它作业入口拒绝发布。 |
| 下一版可自然变化 | 隔离样本覆盖新增、撤下、同代码改名、经确认的改类，以及改变三类计数的合法版本。 | 未经确认的新增项缺少映射时拒绝发布该不完整版本。继续沿用首版计数导致误拦，测试应能抓到。 |
| 实际发布验收 | 获准后从正式目标只读回 567 行，复核 433／121／13、三组和整表指纹、参考日、物化和同次核心检查。 | 只看到文件或行数齐全、检查未绑定该版文件、既有数据发生写入，均不可作为验收通过。 |

代码级隔离验证覆盖批准版本、参考目录、候选拒绝、物化记录绑定及下一版正常变化。包含只运行发布步骤、只运行核心检查及使用其它作业发起写入的反向测试。隔离验收期间，正式 DG 目标尚未生成。首次正式发布及验收见第 8 节。 [隔离测试](../../orchestrator/tests/test_dc_concept_classification.py)

本次映射和相关治理测试有 39 项通过。另行运行全局静态测试并与变更前的 Git HEAD 对照，确认现有板块以外的六项静态检查失败及一项检查目录对账失败在变更前均已存在。停牌确认的定义测试需要专用隔离运行器，未计入本次结果。

## 8. 首次正式发布

本次仅发布 `eastmoney_dc_concept_classification.cn_a.v1`。工作目录为 `/Users/congming/github/goldenshare/lake_console/orchestrator`，目标实例为 `DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`，复用其在 `127.0.0.1:3000` 监听的 GraphQL 入口。执行前核对到队列启用且一次最多执行一个作业，当前无活动作业或同名历史运行。正式资产尚未加载。Lake 和 staging 同设备，正式目标尚不存在，12 月 9 日参考文件的字节指纹与首版记录一致。

仓库代码位置 `orchestrator` 只重载一次，使其发现已验收的资产、检查和作业。重载后先确认 AssetNode、唯一阻塞检查和版本配置有效，再提交完整作业。读取范围限于批准的 CSV、指定日的东方财富板块分类 Parquet 和发布证据。写入范围限于临时运行材料、本资产在正式 staging 中的运行目录、单个正式 Silver Parquet 和对应 Dagster 运行记录。重载刷新该代码位置的定义。失败按第 5 节诊断，重试使用同一版本完整作业。回包未确认时先查该作业的运行记录，避免重复提交。融资排名另行讨论。

实际控制命令如下。各请求文件仅保存在本次临时目录，验收后移除。

```bash
cd /Users/congming/github/goldenshare/lake_console/orchestrator
curl --fail-with-body -sS --connect-timeout 3 --max-time 30 http://127.0.0.1:3000/graphql -H 'Content-Type: application/json' --data-binary @/private/tmp/dg-concept-v1.I6gmM860/reload.json
curl --fail-with-body -sS --connect-timeout 3 --max-time 30 http://127.0.0.1:3000/graphql -H 'Content-Type: application/json' --data-binary @/private/tmp/dg-concept-v1.I6gmM860/prelaunch.json
curl --fail-with-body -sS --connect-timeout 3 --max-time 30 http://127.0.0.1:3000/graphql -H 'Content-Type: application/json' --data-binary @/private/tmp/dg-concept-v1.I6gmM860/launch.json
```

提交参数为 `orchestrator / __repository__ / silver_dc_concept_classification_update_job`，`mode=default`，配置为 `ops.silver_dc_concept_classification.config.baseline_version=eastmoney_dc_concept_classification.cn_a.v1`。按返回的 run ID 只读核对作业状态和同次物化、检查记录。独立读回正式文件和一份参考日文件，核对 567 个唯一代码、三类计数和各组内容指纹。检查通过、指向该次物化且记录的文件指纹与读回一致，才算正式验收完成。

2026-12-10，北京时间。代码位置重载成功，正式作业配置校验通过，Dagster 确认已提交发布资产与核心检查两个步骤。运行 `b394a5d4-3ef6-4cd9-a886-e0ed165d0e62` 停在 `QUEUED`，尚无物化、核心检查或本次正式输出文件。队列后台的最后心跳是当天 03:39:45，进程仍存在但健康状态异常。当前有 123 个启用的传感器和 6 个启用的定时任务，恢复后台运行会影响这些任务的调度。保留已提交运行，等待管理员决定是否恢复，恢复后查询同一次运行。 [正式运行](http://127.0.0.1:3000/runs/b394a5d4-3ef6-4cd9-a886-e0ed165d0e62)

### 2026-12-11 正式验收结果

正式 DG 恢复后，原作业于北京时间 **2026-12-10 23:07:12** 成功结束。队列仍为一次只运行一个作业。同一作业仅有这一次运行。 [正式运行](http://127.0.0.1:3000/runs/b394a5d4-3ef6-4cd9-a886-e0ed165d0e62)

| 核验项 | 正式结果 |
| --- | --- |
| 版本及参考日 | `eastmoney_dc_concept_classification.cn_a.v1`，`2026-12-09`。参考文件的字节指纹与发布前一致。 |
| 正式文件 | `silver/board/dc_concept_classification/full/part-000.parquet`，10,503 字节。读回 567 行、567 个唯一 BK 代码，代码、名称、分类逐行匹配批准 CSV，参考目录代码及名称集合完全一致。 |
| 三类及整表 | 概念板块 433、风格板块 121、特殊板块 13。三组代码及整表指纹都与第 2 节的值一致。 |
| 本次核心检查 | `silver_dc_concept_classification_core_check` 通过，核对 567 行。检查指向同次运行的唯一物化记录 `8648396`，与资产页的最新物化检查一致。 |
| 文件与发布回执 | 本次物化、核心检查、运行目录中的 `publication.json` 与独立读回给出的目标文件 SHA-256 均为 `7e135ad7874c65dc35938fb211ae1a60fea5b65e2a50e239180c533d7b3bb287`，发布回执状态为 `published`。 |

## 9. 概念行业标签升版

### 9.1 目标和文件合同

`eastmoney_dc_concept_classification.cn_a.v2` 复用 `silver_dc_concept_classification` 的资产、完整更新作业和正式路径。以已发布 v1 为前序，保留原 567 个 BK 代码、参考名称和三类归属。一行一个板块，原五列名称、顺序及含义沿用第 3 节。`baseline_version` 写本次 v2，`code_reference_trade_date` 仍为 `2026-12-09`。在原五列之后依次追加四列。 [升版方案](./dagster-dc-concept-classification-plan-v1.md#5-概念行业标签扩展评估)

| 新增物理字段 | 类型 | 值与边界 |
| --- | --- | --- |
| `industry_tag_reference_trade_date` | `DATE` | 统一为 `2026-12-10`，仅概念行有值。表示测算成分日期。 |
| `industry_tag_member_stock_count` | `INTEGER` | 去重后的当日沪深 A 股成分总数，包括未匹配到行业的成分股。两级占比共用此分母。v2 的 433 行均为正整数。 |
| `industry_level_2_tags` | 下列结构的数组 | 达标二级行业及明确标识的补充参考；v2 的 433 个概念均有至少一项。 |
| `industry_level_3_tags` | 下列结构的数组 | 仅包含达标三级行业。33 个无达标行业的概念返回 `[]`。 |

两类标签数组均为 `STRUCT(industry_ts_code VARCHAR, industry_name VARCHAR, member_stock_count INTEGER, member_share_percent DECIMAL(5,2), is_reference BOOLEAN)[]`。同一列表行业代码唯一，以成分股数降序、BK 代码升序排列。四个新增字段在 121 个风格和 13 个特殊板块行均为 `NULL`。因此 `[]` 表示已评价但没有标签，`NULL` 表示行业标签不适用。显示占比为百分数，例如 `58.06` 表示 58.06%。 [行业层级合同](./dagster-dc-industry-hierarchy-low-level-design.md#42-输出字段)

### 9.2 实现影响

| 位置 | 拟调整事项 |
| --- | --- |
| `orchestrator/seeds/board/eastmoney_dc_concept_classification.py` 及同目录版本文件 | 注册 v2 的前序、两个日期、行业层级版本、规则、两份标签输入、固定计数及摘要。归类沿用原 v1 分类 CSV 的 BK、名称及分类。v1 的登记继续用于核验前序。 |
| `defs/run_contracts/asset_column_schemas.py`、`defs/catalog/lake_assets.py` | 登记 v2 九列合同、手动发布、输入文件范围与校验费用。迁移中仅用 v1 五列合同校验批准的前序文件，当前对外列采用 v2。 |
| `defs/io/dc_concept_classification_publication.py` | 按批准的版本选择校验合同，显式投影版本列、核对九列候选和嵌套内容。先校验前序，再继续准备、替换、读回和同版复验。 |
| `defs/assets/dc_concept_classification.py`、`defs/checks/dc_concept_classification_checks.py` | 当前资产与阻塞检查读取同一版批准输入。更新本次物化和检查记录，明确配置版本、读回版本、实际列及标签统计。继续绑定同次物化和目标文件指纹。 |
| `tests/test_dc_concept_classification.py`、`tests/test_asset_governance_contracts.py`、`tests/test_asset_check_incremental_governance.py` | 增加真实五列前序到九列的完整作业测试。保留同一列结构下板块变更的已有测试，覆盖目录、注册和现有单作业写入边界。 |

CodeGraph 核对了 `publish_classification_snapshot`、`_validate_snapshot`、`check_published_classification`、资产和核心检查，另由代码搜索核对了路径、资产目录、作业及测试。未找到 Wealth、业务 API 或其他数据资产的运行时读取引用。正式切换前再次核对消费者清单及手工作业队列。`silver_dc_concept_classification_update_job`、唯一阻塞检查和正式输出路径继续使用同一名称。 [当前资产](../../orchestrator/src/orchestrator/defs/assets/dc_concept_classification.py#L31) · [当前手动作业](../../orchestrator/src/orchestrator/defs/jobs/dc_concept_classification.py#L10) · [当前文件合同](../../orchestrator/src/orchestrator/defs/run_contracts/asset_column_schemas.py#L961)

### 9.3 版本输入与只读复核

1. **复算并核对签认表。** 从 12 月 10 日 `silver_dc_member` 按 `(板块 BK, 股票代码)` 去重。按当天有效的 `silver_stock_lifecycle` 取沪深 A 股。以已批准 433 个概念 BK 为范围；二级和三级行业取同日行业成分并对照 `silver_dc_industry_hierarchy` 的代码及等级，使用 `eastmoney_dc_industry_hierarchy.cn_a.v1`（行业 BK 参考日 2026 年 7 月 31 日）。按股票代码关联两个层级，逐概念核对分母、行业股数和标签等级。本版只读复算使用当日生命周期直接承认的股票代码，与签认表逐项一致。概念名称仍以 12 月 9 日批准的分类为准。
2. **以整数判门槛。** 分母为 `N`、该行业成分股数为 `n`。达标要求 `n ≥ 3` 且 `20 × n > N`。百分数 `100 × n / N` 四舍五入到两位小数，舍入只用于输出。二级无达标行业时，保留分布中并列最多的全部行业作为参考项，`is_reference=true`。三级只保留达标项。每个概念的各项股数不得大于分母，同层行业股数合计不得超过分母。本次实测二级和三级各有 5,225 只去重行业成分股，各股票在同层唯一，隔离测试覆盖重复或多行业冲突。
3. **冻结可复算的版本输入。** 保留既有分类 CSV，再新增 `eastmoney_dc_concept_classification.cn_a.v2.member-counts.csv`（`concept_ts_code,member_stock_count`）和 `eastmoney_dc_concept_classification.cn_a.v2.industry-tags.csv`（`concept_ts_code,industry_level,industry_ts_code,industry_name,member_stock_count,member_share_percent,is_reference`）。前者含 433 个概念，后者每一行对应一个概念与一个行业。标签文件记录已确认的 BK、名称、股数、两位小数百分数，以及 `0` 或 `1`。版本登记关联签认表摘要、12 月 10 日成分及生命周期文件摘要、行业层级版本和字节摘要。正式发布核对固化结果，无须重读 12 月 10 日成分或重算行业分布。以后更新按批准的新版本输入执行。

**独立复算证据。** 12 月 10 日东方财富板块成分是 107,951 行，筛得概念－股票关系 43,430 对，覆盖 5,178 只不同沪深 A 股。433 个概念的分母和 2,977 个标签的行业、股数、占比及参考标识均与已审阅 CSV 一致。有效二级标签 1,576 条，覆盖 424 个概念。36 条二级参考项覆盖其余 9 个。有效三级标签 1,365 条，覆盖 400 个，另 33 个为空。复算时用到的 115 个二级、231 个三级名称各自在对应等级唯一匹配行业 BK 代码。签认表 `433个概念_二级与三级行业标签.csv` 的 SHA-256 为 `3b0771633b3f42c0dbd2826441de13cab01ec9acba3431371ca7e51c4634af45`。

此次复算所用东方财富板块成分、股票生命周期和东方财富行业层级文件的 SHA-256 分别是 `8aaa2d808267e6788a513a50b307f4d7532b52b76ab75683c4e1e61a463ac8fa`、`a56523c8cc7ff4ae6d2becf1fc4bb369cba571eadab29fd4ef5a7ba08fcf2c73`、`35f7b622338d1b6dc153aa88335330a0888e0de634bfa97df5872a58554579b5`。

| 对账对象 | 复算基准 |
| --- | --- |
| 原分类 | 567 个唯一 BK 和 433／121／13 按 §2 固定值核对，分类内容 SHA-256 仍为 `f613bb578884ef2ea78647adeb2966a6591f289d5e4f96a42a2a62d12424c8d4`。 |
| 433 个概念分母 | 按概念 BK 排序，根据上述两列顺序制表符分隔、UTF-8、无表头、行尾 LF。SHA-256 为 `2781704474cd95292c36a0dfd5bc7dcf7002de7d8b6f077930ec2c69ef6a7a00`。 |
| 2,977 条行业标签 | 按概念 BK、行业等级、行业 BK 排序，沿用相同摘要编码，百分数固定两位，标识为 `0` 或 `1`。SHA-256 为 `fd6c8ba09b569f50a4fa552d04462d3c5b318a52aeae406299cbaa9c5cb730b5`。 |
| 可人工核对的边界值 | 互联网服务 `BK0447.DC` 的分母为 155，二级 IT服务Ⅱ `BK1238.DC` 为 90、58.06%，达标。全息技术 `BK0699.DC` 的分母为 11，三个二级行业各 2 只、18.18%，均为参考，三级为空。西部大开发 `BK0590.DC` 的分母为 573，二级电力 `BK0428.DC` 为 26、4.54%，是参考项。 |

### 9.4 发布、失败与同版重跑

1. 仅通过现有手动作业提交 `baseline_version=eastmoney_dc_concept_classification.cn_a.v2`。启动时核验本版分类和两份标签输入、准确的列数和日期、类别适用范围、行数、标签等级、比例与参考标识。第 4 节对 12 月 9 日目录名称及 BK 集合的核对继续执行。标签输入与资产发布记录绑定，来源和摘要可回查。
2. 用目标文件的完整物理 schema 和 `baseline_version` 判断前序状态，再按该版本合同读回。批准的 v1 必须同时满足五列、567 个代码及前序摘要，才允许升级。正式目标已经是经核对的 v2 时只复验和补本次运行的物化、检查。缺失批准的前序、出现混版、更高版本或摘要不符时停止。前序识别用于迁移验证，正常发布后读取方按 v2 合同取字段。
3. 在现有运行目录用 `connect_configured_duckdb` 和列式 `COPY` 一次生成候选。按概念 BK 将两份标签输入聚合成有序结构，写表时保留空列表和空值。回读九列、全部行及展开后的标签，独立对账三种摘要并记录候选文件指纹。正式文件身份与候选路径经同设备核对后，仍用 `os.replace()` 提升并读回目标指纹。`publication.json` 记录两个参考日期、两个标签摘要、前序版本、候选和目标身份。沿用 Dagster 的串行队列及现有文件发布边界。 [现行升版和原子发布入口](../../orchestrator/src/orchestrator/defs/io/dc_concept_classification_publication.py#L212)
4. 同次物化记录包含发布版本、两个参考日期、行业层级版本、三类数量、标签与空值统计、内容摘要、正式目标路径与文件 SHA-256。唯一阻塞检查按同次物化版本读回正式文件，重建规范化统计与摘要，并确认文件指纹与物化一致。发布前失败保留目标前序文件，使用同一版本完整重跑。已提升后中断或检查失败时，核实实际正式文件与记录，再同版完整重跑以复验；发现文件内容冲突停止。需要纠正已发布内容时，经确认通过下一版本发布纠正值。 [同次物化和核心检查](../../orchestrator/src/orchestrator/defs/checks/dc_concept_classification_checks.py#L27)

### 9.5 预算与验收

| 阶段 | 测算范围与边界 |
| --- | --- |
| 复算并固化标签版本 | 12 月 10 日一份成分分区（464,906 字节），一份生命周期文件（132,399 字节），一份行业层级文件（23,544 字节），共 620,849 字节。选择 433 个概念、两级行业。只读对账耗时约 0.65 秒，包含读取、聚合及结果对账，不含完整作业和正式发布。无外部请求、源分页或配额。DuckDB 按日一次合并，禁用临时落盘。 |
| 首次升级 | 读取三个批准 CSV、一份 12 月 9 日目录（54,784 字节）、一份前序正式文件（10,503 字节）。标签规范化内容大小为 143,299 字节，由两份摘要输入 5,742 和 137,557 字节相加。创建一个 567 行候选 Parquet，总计 2,977 个标签元素、一次文件替换、一条物化、一条核心检查。候选和正式两个文件各做一次按合同全量校验，独立验收再读正式目标一次。Parquet 编码后的字节数、峰值内存及完整作业耗时在隔离作业实测，使用真实版本输入逐项记录。 |
| 同版完整重跑 | 若目标仍为合格前序，每次重跑最多重建并替换一个候选，成本同首次升级，之前的候选保留诊断。目标已为同版时读取目标与本次检查所需记录，无候选重写和提升。各运行各记一次物化、检查，正式验收复核最终一次对应检查。 |

任何输入行数超本版批准数量、结构不匹配或内容摘要不符均停止。正式运行前用隔离实测得到的候选文件大小，核对 staging 可用空间、同设备和已保留的运行目录。完整作业或同版重试的开销超出获批输入范围时先诊断。现行数据合同采用单快照、无日分区，日期用于说明来源和复核。发布费用及检查范围不按历史日期累加。 [既有 v1 隔离实测](#2026-12-10-隔离实测)

**2026-12-12 开工复核。** 管理员已授权按本节开发并做隔离验收。正式 v1 文件仍为 10,503 字节，文件摘要与 §8 相同。签认表和 §9.3 的三份来源指纹吻合，重新按整数门槛复算后，433 个分母和 2,977 条标签逐项一致。两份固化 CSV 含表头和逗号分隔符，实际大小分别为 5,777 和 137,672 字节。发布只用已批准版本参数、三份 CSV 和一个固定参考日，沿用现行路径、队列和无溢写连接，范围为一个文件快照和一个阻塞检查。隔离验收将正式 v1 和 12 月 9 日目录的小文件副本放入临时 Lake，执行资源和 Dagster 实例均指向临时目录。影响面复核未发现 Wealth 或其他资产直接读取此文件。正式 DG 写入另行授权。

| 验收对象 | 通过标准 |
| --- | --- |
| 批准输入和核心规则 | 433 个分母、2,977 条标签摘要与 §9.3 对上。小样本独立断言精确等于 5% 或少于 3 只的行业不能成为达标标签；多行业并列参考、空三级、两个列表的固定排序均准确。负例覆盖重复行业代码、错误等级、百分数篡改、未批准参考项和风格／特殊附标签。 |
| 现行入口和物理迁移 | 隔离 Dagster 实例用完整手动作业运行 v1 前序到 v2，按实际 Parquet 断言九列有序、仍有 567 个唯一代码、433／121／13、433 个标签日期及分母、33 个空三级列表、134 个不适用行。检查同次物化、标签内容和文件摘要。选择其它运行入口、仅跑部分步骤、遗漏前序、伪造 schema 或混入其它版本时拒绝。 |
| 中断和同版重跑 | 模拟候选写完未替换、已替换未记物化、检查不通过这三处中断。分别核对目标仍为前序、目标已为 v2 及失败记录，重跑都走完整作业。新版本发布后旧版请求无法倒退。错误输入及文件冲突均无替换和通过记录。 |
| 正式读回 | 隔离通过并获得正式发布授权后，用现有手动作业产生一条 v2 物化和一条阻塞检查。独立只读对账 567 个代码、分类、两个日期、九列、标签摘要、参考和空值统计。检查必须指向该次唯一物化，核心检查的目标文件指纹应与正式读回一致。 |

### 9.6 开发与隔离验收结果

2026-12-12，在临时 Lake、staging 和 Dagster 实例中，用实际五列 v1 文件及 12 月 9 日目录的副本执行现有完整作业。首次升版和同版重跑各有一条物化及一条通过的阻塞检查，检查均绑定各自运行的物化。同版重跑记录为 `verified_existing`，文件 inode 和 SHA-256 与首次升版一致。

| 核对项 | 结果 |
| --- | --- |
| 文件与身份 | 物理 schema 为九列，567 个唯一 BK、参考名以及 433／121／13 分类与 v1 逐行相同。目录参考日为 2026-12-09，433 个概念的标签参考日为 2026-12-10。 |
| 标签与空值 | 433 个分母和 2,977 条标签的规范化 SHA-256 与 §9.3 一致。二级有 1,576 条达标标签和 36 条参考项，三级有 1,365 条达标标签。33 个概念的三级为 `[]`，134 个风格或特殊板块的新增四列为 `NULL`。 |
| 同版恢复与反例 | 隔离测试覆盖候选已备未替换、文件已替换未物化、阻塞检查失败后全作业重跑，以及错误前序、倒退发布、部分作业、空值或列表顺序错误的拒绝。离线小样本验证同一成分的重复记录可去重，同一股票在同一级出现两个行业时能发现冲突。 |
| 开销 | 隔离首次升版 0.468 秒，同版重跑 0.084 秒，独立读回 0.020 秒。输出 54,787 字节，摘要为 `50cc8fa83db64e057b6be468a8d3eb6ddf3b9b276a965ca864a40a4ab087aa30`。隔离进程峰值常驻内存 276,955,136 字节，含 Dagster 装载、两次作业及读回。 |
| 检查范围 | 本资产与相关 schema、目录、检查注册共 46 项定向测试通过。扩大资产治理测试时，确认停牌确认测试须用其专用隔离启动器，另有 15 个其他资产的检查治理登记在变更前已与目录不同。这两项未计为通过。全仓 Ruff 致命错误基线通过，两个共享文件原有的导入排序告警与改动前一致。 |
| 正式边界 | 正式文件与参考目录仅做有界只读核对，v1 文件仍为 10,503 字节且摘要未变。没有向正式 Lake、正式 staging 或正式 Dagster 实例写入。 |

### 9.7 本轮验收与收尾

2026-12-12，管理员确认本轮交付验收通过。开发和隔离验收已收尾，代码、版本数据及测试见提交 `e9ebd935f`，技术核对记录见 §9.6。

本阶段范围为 v2 开发及隔离验收，正式 DG 当时仍为 v1。后续获批的正式数据切换见 §9.8。

### 9.8 正式 v2 切换

2026-12-12，管理员授权替换正式文件，并要求完成后提交本次文档修改。复用 §8 的本机正式 DG，工作目录为 `/Users/congming/github/goldenshare/lake_console/orchestrator`，目标实例为 `/Users/congming/.goldenshare/dagster_home`，入口为 `127.0.0.1:3000/graphql`。只提交 `orchestrator / __repository__ / silver_dc_concept_classification_update_job` 的完整作业，`mode=default`，`ops.silver_dc_concept_classification.config.baseline_version=eastmoney_dc_concept_classification.cn_a.v2`。

输入为三份批准 CSV、12 月 9 日东方财富板块目录和五列正式前序文件。写入限于本资产的正式 staging 运行目录、一份正式 Silver Parquet 及对应作业记录。现有队列一次运行一个作业。只有代码位置已加载九列合同、唯一阻塞检查和完整执行计划才提交。若仍加载旧定义，需要刷新单一代码位置 `orchestrator`。有并行修改时先等该位置代码稳定，避免将未完成的变更一起加载。

以下命令在预检和恢复时分别执行，重载仅用于旧定义。提交回包不明确时先查同名作业，再决定是否重试。替换前失败保留 v1，替换后中断按 §9.4 同版重跑。管理员的验收结论见 §9.7，本节记录正式执行及技术读回。

```bash
cd /Users/congming/github/goldenshare/lake_console/orchestrator
curl --fail-with-body -sS --connect-timeout 3 --max-time 30 http://127.0.0.1:3000/graphql -H 'Content-Type: application/json' --data-binary @/private/tmp/dg-concept-v2.7YjtZN/preflight.json
curl --fail-with-body -sS --connect-timeout 3 --max-time 30 http://127.0.0.1:3000/graphql -H 'Content-Type: application/json' --data-binary @/private/tmp/dg-concept-v2.7YjtZN/reload.json
curl --fail-with-body -sS --connect-timeout 3 --max-time 30 http://127.0.0.1:3000/graphql -H 'Content-Type: application/json' --data-binary @/private/tmp/dg-concept-v2.7YjtZN/preflight.json
curl --fail-with-body -sS --connect-timeout 3 --max-time 30 http://127.0.0.1:3000/graphql -H 'Content-Type: application/json' --data-binary @/private/tmp/dg-concept-v2.7YjtZN/launch.json
```

首次预检读到 Dagster 1.13.26，队列健康且一次最多运行一个作业，当时无活动作业及 v2 运行。正式目标仍为 10,503 字节的合格 v1，参考目录摘要相符，Lake 与 staging 在同一设备，卷可用约 2.5 TiB。代码位置当时仍加载五列合同。

预检期间，正式 DG 曾因 `orchestrator.defs.assets.ths_member` 导入失败而无法解析概念分类作业，当时暂停提交。等待期间代码位置恢复并加载了九列合同。编排端确认作业配置、两个执行步骤和单一阻塞检查。对应发布代码、版本 CSV 及合同与通过隔离验收的 `e9ebd935f` 一致。复核后通过原队列提交一次完整作业。

正式运行从北京时间 **19:06:18** 执行到 **19:06:24**，耗时 **6.41 秒**，状态为 `SUCCESS`。 [正式运行](http://127.0.0.1:3000/runs/ccf11ed3-72b4-4a28-8850-ad29d839eec1)

| 核对项 | 正式结果 |
| --- | --- |
| 正式文件 | `silver/board/dc_concept_classification/full/part-000.parquet` 读回九列，567 行、567 个唯一 BK 代码，概念／风格／特殊仍为 433／121／13。目录参考日为 2026-12-09，标签成分日为 2026-12-10。 |
| 行业标签 | 433 个分母均匹配批准版本，共 2,977 条标签。二级 1,576 条达标、36 条补充参考，三级 1,365 条达标。33 个概念的三级列表为 `[]`，134 个风格和特殊板块的新增四列为 `NULL`。分类、分母和标签摘要均与 §9.3 一致。 |
| 物化与检查 | 本次运行一条物化、一条阻塞检查。核心检查通过并核对 567 行，指向同次物化记录 `8663567`。 |
| 替换与文件摘要 | 发布回执状态为 `published`，记载前序 v1 文件摘要。正式读回 54,787 字节，SHA-256 为 `50cc8fa83db64e057b6be468a8d3eb6ddf3b9b276a965ca864a40a4ab087aa30`，与候选、发布回执、物化及核心检查一致。12 月 9 日参考目录摘要保持一致。 |

<a id="concept-v3-design"></a>
## 10. 概念分类 v3 和 12 月 17 日标签重算

### 10.1 目标与当前证据

执行[第 6 节确认的分类](./dagster-dc-concept-classification-plan-v1.md#concept-v3)。版本 `eastmoney_dc_concept_classification.cn_a.v3` 以前序 v2 为依据，板块目录参考日和标签成分日均为 2026-12-17。行业层级为 `eastmoney_dc_industry_hierarchy.cn_a.v2`。升级前 DG 的分类物化为第 9.8 节的 v2，分类、分母和标签三项内容摘要与代码仓库中的版本输入相符。升级结果见第 10.8 节。

本次只读复核取 12 月 17 日单日目录（55,415 字节、1,102 行）和板块成分（476,169 字节、111,289 行）。用[行业层级正式验收](./dagster-dc-industry-hierarchy-low-level-design.md#industry-v2-accepted)的 495 项代码与名称摘要对照同日目录，等级和名称也与 v2 行业名单逐项相符。取 433 个概念、128 个二级和 336 个三级行业，合计 897 个板块，56,401 对板块和股票，日期正确，无重复或缺板块。

只匹配上述成分中沪深代码在指定交易日有效的人民币股票。按上市日包含当日、退市日不含当日筛选。生命周期文件属性与物化 `019baedb-d6b6-4bc5-b331-3432a5c7c50e` 一致。北交所不在范围。未匹配的 82 个沪深后缀代码中，78 个成分名称含 B 或 Ｂ，岭南股份 002717.SZ 的退市生效日为 12 月 14 日。优邦科技 301639.SZ、宇隆科技 301698.SZ、羲禾科技 688815.SH 未匹配生命周期、原始股票基本资料、有效身份映射、17 日日线或停牌记录。按现有规则不计入，实际上市日期未据此认定。

### 10.2 复算与差异

遵循第 9.3 节整数门槛和补充参考规则。12 月 17 日共有 43,396 对概念与股票，覆盖 5,176 只不同股票。二、三级行业各有 5,223 只不同股票，每只股票在同一级只有一个行业。全部概念成分均匹配两级行业。DuckDB 分组和按股票代码构造集合独立汇总出相同的 25,827 个非空概念与行业组合，门槛、参考标识、显示占比逐项一致。本轮单线程只读计算实测 365.03 毫秒，含版本输入核对和结果比较，未含导出。

用两日各自的目录和成分再次独立复算。12 月 10 日全部 433 个分母和 2,977 条标签与 v2 固化输入完全一致，12 月 17 日全部 433 个分母和 3,000 条标签与本轮结果完全一致。两日合并复核实测 1,404.9 毫秒。上述耗时均不作为生产耗时承诺。

| 验收项 | v2 | v3 复算 |
| --- | ---: | ---: |
| 概念／风格／特殊 | 433／121／13 | 433／125／18 |
| 达标二级标签 | 1,576 | 1,575 |
| 二级补充参考项（涉及概念） | 36（9） | 35（8） |
| 达标三级标签 | 1,365 | 1,390 |
| 无三级标签的概念 | 33 | 31 |

以概念代码、等级、行业代码比较两日的 3,107 个不同组合。新增 130，退出 107，参考转达标 1，仅股数或占比变化 1,267，未变 1,602。两日成分名单有变的 84 个概念中，79 个分母变化，5 个股数没变但所含股票变化。两日名单相同的 349 个概念中，110 个有标签或参考状态变化，131 个只有数值变化，108 个未变。

### 10.3 已确认的版本输入与开发范围

以下为复算产物及来源，内容摘要沿用 `canonical_sha256` 的排序和制表符规则。签认表按 UTF-8 带 BOM、LF 行尾保存，含代码、名称、分母和两级标签。三份输入仅在核对表确认后加入 `src/orchestrator/seeds/board/`。

| 项目 | SHA-256 |
| --- | --- |
| 17 日目录文件 | `2974f5ee280c89c976bc5bda03c2b6a0a9de17bba2fb02d25371171f833146c0` |
| 576 对参考代码与名称 | `08b6ce19a1ec5dc49d89fcbbeb086b14528e3bddfbd6c3f5b8d40c34fdc6feeb` |
| 17 日成分文件 | `839dc0edb7635acd175414ea67047f8db6ca1188265308e88919151f969010d0` |
| 股票生命周期文件 | `4994332e95fff4a31050d407bc5b80692b05cc64bae3ae030857f9b4bed380fc` |
| 正式行业层级文件 | `4407276f28ca0e4034678e8f4bdc281bc987f1cedee8411315366d82a0df1457` |
| 433 个概念签认表文件 | `60fd54d0a446302aa031f785717012286395c37e54b9dff3c98b7358120c22a0` |
| `eastmoney_dc_concept_classification.cn_a.v3.csv` 分类内容 | `563b323f48e107725b909d018a0c7e7aaae264ff93601df69813aab1f542b8f6` |
| `eastmoney_dc_concept_classification.cn_a.v3.member-counts.csv` 分母内容 | `e5760c8c554b7f48e9e3e20e74128f469911c73427b7d4e87892c20744646725` |
| `eastmoney_dc_concept_classification.cn_a.v3.industry-tags.csv` 标签内容 | `66473ec23f7efc777ce793ec254412f39c2e11a6e3cd318b4ab331f94b883953` |

物化记录给出的是文件属性和上游原始文件摘要。按管理员授权，顺序读取一次 `/Volumes/datasource/data_lake/silver/basic/stock_lifecycle/full/part-000.parquet` 的 132,310 字节计算 SHA-256，未导出明细。读取前后及打开文件的属性均与物化记录 `[16777244,56695234,132310,1797585150754368871,1797585150766975467]` 相符。上表登记的是本次实测的标准层文件摘要。

在[版本登记](../../orchestrator/src/orchestrator/seeds/board/eastmoney_dc_concept_classification.py#L117)中固化版本、前序、两日期、文件摘要和统计，在 `defs/catalog/lake_assets.py` 调整仅提到 v2 的读取说明。复用 `defs/io/dc_concept_classification_publication.py` 中的九列写入、版本校验、暂存、原子替换和中断恢复。复用 `silver_dc_concept_classification_update_job`、原配置 `baseline_version` 和唯一阻塞检查，不改配置字段、数据结构、正式路径、调度或两融榜。四个标签相关字段在 143 个风格和特殊板块上均为空，31 个无达标三级的概念保留空列表。

### 10.4 下游与发布前提

CodeGraph 的 `codegraph_explore` 追到发布、校验、标签读取和两融榜查询。补查当前代码发现第 9.2 节的消费者结论仅适用于当时。首页[两融榜接口](../../../src/biz/api/wealth/market/sector_margin/router.py#L23)仍取[固定的 377 个概念代码](../../../src/biz/queries/wealth/market/sector_margin/sector_margin_concepts.py)及[当日二级行业和成分](../../../src/biz/queries/wealth/market/sector_margin/sector_margin_sql.py#L35)，不读取分类快照或行业标签。377 项全部仍属概念。没有变更排名查询。

[历史成分修复工具](../../orchestrator/src/orchestrator/defs/bootstrap/dc_member_history_repair.py#L453)原来按排名所需代码读取当前正式映射，并校验版本等于 v2。隔离环境切到 v3 后，旧代码复核报“概念分类版本变化”。按已确认的[板块成分低层设计第 15.19 节](./dagster-dc-board-data-onboarding-low-level-design.md#dc-member-v2-review-lld)，2026-10-20、11-13、11-26 三个操作日使用原 v2 分类输入，保持原先的分类及排名摘要。本轮不重放历史操作。

### 10.5 隔离回归与执行边界

在 `tests/test_dc_concept_classification.py` 用隔离实例、同一临时卷和已核对的参考日目录副本构建真实九列 v2 前序，再运行 v3。比较 576 个代码与名称、三类分布、433 个分母、3,000 个标签、同值排序、空列表及空值。反例包含缺前序、错误版本、同数错代码、错参考日期、风格误打标签、占比等于 5%、不足三只、参考并列漏项、前序损坏、替换前后中断和重复运行。检查本次物化与核心检查绑定，保留旧版测试。执行现有静态检查。实测候选大小及时间另记。

三份候选 CSV 合计 20,797 + 5,777 + 138,839 = 165,413 字节。一次升级读取这些输入、17 日目录一份和 v2 前序一份（第 9.8 节实测 54,787 字节）。生成一个 576 行候选，最多替换一次，读回目标摘要，核心检查复核一份完整目标。串行队列和按运行编号隔离的暂存沿用第 5 节。失败后先核对目标、发布记录和原生事件，获批后完整重跑一次，若已为 v3 则验证现有文件，不重复替换。恢复时前序按实际 v2 或 v3 文件计算，最终独立验收再读一份目标、一份参照及对应物化与检查。无历史扫描、数据库发布或源请求。正式发布命令、重载、替换和全量读回须待开发验收、下游处理及另行授权。

<a id="concept-v3-isolated"></a>

### 10.6 开发与隔离验收记录（2026-12-19）

在临时目录和独立 Dagster 实例内，用 12 月 9 日及 17 日板块目录副本运行完整作业。两份目录字节摘要分别符合第 2 节和第 10.3 节。依次生成 v1、v2、v3，再次执行 v3。隔离 v2 的 54,787 字节及摘要均与第 9.8 节的正式验收记录一致。没有用正式实例运行测试，没有重载、正式发布或回放旧修复批次。

| 核对项 | 实测结果 |
| --- | --- |
| 升级与重复运行 | 首次 v3 为 `published`，完整作业耗时 117.58 毫秒。同版复核为 `verified_existing`，耗时 121.74 毫秒，文件编号和摘要未变。两次各有一条物化及一条对应本次物化的阻塞检查，均通过。 |
| 文件 | 九列，48,536 字节，SHA-256 为 `64f480c0f51bc477a0386d5955888209652eaffb7da7d555fbd943376d051863`。两次的发布记录、检查和读回摘要一致。 |
| 独立读回 | 576 个唯一代码及名称逐项匹配 17 日目录，分类依次为 433、125、18。原 567 项未改。按标签在文件中的顺序逐项还原签认表的代码、名称、分母、二级及三级标签，433 行差异为 0，含全部 3,000 条标签。独立读回和比较耗时 17.92 毫秒。 |
| 标签与空值 | 二级达标 1,575 条，8 个概念有 35 条二级参考，三级达标 1,390 条。31 个概念的三级列表为空列表。143 个风格和特殊板块的四个标签相关字段均为空值。 |
| 反例与恢复 | 阻止从 v1 跳到 v3、回退、缺前序、混合版本、同数换码、错日、排序错误、风格误填、参考并列漏项。占比恰好为 5% 或股数不足三只均不能达标。替换前、替换后和检查阶段分别模拟中断，完整重跑后均通过。 |

以上时间为本机本次隔离测量。两个定向测试文件通过 104 项，其中分类 63 项、历史修复 41 项。另验资产目录、字段和阻塞检查注册 3 项通过。全项目 Ruff 致命错误检查及本轮 5 个 Python 文件的默认规则检查均通过。

扩大检查时，`tests/test_asset_check_incremental_governance.py` 有 5 项通过、1 项失败。对比 `ae28275c5` 的目录与本次目录，登记阻塞检查的 212 个资产及检查名完全一致。测试中的治理规则仅覆盖其中 197 个，改动前目录复现同样 15 个缺项。概念分类的唯一阻塞检查在两边均已登记。此处仅确认定向验收通过，没有修改其他资产的规则。

<a id="concept-v3-release"></a>

### 10.7 v3 正式更新与全量验收方案（2026-12-19）

使用提交 `beca0bc7b` 的三份版本文件和第 10.3 节的输入摘要，将当前东方财富板块映射从 v2 切至 v3。管理员已重载。本机 3000 端口对应 `DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`。只读预检显示 DG 1.13.26，代码位置 `orchestrator` 于北京时间 17:21:51 加载，晚于版本文件和代码的修改时间。配置校验通过，执行计划仅含映射及其核心检查。配置中的版本是字符串，是否匹配批准版本还由作业运行时的版本登记校验。7 项必需后台服务均健康，队列同时最多运行一个作业，预检时无活动或排队作业。最近同名作业和物化均为第 9.8 节的 v2，当前正式文件的设备、文件编号、字节数、修改时间与原回执一致。17 日目录摘要与第 10.3 节相同，正式与暂存目录可读写且在同一设备。

**正式命令。** 获批后再次核实队列、最新物化、目标属性、参考目录摘要和版本输入。已有同版作业或依据变化则先核对，避免重复替换。沿用已运行的正式服务，不再重载，不更改调度。仅发起一次以下请求。

```bash
cd /Users/congming/github/goldenshare/lake_console/orchestrator
curl --fail-with-body -sS http://127.0.0.1:3000/graphql -H 'Content-Type: application/json' --data-binary '{"query":"mutation ConceptV3($p:ExecutionParams!){launchRun(executionParams:$p){__typename ... on LaunchRunSuccess{run{runId status jobName}} ... on RunConfigValidationInvalid{errors{message}} ... on PythonError{message}}}","variables":{"p":{"selector":{"repositoryLocationName":"orchestrator","repositoryName":"__repository__","pipelineName":"silver_dc_concept_classification_update_job"},"mode":"default","runConfigData":{"ops":{"silver_dc_concept_classification":{"config":{"baseline_version":"eastmoney_dc_concept_classification.cn_a.v3"}}}}}}}'
```

**读取与写入。** 单文件整体替换需要校验完整前序，跨版本标签也需逐项对签认表，抽样无法排除少录或错分。除三份版本 CSV 和 17 日单日板块目录外，作业只对东方财富板块映射读取完整 v2（567 行、54,787 字节），校验内容并计算文件摘要。在 `/Volumes/datasource/data_lake_staging/dc_concept_classification/run_id=<本次运行编号>/` 生成候选和 `publication.json`，核验完整候选后仅原子替换 `/Volumes/datasource/data_lake/silver/board/dc_concept_classification/full/part-000.parquet`。使用现有 DG 运行、日志、物化和检查记录。没有额外数据源请求、历史重放或其他数据集写入。

**复核与恢复。** 按第 10.5 节预算，v3 候选 576 行、隔离实测 48,536 字节。替换后计算目标摘要，核心检查读回全文件并核对摘要，另做一次独立全量比对及摘要核对。按第 10.6 节逐项核验九列、两日期、576 个代码与名称及分类、433 个分母、3,000 条标签、143 项空值和 31 个空列表。核对运行成功、唯一物化、指向该物化的阻塞检查通过、前序和当前文件摘要与回执一致。提交结果不明、失败或验收差异时停止，先查运行、回执与现有文件。替换前保留 v2，替换后不倒退。获准再执行时按第 10.5 节复核并运行完整同版作业，已为 v3 时不重复替换。

<a id="concept-v3-accepted"></a>

### 10.8 v3 正式验收（2026-12-19）

管理员批准一次正式更新、前序核验和全量读回。提交前复查通过，按第 10.7 节只发起一次 `silver_dc_concept_classification_update_job`。[正式运行](http://127.0.0.1:3000/runs/401eda0d-9242-42c9-8f8a-b6a401214118)于北京时间 17:28:08 开始，17:28:14 结束，执行耗时 6.36 秒，状态为 `SUCCESS`。没有再次重载或重试。

| 验收项 | 正式读回结果 |
| --- | --- |
| 发布及前序 | 回执 `published`。前序 v2 的文件属性和 SHA-256 与第 9.8 节一致。替换后目标与候选的文件编号相同，候选路径已无待发布文件。 |
| 文件及事件 | 48,536 字节，SHA-256 为 `64f480c0f51bc477a0386d5955888209652eaffb7da7d555fbd943376d051863`。候选、发布回执、物化、阻塞检查和独立读回摘要一致。 |
| 检查绑定 | 本次只有一条物化，记录号 `9101681`。唯一核心检查 `silver_dc_concept_classification_core_check` 通过，指向本次运行中该物化的编号和时间，检查行数 576。最新物化来自本次运行，前一条同名作业仍是 v2。 |
| 九列及分类 | 字段名、顺序及类型符合合同。576 个唯一代码及名称与 12 月 17 日目录一致，分类逐项匹配批准的 CSV。概念 433、风格 125、特殊 18。目录参考日和概念标签参考日均为 2026-12-17。 |
| 成分股数和标签 | 按正式文件的标签顺序还原签认表，433 个概念逐行一致。另按代码和行业逐项比对全部 433 个分母和 3,000 条标签，差异均为 0。二级达标 1,575 条，8 个概念有二级参考 35 条，三级达标 1,390 条。 |
| 空值和顺序 | 143 个风格及特殊板块的四个标签相关字段均为空值。31 个概念的三级列表为空列表。标签按股数降序，同股数按行业代码升序，顺序全符。 |

本次只发布板块映射。沿用第 10.3 节的已签认版本输入，没有重新读取股票生命周期全表或重算其他数据集。第 10.6 节另列的其他资产治理登记缺项仍单独保留。
