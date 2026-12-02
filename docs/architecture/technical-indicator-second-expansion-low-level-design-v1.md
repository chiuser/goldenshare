# 技术指标算子库第二批扩充 LLD v1

**2026-12-02 · 四个阶段均已实现并通过独立验收。** 本文细化[第二批扩充方案](technical-indicator-second-expansion-plan-v1.md)，实际取数按所有依赖声明的最大值合并。阶段证据见 §8–11。

## 1. 请求和输出合同

从现有 `TechnicalIndicatorService.calculate` 请求，参数沿用注册表的正整数归一化和现有资源限制。新增四个公开定义的算法版本为 `1.0.0`。按 ATR 的注册方式用 `supported_periods=()`，在 `additional_sources` 声明股票日线不复权和前复权。公开是指库内可直接请求，HTTP 和页面继续使用现有计算清单。每根行情按 `seq` 对齐，输出仅含显式请求的算子和目标日期。 [库入口](../../packages/technical_indicators/src/goldenshare_technical_indicators/service.py) · [定义和输出合同](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/calculation.py)

| 算子 | 参数及默认值 | 输出列（DOUBLE） | 首值和空值 |
| --- | --- | --- | --- |
| `taq` | `period=20` | `middle/upper/lower`，行情价格单位 | 满窗后输出，之前三列为空。平区间三轨相同。 |
| `wr` | `period=14` | `value`，无量纲 | 满窗且区间有宽度才输出。平区间为空。合法行情取值 `−100～0`。 |
| `rsi` | `period=14` | `value`，无量纲 | 前 N 个有效变化形成种子，第 `N+1` 根有值。零分母取 50。 |
| `dmi` | `di_period=14`，`adx_period=14` | `plus_di/minus_di/adx`，无量纲 | `+DI`、`−DI` 第 `N+1` 根有值，ADX 第 `N+M` 根有值。零分母按方案 §3 处理。 |

先验收 `N=1`、合法短历史和自定义周期。缺首根前值、上游种子未齐、平区间 WR 均按各自定义表达。当前代码要求价格字段有限，继续依赖现有入参和数据源校验。股票日线的 `trade_date`、价格与复权因子由现行适配器提供，所有前值来自相同复权序列的上一根实际行情。 [源字段和位置合同](../../packages/technical_indicators/src/goldenshare_technical_indicators/sources/contracts.py) · [行情批校验和复权](../../packages/technical_indicators/src/goldenshare_technical_indicators/sources/session.py)

## 2. 文件和依赖

下表文件相对于 `packages/technical_indicators/src/goldenshare_technical_indicators/calculation/`。新定义由 `indicators/__init__.py` 接入。`SeriesInput` 绑定特定的上游输出列，依赖解析与执行引擎继续按现行规则排顺序、按输入身份复用、按批清理。运行资源和固定步骤由各计算类声明，资源文件变化同步更新 [SQL 资源白名单测试](../../tests/architecture/test_technical_indicator_dependencies.py)。 [注册入口](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/__init__.py) · [依赖解析](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/dependencies.py) · [执行引擎](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/engine.py)

