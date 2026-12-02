# 技术指标算子库第三批扩充 LLD v1

**2026-12-02 · 四个阶段均已实现并通过独立验收。** 本文承接[第三批扩充方案](technical-indicator-third-expansion-plan-v1.md)。CCI、MFI、CR、VR 使用有限窗口。本批复用现有行情入口、典型价和收盘涨跌量，在计算节点内保留跨批需要的派生值。各阶段的实测记录见 §8–11。

## 1. 库入口及输出

四项通过 `TechnicalIndicatorService.calculate` 请求，算法版本均为 `1.0.0`。注册采用现行 ATR 的 `supported_periods=()` 与股票日线不复权、前复权 `additional_sources`。参数复用现行正整数校验。输入使用源适配器交付的标准字段，输出按原行情日期对应当前 `seq`，每项只出一列 `value`。HTTP 和页面按原计算清单调用共享包。 [库入口](../../packages/technical_indicators/src/goldenshare_technical_indicators/service.py) · [注册合同](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/calculation.py) · [运行装配](../../src/app/runtime/technical_indicators/composition.py)

| 算子 | 默认 `period` | 使用字段 | 输出和首值 |
| --- | ---: | --- | --- |
| `cci` | 14 | 最高、最低、收盘，经典型价依赖取得 | `DOUBLE`，无量纲，无固定上下限。窗口未满为 `NULL`，第 N 根起可计算。满窗典型价全相等取 0。 |
| `mfi` | 14 | 典型价、前典型价、成交股数 | `DOUBLE`，无量纲，正常取值 0～100。第 `N+1` 根起具备方向窗口。正负量价合计为零或窗口缺量时为 `NULL`。 |
| `cr` | 20 | 前典型价、当根最高和最低 | `DOUBLE`，无量纲。第 `N+1` 根起具备方向窗口，向下合计为零时为 `NULL`。 |
| `vr` | 26 | 相邻收盘的涨跌量、成交股数 | `DOUBLE`，无量纲。第 `N+1` 根起具备方向窗口，分母为零或窗口缺量时为 `NULL`。全平且有成交量取 100。 |

`N=1` 沿用合法正整数。CCI 满窗为 0。MFI、CR、VR 仍先取上一根行情，按当根分组和零分母规则出值。可用历史短于计算需求时保留返回日期，按窗口成熟程度输出。零成交量是有效值。成交量缺失时上下游使用 `NULL`，保留到该行退出窗口。价格与成交量校验沿用现有读取合同。 [行情交付与复权](../../packages/technical_indicators/src/goldenshare_technical_indicators/sources/session.py) · [价格复权投影](../../packages/technical_indicators/src/goldenshare_technical_indicators/sources/price_adjustment.py)

## 2. 代码分工和依赖

下表路径相对于 `packages/technical_indicators/src/goldenshare_technical_indicators/calculation/`。新定义由 `indicators/__init__.py` 登记，固定 SQL 声明和打包清单按现有规则维护。`SeriesInput` 用于绑定滚动求和的上游输出列，已有依赖展开会按来源节点、列名、参数和定义身份去重。 [注册入口](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/__init__.py) · [依赖解析](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/dependencies.py) · [固定 SQL 清单](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/sql_templates.py)

| 阶段 | 拟改文件与职责 | 已有路径和依赖 |
| --- | --- | --- |
| 1 | `derived_window.py` 管理派生窗口输入和尾部状态。新增 `indicators/cci.py` 与 `sql/cci_window.sql`。 | `typical_price → cci`。现有 KTN 继续用原典型价。CCI 同一窗口内计算均值和平均绝对偏差，MA、BOLL 沿各自现行路径。 |
| 2 | `indicators/adjacent_typical_price.py` 输出当前和前一根典型价。`indicators/rolling_sum.py` 及 `sql/rolling_sum.sql` 求指定列的完整窗口和。`indicators/mfi.py` 登记分组量价和公开 MFI。 | `typical_price → adjacent_typical_price → money_flow → 两个 rolling_sum → mfi`。CCI、KTN 与此链共用典型价。 |
| 3 | `indicators/cr.py` 登记上下幅度和公开 CR。 | `adjacent_typical_price + 当根高低价 → cr_movement → 两个 rolling_sum → cr`。MFI 与 CR 共用同一个相邻典型价节点。 |
| 4 | `indicators/vr.py` 登记成交量分组和公开 VR，完成总回归及清单回填。 | `close_change + 成交量 → volume_by_direction → 三个 rolling_sum → vr`。已有 RSI 和 VR 可共用收盘涨跌量。 |

