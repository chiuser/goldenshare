# DG 东财概念、风格与特殊板块映射低层设计 v1

**2026-12-11，首版正式发布验收通过。** 本设计落实 [映射方案](./dagster-dc-concept-classification-plan-v1.md)。首版对 2026 年 12 月 9 日参考目录的 567 个板块发布一份独立分类快照。并发与恢复按本次确认使用现有 Dagster 串行队列和同版完整作业重跑。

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
