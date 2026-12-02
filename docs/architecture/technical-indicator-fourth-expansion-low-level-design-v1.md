# 技术指标算子库第四批扩充 LLD v1

**2026-12-02 · 详细设计，与方案的一致性审计已完成。** 本文承接[第四批方案](technical-indicator-fourth-expansion-plan-v1.md)，交付 BIAS、BBI、ROC、MTM、DFMA。复用现有收盘价均值、行情批次和滚动求和。新增历史收盘价引用与派生序列的简单平均，按三阶段交付和验收。

## 1. 调用范围、参数和结果

通过 `TechnicalIndicatorService.calculate` 的现行 `CalculationRequest.calculations` 提交算子及参数。五个公开算子算法版本均为 `1.0.0`，以 `supported_periods=()` 配合明确的 `additional_sources` 宣告股票日线不复权 `none` 和前复权 `qfq`。同一批行情以 `seq` 关联，各列随 `CalculationResult.times` 对齐到当前交易日。交付范围为共享包、本批测试和文档，现行股票详情调用方依其既有计算清单运行。 [请求与结果](../../packages/technical_indicators/src/goldenshare_technical_indicators/contracts.py) · [定义与校验](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/calculation.py) · [装配入口](../../src/app/runtime/technical_indicators/composition.py) · [股票详情入口](../../src/biz/api/wealth/market/stock_detail.py)

| 算子 | 默认参数 | 字段、公式与单位 |
| --- | --- | --- |
| `bias` | `period=6` | `value=100×(C/SMAₙ(C)−1)`，百分数。一条输出对应一个周期。调用方可用同一算子 ID 分别请求 6、12、24。 |
| `bbi` | `period1=3`、`period2=6`、`period3=12`、`period4=20` | `value` 为四条收盘价简单均线的等权平均，与输入使用同一价格单位。不复权和前复权的默认值相同。 |
| `roc` | `period=12`、`signal=6` | `value=100×(C/C₋ₙ−1)`，`signal=SMAₘ(value)`，均为百分数。 |
| `mtm` | `period=12`、`signal=6` | `value=C−C₋ₙ`，`signal=SMAₘ(value)`，均使用输入价格单位。 |
| `dfma` | `fast=10`、`slow=50`、`signal=10` | `value=SMAₛ(C)−SMAₗ(C)`，`signal=SMAₘ(value)`，均使用输入价格单位。 |

字段均为允许 `NULL` 的 `DOUBLE`。BIAS、ROC 沿用无量纲元数据 `dimensionless`，值 `5` 表示 `5%`。BBI、MTM、DFMA 使用 `source_price_unit`。`C₋ₙ` 指同一复权序列向前 N 根有效 K 线的收盘价。所有周期沿用 `ParameterSpec` 的正整数校验，DFMA 的 `fast<slow` 沿用 `parameter_relations`。BBI 的四项等权按参数位置计，重复周期可共用同一个均值，仍按相应的位置计入算术平均。

- BIAS 在均线窗口完整且均线非零时出值。BBI 等四条均线均有值后输出。
- ROC、MTM 的主线从第 N+1 根具备历史。ROC 的历史收盘价为零时主线为空，MTM 按价格差出值。有效持平输出 0。
- DFMA 的主线从第 L 根具备完整均线。三项伴随线要求最近 M 个主线位置均有效，当前主线存在时可先交付主线。空值占据原位置，移出窗口后恢复输出。`signal=1` 时伴随线复制主线。合法短历史保留业务返回日期。

## 2. 代码位置和依赖顺序

新增实现置于 `packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/`，在 `indicators/__init__.py` 按现有模式注册。内部定义从 `resolve_dependency` 使用，直接请求走现有内部算子拒绝规则。参数通过现有 `Dependency` 和 `SeriesInput` 告知执行引擎。节点按算子、参数、输入序列等身份在同一请求内合并。 [内置注册表](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/__init__.py) · [依赖展开](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/dependencies.py)

