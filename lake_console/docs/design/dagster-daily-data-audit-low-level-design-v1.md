# 财势乾坤本地 DG 每日数据审计 LLD v1

> 2026-12-21 [东方财富最强板块统计隔离验收](dagster-dc-board-strength-low-level-design-v1.md#strength-dg-acceptance)已通过，日更首日仍为空。按[依赖顺序](dagster-dc-board-strength-low-level-design-v1.md#52-交付修订与每日审计)在东方财富板块列表、成分、日线行情及股票收盘封板与连板天梯之后核对四个当日物化编号。板块列表经标准集确认后按绑定检查的文件版本核对日报行。单独刷新排名不回读前日天梯，单独刷新成分复查不改排名。

> 2026-12-20 [第 28 节](#news-daily-coverage)已完成三份新闻的[隔离、只读验收](#news-daily-acceptance)和[12 月 18 日正式补登、刷新与验收](#news-daily-result)。

> 2026-12-20 [第 27 节](#dc-board-dependent-lld)已完成东方财富板块下游齐备判断与标准集版本的[隔离验收](#dc-board-dependent-acceptance)和[12 月 18 日正式日报验收](#dc-board-dependent-result)。

> 2026-12-20 [第 26 节](#dc-concept-map-lld)已完成东方财富概念、风格与特殊板块映射的[隔离和只读核验](#dc-concept-map-acceptance)及[正式日报验收](#dc-concept-map-result)。

> 2026-12-19 [第 25 节](#major-index-reuse-lld)记录主要指数原始分钟线复用的核验规则。已完成[隔离和只读验收](#major-index-reuse-acceptance)及[正式日报刷新](#major-index-reuse-result)。12 月 18 日五档原始分钟线均已更新、齐备。

> 2026-12-14 [东方财富板块成分日更复查的日报字段及验收见第 24 节](#dc-member-review-audit-lld)，已完成[日报与数据中心隔离验收](dagster-daily-data-audit-low-level-design-v1.md#dc-member-audit-acceptance)。切换日未配置，尚未正式启用。

> 2026-12-14 已完成开发和隔离验证，待正式切换。在快照取证和汇总时按交易日选择盘后股票基础信息及同来源的股票生命周期，检查必须绑定对应物化。原始股票基础信息的全状态行数仍按上一开市日比较，绝对变化不超过 20 条的现行标准不变。未切换日期沿用原规则。覆盖切换首日、只有早盘成功、同日多轮同内容、错绑检查、跨日取证及价格先失败后交付。 详见[股票基础信息方案 §13](dagster-basic-facts-two-stage-refresh-plan.md#stock-basic-early-refresh)和[每日涨跌停价格低层设计 §16](dagster-stk-limit-onboarding-low-level-design-v1.md#stk-limit-early-design)。

2026-12-14 新增[§23.9 常规复查漏跑判断](#adj-revision-missed-lld)，已实现，[隔离结果见 §23.10](#adj-revision-missed-acceptance)。[正式 DG 重载核对见 §23.11](#adj-revision-missed-reload)，正式运行待验。§23.7、§23.8 保留当时的隔离验收记录。

第一阶段详细设计及 DG 样本读回已完成。第二阶段实现见 §12，刷新传感器的读取优化见 §3.5。业务依据为[每日数据审计方案](dagster-daily-data-audit-wealth-data-center-plan-v1.md)和[逐资产规则](dagster-daily-data-audit-rules-review-v1.md)。本文中的新增文件、字段与接口是实现约定。现有代码用链接标出。

2026-12-02 确认调整每日审计范围和新增资产口径。[第 17 节](#audit-scope-update-lld)为本轮实现和验收依据。原 187 项及各阶段的观测结果保留为历史记录。

2026-12-12 [第 19 节](#audit-feishu-alerts-lld)说明日报与飞书提醒的接入关系。提醒实现细节见独立 LLD。

## 1. 目标与交付顺序

让财势乾坤和下游程序读取本机 DG 的同一份结论。每天按资产分别判断是否按要求更新、是否有证据证明齐备。先用正常交易日跑通「产出和 Check → DG 每日总结 → 本地页面和下游查询」，再接入已列明的生产 Check、东方财富板块分类核查、通用指数分钟线独立审计。

| 交付阶段 | 代码落点 | 阶段完成条件 |
|---|---|---|
| 每日总结与读取 | DG 证据读取、规则和汇总 job。本地 Web 路由、数据中心卡片和列表。 | 现有当日检查可复用，两列状态和日期切换正确，下游按同一版本取结论。 |
| 生产 Check | 第 5 节列明的现有生产者、检查和 readiness。 | 同日同版、晚到和真实缺口判定通过，已有生产门禁继续有效，代表性样本的增量有据可验。 |
| 东方财富板块分类 | 第 6 节的分类比较、标准集与源端复核，并接入已设计的页面动线。 | 名单相同可留档，真实增减可确认，源端证实漏采时拒绝确认，补齐后可继续。 |
| 通用指数分钟独立审计 | 第 7 节的本地 DG 独立 job，结果进入每日总结。 | 先在 DG 验一个代表资产的单日范围、同版证据、读取开销和结果读回。自动提交需单独确认。 |

一期初始盘点从本机 DG 目录取得 187 个资产键，130 项优先复用、33 项在生产补证据、12 项走独立审计或待开放、12 项一期齐备不适用。本轮以第 17 节的业务日范围和逐资产映射为准。运行边界是本机正式 Lake `/Volumes/datasource/data_lake/{raw,silver,gold}`、本机 DG 事件和本机交付。Prod 发布目标与环境健康保留范围说明。国际指数日线两层分别列为一期不适用。审计记录写在 DG，业务文件及发布仍由原入口负责。

## 2. 编码入口和读写边界

| 位置 | 现有入口与拟新增实现 |
|---|---|
| DG 注册 | [definitions.py](../../orchestrator/src/orchestrator/definitions.py) 自动加载 `defs`。新增 `defs/daily_data_audit/`，`registry.py` 挂接资产规则，`evidence.py` 读取有界记录和核对身份，`summary.py` 生成状态及发布模型，`jobs.py` 注册汇总和阶段内的任务。板块与独立核验分别放在该目录下的 `dc_index_review.py`、`index_minute_audit.py`。公共业务入口使用下述 job 与结果模型。 |
| DG 调度 | 汇总 schedule 固定使用 `Asia/Shanghai`。生产补 Check 使用各生产链现有选择及依赖就绪机制。独立审计由正式队列启动单独 run，轮询和网页版接口不直接执行检查函数。正式实例当前为 `QueuedRunCoordinator`、`max_concurrent_runs=1`，本文复用该队列，验收时再次核对。 |
| 本地 Web | 在 `src/app/runtime/data_audit.py` 组装本地审计服务与路由，由 [web/app.py](../../../src/app/web/app.py) 条件挂载。沿用 [DataCenterError 处理](../../../src/app/runtime/announcement_archive_lifespan.py)、[数据中心 modules](../../../src/biz/api/wealth/data_center/home.py) 和 [Web 鉴权](../../../src/app/auth/dependencies.py)。`src/biz/api/wealth/data_center/data_audit.py` 管请求与响应，`src/biz/services/wealth/data_center/data_audit.py` 管读取和操作。Web 与 DG 通过现有本地 GraphQL 连接，DG 业务模块仍在自己的运行环境。 |
| 财势乾坤 | [DataCenterPage.tsx](../../../wealth/src/pages/data-center/DataCenterPage.tsx) 接受 modules 返回的卡片。[WealthRouter.tsx](../../../wealth/src/app/routes/WealthRouter.tsx) 注册 `/wealth/data-center/data-audit`，沿用现有 [请求封装](../../../wealth/src/features/data-center/api/dataCenterApi.ts)。新增 `wealth/src/pages/data-center/DataAuditPage.tsx` 及板块核查弹窗，按已评审的 Figma 动线复用现有数据中心组件和样式。 |
| 下游程序 | 本机 DG 内由 `evidence.py` 提供 `get_completeness(scope, version)`。本机进程外可读同一个资产详情接口，用自己实际使用的范围和版本比对返回值。依赖方仅在范围及全部版本相符、状态为已确认齐备时继承其范围。 |

仿照现有 `announcements_enabled(settings)` 的部署判定，显式 `APP_ENV=dev/local` 与默认关闭的 `WEALTH_LOCAL_DATA_AUDIT_ENABLED` 同时成立才开放。由同一判定控制 modules、Web 的 SPA 直达地址与 API 挂载。DG GraphQL 连接使用已确认的本机回环地址和固定 `/graphql`，禁止从请求接收地址、任意查询、job 名或文件路径。Prod 不挂路由，直达页面返回 404。已启用而 DG 连不上时入口仍可见。读接口使用 `get_current_user`，东方财富概念板块的源端复核及标准集确认使用现有 `require_admin`。DG 内重查对应日期和产出版本。

## 3. 资产规则、证据与状态

### 3.1 资产和日期

`registry.py` 遍历 [list_lake_asset_catalog_entries](../../orchestrator/src/orchestrator/defs/catalog/lake_assets.py#L4166)，从目录取 `asset_key/dataset_id/dataset_name/layer/partition_model/blocking_check_names`，频度从已注册的频度和资产合同取。应更日复用各资产定义和生产调度已有的日期判断，不新增更新频率表。主要指数周月线复用[现有调度的日期判定](../../orchestrator/src/orchestrator/defs/sensors/index_period_update_job_sensors.py#L63)和[产出记录的实际截至日](../../orchestrator/src/orchestrator/defs/assets/index_period.py#L214)。按[方案表 §4.1–4.4](dagster-daily-data-audit-wealth-data-center-plan-v1.md#4-csv-复核及按当天数据量分流)分流，使用[逐资产 §3、§5](dagster-daily-data-audit-rules-review-v1.md#3-原方案-73-项逐资产待评审规则)落实具体资产键、附加检查、所用日期和有效范围。目录的阻断检查名单不能代替齐备规则，ETF 非阻断覆盖检查须显式读取。目录差集测试要求一键一行、只有一种归属、无遗留规则指向未登记键。未知规则或缺证据的资产仍显示，并保留待确认原因。

| 日期形态 | 怎样解析所选日 `D` |
|---|---|
| 日更、分钟、当日指标或本机交付 | 按适用交易日与起点，使用已注册日期分区或同日增量发布/生效证据。频度独立。只读取当前分区或该业务日提交的记录。 |
| 自然日公告 | `D` 对应公告自然日。复用同批分页交付及明确合法空的证据。 |
| 周月和按年存放 | 先按源合同算应更新日、当期分区及应到实际日。多个日共用物理分区时，以该业务日发布记录的实际覆盖日至 `D` 核对日更。主要指数周月 Raw 与 Silver 的特例见第 5 节。 |
| 全量快照与固定事实 | 先判当天是否有必须刷新/生效要求。指数基础信息和股票基础信息按各自日更要求。其他快照用 `D` 适用的发布版本和保留证据。旧版仍适用时可显示它的原核验结果。 |
| 仅更新与一期范围外 | 股票曾用名 Raw、停复牌 Raw/Silver 查当日更新与现有 Check，齐备固定为不适用。其余见[一期不适用清单](dagster-daily-data-audit-rules-review-v1.md#53-一期齐备不适用原-9-个)。国际指数日线一期没有专门的到期规则，有已绑定的本地交付可显示证据，无法核实应更日期时更新显示「无法确认」。 |

交易日与上一交易日复用现有本地 SSE 日历发布证据。读取失败时应更规则未知。日期表达在 API 使用 `YYYY-MM-DD`，跨午夜及有效时点统一由上海时区计算，DG 物化分区格式由各资产合同转换。

停更期间按业务日从候选资产中排除。新增日更、月更和披露类资产的适用起点、截止时间和证据见[第 17 节](#audit-scope-update-lld)。

### 3.2 结果契约与版本绑定

| 字段 | 含义与约束 |
|---|---|
| `scope` | `asset_key`、`business_date`、`partition_key`、`as_of_date`、`frequency`、`coverage_scope`。业务日和实际截至日分开。无频度、未确定分区或未知截至日用 `null`。 |
| `version` | `target_version`、`inputs[]`（输入资产或事实、适用范围、实际读取版本）、`rule_version`。取自该生产链已有的正式发布身份、文件身份、冻结名单标识或经批准的事实版本。事件存储 ID、run ID 用来按记录定位和证明引用，不能单独充当产物版本。 |
| `update` | `status`、`expected_date`、`published_at`、`deadline_at`、`reason`。时间返带时区的 ISO 8601，未记录用 `null`。 |
| `completeness` | `status`、`reason`、`checked_at`、`expected_count`、`actual_count`、`missing_count`、`extra_count`、`samples`、`exceptions`、`evidence[]`、`components[]`。计数无法证明时为 `null`，已知零用 `0`。`evidence` 给出证据类型、Check 名、对应 DG run/记录及其版本。分类子项与分钟 Raw 盘后分别作为组件，独立保存状态和原因。 |
| `reason` | `code`、`message`。根据实际证据至少区分 `upstream_pending`（等待上游核验）、`upstream_gap`（上游有缺口）、`upstream_parity_only`（已核对上游，上游齐备待确认）、`reference_missing`（参照标准集缺失）、`manual_review`（需要人工核查）、`version_mismatch`（版本无法关联）、`not_verified`（未核验）和 `not_in_scope`（不在适用范围）。详情复用原 Check 错误和合法例外证据。 |

例如某交易日东财个股资金流向 Raw 已交付，但覆盖 Check 仍缺同日股票日线证据。该行 `update.status=updated`、`completeness.status=pending`、`reason.code=upstream_pending`，覆盖计数为 `null`。原 Check 已核的范围可展示在 `evidence`。日线齐备后使用已发布的资金流向版本做覆盖，再写入真实计数和结论。

按下面的顺序核定证据。

1. 解析该日所需的资产、分区、实际截至日及规则范围。读取最近的适用发布，按资产合同核对正式交付或合法空。只在合同规定范围内比较目标身份，并保留实际发布时间。
2. 查该候选正式版本对应的已结束 Check 和发布前证据。检查名、分区和 Check 所绑定的真实物化一致后才取覆盖字段。使用已有 [同版 Check 匹配](../../orchestrator/src/orchestrator/defs/sensors/index_period_daily_readiness.py#L32) 和 [交付指纹示例](../../orchestrator/src/orchestrator/defs/asset_guards/moneyflow_delivery_readiness.py#L56)。不能先过滤成功结果再找最后一条。发现较新失败、已换版、原地修改无法证明身份或历史清理后只剩计数时，按当前实际可证范围判定。
3. 由生产者的元数据把 Check 绑定到该次实际输入和规则版本。缺字段先判待确认。已有等价的较小身份校验才核身份，避免用日报复算整个目录的文件指纹。旧日期的原文件已被替换时，只用保留的当时证据，不能拿当前文件冒充。
4. 依赖已确认齐备的执行先比较必需输入的身份。只有全部匹配且上游已齐备才做下游覆盖读取。上游无证据或有缺口时记录所缺的依赖，保留下游的更新状态。若已有同版转换 Check 可展示「仅与上游一致」。下游消费同样核对自己实际使用的版本，不能拿按日期返回的最近一条绿灯套到其他版本。

### 3.3 两列状态与汇总

| 字段值 | 决策顺序 |
|---|---|
| `update.status` | 不要求更新 `not_required` → 有适用交付的应更新项为已更新 `updated` → 应更条件、应到日或交付情况不能证实为无法确认 `unknown` → 已确认未交付且尚未到适用截止时点为尚未到期 `not_due` → 确认已过适用截止时点且仍未交付为超期未更新 `overdue`。迟到交付后变为已更新，仍保存其实际时间。默认截止时间是 `D+1 00:00`。专门窗口和启用前已有交付的处理见 §17.2。 |
| `completeness.status` | 先识别不适用 `not_applicable`。对适用范围，有同版对账证实缺键或不允许多键时为已确认缺口 `gap`，满足本资产全部规定证据时为已确认齐备 `complete`，其他为待确认 `pending`。单一任务成功、空文件、合同未确认、仅对上游、依赖缺口和普通检查失败均不可直接替代范围对账。 |
| 东方财富板块分类父行 | 行业、地域、概念中任一确认缺口 → 缺口。有待确认而无缺口 → 待确认。适用项全部齐备 → 齐备。全不适用 → 不适用。明细保留概念项，汇总每个分类资产键只计一次。 |

生成时对目录主行聚合四项，前三项之和是适用资产数。Raw 股票分钟线的常规通过仍用 `complete`，显示「已确认齐备（常规时段）」。盘后状态独立。对仅考核更新的资产，必须使用各自实际更新证据，齐备的「不适用」不改变更新列。

### 3.4 运行、存储、失效

- `daily_data_audit_summary_job` 输入 `business_date`，刷新受影响条目时另传 `changed_asset_keys`，运行开始记录 `observed_at`。本地 DG schedule 在上海时间每日 00:00 取上一自然日作为业务日，仅在 Silver 上交所交易日历确认该日开市时提交。休市、日历缺少该日或日历不可读取时，跳过并记录原因。汇总 job 在取产出证据前复用同一日历规则，拦截手动或其他入口提交的非交易日。首轮以实际观察时点看到的证据判定，若 00:07 已交付而汇总到 00:12 才开始，直接显示「已更新」和实际发布时间 00:07。每个资产按现有规则确定该日是否适用。停机时保留未生成。由获准的操作按单日补读已有记录，`generated_at` 是实际写记录时间。无法重建当时状态的项标未核实。
- `evidence.py` 将 `(资产键, 分区或无分区, 规定检查名, 所选日/截至日)` 构造为请求集合。DG 使用现有 SQL event storage，参考 [股票周月批量证据](../../orchestrator/src/orchestrator/defs/asset_guards/stock_period_silver_readiness.py#L46) 和 [完成 Check 查询](../../orchestrator/src/orchestrator/defs/asset_guards/stock_period_check_evidence.py#L25)。按实需选择有索引约束的分区组和无分区快照组。只纳入观察时点已存在的证据。先找到适用交付范围内的候选物化，再取已结束 Check 并核关联。快照/同物理分区的日交付必须匹配已有交付记录中的实际日期。依赖范围另由规则解析。每批出错只影响涉及行。只有证据足以确认没有交付才判未更新，事件读取失败时留无法确认。页面读接口不遍历各资产事件。
- 结果使用现有 Dagster run/event 承载。各 job 在最终步骤用 `add_output_metadata` 保存 `MetadataValue.json`，步骤输出 `Nothing`。汇总标签 `data_audit_summary` 含 `schema_version=1`、`business_date`、`observed_at`、`generated_at`、`rows[]`，带出每行的证据及观察时间。独立核验、标准集、源端复核分别用 `data_audit_result`、`dc_index_standard`、`dc_index_recheck`，包含范围、版本及该任务结果。查询按固定 job、`audit/business_date` 标签和必要范围标签筛 run，再按 run ID 读取命名元数据。仅 SUCCESS 且完整解码、与标签和输入版本吻合的记录可消费。独立核验任务失败、取消或中断只显示运行结果，没有成功输出时无可复用结论。标签表示定位范围，原生运行和事件 ID 用于定位与顺序。发布契约为原生记录，验收须证实可通过此路径读回及保留。若实际清理策略或元数据承载不能保存所需记录，先报告具体缺失与影响，另行评审存储。
- 迟到交付、Check 完成、版本更换和补审结果由本机 DG 的汇总刷新传感器读取有界的相关记录变动。该传感器只提交总结更新。先等该日已有总结，按变更影响的资产及依赖关系刷新相应条目，其余行沿用各自原观察时间，并追加同日新总结。东方财富标准集确认及其后续 Check 结果按[第 6.1 节](#标准集确认后的状态刷新)限定日期、资产和字段。旧总结保留。相同观察时点的结果按已完成 run 顺序选最近者，始终展示 `generated_at`。旧版记录按其观察时点展示。新输入未核验时不可读取旧记录为新版绿灯。
- 日报刷新传感器在 `jobs.py` 的定义中显式设置 `minimum_interval_seconds=600`，仍默认关闭。本机 DG 加载该定义后，可在 Automation 的传感器详情查看间隔。启用后最短间隔由默认 30 秒改为 10 分钟，按最短间隔计算，每小时评估次数由约 120 次降为约 6 次。单轮查询、任务去重和中断后的处理沿用现有流程。此设置只影响日报结果的发现时间，刷新任务还要等待队列。验收通过现有隔离测试读取间隔和默认状态，核对首份日报仍在北京时间 00:00 提交上一自然日，前提是该日开市。 [Dagster 轮询间隔](https://dagster.io/docs/guides/automate/sensors#customizing-intervals-between-evaluations)
- 使用现有本机 Dagster GraphQL 形态。读使用 `runsOrError(filter: RunsFilter, limit: ...)`，过滤字段 `pipelineName/tags/statuses`，再用 `logsForRun(runId, afterCursor, limit)` 的 `EventConnection` 取指定 `ExecutionStepOutputEvent` 下的 `JsonMetadataEntry`。财势乾坤只为东方财富概念名单核查和标准集确认调用 `launchRun`。只针对指定日、固定 job 和选中 run 做有界读取。专用 job 保证只输出固定数量的步骤及结果。未读到完整结果时显示不可读。队列与调度语义见 [Dagster schedules](https://docs.dagster.io/guides/automate/schedules) 和 [Dagster sensors](https://docs.dagster.io/guides/automate/sensors)，本机连接依据[本地运行手册](../architecture/dagster-local-operations-cheatsheet.md)。

#### 按交易日生成的读取范围和验收

在 `jobs.py` 的定时计划、汇总入口和常规刷新传感器使用 `registry.read_calendar`，每处每轮至多执行一次已有的 SSE 日历查询，返回现有周月线所需的日历区间。计划阶段新增这一份日历读取，跳过时不查交付记录。汇总入口复用原有日历读取并移到读取交付证据之前，东方财富板块定向刷新同样先验开市。刷新仍只常规读一份已有日报，其他日期的检查按 §17.3。日历恢复后，刷新继续从已有日报的各行观察时间判断。错过的交易日可沿用单日补生成，重试读同一日历区间及单日报表范围。无业务数据写入，无额外来源请求。

用隔离测试核对 12 月 5 日零点仍请求 12 月 4 日，12 月 6 日、7 日零点跳过两份休市日报，12 月 8 日零点请求 12 月 7 日。另验缺日历跳过、手动休市请求不产生日报、周末迟到事项仍刷新 12 月 4 日。正式日历只读核对上述开休市标志，正式日报按业务日标签读回。

本次隔离回归通过 89 项。另用上交所 Silver 交易日历读回 12 月 4 日、7 日开市，5 日、6 日休市。正式代码位置待重载。现有 API 对没有历史日报的休市日继续返回「未生成」。自然月末若恰逢休市，该日没有日报承载指数成分权重的月末审计；指数成分权重仍按现行生产规则交付。

### 3.5 日报刷新先查变化

常规日报已实现先查变化。[当前刷新传感器](../../orchestrator/src/orchestrator/defs/daily_data_audit/jobs.py#L423)读取今天以前最近一个交易日的成功日报，并通过 `find_audit_changes` 查发布和 Check 的变动。标准集确认后的刷新见[第 6.1 节](#标准集确认后的状态刷新)，新增两融、ETF 份额规模和指数成分权重的跨日刷新见[第 17 节](#audit-scope-update-lld)。

1. `daily_data_audit_summary_refresh_sensor` 读今天以前最近一个交易日的最新成功日报。没有可确认的交易日则跳过常规刷新，无日报则等待首轮生成。本轮用已有各行的资产键、分区、应到业务日和 `observed_at`，结合目录的 Check 名，传给 `evidence.py` 批量查变化。
2. 在现有 DG 事件库里查各行观察之后、本轮评估时点之前的相关记录。发布按资产、分区和适用业务日匹配。Check 按资产和 Check 名筛出已完成的通过或失败结果，再用其关联的产出确定适用业务日。共用周月分区仍按实际截至日识别。查询只返回发生变化的资产键及各自最新事件时点，供现有去重和依赖判断使用。传感器无需读回完整产出或 Check 内容。
3. 没有变化则结束这一轮。有变化时，沿用现行依赖关系和 `changed_asset_keys` 提交同一个日报 job。该 job 通过现有 `load_evidence` 读取受影响的行及必要参照，更新其观察时间。其余行继续使用上次结果。相同日期和最新变动仍用现有 `run_key` 去重。
4. 变化范围以最新成功日报的行观察时间为准。查询失败结束本轮，后续仍从上一次成功日报判断。刷新失败保留原总结和观察时间，按已有 DG 运行管理处理。刷新等待或运行期间新到的证据，下一轮继续按各行观察时间识别。沿用日报已有的记录，无需维护额外游标。

每轮先读取一份已有日报，再批量查一个业务日的变动。变动查询返回的资产数至多等于该日报的目录行数，零变化返回零行。刷新任务的完整取证范围限受影响资产及其必要依赖。此优化只新增 DG 事件库的有界查询，不读取行情文件、不执行生产 Check。测试复用 `test_daily_data_audit_evidence.py` 的隔离实例，覆盖无首份日报、无变化时不调用完整取证、一个资产迟到只查其影响范围、共用分区其他日期不触发、失败 Check 可触发刷新及更新中到达的新记录。和当前实现对比相同单日范围的空轮、单资产变化两种样本，记录查询次数、返回记录量和耗时。实测在实现后完成。

## 4. 本地 API 和页面

路径统一在 `/api/v1/wealth/data-center/data-audit` 下。页面读取汇总和详情。人工操作只用于东方财富概念板块名单的源端复核及 Raw 标准集确认。通用指数分钟独立任务由本机 DG 执行，页面读其结论。

| 方法与路径 | 请求、结果与错误 |
|---|---|
| `GET /days/{date}` | 返回 `state`（`ready`、`not_generated`、`unavailable`）、`business_date`、`observed_at`、`generated_at`、`summary`（四项数量）、`rows`（主行及可显示子项的状态和简要原因）、`can_operate`。仅请求所选日最近有效总结。有已经读到的同日结果且连接中断时保留其时间并标不可用。 |
| `GET /days/{date}/assets/{asset_key}` | 读取同一个总结或所选日指定 `summary_run_id` 的该资产详情。返回第 3.2 节结果及来源链接。明确提供所用输入版本，客户端可以验证本次读取和既有结论是否一致。 |
| `GET /days/{date}/assets/{asset_key}/board-standard` | 仅分类资产。返回适用参照版本及代码、当日有效代码与增减、当日标准集（若已生成）和逐项 Tushare 结果。Raw 返回用于复核和确认的 `review_version` 及可确认状态，Silver 展示结果。 |
| `POST /days/{date}/assets/{asset_key}/board-recheck` | 仅东方财富板块分类 Raw 的概念名单。输入 `review_version`，失败项重试时加 `retry_run_id`。提交对当前差异的源端复核，返回 `run_id/status`。服务端从版本记录推导代码差集。 |
| `POST /days/{date}/assets/{asset_key}/board-confirm` | 仅东方财富板块分类 Raw 的概念名单。输入 `review_version`，按该版人工确认差异并保存标准。存在已证实的本地缺码或参照变更时拒绝。返回 `run_id/status`。 |
| `GET /runs/{run_id}` | 只读取东方财富概念板块复核、标准集确认这两类任务，返回进度和结果。 |

`POST` 成功受理返回 202。版本变更、存在已证实缺码或标准集不可保存用 409 与具体 `code/message`，非法范围或日期用 422，未知资产或任务用 404，操作权限不足走已有 403。DG 连接失败时查询显示不可用，提交返回 503。日期与列表读取沿用已有数据中心请求层。源端复核展示每个请求项的结果。

页面保留 `selectedDate`、`updateFilter`、`completenessFilter`、`page`。日期选择重新读取所选日，切换时舍弃晚回的旧请求。明细在该日结果内按两列筛选，组合后显示匹配数。点击任一齐备数字时保留日期、设对应齐备筛选、重置更新筛选为「全部」、页码为 1、定位明细标题。汇总一直显示当日主行数。东方财富概念板块行使用完整名称，与其它行左对齐，继承对应分类资产的层与频度。附属行只在相符筛选且其父资产已进入结果时展示，详情仍可见所属各类别。明细的状态原因和详情的范围、例外、样例均读接口，空字段显示「未记录」。详情链接使用固定本地 DG 地址。缺本日记录显示「未生成」，本地 DG 不可用时可继续注明已读到的同日总结时间。

## 5. 生产 Check 的实现清单

已有生产 Check 的读取、判定和阻断规则维持现状。新增下游审计优先复用上游当天齐备、下游当天交付和任务成功的记录。已确认须比代码或行数的资产，只在当次生产已有统计或已读日内数据上比较。新增审计禁止重新打开行情或指标文件、重算、跨日扫描或为日报单独重跑重 Check。现有证据不足时显示「待确认」。

覆盖结果附在现有 Check 的元数据中，供数据审计汇总和页面读取。每个结果带 `scope/version`、实际运行的规则、覆盖计数及身份引用。上游未就绪、参照未确认或身份无法对应时，该项审计记待确认。原 Check 的通过条件及下游生产就绪条件照旧。新增覆盖发现差异时只记录审计结论，已明确批准的阻断只有本节列出的本机 ClickHouse 板块日线技术指标的真实键差异，以及主要指数周月 Silver 写入前的截至日和覆盖校验。依赖就绪后使用对应生产调度只补查该日、该版产出。

先用生产调度已有的依赖检查。如果目标尚未产出，依赖成功后走原生产 job，检查随该次产出执行。如果目标已产出、相应覆盖字段为待确认，则由该资产生产传感器在既有业务日期窗口比较当天目标版本、最新依赖证据和已有覆盖结论。依赖可用时提交当天、该资产的检查选择，使用仅选现有 Check 的方式，运行参数显式给分区和目标版本。资金流依赖的接线使用 [moneyflow_update_selection.py](../../orchestrator/src/orchestrator/defs/sensors/moneyflow_update_selection.py)，分类及参照依赖使用 [dc_board_silver_sensor.py](../../orchestrator/src/orchestrator/defs/sensors/dc_board_silver_sensor.py) 的生产就绪检查与分类 Check 完成记录。相同目标、输入、规则已有完成覆盖结果或已排队就跳过。指标和年度文件的新增审计只接受已有生产统计或同一次生产已经读取的单日数据。页面不会提交补查。

东方财富个股资金流向和股票日线神奇九转复用原生产传感器的最新适用交易日。日线晚到时，传感器在没有常规更新请求的轮次核对这一天的发布和 Check 记录，最多提交一个原 Check，按目标产出和日线版本去重。补查沿用同日键列预算，日报按原生 Check 指向的同版产出读取结果。

### 5.1 复用现有 Check 或交付

`evidence_resolver` 按[方案 §4.1 全部 130 项](dagster-daily-data-audit-wealth-data-center-plan-v1.md#41-优先用现有-check-或发布证据130-个)和[逐资产 §5.1](dagster-daily-data-audit-rules-review-v1.md#51-原-105-项复用候选)读取检查字段。各组证据的适用范围如下。

| 资产或组 | 可直接读的证据和条件 |
|---|---|
| 股票日线、股票复权因子 | Raw 日线按当次适用股票基础信息，Silver 日线用已核验的历史生命周期及同日停牌事实。股票复权因子复用 `silver_adj_factor_lifecycle_coverage_check` 的同日、Raw、Silver、股票生命周期和对账证据。所有当天上市的 A 股含全天停牌均应有股票复权因子，源端真实的已退市股票记录仍可保留。2026-10-28 以前缺同等覆盖证据时记待确认。 |
| ETF 日线行情 Raw/Silver、基金复权因子 Raw、ETF 复权因子 Silver | 取当次绑定的 `silver_etf_basic`，按当天已上市的沪深 ETF 代码和日期。分别读取 `silver_etf_daily_basic_coverage_check` 或 `silver_etf_adj_factor_basic_coverage_check`。Raw 以已执行覆盖规则的应有代码数减 Raw 命中数核缺码。Silver 还须同版 Raw 转换对账。ETF 日线覆盖告警仍为非阻断，业务更新另判。复用基金复权因子/ETF 复权因子检查时，同步采用现有已批准清算例外及其事实版本，缺事实读取证据时按待确认。实现参考 [现行检查](../../orchestrator/src/orchestrator/defs/checks/etf_daily_checks.py#L604)。ETF 日线与基金复权因子 Raw 仅核沪深上市 ETF 范围。在获准的单日补核中按同一名单仅读所选日的键列。 |
| ETF 基础信息及分钟行情 | 基础信息按输入输出快照版本对账。ETF Raw 五频绑定当次冻结 ETF 范围及已完成的代码、唯一键、时点差异检查，保留合同告警。ETF Silver 保留同版 Raw 双向对账，齐备结论仅继承已确认的范围。 |
| 上交所交易日历 | Raw 复用已发布区间自然日逐日且唯一（含休市日）的结果。Silver 对同版 Raw 双向核日期、开休市、上一交易日。 |
| 指数基础信息 Raw、Silver | 复用 `index_basic_update_job` 各层实际日更和该次正式 Check。Silver 候选在发布前完成现有同版转换对账，属于生产补证据组中的一个已具备实现方向的条目。按当日逐层判定，旧快照重跑 Check 不代表当日已更新。 |
| 股票基础信息 Raw、定期快照、主要指数量化结构 | 股票基础信息用当日成功 Check 和当日与上一交易日的同口径发布计数（`L/D/P/G` 全状态），净增减绝对值 ≤20 条通过，参照缺失或超过 20 条待确认。固定事实只复用有效快照，旧版缺证据时保留原因。主要指数量化结构取所选日完成 Check，允许无事件。 |
| 其他日、周月或分钟转换资产 | 依各资产绑定该日实际来源，已针对不同范围完成对账的 Check 不能互换。主要指数分钟线与通用指数分钟线不可交叉证明。七类资金流向 Silver 只基于各自同版 Raw 及正式映射。东方财富板块行情复用已有分类差集及合法缺报证据。已有逐键 Check 仍按原合同执行。 |
| 东方财富板块成分 Raw、Silver | 读取 `raw_tushare_dc_member_core_check`、`silver_dc_member_core_check` 各自当日且同版结果。通过时显示「已确认齐备」，详情写「现有生产 Check 通过」。检查失败按有效证据判断是否确实有缺口。没有同版结果为待确认。此资产不参加分类标准集、历史比例比较、额外成分对账和独立任务。 |


#### 股票日线前复权 Gold

日报用所选交易日 `D` 的 `silver_stock_daily` 正式产出关联的现有阻断 Check。按[目录的检查名单](../../orchestrator/src/orchestrator/defs/catalog/lake_assets.py#L634)全部通过后，通过[正式路径](../../orchestrator/src/orchestrator/defs/paths.py#L680)确认同日 `gold_stock_daily_qfq` 文件存在。再读该日 Gold 产出关联的已有 DG 任务终态。日线 Check 通过、同日 Gold 文件存在且该日任务成功，日报显示「已确认齐备」。任一证据欠缺则显示「待确认」并写明原因。更新列继续按现有发布记录判断。

在 `daily_data_audit/jobs.py` 随已有批量取证读取同日日线 Check。生成或刷新该行时最多确认一次 Gold 文件是否存在。`summary.py` 合并日线 Check、Gold 文件存在和该次任务成功三个证据。原生产 Check、写入、下游就绪判断和调度沿用原流程，生产增量读写为零。日报只查当天一个文件的存在，新增 Parquet 内容读取、源请求和文件写入均为零，重跑相同。沿用现有按版本读取接口，有证据才填写正式版本，文件存在结论无需新增版本记录。

日报已接入任务终态。正式 DG 的 2026-11-19 样本中，股票日线 Silver 的 6 条阻断 Check 均通过，Gold 文件存在，且发布所对应的 Gold 任务已成功。隔离验收覆盖文件存在但当次任务失败时齐备仍为「待确认」。


#### 股票分钟前复权 Gold

适用 `gold_stk_mins_qfq_{1,5,15,30,60,90,120}m`。先复用所选交易日 `D` 实际来源频度的股票分钟行情 Silver 齐备结论，频度用[现行输入合同](../../orchestrator/src/orchestrator/defs/run_contracts/cn_a_derived_minute_bars.py#L11)，例如 15 分钟用 5 分钟 Silver。再读取同日、同频 Gold 已有物化中本次写入文件数、当日替换行数和该次任务终态。实际交付和任务成功均确认后，日报判「已确认齐备」。证据欠缺保持「待确认」。

股票分钟前复权文件按频度、股票和年度存放，日报以[生产已经写完后留下的交付记录](../../orchestrator/src/orchestrator/defs/assets/stk_mins.py)确认新日期的输出。复用日报批量读取到的物化记录，日线和分钟前复权的同日任务终态至多合并查询这 8 项对应的运行。现有生产写入记录实际输入身份及交付批次，日报只读记录，新增年度文件内容读取为零。生产 Check 沿用各自原规则。

2026-11-23 的 run `ee48e412` 在 120 分钟文件发布完成后，`MaterializeResult` 拒绝了 `goldenshare/audit_source_file_version` 的 `tuple`。1、5、15、30、60 分钟共用一处元数据出口，90、120 分钟共用另一处，两处都直接输出内部文件属性元组。按本机 Dagster 1.13.26 的 `RawMetadataValue`，两处均在构造物化元数据时用 `list` 保留设备号、inode、文件字节数及两个纳秒时间戳的顺序和数值，缺失值仍为 `None`。日报对同一数组做紧凑 JSON 比对，字段名、上游版本比较、资产定义、文件路径、年度文件写入、阻塞检查和任务选择沿用原实现。参见 [Dagster 物化结果接口](https://docs.dagster.io/api/dagster/assets#dagster.MaterializeResult)。

隔离验收使用临时 Dagster instance 和现有七频资产，只替换文件写入函数，两条路径分别使用实际类型的文件版本与缺失版本，读回逐资产物化事件并核对五个整数和 `None`。修复前有版本的样本应因类型校验失败。复用现有日报测试验证同版证据与上游换版的结果。每个资产只增加一次五元素复制，首次运行、重试和验收都新增零次正式文件读取、源请求和数据库访问。正式恢复另行核对失败及未执行的步骤、实际输入和原发布凭证。同一运行组中已提升且仍符合现有校验的文件由原发布实现复用，凭证或输入有冲突时沿用原拒绝规则。

2026-11-19 已有 DG 任务日志显示，1、60、120 分钟 Gold 前复权各发布 5,573 个文件。前复权生产步骤分别耗时 221.46、55.10、49.46 秒，现有阻断 Check 步骤分别耗时 152.53、18.36、16.29 秒。原 Check 回读 Silver、复权因子及目标年度文件。日报只复用交付和运行结论。 [现有 Check 的读取](../../orchestrator/src/orchestrator/defs/checks/stk_mins_checks.py#L1239)

### 5.2 生产时补证据的 33 项

| 资产键或频度组 | 改动点、应有集合、结果 |
|---|---|
| `ch_dc_daily_technical` | [ch_dc_daily_technical_core_check](../../orchestrator/src/orchestrator/defs/checks/dc_daily_technical_serving_checks.py#L141) 对已读回的同日 Gold 和本机 ClickHouse 的 `(ts_code, trade_date, category)` 双向差集。产出记录本次读取的 Gold 文件身份，Check 至多读一条本分区的最新发布记录，与当次读取的 Gold 文件身份相符时才用新增差集阻断。数量相同且一缺一多仍失败。缺新增证据只记待确认。新增 ClickHouse 查询和行情文件内容读取均为零。 |
| `silver_index_weekly`、`silver_index_monthly` | 第三阶段第一批，按 [§5.3](#53-第三阶段第一批主要指数周线月线-silver) 实现。在现有文件合同 Check 内，正式提升前从已生成的当期数据核对固定名单中截至目标交易日已上市的指数，每只恰好一行且实际 `trade_date` 等于目标交易日。原 Check 阻断保留。周线 Raw 期末交付，月线 Raw 次月首个交易日交付上月期末。两项 Raw 复用现有结果，北证 50 可合法空的规则仅适用于 Raw。 |
| `silver_index_basic` | [index_basic_checks.py](../../orchestrator/src/orchestrator/defs/checks/index_basic_checks.py) 复用发布前的同次源与候选对账和目前的生命周期 Check，核候选实际保留指数、终止日期和适用交易日。更新 job/sensor 由现有指数基础信息方案管理，本任务消费结果。 |
| `silver_stock_basic`、`silver_namechange`、`silver_stock_identity_map`、`silver_stock_lifecycle` | 分别在 [stock_basic_checks.py](../../orchestrator/src/orchestrator/defs/checks/stock_basic_checks.py)、[namechange_checks.py](../../orchestrator/src/orchestrator/defs/checks/namechange_checks.py)、[stock_identity_map_checks.py](../../orchestrator/src/orchestrator/defs/checks/stock_identity_map_checks.py)、[stock_lifecycle_checks.py](../../orchestrator/src/orchestrator/defs/checks/stock_lifecycle_checks.py)。期望分别是当前上市人民币股 `ts_code`，同次曾用名有效事件与合法开区间，源代码自映射与获准历史映射的有效边界，生命周期 `ts_code/上市日/退市日/状态`。用生产已算的投影和 Check 现有键/关键字段做双向差异，附该版输入。一个有效快照复用一次结果。上游范围待确认时只证明同版转换。 |
| `raw_tushare_moneyflow`、`raw_tushare_moneyflow_dc` | 复用 [moneyflow_daily.py](../../orchestrator/src/orchestrator/defs/checks/moneyflow_daily.py#L38) 的当日键列。普通个股取有效生命周期中的沪深京上市 A 股，含上市首日及全天停牌。东方财富个股以已核验当日股票日线取上市且有成交的沪深京 A 股，全天停牌和 B 股不计入应有名单。只核约定范围的缺码。日线晚到只执行该日覆盖 Check。 |
| `raw_tushare_moneyflow_cnt_ths`、`raw_tushare_moneyflow_ind_ths`、`raw_tushare_moneyflow_ind_dc` | 概念在 [moneyflow_daily.py](../../orchestrator/src/orchestrator/defs/checks/moneyflow_daily.py) 取已确认的 386 项基础名单，变动按代码列出并待人工确认后更新名录。另 4 个长期未发布的候选仍是待核事项。行业在 [moneyflow_ind_ths.py](../../orchestrator/src/orchestrator/defs/checks/moneyflow_ind_ths.py) 对 90 个已批准 `881` 行业名单逐码核对，后续采用确认生效的版本。东方财富板块资金流向按当日生效标准集分行业、概念、地域核板块代码，名称差异仅展示。缺当日概念标准时该项待确认，标准集生效后只检查当天。 |
| `raw_tushare_stk_nineturn` | [raw_tushare_stk_nineturn_content_integrity_check](../../orchestrator/src/orchestrator/defs/checks/stk_nineturn_checks.py#L198)，同日已核验股票日线代码减去 `freq=daily` 的九转代码。全天停牌无日线不算缺，盘中停牌但有日线应有记录，空信号也算交付。优先取现行检查已读的列，发布证据绑定日线和九转。 |
| `raw_stk_mins_{1,5,15,30,60}m` | [stk_mins_checks.py](../../orchestrator/src/orchestrator/defs/checks/stk_mins_checks.py#L3070) 的现有同频 Raw Check，复用生产者同日有效名单、最终全日停牌事实与当次统计。应有集合和实有统计都剔除全天停牌代码，截止 15:00 计数，临时停牌按完整根数，零成交行计入。比较代码集合和汇总根数（每个应有股票分别 241、49、17、9、5 根）。保留原始交付和原写前覆盖。盘后采用当批交付结果独立记录，不能冲抵常规缺根。 |
| `silver_stk_mins_{1,5,15,30,60}m` | [stk_mins_checks.py](../../orchestrator/src/orchestrator/defs/checks/stk_mins_checks.py#L2786) 当日引用覆盖读取中，先等同频 Raw、需要时同日 1m Raw、日线和应有停牌及映射证据。按正式 Silver 的标准化、去重、全天停牌与盘后剔除、允许的历史冻结及粗频合成核代码与总行数。粗频只有该股同频当日记录过滤后全空，且 1m 整日有效时做整日合成。Silver 全天停牌和盘后为零根。参考 [现行分钟转换](../../orchestrator/src/orchestrator/defs/assets/stk_mins.py#L1684)。 |
| `gold_stk_mins_qfq_macd_kdj_state_{1,5,15,30,60,90,120}m` | 接 [现有状态 Check](../../orchestrator/src/orchestrator/defs/checks/stk_mins_qfq_macd_kdj_checks.py#L417)。以实际前序有效状态应承接股票 ∪ 当天有指标股票为代码集，核每只一行、总数匹配。全天停牌沿用前序状态。首次初始化或历史修复取该次获准范围。复用生产已有前序与当日统计。 |
| `raw_tushare_dc_index`、`silver_dc_index` | 接 [Raw 分类 Check](../../orchestrator/src/orchestrator/defs/checks/dc_board_checks.py#L269) 和 [Silver 分类 Check](../../orchestrator/src/orchestrator/defs/checks/dc_board_silver_checks.py#L262)。行业、地域、概念分别按第 6 节核对。Silver 另核按同版 Raw 正式转换后的代码关系。 |

股票分钟前复权 Gold 按第 5.1 节复用当日上游齐备和交付。分钟前复权九转及 MACD/KDJ 指标七频沿用各自的复用规则，代码和根数来自已读的日内结果。一个前复权 K 线对应一行指标。频度依赖按 [前复权输入合同](../../orchestrator/src/orchestrator/defs/run_contracts/cn_a_derived_minute_bars.py) 和生产实际来源，不能将输出 15m、120m 误当读相同频度的 Silver。指标缺少代码统计时，只从现有读取已取得的结果中生成，证据仍缺时保留「待确认」。比如 10 只状态已存在，一只全天停牌，其他九只各 5 根 60m，指标 45 行，递推状态 10 行。已有原 Check 的质控仍依各自合同。

MACD/KDJ 使用前复权写入时已确认的年度文件身份和计算时已取得的当日输入文件身份核对版本。事件只保存身份列表的摘要。代码和行数从现有当日工作表及文件写入结果汇总，上一交易日状态沿用计算时已读的状态表。新增读取范围为零个年度文件，重跑和日报读回沿同一边界。

### 5.3 第三阶段第一批主要指数周线、月线 Silver

**已实现并通过隔离验收。** 本批只接 `silver_index_weekly`、`silver_index_monthly` 的文件合同 Check 和对应的两行日报。复用现有生产 job、原生 Check、每日汇总和同版结果查询。Raw 取数、指数基础信息日更、历史初始化以及现有调度设置沿用原规则。本批没有新增配置项、独立审计任务或页面接口。正式环境尚未运行新增检查。

#### 写入前核对

1. [写入入口](../../orchestrator/src/orchestrator/defs/io/index_period_writer.py#L491) 已算出当期第一个交易日 `first`、最后一个交易日 `last`、实际目标交易日 `as_of` 和应有代码 `active`。日更及按日补跑的 `D = config.trade_date`。现有期末正式覆盖和已结束周期修复的 `D = last`，即该批行情对应的最后一个交易日。周分区标的是本周最后一个交易日，月分区标的是年月，`D` 取该次要交付的业务交易日。例如 11 月 19 日的周线日更，分区为 `2026-11-20`，目标仍是 `2026-11-19`。次月覆盖上月月线时，发布时点在次月，业务日仍是上月最后一个交易日。
2. 应有代码直接使用 `active`。它由现有固定 11 个主要指数名单与本次读取的指数基础信息 Silver 得出，只取 `list_date <= D` 的指数，上市首日纳入。已上市的北证 50 也要有 Silver 行。日线合成、正式 Raw 覆盖和保留已验收期末 Silver 的来源选择照旧。Check 不调整这些来源，也不修改行情的 `trade_date`。
3. [候选写入](../../orchestrator/src/orchestrator/defs/io/index_period_writer.py#L231) 把 `first`、`D` 和 `active` 传给原文件合同 Check。原有 Schema、行数和增量 `index_period_silver_delta` 的分区检查继续执行。新增对账沿用内存中 `index_period_merged` 已有的 `period_start_date = first` 过滤，只核合并后实际会保留的当期 `ts_code` 和 `trade_date`，并复用该次统计作为当期行数。先做代码差集，再核每个应有代码恰好一行、每行 `trade_date = D`。日期差异记录实际日期，早一天和晚一天都报错。期望数是 `len(active)`，实际数是合并后的当期总行数。这样旧文件里仍保留的当期多余代码也会被算进差集。
4. 缺少、多出、重复和错日期的计数加入现有 `IndexPeriodFileCheck.failure_counts`，由原 `passed` 判定统一阻断。新旧检查都通过才调用 `promote_index_period_file` 提升正式文件。差异走现有 `IndexPeriodContractError` 和失败 Check 路径，记录目标日及差异，正式文件保持原版。上游未交付继续走原生产依赖，补齐后由原 job 按原分区和目标日重跑。检查通过但版本证据欠缺时，审计显示「待确认」，生产继续按原条件判断。历史初始化调用共享写入入口时不传本批目标日和名单，历史逻辑照旧。

例如 11 月 20 日应有 11 个指数，候选有 11 行，但其中某只的 `trade_date` 是 11 月 19 日。Check 要报出该代码、目标日 20 日和实际日期 19 日，并拦截候选。这是验收反例。已有 11 月 20 日发布记录作为样本，见 [§10](#10-第一阶段收尾)。

#### Check 与当次产出、实际输入的关联

在 [资产返回结果](../../orchestrator/src/orchestrator/defs/assets/index_period.py#L199) 中继续以一次 `MaterializeResult` 返回正式发布和它的文件合同 Check。周线用 `silver_index_weekly_file_contract_check`，月线用 `silver_index_monthly_file_contract_check`。改动落在周期写入、[Check 结果构造](../../orchestrator/src/orchestrator/defs/checks/index_period_checks.py#L186)和资产返回处。沿用 `build_materialization_metadata`、`build_check_metadata` 写已有事件。以下为本批拟记录的字段。

| 记录 | 内容和取值位置 |
|---|---|
| 正式文件版本 | `os.replace` 成功后，用现有 [file_version](../../orchestrator/src/orchestrator/defs/io/stock_period_raw.py#L225) 读正式文件身份，记到物化的 `goldenshare/period_file_version`。在 Check 内以相同的紧凑 JSON 字符串保存为 `version.target_version`，格式沿用 [`_target_version`](../../orchestrator/src/orchestrator/defs/daily_data_audit/summary.py#L80)。共享文件重新发布时生成新身份。DG 原生的物化事件编号和 run ID 用于查找 Check 与产出的关系。 |
| 适用范围和规则 | 物化和 Check 同时记录 `goldenshare/index_period_coverage`。两者共用一次生成的 `scope` 和 `version`。`scope` 沿用 §3.2，业务日和截至日为 `D`，分区取当前 `partition_key`，频度用日报现有的「周线」或「月线」，`coverage_scope = dataset`。`version.rule_version = index_period_silver_current_coverage_v1`，只标记本次齐备核对口径，Parquet 数据合同不变。 |
| 实际输入 | 同一 `version.inputs` 按下表记录，用 §3.2 的 `asset_key`、`scope`、`target_version` 三个字段。文件在实际读取前后各取一次同格式身份，保持一致才作为已关联输入。输入列表按资产键、分区排序，无分区按空串排序。取不到身份时留空并记录原因，不取后来的发布替代。 |
| 核对结果 | Check 的 `index_period_coverage` 另带 `passed`、`expected_count`、`actual_count`、`missing_count`、`extra_count`、`duplicate_count`、`wrong_date_count` 和 `samples`。缺多按代码计，重复计超过每代码一行的行数，错日期按行计。样本记录代码和具体差异，日期错误附实际日期，沿用现有当期 Check 的样本上限。写前失败的 Check 保存本次候选差异，`version.target_version` 为空。 |

| 本次实际读取的输入 | 记录范围 |
|---|---|
| 固定主要指数名单 `major_indices.cn_a.csv` | `asset_key` 记文件名，使用本次已解析的固定代码，排序后取紧凑 UTF-8 JSON 的 SHA-256。 |
| 上交所交易日历 Silver、指数基础信息 Silver | 日历记录读取的自然周或自然月起止日期，基础信息记录本次用其上市日期判断的目标业务日 `D`。两项分别记录读取的文件身份。 |
| 指数日线 Silver | 只有触发合成的指数才走这条来源。对 [合成函数](../../orchestrator/src/orchestrator/defs/io/index_period_writer.py#L388) 实际读取的每个交易日记录该日分区和文件身份，每日一条。不从最新日线发布倒推。 |
| 周线或月线 Raw | 有指数采用正式 Raw 时，记录实际读取的同频 Raw 文件身份、原分区和对应期末交易日。 |
| 同频已有 Silver | 用于当期接续判断或保留该期行时，记录替换前实际读取的文件身份和对应周期。 |

#### 日报复用和验收

- [日报目录](../../orchestrator/src/orchestrator/defs/daily_data_audit/registry.py#L117) 按交易日 `D` 找周或月分区。按正式物化记录的 `trade_date = D` 选截至该日的最新发布。即使 21 日凌晨才发布 20 日行情，仍归 20 日，并保留 21 日的实际发布时间。对这两项，已成功查询却没有目标日发布，按次日零点分「尚未到期」和「超期未更新」。无法查询时更新状态为「无法确认」，与齐备分开判。
- [`load_evidence`](../../orchestrator/src/orchestrator/defs/daily_data_audit/evidence.py#L182) 在已有的批量 Check 查询中，对这两项取同资产、分区、Check 名、物化事件编号且 Check 的执行 run 等于物化 run 的记录。只给这两项加同一生产 run 的限制。这能避免一次失败尝试或仅跑 Check 的记录被当成已发布版本的核验。其他资产的补查规则照旧。
- [`summary.py`](../../orchestrator/src/orchestrator/defs/daily_data_audit/summary.py#L629) 比对物化和 Check 的两个 `index_period_coverage`。`scope` 必须与所选日的资产、分区和实际截至日一致。物化 `period_file_version` 与两份 `version.target_version` 一致，两个实际输入列表一致且每个输入版本非空，两份规则版本均为本节版本。文件合同与逐代码截至日检查都通过后，才记为「已确认齐备」。计数、Check 时间及证据写入现有日报行，`version` 交给现有 `get_completeness` 按实际使用版本比对，前端照常读取。已有发布而缺同版覆盖字段为「待确认」，显示缺少该版本的齐备证据。写前失败的差异留在该次 DG 运行，本次没有正式产出，不能写到上一个正式版本上。重发同日新版后必须用新版的 Check 才能继承绿灯。历史产出继续按 §3.2 使用已留存证据，日报不扫行情文件或历史记录补证据。
- **开销。** 每项 Check 核一个目标周期，正常产出最多 11 个应有代码。复用当期增量和合并候选已有统计，新增 Parquet 内容读取、Tushare 请求和文件写入均为 0。对原生产已打开的文件各读两次身份，提升后读一次正式目标身份。按最多 7 个周内日期或 31 个月内日期，再加日历、基础信息、Raw、原 Silver 四个文件计算，每项上界分别是 `2 × (7 + 4) + 1 = 23`、`2 × (31 + 4) + 1 = 71` 次文件身份调用。未打开的文件按实际范围扣除。原 job 重跑只核同一目标周期，预算相同。日报继续使用原有两类有界批量读取，新增业务文件读取为 0。
- **编码后验收。** 扩展 [写入测试](../../orchestrator/tests/test_index_period_writer.py)、[原生 Check 测试](../../orchestrator/tests/test_index_period_checks.py) 和 [日报证据测试](../../orchestrator/tests/test_daily_data_audit_evidence.py)。两种频度各验证一个期中日更，覆盖未上市合法不计、北证 50 已上市时必须有、代码等量一缺一多、重复、截至日偏早或偏晚、原候选失败后同目标日重跑、期末 Raw 覆盖和原 Silver 保留。用隔离的正式 asset job 回读物化与 Check，验证同一次发布可读、同日换版的旧 Check 被拒绝、错误生产 run 不误配。验证输入身份缺失或历史发布缺新字段时，原生产通过条件不受影响，日报仍可显示已更新、齐备待确认。保留 §10 的正式只读样本作为日期、分区和事件关联的参照，新增行为先以隔离样本验收。

#### 首批验收记录

- 隔离 DG 中，周线、月线均通过原生生产任务、关联 Check、日报生成与同版结果查询。日期错误不提升候选，也不覆盖上一次发布的 Check 证据。新增版本缺输入证据时，日报显示已更新、齐备待确认。历史发布仅有旧文件合同 Check 时同样保持待确认。
- 对 2026-11-20 的正式 Lake 只读复核，按固定名单和上市日各应有 11 个指数，周线、月线当期均为 11 行，无缺码、多码、重复或日期差异。这次读取只验证样本本身。新增 Check 和日报读取仍以隔离运行结果为验收依据。
- 隔离样本取一周 5 个、一个月 23 个日线文件。周线 17 次文件身份调用、月线 53 次。文件身份调用、当期 SQL 投影、Python 键比较三个实测步骤合计约 1.4 毫秒和 2.1 毫秒。Python 键比较的增量峰值约 8.1 KiB 和 2.8 KiB，为 `tracemalloc` 观测值，不含 DuckDB 或全 job。另从期中日更的原生事件读回扩展字段，周线 7 条输入引用时，发布和 Check 新增 JSON 分别为 1,593 和 1,633 字节，月线 4 条输入引用时分别为 1,113 和 1,153 字节。字节数按新增字段的紧凑 UTF-8 JSON 计算，不含 DG 存储外层。此处均为隔离样本开销。
- 相关隔离回归 102 项通过。扩展回归中，指数周期传感器的 10 个失败项在开发前提交 `582b7f38a` 上全部复现。传感器测试用例和调度代码保持原样。
- 使用正式 DG 的 2026-11-20 已有事件只读复算 187 行日报。首批两项均为「已更新、齐备待确认」，原因是历史发布没有新增 Check 字段。指数基础信息 Silver 的既有同版 Check 可以直接复用。本机 ClickHouse 板块日线技术指标的样本发布仍只有源路径，原有对账方案继续按 §5.2。股票日线前复权 Gold 已改用 §5.1 的简化口径。第三阶段其他改动仍按 §5.2 的逐资产范围实施。

### 5.4 第三阶段其余批次的实现与验收

第 5.2 节 33 项中，30 项已有生产检查接线或可直接复用的现有证据。其中主要指数周线、月线 Silver 是第一批，指数基础信息 Silver 直接复用现有检查。东方财富板块分类 Raw、Silver 和东方财富板块资金流向 Raw 共三项依赖第 6 节的每日标准集，在第四阶段联验。在标准集生效前，这三项依各自已有证据显示，覆盖不足时保留「待确认」。

| 范围 | 代码和验收口径 | 读取边界 |
|---|---|---|
| 本机 ClickHouse 板块日线技术指标 | [现有核心 Check](../../orchestrator/src/orchestrator/defs/checks/dc_daily_technical_serving_checks.py) 比较当次读取的键。当前 Gold 文件与本次写入来源一致时，同量一缺一多会被拦截。更换 Gold 文件后旧交付记录只可使用原 Check 口径。 | 复用该日两个现有结果。新增一条有界的 DG 发布记录读取，ClickHouse 和 Parquet 内容查询次数照旧。 |
| 指数与股票相关 Silver 快照 | [快照对账](../../orchestrator/src/orchestrator/defs/checks/daily_audit_coverage.py) 使用生产已经算出的投影和本版输出；检查与目标发布关联。股票基础信息 Raw 比较上一交易日全状态数量，净增减 20 条可通过，21 条待确认。上游覆盖未确认时，Silver 只显示转换一致。 | 每次仅对一个输出快照的关键字段检查；日报追溯一份上一交易日的股票基础信息 Raw 记录。 |
| 普通个股、东方财富个股、同花顺行业及概念资金流向 Raw，股票日线神奇九转 Raw | [资金流向覆盖](../../orchestrator/src/orchestrator/defs/checks/moneyflow_daily.py) 和[日线九转内容检查](../../orchestrator/src/orchestrator/defs/checks/stk_nineturn_checks.py) 在原查询统计代码。同花顺使用 11 月 19 日已核对的 386 个概念和 90 个行业作为首份生效名单，概念变化待人工确认。日线晚到时仅补同日、同版本的现有 Check。 | 复用单日目标的键列。读取适用的小名单、生命周期投影或已核验日线键列。补查不触发重写或源请求。 |
| 股票分钟线 Raw、Silver 五频 | [生产与检查](../../orchestrator/src/orchestrator/defs/checks/stk_mins_checks.py) 核常规时段应有股票代码和总根数。Raw 常规统计剔除全天停牌股票及盘后记录，盘后独立记录。Silver 绑定本次使用的 Raw、日线和参照文件，日报先确认上游。历史冻结范围仍按适用证据判断。 | Raw 复用 Prod 批内分组。Silver 复用 Check 已访问的目标及当日股票日线。新增证据不扫历史，不逐根核对。 |
| 股票日线前复权 Gold、股票分钟前复权 Gold、MACD/KDJ 指标和状态 | [日报](../../orchestrator/src/orchestrator/defs/daily_data_audit/summary.py) 和[现有生产统计](../../orchestrator/src/orchestrator/defs/stk_mins_qfq_macd_kdj.py) 复用当次运行、交付和工作表计数。分钟按实际输入频度绑定版本。递推状态纳入已有状态但当天无行情的股票。 | 前复权日线确认一个文件存在；分钟前复权、指标和状态不增加年度文件读取。首次、重试和读回均沿同日范围。 |

正式 DG 的 2026-11-19 已有记录可只读复算 187 行，股票日线前复权 Gold 为「已更新、已确认齐备」。历史周月线和分钟线记录缺本阶段新增证据，齐备仍待确认。另投影同日 60 分钟 Raw、Silver、股票日线和最终停牌四个文件，常规时段两层均为 5,573 只、27,865 根，股票代码缺口为零。投影样本约 0.235 秒，这是一次只读查询的耗时，生产 Check 增量耗时尚待正式运行测量。

隔离回归通过 684 项，包含两组受保护的股票分钟线测试。验证了同量换码、文件存在但任务失败、更新后旧版本证据失效、晚到只选原 Check、全天停牌与盘后不能冲抵缺根、以及停牌股票的前序递推状态保留。DG 定义、文档完整性和变更差异检查均通过。

前述隔离验收使用隔离 DG 和正式实例既有事实。日报刷新优化按第 3.5 节另行处理。

#### 2026-11-22 只读验收

截至北京时间 21:31，正式 DG 中没有第三阶段首批提交之后的新运行记录。核对所选业务日的既有发布和对应 Check，并在内存中核对日报状态。两个样本日均无正式日报。本次执行 DG 任务 0 次，正式 Lake、ClickHouse、DG 记录及调度配置无写入。

| 业务日 | 已有发布及 Check | 日报判定 |
| --- | --- | --- |
| 2026-11-19，主样本 | 第三阶段范围内 29 项有产出，关联的 70 条既有 Check 全部通过。指数基础信息 Silver 当日无发布记录。 | 29 项显示「已更新、齐备待确认」。指数基础信息 Silver 显示「超期未更新、齐备待确认」。 |
| 2026-11-20，对照样本 | 第三阶段范围内 30 项均有产出，关联的 73 条既有 Check 全部通过。 | 指数基础信息 Silver 直接复用当日同版 Check，显示「已更新、已确认齐备」。其余 29 项缺少第三阶段新增的同版证据，显示「已更新、齐备待确认」。 |

2026-11-20 实物抽验中，主要指数周线、月线 Silver 各覆盖 11 个应有指数，全部截至 11 月 20 日。股票 1 分钟、60 分钟 Raw 和 Silver 的常规时段均覆盖 5,572 只应有股票。1 分钟两层各 1,342,852 根（5,572 × 241），60 分钟两层各 27,860 根（5,572 × 5）。两种频度的代码和总根数均匹配，全天停牌及盘后记录不计入常规时段。该日东方财富板块日线技术指标 Gold 和本机 ClickHouse 各 1,081 行，业务键无缺失、多余或重复。

**正式运行验收待完成。** 下一次正常日更结束后，只读核对新版 Check 是否随生产任务产生、能否关联到当次产出和实际输入，以及可以从该次运行确认的新增耗时和内存开销。缺少记录的条目继续待验收。为验收补跑生产任务、Check 或日报任务均不在本次授权内。

**对第四阶段的影响。** 上述待验项不构成第四阶段开发和隔离验收的技术前置条件。第四阶段使用 2026-11-19 的东方财富板块分类基线、本组资产的当日同版结果以及已有日报入口，依第 6 节联验东方财富板块分类 Raw、Silver 和东方财富板块资金流向 Raw。缺少同版结果时，条目先显示「待确认」，待对应 Check 产出后按第 6.1 节刷新。第四阶段正式启用仍需完成该三项的联验并另行获得正式执行授权。

## 6. 东方财富板块分类与人工核查

### 6.1 当日对账与标准集

行业、地域各用生效的人工确认名单，核同类别有效代码差集。确属正常变动时经确认形成新版本。Silver 复用 Raw 确认的标准集，并核对自身与实际使用的 Raw 转换是否一致。分类占位与 Silver 拒绝规则以 [Raw 分类合同](../../orchestrator/src/orchestrator/defs/run_contracts/dc_board.py#L234) 和 [Silver 生产转换](../../orchestrator/src/orchestrator/defs/assets/dc_board_silver.py#L143) 为准。

概念按所选交易日的上一交易日查找确认版本。不存在时记「参照标准集缺失」，当前日齐备待确认，从缺失日恢复。存在时，对比当日 Raw 有效代码与参照。无增减时保存当日副本，有增减时记录代码、名称及存在性，待人工确认。分类父状态按第 3.3 节折叠。同一交易日只保存一份当前有效的概念标准集。已保存记录保留版本及生成时点。本阶段联验依赖当天标准集的东方财富板块资金流向。

在 `dc_index_review.py` 解析 `review_version` 为业务日、当日 Raw 正式产出的发布身份、原参照版本与差集。正常日更使用同版 Raw Check 已记录的分类名单，由现有分类 Check 保存其已读到的类别、代码和名称及所对应的产出版本。缺少这份同版结果时保留「待确认」。使用 `daily_data_audit_board_confirm_job` 保存标准集。现有东方财富板块分类 Raw 传感器在同版分类名单与参照完全匹配且尚无当天标准集时提交保存副本，出现增减时由运营提交确认。同一函数校验当前 Raw 目标和参照，并输出第 3.4 节标准集元数据。Silver 使用标准集时还核其自身和实际 Raw 的关联。读取以当前同版有效记录为准，上一日的原版本仍可追溯。当天日报保存 DG 生成的分类核查信息 `board_review`，Web 读取该信息及同版确认、源端核查结果，不在 Web 比较板块名单。

#### 首份标准集与启用前接续

1. 首份标准集使用已确认的 2026-11-19 东方财富板块分类 Raw 名单，包括行业 496 个、地域 31 个、概念 554 个。该日是唯一的起点，人工确认时无需上一交易日标准集。从 11 月 20 日起按交易日接续到启用日，每日沿用上一交易日参照。名单相同保存每日副本，有增减走原人工确认流程，遇缺失的交易日从该日恢复。
2. 仅在这段启用前接续中，旧 Raw Check 未保存名单时，`dc_index_review.py` 查该日 `raw_tushare_dc_index` 的正式发布及其关联的已通过 Check，再各读取当天的板块分类 Raw（`dc_index`）和板块行情 Raw（`dc_daily`）一个正式文件。只投影 `DC_INDEX_FIELDS`、`DC_DAILY_FIELDS`，先用生产 [源字段规范化函数](../../orchestrator/src/orchestrator/defs/asset_guards/dc_board_source_probe.py#L174) 统一日期等字段，再用 [现有源指纹函数](../../orchestrator/src/orchestrator/defs/run_contracts/dc_board.py#L282) 核对分类发布记录中的 `tushare_source_fingerprint`。一致时从已读入的分类记录排除合同规定的占位行，取类别、代码和名称作为候选名单。缺正式发布、关联 Check 或指纹不一致时保留「待确认」，不生成该日标准集。
3. 仍由现有设计中的 `daily_data_audit_board_confirm_job` 保存，记录该日分类 Raw 发布编号、核对的指纹和适用的参照版本。每次只处理一个交易日，已有有效标准集直接复用。中断后从最早未确认的交易日继续，重试最多重读该日这两个文件。最终验收按日读取 `dc_index_standard` 记录；业务文件写入、源请求和历史生产任务重跑均为零。2026-11-19 和 20 日实测两日各读取 1,081 行分类和 1,081 行行情，重建指纹均与各自分类发布一致。
4. 旧 Check 未记名单且名单有增减时，可对该日显式运行现有日报任务，传 `use_board_history=true`，按第 2 步把核过指纹的候选名单、增减和版本记入日报。财势乾坤沿用同一核查窗口和操作接口。DG 复核和保存时沿用该日历史名单校验，确认仍须匹配核查版本。复核结果到达后的状态刷新复用日报里的同版候选名单，仍只读 DG 记录。普通日更和自动日报使用默认值 `false`。

#### 东方财富板块资金流向 Raw 的 Check

1. `raw_tushare_moneyflow_ind_dc_file_contract_check` 在现有当日文件读取中取类别、代码，用当天已确认标准集分行业、地域、概念核代码覆盖，`行业`、`地域`、`概念` 分别对应分类名单中的 `行业板块`、`地域板块`、`概念板块`。名称变化不参与覆盖判断。Check 记录齐备结论、缺码、目标 Raw 发布及文件版本、标准集版本。标准集尚未就绪时齐备为「待确认」，原生产通过条件照旧。
2. 资金流向 Raw 已按原规则交付且原 Check 已通过、标准集随后就绪时，由 [现有资金流向 Raw 传感器](../../orchestrator/src/orchestrator/defs/sensors/moneyflow_ind_dc_sensor.py#L60) 在原日期窗口内识别缺少当日同版覆盖结果的日期，沿用 [只选原 Check 的提交方式](../../orchestrator/src/orchestrator/defs/sensors/stock_daily_audit_coverage.py#L57)，通过原更新 job 只执行该日的文件合同 Check。以业务日、Raw 正式发布的 run ID 和标准集版本去重。传感器复用原有交付与文件指纹核对，不增加文件内容读取。Check 只读当日一个 Raw 文件及当日标准集记录，数据重写和源请求为零。正常日更已有匹配结果时直接复用。
3. 日报在 `evidence.py` 读取原生 Check 的目标发布关联，允许复用上述只运行 Check 的结果。按业务日、当次 Raw 发布及文件版本、标准集版本匹配，结果尚未到达时保留「待确认」。获准重试时仍只执行该日原 Check。验收读回对应发布、标准集和 Check 记录。标准集确认任务和日报刷新传感器负责下面的状态刷新，资金流向 Raw 传感器负责提交原有 Check。这两条流程各自按既有开关运行。

#### 标准集确认后的状态刷新

下列三项仍按标准集判断。自[第 26 节](#dc-concept-map-lld)起，刷新东方财富板块分类 Silver 时，在同一批查询中另取当日已发布的映射证据，独立核对目录覆盖。只刷新资金流向时不取映射。按[第 27 节](#dc-board-dependent-lld)一并更新受影响下游。

1. `daily_data_audit_board_confirm_job` 成功保存 `dc_index_standard` 后，由现有 `daily_data_audit_summary_refresh_sensor` 读取该成功记录，按记录中的 `business_date` 提交现有 `daily_data_audit_summary_job`。日期取标准集对应的交易日，即使事后确认也是如此。首次刷新固定传入 `changed_asset_keys` 为 `raw_tushare_dc_index`、`silver_dc_index`、`raw_tushare_moneyflow_ind_dc`。刷新请求同时传入确认任务的 run ID 以定位该版标准集，汇总任务据此进入本节限定的齐备状态刷新路径，无需扩展通用下游依赖。如果所选日还没有日报，首份日报生成时一并读取现有标准集和 Check 结果。
2. 汇总任务读取现有同日的发布、Check 和标准集记录。板块分类 Raw 使用本次确认和同版 Raw Check，启用前接续时复用标准集确认记录中已保存的旧 Check 对应发布和指纹，按原规则归并行业、地域、概念状态。板块分类 Silver 复用本版标准集，并沿用可对应到实际 Raw 输入的转换结果。板块资金流向 Raw 使用与当天正式产出和本版标准集都对应的覆盖结果。缺少任何一项必要的同版核对结果时，该条目显示「待确认」，详情记录缺少的证据。
3. 原有 Check 按第 5 节的流程出结果后，同一个刷新传感器识别与该交易日和标准集版本匹配的记录，刷新这三项中受该结果影响的齐备状态和对应下游。如果当前产出的新版 Check 未通过，则按原生记录关联该产出，显示「待确认」并保留失败记录。若板块分类 Raw 的 Check 使标准集暂时无法复用，或使它恢复可复用，同时刷新依赖它的分类 Silver 和板块资金流向 Raw 的齐备状态。初次刷新按业务日和标准集确认 run ID 去重，后续按业务日、同版标准集、Check 运行 ID 和检查项去重。标准集版本使用保存该版的确认 run ID。Dagster 事件编号只用于读回、关联和判断先后。确认与刷新只处理审计记录，业务数据计算及 Check 执行由原流程负责。任务去重使用现有通用 builder，见 [Run Key 清单](dagster-run-key-governance-low-level-design.md#数据审计阶段四运行去重)。
4. `board_summary.py` 在现有当日日报上更新目标条目的齐备状态、原因和相关证据，汇总入口按最终状态更新四项汇总计数。原有更新列及其观察时间继续来自上次日报。按第 3.4 节保存该日新版日报。首轮及后续刷新只读该日、该版本的 DG 记录，业务文件读写和源请求均为零。

### 6.2 Tushare 复核与保存

1. 「核查 Tushare」提交 `daily_data_audit_board_recheck_job`。固定业务日、差异版本，服务端重算新增与减少的代码差集。请求仅限该集合。`dc_index(trade_date=YYYYMMDD, ts_code=code)` 复查分类，必要字段为业务日、板块代码、名称和类别。`dc_member(trade_date=YYYYMMDD, ts_code=code)` 独立核同日成分，结果按板块列出。参考当前 [分类参数](../../../src/foundation/ingestion/request_builders.py#L696)、[成分参数](../../../src/foundation/ingestion/request_builders.py#L962) 和 [DG 板块合同](../../orchestrator/src/orchestrator/defs/run_contracts/dc_board.py)。在 DG 的 [TushareDownloader](../../orchestrator/src/orchestrator/tushare_download/download_api.py) 挂接这两个已有接口的 `BY_OBJECT_POINT` 只读请求规则，沿用当前页大小、合法空响应和返回键校验。参照[指数单对象单日下载](../../orchestrator/src/orchestrator/tushare_download/contracts/index_weekly.py#L46)的调用形态。复核只读取会话响应，无 Prod 对账及文件提升步骤。
2. 点击后显示加载圈、核查范围及「正在核查 Tushare」。以任务终态或本次复核超时解除锁定。期间禁重复请求、查看参照、确认、取消、关闭、Esc 和遮罩关闭。页面只查询结果状态，单次查询暂时失败时继续查询同一运行，仍以原截止时间为准。超时后可重试失败项。提交时拒绝在途重复，防止重新打开时重复打源。
3. 按代码分别保存分类与成分的成功、未返回、失败结果及核查时间。保留原本地差异。合法成分空不等于板块消失。分类有效返回且本地当前版本缺少，记「源端有，本地缺少」和确认缺口。源端成功未返回记「源端本次未返回」，留待人工判断。重新完整核查时使用本次有效结果；本次请求失败时保留同版上次有效证据。选择重试失败项时只请求上次失败的代码和接口，复用其余结果。
4. 保存前由 DG 核对 Raw 版本和参照，并检查该版是否存在源端证实的缺口。前端按同一结果控制确认按钮。通过后保存完整有效分类代码、所用 Raw 及上一期版本、确认人和时间。首次和固定名单变更走已批准的人工确认流程。同一核查窗口在行业或地域名单有增减时显示这些差异，Tushare 复核仍只请求概念板块差异。已证实漏采时，用现有同步入口补齐，再核对新产出。
5. 确认、复核与生产 Check 使用同一个正式队列。提交时复用同一业务日、同一版本的在途操作，开跑时核对当前 Raw 及参照版本。

源端复核完成并确认本地缺口时，现有日报刷新传感器读取 `dc_index_recheck` 和同日既有日报，只刷新对应版本的东方财富板块分类 Raw 齐备状态。此后同版复核解除该缺口时，同一条目恢复按现有参照判定。请求按业务日、核查版本和复核运行 ID 去重，沿用第 6.1 节只读 DG 记录、保留更新状态的刷新方式。

若原同步流程补齐并发布新的板块分类 Raw，刷新传感器按新发布关联的 Check 找到该业务日既有日报，即使当天尚无标准集，也刷新其分类核查信息。页面读新的本地差异，旧源端复核仅适用于旧版。按业务日、Raw 发布运行 ID 和 Check 运行 ID 去重，沿用原日报更新和证据读取。

交互顺序为「列表 → 东方财富概念板块 → 名单核查 → 查看参照或核查 Tushare → 确认并生成标准集」。发现确实漏采时，详情保留源证据和缺码，等待原同步流程补齐后重新核查。

### 6.3 第四阶段隔离验收

| 验收项 | 验收证据 |
|---|---|
| 每日标准集 | 隔离 DG 从历史 Raw 和已通过的同版 Check 生成首份标准集。无增减的下一交易日提交保存副本。历史名单有变时，指定日期的日报读回候选名单，确认必须传入当前核查版本。错指纹、缺上一交易日参照和旧版本均无法保存。 [历史接续及运行测试](../../orchestrator/tests/test_daily_data_audit_dc_index.py) |
| 东方财富概念板块 Tushare 复核 | 下载会话使用替身接口。验证只请求差异概念板块的分类与成分，失败项重试复用其余结果。截止后不发新请求。有源端缺口时拒绝确认。完整复核得到新的有效结果后按该结果判断。 [核查运行测试](../../orchestrator/tests/test_daily_data_audit_dc_index.py) |
| 当日报告三项状态 | 隔离 DG 读回原生发布、确认及 Check。确认后只刷新当天三项的齐备状态并更新计数。资金流向缺同版结果先待确认，Check 补到只刷新该项。同版新版 Check 失败保留失败证据并退回待确认。另验证源端缺口及历史 Raw 补齐后对应页面读回的新版本。 [日报联动测试](../../orchestrator/tests/test_daily_data_audit_evidence.py) |
| 财势乾坤本地页面 | 隔离 API 验证仅在本地开关打开时提供入口，管理员可确认和复核，Silver 只读。页面验收覆盖查看标准集、操作期间锁定、任务结束或到期后解锁、缺口停止确认。 [Web API 测试](../../../tests/web/test_wealth_data_audit_api.py) · [页面测试](../../../wealth/src/pages/data-center/DataAuditPage.test.tsx) |

隔离设置使用临时 DG 实例和临时数据文件。正式启用待完成授权后的单日联验，包括正式标准集保存及读回、实际 Check 证据和耗时，以及经授权的真实 Tushare 复核。隔离验收期间正式 DG 任务、正式数据文件写入和调度启用均为零。

2026-11-23 的隔离回归中，DG 相关测试及运行规范共 352 项通过。最后一次修正后，日报证据和状态联动的 22 项测试重新通过。Web API 16 项、Wealth 前端 1,656 项通过。DG 定义加载和文档完整性检查通过，独立复核未发现阶段四的剩余阻塞。全仓治理另有两项资产登记对账失败和一项指数基础信息测试导入失败，均已用本阶段修改前的提交复现。

## 7. 通用指数分钟线独立审计

执行入口为 `daily_data_audit_index_minute_job`，由本机 DG 的独立进程执行。参数固定为一个资产键、一个业务日、该频度、范围和稳定版本，范围限 Raw 五频及 Silver 七频。先复用已有的同版证据，确需补核时才读该日文件。需要继承上游齐备结论且未取得时，等待上游或记录其缺口，受影响的下游文件不读。财势乾坤页面只通过每日总结和详情查看结果。

| 目标 | 数据访问和键判定 |
|---|---|
| `raw_index_mins_{1,5,15,30,60}m` | 按 [§7.1](#71-取得与当前产出同版的证据) 核当次 Prod 导入实际采用的 `ops.index_series_active(resource='index_mins')` 名单。独立 job 读本地证据，不能到 Prod 重查激活池。已有同版代码覆盖可复用。只访问 [Raw 路径合同](../../orchestrator/src/orchestrator/defs/paths.py#L1088) 的一个日期一个频度文件，投影 `(ts_code, freq, trade_time)`。上海上午从 09:30（含）至 11:30，下午从 13:00 加一个频度至 15:00，按 (120/F + 1 + 120/F) 生成预期点。每频每代码应有 241、49、17、9、5 个键，核缺、多、重复。历史 15、30、60m 只有绑定到获准源全空证据的日期/频度才能用相应历史例外。 |
| `silver_index_mins_{1,5,15,30,60}m` | 应有对象继承本次实际同频 Raw 的批准范围。在需要补核时只读同日目标及实际来源，以正式标准化后业务键做双向差异及重复检测。已获准的历史源全空替代使用同日实际绑定的 5m Raw 和正式转换。只有键对账可证明时显示「仅与上游一致」。 |
| `silver_index_mins_90m`、`silver_index_mins_120m` | 分别使用同版 30m、60m Silver 的应有范围。复用[合成窗口合同](dagster-derived-minute-bars-90-120-contract-rebuild-low-level-design.md#22-90m-窗口)检查输入窗口和竞价锚点。按每指数输出 90m 的 11:00、14:00、15:00，120m 的 11:30、15:00 核键。最多读取对应上游及目标两个文件。 |

DG 运行前用已知文件数、读取列及已有行数估算开销，字节数仅供性能验证参考。复用已有队列，开跑前核对目标及必要输入版本。缺少同版范围证据时保留「待确认」。任务完成后保存实际读量、版本和差异。取消、失败及获准的同范围重试沿用 DG 运行管理，失败或取消的运行没有可消费的结论。

### 7.1 取得与当前产出同版的证据

1. `daily_data_audit/index_minute_audit.py` 先按资产和目标业务日复用 `evidence.py` 查正式发布和该版原有 Check。以发布运行的 `root_run_id`（有值时）或 `run_id`、正式目标路径，按[分钟发布凭证的定位规则](../../orchestrator/src/orchestrator/defs/io/minute_partition_writer.py#L159)精确读取该运行的 `receipt.json`。校验日期、频度、目标路径及已提升状态，再用凭证中的 SHA-256 核对正式目标文件。SHA-256 作为 `version.target_version`。任务参数指定的目标版本也须匹配。暂存目录只提供正式文件的发布凭证，分钟键从正式 Lake 文件读取，不打开候选文件。
2. Raw 优先用当次留存的应有指数名单。首批已有发布记录可复用时，先核当次 `expected_code_count` 与 `returned_code_count` 一致、`missing_code_count` 和 `extra_code_count` 均为零，再用[生产相同的名单指纹算法](../../orchestrator/src/orchestrator/defs/run_contracts/index_mins.py#L322)核对单次键投影取得的实有代码与发布中的 `active_pool_hash`。一致即可用这组代码生成当日应有键。缺当次名单或等价覆盖证据时保留「待确认」，禁止用今日激活池或行数反推历史应有名单。更新状态继续按既有正式交付证据判断。
3. Silver 从[本次实际输入的发布凭证](../../orchestrator/src/orchestrator/defs/assets/index_mins_silver.py#L115)取得输入正式路径与文件身份，与对应上游的已核验版本核对。上游齐备且输入版本相符，才比较该版 Silver 输出键。上游待确认或已知有缺口时记录原因，不读下游行情文件。若已经有同版转换对账证据，只能证明与上游一致，可在「待确认」中展示该原因。缺凭证、目标文件或输入版本关联时保留「待确认」。

每个独立任务最多读一个目标和该项必要的一个输入。每份需核验的文件至多一次摘要校验、一次键列读取，已取得的同版文件身份和上游证据优先复用。中断后仅按原资产、日期和版本重试，读取上限相同。正式行情文件、生产 Check 和原日更流程无新增写入或执行，Tushare 和 Prod 请求均为零。

开工前只读样本为 **2026-11-19 通用指数 1 分钟 Raw、Silver**。两项正式发布均有匹配且通过的原 Check，物化记录分别为 `8228401`、`8228494`。两个目标的摘要与各自发布凭证一致，Silver 的输入文件身份与该版 Raw 一致。Raw 发布的应有指数为 530 个，当前正式文件的 530 个代码与该批名单指纹一致。两层均为 `530 × 241 = 127730` 个键，缺失、多出、重复均为零。单文件 `5,545,392` 字节。该次 Raw 三列逐键对账约 0.35 秒，目标摘要约 7 毫秒。独立 DG 任务的总耗时和峰值内存由隔离验收单独记录。

### 7.2 日报读取独立审计结论

1. 独立任务按 [§3.4](#34-运行存储失效) 在 `STEP_OUTPUT` 保存 `data_audit_result`。内容沿用 §3.2 的 `scope`、`version` 和 `completeness`，记录目标发布运行、已核验的目标及必要输入文件的身份、当次名单指纹和实际读量。这里的文件身份按[现有 `stat_version`](../../orchestrator/src/orchestrator/defs/checks/daily_audit_coverage.py#L53)记录。正常完成的运行可以保存「已确认齐备」「已确认缺口」或「待确认」及对应原因，失败或取消运行无可复用结果。`audit/business_date`、`audit/asset_key`、`audit/target_publication_run_id` 用于按日期、资产和正式发布定位结果，运行 ID 只作记录定位。
2. `evidence.py` 在日报已经取得当天适用发布后，按上述范围标签与 `daily_data_audit_index_minute_job` 查当前发布最近的成功结果，只读该次运行的指定步骤输出。结果须匹配资产、业务日、频度、规则范围、当前目标及必要输入。日报按实际引用的文件核对已有文件身份，同一文件的属性在一次汇总内复用。全过程不重新计算摘要、不读行情行、不发起独立任务。缺可用结果或发现换版时，`summary.py` 把齐备列留为「待确认」并显示原因，更新列沿用该资产已有交付证据。新版报告继续通过现有列表和详情读取。
3. 第一批先用隔离实例跑通 1 分钟 Raw，再接 1 分钟 Silver。用同日发布和同版文件合同构造样本，完成后通过现有单日汇总及按资产刷新入口读回结果。验收须证明同版结果可复用，错日期、错版、失败结果不会进日报，上游待确认时 Silver 的行情读取为零。正反例沿用第 9 节，包括代码齐全但少 14:00、行数相同但时点错位、换版后状态回到待确认。首批通过后再推进其余频度。阶段三、四的正式联验分别进行。

后续补审结果按 §3.4 和 §16.2 由现有汇总刷新流程处理。传感器合并同日已完成的结果，确认仍属于该日当前正式发布后，提交受影响行的日报刷新。运行完成时间用于读取进度，去重用业务日和实际审计运行 ID，见[运行去重清单](dagster-run-key-governance-low-level-design.md#数据审计阶段五运行去重)。日报刷新与独立审计触发传感器默认关闭。日期与版本明确放 run config，`run_key` 只用于传感器去重。

### 7.3 第五阶段隔离验收

2026-11-23 先用隔离实例、原 Raw/Silver 生产者生成的临时行情与发布凭证跑通 1 分钟 Raw → Silver → 日报，再验证五个 Raw 和七个 Silver 资产。正常样本各频度键数符合 §7，90、120 分钟分别绑定同日 30、60 分钟 Silver。隔离回归覆盖代码齐全但 14:00 错位、重复、合成缺竞价输入、错日、错版、失败运行、上游缺口时下游零行情读取，以及历史日报只刷新当日受影响条目。已有同版齐备或缺口结果在正式发布、目标和输入文件身份匹配时直接复用，重试不再次读行情或计算摘要。

按 2026-11-19 的 530 个指数规模生成隔离样本。1 分钟 Raw 投影一份文件、127,730 行，独立审计运行约 0.26 秒。Silver 投影两份文件、合计 255,460 行，运行约 0.18 秒。该次 Python 测试进程峰值约 350 MiB，包含临时产出和日报。隔离文件体积和耗时取决于样本内容，正式任务耗时仍待联验。日报只读 DG 结果与文件属性。独立审计的源请求、正式文件写入和发起生产 Check 次数均为零。

历史源全空替代用隔离样本验证了明确获准记录、发布凭证和 5 分钟输入版本的对账。旧历史补录的 runless 事件只保留路径、行数等信息，缺可绑定凭证的条目继续显示「待确认」。 [历史补录记录](../../orchestrator/src/orchestrator/defs/bootstrap/index_mins_bootstrap_events.py#L465)

DG 目标及相关回归 194 项通过，Web API 16 项和财富数据中心页面 19 项通过，另通过 DG 定义加载、前端类型检查及构建。独立复核按 §7.1、§7.2 和第 9 节对照实现与测试，确认范围、读写边界和同版结果复用符合首期设计。正式启用和真实运行验收待授权。 [隔离验收测试](../../orchestrator/tests/test_daily_data_audit_index_minute.py) · [页面验收测试](../../../wealth/src/pages/data-center/DataAuditPage.test.tsx)

## 8. 性能预算与执行验收

| 步骤 | 可从合同和代码核算的工作量 | 开放前需验证 |
|---|---|---|
| DG 一次总结 | 设 `A` 为当前目录资产数，`P` 为所选业务日解析出、去重后的目标与必要参照范围数，`C` 为这些范围需要的 Check 键数。生产记录读取按范围分组批量执行，每组两类查询，分别取发布和已完成 Check。股票周月已有两次集合查询的例子。优先把匹配范围作为值表关联，禁止用资产集合与分区集合的笛卡尔乘积。输出至多 `A` 主行，另有固定、已列明的详情组件。一次完成结果只需查一个指定业务日的成功汇总 run 和该 run 的有界日志。无可用记录时不跨日查询。 | 在现有 SQL 存储对代表性的日分区、周期实际日及快照观察时点验证计划、查询次数和返回事件字节，区分 SQL 扫描量与结果条数。对无分区和复用分区先查可定位 `D` 的交付身份或已有发布记录，再按候选身份匹配 Check。没有可靠索引范围或绑定的项返回待确认，禁止降级为读明细或翻全历史。记录首跑、进程中断后的单日重读、只更新受影响行的读取和 Web 最终读回。单次记录的实际压缩前字节和 DG 存储保留条件需跟样本验收。 |
| 日更增量 | 周、月 Silver 各核最多 11 个应有指数，直接使用现有增量关系，新增文件或源请求为零。ClickHouse 使用已读的 `C_gold+C_ch` 条键，不追加 ClickHouse 请求。资金流、九转、板块分类取当日已有键列及适用参照。股票分钟 Raw/Silver 用原生产日内计数和代码，需计算时在已知当日文件投影中完成。状态用当次生产的前序和当日统计，快照 Check 复用当次转换工作集。 | 逐组记录新增文件数、投影、键记录数、峰值内存、正常 Check 时间、上游晚到后选中日期补查、发布后读回。分钟线参考逐资产规则的 2026-11-19 单列聚合样本约 9 毫秒。该值只测过 `ts_code` 分组，不能作为完整 Check 耗时。未证实开销可控的补项暂不进入日更，按方案复核执行方式。 |
| 通用指数分钟独立任务 | Raw 至多一个文件，Silver 至多当日目标加实际输入两个文件。键为三个字段。`N` 为当次有效指数数，Raw 每频预计键数 `N × 每指数预期时点数`，Silver 派生预期键数由同版输入窗口决定。样本 `N=530` 的 Raw 1m 是 `530 × 241 = 127730` 个预期键。若中断后批准重试，每次至多重读同样一个或两个文件。 | 在 DG 验代表资产的文件数、实际扫描键数、峰值内存、耗时、单日重试和结果读回。用实测确定可用窗口，再评审自动运行。 |
| 东方财富概念分类 Tushare 复核 | 设 `K` 为本轮差异代码数，在每个代码两个接口各一页时基础请求数为 `2K`。有分页时为 `sum(index_pages + member_pages)`，重试另计每页实际附加次数。复用 [现行东方财富请求策略](../../orchestrator/src/orchestrator/defs/asset_guards/dc_board_source_probe.py#L149) 的间隔、最多 3 次页内重试、1,200 次请求和 600 秒每轮硬上限作为外层限制，并按本次差集提前完成。页大小沿用[现行合同](../../orchestrator/src/orchestrator/defs/run_contracts/dc_board.py#L69)。只重试上一轮失败的代码与接口。某项分页未完整时重读这一项，其他已成功项沿用结果。 | 复用 DG [带限时 HTTP transport](../../orchestrator/src/orchestrator/tushare_download/http_transport.py#L202) 和[现有请求时限](../../orchestrator/src/orchestrator/tushare_download/configuration.py#L48)，每次调用的上限是 45 秒。排队及运行共用提交时生成的截止时点。达到请求数上限，或剩余时间不足当前一次调用的上限时，经下载会话已有的取消检查阻止下一页或重试。正常提前完成即解锁。验证无响应时 Web 可解锁、DG 到期无新请求、已完成项可按同版读回。记录分页、失败重试、返回的证据大小与实际用时。 |

汇总与独立读取复用现有治理的[事件、身份和读取边界](dagster-data-pipeline-performance-governance.md)。产品、生产 Check、独立审计分阶段获得本机正式执行授权。先用隔离实例和真实 schema 契约验证，再有界读回已有正式产出和 Check。可用已有验收样本包括[主要指数周月交付](dagster-daily-data-audit-rules-review-v1.md#主要指数周线和月线的检查结果复用)、[ETF 复权因子缺码和交付证据](dagster-daily-data-audit-rules-review-v1.md#复用与单日补核)及[股票分钟线保留和过滤的实例](dagster-daily-data-audit-rules-review-v1.md#31-股票原始分钟线与-silver10-项)。这些记录证明各自的历史业务口径，小范围实现验收还需证明新读取路径和目标版本绑定。

## 9. 编码测试和方案对账

以下是实施时应执行的测试及本次文档一致性审计。正反例来自方案或当前生产合同。使用独立字面数据作为业务预期。运行时验证应区分替身、隔离的真实 DG schema、正式实例有界只读及批准的正式执行。

| 方案约束 | LLD 和测试位置 | 需要通过的正反例 |
|---|---|---|
| 方案 §1–2 本地入口、日期和两列状态 | §2、§4。沿用 `DataCenterPage.test.tsx`，新增 `DataAuditPage.test.tsx`、`tests/web/test_wealth_data_audit_api.py` | 本地显式开启才有卡和读写接口。Prod 强传开关、伪造 localhost、直达路径也拿不到。登录只读、管理员操作、只读绕过按钮 POST 返回 403。DG 断开提示并标旧结果的原时间。当天未生成不借上一日。四个数字分别筛该日、更新条件回全部、明细定位回第一页，组合后按实际匹配数展示且汇总数字不变。 |
| 方案 §3.1、§5 更新 | §3.1/3.3/3.4。DG `tests/test_daily_data_audit_summary.py` | 正常交付、合法空公告、固定快照和非发布日。到次日 00:00 确无应有交付时为超期。首轮运行前若已迟到交付，直接显示「已更新」和实际发布时间。休市或合同延期无超期，缺日历规则是无法确认。仅绿灯没交付、只登记分区、周期实际截至日落后均不可为已更新。 |
| 方案 §3.2–3.3、规则 §1.1 证据复用 | §3.2–3.4、§5。DG `tests/test_daily_data_audit_evidence.py` | 同资产、分区、频度、范围、上游、规则及目标均匹配才复用。Check 对旧物化、覆盖只跑了合同、证据读取失败、新版本没有 Check、较新失败且较旧绿灯、仅同版一致，分别验状态及原因。等待或已知上游缺口时测下游行情读取为零。换版只刷新受影响的条目，保留原总结时点和到达时刻，历史无法重建就写未核实。 |
| 方案 §4.1、§4.4 目录分流 | §3.1、§5.1。目录覆盖测试和 `tests/test_daily_data_audit_summary.py` | 对现有目录全部键核归类与原规则表的对应关系。国际指数日线两层各计一次不适用，六个 Prod 目标和 Lake 健康不参与本地核验，三项仅核更新。ETF 日线非阻断有缺码时允许已更新且齐备缺口。基金复权因子清算事实仅适用其对象及日期，未证实的事实不能认定为例外。 |
| 方案 §4.2、规则 §3.1、§3.3、§3.4、§5.2 生产 Check | §5.2。各现有 Check 测试及 `test_index_period_writer.py`、`test_index_period_sensors.py` | 本机 ClickHouse 板块日线技术指标同量一缺一多须阻断，缺证据只待确认。周月 Silver 只核目标交易日，原始允许空规则不延伸到 Silver，错日期、重复和未上市正反例。全天停牌 Raw 占位不能抵常规缺根，Silver 为零，盘后独立。临停完整根数。上游晚到只查当天。MACD/KDJ 验同码总数、指标 45 行和递推 10 行，缺前序、同数错代码或上游待确认时不能判绿。 |
| 规则 §3.5–3.7 资金流向、快照和日线神奇九转 | §5。扩展相应 Check 的现有测试 | 同花顺概念增减待人工、行业目录范围按 881 生效名单。普通资金流纳入全天停牌，东方财富个股只核有成交的上市 A 股。股票基础信息 20 条和 21 条分别判齐备、待确认。五个 Silver 快照按实际输入，变换漏写和版本错配可检出。日线神奇九转信号空合法，全天停牌无记录合法，盘中停牌有日线但缺九转报缺码。 |
| 方案 §2、§4.2、规则 §3.4 东方财富 | §6。扩展 `test_dc_board_checks.py`，新增 `tests/test_daily_data_audit_dc_index.py` 与核查弹窗测试 | 行业、地域及概念分开比较，父行优先级与统计正确。概念同名单留副本，源端正常变更可确认，上交易日缺标准时报参照缺失。Tushare 只请求差异限定，正常空、失败及超时分开，锁定含 Esc 与遮罩。源端证明本地漏采时前后端拒绝生成。补齐后核新版本才允许确认。Raw/Silver 成分均仅复用现有对应 Check。 |
| 方案 §6 东方财富首份标准集与启用前接续 | §6.1。DG `tests/test_daily_data_audit_dc_index.py` | 用 11 月 19 日、20 日的历史证据样本验证，旧 Check 无名单时能按生产规范化重建同版指纹。首日可经确认保存，下一交易日名单一致可接续。指纹不一致或普通接续日缺上个交易日参照时不保存。从未确认日续跑，不重跑历史生产任务。 |
| 方案 §4.2、规则 §3.5 东方财富板块资金流向 Raw | §6.1。扩展该资产现有 Check、传感器及日报证据测试 | 代码相同改名通过，少板块报具体缺码。标准集先到时原日更记录覆盖，晚到时仅由资金流向 Raw 传感器选择同日原 Check。匹配结果缺失先待确认，结果到达才刷新。重复观察、已存在同版结果、错日或旧版本不产生重复执行或误判。确认与日报刷新均不提交 Check，补查不下载、不发布数据。 |
| 方案 §5–6 标准集确认后的状态刷新 | §6.1。DG `tests/test_daily_data_audit_evidence.py` | 确认历史交易日标准集时只刷新该日三项齐备状态，更新列保留原值。已有同版 Check 直接复用，缺同版结果先待确认，匹配的原 Check 出结果后只刷新受影响条目。刷新只读取 DG 记录，业务文件内容读写、源请求和业务计算均为零。 |
| 方案 §4.3、§5 与规则 §1、§3.2 独立任务 | §7–8。DG `tests/test_daily_data_audit_index_minute.py` 与页面结果读取测试 | 同版 Raw 时间键、Silver 输入窗口和输出键正常。代码齐全但缺 14:00、行数相同而时点错位、重复键或池换版被发现。只认已批准的历史全空例外。通过 DG 验单日范围、换版和上游未就绪时的读取边界。页面从总结和详情展示结果。 |
| 方案 §5–6 原生记录与恢复 | §3.4、§8。DG 汇总及读取集成测试 | 成功 run 可按日读回完整元数据，取消或失败留下运行记录而无可复用结论。部分证据失败只影响该范围。汇总发布失败不回滚业务数据。停机漏总结继续显示未生成，有界补记显示真实生成时间。测试原结果、迟到结果、同版消费和重试的读取预算。 |

**本次文档审计结论。** 对照两份方案，以上各阶段采用相同资产范围、业务日期、状态、阻断规则和开放条件。生产补证据 33 项按 1+2+5+5+1+10+7+2 对账。既有 Check 足够的路径直接读结果，独立核验仅覆盖 12 项通用指数分钟线。Tushare 人工复核只用于东方财富概念分类。新增内容为实现方案要求所需的接口、结果记录、调用顺序与验收用例。

使用 CodeGraph 核对了数据中心入口与请求链、DG 资产目录、检查和下游 readiness。将逐资产表的键与只读代码目录逐项比较，两侧均为 187 个唯一键，差集为空。此前在 Dagster 1.13.26 隔离实例读回了成功 run 的 JSON 步骤输出元数据，汇总定位、结果读取和提交的 GraphQL 文档通过同版 schema 校验。这里验证的是记录承载方式和接口形态。正式存储保留、同版生产证据读回、耗时与读取预算以及独立审计自动启用继续按本节分阶段验收。

## 10. 第一阶段收尾

对照修改后的方案及逐资产规则，DG 目录和规则清单均为 187 个唯一资产键，差集为空。已通过本机 DG GraphQL 只读核对 2026-11-20 的三次现有运行及对应分区最新物化。三次运行均成功，六条 Check 均通过，分别指向各自资产、分区、运行和物化时间对应的记录。每个分区只取一条最新物化，运行日志只查这三个运行。以下是北京时间。

| 样本 | 分区 / 实际业务日期 | 发布时间 | 关联证据 |
|---|---|---|---|
| 指数日线 Silver | `2026-11-20` / `2026-11-20` | 11 月 21 日 01:05:09 | 4 条 Check 指向物化 `8295431`。覆盖 Check 记录 Raw 实有 820 个代码、Silver 820 行，缺失、多出均为 0。该覆盖以实际 Raw 为依据。 |
| 主要指数周线 Silver | `2026-11-20` / `2026-11-20` | 11 月 21 日 01:07:42 | 1 条文件合同 Check 指向物化 `8295659`，产出元数据记录截至 20 日、当期 11 行。 |
| 主要指数月线 Silver | `2026-11` / `2026-11-20` | 11 月 21 日 01:08:18 | 1 条文件合同 Check 指向物化 `8295681`，产出元数据记录截至 20 日、当期 11 行。 |

本次样本验证现有 DG 记录可提供日期、发布时点和目标 Check 关联。物化编号用于关联记录。周月线当期逐代码、逐行截至日的新增检查继续在第三阶段验收。第一阶段读回未执行生产或检查任务。

第二阶段实现 DG 每日总结、财势乾坤本地数据审计入口和日期/资产详情读取，以及下游按实际范围和版本复用结果。阶段内验证一日批量取证、原生汇总写入与读回、本地与 Prod 路由边界、两列状态和筛选。证据不足的资产依照现有状态口径展示。生产 Check、东方财富概念人工复核和通用指数分钟线独立任务分别在第三、四、五阶段处理。

## 11. 第二阶段编码与验收边界

视觉参考 [R1 每日总结与资产明细](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2227-163)。这一阶段使用第 4 节的两个 GET 接口。返回第 3 节已有字段及列表显示所需的资产名、层和频度。详情使用列表的 `summary_run_id`，保证两处读取同一次结论。页面默认看上海时间上一自然日，日期切换后使用该日的真实响应。沿用数据中心现有的 5 秒读取超时和「请求超时，连接状态暂不可获取」文案。

| 财势乾坤交付清单 | 适用范围及验收 |
|---|---|
| §2.1、§2.6、§2.8、§2.12 | 本方案、逐资产规则、R1 和本 LLD 为实现依据。用真实本地读接口对账日期、四项数量、行状态、详情证据和同版范围。 |
| §2.2、§2.4、§2.10 | DG 汇总负责语义和计数。Web 按单日读原生结果。前端只筛选、分页和格式化显示。验收量为 187 个目录主行对应的单日汇总及一个详情。记录实际查询次数、响应字节和耗时。 |
| §2.3、§2.5 | 验证加载、已生成、未生成、DG 不可用状态及日期切换、双筛选和详情。 |
| §2.7 | 模块由明确的本地开关控制，默认关闭。只在隔离环境打开验证。回滚时关闭开关并将审计调度保持停止。 |
| §2.9、§2.11 | 本阶段只展示文本、数字和表格。无图表、策略中心接线或该清单的模块级例外。 |

DG 汇总以一天和目录生成的明确键范围批读已有记录，最多写入一个成功汇总结果。按日期精确绑定产出和 Check。运行中断后重新读取同一天的该范围。页面与程序读回只访问成功汇总记录。批量取证无法确认的项使用明确原因，禁止回退到逐资产文件扫描。第二阶段验证使用隔离实例和现成生产证据，正式调度启用另行执行。

## 12. 第二阶段验收记录

第二阶段的每日总结、本地页面和同版结果查询已提交 `5dc7a0b4f`。独立验证该提交的 DG、API 和页面，共 21 项测试通过。逐资产复用仍有未覆盖的规则组。下表记录第二阶段当时的验收，§3.5 的刷新读取优化待实现。正式调度和页面开关保持关闭。

| 对照 | 验收结果 |
|---|---|
| §3 日更与变更刷新 | 隔离 Dagster 生成并读回 187 个目录主行。午夜计划选上海时间上一自然日。Refresh Sensor 验证已有总结后发现晚到产出，带上依赖项提交刷新，未受影响的行保留原观察时间。共用月分区用实际截至日选历史产出。 |
| §3.2 同版复用 | 调用 `get_completeness(instance, scope, version)` 时，资产、日期、范围、频度、实际输入版本、产出版本和规则版本一致才返回。验收比较了换版、换频度、输入变化、规则变化和新版没有 Check 的结果。 |
| §4 本地只读页面 | 由本地开关控制入口和两个 GET。验证日期筛选、更新与齐备双筛选、点击四项数字重置更新筛选并跳回第一页、指定总结版本的详情、所选日无总结，以及断线时保留同日已读结果。Prod 强开开关仍无入口和读路由，本机 Host 直达地址也返回 404。隔离 Chrome 在 1600 × 1000 的桌面窗口完成入口、筛选和详情验证。 |
| §8 单日取证及读回 | 只读试算 2026-11-20，读取 SSE 日历 61 行及 180 个 DG 产出范围的已有事件。取证和汇总实测 1.612 秒，得到 187 行。隔离真实 GraphQL 每次取总结或详情各发两条查询。187 行总结 HTTP 响应约 131 KB、80 毫秒，一项详情约 0.8 KB、15 毫秒。接口时间为隔离样本的一次测量。 |
| §9 回归验证 | DG 7 项、Web 7 项、前端及路由 20 项通过，Vite 构建通过。全站 TypeScript 检查在当前工作区报两处股票详情历史测试类型错误，涉及 `nineTurn`、`retryLayer`。 |

正式只读样本观察于 2026-11-22 06:27:51（上海时间）。2026-11-20 的 187 个主行里，已确认齐备 24 个、已确认缺口 2 个、待确认 148 个、不适用 13 个。两个缺口都是 ETF 日线行情，Raw、Silver 各发布了当天的数据，各缺已上市沪深 ETF 名单中的 2 只（应有 1,723 只）。主要指数周线、月线 Silver 的实际截至日为 11 月 20 日，更新列为已更新，已有的文件合同 Check 作为详情证据。

已实际复用的样本包括上交所日历、主要指数周线 Raw、股票周月行情、ETF 日线及复权因子的覆盖 Check、ETF 分钟线五频、东方财富板块成分 Raw、大盘资金流向和上市公司公告。现行东财板块成分 Silver 的 Check 在样本中通过，现有记录未带可用的目标文件版本，齐备状态仍待确认。

§5.1 的 129 个候选尚未逐项验完。股票日线、股票复权因子、主要指数分钟线及其衍生结果等，仍需逐组核对并接入现有证据。已接入但缺目标或输入版本的历史记录继续显示待确认。实际台账的结论仍逐项受证据范围限制。正式实例只执行了有界读取。总结事件的长期保留及正式调度启用后的实际运行留待本机启用验收。

## 13. 第二阶段逐资产复用复核

复用复核仍使用 2026-11-20 做验收。只在现有总结读取和判定中补接可验证证据。普通历史资产继续要求同资产、分区、版本、实际输入与业务规则吻合。产出及 Check 关联按 DG 当前存储约定查找，目标身份取生产已经发布的内容指纹、文件版本或经核对的正式交付版本。目标文件路径或运行编号单独出现时无法作版本依据。同版对账的结论按原业务范围表述。

本轮只读取 SSE 日历、中间结果及已有 DG 运行事件。扫描量由资产目录及其 Check 名约束，复核同一日不扩大分区或重新计算指标。定时计划、生产 Check、标准集及独立审计沿用既有阶段安排。验收逐项比对旧版总结、现有事件和新版总结，同版成功、目标换版、输入换版与旧证据缺字段均纳入回归。

2026-11-22 06:38（上海时间）复算 2026-11-20 正式 DG 的只读数据。187 个主行中，已确认齐备由 24 项增至 36 项，已确认缺口仍是 ETF 日线 Raw、Silver 两项，待确认由 148 项降至 136 项，不适用仍为 13 项。129 个复用候选已逐项对照，结果为 35 项齐备、2 项缺口、91 项缺证据、1 项当日无需交付。第 12 节是首轮样本，以下覆盖它的全部 148 项待确认。

旧版 Check 的分区字段有 101 条为空，但 DG 同时保存了它对应的真实物化。读取按资产键、Check 名、目标物化编号及其运行关联找回这些记录。已有明确分区的记录仍须匹配所选分区。旧版证据只用于它已经检查的业务范围。另按两项本机 ClickHouse 资产自己定义的交易日分区找回对应产出及 3 项 Check。两条更新状态变为「已更新」，两条齐备状态仍待确认。

这次同日只读复算耗时 0.872 秒。读取范围仍是一个交易日、187 个目录主行的已发生发布和检查，以及现用 SSE 日历窗口。阶段二接线使用已有的发布身份和 Check。以下逐组列出原 148 项，每条资产键只出现一次。

### 本次补接并判定齐备（12 项）

| 数据集和 DG 资产键 | 项数 | 所用证据或仍缺什么 |
|---|---:|---|
| 股票每日指标 Raw<br>`raw_tushare_daily_basic` | 1 | 复用最终文件 SHA-256 和日线代码集合指纹。覆盖 Check 同时核了必需状态值。 |
| 指数基础信息 Raw<br>`raw_tushare_index_basic` | 1 | 发布记录保留 3 页和 12,648 行，合同 Check 附同一物化和文件版本的分页对账。Silver 延续前次通过，并补入 Raw 版本关联。 |
| 历史确认全日停牌 Silver<br>`silver_stock_suspend_confirmed` | 1 | 产出及批准内容 Check 的逻辑指纹一致，保留批准原件与日历身份。 |
| 主要指数分钟行情 Raw（1、5、15、30、60 分钟）<br>`raw_major_index_mins_15m`、`raw_major_index_mins_1m`、`raw_major_index_mins_30m`、`raw_major_index_mins_5m`、`raw_major_index_mins_60m` | 5 | 正式发布的源版本包含当次规范化镜像的记录内容。同次 Check 绑定目标及固定名单的范围指纹，已核必备时点。 |
| 股票技术因子 Raw、Silver<br>`raw_tushare_stk_factor_pro`、`silver_stock_factor_pro` | 2 | 两层均读取实际文件 SHA-256、当天源批和有效范围摘要，生产源覆盖门禁已通过。Silver 另有同版 Raw 与键值对账。 |
| ETF 基础信息 Raw、Silver<br>`raw_tushare_etf_basic`、`silver_etf_basic` | 2 | Raw 用冻结快照指纹，Silver 用内容指纹及同一个 Raw 快照。复用原有检查。 |

### 复用候选的同版证据仍不足（91 项）

| 数据集和 DG 资产键 | 项数 | 所用证据或仍缺什么 |
|---|---:|---|
| 同花顺个股资金流向 Raw、Silver<br>`raw_tushare_moneyflow_ths`、`silver_moneyflow_ths` | 2 | 在 DG 未找到该日两层的对应产出。Raw 需要最终缺码列表与当批冻结名录版本，Silver 需要同版 Raw。 |
| 普通个股、东方财富个股、东方财富板块、同花顺概念、同花顺行业资金流向 Silver<br>`silver_moneyflow`、`silver_moneyflow_cnt_ths`、`silver_moneyflow_dc`、`silver_moneyflow_ind_dc`、`silver_moneyflow_ind_ths` | 5 | 已读到标准化 Check 和同版 Raw 文件指纹。本批只证实转换一致，各自 Raw 的业务范围尚待验证。 |
| 股票基础信息 Raw<br>`raw_tushare_stock_basic` | 1 | 当日全状态快照 5,924 行、现有两个 Check 通过。快照只有发布时间、路径和计数，当前记录无法绑定这版文件及上一交易日适用版本。 |
| 东方财富三级行业层级 Silver<br>`silver_dc_industry_hierarchy` | 1 | Check 通过且发布记录有基线和分类参照指纹。未保存输出内容身份，Check 也未带它实际读取的分类文件版本。 |
| 股票日线 Raw、Silver<br>`raw_tushare_stock_daily`、`silver_stock_daily` | 2 | 旧格式 Check 现已正确关联。已上市/生命周期与停牌覆盖结论缺当次输入指纹，输出也只有路径和行数。 |
| 股票复权因子 Raw、Silver<br>`raw_tushare_adj_factor`、`silver_adj_factor` | 2 | Silver 生命周期覆盖 Check 已关联。该次输入的生命周期、Raw 文件及 Silver 文件没有可用的版本绑定。 |
| 股票日线神奇九转 Silver<br>`silver_stock_nineturn_daily` | 1 | 有规范化 Check，未留下可核对的 Silver、Raw 及股票身份映射的文件版本。Raw 的日线代码覆盖按后续生产 Check 处理。 |
| 股票日线前复权趋势通道结果及状态 Gold<br>`gold_stock_daily_trend_channel`、`gold_stock_daily_trend_channel_state` | 2 | 输入覆盖 Check 已核当日输入及承接状态。两版目标文件、实际前序/生命周期/前复权日线版本没有一起保存。 |
| 股票日线前复权九转 Gold<br>`gold_stock_daily_qfq_nineturn` | 1 | 有当次源文件指纹和键对账。该日九转结果本身缺正式输出版本，前复权日线范围仍待确认。 |
| 板块日线技术指标 Gold<br>`gold_dc_daily_technical` | 1 | 有当日板块行情键对账，只有输入路径和文件数，缺实际输入与目标身份。 |
| 股票前复权分钟行情 Gold（1、5、15、30、60、90、120 分钟）<br>`gold_stk_mins_qfq_120m`、`gold_stk_mins_qfq_15m`、`gold_stk_mins_qfq_1m`、`gold_stk_mins_qfq_30m`、`gold_stk_mins_qfq_5m`、`gold_stk_mins_qfq_60m`、`gold_stk_mins_qfq_90m` | 7 | 已关联 7 个频度的覆盖 Check，有实际统计及按股票保存的文件路径，缺该日目标及 Silver/复权输入版本，Silver 常规覆盖仍待验证。 |
| 股票前复权分钟九转 Gold（30、60、90、120 分钟）<br>`gold_stk_mins_qfq_nineturn_120m`、`gold_stk_mins_qfq_nineturn_30m`、`gold_stk_mins_qfq_nineturn_60m`、`gold_stk_mins_qfq_nineturn_90m` | 4 | 有当次源文件指纹及原生频度键对账。目标未发布可审计的版本，前复权分钟先决证据尚缺。 |
| 股票前复权分钟 MACD/KDJ 指标 Gold（1、5、15、30、60、90、120 分钟）<br>`gold_stk_mins_qfq_macd_kdj_120m`、`gold_stk_mins_qfq_macd_kdj_15m`、`gold_stk_mins_qfq_macd_kdj_1m`、`gold_stk_mins_qfq_macd_kdj_30m`、`gold_stk_mins_qfq_macd_kdj_5m`、`gold_stk_mins_qfq_macd_kdj_60m`、`gold_stk_mins_qfq_macd_kdj_90m` | 7 | 有当日源/指标统计和覆盖 Check。未绑定按股票保存的年文件中当日切片与输入版本。其分钟行情的齐备证据仍待确认。 |
| 指数日线 Raw、Silver<br>`raw_index_daily`、`silver_index_daily` | 2 | Raw 出现 820 个登记代码并有预期名单指纹，未记录目标内容版本。Silver Check 比实有 Raw，缺目标和当次实际 Raw 文件版本。 |
| 通用指数分钟行情 Gold（1、5、15、30、60、90、120 分钟）<br>`gold_index_mins_120m`、`gold_index_mins_15m`、`gold_index_mins_1m`、`gold_index_mins_30m`、`gold_index_mins_5m`、`gold_index_mins_60m`、`gold_index_mins_90m` | 7 | 已有按频度的规范时点核验。缺该版目标和源文件身份，上游 Raw、Silver 是否漏整只指数仍待相应审计。 |
| 主要指数分钟行情 Silver、Gold（各 1、5、15、30、60、90、120 分钟）<br>`gold_major_index_mins_120m`、`gold_major_index_mins_15m`、`gold_major_index_mins_1m`、`gold_major_index_mins_30m`、`gold_major_index_mins_5m`、`gold_major_index_mins_60m`、`gold_major_index_mins_90m`、`silver_major_index_mins_120m`、`silver_major_index_mins_15m`、`silver_major_index_mins_1m`、`silver_major_index_mins_30m`、`silver_major_index_mins_5m`、`silver_major_index_mins_60m`、`silver_major_index_mins_90m` | 14 | 现有 Check 已按批准范围、原生频度和时点验键，Silver 的范围哈希是名单范围。两层都缺绑定到 Check 的实际目标版本。 |
| 主要指数量化结构 Gold<br>`gold_major_index_quantitative_structure` | 1 | 所选日一行，完成 Check 通过。计算结果未保存内容指纹或其他正式目标版本，无法交给下游按版复用。 |
| 主要指数日线九转 Gold、分钟九转 Gold（5、15、30、60、90、120 分钟）<br>`gold_major_index_daily_nineturn`、`gold_major_index_mins_nineturn_120m`、`gold_major_index_mins_nineturn_15m`、`gold_major_index_mins_nineturn_30m`、`gold_major_index_mins_nineturn_5m`、`gold_major_index_mins_nineturn_60m`、`gold_major_index_mins_nineturn_90m` | 7 | 源文件指纹与现行键对账可见，目标本身没有正式版本。源文件指纹不标识九转输出。 |
| 东方财富板块成分 Silver<br>`silver_dc_member` | 1 | 核心 Check 与当天产出原生关联并通过，文件路径及行数仍无法标识发布版本。 |
| 东方财富板块行情 Raw、Silver<br>`raw_tushare_dc_daily`、`silver_dc_daily` | 2 | Raw 核验通过，记录缺实际分类参照版本。Silver 的核心 Check 当时读不到同日分类文件，本次读回没有找到能替代的同版通过记录。 |
| 主要指数日线 Gold<br>`gold_market_major_indices_daily` | 1 | 同日固定主要指数名单和排序 Check 已关联，目标只有行数和分区，没有该次发布的目标身份。 |
| 市场宽度、股票涨跌幅分布、财富市场成交额 Gold<br>`gold_market_breadth_daily`、`gold_stock_return_distribution`、`gold_wealth_market_turnover` | 3 | 原 Check 已关联并核同日投影或汇总。缺实际输入与目标版本，上游股票日线或分钟线的覆盖结论也未绑定。 |
| 本机 ClickHouse 市场宽度<br>`ch_share_fact_market_breadth_daily` | 1 | 交易日分区、发布事件和对账 Check 已读到。没有该版 ClickHouse 结果及两张实际输入的版本。 |
| 指数技术因子 Raw、Silver<br>`raw_tushare_idx_factor_pro`、`silver_index_factor_pro` | 2 | 两层已有生效名单、键和 Raw 转换 Check。记录路径和 11 行覆盖，未提供实际目标版本及 Silver 读取的同版 Raw 文件。 |
| 主要指数分钟技术指标及状态 Gold（各 1、5、15、30、60、90、120 分钟）<br>`gold_major_index_mins_technical_120m`、`gold_major_index_mins_technical_15m`、`gold_major_index_mins_technical_1m`、`gold_major_index_mins_technical_30m`、`gold_major_index_mins_technical_5m`、`gold_major_index_mins_technical_60m`、`gold_major_index_mins_technical_90m`、`gold_major_index_mins_technical_state_120m`、`gold_major_index_mins_technical_state_15m`、`gold_major_index_mins_technical_state_1m`、`gold_major_index_mins_technical_state_30m`、`gold_major_index_mins_technical_state_5m`、`gold_major_index_mins_technical_state_60m`、`gold_major_index_mins_technical_state_90m` | 14 | 结果的同日源覆盖、状态每只一行和末端时点 Check 可见。结果及递推状态还缺实际版本和本次所用输入身份。 |

### 沿用后续阶段安排（45 项）

| 数据集和 DG 资产键 | 项数 | 所用证据或仍缺什么 |
|---|---:|---|
| 股票日线前复权 Gold<br>`gold_stock_daily_qfq` | 1 | 本样本原列第三阶段补 Check。当前口径已转入 §5.1，直接复用当日日线 Check、同日文件存在及当次 Gold 任务成功。 |
| 本机 ClickHouse 板块日线技术指标<br>`ch_dc_daily_technical` | 1 | 第三阶段。原 Check 通过，本日已有交付。还需按实际业务键双向对账。 |
| 主要指数周线、月线 Silver<br>`silver_index_monthly`、`silver_index_weekly` | 2 | 第三阶段。实际截至日已经到 11 月 20 日。现有 Check 未记录当日每个应有指数均已达到该截至日。 |
| 股票基础信息、股票曾用名、股票身份映射、股票生命周期 Silver<br>`silver_namechange`、`silver_stock_basic`、`silver_stock_identity_map`、`silver_stock_lifecycle` | 4 | 第三阶段。原快照 Check 继续保留。用各自正式转换规则补同版输入输出差异。 |
| 普通个股、东方财富个股、东方财富板块、同花顺概念、同花顺行业资金流向 Raw<br>`raw_tushare_moneyflow`、`raw_tushare_moneyflow_cnt_ths`、`raw_tushare_moneyflow_dc`、`raw_tushare_moneyflow_ind_dc`、`raw_tushare_moneyflow_ind_ths` | 5 | 第三阶段。各自已有交付字段和质量检查。所选日应有代码名单及相应覆盖仍需生产 Check。东方财富板块资金流向还需当日标准集。 |
| 股票日线神奇九转 Raw<br>`raw_tushare_stk_nineturn` | 1 | 第三阶段。现有检查不代替当日应有股票日线代码的覆盖证明。 |
| 股票分钟线 Raw、Silver（各 1、5、15、30、60 分钟）<br>`raw_stk_mins_15m`、`raw_stk_mins_1m`、`raw_stk_mins_30m`、`raw_stk_mins_5m`、`raw_stk_mins_60m`、`silver_stk_mins_15m`、`silver_stk_mins_1m`、`silver_stk_mins_30m`、`silver_stk_mins_5m`、`silver_stk_mins_60m` | 10 | 第三阶段。复用旧 Check 展示已有结果。常规时段按已批准的停牌规则校验应有代码和总根数。 |
| 股票前复权分钟 MACD/KDJ 递推状态 Gold（1、5、15、30、60、90、120 分钟）<br>`gold_stk_mins_qfq_macd_kdj_state_120m`、`gold_stk_mins_qfq_macd_kdj_state_15m`、`gold_stk_mins_qfq_macd_kdj_state_1m`、`gold_stk_mins_qfq_macd_kdj_state_30m`、`gold_stk_mins_qfq_macd_kdj_state_5m`、`gold_stk_mins_qfq_macd_kdj_state_60m`、`gold_stk_mins_qfq_macd_kdj_state_90m` | 7 | 第三阶段。需绑定同频输入及应承接的前序状态。 |
| 东方财富板块分类 Raw、Silver<br>`raw_tushare_dc_index`、`silver_dc_index` | 2 | 第三阶段的覆盖接线依赖第四阶段的正式标准集。 |
| 通用指数分钟线 Raw（1、5、15、30、60 分钟）和 Silver（另含 90、120 分钟）<br>`raw_index_mins_15m`、`raw_index_mins_1m`、`raw_index_mins_30m`、`raw_index_mins_5m`、`raw_index_mins_60m`、`silver_index_mins_120m`、`silver_index_mins_15m`、`silver_index_mins_1m`、`silver_index_mins_30m`、`silver_index_mins_5m`、`silver_index_mins_60m`、`silver_index_mins_90m` | 12 | 第五阶段。已有交付和文件合同，独立任务仍需核当批激活名单和分钟时点/合成范围。 |

复核验收覆盖 148 个唯一资产键。前后仍读取相同的已选发布记录，并新增识别此前未读到的两个本机 ClickHouse 发布。12 项同版证据可直接复用，5 类资金流向 Silver 已记录实际 Raw 版本和转换结论。DG 12 项、Web 7 项回归通过，文档完整性检查及代码格式检查通过。本轮保持定时计划关闭，正式 DG 仅进行了只读查询。

## 14. 91 项待确认的处理方案（待 Review）

把 2026-11-20 这 91 项分别查清楚，让后续的日报能说明数据已齐备、确实缺数据，或者当前还缺哪份证据。这里保留第二阶段的只读样本和处理清单，第三阶段实现及验收见第 5.4 节。正式调度保持关闭。

| 优先按什么处理 | 项数 | 可预期的结果 |
|---|---:|---|
| 复用第三阶段的上游覆盖 | 5 | 三项可随现有第三阶段工作收口，前提是对应 Raw 同日同版通过。其中同花顺概念增减仍按已定流程确认。东方财富个股还需要核实实际采用的股票日线版本。东方财富板块还需要第四阶段的当日标准集。 |
| 查已有发布凭证，必要时提议随原生产补版本记录 | 84 | 先确认记录是真缺，还是已经存在于本次发布的日志、元数据或正式提升凭证里。若以前没保存，未来产出可按评审后的方案记录。历史日期能否确认，取决于当时的产出和输入是否还能可靠对应。 |
| 交付样本复核 | 2 | 同花顺个股资金流向 Raw、Silver 的 11 月 20 日交付观察保留。另用 11 月 19 日验证这两项已有证据能证明什么，结果见 §14.4。 |

在这次样本中，91 项均保持「待确认」。东方财富板块行情 Silver 曾因读不到同日分类参照而未通过，这条 Check 还没有证实行情本身缺板块。第 13 节两个 ETF 日线缺口已证实，属于另外两项。未来可以给这 91 项逐项建立闭环，但旧版本如果已被覆盖且当时的凭证未保留，该历史日会继续保留「待确认」。

### 14.1 共同处理与验收方法

1. **优先用当时留下的凭证。** 从目标业务日、资产键、实际分区和目标发布记录出发，核对同一次运行的 Check、正式发布清单或提升凭证。按 §3.2 核范围、目标版本、Check 实际读取的输入版本及规则口径。现有文件路径、时间、行数、源指纹和分类范围指纹各自只能作其原本用途。年文件以实际发布批次及本次覆盖的日期和频度为准，只有候选或未完成提升的记录不可作为正式证据。
2. **缺记录时给未来产出补证据的提案。** 只针对逐项仍缺的字段，优先在既有生产写入、提升或 Check 已经取得文件身份和输入版本的位置留存这些值。适用时由审计汇总复用已有内容指纹或正式版本。若必须追加文件读取、重新核算、改动生产 Check 或补跑历史，先说明具体资产、日期、读取量及验收方法，另行评审。历史日期使用可确认的原版本，找到新版本只能据此形成一次新的核验结论。
3. **按同版依赖先查源再查下游。** 只有源结果、输入和目标绑定，才用既有转换、键和行数结果判定。第三、四、五阶段交付的新证据可用于其适用的版本。若源端结果仍待确认，页面保留更新状态，并显示当前能证明的范围。晚到或换版时，只重读该日受影响的已有结果。
4. **核实交付时先看正式单日路径和当批记录。** 对应日期适用且确实未交付时，按 §3.3 判更新状态。已有文件但找不到可靠版本时，记录实际可证的交付状态，齐备继续待确认。若有可核对的同版 Check 和规定的覆盖证据，再判齐备或缺口。
5. **验收以代表资产的真实同版记录为准。** 对照同日旧、新版本和当前状态，至少核对三种情况：已有凭证能够重用、版本换掉后旧结果无法套用、上游有缺口时下游仍可显示已更新和待确认。以单资产、单业务日的已有记录为读取单位，记录主要读量、耗时及重试范围。第二阶段既有批量读和两列状态保持原口径。

### 14.2 可复用第三阶段上游结论的 5 项

这五项在样本中已有 Silver 标准化 Check 和对应 Raw 文件指纹。按当前的资金流向读回规则，先确认新取得的是 Silver 当时所用的那版 Raw，再继承齐备。用于验收 2026-11-20 时，也要有该版 Raw 的结果。 [同版 Raw 的取证入口](../../orchestrator/src/orchestrator/defs/daily_data_audit/summary.py#L177)

| 数据集与资产键 | 后续阶段能解决什么 | 查找顺序或验收条件 |
|---|---|---|
| 普通个股资金流向 Silver<br>`silver_moneyflow` | 第三阶段给 Raw 核当日上市沪深京 A 股，涵盖全天停牌与上市首日。 | 对上该版 Raw 的指纹，汇总直接复用现有标准化 Check。 |
| 同花顺概念资金流向 Silver<br>`silver_moneyflow_cnt_ths` | 第三阶段给 Raw 核生效的概念基线。既有增减按已定流程确认。 | 确认该日生效的基线和同版 Raw 通过后，复用 Silver 标准化 Check。 |
| 同花顺行业资金流向 Silver<br>`silver_moneyflow_ind_ths` | 第三阶段给 Raw 核生效的 90 项 881 行业名单。 | 同版 Raw 覆盖通过后，复用 Silver 标准化 Check。 |
| 东方财富个股资金流向 Silver<br>`silver_moneyflow_dc` | 第三阶段给 Raw 核当天上市且有成交的沪深京 A 股。检查还依赖下表的「股票日线 Silver」同日同版证据。 | 顺序是股票日线 Silver、资金流向 Raw、资金流向 Silver。三者对上版本后才确认覆盖。 |
| 东方财富板块资金流向 Silver<br>`silver_moneyflow_ind_dc` | 第三阶段给 Raw 接分类覆盖，第四阶段生成当日生效的行业、地域、概念标准集。 | 标准集与 Raw 覆盖就绪后，对上 Silver 所用 Raw 版本再判。 |

### 14.3 须查发布凭证或补版本记录的 84 项

每行的动作先用于查已有证据。表中提到补记的内容是拟评审的最小范围。原有生产 Check 负责的业务校验继续复用。已有后续阶段供给上游证据时，也要把本行产出和对应输入绑定。

| 数据集与资产键 | 后续阶段能解决什么 | 查找顺序或验收条件 |
|---|---|---|
| 股票基础信息 Raw<br>`raw_tushare_stock_basic` | 第三阶段对股票基础信息 Silver 补转换对账。 | 找当日和上一交易日全状态快照的发布版本、行数和当日 Check。按已确认的全状态行数净增减绝对值 ≤20 条核对。以后留两份参照身份。 |
| 东方财富三级行业层级 Silver<br>`silver_dc_industry_hierarchy` | 既有第三阶段未包含本项的版本记录。 | 找正式层级快照版本、发布所用基线和指定的板块分类参照版本。已有基线和分类范围指纹可作线索，验三者与核心 Check 对应。 |
| 股票日线 Raw<br>`raw_tushare_stock_daily` | 第三阶段可补部分快照或下游依据。本项的同日行情与停牌输入版本仍须单独核实。 | 找当日报价版本、实际使用的上市股票名单与同日停牌证据。复用原 Check 对其适用范围的结论。 |
| 股票日线 Silver<br>`silver_stock_daily` | 第三阶段可补股票生命周期快照的对账。此项同时是东方财富个股资金流向 Raw、日线神奇九转 Raw 等第三阶段检查的先决条件。 | 优先查当日 Silver 及实际使用的生命周期、股票日线 Raw、全日停牌版本。关联原有应有代码对账后才能供下游复用。 |
| 股票复权因子 Raw<br>`raw_tushare_adj_factor` | 第三阶段的生命周期快照对账可提供上游依据。 | 找 Raw 目标文件、当日上市股票生命周期版本和 Silver 覆盖 Check 采用的实际 Raw。复用能证明 Raw 覆盖的证据，全天停牌仍在应有范围内。 |
| 股票复权因子 Silver<br>`silver_adj_factor` | 第三阶段的生命周期快照对账可提供上游依据。 | 找 Silver 目标、原 Check 实际读到的 Raw 及生命周期版本。按原规则验上市股票覆盖及 Raw 标准化。 |
| 股票日线神奇九转 Silver<br>`silver_stock_nineturn_daily` | 第三阶段给 Raw 补应有股票日线代码覆盖，并处理股票身份映射的同版对账。 | 对上 Silver 目标、当日实际 Raw 和身份映射版本。复用原标准化 Check，结合 Raw 的同版覆盖。 |
| 股票日线前复权趋势通道 Gold<br>`gold_stock_daily_trend_channel` | 前复权日线的简化口径只用于该行情文件的日报行。依赖的逐键覆盖仍须有各自的同版证据。 | 找 Gold 输出、当天前复权日线、生命周期和适用前序状态的版本。复用原输入覆盖 Check。 |
| 股票日线前复权趋势通道状态 Gold<br>`gold_stock_daily_trend_channel_state` | 前复权日线的简化口径只用于该行情文件的日报行。依赖的逐键覆盖仍须有各自的同版证据。 | 找状态输出、实际前序状态、生命周期和当日日线版本。绑定同次趋势通道输入覆盖 Check，复用它核到的承接范围。 |
| 股票日线前复权九转 Gold<br>`gold_stock_daily_qfq_nineturn` | 前复权日线的简化口径只用于该行情文件的日报行。依赖的逐键覆盖仍须有各自的同版证据。 | 已有源文件指纹可用。找当天九转输出版本，对上实际日线源和已有键对账。 |
| 东方财富板块日线技术指标 Gold<br>`gold_dc_daily_technical` | 第三阶段的技术指标对账针对本机 ClickHouse 交付。此项先依赖实际用到的板块日线 Silver 证据。 | 找 Gold 输出和 Check 所用同日板块日线 Silver 版本，复用原有业务键对账。 |
| 指数日线 Raw<br>`raw_index_daily` | 既有第三阶段未包含本项的版本记录。 | 保留发布已有的应有名单指纹和代码覆盖。找该次目标文件版本，确认指数日线与此批名单和覆盖 Check 对应。 |
| 指数日线 Silver<br>`silver_index_daily` | 既有第三阶段未包含本项的版本记录。 | 找目标文件版本和实际读取的同日 Raw 版本。原 Check 对实有 Raw 的转换结论供复用，原始覆盖由 Raw 证明。 |
| 主要指数量化结构 Gold<br>`gold_major_index_quantitative_structure` | 既有第三阶段未包含本项的版本记录。 | 找所选日一行计算结果的正式产出版本，与完成 Check 绑定。按已确认的当日计算成功口径判定，无事件仍可通过。 |
| 主要指数日线九转 Gold<br>`gold_major_index_daily_nineturn` | 既有第三阶段未包含本项的版本记录。 | 找九转目标版本，核对已存的源指纹是否对上实际用到的主要指数日线 Gold。复用原业务键对账。 |
| 东方财富板块成分 Silver<br>`silver_dc_member` | 既有第三阶段未包含本项的版本记录。 | 先找样本当日已通过核心 Check 对应的正式 Silver 文件版本。能核实则按既定口径通过。往后补记正式目标身份，沿用成分的现有 Check。 |
| 东方财富板块行情 Raw<br>`raw_tushare_dc_daily` | 第四阶段可提供相应日期的板块分类标准。先核它是否与原 Check 使用的分类版本相同。 | 找目标和用于核验的当日分类 Raw 版本，复用现有缺行情、合法等待等结论。 |
| 东方财富板块行情 Silver<br>`silver_dc_daily` | 第四阶段可提供相应日期的板块分类标准。先核它是否与原 Check 使用的分类版本相同。 | 先核样本日分类 Silver 是否已经实际交付及其版本。旧 Check 因读不到参照失败。用可绑定的行情 Silver、分类 Silver 及本次转换所用 Raw 的凭证和有效 Check 重判。 |
| 主要指数日线 Gold<br>`gold_market_major_indices_daily` | 既有第三阶段未包含本项的版本记录。 | 找正式目标发布身份，把它绑定到当日固定主要指数名单和排序 Check。保留该次输入日线版本，以便解释结果和供下游复用。 |
| 市场宽度 Gold<br>`gold_market_breadth_daily` | 通过股票日线链依赖已核验的同版股票日线 Silver。 | 找正式 Gold 输出与实际股票日线 Silver 文件版本，再复用原汇总对账。 |
| 股票涨跌幅分布 Gold<br>`gold_stock_return_distribution` | 通过股票日线链依赖已核验的同版股票日线 Silver。 | 找涨跌幅分布当日输出与实际股票日线 Silver 版本，复用原投影和汇总对账。 |
| 财富端市场成交额 Gold<br>`gold_wealth_market_turnover` | 第三阶段可提供五个实际使用的股票分钟行情 Silver 的覆盖依据。股票日线 Silver 仍按本表处理。 | 找同日五频输入、股票日线输入和成交额 Gold 正式发布版本。复用已有汇总对账，只有路径和统计时仍待确认。 |
| 本机 ClickHouse 市场宽度<br>`ch_share_fact_market_breadth_daily` | 第三阶段直接补的是另一项本机 ClickHouse 板块日线技术指标。此项等待市场宽度和股票涨跌幅分布两份 Gold 输入。 | 从本机交付凭证找当日写入批次和两份实际 Gold 源版本。已有对账无需重算，确认版本关联后才复用。 |
| 指数技术因子 Raw<br>`raw_tushare_idx_factor_pro` | 既有第三阶段未包含本项的版本记录。 | 找该日 Raw 正式输出身份和当时采用的有效范围，与原覆盖和键 Check 关联。 |
| 指数技术因子 Silver<br>`silver_index_factor_pro` | 既有第三阶段未包含本项的版本记录。 | 找 Silver 正式输出和实际 Raw 版本，复用原有效名单和转换 Check。 |
| 股票前复权 1 分钟行情 Gold<br>`gold_stk_mins_qfq_1m` | 第三阶段补实际采用的股票分钟行情 Silver 常规覆盖。 现行输入合同使用 1 分钟 Silver。 | 按 §5.1 复用上游当日齐备及 Gold 的同日成功任务和文件交付。 |
| 股票前复权 5 分钟行情 Gold<br>`gold_stk_mins_qfq_5m` | 第三阶段补实际采用的股票分钟行情 Silver 常规覆盖。 现行输入合同使用 1 分钟 Silver。 | 按 §5.1 复用上游当日齐备及 Gold 的同日成功任务和文件交付。 |
| 股票前复权 15 分钟行情 Gold<br>`gold_stk_mins_qfq_15m` | 第三阶段补实际采用的股票分钟行情 Silver 常规覆盖。 现行输入合同使用 5 分钟 Silver。 | 按 §5.1 复用上游当日齐备及 Gold 的同日成功任务和文件交付。 |
| 股票前复权 30 分钟行情 Gold<br>`gold_stk_mins_qfq_30m` | 第三阶段补实际采用的股票分钟行情 Silver 常规覆盖。 现行输入合同使用 5 分钟 Silver。 | 按 §5.1 复用上游当日齐备及 Gold 的同日成功任务和文件交付。 |
| 股票前复权 60 分钟行情 Gold<br>`gold_stk_mins_qfq_60m` | 第三阶段补实际采用的股票分钟行情 Silver 常规覆盖。 现行输入合同使用 30 分钟 Silver。 | 按 §5.1 复用上游当日齐备及 Gold 的同日成功任务和文件交付。 |
| 股票前复权 90 分钟行情 Gold<br>`gold_stk_mins_qfq_90m` | 第三阶段补实际采用的股票分钟行情 Silver 常规覆盖。 现行输入合同使用 30 分钟 Silver。 | 按 §5.1 复用上游当日齐备及 Gold 的同日成功任务和文件交付。 |
| 股票前复权 120 分钟行情 Gold<br>`gold_stk_mins_qfq_120m` | 第三阶段补实际采用的股票分钟行情 Silver 常规覆盖。 现行输入合同使用 60 分钟 Silver。 | 按 §5.1 复用上游当日齐备及 Gold 的同日成功任务和文件交付。 |
| 股票前复权 30 分钟九转 Gold<br>`gold_stk_mins_qfq_nineturn_30m` | 依赖同日 30 分钟前复权 Gold。第三阶段补实际采用的股票分钟行情 Silver 常规覆盖。 | 找 30 分钟九转目标发布凭证，与已有源指纹、同频前复权行情和原键对账绑定。 |
| 股票前复权 60 分钟九转 Gold<br>`gold_stk_mins_qfq_nineturn_60m` | 依赖同日 60 分钟前复权 Gold。第三阶段补实际采用的股票分钟行情 Silver 常规覆盖。 | 找 60 分钟九转目标发布凭证，与已有源指纹、同频前复权行情和原键对账绑定。 |
| 股票前复权 90 分钟九转 Gold<br>`gold_stk_mins_qfq_nineturn_90m` | 依赖同日 90 分钟前复权 Gold。第三阶段补实际采用的股票分钟行情 Silver 常规覆盖。 | 找 90 分钟九转目标发布凭证，与已有源指纹、同频前复权行情和原键对账绑定。 |
| 股票前复权 120 分钟九转 Gold<br>`gold_stk_mins_qfq_nineturn_120m` | 依赖同日 120 分钟前复权 Gold。第三阶段补实际采用的股票分钟行情 Silver 常规覆盖。 | 找 120 分钟九转目标发布凭证，与已有源指纹、同频前复权行情和原键对账绑定。 |
| 股票前复权 1 分钟 MACD/KDJ 指标 Gold<br>`gold_stk_mins_qfq_macd_kdj_1m` | 依赖同日 1 分钟前复权 Gold。第三阶段补实际采用的股票分钟行情 Silver 常规覆盖。 | 找 1 分钟指标年文件本次正式提升凭证及所用前复权版本。复用该日同频股票代码覆盖与总行数结果。 |
| 股票前复权 5 分钟 MACD/KDJ 指标 Gold<br>`gold_stk_mins_qfq_macd_kdj_5m` | 依赖同日 5 分钟前复权 Gold。第三阶段补实际采用的股票分钟行情 Silver 常规覆盖。 | 找 5 分钟指标年文件本次正式提升凭证及所用前复权版本。复用该日同频股票代码覆盖与总行数结果。 |
| 股票前复权 15 分钟 MACD/KDJ 指标 Gold<br>`gold_stk_mins_qfq_macd_kdj_15m` | 依赖同日 15 分钟前复权 Gold。第三阶段补实际采用的股票分钟行情 Silver 常规覆盖。 | 找 15 分钟指标年文件本次正式提升凭证及所用前复权版本。复用该日同频股票代码覆盖与总行数结果。 |
| 股票前复权 30 分钟 MACD/KDJ 指标 Gold<br>`gold_stk_mins_qfq_macd_kdj_30m` | 依赖同日 30 分钟前复权 Gold。第三阶段补实际采用的股票分钟行情 Silver 常规覆盖。 | 找 30 分钟指标年文件本次正式提升凭证及所用前复权版本。复用该日同频股票代码覆盖与总行数结果。 |
| 股票前复权 60 分钟 MACD/KDJ 指标 Gold<br>`gold_stk_mins_qfq_macd_kdj_60m` | 依赖同日 60 分钟前复权 Gold。第三阶段补实际采用的股票分钟行情 Silver 常规覆盖。 | 找 60 分钟指标年文件本次正式提升凭证及所用前复权版本。复用该日同频股票代码覆盖与总行数结果。 |
| 股票前复权 90 分钟 MACD/KDJ 指标 Gold<br>`gold_stk_mins_qfq_macd_kdj_90m` | 依赖同日 90 分钟前复权 Gold。第三阶段补实际采用的股票分钟行情 Silver 常规覆盖。 | 找 90 分钟指标年文件本次正式提升凭证及所用前复权版本。复用该日同频股票代码覆盖与总行数结果。 |
| 股票前复权 120 分钟 MACD/KDJ 指标 Gold<br>`gold_stk_mins_qfq_macd_kdj_120m` | 依赖同日 120 分钟前复权 Gold。第三阶段补实际采用的股票分钟行情 Silver 常规覆盖。 | 找 120 分钟指标年文件本次正式提升凭证及所用前复权版本。复用该日同频股票代码覆盖与总行数结果。 |
| 通用指数 1 分钟行情 Gold<br>`gold_index_mins_1m` | 第五阶段可提供实际采用的通用指数 1 分钟 Silver 的上游审计结论。 | 先找 1 分钟 Gold 目标和实际 1 分钟 Silver 版本。复用原 Gold 时点与覆盖 Check，等待实际输入齐备。 |
| 通用指数 5 分钟行情 Gold<br>`gold_index_mins_5m` | 第五阶段可提供实际采用的通用指数 1 分钟 Silver 的上游审计结论。 | 先找 5 分钟 Gold 目标和实际 1 分钟 Silver 版本。复用原 Gold 时点与覆盖 Check，等待实际输入齐备。 |
| 通用指数 15 分钟行情 Gold<br>`gold_index_mins_15m` | 第五阶段可提供实际采用的通用指数 5 分钟 Silver 的上游审计结论。 | 先找 15 分钟 Gold 目标和实际 5 分钟 Silver 版本。复用原 Gold 时点与覆盖 Check，等待实际输入齐备。 |
| 通用指数 30 分钟行情 Gold<br>`gold_index_mins_30m` | 第五阶段可提供实际采用的通用指数 5 分钟 Silver 的上游审计结论。 | 先找 30 分钟 Gold 目标和实际 5 分钟 Silver 版本。复用原 Gold 时点与覆盖 Check，等待实际输入齐备。 |
| 通用指数 60 分钟行情 Gold<br>`gold_index_mins_60m` | 第五阶段可提供实际采用的通用指数 30 分钟 Silver 的上游审计结论。 | 先找 60 分钟 Gold 目标和实际 30 分钟 Silver 版本。复用原 Gold 时点与覆盖 Check，等待实际输入齐备。 |
| 通用指数 90 分钟行情 Gold<br>`gold_index_mins_90m` | 第五阶段可提供实际采用的通用指数 30 分钟 Silver 的上游审计结论。 | 先找 90 分钟 Gold 目标和实际 30 分钟 Silver 版本。复用原 Gold 时点与覆盖 Check，等待实际输入齐备。 |
| 通用指数 120 分钟行情 Gold<br>`gold_index_mins_120m` | 第五阶段可提供实际采用的通用指数 60 分钟 Silver 的上游审计结论。 | 先找 120 分钟 Gold 目标和实际 60 分钟 Silver 版本。复用原 Gold 时点与覆盖 Check，等待实际输入齐备。 |
| 主要指数 1 分钟行情 Silver<br>`silver_major_index_mins_1m` | 优先复用已接入的主要指数 Raw 证据。按当次实际来源核原生或合成链。 | 找 1 分钟 Silver 目标版本，并对上其覆盖 Check 与实际输入。发布记录只有名单范围指纹时，继续找正式交付凭证。 |
| 主要指数 5 分钟行情 Silver<br>`silver_major_index_mins_5m` | 优先复用已接入的主要指数 Raw 证据。按当次实际来源核原生或合成链。 | 找 5 分钟 Silver 目标版本，并对上其覆盖 Check 与实际输入。发布记录只有名单范围指纹时，继续找正式交付凭证。 |
| 主要指数 15 分钟行情 Silver<br>`silver_major_index_mins_15m` | 优先复用已接入的主要指数 Raw 证据。按当次实际来源核原生或合成链。 | 找 15 分钟 Silver 目标版本，并对上其覆盖 Check 与实际输入。发布记录只有名单范围指纹时，继续找正式交付凭证。 |
| 主要指数 30 分钟行情 Silver<br>`silver_major_index_mins_30m` | 优先复用已接入的主要指数 Raw 证据。按当次实际来源核原生或合成链。 | 找 30 分钟 Silver 目标版本，并对上其覆盖 Check 与实际输入。发布记录只有名单范围指纹时，继续找正式交付凭证。 |
| 主要指数 60 分钟行情 Silver<br>`silver_major_index_mins_60m` | 优先复用已接入的主要指数 Raw 证据。按当次实际来源核原生或合成链。 | 找 60 分钟 Silver 目标版本，并对上其覆盖 Check 与实际输入。发布记录只有名单范围指纹时，继续找正式交付凭证。 |
| 主要指数 90 分钟行情 Silver<br>`silver_major_index_mins_90m` | 优先复用已接入的主要指数 Raw 证据。按当次实际来源核原生或合成链。 | 找 90 分钟 Silver 目标版本，并对上其覆盖 Check 与实际输入。发布记录只有名单范围指纹时，继续找正式交付凭证。 |
| 主要指数 120 分钟行情 Silver<br>`silver_major_index_mins_120m` | 优先复用已接入的主要指数 Raw 证据。按当次实际来源核原生或合成链。 | 找 120 分钟 Silver 目标版本，并对上其覆盖 Check 与实际输入。发布记录只有名单范围指纹时，继续找正式交付凭证。 |
| 主要指数 1 分钟行情 Gold<br>`gold_major_index_mins_1m` | 按现行输入合同用 1 分钟主要指数行情 Silver。 | 找 1 分钟 Gold 目标与实际 1 分钟 Silver 版本，复用现有按名单及固定时点验键的结果。 |
| 主要指数 5 分钟行情 Gold<br>`gold_major_index_mins_5m` | 按现行输入合同用 1 分钟主要指数行情 Silver。 | 找 5 分钟 Gold 目标与实际 1 分钟 Silver 版本，复用现有按名单及固定时点验键的结果。 |
| 主要指数 15 分钟行情 Gold<br>`gold_major_index_mins_15m` | 按现行输入合同用 5 分钟主要指数行情 Silver。 | 找 15 分钟 Gold 目标与实际 5 分钟 Silver 版本，复用现有按名单及固定时点验键的结果。 |
| 主要指数 30 分钟行情 Gold<br>`gold_major_index_mins_30m` | 按现行输入合同用 5 分钟主要指数行情 Silver。 | 找 30 分钟 Gold 目标与实际 5 分钟 Silver 版本，复用现有按名单及固定时点验键的结果。 |
| 主要指数 60 分钟行情 Gold<br>`gold_major_index_mins_60m` | 按现行输入合同用 30 分钟主要指数行情 Silver。 | 找 60 分钟 Gold 目标与实际 30 分钟 Silver 版本，复用现有按名单及固定时点验键的结果。 |
| 主要指数 90 分钟行情 Gold<br>`gold_major_index_mins_90m` | 按现行输入合同用 30 分钟主要指数行情 Silver。 | 找 90 分钟 Gold 目标与实际 30 分钟 Silver 版本，复用现有按名单及固定时点验键的结果。 |
| 主要指数 120 分钟行情 Gold<br>`gold_major_index_mins_120m` | 按现行输入合同用 60 分钟主要指数行情 Silver。 | 找 120 分钟 Gold 目标与实际 60 分钟 Silver 版本，复用现有按名单及固定时点验键的结果。 |
| 主要指数 5 分钟九转 Gold<br>`gold_major_index_mins_nineturn_5m` | 取同频 5 分钟主要指数行情 Gold 的可复用结论。 | 找 5 分钟九转目标发布版本。对上已有源指纹和同版行情后，复用原有源键覆盖。 |
| 主要指数 15 分钟九转 Gold<br>`gold_major_index_mins_nineturn_15m` | 取同频 15 分钟主要指数行情 Gold 的可复用结论。 | 找 15 分钟九转目标发布版本。对上已有源指纹和同版行情后，复用原有源键覆盖。 |
| 主要指数 30 分钟九转 Gold<br>`gold_major_index_mins_nineturn_30m` | 取同频 30 分钟主要指数行情 Gold 的可复用结论。 | 找 30 分钟九转目标发布版本。对上已有源指纹和同版行情后，复用原有源键覆盖。 |
| 主要指数 60 分钟九转 Gold<br>`gold_major_index_mins_nineturn_60m` | 取同频 60 分钟主要指数行情 Gold 的可复用结论。 | 找 60 分钟九转目标发布版本。对上已有源指纹和同版行情后，复用原有源键覆盖。 |
| 主要指数 90 分钟九转 Gold<br>`gold_major_index_mins_nineturn_90m` | 取同频 90 分钟主要指数行情 Gold 的可复用结论。 | 找 90 分钟九转目标发布版本。对上已有源指纹和同版行情后，复用原有源键覆盖。 |
| 主要指数 120 分钟九转 Gold<br>`gold_major_index_mins_nineturn_120m` | 取同频 120 分钟主要指数行情 Gold 的可复用结论。 | 找 120 分钟九转目标发布版本。对上已有源指纹和同版行情后，复用原有源键覆盖。 |
| 主要指数 1 分钟技术指标 Gold<br>`gold_major_index_mins_technical_1m` | 依赖实际用到的主要指数 1 分钟 Gold 行情。 | 找 1 分钟指标目标及同频实际输入的版本。绑定现有源键覆盖及预热 Check，按其日内范围判。 |
| 主要指数 5 分钟技术指标 Gold<br>`gold_major_index_mins_technical_5m` | 依赖实际用到的主要指数 5 分钟 Gold 行情。 | 找 5 分钟指标目标及同频实际输入的版本。绑定现有源键覆盖及预热 Check，按其日内范围判。 |
| 主要指数 15 分钟技术指标 Gold<br>`gold_major_index_mins_technical_15m` | 依赖实际用到的主要指数 15 分钟 Gold 行情。 | 找 15 分钟指标目标及同频实际输入的版本。绑定现有源键覆盖及预热 Check，按其日内范围判。 |
| 主要指数 30 分钟技术指标 Gold<br>`gold_major_index_mins_technical_30m` | 依赖实际用到的主要指数 30 分钟 Gold 行情。 | 找 30 分钟指标目标及同频实际输入的版本。绑定现有源键覆盖及预热 Check，按其日内范围判。 |
| 主要指数 60 分钟技术指标 Gold<br>`gold_major_index_mins_technical_60m` | 依赖实际用到的主要指数 60 分钟 Gold 行情。 | 找 60 分钟指标目标及同频实际输入的版本。绑定现有源键覆盖及预热 Check，按其日内范围判。 |
| 主要指数 90 分钟技术指标 Gold<br>`gold_major_index_mins_technical_90m` | 依赖实际用到的主要指数 90 分钟 Gold 行情。 | 找 90 分钟指标目标及同频实际输入的版本。绑定现有源键覆盖及预热 Check，按其日内范围判。 |
| 主要指数 120 分钟技术指标 Gold<br>`gold_major_index_mins_technical_120m` | 依赖实际用到的主要指数 120 分钟 Gold 行情。 | 找 120 分钟指标目标及同频实际输入的版本。绑定现有源键覆盖及预热 Check，按其日内范围判。 |
| 主要指数 1 分钟技术指标状态 Gold<br>`gold_major_index_mins_technical_state_1m` | 依赖实际用到的主要指数 1 分钟 Gold 行情及适用前序状态。 | 找 1 分钟状态目标和当日及适用前序输入的版本。复用原状态代码和最后时点 Check。 |
| 主要指数 5 分钟技术指标状态 Gold<br>`gold_major_index_mins_technical_state_5m` | 依赖实际用到的主要指数 5 分钟 Gold 行情及适用前序状态。 | 找 5 分钟状态目标和当日及适用前序输入的版本。复用原状态代码和最后时点 Check。 |
| 主要指数 15 分钟技术指标状态 Gold<br>`gold_major_index_mins_technical_state_15m` | 依赖实际用到的主要指数 15 分钟 Gold 行情及适用前序状态。 | 找 15 分钟状态目标和当日及适用前序输入的版本。复用原状态代码和最后时点 Check。 |
| 主要指数 30 分钟技术指标状态 Gold<br>`gold_major_index_mins_technical_state_30m` | 依赖实际用到的主要指数 30 分钟 Gold 行情及适用前序状态。 | 找 30 分钟状态目标和当日及适用前序输入的版本。复用原状态代码和最后时点 Check。 |
| 主要指数 60 分钟技术指标状态 Gold<br>`gold_major_index_mins_technical_state_60m` | 依赖实际用到的主要指数 60 分钟 Gold 行情及适用前序状态。 | 找 60 分钟状态目标和当日及适用前序输入的版本。复用原状态代码和最后时点 Check。 |
| 主要指数 90 分钟技术指标状态 Gold<br>`gold_major_index_mins_technical_state_90m` | 依赖实际用到的主要指数 90 分钟 Gold 行情及适用前序状态。 | 找 90 分钟状态目标和当日及适用前序输入的版本。复用原状态代码和最后时点 Check。 |
| 主要指数 120 分钟技术指标状态 Gold<br>`gold_major_index_mins_technical_state_120m` | 依赖实际用到的主要指数 120 分钟 Gold 行情及适用前序状态。 | 找 120 分钟状态目标和当日及适用前序输入的版本。复用原状态代码和最后时点 Check。 |

当前代码记载了股票前复权分钟行情、九转和 MACD/KDJ 生产时的逐文件提升凭证。股票分钟前复权 Gold 的日报按 §5.1 复用同日成功交付，逐文件凭证仍供原生产恢复使用。以下取证要求适用于依赖逐键证据的九转和 MACD/KDJ。优先查对应运行是否还保留这些记录，确认记录指向正式目标、发布完成、包含该日及频度并能对应 Check。凭证是否还在，以及是否足以绑定当次输入，留待获准后对所选日核实。 [前复权分钟发布凭证](../../orchestrator/src/orchestrator/defs/io/stk_mins_qfq_publication.py#L73) · [Gold 行情实际输入频度](../../orchestrator/src/orchestrator/defs/run_contracts/cn_a_derived_minute_bars.py#L11)

### 14.4 同花顺个股资金流向交付复核（2 项）

单独用 **2026-11-19** 验这两项的交付和同版证据。11 月 20 日仍是第 13 节全量盘点的业务日。运营已说明 11 月 20 日源端缺码较多，未达到提交更新任务的条件。 [现有同花顺个股资金流向流程](../../orchestrator/src/orchestrator/defs/sensors/moneyflow_ths_sensor.py)

11 月 22 日 17:20（上海时间）只读复核。11 月 19 日的 Raw、Silver 都在 11 月 21 日正式补交，分别是 10:26:34、10:27:12。两层各 5,218 行，对应正式文件的 SHA-256 与 DG 发布记录相符。两条 Check 均通过，分别绑定物化 `8296396` 和 `8296424`。Silver 记录的 Raw 输入指纹与本次核对的 Raw 一致。 [现有交付与文件指纹核验](../../orchestrator/src/orchestrator/defs/asset_guards/moneyflow_delivery_readiness.py#L56)

| 数据集与资产键 | 11 月 19 日复核结论 | 后续要补的证据 |
|---|---|---|
| 同花顺个股资金流向 Raw<br>`raw_tushare_moneyflow_ths` | 已更新。该次生产记录的最终缺码列表为空。正式发布和源端凭证均未保存可读回的当批沪深应有名单版本，齐备仍待确认。 | 先查能否找到此次实际使用的冻结名单凭证。以后可在现有发布过程中保存实际名单指纹及其依据，和最终缺码结果、正式文件版本一起复用。 |
| 同花顺个股资金流向 Silver<br>`silver_moneyflow_ths` | 已更新。标准化 Check 证明与同版 Raw 一致，齐备仍待确认。 | Raw 覆盖证据齐全后即可结合该版标准化 Check 判定。 |

五项上游复用继续按现有阶段排期。其余项先按上表找证据，包括同花顺个股资金流向 11 月 19 日的当批应有名单凭证。查实仍需补充生产记录的，再逐组评审具体字段与开销。历史日期能确认多少，以实际读回的证据为准。

## 15. 首份正式日报的 86 项版本待确认复核（待 Review）

2026-11-20 业务日的日报于 2026-11-23 09:47 生成。以下只核日报中原因是「已有产出，暂不能把齐备结论绑定到这版产出」的 86 行。第 14 节保留第二阶段的原盘点和凭证处理讨论。本节是对这 86 行的最新逐项裁定，以已确认的业务口径为据。 [正式日报运行记录](http://127.0.0.1:3000/runs/48470cfd-7cdf-41c3-89e4-11ba16fe5f37) · [逐项口径](dagster-daily-data-audit-rules-review-v1.md)

用日报保存的编号只读回查 86 条正式发布和 212 条 Check。每条 Check 都在其对应产出所在的运行中执行，DG 的 Check 目标字段也指向那条发布。85 项的原 Check 全通过且生产任务成功。东方财富板块行情 Silver 的 Check 和任务均失败。另核对上一交易日股票基础信息及两天的任务终态，并精确读取十份股票分钟线正式提升凭证。日期、频度和目标路径均与对应发布一致。本轮只读记录与凭证，行情文件内容读取、DG 任务触发和日更检查改动均为零。

| 逐项裁定 | 项数 | 日报用什么处理 |
|---|---:|---|
| 已有证据足以判断本行 | 30 | 使用原 Check 关联的那次 DG 发布及对应资产的已定业务规则。当前汇总代码缺少对应入口或先被通用文件版本判断拦住。 |
| 缺满足已定口径的检查结果 | 16 | 4 项股票基础快照、1 项九转 Raw、10 项股票分钟线 Raw/Silver 和 1 项本机 ClickHouse。读取第 5 节已经接入的新版 Check 或生产统计。 |
| 缺实际输入关联或上游齐备结论 | 39 | 继续复用已有对账。先找这次实际使用的输入及正式发布凭证，再取对应上游结果。 |
| 已有 Check 失败 | 1 | 东方财富板块行情 Silver。先核当日分类参照及其后可用的 Check。 |

30 + 16 + 39 + 1 = 86。编号沿用这 86 行在当日报告中的顺序。表中发布编号是 DG 产出事件编号，Check 编号是 DG 检查执行记录编号，可追溯至报告中的明细。

### 15.1 已有证据足以判断本行（30 项）

按第 5.1 节和逐资产规则复用。主要指数分钟线使用各层自己生效的名单与时点合同。主要指数分钟技术指标状态使用已定的状态行、最后时点和连续性检查。固定快照使用有效的最近一次发布。 [股票日线范围 Check](../../orchestrator/src/orchestrator/defs/checks/stock_daily_checks.py#L1036) · [主要指数分钟线质量规则](../../orchestrator/src/orchestrator/defs/io/major_index_mins_quality.py#L441) · [主要指数分钟技术指标状态 Check](../../orchestrator/src/orchestrator/defs/checks/major_index_mins_technical_checks.py#L249)

股票基础信息 Raw 的计数规则和东方财富板块成分 Silver 的原 Check 复用已经有对应分支，当前均被通用文件版本要求拦住。其余 28 项还需在日报接入各自规则，单独补一个文件摘要也不会触发判定。处理范围是这一版发布的日报结论，下游读取实际文件时继续遵守第 3.2 节的版本匹配。 [现有计数与复用入口](../../orchestrator/src/orchestrator/defs/daily_data_audit/summary.py#L822) · [现有板块成分分支](../../orchestrator/src/orchestrator/defs/daily_data_audit/summary.py#L432)

| 编号 | 数据集 | 当次发布 / Check 记录编号 | 已有记录证明什么 | 日报处理 |
|---:|---|---|---|---|
| 1 | 股票基础信息 Raw<br>`raw_tushare_stock_basic` | 8260541 / 1847842、1847843 | 19 日和 20 日都按 L/D/P/G 全状态请求，各 5,924 条，两日任务与合同、主键 Check 均通过。前一日发布 `8226465`。 | 用两次实际发布和检查记录比较，净变化 0 条，符合已定的 20 条以内口径。 |
| 6 | 东方财富三级行业层级 Silver<br>`silver_dc_industry_hierarchy` | 6844063 / 1526801 | 固定基线和指定的 2026-07-31 板块分类参照已核双向关系，输出 496 个节点，差异为 0。发布保留参照日期和范围指纹。 | 沿用该有效快照的原核心 Check。11 月 20 日更新列仍为「无需更新」。 |
| 7 | A 股股票日线行情 Raw<br>`raw_tushare_stock_daily` | 8260823 / 1847860、1847861、1847863、1847862 | 当次应交易股票行数和双向代码覆盖两条规则均通过。原 Check 读取股票基础信息 Silver 和同日最终停牌。 | 按本次原 Check 的当前上市股票范围判当日产出齐备。 |
| 10 | A 股股票日线行情 Silver<br>`silver_stock_daily` | 8260883 / 1847864、1847865、1847869、1847866、1847868、1847867 | 生命周期、交易分区和应交易名单 Check 通过。5,580 只上市股，剔除 8 只全天停牌，应有与实有均为 5,572 只，缺码、多码均为 0。 | 判当次股票日线覆盖通过。需要读取实际日线版本的下游继续核其输入身份。 |
| 31 | 指数日线行情 Raw<br>`raw_index_daily` | 8295391 / 1861327、1861328 | 交付记录保留当时的登记名单范围指纹。当天应有和实有均为 820 个代码，覆盖 Check 缺码、多码均为 0。 | 仅按本次登记范围确认齐备。 |
| 40 | 主要指数 1 分钟线 Silver<br>`silver_major_index_mins_1m` | 8261384 / 1847897 | 当次核心 Check 按有效名单和本频度合同核代码、时点及键差异。本频度 10 个约定指数，实核 2,410 行，失败 0 行。 | 按本层合同确认齐备，使用原检查所覆盖的正常时段和合法例外。 |
| 41 | 主要指数 5 分钟线 Silver<br>`silver_major_index_mins_5m` | 8261392 / 1847899 | 当次核心 Check 按有效名单和本频度合同核代码、时点及键差异。本频度 10 个约定指数，实核 490 行，失败 0 行。 | 按本层合同确认齐备，使用原检查所覆盖的正常时段和合法例外。 |
| 42 | 主要指数 15 分钟线 Silver<br>`silver_major_index_mins_15m` | 8261380 / 1847896 | 当次核心 Check 按有效名单和本频度合同核代码、时点及键差异。本频度 10 个约定指数，实核 170 行，失败 0 行。 | 按本层合同确认齐备，使用原检查所覆盖的正常时段和合法例外。 |
| 43 | 主要指数 30 分钟线 Silver<br>`silver_major_index_mins_30m` | 8261388 / 1847898 | 当次核心 Check 按有效名单和本频度合同核代码、时点及键差异。本频度 10 个约定指数，实核 90 行，失败 0 行。 | 按本层合同确认齐备，使用原检查所覆盖的正常时段和合法例外。 |
| 44 | 主要指数 60 分钟线 Silver<br>`silver_major_index_mins_60m` | 8261396 / 1847900 | 当次核心 Check 按有效名单和本频度合同核代码、时点及键差异。本频度 10 个约定指数，实核 50 行，失败 0 行。 | 按本层合同确认齐备，使用原检查所覆盖的正常时段和合法例外。 |
| 45 | 主要指数 90 分钟线 Silver<br>`silver_major_index_mins_90m` | 8261420 / 1847901 | 当次核心 Check 按有效名单和本频度合同核代码、时点及键差异。本频度 10 个约定指数，实核 30 行，失败 0 行。 | 按本层合同确认齐备，使用原检查所覆盖的正常时段和合法例外。 |
| 46 | 主要指数 120 分钟线 Silver<br>`silver_major_index_mins_120m` | 8261424 / 1847895 | 当次核心 Check 按有效名单和本频度合同核代码、时点及键差异。本频度 10 个约定指数，实核 20 行，失败 0 行。 | 按本层合同确认齐备，使用原检查所覆盖的正常时段和合法例外。 |
| 47 | 主要指数 1 分钟线 Gold<br>`gold_major_index_mins_1m` | 8261634 / 1847915 | 当次核心 Check 按有效名单和本频度合同核代码、时点及键差异。本频度 10 个约定指数，实核 2,410 行，失败 0 行。 | 按本层合同确认齐备，使用原检查所覆盖的正常时段和合法例外。 |
| 48 | 主要指数 5 分钟线 Gold<br>`gold_major_index_mins_5m` | 8261642 / 1847917 | 当次核心 Check 按有效名单和本频度合同核代码、时点及键差异。本频度 10 个约定指数，实核 480 行，失败 0 行。 | 按本层合同确认齐备，使用原检查所覆盖的正常时段和合法例外。 |
| 49 | 主要指数 15 分钟线 Gold<br>`gold_major_index_mins_15m` | 8261630 / 1847914 | 当次核心 Check 按有效名单和本频度合同核代码、时点及键差异。本频度 10 个约定指数，实核 160 行，失败 0 行。 | 按本层合同确认齐备，使用原检查所覆盖的正常时段和合法例外。 |
| 50 | 主要指数 30 分钟线 Gold<br>`gold_major_index_mins_30m` | 8261638 / 1847916 | 当次核心 Check 按有效名单和本频度合同核代码、时点及键差异。本频度 10 个约定指数，实核 80 行，失败 0 行。 | 按本层合同确认齐备，使用原检查所覆盖的正常时段和合法例外。 |
| 51 | 主要指数 60 分钟线 Gold<br>`gold_major_index_mins_60m` | 8261646 / 1847918 | 当次核心 Check 按有效名单和本频度合同核代码、时点及键差异。本频度 10 个约定指数，实核 40 行，失败 0 行。 | 按本层合同确认齐备，使用原检查所覆盖的正常时段和合法例外。 |
| 52 | 主要指数 90 分钟线 Gold<br>`gold_major_index_mins_90m` | 8261650 / 1847919 | 当次核心 Check 按有效名单和本频度合同核代码、时点及键差异。本频度 10 个约定指数，实核 30 行，失败 0 行。 | 按本层合同确认齐备，使用原检查所覆盖的正常时段和合法例外。 |
| 53 | 主要指数 120 分钟线 Gold<br>`gold_major_index_mins_120m` | 8261626 / 1847913 | 当次核心 Check 按有效名单和本频度合同核代码、时点及键差异。本频度 10 个约定指数，实核 20 行，失败 0 行。 | 按本层合同确认齐备，使用原检查所覆盖的正常时段和合法例外。 |
| 54 | 主要指数量化结构 Gold<br>`gold_major_index_quantitative_structure` | 8262444 / 1847997、1847996 | 对应当次发布的计算完成 Check 验证唯一一行且 success=true，结果合同也通过。 | 按已定口径判当天完成。成功计算但零事件同样通过。 |
| 63 | 东方财富板块成分 Silver<br>`silver_dc_member` | 8294858 / 1861308 | 同次核心 Check 通过，实核 104,566 行，失败 0 行。 | 按已定规则复用核心 Check，详情保留该检查结论。 |
| 65 | 主要指数日线行情 Gold<br>`gold_market_major_indices_daily` | 8295547 / 1861337、1861340、1861339、1861338 | 当日固定名单 11 个代码，名单覆盖、日期、合同及排序检查通过。 | 仅确认本次适用的固定主要指数名单。 |
| 71 | 指数技术因子（专业版）Raw<br>`raw_tushare_idx_factor_pro` | 8260334 / 1847825、1847828、1847826、1847829 | 当日有效名单 11 个，应有、实有一致，缺码、多码均为 0，选择对账和其他原 Check 通过。 | 按本次有效指数技术因子名单确认齐备。 |
| 80 | 主要指数 1 分钟技术指标状态 Gold<br>`gold_major_index_mins_technical_state_1m` | 8261791 / 1847971、1847972、1847973、1847970 | 合同、固定名单覆盖、最后时点和必要的递推连续性四项均通过，共 10 条状态。 | 确认这次状态行的齐备。下游若要复用实际读取的状态，继续匹配对应文件。 |
| 81 | 主要指数 5 分钟技术指标状态 Gold<br>`gold_major_index_mins_technical_state_5m` | 8261803 / 1847979、1847980、1847981、1847978 | 合同、固定名单覆盖、最后时点和必要的递推连续性四项均通过，共 10 条状态。 | 确认这次状态行的齐备。下游若要复用实际读取的状态，继续匹配对应文件。 |
| 82 | 主要指数 15 分钟技术指标状态 Gold<br>`gold_major_index_mins_technical_state_15m` | 8261785 / 1847967、1847968、1847969、1847966 | 合同、固定名单覆盖、最后时点和必要的递推连续性四项均通过，共 10 条状态。 | 确认这次状态行的齐备。下游若要复用实际读取的状态，继续匹配对应文件。 |
| 83 | 主要指数 30 分钟技术指标状态 Gold<br>`gold_major_index_mins_technical_state_30m` | 8261797 / 1847975、1847976、1847977、1847974 | 合同、固定名单覆盖、最后时点和必要的递推连续性四项均通过，共 10 条状态。 | 确认这次状态行的齐备。下游若要复用实际读取的状态，继续匹配对应文件。 |
| 84 | 主要指数 60 分钟技术指标状态 Gold<br>`gold_major_index_mins_technical_state_60m` | 8261809 / 1847983、1847984、1847985、1847982 | 合同、固定名单覆盖、最后时点和必要的递推连续性四项均通过，共 10 条状态。 | 确认这次状态行的齐备。下游若要复用实际读取的状态，继续匹配对应文件。 |
| 85 | 主要指数 90 分钟技术指标状态 Gold<br>`gold_major_index_mins_technical_state_90m` | 8261815 / 1847987、1847988、1847989、1847986 | 合同、固定名单覆盖、最后时点和必要的递推连续性四项均通过，共 10 条状态。 | 确认这次状态行的齐备。下游若要复用实际读取的状态，继续匹配对应文件。 |
| 86 | 主要指数 120 分钟技术指标状态 Gold<br>`gold_major_index_mins_technical_state_120m` | 8261779 / 1847963、1847964、1847965、1847962 | 合同、固定名单覆盖、最后时点和必要的递推连续性四项均通过，共 10 条状态。 | 确认这次状态行的齐备。下游若要复用实际读取的状态，继续匹配对应文件。 |

### 15.2 缺满足已定口径的检查结果（16 项）

按第 5.2、5.4 节读取对应的新版检查结果。股票分钟线十份已提升凭证与对应发布的运行、目标、日期和频度一致，旧凭证只有原导入或转换统计，没有新版约定覆盖结论。本轮核对的是凭证记录。1 分钟 Raw 的正式发布是 1,355,460 根，包含盘后和全天停牌占位。Silver 发布 1,342,852 根。既有分区实物抽验见第 5.4 节，日报要用同日同频已记录的规则证据。 [现有正式发布凭证](../../orchestrator/src/orchestrator/defs/io/minute_partition_writer.py#L237) · [股票分钟线覆盖规则](#52-生产时补证据的-33-项)

| 编号 | 数据集 | 当次发布 / Check 记录编号 | 已有记录证明什么 | 日报处理 |
|---:|---|---|---|---|
| 2 | 股票基础信息 Silver<br>`silver_stock_basic` | 8260698 / 1847851、1847853、1847852 | 合同、唯一键及当前上市人民币股值域通过，发布记录为 5,580 行。 | 缺本次 Raw 投影和 Silver 的逐代码双向结果。读取已接入的快照投影 Check 证据。 |
| 3 | 股票生命周期 Silver<br>`silver_stock_lifecycle` | 8260697 / 1847854、1847856、1847855 | 键、合同和上市退市日期约束通过，发布记录为 5,924 行。 | 缺当次 Raw 与 Silver 的代码、上市日、退市日、状态投影对账。读取已接入的快照 Check 证据。 |
| 4 | 股票曾用名 Silver<br>`silver_namechange` | 8260774 / 1847857、1847859、1847858 | 日期区间合法、键唯一，产出 12,231 行。 | 缺本次 Raw 曾用名、股票基础信息及正式身份种子的有效事件和区间投影对账。 |
| 5 | 股票身份映射 Silver<br>`silver_stock_identity_map` | 8261016 / 1847874、1847875、1847876 | 键和引用域通过，发布记录含现有生命周期自映射数及种子数。 | 缺同次生命周期自映射及历史映射有效边界的全范围对账和参照版本。 |
| 8 | 股票日线神奇九转 Raw<br>`raw_tushare_stk_nineturn` | 8294296 / 1861251、1861250 | 旧 Check 核日期、频度和内容，5,572 行通过。 | 缺当天应有股票日线代码与九转代码的覆盖结果。读取已接入的单日覆盖 Check，同一行数只能作佐证。 |
| 17 | 股票 1 分钟线 Raw<br>`raw_stk_mins_1m` | 8262821 / 1848025、1848026、1848027 | 发布 1,355,460 根。原 Check 核合同、唯一键和数值。正式提升凭证记录目标摘要和当次导入股票名单。 | 缺按实际应交易股票剔除全天停牌、截到 15:00 后的代码及总根数结论。读取已有新版生产统计。 |
| 18 | 股票 5 分钟线 Raw<br>`raw_stk_mins_5m` | 8262829 / 1848031、1848032、1848033 | 发布 275,556 根。原 Check 核合同、唯一键和数值。正式提升凭证记录目标摘要和当次导入股票名单。 | 缺按实际应交易股票剔除全天停牌、截到 15:00 后的代码及总根数结论。读取已有新版生产统计。 |
| 19 | 股票 15 分钟线 Raw<br>`raw_stk_mins_15m` | 8262817 / 1848022、1848023、1848024 | 发布 95,572 根。原 Check 核合同、唯一键和数值。正式提升凭证记录目标摘要和当次导入股票名单。 | 缺按实际应交易股票剔除全天停牌、截到 15:00 后的代码及总根数结论。读取已有新版生产统计。 |
| 20 | 股票 30 分钟线 Raw<br>`raw_stk_mins_30m` | 8262825 / 1848028、1848029、1848030 | 发布 50,576 根。原 Check 核合同、唯一键和数值。正式提升凭证记录目标摘要和当次导入股票名单。 | 缺按实际应交易股票剔除全天停牌、截到 15:00 后的代码及总根数结论。读取已有新版生产统计。 |
| 21 | 股票 60 分钟线 Raw<br>`raw_stk_mins_60m` | 8262833 / 1848034、1848035、1848036 | 发布 28,256 根。原 Check 核合同、唯一键和数值。正式提升凭证记录目标摘要和当次导入股票名单。 | 缺按实际应交易股票剔除全天停牌、截到 15:00 后的代码及总根数结论。读取已有新版生产统计。 |
| 22 | 股票 1 分钟线 Silver<br>`silver_stk_mins_1m` | 8262937 / 1848041、1848042、1848043、1848044 | 发布 1,342,852 根。原 Check 核合同、键、引用与数值。正式提升凭证保留目标摘要和输入文件属性。 | 缺当次转换后代码及总根数结论，并须对应已确认的同频 Raw、日线及实际使用的参照。 |
| 23 | 股票 5 分钟线 Silver<br>`silver_stk_mins_5m` | 8262945 / 1848049、1848050、1848051、1848052 | 发布 273,028 根。原 Check 核合同、键、引用与数值。正式提升凭证保留目标摘要和输入文件属性。 | 缺当次转换后代码及总根数结论，并须对应已确认的5 分钟与 1 分钟 Raw、日线及实际使用的参照。 |
| 24 | 股票 15 分钟线 Silver<br>`silver_stk_mins_15m` | 8262933 / 1848037、1848038、1848039、1848040 | 发布 94,724 根。原 Check 核合同、键、引用与数值。正式提升凭证保留目标摘要和输入文件属性。 | 缺当次转换后代码及总根数结论，并须对应已确认的15 分钟与 1 分钟 Raw、日线及实际使用的参照。 |
| 25 | 股票 30 分钟线 Silver<br>`silver_stk_mins_30m` | 8262941 / 1848045、1848046、1848047、1848048 | 发布 50,148 根。原 Check 核合同、键、引用与数值。正式提升凭证保留目标摘要和输入文件属性。 | 缺当次转换后代码及总根数结论，并须对应已确认的30 分钟与 1 分钟 Raw、日线及实际使用的参照。 |
| 26 | 股票 60 分钟线 Silver<br>`silver_stk_mins_60m` | 8262949 / 1848053、1848054、1848055、1848056 | 发布 27,860 根。原 Check 核合同、键、引用与数值。正式提升凭证保留目标摘要和输入文件属性。 | 缺当次转换后代码及总根数结论，并须对应已确认的60 分钟与 1 分钟 Raw、日线及实际使用的参照。 |
| 70 | 本机 ClickHouse 板块日线技术指标<br>`ch_dc_daily_technical` | 8294914 / 1861310 | 旧 Check 核 1,081 行、日期、唯一键和元数据。 | 缺同次 Gold 文件身份及双方业务键双向差集的原记录。读取已接入的同日新版 Check。 |

### 15.3 缺实际输入关联或上游齐备结论（39 项）

下表列的是日报和本次只读复核尚未取得的证据。已有路径、行数、范围摘要或源指纹仍按原用途保留。用精确的发布与检查编号定位补证据范围。对相对上游的一组，确认实际输入和原 Check 关联后，可以先展示已核对的范围，待上游齐备再给最终结果。可优先从第 14.3 节列出的发布、日志和提升凭证中查同一次记录。

| 编号 | 数据集 | 当次发布 / Check 记录编号 | 已有记录证明什么 | 日报处理 |
|---:|---|---|---|---|
| 9 | 股票日线神奇九转 Silver<br>`silver_stock_nineturn_daily` | 8294425 / 1861262、1861261 | 5,572 行标准化对账通过。 | 先取九转 Raw 当日股票覆盖结果，再对应 Silver 实际读取的 Raw 和身份映射。 |
| 11 | 股票复权因子 Raw<br>`raw_tushare_adj_factor` | 8259953 / 1847738、1847739、1847740 | 5,585 行，Raw 自身有结构、键值和分区结果。Silver 有当天生命周期覆盖通过记录。 | 按已定规则从该次 Silver Check 复用 Raw 覆盖，须能对应实际 Raw、Silver 和生命周期，并确认当次双向对账。 |
| 12 | 股票复权因子 Silver<br>`silver_adj_factor` | 8261065 / 1847877、1847878、1847879、1847880 | 5,585 行，生命周期覆盖与上市状态的 Check 通过。 | 查该版 Silver、当次 Raw 和生命周期身份及 Raw 双向对账记录，按含全天停牌的上市 A 股口径复用。 |
| 13 | 股票日线前复权趋势通道 Gold<br>`gold_stock_daily_trend_channel` | 8261570 / 1847910、1847911 | 5,572 条当日结果，原 Check 核同日日线前复权，联合输入检查还核了 8 条承接状态。 | 对应实际前复权日线、生命周期、前序状态及本次结果发布。已有输入覆盖检查继续使用。 |
| 14 | 股票日线前复权趋势通道状态 Gold<br>`gold_stock_daily_trend_channel_state` | 8261568 / 1847912 | 5,580 条状态通过合同 Check。联合输入覆盖结果保存在同链趋势通道结果的 Check 中。 | 找到同次结果与状态发布的关联，并对应当天前复权、生命周期和前序状态后复用联合结果。 |
| 15 | 股票日线前复权九转 Gold<br>`gold_stock_daily_qfq_nineturn` | 8261357 / 1847894 | 5,572 行与读取的前复权源键对账通过，发布带源文件指纹。 | 用该指纹找实际日线前复权输入及其齐备结果，核实九转发布凭证。 |
| 16 | 东方财富板块日线技术指标 Gold<br>`gold_dc_daily_technical` | 8294886 / 1861309 | 1,081 行与板块行情 Silver 核键，差异为 0。 | 先解决该次板块行情 Silver 的分类参照及 Check，再对应指标实际输入。 |
| 27 | 股票 30 分钟前复权九转 Gold<br>`gold_stk_mins_qfq_nineturn_30m` | 8263647 / 1848135 | 44,576 行，原键对账通过，发布已有源指纹。 | 对应实际采用的 30 分钟前复权行情及其齐备结论，查本次九转发布凭证。 |
| 28 | 股票 60 分钟前复权九转 Gold<br>`gold_stk_mins_qfq_nineturn_60m` | 8263651 / 1848136 | 22,288 行，原键对账通过，发布已有源指纹。 | 对应实际采用的 60 分钟前复权行情及其齐备结论，查本次九转发布凭证。 |
| 29 | 股票 90 分钟前复权九转 Gold<br>`gold_stk_mins_qfq_nineturn_90m` | 8263667 / 1848137 | 16,716 行，原键对账通过，发布已有源指纹。 | 对应实际采用的 90 分钟前复权行情及其齐备结论，查本次九转发布凭证。 |
| 30 | 股票 120 分钟前复权九转 Gold<br>`gold_stk_mins_qfq_nineturn_120m` | 8263643 / 1848134 | 11,144 行，原键对账通过，发布已有源指纹。 | 对应实际采用的 120 分钟前复权行情及其齐备结论，查本次九转发布凭证。 |
| 32 | 指数日线行情 Silver<br>`silver_index_daily` | 8295431 / 1861329、1861330、1861332、1861331 | 已有与当天实有 Raw 的代码对账，双方均 820 个，缺码、多码均 0。 | 复用本日 Raw 覆盖时，须确认 Check 读的 Raw 就是已核过的这次发布，原结果仅带 Raw 路径和对账计数。 |
| 33 | 通用指数 1 分钟行情 Gold<br>`gold_index_mins_1m` | 8262659 / 1848013 | 按实有指数和本频度时点验过 127,730 行，原 Check 通过。 | 等待实际输入的通用指数 1 分钟 Silver 的同版齐备，查本次 Gold 及所用 Silver 的发布关联。 |
| 34 | 通用指数 5 分钟行情 Gold<br>`gold_index_mins_5m` | 8262667 / 1848015 | 按实有指数和本频度时点验过 25,440 行，原 Check 通过。 | 等待实际输入的通用指数 1 分钟 Silver 的同版齐备，查本次 Gold 及所用 Silver 的发布关联。 |
| 35 | 通用指数 15 分钟行情 Gold<br>`gold_index_mins_15m` | 8262655 / 1848012 | 按实有指数和本频度时点验过 8,480 行，原 Check 通过。 | 等待实际输入的通用指数 5 分钟 Silver 的同版齐备，查本次 Gold 及所用 Silver 的发布关联。 |
| 36 | 通用指数 30 分钟行情 Gold<br>`gold_index_mins_30m` | 8262663 / 1848014 | 按实有指数和本频度时点验过 4,240 行，原 Check 通过。 | 等待实际输入的通用指数 5 分钟 Silver 的同版齐备，查本次 Gold 及所用 Silver 的发布关联。 |
| 37 | 通用指数 60 分钟行情 Gold<br>`gold_index_mins_60m` | 8262671 / 1848016 | 按实有指数和本频度时点验过 2,120 行，原 Check 通过。 | 等待实际输入的通用指数 30 分钟 Silver 的同版齐备，查本次 Gold 及所用 Silver 的发布关联。 |
| 38 | 通用指数 90 分钟行情 Gold<br>`gold_index_mins_90m` | 8262675 / 1848017 | 按实有指数和本频度时点验过 1,590 行，原 Check 通过。 | 等待实际输入的通用指数 30 分钟 Silver 的同版齐备，查本次 Gold 及所用 Silver 的发布关联。 |
| 39 | 通用指数 120 分钟行情 Gold<br>`gold_index_mins_120m` | 8262651 / 1848011 | 按实有指数和本频度时点验过 1,060 行，原 Check 通过。 | 等待实际输入的通用指数 60 分钟 Silver 的同版齐备，查本次 Gold 及所用 Silver 的发布关联。 |
| 55 | 主要指数日线九转 Gold<br>`gold_major_index_daily_nineturn` | 8295602 / 1861341 | 11 行与所读取的主要指数日线 Gold 键及值对账，发布已有源指纹。 | 将源指纹对应到该次实际采用的主要指数日线 Gold 已核版本，再复用九转检查。 |
| 56 | 主要指数 5 分钟九转 Gold<br>`gold_major_index_mins_nineturn_5m` | 8262165 / 1847993 | 480 行，源键差异为 0，并留有源指纹。 | 将源指纹对应到实际采用的 5 分钟主要指数 Gold 行情及其齐备结论，再复用九转 Check。 |
| 57 | 主要指数 15 分钟九转 Gold<br>`gold_major_index_mins_nineturn_15m` | 8262159 / 1847991 | 160 行，源键差异为 0，并留有源指纹。 | 将源指纹对应到实际采用的 15 分钟主要指数 Gold 行情及其齐备结论，再复用九转 Check。 |
| 58 | 主要指数 30 分钟九转 Gold<br>`gold_major_index_mins_nineturn_30m` | 8262158 / 1847992 | 80 行，源键差异为 0，并留有源指纹。 | 将源指纹对应到实际采用的 30 分钟主要指数 Gold 行情及其齐备结论，再复用九转 Check。 |
| 59 | 主要指数 60 分钟九转 Gold<br>`gold_major_index_mins_nineturn_60m` | 8262166 / 1847994 | 40 行，源键差异为 0，并留有源指纹。 | 将源指纹对应到实际采用的 60 分钟主要指数 Gold 行情及其齐备结论，再复用九转 Check。 |
| 60 | 主要指数 90 分钟九转 Gold<br>`gold_major_index_mins_nineturn_90m` | 8262167 / 1847995 | 30 行，源键差异为 0，并留有源指纹。 | 将源指纹对应到实际采用的 90 分钟主要指数 Gold 行情及其齐备结论，再复用九转 Check。 |
| 61 | 主要指数 120 分钟九转 Gold<br>`gold_major_index_mins_nineturn_120m` | 8262154 / 1847990 | 20 行，源键差异为 0，并留有源指纹。 | 将源指纹对应到实际采用的 120 分钟主要指数 Gold 行情及其齐备结论，再复用九转 Check。 |
| 62 | 东方财富板块行情 Raw<br>`raw_tushare_dc_daily` | 8294596 / 1861279 | 按同日分类核 1,081 个代码，差异、合法等待和无法核实均为 0。 | 该结论以分类为范围。用原记录的对账摘要和正式凭证找当次分类 Raw，齐备结论随有效参照。 |
| 66 | 市场宽度 Gold<br>`gold_market_breadth_daily` | 8260959 / 1847870、1847873、1847872、1847871 | 当日一行，原 Check 按其读取的股票日线 Silver 重算并对账。 | 对应实际使用的当日日线 Silver 齐备结果与该次汇总发布。 |
| 67 | 股票涨跌幅分布 Gold<br>`gold_stock_return_distribution` | 8261123 / 1847881、1847884、1847883、1847882 | 当日一行，原 Check 按其读取的股票日线 Silver 重算并对账。 | 对应实际使用的当日日线 Silver 齐备结果与该次分布发布。 |
| 68 | 财势乾坤市场成交额快照 Gold<br>`gold_wealth_market_turnover` | 8263301 / 1848098 | 当日五个频度结果通过已有成交额对账。 | 对应实际使用的同日股票日线及五频股票分钟线 Silver，查现有发布凭证与上游齐备结论。 |
| 69 | 本机 ClickHouse 市场宽度日表<br>`ch_share_fact_market_breadth_daily` | 8261323 / 1847892、1847893 | 唯一当日汇总行与 Check 读取的两份 Gold 对账通过。 | 查当日写入批次及实际市场宽度、股票涨跌幅分布 Gold 的身份，两份上游齐备后复用。 |
| 72 | 指数技术因子（专业版）Silver<br>`silver_index_factor_pro` | 8260421 / 1847834、1847835、1847833 | 严格名单 11 个，Raw 到 Silver 的键、数值及空值转换检查均通过，已有输入文件路径。 | 按已定口径关联本次实际 Raw 与 Silver，复用现有对账。路径无法证明对应同一次 Raw 发布。 |
| 73 | 主要指数 1 分钟技术指标 Gold<br>`gold_major_index_mins_technical_1m` | 8261789 / 1847932、1847936、1847935、1847933、1847937、1847934 | 2,410 行，六个原 Check 通过，证实目标与所读 Gold 行情的键及预热规则一致。 | 找当次 1 分钟主要指数 Gold 行情及必要预热、前序输入的已有凭证，继承当次实际输入的齐备结论。 |
| 74 | 主要指数 5 分钟技术指标 Gold<br>`gold_major_index_mins_technical_5m` | 8261801 / 1847944、1847948、1847947、1847945、1847949、1847946 | 480 行，六个原 Check 通过，证实目标与所读 Gold 行情的键及预热规则一致。 | 找当次 5 分钟主要指数 Gold 行情及必要预热、前序输入的已有凭证，继承当次实际输入的齐备结论。 |
| 75 | 主要指数 15 分钟技术指标 Gold<br>`gold_major_index_mins_technical_15m` | 8261783 / 1847926、1847930、1847929、1847927、1847931、1847928 | 160 行，六个原 Check 通过，证实目标与所读 Gold 行情的键及预热规则一致。 | 找当次 15 分钟主要指数 Gold 行情及必要预热、前序输入的已有凭证，继承当次实际输入的齐备结论。 |
| 76 | 主要指数 30 分钟技术指标 Gold<br>`gold_major_index_mins_technical_30m` | 8261795 / 1847938、1847942、1847941、1847939、1847943、1847940 | 80 行，六个原 Check 通过，证实目标与所读 Gold 行情的键及预热规则一致。 | 找当次 30 分钟主要指数 Gold 行情及必要预热、前序输入的已有凭证，继承当次实际输入的齐备结论。 |
| 77 | 主要指数 60 分钟技术指标 Gold<br>`gold_major_index_mins_technical_60m` | 8261807 / 1847950、1847954、1847953、1847951、1847955、1847952 | 40 行，六个原 Check 通过，证实目标与所读 Gold 行情的键及预热规则一致。 | 找当次 60 分钟主要指数 Gold 行情及必要预热、前序输入的已有凭证，继承当次实际输入的齐备结论。 |
| 78 | 主要指数 90 分钟技术指标 Gold<br>`gold_major_index_mins_technical_90m` | 8261813 / 1847956、1847960、1847959、1847957、1847961、1847958 | 30 行，六个原 Check 通过，证实目标与所读 Gold 行情的键及预热规则一致。 | 找当次 90 分钟主要指数 Gold 行情及必要预热、前序输入的已有凭证，继承当次实际输入的齐备结论。 |
| 79 | 主要指数 120 分钟技术指标 Gold<br>`gold_major_index_mins_technical_120m` | 8261777 / 1847920、1847924、1847923、1847921、1847925、1847922 | 20 行，六个原 Check 通过，证实目标与所读 Gold 行情的键及预热规则一致。 | 找当次 120 分钟主要指数 Gold 行情及必要预热、前序输入的已有凭证，继承当次实际输入的齐备结论。 |

### 15.4 已有 Check 失败（1 项）

按 11 月 20 日分区只读回查，最新且唯一的这条发布仍关联下表失败记录。该失败指出的是检查参照缺失，不能据此确认行情漏了板块。 [现有板块行情引用检查](../../orchestrator/src/orchestrator/defs/checks/dc_board_silver_checks.py#L353)

| 编号 | 数据集 | 当次发布 / Check 记录编号 | 已有记录证明什么 | 日报处理 |
|---:|---|---|---|---|
| 64 | 东方财富板块行情 Silver<br>`silver_dc_daily` | 8294805 / 1861306 | 1,081 行已发布。核心 Check 失败，记录为当时找不到 11 月 20 日的板块分类 Silver。 | 查询对应的正式分类 Silver、该行情实际用的 Raw 和随后已有的 Check。当前仍只找到这次失败，齐备待确认。 |

### 15.5 日报接入方案与验收

1. 第一步先接 §15.1。在 `summary.py` 取齐备结论时按资产适用规则调用对应判定，从 `evidence.py` 已取回的正式发布和 Check 中识别当次结果。现有查询已用资产、分区、检查名、目标发布事件编号和运行编号核对关联。按已定口径加上日期、频度和独立应有范围条件。股票基础信息用现有两日快照查询，校验两日均为成功发布和全状态范围。本机固定行业层级取有效的那版快照及对应 Check。主要指数量化结构走当日计算完成规则，东方财富板块成分 Silver 走已有核心 Check 规则。日报保留各条的产出、Check 和范围信息。 [已有取证查询](../../orchestrator/src/orchestrator/defs/daily_data_audit/evidence.py#L194) · [当前通用版本条件](../../orchestrator/src/orchestrator/defs/daily_data_audit/summary.py#L847)
2. 把日报本行的发布身份与下游实际读取的文件身份区分清楚。§15.1 用 DG 原生关联证明这一次正式发布的检查结果，证据记录保留 `record_id` 和 `run_id`。实际文件身份缺失的，`target_version` 留空。下游的 `get_completeness` 仍按资产、日期、范围、规则、目标及实际输入版本严格匹配。新版产出必须使用新版对应的 Check，前一版的通过结果不继承。 [下游读取入口](../../orchestrator/src/orchestrator/defs/daily_data_audit/evidence.py#L369)
3. §15.2 等原生产流程留下已接入的新版证据，读取时沿用其生效日期及输入范围。§15.3 先追既有凭证，确实查不到时保留对应原因。有需要时另行评审由现有发布环节留存已经取得的身份字段。§15.4 优先核对参照是否已经交付及有无适用的新 Check。第一步只计划改汇总判断，生产 Check、Dagster 调度、页面接口和业务文件都沿用现行规则。
4. 正常汇总、失败后重新汇总及验收读回复用第 3.4 节现有单日查询和日报输出。股票基础信息的两个发布运行可并入汇总已有的任务终态批查。原汇总无需发起终态查询时，仅增加一次限定这两个运行的 DG 记录查询。第一步新增行情文件读取、文件指纹计算与生产 Check 执行均为零。历史只读取本节列明的证据。凭证读取或补审仍按各项现有范围另行评审。
5. 隔离验收以本节实际记录的合同组成代表用例。验证同次完整的已有 Check 可判齐备，另一出产批次或较新的失败没有被旧绿灯覆盖，缺范围、实际输入或上游齐备时继续待确认。覆盖结构成功但零事件、指数总数一致但换码、快照当天无需更新、股票基础信息两日净增减超限，以及同日检查通过但下游读的是另一版文件。使用同一份 11 月 20 日证据复算本轮 86 行，期望第一步 30 项可从待确认转为齐备，其余 56 项保留各自具体原因。随后用一个已自然完成日更的业务日只读核对新版记录，确认真实覆盖范围和旧结果失效方式。

2026-11-23 已按批准范围完成 §15.1 的日报判定。用原日报引用的 86 条发布、212 条 Check 和两日股票基础信息成功运行记录，在隔离环境复算。30 项齐备，56 项继续待确认，齐备的资产键与 §15.1 完全一致。30 项样本均保留原发布和 Check 编号，实际文件版本仍为空。业务范围、缺少检查、换版、失败检查及下游版本读取的隔离回归共 65 项通过。 [日报判定](../../orchestrator/src/orchestrator/defs/daily_data_audit/summary.py#L850) · [任务终态批查](../../orchestrator/src/orchestrator/defs/daily_data_audit/jobs.py#L217) · [隔离回归](../../orchestrator/tests/test_daily_data_audit_evidence.py)

当天追加只读核对股票基础信息 Raw、股票日线 Raw 和 Silver、指数日线 Raw、东方财富板块成分 Silver、主要指数量化结构 Gold。查询时这 6 个代表资产尚无 11 月 23 日发布。新的正常日更样本验收待完成。原正式日报仍是先前保存的结果。本轮正式 DG 任务触发、行情文件读取和生产 Check 改动均为零。

### 15.6 股票曾用名和股票身份映射 Silver 的日更判定

2026-11-23 的股票曾用名 Raw 发布已通过目录中的三项 Check。股票曾用名 Silver 和股票身份映射 Silver 也都留有当次输入版本与新版 Check 的通过结果。日报曾统一要求投影上游为「已确认齐备」，导致这两项仍为「待确认」，因为股票曾用名 Raw 按第 2 节只考核更新。

在 `summary.py` 判定股票曾用名 Silver 时，对实际采用的股票曾用名 Raw 版本复用该日发布的「已更新」及目录中三项原 Check 的通过结果。其余输入继续按原规则匹配齐备结论和版本。股票身份映射 Silver 沿用实际采用的股票曾用名和生命周期 Silver 的齐备结论。生成或刷新时使用已读到的同日发布及 Check 记录，新增数据查询、文件读取或业务写入均为零。报表重新生成和验收读回沿用原入口及单日范围。

隔离测试覆盖 Raw 未交付、任一原 Check 缺失或失败、当次输入版本不符，Silver 及其下游均不使用该次结果。用 11 月 23 日现有正式发布和 Check 只读复算，股票曾用名 Silver、股票身份映射 Silver 两条由「待确认」转为「已确认齐备」，股票曾用名 Raw 仍为「不适用」。这次复算未保存正式日报。

### 15.7 页面只把明确的人工事项计入待人工确认

`DataAuditPage.tsx` 使用当前日报主行已有的齐备状态和原因展示。状态为 `pending` 且本行或待确认子项的原因是 `manual_review` 时显示「待人工确认」，其余 `pending` 显示「待系统核验」。使用相同规则显示汇总、筛选、行状态和详情。概念板块子行继续按父资产计一次，子行本身的标签取自己的原因。

东方财富分类日报复用核查流程已给出的 `manual_review` 原因，使首份标准集待确认与实际名单有增减都能进入人工筛选。系统正在保存无差异标准集时仍为系统待核验。

页面在现有单日结果内统计两项，各扫描主行一次以内，并复用既有筛选、分页和刷新。API、DG 保存的四项齐备状态、业务规则、更新状态、源请求和生产调度沿用当前定义。测试用同一份包含明确人工事项和上游等待的日报，核对两个数字、点击筛选和两列状态。无需启动正式任务，重新读取及验收的范围均为现有单日报告。

## 16. 每日审计修正实施方案

目标是从正常日更取得原 Check 和当次产出记录，让本机 DG 自动生成日报并刷新受影响条目。主要检查和业务计算仍在原任务中执行一次。财势乾坤读已保存的结果，计算下游沿用现有 `get_completeness` 接口。以下按 §15.3 的 39 项拆分；每项实际能复用的证据以当次生产记录为准。

### 16.1 先复用记录，再补确实缺失的字段

| 优先顺序 | §15.3 编号、资产和数量 | 实施改动 |
|---|---|---|
| 1. 已找到输入凭证，先接日报 | 55–61。主要指数日线九转 Gold 1 项，主要指数 5、15、30、60、90、120 分钟九转 Gold 6 项。合计 7 项。 | 在 `evidence.py` 关联原九转 Check 和对应的当次发布。11 月 20 日这 7 项原 Check 均通过，源指纹均能用现存输入属性重建。按已有九转合同，源指纹覆盖实际使用的行情和前序九转；历史样本验证以这次已核实的 20 份行情加 1 份前序九转属性为限。生产新记录优先使用当次已经有的源指纹及输入凭证。日报在 `summary.py` 关联对应行情的齐备结果，确认找对当日正式版本后直接复用九转 Check。找到了指纹但缺少对应正式发布时，保留系统待核验原因。 |
| 2. 先让上游出结果 | 9、16、27–30、33–39、62、68。股票日线神奇九转 Silver 1 项，东方财富板块日线技术指标 Gold 1 项，股票分钟前复权九转 Gold 4 项，通用指数分钟线 Gold 7 项，东方财富板块行情 Raw 1 项，财势乾坤市场成交额快照 Gold 1 项。合计 15 项。 | 股票链等已有日线、分钟线 Raw/Silver 等生产 Check，并沿各频度的实际输入读取当次凭证。东方财富沿用 §6 的标准集和板块行情 Check。通用指数先执行 §16.2。上游出结果时，把已发布并受其影响的下游纳入现有日报刷新；下游复用其当次发布、原 Check 和正式输入凭证。个别下游仍确实缺输入记录时按下一行处理。 |
| 3. 先找已有凭证，确实没存再补 | 11–15、32、66、67、69、72–79。股票复权因子 Raw/Silver 2 项、股票日线前复权趋势通道 Gold 和状态 Gold 2 项、股票日线前复权九转 Gold 1 项、指数日线行情 Silver 1 项、市场宽度 Gold、股票涨跌幅分布 Gold、本机 ClickHouse 市场宽度日表共 3 项、指数技术因子（专业版）Silver 1 项、主要指数分钟技术指标 Gold 7 项。合计 17 项。 | 第一遍按 §15.3 已列的同日发布、原 Check、既有指纹和提升凭证判断。仅对定位不到实际输入的项目，在原写入或原 Check 取得输入的地方附上已有的发布运行、正式文件身份或当批标识。简化口径仍按 §5.1。以股票复权因子为例，现有 Silver 覆盖 Check 已核对 Raw、Silver 和生命周期，补记录这次读取的实际身份即可继续复用，不增加对账规则。原 Check 无身份且 20 日原凭证找不到的项目，待下一次正常日更建立可复用结果。 |

日报在 `jobs.py` 取得选定条目及必要输入的记录并构建基础结论，由 `dependent_evidence.py` 复用生产 Check 和相应上游结果。对于随生产保存的凭证，记录范围仅限原规则实际依赖的输入。更新状态、结果存储、页面接口和既有复用接口保持当前口径。日报沿用已有文件属性或发布标识，不重新读行情列、重算指标、逐股票数根或生成新的整文件摘要。已经绑定到当前产出的真实键差异沿用已确认缺口口径。

实现核对发现，11 月 20 日的 39 项中，37 项已保存 DG 原生 `dagster/input_event_pointer/<资产键>`。正式任务在开始执行前取得直接依赖的已产出记录。对现有同日文件读取与该依赖一致的资产，日报使用该指针对上当天实际发布，结合该次原 Check 和上游结论。指向其他分区或其他批次时保留具体原因。原 Check 验过的预热或前序状态仍用原 Check 的结论。发布指针只用于日报关联，目标文件缺少实际身份时仍不为下游文件读取接口补造一个文件版本。股票复权因子 Raw 复用原 Silver 覆盖 Check，只在其原检查确实包含与 Raw 的双向对账、且 Silver 指向该次 Raw 与已核验生命周期时判定。东方财富板块行情 Raw 由已有关系 Check 比较同日分类，原 Check 附上所读分类文件属性，分类原 Check 附上它本身的相同属性。这两处只记录文件属性，查询、数据读取和通过条件照旧。

东方财富板块行情 Silver 继续使用自己原有的板块行情和同日分类关系 Check。该关系 Check 也记录所读 Silver 分类属性，使东方财富板块日线技术指标能在同次上游判定完成后复用结果。标准集确认触发的三个齐备状态刷新仍按 §6.1 执行。

### 16.2 让通用指数分钟线自动审计并带动日报刷新

1. `defs/sensors/daily_data_audit_index_minute_sensor.py` 注册 `daily_data_audit_index_minute_job_sensor`，默认关闭。它从本机交易日历选最近一个已过 15:00 常规收盘的交易日，沿用通用指数分钟线的正式发布条件，按 `cn_a_index_mins_trade_days` 分区和 `INDEX_MINUTE_ASSETS` 收集当天 5 项 Raw、7 项 Silver 的发布与 Check。最短评估间隔为 600 秒，与既有通用指数分钟线生产传感器一致。同一轮可以提交该日已就绪的任务，最多 12 个，实际仍依本机 DG 队列执行。每轮按现有发布和运行记录判定，无需保存一份额外的待审列表。跨日按最近已收盘交易日重新判断，停机错过的日期按 §3.4 的恢复口径另行处理。
2. Raw 有当前发布和同版凭证才提交。Silver 还须确认实际输入已经齐备且与凭证一致。90 分钟等待 30 分钟 Silver，120 分钟等待 60 分钟 Silver。审计仍执行现有 `daily_data_audit_index_minute_job`，每次一个资产、日期、频度，独立进程只读业务文件。其他资产不进入这条传感器。
3. 日期、资产、频度和目标摘要放入现有任务参数；用现有 run key 统一构造器，按业务日、资产和当次正式版本去重。当次正式版本用发布 run ID 与目标摘要识别。已有同版齐备或缺口结果、已有同版运行均不重复提交。结果缺失或失败保留具体原因，获准后可按原范围重试。新生产版本沿原规则重新判定，普通检查失败不触发生产重跑。该去重方式在编码前同步登记到运行去重方案与 LLD 并完成评审。
4. `daily_data_audit_summary_refresh_sensor` 保留 10 分钟间隔。独立审计完成后，将同一交易日已完成且属于当前发布的结果合并成一次受影响条目刷新。`_minute_result_refresh` 每轮读取至多 12 条，按业务日合并，每轮最多提交 1 个业务日。用当前日报各行的观察时间和现有刷新运行记录判断结果是否已经反映或正在刷新，下轮继续尚未处理的结果。刷新去重仍使用该业务日及实际审计运行 ID，合并时以参与的运行 ID 组成稳定标识。对需要继承的 7 项通用指数分钟线 Gold，按实际输入频度扩入刷新范围。股票及其他普通更新沿用 §3.5，先查变化，无变化结束。刷新失败保留上次成功日报，按 §3.5 的恢复规则处理。首份日报仍按北京时间次日 00:00 生成，晚到结果正常刷新。

### 16.3 验收、读取量及启用顺序

| 验收层次 | 判断方法和开销边界 |
|---|---|
| 复用已有证据 | 用 11 月 20 日的原记录验证能读回可信的同次 Check，覆盖记录齐全、上游晚到、输入不匹配三种情况。逐项比对新结论与 §15.3。历史九转代表项按合同最多读取 21 个文件的属性，不读取 Parquet 行。正常汇总读取所选日目录及必要依赖的已存记录；同日重试沿用相同范围，结果读取只有日报及必要 Check。 |
| 指数独立审计 | 先隔离验 1 分钟 Raw → 1 分钟 Silver → Gold 日报，再验全部 12 项触发以及 90/120 分钟依赖。每轮至多查询一次本机交易日历、一次单日批量产出和 Check（沿用 `load_evidence` 的两次查询）、一次当批生产任务终态和一次候选运行键去重。每个资产至多取该次发布对应的一个已完成审计运行和一个步骤输出，合成或转换复用同轮已查的实际输入状态，逐项凭证只取当前发布；传感器读行情文件内容为零。记录调用次数和耗时，结果完成前无重复任务。每次独立任务最多读取一个目标和一个必要输入，重试相同；实测以 §7.3 样本作对照，不将隔离耗时作为正式承诺。 |
| 正常日更后读回 | 先完成上述隔离和已有记录验证，再按授权启用本机日报生成、刷新及已验收的独立审计触发。取一个正常交易日，读回从正式发布和 Check 到日报与页面的证据。复核 39 项逐项结论、23 日已修的股票曾用名与身份映射、股票分钟线上下游，以及已确认缺口和允许的人工操作。对当天正常交付且已有足够证据的事项，仍显示系统待核验即列为未通过。源端确实未交付或已有缺口时按事实显示。 |

### 16.4 2026-11-23 开发与只读验收

- 19:45:57 上海时间读取 11 月 23 日正常日更的现有发布和 Check。39 项中 31 项当时已交付，24 项按新接线判齐备，包括主要指数九转、市宽、股票复权因子和股票日线前复权趋势通道等。7 项已交付的通用指数分钟线 Gold 都在等待 Silver 独立核验，另有 8 项尚未交付。全目录内存复算中齐备由 58 项增到 82 项。未持久化这次复算。
- 对同日真实通用指数分钟线记录调用只读的提交条件判断，5 个 Raw 都具备条件，Silver 继续等待实际输入。隔离验收用原 12 项生产者和发布凭证跑通五个 Raw、五个直接转换 Silver 和两个合成 Silver 的自动提交，并验证独立结果晚到时影响的 Gold 及时进入日报刷新。源端查询、正式 Lake 写入和正式 DG 任务执行均为零。
- 单次真实样本实测，187 行同一次完整取证 4.006 秒，首次变动查询无变化返回 0 行，0.812 秒。通用指数分钟线只读提交条件判断 0.025 秒，含查询当日任务与读取所需发布凭证。数据、队列与缓存会影响实测。分钟线审计、日报生成和日报刷新三项定义继续为 STOPPED。正式队列耗时和当晚迟到资产读回仍待观察。
- 11 月 20 日回归样本内存复算中，这 39 项有 20 项通过。当天股票生命周期等历史 Check 未留下新版证据，受它们影响的股票复权因子、趋势通道等保留待核验。11 月 23 日正常记录已验证这些链路可自动接上。
- 隔离回归和传感器登记门禁共 78 项通过。新增反例核对上游重新发布后旧结论不继承、共用周分区的其他日期不触发刷新、已提交的同版独立任务不重复请求。只读核对正式实例仍只有此前保存的日报，三项审计自动化均无运行中登记。

### 16.5 2026-11-24 正式启用与读回

- 按授权先启用日报刷新，再启用通用指数分钟线自动核验。两条规则沿用 600 秒最短评估间隔，本轮只取最近已收盘的 11 月 23 日。先观察 5 项 Raw，再观察 7 项 Silver 与依赖它们的 7 项 Gold 是否自动刷新。零点汇总等该链路验收后再启用。
- 东方财富 11 月 19、20、23 日的分类与行情 Raw 文件均核到正式发布指纹。三天均为行业 496、地域 31、概念 554 个，板块代码无增减。依次保存标准集 `ea7977c2`、`d1b0c8e3`、`7cdc6e4a`，逐日读回版本和上一交易日参照。标准集只写 DG 记录，未请求源端或重写 Lake 文件。使用当日标准集的资金流向 Check 仍走原有流程。
- 11 月 23 日股票 30、60、90、120 分钟前复权九转的原生输入事件编号均指向 20 日。逐频核对 23 日九转的冻结输入凭证，各有 5,570 份当年行情文件匹配当时的发布凭证，其中 9 份按因子修复后的凭证认定。与 23 日成功重跑逐文件保存的 SHA-256 比较，5,570 份文件内容均相同，冻结的单日行情摘要也相同。另外 5,505 份输入的原有文件属性与当前一致。现行日报只接受原生输入事件编号，尚未接入这份内容一致证据。保留原事件与现有日报判定，待确认补录办法。
- 11 月 23 日由正式传感器先后提交 5 项 Raw、5 项直接转换 Silver 和 2 项合成 Silver。12 次请求均成功、齐备均通过，完成后传感器未重复提交。01:52 的自动刷新 `6c2c57a3` 已带回 19 项结论，包括复用 Silver 的 7 项 Gold。板块分类 Raw、Silver 自动刷为齐备，板块行情及技术指标三项经同日定向刷新也已齐备。资金流向 Raw、Silver 仍等原同版 Check。
- 用财势乾坤现有查询回读，23 日为 161 项齐备、3 项缺口、9 项待核验、14 项不适用。20 日按现行规则重算 `cba5638f`，得到 86 项齐备、2 项缺口、86 项待核验、13 项不适用。验收通过后启用零点汇总，三个审计开关均已读回 RUNNING。下一次计划时间为上海时间 11 月 25 日 00:00，业务日为 11 月 24 日。已完成的正式操作只写 DG 审计记录，未重跑生产或重写行情文件。

<a id="audit-scope-update-lld"></a>

## 17. 停更范围和新增资产接入

**开发及隔离验收完成。** [方案 §8](dagster-daily-data-audit-wealth-data-center-plan-v1.md#audit-scope-update)确定产品范围，[逐资产 §6](dagster-daily-data-audit-rules-review-v1.md#audit-asset-scope-rules)列明资产键、业务起点和 Check。12 月 2 日只读核对时，正式 DG 与本地 Catalog 各有 196 个相同的资产键。12 月 1 日日报显示齐备 132、缺口 2、待确认 49、不适用 13。31 项停更资产均为超期和待确认。5 项新增 Raw 在该日报已有同版两项通过 Check。深圳市场每日交易概况 12 月 1 日的物化及指数成分权重 11 月十个分区的物化也已单独读回。 [日报](http://127.0.0.1:3000/runs/3f650d47-527d-4d19-b79e-f9b445bc3099) · [深圳市场交付](dagster-sz-daily-info-raw-low-level-design-v1.md#12-日更启用与收尾) · [指数权重交付](dagster-index-weight-raw-low-level-design-v1.md#index-weight-november-formal-acceptance)

### 17.1 先决定业务日的资产范围

1. 在 [`registry.py:targets_for_day`](../../orchestrator/src/orchestrator/defs/daily_data_audit/registry.py#L150) 按业务日应用逐资产清单。停止日含当日，恢复日含当日。首批排除日为 `2026-12-02`，逐资产表中的 31 个停更键和前十大流通股东 Raw、Silver 两个暂缓接入键均在生成 `AuditTarget` 前排除。资产目录仍是定义事实源，停更清单只控制日报取证与出行，sensor 运行状态只用于本轮盘点。
2. 首次汇总、常规刷新和按日增量汇总使用同一范围。刷新键、取证键和既有日报行按本日目标集合取交集，已排除的行也不得由旧摘要或依赖展开带回。首次按新范围生成的业务日按现有完整汇总入口生成，随后沿用该日快照。历史已生成日报按原运行读回。以本次目录为例，新范围为 `196-31-2=163` 个目录主行，概念板块等现有详情仍按本来的规则计数。
3. 生产、资产定义、Check、调度开关和 Web/API 结果形态沿用现状。实施改动限日报规则、证据选择、状态判定和刷新。正式记录读回复用已有产出及 Check，本轮生产任务、业务文件写入、额外 Tushare 请求和历史回跑均为零。

#### 2026-12-05 股票日线神奇九转的日报范围

在 `registry.AUDIT_PAUSE_PERIODS` 分别登记 `raw_tushare_stk_nineturn` 与 `silver_stock_nineturn_daily`，起始业务日为 2026-12-05，恢复日期待定。完整汇总、增量刷新和待核变更范围沿用同一个 `targets_for_day`，先移除两个资产键，再读既有发布与检查记录；刷新的历史版本按其业务日判断。停审后的同一日报最多少两项取证和两条主行，不增加数据库查询、源调用、业务文件读写或临时空间。人工重试与最终读回使用同一个单日限制。恢复时登记首个恢复业务日。

隔离验证覆盖 12 月 4 日保留、12 月 5 日停审生效及 12 月 7 日完整和增量汇总均排除两项。增量测试从含这两项的旧摘要开始，检查两项不进入取证、明细或计数。正式验证只读开关状态和已有日报。本次单独操作两个资料更新 sensor。 [正式开关执行范围](dagster-stk-nineturn-dataset-onboarding-low-level-design.md#2026-12-05-停用股票日线神奇九转自动更新)

日报取证测试 52 项通过。从正式实例读回的 12 月 4 日历史日报仍有原两行。日报代码位置尚未重载。

### 17.2 交付日期和已通过 Check 的复用

2026-12-12 阶段 1 按已验收的起点将深圳市场每日交易概况 Raw 纳入开市日应更，自 2026-12-02 起按次日零点判定超期。深交所官网证券类别统计 Raw 单独标注仅按需补录。详见[两项规则和隔离验证](dagster-daily-data-audit-feishu-notification-low-level-design-v1.md#audit-feishu-phase-one)。

1. 在 [`summary.py`](../../orchestrator/src/orchestrator/defs/daily_data_audit/summary.py#L203) 将应更新时间与业务日分开。六个日更 Raw 都以目标日分区定位实际交付。即使产出来自历史补录或处在自动日更起点之前，也可按有效同版记录显示「已更新」及齐备结论。只有应更新且截止已确认的日期才判超期。两融截止取 `D` 后首个 SSE 开市日的 09:30，窗口关闭后仍无应有交付才判超期。取不到有效日历时状态为无法确认。ETF 份额规模的取数仍从 `D+1` 自然日 08:35 开始，`deadline_at` 为北京时间 `D+2` 自然日 00:00。无交付且早于截止为「尚未到期」，到截止时仍无交付为「超期未更新」。有适用交付时显示「已更新」，保留实际发布时间，齐备仍按当次产出绑定的 Check 判定。
2. 在 [`evidence.py`](../../orchestrator/src/orchestrator/defs/daily_data_audit/evidence.py#L122) 复用现有批量读取和绑定。对六个键只接受目标资产、分区和正式产出的版本均吻合的两项通过 Check。先取该分区适用于日报观察时点的物化，再按物化关联读两项 Check。历史和日更的特殊覆盖口径从生产已有证据取值。齐备原因带上实际覆盖范围和 Check 引用，普通 Check 失败或缺证据保留待系统核验。有证据明确指出缺项时才报告缺口。日报层复用现有文件身份和摘要，读取业务 Parquet 和重跑生产 Check 均为零。
3. 指数成分权重只在月末业务日聚合目标月。复用 `index_weight_indices()` 及生效月份生成精确的 `<指数代码>__<YYYY-MM>` 键，批量按资产和分区取证，结果以分区为键，避免十份证据覆盖成一条。日报主行列出已交付和未交付指数，逐分区按实际物化与两项同版 Check 判定。全数交付时更新列为已更新，全数检查符合口径才确认齐备。证据可读且缺交付时，按是否在月末起七个自然日窗口内判尚未到期或超期，已在途任务继续按实际发布读回。人工衔接可用已有交付。普通日期无需为当月催更；月报行使用月末业务日、分区明细和原证据，避免用任一分区的版本代表十个分区。 [月更与收尾规则](dagster-index-weight-raw-low-level-design-v1.md#index-weight-phase-four)
4. 前十大流通股东两层本轮只接入范围排除，历史已保存日报仍从原运行读回。股东作业、Check、记录和文件继续沿用原流程。

### 17.3 让现有刷新定位到交付所属日

从 [`jobs.py` 的日报刷新入口](../../orchestrator/src/orchestrator/defs/daily_data_audit/jobs.py#L423) 继续按 10 分钟最短间隔运行。常规扫描以 SSE 日历中今天以前最近的开市日为目标。周末晚到的交付以及周一早上发布的周五两融均更新周五日报。ETF 在 `D+1` 随常规扫描更新 `D` 日报。`D+2` 如果常规扫描已转到另一个业务日，则只增查 `D` 日报的 ETF 份额规模行，处理零点超期和当日晚到证据。月末七日窗口及窗口结束后的首次状态核对，只增查月末开市日的已有日报中的权重行。窗口结束时仍在途的分区继续跟到已存在的运行终态或交付，随后结束自动跟踪。按业务日合并同一批候选，定向刷新只取已有日报的相关行。

先检查产出或同版 Check 是否变化。如果该行仍为尚未到期且已经到达适用的截止时点，也提交一次状态刷新。ETF 以取数日结束的零点为准，两融和权重用各自的截止时点。这样在没有新事件时也能按时间推进状态。新增定向刷新沿用汇总 job 的显式业务日期及资产键输入，去重使用业务日加稳定的交付版本、运行与 Check 状态，或该行已跨过的固定截止时点。事件编号用于定位记录。一个已读回的成功摘要将新证据和该行观察时间留档。失败后读回上一次成功结果，再用原目标和证据确认恢复范围。缺日报时保留「未生成」，走现有单日报表补读流程。

### 17.4 读取量和验收

| 验收项 | 输入、成本及通过条件 |
|---|---|
| 停更和恢复 | 用生效前、生效日和模拟恢复日检查精确的 31 个停更键及两层前十大流通股东。新范围生成和增量刷新都应无这些行的取证或计数，临时关闭其他生产 sensor 不改变结果。模拟恢复后按恢复日重新列入。保留既有历史日报。 |
| 六项日更与同版 | 用 12 月 1 日已有发布和两项通过 Check 的样本在内存验收。补反例：同一资产旧版 Check、其他日期结果、只成功发布但缺覆盖 Check 均不判齐备。按早于截止、晚于截止无产出、迟到实际交付三种时点检查更新列。 |
| 跨日刷新 | ETF 验证周五数据周六 23:59 仍未到期，周日 00:00 无新事件也能刷新周五日报为超期，周日交付后刷新为已更新。两融验证周五数据归周一窗口。常规之外每轮按 ETF 和月末日期各最多多读一份已有日报，日期重合时合并。额外取证只覆盖 ETF 一行及权重当月生效的分区。 |
| 月更与暂缓接入 | 权重使用 11 月 10 个已交付分区及 20 项同版 Check 读回。隔离覆盖缺一个指数、旧版 Check、相邻月份误配、第七天窗口结束及在途运行的后续读回。股东两层与停更清单一起验证范围排除。 |
| 重试及页面读回 | 完整汇总按一个业务日和当天未排除的目录范围批读。增量、重试与最终验收按同一业务日及必要范围读已有记录。记录查询次数、返回行数、耗时和刷新后所选日报的汇总／明细数量；同版重复评估只保留一个有效更新。样本验证不执行正式 DG 任务或历史回跑。 |

指数成分权重由原日报汇总入口批读。月末业务日扫描当天生效的指数分区，最多分别取一条发布和两项绑定 Check。11 月对应十条发布及二十项 Check，查询次数为批量发布与 Check 各一次。现有刷新 sensor 在月末窗口内只对该月末已有日报行查询这批分区的变化。窗口结束首次补查和有在途运行时复用现有按分区筛选的在途查询，待同版发布或作业离开在途后停止额外查询。重新汇总仍只读取相同分区及状态。正式发布文件、来源请求和业务 Check 执行次数均为零。自动考核首月由 `INDEX_WEIGHT_AUDIT_START_MONTH` 记录。按已批准的启用记录，指数成分权重从 2026 年 12 月考核，指数每日指标从 2026-12-02 考核。两项此前已有交付仍可展示。 [指数成分权重启用记录](dagster-index-weight-raw-low-level-design-v1.md#index-weight-formal-sensor-enable) · [指数每日指标启用记录](dagster-index-daily-basic-raw-low-level-design-v1.md#index-daily-basic-development-closeout)

### 17.5 分阶段验收结果

- 范围检查以同一份目录对照生效前后，主行从 196 项变为 163 项。初次汇总、增量汇总、旧摘要的行和依赖展开均使用生效后的范围。验证了模拟恢复以及前十大流通股东两层只移出新日报。
- 12 月 1 日正式发布和绑定的 12 条 Check 在内存中聚合，六项日更 Raw 均为已更新、已确认齐备。隔离样本覆盖旧版 Check、相邻业务日、缺覆盖证据和两融及 ETF 份额规模的跨日刷新。
- 指数成分权重从 11 月 10 个现有正式运行读回十条发布和二十条同版 Check。用现有日报结构在内存中得到月末一行、十个分区明细，应有及实际均为 10，更新和齐备分别为已更新、已确认齐备。隔离验收覆盖缺分区、跨月误配、旧版 Check、第七天窗口结束、有在途作业及终态后停止补查。
- 十分区的隔离 SQLite 样本在一次汇总中用两条查询取十条发布及二十条 Check，含解码 6.351 毫秒，最慢 SQL 0.418 毫秒。单独一次无变化查询返回零条变动，含查询编排 4.219 毫秒。上述耗时来自本机隔离样本。三份日报测试合计 76 项通过，包括两个已启用资产的考核日期边界。财势乾坤数据审计 API 的 16 项隔离回归通过。
- 正式 DG 验收读取既有事件。隔离验收时指数成分权重更新 sensor 为 `STOPPED`，随后已按上文启用记录登记首个自动考核月份。本轮没有提交正式任务、写正式日报或业务数据，也未操作调度。

<a id="fund-daily-coverage-audit"></a>

## 18. 基金日线 Raw 与 ETF 日线 Silver 覆盖结果

日报从同日、同版的 ETF 日线 Silver 覆盖 Check 读取两层覆盖结果，分别填原有 `completeness` 字段。先校验覆盖证据和版本，再判断本层已确认差异、待核实数量和齐备所需检查。有已确认缺少或 ETF 日线 Silver 存在多余代码时，该层为缺口。只有待核实代码时显示「待系统核验」。混合情况保留缺口，并同时显示已确认缺少和待核实数量。`missing_count` 只表示已确认缺少。`reason.message` 报两类数量，采纳的零成交证据版本在现有例外字段中可追溯。Silver 源数据一致性失败、缺失或无法绑定原物化时，Silver 不能标齐备。已经由同版证据证实的缺口及其原诊断继续呈现，Raw 仍按自身证据判断。历史日报、更新状态、现有页面分类和刷新范围沿用现有规则。 [两层判定顺序与例子](dagster-etf-daily-data-onboarding-low-level-design-v1.md#fund-daily-coverage-precedence)

已生成的单日报表需要复查时，现有 `daily_data_audit_summary_job` 的 `changed_asset_keys` 指定 `silver_etf_daily`，依赖展开同时复查基金日线 Raw。自动刷新沿用原传感器的启用状态及日期范围。正式覆盖 Check 元数据、版本校验、旧证据处理和验收场景见 [ETF 日线接入 LLD](dagster-etf-daily-data-onboarding-low-level-design-v1.md#fund-daily-formal-coverage-check)。

<a id="audit-feishu-alerts-lld"></a>

## 19. 数据审计飞书提醒的接入关系

提醒读取本 LLD 第 3 节约定的正式日报，沿用第 17 节的业务日适用范围。提醒的触发、投递记录、页面契约、性能预算和验收统一见[飞书提醒专项 LLD](dagster-daily-data-audit-feishu-notification-low-level-design-v1.md)。

## 20. 同花顺板块列表

[列表低层设计](dagster-ths-index-onboarding-low-level-design-v1.md)的两层共用 `registry.THS_TRADE_DAY_CONTRACTS`，按首日与交易日选择日期分区并启用 `exact_as_of`。保留 `evidence.py` 按分区与业务日期筛选的外连接，查到目标但未找到物化时，`summary._row` 保留按次日零点计算的状态。查不到目标证据时仍为无法确认。不能将两层加入无分区的 `DAILY_SNAPSHOTS`，该路径允许事件时刻替代实际采集日。复用同版检查与既有刷新查询，常规、迟到刷新、中断后重查均只增加两项当日目标，不增加回源、读湖或额外历史查询。验证到期前后、错误采集日、同版成功、旧版检查、缺少检查和迟到交付。

## 21. 同花顺板块成分

[成分设计](dagster-ths-member-onboarding-low-level-design-v1.md)与列表共用 `registry.THS_TRADE_DAY_CONTRACTS`，按资产选取对应的首日和同日分区。成分 Raw 的检查绑定当日 Silver 列表，成分 Silver 的检查同时绑定列表与成分 Raw。行数表示成员关系数，覆盖数表示有行板块加上逐一确认空的板块。使用生产检查的 `audit_coverage` 与同一版本的 `audit_file_version`，每次只增加两项当日目标。不在汇总、重查或迟到刷新中重复调用 Tushare 或读取全市场文件。

## 22. 同花顺板块日线行情

[日线行情](dagster-ths-daily-onboarding-low-level-design-v1.md)的两层共用 `registry.THS_TRADE_DAY_CONTRACTS`，由 `ths_daily.FIRST_DAY` 指定日更首日。未交接或早于首日时不要求更新。开市日按交易日分区和 `as_of_trade_date` 匹配，实际采集起止时间独立保存。次日上海时间零点到期。迟到后复用当日物化及对应检查，分别判断更新和覆盖，检查版本与物化版本不一致时不能确认齐备。生产检查负责逐值比对，汇总只读当日证据。

<a id="adj-revision-wealth-lld"></a>

## 23. 股票复权因子历史复查结果接入（2026-12-13 已确认，分步实施）

对应[日报方案 §13](dagster-daily-data-audit-wealth-data-center-plan-v1.md#adj-revision-wealth-plan)。复查、改值、复验和跨日合并由[股票复权因子 LLD §30](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-revision-monitor-20261213)负责。这里仅消费版本明确的结果。

1. **取证。** [汇总入口](../../orchestrator/src/orchestrator/defs/daily_data_audit/jobs.py)按本次处理日和作业名核实最新尝试、已完成回执及上次未结索引。不能只取最新成功运行，也不能用旧成功掩盖本次失败。迟到回执按处理日合并，只刷新受影响的复查结果，原交易日保留在明细内。初次生成、普通刷新、板块审核提前返回及独立复验路径都保留同版摘要。日报不重新取源、查行情明细或改写原资产事件。
2. **回包。** 现有统计和资产行保持原义。新增可选的 `adj_factor_revision`，包含处理日、核对状态、目标日列表、当次结果、仍待处理的分日摘要和证据引用。目标日分别给出两层处理结果、文件修正结论及最新源值结论。每类数字按本类内去重的股票日期计数，已修正但尚未复验可同时出现在两列，不能相加当作差异总数。日期级失败无可靠数量时返回未知。原始源响应、磁盘路径和内部凭证不透传页面。
3. **接口和页面。** [读取服务](../../../src/biz/services/wealth/data_center/data_audit.py)显式提取新增字段。[日汇总与单资产接口](../../../src/biz/api/wealth/data_center/data_audit.py)沿用现有本机权限和 `summary_run_id`。日汇总给一份摘要，点击任一股票复权因子条目查看同一版分日结果，详情区分当前层和两层共同事项。同步[前端类型](../../../wealth/src/features/data-center/api/dataAuditApi.ts)及[数据审计页面](../../../wealth/src/pages/data-center/DataAuditPage.tsx)。历史未提供、应查未运行、读取失败与核对同值使用不同文案。沿用已有资产行，不新增一条重复资产。
4. **边界与验收。** 汇总只读有界运行证据，按日汇总差异，明细按需核对。两个复权因子条目不得重复累计或各触发一次通知。验证正常日更伴随旧问题、部分完成、复验失败后恢复、同一问题连续出现、板块结果刷新和旧日报缺字段。列表与详情固定同一运行后结论应相同。提醒入口只消费同版摘要，见[飞书提醒 LLD §14](dagster-daily-data-audit-feishu-notification-low-level-design-v1.md#adj-revision-feishu-lld)。

<a id="adj-report-evidence"></a>

### 23.1 开发前核对与实施范围（2026-12-13，已确认）

目标是[日报方案 §13.1](dagster-daily-data-audit-wealth-data-center-plan-v1.md#adj-report-plan-details)中的「本次核对」「仍待处理」。第一步只开发并隔离验收日报生成、刷新和可选字段。第二步同步修改本机 API 和 Wealth，第三步按[提醒 LLD §14](dagster-daily-data-audit-feishu-notification-low-level-design-v1.md#adj-revision-feishu-lld)隔离回放。三步共用下述结果。步骤 1 已完成[日报隔离验收](#adj-report-acceptance)，步骤 2 已完成[本机 Wealth 隔离验收](#adj-report-wealth-acceptance)。步骤 3 已通过[飞书隔离回放](dagster-daily-data-audit-feishu-notification-low-level-design-v1.md#adj-notice-acceptance)。正式运行环境未变更。

**现状。** 2026-12-13 按 [DataAuditReader](../../../src/biz/services/wealth/data_center/data_audit.py) 的作业名、业务日标签、成功状态查询本机 DG。2026-12-11 对应[日报运行](http://127.0.0.1:3000/runs/7218375a-3a38-4d3f-b1e0-64aafbd1e00d)生成于 12 月 13 日 08:09:39 北京时间。一次定位、一次读事件，现有上限 32 条内返回 16 条，日报 JSON 为 493,293 个 UTF-8 字节。178 行中齐备 136、有缺口 0、待确认 20、不适用 22。股票复权因子两行均为已更新、齐备。没有历史复查字段。该样本只证明当时的输出形态，不能拿这次行数要求其他版本也有 178 行。

**影响面。** CodeGraph 的 explore、impact 和调用方搜索覆盖 `generate_data_audit_summary`、`DataAuditReader`、`DataAuditPage`、`prepare_round`。按作业名、元数据标签和路由继续核对动态调用。下表是改动边界。

| 当前入口与限制 | 拟修改的位置和职责 |
|---|---|
| [日报取证](../../orchestrator/src/orchestrator/defs/daily_data_audit/evidence.py)的 `read_summary` 仅找该业务日成功日报，不能判断复查作业是否失败。[复查凭证](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-revision-report-boundary)另有完整失败和未汇总情形。 | 保留原日报读取。在同目录新增 `adj_factor_revision.py`，只读复查尝试、已确认摘要和有引用的证据，按 §23.2–23.3 生成一份报告字段。复用原只读核验，不能调用会补写回执的恢复流程。 |
| [汇总入口](../../orchestrator/src/orchestrator/defs/daily_data_audit/jobs.py)有两处输出。板块专项会复制旧摘要提前返回，[常规生成](../../orchestrator/src/orchestrator/defs/daily_data_audit/summary.py)重新构造顶层，新增字段可能分别过期或丢失。 | 将两处输出和只刷新复查栏的路径交给同一个输出函数。保留 [Raw、Silver 当日对账](../../orchestrator/src/orchestrator/defs/daily_data_audit/dependent_evidence.py)、板块确认、指数分钟和其他专项规则。 |
| 同文件刷新传感器先处理板块、指数分钟，常规检查只看最近开市日和指定专项。股票复权因子复查没有新增原资产事件。 | 在现有传感器中增加复查终态定位。只提交原汇总作业，不触发复查或日更。无新资产、独立调度、业务表或服务。 |
| [本机路由](../../../src/biz/api/wealth/data_center/data_audit.py)只在详情返回所选行。[通知读取](../../orchestrator/src/orchestrator/maintenance/audit_notification_source.py)按运行号跳过不变报告。 | 只从同版顶层投影展示字段和通知依据。既有业务状态、权限、页面入口及普通提醒规则不变。 |

### 23.2 处理日期、运行证据和确认顺序

1. 日报业务日记为 B。沿用[上交所日历](../../orchestrator/src/orchestrator/defs/daily_data_audit/registry.py)，处理日属于上个开市日之后至 B 当天的归 B。使用复查作业开始时的北京时间，保留原计划日 D、原交易日 T、观察时间和完成时间。按处理日归属，不用文件日期、复验时间、日报生成时间互相代替。无法确认日历时不猜测休市。只有计划日的遗漏按 D 列出，不虚构 T。
2. 每次汇总固定观察时间。以作业名 `raw_adj_factor_revision_audit_job` 查询本窗口相关尝试，另定位窗口前最近已确认版本。在本机 SQL 运行存储用只读投影查运行编号、状态、开始结束时间和行号。依据为本机 Dagster 1.13.26 的 `RunsTable`，`RunsFilter` 的创建、更新时间无法直接代表操作开始时间。取窗口内启动或结束、跨过窗口边界仍在途的记录，按运行编号去重。只对匹配的运行解析配置与输出。用 `attempt.started_at`、`processing_date` 核准归属，跨零点优先使用操作证据。未进操作的取消按实际尝试另列，不伪造比较。查询另含未启动的在途记录，只对与 B 相关的计划日及任务类型标记排队，不靠继承的标签认定已处理。正式环境使用当前配置的单运行队列，不能把并发上限当成排队条数上限。
3. 按 [§30.8](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-revision-report-boundary) 分两条读取。最近一次尝试决定是否失败、取消、仍在执行。最近核实的完整清单决定未结状态。按每次运行最后一条本操作的步骤输出或显式失败事件取 `revision_summary`，核验版本、签名、执行范围摘要和前版引用。完整失败摘要也参与合并。没有汇总时按已知执行范围的 `previous/unmerged` 回到可信版本，有完整回执的仅列「待合并」，缺回执标待核。无范围时只记尝试，不能推断已取源或已完成。损坏时保留有依据的旧清单并标明截至版本，不能用早先成功盖过失败。只有经核实确无前版才能从空范围开始。
4. 已确认版本按 `previous` 关系依次处理，不能按运行号、配置日期或成功优先排序。每版先读 `recovered` 再读 `days`。同一回执按运行号、T 和 SHA-256 只取一次。原运行的失败回执和另一次复验的回执即使指向同一发布操作，也必须分别核验。补合并只在确认它的本轮变更未结清单，实际操作时间照旧。原版的待合并条目可以补明确认来源，不能把后来新取得的源值搬回旧日报。重放、未核实凭证不产生新比较。关联不明只冻结相关范围，其他证据完整的日期仍展示。
5. 窗口内没有执行时，照带上次确认的 `pending`。前版优先复用上个开市日已保存的复查版本及其分日汇总，核验与复查作业的基准引用一致。旧问题没有新处理记录时保留最后处理时间，不能把日报刷新时间填进去。同日重算沿用已确认的相同证据。没有相应日报时从最近一份可验证的复查摘要按引用恢复，不能顺着日期逐份翻日报。若窗口开始前有未合并尝试，只沿其明确引用取证。不能越过 B 的处理日去读未来的业务结论。
6. 正式启用前没有常规执行义务，`FIRST_PLANNED_DATE`、手工运行和交接记录都不单独证明定时复查已启用。12 月 13 日只用隔离输入验证已生效情形。正式生效日、时点及对历史 B 的判断见[§23.9](#adj-revision-missed-lld)。确认应查后，先核实当日常规尝试和已覆盖的计划，区分尚在执行、未运行、失败与已核对。不能把手工登记或单日补查当作常规整日完成。

### 23.3 日报字段和计算

`data_audit_summary.schema_version` 保持 1。新增一个可选的顶层对象 `adj_factor_revision`。没有该字段时为旧日报未提供，不补造空对象。下列字段由日报统一计算。按 §23.1 分步接入，在各消费者通过验证前保持正式环境不变。

| 字段 | 值和规则 |
|---|---|
| `version`、`business_date`、`observed_at` | 本栏初版 1、所属日报日期、复查证据读取时点。继承的证据保留自己的时间。所有时刻含时区。 |
| `status`、`last_attempt` | 分别为常规复查状态及最近尝试的处理日、计划日、运行状态、失败步骤和时刻。常规状态用 `not_enabled / not_due / not_run / running / complete / incomplete / unavailable`。有报告但无法验证复查证据时仅本栏不可核实。完整处理仍可能有待人工项，不能把 `complete` 显示为全部一致。 |
| `current[]` | 以 T 分行，列 `trade_date`、`planned_dates`、`processing_dates`、`last_processed_at`、`raw`、`silver`、`file_status`、`latest_status`、`failed_step`、`reason` 和下述计数。保留同日发生过的失败、修正及后续结论的有序摘要，展示最近一次有效结论。未知日期按 D 和失败步骤单列。 |
| `pending[]` | 以最后可信索引按 T 分组，保留 `trade_date`、`planned_dates`、`first_seen`、`last_processed_at`、`count`、`reasons`、`next_steps`。区分逐股待办、整日问题、未核准补查和 `plan:<D>`。已核定保留单列，待复核的保留决定仍是待办。 |
| `totals` | 本次按类对不同的 (T, 股票代码) 计数。未结清单另算，不能把两栏相加。任一目标日相应范围未知时该项总数为空，已知日期的数量仍可看。 |
| `evidence`、`notifications` | DG 内部保留已确认运行及摘要引用、实际尝试、回执引用和按组的异常及明确解除依据，供定向刷新与[提醒](dagster-daily-data-audit-feishu-notification-low-level-design-v1.md#adj-notice-details)核对。不给页面返回。没有逐股数组、原始响应、人工审批原文、文件路径或异常堆栈。 |
| `evidence.plan_checks[]`（内部可选，2026-12-14） | 按[飞书提醒 LLD §15.1](dagster-daily-data-audit-feishu-notification-low-level-design-v1.md#audit-feishu-plan-recovery)从本次已核实的逐日回执提取 `planned_date`、`trade_date`、`interval`、带时区的最后有效取源时间 `observed_at` 和 `receipt`（运行号及摘要）。一次取源实际覆盖几个计划就按绑定逐项列出。未确认、人工登记、重放、未实际取源、工作范围或回执不符不计。旧版缺此列表不能据此解除漏跑。所有汇总路径复用已读证据，不新增查询或文件读取，不调整常规状态、原交易日待办及公开字段。 |

**计数的独立依据。** 以 T 为单位处理完后释放逐股集合。以原作业核验过的相对路径和摘要读取初次差异、独立复验差异及 `items.parquet`。所有引用绑定运行、目标日和摘要，不用今天的行情推断历史。详见[差异分类](../../orchestrator/src/orchestrator/defs/adj_factor_revision.py)和[逐日发布](../../orchestrator/src/orchestrator/defs/ops/adj_factor_revision.py)。

| 每个 T 的列 | 纳入与排除 |
|---|---|
| 差异股票数 `different` | 只计本期真实比较中不同的股票代码，首次和复验差异取并集。少返回也属于比较差异，注明其中已核定保留数量。只有人工登记或旧响应重放时没有新比较，显示未核对。 |
| 自动修正数 `corrected` | 仅计实际有更新动作且本期已核实两层发布完成的股票。按操作编号和目标日核对前后发布进度，至少一层发生修正。补复验沿用的旧发布、人工保留和另行修正验收都不再计为本期自动修正。只完成 Raw 时保留分层进度。 |
| 待人工数 `review` | 取最后确认的仍待 `review` 的股票，含保留证据待核。已核定保留单列。不能用 `raw_action=review` 代替此项，少返回可能保留原值且仍需人工决定。 |
| 修正失败数 `repair_failed` | 有明确受影响键且检查或发布失败、尚未修好的股票。只读到整日失败就显示未知，不把全市场都计成失败。后续修好仍保留曾失败的步骤和时间。 |
| 未完成复验数 `recheck_pending` | 两层发布已核实而源值尚未核实的股票。区分正在等待与明确请求失败。复验发现不同或少返回按新事实处理，不能继续报请求失败。 |

分层按回执中的 `layer_progress` 和 `layers.*.changed` 区分尚未开始、提交待核实、读回通过且有改动、读回通过且未改动。文件结果和 `latest.status` 分列。`not_requested` 没有独立复验，`unverified` 尚未核实，`same / different / missing` 分别为同值、再变、少返回。只在比较完整、差异为零且无相反证据时显示同值。各类数字分别去重。同一股票先修好又复验失败可同时计入两列。无可靠范围用 `null`，有完整证据证明没有才用 0。

### 23.4 首次、迟到刷新和中断

- **首版与普通刷新。** 复用 `generate_data_audit_summary` 已读的日历。在 `make_summary`、板块和依赖核对完成之后写入本栏。板块确认或复核的提前返回也走同一输出点。以相同证据重算时保留原处理时间。定向更新旧业务日不附加后来处理日的新业务结论。
- **只更新本栏。** 在原 `SummaryConfig` 增加可选的 `revision_run_id`，默认不传。传入时核对该复查运行确属本日报、已结束，且已有成功日报。复制现有报告，只更新本栏和生成时间，保留原资产观察时点、行、合计及板块证据。新观察时间记在本栏。不得通过塞入两个资产键强迫重查当日交付。没有首版时仍由原首版流程或指定日补生成负责。
- **定位变化。** 复用原刷新传感器及其 JSON 游标，保留现有板块和分钟证据分支的优先级。在已读日历的常规分支同时检查复查作业最早一条未消费终态。一次处理一条，沿用目前一次选择一个板块完成事件的粒度。按结束时刻和运行表行号共同排序，查成功、失败、取消；同一时刻的记录按行号接续。还未产生相应日报时不占用常规刷新机会。旧游标缺少此位置时从获准交接范围开始。长期停机或缺少相应日历，明确列出待核日期，按指定范围接续，不扩大常规窗口。
- **判重和确认。** 通过原 `_request`、[运行键构造器](../../orchestrator/src/orchestrator/defs/run_contracts/run_keys.py)，使用日报作业、B 和复查运行编号标识一次定向刷新。相同运行被首版、普通刷新或板块刷新纳入时直接确认。以成功日报的已纳入运行引用确认消费，不能在请求提交时确认。已有同键在途时等待。按 [Dagster 传感器运行键约定](https://dagster.io/docs/api/dagster/schedules-sensors)，同键不能负责失败续跑。已失败或取消则保留定位信息，在传感器评估结果中给出 B、复查运行编号和失败的日报运行编号，按 B 和原复查运行编号手工续办汇总。其他日期的常规刷新照常工作。未读到有效新版不推进该位置，不能通过持续换键重试。
- **失败隔离。** 观察与写入都使用既有日报作业。复查分支无法读取时，首版仍可生成原资产结论，附本栏不可核实和已核实的旧待办。仅刷新本栏失败时保留原成功日报，不能发布一份空清单。原汇总本身失败仍按原规则处理。复查任务运行中不读半成品。对已终止但汇总中断的运行，读取已经交付的完整逐日回执，后续复查作业完成合并后再确认结案。日报不抢占修复职责。

### 23.5 读写量、恢复和验收

以下只计新增工作。未实测的耗时、内存、队列延迟和明细大小不设推测上限。当前 [§30.7.11](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-revision-tracking-step5-20261213) 测的是复查作业，不能直接当作日报开销。

| 路径 | 推导和核验 |
|---|---|
| 传感器 | 无变化时新增 1 次只读运行查询，限定复查作业、游标后最早终态，最多 1 行，正文事件、资产、Check 和新增日历文件读取均为 0。命中时至多再定位 1 次该运行的步骤结果，按需读 1 份范围，已有日报按 B 复用，否则按 `read_summary` 至多 1 次定位、1 次输出。待提交时另查同键任务 1 次、最多 1 条。只传日期、运行引用及游标，不读逐股明细。 |
| 汇总及中断续办 | 按 B 的处理日区间一次定位相关运行，另定位区间前最近一条终态。设本期涉及 R 次尝试、另有 K 个按前版及未合并引用需核实的运行，按运行去重，每个取步骤输出或失败事件最多 1 条，有执行范围时读 1 份。若有继承标签而是否进入操作不明，按实际父运行及开始事件另计。复用已有同日报告或前一开市日报告时，每份至多 1 次定位和 1 次输出。缺失时用复查版本核实，不逐日倒查日报。 |
| 明细 | 设前版 U 个未结日期，本轮 V 个涉及日期，按 U + V 合并。设核对 J 份不同的逐日回执，每份最多引用初次差异、复验差异和事项明细各 1 份，最多 3J 份引用，按路径和摘要去重。此前未结摘要不能复用时按实际需补读的旧引用另计。文件摘要读取和 Parquet 扫描分列。逐日释放，记录最大单日行数、字节和内存，不能逐股查事件。 |
| 终验 | 重新读取本轮每个新报告的输出各 1 次，核对独立保留的原版、涉及的运行、回执和明细，按上两行相同范围另计。记录首版、无变化、迟到、中断前、接续及终验各自耗时、最慢查询、记录数、扫描次数、摘要字节和峰值内存。除原日报任务本来需要的证据外，新增行情、源请求、原资产写入和复查凭证写入均为零。 |

**第一步隔离验收。** 在现有 [日报证据测试](../../orchestrator/tests/test_daily_data_audit_evidence.py)、[板块测试](../../orchestrator/tests/test_daily_data_audit_dc_index.py)、[指数分钟测试](../../orchestrator/tests/test_daily_data_audit_index_minute.py) 之外，新增[股票复权因子复查日报测试](../../orchestrator/tests/test_daily_data_audit_adj_factor_revision.py)。使用临时 DG、临时 Lake 及暂存区、替代源，复用[复查作业真实入口样本](../../orchestrator/tests/test_adj_factor_revision_acceptance.py)，独立断言下列结果。所有临时资源均放在本任务的仓库外临时目录，完成验收后清理。

1. 以正式旧日报的字段为依据，比较接入前后同一输入的每条资产、合计和板块结果。四种输出路径均有相同复查结论。覆盖无首版、日历缺失、应查未运行、手工查旧日、周末处理、跨午夜和同日成功后失败。未启用时无漏跑告警。
2. 覆盖两层同股、两种原因、先失败后成功、改后又变、缺键、待核保留、人工决定、不同 D 同一 T 和同一回执重放。分别核实未变、只改一层、两层都改，及 5,588 只中改值 5,402 只后补验。该规模沿用 §30.7.11，核对每个股票日期，摘要不含逐股值。
3. 汇总中断、有回执无汇总、缺失或损坏凭证、在途及取消、同一时刻多条终态、定向刷新失败再续办、迟到板块确认、旧日期刷新不得清空或倒退新结果。核对旧版仍可按原运行编号读取。以相同输入分别测现有路径、增加运行取证后和读取差异后开销。原汇总未通过或复查引用不能复现时不进入下一步。

### 23.6 本机 Wealth 合同与编码门禁（第二步）

[装配](../../../src/app/runtime/data_audit.py)仍依赖[本机开关](../../../src/foundation/config/data_audit.py)和登录，只有 dev 或 local 且开关已启用时挂载。既有板块管理员权限不扩展到股票复权因子。不引入新路由、写入按钮和运行配置。

- `DataAuditReader.read` 按 §23.3 白名单显式投影公开字段。日汇总在顶层只给一份展示结果。单项接口仅对 `raw_tushare_adj_factor`、`silver_adj_factor` 附同一份公开数据，其他资产和 ETF 复权因子不带此栏。接口仍按原业务日和 `summary_run_id` 定位。无匹配版本不改查最新，旧日报缺此栏显示「未提供历史复查结果」，坏字段只影响本栏，整份日报读取失败走原错误语义。保留现有调用方不传运行号时的接口行为。
- [前端类型](../../../wealth/src/features/data-center/api/dataAuditApi.ts)在 `AuditDay` 和 `AuditDetail` 复用同一可选结构。[页面](../../../wealth/src/pages/data-center/DataAuditPage.tsx)复用原行与详情对话框，两层显示相同摘要，不增加资产行，不重算原列表的待人工确认筛选数，详情标出当前层，按原交易日倒序展示。未知日期另列原计划日。显示本次核对、仍待处理、文件和最新源值两项结论。按服务端计数展示，不能从两条资产行再算一次。切换业务日或选择另一版时关闭旧详情或保持原版明确标记，迟到响应不能覆盖当前选择。
- 单次列表或详情沿用现有查询成功运行、读取事件各一次，单个请求共用 [DataCenterPolicy.sql_seconds](../../../src/foundation/config/announcement_archive.py) 的 4 秒。列表加一次详情最多 4 次 DG 查询，复查栏不单发请求。中断后重开详情按原运行号最多 2 次；终验对同一版列表和两个详情合计最多 6 次。核对新增字节、序列化和页面耗时，不以 12 月 11 日单份样本规定上限。

| [通用清单](../../../wealth/docs/system/module-delivery-checklist-v1.md) | 适用性、落点和验证 |
|---|---|
| §2.1–2.5、2.8、2.10 | 适用。复查作业、日报、读取服务、日汇总和资产详情、前端类型至现有页面逐项比对。同一天改一只、复验失败、后来恢复，核实原版与新版分别一致，空值与零不混用。 |
| §2.6–2.7、2.12–2.13 | 适用。只扩展本页股票复权因子两行，原方案、接口和实现同轮核对。采用现有日报状态和错误处理，不增例外、模块开关或兼容分支。核实板块操作、筛选和登录不变。 |
| §2.9、2.11、2.14–2.16 | 不涉及图表、策略配置、双图坐标和指标卡。仅在现有表格与详情检查长日期、多条原因、未知值的可读性。 |
| §2.17–2.18 | 适用。扩展[API 集成测试](../../../tests/web/test_wealth_data_audit_api.py)与[页面测试](../../../wealth/src/pages/data-center/DataAuditPage.test.tsx)。用隔离 DG 真实输出经本机 API 驱动页面，测试首次进入、切日、刷新、点击两层、旧版、失效版本、未登录及关闭开关。检查未泄露内部凭证、路径或逐股源值。 |

**编码前核对。** 2026-12-13 用 CodeGraph explore、impact 核对页面、请求封装和读取服务，按路由路径和资产键补查装配、板块窗口和测试。现有读取服务重建顶层时丢掉可选复查栏，详情只返回单行。保留现有蛇形字段名，在 `src/biz/schemas/wealth/data_center/adj_factor_revision.py` 声明逐层可公开的结构，由读取服务投影，路由只负责按资产键选择。复查对象损坏时只返回 `{"adj_factor_revision":{"status":"unavailable"}}`，原栏有效但部分证据不可用时仍展示可核实的日期和上次确认的待办。缺栏时不补字段。

12 月 14 日隔离日报中，12 月 3 日两层改值后复验失败。列表和两层详情的 `adj_factor_revision.totals` 均应为 `{"different":1,"corrected":1,"review":0,"repair_failed":0,"recheck_pending":1}`。同日补验通过后，最后一项为 0，历史保留两个处理时刻。只把最近尝试的日期、状态、失败步骤和时间传给页面。复查运行号、内部证据、通知分组、人工决定原文均不公开。

在现有表格第一列的股票复权因子名称下和详情中复用 `features/data-center/ui/AdjFactorRevision.tsx`。详情按原交易日倒序，无法确定目标日的另列。日期或报告版本变化时清理旧选择，详情按日期、版本及资产键重置读取，继续使用原有取消逻辑。验证上述 API、Wealth 类型检查、页面测试、全量测试、构建和真实接口驱动的页面。仅有前端替身不能通过本步验收。只用现有依赖，不安装、不连正式作业。

<a id="adj-report-acceptance"></a>

### 23.7 步骤 1 日报生成和刷新隔离验收（2026-12-13）

**目标和边界。** 在原日报中加上独立的股票复权因子复查结果。复查失败不改变当天两层资产的交付和齐备判断。使用本机 Dagster 1.13.26 的临时实例、临时 Lake 和暂存区、合成日历与股票、替代数据源。使用真实复查和日报作业、运行表、事件与逐日回执。时钟按用例控制，跨午夜用例只在临时运行表设置结束时间。未设置正式应查时刻，未启用复查、页面或飞书。

| 验收项 | 实现和已核实的结果 |
|---|---|
| 旧日报和四种生成路径 | [汇总作业](../../orchestrator/src/orchestrator/defs/daily_data_audit/jobs.py)在同一个输出位置加入可选字段。固定观察和生成时刻，取提交 `2dc2226b6` 的原汇总代码在内存中运行，对照同一输入下的新版。除新增字段外报告整体一致，包括 179 条资产记录、统计、板块结果。与 §23.1 正式样本的日期、输入不同。首版、普通增量、实际板块标准集确认、单独刷新四条路径均核实了同一份复查结果。 |
| 归属及取证 | [复查栏](../../orchestrator/src/orchestrator/defs/daily_data_audit/adj_factor_revision.py)用 `_runs` 限定业务日及前版，`_read_window` 分开最近尝试和已确认版本，逐版核验 `previous`、`unmerged` 和 `recovered`。周五开始周六结束仍归周五，周六新开始归周一。验证排队、继承标签后取消、同日先成功后失败、缺日历、计划日失败再恢复。仅在隔离输入区分未启用、未到期和应查未运行。手工查旧日不能代替常规复查。 |
| 计数与历史待办 | `_collect_rows` 按原交易日读证据，`_target` 分开处理比较、发布、复验和人工决定。两层同股、同股两种原因、两个计划日复查同一原交易日均按股票去重。核实同值、只改 Raw、两层修正、Raw 已替换但 Silver 未开始、恢复发布、复验再变、少返回、人工登记重放。10 只少返回的样本中，5 只有依据保留、另 5 只待核，补齐依据后 10 只均保留。 |
| 中断与损坏 | 有逐日回执但没有汇总时列为待合并，未确认的结果不清除历史待办。缺回执、签名改变和明细损坏不能当作 0。保留可核实的日期和上次有依据的未结清单。次日复查补出的回执不能倒填旧日报。单独刷新缺首版、引用日期错误或引用不可核实时失败，原成功日报仍可按运行编号读回。 |
| 迟到与判重 | 原传感器保留板块和分钟处理顺序。验证同一结束时刻两条记录按运行表行号接续，同键在途不重发。失败或取消后给出原运行和日报运行编号，手工续办成功、读回新版包含该引用后才推进游标。未核实的引用不推进。未调整正式传感器状态。 |

**实测方法。** 在同一进程模拟 2026-12-14、15 两个业务日。12 月 3 日的 5,588 只合成股票中，前 5,402 只从 1 改为 2，其余 186 只保持 1。两层读回逐股核对。首次取源成功，复验请求失败，次日补验后在写汇总前中断，再由复查作业合并并对同一日复查。复查作业共调用替代源 4 次。日报各路径调用源 0 次，临时 Lake 和复查暂存文件的路径、大小、修改时间与文件编号在每次汇总前后一致。

下表为各路径单次实测，时间为毫秒。日报耗时含隔离作业执行和读回输出。传感器两行只计新增的终态定位函数。运行结果列为复查步骤输出或失败事件的定位次数，中断无输出也算一次。JSON 列为范围和回执的文件摘要读取次数。明细列依次为 Parquet 文件摘要读取次数、SQL 逐文件扫描引用次数，不等于物理磁盘读取次数。SQL 最慢列分别是临时实例 SQL 和逐股明细查询耗时，无查询用横线。峰值为进程累计最高常驻内存，包含替代源和原复查作业。新增栏按紧凑 UTF-8 JSON 计字节。

| 路径 | 耗时 | 运行结果 | JSON | 明细 | SQL 最慢 | 新增栏字节 | 峰值 MiB |
|---|---:|---:|---:|---:|---:|---:|---:|
| 传感器未命中 | 1.68 | 0 | 0 | 0 / 0 | 0.083 / — | — | 255.3 |
| 原日报 | 42.32 | 0 | 0 | 0 / 0 | 0.398 / — | 0 | 322.9 |
| 仅加运行取证，测量时跳过分日计算 | 48.97 | 1 | 1 | 0 / 0 | 0.440 / — | 865 | 322.9 |
| 完整首版 | 52.75 | 1 | 2 | 2 / 2 | 0.402 / 1.057 | 2,334 | 322.9 |
| 同输入重算 | 105.23 | 1 | 2 | 2 / 2 | 0.461 / 1.217 | 2,334 | 322.9 |
| 定向刷新 | 44.61 | 1 | 2 | 2 / 2 | 0.080 / 1.741 | 2,334 | 322.9 |
| 传感器命中 | 0.46 | 0 | 1 | 0 / 0 | 0.035 / — | — | 322.9 |
| 次日无新处理，沿用未结清单 | 51.84 | 1 | 1 | 0 / 0 | 0.403 / — | 1,164 | 322.9 |
| 补验中断，读取待合并回执 | 42.38 | 2 | 3 | 0 / 0 | 0.049 / — | 2,346 | 351.0 |
| 恢复后定向刷新 | 46.45 | 3 | 5 | 1 / 1 | 0.066 / 0.786 | 2,645 | 351.0 |
| 独立终验 | 57.69 | 2 | 6 | 3 / 5 | 0.021 / 7.059 | — | 351.0 |

- 未命中只发出 1 条业务 SELECT，另有临时 SQLite 连接的 2 条 PRAGMA。首版处理 1 个原交易日，差异与待办明细各 5,402 行，共 203,518 字节。恢复时读回 5,402 行已解决事项，198,100 字节。数量对应同一批股票。原日报 156,551 字节，完整首版 158,908 字节，差 2,357 字节，含字段名和分隔符。
- 同输入重算较慢，另起进程保留垃圾回收并记录其耗时。连续 5 次实测为 107.40、51.98、51.91、53.27、51.83 毫秒，其中第 1 次发生一轮耗时 53.69 毫秒的第 2 代垃圾回收。各次均为 1 次运行结果定位、2 份明细扫描，输出相同。没有把单次结果当作正式耗时上限。
- 终验按运行编号逐份读回原版、仅取证的测量版和 6 份新版，共 8 份。另查 2 份已确认的复查结果、3 份范围、3 份回执，核对摘要与 3 份明细的全部股票代码，逐股验证待办、结案及两层文件。表中终验的 5 次扫描含验收单独读取的 Raw、Silver 各 1 次，日报生成没有读取这两份行情文件。最慢一次包含打开验收连接和取回结果。

**回归和限制。** 最终运行 `tests/test_adj_factor_*.py`、`tests/test_daily_data_audit_*.py`、`tests/test_stock_limit_streak.py`，共通过 452 项和 18 个子测试，耗时 156.05 秒，其中[本步新增测试](../../orchestrator/tests/test_daily_data_audit_adj_factor_revision.py) 24 项。报告有 1,033 条弃用和预览功能等警告。另通过 24 项旧系统清退检查、改动文件 Ruff 检查、编排目录源码与测试的 Ruff 语法和未定义名称检查、文档完整性及改动链接检查。

调试时的日历样本未覆盖所需的上一个复查日期，已扩展并断言实际请求日期。第一次板块确认测试漏替换板块模块独立使用的默认 Lake 路径，按 12 月 14 日只读查询了正式上交所交易日历中的上一交易日，临时实例缺参照标准集，测试未通过。已将该模块指向临时 Lake，按现有板块流程从 11 月 19 日基准日重新验证。上述失败不计入验收依据。没有正式写入、正式复查调用或通知投递。正式运行存储的查询耗时、真实调度时刻与页面和通知的消费结果均未由这次隔离测试验证。

<a id="adj-report-wealth-acceptance"></a>

### 23.8 步骤 2 本机 Wealth 隔离验收（2026-12-13）

**结果。** 按[日报方案 §13.1](dagster-daily-data-audit-wealth-data-center-plan-v1.md#adj-report-plan-details)和 §23.6 通过。运营能从股票复权因子两行看到同一版的历史复查摘要，再分别查看 Raw、Silver 进度。当天交付与齐备仍用原资产证据。没有新增操作入口、依赖或工程规则。

| 核对内容 | 实现与验证 |
|---|---|
| 公开内容和权限 | [公开字段](../../../src/biz/schemas/wealth/data_center/adj_factor_revision.py)由[读取服务](../../../src/biz/services/wealth/data_center/data_audit.py)逐层筛选。[日汇总和单资产路由](../../../src/biz/api/wealth/data_center/data_audit.py)沿用登录和本机开关。日汇总顶层一份，179 条资产行中均无此字段。两个股票复权因子详情与顶层一致，ETF 复权因子和股票日线行情没有此栏。故意加入的内部凭证、复查运行号、逐股源值、路径和人工决定原文均未返回。未登录为 401，关闭开关或生产环境为 404。板块管理员操作权限不变。 |
| 版本和失败 | [接口测试](../../../tests/web/test_wealth_data_audit_api.py)核对按运行号精确取回，缺运行号沿用原行为。用隔离实例实测错误日期与不存在的版本均为 404。旧日报缺栏，新栏损坏只显示本栏无法核实，整份日报损坏仍按原规则处理。有效但证据不全时保留可核实的日期和待办。 |
| 列表、详情与切换 | [前端类型](../../../wealth/src/features/data-center/api/dataAuditApi.ts)、[页面](../../../wealth/src/pages/data-center/DataAuditPage.tsx)、[复查摘要和详情](../../../wealth/src/features/data-center/ui/AdjFactorRevision.tsx)及[样式](../../../wealth/src/pages/data-center/data-audit-page.css)复用现有表格和对话框。按业务日、日报运行号和资产键读取。页面测试核对迟到结果丢弃、异常筛选、当天齐备与此前复验失败并存、原交易日倒序、计划日、应查未运行、人工保留和未知数。10 只股票中已核定保留 5 只、待人工核实 5 只时分列展示。 |
| 生产者与消费者 | [日报专项测试](../../orchestrator/tests/test_daily_data_audit_adj_factor_revision.py) 24 项通过。另在临时目录收集测试经 `metadata` 读回的 57 份复查栏，逐份通过公开字段校验，包含主动标为无法核实的 8 份。份数含重复读取。异常输入由接口测试独立构造。 |

**浏览器验证。** 使用现有两个 Python 环境，在临时 Lake、暂存区和 DG 实例运行复查与日报作业。临时 HTTP 服务用 DG 的 GraphQL 执行查询，Wealth 挂载现有本机路由，Chromium 打开构建后的 `/wealth/data-center/data-audit?date=2026-12-14`。替代上游取数、登录身份和页头行情，数据审计接口与页面之间没有替身。以下日期均为隔离样本，时间为北京时间。

- 12 月 14 日 10 时，12 月 3 日的一只股票两层均已修正，独立复验请求失败。原版差异 1 只、自动修正 1 只、待人工 0 只、修正失败 0 只、未完成复验 1 只。11 时补验同值。新版已生成但列表未刷新时，重新打开详情仍是原版。刷新后两层均保留两次处理时间，修正仍为 1 只，未完成复验为 0，待办清零。再次用原版运行号读取两层仍是原结果。
- 12 月 15 日取源失败，五项数量全部显示未知。切至 16 日没有本次核对，仍保留 3 日待办、15 日首次发现时间和重新取源的提示。切至用步骤 1 前代码生成的 11 日旧日报，两行均提示未提供历史复查结果。
- 浏览器切版流程的 14 次数据审计 HTTP 请求均成功。补充待办分类和人工保留显示后，重跑新版、刷新、切日和旧日报的 13 次请求均成功。两轮控制台均无错误或警告。1600 × 1000 桌面宽度下表格与对话框可读。390 像素宽时仅核对复查详情，正文实际宽度与可视宽度均为 324 像素。整页仍沿用 Wealth 的 1460 像素最小宽度。

**请求和开销。** 下表是同一临时服务各路径一次本机测量。接口耗时从发出 HTTP 请求到读完响应。新增字节为响应与仅去掉复查栏后紧凑 UTF-8 JSON 的长度差，已核对完整重编码与原响应字节相同。序列化只计公开复查栏在同一进程连续编码 1,000 次的平均耗时，未计入 HTTP 请求耗时测量。

| 12 月 14 日版本 | 请求 | DG 查询次数 | HTTP 毫秒 | 响应字节 | 新增字节 | 复查栏编码微秒 |
|---|---|---:|---:|---:|---:|---:|
| 原版 | 列表 | 2 | 47.35 | 135194 | 1260 | 6.92 |
| 原版 | Raw 详情 | 2 | 21.30 | 2094 | 1260 | 6.22 |
| 原版 | Silver 详情 | 2 | 20.62 | 2102 | 1260 | 6.38 |
| 补验通过 | 列表 | 2 | 82.67 | 135149 | 1222 | 6.81 |
| 补验通过 | Raw 详情 | 2 | 175.94 | 2056 | 1222 | 5.83 |
| 补验通过 | Silver 详情 | 2 | 18.01 | 2064 | 1222 | 6.04 |

一次定位、一次读事件，共用原 4 秒预算。复查栏额外查询 0 次。列表加一个详情 4 次，关闭后重开详情 2 次，列表和两层详情合计 6 次。页面进入至翻到第二页看到两行，原版 457 毫秒，新版复测 407 毫秒。点击至复查详情可见，原版 Raw、Silver 分别 101、100 毫秒，新版分别 99、100 毫秒。原版刷新至新版摘要可见 54 毫秒。以上是隔离样本实测，不作为正式环境性能保证。

**回归和限制。** 接口及子系统依赖测试共 23 项通过，指定 Ruff 规则通过。Wealth 类型检查、[页面专项测试](../../../wealth/src/pages/data-center/DataAuditPage.test.tsx) 28 项、全量 197 个文件 1,825 项及构建通过。全量已包含页面专项。保留测试框架警告和构建大于 500 kB 的分块提示。本次未改打包配置。

首次临时工程未按原相对路径放置自选股测试夹具，首次浏览器验收未提供页头 Logo，首次额外核验股票日线行情误用了资产键 `raw_tushare_daily`。分别恢复临时工程引用、由浏览器从仓库读取原图、按实际日报使用 `raw_tushare_stock_daily` 后复测。失败轮次不计入通过依据。未部署、未启用正式复查、未向正式实例或 Lake 写入。步骤 2 不包括飞书回放或投递。

<a id="adj-revision-missed-lld"></a>

### 23.9 股票复权因子常规复查漏跑判断（2026-12-14，已确认）

对应[方案 §13.2](dagster-daily-data-audit-wealth-data-center-plan-v1.md#adj-revision-missed-plan)。本节细化 §23.2 的第 2、3、6 条。沿用 §23.3 的字段和 §23.4 的刷新方式。目标是让同一业务日的首版、刷新和事后重算都能识别根本没提交的整日复查。已确认沿用次日首版、同计划手工整日执行有效、跨日补查按实际处理日归档。

#### 23.9.1 改动前的路径与实际证据

| 查到的位置 | 现状及影响 |
|---|---|
| [常规调度](../../orchestrator/src/orchestrator/defs/schedules/adj_factor_revision.py)与[正式安排](dagster-stock-adj-factor-history-repair-low-level-design-v1.md#adj-revision-schedule-20261214) | 2026-12-15 起北京时间 00:14，休市跳过。12 月 14 日只读核对 DG，常规复查、[零点日报和刷新传感器](../../orchestrator/src/orchestrator/defs/daily_data_audit/jobs.py)均为 `RUNNING`。下次日报为 15 日 00:00，审计 14 日。下次复查为 15 日 00:14，计划日为 15 日。 |
| 正式作业和日报 | 交接运行 `510e7526-0572-4878-b394-182e96460ad3` 于 14 日 00:14:16 开始，00:14:19 成功。带 14 日运行键，没有定时调度名称，已登记至 14 日，无待办。业务日 11 日的正式日报 `dbedc8c4-0bc6-4087-be0e-46e8a0768032` 有 179 行，复查栏为 `not_enabled`，五项计数为空，无复查提醒，符合当日安排。这些证据均早于首次定时执行，尚无正式漏跑样本，不能估计漏跑概率。 |
| [日报生成](../../orchestrator/src/orchestrator/defs/daily_data_audit/jobs.py) → [复查取证](../../orchestrator/src/orchestrator/defs/daily_data_audit/adj_factor_revision.py) | `generate_data_audit_summary.emit` 调用 `revision_report` 时省略 `due`，默认值为 `False`。没有常规任务时不会进入 `not_run`。[日报测试](../../orchestrator/tests/test_daily_data_audit_adj_factor_revision.py)和[提醒测试](../../orchestrator/tests/test_daily_data_audit_notifications.py)直接传 `due=True`，只证明分支可用。 |
| `_read_window` → `_runs` | 已用计划日和是否指定单日判断常规尝试，但在途、失败、未合并和最后尝试会混入其他计划或单日处理。只补查旧日失败也可能把漏跑盖成「未完成」。查询没有创建时间，排队时能看到、跨零点启动后重算反而可能看不到。只统计本机 DG 北京时间 12 月 1 日至 13 日创建且在更晚自然日启动的运行，共 11 次，涵盖所有作业，只证明创建与启动可能跨日，不能据此断定等待原因。 |
| [复查计划](../../orchestrator/src/orchestrator/defs/adj_factor_revision_planning.py)与[跨日跟踪](../../orchestrator/src/orchestrator/defs/adj_factor_revision_tracking.py) | `plan_revision` 允许已登记计划再次执行时没有新工作。下一轮可把漏查内容记入 `pending[T].missed[D]`，也可复用一次比较。登记进度、执行成功、返回行数或某个目标有回执均不能单独证明两个目标都已核对。日报不能反过来登记漏查或触发补查。 |

#### 23.9.2 先确定哪天应查

1. 在现有 `adj_factor_revision_planning.py` 中将定时安排与交接日 `FIRST_PLANNED_DATE` 分开。以生效日 2026-12-15、上海时间 00:14 为同一份定义，供调度注册生成原 `start_date` 和 `14 0 * * *`，也供日报按业务日 B 查询。保留调度名、默认状态、时区、运行键、[作业参数](../../orchestrator/src/orchestrator/defs/ops/adj_factor_revision.py)、取数范围和额度。日报不导入调度实例，不从当前开关、最近成功日或运行键反推历史。将来经批准调整时间或停查时保留原生效区间，意外停机仍按当时应查安排判断。
2. 沿用 [read_calendar](../../orchestrator/src/orchestrator/defs/daily_data_audit/registry.py) 的上交所日历和汇总开始时固定的 `observed_at`。B 休市跳过，B 缺失或日历不可读按原入口说明原因，不产出漏跑。无法确认上一开市日至 B 的归属窗口时本栏 `unavailable`。不为判漏跑额外读取目标日股票数据或另算一遍交易日历。
3. 在 `revision_report` 内统一计算，移除可省略的 `due=False` 和生产路径外手填开关。B 早于生效日无义务。否则将观察时间与 **B 当天** 00:14 比，小于为未到期，等于或大于为应查。判断是否到期只用于无整日尝试分支。首版、普通增量、板块确认与复核、历史重算、指定运行刷新都走 `emit`。日报日期取 `business_date`，不用汇总运行当天。

#### 23.9.3 只用对应计划的整日尝试决定常规状态

- **取证范围。** 保留 §23.2 的作业名、上个开市日后至 B 的处理窗口及可信前版。只在 `_runs` 的窗口查询增加 `create_timestamp`，同时保留原先跨窗口在途及结束的记录。窗口起点为上一开市日次日零点，终点为 B 次日零点，左闭右开。原查询与「在窗口内创建」取并集，限定创建时间不晚于观察时间，按运行编号去重。数据库创建时间按 UTC 转换，开始和结束时间用原时间戳。增加的记录只证明已提交，不改变处理日或前版选择。只有查询成功、相关配置可核实，且没有匹配的整日任务时才能判未运行。
- **识别整日。** 对已进入操作的终态，沿原链核验 `attempt.json` 及摘要。对排队、在途及未进入操作就取消或失败的运行核对本次提交的作业配置。计划日 D 等于 B、没有 `target_date` 和 `manual_decision`，按作业约定覆盖第 1、14 个开市日的整日任务才计入。参数缺省按 `RevisionConfig` 处理。用同一整日参数手工执行也算。只判断是否承担当日整日复查，不改调度标签决定的续办范围和取数额度。单日补查、补验、人工登记或其他 D 的运行继续参与明细、失败原因和未结清单，不替代当日任务。无法识别相关运行范围时不能把它当作不存在。
- **跨日。** 操作在 B 开始而次日才结束，终态按 §23.4 刷新 B。若 B 已提交、操作到次日才开始，B 截止时记在途，后来重算 B 仍保留当时已提交这一事实。仅有创建时间时不推断具体排队状态，不把次日开始或结束时间填成 B 的处理时间。实际处理结果按操作开始日归档，休市顺延，保留 D。未进操作的取消或失败按实际发生日列。B 之后才新建、指定旧 D 的补查不倒填 B。不把跨日排队的运行提前写入 B 的已消费终态列表。

**判定顺序。** 先按 §23.2 核验全链，再分出当日整日尝试，独立于所有任务共用的 `last_attempt`。保留实际最近尝试与逐日明细，按下表从上到下决定 `status`。

| 条件 | 结果 |
|---|---|
| 读取失败、范围不明、应有的签名或前版无法核实 | `unavailable`，保留最近可信待办，不新增漏跑或解除 |
| 当日整日任务仍在排队或执行 | `running`，即使另有单日成功也不提前完成 |
| 已有整日尝试 | 按实际先后及已确认引用核实同计划重试。失败、取消或中断未合并为 `incomplete`。有效整日成功为 `complete`，仍显示待人工事项。12 月 14 日真实交接照此显示 |
| 无整日尝试 | 生效前 `not_enabled`，生效日及以后但未到时点 `not_due`，已到时点 `not_run`。其他任务的在途、失败或成功均不能改写此项 |

整日执行状态与目标日结果分别判断。重试虽为 `SUCCESS` 但没有新工作时，已有未完成的整日尝试仍记 `incomplete`，除非有对应恢复或合法覆盖的证据。沿已核实的 `previous`、`recovered`、`work`、回执的 `plans` 和 `observed_at` 核对真正处理过的范围。已被先前核对覆盖而按原计划合法跳过的目标不强求重新请求。额外续办不增加当日常规目标。读取同一份回执服务多个计划时，按其中的计划日和间隔分别核实，不能只看原始运行的计划日。回执表明尚未取到源值、仅重放旧结果或仅人工登记时，不写成比较一致。两个独立单日任务即使都成功，也分别展示目标结果，不冒充一次整日任务。

#### 23.9.4 输出、刷新和恢复

1. 复用 `adj_factor_revision` v1。仅 `not_run` 时在 `current` 增加一条 `trade_date=null`、`planned_dates=[B]`、`failed_step=reason=not_run`。该条及五项合计均为未知，已核实的其他明细仍显示。沿用 `notifications` 的 `scope=plan, date=B, step=not_run, kind=audit_failed, state=open`，数量和运行号为空，下一步 `verify_progress`。不伪造运行、回执或跨日待办。重算 B 时按原计划日和 `plan/not_run` 匹配同一问题，优先复用已有日报。相同证据保留首次发现和最近处理时间。没有可验证旧记录时采用本次观察时间，不倒推为 00:14。
2. 彻底漏跑时没有终态事件，靠次日零点首版独立判断，不等 `next_revision`，不伪造 `revision_run_id`。没有首版或首版失败时按原日报流程补生成 B。提前生成的未到期版只有再次汇总才会更新。迟到、失败重试、同键在途、游标确认按 §23.4，保留原成功版本。中断后重算同一 B，不扫描全历史。没有新复查终态不增加轮询。原始交易日的漏查登记和核准补查仍由复查作业负责。
3. [读取服务](../../../src/biz/services/wealth/data_center/data_audit.py)和[页面](../../../wealth/src/features/data-center/ui/AdjFactorRevision.tsx)已支持七种状态，沿用同一日报版本。核对[提醒输入校验](../../orchestrator/src/orchestrator/maintenance/audit_notification_source.py)只接受与本日报同日的开放漏跑项。[提醒处理](../../orchestrator/src/orchestrator/maintenance/audit_notification_revision.py)的 `_plans` 在缺少显式解除时要求同业务日、成功尝试和非空目标，因此次日正常执行不会直接解除前一天漏跑，但也无法仅靠这个条件确认后来是否补齐了原计划。此次只验日报产出与提醒读取。正式启用飞书前，另按[提醒 LLD §14](dagster-daily-data-audit-feishu-notification-low-level-design-v1.md#adj-notice-details)核对原 D 全部应查范围的解除、去重和跨日恢复，不用次日正常成功代替，也不在本步改投递逻辑。

#### 23.9.5 开销与验收

**读写预算。** 日历和观察时点已由日报取得，判断到期新增查询为零。沿用 §23.5 的一次窗口查询和前版定位，增加一个创建时间列。设新增命中跨日创建记录 C 条，按运行编号去重后计入原 R，每条最多另取一次本次运行配置，已取过的复用。未开始不读半成品。只有实际涉及的运行及其已引用前版、回执按 §23.5 的 R、K、J 计算读取量，不逐日倒查。只在漏跑且入口未读同 B 旧版时，沿用 `read_summary` 至多一次定位、一次输出核实首次发现时间，不影响本次独立判定。旧版不可读不能据此解除旧待办。刷新传感器新增查询、Tushare 请求、正式行情和复查凭证写入均为零，仅沿用日报输出。中断后每重算一次 B 按同一范围再计一次，终验时每个新版本的输出读一次并独立核对对应证据。按 §23.5 分别实测正常、漏跑、跨日排队、重算和终验的查询数、行数、耗时、峰值内存与输出大小，和相同输入的原版比较。尚无新实现耗时实测。

**开发和验收顺序。** 先用[调度测试](../../orchestrator/tests/test_adj_factor_revision_schedule.py)和日报专项测试复现正式入口缺陷，再接入共用时间，分开整日和其他尝试，最后验证刷新及消费者。沿用 §23.5 的隔离实例和临时目录，替代源只隔离外部请求。用实际作业生成回执和日报，固定时钟，预期按下表独立给出，不给日报传 `due`，原测试中手填 14 日已到期的样本迁移到 15 日，保留 14 日无义务的反例。不关闭正式调度制造漏跑。

| 用例 | 必须通过的断言 |
|---|---|
| 时间与运行配置 | 14 日无任务不报漏跑，交接成功能展示。15 日 00:13:59 无任务为 `not_due`，00:14:00 起无任务为 `not_run`。16 日零点调度的 15 日首版同样判定。调度时间、跳过条件、常规配置与运行键不变。休市、缺日历、缺上个开市日分别验证 |
| 范围与顺序 | 只有单查、两次单查、旧计划失败、人工登记或异日在途均不抵消漏跑。整日手工执行和定时执行分别验证。覆盖整日失败后单日成功、同计划重试成功、成功后再次失败、无工作重试、已核实目标合法跳过和取证损坏 |
| 跨日与中断 | 在临时运行存储分别构造跨日排队、跨日执行、未启动取消、翌日才新提交，按本机 UTC 字段核对。验证首版和重算归属一致。补跑按实际日归档，晚到终态只确认一次。缺首版、汇总中断后接续、同版本重读均不清空可信待办 |
| 消费者与回归 | 同证据下首版、增量、板块和合法定向刷新结果一致。完全无运行时首版独立报漏跑，虚构运行编号不能通过定向刷新。原资产行和统计不变。经接口及 Wealth 两层详情核对状态、未知数、既有待办和历史版本。隔离提醒读取验证同日仅一个漏跑项，其他状态不误报，不实际投递 |

**正式读回另验。** 经评审实现并获准部署后，只读核对首个适用 B 的常规配置、实际运行、逐日回执与对应次日成功日报。若首轮为 15 日，目标为 12 月 14 日和 11 月 25 日。若上线时该日报已生成，先区分原版与新版，不自动追刷历史。正常样本只能验正常路径，漏跑反例以隔离验收为据。本次设计不包含正式执行或上线。

<a id="adj-revision-missed-acceptance"></a>

### 23.10 股票复权因子常规复查漏跑判断的隔离验收（2026-12-14）

**实现和验证范围。** 按 [§23.9](#adj-revision-missed-lld) 执行。只改复查时间定义、调度引用、日报读取和对应测试。保留原作业、运行键、补查批准范围、正式 Lake 路径及已有 v1 字段。未改变刷新传感器、取源、股票复权因子修复、周月线或飞书投递实现。

| 验收事项 | 落点和结果 |
|---|---|
| 首版独立判断 | [计划](../../orchestrator/src/orchestrator/defs/adj_factor_revision_planning.py)和[调度](../../orchestrator/src/orchestrator/defs/schedules/adj_factor_revision.py)共用 `SCHEDULE_START`。沿用 [Dagster 的计划执行时间和时区](https://docs.dagster.io/api/dagster/schedules-sensors)。[日报生成](../../orchestrator/src/orchestrator/defs/daily_data_audit/jobs.py)所有输出仍经 `emit`，由[复查栏](../../orchestrator/src/orchestrator/defs/daily_data_audit/adj_factor_revision.py)的 `revision_report` 计算。原版在 15 日 00:13:59 和 16 日零点生成 15 日日报都错误返回「未启用」。修正后依次为「尚未到复查时间」「应查未运行」。恰好 00:14 也能识别。14 日无任务不追报，有交接时展示交接。休市、缺日历及窗口不全均不报漏跑 |
| 运行范围与重试 | `_run_scope`、`_regular` 和 `_read_window` 将整日状态与最近尝试分开。手工整日和定时整日都能完成。旧计划失败、单日排队或失败、人工登记和两次单查均不能代替。两个目标已核实后整日登记可以不重复取源。已登记整日失败后，再次空跑成功仍为未完成。中断后实际恢复并处理目标可完成，再次取消仍为未完成 |
| 跨日归属 | `_runs` 单次窗口查询加入 UTC 创建时间。分别验证当天创建次日才启动、当天开始运行次日才进入操作、次日才新建、当天操作次日结束。前两者在原日保持在途，第三种保留原日漏跑，第四种用真实终态定向更新原日。次日处理保留原计划日，不提前消费终态 |
| 刷新与异常 | `_missing_plan` 保留同日同项的首次发现和处理时间。无首版、无效运行引用、取消、证据损坏、刷新失败后接续和板块更新均按 §23.4 验证。首版和普通刷新只在相同观察时间下比较全行。单日补验的实际数量仍可见，未执行的整日计划使合计未知。无虚构回执或补查请求 |
| 读取与提醒 | [日报测试](../../orchestrator/tests/test_daily_data_audit_adj_factor_revision.py)与[提醒测试](../../orchestrator/tests/test_daily_data_audit_notifications.py)不再注入 `due`。用临时投递账本和替代发送函数验证同一计划不重复提醒，原日期复验解除不撤销另一日漏跑，次日常规成功也不解除前日漏跑。正式跨日补齐后的飞书解除另验 |

**隔离环境和修正记录。** 复用 §23.5 的临时 DG 实例、Lake、暂存区、合成交易日历和替代源。首次排队测试把上海时间交给冻结时钟，SQLite 丢掉时区后，16:00 被当成 UTC，误归入次日。按本机 Dagster 1.13.26 的 `SqlRunStorage.add_run` 和 `get_current_datetime` 改用 UTC 冻结，作业仍使用上海时间。旧测试中「只补查旧日期，次日就没有其他记录」只适用于尚未启用的阶段，现分别断言原目标结果和当天是否漏跑。故意提交仅含间隔 1 的错误配置还复现了本次开发初版丢失可信待办的问题。已改为保留前版并将本栏标为无法核实，反例复测通过。上述失败轮次均不计入验收通过数。

**性能实测。** 使用提交 `48a10d487` 的日报读取代码和本轮实现，在同一套隔离夹具下分别生成 12 月 15 日日报。每种场景各测一次。SQL 次数为复查栏执行期间捕获的 SQLAlchemy SELECT 次数，不含其他资产、DuckDB 文件读取和读回验证。窗口记录数不含另行定位的前版。耗时单位为毫秒，箭头左侧为原版，右侧为本轮。大小为复查栏按 UTF-8 编码的 JSON 字节数。

| 场景 | SQL 次数 | 窗口记录数 | 复查栏耗时 | 整次日报调用耗时 | 复查栏字节数 |
|---|---:|---:|---:|---:|---:|
| 正常完成 | 5 → 5 | 1 → 1 | 11.71 → 13.06 | 61.99 → 63.16 | 2,548 → 2,548 |
| 漏跑首版 | 4 → 5 | 0 → 0 | 2.50 → 4.15 | 47.48 → 52.81 | 502 → 996 |
| 漏跑重算 | 4 → 6 | 0 → 0 | 1.95 → 6.71 | 45.65 → 52.63 | 502 → 996 |
| 跨日排队 | 4 → 5 | 0 → 1 | 2.28 → 2.99 | 47.49 → 49.61 | 502 → 498 |
| 无效定向刷新失败 | 4 → 4 | 0 → 0 | 2.70 → 2.28 | 34.86 → 32.21 | 未发布 |
| 保留成功版后重算 | 4 → 6 | 0 → 0 | 2.10 → 8.16 | 46.69 → 55.13 | 502 → 996 |

首版缺少运行时多定位一次同日日报，重算时还要读一次旧输出。跨日排队多读该次配置。最慢单条 SELECT 执行时间原版 0.091 毫秒，本轮 0.092 毫秒。进程累计峰值常驻内存原版 313.28 MiB，本轮 304.31 MiB，包含解释器、临时实例及夹具。本轮按运行号读回正常、漏跑、排队、接续各一份输出，分别为 4.04、4.02、3.59、3.81 毫秒。漏跑重算另按业务日读取最新成功版核对。五组成功产出各 179 行，逐行和原资产统计与原版完全一致，汇总阶段未增加源请求。以上为本机隔离样本，不作为正式运行时限。

**消费者。** 使用真实隔离日报输出，替换 DG HTTP 传输和登录身份，走本机 FastAPI 路由、[读取服务](../../../src/biz/services/wealth/data_center/data_audit.py)及公开字段过滤。五组成功结果均核对列表及同一版本 Raw、Silver 详情，每组查询 6 次。再把漏跑的完整接口响应交给临时副本中的 [Wealth 数据审计页面](../../../wealth/src/pages/data-center/DataAuditPage.tsx)。两层详情均显示「应查未运行」、计划日 2026-12-15 和待办未核实，未把未知差异显示为零。页面使用 jsdom，替代浏览器网络和外层导航。未访问正式用户页面。

**回归与正式边界。** 在 `lake_console/orchestrator` 使用项目虚拟环境，运行 `tests/test_adj_factor_revision*.py` 与日报证据、板块、指数分钟、复查及通知测试，361 项通过。在追加排队、取消、运行范围异常用例并修正可信待办保留后，执行 `.venv/bin/python3 -B -m pytest -q -p no:cacheprovider tests/test_daily_data_audit_*.py tests/test_adj_factor_revision_schedule.py`，218 项通过，耗时 103.98 秒，保留 708 条警告。两次覆盖有重叠，不相加。所有测试临时文件均在仓库外。全项目 Ruff 的 E9、F63、F7、F82 以及本次 5 个 Python 文件默认检查通过。仓库根虚拟环境的 `tests/web/test_wealth_data_audit_api.py` 19 项通过，临时 Wealth 副本中 `DataAuditPage.test.tsx` 28 项通过，另用本轮接口响应验证两层详情各 1 项通过。

12 月 14 日隔离验收结束时只读核对正式 DG，日报和复查调度及日报刷新传感器均已开启，复查仍只有 14 日的成功交接。当时未重载、未启停调度、未运行正式作业或发送消息。首个适用计划为 15 日 00:14，对应日报从 16 日零点开始生成。按 §23.9.5 另行核实正式版本和输出，不能把隔离漏跑样本当成正式事故。

<a id="adj-revision-missed-reload"></a>

### 23.11 管理员重载正式 DG 后的只读核对（2026-12-14）

**加载情况。** 北京时间 10:33:37，正式 DG 代码进程启动。10:33:44，工作区显示 `orchestrator` 为 `LOADED`，入口为 `orchestrator.definitions`，工作目录为本仓库的 `lake_console/orchestrator/src`。正式进程所用解释器与项目 `.venv` 指向同一环境。复查计划、调度及日报复查读取模块的源码最后修改均早于进程启动。三个模块和日报作业入口的本地字节码均与当前源码编译结果一致。以上验证了代码位置和文件版本，正式输出仍须按 §23.9.5 核对。

**运行情况。** 10:34 读回，正式实例要求的守护进程均健康，股票复权因子定时复查、零点日报和日报刷新传感器均为 `RUNNING`。最近一次复查仍为 §23.9.1 中的成功交接。最近一次成功日报 `385ffecf-5138-4b19-9f7d-c7662644bb2b` 对应 12 月 11 日，早于这次重载。未手工触发任务、调整开关、修改游标、写入 Lake 或发送提醒。

**待核实的正式结果。** 15 日 00:00 的日报对应 14 日交接。15 日 00:14 的首个定时复查计划应核对 12 月 14 日和 11 月 25 日，届时核实运行参数和逐日回执。16 日 00:00 开始生成 15 日日报，成功后核对该版常规状态、原计划日、目标日结果及历史待办。以上均为北京时间。

<a id="adj-wealth-local-lld"></a>

### 23.12 本机 Wealth 更新及基础验收（2026-12-14）

**目标和依据。** 按[方案 §13.3](dagster-daily-data-audit-wealth-data-center-plan-v1.md#adj-wealth-local-plan)验收 §23.6 已实现的列表和两个详情。[本机 Web](../../../src/app/web/app.py) 的 8000 端口直接读取 `wealth/dist`，更新前页面入口摘要与 11 月 22 日的文件相同。5174 为 Vite 开发入口，也向 8000 请求数据。17:44 后端已重启，晚于 13 日复查读取代码的更新。按实际接口返回验收，不以启动时间代替返回值。只在本机操作，不修改程序、登录、数据审计开关、运营后台、DG 调度、业务文件或投递记录。

**构建和恢复。** 复用 §23.8 的临时工程办法，使用当前 Wealth 源码和本机已有依赖，按 [package.json](../../../wealth/package.json) 在仓库外执行类型检查、测试及构建。保留自选股夹具、读取策略文件及页头图片的相对位置。测试失败先定位原因。核对新入口引用和内容后，将新资源放到本机 `wealth/dist` 的对应位置，保留旧入口引用的资源，最后在同一文件系统原子替换入口。旧入口保留到本轮验收结束。中断时先比对已安装的文件，复用相同内容，缺文件不切换，发现新构建导致页面不可用时恢复原入口。会话未登录时走现有登录，不能通过替换身份判定实机通过。

**验收和开销。** 复用 §23.6–23.8 的清单与正反测试。只构建一个版本，文件范围为该版本输出，构建和传输按实际耗时、大小记录。核对入口及脚本样式与实际服务一致。登录后查看 12 月 11 日，按当次运行号核实列表、Raw 和 Silver 两个详情。按 §23.6 正常读三次业务接口，共至多六次 DG 查询，重开一个详情另计至多两次。中断后若版本变化，按新版本重新核对，旧结果单列。单独记录登录及页面外层访问，不把它们计为日报读取。已有正式样本 179 行，股票复权因子两行均应有摘要，两层详情均标明业务日、各自层级和当日未启用状态。确认没有把旧日误报成漏跑，检查浏览器错误。首个适用计划和真实复查结果仍按 §23.11 后续核实。

**执行与核对结果（北京时间 12 月 14 日）。**

- 在仓库外用相同代码、配置和现有依赖执行 `npm run typecheck`、`npm run test -- --maxWorkers=4`、`npm run build`。类型检查通过，197 个测试文件共 1,825 项通过，含 [DataAuditPage](../../../wealth/src/pages/data-center/DataAuditPage.test.tsx) 的 28 项，耗时 40.73 秒。仓库虚拟环境执行 `python -B -m pytest -q -p no:cacheprovider tests/web/test_wealth_data_audit_api.py`，19 项通过，4.66 秒，1 条警告。这些测试验证页面逻辑和接口合同，正式数据证据见下。
- 构建命令从 17:50:51 至 17:50:59，按整秒相减约 8 秒，其中 Vite 报告 1.76 秒。输出 11 个文件共 6,535,410 字节，保留超过 500 kB 的分块提示。逐项比对工程和已有静态资源，仅新增脚本、样式和头像三项，核对后替换入口。17:51:58 完成，放置资源、核对引用和切换入口共 3.752 毫秒。没有重启后端、安装依赖或改动代码。
- [本机静态入口](http://127.0.0.1:8000/wealth/data-center/data-audit?date=2026-12-11)、脚本、样式和两个图标均返回 HTTP 200，与新构建逐字节相同。入口 652 字节、脚本 1,556,818 字节、样式 301,523 字节，单次本机读取分别为 32.19、9.36、2.99 毫秒，未计页面执行。未登录时数据接口返回 401，浏览器跳转至登录页。没有在 8000 端口单独登录，不能据此断言该静态入口的登录后操作已经验收。
- 用 Chrome 的已有登录会话打开 [5174 本机 Wealth 数据审计](http://127.0.0.1:5174/wealth/data-center/data-audit?date=2026-12-11)。该入口按 [Vite 配置](../../../wealth/vite.config.ts)请求同一 8000 后端。页面显示[11 日正式日报](http://127.0.0.1:3000/runs/39a426c6-49dc-4d62-b56b-b656d319fd14)生成时间 12 月 14 日 17:08:48，共 179 个数据集。第二页两行均为「已更新」「已确认齐备」，历史复查均为「常规复查未启用」「暂无待办」。这符合 11 日早于复查启用日的事实。
- 在同一列表依次打开 Raw、Silver。两个详情请求均返回 HTTP 200，`summary_run_id` 均为上面同一运行号。复查字段逐项一致，版本 1、业务日 12 月 11 日、观察时间 12 月 14 日 17:08:47、状态 `not_enabled`，本次记录和待办均为空。界面分别显示层级、暂无本次核对记录和暂无待办。两个对话框的内容宽度和可视宽度均为 738 像素。浏览器控制台未见错误或警告。网络观察覆盖两个详情，列表按界面核实，未实测后端 DG 查询次数。
- 本次只读核实历史样本。没有提前触发正式复查、补跑日报或改动通知。§23.11 的交接与首次常规复查仍需在 15、16 日日报生成后分别核对。

<a id="dc-member-review-audit-lld"></a>

## 24. 东方财富板块成分日更复查（2026-12-14，设计已确认）

执行、日期、输入版本、预算和恢复以[板块低层设计第 16 节](dagster-dc-board-data-onboarding-low-level-design.md#dc-member-daily-review-lld)为准。以下只定义日报的保存、使用和验收，不改变更新与齐备判定。

### 24.1 保存和合并

在 [jobs.py](../../orchestrator/src/orchestrator/defs/daily_data_audit/jobs.py) 的统一输出处给现有 `schema_version=1` 报告增加可选顶层 `dc_member_review`。沿用日报的业务日和运行输出，不增加单独报表或数据库。切换前报告没有这一栏，不能补成“已核实”。首版只汇总已有事实，后续按 D、P、版本与复查运行核实结果。复查单独刷新时，要求有前版日报，不能与其他指定刷新参数混用。只读前版并更新这一栏与生成时间，不改原行观察时间、板块标准或股票复权因子复查结论。原来的各条汇总路径均能带入最新已核实的同版结果。

| 内部字段 | 内容和约束 |
|---|---|
| `business_date, previous_trade_date, review_version, review_run_id, observed_at, checked_at` | 对应业务日、前一交易日、输入与规则版本、实际运行、观察与完成时间。没有事实时缺省或空，不能用页面打开时间冒充 |
| `status, reason` | 优先级见下表。原因指明缺哪份输入、哪个板块或哪种失败，不回传下载原文 |
| `counts` | `suspected, planned, compared, failed, unstarted, changed, unresolved, excess, requests, retries` 依次表示疑似缺项、计划、完成比对、失败、未开始、有差异、同名单仍冲突、本地涨跌家数过多、实际请求和其中重试。前八项单位为板块，最后两项单位为请求。无法核实时用空值，不用零代替 |
| `control, boards, samples` | 昨日涨停对照可用性及双向差异、已尝试板块摘要、有限样例。计数允许交叉的原因不求和，截断时展示实际总量。最多 112 个已尝试板块摘要，样例沿用板块 LLD §16.5 的上限 |

| 状态 | 进入条件及运营文案 |
|---|---|
| `waiting` | 相关输入、版本或运行结果尚未齐备。显示“等待复查”和具体原因。旧版本结果不得充当本版 |
| `incomplete` | 本轮失败、取消、缺少可验结果、部分失败或有未开始板块。显示“复查未完成”，同时保留本轮可核实差异。运行已经终止不能永远显示等待 |
| `review` | 已完成计划，出现名单差异、仍有矛盾、本地过多提示、对照异常或无法对照。显示“待核实”，区分未请求源站和实际回源。对照异常不推断整日错误 |
| `checked` | 已完成且没有上述待核实项。零回源显示“本地未发现疑点，未回源”，有回源显示“已核对所列板块”，合法同空单列。不得显示“全市场成分无误” |

复查结果不写入原行 `update`、`completeness` 或 `board_review`。保持 [alert_candidates.py](../../orchestrator/src/orchestrator/defs/daily_data_audit/alert_candidates.py) 与 [audit_notification_source.py](../../orchestrator/src/orchestrator/maintenance/audit_notification_source.py) 的状态集合和通知筛选。复查结果本身不新增告警，不掩盖生产失败。只有报告缺少本栏的历史日期才沿用无此栏展示。读取失败沿用报告不可用语义，不能解释为核查通过。

### 24.2 数据中心

- [DataAuditReader.read](../../../src/biz/services/wealth/data_center/data_audit.py) 目前按白名单构建日报。拟新增本栏的公开字段投影，复用当前一次日报读取。只公开日期、状态及原因、统计、对照和有限板块差异。内部文件版本、原始事件、路径、下载响应和凭据不返回。
- [每日审计路由](../../../src/biz/api/wealth/data_center/data_audit.py) 的 `read_day` 现用 `**result`。明确取出本栏，仅保留状态、原因、日期时间和计数作为顶层摘要，避免把全部板块明细带入列表。`read_asset` 只为 `silver_dc_member` 返回同名可选详情，沿用 `summary_run_id` 指定的那份报告。原始层、其他资产、概念分类确认和手动复查入口不变。不新增查询接口或按钮。
- [前端类型](../../../wealth/src/features/data-center/api/dataAuditApi.ts) 与 [每日审计页面](../../../wealth/src/pages/data-center/DataAuditPage.tsx) 同步可选字段。列表仅在标准层东方财富板块成分行显示摘要。详情沿用所选日报版本，展示上述范围和差异，名称变化单列。无栏时保持原布局。打开列表及详情不增加 DG 或 Tushare 请求。

### 24.3 验收

在现有日报、板块分类、分钟行情、股票复权因子及数据中心测试中加入新旧报告各一份。逐项验证首版等待、结果迟到、同日其他栏目先后刷新、P 单独换版、已结束但失败、部分核实、合法空名单、本地提示但零请求、旧版详情锁定。断言公开字段与实际运行匹配，普通列表不含板块明细，生产状态及通知候选与只去掉本栏的同一报告一致。同一次运行的结果被另一汇总覆盖时，下轮可重新合并，下载次数不变。上线前另验真实 DG 输出至数据中心详情及本机页面。这里尚未修改报告、接口、页面或通知代码。

### 24.4 日报和数据中心接入的开发及隔离验收范围（2026-12-14）

按 §24.1–24.3 和板块 LLD §16.3、§16.6 实施。当前刷新传感器仅指定汇总，板块确认和分钟结果可能提前返回。沿用原优先级及游标，所有原请求指定原汇总。把成分的变更查询、版本匹配、运行读取放在每日审计目录的 dc_member_refresh.py。未配置切换日期默认不运行。常规分支复用日历、已读报告，派发和单栏刷新二选一。可复用同日汇总，下一轮仍以实际报告为准。单栏合并不重算其他栏目。最新同版运行已结束且已合并时只做 §16.6 的一次变更查询和一次运行查询。失败、取消、输出缺失不自动重查。未完成输入重新核实，读取失败不能复用旧结论。中断后重评与最后一次验收各按同一轮预算，不需要历史扫描或数据文件读写。

现有 DataAuditReader、数据审计路由和 DataAuditPage 沿用同版报告。新增公开字段由数据中心 schema 投影。详情分清额外对照和疑似板块，按作业逐板块计数给出总差异与实际样例数，截断时说明，不能把第 16.11 节的 20 条对照样例当成全部差异。一次列表加一次详情仍为两次业务读取，按现有查询各一次定位运行、一次读输出，共至多四次 DG 请求。验证时在临时目录使用现有依赖和隔离实例，按 §24.3 覆盖实际运行输出、接口和页面，区分模拟的 DG 传输与真实业务路由。前端构建、测试输出不写入正式静态目录。此步不设切换日，不重载、不访问真实源、不改生产数据或通知。

<a id="dc-member-audit-acceptance"></a>

### 24.5 日报、接口、页面独立验收（2026-12-14）

**实现与边界。** [传感器及汇总](../../orchestrator/src/orchestrator/defs/daily_data_audit/jobs.py)保留板块确认、分钟行情和其他资产刷新顺序，零点计划只运行日报。原刷新传感器仍默认停止，最短间隔 600 秒。用项目分类函数注册平台审计、平台层、资产更新三项标签。[成分复查调度和读取](../../orchestrator/src/orchestrator/defs/daily_data_audit/dc_member_refresh.py)的 FIRST_DAY 留空。只有隔离测试指定首日。按日和输入版本派发，同日已有汇总可合并，已提交或失败的同一请求不自动重试。换版先撤下旧结论。同版已完成时只检查新交付和最新运行。用 CodeGraph 的 explore、impact 及实际调用核对了传感器、报告、读取服务、路由、页面和测试。沿用原有 DG 报告及两个 GET，不改变业务分层、主采集、生产检查、通知筛选或跨工程运行时依赖。

**证据与差异。** [隔离测试](../../orchestrator/tests/test_daily_data_audit_dc_member.py)以 12 月 14 日和前一开市日 11 日为例，在临时 Dagster 实例登记模拟上游，使用原成分检查和真实文件版本，下载传输使用替身。实际运行首版汇总、评估传感器、执行独立复查和单栏汇总。4 个疑似板块及 1 个额外对照只核对一次。单栏前后除生成时间和本栏外整份报告相同，通知候选不变。单独替换前一开市日成分能产生新版请求，同文件重评只刷新观察时间。股票复权因子与板块确认分支分别替代相应栏目的独立计算，经过真实的公共合并步骤。另验证分钟行刷新、缺交付、读取失败、错误绑定、取消、失败、无输出、同版运行中、旧日报覆盖和刷新参数冲突。

**实测成本。** 临时 SQLite 实例、一个业务日、前一开市日及 6 个交付分区，共 11 个检查项。在独立验收脚本中记录本功能的 SQL 执行和函数耗时。以下只计新增判断与合并代码，不包含原传感器、排队、原日报计算、外部网络或另行查询待提交的同键汇总。变更查询和运行读取都未打开数据文件或发起下载。

| 观测步骤 | 查询次数 | 耗时（毫秒） |
|---|---:|---:|
| 首次决定派发 | 两条交付查询、一次运行查询 | 12.133 |
| 单栏取证并合并完成结果 | 两条交付查询、一次运行查询、一次输出查询 | 13.083 |
| 两次无变化轮询 | 每次一条变更查询、一次运行查询 | 8.717、9.206 |
| 同版重评、仅前日换版 | 每次一条变更查询、两条交付查询、一次运行查询 | 18.463、19.556 |

两次无变化轮询均没有加载复查输出，未反序列化历史物化和检查记录。所测新增判断及合并内部单条 SQL 最长 0.953 毫秒。若需提交单独汇总，按 §16.6 另查一次相同运行键，最多一条记录。未触发超时。本轮耗时不作为正式环境承诺。

**接口和页面。** [公开字段](../../../src/biz/schemas/wealth/data_center/dc_member_review.py)只向日列表提供时间、结论和计数，仅标准层东方财富板块成分详情附带对照、板块摘要和有限样例。使用上面隔离实例实际生成的 179 行报告，以替身提供 DG GraphQL 传输及登录身份，经实际读取服务和 FastAPI 路由生成响应。列表与同一运行的详情共四次 DG 读取，5 个已核对板块、2 条成分差异，未返回内部版本或复查运行号。用这两份响应在隔离 Chromium 中打开构建后的数据审计页，翻到第三页查看标准层摘要、详情并展开逐板块结果。业务请求只有列表和带原汇总运行号的详情。1440 与 390 像素视口中复查区和弹窗均无横向溢出，无浏览器控制台错误。登录和市场页头数据由测试环境提供，未连接正式页面。

**验收中纠正。** 最初的单目标测试仓库缺少第二个作业所需的资源，新测试也误用了不存在的多目标属性。补齐隔离资源并通过实际目标列表及完整项目加载核对。临时前端第一次复制误排除了依赖中的构建文件，后续只排除项目自身构建并补齐原页头图片。各项以最后重跑结果为准。

**回归及待办。** 在 orchestrator 的项目虚拟环境执行 `python3 -B -m pytest`，覆盖 `tests/test_daily_data_audit_*.py`、传感器标签、运行键以及传感器运行合同和批量读取静态检查。该轮 359 项通过、1 项失败。完整项目定义加载、两项目标、标签、默认状态、600 秒间隔及旧的单目标零点计划通过。项目全仓 Ruff 致命错误和改动文件默认规则检查通过。仓库根的 `tests/web/test_wealth_data_audit_api.py` 20 项通过。在临时 Wealth 副本执行 `npm run typecheck`、`npm run test -- --maxWorkers=4` 和 `npm run build`，197 个测试文件共 1,829 项通过。构建成功，Vite 提示存在较大分块。

[原传感器静态检查](../../orchestrator/tests/test_run_contract_static_gates.py)另有两项既有问题。检查文件、扫描目录和标签定义与提交 `424abdd8d` 一致，本轮未修改。

- 上述回归的 `test_sensor_files_use_run_contract_helpers` 对[每日涨跌停名单](../../orchestrator/src/orchestrator/defs/sensors/limit_list_d_sensor.py)报 5 处。核对代码可见两处游标确实使用本地 JSON 序列化，并导入 json。另两处分别是查找既有运行的过滤标签和通过公共函数生成后赋给变量的运行键，不能据静态提示认定它们绕过了公共构造函数。
- 单独运行的 `test_sensor_definitions_use_registered_definition_tags` 要求登记[连板天梯传感器](../../orchestrator/src/orchestrator/defs/sensors/stock_limit_streak.py)，却只遍历文件名以 `_sensor.py` 结尾的文件，漏扫 `stock_limit_streak.py`。该检查同样不扫描本次日报的 jobs.py，本次以完整定义加载和实际双目标断言另行核对。两项保留至治理阶段处理。

**尚未验收。** 未设正式切换日期，未写正式湖、操作正式实例、重载或部署 Web。次日真实发布的版本绑定、首次派发与正式日报展示仍待正式验收。三个交易日的真实回源结论来自[板块低层设计 §16.11](dagster-dc-board-data-onboarding-low-level-design.md#dc-member-review-live-result)，未再使用凭据。

<a id="major-index-reuse-lld"></a>

## 25. 主要指数原始分钟线复用后的日报（2026-12-19）

### 25.1 证据与改动

12 月 18 日首版核对样本 `6e0e735a-cbce-47db-b60a-29efb06e9a9d` 的 1、5、15 分钟原始行情均齐备。补数后日报 `359d3323-8f8c-4fb4-83bc-c0acdfeed8c1` 中三项为 `updated / pending`，原因 `version_mismatch`。本次物化 9099812、9099820、9099808 及其检查指向同一批合格文件，原物化 9094752、9094759、9094748 的回执摘要与正式文件一致。30、60 分钟新下载，两份均齐备。不能从 `updated` 或作业成功推导齐备。

- `evidence.py` 已按分区找出最近适用物化及绑定检查，沿用其范围。汇总 `jobs.py` 仅为此次选中且复用的主要指数原始行情调用[分钟线 LLD 第 37 节](dagster-major-index-mins-data-onboarding-low-level-design.md#raw-mins-reuse-lld)的验证。相同规则也适用于原物化未记录源版本的 12 月 18 日三份文件。核实结果仅交给本次汇总，不修改旧事件。保持传感器、正常新发布和其他频率的数据读取不变。
- `summary.py` 的 `_published_version` 与 `_reuse` 过去只接纳直接发布。复用只用上述核实的原数据源版本，继续要求本次检查属于本次物化和运行，文件路径、范围指纹及三处行数一致，原检查通过。缺少证明、检查失败或错绑继续待确认。更新列仍取本次交付。保留日报 v1、数据中心按成功汇总编号读回、提醒订阅及下游规则，不回退旧版齐备结论。
- 热路径及页面不增加查询。汇总按第 37.2 节对 F 份复用文件各核一次摘要，仅限单日这五项，不查询其他日期或读取行情行。F 为零时新增查询、读取均为零。无新配置、版本表或写湖动作。失败后重做同一范围，旧日报保留。仅证据不可确认时对应条目待确认。

### 25.2 验收与执行顺序

1. 先证明旧实现丢失版本、日报退回待确认，再在临时实例运行真实 Raw 作业及其检查，验证复用前后源版本、当前检查与物化一致，覆盖缺证据、错绑、同样行数但内容不同和正常下载。隔离验证首次汇总及按资产刷新，未选中行不变。用 12 月 18 日的已有正式记录、发布回执及文件只读核对，区别于新日报正式发布。
2. 管理员重载后核对正式代码，按正式执行授权从 `lake_console/orchestrator`、`DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home` 提交已有 `daily_data_audit_summary_job`，业务日 `2026-12-18`，`changed_asset_keys` 只列 `raw_major_index_mins_1m`、`raw_major_index_mins_5m`、`raw_major_index_mins_15m`。执行前核实当时最新日报、所涉输入和有无在途，避免重复提交。只追加日报运行与输出，沿用原入口对复查栏目和汇总数的处理，不触发行情作业、重跑检查、启停自动化或改写旧结果。
3. 成功后比对五档均已更新且齐备，三档源版本等于首次交付，检查仍指向最新物化，另外两档及无关主行没有改变。读回同日新增一份成功报告及原报告，不扫历史。失败先核实运行与输出，再决定是否按上述范围续办。

<a id="major-index-reuse-acceptance"></a>

### 25.3 隔离与只读验收（2026-12-19）

修复前两种复用用例均复现三行退回待确认。修复后在临时 DG 运行真实发布、质量检查、第一次汇总和增量汇总。外部行情请求用固定样本替代，交易日历和汇总目标限定为测试范围。新旧两种复用记录均能正确识别原版本。缺回执、回执损坏、日期、频率、名单范围或版本不一致、文件同行数换内容，均无法继承。检查失败、错运行、错文件、错范围、行数不符也均不能判齐备。检查反例最初漏传检查事件时间，现保留实际事件并只替换错误字段。其他频率未选中时保留原行。

- 主要指数分钟线发布、传感器、源探测与日报选定回归合计 71 项通过，耗时 83.20 秒，314 条警告。专用启动器资产治理 12 项及 615 个子测试通过。全目录 Ruff 致命错误规则及本次 5 个 Python 文件默认规则通过。
- 运行合同静态检查按专用启动器执行，第七批仍在 `bootstrap/stk_limit_history_cli.py:70` 因直接连接 DuckDB 停止。与[此前记录](dagster-major-index-mins-data-onboarding-low-level-design.md#major-mins-retry-results)一致，未改涨跌停模块，未绕过启动器。未执行的后续批次不计通过。
- 只读取第 25.1 节对应的 8 条正式物化及关联检查，用已读记录在内存复算。三份文件与回执及原版本一致。按 1、5、15、30、60 分钟的顺序，实际行数为 2,410、490、170、90、50。三条复用记录由待确认变为齐备，另两条仍齐备。该次 1、5、15 分钟核对分别耗时 0.565、0.379、6.753 毫秒，含读取回执和文件，不含数据库查询及任务调度。只读结果不改变正式日报。

### 25.4 正式刷新范围和操作

开发前正式 DG 的重载时间为北京时间 2026-12-19 17:37:54，早于本次改动。执行前确认管理员已重载且工作区 `orchestrator` 已加载，校对最新成功日报与在途运行。只读预查的 12 月 18 日日报共 179 项，与当天有效清单完全一致。三项均待确认，按当前配置展开依赖后仍为三项。若已恢复则无需重复提交。

在 `/Users/congming/github/goldenshare/lake_console/orchestrator` 通过已运行的本机 DG 提交一份增量日报。服务目标 `DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`。只读当天已有报告、交易日历、所选三项对应的物化、运行、检查、回执和正式文件，沿用原日报对股票复权因子和东方财富板块成分复查栏的取证。只追加日报运行、业务日期标签与输出事件。数据中心将读取最新的成功日报，汇总数、生成时间和复查栏随原入口更新。失败或响应丢失时先按业务日期核对在途和成功记录，保留原报告。确认无成功或在途运行后再按同范围处理。不得直接更新历史事件。

```bash
curl --silent --show-error --fail --max-time 30 -H 'Content-Type: application/json' --data-binary '{"query":"mutation RefreshMajorIndexReport($p: ExecutionParams!) { launchRun(executionParams: $p) { __typename ... on LaunchRunSuccess { run { runId status } } ... on PythonError { message } ... on RunConfigValidationInvalid { errors { message } } } }","variables":{"p":{"selector":{"repositoryLocationName":"orchestrator","repositoryName":"__repository__","jobName":"daily_data_audit_summary_job"},"runConfigData":{"ops":{"generate_data_audit_summary":{"config":{"business_date":"2026-12-18","changed_asset_keys":["raw_major_index_mins_1m","raw_major_index_mins_5m","raw_major_index_mins_15m"]}}}},"executionMetadata":{"tags":[{"key":"audit/business_date","value":"2026-12-18"}]}}}}' http://127.0.0.1:3000/graphql
```

<a id="major-index-reuse-result"></a>

### 25.5 正式日报刷新与验收（2026-12-19）

北京时间 21:24:31，正式 DG 已加载本次修复（代码提交 `890b04d04`）。确认第 25.1 节的三份正式文件、回执及最新检查仍然匹配，没有相关在途任务。按第 25.4 节仅提交一次，[新日报](http://127.0.0.1:3000/runs/11c98df4-2582-4338-bc40-71437fb584e3)于 21:26:45 成功。[原日报](http://127.0.0.1:3000/runs/359d3323-8f8c-4fb4-83bc-c0acdfeed8c1)仍可读，内容未变。该命令已执行，无需重放。

| 主要指数原始分钟线 | 行数 | 本次物化编号 | 对应检查编号 | 刷新前 → 刷新后 |
| --- | ---: | ---: | ---: | --- |
| 1 分钟 | 2,410 | 9099812 | 2155932 | 待确认 → 齐备 |
| 5 分钟 | 490 | 9099820 | 2155934 | 待确认 → 齐备 |
| 15 分钟 | 170 | 9099808 | 2155931 | 待确认 → 齐备 |
| 30 分钟 | 90 | 9099816 | 2155933 | 齐备 → 齐备 |
| 60 分钟 | 50 | 9099824 | 2155935 | 齐备 → 齐备 |

三项恢复的版本与首次交付日报中的完整版本记录相同，检查指向复用时的物化。按资产键比对 179 项，只有这三行变化，其余 176 行逐字段一致，所有行的更新状态及检查时间保持原值。两份复查栏仅观察时间变化。三份行情文件的 SHA-256、大小和修改时间均未变，本次日报运行没有物化或检查执行事件。

按数据中心 `DataAuditReader.read` 的查询条件及事件读取范围从 DG 读回同一份日报。齐备从 142 项增至 145 项，待确认从 22 项降至 19 项，有缺口仍为 0 项，不适用仍为 15 项。此次验证覆盖历史复用记录的正式日报读取。新运行写入复用元数据已在隔离环境验证，留待下次实际复用时观察。

<a id="dc-concept-map-lld"></a>

## 26. 东方财富概念、风格与特殊板块映射的日报核验（2026-12-20）

### 26.1 目标与依据

按[方案第 16 节](dagster-daily-data-audit-wealth-data-center-plan-v1.md#dc-concept-map-plan)恢复快照发布证据，指出当日目录中还未分类的代码。正式 [12 月 18 日日报](http://127.0.0.1:3000/runs/11c98df4-2582-4338-bc40-71437fb584e3)中该项显示日更、无法确认、待系统核验，证据为空。目录登记为 `FULL_FILE_SILVER_DC_CONCEPT_CLASSIFICATION`，只通过已批准版本手动发布。原 `registry.py` 没有把它列为固定快照，`evidence.py` 取证和增量发现都略过该无分区项。单独补登记也不能判定当日目录覆盖。

| 只读依据 | 可以确认的事实 |
|---|---|
| [v2 发布](http://127.0.0.1:3000/runs/ccf11ed3-72b4-4a28-8850-ad29d839eec1)及[v3 发布](http://127.0.0.1:3000/runs/401eda0d-9242-42c9-8f8a-b6a401214118) | 12 月 12 日的物化 8663567 和检查 1940814 对应 v2，567 行。12 月 19 日的物化 9101681 和检查 2156072 对应 v3，576 行。两次检查通过且指向各自物化。v3 回执的前序文件摘要和身份与 v2 发布一致。v3 参考日为 17 日，不能据此倒推当时已经发布。 |
| [18 日板块目录](http://127.0.0.1:3000/runs/92ffbb95-ce95-46d7-a875-d346460ff6a7) | 物化 9097440、检查 2155828。取正式当日分区中来源类型为概念板块的代码与名称，576 对的摘要与 v3 参考名单相同。去掉[分类方案第 6 节](dagster-dc-concept-classification-plan-v1.md#concept-v3)新增的 4 个风格、5 个特殊代码后，567 对摘要与 v2 一致。原检查已保存代码、名称、类别及对应文件版本。 |

CodeGraph 的 explore、callers、callees、impact 和当前代码核对覆盖汇总、板块专项刷新、增量发现、提醒、数据中心读取、页面及测试。沿用 [Dagster 检查结果及元数据](https://dagster.io/docs/api/dagster/asset-checks)，以实际生产者 `dc_concept_classification_checks.py`、`dc_board_silver_checks.py` 和绑定的检查记录为准。

### 26.2 实现与边界

1. `registry.py` 仅将该项加入固定快照。按上海业务日选观察时刻已发布且早于次日零点的最后一次物化，汇总与 `find_audit_changes` 使用相同边界。历史日期禁止读取当前映射 Parquet 代替当时版本。检查沿用原有目标事件号、运行号和观察时刻绑定，不跳过失败去找较早的通过记录。
2. `summary.py` 与 `board_summary.py` 取映射的 `target_file_sha256` 为产出版本，核对本次检查、批准版本、分类内容摘要、文件摘要和行数。只读该版批准的 Git 分类 CSV，由原 `load_classification_seed` 验证。v2 沿用 v1 的分类，行业标签另有版本，此处无需加载标签或成员明细。
3. 使用同日 `silver_dc_index_core_check` 的 `board_classification_codes`，要求通过且与本次目录发布和文件版本相符，转换对账通过。按来源类型过滤后以代码求差。写入现有版本引用、检查依据、当日应有数、已覆盖数、未分类数和代码名称。无新增时齐备。有未分类代码时用 `pending / manual_review`，与已确认行情缺口区分。检查失败、未发布、版本无法对应、批准名单不可核实或当天目录证据不足均保留相应原因并待系统核验，不报人工差异。页面详情已有样本字段。现行提醒选择器会将明确的人工确认纳入候选，本次不发送提醒、不增加通知任务。
4. `jobs.py` 处理首次、按资产、板块标准集确认及迟到检查的刷新。单独刷新映射时只增读目录证据，保留目录原行。刷新目录时重算映射，其他无关刷新不读名单。保留旧报告和已发布行，使用原汇总计数。无新增配置、资产、检查、分区、任务、传感器或数据中心接口，不改审批、名单和行情文件。
5. 板块专项刷新沿用第 6.1 节原有的三项请求和更新列。只有请求包含东方财富板块分类 Silver 时额外核对映射。若映射行的内容及依据均未改变，沿用原行及观察时间。新发布或检查结论变化时才替换映射行。对其他行保持原范围。

### 26.3 成本、恢复和验收

- 汇总每次一个业务日。沿用批量取物化和检查各一次，整日汇总增加至多一条映射物化、一条绑定检查。仅重算映射时两项合计最多两条物化和两条检查。板块专项刷新已读取目录时增量仍为一项。每次计算只读一份批准分类 CSV，实测 v1 和 v2 共用 20,452 字节、567 行，v3 为 20,797 字节、576 行，按版本行数约束。内存与该版名单及当天目录长度相关，不读其他日期。缺少检查时可提前结束。新增 Lake、DuckDB、外部接口和候选文件读写为零。
- 增量传感器仅在原有批量事件索引查询范围内加入该快照和一项核心检查，不读 CSV、检查正文或行情文件。失败或中断时继续使用旧成功报告，按同一日和同一范围重算，每次重试与最终复算各再计一次上述成本。只追加原日报运行及结果。耗时以实际隔离测量为准。
- 先在隔离实例复现原误判，再验证当日已有版本、次日零点及以后发布不回溯、同日增量、正常改名和退出、同数换码、差异明细、错版或检查缺失、无关项保留、批读次数及提醒选择。用上述正式事件和检查只读复算，验证 576 项中 567 项已覆盖，9 项未分类。不要用模拟来源证明正式执行。正式 DG 重载、单项日报刷新和读回另按执行授权进行，不补行情、不重跑检查或修改历史事件。

<a id="dc-concept-map-acceptance"></a>

### 26.4 隔离验证与正式记录只读核对（2026-12-20）

修复前在隔离 DG 实例复现了「日更」。修复后按[原日报](http://127.0.0.1:3000/runs/11c98df4-2582-4338-bc40-71437fb584e3)的 179 行和第 26.1 节的三组物化及检查复算。只读取指定的正式事件，将副本放入临时 SQLite 实例。按北京时间 12 月 20 日 05:00 观察，读到了 12 日发布的 v2 及 18 日的目录检查。映射显示「快照」「无需更新」「待人工确认」。9 个当时未分类的代码如下，19 日发布的 v3 已包含这些代码。

| v3 已批准类别 | 18 日尚未分类的代码和名称 |
| --- | --- |
| 特殊板块 | BK1683.DC 近期解禁、BK1691.DC 近期复牌、BK1738.DC 疑似减持受限、BK1740.DC 久不分红、BK1741.DC 即将解禁 |
| 风格板块 | BK1768.DC 昨日龙虎榜、BK1769.DC 昨日资金前十、BK1770.DC 昨日成交前十、BK1771.DC 历史新低 |

- 用原日报的资产行替代上次报告查询，用隔离日历和临时目录运行单项汇总并读回。179 行中只有映射行变化，另外 178 行逐字段相同。保留 145 项齐备、0 项确认缺口、19 项待确认、15 项不适用。按数据中心页面规则，待系统核验由 19 变为 18，待人工确认由 0 变为 1。按现有提醒程序校验通过，资产提醒候选从空集合变为映射一项。只核对提醒文字，未发送。未据此判断正式复查栏内容或页面已更新。
- 单独测量映射与目录两项的隔离取证加汇总，最后一次为 9.84 毫秒，含两次批量查询和一份分类 CSV 读取。增量发现一次索引查询，没有读取 CSV，也没有把次日发布列为 18 日变化。上述耗时不含复制正式记录、任务调度或整份日报生成。
- [日报证据测试](../../orchestrator/tests/test_daily_data_audit_evidence.py)覆盖次日零点、同日换版、改名及退出、同数换码、检查失败及缺失、名单不可读、版本不一致、专项读取范围与无关行保留。板块专项第一次实现曾改变内容未变的映射行观察时间，保留原断言并修正实现。行数反例按检查生产者改用整数，分别固定事件时间和汇总观察时间。加上板块目录、提醒及原有相关回归，37 项通过，耗时 26.53 秒，62 条警告。全目录 Ruff 严重错误规则及 6 个改动文件默认检查通过。

<a id="dc-concept-map-refresh"></a>

### 26.5 正式日报单项刷新范围（已执行，结果见第 26.6 节）

开发前本机 DG 代码位置的重载时间为北京时间 2026-12-19 21:24:31，早于本次修改。管理员重载后先只读核实代码位置、最新成功日报、适用证据及在途运行。若已按第 26.4 节显示，无需重提。已有日报的旧行不会因修改登记自动更新，以下操作只用于补上该行的历史判断。

获准后在 `/Users/congming/github/goldenshare/lake_console/orchestrator` 向本机服务提交一次，目标为 `DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`。读取原报告、交易日历、当日适用映射与板块目录的物化、绑定检查和对应版本的批准 CSV。股票复权因子及板块成分复查栏仍按现有汇总入口取证。仅追加一次日报运行、业务日标签和输出事件，不修改旧报告、行情、分类或检查。数据中心会读取新报告，既有通知程序可能对这一条历史待人工确认发出提醒。本次操作不单独调用通知程序。

```bash
curl --silent --show-error --fail --max-time 30 -H 'Content-Type: application/json' --data-binary '{"query":"mutation RefreshConceptMappingReport($p: ExecutionParams!) { launchRun(executionParams: $p) { __typename ... on LaunchRunSuccess { run { runId status } } ... on PythonError { message } ... on RunConfigValidationInvalid { errors { message } } } }","variables":{"p":{"selector":{"repositoryLocationName":"orchestrator","repositoryName":"__repository__","jobName":"daily_data_audit_summary_job"},"runConfigData":{"ops":{"generate_data_audit_summary":{"config":{"business_date":"2026-12-18","changed_asset_keys":["silver_dc_concept_classification"]}}}},"executionMetadata":{"tags":[{"key":"audit/business_date","value":"2026-12-18"}]}}}}' http://127.0.0.1:3000/graphql
```

失败或提交响应不明时先查同日运行。原成功日报仍可读，确认没有同范围在途或已成功的刷新后才按原范围续办。成功后对照第 26.4 节核实版本、九个代码、计数及其他资产行，并另行核对原有复查栏。当日若已有其他刷新，以提交前最后成功版本作比较。

<a id="dc-concept-map-result"></a>

### 26.6 正式日报刷新与验收（2026-12-20）

北京时间 05:57:05 本机 DG 重载，晚于本次代码修改（提交 `0c8b9401a`）。确认工作区已加载，第 26.1 节的 v2 发布、目录物化及两项检查仍然匹配，相关任务没有在途运行。按第 26.5 节授权范围仅提交一次。[新日报](http://127.0.0.1:3000/runs/64d7ee14-b135-4ad5-8a40-d6cbceeff28e)于 05:58:28 成功，只产生一个汇总输出，未物化业务资产或执行检查。无需重放该命令。

1. **正式基准。** 第 26.4 节选用的报告之后，12 月 19 日 23:45 和 23:55 的两次自动刷新已将东方财富板块资金流向 Raw 改为齐备。实际以[提交前最新日报](http://127.0.0.1:3000/runs/a0804b2e-845d-4cb4-80d5-e6425aecc7b9)作比较。刷新前后原报告内容摘要一致。
2. **映射与影响范围。** 新旧日报均含 179 个不同资产。仅 `silver_dc_concept_classification` 变化。由日更、无法确认、待系统核验改为快照、无需更新、待人工确认。正式读回的发布编号 8663567、检查编号 1940814 和 2155828 与第 26.1 节一致。v2 覆盖 567／576 个代码，未分类的 9 个代码和名称与第 26.4 节一致。次日 v3 未改变历史判断。其他 178 行逐字段相同，股票复权因子及东方财富板块成分复查栏仅观察时间变化。
3. **展示与提醒。** 齐备 146 项、确认缺口 0 项、不适用 15 项。18 项待确认中，按页面规则，待系统核验从 18 变为 17，待人工确认从 0 变为 1。数据中心 `DataAuditReader.read` 从 DG 读回最新成功运行，状态为 `ready`，版本、计数和 9 个代码均通过核对。未登录的页面接口返回 401，Chrome 打开[映射详情](http://127.0.0.1:8000/wealth/data-center/data-audit?date=2026-12-18&view=asset&asset_key=silver_dc_concept_classification)时跳转到登录页，未核实登录后页面。本次没有单独发送通知，未核实独立通知程序是否投递。

本次仅验收映射这一项。其余待系统核验项沿用旧报告，不能据此认定对应行情缺失。

<a id="dc-board-dependent-lld"></a>

## 27. 东方财富板块下游齐备判断与标准集版本（2026-12-20）

### 27.1 目标与依据

按[方案第 17 节](dagster-daily-data-audit-wealth-data-center-plan-v1.md#dc-board-dependent-plan)，让同日同版的上游和下游结论一致。第 6.1 节规定的三个直接核验对象和传感器请求不变，本节补充汇总内部依赖的计算。第 26 节的映射独立核对继续生效。

- [首份日报](http://127.0.0.1:3000/runs/c9137773-f5a1-4cb0-9e56-80f7514fc04c)生成时尚无 12 月 18 日标准集。[确认任务](http://127.0.0.1:3000/runs/f35c023b-7c47-4f74-a3d5-cfb9f7272703)于 19 日 00:38:34 成功。[02:08 专项刷新](http://127.0.0.1:3000/runs/62a0fa27-71ae-4f9c-9153-fdb59fb8ce2c)已确认两层板块分类，但 `_refresh_board_summary` 在普通依赖计算前返回，行情 Raw、Silver 和技术指标 Gold 仍待核验。[02:18 无关刷新](http://127.0.0.1:3000/runs/ffaa393a-1ae7-45ff-89d2-c4ea27afbb70)经 `make_summary` 重建报告，遗漏顶层 `board_standard_version`，行内确认记录仍存在。该字段用于识别已处理的标准集及选择后续检查。
- [23:45 专项刷新](http://127.0.0.1:3000/runs/3e1e8a1e-094e-4c45-a184-4456afdeed9f)只更新了东方财富板块资金流向 Raw。[23:55 普通刷新](http://127.0.0.1:3000/runs/a0804b2e-845d-4cb4-80d5-e6425aecc7b9)已选择两层，仍先在 `_row` 中判 Silver，再按标准集判 Raw，Silver 留在待核验。使用这两次真实报告及对应检查复算，复现了两行的全部字段。
- 正式只读依据为 12 月 18 日板块分类 Raw、Silver 检查 2155824、2155828，板块行情 Raw、Silver 检查 2155827、2155830，板块日线技术指标 Gold 检查 2155832，板块资金流向 Raw、Silver 检查 2156117、2155843。全部绑定各自最新当日物化。七个交易日分区分别有 1,102 行，文件内日期均正确，代码集合相同。行情检查与对应层分类文件版本一致，行情 Silver 和技术指标 Gold 指向实际输入事件，资金流向的两层文件摘要和来源摘要匹配。以上只证明该日的输入依据，生产继续使用逐项版本及检查规则。

CodeGraph 的 explore、callers、callees、impact 与直接引用核对覆盖日报汇总作业、增量发现、板块专项入口、依赖判断、数据中心读取与提醒。图索引未找到板块汇总函数的调用方，已根据 `jobs.py` 两处真实调用核对。沿用[已有检查及元数据](https://dagster.io/docs/api/dagster/asset-checks)，不改变数据合同、任务入口、配置、通知和页面。

### 27.2 实现与限制

1. `jobs.py` 仍以现有审核记录、同日原生发布与检查为准。保留确认版本、复核版本和生效清单检查。专项按日报中已更新且仍生效的下游扩展取证，沿用 `expand_dependent_changes` 及 `dependent_read_keys`，补上板块资金流向 Raw 对 Silver 的依赖。只查实际要核验的资产及必要输入。普通刷新遇到已确认标准集的分类 Raw 变化时也按原规则联动三项，并把受影响的下游纳入本次计算。若旧版本已撤下，普通增量重新收到分类 Raw 检查时，仍联动已发布的分类 Silver、资金流向 Raw 及其下游。否则普通增量可能先写回恢复的版本，后到的专项发现已处理而跳过。隔离复现的结果是只有分类 Raw 和行情 Raw 恢复，另外五项仍待核验。此分支同样最多取八项，不增加查询轮次。
2. `board_summary.py` 复用同一套分类和资金流向 Raw 核验，先得到本次直接受影响的板块行。首版与普通增量在 `summary.py` 据此生成 Silver，沿用 `_moneyflow_source` 的同次标准化检查及来源摘要匹配。仅刷新 Silver 时使用保留的 Raw 行。后到的资金流向 Raw 检查允许独立运行，仍须指向实际物化及同版标准集。原有其他六类资金流向逻辑不变。
3. 专项刷新重建受影响的下游核验依据，避免旧的齐备状态阻止重新计算。使用已有 `apply_dependent_evidence` 按板块分类 Raw → 板块行情 Raw、两层相应输入 → 板块行情 Silver → 板块日线技术指标 Gold 的顺序核对。沿用同版分类文件、实际输入事件、通过检查及上游已齐备条件。缺失、失败或换版时不继承原结论。没有下游需要刷新时不触发全表重算。保留专项原更新列及观察时间，映射仍按第 26 节。复制要修改的行，不改上次成功报告，按最终结果计数。
4. 普通增量沿用上一份同日报告已有的 `board_standard_version`。当次重核分类 Raw 则以实际可用标准集为准，失效时清空，不从行内信息猜回缺失版本。旧报告缺字段时通过既有标准集确认刷新重建。其他专项沿用复制报告的行为。

### 27.3 开销、失败与验收

- 不新增传感器查询、源请求、行情读写、资产检查或任务。仍按一个业务日合批读取物化及检查，各至多一次。三项全部重核时，原三项与概念分类映射共四项，加板块行情两层、板块日线技术指标及板块资金流向 Silver 四项，最多八项。每项最多一条发布和一条对应检查。只刷新资金流向 Raw 时含分类 Raw、资金流向两层，最多三项。映射至多读一份批准 CSV，沿用第 26.3 节。现有日历、标准集、复查栏成本不变。内存限于当日原报告和本批证据。
- 异常、中断或版本冲突时保留上一份成功报告。核实最新成功与在途记录后按原范围再算。每次重试及最后复算各计一轮上述取证和汇总，读回按一个运行的一份输出核对。耗时以隔离实测记录，不预设秒数。
- 在隔离实例先复现旧版失败。验证首版、普通增量、确认后专项与检查晚到，分别覆盖未确认、通过、失败、换版、恢复、无关刷新和缺证据。核对更新列、观察时间、未选行、汇总、标准集版本及读取范围。用 12 月 18 日的七组既有记录和标准集副本复算，对照第 26.6 节正式基准。若没有其他变化，四项由待系统核验转齐备，齐备 146＋4＝150，待系统核验 17－4＝13，待人工确认 1、确认缺口 0、不适用 15。正式重载及单日刷新待另行授权，不借开发验收运行正式任务。

<a id="dc-board-dependent-acceptance"></a>

### 27.4 隔离验收与正式记录只读核对（2026-12-20）

- [板块下游回归测试](../../orchestrator/tests/test_daily_data_audit_board_dependents.py)在修改前分别复现了分类确认后行情两层及日线技术指标仍待核验、无关刷新丢失版本、首份报告资金流向 Silver 仍待核验。另一次先失败后恢复的测试发现，普通增量先处理恢复时，原先依赖旧版本存在的条件漏掉了五项，按第 27.2 节修正后通过。覆盖首版、普通增量、专项、只到资金流向检查、只刷新资金流向 Silver、分类换版、来源摘要不符、缺少实际输入事件和失败后恢复。使用隔离实例发布和检查，模拟交易日历、临时湖及限定的生效清单。原生确认、独立检查、日报及读回都在隔离实例执行。
- 本次选择板块下游、日报证据、板块分类、提醒候选相关测试，45 项通过，用时 33.15 秒。项目致命错误检查及五个变动 Python 文件的默认 Ruff 检查通过。
- 只读取得[第 26.6 节日报](http://127.0.0.1:3000/runs/64d7ee14-b135-4ad5-8a40-d6cbceeff28e)、第 27.1 节七组发布与检查、概念分类映射 v2 和 v3 的两组发布与检查及当日标准集。核对标准集与日报行内存档一致。将这九组记录放入临时 SQLite 实例，用副本提供原日报、当日及前一交易日标准集和参照日期，日历只提供这两个开市日。其余沿用现有原生证据查询、分类比较、汇总作业及输出读回。复算没有使用正式实例运行作业，没有重跑业务数据或访问源接口。
- **结果。** 专项刷新后 179 行中，仅东方财富板块行情 Raw 和 Silver、东方财富板块日线技术指标 Gold、东方财富板块资金流向 Silver 从待系统核验转为已确认齐备。其余 175 行逐字段相同，全部行的更新列和观察时间相同。日报顶层恢复当日标准集版本，齐备 150 项，确认缺口 0 项，待系统核验 13 项，待人工确认 1 项，不适用 15 项。原有东方财富概念、风格与特殊板块映射仍按 v2 判断，仍是唯一提醒候选。重复专项后全部 179 行相同。普通增量从原 179 行报告重算，首版只选这八项，两次的八项版本与齐备证据均与专项相同。
- **开销。** 上述四次各合批取八项，证据查询各两次，读取批准 CSV 各一次。专项、重复专项、普通增量、八项首版的隔离作业分别耗时 180.54、145.79、144.76、153.47 毫秒，分别读回一次输出，耗时 15.50、69.76、15.95、9.65 毫秒。均为同一轮隔离实测，不能据此推定正式耗时。没有验收正式复查栏、登录后页面或通知投递。

<a id="dc-board-dependent-refresh"></a>

### 27.5 正式单日刷新与验收范围（已执行，结果见第 27.6 节）

第 26.6 节正式日报仍保存修正前的四项结论。管理员重载代码位置并批准单日刷新后，先只读确认新代码已加载、当日标准集和第 27.1 节的发布与检查仍适用，核对最新成功日报和在途运行。若已符合第 27.4 节，无需提交。若标准集已变，先按实际版本重新核实，不能套用以下命令。

工作目录为 `/Users/congming/github/goldenshare/lake_console/orchestrator`，目标本机服务使用 `DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`。只对 2026-12-18 使用已确认的标准集提交一次现有日报汇总。只读当日旧报告、日历、适用的标准集和参照、八项资产的发布与检查及适用的映射 CSV。股票复权因子及东方财富板块成分复查栏沿用汇总入口原有读取。只追加本次日报运行、业务日标签和输出事件。数据中心会读到新版本，既有通知程序仍可处理提醒候选。不改业务数据、分类、标准集、原报告或传感器，不运行资产、检查或通知程序。

```bash
curl --silent --show-error --fail --max-time 30 -H 'Content-Type: application/json' --data-binary '{"query":"mutation RefreshBoardDependents($p: ExecutionParams!) { launchRun(executionParams: $p) { __typename ... on LaunchRunSuccess { run { runId status } } ... on PythonError { message } ... on RunConfigValidationInvalid { errors { message } } } }","variables":{"p":{"selector":{"repositoryLocationName":"orchestrator","repositoryName":"__repository__","jobName":"daily_data_audit_summary_job"},"runConfigData":{"ops":{"generate_data_audit_summary":{"config":{"business_date":"2026-12-18","changed_asset_keys":["raw_tushare_dc_index","silver_dc_index","raw_tushare_moneyflow_ind_dc"],"board_confirmation_run_id":"f35c023b-7c47-4f74-a3d5-cfb9f7272703"}}}},"executionMetadata":{"tags":[{"key":"audit/business_date","value":"2026-12-18"}]}}}}' http://127.0.0.1:3000/graphql
```

失败、中断或提交响应不明时先核对运行和成功输出。原成功日报仍保留，确认无在途、无已成功的同范围刷新后再按本节续办。成功后以刷新前最新日报为基准，核对四项、标准集版本、其余行、汇总计数和两处复查栏，读回数据中心所选版本。若期间另有数据变化，逐项解释与第 27.4 节的差异。

<a id="dc-board-dependent-result"></a>

### 27.6 正式日报刷新与验收（2026-12-20）

北京时间 06:29:23，本机 DG 已重载本次代码（提交 `6b14a316a`）。12 月 18 日仍采用[原标准集](http://127.0.0.1:3000/runs/f35c023b-7c47-4f74-a3d5-cfb9f7272703)。八项适用发布与对应检查均与第 27.4 节一致，未发现相关在途运行。按第 27.5 节仅提交一次，[新日报](http://127.0.0.1:3000/runs/d1c12ec5-96db-4084-bdeb-249d4759219c)于 06:30:42 成功。只有一份汇总输出，未产生业务资产物化或检查事件。无需重放命令。

- 对照[刷新前日报](http://127.0.0.1:3000/runs/64d7ee14-b135-4ad5-8a40-d6cbceeff28e)，东方财富板块行情 Raw、Silver，东方财富板块日线技术指标 Gold 和东方财富板块资金流向 Silver 由待系统核验转为齐备，分别对应检查 2155827、2155830、2155832、2155843。日报顶层标准集版本恢复为上述确认运行编号。其余 175 行逐字段相同，全部 179 行更新列、观察时间及排列顺序不变。股票复权因子和东方财富板块成分复查栏仅观察时间变化，原日报内容摘要未变。
- 数据中心 `DataAuditReader.read` 通过本机 DG 读回的最新成功版本是本次运行，状态为 `ready`。按 `DataAuditPage.tsx` 的判定，齐备由 146 增至 150，待系统核验由 17 降至 13，待人工确认 1 项、确认缺口 0 项、不适用 15 项。原概念分类映射仍采用 v2。未验证登录后浏览器页面和通知投递。
- 更新列为已更新 162 项、无需更新 15 项、未到期 2 项。13 项待系统核验中 11 项已更新，融资融券交易明细及汇总两项的截止时间为 12 月 21 日 09:30。本次仅验收第 27 节约定的四项及关联字段，其余待核验项目需按各自业务口径另查。

<a id="news-daily-coverage"></a>
## 28. 新闻日交付的版本、来源与回看范围（2026-12-20）

### 28.1 判定依据与实现

**目标和实证。** 按[日报方案](dagster-daily-data-audit-wealth-data-center-plan-v1.md#news-daily-coverage)统一处理首版和增量日报。12 月 18 日原日报 [b1ac0600](http://127.0.0.1:3000/runs/b1ac0600-8215-45ec-a90c-17922f7cfbf9) 的三行更新均已完成，齐备判为版本不匹配。以下为同日正式文件和原生事件的只读对照。所有行的业务日期均相符，行键各自唯一，文件摘要与原物化完全相同。

| 数据集 | 物化 | 原检查 | 摘要字段 | 实有行 | 当日依据 |
| --- | --- | --- | --- | ---: | --- |
| 新闻联播文字稿 | 9098070 | 2155852 | `cctv_file_sha256` | 16 | 原始 16 条，拒绝 0 条，已提交。检查通过但未绑定物化 |
| 新闻通讯 | 9099121 | 2155888 | `major_news_file_sha256` | 1,814 | 截至次日 04:30，九来源均完成，凤凰财经和第一财经各窗口均为零 |
| 新闻快讯 | 9098468 | 2155860 | `news_file_sha256` | 5,827 | 截至次日 00:30，九来源均完成 |

**调用和范围。** CodeGraph 的 explore 和 impact 结合源码检索核对生产入口、完成进度、检查、`load_partition_evidence`、`make_summary`、原有测试、日报 API 和提醒。三项仍各自写原日文件。正式数据只取原 Silver，现有工作区回执仅用于追溯采集过程。源字段按原接入 LLD 和本地文档 0154、0195、0143。未改变源接口、运行配置、页面字段、资产目录、独立文件检查、历史补录、调度、数据库、正式路径或分区。

1. `assets/cctv_news.py` 发出当日物化后，按本次运行读回一条当前资产、当前播出日的物化，用其事件编号、运行号和时间填写检查目标。无文件沿用失败检查。日报要求生产已提交、源行扣除拒绝后仍有有效稿件、日文件有记录、原检查已绑定并通过。不要求源行和合并去重后日文件等长。
2. `io/news_update.py` 和 `io/major_news_update.py` 在原锁内返回本次最后一次成功提交的 `origin`、`through` 以及处理的来源。只有全部来源的分页或拆窗完成并提交受影响文件，原循环才推进进度。无新增、已有文件、按天补跑和中断后续跑均沿用同一个成功进度。失效请求不发出证据。源集合取各自下载合同，不从文件中的非空来源推断。
3. `assets/news.py`、`assets/major_news.py` 在原物化复用同一次文件摘要，在对应的文件存在检查附加 `news_window`，含文件摘要、来源清单和连续采集起止。仅用已完成的边界，不使用计划时间、文件修改时间、当前时钟或后来推进的进度。沿用原检查名称、通过条件和阻断性。文件独立检查仍只访问目标路径，不能凭一次文件检查补出历史采集范围。
4. `daily_data_audit/summary.py` 按资产选专用摘要，复用 `evidence.py` 对同分区、同发布、同运行目标的检查绑定。两种滚动新闻的检查摘要、来源和采集起止都要核实。起点须覆盖当日零点，终点须达到次日零点加原合同的回看时长。新闻通讯回看 270 分钟，新闻快讯回看 30 分钟。这个时间判断仅决定全天齐备，不限制更新。来源允许零行，合法空日可齐备，新闻联播不套用空日规则。版本冲突、缺证、来源不全、回看未结束、未通过检查都不能报齐备。实际行数沿用当次记录，未记录或未约定的应有条数不猜测。
5. 首版和增量共用同一行判定，继续保留既有日报状态、版本和证据字段。已发布的旧物化可以识别版本。旧检查未绑定或缺少窗口时，明确显示待核实原因，不伪造历史证据。正式复核需单独授权。届时按原物化核对当天文件、原运行、进度起止、来源回执和交付摘要的连续性，仅对可证明的原发布补充精确绑定的同名检查记录，再按三项键增量刷新。不得重发物化、改写原事件或放松全局目标校验。

**开销、失败与重试。** 每次新闻联播有物化时增加一次本运行查询，最多一条。两种滚动新闻复用各自已有一次运行查询及逐日摘要，每个发布日在原检查中增加一份窗口证据，来源分别是合同中的 9 项。日报沿用原批量读取物化和检查的两次查询，无新增文件扫描、回执遍历、源请求或进度查询。中断沿用原进度和回执恢复，重新生成的证据仅对应恢复后实际完成的窗口，最后验收和重新验收同样每次只取目标日 3 份发布与相应检查。12 月 18 日按实际半小时调度，全天 48 个窗口，回看分别再覆盖 9 个和 1 个窗口，原只读核对为 57 × 9 = 513 份和 49 × 9 = 441 份来源回执，另有 57 和 49 份交付记录。该数字只用于当天复核，不作批量补跑或正常日更的固定窗口数。复用已有结果，必要时仅对该日复验。正式输入发生变化时先重新核对版本。无额外源请求。

**验收。** 旧代码复现三项摘要丢失、新闻联播漏绑、文件存在不足以证明齐备。隔离测试用实际生产者、临时实例和本机模拟响应，覆盖上述三项规则、缺少来源、合法空、错版、跨日边界、失效请求、失败续跑、日内变化和重新计算。核对与旧日回执相符的独立样本及真实只读汇总。未获授权不写正式事件，不跑正式检查、日报或采集任务。

### 28.2 12 月 18 日历史检查的演练与执行条件

先在隔离事件库使用旧版样本，验证原检查缺证时不能报齐备。在临时实例调用现有 `report_runless_asset_event` 追加同名检查，指定原发布编号、生产运行号、时间与分区，不重发物化。按 `load_evidence` 读回、`make_summary` 增量核算，验证只有证据齐全且完全对应原发布的行才能变化。真实数据仅作只读对照和内存推演，不把推演结果写入正式实例。

正式执行需在管理员另行授权并重载后，先预演核对上表三份原发布及文件、原运行成功、原检查结果、两种滚动新闻的当日各窗回执和逐次交付摘要。用 `occupied_runless_checks` 一次查询三个对应登记位置。新闻联播先补一条并读回，通过后再补其余两条并读回。最多追加 3 条检查，不产生新物化。中断从已写入且精确匹配的条目后继续，冲突或文件变动即停止，不覆盖、不删事件。误写需另审更正办法。复验复用未变的源证据，仅在需要时重核上述同日范围。最后按三项 `changed_asset_keys` 增量刷新一次，读回同日日报并核对其他行。刷新单独失败只重试刷新，已登记的检查不重复写。

<a id="news-daily-acceptance"></a>
### 28.3 隔离验收与正式记录只读核对（2026-12-20）

- 旧版的 24 个判定用例有 13 个失败。原生产链的隔离测试也复现了取不到绑定的新闻联播检查。按 Dagster 执行上下文文档和本机 1.13.26 的事件接口核对运行号、事件编号与时间。隔离实例使用统一编号的 SQLite 事件库，避免分库时同次发布的运行日志编号与资产索引编号不同。正式 PostgreSQL 的目标匹配规则未改。
- [日报新闻测试](../../orchestrator/tests/test_daily_data_audit_news.py)与三份新闻原接入测试合计 60 项通过。用临时文件和本机模拟响应跑三份资产、对应检查和日报作业。两种滚动新闻分别验证一次补跑和零点前后分两次运行。每种场景共 37 次模拟请求，新闻联播 1 次，另两份各 2 个窗口 × 9 个来源，日报没有追加请求。新闻联播两份重复稿件保留一行。零点时新闻通讯和新闻快讯已更新、待确认。无新增稿件的跨日回看结束后，两项均齐备。复用文件时本次未记录行数就保持未知，与明确记为零行的合规空日区分。
- 隔离实例对原发布追加检查后，变更查询检出三项，增量核算三项齐备，原发布编号均不变。另发相同内容而无新检查的新闻快讯后，只有该项恢复待确认。另有 12 项日报、提醒与静态回归通过。资产治理套件误用普通 pytest 和随后临时设置导入路径的两次启动均作废，按仓库专用隔离启动器重跑 8 + 4 = 12 项通过。合计 60 + 12 + 12 = 84 项，未重复计算子用例。Ruff 全项目致命错误及改动文件默认规则通过。
- 正式记录只读核对了三次成功运行和原文件摘要，三个同名无任务编号检查位置均空闲。新闻联播原检查事件 9098071 通过且路径正确，缺少发布编号。两份滚动新闻所有来源回执均在，无拒绝记录。新闻通讯的 57 份交付记录中有 56 份涉及当天，44 次提交、12 次复用。新闻快讯的 49 份均提交当天文件。两条摘要链均连续，末次摘要和行数与上表一致。对应原运行分别止于次日 04:30 和 00:30。
- 用原检查直接核算可识别三个文件版本，但均待确认。仅在内存中加入核对过的当日证据，三项均为已更新、齐备。若其余 176 行不变，齐备由 152 增至 155，待确认由 12 降至 9，确认缺口 0，不适用 15。此为推演。尚未重载本轮代码、写入正式检查或刷新日报，未验收正式页面或通知。

### 28.4 12 月 18 日正式补登与刷新范围（已执行，勿重放）

管理员已授权补登三条检查、刷新并验收。2026-12-20 18:55:45 本机 DG 的 `orchestrator` 位置已加载，晚于提交 `c479e7eab` 对应 Python 文件的最后修改时间。以[08:07 的成功日报](http://127.0.0.1:3000/runs/70926cb2-c58b-465b-85a5-1fc6321b49de)为当前对照。若有后续成功版本，先核对差异，以刷新前的最新成功日报为准。

工作目录 `/Users/congming/github/goldenshare/lake_console/orchestrator`，目标 `DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`，只使用本机原实例、现有三个检查名称和同一业务日。沿用第 28.2 节和本项目历史事件登记使用的 `AssetCheckEvaluation` 及 `report_runless_asset_event`。原历史入口要求整日历史发布，不能为已有检查只补采集证据，本次按已演练的方式直接追加检查。临时程序只服务这次授权，不注册入口，完成后删除。

- 只读预演批量取 3 份原发布和对应检查（两次索引查询），另查三个位置、原检查及历史失败统计。每次写前、读回均按同日三个目标批量重查，不翻查其他分区历史。复核三个生产运行、原文件摘要、日期、行键和第 28.1 节数量，新闻联播核对一次交付回执，滚动新闻核实 954 份来源和 106 份交付回执。按可证实的当日零点至各自回看结束时间登记。新闻通讯首窗失败要核实该窗全部来源是否已返回和是否含当天稿件。若采集或交付不全就停下。
- 正式写入上限为一次一条、再一次两条。按第 28.2 节复用预演结果，并重查原发布、原检查、文件摘要和占用情况。中断后先只读核对，已登记且完全匹配的项目跳过。正式文件写入 0 份。补登后原有刷新传感器可能识别到新检查。先查最新成功日报和在途运行，若已完成则复用，未完成且无在途时仅提交一次以下增量请求。正式汇总读取原报告、日历、三项发布和检查及原有的股票复权因子、东方财富板块成分复查信息。只新增日报运行及输出，现有通知程序仍可处理候选。未获响应先查运行，不盲重发。
- 正式验收核对三条新检查、原发布编号、三份摘要、实际行数和日报两列，对比其他 176 行、两处复查、板块标准集、汇总数和数据中心读取结果。仅在输入发生变化时重新核验受影响范围。禁止采集、写文件、补发物化、重跑资产、修改调度或删除原记录。

以下命令仅供追溯本轮执行，按阶段核准结果后依次执行，临时程序撤除后不可重放。

```bash
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home TMPDIR=/private/tmp/dg_1218_news.bbT1S5e8 .venv/bin/python3 -B /private/tmp/dg_1218_news.bbT1S5e8/preview.py
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home TMPDIR=/private/tmp/dg_1218_news.bbT1S5e8 .venv/bin/python3 -B /private/tmp/dg_1218_news.bbT1S5e8/register.py cctv
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home TMPDIR=/private/tmp/dg_1218_news.bbT1S5e8 .venv/bin/python3 -B /private/tmp/dg_1218_news.bbT1S5e8/verify.py cctv
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home TMPDIR=/private/tmp/dg_1218_news.bbT1S5e8 .venv/bin/python3 -B /private/tmp/dg_1218_news.bbT1S5e8/register.py rolling
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home TMPDIR=/private/tmp/dg_1218_news.bbT1S5e8 .venv/bin/python3 -B /private/tmp/dg_1218_news.bbT1S5e8/verify.py all
curl --silent --show-error --fail --max-time 30 -H 'Content-Type: application/json' --data-binary '{"query":"mutation RefreshNews($p: ExecutionParams!) { launchRun(executionParams: $p) { __typename ... on LaunchRunSuccess { run { runId status } } ... on PythonError { message } ... on RunConfigValidationInvalid { errors { message } } } }","variables":{"p":{"selector":{"repositoryLocationName":"orchestrator","repositoryName":"__repository__","jobName":"daily_data_audit_summary_job"},"runConfigData":{"ops":{"generate_data_audit_summary":{"config":{"business_date":"2026-12-18","changed_asset_keys":["silver_cctv_news","silver_major_news","silver_news"]}}}},"executionMetadata":{"tags":[{"key":"audit/business_date","value":"2026-12-18"}]}}}}' http://127.0.0.1:3000/graphql
```

<a id="news-daily-result"></a>
### 28.5 12 月 18 日正式补登和日报验收（2026-12-20）

只读预演确认三份正式文件的日期、键、行数和摘要符合第 28.1 节，三次原运行均成功。目标原检查均通过，三个追加位置原本空闲，缺发布 0 份，需补检查 3 条。新闻通讯在 12 月 18 日 00:30 的[首次运行](http://127.0.0.1:3000/runs/0a700342-a527-4dcf-b088-98e0d1cf5f46)中，九个来源都已响应，仅观察到 12 月 17 日稿件。检查 2155435 因尚无 18 日文件失败，原记录保留。其后 56 个窗口中 44 次提交、12 次复用。新闻快讯 49 个窗口均完成提交。两项逐窗核对了来源回执、日期和交付摘要，末次均与正式发布一致。

首次登记尝试遇到在途作业，在任何写入前退出。只读确认三处仍为空且 19 点例行新闻调度均已结束，随后先登记新闻联播文字稿并独立读回，再登记两项滚动新闻。再次以只读连接核对全部三条检查的分区、运行目标、原发布时间、原发布编号和采集证据。当天未新增物化，未重采或修改新闻文件。

| 数据集 | 原发布 | 追加检查 | 事件编号 | 实有行数 | 齐备依据 |
| --- | ---: | ---: | ---: | ---: | --- |
| 新闻联播文字稿 | 9098070 | 2156246 | 9104934 | 16 | 16 条有效稿件已提交，检查通过并绑定 |
| 新闻通讯 | 9099121 | 2156247 | 9104935 | 1,814 | 9 个来源，513 份回执，至次日 04:30 |
| 新闻快讯 | 9098468 | 2156248 | 9104936 | 5,827 | 9 个来源，441 份回执，至次日 00:30 |

北京时间 19:01:44 生成[正式日报](http://127.0.0.1:3000/runs/684b885e-c3f9-4e01-8e4f-8938f6c10c87)，本次只提交一次，运行成功且仅有一份汇总输出，无资产物化或检查事件。对照[刷新前日报](http://127.0.0.1:3000/runs/70926cb2-c58b-465b-85a5-1fc6321b49de)，三行仅版本、齐备结论及观察时间变化，其他 176 行逐字段不变。全部 179 行顺序和更新列不变，已更新 162、无需更新 15、未到期 2。板块标准集版本不变。股票复权因子与东方财富板块成分复查栏仅观察时间变化。

通过数据中心 `DataAuditReader.read` 读回的最新成功版本为本次运行，状态 `ready`，179 行及汇总与正式输出一致。按 `DataAuditPage.tsx` 的分类，齐备 155 项、待系统核验 8 项、待人工确认 1 项、确认缺口 0 项、不适用 15 项。未核验浏览器登录页面或通知投递。

<a id="ths-flow-audit"></a>
## 29. 同花顺个股资金流向两层齐备和源端提示（2026-12-20）

### 29.1 目标、证据和适用范围

落实[方案第 19 节](dagster-daily-data-audit-wealth-data-center-plan-v1.md#ths-flow-audit)。仅适用于 `raw_tushare_moneyflow_ths` 和 `silver_moneyflow_ths`。第 14.4 节记录当时缺少的证据，不能用今天的股票名单推定历史。12 月 18 日原发布 9096838、9096866 各 5,218 行，原检查 2155767、2155768 通过。两轮规范化源文件与当日正式 Raw 摘要相同。Tushare 当日按代码核对确认 5,218 只股票的股票名称、涨跌幅和最新价均为空，原 `null_value_codes` 因此含 5,218 只，无法用它判断资金字段缺失。

[源合同](../../orchestrator/src/orchestrator/tushare_download/contracts/moneyflow_ths.py)的交易日期和股票代码为业务键，其余 11 列可空。按管理员确认的用途，在 `run_contracts/moneyflow_daily.py` 区分两组，存储列、数值精度和可空合同保持不变。

| 用途 | 字段 | 取数位置 |
| --- | --- | --- |
| 判断齐备 | 资金净流入 `net_amount`、5 日主力净额 `net_d5_amount`、今日大单、中单、小单净流入额 `buy_lg_amount`、`buy_md_amount`、`buy_sm_amount` 及各自占比 `buy_lg_amount_rate`、`buy_md_amount_rate`、`buy_sm_amount_rate` | 最终 Raw 中应有的股票，每列统计 NULL，另统计至少一列为空的股票数，同一只只计一次 |
| 单独提示 | 股票名称 `name`、涨跌幅 `pct_change`、最新价 `latest` | 本次合并前已按适用范围保留的源行，包括合法返回的全天停牌行，逐列统计 NULL。旧文件能补回该值时仍提示本次源端为空 |

### 29.2 生产与消费

1. `source_readiness/moneyflow_ths.py` 已按交易日上市、退市生效日、人民币证券和沪深代码筛选，扣全天停牌。`io/moneyflow_daily_update.py` 复用本次实际加载的应有代码集合。允许的全天停牌行单列，范围外代码仍由原流程排除。原取数两轮一致、缺码达到 25 只停止、按键优先新非空值、文件检查和原子发布都不改。
2. `io/moneyflow_ths_raw_merge.py` 在原缺股查询内统计源端三列。`io/moneyflow_daily_raw_writer.py` 的两轮文件包含范围外代码，只有两轮比较和最终合并限定了名单。因此统计时必须在原查询中用本次应有名单和全天停牌名单筛选第一轮源文件，范围外空值不提示。在原最终文件查询内核对名单，保留原 `missing_record_codes`、`null_value_codes`。新增 `moneyflow_ths_coverage`，记录应有数、应有代码按字典序以换行连接后 ASCII 的 SHA-256、实际保留的停牌数、八列空值数、受影响股票数、源端三列空值数。发布时绑定交易日和发布完成后的 `file_sha256`。下载摘要 `raw_sha256` 可能因合并不同，不用它代替正式文件摘要。由原资产的扩展元数据随发布写出，不改凭证和湖文件。
3. `daily_data_audit/evidence.py` 按分区、物化编号和运行匹配检查。`daily_data_audit/summary.py` 与同目录 `moneyflow_ths.py` 核对 Raw 文件检查、同日同版证据和计数。应有实到数等于正式行数减实际保留的停牌行数，应与应有数减最终缺码数一致。实到数只计应有股票，缺股和字段为空分开报告。缺股样例沿用 `checks/daily_audit_coverage.py` 每类至多 10 只的规则。零和负值不计空。三列源端空值在原因中另起一句，只列有空值的列，不制造缺口。原有数据中心列表和详情读取相同原因，无需改接口或页面。
4. Silver 沿用 `_moneyflow_source` 的同次标准化检查和输入版本核对。确认 Silver 正式版本存在、行数相符且输入摘要等于当日 Raw 正式摘要后，复用同一齐备或缺口结论、计数、提示并记录输入。未通过、证据不全或错版则待确认。两层任一变化，`jobs.py` 在原增量查询中同时取两层，不复用旧日报的齐备结论。其他资金流向不变。
5. 历史发布没有该记录时，仅接受指向原物化的同名通过检查携带同一结构的证据。必须先核实原用名单可重建、源凭证、两层文件版本、缺码和全部可空字段原结果、标准化对账。历史检查须保留原分区、物化编号、运行、时间和阻断属性。无法证明、已有不同证据或检查位置被占用时不补登。日报不扫描湖或请求数据源。检查通过本身不能推断齐备。

### 29.3 预算、失败和验收

- 复用 `run_contracts/moneyflow.py` 单轮 20,000 行、同花顺单文件 4 MiB、单次更新 300 秒限制。两条既有聚合查询各扩展一次投影，无新增查询、连接、下载、文件遍历或任务。复用已排序应有代码，对每个代码参与一次摘要。合并后中断沿用原检查点，按候选或已发布匹配文件重算同一组聚合，仍用现有取消、超时、内存和文件校验。失败不生成通过证据，不更改重试策略。
- 日报正常和重试均只取当日两份发布和对应两项检查。单独变更 Silver 时多取同一批中的一份 Raw 和一项检查。复用原日报运行，不加源请求或额外核验作业。历史演练只取目标日两层、同日保留的规范化源文件、当次股票生命周期和全天停牌发布依据及同日股票日线交叉计数。正式获准后最多补一项 Raw 检查、一次双项增量刷新，失败先回读已存在记录，只续未完成步骤。最终按两层证据和新旧各一份日报核对，无需重写正式数据。
- 隔离样本覆盖源三列全空、旧值保留、八列逐一缺值、零负值、缺股、全天停牌可选、校验失败、错版、旧记录、续跑、首次和增量汇总。12 月 18 日只读对照应有 5,223 减全天停牌 5 等于 5,218 只，缺股和八列空值均为零，源端三列各空 5,218 条。无新证据时保留待确认，补证演练预期两项齐备且其余行不变。正式补登和刷新前另获授权。

### 29.4 12 月 18 日只读核验和隔离验收

**还原当批名单。** 股票生命周期 9094212 为 12 月 18 日下午版，当天停复牌 9094153、股票日线 9094469 均在资金流向 Raw 之前发布，相关检查通过，复核时仍是对应的最新发布。生命周期和股票日线文件属性与原发布一致。按原名单查询计数，沪深当日在市 5,223 只，全天停牌 5 只。与同日沪深有成交股票的代码双向差异为零，取已核对的当日 5,218 个代码重算名单摘要为 `a80e118c656bba4e9c41b6d9881520fc84634ffeab2c5c0742fd6f4f4934bebc`。这是本次复核结果，原发布没有记录这份摘要。

**核对实物。** [原始层运行](http://127.0.0.1:3000/runs/95374a58-8ae5-4a76-a47f-e431f815c5ae)的两轮规范化源文件、下载回执、正式 Raw 以及[标准层运行](http://127.0.0.1:3000/runs/ba758aac-0b99-4a91-9e2d-825fcbd2ab80)记录的输入摘要对应同一份数据。两份正式文件均与原发布摘要匹配。交易日期转换后全部 13 列双向对账通过。重算缺股为空，含空值股票 5,218 只，与原两张代码表一致。资金净流入等八列逐列为零条空值，股票名称、涨跌幅、最新价各 5,218 条空值。未额外请求源端。

**对照日报。** 原记录按新代码仍待确认。仅在内存中向原 Raw 检查附上本次证据，复用原 Silver 检查，与[正式日报](http://127.0.0.1:3000/runs/684b885e-c3f9-4e01-8e4f-8938f6c10c87)逐行比较，两层均为已更新、齐备，应有和实到各 5,218，缺少和多出均为零，分别列出三列源端提示。其余 177 行相同。演练结果为齐备 157、有缺口 0、待确认 7、不适用 15。正式日报仍为齐备 155、有缺口 0、待确认 9、不适用 15。

**隔离验证。** `test_daily_data_audit_moneyflow_ths.py` 使用临时实例、本地测试文件和模拟源。通过实际两层日更、检查和日报，验证旧有非空值被保留、零和负数有效、全天停牌返回行不补缺股。Raw 换版后旧 Silver 转待确认，Silver 追上后两层再次齐备，源端空值消失时提示同步消失。另用旧发布结构补一项绑定原物化的阻断检查，确认两层交付检查继续通过。正式检查位置只读核实为空，执行前仍须复查版本和占用情况。

**回归结果。** 修复前专项测试中 17 项失败，复现了齐备和缺口均显示待确认，以及发布缺逐列统计的问题。另用范围外股票全空的反例发现，直接统计下载文件会把股票名称空值从 1 条算成 2 条，并给涨跌幅和最新价各多算 1 条。按应有名单和全天停牌名单过滤后通过。12 月 18 日范围外代码为零，修正前后该日结果一致。

最终隔离回归按测试编号去重共 675 项通过，其中日报 397 项、同花顺个股资金流向 278 项。两次批量回归分别通过 570 项、305 项，重合 201 项，另有 1 项完整流程。增强换版断言后的日报专项 28 项单独复跑通过，已包含在上述数量内。

`test_moneyflow_ths_full_chain.py` 通过本机模拟源走原下载进程、两轮稳定性等待和 Silver 交接。首轮应有 3 只、实到 2 只，原门槛允许发布，两层均显示缺 1 只，并提示股票名称空 1 条。第二轮补齐后实到 3 只，两层均齐备。旧行的股票名称仍为空，本轮源数据无该空值，提示消失。原 SQL 次数断言仍通过，覆盖预检 2 次、两次 Raw 分别 62 和 66 次、两次 Silver 分别 40 和 44 次、两次读回各 2 次，合计 218 次。该计数仅涵盖测试观测的 DuckDB 语句。未触发正式任务、补登、重载或改写湖文件。

### 29.5 12 月 18 日正式补登和增量刷新范围

管理员授权补登 1 条 Raw 检查、刷新并验收。2026-12-20 19:58:07 本机 `orchestrator` 加载时间晚于本轮生产代码最后修改时间。工作目录 `/Users/congming/github/goldenshare/lake_console/orchestrator`，正式实例 `/Users/congming/.goldenshare/dagster_home`。按第 29.2 至 29.4 节重新核对原物化 9096838、9096866 及其检查、当次上游版本、名单、下载凭证、两份文件和最新成功日报。只对原 Raw 追加同名 `raw_tushare_moneyflow_ths_file_contract_check`，复用原检查元数据并追加重算的字段统计和名单证据。沿用已在隔离实例验证的 `report_runless_asset_event`，目标精确绑定原发布，保留阻断属性。原事件、湖文件和调度不改，不启动采集或重发物化。

首次只读预演成功后才能登记。正式写入前复查版本、在途任务和检查位置。中断时先核对已写事实，已成功则只做读回及剩余动作，冲突时不覆盖。新检查可能被自动刷新识别，先查是否已刷新或在途，避免重复提交。仅当仍未刷新且无在途时按以下配置提交一次汇总，响应不明时先查运行。汇总保留原日历和两处复查读取，正常通知机制不变。验收需同时核对登记记录、原物化、两层交付状态、整份日报与数据中心读回结果，核对其余 177 行和两处复查内容。临时程序仅用于本次执行，清理后勿重放。

```bash
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home TMPDIR=/private/tmp/dg_ths_accept.UcpuhVMs .venv/bin/python3 -B /private/tmp/dg_ths_accept.UcpuhVMs/preview.py
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home TMPDIR=/private/tmp/dg_ths_accept.UcpuhVMs .venv/bin/python3 -B /private/tmp/dg_ths_accept.UcpuhVMs/register.py
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home TMPDIR=/private/tmp/dg_ths_accept.UcpuhVMs .venv/bin/python3 -B /private/tmp/dg_ths_accept.UcpuhVMs/verify.py
curl --silent --show-error --fail --max-time 30 -H 'Content-Type: application/json' --data-binary '{"query":"mutation RefreshMoneyflow($p: ExecutionParams!) { launchRun(executionParams: $p) { __typename ... on LaunchRunSuccess { run { runId status } } ... on PythonError { message } ... on RunConfigValidationInvalid { errors { message } } } }","variables":{"p":{"selector":{"repositoryLocationName":"orchestrator","repositoryName":"__repository__","jobName":"daily_data_audit_summary_job"},"runConfigData":{"ops":{"generate_data_audit_summary":{"config":{"business_date":"2026-12-18","changed_asset_keys":["raw_tushare_moneyflow_ths","silver_moneyflow_ths"]}}}},"executionMetadata":{"tags":[{"key":"audit/business_date","value":"2026-12-18"}]}}}}' http://127.0.0.1:3000/graphql
```

### 29.6 正式验收通过（2026-12-20，已执行，勿重放）

提交 `4b2a67fdd`。核对第 29.4 节证据未变，原两次运行均成功，无在途任务，补登位置为空。北京时间 20:00:49 追加检查 2156256，事件 9105095，指向原始层物化 9096838，保留原检查 2155767。标准层物化 9096866 和原检查 2155768 不变。两层交付复验均为 `ready`，正式文件未改动。

只提交一次[双项增量刷新](http://127.0.0.1:3000/runs/bcbe70dc-a593-4455-b5eb-77c5ad575f8d)，20:01:18 生成成功。仅一个汇总输出，无物化或检查事件。两层应有和实到均为 5,218 只，缺少和多出都是 0，八个资金流向字段均有值，股票名称、涨跌幅、最新价各有 5,218 条源端空值提示。标准层输入摘要与原始层发布摘要相同。

对照[上版](http://127.0.0.1:3000/runs/684b885e-c3f9-4e01-8e4f-8938f6c10c87)，两行仅齐备结果和观察时间变化，另 177 行逐字段相同。全部行顺序及更新状态不变，已更新 162、无需更新 15、未到期 2。板块标准集版本未变，股票复权因子与东方财富板块成分复查栏只变更观察时间。通过数据中心 `DataAuditReader.read` 读回同一成功运行，状态 `ready`，179 行和汇总一致。齐备 157、缺口 0、待系统核验 6、待人工确认 1、不适用 15。

<a id="daily-limit-audit"></a>
## 30. 每日涨跌停名单和每日涨跌停价格的发布与检查证据（2026-12-20）

### 30.1 范围和调用关系

落实[日报方案第 20 节](./dagster-daily-data-audit-wealth-data-center-plan-v1.md#daily-limit-audit)。CodeGraph 的 explore、impact 和源码核对覆盖两组资产、文件生产、检查、历史事件登记、日报生成、依赖验证及查询展示。现有 `daily_data_audit/evidence.py` 按分区读取最新发布，检查必须指向同一发布记录编号和运行编号。沿用 [Dagster 发布元数据](https://dagster.io/docs/guides/build/assets/metadata-and-tags)和[资产检查](https://dagster.io/docs/guides/test/asset-checks)，本机 Dagster 1.13.26。保留日报字段和页面，不增加配置。

`jobs.py` 在计算下游依赖前将任一侧变化扩为同组 Raw 和 Silver。`summary.py` 在建好行后统一处理两组，顺序不影响结果。沿用两份运行合同里的资产名和检查名。只判定当天已更新且适用的行，目标版本须为发布的 `file_sha256`，摘要为 64 位小写十六进制。仅使用对应文件检查通过、来源与生产代码相符、发布和检查的正整数行数相等的证据。先判 Raw，再判 Silver。证据缺失、失败、计数矛盾或输入不匹配时相应行待确认，不把证据不足推成真实缺口。保留发布和检查引用。Silver 的输入记录 Raw 分区与版本。

### 30.2 具体规则

1. 每日涨跌停名单。现行 `io/limit_list_d.py` 的下载校验要求分页结束，校验 19 列、交易日、股票代码与事件类别的组合唯一且全日非空。日更 Raw 来源为 `tushare`。文件检查的 `rows/up/down/broken` 必须与发布行数和 `limit_up_rows/limit_down_rows/failed_limit_up_rows` 逐项相等。三类是非负整数，合计必须等于行数。保留实际行数，在原因中列三类数量，不虚构独立应有数。
2. 每日涨跌停名单 Silver 来源为 `raw_tushare_limit_list_d`。现行检查把 Raw 日期转为 DATE 后与 Silver 双向比较全部字段。三类计数也要与 Raw 一致。`assets/limit_list_d.py::materialization_metadata` 将 Silver 发布检查点的 `raw_sha` 作为 `goldenshare/raw_sha256`，现有日更及历史登记共用该出口，不改检查点。显式摘要必须等于当前 Raw 摘要。仅当未记录该字段时，可以使用同一次日更中 Raw 先于 Silver 发布、两份检查均出自该次运行且绑定各自发布的证据。依据是生产时先核对当前 Raw 文件与物化摘要，提交时再核对检查点，Silver 检查还逐字段对账。没有这组证据不能按数量相同认定同版。仅有行数的历史登记检查不能证明分类。
3. 每日涨跌停价格。现行 `io/stk_limit.py::StkLimitStore.build` 用股票生命周期中人民币股票、已上市且尚未退市的代码去重，与下载结果逐码核对。基线为空、期间文件变动或缺任一应有股票都不能发布。Raw 来源为 `tushare`，要求有效的 `lifecycle_sha256`、正整数 `expected_codes`、非负整数 `outside_lifecycle`，后两者之和为实际行数。记录当时股票生命周期输入摘要，无需与后续版本相等。两层文件检查的 `row_count` 均应与各自发布一致。
4. 每日涨跌停价格 Silver 来源为 `raw`，必须有与当前 Raw 一致的 `raw_sha256`。沿用日期转换和其余六列原值投影、文件结构、股票类别、键、日期、指纹检查及两层行数核对。按[价格详细设计第 17.1 节](./dagster-stk-limit-onboarding-low-level-design-v1.md#price-audit-counts)统一两层的 A 股范围。`summary.py::_counts` 不以价格文件行数预填实际数。`daily_limits.py::raw_coverage` 核对通过后，实际数为文件行数减 `outside_lifecycle`，必须等于 `expected_codes`。缺少和多出均为零。齐备原因写明发布时 A 股覆盖情况，文件总行数和名单外行数只放入详情中该层产出证据的 `message`，不改检查原文。证据不足时四个覆盖计数均留空。生产检查没有逐列比较七个字段，验收另做当日双向比对。

### 30.3 成本、失败与验收

- 日报只复用现有按分区批量取证。每组两项，两组合计四项。若股票收盘封板与连板天梯已发布，按既有依赖增加该项、六个输入中尚未选中的四项和前一交易日的天梯。两组一起刷新共当日九项、前日一项。首次全报沿用原目标清单。没有新请求、读取检查点或读取行情文件的日常开销。发布只取内存中的摘要。
- 任一层变化都重算该组并沿用 `dependent_evidence.py` 检查已发布天梯。中断后按原变更范围重新读最新证据，单次续跑与上述范围相同。沿用既有原子发布、检查点续跑和日报成功后读取机制。不得补造证据或重发业务数据。
- 隔离覆盖单类为空、分类不符、缺检查、失败、摘要缺失或冲突、计数矛盾、范围外股票、盘后名单变化、异次发布、顺序和单侧刷新。复用原分页、缺码、文件和标准化反例。验证发布元数据真实出口。价格另用实际文件构造北交所 A 股、名单外沪市 B 股和名单外新增股票，核对范围。用 12 月 18 日的数量和名单外零行两类样本验证财势「应有 / 实际」与说明。
- 最后只读核对 2026-12-18 四份发布、检查及对应日文件，读取当天保留的名单下载结果和 Silver 检查点作独立交叉验证，两组各做一次标准化双向比较。核对早盘基线原发布版本和盘后当日范围。按上述增量范围在内存重算一次并与原日报对比。只读日历和已有日报，不重跑采集，不补历史事件，不提交正式日报。

<a id="daily-limit-acceptance"></a>
### 30.4 2026-12-18 只读验收与隔离回归

**先核对当天的文件和原检查。** 2026-12-20 以[当日原日报](http://127.0.0.1:3000/runs/bcbe70dc-a593-4455-b5eb-77c5ad575f8d)为对照。四份正式日文件摘要均与对应发布一致，检查均指向同一次发布。没有请求真实数据源，也没有补写检查。

| 数据集及运行 | Raw 发布 / 检查 | Silver 发布 / 检查 | 文件和输入核对 |
| --- | --- | --- | --- |
| [每日涨跌停名单](http://127.0.0.1:3000/runs/7e17a605-f666-469c-b12f-35be3b7f81b6) | 9096390 / 2155726 | 9096409 / 2155727 | 原日志请求 1 次、重试 0 次。保留的下载结果与 Raw 双向差异 0 行，按交易日和事件键校验，转日期后与 Silver 的 19 列双向一致。两层均 79 条，涨停 50、跌停 12、炸板 17。 |
| [每日涨跌停价格](http://127.0.0.1:3000/runs/fc87ca00-9eee-485c-aeef-4c5a24c788cd) | 9092649 / 2155517 | 9092667 / 2155518 | 发布记录请求 1 次、1 页、重试 0 次。两层均 5,660 行，Silver 记录的 Raw 摘要吻合，日期转换后 7 列双向差异 0 行。 |

每日涨跌停名单原 Silver 发布未记录 Raw 摘要。两份发布及两份检查同属上述一次日更，Raw 在先。只读核对已提交的 Silver 检查点，输入摘要与原 Raw 一致，输出摘要与原 Silver 一致。内存重算未向原记录添加任何字段，日报能够记录正确的 Raw 输入版本。

每日涨跌停价格发布引用的股票生命周期摘要匹配早盘发布 9092362 的提交回执，与盘后发布 9094212 的摘要不同。早盘覆盖结论依据是生产时逐码检查通过并留存的计数与版本。文件 5,660 行减名单外 78 行，实际覆盖 5,582 只，与应有数一致。两层均显示 5,582 / 5,582，缺少和多出均为 0。另用盘后当日名单核对 5,583 只，沪市 2,318、深市 2,905、北交所 360，缺少 0。当天有成交的 5,578 只和全天停牌的 5 只全部有价格。盘后范围仅供复核，未用它替换发布时的数量。未将早盘名单外 78 行全部认作 B 股。

**核对日报与下游。** 用当前日报代码加载当日九项和上一开市日 12 月 17 日天梯，内存重算四项及股票收盘封板与连板天梯。179 行中这四项由已更新、待确认变为已更新、齐备，原发布和检查引用不变。天梯只改变观察时间，七个输入版本、检查证据和结论一致。其余 174 行逐行完全相同。齐备 157 → 161，待确认 7 → 3，缺口 0、不适用 15。已更新 162、未到期 2、无需更新 15 均不变。

剩余融资融券交易汇总和融资融券交易明细截至复核时尚未到 12 月 21 日 09:30 的截止时间。东方财富概念、风格与特殊板块映射 v2 覆盖 567 / 576，另有 9 个代码需要人工分类。以上是原正式日报的只读重算结果，正式重载与刷新尚未执行。

**隔离测试与纠正。** 原实现的首轮专项测试有 25 项失败，复现了四项待确认及名单 Silver 缺少输入摘要。第一版修复把价格文件总行数误填为实际覆盖数。财势[日报详情](../../../wealth/src/pages/data-center/DataAuditPage.tsx#L316)直接展示这些计数。管理员确认仅统计发布时 A 股后，修正前的 15 项失败中，真实数量样本实到显示为 5,660，隔离价格作业的实到显示为 4，正确值分别为 5,582 和 2。已按 §30.2 修正并撤回原数量口径。

- `test_daily_data_audit_limits.py` 验证旧日更同次发布、跨次摘要、原检查缺失或失败、分类矛盾、版本冲突、名单内外数量、盘后快照更换和增量刷新。单独刷新任一层时，隔离日报只选同组两项，Raw 换版后 Silver 转为待确认，随后指向新版本恢复齐备。
- `test_limit_list_d_contract.py` 与 `test_limit_list_d_files.py` 验证分页未完成、重复事件、合法单类为空、全日空结果、标准化错值和新发布的 Raw 摘要。两个隔离日更作业分别使用模拟源页、临时湖和临时 Dagster 实例。名单模拟开市日，价格模拟上游就绪信号。两组均执行实际下载解析、文件发布、两层资产检查和日报证据读取。价格临时股票生命周期覆盖两只 A 股，包含北交所股票。两份文件均保留 4 行，含名单外沪市 B 股和模拟的新增股票，覆盖显示 2 / 2。

**最终回归。** 从 `lake_console/orchestrator` 用项目虚拟环境执行 `tests/test_daily_data_audit_*.py`、`tests/test_limit_list_d_*.py`、`tests/test_stk_limit_*.py`、`tests/test_stock_limit_streak*.py`，576 项全部通过，用时 158.43 秒。覆盖该批文件的隔离场景，未运行正式作业。全工程 Ruff 致命错误检查、改动 Python 文件默认规则检查、文档完整性与变更空白检查通过。

<a id="daily-limit-refresh"></a>
### 30.5 12 月 18 日正式增量刷新与验收范围

管理员已确认重载 DG、提交本轮更改并刷新日报。价格改动已由 `0fee0d41b` 提交，[价格刷新](http://127.0.0.1:3000/runs/6eeb187b-b9c3-45a2-b54c-cd06ccd0527e)已成功，21:45:36 的正式日报为 159 项齐备、5 项待确认。两份价格详情的产出证据均注明文件 5,660 行、名单外 78 行，计数为 5,582 / 5,582、缺少和多出均为 0。此次仅刷新名单两层，不重跑价格。两组改动合并后的工作区专项回归 180 项通过，覆盖名单、价格、日报判定和天梯。

**执行前核对。** 按 `local_startup.py` 使用本机正式 DG 与 `/Users/congming/.goldenshare/dagster_home`。21:46:53 代码位置 `orchestrator` 已加载，晚于相关 Python 修改时间。配置预检通过。四份当日正式文件 SHA-256、发布及绑定检查均与 §30.4 相符，无在途汇总。以最新成功日报为对照，仅在名单仍待确认、证据未变且无在途汇总时提交一次。若已有合格结果则只验收。原日更已提供充分证据，不补登、不触发采集、检查、回填或写湖，不改变调度及通知机制。

**执行与恢复。** 在本机正式服务提交 `daily_data_audit_summary_job`，配置如下。只写 DG 运行与汇总。沿用 `jobs.py::generate_data_audit_summary` 的日历和最近成功日报读取，名单两层、已发布天梯及六个输入中其余五项共当日八项，另读前日天梯一项。保留股票复权因子及东方财富板块成分复查栏。响应不明时按日期、作业和运行编号读回，不重复提交。失败保留前一成功日报，先定位原因。经确认重试时范围相同。

```bash
curl --silent --show-error --fail --max-time 30 -H 'Content-Type: application/json' --data-binary '{"query":"mutation RefreshLimitList($p: ExecutionParams!) { launchRun(executionParams: $p) { __typename ... on LaunchRunSuccess { run { runId status } } ... on PythonError { message } ... on RunConfigValidationInvalid { errors { message } } } }","variables":{"p":{"selector":{"repositoryLocationName":"orchestrator","repositoryName":"__repository__","jobName":"daily_data_audit_summary_job"},"runConfigData":{"ops":{"generate_data_audit_summary":{"config":{"business_date":"2026-12-18","changed_asset_keys":["raw_tushare_limit_list_d","silver_limit_list_d"]}}}},"executionMetadata":{"tags":[{"key":"audit/business_date","value":"2026-12-18"}]}}}}' http://127.0.0.1:3000/graphql
```

**验收。** 跟踪本次运行，重连只读同一运行。读取刷新前后各一份日报、四份原发布及检查与当日文件摘要。核对唯一汇总输出，无新增物化及资产检查。名单应由待确认转齐备，分类及版本符合 §30.4。天梯可更新观察时间，其他 176 行包括价格应保持不变。核实两处复查栏和财势 `DataAuditReader.read` 按日期、按运行的查询结果。验收复查沿用相同范围。

<a id="daily-limit-result"></a>
### 30.6 正式刷新通过与剩余三项复核（2026-12-20，已执行，勿重放）

**正式结果。** 名单及两组联合判定已提交 `bd9625228`。提交后重核 §30.5 所列证据，无在途汇总，仅发起[一次名单两层刷新](http://127.0.0.1:3000/runs/a7485576-cc7a-42b8-8a04-243d5c516727)。北京时间 21:50:13 生成成功，唯一一步汇总输出，物化与资产检查事件均为零。财势 `DataAuditReader.read` 分别按日期和运行编号读取，均为 `ready`，179 行和汇总与 DG 一致。验收到实际读取器，未测试浏览器。

- 每日涨跌停名单两层由待确认变为齐备。原发布、检查、文件摘要不变，每层 79 条，涨停 50、跌停 12、炸板 17。Silver 输入指向同次 Raw。无需补登。
- 每日涨跌停价格两层仍为齐备。应有和实际均为 5,582 只，缺少和多出均为零。两层产出记录均注明文件 5,660 行、名单外 78 行。四份日文件的摘要和四条检查编号均通过复核。
- 对照 21:45:36 的正式日报，179 行顺序和更新状态不变。已更新 162、未到期 2、无需更新 15。齐备 159 → 161，待确认 5 → 3，缺口 0、不适用 15。两次刷新合计齐备增加 4 项。股票收盘封板与连板天梯只变更观察时间，七个输入及结论不变，其余 176 行逐字段一致。股票复权因子及东方财富板块成分复查栏也仅更新观察时间。已更新项中无待确认记录。

**剩余三项。** 北京时间 21:52 只读核对。融资融券交易汇总和融资融券交易明细均未到期。上交所日历 12 月 19、20 日休市，21 日的前一交易日为 18 日。两份数据均在 21 日 08:30 至 09:30 探测，原传感器在开市日早盘登记前一交易日分区。两份数据均未登记 18 日分区，没有该日运行、物化或日文件，符合当前时点。两处分区、两处更新及日报刷新传感器均运行中。按原 10 个交易日窗口检查 12 月 7 日至 17 日的前 9 个交易日，两份数据每天的分区、绑定检查和日文件指纹均通过。此证据只说明尚无前序交付阻塞，21 日实际发布仍待届时核验。

东方财富概念、风格与特殊板块映射沿用 §26 的历史规则。18 日有效的是 12 日发布的 v2，覆盖 567 / 576。19 日 17:28:10 [v3 发布](http://127.0.0.1:3000/runs/401eda0d-9242-42c9-8f8a-b6a401214118) 9101681 与绑定检查 2156072 通过，覆盖 576 个代码。只按 18 日列出的 9 个代码核对当前正式文件，名称均相符，5 个特殊板块、4 个风格板块均已分类。未将后发版本回填历史。日报的提醒筛选函数仍将历史映射列为唯一需要人工确认的资产，本次未发送通知。如需区分当日缺项和后续处理结果，应保留原判断并另行说明处理时间与版本。

<a id="concept-follow-up"></a>
## 31. 东方财富概念、风格与特殊板块映射的后续处理（2026-12-20）

### 31.1 目标和依据

保留第 26 节的当日判定。用 CodeGraph explore、callers、impact 和源码核对了从 concept_mapping_row、apply_concept_mapping 到汇总、刷新、提醒、财势读取及页面的调用关系。固定文件的当日版本由 evidence 按上海次日零点前截取。find_audit_changes 同样只看当日，因而后一天的发布不会刷新该行。财势列表会裁剪 completeness，顶层扩展可以由列表、详情共同读取。

### 31.2 写入日报

- 在 jobs.generate_data_audit_summary 的共同发布步骤附加可选行字段 mapping_follow_up。当日 scope、observed_at、update、version、completeness、检查依据和汇总计数均不改。只处理 silver_dc_concept_classification 当日 pending 且原因为 manual_review 的完整代码清单。缺少代码、去重数与 missing_count 不符时不得判已解决。
- 在 board_summary 复用 evidence 的最新发布及绑定检查读取。单独按观察时间所在的上海日期查这一个固定文件，要求发布晚于业务日、发布和检查均不晚于观察时间。检查通过、绑定相同物化编号和运行、版本、行数、内容及目标文件摘要与现有批准规则相符后，读取对应的仓库批准名单。仅以当日缺少的 ts_code 求交和差，不比较名称。最新发布不合格、批准名单不可核实时不新增解决结论，不回退挑选旧成功记录。
- 有进展才记录 status（partial 或 resolved）、version、published_at、checked_at、publication_id、run_id、check_id、resolved_codes、remaining_codes、message。相同当日依据保留已有进展，后续发布只补充已解决代码，全部解决后不再查询。重新核实当日目录或版本导致原判断改变时重新计算。不同版本间已解决的代码保留首次解决依据。
- 刷新 sensor 沿用既有日期和范围。没有其他变更时，若新增解决代码，按日期、当日依据和后续发布及检查生成稳定运行键，只刷新映射。其他变更在同一次汇总的发布步骤合入。读取异常不得写入虚假的解决结论。中断沿用上次成功日报，按相同证据重算，已包含该进展时不重复调度，不扫旧日报。

### 31.3 财势和提醒

DataAuditReader 和数据审计 API 传递原字段，dataAuditApi.ts 的列表和详情类型增加同一可选字段。DataAuditPage 单独统计后续已解决，保留当日缺少、原原因和代码。只看问题排除已解决，部分解决仍展示原判断和剩余项。旧日报无字段沿用原显示。飞书按[提醒 LLD](./dagster-daily-data-audit-feishu-notification-low-level-design-v1.md#concept-follow-up)在待发前复核。

财势开发检查按 §2.1–2.8 核对现有接口、日期口径、旧响应和本设计，§2.10、2.12、2.13 核对请求次数、反例和失败行为，§2.16–2.18 核对列表计数、详情及筛选。§2.9、2.11、2.14–2.15 涉及的图表、策略和共享能力无变更。页面不计算分类结果，不增加接口请求。

### 31.4 开销与验收

每次符合条件的探测或生成最多增加一个映射的最新发布和对应检查各一次查询，最多读一次对应的批准名单。当前 v2 为 567 行，v3 为 576 行，取自批准版本登记。按当日缺少数比较代码，不读历史湖文件。无进展的探测不发请求。有进展时探测和汇总分别核实，合计至多四次增量查询、两次名单读取。一次中断后重跑按所重做步骤再计一次。最后只读验收读取指定日报和目标日板块目录、映射及后续同一发布检查，复用已读证据比对，其他行不重新扫描数据文件。

隔离验证上海跨日、相同代码改名、部分覆盖、未通过或错绑检查、清单不全、无关行、幂等刷新和旧日报。用 12 月 18 日原日报验证 v2 567/576、原 9 项及当日计数不变，12 月 19 日 v3 解决 9 项，剩余为零。核对 API 列表和详情、页面计数与筛选、飞书候选和混合重试。

### 31.5 方案复审和财势编码门禁

**复审结论。** 通过。按第 26 节保留当日版本和差异。复核 [财势列表与详情](../../../src/biz/api/wealth/data_center/data_audit.py#L25)，列表仅保留齐备状态、原因、时间和组成项，详情保留原计数与样本。后续结果放在同一资产行的可选字段 `mapping_follow_up`，不能塞进被裁掉的明细字段。保留 `completeness.status=pending` 与原 `manual_review`，只按新增证据解除待办。部分处理后继续提示剩余代码。每次有新进展，在 `releases` 按发布保留首次解决的代码和该次检查依据，不因重算同一行抹去旧进展。原始缺码清单或对应版本已变时，不能照搬旧结果。

| 通用清单 | 落点和验收 |
| --- | --- |
| 2.1、2.2、2.6、2.7 | 以第 21 节和本节为准。DG 负责认定，财势只展示，复用现有页面和读取器。只改东方财富概念、风格与特殊板块映射，其他人工项和日期不变。 |
| 2.3、2.4、2.5 | `DataAuditPage.tsx` 的统计、筛选、全部列表、问题列表及详情按同一行判断。已解决不计入人工、系统、齐备三项。部分解决仅列剩余待办，旧报告仍能打开。检查点击、跳转、切日、原样本、同名异码与无关人工项。 |
| 2.8、2.10 | `dataAuditApi.ts` 对应现有行字段。列表、按运行编号固定的详情均复用相同报告，不增加财势请求。用 `tests/web/test_wealth_data_audit_api.py` 验证行级后续结果随两条路由透传，原数字、版本与样本保留。 |
| 2.12、2.13、2.16 | 无例外。沿用现有数字和筛选控件，验证六种展示状态不重复计数，待办与原待确认差异能够对账。 |
| 2.17、2.18 | 用隔离的 DG 报告、财势实际读取器与路由和页面联查。分别记录模拟边界和真实读回，正式服务未获授权前不刷新、不向外发送。 |
| 2.9、2.11、2.14、2.15 | 无图表、双图、策略设置、图表参数变更，不适用。 |

**成本补充。** 第 31.4 节的增量预算按一个已有报告计算。没有传入上次日报的完整汇总，若出现该映射人工项，还要按 `read_summary` 取同日最近成功运行一次及其输出一次，二者各限一条。已解决无需再查分类发布。复核 12 月 18 日只取既有日报的九项，核对后续发布、检查和一份批准名单，不将文件行数或名称当作分类依据。核对 179 行只比较报告中的行，不读取其余数据集。无关项不触发单独作业。

<a id="concept-follow-up-acceptance"></a>
### 31.6 开发验收（2026-12-20，未正式刷新）

**正式依据的只读预演。** 北京时间 22 时 14 分，读取[12 月 18 日日报](http://127.0.0.1:3000/runs/a7485576-cc7a-42b8-8a04-243d5c516727)、当日目录及映射的发布和绑定检查，定向重算该映射。12 月 12 日发布的 v2 对应物化 8663567、检查 1940814，18 日目录检查 2155828。当日结果仍为 567 / 576，待人工确认。与原行相比，仅观察时间变化及新增后续处理，其他 178 行逐行相同。当日汇总仍为齐备 161、缺口 0、待确认 3、不适用 15。

[12 月 19 日的 v3](http://127.0.0.1:3000/runs/401eda0d-9242-42c9-8f8a-b6a401214118) 在北京时间 17 时 28 分 10 秒发布，13 秒检查通过。物化 9101681、检查 2156072 与批准版本匹配。原名单的 BK1683.DC、BK1691.DC、BK1738.DC、BK1740.DC、BK1741.DC、BK1768.DC、BK1769.DC、BK1770.DC、BK1771.DC 全部解决，余项为零。原报告只对该映射生成一项刷新请求，代入预演结果再次检查时不生成该请求。飞书发送前的只读核对和日报计算一致，资产提醒候选由 1 项降到 0 项。

**隔离验证。** 修复前零点发布后的刷新请求为空。修复后 441 项日报测试通过。另在原测试中补充反例，重跑映射相关 5 项通过。隔离 Dagster 实例执行实际汇总作业，验证跨日发布、幂等刷新、只处理同一代码、保留已有进展及更正当日输入后取消旧判断。未通过的最新检查不回退，错绑运行、目标摘要不符及缺项清单不完整均不能解除提醒。飞书账本测试见[提醒 LLD 第 16 节](./dagster-daily-data-audit-feishu-notification-low-level-design-v1.md#concept-follow-up)。

**财势验证。** 数据审计 API 21 项、页面 35 项测试通过，类型检查和构建通过。用预演的 179 行替代 DG 网络响应，在测试身份下通过实际 DataAuditReader 及本地 API 路由读取列表和指定运行的详情。将两份响应提供给临时 Chrome 测试页，登录与导航行情使用隔离模拟。打开 `/wealth/data-center/data-audit?date=2026-12-18&view=issues`，无待处理项。汇总显示待人工确认 0、待系统核验 2、后续已解决 1，另三项计数不变。点击已解决仅有该映射一行，详情含原数量、原代码和后续检查链接。列表和详情各请求一次，1440 × 1000 窗口下统计按钮、处理文字、详情未横向溢出，控制台与网络无错误。

本步未发起正式作业、登记检查、写入正式提醒账本或发送消息。正式验收时先读回当日最新成功日报，若已含本次处理结果则直接核对。仍缺结果时在管理员重载并授权后按原汇总入口仅刷新该映射，复核当日与后续两组依据并检查其他条目是否发生独立变化。

**管理员确认后的显示核对。** 列表和详情均使用 `rowStatus` 展示当前处理状态。全部解决的详情中保留原当日原因、样本及计数，当前状态显示「后续已解决」，不再显示「待人工确认」。部分解决沿用待人工确认并另列余项。原测试把两种情况的详情都断言为待人工确认，与本节要求不符。先用两种结果分别验证，再修正详情。真实展示回归用本次日期已留存的正式报告和有界核实的处理结果，只读比对后接入隔离的财势路由与页面，替代 DG 传输与登录，不改变正式报告。

**分批解决的验证。** 第 31.2 节要求每个代码保留首次解决的依据。批准名单中，BK0447.DC 在 v2 和 v3 均有，BK1771.DC 仅在 v3 中有。在临时实例中构造最初两项都缺少的人工样本，依次发布带检查的 v2、v3。重算同一原始行时，第一项仍应指向第一次检查，第二项应指向第二次检查，再次读取已解决的结果无需查询。该样本只验证分批处理规则，12 月 18 日真实缺少的 9 项均由一次 v3 发布解决。

**补充回归结果（2026-12-20）。** 详情修正前，已全部解决的用例在齐备状态处失败，部分解决用例通过。修正后，财势前端隔离副本的 199 个测试文件共 1,854 项通过，含数据审计页面 35 项。类型检查和构建通过。财势数据审计接口 21 项通过。DG 日报证据、提醒筛选、投递和部分交付共 163 项通过。补充分批案例后单独复跑映射相关 6 项通过，含之前已测的案例，不累加。临时实例的两次发布各自只认领首次解决的代码，再读已解决行没有发起查询。

另一次只读回放直接在原日报上附加后续结果，核对 179 行的原字段均未变化。Chrome 加载财势构建产物，使用隔离身份和模拟的顶部行情，实际请求本机临时服务的财势列表和详情接口。服务用回放结果替代 DG 响应。分别通过当日异常页点击「后续已解决」后查看详情，以及通过原通知的资产链接参数直接打开。两条路径的详情均保留 567 / 576、原 9 个代码和 v3 检查链接，均无「待人工确认」。每条路径各读取一次列表和一次绑定同份日报的详情，响应均为 HTTP 200，页面无脚本报错或详情横向溢出。临时服务已停止。

<a id="concept-follow-up-formal-1218"></a>
### 31.7 12 月 18 日正式日报刷新验收通过（2026-12-20，已执行）

北京时间 22:29:05，正式 DG 代码位置 `orchestrator` 已加载。已有 `daily_data_audit_summary_refresh_sensor` 识别到新进展，[正式汇总运行](http://127.0.0.1:3000/runs/3672aee8-797d-4901-9bb5-c59bda8eaf41)只指定 `silver_dc_concept_classification`，22:33:43 成功。完整事件中有一次汇总输出，无资产物化或检查事件。验收时配置有效、无在途汇总，未重复发起作业。

与[刷新前日报](http://127.0.0.1:3000/runs/a7485576-cc7a-42b8-8a04-243d5c516727)逐行比对，179 行中 178 行完全一致。东方财富概念、风格与特殊板块映射仅更新观察时间并增加 `mapping_follow_up`，v2 的 567 / 576、9 个未分类代码和原判断均保留。股票复权因子及东方财富板块成分复查栏仅更新观察时间。独立只读核对 12 月 19 日 v3 的发布 9101681 和绑定检查 2156072，解决代码与原 9 项逐一相同，剩余 0 项。正式日报的资产提醒候选从 1 项降到 0 项，验收未投递消息或操作正式提醒账本。

财势 `DataAuditReader.read` 按日期和指定运行号均读回同一份正式结果，行内容和计数一致。当日齐备 161、缺口 0、不适用 15，原待确认 3 项按现行页面规则为待人工确认 0、后续已解决 1、待系统核验 2。融资融券交易明细及融资融券交易汇总的交付截止时间均为 12 月 21 日 09:30，验收时尚未到期。正式验收覆盖 DG 和财势读取器，浏览器验证见第 31.6 节。

<a id="audit-change-index"></a>
## 32. 日报变更查询的分区和检查定位（2026-12-20）

### 32.1 范围与原查询

CodeGraph explore、callers、impact 定位 jobs._report_refresh_request → evidence.find_audit_changes → _publication_at_date。源码另核实 dc_member_refresh._inputs_changed 也使用此入口，覆盖相邻交易日的板块成分。保持返回值为资产到最近变动时间的映射。汇总生成、财势 API 与页面、提醒程序读取已发布报告的合同不变。原有发布证据读取还服务于补登记和发布校验，保持其原有筛选。本步只读 DG，依据[传感器运行语义](https://dagster.io/docs/guides/automate/sensors)保留原最短间隔、游标、请求和重试行为。

取 2026-12-18 日报，固定观察时刻为上海时间 20 日 22:43:07。179 行中排除 7 个本地范围外资产，指数成分权重本日无月末分区，剩余 171 项。连板天梯同时观察前一交易日，得到 172 个资产与分区组合，其中有分区 157 个、无分区 15 个。原检查名表 353 行。一次调用发一条批量 SQL，每组合只选适用的最新一次发布，按资产取变动时间最大值。完整范围最多返回 171 行，反序列化历史事件 0 条，查询 Lake 和 DuckDB 文件 0 个。调用方读取日报、日历另计。文件无法提供检查绑定和检查完成时间，因此不以文件状态替代。

正式 PostgreSQL 18.4 只读连接的 statement_timeout 为 10 秒。原批量查询一次复现 57014，客户端等待 10.135 秒。EXPLAIN 显示 events 的分区条件只在取出行后过滤，检查也只按资产与检查名定位。单取每日涨跌停价格 Raw 的 EXPLAIN ANALYZE 执行 39.072 毫秒，检查索引返回 718 条后才匹配发布，读入 740 个共享缓冲块。此处是该样本的实测，不外推全批耗时。参照[复合索引](https://www.postgresql.org/docs/current/indexes-multicolumn.html)与[执行计划](https://www.postgresql.org/docs/current/using-explain.html)核实实际索引条件。

### 32.2 修改和不变项

1. 在 daily_data_audit/evidence.py 沿用现有批量范围。按是否有分区选择等值谓词或 IS NULL。保留最新事件编号、业务日截止点、快照时段、共用周月分区的实际交易日、仅按交易日核对的指数规则。检查新的执行计划是否将分区放入 idx_events_by_asset_partition 的查找条件。
2. 按最新发布、检查名关联求最大检查时间，使用已有 idx_asset_check_executions 的资产、检查名和 materialization_event_storage_id。保留空分区历史检查、相同分区、成功或失败终态、指数同运行及已允许的晚到检查。发布早于上次观察也可收到晚到检查，不得先按时间丢掉旧发布。只选严格晚于该行观察且不晚于本次截止的检查。无变化资产不返回。多分区及发布和检查同时变化时仍归并最大时间。
3. 不增加事件表、索引、配置、游标、状态实体和逐分区往返。中断或失败沿用传感器处理，不提交半份结果。下轮原范围再执行一条 SQL，已有运行键去重。两个调用方各自每次仍最多一条，空范围不查。没有正式写入或安装。

### 32.3 验收

在临时 Dagster 实例覆盖空分区与有分区、无目标分区、未变和晚到、旧发布错绑、同一资产两个分区、失败检查、时间两端及已有跨交易日规则。记录 SQL 次数并防止分区退回事后过滤或按名称扫描历史检查。对照原实现可完成的小范围结果、独立字面预期、12 月 18 日正式无变化结论和有变化的历史时刻。全批按原 10 秒限制一次执行应完成。最后验收每个不同日期及场景各执行一条，计划带 ANALYZE 时同样计一次，重测分别列出。若失败先查计划，不扩大读取或放宽限制。不承诺所有机器或未来数据规模下的固定耗时。

### 32.4 单资产查询复核与调整

首次优化后，完整范围已用到物化编号，实测执行 1,996.281 毫秒。但单查每日涨跌停价格 Raw 时，PostgreSQL 把单行检查清单折叠成常量，选择按资产和检查名查找的索引，再过滤 719 条，耗时 76.633 毫秒。单项没有达到预期。只读 EXPLAIN 分别对照单项、全批，指定原检查清单单独计算后，两份计划都按资产、检查名、物化编号查找。

在 find_audit_changes 构造 audit_refresh_checks 时用 [SQLAlchemy 的 CTE.prefix_with](https://docs.sqlalchemy.org/en/20/core/selectable.html#sqlalchemy.sql.expression.HasCTE.cte) 仅在 PostgreSQL 加 [MATERIALIZED](https://www.postgresql.org/docs/18/queries-with.html#QUERIES-WITH-CTE-MATERIALIZATION)。清单仅含原来的资产名与检查名，单项样本 1 行，全批 353 行，同一条语句内使用，随语句结束释放。SQLite 隔离测试保持原语法。增加两个方言的编译断言，在原读写和超时边界下分别对单项、全批再执行一次 EXPLAIN ANALYZE，核实实际索引条件、过滤行数及耗时。对照旧查询可完成的相同小范围和正式日报重放，每个输入一条查询，验证失败或中断均按第 32.2 节处理。

<a id="audit-change-index-acceptance"></a>
### 32.5 12 月 18 日只读验收（2026-12-20）

对同一份[正式日报](http://127.0.0.1:3000/runs/3672aee8-797d-4901-9bb5-c59bda8eaf41)重放第 32.1 节的观察时刻。正式连接核实只读开启、超时 10 秒。以下为不同调用的实测，缓存和当时负载可能不同。

| 范围 | 旧查询 | 最终查询 |
| --- | --- | --- |
| 171 个资产、172 个资产与分区组合，EXPLAIN ANALYZE | 10.135 秒收到超时，未取得执行耗时 | 执行 2,605.024 毫秒，规划 4.609 毫秒，返回 0 行 |
| 每日涨跌停价格 Raw，EXPLAIN ANALYZE | 执行 39.072 毫秒，检查索引返回 718 条、过滤 1 条，该节点读入 740 个共享缓冲块 | 执行 3.775 毫秒，仅定位 1 条，因时间不符过滤，该节点读入 4 个共享缓冲块 |

全批有分区的 157 次查找使用 idx_events_by_asset_partition，无分区的 15 次使用 idx_events_by_asset。找到 169 次适用发布，检查按发布与清单匹配后执行 347 次索引查找，索引条件同时含资产、检查名和物化编号。这些是同一条 SQL 的内部操作。整条语句命中 2,088 个共享缓冲块、读入 1,428 个，临时块读写均为 0。没有把索引循环次数当成数据库往返次数或物理磁盘读取量。

直接调用 find_audit_changes 一次用时 653.177 毫秒，返回空映射。复用同一份汇总调用 _report_refresh_request 一次用时 47.693 毫秒，无刷新请求。东方财富板块成分复查的 _inputs_changed 另查 5 个资产、6 个组合，用时 34.452 毫秒，无变化。三次各执行一条变更查询。读取汇总和核对交易日历不计入这三次耗时。交易日历按既有逻辑返回 11 月 1 日至 12 月 31 日共 61 个自然日，确认 18 日开市，资产提醒候选 0 项。

对照修改前的 87571fb92，每种输入新旧各一次。无变化的每日涨跌停价格 Raw 都返回空。将该行观察时间设为 18 日 09:05:31、截止设为 09:05:33，两者均仅返回该资产在 09:05:31.939950 的发布。将同花顺个股资金流向 Raw 观察时间设为 20 日 20:00:48，两者均返回 20:00:48.976687 完成的检查，未因发布早在 18 日而遗漏。时间均为北京时间，与正式日报的发布时间和检查时间逐一核对。上述观察时间只在内存中调整，未写回正式日报。旧版全批超时，无全批新旧逐行实测对比，完整范围对照第 31.7 节的正式结果。

### 32.6 日报与飞书联合回归

最初新增的 12 个针对性用例在修改前 9 个失败、3 个通过。修改后全部通过。进一步发现单资产计划退化后，在[日报查询测试](../../orchestrator/tests/test_daily_data_audit_evidence.py)增加 PostgreSQL 检查清单的编译断言，验证先失败再通过。临时 DG 实例验证有分区和无分区混查只发一条 SQL，包含绑定旧发布且在替换后才到达的检查反例。SQLite 只验证结果和语法，实际索引选择见第 32.5 节。

最终使用 orchestrator 现有环境执行 tests/test_daily_data_audit_*.py 以及飞书运行状态、同花顺板块成分、涨跌停榜单、板块日线和板块指数相关测试，510 项全部通过，耗时 178.60 秒。包含隔离定义加载、回执分类、38 项账本成员留存和[飞书卡片验收](./dagster-daily-data-audit-feishu-notification-low-level-design-v1.md#audit-card-acceptance)。修改的 6 个 Python 文件 Ruff 默认规则和 src、tests 的致命错误检查均通过。未启动正式任务、重载代码位置、修改正式账本或试发飞书。

## 33. 覆盖检查引用去重（2026-12-24）

summary.py 的通用行生成已为 ETF 日线 Silver 收录覆盖检查，基金日线共用判断再次附带资产名加入，比较整条字典会重复。按证据类型和记录编号识别同一条，Raw 仍保留指向 Silver 的引用。财势 DataAuditPage 对旧报告同一条检查只展示一次，输入列表按实际版本及范围区分，保留不同检查、不同范围。固定单行证据一次遍历，不增加查询。回归覆盖同编号有无资产名、不同编号、历史详情和输入列表。正式刷新中断和三天逐行核对按[日线 LLD](dagster-etf-daily-data-onboarding-low-level-design-v1.md#fund-auto-1224)办理。

**正式记录。** 12 月 21 至 23 日原日报每份 ETF 日线 Silver 各重复一次，基金日线 Raw 各显示一次。修复后按两项资产刷新的三份日报和财势详情都只引用同日新检查一次，原更新状态、输入版本、其他 178 行未变。每日齐备 161、待核实 2、确认缺口 0、不适用 17。检查告警保留的依据见[三日正式验收](dagster-etf-daily-data-onboarding-low-level-design-v1.md#fund-auto-results-1224)。

<a id="fund-min-history"></a>
## 34. 区分历史分钟线和交易所证据

按[三日步骤和验收预算](dagster-etf-daily-data-onboarding-low-level-design-v1.md#fund-min-history)实施。fund_daily_coverage 对分钟线引用增加来源，校验日期、类型、代码和零成交状态。原交易所记录沿用既有格式。summary._fund_daily 使用同版检查的引用分组计数，分别显示原因和输入来源，沿用事实编号与版本。无效元数据仍待核实，缺少不与待核实混计。沿用现有接口和页面，不新增逐只查询。每个交易日定向重算两行，检查其余 178 行和上节检查去重规则，失败只续跑未完成阶段。

正式验收从 DG 读回[三个新版本](dagster-etf-daily-data-onboarding-low-level-design-v1.md#fund-min-history-results)。逐日对比 180 行，每次仅基金日线 Raw 和 ETF 日线 Silver 两行变化，原更新状态和行情版本未变。三日各有 161 项齐备、17 项不适用、2 项待核实、0 项已确认缺口。逐日核对例外引用、剩余代码和原因，两层显示相同的 55、41、41 条历史分钟线判断。隔离进程使用财势真实读取逻辑连接正式 DG，替代登录依赖，三份列表均为 ready，六份指定版本详情的齐备性与版本字段逐项吻合，覆盖检查各出现一次。本轮没有浏览器登录态验收。

<a id="fund-dec-remaining"></a>
## 35. 管理员决定和停牌的展示

按[补充设计](dagster-etf-daily-data-onboarding-low-level-design-v1.md#fund-dec-remaining)执行和验收。fund_daily_coverage 仅传递已核实来源的引用，summary._fund_daily 依据引用分别显示数量和输入，盘后未核实的决定不得标成交易所确认。全日停牌继续使用 confirmed_business_fact_versions。两层只扣一次。接口和页面沿用已有原因及例外明细，不触发新查询。

三份日报分别只更新目标两行，逐日其余 178 行完全一致。每份均为 163 项齐备、17 项不适用、缺口及待核实各 0。两层分别列出分钟线判定 55、41、41 只，以及管理员决定 1、4、5 只，明确盘后成交未核实。21 日按停牌引用 159895.SZ 一次。通过财势真实读取逻辑连接正式 DG，隔离进程仅替代登录依赖，三份列表就绪，六份指定版本详情的齐备性和版本逐项吻合，每份只引用一次该日覆盖检查。[运行编号](dagster-etf-daily-data-onboarding-low-level-design-v1.md#fund-dec-remaining-results)


## 2026-12-25 数据盘重挂载后的版本核验

重算时，通用指数分钟线核对独立审计中的目标和输入摘要，同花顺涨跌停榜单核对两层摘要及其输入。股票快照、分钟线须核对实际消费的上游发布。禁止用当前快照取代历史输入。适用[统一方案](dagster-lake-file-version-plan-v1.md)和[文件版本 LLD](dagster-lake-file-version-low-level-design-v1.md)，仅覆盖本处跨运行的设备号判定。历史执行结果不变。
