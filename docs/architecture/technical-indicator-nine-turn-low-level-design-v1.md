# 九转算子及本地股票详情接入 LLD v1

**2026-11-27，Prod 股票日线九转三个阶段已完成，候选版本验收通过。** 股票页面从日 K 回包获取同批九转标记，候选代码已删除旧独立日线九转接口及专用查询。现行设计见[§12](#prod-stock-nine-turn-lld)，验收见[阶段 1](#prod-stock-nine-turn-stage1)、[阶段 2](#prod-stock-nine-turn-stage2-audit)、[管理员人工验收](#prod-stock-nine-turn-manual-acceptance)及[阶段 3 真实 Prod 只读技术验收](#prod-stock-nine-turn-stage3-audit)。下方原阶段“Prod不变／无标记数组／保留独立接口”的要求仅适用于原实施阶段，历史验收结果保留。

**2026-11-29｜阶段 6 前后端同批发布，正式只读验收通过。** 线上代码、安装的技术指标包和财富页面产物均对应 `dcb79bad0`。上证综指和深证成指普通页、深证成指调试 API 共 11 次正式业务请求通过，旧日线九转接口调用为 0。 [正式发布验收](#index-daily-nine-turn-stage-6-prod-acceptance) · [隔离验收](#index-daily-nine-turn-stage-6-isolated-audit)

**2026-11-30｜Prod 指数日线九转阶段 7 正式验收通过，专项收尾。** 线上 Web 版本 `252a0dc3f` 的旧接口返回 404，OpenAPI 无该路径，上证同参 500 根日 K 与阶段 6 回包一致。发布范围偏差及实际请求次数已入档。 [阶段 7 正式验收](#index-daily-nine-turn-stage-7-prod-acceptance) · [隔离审计](#index-daily-nine-turn-stage-7-isolated-audit)

2026-11-22｜本地股票日线九转已切换，首屏与续页均从算子库取得九转标记。[本机切换后复验](#10-本机切换后复验) · [专项方案](technical-indicator-nine-turn-plan-v1.md)

§1–10 记录日线九转的首期范围、代码和验收。其他股票周期见[股票周月线 LLD](technical-indicator-stock-period-low-level-design-v1.md#stock-period-nine-turn)和[股票分钟线 LLD](technical-indicator-stock-minute-low-level-design-v1.md)。

2026-11-25｜[本地指数日线与分钟九转](#local-index-nine-turn-lld)阶段 1–3 已通过本机隔离验收，待切换常用本地服务。

## 1. 现状和改动边界

本专项开始前，本地股票详情先取 `/kline`，再在首批和每次续页请求 `/nine-turn`。后者用股票日 K 日期匹配 PostgreSQL `core_serving.equity_qfq_nineturn_daily` 的预计算结果。DG 原始九转算法保留连续计数，页面组装只生成 1–9 标记。原有 `/kline` 已一次计算日 K 和各个日线指标，输入会话统一准备复权收盘价。[日线九转取数](https://github.com/chiuser/goldenshare/blob/3caf9436c9d476648f3a494bb9b1df16751adc51/src/biz/queries/wealth/market/stock_nine_turn/stock_nine_turn_query.py#L57) · [本地日 K 调用](../../src/app/dependencies/stock_daily_technical_indicators.py#L183) · [首批及续页调用方](../../wealth/src/pages/stock-detail/StockDetailPage.tsx#L94)

本期新增日线 `nineturn` 算子，并把它接入本地股票详情的首批和续页。技术指标算子库的请求格式、数据源配置和数值输出格式沿用原合同。股票分钟、指数详情、Prod 股票详情及未切换的独立九转请求保持原行为。共同依赖只复用现有行情与执行接口，算子库无需依赖 DG 工程。DG 的生成与同步代码、数据文件、数据库表及部署配置均保持现行版本。

## 2. 算子接口与批次实现

### 2.1 注册和结果字段

新增 `packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/nine_turn.py`，在 [内置注册入口](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/__init__.py#L4) 冻结前注册。复用 `CalculationDefinition`、`Calculation`、`CalculationSession` 和 `CalculationOutput`。[算子定义与接口](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/calculation.py#L53)

```python
# 算子名称、算法版本和固定输入输出。
DEFINITION = CalculationDefinition(
    calculation_id="nineturn",
    algorithm_version="1.0.0",
    description="比较前第 4 根收盘价的连续九转计数，最高为 13",
    parameter_specs=(),
    input_fields=frozenset({"close"}),
    output_fields=(
        OutputField("up_count", "up_count", "DOUBLE", False, "无可比较的收盘价时为 0"),
        OutputField("down_count", "down_count", "DOUBLE", False, "无可比较的收盘价时为 0"),
    ),
    initialization="行情起点方向和计数均为 0",
    history_rule="首根目标前最多 16 根，批次之间保留前 4 根收盘价",
    units=(("up_count", "count"), ("down_count", "count")),
    supported_periods=("day",),
    public=True,
)
```

调用方在现有 `CalculationRequest.calculations` 放入 `{"calculation_id": "nineturn", "parameters": {}}`。返回的 `times` 与两个计数数组逐项对齐。收集器用 `DOUBLE` 输出，实际计数始终取整数值 0–13。注册说明按周期与运行环境已启用来源取交集，日线首期配置可用于股票原价日线、股票前复权日线和指数原价日线。日线首期的周期校验拒绝分钟、周线和月线。固定比较间隔和计数上限不作为参数开放。[注册能力查询](../../packages/technical_indicators/src/goldenshare_technical_indicators/discovery/catalog.py#L32) · [已启用来源](../../src/app/runtime/technical_indicators/composition.py#L34) · [周期和参数校验](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/dependencies.py#L41)

### 2.2 类、状态和 SQL

```python
@dataclass(frozen=True, slots=True)
class NineTurnCalculation:
    parameters: Parameters  # 工厂传入的已校验空元组。

    SQL_PACKAGE: ClassVar[str] = "goldenshare_technical_indicators.calculation"
    TABLE_ROLES: ClassVar = MappingProxyType({
        "state": ("ti_nineturn_state", "state"),
        "output": ("ti_nineturn_output", "batch"),
    })
    SQL_FILES: ClassVar[tuple[str, ...]] = ("nineturn_batch.sql",)
    FIXED_SQL_STEPS: ClassVar  # create_state、initialize_state、update_state。

    def input_requirement(self, session: CalculationSession, max_input_rows: int) -> HistoryRequirement:
        # close，跨批保留 4 根，单独计算预热 16 根，无需读到历史起点。
        ...

    def dependencies(self) -> tuple[Dependency, ...]:
        # 无其他指标依赖。
        ...

    def prepare(self, session: CalculationSession) -> None:
        # 登记本请求的状态表，写入方向 0、计数 0。
        ...

    def consume(self, batch: PriceBatch, session: CalculationSession) -> CalculationOutput:
        # 计算并返回本批新行。用本批末行更新状态。
        ...

    def release_batch(self, session: CalculationSession) -> None:
        # 只释放本批输出表。
        ...

    def release(self, session: CalculationSession) -> None:
        # 用引擎的清理模式释放剩余输出表和本节点状态表。
        ...
```

`input_requirement()` 返回 `HistoryRequirement(frozenset({"close"}), 4, 16, False, ("direction", "count"), DEFINITION.initialization)`。九转跨批只依赖前 4 根已处理的收盘价。多个指标同算时，输入会话仍按各算子的最大窗口保留行情。九转的方向及计数放在本请求节点的单行临时表 `state(direction INTEGER, count INTEGER)`。同一请求不同节点的表名由引擎追加节点编号。释放批次只删输出表，整次结束后释放状态。处理中断或发生错误沿用引擎清理。[已有状态与清理做法](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/kdj.py#L78) · [现有行情批次管理](../../packages/technical_indicators/src/goldenshare_technical_indicators/sources/session.py#L280)

新增 `calculation/sql/nineturn_batch.sql` 并加入 [SQL 资源白名单](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/sql_templates.py#L18)。资源已由 [包配置](../../packages/technical_indicators/pyproject.toml) 的 SQL 模式包含。SQL 仅操作本次请求的共享行情和自有临时表。

1. 对共享行情表按 `seq` 做 `LAG(close, 4)`。本批的前置重叠行要参与 `LAG`，比较结束后再按 `new_first_seq` 到 `new_last_seq` 过滤。两个边界由 `SqlStep.bindings` 绑定。每个新行按比较结果生成方向 `1`、`-1` 或 `0`。
2. 在本批新行内按方向切段。第一行、方向变化或相等归零处开始一个新段，使用段内 `ROW_NUMBER()` 取得局部计数。本批第一段方向与上批末行方向相同且非零时，加上状态表的 `count`。方向为 0 时计数归零。最后用 `LEAST(count, 13)` 封顶。
3. 按 `seq BIGINT, up_count DOUBLE, down_count DOUBLE` 建本批输出表。只有本批新行进入输出表，方向相反的一列填 0。用输出表内最大 `seq` 的一行回写状态方向和计数。`CalculationOutput` 声明相同的新行边界，公共收集器再按目标区间截取输出。预热的新行同样更新状态，但不会出现在最终结果。

`create_state` 和 `initialize_state` 负责一次性状态初始化。主文件对应 SQL 步骤 `nineturn_batch`，用固定表名角色 `price`、`state`、`output`，声明读取行情表和状态表，写入本批输出表。最后 `update_state` 声明读取本批输出表以及读写状态表，从本批输出表末行更新单行状态。每批最多产生与新行一样多的结果。取到已有的上一批状态后，下一批只需保留前 4 根收盘价。每次新请求由读取模块按合并后的历史需求取数，单算九转时最多额外取 16 根。

## 3. 股票日 K 后端接入

### 3.1 计算请求和结果映射

- 在 [日 K 计算指令构造](../../src/biz/services/wealth/market/stock_detail/stock_daily_kline_calculations.py) 保留 `STOCK_DAILY_CALCULATIONS` 原有 11 项，定义固定九转请求项及对应版本、结果字段。在该模块增加 `stock_daily_calculations(*, include_nine_turn: bool)` 返回本次期望项，并在 `build_calculation_request(source, *, include_nine_turn: bool = False)` 使用它。
- [本地日 K 后端](../../src/app/dependencies/stock_daily_technical_indicators.py#L183) 复用 `paginated` 作为 `include_nine_turn` 的值。`paginated` 要求本地 DG、显式 `tradeDate/endDate`、`endDate <= tradeDate` 且无 `startDate`。因此本地首批、续页各只有一次 `calculate()`。Prod 和普通日 K 调用继续使用原来的 11 项。`StockDailyKlineAppBackend.__init__` 只在 DG 装配时将九转加入现有注册版本校验。业务查询已有的日期、昨收和每日指标沿用原入口。
- [日 K 结果组装](../../src/biz/services/wealth/market/stock_detail/stock_daily_kline_service.py#L55) 的 `_validate_result(source, result, *, include_nine_turn: bool = False)` 使用同一 `stock_daily_calculations()`。`assemble()` 从现有 `paginated` 参数传入，由日 K 时间位置对齐两列计数。计数值须在 0–13 内且为整数值，两个方向不能同时大于 0，校验后再转 `int`。字段缺失、空值或错位沿用 `OutputContractError` 处理。
- 在 [现有九转标记规则](../../src/biz/services/wealth/market/nine_turn/nine_turn_response_policy.py#L82) 抽出 `build_nine_turn_marker(*, trade_date: date, trade_time: datetime | None, up_count: int, down_count: int) -> NineTurnMarkerDto | None`。已有 `_marker_from_row()` 继续负责匹配和数据库整数读取，再调用该组装函数。日 K 组装使用同一函数并传 `trade_time=None`。规则和原有行为一致，两个方向计数都不在 1–9 时返回空，9 使用完成标记。分钟时间的校验与时区转换继续只在生成标记时执行。旧入口仍接受大于 13 的数据集整数计数，它们在图上留空。

### 3.2 HTTP 回包

```python
class LocalStockDetailPagedKlineResponseDto(StockDetailKlineResponseDto):
    meta: LocalStockKlineMetaDto  # 包含现有 nextEndDate。
    nineTurnMarkers: list[NineTurnMarkerDto]  # 新增，必有，允许空列表。


class LocalStockDetailFirstKlineResponseDto(LocalStockDetailPagedKlineResponseDto):
    quote: StockQuoteSnapshotDto | None  # 沿用现有首批盘口。
```

在 [现有回包类型](../../src/biz/schemas/wealth/market/stock_detail.py#L212) 只给本地分页 DTO 加字段。各标记使用现有 `tradeDate`、`tradeTime`、`direction`、`sequenceNumber`、`completed`，按本批日 K 日期升序返回。日线的 `tradeTime` 为 `null`。有行情且无标记、以及既有的合法空日 K 回包，均须提供 `nineTurnMarkers: []`。计算只在有目标行情时发起。`/page-init`、原 `StockDetailKlineResponseDto`、Prod 的 OpenAPI、已有请求参数及 `nextEndDate` 均照旧。`/nine-turn` 和 `/minute-nine-turn` 沿用原回包。[路由的 DTO 分派](../../src/biz/api/wealth/market/stock_detail.py#L91) · [九转标记 DTO](../../src/biz/schemas/wealth/market/nine_turn.py#L16)

以已有的贵州茅台翻页样本为例，首批的 `tradeDate` 和 `endDate` 都是 `2026-11-19`，回包有盘口和该批标记。续页保持 `tradeDate=2026-11-19`，将首批 `nextEndDate=2024-10-29` 作为 `endDate`，回包含续页标记并省略盘口。[已有两批日 K 的真实日期](../../wealth/docs/pages/stock-detail/stock-detail-first-screen-and-local-dg-read-low-level-design-v1.md#本机切换后复验)

## 4. 本地股票前端接入

1. [股票日 K 前端 DTO](../../wealth/src/features/stock-detail/api/stockDetailApiTypes.ts) 新增 `nineTurnMarkers?: NineTurnMarkerDto[]`。共用前端需要同时读取原普通或 Prod 回包，因此类型为可选。本地首批及本地续页代码按各自既有的本地条件，要求该字段是数组，空数组表示合法结果。前后端使用同次构建切换。
2. [股票详情页](../../wealth/src/pages/stock-detail/StockDetailPage.tsx#L94) 的 `StockDetailLoad` 增加可选 `dailyNineTurnLayer: NineTurnLayerViewModel`。沿用首批已有的本地判断 `!("quote" in pageInit)`，在判断日 K 空态前验证本地标记字段是数组，类型错误沿用首屏请求错误。由 [视图模型适配器](../../wealth/src/features/stock-detail/api/stockDetailViewModelAdapter.ts) 新增 `buildStockDailyNineTurnLayer(markers)` 供首批成功时保存图层。有标记为 `READY`，并令 `message=null`。无标记为 `EMPTY`，空态沿用「当前窗口暂无九转标记」。`period="day"`，`data=null`，`errorCode=null`，`canRetry=false`。本地日线直接选该图层，`ensure("day")` 与九转重试回调均跳过独立请求。分钟和 Prod 继续使用原有 `useNineTurnSeriesRegistry`。切股、切日期和迟到回包使用 `requestKey` 与现有取消逻辑。
3. [本地续页控制](../../wealth/src/features/stock-detail/controller/useStockDailyHistory.ts#L95) 从 `payload` 读取本批 `nineTurnMarkers`，与身份、日期、游标一起验证，通过后再更新 `nextEndDate`、已加载的图和批次列表，空批也必须有标记数组。将 `HistoryPage.nineTurn` 的独立请求状态换成 `nineTurnMarkers: readonly NineTurnMarkerDto[]`。只保留 `trend` 的独立加载状态及重试，删除此处日线九转 API 请求、`supportsNineTurn` 和九转独立重试分支。日 K 续页失败保留已有图表、盘口、页面日期和本批游标。用户下次向左拖按原逻辑重试同一个截止日。
4. [日 K 图表](../../wealth/src/features/stock-detail/chart/StockChartWorkspace.tsx#L67) 按已加载日 K 日期合并首批和续页标记，沿用已有 `useNineTurnChartLayer` 定位。合并后任何一批有标记时为 `READY`，因此首批无标记、续页有标记时不会继续显示空提示。沿用九转开关和 9 的样式，开关只控制显示。趋势通道错误仍单独显示和重试。Prod 原日线九转图层的状态与重试沿用原路径。[图层状态与提示](../../wealth/src/features/nine-turn/model/nineTurnTypes.ts) · [标记绘制](../../wealth/src/features/nine-turn/controller/useNineTurnChartLayer.ts)

## 5. 预算与恢复

- 单独请求九转时，交付给算子的行情最多是目标根数 `T` 加 16，默认最多 516 根，历史短时以实际根数为准。股票详情默认请求 500 根并同算现有指标，股票现有 MACD、KDJ 默认参数的预热需求都是 500 根。历史充足时同页输入仍是 1000 根，九转不增加这次请求所需的源行情、复权因子范围或复权次数。这里的根数指输入会话交付的 K 线，文件投影、定位和磁盘读量单独记录。[历史合并](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/history.py#L38) · [现有预算](technical-indicator-operator-library-implementation-lld-v1.md#7-预算停止和重试)
- 维持现有默认 8,192 根输入批次。在默认股票详情样本中，1000 根可作为一批交付。跨多个批次时每批九转读取本次共享窗口，并保持一个状态行。主计算 SQL 的 `processed_rows` 按 `batch.new_row_count + batch.history_rows + 1` 记录共享窗口及状态行，状态回写单独按本批输出根数和一个状态行计量。这是逻辑处理量。九转最多在 HTTP 回包添加 `T` 个标记，默认上限 500，实际以本批有标记的日期为准。当前日 K 指令由 11 项增至 12 项，默认算子请求项上限为 16。[现有设置](../../src/foundation/config/settings.py#L85)
- 沿用现有请求期限和清理预算。默认总目标 8 秒，清理预留 2 秒。500 根首批和续页分别对照同一正式 DG 样本的现有用时。已记录的常用本地服务贵州茅台两页为 4.738 秒、3.769 秒，属于历史实测。开发验收重新记录用时、`source_rows`、文件数、复权批次数、SQL 处理行、回包大小及浏览器请求数。九转与已有指标合算的读量和复权次数对比同一输入的原指令。现有时限内失败应定位实际开销。[既有本机验收记录](../../wealth/docs/pages/stock-detail/stock-detail-first-screen-and-local-dg-read-low-level-design-v1.md#本机切换后复验)
- 取消或异常后由现有输入会话、引擎、并发许可清理。九转状态仅在本次计算中有效。重试预算按同批的完整读取、计算与清理重新计量。验收固定同一股票，按第 6 节跑首批、续页和一次中断后的同页重试。以每次有足够历史、耗用完整输入范围计算，三个成功请求合计最多交付 3000 根行情给内核，另记录中断请求在取消前已实际处理的量。两环境的正式数据只读，计算不发布任何数据。

## 6. 验收与开发文件

| 阶段 | 验收与证据位置 |
| --- | --- |
| 1. 算子注册和基础值 | 新增 `tests/foundation/technical_indicators/test_nine_turn_calculation.py`。走 `TechnicalIndicatorService.calculate()` 验证公开注册、日线支持、拒绝非空参数和非日线、每个日期两个结果字段。用现有配置测试验证股票前复权、股票原价和指数原价日线能力的枚举。 |
| 1. 数值边界 | 用独立字面预期测试前 4 根为零、严格方向、相等归零、达到 9 后继续、达到 13 后保持、换向重启。用收盘价 `0,1,…,16` 与 `4,1,…,16` 对照最后一根分别为 13 和 12，两者最近 15 根历史加当前根相同。整段和从中间请求比对重叠结果。用 1 根、能让 9 和 13 落在跨批边界的分批、一次整批三组验证 `LAG` 与封顶状态。覆盖预热输出被截去及同请求与 MA、MACD、KDJ 合算。 |
| 1. 正式来源只读 | 从本地正式 DG 取 `600519.SH` 的一个有界前复权日线区间，用同一份实际前复权收盘价核对独立九转预期。复用 [DG 公式覆盖到 10 的用例](../../lake_console/orchestrator/tests/test_nineturn_formula.py#L69)，增加封顶独立预期。在相同输入上比对 DG 全计数的 `min(count, 13)`，按请求 `times` 对齐。另用已启用的股票原价和上证指数原价日线各一组有界日线请求验证公开能力。 |
| 2. 后端合同 | 扩充 [日 K 组装测试](../../tests/test_stock_daily_kline_service.py) 与[真实路由隔离测试](../../tests/app/technical_indicators/test_stock_daily_source_repair.py)。覆盖首批有盘口、续页无盘口、`nineTurnMarkers` 顺序、0 与 10–13 不画、空列表、非法结果按现有错误返回。旧 PG 九转结果表在本地日 K 验收中设为不可读，断言首批和续页仍各完成一次算子计算。Prod 和本地普通日 K 回包无新字段，未选九转计算。旧日线及分钟九转的 HTTP 与原标记规则继续回归。 |
| 2. 前端与浏览器 | 扩充 [股票详情页测试](../../wealth/src/pages/stock-detail/StockDetailPage.test.tsx)、[续页 Hook 测试](../../wealth/src/features/stock-detail/controller/useStockDailyHistory.test.tsx)与[日 K 图表测试](../../wealth/src/features/stock-detail/chart/StockChartWorkspace.test.tsx)。正向断言首批、续页、切股和首批无标记、续页出现标记。负向断言本地日线打开、向左拖和开关九转均不请求 `/nine-turn`。覆盖标记字段缺失时续页保留已有图和盘口且重试同一个截止日。保留分钟与 Prod 原请求测试、趋势通道独立重试。执行 Wealth 类型检查、相关 Vitest 和构建。用实际本地接口与浏览器完成 500 根首批和 500 根续页，再核对分钟和上证综指原行为。 |

本机切换前检查同一构建的前后端，以 `600519.SH`、页面日期 `2026-11-19` 复用已有首批/续页日期范围。保留上一套本地构建以便成对恢复。完成真实验收后，再更新股票详情字段来源表中的现行九转路径。

## 7. 开工前独立审计

**2026-11-22 审计结论。方案与 LLD 口径一致，可以从第 1 阶段开始。** 对照整体算子库设计、现行股票日 K 和九转入口、现有页面及测试，确认读取、复权、预热、日 K 组装和图表的改动位置。正式 DG 数据与本地浏览器的验收在开发后执行。

- **算子库。** 用 CodeGraph `codegraph_explore` 核对注册、预热合并、共享行情、SQL 会话和结果收集，再逐项核对源码。确认九转只需新增算子及 SQL 注册，沿用现有程序准备的收盘价。按 §2 的步骤在内存 DuckDB 验证分段 SQL，以独立的逐根向前计数作参照，116 组整段、切片及分批组合一致。另验证 13 与 12 的样本最近 15 根历史完全相同，最早的第 16 根会改变结果。这次验证使用小样本 SQL，正式算子及 DG 接入在第 1 阶段验收。
- **后端与前端。** 核实 `paginated` 覆盖本地首批和续页。浏览器首批与续页目前分别调用独立的日线九转接口，接入时两个调用点都要切换。复核后明确续页先验标记字段再推进游标，避免失败后错过本批，并补上首批无标记、续页出现标记的显示用例。普通日 K 和 Prod 继续适用原回包，相关既有分支保留。
- **现有回归。** 算子注册与输出、股票日 K 组装及隔离路由共 68 项通过。股票详情页、历史续页和日 K 图表共 33 项通过。后端回归通过 `PYTHONPATH` 使用仓库里的算子库源码，与现有本地启动脚本一致。两组回归均针对当前代码，现有行为符合本专项的接入前提。[本地启动脚本使用的源码路径](../../scripts/local-build-and-run.sh#L219)

## 8. 阶段 1 实施与独立审计

**2026-11-22 审计通过。** 阶段 1 的变更限于算子及其注册、SQL 资源清单和测试。用 CodeGraph `codegraph_explore` 核对注册至输出的共享调用链，再检查实际实现和测试。新算子只读取共享收盘价，两列计数随 `times` 对齐，状态随当前请求清理。股票详情的业务接入和浏览器验收在阶段 2 执行。[九转算子](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/nine_turn.py) · [批次计算 SQL](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/sql/nineturn_batch.sql)

| 方案要求 | 实施审计结果 |
| --- | --- |
| 日线算子合同与封顶 | `nineturn` v1.0.0 无可调参数，公开股票原价、股票前复权及指数原价日线。验证分钟、周、月都被拒绝。按字面预期核对前 4 根、相等清零、换向、连续计数越过 9 和在 13 封顶。 |
| 预热与分批 | 独立请求额外读取最多 16 根实际日 K，预热行不会出现在输出。保持最近 15 根历史相同，只改第 16 根，首根结果由 13 变为 12。按 1、12、16、64 根分批验证结果，同段日期计数逐根一致。取消用例在生成一批输出后中断，确认状态表和输出表都释放，重试从头计算。 |
| 正式 DG 有界只读 | 贵州茅台 `600519.SH` 前复权日线从 2026-10-26 至 11-19 返回 19 根，交付 35 根含 16 根预热。用同一份前复权收盘价和 DG 原始公式对照，两列计数封顶后 19 个日期逐根一致。整批、每批 12 根和单算最后 2 根的重叠输出也一致。贵州茅台与上证综指 `000001.SH` 的不复权九转各核对 3 根。 |
| 与原日 K 指令共用行情和复权 | 同一贵州茅台前复权请求，返回 11-18 和 11-19 两根日 K。加入九转前后均交付 502 根行情，库统计文件数均为 1,509，复权各 1 次，原 11 项计算结果一致。逻辑 SQL 处理量从 21,649 行增至 23,662 行，两次样本耗时分别约 3.35 秒和 2.06 秒。此处只记录单次观测，阶段 2 验现有 500 根页面请求。 |

算子库和股票日 K 相关回归共 337 项通过，含 13 项新增九转用例及 SQL 资源核对。相邻的 DG 指数周月线回归 12 项通过，DG 原九转公式隔离测试 5 项通过。更大范围试跑中，12 个旧测试文件仍引用已移除的 `CalculationInstance`，已用变更前的 `c59bd35d6` 复现。另有 11 个指数周月线数据库用例在隔离 PostgreSQL 监听端口时被执行环境拦下，未进入断言。阶段 1 结论依据本节专项回归和 DG 只读核验。[九转专项测试](../../tests/foundation/technical_indicators/test_nine_turn_calculation.py) · [SQL 资源核对](../../tests/architecture/test_technical_indicator_dependencies.py#L62)

## 9. 阶段 2 实施与独立审计

**2026-11-22 隔离本机验收通过。** 浏览器运行同一轮构建的 Wealth 前端。实际股票日 K、趋势通道、股票分钟和上证综指日线接口读取正式 DG，登录、自选和顶部指数条使用隔离数据。当时常用本机服务尚未切换。用 CodeGraph `codegraph_explore` 核对本地日 K 调用、合同、首屏和续页的消费端。复查实际组装确认只有本地分页分支请求九转，Prod 与普通本地日 K 使用原合同。无标记时回包为 `nineTurnMarkers: []`。[本地日 K 调用](../../src/app/dependencies/stock_daily_technical_indicators.py#L183) · [结果校验与组装](../../src/biz/services/wealth/market/stock_detail/stock_daily_kline_service.py#L56)

| 场景 | 贵州茅台 `600519.SH` 实测 |
| --- | --- |
| 首屏 | `/page-init` 确定页面日期 2026-11-19。日 K 回包 500 根，覆盖 2024-10-30 至 2026-11-19，含 452 个九转标记和盘口。盘口收盘价 1460.21 元，与末根日 K 一致。HTTP 约 4.95 秒，回包 383,664 字节。 |
| 向左翻页 | 拖动触发一次续页，带原页面日期 2026-11-19，并以 `nextEndDate=2024-10-29` 为截止日。返回 2022-09-30 至 2024-10-29 的 500 根和 453 个九转标记，省略盘口，下一批截止日为 2022-09-29。浏览器在 2024-07-18 的行情区核到九转标记仍可绘制，右侧盘口保持 1460.21 元。HTTP 约 4.90 秒，回包 389,568 字节。 |
| 请求与资源 | 打开、拖动和开关九转共触发两次日 K 请求、零次独立日线九转请求。每次日 K 调用只计算一次，含 12 项，交付 1,000 根含预热行情，复权 1 次。每次库统计文件数为 3,003，逻辑 SQL 处理 48,571 行。两页九转日期各与该页日 K 逐日匹配，浏览器无脚本和控制台错误。 |
| 断开与重试 | 客户端断开已取得名额的续页请求，约 52 毫秒后观察到占用、等待均归零。补测同一中断点时，取消前交付给算子的行情为 0 根。同一截止日重试约 5.43 秒返回 500 根，九转标记和分页信息与前次成功回包一致。 |
| 其他入口 | 趋势通道两批独立请求均通过。切 30 分钟后，分钟行情、指标和独立九转三个原接口均返回 200。实际本地上证综指日线仍返回 500 根。核对本地与 Prod 配置生成的 OpenAPI，新增必填数组仅在本地首批和续页模型，两个环境的日 K 请求参数一致。 |

后端 59 项、前端专项 50 项及共享图表 44 项回归通过，Wealth 类型检查和隔离构建通过。覆盖旧独立九转、普通本地日 K、空标记、非法算子结果、迟到请求以及续页缺字段后重试原截止日。隔离验收之后的实际运行情况见[本机切换后复验](#10-本机切换后复验)。

## 10. 本机切换后复验

2026-11-22｜常用本机服务的股票日 K 已返回九转标记。浏览器仍加载 2026-11-20 生成的 Wealth 静态前端，实测会继续请求独立日线九转。常用的 `scripts/local-build-and-run.sh` 构建的是 `frontend`，股票详情页由本机 Web 的 `/wealth` 提供，读取 `wealth/dist`。Wealth 的构建命令为 `npm --prefix wealth run build`。本次在临时目录用已提交的代码构建 Wealth，避免带入工作区的其他修改。构建通过后先复制带内容指纹的静态资源，再切换 `index.html`，保留浏览器已加载页面引用的旧资源。随后在同一服务复验股票日线首屏、九转开关和向左翻页。[Wealth 静态资源入口](../../src/app/web/app.py) · [本机启动脚本](../../scripts/local-build-and-run.sh)

构建和类型检查通过。浏览器实际加载 `/wealth/assets/index-YQ2DMgaX.js`。以贵州茅台 `600519.SH` 复验，`/page-init` 返回的页面日期为 2026-11-19，两次 `/kline` 请求都保留该日期，股票接口读取正式本地 DG。登录、自选和顶部指数条使用隔离数据。

| 场景 | 常用本机服务实测 |
| --- | --- |
| 首屏 | `endDate=2026-11-19`，返回 2024-10-30 至 2026-11-19 的 500 根日 K 和 452 个九转标记。首批盘口收盘价为 1460.21 元，与末根日 K 相同。 |
| 向左翻页 | `endDate=2024-10-29`，取自首批的 `meta.nextEndDate`。返回 2022-09-30 至 2024-10-29 的 500 根日 K 和 453 个九转标记，省略盘口，下一批截止日为 2022-09-29。浏览器拖到 2024-10-22 所在区间，核到历史九转标记仍可绘制，右侧盘口保持 1460.21 元。 |
| 九转显示与请求 | 两批的标记逐日对应各自的 K 线。九转开关隐藏和恢复绘制，打开首屏、向左翻页和切换九转共触发两次 `/kline`，独立 `/nine-turn` 请求为零。切换后浏览器验收无脚本和控制台错误。 |

首次浏览器探测在切换 Wealth 前收到过一次日 K HTTP 500，响应无具体原因。随后直接请求首批和续页均返回 200，使用新前端复验两批也均返回 200。股票详情来源主表已按切换后的实际行为更新。[本地股票日线九转字段](../../wealth/docs/pages/stock-detail/stock-detail-field-source-audit-v1.html#local-daily-nine-turn)


<a id="local-index-nine-turn-lld"></a>

## 11. 本地指数日线和分钟线九转

2026-11-25｜阶段 1–3 已通过本机隔离验收。对应[方案 §5](technical-indicator-nine-turn-plan-v1.md#local-index-nine-turn-plan)。本节沿用 §2 的计算、预热和结果合同，补齐本地指数的接入。现行指数日 K、分钟取数及分页的实现与实测见[指数详情 LLD §28–29](../../wealth/docs/pages/index-detail/index-detail-low-level-design-v1.md#local-index-daily-library-expansion-lld)。

### 11.1 阶段 1｜为本地指数分钟启用九转算子

- [九转定义](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/nine_turn.py)继续使用 `NineTurnCalculation`。为 DG 运行时的定义追加 `("index", "<频率>m", "none")`，频率为 5、15、30、60、90、120。保留既有日线及股票组合。`index` 的 1 分钟、周线和月线继续按现有不支持规则处理。
- 在[内置注册装配](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/__init__.py)给 `create_builtin_registry` 增加可选关键字 `enable_index_minute_nine_turn: bool = False`。启用时只替换九转定义的 `additional_sources`，共用原工厂、版本、参数和 SQL。[运行时装配](../../src/app/runtime/technical_indicators/composition.py)按现有 `config.data_location == "dg"` 传入。这样 Prod 既有 5 分钟来源不会因共用注册表获得新的九转能力。默认注册行为、通用请求字段和环境设置照旧。
- 日线复用 `index_daily` 的 `silver/index_daily` 普通日线。分钟调用现有 `TechnicalIndicatorService.calculate_index_minutes_recent(request, output_limit=MAX_INDEX_MINUTE_LIMIT)`，按 `DG_RECENT_INDEX_MINUTE_DATASETS` 解析。5、15、30、60 分钟都是正式 DG `gold/quote/major_index_mins` 的同频不复权行情。90／120 分钟分别取 `silver/quote/major_index_mins` 的 `30min`／`60min` 分区，沿用现有 SQL 合成后才向算子交付。 [数据集位置](../../packages/technical_indicators/src/goldenshare_technical_indicators/configuration/datasets.py) · [分钟读取及合成 SQL](../../src/foundation/clients/technical_indicator_index_minutes.py)
- 业务传 `security_type="index"`、指数代码、周期、`adjustment="none"`、现有时间上下界和 `latest_rows=limit`，计算项为 `{"calculation_id": "nineturn", "parameters": {}}`。截止时间使用上海时区。用现有读取模块按行情时间、根数和历史需求批量读文件。九转与同次请求中的其他算子共用这批行情。单独计算最多额外需要 16 根目标周期 K 线；同批计算取已有指标各自预热需求的最大值。90／120 分钟的 16 根指合成后的根数。已有读数、合成、单位换算、预热规则和 `nineturn_batch.sql` 均直接复用。

### 11.2 阶段 2｜日 K 回包带九转

1. **后端。** [`run_index_daily_kline`](../../src/app/dependencies/index_daily_technical_indicators.py)只在 DG 的 `_DG_CALCULATIONS` 增加九转。[日 K 查询服务](../../src/biz/queries/wealth/market/index_detail/index_detail_kline_query_service.py)的 `_build_recent_daily_kline` 从结果按 `calculation_id` 取 `price`、`nineturn`，以余下原计算实例调用 `apply_calculated_kline_factors`。该校验按原清单执行。以已核对的 `result.times` 对齐两列计数和 `target_bars`，按 §3.1 校验并转成整数，调用 `build_nine_turn_marker(trade_date=day, trade_time=None, ...)`。每个日期最多一枚标记。指标和九转都随这一次计算返回，目标为空沿用原日 K 空页流程。
2. **HTTP。** 在[普通日 K DTO](../../src/biz/schemas/wealth/market/index_detail.py)增加 `LocalIndexDetailDailyKlineResponseDto(IndexDetailKlineResponseDto)`，字段 `nineTurnMarkers: list[NineTurnMarkerDto]` 必有，合法空页或没有 1–9 标记时为 `[]`。在[调试 DTO](../../src/biz/schemas/wealth/market/index_detail_debug.py)及[`kline_response`](../../src/biz/queries/wealth/market/index_detail/debug_response.py)增加相应的本地日线投影，声明同一字段并保留诊断内容。普通、调试的本地路由各声明对应 DTO，Prod 和周月线继续用原类型。请求 `GET /index-detail/kline` 仍用原来的 `tsCode, period=day, startDate, endDate, limit`，首屏和向左翻页显式传 `limit=500`。返回现有 `meta.nextEndDate`。本地九转计算或结果错误走原日 K 错误，续页失败保留已显示行情并重试原截止日。独立日线 `/nine-turn` 继续服务 Prod 和现有接口调用。
3. **前端。** 在[`indexDetailApiTypes.ts`](../../wealth/src/features/index-detail/api/indexDetailApiTypes.ts)声明本地日 K 字段；共用调用侧用回包中的数组识别内嵌九转，`[]` 同样识别成功，Prod 回包走原独立查询。[`useIndexDetailController`](../../wealth/src/features/index-detail/controller/useIndexDetailController.ts)保存首批，[`useIndexDailyHistory`](../../wealth/src/features/index-detail/controller/useIndexDailyHistory.ts)随每批日 K 保存标记，按现有历史页显示时机接到图上。首屏已有该字段时，续页也须包含数组，失败时游标保留。[`IndexDetailPageView`](../../wealth/src/pages/index-detail/IndexDetailPageView.tsx)以本地回包给日线图和技术面摘要提供标记，本地成功链路跳过 `ensure("day")` 和续页九转独立请求。摘要显示首批最后一根 K 线对应的标记；当天没有标记时显示空，向左翻页不回写摘要。复用既有图层开关及时间位置，无需前端计算计数。

### 11.3 阶段 3｜分钟行情带九转，技术面也从算子取

1. **共用读取。** [`IndexMinuteCalculationReader`](../../src/biz/queries/wealth/market/index_detail_minutes/index_minute_calculation_reader.py)给 `read_bars(request)` 的计算清单按现有六档追加 `nineturn`，复用 `price` 的时间轴，`_result_columns` 增加两列计数。提供同类的 `read_nine_turn(request)` 供摘要查询，只提交九转计算项。两者使用同一个按根数及时间边界的读取过程。保留 `read_indicators(request)` 与现有独立常用指标的加载及失败行为。对 `899050.BJ` 沿用现有分钟空结果分支，在调用读取器前返回。[原分钟查询服务](../../src/biz/queries/wealth/market/index_detail_minutes/index_detail_minutes_query_service.py)
2. **同批组装。** `IndexMinutesResponseDto` 增加必有的 `nineTurn: NineTurnSeriesDto | None`。5、15、30、60、90、120 分钟时，[分钟查询服务](../../src/biz/queries/wealth/market/index_detail_minutes/index_detail_minutes_query_service.py)从同批返回行组装 `nineTurn`。沿用[共享组装函数](../../src/biz/services/wealth/market/nine_turn/nine_turn_response_policy.py) `build_nine_turn_response` 和现有股票分钟的组装方式。每根的键为 `tradeDate, tradeTime`，分钟时间带 `+08:00`。有行情时 `sourceRowCount == matchedRowCount == count`、`missingRowCount=0`，零计数也算匹配。合法空页是九转 `EMPTY`。1 分钟为 `nineTurn: null`。图表九转异常沿用 `/minutes` 的读取／计算错误，对同一窗口重试。常用指标请求失败时，已返回的 K 线和九转可继续显示。
3. **独立摘要接口。** 在 [App 分钟装配](../../src/app/dependencies/index_minute_technical_indicators.py)把 `/minute-nine-turn` 接到同一算子运行时和 `IndexMinuteCalculationReader.read_nine_turn`。[API 路由](../../src/biz/api/wealth/market/index_detail_minute_nine_turn.py)参照现有股票分钟九转的异步装配，沿用鉴权、七个请求字段、`NineTurnSeriesDto` 及已发布的 `NT_*` 错误码。[查询服务](../../src/biz/queries/wealth/market/index_minute_nine_turn/index_minute_nine_turn_query_service.py)复用上一项的分钟结果组装。省略截止日时仍读取最新已发布行情，并按原独立接口规则用本地当天生成九转状态。诊断只打印实际行情来源、文件数和耗时。运行链改为依赖现有指数分钟行情就绪条件，[路由注册](../../src/app/api/v1/router.py)与 [page-init 能力](../../src/biz/queries/wealth/market/index_detail/index_detail_page_query_service.py)共用该条件。移除生产代码对 DG 主要指数分钟九转成品目录的就绪判断和读取器装配，复用现有环境配置。保留已开放的指数及周期范围。
4. **请求与游标。** `/minutes` 和 `/minute-nine-turn` 都使用 `tsCode, freq, endDate, limit, cursor`，独立九转继续允许 `debug`。默认 500 根，参数范围 1–500。[读取优化 LLD §14](technical-indicator-read-optimization-low-level-design-v1.md#minute-page-limit-lld)。行情顶层游标仍为现有 bars v1；独立九转和同批 `nineTurn.meta` 使用 [原九转游标编解码](../../src/foundation/clients/local_lake/nine_turn_minute_contract.py)及 `dataset="index_minute_nine_turn"`。游标绑定 `tsCode/freq/endDate`，原 `startDate` 槽固定为 `null`。日线九转仍使用现有请求合同。 [现行分钟日期合同](technical-indicator-read-optimization-low-level-design-v1.md#local-start-cleanup-lld)。分钟算子结束时间取原截止与游标首根之前 1 微秒的较早值。下一页游标来自内核 `has_more` 和实际返回首根。页面继续在已取的分钟范围内移动；游标兼容在接口层验收。
5. **页面调用。** [`useIndexMinuteSeries`](../../wealth/src/features/index-detail/controller/useIndexMinuteSeries.ts)把 `/minutes` 内的九转随当前指数、周期、日期一同缓存，再由 `adaptNineTurnSeries` 交给分钟图。[`IndexDetailPageView`](../../wealth/src/pages/index-detail/IndexDetailPageView.tsx)打开当前图时只用这份九转，原分钟图重试按该窗口重新发 `/minutes`。技术面打开后，已取到的当前窗口复用行情回包，技术面里尚未加载的其他周期才使用独立接口。周期切换时仍按现有请求取消及身份判断丢弃迟到响应。摘要保持原有周期列表和「末根没有标记显示空」规则。1 分钟沿用无九转开关，北证 50 分钟沿用空态。普通页和使用同一个页面视图的本地调试入口一同回归。

### 11.4 资源、验收和切换

- **读取与性能。** 复用 [设置中的算子预算](../../src/foundation/config/settings.py)和各接口的限制。日线一批一次行情计算；分钟行情及九转一次，独立常用指标仍为原请求。按当前行情 SQL 一批传入一组文件，九转只在内存中的已有行情上运行。原既定 1.5 秒 P95 目标、5 秒硬门禁和每个分钟响应 5,000,000 字节上限继续用于验收。按同一标的和日期测首轮及取消后的同参重试，记录文件数、读取 SQL 数、目标与实际预热根数、响应体和耗时。验证原分钟合同的首批及续页各 5,000 根代表窗口，超 5 MB 走原 HTTP 400；实际回包大小待开发后测量。[已有指数分钟合同与性能依据](../../wealth/docs/pages/index-detail/index-detail-minutes-api-contract-v1.md#6-m5-b-正式验收与切换边界)
- **恢复。** 请求失败或取消沿用算子会话资源清理，重试重新计算原窗口。首屏及摘要的日期锚保持 `page-init` 回包值，日线续页和独立分钟九转拿各自游标。前后端按阶段同次切换、回退同批部署版本。实现前把批准后的回包字段及其范围同步到现有指数日线、分钟 API 合同，切换后再更新总审计 HTML 的实际数据来源。
- **阶段 1。** 在 [九转计算测试](../../tests/foundation/technical_indicators/test_nine_turn_calculation.py)和 [指数分钟读取测试](../../tests/foundation/technical_indicators/test_index_minutes_recent.py)增补定向用例。用可手算序列验证 1–9、10–13、换向、等价归零和首根预热；以实际 DG 同一标的有界窗口对照六档单算与同行情合算。核对合成周期按合成后收盘比较。另验收 1 分钟以及 Prod 注册仍拒绝新的指数分钟九转组合。
- **阶段 2。** 回归 [本地指数日 K HTTP](../../tests/web/test_wealth_index_detail_dg_kline.py)、[独立日线九转](https://github.com/chiuser/goldenshare/blob/dcb79bad0299a3a11403606328267edb3b27c24e/tests/web/test_wealth_index_nine_turn_api.py)和 [指数详情页面](../../wealth/src/pages/index-detail/IndexDetailPage.test.tsx)。用上证综指、深证成指、北证 50、中证 A500 覆盖全页及短页。实际请求首屏和上一页，按日期与独立读到的旧标记对照，复核边界差异、无标记与空页。浏览器向左翻页和打开技术面时，确认本地日线独立请求为零，原日期、光标和趋势通道行为正常。
- **阶段 3。** 回归 [分钟 HTTP](../../tests/web/test_index_detail_minutes_api.py)、[独立分钟九转](../../tests/web/test_wealth_index_minute_nine_turn_api.py)和 [分钟图控制](../../wealth/src/features/index-detail/controller/useIndexMinuteSeries.test.tsx)。用上证综指或深证成指的有界真实窗口逐档验收六频，以 90／120 分钟核对时间键、旧游标续页和合成后的收盘价。对照旧标记时若来源收盘价或时间键不同，用本次实际 K 线独立复算该处并记录原因。浏览器确认当前图表与摘要共用一次九转结果，未加载周期的摘要从独立接口拿到算子结果，1 分钟无九转、北证 50 分钟为空，常用指标失败时行情和九转还可显示。通过隔离数据或读数追踪验证两个新路径都无需读取 DG 主要指数分钟九转成品。复验 Prod 分钟路由仍未开放。
- **验收后盘点。** 用实际浏览器网络和接口调用确认本地指数详情依赖退出。保留旧独立日线接口的 Prod 消费和DG 生成、同步等外部依赖的审计记录。旧数据源的对照限代表性指数、周期和窗口，不做全量扫描。


<a id="local-index-nine-turn-phase-one-audit"></a>

### 11.5 阶段 1 实施与独立审计（2026-11-25）

**实施通过。** [内置注册](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/__init__.py)复用原九转定义和工厂，在[本地运行时](../../src/app/runtime/technical_indicators/composition.py)按 `data_location="dg"` 启用六档指数不复权分钟九转。只追加适用周期，[原计算及 16 根预热](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/nine_turn.py)沿用。阶段 2 的日 K 回包与阶段 3 的分钟接口、摘要和页面各在后续验收。

**代码与回归。** 用 CodeGraph 和当前源码对照运行时、注册表、分钟按根数入口及合成 SQL。52 项定向测试通过，覆盖默认注册、DG 与 Prod 装配、指数 1 分钟仍拒绝、股票日线九转、计数及换向、16 根预热、已有分钟读取与量额，以及 90／120 分钟用合成后收盘价计算。Prod 的旧 5 分钟区间九转请求在读取前按原规则拒绝。 [注册测试](../../tests/foundation/technical_indicators/test_nine_turn_calculation.py) · [分钟计算测试](../../tests/foundation/technical_indicators/test_index_minutes_recent.py)

**实际 DG 只读对照。** 用上证综指 `000001.SH` 截至 2026-11-17 15:00 的样本，独立从有限日期的 Parquet 读取时间和收盘价。90／120 分钟分别从 Silver 30／60 分钟取各窗口最后一根有效收盘价，再按前第 4 根独立复算。日线 12 根、各分钟周期 24 根的时间、收盘价和两列计数逐根一致。单算九转均预热 16 根，与价格和 MA20 合算预热 19 根。与只算价格和 MA20 的对照相比，加入九转后两者结果一致，读到的文件数也一致。六档分钟每次取数各用一条批量 SQL，同算九转前后每次选择同一批文件。

| 周期 | 单算／同算的算子记录文件数 | 单算／同算的单次算子耗时（毫秒） |
| --- | --- | --- |
| 日线 | 29／32 | 442／136 |
| 5 分钟 | 1／1 | 64／54 |
| 15 分钟 | 3／3 | 63／55 |
| 30 分钟 | 5／6 | 71／55 |
| 60 分钟 | 10／11 | 74／56 |
| 90 分钟 | 14／15 | 612／57 |
| 120 分钟 | 20／22 | 157／60 |

独立复算每个周期读取 1–28 个已限定日期的文件。表中为本机单个算子请求实测。另以相同的 120 分钟参数做取消和重试。首轮 87 毫秒，注入取消后约 1.1 毫秒释放资源，九转输出表和状态表均清理。重试 73 毫秒，一条 SQL 读取相同 22 个文件，24 根目标结果与首轮一致。HTTP 体积与页面性能在对应接入阶段实测。


<a id="local-index-nine-turn-phase-two-audit"></a>

### 11.6 阶段 2 实施与独立审计（2026-11-25）

**通过隔离验收。** [指数日 K API 合同 §5.7](../../wealth/docs/pages/index-detail/index-detail-api-contract-v1.md#local-index-daily-kline-api)确定了本地 `nineTurnMarkers`。后端在一次 DG 日 K 计算里组装行情、原有指标和九转，普通、核验回包均有标记数组。合法空页的数组为 `[]`。本地 OpenAPI 保留带标记的类型，旧 Prod 日 K 和独立九转合同沿用原类型。用 CodeGraph 与源码检查了日 K 装配、核验投影、历史控制和技术面摘要。

**实际来源对照。** 隔离路由读正式 DG 普通指数日线，以独立的收盘价序列复算每批 1–9 标记并逐日比对。用本地已配置的只读连接对照 Prod `core_serving.index_nineturn_daily`，查询仅含四个指数、下表日期区间以及 `ts_code, trade_date, close, up_count, down_count`，最多返回 2,970 行。实际对照 2,970 行，收盘价和标记全部一致。

| 指数 | 页锚 | 首屏根数／标记数 | 续页根数／标记数 | 最早核对日期 |
| --- | --- | --- | --- | --- |
| 上证综指 | 2026-11-17 | 500／453 | 500／439 | 2022-09-28 |
| 深证成指 | 2026-11-17 | 500／452 | 500／440 | 2022-09-28 |
| 北证 50 | 2026-11-17 | 500／461 | 447／383 | 2022-12-19 |
| 中证 A500 | 2024-10-30 | 23／19 | 历史到头 | 2024-09-23 |

核验接口的中证 A500 标记与普通接口一致，早于起点的请求返回空日 K、空标记和空游标。上证综指首轮与同参重试均用两批 SQL 读取 1,000 个行情文件，预热与目标各 500 根，算子另记录一份来源文件。一次注入取消约 11.8 毫秒清理资源，同参重试 414 毫秒，行情和标记一致。首轮 890 毫秒，回包 385,444 字节。这些是隔离本机样本的单次结果。

**浏览器。** 用本轮 Wealth 构建和本机隔离服务打开四只指数。页面日期和日 K 读正式 DG。登录、顶部指数、估值和成分统计使用隔离数据，趋势通道用受控回包核对请求范围。三只可翻页的指数都按上一页的 `nextEndDate=2024-10-25` 请求 500 根，北证 50 的短页结束历史，中证 A500 首屏即到头。打开技术面、切换九转及拖动的过程中，四只指数的独立日线九转请求均为零。续页保持页锚、盘口和首屏摘要，上证综指仍发出原首屏和续页两次趋势通道请求，后者使用实际续页首末日。最终浏览器验证无脚本或资源错误。

**回归。** 后端 73 项、Wealth 专项 83 项通过。类型检查、隔离构建通过。覆盖本地普通页与核验页、旧接口、首屏末根无标记时的摘要，以及续页缺少标记字段后重试原游标。本次验收范围为日线。分钟接入的实施与验收见 §11.7。

<a id="local-index-nine-turn-phase-three-audit"></a>

### 11.7 阶段 3 实施与独立审计（2026-11-25）

**通过本机隔离验收。** 本地 `/minutes` 一次计算并返回分钟行情与九转。技术面复用已加载分钟图的结果，其余已开放的摘要周期按原入口单算九转。常用分钟指标继续独立加载。用 CodeGraph 和源码核对路由装配、读取器、游标、Wealth 调用方及测试。Prod 配置下向三个指数分钟接口发请求，均返回 404。[指数分钟 API 合同 §3.4](../../wealth/docs/pages/index-detail/index-detail-minutes-api-contract-v1.md#34-九转)

**DG 实际行情。** 截至 2026-11-17，上证综指六档各取 500 根。每档独立查询与同批九转一致，按行情收盘价另写连续计数复算，全部 500 根的标记逐时间键一致。六档各截取 11 月 16–17 日的窄窗口与原 DG 主要指数分钟九转成品对照，共 82 根，标记全部一致。读取跟踪显示，每个行情请求提交一次 `price + nineturn`，每个独立九转请求只提交 `nineturn`，两种请求都用一条 DuckDB 查询批量读行情，实际各预热 16 根。读数路径只命中下表行情，独立的旧成品对照查询另行执行。

| 周期 | 读取行情 | 每个请求文件数 | 500 根分钟图回包耗时（毫秒） | 独立九转回包耗时（毫秒） |
| --- | --- | ---: | ---: | ---: |
| 5 分钟 | Gold 5 分钟 | 11 | 106 | 66 |
| 15 分钟 | Gold 15 分钟 | 33 | 111 | 67 |
| 30 分钟 | Gold 30 分钟 | 65 | 200 | 72 |
| 60 分钟 | Gold 60 分钟 | 129 | 224 | 81 |
| 90 分钟 | Silver 30 分钟合成 | 172 | 173 | 98 |
| 120 分钟 | Silver 60 分钟合成 | 258 | 188 | 106 |

**续页与限制。** 用原 v1 九转游标续读。90 分钟从 11 月 17 日 14:00 之前取到 11 月 16 日 15:00、11 月 17 日 11:00。120 分钟从 11 月 17 日 11:30 之前取到 11 月 16 日 11:30、15:00。两档均从相应 Silver 分钟文件核对合成 K 线收盘价，旧游标与同窗口时间键和标记一致。在当时的分页合同下，5 分钟用行情游标请求两批各 5,000 根，时间无重叠。每批一条 SQL 读取 105 份文件并预热 16 根，两批分别为 1,671,275 和 1,673,057 字节，耗时 188 和 173 毫秒。超出 10,000 根的参数请求返回 HTTP 400，5 MB 门禁由超尺寸回归覆盖。耗时为单请求样本。

**Chrome。** 使用隔离本地前后端和正式 DG 行情。深证成指 30 分钟图和摘要共用一次 `/minutes`，打开技术面只为 15、60、90、120 分钟请求独立九转。模拟 60 分钟常用指标 HTTP 500 后，K 线和九转仍显示。1 分钟回包 `nineTurn=null`，九转开关禁用。北证 50 的 90 分钟行情和九转均为空，页面显示原空态。浏览器取消一次上证综指 120 分钟请求后原参重试，136 毫秒返回 500 根行情和对应九转。认证、估值和成分数据使用隔离配置，顶底识别接口未纳入本轮浏览器验收。

**回归与切换。** 后端 112 项、Wealth 专项 90 项通过。前端类型检查、隔离构建、文档检查和 Git 差异检查通过。常用本地服务待整体切换，切换后复验并更新数据来源总审计 HTML。

<a id="prod-stock-nine-turn-lld"></a>

## 12. Prod 股票日线九转接入与旧独立接口删除（2026-11-27，三个阶段已完成）

### 12.1 目标、批准范围和现状依据

目标是让Prod股票日线九转复用现有算子库的同次日K计算，并让股票页面在各环境消费同批标记。管理员要求Prod也接算子库，对删除旧 `/api/v1/wealth/market/stock-detail/nine-turn` 及专用查询明确回复“删除吧”。删除范围含该接口原2000根上限、独立日期查询和游标，不保留旧URL转发、兼容参数或错误时读成品的后备实现。

阶段1开发前的源码依据及影响面已用CodeGraph `codegraph_explore`、`codegraph_impact`和实际引用核对；下表保留开发前做法与批准的目标，实际完成项见§12.8：

| 位置 | 阶段1开发前做法 | 本步如何改 |
| --- | --- | --- |
| `src/app/dependencies/stock_daily_technical_indicators.py` | Prod调用 `build_calculation_request(snapshot)` 默认不含九转；注册版本检查按DG决定是否含九转 | 所有股票日线使用同一固定九转清单；Prod继续原选页和PostgreSQL输入，不另建计算入口 |
| `src/biz/services/wealth/market/stock_detail/stock_daily_kline_calculations.py` | `stock_daily_calculations()`及请求构造带 `include_nine_turn`，缺省Prod不选 | 日线清单固定包含九转，删除日线专用的选择参数；共用 `stock_common_calculations(include_nine_turn=...)` 保持周月线已有用途 |
| 同目录 `stock_daily_kline_service.py` | `prepare_recent()`和 `assemble()`把 `paginated`当成是否选九转、校验九转的条件；已有标记组装可复用 | 日线计算、校验和标记输出与分页分开，复用现有组装及 `build_nine_turn_marker()` |
| `src/biz/schemas/wealth/market/stock_detail.py` | 普通日线父类没有数组；本地分页、周月子类各自已有数组 | 公共响应字段定义必有数组；子类继承，周月线原JSON保持 |
| `src/biz/api/wealth/market/stock_detail.py` | 普通/本地日K共用路由，按环境声明模型 | 同步OpenAPI和各响应模型，保留现有请求、500根上限及环境分页差异 |
| `wealth/src/pages/stock-detail/StockDetailPage.tsx` | 只在 `local` 时取回包标记；Prod通过registry请求独立九转 | 所有股票日线从回包取标记；本地判断继续只承担盘口与历史分页职责 |
| `wealth/src/features/stock-detail/api/stockDetailApiTypes.ts` | 共用字段 `nineTurnMarkers`可选 | 所有股票日/周/月K响应中该数组必有，所有类型消费者与测试输入同步 |

CodeGraph响应类型影响面覆盖日线/周月线组装、Python继承类、前端API client/adapter、股票页及测试。字符串及导入引用另核对旧独立接口的前端请求、混合测试、浏览器夹具、股票分钟合同和运营统计；不能仅凭CodeGraph没有显示测试就判无消费者。仓库内旧独立股票日线九转的产品调用方为股票详情页；本次删除已由管理员批准，不把未证明的外部访问量作为保留旧实现的理由。

### 12.2 计算和数据读取

1. 固定日线清单按原共用顺序保持MA、BOLL、MACD、KDJ、price，再加nineturn和trend_channel。`STOCK_DAILY_CALCULATIONS`、`stock_daily_calculations()`、`build_calculation_request()`、`build_recent_calculation_request()`和私有请求构造同步清零日线 `include_nine_turn=False` 口径。周月线的共用选择函数不借机改造。
2. `StockDailyKlineAppBackend`在所有环境校验日线九转版本和日线支持能力；Prod仍用当前 `prepare()`及一次 `indicators.calculate()`，DG仍用当前 `prepare_recent()`及一次 `calculate_with_source()`。不另起独立九转算子请求，不把Prod改成本地读数或增加分页。
3. `StockDailyKlineService`按固定清单校验完整结果，所有有目标行情的日线必须有九转结果。复用已有0—13整数、方向互斥及日期对齐检查，不在下层再增加一套校验；普通请求不再绕过九转验证。组装读取已校验的同一份结果，并沿当前标记helper生成1—9，0和10—13不画。
4. Prod输入沿 `core_serving.equity_daily_bar`、`core.equity_adj_factor`；本地沿DG股票不复权日线和股票复权因子。复用同次输入会话的复权后收盘价，不读 `core_serving.equity_qfq_nineturn_daily`、DG九转成品或旧趋势通道成品。基础行情、股票每日指标及复权因子仍各按现有职责读取。
5. 当前Prod业务选页的 `StockDetailQuery.load_kline_rows()`仅选本批日期、昨收、涨跌、换手率和量比；行情价格、预热及复权由算子输入会话读取。不得将这两步误写成两次九转计算，或为本次新增第三次取价。既有Prod定位、日历和复权基准读取不在本次重构；比较增量时固定同一日K请求，列清各查询的用途、表和字段。

### 12.3 返回、页面与失败规则

| 合同 | 明确要求 |
| --- | --- |
| `/stock-detail/kline` | 路径及参数保持，日线缺省/上限500根保持；`nineTurnMarkers`为必有数组，普通本地日线及Prod都新增该字段，不保留旧缺字段日线类型 |
| 数组内容 | 使用现有 `NineTurnMarkerDto`，按本批日期升序；日线 `tradeTime=null`，只展示1—9，第9根沿原完成样式；预热不进入回包 |
| 无标记与空行情 | 正常无标记及合法空日K均显式返回 `[]`；不得用数组缺省值掩盖漏算、缺字段或错误结果 |
| Python继承及OpenAPI | 在 `StockDetailKlineResponseDto`声明数组，本地分页和周月类继承；去掉同字段的重复声明，同步普通、本地和debug响应。周月线原本已有标记，原输出不变 |
| 前端类型 | `StockDetailKlineFields.nineTurnMarkers`改为必有；迁移全部日/周/月响应构造、API overload、adapter及测试输入，禁止保留可选旧口径 |
| 首屏消费 | `StockDetailPage.loadStockDetail()`在所有日线回包均校验数组并用 `buildStockDailyNineTurnLayer()`保存。原 `local` 判断仍处理盘口来源和历史seed，不再决定九转来源 |
| 历史页与环境 | 本地 `useStockDailyHistory`沿现有批次、日期、四轨和标记一起提交，成功才更新游标；Prod沿原首屏与日期请求方式，不增设本地式续页 |
| 显示与重试 | 原开关、样式、颜色及日期定位不变，开关不取数；九转计算/合同错误随日K失败、取消和重试，不单独重试九转或回读成品 |

股票页删除 `loadStockNineTurnSeries`、`useNineTurnSeriesRegistry`调用、仅供该调用使用的日线周期常量、`ensure("day")`及 `retry("day")`。在 `StockDetailPage.tsx:loadStockDetail()` 收到日 K 后统一校验并保存 `nineTurnMarkers`，本地与 Prod 都在判断行情是否为空前完成字段校验。已有本地历史加载继续用同批 K 线、四轨和九转更新图表。

**区分日线九转重试与周月线行情重试。** [股票页](../../wealth/src/pages/stock-detail/StockDetailPage.tsx#L301)的日线和周月线目前都向 [`StockChartWorkspace`](../../wealth/src/features/stock-detail/chart/StockChartWorkspace.tsx#L35)传 `onNineTurnRetry`。日线传旧独立九转的回调，周月线把 `periodKline.retry` 多传给了九转图层。后者由 [`buildStockDailyNineTurnLayer()`](../../wealth/src/features/stock-detail/api/stockDetailViewModelAdapter.ts#L11)组装，`canRetry` 固定为 `false`。因此两个调用点同时移除 `onNineTurnRetry`，删除图表组件的该参数和向 `NineTurnLayerStatus` 的传递，更新 `StockChartWorkspace.test.tsx` 的组件参数。共享状态组件的可选 `onRetry`、指数调用、共用 registry、标记 DTO 和绘图实现保留。

周月线**首批行情失败**仍在股票页的周期行情状态区点击「重试」，由 [`useStockPeriodKline().retry()`](../../wealth/src/features/stock-detail/controller/useStockPeriodKline.ts#L76)用原交易日重新发同周期的 `/stock-detail/kline` 请求。**周线历史页失败**继续由 `StockChartWorkspace.periodHistory.retry` 处理，保留已显示的 K 线和标记、首批状态以及失败页的 `nextEndDate`，重试成功后才更新游标。月线沿已有加载方式。保留这些行情重试的按钮、回调及请求参数。

失败或取消后，输入会话、数据库连接、临时表、工作许可及发送资源按现有执行流程释放；没有业务数据写入、补算落库或持久化续跑。重试是同一日K请求的完整重新读取、计算和返回。本地历史失败保留原图和原游标；Prod首屏失败沿原日K页面错误处理，不新增独立九转错误UI。

### 12.4 删除、保留及混合消费者清单

| 对象 | 处理及原因 |
| --- | --- |
| `src/biz/api/wealth/market/stock_detail_nine_turn.py` | 删除旧日线路由及专用错误映射；`src/app/api/v1/router.py`同步删除该模块导入和主路由挂载。Local 和 Prod 都退出该路径；本地分钟路由的注册及其他路由顺序保持 |
| `src/biz/queries/wealth/market/stock_nine_turn/` | 先按 §12.4.1 解除分钟端依赖，再删除专用 query、service 及包文件。全部旧错误类型随日线模块删除，无重导出 |
| `wealth/src/features/nine-turn/api/nineTurnApiClient.ts` | 删除 `StockNineTurnFetchParams`、`fetchStockNineTurnSeries`和私有函数中的股票专用类型/分支；保留指数请求、通用错误处理及其原行为，不重写指数入口 |
| `tests/web/test_wealth_stock_nine_turn_api.py` | 将 `test_page_init_announces_daily_nine_turn_only_in_non_local_env` 的日线九转能力及盘口断言、`test_non_local_app_does_not_mount_stock_minute_nine_turn_route` 的 Prod 分钟路由断言迁入 `tests/web/test_stock_daily_technical_indicator_api.py`。旧日线读表、部分匹配、独立窗口/游标、参数和品种拒绝用例随独立接口删除 |
| [`tests/wealth_watchlist_browser_fixture.py`](../../tests/wealth_watchlist_browser_fixture.py#L19) | 删除 `stock_detail_nine_turn` 的导入和 `browser_app()` 中对应挂载。删除只供该旧路由使用的 `EquityQfqNineTurnDaily` 模型导入、临时建表项及插入种子，清掉因此废弃的导入。保留自选、身份、日历、行情和其他夹具；清理仅针对测试文件中的临时 PostgreSQL 样本 |
| 前端混合测试 | 清理股票页面和历史测试中旧请求的mock/import/期望，更新缺失标记字段、Prod内联输出及零独立请求断言；不导入旧模块并设置“调用即报错”来证明删除 |
| `src/foundation/clients/local_lake/stock_nine_turn_contract.py` | 保留：股票分钟独立九转API及新分钟算子读取器仍用其上限与支持周期，不能因名称含stock_nine_turn就删除 |
| Prod股票日线前复权九转表及模型 | 保留 `core_serving.equity_qfq_nineturn_daily`、对应模型/全局注册/迁移及服务表合同测试；运营卡片和DG发布仍有用途，不改表结构或删除数据 |
| 指数与其他周期 | 指数独立日线/分钟九转、股票分钟九转、周月回包和共享标记绘制均保留；不删除整个nine-turn前端目录或通用 `NineTurnSeriesDto` |
| DG相关对象 | 不启停sensor、不改生成/修复/同步/check/日审计、不改文件或数据集，也不把这些事项设为本次开工前提 |

旧路径在完整路由装配和OpenAPI中退出；隔离应用请求返回404。不把旧2000根接口截断、分批代算或转发为500根 `/kline`，不追加开关保留两种股票日线九转来源。前后端组成同一交付候选，发布另行授权。

#### 12.4.1 分钟错误归属与接口映射

当前 [股票分钟九转服务](../../src/biz/queries/wealth/market/stock_minute_nine_turn/stock_minute_nine_turn_query_service.py#L11) 的 `read()` 从旧日线模块借用 `StockNineTurnNotFoundError`，`to_response()` 又把共用九转组装的 `NineTurnContractError` 包成旧日线的 `StockNineTurnSourceContractError`。分钟图 `StockMinuteQueryService.read_chart()` 和独立分钟九转共同调用 `to_response()`，两个 HTTP 入口也分别引用旧类型。清理顺序和归属如下。

| 当前代码点 | 阶段 2 实施与保留的行为 |
| --- | --- |
| `stock_minute_nine_turn/stock_minute_nine_turn_query_service.py:read()` | 在本模块定义 `StockMinuteNineTurnNotFoundError(ValueError)`。股票身份缺失或类型不是 `EQUITY` 时沿用原文案，在调用分钟行情读取前抛出该错误 |
| 同一文件的 `to_response()` | 移除对旧日线错误的包装，直接传递已有的 [`NineTurnContractError`](../../src/biz/services/wealth/market/nine_turn/nine_turn_response_policy.py#L24)。保留 `build_nine_turn_response()`、日期窗口、游标及标记的现有组装，无新增读数或算子调用 |
| [`stock_detail_minutes.py`](../../src/biz/api/wealth/market/stock_detail_minutes.py#L26) | `get_stock_minute_bars()` 捕获 `NineTurnContractError`，沿用 `is_stock_minute_source_contract_error()` 分类。该判断用共用错误替换旧日线类型，继续识别算子 `SourceContractError` 和原先被归为合同错误的读取异常。组装合同出错仍返回 HTTP 503 / `SM_SOURCE_CONTRACT_INVALID`，参数错误及一般读取错误维持各自响应 |
| [`stock_detail_minute_nine_turn.py:_http_error()`](../../src/biz/api/wealth/market/stock_detail_minute_nine_turn.py#L65) | 从分钟服务导入新的未找到股票错误，在普通 `ValueError` 分支之前映射为 HTTP 404 / `NT_NOT_FOUND`。继续复用分钟合同错误判断，组装合同出错仍返回 HTTP 500 / `NT_SOURCE_CONTRACT_INVALID`。两个入口的原 HTTP 文案照用 |

完成以上迁移并核对全部引用后，再删旧日线路由、日线专用查询和错误定义。本步骤保留两个分钟入口、分钟数据源与算子、共用组装函数，以及指数九转调用。

自选浏览器夹具还有一处在本阶段前已存在的装配问题。其 `browser_app()` 访问 `stock_detail.router`，而 [现行股票路由](../../src/biz/api/wealth/market/stock_detail.py#L103)通过 `build_router(local=...)` 提供。阶段 2 只移除旧九转挂载及其临时数据，并检查移除后夹具模块可导入。路由和 OpenAPI 验收使用装配实际路由的隔离应用，阶段 3 浏览器验收按 §12.5–§12.6 使用候选后端。既有自选浏览器装配问题独立于本阶段的九转清理。

### 12.5 性能预算与真实验证范围

本节数字是现行代码或逐项推导，不是本次已测结果：

- 日线输出上限为500根，沿现有请求校验。固定日线清单为7个MA实例，加BOLL、MACD、KDJ、price、nineturn、trend_channel各1个，共13个实例；现有默认上限为16，不新增或提高配置。
- 单算九转所需前置行情为16根。令本次其他指标已解析的联合预热为 `W`，当前日线已有固定500根预热的趋势通道，所以 `W≥500`；增加九转后为 `max(W,16)=W`。目标 `T≤500` 时，交给算子的行情按已有 `T+W`范围处理，历史短时用已有历史；`W=500、T=500`时为1000根，这不是所有请求的数学上限，也不是磁盘扫描行数。
- 默认总目标8000毫秒、清理预留2000毫秒，来自 `Settings.technical_indicator_total_target_ms/cleanup_reserve_ms`；运行时沿实际配置，不抬高时限、输入、文件或内存上限。新增开销是九转自身SQL和至多T个标记的组装、编码；不得宣称耗时为零，实测后记录。
- 最小真实来源验证选已有股票日线验收用过的 `600519.SH`，目标截止日用当次页面交易日，正常请求500根；历史不足按真实返回，不人为补齐。隔离应用只装配实际股票日K路由及其计算运行环境，连接真实PostgreSQL只读来源；不调用完整 `web_lifespan`，不启动会写正式状态的交易助手等后台组件。不重启或替换正式Web，不创建正式账户、不绕鉴权；正式线上发布和登录页面验收另按授权执行。
- 一次正常请求、一次中断请求、同参完整重试、一次最后验收分别记账。三个完整请求各按 `T+W`计，合计逻辑交付量为 `3×(T+W)`，另加取消前实际已读量 `R取消`；它们是重复请求的累计处理量，不是独立K线或实际磁盘读量。每次分别记录耗时、价格SQL、股票复权因子SQL、源行数、复权次数、回包体积和资源释放。
- 为独立复算，从该次执行已准备的共享复权后 `PriceBatch` 临时行情表记录收盘价，最多保留T根目标及其前16根，共最多516根；按seq与目标日期对应，不再向Prod追加取价或复权查询。工程外验收记录这次临时表投影、独立复算和最后对账的额外开销，不把验收自身SQL当作产品请求查询。预期计数用独立比较与连续计数实现，不能调用待测九转算子或标记helper生成expected。

修改前后用同一请求口径对照价格/复权读取量，不能把删掉一次独立HTTP读取说成Prod所有既有SQL重复都已消除。重试的结果按该次真实输入独立验证；来源正常更新时不新增跨请求必须完全相等的拒绝或重试门槛。临时脚本、配置、数据样本、日志、测试缓存及构建输出统一在 `/private/tmp`本任务目录，结果回写原方案/LLD，退出后关闭临时资源并清理无用产物。

阶段 2 回归以现行请求数和预算为准。正常首批、本地续页及失败后的手动重试各执行自己的原 K 线请求，每次成功取数只用该请求内的一次联合计算。切换九转开关及股票日线图层产生的独立九转请求数均为零。错误归属迁移和夹具清理无需新配置、数据库或 Lake 写入。记录首次回归、失败后重跑有影响的用例及最终回归的实际耗时，正式来源的读数和耗时仍在阶段 3 按本节前述口径验收。

### 12.6 测试、合同和验收矩阵

| 要求 | 代码点和测试消费者 | 必须验证的正反例 |
| --- | --- | --- |
| 各环境股票日线同算九转 | 计算清单、App backend、`tests/test_stock_daily_kline_service.py`、`tests/app/technical_indicators/test_stock_daily_integration.py`、`tests/web/test_stock_daily_technical_indicator_api.py` | Prod与DG普通/本地分页均只发一次联合算子请求；必含九转，缺实例/字段/错误计数或日期错位拒绝；不得仍以paginated控制是否算九转 |
| 新日线字段及OpenAPI | Python DTO、路由模型、TypeScript必有类型；上述测试及 `tests/app/technical_indicators/test_stock_daily_source_repair.py` | Prod普通/debug、DG普通/首批/续页和合法空页均有数组；无标记合法 `[]`，缺字段不能当空；周月原JSON不变 |
| 九转数值与预热 | 现有 `tests/foundation/technical_indicators/test_nine_turn_calculation.py`及日K集成 | 以独立字面值覆盖行情真实起点的前4根、相等归零、换向、9与10—13、13封顶、历史短/上市前、跨批和从中间窗口请求；同批真实Prod输入独立复算，不借旧成品缺记录判新算法错误 |
| 无多余源读取 | Prod日K来源装配、真实只读追踪及日K集成 | 同一目标加入九转不增加独立价格/复权查询或复权次数，不读旧九转表/文件；保留当前选页辅助字段的合理查询，不顺手改通用source |
| 前端首屏与本地历史 | `StockDetailPage.test.tsx`、`useStockDailyHistory.test.tsx`、`stockDetailViewModelAdapter.test.ts`、`StockChartWorkspace.test.tsx` | Prod和本地首屏从日K保存标记，打开/开关/切股/切日及本地续页无股票独立九转请求；旧响应缺字段必须失败；本地失败不提交游标，重试同一批；首批无标记而历史有标记可显示 |
| 周月线行情重试和切换 | `StockDetailPage.test.tsx`、`StockChartWorkspace.test.tsx`、`useStockPeriodKline.test.ts`及股票周月线真实路由隔离测试 | 周、月首批各测失败后经状态区重试，保持股票、周期、查询日期及既有传参。周线复用已有失败游标用例，失败保留已显示 K 线、九转和首批状态，点击历史重试使用原 `endDate`，成功后合并一次。切换周期取消旧请求。周月线仍显示同批九转，重试不发独立九转请求 |
| 股票分钟错误和共用能力 | `tests/web/test_stock_detail_minutes_api.py` 跑实际分钟路由、读取器、算子及组装；`test_wealth_stock_minute_nine_turn_api.py` 和指数日线/分钟九转原用例 | 保留两个股票分钟入口正常回包的标记、游标及环境开关。对 `/minute-nine-turn` 用未知或非股票身份触发 404 / `NT_NOT_FOUND`，确认发生在分钟读取前。在正常分钟样本上让共享组装抛出 `NineTurnContractError`，分别断言 503 / `SM_SOURCE_CONTRACT_INVALID`、500 / `NT_SOURCE_CONTRACT_INVALID`；同时保留现有读取层合同异常、非法参数、指数入口和标记绘制的回归 |
| 旧接口、旧类型与夹具退出 | 主路由/OpenAPI、迁移后的 `test_stock_daily_technical_indicator_api.py`、前端 client、专用 query 和自选浏览器夹具 | 隔离应用按实际主路由装配，分别在 Local 与 Prod 验证旧日线 URL 返回 404、OpenAPI 无旧路径，同时核对旧 URL 之外的股票日 K、环境能力和保留接口。源码和测试无旧日线模块导入、挂载或旧错误类型引用，前端无旧股票独立请求实现，保留 HTTP 404 和零旧请求断言。自选夹具可导入且无旧路由或结果种子，运营模型及服务表合同测试保留 |
| 失败、中断及预算 | 现有execution/admission和相关日K集成、工程外真实只读验证 | 计算失败、回包字段错误、断开与同参重试均沿日K处理，资源释放、旧页面状态稳定；不提高预算或安装依赖掩盖失败 |

阶段 2 完成后运行隔离的后端路由回归、Wealth 类型检查、定向测试和生产构建，再做与编码分开的 LLD 逐项对照。阶段 3 的真实浏览器验收使用与候选后端配套的构建，覆盖 Prod 股票日线首屏、九转开关、换股和换日期，本地额外核对首批、续页与游标。行情请求经过实际后端和真实来源；登录及其他无关模块可用隔离夹具，须写明隔离层。匿名线上探测 401 只验证鉴权，正式线上登录验收的执行情况据实记录。阶段 3 结束后再做整项迁移的对照审计。审计应注明由谁执行。

### 12.7 阶段、文档交接和当前状态

按方案§6.4的三个阶段推进：先后端同批计算及合同，再页面消费与旧业务代码清理，最后有界真实验证和对照审计。阶段之间不发布半套候选，不为过渡新增兼容层；前后端及旧接口退出作为同一交付候选review。发布、服务重启、共享包发包和DG停产均不是本次文档批准包含的正式执行。

原股票页面实施方案、首屏/DG取数方案与 LLD 及股票日线内核接入方案与 LLD 保留原阶段历史。候选版本的实际字段来源和验收结果已同步至[技术指标来源审计](technical-indicator-local-backend-source-audit-v1.html#stock-standalone-nine-turn)和[股票详情逐字段来源审计](../../wealth/docs/pages/stock-detail/stock-detail-field-source-audit-v1.html#prod-code-differences)。阶段 1–3 实际结果分别见 §12.8、§12.10、§12.13，线上部署状态待发布环节核对。

<a id="prod-stock-nine-turn-stage1"></a>

### 12.8 阶段1执行与另一次对照审计（2026-11-27）

**范围与结果。** 按管理员授权只推进阶段1。股票日线在所有环境固定计算13个实例，九转与原价格、指标及四轨一起计算；普通、本地首批/续页及合法空日K显式返回 `nineTurnMarkers`。本轮不改页面运行逻辑、不删除旧接口，不做正式DG或Prod读写，不发包、重启或部署。接口路径、请求参数、500根上限及环境原分页差异保留。

| LLD硬口径 | 实现位置 | 本轮证据 |
| --- | --- | --- |
| 所有日线固定包含九转，不能由分页标志选择 | `stock_daily_kline_calculations.py`、App后台注册检查、`StockDailyKlineService.prepare_recent/_validate_result` | 普通与recent请求清单相同；Prod和DG后台检查同一13项；普通/分页都拒绝缺九转、重复、错参数、缺字段、计数非法、时间不符 |
| 同批组装必有数组，无标记及合法空页返回 `[]` | `StockDailyKlineService.assemble()`复用既有标记helper，公共 `response_fields`写入数组 | 普通/分页的1—9字面样本与空数组；真实路由Prod普通/debug返回非空标记；本地普通、首批及续页用真实算子SQL验证标记日期和顺序 |
| Python、TypeScript及OpenAPI一致，周月原输出保持 | Python父类声明数组、子类继承；`StockDetailKlineFields`改必有 | 普通/本地/周月OpenAPI均必有；缺字段DTO验证失败；前端类型检查、所有类型构造和错误输入测试同步；周月组装及真实路由回归 |
| 复用同批价格，不另读行情或复权 | App `work()`和输入读取实现未因本轮改写；只增加同次计算清单及结果消费 | 每请求仍一次计算；本地真实Parquet/SQL测试每个行情分区只读一次，九转共用一次复权；现有九转共享行情测试通过。真实Prod SQL次数与费用未实测，按阶段3核验，不由隔离测试替代 |
| 算法、预热、资源限制与非目标接口不改 | 本轮未改算子公式、预热、配置或通用输入/执行实现 | 既有九转跨批、截取预热、取消释放测试通过；原K线/四轨/周月和旧独立九转接口回归；无新增source或第二次calculate |
| 计算/合同错误随日K失败并释放资源 | 复用原输出校验、异常和执行释放流程 | 普通及分页的九转缺实例/计数14注入均HTTP500，不返回半份结果；许可释放、同参重试成功；既有取消/发送生命周期回归 |

**测试输入依据与隔离范围。** Prod路由用真实路由、SQLite选页查询、DTO和组装，计算值、Control及PostgreSQL资源边界使用既有替身；新增计数9是用于映射的独立字面输入，不是Prod算法数值验收。本地链路根据现有股票行情、股票复权因子、日历和证券生产合同生成工程外临时Parquet，执行真实读取、复权和算子SQL，既有上升行情的独立计数及常量行情空标记继续成立。正常前端样本补上必有数组；故意缺字段的反向样本显式删除字段，不将字段重新设为可选或吞掉错误。周月测试剔除日线夹具自带的九转后，使用自己的独立计数输入，避免重复实例。未运行正式数据读取、真实Prod端到端延迟或浏览器验收。

**实际验证。** 后端8个专项文件106项通过，10.85秒：`tests/test_stock_daily_kline_service.py`、`tests/test_stock_period_kline_service.py`、`tests/app/technical_indicators/test_stock_daily_integration.py`、`tests/app/technical_indicators/test_stock_daily_source_repair.py`、`tests/web/test_stock_daily_technical_indicator_api.py`、`tests/web/test_wealth_stock_detail_api.py`、`tests/web/test_wealth_stock_nine_turn_api.py`、`tests/foundation/technical_indicators/test_nine_turn_calculation.py`。使用现有 `.venv/bin/python -m pytest -q -p no:cacheprovider -o junit_family=xunit1`，环境为 `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=packages/technical_indicators/src:. GOLDENSHARE_ENV_FILE=/dev/null APP_ENV=test`，basetemp、TMPDIR及JUnit均指向 `/private/tmp` 本任务目录。首次扩展测试的两类失败为测试预期漏加九转、测试把整型debug传为布尔字符串；按现行合同纠正后全部通过，未修改产品接口迁就测试。

Wealth执行 `npm --prefix wealth run typecheck` 通过；使用现有Vitest运行 `StockDetailPage.test.tsx`、`stockDetailViewModelAdapter.test.ts`、`useStockDailyHistory.test.tsx`、`useStockPeriodKline.test.ts`和 `StockChartWorkspace.test.tsx`，52项通过，5.77秒。使用现有Vite完成生产构建，1.37秒；类型检查及构建分开执行，输出与Vite缓存位于工程外任务目录，未运行会把构建信息写回工程的默认 `tsc -b`。页面测试继续验证原运行行为，不能视为阶段2已切换。没有样式、交互或页面运行代码改动，本轮不新增浏览器验证；阶段3沿§12.6执行。

**另一次审计。** 编码及上述测试后重新从§12.2、12.3和方案§6.4抽取阶段1要求，核对实际diff、全部调用引用、响应继承、测试与阶段边界；使用CodeGraph `codegraph_explore`、`codegraph_impact`，批量修改后执行 `codegraph sync`与状态核对。另用AST比较改前/后App的 `work()`、`_work_period()`及请求校验，确认来源选择、读取和计算入口原样保留；阶段2页面/路由及算子公式、预热无本轮修改。文档完整性、7份文档新增进度链接/锚点和限定文件差异检查通过。结论：阶段1范围内未发现与LLD不符的未解决项；没有新业务规则、源读取、配置、反向依赖或兼容路径。审计是与编码分开的另一次自审，没有第二审计人，不声称独立人员审计。

**交接。** 阶段2仍须切换Prod页面读取同批标记、删除旧独立接口及专用代码；阶段3仍须真实Prod有界数值/读取/费用、取消重试和浏览器验收。当前候选前后端迁移尚未完成，不发布阶段1中间版本。开发完成汇报时尚未提交，实际提交状态以Git记录为准。

<a id="prod-stock-nine-turn-stage2-readiness"></a>

### 12.9 阶段 2 开工审计（2026-11-27）

以 `3caf9436c` 为本次开工审计源码基线。阶段 1 提交 `9d7e10c04` 的股票日 K 回包已经提供同批标记。用 CodeGraph `codegraph_explore` 和源码引用复核确认，阶段 2 的待改代码有明确入口和验收位置。

| 开工条件 | 核对结果 |
| --- | --- |
| 先解除分钟对旧日线模块的依赖 | 分钟服务和两个分钟接口的引用仍存在。§12.4.1 已确定两个错误的归属、迁移顺序及保留的 HTTP 响应；§12.6 的回归直接覆盖正常路径、身份和组装异常 |
| 旧接口及调用方完整清理 | §12.4 已覆盖主路由、旧查询、前端请求、混合测试和自选夹具挂载。§12.6 用实际主路由隔离装配验证 404、OpenAPI 和保留入口；自选夹具的既有装配问题已经单独记录 |
| 保留周月线现行重试行为 | §12.3 区分无效的图层重试参数、有效的周期首批重试与周线历史重试；§12.6 明确验证原请求参数、原游标和已有行情及标记 |
| 阶段边界和验收资源 | 原方案的页面切换和旧独立接口删除范围不变。沿用现有环境做阶段 2 的隔离回归与构建。正式来源验证、真实浏览器及完整迁移对照在阶段 3 执行 |

本次重跑现有后端定向用例 45 项和前端定向用例 50 项，全部通过，其中包含两个分钟入口的正常和读取异常回归、旧日线路由基线、周线同游标重试及周期切换。前一次只读审计另通过隔离请求验证分钟九转身份 404 和两个入口的组装异常映射。此处记录的是改造前基线，阶段 2 完成后按 §12.6 验收。**阶段 2 具备开工条件，无待拍板的业务问题。**

<a id="prod-stock-nine-turn-stage2-audit"></a>

### 12.10 阶段 2 实施与对照审计（2026-11-27）

按先提交的 LLD `702a291d1` 实施。完成编码和回归后重新逐项核对 §12.3、§12.4、§12.6。用 CodeGraph `codegraph_explore` 及同步后的索引检查两条股票分钟调用链、共用九转组装、股票页面、周期查询和指数调用方，再核对实际引用、变更及测试。此为与编码分开的自审。

| LLD 要求 | 实施与所核对的证据 |
| --- | --- |
| 首批和续页消费同批日线标记 | [`StockDetailPage.tsx`](../../wealth/src/pages/stock-detail/StockDetailPage.tsx) 在各环境先校验数组，再判空及组装图层。页面定向测试验证 Prod 从日 K 消费标记、开关只绘制、正常空标记和缺字段失败；本地首批与续页用例验证盘口、日期、同批四轨和标记及失败重试 |
| 迁移分钟错误和保持现行响应 | [股票分钟九转服务](../../src/biz/queries/wealth/market/stock_minute_nine_turn/stock_minute_nine_turn_query_service.py)拥有 `StockMinuteNineTurnNotFoundError`，组装报错沿用共用 `NineTurnContractError`。实际分钟路由隔离测试验证未知和非股票在读取前返回 `404 NT_NOT_FOUND`，共享组装报错分别返回 `503 SM_SOURCE_CONTRACT_INVALID` 和 `500 NT_SOURCE_CONTRACT_INVALID`，原文案及读取层错误回归通过 |
| 旧入口、旧查询和测试消费完成清理 | 主路由只减去旧日线路由导入和挂载。两种环境均用实际主路由核对旧 URL 返回 404 且 OpenAPI 无该路径，股票日 K 和指数旧独立日线入口仍注册。原 Prod 日线能力、盘口及分钟路由未开放断言已迁移。自选夹具可导入，旧挂载、模型建表项和种子已清除；该夹具既有启动问题按 §12.4.1 处理。源码及测试无旧模块、旧错误类和旧股票独立请求实现引用 |
| 周月行情重试与共用图层 | 股票图表移除独立九转重试参数。页面验证周、月首批失败后按原参数发起同周期 K 线请求，周线历史用例核对保留现有 K 线、标记、首批状态和原游标，切周期会取消上一请求。共享绘图及指数日线、分钟能力通过回归 |
| 原日 K 读数与算子不受页面切换影响 | 复用组装架构改造已保存的股票隔离 PostgreSQL 样本和 16 个请求跑实际 Prod 日、周、月路由，和阶段 2 前的记录比较。业务 JSON、SQL 与参数、算子和资源观察记录逐项一致。去掉单次耗时后的 SHA-256 为 `618f7f4c3114d315b3c6b362325a5840c33d6d356927266f1ccef5e1ed4ecd03`。正式行情来源仍由阶段 3 验证 |

首次后端定向用例 56 项通过，18.71 秒；首轮前端定向用例 54 项通过，类型检查发现新测试使用了不支持的查询选项，修正后重跑。最终后端 183 项通过，49.33 秒；前端 151 项通过，5.56 秒；Wealth 类型检查和工程外生产构建通过。另跑隔离 PostgreSQL 对照 1 项，5.14 秒。测试使用现有依赖、临时行情及数据库，构建输出和缓存位于工程外。**阶段 2 对照审计通过。** 有界真实 Prod 来源、真实浏览器与整项迁移验收仍属于阶段 3。

本次删除导致失效的历史源码链接已固定到清理前 Git 版本，相关历史结论和线上来源记录继续按原适用时间解释。文档完整性与差异检查通过。

<a id="prod-stock-nine-turn-manual-acceptance"></a>

### 12.11 管理员人工验收与剩余技术验收（2026-11-27）

管理员确认股票日线九转页面人工验收通过。此前交接的人工检查覆盖九转显示、开关、换股换日和本地续页。此次仅登记管理员的通过结论，测试环境、部署版本和逐项操作明细未另行提供。

阶段 2 已有隔离 PostgreSQL 对照和资源回归。按 §12.5–§12.6，结案前尚须用有界真实 Prod 行情逐根复算九转，核对行情及复权读取和实际耗时，并记录取消后的资源释放与同参重试结果。此次未连接 Prod 或执行这些技术验收。

<a id="prod-stock-nine-turn-stage3-execution"></a>

### 12.12 阶段 3 有界只读验收执行清单（2026-11-27）

管理员已授权按 §12.5 读取贵州茅台 `600519.SH` 一个页面日期窗口。用本机隔离 App 的实际股票 `/page-init` 和 `/kline`，复用阶段 2 的路由、会话注入及算子装配。运行前从现有远程 PostgreSQL 配置选择 Prod `goldenshare`，连接级默认事务为只读，加上现有业务及算子只读会话，先核对数据库名、只读事务与所需对象权限。保留真实行情鉴权逻辑，账号和签发只用隔离测试数据。临时脚本、报告及样本只放 `/private/tmp`，临时行情表属于本机 DuckDB，无正式写入、批量导出或发布动作。

| 范围 | 实际读取和边界 |
| --- | --- |
| 页面日期和盘口 | 调用候选 `/page-init` 一次，确定当前页面交易日。允许 `core_serving.trade_calendar` 的交易日、开市和前一交易日，`core_serving.security_serving` 的单股身份和生命周期，`core_serving.equity_factor_pro` 的当页或之前最新一条报价字段，及 `core_serving.equity_daily_basic` 对应该日的换手率和量比 |
| 股票日 K | 日期定位和辅助字段走 `core_serving.equity_daily_bar`、`core_serving.equity_daily_basic`，按该股票和实际目标日期最多取 500 根。算子按有界日期读取该股票的原始 OHLC、成交量、成交额，以及 `core.equity_adj_factor` 的 `trade_date` 和 `adj_factor`。复权基准是一条现行最新因子；因子分批按已选行情日期读，批大小沿现行配置 |
| 行情完整性 | 用 `core_serving.trade_calendar` 的有界窗口、`core_serving.security_serving` 的上市退市日期、`core_serving.equity_suspend_d` 的日期和停牌类型、时间，按实际规则确定应有行情；不读取旧股票日线前复权九转结果表 |

1. 按 §12.5 的三次完整请求加一次中断记账。用九转并入前 `75afe702e` 完成一次正常请求，使用阶段 2 候选 `b4e66780f` 依次做一次中断、一次原参重试及一次最终验收。两版同一生产读取器，共用实际运行预算及相同股票、截止日和 500 根上限。历史短则记录实际返回根数。辅助 `/page-init`、驱动及连接检查单独记账。已有阶段 2 隔离对照用作装配参考。
2. 在实际行情流读出首批后，将客户端断开消息交给原 ASGI 请求处理，等待后台退出。记录实际读到的源行、断开至释放的耗时、PostgreSQL 连接归还与算子工作名额释放。后续同参数请求必须完整成功，失败时停止该序列，保留已获得的证据，不自动扩大正式读取。
3. 使用 `PriceInputSession.next_batch()` 已准备的同请求本机 `PriceBatch`，在该表释放前分批投影 `seq`、交易日与 `close`，只汇集目标与最接近的 16 根前置行情，合计最多 516 根。独立按前 4 根收盘价比较和同向连续计数，分别核对原始上下计数、回包日期及 1–9 标记。业务请求的读 SQL、价格转换批次、耗时、回包和清理单列；本机观测开销另外记录。盘后真实数据更新若使两次输入不同，按各次输入独立核对。

正式请求前先用已验证的合成行情在隔离库回放相同装配，确认鉴权、采样、断开与复算可观察。正式核验结果见 [§12.13](#prod-stock-nine-turn-stage3-audit)。管理员已提供页面验收结论，沿用 §12.11 的范围记录。

<a id="prod-stock-nine-turn-stage3-audit"></a>

### 12.13 阶段 3 真实 Prod 只读验收与对照审计（2026-11-27）

**候选版本验收通过。** 本机隔离应用分别装配改造前 `75afe702e` 和阶段 2 候选 `b4e66780f` 的实际路由与算子，使用同一个真实 Prod PostgreSQL。由候选 `/page-init` 确定交易日 2026-11-27，固定贵州茅台 `600519.SH`、前复权、日线和 500 根。完整请求均返回 2024-11-07 至 2026-11-27 的 500 根，另有 500 根预热。复权基准日为 2026-11-27。

| 请求 | HTTP 耗时（毫秒） | Prod 业务 SELECT（条） | 涉及股票日线表（条） | 涉及股票复权因子表（条） | 交付算子的行情（根） | 回包（字节） |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 候选 `/page-init` | 645.0 | 4 | 0 | 0 | — | 1,435 |
| 改造前 `/kline` | 1,669.9 | 11 | 4 | 2 | 1,000 | 415,290 |
| 候选中断请求 | 1,263.7 | 10 | 4 | 1 | 1,000 | — |
| 候选同参重试 | 886.9 | 11 | 4 | 2 | 1,000 | 460,034 |
| 候选最终验收 | 707.9 | 11 | 4 | 2 | 1,000 | 460,034 |

完整请求对照的 SQL 文本和绑定参数、同批复权收盘价以及剔除新增标记和请求生成时间后的业务回包均一致。每次完整日 K 请求执行一次联合算子计算和一次价格转换批次。四条涉及股票日线表的 SQL 包含日期定位、行情辅助字段和正式价格读取，两条涉及股票复权因子表的 SQL 为复权基准和该批日期因子。连接检查和驱动设置单独计数。表中行情根数是来源交给算子的逻辑行数，三次完整请求加中断合计交付同一窗口的行情四次，每次 1,000 根。

| LLD 要求 | 核对结果 |
| --- | --- |
| 同批价格、九转计数和回包标记一致 | 两次候选完整请求各从本机临时表取同批 500 根目标收盘价和前 16 根，独立比较前第 4 根并计算上下行连续计数。500 根的两组计数逐根一致，回包中的 452 个标记逐项一致，其中 14 个为完成标记。临时表投影分别耗时 0.386、0.520 毫秒，独立复算分别耗时 0.176、0.169 毫秒。 |
| 复用行情和股票复权读取，保持现有预算 | 四个日 K 请求使用的表均在 §12.12 清单内，旧日线九转结果表读取次数为零。候选两次完整请求耗时均在现有 8 秒目标内，回包增加 44,744 字节。表中耗时为本次单股票、单日期窗口的观测值。 |
| 取消释放与同参重试 | 在首批真实价格流交付后送达客户端断开，算子报告取消，成功回包数为零。自断开至清理结束耗时 42.8 毫秒，在现有 2 秒清理预留内。借出的 PostgreSQL 连接和占用的计算名额归零，同参数日 K 重试通过。 |
| 页面消费、旧路由退出、分钟和周月线行为 | 页面人工通过由管理员确认，具体版本与逐项操作见 §12.11 所记范围。旧路由 404、OpenAPI 路径退出、分钟错误归属、周月线重试和隔离 PostgreSQL 合同沿用 §12.10 的证据。 |

技术验收及对照审计由 Codex 执行。正式数据连接限制为只读事务，鉴权走真实校验，令牌和用户由隔离身份库提供。部署及线上运行版本核验留在发布环节。

<a id="index-daily-nine-turn-retirement-lld"></a>

## 13. 指数日 K 随页返回九转及独立接口退场

<a id="index-daily-nine-turn-stage-5"></a>

### 13.1 阶段 5　执行依赖与回包规则

§13.1、§13.4、§13.6–13.9 保留原阶段 5 的设计和验收快照，含 2,000 根成品日 K 和附加查询失败规则。现行后端开发按 §13.10，阶段 6 和阶段 7 分别按更新后的 §13.2、§13.3、§13.5 执行。

本节落实[方案 §7](technical-indicator-nine-turn-plan-v1.md#index-daily-nine-turn-retirement)。以阶段 4 提交 `3fed23fba` 为改造前基线，现有日 K 只按截止日和根数选页。阶段 5 独立验收后端，通过后交给阶段 6 联调，前后端同批发布。阶段 7 单独退场旧独立路由。原日 K 的行情、指标、量价单位、空页和分页规则继续适用。分钟和股票九转、量化结构、波段核对及 DG 数据生产沿现行路径。 [阶段 4 验收](technical-indicator-read-optimization-low-level-design-v1.md#remove-calculation-start-lld)

| 现行代码 | 开发要求 |
| --- | --- |
| [指数日 K 分流](../../src/biz/api/wealth/market/index_detail.py#L165) | 本地指数日线进 DG 算子。Prod 上证 `000001.SH` 的 1–500 根走算子，其余 Prod 指数和上证 501–2,000 根走指数日线技术因子成品。普通和调试走同一分流，鉴权、`tsCode`、`period`、`endDate`、`limit`、缺省和超限规则照旧。算子日线保留 `meta.nextEndDate`，成品日线保留不带日 K 游标的 `meta`。 |
| [算子调用](../../src/app/dependencies/index_daily_technical_indicators.py#L48) · [Prod 组装](../../src/biz/queries/wealth/market/index_detail/index_detail_kline_query_service.py#L210) · [算子结果映射](../../src/biz/services/wealth/market/index_detail/index_daily_kline_service.py#L92) | `run_index_daily_kline()` 当前只向 DG 请求九转，Prod 上证在现有 `CalculationRequest` 加入 `nineturn`，`query_prod_kline()` 使用 `prepare_calculated_result()` 和 `assemble()` 开启九转映射。保持 `use_source_units=True`、四轨和常用指标，核对 `result.times` 与目标日期和根数。九转最多需要前 16 根，按现有规则取各指标预热最大值，上证趋势通道 500 根已覆盖。目标和预热价格从原批次取得，历史不足按现有起点初始化。 [九转历史需求](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/nine_turn.py#L69) · [预热合并](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/history.py#L39) |
| [Prod 成品日 K](../../src/biz/queries/wealth/market/index_detail/index_detail_kline_query_service.py#L90) · [主查询](../../src/biz/queries/wealth/market/index_detail/index_detail_query.py#L229) · [按日期匹配](https://github.com/chiuser/goldenshare/blob/dcb79bad0299a3a11403606328267edb3b27c24e/src/biz/queries/wealth/market/index_nine_turn/index_nine_turn_query.py#L68) | 仍从 `core_serving.index_factor_pro` 一次选出本页。在 `IndexDetailQuery` 复用现有按日期匹配语义，只按标的及本页实际交易日对 `core_serving.index_nineturn_daily` 执行一次业务 SELECT，投影交易日、上下计数和 `formula_version`。按日 K 升序恢复匹配结果，缺失日保留为未覆盖，空 K 线页跳过查询。复用现有版本、非负整数、方向互斥校验及标记组装。新日 K 不依赖将退场的路由和专用服务，阶段 7 前旧路由继续可用。 |
| [普通日 K DTO](../../src/biz/schemas/wealth/market/index_detail.py#L217) · [调试 DTO](../../src/biz/schemas/wealth/market/index_detail_debug.py) · [调试投影](../../src/biz/queries/wealth/market/index_detail/debug_response.py#L68) | 两端普通和调试日线均必有 `nineTurnMarkers`、`nineTurnDataStatus`，包括空页。区分现有带游标的算子日线、保留四轨的上证算子日线及无游标成品日线。路由声明、实际 DTO、调试投影与 OpenAPI 对齐。周月线响应分支只接受 `period=week/month`，避免缺字段的日线被通用模型接受。周月线线上字段不变。阶段 5 同步指数详情 API 合同的日线字段和错误，独立接口合同留到阶段 7 退场。 |

#### 日线九转回包和失败处理

- `nineTurnMarkers` 按本页实际交易日升序，每日最多一个，只展示 1–9，9 为完成标记，日线 `tradeTime=null`。0 和超过 9 的结果仍算日期已覆盖。预热日期不进入回包，本地日线标记沿原结果。
- `nineTurnDataStatus` 复用现有状态、错误码、消息、期望和观测截止日字段，日 K 专用模型增加 `ERROR`，独立九转和分钟状态模型保持。期望截止日取本页 `dataStatus.expectedTradeDate`，算子路径沿原开市日口径，成品路径沿原选页上界。观测截止日是本页最后一个有合法九转结果的日期，零计数也计入。目标、匹配和缺失根数用于状态判定与验收记账。顶层日 K `dataStatus` 仍表示行情。 [状态规则](../../src/biz/services/wealth/market/nine_turn/nine_turn_response_policy.py#L128) · [状态字段](../../src/biz/schemas/wealth/market/nine_turn.py#L26)

| 条件 | 日线九转回包 |
| --- | --- |
| 无行情，或本页有行情但全未匹配 | `EMPTY`、`[]`、`NT_SOURCE_NOT_READY`。用 `bars` 和各自状态区分两种情形。 |
| 部分交易日未匹配 | `PARTIAL`、`NT_ALIGNMENT_PARTIAL`，保留已匹配日期的有效标记和最后覆盖日。 |
| 全部日期已匹配，最后覆盖日早于期望日期 | `DELAYED`、`NT_SOURCE_NOT_READY`，保留有效标记。 |
| 全部覆盖且达到期望日期 | `READY`，无可展示标记时为 `[]`。 |
| 成品附加九转查询失败、超时或已知九转合同错误 | HTTP 200 返回已选 K 线，九转 `ERROR`、`[]`，观测日期为 `null`。查询失败和超时用 `NT_QUERY_FAILED`，版本或计数校验失败用 `NT_SOURCE_CONTRACT_INVALID`。阶段 6 按原参数重试该页。 [原错误映射](https://github.com/chiuser/goldenshare/blob/dcb79bad0299a3a11403606328267edb3b27c24e/src/biz/api/wealth/market/index_detail_nine_turn.py#L76) |
| 原日 K 失败，或本地／Prod 上证联合算子执行和输出校验失败 | 沿用原日 K 错误处理及 `ID_QUERY_FAILED` 等响应。联合计算只执行一次。 |

正常读数按上表前四行依次判定。对成品路径，若附加查询或校验失败，直接用该项 `ERROR` 规则。

成品路径使用 [get_db_session()](../../src/app/dependencies/db.py#L12) 的普通请求会话，[会话工厂](../../src/db.py#L25) 未显式启用 PostgreSQL 只读事务。本次继续使用这一个会话并只读数据。行情成功后，用保存点包住额外九转 SELECT 和已知结果校验。保存点内以毫秒设置局部 `statement_timeout`，已有库端非零时限时取该时限与本请求剩余读数时间的较小值。剩余时间按 `query_kline_response()` 的 `arrived_at` 和 [现行算子配置](../../src/foundation/config/settings.py#L95) 推导，默认总时限 8,000 毫秒减清理预留 2,000 毫秒，再扣已耗时间。这一时限只约束附加查询，耗尽时按九转查询超时组装。成功时先在内存中取全匹配结果，再回滚这个只读保存点来恢复原超时设置。已知查询或合同失败也回滚保存点，按上表组装。连接失效时停止继续查询，由原请求会话退出回收连接。未预期异常和行情本身的错误按原处理。成品查询继续走现有同步线程和会话清理，联合算子沿 `ExecutionControl` 中断、释放及重试。

<a id="index-daily-nine-turn-stage-6"></a>

### 13.2 阶段 6　页面切换

**目标与进入条件。** [阶段 5 补充正式验收](#prod-index-daily-alignment-formal-audit)已通过，候选后端为 `796f03c95`。本阶段让现有主要指数的普通页、调试页统一消费日 K 同批回包。范围是页面、前端类型和对应测试，沿用阶段 5 的后端合同。正式部署及正式读取单独执行 §13.5。阶段 7 再删除独立日线九转后端路由。

| 位置 | 迁移和退场动作 |
| --- | --- |
| [日线类型](../../wealth/src/features/index-detail/api/indexDetailApiTypes.ts#L172) · [普通请求](../../wealth/src/features/index-detail/api/indexDetailApiClient.ts#L35) · [调试请求](../../wealth/src/features/index-detail/debug/apiClient.ts#L15) | 日线类型随 [API 合同 §5.5、§5.7](../../wealth/docs/pages/index-detail/index-detail-api-contract-v1.md#sse-daily-kline-api)要求 `meta.nextEndDate`、`nineTurnMarkers` 和 `nineTurnDataStatus`。周、月线继续使用各自回包。上证非空日 K 每根保留四轨。普通与调试使用原盘口及日 K 地址。单根测算继续按原参数读取两根。 |
| [首屏控制器](../../wealth/src/features/index-detail/controller/useIndexDetailController.ts#L61) · [日线校验及历史控制器](../../wealth/src/features/index-detail/controller/useIndexDailyHistory.ts#L55) | 首批 `endDate` 使用 `page-init.asOfTradeDate`。盘口为空时直接显示日 K 无数据。续页将上一成功页游标原样作为截止日。两批都显式请求 `period=day`、`limit=500`，共用下述验收校验。删除按上证或字段是否存在决定分页的旧分支。K 线、指标、九转和游标整页通过后一起保存，保留预取、缓存、视野和按需合并。删除 `embeddedNineTurn`、`loadLayer()`、旧日线图层重试以及仅服务它的缓存字段。 |
| [共享页面](../../wealth/src/pages/index-detail/IndexDetailPageView.tsx#L119) · [主图](../../wealth/src/features/index-detail/chart/IndexChartWorkspace.tsx#L84) · [技术面](../../wealth/src/features/index-detail/sidebar/IndexTechnicalTab.tsx#L36) | 主图使用首批及已显示续页的标记，技术面日线行使用首批状态，只有首批最后一根有标记才显示序号。历史拖动或切换周期不改变日线摘要。两处读取同一份首批状态，不依据标记数组长度重判服务端状态。移除首批 `stateFor("day")`、`ensure("day")`、日线专用重试和主图的旧历史图层错误按钮。保留调试页已有识别和波段控件。 |
| [指数九转前端读取](../../wealth/src/features/index-detail/api/indexNineTurnLoader.ts#L7) · [九转客户端](../../wealth/src/features/nine-turn/api/nineTurnApiClient.ts#L28) | 将指数独立读取收窄为分钟九转，删除指数日线 URL、`startDate` 映射、日线分支和只覆盖旧补查的测试夹具。打开技术面仍按现有能力补取未加载的分钟周期，分钟错误、取消和重试沿用现有入口。检查共享类型及股票消费者，保留分钟频率、游标、错误响应和共用标记显示。 |

#### 13.2.1 回包、摘要与到头

- 校验指数、周期、请求截止日、根数和 `meta.count` 一致。K 线日期正序唯一，续页最后一根早于已接受页面的最早一根。游标必有且非空值为早于本页首根的交易日。短页与空页的游标为 null，满页游标为 null 也立即停止请求。前端直接使用后端游标，历史起点和交易日历仍由后端负责。
- 同一页的九转标记日期必须按序、无重复并对应本页某根 K 线，日线标记的日期、方向和序号沿用现有合同。校验九转状态和日期字段，期望日与本页 `dataStatus.expectedTradeDate` 对应，非空九转观测日也必须属于本页实际交易日。滑动到历史区时，只在相应 K 线已经显示后绘制其标记及四轨。回包字段或日期校验失败，整页沿用日 K 失败流程，缓存和游标保留。
- 有 K 线且九转为 `READY` 时展示合法标记，空数组显示「当前窗口暂无九转标记」。较早的标记仍可画在图中，最后一根无标记时摘要序号显示 `--`。九转 `DELAYED` 或 `PARTIAL` 保留合法标记，在主图和首批摘要按数据状态说明延迟或缺项，使用回包的实际、期望日期和说明字段。日 K 空页显示行情无数据，已经显示行情的普通续页遇到空页则保持原画面。九转 `EMPTY` 表示该页没有可用九转数据，随日 K 本身状态分别展示。原成品附加查询的 HTTP 200 和九转 `ERROR` 属于阶段 5 历史记录，当前联合计算失败走日 K 错误。页面遇到旧回包的九转 `ERROR` 时走同页失败处理。

<a id="index-daily-nine-turn-stage-6-retry"></a>

#### 13.2.2 同参重试和取消

| 失败位置 | 用户动作和请求 | 保留与验收 |
| --- | --- | --- |
| 盘口未成功 | 「重新加载」先重试原 `page-init`，成功取得有效行情日期后按该日期发首批日 K。 | 本次仍按原路由、指数和页面日期。失败期间没有下游日 K 请求。正常空盘口沿用现有无数据页。 |
| 盘口成功后首批日 K 失败 | 「重新加载」只重发一次相同普通或调试日 K，保留 `tsCode`、`period=day`、原 `asOfTradeDate` 和 500 根。主图与摘要一同使用成功结果。 | 在当前指数和页面日期下保留成功盘口及首批参数。连续点击在本次请求未结束时不再发请求。验收为 1 次盘口、2 次同参数日 K，以及 0 次独立日线九转。 |
| 日 K 续页失败 | 保留现有左端失败提示，下一次试图越过左端的拖动以原游标重试。 | 保留首批和已显示历史、标记、盘口、摘要与视野。同一手势最多一次请求，失败时游标不推进，重试成功后该页只合并一次。 |

指数、页面交易日变化或离开时取消旧盘口、首批和续页请求，明确区分用户主动查看最近交易日与重试。切换离开日线沿用现有历史会话取消。已中止或已经过期的成功与失败回包都不提交给新页面。鉴权和参数错误沿用原错误状态。

#### 13.2.3 开发验收

1. 执行 `npm --prefix wealth run typecheck`、`npm --prefix wealth run test` 和 `npm --prefix wealth run build`，构建和测试临时工作目录放在仓库外。控制器按现有 10 个指数代码参数化核对相同日线合同。用同一份可信夹具覆盖普通和调试地址，以及字段缺失、错代码、错页、重复或页外标记等反例。替换指数旧大页和补查的预期，保留混合用例仍适用的参数、取消、周月线、分钟、单根测算和股票相关断言。 [控制器用例](../../wealth/src/features/index-detail/controller/useIndexDetailController.test.tsx) · [请求用例](../../wealth/src/features/index-detail/api/indexDailyHistoryRequests.test.tsx)
2. 隔离浏览器普通和调试各验上证与非上证。普通生产构建验证普通入口，调试用现有开发入口 `?debug=1`，两边连接隔离 PostgreSQL 上的真实盘口及日 K 路由。复用 §13.10 保存的行情构造临时输入并以留存回包为对照；关键接入算子、查询及页面 HTTP 使用实际实现。再用可控响应覆盖短页、满页到头、合法空页、无标记、延迟、缺项、失败重试和快切取消。分钟能力开启的隔离样本按照现有分钟合同验证补查、失败和重试。记录使用真实路由和替身的范围。
3. 对照浏览器网络及画面。核对盘口及图上量额、上证四轨、主图和摘要同源、后续页只合并一次、拖动后视野稳定、到头不再取数。打开技术面或九转开关不额外读取日线。普通与调试数据相同，调试诊断沿用。源码调用和两端浏览器网络中的旧日线九转请求均归零。隔离使用临时数据和环境，正式 Prod 与 DG 读取预算为零。 [页面用例](../../wealth/src/pages/index-detail/IndexDetailPage.test.tsx) · [技术面用例](../../wealth/src/features/index-detail/sidebar/IndexTechnicalTab.test.tsx)

#### 13.2.4 编码门禁矩阵

沿用[指数日线已验收的图表及交互基线](../../wealth/docs/pages/index-detail/index-detail-low-level-design-v1.md#sse-daily-kline-step-3-checklist)，本阶段业务方案及合同以[方案 §7.2](technical-indicator-nine-turn-plan-v1.md#prod-index-daily-page-cutover)和本节为准。按 [Wealth 模块交付清单](../../wealth/docs/system/module-delivery-checklist-v1.md#2-硬检查)核对。

| 清单 | 适用性 | 落地和验证 |
| --- | --- | --- |
| §2.1 交付事实链 | 适用 | 沿用现有页面与拖拽交互，按方案 §7.2、API §5.5、§5.7 和本节核对首批、续页与失败状态。 |
| §2.2 后端事实 | 适用 | 首屏和历史页消费同批 K 线与九转状态。浏览器逐项对照原回包。 |
| §2.3 状态机 | 适用 | §13.2.1–13.2.2 覆盖请求中、无数据、正常、延迟、缺项、失败和取消。 |
| §2.4 显示语义 | 适用 | 主图与技术面保留真实标记和空值，浏览器对照盘口单位、日期和摘要。 |
| §2.5 测试行为 | 适用 | 控制器和页面测试核对原参重试、请求次数、历史合并和切换取消。 |
| §2.6 同步文档 | 适用 | 开发收尾同步本方案、LLD 和受影响的指数详情合同或设计，保留早期阶段证据。 |
| §2.7 渐进替换 | 适用 | 阶段 6 切页面，阶段 7 删除旧后端路由。隔离及发布记录检查阶段边界。 |
| §2.8 消费者 | 适用 | 普通、调试、图表、摘要、分钟和单根测算按 §13.2 回归。 |
| §2.9 坐标与说明 | 适用 | 复验现有图表历史左插后的日期和坐标，沿用左端失败提示。 |
| §2.10 计算与传输 | 适用 | 用网络记录证明每页 500 根、重复请求为零，读数和回退按 §13.5.2。 |
| §2.11 策略配置 | 不适用 | 本阶段使用原名单和图表常量，验收核对现有名单。 |
| §2.12 清单映射 | 适用 | 开工前和开发完成后按本表对账。 |
| §2.13 例外与断言 | 适用 | 无新增例外。按 §13.2.3 断言图表标记与本页日期对齐。 |
| §2.14 显式坐标参数 | 不适用 | 现有图表坐标参数原状，历史视野回归见 §2.9。 |
| §2.15 并排双图 | 不适用 | 日线面板上下排列，时间轴验证见 §2.9。 |
| §2.16 卡片文案 | 适用 | 沿用技术面九转摘要结构，验证状态说明在现有卡片空间的显示。 |
| §2.17 真实核心用例 | 适用 | 运行现有 `tests/app/technical_indicators/test_index_daily_prod_nine_turn.py` 的隔离 PostgreSQL 路由测试，再按 §13.2.3 启动隔离后端与浏览器。核对盘口日期与量额、K 线日期及游标、九转标记及状态、上证四轨、错误码和同参恢复。 |
| §2.18 八项通用原则 | 适用 | 分别复核本表事实源、合同、配置、默认行为、日期排序、读取预算、错误和诊断、页面可见结果对应项。 |

<a id="index-daily-nine-turn-stage-6-readiness"></a>

#### 13.2.5 开工复核（2026-11-29）

**具备阶段 6 前端开发及隔离验收条件。** 已用 CodeGraph 和源码核对普通及调试入口、共用首批和历史控制器、技术面、分钟补查、实际回包合同及消费者。阶段 5 留存回包已再次核对上证和深证成指首批、实际游标续页，深证成指普通和调试的盘口日期及成交量与首批相符。此条为阶段 6 开发前记录，完成情况见下节。

生产构建的普通入口和现有调试 API 与 §13.5 的正式验收分工一致，读取预算包括顶部自动请求和回退后的验证。发布窗口、运行中的准确旧组合及其恢复材料在发版前确认。此次复核只使用代码和留存证据，正式读取为零。

<a id="index-daily-nine-turn-stage-6-isolated-audit"></a>

#### 13.2.6 阶段 6 隔离验收与独立审计（2026-11-29）

**前端开发和隔离验收通过。** 先提交方案和 LLD `0e2130636`，再修改前端。Chrome 分别打开普通生产构建和开发调试页 `?debug=1`。两种页面的盘口和日 K 均使用 `796f03c95` 后端的实际路由、计算和组装，输入来自 §13.10.9 已保存的基础行情和交易日历，写入本机新建的隔离 PostgreSQL。对照使用原留存候选回包。浏览器鉴权使用隔离会话，顶部栏使用空响应夹具。调试页量化结构查询为隔离环境中的 404，波段核对仍有原控件，由既有调试测试覆盖。空页、状态、失败、暂停和分钟用例通过可控响应验证页面行为。新增正式 DG 和 Prod 读取均为 0。

| 要求 | 复核证据 |
| --- | --- |
| 普通和调试首批、续页和量额 | 上证综指从 `2026-11-17` 请求 500 根，按实际游标 `2024-10-25` 续 500 根。深证成指从 `2026-11-27` 请求 500 根，实际续页游标 `2024-11-06`。两种页面合计对照 8 份回包、4,000 行次，逐根比对日期、行情、指标、九转和状态。每个指数在各自页面的两页合计 1,000 个不同交易日。两个指数的盘口日期、成交量及成交额均与首批末根一致，上证每根均含四轨。 |
| 主图与技术面 | 上证首批和续页分别有 453、439 枚九转标记，深证成指分别有 451、446 枚。普通页和调试页均可拖到续页中的实际 K 线，上证悬浮样本为 `2024-08-30`，深证成指为 `2024-09-11`，收盘价与续页一致。截图核对历史标记及上证四轨有绘制，摘要仍分别显示首批末根「下序 3」「上序 1」。打开技术面和开关九转没有额外日 K 请求。图表原位左插和短页坐标由 [共用图表测试](../../wealth/src/shared/charts/detail-workspace/DetailChartWorkspace.test.tsx#L187) 核对。 |
| 原参数重试 | 普通和调试分别注入一次首批和一次续页日 K 失败。每组日 K 状态依次为 500、200、500、200，首批和续页各自的重试 URL 完全相同。每组成功盘口一次，重试没有再读盘口。调试页开发模式在初次挂载时另有一次浏览器已取消的盘口，取消后只有一次成功结果。续页失败期间首批、盘口和摘要仍可用，成功后按原游标接续。另验盘口自身失败时没有先发日 K，重新加载才按原参请求盘口及首批。 |
| 到头、状态和取消 | 隔离浏览器核对 3 根短页、500 根满页、空首批和空续页。游标为 null 后继续拖动未增加请求。验证无标记、延迟、部分缺失、侧栏的日期和说明，以及切换指数与日期时浏览器取消旧请求。10 个主要指数走同一合同，控制器回归验证重复或页外标记、缺字段、错指数或错页、取消续页及过期回包。 [控制器用例](../../wealth/src/features/index-detail/controller/useIndexDetailController.test.tsx) |
| 旧入口零调用及周期回归 | 16 个 Chrome 场景中共观测 28 次日 K 请求，旧 `/index-detail/nine-turn` 为 0 次。源码和生产构建也找不到该日线 URL 或旧独立图层补查。分钟场景只发送 15、30、60、90、120 分钟的 5 次补查，15 分钟失败后只重试该周期一次。完整前端回归覆盖周月线、单根测算、股票与调试控件。旧后端路由仍在阶段 6 候选中。 |
| 全量回归与阶段边界 | Wealth 类型检查、191 个测试文件中的 1,745 个用例及生产构建通过。[隔离 PostgreSQL 路由回归](../../tests/app/technical_indicators/test_index_daily_prod_nine_turn.py) 7 个用例通过。独立复核对照留存回包、浏览器网络记录及代码差异，后端和算子包没有文件变更。正式部署与发版验收尚待授权，按 §13.5 的预算和回退步骤执行。阶段 7 尚未开始。 |

用 `codegraph_explore` 与源码核对普通和调试入口、共用首批及续页控制器、图表、摘要、分钟补查及回包合同。正式环境仍需核对运行中的后端、技术指标包和财富前端产物，以及在用页面的旧接口调用数。隔离记录保存在 `/private/tmp/gs-stage6-verify.bAepv6`，含浏览器请求、实际图表截图及独立复核脚本。

<a id="index-daily-nine-turn-stage-7"></a>

### 13.3 阶段 7　旧后端支路退场

**目标与依据。** 阶段 6 已将普通指数页和调试入口切到同批日 K，正式验收版本为 `dcb79bad0`。阶段 7 从本地和 Prod 删除 `GET /api/v1/wealth/market/index-detail/nine-turn`，让旧 URL 返回 HTTP 404。继续用现行日 K、股票和指数分钟接口提供九转。开发及隔离验收、正式发布和线上核验分别授权。 [阶段 6 正式证据](#index-daily-nine-turn-stage-6-prod-acceptance)

#### 13.3.1 清理和保留范围

| 位置 | 改动及保留内容 |
| --- | --- |
| [App 路由注册](../../src/app/api/v1/router.py#L95) · [旧日线路由](https://github.com/chiuser/goldenshare/blob/dcb79bad0299a3a11403606328267edb3b27c24e/src/biz/api/wealth/market/index_detail_nine_turn.py#L44) | 从 `src/app/api/v1/router.py` 删除 `wealth_market_index_detail_nine_turn` 的导入和 `include_router()`。删除 `src/biz/api/wealth/market/index_detail_nine_turn.py`，包括旧路由、专用参数白名单和异常转换。保留普通和调试的日 K 路由、`_include_local_minute_router()` 与现有分钟挂载条件。 |
| [专用查询服务](https://github.com/chiuser/goldenshare/blob/dcb79bad0299a3a11403606328267edb3b27c24e/src/biz/queries/wealth/market/index_nine_turn/index_nine_turn_query_service.py#L41) · [专用 SQL 查询](https://github.com/chiuser/goldenshare/blob/dcb79bad0299a3a11403606328267edb3b27c24e/src/biz/queries/wealth/market/index_nine_turn/index_nine_turn_query.py#L22) | 删除 `src/biz/queries/wealth/market/index_nine_turn/` 下的查询服务、SQL 查询和只含包说明的 `__init__.py`。两个专用异常随查询服务一并删除。旧查询在 Prod 用指数日线技术因子表选日期，在本地用 DG 日线选日期，再匹配指数日线九转结果表，两条路径均随旧路由退场。 |
| [日线专用游标](https://github.com/chiuser/goldenshare/blob/dcb79bad0299a3a11403606328267edb3b27c24e/src/biz/services/wealth/market/nine_turn/daily_nine_turn_cursor.py) · [DG 日线读取器旧选页方法](https://github.com/chiuser/goldenshare/blob/dcb79bad0299a3a11403606328267edb3b27c24e/src/foundation/clients/local_lake/index_daily_reader.py#L119) · [九转回包组装](../../src/biz/services/wealth/market/nine_turn/nine_turn_response_policy.py#L28) | 删除 `daily_nine_turn_cursor.py`、`IndexDailyLakeReader.ordinary_daily_page_dates()` 及 `validate_index_daily_nine_turn_version()`。保留日线读取器的行情、交易日历和分区共用函数。指数、股票分钟都调用 `build_nine_turn_response()`，保留该方法、共用参数解析 `nine_turn_query_params.py`、错误类型、DTO、分钟游标和回包大小限制。普通和调试日 K 继续用 `compose/nine_turn.py` 及原有算子组装。 |
| [旧接口测试](https://github.com/chiuser/goldenshare/blob/dcb79bad0299a3a11403606328267edb3b27c24e/tests/web/test_wealth_index_nine_turn_api.py) · [本地混合夹具](../../tests/web/test_wealth_index_detail_local_daily_sources.py#L46) | 删除旧接口的成功、参数校验、结果覆盖和分页用例及专用造数。混合夹具撤掉旧路由导入与挂载、旧九转表的建表和造数，以及仅调用旧接口的 `test_local_nine_turn_*`。保留普通和调试盘口测试、临时行情及交易日历、估值和权重夹具，以及拒绝读取旧技术因子文件的断言。实际 App 路由的退场测试按 §13.3.2 放到指数详情 Web 测试。 |
| [Prod 日 K 混合夹具](../../tests/app/technical_indicators/test_index_daily_prod_nine_turn.py#L156) · [上证四轨回归](../../tests/app/technical_indicators/test_index_daily_prod_trend_channel.py#L33) | 从 Prod 日 K 夹具删除 `build_legacy_router` 的导入和挂载。保留故意与基础行情不同的旧表记录及 SQL 断言，用来证明日 K 不查旧成品。保留上证四轨、首批、续页、数据起点、取消和同参重试回归。共用回包的大小限制测试仍有效，不按测试里的周期字符串清理。 |
| [波段审计脚本](../../scripts/research/index_market/xxm_page_request_audit.py#L475) | 只删除 `isolated_app()` 中旧日线九转模块的导入项和 `target.include_router(index_detail_nine_turn.router)`。保留盘口、日 K、分钟、量化结构和波段的审计入口。脚本原有的 `run_sse_kline` 实参与部分模块 `.router` 写法已独立于本次退场过时，本阶段只核对旧引用清零和离线语法，不运行正式数据审计，也不顺带修补其他路径。 |
| [在用 API 合同 §5.8](../../wealth/docs/pages/index-detail/index-detail-api-contract-v1.md#local-index-daily-nine-turn-api) · [运营表卡](../../src/ops/queries/biz_table_card_query_service.py#L47) | 实施时同步 API 合同，标明旧入口已退场，实际日 K 合同仍见 §5.7。保留历史记录，删除文件后把有关历史代码链接改为对应版本的链接。运营仍用 `IndexNineTurnDaily` 表模型，波段核对等仍使用指数日线技术因子。两张表、模型、DG 文件、生产和同步，均按现行合同运行。 |

#### 13.3.2 隔离验收

1. **确认旧地址真正退出。** 用实际 `src.app.web.app` 装配，在隔离本地和 Prod 配置下各对比一次删除前后。删除前用 OpenAPI 确认旧路径存在。候选对 `GET /api/v1/wealth/market/index-detail/nine-turn` 返回 404，且 `GET /api/openapi.json` 的 `paths` 精确查不到该路径。避免在手工漏挂路由的测试 App 上把本来就会返回的 404 当成验收结果。同时断言普通及调试日 K 仍在，两种配置下分钟端点各自保持原有可用性。本地隔离测试只替换正式 Lake 根路径的边界检查及测试用数据库，生产代码的目录和能力限制保持现行规则。 [真实 Web 测试入口](../../tests/web/conftest.py#L209) · [分钟挂载条件](../../src/app/api/v1/router.py#L167)
2. **日 K 和盘口照常。** 跑已有隔离 PostgreSQL 的普通、调试日 K 和本地临时 Parquet 的盘口与日 K 测试。核对首批、续页、九转标记和状态、游标、盘口量额和上证四轨。保留旧成品查询零读数断言。隔离失败时保留证据，诊断或修改后重新验证受影响用例及实际装配，不用正式环境试错。 [Prod 日 K](../../tests/app/technical_indicators/test_index_daily_prod_nine_turn.py#L195) · [本地日 K](../../tests/app/technical_indicators/test_index_daily_kline_integration.py) · [本地盘口](../../tests/web/test_wealth_index_detail_local_daily_sources.py#L94)
3. **指数和股票分钟真实回归。** 以阶段 6 的 `dcb79bad0` 和候选分别运行相同的临时 Parquet、隔离数据库和路由。指数覆盖 5、15、30、60、90、120 分钟，核对独立分钟九转与分钟图回包中的标记、时间、状态及游标首批／续页一致。用已有可复算的非空标记序列核对方向和序号，连同正常空标记用例一起验。股票比较独立分钟九转和分钟图的同批结果、游标及原错误响应。保留 1 分钟无九转、覆盖不足返回空、错误请求不触发读取，以及 Prod 不挂股票及指数分钟九转的反例。 [指数分钟实链路测试](../../tests/web/test_index_detail_minutes_api.py#L99) · [指数非空标记与预热](../../tests/foundation/technical_indicators/test_index_minutes_recent.py#L144) · [股票分钟实链路测试](../../tests/web/test_stock_detail_minutes_api.py#L77)
4. **技术面和触发次数。** 运行指数页和分钟九转前端回归，日线摘要只用同批日 K。确认已打开的分钟周期使用分钟图回包，技术面仅补取尚未加载且受支持的分钟周期，失败只重试该周期，1 分钟不请求九转，旧日线 URL 发出次数为 0。后端和前端用例使用同一合同，模拟响应仅用于页面交互和故障断言。 [指数页分钟摘要测试](../../wealth/src/pages/index-detail/IndexDetailPage.test.tsx#L444) · [分钟补查和重试测试](../../wealth/src/features/nine-turn/controller/useNineTurnSeriesRegistry.test.tsx)
5. **引用和执行边界。** 在源码、测试及工具中复查旧模块、日线专用游标和版本校验的引用归零，允许在 404 回归和历史文档中保留旧 URL 字符串。检查波段审计脚本语法和文档链接。隔离验收使用仓库外临时目录，正式 DG、Prod 行情和 SQL 预算均为 0。复用已有用例和阶段 6 留存证据，完整波段审计与线上故障注入无需执行。

<a id="index-daily-nine-turn-stage-7-release"></a>

#### 13.3.3 发布前日志、正式读取预算和回退

1. **停机前复查。** 用 Nginx 访问日志和 Web 访问日志，从阶段 6 首次同批切换至本次准备发布时统计旧路径，忽略查询串，分开记录状态码及来源类型。核对活跃 Web 版本及线上前端，区分验收、已知产品页、受支持调用方和无关探测。若发现受支持入口仍在请求，或成功请求来源无法解释，先完成迁移或查清来源，再发布。若只有验收流量，如实记录覆盖范围，不把零命中写成所有客户端都已刷新。日志只保留汇总及时间范围，不输出原始日志或账号信息。
2. **发布和回退材料。** 隔离验收通过、发布前复查完成并获授权后，按 [Web 限定发布流程](../release/release-process-v1.md#3-发布动作与服务范围)切换候选，只停启 Web。登记候选 SHA 与可恢复的阶段 6 运行版本。技术指标包和财富静态产物沿用阶段 6，启动前后核对内容摘要、配置和 unit。保留旧版本供恢复，整套发布流程里的迁移、数据初始化和其他服务重启不在本步。失败时停止验收，恢复已验收的阶段 6 组合，核对版本和健康后只执行下表恢复项。

| 阶段 7 正式只读核验 | 每项请求和通过条件 | 上限 |
| --- | --- | ---: |
| 退场合同 | 候选正式入口用已有有效会话请求一次无查询参数的 `GET /api/v1/wealth/market/index-detail/nine-turn`，须返回 404。旧路由即使误挂，缺少 `tsCode` 会在参数解析时返回 400，行情查询入口不会执行。再直接从同一运行中的 Web 进程取一次 `/api/openapi.json`，按路径键确认旧接口消失、日 K 仍在、Prod 指数和股票分钟九转仍未挂载。这两次不读取行情。 | 2 次 HTTP |
| 候选日 K | 用已有有效会话直接 GET 上证 `/api/v1/wealth/market/index-detail/kline?tsCode=000001.SH&period=day&endDate=2026-11-17&limit=500` 一次，与 §13.5.4 留存的同参首批对照日期、根数、量额、四轨、九转和游标。计算指标沿用原对照精度。 | 1 次行情请求，最多返回 500 根 |
| 按需回退核对 | 恢复阶段 6 后仅用同参上证日 K 核对恢复结果，以 §13.5.4 留存回包和阶段 6 应用身份确认。 | 1 次行情请求，最多返回 500 根 |
| 健康探测 | 候选启动稳定后各取一次 `/api/health` 与 `/api/v1/health`，如回退则恢复稳定后各取一次。两入口调用同一个健康查询 `SELECT 1`。 | 正常 2 次，含回退最多 4 次 |

三个候选核验请求对应退场地址、接口登记和保留的日 K。正常最多 3 次正式核验 GET，其中 1 次读行情。含按需回退最多 4 次，其中 2 次读行情。另计健康探测，正常和含回退的总探测请求上限分别为 5 次、8 次。阶段 6 的额度不转用。日志、服务身份和文件摘要直接核对。正式 DG、数据库直连、分钟接口、额外浏览器页面和自动重试的读取额度均为 0。两次可能的日 K 读取沿用 §13.10.3 的算子时限、预热及读取规则。正式执行按地址、次数和参数限制，失败、取消或结果不明的已发请求计入预算。任一项不通过就停下并保留证据，回退使用专属额度。中断后只补尚未发起且仍可对照的步骤，追加读取或再发布单独确认。

<a id="index-daily-nine-turn-stage-7-readiness"></a>

#### 13.3.4 开工复核（2026-11-29）

阶段 6 的 `dcb79bad0` 已完成正式验收。已有线上证据覆盖北京时间 11 月 29 日 22:00:13 到 22:24:21。Nginx 和 Web 日志的旧路径命中均为 0，期间 11 条行情请求均为阶段 6 正式验收，未观察到普通用户流量。11 月 27 日 22:21:31 旧版上证页面曾在日 K 后调用该路径一次并返回 200。现行生产前端没有旧日线 URL，仓库静态核对未找到其他产品调用方，日志与页面证据在正式发布前按 §13.3.3 更新。

用 `codegraph_explore` 和逐项源码核对旧路由、专用查询、游标、分钟共用函数、两类测试夹具及审计脚本。另以实际 App 隔离装配复核两种配置的 OpenAPI。修改前均有旧日线路径和现行日 K，指数和股票分钟路径在启用的本地配置存在，在 Prod 配置中缺席。现行版本已有 107 项本地隔离基线通过，其中 102 项覆盖指数及股票分钟路由、合并回包、游标和共用组装，另 5 项覆盖指数及股票分钟计算、预热和合成周期。基线来自改动前，候选必须重跑 §13.3.2。文档补齐后具备阶段 7 开发及隔离验收条件。正式发布仍需复查日志、核对恢复材料并确认本节读取预算。本轮只编写文档和核对基线。

<a id="index-daily-nine-turn-stage-7-isolated-audit"></a>

#### 13.3.5 阶段 7 隔离验收与独立审计（2026-11-29）

方案和 LLD 先提交为 `561ddd147`，随后完成 §13.3.1 的旧路由、专用查询及游标清理。以阶段 6 发布版本 `dcb79bad0` 为基线，逐项核对 §13.3.2。隔离验收与独立审计通过。

| 验收项 | 证据 |
| --- | --- |
| 旧地址和 OpenAPI | 用实际 Web 应用的本地和 Prod 配置，对无查询参数的旧地址发 GET。两种配置的基线均返回 400，候选均返回 404。完整 OpenAPI 路径集合对照只少了旧日线九转地址。普通和调试日 K 路径均保留。开启分钟能力的本地配置继续挂载指数和股票各自的分钟行情、指标和九转，Prod 仍按配置缺席。装配检查连接临时 SQLite，本地分钟使用临时 Lake 路径。 [Web 回归](../../tests/web/test_wealth_index_detail_api.py#L672) |
| 盘口和日 K | 临时 Parquet 的本地盘口和日 K，以及隔离 PostgreSQL 中的 Prod 盘口和日 K 均通过。核对普通和调试首批、续页、量额、九转与状态、游标、上证四轨、满页到头、取消和同参重试。合并日 K 的旧成品表零查询断言继续通过。 [本地盘口](../../tests/web/test_wealth_index_detail_local_daily_sources.py) · [本地日 K](../../tests/app/technical_indicators/test_index_daily_kline_integration.py) · [Prod 日 K](../../tests/app/technical_indicators/test_index_daily_prod_nine_turn.py) |
| 指数与股票分钟 | 两个版本使用同一批临时 Parquet，对照 11 个场景，回包内容一致。指数 5、15、30、60、90、120 分钟的独立九转与分钟图同批结果相同，首批和续页日期时间按原游标接续。指数 5 分钟非空样本校出 `11:05`、`11:10`、`11:15` 的下序 1、2、3，1 分钟无九转。股票 30、90 分钟首批和续页的图表与独立九转相同。股票 30 分钟样本在续页的 `13:30`、`14:00` 显示上序 1、2，首批的 `14:30`、`15:00` 显示上序 3、4。请求 501 根仍返回 400 / `NT_REQUEST_INVALID`。另由现有回归验证行情不足时的空结果、非法请求不读行情、预热和合成周期。股票回包对照使用隔离身份夹具，行情读取、计算、组装和被测路由使用实际代码。 [指数分钟](../../tests/web/test_index_detail_minutes_api.py) · [股票分钟](../../tests/web/test_stock_detail_minutes_api.py) |
| 技术面和请求 | 财富前端 4 个测试文件的 65 项通过。日线摘要只使用同批日 K。已打开的分钟周期复用分钟图回包，技术面只补查尚未加载且支持的周期，失败只重试该周期，1 分钟及旧日线地址的请求数为 0。 [指数详情页](../../wealth/src/pages/index-detail/IndexDetailPage.test.tsx) · [补查与重试](../../wealth/src/features/nine-turn/controller/useNineTurnSeriesRegistry.test.tsx) |
| 清理边界 | 对照基线和当前源码，旧模块、日线专用游标和版本校验在运行代码及工具中无引用。共用分钟组装和日线行情读取除对应专用函数外与基线一致。算子、前端运行代码、DG 产出、运营表模型和正式数据未参与变更。波段审计脚本只清理旧路由引用，Python 语法和文档链接检查通过。脚本既有的装配问题见 §13.3.1，未执行该脚本的行情审计。 |

后端回归共 206 项，其中 Web、本地日 K 和依赖边界 163 项，共用回包策略与分钟计算 35 项，隔离 PostgreSQL 8 项。使用 `codegraph_explore` 初查路由、查询和保留能力后，独立复核用源码补核了指数、股票分钟对同一回包组装的调用，并复查完整 OpenAPI 路径和留存的分钟回包。本次正式 DG、Prod 行情及正式 SQL 请求均为 0。发布前须按 §13.3.3 更新线上日志检查并确认回退版本与正式验收预算。

<a id="index-daily-nine-turn-stage-7-prod-acceptance"></a>

#### 13.3.6 阶段 7 正式发布验收与收尾（2026-11-30）

**Web 正式验收通过，九转专项收尾。** 管理员完成部署。实际 Web 进程于北京时间 11 月 29 日 23:30:47 启动，工作目录提交为 `252a0dc3feb1d7e70e15da33ed2a270b380bf5d7`。运行配置为 Prod PostgreSQL，Web unit、安装的技术指标包 62 个 Python／SQL 文件及财富静态目录 12 个文件的摘要均与阶段 6 记录一致。已核对阶段 6 提交仍可定位，本次未回退。

| 核验项 | 结果 |
| --- | --- |
| 发布日志 | 11 月 29 日部署后回查留存日志。从阶段 6 启动的 `22:00:13` 至阶段 7 Web 启动的 `23:30:47`，Nginx 和 Web 均记录了 11 条财富请求，旧日线九转路径均为 0。观察到的财富请求与阶段 6 验收相符。阶段 7 启动至 `23:33:18`，补验前也未观察到旧地址调用。此结论仅覆盖留存日志的对应时段。 |
| 健康、接口登记和旧地址 | 11 月 29 日两个健康地址均为 200，返回 `status=ok` 和 `env=prod`。同一运行进程的 OpenAPI 为 200，已移除旧路径，普通和调试日 K 仍挂载，Prod 指数和股票分钟路径继续缺席。11 月 30 日 01:42 通过已登录会话请求一次无参数旧地址，返回 404。 |
| 上证日 K | 同一会话请求一次 `/index-detail/kline?tsCode=000001.SH&period=day&endDate=2026-11-17&limit=500`，返回 200。500 根覆盖 `2024-10-28` 至 `2026-11-17`，日期、四价、量额、全部指标含四轨、九转状态及 453 枚标记均与阶段 6 同参留存回包逐项一致。下一页截止日仍为 `2024-10-25`。页面时间上下文的生成时间及市场状态随请求时间变化。 |
| 请求次数 | 跨两次执行合计 3 次正式核验 GET（OpenAPI、旧地址、上证日 K），另有 2 次健康探测。11 月 30 日只补了旧地址和日 K，复用前一次通过结果。管理员登录请求 1 次，单独记录。行情读取仅上证 1 次，无正式 DG 或数据库直连。 |
| 部署过程偏差 | systemd 记录显示，同一窗口内另有 8 个服务重新启动，超出 §13.3.3 所定仅停启 Web 的范围。线上验收结果覆盖本阶段 Web 合同和日 K 回包，其他重启服务的业务行为未纳入核验。 |

<a id="index-daily-nine-turn-stage-5-acceptance"></a>

### 13.4 阶段 5 独立验收和正式只读预算

**隔离验收先行。** 用同一套临时 Parquet 和隔离 PostgreSQL 比较 `3fed23fba` 与候选，走实际 HTTP 路由。复用 [Prod 上证日线测试](../../tests/app/technical_indicators/test_index_daily_prod_trend_channel.py)、[本地日线及 OpenAPI 测试](../../tests/app/technical_indicators/test_index_daily_kline_integration.py)、[成品分流测试](../../tests/web/test_wealth_index_detail_api.py#L416)和[旧九转测试](https://github.com/chiuser/goldenshare/blob/dcb79bad0299a3a11403606328267edb3b27c24e/tests/web/test_wealth_index_nine_turn_api.py)。

| 场景 | 首批、续页及通过条件 |
| --- | --- |
| Prod 上证算子日 K 和本地指数日 K | 普通、调试各测首批，再把各自首批实际 `meta.nextEndDate` 原样作为续页 `endDate`。日期升序、两页不重叠、标记逐日归属本页。验证休市日、到头短页与合法空页、应有行情缺失和整批算子失败。保留新旧两版原有四价量额、常用指标、趋势通道、状态和游标。 |
| Prod 成品日 K | 普通和调试验证另一主要指数首批及上证 500／501 分流、2,000 根成功和 2,001 根拒绝。大页使用足量夹具。成品 `meta` 保留无游标形状，只查询本页实际交易日，夹具放入页外标记验证不会混入。非空页对九转成品最多一次业务 SELECT，空页零次，原行情和辅助读取数保持。 |
| 状态、失败和合同 | 两端普通、调试实际 JSON 与 OpenAPI 一致，缺任一九转字段的日线 DTO 校验失败，周月线保持原结构。覆盖 `READY + []`、`EMPTY`、`PARTIAL`、`DELAYED`、未知版本和无效计数。隔离 PostgreSQL 真实触发附加查询超时或失败，核对保存点、恢复旧超时、仍可返回原 K 线及连接归还，并同参重试。联合算子另测读取后取消、无成功回包和同参重试。回归旧独立日线九转路由、分钟和股票九转。 |

上证算子样本对候选已读取的同批收盘价独立复算，取目标和紧邻的前 16 根，历史不足用实际已有根数。逐日核对上下计数、1–9 序号及完成标记。每次只调用一次联合算子，行情和日历读取次数不增加。成品按日 K 实际日期检查旧独立接口的命中、缺失、状态和标记。对照上证时，旧查询使用指数日线技术因子成品对应的日期，候选使用指数日线行情与这批预热。记录旧查询本来已读取的九转成品收盘价及覆盖日期，用于解释可证实的来源差异，候选继续以同批输入独立复算。差异无法解释时保留证据，该样本暂不通过。

**正式只读上限 17 次。** 隔离验收通过且取得本次授权后执行。沿用 [Prod 读取验收 §16.4](technical-indicator-read-optimization-low-level-design-v1.md#prod-kline-stage3-audit) 的上证 `endDate=2026-11-17`、500 根，已有首批实际游标为 `2024-10-25`。成品样本定为受支持的沪深 300（`000300.SH`），拟用相同截止日和根数。代码及测试已核实该代码走成品分支，正式覆盖用获准后的首批基线和旧九转对照核实，先确认有可用行情及九转覆盖，再以该样本判定正常链路。 [成品样本依据](../../tests/web/test_wealth_index_detail_api.py#L416)

| 顺序 | 样本与最多请求数 |
| --- | --- |
| 日 K 基线和候选 | 上证普通与调试各首批及一续页，两版共 `2 × 2 × 2 = 8` 次。各入口和版本按自身返回的游标续页，同参比较前先核对首批与游标一致。沪深 300 普通与调试各首批，两版共 `2 × 1 × 2 = 4` 次。合计 12 次。 |
| 旧独立日线九转 | 上证首批、续页和沪深 300 首批的实际首末交易日各请求一次，使用该页实际根数，最多 3 次。普通和调试共用同一页的对照。 |
| 取消和同参重试 | 候选上证普通日 K 首批实际读到行情后断开一次，再按首批参数重试一次，最多 2 次。重试结果与候选首次成功回包对照，成品失败与恢复都在隔离环境验证。 |

`12 + 3 + 2 = 17` 次已含样本核实、基线、候选、最后对照和取消重试。正式请求一旦开始读取即计次，失败、空页、取消同样计入。样本覆盖或游标不一致、发布版本变化使对照失效时暂停该样本，记录已用次数及原因，重新确认可比样本和预算后再继续。按次记录目标及预热根数、行情和九转业务 SQL、绑定日期及读取范围、耗时和回包大小，事务和超时设置单列。生成时间单独记录，会话状态按各次生成时间验算。取消须在原清理预算内释放，重试只执行本页。使用获准的 Prod 只读连接，阶段 5 预算不含新增正式 DG 读取、数据写入或发布。

<a id="index-daily-nine-turn-stage-6-release"></a>

### 13.5 联调、同批发布和旧接口退场

#### 13.5.1 停机前准备与同批切换

1. §13.2 隔离验收通过后，登记候选完整提交、技术指标包实际装载路径及源码或包产物摘要、财富前端 `wealth/dist` 的入口和资源摘要，以及实际 Web 配置和 unit。配置只记录本次相关的环境名、数据源模式和根数上限等非敏感项，确认使用 Prod PostgreSQL 且支持一页 500 根。技术指标包版本号可相同，按装载内容核对。候选提交必须包含 `796f03c95` 的后端，并用该候选构建前端。
2. 发版前登记并准备上一套已验收组合的恢复材料，包含运行中的准确提交、实际技术指标包和依赖、完整财富前端静态产物、Web 环境及 unit 的来源。核对共享工作目录和虚拟环境对其他服务的影响、数据库兼容性和恢复步骤。材料和有效配置可复核后再进入维护窗口，动作及正式读取预算一并取得授权。
3. 按管理员确认的停机、更新、再启动顺序同批切换。复用[发布流程](../release/release-process-v1.md#3-发布动作与服务范围)的安装、检查和构建步骤，在 Web 停止期间获取并核对获准的完整 SHA，安装该提交的后端及技术指标包，切换该提交的财富前端静态产物。使用运行环境完成包导入和配置预检，两端核对齐全后才启动 Web。使用限定在本轮的维护步骤，排除整套脚本里的迁移、seed、unit 同步、其他服务重启和额外数据读取。分支、SHA、执行步骤及状态写入发布记录。Web 启动后的原有服务运行行为按维护窗口授权。
4. 启动后核对活动 Web 进程、工作目录、预期提交和已加载的包、实际服务配置以及日志。检查 `/api/health`、`/api/v1/health` 后，从实际服务拉取网页入口及其引用的静态资源，与候选构建摘要核对。再做下述业务验收。两端版本或任一关键项失败，停止候选验收，按 §13.5.3 恢复。

#### 13.5.2 正式验收和读取预算

生产构建中 [指数页面路由](../../wealth/src/app/routes/WealthRouter.tsx#L72) 只进入普通页。调试页面在 §13.2 的隔离浏览器验收，正式环境只使用现有受保护的调试 API 对照。复用 §13.10.9 的固定日期与留存回包。使用有效会话和获准的只读 GET，记录请求 URL、参数、状态、游标、耗时及回包证据。

| 正式业务读取 | 参数与检查 | 请求数 |
| --- | --- | ---: |
| 上证综指 `000001.SH` 普通页 | 单独装载一次，`tradeDate=2026-11-17`。页面自动读一次顶部 `/major-indices`、一次 `/page-init`、首批及按实际游标的一次续页。 | 4 |
| 深证成指 `399001.SZ` 普通页 | 同样单独装载一次，`tradeDate=2026-11-27`。包含顶部、盘口、首批和续页。 | 4 |
| 深证成指调试 API | 同样的 `tradeDate` 访问一次 `/debug/page-init`。调试首批用返回的 `asOfTradeDate`，续页用调试实际游标，两次 `/debug/kline` 均显式传 `period=day`、500 根。业务字段与普通页同日期回包一致。 | 3 |
| 按需回退后核对 | 恢复版上证普通 `/page-init` 和按其行情日期的一次普通首批 `/kline`。用固定样本和恢复版合同核对。 | 2 |

普通页在首批后只拖到第一续页，检查盘口与首批末根量额、九转图与技术面摘要、上证四轨、同批日期和续页游标。查看技术面及切换九转显示时，新增日线请求为 0，旧 `/index-detail/nine-turn` 全程为 0。权重页、分钟切换、预测和单根测算放在隔离回归，本次正式验收保持在上表的读取范围。顶部 [useTopMarketTickers()](../../wealth/src/pages/index-detail/IndexDetailPageView.tsx#L379) 在每次单独装载页面时发一次请求，按[现有顶部查询](../../src/biz/queries/wealth/market/major_indices/major_indices_query.py#L31)读取当期名单行情，已经计入两行。

正常发布最多 `4 + 4 + 3 = 11` 次业务读取。候选共 6 次日 K，最多返回 3,000 根；预热及历史探测按 §13.10.9 的现行读法。回退后只使用预留的 2 次核对，含回退全程最多 13 次业务读取。每次启动稳定后，现有两个健康地址各发一次，上线和按需回退合计最多 4 次健康探测，每次执行 [`SELECT 1`](../../src/app/api/v1/health.py#L16)，与行情业务请求分开记账。静态资源与系统状态核对不计入业务读取。预算以现有有效会话为前提，验收端按表限制发起地址、次数和参数，在发出前拦住重复请求、自动重放和超预算请求。出现认证失效、意外业务请求、失败、空页或取消，按实际已发请求记账。正式验收无重复补跑、第三页或故障注入额度，停止并保留证据；中断后可核对已完成记录，同一候选只继续尚未发起且仍有效的步骤。已开始而结果不明的请求计入，必要的追加请求和重新发布另行确认。阶段 5 的读取额度已经结束。

#### 13.5.3 回退和阶段 7 交接

1. 故障出现时停止新业务探测，记录当前版本、已完成的发布步骤、失败和已用额度。候选已切入或安装中断已改动运行文件时，停止 Web，使用停机前准备的上一套已验收组合恢复。按登记的准确旧提交及依赖恢复后端源码与实际装载的技术指标包，恢复该提交配套的完整财富前端静态产物；配置和 unit 核对停机前记录，若有本轮获准修改，按恢复清单一并恢复。使用已定位的旧发布材料，现有自动拉取分支的脚本不用于固定旧 SHA 的恢复。
2. 核对旧组合的代码、包、静态产物、配置、unit 和数据库兼容性后启动 Web。先核对运行身份及健康，再执行上表的两次恢复业务读取。用上一版的合同核对盘口和日 K，直接读取网页入口及资源确认来自上一版，避免再装载业务页触发额外行情请求。恢复失败时保留失败状态并停在维护流程，进一步读取或重试单独确认。
3. 前后端同批发布和正式核验均通过，且在用页面和受支持调用方旧请求归零后，阶段 7 再单独发布 §13.3 的物理删除。阶段 6 仍可见旧后端路由。阶段 7 失败时恢复阶段 6 整套已验收组合，按[阶段 7 的验证和预算](#index-daily-nine-turn-stage-7-release)执行。

<a id="index-daily-nine-turn-stage-6-prod-acceptance"></a>

#### 13.5.4 阶段 6 正式发布验收（2026-11-29）

**前后端已同批发布，阶段 6 验收通过。** 管理员完成部署。北京时间 22:07 复核活动 Web 进程，该进程于 22:00 启动，工作目录的完整提交为 `dcb79bad0299a3a11403606328267edb3b27c24e`，工作树无受跟踪文件变更。子进程按 Web 使用的解释器及环境定位技术指标包，62 个 Python／SQL 文件的内容摘要与候选一致。线上财富静态目录的 12 个文件、实际响应的 HTML 入口以及主 JS、CSS 的摘要均与候选构建一致。运行配置为 `prod` 与 PostgreSQL，两个健康地址各请求一次，均返回 HTTP 200 及 `status=ok`。

| 正式验收入口 | 盘口日期／首批截止日 | 原样传入续页的游标 | 返回根数与九转标记 | 业务请求数 |
| --- | --- | --- | --- | ---: |
| 上证综指 `000001.SH` 普通页 | `2026-11-17` | `2024-10-25` | 首批、续页各 500 根，分别有 453 和 439 枚标记 | 4 |
| 深证成指 `399001.SZ` 普通页 | `2026-11-27` | `2024-11-06` | 首批、续页各 500 根，分别有 451 和 446 枚标记 | 4 |
| 深证成指 `399001.SZ` 调试 API | `2026-11-27` | `2024-11-06` | 两批各 500 根，标记和业务字段与普通页一致，诊断字段存在 | 3 |

- **画面和量额。** 两个普通页均用正式网站的生产构建。盘口成交量、成交额与首批末根相同，深证成指为 `238,498,065.26` 手和 `552,898,120.5372` 千元。拖动后在主图看到实际续页，上证 `2024-09-03`、深证成指 `2024-09-13` 的悬浮收盘与回包相符。上证首批及续页都有四轨。技术面日线摘要翻页前后仍分别为「下序 3」「上序 1」。打开技术面及切换九转显示均未增加日线请求。
- **回包和独立复核。** 6 个日 K 回包共 3,000 行次，逐行对照阶段 5 留存回包。日期、量额、四价、游标、九转状态及标记完全一致。计算指标仅有浮点末位差异，最大绝对差约 `1.42×10⁻¹²`，符合阶段 5 已采用的比较精度。首次将指标按完全相同的小数比较，过严断言在第 3 次请求后中断。复核仅有末位差后，本机重放已保存的三份响应恢复浏览器，再完成剩余 8 次正式请求，未重发已成功的请求。
- **读取预算。** 正式业务共 11 次，均为 HTTP 200，包括 2 次顶部行情、3 次盘口、6 次日 K。登录后短暂进入行情总览，验证端在发送前拦住了总览请求，页面因此提示加载失败，未计为正式业务读取。随后以已登录会话进入指定日 K 页面。旧 `/index-detail/nine-turn` 正式请求为 0，健康探测另计 2 次。未回退、未追加重试、未接触正式 DG，也未开始阶段 7。

### 13.6 阶段 5 开工复核（2026-11-29）

以阶段 4 提交和已保存的验收记录为依据，用 CodeGraph 和源码核对普通及调试的算子和成品两条路径、请求会话、预热、状态 DTO 和旧页面消费方式。两条路径均有隔离测试入口，现有代码能承载新回包。发布顺序与方案 §7 一致。阶段 5 已具备开发和隔离验收的开工条件，正式样本覆盖和读取授权留待 §13.4 验收。该次开工复核未执行正式读取。

<a id="index-daily-nine-turn-stage-5-isolated-audit"></a>
### 13.7 阶段 5 隔离验收与独立审计（2026-11-29）

阶段 5 后端已按 §13.1 实现，隔离验收通过。用临时 Parquet 和隔离 PostgreSQL 分别运行基线 `3fed23fba` 与候选，同一组 38 个 HTTP 请求逐项对照。本地 15 组、模拟 Prod 23 组。两版均有 34 组 HTTP 200、2 组预期 HTTP 400、2 组预期 HTTP 500。排除随运行时刻变化的生成时间、会话状态及请求标识后，原字段、已有九转标记、诊断、游标及错误逐项一致。

| LLD 要求 | 实际核验 |
| --- | --- |
| 算子日 K 复用同批行情和预热 | 两端普通和调试均使用实际回包游标续页。本地同批行情及日历读取数与基线一致，上证首批示例两版均读取 4 个临时行情分区、1 次日历。Prod 上证 500 根首批及续页各用一次联合计算，每页 500 根预热，基线与候选的指数日线行情各 2 次 SQL、交易日历各 3 次、指数身份各 1 次，九转成品查询均为 0 次。取紧邻的前 16 根与本页收盘价独立复算，上下计数、标记及完成位逐根一致。隔离夹具中的旧独立接口标记也一致，首批 212 枚，续页 214 枚，同页覆盖各 500 根。两端均核对了休市、短页、空页和应有行情缺失。 [本地验收](../../tests/app/technical_indicators/test_index_daily_kline_integration.py) · [Prod 计算验收](../../tests/app/technical_indicators/test_index_daily_prod_nine_turn.py#L176) · [休市与取消](../../tests/app/technical_indicators/test_index_daily_prod_trend_channel.py) |
| 成品日 K 只按实际日期查九转 | 沪深 300 夹具在两根可见 K 线之间保留一条页外九转记录，SQL 绑定只含本页日期，页外标记未进入回包。上证 501 根及沪深 300 的 3／2,000 根在普通和调试的 6 个非空请求中各执行 1 次九转业务 SELECT，成品空页和超过 2,000 根各为 0 次。原行情及辅助读取数一致，成品仍无日 K 游标。 [选页查询](../../src/biz/queries/wealth/market/index_detail/index_detail_query.py#L249) · [成品验收](../../tests/app/technical_indicators/test_index_daily_prod_nine_turn.py#L207) |
| 状态、失败和恢复 | 覆盖 `READY + []`、`PARTIAL`、`DELAYED`、`EMPTY`。未知公式版本和负计数返回九转合同错误。隔离 PostgreSQL 实际取消超时的语句、主动断开九转附加查询会话，日 K 均返回 HTTP 200，九转状态为 `ERROR`，连接归还后同参重试成功。已有 200 毫秒数据库时限更短时取 200 毫秒。请求只剩 125 毫秒时限为 125 毫秒，随后恢复为 200 毫秒。读数预算用完时跳过九转 SELECT。联合算子在行情读取后注入取消，结果为原日 K 错误，连接与执行名额归还，同参重试成功。 [保存点与超时](../../src/biz/queries/wealth/market/index_detail/index_detail_kline_query_service.py#L212) · [失败验收](../../tests/app/technical_indicators/test_index_daily_prod_nine_turn.py#L249) |
| 回包和现有调用方 | 普通与调试日线两字段必有，OpenAPI 和实际回包一致。缺任一字段的 Prod 日线响应校验失败，周月线使用独立周期声明及原回包。回归包含两端指数周月线、旧独立指数日线九转、指数与股票分钟九转、股票日线。后端回归共 154 项通过。 [OpenAPI 验收](../../tests/app/technical_indicators/test_index_daily_kline_integration.py#L247) · [API 合同 §5.7](../../wealth/docs/pages/index-detail/index-detail-api-contract-v1.md#local-index-daily-kline-api) |

隔离环境单次正常请求的耗时和回包大小记录如下。耗时包含 HTTP 应用处理，单位为毫秒，回包按实际 UTF-8 字节数记录。数值只用于本次代码对照。

| 普通请求 | 基线 → 候选耗时（毫秒） | 基线 → 候选回包（字节） |
| --- | ---: | ---: |
| Prod 上证 500 根首批 | 237.91 → 247.39 | 356,697 → 377,806 |
| Prod 上证 500 根续页 | 140.74 → 148.90 | 356,672 → 377,982 |
| Prod 沪深 300 成品 2,000 根 | 142.91 → 159.87 | 873,386 → 958,276 |
| Prod 上证读取后取消 | 32.65 → 34.39 | 81 → 81 |
| Prod 上证取消后同参重试 | 140.07 → 153.73 | 356,697 → 377,806 |

用 CodeGraph 的 `codegraph_explore`、`codegraph_impact` 和源码复核了普通及调试路由、算子执行入口、成品查询、DTO、旧独立路由和前端首批及续页消费者。页面读取新状态和处理重试的验收归阶段 6。本次隔离验收正式 DG、Prod 读取均为 0 次，随后执行的正式 Prod 只读对照见 §13.8。

<a id="index-daily-nine-turn-stage-5-prod-audit"></a>
### 13.8 阶段 5 正式 Prod 只读对照与独立审计（2026-11-29）

**首轮结果。** 已提交的候选为 `9230ba4de`，基线为 `3fed23fba`。上证完成全部正式对照。沪深 300 的调试和旧九转对照通过，候选普通地址成功，首轮缺旧版普通日 K 首批的有效对照。原预算 17 次已用完，其中 15 次 HTTP 200、1 次 HTTP 500、1 次客户端断开。最终结论见 [§13.9](#index-daily-nine-turn-stage-5-final-audit)。

按 §13.4 在本机分别运行两版实际 HTTP 路由，用现有 Web 配置连接正式 Prod PostgreSQL。正式会话确认只读。业务读取限定于 `core_serving.index_basic`、`core_serving.trade_calendar`、`core_serving.index_daily_serving`、`core_serving.index_factor_pro` 和 `core_serving.index_nineturn_daily`，按指数代码、交易日和本页根数取值。身份鉴权使用隔离账号。§13.4 所列的两指数首批截止日均为 2026-11-17。上证续页沿两版首批实际游标 2024-10-25 请求。

| 日 K 请求 | 实际首末交易日 | 目标＋预热（根） | 业务 SQL（旧 → 新） | HTTP 耗时（旧 → 新，毫秒） | 回包（旧 → 新，字节） |
| --- | --- | ---: | ---: | ---: | ---: |
| 上证普通首批 | 2024-10-28 至 2026-11-17 | 500＋500 | 6 → 6 | 984.283 → 925.121 | 411,051 → 456,014 |
| 上证普通续页 | 2022-09-28 至 2024-10-25 | 500＋500 | 6 → 6 | 431.504 → 354.839 | 409,874 → 453,480 |
| 上证调试首批 | 2024-10-28 至 2026-11-17 | 500＋500 | 6 → 6 | 376.131 → 406.176 | 411,210 → 456,173 |
| 上证调试续页 | 2022-09-28 至 2024-10-25 | 500＋500 | 6 → 6 | 332.487 → 451.539 | 410,033 → 453,639 |
| 沪深 300 调试首批 | 2024-10-28 至 2026-11-17 | 500＋0 | 4 → 5 | 3,991.693 → 407.545 | 275,930 → 322,367 |
| 沪深 300 普通首批 | 候选为 2024-10-28 至 2026-11-17 | 候选 500＋0 | 旧版失败前发出 3 条／候选 5 条 | 6,145.094（失败）／138.500 | 81（错误回包）／322,208 |

上证每个完整请求执行一次联合算子。两版各用 1 条指数身份、3 条日历、2 条指数日线业务 SQL。目标 SQL 返回 500 根，预热 SQL 返回 501 根，其中 1 根用于历史探测，500 根交付预热。首批计算输入从 2022-09-28 开始，续页从 2020-09-07 开始。两版原 SQL 文本、绑定、回包业务字段和游标一致，两页无重叠。每个请求另外有 5 条事务或时限设置语句。生成时间单列，会话状态按各次上海时间和交易日标志独立复算。

沪深 300 候选普通和调试使用相同的实际交易日及 SQL 绑定。原有指数身份、日历、指数日线技术因子成品及日线日期查询各 1 条。新增的 1 条业务 SQL 只绑定该指数和本页 500 个交易日，投影日期、上下计数、公式版本。保存点、局部时限、回滚各 1 条。候选普通和调试的行情、标记及状态一致，调试的原回包逐字段与旧版调试一致。耗时为本次单次观测。

旧独立九转对照共 3 次，都按相应日 K 窗口实际首末交易日和 500 根请求，每次 2 条业务 SQL。三页的旧、新收盘价逐日一致，九转各覆盖 500 根，状态均为 `READY`。上证首批 453 枚标记（18 枚完成），续页 439 枚（13 枚完成）。沪深 300 首批 468 枚（14 枚完成）。旧、新标记逐项一致。上证另从每次已经读到的本机临时行情取目标 500 根与前 16 根，与前第 4 根的收盘价比较，独立复算上下计数、序号和完成位，逐根一致。

上证断开请求在正式目标 SQL 返回 500 根后收到客户端断开。该次发出 4 条业务 SQL，耗时 197.384 毫秒，应用未发送成功回包。自断开至清理完成 18.901 毫秒，低于原 2,000 毫秒预留，借出连接和算子执行名额均归零。同参重试耗时 464.229 毫秒，6 条业务 SQL、500 根预热、456,014 字节回包，与候选普通首批逐项一致。

**首轮缺项。** 第 5 次请求的验收脚本错误地把 6 秒 `statement_timeout` 施加给旧版原行情查询，不符合 §13.1 只约束新增九转查询的口径。该请求在读取 `core_serving.index_factor_pro` 时返回 HTTP 500 / `ID_QUERY_FAILED`，没有可用于对照的回包。后续查询恢复正式连接原有时限，目录检查确认其默认 `statement_timeout` 为 0。独立复核了首轮 17 条台账、5 对有完整基线的日 K、3 组旧九转，以及取消和同参重试，已复核材料一致。管理员随后单独授权补读缺项，结果见 §13.9。

<a id="index-daily-nine-turn-stage-5-final-audit"></a>
### 13.9 阶段 5 正式补读与最终独立审计（2026-11-29）

**阶段 5 通过。** 按管理员授权补读 1 次旧版 `3fed23fba` 的沪深 300 普通日 K 首批。通过现有 Prod PostgreSQL 只读连接请求 `/api/v1/wealth/market/index-detail/kline`，参数为 `tsCode=000300.SH`、`period=day`、`endDate=2026-11-17`、`limit=500`。保留正式连接默认时限。补读 HTTP 200，返回 2024-10-28 至 2026-11-17 的 500 根，耗时 434.671 毫秒，回包 275,770 字节。

与已保存的 `9230ba4de` 候选普通回包逐字段对照。日期、价格、量额、指标、行情状态、分页形状和其余原有业务字段一致。生成时间单列，两次的会话状态分别按生成时间复算通过。旧版使用 4 条业务 SELECT，分别读取指数身份、交易日历、指数日线技术因子成品和日线日期。候选这 4 条 SQL 的文本和绑定逐项一致，另有 1 条按本页 500 个交易日查询九转的业务 SELECT。该页九转状态为 `READY`，468 枚标记（14 枚完成）与旧独立接口逐项一致。

独立审计合并复核了 18 条请求记录、6 对新旧日 K、3 组旧独立九转，以及上证的断开清理和同参重试，满足 §13.4。总计原预算 17 次加授权补读 1 次，其中 16 次 HTTP 200、1 次原脚本错误导致的 HTTP 500、1 次客户端断开。正式 DG 读取、数据写入和发布均为 0，阶段 6 尚未开始。

<a id="prod-index-daily-source-alignment-lld"></a>

### 13.10 阶段 5 补充　主要指数 Prod 日线统一计算

落实[方案 §7.1](technical-indicator-nine-turn-plan-v1.md#prod-index-daily-source-alignment)。以已验收的 `9230ba4de` 候选和 §13.7–13.9 的证据为迁移基线。本轮顺序是**先核实基础行情，再开发和独立验收后端，接着恢复阶段 6，最后由阶段 7 删除旧独立路由**。指数日线可用历史边界、成交量和成交额以核实后的 Prod 基础行情为准。当前 `majorIndices` 配置含 10 个代码，实际支持名单由 `IndexDetailUniverseService.load_universe()` 取得。上证现有四轨随日 K 保留，其他主要指数四轨扩展按[独立方案 §5](technical-indicator-kline-composition-refactor-plan-v1.md#5-后续功能改造主要指数日线趋势通道)。 [主要指数配置](../../src/biz/services/wealth/config/definitions/major_indices.cn_a.v1.json) · [名单入口](../../src/biz/services/wealth/market/index_detail/index_detail_universe.py#L50)

#### 13.10.1 开工前核验基础行情

1. **先复用已核实证据。** 8 月的旧审计在深证成指 `399001.SZ`、创业板指 `399006.SZ` 发现两表量额自 2026-07-06 分叉。11 月更细的独立记录发现深证成指 Prod 普通日线 7 月 6 日已与国证指数官网相符，7 月 2／3 日有已知差异，当前 Prod 记录和更早历史仍须按实际样本核对。11 月 26 日完成的是 DG 最近三年的修复，不能据此判断 Prod 已修。2026-07-06 两表不相等不能直接判基础行情错，必须核对指数公司同代码、同交易日数据。 [8 月生产审计](../../wealth/docs/pages/index-detail/index-detail-m0-production-audit-v1.md#62-量额异常) · [11 月旧值核对及 DG 修复](../datasets/index-volume-normalization-plan-v1.md)
2. **固定读取范围。** 第一条只读 SQL 取名单内各指数在 `core_serving.index_daily_serving` 与 `core_serving.index_factor_pro` 不晚于 `2026-11-27` 的首、末交易日，按指数代码和交易日定位，最多 10 个指数 × 2 表 × 2 个边界记录。第二条按明确的键对照两表日期、四价、昨收、涨跌幅、成交量和成交额。以该日作为首屏近期对照。键为名单内各指数在该截止日的实际最新行情日，加深证成指和创业板指各自的 2026-07-02、07-03、07-06、07-07，以及深证成指 2000-01-04，去重前最多 `10 + 2 × 4 + 1 = 19` 个。使用同一个只读可重复读事务。计划为 2 条业务 SELECT，允许因中断或瞬时错误对其中一条按原参数重试 1 次，合计上限 3 条。已执行的查询含失败和取消都记账。此前阶段的额度已结清，本清单经单独授权后执行。
3. **用独立数据定对错。** 核对上游数据是指数样本汇总，保存日期、源值、原单位和换算结果。Prod 日线回包成交量为手、成交额为千元。若引用国证指数官网的股数和元值，用每手 100 股、每千元 1,000 元换算到同一单位后按字段存储精度比较。两表差异时按已留存的指数公司记录裁决。独立记录缺失时列出缺哪几个键，补取只包含这些键的源证据前单列范围。本步只核对历史覆盖和量额，旧指标列仅在后续回包对照中使用。 [现行字段及单位](../../wealth/docs/pages/index-detail/index-detail-api-contract-v1.md#43-状态与字段规则) · [基础行情模型](../../src/foundation/models/core_serving/index_daily_serving.py#L19)
4. **收口条件。** §13.10.5–13.10.7 保留原始预核验、差异定位和正式量额修复记录。Prod 深市两指数修复已验收。现行起点及开工判定分别见本节下表和 §13.10.4，原来的待修结论属于当时记录。已覆盖的交易日应有行情但缺失时走日 K 原错误。量额实际缺失时按字段合同返回空值和诊断。

<a id="prod-index-daily-history-origins"></a>

##### Prod 盘口和日 K 共用历史起点

按本地 DG 的做法，在日线数据源定义处为指数维护经核实的最早可服务日。该日期是盘口和日 K 可返回的第一天，包含起点当日。首次实施以既有 Prod 日 K 有效范围为基准，加上已核实的基础行情首根四价。深证成指的更早未修量额留在原表，页面从 `2010-01-04` 开始。 [本地指数起点](../../src/foundation/clients/technical_indicator_stock_daily.py#L13) · [本地分区日期过滤](../../src/foundation/clients/local_lake/technical_indicator_price_source.py#L109) · [原 Prod 两表首日](#prod-index-daily-source-preflight-result)

| 指数 | 代码 | Prod 起点 |
| --- | --- | --- |
| 上证综指 | `000001.SH` | 2010-01-04 |
| 上证 50 | `000016.SH` | 2010-01-04 |
| 沪深 300 | `000300.SH` | 2010-01-04 |
| 中证 500 | `000905.SH` | 2010-01-04 |
| 中证 1000 | `000852.SH` | 2010-01-04 |
| 深证成指 | `399001.SZ` | 2010-01-04 |
| 创业板指 | `399006.SZ` | 2010-06-01 |
| 科创 50 | `000688.SH` | 2020-01-02 |
| 北证 50 | `899050.BJ` | 2022-12-19 |
| 中证 A500 | `000510.SH` | 2024-09-23 |

**核对依据。** 在 Prod 同一只读事务执行一条按 10 个代码和指定交易日匹配的 SELECT，投影基础日线和指数日线技术因子表的日期、四价、成交量、成交额。两表各 10 行均有完整四价，逐键一致。除深证成指外，其余 9 个起点成交量一致，成交额差不超过 0.004 千元。深证成指 `2010-01-04` 的基础日线为 `6,709,480.20` 手、`14,199,351.6304` 千元，与留存官网值按存储精度一致，旧技术因子表量额偏大。科创 50 跳过 `2019-12-31` 的基点记录，保留 `2020-01-02` 首根完整 K 线。创业板指和北证 50 取表中经核实的起点，早于原可服务日的基础表记录未纳入。该查询只核对起点行，整段行情仍按 §13.10.3 验收。 [科创 50 基点和量额对照](#prod-index-daily-source-preflight-result) · [Prod 修复读回结果](#prod-shenzhen-index-daily-volume-repair-result)

#### 13.10.2 实现位置与职责

| 位置 | 实现与验收规则 |
| --- | --- |
| [普通路由](../../src/biz/api/wealth/market/index_detail.py#L158) · [调试路由](../../src/biz/api/wealth/market/index_detail_debug.py#L57) · [App 路由装配](../../src/app/api/v1/router.py#L85) | `query_kline_response()` 对所有支持的 `period=day` 接到同一个 `run_index_daily_kline()`，把装配参数从 `run_sse_kline` 改为与职责相符的 `run_daily_kline`。普通及调试日线在进入应用执行和行情读取前校验 `limit=1–500`，省略沿用 300，501、2,000、2,001 根均返回 `ID_REQUEST_INVALID`。统一拒绝 `startDate`。响应声明改用现有带游标的日线模型，保留现有上证四轨模型及周月线模型，更新 OpenAPI 和调试投影。同时更新指数详情 API 合同的量额、选页及失败规则，独立日线九转接口条目留到阶段 7 删除。 |
| [App 算子请求](../../src/app/dependencies/index_daily_technical_indicators.py#L48) · [日线算子清单](../../src/biz/services/wealth/market/index_detail/index_kline_calculations.py#L19) | `CalculationRequest` 维持 `security_type=index`、`period=day`、`adjustment=none`。业务只给取数边界 `end`、`latest_rows`，使用配置名单校验，算子仍负责历史需求。保留 MA 5/10/20/30/60/90/250、BOLL、MACD、KDJ、九转及价格输出，上证随同一次计算返回现有四轨。一次日 K 请求只执行一次联合算子。 |
| [日线数据源能力](../../src/foundation/clients/technical_indicator_stock_daily.py#L45) · [PostgreSQL 选页与预热](../../src/foundation/clients/technical_indicator_postgres.py#L270) · [本地选页](../../src/foundation/clients/local_lake/technical_indicator_price_locator.py#L516) | `daily_adjustment_paths()` 开放经业务名单校验的 Prod 普通指数日线。按本地结构在日线数据源定义处提供 `prod_index_daily_origin(ts_code)`，用上表维护一次，供 PostgreSQL 日线读取器和盘口查询共用。`_describe_recent_daily()` 以该起点和已解析截止日选页，在同一只读快照中按 `(ts_code, trade_date)` 限定查询。实际采用的索引通过执行计划核对。截止日早于起点时无需读取价格，返回合法空页。其他指数的预热与本地一致，最多读至该指数起点；上证保留已验收的起点前价格预热。按交易日历和完成日规则校验实际目标和所需历史日期，应有行情缺失沿用读数错误。游标只可取起点以内、早于本页第一根的实际上一根交易日。短页、合法空页、以及恰好满页且第一根就是起点时，`nextEndDate=null`。上证的起点前预热不计入可显示历史和游标。 |
| [查询服务](../../src/biz/queries/wealth/market/index_detail/index_detail_kline_query_service.py#L72) · [日线组装](../../src/biz/services/wealth/market/index_detail/index_daily_kline_service.py#L94) · [九转组装](../../src/biz/services/wealth/market/index_detail/compose/nine_turn.py) | 两端各自确定行情截止日，由 `prepare_calculated_result()`、`assemble()` 按日组包，逐根校验返回日期和目标行情相同，保留同批量额、诊断、九转和上证四轨。移除 `query_kline()` 的成品日 K 整条退场分支及其私有方法，含 `_load_daily_nine_turn()`、`IndexDetailQuery.load_kline_rows()`、`load_daily_nine_turn_rows()`、成品 MA 缺项探查及专用九转组装 `build_index_daily_nine_turn_from_serving()`。先逐一核对 callers，再移除只被这条分支引用的读取、SQL、DTO 和调试分支。本地保留 `_build_recent_daily_kline()`；旧独立日线九转继续有自己的查询和路由，阶段 7 退场。 |
| [首屏盘口](../../src/biz/queries/wealth/market/index_detail/index_detail_page_query_service.py#L59) · [盘口 SQL](../../src/biz/queries/wealth/market/index_detail/index_detail_query.py#L61) · [周月线日期消费者](../../src/biz/queries/wealth/market/index_detail/index_detail_period_kline_query_service.py#L64) | `load_latest_quote()` 与日线读取器共用 `prod_index_daily_origin(ts_code)`，只在起点至截止日的范围内从基础行情取最新一行，删除对 `IndexFactorPro` 的 JOIN。普通和调试 `page-init` 使用同一行的日期、四价与量额。显式 `tradeDate` 早于起点时，沿用本地的成功空结果，`quote=null`、`asOfTradeDate=null`；有行情但缺个别量额时保留字段空值及原诊断码。周月线省略截止日时只需要原 SQL 算出的基础日线最新日期，使用现有 `load_latest_daily_date()` 保留原日期语义，不套日 K 展示起点。财务估值、权重、成分涨跌沿用原查询。各请求复用自己读取的行情，不为组包重复查目标行情或量额。 |

#### 13.10.3 回包、失败与验收

- **成功和失败。** 保留日 K 现有行情、指标、状态、调试和 `nineTurnMarkers`、`nineTurnDataStatus`，以及 `meta.startDate=null`。指标和标记以本页实际行情为准，九转有计算结果但无 1–9 标记时为 `READY + []`，合法空页为 `EMPTY + []`，迟到或缺项按算子日线真实覆盖和行情状态判定。应有基础行情缺失、字段或日期对不齐、联合算子执行失败沿用日 K `ID_QUERY_FAILED`、取消和超时规则。原来 HTTP 200 随九转 `ERROR` 的原因是已选出行情后再查九转成品表失败，成品查询删除后不再产生该错误路径。页面按 §13.2 重试整次日 K，保留已成功显示的页面和历史数据。
- **隔离对照。** 复用 [Prod 九转测试](../../tests/app/technical_indicators/test_index_daily_prod_nine_turn.py)、[上证四轨测试](../../tests/app/technical_indicators/test_index_daily_prod_trend_channel.py)、[DG 日线及分页测试](../../tests/app/technical_indicators/test_index_daily_kline_integration.py)和[指数详情接口测试](../../tests/web/test_wealth_index_detail_api.py)。隔离 PostgreSQL 用现行各表结构，固定旧版正常样本独立检查原字段、日期和单位；对候选所有名单代码的普通和调试首批、续页验正反例。覆盖只传截止日和根数、省略默认 300、500 根、拒绝 501/2,000/2,001 且零行情读数、拒绝起始日、首尾连续、休市日、满页恰好到头、短历史、空页、缺行情、量额空值、错误代码和取消后同参成功。用刻意不同的旧表值证明不读取旧数据，用目标和必要前置价格独立核算 MA/BOLL/MACD/KDJ 和九转，抽查上证四轨及周月线回归。同输入对齐是计算标准。旧成品不同的值逐字段记录原因，不把旧成品预先当成标准答案。调试与普通除调试信息外返回相同结果，OpenAPI 只有带游标的日线合同。
- **起点回归。** 普通和调试都验证盘口与日 K 同一起点。用起点前存在的早期行情，证明早期记录不会进入回包、生成游标或被普通指数日线用于预热。覆盖起点之前的空盘口和空页、起点当日、已支持区间内缺数、正常续页、末页不足 500 根和末页恰好满页，验证后两类末页游标均为 `null`。验证上证既有起点前价格预热没有改变且不生成更早游标。用已保存的 Prod 日期回放 `399001.SZ` 截至 `2026-11-27` 的 500 根翻页，前 8 页各 500 根，第 9 页从 `2010-01-04` 到 `2010-06-07` 共 104 根，结束翻页。另用 `endDate=2010-06-07`、`limit=104` 验证满页到头。 [本地日 K 边界用例](../../tests/app/technical_indicators/test_index_daily_kline_integration.py#L344) · [本地盘口边界用例](../../tests/web/test_wealth_index_detail_local_daily_sources.py#L110)
- **读取与耗时。** 复用[阶段 5 原记录](#index-daily-nine-turn-stage-5-prod-audit)及[现行算子预算](technical-indicator-read-optimization-low-level-design-v1.md#175-验收基线读数预算和交付条件)。仓库默认含清理总时限 8,000 毫秒，清理预留和执行槽等待上限各 2,000 毫秒，验收记录实际运行配置。分开计本页根数、预热、游标、身份、日历、行情及事务设置 SQL，核对键和执行计划。起点从共享定义取得，无单独查询和重复读取目标行情。每页最多返回 500 根，预热按现有算子规则合并，九转最多需前 16 根、上证四轨预热 500 根。普通／调试日 K 以及首屏盘口对指数日线技术因子表和指数日线九转结果表读取均为零。取消后确认执行槽、只读连接及计算临时资源释放，未发成功回包；中断后只重试原页。
- **候选正式验收。** 隔离通过后另行批准，使用已有 §13.8–13.9 的合格基线作为对照，首批每页 500 根。上证、沪深 300 沿用 `endDate=2026-11-17` 复用原正式基线，其余指数使用 `endDate=2026-11-27`。按本次 10 指数名单，普通首批、按实际游标续页各一次，计 20 次。上海上证、深圳深证成指、北京北证 50 的调试首批及续页计 6 次。深证成指和创业板指以 `tradeDate=2026-11-27` 请求普通、调试首屏各一次，计 4 次。另计 1 次取消及 1 次同参重试，合计候选正式请求上限 `20 + 6 + 4 + 2 = 32`。失败、空页和取消计入。发生超预算、缺可比基线、日期或覆盖无法解释时保留已获证据，本项停在待验收，新增读取单独定范围。该预算不包含开工前核验、阶段 6 正式发布验证、正式 DG 读取或数据写入。

<a id="prod-index-daily-alignment-readiness"></a>

#### 13.10.4 开工审计

**开工前结论为具备开发和隔离验收条件。** 深证成指、创业板指的 Prod 量额修复已逐键验收。用修复清单和留存官网行情回放，按本节起点，截至 `2026-11-27` 两指数分别有 4,104、4,005 个同日键，量额逐日一致。其余起点沿用原可服务范围和已核实的首根行情。各指数的日 K、游标和盘口均按同一首日；代码只使用这份定义，不再从基础表最早物理日期推断。方案 §7.1 和本节一致，早期未修日期不会成为日 K 或盘口目标。

以 CodeGraph `codegraph_explore` 和源码核对了本地起点、分区过滤、预热、游标、普通／调试 HTTP、盘口取数及周月线无截止日消费者。已明确沿用的上证预热和周月线日期语义。开工前补查 Prod 1 条只读 SELECT、10 个起点键，未读正式 DG、未改代码或正式数据。新增候选回归仍按 §13.10.3 实施。后续正式验收另行按原有预算授权，阶段 6 等阶段 5 补充独立验收通过，阶段 7 等阶段 6 同批上线和消费者检查结束。

<a id="prod-index-daily-source-preflight-result"></a>

#### 13.10.5 Prod 只读核验结果（2026-11-29）

**当次结论为暂不能开工。** 通过现有 Prod Web 连接在同一个 `READ ONLY / REPEATABLE READ` 事务执行 §13.10.1 的 2 条 SELECT，未使用第 3 条重试额度。两张白名单表是 `core_serving.index_daily_serving`、`core_serving.index_factor_pro`。首末日期查询返回 10 个指数，用时 303.696 毫秒。按键查询返回 19 个样本，用时 222.707 毫秒，投影代码、交易日、四价、昨收、涨跌幅、成交量和成交额。未读正式 DG 行情，未写数据，未进入阶段 6。 [更新后的开工结论](#prod-index-daily-alignment-readiness)

| 指数 | Prod 基础行情首日 | 指数日线技术因子表首日 |
| --- | --- | --- |
| 上证综指 `000001.SH` | 1991-07-15 | 2010-01-04 |
| 上证 50 `000016.SH` | 2003-12-31 | 2010-01-04 |
| 沪深 300 `000300.SH` | 2002-01-04 | 2010-01-04 |
| 中证 A500 `000510.SH` | 2024-09-23 | 2024-09-23 |
| 科创 50 `000688.SH` | 2020-01-02 | 2019-12-31 |
| 中证 1000 `000852.SH` | 2004-12-31 | 2010-01-04 |
| 中证 500 `000905.SH` | 2004-12-31 | 2010-01-04 |
| 深证成指 `399001.SZ` | 1991-07-15 | 2010-01-04 |
| 创业板指 `399006.SZ` | 2010-05-31 | 2010-06-01 |
| 北证 50 `899050.BJ` | 2022-11-21 | 2022-12-19 |

两表 10 个指数的最新日均为 2026-11-27。该日两表成交量全部相等，成交额最大绝对差为 0.005 千元。全部 19 个样本中，两表同时有记录的 18 个日期键，四价、昨收、涨跌幅在四位小数精度内一致。上表是记录首末日期，覆盖期内连续性及更早记录能否作为完整日 K 尚待核对。科创 50 唯一较晚，本地原验收确认 2019-12-31 只有基点，首根完整 K 线为 2020-01-02。本次 Prod 白名单未投影两表的科创 50 起点行，不能据此认定 Prod 丢了一根可画的 K 线。 [本地历史起点及基点记录](../../wealth/docs/pages/index-detail/index-detail-low-level-design-v1.md#281-现有代码和样本)

| 深证成指交易日 | Prod 基础行情成交量（手） | 官网成交量（手） | Prod 基础行情成交额（千元） | 官网成交额（千元） |
| --- | ---: | ---: | ---: | ---: |
| 2000-01-04 | 7,344,508.1600 | 743,322.86 | 5,235,568.1280 | 1,211,935.54007 |
| 2026-07-02 | 856,626,386 | 368,394,781.23 | 1,873,351,357 | 1,124,131,693.35263 |
| 2026-07-03 | 785,485,480 | 318,409,357.80 | 1,716,880,482 | 1,022,040,583.09437 |
| 2026-07-06 | 313,119,495.9100 | 313,119,495.91 | 978,797,752.8647 | 978,797,752.86466 |
| 2026-07-07 | 278,538,746.7800 | 278,538,746.78 | 827,937,999.3661 | 827,937,999.36613 |

7 月四个样本用 11 月 DG 修复留存的国证指数官网原响应对照，复核文件 SHA-256 并按北京时间取交易日，成交量除以 100，成交额除以 1,000。2000-01-04 复用原方案已核实的官网值。深证成指 7 月 2／3 日两表同时偏离官网，7 月 6／7 日则是基础行情与官网一致、技术因子表量额偏大。创业板指 7 月 2／3 日两表相同，7 月 6／7 日两表量额明显不同，这四日均缺本轮可独立复核的指数公司原值。例：7 月 6 日基础行情为 41,421,818.32 手、346,872,243.118 千元，技术因子表为 216,576,771 手、764,016,395.6 千元。 [深证成指官网证据及修复边界](../datasets/index-volume-normalization-plan-v1.md)

下一步先按原数据修复流程确认并处理深证成指已证实有误的 Prod 日期和影响范围，补齐创业板指四个指定日期的独立量额证据，确认科创 50 的 Prod 有效历史边界，再按 §13.10.1 复核开工。上述核验保留全部已获证据，新增正式查询或写入另行确定范围。

#### 13.10.6 深市量额与科创 50 起点复核（2026-11-29）

**当次结论为先修复数据。** 用现有 Prod 只读连接，在同一事务执行两条业务 SELECT。第一条限 `399001.SZ`、1991-07-15 至 2026-11-27，从 `raw_tushare.index_daily` 和 `core_serving.index_daily_serving` 投影日期、收盘、成交量和成交额。两表各 8,613 根，这三个字段逐日相同。第二条限 `000688.SH` 的 2019-12-31 和 2020-01-02，核对基础日线与指数日线技术因子表，返回 3 行。未写 Prod，未进入阶段 6。 [后续正式修复结果](#prod-shenzhen-index-daily-volume-repair-result)

**深证成指。** 国证指数官网分四段返回 8,641 根，以北京时间交易日对应，股和元分别除以 100 和 1,000，再对照 Prod 四位小数存储精度。两边共有 8,611 根。共有日期中 4,069 日成交量和成交额均明显不同，另有 36 日仅成交额尾差不超过 0.001 千元。官网单边 30 日均为周末且量额均为零，Prod 单边有 1995-02-06、1995-09-01 两日，这些日期留待确认历史口径。 [国证指数深证成指行情](https://www.cnindex.com.cn/module/index-detail.html?act-menu=2&activeName=2&indexCode=399001)

| 日期段 | 量额差异和处理建议 |
| --- | --- |
| 2020-01-02 至 2026-07-03 | 1,574 个共同交易日全部有明显量额差异，收盘全部与官网精确一致。建议首批修复这些键。2026-07-06 之后成交量和成交额在存储精度内一致，保留原值。 |
| 2000-01-04 至 2002-07-26 | 447 个量额差异日，其中 443 日为 2000-01-04 至 2001-11-09 的共同交易日，另有 2001-11-19 至 21 日及 2002-07-26。历史价格精度也有差异，2000-04-20、2000-11-08、2002-07-26 的收盘相差超过 0.01 点，单独查清对应记录。是否纳入本次历史补修由管理员确认。 |
| 1991-07-15 至 1999-12-30 | 1,161 日有官网非零量额但明显不同，另有 887 日官网量额均为零。该段先单列，不能把零写回 Prod 或直接用其首日作为页面起点。 |

**创业板指。** 复用 §13.10.5 的 Prod 值，与本次官网四条日线对照。7 月 2 日、3 日基础日线和技术因子表均有误。7 月 6 日、7 日基础日线与官网在存储精度内一致，技术因子表偏大。该次核验覆盖四日，不能外推整段历史。 [国证指数创业板指四日原值](https://hq.cnindex.com.cn/market/market/getIndexDailyData?indexCode=399006&startDate=2026-07-02&endDate=2026-07-07&frequency=day)

| 交易日 | 官网成交量（手） | 官网成交额（千元） |
| --- | ---: | ---: |
| 2026-07-02 | 51,499,405.80 | 424,667,203.11141 |
| 2026-07-03 | 45,017,606.27 | 370,243,740.67320 |
| 2026-07-06 | 41,421,818.32 | 346,872,243.11803 |
| 2026-07-07 | 35,509,095.75 | 288,763,420.05795 |

**科创 50。** Prod 的 2019-12-31 只在技术因子表有行，收盘为基点 1,000，开、高、低、昨收和涨跌为空，成交量和成交额有值。它没有完整 K 线。2020-01-02 两表都有完整四价，基础日线可用起点就是这天。 [本地起点核验](../../wealth/docs/pages/index-detail/index-detail-low-level-design-v1.md#281-现有代码和样本)

**修复建议与待确认。** 建议按指数代码和逐日清单，只修 `raw_tushare.index_daily` 和 `core_serving.index_daily_serving` 的 `vol/amount`。冻结官网证据和旧值，按可核对的小批事务同时更新两层并读回。保留原始报文、价格和其他字段，重跑已完成批次应无变更。检查历史同步重导是否会覆盖修复结果。旧指数日线技术因子表不作为本次写入目标，也不作为源。管理员需确认深证成指首批修复区间、早期历史是否纳入页面支持及补修范围，以及创业板指是否一并按现有页面可达历史核对再修。确认后另写数据修复方案与 LLD，再按授权实施。 [普通日线入库路径](../../src/foundation/ingestion/writer.py#L1587)

<a id="prod-shenzhen-index-daily-volume-repair-lld"></a>

#### 13.10.7 Prod 深市两指数日线量额修复 LLD（2026-11-29）

管理员批准深证成指只修 `399001.SZ` 的 1,574 个已确认键，更早两批排除。创业板指 `399006.SZ` 按现有页面可达历史核对并修确认差异，核对窗口为 2010-06-01 至 2026-11-27。以当前 [数据修复方案 §6](../datasets/index-volume-normalization-plan-v1.md#prod-shenzhen-index-daily-volume-repair)为准。深证成指复用 §13.10.6 的源证据。创业板指分日期段取得官网日线，同一 Prod 只读查询按唯一键投影两层日期、收盘和量额。官网日期重叠、缺失、两层不同或收盘冲突单独核实。四个已核交易日作为正反对照。确认源、列精度、主键、合理范围后，冻结待修清单摘要，记录两指数实际更新行数。

| 环节 | 执行与验收条件 |
| --- | --- |
| 连接和写入边界 | 使用现有 Prod Web PostgreSQL 连接，写前只读核对目标库、角色更新权限、两表列类型、约束和更新触发器。正式更新限 `raw_tushare.index_daily`、`core_serving.index_daily_serving` 的 `vol`、`amount`。两表按 `(ts_code, trade_date)` 匹配，业务代码、数据集定义、其他数据和部署保持原状。按清单更新原始表数值时原始报文及来源字段保持，官网回执与原值单独保留。 |
| 批次和事务 | 用现有 PostgreSQL 客户端一次性维护。每个自然月一个独立提交单元，每层最多 `2 个指数 × 31 个日期 = 62 行`，进程每次只对一个月做事务读写。事务内按固定表顺序锁定两层目标键，核对原收盘、旧量额与非量额字段摘要，按精确键更新并读回。同月两层同时提交，发现缺行、第三方改值或非量额变化时回滚本月并停止。每批事务有时限和锁等待时限，沿用现有日线核对的 8 秒总请求时限和 2 秒清理预留作为有界维护上限。 |
| 故障、重跑和恢复 | 在仓库外权限受限的任务目录保存官网原始响应、冻结清单和旧值，写前刷新文件到磁盘。每月提交后记录键数、原值/目标摘要和完成时间。中断后按数据库读回判定，已全是目标值的月份记为已完成，全部旧值可继续，混合值或其他变化先停止复核。同一月未提交则两层一起回滚。出现需撤销的业务问题，以冻结的旧值按同样精确键和事务做核准恢复。恢复前校验当前值仍是本次目标。正常历史同步会按同键重写两表，历史重导前需重新核对供方量额，维护期间由锁和旧值校验防止并发覆盖。 |
| 试点和验收 | 先用隔离 PostgreSQL 的实际两表合同及真实已核样本验证事务回滚、重跑、缺行/第三方改值拦截、非量额摘要和对照键。正式首批选冻结清单的 2026 年 7 月，既有两指数应修日期，又能确认 7 月 6、7 日的正确值保持，再按各月推进。最后独立读取两层所有冻结键及对照日期，校验正确值、价格、其他字段和批次台账。预算为 1 次创业板指范围预读、1 次执行前只读清单快照、每月 1 次状态校验后提交并读回、1 次全清单键终验；取消后只复核中断月份，未获准的全表读取及额外维护不进入本次。 |

规模在冻结后可静态确定。进度以月份、已提交键数和总键数输出，取消时停止领取新月份。正式任务采用一次性维护，不启动常驻服务。正式运行前记录隔离测得的单月开销、月份计数和恢复预留，发现超过当前预算时在月边界停下。正式验收通过后只更新数据修复记录，阶段 6 仍暂停。

**候选范围已核实。** 创业板指官网与 Prod 两层均有 4,005 个对应交易日，确认 1,574 日量额有误，日期同深证成指，均为 2020-01-02 至 2026-07-03。两指数共 3,148 个键、两层共 6,296 行，按自然月分为 79 批。只读预核验由两条 SELECT 组成，分别检查两表主键、字段精度、触发器和权限，以及投影创业板指两层 8,010 条行情。旧值、目标值和字段摘要写前与核对证据绑定。试点为 2026 年 7 月共 6 个键。终验对照包含两指数 7 月 6／7 日及 11 月 27 日、深证成指被排除的旧日期和上证综指样本。若发生中断，预算内只重新检查需要确认状态的批次，验收仍按冻结的完整清单执行。

**生产写入前确认。** 隔离 PostgreSQL 按两表实际模型及 7 月真实样本验证 6 个修复键和 4 个对照键，两表一起回滚、旧值漂移拦截、已修识别及非目标字段检查通过。隔离试点事务约 1 毫秒。正式批次最大 46 个日期键，79 批内包含试点。试点提交后用独立只读连接核对试点 6 键及 4 个对照键，才运行其余月份，重读试点时确认已完成。所有批次结束后按完整 3,148 键和 8 个对照键再独立终验。在事务超时内按月完成或回滚，终验及中断恢复继续使用当前清单。清单及双层原值摘要为 `ef4a3dcbd0a645b95ed031495edc039b253bc310c0c82654fce85c2b2b6c4940`，源码只读取已有库模型，正式维护程序和恢复输入在任务受限目录。

<a id="prod-shenzhen-index-daily-volume-repair-result"></a>

**2026-11-29｜正式修复及终验通过。** 正式试点提交 6 个键，另外 4 个对照键读回未变。后续检查确认试点无须重写，其余 78 批全部提交。台账与冻结清单逐月一致，79 批共覆盖 3,148 个指数日期键，更新 `raw_tushare.index_daily` 与 `core_serving.index_daily_serving` 各 3,148 行。累计批次耗时 12.477 秒，最长单批 0.721 秒。独立只读事务逐键验证两表目标量额与官网冻结值一致，所有非量额字段摘要保持，8 个对照键保持。检查的被排除历史日期为 2019-12-31。未执行阶段 5 后端开发、阶段 6、DG 或旧技术因子修复。用于恢复的原值、清单和台账留在 `/private/tmp/gs-prod-index-volume-repair.7wvPn6` 权限受限目录。

<a id="prod-index-daily-alignment-isolated-audit"></a>

#### 13.10.8 阶段 5 补充实施及独立隔离验收（2026-11-29）

**后端开发和隔离验收通过。** 先提交设计基线 `daa2ae542`，再开发。隔离 PostgreSQL 使用现行表模型，本地 DG 回归使用临时行情文件，留存正式样本只从本机证据读取。隔离验收新增正式 Prod 和 DG 读取均为 0。正式只读对照另见 [§13.10.9](#prod-index-daily-alignment-formal-audit)。

| LLD 要求 | 独立核对结果 |
| --- | --- |
| 同一起点和到头规则 | 源代码的 10 个 Prod 起点与 §13.10.1、业务配置名单逐项一致。普通和调试均验证深证成指起点当天的盘口日期、收盘及量额与日 K 对应，起点前返回空盘口、空页，且不读基础日线。恰好 500 根到头、7 根短页及空页，游标均为 null。各指数均有起点前的隔离行情，其他指数的预热设下界，上证保留起点前价格预热，该记录不生成游标。 [共享起点](../../src/foundation/clients/technical_indicator_stock_daily.py#L45) · [满页、盘口与上证预热测试](../../tests/app/technical_indicators/test_index_daily_prod_nine_turn.py#L281) |
| 全部指数分页和回包 | 10 个指数的普通和调试首批、续页共 40 个请求。日期连续、无重叠，业务回包一致，游标全部通过独立日期序列核对。普通和调试日 K 的 OpenAPI 都要求带游标的形状。省略 limit 取 300，分别拒绝 501、2,000、2,001 根和 `startDate`，读取前返回 HTTP 400。 [分页对照](../../tests/app/technical_indicators/test_index_daily_prod_nine_turn.py#L226) · [参数与 OpenAPI](../../tests/app/technical_indicators/test_index_daily_prod_nine_turn.py#L328) |
| 指标、量额与旧分支退场 | `run_index_daily_kline()` 的时间输入只有 `end` 和 `latest_rows`，每个非空页执行一次联合算子。隔离夹具采用独立 MA/BOLL/MACD/KDJ 和九转公式验算，并放入不同的旧表值。日 K 和盘口的指数日线技术因子表、指数日线九转结果表查询均为 0。用原阶段 5 留存上证两页作为目标及前置历史，隔离重放首批的 500 根，四价、量额、指标、四轨、453 枚九转标记、状态和游标逐项与留存回包一致。旧独立日线九转路由的回归通过。 [公共执行入口](../../src/app/dependencies/index_daily_technical_indicators.py#L24) · [同批组装](../../src/biz/services/wealth/market/index_detail/index_daily_kline_service.py#L94) |
| 深证成指留存日期回放 | 截至 `2026-11-27` 的留存基础日线，起点以内 4,104 个交易日无重复。以 500 根翻页，前 8 页各 500 根，末页 104 根，范围 `2010-01-04` 至 `2010-06-07`。用 `endDate=2010-06-07`、`limit=104` 回放同批日期，正好满页并结束翻页。旧异常日 `2002-07-26` 在留存数据中存在，始终在业务可见起点之外。 |
| 读取、失败和取消 | 深证成指隔离首批单次 694.437 毫秒，配置为总时限 8,000 毫秒、执行槽等待及清理预留各 2,000 毫秒。6 条业务 SQL 分别是 1 条身份、3 条日历、2 条基础行情，另有 5 条事务或时限设置。目标 SQL 返回 500 根，前置 SQL 返回 501 根，含 500 根预热和 1 根历史探测。游标复用已有日期及前置结果，起点和盘口均无额外查源。盘口只执行 1 条基础行情 SQL。隔离 `EXPLAIN ANALYZE` 目标查询使用交易日索引并按代码过滤，预热和盘口使用 `(ts_code, trade_date)` 主键索引，盘口返回 1 根。反向验证了缺目标行情或预热缺根为整页错误、量额单字段为空仍返回 K 线、非法指数代码、取消后释放连接和执行槽，以及同参重试回包一致。响应生命周期回归覆盖取消后没有成功回包及计算资源回收。 [SQL](../../src/foundation/clients/technical_indicator_postgres.py#L270) · [缺数、取消和重试](../../tests/app/technical_indicators/test_index_daily_prod_nine_turn.py#L347) |
| 既有链路回归 | 仓库定向回归 135 项通过，包含本地 DG 日线、上证四轨、周月线、Prod 股票日线、独立日线九转和依赖规则。两项独立隔离核验另行通过，分别核对实际 SQL 与执行计划、留存上证行情回放。周月线省略截止日仍取基础日线最新日期，继续沿用原有交易日校验。 |

独立审计使用 CodeGraph `codegraph_explore` 和源码逐项核对普通／调试路由、日线数据源、盘口、旧独立查询及周月线消费者。候选代码和隔离验收记录已提交 `796f03c95`。

<a id="prod-index-daily-alignment-formal-audit"></a>

#### 13.10.9 阶段 5 补充正式 Prod 只读验收及独立审计（2026-11-29）

**通过。** 本机运行已提交版本 `796f03c95` 的普通及调试 HTTP 路由，用现有 Prod Web PostgreSQL 连接并确认 `transaction_read_only=on`。鉴权使用隔离账号。32 次请求包含 20 次普通日 K、6 次调试日 K、4 次盘口，以及 1 次取消和 1 次同参重试。31 次返回 HTTP 200，主动取消计入预算。独立审计用本地留存回执复算，追加正式请求为 0。DG 正式读取、数据库写入和部署均为 0。阶段 6 保持暂停。

**首批、续页及历史边界。** 10 个指数都已按真实游标取到续页，日期升序、按交易日历连续且跨页无重复。上证、深证成指和北证 50 的普通及调试回包逐项一致，诊断和每次请求生成的时间单独核对。共复算 12,938 根回包中的价格、MA、BOLL、MACD、KDJ、九转和上证四轨，统计含调试请求与重试，算子与独立公式一致。

| 正式样本 | 首批与续页 | 可服务起点及游标 |
| --- | --- | --- |
| 上证及沪深 300 | 首批 2024-10-28 至 2026-11-17，续页 2022-09-28 至 2024-10-25，各 500 根 | 续页游标 2022-09-27 |
| 上证 50、中证 500、中证 1000、深证成指、创业板指及科创 50 | 首批 2024-11-07 至 2026-11-27，续页 2022-10-17 至 2024-11-06，各 500 根 | 续页游标 2022-10-14 |
| 北证 50 | 首批 500 根，续页 2022-12-19 至 2024-11-06 共 455 根 | 第一根与留存起点行的四价、量额一致，游标为 null |
| 中证 A500 | 首批 500 根，续页 2024-09-23 至 2024-11-06 共 28 根 | 第一根与留存起点行的四价、量额一致，游标为 null |

深证成指实际首批和续页同留存的 4,104 个有效交易日对应。继续回放到第九页，末页为 2010-01-04 至 2010-06-07 的 104 根。按 104 根请求同一末页，恰好满页时结束翻页。此项复用 §13.10.8 的隔离边界验证及留存日期，未对正式接口另发深证成指末页请求。2002-07-26 在留存基础表中存在，位于盘口和日 K 共用起点之外。

**盘口量额。** 2026-11-27 普通和调试盘口与同日首批日 K 的日期、四价、昨收、涨跌、成交量和成交额一致。按成交量为手、成交额为千元换算到四位小数后，与留存的国证指数官网值一致。两个指数的正式普通首批和续页各覆盖 1,000 个交易日，所有收盘价与量额逐日对照官网通过。

| 指数 | 成交量（手） | 成交额（千元） |
| --- | ---: | ---: |
| 深证成指 `399001.SZ` | 238,498,065.2600 | 552,898,120.5372 |
| 创业板指 `399006.SZ` | 44,136,822.4700 | 249,096,210.7922 |

**差异对照。** 上证普通和调试的首批、续页，除每次请求生成的时间外，与 §13.8 的候选业务回包一致。沪深 300 普通首批日期、四价、昨收、涨跌、振幅、成交量和 468 枚九转标记一致。成交额有 454 日存在尾差，最大 0.05 千元，现值以基础行情回包。重算的 BOLL 与 MACD 四舍五入到三位小数、KDJ 四舍五入到五位小数后，都与旧成品一致。MA 最大差约 0.000005 点。该结果从保存的原成品回包和本轮实际基础行情回包逐字段核对。

**读取与取消。** 190 条业务 SELECT 包含 31 个成功请求各 6 条和取消请求 4 条。日 K 每个成功页是 1 条身份、3 条日历、2 条基础行情，另观测到 5 条事务设置 SQL。盘口每次 6 条，分别用于身份、日历、基础行情、每日指标、权重日期、成分汇总。成分汇总按指数及权重批次连接证券身份、同日股票涨跌和停牌记录。目标 SQL 绑定实际指数与本页交易日，预热 SQL 最多 501 根，500 根用于计算，额外一根用于判断是否读到实际起点。盘口的基础行情 SQL 按指数和起止范围限 1 根。正式对照核验 SQL 与绑定，查询执行计划复用 §13.10.8 的隔离实测。指数日线技术因子表和指数日线九转结果表各为零查询。

实际配置总时限 8,000 毫秒，等待和清理预留各 2,000 毫秒。最长成功请求 1,515.871 毫秒。取消在上证目标读取返回 500 根后触发，耗时 299.097 毫秒，断开后 24.081 毫秒完成清理。连接与执行槽均归零，算子未报告清理异常。应用在断开后记录了 500 响应开始事件，未发送成功回包。同参重试耗时 370.624 毫秒，SQL、行情与业务回包和初次请求一致。

本次逐请求台账、回包、绑定和独立复算摘要保存在权限受限目录 `/private/tmp/gs-index-stage5-prod-final.IbFsrV`。正式运行服务和页面验收属于后续阶段。