| 阶段 | 文件及节点 | 分工 |
| --- | --- | --- |
| 1 | `bias.py`、`bbi.py` | 直接绑定现有 `window_mean(period)`。BIAS 将均值与当根收盘按 `seq` 对应。BBI 按 `seq` 对齐四个均值并等权求平均。条件与算术表达式落实 §1 的空值规则。 |
| 2 | `close_lag.py` 内部节点 `close_lag` | 用现有行情批次计算 `lag(close,N) over (order by seq)`，先计算含保留行情的整批，再筛出本批新序号，交付当前收盘和 N 根前的收盘。历史不足时只有前价为空。相同 N 的 ROC、MTM 共用该节点。 |
| 2 | `roc.py`、`mtm.py`，内部节点 `roc_value`、`mtm_value` | 两项主线共用 `close_lag.py` 的执行结构，从同一张依赖表取当前和历史收盘价，各自应用固定公式输出 `seq/value`。主线节点的参数只有 `period`，同回看期但不同伴随周期的请求可共享主线。 |
| 2 | `series_sma.py` 内部节点 `series_sma` | 通过 `SeriesInput` 绑定现有 `rolling_sum(period=M)` 的输出。`rolling_sum` 另通过 `SeriesInput` 绑定各自主线的 `value`。`series_sma` 把完整窗口的和除以 M，`NULL` 自然保留。相同主线和 M 可复用，ROC、MTM 与 DFMA 的主线各自计量和执行。三个公开算子复用同文件的双线组装，按 `seq` 输出 `value/signal`。 |
| 3 | `dfma.py`，内部节点 `dfma_difference` | 差值节点只接收 `fast/slow`，绑定两个 `window_mean`，按 `seq` 求短线减长线。公开节点复用 `series_sma` 形成伴随线，并将两列按 `seq` 合并。 |

MA 和 BOLL 目前用同一 `window_mean` 定义与周期。BIAS、BBI、DFMA 主线也按同一参数绑定，继续使用该节点。直接读行情的节点声明 `close`。只消费派生输出的节点由依赖提供所需字段。新增简单投影及组合写入各自节点的固定 SQL 步骤和批表，沿用 `SqlStep`、固定表角色和参数绑定。 [收盘均值](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/moving_average.py) · [BOLL](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/bollinger_bands.py) · [滚动求和 SQL](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/sql/rolling_sum.sql)

## 3. 跨批与输出

1. `PriceInputSession` 选择目标和前置行情，完成复权并按时间生成连续 `seq`。每批输入为前批保留行情与本批新行。`window_mean` 继续使用其窗口，`close_lag` 复用该输入。先计算窗口函数再按本批 `new_first_seq/new_last_seq` 筛选，保证换批第一根仍能引用前批收盘价。
2. 每个主线和组合节点交付当前批完整的 `seq`，未成熟位置也输出行。子节点表可读，输出表由创建节点声明并持有。引擎逆依赖顺序释放当批表。
3. `rolling_sum` 已有的派生尾部按节点与源列保存 M−1 个位置，保留空值。计算求和时要求有效值计数达到 M，然后输出本批新行。`series_sma` 从求和得到结果，只有当批输出表。各公开节点组装后由 `OutputCollector` 裁去前置行情，保持请求实例顺序。
4. 正常完成、读取失败、计算失败和取消均使用 `TechnicalIndicatorService` 的清理路径，关闭该次请求的批表、派生状态、读连接和执行连接。同参重试从选取行情和计算准备开始，读取与状态均归新请求。现有配置限制和错误语义由原入口处理。 [价格输入](../../packages/technical_indicators/src/goldenshare_technical_indicators/sources/session.py) · [派生尾部](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/derived_window.py) · [批次执行](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/engine.py) · [结果收集](../../packages/technical_indicators/src/goldenshare_technical_indicators/output/collector.py) · [清理入口](../../packages/technical_indicators/src/goldenshare_technical_indicators/service.py)

## 4. 历史声明和验证开销

`W` 表示目标首根之前应多读的行情根数。`P` 表示相邻计算批之间需要重复提供给窗口计算的原始行情尾部。引擎对所有节点各自的 `W` 和 `P` 取最大值。串联计算的总历史由公开组合节点显式声明。 [历史合并](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/history.py)

