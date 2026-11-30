# 股票与指数 K 线指标组装架构改进 LLD v1

**状态**　2026-11-27，三个阶段均已通过验收，阶段 3 的完整回归和独立对照见 §9。本文承接[架构改进方案及目标流程图](technical-indicator-kline-composition-refactor-plan-v1.md)。原代码审计基线为 `de20bc808`，本需求相关代码与九转阶段一提交 `9d7e10c04` 无差异。阶段 1 的改造前比较点为方案、LLD 的提交 `c58b840e4`，阶段 2 的源码比较点为阶段 1 提交 `199d16e13`。

2026-11-30，[§10 主要指数日线趋势通道扩展](#major-index-daily-trend-channel-lld)已上线并收尾。[阶段 1 后端隔离验收](#major-index-daily-trend-channel-stage1-audit)、[阶段 2 页面隔离验收](#major-index-daily-trend-channel-stage2-audit)和[阶段 3 正式业务核验](#major-index-daily-trend-channel-stage3-audit)均已通过。实际发布范围及重启复核见 §10.9。§1–9 的代码位置、旧路由和阶段状态均指原架构改造时的基线。

## 1. 开发约束

- 股票日线和周月线各自的 `assemble()` 保留现行职责。改为调用原文件中更名后的 `build_stock_calculation_field_map()`。不提取股票与指数组装的共享函数，不搬迁股票逐指标组装文件。
- 指数日线和周月线各自负责整份算子回包，按需调用指数业务 `compose/` 里的逐指标函数。周月线脱离日线查询类与文件。指数的算子路径直接从计算结果取指标值，旧列仍供现有直读预计算结果路径使用。
- API 地址、路由分支、请求边界、鉴权、算子请求和预热、源和读取次数、日期、分页、单位、字段、空值、异常与 debug 诊断均以当前行为为准。只读会话移到技术指标运行目录，复用的是数据库资源管理，不是股票或指数的业务逻辑。
- 暂停 Prod 股票日线九转阶段二旧能力删除。主要指数日线趋势通道扩展另按方案 §5 推进。本次上线范围也不增加任何周期、标的或 API 字段。分钟线、独立九转、数据集、前端业务代码和部署均不改动。

## 2. 交叉引用审计与修正

以下行号对应本轮源码。用 CodeGraph `codegraph_explore` 追到入口、服务和回包，并以源码导入、符号引用、测试替换点和前端消费者核对动态调用。具体路径也列在 §3–§5。

| 当前代码 | 问题及修正 |
| --- | --- |
| [`index_detail_period_kline_query_service.py` 11–19、35–60、147 行](../../src/biz/queries/wealth/market/index_detail/index_detail_period_kline_query_service.py#L11) 继承 `IndexDetailKlineQueryService`，使用父类的 `_universe_service`、`_context_query`、`_query`、`_daily_lake`、`_status_resolver`、`_build_identity_or_raise()`。 | 周月线只需要同一套指数身份、上下文和数据状态能力，没有调用日线 K 线流程。去掉继承。周月线查询类直接装配原 `IndexDetailUniverseService`、`MarketPageContextQuery`、`IndexDetailQuery` 和 `daily_lake`，将本页对象字段交给周月线组装服务。日线与周月线组装服务分别使用现有 `IndexDetailStatusResolver`。原身份错误处理提到指数领域共用的 `index_detail_field_mapper.py:require_index_kline_identity()`，四个日线调用和一个周月线调用全部迁移。保持缺身份、缺名称两种 `IndexDetailNotFoundError` 和原异常链。 |
| [`index_period_technical_indicators.py` 9、49 行](../../src/app/dependencies/index_period_technical_indicators.py#L7) 从日线查询文件导入 `SSE_DAILY_CALCULATIONS`。[`index_daily_technical_indicators.py` 11–13、53–59 行](../../src/app/dependencies/index_daily_technical_indicators.py#L9) 从同一查询文件导入 `index_daily_calculations()`。 | 算子清单属于指数 K 线业务，查询文件承担的是选行情和日期。将清单和两个请求清单函数放入 `src/biz/services/wealth/market/index_detail/index_kline_calculations.py`。App 日线、周月线入口分别用各自函数，日线结果检查也用同一个日线函数核对实例。保持原顺序、参数、加权方式、市场和周期。 |
| [`index_detail_period_kline_query_service.py` 11–13、145–146 行](../../src/biz/queries/wealth/market/index_detail/index_detail_period_kline_query_service.py#L120) 从日线文件导入 `apply_calculated_kline_factors()` 和 `count_calculated_kline_missing()`。[`index_detail_kline_query_service.py` 116–139、340–341、385–386 行](../../src/biz/queries/wealth/market/index_detail/index_detail_kline_query_service.py#L116) 通过旧列共用校验与缺项统计。 | 将公共结果校验和缺项统计迁移到 `src/biz/services/wealth/market/index_detail/index_kline_result.py`。校验后的指标列直接供 `compose/` 使用，缺项统计从同一批行情及指标列取值。删除旧写入函数。两条算子路径不再把 MACD `hist` 写成 `macd_bfq`，再从该列取回相同的数。现有直读路径继续用 `build_kline_bar(row)`。 |
| [`index_detail_kline_query_service.py` 142–159、392–419 行](../../src/biz/queries/wealth/market/index_detail/index_detail_kline_query_service.py#L392) 同时负责查询和算子回包装配，调用旧行情行组装函数。周月线在 [`query_period_kline()` 120–158 行](../../src/biz/queries/wealth/market/index_detail/index_detail_period_kline_query_service.py#L120) 做同类的工作。 | 日线算子回包迁到 `.../index_detail/index_daily_kline_service.py`，周月线算子回包迁到 `.../index_detail/index_period_kline_service.py`。业务查询只调用各自服务。`compose/` 不导入任何查询文件、App 或股票代码。现有行情展示映射、状态解析与九转标记规则继续依赖现有共用函数。 |
| [`index_daily_technical_indicators.py` 9、87 行](../../src/app/dependencies/index_daily_technical_indicators.py#L85) 和 [`index_period_technical_indicators.py` 7、60 行](../../src/app/dependencies/index_period_technical_indicators.py#L54) 都从股票日线入口导入 `open_stock_daily_read_session()`。定义在 [`stock_daily_technical_indicators.py` 43–149 行](../../src/app/dependencies/stock_daily_technical_indicators.py#L43)。 | 此函数只封装 PostgreSQL 只读会话及清理，完全没有股票业务入参。整体移到 `src/app/runtime/technical_indicators/read_session.py:open_technical_indicator_read_session()`，三个 App 入口显式导入同一函数。保留所在请求的会话边界、超时执行、清理顺序和现有错误内容。详见 §3。 |
| [`index_detail_field_mapper.py` 30–33 行](../../src/biz/services/wealth/market/index_detail/index_detail_field_mapper.py#L30) 的 `to_float()` 也由指数权重查询在 [`index_detail_weights_query_service.py` 17 行](../../src/biz/queries/wealth/market/index_detail/index_detail_weights_query_service.py#L17) 导入。 | 若逐指标组装从整个旧行情字段文件借用这一个转换，会让新组装继续依赖旧组装。将函数原样移到 `src/biz/services/wealth/market/index_detail/index_detail_value_conversion.py`，老字段映射、权重查询和需要转型的 `compose/` 文件直接导入。权重查询仅改这一行导入，保持原调用和功能。 |

核实后保留的依赖也有明确理由。周月线未传 `endDate` 时通过 `IndexDetailQuery.load_latest_quote()` 获取现有业务截止日，这是一次必要的日行情查询，与继承日线 K 线查询是两件事。`technical_indicator_stock_daily.py` 文件名带 `stock`，但文件定义的是底层普通股票和指数日线行情合同，指数 `dg_index_daily_origin()` 还被数据源和指数九转使用，本次保留。`build_nine_turn_marker()` 已经放在九转业务公共目录，既有引用继续使用。Prod 上证 App 经 `_prepare_calculation()` 与 `_calculate_library(..., collect_target_ohlc=True)` 取得同批 OHLC，其算子库调用合同留在本阶段。 [行情合同](../../src/foundation/clients/technical_indicator_stock_daily.py) · [九转标记](../../src/biz/services/wealth/market/nine_turn/nine_turn_response_policy.py)

## 3. 股票与 App 只读会话

| 文件 | 保留及修改内容 |
| --- | --- |
| [`src/biz/services/wealth/market/stock_detail/stock_kline_factor_mapper.py` 10–53 行](../../src/biz/services/wealth/market/stock_detail/stock_kline_factor_mapper.py#L10) | 第 14 行更名为 `build_stock_calculation_field_map(calculations)`，保留 `stock_calculation_key()` 对参数排序、字段名及原结果元组引用。所有逐指标函数和 `build_stock_common_factors()` 照旧。 |
| [`src/biz/services/wealth/market/stock_detail/stock_daily_kline_service.py` 34、60–84、86–132、134–206 行](../../src/biz/services/wealth/market/stock_detail/stock_daily_kline_service.py#L134) | 第 34、144 行更新导入和调用。`prepare_recent()` 仍从同批行情拿日期后读取日线基础指标。`_validate_result()` 保留 series、日期、根数、实例、算法版本、字段、空值、有限值和九转校验的次序。`assemble()` 保留同一下标取价格、四组指标、四轨及九转计数，保留原报价与三个响应类型选择、截断诊断的数据范围和异常链。 |
| [`src/biz/services/wealth/market/stock_detail/stock_period_kline_service.py` 21、52–83、86–138 行](../../src/biz/services/wealth/market/stock_detail/stock_period_kline_service.py#L75) | 第 21、96 行更新导入与调用。保留周/月 `calculate_with_source()` 的原入参、最新一期覆盖及显示日，`build_kline_bar()` 与九转用同一显示日期，原 `period_bars`、`source_as_of`、单位、状态、游标照旧。 |
| [`src/app/dependencies/stock_daily_technical_indicators.py` 43–149、188–236、240–269 行](../../src/app/dependencies/stock_daily_technical_indicators.py#L43) | 移走会话函数和仅为它使用的导入。在第 219、255 行换成新的会话函数调用。股票日线 Prod 保持先准备、退出会话再计算。周月线 Prod 保持同样的准备会话边界。DG 两条分支保持原调用和参考资料读取。 |
| `src/app/runtime/technical_indicators/read_session.py`（新增） | 移入 `open_technical_indicator_read_session(session_factory, control)`。连同局部 `set_timeout()`、`record_cleanup()`、`discard_connection()` 原样迁移；保留 `stock_daily_database/...` 的错误和清理诊断文本，连同原有 driver 检查、连接只读、事件监听、`ceil(remaining * 1000)` 毫秒的 SQL 超时、取消时原分类、listener 移除、会话关闭、连接失效处理、主异常优先与无提交规则。旧入口无重导出。 |
| [`src/app/dependencies/index_daily_technical_indicators.py` 85–90 行](../../src/app/dependencies/index_daily_technical_indicators.py#L85) 与 [`src/app/dependencies/index_period_technical_indicators.py` 54–66 行](../../src/app/dependencies/index_period_technical_indicators.py#L54) | 调用同一个 `open_technical_indicator_read_session()`。日线 Prod 的 `build(session)` 仍全程处于原会话里。周月线保持 `use_dg and end_date is not None` 才无会话，其他情况原会话只覆盖 `read_page()`，后续 `query_period_kline()` 保持当前时机。 |

测试迁移至相同的调用点。`tests/test_stock_kline_factor_mapping.py:11` 使用新函数名。`tests/stock_daily_kline_helpers.py:147`、`tests/test_local_web_reference_data.py:245`、`tests/app/technical_indicators/test_stock_daily_source_repair.py:100`、`tests/app/technical_indicators/test_stock_daily_integration.py:360` 更新对股票 App 模块中实际导入的符号名。同一 integration 测试 `test_database_session_ownership_and_timeout()` 在原第 507 行改为导入 `src.app.runtime.technical_indicators.read_session`，原第 575–577 行改为替换该模块实际引用的 `event.listen/contains/remove`，原第 586 行直接调用新的会话函数。保留全部会话分支、故障注入、断言和预期值。

阶段 1 回归中发现 `tests/test_local_web_reference_data.py:test_stock_daily_reference_reads_share_the_existing_deadline()` 原夹具用 `object.__new__()` 跳过后端构造，未设置 `runtime`。在 `c58b840e4` 原源码与原测试上复现同一 `AttributeError`，因此旧用例进不到 DG 读取及故障注入。修正该用例的装配，使用临时 DG 配置创建并关闭实际 `TechnicalIndicatorRuntime`，用正常构造器创建后端。保留原 4 秒、3 秒传参和拒绝 PostgreSQL 的断言，明确断言现有 `stock_daily_reference_data/deadline` 错误。业务代码仍按 §3 只迁移和改名。

## 4. 指数公共清单、校验与指标组装

以下服务相对于 `src/biz/services/wealth/market/index_detail/`。

| 目标文件与函数 | 实施要求 |
| --- | --- |
| `index_kline_calculations.py` · `INDEX_MA_PERIODS`、`INDEX_COMMON_CALCULATIONS`、`index_daily_calculations(ts_code, *, include_price_and_nine_turn)`、`index_period_calculations()` | 七个 MA 周期按原顺序 `5, 10, 20, 30, 60, 90, 250`，随后 BOLL `period=20, multiplier=2`、MACD `fast=12, slow=26, signal=9`、KDJ `window=9, k_period=3, d_period=3`。日线按原开关追加 `price`、`nineturn`，最后仅上证追加 `trend_channel`。周月线为 `price` 在前、公共指标在后。App 两个 `CalculationRequest` 只换清单来源。日线版本表仅用于保留现有日线检查。 |
| `index_kline_result.py` · `validate_index_common_calculation_fields(ts_code, calculations, row_count)` | 从现有 `apply_calculated_kline_factors()` 分离校验。以 `(calculation_id, tuple(sorted(dict(parameters).items())))` 为键，使用 `dict(item.fields)`，只新建字典并引用原值元组。先检查输入实例数与去重后实例数等于公共清单，再按原清单和字段顺序检查名字和长度（各 MA `value`，BOLL `upper, middle, lower`，MACD `dif, dea, hist`，KDJ `k, d, j`），准确复用 `本页指标实例不完整` 与 `指标结果字段不完整：{id}.{field}`。返回已验证的字段字典。保留原有对额外公共输出列的处理，不把日线版本检查加到周月线。 |
| 同一文件 · `count_calculated_kline_missing(rows, fields_by_calculation, preceding_rows)` | 对于每根 K 线，统计行情列 `open/high/low/close/pre_close/change/pct_change/vol/amount` 的 `None` 数，加上 MACD 的 `dif/dea/hist` 与 KDJ 的 `k/d/j` 的 `None` 数。每个 MA 仅在 `preceding_rows + index + 1 >= period` 时计缺，BOLL 三列仅在有效根数达到现有周期 20 时计缺。按缺失字段计数，不按缺失 K 线计数。趋势通道继续单独按强合同检查，本地九转继续单独检查，二者都不加入缺项数。判定使用原值，在 DTO 转型前完成。 |
| `index_detail_value_conversion.py` · `to_float(value)` | 沿用 `None → None`、其他值 `float(value)` 及原错误行为。新旧指标组装沿用同样的数值表示。趋势通道保留现有有限数值检查及 DTO 转型，不增加中间舍入。 |
| `index_detail_field_mapper.py` · `require_index_kline_identity(identity_row, *, ts_code)`、`build_index_kline_bar_fields(row)`、`build_kline_bar(row)` | 身份函数搬运原 `_build_identity_or_raise()`，`build_identity()` 规则不变。两个新服务使用 `build_index_kline_bar_fields()` 复用行情显示字段。`build_kline_bar(row)` 与旧列映射由直读预计算结果路径继续使用。只被算子日线调用的 `build_index_sse_daily_kline_bar()` 由日线服务构造原 DTO 取代，移除旧定义。 |

`compose/` 新增 `__init__.py` 和下列模块。输入为已校验的结果列和当前 `row_index`，没有 I/O、算子调用、策略判断、按标的开关或跨业务导入。

| 模块与函数 | 输入、输出及转换 |
| --- | --- |
| `compose/ma.py` · `build_index_ma_factors(fields_by_calculation, row_index)` | 按清单中的七个 MA 参数取 `value[row_index]`，沿 `to_float()` 组 `IndexMovingAverageDto` 的 `ma5/ma10/ma20/ma30/ma60/ma90/ma250`。 |
| `compose/boll.py` · `build_index_boll_factors(fields, row_index)` | 依 `upper/middle/lower` 取值并转 `IndexBollDto`，列校验仍按原 `upper, middle, lower` 顺序。 |
| `compose/macd.py` · `build_index_macd_factors(fields, row_index)` | `dif → dif`、`dea → dea`、`hist → macd`，转 `IndexMacdDto`，不创建 `macd_bfq`。 |
| `compose/kdj.py` · `build_index_kdj_factors(fields, row_index)` | `k/d/j` 同名取值，转 `IndexKdjDto`。 |
| `compose/trend_channel.py` · `build_index_trend_channel_factors(fields, row_index)` | 从 `index_detail_field_mapper.py` 移入现有实现。`short_upper/short_lower/long_upper/long_lower` 对应 `shortUpper/shortLower/longUpper/longLower`，仍返回 `IndexTrendChannelFactorsDto`。 |
| `compose/common.py` · `build_index_common_factors(fields_by_calculation, row_index)` | 直接调用上面的四个公共指标函数，固定按 `ma`、`boll`、`macd`、`kdj` 返回原类型对象的字典，两种周期的业务服务各自选择 `IndexKlineFactorsDto` 或已有上证类型。趋势通道由日线服务单独调用。 |

旧行情行映射涉及 [测试 `test_index_detail_field_mapper.py`](../../tests/test_index_detail_field_mapper.py) 及 `index_detail_kline_query_service.py:281` 的预计算结果入口，保持这条真实消费者链。更新 [`test_index_trend_channel_mapping.py` 11–14、70–150、155–228 行](../../tests/test_index_trend_channel_mapping.py#L70) 的导入和断言目标。清单从新模块测试，`_split_daily_results()` 从日线服务测试，指标改用独立字面结果列测新 builder，含四轨的类型经日线服务或实际接口序列化核对。原 `build_kline_bar(row)` 的独立映射用例继续验证原接口字段。

## 5. 指数日线、周月线的逐段交接

### 5.1 日线

保留 [`src/biz/api/wealth/market/index_detail.py:query_kline_response()` 166–205 行](../../src/biz/api/wealth/market/index_detail.py#L166) 的鉴权和分支。当前 Prod 只有上证且 `limit <= 500` 进入算子，其他现有日线请求继续直读，原日线入口可接收至 2,000 的合同原样保留。本地已经接算子的日线保留现有 `runtime.config.max_output_rows` 检查。`index_detail_debug.py` 继续复用同一查询和 `debug_response.kline_response()` 投影。后端类型、OpenAPI 描述及前端 `useIndexDailyHistory.ts`、`indexDetailViewModelAdapter.ts` 均无需改动。

| [`index_detail_kline_query_service.py`](../../src/biz/queries/wealth/market/index_detail/index_detail_kline_query_service.py) 原代码 | 修改和交接位置 |
| --- | --- |
| 45–79 行，旧常量同时供直读和算子路径使用 | 旧列 `_TECHNICAL_REQUIRED_FIELDS`、`_MA_FIELDS` 和直读 `_count_non_ma_missing()`、`_has_ma_missing_after_effective_history()` 留给旧路径。`_SSE_FACTOR_FIELDS` 由 §4 的算子字段清单取代。`SSE_DAILY_AUX_FIELDS` 仍由 Prod 查询使用。 |
| 175–289、429–508 行，直读预计算指标 | 只更新身份 helper 调用。保留北证 50 的来源选择、是否检查早期有效历史、落后判断、空页、未分页 meta 和 `build_kline_bar(row)`。这条路径的列名和缺项算法照旧。 |
| 291–321、343–349 行，本地取数及控制 | 保留查身份、下界、原 `datetime.now()`、显式端点与默认上下文分支、`calculate(query_end, lower, limit)` 和已读 calendar facts。存在 `result` 时立即调用 `IndexDailyKlineService.prepare_local_result(ts_code, calculated)`，保留在可能发生的后续 `resolve_local_context()` 前完成原检查。`result is None` 和起点前空窗继续空页。保留最后的 `check_active()`，然后调用日线 `assemble()`。 |
| 322–342 行，本地结果检查和辅助行情 | 移入 `prepare_local_result()`。依次校验 `facts.target_bars` 的交易日与 `result.times`、`range.count`，执行原 `_split_daily_results(..., include_price_and_nine_turn=True)`，从 `price` 列提取行情，先按原规则生成九转标记，再构造只有行情与辅助字段的行。`volume / 100`、`amount / 1000`、`pct_chg` 口径沿用。从 §4 的函数取得公共字段和缺项数，以 `calculated.selection.preceding_rows` 为有效历史基数，游标继续来自 `facts.previous_target_date`。 |
| 353–381、387–390、421–427 行，Prod 取数 | 保留 `_PROD_SOURCE_ORIGIN` 及 `resolve_sse_kline_context()` 选日期方式。取得 `(result, preceding_rows, target_ohlc)` 后先检查日期和 OHLC 长度，再调用一次原 `_read_sse_auxiliary()`。日期或 OHLC 不合法时仍在辅助 SQL 前失败。按原查询日期键序检查辅助行，再组原行情行，沿用 `vol`、`amount`、`pct_chg` 不再换算的现行行为。游标仍为满页时原窗口的上一交易日，并按原 `start_date` 截断。 |
| 382–386 行，Prod 结果检查 | 行情行建立后调用 `IndexDailyKlineService.prepare_prod_result(ts_code, rows, result, preceding_rows)`。按现行顺序校验 `range.count`，再 `_split_daily_results(..., include_price_and_nine_turn=False)`、公共字段校验和缺项统计。保留无日期时不调用算子或辅助 SQL。 |
| 95–114、142–159、392–419 行 | `_split_daily_results()` 和 `_build_nine_turn_markers()` 搬到 `index_daily_kline_service.py`。保留实例键、完整集合及算法版本校验，现有上证四轨无缺字段、等长、有限值检查，九转计数长度与范围互斥检查和原提示。由 `IndexDailyKlineService.assemble()` 取代 `_calculated_daily_response()`。 |

`index_daily_kline_service.py` 只依赖已有业务 schema、展示/状态规则、算子结果类型与本域 `compose/`。新增仅由该服务产生的 `IndexDailyCalculatedPage`，字段为行情 `rows`、`common_fields`、`trend_fields`、`nine_turn_markers` 和 `missing_count`。`prepare_local_result()` 和 `prepare_prod_result()` 只处理已读数据。`assemble(*, context, identity, page, start_date, limit, next_end, include_nine_turn)` 接收它和原查询上下文，`context` 沿用 `MarketPageContextLike`，空页直接传 `page=None`。查询负责传现行 `next_end`，本地从 `source_facts.previous_target_date` 按原有结果分支赋值；Prod 继续从原窗口算游标。空页的 `missing_count` 仍为 `None`，本地九转字段仍为 `[]`，Prod 仍无九转字段。

`assemble()` 沿原优先级确定 `expectedTradeDate` 和状态。每根使用 `build_index_kline_bar_fields()` 得到行情字段，再取 `compose/common.py` 的指标，收成普通 `IndexKlineBarDto`。上证本页有行时，按旧调用的求值顺序先调用 `compose/trend_channel.py` 构造四轨，再转换行情和公共指标，构造原 `IndexSseDailyKlineBarDto` 和 `IndexSseDailyKlineFactorsDto`。按本地/Prod 与上证/普通的原选择返回原 DTO 与 `missing_count`，保留 `IndexDetailSseKlineMetaDto` 的 `nextEndDate` 和 debug 投影基于响应类型的分支。检查无须把四轨或指标值写回行情行。

### 5.2 周线、月线

[`src/app/dependencies/index_period_technical_indicators.py` 22–79 行](../../src/app/dependencies/index_period_technical_indicators.py#L22) 继续原能力探测、App 请求时机、投影和 JSON 编码。阶段 2 只换清单来源，沿用阶段 1 的会话函数。现有 `latest_rows` 分支对应 `calculate_with_source()`，其他保留 `calculate()`。

| [`index_detail_period_kline_query_service.py`](../../src/biz/queries/wealth/market/index_detail/index_detail_period_kline_query_service.py) 原代码 | 修改和交接位置 |
| --- | --- |
| 23–36 行 | `IndexPeriodPage` 留在查询文件，去掉日线继承与导入。周月线装配查询所需的原依赖，另持有 `IndexPeriodKlineService`。新增服务不导入该查询或 `IndexPeriodPage`。 |
| 38–66 行 | 保留标的校验、DG/Prod 交易日历、查身份、未传截止日时的报价查询，以及 `expected` 计算。只改为直接调用 `require_index_kline_identity()`。 |
| 67–118 行 | DG 从 `calculate_recent()` 的 `source_facts` 组本页和历史游标，Prod 用 `index_period_page(..., limit=limit + 1)` 做当页选择。有需要才保留原 `index_period_boundary()` 检查，日期顺序、空窗、延迟、发布范围缺数据、`check_period_key()` 校验和超一根的裁剪全部照旧。 |
| 120–158 行 | 查询仅按原条件取得 `result`。若 `page.rows` 空，跳过 `calculate`。有行时，DG 复用 `page.result`，Prod 原样调用 `calculate(page.periods[0], page.cutoffs[-1])`。把明确的命名字段传给 `IndexPeriodKlineService.assemble()`。 |

`src/biz/services/wealth/market/index_detail/index_period_kline_service.py:IndexPeriodKlineService.assemble(*, ts_code, context, index_ref, auxiliary_rows, periods, cutoffs, end, expected, next_end, result, pct_scale, period, start_date, limit)` 接收原请求标的、本页已有值和临时结果。诊断继续使用查询参数 `ts_code`，回包继续使用已取到的 `index_ref`。`pct_scale` 由查询传现值，Prod `100`、DG `1`。函数按原顺序做以下工作。

1. 若有行情行，验证 `result.times == periods`、`result.source_as_of == cutoffs`、`result.range.count == len(auxiliary_rows)`。保留 `price` 的原实例选择方式和六列存在、长度检查、错误名称及顺序。
2. 按 `source_as_of` 和辅助行逐根拼价格和辅助数据，保持涨跌幅缩放、成交量 `/100`、成交额 `/1000`、原 `None` 和交易日。用 §4 的公共字段校验与缺项统计替换对旧日线函数的调用。有效历史数仍用 `result.statistics.source_rows - result.range.count`。
3. `IndexDetailStatusResolver.resolve()` 继续取 `expected` 和本页末日期，使用原空页与缺项数。使用 `build_index_kline_bar_fields()` 和 `compose/common.py` 得出行情及指标，构建原 `IndexKlineBarDto`、`IndexKlineFactorsDto`、`IndexDetailKlineResponseDto`、`IndexDetailSseKlineMetaDto`。固定原状态、分页和空页时 `missing_count=None`。已有不含日线趋势通道和九转的周月线合同照旧。

## 6. 实施顺序与验收

### 6.1 三个推进阶段

各阶段按顺序推进。上一阶段完成对应验收后，才进入下一阶段。三个阶段的验收证据分别见 §7、§8、§9。

阶段 1 的前后对照优先复用 `tests/app/technical_indicators/test_stock_daily_source_repair.py` 的本地股票日线、周月线，`tests/web/test_stock_daily_technical_indicator_api.py` 的股票 Prod 路由测试，`tests/app/technical_indicators/test_index_daily_kline_integration.py` 的本地指数日线，以及 `tests/app/technical_indicators/test_index_daily_prod_trend_channel.py` 和 `tests/web/test_wealth_index_detail_weekly_monthly_api.py` 的临时 PostgreSQL 测试。区分真实算子和测试替身，用现有 `.venv` 和 `PYTHONPATH=packages/technical_indicators/src:.` 运行。临时采样和原始回包放在 `/private/tmp`，在本文记录可复验的样本、对照摘要和限制。

| 阶段 | 工作范围 | 完成条件 |
| --- | --- | --- |
| **阶段 1　记录基线、迁移只读会话并完成股票改名** | 实施 §3 前，通过当前入口记录股票和指数代表样本的 JSON、请求参数、日期上下文、读取与计算次数。保留独立字面预期，用于核对 `hist → macd`、MA 周期、短历史空值、四轨和九转。随后把 `open_technical_indicator_read_session()` 迁到 App 技术指标运行目录并切换三个入口，完成股票组装函数改名及测试引用更新。 | 基线可重跑。股票日线和周月线定向回归通过，三个入口的只读会话、超时、取消和清理行为与基线一致，旧会话名和旧股票函数名无调用。 |
| **阶段 2　完成指数日线、周月线组装拆分** | 按 §4–§5，在同一次完整改动中迁移指数公共清单、校验、缺项统计、指数数值转换、各 `compose/` 函数及日线和周月线组装服务。切齐 App、查询与测试调用，移除算子路径写旧指标列的操作，以及周月线对日线查询的继承与导入。 | 指数日线与周月线使用新组装路径，现有直读预计算入口仍按原口径运行。定向测试覆盖算子原字段、旧预计算字段、正常短历史和错误分支。源码引用核查通过，再进入整体验收。 |
| **阶段 3　完整回归与独立对照审计** | 用阶段 1 的相同请求和样本，对照本地和 Prod 的股票、指数日线及周月线，覆盖普通与 debug、首批与续页、空页、故障和取消。另在改造前提交和当前提交上，用相同的隔离 PostgreSQL 样本跑股票 Prod 日、周、月 K 线的实际 API、只读会话、行情读取和算子。逐项核对 §6.2 的回包、数据源、读取与计算次数、权限、异常、性能及消费者。 | 回包和接口行为与基线一致，相关依赖按 §2 清零，原九转独立入口继续可用。记录所有验证证据和未通过项。发现差异则回到对应阶段修正并重验，全部通过后完成本次架构改造。 |

原架构改造时，Prod 股票日线九转旧能力删除暂缓，主要指数日线趋势通道扩展另行实施。现行趋势通道扩展见 [§10](#major-index-daily-trend-channel-lld)。

### 6.2 回归与独立审计清单

验收使用实际路由、响应模型和独立样本。改造前后使用相同输入和日期上下文，每条反向用例须能触发原行为。

| 覆盖范围 | 必须对照的内容 |
| --- | --- |
| 股票 `tests/test_stock_kline_factor_mapping.py`、`tests/test_stock_daily_kline_service.py`、`tests/test_stock_period_kline_service.py`，以及 `tests/web/test_wealth_stock_detail_api.py` | 对照首屏、续页、普通 Prod 日线、周线和月线。根日期、OHLC、MA/BOLL/MACD/KDJ、九转、四轨、首屏报价、空值、分页、单位及错误不变。反例覆盖根数错位、日线结果校验失败及周月线不依赖四轨。 |
| 指数 `tests/app/technical_indicators/test_index_daily_kline_integration.py`、`tests/app/technical_indicators/test_index_daily_prod_trend_channel.py`、`tests/web/test_wealth_index_detail_dg_kline.py`、`tests/web/test_wealth_index_detail_weekly_monthly_api.py`、`tests/web/test_wealth_index_detail_api.py` | 对照 DG 上证与非上证日线、Prod 上证首批/续页、501 根仍走预计算分支以及 DG/Prod 周线与月线。普通和 debug 的字段、标记、单位、状态、缺项数、游标和日期相同。反例覆盖日期错位、字段缺失、上证四轨非法和本地九转非法；正常短历史、空页、数据延迟与已发布范围内缺失分别验证。沿用相同 `check_active` 和辅助查询时机，在可观察边界证明错误分类和读取次数一致。 |
| 指数指标级 `tests/test_index_trend_channel_mapping.py`、`tests/test_index_detail_field_mapper.py` | 分开核对算子原字段和预计算旧列两条路径。新增针对原规则的缺项统计回归，至少覆盖 MA 与 BOLL 各自临界根数前后、同一根多个字段为 `None`、MACD/KDJ 数值为零、正常无缺项和真正缺项。注册清单顺序和已存在的版本合同不变。 |
| App 只读会话 `tests/app/technical_indicators/test_stock_daily_integration.py:test_database_session_ownership_and_timeout`，加指数日线与周月线现有接口集成 | 确认正常只读、查询超时、驱动不匹配、取消、清理失败和主异常优先仍按原协议；用同一真实临时 PostgreSQL 路径核对分支、游标与异常。 |
| 依赖和消费者 | 通过引用检索、CodeGraph 与分层护栏验证：`index_stock_calculation_results` 和 `open_stock_daily_read_session` 无源码或测试调用，两个指数 App 入口无股票 App 导入，指数周月线查询与 App 入口无日线查询导入，`apply_calculated_kline_factors` 无实现及调用。检查 `compose/` 只有本域服务及数字/DTO 依赖。保留并校验原独立九转入口与 OpenAPI schema。前端历史消费回归用 `wealth/src/features/stock-detail/controller/useStockDailyHistory.test.tsx` 和 `wealth/src/features/index-detail/api/indexDailyHistoryRequests.test.tsx`；不修改页面。 |

**性能、失败与中断。** 沿用 [`src/foundation/config/settings.py` 的现行限制](../../src/foundation/config/settings.py#L85)，包括 `TECHNICAL_INDICATOR_MAX_INPUT_ROWS`、`TECHNICAL_INDICATOR_MAX_OUTPUT_ROWS`、`TECHNICAL_INDICATOR_MAX_SOURCE_FILES`、`TECHNICAL_INDICATOR_REQUEST_MEMORY_BYTES`、`TECHNICAL_INDICATOR_TOTAL_TARGET_MS` 和 `TECHNICAL_INDICATOR_CLEANUP_RESERVE_MS`，同一环境使用相同配置值。保留 [`_execute()` 的工作期限和取消处理](../../src/app/runtime/technical_indicators/execution.py#L90)。对每个样本记录前后实际目标根数、源调用和读取次数、计算次数及耗时。同一成功请求中的算子次数、读取次数和读取范围与基线一致。正常空页、校验失败及取消也按基线对照，避免后移检查后增加一次 SQL 或文件读取。内存中保留每个指标结果元组的引用，减少逐根写旧字段的步骤。组装层不写数据库或文件，不加重试或持久化。请求失败仍走原错误与资源清理。验证被中断时只重新发对应原请求，记录重跑与独立回归花费。现阶段没有新增毫秒阈值，开发前后以同一环境的测量记录与原预算验收。

**验收环境。** 先用现有仓库环境运行定向测试，用生产者生成的临时 DG 文件与临时 PostgreSQL 验证实际读链，以及正常、空页和错误响应。隔离夹具与调用替身所覆盖的部分分别记录。通用 Web 回归在导入应用前设置 `APP_ENV=test`，通过 `GOLDENSHARE_ENV_FILE` 指向本任务的临时空配置文件，避免工作区 `.env` 选择本地路由。阶段 3 的股票 Prod 对账按确认范围使用同一份有界的隔离 PostgreSQL 样本，保留原始业务单位及字段。正式数据、线上配置和部署在本 LLD 执行范围之外。三个阶段的实际证据见 §7–§9。

**已完成的设计核对。** 单独运行现有缺项统计函数，与 §4 的直接读取算子列规则对照。使用 16 组历史根数，分别覆盖无缺项、25 个字段各自缺项及同根全部缺项，共 432 组构造输入，计数一致。该检查只验证设计公式，运行时取数、组装与接口回包按上表验收。

## 7. 阶段 1 实施与独立对照审计（2026-11-27）

阶段 1 已通过。迁移的只读会话实现位于 [read_session.py](../../src/app/runtime/technical_indicators/read_session.py)，股票新名称位于 [stock_kline_factor_mapper.py](../../src/biz/services/wealth/market/stock_detail/stock_kline_factor_mapper.py#L14)。审计以 `c58b840e4` 的源码为对照，再单独检查实际差异、测试、回包和读取记录。

- **引用与会话行为。** CodeGraph 确认新会话函数有四处调用，分布在三个原 App 入口，股票新函数仍只有两个业务调用方。逐文件对照确认，会话函数体和装饰器除改名外逐字符相同。四处调用与各自的会话开始、结束和异常边界除导入及改名外相同。股票三个映射及组装文件除函数名外相同。旧符号在 `src/`、`packages/` 和 `tests/` 的 Python 源码无引用。原故障注入断言保留，DG 参考数据超时用例的原夹具问题及修正见 §3。
- **回包基线。** 以 §6.1 的既有夹具使用同一批请求。改造前后各 14 个测试全部通过，各记录 48 个 K 线请求。股票为日线 13、周线 2、月线 2。指数为日线 9、周线 16、月线 6。状态码各为 40 个 200、1 个 404、7 个 500，含用例明确断言的错误响应。请求参数、状态、响应类型及 JSON 按请求逐条一致，只忽略随请求时间自然变化的 `pageContext.generatedAt`，实际交易日、游标、价格、指标、九转、四轨和 debug 诊断均参加对照。
- **读取与计算。** 每个请求的实际观测计数逐项一致。真实算子执行 38 次，另有 2 个股票 Prod 路由请求使用 SQLite 和算子替身，测试各断言一次计算请求。临时 PostgreSQL、DG 行情及参考数据按调用位置分别计数。对照包括 203 次 PostgreSQL SQLAlchemy 查询事件、57 次算子 PostgreSQL 查询调用、57 次 Lake 定位查询，以及 9 次股票周月线分区读取，前后各相同。调用位置可能有层级关系，各项不相加为物理读次数。逐请求耗时已记录，本批样本中位数为 70.8 → 65.6 毫秒，最大为 116.9 → 125.2 毫秒。这是隔离回归实测，验收仍使用 §6.2 的原工作期限。
- **定向回归。** 扩展回归 110 项通过，涵盖股票组装与接口、会话故障注入、取消和资源释放、DG 参考数据及分层护栏。其中另用隔离 PostgreSQL 对照搬迁前后的会话，验证事务开启只读、已设置正的 SQL 超时且退出后连接归还。隔离测试没有连接正式 Prod。

保留本地临时对照原始记录 `/private/tmp/goldenshare-kline-phase1.WCtgXR/before-timed.jsonl`、`/private/tmp/goldenshare-kline-phase1.WCtgXR/after-timed.jsonl`，以及同目录的 `kline_capture.py` 和 `compare_kline.py` 供阶段 3 使用。归一化结果的 SHA-256 为 `f5b9f49afe3c4c3f86ff99adcb174eea13fec62f906c91a4fa3de6f41b9fc2b0`。阶段 1 收尾时，阶段 2、3、主要指数趋势通道扩展和 Prod 股票九转旧能力清理均未启动。

## 8. 阶段 2 实施与独立对照审计（2026-11-27）

阶段 2 通过。独立核对以 `199d16e13` 为源码比较点，覆盖 App 入口、原查询、移出的校验和组装、回包与消费方。

- **依赖与职责。** 周月线 App 从 [指数请求清单](../../src/biz/services/wealth/market/index_detail/index_kline_calculations.py) 取清单。[周月线查询](../../src/biz/queries/wealth/market/index_detail/index_detail_period_kline_query_service.py) 已去掉日线继承与导入。计算结果分别交给 [日线组装服务](../../src/biz/services/wealth/market/index_detail/index_daily_kline_service.py) 和 [周月线组装服务](../../src/biz/services/wealth/market/index_detail/index_period_kline_service.py)。CodeGraph 和源码引用复核覆盖公共校验、缺项统计、指标入口和权重使用的数值转换。算子路径已移除 `apply_calculated_kline_factors()` 和旧列写入，MACD 的 `hist` 直接交给 `compose/macd.py`。预计算结果入口仍用原行情行组装。权重查询只更新 `to_float()` 的导入。
- **错误和取数时机。** 逐函数对照确认，日线预计算读取、辅助 SQL、周月线选页以及日线实例、版本、四轨和九转校验保留原行为。新增对照用例证明 Prod 日线日期或 OHLC 不匹配时在辅助 SQL 前失败，本地九转错误在后续上下文解析前失败。缺项统计使用实际旧函数与新实现，逐项对照 §6.2 的 432 组构造输入，结果一致，传入的行情行没有被写入指标字段。
- **相同输入对照。** 重跑 §7 的 14 个用例、48 个请求，逐条核对 HTTP 状态、业务 JSON、读取与计算计数，均一致。只归一化 `pageContext.generatedAt`。对照包括本地上证和非上证、Prod 上证与预计算分支、周月线及既有失败响应。股票 Prod 路由中有两个请求继续使用原 SQLite 和算子替身。48 个隔离请求中位数 66.0 毫秒、最大 133.4 毫秒，仍按现有工作期限验收。阶段 2 原始对照记录为 `/private/tmp/goldenshare-kline-phase2.TdCkU2/after-timed.jsonl`，归一化摘要与 §7 一致。
- **回归。** 126 项后端定向用例通过，覆盖字段映射、真实临时 DG 与 PostgreSQL、普通与 debug、缺页、取消、旧预计算结果、指数权重与独立九转接口。股票与指数的前端历史加载用例共 12 项通过。未触及正式环境。阶段 3 的完整对照审计待单独推进。

## 9. 阶段 3 完整回归与独立对照审计（2026-11-27）

阶段 3 通过。对照改造前 `c58b840e4` 和验收时 `56e0e99e1`，确认日、周、月 K 线的接口行为、取数和算子调用符合 §6.2。阶段 3 仅补充验收与文档记录。

### 9.1 股票 Prod 隔离 PostgreSQL 对照

两份源码分别启动临时 PostgreSQL，使用相同的测试输入和设置。通过 `GET /api/v1/wealth/market/stock-detail/kline` 调用实际 Prod 路由、应用只读会话、PostgreSQL 行情读取、算子和响应模型。测试固定市场时间，通过临时数据库写入合成行情。基础表用当前模型创建，停复牌查询视图按[正式迁移中的投影](../../alembic/versions/20260828_000155_make_suspend_d_raw_view.py)创建。数据库和算子均实际运行。外层使用测试应用装配，未连接线上网关、正式数据库或正式 DG。

样本窗口为 2026-07-01 至 2026-09-11，包含 52 根有效日 K、11 根周 K、3 根月 K，以及一次全天停牌和一次复权比例变化。每个周期各验首批、debug、较早截止日和空页。周线按回包游标续页，日线和月线按已有截止日期语义回查。另测非法周期、不存在的股票、缺复权因子和启用认证后的匿名请求。

| 首批 | 返回 K 线根数 | 算子实际处理的源行情行数 | 记录到的 SELECT/WITH 次数 | 算子调用 |
| --- | ---: | ---: | ---: | ---: |
| 日线 | 52 | 52 | 17 | 1 |
| 周线 | 2 | 11 | 5 | 1 |
| 月线 | 3 | 3 | 4 | 1 |

- **回包。** 16 个请求的 HTTP 状态、业务 JSON、SQL 与参数、算子调用和处理记录逐条一致，只将单次测量耗时排除出逐值比较。用独立预期核对日线价格、停牌、复权、日线基础指标、四轨、短历史空值及上升九转标记，并核对周月线日期、单位、已有分页语义和指标字段。异常分别保留 400、404、500、401；非法周期及未认证请求在 SQL 和算子执行前返回。
- **只读与耗时。** 每个周期首批均观察到应用会话的只读选项和算子连接的只读事务。每次请求结束连接均已归还。两次 16 请求的中位耗时为 53.0、60.7 毫秒，最大耗时为 1102.5、847.4 毫秒。数据仅反映隔离样本，按现有期限验收，不用于推算线上负载。便于检查处理批次，验收将转换批大小固定为 8 行，改造前后设置相同。

### 9.2 其余回归和独立审计

- **本地与指数基线。** 重放 §7 的 48 个请求，只归一化 `pageContext.generatedAt`，业务 JSON、SQL 和 DG 读取计数、算子执行计数与基线一致。其中包含 38 次实际算子执行，原有两个股票 Prod 替身请求由 §9.1 的实际 PostgreSQL 链路补足。前后中位耗时为 70.8、66.8 毫秒，最大为 116.9、117.6 毫秒。
- **失败、取消与资源释放。** 另在两份源码上各跑 14 项用例。40 个 HTTP 请求的回包和读取、计算计数一致，覆盖指数 DG/Prod 周线选页失败与取消、非法参数与权限、股票本地日线合同失败和同请求重跑。另用独立故障注入对照股票会话超时设置、驱动不匹配、清理失败、主异常优先与取消后释放。临时监听器首次与清理故障替身冲突，修正采集脚本后在两份源码上完整复跑通过。后端定向回归 259 项通过，耗时 48.85 秒。前端股票和指数历史加载 12 项通过。
- **依赖与正式消费者。** 用 CodeGraph `codegraph_explore` 核对股票、指数入口、只读会话、查询、组装和调用方，再用源码、回归与分层测试确认 §2 的交叉引用已清除。将原函数名归一后比较源码结构，确认只读会话函数和股票指标字段映射函数的实现、签名与装饰器均一致。指数日线和周月线各用自己的查询和组装服务，算子结果直接交给逐指标函数，原预计算日线分支仍用行情行组装。股票与指数的旧独立九转入口通过回归，股票 OpenAPI 和前端历史加载合同与基线一致。API、DTO、算子包及前端业务源码与本轮改造前比较点无提交差异。

对照记录保存在 `/private/tmp/goldenshare-kline-phase3.mVRJk3`。其中 `test_stock_prod_kline_compare.py`、`compare_stock.py`、`stock-before.json`、`stock-after.json` 对应 §9.1，去掉耗时后的 SHA-256 为 `618f7f4c3114d315b3c6b362325a5840c33d6d356927266f1ccef5e1ed4ecd03`。`stage3-common-isolated.jsonl` 与 §7 的摘要一致。`failure-replay-before.jsonl` 和 `failure-replay-after.jsonl` 的归一化 SHA-256 为 `1017df19bf9a055a63b1c60188e45c08030558d44ac31f4c54becf7bac852649`。源比较点可从 Git 重建，测试使用现有 `.venv` 和任务临时空配置文件。

<a id="major-index-daily-trend-channel-lld"></a>

## 10. 主要指数日线趋势通道扩展 LLD（2026-11-30）

### 10.1 范围与现行入口

本地和 Prod 的指数详情页对 `majorIndices / CN_A` 当前十个指数开放日线四轨。上证已接入，新增深证成指、创业板指、科创 50、沪深 300、中证 500、中证 1000、北证 50、中证 A500、上证 50。`IndexDetailUniverseService.require_supported()` 使用现有配置校验，普通和调试都沿用这个入口，名单外继续返回 `ID_NOT_FOUND`。股票、指数周月线、分钟线、波段核对和量化结构沿用现行范围。DG 生产、Prod 发布数据、表结构、正式历史数据和算子库公共请求合同均沿用现状。 [方案 §5](technical-indicator-kline-composition-refactor-plan-v1.md#5-后续功能改造主要指数日线趋势通道) · [配置](../../src/biz/services/wealth/config/definitions/major_indices.cn_a.v1.json) · [名单校验](../../src/biz/services/wealth/market/index_detail/index_detail_universe.py#L50)

- **本地。** `page-init` 经 `IndexDailyLakeReader.latest_daily_quote()` 按本地起点查盘口。`query_kline()` 经 `run_index_daily_kline()` 传入截止日及期望根数，由算子读取同一来源的 DG 普通指数日线 `silver/index_daily`。保留起点过滤、交易日历校验和续页游标。 [盘口](../../src/biz/queries/wealth/market/index_detail/index_detail_page_query_service.py#L59) · [日 K](../../src/biz/queries/wealth/market/index_detail/index_detail_kline_query_service.py#L31) · [本地分区下界](../../src/foundation/clients/local_lake/technical_indicator_price_source.py#L109)
- **Prod。** `IndexDetailQuery.load_latest_quote()` 和算子 PostgreSQL 读取器均用 `core_serving.index_daily_serving`。盘口及目标 K 线共用 `prod_index_daily_origin(ts_code)`，保留深证成指 `2010-01-04`、科创 50 首根完整 K 线 `2020-01-02` 以及其他指数已核实的起点。其他指数的预热读到各自起点为止。Prod 上证沿用展示起点前价格预热，起点之前的记录不进入页面或游标。 [盘口 SQL](../../src/biz/queries/wealth/market/index_detail/index_detail_query.py#L61) · [Prod 选页和预热](../../src/foundation/clients/technical_indicator_postgres.py#L270) · [各指数起点](../../src/foundation/clients/technical_indicator_stock_daily.py#L11)

### 10.2 后端逐文件修改与回包

| 位置 | 修改要求 |
| --- | --- |
| [App 日线入口](../../src/app/dependencies/index_daily_technical_indicators.py#L47) · [算子清单](../../src/biz/services/wealth/market/index_detail/index_kline_calculations.py#L19) · [日线查询](../../src/biz/queries/wealth/market/index_detail/index_detail_kline_query_service.py#L31) | 日线请求通过已有名单校验后，`index_daily_calculations()` 统一在原清单尾部追加无参数 `trend_channel`，同步 App 和日线结果校验调用方。保留 `security_type=index`、`period=day`、`adjustment=none`。日期窗口只传 `end` 和 `latest_rows`。每个非空页用一次 `calculate_with_source()`，高低价来自同批基础行情。`index_period_calculations()` 保持原清单。 |
| [日线组装](../../src/biz/services/wealth/market/index_detail/index_daily_kline_service.py#L50) · [逐指标组装](../../src/biz/services/wealth/market/index_detail/compose/trend_channel.py#L6) | `_split_daily_results()` 依据同一个日线清单核对实例、参数和版本。四条结果列必须齐全、每列长度等于目标日期数、值为有限数；`prepare_calculated_result()` 继续核对目标行情和结果日期逐根一致。`assemble()` 对每根有效日 K 调用现有 `build_index_trend_channel_factors()`。该函数继续只映射 `short_upper`、`short_lower`、`long_upper`、`long_lower` 到 `shortUpper`、`shortLower`、`longUpper`、`longLower`，单位为指数点。MA、BOLL、MACD、KDJ 和九转按现行流程组装。 |
| [盘口能力](../../src/biz/queries/wealth/market/index_detail/index_detail_page_query_service.py#L182) | `page-init` 和 `/debug/page-init` 共用页面服务。已通过名单校验的指数统一声明 `supportsTrendChannel=true`，`availableMainOverlays` 加入 `TREND_CHANNEL`，它只适用于日线主图。能力表示支持的功能，盘口空结果仍沿用无行情页面。盘口数据、日期和查询次数保持原状。 |
| [普通模型](../../src/biz/schemas/wealth/market/index_detail.py#L242) · [调试模型](../../src/biz/schemas/wealth/market/index_detail_debug.py#L76) · [调试投影](../../src/biz/queries/wealth/market/index_detail/debug_response.py#L70) · [普通路由](../../src/biz/api/wealth/market/index_detail.py#L133) · [调试路由](../../src/biz/api/wealth/market/index_detail_debug.py#L49) | 将上证专属的四轨 factors、bar、普通及调试响应模型扩为指数日线模型。普通和调试各声明一种日线成功形状和既有周月线形状，避免 OpenAPI 仍把非空日线声明成可缺四轨。日线普通响应的 `debugInfo` 沿用 `null`，调试投影保留原诊断和完整四轨。实现阶段同步[指数详情 API 合同 §5.9](../../wealth/docs/pages/index-detail/index-detail-api-contract-v1.md#index-trend-channel-operator-api)。 |

普通和调试地址沿用原鉴权、请求参数和状态。省略 `period` 仍取日线，省略 `limit` 仍取 300，允许 1–500，拒绝 `startDate` 与超限请求。页面首批用盘口 `asOfTradeDate` 请求 500 根，续页直接用 `meta.nextEndDate` 请求 500 根。成功空页 `bars=[]`、游标为 `null`。正常短页及恰好满页到头，游标也为 `null`。每根有效日 K 必有四轨。已有行情缺失、结果缺轨、日期不齐、算法失败和非有限值沿用整页 `ID_QUERY_FAILED`，取消和超时沿用现行处理。历史不足可按真实起点初始化，正常历史不足与读数失败分别验收。 [现行入参和分派](../../src/biz/api/wealth/market/index_detail.py#L158) · [日 K 边界](technical-indicator-nine-turn-low-level-design-v1.md#prod-index-daily-source-alignment-lld)

<a id="major-index-daily-trend-channel-precision"></a>

### 10.3 固定预热、对照口径和读数

使用现有 `trend_channel` `1.0.0`。最高价和最低价分别计算 25、90 周期 EMA，首个最高价和最低价各自初始化，批内状态续接。`TREND_CHANNEL_WARMUP_ROWS = 500` 保持不变，取不到 500 根且确已到源起点时用已有行。算法的四轨输出仅对齐目标页，预热根数与返回根数分别记账。原专项的精度样本继续保留其历史适用范围。 [算子及输入合同](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/trend_channel.py#L14) · [原专项测算](technical-indicator-trend-channel-low-level-design-v1.md#71-固定样本与正确起点)

本次审计使用已留存的 Prod 行情。以中证 A500 `2026-10-29` 为本批第一根，从已确认起点 `2024-09-23` 连续计算的长期上轨为 `5582.884686883`，用目标前 500 根初始化的现行算子为 `5582.905283500`，相差 `0.020596617` 点。管理员已接受该样本差异，并确认按 500 根预热推进。扩展验收比较算子与独立 EMA 使用相同输入窗口时的逐日四轨，另记录对照连续历史的偏差。能取得完整可用历史的样本从该源起点参考，证据只有留存片段的须注明范围。连续历史偏差用于记录，原专项的 `0.01` 点和本次样本约 `0.02` 点均不设为扩展的统一验收门槛。 [留存来源与范围](technical-indicator-nine-turn-low-level-design-v1.md#prod-index-daily-alignment-formal-audit)

联合算子由既有合并函数取各指标所需历史的最大值，四轨不另读 500 根；源选择和游标沿用现行实现。现有 Prod 正式对照中的满页，是 500 根目标和最多 501 根前置查询结果，其中 500 根用于预热、额外 1 根用于历史探测。隔离用相同输入、相同配置对照改动前后的行情 SQL、DG 行情文件及日历读取，分别记录页内根数、前置根数、游标探测、算子调用次数、回包大小、耗时和清理；以原运行环境的读取、时限和资源约束为准。指数日线技术因子表、指数日线九转结果表和旧趋势通道结果文件的读取均为零。 [历史合并](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/history.py#L39) · [Prod 读数基线](technical-indicator-nine-turn-low-level-design-v1.md#prod-index-daily-source-alignment-lld) · [现行预算配置](../../src/foundation/config/settings.py#L84)

### 10.4 前端逐文件修改与交互

| 位置 | 修改要求 |
| --- | --- |
| [日线接口类型](../../wealth/src/features/index-detail/api/indexDetailApiTypes.ts#L147) · [请求入口](../../wealth/src/features/index-detail/api/indexDetailApiClient.ts#L35) · [四轨适配](../../wealth/src/features/index-detail/api/indexDetailViewModelAdapter.ts#L13) | 日线类型统一声明 `bars[].factors.trendChannel`，清理上证专用 `tsCode` 字面类型、请求重载及适配器的代码限制。按日线合同逐根验证日期、收盘价和四轨，并校验每组上轨不少于下轨。周期请求类型和入口沿用现行合同。 |
| [首批控制器](../../wealth/src/features/index-detail/controller/useIndexDetailController.ts#L85) · [续页控制器](../../wealth/src/features/index-detail/controller/useIndexDailyHistory.ts#L127) | 先验证整页身份、日期、游标、九转及四轨，再一起提交本页行情和通道点。首批日 K 失败只重试相同参数的日 K，成功的盘口继续用。续页失败保留原图、已加载历史和原游标，下次向左拖动重试原页。切换指数、日期、周期继续按现有规则取消请求及丢弃迟到结果。 |
| [日线主图](../../wealth/src/features/index-detail/chart/IndexChartWorkspace.tsx#L99) · [页面周期和加载提示](../../wealth/src/pages/index-detail/IndexDetailPageView.tsx#L224) · [技术面摘要](../../wealth/src/features/index-detail/sidebar/IndexTechnicalTab.tsx#L15) | 图层是否可选按后端能力和日线周期决定。仅默认图层保留上证特例：上证有首批四轨时默认趋势通道，其余指数默认均线。图层切换只绘制，历史四轨随历史 K 线按日期一起左插，选中状态沿用现有页面归属规则。加载提示可使用通用日线文案，技术面显示当前指数的日线四轨，取首批最后一根，历史翻页不改摘要。周月线、分钟入口及其组件保持现有图层能力。 |

### 10.5 推进、验收与发布

| 阶段 | 通过标准和证据 |
| --- | --- |
| 1. 后端及隔离对照 | 用临时 Parquet 和隔离 PostgreSQL 跑真实路由、读取和算子。十个指数在两种来源分别验普通、调试的首批和实际游标续页。验每根日期与四轨对应、真实起点短历史、短页、满页到头、空页、非法代码、超限、缺行情或缺轨和取消重试。原行情、量额、MA/BOLL/MACD/KDJ、九转、游标及状态与同输入基线一致。用反例验证四轨失败时一整页失败、不重新读取本页行情。 [本地集成](../../tests/app/technical_indicators/test_index_daily_kline_integration.py) · [Prod 分页](../../tests/app/technical_indicators/test_index_daily_prod_nine_turn.py) · [四轨组装](../../tests/test_index_trend_channel_mapping.py) |
| 2. 页面及隔离浏览器 | 按 [§10.8](#major-index-daily-trend-channel-stage2) 完成普通与调试真实 API 展示、状态与请求量验收。回归十个配置代码、指数周月分钟、单根测算和受共用图表影响的行为。通过类型检查、测试及构建。 |
| 3. 同批发布及正式只读核验 | 隔离通过后，使用同一候选后端及财富前端产物切换 Web。沿用现行技术指标包和运行配置，发布前记录版本、静态产物摘要及可恢复的上一组合。正式验收按下段固定样本和预算执行。部署、正式读数及回退按本阶段授权执行。 [Web 发布流程](../release/release-process-v1.md#3-发布动作与服务范围) |

阶段 1、2 只用隔离资源和留存证据核对基线，正式 DG 与 Prod 请求为零。阶段 3 的正式对照使用先前保存的行情或同参回包作基线。每个环境使用三例，上证综指 `2026-11-17` 对照原四轨，深证成指 `2026-11-27` 对照长历史，中证 A500 `2026-11-27` 对照历史边界。每例直发普通盘口、500 根首批，再按实际游标请求一次续页。核对盘口与日 K 的日期和量额、四轨逐根对齐、原指标及九转和游标的基线一致性。每环境正常最多 `3 × (1 盘口 + 2 日 K) = 9` 次业务 GET，合计最多 18 次。已有 Prod 同参首批和续页记录，A500 续页为 28 根，游标为 `null`。正式核验用直接 HTTP 请求，调试及浏览器行为使用阶段 1、2 的隔离证据。Prod 两个既有健康地址各验一次，单独计数。 [原正式对照](technical-indicator-nine-turn-low-level-design-v1.md#prod-index-daily-alignment-formal-audit)

失败、取消或结果未知的正式请求计入本环境预算，停下保留原结果、参数及候选版本。恢复原版本后，仅用预留的 1 次同参日 K 核对受影响环境，含回退每环境最多 10 次业务 GET。Prod 回退后健康地址各验一次，正常与回退合计最多 4 次健康 GET。正式 DG 直读、Prod 数据库直连和正式自动重试的预算为零。中断后仅续做尚未发出且仍可对照的项，追加读数单独确认。隔离失败按原参数复现、修正后重验并记录耗时及读数。依次完成上述阶段，各阶段交付时按本节对照证据。发布前的旧版本地对照补采按下段单独授权和计数。

<a id="major-index-daily-trend-channel-local-baseline"></a>

**发布前旧版本地对照。** 管理员确认补齐本地三例。使用阶段 1 前提交 `a67903f10` 的普通 `page-init`、日 K 和真实算子，选页仍用正式 DG 普通指数日线，路径以现行本地配置的正式根 `/Volumes/datasource/data_lake` 为准。单独装配旧版路由，鉴权与辅助估值、成分查询使用隔离依赖，盘口中的基础行情、日期、量额和能力字段作为对照，辅助字段与由其产生的数据状态不作为正式盘口对照。日 K 保留全部回包，比较时单列生成时间和市场会话状态。现有 Web 与业务数据库无需接入或停启。 [普通路由](../../src/biz/api/wealth/market/index_detail.py) · [盘口来源](../../src/biz/queries/wealth/market/index_detail/index_detail_page_query_service.py#L59) · [本地读数装配测试](../../tests/app/technical_indicators/test_index_daily_kline_integration.py)

依前述日期对上证、深证成指及中证 A500 各请求一次旧版盘口，用 `asOfTradeDate` 请求 500 根首批，再用实际 `nextEndDate` 续页。最多 `3 × (1 + 2) = 9` 次旧版业务请求、6 个 500 根请求页。每页预热沿用旧版本各指标所需历史，由算子决定。正式行情只经现有路由读取，不新增直读、写入或上线动作。记录版本、路径、参数、状态、游标、读取批次及耗时，核对盘口与首批末根量额、日期，检查页间无重叠并留存原指标和九转。旧版上证另保留其四轨。任一请求失败、取消或结果未知仍计入该 9 次上限，停下保存进度，不自动重跑。中断只接续尚未发出的请求，最终校验读留存回包。切换后的 §10.5 业务验收和健康探测额度各自保留。

正式切换计划限定在 Web，按停机、用同一提交更新后端与财富静态产物、再启动的顺序执行。常规脚本的 `--platform-only` 控制重启范围，脚本仍会做 Ops 数据库自检并对健康地址自动轮询。启动后核实运行版本与实际静态入口再按 §10.5 发请求。旧版源码、包和财富静态产物按上一套组合准备，恢复时按旧版本明确定位。 [实际发布记录](#major-index-daily-trend-channel-stage3-audit) · [上次同批切换步骤](technical-indicator-nine-turn-low-level-design-v1.md#index-daily-nine-turn-stage-6-release) · [常规脚本自检](../../scripts/deploy-layered-systemd.sh#L512)

**2026-11-30 补采结果。** 旧版本地普通接口 9 次请求全部返回 HTTP 200。每个标的盘口日期、收盘点位及成交量、成交额与首批末根一致。首批和续页之间没有重叠，保留原指标、九转、状态与读取批次。上证保留原四轨。六个日 K 请求各执行一次联合计算，较长历史的两只指数两页各预热 500 根，中证 A500 首批预热 28 根、续页从起点初始化。

| 指数 | 盘口和首批截止日 | 首批根数 | 续页截止日 | 续页根数 | 续页后游标 |
| --- | --- | ---: | --- | ---: | --- |
| 上证综指 `000001.SH` | 2026-11-17 | 500 | 2024-10-25 | 500 | 2022-09-27 |
| 深证成指 `399001.SZ` | 2026-11-27 | 500 | 2024-11-06 | 500 | 2022-10-14 |
| 中证 A500 `000510.SH` | 2026-11-27 | 500 | 2024-11-06 | 28 | `null`，到达 2024-09-23 |

逐次留存回包与请求台账在 `/private/tmp/gs-major-index-trend-local-baseline.MtGeHm`。独立重核 9 份回包及请求参数，`requests.jsonl` 的 SHA-256 为 `371c25b18420041b854cb47f024041fb28579f75f50bab7856028e4cf0bc563c`。本次使用正式 DG 行情的旧版本地接口，未连接 Prod，未进行候选版正式验收或部署。阶段 3 候选仍为 `43e72c650`，上次记录的 Prod 运行版本为 `252a0dc3f`，切换前须核实实际运行版本。

### 10.6 编码门禁矩阵

复用已验收的指数详情页布局、日 K 图层和技术面。本次需求的可见变化由方案 §5 与 §10.4 定义。下面记录扩展的整体口径，阶段 2 按 [§10.8.3](#major-index-daily-trend-channel-stage2-gates) 对照 Wealth 各项交付门禁。例外白名单为空。

| 口径 | 实现及通过证据 |
| --- | --- |
| 范围、能力与合同 | `require_supported()` 及普通、调试路由使用同一配置、一次日线计算，日线非空页四轨必有。验十个代码、名单外 404、周月分钟和股票原合同、OpenAPI 及调试投影。 |
| 日期、画法与摘要 | 日线及四轨按日一一对应；上证默认通道，其他指数默认均线；切换图层零追加请求，技术面固定首批末根。用首批、续页、切指数和换周期回归。 |
| 空页、错误、取消和性能 | 合法短页、空页或满页到头停翻。注入缺轨、坏值或错日期，验证首批和续页同参重试、旧画面和游标保留，并核对旧请求取消、读取计数和资源释放。 |
| 事实源、预热与发布 | 同批基础高低价及现有 500 根预热由算子处理。按 §10.3 对照相同输入的四轨并记录连续历史偏差。按 §10.5 复核隔离环境、正式请求和回退预算，完成后同步 API 合同和验收记录。 |

<a id="major-index-daily-trend-channel-stage1-audit"></a>

### 10.7 阶段 1 后端隔离验收与独立审计（2026-11-30）

以前置提交 `a67903f10` 为基线，用同一批临时 Parquet、隔离 PostgreSQL 与固定截止日重放普通、调试日 K。两处都走真实路由、行情读取和算子。PostgreSQL 隔离库按现行表模型构建。本地夹具按当前配置覆盖十个指数，从各自的有效起点放入独立的高低价序列。 [本地集成](../../tests/app/technical_indicators/test_index_daily_kline_integration.py) · [Prod 集成](../../tests/app/technical_indicators/test_index_daily_prod_nine_turn.py)

| 每套隔离来源的对照 | 结果 |
| --- | --- |
| 40 个普通、调试首批和续页请求 | `10 指数 × 2 入口 × 2 页`。续页直接使用首批实际游标。各页逐根核对日期和独立 EMA 四轨。上证四轨在前后基线中逐值一致。 |
| 另 6 个边界请求 | 中证 A500 在两入口分别返回恰好 500 根、7 根和空页，游标均为 `null`。另验证 Prod 上证保留展示起点前行情用于预热，起点前的日期不返回。 |
| 每套 46 个请求的其余回包 | 每套累计 20,154 根，其中 18,154 根新增四轨，已含同批普通和调试的重复计数。行情量额、MA/BOLL/MACD/KDJ、九转、分页、数据状态和调试诊断逐值一致。仅排除 `pageContext.generatedAt`、`sessionStatus` 这两个随运行时间变化的值。 |
| 读取与计算 | 本地行情及日历查询使用的文件、范围和次数一致。Prod 的行情、日历和身份 SQL 及参数一致，`statement_timeout` 只比较设置次数和合法性。非空日 K 每页仍一次联合算子调用，满预热样本仍是 500 根目标与 500 根预热。旧指数日线技术因子、九转结果及旧趋势通道结果读取为零。 |
| 耗时与回包体积 | 同一轮隔离请求最大耗时，本地从 397.789 到 414.860 毫秒，Prod 从 316.225 到 238.053 毫秒。按同参请求相减，回包最多分别增加 71,257 与 71,213 字节，来自新增四轨。此处记录隔离实测。 |

**四轨、失败与重试。** 独立 EMA 只用夹具的最高、最低价及同一输入窗口，逐日期逐轨检查，隔离断言的 `1e-9` 点容差用于浮点舍入。另用中证 A500 两个隔离来源各 570 根从起点连续计算，首批实际已有 70 根预热，完整覆盖其前置历史。四轨与连续历史的最大差异分别约 `3.18e-12` 和 `2.13e-13` 点。留存真实行情的连续历史偏差与固定预热决定仍见 §10.3。普通和调试的首批、续页均注入缺轨及读后取消，确认整页报错、缺轨时没有追加读取、工作名额及 PostgreSQL 连接释放，恢复后同参重试与未注入故障的回包一致。名单外返回 404，超限及 `startDate` 返回 400，均在行情读取前拒绝。缺行情、错日期、非法四轨的回归也通过。 [独立计算](../../tests/app/technical_indicators/index_daily_trend_reference.py) · [失败与同参重试](../../tests/app/technical_indicators/test_index_daily_trend_channel_failures.py) · [字段校验](../../tests/test_index_trend_channel_mapping.py)

**独立审计。** 用 CodeGraph `codegraph_explore` 和源码核对普通及调试路由、日线服务、逐指标组装、盘口能力、响应模型及下游消费者。确认日线始终追加同一个算子，普通和调试共用四轨定义，OpenAPI 日线声明每根必有四轨。周月线和分钟线沿用自己的合同，股票保持原调用。读取器、算子库和前端源码沿用比较点。已同步[指数详情 API 合同 §5.9](../../wealth/docs/pages/index-detail/index-detail-api-contract-v1.md#index-trend-channel-operator-api)。本轮正式 DG 与 Prod 读取、部署均为零，待阶段 2 验证页面与后端合同的实际交互。

后端定向回归 171 项通过，首批及续页重试和名单外拒绝的最终定向复跑 4 项通过。测试在现有 `.venv` 以 `python -m pytest -q -p no:cacheprovider` 运行，`--basetemp` 指向临时目录。覆盖本节所列日线测试、`tests/app/technical_indicators/test_index_daily_prod_trend_channel.py`、指数详情普通和调试 API、周月线、分钟及分钟九转 API 和子系统依赖检查。附加股票回归在基线和候选均为 48 项通过、3 项失败。失败原因是旧股票测试仍读取已移除的 `CalculationRequest.start`，在改动前的基线可复现。 [股票日线单测](../../tests/test_stock_daily_kline_service.py) · [股票 API 夹具](../../tests/stock_daily_kline_helpers.py#L133)

<a id="major-index-daily-trend-channel-stage2"></a>

### 10.8 阶段 2 页面接入与隔离验收

进入条件为阶段 1 后端提交 `f60fdb057`、§10.7 隔离对照通过及日线合同冻结。改动范围为指数详情前端和相关测试。页面支持范围沿用 `majorIndices / CN_A`，以已有上证的日线主图、趋势通道和技术面卡片作为视觉基准。开工前的前端基线类型检查及 104 项定向测试通过，页面改造和浏览器验收在本阶段完成。 [标杆需求](../../wealth/docs/pages/index-detail/index-detail-benchmark-requirement-v1.md) · [页面实施方案 §18](../../wealth/docs/pages/index-detail/index-detail-implementation-design-v1.md#major-index-daily-trend-channel-page-design) · [已冻结 API](../../wealth/docs/pages/index-detail/index-detail-api-contract-v1.md#index-trend-channel-operator-api)

#### 10.8.1 调用链与提交本页的时点

| 当前调用位置 | 本阶段改动与已有行为 |
| --- | --- |
| [普通页](../../wealth/src/pages/index-detail/IndexDetailPage.tsx) · [调试页](../../wealth/src/pages/index-detail/IndexDetailDebugPage.tsx#L19) · [调试请求](../../wealth/src/features/index-detail/debug/apiClient.ts#L15) | 两个入口向 `IndexDetailPageView` 注入各自的盘口和 K 线请求。保留地址、鉴权及调试诊断，首批和续页复用各自已注入的日 K 请求函数。 |
| [接口类型](../../wealth/src/features/index-detail/api/indexDetailApiTypes.ts#L140) · [普通请求](../../wealth/src/features/index-detail/api/indexDetailApiClient.ts#L35) · [四轨适配](../../wealth/src/features/index-detail/api/indexDetailViewModelAdapter.ts#L13) | 日线类型随 `period=day` 声明四轨，移除上证专属类型、请求重载和适配器代码判断。沿用响应周期区分日线和周月线。每根日 K 核对日期、有限收盘价、四个有限轨道值和各周期上轨不少于下轨。相等合法，空页返回空点列。格式化用于展示，源值仍用于绘制。单根测算沿用同一个日 K 客户端及 2 根请求。 [单根测算调用](../../wealth/src/features/single-candle-price-target/singleCandlePriceTargetQuote.ts#L5) |
| [首批 `load()`](../../wealth/src/features/index-detail/controller/useIndexDetailController.ts#L66) · [共用日线校验 `readIndexDailyPage()`](../../wealth/src/features/index-detail/controller/useIndexDailyHistory.ts#L41) | 盘口成功后，以 `asOfTradeDate` 取首批。保留已有的代码、周期、截止日、根数、日期顺序、游标和九转校验。在提交首批前完成四轨验证，使用同一份行情初始化走势图、九转、摘要和续页状态。合法空盘口、空日 K 沿用现有空态。 |
| [续页 `loadPage()` 与 `onViewport()`](../../wealth/src/features/index-detail/controller/useIndexDailyHistory.ts#L127) | 用上页实际 `nextEndDate` 请求续页，继续拒绝重叠日期。四轨及本页全部校验成功后才推进游标、写入缓存和提交画面。保持已有预取和左插时机，图表的历史四轨与对应行情一起出现。空、短、满页只要游标为 `null` 就到头。 |
| [日线 `IndexChartWorkspace`](../../wealth/src/features/index-detail/chart/IndexChartWorkspace.tsx#L82) · [页面](../../wealth/src/pages/index-detail/IndexDetailPageView.tsx#L224) · [技术面 `IndexTechnicalTab`](../../wealth/src/features/index-detail/sidebar/IndexTechnicalTab.tsx#L15) | `supportsTrendChannel` 与日线周期决定可选图层，`000001.SH` 只参与默认选择。继续按当前指数和页面日期归属控件选择，复用画布和逐日颜色，图层切换只触发绘制。加载用通用日线文案，卡片沿用四项及两位显示格式，取当前首批最后一根。周月线、分钟图层和九转、权重、量化结构各自的加载行为继续沿用现有路径。 |

**失败和恢复。** 盘口失败时仍先重试盘口。盘口成功后的首批失败，包括 HTTP 日 K 错误或无效四轨，保留成功盘口供原参日 K 重试。续页失败保留已显示行情、四轨、九转、视野和原游标，下次越过左端的新拖动重试同页，成功后只合并一次。切指数、页面日期或离开页面时使用现有取消；离开日线时取消旧日线历史会话。延迟返回的旧结果不得写回新页面。仍由现有后端时限和前端取消控制，HTTP 错误使用原状态和文案，阶段 2 不增加前端定时重试。 [现有取消与重试](technical-indicator-nine-turn-low-level-design-v1.md#index-daily-nine-turn-stage-6-retry)

#### 10.8.2 验收输入、请求和证据

1. **准备隔离环境。** 在仓库外用现有依赖和 [§10.7 PostgreSQL 夹具](../../tests/app/technical_indicators/test_index_daily_prod_nine_turn.py#L87) 的表、基础行情和日历生成临时数据，运行 `f60fdb057` 的实际盘口、日 K 路由及算子。普通页用本地生产构建，调试页沿用开发入口 `?debug=1`，两端同源访问隔离后端。沿用[此前浏览器装配方法](technical-indicator-nine-turn-low-level-design-v1.md#index-daily-nine-turn-stage-6-isolated-audit)和[开发代理配置](../../wealth/vite.config.ts)，使用隔离会话。非本次功能的装配替身和故障注入须在记录中标明范围。阶段 1 的临时 Parquet 回放已覆盖本地来源，阶段 2 的实际浏览器两入口共用隔离 PostgreSQL 数据。正式 DG、Prod 数据读取、写入均为零。
2. **正常首批和续页。** 在普通与调试页分别用上证综指 `000001.SH`、深证成指 `399001.SZ`、中证 A500 `000510.SH`，以夹具固定的 `2026-11-27` 跑首批和实际游标续页。核对三个标的的图层默认值，上证默认趋势通道，其余默认均线并可手动切换。对照真实回包逐根核对日期、四轨数组及渲染输入。浏览器在首批、续页各悬停一根代表性 K 线，核对日期和显示值。核对两入口的诊断边界、盘口与首批末根量额、九转显示与原字段。打开技术面前后、翻页及图层切换后，四轨卡片均对应首批末根。中证 A500 的实际短续页验证到头；满页到头、空首批、空续页另用隔离边界用例覆盖。
3. **请求及失败对照。** 成功开页从 `page-init` 与首批日 K 各一次开始，正常情况下每个需要的续页发一次日 K 请求。打开技术面和切换图层均增加零次日 K，切换图层增加零次业务请求。对比普通与调试的请求参数、取消和结果，旧独立趋势通道及日线九转地址均零调用。分别在首批和续页注入一次故障并按原方式重试，失败、成功两次 URL 与参数完全一致，期间成功盘口不重取。用无效四轨、错日期或过期回包验证本页不会提前提交。用新拖动、快速换指数、换日期和切离日线验证取消和防串页。调试开发模式如出现已取消的挂载请求，单列记录，原参数重试仍须符合本段规则。 [现有手势与请求测试](../../wealth/src/features/index-detail/controller/useIndexDetailController.test.tsx) · [请求缓存与取消](../../wealth/src/features/index-detail/api/indexDailyHistoryRequests.test.tsx)
4. **读数、验收重跑和收尾。** 三个正常样本在两个入口各取一次盘口和两页日 K，合计 `3 × 2 × (1 + 2) = 18` 次成功的隔离核心请求。首批及续页失败重试各核对一次失败及一次同参恢复，取消、边界及复跑另记。每页维持 500 根请求和约定的后端读取路径。记录请求数量、耗时、状态、日期范围、游标和回包字节，另记图表稳定后的截图与控制台结果。后端时限与资源参数按[现有设置](../../src/foundation/config/settings.py#L84)，耗时和回包大小以 §10.7 的隔离值作基线记录。中断后先关闭旧浏览器会话、停止临时进程并释放隔离库，再用相同版本和输入只重跑未完成或受修正影响的场景。最终独立复核优先用留存回包、网络及测试记录，必要复跑也只用隔离环境。完成本文验收记录后停在阶段 2，阶段 3 的预算和回退仍按 §10.5。

**核心字段与执行。** 真实响应核对 `indexRef.tsCode`、`asOfTradeDate`、`bars[].tradeDate/close/vol/amount/factors.trendChannel`、`meta.count/limit/endDate/nextEndDate`、`nineTurnMarkers`、`nineTurnDataStatus`、`dataStatus`、`debugInfo` 和失败的 `code/message`。后端执行 `python -m pytest -q` 加第 1 项链接的 PostgreSQL 测试文件及 §10.7 日线失败用例，使用临时目录及隔离依赖。Wealth 执行 `npm --prefix wealth run typecheck`、`npm --prefix wealth run test`、`npm --prefix wealth run build`，在仓库外准备测试和构建目录。启动上段第 1 项所列隔离后端、普通构建和开发入口后，在 Chrome 按第 2、3 项核对页面的实际 API 与可见结果。定向测试覆盖配置名单内十个代码、周月分钟、调试入口、单根测算以及普通/调试坏回包、晚到回包和同参重试。 [页面](../../wealth/src/pages/index-detail/IndexDetailPage.test.tsx) · [四轨适配](../../wealth/src/features/index-detail/api/indexDetailViewModelAdapter.test.ts) · [图层](../../wealth/src/features/index-detail/chart/IndexChartWorkspace.test.tsx) · [摘要](../../wealth/src/features/index-detail/sidebar/IndexTechnicalTab.test.tsx)

<a id="major-index-daily-trend-channel-stage2-gates"></a>

#### 10.8.3 Wealth 交付门禁

逐项对应[模块交付通用清单 §2](../../wealth/docs/system/module-delivery-checklist-v1.md#2-硬检查)，沿用现有上证视觉基准与共用图表。例外白名单为空。

| 清单 | 适用性、落点与验证 |
| --- | --- |
| §2.1 交付事实链 | 适用。标杆需求 §2.1 的现有图层、卡片和状态画板，页面实施方案 §18、API §5.9 及本节。浏览器核对实际页面绘制。 |
| §2.2 后端事实归一 | 适用。`buildIndexDailyTrendChannelPoints()` 只验证、映射同页四轨；适配器单测及实际 HTTP 对照核验。 |
| §2.3 状态机 | 适用。`useIndexDetailController` 和 `useIndexDailyHistory` 复用已有状态与后端时限，浏览器验加载、就绪、合法空态及失败后同参恢复。 |
| §2.4 显示语义 | 适用。`IndexChartWorkspace` 复用已有逐日画法，`IndexTechnicalTab` 显示首批末根四项，检查点和卡片值来自各自的实际回包。 |
| §2.5 行为过程 | 适用。首批、续页、同参重试、取消、换指数及周期由控制器测试和浏览器记录核对。 |
| §2.6 文档同步 | 适用。本次扩展方案、LLD、页面标杆需求与实施方案对齐阶段 1 API §5.9；验收后更新本节的实际结果。 |
| §2.7 渐进替换 | 适用。阶段 2 只接入指数日线页面并保留原入口与配置。核对差异及网络；同批发布和上一版本回退按 §10.5。 |
| §2.8 契约与消费者 | 适用。`indexDetailApiTypes.ts`、普通和调试请求及单根测算使用阶段 1 日线 DTO，保留周月线和分钟合同，跑类型检查和定向回归。 |
| §2.9 坐标与说明文案 | 适用。复用主图坐标及现有价格单位，加载和摘要改为当前指数的日线文案。在浏览器对照首批、历史和视野稳定。 |
| §2.10 统计与数据传输 | 适用。无页面聚合或额外接口，按 §10.8.2 记录 500 根页、正常和失败重试请求、耗时与体积。 |
| §2.11 配置生效 | 不适用。本阶段消费已有 `majorIndices / CN_A` 与后端能力，没有配置中心写入、生效规则或新开关。 |
| §2.12 门禁矩阵 | 适用。本表逐条对应适用性、文件或场景。开工复核设计，验收时补逐项实际证据。 |
| §2.13 例外与断言 | 适用。例外白名单为空。适配器测试核对四轨依日期对应、上轨等于下轨合法、轨道颠倒被拒绝。 |
| §2.14 图表参数优先级 | 不适用。本阶段不改坐标域、固定刻度或显式图表参数。 |
| §2.15 并排双图 | 不适用。沿用现有日线主图及同图叠加，未引入并排对照图。 |
| §2.16 卡片文案 | 适用。`IndexTechnicalTab` 保留现有卡片宽度和四项布局，浏览器核对当前指数的日线说明及四轨值是否溢出。 |
| §2.17 真实核心用例 | 适用。执行 §10.8.2 的核心字段清单及命令，普通、调试两入口均以真实隔离 API 驱动页面。 |
| §2.18 抽象门禁 | 适用。八项原则逐项见下表和页面实施方案 §18。阶段 2 调用现有共用图表和领域适配。 |

| 跨模块抽象原则 | 文件与验证 |
| --- | --- |
| 1. 事实源单一 | `indexDetailViewModelAdapter.ts` 映射同页四轨，实际响应与页面逐根对照。 |
| 2. 契约先行 | API §5.9 同步 `indexDetailApiTypes.ts`；普通、调试响应及周期类型回归。 |
| 3. 配置一致 | 后端现有配置和 `supportsTrendChannel` 驱动范围；十个代码和现有周月分钟入口回归。 |
| 4. 默认显式 | `IndexChartWorkspace.tsx` 与控制器；核对上证默认趋势通道、其他默认均线、空页及失败重试。 |
| 5. 排序与筛选 | `useIndexDailyHistory.ts`；升序唯一、旧页重叠拒绝、游标到头及过期结果丢弃。 |
| 6. 性能预算 | `indexDetailApiClient.ts` 保留原请求；用 §10.8.2 的网络及耗时检查。 |
| 7. 异常和观测 | `IndexDetailPage.tsx`、`IndexDetailDebugPage.tsx` 继续使用各自入口；验证原错误信息、调试投影及同参恢复。 |
| 8. 用户可见结果 | `IndexDetailPage.test.tsx`、`IndexChartWorkspace.test.tsx` 和 Chrome 核对图层、历史及摘要。 |

<a id="major-index-daily-trend-channel-stage2-audit"></a>

#### 10.8.4 阶段 2 隔离验收与独立审计（2026-11-30）

先提交页面方案和验收设计 `120cb5370`，再实现页面接入。普通页使用财富生产构建，调试页使用开发入口。两端均连接 `f60fdb057` 的实际盘口、日 K 和联合算子，数据来自按阶段 1 夹具生成的临时 PostgreSQL。隔离会话和顶部行情栏使用测试装配，独立于本次改动的调试量化结构请求在该后端返回 404。周月线、分钟及故障场景的可控输入另记。正式 DG、Prod 读取及写入均为零。

| 验收项 | 结果 |
| --- | --- |
| 两入口真实盘口、首批和续页 | 三个指数共 6 次盘口和 12 次日 K。核对量额、诊断、实际游标及两页日期顺序。5,140 根是普通和调试合计行次，含 20,560 个四轨值。按实际响应核对渲染数据的逐根日期、收盘价、四轨和相对下轨着色，与留存阶段 1 回包一致。两版比较排除运行时间字段及夹具指数名称替换，指数代码另行逐项对照。 |
| 主图与技术面 | 上证默认显示趋势通道，深证成指和中证 A500 默认均线，均可手动选通道。两入口逐一悬停首批及历史 K 线，核对实际日期和收盘价。图层切换增加零次业务请求，打开技术面增加零次日 K。技术面始终显示首批末根的四个值，截图核对卡片无溢出。 |
| 到头、错误和切换 | 中证 A500 实际续页 70 根后停翻，两入口另验实际 500 根满页到头及注入空首批、空续页。普通和调试各验证首批 HTTP 500、续页缺轨、同参重试和原游标保留，期间成功盘口各只取一次。切换指数、交易日、离开日线验证取消与防串页。调试周期切换使用隔离周月线和分钟输入，周月线及分钟主图无趋势通道选项。 |
| 读数与耗时 | 17 个最终浏览器场景中，旧独立趋势通道及日线九转请求均为零。12 个正常日 K 的浏览器实测为 95–259 毫秒，回包 51,533–378,159 字节。该数字仅描述隔离样本。浏览器记录无脚本异常。 |
| 自动回归 | Wealth 类型检查、生产构建和全量 191 个测试文件中的 1,754 项用例通过。隔离 PostgreSQL 路由、缺轨及同参重试 9 项通过。前端定向用例包含十个配置代码、原指标、周月分钟、单根测算和共用图表左插行为。 |

**独立审计结论。** 用 `codegraph_explore` 和源码复核普通、调试两个入口、两处 `readIndexDailyPage()` 调用、图表和技术面消费边界。首批及续页都在共同校验成功后保存，历史四轨与行情同时左插，摘要仍读首批。复核最后的浏览器网络记录，在隔离夹具上另行用 EMA 公式重算所有正常页的四轨，最大绝对差约 `2.27e-13` 点。代码变化仅落在指数详情前端及其测试，后端、算子和读取配置沿用阶段 1。阶段 2 通过，后续发布和正式只读核验见 [§10.9](#major-index-daily-trend-channel-stage3-audit)。

本机隔离证据保留在 `/private/tmp/gs-major-index-trend-stage2.8crCPS`。`browser.json` 为最终浏览器记录，SHA-256 为 `cfdcfaf6485e7762e768fc68bec3ffe7e661a99ba767537d6074a3efe7517c08`。`independent_audit.py` 与 `independent-audit.json` 对应独立复核，首批及续页截图按入口与指数代码留存。

<a id="major-index-daily-trend-channel-stage3-audit"></a>

### 10.9 阶段 3 正式只读验收与独立审计（2026-11-30）

**线上版本。** 管理员完成部署。Prod Web 于 09:27:50 启动，运行工作目录的干净源码为 `43e72c65098970c1d072976d5bdc27973a5d5432`。已安装的技术指标包与候选源码的 62 个 Python、SQL 文件摘要相同，包、Python 依赖摘要与旧线上版本一致。线上 12 份财富静态文件的整体摘要与该提交构建一致。通过公网另核对登录入口、主脚本、样式和两个图标的实际返回内容。`/api/health` 与 `/api/v1/health` 各一次，均返回 HTTP 200，环境为 `prod`，状态为 `ok`。

**实际发布范围。** 与上一轮线上记录对照，Ops 主工作进程、调度器、日期齐备工作进程、任务完成工作进程、股票分钟工作进程、指数分钟工作进程、量化工作进程及实时行情采集器共八个服务，于当天 09:27:47–09:27:51 启动。核验时八个服务均为 active。实际重启范围超出 §10.5 原定的仅更新 Web。本轮复核了进程与版本，其他服务的业务行为未纳入本次验收。

**请求与基线。** 本地用候选提交运行单独的本机 HTTP 服务，普通盘口和日 K 使用正式 DG 行情，鉴权、辅助估值和成分查询沿用旧版本地对照的隔离装配。Prod 在管理员登录后直接发普通接口请求。每个环境三次盘口、三次首批和三次实际游标续页，共 18 次业务 GET，均返回 HTTP 200。Prod 登录一次、健康探测两次单独计数。正式业务请求重试、DG 文件直读核验、Prod 数据库直连及回退均为零。

| 指数 | 盘口及首批截止日 | 首批（两环境） | 续页截止日 | 续页（两环境） | 续页后游标 |
| --- | --- | ---: | --- | ---: | --- |
| 上证综指 `000001.SH` | 2026-11-17 | 500 根 | 2024-10-25 | 500 根 | 2022-09-27 |
| 深证成指 `399001.SZ` | 2026-11-27 | 500 根 | 2024-11-06 | 500 根 | 2022-10-14 |
| 中证 A500 `000510.SH` | 2026-11-27 | 500 根 | 2024-11-06 | 28 根 | `null`，首根为 2024-09-23 |

**回包与计算。** 每环境核对 2,528 根回包 K 线。盘口日期、收盘点位、成交量和成交额均与首批末根一致。Prod 中证 A500 的盘口另与旧版首批末根的日期、价格、涨跌和量额对照，其余盘口用留存的同参回包。旧版日 K 的价格、量额、九转标记和状态、分页均一致。本地原 MA、BOLL、MACD、KDJ 数值一致。Prod 原指标最大浮点末位差为 `1.42e-12`，上证旧四轨的最大差为 `9.09e-13` 点。运行时间及当前市场会话状态单列。

每根四轨均为有限数值，分别按日 K 日期对齐。用 Prod 留存的当页与前置高低价独立复算六页，逐轨最大绝对差为 `2.73e-11` 点，同一窗口最多 500 根预热。该差值用于核对同输入计算，固定窗口相对于完整历史的误差见 §10.3。本地首批及中证 A500 续页用留存行情独立复算。深证成指续页从回包第一根轨值复核后续 499 步，上证续页四轨还与旧版逐根对照。本地六个日 K 各做一次联合计算，读取批次和文件清单与旧版相同；Prod SQL 读取次数沿用阶段 1 隔离记录，本轮验收以公网回包对照为限。六次日 K 实测本地为 357–933 毫秒，Prod 为 236–1,256 毫秒。

**独立审计结论。** 后端和财富前端同版本已核实，阶段 3 正式业务验收通过。正式样本与预算按 §10.5 执行；普通及调试页面的图层、摘要、失败重试继续以 §10.8.4 的隔离证据为准。实际重启范围的偏差见本节发布记录。

请求台账、独立对照和运行信息保存于 `/private/tmp/gs-major-index-trend-stage3.V0F8QFiZ`。本地 `local/requests.jsonl` 的 SHA-256 为 `e62f44394639a65bd77758cfbbb2e82fc35ed092bcac49905ccce27cce70e2b6`，Prod `business.jsonl` 为 `fdc1cbdd3579b916b2ad496b0d19b425c85e82bb5e3d27c6ef79b69dacc3af78`。独立复核全部使用留存回包，无追加业务读取。

**重启复核与收尾。** 复核 11 月 30 日 09:25–09:35 的线上服务日志。额外重启的八个服务均在记录到停止的同一秒重新启动，15:26 复核时均在运行，未见启动失败、自动重启或任务中断日志。实时采集器在 09:31:05 成功取得 ETF 行情。复核范围是服务状态和窗口内日志，未逐笔核对后台任务或行情数据。管理员接受本次实际重启范围并确认收尾。主要指数日线趋势通道扩展已完成，无剩余开发或验收项。
