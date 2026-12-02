# 技术指标算子库第四批扩充方案 v1

**2026-12-02 · 三个阶段均已验收。** 第四批交付 BIAS、BBI、ROC、MTM、DFMA。先复用已有收盘价均值，再补历史值引用，最后让已算出的指标序列继续做简单平均。第 7 节记录参数和输出决定，第 8 节记录共享均值改造。 [第四批 LLD](technical-indicator-fourth-expansion-low-level-design-v1.md) · [算子清单](technical-indicator-operator-catalog.html#backlog) · [第三批实施记录](technical-indicator-third-expansion-low-level-design-v1.md)

## 1. 目标和范围

让调用方在一次请求中计算价格偏离、合成均线、价格动量和长短均线差。同一证券、频率和复权口径下，使用同一段行情。每批相同周期的收盘价均值只计算一次，同一距离的历史收盘价也只引用一次。

首版范围为库内算子入口、股票日线不复权和前复权、本批回归及 HTML 算子清单。行情输入用现有适配器交付的收盘价。上一根指同一序列的上一根有效日 K 线，以交易记录计数。五项结果都对齐到当前 K 线日期。 [库入口](../../packages/technical_indicators/src/goldenshare_technical_indicators/service.py) · [现有股票日线算子注册方式](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/atr.py)

## 2. 逐项公式和默认参数

`C(t)` 是当前收盘价，`C(t−N)` 是向前 N 根的收盘价。`SMAₙ(X)` 是含当前值的最近 N 个位置的等权平均。窗口内每个位置都要有值，空值继续占据原位置。Tushare 股票技术面因子（专业版）的字段和参数用于对照。公式和默认值按本批用途单独确定。 [Tushare 字段与参数](https://tushare.pro/document/2?doc_id=328) · [TA-Lib 简单移动平均公式](https://ta-lib.org/functions/sma.html)

| 算子 | 公式和默认值 | 结果和首值 |
| --- | --- | --- |
| `bias` 乖离率 | `100×(C(t)/SMAₙ(C)−1)`。默认 N=6。一条线使用一个周期，同次请求可追加 N=12、24。 | 百分数，正值表示收盘价高于均线。第 N 根起窗口完整，均线为 0 时为空。 |
| `bbi` 多空指标 | 四条收盘价简单均线等权平均。不复权和前复权统一默认 3、6、12、20。 | 与收盘价使用同一价格单位。四条均线都出值时才输出，默认从第 20 根开始。 |
| `roc` 变动率 | 同时输出主线 `100×(C(t)/C(t−N)−1)` 与伴随线 `SMAₘ(ROC)`。默认 N=12、M=6。 [TA-Lib ROC 公式](https://ta-lib.org/functions/roc.html) | 两线都以百分数表示。主线从第 N+1 根起可计算，基准价为 0 时为空。伴随线从第 N+M 根起具备完整窗口。 |
| `mtm` 动量指标 | 同时输出主线 `C(t)−C(t−N)` 与伴随线 `SMAₘ(MTM)`。默认 N=12、M=6。 [TA-Lib Momentum 公式](https://ta-lib.org/functions/mom.html) | 两线都使用收盘价的价格单位。主线从第 N+1 根起可计算，伴随线从第 N+M 根起具备完整窗口。 |
| `dfma` 平行线差 | 主线 `SMAₛ(C)−SMAₗ(C)`，伴随线为最近 M 根主线的简单平均。默认短、长、伴随周期为 10、50、10，短周期小于长周期。 [源样本口径记录](technical-indicator-operator-catalog.html#dfma) | 两线都使用收盘价的价格单位。主线从第 L 根开始，伴随线从第 L+M−1 根开始。 |

BIAS 采用收盘价相对均线的百分差，ROC 比较两个时点的收盘价百分差，MTM 比较两个时点的价格差。前两项分母为零时没有可解释的百分比，按空值交付。若两边价格相等且分母有效，保留数值 0。DFMA 用简单均线观察长短窗口的差值，伴随线用同样等权口径平滑差值。伴随周期 M=1 时与主线相同。合法短历史保留业务返回日期，各线独立按窗口成熟程度出值。

## 3. 复用方案与影响面

| 计算路径 | 复用和新增能力 |
| --- | --- |
| 收盘价 → 收盘价均值 → BIAS、BBI 和 DFMA 主线 | MA 和 BOLL 已通过内部 `window_mean` 共用同周期收盘均值。新增算子直接依赖该节点。BBI 绑定四个周期，DFMA 绑定短长两个周期。DFMA 先形成可供下游使用的差值序列。 [均值及 MA 实现](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/moving_average.py) · [BOLL 依赖](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/bollinger_bands.py) |
| 收盘价 → 向前 N 根取值 → ROC、MTM 主线 | 增加一个内部历史值引用节点。同次请求的 ROC 与 MTM 在 N 相同时共享它。先沿用原始行情跨批保留能力，在本批处理收盘价。两个父节点使用同一个历史值，分别计算百分差和价格差。 [原始行情保留](../../packages/technical_indicators/src/goldenshare_technical_indicators/sources/session.py) |
| 指标主线 → 完整窗口的简单平均 → 伴随线 | 先验证在现有 `rolling_sum` 输出上除以周期。滚动求和已能绑定上游指定列并保留 M−1 个派生值，且要求最近 M 个值都有效。ROC、MTM、DFMA 共用这一计算方法，各自主线各做一遍平均。 [滚动求和](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/rolling_sum.py) · [派生窗口](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/derived_window.py) |

CodeGraph 与源码核对覆盖了 `TechnicalIndicatorService` 的注册入口、MA/BOLL 的共同均值、派生序列绑定、执行引擎的历史合并以及股票行情装配和现有测试。新的计算节点沿用包内注册、依赖顺序、表所有权及清理规则。相同绑定和参数才合并，尤其要保留 ROC、MTM 和 DFMA 三条不同的主线来源。以后 DPO 若需要引用过去的均线值，可沿同样方式验证派生序列的引用。 [依赖展开](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/dependencies.py) · [批次执行](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/engine.py)

## 4. 预热、读取和开销

先确定截止日期，选出业务返回的 R 根，再在第一根目标行情之前取 W 根。均线窗口包含当前值，所以 N 根均线只需前置 N−1 根。引用 N 根之前的价格需要前置 N 根。伴随线还需要主线在当前根前的 M−1 个值，因此这段历史须与主线的历史需求相加。现有计划器对各节点声明取最大值，组合算子要声明完整链路的前置总量。 [现行历史合并](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/history.py)

| 请求 | 第一条目标值之前所需 W | 目标 500 根且历史足够时的交付量 |
| --- | --- | ---: |
| BIAS 默认，或同时请求 6、12、24 | `6−1=5`，或 `max(6,12,24)−1=23` | 505，或 523 |
| BBI 默认 | `20−1=19` | 519 |
| ROC 或 MTM 默认 | 主线需 `12` 根，伴随线需 `12+6−1=17` 根 | 517 |
| DFMA 默认 | 主线需 `50−1=49` 根，伴随线需 `49+10−1=58` 根 | 558 |
| 五项按默认参数一同请求 | `max(5,19,17,17,58)=58` | 558 |

ROC、MTM、DFMA 按主线和伴随线中所需历史较长的一条取数。500 根沿用第三批的对照规模。表中数字是公式推导的行情交付量。文件数、SQL 逻辑处理行数、耗时与内存分别实测。历史不足时取到已知起点，各线在缺失窗口位置返回空值。继续沿用现有输入、分批和资源约束。 [运行配置](../../src/foundation/config/settings.py) · [第三批实测](technical-indicator-third-expansion-low-level-design-v1.md#11-阶段四与总验收)

正常请求读取 R+W 根。同参请求取消后，释放该次请求的表与读连接，重试重新取数。取消与重试合计交付量为取消前实际交付 C 根加重试实际交付量，历史足够时为 `C+R+W`。独立参考和与既有结果的对照请求分别计量。测试先记录实际读数和执行统计，性能结论以验证记录为准。

## 5. 推进次序与放行条件

| 阶段 | 交付 | 验收依据 |
| --- | --- | --- |
| 1. BIAS、BBI | 复用收盘价均值，交付单周期 BIAS 与四周期 BBI。 | 核对单周期和多周期 BIAS、BBI 最长窗口首值。两种行情口径的 BBI 默认周期均为 3、6、12、20。和 MA、BOLL 联合请求，验证同周期每批只算一次，原结果逐项一致。 |
| 2. ROC、MTM | 验收共享的 N 根前收盘价引用，再交付 ROC、MTM 各自的主线和简单平均伴随线。 | 批大小小于 N 时仍准确引用前值。相同 N 共用一次，不同 N 各算一次。覆盖上涨、下跌、持平、分母为零，以及默认 6 期伴随线刚满和空值退出后的恢复。 |
| 3. DFMA 与总验收 | 先按 §8 改造共享收盘均值，再由 DFMA 复用短长均值和派生序列简单平均。 | 核对主线与伴随线各自预热、三条伴随线输入隔离、原 MA/BOLL 的显示和耗时。完成五项联合读取、两种复权、跨批、同日分页、取消重试和总回归。 |

各阶段的代码位置、回归用例和样本参数见 LLD。实施按阶段独立验收后推进。开发完成后，把选定公式、默认参数、输出、依赖和实测预热回填到同一份 HTML 算子清单。 [阶段验收](technical-indicator-fourth-expansion-low-level-design-v1.md#5-三个开发阶段及放行条件)

## 6. 数值参考和验证边界

- 用收盘 `100、105、110、100、120` 做可独立手算的样本。第 3 根 BIAS(3) 为 `100/21`，第 4 根 BBI(1,2,3,4) 为 `103.4375`。在第 4 根，ROC(2) 为 `−100/21`，ROC 两期均值为 `55/21`，MTM(2) 为 `−5`，MTM 两期均值为 `2.5`。DFMA(2,3,2) 在第 3、4 根的主线为 `2.5、0`，第 4 根伴随线为 `1.25`。另用平价、短历史和一个导致涨跌方向变化的复权样本核对边界。
- 正向验证完整窗口与联合执行，反向验证窗口差一根、无效参数、直接调用内部节点和超出本批行情范围。跨批从 1 根开始，包含批大小小于回看距离、窗口刚好跨过批边界的情况。对照同日期的首批和续页，记录未舍入最大绝对差，并用实际两位小数规则比较展示结果。
- 验收时复用有界 DG 股票日线样本及本机隔离 PostgreSQL。用独立参考分别计算不复权和前复权，核对日期、空值、各线数值、读取根数、清理和重试。公式选型以明确的业务含义和独立参考为准，Tushare 对照用于解释差异。本版的历史根数与手算例为设计依据，跨批及真实行情结果待实施验证。

## 7. 已确认的参数和输出

1. **BBI 在不复权和前复权统一默认 `3/6/12/20`。** 切换复权时只换价格序列，四个周期保持一致。20 根收盘价均值可与默认 MA(20)、BOLL(20) 共用。Tushare 股票技术面因子（专业版）文档列出的前复权末档是 22，实际数值差异留到样本对照。 [Tushare BBI 字段](https://tushare.pro/document/2?doc_id=328) · [默认 MA(20)](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/moving_average.py) · [默认 BOLL(20)](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/bollinger_bands.py)
2. **ROC、MTM 首版均交付主线和伴随线。** 默认主线回看 12 根。伴随线取最近 6 个主线读数的简单平均，与 DFMA 复用完整窗口求和。ROC、MTM 各自默认前置为 17 根，五项合算前置由 DFMA 的 58 根决定。 [Tushare 主线和伴随线字段](https://tushare.pro/document/2?doc_id=328)

## 8. 阶段三的共享均值稳定性改造

管理员同意将共享滚动均值的数值稳定性纳入阶段三。贵州茅台不复权样本的 477 个重叠交易日中，DFMA 主线有两天的末位浮点误差使显示相差一分。共享均值将可无损转换的收盘价按整数精确求和，不能无损转换的完整窗口按固定时间顺序做补偿平均。两种处理均由原共享节点完成，是否使用整数加总取决于窗口内的价格和现有输入容量。MA、BOLL、BIAS、BBI、DFMA 继续共用该节点。 [暂停时的样本记录](technical-indicator-fourth-expansion-low-level-design-v1.md#9-阶段三审计与暂停原因)

完整窗口、简单平均公式、周期、单位、日期、来源及预热沿用本方案。均值浮点末位可能变化。验收用相同输入及复权基准比较旧 MA、BOLL 的未舍入差、两位小数显示、耗时和取数。显示差异逐项用独立参考检查舍入边界。DFMA 主线和伴随线须在两种复权的重叠日期分别通过两位显示一致性，覆盖已发现的两处差异。默认五项联合仍是返回 500 根、交付 558 根。

性能核对包括默认 MA/BOLL 联合请求与长周期均值的隔离对照，使用现有内存和请求时限。正常、取消重试和最终参考读取分别计量。阶段三独立审计及总回归通过后单独提交。 [改造与验收细节](technical-indicator-fourth-expansion-low-level-design-v1.md#10-共享均值改造及验收)