| 阶段 | 文件与职责 | 依赖与兼容 |
| --- | --- | --- |
| 1 | 新增 `indicators/rolling_extrema.py`、`sql/rolling_extrema.sql`。修改 `indicators/kdj.py`，将 `sql/kdj_window.sql` 改为只计算 RSV 的 `sql/kdj_rsv.sql`。 | `window_range(window=N)` 改为依赖内部 `rolling_extrema(period=N)`，仍输出原 `rsv`。公开 `kdj` 和其 K/D/J SQL、参数、预热与版本沿用现状。 |
| 2 | 新增 `indicators/donchian_channel.py` 和 `indicators/williams_r.py`。三轨和 WR 公式使用文件内声明的固定 SQL。 | `taq`、`wr` 都依赖同一定义、同一参数形式的 `rolling_extrema`。WR 额外读取当根收盘价。 |
| 3 | 新增 `indicators/wilder.py`，从 `sql/atr_first.sql`、`sql/atr_segment.sql` 抽出 `sql/wilder_first.sql`、`sql/wilder_segment.sql`。修改 `indicators/atr.py`，新增 `indicators/rsi.py`，其中登记内部涨跌量和公开 RSI。`smoothing.py` 提供 RSI 与 DMI 共用的衰减步数推导，复用现有平滑系数。 | `true_range → wilder_series → atr`。`close_change → 两个 wilder_series → rsi`。KTN 继续依赖 `atr`，其代码与默认预热沿用现状。迁移后旧 ATR 递推 SQL 清零。 |
| 4 | 新增 `indicators/dmi.py`，登记内部方向变动、DI/DX 和公开 DMI。 | `directional_movement → 两个 wilder_series` 与同周期 `atr` 合流得到 `directional_index`。其 `dx` 再通过 `wilder_series` 得到 ADX。公开 DMI 按序号合并三个输出。 |

### 2.1 共同的表生命周期和节点身份

每个内部节点交付当前批的全部新 `seq`，未出值位置也保留行。窗口和相邻行情 SQL 含前置行情计算，但只投影当前新序号。父节点按 `seq` 连接当批依赖，窗口根数、RSV、方向变动和 DX 只在内部流转。临时输出由生产节点持有到当批所有消费者完成，父节点透传依赖表时不取得清理所有权。递推状态和参数表仅存于当次请求。所有价格、内部输出和运行状态继续用现有私有连接和固定 SQL 授权。

同次请求中，KDJ、TAQ、WR 使用相同窗口时只执行一次 `rolling_extrema`。Wilder 按输入生产节点、列名、归一化周期及定义口径判定是否共享。相同周期的 `gain/loss`、`plus_dm/minus_dm`、TR、DX 各自求值。`dmi(di_period=N)`、显式 `atr(period=N)`、`ktn(atr_period=N)` 解析到同一 `atr` 节点和同一 TR 平滑。不同周期的 ATR 各自平滑，同时共用一次 TR。

## 3. 按阶段实现

### 3.1 滚动最高、最低价与 KDJ

对最近 N 根含当前根的框架复用现有 `max(high)`、`min(low)`，同一窗口返回 `seq/highest/lowest/window_rows`。窗口根数按现行输出字段类型投影为 DOUBLE，当前输入限制内整数可精确表示。窗口算子安全地使用已有行。它声明 `preceding_rows=N−1` 和 `warmup_rows=N−1`，得到不足 N 根的真实起点时仍按已有行交付内部输出。

旧 `window_range` 从新结果按当前 `seq` 取最高最低价，并取当根收盘。维持 `HH=LL` 时 RSV=50，其余为 `(C−LL)/(HH−LL)×100`。保留原 SQL 运算顺序以及 K/D 初始值 50、后续递推、分页预热和返回字段。基线上冻结未舍入三列，测试早期不足窗口、跨批平区间、`window=1`、非默认平滑周期及原支持的股票和指数路径。迁移前窗口见 `ce8a921aa` 中的 `kdj_window.sql`。 [KDJ 实现](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/kdj.py) · [滚动窗口 SQL](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/sql/rolling_extrema.sql)

### 3.2 TAQ 与 WR

使用同一 `rolling_extrema`，父节点在 `window_rows=period` 时按方案 §3 合成结果。其他位置保留当前行并返回空值。WR 再判定 `highest=lowest`，此时返回空。结果保持含当根行情，突破比较由调用方使用已知的上一根通道。用同窗口和不同窗口各做一次组合，验证依赖执行次数、目标日期、首值、极值退出窗口和一份行情输入。短历史仍交付目标日期，按公式返回空值。

### 3.3 Wilder 平滑、ATR 迁移与 RSI

