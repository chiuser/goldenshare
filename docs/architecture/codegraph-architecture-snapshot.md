# CodeGraph 架构快照

初始生成：2026-08-22；局部复核：2026-09-16（交易助手 M7 通知发送装配）；M3 局部复核为 2026-09-13，QTF 为 2026-09-10。2026-10-02 局部复核：anns_d P2 执行合同与 Ops 恢复/进度。2026-10-07 局部复核：数据中心Q2来源读取/共享搜索与Q3原生PG执行装配。索引根：`/Users/congming/github/goldenshare`。

这是代码入口快照，不是规范或全仓合规证明。未逐项重验的历史链路不能据此认定今日生产状态；下方既往工具记录保留原阶段含义。目录与依赖规则统一见[子系统架构基线](./subsystem-boundary-plan.md)，工具流程见根 AGENTS；不在此维护易过期的索引规模。

## 模块分层

### 生产后端：`src/`

当前后端主结构仍按根规则收敛为：

1. `src/foundation/**`：数据基座。事实源是 `src/foundation/datasets/**` 的 `DatasetDefinition`，执行计划是 `src/foundation/ingestion/**` 的 `DatasetExecutionPlan`。源请求、normalizer、writer、DAO、模型和 serving 发布都在这一层。
2. `src/ops/**`：运维治理与 TaskRun 主链。包括 Ops API/query/service、runtime dispatcher/worker/scheduler、TaskRun 观测、manual actions、freshness、schedule、probe、dataset cards。
3. `src/biz/**`：对上业务 API 与查询服务。当前包含 quote、market、realtime，以及 `src/biz/api/wealth/**` 的财势乾坤行情系统 API。
4. `src/app/**`：组合根。`src/app/api/v1/router.py` 聚合 auth、Ops、Biz、Wealth 与 QTF API；`src/app/web/app.py` 是 Web 应用装配入口。
5. `src/platform/**`、`src/operations/**`：legacy 冻结目录，不承接新主实现。

