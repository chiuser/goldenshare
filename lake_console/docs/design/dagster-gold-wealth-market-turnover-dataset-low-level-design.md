# Dagster Gold Wealth Market Turnover Dataset Low-Level Design

<a id="early-turnover"></a>

## 2026-12-15 P1 早期市场分时成交额实施设计（全部 1,915 日验收见第 10 至 12 节）

目标为[原股票日线修复第 34.61 节](dagster-stock-daily-migration-low-level-design.html#early-turnover)单列的早期交易日。按各阶段批准范围完成开发、隔离验收、正式发布和登记。除早期五频文件的验收与本专项登记外，保留 WMT-7 的现行规则。历史章节记载当时状态，2023-07-11、2024-11-28 等日期已按股票日线专项后续记录处理，不纳入本次清单。

### 1. 判断标准和已有证据

- 唯一输出为 `gold_wealth_market_turnover`。以 `cn_a_stock_mins_silver_trade_days` 为分区，业务键为 `type / market / trade_date / freq`。一个交易日一份 `gold/wealth/market_turnover/trade_date=YYYY-MM-DD/part-000.parquet`，每份五行。复用 `paths.py`、资产目录和 `GOLD_WEALTH_MARKET_TURNOVER_SCHEMA` 的 14 列。禁止按查询日改变股票集合或补入三股冻结范围内未发布的记录。
- 2026-12-15 只读对照用 Git `fde1920a7` 下 `defs/wealth_market_turnover_contract.py` 的 v1 投影与聚合式。2014-01-02 单扣 12 月新增键仍比旧 Gold 的一分钟多 723 行，30 分钟多 36 行。纳入 8 月 30 分钟 `affected-code-dates.parquet`、9 月 `run_id=20260911-silver` 的已提升 `actual-added-keys.parquet`、12 月各月 `result.json` 的新增键，按频率、股票、时间核对无重复后，从内存里的当前 Silver 排除这些键，恢复旧输入。前两批依据见[分钟线重建 LLD](dagster-cn-a-minute-gold-canonical-bars-rebuild-low-level-design.md)。
- [方案表中四日](dagster-gold-wealth-market-turnover-dataset-design.md#early-turnover)逐频复现旧文件除 `built_at` 外的 13 列及全部 1,284 个时点。这里用的是按追加清单还原的旧输入，四天的实际文件都已更新。拟以此作为原“无变化的旧样本”的等价依据，管理员已确认。开发用下表数值作独立预期，不在其余日期重演旧输入，也不在新程序中依赖旧提交或调用 Git。
- 换用当前 Silver 后四天五频日合计全变。以 2014-01-02 的 30 分钟为例，日合计增加 11,428,087.56 千元，逐点金额差的和为 11,428,087.55 千元。不能用点金额加总等于全天金额验收 v1。不同频率之间的金额、成交量只记录差异，不互相替换。2015-07-01 沿用[原验收](dagster-stock-daily-migration-low-level-design.html#last-four-evidence)对 002770.SZ 的处理。

| 日期 | 原 30 分钟日合计（千元） | 当前 30 分钟试算（千元） | 当前 1 分钟试算（千元） |
| --- | ---: | ---: | ---: |
| 2014-01-02 | 146157162.67 | 157585250.23 | 157620053.61 |
| 2015-07-01 | 1408496614.05 | 1526826625.03 | 1504655385.45 |
| 2020-03-23 | 664695141.54 | 687033683.81 | 687033347.42 |
| 2021-11-12 | 1077375570.75 | 1098535297.04 | 1098534111.05 |

### 2. 原入口为何不能直接执行

下表路径相对 `lake_console/orchestrator/src/orchestrator/defs/`。CodeGraph 的 `explore` 及 `impact` 配合调用点核对，特别补查了生产读取、就绪判断和日常汇总。

| 现有行为 | 拟改动或保留的边界 |
| --- | --- |
| `bootstrap/stock_daily_downstream_turnover.month_impact` 在 2021-11-15 前返回 `historical_exception`。`Pilot` 和 `wealth_market_turnover_history.py` 使用北交所与股票日线校准。原月汇总遇到新成交额发布回执会判断生产同步待办。 | 保留原程序和原回执。拟在 `bootstrap/wealth_market_turnover_early_history.py` 及同名 `_cli.py` 提供离线入口。仅接受冻结日期和月计划，独立执行号，不能选择生产同步或启动作业。沿用 `stock_daily_downstream.py` 的确认摘要、文件发布和进度功能。 |
| 现行 `wealth_market_turnover_contract.py` 的文件检查要求 v2，重算读取日线并校准收盘。`assets/wealth_market_turnover_prod_core.py` 也直接调用文件检查。 | 在原合同模块增加 v1 聚合及仅供历史 Gold 使用的检查。保留现有 v2 文件检查的默认行为、日更写入和生产加载逻辑。只在 `checks/wealth_market_turnover_checks.py` 与 `asset_guards/wealth_market_turnover_lake_readiness.py` 共用的 Gold 验收处按日期和文件版本分派。只对 2014-01-02 至 2021-11-12 的整份 v1 采用旧公式。混版拒绝，窗口外的 v1 不获豁免，现行 v2 路径原样保留。离线计划遇到非 v1 目标直接列冲突。不能以 `preserve_freqs` 跳过五频检查。 |
| `catalog/lake_assets.py` 当前为 `DAGSTER_RUN_ONLY`。第 11 节工具只补最近 20 日。股票日线专项已具备逐文件发布后按实际结果登记能力。 | 拟只将此 Gold 的 `event_policy` 对齐为 `SUPPORTS_RUNLESS_EVENT_BACKFILL`。旧工具、生产资产、检查名、分区、依赖图和调度均不改。仅本批实际变化文件可以进入专项登记清单，旧文件缺历史事件不触发补录。已确认能力声明及专项登记范围，正式写另批。 |
| `gold_wealth_market_turnover_update_job` 同时选择生产资产。其 sensor 按最近 10 个预期交易日选取目标。`daily_data_audit/dependent_evidence.py` 按现行输入指针核对日线与五频。 | 不启动日更、不改 sensor 或汇总。v1 只记录实际五频输入，不虚构股票日线参与计算。检查通过时提示历史 Gold 已核实，不提示等待生产同步。历史验收不宣称日常汇总已补齐。 |

不新增资产、检查、数据库表、资源、配置、分区或调度。原检查 `gold_wealth_market_turnover_integrity_check` 继续阻断并显式绑定同一交易日。检查实现和目录元数据有变化，隔离验证后需重载正式工作区。平台依据见 Dagster [资产与元数据](https://docs.dagster.io/guides/build/assets)、[分区](https://docs.dagster.io/guides/build/partitions-and-backfills)、[阻断检查](https://docs.dagster.io/guides/test/asset-checks)和[外部事件](https://dagster.io/docs/api/dagster/external-assets-instance-api)。事件是否能登记仍以本项目安装版本的隔离读回为准。

### 3. 输入、版本与预览

1. 按原操作号 `stock-daily-downstream-20261213-YYYYMM` 读取 `stock_daily_downstream/run_id=<原操作号>/plans/<摘要>.json` 和选中日期的 `input.json`。核对摘要、日期子集和实例身份。原清单含 2021 年 11 月整月，本次只取月内前 10 个交易日。按 ISO 日期升序、每行一个日期含末行换行、UTF-8 计算 SHA-256，应为 `54b641aa599f4b84909b5fcf286a3edb78ff2606854a0ab86382cf934a80ab88`。此值用于核对 95 个月的日期并集，单月使用对应月计划。原 `scope.json` 仅为计数依据，不作为运行依赖。
2. 对五频逐一按 `minutes/<频率>/latest.json` 定位已完成的 `result.json`，核对摘要和日期。按 `stock_daily_downstream_turnover._inputs` 的分钟部分复用 `silver/file.json` 与 `silver/events.json`，验证正式文件版本、物化编号、四项阻断检查、行数和股票数。已覆盖且未替换的频率复用 `versions` 与 `unchanged_counts`，按 `current_proof` 核对同版本证明，并沿用 `_inputs` 对日线及 Raw 输入版本的核验，只比元数据。按月只取这些资产的最新物化和绑定检查。上游缺证、待处理、版本变化或范围不符的日期列明原因，不能重抓源、改分钟或跳过该频率发布。
3. 以实际新增、删除、股票集合、成交量额或时点变化判定影响。12 月已有影响就不再查更早追加明细。只在不能判明时补查 8 月和 9 月已发布清单的日期及频率。没有证据证明无变化就不标为无影响。按交易日去重，任何频率受影响都须用同日五频完整验收，等价行保留原 `built_at`。
4. 预览只读计划、回执、文件状态和必要的分区与事件元数据，不读行情列。报告每月实际日期、跳过原因、上游版本、旧 Gold 版本、现有物化、通过或失败的检查、缺项、占用、文件数和字节数。核对已加载工作区、分区集合、当前窗口、在途作业、目标写者和自动化选择，遇到会触发生产或日更的路径先停。预览不创建暂存目录、补分区、改游标或记事件。
5. 95 份原 `preflight.json` 当时对每个交易日核对的 44 个检查位置包含本项。交集内 1,915 日当时均已注册、此项无占用。这个历史结果只用于估计可行性，实际发布和登记前按本批键复核。日期、动作、父计划、规则、实例、源版本和目标版本共同纳入确认摘要，预览不能沿用其他阶段批准。

### 4. 计算和检查共用一份输入

1. 进程内按月编排、逐日释放内存。通过 `connect_configured_duckdb(temp_policy="existing_no_spill")` 使用现有目录，禁用外部文件缓存，沿用现有内存与线程配置，不自动安装扩展。单日将五份 Silver 各投影一次至临时关系，保留所属文件频率与 `ts_code, freq, trade_date, trade_time, vol, amount`。金额先转 `DECIMAL(38,4)`，股数转 `BIGINT`。依据 v1 读取整份已发布的 Silver，不套用 v2 的盘后过滤或北交所日线校准。检查非空、所在文件频率、分区日期、股票和时间有效、同频同股同时点唯一、实际行数和股票数与凭据一致。异常输入不自行剪裁。
2. 用 DuckDB 按交易日、频率和时间分组计算时点，另按交易日及频率从同一临时关系计算日合计。两层各自执行 `CAST(round(sum(amount) / 1000, 2) AS DECIMAL(20,2))`，分别求成交股数之和和去重股票数。日汇总另取源行数和最后交易时间。按时间顺序生成 `tradeTime / tradeTimeTs / amount / vol / securityCount` 数组，按日、频率关联，输出 `stock / CN_A / READY / v1`，`build_note` 为空值，`built_at` 为带时区的实际构建时间。禁止以点金额之和代替日汇总。
3. 读当日原 Gold 五行，按 `_normalise_compare_row` 比较 13 列及每一时点，忽略构建时间和十进制无意义尾零。保留各频率前后金额、股数、股票数、源行数、变化时点数和完整业务摘要。五频等价只留回执。变化时以列式 `COPY` 生成整日候选，等价频率沿用旧行。候选结构检查含物理列、业务键、日期、频率集合、完整性和传输行数。
4. 独立于发布器执行正式检查的两步语义。先核文件版本与标记、五个唯一频率、非空有序曲线、时点归属和最后时间，再从当天已加载的源关系复算对照五行全部业务值。候选必须从磁盘解码，不能自比内存结果。原生检查单独运行时直接从相同的五份 Silver 建立上述关系。发布后校验正式文件与已验候选的摘要和身份，绑定真实检查结果。只在验收试点和指定抽样时另做正式就绪核验，禁止每个日期再读五份行情。
5. 按批准样本实际给出每频时点数。四日分别为 241、49、17、9、5，每日 321。该数用于样本复核与预算，全段逐频按真实输入核对，不强制每只股票全天满足相同时点数。原 Silver 内的盘中停牌、冻结缺口和不同频率的清洗结果按原样保留。

### 5. 发布与中断恢复

在 `lake_console/orchestrator` 使用现有虚拟环境执行模块 `orchestrator.defs.bootstrap.wealth_market_turnover_early_history_cli`。单月显式传入 `--plan`、`--operation early-turnover-YYYYMM`、`--dates`、`--storage` 和阶段。默认只读。`candidate`、`publish`、`register` 各自先预览，只有同时指定 `--apply`、本阶段 `--confirm` 及 `--environment-reviewed` 才能提交，每阶段单独退出。`summary` 只读，汇总各月时使用 `--months` 传入原计划摘要及日期列表。正式环境和具体日期在重载后按预览核准。

| 阶段 | 执行与恢复 |
| --- | --- |
| 候选 | 新执行号按月固定，回执放在 `data_lake_staging/stock_daily_downstream/run_id=<新执行号>/<日期>/gold_wealth_market_turnover/`。原操作号只读。复用 `seal_candidate` 记源、目标、规则、候选身份及摘要、实测检查、前后差异。已验候选只复核版本与回执。未封存就中断，仅重建该日；上游变化则隔离并重新预览该日。 |
| 发布 | 对本批变化日预览后复查上游、原物化、最新检查、空运行号登记占用及同日写者。按 `Pilot.publish` 的资产及日期锁保存 `prior.json`。检查挂载、权限、剩余空间与同一文件系统。复用 `promote` 的 `validated → promoting → promoted` 及 `os.replace`。一次只提升一份文件。中断后旧目标未变则续升，已替换且身份和摘要吻合则补回执，其他情况停止该日。已提升不重复写。 |
| 登记 | 只收本次已提升且与候选相符的文件。以 `inspect_records(monthly=True)`、`mark_conflicts`、`register_records` 分别预览、复核、登记与读回。按资产、交易日、检查名核对 `occupied_runless_checks`，旧物化已占用同一空运行号检查位置也要拦截。发布前冲突则不替换，发布后冲突则保留待登记。已绑定本次回执的不重复提交。 |
| 读回 | 先登记分区物化，包含路径、五行、观测列、文件版本和摘要、回执、曲线摘要、实际五份上游物化编号及 v1 标识。批量取得真实 `storage_id / run_id / timestamp` 后，再追加同日、同物化的阻断检查，核对实际检查行数 5、失败 0、`passed`、`blocking`、检查表分区、事件分区和绑定编号。沿用 `stock_daily_downstream_turnover._event` 和 `_verify` 的物化、检查绑定字段，另验规则版本及本批五频输入。 |
| 续跑及结束 | 发送前记录意图，发送后保留已发项，读回后才置 `verified`。物化已确认而尚未发检查时只补检查。回执丢失先查当批，匹配则补回执，结果不明、已验失效或他人占用不重发。错误事件只在另行确认后追加更正。已替换文件如需纠正，按真实来源重新生成并另批，不删除历史事件。 |

沿用 `run_units` 报告阶段、月份、日期、已完成数、总数、进度与耗时，逐日和每次发布、登记前检查取消。正常执行只进一个月、一次处理一天。已验证日不随重启再计算。完成后按 `review_runs` 的 UTC 起点与实际结束范围核对本批日期及相关资产的新增运行，未解释的相关运行先查清再扩大范围。

### 6. 读取、时间与空间预算

- 日期来自 95 个月的原清单。首月 21 日，单月最多 23 日。令 N 为实际重算日数、C 为其中需替换日数，`0 ≤ C ≤ N ≤ 1915`。只读预览按月读取共 95 份月计划及对应的日、频率小回执，至多 1,915 个日期、9,575 个频率组合。外部行情请求和分页均为 0，不读日线明细、生产库或 ClickHouse。必需的旧来源差异只取日期及频率，不重拉历史明细。
- 正常计算按日一组五份 Silver 投影、一份旧 Gold 对照。最多 9,575 份分钟文件和 1,915 份旧 Gold。每月分别最多 115 和 23 份。读入行数按已发布的 `silver/file.json` 中 `result.rows` 或未替换频率的 `unchanged_counts[0]` 汇总。`minutes` 下的 `result.json` 中 `rows` 仅为新增量，不得当作全文件行数。每月启动前给出总数及单日峰值，按这个数量对账。每次只在内存中对当天的六列投影做校验、分组和检查，不做跨日明细关联。当前统一配置内存限制 16 GB、4 线程，本入口禁止溢写。超出单日预算就停在该日，不扩大内存或另扫行情。
- 最多生成 C 份候选、5C 行，完整解码校验每份候选，封存、提升前和提升后按 `seal_candidate / promote` 各做一次小文件摘要核对。正式写最多 C 次原子替换，不复制正式旧文件。按一次处理一月计算，最多暂存 23 份有效候选、115 行及对应回执。预览以目标文件及源文件版本中的字节数、当批可用空间计量，试点记录实际候选大小和每阶段峰值。每批先核候选写入所需空间，空间不足停止，不能将旧文件大小当作新文件上限。
- 旧 `scope.json` 的 `files.size` 在 2014-01 至 2021-10 的 1,905 日合计五频 Silver 23,356,959,809 字节、Gold 25,872,801 字节，未含 11 月前十日及后来补入的分钟。四日试算的五频文件共 70,345,193 字节。以上是不同范围的文件长度，不能相加或当作实际扫描量。正式全段读取前先按最新版本给出选中范围的精确文件长度和投影，说明为何需要跨历史读取并单独申请。
- 每个实际发布日最多一条物化和一项阻断检查，共 `2C` 条，上限 3,830 条，单月上限 46 条。每次按月内选定集合查询。最新物化与绑定检查各一条集合查询，空运行号占用另一次。各阶段合并上游与目标键。候选、发布及登记的预览与执行均复核三项。另用一次取新物化编号，全部检查发出后已无待查位置，读回物化和检查两项。正常完整交付一组至多 `3 × 2 × 3 + 1 + 2 = 21` 次业务查询，无待查项则省略。候选首日封存后中断，重新预览和执行余日另有 `2 × 3 = 6` 次。额外的工作区、动态分区、运行核对及框架内部读写按实测单列。首日与余日各为一组，不把单月当成强制一次提交。
- 成本参考为原 2025 年 3 月 `accept.json` 的 21 日 v2 成交额阶段。候选 4.60 秒、发布 0.40 秒、登记 1.44 秒，累计 6.44 秒，未计预览、进程启动、终验及生产同步。v1 不套用该时长作保证。首日和首月分别记录 SQL 数、实际扫文件数、行数、字节、阶段时间及峰值内存。若重复扫描五频明细、退化为按日查事件历史、触发非计划作业或漏验，先修正再扩批。
- 每次中断只复核当前组相关版本、回执和对应阶段证据。最多重算一个未封存日期的五份 Silver 和一份旧 Gold。已封存则追加所需的候选或正式小文件核验，登记中断仅查受影响组的最新物化、检查和占用。终验合并月回执、日期差集和登记编号，复用批次读回。抽查首日及末日就绪最多另读 10 份 Silver、2 份 Gold，首日当场验收后不再重复。异常只查受影响日。分阶段实测后再估计剩余时长。

### 7. 开发顺序与隔离验收

依次完成以下步骤，每步先审计再继续。测试使用项目现有虚拟环境、仓库外临时文件和隔离实例。生产连接及任务提交用会令测试失败的替身，验证从未调用。下表为设计验收条件。

| 步骤及位置 | 通过条件与反例 |
| --- | --- |
| 原合同、检查和就绪判断。`tests/test_gold_wealth_market_turnover_asset.py`、`test_gold_wealth_market_turnover_checks.py`、`test_gold_wealth_market_turnover_lake_readiness.py` | 先复现现行检查拒绝早期 v1。两时点各 6 元时，每点 0.01 千元、日合计 0.01 千元，累加两个点会误得 0.02。按字面预期核对原生检查和就绪。时间顺序错、错日、缺频、重复键、等行数错股数、漏最后时点、曲线改值、非法版本均拒绝。正确跨频差异和正常舍入不误拒。2021-11-15 仍按 v2，保留 2026-06-22 的 v1 拒绝用例。`test_gold_wealth_market_turnover_prod_core_sync.py` 验证生产加载器拒绝早期 v1。 |
| 月度清单和候选。拟增 `tests/test_wealth_market_turnover_early_history.py` | 按真实回执结构覆盖变更与未替换频率、仅零价变化、三股冻结、8 月或 9 月独有追加、缺回执、跨月、越界和父版本失效。按一个样本日及最大月 23 日的隔离数据核对扫描次数与事件查询次数。候选等价不写正式文件，单频变化保留其余四频。首日真实候选另对照第 1 节样本。 |
| 文件和事件。上述新测试及 `test_stock_daily_downstream_turnover.py` | 在隔离实例模拟未注册、旧检查占用、同数异值、替换前后退出、物化后退出、检查回执丢失、重复恢复和取消。证明未产生错日、重复登记或错误覆盖。原生检查以真实分区传入，核对定义、检查事件及执行表分区。验证摘要冲突时不发布、无物化不补检查。 |
| 运行边界。`test_wealth_market_turnover_history_bootstrap.py`、`test_wealth_market_turnover_runless_events.py` 和相关目录、定义、生产读取测试 | 旧历史工具和最近 20 日限制不变。Gold 目录支持单独审批的登记，生产目录不变。核对旧月汇总不会读到专项新回执。预览零写入。静态和隔离执行共同证明无自动生产、无新调度、无外源及日线明细读取。 |

### 8. 开工审计和正式放行

现有代码已具备候选封存、原子提升、按集合核验、事件绑定和恢复能力。差距限于早期公式与检查、目录声明、独立历史入口和测试。管理员已确认还原样本的适用性、仅此 Gold 的事件策略和上述隔离验证范围。设计审批不含重载、跨全历史数据读取、创建正式暂存目录、写湖或登记事件。

正式预览需确认代码版本及已加载位置、真实目标日期、读写开销和已占用位置。先核准候选范围，再按候选实际差异核准发布，登记前单列确切待写数和冲突。首日 2014-01-02 完整验收后才放行首月其余 20 日，再按月执行。每次阶段切换不重复生成已验证输入。实际无变化只留证明，不制造物化。期末以 1,915 日与已验收、等价、无影响、待处理四组不重不漏为准。已验收的每份文件必须对应五行、一次真实物化和一项绑定通过的检查。只报告实际完成范围。

### 9. 2026-12-15 隔离验收与重载边界

本轮只复用第 1 节已有试算和原回执格式。测试在仓库外使用临时 Parquet、DuckDB 和独立 Dagster 实例，不查询正式行情或生产库。下列结果只覆盖开发与隔离验收。

| 目标 | 实现和隔离证据 |
| --- | --- |
| 按 v1 计算并验收五行 | `wealth_market_turnover_contract.py` 的 `audit_turnover_gold` 供原生检查和 Lake 就绪判断共用。先复现旧检查拒绝合法 v1，再验证两时点各 6 元的舍入、跨频差异和第 1 节首日金额量级的人工样本。原比较会把 100.5 股转成 100 股，现对 v1 先校验成交股数与股票数。混版、错日、乱序、缺时点、重复键和同数异值均未通过。生产加载器仍拒绝 v1。 |
| 复用现有证据 | `bootstrap/wealth_market_turnover_early_history.py` 读取原月计划和分频回执，已覆盖未替换频率、仅改价格、8 月和 9 月单独追加、冻结名单变化、缺证和版本变化。等价文件不提升，只有 30 分钟一行变化的样本保留其余四行的构建时间。专项回执独立保存。 |
| 正确恢复和登记 | 原文件替换前、替换后、物化后和检查后分别中断，恢复后每个发布日仅一条物化和一项绑定检查。隔离实例核对检查执行表、事件的分区及物化编号。发布前占用不替换，发布后占用仍待登记。未注册、空间不足、候选被改或自动选中目标日均拦截。 |
| 效率 | `tests/test_wealth_market_turnover_early_history.py` 用 23 日、每个频率每天两行的人工样本分别连续执行和首日封存后中断续跑。两次各 115 份 Silver 文件，每份仅一次投影，预览不读行情列。各执行 368 条 DuckDB 语句，包含建表、检查和释放。按第 6 节统计事件集合查询，连续执行 21 次，中断续跑 27 次，含中断前 6 次。两次均读回 23 个不同物化编号及 23 个不同检查编号。该样本不代表正式数据耗时或内存峰值。 |
| 工作区及生产边界 | CodeGraph 的 `explore`、`impact` 与实际调用点核对覆盖资产、检查、就绪、生产加载、下游任务及消费查询。独立加载 Definitions 通过，原日更作业仍只有一个。专项仅为离线模块，未新增作业、调度或分区。生产连接与任务提交替身未被调用。正式工作区、当前在途任务和实际检查位置仍须重载后只读核验。 |

隔离验收阶段停在重载前，未创建正式候选、替换正式文件或写入正式事件。重载和单独批准后的记录如下。

<a id="early-turnover-january"></a>

### 10. 2014 年 1 月正式验收和剩余耗时估算

2026-12-15 使用提交 `260332483` 的离线入口。管理员批准先完成 2014-01-02 的候选、正式发布与事件登记，验收通过后继续当月其余 20 日。原月计划摘要为 `9de4499938c2b54646142b91d31442afcc1ca0255aadc43293dfee8244fb8cce`。新回执在 `/Volumes/datasource/data_lake_staging/stock_daily_downstream/run_id=early-turnover-201401/`，按日期查 `gold_wealth_market_turnover/{file,prior,events}.json`，耗时及运行核对分别见 `timings/` 和 `reviews/`。

| 范围 | Silver 分钟输入 | 候选阶段 | 发布阶段 | 登记阶段 | 进程峰值 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 月 2 日 | 5 份，754,029 行，11,637,510 字节 | 1.287 秒 | 0.090 秒 | 0.173 秒 | 410.41 MiB |
| 当月其余 20 日 | 100 份，15,107,544 行，231,785,020 字节 | 3.963 秒 | 0.354 秒 | 1.244 秒 | 534.59 MiB |

1. 每日五频均有变化。首日 30 分钟股票数从 2,155 增至 2,349，日成交额从 146,157,162.67 增至 157,585,250.23 千元，一分钟日成交额为 157,620,053.61 千元，均与第 1 节相符。首日物化编号 `9003932`，检查编号 `2127181`。
2. 按实际回执核对，候选阶段共投影 105 份 Silver、15,861,573 行，读取 21 份旧 Gold 共 278,989 字节。文件长度不等于磁盘实际读取量。五频均变化，每日按代码路径计旧文件核对 2 条、投影和统计 2 条、计算及取结果 2 条、写候选 1 条、候选核对 2 条、复算 1 条、释放临时表 2 条，共 12 条 DuckDB 语句，合计 252 条。按第 6 节两组各 21 次事件集合查询。上述为按执行路径推算，未启用 SQL 追踪，不含重载后的整月预览、框架查询、首尾就绪抽查与额外登记核对。
3. 合计发布 21 份 Gold 共 277,334 字节、105 行，6,741 个时点发生变化。月汇总 21 日均为 `verified`，无待处理日。21 条物化和 21 项阻断检查编号分别唯一。逐项确认事件内容、执行表交易日和绑定的物化编号。首日附加查询误用检查事件的通用索引列和 `passed` 字段，已核对当前 Dagster 的检查事件正文使用 `partition` 和 `success`，执行表状态为 `SUCCEEDED`。其余 20 日按真实存储字段一次汇总通过。未重发事件。首尾各追加一次正式就绪抽查，另读 10 份 Silver、2 份 Gold，两次均为五行通过、零失败。
4. 工作区中日更 Sensor 运行，19:30 起选择最近 10 个预期交易日，与此次日期无交集。每阶段及北京时间 14:22:28 至 14:27:08 的完整窗口均无计划外相关运行。未更改 Raw、Silver、日更或生产库，未取外源。

**剩余 94 个月的估算。** 2014-02 至 2021-11-12 尚有 1,894 个交易日待核实。沿用每月一组，假设全部需要处理、设备和文件规模与本次 20 日批次相近且无冲突。三次预览和三次执行的命令进程合计 15.948 秒，含 5.561 秒阶段耗时。另计月汇总 0.930 秒、首尾抽查 2.371 秒和整段运行核对 1.324 秒。按 `5.561 × 1894 / 20 + (15.948 - 5.561 + 0.930 + 2.371 + 1.324) × 94` 估算程序耗时约 32 分钟。

按本轮逐阶段发起命令并核对结果的节奏，20 日预览工具调用约 6.9 秒，从候选阶段开始至整段运行核对结束约 71.1 秒，合计约 78 秒。按 `78 × 94 / 60` 估算约 122 分钟，含工具调用和阶段间核对，不能再加上前述 32 分钟。实际耗时还受后期分钟行情规模、运行负载、无需处理的日期和异常影响，未计等待管理员批准。未读取其余月份的行情。

<a id="early-turnover-remaining"></a>

### 11. 剩余 94 个月连续执行

2026-12-15 管理员批准按第 3 至 8 节连续处理 2014-02-07 至 2021-11-12 的 1,894 个交易日。原计划逐月摘要及全部 95 个月的日期并集摘要已核对一致，2021 年 11 月仅取前 10 日。2014 年 1 月只复用已验收结果。需按当前 Silver 修复早期 Gold，无法用旧 Gold 推知分钟增量的逐时点合计。最多投影 9,470 份已发布分钟文件，对照 1,894 份旧 Gold，完整文件长度按每月预览计。上限为发布 1,894 份各五行的文件，追加同数物化和阻断检查。既有文件长度、单日内存及中断恢复开销见第 6、10 节。

使用提交 `260332483` 的原离线入口，按月份顺序调用。临时批处理只负责传递原月计划、日期子集、各阶段预览的确认摘要与实时环境核对记录，逐日核对差异后按月发布，写入均由原入口完成。保留每阶段独立预览、执行、退出和回执。每月只核对当批登记编号和文件回执，复用已经读回的证据，首尾就绪抽查沿用第 6 节。用第 1 节的三个剩余样本核对候选金额。以第 10 节的真实存储字段核对检查。常规阶段耗时以回执为准。不得重查已验收的历史分钟明细或启动日更。

遇到证据、文件或事件冲突，按日期隔离并记录原因，使用新的日期子集重新预览未完成部分。中断时先核对回执，已发布的文件只补缺失登记，结果不明不重发。其他月份继续。若工作区、实例或计划整体不匹配，暂停受影响的写入。终验复用月汇总和首月回执，核对日期并集、各状态数量、登记编号唯一性和修复时段相关运行。不接入外源，不触发生产同步。

#### 11.1 实际结果

2026-12-15 北京时间 14:35:20 至 15:01:00 完成连续执行。94 个月的 1,894 日中，1,892 日通过、2 日单列。按原日期摘要合并首月的 21 日，95 个月共 1,915 日，1,913 日通过，无等价或无影响日，待处理 2 日。物化编号和检查编号分别唯一。正式回执按月保留在 `/Volumes/datasource/data_lake_staging/stock_daily_downstream/run_id=early-turnover-YYYYMM/`，原下游回执未改动。

| 本批验收项目 | 结果 |
| --- | --- |
| 年度通过日数 | 2014 年 2 月起 224 日，2015 年 244 日，2016 年 244 日，2017 年 243 日，2018 年 243 日，2019 年 244 日，2020 年 243 日，2021 年截至 11 月 12 日 207 日 |
| 五频输入 | 9,460 份股票分钟行情 Silver，合计 1,928,902,803 行、31,669,455,402 字节，单日最多 1,452,846 行。按文件长度、回执及逐频校验计，五频行数相加含不同频率，不能视为独立的一分钟行情数 |
| 市场分时成交额 Gold | 对照旧文件 25,703,984 字节，原子替换 1,892 份共 25,557,789 字节。9,460 行均有业务差异，607,332 个时点变化。每一日的 30 分钟日合计都增加 |
| 事件和检查 | 新增 1,892 条物化和 1,892 项通过的阻断检查。按当月新编号集合核对物化分区、检查正文、执行表分区和绑定编号，均一致。北京时间 14:35:15 至 15:01:15 无计划外相关运行 |
| 样本核对 | 2015-07-01、2020-03-23、2021-11-12 的 30 分钟新旧日合计和当前一分钟日合计均与第 1 节的独立试算相符。复用首日就绪结果，末日另读五份 Silver 和一份 Gold，检查 5 行，失败 0 行 |

按月阶段回执，候选计算及校验合计 430.37 秒，发布 32.82 秒，登记 132.32 秒，进程峰值 774.44 MiB。连续批处理用时约 25 分 41 秒，包括调用、逐月复核及汇总，2 月候选预览已提前完成并复用。第 10 节按逐次人工发起命令估算的等待不再逐月发生。按第 10 节相同执行路径推算，变更文件计算约 1,892 × 12 = 22,704 条 DuckDB 语句，事件集合查询 94 × 21 = 1,974 次，另有每月一次按新编号核对的聚合查询。上述推算不含框架查询、选日、运行核对和末日抽查，未对正式任务开启 SQL 追踪。

#### 11.2 两日未发布的原因

原月的 `minutes/<频率>/latest.json` 仍指向当时的发布。此后[股票日线专项第 34 节](dagster-stock-daily-migration-low-level-design.html)使用 `correction/` 单独交付了两次更正。核对小回执和文件身份，旧版本与更正前版本相符，更正后版本与当前文件相符，更正回执均含四项检查编号。早期成交额入口只使用原月回执，所以在读取分钟明细之前就跳过了这两日。

| 交易日 | 更正的股票分钟行情 | Silver 行数 | 原物化编号 → 更正后编号 |
| --- | --- | ---: | ---: |
| 2017-11-27 | 300727.SZ 的 60 分钟 | 16,185 → 16,190 | 8911726 → 8978480 |
| 2021-08-23 | 001212.SZ 的一分钟 | 1,070,040 → 1,070,281 | 8849297 → 8978595 |

原批次未生成这两日的成交额候选，未发布或登记。后续按第 12 节单独处理。

<a id="early-turnover-corrected"></a>

### 12. 两笔已发布分钟更正的使用和验收

2026-12-15 管理员批准第 11.2 节两日的方案、开发、隔离测试和市场分时成交额 Gold 正式修复。先验收 2017-11-27，再执行 2021-08-23。每次只传当日及所属原月计划，沿用同月早期成交额操作号。第 11 节核实两日未发布。不得重做其他 1,913 日，不改分钟行情、冻结名单、既有回执、历史事件、调度及生产数据。

#### 12.1 代码和证据

CodeGraph 的 `explore`、`impact` 和实际调用点表明，问题发生在 `wealth_market_turnover_early_history._silver_source` 将原月版本交给 `stock_daily_downstream_turnover._inputs` 时。后者要求文件版本未变，原月凭证无法代表更正后的版本。更正生产者 `stock_daily_downstream_correction.prepare / bind_silver / register` 单独保存批准清单、文件和原生检查回执，未改写旧凭证。只改早期离线模块的来源选择和对应测试。原命令、共享取证函数、生产读取、API、前端、工作区定义和日更均不改。

1. 仅按第 11.2 节的日期、代码、频率和增量识别。读取 `correction/review.json`，核对请求的日计划摘要和 `digest([request, prior])`。原月 `latest.json` 指向的原始 Silver 文件回执、物化编号、目标和版本须与 `prior` 一致。只读取清单内本次范围下指定频率的 `silver/file.json`、`silver/events.json`。不扫描目录找最新文件，不在原始版本不符时任意接受新文件。
2. 更正文件须为已发布的同路径、同日线物化、同频率 Silver。核对前后文件身份、批准摘要、行数增加 5 或 241、四项检查零失败、旧新物化与回执摘要。通过当日一次集合查询已有的证据核对当前物化的来源回执、检查编号和检查运行。复用 `_inputs` 对已发布版本的检查分支，验证日线及 Raw 输入版本、Silver 物理身份，复用 `current_proof` 核对四项检查均阻断、通过、分区正确且绑定当日当前物化。采用更正后的整份行数、股票数和物化编号。其他四频仍按原月回执处理。任何一环缺失或不符即保留待处理，不使用旧行或自造证据。
3. 新版本、整份计数和编号继续进入原预览摘要和文件回执。更正增量本身证明当日需重算。按第 4 至 6 节复用候选、发布和登记流程，每阶段分别预览和复核，确认旧物化未变、无检查占用和在途冲突后才提交。沿用正式实例和目录、同文件系统替换、阶段回执和运行核对。中断后重用已封存结果，未完成最多重算当日，发布后只补缺少的登记，结果不明先停。更正只在离线入口生效，无需重载。

#### 12.2 成本与验收

每次候选预览或执行每个目标日只额外读取更正清单及两份更正回执，原月凭据只读一次。无额外历史事件查询。每个日期按一组执行，沿用每组至多 21 次事件集合查询。合计最多读 10 份分钟文件、2 份旧 Gold，预览按现版本给出全文件长度、行数和空间，沿用 16 GB、4 线程和禁止溢写的设置。最多发布两份五行 Gold，追加两条物化、两项阻断检查。验收使用已解码候选、发布摘要、登记读回和每组一次检查表聚合，复用第 11 节的日期差集，不另扫行情。异常只处理目标日。

隔离测试先复现原月版本被拒。按真实更正清单和事件格式构造两天的样本，使用真实临时文件、隔离实例与检查作业，模拟分钟检查的业务计算。核对行数、股票数、物化和五频计算，原始凭证不变。覆盖错股、错频、旧版本或物化不符、清单或发布摘要错误、缺证、检查绑定或运行不符、非指定日不接受更正、等价频率及断点恢复。正式执行先核对两日预览，再逐日读回五行、零失败和新事件绑定，按原 1,915 日差集核销。

#### 12.3 两日正式验收与 P1 汇总

2026-12-15，原程序在隔离样本上因原月版本已变化而跳过目标日期。修改后，早期市场分时成交额、股票分钟更正、下游成交额、Gold 检查和就绪判断五组测试共 70 项通过。正式预览确认第 11.2 节两笔新物化及各自四项检查，未发现登记冲突。按原操作号 `early-turnover-201711` 和 `early-turnover-202108` 各处理一天，前一天确认通过后再执行后一天。

| 交易日 | 30 分钟股票数 | 30 分钟日合计（千元） | Gold 物化编号 | 阻断检查执行编号 |
| --- | ---: | ---: | ---: | ---: |
| 2017-11-27 | 3,048 → 3,238 | 415,732,099.20 → 430,712,551.04 | 9007858 | 2129099 |
| 2021-08-23 | 4,265 → 4,441 | 1,301,418,847.32 → 1,321,985,484.00 | 9007860 | 2129100 |

表中差额包括原 Gold 生成后补齐的全部股票分钟行情。第 11.2 节的两笔更正只解释原批次为何跳过这两天。每个频率均使用各自的已发布行情，未将不同频率的合计强制对齐。

两日分别使用 1,039,398 和 1,425,561 行五频输入。10 份 Silver 文件合计 41,033,521 字节，2 份旧 Gold 合计 27,499 字节，均按文件长度计。两份新 Gold 共 27,173 字节、10 行。两日各有 321 个时点发生变化，候选读回与计算结果一致，失败 0 行。按阶段回执，首日候选、发布和登记分别耗时 2.760、3.675、0.286 秒，次日分别为 8.418、10.667、9.699 秒，不含预览、进程启动和阶段之间的核对。

两次登记后均按新增编号核对当天物化、检查事件和检查执行表。交易日、资产和绑定编号一致，阻断检查均通过，两份汇总均为 `verified`。北京时间 15:11:37 至 15:15:07 未发现相关运行。复用第 11.1 节汇总，原 1,913 日加上与待处理清单完全对应的两日，95 个月合计 1,915 日通过，待处理 0 日。未重查其余日期，未改动上游、生产数据或日更调度。

## 2026-12-12 股票日线下游专项的入口边界（当时的方案）

本节为待开发设计，操作依据是[股票日线下游 LLD 第 13 至 16 节](dagster-stock-daily-migration-low-level-design.html#downstream-turnover)。本文件第 17 节的已完成批次不能直接重放。

1. 先以日期和频率筛选变化。现行 `plan_wealth_market_turnover_history` 将开始日期收敛到 2021-11-15，还会排除无北交所日线的日期。不能直接拿一个起止区间去覆盖本次清单。需要按清单限制输入，并单列遗漏、保留与阻断的日期。原始版本、五频行、交易时点和北交所代码必须有依据。
2. 对更早且分钟输入确有变化的日期，先核实原 Gold 是否按本文件旧版公式产出。沿用分钟成交额按时点求和后除以 1,000 保留两位、成交量求和、去重证券数及有序时点数组。日合计直接从原始精度求和，不累加已舍入的点。只对无变化的旧样本先做等价验证，未通过不发布。不得用现行北交所校准公式覆盖旧版，不扩大生产表的历史同步范围。
3. 2024-11-28 五频无北交所分钟，当前 Gold 保留 v1，生产表无记录。原例外保留只说明没有可靠替代来源，不产生新验收记录或生产同步许可。2023-07-11 的一分钟例外单独保留。日更作业同时选中生产资产，禁止当作仅修 Gold 的入口。

### 原阶段状态

状态：WMT-1 至 WMT-6 已按原口径闭环。WMT-7/WMT-7R 的 R0A/R0B、R1 Raw、R2 Silver、R3 QFQ、R4 MACD/KDJ/state/分钟九转、R5 Gold/Prod 及 R6 最近窗口递推资产事件刷新已于 `2026-08-27` 正式完成；R5 覆盖 `2021-11-15..2026-08-25` 的 `1,159` 个交易日，实际变化 `1,158` 日、canonical no-op `1` 日，Prod 与正式 Lake 已完成统计和代表日期逐字段对账。`2023-07-11:1m` 按冻结的 `SOURCE_UNUSABLE_SKIP` 保留旧事实，另外四频正常重建。R6 只对两份 actual-changed recursive manifest 并集中的 17 个递推资产追加 `283` 条 materialization 与 `563` 条 latest-bound blocking check；不补 WMT/Prod、Raw、Silver、QFQ 本体历史事件，不改 runs、run tags 或 dynamic partitions。Planner 继续要求在 candidate 前批量核验所有 rebuild 日期/频率的北交所代码集合和唯一 `15:00` 行；新增缺口必须重新经过 bounded R0-R4，不允许在 WMT writer 中绕过。WMT-7 生效后，本文第 16、17 节覆盖前文中与“只读五频分钟线”有关的旧实现口径；WMT-1 至 WMT-6 的执行记录继续保留为历史审计事实。本文档是 [Dagster Gold Wealth Market Turnover Dataset Design](dagster-gold-wealth-market-turnover-dataset-design.md) 的编码级落地方案和执行对账记录。

## 0. 依据和硬口径

已重新阅读：

1. `/Users/congming/github/goldenshare/AGENTS.md`
2. `/Users/congming/github/goldenshare/lake_console/AGENTS.md`
3. `/Users/congming/github/goldenshare/lake_console/orchestrator/AGENTS.md`
4. `/Users/congming/github/goldenshare/lake_console/orchestrator/CODING_STANDARDS.md`
5. `/Users/congming/github/goldenshare/lake_console/docs/design/dagster-data-pipeline-performance-governance.md`
6. `/Users/congming/github/goldenshare/lake_console/docs/design/dagster-asset-schema-contract-design.md`
7. `/Users/congming/github/goldenshare/lake_console/docs/design/dagster-gold-wealth-market-turnover-dataset-design.md`
8. `/Users/congming/github/goldenshare/wealth/docs/pages/market-overview/turnover-minute-snapshot-plan-v1.html`

CodeGraph 审计范围：

1. `gold_market_breadth_daily`：确认 gold derived asset、path、schema、catalog、checks、job 的现有模式。
2. `batch_silver_stk_mins_lake_readiness`：确认股票分钟线 silver readiness helper 的位置、签名和正式消费者。
3. `STOCK_MINS_SILVER_RUN_START`：确认当前 silver 日更时间为 `time(19, 15)`。财富市场成交额 sensor 自身独立使用 `GOLD_WEALTH_MARKET_TURNOVER_RUN_START`，现行时间见 §8.1。
4. `lake_console/orchestrator/src/orchestrator/defs` 文件树：确认新增落点在现有 `assets/checks/jobs/sensors/asset_guards/bootstrap/run_contracts/catalog` 结构内。
5. `gold_wealth_market_turnover` / `gold_wealth_market_turnover_update_job` / `gold_wealth_market_turnover_update_job_sensor`：确认当前 job 只选择 gold asset 和一个 check，sensor 当前只围绕 gold readiness 触发。
6. `ProdPostgresResource`：确认当前 prod Postgres resource 的 `connect()` 固定 `readonly=True` 和 `autocommit=True`，不能用于 WMT-6 写 prod serving。
7. `prod_ch_share_fact_market_breadth_daily`：确认现有 prod serving 同步采用下游 asset 表达，不把 prod 写入塞进上游 gold asset。

WMT-1 到 WMT-5 历史硬口径（WMT-7 对数据源与计算公式的变更见第 16 节）：

1. 只新增 `gold_wealth_market_turnover` 资产族，不改现有 Wealth API、旧 serving 表、旧 CLI。
2. 数据源只读 `silver_stk_mins` 五个频度文件。
3. 输出 `points_json` 必须是 DuckDB/Parquet 可校验的 `JSON` 逻辑类型，不允许降级为 `VARCHAR`。
4. 每个交易日输出一个 parquet，文件内恰好五行，对应 `1/5/15/30/60`。
5. 只暴露一个 blocking check：`gold_wealth_market_turnover_integrity_check`。
6. check 内部两阶段：`file_contract` 和 `recomputed_from_silver`。
7. 历史 backfill 必做，范围对齐 `silver_stk_mins` 历史范围。
8. 历史文件生成走 `Direct Lake Bootstrap + Runless Event Backfill`，不走 Dagster backfill 为全历史创建 run。
9. 历史 runless 状态只补最近 20 个交易日，不补全历史 materialization/check event。
10. 日更 sensor 默认 `STOPPED`，窗口固定为 `19:50`，且必须等五个 silver 频度全 ready；该时间与 `stock_mins_silver_sensor` 独立。
11. 部分频度 ready 时，全失败，不写部分结果。
12. 不新增 resource、数据库表、summary asset、readiness asset、status manifest 或配置项。
13. 不运行 `dg`、job、sensor、materialize、backfill 或正式 instance 命令，除非单独审批。

WMT-6 新增硬口径：

1. 目标是把 `gold_wealth_market_turnover[trade_date]` 同分区写入 prod `core_serving.wealth_market_turnover_snapshot`。
2. 不新增独立 job；扩展现有 `gold_wealth_market_turnover_update_job` selection。
3. 不把 prod DB 写入直接塞进 `gold_wealth_market_turnover` asset 函数；新增下游 asset `prod_core_wealth_market_turnover`。
4. `prod_core_wealth_market_turnover` 只依赖并读取同分区 gold parquet，不读 silver、raw、Tushare 或旧 `src.biz` 服务。
5. 当前 `ProdPostgresResource` / `prod_postgres` 保持只读，不修改语义；prod 写入必须新增 `ProdPostgresWriteResource` / `prod_postgres_write`。
6. prod 写入必须事务性 replace 单日分区：delete exact partition + insert 5 rows + read-back audit + commit。
7. 第一版不新增 prod sync check；用 asset 内部写前/写后校验承载质量门禁。若后续治理另行要求 check，最多一个 blocking check。
8. sensor ready 语义升级为 gold 和 prod sync 都 ready；gold ready 但 prod sync missing 时仍可提交同一个 job。
9. prod sync 失败不污染 gold lake；同 partition 重跑必须幂等。
10. WMT-6 只设计日常单分区同步；本轮不做历史 3030 分区 prod 回灌。

## 1. 目标文件清单

### 1.1 生产代码

| 文件 | 变更 |
| --- | --- |
| `lake_console/orchestrator/src/orchestrator/defs/run_contracts/asset_column_schemas.py` | 新增 `GOLD_WEALTH_MARKET_TURNOVER_SCHEMA` 和列名 tuple 派生使用点。 |
| `lake_console/orchestrator/src/orchestrator/defs/paths.py` | 新增 `gold_wealth_market_turnover_path(root, partition_key)`。 |
| `lake_console/orchestrator/src/orchestrator/defs/catalog/name_mapping.py` | 新增 `wealth_market_turnover -> 财富市场成交额快照`。 |
| `lake_console/orchestrator/src/orchestrator/defs/catalog/lake_assets.py` | 新增 check tuple、partition model、catalog entry。 |
| `lake_console/orchestrator/src/orchestrator/defs/wealth_market_turnover_contract.py` | 新增共享 SQL、写入 helper、文件契约 audit、silver 重算 audit；供 asset/check/readiness 复用，避免 active asset 与 check 互相 import。 |
| `lake_console/orchestrator/src/orchestrator/defs/assets/wealth_market_turnover.py` | 新增正式 asset，调用共享 SQL/writer/helper。 |
| `lake_console/orchestrator/src/orchestrator/defs/checks/wealth_market_turnover_checks.py` | 新增一个 blocking asset check，调用共享两阶段校验 helper。 |
| `lake_console/orchestrator/src/orchestrator/defs/asset_guards/wealth_market_turnover_lake_readiness.py` | 新增 sensor 热路径 gold readiness helper。 |
| `lake_console/orchestrator/src/orchestrator/defs/jobs/gold_wealth_market_turnover_update.py` | 新增 asset job。 |
| `lake_console/orchestrator/src/orchestrator/defs/sensors/gold_wealth_market_turnover_sensor.py` | 新增日更 sensor，默认停止。 |
| `lake_console/orchestrator/src/orchestrator/defs/bootstrap/wealth_market_turnover_history.py` | 新增 direct lake bootstrap 文件生成和聚合审计 helper。 |
| `lake_console/orchestrator/src/orchestrator/defs/bootstrap/wealth_market_turnover_history_cli.py` | 新增离线 CLI，默认 dry-run，apply 需显式参数。 |
| `lake_console/orchestrator/src/orchestrator/defs/bootstrap/wealth_market_turnover_runless_events.py` | 新增最近 20 日 runless event planning/report/audit helper。 |
| `lake_console/orchestrator/src/orchestrator/defs/bootstrap/wealth_market_turnover_runless_events_cli.py` | 新增 runless event CLI，默认 dry-run，apply 需显式参数。 |

说明：bootstrap/runless 文件可先进入 `defs/bootstrap/**`，但不得注册为 active asset/check/job/sensor。若后续项目要求历史工具退出 active source，需要按已有 static gates 口径删除或移出。

### 1.1.1 WMT-6 生产代码增量

| 文件 | 变更 |
| --- | --- |
| `lake_console/orchestrator/src/orchestrator/defs/resources.py` | 新增 prod Postgres serving write resource；不得修改现有 `ProdPostgresResource` 只读语义。 |
| `lake_console/orchestrator/src/orchestrator/defs/prod_db/wealth_market_turnover.py` | 新增 prod serving 写入 SQL、row mapping、事务 replace、写后读回 audit helper。 |
| `lake_console/orchestrator/src/orchestrator/defs/assets/wealth_market_turnover_prod_core.py` | 新增下游 asset `prod_core_wealth_market_turnover`。 |
| `lake_console/orchestrator/src/orchestrator/defs/jobs/gold_wealth_market_turnover_update.py` | 扩展现有 job selection，加入下游 prod sync asset；不新增 job。 |
| `lake_console/orchestrator/src/orchestrator/defs/sensors/gold_wealth_market_turnover_sensor.py` | 扩展 readiness 决策，把 prod sync asset ready 纳入链路 ready。 |
| `lake_console/orchestrator/src/orchestrator/defs/catalog/lake_assets.py` | 新增 prod sync asset catalog entry 或 serving sync registry entry，明确 source 为 `gold_wealth_market_turnover`、target 为 prod core serving。 |

说明：若实现阶段确认 catalog 需要新增 `SourceSystem.PROD_CORE_DB` 之外的写入侧枚举，应先做 catalog 口径审计；不要把 prod write metadata 混进 `gold_wealth_market_turnover` 原 entry。

### 1.2 测试代码

| 文件 | 覆盖点 |
| --- | --- |
| `lake_console/orchestrator/tests/test_gold_wealth_market_turnover_asset.py` | asset 计算、JSON、单位转换、原子替换、缺源失败。 |
| `lake_console/orchestrator/tests/test_gold_wealth_market_turnover_checks.py` | 单 check 两阶段语义、metadata failure_stage。 |
| `lake_console/orchestrator/tests/test_gold_wealth_market_turnover_lake_readiness.py` | gold readiness helper 最近窗口、完整 integrity 语义、失败样本。 |
| `lake_console/orchestrator/tests/test_gold_wealth_market_turnover_sensor.py` | 默认停止、19:50 窗口、silver 全 ready、单 tick 1 run、cursor/run key。 |
| `lake_console/orchestrator/tests/test_gold_wealth_market_turnover_job.py` | job selection 只含本 asset 和一个 check。 |
| `lake_console/orchestrator/tests/test_wealth_market_turnover_history_bootstrap.py` | direct lake bootstrap dry-run/sample/full helper，不走 Python 行循环。 |
| `lake_console/orchestrator/tests/test_wealth_market_turnover_runless_events.py` | 最近 20 日 runless event plan、dry-run 不写、apply 绑定 materialization。 |
| `lake_console/orchestrator/tests/test_asset_governance_contracts.py` | catalog、metadata、schema、path、blocking check 对账。 |
| `lake_console/orchestrator/tests/test_run_contract_static_gates.py` | 禁止 `src.biz`/raw/prod/Tushare；禁止多个 check；禁止 Dagster backfill 全历史；禁止 `points_json VARCHAR`。 |
| `lake_console/orchestrator/tests/test_batch_readiness_hotpath_performance.py` | 新 gold readiness helper hot path 读取模型和调用次数。 |

### 1.2.1 WMT-6 测试代码增量

| 文件 | 覆盖点 |
| --- | --- |
| `lake_console/orchestrator/tests/test_gold_wealth_market_turnover_prod_core_sync.py` | prod sync asset 读取 gold parquet、事务 replace、读回 audit、失败 rollback、JSON hash。 |
| `lake_console/orchestrator/tests/test_gold_wealth_market_turnover_job.py` | 现有 job selection 扩展后包含 gold asset、gold check、prod sync asset，且不包含 silver 上游。 |
| `lake_console/orchestrator/tests/test_gold_wealth_market_turnover_sensor.py` | gold ready 但 prod sync missing 时提交同一 job；gold check failed 时不写 prod；prod sync failed 后不无限自动重试。 |
| `lake_console/orchestrator/tests/test_asset_governance_contracts.py` | prod sync asset catalog / metadata / partition / source-target 口径对账。 |
| `lake_console/orchestrator/tests/test_run_contract_static_gates.py` | 禁止现有 `ProdPostgresResource` 改成 read-write；禁止 gold asset 直接 import prod write helper；禁止新增独立 prod sync job。 |

## 2. 命名对账

| 类型 | 名称 | 规则依据 |
| --- | --- | --- |
| asset | `gold_wealth_market_turnover` | `layer + asset name`。 |
| check | `gold_wealth_market_turnover_integrity_check` | `asset name + function + check`，function 为 `integrity`，承载单一正式质量门禁。 |
| job | `gold_wealth_market_turnover_update_job` | `layer + asset name + mode + job`。 |
| sensor | `gold_wealth_market_turnover_update_job_sensor` | `job name + sensor`。 |
| readiness helper | `batch_gold_wealth_market_turnover_lake_readiness` | 真 batch，窗口级读取模型。 |
| path helper | `gold_wealth_market_turnover_path` | 稳定资产路径职责。 |
| schema | `GOLD_WEALTH_MARKET_TURNOVER_SCHEMA` | 稳定字段契约。 |
| bootstrap CLI | `wealth_market_turnover_history_cli` | 历史文件生成，不进入 daily path。 |
| runless CLI | `wealth_market_turnover_runless_events_cli` | 最近 20 日状态补录，不进入 daily path。 |
| WMT-6 prod sync asset | `prod_core_wealth_market_turnover` | prod core serving 同步资产，表达目标系统和业务表身份。 |
| WMT-6 write resource | `ProdPostgresWriteResource` / `prod_postgres_write` | prod PostgreSQL 写入 resource，和只读 `ProdPostgresResource` / `prod_postgres` 区分。 |

## 3. Schema 和字段契约

### 3.1 `GOLD_WEALTH_MARKET_TURNOVER_SCHEMA`

`GOLD_WEALTH_MARKET_TURNOVER_SCHEMA` 新增到 `asset_column_schemas.py`：

```python
GOLD_WEALTH_MARKET_TURNOVER_SCHEMA = (
    ColumnContract("type", "VARCHAR", "主体类型，首期固定 stock"),
    ColumnContract("market", "VARCHAR", "市场标识，首期固定 CN_A"),
    ColumnContract("trade_date", "DATE", "交易日"),
    ColumnContract("freq", "SMALLINT", "分钟周期，支持 1/5/15/30/60"),
    ColumnContract("build_status", "VARCHAR", "构建状态，Lake 文件只保存 READY"),
    ColumnContract("latest_trade_time", "TIMESTAMP", "该交易日该频度内最新分钟点"),
    ColumnContract("total_amount", "DECIMAL(20,2)", "全市场成交额，单位千元"),
    ColumnContract("total_vol", "BIGINT", "全市场成交量"),
    ColumnContract("security_count", "INTEGER", "参与统计证券数"),
    ColumnContract("source_row_count", "BIGINT", "参与汇总的 silver 行数"),
    ColumnContract("points_json", "JSON", "完整分钟点数组，按 trade_time 升序"),
    ColumnContract("build_version", "VARCHAR", "构建版本，首期固定 v1"),
    ColumnContract("built_at", "TIMESTAMP WITH TIME ZONE", "本次生成时间"),
    ColumnContract("build_note", "VARCHAR", "构建说明，正常为空"),
)
```

派生常量放在 `wealth_market_turnover_contract.py`，避免 `asset_column_schemas.py` 变成运行逻辑承载文件：

```python
GOLD_WEALTH_MARKET_TURNOVER_COLUMNS = tuple(
    column.name for column in GOLD_WEALTH_MARKET_TURNOVER_SCHEMA
)
GOLD_WEALTH_MARKET_TURNOVER_COLUMN_TYPES = {
    column.name: column.type.upper()
    for column in GOLD_WEALTH_MARKET_TURNOVER_SCHEMA
}
```

约束：

1. `points_json` 必须是 `JSON`。
2. 若 DuckDB `DESCRIBE` 无法稳定显示 `JSON`，实现必须停止并汇报，不得把 schema 改成 `VARCHAR`。
3. materialization metadata 只写 observed columns，不写 definition schema。

### 3.2 Path

新增到 `paths.py`：

```python
def gold_wealth_market_turnover_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        GOLD,
        "wealth",
        "market_turnover",
        f"trade_date={partition_key}",
        "part-000.parquet",
    )
```

path template：

```python
lake_path_template(
    gold_wealth_market_turnover_path(
        PATH_TEMPLATE_LAKE_ROOT,
        PATH_TEMPLATE_PARTITION_KEY,
    )
)
```

禁止：

1. asset、check、catalog、bootstrap 中手写另一套正式路径。
2. 输出到 repo、home、`/tmp` 或 lake root 外。

## 4. Asset 低层设计

### 4.1 Asset definition

文件：`defs/assets/wealth_market_turnover.py`

签名：

```python
@dg.asset(
    name="gold_wealth_market_turnover",
    deps=[
        "silver_stk_mins_1m",
        "silver_stk_mins_5m",
        "silver_stk_mins_15m",
        "silver_stk_mins_30m",
        "silver_stk_mins_60m",
    ],
    partitions_def=cn_a_stock_mins_silver_trade_days,
    group_name="wealth",
    tags=build_asset_tags(
        layer=AssetLayer.GOLD,
        data_domain=DataDomain.DERIVED_METRIC,
    ),
    metadata=build_asset_definition_metadata(
        dataset_id="wealth_market_turnover",
        source_system=SourceSystem.DERIVED,
        data_contract="wealth_market_turnover_snapshot",
        path_template=...,
        column_schema=GOLD_WEALTH_MARKET_TURNOVER_SCHEMA,
        extra_metadata={
            "calculation_contract": (
                "source=silver_stk_mins; freqs=1/5/15/30/60; "
                "amount is converted from yuan to thousand_yuan; "
                "points_json stores full minute point array."
            ),
        },
    ),
    description="财富行情市场总览成交额分钟快照。",
)
def gold_wealth_market_turnover(
    context: dg.AssetExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
) -> dg.MaterializeResult:
    ...
```

资源：

1. `LakeRootResource`
2. `DuckDBResource`

实现必须调用 `lake_root.ensure_available_for_run()`。

### 4.2 输入路径计划

新增 dataclass：

```python
@dataclass(frozen=True, slots=True)
class WealthMarketTurnoverInputPath:
    freq: int
    path: Path
```

函数：

```python
def wealth_market_turnover_input_paths(
    lake_root: Path,
    partition_key: str,
    freqs: Sequence[int] = STK_MINS_FREQS,
) -> tuple[WealthMarketTurnoverInputPath, ...]:
    ...
```

校验：

1. `freqs` 必须等于 `STK_MINS_FREQS`，默认 `(1, 5, 15, 30, 60)`。
2. 缺任一输入文件，抛 `FileNotFoundError`，不写目标。
3. 输入文件存在但行数为 0，抛 `ValueError`，不写目标。
4. 输入文件 `freq/trade_date` 不匹配，抛 `ValueError`，不写目标。
5. 输入文件有 `(ts_code, trade_time)` 重复，抛 `ValueError`，不写目标。

### 4.3 SQL 构造

新增：

```python
def wealth_market_turnover_select_sql(
    *,
    input_paths: Sequence[WealthMarketTurnoverInputPath],
    partition_key: str,
    built_at_sql: str = "current_timestamp",
) -> str:
    ...
```

SQL 结构：

```sql
WITH source_rows AS (
  SELECT
    CAST(ts_code AS VARCHAR) AS ts_code,
    CAST(freq AS SMALLINT) AS freq,
    CAST(trade_date AS DATE) AS trade_date,
    CAST(trade_time AS TIMESTAMP) AS trade_time,
    CAST(vol AS DOUBLE) AS vol,
    CAST(amount AS DOUBLE) AS amount
  FROM read_parquet('<silver-1m>', hive_partitioning=false)
  UNION ALL
  ...
),
point_rows AS (
  SELECT
    freq,
    trade_date,
    trade_time,
    round(sum(amount) / 1000, 2) AS amount,
    CAST(sum(vol) AS BIGINT) AS vol,
    CAST(count(DISTINCT ts_code) AS INTEGER) AS security_count
  FROM source_rows
  GROUP BY freq, trade_date, trade_time
),
point_json AS (
  SELECT
    freq,
    trade_date,
    to_json(
      list(
        struct_pack(
          tradeTime := strftime(trade_time, '%H:%M'),
          tradeTimeTs := strftime(trade_time, '%Y-%m-%d %H:%M:%S'),
          amount := amount,
          vol := vol,
          securityCount := security_count
        )
        ORDER BY trade_time
      )
    )::JSON AS points_json
  FROM point_rows
  GROUP BY freq, trade_date
),
summary AS (
  SELECT
    CAST('stock' AS VARCHAR) AS type,
    CAST('CN_A' AS VARCHAR) AS market,
    trade_date,
    CAST(freq AS SMALLINT) AS freq,
    CAST('READY' AS VARCHAR) AS build_status,
    max(trade_time) AS latest_trade_time,
    CAST(round(sum(amount) / 1000, 2) AS DECIMAL(20,2)) AS total_amount,
    CAST(sum(vol) AS BIGINT) AS total_vol,
    CAST(count(DISTINCT ts_code) AS INTEGER) AS security_count,
    CAST(count(*) AS BIGINT) AS source_row_count,
    CAST('v1' AS VARCHAR) AS build_version,
    CAST({built_at_sql} AS TIMESTAMP WITH TIME ZONE) AS built_at,
    CAST(NULL AS VARCHAR) AS build_note
  FROM source_rows
  GROUP BY trade_date, freq
)
SELECT
  summary.type,
  summary.market,
  summary.trade_date,
  summary.freq,
  summary.build_status,
  summary.latest_trade_time,
  summary.total_amount,
  summary.total_vol,
  summary.security_count,
  summary.source_row_count,
  point_json.points_json,
  summary.build_version,
  summary.built_at,
  summary.build_note
FROM summary
JOIN point_json USING (trade_date, freq)
WHERE summary.trade_date = DATE '<partition_key>'
ORDER BY summary.freq
```

注意：

1. `read_parquet(...)` 必须用 `hive_partitioning=false`。
2. SQL 必须显式字段投影。
3. 输出顺序必须与 `GOLD_WEALTH_MARKET_TURNOVER_SCHEMA` 一致。
4. `ORDER BY freq` 固定输出顺序。
5. `built_at_sql` 只用于测试注入稳定时间；生产默认 `current_timestamp`。

### 4.4 写入 helper

新增：

```python
def write_gold_wealth_market_turnover_partition(
    *,
    connection,
    input_paths: Sequence[WealthMarketTurnoverInputPath],
    partition_key: str,
    target_path: Path,
) -> WealthMarketTurnoverWriteAudit:
    ...
```

流程：

1. 生成 select SQL。
2. 写到 `target_path.with_name("part-000.parquet.tmp")`。
3. 对 tmp 文件运行 `audit_gold_wealth_market_turnover_file(...)`。
4. 对 tmp 文件运行 `audit_gold_wealth_market_turnover_recomputed_from_silver(...)`。
5. 两阶段 audit 全部通过后 `os.replace(tmp_path, target_path)`。
6. 替换后读取正式文件 columns、row count、summary metadata。
7. 返回 `WealthMarketTurnoverWriteAudit`。

失败处理：

1. tmp 写入失败，删除 tmp。
2. audit 失败，删除 tmp，保留正式文件。
3. 不写部分频度结果。

### 4.5 Materialization metadata

`MaterializeResult` metadata：

```python
build_materialization_metadata(
    uri=target_path,
    row_count=5,
    observed_columns=observed_columns,
    extra_metadata={
        "partition_key": partition_key,
        "input_file_paths": [str(path.path) for path in input_paths],
        "freqs": [1, 5, 15, 30, 60],
        "build_version": "v1",
        "source_row_count": audit.source_row_count,
        "total_amount": str(audit.total_amount),
        "total_vol": audit.total_vol,
        "security_count_by_freq": audit.security_count_by_freq,
        "latest_trade_time_by_freq": audit.latest_trade_time_by_freq,
    },
)
```

禁止：

1. metadata 里写完整 `points_json`。
2. metadata 里写全量失败行。
3. metadata 使用未命名空间裸 key，除非已有 helper 会统一加 `goldenshare/` 前缀。

## 5. Check 低层设计

### 5.1 公共 audit dataclass

文件：`defs/checks/wealth_market_turnover_checks.py`

新增：

```python
@dataclass(frozen=True, slots=True)
class WealthMarketTurnoverIntegrityAudit:
    passed: bool
    failure_stage: str | None
    reason_code: str | None
    checked_row_count: int
    failed_row_count: int
    missing_file_paths: tuple[str, ...]
    sample_rows: tuple[dict[str, object], ...]
    metadata: dict[str, object]
```

`failure_stage` 只允许：

1. `file_contract`
2. `recomputed_from_silver`
3. `None`

### 5.2 文件契约阶段

函数：

```python
def audit_gold_wealth_market_turnover_file_contract(
    *,
    connection,
    target_path: Path,
    partition_key: str,
) -> WealthMarketTurnoverIntegrityAudit:
    ...
```

检查项：

1. 文件存在。
2. `DESCRIBE` schema 等于 `GOLD_WEALTH_MARKET_TURNOVER_SCHEMA`。
3. 行数恰好 5。
4. `(type, market, trade_date, freq)` 唯一。
5. `type='stock'`。
6. `market='CN_A'`。
7. `trade_date=partition_key`。
8. `freq` 集合恰好 `{1,5,15,30,60}`。
9. `build_status='READY'`。
10. 非空字段不为空。
11. `points_json` 类型为 `JSON`，能解析为数组。
12. 每个 `points_json` 数组非空。
13. `points_json` 内 `tradeTimeTs` 按升序排列。

失败时 metadata：

```python
{
    "failure_stage": "file_contract",
    "reason_code": "...",
    "file_path": str(target_path),
    "partition_key": partition_key,
    "failed_row_count": ...,
    "sample_rows": [...],
}
```

### 5.3 Silver 重算阶段

函数：

```python
def audit_gold_wealth_market_turnover_recomputed_from_silver(
    *,
    connection,
    target_path: Path,
    input_paths: Sequence[WealthMarketTurnoverInputPath],
    partition_key: str,
) -> WealthMarketTurnoverIntegrityAudit:
    ...
```

重算 SQL：

1. 使用同一份 `wealth_market_turnover_select_sql(...)`，但 `built_at` 和 `build_note` 不参与比较。
2. summary 比较字段：
   - `type`
   - `market`
   - `trade_date`
   - `freq`
   - `build_status`
   - `latest_trade_time`
   - `total_amount`
   - `total_vol`
   - `security_count`
   - `source_row_count`
   - `build_version`
3. `points_json` 比较字段：
   - 数组长度。
   - 每个 point 的 `tradeTime`。
   - 每个 point 的 `tradeTimeTs`。
   - 每个 point 的 `amount`。
   - 每个 point 的 `vol`。
   - 每个 point 的 `securityCount`。

失败时 metadata：

```python
{
    "failure_stage": "recomputed_from_silver",
    "reason_code": "...",
    "gold_file_path": str(target_path),
    "input_file_paths": [...],
    "partition_key": partition_key,
    "mismatch_count": ...,
    "sample_rows": [...],
}
```

### 5.4 暴露一个 asset check

```python
@dg.asset_check(
    asset=gold_wealth_market_turnover,
    blocking=True,
)
def gold_wealth_market_turnover_integrity_check(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
) -> dg.AssetCheckResult:
    ...
```

执行顺序：

1. 构造 target path 和五个 silver input paths。
2. 文件契约阶段失败则直接返回 failed。
3. 文件契约阶段通过后执行 silver 重算阶段。
4. 两阶段都通过才返回 passed。

`AssetCheckResult.metadata` 使用 `build_check_metadata(...)`，并通过 `extra_metadata` 附加 `failure_stage`、`reason_code`、样本和统计。

## 6. Readiness 低层设计

文件：`defs/asset_guards/wealth_market_turnover_lake_readiness.py`

### 6.1 数据结构

```python
@dataclass(frozen=True)
class WealthMarketTurnoverDateReadiness:
    trade_date: str
    ready: bool
    materialized: bool
    checks_passed: bool
    reason: str
    failed_check_names: tuple[str, ...]
    missing_file_paths: tuple[str, ...]
    checked_row_count: int = 0
    failed_row_count: int = 0
    sample_rows: tuple[dict[str, object], ...] = ()

    def to_cursor_details(self) -> dict[str, object]:
        ...
```

```python
@dataclass(frozen=True)
class WealthMarketTurnoverBatchReadiness:
    dataset: str
    expected_start_date: str | None
    expected_end_date: str | None
    expected_count: int
    elapsed_ms: float
    statuses_by_trade_date: Mapping[str, WealthMarketTurnoverDateReadiness]

    def status_for_trade_date(self, trade_date: str) -> WealthMarketTurnoverDateReadiness:
        ...
```

### 6.2 Batch helper

```python
def batch_gold_wealth_market_turnover_lake_readiness(
    *,
    connection,
    lake_root: Path,
    expected_trade_dates: Sequence[str],
) -> WealthMarketTurnoverBatchReadiness:
    ...
```

读取模型：

1. 输入最多 `STK_MINS_CONTINUITY_WINDOW_LIMIT` 个 expected dates，由 sensor 限制。
2. 一次性规划目标 gold paths 和五频度 silver paths。
3. 对存在的 gold path 先做 schema/row/key/date/freq 粗筛。
4. 对通过粗筛的 gold path 执行完整 integrity 语义：`file_contract` + `recomputed_from_silver`。
5. 不读 Dagster instance。
6. 不允许逐日期、逐频度重复执行重 SQL；必须把窗口内 gold/silver paths 聚合规划后批量执行。

说明：

1. 日常 sensor 的上游正确性来自 `batch_silver_stk_mins_lake_readiness(... full_semantics=True)`。
2. gold readiness 必须复刻 `gold_wealth_market_turnover_integrity_check` 的完整语义，不能只看文件存在、row count 或 file contract。
3. helper 不读 Dagster event history；`checks_passed` 表示 lake 文件事实按正式 check 语义重新计算后通过。
4. 性能测试必须证明 10 日窗口读取模型可接受；如果 10 日窗口完整重算超预算，停止重新设计，不能降级 ready 语义。

## 7. Job 低层设计

文件：`defs/jobs/gold_wealth_market_turnover_update.py`

WMT-1 到 WMT-5 当前 selection：

```python
gold_wealth_market_turnover_update_job = dg.define_asset_job(
    name="gold_wealth_market_turnover_update_job",
    selection=(
        dg.AssetSelection.assets(gold_wealth_market_turnover)
        | dg.AssetSelection.checks_for_assets(gold_wealth_market_turnover)
    ),
    executor_def=dg.in_process_executor,
    description="按单日分区生成财富市场成交额 gold 快照。",
)
```

WMT-6 后 selection：

```python
gold_wealth_market_turnover_update_job = dg.define_asset_job(
    name="gold_wealth_market_turnover_update_job",
    selection=(
        dg.AssetSelection.assets(
            gold_wealth_market_turnover,
            prod_core_wealth_market_turnover,
        )
        | dg.AssetSelection.checks_for_assets(gold_wealth_market_turnover)
    ),
    executor_def=dg.in_process_executor,
    description="按单日分区生成财富市场成交额 gold 快照，并同步 prod core serving。",
)
```

禁止：

1. job 文件里写 SQL。
2. job 文件里写路径拼接。
3. job selection 纳入 silver 上游。
4. job selection 纳入 bootstrap/runless 工具。
5. 为 WMT-6 新增单独 prod sync job。

## 8. Sensor 低层设计

文件：`defs/sensors/gold_wealth_market_turnover_sensor.py`

### 8.1 常量

```python
GOLD_WEALTH_MARKET_TURNOVER_SENSOR_JOB_NAME = "gold_wealth_market_turnover_update_job"
GOLD_WEALTH_MARKET_TURNOVER_RUN_START = time(19, 30)
```

该窗口独立从北京时间 `19:30` 开始。

<a id="turnover-window-1930"></a>

#### 2026-11-29 将检查提前至 19:30

本步只调整 `gold_wealth_market_turnover_sensor.py` 的窗口常量和展示文本，保留同一 Job、同一运行键和实际依赖检查。11 月 24 日真实五频 Silver 在 19:27:19 成功，当日已有 19:38:49 的 sensor tick。提前窗口可利用该类评估时点，减少接近 20:00 才提交的情况。

19:29:59 轻量跳过，19:30:00 进入原有路径。五频 Silver 或选中日期的股票日线 Silver 未就绪时仍跳过，已有任务和失败状态按当前条件处理。继续最多检查最近 10 个交易日，600 秒最短评估间隔，每 tick 最多提交一个原 Job。`[19:30, 19:50)` 新增窗口 20 分钟，每个交易日此区间最多增加两次评估。每次复用原批量检查与缓存，窗口调整不产生 Tushare 请求。重启或重试按原分区、运行状态、运行键和发布凭证处理。

隔离回归检查 19:29:59 不读日期或就绪状态、19:30 已就绪只提交一笔且缺五频仍跳过，另核对选中日的股票日线与发布失败行为。正式验证读取已加载的 sensor 描述和一场开市日自然运行，核对实际提交、Gold 检查、Prod 发布和 20:00 截止状态。正式代码位置加载作为单独操作。

### 8.2 Sensor definition

```python
@dg.sensor(
    job_name=GOLD_WEALTH_MARKET_TURNOVER_SENSOR_JOB_NAME,
    default_status=dg.DefaultSensorStatus.STOPPED,
    minimum_interval_seconds=600,
    required_resource_keys={"lake_root", "duckdb"},
    tags=build_sensor_tags(
        sensor_domain=SensorDomain.DERIVED_METRIC,
        target_layer=SensorTargetLayer.GOLD,
        role=SensorRole.ASSET_UPDATE,
    ),
    description=(
        f"上海时间 {GOLD_WEALTH_MARKET_TURNOVER_RUN_START:%H:%M} 起检查，"
        "股票分钟线五频 Silver 就绪后触发财富市场成交额 Gold 快照。"
    ),
)
def gold_wealth_market_turnover_update_job_sensor(
    context: dg.SensorEvaluationContext,
) -> dg.SensorResult:
    ...
```

### 8.3 执行顺序

1. `evaluated_at = datetime.now(CN_A_SENSOR_TIMEZONE)`。
2. 判断 `evaluated_at.time() >= GOLD_WEALTH_MARKET_TURNOVER_RUN_START`。
3. 窗口未到，轻量 skip，不执行 DuckDB readiness。
4. 窗口已到，读取 expected trade date window。
5. expected window 最多 `STK_MINS_CONTINUITY_WINDOW_LIMIT` 个交易日。
6. 读取 `cn_a_stock_mins_silver_trade_days` dynamic partitions。
7. 若 expected window 与 registered partitions 有缺口，skip。
8. 调用 `batch_silver_stk_mins_lake_readiness(..., freqs=STK_MINS_FREQS, full_semantics=True)`。
9. 若目标日任一 silver freq 未 ready，skip，且不继续扫描 gold readiness。
10. 调用 `batch_gold_wealth_market_turnover_lake_readiness(...)`。
11. 选择最早一个 gold not ready 且 silver ready 的 trade date。
12. 若目标 gold 有 failed check 或状态不一致，skip，等待人工处理。
13. 生成一个 RunRequest。

### 8.4 RunRequest

```python
run_request = build_run_request(
    run_key=build_asset_update_run_key(
        subject="gold_wealth_market_turnover",
        unit_id=selected_trade_date,
    ),
    partition_key=selected_trade_date,
)
```

禁止：

1. 手写 `run_key=f"..."`。
2. 解析 run key 生成参数。
3. 每 tick 多个 `RunRequest`。
4. cursor 中存全窗口文件路径或全量状态。

### 8.5 Cursor

cursor 通过 `build_sensor_cursor(...)`：

```python
build_sensor_cursor(
    evaluated_at=evaluated_at,
    decision=SensorCursorDecision.REQUEST_RUNS or SensorCursorDecision.SKIP,
    target_date=target_trade_date,
    selected_count=1 if selected_trade_date else 0,
    blocked_count=...,
    sample_keys=[selected_trade_date] if selected_trade_date else [],
    details={
        "partition_set": cn_a_stock_mins_silver_trade_days.name,
        "run_window_started": run_window_started,
        "selected_trade_date": selected_trade_date,
        "reason_code": reason_code,
        "silver_status": silver_status.to_cursor_details(),
        "gold_status": gold_status.to_cursor_details(),
    },
)
```

`reason_code` 必须是 ASCII。

### 8.6 WMT-6 Sensor 决策增量

新增 prod sync readiness 状态：

```python
@dataclass(frozen=True)
class WealthMarketTurnoverProdCoreReadiness:
    trade_date: str
    ready: bool
    materialized: bool
    reason_code: str
    failed_component: str | None
```

第一版只读取 Dagster asset materialization/check 状态和必要的本地 gold 文件事实，不在 sensor hot path 连接 prod DB。

决策顺序：

1. 窗口未到时仍轻量 skip。
2. silver 五频度未 ready 时 skip，且不读取 gold/prod sync。
3. gold 文件未 ready 时提交现有 job。
4. gold ready 且 prod sync 未 materialized 时提交现有 job。
5. gold 已 materialized 但 integrity check failed 时 skip，`blocked_component="gold_wealth_market_turnover"`。
6. prod sync 已 materialized 时认为 prod 链路 ready；如果后续新增 prod sync check，则必须同时判断该 check 通过。
7. prod sync 曾经失败但没有 materialization 时，不靠 sensor 无限重发；cursor 写 `reason_code="prod_sync_failed_requires_manual_retry"`，等待人工按 partition 重跑或后续单独设计 repair 入口。

cursor 增量：

```python
details={
    ...,
    "prod_core_status": {
        "ready": prod_status.ready,
        "materialized": prod_status.materialized,
        "reason_code": prod_status.reason_code,
    },
    "blocked_component": "prod_core_db" | "gold_wealth_market_turnover" | "silver_stk_mins" | "none",
}
```

禁止在 cursor 中写入：

1. prod row 明细。
2. `points_json`。
3. prod 连接串或 env 名值。
4. 全窗口 prod readiness samples。

## 8.7 WMT-6 Prod Core Sync Asset 低层设计

文件：`defs/assets/wealth_market_turnover_prod_core.py`

asset：

```python
@dg.asset(
    name="prod_core_wealth_market_turnover",
    deps=[gold_wealth_market_turnover],
    partitions_def=cn_a_stock_mins_silver_trade_days,
    group_name="wealth",
    tags=build_asset_tags(
        layer=AssetLayer.SERVING,
        data_domain=DataDomain.DERIVED_METRIC,
    ),
    metadata=build_asset_definition_metadata(
        dataset_id="wealth_market_turnover",
        source_system=SourceSystem.DERIVED,
        data_contract="core_serving.wealth_market_turnover_snapshot",
        column_schema=GOLD_WEALTH_MARKET_TURNOVER_SCHEMA,
        extra_metadata={
            "target_system": "prod_postgres",
            "target_table": "core_serving.wealth_market_turnover_snapshot",
            "source_asset": "gold_wealth_market_turnover",
        },
    ),
)
def prod_core_wealth_market_turnover(
    context: dg.AssetExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
    prod_postgres_write: ProdPostgresWriteResource,
) -> dg.MaterializeResult:
    ...
```

资源：

1. `LakeRootResource`
2. `DuckDBResource`
3. `ProdPostgresWriteResource`

`ProdPostgresWriteResource` 要点：

1. 不继承并修改当前 `ProdPostgresResource` 的只读行为。
2. 默认不开 autocommit。
3. connect 后显式设置 read-write transaction。
4. 连接配置必须完成配置审计；resource key 固定为 `prod_postgres_write`。
5. 数据库账号权限只允许目标表 DML，不允许 DDL，不允许写其它表。

写入 helper 文件：`defs/prod_db/wealth_market_turnover.py`

核心函数：

```python
def replace_prod_core_wealth_market_turnover_partition(
    *,
    connection,
    rows: Sequence[Mapping[str, object]],
    partition_key: str,
) -> ProdCoreWealthMarketTurnoverSyncAudit:
    ...
```

流程：

1. asset 使用 DuckDB 读取 `gold_wealth_market_turnover_path(lake_root.root(), partition_key)`。
2. 复用 `audit_gold_wealth_market_turnover_file_contract(...)` 校验 gold 文件契约。
3. 将五行 gold 结果转换为 prod row；`points_json` 使用 JSON adapter 写入，禁止转成字符串后丢类型。
4. 开启 prod PostgreSQL 单事务。
5. delete exact partition。
6. insert 五行，字段必须显式列出，禁止 `select *`。
7. 同事务 read back 五行。
8. 比较 row count、主键集合、summary 字段、`points_json` canonical hash。
9. 通过则 commit；失败则 rollback 并抛异常。

Materialization metadata：

```python
build_materialization_metadata(
    uri="postgresql://prod/core_serving.wealth_market_turnover_snapshot?trade_date=...",
    row_count=5,
    observed_columns=GOLD_WEALTH_MARKET_TURNOVER_COLUMNS,
    extra_metadata={
        "partition_key": partition_key,
        "source_asset": "gold_wealth_market_turnover",
        "source_gold_path": str(source_path),
        "prod_table": "core_serving.wealth_market_turnover_snapshot",
        "replace_mode": "transactional_delete_then_insert",
        "points_json_hash": audit.points_json_hash,
    },
)
```

失败语义：

1. gold 文件不通过契约：不连接 prod。
2. prod 连接失败：asset 失败，gold 文件保留。
3. insert 或 read-back audit 失败：rollback，asset 失败。
4. commit 成功但 materialization event 写入失败：允许幂等重跑修复 Dagster 状态。
5. prod sync 失败不删除或回滚 gold lake 文件。

第一版不新增 prod sync check；完整校验在 asset 内部完成。若后续治理另行要求 serving sync asset 必须带 check，只允许新增一个 blocking check：`prod_core_wealth_market_turnover_integrity_check`。

## 9. Catalog 低层设计

### 9.1 Partition model

新增 enum：

```python
TRADE_DATE_PARTITION_GOLD_WEALTH_MARKET_TURNOVER = (
    "trade_date_partition_gold_wealth_market_turnover"
)
```

新增 model：

```python
_model(
    PartitionModel.TRADE_DATE_PARTITION_GOLD_WEALTH_MARKET_TURNOVER,
    PartitionModelFamily.TRADE_DATE_PARTITION,
    AssetLayer.GOLD,
    "wealth_market_turnover",
    "trade_date",
    PartitionPhysicalLayout.PARTITION_FILE,
)
```

### 9.2 Check tuple

```python
GOLD_WEALTH_MARKET_TURNOVER_CHECKS = (
    "gold_wealth_market_turnover_integrity_check",
)
```

### 9.3 Catalog entry

```python
_entry(
    asset_key="gold_wealth_market_turnover",
    dataset_id="wealth_market_turnover",
    layer=AssetLayer.GOLD,
    data_domain=DataDomain.DERIVED_METRIC,
    group_name="wealth",
    source_system=SourceSystem.DERIVED,
    data_contract="wealth_market_turnover_snapshot",
    data_contract_source=DataContractSource.DERIVED_CONTRACT,
    column_schema=GOLD_WEALTH_MARKET_TURNOVER_SCHEMA,
    path_template=lake_path_template(
        gold_wealth_market_turnover_path(
            PATH_TEMPLATE_LAKE_ROOT,
            PATH_TEMPLATE_PARTITION_KEY,
        )
    ),
    partition_model=PartitionModel.TRADE_DATE_PARTITION_GOLD_WEALTH_MARKET_TURNOVER,
    source_api=None,
    source_doc="wealth/docs/pages/market-overview/turnover-minute-snapshot-plan-v1.html",
    ingestion_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
    default_daily_ingestion_source=IngestionSource.DERIVED_FROM_ASSETS,
    bootstrap_sources=(),
    blocking_check_names=GOLD_WEALTH_MARKET_TURNOVER_CHECKS,
    write_policy=WritePolicy.PARTITION_FILE_ATOMIC_REPLACE,
    event_policy=EventPolicy.DAGSTER_RUN_ONLY,
    performance_contract=_perf(
        batch_grain="one trade_date partition, five stk_mins frequencies",
        compute_engine=ComputeEngine.DUCKDB_SQL,
        source_request_policy="read local silver stk_mins parquet files only",
    ),
)
```

### 9.4 WMT-6 Prod Sync Catalog

WMT-6 新增下游 prod sync asset 后，catalog 必须表达两个事实：

1. `gold_wealth_market_turnover` 仍是 lake gold 事实资产，`source_system=SourceSystem.DERIVED`。
2. `prod_core_wealth_market_turnover` 是 prod serving 同步资产，目标系统是 prod PostgreSQL `core_serving.wealth_market_turnover_snapshot`。

建议 entry：

```python
_entry(
    asset_key="prod_core_wealth_market_turnover",
    dataset_id="wealth_market_turnover",
    layer=AssetLayer.SERVING,
    data_domain=DataDomain.DERIVED_METRIC,
    group_name="wealth",
    source_system=SourceSystem.DERIVED,
    data_contract="core_serving.wealth_market_turnover_snapshot",
    data_contract_source=DataContractSource.DERIVED_CONTRACT,
    column_schema=GOLD_WEALTH_MARKET_TURNOVER_SCHEMA,
    path_template="postgresql://prod/core_serving.wealth_market_turnover_snapshot?trade_date=<partition_key>",
    partition_model=PartitionModel.TRADE_DATE_PARTITION_GOLD_WEALTH_MARKET_TURNOVER,
    source_api=None,
    source_doc="wealth/docs/pages/market-overview/turnover-minute-snapshot-plan-v1.html",
    ingestion_sources=(IngestionSource.DERIVED_FROM_ASSETS,),
    default_daily_ingestion_source=IngestionSource.DERIVED_FROM_ASSETS,
    bootstrap_sources=(),
    blocking_check_names=(),
    write_policy=WritePolicy.PARTITION_REPLACE,
    event_policy=EventPolicy.DAGSTER_RUN_ONLY,
    performance_contract=_perf(
        batch_grain="one trade_date partition, five serving rows",
        compute_engine=ComputeEngine.POSTGRES_SQL,
        source_request_policy="read one local gold parquet file; write one prod core_serving partition",
    ),
)
```

如果现有 enum 没有 `WritePolicy.PARTITION_REPLACE` 或 `ComputeEngine.POSTGRES_SQL`，实现前必须先审计 catalog 枚举，不得随手复用 `PARTITION_FILE_ATOMIC_REPLACE` 表达 prod DB replace。

## 10. 历史 Direct Lake Bootstrap LLD

### 10.1 文件生成 CLI

文件：`defs/bootstrap/wealth_market_turnover_history_cli.py`

命令阶段：

1. `profile-history`
2. `write-sample`
3. `audit-sample`
4. `write-full`
5. `audit-full`

默认只读；写 lake 必须显式 `--apply`。

输出报告路径：

```text
/private/tmp/wealth_market_turnover_history_<stage>_<timestamp>.json
```

### 10.2 Source selection

历史范围：

1. 起点：`STK_MINS_SILVER_HISTORY_START_DATE`，当前 `2014-01-01`。
2. 终点：执行时 `silver_stk_mins` 五频度均存在且通过输入契约的最新交易日。
3. 候选日期来自 `cn_a_stock_mins_silver_trade_days` 和 silver 文件事实交集。

缺任一频度的交易日：

1. 不写 gold。
2. 报告中记录 `missing_freqs` 和 path。
3. 不报绿色 runless event。

### 10.3 批量写入模型

推荐批次：

1. 按年批处理。
2. 年内按交易日输出 `trade_date=<YYYY-MM-DD>/part-000.parquet`。
3. Python 只负责发现路径、分批、调用 SQL、汇总报告。
4. 每个交易日仍使用正式 `write_gold_wealth_market_turnover_partition(...)` 或等价 set-based batch SQL。

性能预算：

| 项 | 上限/口径 |
| --- | --- |
| 输入文件 | 每个交易日 5 个 silver parquet |
| 输出文件 | 每个成功交易日 1 个 gold parquet |
| 输出行数 | 每个成功交易日 5 行 |
| Python 行循环 | 禁止处理分钟线行；允许循环日期/批次 |
| 写入粒度 | 分区文件原子替换 |
| 失败策略 | 任一分区失败，记录并按阶段策略停止或跳过；不得写部分频度 |

### 10.4 Full audit

最终报告必须包含：

1. selected_trade_date_count
2. written_partition_count
3. skipped_partition_count
4. skipped reason counts
5. target_file_count
6. target_row_count
7. target_date_min/max
8. duplicate key count
9. null key count
10. schema mismatch count
11. integrity check failure count
12. sample rows

`audit-full` 不读 Dagster DB，只审计 lake 文件事实。

## 11. 最近 20 日 Runless Event LLD

### 11.1 CLI 阶段

文件：`defs/bootstrap/wealth_market_turnover_runless_events_cli.py`

阶段：

1. `plan-events`
2. `report-sample-events`
3. `audit-sample-events`
4. `report-recent-window-events`
5. `audit-recent-window-events`

默认 dry-run；正式写入必须显式 `--apply`。

### 11.2 窗口

1. 从已通过 full audit 的 gold 文件集合中取最新 20 个交易日。
2. 不使用 sensor 10 日窗口。
3. 少于 20 个成功分区时停止，等待人工确认。
4. 若窗口内任一文件未通过 `gold_wealth_market_turnover_integrity_check` 内部两阶段校验，不写事件。

### 11.3 写入事件

每个分区最多 2 条 event：

1. `AssetMaterialization(asset_key="gold_wealth_market_turnover", partition=trade_date)`
2. `AssetCheckEvaluation(check_name="gold_wealth_market_turnover_integrity_check", passed=True, partition=trade_date)`

materialization 后必须读取最新 materialization storage id，并用 `AssetCheckEvaluationTargetMaterializationData` 绑定 check event。

20 个交易日上限：

```text
20 materialization + 20 check = 40 events
```

metadata：

```python
{
    "source_method": "wealth_market_turnover_history_bootstrap",
    "bootstrap_event_backfill": True,
    "event_backfill_scope": "recent_20_trade_days",
    "history_audit_report_path": "...",
    "partition_key": trade_date,
    "freqs": [1, 5, 15, 30, 60],
}
```

禁止：

1. 为全历史补 event。
2. 报告 failed check 作为绿色状态。
3. 写旧 serving、旧 raw 或其它 asset。
4. 直接 SQL 改 Dagster DB。

### 11.4 性能预算和拒绝策略

| 入口 | 读取模型 | 写入模型 | 必须测量 | 拒绝策略 |
| --- | --- | --- | --- | --- |
| 日常 asset | 1 个交易日 × 5 个 silver parquet；显式投影 `ts_code/freq/trade_date/trade_time/vol/amount` | 1 个 gold parquet，5 行 | 输入总行数、输出行数、DuckDB 耗时、tmp 文件大小 | 任一频度缺失、为空、key/date/freq 错、JSON 不稳定、写后 audit 失败则不替换正式文件 |
| 日常 check | 1 个 gold parquet + 5 个 silver parquet；两阶段完整 integrity | 0 | check 耗时、mismatch_count、failure_stage | 任一阶段失败即 failed check |
| 日常 sensor | 最近 10 个 expected dates；最多 10 个 gold + 50 个 silver 文件事实；不读 Dagster event history | 0 或 1 个 RunRequest | tick 耗时、文件数、SQL 次数、cursor 大小 | 超预算、窗口未到、silver 未全 ready、gold failed 时 skip |
| WMT-6 prod sync asset | 1 个 gold parquet，5 行 | prod PostgreSQL 1 个交易日分区 5 行 | prod 连接耗时、delete/insert/read-back 耗时、row hash | gold 契约失败不连接 prod；prod 写后读回不一致则 rollback |
| 历史 bootstrap dry-run | `2014-01-01` 起，注册分区与五频度 silver 文件事实交集 | 0 | 候选日期数、缺频度日期数、预估输出文件数、预估行数、目标冲突、磁盘空间 | 候选集合不清、目标冲突不可解释、缺频度比例异常、磁盘不足则停止 |
| 历史 bootstrap full | 按年或更小批次读 silver；每个成功交易日 5 个输入文件 | 每个成功交易日 1 个 gold parquet | 每批输入文件数、输出文件数、总行数、失败原因样本、耗时 | 任一批次 audit 不通过时停止，不进入 runless event |
| 最近 20 日 runless | 只读最近 20 个已通过 full audit 的 gold 文件和必要 Dagster materialization/check 事实 | 最多 40 条 event | 计划分区数、已有 ready 数、待写 event 数、sample audit | 窗口不是 20 个交易日、任一文件未通过 integrity、event 数超过 40 则停止 |

性能门槛：

1. 日常 sensor hot path 目标 p95 小于 10 秒；若完整 integrity readiness 超过预算，必须优化 batch SQL，不得降级 ready 语义。
2. 历史 bootstrap 必须先 dry-run，再 sample，再 full/batched，再 final audit。
3. 历史 runless event 必须先 dry-run，再 sample apply，再 recent-window apply。
4. 任何 full 阶段前都必须输出 `/private/tmp/wealth_market_turnover_*` 报告。
5. WMT-6 prod sync 每个日常 run 只写 5 行 prod serving，不允许把历史 prod 回灌混入日常 asset。
6. WMT-6 sensor 不在 hot path 连接 prod DB；prod DB 事实由 prod sync asset 自己在 run 内校验。

## 12. 测试和静态门禁

### 12.1 单元测试命令

建议：

```bash
cd /Users/congming/github/goldenshare/lake_console/orchestrator
uv run python -m unittest \
  tests.test_gold_wealth_market_turnover_asset \
  tests.test_gold_wealth_market_turnover_checks \
  tests.test_gold_wealth_market_turnover_lake_readiness \
  tests.test_gold_wealth_market_turnover_sensor \
  tests.test_gold_wealth_market_turnover_job \
  tests.test_wealth_market_turnover_history_bootstrap \
  tests.test_wealth_market_turnover_runless_events \
  tests.test_gold_wealth_market_turnover_prod_core_sync \
  tests.test_asset_governance_contracts \
  tests.test_run_contract_static_gates \
  tests.test_batch_readiness_hotpath_performance
git diff --check
```

`dg check defs` 只在单独审批后运行。

### 12.2 静态门禁

`test_run_contract_static_gates.py` 新增：

1. `gold_wealth_market_turnover` 生产代码不得 import `src.biz`。
2. 生产代码不得 import `WealthMarketTurnoverSnapshot` 或 SQLAlchemy model。
3. 生产代码不得 import Tushare resource、prod DB resource、raw stk mins path。
4. check 名称只能有 `gold_wealth_market_turnover_integrity_check` 一个。
5. `points_json` schema 必须是 `JSON`。
6. sensor 必须默认 `STOPPED`。
7. sensor run key 必须使用 `build_asset_update_run_key(...)`。
8. sensor cursor 必须使用 `build_sensor_cursor(...)`。
9. job selection 不得包含 silver 上游。
10. 历史 bootstrap 代码不得调用 Dagster backfill。
11. runless event 只允许最近 20 个交易日。
12. bootstrap/runless CLI 默认 dry-run，apply 必须显式参数。

WMT-6 增量：

1. `gold_wealth_market_turnover` asset 文件不得 import prod write resource / prod DB helper。
2. 现有 `ProdPostgresResource.connect()` 必须继续设置 `readonly=True`。
3. 不得新增 `prod_core_wealth_market_turnover_*_job` 或类似独立 job。
4. prod sync SQL 必须显式字段列表，不含 `select *`。
5. prod sync 不得写 `source/created_at/updated_at`。
6. delete+insert+read-back 必须在一个事务里完成，失败 rollback。

### 12.3 性能测试

`test_batch_readiness_hotpath_performance.py` 新增：

1. 10 日窗口内 `batch_gold_wealth_market_turnover_lake_readiness(...)` 不访问 Dagster instance。
2. helper 不对每日期重复扫描 silver 五频度文件，必须使用窗口级路径规划和批量 SQL。
3. helper 文件读取上限为窗口目标 gold 文件数 + 窗口日期数 × 5 个 silver 文件，不读全历史。
4. cursor sample keys 不超过 `MAX_CURSOR_SAMPLE_KEYS`。

## 13. 开发分片

当前代码事实：`tests/test_asset_governance_contracts.py` 要求 active catalog、active asset definition、blocking check specs 三者同步对账。如果只落 WMT-1 catalog entry 而不落 active asset/check，治理测试会必然失败。因此实际执行时将 WMT-1/WMT-2/WMT-3 合并为第一个可验证闭环；这不是扩大需求，而是为了遵守 registry-first 治理门禁。

### WMT-1 Contract / Path / Catalog

状态：已完成。

改动：

1. `asset_column_schemas.py`
2. `paths.py`
3. `name_mapping.py`
4. `lake_assets.py`
5. governance tests

验收：

1. catalog entry 存在。
2. path template 与 path helper 一致。
3. schema 列名/类型/描述完整。
4. active catalog 数量 +1。

### WMT-2 Asset / SQL / Writer

状态：已完成。

改动：

1. `assets/wealth_market_turnover.py`
2. `wealth_market_turnover_contract.py`
3. asset tests

验收：

1. 正常样本输出 5 行。
2. `amount / 1000` 正确。
3. `points_json` 是 JSON，完整、升序。
4. 缺频度、空文件、重复 key、日期/freq 不匹配失败。
5. 失败不污染正式文件。

### WMT-3 Check / Readiness

状态：已完成。

改动：

1. `checks/wealth_market_turnover_checks.py`
2. `asset_guards/wealth_market_turnover_lake_readiness.py`
3. check/readiness tests

验收：

1. 只暴露一个 blocking check。
2. `failure_stage` 正确。
3. 文件契约和 silver 重算对账均覆盖。
4. readiness helper 保持 hot path 有界。

### WMT-4 Job / Sensor

状态：已完成。

改动：

1. `jobs/gold_wealth_market_turnover_update.py`
2. `sensors/gold_wealth_market_turnover_sensor.py`
3. job/sensor tests

验收：

1. job selection 正确。
2. sensor 默认 STOPPED。
3. 19:50 前轻量 skip。
4. silver 五频度未全 ready 时 skip，且不扫描 gold readiness。
5. 每 tick 最多一个 run。

### WMT-5 History Bootstrap / Runless Events

状态：工具已完成；正式 lake 写入和最近 20 日 Dagster runless event apply 已执行并通过。

改动：

1. `bootstrap/wealth_market_turnover_history.py`
2. `bootstrap/wealth_market_turnover_history_cli.py`
3. `bootstrap/wealth_market_turnover_runless_events.py`
4. `bootstrap/wealth_market_turnover_runless_events_cli.py`
5. bootstrap/runless tests

验收：

1. 历史文件生成 dry-run/sample/full/audit 分阶段。
2. 不通过 Dagster backfill 创建全历史 runs。
3. runless event 只补最近 20 个交易日。
4. 最大事件数 40。
5. check event 绑定对应 materialization。
6. CLI 默认 dry-run，只有显式 `--apply` 才写 lake 或 Dagster event。

只读 profile 已执行并通过：

1. 报告：`/private/tmp/wealth_market_turnover_history_profile-history_20260624_200131.json`。
2. `selected_partition_count=3030`，范围为 `2014-01-02` 到 `2026-06-23`。
3. 五个 silver 频度各有 `3030` 个分区，完整五频度分区数为 `3030`。
4. 当前目标 gold 文件数为 `0`，计划写入 `3030` 个分区。
5. 缺失输入数为 `0`。
6. `planned_event_count=40`，符合最近 20 个交易日 runless event 上限。
7. sample 分区为 `2014-01-02`、`2020-03-23`、`2026-06-23`。

sample 写入已执行并通过：

1. 写入报告：`/private/tmp/wealth_market_turnover_history_write-sample_20260624_200432.json`。
2. 审计报告：`/private/tmp/wealth_market_turnover_history_audit-sample_20260624_200439.json`。
3. 写入分区为 `2014-01-02`、`2020-03-23`、`2026-06-23`，未跳过已有文件。
4. 目标文件数为 `3`，目标总行数为 `15`，每个分区各 `5` 行。
5. `failed_partition_count=0`，文件契约和从 silver 重算一致性均通过。
6. 本阶段未写 Dagster DB，未补 runless event，未启用 sensor。

full 写入已执行并通过：

1. 写入报告：`/private/tmp/wealth_market_turnover_history_write-full_20260624_204837.json`。
2. 审计报告：`/private/tmp/wealth_market_turnover_history_audit-full_20260624_205241.json`。
3. full 阶段跳过已存在的 `257` 个分区，新增写入 `2773` 个分区，最终覆盖 `3030` 个交易日。
4. 最终范围为 `2014-01-02` 到 `2026-06-23`。
5. 目标文件数为 `3030`，目标总行数为 `15150`。
6. `failed_partition_count=0`，全量文件契约和从 silver 重算一致性均通过。
7. 本阶段未写 Dagster DB，未补 runless event，未启用 sensor。

实现中已固化的确定性口径：

1. `amount` 从 silver 读取后先转为 `DECIMAL(38,4)` 再聚合，避免 DOUBLE 并行求和导致同日重算出现 `0.01` 漂移。
2. writer 的写入、审计、摘要使用独立 DuckDB connection，并在写入/审计 connection 中关闭 `enable_external_file_cache`，避免同进程刚写再读的 parquet 缓存误判。
3. writer 临时文件后缀保留 `.parquet`，并兼容清理旧 `part-000.parquet.tmp` 临时文件。

最近 20 日 runless event 已补录并通过：

1. plan 报告：`/private/tmp/wealth_market_turnover_runless_events_plan-events_20260624_205404.json`。
2. sample apply 报告：`/private/tmp/wealth_market_turnover_runless_events_report-sample-events_20260624_205450.json`。
3. recent-window apply 报告：`/private/tmp/wealth_market_turnover_runless_events_report-recent-window-events_20260624_205548.json`。
4. final audit 报告：`/private/tmp/wealth_market_turnover_runless_events_audit-recent-window-events_20260624_205600.json`。
5. runless 窗口为 `2026-05-26` 到 `2026-06-23` 的最近 `20` 个交易日。
6. sample 阶段写入 `2026-05-26`、`2026-06-09`、`2026-06-23` 三个分区，共 `6` 条 event。
7. recent-window 阶段跳过 sample 三个分区，补录剩余 `17` 个分区，共 `34` 条 event。
8. final audit 显示 `existing_materialized_count=20`、`failed_partition_count=0`。
9. 本机 Dagster PostgreSQL 只读核验显示最近 20 个分区的 `gold_wealth_market_turnover_integrity_check` 为 `20` 条，全部 `SUCCEEDED`，全部绑定 materialization。
10. 本阶段未运行 job/sensor/backfill，未写 lake 文件，未写 prod DB。

最终 definitions 门禁已执行并通过：`DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home uv run dg check defs`，结果为 `All component YAML validated successfully.` 和 `All definitions loaded successfully.`。

### WMT-6 Prod Core Serving Sync

状态：prod write 基础、prod schema 只读复核、active prod sync asset、job selection、sensor readiness、catalog/governance、正式 definitions 校验、prod 写库角色创建、prod rollback dry-run 和 `2026-06-24` 正式 apply 已完成；sensor 已停为 `STOPPED`，未启用日常自动触发。

改动：

已完成：

1. `resources.py`：新增 `ProdPostgresWriteResource` / `prod_postgres_write`，使用独立 `PROD_POSTGRES_WRITE_*` env，连接后 `readonly=False, autocommit=False`，context 成功 commit、异常 rollback；现有 `ProdPostgresResource` / `prod_postgres` 仍保持 `readonly=True, autocommit=True`。
2. `prod_db/wealth_market_turnover.py`：新增 `replace_prod_core_wealth_market_turnover_partition(...)`，只接受五行 gold 结果，校验 `type='stock'`、`market='CN_A'`、partition 日期、`freq={1,5,15,30,60}`、`build_status='READY'`、`points_json` 非空 JSON；执行 exact partition delete、显式字段 insert、同事务 read-back audit，并记录 `points_json_hash`。
3. `tests/test_gold_wealth_market_turnover_prod_core_sync.py`：覆盖 write resource commit/rollback、成功 replace、坏输入不写、insert 失败 rollback、read-back mismatch rollback、JSON adapter 和 SQL contract。
4. `tests/test_run_contract_static_gates.py`：新增静态门禁，保护只读 resource 语义、禁止 gold asset 直接 import prod write helper/resource、禁止新增独立 prod sync job。
5. prod 只读 schema/profile 审计：输出 `/private/tmp/wealth_market_turnover_prod_schema_audit.csv`，确认字段集合、主键、索引、最新分区行数、freq 集合和重复 key 统计。
6. `assets/wealth_market_turnover_prod_core.py`：新增 active `prod_core_wealth_market_turnover` asset，依赖同分区 `gold_wealth_market_turnover`，读取并校验 gold parquet 后写 prod PostgreSQL serving 表。
7. `jobs/gold_wealth_market_turnover_update.py`：扩展现有 job selection，同一 job 包含 gold asset、gold check 和 prod sync asset；未新增独立 prod sync job。
8. `catalog/lake_assets.py`：新增 `prod_core_wealth_market_turnover` catalog entry，新增 `WritePolicy.POSTGRES_TABLE_SYNC`、`ComputeEngine.POSTGRES_SQL` 和 `PartitionPhysicalLayout.POSTGRES_TABLE`，明确 Postgres serving sync 不是 ClickHouse sync。
9. `tests/test_asset_governance_contracts.py` / `tests/test_gold_wealth_market_turnover_job.py`：active asset/catalog/job 对账已更新。

10. `sensors/gold_wealth_market_turnover_sensor.py`：链路 ready 语义扩展为 gold ready + `prod_core_wealth_market_turnover` materialized；gold ready 但 prod sync missing 时继续提交同一个 job；prod sync 已有失败 run 且无成功 materialization 时 skip，等待人工按分区重跑或后续 repair 方案。
11. `tests/test_gold_wealth_market_turnover_sensor.py`：覆盖 gold ready/prod missing 提交同一 job、prod failed 不自动重发、gold+prod 均 ready 才 skip。
12. 已单独审批执行 `DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home uv run dg check defs`，结果为 `All component YAML validated successfully.` 和 `All definitions loaded successfully.`。
13. 已在远程 prod PostgreSQL `goldenshare` 数据库创建 `lake_raw_writer`，并完成权限审计：可登录、密码已设置、不是 `SUPERUSER` / `CREATEDB` / `CREATEROLE` / `REPLICATION` / `BYPASSRLS`；可连接 `goldenshare`，可 `USAGE` `core_serving`，不可 `CREATE` `core_serving`；对 `core_serving.wealth_market_turnover_snapshot` 仅有 `SELECT, INSERT, UPDATE, DELETE`；目标表外没有显式表权限。
14. 已单独审批执行 prod write rollback dry-run，报告为 `/private/tmp/wealth_market_turnover_prod_sync_rollback_dry_run_20260625_014345.json`：分区 `2026-06-24`，gold 输入 5 行，事务内写入 5 行，freq 集合 `1,5,15,30,60`，正式 `points_json` hash 为 `b278082d23e1c4e6697779511999b75c`，写后读回审计通过，`prod_transaction_committed=false`，回滚前后 prod 目标分区均为 0 行，`rollback_preserved_state=true`。
15. 已单独审批执行 `gold_wealth_market_turnover_update_job[2026-06-24]` 正式 apply，run id 为 `c43644d0-84eb-4733-a648-ba5fb2f67cbf`，状态 `SUCCESS`。post-audit 报告为 `/private/tmp/wealth_market_turnover_prod_apply_audit_20260625_015723.json`：prod 表目标分区 5 行，freq 集合 `1,5,15,30,60`，正式 `points_json` hash 为 `b278082d23e1c4e6697779511999b75c`，`gold_wealth_market_turnover[2026-06-24]` 与 `prod_core_wealth_market_turnover[2026-06-24]` 均 ready。
16. 已按审批将正式 Dagster instance 中 `gold_wealth_market_turnover_update_job_sensor` 从 `RUNNING` 停为 `STOPPED`；本轮不启用 sensor。

待完成：

1. 若后续启用日常自动触发，需单独确认 Dagster daemon 启动环境可继承 `PROD_POSTGRES_WRITE_*` env。
2. sensor 启用审批。

prod 只读复核结果：

1. 字段集合覆盖 WMT schema；表物理列顺序不同于 gold schema，因此实现必须继续显式列投影，不得依赖物理顺序。
2. `points_json` 为 `jsonb`，满足 `points_json` 用 JSON 写入的拍板口径。
3. 主键为 `PRIMARY KEY (type, market, trade_date, freq)`。
4. 最近 `stock/CN_A` 分区为 `2026-06-04`，行数 `5`，freq 集合 `1,5,15,30,60`，状态全为 `READY`。
5. 最近分区重复业务 key 数为 `0`。

验收：

1. 不新增独立 job。
2. 同一 job selection 包含 `gold_wealth_market_turnover` 和 `prod_core_wealth_market_turnover`。
3. prod sync asset 依赖 gold asset，不依赖 silver。
4. prod sync 只写 `core_serving.wealth_market_turnover_snapshot`。
5. 单分区写入固定 5 行，主键集合为 `(stock, CN_A, trade_date, 1/5/15/30/60)`。
6. prod 行与 gold parquet 业务字段一致，`points_json` hash 一致。
7. prod write resource 与只读 `prod_postgres` resource 分离。
8. 失败 rollback，不污染 prod 分区；gold lake 文件保留。
9. sensor 链路 ready 同时覆盖 gold 和 prod sync。

## 14. 停止条件

WMT-1 到 WMT-5 开发中遇到以下情况必须停止，不继续编码：

1. DuckDB/Parquet 无法稳定写出或校验 `points_json JSON`。
2. `silver_stk_mins` 五频度历史范围不一致，无法定义 backfill 终点。
3. 正式 asset/check helper 无法同时被 daily path 和 bootstrap path 复用。
4. 需要新增配置项、resource、数据库表、summary asset 或 status manifest。
5. 需要修改 Wealth API 或 `core_serving.wealth_market_turnover_snapshot`。
6. 需要读取 prod DB、Tushare 或 raw DB 才能完成 gold 计算。
7. sensor hot path 需要深扫 Dagster event history 或全历史 lake 文件。
8. 历史 runless event 计划超过最近 20 个交易日或 40 条 event。

WMT-6 实现中遇到以下情况必须停止：

1. 只能通过修改现有只读 `ProdPostgresResource` 才能写 prod。
2. 需要新增独立 prod sync job 才能满足日常同步。
3. 无法为 prod 写入提供单事务 rollback 和写后读回审计。
4. prod sync 需要读取 silver、raw、Tushare 或旧 `src.biz` 服务才能生成行。
5. 必须把历史 3030 分区同步 prod 才能启用日常链路；WMT-6 本轮不做历史 prod 回灌。
6. 配置项审计无法明确 prod write env、权限、消费者和生效方式。

## 15. 完成定义

WMT-1 到 WMT-5 代码完成后，必须满足：

1. `gold_wealth_market_turnover` active definition 可加载。
2. `gold_wealth_market_turnover_update_job` 和 `gold_wealth_market_turnover_update_job_sensor` 可加载，sensor 默认停止。
3. asset、catalog、schema、path、metadata、check 名称一致。
4. 单分区样本 materialize 输出 5 行 JSON parquet。
5. 一个 blocking check 全绿。
6. 历史 direct lake bootstrap dry-run 和 sample audit 可执行。
7. 最近 20 日 runless event dry-run 可输出 40 条以内计划。
8. 单元测试和静态门禁通过。
9. `dg check defs` 已经单独审批执行并通过；除此之外未运行 job、sensor、materialize、backfill 或正式写入动作。

WMT-6 完成后，必须新增满足：

1. `prod_core_wealth_market_turnover` active definition 可加载。
2. 现有 `gold_wealth_market_turnover_update_job` 可加载且 selection 包含 gold + prod sync。
3. 现有 sensor 不新增 job target，且能识别 gold ready / prod sync missing。
4. prod write resource 与只读 prod resource 分离。
5. prod sync 单元测试覆盖成功、gold 契约失败、prod insert 失败、read-back mismatch、rollback。
6. 静态门禁覆盖不新增独立 job、不改只读 resource、不把 prod 写入塞进 gold asset。
7. `dg check defs` 已经单独审批执行并通过，证明新增 asset/job/sensor/resource/catalog 可被正式 Definitions 加载。
8. prod write dry-run / transaction rollback 验证和正式 apply 已单独审批执行并通过。
9. `gold_wealth_market_turnover_update_job_sensor` 已停为 `STOPPED`；启用必须另行审批。

## 16. WMT-7 北交所收盘集合竞价校准 LLD

### 16.1 编码目标和禁止项

本节是 WMT-7 的唯一编码依据。目标是让 `gold_wealth_market_turnover` 使用同日 `silver_stock_daily` 校准北交所五频分钟源缺失的 closing-auction 成交量和成交额，然后由现有 Prod sync 原样发布。

必须保持：

1. asset key、check name、job name、sensor name、Prod asset name和 run key 不变。
2. Gold/Prod schema、五行频率集合、`points_json` 结构不变。
3. 现有单一 blocking check 不拆分。
4. job 仍只执行 Gold、Gold check 和 Prod sync，不物化任何上游。
5. 日常 sensor 每 tick 最多一个 RunRequest。

禁止：

1. 修改 Raw/Silver minute 或 stock daily 文件。
2. 从 Prod daily、Tushare、Raw DB 或 Wealth API 反向补数。
3. 用 daily `close` 修正分钟 OHLC。
4. 只修 `1min` 或把 `1min` residual 复制给其它频率。
5. 新增逐频/逐股票 check、repair asset、repair sensor、manifest asset 或状态表。
6. 在正式 Lake 根目录创建 candidate、`.tmp` 或 checkpoint。
7. 为历史恢复创建任何 Dagster run、Gold/Prod materialization event 或 check event。

### 16.2 当前代码调用链和影响面

CodeGraph 与源码审计确认的调用链：

```text
gold_wealth_market_turnover_update_job_sensor
  -> gold_wealth_market_turnover_update_job
  -> gold_wealth_market_turnover asset
  -> write_gold_wealth_market_turnover_partition
  -> gold_wealth_market_turnover_integrity_check
  -> prod_core_wealth_market_turnover
  -> replace_prod_core_wealth_market_turnover_partition
  -> prod core_serving.wealth_market_turnover_snapshot
  -> Wealth turnover / turnover-insight queries
```

需要修改的生产文件：

| 文件 | WMT-7 修改 |
| --- | --- |
| `defs/wealth_market_turnover_contract.py` | 新 source bundle、daily source contract、五频 residual SQL、`v2` writer、source recompute audit、低基数 correction metadata。 |
| `defs/paths.py` | 增加 WMT-7 run-scoped staging path helper；复用已有 `silver_stock_daily_path` 和正式 Gold path。 |
| `defs/assets/wealth_market_turnover.py` | 增加 `silver_stock_daily` identity dependency，传入六个源路径和显式 staging path，更新 metadata。 |
| `defs/checks/wealth_market_turnover_checks.py` | 继续一个 check，第二阶段改为 `recomputed_from_sources`。 |
| `defs/asset_guards/wealth_market_turnover_lake_readiness.py` | Gold readiness 使用五频 minute + daily 的同口径重算。 |
| `defs/sensors/readiness.py` | 抽出稳定的 `SILVER_STOCK_DAILY_READINESS_SPEC` 和单资产单分区 helper。 |
| `defs/sensors/gold_wealth_market_turnover_sensor.py` | 增加 stock daily partition registration 和 selected-date readiness gate，cursor 增加紧凑摘要。 |
| `defs/bootstrap/wealth_market_turnover_history.py` | 现有 history planner/writer/audit 升级为 WMT-7 source plan、staging candidate 和 bounded promote。 |
| `defs/bootstrap/wealth_market_turnover_history_cli.py` | 阶段化 `plan/build/audit/promote/formal-audit/prod-publish`；写操作继续要求显式确认。 |

明确不修改：

- `defs/jobs/gold_wealth_market_turnover_update.py` 的 selection；
- `defs/assets/wealth_market_turnover_prod_core.py`；
- `defs/prod_db/wealth_market_turnover.py`；
- `defs/bootstrap/wealth_market_turnover_runless_events.py` 及其 CLI；
- Gold/Prod schema 和 catalog check 集合；
- `src/biz` 的 turnover、turnover-insight query/schema/API；
- Wealth 前端。

`write_gold_wealth_market_turnover_partition(...)` 当前被正式 asset、history helper 和测试消费。修改其签名时必须一次性更新全部调用方，删除旧 minute-only source helper，不保留兼容 wrapper。

### 16.3 Source bundle 和常量

在 `wealth_market_turnover_contract.py` 中用一个不可变 source bundle 取代当前 `WealthMarketTurnoverInputPath` 裸序列：

```python
@dataclass(frozen=True, slots=True)
class WealthMarketTurnoverMinuteSourcePath:
    freq: int
    path: Path


@dataclass(frozen=True, slots=True)
class WealthMarketTurnoverSourcePaths:
    minute_paths: tuple[WealthMarketTurnoverMinuteSourcePath, ...]
    stock_daily_path: Path
```

新增唯一构造入口：

```python
def wealth_market_turnover_source_paths(
    lake_root: Path,
    partition_key: str,
) -> WealthMarketTurnoverSourcePaths:
    ...
```

构造规则：

1. `minute_paths` 严格按 `STK_MINS_FREQS=(1,5,15,30,60)` 排序。
2. minute 使用 `silver_stk_mins_path(...)`。
3. daily 使用 `silver_stock_daily_path(...)`。
4. 删除 `wealth_market_turnover_input_paths(...)` 和旧 `WealthMarketTurnoverInputPath`；所有消费者迁移后静态门禁禁止回流。

常量：

```python
WEALTH_MARKET_TURNOVER_BUILD_VERSION = "v2"
WEALTH_MARKET_TURNOVER_BUILD_NOTE = (
    "bse_close_auction_reconciled_from_silver_stock_daily"
)
WEALTH_MARKET_TURNOVER_BSE_SUFFIX = ".BJ"
WEALTH_MARKET_TURNOVER_CLOSE_TIME = "15:00:00"
```

扩展 `WealthMarketTurnoverWriteAudit`，只增加聚合字段：

```python
bse_security_count: int
bse_residual_vol_by_freq: dict[str, int]
bse_residual_amount_by_freq: dict[str, str]
bse_rounding_residual_code_count_by_freq: dict[str, int]
```

不得把逐代码 residual 放进 dataclass、materialization metadata 或 cursor。

### 16.4 源文件校验

将 `_validate_silver_input_files(...)` 改为 `_validate_source_files(...)`，在一个 DuckDB connection 内完成：

#### 五频 minute

沿用现有门禁：

- 五频齐全且顺序正确；
- 文件存在、非空；
- `trade_date` 等于 partition；
- `(ts_code, trade_time)` 唯一；
- 必要列存在；
- `vol/amount` 非空且非负。

新增北交所门禁：

- 每个频率每个 `.BJ` 代码恰好一个 `15:00` 行；
- 每个频率的 `.BJ` 代码集合与 daily `.BJ` 集合一致。
- Raw/Silver 可保留的 `15:01..15:30` 源站尾部只用于源事实审计；WMT
  canonical source projection 必须在共享 `_silver_stk_mins_source_select(...)`
  中统一过滤，不得进入 WMT writer、source recompute 或历史 candidate。

#### stock daily

只投影 `ts_code, trade_date, vol, amount`，检查：

- 文件存在、非空；
- schema 至少包含四个必要列；
- `trade_date` 唯一且等于 partition；
- `ts_code` 非空且唯一；
- `vol/amount` 非空且非负；
- 至少存在一个 `.BJ` 行时才启用 correction；无 `.BJ` 的历史日期允许 residual 为零并按 v2 正常输出。

错误 reason code 固定为 ASCII，例如：

```text
missing_stock_daily_source
stock_daily_schema_mismatch
stock_daily_partition_mismatch
stock_daily_duplicate_key
bse_code_set_mismatch
bse_close_point_missing
negative_bse_volume_residual
nonpositive_bse_amount_residual
bse_rounding_residual_exceeded
```

### 16.5 DuckDB SQL 结构

`wealth_market_turnover_select_sql(...)` 签名改为：

```python
def wealth_market_turnover_select_sql(
    *,
    source_paths: WealthMarketTurnoverSourcePaths,
    partition_key: str,
    built_at_sql: str = "current_timestamp",
) -> str:
    ...
```

SQL 必须使用以下 set-based CTE 分层，不在 Python 中逐代码计算：

```text
minute_source_rows
daily_bse_rows
minute_bse_totals_by_code_freq
bse_residuals_by_code_freq
bse_correction_by_freq
point_rows_base
point_rows_corrected
point_json
summary
```

`minute_source_rows` 的唯一正式投影固定增加：

```sql
WHERE CAST(trade_time AS TIME) <= TIME '15:00:00'
```

该过滤必须位于共享 source select，而不是只写进 R5 history helper，确保日常
asset、check/readiness、source recompute 和历史维护使用同一公式。过滤后
`source_row_count`、`latest_trade_time` 和 `points_json` 都只描述 WMT 规范时点。

关键 SQL 语义：

```sql
daily_bse_rows AS (
  SELECT
    ts_code,
    CAST(vol AS DECIMAL(38,4)) * 100 AS daily_vol_shares,
    CAST(amount AS DECIMAL(38,4)) * 1000 AS daily_amount_yuan
  FROM read_parquet(stock_daily_path)
  WHERE suffix(ts_code, 3) = '.BJ'
),
minute_bse_totals_by_code_freq AS (
  SELECT
    freq,
    ts_code,
    sum(CAST(vol AS DECIMAL(38,4))) AS minute_vol_shares,
    sum(CAST(amount AS DECIMAL(38,4))) AS minute_amount_yuan
  FROM minute_source_rows
  WHERE suffix(ts_code, 3) = '.BJ'
  GROUP BY freq, ts_code
),
bse_residuals_by_code_freq AS (
  SELECT
    freq,
    ts_code,
    daily_vol_shares - minute_vol_shares AS residual_vol,
    daily_amount_yuan - minute_amount_yuan AS residual_amount
  FROM ...
),
bse_correction_by_freq AS (
  SELECT freq, sum(residual_vol), sum(residual_amount)
  FROM bse_residuals_by_code_freq
  GROUP BY freq
)
```

`point_rows_corrected` 只在 `trade_time = TIME '15:00:00'` 时增加同频 correction。金额先在元口径完成校准，再统一转换为 `DECIMAL(20,2) thousand_yuan`。`point_json` 和 `summary` 都必须从 `point_rows_corrected` 派生。

`summary.source_row_count` 和 `security_count` 仍从 `minute_source_rows` 计算；daily source 不计入这两个字段。

SQL 拒绝门禁在写 candidate 前执行聚合查询确认：

1. 单代码 `rounding_volume_tolerance_shares` 固定为
   `max(2, ceil(daily_vol_shares * 0.000001))`；精度带内计入 rounding
   residual，低于负向动态下限返回 `negative_bse_volume_residual`。1 ppm 是
   大成交量股票的硬上限，不允许继续放宽。
2. `abs(residual_vol) <= rounding_volume_tolerance_shares` 时按有界成交量
   精度差处理，允许有符号金额
   residual；`residual_vol > rounding_volume_tolerance_shares` 时
   `residual_amount > 0`。
3. 上述动态成交量精度范围内，单代码单频率动态金额上限为
   `100 yuan + abs(residual_vol) * daily_average_price_yuan`，其中
   `daily_average_price_yuan = daily_amount_yuan / daily_vol_shares`；超限返回
   `bse_rounding_residual_exceeded`。固定 `100 yuan` 只描述独立金额舍入，
   不能单独否决价格超过 `100 yuan` 的真实一股差额。
4. aggregate residual amount 允许因有界 rounding residual 为负；必须原样作为
   signed correction 应用，不得截断为零。
5. 五频都能命中一个 `15:00` 聚合点。
6. 每个 `v2` 重建频率的 `latest_trade_time` 及 `points_json` 最后时间点都必须
   精确等于 `15:00`。

### 16.6 Writer、staging 和原子替换

当前 writer 在正式目标旁生成 `part-000.tmp.parquet`，与仓库当前 Lake staging 规则冲突。WMT-7 修改时一并收敛，不保留旧路径行为。

在 `paths.py` 新增：

```python
def gold_wealth_market_turnover_staging_path(
    staging_root: Path,
    *,
    operation_id: str,
    partition_key: str,
) -> Path:
    ...
```

正式 asset 使用 `DEFAULT_LAKE_STAGING_ROOT` 和 `context.run_id`；历史入口使用冻结的 `plan_hash`/batch id。候选路径必须位于：

```text
/Volumes/datasource/data_lake_staging/wealth_market_turnover/
  operation_id=<run_id-or-plan-hash>/trade_date=<date>/part-000.parquet
```

writer 新签名：

```python
def write_gold_wealth_market_turnover_partition(
    *,
    duckdb_resource: Any,
    source_paths: WealthMarketTurnoverSourcePaths,
    partition_key: str,
    staging_path: Path,
    target_path: Path,
    built_at_sql: str = "current_timestamp",
) -> WealthMarketTurnoverWriteAudit:
    ...
```

固定顺序：

```text
validate source files
  -> validate BSE code/15:00/residual gates
  -> COPY corrected SQL to staging
  -> staging file_contract
  -> staging recomputed_from_sources audit
  -> verify staging and target are on same filesystem
  -> os.replace(staging, target)
  -> formal summary read-back
```

任一失败删除本次 staging，正式目标字节不变。禁止在 writer 内删除或覆盖其它 operation 的 staging。

### 16.7 Asset 和 metadata

`assets/wealth_market_turnover.py` 的依赖改为：

```python
deps=[
    dg.AssetDep("silver_stk_mins_1m"),
    dg.AssetDep("silver_stk_mins_5m"),
    dg.AssetDep("silver_stk_mins_15m"),
    dg.AssetDep("silver_stk_mins_30m"),
    dg.AssetDep("silver_stk_mins_60m"),
    dg.AssetDep(
        "silver_stock_daily",
        partition_mapping=dg.IdentityPartitionMapping(),
    ),
]
```

definition metadata 的 calculation contract 改为 `five silver_stk_mins + same-date silver_stock_daily BSE reconciliation`。

materialization metadata 增加：

- `source_minute_file_count=5`；
- `source_stock_daily_path`；
- `correction_method=bse_close_auction_daily_residual`；
- `bse_security_count`；
- `bse_residual_vol_by_freq`；
- `bse_residual_amount_by_freq`；
- `build_version=v2`。

不记录完整代码列表、逐代码 residual 或 daily OHLC。

### 16.8 Check 和 Gold readiness

`checks/wealth_market_turnover_checks.py`：

1. 保持 `gold_wealth_market_turnover_integrity_check` 一个 definition。
2. 第一阶段继续调用 `audit_gold_wealth_market_turnover_file_contract(...)`。
3. 第二阶段改为 `audit_gold_wealth_market_turnover_recomputed_from_sources(...)`，传入 source bundle。
4. 删除旧 `audit_gold_wealth_market_turnover_recomputed_from_silver(...)`，避免 minute-only 公式继续被其它消费者调用。
5. `next_action` 同时说明 minute 和 stock daily source，不再只提示五频 minute。

`asset_guards/wealth_market_turnover_lake_readiness.py`：

1. batch 上限继续使用 `STK_MINS_CONTINUITY_WINDOW_LIMIT=10`。
2. 每日期使用同一个 source bundle完成 file contract + source recompute。
3. `materialized=False` 仅表示 Gold 文件缺失，可成为触发目标。
4. Gold 文件存在但 `v1`、source mismatch 或 correction mismatch 时，返回 `materialized=True, checks_passed=False`，日常 sensor 不自动覆盖。
5. readiness summary 只保留每日期 reason、文件数、residual 摘要和 elapsed，不返回逐代码数据。

### 16.9 Stock daily readiness 和 sensor

在 `sensors/readiness.py` 将当前匿名 Silver spec 提升为常量：

```python
SILVER_STOCK_DAILY_READINESS_SPEC = AssetReadinessSpec(
    SILVER_STOCK_DAILY_ASSET_KEY,
    SILVER_STOCK_DAILY_BLOCKING_CHECKS,
)
```

`STOCK_DAILY_READINESS_SPECS` 复用该常量，并新增：

```python
def silver_stock_daily_ready_for_trade_date(
    instance: dg.DagsterInstance,
    trade_date: str,
) -> AssetReadinessStatus:
    return asset_readiness_status(
        instance,
        SILVER_STOCK_DAILY_READINESS_SPEC,
        partition_key=trade_date,
    )
```

该 helper 只检查 Silver asset，不把 Raw daily 重新引入 Gold 门禁。

`gold_wealth_market_turnover_sensor.py` 的顺序固定为：

```text
19:30 time gate
  -> minute partition registration and five-freq batch readiness
  -> gold batch readiness and first-not-ready selection
  -> selected date exists in cn_a_stock_trade_days
  -> selected-date silver_stock_daily readiness once
  -> existing prod readiness/failed-run gate
  -> at most one RunRequest
```

新 blocked components/reason codes：

```text
cn_a_stock_trade_days / missing_stock_daily_registered_partition
silver_stock_daily / stock_daily_not_ready
```

cursor 只增加：

- `stock_daily_registered_trade_day_count`；
- selected-date stock daily readiness payload；
- `blocked_component`/`reason_code`。

禁止把 stock daily 最近 10 日完整 check history、逐文件或逐代码内容写入 cursor。

### 16.10 历史维护入口

`bootstrap/wealth_market_turnover_history.py` 不再允许 `overwrite=True` 直接逐日改正式 Lake。WMT-7 将其改为五阶段 plan：

```text
plan
  -> build-candidates
  -> audit-candidates
  -> promote
  -> formal-audit
```

plan 至少冻结：

- selected partition keys；
- 五频 minute 和 stock daily 文件 path/size/mtime；
- current Gold target path/size/hash；
- source plan fingerprint；
- batch size，固定不超过 20；
- build version/correction method；
- staging root 和 plan hash。

选区规则：

1. 起点不早于 `2021-11-15`。
2. 五频 minute 和 stock daily 文件都存在。
3. stock daily 当日存在 `.BJ` 代码。
4. 已有 Gold 是 `v1` 或按 v2 重算不一致的日期进入候选。

每个审计动作必须在 5 分钟内完成，采用批量聚合和有限样本；禁止全历史逐行 Python 审计。

Prod publish 新阶段复用现有：

```python
replace_prod_core_wealth_market_turnover_partition(...)
```

每个日期独立事务，读取已通过 formal audit 的 Gold。Prod 失败不回滚已成功的 Gold，也不继续后续日期。报告记录最后成功日期以支持幂等续跑。

WMT-7 不调用、扩展或复用现有 `wealth_market_turnover_runless_events` 工具。历史修复前后必须只读记录以下计数并确认没有增加：

- Dagster runs；
- `gold_wealth_market_turnover` materialization events；
- `gold_wealth_market_turnover_integrity_check` events；
- `prod_core_wealth_market_turnover` materialization events。

历史事件继续保留原 materialization 时间和 `v1` metadata，这是本专项明确接受的控制面取舍。数据正确性以 formal Gold audit 和 Prod read-back 为准。未来新交易日仍由正常 job 自然生成 `v2` Gold materialization、Gold check 和 Prod materialization，不影响自动触发。

### 16.11 测试矩阵

#### `test_gold_wealth_market_turnover_asset.py`

- BSE `1min` 的零值 `15:00` 被 daily residual 校准。
- BSE `5/15/30/60` 在已有 `15:00` 值上增加各自 residual。
- 五频 residual 独立计算；构造不同频率缺口，证明不能复用 `1min`。
- SH/SZ point rows 和总量在 v1/v2 计算间不变。
- corrected `points_json` 与 summary totals 来自同一 point rows。
- `source_row_count/security_count` 不包含 daily source。
- missing/empty/wrong-date/duplicate daily fail closed。
- BSE code set mismatch、缺 15:00、负 vol residual、正 vol 但非正 amount residual fail closed。
- writer 失败时正式目标 bytes 不变，candidate 只位于 staging root。

#### `test_gold_wealth_market_turnover_checks.py`

- 单一 check 数量和名称不变。
- `file_contract` 接受 v2，拒绝 v1。
- `recomputed_from_sources` 可发现 minute、daily 或 Gold 任一篡改。
- metadata 只有聚合 correction 统计和有限样本。

#### `test_gold_wealth_market_turnover_lake_readiness.py`

- 最近 10 日使用 minute+daily v2 公式。
- daily 缺失时 fail closed。
- v1 Gold 返回 materialized but checks failed。
- 一个 DuckDB connection，窗口不超过 10 日。

#### `test_gold_wealth_market_turnover_sensor.py`

- stock daily 分区未注册时 skip。
- selected-date Silver daily 未 ready 时 skip，且不检查 Prod readiness、不提交 run。
- minute、daily ready 且 Gold missing 时提交原 job/run key。
- Gold v1/mismatch 已 materialized 时不自动覆盖。
- 每 tick 最多一个 RunRequest；cursor 不含完整代码列表。

#### History/Prod/静态回归

- `test_wealth_market_turnover_history_bootstrap.py`：plan fingerprint、20 日 batch、candidate-only、并发目标变化、续跑和 5 分钟审计门禁。
- `test_gold_wealth_market_turnover_prod_core_sync.py`：Prod helper 无需改公式，继续验证 Gold 五行原样写入和 rollback。
- `test_wealth_market_turnover_runless_events.py`：原工具保持不变；WMT-7 history CLI 和 helper 不得 import 或调用它。
- `test_gold_wealth_market_turnover_job.py`：job 不选择六个上游 asset。
- `test_run_contract_static_gates.py`：禁止旧 minute-only helper、正式 Lake sibling tmp、新 check、API/Prod daily/Tushare import、手写 run key。
- `test_asset_check_incremental_governance.py`：check governance 集合不变。

### 16.12 开发与正式恢复顺序

#### WMT-7A 合同和 fixture

1. 新 source bundle、v2 常量和 BSE fixture。
2. 先写正反测试，固定单位、五频独立 residual、15:00 和 fail-closed 语义。

#### WMT-7B Writer/check/readiness

1. 实现 set-based SQL 和 source audit。
2. 收敛 run-scoped staging。
3. 修改现有 check 和 Gold readiness，不增加 definition。

#### WMT-7C Asset/sensor/history tool

1. 增加 identity dependency 和 selected-date stock daily gate。
2. 将历史工具改为 plan/candidate/audit/promote/formal-audit/prod-publish。
3. 更新静态门禁和现有测试。

#### WMT-7D 本地验证

运行目标测试、全套 wealth turnover 回归、静态门禁、`git diff --check`。`dg check defs` 需要单独审批；本阶段不写正式 Lake/Prod/event。

#### WMT-7E 正式 Gold 恢复

在 daemon/sensor/相关 run 停止后，单独批准执行 plan、20 日 candidate 批次、候选审计和 promote。每批审计动作不得超过 5 分钟。

#### WMT-7F Prod 和无事件收口

Gold formal audit 通过后，单独批准 Prod 分批 publish；最后核对 Wealth 两个展示口径，并只读证明 Dagster run/materialization/check event 数量没有因 WMT-7 历史修复增加。

### 16.13 停止条件和完成定义

出现以下任一情况必须停止：

1. 同日 BSE daily/minute 代码集合无法对齐且原因不能解释。
2. 任一频率出现负成交量 residual。
3. 修正需要读取 daily OHLC、Prod daily 或 Tushare。
4. 需要新增 check 或让 sensor 扫描历史才能判断 ready。
5. candidate 与正式 Lake 不在同一文件系统，无法安全原子 promote。
6. 单个审计动作超过 5 分钟且无法通过批次缩小解决。
7. 修正导致 SH/SZ 点数组变化、Gold/Prod schema 变化或 API contract 变化。

WMT-7 代码完成定义：

1. 五频独立 BSE closing-auction correction 全部有正反测试。
2. Gold v2 writer、单一 check、readiness、asset、sensor 和历史工具口径一致。
3. job/Prod/API/前端边界不变。
4. 所有 candidate 位于正式 staging root，正式 Lake 不再出现 sibling tmp。
5. 本地目标测试和静态门禁通过。
6. WMT-7 history 代码不存在 Dagster instance/event 写入路径，静态门禁禁止 import runless event 工具。
7. 文档状态更新为“代码完成，待正式恢复审批”；在实际写 Lake/Prod 前不得标记数据修复完成。

### 16.14 开发实施对账

截至 `2026-08-25`，WMT-7A 至 WMT-7D 已完成：

1. `wealth_market_turnover_contract.py` 已实现六文件 source bundle、五频独立 BSE residual、`v2` 输出、source recompute audit 和低基数 correction 统计。
2. 正常 asset 已增加同日 `silver_stock_daily` identity dependency，并使用 run-scoped staging；正式 Lake 目录不再承载 sibling `.tmp`。
3. 原单一 blocking check 已迁移到 `recomputed_from_sources`，check 名称和 governance 集合不变。
4. Gold lake readiness 与日常 sensor 已增加同口径 daily source 和 selected-date readiness 门禁；job、sensor、run key 和 Prod asset 名称不变。
5. 历史入口已拆分为 `plan -> build-candidates -> audit-candidates -> promote -> formal-audit -> prod-publish`，每批不超过 20 日，历史路径的 `planned_event_count=0`，且不 import/call runless event 工具。
6. `assets/wealth_market_turnover_prod_core.py` 与 `prod_db/wealth_market_turnover.py` 保持原实现，无 WMT-7 代码改动；历史 publish 继续复用既有 loader 和事务 replace helper。
7. 本地目标回归结果为 `169 passed`、`147 subtests passed`；语法/import 检查通过。未运行 `dg check defs`，因为本轮明确不执行 Dagster 运行时或部署验收。
8. 正式 Lake 路径覆盖虽完整，但行级审计确认部分旧日期 Raw/Silver 北交所代码集合为空或不完整；原计划的“文件存在即 source ready”前提无效。正式 plan 在首个 `bse_code_set_mismatch` 处停止，没有生成 candidate 或写正式目标。

WMT-7E/WMT-7F 尚未执行。正式 candidate/promote、Prod publish 和页面口径验收仍需单独批准；在此之前本专项状态固定为“代码完成，待正式恢复审批”。

## 17. WMT-7R 北交所历史分钟源恢复 LLD

### 17.1 开发目标和禁止项

WMT-7R 新增一个显式维护链，解决“历史 source 已回刷但本地 Raw/Silver 未恢复”和“原生粗频率仍为空但完整 1m 可聚合”两类问题。

开发目标：

1. 生成不可变 source gap/mode manifest。
2. 对 `SOURCE_RECOVERABLE` 从 Raw candidate 开始恢复。
3. 对 `SILVER_FALLBACK_RECOVERABLE` 只生成 Silver candidate。
4. 根据 actual changed Silver manifest 触发 bounded downstream rebuild。
5. 为 source-empty 旧频率保留原 WMT 行，其它可恢复频率继续处理。

禁止：

- 不改正常 Raw/Silver/QFQ/WMT asset、job、sensor、check 和 run key 语义。
- 不用日线合成 1m 或任意分钟 bar。
- 不把 current latest code 写进历史 Raw source file。
- 不在 source 只返回部分代码时做部分 promote。
- 不直接复用会原位修改正式 Raw 的 repair helper。
- 不新增自动 repair sensor、状态表、summary asset 或全历史 event backfill。
- 不访问 Kopia，不在正式 Lake 根生成 staging。

### 17.2 文件和模块落点

建议新增：

```text
orchestrator/defs/bootstrap/stk_mins_bse_history_recovery.py
orchestrator/defs/bootstrap/stk_mins_bse_history_recovery_cli.py
tests/test_stk_mins_bse_history_recovery.py
```

按现有事实扩展但不改变正常调用语义：

```text
orchestrator/defs/assets/stk_mins.py
orchestrator/defs/bootstrap/stk_mins_silver_history.py
orchestrator/defs/bootstrap/stk_mins_qfq_canonical_history.py
orchestrator/defs/bootstrap/stk_mins_qfq_macd_kdj_history.py
orchestrator/defs/bootstrap/qfq_nineturn_history.py
orchestrator/defs/bootstrap/wealth_market_turnover_history.py
```

实际符号若与上述路径不一致，编码前必须以当前 CodeGraph 和源码重新定位；禁止按文档文件名猜实现。

### 17.3 核心内存合同

新增枚举：

```python
class BseMinuteRecoveryMode(str, Enum):
    UNCLASSIFIED_CANDIDATE = "unclassified_candidate"
    SOURCE_RECOVERABLE = "source_recoverable"
    SILVER_FALLBACK_RECOVERABLE = "silver_fallback_recoverable"
    SOURCE_EMPTY_SKIP = "source_empty_skip"
    SOURCE_UNUSABLE_SKIP = "source_unusable_skip"
    PARTIAL_BLOCKED = "partial_blocked"
```

R0A 的 `scope.parquet` 每行固定包含：

```text
trade_date
freq
latest_ts_code
preferred_source_ts_code
alias_rule
existing_source_ts_code
existing_row_count
coverage_status
reason_code
```

R0A 的 `scope_summaries` 每个日期/频率至少包含：

```text
trade_date
freq
mode
expected_latest_code_count/hash
canonical_existing_latest_code_count
missing_latest_code_count/hash/samples
partial_existing_code_count/samples
identity_failure_count/samples
raw_target_fingerprint
daily_source_fingerprint
raw_1m_expected/complete/241_point/exact_time_set/invalid_code_count
fallback_eligibility_status
```

R0A plan 顶层包含：

```text
plan_hash
created_at
identity_map_fingerprint
selected_scopes
scope_summaries
logical_scope_hash
scope_manifest_path/sha256/row_count
source_request_budget
audit_timeout_seconds=300
lake_root
staging_root
planned_event_count
should_stop/stop_reason_codes
```

R0B source bundle 的 mode row 记录 expected/existing/missing/returned code 和 row count；每个 source window sidecar 记录 request contract、offset、page count、request/retry/elapsed、page row/key hash 与 Parquet sha256。bundle 顶层另记录 plan/scope hash、完成/未完成 window 数、blocked mode 和有限失败样本。

manifest JSON 不保存完整分钟行或无界代码列表。完整 expected/existing/missing/alias code rows 写入 staging 内的 `scope.parquet`，plan 只保存路径、sha256、count、hash 和有限样本；R0B 的完整源行写入 immutable source-page Parquet，R1 通过 source bundle manifest 引用，不重新请求源站。

### 17.4 Expected source code 解析

DuckDB set-based 解析固定为：

```text
silver_stock_daily latest_ts_code set for trade_date
  LEFT JOIN stock_identity_map
    ON latest_ts_code matches
   AND trade_date >= valid_from
   AND (valid_to IS NULL OR trade_date < valid_to)
  -> rank identity_source=bse_mapping
     before unique non-self namechange
     before self mapping
  -> preferred historical source_ts_code

existing Raw source_ts_code set
  JOIN stock_identity_map with the same half-open validity predicate
  -> canonicalized_existing_latest_code set

missing_latest_codes
  = expected_latest_codes - canonicalized_existing_latest_codes
```

门禁：

1. `valid_to` 是排除边界，禁止使用 `BETWEEN`。
2. 每个 latest code 允许同时存在 self row、`identity_source=bse_mapping` row 和 `identity_source=namechange` row；这本身不是歧义。优先级固定为唯一有效 `bse_mapping`、唯一有效非 self `namechange`、唯一 self row。
3. 同一优先层级存在多条有效映射、无有效映射或有效期重叠才为 `PARTIAL_BLOCKED`；禁止从多个有效 `namechange` alias 中猜测。
4. 已有 Raw 必须先映射为 latest code 再做覆盖差集，禁止比较物理 source code set。
5. Raw candidate 保存源站实际 source code；Silver writer负责规范化为 latest code。
6. `2025-09-03` 只请求缺失 latest code `920392.BJ` 的历史 source `872392.BJ`，不得重拉当日已覆盖代码。
7. Raw coverage 采用“规范交易时点必须完整 + 源站合法尾部行允许保留”合同。规范点由 `_expected_session_times(freq)` 生成；允许集合由 `_allowed_raw_source_times(freq)` 生成，即在规范点基础上允许 `15:00 + freq` 至 `15:30` 的同频时点。
8. 合法尾部行是 Raw 源事实，不得把 code-day 误判为 partial；缺任一规范时点、时间重复或出现允许集合外的时间仍必须 `PARTIAL_BLOCKED`。

### 17.5 Bounded source probe

抽取当前 Raw repair 中的纯 fetch 能力，但不调用其正式文件 merge/promote。参数类型必须显式为仓库运行时 `TushareResource`：

```python
stage_bse_stk_mins_source_pages(
    tushare: TushareResource,
    scope_plan: BseMinuteRecoveryScopePlan,
    request_policy: TushareRequestPolicy,
    staging_root: Path,
    reuse_plan_path: Path | None = None,
    reuse_source_bundle_path: Path | None = None,
) -> BseSourceBundle
```

要求：

1. `tushareMCP` 只用于开发期人工抽样，不得被 Python 模块 import、不得进入 CLI 参数、不得向 candidate 提供行数据。
2. R0A 只读正式 Lake/身份事实并仅向 staging 生成 `scope.parquet + scope-plan.json`；R0B 必须显式确认 source request，只使用项目 `TushareResource.call("stk_mins", ...)`，连续日期段按 code+freq 请求，显式 fields、limit、offset。
3. 复用共享 `TushareRequestPolicy`，固定默认门禁：`minimum_interval_seconds=0.13`、`max_retries=3`、`backoff=1/2/4s`、`max_requests=1_200`、`max_elapsed_seconds=300`；禁止在 WMT-7R 再实现一套重试器。
4. missing code 按小批次共享一个 `BoundedCodePageRequestSession`；每个 code/page 完成后立即写 source-page staging，不得调用会把全历史行积累到 Python list 的 `_fetch_raw_stk_mins_rows(...)`。
5. 每个 source-page sidecar 记录 plan hash、请求参数、offset、page row count、key hash、Parquet sha256、request/retry/elapsed；临时目录完成后原子替换为 immutable page 目录。
6. source staging 完成后用 DuckDB 比对 requested missing alias、returned source code/date 和现有 Raw 合并后的 canonical latest set。
7. 频率、日期、主键、列集合任一异常都不得标记 recoverable。交易时段按 Raw source-faithful 合同校验：规范交易时点必须全部唯一存在，`15:00` 后至 `15:30` 的同频尾部行允许保留，允许集合外的时间失败。
8. 请求的 missing alias 全部零行标记 `SOURCE_EMPTY_SKIP`。部分返回默认标记 `PARTIAL_BLOCKED`，但有两个经业务口径批准的精确例外：粗频率同日 1m fallback 完整时标记 `SILVER_FALLBACK_RECOVERABLE`；1m 规范 241 点及其字段全部有效、异常只位于 15:01-15:30 可选尾部时标记 `SOURCE_UNUSABLE_SKIP`。两类例外都必须由 DuckDB 事实判定，不得靠手工修改 bundle。
9. R0B 只写 staging source bundle，不写 Raw，不访问 Dagster instance。
10. `TushareResource` 请求参数、分页结果、请求数、重试数和耗时必须进入 source bundle report；MCP 抽样结果只进入事实备案，不进入 plan hash。
11. `reuse_plan_path` 和 `reuse_source_bundle_path` 必须同时提供或同时为空。复用入口只能接受完成全部 expected windows、无 failure sample、bundle hash 和 plan hash 可验证的旧 source bundle；旧 bundle 的 `should_stop=true` 仅在阻断来自最终模式对账、而不是请求不完整时允许作为 source-page 证据。
12. 每个复用 window 必须逐项验证旧 sidecar、request contract、page row/key hash、Parquet sha256，并要求新旧 `BseSourceWindow` 与请求字段/limit 完全一致。通过后把 immutable page 链接或复制到新 plan 根目录，重写 sidecar 的新 `plan_hash` 和 reuse provenance；旧 page 不修改。
13. 实际 source alias 变化的 window 不得复用，必须通过同一个 bounded request session 请求。最终 report 必须分别记录 preexisting/reused/requested window 数，并对新 plan 的全部 window 重新生成 bundle hash 和模式对账。

### 17.6 Raw candidate 和 promote

```python
build_bse_raw_recovery_candidates(plan, source_bundle, *, batch_id)
audit_bse_raw_recovery_candidates(plan, candidate_report)
promote_bse_raw_recovery_candidates(plan, audit_report, *, confirm)
```

实现：

1. 只处理 `SOURCE_RECOVERABLE` scope。
2. R1 只读取 R0B source bundle；源码和 CLI 静态门禁禁止 R1 调用 `TushareResource` 或 `stk_mins`。
3. `recovered_bse_rows` 必须只对应 scope manifest 中的 `missing_latest_codes`；已有 code-day、部分 bar code-day 或业务 key collision 立即失败。
4. `read_parquet(existing_raw) UNION ALL recovered_bse_rows` 后按业务 key 检测冲突；不得覆盖 SH/SZ。
5. candidate 路径位于 `/Volumes/datasource/data_lake_staging/stk_mins_bse_recovery/plan_hash=<hash>/raw/...`。
6. audit 比较非目标行 canonical hash、完整 candidate 规范化后的 latest set、schema、日期、频率和 row count。Raw 是源事实层，canonical BSE code set 使用三向合同：`expected - candidate = empty`；`candidate - expected = existing_raw - expected`；本次 source 不得引入新的 expected-set 外代码。正式 Raw 已有 extra code rows 必须保留，Silver 再按既有日线/生命周期/停牌合同收敛业务集合。candidate 和 audit 必须复用同一 helper。
7. promote 前重新核对 scope/source bundle hash 和正式 target fingerprint；变化即停止。
8. 每文件同文件系统 `os.replace()`，checkpoint 记录 promoted path/hash。

### 17.7 Silver candidate 和 actual changed manifest

在调用 Silver writer 前，新增纯 DuckDB 只读 eligibility helper：

```python
audit_bse_one_minute_fallback_eligibility(
    *,
    lake_root: Path,
    trade_date: str,
    expected_latest_codes: Sequence[str],
) -> BseOneMinuteFallbackEligibility
```

eligibility 必须读取同日 `silver_stock_suspend_daily`，按正式 Silver writer 的现有条件先排除 `suspend_type='S' AND suspend_timing IS NULL` 的整日停牌 Raw code-day。此类 Raw 零成交 bar 是合法源事实，但不会进入正式 Silver，也不属于 `silver_stock_daily` expected set；不得把它误报为额外代码。完成该过滤后，只有以下计数全部相等且 invalid count 为零时，才能把候选模式提升为 `SILVER_FALLBACK_RECOVERABLE`：

```text
expected_latest_code_count
= raw_1m_returned_latest_code_count
= raw_1m_required_241_point_code_count
= raw_1m_allowed_source_time_code_count
invalid_code_count == 0
```

时间集合由 DuckDB set-based 生成，不允许只检查总行数：必须验证 241 个规范 `trade_time` 全部唯一存在。Raw 可额外保留 `15:01..15:30` 的源站合法尾部行；fallback 仅投影 241 个规范点。缺少规范点、时间重复或出现允许集合外的时间都返回有限 code 样本并阻断。

目标粗频率还必须满足：scope manifest 中该 fallback key 的每个 `coverage_status='missing'` code-day 在同频 Raw 中完全没有行。门禁只检查这些目标 missing codes；其它正常北交所 code-day 可以且通常会存在。若任一目标 code-day 已有部分 bar，当前 missing-source fallback 的 code-day `NOT EXISTS` 语义不会补齐它，该 scope 必须标记 `PARTIAL_BLOCKED`，不能误报为 fallback 成功。

R2 只对 source bundle 中 `SOURCE_RECOVERABLE/SILVER_FALLBACK_RECOVERABLE` 的精确 `(trade_date, freq)` 调用现有 Silver writer，并传 `output_path_override`。不得扩大为“受影响日期 × 五频”；只有实际 fallback key 才执行 1m eligibility audit，同日 `SOURCE_EMPTY_SKIP/SOURCE_UNUSABLE_SKIP` 及无关频率必须保持正式文件不变：

```python
write_silver_stk_mins_partition(
    lake_root,
    trade_date,
    freq,
    output_path_override=candidate_path,
)
```

现有 writer 语义必须复用：

- 非 1m 同时读取同频 Raw 与 Raw1。
- 进入 fallback 聚合的 1m 规范投影必须恰有 241 个唯一时点；Raw 中合法的 15:01-15:30 尾部行不进入该投影。
- 同频 Raw 完整时保留原生粗频率。
- 同频 Raw 完全缺 code 时从 1m 聚合。
- identity map 把历史 source code 规范化为 latest code。

通用 writer 也会补齐同日 SH/SZ 的历史 missing-source code-day，不能把其完整输出直接作为 WMT-7R 正式候选。R2 必须在 staging 内执行一次只限制市场范围的 set-based 投影：

```sql
SELECT silver_columns
FROM formal_target
WHERE upper(trim(ts_code)) NOT LIKE '%.BJ'
UNION ALL
SELECT silver_columns
FROM full_writer_candidate
WHERE upper(trim(ts_code)) LIKE '%.BJ'
ORDER BY ts_code, trade_time
```

这一步不实现第二套行情公式，也不修改正常 Silver writer；它只保证本次北交所专项的非目标市场逐行沿用正式事实。投影必须发生在 staging，随后再执行现有 diagnostics、canonical hash 和 affected-code 对账。任何非 `.BJ` affected code 都阻断 promote。

当前事实备案中的 2025 日期在完成该 helper 审计前都只是 `FALLBACK_CANDIDATE`，不得提前写入 `mode=SILVER_FALLBACK_RECOVERABLE`。

每个 Silver candidate 与正式文件计算 canonical hash。只有 hash 变化的文件进入：

```text
changed_silver_rows[trade_date, freq, old_hash, new_hash, affected_latest_code_hash]
```

该 manifest 是所有下游恢复的唯一范围事实；不得使用 Raw plan 范围直接推导“全部下游都变化”。

### 17.8 QFQ 范围映射

严格复用 `CN_A_GOLD_MINUTE_SOURCE_FREQ_BY_TARGET`：

```text
Silver 1m  -> QFQ 1m, 5m
Silver 5m  -> QFQ 15m, 30m
Silver 30m -> QFQ 60m, 90m
Silver 60m -> QFQ 120m
Silver 15m -> no QFQ target
```

QFQ maintenance planner 只接收 changed Silver manifest，按 target freq/year/affected latest code 生成 candidate。adj factor 继续使用现有正式口径；不得调用 factor repair sensor/op 伪装成 adj-factor repair。

R3 的代码范围解析固定如下：

1. `actual-changed-silver-manifest.json` 是唯一权威范围输入，只有其中的 `trade_date + source freq + affected_latest_code_count/hash` 可以进入 QFQ plan。
2. R2 manifest 为控制体积没有保存完整代码列表。R3 只允许读取同一冻结 plan 下的 `scope.parquet` 作为 code-hash witness：枚举该日期已冻结 missing code set 的有限并集，只有数量和 SHA-256 同时与 R2 manifest 完全一致且唯一时才能还原代码列表。
3. `scope.parquet` 不得单独新增日期、频率或代码；无法唯一命中 manifest hash 时 fail closed。由此生成的 `r3-qfq-scope.parquet` 是后续 candidate/audit/promote 的不可变精确范围。
4. R3 显式拆为 `plan-qfq -> build-qfq-candidates -> audit-qfq-candidates -> promote-qfq`。candidate 镜像正式 stock-year 布局但只位于同 plan staging；promote 前正式 Gold 字节不变。
5. candidate 按 `target freq + year` 批量计算，逐 `ts_code + year` 合并精确 changed dates；逻辑等值的 code-date 记录为 no-op，不产生无意义正式重写。promote 后冻结 `actual-changed-qfq-manifest.json`，作为 R4 唯一输入。

候选验收：schema/key、canonical bars、source/output code-date coverage、非目标 code/date hash 和 staging 原子替换合同。每批审计最多 300 秒。

### 17.9 MACD/KDJ state 与分钟九转

MACD/KDJ 和 state 对同一 code/freq 具有递推依赖：

1. 对每个 changed QFQ `freq + affected code` 找最早变化 expected date。
2. 从该日期的 exact previous state 开始，重建至当前 registered frontier。
3. candidate 全部通过后按既有 history checkpoint promote。
4. 不允许只改缺口当日而保留后续旧 state。

分钟九转只覆盖 `30/60/90/120`：

1. 对 changed QFQ 中这些频率按 affected code 找最早变化日。
2. 当前分钟九转物理层没有独立递推 state；现有 scoped rebuild 的真实实现使用 `build_gold_stk_mins_qfq_nineturn_select_sql(...)` 对显式 affected code 做完整历史投影，再只截取 `code-specific start -> frontier` 的 replacement。R4 复用这一已验证公式，不从目标文件反推隐式 seed，也不修改算法。
3. 当前 `plan_qfq_nineturn_history(...)` 默认按选中 asset 的完整年份源文件规划，没有 affected code/date 参数；WMT-7R 必须先扩展 scoped planner，禁止直接运行当前全量入口。
4. scoped planner 只允许 changed manifest 中的分钟 asset/freq、affected latest code 和最早变化日进入 candidate；从最早变化日重建至 frontier。九转文件不保存价格，但计数序列仍依赖 QFQ close 顺序。

R4 编码入口固定为：

```text
stk_mins_bse_recursive_recovery.py
  plan_bse_recursive_recovery
  build_bse_recursive_recovery_candidates
  audit_bse_recursive_recovery_candidates
  promote_bse_recursive_recovery_candidates

stk_mins_bse_history_recovery_cli.py
  plan-recursive
  build-recursive-candidates
  audit-recursive-candidates
  promote-recursive
```

执行合同：

1. 唯一范围输入是 R3 `actual-changed-qfq-manifest.json`；planner 按每个 `freq + ts_code` 冻结最早变化日，并读取 `cn_a_stock_mins_silver_trade_days` 的 `2026-08-25` registered frontier。
2. MACD/KDJ 按 `freq + code-specific start + year` 分批。首批读取 exact formal previous state；跨年续批读取同一 plan 已生成的 candidate previous state，确保递推连续。
3. 正式目标候选全部镜像写入同 plan 下 `recursive-candidates/`。candidate 完成、schema/key/domain、非目标行 hash 和逻辑变化审计通过前，正式 Gold 不变。
4. 九转只处理 `30/60/90/120`，完整历史计算只覆盖 manifest 中的 affected code；对共享 trade-date 文件只替换 `start_date <= trade_date` 的 affected code，其余代码 hash 必须不变。
5. audit 将逻辑等值文件标记为 `no_op`；promote 只对真实变化文件执行同文件系统 `os.replace()`，不创建备份副本。中断只能凭同一 plan/checkpoint 续跑。
6. 每次 candidate/audit 调用均支持显式数量上限并受 `300s` 门禁约束；不访问 Tushare、Prod DB 或 Dagster event history，不写 event/run/dynamic partition。
7. promote 后冻结 `actual-changed-recursive-manifest.json`，其中单独记录最近 20 个 registered trade dates 的真实变化分区，供 R6 判断是否需要另批 event refresh；R4 本身 `planned_event_count=0`。

### 17.10 WMT mixed-mode history candidate

扩展 history planner，不修改 normal writer：

```text
freq action = REBUILD_V2 | PRESERVE_EXISTING | BLOCK
```

规则：

1. Silver code set 完整：`REBUILD_V2`，使用 WMT-7 daily residual 公式。
2. mode 为 `SOURCE_EMPTY_SKIP` 或 `SOURCE_UNUSABLE_SKIP`：`PRESERVE_EXISTING`，从当前 Gold 原行复制，不改变 totals/points/build metadata。
3. mode 为 `PARTIAL_BLOCKED`：整个 Gold partition `BLOCK`。
4. 五频全 preserve：不生成 candidate、不发布 Prod。
5. mixed candidate audit 必须逐频证明 rebuilt row 与 source 对账、preserved row canonical hash 不变。
6. normal Gold file contract/check/readiness 不接受历史 preserve 作为日常成功路径；该例外只存在于显式 history report。
7. `REBUILD_V2` 调用共享 canonical source projection，排除 `15:01..15:30`
   尾部；`PRESERVE_EXISTING` 频率不得因此发生任何内容或 build metadata 变化。

Prod publisher 只消费 formal-audit 通过且 Gold hash 发生变化的分区，继续使用现有单分区事务 replace/read-back。

### 17.11 Event 计划

默认 `planned_event_count=0`。仅当 MACD/KDJ state 或分钟九转 forward rebuild 实际改写最近 20 个交易日时，生成独立 event refresh plan：

1. 只覆盖 changed asset/freq 的最近 20 日。
2. 每个 materialization/check 绑定真实 partition。
3. 不补 Raw/Silver/QFQ/WMT 全历史事件。
4. 不删除旧事件，不改 dynamic partitions/runs/run_tags。
5. apply 必须单独审批；没有审批则物理修复可先完成，但不得宣称控制面已收口。

### 17.12 测试和静态门禁

新增测试至少覆盖：

- historical latest/source code 唯一映射和 `872392.BJ -> 920392.BJ` fixture。
- source zero、source full、partial source 四模式判定。
- `tushareMCP` 只作为文档抽样证据；正式模块必须使用 `TushareResource`，源码中禁止 MCP adapter/import。
- probe 只读、bounded pagination、超时和请求预算。
- Raw candidate 不改变 SH/SZ/非目标日期，promote 前正式目标不变。
- fallback 候选只有代码数量对齐但缺少任一规范 241 点时仍必须 block。
- Raw 含合法 `15:01-15:30` 尾部行时 coverage/source bundle 必须通过，且 candidate 原样保留这些源行。
- 合法尾部行不能掩盖规范点缺失；时间重复或含允许集合外时间时仍必须 block。
- 同频 Raw 只有部分粗频率 bar 时必须 block，不能套用 code-day missing fallback。
- 代码集合、241 点和精确时间集合全部通过后才可生成 coarse Silver。
- changed Silver manifest 只记录 hash 真正变化文件。
- QFQ 映射正向和 Silver15 无 consumer 反例。
- MACD/KDJ state 与九转从最早变化日向前递推，禁止单日补丁。
- WMT rebuilt/preserved mixed audit、partial blocked、全 preserve no-op。
- WMT `REBUILD_V2` 忽略源端 `15:01..15:30` 尾部并精确关闭于 `15:00`；
  固定 2 股、大成交量 1 ppm、固定金额舍入及高价股动态金额容差正例，
  以及低于负向动态成交量下限、
  超过动态金额上限反例。
- normal asset/check/sensor 不接受 source-empty 历史例外。
- 无 Dagster instance/event、无 Kopia、无正式 Lake staging、无 Tushare 调用出现在 sensor。

### 17.13 性能门禁

| 阶段 | 门禁 |
| --- | --- |
| source probe | 连续 date range + 单 code/freq bounded 请求；单批最长 300 秒 |
| Raw/Silver | 单日期/频率 candidate；DuckDB set-based；单审计最长 300 秒 |
| QFQ | 按 freq/year/code scope；不加载全市场全历史到 Python |
| MACD/KDJ/九转 | 按 freq/year 或既有 history batch checkpoint；峰值内存沿用现有维护工具门禁 |
| WMT | 每批最多 20 日期；逐频 action；单审计最长 300 秒 |
| Dagster history | 正常执行 0 次；可选最近 20 日事件另批审批 |

任一阶段超时，必须缩小批次并保留同一 plan hash；禁止提高为无界扫描。

### 17.14 开发和正式执行里程碑

1. **R0A**：实现只读 scope planner 和 1m fallback eligibility audit，生成 `scope.parquet + scope-plan.json`。
2. **R0B**：实现 `TushareResource` bounded source-page staging 和 source bundle audit；只写 staging，生成完整 mode manifest。
3. **R1**：实现只消费冻结 source bundle 的 Raw candidate/audit/promote 和测试；R1 不得发起 Tushare 请求。
4. **R2**：实现 Silver candidate、fallback 和 changed manifest。
5. **R3**：接入 bounded QFQ history scope。
6. **R4**：接入 MACD/KDJ state 与九转 forward rebuild。
7. **R5**：实现 WMT per-frequency action 和 Prod changed-only publish。
8. **R6**：统计/抽样验收；必要时另行审批最近 20 日 event refresh。

每个正式写入阶段都需要独立批准。R0A 是只读；R0B 只写 staging 但会消耗 Tushare 配额，执行时仍需显式确认。R0B source bundle 通过前不允许进入 R1；R2 actual changed manifest 通过前不允许启动任何下游重建。

### 17.15 完成定义

WMT-7R 完成必须同时满足：

1. 独立缺口备案中的所有 scope 都有最终 mode 和证据。
2. source-recoverable 项已从 Raw/Silver恢复，fallback 项只在 Silver 恢复，source-empty 项保持未伪造。
3. actual changed manifest 到 QFQ、指标/state、九转、WMT/Prod 完整对账。
4. 非目标市场、日期和代码 hash 不变。
5. WMT rebuilt rows 正确、preserved rows不变、partial rows未写。
6. 正常日常自动链路和性能门禁不回退。
7. 所有审计动作小于等于 5 分钟，没有全盘深审计。
8. 正式 Lake、Prod 和控制面执行报告均经单独审批；未执行阶段必须明确标为待办。

### 17.16 开发审计与 R0-R4 落地结论

本节记录 WMT-7R 从 R0A 到 R6 的实际编码和执行事实；中途失败状态继续保留为门禁证据，最终完成状态以本节末尾为准：

1. CodeGraph 索引为最新状态；已核对 Raw fetch/merge、Silver writer、QFQ canonical history、MACD/KDJ history、QFQ nineturn history 和 WMT history 的真实入口。
2. `TushareResource.call(...)` 强制显式 fields；共享 `TushareRequestPolicy` 已提供 `1,200` 请求/`300s`/重试退避门禁，可直接复用。
3. `stock_identity_map.valid_to` 已由 schema、Silver SQL 和单测共同证明为排除边界；反向 latest join 会同时得到 self、`bse_mapping` 和 `namechange`，不能用“多行即失败”。历史请求优先唯一有效 `bse_mapping`，其次唯一有效非 self `namechange`，最后才回退 self。
4. 当前 `_fetch_raw_stk_mins_rows(...)` 只支持单分区并把返回行保存在 Python list；WMT-7R 只能抽取其字段和行级校验语义，range probe 必须走共享 bounded runner，源页立即落 staging，不得直接扩大现有循环。
5. 当前 `merge_repair_raw_stk_mins_partition_from_tushare(...)` 会在正式目标旁生成 sibling temp 并立即 `os.replace()`；因此不能作为正式历史入口，只能复用 merge SQL 语义。
6. `write_silver_stk_mins_partition(..., output_path_override=...)` 已支持 candidate 输出，且现有 SQL 已具备完整 1m code-day 和 missing coarse code fallback；新增工作是 eligibility audit 和 history orchestration，不需要重写聚合公式。
7. QFQ canonical、MACD/KDJ history 和 WMT history 已有 planner/candidate/audit 能力；需要增加 changed-manifest scope。QFQ nineturn history 当前是完整 asset/year planner，必须扩展 affected code/date scope后才能复用。
8. 计划新增/修改的 orchestrator 目标文件当前没有未提交代码冲突；仓库其它目录存在的无关脏改不进入本专项。
9. 当前没有新增配置项、schema、asset、job、sensor、check 或 API contract 的需要，也没有待用户拍板的业务口径。

本轮实际落地：

1. `stk_mins_bse_history_recovery.py` 实现 scope plan、source-page staging、source bundle，以及 Raw/Silver candidate、audit、checkpointed promote 和 actual changed Silver manifest。
2. `stk_mins_bse_history_recovery_cli.py` 暴露 R0-R2 八个显式阶段；source request、Raw/Silver candidate write 和 Raw/Silver promote 分别要求独立确认参数。
3. 共享 `BoundedCodePageRequestSession` 增加 generic page streaming，多个 source window 共享同一个 request/time/retry budget，`retain_rows=False` 时不累计完整历史行。
4. R0A 对正式 Lake 只读，只向 `/Volumes/datasource/data_lake_staging` 写 scope plan；R0B 只写 source pages/bundle 到 staging；R1 candidate/audit 只写 staging，只有显式 promote 才能改写正式 Raw。
5. plan、scope、source page、bundle、candidate、audit 和 target fingerprint 均形成 hash/fingerprint 交接；部分 source、现有部分 code-day、hash 漂移、并发目标变化和中断状态不可判定都会 fail closed。
6. `test_stk_mins_bse_history_recovery.py`、`test_tushare_request_policy.py` 和共享静态门禁已覆盖本节 R0/R1 正反合同；连同分钟线、identity map 和 WMT history 回归共 `163 passed`。
7. R0A 初次正式只读执行暴露 planner 口径错误：`2025-09-03` 已有 272 个北交所 Raw 1m code-day 均为 271 个唯一时点、完整覆盖规范 241 点并保留至 15:30，却被旧的“总行数必须等于 241”条件误判为 partial。
8. planner 与 R0B source bundle 校验现已统一复用 `_allowed_raw_source_times(freq)`：规范点必须完整，15:00 后按频率延伸至 15:30 的源端行可选保留；缺规范点、重复时点和未授权时点仍 fail closed。单测覆盖 271 行正例与缺规范点反例。
9. R0A 初次开发验收当时没有请求 Tushare、没有生成正式 candidate/promote，也没有写 Dagster runtime/event；后续 R0B-R2 的正式执行事实由本节第 10-30 项记录。
10. 修正后的正式 R0A 报告为 `/Volumes/datasource/data_lake_staging/stk_mins_bse_recovery/reports/r0a_scope_plan_20260825_231037.json`，plan hash 为 `bed439ade761e7faa863a157ba8318d4af397f13b2556de1e1eae35c522f4f55`。413 个 scope 全部完成规划，`should_stop=false`、identity failure 为 0、existing partial code-day 为 0，耗时 `23.709s`。
11. R0A 后复核 827 份 frozen fingerprint，变化数为 0；active runs 为 0，正式 Raw 无 `.tmp/.new`。执行只写 staging scope plan/manifest，不请求 Tushare、不写正式 Lake/Dagster DB。
12. 首轮 R0B 已完成 `7,586/7,586` 个 source windows，request failure 和 incomplete window 均为 0，最终 source bundle 为 `/Volumes/datasource/data_lake_staging/stk_mins_bse_recovery/reports/r0b_source_bundle_round08_20260826_000257.json`，bundle hash 为 `e8e834089ed2969748dd4fc2a01d65e9e081761ecb779f84b29f63f67c0f9fca`。最终模式对账仍有 `202` 个 `PARTIAL_BLOCKED`，因此 R1 未启动。
13. 只读根因审计确认 8 个 latest code 在 `2023-02-17..2023-05-12` 具有唯一有效的非 self `namechange` 历史 alias，旧 `_select_aliases(...)` 因只识别 `bse_mapping -> self` 而请求了错误的 modern code。新实现改为 `bse_mapping -> unique non-self namechange -> self`，并对多个 namechange alias fail closed。
14. 低成本 R0B 续跑实现允许新 plan 严格复用旧 bundle 中合同和 hash 完全一致的 immutable source pages，只请求 alias 实际变化的 windows；单测覆盖 blocked-but-source-complete bundle 的复用、零额外请求、new-plan sidecar 重新绑定和文件 hash 保持。
15. 修正版 R0A 报告为 `/Volumes/datasource/data_lake_staging/stk_mins_bse_recovery/reports/r0a_scope_plan_namechange_20260826_004828.json`，plan hash 为 `c0cc8fa91ac4d13db0b762cf3be5781483a61541a7cdab5ebbd35e596ca2674d`。`61,142` 个 scope rows 的 key 集合与旧 plan 完全一致；8 个 latest code 的 `2,649` 个 scope rows 改用正确历史 alias，由窗口合并后形成 `249` 个变化 source windows。
16. 修正版 R0B 报告为 `/Volumes/datasource/data_lake_staging/stk_mins_bse_recovery/reports/r0b_source_bundle_namechange_20260826_005012.json`，bundle hash 为 `2cb309b98a8946ecc44faa97294f54ade55d5a5b533893746f5aea84e977fa59`。执行严格复用 `7,337` 个 source windows，只请求 `249` 个变化 windows；实际 request `257`、retry `0`、failure `0`，`7,586/7,586` 完成，耗时 `108.446s`。
17. 新 bundle 模式对账结果为 `SOURCE_RECOVERABLE=203`、`SILVER_FALLBACK_RECOVERABLE=13`、`SOURCE_EMPTY_SKIP=197`、`PARTIAL_BLOCKED=0`，`should_stop=false`。R0B 后 827 份正式 source/target fingerprint 无变化，active runs 和正式 Raw 临时文件均为 0。
18. R1 preflight 发现正式 `dg dev`/daemon 正在运行；按第 18 节并发门禁优雅停止整个进程树后，确认 active runs 为 0。R1 固定规模为 203 个分区：1m 52、5m 51、15m 50、30m 50；目标日期为 `2023-02-17..2025-09-03`，预估 candidate `1.50 GiB`，正式执行时可用空间约 `2.29 TiB`。
19. Candidate 报告 `/Volumes/datasource/data_lake_staging/stk_mins_bse_recovery/reports/r1_raw_candidates_20260826_010940.json` 的 `candidate_report_hash=d80c3ed00b178b0fc5f0061c11b0cb88237e3d66cca7d35ed1f53863fbb1aa48`，203 个 candidate、`82,133,944` 行、`1,647,970,125` bytes，failure 为 0，耗时 `26.709s`。
20. Audit 报告 `/Volumes/datasource/data_lake_staging/stk_mins_bse_recovery/reports/r1_raw_candidate_audit_20260826_011035.json` 的 `audit_hash=6dad70a3310c09c44f43a4792d775b5a3284e597f9cf7be33918131d5b37f998`，203 个 candidate 全部通过 schema、key、scope、canonical latest set、non-BSE hash 和 target fingerprint 审计，耗时 `7.411s`。
21. Promote 报告 `/Volumes/datasource/data_lake_staging/stk_mins_bse_recovery/reports/r1_raw_promote_20260826_011105.json` 和同 plan 下 `raw-promote-checkpoint.json` 均记录 203 个分区完成、`in_progress=null`。promote 逐文件使用同文件系统 `os.replace()`，并逐目标重算 sha256。
22. Post audit 证明：正式目标 hash mismatch 为 0；Raw fingerprint 变化数恰好为 203 且集合与 promote 完全一致；非目标 Raw、identity、daily 变化为 0；补入 source rows 为 `3,274,241`；candidate、正式临时文件和 active runs 均为 0。
23. R2 新增 `build-silver-candidates`、`audit-silver-candidates`、`promote-silver` 三个显式维护阶段；每个受影响日期调用正式 Silver writer 五次，candidate/checkpoint/report 全部位于冻结 plan staging root，只有 promote 可写正式 Silver。
24. 首次真实候选在 `2023-02-17:5m` 检出四个沪深 affected code 并停止。代码影响面核验确认这是通用 missing-source fallback 的正常能力，但不属于北交所专项；实现因此在 staging 内保留 formal SH/SZ、只采用 writer candidate 的 `.BJ` 行，随后再执行正式 diagnostics 和 canonical diff。
25. `2025-07-11` 首次 eligibility 报告中的 271 个 invalid rows 精确对应整日停牌的 `920305.BJ`：Raw 保留 271 根零成交源行，`silver_stock_daily` 无该代码，同日 suspend 文件记录 `S/NULL`。eligibility 已与 `_create_silver_stk_mins_base_tables(...)` 对齐，在 expected-set 校验前排除同口径整日停牌 code-day；真实复核四项 code count 均为 266、invalid 为 0。
26. 最终 candidate 报告 `/Volumes/datasource/data_lake_staging/stk_mins_bse_recovery/reports/r2_silver_candidates_retry_batch_14_20260826.json` 完成 58 日乘五频共 290 个 candidate，changed 221、failure 0；按 5 日批次执行，最慢 `145.132s`。
27. 最终 audit 报告 `/Volumes/datasource/data_lake_staging/stk_mins_bse_recovery/reports/r2_silver_audit_batch_15_20260826.json` 完成 290/290 回读，`audit_hash=7226faa54f219fb02f9492710c62c14fcdaec2c53bf12ea0089204c3eaf2cacf`；15 个批次最慢 `5.097s`，非 `.BJ` affected code 为 0。
28. Promote 报告 `/Volumes/datasource/data_lake_staging/stk_mins_bse_recovery/reports/r2_silver_promote_20260826.json` 记录 221/221 原子提升，分布为 1m 52、5m 51、15m 54、30m 57、60m 7。checkpoint `in_progress=null`，全部 290 个正式目标 post canonical hash 与审计一致。
29. actual changed manifest 为 `/Volumes/datasource/data_lake_staging/stk_mins_bse_recovery/plan_hash=c0cc8fa91ac4d13db0b762cf3be5781483a61541a7cdab5ebbd35e596ca2674d/actual-changed-silver-manifest.json`，`manifest_hash=e3983a1145d65cc0c19c0e113615327c885990cfc555551dccea0a4b56d6e5ea`。该文件是 R3 及后续阶段唯一范围输入。
30. R2 完成后 Silver candidate 文件残留为 0，Dagster 进程与 active runs 为 0；没有写 QFQ、MACD/KDJ、state、九转、WMT、Prod、Dagster event 或 dynamic partition。
31. R3 新增 `stk_mins_bse_qfq_recovery.py`，并在既有维护 CLI 中增加 `plan-qfq -> build-qfq-candidates -> audit-qfq-candidates -> promote-qfq`。正式代码不新增 asset、job、sensor、check 或 event 入口；candidate、checkpoint、scope 和 manifest 全部位于同一冻结 plan 的 staging 根。
32. R3 只消费第 29 项 actual changed Silver manifest。`scope.parquet` 仅作为有限 code-hash witness，还原出 327 个目标日期/频率范围和 60,770 个精确 code-date；Silver 15m 的 54 个变化分区按合同无 QFQ consumer，未进入 Gold 范围。
33. 首次 candidate build 在写任何候选前安全发现 51 个 source/output code-date 不一致。根因是只读最新单日 adj-factor 文件会漏掉已经不在最新股票池、但历史仍需 QFQ 的代码。正式实现已改为扫描截至 `2026-08-26` 的 4,287 个 Silver adj-factor 分区，以现有 `arg_max` 口径冻结 5,564 个代码的 staging as-of 因子快照；新增反例测试保证最新日缺失的历史代码仍被保留。
34. 修正后 plan 报告为 `/Volumes/datasource/data_lake_staging/stk_mins_bse_recovery/reports/r3_qfq_plan_20260826_v2.json`，`r3_plan_hash=8b4994ae7933803835f03e3eddad3437503dd32d280cd3807adab0342acd64ba`。目标为 11 个 `freq + year` 批次、1,982 个既有 stock-year 文件，预计 candidate `215,886,137` bytes；staging 可用约 2.5 TB、与正式 Lake 同文件系统，`should_stop=false`，耗时 `13.574s`。
35. Candidate 报告 `/Volumes/datasource/data_lake_staging/stk_mins_bse_recovery/reports/r3_qfq_candidates_20260826_v2.json` 完成 11/11 批次和 1,982 个 candidate，60,770 个 code-date 均为真实变化、no-op 为 0，`candidate_report_hash=39f3eefa55a543fa33f82a5d7b5ad88505565bdf75fe2745bd4dae40dc525ab9`，耗时 `24.821s`。候选生成期间正式 QFQ 字节未变化。
36. Audit 报告 `/Volumes/datasource/data_lake_staging/stk_mins_bse_recovery/reports/r3_qfq_audit_20260826_v2.json` 对 1,982/1,982 文件完成 schema、主键、目标日期、非目标 hash、candidate hash 和 target fingerprint 回读，失败 0，`audit_hash=78fbd705e2f520ae21bf70c6580fc0fd28a4e2e534274971f6c027c145299455`，耗时 `22.795s`。
37. Promote 报告 `/Volumes/datasource/data_lake_staging/stk_mins_bse_recovery/reports/r3_qfq_promote_20260826_v2.json` 记录 1,982/1,982 个 stock-year 文件经同文件系统 `os.replace()` 原子提升，耗时 `14.18s`。逐频 code-date 为：1m `9,276`、5m `9,276`、15m `9,275`、30m `9,275`、60m `10,892`、90m `10,892`、120m `1,884`，合计精确等于 plan 的 `60,770`。
38. actual changed QFQ manifest 位于同 plan 根目录的 `actual-changed-qfq-manifest.json`，`manifest_hash=9570231b7361c77bc95e5157bd6c1ee2c695f90f08c9da6d56a64e09de3f1a01`。R3 candidate 残留为 0，Dagster 进程和 active runs 为 0；四阶段报告的 Dagster event/run/dynamic partition 写入计数均为 0。
39. R3 前后抽样 hash 证明 MACD/KDJ、递推 state、分钟九转和 WMT 未被触碰；本阶段也没有访问 Tushare、Prod DB 或 Dagster event history。目标/历史/公式/静态门禁回归为 `165 passed, 5 subtests passed`，`ruff` 与 `dg check defs` 均通过。

40. R4 新增 `stk_mins_bse_recursive_recovery.py`，并在既有维护 CLI 中接入 `plan-recursive -> build-recursive-candidates -> audit-recursive-candidates -> promote-recursive`。唯一范围输入是 R3 actual changed QFQ manifest；执行范围为 `1,596` 个 `freq + code`、`276` 个唯一北交所代码、`528` 个 MACD/KDJ 年度递推批次、`2,844` 个九转日期分区和 `13,749` 个正式目标文件。
41. 首个真实九转候选在正式写入前被 domain gate 安全停止。只读对账证明正式九转连续计数合法超过 9，现有 integrity 以“计数非负、上下不同时为正、signal 达到阈值”为合同；R4 错误的 `0..9` 上界已删除并由 40 连续样本回归覆盖。代码 fingerprint 变化后，旧 plan、checkpoint 和 4.0GiB staging candidates 全部按合同废弃，未复用旧候选或放宽冻结门禁。
42. 最终 plan `/private/tmp/stk_mins_bse_recursive_plan_20260826_v3.json` 的 `plan_hash=2712c2765e0627531dfe2500f420b33794b027b8ddbf7199255a3b661153d1f3`，frontier 为 `2026-08-25`，预估 candidate `4,330,390,112` bytes，要求可用空间 `30,135,616,704` bytes；staging 与正式 Lake 同文件系统、可用约 `2.52 TB`，preflight active runs 为 0。
43. Candidate 报告 `/private/tmp/stk_mins_bse_recursive_candidates_20260826_v3.json` 完成 `528/528` 个 MACD/KDJ 批次、`2,844/2,844` 个九转分区和 `13,749` 个文件。MACD/KDJ 按 `freq + code-specific start + year` 读取 exact previous state 连续递推；九转只完整投影 affected code，并仅替换各自 start 之后的共享日期文件。最慢调用 `214.08s`，最大 RSS 约 `8.49GiB`。
44. Audit 报告 `/private/tmp/stk_mins_bse_recursive_audit_20260826_v3.json` 完成 `13,749/13,749` 文件，失败 `0`，changed `10,567`、no-op `3,182`，`audit_hash=a7f799d905d7fbc2695b596521cd092c66ef9b0df1fed2bebbe888e013a7206f`。审计逐文件验证 schema、key、domain、非目标行签名、candidate hash 和 formal fingerprint；最慢批次 `183.67s`，没有越过 5 分钟门禁。
45. Promote 报告 `/private/tmp/stk_mins_bse_recursive_promote_20260826_v3.json` 原子提升 `10,567/10,567` 个 changed 文件，no-op 不写，耗时 `267.933s`。checkpoint `in_progress=null`，36 个资产族/频率首尾代表文件正式 hash 与 manifest 一致，candidate 和正式临时文件残留均为 0。
46. `actual-changed-recursive-manifest.json` 位于冻结 plan 根，`manifest_hash=9e1ce4bda0a75fd3376713a8fd8012efd8aab11371510a4b6a07976d613c932c`，记录 `45,328,706` 个变化行。该主 manifest 的最近 20 个 registered trade dates 中 MACD/KDJ 和 state 有真实变化，九转无变化；R5 partial-source follow-up 后另有第二份 recursive manifest，R6 的最终事件范围必须取两份 manifest 并集。
47. R4 执行前后 `runs=49,281`、`event_logs=4,410,202`、`cn_a_stock_mins_silver_trade_days=3,075` 均不变，active runs 为 0；没有访问 Tushare、Prod DB、Dagster event history，也没有写 WMT/Prod。R5 与 R6 必须继续单独 review 和审批。
48. R5 首轮执行暴露 history planner 漏检：bundle 外 `REBUILD_V2` 日期没有在 plan 阶段核验正式 Silver 的北交所 code set/唯一 `15:00`。修复后 `plan_wealth_market_turnover_history(...)` 必须通过单次 DuckDB 批量投影返回 `(trade_date, freq) -> reason_code`，只要 rebuild 频率存在 `bse_code_set_mismatch` 或 `bse_close_point_missing`，整个 partition 标为 `BLOCK`，不得生成 candidate；显式 `SOURCE_EMPTY_SKIP` 不受该 gate 误伤。
49. 新增正反测试必须覆盖：完整五频通过、daily 多一个北交所代码时 plan fail closed、代码集合相同但缺唯一 `15:00` 时 plan fail closed、source-empty preserve 仍能生成 mixed candidate。正式只读精确扫描耗时 `1.723s`，命中 `392` 个日期、`555` 个 code-date-frequency、`26` 个代码，全部为 daily-only 缺口；报告固定为 `/private/tmp/cn_a_wmt7r_20260826/r5/r5_rebuild_code_set_mismatches_20260826.json`。
50. 新增缺口恢复只能按精确 `(trade_date, freq)` 范围生成新的 R0A plan，经 R0B source probe、R1 Raw、R2 Silver、R3 QFQ、R4 递推下游后，重新冻结新的 R5 plan。当前已完成的前 18 个 R5 批次允许作为正式 Gold 事实保留，但新 plan 必须把它们识别为 canonical no-op；不得复用旧 plan 的未完成 candidate/checkpoint，也不得在 Prod publish 前混用两套 changed manifest。
51. 精确 R0A 报告 `/Volumes/datasource/data_lake_staging/stk_mins_bse_recovery/reports/r0a_scope_plan_r5_partial_20260826.json` 冻结 `554` 个唯一日期/频率 scope，plan hash 为 `bdf82923b376c1ff27f82db3933cd8c1b01d630c14edbe46417a6cc32c7e2722`，`should_stop=false`。R0B 报告 `/Volumes/datasource/data_lake_staging/stk_mins_bse_recovery/reports/r0b_source_bundle_r5_partial_20260826.json` 完成 `90/90` 个 window、请求 `93` 次、重试 `0`，并识别出 3 个真实边界：1m 规范点完整但可选尾部值非法、粗频源返回错误粒度但 1m fallback 完整、以及需先完成同日 1m 才能判定的粗频 fallback。代码必须实现第 17.3/17.4 节的显式模式，不得手工改报告或放宽 Raw/Silver contract。
52. 第一轮 R1 candidate 在 `2023-07-17:1m` 安全停止，未写正式 Raw。只读集合差异证明唯一 extra 为正式 Raw 已有的 `920753.BJ`，而缺失的 expected `920267.BJ` 源 alias 已完整返回。R1 candidate/audit 必须改用第 17.6 节三向集合合同，保留既有 extra、覆盖全部 expected、拒绝新 extra；禁止为满足日线集合而删除 Raw 源行。
53. R2 旧实现将 `552` 个真实 recoverable/fallback scope 扩大为 `392 × 5 = 1,960` 个 candidate，并在已完成 195 个 staging candidate 后因 `2023-07-11:1m SOURCE_UNUSABLE_SKIP` 的预期缺口停止；正式 Silver 尚未改写。R2 必须改为精确 key 集合和按 fallback key 执行 eligibility。旧 checkpoint/candidate 因范围合同变化必须废弃，仅清理当前 plan staging，不触碰正式 Lake。
54. 精确 R2 完成 314 个 candidate 后在 `2024-10-30:5m` 被旧粗频门禁阻断；正式 Silver 仍未改写。只读事实显示目标只缺一个 code-day，同频其它北交所代码正常存在。`_assert_coarse_fallback_scopes_absent` 必须读取冻结 scope manifest 的目标 missing codes，仅拒绝目标 code-day 已有部分/完整 Raw 行，不能把整个市场存在正常代码当作失败。

55. R5 partial-source follow-up 最终完成两轮精确 Silver 恢复：第一轮 `552` 个 candidate/promote，第二轮只处理 `2026-05-07:15m`；均未扩大到非冻结 code-day。R3 follow-up 原子提升 `128` 个 QFQ stock-year 文件、`1,062` 个 code-date，R4 follow-up 原子提升 `3,674` 个递推/九转文件。
56. R5 Gold 最终冻结范围为 `2021-11-15..2026-08-25` 的 `1,159` 个交易日。执行采用最多 20 日的 candidate/audit/promote 批次；跨断点合计实际变化 `1,158` 日，`2026-08-25` 为 canonical no-op。
57. `2023-07-11` 使用独立 mixed-mode plan：`1m` 为 `PRESERVE_EXISTING/SOURCE_UNUSABLE_SKIP`，5/15/30/60m 为 `REBUILD_V2`。因此该日唯一保留的 `1m latest_trade_time=15:30` 是冻结源事实，不能误报为未完成；另外四频均闭合到 `15:00`。
58. R5 真实执行在 `2023-08-23:920982.BJ` 暴露固定 `100 yuan` 金额容差的量纲错误，在 `2023-12-07:920021.BJ` 和 `2025-05-15:920571.BJ` 暴露固定股数容差不能表达大成交量累计精度差。最终共享门禁固定为：成交量精度带 `max(2 shares, ceil(daily_vol_shares * 1 ppm))`，金额精度带 `100 yuan + abs(residual_vol) * daily_average_price_yuan`。高于动态带的正成交量 residual 仍要求正金额，负向越界仍 fail closed；相关正反回归均通过。
59. Prod changed-only 发布使用完整不可变 republish manifest，主范围 `1,157` 日和 mixed-mode `2023-07-11` 分开 formal audit 后逐 20 日发布。最终只读统计为 `5,795` 行、`1,159` 个交易日、日期范围 `2021-11-15..2026-08-25`、非 READY 行 `0`；首日、mixed-mode 日、两个真实容差边界日和最新日共 6 个样本与正式 Lake 逐字段完全一致。最终报告为 `/private/tmp/cn_a_wmt7r_20260827/r5_final_prod_reconciliation.json`。
60. R5 阶段本身没有写 Dagster materialization/check event、run、dynamic partition，也没有启动 job/sensor；后续 R6 继续作为独立审批的控制面动作执行，不能把 R5 物理恢复误记为已补事件。

61. R6 复用并公开 P9 的 `audit_stock_indicator_state_partitions(...)` 批量审计函数，新增 `stk_mins_bse_recursive_events.py` 与 `stk_mins_bse_recursive_events_cli.py`。CLI 只有显式 `plan/apply/post-audit`，apply 必须同时提供 reviewed plan hash、checkpoint 和 `--confirm-event-write`；计划哈希绑定 resolved Lake root、两份 manifest sha256/manifest hash、目标文件 size/mtime 指纹、资产分区范围和 check 结果。
62. R6 事件范围从主 manifest `9e1ce4...` 与 follow-up manifest `a05b676...` 的 `recent_changed_trade_dates` 取并集。最终是 14 个 MACD/KDJ 与 state 资产各 20 日，加 `2026-07-29` 的 60m/90m/120m 九转，共 17 个资产、283 个 materialization、563 个 check、846 个计划项；WMT、Raw、Silver、QFQ 本体和 30m 九转均不在范围内。
63. 正式 plan `/private/tmp/cn_a_wmt7r_20260827/r6/r6_event_plan.json` 的 `plan_hash=905dfe7578b9d2559773cd05686363e8a8d22b3c2dc235e70b0175c683bc7771`，`target_file_count=1,837`、active runs `0`、missing registered `0`、failed check `0`、`should_stop=false`，耗时 `41.933s`。所有审计均使用 DuckDB set-based 现有正式 check 语义，单次耗时低于 5 分钟。
64. apply `/private/tmp/cn_a_wmt7r_20260827/r6/r6_event_apply.json` 实际追加 materialization `283`、check `563`、合计 event `846`，skip `0`；checkpoint 完成 `846/846`。写入顺序固定为先全部 materialization，再将 blocking check 绑定到本轮最新 materialization；重复执行通过 event revision、plan hash、latest-bound check 和 checkpoint 幂等跳过，不删除旧事件。
65. post-audit `/private/tmp/cn_a_wmt7r_20260827/r6/r6_event_post_audit_final.json` 验收 `846/846` 项。数据库前后 `event_logs 4,410,202 -> 4,411,048`、`asset_check_executions 432,673 -> 433,236`，`runs=49,281`、`dynamic_partitions=45,900` 均不变，active runs 为 `0`。R6 没有写正式 Lake、Prod、WMT，也没有启动 job/sensor。
66. 新增目标测试覆盖精确 manifest 并集、必须属于最后 20 个 registered trade dates、20 日与事件量上限、缺注册 fail closed、显式确认、materialization/check 顺序、latest binding 和重复执行幂等；连同 P9 与 run-contract 静态门禁共 `119 passed`，ruff、`dg check defs` 和 `git diff --check` 通过。

R0A-R6 已完成。WMT-7R 不再有待执行的历史恢复阶段；后续只进入既有日常更新与观察，不追加新的历史补录范围。