内部 `wilder_series` 使用指定 `SeriesInput` 上游和出值列。状态沿用 ATR 的最后位置、种子计数、种子累计和、平滑尾值。保留 ATR 的分段权重表达式、有效值判定、行顺序和安全段长，种子按前 N 个有效值求均值。前导空值保留，且 0 计入种子。本批各输入从首次有效后均逐根出值。N=1 直接透传当前输入值，若原列名不同，通过固定投影映射为 `value`，保留前导空和逐根对齐。通用平滑只保存递推状态，由公开父算子按各自目标声明预热。

ATR 保留公开定义 `atr 1.0.0`、现有价格预热、源范围、结果列与初始化。实现改为消费绑定 `true_range.value` 的 Wilder 结果，保留周期 1 与 TR 同值关系。先比较迁移前后的独立 ATR、KTN 未舍入输出及 393、202 根原默认预热，再接入 RSI。 [现有 ATR](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/atr.py) · [现有 KTN](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/keltner_channel.py)

内部 `close_change` 声明一根前值，按 `lag(close)` 获取同一行情序列的相邻收盘，派生非负两列 `gain/loss`。上一根缺失时两列为空，平盘时两列均为 0。同批将两列各绑定到一个 Wilder 节点，RSI 负责空值、零分母及比例计算。不同输入的同周期状态不共享。

### 3.4 DMI 与 ADX

内部 `directional_movement` 声明一根前值，按 `lag(high/low)` 求上移和下移。与方案 §3 一致，两种变动互斥。同幅、内包线和有效 0 都有确定输出。首根无前值时两列为空。两条 DM 各经同周期 Wilder 平滑。内部 `directional_index` 消费这两列及标准 `atr(period=N)` 的 `value`，用 `seq` 对齐两条 DI 和 DX。任何种子未齐的行继续为空。种子完成后才执行零分母规则。比例保留计算精度，不加任意小数常量代替零分母。

把 `directional_index.dx` 绑定给 M 周期 Wilder。其第 M 个有效 DX 起算 ADX，公开 DMI 只投影 DI 和 ADX 三列。先验收 DI 和 DX，随后验收第二层种子、不同 `N/M` 以及同一请求下 TR、ATR 和两个不等周期的正确复用。

## 4. 历史窗口与精度

### 4.1 前置根数计算

沿用 `HistoryRequirement`。`preceding_rows` 只负责同请求跨批保留原始行情，`warmup_rows` 负责目标段之前多读的根数。串联所需总历史由父算子声明，合并时取所有声明的最大值。现有 KDJ、ATR、KTN 保留自己的规则。 [历史合并](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/history.py) · [现有平滑预热 SQL](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/sql/smoothing_warmup.sql)

| 指标 | 预热规则 | 默认前置根数 / 合计读取，目标 500 根 |
| --- | --- | --- |
| TAQ / WR | 最近 N 根含当前根，`W=N−1`。 | TAQ 19 / 519，WR 13 / 513。 |
| RSI | 先满足 N 次有效变化，再按 §4.2 的样本起点缩放单层 Wilder 衰减时间。 | 270 / 770。 |
| DMI（含 ADX） | 首个 ADX 需要 `N+M−1` 根前置，另按 §4.2 给两层递推留时间。最后与 `atr(period=N)` 现有前置需求取最大值。 | DMI 自身 270，`ATR(14)` 需要 272。有效 272 / 772。 |
| 本批联合 / 再加默认 ATR(20) | 股票同一行情、截止日期和复权下，取各分支实际最大值。 | 本批四项 272 / 772。再加 ATR(20) 为 393 / 893。 |

`ATR(14)` 的 272 由现行 ATR 价格误差预算推导。14 根构造种子，再做 `ceil(ln(0.01/2,000,000)/ln(13/14))=258` 次递推。精度单位和初值差范围沿用首批 ATR 的价格合同。 [首批 LLD 的 ATR 推导](technical-indicator-first-expansion-low-level-design-v1.md)

### 4.2 非默认周期与计算范围

