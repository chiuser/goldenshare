# 技术指标算子库首批扩充方案 v1

**2026-12-02 · 方案与实施 LLD 已编制，待分阶段开发。** 管理员已确认首批范围、默认参数、ATR 采用 Wilder 平滑，以及将现有 MACD 和趋势通道的 EMA 计算迁入独立 EMA 算子。现有源码仍按原实现运行。本方案承接[算子库整体设计](technical-indicator-operator-library-low-level-design-v1.md)，公式清单见[算子清单](technical-indicator-operator-catalog.html#first)，文件分工、预热实测及验收见[本期实施 LLD](technical-indicator-first-expansion-low-level-design-v1.md)。

## 1. 目标与范围

在现有共享包内增加真实波幅、Wilder ATR、EMA 和肯特纳通道，让基础算子可被直接请求或被组合指标复用。首批完成的标志包括 **MACD 和现有趋势通道实际调用新 EMA 算子，两个旧实现中的 EMA 递推都已移除**。EXPMA 用同一 EMA 算子的 12、50 两个周期交付计算能力。

新增公开算子从现有 `TechnicalIndicatorService.calculate` 调用，首批验收范围是股票日线不复权和前复权。MACD 和趋势通道迁移覆盖其当前已启用的调用范围，继续按原接口、参数、返回字段和算法契约交付。改动范围限于共享包、相关测试和说明文档。股票技术面因子只作公式对照，运行时读取现有行情及复权因子。页面接入、HTTP 扩展、历史物化及部署属于后续单独工作。 [当前运行配置](/Users/congming/github/goldenshare/src/app/runtime/technical_indicators/composition.py) · [计算服务](/Users/congming/github/goldenshare/packages/technical_indicators/src/goldenshare_technical_indicators/service.py)

## 2. 公式选型

每项单独记录用途、所选公式及理由、输入输出、初值、单位和前置历史。以下周期和倍数是方案采用的首期默认参数，可以用同一接口按需指定周期。它们来自现有对照字段或可复算的参考公式，效果与资源验收使用下文规定的样本。

| 算子或指标 | 选用公式 | 选择理由与边界 |
| --- | --- | --- |
| 真实波幅 TR | `max(最高−最低, abs(最高−前收), abs(最低−前收))`。前收取同一复权口径的上一根已交付 K 线。真实行情起点缺前收时，该根为空。 | 同时反映盘中振幅和相邻 K 线间跳变。TR 在库内单独计算供 ATR 使用，预留 DMI 复用。 |
| ATR 平均真实波幅 | 默认 `N=20`。首 `N` 个有效 TR 取简单均值为初值。其后 `ATR=前 ATR+(TR−前 ATR)/N`。未满 `N` 个有效 TR 时为空。第一根无 TR，正常日线从第 `N+1` 根起可出值。 | 管理员已决定采用 Wilder，使单次波动的影响逐步衰减。20 取自前期股票日线对照周期，便于在相同周期下比较平滑差异。Tushare 样本中的滚动简单平均作为对照。 [Wilder 公式](https://ta-lib.org/functions/atr.html) |
| EMA 指数移动平均 | `EMA=前 EMA+2/(N+1)×(当根输入−前 EMA)`。首个有效输入作为初值，`N=1` 时输出输入本身。公开入口默认收盘价、`N=20`，输出单条 `value`。 | 用同一计算实现处理收盘价、最高价、最低价、典型价及 DIF。20 是方案为独立日线均线选用的默认周期，与首批样本的 EMA(20) 对照一致。MACD 及趋势通道继续各用现有周期和起算语义。 |
| EXPMA 双指数平均线 | `EMA₁₂(收盘)`、`EMA₅₀(收盘)`。 | 两个周期分别请求 EMA。寒武纪上市起点的不复权和前复权样本对照了两线。Tushare 的 EXPMA 字段映射到 EMA 参数，计算由 EMA 实现。 |
| KTN 肯特纳通道 | 典型价 `TP=(最高+最低+收盘)/3`。中轨 `EMA₂₀(TP)`，上轨和下轨为中轨加减 `2×Wilder ATR₁₀`。中轨按 EMA 首值输出，上下轨从 ATR 有值时输出。字段为 `middle/upper/lower`。 | 中轨由 K 线三价共同确定，通道宽度使用连续平滑的波动尺度。同一请求的 Wilder ATR(10) 可供通道复用。默认 20、10、2 从已有对照取值，带宽公式按本库用途选用 Wilder。用波幅突变与持续变化的读数单独验收幅宽变化。 [肯特纳通道的公式选择](https://www.tradingview.com/support/solutions/43000502266-keltner-channels-kc/) |

TR、ATR、价格 EMA 和 KTN 三轨均使用行情价格单位。Tushare 对照见[算子清单的样本记录](technical-indicator-operator-catalog.html#atr-selection)。其中寒武纪样本验证了首根起算、EMA 和 EXPMA 等候选公式，也对照了 Tushare 采用简单平均的 ATR 和 KTN。Wilder ATR 及本方案 KTN 以独立 Wilder 参考公式验收。

## 3. EMA 抽取与现有算子迁移

### 3.1 沿用计算依赖和批次执行

[内置注册表](/Users/congming/github/goldenshare/packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/__init__.py)、[依赖展开](/Users/congming/github/goldenshare/packages/technical_indicators/src/goldenshare_technical_indicators/calculation/dependencies.py)和[批次执行](/Users/congming/github/goldenshare/packages/technical_indicators/src/goldenshare_technical_indicators/calculation/engine.py)分别负责注册、依赖排序去重和传入同批行情。各组合算子声明它要的上游实例，按序号消费本批结果。公开的 EMA 请求和内部 EMA 依赖通过一份计算实现执行，由库内声明具体的输入序列。

目前依赖去重按证券、周期、复权、算子、版本、参数和初始化识别。支持派生输入时，把输入序列的身份纳入去重。行情列按字段区分，派生序列按生产它的节点和输出列区分。涉及不同的起算状态或历史语义也要区分。现有请求接口仍用已声明参数，输入绑定由内置算子声明完成。用最小的内部扩展表达首批实际需要的绑定。

### 3.2 MACD 和趋势通道都必须改用 EMA

| 消费者 | 迁移后依赖 | 现行行为对照 |
| --- | --- | --- |
| MACD | 快、慢 EMA 读取收盘序列，计算 DIF，DIF 再交给同一 EMA 算子计算 DEA，MACD 汇总 DIF、DEA 和 `2×(DIF−DEA)`。 | 现行 SQL 在相对起始收盘价的偏移量上平滑，并在该坐标上相减得到 DIF。迁移时把这条精度路径纳入 EMA 的输入与结果消费设计，验收避免先恢复两条绝对价格再相减带来的消减误差。保留原参数关系、时间对齐、首根三个零和当前 MACD 整体预热口径。 [MACD 实现与状态](/Users/congming/github/goldenshare/packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/macd.py) · [分段计算](/Users/congming/github/goldenshare/packages/technical_indicators/src/goldenshare_technical_indicators/calculation/sql/macd_segment.sql) |
| 现有趋势通道 | 四个实例分别计算 `EMA₂₅(最高)`、`EMA₂₅(最低)`、`EMA₉₀(最高)`、`EMA₉₀(最低)`，通道算子映射现有四轨。 | 保留四条线各自的首值、固定 500 根预热、真实起点不足时的规则及已有 0.01 绝对误差验收。两条最高价线与两条最低价线分别计算，输入序列和周期都进入去重条件。 [趋势通道实现](/Users/congming/github/goldenshare/packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/trend_channel.py) · [原专项验收](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-trend-channel-plan-v1.md) |
| 肯特纳通道 | 典型价交给 EMA，真实波幅交给 Wilder ATR，通道汇总三轨。组合请求里的独立 ATR(10) 和通道的同口径 ATR(10) 复用一份结果。 | 中轨和带宽的起算与空值规则独立验证。ATR(10) 与 ATR(20) 可共用 TR，分别计算 Wilder 平滑。 |

MACD 和趋势通道各自切换时，同步移除原首次计算、分段计算中已被 EMA 接替的递推逻辑及资源声明。针对现有 SQL 白名单和打包测试更新资源清单。旧版本对照在测试环境用基线代码或已存的基线输出执行。最终发布的共享包只有一份 EMA 递推实现。原业务装配对 MACD `2.0.0`、趋势通道 `1.0.0` 的版本和字段有校验，等价是本期交付条件。若实测无法满足现有契约，先修正迁移实现并复验。 [股票日线版本/输出检查](/Users/congming/github/goldenshare/src/biz/services/wealth/market/stock_detail/stock_daily_kline_calculations.py) · [指数日线版本检查](/Users/congming/github/goldenshare/src/biz/services/wealth/market/index_detail/index_daily_kline_service.py) · [SQL 资源白名单](/Users/congming/github/goldenshare/packages/technical_indicators/src/goldenshare_technical_indicators/calculation/sql_templates.py)

## 4. 历史、预算与中断

从截止日期选目标段，再从第一根目标 K 线向更早取所需历史。按时间正序计算，仅输出目标。并行依赖取实际历史需求的最大值，含多级依赖时先逐链推导所需历史。批次之间传递上一根收盘、窗口或平滑状态。到达已确认的可用行情起点时按各自首值规则计算。读数失败维持现有错误语义。 [历史要求](/Users/congming/github/goldenshare/packages/technical_indicators/src/goldenshare_technical_indicators/calculation/history.py) · [选页校验](/Users/congming/github/goldenshare/packages/technical_indicators/src/goldenshare_technical_indicators/sources/session.py)

- **Wilder ATR。** 在目标首根之前需要 `N+k` 根，其中 `N` 根保证可构造种子用的首 `N` 个 TR，`k` 为从种子继续递推到目标首根的次数。初值误差经过 `k` 次缩放为 `(1−1/N)^k`。当 `N=1` 时，当前有效 TR 即当前 ATR。
- **EMA。** 短窗口起点和长历史参考的初值差经过 `k` 次更新乘 `(1−2/(N+1))^k`。根据已验证的输入范围和允许误差确定周期参数对应的前置需求。EMA(250) 单独覆盖长周期。MACD 继续用其快、慢及信号组合的既有误差推导，趋势通道继续声明 500 根。肯特纳通道同时预算中轨和带宽，两侧的带宽误差会乘以倍数，验收比较三条线。
- **每次读数。** 设实际输出 `R` 根、合并前置 `W` 根，计划交付行情 `R+W` 根。常规库请求默认目标上限 500，已有特定周期入口继续用自己的合同。组合多个算子共用该批行情。记录源行数、文件数、查询数以及 SQL 累计处理行数，分别比较读取与运算开销。现有默认输入上限 1,500,000 根、每批 8,192 根、总目标 8,000 毫秒（含 2,000 毫秒清理预留）和配置资源上限继续适用。 [运行设置](/Users/congming/github/goldenshare/src/foundation/config/settings.py)
- **取消与重试。** 取消、超时或失败按现有执行控制停止后续批次，释放输入会话、临时表、连接和并发许可。对同一截止日和参数重试时，重新取该请求所需行情和前置历史。验收计入正常请求、前后版本对照、独立参考输入、取消前交付的实际根数及一次同参重试。每项按实际 `R+W` 或取消时计数分别记录，预期耗时由现有时限及实测给出。

新增 Wilder ATR、独立 EMA、肯特纳通道的精度目标、推导窗口、有界样本和正常及中断读数预算详见[本期 LLD](technical-indicator-first-expansion-low-level-design-v1.md)。现有 MACD、趋势通道的验收阈值沿用适用的原合同。

## 5. 实施顺序与验收

每一步先补对应 LLD 和代码影响面，再开发和独立验收。

| 顺序 | 交付内容 | 放行证据 |
| --- | --- | --- |
| 1 | TR 与 Wilder ATR | 使用独立手算样本验证跳空、真实起点、首个有效值、`N=1` 和 Wilder 递推。例如 TR 序列 `2,4,6,10`、`N=3` 时，ATR 先出 4，下一根为 6。再核对不复权、前复权、窗口不足、跨批和不同历史窗口的重合结果。 |
| 2 | 独立 EMA 与 EXPMA | 直接通过注册表和库入口请求 EMA，验证收盘价、内部输入绑定、首值、`N=1` 和长周期。12、50 两线按独立参考值对照。验证相同输入和参数只执行一次，周期相同但输入序列、上游输出列或起算口径不同时分别计算。 |
| 3 | MACD、趋势通道逐个迁移 | 使用改动前版本冻结基线。逐一验证迁移后的同源同参、首尾页、跨批和长短历史，核对未舍入结果、日期位置、空值、算法版本和现有行情回包。MACD 覆盖现有股票、指数的日线、周月线和分钟线适用路径，趋势通道覆盖当前支持的股票及指数日线。分别确认原 EMA 递推无运行引用并清除旧实现。 |
| 4 | 肯特纳通道与首批总验收 | 独立计算中轨、带宽和上下轨，核对初始空值、对称性及波幅突变，完成股票日线不复权和前复权的有界核验。联合请求证明只读一份行情，TR 被两种周期复用，通道与独立 ATR(10) 共用同一结果。完成耗时、清理、取消和同参重试对账。 |

用 [现有数值回归](/Users/congming/github/goldenshare/tests/foundation/technical_indicators/test_stage_c_output.py)、[MACD 平滑边界](/Users/congming/github/goldenshare/tests/foundation/technical_indicators/test_smoothing_boundaries.py)、[趋势通道对照](/Users/congming/github/goldenshare/tests/foundation/technical_indicators/test_trend_channel_calculation.py)、[股票周月线](/Users/congming/github/goldenshare/tests/foundation/technical_indicators/test_stock_period_calculation.py)、[共享读取](/Users/congming/github/goldenshare/tests/foundation/technical_indicators/test_request_reuse_correction.py)和[取消重试](/Users/congming/github/goldenshare/tests/app/technical_indicators/test_execution_cancellation.py)作为现有行为基线。业务集成沿用[股票日线](/Users/congming/github/goldenshare/tests/app/technical_indicators/test_stock_daily_integration.py)与[指数日线](/Users/congming/github/goldenshare/tests/app/technical_indicators/test_index_daily_kline_integration.py)入口。CodeGraph 已用于核对注册、历史要求、依赖执行和业务装配。方案编制阶段仅核对源码、既有测试与已取得的有界源样本。