2026-11-16 Prod股票复权周/月线阶段2源码：两条Definition启用共同`stock_period_adj_policy`；`DatasetActionRequest`增加处理用途及独立业务交易日输入，resolver归一化D→P。原Ops探针/TaskRun/OperationsWorker进入Foundation的planning→capture→delivery，逐单元同事务提交Raw、整行选择后的Serving及业务完成事实；Ops观察使用独立连接。人工Serving发布也从Raw候选重选并共用本频事务锁。Quote继续直接读唯一周期Serving；周期日期审计和freshness按自然周期归属，当期完成日另从业务事实显示。CodeGraph search/impact（DatasetActionRequest、builder、freshness）及sync/status与直接源码核对入口、跨层方向和消费者；没有Foundation反向依赖，也没有新worker/服务。阶段2PG18及接口/浏览器验收证据、管理员忽略16/18差异且不重复测试的决定见[原LLD13.28](../datasets/stock-weekly-adj-refresh-low-level-design-v1.md#1328-阶段2开发与独立复核记录)；生产未切换。阶段3已扩展同一具名合同：人工股票历史、准确撤回及组合维护使用无日期和明确范围；自动历史按相邻交易日复权因子，在原业务表分别保存草稿、同事务冻结两份分频计划，之后独立执行和恢复。原自动任务绑定当期/历史两个从属Probe，按用途和业务日防重；新增source历史参数仍只在request builder生成，纯撤回不下载。验收及独立审计见[原LLD13.29](../datasets/stock-weekly-adj-refresh-low-level-design-v1.md#1329-阶段3开发约束与验收记录)，未新增表、worker或服务，未改变依赖方向。

2026-11-16阶段4清退旧`weekly-adj-plan-correction`命令及其CLI包装/实现，原周线更正事实、DAO和历史恢复合同保留；新合同使用原维护API和OperationsWorker。失联任务收尾覆盖本功能生成计划期间的现有节点键、冻结合同及进度记录，使TaskRun和活动节点同步终态。正式API→真实客户端/分页→隔离PostgreSQL→Quote的串联、取消/真实进程退出/续跑和双Probe验收见[原LLD13.30](../datasets/stock-weekly-adj-refresh-low-level-design-v1.md#1330-阶段4串联验收设计与记录)。CodeGraph callers/impact/explore及sync/status与直接引用补核CLI、调度、Foundation和Quote；无依赖方向变化，生产切换仍未执行。

### 独立产品域：`qtf/`

QTF 已进入受控 Python 包发现；只依赖自身与 Foundation，由 App 装配，Ops 不导入 QTF。当前入口：

```text
/api/v1/qtf（src/app/api/v1/qtf.py）
  -> QTF application / persistence / Prod 只读 adapter
Run 启动意图 -> App QtfTaskRunIntentStager -> Ops TaskRun
独立 QTF lane -> App QtfTaskExecutor -> SectorExperimentExecutor
  -> QTF 业务 session；Ops 进度经独立 session 观察
```

核验点：`pyproject.toml`、`src/app/runtime/ops_worker_factory.py`、
`src/app/runtime/qtf_task_executor.py` 与依赖矩阵测试。基础链存在不等于回测结果能力完成：旧 M4 合同仍在，简化方案待实施；九个当前 API 和未来能力边界见 [QTF LLD 实现地图](./qtf-quant-platform-low-level-design-v1.md#implemented-map)。不据本快照推断生产表为空或 worker 今日运行状态。

### 数据运营后台：`frontend/`

`frontend` 是独立 React/Vite 运营后台前端。当前主入口在 `frontend/src/main.tsx`，应用装配在 `frontend/src/app/**`，页面集中在 `frontend/src/pages/**`。Task Center、Dataset Audit、Realtime Config/Monitor 等页面消费 Ops API，尤其依赖 `/api/v1/ops/task-runs*`、`/api/v1/ops/manual-actions*`、dataset cards、freshness、schedule 等契约。

### 财势乾坤行情系统：`wealth/`

`wealth` 是独立行情系统前端，不共享运营后台 Shell。入口为 `wealth/src/main.tsx` 与 `wealth/src/app/App.tsx`，当前通过 `AuthProvider -> WealthRouter` 装配市场总览、股票详情和指数详情。共享 API adapter 是 `wealth/src/shared/api/wealthApiClient.ts` 的 `wealthFetch`，它负责鉴权请求和 401 刷新令牌。股票与指数日线分别通过 `StockChartWorkspace -> DetailChartWorkspace`、`IndexChartWorkspace -> DetailChartWorkspace` 组合；领域 adapter 保留各自文案和数据映射，共享引擎承载四面板、visible range、crosshair、tooltip 定位和 null-safe series。指数趋势通道以 `TrendChannelPanePrimitive` 附着在共享主图 series，不进入股票 adapter。

后端对应入口在 `src/biz/api/wealth/market/**`，统一挂到 `/api/v1/wealth/market/**`。

股票和指数日线通过原有 App 装配调用共享包的 `TechnicalIndicatorService`。指数历史识别和下一根预判使用同一份 `XxmCalculator`，预判求解留在 Biz。共享包位于 `packages/technical_indicators/`，DG 可在自己的环境独立安装该包。本地股票日线、指数周月线和股票及指数分钟分页经 App 使用 `calculate_with_source()`，仅以截止时间和 `latest_rows` 决定目标页。股票历史以 DG 实际可用行情为边界。量化结构的完整历史读取有独立入口和预算。 [读取优化 LLD §14–15](technical-indicator-read-optimization-low-level-design-v1.md#minute-page-limit-lld) [共享包 LLD](calculation-operator-shared-package-low-level-design-v1.md)

### 正式 Dagster 数据湖：`lake_console/`

`lake_console/orchestrator` 是当前正式 Dagster 工程，不是生产 Ops 子系统或 Web app。
旧 frontend/backend、Kopia、专属测试及旧入口已在 2026-09-05 M6 同轮清退，不再列作当前架构节点。

1. `orchestrator/definitions.py:defs` 通过 load_from_defs_folder 加载 assets、checks、jobs、sensors、run contracts。
2. `orchestrator/defs/paths.py` 决定正式 Lake 三层与独立 staging 根，不使用旧 config.local.toml 或 Kopia。
3. reports 和两项 ClickHouse bin 工具保留；本机 ignored 环境不作为可用的旧产品入口。

2026-11-11 股票复权周/月线第5阶段源码更新：当期Raw由`stock_period_update.deliver_asset`按自然周五/自然月末单点取全市场数据，Silver消费真实Dagster运行中的完整交付。`raw_stock_period_history_repair_job`保留自动复权因子变化两频回刷，并接入`stock_period_history_cli maintain`人工指定历史、明确记录键撤回及可选源刷新；三种意图共用现有运行参数和原生交付，自动sensor仍只生成复权因子变化意图。独立退市清理保持按频率执行。旧混合日更、共享待办、全局历史索引、建库交接和旧周线事件job/op/config及四个停用CLI已从源码清退；首次建库只使用其本次源/COPY/候选/写后记录恢复，Raw事件改按集合核对、补缺与精确绑定，Silver仍读取原审计报告。CodeGraph explore/impact/callers及直接源码搜索覆盖CLI、Config/builder、op、源/IO和Raw/Silver消费者；无Prod、前端或API迁移。此处记录源码入口变化，正式部署、切换和写湖未执行，阶段验证与独立审计见[周月线LLD第13.17节](../../lake_console/docs/design/dagster-stock-weekly-alternate-source-raw-backfill-low-level-design-v1.md#stock-period-stage-five-results)。下段保留2026-10-16历史快照，不能作为当前链路。

2026-10-16周/月Raw链路为asset→stock_period_update→stock_period_history→HTTP source/列式组装，保留原asset/job/check/分区身份。已完成确认步骤1、2：DG局部环境配置/HTTP，移除Prod Settings导入及误增依赖声明（不卸载环境包）；v2逻辑意图与CLI/event消费者统一校验，失败回包有界留证；当前/历史合并候选、范围版本复用及批量验证。相关隔离回归、localhost真实进程与缓存样本通过，均不等于Raw最终验收。2026-10-16第3—5步补齐目标前像、设备/挂载及fsync、运行内增量预算/当前RSS、文件与事件独立恢复、冻结待办及有界交接；CLI新增经批准的handoff，events仍只补事件。检查复用当前真实run或一次CLI真实补报run，不伪造run；外层anchor真实物化/check前不冒记完成。对应隔离回归通过，第6步旧合同收口及第7步Raw最终验收仍后置。两套Raw未正式删除/bootstrap或部署，Silver未开发，R3继续暂停。CodeGraph explore/impact/callers及sync/status与当前代码核对DG入口/直接消费者；不调整Prod业务子系统依赖矩阵。范围、14项原审计及当前交付见[总方案](../../lake_console/docs/design/dagster-stock-weekly-alternate-source-raw-backfill-plan-v1.md)和[共享LLD](../../lake_console/docs/design/dagster-stock-weekly-alternate-source-raw-backfill-low-level-design-v1.md#step12-delivery)。

## 关键调用链

### 生产 Web/API 装配链

```text
src.app.web.run
  -> src.app.web.app
  -> src.app.api.router
  -> src.app.api.v1.router
  -> src.ops.api.router
  -> src.biz.api.* / src.biz.api.wealth.*
```

`src/app/api/v1/router.py` 是当前 API 聚合点：它包含健康检查、auth/admin、Ops API、quote/market/realtime，以及 Wealth market 模块与 App 装配的 QTF 管理员 API。

### 交易助手 M3 业务核算主链

`src/app/web/lifespan.py` 调用 `trading_assistant_lifespan`。App 先只读验证私有表结构，再创建专属单线程／连接资源及协调循环；核算、补日、历史来源核对各执行一个有界单元轮转。`CalculationWork` 从业务 `Recalculation` 领取账户目标，经 `GenerationExecution`／`GenerationDispatch` 冻结日历、费用及行情依据，逐页核算并封存日结果，最后通过直接日期清单和发布回执更新账户指针。未受影响历史只在核验兼容后由 `PrefixReuse`／`GenerationReferences` 引用原封存结果，不递归串接旧代次。

依赖保持 App → Biz → Foundation；不调用 Ops／TaskRun，不增加服务、共享池配置或反向依赖。请求侧与核算侧使用不同连接资源，进度 API 只读当前目标的业务检查点。源码接线已在隔离 PostgreSQL／应用生命周期验证，不能据此认定正式环境已迁移或启动。CodeGraph query／impact 已核对 CalculationWork、CutoffDiscovery、GenerationSteps 和 lifespan 的调用方，并补读实现及测试；具体产品口径与验收状态以[交易助手原技术方案](../../wealth/docs/pages/trading-assistant/trading-assistant-implementation-design-v1.md)为准。

### 交易助手 M7 飞书发送主链

同一 App 生命周期加载部署密钥、装配 `RobotCommandService` 和 `run_notifications`。Biz 的 `RobotTestDispatcher` 与 `NotificationDispatcher` 共用发送传输及数据库机器人间隔；先提交领取／实际配置版本／业务正文，再离开数据库事务执行网络请求，最后回写原尝试。已开始项退出后只核定 UNKNOWN，不重新领取；明确失败的主动重试通过既有 NOTIFICATION 写入范围接纳。机器人配置本身是单事务保存，不接保存恢复。App 停止时先禁止新领取，再等在途单元退出，最后释放资源。

前端 `RulesWorkspace`／`StockRuleEntry` 复用 `RobotConfigurationDialog`，规则详情接 `NotificationDetailDialog`；通知链接进入本人规则详情，不携带凭据。依赖仍为 App → Biz → Foundation，不复用 Ops 全局机器人。新增部署依据为密钥文件路径和 Wealth HTTPS origin，不能从浏览器 Host 推断。CodeGraph impact 已覆盖 `RobotConfigurationStore`、`RuleRobotAccess`、`WriteProtocol`、`StockDetailQueryService` 和 `NotificationDispatcher`，动态注入和前端合同另读源码并经隔离 API／浏览器验证。真实飞书及生产状态不由本快照证明。

### TaskRun 数据维护主链

```text
frontend task center
  -> /api/v1/ops/manual-actions* 或 /api/v1/ops/task-runs*
  -> src.ops.services.task_run_service / manual_action_service
  -> src.ops.runtime.worker
  -> src.ops.runtime.task_run_dispatcher.TaskRunDispatcher
  -> DatasetActionResolver.build_plan
  -> DatasetMaintainService.maintain
  -> IngestionExecutor.run
  -> source_client.fetch
  -> normalizer.normalize
  -> writer.write
```

CodeGraph 确认 `TaskRunDispatcher._dispatch_dataset_action` 会从 TaskRun 构造 `DatasetActionRequest`，调用 `DatasetActionResolver(session).build_plan(action_request)`，创建 `TaskRunNode`，保存 `plan_snapshot_json`，再进入 `_run_dataset_action_plan`。

`_run_dataset_action_plan` 创建 `DatasetMaintainService`，把 `_plan` 与 `_action_request` 传入 `maintain`。因此 TaskRun 只承载用户或调度意图；计划归一化仍由 `DatasetActionResolver` 负责。

`IngestionExecutor.run` 根据计划选择普通 unit、并发抓取或显式 opt-in 的 staged-stream 路径，以及公告 Definition 显式选择的 announcement-stream 路径，不是统一的串行 fetch/commit 循环。普通业务提交、Raw/Serving 两阶段与 staged 分页的边界见[执行计划基线](./dataset-execution-plan-refactor-plan-v1.md)，以 `executor.py`、`writer.py`、`staged_stream.py` 为实现证据。进度报告不能替代业务提交事实。

公告专项路径由 `announcement_scope.freeze_execution` 冻结 execution_token、范围和策略摘要，Ops 保存意图并由 resolver 校验显式恢复。`announcement_stream.run_announcements` 按自然日流式抓取、500 行短事务保存，末批与业务凭证同事务；请求预算独立预占，TaskRun 观察不成为恢复依据。Tushare `call_bounded` 复用现有认证/限速，调用进程可被取消/期限终止。Foundation 不引用 Ops，其他数据集通用路径不变；本地验收及 Prod 未部署边界见[公告同步 LLD](../datasets/anns-d-sync-low-level-design-v1.md#12-p2-实现消费者与验收对账2026-10-02)。CodeGraph query/impact 与当前源码补核覆盖 executor、resolver、source、dispatcher/worker、API/手动表单；sync/status 已复核。

2026-10-10复权周线P1增加 `ingestion.execution_scope` 作为具名冻结合同分派入口：resolver先冻结，再生成带稳定批次身份的unit；TaskRun受理/恢复保存原意图，dispatcher按合同提取独立观测timeout。P2已绑定注册Definition；resolver只读解析因子/欠账和原批恢复，unit_planner消费冻结business_plan，executor按具名策略进入stock_weekly_adj_execution，单发布锁后持久化plan；writer调用stock_weekly_adj_delivery，在短事务中提交Raw/Serving、输入键读回和receipt，全部unit完成才闭合。TaskRun查询投影typed weekly_adj_progress，由现有详情组件消费；独立观测失败不回滚业务。真实隔离PG已验证迁移、锁、取消/进程退出续跑与终态；本轮修复worker._finalize_task_run对具名周线合同保留已提交进度并同步活动node终态，公告及其他任务语义不变。CodeGraph explore/impact追到_run_started_task_run、run_next/run_task_run并核验实际独立观测/API消费者。正式迁移/部署未执行；2026-10-11日期误判纠偏及两历史周全市场隔离对账通过，日期纠偏已提交12f5ddde；内存优化隔离执行达到单进程256MiB目标，进程树总量另列，正式性能/环境及页面验收待完成，详见周线LLD §13.7。公告快照不纳入周线默认字段，既有合同及消费者保持。CodeGraph explore/query/impact覆盖共享模型、resolver/planner、TaskRun、排程及call_bounded调用链，动态注册/SQL/前端消费者另外读源码；P2增加explore/impact覆盖执行分派及进度API/前端链；实现与未验边界见[周线LLD §13](../datasets/stock-weekly-adj-refresh-low-level-design-v1.md#p2-implementation)。依赖矩阵不变。

### 指数日线当日首次自动补漏（2026-11-12）

当日首次审计由 `OperationsScheduler.run_once -> IndexDailyCompletenessReconciliationService.enqueue_due_audits -> DateCompletenessRunCommandService.create_system_run` 在上海时间 19:00 后创建；查询已持久化的当天成功普通维护任务，等待同日处理中维护和审计结束，并以既有晚间系统审计记录避免重复。随后由 `DateCompletenessAuditWorker -> IndexDailyCompletenessRepairService -> TaskRunCommandService` 重新查缺、分类并按原批次创建标准维护任务。repair service 同时阻止旧系统审计在当天 19:00 前派生首次补漏。

`TaskRunCompletionWorker` 仅刷新状态投影和发送通知，删除了直接创建当日审计的调用及专用方法。CodeGraph explore/callers/callees/impact 与当前代码补核覆盖 scheduler、完成 Worker、审计/补漏、TaskRun 字段、API/前端只读消费者及相关回归；依赖方向、API/CLI、Foundation 执行链和下一交易日早晚阶段不变。方案、性能依据和未部署边界见[指数日线原方案 §8](../ops/ops-index-daily-completeness-reconciliation-plan-v2.md#8-2026-11-12-当日首次自动补漏推迟至-1900方案与-lld)。

### 公告一次性身份迁移入口（2026-10-02）

2026-10-02 公告保存规则改为完整源记录相等才忽略重复。旧身份迁移维护动作及执行器、离线脚本清退；日常同步通过既有 DatasetExecutionPlan -> announcement_stream -> DatasetWriter -> AnnsDDAO 批量 INSERT ON CONFLICT DO NOTHING。App 不再注册迁移执行器，Foundation 依赖方向不变。CodeGraph query/impact 覆盖 transform、DAO、旧迁移调用方，源码补核 writer、stream、worker、catalog 与下载器，详见[公告LLD当前口径](/Users/congming/github/goldenshare/docs/datasets/anns-d-sync-low-level-design-v1.md)。

### DatasetDefinition 到运营前端的契约链

```text
src.foundation.datasets.definitions
  -> DatasetDefinition
  -> src.ops.queries.manual_action_query_service
  -> /api/v1/ops/manual-actions
  -> frontend/src/pages/ops-v21-task-manual-tab.tsx
```

`ManualActionQueryService` 读取 `list_dataset_definitions()`，把 `DatasetDefinition.date_model` 转成 `time_form`，把 `input_model.filters` 转成前端可用的 filters。运营前端手动任务页根据这些字段渲染时间控件和参数控件。

这意味着修改 `DatasetDefinition.date_model/input_model/capabilities` 时，必须同时审计 manual actions、catalog、workflow、resolver/unit planner、request builder、freshness、dataset cards、snapshot rebuild、date completeness audit、自动任务日期策略、前端时间控件、相关测试与文档。

### Wealth 行情系统 API 链

```text
wealth/src/shared/api/wealthApiClient.ts:wealthFetch
  -> wealth feature API
  -> /api/v1/wealth/market/**
  -> src.biz.api.wealth.market.*
  -> src.biz.queries.wealth.market.*
  -> src.foundation.models.core/core_serving/core_serving_light
```

指数详情前端链为：

```text
MarketOverviewPage / TopMarketBar
  -> buildIndexDetailPath
  -> WealthRouter
  -> IndexDetailPage
  -> useIndexDetailController
  -> index-detail page-init / kline
  -> 000001.SH 时并行读取既有 quote trend-channel
  -> IndexChartWorkspace / IndexInfoRail
```

`wealthFetch` 是 Wealth 前端真实 API 模块的共享 adapter。CodeGraph 显示它被 market overview 的 breadth、context、indices、leaderboards、limit-up、money-flow、news、sectors、style、summary、turnover，以及 index detail 的 page-init、kline、weights、SSE-only trend 客户端调用。

### Lake → 当前业务 API 链（M6 保留）

```text
正式 Dagster Lake 文件
  -> src.foundation.clients.local_lake Readers
  -> Biz 查询服务与 API
  -> Wealth 股票／指数详情页面
```

保留 StockMins、MajorIndexMins、StockNineTurn、IndexNineTurn、MajorIndexTurnover、
StockDailyTrendChannel 六类 Reader；对应分钟行情、分钟九转、成交额洞察、日线趋势通道。
它们不经过旧 Console API。生产 Ops 的 dataset_status_snapshot 是独立观测链，也继续保留。

### Dagster 新湖编排链

```text
lake_console/orchestrator/src/orchestrator/definitions.py:defs
  -> load_from_defs_folder
  -> orchestrator/defs/assets
  -> orchestrator/defs/checks
  -> orchestrator/defs/jobs
  -> orchestrator/defs/sensors
  -> orchestrator/defs/run_contracts
```

`orchestrator/defs/**` 包含 stock_basic、stock_daily、stk_mins、adj_factor、index_daily、market_breadth、ClickHouse serving 等资产、检查、任务、传感器和 run contract。

DC 板块三类 Raw 入口共用 `DcBoardSourceFreezeConfig`、`dc_board_source_freeze.py` 的完整源观察/稳定确认/提升前复核；`dc_board_quote_coverage.py` 提供有界历史存在性证据，Raw/Silver daily 核心 check 和物理 readiness 共用分类并记录覆盖 metadata。物理检查不调用源接口，正式 writer 负责源确认；候选通过 `io/dc_board_candidate.py` 放入独立 staging 并同文件系统原子提升。核心 check 注册、业务/API 与指标公式不变；详见[行情可用性 LLD](../../lake_console/docs/design/dagster-dc-board-quote-availability-low-level-design-v1.md)。

停牌日更由 `assets/suspend_d.py::write_silver_stock_suspend_daily_partition` 读取 Raw 与固定 Silver 确认事实，在独立 staging 校验并原子提升；当前不读取旧 CSV。固定确认事实与日更资产的发布/检查边界见[停牌专项 LLD](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-stock-suspend-confirmed-facts-low-level-design-v1.md)。S0–S5、实际日期/行数、临时产物清理和事故核验只保留在该 LLD 的最终对账与历史章节，避免本快照维护第二份运行日志。

### 分钟历史 CLI（2026-09-05 M2A / M2B / M3）

以下是人工离线入口，不新增 job/sensor/asset，不由页面或 API 触发。模块都位于
`lake_console/orchestrator/src/orchestrator/defs/bootstrap/`：

| 当前入口 | 保留命令 | 调用的业务模块 |
|---|---:|---|
| `stk_mins_silver_history_cli.py` | 5 | `stk_mins_silver_history`、`stk_mins_silver_bootstrap_events` |
| `stk_mins_qfq_history_cli.py` | 5 | `stk_mins_qfq_history`、`stk_mins_qfq_bootstrap_events` |
| `stk_mins_qfq_derived_history_cli.py` | 5 | `stk_mins_qfq_derived_history`、`stk_mins_qfq_derived_bootstrap_events` |
| `stk_mins_qfq_macd_kdj_history_cli.py` | 6 | `stk_mins_qfq_macd_kdj_history`、`stk_mins_qfq_macd_kdj_baseline_events` |

共享 `stk_mins_history_cli_contract.py` 只负责参数注册、CSV/partition 解析和读取已注册 Silver 分区，
不扫描 Lake、不写数据或事件。CLI 不再直接依赖旧 migration；canonical QFQ 六阶段
入口仍是独立的 `stk_mins_qfq_canonical_history_cli.py`，不合并进上述 21 命令。
原混合 CLI 已在 246 组同输入双跑通过后删除，不提供兼容入口；旧 migration 主体在 M3 确认现行消费者清零后删除。
旧 Console 已在 M6 清退；以上正式 CLI 和当前业务模块全部保留。

M2B 已分离 Silver CLI 的 Raw 输入 / Silver 输入 selector，去掉批准的旧 option；baseline CLI 先校验单日范围，再调用原 report。report 入口复核同一范围，且在一次 planner 返回后、文件审计与 event writer 前检查实际分区是请求当天。文件计算、check/event payload、其它 CLI 和多日只读 planner 不变；未引入新服务或跨域依赖。

M3 删除旧 `stk_mins_migration.py` 及其旧测试；当前 helper、Raw checks/readiness、identity-map asset 与上述四 CLI 保留。两条仍有效的零价格测试样本迁到当前 Raw check。M4 单独核清依赖后删除 generic old-lake adapter、specs/executor 和两个旧 adj-factor event 模块；仍在用的 Raw 恢复工具保留并重构，不能套用旧 migration 的零引用结论。

### 单日五频 Raw 离线恢复（2026-09-05 M4）

```text
stk_mins_raw_replace_from_prod_cli.py plan/apply（人工维护窗口）
  -> stk_mins_raw_replace_from_prod（生产库只读 source + 当前股票池 + 旧目标指纹）
  -> 正式 staging：日期/UUID 的 plan、五频 candidates、audits、checkpoint
  -> 所有候选审计通过后逐文件 os.replace 到正式 Raw
  -> 目标完整复核 + checkpoint verified -> 五频完成报告
```

该入口仍不接入页面/API/job/sensor；不写业务数据库或 Dagster event，不做备份、整体回滚或自动换 run。
中断后按同 run 的目标/候选物理指纹续跑；部分提升后候选丢失是人工停止点。只有单文件原子性，没有
五文件事务；操作前须人工协调同日 writer，未引入常驻服务或锁文件。

清退时的 catalog/CLI 数量、逐文件迁移、M4 隔离回归与 M8 精确清单统一见[清退 LLD](/Users/congming/github/goldenshare/lake_console/docs/design/legacy-lake-console-kopia-old-lake-bootstrap-retirement-low-level-design-v1.md)；历史数量不作为当前目录规模。恢复工具存在不等于本轮获准写湖。

## 关键 Contract 与 Adapter

1. `DatasetDefinition`：位于 `src/foundation/datasets/models.py`。核心字段包括 identity、domain、source、date_model、input_model、storage、planning、normalization、capabilities、observability、quality、transaction、completeness。
2. `DatasetExecutionPlan`：位于 `src/foundation/ingestion/execution_plan.py`。由 `DatasetActionResolver` 生成，承载 source、planning、writing、transaction、observability 和 units。
3. `DatasetActionResolver`：位于 `src/foundation/ingestion/resolver.py`。负责按 `DatasetDefinition.date_model.input_shape` 归一化时间输入，并生成 plan。
4. `DatasetUnitPlanner`：位于 `src/foundation/ingestion/unit_planner.py`。负责 anchor、universe、enum fanout、分页和 request builder 解析。
5. `request_builders`：位于 `src/foundation/ingestion/request_builders.py`。源接口参数只能在这里生成或通过这里的 builder 生成。
6. `DatasetSourceClient.iter_pages` / `StagedStreamPublisher`：位于 `src/foundation/ingestion/source_client.py` 与 `src/foundation/ingestion/staged_stream.py`。前者提供通用逐页读取，后者只为 Definition 显式 opt-in 的 staged DAO 持有专用连接、锁和事务；页级 stage commit 不改变 unit 级业务提交边界。
7. `TaskRunDispatcher`：位于 `src/ops/runtime/task_run_dispatcher.py`。负责 TaskRun 到执行链的运行时分派、节点、issue、plan snapshot 和 summary。
8. `ManualActionQueryService`：位于 `src/ops/queries/manual_action_query_service.py`。把 DatasetDefinition 与 workflow definition 投影为运营前端可提交的 manual actions。
9. `wealthFetch`：位于 `wealth/src/shared/api/wealthApiClient.ts`。Wealth 前端共享鉴权 API adapter。
10. `local_lake` Readers：位于 `src/foundation/clients/local_lake/**`，读取正式文件，不依赖旧 Console。
11. `orchestrator.definitions.defs`：位于 `lake_console/orchestrator/src/orchestrator/definitions.py`。Dagster defs-folder 装配入口。

## 风险点

1. `DatasetDefinition` 影响面大。CodeGraph impact 显示它影响 Ops action catalog、manual actions、dataset cards、freshness、task run query、schedule、probe、dispatcher workflow、架构护栏和多组测试。修改前必须做全量消费者审计。
2. `TaskRunDispatcher` 是执行观测主链。CodeGraph impact 显示它直接影响 `src/ops/runtime/worker.py` 与 `tests/web/test_ops_runtime.py`。修改 dispatcher 时必须同时确认 worker、TaskRunNode、TaskRunIssue、progress、serving light refresh 和异常状态。
3. `frontend` 手动任务页消费的是后端投影后的 `time_form` 和 filters。若后端自行变更字段或选择规则，前端控件会直接受影响。
4. `wealth` 和 `frontend` 是两个独立前端，不共享 Shell 与路由。不能把运营后台组件或视觉规范默认套到 Wealth。
5. 旧 Console/Kopia 已清退，禁止恢复或下沉到正式主链；新 Lake 路径和写入规则仍以根 AGENTS 与 paths.py 为准。
6. 正式 orchestrator、ClickHouse 和生产 Foundation/Biz 的文件消费者继续保留；不能用旧产品零引用结论删除这些在用模块。
7. `.codegraph/` 是本地索引产物，已加入根 `.gitignore`，不得提交索引数据库。

## 后续开发入口文件

### 生产后端

2026-12-15 实时采集服务入口调整。CodeGraph explore、callers、impact 及 CLI 别名核对显示，[统一采集服务](/Users/congming/github/goldenshare/scripts/goldenshare-realtime-collector.service) 由 [realtime_entry](/Users/congming/github/goldenshare/src/cli_parts/realtime_entry.py) 在主进程加载原 `src.cli:app`，`realtime-collector-serve` 仍调用 `run_realtime_collector_serve`。请求子进程重载入口时不加载整套 CLI，ETF 循环、指数线程和 API 依赖方向不变。

1. Web 入口：`src/app/web/run.py`、`src/app/web/app.py`
2. API 聚合：`src/app/api/v1/router.py`
3. Ops 聚合：`src/ops/api/router.py`
4. TaskRun runtime：`src/ops/runtime/worker.py`、`src/ops/runtime/task_run_dispatcher.py`
5. TaskRun 服务与查询：`src/ops/services/task_run_service.py`、`src/ops/queries/task_run_query_service.py`
6. Manual actions：`src/ops/services/manual_action_service.py`、`src/ops/queries/manual_action_query_service.py`
7. Dataset facts：`src/foundation/datasets/models.py`、`src/foundation/datasets/registry.py`、`src/foundation/datasets/definitions/**`
8. Ingestion plan/execution：`src/foundation/ingestion/resolver.py`、`src/foundation/ingestion/unit_planner.py`、`src/foundation/ingestion/request_builders.py`、`src/foundation/ingestion/service.py`、`src/foundation/ingestion/executor.py`
9. Wealth backend API：`src/biz/api/wealth/market/**`

### 数据运营后台

1. App 装配：`frontend/src/main.tsx`、`frontend/src/app/router.tsx`
2. API client：`frontend/src/shared/api/client.ts`
3. Task Center：`frontend/src/pages/ops-v21-task-center-page.tsx`、`frontend/src/pages/ops-v21-task-manual-tab.tsx`、`frontend/src/pages/ops-v21-task-records-tab.tsx`、`frontend/src/pages/ops-task-detail-page.tsx`

### 财势乾坤行情系统

1. App 装配：`wealth/src/main.tsx`、`wealth/src/app/App.tsx`
2. API adapter：`wealth/src/shared/api/wealthApiClient.ts`
3. 市场总览：`wealth/src/features/market-overview/**`、`wealth/src/pages/market-overview/**`
4. 股票详情：`wealth/src/features/stock-detail/**`、`wealth/src/pages/stock-detail/**`
5. 详情共享图表：`wealth/src/shared/charts/detail-workspace/**`，当前消费者为 `StockChartWorkspace`

### 正式数据湖

1. Dagster 入口：`lake_console/orchestrator/src/orchestrator/definitions.py`
2. Dagster defs：`lake_console/orchestrator/src/orchestrator/defs/**`
3. 人工维护：上述四项分钟历史 CLI 与独立 Raw 恢复 CLI
4. ClickHouse：`lake_console/bin/lake-clickhouse-start`、`lake_console/bin/lake-prod-clickhouse-tunnel`
5. 当前业务消费者：`src/foundation/clients/local_lake/**` 与 `src/biz/api/wealth/market/**`

## 本次 CodeGraph 调用记录

> 下列是初始快照及历次清退阶段的工具记录，“本次”指各自原执行轮次；保留点时证据，不代表 2026-09-10 重新执行全部专项。今日局部复核范围见文末。

1. `codegraph_status`：确认根索引状态、文件数、节点数、边数。
2. `codegraph_files`：查看 `src`、`frontend/src`、`wealth/src`、`lake_console`、`lake_console/orchestrator/src/orchestrator/defs` 的结构。
3. `codegraph_explore`：分析 API 装配、TaskRun/ingestion 主链、DatasetDefinition contract、运营前端 manual actions、Wealth API、Lake Console sync center。
4. `codegraph_node`：查看 `TaskRunDispatcher._dispatch_dataset_action`、`TaskRunDispatcher._run_dataset_action_plan`、`DatasetMaintainService._run`、`IngestionExecutor.run`、`wealthFetch`、`SyncProfileRunner.run`、`sync_center.start_run`、`orchestrator.definitions.defs`。
5. `codegraph_search`：校正 `wealthFetch`、`SyncProfileRunner`、`lakeApi` 等符号位置。
6. `codegraph_impact`：分析 `DatasetDefinition` 与 `TaskRunDispatcher` 的代表性影响面。
7. `codegraph query DetailChartWorkspace` / `codegraph query StockChartWorkspace`：确认 shared engine、stock adapter、测试与 `StockDetailPage` 消费者。
8. `codegraph impact DetailChartWorkspace`：确认本轮影响局限于 Wealth 图表入口；另用 import 搜索补足 CodeGraph 对 TSX 消费关系的识别不足。
9. `codegraph query/impact IndexDetailPage`、`codegraph query useIndexDetailController`、`codegraph impact buildIndexDetailPath/MajorIndexPanel/TrendChannelPanePrimitive`：确认 M3 新入口、导航消费者、真实请求控制器和趋势 primitive 的影响面；另用 import 搜索补足 CodeGraph 对 TSX import 的识别不足。
10. 清退 M2A：`codegraph_explore/impact` 覆盖 CLI selector/注册分区 helper，`codegraph_callers`
    覆盖 MACD/KDJ rebuild 与其测试消费者；结合 tracked 程序引用补扫核清四份 CLI 测试、static gate，
    未发现 API/前端/调度消费者。此处记录入口重组，不宣称已完成后续迁移主体或旧产品清退。
11. 清退 M2B：`codegraph_explore/impact` 覆盖 Silver selector 和 baseline CLI → report → planner/审计/事件写入；现行 report 运行调用方仅 MACD CLI，共享 planner 的只读消费者保留多日能力。
12. 清退 M3：`codegraph_explore/impact/callers` 覆盖旧 plan、Raw event report 与 Raw audit；全仓 tracked Python AST 和文本引用补扫，正向导入仅旧测试。复核 package exports、当前 CLI、assets/checks/readiness、identity-map、API/前端和构建入口后，删除旧模块与旧测试；不删除现行 Raw check 或泛化到其它适配器。
13. 清退 M4：`codegraph_explore/impact/callers` 覆盖单日 Raw recovery/CLI、旧 spec/executor/events、资产/catalog/tests 与 API/前端消费者；核实指数 Gold 私有 `_DatasetSpec.source_path` 和旧后台通用 callback 是同名误命中，不属于旧适配器调用。结合真实 import、AST 和基线差异删除 13 个旧模块、4 份专属测试；根 `codegraph sync/status` 显示最新（3,182 files / 57,813 nodes / 141,807 edges，点时值），未新建索引。未改变跨子系统依赖方向，正式运行维护窗口需另确认。

14. 清退 M6：codegraph_explore/impact/callers 覆盖旧 Kopia → API/CLI/UI/测试及当前 6 类 Reader 的 Biz/API 消费者。用全仓 2,410 份保留 Python 的 AST 导入、动态导入和 tracked 配置/脚本/TS 引用补扫弥补索引空结果；旧产品删除清单固定为 263 文件。正式运行源码、21 CLI fixture、Foundation/Biz/Ops、现行前端、reports、两项 ClickHouse 工具共 2,140 文件逐内容对照不变。调用图只作静态证据，不代表正式环境已部署或停服。根 sync/status 完成：2,949 files / 53,540 nodes / 129,954 edges，索引最新（M6 点时值）。

## 使用边界

1. 清退已批准范围的完成记录见专项；清单外物理对象没有因本快照获得删除授权。
2. 数据库读取白名单、恢复维护窗口和真实执行需按具体任务核验；本轮未访问生产数据库或正式 DG instance。
3. API 合同与数据集测试回到对应专题和接入模板，不再把已有规范写成新的待拍板事项。
4. 本轮使用 CodeGraph status/query/impact 核查 QTF，并以 router、factory、executor、合同与架构测试补核实际调用；图中同名符号扩散不视为调用证据。没有改变代码、依赖方向或运行合同。

### DG 上市公司公告接线（2026-10-04）

load_from_defs_folder 自动发现 raw_tushare_anns_d、两项同自然日 blocking checks、raw_anns_d_update_job 和默认停止的 raw_anns_d_update_schedule。日执行链为 asset → anns_d_window admission/预算 → anns_d_execution → anns_d_source/anns_d_io → 六字段 Raw；检查读取当日文件和 materialization 引用的交付证据，不重新请求源。Prod 仅历史只读 helper 来源；现有下载器继续消费Prod，本轮未迁移。

CodeGraph query/impact/sync/status覆盖共享metadata/resource/path及新增asset/check/window调用链，并补核catalog和历史补报消费者。没有业务子系统边界或依赖矩阵调整；正式初始化、事件补报和启用未执行，见[公告DG LLD](../../lake_console/docs/design/dagster-anns-d-onboarding-low-level-design-v1.md#15-p2-实现与验收对账2026-10-04)。

2026-10-04 公告P3入口局部复核：bootstrap/anns_d_history_cli → history_plan / history_execution → Prod只读inventory/capture、逐日build及history_audit/promote；仅文件阶段，无Dagster事件。原日更新asset/window/check消费者保持P2合同；新增逐日bootstrap交付checkpoint采用同一day/policy身份供后续check使用。CodeGraph query/impact/sync/status与源码核验通过；无业务子系统依赖矩阵变化。

2026-10-05 公告P4入口局部复核：bootstrap/anns_d_events_cli → event_files（P3月集合proof/P2已交付凭据）→ event_instance/state/events（已有PG、月批事件、独立物化/check/audit）。不调用源、不写业务文件，不替代日asset/job；CodeGraph query/impact/sync/status及源码补核消费者，无跨子系统依赖变化。正式事件样本、全量与启用仍待分阶段批准。

2026-10-26 DG公告范围执行局部复核：schedule以一个RunRequest固定D−7..D+1 → asset调用anns_d_window逐日执行 → anns_d_execution/source/io保持原六字段取源及合并 → asset逐日metadata并一次MaterializeResult → 两个check节点逐日发原生检查事件。execution/budget代替旧admission，不再有整批总期限；仅检查恢复由anns_d_check_targets按实际steps、root_run_id和同日物化选择目标。历史证据读取拆出所需配置，不改原identity/SHA。CodeGraph explore、sync/status与源码补核完成，无跨子系统依赖变化；440项隔离测试及40项子用例通过，未重载或正式执行。详见[公告LLD第14节](../../lake_console/docs/design/dagster-anns-d-onboarding-low-level-design-v1.md#14-本轮实现与测试对账2026-10-26)。

## 2026-10-06局部复核：公告归档DC1

原两个CLI入口路径保持；共享主实现从src/scripts/announcement_download移到Foundation clients/announcement_archive及DAO/announcement_archive；执行循环和单文件修复在Ops runtime/announcement_archive。DAO仅查询/最小持久化，文件核验在Files。链路为CLI→Ops→Foundation，Foundation无反向Ops/Biz/App依赖。旧实现包和旧import清零；core/source原身份/读者逐字节保持，DG/Prod数据合同不改。

台账写入口增量schema3；1/2/3只读、双锁、原子迁移、slot/session/attempt及历史结果幂等完成隔离验收。没有新增Prod任务/队列或网页API/页面；后续App注入端口、Biz查询及后台线程仍待对应阶段。工具使用explore/impact及sync/status，通用同名噪声补读实际SQL/源码/测试。[验收报告](../../reports/wealth_data_center_dc1_acceptance_20261006.md)记录范围与未执行项，不据本局部快照推断正式台账已升级或网页已上线。

## 2026-10-06局部复核：公告查询DC2

App认证/router/lifespan → Biz data_center API/AnnouncementQueryService → Foundation Catalog/ArchivePresence；App另外注入Foundation纯CatalogPreparationPort及Ops CatalogBuilder。后台仅本地索引/查询准备，不进行DG同步或PDF下载；Biz无直接Ops/App import，依赖矩阵不变。原Source/六字段身份和CLI入口保留。

目录与调用链新增本机可重建日期索引、名称/别名投影、查询快照及逐日匹配数。未发布日generation不入查询；ready总数与页面在同revision短读快照下读取，深页按日定位，不先全历史补名再OFFSET。状态只读schema1/2/3台账及安全文件stat，不迁移正式台账。新Settings开关只在dev/local且显式true生效；Prod查询/直达404，首页空模块。

CodeGraph explore/impact覆盖Source/Ledger/Files、Settings、认证/router、AnnouncementQueryService/CatalogBuilder/ArchivePresence及prepare_counts；sync/status在开发后核验。动态端口装配、SQL语义和实际消费者由当前源码/真实Web路由与架构测试补核。[DC2验收](../../reports/wealth_data_center_dc2_acceptance_20261006.md)记录257项、只读正式来源和800万隔离容量；没有正式索引、迁移、部署或远程HTTP，下载管理/前端仍待后续阶段。


## 2026-10-06局部复核：公告下载后台DC3

App include_data_center/lifespan → Biz downloads API/DownloadService/RunQuery → Foundation ArchiveExecutionPort/ArchiveStore/Catalog。App装配Ops PreviewRuntime/ArchiveSupervisor/WebControl，监督线程独占Volume+本机执行锁并持有Ledger/Source，CLI和Web共用execute_run/Files/Downloader。仅本地日期归档命令，不引入Prod TaskRun、DG下载任务或队列；原六字段Source合同及子系统依赖矩阵不变。

预览固定逐日版本，按500读取去重/检查；Catalog schema2仅新增preview_artifacts，已知schema1原子升级，未知schema阻断。既存台账schema3保存receipt、slot/session、精确run集合、停止/字节观察，继续只处理pending，retry保存关联失败子集合。最近验证的ArchiveBinding定位离线本机历史，不能当作来源或物理文件事实。启动恢复取得本机执行锁后只记中断，不自动HTTP。

开发前CodeGraph explore/impact覆盖Ledger/Files/Volume/ExecutionLock/ArchiveExecutor及旧消费者；开发后query/impact复核ArchiveSupervisor/WebControl/execute_run/ArchiveExecutionPort，sync/status确认索引最新。同名execute_run工具结果包含无关日期审计任务，纯Protocol的动态注入不能由impact单独证明，因此补读App/Biz/Ops/DAO、真实路由与架构门禁；未修改其它任务或依赖方向。[DC3验收](../../reports/wealth_data_center_dc3_acceptance_20261006.md)记录468项、五个进程退出窗口、临时HTTP和容量样本。正式资源和前端未执行，仍待DC4/DC5。

## 2026-10-07局部复核：数据中心页面DC4

DC3已提交`83ffb83f`。新增调用链：WealthRouter→DataCenterPage/AnnouncementsPage→features/data-center API→既有Biz data_center路由→Catalog/RunQuery/DownloadService。页面复用TopMarketBar、PageBreadcrumb和现有行情context/ticker hook；该hook核验只读取共同市场上下文，不读取财势探查业务数据。

开发前CodeGraph explore/impact分析路由与顶栏解析器；逐代码核对市场总览、股票/指数详情、自选、交易助手和财势探查六类导航消费者。开发后sync/status/query/impact复核AnnouncementsPage、useDownloads及resolveTopMarketNavPath。回调与Protocol动态装配的图边不完整，已补核真实引用/合同和浏览器请求链；不将图中“零调用者”视为无影响。依赖矩阵未改；仍待人工执行的边界只有DC5正式本机资源与实际源站验收，见[DC4验收](../../reports/wealth_data_center_dc4_acceptance_20261007.md)。


### 数据中心公告Q2装配（2026-10-07，未正式切换）

`announcement_archive_lifespan`在本地部署开关下组合独立PG归档engine、Foundation DirectSource/CompanySource/QueryPresence、Biz Query/DownloadService和Ops AnnouncementSourceRuntime。查询/API直接读取固定FD Raw与小PG控制事实；列表、公司候选、预览和GC共享单来源运行器。Biz不import Ops；Prod不初始化DuckDB/PG/pinyin。Wealth CompanySearch复用useStockSearchController，默认首页/交易助手行为不变。执行器/CLI迁PG属于Q3，正式迁移Q4；Q2已按用户明确授权完成旧源码清退；正式迁移前不可部署。

CodeGraph explore/impact覆盖Catalog及API/App/预览/搜索消费者，sync/status复核索引；此前删除被自动审批拒绝；用户明确授权后已清退五个旧模块，catalog.py缩为迁移专用LegacyCatalogSchema只读校验。当前AST import引用为0，sync/status/query复核索引和迁移消费者。详细实现与验证见[Q2报告](/Users/congming/github/goldenshare/reports/wealth_data_center_q2_acceptance_20261007.md)和[LLD §24](/Users/congming/github/goldenshare/wealth/docs/pages/data-center/data-center-announcements-low-level-design-v1.md)。没有修改DG、DatasetDefinition、Prod合同或依赖矩阵。


### 数据中心公告Q3执行与CLI装配（2026-10-07，未正式切换）

App announcement_archive_lifespan在既有本地开关下共享一个Foundation ArchiveDatabase池，组合Biz来源查询、Ops ArchiveSupervisor/WebControl及Foundation ArchiveStore/Ledger。CLI download_announcements/announcement_ledger → Ops executor/maintenance → Foundation原生PG DAO及Files/HTTP；不回落主DATABASE_URL，没有SQLite运行后端。迁移专用LegacyLedgerSchema只允许显式只读来源校验。磁盘和本机执行锁保留；PG archive_execution行锁负责持久领取，短事务不跨HTTP/文件哈希。

CodeGraph query/impact覆盖Ledger、ArchiveStore和ArchiveSupervisor，开发后sync/status为up to date；动态Protocol装配和SQL额外按当前App/Biz/Ops/DAO源码、实际路由、隔离PG和浏览器验收。依赖矩阵、DG/Prod数据集合同及前端API不变；CLI storage JSON按批准的Q3合同更新。详细证据见[Q3报告](../../reports/wealth_data_center_q3_acceptance_20261007.md)。Q4正式迁移、源目标读回和环境切换尚未执行，当前代码不能独立启用；原SQLite和正式PDF未操作。


### 数据中心公告Q4正式启用（2026-10-07，旧文件清理未执行）

Q3提交b4c590fd后已执行既存本机PG的正式PLAN/APPLY、全业务列幂等重放和4归档读回；.env.web.local仅写入既有独立DSN字段，Web8000及下载/维护CLI现已使用PG。新增显式Ops ArchiveCleanup及迁移CLI互斥--cleanup-plan/--cleanup，严格检查迁移receipt、旧源指纹、关闭连接与精确文件身份；App/正常执行器不import旧源，不自动清理。旧5个SQLite及2个伴随文件待单独授权，PDF/Raw/共享库保留。

CodeGraph query/impact覆盖ArchiveMigration、CLI、ArchiveCleanup和测试，sync/status当前；依赖矩阵、DG/Prod合同不变。真实有限API+物理读回、370项回归及清理待批准清单见[Q4报告](../../reports/wealth_data_center_q4_acceptance_20261007.md)。当前Raw最新10-06，包含10-07的默认查询已验证缺日终态；没有自动改日期/补齐DG或宣称全历史性能。


### 数据中心公告Q4旧文件获准清理（2026-10-08）

Q4代码fa08d45d提交后按用户明确授权清理7个旧SQLite/伴随文件，共约328.03MiB。运行期存储继续由既有本机PG承载，App/CLI不引用旧源；378份PDF、正式Raw、锁、绑定和共享SQLite保留，Web8000继续运行。CodeGraph本轮sync/status确认索引当前，边界/依赖矩阵及DG/Prod数据集合同未变。[收尾报告](../../reports/wealth_data_center_q4_cleanup_acceptance_20261008.md)为最新实际状态；上节保留前日未授权清理的历史记录。