270 是管理员接受的默认样本预算。对周期 `p>1`，设 `β(p)=1−1/p`，`steps(p,k)=ceil(k×ln(13/14)/ln(β(p)))`。当 `p=1` 时 `steps=0`，计算与更早状态无关。当 `p=14` 时直接取 `k`，避免相同对数相除的浮点误差在向上取整时多算一根。公式将 14 周期达到的状态衰减比例换算为该周期需要的递推次数。

- RSI 把默认 270 根拆为 14 根构造种子和 256 次递推。任意周期的请求前置量 `W_RSI(N)=N+steps(N,256)`。
- DMI 默认 270 根包含 `14+14−1=27` 根前置种子，其余 243 次更新。以两层中衰减较慢的周期换算，声明 `W_DMI(N,M)=N+M−1+steps(max(N,M),243)`。依赖的 `atr(period=N)` 保留原预热。周期变化时应分别检查 DI、ADX 的实际误差。比例运算和串联递推会影响结果，此换算用于预算和样本验收。
- 复用现有 Wilder 系数计算及边界处理。先以可判断容量的形式计算需要根数，避免过大周期的整数转换溢出。超出有限预算时沿现有来源起点与输入上限规则。达到已确认的真实起点则从已有行情起算。读取、资源或数据错误按现行合同报告。

### 4.3 分页对照和异常走势

在同价格和复权基准下，同一输入起点的数值用独立逐根参考检验。分页一致性另比较相同交易日的未舍入绝对差和保留两位后的文本，记录整页最大误差、首根误差、显示差异数和可复算的样本。设计复算和验收均用 `format(value, ".2f")` 比较文本，库内仍返回未舍入数值。测试业务页大小与有重叠的相邻截止日期。历史真实起点较短时用该起点作参考。

常规样本以 `0.001` 指标点作为第三位小数的工程验收目标，并复现默认预算下三只股票的两位小数对照结果。若扩充样本的差异只发生在舍入界线上，记录对应原值、实际差值和差异数量。发生明显偏差时先核对价格、起点、近零分母和可用历史，再用有界长参考定位。极端长平盘或近零分母属于公式的已知边界，验收时逐例解释。继续使用已确认的有限预热，在请求中新增全历史读取、状态持久化或特殊走势改值属于另行设计。

定向反例可逐项手算。先持续上涨，让 Wilder 涨跌、方向变动及 ADX 都出值，再接长于测试前置量的零振幅行情。跨入平盘后，完整历史中的 RSI 仍是 100，递推状态仍保留正向信息。只读平盘重新起算时 RSI 为 50，DMI 三项为 0。用该反例验证差异来自截短历史，并验证合乎公式的零分母、合法短历史和有限读取。

## 5. 设计阶段的有界复算

正式 DG 的贵州茅台 `600519.SH`、工商银行 `601398.SH`、寒武纪 `688256.SH` 日线截止 2026-11-20。不复权、前复权各取 1,500 根，从 2020-09-10 开始。每条序列用同一份数据逐根计算长参考，从第 501 根起每隔 50 根构造一个 500 根的分页样本，最后一页从第 1,001 根起算。6 条序列各 11 页，四项输出合计 `6×11×500×4=132,000` 个对照值。相邻页面存在重叠，计数是比较次数。下表是公式复算的实测差值，单位为指标点。

| 窗口前置 | RSI 最大绝对差 | +DI / −DI 取最大 | ADX 最大绝对差 | 保留两位后的差异次数 |
| --- | ---: | ---: | ---: | ---: |
| 170 根 | 0.000186111 | 0.000106439 | 0.001581919 | 36 |
| 200 根 | 0.000027877 | 0.000016621 | 0.000189365 | 7 |
| 270 根 | 0.000000113 | 0.000000067 | 0.000001465 | 0 |

读取范围按指定标的与日期固定，每条真实序列交付 1,500 根行情。不复权登记 1,500 个文件，前复权登记 3,001 个文件。参考和不同窗口共享同一份已验证的输入。本次复算确认预算选择依据，开发后还须通过真实库入口验收窗口、依赖复用、误差和执行开销。

