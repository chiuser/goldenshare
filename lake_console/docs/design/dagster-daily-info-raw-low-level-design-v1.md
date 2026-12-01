# DG 沪深市场每日交易统计 Raw 详细设计 v1

状态：2026-12-01，[开工前源接口核验](#daily-info-source-audit)通过，日更及[年度历史回补](#daily-info-history)已完成阶段 1 隔离验收、阶段 2 正式小样本验收和[阶段 3 年度试跑](#daily-info-2013-trial-accepted)。本资产镜像 `daily_info` 返回的沪深市场和证券类别统计。产品使用哪些分类见[接入方案](dagster-market-margin-raw-onboarding-plan-v1.md)。

## 1. 资产与独立执行入口

| 对象 | 设计 |
| --- | --- |
| 数据集、资产、分区 | `daily_info`，`raw_tushare_daily_info`，`cn_a_daily_info_trade_days`，`trade_date_partition_raw_daily_info`。 |
| job 和 sensors | `raw_tushare_daily_info_update_job` 仅包含本资产和两项检查。`daily_info_trade_day_sensor` 负责本资产分区，`raw_tushare_daily_info_update_job_sensor` 负责本 job。 |
| 代码落点 | 独立的 `tushare_download/contracts/daily_info.py`、`defs/assets/daily_info.py`、`defs/io/daily_info_raw.py`、`defs/checks/daily_info_checks.py`、`defs/jobs/daily_info_update.py`、`defs/sensors/daily_info_trade_day_sensor.py`、`defs/sensors/raw_tushare_daily_info_update_job_sensor.py`。 |

登记为 `quote` 行情、Tushare Raw 源镜像。Catalog 使用本数据集完整 schema、单日路径和独立分区模型，写入 `PARTITION_FILE_ATOMIC_REPLACE`，事件 `DAGSTER_RUN_ONLY`。sensor tags 分别为 `quote_data/partition/partition_registration` 和 `quote_data/raw/asset_update`，默认 `STOPPED`。即便深圳市场每日交易概况也发布深市数据，本资产仍独立保存此接口的沪深原始汇总，不读取或等待 `sz_daily_info`。其它三个资产的状态不影响本 job。

## 2. 请求和字段

登记 `daily_info` v1 与独立 `http_pro` 绑定。使用共享 `TushareDownloader` 的 `BY_POINT`，传一个日期，源 `trade_date=YYYYMMDD`。正式拉取不填 `exchange` 或 `ts_code`，保留返回的两所、板块和其他分类。内置样本探测限定指定市场分类，源端可选过滤参数不进运营业务参数。日更、最小手工重跑都是一个已登记日。 [Tushare 本地说明 215](../../../docs/sources/tushare/指数专题/0215_市场交易统计.md) · [线上说明](https://tushare.pro/document/2?doc_id=215)

显式字段顺序 `trade_date, ts_code, ts_name, com_count, total_share, float_share, total_mv, float_mv, amount, vol, trans_count, pe, tr, exchange`。`trade_date`、`ts_code`、`exchange` 是非空 `VARCHAR`；`ts_name` 按可空 `VARCHAR` 保存。`com_count`、`trans_count` 用可空 `BIGINT`，其余八个数值字段用可空 `DOUBLE`。市值与成交额用亿元，股本与成交量使用源端的亿股，`trans_count` 在源文档为万笔，`tr` 保留百分数。原有 `NULL`、0、名称和分类代码全部保存。整数列字段类型与空值依据见[真实 HTTP 样本](#daily-info-source-audit)，出现非整数值时保留现场并核查源语义。

日更沿用 `offset/limit` 分页，正式页长 4,000。真实 HTTP 已确认参数生效，三页样本与同日单次完整响应逐行逐列一致。2026-11-26 全日样本为 12 行、12 个唯一键，沪 9 行、深 3 行，14 列齐全；2026-11-27 既有样本为沪 8 行、深 3 行。11-26 比 11-27 多 `SH_REP`，两日都没有 `SZ_A`。11-26 的 `trans_count` 全部为空。保留各日分类变化、合法空值及原物理类型。

## 3. 日更和发布范围

北京时间开市日 08:30 起检查上一交易日，使用 `silver_trade_calendar.SSE`。管理员确认历史上界后，以 `DG_DAILY_INFO_DAILY_START` 配置获批的首个日更日期。配置尚未设置时，两项 sensor 都跳过。日更最多回看 10 个交易日，并按日期顺序推进。先看本资产 readiness 和活动运行，再以 `SH_MARKET`、`SZ_MARKET` 各一个同日源样本候选判断两所是否开始返回。仍通过共享下载器发送，两个样本以已核验的 `trade_date`、`exchange`、`ts_code` 组合发送。任何样本缺失先记源端待核，不把合计行存在当成所有分类齐备。单 tick 最多提交一个本 job，用统一 run key builder 按本资产和显式目标日期去重。cursor 记录本资产目标日和最近一次源观察。阶段 1 的最小 tick 间隔沿用融资融券日更的 300 秒。正式开启前以实际发布时间复核探测窗口。单日手工修复沿用本入口，长停机形成的历史缺口按第 6 节批量处理。

## 4. 校验、发布和恢复

| Check | 对账要求 |
| --- | --- |
| `raw_tushare_daily_info_source_contract_check` | 14 个物理列、顺序、类型与合法空值，包含 `exchange`、`ts_name`、`trans_count` 和 `tr`；同次 `UnitResult.observed_field_sets` 中任一页缺列不能写候选。所有值为 `NULL` 时仍保留原列类型。 |
| `raw_tushare_daily_info_partition_coverage_check` | `trade_date, exchange, ts_code` 非空且唯一，列中日期等于分区。下载完成交付记录数等于文件记录数，按所检查当前日期应有的分类。`SH_REP` 的合法出现或缺失、当前样本中缺 `SZ_A` 不得用固定行数误拦。候选和正式检查使用同一覆盖规则。两所当天均须有记录。按源文档各分类起始日期及早期和近期样本，分别对适用的 `SH_A`、`SH_MARKET`、`SH_STAR`、`SZ_MARKET`、`SZ_MAIN`、`SZ_GEM` 校验。其它源端分类照原样落盘。 |

正式文件 `/Volumes/datasource/data_lake/raw/tushare/daily_info/trade_date=<D>/part-000.parquet`。一个单元完成后，在 `/Volumes/datasource/data_lake_staging/daily_info/run_id=<run_id>/trade_date=<D>/` 写候选和同文件 checkpoint。通过既有 DuckDB 验证后同设备 `os.replace()`，并读回文件 schema、键和指纹。失败只触及本资产。本日未交付或未生成候选可从第 0 页重取；提升后中断依据本文件的 checkpoint 和完整检查复用，再恢复本次分区事件，冲突停止。运行元数据记完整分页、交付行数、分类分布、文件路径与指纹。

## 5. 预算和验收

- 两个已核实开市日为 11 和 12 行 × 14 列。单页容量验证通过时，各样本为 1 个正式下载逻辑请求。以 2 个精确市场样本计算，双方当天已发布时为 `2+1=3` 个逻辑请求。正常结果一份候选、一份正式文件；中断重下载增加相同范围的一日单元；可复用发布时只读一个 checkpoint 和一份文件。
- 每 tick 最多 2 个市场样本任务，先查本资产注册、活动运行、当前 materialization 和同一分区两项 checks，只读 1 份日历文件。单日写入只处理本接口这个日期。用公共 HTTP 限制并实测探测到首个正式可用响应时间、失败重跑、候选/读回、字节与 spill，计算各轮请求与重试。11-26 样本文本 3,324 字节，只作为 MCP 响应体量参照。
- 测试用 11-26 有 `SH_REP` 与 11-27 无 `SH_REP` 两种正常输入；覆盖缺 `tr` 或 `trans_count`、全列空但含正确列、过滤字段串台、同日跨所正常分类、重复分类、满页边界、候选失败及无其它资产可用时的独立运行。
- 获准用 DG HTTP 验证分页、沪深范围及样本读取行为后冻结源合同，按源交付与结果逐列读回验收。汇总与明细等其它数据源仅供后续业务取数，产品计算结果不作为本 Raw 的验收条件。

<a id="daily-info-history"></a>

## 6. 历史取数、年度发布与事件

本节是历史入口。§2 至 §5 的点请求、探测和单日作业负责日更与个别日期的手工修复。管理员确认历史回补从 **2013-01-04** 开始，含当天。这是正式 SSE 日历中的 2013 年首个交易日，与两融汇总和明细的历史起点一致。历史截止交易日待确认，正式回补按已确认范围和 SSE 日历确定目标日。来源目录中 `SH_A`、`SH_MARKET`、`SH_STAR` 的起始日期不同，历史按交易日适用分类验收。

2013-01-04 和 2013-01-07 已在阶段 2 完成正式落盘和验收。2013 年的年度试跑范围与数据核验见[阶段 3 开工审计](#daily-info-2013-trial-audit)。

2026-12-01 的 Tushare MCP 实样按闭区间 `20260701` 至 `20260930` 发一次请求，返回 771 个唯一 `(trade_date, exchange, ts_code)` 键，对应正式日历全部 65 个开市日，每日 11–12 行且两所都有返回。另一次请求 `20261126` 至 `20261127` 得 23 行 14 列，两日分别为 12 和 11 行，与既有单日实样一致。该季度已用[共享下载器真实 HTTP](#daily-info-source-audit)通过 14 列对账。 [Tushare 接口说明](https://tushare.pro/document/2?doc_id=215)

| 步骤与代码落点 | 执行及验收 |
| --- | --- |
| **年度预演**，`defs/jobs/daily_info_history_backfill.py` | 从正式交易日历取一个自然年内获批日期，按年度批量读取已登记日期、最新物化、两项检查与 Raw 文件存在性，形成待补、已通过、异常三个集合。提交配置包含年份和明确的目标日期，作业启动复核差集。已通过日期跳过。 |
| **区间下载**，`tushare_download/contracts/daily_info.py` | 经本接口独立验收后登记历史区间请求，传闭区间 `start_date/end_date`，全取 14 列，历史合同以 `limit=4000` 的单次响应校验完整性。拟按自然季划窗，正式冻结前检查早期和近期整窗，选代表窗口与短窗回包比较业务键及全部字段。返回触顶、缺日、重键或与短窗不一致时暂停该窗，缩短取数范围后重新核验。跨日翻页重叠不能以去重当成完整。 |
| **候选与年度发布**，`defs/io/daily_info_raw.py`、历史作业 | 年度作业中按已验收的区间逐窗准备。在本资产批次的正式 staging，用一个 DuckDB 连接分窗验收源日期、分类、键、列和行数，按日写候选和校验记录。候选通过后同盘原子提升，每日仍交付一份 §4 的正式 Parquet。源窗可覆盖已验收日期，正式写入只处理冻结待补日。历史上界之后的日期交给本资产日更。 |
| **批量登记与事件**，历史作业、`defs/checks/daily_info_checks.py` | 一个自然年提交一个原生作业，按年一次批量登记尚未注册的待补日期。落盘后逐日发原生物化，记录源窗、短回包证明、窗总行数、当日源行数、正式路径和文件指纹。每个发布组一次批量定位新物化 ID、一次按 ID 读回记录。覆盖检查用当日源行数对账当日文件。复用同一次文件审计执行 §4 两项检查，两条检查都绑定该日物化 ID 及本次运行。保持 `DAGSTER_RUN_ONLY`。 |
| **终验及失败处理** | 年度比对日历、注册、正式文件、物化与两项通过检查的日期集合。抽读首末和异常日期。状态以日期集合批量查询，核对正式文件、文件大小及修改时间与两条仍绑定当前物化的通过检查。文件属性变化时重新核对 SHA-256。遇到异常停止当前组，保留现场供核对。重新提交年度缺口时跳过已验收日期，只重新请求仍有缺口的季度窗口。发布、事件登记和终验阶段源请求为零。 |

**成本和验收标准。** 若取数窗为 `Q` 个自然季、正式待补日期 `D` 天、涉及 `Y` 个年份，每季短回包完整的情况下是 `Q` 个逻辑源请求、至多 `Y` 个年度 Run、`D` 份正式文件及物化、`2D` 条检查。以两融范围作比较，`Q=56、Y=14、D=3374`，该计算为两融范围的参照，沪深市场每日交易统计将在历史截止交易日确认后按实重算。正常工作集为当前下载区间（单次完整响应低于 4,000 行）及单日候选，全部已生成候选留在本资产 staging。额外请求、候选与正式字节、峰值内存、排队、事件读写和终验耗时由样本和一个代表年实测。隔离用例同时验证跨所分类变动、休市日、冲突目标、错误物化绑定及状态批量查询；正式按获批小样本、代表年、余下年份推进。 [年度发布实现参照](../../orchestrator/src/orchestrator/defs/jobs/etf_share_size_history_publish.py)

<a id="daily-info-source-audit"></a>

## 7. 开工前源接口核验

2026-12-01 通过临时内存中的 `daily_info` 合同使用共享下载器核验实际 HTTP。正式 DG、Raw 和事件均未写入。完成 12 次有记录的请求，首次请求曾因临时审核脚本记录失败而重取一次。

| 核验 | 结果 |
| --- | --- |
| 单日与分页 | 2026-11-26 以 `trade_date`、`limit=4000` 和 `offset=0` 一次取得 12 个唯一键、14 列。将页长调至 5 后，`offset=0/5/10` 分别返回 5、5、2 行，三页合并与同日完整响应的全部字段一致。 |
| 两市探测 | 同日分别指定 `SH/SH_MARKET` 和 `SZ/SZ_MARKET`，各返回唯一的一行，14 列逐值等于同日完整响应中的相应行。 |
| 季度与拆窗 | 2026 年第三季度单次响应 771 行、14 列，65 个日期与正式 SSE 日历完全一致且每天都有沪深。拆成 7 月 1 日至 8 月 15 日、8 月 16 日至 9 月 30 日分别返回 390 和 381 行，键无重叠，两窗合并与整季的 14 列逐值一致。 |
| 早期分类和整数类型 | 2013-01-04 单次返回 25 个唯一键、14 列，有沪深及 `SH_A`，无 `SH_MARKET` 和 `SH_STAR`。该日 `com_count` 有 3 个空值，`trans_count` 有 8 个非空整数。近期样本的 `trans_count` 全为空。两字段采用可空 `BIGINT`，早期历史不要求今天的沪市合计探测分类。 |
| 无日期与仅分类 | 两种试探都以 `limit=1` 发出，均返回 2026-12-01 的一行。证据仅覆盖单行响应，开发入口按单日更新及获批区间取数。 |

开工前审计覆盖源请求、字段、键和区间交付。该证据用于冻结独立日更及年度作业的源请求合同。正式历史执行前，确认历史截止交易日、核验早期代表区间，并实测一个年度的候选与发布耗时。sensor 开启前核对实际发布时间和正式日更样本。


## 8. 阶段 1 隔离验收与独立审计

验收使用临时 Lake、SQLite Dagster instance 和模拟传输，实际运行共享下载器、按日资产作业及年度作业。真实源接口证据见第 7 节。正式 DG 尚待用户重载，随后使用获批交易日执行正式小样本验收。

| 核对项 | 结果 |
| --- | --- |
| 定义与边界 | 完整代码位置可加载。独立 Raw 资产、动态分区、单日作业、年度作业、两项阻断检查和两个默认停止的 sensor 均已注册。单日作业只选择本资产及其两项检查。 |
| 请求和落盘 | 单日使用无市场或分类过滤的点请求，源就绪探测分别使用沪深合计分类。11 月 26 日和 27 日对应的隔离样本分别保留沪 9 加深 3、沪 8 加深 3。逐列对账 14 列及物理类型，覆盖整列 NULL、早期整数、零值和分类增减。 |
| 失败边界 | 季度返回触顶、缺日期、缺列、缺适用分类、重键、错日期或整数列出现小数时，该窗没有正式文件、物化或检查。冲突文件和绑定到错误日期的检查会阻止继续发布。一个日更分区在原子提升后中断时，已核验的 checkpoint 可供原运行重试使用。 |
| 年度效率 | 243 个模拟交易日使用 1 个年度作业、4 次区间请求、1 次批量分区登记，生成 243 份 Raw、243 条物化及 486 条原生检查。隔离年度作业约 6.25 秒，计时从提交单个作业开始至作业返回，不含真实网络、队列和正式 Dagster 数据库。检查逐条核对了目标日期、最新物化 ID 和运行 ID。发布及终验没有额外源请求。测试内核对 7 次批量物化 ID 查询、6 次批量物化记录读取、1 次批量检查状态查询，均未按日发起。 |
| 日更触发 | 覆盖 08:30 前、休市、尚未配置日更起点、分区未登记、已有运行、已交付及两市样本不齐的阻断。双样本齐全时生成一个带固定日期 run key 的请求。 |

18 项本数据集隔离用例通过。合并融资融券两项 Raw 和共享下载器相关回归共通过 252 项，资产目录治理 12 项与运行契约静态门禁 113 项通过。Ruff 和文档完整性检查通过。

正式历史截止交易日、正式年度的下载和发布耗时，以及 sensor 的实际触发窗口待后续阶段验收。

## 9. 阶段 2 正式小样本验收

管理员已重载正式 DG 并批准阶段 2 的一个日更分区及一个历史小批次。日更选 2026-11-26，复验近期各分类及 `trans_count` 整列空值。历史选 2013-01-04 和 2013-01-07，比较早期的市场分类、可空整数和单次区间交付。正式 SSE 日历确认这三天开市，历史区间内只有这两个交易日。各日分别读取一份 Tushare 点样本作独立对照，三份合计 62 行，每行 14 列。

正式工作目录为 `/Users/congming/github/goldenshare/lake_console/orchestrator`，实例目录为 `/Users/congming/.goldenshare/dagster_home`。执行入口为 `http://127.0.0.1:3000/graphql` 上的 `orchestrator/__repository__` 和正式运行队列。预检确认资产、单日与历史作业、两项阻断检查都加载正常，两个 sensor 均为停止状态，三个分区无正式文件和物化，候选目录与正式 Raw 位于同一文件系统。

先登记 2026-11-26 并提交一个 `raw_tushare_daily_info_update_job`。该日逐列和事件验收通过后，再提交一个 `raw_tushare_daily_info_history_backfill_job`，配置年份 2013、闭区间 2013-01-04 至 01-07、目标日期为两个开市日。历史作业按 LLD 一次登记所需的两个分区，并逐日交付。正式写入限于本资产三个分区的候选、Raw、物化及通过检查。两个 sensor 保持停止。

```sh
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-daily-info-stage2.s1FY4gx0/control.py preflight
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-daily-info-stage2.s1FY4gx0/control.py submit-daily
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-daily-info-stage2.s1FY4gx0/control.py verify-daily
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-daily-info-stage2.s1FY4gx0/control.py submit-history
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-daily-info-stage2.s1FY4gx0/control.py verify-history
```

预计正式作业各发一个逻辑请求，点请求以 12 行短页结束，历史两日预计合计 50 行且一页交付。两个作业共新增三份文件和物化，以及六条检查。终验仅全列读回这三份日文件，共对照 62 行和 868 个字段值，并检查两条结果是否绑定该日物化及该次运行。请求重试会计入实际次数。失败或中断时，先按运行记录、正式文件、候选记录和事件核对已发生的交付，待复核后再决定是否重提，避免重复提交成功的样本。


### 正式验收结果

| 日期 | 沪市行数 | 深市行数 | 正式文件大小 | 物化 ID | 通过检查 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2026-11-26 | 9 | 3 | 2,710 字节 | 8539607 | 2 |
| 2013-01-04 | 8 | 17 | 3,593 字节 | 8539640 | 2 |
| 2013-01-07 | 8 | 17 | 3,600 字节 | 8539641 | 2 |

三份 Raw 的 14 列及 868 个字段值与三个源端点样本逐值一致。2026-11-26 保留了 `SH_REP` 且 `trans_count` 整列为空。两个早期样本每天均保留 3 个 `com_count` 空值和 8 个非空整数 `trans_count`。三份正式文件的指纹、checkpoint 和物化元数据一致。以只读方式直接查询 DG 事件存储，六条检查都是当前分区的通过结果，分别绑定表中的物化 ID 及对应作业运行。

- 单日作业 `e24dba0f-88e0-46db-af00-1a4a8e5dc7f7` 通过。一次 `trade_date=20261126, limit=4000, offset=0` 请求，12 行。作业运行 5.645 秒，提交到结束 8.660 秒。
- 年度入口的小批次作业 `f34f1fc7-a318-452f-8781-05d3a961f1fb` 通过。一次 `start_date=20130104, end_date=20130107, limit=4000, offset=0` 请求，50 行完整短页。下载 0.093 秒，两个日期的落盘与事件发布 0.192 秒，最终对账 0.218 秒。作业运行 0.766 秒，提交到结束 7.407 秒。
- 两个 sensor 在阶段 2 前后均为 `STOPPED`。历史截止交易日及试跑年份在阶段 3 确认。

## 10. 阶段 3 开工审计

本节记录 2013 年候选试跑的开工条件，以及此前评估过的早期年份。

| 候选范围 | SSE 开市日 | 四个区间的源行数 | 按交易日核对的结果 |
| --- | ---: | --- | --- |
| 2006-01-04 至 2006-12-29 | 241 | 560、600、642、600 | 240 天同时有沪深。07-10 只有 `SZ_MARKET` 和 `SZ_SME`。 |
| 2007-01-04 至 2007-12-28 | 242 | 570、600、650、600 | 四个区间的日期集合分别与 SSE 日历一致。每个交易日均有 `SH_A`、`SZ_MARKET` 等沪深记录，无重复键，所有 14 列齐全。 |

初次早期核验按闭区间 `20060104` 至 `20060106` 读取 Tushare，每个开市日均返回 10 行、14 列和 10 个唯一键。沪市每天 8 行，深市每天 2 行。`SH_A` 和 `SZ_MARKET` 的成交额、流通市值每天均有值。

2006 年第一季度的一次完整响应与拆成两段后的 560 行逐值一致。第三季度发现 07-10 缺沪市后，用单日、短区间和沪市 `SH_A` 定向请求复核。共享下载器以同一日为闭区间、`limit=4000` 和 `offset=0` 发出一次请求，仍只有两条深市记录。Tushare 上证指数和浦发银行当日行情均有成交，前后开市日的统计也都有沪市记录。现有覆盖检查会在写第三季度前拦住这个源数据缺口。2007 年用于此前的试跑候选核对。 [当日市场记录](https://finance.sina.cn/sa/2006-07-11/detail-ikftssap1149123.d.html)

2007 年第一季度另用共享下载器在一页返回 570 行、57 个交易日，和 Tushare MCP 的 14 列逐值一致。正式 DG 已加载年度作业和两项阻断检查，运行队列健康，两个 sensor 均为 `STOPPED`。正式 Raw 和候选目录同设备，预检时约有 2.71 TB 可用空间。2006、2007 年目标日期均无既有分区、正式文件、物化或检查冲突。阶段 2 的三份正式文件指纹、物化 ID 和六条绑定检查与原记录一致。2007 年的 242 日目标配置已通过正式 GraphQL 的只读校验。

<a id="daily-info-2013-trial-audit"></a>

### 2013 年候选试跑

历史起点改为 2013-01-04 后，按正式 SSE 日历核对 2013-01-04 至 2013-12-31 的全部 238 个开市日。2013-01-04、2013-01-07 的既有 Raw、物化及四项绑定检查均通过，重新取回的季度响应与这两份 Raw 的 14 列逐值一致。其余 236 天无正式文件或事件冲突。正式 DG 已通过这 236 个目标日的作业配置校验，运行队列健康，两个 sensor 均为 `STOPPED`，候选目录和正式 Raw 同设备。

| 共享下载器请求区间 | SSE 开市日 | 源行数 | 待补分区 |
| --- | ---: | ---: | ---: |
| 2013-01-04 至 03-31 | 56 | 1,400 | 54 |
| 2013-04-01 至 06-30 | 57 | 1,425 | 57 |
| 2013-07-01 至 09-30 | 64 | 1,600 | 64 |
| 2013-10-01 至 12-31 | 61 | 1,525 | 61 |
| 合计 | 238 | 5,950 | 236 |

四个区间各一次请求，每次一页完整返回。各日均为 25 行，14 列齐全，两所及当日适用分类、唯一键和日期覆盖均通过年度作业使用的源校验。四次只读下载合计 1.135 秒，正式作业的排队、落盘及事件耗时以试跑实测为准。

- 管理员已批准 2013 年阶段 3 试跑。通过正式运行队列提交一个 `raw_tushare_daily_info_history_backfill_job`，配置 `year=2013`、`start_date=2013-01-04`、`end_date=2013-12-31` 和 236 个待补目标日。第一季度仍按完整窗口取数，核验窗口后跳过已通过的两天。
- 正常预计四次区间请求、一次批量登记，新增 5,900 行、236 份 Raw、236 条物化和 472 条检查。参考两份早期样本中 3,600 字节的 Raw 和 599 字节的候选记录，按 236 日估算约 0.99 MB。发布及终验阶段额外源请求为零。
- 终验对账全年 238 个交易日和正式分区、文件、物化、476 条通过的检查。核对检查的目标物化 ID，抽读首尾日的 14 列和指纹。阶段 2 的三个样本用于前后对照。遇到源或交付问题按第 6 节核对失败窗口及已交付范围。


### 正式执行入口

工作目录为 `/Users/congming/github/goldenshare/lake_console/orchestrator`，正式实例为 `/Users/congming/.goldenshare/dagster_home`。用原生作业经正式 GraphQL 队列提交，优先级沿用 `-1`。从 SSE 日历及既有交付记录生成 236 个明确目标日，写入范围为这些日期的分区登记、候选、Raw、物化和两项检查。提交前复查窗口、Lake 挂载、候选与正式目录同盘、剩余容量及本资产在途运行。运行异常时按同一运行记录核对已完成日期，再按第 6 节处理。

```sh
PGOPTIONS='-c default_transaction_read_only=on' DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-daily-info-stage3-audit.vfxlfJHj/audit_2013.py
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-daily-info-stage3-audit.vfxlfJHj/control_2013.py submit
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-daily-info-stage3-audit.vfxlfJHj/control_2013.py wait
PGOPTIONS='-c default_transaction_read_only=on' DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg-daily-info-stage3-audit.vfxlfJHj/control_2013.py verify
```


<a id="daily-info-2013-trial-accepted"></a>

### 阶段 3 正式验收结果

2013 年的正式年度作业 `1a0df25e-5a56-423d-8f7d-cc3c5c1f4faa` 通过。作业用 4 次季度请求补齐 236 个交易日，新增 5,900 行、236 份正式 Raw、236 条物化和 472 条通过检查。每个请求均在 `limit=4000, offset=0` 的一页内完整返回，全窗共 5,950 行。第一季度保留既有的 2013-01-04 和 2013-01-07，只发布剩余 54 日。

| 请求区间 | 逻辑请求 | 源行数 | 新增分区 | 下载及源校验（秒） | 落盘、物化及检查（秒） |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2013-01-04 至 2013-03-31 | 1 | 1,400 | 54 | 0.347 | 5.561 |
| 2013-04-01 至 2013-06-30 | 1 | 1,425 | 57 | 0.265 | 5.156 |
| 2013-07-01 至 2013-09-30 | 1 | 1,600 | 64 | 0.320 | 5.131 |
| 2013-10-01 至 2013-12-31 | 1 | 1,525 | 61 | 0.340 | 4.683 |

作业实际运行 22.347 秒，提交至结束 30.973 秒。四个季度下载及源校验合计 1.272 秒，落盘、物化及检查合计 20.531 秒，其余为运行初始化、分区登记和收尾。作业内年度终验 0.158 秒，作业结束后独立只读审计 0.579 秒。新增正式文件共 849,117 字节，候选记录共 141,836 字节。发布和终验阶段没有额外源请求。

独立终验确认 2013 年全部 238 个交易日的分区、正式文件、物化和 476 条通过检查齐备，缺口为 0。新增 472 条检查均在本次运行中产生，并绑定各日最新物化 ID。抽验各季度首末日及 2013-01-07 的共 9 份历史文件，14 列、日期、沪深覆盖、记录数及指纹符合契约。阶段 2 的三份文件指纹、物化 ID 和检查绑定与试跑前一致。两个 sensor 均为 `STOPPED`。

阶段 4 的历史截止交易日和日更衔接仍待确认。