| 节点 | 自身声明 `P` | 自身声明 `W` | 来源 |
| --- | ---: | ---: | --- |
| 已有 `window_mean` | N−1 | N−1 | 含当前根的收盘价平均窗口。 |
| `bias`、`bbi` | 0 | BIAS 为 N−1，BBI 为最长周期减 1 | 原始批间尾部由 `window_mean` 声明。 |
| `close_lag` | N | N | 要能从当前根引用 N 根前的原始收盘价。 |
| `roc_value`、`mtm_value` | 0 | N | 前值由 `close_lag` 交付。 |
| `dfma_difference` | 0 | L−1 | 长短均值由 `window_mean` 交付，L 是长周期。 |
| 已有 `rolling_sum` | 0 | M−1 | 其私有尾部保存 M−1 个主线位置。 |
| `series_sma` | 0 | 0 | 求和与窗口由 `rolling_sum` 交付。 |
| `roc`、`mtm`、`dfma` | 0 | ROC/MTM 为 N+M−1，DFMA 为 L+M−2 | 首个伴随线还需向前计算 M−1 个主线值。 |

默认 BIAS、BBI、ROC、MTM、DFMA 各需 5、19、17、17、58 根前置。BIAS(6/12/24) 一起请求取最大 23 根。五项默认同查返回 500 根时，历史充足则交付 `500+58=558` 根。批间原始行情最多 `max(5,19,12,12,49)=49` 根，另外三条伴随线的派生尾部合计最多 `5+5+9=19` 行。两个数字分别统计原始行情尾部和派生状态，随请求中实际参数及绑定而变化。这个默认组合共有 3、6、10、12、20、50 六个不同周期的收盘均值，同周期已加入 MA 或 BOLL 时继续复用。

| 验证 | 读取预算和计量 |
| --- | --- |
| 阶段一 | 目标 500 根。BIAS 默认 505，BIAS 三周期 523。BBI 默认单独或与默认 BIAS、MA、BOLL 联合时交付 519 根。用于验收复用的 MA/BOLL 单独基线同样交付 519 根。 |
| 阶段二 | 目标 500 根，默认 ROC、MTM 单项或联合各交付 517 根。回看 12 根的共享测试另用小批样本执行。 |
| 阶段三 | 默认五项每次交付 558 根。DG 采用贵州茅台 `600519.SH`，截止日 2026-10-20 与 2026-11-20，各做不复权和前复权，合计四次新算子请求，共 `4×558=2,232` 根交付量。独立公式对照按同四段各读一次标准化收盘价，另计 `4×558=2,232` 根。此范围沿用第三批已使用的有界样本。 |
| 取消及重试 | 在隔离样本中分别覆盖保留原始行情和写入派生尾部后的取消。记取消前计算入口已经交付的 C 根及同参重试实际读数。历史足够时，两次计算合计交付 `C+R+W`。记录定位读取、已打开文件和复权因子开销，分别与计算入口交付量对账。 |