另加入万科 A `000002.SZ`，沿用截止日、复权、参考长度。从第 601 根起每隔 50 根构造一页，共 9 页，给较长的验证窗口留足历史。每组参数按 RSI 自身和 DMI 合并 ATR 后的实际前置量复算。每组共有 `4×2×9×500×4=144,000` 次输出比较。各组保留两位小数均无差异，最大绝对差如下。

| 周期 N / M | RSI 前置 | DMI 前置（含 ATR） | 四项最大绝对差（指标点） |
| --- | ---: | ---: | ---: |
| 6 / 6 | 111 | 111 | 0.0000027374 |
| 14 / 14 | 270 | 272 | 0.0000028366 |
| 14 / 6 | 270 | 272 | 0.0000005268 |
| 6 / 14 | 111 | 262 | 0.0000003690 |
| 24 / 14 | 470 | 474 | 0.0000004665 |
| 14 / 24 | 270 | 461 | 0.0000003863 |
| 24 / 24 | 470 | 474 | 0.0000025172 |

## 6. 每个阶段的预算、测试和放行条件

新增股票日线沿用现有分页输出上限 500 根、配置批默认 8,192 根、输入和文件上限，以及请求目标 8,000 毫秒与清理预留 2,000 毫秒。既有 KDJ 入口按各自现行限额。以下根数为单标的、单频率、单复权且有足够历史时交付的行情。DG 与隔离 PostgreSQL 分别按实际查询、文件、列、读数及 `sql_processed_rows` 记账。耗时按阶段测量，读取数量仅代表交付量。 [运行设置](../../src/foundation/config/settings.py) · [现有执行控制测试](../../tests/app/technical_indicators/test_execution_cancellation.py)

| 阶段 | 正常、对照和中断预算 | 放行证据 |
| --- | --- | --- |
| 1. 滚动高低点与 KDJ | 旧、新 KDJ 单独各读一次原 `R+W_KDJ`。使用相同行情、截止日期和参数冻结基线。取消后同参重试额外读 `C+R+W_KDJ`。 | 独立高低窗口参考。实际 KDJ 按现有首批、续页、短历史、频率、两种复权及股票和指数入口对照三列、日期和版本。原 RSV 算法和误差口径通过。 |
| 2. TAQ 与 WR | 默认两项一起请求交付 `500+19=519` 根。与 KDJ 联合时前置取 `max(19,W_KDJ)`。取消和重试按实际组合另计 `C+R+W`，独立参考资料记实际交付量。 | 验证差一根、满窗、N=1、极值进出、平区间、符号及日期。相同与不同窗口分别检查执行次数。新指标直接请求其他频率和指数按原错误合同返回。 |
| 3. Wilder 平滑、ATR 和 RSI | 旧、新 ATR(20) 各 `893` 根、默认 KTN 各 `702` 根。默认 RSI 单独 `770` 根。分别计算基线和当前开销，取消在种子未满时触发，额外 `C+R+W` 含同参重读。 | 分段和分批一致、周期 1、空值、有效 0、两种显式绑定、同源节点复用。ATR、KTN 的未舍入值、字段及历史对照通过后才开发 RSI。RSI 验收公式及分页误差。 |
| 4. DMI 与 ADX、总验收 | 默认 DMI 或本批联合每次 `772` 根。联合请求 DMI、ATR(14) 和 `ktn(atr_period=14)` 时共用一个 ATR(14) 节点，KTN 按其价格误差预算将前置提高到 `14+273=287` 根，500 根目标共读 `787` 根。再加 ATR(20) 共读 `893` 根。记录两种复权及每个对照的实际数据和取消后 `C+R+W`。 | DM/DI/DX 和 ADX 两步验证，覆盖相等、跳空、反转、低波动、种子跨批、非默认 `N/M`、分页和两种复权。检查请求执行顺序、复用、跨期回归、资源释放和同参重跑。 |

