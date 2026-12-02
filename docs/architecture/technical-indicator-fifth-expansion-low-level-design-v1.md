# 技术指标算子库第五批扩充 LLD v1

**2026-12-02 · PSY 已验收，BRAR 待实施。** 第五批通过现有算子服务交付 PSY 心理线和 BRAR 人气意愿指标。在一条请求中，两项指标使用同一批股票日线，共用已有算子处理相同输入，按窗口分别交付两条结果。DPO 继续保留在候选清单。 [第五批扩充方案](technical-indicator-fifth-expansion-plan-v1.md) · [算子清单](technical-indicator-operator-catalog.html#backlog)

## 1. 请求、输出和行情

沿用 `TechnicalIndicatorService.calculate`、`CalculationRequest.calculations` 与 `CalculationResult.calculations`。在内置注册表中增加两项公开算子，算法版本均为 `1.0.0`。按现有来源定义填写 `supported_periods=()`，仅在 `additional_sources` 登记 `("stock","day","none")` 和 `("stock","day","qfq")`。周期参数按现有 `positive_integer` 归一化和校验。 [请求和结果合同](../../packages/technical_indicators/src/goldenshare_technical_indicators/contracts.py) · [内置注册表](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/__init__.py)

| 算子 | 参数及默认值 | 结果字段（按交付顺序） | 数值含义 |
| --- | --- | --- | --- |
| `psy` 心理线 | `period=12`，`signal=6` | `value`、`signal` | 在 0～100 的尺度上表示上涨占比及其简单平均。 |
| `brar` 人气意愿指标 | `period=26` | `ar`、`br` | 向上幅度和与向下幅度和的比率乘 100，两侧相等时为 100。 |

四列都是可空 `DOUBLE`，单位登记为 `dimensionless`，每项结果与当前 K 线日期对应。沿用现有股票日线读取和排序。期数以实际交付的日 K 线计，休市、按源合同确认的全日停牌等无 K 线日期不占一个位置。各节点只处理适配器交付的标准化行情。前复权请求中，当根和上一根的价格均来自该请求的同一复权序列。BR 使用上一根实际收盘，股票日线表中的 `pre_close` 无需投影。计算入口、股票行情 API 和页面接口沿用现有合同。 [股票日线字段](../../src/foundation/clients/technical_indicator_stock_daily.py) · [复权计算](../../packages/technical_indicators/src/goldenshare_technical_indicators/sources/price_adjustment.py)

## 2. 计算节点与开发位置

在共享包 `calculation/indicators/` 增加 `psy.py` 和 `brar.py`，分别注册公开定义和所需的内部定义。SQL 继续用固定模板、`SqlStep` 和现有临时表归属。每个节点只为本批新 `seq` 输出一行，即使当前指标为空也保留该行。父节点按 `seq` 对齐。

### 2.1 PSY

| 节点 | 依赖和处理 |
| --- | --- |
| 内部 `psy_up_day` | 依赖既有 `close_change`。读取 `gain`，为空时标记为空，大于 0 时为 1，其余为 0。空值先判断，平盘和下跌有实际前收且为有效的 0。 |
| 内部 `psy_value(period=N)` | 绑定 `rolling_sum(period=N, psy_up_day.value)`。窗口含当前根，和有值时输出 `100.0 × total / N`。现有求和要求窗口 N 根均有值。 |
| 公开 `psy(period=N, signal=M)` | 复用 `ValueAndSignalCalculation`，主线直接读取 `psy_value(N)`，伴随线由 `rolling_sum(period=M, psy_value(N).value)` 和 `series_sma(period=M)` 产生。取连续 M 个有效主线值，`M=1` 时主线与伴随线相同，包含空值。 |

`psy_value` 的参数仅含 `period`。同一次请求中，周期相同而伴随周期不同的 PSY 共用主线。PSY、RSI、VR 使用同一个 `close_change` 实例，每批执行一次。 [收盘涨跌量](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/rsi.py) · [双线组装与均值](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/series_sma.py)

### 2.2 BRAR

内部 `brar_movement` 依赖既有 `close_lag(period=1)`，按 `seq` 取当根的 `open`、`high`、`low` 与 `close_lag.previous`。该依赖在首根仍有一行，所以上市后第一根的 AR 幅度能保留。

| 内部列 | 每根计算 |
| --- | --- |
| `ar_up` | `high − open` |
| `ar_down` | `open − low` |
| `br_up` | 前收存在时取 `GREATEST(high − previous, 0.0)`，否则为空。 |
| `br_down` | 前收存在时取 `GREATEST(previous − low, 0.0)`，否则为空。 |

BR 的两列都先判断前收是否存在，再取非负幅度。这样同一根行情的 AR 可以有效，BR 两个方向均保留空值。公开 `brar(N)` 将四列各自绑定 `rolling_sum(period=N)`，按 `seq` 读取四个和。两条线分别计算 `100.0 × 向上和 / NULLIF(向下和, 0.0)`。窗口未满、窗口内有空值或分母为零时，该线为空。有效分母下，分子为零时结果为 0。

与一期 ROC、MTM 合算，三项共用一个 `close_lag(1)` 实例。四个和绑定各自的上游输出列，作为四个独立窗口。只有周期、来源节点和来源列都相同的求和才共用一次。 [历史收盘价](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/close_lag.py) · [现有滚动求和绑定](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/rolling_sum.py) · [完整窗口 SQL](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/sql/rolling_sum.sql)

## 3. 预热、跨批和短历史

下表的前置 K 线用于从业务返回区间第一根往前扩展选取。跨批原始保留用于让下一批仍读到实际上一根。派生保留由现有 `rolling_sum` 自己处理。对外节点声明完整依赖链所需的前置 K 线，执行器取各节点要求的最大值。 [历史合并](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/history.py) · [派生窗口保留](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/derived_window.py)

| 节点 | 前置 K 线 | 跨批保留 |
| --- | --- | --- |
| 已有 `close_change`、`close_lag(1)` | 各 1 根 | 合并后保留 1 根原始 K 线。 |
| 新增 `psy_up_day`、`brar_movement` | 本节点声明 0，前收由依赖提供。后者声明当根 `open`、`high`、`low`。 | 无额外保留。 |
| 已有 `rolling_sum(k)`、`series_sma` | 求和声明 `k−1`。均值使用已求好的和。 | 每个求和保留 `k−1` 根自己的派生输入。 |
| 新增 `psy_value(N)` | `1+(N−1)=N` 根。 | 用已有依赖。 |
| 新增 `psy(N,M)` | `N+(M−1)` 根。 | 用已有依赖。 |
| 新增 `brar(N)` | AR 需要 `N−1` 根，BR 需要 `N` 根，联合声明 `N` 根。 | 用已有依赖。 |

若输入从有效历史起点开始，PSY 主线最早第 `N+1` 根，伴随线最早第 `N+M` 根。AR 最早第 `N` 根，BR 最早第 `N+1` 根，两条比率还各自要求分母有效。历史达到起点而长度不足时，保留所选业务日期和对应空值。可用历史因现有资源限制未取足时，沿用现有资源限制处理。联合 PSY、BRAR 时默认保留的派生输入为 `11+5+4×25=116` 行，分别计入六个求和窗口，原始 K 线保留一根。若请求还包含其他算子，按全部依赖声明重新合并。

## 4. 读取、取消与验证预算

沿用当前行情来源、资源配置和释放顺序。行情历史充足时，每次交付 `R+W` 根，其中 `R` 为业务返回根数，`W` 为有效预热根数。同一次请求的一批数据只读一次，由执行器交给各计算节点。失败或取消沿现有链路释放连接、当前批表和跨批临时表。同参重试从头读取，若取消前已交付 `C` 根，两次合计交付 `C+R+W` 根。复权因子文件、定位扫描、SQL 逻辑处理行数和耗时各自计量。 [算子服务和资源清理](../../packages/technical_indicators/src/goldenshare_technical_indicators/service.py) · [既有异常和清理测试](../../tests/foundation/technical_indicators/test_errors_and_cleanup.py)

| 验证 | 固定输入 | 交付根数依据 |
| --- | --- | --- |
| 阶段一有界行情 | 贵州茅台 `600519.SH`，截止 2026-11-20，不复权和前复权各一次，PSY 默认周期和 `R=500`。 | 每次 `500+(12+6−1)=517` 根，合计 1,034 根；独立参考读取另计 1,034 根。 |
| 阶段二有界行情 | 同一股票分别截止 2026-10-20 和 2026-11-20，不复权和前复权各一次，PSY、BRAR 默认周期和 `R=500`。 | 每次 `500+max(17,26)=526` 根，合计 2,104 根；独立参考读取另计 2,104 根。 |
| 取消并重试 | 隔离行情足 10 根，`R=6`，`PSY(3,2)`，每批两根。阶段二在同一验证里加 `BRAR(2)`。在首批处理后、次批读取前取消。 | `W=max(4,2)=4`。首批 `C=2`，成功重试再次交付 10 根，共 12 根。另用未取消的同参请求校验结果。 |

各次真实验证记录请求截止日、复权方式、基准日期及数值、业务返回与实际交付根数、行情定位和读取、复权因子读取、SQL 逻辑处理及耗时。根数依据来自窗口推导，文件和耗时以实施期间的有界样本计量，按现有执行资源限额验收。验收参考使用同一标准化行情和独立公式。 [第四批样本和计量](technical-indicator-fourth-expansion-low-level-design-v1.md#11-阶段三独立审计)

## 5. 两个开发阶段及放行标准

各阶段先在包内注册并验证计算和来源，再用该阶段的实际读取链路验收。每阶段逐条对照方案和本 LLD，验收记录通过后进入下一阶段。

### 阶段一 · PSY 心理线

开发 `psy.py`、注册三个 PSY 节点，增加 `tests/foundation/technical_indicators/test_psy_calculation.py`。

- 用方案第 6 节的手算样本核对 `PSY(3,2)` 的主线、伴随线及所有首值和空值位置。另测全平、全涨、全跌，平盘和下跌分别作为有效 0，缺前收仍为空。补测 `period=1`、`signal=1`、默认周期、短历史、批大小为 1 和窗口跨批。区分有效历史起点造成的短历史与现有资源限制导致的预热不足，前者保留日期和指标空值，后者按现有 `ResourceLimitError` 处理。
- 核对公开发现、默认值、结果字段和顺序。反例覆盖直接请求内部节点、无效周期、指数日线、股票其他频率和后复权。在行情读取前按现有合同拒绝无效请求。
- 和 RSI、VR 合算，按批核对 `close_change` 只执行一次并检查三个结果各自仍正确。两组相同 PSY 主线周期、不同伴随周期的请求项在同批只计算一次主线。
- 完成 §4 的两个有界请求和隔离取消重试。两种复权分别返回 500 根、交付 517 根，与独立参考核对日期、主线和伴随线的数值、空值及两位小数显示。取消重试核对读连接及临时表释放、交付根数与同参结果。

### 阶段二 · BRAR 人气意愿指标及总验收

开发 `brar.py`、注册两个 BRAR 节点，增加 `tests/foundation/technical_indicators/test_brar_calculation.py`，在现有股票日线 PostgreSQL 隔离集成测试中增加两项指标联合场景。总验收通过后，在 HTML 算子清单记录公开名称、公式、上下游和实际预热窗口。

- 按方案第 6 节分别核对 AR 和 BR 首值。补测向上和向下跳空、上下幅度均有效、单线分母为零、分子为零、`period=1`、短历史、批大小为 1 和窗口跨批。补齐阶段一同等的来源与参数反例。
- 与 `ROC(1)`、`MTM(1)` 合算，核对各批只执行一次 `close_lag(1)`，以及四个求和分别绑定正确的幅度列。PSY、BRAR 联合读取一份行情，既有指标结果通过回归。
- 复用隔离数据库的三根浦发银行股票日线。确认停牌日不占序号，实际收盘价不复权为 20、20、20，前复权为 10、10、20。下表用开高低、收盘、复权因子独立算出验收值。连接释放后数据库连接池检出数归零。 [隔离 PostgreSQL 夹具及适配器入口](../../tests/app/technical_indicators/test_stock_daily_prod_recent.py)

| 行情 | `PSY(1,2).value` | `PSY(1,2).signal` | `BRAR(1).ar` | `BRAR(1).br` |
| --- | --- | --- | --- | --- |
| 不复权 | 空、0、0 | 空、空、0 | 500、500、500 | 空、500、500 |
| 前复权 | 空、0、100 | 空、空、50 | 500、500、500 | 空、500、空 |

- 完成 §4 的四个联合请求。每次在历史充足时交付 526 根并返回 500 根。在同一来源行情和复权基准下，逐一比对两个分页的重叠日期。四列空值位置一致、按前端 `toFixed(2)` 显示一致，记录最大的未舍入差。若非常接近的两个结果落在两位小数舍入边界的两侧，由独立参考定位，处理后重新验收。完成联合取消重试、技术指标包、股票日线应用和现有 HTTP 消费者回归。 [第四批显示及回归验收记录](technical-indicator-fourth-expansion-low-level-design-v1.md#11-阶段三独立审计)

## 6. LLD 与方案独立审计

按方案逐条对照详细设计，并从现有实现复查每个复用节点交付的列、原始与派生数据的跨批保留，以及请求入口到结果的日期对齐。CodeGraph `codegraph_explore` 用于定位相关入口、计算节点、股票日线读取和调用方，计算行为以当前源码和测试为依据。

| 方案要求 | LLD 对照及结论 |
| --- | --- |
| §1 交付范围，股票日线两种行情，DPO 暂缓 | §1 保留相同范围。前收取同一复权序列的实际上一根，停牌规则沿用股票日线适配器。 |
| §2、§6 PSY 公式和手算 | §2.1 的上涨标记保留缺前收的空值，平盘计入分母。完整窗口和简单平均与手算首值一致。 |
| §2、§6 BRAR 公式和手算 | §2.2 的 AR 只用当根，BR 先判断前收再取非负幅度。独立手算确认 AR 或 BR 可单独为空，另一线仍可出值。 |
| §3 复用已有算子 | §2 的输入列和节点参数已从现有实现核对。按注册表的来源绑定区分求和窗，`close_change` 和 `close_lag(1)` 各自能与现有指标合并。实际步骤计数列入 §5。 |
| §4 预热和读取 | §3、§4 独立推导得 PSY 前置 17 根，BRAR 前置 26 根，联合取最大值 26 根。116 行为六个求和窗口派生保留的行数合计，另有一根原始前收行情。阶段一与阶段二的有界读取预算和方案一致。 |
| §5 两阶段放行 | §5 保留先 PSY、再 BRAR 和总验收的顺序，明确每个阶段的样本、失败反例、资源释放及验收标准。 |

使用现有滚动求和 SQL 和派生尾部模板，在内存中对两组七根行情、两组参数、三个批大小（1、2、7）进行验证。四列共 336 个结果与独立分数参考核对一致，比较覆盖首值、空值、零分母和两位小数。样本更换批大小后，未舍入值一致。方案手算和 PostgreSQL 夹具的预期值均已通过独立公式复算。依赖与注册、RSI、VR、CR、ROC、MTM、复权、清理和架构边界的 83 个现有测试通过。

**审计结论。** LLD 与方案口径一致，无新增待拍板事项。真实行情耗时、跨分页显示、完整的适配器链路和新算子的回归验证是两阶段实施的放行条件。

## 7. 阶段一独立审计

开工前通过 CodeGraph 和源码复核内置注册、收盘涨跌量、滚动求和、双线组装、历史合并及股票日线适配器。83 项现有测试通过。实现完成后，使用已提交基线加本阶段三个代码和测试文件的临时副本独立验收，92 项通过。

| 验收项 | 结果 |
| --- | --- |
| PSY 主线及伴随线 | 方案第 6 节手算、平盘和下跌计为 0、缺前收为空、全涨为 100、周期或伴随周期为 1、短历史和资源不足反例均通过。批大小 1、2、5 的手算结果一致。 |
| 注册与节点复用 | 公开范围仅为股票日线不复权和前复权，内部节点、无效周期及其他来源在打开行情前被拒绝。合算跨六批，每批只执行一次共享的 `close_change`，相同主线周期共算一次。RSI 和 VR 与各自基线一致。 |
| 取消与释放 | 首批交付 2 根后取消，清理完成并释放读连接和临时资源。同参重试读取 10 根，日期与两列值均和正常请求相同。 |

贵州茅台 2026-11-20 截止的两个 DG 请求各交付 517 根、返回 500 根。参考各单独读取 517 根标准化收盘价，以分数和独立公式计算。共比对 2,000 个指标值，日期和两位小数显示一致，最大未舍入差约 `1.42×10⁻¹⁴`。前复权基准是 2026-12-02 的复权因子 8.6469。以下耗时为本次单次请求，SQL 逻辑行数与定位行数分别记录。

| 行情 | 定位行数 | 股票日线文件 | 复权因子文件 | SQL 逻辑处理行数 | 请求耗时 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 不复权 | 517 | 517 | 0 | 9,809 | 531.4 毫秒 |
| 前复权 | 517 | 517 | 518 | 9,809 | 683.0 毫秒 |

**审计结论。** 阶段一满足方案和 LLD 的放行条件。
