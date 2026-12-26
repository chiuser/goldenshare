# 财势探查｜主要ETF（国家队）净申赎监测方案 v1

**2026-12-26，管理员确认桌面版申赎明细与下方双栏分析验收通过，本轮已收尾。** [交付范围 §13](#etf-flow-analysis-plan) · [验收结论 §20.7](./major-etf-monitor-net-subscription-low-level-design-v1.md#etf-flow-layout-acceptance)。

**2026-12-26，管理员确认成本估算三种状态验收通过，已收尾。** [产品范围 §11.1](#etf-cost-status-plan) · [验收结论 §18.9](./major-etf-monitor-net-subscription-low-level-design-v1.md#etf-cost-status-acceptance)。

**2026-12-26，管理员确认最近一年单日复盘及盘后 16 只 ETF 分钟异动联动通过阶段三验收，已收尾。** [产品范围 §12](#etf-day-review-plan) · [复盘验收 §19.8](./major-etf-monitor-net-subscription-low-level-design-v1.md#etf-review-acceptance) · [分钟验收 §14.6](./major-etf-minute-volume-low-level-design-v1.md#etf-minute-review-acceptance)。

**2026-12-20，管理员确认桌面版主要 ETF 放量成本估算验收通过，本轮已收尾。** 交付范围见 [§11](#etf-cost-plan)，本机验证见 [LLD §18.5](./major-etf-monitor-net-subscription-low-level-design-v1.md#etf-cost-check)，验收结论见 [LLD §18.6](./major-etf-monitor-net-subscription-low-level-design-v1.md#etf-cost-acceptance)。

**2026-12-17，指数历史趋势、资金集中程度和选定区间排行已完成开发与本机验证，待管理员验收。** 范围见 [§10](#etf-index-windows-plan)，核对结果见 [LLD §17.5](./major-etf-monitor-net-subscription-low-level-design-v1.md#etf-index-windows-check)。此前验收记录按原交付范围保留。

**2026-12-16，管理员确认桌面版组合规模、单只 ETF 趋势、申赎表和指数汇总验收通过。** 本轮已收尾，交付范围见 [§9](#etf-detail-plan)，[本机验证](./major-etf-monitor-net-subscription-low-level-design-v1.md#etf-detail-check)和[验收结论](./major-etf-monitor-net-subscription-low-level-design-v1.md#etf-detail-acceptance)见配套 LLD。

**2026-12-15，管理员确认桌面时间滑块验收通过，滑块需求收尾。** 交付范围见 [§8](#major-etf-time-slider-plan)，[本机验证](./major-etf-monitor-net-subscription-low-level-design-v1.md#major-etf-time-slider-check)与[验收结论](./major-etf-monitor-net-subscription-low-level-design-v1.md#major-etf-time-slider-acceptance)见配套 LLD。下文保留各阶段原验收记录。

**2026-12-08，需求已完成验收并收尾。** 本机桌面页和 API 已验收，ETF 份额规模自动日更、周六接续和正式 DG 每日自动筛查均已验收通过。 [第 3 阶段验收记录](./major-etf-monitor-net-subscription-low-level-design-v1.md#major-etf-net-subscription-page-acceptance) · [每日筛查开发审计](./major-etf-monitor-net-subscription-low-level-design-v1.md#major-etf-share-unit-screening-audit) · [正式自动筛查验收](./major-etf-monitor-net-subscription-low-level-design-v1.md#major-etf-share-unit-screening-formal-acceptance)

**2026-12-12，管理员确认四档桌面版整体验收通过，本轮需求收尾。** 数值、交互和数据边界见 [§7](#major-etf-net-subscription-cumulative-plan)，接口对账和桌面验证见 [LLD §14.7](./major-etf-monitor-net-subscription-low-level-design-v1.md#major-etf-four-ranges-phase-1-audit) 与 [§14.9](./major-etf-monitor-net-subscription-low-level-design-v1.md#major-etf-four-ranges-phase-2-audit)，验收结论见 [§14.10](./major-etf-monitor-net-subscription-low-level-design-v1.md#major-etf-four-ranges-phase-3-acceptance)。§1–6 保留首版已验收口径。

## 1. 目标和范围

在「财势探查 → ETF 动态」桌面页的主要ETF（国家队）监测区，补充固定 14 只 ETF 的净申赎方向和规模。用户可以同时看场内成交的活跃度、每天的净申赎总额、近 5 个交易日累计值，以及哪些 ETF 在净申购或净赎回。金额按份额变化及单位净值估算。指标描述这组 ETF 的整体份额变化，无法识别申赎人的身份或国家队持仓。

沿用[已验收的有序名单](./major-etf-monitor-implementation-design-v1.md#31-固定标的和表格顺序)。顺序为 `510300.SH`、`510310.SH`、`510330.SH`、`159919.SZ`、`510050.SH`、`510500.SH`、`512500.SH`、`512100.SH`、`159845.SZ`、`560010.SH`、`159629.SZ`、`159915.SZ`、`159977.SZ`、`588000.SH`。代码带交易所后缀，金额按这 14 只计算，名称从 DG ETF 基础信息读取。名单、顺序和分母在所有区间及数据状态下固定。

本期只读 DG 本机正式数据，运行时不连接 Prod 或 Tushare，不写入 DG，不变更 DG 资产、日更和历史补录。上方全市场 ETF 趋势与排行榜保持现有接口和交互。本版覆盖桌面。

## 2. 已通过评审的 Figma

[1 个月默认稿](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2320-166) · [3 个月稿](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2320-437) · [单只净值缺失示例](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2320-575) · [可交互原型](https://www.figma.com/proto/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?page-id=2320%3A165&node-id=2320-166&starting-point-node-id=2320%3A166&scaling=scale-down)

| 位置 | 展示与交互 |
| --- | --- |
| 左侧 | 原合计成交额折线在上，「净申购额（估算）」柱状图在下。默认 1 个月，共用 1 个月／3 个月切换。两图各用本身的数据日和纵轴。正值红柱在零线上方，负值绿柱在下方。 |
| 净申赎摘要 | 显示最新份额数据日、当日金额、近 5 个交易日累计、净申购／净赎回／持平只数及金额覆盖。在图区底部标明估算方式和份额变化覆盖。悬停历史日期显示该日金额、金额覆盖及申赎只数，摘要仍以最新份额数据日为准。 |
| 右侧 | 沿用原表头、细分隔线和行序，末列增补「净申购额（估算，亿元）」。表头固定，表体滚动可看到全部 14 只。表头上方分别显示「行情日」和「份额数据日」。切换区间和悬停不会改变表格的日期、内容或滚动位置。 |

## 3. DG 数据与日期

| 来源 | 用途 |
| --- | --- |
| DG Raw 的 ETF 份额规模（`etf_share_size`） | 读取 `trade_date`、`ts_code`、`total_share`、`nav`，计算份额差和净申购额。复用已发布的 Raw 文件及历史数据。 [接入方案](../../../../lake_console/docs/design/dagster-etf-share-size-raw-onboarding-plan-v1.md) · [Raw 接入 LLD 和历史终验](../../../../lake_console/docs/design/dagster-etf-share-size-raw-low-level-design-v1.md#正式补录与独立终验结果) |
| DG ETF 日线（`etf_daily`）、同日引用的 ETF 基础信息（`etf_basic`） | 沿用现有链路产生价格、涨跌幅、成交额和名称。 [原行情数据口径](./major-etf-monitor-implementation-design-v1.md#32-数据来源和窗口) |
| DG 沪深 A 股交易日历（`silver_trade_calendar`） | 用 SSE 日历确定净申购图的开市日和每个交易日的前一交易日，沪深 ETF 共用。 |
| DG ETF 复权因子（`silver_etf_adj_factor`） | 仅供每日筛查和人工复核辅助。按实际可用日期看前后相邻开市日，不要求和份额同日变化。页面查询继续使用前四项数据。 |

**行情日**取北京时间今天及以前的最新正式 ETF 日线分区，表格只在该日有监测名单内的行情时显示日期。**份额数据日**取北京时间今天及以前 ETF 份额规模的最新正式交易日分区，与其当天覆盖只数无关。两类日期可相同，也可任一领先。Figma 样本的行情日是 2026-12-01，份额数据日是 2026-11-30。新一天份额尚未发布时继续展示最近已发布日，行情出现新交易日无需等待份额更新。

1 个月和 3 个月是以各自数据日为终点的自然月闭区间，目标月天数不足时取月末。成交额沿用已发布日线分区序列。净申购图按区间内每个 DG 开市日等距排列，休市不占位置，有开市日缺数则留空。近 5 个交易日始终取截至最新份额数据日的最近 5 个开市日。完整累计需这 5 日与首日前一交易日的输入，共 6 个开市日。

## 4. 计算及缺数

| 指标 | 定义 |
| --- | --- |
| 单只净变动份额 | `(当日总份额 − 前一交易日总份额) × 10,000`，由万份转为份。前一交易日以交易日历为准。 |
| 单只净申购额（估算） | 单只净变动份额 × 该只 ETF 当日单位净值，得到元。使用当日单位净值，避免把市场价格或涨跌误计为份额变动。 |
| 当日合计 | 同日 14 只金额全部可计算时先用原精度逐只相加，再展示。有效金额不足 14 只时，整组金额留空，有效单只仍展示。 |
| 近 5 个交易日累计 | 最近 5 个开市日的整组合计相加。任何一个交易日缺合计则累计留空，并显示有几天可算。 |
| 净申购、净赎回、持平 | 按未舍入的单只份额差为正、负或零计数。份额变化覆盖与金额覆盖分别计数，两个分母均为 14。 |

- 当日或前一交易日缺份额、总份额无效、键重复或日期不匹配时，该只当天的金额与方向均缺失。缺前日只影响依赖该前日的日差，不能拿上一个有记录的日期凑数。
- 当日单位净值缺失或无效时，仅该只金额缺失，仍可判断其份额方向。Figma 示例据此显示金额覆盖 `13 / 14`、份额变化覆盖 `14 / 14`、近 5 个交易日有效 `4 / 5 天`。表内该只净申购额、当日合计和累计显示「—」，对应交易日无柱；其余 13 只金额、全部可用行情与份额方向仍可看。
- 有效零显示 `0.00`，图中贴零线，缺值显示「—」，图中留空。非空金额统一以亿元显示两位小数，方向以原精度决定，先计算再格式化。源文件或日历读取失败时显示「净申购额暂不可读取」，可用的原行情和成交额继续显示。没有已发布份额文件时显示「暂无可用的ETF份额数据」。

### 4.1 每日筛查与确认后的展示

1. 每次 DG 发布新的份额交易日后，对固定 14 只 ETF 自动筛查。逐只比较当日和前一交易日的总份额、单位净值及两者乘积。如果份额与净值显著反向变化，两者的幅度大体抵消、估算规模只小幅波动，列为疑似拆分或折算。份额大增、净值基本持平且估算规模也大增的情况，单凭份额增幅不触发这条筛查。前后相邻开市日的 ETF 复权因子只作为辅助证据。筛查阈值用已核实的拆分样本和这 14 只的历史大额变动校准后确定。
2. 疑似记录留给人工复核，页面继续按日常口径估算。复核查基金公司或交易所正式公告，确认事件，再与 DG 的份额记录核对，找出**首次使用新份额单位的交易日**。基金公告发布日、办理日、除权日和 DG 换单位的日期可能不同。确认后将 ETF 代码、DG 首次使用新单位的交易日及公告依据随版本登记。公开的 Tushare 接口目录未找到专门的拆分或折算公告接口，`anns_d` 实测未返回下述已知公告。页面和每日筛查的自动读取均限 DG 本地数据。 [Tushare 公告接口](https://tushare.pro/document/2?doc_id=176)
3. 页面只对经过核实的记录处理。跨新旧单位的那一天，该只净申购额显示「—」并提示「份额单位变更」，不参与当天的净申购、净赎回、持平计数。若其余 13 只齐全，它们的金额照常显示，整组合计留空，金额和份额变化覆盖均为 `13 / 14`。若此日落在最近五个开市日且其他四天齐全，累计留空并显示 `4 / 5 天` 可算。相邻两日都用新单位时恢复计算。

筛查校准样本使用名单外的华宝国防军工 ETF（`512810.SH`）。DG 份额从 2025-06-19 的 51,179.17 万份变为 06-20 的 102,358.35 万份，单位净值由 1.2098 元变为 0.5983 元，估算规模约从 6.19 亿元变为 6.12 亿元。基金公司确认 06-20 日日终拆分；本机复权因子到下一开市日 06-23 才变化。若把 06-20 照常相减，会多算约 3.06 亿元。按确认规则，06-20 留空，06-23 与 06-20 用同单位比较，结果约为 −0.07 亿元。样本用于校准和验收，固定 14 只的正式验收窗口内适用事件另行核对。 [份额拆分结果公告](https://www.sse.com.cn/disclosure/fund/announcement/c/new/2025-06-23/512810_20250623_MN62.pdf)

**每日筛查已在正式 DG 验收。** 单日 ETF 份额规模 Raw 作业发布成功并通过现有两项检查后，由 DG 触发独立筛查作业。首版按份额与单位净值各自至少相差 `1.05` 倍且反向、两者乘积的变化在 ±5% 内列入待复核。固定 14 只在已验收三个月窗口内的 840 个单只交易日对比为 0 条命中，已知拆分样本命中。待复核证据查 DG 的筛查作业日志，人工可按一个交易日重跑，补读随后发布的复权因子。 [筛查实施 LLD](./major-etf-monitor-net-subscription-low-level-design-v1.md#major-etf-share-unit-daily-screening)

## 5. 接口安排与验收

在现有本地 `GET /api/v1/wealth/market/major-etf-monitor` 增补净申赎结果和表格末列。复用现有鉴权、正式 Lake 根和共享客户端，一次请求返回行情、两张图和净申赎摘要，由后端计算并形成最终表格，区间切换时零新增请求。基础行情原字段、成交额计算和全市场接口沿用现有行为。只有份额数据可用时仍可展示有数的单只净申购额，原行情值留空。读取路径、字段、错误处理和预算见 [LLD](./major-etf-monitor-net-subscription-low-level-design-v1.md)。

| 阶段 | 可验收结果 |
| --- | --- |
| 1. 本机后端与 API | 已完成并经管理员确认。使用真实模块路由与 DG 正式文件，独立复算 14 只、3 个月逐日金额、近 5 日累计、只数和两个日期，核对失败、缺数及非本地路由边界。首次请求约 558 毫秒，重试约 127 毫秒。 [第 1 阶段审计记录](./major-etf-monitor-net-subscription-low-level-design-v1.md#major-etf-net-subscription-phase-1-audit) |
| 2. 桌面前端 | 已完成。对照 Figma 和真实 DG 结果验证 1 个月、3 个月、历史读数、固定表头与第 14 行、两组日期、切换零请求和右表滚动保留。覆盖不足、份额读取失败和超时用隔离响应回归。 [第 2 阶段审计记录](./major-etf-monitor-net-subscription-low-level-design-v1.md#major-etf-net-subscription-phase-2-audit) |
| 3. 本机页面和 API 验收 | 已通过管理员页面验收，并补齐真实 DG 接口对账、确认事件隔离验证和成套回退。每日自动筛查按 §4.1 单独补齐设计及运行验收。 [第 3 阶段验收记录](./major-etf-monitor-net-subscription-low-level-design-v1.md#major-etf-net-subscription-page-acceptance) |

历史对账样本以 2026-11-30 为份额截止日。3 个月覆盖 60 个开市日，另读 2026-08-28 作为首个开市日的前值基准。1 个月覆盖 22 日。固定名单共核对 854 条份额输入、840 个单只日差。样本 60 天金额和份额变化均覆盖 14 只。末日合计 **−143.32 亿元**，近 5 日累计 **+680.03 亿元**，净申购／净赎回／持平 **3／11／0**。历史对账复算了数据、单位和 Figma 示例。基金份额事件是否发生仍以公告为准。

接入前的 2026-11-25、11-26 有界源核验按日及交易所分别请求，名单内共 28 个唯一业务键，份额和单位净值齐全。该记录用于追溯源字段，页面运行时使用 DG 已发布文件。

## 6. 已确认的技术决定

1. 沿原本地接口增加净申赎子对象和行情末列，保持一次页面请求，行情与份额按各自的数据日和可用状态展示。
2. 对固定 14 只 ETF 每日自动筛查疑似拆分或折算，人工核实公告和 DG 换单位的日期后才影响页面计算。首版筛查条件和运行方式已评审通过，开发审计见 §4.1。当前确认事件表为空。

<a id="major-etf-net-subscription-cumulative-plan"></a>

## 7. 区间累计净申赎折线与四档区间

在「财势探查 → ETF 动态 → 主要ETF（国家队）监测」桌面页，用一条区间累计线回答所选区间截至某天共估算净申赎多少。评审稿使用加入 `510180.SH`、`588080.SH` 后的 16 只名单。单日柱和各区间累计须使用同一份已生效名单及同一个单日合计。图中金额是监测组合的净申赎估算。 [四档交互原型](https://www.figma.com/proto/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?page-id=2320%3A165&node-id=2399-4661&starting-point-node-id=2399%3A4661&scaling=scale-down-width) · [6 个月](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2409-7867) · [1 年](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2409-8151) · [中途缺数示例](https://www.figma.com/proto/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?page-id=2320%3A165&node-id=2399-7482&starting-point-node-id=2399%3A7482&scaling=scale-down-width)

| 内容 | 评审口径 |
| --- | --- |
| 柱线与坐标 | 下方净申购额图用红绿柱显示单日金额（左轴），用金色折线显示区间累计（右轴）。两轴单位均为亿元，共用零线位置。净赎回累计允许落在零线下。上方成交额折线沿用原口径。 |
| 区间和日期 | 上下两图共用 1 个月／3 个月／6 个月／1 年，默认 1 个月。成交额以行情日为终点，净申赎以份额数据日为终点，各自向前推 1、3、6、12 个自然月，起止日均纳入，目标月天数不足时取月末。每日粒度保持。6 个月及 1 年用年月标注横轴，读数显示完整日期。每个累计区间从第一个开市日开始相加。近 5 个及近 20 个交易日摘要仍以最新份额数据日为终点，采用各自固定交易日数。右表使用原先的行情日及份额数据日。 |
| 读数 | 查看任一日期时，同时显示该日金额、截至该日的区间累计和已有的覆盖及方向只数。读数只影响图表选中日期，摘要、表格和表格滚动位置继续独立。 |
| 缺数 | 区间内首次缺单日合计时，折线在前一个有效交易日结束，当日及其后的区间累计显示「—」。后续已恢复的单日柱继续画。图例旁注明首次缺数日期和最后可累计日期。若首日即缺，显示「区间累计缺数」并留空整条线。切换到起点在缺数日之后的短区间时，从短区间的首日正常累计。有效的零继续参与计算。 |
| 指标卡 | 近 20 个交易日累计取截至份额数据日的最近 20 个 SSE 开市日。全部日合计有效时才显示累计，有缺数时显示「—」和有效天数。有效零计入天数。近 5 个交易日同样取其固定日数。 |
| 右表排序 | 默认按 16 只日线名单顺序。可对涨跌幅、成交额、估算净申购额按原值排序，同列依次降序、升序、恢复默认。缺值始终置后，同值沿用名单顺序。日期选择、图表区间和排序各自独立。 |
| 数据与接口 | `major-etf-monitor` 的单次本地请求覆盖最长 1 年。服务端从同一批每日合计生成四个区间的累计，切换直接使用已有响应。实际本机联调达到 5 秒时限。无新增数据集、源请求、DG 写入或 Prod 连接。 |

例如第一天净申购 10 亿元，第二天净赎回 3 亿元，第三天缺数，第四天净申购 5 亿元。累计读数是 `+10、+7、—、—` 亿元，第四天仍有 `+5` 亿元的单日柱。

以 2026-12-11 为截止日，用拟扩容的 16 只只读核对。6 个月和 1 年分别有 125、243 个开市日，两窗成交额全部可算。净申赎仅 12 月 11 日缺整组合计，原因是 `588080.SH` 当日单位净值不可用，两窗累计均可算到前一开市日 12 月 10 日。Figma 的常态稿采用 12 月 10 日快照，6 个月末点为 `+7,292.57` 亿元，1 年为 `−6,938.51` 亿元。

管理员确认日线页的成交额、净申赎和行情表统一扩至 16 只。盘中实时采集、分钟成交额异动与现有 DG 每日份额筛查使用原 14 只。全程只读 DG 本地正式数据，不启动或修改上游作业、sensor、Tushare 请求或 Prod 连接。

1. 阶段一交付本机后端和 API。按 [累计折线 LLD](./major-etf-monitor-net-subscription-low-level-design-v1.md#major-etf-net-subscription-cumulative-lld) 先确认实现、消费者与读取预算，再开发。独立复算真实 DG 的四档首日、末日及共同日期、20 日摘要、覆盖和缺数，实测最长窗口的本机 API。对账完成并经管理员确认后交接前端。
2. 阶段二交付已确认的桌面 Figma。对齐 16 只覆盖、四档、双轴、卡片和排序，并验证切换零新增请求。
3. 阶段三本机页面整体验收通过，管理员已确认。已确认范围内无剩余开发任务。 [验收记录](./major-etf-monitor-net-subscription-low-level-design-v1.md#major-etf-four-ranges-phase-3-acceptance)

<a id="major-etf-time-slider-plan"></a>

## 8. 桌面时间滑块

2026-12-15 确认。[默认稿](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2399-4795) · [向前扩展](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2424-9826) · [缩短](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2424-11248) · [平移](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2424-12634) · [缺数后重新起算](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2426-17057) · [实现与验收](./major-etf-monitor-net-subscription-low-level-design-v1.md#major-etf-time-slider-lld)

在主要 ETF 左侧净申赎图与底部说明之间增加一条全年成交额缩略图。左右把手分别调整开始日和结束日，拖动选区平移，点击轨道空白处移到该位置，在轨道上滚轮缩放。按交易日吸附，最少保留一天。两端标示全年首尾年月，中间显示选区完整日期和含首尾的交易日数。焦点所在的把手或选区支持方向键和 Home、End。沿用财势乾坤的深色底、灰蓝色轮廓和金色选区。保持原桌面左右布局及 448 像素卡片高度。

- 默认仍为 1 个月。四个快捷按钮保持 §7 的两套数据日期和服务端累计。滑块显示两图所覆盖的日期范围。手动选择时上下图按同一个起止日期查看，按交易日对齐，单边没有数据的日期留空。只在选区与快捷档一致时高亮，点击快捷按钮随时回到该档。
- 图例右侧显示「区间合计」。手动区间的累计线从选中首日开始，使用接口给出的组合单日估算金额。示例为首日 +10 亿元、次日 −3 亿元，合计 +7 亿元。把起点移到次日，合计为 −3 亿元。缺数时用 §7 的断点提示代替合计，不跨缺口相加。把开始日拖到缺口之后即可恢复。有效零保留。
- 摘要始终是最新份额日的当日、近 5 日及近 20 日数据。右表行情、排序、滚动位置、全市场 ETF 日成交额与盘中监控独立。只改桌面前端，不改 16 只名单、来源、接口、服务端统计或采集配置。

沿用[通用检查清单](../../system/module-delivery-checklist-v1.md) §2.18。原则 1、2 复用现有日合计和四档契约，手动起点仅影响图上累计展示。原则 3 无新增配置。原则 4、5 默认 1 个月并按日期升序选取。原则 6 一次本机请求，交互零新增请求。原则 7 沿用已有错误、空态与重试。原则 8 按 LLD §15 用真实 DG 接口核对图、合计与日期，受控样本覆盖缺口。

<a id="etf-detail-plan"></a>

## 9. 桌面版组合、单只 ETF 与指数汇总

2026-12-15 管理员确认 [布局示意](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2451-19777)、[申赎](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2437-25393)、[单只](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2441-25288) 和 [指数展开](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2437-25402)。本节和 [LLD §16](./major-etf-monitor-net-subscription-low-level-design-v1.md#etf-detail-lld) 增补 §7–8。只改第二排，沿用桌面左右两张等高卡片。第一排全市场、第三排分钟异动、盘中监控和每日筛查保持原样。

1. 左侧默认看 16 只组合。在当日、近 5 日、近 20 日估算净申购额后加组合规模，底部展示总份额，保留方向、覆盖和时间滑块。右侧份额可用时先展示申赎，按当日净申购额降序。保留行情六列和原排序。在申赎表按代码、名称、跟踪指数、最新份额、份额变动、当日、近 5 日和近 20 日展示，后五列都能排序。同列降序、升序、名单顺序循环，缺数始终排在有值之后，同值保留名单顺序。
2. 指数汇总在当日、近 5 日、近 20 日间切换，按所选金额从高到低排列，正红向右、负绿向左，零居中。显示各组只数、三期金额和组合合计。点指数展开或收起成分，一次展开一组，成分按同一周期排列。固定分组为沪深300、上证50、上证180、中证500、中证1000、创业板指和科创50。
3. 从三个视图点选一只 ETF，左侧上图替换为总份额，下面展示该只的单日、区间累计、当日及近 5 / 20 日、基金规模和份额变动。显示代码、名称、跟踪指数、单只成交额，保留行情日与份额数据日的区别。滑块缩略图跟随上图。切换对象保留快捷档或手选日期，切换右侧视图保留选中对象，「全部」返回组合，始终只用首次模块响应。
4. 继续只读本地 DG 原四项数据，份额规模多取原始总规模 total_size（万元）。同日 16 只分别加总总规模、总份额，单位分别展示为亿元、亿份。规模不等于国家队持仓金额。日差及净申赎沿用 §4、§7，不取成交额代替。各指标按所需字段独立判缺，缺一只或一个应有交易日，该组对应金额留空，其他组与可用单只正常。缺净值仍可展示有效份额、规模及份额变动。份额接口异常时保留行情、组合成交额和重试，不用部分合计。无新配置、数据源或写入，不连接 Prod。
5. 验收按 LLD §16。先核对单只、指数、组合与真实 API，再做桌面联动、缺数和无重复请求验证。沿用 5 秒时限，中断后按原请求重试。

<a id="etf-index-windows-plan"></a>

## 10. 指数历史趋势、资金集中程度与选定区间排行

管理员评审通过的 [指数汇总](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2459-33128)、[指数与成分](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2459-33483)、[区间指数榜](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2459-34160)、[区间 ETF 榜](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2459-34666)和 [LLD §17](./major-etf-monitor-net-subscription-low-level-design-v1.md#etf-index-windows-lld)增补 §8、§9。仅改 ETF 动态桌面版第二排。沿用 16 只名单、7 个分组、两张 448 像素高的卡、原色彩和日期规则。保留原页面首次进入的组合、1 个月和申赎表，原型从指数汇总开始以便查看本次改动。

1. **从组合看到指数和单只。** 点指数名称或该行金额，左侧上图展示该组 ETF 每日成交额合计，下图展示组内估算净申购额和从选区首日开始的累计。组内摘要、规模、总份额、方向和覆盖用该组成员。点行首加减号仅展开或收起成分，点成分看单只总份额及净申购额。点「全部」或组合合计回到 16 只。切换不重置区间，清除旧标的读数。
2. **指数汇总看资金集中程度。** 当日、近 5 或 20 个交易日分别按最新份额日固定统计，切换同时更新排序、横条和四张卡。正值组数、最大正值组及金额、该金额除以所有正值组之和、其余组净额分别展示。点最大贡献卡能看该指数，点占比说明能看分母。2026-12-14 示例为 3 / 7、科创50 +59.61 亿元、占正向合计 78.74 亿元的 75.7%、其余六组合计 −11.21 亿元。分母不抵扣净赎回。全组完整但没有正值时显示 0 / 7，其余三卡显示「—」。当期任一组缺金额，四卡留空，其他已知组的表格值保留。
3. **选定区间看历史贡献。** 新页签默认按指数，也能按 ETF，均展示完整名单。日期、交易日数和金额随左侧净申购图，独立于当前查看对象。快捷档取份额窗口，手选取日期并集闭区间。每个对象按累计净申购额降序，展示排名、名称（单只带代码、指数带只数）、累计金额、净申购天数、净赎回天数、份额变动。点行切换左图，组合汇总固定显示。天数按该对象每天估算净额正负计，零不计，组合按组合每天的净额判断。份额变动逐交易日加总，含起始日相对前一开市日的变化。仍按元和份计算，到展示时转亿元、亿份。
4. **独立判缺。** 组内某只日线缺失，只有受影响的成交额留空。金额不全时，该对象区间金额、排名和两项天数留空，缺数行排后。份额日差独立判断，缺净值仍可展示有效份额变化，跨已确认份额单位变更的日差不可加。累计折线遇缺数断开，之后有效柱仍保留。手选包含仅有行情的日期不得缩短选区或补零。固定摘要和原有表格不随手选日期移动。
5. **实施与验收。** 原接口一次返回计算所需的日值与固定统计，沿用本机 DG 日线、基础信息、份额规模和 SSE 交易日历。不增请求、配置或数据集，不连接 Prod，不改第一排、第三排、采集或自动筛查。先核对接口与 DG，再接桌面交互，最后核对真实浏览器、缺数、性能和原模块回归。超时、中断和重试见 LLD §17。

<a id="etf-cost-plan"></a>
## 11. 主要 ETF 放量成本估算

从「财势探查 → ETF 动态 → 主要ETF（国家队）监测」的第五个视图「成本估算」进入。比较同一段时间内 16 只 ETF 放量时的成交价格和当前价格。只按场内成交估算，不识别买方、资金方向或真实持仓成本。右侧选择 ETF，左侧查看价格分布与成交额，保留两张卡片、原有快捷区间和时间滑块。原入口默认视图、原五日分钟异动图及实时监控不变。

评审依据为 [一个月全部分钟](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2470-27907)、[一个月份额净增加日](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2470-28408)、[五日全部分钟](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2470-28893)、[五日份额净增加日](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2470-29364)。五日是手动选择的示例，不增加快捷档。

- 进入时沿用已选单只 ETF，未选时按评审稿显示华夏中证500ETF（512500.SH）。以行情日为截止日，支持近 1、3、6 个月和 1 年及任意连续交易日。拖动两端、平移或滚轮缩放时两侧同步重算。切换 ETF、排序、筛选都保留选区。
- 默认「全部爆量分钟」。切至「份额净增加日」只计入该只 ETF 当天份额比前一交易日增加的放量分钟。隔日持平、减少都不入选。份额缺数或变更单位无法计算时标明缺数，不把未知当零，也不把份额增加当作买方身份证明。
- 只计单只 ETF 的单分钟放量。以入选分钟的总成交额除以总成交份额估算均价。每分钟均价按成交量加权，取累计成交量达到 10% 和 90% 时的价格为集中区间。现价偏离率 =（行情日收盘价 ÷ 估算均价 − 1）× 100%。移动历史选区不改变现价。
- 左侧四卡、价格图、放量成交额和全年收盘价缩略图联动。右侧表按未舍入偏离率升序，可反向排序，空值始终在末尾。完整且无放量显示 0 分钟，只有一分钟可算均价与偏离率，不画区间。缺数据的交易日单独标记，保留可用收盘价。显示行情日与份额数据日。
- 仅本机 DG。首次切到成本视图读取一次截至行情日的近一年数据，传输逐日收盘价和命中分钟的成交额、成交量。复用现有单只份额日差。与旧的 14 只、5 日异动图分开，不新增数据集，不写湖，不连 Prod，不增加手机页。

实现、异常、验证与性能见 [LLD §18](./major-etf-monitor-net-subscription-low-level-design-v1.md#etf-cost-lld)，验收结论见 [LLD §18.6](./major-etf-monitor-net-subscription-low-level-design-v1.md#etf-cost-acceptance)。

<a id="etf-cost-status-plan"></a>
### 11.1 成本估算中的待更新与历史缺失

让用户看清选区内哪天未计入、为什么、影响多少爆量分钟。沿用 §11 的两张桌面卡片、时间滑块、选行、排序与计算口径。按已通过的 Figma 做以下调整，稿中的日期和只数为演示样本。

- [正常](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2470-29364)。只显示已计入的分钟数。份额尚未更新但当天没有爆量的 ETF 不提示。
- [份额待更新](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2501-42452)。选择「份额净增加日」时，份额数据日之后已有爆量但还不能判断份额增减。筛选栏显示日期和受影响只数，相关行用灰色「待更新」。[悬停明细](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2501-50105)说明暂未计入的分钟数。
- [历史缺失](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2501-55549)。已覆盖期间内不能判断的交易日用金色「缺 N 天」，统计受影响的交易日。[悬停明细](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2501-62898)区分缺失的份额日期和受影响的日期。例如 12-11 份额缺失，12-11 和下一交易日 12-14 都有爆量，就有两天无法判断。

标签放在数字左侧，数字右对齐。左图脚注随选中行提示未计入的日期和已知分钟数，保留估算免责声明、行情日和份额数据日。存在缺数时显示可用日合计，完全无法确认的样本留空。缩小选区后只提示区间内受影响的日子。切至「全部爆量分钟」消除份额相关提示，原有分钟数据缺失仍如实提示。两种情况并存时分别说明，受影响只数按 ETF 去重。

本轮仅改成本视图与对应测试。复用当前两份响应和颜色 token，不增加请求、配置、数据集或写入。只在本机 DG 验证，验收与失败处理见 [LLD §18.7](./major-etf-monitor-net-subscription-low-level-design-v1.md#etf-cost-status-lld)。

<a id="etf-day-review-plan"></a>

## 12. 最近一年单日复盘与盘后分钟联动

2026-12-20 确认产品范围和交互，2026-12-26 完成[阶段三验收](./major-etf-monitor-net-subscription-low-level-design-v1.md#etf-review-acceptance)。§1–11 的历史验收结论保留。

### 12.1 从趋势图看哪些 ETF 出现净申购、哪个时段放量

[桌面交互参考](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2480-29643)中的六个交易日只演示交互。正式页支持近一年内任意交易日。无论选中哪天，下方分钟图都展示截至这一天的五个交易日。废止画稿中复盘较早日期仍展示最新五日的处理。无需再改稿或增加页面入口。

1. 初始页仍看最新数据，行情日、份额数据日、盘后目标日分别显示。沿用一、三、六个月和一年及时间滑块。在成交额或净申购图按日期选择交易日，悬停只读数。日期按交易日历定位，金额为零、图形太矮或该日缺值时也能选。窄选区以外的日期可通过切换一年或移动滑块查看。
2. 锁定交易日后，两图用同一日期线。保留可见区间，在摘要展示当日估算净申购额、截至当日的近 5 日和近 20 日、组合规模、总份额、申购、赎回、持平的只数及数据覆盖情况。累计折线从当前可见起点累加，标明累计到复盘日。近 5 日、近 20 日不受滑块左端限制。
3. 右侧在[申赎](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2480-26699)和[指数汇总](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2480-27104)之间保留复盘日。查看 16 只 ETF 的当日份额、份额变动和申赎金额，或查看 7 个指数的贡献、成分和资金集中程度。沿用原精度、排序、估算和缺数说明。份额变化乘当日单位净值描述 ETF 估算净申购，无法识别投资者。
4. 前后箭头按交易日移动，跨周末和休市日。一年边界处禁用越界方向。用箭头移出可见区时，同步平移区间。手动调整滑块或切换周期后，如果选区已不含复盘日，就退出复盘。切到行情、选定区间或成本估算时也退出复盘，保持这些视图的原口径。「回到最新」解除锁定并恢复默认日期，保留原有时间选择。
5. 下方[盘后成交额异动](./major-etf-minute-volume-product-design-v1.md#etf-minute-review-plan)默认高亮复盘日。点图例只在这五天里比较，不反向改上方日期。新复盘日生效时重置图例。缺数保留日期、显示待齐，不回退到另一交易日。快速切日时，任何一块都不能在新日期下展示旧数据。

### 12.2 复用已有数据

单日复盘只需记住选中的交易日。成交额、净申购额、份额变动和覆盖情况直接读现有图表的数据。上一交易日和下一交易日沿用时间滑块已有的交易日顺序。用当前选中日作为区间终点，复用已有选区累计计算近 5 日和近 20 日。

年度最早一天的近 20 日也要完整。首次读份额时向前多取所需交易日，只供计算，不扩大可选范围。历史规模、缺数原因和资金集中程度由原查询在读取时补到已有日点。无需另存复盘数据、再发一份日历或按天缓存表格。切换日期时，只有下方分钟图需要按日期取数。

### 12.3 分三个阶段推进

| 阶段 | 交付与放行依据 |
| --- | --- |
| 一，本地 DG 与接口 | 按照[复盘契约和验收](./major-etf-monitor-net-subscription-low-level-design-v1.md#etf-day-review-lld)及[分钟契约](./major-etf-minute-volume-low-level-design-v1.md#etf-minute-review-lld)。复用现有日序列并补足历史读数，完成 16 只分钟聚合与按日读取。对账首日、年中和最新样本，核对无参默认、缺数与旧接口回归。 |
| 二，桌面交互 | 接通两图、摘要、表格、分钟日期及异常状态。同步替换旧分钟文案。测试快速切换、时间滑块、一年边界与退出复盘，确认切日不重取日线或份额。前后端契约及所有消费者一起交付，不单独发布中间状态。 |
| 三，验收 | 已完成本机真实 API 和桌面浏览器联动验证、抽样对账、耗时记录、原页签及默认分钟图回归。2026-12-26 管理员确认验收通过。 |

仅使用本机正式 DG。无新增数据集、后台任务或配置，不访问 Prod，不变更实时名单切换、采集、预警、阈值和手机端。

<a id="etf-flow-analysis-plan"></a>

## 13. 桌面版申赎明细、热力图、连续申赎和强度排行

在同一屏对照申赎明细、逐日分布和持续性或相对规模。沿用 §12 的 16 只 ETF、7 个指数、估算方法和最近一年复盘。按[独立双栏桌面稿](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2520-221603)调整。上方监测卡保留五个主页签，「申赎」直接显示日期、单位、明细和固定合计，取消卡内第二排页签。监测区正下方新增一行，左边常驻净申赎热力图，右边在连续申赎和强度排行之间切换。再往下是通栏分钟图。全市场趋势、排行榜和功能入口保持原样。只读本机 DG，继续使用现有主请求，不增加数据集、接口字段、定时任务、手机页面或盘中信号。金额是基金份额变化乘当日单位净值的估算，不能识别买卖人。

### 13.1 四项评审范围

1. [明细](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2520-221603)默认打开。保留八列与表头排序。份额列统一写「当日份额」，在日期右侧说明份额以亿份计、估算净申购额以亿元计。滚动名单时固定表头和组合合计，列出同一天的份额、份额变动、当日估算净申购额及截至当天近 5、20 个交易日累计。点单只看左图，点合计回组合，保留日期和选区。
2. [热力图](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2520-221603)按指数或 [ETF](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2520-223096)逐日显示。红为净申购，绿为净赎回，颜色深浅表示同屏金额绝对值大小，持平为中性色，缺数为横线。右侧是完整选区合计，底行是组合每日与选区合计。悬停或键盘聚焦读日期、标的和金额，点色块同时选标的与复盘日。选日不截短矩阵，[缩到五日](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2520-233766)或更短时在格内显示金额。长区间仍能逐日选取。
3. [连续申赎](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2520-223096)从选区首日看到复盘日，未复盘时看到选区末日。显示最后一段连续净申购或净赎回天数、这一段的累计金额、区间内两个方向各自最长天数，以及从左到右最近至多 10 个交易日的方向。反向重算，持平中断，缺数不跨日连接。指数和组合分别看自身逐日净额。
4. [强度排行](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2520-225526)看复盘日，未复盘时看最新份额数据日。净申购强度为当日估算净申购额除以前一交易日基金规模，显示带正负号的百分比。可以按强度或净申购额排序，条形从零向两侧展开。指数和组合用各自的净额和前日规模相除。前日可能在选区之外，规模缺失或非正时不能算强度。

### 13.2 联动和验收

- 份额分析可用时，独立分析区跟随上方同一个选区。首次显示指数热力图和连续申赎。只有热力图标题旁有「指数 / ETF」，同时控制左右两卡。换分组回到组合，保留日期和滑块。右侧切排行或排序不影响热力图、日期、选区和已选标的。
- 选上方明细行时下方切到 ETF。点下方标的看上方趋势，点色块同时复盘，匹配行和对应色块高亮。选中或重新排序后，明细与排行应能看到选中行，只在表内滚动，不移动整页。点组合合计只清除标的。仅改变复盘日会触发原盘后五日分钟窗口更新。回到最新、移出选区与切换主页签沿用 §12.1。
- 每个读数独立判断可用性。份额待齐保留原日期，区间中缺一天就不显示完整区间金额。零值仍是有效值，不用前一次已知值补缺。详见 [LLD §20](./major-etf-monitor-net-subscription-low-level-design-v1.md#etf-flow-analysis-lld)。
- 验收对照[按金额排序](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2520-227780)、[指数复盘](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2520-230033)、[五日选区复盘](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2520-234761)、[12 月 17 日单只复盘](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=2520-231512)、12 月 18 日组合及五日选区，另验年度边界、缺数、排序、上下联动和滚动。画稿日期仅作样例，正式页面用现有交易日历。