`C` 为取消前实际交付的行情。对照读取、取消前读取与实际重试分别登记，参考输入可在获准窗口内复用。通过现有 `ExecutionControl` 中断后停止新批次，清理输入会话、私有连接、临时表和并发许可。失败保持原始主因。同参重试重新取所需行情和预热，不从失败请求接续内存状态。生产数据只作授权范围内的有界读取，本机隔离测试使用工程目录之外的临时资源。

| 交付检查 | 现有证据入口和新增验收 |
| --- | --- |
| 行情及输出契约 | 先核对真实股票日线和前复权因子的现行读取适配器。历史、空值、分页及 KDJ 原入口复用 [历史与分页测试](../../tests/foundation/technical_indicators/test_history_and_paging.py)、[股票 App 集成](../../tests/app/technical_indicators/test_stock_daily_integration.py) 和 [指数 App 集成](../../tests/app/technical_indicators/test_index_daily_kline_integration.py)。 |
| 数值及复用 | 已有 ATR、KTN 独立参考和同源冻结结果继续保留。新增指标用可手算样本和独立逐根参考，不调用被测平滑实现生成 expected。使用 [依赖和注册测试](../../tests/foundation/technical_indicators/test_registry_dependencies.py) 与 [复用测试](../../tests/foundation/technical_indicators/test_request_reuse_correction.py) 检查节点及输入。 |
| 中断、资源与读取 | 隔离环境覆盖取消、失败清理、重试、实际交付量。核对 SQL 文件清单与现有时间、文件和输入限制。正式 DG 最小链路核验行情和复权边界，隔离 PostgreSQL 用现行运行装配核对输入与原消费者。 |

## 7. 方案和 LLD 对照审计

| 方案要求 | LLD 落点及核对结论 |
| --- | --- |
| TAQ、WR、RSI、DMI 四个公开入口和默认公式 | §1、§3 明确字段、参数、单位、零分母和首值，算法以方案 §3 为准。 |
| 先抽出共用计算，再交付组合指标 | §2、§3、§6 的四阶段次序与方案一致。KDJ 只迁移滚动窗口，ATR 只迁移 Wilder 计算。DMI 直接依赖同周期 ATR。 |
| 保留既有算子契约及原消费者 | §2、§3、§6 列出 KDJ 2.0.0、ATR 1.0.0、KTN 现行支持范围和独立回归。固定窗口及同起点迁移验证未舍入值。 |
| 有限预热与两位显示验收 | §4、§5 落实默认约 270 根，与 ATR(14) 依赖合并后 DMI 为 272 根。正常读数、取消重试和独立对照在 §6 分开计量。 |

使用 CodeGraph `codegraph_explore` 核对注册、依赖、历史要求、执行及现有消费者，再核对 SQL 和测试资源清单。设计复算完成后，仍以各阶段开工时冻结的当前代码、运行契约和相应实施验收作为放行证据。

## 8. 开工审计与阶段一验收

设计提交 `ce8a921aa`。开工核对注册表、请求依赖展开、历史合并、运行 SQL 资源白名单及原消费者，71 项基线通过。KDJ 原窗口与本文所列计算路径一致。

迁移后，现有 RSV 依赖 `rolling_extrema`。小样本逐根核对实际窗口根数、窗口未满、平区间、极值退出、周期 1 及不同切批。取消后临时计算状态释放，同参重试结果一致。原窗口 SQL 已移除。独立回归 136 项通过，覆盖股票和指数日线、周月线、分钟应用路径和隔离 PostgreSQL。

正式 DG 只读分别用贵州茅台前复权和上证综指不复权，截止 2026-10-20、2026-11-20。四次请求各返回 500 根，包含默认 KDJ 与周期 1。旧、新均交付 1,000 根。日期、字段、版本、取数根数及未舍入数值完全一致。迁移后耗时按较早、较晚截止日分别为股票 899.0、1,663.2 毫秒，指数 263.1、580.5 毫秒。

## 9. 阶段二验收

TAQ 和 WR 已注册为股票日线公开算子，两者原样消费滚动高低点。42 项回归通过。同窗 TAQ、WR、KDJ 共用一次高低点计算，不同窗口分别执行，联合请求按最大历史需求读取。满窗、平区间、极值离开、非适用入口和取消后同参重试均通过。