现有 `typical_price` 以当前行情的高、低、收盘计算。现有 `close_change` 已输出非负的 `gain/loss`，首根缺前收时为空。阶段实现沿用这两个定义、输入和初始化。相同周期的正、负组绑定不同列，各自计算。相同周期与相同绑定再次请求时复用结果。 [典型价](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/keltner_channel.py) · [收盘涨跌量](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/indicators/rsi.py)

## 3. 批间窗口与状态所有权

沿用现有 `CalculationSession`。派生窗口使用节点自己拥有的 `tail` 状态表和 `window_input`、`output` 批表。内部输出按当前批全部新 `seq` 交付，未出值位置也保留行。原始行情保留的前置行和派生序列尾部按各自职责处理。 [批次执行](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/engine.py) · [会话表所有权](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/calculation.py)

1. 每个节点的 `prepare` 建空状态表，字段固定为 `seq/value`，序号为 BIGINT，值为 DOUBLE。读取上游当批输出时，投影指定列为 `value`，与上一批的尾部按序号合成私有输入。每个序号只出现一次。
2. 计算时窗口均按 `seq` 升序，含当前序号。过滤当前批输出边界发生在计算之后。消费者借用当批上游表，保留状态时只复制本节点需要的列和尾部行。
3. 完成当前批输出后，从合成序列保留最后所需根数，覆盖本节点原尾部状态。CCI、滚动求和保留 `N−1` 根，相邻典型价保留 1 根。滚动求和遇到 `NULL` 仍保留序号和空值位置。
4. 批结束释放输入和输出表，状态只留到同一请求下一批。失败、取消和正常结束由现有引擎清理。重试重新取数并计算，状态归该次请求。

`HistoryRequirement.preceding_rows` 用于批间原始行情回看。对于仅消费连续派生输出的新节点，该值为 0，采用上面的节点尾部。VR 由现有 `close_change` 声明一根原始行情前置。独立的历史需求由下述各指标声明，按现有历史合并规则取最大值。 [历史合并](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/history.py) · [原始行情保留](../../packages/technical_indicators/src/goldenshare_technical_indicators/sources/session.py)

## 4. 计算步骤

### 4.1 CCI

CCI 绑定原典型价输出 `value`，保留 `N−1` 根作为跨批尾部，声明同样长度的源预热。SQL 先在合成输入上用相同窗口计算 `count(*)`、`avg(value)`、`min(value)`、`max(value)`。然后以新批中已满窗、典型价存在变化的各行作为计算位置。按区间 `[seq−N+1, seq]` 与同一份输入连接，按目标序号求 `avg(abs(窗口内样本值−当前窗口均值))`。均值和偏差共用窗口边界。

结果按当前批新序号输出。样本不足 N 为 `NULL`。当窗口最小值等于最大值时直接返回 0，随后再处理非平价窗口公式。用等值判断落实平价规则。单独判断平均绝对偏差是否浮点精确等于零会漏掉小数平价。

### 4.2 上一根典型价、滚动求和与 MFI

`adjacent_typical_price` 对当前典型价与一根尾部使用 `lag(value)`。输出 `seq/value/previous`，首根 `previous` 为空，跨批继续使用同一价格口径的前一根。其声明 1 根源预热。

`rolling_sum(period=N)` 绑定一个上游 DOUBLE 输出列。带尾部计算 `sum(value)` 与 `count(value)`，仅当前窗口有 N 个有效值时出和，否则返回 `NULL`。带空值的序列保留每个原始位置。这里的 N 个有效值须出现在**最近 N 根**内，滑过缺失数据的位置后才恢复输出。它声明 `N−1` 根源预热。

`money_flow` 由当前和前典型价、规范化的成交股数生成 `positive_flow/negative_flow`。首根缺前典型价或成交量缺失时两列均为空。前典型价有效且有成交量数据时，涨组或跌组记录 `TP×volume`，另一侧取 0。典型价相等时两侧取 0。MFI 对两列分别滚动求和。任何一侧未满或总和为零时输出 `NULL`，否则按方案计算上涨组比例。父节点声明 N 根源预热，覆盖最早分组量所需的上一根典型价。

### 4.3 CR

