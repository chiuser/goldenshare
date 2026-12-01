# DG 指数成分权重 Raw 详细设计 v1

更新日期 2026-12-02。配套 [接入方案](dagster-index-weight-raw-onboarding-plan-v1.md)。阶段 1 隔离验收和 [阶段 2 五个正式样本](#index-weight-phase-two-formal-acceptance)均已通过。阶段 3 历史回补待批准。阶段 4 月更和 7 天补查已确认，见 §7。

## 1. 分区、清单和代码落点

一个分区对应一个指数的一个完整自然月。专属动态分区 `index_weight_index_months` 使用单个可逆键 `<index_code>__<YYYY-MM>`，例如 `000300.SH__2026-10`。实际运行前按代码和所在月份解析。登记与执行都根据本数据集清单校验，只生成实际范围内的组合。

| 指数代码 | 首月 | 实测首批日期 |
| --- | --- | --- |
| `000001.SH`、`399001.SZ`、`399006.SZ`、`000300.SH`、`000905.SH`、`000852.SH`、`000016.SH` | 2019-12 | 2019-12-31 |
| `000688.SH` | 2020-07 | 2020-07-31 |
| `899050.BJ` | 2022-11 | 2022-11-30 |
| `000510.SH` | 2024-09 | 2024-09-30 |

清单来自已实测的 Wealth 十只主要指数，初始版本在交付时核对。DG 自己维护代码、历史下限和版本，运行时无需读取其他工程的配置。首七只的 2019 年 12 月分区专用于提供 2020 开年前一批数据。新增代码或改历史下限须单独核对源覆盖、受影响分区和编排。

下表路径相对于 [orchestrator 工程](../../orchestrator/README.md)。

| 位置 | 计划改动 |
| --- | --- |
| `src/orchestrator/seeds/market/index_weight_indices.csv` | 新增本数据集清单，字段为 `index_code,first_month`。解析时验证代码唯一、月份合法、前缀未混入其他资产名单。 |
| `src/orchestrator/tushare_download/contracts/index_weight.py` | 声明 `index_weight@1`，在 `contracts/__init__.py` 和 `dataset_transport_mapping.py` 注册该契约及 `http_pro` 绑定。 |
| `src/orchestrator/defs/index_weight_contract.py`、`partitions.py`、`paths.py` | 定义资产身份、键和类型，读取版本化清单，生成有效分区及自然月日期窗口。登记 `index_weight_index_months`，新增 `raw_index_weight_path()`、`raw_index_weight_staging_path()`。 |
| `src/orchestrator/defs/io/index_weight_raw.py`、`assets/index_weight.py` | 独立实现 `download_index_weight_month()`、`audit_index_weight_file()` 和 `publish_index_weight_month()`，资产 `raw_tushare_index_weight` 每次只处理一个合法的指数月份。 |
| `src/orchestrator/defs/bootstrap/index_weight_history.py` | 新增手动历史入口 `prepare_index_weight_history()`。为同一指数合并连续待补月份，复用现有下载器和本数据集校验，按真实批次日期分月，生成供正式作业发布的候选及 checkpoint。 |
| `src/orchestrator/defs/checks/index_weight_checks.py`、`jobs/index_weight_update.py` | 定义下文两项同分区 blocking check。`raw_tushare_index_weight_update_job` 只选择本 Raw 资产及其两项检查。 |
| `src/orchestrator/defs/catalog/lake_assets.py`、`catalog/name_mapping.py`、`index_weight_contract.py` | 登记 `index_code_month_partition_raw_index_weight`，中文名「指数成分权重」。资产和 Catalog 共用本数据集合同中的四列定义。写入策略为 `PARTITION_FILE_ATOMIC_REPLACE`，事件策略为 `DAGSTER_RUN_ONLY`。 |
| `pyproject.toml` | 将独立指数清单加入构建包。 |
| `tests/test_index_weight_raw.py` | 覆盖分区和清单、月份展开、下载、物理 schema、独立 job 及失败恢复。另补本数据集下载注册和 Catalog 静态断言。 |

作业只依赖 Tushare、自己的清单和共享 Lake／DuckDB 资源。自然月由公历生成，源端 `trade_date` 原样保留。生产写入不需要查询指数日线、股票行情、Prod 或其他新增资产。CodeGraph 和源码对照确认可复用现有下载器、候选 writer 及单分区作业选择。公共注册仅新增本数据集条目。 [下载器 API](../../orchestrator/src/orchestrator/tushare_download/download_api.py#L16) · [候选 writer](../../orchestrator/src/orchestrator/defs/tushare_api_io.py#L632)

## 2. 下载合同与字段

执行 `DownloadTask("index_weight", BY_OBJECT_RANGE, objects=(index_code,), time_range=TimeRange(first_day, last_day))`。输入为 ISO 日期，源请求为 `index_code` 加 `start_date/end_date=YYYYMMDD`，两个端点均包含。日常输入为一个自然月。历史按单个指数和连续待补月份构造区间，最多 12 个月，包含闰年和跨年。首末端取该范围首月首日、末月末日，分别受代码首月和运营已确认发布完成的截止月约束。清单外代码和越界月份在发请求前拒绝。

| 物理列与顺序 | 源类型与含义 | Parquet 类型 | 空值 |
| --- | --- | --- | --- |
| 1 `index_code` | 字符串，源指数代码 | `VARCHAR` | 必有、非空 |
| 2 `con_code` | 字符串，源成分代码 | `VARCHAR` | 必有、非空 |
| 3 `trade_date` | 字符串，源批次日 `YYYYMMDD` | `VARCHAR` | 必有、非空 |
| 4 `weight` | 数值，源权重 | `DECIMAL(20,8)` | 可空 |

业务主键为 `(index_code, trade_date, con_code)`。显式请求全部四列。数值用 HTTP 下载器的 `Decimal` 表示，原值必须能无损映射到存储类型。字段缺失、日期非法或超精度时停止本分区，合法空值按源保留并计数。成分代码均按源字符串保存。保留源端同月多个批次、各交易所成分及权重原值。 [Tushare 官网](https://tushare.pro/document/2?doc_id=96) · [Prod Raw 类型](../../../src/foundation/models/raw/raw_index_weight.py#L15)

### 分页与完整性

1. 正式页长取 **7,000**，`offset` 从 0 每次加 7,000。满页继续，短页或空尾页才结束。下载失败由下载器同页重试，成功后才改变 offset。
2. 业务确认 session 成功、只有一个完成的 unit、`all_scopes_complete=true`，再核对各页完整列及全区间键。每行的 `index_code` 必须等于目标，`trade_date` 必须处于请求区间。按实际 `trade_date` 分月，每月保留全部真实批次。同一成分出现在不同批次属于合法记录。同批重复键、跨页重复和越界日期都阻止发布。
3. 把分月结果与冻结清单对账。区间已取完且某月无行时，该月保留为待核缺口。其他合格月份可独立准备候选。真实批次日可能在月中，检查逐月保留实际日期和每批行数。名义样本数以及权重合计恰好为 100 均不用作固定验收门槛。2026 年 10 月实测各指数合计约 99.99 至 100.01。
4. 已用仓库下载器对照独立源样本。沪深 300 的 2026 年 10 月按 128 行实测 `128/128/44`，300 条逐列一致。上证综指按 1,000 行实测 2019 年 12 月为 `1000/538`，2026 年 10 月为 `1000/1000/233`。按 7,000 行取 2025 年 11 月至 2026 年 10 月，实际四页 `7000/7000/7000/5824`，下载耗时约 1.691 秒。12 个月共 26,824 个唯一键，排序后四列的 SHA-256 为 `d6ddead2b60eafc156adb089b7f4e727d4d81594a990d46ddca764e3c5aeb101`，与相同日期范围的独立分段查询一致。摘要按 `index_code|trade_date|con_code|weight` 排序，每行用换行分隔，权重按八位小数表达。

## 3. 文件与恢复

正式路径为 `/Volumes/datasource/data_lake/raw/tushare/index_weight/month=<YYYY-MM>/index_code=<index_code>/part-000.parquet`。候选和 checkpoint 位于 `/Volumes/datasource/data_lake_staging/index_weight/run_id=<run_id>/month=<YYYY-MM>/index_code=<index_code>/`。隔离环境使用临时 Lake 和临时 instance。目录字段由路径表达，物理文件仍含四个源字段。

1. 日常作业取完单月所有页。历史入口完成区间验收和分月后，逐月调用同一 `write_verified_tushare_raw_candidate(..., target_path=candidate_path)` 写候选并读回。候选使用 `history_batch_id=<history_batch_id>` 代替 `run_id`，记录源区间、页账、实际批次日、分批行数、候选 SHA-256、目标原指纹或缺失状态。物理列验证用 `hive_partitioning=false`。
2. 检查两个目录同设备，按准备证据用 `os.replace` 提升一份完整文件。读回目标指纹，写完成 checkpoint，再由本作业记录物化和检查。单文件独立发布。同月其他指数成功的文件可保留，批次验收仍列明没完成的指数。
3. 历史正式作业依据批次号和实际分区读取候选，复核冻结清单、契约版本、完整页记录、目标和候选指纹后继续使用同一发布函数。此模式源请求为零，候选缺失或不符时失败并回到历史准备阶段。正式文件已匹配则恢复物化与检查。重试按原 `run_id` 或历史批次号保留成功分区。状态未知先查同分区运行和正式文件。正式队列配置和同分区在途运行在提交前复核。
4. 区间分页中断且尚无合格候选时，从 offset 0 重取该未完成区间。部分候选已核对完成时，按 checkpoint 去掉这些月份，再合并仍缺的连续月份。无结果月份进入待核名单，查明后可只补该月。按实际重取区间计入追加预算。

| Blocking check | 作用 |
| --- | --- |
| `raw_tushare_index_weight_source_contract_check` | 在正式文件验证四个物理列的名称、顺序、类型和主键非空。 |
| `raw_tushare_index_weight_partition_coverage_check` | 校验目标指数、自然月范围、非空结果和唯一键。文件指纹、行数和批次日期须与本次完整下载的物化证据一致。 |

候选校验和正式检查共用判断函数。Catalog 登记稳定 schema，物化和检查记录指数月、源端实际批次日、分批行数、列、指纹、逻辑页数和实际发送数。运维按「下载 → 候选校验 → 提升 → 检查」定位，失败显示代码、月份及错误阶段。

历史命令为 `.venv/bin/python3 -B -m orchestrator.defs.bootstrap.index_weight_history`，从 orchestrator 目录传入 `--lake-root`、每行一个分区键的 `--partition-file` 和已确认的 `--through`。默认只输出清单及其批次号，取数时再附 `--prepare --batch-id <批次号> --max-requests <获批发送次数>`。计数包含重试。命令在下一页或下次重试发送前检查预算，并在已完成月份候选中保留 checkpoint。发布时在单月作业的 `ops.raw_tushare_index_weight.config.history_batch_id` 填批次号。共享同一源区间的月份记录相同 `source_download_id` 和页账，核算时按该标识去重，同一批准备命令按序执行。

## 4. 历史批次与预算

以已逐代码核验的 2026 年 10 月为测算截点。首七只从 2019-12 至 2026-10 各 83 个自然月，科创 50 有 76 个，北证 50 有 48 个，中证 A500 有 26 个。合计 **731 个待核验的指数月份分区**。未扣除已完成分区时，按每次最多 12 个连续月份计算，共 `7×ceil(83/12)+ceil(76/12)+ceil(48/12)+ceil(26/12)=63` 个源区间。正式区间按获批截止月和候选／发布状态重算，间隔已完成月份时拆成新的连续区间。每个指数月份由唯一正式作业发布。2019 年 12 月的前置分区仅包括表中首七只。

| 项目 | 预算与依据 |
| --- | --- |
| 正常源请求 | 一个指数区间实际 `R` 行，逻辑页数为 `floor(R/7000) + 1`。上证综指实测 12 个月 4 页，改成同页长的逐月请求需要 12 页。若将 2026 年 10 月各指数行数外推到所有月份，63 个区间约需 91 页。按上证综指每月 2,233 行加 21 页、中证 1000 每月 1,000 行加 7 页，其余指数当月各不超过 500 行，仍是一页。该估算仅用于比较取法。 |
| 重试及恢复 | 公共下载器每逻辑页首发加至多 3 次同页瞬时重试。按 91 个逻辑页估算首轮最多发送 364 次，实际预算按批准清单与样本确定。首轮、重取未完成区间和验收读回分别计量。 |
| 文件和事件 | 历史下载同一时刻处理一个指数区间，完成后分月写候选并释放行数据。单个正式作业只消费一个指数月。该范围对应 731 个正式文件和物化、1,462 条检查通过记录。记录实际响应字节、峰值内存、取数和分月开销、发布队列与完成耗时，用于冻结逐批预算。 |
| 批次和终验 | 逐月对账计划分区、成功运行、文件、物化和两项检查。抽读该月已验收分区的首尾，以及空缺或计数异常的指数。收尾用一次预期集合差集和各批正式证据对账，复核七份 2019 年末批次。 |

实际用量达到批准的样本或批次预算且仍未取完时暂停核对，保留通过分区，下一批待当前批确认。正式样本与历史回补由管理员按所属阶段提交。自动月更的开发和启用见 §7。

## 5. 分阶段验收对账

| 要求 | 阶段 1 隔离用例 | 阶段 2–3 正式证据 |
| --- | --- | --- |
| 历史起点、按代码和自然月 | 七只老指数 2019-12 合法。三只新指数生效月及前一月、清单外代码、闰月边界逐项验 | 读回 2019-12 上证综指和三只新指数起始月，日期和历史批次一一匹配 |
| 满页继续和月内完整 | 正常短末页、满页后空页、跨页重复、同月两期、错指数和错月均覆盖 | 上证综指年度下载实测三个满页后接短页。正式样本按 7,000 行页长记录结束原因，实际行数和键与文件相同 |
| 跨年区间提速 | 用真实合同构造跨年夹具，包含中间空月、同月多批和越界记录。验证源区间仅请求一次分页序列，按实际日期分月，发布阶段源请求为零 | 已有 12 个月下载器与独立分段对照。正式首批核对实际源页数、分月行数、候选复用及待核月份 |
| 原值保留及独立写入 | 四列和合法空值逐项读回，超精度、缺列、重复键拒绝，目标保留 | 正式四列与源样本对应，物化和检查均为同一个指数月份 |
| 失败恢复 | 隔离运行覆盖分页中断、部分月份候选已保存、提升后缺事件及目标冲突，记录是否触发重新取数 | 批次失败时以已准备和已发布的月份为依据接续，透过原生运行和检查确认全部有效月份 |

阶段 1 在现有虚拟环境使用临时 instance 和 Lake 验收定义与作业，跑数据集和下载器注册相关 pytest、Catalog／运行合同、Ruff 和隔离定义检查。阶段 2 经批准做方案中的五个单月样本。每个样本按既有实测行数预计一页，共 **5 个逻辑页**。实际发送上限见 §6。满页续取使用隔离用例和已完成的真实年度分页证据验收。阶段 3 先验含 2019-12 前置月份的区间，在首批对账后继续后续区间。已通过的月份和已合格的候选均可续用。阶段 4 验收自动月更和缺口补查。各阶段登记、正式写入和回补分别按审批执行。 [DG 接入 7A](../templates/dagster-dataset-onboarding-template.html#source-contract-budget) · [历史回补规范](../templates/dagster-dataset-onboarding-template.html#backfill)

### 阶段 1 验收结果

- 成分权重专项和下载器回归共 187 项通过，包含本机模拟 HTTP 和临时 Dagster 作业。资产目录、定义字段和检查契约通过受保护启动器的 12 项回归。Ruff、文档校验及临时 instance 的 `dg check defs` 通过。
- 隔离跨年样本一次区间返回 7,000 行满页及 2 行短页，另一用例验证满页后的空尾页。含实际日期的两个候选月份各自发布，两项数据检查通过。缺数据的月份留作待核。同一候选多次发布的额外源请求为零。
- 隔离回归覆盖源请求预算到达后停发、区间下载失败和重取、部分月份候选续用、目标在下载期间改变、原子提升后缺事件的恢复。四个字段按独立样本读回，保留八位小数和合法空值。命令预演只输出冻结清单和批次号。
- 本阶段没有访问正式 Lake 资料、登记正式分区、执行正式 Dagster 作业或开始历史补录。

## 6. 阶段 2 单月作业的请求预算

五个样本共五个独立的指数月，原有样本范围、候选文件写法和两项检查沿用 §3。每个样本在 `ops.raw_tushare_index_weight.config.max_source_requests` 填 `4`，各提交一次。一次实际发送指下载器发出的一次 Tushare 请求，首发、翻页和重试共用这四次。第 4 次收到短页或空尾页且整月结果非空、验证通过时正常发布。仍需下一页或重试时，在发第 5 次前停止，作业报已用完预算，未完成数据不生成候选、物化或通过事件。正常一页的请求预计用 1 次，五个合计预计 5 次、最多 20 次。

| 位置 | 实现和验收 |
| --- | --- |
| `defs/assets/index_weight.py` 与 `defs/io/index_weight_raw.py` | 在 `IndexWeightConfig` 增加可选正整数 `max_source_requests`。经 `publish_index_weight_month()`、`download_index_weight_month()` 传给 `download_index_weight_range()`。移动历史入口已有的计数与发送前取消判断到该下载函数，单月与历史共用。未设置时沿用原分页和重试规则。历史入口仍为每段传入剩余总预算。 |
| `tests/test_index_weight_raw.py` | 使用已有的替身传输和隔离单月作业实测发送。三次重试后第 4 次短页可发布。第 4 次满页还需查下一页，或第 4 次失败还需要重试时，均阻止第 5 次发送。验收核对发送计数、目标文件、物化和两项检查；回归默认分页、历史区间预算和候选恢复。 |

每个已完成样本最多提升一份 Raw 文件，记录一条物化和两项通过检查。逐个样本用当次下载的页账、批次日期和指纹读回，无额外 Tushare 对账请求。中断后有合格 checkpoint 时，按原运行恢复可零请求发布。未取齐且需重新向源请求时，先核对已用次数及剩余总预算，五个样本的首次执行预算不包含自动补跑，追加发送须单独批准。正式发起前检查代码位置加载的新配置、队列和在途分区、凭据存在性，以及正式目录和候选目录同设备。

单次发送沿用下载器默认的 45 秒请求超时。4 次预算下，请求本身累计至多 180 秒，另计队列、退避等待、候选写入、目标文件及两项检查。默认同页退避为 1、2、4 秒，源端返回更长的 `Retry-After` 时等待可能增加。正式样本分别记录这些耗时；阶段 2 的 20 次限制约束发送次数。[下载器配置](../../orchestrator/src/orchestrator/tushare_download/configuration.py) · [退避规则](../../orchestrator/src/orchestrator/tushare_download/retry_policy.py)

2026-12-02 隔离验收验证了第 4 次短页成功、预算内空尾页成功、需要第 5 次翻页或重试时停发、历史候选恢复和默认分页。指数成分权重与下载器相关回归 52 项、受保护资产目录回归 12 项均通过。

### 6.1 正式样本的提交与读回

管理员已批准阶段 2 并完成重载。工作目录为 `/Users/congming/github/goldenshare/lake_console/orchestrator`。以下为本轮临时控制命令，目标为正式 `DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`，仅调用 `http://127.0.0.1:3000/graphql` 的 `orchestrator/__repository__`。

```sh
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-index-weight-stage2.3QE7vLlL/control.py preflight
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-index-weight-stage2.3QE7vLlL/control.py submit <index_month>
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-index-weight-stage2.3QE7vLlL/control.py verify <index_month> <run_id>
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-index-weight-stage2.3QE7vLlL/control.py remaining <first_run_id>
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-index-weight-stage2.3QE7vLlL/control.py summary
```

顺序为 `000001.SH__2019-12`、`000688.SH__2020-07`、`899050.BJ__2022-11`、`000510.SH__2024-09`、`000852.SH__2026-10`。逐个确认正式分区无既有运行或文件，按需登记一个分区，取原生分区配置和标签，再提交一次 `raw_tushare_index_weight_update_job`，明确设置 `max_source_requests=4`。使用历史验收作业的队列优先级 `-1`，该次运行禁止 Dagster 自动重试。首个样本通过后，`remaining` 按同一规则逐个提交和读回后续四个样本。当前样本通过后才提交下一个。若响应不明，先查目标分区的运行记录。失败保留原运行和已通过样本，按 §6 恢复。读回每份文件仅检查 schema、批次日期、行数、唯一键和指纹，再对照对应物化及其两项检查，额外 Tushare 请求为零。

<a id="index-weight-phase-two-formal-acceptance"></a>

### 6.2 阶段 2 正式验收结果

2026-12-02 管理员重载后，正式代码位置为 `LOADED`，验证通过 `d227ad146` 引入的 `max_source_requests=4`。执行前五个目标分区均无登记、运行或 Raw 文件。正式 Raw 和候选目录同设备、可写，正式队列并发为 1，已确认 DG 进程配置 Tushare 凭据。

| 指数月 | 实际批次日 | 行数 | 请求／页数 | 提交到开跑（秒） | 作业耗时（秒） | 正式运行 |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| 上证综指 `000001.SH__2019-12` | 2019-12-31 | 1,538 | 1／1 | 10.277 | 7.673 | [b05704c3](http://127.0.0.1:3000/runs/b05704c3-56c4-4d07-a1f5-4556702acf39) |
| 科创 50 `000688.SH__2020-07` | 2020-07-31 | 50 | 1／1 | 4.858 | 5.685 | [5fbd1eab](http://127.0.0.1:3000/runs/5fbd1eab-79c1-4fbf-a1fd-00d8a419e669) |
| 北证 50 `899050.BJ__2022-11` | 2022-11-30 | 50 | 1／1 | 4.282 | 5.247 | [af601955](http://127.0.0.1:3000/runs/af601955-506c-458d-bf15-c6446bc36da3) |
| 中证 A500 `000510.SH__2024-09` | 2024-09-30 | 500 | 1／1 | 4.105 | 5.594 | [7dc04264](http://127.0.0.1:3000/runs/7dc04264-3c53-43f6-ade8-f309ae587e89) |
| 中证 1000 `000852.SH__2026-10` | 2026-10-30 | 1,000 | 1／1 | 14.009 | 5.582 | [b6c1e146](http://127.0.0.1:3000/runs/b6c1e146-b51e-463b-ba85-71eed3af1b34) |

五个分区各有且仅有一条成功运行，实际配置均为 4 次上限。五个样本均在首个短页结束，合计 5 次发送、5 页、3,138 行、5 份正式 Parquet（合计 28,020 字节）。候选写入时逐值比较四列与当次下载内容。独立读回另核对物理列、唯一键、目标指数、月份、实际批次日、页账行数和文件 SHA-256，均与物化相符。10 条通过的检查分别绑定各自分区本次物化。独立读回没有追加源请求。第 4 次取齐与阻断第 5 次继续由隔离验收覆盖。

Dagster 记录的单次 Raw 步骤含下载、核对候选和发布，实测 0.183–0.821 秒。两项检查所在步骤实测 0.117–0.135 秒。五次运行均无重试，单次 HTTP 和候选写入耗时在现有事件中合并于 Raw 步骤。阶段 2 通过。正式历史回补、自动化开发与启用按相应阶段继续。

## 7. 阶段 4 月更 Sensor 与 7 天补查

指数范围由 `index_weight_indices.csv` 的十个代码和生效月确定。每个自然月最后一天北京时间 19:00 起允许第一次提交。月末当天为第 1 天，第 7 天为月末后第 6 个自然日，周末照常。例如 11 月的数据从 11 月 30 日 19:00 到 12 月 6 日 19:00 各有一次提交机会。当天到点后第一次满足条件的评估提交，队列决定实际开跑时刻。错过某天时，在仍开放的日期中只执行当天的一轮。第 7 天的作业已提交后可继续执行和核对，窗口结束后停止发起该月的新作业。

1. 一个 `raw_tushare_index_weight_update_job_sensor` 指向现有单月作业。按同一评估的动态分区请求先登记选中的 `index_weight_index_months`，再提交对应作业。不读取交易日历，目标月由北京时间和公历计算。用现有运行合同构造器生成请求、分类和 cursor，运行键区分资产、指数月和提交日期，保证反复评估或中断恢复时同一指数月每天最多一次。同分区已有在途的手动或自动作业时等待。
2. 每日只提交缺文件且尚无成功交付的指数。完整下载后的非空 Raw 文件、同分区最新物化及其两项阻断检查通过，合起来才算该指数已完成。空回包或发布前失败留待次日；已有文件、物化和检查证据不一致时列出并交运营核对，避免把有问题的正式文件当作可自动覆盖的缺口。全部就绪即停止该月后续提交。窗口到期仍未达成时列明缺口及失败原因，由运营按原单月入口处理。晚于已验收下载出现的同月新增批次，可使用原单月作业重取该月并按真实日期发布；月更只证明已取齐作业当时可见的分页。
3. `defs/sensors/index_weight_sensor.py` 使用 `quote_data / raw / asset_update` 分类和 `STOPPED` 默认状态。隔离验收时同步《运行合同治理》《资产与任务拓扑》、`tests/test_run_contract_static_gates.py` 定义清单和本数据集 Sensor 测试。正式启用前复查定义、队列和 daemon。首次正式月更记录十只的完成与缺口、实际 Tushare 页数和发送次数、触发与入库时间、文件和对应事件；撤回自动提交时关闭这一个 Sensor，按运行状态处理已提交作业。

| 验收与预算 | 要核对的证据 |
| --- | --- |
| Sensor 评估 | 窗口外和同日已决定的评估不读行情。窗口内每轮最多处理目标月十个键，批量查目标分区最新物化和两项检查的关联、按目标键查在途作业，最多检查十个正式路径是否存在，零 DuckDB 扫描和零 Tushare 预请求。隔离验收记录 Dagster 读取次数、返回记录数及耗时，利用现有批量查询能力，并在阶段 4 开工审计中冻结具体调用上限。cursor 只记目标月、业务日期、已完成或待核指数摘要。 |
| 单月作业 | 首轮最多 10 个作业，七天理论最多 70 个作业，实际跳过已完成或在途的指数。该数字是作业次数。Tushare 发送按实际页数和同页重试计算，阶段 4 开工前用阶段 2、3 的单月结果确定月更源请求预算。每个成功作业最多提升一个文件，留一条物化和两项通过检查。 |
| 隔离及中断恢复 | 用临时 instance、临时 Lake、替身源验收 19:00 前零提交、跨月跨年及周末、部分完成只补缺口、空回包、重复评估、前次在途、登记和提交之间中断、第 7 天仍可提交及第 8 天停止。用真实定义核对同一评估先登记再提交，人工和历史入口仍可调用。正式终验复用当次证据读回，不为对账重复请求源。 |
