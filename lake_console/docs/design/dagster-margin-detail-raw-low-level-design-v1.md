# DG 融资融券交易明细 Raw 详细设计 v1

状态：2026-11-30，融资融券交易明细 DG Raw 已完成隔离验收和 2026-11-27 正式单分区验收。两条明细 sensor 已启用，首次自动日更待观察。原始数据范围与业务指标见[接入方案](dagster-market-margin-raw-onboarding-plan-v1.md)。

## 1. 资产与独立执行入口

| 对象 | 设计 |
| --- | --- |
| 数据集、资产、分区 | `margin_detail`，`raw_tushare_margin_detail`，`cn_a_margin_detail_trade_days`，`trade_date_partition_raw_margin_detail`。同一交易日内全部证券完成分页后提交一个文件。 |
| job 和 sensors | `raw_tushare_margin_detail_update_job` 只选本资产与两项 checks。`margin_detail_trade_day_sensor` 注册本分区，`raw_tushare_margin_detail_update_job_sensor` 只调度本 job。 |
| 代码落点 | 独立的 `tushare_download/contracts/margin_detail.py`、`defs/assets/margin_detail.py`、`defs/io/margin_detail_raw.py`、`defs/checks/margin_detail_checks.py`、`defs/jobs/margin_detail_update.py`、`defs/sensors/margin_detail_trade_day_sensor.py`、`defs/sensors/raw_tushare_margin_detail_update_job_sensor.py` 和 `defs/source_readiness/margin_detail.py`。 |

登记为行情数据 `quote`、Tushare Raw 源镜像，来源为 Tushare 直取，写入与事件策略分别为 `PARTITION_FILE_ATOMIC_REPLACE`、`DAGSTER_RUN_ONLY`。Catalog、schema metadata、分区和路径在本资产的开发提交内同步登记。注册与更新 sensor 使用 `quote_data/partition/partition_registration`、`quote_data/raw/asset_update` 两组既有 tags。认定明细完成只依赖本接口的源响应、覆盖和本资产记录，汇总 `margin` 和其余两项均无运行依赖。Prod 历史证据只供文档对照。

## 2. 下载单元与字段合同

