# 技术指标算子库第二批扩充方案 v1

**2026-12-02 · 阶段一和二已通过独立验收。** 本批交付 TAQ、WR、RSI、DMI（含 ADX），先验收依赖，再验收组合指标。管理员已确认采用有限预热，按两位小数的展示效果验证分页一致性，并以约 270 根作为默认递推指标的起始预算。代码分工、样本依据和阶段放行见[本期 LLD](technical-indicator-second-expansion-low-level-design-v1.md)。首批的实现和验收见[首批实施 LLD](technical-indicator-first-expansion-low-level-design-v1.md)。

## 1. 目标与交付范围

让调用方能用同一份股票行情计算价格区间、收盘涨跌力度、趋势方向和强度。两处复用是本批验收目标。TAQ、WR、KDJ 共用滚动最高价和最低价。ATR、RSI、DMI 共用 Wilder 平滑实现，KTN 继续通过 ATR 使用它。已上线的 KDJ、ATR、KTN 以迁移前结果和现行契约为验收基准。

新增算子从 `TechnicalIndicatorService.calculate` 请求，首期覆盖股票日线不复权和前复权。内部算子仅供依赖使用。KDJ 迁移覆盖其当前已支持的股票和指数日、周、月、分钟组合。变更范围为共享算子包、相关回归及本文档组，现有页面、HTTP 请求与回包、数据源选择、存储和部署沿用现行安排。ADXR、CCI、MFI 留待各自需求和公式选型。 [库入口](../../packages/technical_indicators/src/goldenshare_technical_indicators/service.py) · [应用装配](../../src/app/runtime/technical_indicators/composition.py)

## 2. 复用现有取数和计算顺序

| 能力 | 当前代码与本批做法 |
| --- | --- |
| 滚动最高价、最低价 | KDJ 原 `window_range` 在同一个窗口算最高、最低价，最后只保留 RSV。把窗口计算移到一个内部算子，同批交付最高、最低价和实际窗口根数。起点使用已有行计算窗口，TAQ、WR 自己判断窗口是否完整。KDJ 继续使用已有行计算 RSV，平区间取 50，`K=D=50` 起算，保留原预热和版本。迁移后窗口 SQL 只保留一处。 [KDJ 定义](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/kdj.py) · [滚动窗口 SQL](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/sql/rolling_extrema.sql) |
| Wilder 平滑 | ATR 已实现按有效输入计数，前 N 个有效值取均值，满窗后递推。复用 ATR 的分段、种子和尾状态计算，将输入绑定到指定的上游输出列。按现有 `SeriesInput` 及依赖解析实现绑定。有效的 0 计入种子，首根没有前值和上游尚未出值用空值表示。ATR 改由同一内部算子计算，保留周期 1、原公式和预热，KTN 沿原依赖消费其结果。 [ATR 实现](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/atr.py) · [依赖解析](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/dependencies.py) |
| 同次合并取数和计算 | 继续用注册表展开依赖、按顺序执行和按节点身份复用。相同标的、频率、复权、输入、窗口或周期及起算口径才共用一个计算节点。DMI 的 TR 分支直接消费同周期的标准 ATR，DM 和 DX 分别绑定自己的 Wilder 输入。父算子声明从行情开始的完整前置需求，现有历史合并再取各分支最大值。 [历史声明与合并](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/history.py) · [首批联合验收](technical-indicator-first-expansion-low-level-design-v1.md) |

CodeGraph 和源码抽查覆盖了注册、依赖、KDJ 窗口、TR、ATR、应用装配和现有消费者。股票、指数 K 线消费者依赖既有 KDJ 字段和版本。新算子按现有库入口注册，已有调用方继续按当前清单请求指标。 [股票日线消费者](../../src/biz/services/wealth/market/stock_detail/stock_daily_kline_calculations.py) · [指数 K 线消费者](../../src/biz/services/wealth/market/index_detail/index_kline_calculations.py)

## 3. 逐项公式选型

式中 `H/L/C` 分别为当根最高、最低和收盘价，`前` 指同一复权序列的上一根实际行情。`HH/LL` 是含当前根的最近 N 根最高与最低价。`Wilder_N(x)` 从前 N 个有效值的均值起算，此后为 `前值+(x−前值)/N`。Tushare 股票技术面因子（专业版）用于参数和样本对照。对照先固定相同输入、起点和小数精度，再解释公式造成的差异。 [本地源说明](../sources/tushare/股票数据/特色数据/0328_股票技术面因子(专业版).md)