上表为预热推导和验证计划。实际 SQL 逻辑行数含多步骤对同一批的处理，按现有统计记录。录入实际运行的文件量、定位行数、逻辑行数、耗时及资源释放结果。正式行情仅读取上述有界股票日线，隔离 PostgreSQL 与测试文件使用临时目录。当前运行配置约束继续生效。 [运行配置](../../src/foundation/config/settings.py) · [前序样本记录](technical-indicator-third-expansion-low-level-design-v1.md#11-阶段四与总验收)

## 5. 三个开发阶段及放行条件

| 阶段 | 开发内容 | 验收标准 |
| --- | --- | --- |
| 1. BIAS、BBI | 完成两个公开定义、均值依赖、合并 SQL 和 `test_bias_bbi_calculation.py`。登记并核对可发现范围。 | 用方案 §6 的独立手算核对公式、短历史、刚满窗口、合法 0 及 BIAS 均值为 0。对同段行情以批大小 1 根和一次一批重复核对。默认 BBI 的两种复权均为 `3/6/12/20`。在相同行情范围上，相同周期的 BIAS、BBI、MA、BOLL 每批只执行一个均值节点，MA/BOLL 结果逐项一致。校验 505、523、519 根交付量。 |
| 2. ROC、MTM | 先实现并独立验收 `close_lag`，再实现两条主线和可复用 `series_sma`，登记 ROC/MTM，新增 `test_roc_mtm_calculation.py`。 | 使用 N=3、批大小为 2 和 1 的隔离样本，验证换批及回看位置。两项同 N 每批共用一个历史引用，不同 N 各自计算。改变伴随周期时可共享同一条主线。用手算与合法 0 证明涨跌、持平、分母为零、信号窗空值退出时恢复以及 M=1 的行为。默认双线的前置为 17 根，500 根结果的交付量为 517。核对取消与同参重试。 |
| 3. DFMA 和总验收 | 完成长短均线差、伴随线、`test_dfma_calculation.py`，核对既有 MA/BOLL 及第三批指标，回填 HTML 算子清单。 | 核对短长周期关系、差值和伴随线首值、三种输入绑定的隔离。按 §4 进行两种复权的 DG 独立计算及重叠页验证，默认五项交付 558 根。用隔离 PostgreSQL 的股票日线与复权因子验证五项从实际适配器出值和连接归还。完成取消重试、既有消费入口与包边界回归。 |

各阶段核对正常参数以及现有规则下的无效请求。公开算子分别测试指数日线、股票非日线和后复权的拒绝。内部节点验证可作为依赖并拒绝直接请求。预热输入的反例采用业务输出仍需按日期返回的合法短历史与仍有更早行情但超出资源约束的查询，分别验证首期空值和现行资源错误。参考值来自独立分数运算或明确的字面结果。夹具复用现有股票日线生产字段和日期语义。隔离 PostgreSQL 用例可复用已有样本建表、日历、停牌及复权因子设置。 [注册与可见性测试](../../tests/foundation/technical_indicators/test_registry_dependencies.py) · [批次样本](../../tests/foundation/technical_indicators/test_nine_turn_calculation.py) · [复权合同测试](../../tests/foundation/technical_indicators/test_price_adjustment.py) · [隔离 PostgreSQL](../../tests/app/technical_indicators/test_stock_daily_prod_recent.py)

同日分页比较前先确认源行情与复权基准一致，再核对字段与空值，记录未舍入差，并验证两位小数展示一致。两位小数比较覆盖舍入边界，半分附近用独立精确参考定位误差。前复权现行基准取可用的最新复权因子，各页对照时记录基准日期和值。股票详情的既有消费及输入、输出生命周期继续用现有回归验证。 [DG 复权因子入口](../../src/foundation/clients/local_lake/technical_indicator_price_source.py) · [PostgreSQL 复权因子入口](../../src/foundation/clients/technical_indicator_postgres.py) · [原有分页回归](../../tests/foundation/technical_indicators/test_history_and_paging.py)

每阶段先按本阶段口径做开工核对，完成后记录设计要求对应的代码、测试和验证结果。依赖复用、业务数值、读取范围和释放行为通过后进入下一阶段。公式、默认参数、单位、上下游和预热窗口最终落回同一份 [HTML 算子清单](technical-indicator-operator-catalog.html)。

## 6. LLD 与方案的独立一致性审计

设计成稿后，按已确认的方案逐条核对公开合同、流水线和验收条件。`codegraph_explore` 用于定位注册、依赖展开及历史合并路径，源码核对补充检查行情适配器、结果收集和现有股票详情调用方。

| 方案要求 | LLD 位置 | 审计结果 |
| --- | --- | --- |
| §1 库内五项，股票日线不复权和前复权，共用行情并按交易日对齐 | §1、§3、§5 | 对应。注册需列出两种允许组合，以免沿用定义默认频率时意外开放指数和其他频率。 |
| §2、§7 的五项公式、默认值、单位及首值规则 | §1、§4、§5 | 一致。BBI 固定采用已确认的两种行情口径默认值。ROC、MTM 两条线同时交付，默认回看 12 根、伴随 6 期。DFMA 使用 10、50、10。 |
| §3 只补缺失能力，继续共享均线和滚动求和 | §2、§3 | 一致。现有注册表的隔离依赖展开验证了 MA/BOLL 均值共享、相同回看期共享、改变伴随周期共享主线，以及同周期的不同主线分别求和。该验证使用临时定义检查节点身份。 |
| §4 按目标加预热，短历史、取消和重试各自计量 | §3、§4 | 一致。由首个完整窗口反推 5、19、17、17、58 根，默认联合 500 根交付 558 根。批间原始行情与派生状态分别计量。 |
| §5、§6 的三个阶段、现有调用回归、独立数值、两种复权及重叠页 | §4、§5 | 一致。细化了阶段放行、DG 请求与对照读取、隔离库、分页时使用相同源行情和复权基准的核对条件。 |

现有注册、复权、分页、表复用、滚动窗口、错误清理和包边界的 63 项回归通过。另用隔离 DuckDB 验证历史收盘价引用与窗口计算，直接使用现有均值、滚动求和和派生尾部 SQL。两组各 13 根的构造行情分别以 1、2、3、13 根分批，五项的八个输出字段共核对 832 个值或空值。与独立分数参考的最大绝对差约为 `2.36×10⁻¹⁴`，同组行情的各批大小在两位小数显示上均一致。两组样本含零基准和价格调整，验证范围为算法设计和相关既有代码。实际新增算子入口、DG、隔离 PostgreSQL 和资源统计按 §5 随开发验收。

本轮未发现需要管理员重新选择的公式、默认参数、上线范围或返回字段。

## 7. 开工审计和阶段一验收

方案和 LLD 提交为 `264639046`。开工复核采用 CodeGraph 和源码追踪注册、行情批次、MA/BOLL 均值及结果收集，63 项基线通过。先冻结贵州茅台 2026-11-20 截止的两种复权 MA/BOLL 及第三批既有算子结果。

阶段一新增 BIAS、BBI 并直接绑定既有 `window_mean`。57 项定向回归通过，覆盖首值、均线为零、重复 BBI 周期、批大小为 1、两种复权、来源拒绝和输入资源上限。有界 DG 返回 500 根时，默认 BIAS、三周期 BIAS、默认 BBI 分别交付 505、523、519 根。默认 BIAS/BBI 与 MA/BOLL 合算仍为 519 根，两种复权各执行四个不同周期的均值，原 MA/BOLL 日期、版本、字段和未舍入输出与冻结结果逐项一致。联合请求登记文件数分别为 519、1,039，逻辑处理量各 12,966 行，耗时分别为 220.8、453.2 毫秒。

独立分数计算对照的最大绝对差，BIAS 不超过 `4.33×10⁻¹⁴`，BBI 不超过 `4.55×10⁻¹³` 元。2026-06-04 的不复权 BBI 按原收盘价小数精确计算为 1297.805 元，运行值 1297.8049999999998 元，浮点舍入在该临界点与分数参考的浮点转换相差一分。用方案中两个截止日核对 BBI，两个行情口径各 477 个重叠日的两位显示逐项一致，未舍入差最大 `2.28×10⁻¹³` 元。阶段一通过，以相同源行情和复权基准的分页一致性继续验收。

## 8. 阶段二验收

先单独执行 `close_lag` 的 3 个跨批用例，再接入 ROC、MTM 双线。70 项定向回归通过。采用收盘价等于零的人工样本，核对 ROC 空值退出后恢复、MTM 此时仍出值，且伴随周期为 1 时等于主线。用执行统计核对不同回看期各算一次、相同回看期共用，改变伴随周期时复用主线，两个同周期伴随线仍分别绑定各自输入。

DG 贵州茅台 2026-11-20 截止的两种行情口径，ROC、MTM 无论单项或联合均交付 517 根并返回 500 根。联合请求各执行一次收盘价引用、两个完整滚动和。两种行情口径分别登记 517、1,035 个文件，逻辑处理量各为 12,397 行，耗时 152.6、531.0 毫秒。四列均与独立参考保留两位小数后一致，最大未舍入差约 `1.11×10⁻¹⁴`。

隔离样本分别在保留行情和保存派生尾部时取消，两次都在已交付 2 根时释放资源。同参重试读 10 根，(R=6，W=4)，结果逐项一致。定位在取消和重试分别访问 10 个价格文件。取消登记共 13 个文件，另含最新基准及已转换两根的复权因子。重试登记共 20 个文件，最新基准文件复用同日期因子。读取统计和资源清理符合阶段二条件。
