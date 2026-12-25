# DG 同花顺板块日线行情低层设计 v1

2026-12-12 M6 已启用日更，12 月 14、15 日自动交付待验收 · `ths_daily` · [接入方案](dagster-ths-daily-onboarding-plan-v1.md) · [源字段](../../../docs/sources/tushare/股票数据/打板专题数据/0260_同花顺板块指数行情.md) · [Tushare 接口说明](https://tushare.pro/document/2?doc_id=260)

## 1. 资产与调用链

正式 DG 已加载同花顺板块日线行情的两层资产与单日作业，分区登记和日更传感器均已启用。路径相对 [orchestrator](../../orchestrator/src/orchestrator)。复用[每日涨跌停名单](dagster-limit-list-d-onboarding-low-level-design-v1.md)的下载、单日文件和作业组织方式，按本数据集定义日期与覆盖。只写 Raw 和 Silver，不生成 Gold，不改 Prod、现有 API 或前端。

| 位置 | 职责 |
| --- | --- |
| [下载合同](../../orchestrator/src/orchestrator/tushare_download/contracts/ths_daily.py)、`contracts/__init__.py`、`dataset_transport_mapping.py` | 登记 `ths_daily`、固定字段和模式，绑定 `http_pro`。沿用现有连接配置和重试策略，不切换 SDK |
| [资产目录](../../orchestrator/src/orchestrator/defs/catalog/lake_assets.py)、`defs/run_contracts/ths_daily.py`、`defs/paths.py` | 在 `board` 组、`QUOTE_DATA` 域登记 `raw_tushare_ths_daily` 和 `silver_ths_daily`，逐层登记来源、列、键、分区模型、检查、性能说明 |
| `defs/partitions.py` 和 [板块分区注册参考](../../orchestrator/src/orchestrator/defs/sensors/dc_board_partition_sensor.py) | 独立动态分区 `cn_a_ths_daily_trade_days`，用交易日历注册范围内的 ISO 日期。分区存在只证明该日期已登记 |
| `defs/{assets,io,jobs}/ths_daily.py`、`defs/checks/ths_daily_checks.py`、`defs/sensors/ths_daily_sensor.py`、`definitions.py` | 前置为上交所开市日历 `silver_trade_calendar`。`raw_ths_daily_update_job` 只更新目标日两层。各层资产名加 `_partition_contract_check`，与资产使用相同分区，Raw 检查通过后再生成 Silver |

正式文件路径为 `/Volumes/datasource/data_lake/{raw,silver}/board/ths_daily/trade_date=YYYY-MM-DD/part-000.parquet`。每层每天一个文件。`trade_date` 在文件中保留源交易日，按层核对类型。用 `hive_partitioning=false` 验证实际列。

### 公共下载组件

正式取数统一参照[每日涨跌停名单的调用](../../orchestrator/src/orchestrator/defs/io/limit_list_d.py#L115)，从 [TushareDownloader.load()](../../orchestrator/src/orchestrator/tushare_download/download_api.py) 取得下载器，在 `with downloader.download(task, control=…, on_progress=…) as stream` 内消费 `UnitResult`。历史初始化、日更和缺日恢复都调用同一个按日下载函数，提交 `DownloadTask("ths_daily", DownloadMode.BY_POINT, points=(D,))`。由日历提供 D，首日为 2020-01-02，历史入口不得另外实现请求或分页。

按[公共组件的设计](dagster-tushare-download-component-low-level-design-v1.html)复用合同注册、参数构造、分页、HTTP 请求、同页重试、取消和进度报告。业务层只决定范围与调度，校验交付结果并写入文件。不得自行调用 HTTP、SDK 或另写下载循环。验收要验证正式注册可解析、真实请求参数和次数、重试时的偏移与取消后无新请求。隔离验证的临时合同和计量代码不进入正式任务。

## 2. 请求和数据合同

按上海时间从 2020-01-01 起选取上交所开市日。首个日期 `2020-01-02` 经[正式日历路径](../../orchestrator/src/orchestrator/defs/paths.py)对应的 Silver 日历核对。历史、恢复和日更都执行相同下限。日期由[单元规划](../../orchestrator/src/orchestrator/tushare_download/unit_planner.py)按 `BY_POINT` 展开，[请求构造](../../orchestrator/src/orchestrator/tushare_download/request_builder.py)转换为 `trade_date=YYYYMMDD`。不传板块代码、市场或起止日期，不查询上一个交易日补昨收。

2026-12-12 只读核验中，无业务参数时返回跨日 3,000 行，只传 881109.TI 返回 3,000 行。单日和区间支持源端取数。默认仅 12 列，显式追加总市值、流通市值、市盈率和市净率后为 16 列。额外请求成交额、名称、市场、分类等仍只有 16 列，不补造其他列。官方单次最多 3,000 行，使用策略 2，从 0 按 3,000 递增，无可靠总数时以短页或空页结束。MCP 与直连通道均已对照同一日整页和缩小页长的多页结果，详见下文。满页必须继续请求。

| 业务含义与字段 | 输入 | Raw → Silver 类型 | 说明 |
| --- | --- | --- | --- |
| 板块代码 `ts_code` | 字符串 | VARCHAR → VARCHAR | 必填，不改后缀 |
| 交易日 `trade_date` | 日期文本 | VARCHAR → DATE | 必填，YYYYMMDD，逐行对应目标日 |
| 开盘 `open`、最高 `high`、最低 `low`、收盘 `close` | 数值 | DECIMAL(24,6) → 同型 | 点位 |
| 昨收 `pre_close`、平均价 `avg_price`、涨跌点位 `change` | 数值 | DECIMAL(24,6) → 同型 | 保留源值，首日不另算 |
| 涨跌幅 `pct_change`、换手率 `turnover_rate` | 数值 | DECIMAL(18,6) → 同型 | 百分数，不除以 100 |
| 成交量 `vol` | 数值 | DECIMAL(30,4) → 同型 | 手 |
| 总市值 `total_mv`、流通市值 `float_mv` | 数值 | DECIMAL(30,4) → 同型 | 元 |
| 滚动市盈率 `pe_ttm`、市净率 `pb_mrq` | 数值 | DECIMAL(18,6) → 同型 | 倍数 |

日期与板块代码组成唯一键。数值均可空，NULL 与零不同。宽度依据[已用的行情模型](../../../src/foundation/models/raw/raw_ths_daily.py)选取，已用 12 月 11 日 HTTP 返回的整数和小数验证两层无损读回。不得静默舍入。若不够，先核对具体字段和样本再修订宽度。

## 3. 历史文件与登记分开验收

大量日期按[直写历史文件的入口](../../orchestrator/src/orchestrator/defs/bootstrap/limit_list_d_history.py)组织，拟在同目录设 `ths_daily_history.py` 和 `ths_daily_history_events.py`。复用单日字段、文件、校验和写入实现。源为 Tushare，Prod 连接及 SQL 均为零。按月控制批次，逐日持久化，避免每个历史日期发一个 Dagster 作业。

1. **文件预演。** 冻结批准的历史截止日 H，取日历区间内实际开市日集合。列出两层路径、冲突、可用空间及样本成本。总行数以各日完整响应之和为准，不能把最近一天乘以历史天数。确认日期与空间后另行批准首日写入。
2. **首日与批次。** 首日核对字段、重复、实际日期、行数、16 列原值和类型。通过后在获准月份内日序处理，每次保留一个交易日的响应。按日记录请求和重试、行数、候选校验、提交版本、完成及未决日期。满页未闭合或整日为空保留该日期待核，不发空文件。页和日期交界检查取消。
3. **文件验收。** 按月对照应有分区集合、两层实际文件及清单。批量核对物理类型、键、行数、日期和版本，定位具体差异日。冲突文件原地保留，按核准范围只修复异常日。未通过的批次不进入事件阶段。
4. **事件登记。** 参照[历史事件入口](../../orchestrator/src/orchestrator/defs/bootstrap/limit_list_d_history_events.py)，另行预演缺少的分区、物化及分区检查事件。核准后先做首日读回，再按月份登记已验证版本。按资产、日期、文件版本和检查名核对已有事实，按批记录进度，恢复时跳过匹配事实。错版先查证，不删除旧事件，不为缺失文件登记通过。最后按集合批量比对缺失、多余和错版，不逐日反复查询所有事件。

## 4. 日更与用量

按[官方发布时间](https://tushare.pro/document/2?doc_id=260)，19 点 20 分和 21 点更新。交接后从上海时间 21:00 起评估，实际到齐时间待确认。窗口内整日为空记待发布，到期仍未交付交由每日审计处理。Raw 校验完整页、日期、字段、行数及唯一键。Silver 核对同一日 Raw 版本、全部键和 16 列转换结果。无独立的历史应有板块清单，检查只证明当前响应的交付完整性，不证明源端每只板块都已发布。

截至 2026-12-11 的日历样本有 1,683 个开市日，分布于 84 个自然月。每个交易日一页且无重试时，计划 1,683 次请求。若全部成功，每层 1,683 个文件，共 3,366 份文件。每文件一次物化和一次分区检查，合计应有 3,366 条物化及 3,366 条检查结果。实际补登扣除已核实的同版事实。日更通常一次请求、两份文件、两次检查。

恢复读取批次清单和对应文件版本。若仍有 K 个没有可用 Raw 的交易日，同样假设下需 K 次请求。仅缺 Silver 或登记事件无需再回源。最终文件验收按月覆盖全部 3,366 个预期文件，事件验收对照两类各 3,366 条预期事实。不得把逐步读回次数算成独立行情数。采用[下载器单元预算](../../orchestrator/src/orchestrator/tushare_download/configuration.py#L47)，不把多月行情同时缓存在内存中。

## 5. 调度、交付和恢复

历史起点为 2020-01-02，日更从批准的历史末日后首个开市日接手。可按交易日重取缺口，传感器只检查已交接的近期窗口。`raw_ths_daily_update_job_sensor` 和 `ths_daily_trade_day_partition_sensor` 已定义，初始均为 STOPPED。参照[现有日更判断](../../orchestrator/src/orchestrator/defs/sensors/limit_list_d_sensor.py#L105)，只查目标日期、上游、两层交付状态和已有运行。已完成则跳过，部分交付或已有失败运行则指向该日恢复。通过 `build_asset_update_run_key` 以 `raw_ths_daily` 和日期生成运行键，`build_run_request` 绑定分区。游标说明目标日和触发或跳过原因，不充当完成证明。

按[性能治理](dagster-data-pipeline-performance-governance.md)把每次运行的候选文件单独存入 `/Volumes/datasource/data_lake_staging`。提交前核对实际字段、分区、键、行数及下述业务条件。同一文件系统逐文件 `os.replace()`，逐文件记录路径、版本、计数和完成状态。两层分别提交。中断后先对照实际文件和记录，已替换但没记账的先验文件，仅恢复未完成部分。已通过的 Raw 可供 Silver 重做，检查或事件缺失单独处理。显示中文数据集名、日期、当前阶段、进度、请求及重试数、耗时、输入输出行数和失败位置。

## 6. 每日审计与证据

[目标选择](../../orchestrator/src/orchestrator/defs/daily_data_audit/registry.py#L229)为两层指定首日、开市日、目标分区和到期时间。沿用交易日次日上海时间零点汇总及[迟到刷新](../../orchestrator/src/orchestrator/defs/daily_data_audit/jobs.py#L388)。以文件内交易日核实对应分区，历史登记和常规提醒按交接日分开。同步核对现有[每日审计设计](dagster-daily-data-audit-low-level-design-v1.md)、告警筛选与展示。

按[分区检查](https://docs.dagster.io/guides/test/asset-checks)定义阻断检查，使用 `build_check_metadata` 记录检查范围和结果。检查对照文件与物化版本，Silver 记录对应 Raw 版本。[汇总](../../orchestrator/src/orchestrator/defs/daily_data_audit/summary.py#L1055)分别核对更新和覆盖。`audit_file_version` 和 `audit_coverage.file_version` 必须对应同版文件，所需检查通过且覆盖有效才能认定齐备。未到期显示等待，已确认缺失与证据不足分开。每日审计复用生产检查，不回源或逐日重扫历史。

## 7. 最小验收与未决项

- 日历边界样本应排除 2019-12-31、2020-01-01 和内地休市的 2026-10-05，首个请求是 2020-01-02。保留消费板块 883434.TI 的上市日前行情及空换手率。使用 2026-12-11 同时包含 A 股和港股的样本，证明不会按当前目录或成分删行。
- 用 2026-10-27 的源样本验证即使 Prod 当日缺失也能获取。覆盖默认缺四列、错日、重复键、满页截断、后续空页、正常零值和精度越界。非目标交易日不请求。
- 验证 Raw 已提交而 Silver 失败、提交后记账前中断、重复登记和旧版证据。核实日更从 H 后首个开市日接手，迟到交付刷新，休市日不发缺日告警。

### 验证时记录的用量和证据

| 核对项 | 依据与方法 |
| --- | --- |
| 行情采集 | 一个开市日取一次全部板块，不按市场和板块展开。首日样本 1,053 行，末日样本 1,872 行，按各自响应原样保留。对账按交易日和代码匹配，扫描范围限当日，历史终验按月 |
| 每日审计输入 | Raw 提供当日请求和终页证据，Silver 绑定 Raw 版本。覆盖单位为当次响应中的交易日与板块代码组合 |
| 下载与写入 | 检查 `UnitResult.observed_field_sets`、`termination.all_scopes_complete` 和实际行数。用 DuckDB 按分区批量比对并写 Parquet。暂存按本次实际批次大小和未完成分区测量，不能直接套用内存上限 |
| 内存和临时空间 | 复用[连接配置](../../orchestrator/src/orchestrator/defs/duckdb_connection.py#L12)。默认内存 16GB、4 线程，临时目录 `/Volumes/datasource/.goldenshare_duckdb_tmp` 上限 512GB。它们是连接配置，实际占用和可用空间另测。隔离验证只用独立临时资源 |

[生产覆盖证据](../../orchestrator/src/orchestrator/defs/daily_data_audit/summary.py#L1055)在 `audit_coverage` 中提供 `status`、`file_version`、`rule_version` 和 `inputs`。状态使用 `complete`、`gap`、`pending`。现有通用汇总会展示输入版本，不能假定它已自动校验这些新增资产的上游版本。由本次生产检查核对实际输入和输出，使用同版检查结果做日审计。

正式写湖、登记分区和事件、启用调度分阶段另行确认。

## 2026-12-12 开发前审计

使用三个日期的显式 16 列响应，按本稿精度和日期语义逐值读回，2020-01-02 的 94 个空换手率保留为空。当时仅取整日，MCP 的参数清单未列出 `limit` 和 `offset`。这不能推断实际请求不支持。按管理员建议补做下述跨五页验证。日更和历史范围仍按原方案独立执行。

隔离读回每个样本使用一个 DuckDB 连接，分阶段计时为解析已取得的源响应和准备独立预期、建连并用 `unnest` 显式类型写 Raw、读回比对、`strptime` 转日期写 Silver、读回。各阶段各执行一次写或读，读回关闭 Hive 路径推断。逐列比对无差异，读回后 `duckdb_memory()` 的临时存储为零。峰值为同进程累计值，单文件样本的均值和最大值相同。未计网络或正式调度，不作时限承诺。

2020-01-02、2026-05-08、2026-12-11 分别 1,053、1,973、1,872 行。各阶段毫秒数依次为 (5.76, 317.24, 10.61, 3.45, 9.28)、(8.91, 86.68, 20.08, 3.77, 18.26)、(7.72, 78.45, 21.28, 3.40, 16.81)。两层字节数依次为 (105,618, 105,594)、(199,500, 199,476)、(188,444, 188,420)，按三天平均分别约 164,520.67 和 164,496.67 字节。各次读回后连接占用 155,648 字节，进程累计峰值最高 141.66 MiB。

### 12 月 11 日分页专项

- [本地接口文档](../../../docs/sources/tushare/股票数据/打板专题数据/0260_同花顺板块指数行情.md)列出 `limit` 和 `offset`，[线上接口说明](https://tushare.pro/document/2?doc_id=260)及 MCP 参数清单未列出这两项。实际以同一交易日、同一组 16 列的可重复对照为准。
- 限 `trade_date=20261211`，MCP 整日取 `limit=3000, offset=0`。分页取 `limit=300`，偏移从 0 到 1,800，每次增加 300。按已知 1,872 行计算，整日 1 次、分页 7 次，共 8 次。先试第七页，按偏移拼接，检查日期、字段、重复键、双向差集和逐列值。缺页、重复或冲突先停查原因，不用去重掩盖错误。
- 在 `/private/tmp` 独立目录内保存本次真实响应，复用[现有测试传输](../../orchestrator/tests/tushare_download/fixtures.py)、临时日线合同与[公共组件](../../orchestrator/src/orchestrator/tushare_download/download_api.py)。仅替换网络层和时钟，分别回放整日及分页。核对组件产生的交易日参数、16 列、偏移序列、终页和全部记录。另以本次实测页构造第六页重复第五页的反例，确认对账能识别。隔离阶段不访问网络、正式凭据、DG 实例或 Lake，不修改正式注册。中断后复用本批响应，验收和反例均不回源。完成后清理临时目录。

**2026-12-12 实测结果**

1. 8 次 MCP 调用全部成功。整日和分页各有 1,872 个不同的交易日与板块代码组合，错日、缺列、重复、缺失和多出均为零。前六页各 300 行，第七页 72 行。按偏移拼接后，顺序、全部 29,952 个字段值及记录的原始 JSON 文本均与整日结果一致。第六页首尾为 `703691.TI`、`700692.TI`，第七页为 `885832.TI`、`875133.TI`。
2. 以十进制读取 MCP 返回的数值，本样本 14 个数值列均符合第 2 节候选精度。公共下载组件隔离回放时，使用 `BY_POINT` 生成 `trade_date=20261211`。3,000 行页长只请求偏移 0，300 行页长依次请求 0、300、600、900、1,200、1,500、1,800。两次均在短页结束，输出逐条等于整日样本。
3. 在隔离反例中把偏移 1,500 的返回换为偏移 1,200 的数据，组件仍按短页正常结束，行数仍为 1,872。独立对账发现 300 条重复和 300 个缺失键。公共组件负责翻页，日线交付仍须检查组合键唯一，不以页数或行数代替检查。
4. 以上结论限此次交易日及 MCP 通道。没有实测超过 3,000 行的交易日或满页后的空页，未调用正式 HTTP 直连、未注册日线资产或写湖。此项记录仅描述当时的 MCP 验证，随后完成的直连核验见下节。

### M4 直连核验

在 orchestrator 项目环境中，按上文 12 月 11 日整日和七页的 8 次请求估算执行，不含公共组件同页重试。以[现有下载组件](../../orchestrator/src/orchestrator/tushare_download/download_api.py)的临时注册、真实连接配置、`http_pro` 和 `BY_POINT` 模式取数，其他日期不请求。使用本机现有 Tushare 凭据，仅访问官方地址，不输出凭据，不使用正式 Dagster 实例、Prod 或 Lake。单日材料只存本次 `/private/tmp` 独立目录，按完整响应复用，过程失败停止，已完整保存的响应供验收使用，不在后续测试中重复回源。核对实际页数、重试数、终页、日期、唯一键和 16 列。两份结果各至多暂存本交易日的响应，按 1,872 行样本各比较 29,952 个字段值。用本批实测值验证单日两层无损读回，记录时间与文件大小。若字段、分页或精度不符则暂停开发并复核。

2026-12-12 直连实测，公共组件整日 1 次请求耗时 0.297 秒，七页 7 次请求合计 1.486 秒，均未重试。两次均确认完整结束，末页偏移分别为 0 和 1,800。1,872 个键、29,952 个字段值和顺序全部一致。隔离试写实际 HTTP 结果，Raw 188,444 字节、Silver 188,420 字节。从连接开始至两层比对共 0.307 秒，读回无差异，结束时临时存储为零。均为本次样本，不据此推算正式时限。

## M4 实施及验收清单

沿用第 1 至 7 节。M4 只开发单日处理和自动化定义，历史执行入口、全历史取数和登记见 M5，交接启用见 M6。CodeGraph 与源码核对过每日涨跌停名单、同花顺板块列表、下载组件、审计和告警调用链。现有 `definitions.py` 按目录发现定义，无需增设入口。现有每日涨跌停名单的事件类别、复合键、股票分区和晚间时间不适用，保留其发布工具和按批查询思路。参考 [Dagster 资产](https://docs.dagster.io/guides/build/assets)、[分区](https://docs.dagster.io/guides/build/partitions-and-backfills)、[资源](https://docs.dagster.io/guides/build/external-resources)、[传感器](https://docs.dagster.io/guides/automate/sensors)与第 6 节检查说明。

| 硬口径 | 实现和隔离验收 |
| --- | --- |
| 一个交易日一个请求单元 | `contracts/ths_daily.py` 和公共注册按第 2 节固定 16 列，对接 `io/ths_daily.py`。断言真实字段、日期转换、无板块或市场过滤、跨页、满页再查、重试和取消。重复、缺列、错日、空响应和精度溢出均不交付。整日无记录提示待发布，从该日重执行。 |
| 单日交付和恢复 | `run_contracts/ths_daily.py`、列注册、路径、资产目录、中文名、`assets` 和 `checks` 同步。历史下限与日更开关分开。用正式交易日历的有界投影验证历史下限、休市日和跨市场正常样本。复用 `io.limit_list_d` 的同设备文件提升、逐文件记账和摘要，`io.ths_index.promote_snapshot` 的中断恢复及 `assets.ths_index.published_info` 的版本读取。沿用根运行编号作为暂存目录，按日加锁。首次生成核对候选和输入后发布，同批恢复核对摘要及文件，其他运行遇到已有文件停止。测试替换后记账前中断、仅重做 Silver、同日冲突与错误输入版本。 |
| 日更与分区 | 两个传感器默认停止。合同 `FIRST_DAY=None` 表示尚未交接，交接时统一填历史末日之后首个开市日。按[性能治理](dagster-data-pipeline-performance-governance.md)和 `load_expected_trade_date_window` 的默认最近 10 个开市日，只查已交接且不早于历史起点的日期。分区传感器只登记窗口内缺失分区。日更在上海时间 21:00 起评估，不为休市日取数。批量核查两层最新物化、同版检查和文件版本，只选择最早未完成日，前日未通过不得越过。每轮最多一项作业，已提交、部分交付、检查失败均不自动重发。通过已有运行恢复，长停机走历史专项。覆盖时点前后、漏日、已运行、版本失效和次日新分区。 |
| 每日审计 | `registry.py` 和 `summary.py` 将同花顺按日资产合同映射扩展到两项行情资产。按业务交易日匹配，实际采集时刻另记。次日零点核对，覆盖单位为本次响应中的唯一键，不能证明源端绝无漏报。每天复用两项生产检查，不深读历史。验证未交接、缺交告警、迟到刷新、检查缺失和输入版本变化。同步资产拓扑、运行合同、每日审计文档及目录和增量检查登记。 |
| 验收开销与禁止项 | 复用本次真实响应在临时实例跑实际单日作业并独立逐行比对，额外网络请求为零。窗口每层最多 10 个文件版本，检查一次按批读，两层分别批量读物化编号和事件。只在存在候选时查一个日期的作业记录，不在传感器回源。按第 4、5 节核算发布和续跑。未获本次授权的正式重载、写湖、运行、事件登记、启用调度均不执行。 |

### M4 复查与分区验收

复查时发现 `get_dynamic_partitions` 会把历史分区名全部取回。日更和登记均改用本机 Dagster 的 `event_log_storage.get_existing_dynamic_partitions`。现行 SQL 存储用分区名和候选日期的 `IN` 条件过滤，按 1,000 个键分批，10 日窗口只需一批。分区登记沿用 `cn_a_trade_day_sensor.MAX_PARTITION_KEYS_PER_TICK`，每轮最多登记两个缺失日期。检查分区信息每轮调用一次 Dagster 接口，底层按两个检查键分别批查，不能按一次 SQL 计。文件只查版本，未到采集时间不查交付。

隔离使用 11 个模拟开市日、休市日和未来日期，核对注册及运行只选择最近 10 个可交付日期，重复评估使用相同运行键。用单日作业验证检查定义、实际检查事件和 `asset_check_executions.partition` 均绑定同一分区。对同一批行情只改一个收盘点位，确认 Silver 与 Raw 不符时不能通过。

## 隔离验收结果

2026-12-12 对照本设计复核代码、当前定义、隔离运行和正式 DG 的只读状态。当前结论限 M4 单日作业和自动化定义。

| 验收对象 | 核验结果 |
| --- | --- |
| 正式定义的本地解析 | 用 [definitions.py](../../orchestrator/src/orchestrator/definitions.py) 在隔离进程加载全部定义，通过 `Definitions.validate_loadable`。单日作业只有两项资产和各自的阻断检查。两个日线传感器默认停止。未重载正式 DG。 |
| 单日作业 | 复用上文真实 HTTP 响应中的 1,872 行数据，按源列重建响应，在临时实例替换网络连接、存储和交易日历。生产下载组件按注册合同仅请求一次 `trade_date=20261211, limit=3000, offset=0`，无对象或市场条件。两层各产生一次物化和一次通过的检查。每层独立对照源响应的 29,952 个字段值，日期仅在 Silver 转换。Raw 和 Silver 文件分别为 188,444、188,420 字节。 |
| 单次隔离耗时 | 从启动单日作业至作业返回 0.853 秒，含作业、读回和汇总共 0.946 秒。不含建实例、准备数据和真实网络时间。未用这次耗时推算历史总耗时。 |
| [专项回归](../../orchestrator/tests/test_ths_daily.py) | 15 项通过。历史下限、境外独有交易日、上市日前行情、空值、错日、缺列、精度和两层一致性均已覆盖。模拟满 3,000 行后限速再返空页，在相同偏移重试。重复键、错误日期及空响应未发布。两层均模拟原子替换后中断，恢复和重做 Silver 未增加请求。额外时序测试核实漏日优先、失败不重发和两层检查分区。实际样本未达到 3,000 行。 |
| 10 日窗口实测 | 隔离回放上述作业后在临时 SQLite 实例中模拟 10 个已注册日期，首日已交付，另 9 日待交付。登记评估 9.667 毫秒，日更评估 29.4 毫秒，只选第二日。各查同一份日历两次，DuckDB 最慢一次执行分别为 0.457、0.393 毫秒。SQLAlchemy 记录实例语句分别为 2、22 条，其中 SELECT 分别为 1、18 条，最慢 SELECT 分别为分区查询 0.264 毫秒和已有运行查询 0.320 毫秒。文件版本查询 0、20 次，均未读取行情内容或发起源请求。仅计评估函数，正式 PostgreSQL 耗时待交接核实。 |
| 每日审计 | 在临时实例中模拟交接首日，到期未交付时出现两项逾期，迟到刷新后两项均更新且覆盖齐备。缺少检查时覆盖待核实。未交接不报欠交。真实环境夜间是否已到齐仍待 M6。 |
| 关联回归 | 同花顺三个数据集、每日审计、每日涨跌停名单和公共下载组件共 206 项通过，已包含上述 15 项。资产治理 12 项经专用隔离启动器通过。早先直接调用 pytest 的三组治理结果作废。新增文件 Ruff 通过。全仓致命错误检查通过。对照改动前版本，资产目录、列合同和资产治理测试三个文件仍有原有的导入排序告警。 |

全仓治理仍有未通过项。增量检查登记缺少既有 15 个资产，均不含本次新增的两项。运行合同静态检查在股票分钟线 15:00 过滤断言处停止，断言只查 `_create_silver_stk_mins_base_tables`，当前过滤已移至它调用的 `_create_silver_stk_mins_base_relations`。这不能证明分钟线漏滤。后续批次未运行。既有直接连接 DuckDB 和增量登记问题仍按[板块成分方案](dagster-ths-member-onboarding-plan-v1.md#三个数据集开发完成后处理的治理问题)跟踪，未调整无关实现和断言。

正式环境只读查询显示，列表和成分的四个传感器、每日审计计划与刷新传感器运行中。M4 验收时两个日线资产均未加载。当时未操作正式分区、作业、事件或数据文件，未执行 M5 历史取数和 M6 日更交接。

## 历史初始化执行与验收

### M5 实施前审计

2026-12-12 以 2026-12-11 作为最近已结束开市日预演。正式 Silver 上交所日历从 2020-01-01 到 2026-12-14 共 2,540 个互异自然日。所选区间有 1,683 个开市日、84 个月，最大月为 23 日。12 月 12、13 日休市，下一开市日为 12 月 14 日。两层目标目录与本数据集暂存目录不存在，正式 DG 元数据库只读计数为 0 个专属分区、0 条物化和 0 条检查。两根目录同卷，可用 2,645,601,232 KiB。以上为预演时点，执行时重新核对。

CodeGraph 和当前代码核对了 [日更](../../orchestrator/src/orchestrator/defs/sensors/ths_daily_sensor.py)、两层资产、检查、[下载和发布](../../orchestrator/src/orchestrator/defs/io/ths_daily.py)、[每日涨跌停名单历史记录](../../orchestrator/src/orchestrator/defs/bootstrap/limit_list_d_history_events.py)及其测试。每日涨跌停名单依赖 Prod 比对和已登记的股票日分区，不能直接用于本次专属分区。板块列表、成分和其他日更均不消费该分区。没有新增前端、API、Prod 或日更依赖。现有日更首日未设置，两项传感器默认停止，历史交接前不启用。

### 文件、事件与恢复

1. 同目录 `bootstrap/ths_daily_history.py` 提供 `plan`、`publish`、`audit`、`events`、`verify`。必填截止日，默认只预演。历史从 2020-01-02 起，包含截止日。按日历连续自然日核对区间，按开市日选日期，拒绝尚未结束或进入日更范围的日期。用开市日清单和截止日摘要绑定执行；按首日、单月或全部月份明示范围。执行预演列出月份、行数依据、目标冲突、已有及缺少文件、磁盘空间，默认不连接正式实例或下载源。预演凭据不用落盘。
2. 文件批准后用相同清单摘要运行。用 `ths_daily/history-20200102-YYYYMMDD` 作为正式 staging 根下的执行目录。第一次执行首日时原子保存计划，再逐日调用 M4 的 `publish`。保留同一日期锁、相同文件名和 checkpoint。先验首日再扩大批次。已有匹配文件按 checkpoint 恢复，缺 Silver 可复用 Raw。替换后中断先比对摘要和物理文件再补记账。外来文件、摘要或日期范围冲突停止，不覆盖。下载和两层交界检查取消，按日输出日期、请求、重试、行数、进度和用时。单月失败后只需重跑该月。不上一次性长事务。
3. 每批完成按月执行 `audit`。应有日集合同批内物理文件集合、已发布检查点逐项核对。校验两层摘要、Raw 终页、Silver 输入摘要。用 DuckDB 按月核对各文件物理类型、日期、唯一键、行数及两层逐值一致性，关闭 Hive 推断。比较前后的文件版本。文件验收未通过时不登记事件。历史按次采集值保存，文件覆盖证据只针对当次响应。
4. `bootstrap/ths_daily_history_events.py` 使用 [Dagster 实例事件接口](https://docs.dagster.io/api/dagster/external-assets-instance-api)。按月预演时复用现有 `ReadonlyCompletionStorage` 只读连接，按两项资产和该月日期区间分别批读专属分区、物化、检查。核实分区、文件版本、记录数、业务日、检查名、检查绑定和覆盖证据。错版、重复、孤立或失败记录先停，禁止删除。写入只允许使用正式 `DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home` 对应的实例。沿用 M4 元数据构造和日期锁，先登记缺分区，再补缺少的物化，批量读回物化编号后绑定检查，再批量读回。中断后按已匹配的数据库事实续跑。误写保留原记录，另行审核更正。使用 `verify` 按月验收两层文件与事件集合，另按首末日抽查 readiness。检查合格后方可交给 M6。
5. 目录容纳的是当前作业阶段的文件与清单。预演不写正式文件。文件试写、分月写入、全范围读回、登记首日、分月登记分别按批准范围执行。无日更调度、Dagster backfill、Prod 读取或写入。命令从 `lake_console/orchestrator` 运行，统一入口为 `.venv/bin/python3 -I -B -m orchestrator.defs.bootstrap.ths_daily_history`。正式源只由现有公共组件从环境取凭据。

### 用量及验收条件

| 对象 | 计量依据和拒绝条件 |
| --- | --- |
| 下载 | 不展开板块和市场。1,683 个交易日各一单元，按不足 3,000 行且无重试估算 1,683 次请求。每多一张满页多一次请求，每次失败按现有组件最多重试 3 次。12 月 11 日一页耗时 0.297 秒，若各日相同，仅下载约 500 秒。回源按缺少可恢复 Raw 的日期计。整日为空、重复键、错日、类型或精度异常停在该日。 |
| 写盘 | 首日曾实测 1,053 行，两层共 211,212 字节。用上文三个实际日期的两层平均字节数乘 1,683，约 553,736,172 字节，仅作文件量级估算，另有检查点与文件系统开销。两层各写当日响应行数，实际总行数逐日累计。空间不足时停止。按既有样本每次只保留一天响应，下载组件单元内存上限 2 GiB。复用统一 DuckDB 连接，每次命令一个，禁止溢写和自动安装扩展。 |
| 文件读回 | 两层共 3,366 份文件。每批最多 46 份，按月读摘要、两层物理 schema 和一次两层按键比对，附带应有集合核对。按完整范围一次验收计 84 批，单月恢复仅查该批。正式写入及验收耗时以首日和首月实测校准。 |
| 登记 | 1,683 个分区、3,366 条物化和 3,366 条检查。每月预演三类批读，全范围每轮 84 × 3 次查询，登记新物化后需要再读物化和最终批量验收。只补缺项，已交付版本不重复登记。登记、读回和抽查均不回源。正式耗时待首批实测。 |
| 验证 | 临时目录、临时实例和模拟传输，验证预演无写入，首日、跨月、空日与休市、篡改、错版、替换中断和重复执行。事件需覆盖物化后中断、重复登记、检查与物化分区及编号绑定、每日审计读回。正式写入仍以相应批准为准。 |

### 首轮文件预演与拟执行命令

2026-12-12 使用 `plan --end 2026-12-11` 读回 1,683 个开市日、3,366 个应有路径，已有 0、冲突 0，预演可用 2,709,094,596,608 字节。首日目标分别是 `/Volumes/datasource/data_lake/raw/board/ths_daily/trade_date=2020-01-02/part-000.parquet` 和 `/Volumes/datasource/data_lake/silver/board/ths_daily/trade_date=2020-01-02/part-000.parquet`。只允许使用公共组件请求官方 Tushare 连接。以下为当时待批准的文件命令，工作目录为 `/Users/congming/github/goldenshare/lake_console/orchestrator`，不加载 Dagster 实例或仓库完整环境。仅将已有 Tushare token 传入本次子进程，不在日志中显示凭据。

```sh
env -u DAGSTER_HOME -u TUSHARE_BASE_URL .venv/bin/python3 -I -B -c 'import os,runpy; from dotenv import dotenv_values; os.environ["TUSHARE_TOKEN"]=dotenv_values("../../.env",interpolate=False)["TUSHARE_TOKEN"]; runpy.run_module("orchestrator.defs.bootstrap.ths_daily_history",run_name="__main__")' publish --end 2026-12-11 --first --apply 43afea9d586fa76e9745da234651de4f37c87293dc924ac8f951dbabb1bbfa84
env -u DAGSTER_HOME -u TUSHARE_BASE_URL .venv/bin/python3 -I -B -c 'import os,runpy; from dotenv import dotenv_values; os.environ["TUSHARE_TOKEN"]=dotenv_values("../../.env",interpolate=False)["TUSHARE_TOKEN"]; runpy.run_module("orchestrator.defs.bootstrap.ths_daily_history",run_name="__main__")' publish --end 2026-12-11 --all-months --apply 43afea9d586fa76e9745da234651de4f37c87293dc924ac8f951dbabb1bbfa84
.venv/bin/python3 -I -B -m orchestrator.defs.bootstrap.ths_daily_history audit --end 2026-12-11 --all-months
```

第一条限首日并保存清单与两层文件的检查点。第二条须首日读回验收并获批，复用已完成日期，其余 1,682 个日期按月顺序执行，重跑使用相同命令。第三条只核验已生成的两层全部文件，不重新取数。后两条涉及全范围文件读取，每轮按 84 个月、3,366 个文件分别核对摘要和列值。均不含任何分区、物化、检查登记或启用传感器。

### 恢复性能与范围复核

隔离使用 12 月 11 日样本模拟 23 个开市日，首轮完整月复跑逐日调用发布入口用时 0.550 秒，按月验收用时 0.050 秒。完整复跑无新增请求。已记账的两层改为按月一次核验，仅未记完的日期进入单日恢复。对同月中的已交付日期先查证据，发现不符则先停止。全量复跑每个已完成月只做一次批量核验。

分区和事件集合按候选月在历史范围内的自然日期间对照，包含月首月末休市日，防止漏检月界上的额外分区。首日试验只查首日。校验不变更 M4 的日更起点、运行键、列或调度。

### 历史初始化隔离结果

2026-12-12 核对 [历史入口](../../orchestrator/src/orchestrator/defs/bootstrap/ths_daily_history.py)、[事件入口](../../orchestrator/src/orchestrator/defs/bootstrap/ths_daily_history_events.py)、[专项回归](../../orchestrator/tests/test_ths_daily_history.py)。M4 的共用变化限于提取暂存路径、原有按日锁、物化及覆盖元数据构造。当前源码的完整 Definitions 可加载，作业仍为两层及对应检查，两传感器默认停止。未对正式 Dagster 做重载。

| 隔离样本 | 文件发布含月验收 | 已完成批次恢复 | 文件核验 | 事件预演 | 分区、事件与读回 | 终验 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2026-12-11 真实响应回放 | 0.147 秒 | 0.008 秒 | 0.006 秒 | 0.009 秒 | 0.105 秒 | 0.010 秒 |
| 模拟 23 个开市日 | 3.342 秒 | 0.034 秒 | 0.029 秒 | 0.034 秒 | 0.508 秒 | 0.040 秒 |

单日取 M4 留存的 MCP 真实样本，保留原始 16 列，用真实下载组件替换网络传输，逐层对账各 29,952 个值无差异。容量验证仅把同一份 1,872 行输入改为 23 个交易日，合计每层 43,056 行，46 个文件共 8,667,872 字节。日期取 2020 年 7 月工作日，未声称复原该月真实行情。两批共模拟 24 次请求，复跑未增加请求。首末日的两层交付均能被日更判断识别。结束时 DuckDB 临时存储计数为零。使用临时 SQLite 实例，未计真实网络、正式磁盘和 PostgreSQL 耗时。

关联回归 278 项通过，含 5 项历史入口专项。验证清单变化与未批准写入、日历缺口、首日替换后中断、跨月复跑、额外休市日分区、物化后检查前中断、拒绝错版、每日审计读回。故意修改 Silver 收盘点位并重算摘要，月度校验仍拒绝登记。完整月复跑测试在调用单日发布时直接失败，证明已完成月份走批量验收。隔离验收时尚需确认写入窗口、移动盘挂载、目标写权限和空间，待文件齐备并获准读回后再预演正式事件。

### 2026-12-12 正式历史文件验收和事件预演

管理员确认 2020-01-02 至 2026-12-11 的首日试写、按月继续和全范围读回后，按提交 `a01a81208` 的历史入口执行。执行前已确认正式移动盘挂载、目标与暂存同设备且可写、预演路径无冲突，正式 DG 尚未加载日线作业。计划标识为 `43afea9d586fa76e9745da234651de4f37c87293dc924ac8f951dbabb1bbfa84`。首日一页共 1,053 行，两层读回 16,848 个字段值一致。保留 883434.TI 及 94 个空换手率。首日通过后继续剩余 1,682 日。

| 年度 | 开市日 | 每层行数 |
| --- | ---: | ---: |
| 2020 | 243 | 260,136 |
| 2021 | 243 | 280,259 |
| 2022 | 242 | 346,045 |
| 2023 | 242 | 385,204 |
| 2024 | 242 | 421,147 |
| 2025 | 243 | 365,495 |
| 2026 至 12 月 11 日 | 228 | 478,857 |
| 合计 | 1,683 | 2,537,143 |

公共下载组件共 1,683 次请求，零重试，每日一页，最少 678 行，最多 2,499 行。首日命令按月计时 0.277 秒，后续 84 批含月验收累计 825.220 秒。正式 Raw 和 Silver 各 1,683 份文件，分别 254,656,356 和 254,615,964 字节。3,366 个逐文件检查点，暂存无剩余候选 Parquet。独立执行全范围 `audit`，逐月计时合计 2.615 秒，逐月日期数与行数全部匹配。上交所日历、冻结日期、实际两层路径和预演事件逐键一致。此前 Prod 缺失的 2026-10-27 两层各 1,877 行。2026-05-08 两层各 1,973 行，比当时 Prod 样本多 740 行。

正式 DG 事件预演已完成。以 `lake_console/orchestrator` 为工作目录，使用正式元数据库的只读连接批查。84 个月计时合计 3.313 秒。应补 1,683 个专属分区、3,366 条物化、3,366 条阻断检查结果，预演无重复或错版。完整命令如下，第一条为预演，后面三条已通过分阶段审批并执行。

```sh
env -u TUSHARE_TOKEN -u TUSHARE_BASE_URL DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -I -B -m orchestrator.defs.bootstrap.ths_daily_history events --end 2026-12-11 --all-months
env -u TUSHARE_TOKEN -u TUSHARE_BASE_URL DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -I -B -m orchestrator.defs.bootstrap.ths_daily_history events --end 2026-12-11 --first --apply 43afea9d586fa76e9745da234651de4f37c87293dc924ac8f951dbabb1bbfa84
env -u TUSHARE_TOKEN -u TUSHARE_BASE_URL DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -I -B -m orchestrator.defs.bootstrap.ths_daily_history events --end 2026-12-11 --all-months --apply 43afea9d586fa76e9745da234651de4f37c87293dc924ac8f951dbabb1bbfa84
env -u TUSHARE_TOKEN -u TUSHARE_BASE_URL DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -I -B -m orchestrator.defs.bootstrap.ths_daily_history verify --end 2026-12-11 --all-months
```

先补 2020-01-02 一个分区及两层各一次物化和一次检查，核对同一正式实例的分区、物化编号、检查绑定及文件版本。通过后按月补余下 1,682 个分区、3,364 条物化及 3,364 条检查。登记和终验各按月重新读回 3,366 个文件的摘要、结构与字段，单轮文件约 509 MB。无 Tushare 请求和行情文件改写。中断后按原命令只补未完成项。错误记录不得删除，另行处理。此阶段不启用日更或改写既有审计报告。

### 源端返回的市场范围

以下按 2026-12-11 同花顺板块列表的市场字段匹配同花顺板块日线行情代码。该列表是当前快照，不能据此推断历史每天应有多少板块。日期齐备、两层一致和每个市场都有行情是三个独立判断。

- 2020-04-09 的 1,066 行在次日降至 678 行。4 月 9、10、13、14 日均匹配到相同的 553 个 A 股板块。4 月 10 日未出现的 176 个美股板块在 13 日恢复，202 个港股板块在 14 日恢复。日期与[纽交所休市安排](https://ir.theice.com/press/news-details/2019/NYSE-Group-Announces-2020-2021-and-2022-Holiday-and-Early-Closings-Calendar/default.aspx)和[港交所休市安排](https://www.hkex.com.hk/-/media/HKEX-Market/Services/Circulars-and-Notices/Participant-and-Members-Circulars/SEHK/2019/cc_SEHK_CT_044_2019.pdf)吻合。4 月 9 日有 135 行无法用当前列表归类，保留原数据。
- 2025 年 2 月至 12 月的 225 个 A 股开市日均匹配到 A 股板块，有 38 日未匹配到美股板块，其中周五占 32 日。2 月 20、24 日各 1,533 行，21 日的 1,262 个代码与相邻两日剔除 271 个美股板块后相同。21 日不在[纽交所休市表](https://ir.theice.com/press/news-details/2024/NYSE-Group-Announces-2025-2026-and-2027-Holiday-and-Early-Closings-Calendar/default.aspx)中。另经 Tushare MCP 单独查询 `861001.TI` 的 2 月 20 至 24 日区间，仅返回 20、24 日。这一次抽查不计入历史下载请求。该代码在源端单查也没有 21 日记录，其他日期和代码缺席的具体原因尚未确定。
- 2026 年截至 12 月 11 日的 228 个 A 股开市日均匹配到 A 股板块，有 77 日未匹配到美股板块。10 月 29 日匹配到 512 个美股板块，10 月 30 日及 11 月至 12 月 11 日的 30 个开市日合计连续 31 日只匹配到 A 股和港股板块。12 月 11 日共 1,872 行，其中 A 股 1,596 行、港股 276 行。

继续按已确认范围接收每个 A 股开市日返回的全部市场数据。不凭当前列表补造历史记录，不将境外代码缺席作为阻断条件。每日审计沿用交付文件与同版检查的口径，不能证明源端境外板块逐日完整。

### 2026-12-12 正式 DG 登记和终验

管理员分别批准首日登记和首日验收通过后的分月登记、全范围终验。登记沿用上面的计划标识，不调用源接口。首日登记后另用 `verify --end 2026-12-11 --first` 只读复核，确认两层检查分别绑定物化编号 8685284、8685285，再执行分月登记。

| 执行范围 | 新增分区 | 新增物化 | 新增检查 | 批次累计用时 |
| --- | ---: | ---: | ---: | ---: |
| 2020-01-02 试登记 | 1 | 2 | 2 | 0.164 秒 |
| 首日只读复核 | 0 | 0 | 0 | 0.167 秒 |
| 84 个月复用首日，登记其余日期 | 1,682 | 3,364 | 3,364 | 131.731 秒 |
| 全范围只读终验 | 0 | 0 | 0 | 4.454 秒 |

首月登记用时 1.102 秒，已计入分月累计用时。预演清单与两次实际登记按日期、层逐项相同，首日未重复登记。终验再次按月检查全部文件和事件，84 个月的日期数与每层行数均与文件验收一致，无待补、重复或错版。独立只读 SQL 核对正式实例，专属分区 1,683 个。Raw 和 Silver 各有 1,683 条物化、1,683 条成功检查，逐条按资产、分区和物化编号关联，分别匹配 1,683 天。

用已有只读实例调用[日更交付判断](../../orchestrator/src/orchestrator/defs/sensors/ths_daily_sensor.py)与[每日审计证据读取](../../orchestrator/src/orchestrator/defs/daily_data_audit/evidence.py)。2020-01-02 与 2026-12-11 的两层均为 `ready`。审计读取到首日上述两条物化、末日 8691996 和 8691997 及各自成功检查。两日均在交接前，按实际配置不要求日更。未改写历史审计报告。

终验时正式 DG 已加载日线资产和作业，分区及日更传感器均为 `STOPPED`。列表与成分的四个传感器、每日审计计划及刷新传感器均为 `RUNNING`。M5 未发起重载、执行作业或变更调度。M5 验收通过。下一开市日 2026-12-14，M6 仍须设置日更首日、启用两项传感器并验证真实自动采集和次日审计。

## M6 日更交接与验收

### 2026-12-12 实施前审计

从 2026-12-14 开始自动登记和更新同花顺板块日线行情。M5 终验已通过。只读核对正式 Silver 上交所日历，12 月 11 日开市，12、13 日休市，14、15 日开市。12 月 11 日两层文件在位，14、15 日没有对应目录。正式分区、两层物化与成功检查各有 1,683 个日期，均无历史末日以后的登记。三个目标目录同设备可写，移动盘当时可用 2,644,723,464 KiB。

CodeGraph 的 explore、impact、callers 与 callees 覆盖两个传感器和测试，另查实际代码补齐动态引用和审计消费者。按照 [Dagster 传感器说明](https://docs.dagster.io/guides/automate/sensors)、本机 1.13.26 GraphQL 定义和[列表启用流程](dagster-ths-index-onboarding-low-level-design-v1.md#L119)执行。

- 唯一配置变化为[运行合同](../../orchestrator/src/orchestrator/defs/run_contracts/ths_daily.py)的 `FIRST_DAY` 从 `None` 设为 `date(2026, 12, 14)`。配置随源码保存，重载生效。保留 `RELEASE_TIME` 为上海时间 21:00。传感器默认仍为 `STOPPED`，运行状态由正式 DG 实例持久化，在界面查看状态与每次评估原因。
- [分区与日更](../../orchestrator/src/orchestrator/defs/sensors/ths_daily_sensor.py)共用首日。日前直接跳过，之后按上交所开市日判断，21:00 前日更跳过。只处理最早未完成日期。已有运行或部分交付时从原运行核查恢复。重复评估沿用同一日期运行键。[历史入口](../../orchestrator/src/orchestrator/defs/bootstrap/ths_daily_history.py)拒绝截止日进入日更范围。
- [审计目标](../../orchestrator/src/orchestrator/defs/daily_data_audit/registry.py)经 `THS_TRADE_DAY_CONTRACTS` 读取同一首日。[每日汇总和迟到刷新](../../orchestrator/src/orchestrator/defs/daily_data_audit/jobs.py)、[告警](../../orchestrator/src/orchestrator/defs/daily_data_audit/alert_candidates.py)及通知按该目标判断。沿用已有计划，历史和休市日不要求交付。不修改定义拓扑、路径、下载参数、文件、检查规则、列表与成分、Prod、API 或前端。

| 步骤 | 用量与验收 |
| --- | --- |
| 重载及启用 | 一次位置重载，分两次启用传感器。周末首日前两项评估均不读日历或行情，不发请求，不增分区或作业。实际耗时看评估记录。 |
| 开市日评估 | 沿用第 4 节和 M4 窗口实测。每轮最多取最近 10 个已交接开市日的分区与交付状态，最多新增 2 个专属分区，日更每轮最多申请 1 个日期。检查与物化按批读取，最多核对 20 个文件版本。 |
| 单日写入及恢复 | 不按市场或板块展开。以 12 月 11 日为例，一页、一次请求、每层 1,872 行，隔离回放两份文件合计 376,864 字节。M5 实际每天一页。沿用第 2、4、5 节的满页、重试、候选校验、逐文件原子替换及检查点，失败后仅缺可用 Raw 时重新下载。现有单日 DuckDB 扫描和比对不增加，不启用溢写。 |
| 终验 | 14、15 日分别只读核对一个日期的运行、两份文件、两条物化和两条检查，15 日另查 14 日两项审计结果。不回源，不重扫历史。真实 21:00 返回量、耗时和是否已发布以当天证据为准。 |

### 执行顺序与中断处理

[日线测试](../../orchestrator/tests/test_ths_daily.py)在临时实例用真实首日配置、模拟采集时钟与响应，按已核实日历验证交接前跳过、14 和 15 日分区、21:00 前后、两层交付、重复评估及零点审计。保留模拟未交接、失败不重发和历史越界反例。再回归列表、成分、历史与审计，并在隔离进程验证全部定义。

管理员已批准隔离回归通过且无运行冲突后重载一次，再仅启用下列两项。工作目录为 `/Users/congming/github/goldenshare/lake_console/orchestrator`，本机 Web 与守护进程的 `DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`。重载会读取整个 `orchestrator`，含已告知的市场宽度检查和分钟行情缓存改动，不重启服务。先核对工作区、活动任务与守护进程。逐条执行，每步单独读回。

```sh
curl -fsS -H 'Content-Type: application/json' --data-binary '{"query":"mutation { reloadRepositoryLocation(repositoryLocationName:\"orchestrator\") { __typename ... on WorkspaceLocationEntry { name loadStatus updatedTimestamp locationOrLoadError { __typename } } } }"}' http://127.0.0.1:3000/graphql
curl -fsS -H 'Content-Type: application/json' --data-binary '{"query":"mutation { startSensor(sensorSelector:{repositoryLocationName:\"orchestrator\",repositoryName:\"__repository__\",sensorName:\"ths_daily_trade_day_partition_sensor\"}) { __typename ... on Sensor { name sensorState { status } } } }"}' http://127.0.0.1:3000/graphql
curl -fsS -H 'Content-Type: application/json' --data-binary '{"query":"mutation { startSensor(sensorSelector:{repositoryLocationName:\"orchestrator\",repositoryName:\"__repository__\",sensorName:\"raw_ths_daily_update_job_sensor\"}) { __typename ... on Sensor { name sensorState { status } } } }"}' http://127.0.0.1:3000/graphql
```

重载返回 `LOADED` 后查单日作业、两层资产与阻断检查、两个传感器状态。每次启动只操作一个传感器，核对名称及 `RUNNING` 后继续。失败或返回不明确先停止，读回实际状态，保留已有分区、运行与文件，仅继续尚未完成且仍获准的步骤。不得盲目重复重载或手动执行作业。正式启用后验证首次自动评估跳过且未写入业务数据。启用成功与交易日交付成功分开记录。

### 2026-12-12 启用结果

首次运行新用例时，原配置 `FIRST_DAY=None` 未通过首日断言。设为 12 月 14 日后通过。隔离实例复用 12 月 11 日的两条行情样本，仅调整交易日，模拟 14、15 日各一次单页请求。验证登记只选当日，分区未登记及 20:59:59 不申请运行，21:00 选择当日，两层成功后不重发。两天的检查和审计读回均为已更新、覆盖齐备。保留未配置首日的独立反例。共 163 项关联测试通过，Ruff 致命错误基线及修改文件检查通过。完整定义在隔离进程加载通过，日线单日作业仍只包括两个资产和两个阻断检查。

正式 Web 与守护进程指向同一本机实例。重载前无排队、启动中、运行中或取消中的作业。同期另有分钟行情历史补录入口改动，未注册自动任务，本次未调用。上海时间 22:54:52 重载一次，正式位置返回 `LOADED`，单日作业、两层资产及阻断检查均可见。完成分区登记和日更传感器的逐项启用后，读回均为 `RUNNING`。列表、成分的四项传感器、零点每日审计计划及刷新传感器仍在运行。

分区登记和日更分别于 22:55:13、22:55:22 首次自动评估，均因未到交接日跳过。按评估起止时间差分别约 174 和 198 毫秒，含守护进程调度开销，不能推断开市日采集耗时。未发起日线作业。交接后复核，分区仍为 1,683 个，两层物化、成功检查各 1,683 条，12 月 12 日至 15 日未生成行情文件。未手工注册分区、执行作业或修改历史数据及报告。

已安排上海时间 12 月 14、15 日各 21:30 只读核验一次，15 日同时核对 14 日的每日审计。沿用列表和成分首两日验收的半小时间隔，核验时间不改变次日零点到期规则。两次核验后结束。真实开市日触发、上游到齐及次日审计结果待核实。


## 2026-12-25 数据盘重挂载后的版本核验

最近交易日的板块日线按两层各自的文件摘要复核，早期已完整交付的日期不能挡住新日期。适用[统一方案](dagster-lake-file-version-plan-v1.md)和[文件版本 LLD](dagster-lake-file-version-low-level-design-v1.md)，仅覆盖本处跨运行的设备号判定。历史执行结果不变。
