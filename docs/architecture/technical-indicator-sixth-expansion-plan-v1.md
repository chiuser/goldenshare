# 技术指标算子库第六批扩充方案 v1

**2026-12-02 · TRIX 已验收。** 股票日线不复权和前复权均支持 TRIX 主线与简单平均伴随线。MASS 和 DPO 保留在候选清单。 [第六批 LLD](technical-indicator-sixth-expansion-low-level-design-v1.md) · [现有算子和候选指标](technical-indicator-operator-catalog.html#backlog) · [第五批验收记录](technical-indicator-fifth-expansion-low-level-design-v1.md#8-阶段二独立审计及总回归)

## 1. 交付目标

TRIX 将收盘价连做三次 EMA，再衡量平滑价格较上一根的变化率。正负表示平滑价格的方向，读数变化反映趋势在加速或减速。平滑会减弱一次急涨跌的影响，也会推迟转折。实现时复用现有 EMA 和简单平均，补齐派生序列跨批取前值的能力。 [TA-Lib 的 TRIX 定义](https://ta-lib.org/functions/trix.html)

## 2. 公式选型和首值

统一使用现有股票日线入口交付的价格，按时间升序计算。前复权使用同一请求的复权基准。相邻位置取实际交付的 K 线，休市和按现有行情合同处理的全日停牌不占窗口。每层 EMA 从该层的首个输入值起算，递推系数为 `2/(周期+1)`。伴随线使用完整窗口的简单平均。默认周期参考 Tushare 股票技术面因子（专业版）公布的参数，公式、首值、空值和预热按本方案独立验收。 [EMA 选型和现有实现](technical-indicator-first-expansion-low-level-design-v1.md#4-预热精度与计算量) · [Tushare 股票技术面因子字段及默认参数](https://tushare.pro/document/2?doc_id=328)

### TRIX 三重指数平滑

1. 对收盘价依次执行三次同周期 EMA，得到第三层平滑价格 `E3`，默认周期 12。
2. 主线 `value = 100 × (本根 E3 − 上一根 E3) / 上一根 E3`。从实际行情起点算，最早第 2 根出值。缺上一根或上一根为 0 时，该点为空。
3. 伴随线为 TRIX 主线的简单平均，默认 20 根，只有窗口中全部主线值有效才出值。在没有额外空值时，最早第 21 根出值。

例如 EMA 周期取 3，连续三根收盘为 10、18、18，第三层 EMA 为 10、11、12.5。第二根 TRIX 为 10，代表平滑价格比前一根高 10%。第三根为 `150/11`，两期伴随线为 `130/11`。虽然第三根收盘价持平，平滑曲线仍会跟上前一日的上涨。 [TRIX 主线公式](https://ta-lib.org/functions/trix.html)

## 3. 沿用的计算和接入顺序

请求继续走内置注册表、依赖展开、历史合并、按批计算和结果收集。公开算子 `trix` 交付 `value` 和 `signal` 两列。现有股票图表和行情 API 继续使用自身已有的指标配置。

| 顺序 | 计算 | 如何复用 |
| --- | --- | --- |
| 先验证多层 EMA | 让同一个 `ema_series` 消费上游已算好的 EMA 输出，使用现有跨批尾值。 | 注册表已支持绑定上游节点和字段。相同周期、同一上游序列、同一计算方式才共用一次。TRIX 第一层可与同周期、同绑定的公开 EMA 合并。MACD 还带有分段约束，实际是否合并按现有判断。 |
| 再完成 TRIX | 收盘价 → 三层 EMA → 取第三层的上一根 → 一期变动率 → 伴随线。 | 现有 `close_lag` 读取原始行情的收盘价。TRIX 需要派生序列的历史位置，补一个内部节点，沿用滚动求和的派生数据保留方法，跨批留上一根。伴随线复用 `series_sma` 和双线组装。 |

[EMA 节点及绑定](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/ema.py) · [依赖识别](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/dependencies.py) · [历史收盘价](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/close_lag.py) · [派生数据保留](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/derived_window.py) · [双线组装](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/series_sma.py)

方案验证使用七根隔离行情，让现有 EMA 依赖串联三层，并同查同周期的公开 EMA。批大小分别为 1、2、7，输出均与独立分数递推一致。注册计划只有三个 EMA 计算节点，第一层在两个请求项间共用。这个小样本验证同一起算日的依赖和跨批结果。不同起算日的收敛和最终指标显示按第 4 节验证。

## 4. 预热和两位小数一致性

从截止日向前选出业务返回的 K 线，再追加足够的前置历史。TRIX 默认前置 266 根，其中 246 根供三层 EMA 收敛。最早一根变动率需要上一根 EMA，伴随线还需此前 19 个主线值，两项合计 20 根。周期为 1 时 EMA 直接等于输入，前置量只按公式窗口计算。组合节点声明整条计算链需要的历史，同一次请求按现有规则合并。 [TRIX 预热推导](technical-indicator-sixth-expansion-low-level-design-v1.md#22-预热推导) · [现有历史合并](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/history.py)

用同一份标准化行情和同一复权基准验收。先以独立逐根递推核对同一起点，再用较长历史比对同一天在不同分页及批大小下的结果。重叠日期的空值和两位小数显示应一致，记录最大未舍入差。对贴近舍入边界的结果单独核对。

真实样本沿用第五批的贵州茅台，以及 2026-10-20 和 2026-11-20 两个截止日。不复权和前复权各发出两次请求，每次返回 500 根业务结果、交付 766 根，四次合计 3,064 根。独立参考每种复权各读 894 根，覆盖两个截止日。取消前的实际交付和同参重试的完整交付分别计量。另记录定位行数、股票日线及复权因子文件数、逻辑处理量和耗时。 [详细读取和取消预算](technical-indicator-sixth-expansion-low-level-design-v1.md#3-读取预算取消和失败)

## 5. 推进与验收

第六批为一个开发阶段。先做派生序列取前值，再接三层 EMA、TRIX 主线及 20 期伴随线。核对首值、平价、缺前值、零分母、周期为 1、短历史和跨批边界。同周期同绑定的第一层 EMA 只算一次。两种股票日线复权按确定的预热验证分页，并完成隔离 PostgreSQL、取消重试及 EMA、MACD、趋势通道、KTN、算子包和股票日线应用回归。独立审计通过后回填 HTML 算子清单并结案。 [LLD 放行标准](technical-indicator-sixth-expansion-low-level-design-v1.md#4-开发和放行标准) · [开发验收记录](technical-indicator-sixth-expansion-low-level-design-v1.md#7-开发验收)

## 6. 暂缓指标

MASS 暂缓。固定预热在连续零波幅时可能让同一天一页有值、另一页为空。每次读取到单股行情起点可以统一初值，但读量会随历史长度增长，当前优先级不足以承担这项成本。公式、反例和读量估算保留供后续评估。DPO 继续暂缓。 [MASS 暂缓记录](technical-indicator-sixth-expansion-low-level-design-v1.md#6-mass-暂缓记录)
