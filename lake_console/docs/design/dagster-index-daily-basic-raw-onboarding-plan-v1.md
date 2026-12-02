# DG 指数每日指标 Raw 接入方案 v1

更新日期 2026-12-02。指数每日指标 Raw 开发已收尾，阶段 4 代码及隔离验收提交为 `edfaf1dee`。历史补录已通过正式验收，覆盖 2020 至 2025 全年和 2026 年截至 12 月 1 日。2022 年起按自然年提交 Dagster 作业，正常情况下同一次运行完成取数、候选、发布和年度终验。正式 DG 已加载并启用日更 Sensor，首个交易日自动日更待验收。 [年度补录 LLD](dagster-index-daily-basic-raw-low-level-design-v1.md#index-daily-basic-year-history) · [开发收尾及启用记录](dagster-index-daily-basic-raw-low-level-design-v1.md#index-daily-basic-development-closeout) · [2025 年运行记录](dagster-index-daily-basic-raw-low-level-design-v1.md#index-daily-basic-stage-3-2025) · [2026 年运行记录](dagster-index-daily-basic-raw-low-level-design-v1.md#index-daily-basic-stage-3-2026)

## 1. 目标和范围

在 DG 保留 Tushare 指数每日指标的原始记录，并在每个交易日自动更新当天的数据。后续本地指数详情可以按实际行情日读取估值、换手率和市值。交付范围为独立 Raw 资产、检查和运行入口，后续标准化及页面接入另行设计。

| 项目 | 已确认口径 |
| --- | --- |
| 数据集与来源 | DG 数据集 `index_daily_basic`，直接请求 Tushare `index_dailybasic`。Prod 两张表仅作现状与字段对照。 |
| 历史范围 | 以 **2020-01-02** 为共同下限，使用 2026-11-26 和 27 日均返回的 15 个 Tushare 代码。科创 50 从 **2020-07-23** 起，其他 14 个从共同下限起。截止日按获批批次冻结。 |
| 成果 | 一个开市日一份 Raw 文件，保留全部 12 列。历史保存这 15 个代码在相应日期的源记录，日常保留源当日返回的代码。 |
| 执行边界 | 管理员确认每个交易日北京时间 **18:30** 更新当日。现有单日作业已可手动提交，自动触发见阶段 4。历史作业按自然年执行，先在 staging 校验数据，再由该年度作业逐文件原子提升。两条入口共用本数据集的 Raw 合同和文件校验规则。 |

## 2. 来源和覆盖证据

历史每次指定一个 `ts_code`，传该年有效的 `start_date/end_date`。同一指数的一年记录在一次分页序列中取完。日常每次指定一个 `trade_date`，取得当天所有源代码。两种请求都显式传 `fields`、`limit/offset`，页长 3,000 行。实测只传起止日期时源端拒绝，带单个代码的区间请求正常。 [Tushare 官网](https://tushare.pro/document/2?doc_id=128) · [Prod 请求构造](../../../src/foundation/ingestion/request_builders.py#L709)

| 验证 | 结果 |
| --- | --- |
| Prod 历史 | `raw_tushare.index_daily_basic`、`core_serving.index_daily_basic` 逐代码最早日一致。2020 年仅上证综指有记录，其余代码最早从 2025-08-01 开始，其中科创 50、中证 1000、创业板 50 从 2026-09-18 开始。 |
| Tushare 历史 | 2020-01-02、2020-06-30 各 14 个代码，2020-12-31 为 15 个，新增的是科创 50。2026-11-26、11-27 各 15 个，2026-11-28 休市为空。科创 50 按代码查 2026-11-25 至 11-27，逐日各 1 行。 |
| 代码与起点 | 15 个代码逐一核对 Tushare `index_basic.list_date`，清单列在 LLD。沪深 300 和中证 500 各有沪、深两个代码，分别取数和保存。科创 50 的首次实时发布是 2020-07-23，Tushare 年度回包及 7 月 22 日、23 日的单日回包均证实这是本次范围内的第一条每日指标。指数基日用于计算指数，取数下限以正式发布及实际每日指标为依据。 |
| 2020 年度实测 | 项目下载器用 15 次源请求取得 3,512 行。14 个代码各覆盖 SSE 日历的全部 243 个开市日，科创 50 覆盖发布日起 110 个开市日。7 月 22 日、23 日从年度结果抽出的 29 条记录与两次独立单日回包逐列一致。 |
| 分页 | 按 5 行分页实测 2026-11-27 返回 `5 + 5 + 5 + 0`，与独立参考回包的 15 条记录逐列一致。拟用的 3,000 行页长也已用下载器实测，同样取得 15 条，2020-01-02 取得 14 条。 |

## 3. Raw 格式和同步

- 原样保存 `ts_code`、`trade_date`、`total_mv`、`float_mv`、`total_share`、`float_share`、`free_share`、`turnover_rate`、`turnover_rate_f`、`pe`、`pe_ttm`、`pb`。主键为 `(ts_code, trade_date)`。物理日期保留源字符串，目录用 ISO 日期。合法空值与数值原样保留。
- 先从下载器取得全页结果，再检查列、日期、空键和重复键，同日所有返回行一次写成候选。在正式 Lake 外对账通过后，才提升单个完整分区文件。开市日空回包进入待核状态。月底或新指数开始发布造成的行数变化按当天实际返回记录观察。
- 历史按自然年冻结待补开市日和代码范围。单个指数按发布日及批次截止日裁剪区间。一个区间的分页完整结束后保存结果和页账，年度区间取齐后按 `trade_date` 汇成每日候选。发现缺行时，仅该日留待核，对照单日接口须计入获批预算。已验收的日分区跳过，已有文件但交付证据不全时先核对。
- 由只读预演确定年度清单。正式执行只提交一个年度 Dagster 作业，按代码取齐年度区间，合成日候选，逐日写正式 Raw、记录物化及两项检查，最后批量对账。全年共享一个进程和 DuckDB 连接，发布与终验阶段源请求为零。中断后沿用原批次，续用已完成区间、候选及有效交付记录。 [年度执行与恢复](dagster-index-daily-basic-raw-low-level-design-v1.md#index-daily-basic-year-history)

2021 年的 15 次源请求和 243 份候选准备合计 8.96 秒。此前把发布拆成 243 个串行日作业，48 分 13 秒主要花在逐次排队和启动。新方案保留每日一个 Raw 文件和每日独立验收，把调度、进程和年度清单的读取合并到一次执行。完整年度从提交到终验的目标是 **5 分钟以内**，包含排队，以全年负载实测验收。 [2021 年耗时记录](dagster-index-daily-basic-raw-low-level-design-v1.md#index-daily-basic-stage-3-2021-acceptance)

## 4. 推进和验收

| 阶段 | 交付与通过条件 |
| --- | --- |
| 1. 独立 Raw 开发及隔离验收 | 完成单日和年度下载、独立清单、单日发布作业及两项检查。覆盖发布日边界、满页续取、缺页、代码或日期错误、重复键、按日合并及中断接续。验证发布候选的源请求为零，在临时 DG 和临时 Lake 读回 12 列并核对物化和检查。 |
| 2. 正式样本验收 | 用独立作业依次验 2020-01-02、2020-12-31、2026-11-27。每个样本最多发送 4 次，包括源重试，合计最多 12 次。核对 14、15、15 行、实际代码和各列值，每日保留一条物化和两项通过检查。异常即停，复核本次运行证据后再处理。科创 50 首日及年度、单日取值一致性使用已有源端实测。 |
| 3. 年度正式补录 | 2020 至 2025 全年及 2026 年截至 12 月 1 日均已通过独立验收。年度执行按获批截止日冻结，正常每年一个作业，通常 15 次源请求，首轮最多 60 次，含重试。 |
| 4. 自动日更 | 接入一个 Sensor，按 SSE 交易日历从北京时间 18:30 起提交当日单日作业。开发时同步运行合同、资产与任务拓扑及 Sensor 静态测试。隔离验收覆盖交易日、休市、未到点、重复评估和源端空回包。启用后以首个获批交易日的自动作业验证实际取数日期、正式文件、物化及两项检查。 |

首次正式样本之前须核对当前 Tushare 凭据可用、正式 Dagster 加载的版本、队列并发和两处文件系统。实际登记、正式样本、历史回补由运营分别批准。实施落点、隔离与正式验收的证据要求见 [LLD](dagster-index-daily-basic-raw-low-level-design-v1.md)。[DG 接入模板](../templates/dagster-dataset-onboarding-template.html#source-contract-budget)

阶段 1 的历史记录验证了年度准备及当时的发布流程。科创 50 发布前后的两个候选分别读回 14 行和 15 行，历史发布与重放的源请求次数为零。 [隔离验收记录](dagster-index-daily-basic-raw-low-level-design-v1.md#阶段-1-隔离验收记录)

阶段 2 的三个正式样本各发送一次源请求，共写入 44 行和三份 Raw 文件。三个分区的 12 列核对、物化及六项检查均已通过。 [正式样本验收记录](dagster-index-daily-basic-raw-low-level-design-v1.md#index-daily-basic-stage-2-acceptance)

阶段 3 的 2020 年首批实际发送 15 次源请求，新增 241 份 Raw 文件、3,483 行。发布和终验的源请求为零。全年 243 个开市日、3,512 行、486 项通过检查已对齐。 [2020 年首批执行清单](dagster-index-daily-basic-raw-low-level-design-v1.md#index-daily-basic-stage-3-first-batch) · [2020 年首批执行记录](dagster-index-daily-basic-raw-low-level-design-v1.md#index-daily-basic-stage-3-2020-acceptance)

2021 年实际发送 15 次源请求，正式发布 243 日、3,645 行。15 个指数均覆盖全年 243 日，486 项检查通过。发布和终验的源请求为零。 [2021 年批次执行清单](dagster-index-daily-basic-raw-low-level-design-v1.md#index-daily-basic-stage-3-2021) · [2021 年批次执行记录](dagster-index-daily-basic-raw-low-level-design-v1.md#index-daily-basic-stage-3-2021-acceptance)

新年度作业以同等规模完成一次隔离运行，约 10 秒产生 243 份 Raw 文件、243 条物化和 486 项通过检查。取齐后使用零请求额度重放通过，未重复写文件或补记事件。 [全年隔离验收](dagster-index-daily-basic-raw-low-level-design-v1.md#index-daily-basic-annual-isolated-acceptance)

2022 年只提交一次年度作业。15 次源请求取齐 15 个指数，逐日发布 242 份 Raw 文件、3,630 行、242 条物化和 484 项通过检查。发布和终验新增源请求为零。含正式排队的总耗时为 48.53 秒，独立只读验收通过。 [2022 年正式执行与独立验收](dagster-index-daily-basic-raw-low-level-design-v1.md#index-daily-basic-stage-3-2022-acceptance)

2023 年年度区间保存 3,628 行。10 月 31 日、11 月 1 日分别以单日方式复核，Tushare 各返回 14 行，均缺中证 500 深圳代码 `399905.SZ`。首轮交付停在正式发布前，保留了 240 份日候选和两笔复核页账。 [2023 年运行记录](dagster-index-daily-basic-raw-low-level-design-v1.md#index-daily-basic-stage-3-2023)

管理员批准仅对这两个日期按实际 14 行发布，并记录日期、缺失代码和单日复核页账。沿用原年度批次完成发布，新增源请求为零。242 份 Raw、3,628 行、242 条物化及 484 项检查均通过独立验收。未来新缺口仍须逐项复核和批准。 [正式发布与验收](dagster-index-daily-basic-raw-low-level-design-v1.md#index-daily-basic-stage-3-2023)

2024 年共发送 15 次年度区间请求和 4 次单日复核。经管理员批准，按实际数据发布 242 份 Raw、3,625 行，242 条物化和 484 项检查通过独立验收。8 月 28 日保存 13 行，10 月 15 日、11 月 29 日、12 月 2 日各保存 14 行，五条缺口逐日留证。正式发布用时 36.78 秒，新增源请求为零。 [2024 年运行记录](dagster-index-daily-basic-raw-low-level-design-v1.md#index-daily-basic-stage-3-2024)

2025 年经 15 次年度区间请求和 24 次单日复核，按已批准的 31 条源端缺口发布。全年 243 份 Raw、3,614 行、243 条物化及 486 项检查通过独立验收。正式发布续跑用时 40.58 秒，新增源请求为零。 [2025 年运行记录](dagster-index-daily-basic-raw-low-level-design-v1.md#index-daily-basic-stage-3-2025)

2026 年截至 12 月 1 日共发送 15 次年度区间请求和 3 次单日复核。经管理员批准，三天七条已确认的源端缺口按实收行数发布并留证。正式发布续跑用时 38.03 秒，新增源请求为零。独立验收确认 220 份 Raw、3,293 行、220 条物化及 440 项通过检查，其中 11 月 27 日沿用已验收的文件和事件。 [2026 年运行记录](dagster-index-daily-basic-raw-low-level-design-v1.md#index-daily-basic-stage-3-2026)

## 5. 自动日更设计

管理员已确认每个交易日北京时间 **18:30** 更新当天。18:30 是允许提交的时间，实际提交在到点后的第一次可用评估，执行受 DG 队列影响。Tushare 官网未公布这个接口的具体出数时刻，首个正式交易日验证 18:30 后能否取得当日数据。 [Tushare 指数每日指标](https://tushare.pro/document/2?doc_id=128)

Sensor 按现有 SSE 交易日历判断当天是否开市，缺少当日分区时随作业请求登记。已有文件及两项通过检查的日期跳过，文件或事件不一致时交给运营核对。同日只自动提交一次。空回包不发布，作业失败保留日志，运营在源恢复后用现有单日入口重跑当日。恢复服务后只为当前自然日发起新请求，Dagster 已保存的作业请求沿用原日期接续。错过且未提交的日期由现有单日入口处理。 [详细设计和验收](dagster-index-daily-basic-raw-low-level-design-v1.md#index-daily-basic-daily-sensor)

`raw_tushare_index_daily_basic_update_job_sensor` 在 DG Automation 的定义分类为 `goldenshare/sensor_domain=quote_data`、`goldenshare/sensor_target_layer=raw`、`goldenshare/sensor_role=asset_update`。行情数据域沿用资产目录，分类按最终触发的 Raw 更新作业确定。新定义、默认停止状态和运行约定已同步到《运行合同治理》，交易日历、当日分区、单日作业和两项检查的关系已同步到《资产与任务拓扑》，静态测试已登记新 Sensor。 [运行合同治理](dagster-run-contract-governance.html) · [资产与任务拓扑](../architecture/dagster-asset-job-topology.html) · [LLD 变更和验收清单](dagster-index-daily-basic-raw-low-level-design-v1.md#index-daily-basic-sensor-contract)