`cr_movement` 将相邻典型价结果与当根最高、最低价按 `seq` 连接。首根缺前典型价时上下幅度为空。其余行按 `max(high−previous,0)` 和 `max(previous−low,0)` 输出 `upward/downward`。这两个量可同时为正。分别滚动求和后，若任一分组窗口未齐或向下合计为零，CR 返回 `NULL`。其余位置计算 `100×向上合计/向下合计`。父节点声明 N 根源预热。

### 4.4 VR

`volume_by_direction` 通过现有 `close_change` 按当根成交股数分三组。`gain>0` 计入 `up_volume`，`loss>0` 计入 `down_volume`，两者为 0 时计入 `flat_volume`，未计入的组为 0。缺相邻涨跌信息或缺成交股数时，三列均为空。分别滚动求和后，按 `100×(上涨量+平盘量/2)/(下跌量+平盘量/2)` 求值。任一窗口未齐或分母为零时返回 `NULL`。父节点声明 N 根源预热。

## 5. 历史需求和执行开销

目标为 `R` 根。源返回目标区间和之前的 `W` 根，历史足够时合计 `R+W`。无源错误且达到真实历史起点时，以已知行情计算，窗口未满保持空值。数据读取错误、资源限制和取消沿现有错误合同。请求限额沿运行配置。本节以 500 根目标为对照规模。 [输入和请求限制](../../src/foundation/config/settings.py) · [现有输入校验](../../packages/technical_indicators/src/goldenshare_technical_indicators/sources/session.py)

| 验收组合 | 预热推导 | 返回 500 根时的行情交付量 |
| --- | --- | ---: |
| CCI(14) | 完整典型价窗口需要 13 根 | 513 |
| CCI、MFI(14) | 取 13 与 14 的最大值 | 514 |
| 再加 CR(20) | 取 13、14、20 的最大值 | 520 |
| 再加 VR(26) | 取 13、14、20、26 的最大值 | 526 |
| 第三批四项与默认 KTN | KTN 已有 202 根前置 | 702 |
| 第三批四项与默认 ATR(20) 及 KTN | 取全部依赖的最大值 393 | 893 |

默认四项联合所新增的跨批数值状态最多为 153 行。CCI 留 13 行，相邻典型价留 1 行，MFI 两组各 13 行，CR 两组各 19 行，VR 三组各 25 行。同输入同参数合并可减少节点数。多周期按实际节点分别计量。该数统计节点尾表的记录，批内临时表和源行情单独计量。

### 5.1 CCI 开销依据

CCI 对实际参与计算的每个非平价满窗做 N 次偏差比较。默认联合请求读 526 根，若窗口均非平价，能形成 513 个满窗，偏差比较上限为 `513×14=7,182` 次。运行 SQL 使用按序号范围连接并按目标序号聚合的方式，结果只保留一行一个偏差。开销随所需窗口和序号数增长，执行时间与内存仍按原引擎约束。

本机隔离 DuckDB 单线程、`128MB` 内存设置下，用 `10+((53×seq) mod 97)/17` 作为典型价序列检验上述查询。每组预置 `N−1` 根并测 500 个完整窗口，三次运行取范围。独立用分数运算核对每组的首个、次个和末个窗口。

| 周期 | 输入序号数 | 偏差比较数 | 查询耗时 |
| ---: | ---: | ---: | ---: |
| 14 | 513 | 7,000 | 2.67～3.41 毫秒 |
| 250 | 749 | 125,000 | 4.32～4.84 毫秒 |
| 8,192 | 8,691 | 4,096,000 | 58.88～60.25 毫秒 |

三个样本最大绝对差约 `3.84×10⁻¹³`。此外，14 根相同的 `1.1`、`9.1` 等小数样本中，最小和最大值相等，部分样本的均值与输入值相差一个或多个浮点表示位置。正式实现用窗口极值相等执行平价分支。表中耗时为独立 SQL，不含请求准备、待选行情、复权和回包。实施阶段记录真实入口的耗时、源文件、交付根数、SQL 逻辑行数及取消清理。

## 6. 阶段开发、测试和放行

