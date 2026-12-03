# 技术指标算子库第八批扩充 LLD v1

**2026-12-03 · 详细设计，待开工。** 按方案依次接入连涨连跌、新高新低、XSII。计数从本次业务页起算，返回确定值或下限。XSII 长轨按已确认的 750 根预热计算。 [第八批方案](technical-indicator-eighth-expansion-plan-v1.md)

## 1. 请求、字段和业务页首

注册在 `calculation/indicators/__init__.py`，复用 `STOCK_DAILY_SOURCES`。三个公开算子版本均为 `1.0.0`，仅 `stock/day/none`、`stock/day/qfq` 才允许计算。首版采用固定公式，公开参数为空。以现有 `CalculationRequest` 选择页大小或日期范围。输出沿用每根实际行情一行和 `DOUBLE` 字段。新算子在库的公开发现和通用计算入口可见。应用固定请求仍由现有配置构造。 [内置注册表](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/__init__.py) · [现有股票 K 线请求](../../src/biz/services/wealth/market/stock_detail/stock_daily_kline_calculations.py) · [通用指标工具](../../lake_console/hermes/indicator_tools.py)

| 公开 ID | 输出字段顺序 | 空值与单位 |
| --- | --- | --- |
| `streak` | `updays`、`downdays`、`updays_exact`、`downdays_exact` | 首根四项为空，后续非空。计数为根数整数。标记为 `1` 表示确定值，`0` 表示下限。 |
| `extreme_days` | `topdays`、`lowdays`、`topdays_exact`、`lowdays_exact` | 业务页各行非空。计数为根数整数，标记与 `streak` 同义。 |
| `xsii` | `td1`、`td2`、`td3`、`td4` | 价格单位。短轨完整 5 根前为空。20 根均值为零时长轨该行为空。 |

**传递已选中的业务页首。** 当前 `PriceInputSession._check_positions`、`OutputCollector` 都以 `PriceReadSelection.preceding_rows+1` 得到业务页首，`PriceBatch` 当前仅提供本批的新序号和跨批保留行数。在内部 `sources/contracts.py` 的 `PriceBatch` 增加必填整数 `target_first_seq`。由 `sources/session.py` 创建每个批次时填入实际选中范围的同一值。测试中直接构造 `PriceBatch` 的位置同步填写实际测试边界。算子从批次读取这一值，现有服务入口、公开请求、适配器协议和输出裁剪继续沿用。 `CalculationEngine.consume` 及 `OutputCollector` 继续要求每个节点对本批新序号交付一行。对页前无统计结果的行交付对应类型的空值，结果收集只校验写入目标页的业务值。 [原始行情批合同](../../packages/technical_indicators/src/goldenshare_technical_indicators/sources/contracts.py) · [结果收集](../../packages/technical_indicators/src/goldenshare_technical_indicators/output/collector.py)

同一证券、周期、复权和参数按现有依赖合并一次读取。计数使用 `max(target_first_seq, new_first_seq)` 至 `new_last_seq` 的行，XSII 长轨使用自己的起点。批次中为其他算子保留的重复原始行情不进入两个计数的状态。上市或数据可用起点较近时使用实际选中的目标页。计数的确定与下限只根据本页已经看到的比较来区分。空目标页沿用服务原有处理。

## 2. 阶段一共有页首信息与连涨连跌

在 `calculation/indicators/streak.py` 新增 `streak`。读字段 `close`，`HistoryRequirement` 的原始跨批窗口和读入预热均为 0。现有 `close_change` 会要求一根源行情预热，且会为预热行输出方向。直接挂该节点会增加单算读量，并允许利用页外前收，故沿用同一相邻收盘比较规则，使用页内数据取前收。共享 `close_change` 及 RSI、PSY、VR 原合同继续生效。 [现有收盘涨跌算子](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/rsi.py) · [九转批次状态用法](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/nine_turn.py)

1. `prepare` 建一行请求内状态，字段为上根业务收盘价、最近一次已判定为非上涨的序号、最近一次已判定为非下跌的序号。首批三项为空。
2. 固定 SQL 在本批目标行中取上一根收盘，批首优先使用状态中的上一根业务收盘。价格大于、小于或等于前收分别标记涨、跌或平，整页首根方向为空。用有序窗口计算两个最近停止位置，并承接状态中的位置。只在已经有前收时记录停止位置。
3. 当前上涨时，`updays=当前序号−最近非上涨序号`；若停止位置不存在，用业务页首作相减基准，同时 `updays_exact=0`。下跌镜像处理。相反方向及平盘给 0 和精确标记 1。页首给四个空值。处理完有目标行的一批才更新这三个状态值。

手算收盘价 `10,11,12,12,13,12,11`。连涨值 `空,1,2,0,1,0,0`，相应精确标记 `空,0,0,1,1,1,1`。连跌值 `空,0,0,0,0,1,2`，相应标记 `空,1,1,1,1,1,1`。停牌期间没有实际行情时，复牌仍与上一根实际收盘比较。页内同一行由价格来源交付一次。

