# 技术指标算子库第七批扩充方案 v1

**2026-12-03 · 两阶段已通过验收。** 第七批先交付 EMV 简易波动指标，再交付滚动 ASI 振动升降指标。首版支持股票日线不复权和前复权。XSII 薛斯通道 II 保留为后续公式验证项，OBV 能量潮暂缓。 [第七批 LLD 与验收](technical-indicator-seventh-expansion-low-level-design-v1.md#7-阶段二独立审计与总回归) · [算子清单](technical-indicator-operator-catalog.html#backlog) · [第六批读取与分页验收](technical-indicator-sixth-expansion-low-level-design-v1.md#72-真实分页和读量)

## 1. 交付目标和顺序

| 指标 | 用途 | 当前安排 |
| --- | --- | --- |
| EMV | 结合高低价中点的移动、日内价差和成交量，观察价格上移或下移时的量价关系。 | 阶段一。默认周期、成交量缩放和零成交规则已确认。 |
| ASI | 利用今天和上一根 K 线的开高低收关系，衡量近期价格摆动。 | 阶段二。单根公式、26 根滚动和及 10 根伴随线已用有界样本核对。 |
| XSII | 形成短周期和长周期两对上下轨。 | 后续验证四条轨的公式、日期和预热，再决定开发时机。 |
| OBV | 把收涨日的成交量加上、收跌日的成交量减去，观察累计变化。 | 暂缓。已有累计初值或有明确需求时再评估。 |

计算继续走现有行情适配器、算子注册、依赖展开、按批执行与结果收集。每个位置对应一根实际股票日线，前复权使用同一来源的复权基准，无实际行情的休市、全日停牌按现有合同处理。同次请求共享一份行情，按所有算子的历史需求选取。如果组合包含从历史起点起算的指标，该请求的读取范围也会扩大到起点。第七批优先交付能把在线读取成本控制在有限窗口内的指标。 [历史需求合并](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/history.py) · [第六批 MASS 暂缓记录](technical-indicator-sixth-expansion-low-level-design-v1.md#6-mass-暂缓记录)

## 2. EMV 简易波动指标

设 `P=(最高+最低)/2`，`R=最高−最低`，`V` 为现有行情输入标准化后的成交股数。单根 `EMV = (P−上一根 P) × R × 100,000,000 / V`。用完整的 14 个单根值求简单平均，输出主线 `value`，再用最近 9 个连续有效主线值求简单平均，输出 `signal`。默认周期参考 Tushare 股票技术面因子，成交量缩放参考 TradingView 的公式。选型单独验收。 [Tushare 默认周期](https://tushare.pro/document/2?doc_id=328) · [TradingView EMV 公式](https://www.tradingview.com/support/solutions/43000502256-ease-of-movement-eom/) · [行情输入单位](../../packages/technical_indicators/src/goldenshare_technical_indicators/sources/session.py)

缺前一根中点、无成交量、成交量为 0 时，单根结果为空。有正成交量且高低价相等时，单根结果为 0。空值占用窗口中的原位置，只有完整有效的窗口才出值。有前值、上一根中点为 10 元、当前中点为 11 元、日内价差为 4 元、成交量为 2,000 万股时，单根值为 20。窗口为 1 时结果等于对应输入值。

| 步骤 | 计算与复用 |
| --- | --- |
| 1. 中点和前值 | 由当根最高、最低得到中点。复用 TRIX 新增的 `series_lag` 按上一根实际行情取前值，跨批保留 1 根中点。 |
| 2. 单根值和主线 | 用中点变化、当根价差、成交量计算单根值。复用完整窗口求和及 `series_sma` 形成主线。 |
| 3. 双线输出 | 复用 `ValueAndSignalCalculation` 接入主线的简单平均。不同伴随周期的请求可以共用同一主线。 |

主线首次计算需要 14 个单根值，最早的单根值还需一根前置行情，因此主线前置 14 根。伴随线再加 8 根，默认合计预热 **22 根**。从有效行情起点起算且窗口内成交量均有效时，主线第 15 根出值，伴随线第 23 根出值。 [派生序列前值](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/series_lag.py) · [完整滚动求和](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/rolling_sum.py) · [派生均值与双线组装](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/series_sma.py)

## 3. ASI 振动升降指标

采用 `ASI = SUM(SI,26)`，伴随线是最近 10 个有效 ASI 的简单平均。单根摆动值采用可由当根和上一根 OHLC 计算的股票版本。该版本使用当前最高与上一根最低的距离参与分段，分支和系数见 LLD。缺前值或除数为零时，单根为空，两个输出各自等待完整有效的窗口。切分批次时使用行情批的已有前置保留，一次取齐前开、前低和前收。 [股票 ASI 参考实现](https://github.com/mpquant/MyTT/blob/main/MyTT.py) · [Tushare 双线字段](https://tushare.pro/document/2?doc_id=328) · [详细公式](technical-indicator-seventh-expansion-low-level-design-v1.md#3-阶段二-asi)

以 Tushare 股票技术面因子（专业版）2024-05-06 至 2024-08-30 的贵州茅台、寒武纪各 84 根为对照。两种复权合计 428 个主线和伴随线结果，复算最大差小于 0.000005。前复权使用从复权因子及返回价格反推出的样本基准，按未舍入价格复算。同一段的起点累计对照在进入共同区间后仍持续偏离，支持采用滚动和。复权输入及分支应沿用标准化价格，最终显示时再舍入。 [样本与误差说明](technical-indicator-seventh-expansion-low-level-design-v1.md#5-设计复核与证据)

26 根主线复用 `rolling_sum`，10 根伴随线使用 `series_sma`。单根需要一根前值，两线默认前置 `1+(26−1)+(10−1)=35` 根。

## 4. XSII 薛斯通道 II

先用有界股票日线窗口复算四条轨。Tushare 字段表提供了最高、最低、收盘输入和 `N=102、M=7` 两个参数。候选要验证短、长两对通道各自的中心、带宽、输出顺序、首值和日期，并核对当前轨道只使用截至该根的行情。 [Tushare 四轨字段](https://tushare.pro/document/2?doc_id=328)

如果长轨采用按行情变化调整权重的动态移动平均，初值差每根乘以 `1−当根权重`，小权重连续出现会让误差衰减很慢，与固定周期 EMA 的预热不同。用平价、低波动和较长参考窗口复算，确认权重接近零或遇到边界时的处理，再决定是否有可接受的前置长度。已确认的定长均值优先复用现有共享节点，动态移动平均单独核对与现有 EMA 的适用范围。若四轨无法完整解释或在线读量无法收敛到可接受范围，保留候选。 [通达信动态移动平均定义](https://help.tdx.com.cn/gspt/docs/markdown/redword/functionlist.html) · [共享移动平均](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/moving_average.py)

## 5. OBV 能量潮

已有 `volume_by_direction` 可提供上涨量和下跌量，两者相减得到当根带方向的成交量。累计计算的起点影响整段线的绝对值。例如同一天短页累计为 20 万股，而长页在进入这段前已经累计了 60 万股，长页该点为 80 万股，随后两页仍会相差这 60 万股。首值可选从零或首根成交量起算，选定后所有分页须共用。 [现有涨跌成交量分组](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/vr.py) · [TA-Lib OBV 定义](https://ta-lib.org/functions/obv.html)

经典累计 OBV 暂缓，保留在候选清单。重新评估时，从累计初值的可取得性、跨页一致性和在线读量入手。

## 6. 开发顺序及验收

| 顺序 | 工作 | 验收和读取预算 |
| --- | --- | --- |
| 1. EMV | 按中点、单根值、两条线的顺序接入。 | 手算、零成交、有成交的零价差、短历史、每批一根及两个分页通过。历史足够时返回 500 根，每次交付 `500+22=522` 根。在贵州茅台 2026-10-20 和 2026-11-20 两个截止日、不复权和前复权各跑两页，共交付 2,088 根。独立参考另读 2,088 根。 |
| 2. ASI 与总验收 | 落实单根摆动值、滚动和及伴随线，验证两项合算。 | 单根分支、除数为零、前复权及短历史通过。联合请求在历史足够时每次交付 `500+max(22,35)=535` 根，两个截止日和两种复权四次交付 2,140 根，独立参考另读 2,140 根。 |

正式验收同时记录同日空值、未舍入差和两位小数显示。复用股票日线隔离测试验证复权、停牌和连接归还。历史充足时正常交付 `业务根数+预热` 根，若取消前交付 `C` 根，取消与同参重试合计为 `C+业务根数+预热`，定位和复权因子读取分别计量。继续使用现有资源限制。每项按确认的范围写 LLD，独立验收后更新 HTML 算子清单。 [已有股票日线隔离验收](../../tests/app/technical_indicators/test_stock_daily_prod_recent.py) · [运行资源配置](../../src/foundation/config/settings.py)

## 7. 确认记录

2026-12-03 确认 EMV(14,9)、按 1 亿股缩放、零成交留空及有成交的零价差输出 0。ASI 采用已通过样本复算的 26 根滚动和及 10 期伴随线。OBV 暂缓，XSII 保留后续验证。