| 指标 | 公式与默认周期 | 输出、首值与边界 |
| --- | --- | --- |
| `taq` 唐奇安通道 | `upper=HH`、`lower=LL`、`middle=(HH+LL)/2`。默认 `period=20`，采用图表通道的含当前根口径。突破判断使用上一根通道作为已知边界。 [唐奇安通道公式](https://www.tradingview.com/support/solutions/43000502253-donchian-channels-dc/) | `middle/upper/lower`，单位沿用行情价格。满 N 根出值，平区间三轨相等。 |
| `wr` 威廉指标 | `−100×(HH−C)/(HH−LL)`。默认 `period=14`、值域 `−100～0`，收盘在最高点为 0，在最低点为 −100。Tushare 的 10、6 周期可分别用两次参数请求对照。 [Williams %R 公式](https://ta-lib.org/functions/willr.html) · [Tushare 字段](https://tushare.pro/document/2?doc_id=328) | `value`，无量纲。满 N 根且区间有宽度才出值。`HH=LL` 时返回空，因为位置无法计算，且 0 已表示收盘在有宽度区间的最高点。 |
| `rsi` 相对强弱指标 | 收盘差 `Δ=C−前C`。令 `G=Wilder_N(max(Δ,0))`，`L=Wilder_N(max(−Δ,0))`，`RSI=100×G/(G+L)`。默认 `period=14`。选均值作种子，使首个结果同时纳入 N 次变动。选 Wilder 递推，使旧变动的权重逐步衰减。 [RSI 公式](https://ta-lib.org/functions/rsi.html) | `value`，无量纲，范围 `0～100`。完整种子前为空。`G=L=0` 取 50，单边上涨取 100，单边下跌取 0。已经有涨跌状态时，随后静止的行情仍按递推计算。 |
| `dmi` 动向指标 | `U=H−前H`，`D=前L−L`。`U>D` 且 `U>0` 时 `+DM=U`，否则为 0。`D>U` 且 `D>0` 时 `−DM=D`，否则为 0。令 `±DI=100×Wilder_N(±DM)/ATR_N`，`DX=100×abs(+DI−−DI)/(+DI+−DI)`，`ADX=Wilder_M(DX)`。默认 `di_period=14`、`adx_period=14`。TR 和 DM 采用同样的均值种子及 Wilder 递推，便于共享 ATR 并统一分母口径。 [ADX 公式与参数参考](https://ta-lib.org/functions/adx.html) | `plus_di/minus_di/adx`，无量纲，范围 `0～100`。首值见 §4。同幅对称扩张时两条 DM 均为 0。种子完成后，`ATR_N=0` 时两条 DI 取 0，`+DI+−DI=0` 时 DX 取 0，最终由 DX 递推出 ADX。 |

TAQ 和 WR 同窗口共享高低点。相同 N 的 DMI、独立 ATR 和 KTN 可以共用 `ATR_N`。上涨量与下跌量、两条 DM 和 DX 即使周期相同，也必须分别平滑。按方案选定的是自有实现的公式和起算规则，第三方指标仅用于核对公式及确定差异来源。

## 4. 预热、取数和执行成本

按截止日期往回定位要交付的 `R` 根 K 线，再向前取得预热 `W`。按时间正序计算，只交付目标段结果。到达已确认的真实源起点时，按已有历史和各指标的首值规则出值。读取失败仍沿现有错误合同处理。有限窗口的 `W` 可直接推导，递推的首值和截短误差分别验收。

| 指标 | 历史需求与依据 |
| --- | --- |
| TAQ、WR | 含当前根的 N 根窗口需要 `W=N−1` 根。默认 TAQ(20) 需 19 根，WR(14) 需 13 根。现有默认 `R=500` 且历史足够时，单独请求分别交付 519 和 513 根行情，两项同次请求交付 519 根。 |
| RSI | 第 2 根才有第一个收盘变化，从起点第 `N+1` 根首次出值。默认 14 周期采用 270 根前置，返回 500 根时交付 770 根行情。 |
| DMI、ADX | 第 2 根才有有效 TR 和 DM。第 `N+1` 根首次有 DI 和 DX，第 `N+M` 根首次有 ADX。默认 14/14 的自身预算为 270 根。它依赖现有 ATR(14)，该依赖需要 272 根，实际前置量取 272 根，返回 500 根时交付 772 根行情。 |
| KDJ、ATR、KTN | 迁移保持各自原预热。跨批只保留各窗口需要的前置行情、单根前值和递推尾状态。联合请求以最大前置需求合并，先计算业务量 `R+W`，再从运行统计分别读取文件数、SQL 行数和耗时。 [现有配置](../../src/foundation/config/settings.py) · [现有服务计量](../../packages/technical_indicators/src/goldenshare_technical_indicators/service.py) |

递推状态的同一初值误差每步乘 `1−1/N`。RSI 和 DX 都把两条平滑量再相除，分母很小时，分量的误差变小并不能保证指标读数同步接近。例子是上涨之后连续平盘。完整历史计算时上涨量逐步缩小，下降量始终为 0，按公式 RSI 仍为 100。从平盘中截短并重新起算时，两者都是 0，RSI 为 50。这个差异可能持续到整段平盘结束，统一多读固定根数不能保证任意走势都收敛。

同时计算本批四项的默认请求取 272 根前置。若同时请求默认 ATR(20)，最大前置量为 393 根，返回 500 根时交付 893 根行情。非默认周期按样本复算采用的 Wilder 衰减比例换算，并复核 DI、ADX 两层链路，推导与实测见[本期 LLD](technical-indicator-second-expansion-low-level-design-v1.md)。

用独立逐根参考值比较同日数据，覆盖正常波动、长期窄幅、平盘、真实起点和分页重叠区间，重点记录目标段第一根和最差差值。正常请求记录 `R+W` 及实际运行统计，取消后重试的额外交付量为取消前实际根数 `C` 加一次 `R+W`。独立参考和迁移前后对照额外开销按各次实际读取单独记录。

计算继续使用现有输入和资源限制。取消和失败沿用当前请求清理，释放批表、状态和连接。对同一截止日期和参数的重试从选定起点重新执行。验收使用隔离环境做中断注入和重试，正式行情仅做限定标的、日期和前置窗口内的只读检查。

## 5. 开发顺序与阶段验收

| 阶段 | 实施与放行条件 |
| --- | --- |
| 1. 滚动高低点与 KDJ 迁移 | 先独立验证同窗的高、低和窗口根数，再接入 KDJ。对照迁移前后的未舍入三列、日期、版本、起点、平盘、首批和续页。用股票和指数现有消费者回归确认契约。 |
| 2. TAQ 与 WR | 用独立参考核对含当前根、窗口差一根、恰好满窗、极值离开窗口、WR 平区间和三轨关系。联合请求覆盖 KDJ 与两项新算子，验证同窗口只执行一次、不同窗口各自计算、行情只按最大需要交付。 |
| 3. Wilder 平滑与 RSI | 先验收通用平滑的缺首值、种子跨批、周期 1 和输入绑定，再迁 ATR。对照 ATR、KTN 迁移前后的字段、历史和未舍入结果。最后接 RSI，验收上涨、下跌、全平、由上涨或下跌转平、短历史与续页预热。 |
| 4. DMI 与 ADX、总验收 | 先验收 DM、两条 DI 和 DX，再验证 ADX 的第二层种子和递推。检查跳空、外包线同幅、内包线、平盘及近零分母。联合请求验证 TR、同周期 ATR 和已绑定的各平滑节点。完成股票日线两种复权有界验收、原消费者回归、资源对账和取消重试。 |

每阶段进入开发前，LLD 分别锁定改动与影响路径、读数预算、正反用例和放行标准。先固定对应的现行基线。阶段结束用独立公式、改动前结果和实际执行统计对账，核对通过后再进入下一阶段。

## 6. 验收交付

四个库内算子可按各自参数调用，KDJ、ATR、KTN 的原请求、结果及适用范围通过回归。同参数的复用按实际节点执行次数验证，行情读取按实际返回根数、预热根数和物理来源统计对账。HTML 算子清单逐项登记名称、公式、单位、首值、上下游和预热窗口。当前以方案条目跟踪拟议算子，实施验收后再更新注册状态。 [HTML 算子清单](technical-indicator-operator-catalog.html#backlog)

## 7. 已确认的分页一致性目标

RSI、DMI 和 ADX 采用 **有限预热，以长历史参考验证**。显示保留两位小数时，同一交易日尽量一致。验收同时记录未舍入最大绝对差和保留两位后的差异次数。代表样本的原始误差以 0.001 指标点为工程目标。跨过舍入边界时单独核对差异。长期平盘等极端走势因起算点不同而出现的差异，按实际发生条件记录。固定窗口 TAQ、WR 满窗后按同一价格口径计算，分页结果应一致。

约 270 根是默认参数的样本预算。首次复算使用三只股票的两种复权。补充范围增加至四只股票，并校验了不同默认周期及混合周期。两轮有界复算中，采用各参数对应的预热量后，样本保留两位均与长历史参考一致。实施阶段按同一标准验证实际库入口、短历史、长平盘和分页。 [复算与验收细节](technical-indicator-second-expansion-low-level-design-v1.md)