使用共享 `TushareDownloader`，登记 `margin_detail` v1 和独立 `http_pro` 绑定。日更单元为 `BY_POINT` + 一个 `YYYY-MM-DD`，实际 `trade_date=YYYYMMDD`。正式更新不按 `ts_code` 筛选，保留现行源端返回的沪深京股票和 ETF 等证券。`ts_code` 只供私有发布样本及获批验证使用，不进入运营补录入口。历史起点见第 9 节，区间下载的只读核验见[第 10 节](#margin-detail-range-probe)。 [Tushare 本地说明 59](../../../docs/sources/tushare/股票数据/两融及转融通/0059_融资融券交易明细.md) · [线上说明](https://tushare.pro/document/2?doc_id=59)

- 字段严格按 `trade_date, ts_code, name, rzye, rqye, rzmre, rqyl, rzche, rqchl, rqmcl, rzrqye` 显式请求。`trade_date` 和 `ts_code` 是非空 `VARCHAR`，`name` 可空 `VARCHAR`。八个可空数值字段采用 `DOUBLE`，保留原单位、合法空值和小数。`rzye`、`rqye`、`rzmre`、`rzche`、`rzrqye` 用元，`rqyl`、`rqchl`、`rqmcl` 保存源数量。`name` 列缺失、`name=NULL` 两种情况分别验收。
- 分页用 `limit=1000`、`offset` 从 0 递增 1000。该页长已有 [2026-07-30 真实分页对账](../../../docs/datasets/margin-detail-low-level-design-v1.md#7-2026-08-0203-历史证据)。检查 `UnitResult.termination.all_scopes_complete`、已接收页数、末页 offset 和行数。各页必须包含同一组 11 个字段，通过列名映射到固定物理顺序。任何缺列、额外字段或未完成分页的单元均不可发布。真实 11-27 样本覆盖短页，整页后的空页终止由隔离测试验证。
- 2026-11-27 已获批全日请求返回 4,492 行、4,492 个唯一业务键，沪 2,019、深 2,119、北 354，日期一致、11 列齐全。MCP 文本约 1.01 MB，数值不是 Parquet 字节数或 DG 稳态内存。未分批的一次 MCP 结果不能证明同一日 `limit/offset` 无漏页，当期分页须用该获批样本作为键对账目标。
- DG 共享下载器对 11-27 实际请求 5 页，offset 为 0、1000、2000、3000、4000，各页为 1000、1000、1000、1000、492 行，同日另一次两列键查询与分页键集完全一致。每页均为同顺序的 11 列，`name` 在该日无空值，`rqye` 和 `rzrqye` 各有 548 个小数，全部源数值的 `DOUBLE` 往返对账无差异。带 Python 分配跟踪的单日下载耗时 2.678 秒，Python 跟踪峰值 20,208,462 字节，以此记录样本，进程总内存及正式时长另测。

## 3. 日更与覆盖判断

本资产的独立更新 sensor 从北京时间 08:30 起检查开市日。日期来自已有 `silver_trade_calendar` 的 `SSE pretrade_date`，先登记本资产目标分区，再按批准范围取最早未就绪日期。正常开市日只更新上一交易日。已匹配当前分区成功证据、存在活动本 job、尚未到窗口均结束当轮，无外部 API 请求。自动提交使用 `build_asset_update_run_key(subject="raw_tushare_margin_detail", unit_id=D)`，每 tick 最多发一个本 job。cursor 保留该日期最近的探测时间与市场状态。两 sensor 初始 `STOPPED`。

以 2026-11-27 已核实的沪、深、北代表证券 `600000.SH`、`000001.SZ`、`920992.BJ` 作为首批探测候选。探测使用同一下载器的 `BY_OBJECT_POINT`，每次只查一个 `ts_code`，核对日期、证券代码与字段。启用前复核样本资格，缺样本只阻止当轮自动提交。初次仅登记上一开市日，此后按已登记起点与最近 10 个开市日的交集处理最早缺口。初始探测窗口 08:30 至 09:30，间隔 300 秒，开始时间为管理员要求，间隔及收尾参照同一明细接口[已有生产规则](../../../docs/datasets/margin-detail-low-level-design-v1.md)。窗口之外可人工补取，实际自然到齐时间待启用后观察。三样本共享同一 tick 时限，按 Dagster sensor 超时为最后一次 HTTP 调用预留现有单请求超时，没有剩余预算时暂停下一请求。

市场探测只判断各市场是否开始返回。正式资产独立完成所有分页，核对目标日、唯一键、应发布市场和源端交付数。若全日仍缺应有市场，本日文件不发布。4,492 行只用于预算及验收样本。交易所汇总可能包含已调出标的余额，不能要求本明细加总与汇总相等。若以后出现市场内部晚补数据，须取得同日完整源证据再制定扩大覆盖规则。

## 4. 校验、写入和恢复

| Check | 对账要求 |
| --- | --- |
| `raw_tushare_margin_detail_source_contract_check` | 检查 11 个物理列、顺序、类型及可空规则。利用 `UnitResult.observed_field_sets` 写候选前检查每页字段。`rqchl` 或 `name` 缺列失败，历史 `name=NULL` 保留。`rqye`、`rzrqye` 的小数按源浮点类型逐值对账。 |
| `raw_tushare_margin_detail_partition_coverage_check` | 核对 `trade_date, ts_code` 非空且唯一、日期等于分区、同次下载的分页结束证明和交付行数、应发布市场是否出现，并与正式文件行数对账。应用业务 A 股过滤不进入 Raw。 |

正式文件 `/Volumes/datasource/data_lake/raw/tushare/margin_detail/trade_date=<D>/part-000.parquet`，候选和 checkpoint 位于 `/Volumes/datasource/data_lake_staging/margin_detail/run_id=<run_id>/trade_date=<D>/`。先核对候选与正式目录在同一设备且有可用空间。下载结果交由 Pandas 列式登记及现有 DuckDB 连接处理，用 DuckDB 集合操作检查字段、日期、重复键、市场、全部字段值和行数，再同设备原子提升。checkpoint 保存所属运行、文件指纹、发布前意图及读回完成状态。checkpoint 前中断从第 0 页重新取数。已记录的候选或已提升文件按同分区 checkpoint 校验后复用，指纹冲突停止。独立 job 允许人工重试一个已登记交易日。正式元数据记录请求数、页、末页 offset、行数、市场、路径和指纹，同分区的 checks 对应本次 materialization。

## 5. 预算和验收

- 4,492 行 × 11 列，1,000 行页长的预算为 `1000×4+492`，即 5 页。每轮发布探测最多 3 个精确证券样本，三样本都到时日更路径为 `3+5=8` 个逻辑请求。每个逻辑页默认最多 4 次发送，样本负载下 5 页最多 20 次正式下载发送，另计有界探测。超过 5 页属于可测的数据增长并继续按合同分页；每个运行的请求预算、峰值内存、Parquet 字节和 deadline 用获准实际 HTTP 样本冻结。仅在单日 `UnitResult` 与该日候选内占用内存。当前留存的 MCP 文本大小不充当 spill 或磁盘上限。
- 每个 tick 只读一份已有日历文件，最多核对 10 个分区的最近 materialization、同分区 2 项 checks 与文件指纹。只查最早待处理日最近一次运行，并最多探测其 3 个证券。按窗口和间隔，完整一小时最多 13 轮、39 个逻辑样本查询，实际受就绪和 tick 超时约束。中断前没有可核验 checkpoint 时，重来约 5 个逻辑页和一份候选；已提升匹配时恢复只读 1 个 checkpoint 和 1 个文件。正常验收再核对源记录和正式文件的全列值。
- 隔离测试覆盖满页续取、正常短页、整页终止空页、页字段漂移、少 `name` 或 `rqchl`、2018 年 `name=NULL`、ETF 带小数、交易所单边提前发布、重键、错日、零结果、取消与同日续跑。明确检查 4,492 行样本全部列能按键读回，市场分布和键值与独立样本对账。
- 已使用获准的同日 HTTP 分页与独立单次键请求对账，记录样本下载时长。MCP 的已核实结果用于对照，首次正式写入在另行批准后验收。

## 6. 开发审计

| 验收项 | 结果 |
| --- | --- |
| 源请求与分页 | 2026-11-27 的 5 个分页请求得到 4,492 个唯一业务键，沪 2,019、深 2,119、北 354。独立的同日两列查询没有多出或漏掉一个键。每页包含 `name` 等全部 11 列。 |
| 隔离写入 | 将本次真实下载样本经实际共享下载器登记和隔离 Dagster job 写入临时 Parquet，逐键核对 49,412 个字段值，全部一致。两项 blocking check 对应同一日期并通过。文件 232,177 字节，隔离 job 耗时 0.418 秒，单文件独立读回和逐值复核耗时 0.023 秒。 |
| 日更与隔离 | 全项目定义加载校验通过，明细 job 仅选择本 Raw 与两项检查。测试覆盖周一取周五、08:30 前不探测、三样本分阶段到达、单 tick 超时、错误日期、重复键、后页缺列、空页终止和下载中途失败。 |
| 恢复 | checkpoint 提交前中断重取全日，提交后同设备提升前后均可恢复。隔离实样按已完成运行重跑耗时 0.184 秒，保留原文件且无额外下载。 |
| 正式边界 | 开发阶段仅在隔离环境验收。两条明细 sensor 的定义默认 `STOPPED`，正式单分区结果见第 7 节。 |

明细、汇总和共享下载器回归共 64 项通过，资产目录 12 项、运行合同 113 项均经仓库隔离入口通过。CodeGraph 核对共享下载器、源合同与 Dagster 入口之间的调用及消费边界，本次只增加明细专属合同和实现。

## 7. 2026-11-27 正式单分区验收

管理员已重载并批准只登记和运行 2026-11-27 一次。正式 DG 的 `orchestrator/__repository__` 已加载本资产、单日 job 和两项阻断检查。汇总与明细共四条 sensor 均为 `STOPPED`。SSE 正式日历确认该日开市。预检时未登记该分区，未发现同日运行或正式文件，候选与目标在同一设备且有可用空间。

工作目录为 `/Users/congming/github/goldenshare/lake_console/orchestrator`，使用 `http://127.0.0.1:3000/graphql` 和 job 返回的原生单分区配置与标签。执行和复核命令如下，临时文件在验收后移除。

```sh
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-detail-accept.nuTxiFP9/control.py register
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-detail-accept.nuTxiFP9/control.py launch
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-detail-accept.nuTxiFP9/control.py verify <run_id>
```

只新增 `cn_a_margin_detail_trade_days` 的这个 key，提交一次原 job，按既有预算预计 5 页及一份正式文件。验收核对物理 11 列、目标日、沪深北分布、唯一键及与前期源样本的完整键集一致性，以及同一物化的两项检查。发生提交响应不明时先读回运行记录，失败时保留现场并使用第 4 节的恢复依据。

正式验收通过。同日仅一次运行，状态 `SUCCESS`，从运行开始至结束 7.656 秒。共享下载器实际发送 5 次并完成 5 页，末页 offset 4000。正式 Parquet 为 232,177 字节，含全部 11 个物理列，`name` 无空值。4,492 个业务键均唯一且属于 2026-11-27，沪 2,019、深 2,119、北 354。按排序键计算的摘要与前期同日源样本一致，文件指纹与本次物化一致，两项 check 均对应物化记录 `8464515` 并通过。汇总和明细的四条 sensor 复核均为 `STOPPED`。 [正式运行](http://127.0.0.1:3000/runs/04873033-afbe-4270-995a-6cb0c2847894)

2026-11-30 晚分别只读查询 `600000.SH`、`000001.SZ`、`920992.BJ` 的当日明细，三个请求均为空。正式日历记载 12 月 1 日为 11 月 30 日之后的首个开市日，按源说明次晨约 08:30 开始观察。此次验收期间未登记或运行 11 月 30 日分区。 [Tushare 发布时间](https://tushare.pro/document/2?doc_id=59)

## 8. 正式 sensor 启用

管理员批准启用融资融券交易明细的两条 sensor，按[接入方案第 6 节](dagster-market-margin-raw-onboarding-plan-v1.md#6-启用汇总和明细的四条-sensor)的原生入口执行。启用预检在最近已验收的 11 月 27 日正式 Raw 中复核沪深北三个探测样本，各有一条。下一开市日 12 月 1 日北京时间 08:30 起探测 11 月 30 日的样本，齐备后由原 job 完整分页。

北京时间 20:42 启用后读回两条均为 `RUNNING`。首次自然检查中分区已登记，更新检查处于探测窗口之外。盘点时 DG Raw 和正式分区登记均只有 2026-11-27 一天。

## 9. 历史回补范围

管理员确认从 2013-01-04 开始，衔接已正式验收的 2026-11-27。当前需补至 2026-11-26，共 3,374 个开市日。2013-01-04 的源明细有 276 个唯一键，沪 180、深 96，显式 `name` 列均为空。2023-02-13 的北交所样本 `835185.BJ` 已取到。区间执行和日期分段见[第 11 节](#margin-detail-range-history-backfill)。 [历史范围与源样本](dagster-market-margin-raw-onboarding-plan-v1.md#7-两融历史回补起点)

<a id="margin-detail-range-probe"></a>

## 10. 历史区间下载的只读核验

2026-11-30，管理员要求历史回补使用日期区间。正式 DG 只读盘点确认，2013-01-04 至 2026-11-26 的 3,374 个 SSE 开市日均无融资融券交易明细的分区登记、物化和正式文件。2026-11-27 已正式验收，两个检查均绑定该日物化。

在临时进程中给现有共享下载器合同增加 `BY_RANGE`，用实际 HTTP 传输发出 `start_date`、`end_date`、`limit=1000`、连续 `offset`，显式取原 11 列。两个区间均以短页结束，11 列及值类型齐全，日期和证券键无重复。以下是只读源端样本和既有文件对账结果。 [Tushare 接口文档](https://tushare.pro/document/2?doc_id=59)

| 区间 | 请求与实际结果 | 交易所和字段 |
| --- | --- | --- |
| 2013-01-04 至 01-07 | 1 页 552 行，两个开市日各 276 行 | 每日沪 180、深 96，11 列齐全，552 个 `name` 均为 `NULL` |
| 2026-11-26 至 11-27 | 9 页共 8,984 行，每天 4,492 行。前 8 页各 1,000 行，`offset=8000` 的末页 984 行 | 每日沪 2,019、深 2,119、北 354。11-27 的 4,492 个键与 DG 正式文件的逐日排序键摘要完全一致 |

近期样本的 `offset=4000` 一页同时含 11-27 的 492 行和 11-26 的 508 行。区间可以跨交易日分页，多页累计返回超过 6,000 行，因此历史回补可用一个作业处理多个交易日。范围内必须收完分页，再按 `trade_date` 归并，逐日核对开市日、市场、唯一键和原 11 个字段，仍逐日生成正式文件和两项检查记录。以这两个近期样本计算，按日请求为 `5+5` 页，区间请求为 9 页。区间作业主要减少 DG 调度次数，源端工作量仍随行数增长。现有共享下载器会把一个区间的响应保留到单元完整结束，批次长度须用代表性区间验证更深分页、耗时、内存和中断恢复后再定。

正式实施前还须处理两个现有日更假设。写候选前的源行校验、候选文件和正式文件覆盖检查共用沪深北覆盖条件，历史需按 2023-02-13 分段。分区登记和更新 sensor 以最早登记的日期决定日更窗口，加入早期分区前须把日更从历史日期登记中分离。上述探测只使用临时合同和只读查询，正式下载合同、作业及 sensor 待专项方案落地。

补测 2026-11-25 至 11-27 三个开市日。共享下载器发出 14 个 `limit=1000` 的请求，`offset=13000` 的末页 476 行。三天各 4,492 行，共 13,476 个唯一业务键，11 列齐全；11-27 的证券键摘要再次与正式文件一致。下载用时 5.055 秒，进程下载阶段最大 RSS 为 110,804,992 字节，约 105.7 MiB。此测量包含进程及源数据，未包含 Parquet 写入和 DG 检查。

<a id="margin-detail-range-history-backfill"></a>

## 11. 按日期区间回补融资融券交易明细

### 11.1 日期、请求和执行单元

回补 2013-01-04 至 2026-11-26 的 `raw_tushare_margin_detail` DG Raw。开市日由正式 SSE 日历确定。一份正式 Parquet、一个 Raw 分区、一次物化和两项检查仍对应一个交易日。日更从原正式起点 2026-11-27 开始，由 `raw_tushare_margin_detail_update_job` 和两条明细 sensor 处理。历史入口为独立的 `raw_tushare_margin_detail_history_backfill_job`，通过同一共享下载器工作，不调用汇总 `margin` 的作业、文件、检查或候选逻辑。

1. **一个自然月内的待补区间提交一个 DG 作业。** 运维配置 `start_date`、`end_date`、`target_dates`。起止为该月内的开市日，目标必须与只读差集对应。正式运行前读取日期、已有文件、分区登记、绑定物化的两项检查，并登记缺失日期。文件和检查已齐的日期跳过。共用队列并发仍为 1，历史优先级 `-1`。上一批验收完成后才提交下一批。
2. **一个下载区间初始最多包含 3 个开市日。** 按每个作业闭区间内的完整日历，从早到晚每 3 个开市日切一个下载区间，再标出待补日期。三日参数来自第 10 节实测。全已交付的窗口跳过，部分日期已交付的窗口仍按区间下载，只发布待补日期。月末落在 1 个开市日的尾段仍在同一个月作业内。
3. **共享下载器按一个区间分页。** `tushare_download/contracts/margin_detail.py` 新增 `BY_RANGE`，显式 `start_date`、`end_date` 取闭区间，不加 `trade_date` 或 `ts_code` 过滤。仍采用 `limit=1000` 及 `offset=0,1000…`，保留 11 个源字段，允许已有合同定义的 `name=NULL`。按同一范围取得短页，或在恰好整页时取得终止空页。每页字段、值类型、offset、下载结束及区间行数均核对成功后才交付。`offset` 从当前窗口内累计，新的窗口从 0 开始。
4. **按日归并。** 窗口完整后按 `trade_date` 归并，日期集合等于该窗口的开市日，`trade_date,ts_code` 非空且唯一。2023-02-13 前需有沪、深，2023-02-13 起需有沪、深、北；规则只检查应有市场是否出现，Raw 仍保留源端有效证券记录和 ETF。出现缺日期、错日、缺市场、重键、字段或分页异常时，当前窗口在正式发布前停止，作业记录失败区间和原因。

### 11.2 写入证据、检查和失败处理

- **逐日发布。** `defs/jobs/margin_detail_history_backfill.py` 实现历史原生作业。`defs/source_readiness/margin_detail.py` 解析并校验区间结果。`defs/io/margin_detail_raw.py` 按日接收已分组行，复用明细已有的 DuckDB 固定列投影、源与候选 11 列逐值对账、指纹校验和原子提升。在同一连接内逐日注册和释放 DataFrame，每次只保留一个窗口的下载结果和一个日期的写入对象。候选及当次逐文件校验记录位于 `/Volumes/datasource/data_lake_staging/margin_detail/run_id=<run_id>/trade_date=<D>/`，正式路径为 `/Volumes/datasource/data_lake/raw/tushare/margin_detail/trade_date=<D>/part-000.parquet`。每份文件独立原子发布。
- **分页证据按真实范围记录。** 日更的 `source_page_count`、`last_offset` 表示单日分页。历史物化记录当日 `trade_date`、`source_row_count`、市场、`download_complete`、文件 SHA-256，另用 `goldenshare/source_window` 记录窗口的 `start_date`、`end_date`、`row_count`、`page_count`、`last_offset`、`request_count`。`start_date`、`end_date` 为 `YYYY-MM-DD`。窗口行数用于核对总分页，逐日行数用于对账该日文件。检查需确认该日在窗口内，窗口末页位置可由窗口总行数和页数复算，并确认该日源行数、市场及指纹匹配。窗口数据缺字段或无法对账时检查失败。统计请求时按运行和窗口去重。
- **两项检查沿用原名。** `raw_tushare_margin_detail_source_contract_check` 核对 11 个物理列、类型和非空业务键。`raw_tushare_margin_detail_partition_coverage_check` 核对日期、唯一键、历史或日更的适用市场、相应分页证据与文件指纹。一个窗口的原生作业逐日记录物化，按当批日期批量读取物化后，逐日记录两项检查并明确绑定该日物化 ID。继承原资产、物理 schema、分区集合和 `DAGSTER_RUN_ONLY` 记录方式。
- **失败处理。** 历史作业在发生错误时停止，并记录失败区间、日期和原因。每个窗口记录请求数、页数、已完成日期以及下载、写入和检查耗时。月度对账以正式文件、对应物化和两项通过的检查共同认定完成。文件已存在但物化或检查不齐、文件指纹不符等情况保留现场，列为待核对异常日期。
- **日更日期选择。** `defs/sensors/margin_detail_trade_day_sensor.py` 的 `load_margin_detail_window` 同时供两条明细 sensor 使用。改为从 2026-11-27 开始筛选日更日期和日更已登记分区，覆盖“已登记早期历史分区”的反例。原 08:30 探测时点、探测证券样本和日更分页方式继续使用现有定义。

### 11.3 成本和验收

| 项目 | 计算依据及核验方法 |
| --- | --- |
| 作业和窗口 | 正式 SSE 日历在本范围为 167 个自然月、3,374 个开市日。逐月按 `ceil(月度开市日数 / 3)` 合计 1,177 个初始下载窗口。单月最多 23 个开市日、8 个窗口。若另外先验收 2013-01-04 和 01-07，首月 20 日变为 `2+18`，仍是 7 个窗口，首次执行合计 168 个作业。按执行前的实际缺口重新计算。 |
| 源端请求 | 窗口有 `N` 行时，正常逻辑请求数为 `floor(N / 1000)+1`，含整页时的终止空页。共享下载器每逻辑页最多发送 4 次。以三日 14 页、两日 9 页的近期实测代入，若 23 天都与近期样本同等密度，单月为 `7×14+9=107` 个逻辑请求，单轮最多 428 次发送。该算式是负载样例，实际历史源行数和总页数须按窗口记录。 |
| 内存和文件 | 三日源下载实测峰值约 105.7 MiB。沿用共享下载器现有 2 GiB 单元内存计量、64 MiB 单响应限制及请求超时。新作业常驻明细只与单窗口相关。单日 4,492 行正式样本文件为 232,177 字节，同密度 23 日约 5.1 MiB 正式文件内容，候选、当次校验记录和 DG 记录另计。运行前核对正式挂载、同设备与可用空间。 |
| 失败核对和终验 | 每月批量读取最多 23 天的登记、物化及检查状态，抽读首尾文件。作业失败时，用同一份月度对账清单区分已交付、未交付和异常日期。完整交付为 3,374 份文件和物化、6,748 项通过的检查。终验用日历、正式文件和两项检查通过日期做集合对账，并抽查历史起点、北交所边界和最近高行数日期。 |

**开工前审计结论。** 区间和跨日 offset 已有真实证据，原生多分区事件方式已在汇总正式验证，明细自身的候选校验和原子写入可复用。用 CodeGraph 和真实代码核对了下载合同 → `source_readiness/margin_detail.py` → `publish_margin_detail_day` / `_write_candidate` → `margin_detail_checks.py`，以及 `load_margin_detail_window` 的两个 sensor 调用方。当前覆盖检查用单日行数复算分页，历史分支须用第 11.2 节的窗口总行数及日期分段规则。设计具备进入开发和隔离验收的条件。全范围正式执行预算还需实测包含落盘、事件和检查的月度耗时，并核对当期运行窗口及源端配额。

| 阶段 | 验收条件 |
| --- | --- |
| 实现和隔离验证 | 验证请求只发闭区间参数，跨日页、短页和整页后的空页均能正确结束。正向样本覆盖 2013 年早期沪深数据和合法空名。反例覆盖错误 offset、跨页重键、缺交易日、上线日缺北交所、缺 `name` 列、窗口行数与单日行数混用和正式文件与事件不一致。验证发生异常的窗口停止发布、已交付日期可读取以及两项检查均绑定当日物化。两个日更 sensor 加入历史分区后仍从原日更日期选择。用获准真实两日样本核对 2023-02-10 和 02-13 的完整市场覆盖，验证历史边界。 |
| 最小正式验收 | 隔离通过并由管理员重载 DG 后，先验收 2013-01-04 和 01-07 两日。按实样预期一个 DG 作业、一个区间请求、552 行、两份各有 11 列的文件、两条物化和四项检查。两日按沪深覆盖，所有 `name` 保留 `NULL`。随后验收 2013 年 1 月剩余 18 日，核对同一次作业的多窗口进度并测量正式耗时。 |
| 代表性负载与正式推进 | 在进入全范围前，使用三日高行数样本完成隔离写入与事件验证，实测峰值内存、磁盘与用时。结合首月正式运行测得的调度开销复算月度预算，再按月逐批推进。每批通过原生作业和文件、检查对账后提交下一批。 |

### 11.4 阶段 1 开发验收

新增独立的 `raw_tushare_margin_detail_history_backfill_job`，在同一个 DG 作业内按最多三个开市日的区间下载和逐日发布。检查按窗口总行数复算分页，按当日源行数对账该日文件，并对该日物化分别记录原有两项检查。日更日期选择从 2026-11-27 开始。输入、代码和测试复核覆盖区间参数、跨日页、短页、整页后的空页、各日期的适用市场、合法空名称、错误页位移、重键、缺日期、异常停止和已交付日期识别。

上线日期边界通过共享下载器真实只读核验。2023-02-10 至 02-13 共 7 页 6,715 行，2 月 10 日沪 1,645、深 1,700，2 月 13 日沪 1,645、深 1,700、北 25。两个开市日覆盖和 11 列均通过，下载和区间校验耗时 2.179 秒。

使用全部处于待补范围的 2026-11-24 至 11-26 做三日高行数验收。真实下载为 14 页、13,476 行，区间首尾均返回，每天 4,492 行，耗时 4.131 秒。在临时 DG 和临时 Lake 重放这份源响应，从共享下载器进入正式作业实现，三份 Parquet 合计 688,075 字节，按键对账 148,236 个字段值一致。六项检查均通过并绑定对应日期的原生物化。隔离作业整体 0.570 秒，其中写入和物化 0.114 秒、检查 0.047 秒，进程峰值 RSS 为 371 MiB。该进程内存包含测试夹具和 DG 运行环境。上述耗时分别对应真实源读取与隔离作业，正式 DG 入队及整月耗时在阶段 2 和 3 验收。

阶段 1 审计通过。融资融券交易明细、融资融券交易汇总和共享下载器共 255 项隔离回归通过。受保护的资产目录 12 项及运行合同 113 项通过。本地定义验证已识别明细历史作业、原日更作业、两项检查和两条明细 sensor。正式 DG 重载和两日写入验收进入阶段 2。

### 11.5 阶段 2 正式两日验收

管理员已重载正式 DG 并同意继续推进。工作目录为 `/Users/congming/github/goldenshare/lake_console/orchestrator`，正式实例为 `/Users/congming/.goldenshare/dagster_home`，操作入口为 `http://127.0.0.1:3000/graphql` 中的 `orchestrator/__repository__`。本批目标为 2013-01-04 和 2013-01-07，提交一个 `raw_tushare_margin_detail_history_backfill_job`，沿用优先级 `-1` 和正式队列。执行前确认新作业、两项检查、两条明细 sensor 可读，核对 SSE 开市日、正式文件与事件、候选目录同设备及可用空间，保存 2026-11-27 文件指纹和现有物化、检查 ID。

```sh
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-detail-stage2.lFlOkpAx/control.py preflight
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-detail-stage2.lFlOkpAx/control.py accept
```

按预检清单登记尚未登记的两日，用固定标签提交一次原生作业。预期一次区间请求、1 页 552 行，逐日各 276 行、沪 180 与深 96，11 列齐全、`name` 全为空。正式作业写两份文件、两条物化及四项检查，校验文件指纹、证券键摘要和检查所绑定的物化 ID。结束后批量核对 2013 年 1 月的日历及缺口，记录实际耗时。若提交结果不明，先按本次标签只读查询原生运行。作业失败时保留现场和失败原因。控制文件及临时读回记录于验收后清理。

2026-12-01 北京时间 00:01，阶段 2 正式验收通过。登记两个日期后只提交了一个原生作业，状态 `SUCCESS`。共享下载器实际发出 1 次区间请求，取回 1 页 552 行。两日正式文件均有 11 个物理列，证券键摘要与第 10 节真实源样本一致，文件指纹与各自物化记录一致。四项 blocking check 均通过并绑定对应日期的物化。 [正式运行](http://127.0.0.1:3000/runs/386c1d02-a6e0-4726-870f-1c5ac174c680)

| 交易日 | 沪市行数 | 深市行数 | `name` 为空的行数 | 文件字节数 | 物化记录 ID |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2013-01-04 | 180 | 96 | 276 | 16,053 | 8484604 |
| 2013-01-07 | 180 | 96 | 276 | 15,994 | 8484606 |

源下载耗时 0.298 秒，写入及物化 0.076 秒，检查 0.074 秒。DG 作业实际运行 0.603 秒，从入队至结束 6.732 秒。复核既有 2026-11-27 正式文件、物化和检查记录一致，两条明细 sensor 均为 `RUNNING`。2013 年 1 月 20 个开市日中，本批验收 2 日，阶段 3 待补 18 日。
