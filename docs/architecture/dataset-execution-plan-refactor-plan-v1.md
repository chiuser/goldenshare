# DatasetExecutionPlan 执行计划与可靠执行

2026-12-12 更新。第 1–8 节说明现行模型与执行约束，第 9 节保留每日涨跌停名单区间维护修复记录。[第 10 节](#prod-limit-list-ths-repair)记录同花顺涨跌停榜单漏采修复方案与 LLD，日常采集修正与历史回补分别验收。原重构主案和 M-1～M8 索引中的有效规则归入本文，历史步骤不作为当前实施计划。

## 1. 主链与职责

```text
手动 / Schedule / Workflow 意图
  -> Ops TaskRun 编排
  -> DatasetActionRequest
  -> DatasetActionResolver（读取 DatasetDefinition、校验、规划 units）
  -> DatasetExecutionPlan
  -> IngestionExecutor（拉取、归一化、校验、写入和提交）
  -> 结构化进度与结果 -> Ops TaskRun 观测
```

- Definition 是静态事实源；Plan 是本次请求的执行投影，不是第二份配置。
- Ops 负责触发、领取、停止、重试、任务状态和页面投影，不重新解释底层日期模型。
- Resolver/planner 属于 Foundation；request builder 只将已归一化的值映射为源接口参数。
- 执行器入口是 `IngestionExecutor`，不是旧草案中的 `DatasetPlanExecutor`。旧 sync/backfill/history 路由不得重新成为长期业务模型。
- 子系统目标边界与已知差距见 [架构基线](/Users/congming/github/goldenshare/docs/architecture/subsystem-boundary-plan.md)，不以本图证明下层反向依赖已全部清零。

当前实现入口：[execution_plan.py](/Users/congming/github/goldenshare/src/foundation/ingestion/execution_plan.py)、[resolver.py](/Users/congming/github/goldenshare/src/foundation/ingestion/resolver.py)、[unit_planner.py](/Users/congming/github/goldenshare/src/foundation/ingestion/unit_planner.py)、[executor.py](/Users/congming/github/goldenshare/src/foundation/ingestion/executor.py)、[TaskRun dispatcher](/Users/congming/github/goldenshare/src/ops/runtime/task_run_dispatcher.py)。

## 2. 请求与解析

`DatasetActionRequest` 承载 `dataset_key/action/time_input/filters` 及触发、请求人、schedule/workflow/run 上下文；当前 Resolver 维护动作是 `maintain`。

`DatasetTimeInput` 使用 `mode` 和相应日期/月字段：`trade_date/ann_date/start_date/end_date/month/start_month/end_month/date_field`。哪些组合合法由 Definition、动作能力及 validator 决定，不因为模型中存在字段就全部开放。

| 请求模式 | 内部 run_profile | 说明 |
| --- | --- | --- |
| `point` | `point_incremental` | 单点；可能是日期或月份键，不等于最后交易日 |
| `range` | `range_rebuild` | 日期/月份范围；名称不代表一定清空目标表 |
| `none` | `snapshot_refresh` | 无时间意图；名称不代表每种 writer 都整体替换 |

Resolver 先归一化并校验请求，再生成 units。月份键、自然月窗口和日期锚点的准确规则见 [日期指南](/Users/congming/github/goldenshare/docs/architecture/dataset-date-model-consumer-guide-v1.md)。禁止把股票与指数周/月线都归一化为最后交易日。

`plan_id` 按 dataset、action、run profile、校验后参数和 unit IDs 生成；它不是数据库行主键或断点记录。当前 `plan.filters` 保存的是校验后参数，可能包含归一化日期等执行参数，不能误当成用户原始筛选条件。

## 3. Plan 字段与 unit

完整字段以模型为准，以下只说明容易混淆的投影：

| 部分 | 主要内容与限制 |
| --- | --- |
| `time_scope` | 本次输入范围、模式、标签，不是完整日期模型 |
| `source` | 来源、adapter、API、源字段 |
| `planning` | `universe_policy`、`enum_fanout_fields/defaults`、`request_variant_fields/defaults`、分页策略、规模限制、拉取并发、unit 数量、分页处理模式 |
| `writing` | DAO、目标表、冲突键、write path、Serving 冲突策略、observation/stage、替换范围 |
| `quality` | 拒绝策略、空结果策略、写前校验器 |
| `transaction` | `commit_policy/idempotent_write_required/write_volume_assessment` |
| `observability` | 进度标签、取自 Definition 日期模型的 `observed_field/audit_applicable` |
| `units` | 本次展开后的 `PlanUnitSnapshot` 序列 |

Plan 没有 `planning.universe`、`enum_fanout` 或 `enum_defaults` 字段。对象池声明在 Definition，planner 使用后把具体对象写入 units；不要按旧文档补出另一份 Plan 配置。

一个 unit 保存 `unit_id`、dataset/source、日期、实际 `request_params`、`progress_context`，以及分页、请求变体等执行信息。`page_limit` 存在于 Definition planning 和 unit，而不是当前 PlanPlanning 的字段。

### 如何理解展开

日期/窗口、对象池、枚举组合与请求变体是不同维度：

- 对象池来源、优先级、显式代码限制见 [Definition 对象池合同](/Users/congming/github/goldenshare/docs/architecture/dataset-definition-single-source-refactor-plan-v1.md#universe-contract)。
- 枚举组合生成独立 unit；同一 unit 的 request variants 不能当作独立完成量。
- `index_daily` 的按代码窗口请求不改变其交易日观测语义；请求池与 Serving 筛选池不能合并。
- `index_weight` 的自然月窗口由 Resolver 归一化，planner 按代码和窗口构造请求。
- 全选必须是实际枚举集合，禁止 `__ALL__` 哨兵进入请求或数据。

不要只按 `unit_builder_key` 的名字判断粒度。修改 unit 之前必须核验 request builder、写入身份、进度、测试及实际规模。

## 4. 分页、内存与并发

| 模式 | 当前含义 |
| --- | --- |
| `buffer_all` | 默认聚合一个 unit 的分页结果后归一化、写入；不等于整个任务所有 unit 一起缓冲 |
| `staged_stream` | 显式选择逐页归一化并持久化到非服务 stage，完整 unit 校验后发布 Serving |

`staged_stream` 不是“每页业务数据都可以对外可见”。它受当前 [Definition linter](/Users/congming/github/goldenshare/src/foundation/ingestion/linter.py)的 stage DAO/table、write path、offset 分页、单并发和 `commit_policy=unit` 组合门禁约束；不能只切换一个字符串。

`pagination_policy=offset_limit` 表示通用 offset/limit 分页；`none` 表示不使用该通用分页策略，不保证单请求一定覆盖全集。结束条件、上限和分页一致性须按 source client 与数据集合同验证。

<a id="fetch-concurrency"></a>

### 4.1 源端拉取并发：现行实现

`DatasetPlanningDefinition.fetch_concurrency` 默认 1，并投影到 Plan。2026-09-10 核对：`stk_mins`、`etf_mins` 均显式配置 2；linter 的总范围为 1～4，`staged_stream`、Basic 完整快照等专用路径另有单并发限制。新增适用数据集仍需单独评估，不自动全仓开启。

[executor](/Users/congming/github/goldenshare/src/foundation/ingestion/executor.py) 先判断 staged-stream；普通缓冲路径只有多 unit 且并发值>1 才进入 `_run_units_with_concurrent_fetch()`：

| 环节 | 当前执行边界 |
| --- | --- |
| 提交 | 按 unit 序列提交，in-flight 数不超过并发值；提交新 fetch 前检查取消 |
| Fetch | 线程池只调用 source client；connector 在源端拉取调用内创建，不共享 DB Session |
| 消费结果 | `FIRST_COMPLETED` 返回已完成集合；主线程逐个 normalize/write/commit/report，再补入任务 |
| 顺序 | 不强制原 unit 顺序，也不保证同批完成集合内部按精确完成时间排序 |
| 失败 | 停止补入任务、回滚当前未提交事务，尽力取消未启动 future；既有业务提交保留 |
| 取消限制 | 运行中的 fetch 不能被 `Future.cancel()` 强制终止，线程池退出可能等待它结束；不承诺立即/逐页取消或 30 秒内退出 |

[Tushare client](/Users/congming/github/goldenshare/src/foundation/clients/tushare_client.py) 对共享 limiter 初始化字典加锁，limiter 自身也保护请求间隔。它是**进程内**共享，不是跨进程配额协调；不能靠增加 Worker 进程绕开限流。并发不改变源参数、unit 粒度、writer 事务、API 或 UI，也不提高源端额度。

维护时使用现有环境运行 [并发与线程测试](/Users/congming/github/goldenshare/tests/test_dataset_progress.py)、[linter 测试](/Users/congming/github/goldenshare/tests/test_ingestion_linter.py)、[共享 limiter 测试](/Users/congming/github/goldenshare/tests/test_tushare_client.py)，并补 registry/resolver/source-client 和实际数据集回归。不要因旧命令使用 `uv run` 而自动下载或同步依赖。

### 4.2 首期性能记录（2026-06-04，非当前生产验收）

原并发专题的 D1–D4 确认：首期只给 stk_mins 配 2、总范围 1～4、投影到 Plan、优先消费已完成结果。首期代码及 fake-source/线程/失败/限速器回归已完成；ETF 分钟的后续启用不是当时 D1 的一部分。

| 当时 TaskRun | units | 耗时 | 原文估算请求速率 |
| --- | ---: | ---: | ---: |
| 1880 | 29,250 | 约 153 分钟 | 约 191 次/分钟 |
| 1797 | 29,250 | 约 108 分钟 | 约 271 次/分钟 |
| 1704 | 29,250 | 约 135 分钟 | 约 217 次/分钟 |

当时配置额度为 500 次/分钟，计划目标为单日约 60～80 分钟；**配置和上述估算不足以证明当前源端配额、瓶颈原因或已实现生产加速**。原 M6 还要求比对 unit、请求参数、写入行数、reject、限速错误、耗时及 TaskRun 进度；现有专题记录未提供 M6 完成证据，本次不补跑生产或自动关闭它。

若获准的生产验收不符合预期，原回退策略是将对应 Definition 的并发改回 1，不清表、不迁移、不改 TaskRun 数据。本节是保留的处理依据，不是本轮执行授权。

## 5. 提交、幂等与取消

### 当前可用提交策略

| `commit_policy` | 边界 |
| --- | --- |
| `unit` | 按 planned unit 完成业务提交；隔离 stage 的页持久化不是业务发布 |
| `raw_then_serving` | 仅 `fund_daily` 专用两阶段 write path；先提交 Raw，再提交 Serving，Serving 失败不能回滚已提交 Raw |

当前合同没有 `data_commit_policy/ops_state_policy`，也没有 `per_unit/per_execution` 取值。不得据旧示例创建无效配置，或恢复任务末尾统一提交的大事务。

### 必须维持的安全要求

1. 数据提交与 Ops 状态观察分离。TaskRun、freshness、snapshot 等状态失败不得回滚、阻塞或污染已获准的业务写入。
2. DAO 的 batch size 只是 SQL 分批，不是事务分段。writer 写入成功、业务 commit 成功、TaskRun 状态成功是三件事。
3. 行级幂等由真实冲突键、替换范围和 writer 决定；unit_id/plan_id 不能替代行身份。
4. 后续 unit 失败或取消，不得回滚之前已提交 unit；不把部分处理的 unit 标为已完成。
5. 逐 unit/页取消检查、内存上限、持久化续跑、进度与终态一致按 [根 AGENTS 的 Prod 长任务门禁](/Users/congming/github/goldenshare/AGENTS.md#prod-数据集长任务可恢复性与可观测性门禁)和 [模板 §0.3.5](/Users/congming/github/goldenshare/docs/templates/dataset-development-template.md)评审及验收。DG/Lake 使用自己的规则，不套用本合同。
6. 不因已有 unit commit 就声称通用“进程退出后可靠续跑”已经完成；必须证明续跑依据持久化、重放幂等和真实取消—续跑结果。
7. 迁移工具的按表事务、大表重建与日常 ingestion 不是同一条链；迁移需单独授权和规模评估，不自动继承安全结论。

### 历史事故保留的原因

2026-04 原重构记录记载：一次 `stk_mins` 约 1.2 亿行任务，把数据与两个状态创建动作放在最终同一事务提交；状态唯一键冲突导致业务成果回滚。这是历史记录，不是本轮重新测量或当前仍存在该旧服务的结论。

必须保留的教训是：按业务单元提交、状态幂等且与业务隔离、提交后才报告完成量。原停机清空、重新 seed、旧服务删除的施工步骤不再作为当前指令。风险跟踪继续看 [工程风险登记簿](/Users/congming/github/goldenshare/docs/governance/engineering-risk-register.md)，不在本文重复维护另一份状态账本。

## 6. 进度与状态：当前事实和目标分开

当前 [ProgressSnapshot](/Users/congming/github/goldenshare/src/foundation/ingestion/progress.py)提供结构化进度；`IngestionExecutor._build_progress_message()` 仍生成中文 message。因此不能写“Foundation 当前只上报结构化数据、不生成文案”。

原“文案统一由 Ops 格式化”保留为架构方向，不是本次已完成事项，也不在文档整理中启动代码改造。

展示必须分清：

- `rows_fetched`：源端读取量。
- `rows_written`：写入执行量，不单独证明事务提交。
- `rows_committed`：已提交业务量；stage 行数不能冒充 Serving 已发布量。
- 拒绝量与原因、当前阶段、当前 unit、完成/总量和更新时间；心跳不能替代业务进度。

中文字段标签优先取 Definition/display label，错误和原因须进入 [codebook.py](/Users/congming/github/goldenshare/src/foundation/ingestion/codebook.py)，不让前端猜机器 token。TaskRun/node 终态、部分提交和状态失败的实际呈现按 [TaskRun 观测专题](/Users/congming/github/goldenshare/docs/ops/ops-task-run-observability-redesign-plan-v1.md)核验。

原草案的 `record_execution_outcome(...)`、`coverage_status`、状态对账队列等名称不作为现行字段/API 承诺；状态隔离和可对账的要求仍保留，不能凭目标名称宣布实现完成。

## 7. Workflow、Schedule 与接口

Workflow step 引用 dataset action，Schedule 绑定动作或 workflow；二者表达触发/业务意图，不恢复旧 job/spec 路由。流程可包含其他现行维护动作，不能把全部 workflow step 强制改成数据集同步。

时间形状、默认时间制度与数据集锚点的区别统一见 [日期指南的 Workflow 说明](/Users/congming/github/goldenshare/docs/architecture/dataset-date-model-consumer-guide-v1.md#workflow-time)。实际接口与 TaskRun 字段看 [Ops 当前契约](/Users/congming/github/goldenshare/docs/ops/ops-contract-current.md)，不使用旧方案中拟建的 execution API 作为实现参考。

## 8. 验证入口与本轮边界

代码改动按 [数据集模板 §8](/Users/congming/github/goldenshare/docs/templates/dataset-development-template.md)选择 registry、resolver、writer/executor、Ops/API、前端与真实最小验收；只创建 TaskRun 或通过静态 lint，不证明请求范围、目标行数或恢复行为正确。

当前关键证据入口：

- [registry 测试](/Users/congming/github/goldenshare/tests/test_dataset_definition_registry.py)、[resolver 测试](/Users/congming/github/goldenshare/tests/test_dataset_action_resolver.py)。
- [fund_daily 两阶段执行测试](/Users/congming/github/goldenshare/tests/test_ingestion_executor_fund_daily_two_phase.py)。
- [维护模型护栏](/Users/congming/github/goldenshare/tests/architecture/test_dataset_maintenance_refactor_guardrails.py)、[codebook 护栏](/Users/congming/github/goldenshare/tests/architecture/test_dataset_codebook_guardrails.py)。
- 旧执行模型防回流、依赖边界与通用验证入口见 [子系统架构基线](/Users/congming/github/goldenshare/docs/architecture/subsystem-boundary-plan.md#architecture-guardrails)。

2026-09-10 的文档整合只合并文档、纠正现状描述，不新增字段、状态机、Worker、迁移或生产动作，也不宣称完成未验收的长任务与运行态治理目标。2026-10-25 获准的修复范围单列如下。

## 9. 2026-10-25：涨跌停区间维护修复方案与 LLD

### 9.1 目标、依据与授权边界

管理员要求先查原开发文档、补修复方案，再修复区间任务。当前未找到独立的 `limit_list_d` Prod 开发说明；Git 历史中的 `limit-list-d-prod-raw-db-lake-export-plan.md` 只覆盖生产 Raw 到 Lake 的导出，已退役，不恢复。本次在本执行主案记录方案和 LLD，不改 Lake。

目标：对包含开市日的每日涨跌停名单区间，按现有交易日历和源接口枚举生成实际请求，消除有交易日却生成零执行单元的问题。范围仅为 Foundation 日期展开代码、回归测试及本节；不改变 DatasetDefinition、输入字段、API/CLI、源参数、表结构、写入和 TaskRun 状态合同，不部署、不提交补数任务、不修改历史成功记录。其他数据集只做受影响路径回归。

事实依据：

- 修复前 22:50 的只读记录：生产任务 `16801` 输入为 2026-10-21—23，筛选为 `limit_type=[U,D,Z]`、`exchange=[SH,SZ,BJ]`；计划中的 `unit_count=0`，获取和写入都是 0，却显示成功。当时 10 月 22 日涨跌停 Raw、Serving 均为 0 行；21、23 日分别已有 74、100 行。管理员随后已通过单日任务补数，这些行数仅作事故时点证据。
- 生产 SSE 日历的 21、22、23 日均为开市日。10 月 22 日源接口只筛 `limit_type=U` 返回 33 行，增加 `exchange=SH` 返回 19 行；指定 `600192.SH` 的默认字段请求返回 1 行，并含 `trade_date/ts_code/limit`。本次复用同会话的有界只读证据，不重取全历史。
- 源合同见 doc_id 298：[涨跌停列表（新）](/Users/congming/github/goldenshare/docs/sources/tushare/股票数据/打板专题数据/0298_涨跌停列表（新）.md)。`exchange=SH/SZ/BJ` 是源接口筛选；平台日历的 `exchange=SSE` 是日期依据，两者不能互相代用。

### 9.2 当前代码与影响面审计

`DatasetRequestValidator` 会把省略的源接口交易所补成 `[SH,SZ,BJ]`。`DatasetUnitPlanner._resolve_anchors()` 原先将 `request.params.exchange` 转为字符串传给 `TradeCalendarDAO.get_open_dates()`，实际查询的名称成为 `['SH', 'SZ', 'BJ']`，没有匹配日历，所以没有进入请求构造和下载。清空页面筛选不能修复此问题，因为 validator 会补回默认集合。

CodeGraph 已使用 `codegraph_search`、`codegraph_callers`、`codegraph_impact`，覆盖 `_resolve_anchors`、`DatasetUnitPlanner` 及 resolver 调用方；再核对当前实现和全部 Definition。直接调用日期展开的路径包括 generic、`dc_member`、`ths_member`、`stk_factor_pro`、`etf_share_size`；后两者有专用路径，按现有测试回归。当前带 `exchange` 输入的五个数据集中，只有 `limit_list_d` 使用这段按开市日展开的区间逻辑；`stock_basic/stock_company/ths_index` 为无时间模型，`trade_cal` 为自然日模型。

入口和消费者为：手动任务页面 `frontend/src/pages/ops-v21-task-manual-tab.tsx` → `/api/v1/ops/manual-actions` → `ManualActionCommandService` 预检 → `DatasetActionResolver`；实际运行由 `TaskRunDispatcher` 再构建计划，Schedule、Workflow 和 CLI 也复用该链。修复只发生在 Foundation，不新增跨层依赖。前端继续提交相同日期及筛选集合，无需修改控件。板块热度是下游消费者，不修改其零行检查，也不把零执行单元任务当成源已完成的证明。

### 9.3 实现设计、配置与读写边界

1. `_resolve_anchors()` 的开市日区间查询直接使用 `self.settings.default_exchange`；不再读取源筛选中的 `exchange`。不增加按数据集名称判断的分支。
2. `default_exchange` 是现有 Settings 配置，默认 `SSE`，环境变量名为 `DEFAULT_EXCHANGE`；由 `get_settings()` 读取现有环境及 `GOLDENSHARE_ENV_FILE` 指定的文件（默认 `.env`）。来源、持久化及加载方式保持现状；本次只统一该日期查询与已有指数月历等路径的用法，不新增配置或持久化位置。
3. 日期取出后仍由现有枚举展开和 `_limit_list_params()` 生成请求。3 个开市日 × 3 种类型 × 3 个交易所必须生成 27 个 unit；指定 SZ、U 时为 3 个 unit。每个请求的 `exchange` 必须是 SH、SZ 或 BJ 单值，业务日期传给 Tushare 时仍为 `YYYYMMDD`。
4. 单日直接使用指定日期，仍为 9 个默认 unit；不进入区间日历查询。周线区间继续按当前周末规则压缩；自然日及无时间路径不受此处修改影响。
5. 只含休市日的区间继续允许生成空计划。本次不增加全局空计划错误，不改变其状态行为；对真实包含开市日的本次样本，用准确日期和 unit 数量证明不会再次形成空任务。
6. 规划只读日历，不调用 Tushare、不写 Raw/Serving 或 Ops。正式执行的按 unit 提交、幂等键和取消流程均复用现有实现。本次真实验收只读取有界日历后在本地生成计划，不执行 writer。

### 9.4 失败、中断、续跑与性能预算

本修复不新增执行器、状态、并发或续跑机制。规划失败不产生业务写入；在相同意图下重新规划只重复一次日历读取和枚举展开。正式同步已提交 unit 的保留、取消和重复执行边界沿用第 5 节，不宣称本次补全了尚未验收的通用长任务恢复能力。

验收固定为 2026-10-21—25：最多 5 行日历、3 个开市日和 27 个 unit；每次只读 SQL 超时 15 秒。中断后重做只重复上述范围；最终验收同样不扩大范围。内存只新增最多 27 个现有 PlanUnitSnapshot，不读取涨跌停全量明细，不发下载请求。正式补数的请求量仍按日期 × 类型 × 交易所及现有分页计算，单页 2500 行、串行拉取与 unit 提交配置均不改变；本次不开展大范围同步或扩展长任务能力。

### 9.5 硬口径、测试与验收

下表为开发前的验收约束；实现及验证完成后在原表更新结果，不能仅以 TaskRun 成功作为通过依据。

| 硬口径 | 实现位置 | 正向与反向验证 | 状态 |
| --- | --- | --- | --- |
| 日历取现有配置；源交易所不得参与日历名称选择 | `unit_planner.py::_resolve_anchors` | 使用真实 ORM 和隔离日历，默认及显式 SH/SZ/BJ 集合都得到 21、22、23 日；SZ/U 子集仍读取 SSE 日历 | 已实现、隔离及真实日历验证通过 |
| 源参数及默认全选不变，不漏日期和枚举 | 现有 validator、enum 展开、`_limit_list_params` | 独立字面日期/类型/交易所组合核对完整 27 个请求；子集 3 个请求，不能扩成全选 | 已验证 |
| 单日、休市及其他日期模型保持现行行为 | 现有 point/natural-day/week 路径 | 单日 9 个；24—25 日休市范围 0 个；普通 A 股日线、指数周线、自然日与无时间回归 | 本次用例及现有 resolver/API 回归通过；既有月末 helper 测试失败另记下文 |
| 回归必须能抓住原始缺陷 | 新增 `tests/test_limit_list_range_planning.py` | 改实现前先运行新测试，确认含交易日区间因 0 unit 失败；修复后相同夹具和预期通过 | 修复前 5 失败、5 通过；修复后新增 10 项均通过 |
| 与入口消费者和真实日历一致 | resolver、现有 Ops API/runtime 测试 | 现有 resolver/planner/API/runtime 回归；通过规定脚本读取最多 5 行生产日历，本地生成计划核对 27 个请求，不提交任务 | 已验证本地规划；未部署、未执行生产下载 |

隔离测试日历依据：23:03:19（北京时间）通过 `bash scripts/psql-remote.sh`、READ ONLY 事务及 15 秒 SQL 超时，读取生产 `core_serving.trade_calendar` 的 `exchange/trade_date/is_open`，日期仅 21—25 日、最多 5 行；实际为 21—23 日开市，24—25 日休市。使用真实 `TradeCalendar` schema 和独立字面预期；不会把 DAO 固定成不论交易所参数都返回同一组日期的替身，否则原始错误也会通过。将这 5 行装入本地隔离内存库、调用当前 resolver，验证默认 27、SZ/U 子集 3、单日 9、纯休市范围 0 个请求；没有调用下载或 writer，也没有创建 TaskRun。

### 9.6 本轮验证记录与交付边界

- 新增回归 [test_limit_list_range_planning.py](/Users/congming/github/goldenshare/tests/test_limit_list_range_planning.py) 的 10 项用例覆盖完整组合、子集、单日、休市、非法源交易所、既有日历配置、普通日线和指数周线。修复前 5 项因空计划失败，修复后 10 项通过；保留同一组独立预期。
- 新增回归、现有 unit planner、resolver、registry 合跑：198 通过，1 项既有失败。失败为 `test_planner_compresses_trade_dates_to_month_end` 调用已移除的 `_compress_to_month_end`；核对修改前 HEAD，方法已经不存在而测试仍在引用。本次不恢复旧 helper，也不修改该测试以掩盖失败。
- `tests/web/test_ops_manual_actions_api.py`、`tests/web/test_ops_runtime.py`：112 通过，均为隔离测试。
- 子系统依赖、dataset runtime registry、codebook 三项架构测试文件：11 通过。`ingestion-lint-definitions`、文档完整性检查和 `git diff --check` 通过。
- 临时真实验收证据为 `/private/tmp/limit_list_range_calendar_acceptance.json` 和 `/private/tmp/limit_list_range_real_acceptance_20261025.json`，后者记录日历、27 个源请求参数及本轮源码 SHA-256。它们是本轮本地审计文件，不是生产数据或长期仓库事实源。
- 本轮只修改本主案、Foundation 一处日期查询及新增回归文件；未变更 contract、页面、配置值或依赖方向，未进行生产写入、历史状态修补、部署或补数。CodeGraph 影响面已记录于 9.2；本次规划修复无待确认的实现边界，生产应用和正式下载验收尚未执行。

单元/隔离集成不替代正式下载验收；本次仅声称修复规划路径，生产发版与补数另行授权。

<a id="prod-limit-list-ths-repair"></a>

## 10. Prod 同花顺涨跌停榜单漏采连板记录的修复方案与 LLD

2026-12-12，北京时间。**日常请求修复已完成本地开发和部署前专项验证，未部署。** 本次授权到本地开发及部署前验证为止。第 10.2 节保留修复前证据。运营枚举、日期模型、分页合同、执行计划结构、表结构和依赖方向不变。不部署、不启动生产任务、不改生产配置、不回补。

### 10.1 目标与原实现依据

让同花顺涨停名单（`limit_list_ths`，源文档名为“涨跌停榜单（同花顺）”）按实际选择的类别和市场下载。默认日更覆盖五类榜单，历史只补同花顺连板记录。已有四类的业务行和查询结果应保持原有语义。同一只股票当天可出现于多个榜单。

| 依据 | 本次沿用或修正的内容 |
| --- | --- |
| Git `f656659ac` 的根 README「日频榜单类数据集接入模式」及该次实现 | 按交易日、显式字段、两张表保存，保留请求上下文。旧同步入口已退出。 |
| Git `c6bb2ec45^:docs/ops/tushare-request-execution-policy-v1.md` 的 `limit_list_ths` 小节及[现行阅读入口](/Users/congming/github/goldenshare/docs/ops/tushare-request-execution-policy-v1.md) | 旧文档的“未传不补”已失效。当前省略筛选会展开默认值。历史 Raw 导出方案只涉及旧数据湖，不用于修复 Prod。 |
| [登记簿 RISK-2026-04-25-002](/Users/congming/github/goldenshare/docs/governance/engineering-risk-register.md)及本主案第 3–5 节 | 上次处理的是全选时写入占位值。本次核对每个真实枚举能否取到应有数据。第 9 节修过的 `limit_list_d` 日历问题与本次根因不同。 |
| [本地接口文档 0355](/Users/congming/github/goldenshare/docs/sources/tushare/股票数据/打板专题数据/0355_涨跌停榜单（同花顺）.md)、[Tushare 官方文档 355](https://tushare.pro/document/2?doc_id=355)、[Prod 数据集清单](/Users/congming/github/goldenshare/docs/datasets/dg-prod-dataset-inventory-2026-11-18.md) | 接口要求 `连扳池`，中间是提手旁的“扳”。本次范围仅含 Prod 这一项。未找到单独在维护的 Prod 接入说明，沿用本主案记录，保留原文档历史。 |

### 10.2 已复现的错误和实际范围

在本地 `483ab0bb8` 工作区用未绑定数据库的 Session 调用 `DatasetActionResolver.build_plan`，日期为 2026-05-15。默认生成 15 个单元，其中 3 个发 `连板池`。显式选 `连板池` 生成相同的 3 个请求，显式选正确的 `连扳池` 却报“榜单类型不在可选范围内”。只选主板涨停池正常生成 1 个请求。此步仅构造计划。

再用 Tushare MCP 对三个日期分别以两种拼法按 HS、GEM、STAR 请求全部 24 个字段。错误拼法的 9 次请求均为 0 行。正确拼法按三市场合并，与同日只传 `连扳池`、不筛市场的结果按 24 列逐行比较，保留重复次数，三日均相同。下表 Prod 数量为只读查询所得，每张表单独计数。

| 交易日 | Prod Raw / Serving 原有总行数 | 连扳池 HS / GEM / STAR 源行数 | 每张表该类别确认缺少 | 若其他四类保持不变，补后每表总行数 |
| --- | ---: | ---: | ---: | ---: |
| 2024-10-08 | 1,911 / 1,911 | 232 / 94 / 46 | 372 | 2,283 |
| 2026-05-15 | 185 / 185 | 17 / 0 / 0 | 17 | 202 |
| 2026-12-11 | 99 / 99 | 20 / 0 / 0 | 20 | 119 |

三日合计每表少 409 行。用上述真实分市场结果在内存执行现有 `_annotate_rows` 和 `DatasetNormalizer.normalize`，请求参数按正确拼法直接传入，绕过尚未修正的输入校验。409 行全部通过，四列键无重复，日期和请求上下文相符，拒绝 0 行。未调用项目下载器、writer 或真实写库。2026-05-15 的五类组合请求也复现了 185 行与 202 行的差别，余下四类 185 行逐字段相同。合并请求仅用于对照。

**历史范围。** 通过 `bash scripts/psql-remote.sh` 在只读事务内统计。两表各 118,990 行、756 个不同交易日。2023-11-01 至 2026-12-11 的 Prod SSE 日历有 1,137 个自然日、756 个开市日，每个开市日两表均有数据。两表中，请求类别或返回类别命中 `连板池` 的行数均为 0，命中 `连扳池` 也均为 0。请求类别与返回类别、请求市场与返回市场不一致的计数也为 0。无需改写旧主键。756 日是核对范围，不能推定每一天都应有连板记录，也不能由三个样本外推总缺行数。统计未读取全量业务明细，未验证其他四类历史逐行一致。

**补充源证据。** 2023-11-01 单独请求 `连扳池` 得 14 行。仅传股票代码 `000721.SZ` 得 16 行默认涨停池。2026-12-10 至 11 日连扳池共 42 行，11 日与单日请求相符。无业务参数仅指定四列时返回 5,000 行，不能当作全集。5 月 15 日连扳池默认 18 列与显式 24 列共有值一致，再追加 `market/query_market/query_limit_type` 仍为 24 列。MCP 工具说明与本地源文档的单次上限不同，且工具未开放 `limit/offset`。保留项目每页 4,000 行设置，此阶段尚未验证真实翻页，项目连接器验证结果见第 10.8 节。

### 10.3 日常采集怎么改

**仅在同花顺榜单的请求构造函数做一次明确转换。** 运营和已有调用方仍选中文业务名称 `连板池`。这一项送到 Tushare 时必须写成 `连扳池`。只接受一种运营输入，只发一种源值，不试错重发。这样既修复默认日更，也修复手动单选、多选和旧任务按原意重试。若直接替换对外枚举，已保存的 `连板池` 输入会在生成请求之前被校验器拒绝，需另行迁移调用方，当前没有这种必要。

| 所在步骤 | 现状与本次处理 |
| --- | --- |
| 运营输入和默认值 | [同花顺涨停名单定义](/Users/congming/github/goldenshare/src/foundation/datasets/definitions/market_equity.py#L1139)的 `input_model.filters` 和 `planning.enum_fanout_defaults` 都写 `连板池`。[校验器](/Users/congming/github/goldenshare/src/foundation/ingestion/validator.py#L206)补默认值、检查允许输入。保留五种业务名称，页面、API、CLI 不新增别名。仓库内只在 [constants.py](/Users/congming/github/goldenshare/src/foundation/ingestion/constants.py) 定义和导出 `ALL_LIMIT_LIST_THS_LIMIT_TYPES`，单改它不会影响计划。 |
| 执行单元 | [Resolver](/Users/congming/github/goldenshare/src/foundation/ingestion/resolver.py)、[planner](/Users/congming/github/goldenshare/src/foundation/ingestion/unit_planner.py#L188)、[组合展开](/Users/congming/github/goldenshare/src/foundation/ingestion/plan_helpers.py#L25)按日、单一榜单、单一市场组合。单日使用指定日期，区间通过配置的交易日历取开市日，默认 SSE。业务意图和单元标识沿用原值。保留 `ts_code` 过滤，不新增对象池。 |
| 唯一修改的运行代码 | [_limit_list_ths_params](/Users/congming/github/goldenshare/src/foundation/ingestion/request_builders.py#L797) 修复前只去掉空白，直接发送业务名称。修复后取出本单元的单值并去掉空白，将 `连板池` 精确转换为 `连扳池`，其他四类原样发送。保持 `trade_date=YYYYMMDD`、证券代码和 `market` 原规则。不修改通用展开器、抓取器、`limit_list_d` 的 `U/D/Z` 或其他榜单。 |
| 请求和落表 | [源客户端](/Users/congming/github/goldenshare/src/foundation/ingestion/source_client.py#L630)从实际请求赋值 `query_limit_type=连扳池`、`query_market=HS/GEM/STAR` 中对应的一个值。`limit_type` 和 `market_type` 保留源返回值，不能用请求值覆盖或在归一化后改错字。若改用一次五类合并请求或省略市场，会丢失当前逐行的请求身份。 |
| 两表写入 | [Raw 模型](/Users/congming/github/goldenshare/src/foundation/models/raw/raw_limit_list_ths.py)与 [Serving 模型](/Users/congming/github/goldenshare/src/foundation/models/core/limit_list_ths.py)的主键都是交易日期、证券代码、请求榜单类别、请求市场，即 `trade_date/ts_code/query_limit_type/query_market`。沿用 [writer](/Users/congming/github/goldenshare/src/foundation/ingestion/writer.py#L1666)、[DAO](/Users/congming/github/goldenshare/src/foundation/dao/base_dao.py#L26) 的主键 upsert 和 [executor](/Users/congming/github/goldenshare/src/foundation/ingestion/executor.py#L823) 单元提交。写入异常回滚当前单元，拒绝行须单列对账。重放可刷新技术时间戳，只比较业务值。不改表、不清表、不迁移旧行。 |

**字段核对。** 按定义显式请求全部 24 列。交易日期由源字符串转 `DATE`，证券代码保留完整后缀。名称、返回类别、标签、状态、涨停原因、四个首次及最后涨跌停时间、返回市场按两表现有字符串列保存。打开次数为整数。价格、涨跌幅、封单量、封单额、换手率、实际流通、最大封单、近一年封板率、成交额、涨速、总市值按现有数值列精度核对。可空字段保留空值，零值不转空值。两列请求上下文是本地附加键。对账时先查源键重复，再比较 24 列和两个请求键，避免 DAO 按键覆盖后掩盖重复。

### 10.4 谁会受到影响

使用 CodeGraph 的 `codegraph_explore`、`codegraph_callers`、`codegraph_callees` 和 `codegraph_impact` 追踪入口、共用展开器和行情查询。图中请求函数没有直接调用方，实际是 [planner 根据定义动态查找函数](/Users/congming/github/goldenshare/src/foundation/ingestion/unit_planner.py#L439)，再由 [build_plan_units](/Users/congming/github/goldenshare/src/foundation/ingestion/plan_helpers.py#L108) 调用。已用第 10.2 节的实际单日计划复核。基础设施与子系统依赖方向不变。

- **手动、自动、重试。** [手动动作](/Users/congming/github/goldenshare/src/ops/queries/manual_action_query_service.py#L457)和[目录](/Users/congming/github/goldenshare/src/ops/queries/catalog_query_service.py#L317)派生枚举，运营[手动页](/Users/congming/github/goldenshare/frontend/src/pages/ops-v21-task-manual-tab.tsx#L1141)与[自动页](/Users/congming/github/goldenshare/frontend/src/pages/ops-v21-task-auto-tab.tsx#L2462)使用这些选项。[日终工作流](/Users/congming/github/goldenshare/src/ops/action_catalog.py#L463)复用 `limit_list_ths.maintain`。[重试](/Users/congming/github/goldenshare/src/ops/services/task_run_service.py#L1348)读取原请求。审计时两条启用的日终调度均未显式配置 `limit_type`，未查到独立榜单调度。无需改调度参数。发版前复核在途任务，确保实际执行进程已加载新代码，旧计划不能当作新请求证据。
- **日期与状态。** 现行 `trade_open_day/every_open_day`、`continuous_open_day`、`date_bucket` 继续按 `trade_date` 观测。其他四类有数据就能观察到日期。数据集卡片、状态快照重建、数据新鲜度和日期完整性审计不能证明连板类别完整。不改日历、时间控件、自动日期策略或历史 TaskRun 状态，不将某市场当天返回 0 行判为失败。
- **行情页面。** [行情概览](/Users/congming/github/goldenshare/src/biz/queries/wealth/market/summary/summary_metrics_query.py#L69)和[涨跌停历史](/Users/congming/github/goldenshare/src/biz/queries/wealth/market/limit_up/limit_up_history_query.py#L59)按类别读取。[涨跌停汇总](/Users/congming/github/goldenshare/src/biz/queries/wealth/market/limit_up/limit_up_summary_query.py#L142)按股票汇集各榜文字判断天地板、地天板，[板块领涨股详情](/Users/congming/github/goldenshare/src/biz/queries/wealth/market/limit_up/limit_up_structure_query.py#L358)跨榜取非空字段。2024-10-08 的 372 条连板记录中仅 369 只同时在涨停池。特发服务同时在炸板池和连扳池，瑞松科技、华谊兄弟只在连扳池，已逐股向源端复查。不能从涨停池复制或拿天梯推算。用这三只和同日多榜样本检验归类、计数、封单额与排序，若有变化逐项说明来源。未核实到页面错误，不预先改查询。

### 10.5 分步发布与历史回补

1. **先验证请求和落表，再修日更。** 评审通过后只改第 10.3 节的函数和对应测试。按[数据集开发模板](/Users/congming/github/goldenshare/docs/templates/dataset-development-template.md)复核受影响字段、请求及验收项。先在隔离环境完成第 10.6 节前四项的专项验证。发版单独授权。上线后查首个已发布交易日的实际请求和双表读回，不能只看任务成功。记录修复生效的首个完整交易日，将审计日至生效前新增的开市日也纳入核对，避免漏掉交界日期。
2. **再核历史范围。** 按第 10.2 节日期与生产日历确定候选日，逐日取得同花顺 `连扳池` 不分市场的源结果作独立对照，按返回市场和股票代码分组。批准历史核对范围后才能执行。源数据尚未发布、请求失败、疑似截断和已完整返回 0 行分别记录。分市场合计与对照不一致时复核单股、市场、返回时间和分页，不能自动改用其他榜单。若源出现现行三市场之外的数据，先核实范围，不静默丢弃。
3. **只补缺少的类别。** 另获回补授权后复用现有 `limit_list_ths.maintain`。运营输入为单日、`limit_type=["连板池"]`，首次覆盖 `market=["HS","GEM","STAR"]`，不传证券代码。预览应为 3 个实际请求，榜单参数全是 `连扳池`。不得省略类别而重跑其他四类，不重跑整个日终工作流。不引入新 Worker、专用调度、跨库迁移或 DG 依赖。
4. **先做代表日，再分批执行。** 选 2026-05-15 验证两个市场合法为空，选 2024-10-08 验证三个市场均有数据。记录两表写前、写后分类计数与受影响键的业务列差异。先做真实运行、在单元间取消、按读回结果续跑和幂等重放，核实已提交结果仍在。代表日验收后从剩余范围扣除已通过单元。若真实源已修订，以同次核实的源结果为准，保留历史样本差异说明。
5. **停止与回退。** 下载错误、拒绝、源键冲突、两表不同步或其他类别变化时暂停后续批次，保留已提交数据和差异证据。已提交单元不靠回滚代码撤销。日更代码有问题时停止受影响操作，按发布流程回退并记录可能再次漏采的日期。任何删行、改键或修复额外数据均须单独评审授权。

#### 历史任务的规模、恢复与未达条件

| 项目 | 设计及验收要求 |
| --- | --- |
| 请求量 | 每个交易日日更仍为 5 类 × 3 市场 = 15 个单元。以现有 756 日全需核对、每个单元首请求即短页、没有重试为例，按市场采集 756 × 3 = 2,268 次。独立按日核对再需 756 次，合计 3,024 次。整榜重采仅采集就需 756 × 15 = 11,340 次，不采用。已核准跳过的单元据实扣减。 |
| 分页与耗时 | [通用分页](/Users/congming/github/goldenshare/src/foundation/ingestion/source_client.py#L373)从 offset 0 开始，页长 4,000，短页结束。稳定结果下，每个请求组合返回 R 行需 ⌊R/4,000⌋ + 1 页，整页末尾含一次空页。重试另计。若同一进程用[默认限速](/Users/congming/github/goldenshare/src/foundation/config/settings.py#L35)每分钟 280 次、首请求立即发出，按[请求间隔](/Users/congming/github/goldenshare/src/foundation/clients/tushare_client.py#L40)推算，3,024 次首末发起至少相隔 (3,024 − 1) × 60 / 280 ≈ 648 秒。该值仅说明规模，生产配置、账号余量、网络、数据库和限流等待均需另测，不能承诺总耗时。 |
| 内存与并发 | 按交易日分批，单个维护计划最多本日 3 个市场，沿用并发 1。通用 `buffer_all` 会合并一个单元的所有页，未配置单元总行数上限。4,000 是页长，无法据此保证内存上限。先用代表日和真实小页测量逐单元页数、响应大小、进程峰值内存、读写与取消延迟，结合执行环境可用资源评审批量预算。未证明能控制单元内存和中断开销前，不一次提交全区间。 |
| 双表与中断 | 按日期、类别、市场单元提交。对已获准核验的范围，比较独立源样本与两表四列键、业务字段和拒绝结果。两表都匹配才计入已完成。中断后只向未完成或差异已查明的市场提交单日子集。合法空结果须有成功的完整源请求证据，证据丢失则重查，不能从库中 0 行推定成功。若出现仅库中有的键，upsert 无法清理，另做差异审计。 |
| 续跑与最终开销 | 持久化核对结果按交易日和市场定位，区分源行数、双表一致行数、拒绝和未完成原因，不能只依赖进程内进度。每个待确认日重新获取对照时增加该日对照页数，每个待补市场增加其实际页数及重试。最终按日分别读回两表该类别并对账，756 日按每表每日一组为 1,512 组，另计其他类别写前写后计数。可复用已核实的同批源对照，若需重新获取，首请求均短页时另计 756 次。全范围明细读取须先明确目的、范围、列、方式和成本并另获批准。 |
| 进度与取消 | TaskRun 与活动节点应显示阶段、日期、市场、完成量、失败量、总量、百分比、最后更新时间。每页及每个单元前后检查取消，取消后不取下一项。按根规则连续无可见进度不得超过 30 秒，无法估算时显示“暂无法估算”。业务提交与状态观察分离，成功、失败、取消终态一致。 |
| 现有缺口 | [通用串行执行](/Users/congming/github/goldenshare/src/foundation/ingestion/executor.py#L563)在单元开始检查取消，本数据集没有传入财报专用控制对象。[通用重试](/Users/congming/github/goldenshare/src/foundation/ingestion/source_client.py#L620)在收到可重试的限流错误时可能直接休眠 65 秒。现有单元提交无法证明逐页取消、等待可中断、跨进程恢复或 30 秒内更新。批量回补前须实测并解决这些缺口，若需改共享执行器，先另审影响面。此项不扩大日更改动。 |

### 10.6 回归与验收清单

| 目标 | 实施时的验证方法 | 当前证据 |
| --- | --- | --- |
| 默认、单选、多选与旧请求 | 在 [resolver 测试](/Users/congming/github/goldenshare/tests/test_dataset_action_resolver.py)或同目录专项测试中使用独立字面预期。单日默认 15 个实际组合，逐个核对，连板 3 个均为提手旁。显式只选主板连板为 1 个。两类、两市场及两个开市日为 8 个。覆盖带证券代码、休市区间、非法值和旧任务重试。正常四类保持原值，任何源请求不得出现 `连板池` 或全选占位值。 | 修复前后已对比，见第 10.8 节。 |
| 完整源响应 | 通过项目连接器用 2026-05-15 主板连扳池实测小页，与单次完整 17 行和三市场独立结果核对。稳定样本下将验证页长临时设为 17，预期 offset 0 和 17 分别返回 17 行和 0 行。再以小于 17 且不能整除的页长验证非空短页，核对 24 列和重复次数。仅限隔离验证，不改正式页长。 | MCP、项目连接器与分页对照通过，见第 10.8 节。 |
| 真实写入与重放 | 隔离 PostgreSQL 使用真实表模型和源样本，核对源行、归一化行、拒绝行与原因、两表实际写入和提交后读回。注入第二张表写入失败验证本单元回滚。重放不增业务键，双榜同股保留两行，其他四类不变。不得将 DAO 返回行数当作新增行数。 | 隔离 PostgreSQL 验证通过，见第 10.8 节。 |
| 运营和业务消费 | 覆盖 [registry](/Users/congming/github/goldenshare/tests/test_dataset_definition_registry.py)、[手动动作](/Users/congming/github/goldenshare/tests/web/test_ops_manual_actions_api.py)、[工作流](/Users/congming/github/goldenshare/tests/test_ops_action_catalog.py)、[运行时](/Users/congming/github/goldenshare/tests/web/test_ops_runtime.py)、[卡片](/Users/congming/github/goldenshare/tests/web/test_ops_dataset_cards_api.py)和[行情统计](/Users/congming/github/goldenshare/tests/web/test_wealth_market_limit_up_data_chain_tdd.py)。核对旧输入仍可用、页面不重复计数、特发服务仍按炸板池参与原统计，连板天梯统计口径不变。 | 专项通过。扩大回归仍有 7 项既有失败，见第 10.8 节。 |
| 批量执行与收尾 | 测中途取消、进程退出、限流等待、状态写入失败、幂等续跑、进度单调及终态一致。真实代表日通过后，逐日核对独立源结果、两张表、合法空市场和未解决差异。所有获准日期都能解释，才可关闭历史回补。 | 尚未执行，不以日期齐备或任务成功代替。 |

### 10.7 日常采集修复开工审计及验证范围

2026-12-12 复核第 10.3–10.4 节。当前分支仍沿用第 10.2 节的代码，动态注册和调用路径相符，缺陷可在构造源参数时一次修正。只涉及 `_limit_list_ths_params`、相关回归及本节。复用 [交易日历与区间测试](/Users/congming/github/goldenshare/tests/test_limit_list_range_planning.py) 的真实日历样本。日更单日 15 个组合、指定连板 3 个组合，均不增加请求，不引入配置或事务。单元中断后按原单日和筛选重试，最坏重取该日所选组合的各页，另核对两表；不改变现有取消或重试机制。

隔离验证按第 10.6 节前四项实施。只读调用历史样本的源接口，双表写入仅限本轮专用临时 PostgreSQL，运行时文件均放在仓库外。历史长任务的第 10.5 节缺口仍须单独解决，不阻塞本次请求翻译修正，也不得用本轮结果放行生产回补。

### 10.8 2026-12-12 部署前复核

**结论。** 本次修正达到第 10.3 节的开发目标。运营仍使用 `连板池`，提交给 Tushare 和保存在请求上下文中的类别为 `连扳池`。未改变接口字段、数据库、工作流、已存任务意图或行情计算规则。未操作生产服务，历史数据仍未补齐。

| 核验步骤 | 实际结果 |
| --- | --- |
| [请求规划回归](/Users/congming/github/goldenshare/tests/test_limit_list_range_planning.py#L118) | 新增 5 项。改动前 4 项因发出“连板池”失败，源拼法不能作为新增运营选项的用例已通过。修复后 5 项全通过。另在隔离 SQLite 构造带旧筛选的失败 TaskRun，经 `retry_task_run` 和 dispatcher 重新规划，原任务和重试任务保留原筛选，产生 1 个主板“连扳池”请求。未向线上提交任务。 |
| 真实源与分页 | 本地项目连接器按修复后的计划访问 Tushare。第 10.2 节三日的连板记录为 372、17、20 行，分别与 MCP 独立的不分市场结果按 24 列及重复次数核对一致。2026-05-15 默认范围拆成连板 3 个、其余 12 个请求，共 202 行，与源端五类合并结果逐字段一致。主板连扳池页长 17 时 offset 0、17 返回 17、0 行，页长 10 时 offset 0、10 返回 10、7 行。两次拼接均与完整单页一致，正式页长未改。 |
| 隔离 PostgreSQL 18.4 | 仅使用临时私有套接字。重放项目连接器实取样本，替换网络返回，实际走请求标注、归一化、执行器、两表 writer 和 commit。依照模型精度逐项核对 24 个源字段及两个请求键。2026-05-15 先提交其他四类 185 行，在 Raw 写入后、Serving 执行时注入失败，抛出 `IngestionWriteError`，两表仍各 185 行。再写 17 行后各 202 行，重放后各 202 行，其余四类无变化。2024-10-08 只验 372 条连板及特发服务 1 条炸板，各 373 行。2026-12-11 只验连板，各 20 行。成功单元拒绝和去重均为 0。未对后两日其他记录作整日写入验收。 |
| [Wealth 涨跌停接口](/Users/congming/github/goldenshare/tests/web/test_wealth_market_limit_up_api.py#L352) | 新增 1 项。按 2024-10-08 的榜单和天梯样本，把双成药业、特发服务、瑞松科技、华谊兄弟放入人工构造的同一组，验证去重与排序。涨停、炸板、天梯连板各 1 家，前三依次为双成药业、特发服务、瑞松科技。特发服务保留炸板记录的打开次数 3 和连板记录的封单额 0。验证了 HTTP 返回，未做浏览器验收。 |

**同范围对照。** 在仓库外导出 `483ab0bb8` 对应源码和测试，分别执行同一组 14 个测试文件。原版 430 通过、7 失败，修复后 436 通过、7 失败。6 项新增专项全部通过，两次的失败用例名称与错误断言逐项相同。另有相同的 Starlette 弃用告警。未修改既有断言或跳过失败。

- 指数周线测试的周历只含 10 月 21–25 日，缺 19、20 日，报交易日历不完整。
- 运维维护动作集合的预期少了 `maintenance.fill_daily_basic_limit_status`。
- 运行时测试中 2 项使用的 `fake_build_plan` 不接受当前传入的规划参数，另 2 项读取问题详情缺少 `structured_error`。
- 旧执行名称护栏在公告归档和任务服务中分别命中 `execution_failed`、`dataset_execution`。

这些失败继续单列，不宣称全套回归通过。发布前仍须按发布流程处理现存失败与在途任务核对。生产首日、全历史差异、限流下取消及跨进程续跑未验收，仍按第 10.5 节分别处理。