正式 DG 样本为贵州茅台截止 2026-11-20。两种复权的默认联合请求各交付 519 根、返回 500 根。按同行情独立滚动参考对照，TAQ 三轨和 WR 的未舍入值完全一致。两种复权登记文件分别为 519、1,039 个，实际请求耗时 209.8、536.6 毫秒。

## 10. 阶段三验收

从 ATR 抽出 `wilder_series`，旧递推 SQL 已移除。先验收 ATR 与 KTN，再接入收盘涨跌量和 RSI。29 项迁移回归通过。正式 DG 冻结并复算贵州茅台两种复权各三组请求，涵盖默认 ATR，默认 KTN，以及 ATR(1)、ATR(10) 和 KTN 共算。迁移前后六组的日期、字段、版本、输入根数和未舍入值全部一致。默认 ATR 各读 893 根，另外四组各读 702 根。

增加 RSI 后共 66 项定向回归通过。同一个 Wilder 定义按绑定列分别计算涨跌，周期 1、跨批种子、有效零值和取消后重试均通过。长平盘反例的完整参考为 100，截短重算为 50，符合有限预热和零分母定义。

以贵州茅台、寒武纪的两种复权，截止 2026-10-20 和 2026-11-20，正式 DG 八个默认 RSI 请求各读 770 根、返回 500 根。与各自 1,500 根基准对照，最大绝对差约 2.01×10⁻⁸ 指标点，4,000 个两位小数对照值均一致。请求耗时约 210～708 毫秒。

## 11. 阶段四验收

先通过 DI 与 DX 的手算对照，再接入 ADX。17 项定向回归通过，涵盖等幅扩张、内包线、跳空、价格反转、周期 1、不同切批和 ADX 种子前保留 DI。全平且无先前方向时三列为零，持续上涨后进入长平盘的截短差异与设计预期一致。取消发生在 DI 计算之后，验证资源释放和同参重试。

正式 DG 用 §5 的四只股票、两种复权、2026-10-20 和 2026-11-20 两个截止日。默认 TAQ、WR、RSI、DMI 的 16 个联合请求各读 772 根、返回 500 根。RSI 和 DMI 的四列合计 32,000 个对照值在舍入到两位时全部一致，最大未舍入绝对差为 1.45×10⁻⁶ 指标点。两页重合日期的 15,264 个同日对照值在两位小数时全部一致。每次请求 SQL 逻辑行数统计为 35,303，不复权登记 772 个文件，前复权登记 1,545 个文件，耗时约 284～877 毫秒。贵州茅台的 DMI(6/14) 两种复权各读 762 根，最大绝对差 2.60×10⁻⁷ 指标点，两位小数一致。

同标的联合计算 DMI、ATR(14) 和指定 ATR(14) 的 KTN，各读 787 根、执行一次 TR 与四次 Wilder 分段。带宽与 `2×ATR(14)` 的最大绝对差为 1.14×10⁻¹³ 元。加入默认 ATR(20) 后，各读 893 根，TR 保持一次，Wilder 分段增至五次。两类请求每个复权组合均运行一次，实际读取量与设计一致。

使用本机隔离 PostgreSQL 的生产读取装配，四个新算子联合验收两种复权。各交付三根实际行情，跨两个批次，停牌日未进入计算。四个算子的首根空值及末根结果均与独立手算一致。SQL 逻辑行数分别为 145、149。

隔离取消对照在 DI 计算后触发，读取计数确认取消前交付 2 根，同参重试交付 5 根，合计额外 7 根。内部表和运行资源均释放，重试结果与正常请求一致。

总回归 684 项通过，覆盖算子包、应用装配、架构依赖及现有股票日线、股票分钟、指数分钟 HTTP。现有 4 条 Starlette 弃用提示仍可见。另有 3 项包发布检查测试通过。验收覆盖库入口、现有消费者、正式 DG 有界只读和本机隔离 PostgreSQL。