| 阶段 | 测试与放行证据 | 对照、正常和中断读取 |
| --- | --- | --- |
| 1. 派生窗口与 CCI | 固定 3 周期的独立字面预期。覆盖换批首根、窗口差一根、极值退出、多次换批、周期 1 和小数平价。对照不同批大小、不同价格序列、不同窗口的结果，检查既有 KTN、MA、BOLL 的日期与结果。 | 默认 CCI 正常 513 根。冻结相关既有指标的原输入与输出，按各自请求单独计量。取消后按 `C+R+W` 计算额外量。 |
| 2. MFI 与共享滚动求和 | 先验证相邻典型价与指定列求和。验证首根空、缺量贯穿窗口、零成交、平盘、真实方向和窗口退出时恢复。检查 CCI、MFI、KTN 同次只规划一个典型价节点且每批执行一次。 | 默认 CCI 与 MFI 正常 514 根，合并 KTN 正常 702 根。真实行情和隔离入口分别记录量的单位、源根数、文件数、耗时及 `C+R+W`。 |
| 3. CR | 验证同根上下两侧同时有值、全天位于前一根基准之上、向上幅度为零且向下有效、分母为零与跳空。与 MFI 合算时检查上一根典型价的共享，验证不同分组独立执行。 | 默认前三项合算 520 根。独立参考按同一复权窗口核对，取消重试额外 `C+R+W`。 |
| 4. VR 和总验收 | 验证有量的全平窗口 100、全零量为空、有量但分母为零为空、上涨量为零时的有效数值。对照 RSI 和 VR 共用 `close_change`。做两种复权、首批和续页、不同窗口与取消清理回归。 | 默认四项合算 526 根，加默认 KTN 为 702 根，再加默认 ATR(20) 为 893 根。测试按实际 `C+R+W`、参考读数及迁移基线分开记账。 |

其中 `C` 为取消前实际交付的行情根数。`R+W` 为同参重试的正常交付量。取消后的资源释放和短历史的实际重读量须用隔离用例记录。各阶段实施前完成对应阶段开工核对，结束后用独立公式、执行统计和现有消费者回归核对。进入下一步前先完成当前阶段的验收。

独立手算样本包括 CCI 的典型价 `10/11/12` 得 `100`，MFI 的正负量价 `300/100` 得 `75`，CR 的前典型价 `10` 与高低 `12/9` 得单根比例 `200`，VR 的三组成交量 `300/100/100` 得 `700/3`。日期、空值和精确值明确断言，非整值以独立参考对照。正常窗口按两位小数检查同日重叠页结果，并记录未舍入差。正式 DG 限定标的和日期做有界只读，另用本机隔离 PostgreSQL 核验两种复权和成交量合同。新增公共定义须拒绝指数和股票非日线组合，内部定义须拒绝直接请求。 [分页测试](../../tests/foundation/technical_indicators/test_history_and_paging.py) · [复权测试](../../tests/foundation/technical_indicators/test_price_adjustment.py) · [隔离 PostgreSQL 入口](../../tests/app/technical_indicators/test_stock_daily_prod_recent.py) · [清理测试](../../tests/foundation/technical_indicators/test_errors_and_cleanup.py)

## 7. 方案与 LLD 对照

| 方案要求 | LLD 对照结果 |
| --- | --- |
| CCI、MFI、CR、VR 的范围、默认参数、首值和空值 | §1 与方案 §2、§7 一致，§4 明确每个公式和判定顺序。 |
| 典型价、前典型价、收盘涨跌量与滚动求和复用 | §2、§3 复用原注册、依赖与批次生命周期。§4 声明父节点的总预热和跨批状态。 |
| 精确历史需求和联合读取 | §5 从含当前根的窗口推导 13、14、20、26，联合读取示例与方案一致。 |
| 验收、资源限制和失败处理 | §5.1 给出同窗计算成本与隔离样本，§6 按四阶段规定参考、正常读取、中断和重试。 |

CodeGraph 和源码已核对入口、依赖绑定、历史合并、生命周期及已有消费者，方案阶段的隔离验证已证明跨批保留派生数据可行。设计核对期间，依赖注册、KTN、复权、RSI 和历史分页的 55 项现有回归通过。阶段四验收同步更新了 HTML 算子清单的注册状态、公式、上下游和预热。

## 8. 开工审计与阶段一验收

设计提交 `178ed33a5`。开工重新核对注册与依赖、节点表所有权、原始行和派生尾部的分工、固定 SQL 清单及现有消费者。55 项现有基线通过。

已实现节点私有派生窗口和 CCI，48 项定向回归通过。校验覆盖不同批大小、窗口未满、窗口退出、周期 1、小数等值以及其他频率和指数请求的拒绝。隔离取消发生在尾部更新后，已交付 2 根，同参重试读取 6 根，资源释放且结果与正常请求一致。

