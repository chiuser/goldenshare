# 技术指标算子库第七批扩充 LLD v1

**2026-12-03 · 阶段一 EMV 已通过验收，滚动 ASI 待实施。** 第七批分两阶段交付 EMV(14,9) 和滚动 ASI(26,10)，支持股票日线不复权和前复权。两项按同一份行情与依赖展开计算，输出主线和简单平均伴随线。OBV 暂缓，XSII 保留后续验证。 [第七批方案](technical-indicator-seventh-expansion-plan-v1.md)

## 1. 请求、输入和输出

沿用 `TechnicalIndicatorService.calculate`、`CalculationRequest` 和 `CalculationResult`。两项算法版本为 `1.0.0`，在内置注册表中只对 `stock/day/none` 和 `stock/day/qfq` 公开发现。周期用现有正整数校验，默认参数分别为 `period=14, signal=9` 和 `period=26, signal=10`。每项输出与当前实际交易日对齐的两列可空 `DOUBLE`，先主线 `value`，后伴随线 `signal`。

现有股票日线适配器交付标准化开高低收。前复权价格按现有统一基准计算，EMV 的成交量沿用标准化的股数。EMV 的公式使用两个价格差相乘，量纲为价格单位的平方。ASI 用价格比率乘以价格幅度，量纲为输入价格单位。日期序列使用实际 K 线，休市及无行情的全日停牌按适配器原有合同处理。计算层只读本次需要的行情字段。两项交付属于共享算子包，业务 API 和页面按现有配置消费。 [结果合同](../../packages/technical_indicators/src/goldenshare_technical_indicators/contracts.py) · [股票日线字段合同](../../src/foundation/clients/technical_indicator_stock_daily.py) · [复权和单位归一](../../packages/technical_indicators/src/goldenshare_technical_indicators/sources/session.py)

## 2. 阶段一 EMV

在 `calculation/indicators/emv.py` 增加以下节点及注册定义。固定 SQL 使用既有临时表声明、按批归还及异常清理。

| 节点 | 字段及实现 |
| --- | --- |
| 内部 `emv_midpoint` | 从新行情的 `high`、`low` 算中点，按当前 `seq` 输出一行。使用现有 `series_lag` 的 `SeriesInput` 绑定中点，取相邻上一根的中点。 |
| 内部 `emv_raw` | 按 `seq` 将中点前值和当前 `high`、`low`、`volume` 对齐。公式为 `(中点−前中点)×(high−low)×100000000/NULLIF(volume,0)`。前中点或成交量字段为空时，结果为空。有成交的零价差输出 0。 |
| 内部 `emv_value` | 将单根值绑定到 `rolling_sum(period)`，再传给 `series_sma(period)`。交付均值的依赖结果表，沿现有可读表合同保留自己的字段定义和当前批次，复用原表归属。 |
| 公开 `emv` | 复用 `ValueAndSignalCalculation`。按最近 `signal` 个连续有效主线值生成伴随线。同一主线周期、不同伴随周期共用一次主线。成交量缩放统一为 1 亿股。 |

主线计算链声明前置 `period` 根，双线声明 `period+signal−1` 根。默认需要 22 根，历史可用时主线和伴随线从实际行情起点第 15、23 根开始出值。跨批分别保留一根派生中点、`period−1` 根单根值和 `signal−1` 根主线值，无需专门追加原始行情保留。窗口中的空位保留原位置，等待它滑出完整窗口才恢复结果。伴随周期为 1 时两列逐根相等，包含空值。 [派生序列前值](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/series_lag.py) · [双线组装](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/series_sma.py) · [可读结果表的合同](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/engine.py)

## 3. 阶段二 ASI

在 `calculation/indicators/asi.py` 增加内部 `asi_swing`、滚动主线及公开双线算子。单根计算声明当根 `open`、`high`、`low`、`close`，通过 `HistoryRequirement.preceding_rows=1` 使用内核已有的原始行情保留。在一遍有序窗口中求实际上一根的开盘、最低和收盘，之后按 `seq` 限定本批的新行情范围。现有 `close_lag` 只输出当前与历史收盘价。前开、前低和前收放在同一次窗口扫描中，通过唯一的原始行情前置合并读量。 [已有行情批与前置保留](../../packages/technical_indicators/src/goldenshare_technical_indicators/sources/session.py) · [现有收盘价引用](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/close_lag.py)