## 3. 阶段二新高新低

在 `calculation/indicators/extreme_days.py` 新增 `extreme_days`。只读 `high, low`，原始跨批窗口和读入预热均为 0。已有 `rolling_extrema` 交付窗口最高、最低和行数。这里要找的是距离当前最近、会截断统计的那一根的位置，采用一条有界 SQL 同时得到两个位置。 [现有滚动高低点](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/rolling_extrema.py)

1. 保留本请求已进入业务页的 `seq,high,low`，每根插入一次，跨批复用。将本批目标行同页内较早的行比较。用带条件的 `MAX(前序号)` 分别找 `前最高价≥当根最高价` 和 `前最低价≤当根最低价` 的最近位置。限定 `前序号<当根序号`，计算只使用截至当前根的数据。
2. 找到位置时用 `当前序号−停止序号`，精确标记为 1。未找到时用 `当前序号−target_first_seq+1`，标记为 0。在统计中包含当前根，因同价停止的那一根排除在外。
3. 业务页极限为 500 根。每对较早与较晚的行最多用同一次连接比较两种价格，共 `T(T−1)/2` 对候选，`T=500` 时为 124,750 对。页间各自计算。跨批状态仅为页内已交付的高低价。

手算最高价 `12,9,10,11,11`，最低价 `5,8,7,6,6`。两组计数都是 `1,1,2,3,1`，精确标记都是 `0,1,1,1,1`。另测最高与最低停止于不同位置，确保两组独立。

## 4. 阶段三 XSII

