# 技术指标算子库第五批扩充方案 v1

**2026-12-02 · 两阶段均已验收。** 第五批交付 PSY 心理线和 BRAR 人气意愿指标，支持股票日线不复权和前复权。PSY 同时提供主线和 6 期简单平均伴随线，BRAR 同时提供 AR、BR。DPO 暂缓，保留在候选清单。 [第五批扩充 LLD](technical-indicator-fifth-expansion-low-level-design-v1.md) · [算子清单](technical-indicator-operator-catalog.html#backlog) · [第四批实施记录](technical-indicator-fourth-expansion-low-level-design-v1.md)

## 1. 目标和范围

PSY 回答「最近一段交易日有多少比例收涨」。BRAR 回答「在开盘价或前收盘价的上下两侧，近期哪一侧的价格幅度更大」。两项合算使用同一批股票日线，通过现有算子服务请求，沿用行情读取、复权、排序、依赖展开和资源清理。本批交付范围为共享算子包、回归测试及算子清单。

每根对应一条已有的有效日 K 线。前收取同一复权序列的上一根实际收盘价，窗口包含当前根。休市和全日停牌按现有行情合同判断，未产生有效 K 线的日期不占窗口。前复权沿用行情适配器的统一处理，本批计算使用已交付的开高低收。 [股票日线字段与复权配置](../../src/foundation/clients/technical_indicator_stock_daily.py) · [复权计算](../../packages/technical_indicators/src/goldenshare_technical_indicators/sources/price_adjustment.py)

## 2. 公式、初值和输出

### PSY 心理线

1. 比较当根收盘价和上一根收盘价。收涨记 1，收跌和平盘记 0，缺上一根行情时该位置为空。
2. 取最近 N 个位置，窗口均有值时输出 `100×上涨次数/N`。默认 N=12，取值 0～100。例如最近 12 根有 8 根收涨，PSY 为约 66.67。平盘仍占窗口的一个位置。
3. 同时输出伴随线，即最近 M 个有效且连续的 PSY 主线值的简单平均。默认 M=6。主线从第 N+1 根具备完整历史，伴随线从第 N+M 根具备完整历史。各线独立按成熟程度出值，M=1 时伴随线等于主线。

主线和伴随线均以百分数尺度返回。近期上涨多、少及其变化可直接从主线和均线观察。默认周期参考股票技术面因子（专业版）的周期字段，按这里定义的完整窗口和空值进行独立验收。 [Tushare 的 PSY 和 PSYMA 字段](https://tushare.pro/document/2?doc_id=328) · [PSY 候选记录](technical-indicator-operator-catalog.html#psy)

### BRAR 人气意愿指标

N 默认为 26。下表中的求和均覆盖最近 N 根，每个方向在自己的完整窗口内求和。

| 输出 | 每根向上、向下幅度 | 公式和首值 |
| --- | --- | --- |
| AR | 以开盘为基准。向上为 `最高−开盘`，向下为 `开盘−最低`。 | `100×向上幅度和/向下幅度和`。第 N 根起具备完整窗口。 |
| BR | 以同一复权序列的前收为基准。向上为 `max(最高−前收,0)`，向下为 `max(前收−最低,0)`。首根缺前收时两个幅度均为空。 | `100×向上幅度和/向下幅度和`。第 N+1 根起具备完整窗口。 |

两线均为无量纲比率，以 100 表示两侧幅度合计相等。任一线的窗口未满或向下合计为零，该线为空，另一条仍按自己的条件计算。向上合计为零且向下合计有效时输出 0。跳空行情按 BR 的两个方向分别取非负幅度。周期和公式参考现有候选记录，零分母沿用第三批 CR 的输出规则。 [BRAR 样本与公式](technical-indicator-operator-catalog.html#brar) · [第三批确认的空值规则](technical-indicator-third-expansion-plan-v1.md#7-已确认的输出边界)

## 3. 复用路径和影响面

| 指标 | 新增与复用 |
| --- | --- |
| PSY | 复用 RSI、VR 使用的 `close_change`。从上涨量生成逐根 1、0 或空值，经现有 `rolling_sum` 得到上涨次数并除以 N。再用第四批的 `series_sma` 和双线组装交付伴随线。 |
| BRAR | 复用第四批的 `close_lag(1)`，用它交付的前收和当根开高低生成四列幅度。四列分别绑定现有 `rolling_sum`，AR 和 BR 各自计算分母和首值。 |

CodeGraph 与源码已核对原始行情批次、收盘涨跌量、历史收盘价、滚动求和及派生序列平均。两项使用同一行情入口。PSY 与 RSI、VR 合算时复用同一个收盘涨跌量节点，BRAR 与一期 ROC 或 MTM 合算时复用同一个历史收盘价引用。共用求和实现的不同输入列仍分别计算。注册、输出收集及临时表归属沿用现有包内路径。 [收盘涨跌量](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/rsi.py) · [历史收盘价引用](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/close_lag.py) · [滚动求和](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/rolling_sum.py) · [派生均值](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/series_sma.py)

## 4. 预热与读取预算

先按截止日选出业务返回的 R 根，从第一根目标行情再向前取 W 根。PSY 和 BR 的每个位置要有上一根行情，AR 的窗口直接读取当根开高低。PSY 伴随线需在第一根目标前多算 M−1 个主线值。联合查询取各链路需求的最大值。历史达到有效起点但不足时，按实际可读日线计算，各线空值位置保留业务返回日期。 [现有历史合并](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/history.py)

| 默认请求 | 前置根数 W | 返回 500 根且历史充足时的交付根数 |
| --- | --- | ---: |
| PSY 主线和伴随线 | 主线 `12`，伴随线 `12+6−1=17` | 517 |
| BRAR 的 AR 和 BR | AR `26−1=25`，BR `26` | 526 |
| PSY 和 BRAR 合算 | `max(17,26)=26` | 526 |

默认联合请求的跨批派生数据最多 116 行。PSY 的上涨标记留 11 行，伴随线留 5 行，BRAR 四个幅度窗口各留 25 行。这个数字按节点保留的尾部计量。已有两个前收相关节点各需一根原始行情，联合时原始行情保留量取最大值，为一根。继续执行现有资源配置。实际文件数、定位行数、SQL 逻辑行数和耗时在实施验收时分别记录。 [派生窗口的保留方式](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/derived_window.py) · [运行配置](../../src/foundation/config/settings.py)

正常历史充足时读 `R+W` 根。取消或异常按原执行路径释放读连接和本次请求的临时表，同参重试重新选取。若取消前已交付 C 根，取消与重试合计交付量为 `C+R+W`，定位和复权因子读取单列。

阶段一使用贵州茅台 2026-11-20 截止的两种复权各一次 500 根 PSY 请求，共交付 `2×517=1,034` 根，独立参考另计同样根数。总验收沿用第四批的有界范围，使用同一股票的 2026-10-20 和 2026-11-20 两个截止日、不复权和前复权各一次 500 根联合请求，共交付 `4×526=2,104` 根。独立参考用同四段标准化行情再各读一次，另计 2,104 根。共享节点计数及取消重试另用隔离小样本。 [第四批有界样本及计量](technical-indicator-fourth-expansion-low-level-design-v1.md#11-阶段三独立审计)

## 5. 两个开发阶段及验收条件

| 阶段 | 开发内容 | 放行条件 |
| --- | --- | --- |
| 1. PSY | 复用收盘涨跌量，生成上涨标记、滚动比例和伴随线。 | 核对平盘计入分母、首个可算位置、全平为 0、全涨为 100、伴随周期为 1、跨批和短历史。和 RSI、VR 合算时检查同一涨跌量只执行一次。两种行情口径分别核对默认 500 根返回对应 517 根交付，验证取消和同参重试。 |
| 2. BRAR 及总验收 | 复用前收与滚动求和，计算四个幅度及两条比率。完成两项合算验收并回填算子清单。 | 核对 AR 和 BR 的不同首值、跳空、单边为零及两条线各自空值的情况。和一期 ROC、MTM 合算时核对历史收盘价共享，并验证四个滚动窗口的输入各自正确。验证取数 526 根、数据清理及既有算子回归。 |

两阶段均用独立手算或分数计算作为参考，测试批大小为 1 和窗口跨批。总验收在相同源行情与复权基准下，对不复权和前复权各自的重叠页核对日期、空值、未舍入差与两位小数显示，半分附近的差异单独按参考核查。另用本机隔离 PostgreSQL 核对实际行情适配器、停牌与前收。公开发现范围限定股票日线两种行情口径，内部节点可作依赖。反例覆盖直接请求内部节点、无效周期、其他频率和不支持的复权。 [现有注册和来源验收](../../tests/foundation/technical_indicators/test_registry_dependencies.py) · [隔离 PostgreSQL 入口](../../tests/app/technical_indicators/test_stock_daily_prod_recent.py)

## 6. 独立手算样本

| K 线 | 开盘 | 最高 | 最低 | 收盘 |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 10 | 12 | 8 | 10 |
| 2 | 11 | 13 | 10 | 12 |
| 3 | 12 | 13 | 11 | 12 |
| 4 | 12 | 12 | 9 | 10 |
| 5 | 9 | 12 | 9 | 10 |

- PSY(3,2) 在第 4 根的上涨标记为 1、0、0，主线为 `100/3`。第 5 根的主线为 0，伴随线为 `50/3`。
- BRAR(2) 在第 2 根已能算 AR，向上合计为 4，向下合计为 3，结果为 `400/3`。此时 BR 缺窗口内的首根前收。第 3 根 AR 的上下合计为 3 和 2，结果 150。BR 的上下合计为 4 和 1，结果 400。
- BRAR(1) 在第 2 根 AR 为 200，BR 分母零而为空。在第 5 根 AR 分母零而为空，BR 为 200。第 4 根两条线上方幅度为零且分母有值，两条都返回 0。

注册定义、计算步骤和验收用例见 LLD。两个阶段的真实行情、跨批与资源验收均已通过。 [阶段一独立审计](technical-indicator-fifth-expansion-low-level-design-v1.md#7-阶段一独立审计) · [阶段二独立审计及总回归](technical-indicator-fifth-expansion-low-level-design-v1.md#8-阶段二独立审计及总回归)
