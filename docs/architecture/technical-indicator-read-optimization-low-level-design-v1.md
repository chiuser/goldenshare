# 技术指标算子库读取优化 LLD v1

Prod 股票日线取数以[§18 的上市日边界](#prod-stock-listing-date)补充 §16。2026-12-20，田野详情页的日 K 和资金统计已[通过生产验收](#prod-stock-listing-acceptance)。此前各阶段记录保留为当时的验收证据。

**2026-11-23｜原轮交付完成。** 本文落实[读取优化方案](technical-indicator-read-optimization-plan-v1.md)。原设计使用 `dev-interface` 的 `52d0bc207`。阶段 1 至 4 的提交与复核证据见[本地交付记录](#local-read-optimization-closeout)，阶段 5 见 [Prod 只读评估](#prod-read-optimization-evaluation)。

**2026-11-28｜后续修改设计。** §1–13 记录原轮设计及结果。本轮按[方案七阶段](technical-indicator-read-optimization-plan-v1.md#remove-calculation-request-start)推进，[普通分钟页大小 §14](#minute-page-limit-lld)和[本地起始日 §15](#local-start-cleanup-lld)已交付。[Prod 选页迁移 §16](#prod-recent-kline-lld)的候选实现已通过隔离验收和 Prod 只读独立审计，见 [§16.4](#prod-kline-stage3-audit)。后续顺序见[公共请求退场 §17](#remove-calculation-start-lld)及[九转随日 K 回包、页面切换和旧接口退场](technical-indicator-nine-turn-low-level-design-v1.md#index-daily-nine-turn-retirement-lld)。

## 1. 交付边界

本期在 DG 依次实现股票日线、指数日线、指数周月线和指数 5 分钟算子读取优化。股票周月线继续由[原专项](technical-indicator-stock-period-plan-v1.md)处理。指数首屏的 `/page-init` 继续读最新一根日 K，提供盘口并按同一日期取估值、换手率及成分股统计。首批 `/kline` 仍包含这根日 K。优化的是一次日 K 请求内的重复选页和读取。

本地继续读取 DG。已有指标定义、股票前复权基准、预热精度、九转计数与显示、接口 URL、入参及回包字段沿用现行合同。指数 5 分钟仅改算子库，详情分钟接口和九转结果表归各自专项。Prod 使用既有读数路径，最终阶段仅做只读评估。现有数据、配置、Dagster 任务及页面渲染均由原入口维护。

## 2. 计算指令与读数结果

### 2.1 指令与解析

在 [contracts.py](../../packages/technical_indicators/src/goldenshare_technical_indicators/contracts.py#L48) 给 `CalculationRequest` 增加按根数取数的方式。

~~~python
@dataclass(frozen=True, slots=True, kw_only=True)
class CalculationRequest:
    security_type: SecurityType
    ts_code: str
    period: Period
    adjustment: Adjustment
    end: datetime
    calculations: Sequence[Mapping[str, object]]
    start: datetime | None = None
    latest_rows: int | None = None

    def __post_init__(self) -> None:
        # 校验两种范围，保留现有标的、指标参数和时区检查。
        ...
~~~

- `latest_rows=None` 时继续要求 `start`，按含首尾的起止范围计算。区间内根数超过现有上限时按原规则报错。`calculate(..., output_rows=...)` 继续表示现有的上限配置，与新方式的目标根数各自校验。
- 提供 `latest_rows` 时必须是大于零的整数，布尔值拒绝。`end` 是包含的截止时间。`start` 可作为目标最早允许日期，预热可向其之前读取。日线与周月线转为上海日期，分钟线保留带时区的时间。校验起始不得晚于截止。目标历史不足时交付实际根数。
- [CalculationRequestParser.parse](../../packages/technical_indicators/src/goldenshare_technical_indicators/request_parser.py#L23) 在 I/O 前检查请求根数不超过环境已配置的上限，解析并校验已启用的数据集。若调用还选择了更低的 `output_rows`，在 `TechnicalIndicatorService` 确定有效上限后再次对照两项值，此时还未进入读取。随阶段启用 DG 股票日线、指数日线、指数周月线的按根数读取。指数 5 分钟本轮保留现有区间调用方式。其它来源继续使用各自已有范围合同。超过上限沿用现有错误分类和业务 HTTP 映射。
- `_build_read_requirement()` 将新字段传给 [ReadRequirement](../../packages/technical_indicators/src/goldenshare_technical_indicators/sources/contracts.py#L93)。保留 `output_limit(config)` 为绝对上限，`latest_rows` 为本次想要的根数。将 `RequestedRange.start` 改为可空，仅新增指令方式允许为空。`CalculationResult.range.actual_start/actual_end` 记录真实返回边界。
- [calculation/engine.py](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/engine.py#L104) 原样计算复合指标的历史需求。不同算子的预热不相加，复用既有 `HistoryRequirement` 和 `preceding_limit()`。业务的 500 根和内核的预热行数分别处理。

### 2.2 本次行情如何交给业务

以下内部结果定义在 `sources/contracts.py`。这些字段供应用装配和业务使用，HTTP 继续通过现有 DTO 输出。阶段 1 实现股票日线用到的目标行情字段与续页日期，阶段 2 增加指数日线的日历记录，阶段 3 增加指数周月线的最早周期和最新实际截止日。股票已有的 `PeriodBarMetadata` 继续由原专项使用。

~~~python
@dataclass(frozen=True, slots=True)
class TargetBarFacts:
    position: date                 # 日线为交易日，周月线为自然周期起始日
    trade_date: date               # 来源记录的实际截止日
    pre_close: float | None
    change_amount: float | None
    pct_chg: float | None

@dataclass(frozen=True, slots=True)
class CalendarDayFacts:
    trade_date: date
    is_open: bool
    pretrade_date: date | None

@dataclass(frozen=True, slots=True)
class SourceReadFacts:
    target_bars: tuple[TargetBarFacts, ...] = ()
    previous_target_date: date | None = None   # 比首根更早、且符合目标下界的实际行情日
    first_available_period: date | None = None # 指数周月线最早成品的周期起始日
    latest_available_date: date | None = None  # 指数周月线最新成品的实际截止日
    calendar_days: tuple[CalendarDayFacts, ...] = ()

@dataclass(frozen=True, slots=True)
class CalculationWithSource:
    result: CalculationResult | None      # 内部选页为合法空页时为 None
    selection: PriceReadSelection
    source_facts: SourceReadFacts
~~~

- 在 `SourceDescription` 挂可选 `source_facts`。`ReadRequirement` 增加内部选项 `include_source_facts: bool`，由应用装配调用时传入，默认关闭。读取器将价格 Arrow 批次和事实字段分开保存，`source_projection` 仍只列标准行情所需原始列。换手率和量比仍由股票详情业务查询。
- 在 [TechnicalIndicatorService](../../packages/technical_indicators/src/goldenshare_technical_indicators/service.py#L78) 新增 `calculate_with_source(request: CalculationRequest) -> CalculationWithSource`。复用同一解析、执行、取消和清理流程。仅这条内部选页入口能接收成功读取后的零目标结果。`PriceInputSession.prepare()` 在零目标时跳过行情流和复权因子读取，由调用方按各接口合同区分合法空页与应有行情缺失。文件缺失导致的读取错误、无效结果和算法错误原样传播。原 `calculate()` 的无目标异常和原结果结构继续适用。
- [PriceInputSession](../../packages/technical_indicators/src/goldenshare_technical_indicators/sources/session.py#L49) 继续检查交付根数、顺序、首尾、价格及因子合同。业务展示字段的时间序列必须和 `result.times` 逐根相同。`/kline` 调用现有 `price` 算子取得四价、股、元，辅助字段按数据源原口径返回。保留原调试字段。
- `SourceReadContext` 仅在本请求存放待交付的行情和标记。`LakeTechnicalIndicatorPriceSource.open()` 对已保留输入的链路用内存中的批次创建记录流。复用 [_LakePriceStream](../../src/foundation/clients/local_lake/technical_indicator_price_source.py#L363) 的批次交付和清理，不再次打开所选行情文件。业务返回前释放候选、预热和行情批次，结果只保留目标值及必要事实。

## 3. 阶段 1　DG 日线按根数读取与股票详情

### 3.1 文件、字段与执行步骤

`dataset_locations.stock_daily.dg` 指向 `silver/quote/stock_daily/trade_date={trade_date}/part-000.parquet`。阶段 2 的 `index_daily.dg` 指向 `silver/index_daily/trade_date={trade_date}/part-000.parquet`。两者日线日期均为 `DATE`。股票每日指标的 `trade_date` 为 `YYYYMMDD` 文本，只在业务匹配时转换。文件来源由 [datasets.py](../../packages/technical_indicators/src/goldenshare_technical_indicators/configuration/datasets.py#L17) 确定。

2026-11-20 的 DG 股票不复权日线样本确认，昨收 `pre_close`、涨跌额 `change_amount`、涨跌幅 `pct_chg` 均为 `DOUBLE`。按发布字段直接查询，随目标行情交付给业务组装盘口。

- [`LakePriceLocator._select_recent_daily()`](../../src/foundation/clients/local_lake/technical_indicator_price_locator.py#L516) 复用 `_dated_partitions()`、`_safe_path()` 和既有行情字段。以截止日过滤路径，再用目标下界确定选页最早分区。用已有 `batch_rows` 作为单次候选文件数上限，用仍缺的目标和预热所需根数限制每批规模。日线每日每标的最多一根，取所缺行数个候选分区。没有该股记录的分区直接跳过，继续取更早路径，每个候选文件只进入一批查询。
- 候选路径的选择只处理目录日期和文件位置。用 `SourceReadContext.record_file()` 登记候选文件和大小，复用文件数上限。非空批次把路径直接交给当前请求的 DuckDB 连接，沿用现有输入根数、内存和时限。按行组读取的现有路径继续使用原行组限制。
- 读取目标和预热采用同一倒序遍历，先确定目标，再由 `preceding_limit()` 计算可用预热容量。确认续页位置时，优先复用预热读到的第一根实际行情。`start` 只限制目标和游标，向其之前找到的记录用于预热。若需确认历史起点且已达输入上限，允许查一条更早的记录，存在额外历史则按既有资源错误退出。若无需预热但仍有符合目标下界的较早分区，最多取一根实际行情确定游标。
- 最终把预热和目标合并为升序，构造 `PriceReadSelection`（`target_start/target_end/read_start/read_end`、目标根数、预热根数、是否到源起点）。只有被交付的目标和预热计入 `source_rows`；额外空间、候选文件和 SQL 工作量另记。算指标时从第 `preceding_rows + 1` 根起输出结果。

读取器按以下步骤组织，不新增单独查日期的入口。

~~~python
def _select_recent_daily(
    self, paths: tuple[Path, ...], *, price_projection: tuple[str, ...],
) -> SourceDescription:
    # paths 已按截止日裁切，输入保持日期升序，由本方法从尾部获取批次。
    target_rows = []
    history_rows = []
    previous_target_date = None
    # 每次查询只取尚未读过的候选，DuckDB 按交易日倒序返回实际行情。
    # 先在 start 及之后的候选分区查找目标行情。
    # 目标满额或目标分区用完后，从剩余分区继续读取预热。
    # 首个更早的实际行情日若仍在 start 范围内，可用作 previous_target_date。
    # 达到既有预热要求及游标判断条件，或到源起点后停止。
    # 只用最终保留的目标和预热构造 PriceReadSelection 及标准行情。
    ...
~~~

### 3.2 DG 日线批量 SQL

放在 DG 行情适配层，路径列表、证券代码、批次行数绑定为参数。下列完整投影用于详情请求的目标行情。普通计算和预热使用 `daily_price_projection()` 构造白名单投影，附加字段只随目标行情读取。候选路径按目录日期选定，包含截止日。直接采用 DG 发布的字段和每标的每交易日一条记录的约定，去掉额外的逐文件表头、分区日期和重复行检查。

~~~sql
-- lld: dg-daily-batch
SELECT trade_date, open, high, low, close, vol, amount,
       pre_close, change_amount, pct_chg
FROM read_parquet(?, hive_partitioning=false)
WHERE ts_code = ?
ORDER BY trade_date DESC
LIMIT ?
~~~

拿到本批结果后，按 §3.1 划分目标与预热，再交给现有输入会话。实际查询失败沿用现有读取错误处理。候选批上限以 §7 的基线和内存条件验收，标的筛选在 DuckDB 内完成。

### 3.3 股票业务接线

- [StockDailyKlineAppBackend.work](../../src/app/dependencies/stock_daily_technical_indicators.py#L181) 的 DG 分支通过 [StockDailyKlineService.prepare_recent](../../src/biz/services/wealth/market/stock_detail/stock_daily_kline_service.py#L58) 解析证券身份及请求上下文，再构造带 `latest_rows=request.limit` 的计算指令。分页首屏与续页使用股票上市日作为目标下界，显式普通区间使用请求下界。Prod 业务装配沿用原先选页后按起止日期计算的方式。
- `stock_daily_calculations()` 原样选择现有指标和 `price`。保持本地首屏及续页请求九转，普通区间沿用既有形状。将 `source_facts.target_bars` 与结果日期对齐后，由业务按这些日期查询 `stock_daily_basic` 的 `turnover_rate`、`volume_ratio`，沿用现有 `daily_rows()`。每日指标文件缺少当日记录时按旧规则留空。本阶段沿用这条独立查询，传入实际日期即可。
- [LakeTechnicalIndicatorPriceSource.expected_positions](../../src/foundation/clients/local_lake/technical_indicator_price_source.py#L272) 对 DG 股票日线直接使用本次已选日期序列，停止重建应有日期及逐日读取 `stock_suspend_daily`。字段无效、行情文件不能读取、因子缺失等错误继续沿用现行处理。交易日历和上市日仍供现有业务 `pageContext`、上市起点使用。历史漏数交给 [DG 覆盖检查](../../lake_console/orchestrator/src/orchestrator/defs/checks/stock_daily_checks.py#L1135)。
- `prepare_basis()` 和 `prepare_factors()` 保持原逻辑，仍以当前来源上该股票最新可用因子为前复权基准。候选日线截止点只限报价，不能误用为因子基准截止日。实际需要的目标和预热日期用既有因子选择；同一批 OHLC 的复权结果供全部指标共用。
- [StockDailyKlineService.assemble](../../src/biz/services/wealth/market/stock_detail/stock_daily_kline_service.py#L102) 继续用同批 `price`、指标及辅助事实组装。单位按既有 DTO 转回手、千元。`expectedTradeDate` 用请求截止，`observedTradeDate` 用末根实际日期。`quote` 只在首屏按末根组装，首屏空页为 `null`。业务用 `previous_target_date` 生成 `nextEndDate`。`/page-init` 继续先给页面日期和证券身份。

## 4. 阶段 2　本地指数日线

下述 `calculate(end, start, limit)` 保留为 2026-11-23 交付记录。现行参数修正见[本地指数日线只传截止日和根数](#local-index-daily-end-and-count)。

1. [run_index_daily_kline](../../src/app/dependencies/index_daily_technical_indicators.py#L29) 的 DG 分支提供 `calculate(end, start, limit)` 回调，让业务直接传标的和范围。保持 `dg_index_daily_origin()` 作为目标返回下界，包括科创 50 的起点规则。调用 `calculate_with_source`，指标清单增加现有 `price`，其余沿用 `SSE_DAILY_CALCULATIONS`。投影沿用 §3.2，成交量额从同次 `price` 输出恢复为接口单位。移除 DG 分支的 `collect_target_ohlc` 私有收集及 `load_dg_fields()` 二次行情读取。`apply_calculated_kline_factors()` 只接原指标，`price` 单独组装。
2. [IndexDetailKlineQueryService._build_recent_daily_kline](../../src/biz/queries/wealth/market/index_detail/index_detail_kline_query_service.py#L236) 用算子库返回的实际日期组页和生成游标。首批截止来自 `asOfTradeDate`，续页截止来自前批 `nextEndDate`，`meta.endDate` 对应调用方的截止日。前端普通和调试入口继续使用原调用。`/page-init` 继续掌握整页的行情日期和更新状态，盘口、估值、换手率和成分涨跌统计仍按其日 K 日期查询。
3. **现有历史完整性和页面上下文。** 指数的应有日线缺失仍报错。已有日历校验保留在指数读数流程，由读取结果决定有效校验的起点。对显式截止日，在已知行情和预热范围后用同一次有界日历读取核对已选行情并返回组装上下文所需字段。起点取本次预热和目标最早需校验日；历史不足时覆盖目标下界至请求截止日；已读到更早的实际续页日期时核对其与本批的衔接。供业务上下文使用的上一开市日可由首行的 `pretrade_date` 提供。对原有日期范围衔接误差使用现有 `scheduled_open_days()`，避免无依据推断缺口。将行序列与日历中相应开市日对比，在该次读数后一次完成。已达到 N 根时，从实际读取的最早校验日向后比对。目标不足 N 时，按目标下界检查应有目标，避免把漏行情当成合法短页。应有开市日却没有任何目标行情也走 `ID_QUERY_FAILED`。保留一次该校验读数，移除业务用日历先选整页的重复读取。

~~~sql
-- lld: dg-calendar
SELECT trade_date, is_open, pretrade_date
FROM read_parquet(?, hive_partitioning=false)
WHERE exchange = ? AND trade_date BETWEEN ? AND ?
ORDER BY trade_date
~~~

4. 业务调用 [resolve_local_context()](../../src/biz/queries/wealth/market/context/market_page_context_query.py#L224) 时传已取得的日历记录和当次 `now`。常规首屏与续页以给定日期组装 `pageContext`，本批状态仍能报告空页或部分指标缺失。历史日期查询早于源起点的空页只取上下文所需日期事实。直接请求省略截止日时，先用现有短窗口日历规则解析一次默认日期，后续以该日期作为读取上界。直接请求休市日，仍以该日生成 `meta.endDate`，使用上一开市日给出现有状态日期。持久化字段没有对应行情时沿用旧错误分类。正常页面调用不产生重新判断全页应更新到哪天的逻辑。
5. 界面沿用现有参数和 DTO。[DG 读取器](../../src/foundation/clients/local_lake/technical_indicator_price_locator.py#L480) 在返回选页结果之前校验日历，覆盖当期应有行情却全部读不到的情况。阶段验收核对周日直接请求时 `meta.endDate` 为周日，最近开市日行情齐备时返回 `READY`。历史漏行情、缺收盘价的错误处理沿用 [已有指数日线回归](../../tests/app/technical_indicators/test_index_daily_kline_integration.py)。

<a id="local-index-daily-end-and-count"></a>

### 4.1 本地指数日线只传截止日和根数（2026-11-27）

管理员确认普通、调试和仓库外调用方均无本地指数日线 `startDate` 用途，删除该输入。范围限本地指数日线，沿现有 `majorIndices` 名单、行情来源、指标及返回根数上限。Prod、周月线、分钟线及共享算子请求合同沿现行行为。

| 文件 | 实施与验收 |
| --- | --- |
| `src/biz/api/wealth/market/index_detail.py`、`index_detail_debug.py` | 共同使用 `query_kline_response()`。本地 `period=day` 或省略 `period` 时从允许的参数中移除 `startDate`，按已有规则返回 400 / `ID_REQUEST_INVALID`，在取行情前拒绝。普通与调试的 OpenAPI 参数说明标明本地日线禁用该参数；同一路径的周月线仍可用。 |
| `src/biz/queries/wealth/market/index_detail/index_detail_kline_query_service.py`、`src/app/dependencies/index_daily_technical_indicators.py` | 本地日线业务调用只传 `end`、`latest_rows`，`CalculationRequest.start` 为空。移除业务对历史起点的取值和空页提前判断，仍用算子返回的同批日历、行情和 `previous_target_date` 组装回包。`meta.startDate` 继续为 `null`，用 `meta.nextEndDate` 翻页。省略 `endDate` 的原默认日期规则照用。 |
| `src/foundation/clients/local_lake/technical_indicator_price_source.py` | 读取器已有每只指数的起点。请求早于起点时跳过候选行情文件的查找，仍由同一请求返回空页所需日历。起点附近不足根数时据实返回，覆盖期内缺数据按原规则报错。 |
| `tests/app/technical_indicators/test_index_daily_kline_integration.py` | 抓普通和调试请求实际进入算子库的时间参数，验证首批、续页与默认截止日期，`startDate` 有值或为空参数均拒绝。复核休市日、起点前空页、起点满页／短页停止、内部缺行情失败、九转和四轨。沿隔离 PostgreSQL 用例回归 Prod 及既有周月线合同。 |

同一次成功日 K 继续只调用一次算子库并复用本批日历和行情。源数据只读，预算沿现行配置。取消沿现有请求退出清理，重试沿原截止日和根数重新请求。用现有隔离文件、数据库与定向用例验收，临时文件存于 `/private/tmp`，复测和最后核对仍使用相同请求范围。

**实施与验收。** 本地 HTTP 和组装 51 项通过，共用日 K 入口的隔离 PostgreSQL 与周月线合同 9 项通过。本机隔离应用直读 DG 正式文件验证中证 A500 `000510.SH`。以 2026-11-20 为截止，普通路由返回 500 根，下一批截止为 2024-10-30。调试路由按该截止续页返回 23 根，最早一根为 2024-09-23，游标为空。两个算子请求均只有截止日和 500 根要求，`start` 为空。附带 `startDate` 的请求在算子执行前返回 400。这次正式文件核验限该股指两批日 K，应用隔离了鉴权及业务数据库会话。

## 5. 阶段 3　本地指数周线、月线

### 5.1 读取与选页 SQL

[DATASET_LOCATIONS](../../packages/technical_indicators/src/goldenshare_technical_indicators/configuration/datasets.py#L41) 提供 DG 单文件 `silver/index_weekly/full/part-000.parquet` 和 `silver/index_monthly/full/part-000.parquet`。两种日期均为 `DATE`。`period_start_date` 是来源保存的周期起点，可以是节假日后的第一个开市日。按其所在自然周或月计算 `period_start`。`trade_date` 是实际行情截止日。保持现行列类型。四价、昨收、涨跌额为 `DECIMAL(18,4)`，涨幅为 `DECIMAL(12,4)`，成交量 `DECIMAL(20,6)`、成交额 `DECIMAL(20,7)`。单位继续沿用 [index_period_projection()](../../src/foundation/clients/technical_indicator_index_period.py#L73) 和现行来源说明。

[`LakePriceLocator._describe_recent_index_period()`](../../src/foundation/clients/local_lake/technical_indicator_price_locator.py#L177) 处理按根数的 DG 请求，在当前工作连接中投影单只指数的必要列，结果保留在请求私有临时表。临时表受现行 DuckDB 内存预算约束。在阶段验收对照旧实现的单标的文件读取和内存，确认只保存一只指数的投影列。输入根数上限应用于实际交给算子的目标和预热，表内其余记录用于同次确定最早和最新成品。若指数成品投影使用的资源超出现有预算，应调整读法再验收，不能使用截断的成品推断边界。

~~~sql
-- lld: dg-period-materialize
CREATE TEMP TABLE ti_index_period_rows AS
SELECT period_start_date, CAST(date_trunc(?, period_start_date) AS DATE) AS period_start,
       trade_date, open, high, low, close, vol, amount, pre_close, change_amount, pct_chg
FROM read_parquet(?, hive_partitioning=false)
WHERE ts_code = ?
~~~

~~~sql
-- lld: dg-period-bounds
SELECT count(*) AS source_count, count(DISTINCT period_start) AS distinct_periods,
       min(period_start) AS first_period,
       arg_min(row(period_start_date, trade_date), period_start) AS first_source_dates,
       arg_max(row(period_start_date, trade_date), period_start) AS latest_source_dates
FROM ti_index_period_rows
~~~

~~~sql
-- lld: dg-period-target
SELECT * FROM ti_index_period_rows
WHERE period_start <= ? AND trade_date <= ?
  AND (?::DATE IS NULL OR (period_start >= ?::DATE AND trade_date >= ?::DATE))
ORDER BY period_start DESC
LIMIT ?
~~~

~~~sql
-- lld: dg-period-warmup
SELECT * FROM ti_index_period_rows
WHERE period_start < ?
ORDER BY period_start DESC
LIMIT ?
~~~

- 成品 SQL 第一项绑定已校验的 `week` 或 `month`，其次绑定一个配置文件路径和指数代码。边界查询要求周期键有效且 `source_count = distinct_periods`。目标 SQL 前两个参数分别绑定截止日所属自然周期的起始日和截止日；有 `startDate` 时绑定原请求的起始日和相应周期边界，复用旧选页对于首、尾周期的日期规则。`LIMIT=N+1`，第 `N+1` 根如存在，仅提供其实际 `trade_date` 作为下一页截止事实。需要预热时，若目标 SQL 已读到第 N+1 根，直接将该记录用作第一根前置，前置 SQL 的排他边界使用该记录的周期起点，限量减去已取得的一根。否则前置 SQL 的边界使用首个目标周期起点。源起点、有效预热和历史结束继续用现行 `preceding_limit()`。如需要用额外一行判断源起点，结果只参与选择。
- `first_period` 和最新实际截止日来自同次成品。边界 SQL 同时返回最早和最新一根的原始日期对，沿用 `check_period_key()` 校验。以选中行情的实际起止日和预热范围复用日历校验。文件版本以现有 `_file_version()` 做同一快照的读前和读后核对。取数结束后关闭临时表，交给行情流的是已选择、升序的 Arrow 批次。单位按数据来源确定，DG 成品为手、千元，算子库转换为股、元，页面接口转回手、千元。明确定义起止的原调用仍走原读取方式和原超限、当期版本错误语义。
- *状态对账。* 有目标时按 `result.source_as_of[-1]` 与业务期望日比较。选中截止日更早且源最新截止也更早时，沿用旧延迟判断，允许显示已有历史。若源已有期望日及之后的发布而所请求的范围内应有记录仍缺失，沿用旧错误。无目标时按最早周期和请求下界判断历史空页，沿用 [read_page()](../../src/biz/queries/wealth/market/index_detail/index_detail_period_kline_query_service.py#L63) 的同一条件。新增读法用同次事实替代 `index_period_boundary()` 的额外文件读取。

### 5.2 业务接线

[run_index_period_kline](../../src/app/dependencies/index_period_technical_indicators.py#L31) 仍负责业务日期和控制对象的交接。常规本地请求显式传截止日，保持同一日期解析。省略截止日仍沿用已有用日行情确定截止的现行规则。本地分支用一次 `calculate_with_source()` 取周期行情、预热、指标和辅助字段。`IndexDetailPeriodKlineQueryService.query_period_kline()` 用 `times` 对齐，用 `source_as_of` 和游标事实组装显示日期与续页。`INDEX_PERIOD_PAGE_FIELDS` 的昨收、涨跌额、涨跌幅直接取目标成品。指数周月线仍按实际截止日显示和判断未更新状态，既有日历历史完整性校验在同请求限于所需窗口。Prod 继续走现有读取。

## 6. 阶段 4　DG 指数 5 分钟与阶段 5 Prod 评估

### 6.1 原 DG 独立指数 5 分钟区间读取（历史）

本节记录原阶段 4 的实现。独立指数 5 分钟区间入口于 2026-11-27 清退，现行页面使用七频按根数读取。 [清退记录](../datasets/index-minute-volume-normalization-low-level-design-v1.md#index-minute-interval-retirement-result)

路径为 `gold/quote/index_mins/freq=5/trade_date={trade_date}/part-000.parquet`。源 `trade_time` 为无时区的上海本地 `TIMESTAMP`。SQL 参数在进入适配层后从上海时间转换为本地墙上时间，行返回内核时按当前约定恢复时区。指数代码支持范围、单位采用 [index_minute_volume_unit()](../../src/foundation/clients/technical_indicator_index_minutes.py#L8)。

原 `LakePriceLocator._select_index_minutes()` 将区间选择、边界定位和行情读取合在一起。候选按交易日倒序查询，每个分区查询一次。目标开始日同时取目标和该日可用的预热，仍缺预热时才查询更早分区。按请求上下界核对目标根数，超限报错。检查批间时间、分区日期、`freq=5` 和重复时间。源按当时规则处理开盘 K 线，DG 直接使用 09:35 业务行，09:30 行违反合同。缺失分钟按实际记录计算。

~~~sql
-- lld: dg-minute-batch
WITH selected AS (
    SELECT CAST(regexp_extract(filename, '/trade_date=([0-9-]{10})/', 1) AS DATE) AS partition_day,
           trade_date, trade_time, freq, open, high, low, close, vol, amount,
           count(*) OVER (PARTITION BY trade_time) AS position_rows
    FROM read_parquet(?, hive_partitioning=false, filename=true)
    WHERE ts_code = ? AND trade_time <= ?
)
SELECT * FROM selected
ORDER BY trade_time DESC
LIMIT ?
~~~

SQL 投影中的价格与量额字段由本次指标要求确定。Python 按 `start` 将同批结果划分为目标和预热。目标开始日之后的分区最多查询剩余目标容量与输入容量较小值再加一。目标开始日最多查剩余输入容量再加一，以便同一次查询同时覆盖两段。更早分区最多查剩余预热容量再加一。额外一行用于判断超限或是否还有更早行情。候选文件按 §3 核算，已有 DuckDB 内存及时限配置继续生效。选中的行情按时间升序交给现有输入会话，计算阶段直接消费保留的批次。 [跨日预热与读取回归](../../tests/foundation/technical_indicators/test_stage_b_index_minutes.py#L131)

### 6.2 Prod 只读对照

阶段 5 使用现有只读连接和代表性请求，核对股票日线、上证综指已接入的日线分支、指数周月线、指数 5 分钟。分别记录选页、定位、预热取价、辅助字段和复权因子查询数，并检查相同读数范围的 PostgreSQL 执行计划。评价合并查询的效果时，用已有索引及以下等价限量查询作对照。实施前另行确认范围。

~~~sql
-- 对照模板。relation、projection 由现有配置和字段白名单确定。
SELECT {projection}
FROM {relation}
WHERE ts_code = %s AND trade_date <= %s
ORDER BY trade_date DESC
LIMIT %s
~~~

- 日线分别用 `core_serving.equity_daily_bar` 和 `core_serving.index_daily_serving`，辅助字段随同行情列。若有业务历史起点，在目标选取中绑定下界，预热范围独立计量。周月线用对应指数成品表、`period_start_date` 排序、`trade_date` 判断实际覆盖和截止。5 分钟用现有 [`_price_scope()`](../../src/foundation/clients/technical_indicator_postgres.py#L47) 的频率条件和开盘归并，限量在业务 K 线归并后应用。
- 股票复权因子用现有 `core.equity_adj_factor`。记录基准查和所需日期批量查是否返回了同一基准日，比较在同一事务复用这条记录后可省的实读。区间停牌查询采用现有业务语义。使用会话的既有只读事务，范围限单标的和约定窗口。此阶段不执行数据库结构、数据或生产部署变更。 [当前 Prod 读取器](../../src/foundation/clients/technical_indicator_postgres.py#L119)

## 7. 开发顺序、预算与验收

本地四个实施阶段已完成代码、隔离回归及有界真实读取验收。阶段 5 已完成 Prod 只读对照，Prod 实施另行决定。

| 阶段 | 实施和过关证据 |
| --- | --- |
| 1. 通用能力与本地股票日线 | 复用 [请求合同测试](../../tests/foundation/technical_indicators/test_stage_a_request_parser.py)、[DG 股票日线读取测试](../../tests/foundation/technical_indicators/test_stage_b_stock_daily.py) 和 [股票 HTTP 回归](../../tests/app/technical_indicators/test_stock_daily_source_repair.py)。新增回归覆盖 500 根首屏、向左续页、历史不足和翻页到头。核对前复权价格、指标、九转及盘口；用请求跟踪确认选页和计算共用行情，业务不再提前查日期或查逐日停牌。 |
| 2. 本地指数日线 | 复用 [指数日线集成测试](../../tests/app/technical_indicators/test_index_daily_kline_integration.py)，重点核对实际日期、游标和页面状态。按原验收的上证综指、深证成指、北证 50、中证 A500 复验首屏和续页。分别记录 `/page-init` 跨请求使用的最新一根，以及 `/kline` 内的价格和辅助字段查询。 |
| 3. 本地指数周月线 | 复用 [算子周月测试](../../tests/foundation/technical_indicators/test_stage_b_index_period.py) 和 [周月接口测试](../../tests/web/test_wealth_index_detail_weekly_monthly_api.py)。核对周、月的首批、翻页、节假日短周和当期未齐时的截止日。核对源文件只投影读取一次，同次结果给出实际截止日和辅助字段。 |
| 4. 本地指数 5 分钟 | 复用 [分钟算子回归](../../tests/foundation/technical_indicators/test_stage_b_index_minutes.py) 及上证综指、深证成指的有界样本。核对开盘归并、跨日预热、实际时间、量额和指标。 |
| 5. Prod 评估 | 输出旧查询和对照方式的次数、扫描范围、返回根数及耗时；明确潜在收益和是否值得纳入后续开发。 |

### 7.1 数量和时间预算

- 沿用 [Settings](../../src/foundation/config/settings.py#L76) 和 [ExecutionControl](../../packages/technical_indicators/src/goldenshare_technical_indicators/execution_control.py#L21)。按现有生效配置限制目标、输入、文件和内存。按行组读取的路径沿用原行组尺寸限制。默认 8 秒总时限包含 2 秒资源清理，读取、计算和交付使用到达后 6 秒工作窗口。并发与队列使用现有参数。
- 重点比较每请求的目标行数、预热行数、仅用于界定范围的探测行数、实际 Parquet 文件打开、唯一文件、数据查询次数、内存峰值、总耗时。单次输入是目标加预热。若保留额外一行用于游标或判断源起点，单列为探测行。用相同标的、参数及可说明的文件缓存条件比较，同时核对查询数、实际文件打开及端到端耗时。
- 股票日线正式样本沿用 [平安银行前次修复验收](technical-indicator-stock-period-low-level-design-v1.md#stock-daily-read-repair) 的首批和一批续页。每批 500 根目标与该组合所需 500 根预热，共 1,000 根输入；两批前后各一次，共 4,000 根次，选页、文件、复权因子及独立对照另计。指数日线按既有四只指数每只首批与续页，按请求数与实际短页记录，不额外扩大历史。指数周期和 5 分钟用[既有周期样本](technical-indicator-index-period-low-level-design-v1.md#7-实施与独立复核记录)及[现有分钟样本](technical-indicator-operator-library-implementation-lld-v1.md#8-本轮核验证据)约定的标的、实际历史和预热规模；用对应旧版本或独立计算作为参照。
- 中断只对每个新读取方法做必要样本。记录取消前的候选文件、实际读数与已完成查询，按现有 `ExecutionControl` 中断，同一次请求清理 SQL、Arrow 与上下文。下一次以同参数从头读，用正常一次请求的同一限额测完整重试。取消前开销、清理耗时和重试开销分别记录。正式读取只做有界只读。

### 7.2 跨阶段回归与复核

1. 对照函数及 SQL 查询范围，证明本地股票日线路由不再选择日期后重读行情，指数日线不再按历法预选整页，指数周月线计算与回包用同一份成品，指数 5 分钟定位不再重扫同一批时间。验收记录附实际查询范围与调用方。
2. 核对输入日期、四价、量额、指标空值与数值、九转 1–9 标记、页面状态和页间日期。状态口径中的唯一明确变化是本地股票日线历史缺口交给 DG，浏览器正常流与周月、分钟其它范围继续按原合同核对。保留零目标、合法短页、数据读取失败、取消、超限之间的区别。
3. 旧区间计算、Prod 现有路由和股票周月线等路径复跑既有测试。新增回归聚焦各阶段实际改变的读取和业务结果，使用约定的有界真实样本核对。DG 日线批量读取无需构造文件损坏或字段类型错误的专门用例。验收完成后将实际数据源和运行状态写回本地后端技术指标来源审计表。

<a id="stage-1-read-acceptance"></a>

## 8. 阶段 1 实施与复核

2026-11-23 使用同机隔离的本地 HTTP 应用和正式 DG 文件，只读核对平安银行 `000001.SZ`。前后两版各跑一次首屏与向左一页，沿用默认 500 根。系统文件缓存未清空。除每次生成的 `pageContext.generatedAt` 外，`/page-init` 和两次 `/kline` 回包逐字段相同，覆盖交易日期、前复权四价、成交量额、指标值及空值、九转标记、盘口、状态和续页日期。

| 请求 | 返回日期 | 目标／预热 | 优化前 | 优化后 |
| --- | --- | ---: | ---: | ---: |
| 首屏 | 2024-10-31 至 2026-11-20 | 500／500 根 | 3.56 秒 | 2.47 秒 |
| 向左一页 | 2022-10-10 至 2024-10-30 | 500／500 根 | 2.47 秒 | 1.86 秒 |

- 每批取消 1,001 次业务行情查找和字段读取，以及内核 1,000 次逐日停牌读取。原路径可观察到 2,001 次日线 `ParquetFile` 读取器创建。新路径用两条 DuckDB 行情查询，分别读取目标和预热的 500 个文件，DuckDB 查询统计合计 1,000 个文件，两批路径无交叉。统计口径是读取器和查询所见文件，操作系统打开文件的次数未测。股票每日指标仍按实际目标日期读取，复权因子仍按原规则读取。
- 两个请求的 DuckDB 行情查询缓冲峰值均约 66 MiB，低于现行 128 MiB 查询内存配置。隔离应用进程峰值由约 398 MiB 增至约 441 MiB，含 Web、Arrow、Python 和 DuckDB，不能直接当成单条查询占用。两次 HTTP 请求均在现行默认 6 秒工作时限内。
- 用隔离样本在完成第一批的一文件一行后取消，约 0.7 毫秒释放资源。以相同参数重新读取约 20 毫秒，取得两根目标与一根预热。
- 阶段相关后端回归共 234 项通过，包括股票日线首屏、翻页、到头、空页、取消，以及指数日线、指数 5 分钟、周月线和隔离 PostgreSQL 的既有用例。补充真实空页断言后，97 项相关用例复跑通过。前端图表和续页的 12 项既有用例通过。页面验收覆盖隔离应用的 HTTP 回包和前端测试。全目录试跑另有旧测试引用未导出的 `CalculationInstance`，旧股票路由测试有三项在原版本同样失败。
- CodeGraph 复查了计算指令到 DG 读取会话、本地股票日线到业务组装和路由，以及前端续页消费者。实际变更限定在阶段 1 的共用指令和本地股票日线接线，后续范围通过原调用链的回归检查。

<a id="stage-2-read-acceptance"></a>

## 9. 阶段 2 实施与复核

2026-11-23 在同机隔离 HTTP 应用中，用正式 DG 文件对照优化前后的指数日 K。以 2026-11-20 为首屏截止日，每版对同样四只指数各请求一次首屏与续页，系统文件缓存未清空。每页用时是本次样本的实测值。

| 指数 | 首屏根数 | 续页根数 | 首屏优化前 → 后 | 续页优化前 → 后 |
| --- | ---: | ---: | ---: | ---: |
| 上证综指 | 500 | 500 | 2.94 → 0.81 秒 | 2.58 → 0.50 秒 |
| 深证成指 | 500 | 500 | 2.70 → 0.38 秒 | 2.67 → 0.35 秒 |
| 北证 50 | 500 | 450 | 2.30 → 0.33 秒 | 1.37 → 0.21 秒 |
| 中证 A500 | 500 | 23 | 1.51 → 0.25 秒 | 0.14 → 0.07 秒 |

- 各指数的日期、四价、成交量、指标及空值位置、分页状态和游标一致。北证 50 与中证 A500 的续页到各自历史起点并返回空游标。另测 2026-11-22 周日调试请求，保留周日请求截止日，预期与实际行情均到 11 月 20 日，返回 `READY`。
- 两次运行的生成时间戳各自生成。金额从算子标准单位元换回接口单位千元时，5 条记录有浮点末位差异，最大约 0.00012 元。其余回包字段逐项相同。
- 实测显式日 K 请求每次执行一次日历 SQL，用于检查行情日期和组装页面状态。行情执行一到两条批量 SQL，按实际日期取得目标和预热；同一请求内的行情查询路径无重叠，计算直接消费已读行情。业务的日历选页、辅助行情二次读取及逐文件重新打开行情流均为零次。
- 上证综指与深证成指每页提交 1,000 个不同日线文件给行情 SQL。北证 50 首屏与续页分别为 950、450 个，中证 A500 为 523、23 个。上述数量是查询路径及对应行情行数，未测操作系统打开文件的次数。整轮隔离应用进程峰值约 446 → 458 MiB，含 Web、Arrow、Python 和 DuckDB。
- 隔离样本读取 3 根行情和 4 条日历记录后取消，约 0.9 毫秒释放资源。用相同参数重试约 13 毫秒，返回两根目标，使用一根预热。
- 259 项相关后端回归通过，涵盖空页、覆盖期内缺行情、缺收盘、部分缺失、默认日期、真实数据源接入，以及股票、指数周月线、指数分钟线和隔离 PostgreSQL 的既有用例。27 项前端控制器、分页请求及字段映射测试通过。CodeGraph 核对了普通与调试入口、算子库读数、回包组装和前端续页消费者。范围限定为阶段 2 的本地指数日 K。

<a id="stage-3-read-acceptance"></a>

## 10. 阶段 3 实施与复核

2026-11-23 在同机隔离 HTTP 应用中用上证综指 DG 成品，对比阶段 2 提交 `bf7c58c51` 与本次实现。两版依次发送同一组请求，系统文件缓存未清空。正常请求的行情日期、四价、量额、指标值及空值、游标和状态逐字段一致，响应生成时间随请求变化。

| 请求 | 根数 | 末根实际截止日 | 优化前 → 后耗时 |
| --- | ---: | --- | ---: |
| 周线首屏 | 500 | 2026-11-23 | 240 → 232 毫秒 |
| 周线续页 | 500 | 2017-02-17 | 159 → 166 毫秒 |
| 月线首屏，历史到头 | 425 | 2026-11-23 | 153 → 152 毫秒 |
| 月线首屏，显式 100 根 | 100 | 2026-11-23 | 111 → 109 毫秒 |
| 月线续页，显式 100 根 | 100 | 2018-07-31 | 107 → 104 毫秒 |
| 国庆短周，按实际起止日 | 1 | 2026-10-09 | 84 → 90 毫秒 |

- 周线和月线续页沿用前页实际游标，月线 425 根短页返回空游标。国庆短周从源的 10 月 8 日开始，归入 10 月 5 日的自然周，仍展示 10 月 9 日的实际截止。月线文件只有 11 月 23 日的版本时，请求截至 11 月 20 日仍返回 `ID_QUERY_FAILED`，错误内容一致。该请求本次耗时约 22 → 101 毫秒，新流程先计算已选历史行情，再由业务根据最新发布日判定错误。
- 上述每次请求只执行一次源文件投影。选页、边界和预热都从同一张请求内临时表读取。业务预选页、另查周期边界和重新打开文件交付行情均为零次。行情输入保持 DG 的手、千元口径，算子库转换为股、元，HTTP 转回手、千元。正常请求耗时总体持平。两轮隔离应用进程峰值约 419 → 411 MiB。
- 取消样本在一个文件的 3 根目标指数行情写入临时表后停止。约 0.9 毫秒释放资源，重试约 18 毫秒，得到两根目标和一根预热。回归同时验证了选页读取失败及取消时删除临时表。
- 259 项后端回归、27 项前端测试通过。覆盖既有时期范围、隔离 PostgreSQL、默认截止日、涨跌和量额单位、空页、延迟、期内缺根、节假日周期及续页。CodeGraph 复核普通与调试入口、成品和交易日历、业务组装及前端分页消费。真实样本验收使用正式 DG 文件和隔离 HTTP 应用。

<a id="stage-4-read-acceptance"></a>

## 11. 阶段 4 实施与独立复核

2026-11-23 使用本地 Web 的算子装配配置，从公开 `TechnicalIndicatorService.calculate()` 调用算子库。对照改动前的 `51692eaf7`、本次结果，以及直接查询的 2026-11-16 和 17 日正式 DG 指数 5 分钟行情。样本为上证综指 `000001.SH`、深证成指 `399001.SZ`，请求 `price` 和 MA(2)。两只指数的时间、目标和预热边界、四价、量额及 MA 逐根一致。09:35 取 DG 已归并的 K 线，截止 09:30 时两版都返回 `数据缺失`。上证综指的源成交量从手换算为股，深证成指源成交量直接使用股，两者成交额均为元。

| 11 月 17 日目标区间（上海时间） | 目标与预热 | 每只指数的读取步骤，前 → 后 | 定位返回行数，前 → 后 | 用时，前 → 后（毫秒） |
| --- | --- | ---: | ---: | --- |
| 09:40–09:45 | 2 根目标，同日 09:35 预热 | 4 → 1 | 6 → 3 | 上证 24.4 → 20.0，深证 22.8 → 18.6 |
| 09:35–09:45 | 3 根目标，前一交易日 15:00 预热 | 6 → 2 | 51 → 5 | 上证 70.5 → 28.0，深证 25.1 → 25.4 |
| 09:35–15:00 | 48 根目标，前一交易日 15:00 预热 | 6 → 2 | 96 → 50 | 上证 36.8 → 26.5，深证 30.1 → 27.8 |

- 旧版计数包括行情文件元数据读取、时间定位或边界重扫、行情列读取。新版每个候选文件只提交一次 DuckDB 查询，输入会话直接使用这份结果。表中计的是代码中的读取步骤，定位行数是返回给定位器的记录。操作系统打开文件次数和物理读取字节数未测量。跨日查询额外读到的那根历史记录用于判断是否到源起点，不计入算子的输入行数。用时为单次样本，两版依次运行，系统文件缓存未清空。各轮隔离 Python 进程峰值约 258–266 MiB，整日样本两版均约 258 MiB。
- 在上证综指跨日样本的第一条查询取得 3 根目标后取消，未查询更早文件，约 0.9 毫秒释放资源。同参数重试约 20.6 毫秒，重新查询两个分区，得到 3 根目标和 1 根预热。
- 上证综指整日样本在目标上限为 48 根时完整返回，上限改为 47 根时按原分类报超限。区间从 11 月 16 日最后一根到 11 月 17 日第一根时，两根均返回，确认跨分区的起止时间仍包含在目标区间内。
- 260 项相关后端回归通过。新增回归验证跨日预热使用前一交易日行情，计算时不再打开 Parquet，且不继续查询第三个交易日。既有回归核对开盘规则、正常分钟间隔、上限、空目标、重复时间、未启用的指数，以及其他既有读数路径。CodeGraph 核对算子入口、DG 定位器、现有行情流及指数分钟详情入口。验收范围为本地算子库调用，指数分钟详情仍从原有 DG 成品读取。

<a id="local-read-optimization-closeout"></a>

## 12. 本地交付记录

2026-11-23 核对 `dev-interface`，阶段 1 至 4 的实施提交均已纳入当前分支。四项均有独立复核记录。

| 已交付范围 | 实施提交 | 验收记录 |
| --- | --- | --- |
| 本地股票日线按截止日和根数读取 | `e7d00f9ca` | [阶段 1](#stage-1-read-acceptance) |
| 本地指数日线按截止日和根数读取 | `bf7c58c51` | [阶段 2](#stage-2-read-acceptance) |
| 本地指数周月线复用周期行情 | `51692eaf7` | [阶段 3](#stage-3-read-acceptance) |
| 本地指数 5 分钟算子复用 DG 行情 | `a419eb7c8` | [阶段 4](#stage-4-read-acceptance) |

本地后端技术指标来源审计表已同步四条读取链路。Prod 只读对照单独记录于 §13。

<a id="prod-read-optimization-evaluation"></a>

## 13. 阶段 5 实施与复核

2026-11-23 以 `dev-interface` 的 `a419eb7c8` 所含 Prod 读数代码为基线，经仓库现有 Web 数据库连接访问 Prod PostgreSQL。通用只读账号只具备部分行情表的读取权限。实际对照会话设置为只读、可重复读，使用相同数据库快照，完成后回滚。原方式按代码重放选页、定位、读行情和辅助字段的查询。对照方式用同一条 SQL 查询有限的目标及预热行情，继续核对原有日历、存续和停牌事实。对照只是临时 SQL，未接入业务或算子库。

- 行情范围限贵州茅台 `600519.SH`、上证综指 `000001.SH` 和下表的样本。`core_serving.equity_daily_bar`、`index_daily_serving`、`index_weekly_serving`、`index_monthly_serving` 和 `index_minute_bar` 只投影日期时间、四价、量额和相应的昨收、涨跌额、涨跌幅。分钟视图对应 `raw_tushare.index_mins`，固定 `5min`，按原有方法将 09:30 归并入 09:35。周月分别按周期起始键排序，按实际截止日筛选目标。
- 辅助读取只查 `core_serving.trade_calendar` 的 SSE 日期、是否开市及选页所需的上一个交易日，`security_serving` 的该股上市及退市日期，`equity_suspend_d` 的区间停牌日期、类型和时段，`equity_daily_basic` 的该股票标的及目标日换手率和量比，以及 `core.equity_adj_factor` 的日期和复权因子。股票日线、指数日线、周月线的 500 根预热来自当前生产指标组合的规划结果。分钟样本使用 MA(2)，需一根预热。

| 样本 | 实际读入首末日期 | 目标＋预热根数 | 业务数据 SQL 次数，现有 → 对照 | 行情扫描行数，现有 → 对照 | 客户端耗时中位数，现有 → 对照 |
| --- | --- | ---: | ---: | ---: | ---: |
| 贵州茅台日线，截至 2026-11-23 | 2022-10-11 至 2026-11-23 | 500＋500 | 9 → 6 | 3,001 → 1,001 | 207.0 → 95.0 毫秒 |
| 上证综指日线，截至 2026-11-17 | 2022-09-28 至 2026-11-17 | 500＋500 | 6 → 3 | 2,501 → 1,001 | 77.6 → 48.1 毫秒 |
| 上证综指周线，截至 2026-11-20 | 2007-05-11 至 2026-11-20 | 500＋500 | 8 → 4 | 2,505 → 1,004 | 355.3 → 141.0 毫秒 |
| 上证综指月线，截至 2026-10-31 | 1991-07-31 至 2026-10-30 | 100＋324 | 8 → 4 | 952 → 427 | 312.9 → 271.1 毫秒 |
| 上证综指 5 分钟，2026-11-17 09:35–15:00 | 11-16 15:00 至 11-17 15:00（上海） | 48＋1 | 3 → 1 | 101 → 51 | 31.8 → 13.4 毫秒 |

- 五组结果的目标及预热日期、行情、辅助字段逐项一致。周线续页截止日同为 2017-02-10，月线同为 2018-06-29。月线读到历史起点，实际有 324 根预热。分钟样本另以实际 09:30 和 09:35 两条原始记录复算合并后的四价和量额。股票最新复权基准为 2026-11-23，该日也在批次内。复用后因子批次从查询 1,000 条降到 999 条，恢复基准行后因子序列一致，所需 SQL 次数相同。
- 股票日线、上证综指日线、周线、月线的目标最早允许日期分别为 2022-01-01、2010-01-04、2012-01-01、2000-01-01。先确定目标页，再按所需根数读取更早的预热。上证综指日线对照保留交易日历选页，合并了目标定位、预热定位、取价和行情辅助字段四条查询。周月线对照把成品首尾合为一条查询，保留对截止周期的检查。股票的交易日历、存续、停牌校验和两次复权因子读取仍分别执行。
- 每种方式交替运行三次，耗时是客户端逐条 SQL 返回的合计，含数据库往返及结果传输和转为 JSON 的时间。另执行一轮 `EXPLAIN (ANALYZE, BUFFERS)`。行情扫描行数按行情表扫描节点的实际返回行数乘循环次数相加，包含同一行的重复读取与分钟竞价查找。表中 SQL 次数含样本的业务选页、校验及辅助查询。HTTP、身份和页面上下文装配、游标控制、超时设置、指标计算均未计时。执行计划均命中已有索引或通过其位图选取数据，未观测到共享缓存之外的块读取。未测冷缓存、并发吞吐或生产接口总耗时。
- 上证综指日线在保留交易日历选页和核对的前提下，全部被测查询的共享缓存块访问从 1,972 降到 205，收益最明确。股票仍要查独立的股票每日指标及复权因子，合并查询主要节省往返及股票原价日线的重复扫描。周线少查四次，交易日历仍返回 7,138 条。月线仍返回 12,907 条交易日历，三次耗时有明显波动。5 分钟样本的 PostgreSQL 执行计划总耗时约 0.29 → 0.23 毫秒，所见客户端收益主要来自减少往返。
- **开发建议。** 先保留 Prod 现行实现。若实际接口耗时需要优化，优先安排上证综指日线，其次是股票日线。周线可以单独评估排期，月线和独立 5 分钟算子暂不优先。股票复权基准行复用可随股票日线一起做。 [Prod 算子读取与复权](../../src/foundation/clients/technical_indicator_postgres.py#L185) · [上证综指日线组装](../../src/biz/queries/wealth/market/index_detail/index_detail_kline_query_service.py#L290)

<a id="minute-page-limit-lld"></a>

## 14. 阶段 1　本地普通分钟页大小和算子入口

### 14.1 范围与行为

本步落实[方案 §7.3](technical-indicator-read-optimization-plan-v1.md#minute-page-limit-plan)。只调整本地股票、指数各自的 `/minutes`、`/minute-indicators`、`/minute-nine-turn`。每页输入 `limit` 默认 500，接受 1–500 的整数。超过 500、零及非法数值在行情读取或算子排队前按各入口原参数错误拒绝。`limit=300` 生成 `CalculationRequest.latest_rows=300`，省略则生成 `latest_rows=500`。算子决定预热，同次读取交付本批实际时间及游标所需信息。普通页更多历史从现有 `nextCursor` 继续取得，指标值、频率支持、九转图层和技术面摘要均保留。同一个游标的截止点严格早于前页第一根。

本步现有 `startDate`、持续时间下界和 v1 游标格式作为对照合同，后续按 §15 清理。量化结构、顶底识别、预测、调试和 DG 实际生产范围按现行实现。普通行情分钟接口的页上限和量化结构的历史输入预算各有自己的执行入口。算子内部文件、输入行数、内存、并发及读取时限继续执行现行预算。

### 14.2 文件、函数与依赖

| 位置 | 现行行为与修改 |
| --- | --- |
| [指数分钟行情和指标 HTTP](../../src/biz/api/wealth/market/index_detail_minutes.py#L37) | `get_index_minute_bars()` 和 `get_index_minute_indicators()` 共用 `_parse_limit()`。用同一个 500 根分页常量代替 10,000 和对应文案。保持字符串解析和 `400 ID_REQUEST_INVALID`，OpenAPI 参数说明写清默认和范围。 |
| [指数分钟九转 HTTP](../../src/biz/api/wealth/market/index_detail_minute_nine_turn.py#L44) | `build_router()` 内的 `parse_limit(..., maximum=10_000)` 改用该分页常量。继续按原规则报 `400 NT_REQUEST_INVALID`，保留已支持的分钟周期和游标。 |
| [股票分钟行情和指标 HTTP](../../src/biz/api/wealth/market/stock_detail_minutes.py#L23) | 两个 `Query(ge=1, le=...)` 上界改用该常量，保留 `422 validation_error` 和数值型 OpenAPI 上下界。 [框架错误处理](../../src/app/exceptions/web.py#L57) |
| [股票分钟九转 HTTP](../../src/biz/api/wealth/market/stock_detail_minute_nine_turn.py#L31) | `parse_limit(..., maximum=MAX_NINE_TURN_LIMIT)` 改用该分页常量，保留 `400 NT_REQUEST_INVALID` 及原股票身份、错误和回包逻辑。`stock_nine_turn_contract.py` 保留分钟频率定义。 |
| [指数业务读取器](../../src/biz/queries/wealth/market/index_detail_minutes/index_minute_calculation_reader.py#L65) · [股票业务读取器](../../src/biz/queries/wealth/market/stock_detail_minutes/stock_minute_calculation_reader.py#L61) | 现有 `CalculationRequest(latest_rows=request.limit, ...)` 是本次请求根数的交接点。保持字段传递、算子选择、游标换算及输出组装。`limit=300` 不补成 500。 |
| [指数 App 接线](../../src/app/dependencies/index_minute_technical_indicators.py#L34) · [股票 App 接线](../../src/app/dependencies/stock_minute_technical_indicators.py#L35) | 两个 `run_*_minute_page()` 在原有 `ExecutionControl` 内把 `service.calculate_with_source` 交给读取器。删除 `output_limit` 专用闭包及旧常量导入。继续用原错误转换、响应体限制、取消及资源释放。 |
| [算子服务](../../packages/technical_indicators/src/goldenshare_technical_indicators/service.py#L80) · [请求解析](../../packages/technical_indicators/src/goldenshare_technical_indicators/request_parser.py#L26) | 删除 `calculate_index_minutes_recent()`、`calculate_stock_minutes_recent()` 和 `_calculate_request()`、`parse()` 内传递上限的专用参数。用服务已有的 `include_source_facts` 识别 `calculate_with_source()` 的本地分钟按根数请求，选择现有 DG 七频目标。普通 `calculate()`、日周月 `calculate_with_source()` 和既有 `output_rows`、内部 `ReadRequirement.output_limit()` 保持职责与行为。 |
| [分钟来源配置](../../packages/technical_indicators/src/goldenshare_technical_indicators/configuration/datasets.py#L60) · [运行装配](../../src/app/runtime/technical_indicators/composition.py#L36) | 指数不复权从 `DG_RECENT_INDEX_MINUTE_DATASETS` 取目标，股票前复权从 `DG_RECENT_STOCK_MINUTE_DATASETS` 取目标。沿用 DG、已启用、有效周期、正确复权及必须有 `latest_rows` 的判断。旧 `MARKET_DATASETS` 中同名周期可能指向别的物理来源，不拿它替代详情分钟的映射。Prod、不支持的周期或口径、禁用来源仍在读数前拒绝。 |
| [算子公共合同](../../packages/technical_indicators/src/goldenshare_technical_indicators/contracts.py#L25) · [内部读数预算](../../packages/technical_indicators/src/goldenshare_technical_indicators/sources/contracts.py#L136) | 在现有合同模块定义一个普通分钟页常量 `MAX_MINUTE_PAGE_ROWS = 500`，HTTP 和该算子入口共用。算子自行校验直接调用的 `latest_rows` 并把固定上限写到原内部 `max_output_rows`，无调用方额度。现行详情分钟已独立于较低的通用 `TECHNICAL_INDICATOR_MAX_OUTPUT_ROWS`，因此保留这一行为，只把原独立值由 10,000 收到 500。测试将通用配置降为 100，普通分钟仍可按合同处理 500，日周月继续用各自配置。 |
| [基础层指数分钟读取器](../../src/foundation/clients/local_lake/major_index_mins_reader.py#L304) | `normalize_index_minute_read_request()` 删除 10,000 根检查，原代码、周期、日期、游标校验保留。`MajorIndexMinsLakeReader._read()` 是旧直读分页入口，现有业务调用只剩离线审计的 500 根样本。若直接调用该旧分页方法，入口校验正整数和同一个分页上限。`history_source_signature()`、`_read_complete_history()` 和 `read_complete_history_pair()` 只走共用的非根数校验，继续各自用既有分区数、时限、`time_window` 和 `max_rows`，无需传 500。 |
| [指数分钟合约](../../src/foundation/clients/local_lake/major_index_mins_contract.py#L33) · [股票分钟读取类型](../../src/foundation/clients/local_lake/stock_mins_reader.py#L15) · [股票分钟九转合约](../../src/foundation/clients/local_lake/stock_nine_turn_contract.py) | 删除旧 `MAX_INDEX_MINUTE_LIMIT`、`MAX_MINUTE_LIMIT` 和 `MAX_NINE_TURN_LIMIT` 及余留引用。读文件的 `MAX_INDEX_MINUTE_PARTITION_FILES`、完整历史上限 `MAX_INDEX_MINUTE_HISTORY_ROWS`、计算资源设置 `TECHNICAL_INDICATOR_MAX_SOURCE_FILES` 各用于限制不同资源，保持原值。 |
| [指数分钟离线审计工具](../../src/scripts/audit_index_minute_gold.py#L455) | 删除 `--include-max`、`_maximum_response_acceptance()`、只为其存在的辅助逻辑和报告 `maximumResponse`。保留 `_performance_matrix()` 的 500 根样本、覆盖及时间键对齐检查。仓库内旧选项和字段的调用者仅文档和专用测试，同步修订。通过在实际六个 HTTP 路由验收 500／501，代替把旧直读相当于新路由的验证。历史验收结果注明当时合同。 |

**有效请求为何不会改变行情。** `LakePriceLocator._describe_recent_index_minutes()`、`_describe_recent_stock_minutes()` 和 `_select_recent_minutes()` 继续使用 `latest_rows` 选目标，原 90／120 合成、股票复权和预热逻辑保持。该步无额外 SQL、文件扫描、持久化和配置。UI 当前首批和技术面补查上限已是 500，继续走现有请求，期望根数减少时仅由请求实际值决定。 [行情选择](../../src/foundation/clients/local_lake/technical_indicator_price_locator.py#L270) · [指数图](../../wealth/src/features/index-detail/controller/useIndexMinuteSeries.ts#L69) · [股票图](../../wealth/src/pages/stock-detail/StockDetailPage.tsx#L196) · [技术面](../../wealth/src/features/nine-turn/controller/useNineTurnSeriesRegistry.ts#L103)

**量化结构保护点。** 普通 `gold_query._read_window()` 取 DG 已生成事件以及画图用的同批 MACD。分钟预测和调试经过 `plan_minute_window()`，默认 500 根加 1,000 根用于建立状态，最多读 1,500 根。`history_source_signature()` 查文件签名，`_read_complete_history()` 另以 `max_rows` 构造真实 SQL 上界并检查超量。删除旧共用检查后核对两处仍能处理 1,500，且超 `max_rows`、无效时间窗和超分区的原行为有效。原识别、预测或调试代码无需修改。 [普通事件路径](../../src/biz/queries/wealth/market/index_detail_xxm/gold_query.py#L103) · [内部读数](../../src/biz/queries/wealth/market/index_detail_xxm/source.py#L245) · [签名及历史读取](../../src/foundation/clients/local_lake/major_index_mins_reader.py#L101)

### 14.3 预算、测试与退场条件

1. **接口和算子。** 在 [指数分钟 API 测试](../../tests/web/test_index_detail_minutes_api.py)、[股票分钟 API 测试](../../tests/web/test_stock_detail_minutes_api.py)、[指数分钟九转测试](../../tests/web/test_wealth_index_minute_nine_turn_api.py)及当时的股票分钟九转测试覆盖六条路由。当前股票分钟九转标记随合并接口回归，旧独立入口见[接口清退 LLD](technical-indicator-unused-http-retirement-low-level-design-v1.md)。省略、1、300、500 的实际 `latest_rows` 进入算子，501、0 和非整数走上述各自错误且调用计数为零。有 500 根有效数据的真实合同夹具取满，短样本单独验证实际根数，九转以匹配窗口和标记日期验收。保留普通和游标续页的范围、鉴权和错误合同。更新[指数算子测试](../../tests/foundation/technical_indicators/test_index_minutes_recent.py)、[股票算子测试](../../tests/foundation/technical_indicators/test_stock_minutes_recent.py)与实际 OpenAPI 验收，覆盖七频来源、90／120 合成、前复权、休市空页、跨日以及关闭能力和 Prod 的反例。
2. **保护性回归。** [基础读取器测试](../../tests/test_major_index_mins_reader.py)分别验证普通分页拒绝 501 和按原时间范围读取 1,500 根的签名、实际结果及边界。已有 10,000 根用例若实际验证的是分区预算，用隔离小预算和合法页大小触发同一分支，保留超量失败。执行[量化结构普通和调试路由测试](../../tests/web/test_wealth_index_detail_xxm_local_routes.py)、[下一根预测测试](../../tests/web/test_wealth_index_detail_xxm_forecast_api.py)和[离线审计工具测试](../../tests/test_index_minute_gold_audit.py)。删除仅服务被退场的 5,000／10,000 根回包分支的断言，保留实际响应体安全验证和数据对齐。
3. **资源与有界真实对照。** 沿现行设置读取单次正常、超限失败、取消、释放和同参重试，仓库默认工作含清理总时限为 8,000 毫秒，清理预留 2,000 毫秒，等待上限 2,000 毫秒，输入上限 1,500,000 根，文件上限 10,000 个，以运行配置为准。既有指数和股票普通分钟回包大小约束按各入口执行。正式 DG 只读选上证综指 `000001.SH` 与贵州茅台 `600519.SH` 的同一个已有行情截止日和 30 分钟。六条路由各测 500 根首批、已有数据时续页及 501 拒绝，合计 18 次 HTTP，其中最多 12 次行情读取。使用同日、同参的有效请求做对照，基线最多再读 12 次。另各选一个行情路由测一次读取中取消、一次同参重试，增加最多四次读数尝试。六路金额、时间、日期、指标及九转和游标逐项对照，记录请求 SQL 次数、各数据集路径数、目标及预热根数、响应大小和耗时。计数按请求区分选页、预热和重试，允许取消在原时限内释放且重试仅重做当批。若样本覆盖不足改用事先核实的有效截止日，记录替换原因和同等范围。 [现有资源配置](../../src/foundation/config/settings.py#L72) · [取消验收](../../tests/app/technical_indicators/test_execution_cancellation.py)
4. **退出门槛。** 同一候选版本完成 App、算子包、测试及文档交接后，复查源码和运行调用均无两个专用计算函数、外部 `output_limit`、三处旧常量或普通分钟的 10,000 根错误。确认普通分页各端无数据和显示能力下降、量化结构结果正常。更新[指数分钟 HTTP 合同](../../wealth/docs/pages/index-detail/index-detail-minutes-api-contract-v1.md)、[股票分钟 LLD](technical-indicator-stock-minute-low-level-design-v1.md)、[九转 LLD §11](technical-indicator-nine-turn-low-level-design-v1.md)现行合同引用，看齐旧验收的适用时间。

### 14.4 开工复核（2026-11-28）

按 CodeGraph 及源码复核六条 HTTP 路由、两个 App 接线、算子解析、历史签名和真实历史读取、离线审计及前端请求。关键依赖均有迁移位置和测试。普通分页固定上限与可配置的通用算子上限分别处理，原 DG 分频和功能配置保留。共用检查的删除以量化结构 1,500 根和原历史资源限制的回归保护。§14 的实施条件具备。§15–17 和指数日线九转退场按各自前置验收启动。代码变更、实施后的验收和发布均待后续阶段。

**开工基线复测。** 使用当前仓库算子源码、临时 Parquet 和隔离 SQLite／HTTP 测试，指数七频与旧游标、指数默认根数、股票分钟回包与旧游标、底层历史读取和签名等共 12 项通过。当前 `.venv` 直接加载的旧安装包缺少工作区已有的 `configuration.datasets`，复测用现行 `PYTHONPATH=packages/technical_indicators/src:.` 指向本次源码，环境及依赖未变更。实施后仍需按 §14.3 验证 500／501、新入口及量化结构 1,500 根。交付前核对运行服务加载的是经过验收的算子包和 App 版本。

<a id="minute-page-limit-audit"></a>

### 14.5 阶段 1 实施复核（2026-11-28）

沿六条 HTTP 路由和两个 App 调用点复核，默认值和 500 根上限在路由生效，`latest_rows` 传本次实际请求根数，`calculate_with_source()` 用原 DG 分频映射选源。直接调用也检查 500 根上限，普通 `calculate()`、日周月及未按根数的算子请求沿原解析方式。旧的分钟专用方法、业务传入的额度、旧分页常量和离线审计的大分页选项已清除。共用的指数请求解析只校验代码、周期、日期和游标。旧直读分页在入口校验根数，量化结构的签名和完整历史读取仍以自己的时间窗和预算执行。

在隔离 HTTP 应用中，用正式 DG 的上证综指 `000001.SH`、贵州茅台 `600519.SH`，截至 2026-11-17 的 30 分钟数据验收。应用运行真实路由、算子和 DG 读取，登录和证券身份使用隔离测试提供的身份。下表每个数字对依次为首批／续页，路径数按一次请求中登记的不同文件计算，SQL 次数为选取、校验、计算及结果读取的执行入口调用数。

| 接口 | SQL 调用数 | 分钟行情文件数 | 股票复权因子文件数 | 目标根数 | 预热根数 | 回包字节 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 指数 `/minutes` | 15／15 | 65／65 | — | 500／500 | 16／16 | 170,172／169,147 |
| 指数 `/minute-indicators` | 65／66 | 125／126 | — | 500／500 | 500／500 | 305,338／303,758 |
| 指数 `/minute-nine-turn` | 13／13 | 65／65 | — | 500／500 | 16／16 | 56,779／55,731 |
| 股票 `/minutes` | 55／56 | 125／126 | 126／127 | 500／500 | 500／500 | 327,675／337,161 |
| 股票 `/minute-indicators` | 47／48 | 125／126 | 126／127 | 500／500 | 500／500 | 158,779／158,983 |
| 股票 `/minute-nine-turn` | 19／19 | 65／65 | 66／66 | 500／500 | 16／16 | 58,010／54,535 |

基线为仅提交设计文档的 `a7c861222`。12 页的完整 JSON 校验值、字节数、SQL 入口调用数、文件数和预热根数一致。基线仪表在两次指数行情尝试中于计算返回后取错了统计对象。这两次计入读数预算。随后基线直接读取正式 DG 10 次，指数行情首批和续页用候选版实际取得的两份行情查询结果重放，基线仍运行原路由、选页、预热和组装。采样分区、行情查询和预热实现经代码确认一致。重放两页的行情 SQL 计数是逻辑调用次数。正常 12 次候选请求耗时约 70–1,521 毫秒，属本机单次样本。

六个 501 根请求产生零 SQL、零文件读取，按各自既有 HTTP 错误格式拒绝。两条行情路由在首个行情 SQL 返回后模拟断开，分别约 64 和 261 毫秒内结束请求并释放执行槽，无半页结果。使用同参数重试分别约 79 和 461 毫秒，结果与原首批一致。实际行情读取尝试按候选 12 次、基线 12 次、取消与重试 4 次执行。

定向回归 582 项通过，覆盖六条路由的默认、1／300／500 根、非法根数和 OpenAPI，七频与合成、前复权、v1 游标、5 MB 回包门禁、请求取消、日周月请求解析、普通和调试识别及下一根预测。真实合同的临时 Parquet 验证了股票和指数的足量 500 根，以及量化结构的签名、完整历史双读 1,500 根和原历史输入超限失败。用基线复现了一条已有的日线回归失败：该测试手工装配指数日线 GET 路由时未传入日线计算回调，量化结构断言已通过，随后调用 `/kline` 得到 500。另行扩大测试时发现 17 个基线算子测试收集错误，以及 18 个额外的 Prod 周月线测试在沙箱中无法创建隔离 PostgreSQL 的本机端口。这些结果未计入阶段 1 的通过数。

独立复核使用 CodeGraph 的 `codegraph_explore` 和 `codegraph_impact`，再逐个核对路由、依赖装配、历史读取、离线审计工具、前端调用和测试。阶段 1 的源码和隔离验收符合本节范围。现有服务进程加载的版本仍在实际切换时对照，无需为阶段 1 写入正式数据。

<a id="local-start-cleanup-lld"></a>

## 15. 阶段 2　本地起始日与股票历史边界

本步在 §14 验收通过后实施，落实[本地分钟方案 §7](technical-indicator-read-optimization-plan-v1.md#local-minute-end-and-count)、[本地股票日线 §8](technical-indicator-read-optimization-plan-v1.md#local-stock-daily-dg-history-boundary)和[公共迁移方案 §9](technical-indicator-read-optimization-plan-v1.md#remove-calculation-request-start)的本地部分。移除退出场景的 HTTP `startDate` 及业务补传。页大小、已有日期解释、股票复权基准、图层和指标清单按上一步的合同；本地数据仍从对应的 DG 已发布数据集读取。Prod 仍依赖的共享字段与分支等 §16、§17 处理。

### 15.1 六个普通分钟路由

| 位置 | 改动与退场保护 |
| --- | --- |
| [指数行情和指标](../../src/biz/api/wealth/market/index_detail_minutes.py#L37)、[指数分钟九转](../../src/biz/api/wealth/market/index_detail_minute_nine_turn.py#L44)、[股票行情和指标](../../src/biz/api/wealth/market/stock_detail_minutes.py#L23)、[股票分钟九转](../../src/biz/api/wealth/market/stock_detail_minute_nine_turn.py#L31) | 移除绑定、OpenAPI 声明、允许列表和向下传递。按下表校验原始查询键，所有含 `startDate` 的请求在调用 `run_page` 前拒绝。日线九转的独立接口此时按原合同供尚未切换的页面使用。 |
| [指数业务读取器](../../src/biz/queries/wealth/market/index_detail_minutes/index_minute_calculation_reader.py#L65) · [股票业务读取器](../../src/biz/queries/wealth/market/stock_detail_minutes/stock_minute_calculation_reader.py#L61) | 构造 `CalculationRequest` 时省略 `start`。股票删除用截止年倒推三个自然年的默认日期、与该逻辑相伴的年份校验、以及游标跨过旧下限就返回空页的判断。指数去掉基于已退出起日的提前返回。请求截止日的解析、未指定日期的默认和时区沿原合同。 |
| [股票分钟日期范围](../../src/foundation/clients/local_lake/technical_indicator_price_source.py#L109) · [DG 股票分钟 Silver 合同](../../lake_console/orchestrator/src/orchestrator/defs/run_contracts/stk_mins.py#L24) | `2014-01-01` 有 DG Silver 上游合同依据。用正式范围的有界文件核对首批支持日期及较老日期；只有正式合同及文件共同证明更早记录属于有效来源时，按有效覆盖范围调整已有读取下界。普通业务后端无需再传日期下界，DG 生产范围按其现行合同。股票读取原价分钟和股票复权因子的职责保留。 |
| [指数游标](../../src/foundation/clients/local_lake/major_index_mins_reader.py#L327) · [股票游标](../../src/biz/queries/wealth/market/stock_detail_minutes/stock_minute_calculation_reader.py#L79) | 普通分钟页使用原 v1 格式，写入的 `startDate` 槽位恒为 `null`。有效旧无起日起读游标继续可用，带起日的旧游标报现有参数错误。其余数据集、标的、频率、截止日和时间键继续校验。按游标时间减现有最小精度得下一批包含式截止时间。实际首条行情由 `observedStartDate` 或时间键表示。 |
| [指数客户端](../../wealth/src/features/index-detail/api/indexDetailApiClient.ts#L55) · [股票客户端](../../wealth/src/features/stock-detail/api/stockMinuteApiClient.ts) · [九转客户端](../../wealth/src/features/nine-turn/api/nineTurnApiClient.ts) | 去掉分钟请求类型和 URL 的 `startDate`。共享九转请求类型按日线与分钟现有周期区分，保留尚未退出的日线补查构造。页面现行请求只用截止日和根数。 |

| 本地接口 | 单独传入已退场的 `startDate` 时的响应和拒绝位置 |
| --- | --- |
| 指数 `/minutes`、`/minute-indicators` | `400 ID_REQUEST_INVALID`。从 `_ALLOWED_QUERY_PARAMS` 移除，由 `_validate_query_shape()` 拒绝。 |
| 股票 `/minutes`、`/minute-indicators` | `400 SM_REQUEST_INVALID`。两个 handler 在调用 `run_page` 前检查 `"startDate" in request.query_params`，走现有 `MinuteRequestError` 和 `_http_error()`。原有 `limit` 校验仍按 §14 返回 `422 validation_error`。其他未声明参数沿用当前处理。 |
| 指数、股票各自的 `/minute-nine-turn` | `400 NT_REQUEST_INVALID`。从各自的允许列表移除，由 `validate_query_shape()` 拒绝。 |

测试给其余查询项填合法值，分别传有效日期、空值、无效文本和重复 `startDate`，断言错误码，并记录 `run_page`、行情读取和算子调用次数均为零。合法请求继续验证原筛选、500 根上限与游标。股票分钟业务读取器停止引用 `MAX_YEAR_FILE_COUNT`。同名常量在 `build_stock_mins_qfq_paths()` 仍用于分年股票分钟前复权行情文件，交易助手有实际调用，保留该读数路径。 [交易助手分钟读取器](../../src/foundation/clients/local_lake/stock_rule_minute_reader.py#L41)

### 15.2 本地股票日线、指数周线和月线

| 位置 | 改动与退场保护 |
| --- | --- |
| [股票日 K 路由](../../src/biz/api/wealth/market/stock_detail.py#L86) · [日线请求准备](../../src/biz/queries/wealth/market/stock_detail/stock_detail_query_service.py#L154) · [股票日线服务](../../src/biz/services/wealth/market/stock_detail/stock_daily_kline_service.py#L60) | 本地普通、调试日 K 去掉显式起始日。移除 `resolve_kline_input()` 的本地按页补 `security.list_date`，以及 `prepare_recent()` 因这个起点提前转空页的代码。将 `build_recent_calculation_request()` 直接改为 `end + latest_rows`。依据 DG 实际可用历史，不为确定读到头另查上市日、退市日、停牌或交易日历。标的身份和页面使用的市场日期按原读取。Prod 旧版选页此步继续使用其原输入。 |
| [DG 日线取数](../../src/foundation/clients/local_lake/technical_indicator_price_locator.py#L516) · [预期位置](../../src/foundation/clients/local_lake/technical_indicator_price_source.py#L272) | 读取器从截止日倒序取当前股票实际行情，最近 500 根与预热共用一次选择。有 500 根取足。可用历史到头只有 3 根则返回 3 根并结束。即使 DG 第一根晚于上市日也用该边界，恰好 500 根时仅在有更早有效行情才给游标。行情文件不可读、字段和复权因子错误按原合同区分。 |
| [指数普通与调试日 K 共用入口](../../src/biz/api/wealth/market/index_detail.py#L168) · [指数周月线接线](../../src/app/dependencies/index_period_technical_indicators.py#L31) · [周月线取数](../../src/biz/queries/wealth/market/index_detail/index_detail_period_kline_query_service.py#L45) | 本地 `period=week/month` 与已迁移的日线一样拒绝显式 `startDate`，保留 Prod 旧入口直到 §16。本地只把实际截止日和根数交给 `calculate_with_source()`，DG `_describe_recent_index_period()` 按现有周期成品、收盘日、游标和缺口规则返回同一批。自然周期开始日仍用于周月 K 的身份与显示。前端类型逐周期描述，由 `useIndexPeriodSeries()` 保持当前首批、续页和重试。 |

1. **股票日线入口。** 普通和调试共用 `get_stock_detail_kline()`，调试由 `debug=1` 进入。按 `build_router(local=...)` 的环境和 `period=day` 判断拒绝范围，省略周期按 `day`。在构造 `StockDailyKlineRequest` 及调用 `backend.response()` 前检查被退场的查询键。传可解析的日期，本地返回现有业务参数错误 `400 400001`。因为同一个路由的日期绑定继续供 Prod 使用，空值或无效日期在日期绑定处按现有 `422 validation_error` 拒绝。两种错误均在排队、读取行情和计算前发生。Prod 股票日线继续解析并使用有效的 `startDate`，股票周月线沿用既有校验。首批和续页仍用 `tradeDate` 作为页面锚点，以 `endDate` 为本次截止日。 `tradeDate` 不用于限制算子的历史读取。 [共用参数绑定](../../src/biz/api/wealth/market/stock_detail.py#L84) · [现有参数错误和分页入口](../../src/app/dependencies/stock_daily_technical_indicators.py#L68)
2. **指数周月线入口。** 本地普通 `/kline` 和 `/debug/kline` 经 `query_kline_response()` 共用允许列表。仅在 Prod 允许列表保留 `startDate`。本地普通、调试周月线均在解析日期和调用 `run_index_period_kline()` 前拒绝该键，含空值、无效或重复值，返回 `400 ID_REQUEST_INVALID`。两个本地 OpenAPI 条目移除 `startDate` 参数声明。Prod 普通和调试仍接受当前请求并使用其起始日。本地“近期页”计算回调只收 `end + latest_rows`，保留 Prod 计算回调的原首尾日期，避免更改共用周月日期校验和展示。 [指数调试入口](../../src/biz/api/wealth/market/index_detail_debug.py#L48) · [本地和 Prod 回调](../../src/app/dependencies/index_period_technical_indicators.py#L39)

### 15.3 对照和退场条件

**隔离回归。**

1. 六个分钟路由复用 §14 的 HTTP 和真实文件夹具。首批、续页都抓取算子请求，确认 `start is None`、`latest_rows` 等于本次请求根数。针对行情、指标和九转各自的 v1 游标，验证旧游标的起始日槽为 `null` 时能续页，有日期的旧游标按各路由当前参数错误拒绝。断言续页最后一根的时间严格早于上一页第一根，`meta.startDate` 为 `null`，仅在有更早行情时返回新游标。股票分钟用 2024 年起的旧三年范围内 499 根、范围前一根的夹具验证以 2026 年为截止年能取满 500 根，并单独验证历史不足时的实际根数。90／120 分钟按合成后的根数验收，复权、指标和九转按该批日期时间核对。
2. 在[股票日线集成测试](../../tests/app/technical_indicators/test_stock_daily_source_repair.py#L377)内，增加两个按正式 DG 字段和日期类型构造的样本。零行情样本用已存在的股票身份、有效的页面日期和仍有其他股票行的行情分区，被请求的股票在所有样本分区均无行情。测试须进入实际按根数读取，回 `200 EMPTY`、空行情和空九转，分页回包的 `nextEndDate` 为 `null`。三根样本为目标股票提供恰好三天行情和有效复权因子，基础信息中的上市日早于第一根样本行情。请求 500 根，恰好返回这三个实际日期和空游标。现有上市日前截止用例保留结果合同，现有显式 `startDate` 的成功用例改为拒绝。现有夹具只记录非空计算结果，零行情测试另外抓取实际算子请求和读取调用，证明空页经过真实取数。扩展满 500 根且有或无更早一根的游标用例，以及文件缺失、字段或复权因子错误的用例。测试记录实际传给算子的 `start`、行情 SQL 与每次查询包含的路径。已经用于标的校验和 `pageContext` 的基础信息、交易日历仍走原入口。为判断历史到头额外读取股票存续、停牌和交易日历的次数均为零。
3. 在[指数周月线 API 回归](../../tests/web/test_wealth_index_detail_weekly_monthly_api.py#L197)中，本地和 Prod 分别保留现有真实合同夹具。本地普通和调试各验证拒绝 `startDate`，并抓取无起始日的算子参数。原“用起日限定到缺失版本再返回缺数”用例，通过保留同一个回查截止日及缺版本夹具复现真正的数据缺口。Prod 保留显式区间成功用例和原参数错误。首批、续页、空页、上周或上月的最后实际交易日、当期未完成和原重试均验收。用已经改过的[本地指数日线](#stage-2-read-acceptance)作保护性回归。

**正式 DG 只读对照。** 使用隔离 HTTP 应用，基线为阶段 1 提交 `77ca74373`，候选为阶段 2 实现。两版按同一顺序执行以下请求，每个标的及频率的首批和续页各一次。续页使用该版本首批真实返回的游标，只有确认有下一页时才请求。

| 样本和请求 | 首批、续页及每版本最多读数次数 |
| --- | --- |
| 上证综指 `000001.SH`、贵州茅台 `600519.SH`，截至 2026-11-17 的 30 分钟 | 复用 §14.5 的三个指数分钟、三个股票分钟接口，按 500 根取首批和续页，最多 `6 × 2 = 12` 次。 |
| 贵州茅台 `600519.SH`，截至 2026-11-17 的 90、120 分钟 | 各用 `/minutes` 请求 500 根首批和续页，最多 `2 × 2 = 4` 次。频率和日期来自[原合成验收](technical-indicator-stock-minute-low-level-design-v1.md#stock-minute-phase-three-acceptance)。 |
| 贵州茅台 `600519.SH` 股票日线 | 固定 `tradeDate=2026-11-17`，首批 `endDate=2026-11-17`，续页用 `nextEndDate`，两次均请求 500 根，共最多 2 次。 |
| `301308.SZ` 股票日线短页 | `tradeDate=endDate=2022-08-09`，请求 500 根，预期回 2022-08-05、08-08、08-09 三根并结束，共 1 次。开工审计对四个指定交易日核对了 DG 股票 Silver 日线，2022-08-04 无该股行，其后三个日期各一行且复权因子有效。股票基础信息用于核实样本选择，验收时从实际回包判断 DG 的历史边界。 |
| 上证综指 `000001.SH` 指数周、月线 | 复用 [§10 的已验收样本](#stage-3-read-acceptance)，截至 2026-11-23。周线 500 根、月线 100 根，各做首批和续页，最多 `2 × 2 = 4` 次。月线使用已有的 100 根样本以实际取得下一页。 |

正常对照上限为每个版本 `12 + 4 + 2 + 1 + 4 = 23` 次读取。另在候选版选贵州茅台 120 分钟首批和 `301308.SZ` 日线短页各做一次读取中取消，再各同参重试一次，最多增加 `2 × (1 + 1) = 4` 次。整轮正式 DG 读取尝试共最多 `23 + 23 + 4 = 50` 次，已进入行情读取的失败或取消也计数。一次请求内的实际 SQL 次数、路径数和行情根数单独统计。退场参数、非法游标、三年边界及真正零行情的用例在隔离夹具中完成。开工审计按 DG 股票 Silver 分钟合同核对五种基础频率，2014-01-02、2023-12-29、2024-01-02 的指定分区文件均存在，2013-12-31 指定分区文件未见。该目录抽查确认用于本轮的边界证据，历史到头的正式性能对照由上表的短页承担。 [DG 合同起点](../../lake_console/orchestrator/src/orchestrator/defs/run_contracts/stk_mins.py#L24)

每次成功请求对比行情时间、四价、量额、指标、九转、状态和游标，区分保持一致的普通页与按新历史边界允许新增的有效行情。记录每条行情 SQL 涉及的路径、总 SQL 次数、行情和股票复权因子各自的不同文件数、目标及预热根数、耗时和回包大小。去掉日期下限后，稀疏标的为取足根数或到头可能需要继续向前读更多分区，实际增加量在基线和候选之间逐次对照。沿用 §14.3 的单请求配置。按仓库默认，工作与清理合计 8,000 毫秒，其中清理预留 2,000 毫秒，等待上限 2,000 毫秒，算子输入上限 1,500,000 根，文件上限 10,000 个。实际以运行配置为准。取消须在该执行控制内释放资源并交回执行槽。同参重试使用原截止日和游标，只重算本批。若短页或空页候选超出现有预算，保留实际读取和耗时证据，定位具体开销后复核阶段 2，不能靠补传上市日、重新限制三年或临时抬高预算通过。

### 15.4 开工复核（2026-11-28）

阶段 1 已提交 `77ca74373`。开工审计用 CodeGraph 和源码核对了本地六条分钟路由、股票日线、指数周月线、游标、前端请求和共享 Prod 入口。基线复跑 163 项通过，其中 8 项用隔离 PostgreSQL 覆盖本地和 Prod 指数周月线。§15.1–15.3 已确定拒绝方式、历史样本和只读预算，具备阶段 2 实施条件。完成后按首批与续页的实际算子参数逐项核对，六条分钟、本地股票日线与指数周月线均须省略 `CalculationRequest.start`，随后才能进入 Prod 迁移。阶段 2 实现与候选验收待执行。

<a id="local-start-cleanup-audit"></a>

### 15.5 实施复核（2026-11-28）

使用 CodeGraph 的调用链和影响面查询后，再按源码和运行观测复核。六条本地分钟路由的 OpenAPI 和前端分钟请求已移除 `startDate`。传有效日期、空值、无效文本和重复键均按 §15.1 拒绝，排队和算子调用为零。含日期的旧游标拒绝，原来起日槽为 `null` 的 v1 游标能正常续取。股票分钟隔离样本按 2026 年截止，取到旧三年范围之前的一根，共 500 根。交易助手的分年文件路径与日线九转补查继续通过原入口。

股票日线首批和续页只根据截止日和根数交给算子取数。隔离样本的零行情、三根、恰好 500 根及 501 根分别按实际行情返回空页、短页和正确游标，复权基准及原错误合同有回归。指数周月线普通、调试的本地请求拒绝起始日，隔离 PostgreSQL 复测覆盖同一路由的 Prod 区间请求。正式候选每次抓到的 `CalculationRequest.start` 都是 `None`。公共字段仍供现行 Prod 区间调用。

正式 DG 隔离 HTTP 路由共完成候选 23 次正常读取和 4 次取消、重试。鉴权与股票独立分钟九转的证券身份在隔离应用中提供，股票日 K 的身份、交易日历、行情与股票复权因子使用实际 DG。主要读数如下。文件数为执行中登记的不同文件路径，SQL 数为算子执行入口调用次数，行情 SQL 单列。

| 候选样本（首批／续页） | 目标／预热根数 | 行情 SQL | SQL 调用总数 | 行情文件 | 股票复权因子文件 | 回包字节 |
| --- | --- | --- | --- | --- | --- | --- |
| 指数 30 分钟，行情／指标／九转 | 每页目标 500，预热分别为 16、500、16 | 1／1、1／2、1／1 | 15／15、65／66、13／13 | 65／65、125／126、65／65 | — | 170,172／169,147、305,338／303,758、56,779／55,731 |
| 股票 30 分钟，行情／指标／九转 | 每页目标 500，预热分别为 500、500、16 | 1／2、1／2、1／1 | 55／56、47／48、19／19 | 125／126、125／126、65／65 | 126／127、126／127、66／66 | 327,675／337,161、158,779／158,983、58,010／54,535 |
| 股票 90、120 分钟行情 | 每页 500／500 | 1／1、1／2 | 55／55、55／56 | 334／334、500／501 | 335／335、501／501 | 335,586／340,932、335,842／344,449 |
| 贵州茅台日线 | 每页 500／500 | 2／2 | 91／91 | 1,000／1,000 | 1,001／1,001 | 454,821／460,576 |
| `301308.SZ` 日线 | 3／0，无续页 | 6 → 5（基线 → 候选） | 91 → 90 | 2,095 | 4 | 3,034 |
| 上证综指周、月线 | 周线每页 500／500，月线首批 100／325、续页 100／225 | 各页 1 | 70／70、66／66 | 各页 1 | — | 339,690／334,852、68,084／67,138 |

贵州茅台日线首批与续页各读取 500 份股票每日指标文件，短页读取 3 份。普通候选样本约 75–2,873 毫秒，回包约 3–461 KB。短页正常回 2022-08-05、08-08、08-09，空游标。两个取消请求在首条行情 SQL 返回后注入断开，整次约 1,218 和 247 毫秒，未发送行情回包且执行槽清零。原参重试约 1,462 和 1,409 毫秒，与本轮首批结果一致。

周月线成品更新了原 2026-11-23 的当期版本，两次原定基线请求均报已发布范围内缺数，计入正式行情读取次数。对照改用文件内现有的 2026-11-27 截止日。临时回放采集将周线与月线写入同一文件，只恢复了月线。管理员随后批准补读一次基线上证周线续页，实际使用该版本首批返回的截止日 2017-02-17，补读得到 500 根，回包、SQL 次数、行情文件数与候选一致。整轮实际使用 51 次正式行情读取，包括基线 24 次中的两次缺数、候选正常读取 23 次及取消和重试 4 次。

23 个有效回包完成对照，22 个直接从正式 DG 取得，月线续页用候选读取的同一批周期行情重放基线并核对，未再读取该行情文件。行情、指标、九转、状态和游标均一致，页面生成时间随请求生成。除 `301308.SZ` 短页少一次行情 SQL，其余可比的 SQL 次数和文件数一致。分钟及股票日线的行情 SQL 批次之间无重叠，短页基线和候选分别分 6 批和 5 批处理同一批 2,095 个文件。

后端定向回归合计 459 项通过，其中 16 项在隔离 PostgreSQL 中覆盖本地与 Prod 指数周月线。前端 88 项回归、TypeScript 检查、Python 静态检查、文档完整性和差异检查通过。阶段 2 的实现和独立复核符合 §15.1–15.3 的约定，实际只读验收包含管理员批准的补读。

<a id="prod-recent-kline-lld"></a>

## 16. 阶段 3　Prod 选页和算子输入统一

### 16.1 依赖和实现位置

阶段 2 已在 `481b69165` 交付。阶段 3 的开工基线按 §16.3 冻结。`CalculationRequestParser.parse()` 为 `prod_pg` 的 `stock_daily`、`index_daily`、`index_weekly` 和 `index_monthly` 启用 `latest_rows`，仍按各数据源已有的标的、周期和复权能力处理。业务传现行规则得出的 `end` 和期望根数 `latest_rows`。这四条业务接线传出的 `start` 为空，公共字段及其余旧区间能力的清理归 §17。HTTP 起始日按 §16.2 退场。 [请求解析](../../packages/technical_indicators/src/goldenshare_technical_indicators/request_parser.py#L61) · [数据源支持范围](../../src/foundation/clients/technical_indicator_stock_daily.py#L33)

**会话与数据交接。** 当前 Prod 业务用 `open_technical_indicator_read_session()` 先选出本页行情或交易日，再把首尾日期交给算子。算子通过 `SourceReadContext.open_postgres()` 开自己的会话读数。改造后，App 的会话只处理证券身份、页面日期上下文和已有默认截止日所需的独立日行情，取完即关闭，由业务调用 `calculate_with_source()`。行情读取由 `PostgresTechnicalIndicatorPriceSource._connection()` 建立的 `REPEATABLE READ, READ ONLY` 事务负责，定位本页、读取预热、核对日历与缺数和读取与这批行情绑定的辅助字段、复权因子均在其中完成。`SourceReadContext` 按请求持有所选行情，`open()` 按既有 schema、升序和批大小交付已选批次。`SourceReadFacts` 和计算结果带回已经取出的业务字段、实际日期和游标所需信息，Biz 只组装回包。读取范围执行已有输出、输入和内存配置，无跨请求缓存。 [App 会话](../../src/app/runtime/technical_indicators/read_session.py#L15) · [PostgreSQL 读取器](../../src/foundation/clients/technical_indicator_postgres.py#L108) · [请求读取上下文](../../packages/technical_indicators/src/goldenshare_technical_indicators/sources/read_context.py#L43) · [结果交接](../../packages/technical_indicators/src/goldenshare_technical_indicators/service.py#L85)

数据库查询继续使用当前 `ExecutionControl`、剩余时限设置的 `statement_timeout` 和算子读取器已有的取消回调。正常、空页、查询失败或请求取消，均由算子按现有清理路径关闭流、释放保留批次、回滚只读事务并归还连接。App 只关闭自己开启的业务会话。失败无半页回包。重试由现有调用方使用同一截止日和根数重新请求，新请求重新建立自己的事务。 [超时与取消](../../src/foundation/clients/technical_indicator_postgres.py#L48) · [输入会话清理](../../packages/technical_indicators/src/goldenshare_technical_indicators/sources/session.py#L331)

| 当前实际调用 | 改造及保留的能力 |
| --- | --- |
| [Prod 股票 `StockDailyKlineAppBackend.work()`](../../src/app/dependencies/stock_daily_technical_indicators.py#L107) → [股票日线行情查询](../../src/biz/queries/wealth/market/stock_detail/stock_detail_query.py#L79) → [按首尾构造算子请求](../../src/biz/services/wealth/market/stock_detail/stock_daily_kline_calculations.py#L71) | App 先 `resolve_kline_input()`，再用 `build_recent_calculation_request()` 计算。PostgreSQL 按证券代码和 `trade_date <= end` 倒序取最近 N 根实际行情，目标及所需预热的四价、量额从 `core_serving.equity_daily_bar` 一次取得，目标行情同时取得昨收和涨跌。按目标日期在同一事务查询 `core_serving.equity_daily_basic` 的换手率、量比，经 `TargetBarFacts` 的可空字段交给业务。每日指标缺值仍回 `null`，行情保留。`prepare_basis()` 和 `prepare_factors()` 保持 `core.equity_adj_factor` 的最新基准和实际日期因子各自的含义。`with_kline_page()` 和 `assemble()` 消费同一批目标及计算结果，保持当前前复权、量价单位、九转、四轨和调试回包。 |
| [上证日线业务选页](../../src/biz/queries/wealth/market/index_detail/index_detail_kline_query_service.py#L221) → [交易日历选页](../../src/biz/queries/wealth/market/context/market_page_context_query.py#L70) → [按首尾算子](../../src/app/dependencies/index_daily_technical_indicators.py#L52) → 回查同一批量额及昨收 | App 复用 `resolve_context()` 得出原 `pageContext`，上证走算子时将开市日或休市日的前一开市日作为算子截止日。保留无有效截止日的原空页行为。读取器在该截止日下按 SSE 交易日历选最近 N 个应有交易日，并用这些日期匹配 `core_serving.index_daily_serving` 的价格及展示字段。页面目标日期下界沿用 App 现有 `_PROD_SOURCE_ORIGIN`（`2010-01-04`）。更早行情可用于预热，算子检查日历的下界仍沿用读取器的 `PROD_INDEX_DAILY_ORIGIN`（`1991-07-15`）。把前一个日期限制在目标窗口，后一个日期用在原历史校验范围。缺任何目标交易日行情按原错误处理。`meta.endDate` 仍取业务 `context.trade_date`。沿原满页和日历 `pretrade_date` 规则输出 `nextEndDate`，核对刚好翻到页面起点及请求起点前的空页。量额、昨收、涨跌直接复用已选行，去掉 `_read_sse_auxiliary()` 回查。 |
| [指数周月线 `read_page()` 与 `query_period_kline()`](../../src/biz/queries/wealth/market/index_detail/index_detail_period_kline_query_service.py#L45) → [PostgreSQL 选页](../../src/foundation/clients/technical_indicator_postgres.py#L82) → [按首尾算子](../../src/app/dependencies/index_period_technical_indicators.py#L39) | App 先保留原身份、日历上下文和截止日解析，省略截止日仍用 `load_latest_quote()` 取得独立日行情的实际日期。`_PostgresPriceLocator._describe_index_period()` 按 `period_start_date <= end` 且 `trade_date <= end` 倒序选页，从 `core_serving.index_weekly_serving` 或 `core_serving.index_monthly_serving` 取价格、量额和辅助字段。第 N+1 根若存在，以其实际截止日给出下一页，且有预热需求时复用为第一根预热；其余预热按现有规划补齐。回传原本由 `index_period_boundary()` 补查的最早可用周期和最新发布截止日，`read_page()` 继续判断合法空页、延迟及已发布范围缺数。区分请求截止日与已选周期的实际截止日，用实际周期窗口做原日历和行情对齐校验，继续拒绝历史缺口和日期错位。请求当周或当月尚未完成、源只有后来版本时按旧链路判断空页、延迟或错误，不能把未来版本当成本页成品。`query_period_kline()` 使用同批结果、周期键和实际收盘日，保持原 `nextEndDate` 和量价换算。 |

**Prod 股票日线的日期与状态。** `expected_positions()` 的按根数分支以 `selection.read_start` 至 `selection.target_end` 核对已选行情和预热，沿用交易日历、存续及全日停牌规则。旧 `min(requirement.start, selection.read_start)` 依赖区间请求，不能直接用于 `start=None`。回包状态仍用业务请求截止日与本页最后一根实际行情日期比较。有行情且末根早于请求截止日时，例如当天行情尚未发布，返回本页行情和 `DELAYED`。页内或预热区间中间缺本应有的行情仍报错。有效窗口空页保留 `EMPTY`，空选页无需执行行情区间校验、预热或股票复权因子读取。Prod 保留通过更早的 `endDate + limit` 请求一批历史的能力，沿用 `StockKlineMetaDto`。`nextEndDate` 和股票日线图向左自动翻页仍是本地能力。 [原按实际首尾计算](../../src/biz/services/wealth/market/stock_detail/stock_daily_kline_calculations.py#L71) · [原日期校验](../../src/foundation/clients/technical_indicator_postgres.py#L153) · [状态处理](../../src/biz/services/wealth/market/stock_detail/stock_detail_field_mapper.py#L49) · [回包类型](../../src/biz/schemas/wealth/market/stock_detail.py#L187) · [页面启用条件](../../wealth/src/pages/stock-detail/StockDetailPage.tsx#L140)

**上证日线的算子清单和组装。** `index_daily_calculations()` 和 `_split_daily_results()` 分别按业务指定价格、九转的计算及必有字段。用 `calculate_with_source()` 返回的 `price` 和同批 `TargetBarFacts` 替换直接调用内部计算接口取得四价的做法。Prod 上证使用价格、现有常用指标和趋势通道，沿用现有量额换算、调试投影及无九转属性的日 K 回包。本地指数仍同时请求价格和九转。Prod 指数日 K 随页增加九转归阶段 5。 [请求装配](../../src/app/dependencies/index_daily_technical_indicators.py#L52) · [清单定义](../../src/biz/services/wealth/market/index_detail/index_kline_calculations.py#L19) · [结果校验和组装](../../src/biz/services/wealth/market/index_detail/index_daily_kline_service.py#L50) · [九转阶段 5](technical-indicator-nine-turn-low-level-design-v1.md#index-daily-nine-turn-stage-5)

**同批复用与退场。** 读取器把探测日期或边界键与行情值分开计数，已取出的目标和预热行情值直接交付，不再按选定日期从行情表重读。用于续页探测的行也用于预热时，复用已经读取的行。股票身份、独立每日指标以及默认日期所需的指数日行情按原职责读取。候选把四条业务入口一次切到按根数的接线，确认引用后清理仅服务这些入口的旧首尾构造、股票日线选页、上证业务日历选页及辅助行情回查、指数周月线业务选页与边界查询。对照通过后才算完成退场。对照使用旧提交运行，无需在候选保留旧入口分支。公共按起止日期分支的移除归 §17。 [原股票查询](../../src/biz/queries/wealth/market/stock_detail/stock_detail_query.py#L79) · [原指数读取方法](../../src/foundation/clients/technical_indicator_postgres.py#L82)

<a id="prod-kline-start-date-retirement"></a>

### 16.2 股票、指数 K 线 HTTP 起始日退场规则

股票和指数的 K 线请求统一按截止日选取行情，分页按期望根数取历史。本地与 Prod、普通与调试入口均拒绝 `startDate`，包含 Prod 指数成品日 K。同名 `meta.startDate` 属于既有回包字段，维持可空类型，退场后回 `null`。管理员已确认无受支持的起始日调用方，阶段 3 的调用方核对用于清理残余请求字段和测试。

| 路径 | 切换时的参数处理 |
| --- | --- |
| [股票 `/stock-detail/kline` 共用入口](../../src/biz/api/wealth/market/stock_detail.py#L86)，日、周、月线及 `debug=1` | 移除 `get_stock_detail_kline()` 的 `startDate` 绑定和 OpenAPI 声明，检查原始查询键，按现有股票参数错误返回 `400 / 400001`。在业务请求构造、排队和取数前拒绝。`tradeDate` 仍是页面日期锚点，`endDate` 是请求截止日，周线页大小和月线整段历史行为按原合同。 |
| [指数普通 `/kline`](../../src/biz/api/wealth/market/index_detail.py#L137) 和 [调试 `/debug/kline`](../../src/biz/api/wealth/market/index_detail_debug.py#L48)，日、周、月线 | 两个路由均移除输入绑定和 OpenAPI 声明。`query_kline_response()` 从共用允许列表移除 `startDate`，在日期解析、算子和成品分流前按现有规则返回 `400 / ID_REQUEST_INVALID`。日、周、月线和调试、普通都走同一个拒绝位置。 |
| [Prod 指数成品日 K 查询](../../src/biz/queries/wealth/market/index_detail/index_detail_query.py#L229)，包括其他指数日线和上证 `501–2,000` 根 | `IndexDetailKlineQueryService` 以标的、截止日和根数调用 `IndexDetailQuery.load_kline_rows()`。移除该查询的 `start_date` 入参和 `IndexFactorPro.trade_date >= start_date` 条件，按 `trade_date <= end_date` 倒序限量查 `core_serving.index_factor_pro`，再升序回包。原上限为 2,000 根，数据状态和现有回包规则继续有效。 |
| [股票 K 线客户端](../../wealth/src/features/stock-detail/api/stockDetailApiClient.ts#L52) · [指数普通客户端](../../wealth/src/features/index-detail/api/indexDetailApiClient.ts#L35) · [指数调试客户端](../../wealth/src/features/index-detail/debug/apiClient.ts#L18) | 从 K 线请求类型和查询串构造中清理 `startDate`，调试客户端使用相同的请求类型。回包类型中的可空 `meta.startDate` 继续提供。指数独立日线九转的页面补查按已确认的阶段 5–7 完成同页返回、切换和退场。 |

隔离回归为各入口使用合法的其它参数，分别覆盖省略 `startDate`、有效日期、空值、无效文本和重复键。带键的请求断言对应错误码，行情读表和算子调用均为零。正常请求验证两端 OpenAPI 中 K 线入参无 `startDate`，输出 `meta.startDate` 为 `null`。用 [指数日 K 路由回归](../../tests/web/test_wealth_index_detail_api.py) 核对一个非上证成品标的，以及上证 `500`、`501`、`2,000` 根分流。把现有依赖起始日得到短页的用例改用截止日和根数构造，比较 K 线日期、数量、状态和字段。成品分支的新增参数与分流验证使用隔离样本，正式只读样本范围按 §16.3 执行。

这里的退场范围限 K 线接口。独立指数日线九转和量化结构的时间参数分别由现有路由处理，独立日线九转按阶段 5–7 接入、切换、退场。股票周月线沿用当前成品来源、周线续页和月线整段回包。 [独立九转入口](https://github.com/chiuser/goldenshare/blob/dcb79bad0299a3a11403606328267edb3b27c24e/src/biz/api/wealth/market/index_detail_nine_turn.py) · [量化结构入口](../../src/biz/api/wealth/market/index_detail_xxm.py) · [股票周月线验收](technical-indicator-stock-period-low-level-design-v1.md#stock-period-phase-three-acceptance)

<a id="prod-kline-baseline-acceptance"></a>

### 16.3 开工前和退场前的对照

**开工前冻结旧版。** 使用阶段 2 交付提交 `481b69165` 的本地隔离 HTTP 应用，运行原 Prod 路由和算子接线。正式行情使用现有获准的只读连接，身份用隔离环境。先核对实际来源和连接的读权限，范围限四条链路所需的行情、身份、交易日历、停牌、股票每日指标和股票复权因子。逐次保存参数、HTTP 状态、回包及 SQL 次数。§13 是较早版本的 SQL 对照，用来选择首批样本。§13 为测量设置的临时日期过滤不用作阶段 3 的行情限制，续页日期以旧版实际回包为准。完成正式只读基线后开始编码。 [实际基线和对照](#prod-kline-stage3-audit)

| 正式只读路径 | 首批参数（沿用 §13 样本） | 后续请求 |
| --- | --- | --- |
| 贵州茅台 `600519.SH` 日线 | `tradeDate=2026-11-23`，`endDate=2026-11-23`，`limit=500`，前复权 | 更早截止日、无游标的回包合同在隔离 PostgreSQL 对照。 |
| 上证综指 `000001.SH` 日线 | `endDate=2026-11-17`，`limit=500` | 用旧版实际 `meta.nextEndDate` 作为截止日，根数相同。 |
| 上证综指 `000001.SH` 周线 | `endDate=2026-11-20`，`limit=500` | 用旧版实际 `meta.nextEndDate` 作为截止日，根数相同。 |
| 上证综指 `000001.SH` 月线 | `endDate=2026-10-31`，`limit=100` | 用旧版实际 `meta.nextEndDate` 作为截止日，根数相同。 |

**正式读取预算与对照。** 正常请求每个版本最多 7 次，即四个首批和最多三个由旧版返回游标的续页。候选另选一次日线和一次周期请求，各做一次读数中取消及同参重试，最多增加 4 次读数尝试。旧版、候选和取消重试原定合计最多 18 次正式行情读取尝试。失败或取消计入预算，管理员批准的四次补测见 §16.4。若发布版本变化导致样本失去同参可比性，记录差异和已用次数。补读必须在同样的标的、窗口范围和剩余预算内，缺少有效基线则暂停并记录，不能用相邻日期的回包证明通过。普通接口用上述正式样本，调试和成品分流用隔离环境。逐页核对日期、根数、四价、量额、指标、趋势通道、股票九转、状态、错误及游标。请求生成时间单列，会话状态按各自生成时间及旧版规则核对。记录实际业务 SQL 次数，事务设置和超时命令单列。记录目标、预热及仅供探测的根数和重复交付情况，SQL 次数、交付根数和磁盘扫描行数分别表述。沿用现有资源配置及 PostgreSQL 查询时限。取消后检查请求在原清理时限内退出、无成功回包、事务和执行槽释放。重试只查同一批。 [现有资源配置](../../src/foundation/config/settings.py#L72) · [取消测试](../../tests/app/technical_indicators/test_execution_cancellation.py)

**隔离回归与独立验收。** 沿用真实模型和隔离 PostgreSQL 验证四条路径的正常和调试回包，检查实际进入算子的 `end`、`latest_rows` 及 `start=None`。股票覆盖 `READY`、合法 `DELAYED`、`EMPTY`、全日停牌、缺股票每日指标和缺应有行情。比较两个不同截止日的 K 线，检查 Prod 无 `nextEndDate`。上证日线覆盖默认截止日、休市日、页面起点两侧的日期、满页游标和应有日缺价。指数周月线覆盖未完成期、只有后发版本、已发布范围缺数、日期错位、短页及无下一批。用连接和 SQL 记录验证行情及与本批绑定的校验读取使用同一只读可重复读事务，从选页到计算交付每根目标和预热行情值只取一次。用隔离数据在选页后更新或插入行情，验证本请求仍使用原批，下一次请求读取新结果。`/page-init` 和 `/kline` 按原业务分工核对读取。测试同时核对本地 K 线、股票周月线及 §16.2 的请求退场。独立复查新接线、旧调用方的删除条件、正式对照和隔离回归，四条路径全部通过后才可进入 §17。 [股票日线集成](../../tests/app/technical_indicators/test_stock_daily_integration.py) · [Prod 上证测试](../../tests/app/technical_indicators/test_index_daily_prod_trend_channel.py) · [指数周月 API](../../tests/web/test_wealth_index_detail_weekly_monthly_api.py) · [隔离 PostgreSQL 快照测试](../../tests/foundation/technical_indicators/test_stage_b_index_period.py#L258)

<a id="prod-kline-stage3-audit"></a>

### 16.4 真实 Prod 基线与候选对照（2026-11-28）

方案和 LLD 先提交为 `1405bcf5c`。使用 `481b69165` 的旧代码、隔离身份和现有 Web PostgreSQL 连接采集基线。连接确认事务只读及所需关系可读。四个首批和三个续页均 HTTP 200，实际日期与算子结果逐根对齐，续页与上一页不重叠。候选仍用相同请求。表中 SQL 次数记录实际涉及业务关系的语句，连接及超时设置单列。

| 请求 | 实际首末日期 | 目标＋预热根数 | 业务 SQL，旧 → 新 |
| --- | --- | ---: | ---: |
| 贵州茅台日线首批 | 2024-11-01 至 2026-11-23 | 500＋500 | 11 → 10 |
| 上证日线首批 | 2024-10-28 至 2026-11-17 | 500＋500 | 7 → 6 |
| 上证日线续页 | 2022-09-28 至 2024-10-25 | 500＋500 | 7 → 6 |
| 上证周线首批 | 2017-02-17 至 2026-11-20 | 500＋500 | 10 → 7 |
| 上证周线续页 | 2007-05-11 至 2017-02-10 | 500＋500 | 10 → 7 |
| 上证月线首批 | 2018-07-31 至 2026-10-30 | 100＋324 | 10 → 7 |
| 上证月线续页 | 2010-03-31 至 2018-06-29 | 100＋224 | 10 → 7 |

首轮七个候选均 HTTP 200。除请求生成时间外，贵州茅台日线和上证日线三页逐字段一致。周月线的行情日期、价格、量额、指标、状态和游标一致，`changePct` 的最大差异约 `3.55e-15` 个百分点。原因是 PostgreSQL `NUMERIC(10,4)` 的原值先转成浮点数，再乘 100。修复后按旧顺序先在定点数上换算，再转成回包浮点数。隔离回归以 `0.0017 → 0.17` 验证输出。修复后的周线首批经 Prod 同参重试逐字段一致。

**管理员批准的四次补测。** 上证周线续页（`endDate=2017-02-10`、500 根）、月线首批（`endDate=2026-10-31`、100 根）和月线续页（`endDate=2018-06-29`、100 根）均 HTTP 200。三页的日期、根数、四价、量额、涨跌幅、指标、数据状态、游标及其他固定回包字段与旧版一致。周线和月线续页的 `pageContext.sessionStatus` 分别在生成时间约 11:03 和 11:47 时返回 `TRADING` 和 `BREAK`。独立复核 `481b69165` 与候选的 `resolve_context()`、会话状态函数及时间常量一致，并用两次回包记录的上海时间及页面交易日标志复算，两次状态均正确。月线首批对应休市日，两版均为 `CLOSED`。 [会话状态计算](../../src/biz/queries/wealth/market/context/market_page_context_query.py#L266)

**取消和同参重试。** 原预算内的周线读数取消后 24.464 毫秒退出，同参重试与旧版一致。原预算内的上证日线断开后未发送成功回包，记录器漏记了释放耗时，同参重试成功且与旧版一致。第四次补测使用原日线请求（`endDate=2026-11-17`、500 根），读到目标行情后触发断开。算子识别取消，20.306 毫秒内退出，未发送成功回包，签出的数据库连接及占用的执行槽均归零。两次测得的耗时均在现有 2,000 毫秒清理预算内。正式行情读取共 22 次，包括原定 18 次及管理员批准的 4 次补测。

**独立审计结论。** 阶段 3 候选符合 §16.1–16.3，通过验收。用 CodeGraph、当前代码与 SQL 记录确认四条业务链路均按 `end` 和 `latest_rows` 请求，`start=None`。目标与预热的价格查询使用同一个 PostgreSQL 连接，读数区间互斥，算子直接消费已选批次。指数周期首尾探测只读日期键，日历读取用于业务截止日、应有交易日选页和完整性校验。七个正常样本按各自生成时间核对运行时字段，其余回包字段与旧版逐字段一致，业务 SQL 合计由 65 条降到 50 条。隔离 PostgreSQL 在股票选页后改动价格和股票每日指标，证实本请求仍使用原快照、下一请求读到新值。普通和调试入口的 `startDate` 退场、旧错误、空页、历史起点和大页成品分流在隔离环境复核通过。验收基于本机候选运行和正式数据只读对照，候选尚未部署。

阶段 3 定向后端 249 项、前端 61 项、TypeScript 检查、隔离构建、Python 静态检查和文档检查通过。隔离上证日线也覆盖读取后取消、释放连接与执行槽、同参重试。四次正式补测后，独立审计重新执行股票、上证日线和指数周月线的 18 项隔离回归，全部通过。额外跑旧编码测试时发现一项已有夹具错误，`prepare_once()` 未接收算子服务已传入的 `include_source_facts`。`481b69165` 中测试和服务签名与候选相同，此项单独记录。 [旧测试夹具](../../tests/app/technical_indicators/test_output_encoding_correction.py#L108) · [请求调用](../../packages/technical_indicators/src/goldenshare_technical_indicators/service.py#L102)

<a id="remove-calculation-start-lld"></a>

## 17. 阶段 4　彻底删除公共请求的 `start`

### 17.1 目标、调用方与请求合同

依照[方案 §9](technical-indicator-read-optimization-plan-v1.md#remove-calculation-request-start)，阶段 4 删除算子库公共请求的 `start`、内部 `ReadRequirement.start` 和仅供旧区间计算使用的分支。以 §15、§16 验收后的行为为准，保留现有行情来源、每页根数、指标及预热、错误格式和历史可达范围。实施和验收记录见 §17.7。

以 `f7cf69d32` 为基线，核对仓库内六处正式请求构造。指数日线覆盖 DG 和 Prod 上证的普通及调试接线，指数周月线覆盖 DG 和 Prod，股票日线和周月线覆盖 DG 与 Prod，普通分钟覆盖 DG 的股票、指数行情、指标和九转接口。分页均已传 `end`、`latest_rows`。股票前复权月线只传 `end`，继续返回截至该日的整段可用历史，并沿用当前输出和输入预算。 [指数日线](../../src/app/dependencies/index_daily_technical_indicators.py#L49) · [指数周月线](../../src/app/dependencies/index_period_technical_indicators.py#L46) · [股票日线](../../src/biz/services/wealth/market/stock_detail/stock_daily_kline_calculations.py#L69) · [股票周月线](../../src/biz/services/wealth/market/stock_detail/stock_period_kline_service.py#L73) · [指数分钟](../../src/biz/queries/wealth/market/index_detail_minutes/index_minute_calculation_reader.py#L97) · [股票分钟](../../src/biz/queries/wealth/market/stock_detail_minutes/stock_minute_calculation_reader.py#L88)

| 位置 | 开发要求 |
| --- | --- |
| [公共请求](../../packages/technical_indicators/src/goldenshare_technical_indicators/contracts.py#L49) | 删除 `CalculationRequest.start`、起止比较及对起始日的时区转换。`end` 仍要求带时区并归一到上海时间。分页要求正整数 `latest_rows`，缺省仅允许股票前复权月线。其它请求少传根数时，构造阶段报 `RequestInvalidError`，不进入读取。显式传旧 `start` 由构造函数拒绝，包含传 `None` 的情况。 |
| [请求解析](../../packages/technical_indicators/src/goldenshare_technical_indicators/request_parser.py#L31) · [内部读数要求](../../packages/technical_indicators/src/goldenshare_technical_indicators/sources/contracts.py#L137) | 删去 Prod 按根数选页分支中的 `normalized.start is None` 判定及 `_build_read_requirement()` 的起始日转换和转发。分钟 `end` 仍带时间，日、周、月内部读取仍转换为日期。保留数据集、复权、分钟接口和运行环境的能力限制及原有根数上限。 |
| [算子回包](../../packages/technical_indicators/src/goldenshare_technical_indicators/output/result.py#L145) | 保留 `RequestedRange.start` 及序列化字段，固定输出 `requested.start = null`，`requested.end` 回显归一后的截止时间。`range.actual_start` 仍为实际首根。`SourceDescription`、`PriceReadSelection` 的来源起点、实际首末根和预热起点照常计算，选页与组装继续使用实际日期。 |
| [独立指数日线九转](https://github.com/chiuser/goldenshare/blob/dcb79bad0299a3a11403606328267edb3b27c24e/src/biz/api/wealth/market/index_detail_nine_turn.py#L47) · [实施顺序](technical-indicator-read-optimization-plan-v1.md#remove-calculation-request-start) | K 线 HTTP 参数和回包沿用阶段 2、3 的合同，包括已有 `meta.startDate = null`。普通分钟的 v1 游标继续按原规则处理旧起始日槽。独立指数日线九转走专用查询，随阶段 5–7 接入、切换和退场。量化结构、顶底识别、DG 数据生产、Prod 成品日 K 分流及前端保持现有行为。 |

### 17.2 删除旧区间读数分支

| 文件与调用位置 | 删除和保留的实现 |
| --- | --- |
| [DG 读数定位器](../../src/foundation/clients/local_lake/technical_indicator_price_locator.py#L577) | `describe()` 保留股票周期专用路径和指数周月线按根数路径。删除旧指数周期 `_describe_index_period()` 及仅它使用的 `_index_period_keys()`。日线固定走 `_select_recent_daily()`，删旧 `_select()`、仅旧分支用的 `_Group`、`FIXED_SQL_STEPS`、`_count_group()`、`_read_stock_daily_group()`、`_bounds()`、键批次临时表及相关清理状态。清理 `time_range.py` 中仅这条旧链调用的 `range_filter()`、`check_period_cutoff()`。`_read_stock_period_partition()` 也用 `_open_metadata()`、`_may_match()` 和 `_check_group_bytes()`，股票周期仍需要这些函数。读数定位器的临时表、注册释放仍服务现行周期选页和股票分钟复权，保留。`PriceInputSession.next_batch()` 仍用 `stage_input.sql` 物化已读批次，共用模板继续使用。 |
| [DG 日线选页与日历](../../src/foundation/clients/local_lake/technical_indicator_price_locator.py#L480) · [DG 数据源](../../src/foundation/clients/local_lake/technical_indicator_price_source.py#L272) | 去掉 `_select_recent_daily()` 的起始分区下界及旧游标日期判断，继续从截止日倒序取目标、预热和更早一根。`_read_recent_index_calendar()` 用现有 `dg_index_daily_origin()` 代替原 `request.start is None` 时的下界，保留短页、探测更早一根和缺应有行情的校验。`expected_positions()` 去掉旧日线按区间查日历、上市退市及逐日停牌的分支，保留日线已读批次日期、股票周期及指数周月线处理。股票日线以 DG 实际可用行情到头为准，股票周月线专用 `stock_period_suspensions()` 继续服务收盘覆盖校验。 |
| [DG 普通分钟](../../src/foundation/clients/local_lake/technical_indicator_price_locator.py#L297) | `_describe_recent_stock_minutes()` 去掉按起始日估算目标根数的分支，`_select_recent_minutes()` 统一用 `latest_rows` 计算目标，删除 `target_limit` 覆盖和 `crossed_start`、起始时间过滤。保留从 `end` 向前读取、合成后计根数、历史预热、更早行情探测、交易所映射与股票前复权。达不到请求根数时返回实际可用根数，源读取和数据合同错误按各入口已有映射处理。 |
| [DG 行情交付](../../src/foundation/clients/local_lake/technical_indicator_price_source.py#L363) | 现行股票周期走 `StockPeriodStream`，其余 DG 品种使用定位器保留的 Arrow 批次，空页由 `PriceInputSession.prepare()` 结束。删除 `_LakePriceStream` 为旧区间保留的行情文件二次打开、行组扫描及周期文件二次检查，保留合批、释放和 `IndexPeriodDates.check_delivery()`。现行 DG 指数周期仍在 `_describe_recent_index_period()` 读取成品前后检查文件版本；公共数据源合同中的 `price_paths`、`row_groups` 字段本阶段不调整。 |
| [PostgreSQL 读数定位器](../../src/foundation/clients/technical_indicator_postgres.py#L352) · [PostgreSQL 数据源](../../src/foundation/clients/technical_indicator_postgres.py#L122) | `_describe_index_period()` 保留实际首尾日期探测及按根数选择，去掉按起止日查当期、目标和预热的旧 SQL。`describe()` 删除旧日线 `BETWEEN` 计数和预热选取，日线复用 `_describe_recent_daily()`。`open()` 保留 `StockPeriodStream` 和 `_RecentPriceRead`，删掉旧区间再次查行情的流及 `_PostgresPriceStream.next_batch()` 的游标取数分支。`expected_positions()` 保留指数周期日历及日线从 `selection.read_start` 至 `selection.target_end` 的校验。Prod 日线仍维持原指数页起点、股票上市退市和停牌检查、前复权和股票每日指标，同一只读事务消费已选批次。 |
| [股票周月线公用读取](../../src/foundation/clients/technical_indicator_stock_period.py#L55) | 删除 `describe_stock_period()` 从 `requirement.start` 得到下界的逻辑。继续使用现行周线起点和月线数据范围、截止日、周线分页与预热、当期覆盖判断和文件或 SQL 的内部时间过滤。前复权月线继续使用现有输出预算检查整段历史。 |

### 17.3 保留指数周月线交易日历校验

阶段 3 的基线中，[DG](../../src/foundation/clients/local_lake/technical_indicator_price_locator.py#L177) 和 [Prod](../../src/foundation/clients/technical_indicator_postgres.py#L320) 都先按截止日和根数选出目标，再读取预热。两端当时把首个目标周期和末根实际交易日写进临时的 `ReadRequirement` 副本，交给 `describe_index_period()` 推出日历起止日期。本阶段直接用已选日期推导相同范围：

1. DG 目标 SQL 删除可空的起始日条件，保留 `period_start` 和 `trade_date` 的截止条件、倒序、`latest_rows + 1` 和重复周期检查。Prod 保留已有截止条件和多取一根。多取的一根用于探测有无续页或来源起点，只有它被选入实际预热时，才纳入交付和日历范围。两端去掉 `replace(..., start=..., end=...)`，将原 `requirement`、升序目标日期对、预热日期对和来源首尾传给共用函数。
2. 在 [describe_index_period()](../../src/foundation/clients/technical_indicator_index_period.py#L79) 保留 `preceding_limit()`、来源起点判断、目标／预热根数和周期键校验。`calendar_start` 取来源最早合法周期标签与实际交付的第一根周期标签的较晚者，第一根可为预热。原按根数路径的 `period_request_start()` 总是落在目标首期，实际交付的第一根必在该期或更早，因此这个下界与基线一致。`calendar_end` 取末个目标实际交易日与来源最晚实际交易日的较早者，沿用原上界语义。请求截止日仍用于选页及回包，即使较晚也不拿它来补算末期交易日。空页不构造 `IndexPeriodDates`，不打开行情流。旧区间使用的 `period_request_start()`、`check_index_period_cutoff()` 及 `describe_index_period()` 的旧文件行组参数和 `IndexPeriodDates.file_version` 随旧分支删除。
3. DG 和 Prod 的 `expected_positions()` 继续从 `IndexPeriodDates` 读取范围和实际日期对，经 `index_period_positions()` 核对每个应有周期及其最后实际开市日，接着由 `check_delivery()` 核对交付批次。有效节假日、全休市周期和截至已发布交易日的未完成期能通过。实际交付范围内少一期、错截止日、重复或交付错位仍报错。若文件或表只有晚于请求截止的当期成品，仍由 [read_page()](../../src/biz/queries/wealth/market/index_detail/index_detail_period_kline_query_service.py#L71) 根据已发布范围、实际截止日和应有日期区分延迟、缺数和合法空页，普通和调试入口沿用阶段 3 的响应。记录选页、预热、日历查询与组装的读数，保持一次请求只消费这一批行情。

### 17.4 测试迁移与退场检查

| 测试位置 | 迁移和验收要求 |
| --- | --- |
| [公共合同](../../tests/foundation/technical_indicators/test_contracts.py) · [请求解析](../../tests/foundation/technical_indicators/test_stage_a_request_parser.py) | 请求夹具按实际样本给 `end` 和根数。以显式 `start` 和 `start=None` 被拒绝覆盖旧字段退场，停止用 `replace(..., start=...)` 模拟 Prod 能力判断。保留带时区的 `end` 转换、缺时区、非正整数、普通分钟 501 根拒绝、来源与复权不支持的反例。验证日、周、月及分钟的分页成功，缺根数拒绝，股票前复权月线省略根数成功。 |
| [DG 股票日线](../../tests/foundation/technical_indicators/test_stage_b_stock_daily.py) · [日线 HTTP 回归](../../tests/app/technical_indicators/test_stock_daily_source_repair.py) · [Prod 股票](../../tests/app/technical_indicators/test_stock_daily_prod_recent.py) · [Prod 上证](../../tests/app/technical_indicators/test_index_daily_prod_trend_channel.py) | 原区间选页用例按夹具独立给出的预期日期数和截止日请求，分别断言目标、预热、前复权、指标、日期错位／重复、文件／复权因子缺失与资源释放。旧 DG 股票用上市退市、停牌和交易日历补判区间缺数的测试退出旧规则，使用 §15.3 的零、三根、500／501 根证据，区分可用历史到头和真实读取失败。Prod 股票仍覆盖上市退市、全日停牌、应有行情缺失。现行指数日线继续覆盖短页、游标及应有交易日缺失。 |
| [指数周月线源测试](../../tests/foundation/technical_indicators/test_stage_b_index_period.py) · [指数周月线 HTTP](../../tests/web/test_wealth_index_detail_weekly_monthly_api.py) · [股票周月线](../../tests/foundation/technical_indicators/test_stock_period_calculation.py) | 两种指数周期及两种后端均用实际 `end` 和根数验证预热首期、首批、续页、短页、空页、节假日最后交易日、全休市周期和合法当期。保留实际交付范围内缺期、重复、错误截止日和交付错位的反例；为缺期夹具保留前后真实周期，让校验范围确实覆盖缺口。旧区间抛出“later version”的断言改到现行普通和调试 HTTP，用 `endDate=2026-10-08`、只存在 `2026-10-09` 当期成品的夹具验证 `ID_QUERY_FAILED`，并用有效延迟作对照。保留 DG 文件读取过程中替换的失败、Prod 一次请求内的只读快照。股票继续覆盖周线当前期与续页、前复权月线全历史、超限、预热和九转。 |
| [指数分钟](../../tests/foundation/technical_indicators/test_index_minutes_recent.py) · [股票分钟](../../tests/foundation/technical_indicators/test_stock_minutes_recent.py) · [指数分钟 HTTP](../../tests/web/test_index_detail_minutes_api.py) · [股票分钟 HTTP](../../tests/web/test_stock_detail_minutes_api.py) | 删除夹具的 `start` 参数。指数原“只取当日四根并预热”用例改为请求四根，验证仍可向前翻、预热值正确，保留同批文件读取次数。股票原“有起始日才为空或到头”改用确无更早有效行情的夹具；含旧日期行情时应返回它，缺其复权因子仍报错。合成短页按实际可用日期构造，保留跨日、90／120 分钟、指标和九转、截止时点、501 拒绝及旧游标槽拒绝非空日期的回归。原独立分钟区间调用的反例并入公共旧参数拒绝，环境不支持的反例仍用真实按根数请求。 |
| [输出及算法](../../tests/foundation/technical_indicators/test_stage_c_output.py) · [编码](../../tests/app/technical_indicators/test_output_encoding_correction.py) · [取消与释放](../../tests/app/technical_indicators/test_execution_cancellation.py) | 输出测试改用现行指数分钟文件合同及 `calculate_with_source()`，移除对已删 `test_stage_b_index_minutes.py` 的导入，用已知分钟序列验证上海时区和空页。日线及周期保留独立数值预期、日期和 `source_as_of`，分别断言 `requested.start = null`、`requested.end`、`range.actual_start` 和 `source.read_start`。编码测试修正 `prepare_once()`，转发 `include_source_facts`；改用无 `start` 的正常请求和独立的字面 JSON 预期，保留一次最终编码及错误释放检查。同步 `test_admission.py`、`test_stock_daily_integration.py`、九转、趋势通道和注册表测试的公共请求夹具。取消测试使用有效的同参请求触发已存在的清理路径。 |

现行路由测试抓到的算子请求应核对实际 `end`、`latest_rows`、股票月线省略根数，以及 `CalculationRequest` 与 `ReadRequirement` 均没有 `start` 字段。若旧测试以早已停用的二次打开行情函数作为拦截点，改为记录实际行情文件读取或业务 SQL，并检查交付批次沿用定位器的结果。按仓库追踪的 Python 文件检查构造、`replace()`、属性读取、导出和诊断入口，确保可运行调用已清零。历史诊断 `technical_indicator_d2_acceptance.py`、`technical_indicator_resources.py` 在当前合同下会在读源前退出，旧报告中的脚本是执行证据，均按[算子库实施 LLD](technical-indicator-operator-library-implementation-lld-v1.md#L163)处理。引用已退役 `CalculationInstance` 的底层测试先按基线收集记录，不计入通过数。若仍有本节要求的现行合同只有这些旧用例覆盖，将断言迁入上表可运行的用例并实际执行。

### 17.5 验收基线、读数预算和交付条件

**冻结基线。** `f7cf69d32` 是删字段前的代码基线。§15.5 的正式 DG 和 §16.4 的正式 Prod 回包对照、读数与取消记录用来核对来源、样本和现行合同。阶段 2 的 51 次 DG 和阶段 3 的 22 次 Prod 是历史实际读取数。若留存有可核对版本、参数和输入来源的回放数据，可用于同参对照。回放不完整时，从 Git 导出阶段 3 提交到 `/private/tmp`，在同一份符合现行合同的隔离 Parquet、PostgreSQL 夹具上运行两版。显式指定隔离 Lake 根和隔离数据库连接，夹具结果单列为隔离证据。正常样本实际选页和异常样本错误语义用相同输入对照，按 §16.4 处理回包生成时间与会话状态。

| 隔离环境 | 正常对照请求数，每个版本各执行一次 |
| --- | --- |
| DG | 沿用 §15.3，六个普通分钟入口各首批、续页（12 次），股票 90／120 分钟各首批、续页（4 次），股票日线首批、续页、三根短页（3 次），指数周、月线各首批、续页（4 次）。另加 DG 指数日线首批、续页（2 次），股票周线首批、续页和股票月线整段（3 次）。共 `12 + 4 + 3 + 4 + 2 + 3 = 28` 次。 |
| 隔离 PostgreSQL | 复用 §16.3 的路线，股票日线首批、上证日线及指数周月线各首批和续页（7 次）。另加股票周线首批、续页和股票月线整段（3 次）。共 `7 + 3 = 10` 次。 |
| 候选额外的取消和同参重试 | DG 股票分钟、DG 指数周线、Prod 上证日线、Prod 指数周线，各在首条行情读数以后取消一次，再按相同参数重试一次，共 `4 × 2 = 8` 次。两版正常对照加上候选取消和重试共 `2 × (28 + 10) + 8 = 84` 次隔离读数尝试。参数拒绝用例读行情次数为零，§17.4 的异常、配置和输出用例也在隔离测试中完成。 |

续页使用各版本返回的实际游标。事先确认隔离夹具能产生上表的续页，夹具的截止日、根数与预期页数写入验收记录。隔离夹具可以用更少的根数覆盖同一边界，另以定向测试核对实际 500 根和超限请求。回包先核对日期、根数及游标是否一致，再逐页比较目标和预热日期／根数、四价量额、涨跌幅、指标空值和数值、九转、状态及算子回包字段。记录 DG 行情 SQL 次数和涉及的不同路径数、Prod 业务 SQL 次数、预热和探测根数、回包大小与耗时。隔离两版同参下行情和日历读取次数、范围不得增加，也不得重新读已交付给算子的行情。缺文件、缺记录、超限、合法空页和取消继续按各自原有合同处理。

**资源和中断。** 沿用 §14.3、§15.3 的现行资源配置，仓库默认工作含清理总时限 8,000 毫秒、清理预留和等待上限分别为 2,000 毫秒、算子输入上限 1,500,000 根、源文件上限 10,000 个。记录实际配置。取消后确认无成功回包，临时表、Arrow 批次、只读事务、连接与执行槽按已有时限释放。重试重新执行同一请求批次，结果和未取消请求一致。失败已进入读数的尝试计入记录，保留失败原因和使用量。隔离数据与过程记录置于 `/private/tmp`，两版复用同一输入快照，完成后在本节记录验收结果。

**本阶段新增正式读取预算为零。** 已验收真实来源作为合同依据，删字段候选使用相同读取路径及真实合同的隔离样本验收。本阶段无需重采正式 DG 或 Prod 数据。若隔离发现无法解释的差异，暂停该项结论，列明标的、周期、截止日、根数及受影响字段，先查已有回包和读数记录。确需正式补测时另行确认，优先用已有同参基线加一次候选读取，缺基线才补成一对。任何正式补测须先明确实际读数上限及失败、取消和重试的占用，前两阶段的额度不延续。无正式数据写入、发布或部署操作。

**交付条件。** 先确认基线、六处业务调用和以上清理清单，按 §17.2–17.3 同次删除输入字段和旧读取分支。再逐项核对 §17.4 的正反例、§17.5 的隔离对照与资源记录，确认回包合同、日期、预热、翻页和读数均符合原口径。独立审计通过后，方可进入方案阶段 5。

### 17.6 开工复核（2026-11-29）

阶段 3 的代码和验收记录已提交。对照方案 §9、阶段 2 和 3 的验收记录，用 CodeGraph 和仓库源码复核了六处业务请求构造、DG 和 Prod 两套读取器、输出组装及测试消费者。用周线和月线的已选日期构造零、一、两根预热的样例，复算前后的交易日历起止一致。旧编码替身签名和旧分钟测试导入的两个问题已落实到 §17.4 的迁移清单。新增正式读取预算、隔离对照及取消重试范围见 §17.5。现有仓库范围已具备开发条件，代码修改、隔离回归和交付审计待执行。

### 17.7 实施验收和独立复核（2026-11-29）

设计提交 `548f5b04f` 完成后实施。公共请求和内部读数要求已删除 `start`，原起止日期分支及二次读取已清理。公共请求只凭截止时间与期望根数选页，前复权股票月线仍按截止时间返回可用历史。算子回包仍带 `requested.start = null`。用 CodeGraph 和 Python 语法树追查六处正式调用、内部读数要求的唯一构造处以及 DG、PostgreSQL 的行情交付，运行链路没有旧字段或旧区间分支引用。

**隔离回包对照。** 从 `f7cf69d32` 导出基线到 `/private/tmp`。两版均通过业务 HTTP 路由请求相同的临时 Parquet 或独立 PostgreSQL 数据。基线 38 次、候选 46 次，其中包含四次取消及四次同参重试，完成计划的 84 次隔离读数。最初 120 分钟的两次请求因夹具缺少 60 分钟基础行情目录，在读行情前失败。补齐 60 分钟夹具后，两版仅补齐该频率所需首批和续页。独立复核另对最终版的 DG 股票周线两页和月线整段各复跑一次，结果仍与基线一致。正式 DG、Prod 新增行情读取均为零。

| 正常样本 | 两版分别核对的请求与读数 |
| --- | --- |
| DG，28 次 | 6 个 30 分钟入口各两页，股票 90／120 分钟各两页，股票日线两页及 500 根请求只返回三根的短页，指数日线、周线和月线各两页，股票周线两页和月线整段。定位 SQL 各 49 条，指数周期成品文件各物化 4 次，逐请求登记的不同文件路径数合计各 159。 |
| 隔离 PostgreSQL，10 次 | 股票日线首批，上证与指数周、月线各两页，股票周线两页和月线整段。业务 SQL 各 64 条，另各有 44 条以实际剩余时限设置 `statement_timeout` 的 SQL。同类业务查询及参数一致。 |

38 组正常请求逐项核对了日期、根数、实际及预热范围、四价量额、指标、九转、游标及空值。生成时间分别记录，会话状态按各自上海时间及交易日标志复算。两版续页均未与上一页重叠。指数周月线日历范围从实际参与计算的首期到末个目标周期的实际截止日。隔离用例验证了合法节假日、未完成期和空页，以及缺期、错截止、重复周期和交付日期错位仍能被识别。DG 股票和指数的已选批次继续直接用于计算，Prod 样本的周月线及日线仍在各自只读事务中使用已选行情。

**取消和重试。** DG 股票 30 分钟、DG 指数周线、隔离 PostgreSQL 上证日线和指数周线在第一批实际行情读取后触发取消，分别在 2.050、1.529、1.746、1.354 毫秒释放资源，均在 2,000 毫秒清理时限内。四次均无成功回包，执行槽和 PostgreSQL 签出连接归零，DG 指数周线的临时行情表被清理。同参重试的业务回包、实际选页和读取记录与未取消请求一致。

**独立审计结论。** 阶段 4 符合 §17.1–17.5，隔离验收通过。定向回归 590 项通过，包含请求和编码合同、读数错误、页大小、取消以及子系统依赖检查。全目录收集与 `f7cf69d32` 对照，已修复输出测试对退役分钟夹具的导入，余下 16 个收集错误均为基线里已有的 `CalculationInstance` 旧导入，未计入通过数。文档、白空格和变更文件静态检查通过。

<a id="operator-legacy-test-repair"></a>

### 17.8 遗留算子库测试修复

2026-11-30 在现行源码重新执行 `pytest --collect-only`，算子库目录收集到 400 项，另有 16 个模块因旧 `CalculationInstance` 导入未能收集。复核旧夹具还发现历史运行会把进度和对照写回仓库 `reports/`。本次只改测试与交付记录，复用当前生产合同和已核验的隔离样本。

| 测试位置 | 修复与覆盖要求 |
| --- | --- |
| `tests/foundation/technical_indicators/d3_support.py` 与使用它的 `test_batch_lifecycle.py`、`test_d3_*.py`、`test_empty_results.py`、`test_history_and_paging.py`、`test_indicator_literals.py`、`test_smoothing_boundaries.py` | 普通请求按样本显式使用带时区的 `end` 与 `latest_rows`，指标匹配 `calculation_id` 与参数。现行入口若对旧数据形态不提供请求能力，将有效断言迁到受支持周期或已有真实读取、引擎、输出测试。分页检查使用当前包含式截止日，保留逐根独立预期、空页、批处理、终读和取消清理。停止使用历史执行状态控制测试次序、读数或跳过。 |
| `test_fourth_batch_fix.py`、`test_locator_error_classification.py`、`test_request_reuse_correction.py`、`test_source_contracts.py` | 逐项核对旧分钟定位、文件流、合批、价格读取与重复读数用例。当前读取入口仍支持的行为用真实合同的临时 Parquet 和当前读取点验证。历史专用实现的断言按现行 `test_index_minutes_recent.py`、`test_stock_minutes_recent.py`、`test_stage_b_stock_daily.py` 等覆盖逐项对账，只有已经具备对应回归的旧执行入口才可退出。 |
| `test_errors_and_cleanup.py`、`test_price_adjustment.py`、`test_table_rename.py` | 保留独立的资源、复权和临时表断言，调整失效的测试相互导入。复权输入和结果按现行数据合同验证，数据库、流及资源失败保留原错误。仅作为旧整轮执行统计、已由现行用例覆盖或已随实现退役的检查，在收尾记录注明对应证据。 |

用当前 `CalculationRequest` 和 `CalculationValues` 定义核对输入与输出，夹具复用现行测试已验证的文件结构。用历史数据做参考时只读，临时文件放 pytest 的仓库外目录。预算为零次正式 DG 和 Prod 读取或写入。取消、重试和失败用例采用隔离资源，重跑复用同一批输入并检查释放结果。先确认 16 个模块的收集错误消失，再执行算子库测试目录，最后收集并运行适用的仓库测试。记录旧用例的保留、迁移或对应覆盖，以及全量仍受环境或其他基线影响的失败。

**实施复核（2026-11-30）。** 旧类型导入已清理，测试采用现行请求参数和输出顺序，指标结果继续校验实际参数和独立预期。D3 夹具在临时目录生成 DG 行情，只读原 D3 独立计算的参考快照。历史审批状态、固定执行次序、报告写入和外部临时文件不再参与这些回归。

- 旧分钟文件逐年扫描和旧起始日页边界已退出。用现行分钟文件、包含式截止时间和普通分页重验逐根指标及 500、500、500、100 根四页和再向前查询时的空页。仍覆盖不同 MACD 参数共用最长所需预热、到达实际起点和输入预算不足。
- 旧按文件装配的错误断言改到当前 Arrow 批次和 DG 元数据入口，覆盖批次未释放时拒绝继续、取消、行数上限、投影行组上限、内存错误和关闭失败。真实 Parquet 的选页范围、一次读取和数量错误继续由 [指数分钟](../../tests/foundation/technical_indicators/test_index_minutes_recent.py)、[股票分钟](../../tests/foundation/technical_indicators/test_stock_minutes_recent.py) 和 [股票日线](../../tests/foundation/technical_indicators/test_stage_b_stock_daily.py) 核对。
- 旧无效的股票周月线不复权夹具退出。部分周期、实际截止日和既有前复权价格继续由 [股票周月线](../../tests/foundation/technical_indicators/test_stock_period_calculation.py) 核对。保留独立复权字面值、跨页复权基准、缺失复权因子报错、临时表改名和失败释放。
- 输出截断、行数不符和读取资源清理由 D3 定向用例与 [现行输出回归](../../tests/foundation/technical_indicators/test_stage_c_output.py) 覆盖。旧轮验收记录的跨请求累计 SQL 数及进度账本不作为当前单请求合同，单请求仍检查一次取数、最终结果读取、错误原因及资源释放。

算子库目录完整执行通过 463 项，其中周月线使用隔离 PostgreSQL。另补回投影行组限制用例，最终复跑不使用 PostgreSQL 的 444 项均通过。按两次执行的用例清单合计覆盖算子库最终 464 项。工作区按 pytest 配置收集全仓 11,287 项，无收集错误。文档、差异和变更文件静态检查通过。正式 DG 和 Prod 新增读写均为零，生产代码、历史报告和数据库保持原状。

全仓执行在隔离源码副本中进行，发现算子库之外的失败后中止。当时有 5,171 项通过、143 项跳过、80 项断言失败及 731 项执行错误。算子库的 18 项沙箱错误均出现在隔离 PostgreSQL 回环绑定，允许本机回环后已通过。单独用原自选集成用例复现同一沙箱错误。其余全仓失败未逐项归因，全仓执行未通过。

<a id="prod-stock-listing-date"></a>
## 18. Prod 股票日线只选上市日起的行情

### 18.1 取数与影响

[个股日 K](../../src/biz/services/wealth/market/stock_detail/stock_daily_kline_service.py)用截止日、根数和指标组合请求行情。[PostgreSQL 读取器](../../src/foundation/clients/technical_indicator_postgres.py)原先只在选定行情后才读股票生命周期。`_describe_recent_daily()` 的股票分支没有起点，`_previous()` 已有的起点参数对股票为空。田野的请求因此从 2022-03-04 开始计算，早于上市日，触发日期检查。

1. 在原有可重复读的只读事务内，先按代码从 `stock_lifecycle` 对应的 `core_serving.security_serving` 取上市日和退市日。复用[股票生命周期校验](../../src/foundation/clients/technical_indicator_stock_daily.py)，缺失、重复或日期无效仍报错。查询结果随本次读取保留，`expected_positions()` 不再查库获取同一条记录。
2. 在 `core_serving.equity_daily_bar` 中按证券代码和 `list_date <= trade_date <= end` 倒序取本页。把同一上市日作为 `_previous()` 的下界，预热和额外探查都限定为 `list_date <= trade_date < 本页第一天`。查到历史尽头时按实际根数计算。没有本页行情时沿用空页处理，跳过预热和复权。
3. 保留交易日历、退市生效日、全日停牌和选中范围内缺数检查。按已选日期取复权因子，前复权基准仍按原规则选取。影响 Prod 股票日线不复权和前复权，不改变 HTTP 参数、响应、算子公式、指数、其他周期和 DG 读取，不引入配置或正式写入。

### 18.2 预算、中断与验收

个股详情[每页上限](../../src/biz/services/wealth/market/stock_detail/stock_daily_kline_calculations.py)为 500 根。现有指标组合要求预热 500 根，见[趋势通道](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/trend_channel.py)。行情两次查询最多返回 500 和 501 根，后者包含一根探查，实际计算最多 1,000 根。以上为回传根数。非空页的生命周期查询仍为一次，空页比原来多一次按代码的查询。沿用 §16 的时限、取消、回滚和释放流程。中断不返回部分结果，同参重试从头执行。一次中断加一次重试至多两次正常请求的查询量。

[隔离 PostgreSQL 回归](../../tests/app/technical_indicators/test_stock_daily_prod_recent.py)在上市前放入有行情的日期，分别验证截止日在上市前、包含上市当天的短页和预热不足的满页。检查实际计算日期和根数、生命周期查询次数、停牌、上市后缺口、异常生命周期、取消及重试。复跑指数和 DG 日线相关用例。最后按田野单股样本核对，2023-02-02 至 2026-12-17 的 940 根应拆为 440 根预热和 500 根展示，首根展示日为 2024-11-25。样本限该股票原请求涉及的 2022-03-04 至 2026-12-17 窗口，最多取原 1,000 根行情及对应交易日历、复权因子和每日指标用于隔离验证。上线后一次同参首屏验收按上述单次预算核对，另看资金统计能否展示。

### 18.3 隔离验收结果

修正前，预热不足、展示不足一页、上市当天和上市前截止四个反例都因读到上市前行情而触发日期错误。修正后四项均通过，上市日为空仍报错。股票和指数日线、股票周月线及相关服务和接口共 130 项通过，按 90 项、22 项和 32 项三次执行扣除重复的 14 项股票日线。覆盖上市后漏行情、全日停牌、取消重试和连接释放。

用 `scripts/psql-remote.sh` 在同一只读事务按 §18.2 的代码与日期范围采样一次。取股票名称、类型和上市退市日期 1 条，交易日、开市标志及前交易日 1,750 条，停复牌类别和时段 4 条，日线开高低收、昨收、涨跌、量额 1,000 条，同日复权因子 1,000 条，展示区间换手率和量比 500 条。只在临时 PostgreSQL 重放行情接口，使用样本内最后一日的复权因子为基准。

| 田野请求 | 实测 |
| --- | --- |
| 2026-12-17，前复权，500 根 | HTTP 200，`READY`。展示 2024-11-25 至 2026-12-17 共 500 根，预热从 2023-02-02 开始共 440 根。上市前 60 根没有参与。按样本收盘价乘当日复权因子再除以基准因子独立复算，首根 250 日均线 6.4123762446、末根 5 日均线 0.502 与回包一致。 |
| 2026-12-17，前复权，400 根 | HTTP 200，展示 400 根，预热取满 500 根，从 2023-03-30 开始。 |
| 截至 2023-02-01、02-02、02-03，前复权，各请求 500 根 | HTTP 200，依次返回空页、1 根、2 根，预热均为 0 根。 |
| 截至 2023-02-03，不复权，算子请求 2 根 | 上市起两日收盘价 4.34、4.09 元，2 日均线首日为空，次日为 4.215 元。 |

隔离验收阶段没有写入正式数据或发布代码。部署后的复验见下节。

<a id="prod-stock-listing-acceptance"></a>
### 18.4 生产验收通过（2026-12-20）

生产 `dev-interface` 从 `77762a64a` 快进到 `24043b14e`。本次后端发版预检共 202 项通过（最小回归 6 项、Web 关键测试 191 项、架构边界 5 项）。脚本安装后端、核验技术指标包、刷新 systemd，仅重启 Web。任务状态协调只做预览。跳过两个前端构建、数据库迁移、数据初始化和 unit 同步，未重载 DG。发布后 9 项服务均在运行并已启用，其他 8 项进程号未变。两个健康接口均返回 200。

管理员登录后打开[田野 2026-12-17 详情页](https://wealthworld.com.cn/wealth/market/stock/920023.BJ?tradeDate=2026-12-17)，确认日 K 和资金统计同时正常显示。北京时间 07:08:06，生产日志中此前报 500 的同一前复权日 K 请求返回 200，服务端耗时 1,067.97 毫秒。本次请求未再出现上市前日期错误。三项请求见[个股资金统计生产验收](../../wealth/docs/pages/stock-detail/stock-detail-money-flow-low-level-design-v1.md#stock-flow-prod-acceptance)。

生产库按 `920023.BJ`、截止日 2026-12-17 和 `limit=500` 只读复核。展示区间为 2024-11-25 至 2026-12-17，共 500 根。更早的有效行情共 440 根，最早为上市日 2023-02-02。与 §18.3 的隔离重放一致，原先误取的 60 根上市前行情已排除。