在 `calculation/indicators/xsii.py` 逐层注册。输入为标准化后的 `high,low,close`。在四轨结果计算完成之前保持价格计算精度。 [已验证四轨公式与首值](technical-indicator-seventh-expansion-plan-v1.md#4-xsii-薛斯通道-ii)

| 节点 | 实现和依赖 | 行情及状态 |
| --- | --- | --- |
| `xsii_weighted_price`，内部 | `P=(2×C+H+L)/4`。 | 当前新行情。 |
| 短轨中心 | 对 `P` 复用 `rolling_sum(5)` 和 `series_sma(5)`。 | 4 根前置派生值，跨批由现有滚动求和保留。 |
| `xsii_dma`，内部 | 复用 `window_mean(20)` 的收盘均值 `S`。在其有效的区间用 `a=ABS(P−S)/S`，由 `a×C+(1−a)×上根中值` 得到中值。 | 读入预热 750 根。20 根均值节点已有 19 根原始跨批窗口。派生节点只另保留上根递推状态。 |
| `xsii`，公开 | 对短轨中心乘 `1.02,0.98`。对长轨中值乘 `1.07,0.93`。依次输出 `td1` 至 `td4`。 | 同次请求共用一份行情。两对轨独立处理各自的可用性。 |

长轨有效计算起点为 `max(1,target_first_seq−750)`。在起点和之后不足完整 20 根的行，以当前收盘作为中值。第 20 根开始用动态权重。即使其他算子读取了更早的行情，仍屏蔽长轨起点前的输出，并在起点后的前 19 根忽略共享 20 根均值。短轨只用最近 5 根。若 `a=0`，延续上根中值。若 `S=0`，权重无法计算，该行长轨为空并保留上一有效中值，供恢复到有效均值后继续计算。沿用现有的非有限结果校验。

计算 SQL 固定。先物化本批需要递推的 `seq,C,a`，按 `seq+1` 连接上一行。以本请求状态为前一值携带到下一批。使用有序的递归 SQL 单步应用公式。已有 EMA 的分段幂次公式依赖固定权重，此处使用当根权重。数值递推及保存均在本次 DuckDB 连接内完成。状态只保留最后序号和中值。本批结果通过新序号拼回，预热之前的行对应空值。释放沿用已有批次与状态清理。 [共享收盘均值](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/moving_average.py) · [固定权重 EMA 实现](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/sql/ema_segment.sql)

手算前 19 根四价均为 100，第 20 根四价均为 120。第 20 根 `S=101`，`a=19/101`，长轨中值为 `100+380/101`，短轨中心为 104。将第 20 根换成收盘 120、最高 120、最低 44，得到 `P=S=101`，权重为 0，中值保持 100。在第 4、5、19、20 根和切批前后都检查数组位置。独立公式参考不调用待测 SQL。

## 5. 资源、失败与阶段验收

沿用现行 500 根股票日线输出上限，工作预算 6 秒、清理预留 2 秒、每请求源文件上限 10,000 个和现有内存配置。以下读量均按实际交付的逻辑股票日线计量。定位、复权因子文件、文件字节、递推步数和 SQL 多次读取分开记录。单线程已有 DuckDB 对 1,250 根人工序列的递归 SQL 形状验证约 103 毫秒，需用正式实现另测端到端开销。 [默认配置](../../src/foundation/config/settings.py) · [请求范围限制](../../packages/technical_indicators/src/goldenshare_technical_indicators/configuration/settings.py)

|阶段|用例和范围|放行条件|
| --- | --- | --- |
| 1 | 新增 `test_streak_calculation.py`。覆盖手算、停牌、合查读入的页外行情、一根一批、整页一批、日期范围、按根数选取、单根页和支持范围反例。用贵州茅台 2026-10-20、2026-11-20 两个截止日，两种复权各请求 500 根。以标准化收盘另做逐根参考。 | 计数单算每次交付 500 根，四次共 2,000 根，参考另读至多 2,000 根。一页缺历史时标记正确。隔离例合查已有预热指标时计数同页逐值相等。独立核对修改后的内部批次调用方和既有算子回归。 |
| 2 | 新增 `test_extreme_days_calculation.py`。覆盖双向不同阻断、同价、全程新高或新低、短页、各类切批和 500 根的最坏比较范围。沿用阶段一的四个真实查询合算两项，以标准化收盘和高低价逐根向前寻找停止位置。 | 每次仍交付 500 根，四次共 2,000 根，参考另读至多 2,000 根。跨页的确定值一致，下限与确定值关系正确。两个计数仍只使用业务页内行情。 |
| 3 | 新增 `test_xsii_calculation.py`。按手算校验、短历史、权重零、两种复权、切批及两个计数合查验收。补一个 `MA(752)` 合查，实际多取一根时 XSII 仍按 750 根起算。隔离 PostgreSQL 用真实表合同和停牌样本验证复权、计数与连接归还。 | 单算 XSII 与三项同页合查逐值相同。历史不足从可用起点算；未到起点又取不够时沿用错误合同。日线内核、应用接口和打包回归通过。之后回填算子清单和各阶段验收记录。 |

阶段三真实 DG 核验用工商银行 2024-01-31、2024-02-29 两个截止日，每个截止日验证不复权、前复权各一页。三项合查四次，历史充足时共交付 5,000 根。另取相同投影 5,000 根用独立公式重算，并在两页的共同交易日核对两位小数、空值和基准。复现原 Tushare 对照时，仅使用既有四只股票、共 4,897 根的显式日期范围及字段。750 根样本应全部显示一致，500 根短预热复算作为反例，应能观察到工行前复权上轨的跨页差异。与原基准不同的前复权环境按各自同口径对照，不直接比较两处绝对值。 [原四股样本明细](technical-indicator-seventh-expansion-plan-v1.md#4-xsii-薛斯通道-ii)

隔离 PostgreSQL 复用已有三根业务行情与一日全日停牌夹具。三根不复权收盘为 20、20、20，前复权为 10、10、20。前复权连涨应为 `空,0,1`，其精确标记为 `空,1,1`。前复权新高计数为 `1,1,3`，精确标记为 `0,1,0`。第三根的长轨分别为 `20×1.07`、`20×0.93`，两条短轨为空。核验实际返回的三天及连接归还。 [股票日线隔离夹具](../../tests/app/technical_indicators/test_stock_daily_prod_recent.py)

每阶段验证取消与同参重试。阶段一和二的隔离例返回 3 根、批次 2 根，第一次交付 2 根后取消，重试 3 根，共 5 根。阶段三用 26 根短历史和 3 根目标、每批 2 根，在首个目标进入状态后取消，交付 24 根。重试读取 26 根，两次共 50 根。首次执行的结果整体丢弃，释放行情连接、临时表、递推状态与监控，从现有源重新执行完整请求，重试结果与正常请求逐字段相同。真实分页、取消及重试各自记录耗时和读量。未通过约定一致性时保留影响日期及值，依方案提交讨论。 [执行与清理控制](../../packages/technical_indicators/src/goldenshare_technical_indicators/execution_control.py)

## 6. 设计复核

CodeGraph 核对了行情批、算子引擎、服务和结果收集。源码补查了 `PriceReadSelection` 生成业务页首的规则、所有直接构造 `PriceBatch` 的位置、共享均值与源能力发现，以及股票 K 线应用和通用工具的入口。历史合并仍取各节点前置需求的最大值。新增页首位置仅由已验证的读取结果传递。内部临时数据在同一请求释放，源适配器和对外合同沿用现行入口。

| 方案要求 | LLD 对应实现与验收 |
| --- | --- |
| 两组计数零预热，确定值和下限 | §1 传递业务页首，§2、§3 仅在目标页计算，§5 按单算、联合、切批及跨页分别对照。 |
| XSII 四轨公式、固定预热 750 根 | §4 声明固定起点、共享均值、状态和启动分支，§5 复现工行跨页反例并验证历史不足。 |
| 请求共享读取且可安全重试 | §1 使用同一输入，§5 核对每阶段读量、资源归还、重试和总回归。 |

现有股票日线来源、依赖展开、引擎、EMV、ASI 及共享包依赖边界的 65 项基线测试通过。数值原型与既有回归用于评估设计，新增算子按 §5 开发验收。