设 `O,H,L,C` 为当根开高低收，`O₁,L₁,C₁` 为前一根开盘、最低、收盘。先计算 `A=|H−C₁|`、`B=|L−C₁|`、`G=|H−L₁|`、`D=|C₁−O₁|`，用以下顺序选除数 `R`。

| 条件 | R |
| --- | --- |
| A 严格大于 B 和 G | `A+B/2+D/4` |
| B 严格大于 A 和 G | `B+A/2+D/4` |
| 其余情况，包含并列最大 | `G+D/4` |

计算 `X=(C−C₁)+(C−O)/2+(C₁−O₁)`。单根摆动值为 `16×X/R×max(A,B)`。缺前值或 `R=0` 置空。分支和公式直接使用同一行情序列的已标准化价格，除法前保留未舍入输入。比较使用严格大于，按实际数值进入分支。 [股票 ASI 参考实现](https://github.com/mpquant/MyTT/blob/main/MyTT.py)

例如前一根开盘 9.5 元、最低 9 元、收盘 10 元，当根四价全为 9 元，得到 `A=B=1`、`G=0`、`D=0.5`，走第三段得到 `R=0.125`，单根值为 `−64`。若前一根开盘也为 10 元，`D` 和 `R` 均为零，结果留空。该例保留了单价跳空时出现零除数的边界，零除数规则在主线和伴随线验收中单独覆盖。

内部 `asi_value` 直接交付 `rolling_sum(period)` 的结果，公开 `asi` 复用 `ValueAndSignalCalculation` 计算 `signal`，主线声明 `period` 根前置、双线声明 `period+signal−1` 根。默认 35 根。原始行情保留一根，主线和伴随线将各自的 `period−1` 和 `signal−1` 个派生值留至下一批。从行情有效起点起算，在窗口内有效时，两条线最早第 27、36 根出值。

## 4. 分阶段验收及读取预算

| 阶段 | 开发和放行标准 | 读取预算 |
| --- | --- | --- |
| 1. EMV | 注册中点、单根值、主线和双线。手算数值核对涨跌方向及量单位，覆盖零成交、缺量、有成交的零价差、周期为 1、短历史和每批一根。来源反例在打开行情前拒绝。记录同周期不同伴随线共享主线，核对实际股票日线的两个重叠分页。 | 贵州茅台 2026-10-20、2026-11-20 两个截止日，不复权和前复权各请求两页。每次返回 500 根、交付 522 根，合计 2,088 根。独立参考另读 2,088 根。 |
| 2. ASI 与总验收 | 注册单根摆动值、滚动主线和伴随线。验证三种分支、并列最大、极小除数、零除数、正常平价、两种复权及短历史。验证 EMV、ASI 同次请求只交付一份行情。隔离 PostgreSQL、取消重试、股票日线应用和既有算子回归通过后，回填算子清单。 | 沿用上述四个请求，查两项时每次返回 500 根、交付 `500+max(22,35)=535` 根，共 2,140 根。独立参考另读 2,140 根。 |

阶段一测试落在 `tests/foundation/technical_indicators/test_emv_calculation.py`，阶段二落在 `test_asi_calculation.py`。反例覆盖直接请求内部节点、无效周期、指数、股票非日线及后复权。若历史到达有效起点但长度不足，保留日期和对应指标空值。若可用历史未取足且触及现有资源限制，沿用内核的错误及清理处理。

隔离 PostgreSQL 复用已有股票日线、交易日历和复权因子夹具。停牌日前实际有两根日线，停牌日之后再有一根，返回日期仍是这三根。原始价格开 20、最高 25、最低 19、收盘 20，成交量每根 100 手，复权因子依次为 1、1、2。用 `EMV(1,2)`、`ASI(1,2)` 合查，不复权的最后一根两项主线及伴随线均为 0。前复权的最后一根 EMV 主线为 660,000、伴随线为 330,000，ASI 主线为 `4800/31`、伴随线为 `2400/31`。逐根比较输出、缺前值造成的空位及连接归还。 [隔离 PostgreSQL 夹具](../../tests/app/technical_indicators/test_stock_daily_prod_recent.py)

取消用例在首批交付两根后触发。阶段一 `EMV(1,2)` 请求返回 3 根，预热 2 根，取消加同参重试共交付 7 根。阶段二把 `ASI(2,2)` 与该 EMV 合查，预热取最大值 3 根，取消加重试共交付 8 根。重试结果与正常请求逐项一致，并核对派生尾部、原始行情保留、读连接和临时资源释放。按原有默认预算工作 6 秒、预留 2 秒清理，文件上限每请求 10,000 个。读取、定位、复权因子、SQL 逻辑处理及耗时分开记录。分页验收对齐日期、空值和两位小数显示，并记录最大未舍入差。 [默认资源配置](../../src/foundation/config/settings.py) · [执行与清理控制](../../packages/technical_indicators/src/goldenshare_technical_indicators/execution_control.py)

## 5. 设计复核与证据

- EMV 核对了成交量从手到股的转换、现有 `series_lag` 只保留指定派生列的行为，以及 `rolling_sum` 要求窗口内每一根有效的条件。使用方案手算例独立复核单根为 20。按窗口长度复算 EMV 前置 22 根、ASI 前置 35 根，合查取 35 根。
- ASI 对照使用 `stk_factor_pro` 单股日期范围和显式字段。贵州茅台、寒武纪各返回 84 根，日期从 2024-05-06 至 2024-08-30。每种复权及股票各有 58 个 ASI、49 个伴随线可核对，四组共 428 个结果。最大误差小于 0.000005。用相同单根 SI 从区间起点累计并在首个共同日期对齐后，后续仍偏离，和 26 根滚动求和的结果可区分。 [Tushare 股票技术面因子字段](https://tushare.pro/document/2?doc_id=328) · [现有数据集登记](../../src/foundation/datasets/definitions/market_equity.py)
- 前复权分别由样本原价、复权因子及返回的前复权价格反推出基准 8.6463、1.4912，使用未舍入的开高低收复算。直接使用接口展示的五位小数价格时，茅台 2024-06-28 的 B 与 G 由相等变成 B 略大，改变了单根分支，主线最大偏差约 31.34。恢复未舍入输入后，四个样本结果组均回到五位小数的舍入误差范围。算子实现用自身行情适配器交付的同一复权序列，避免中间展示舍入进入公式。

CodeGraph 和源码核对了派生前值、求和、均值、行情前置保留及结果表归属。覆盖这些复用路径、复权、资源清理和依赖边界的 93 项现有测试通过。以上是公式、输入及现有依赖的设计证据。两阶段实现、真实分页显示、资源计量和新增算子的回归结果按 §4 独立验收。

## 6. 开工与阶段一独立审计

开工前用 CodeGraph `codegraph_explore` 核对内置注册表、派生前值、滚动求和、双线组装、行情保留和算子服务。沿实际调用复核共享算子包与应用装配、公开发现及股票日线来源。引擎允许返回当前批次依赖的可读表，仍要求该节点声明 SQL 包、表角色与固定 SQL。只转交依赖结果的节点使用空声明，表由创建它的节点释放。开工回归 196 项通过。

- 阶段一通过。正式注册四个 EMV 节点，公开入口限定股票日线两种复权。手算例验证 20、负值、零价差、零成交和缺量，且一根一批、两根一批和整批一致。分别验证第 15、23 根首值、历史不足和达到资源上限的行为。两个伴随周期在每批共用一个主线。首次取消交付 2 根，重试交付 5 根，结果与正常请求逐项相等，取消资源已释放。阶段一含依赖边界回归共 203 项通过。
- 贵州茅台两个截止日、两种复权均返回 500 根，每次交付及定位 522 根，四次各合计 2,088 根。独立公式参考另取 2,088 根，4,000 个结果最大未舍入差为 `2.91×10⁻¹¹`，两位小数一致。每种复权重叠 477 个交易日，合计 1,908 个跨页结果逐值相等，空值位置一致。
- 每次 SQL 逻辑处理 11,987 行。不复权计量 522 个行情文件，约 259–318 毫秒。前复权另计 523 个复权因子文件，含 2026-12-02 的复权基准 8.6469，约 568–826 毫秒。文件数按读取上下文记账，SQL 逻辑处理行数含多步计算。