正式 DG 只读用贵州茅台截止 2026-11-20。默认 CCI 在不复权和前复权均读 513 根、返回 500 根。对照独立分数公式的最大绝对差约 6.23×10⁻¹² 指标点，两位小数对照全部一致。两种复权分别登记 513、1,027 个文件，耗时 199.7、550.4 毫秒。冻结并复查两种复权下的 KTN、MA、BOLL，取数范围、版本、字段和全部未舍入值逐项一致。

## 9. 阶段二验收

已实现相邻典型价、指定上游列的滚动求和和 MFI。67 项定向回归通过，验证缺量在窗口内保持空值，退出后恢复，零成交保留位置，真实单边下跌的 MFI 为 0。取消时已交付 2 根，同参重试交付 6 根并恢复相同结果。

正式 DG 样本为贵州茅台截止 2026-11-20。两种复权的默认 CCI、MFI 联合请求各读 514 根、返回 500 根，MFI 对照最大绝对差约 2.14×10⁻¹⁴ 指标点，保留两位全部一致。两次请求分别登记 514、1,029 个文件，耗时 328.6、569.8 毫秒。加入 KTN 各读 702 根，典型价和相邻典型价均执行一次，两条不同绑定的求和各执行一次。

另以同一正式行情行核对单位，来源 67,229.4 手，两种复权的库内输入均为约 6,722,940 股。记录单位样本用于证明标准化及复权行为。

## 10. 阶段三验收

已实现 CR 的上下幅度及公开输出。58 项定向回归通过，验证同一根可贡献两个方向、跳空、分母为零时为空、向上为零且向下有效时输出 0。取消时已交付 2 根，同参重试交付 6 根，资源释放且结果一致。

正式 DG 贵州茅台截止 2026-11-20 的前三项联合请求在两种复权各读 520 根、返回 500 根。CR 对照最大绝对差约 3.02×10⁻¹² 指标点，两位小数全部一致。两种复权登记 520、1,041 个文件，耗时 224.8、543.1 毫秒。加入 KTN 各读 702 根，典型价和相邻典型价各执行一次，MFI 与 CR 的四个输入列各自求和。

## 11. 阶段四与总验收

VR 按收盘涨跌量分组成交量，三组分别调用滚动求和。6 项定向测试通过。使用 1、3、6、13 根的批大小核对相同手算结果，覆盖平盘量均分、零成交、缺量及窗口退出后恢复、分母为零、有效 0 和周期 1。阶段四取消前交付 2 根，同参重试交付 6 根，取消释放资源且结果与正常请求一致。另检查四个公开指标均拒绝指数和股票周线，五个新增内部定义均拒绝直接调用。 [VR 定向测试](../../tests/foundation/technical_indicators/test_vr_calculation.py) · [HTML 算子清单](technical-indicator-operator-catalog.html)

正式 DG 贵州茅台截止 2026-11-20，四项默认联合请求两种复权均读 526 根、返回 500 根。独立分数公式另读同样的 526 根核算。四项与独立参考的最大绝对差不超过 6.23×10⁻¹² 指标点，VR 最大绝对差约 5.68×10⁻¹⁴，两位小数全部一致。两种复权登记 526、1,053 个文件，分别耗时 220.5、548.2 毫秒。执行统计各为 28,912 个 SQL 逻辑处理行，包含多步骤对同一批数据的处理。换用 2026-10-20 截止日与该页对照，两种复权各有 477 个重叠交易日，四项未舍入值全部相同。

返回 500 根时，四项加入 KTN 各读 702 根，再加入 RSI(14) 各读 770 根。六项请求中典型价、前典型价和收盘涨跌量各执行一次，七条不同输入列各求和一次。四项与 KTN、ATR(20) 合算各读 893 根。KTN、MA、BOLL 在两种复权下均与开工冻结的日期、字段、版本和未舍入值逐项一致。

隔离 PostgreSQL 使用浦发银行的三根样本及一个全日停牌日，分别通过不复权和前复权入口。两次请求各读取 3 根、返回对应三个交易日。前复权下末根按独立手算为 CCI 约 66.67、MFI 100、CR 与 VR 空值。两种复权均核对了起点空值与成交量参与计算，并确认连接归还。工作区的技术指标内核、应用入口、相关 HTTP、依赖边界和包声明总回归通过 713 项。另用阶段三提交加阶段四的三个代码及测试文件复跑内核、依赖边界和包声明，通过 540 项，排除了工作区并行改动的影响。
