# 九转算子及本地股票详情接入方案 v1

**2026-11-27，Prod 股票日线九转三个阶段已完成，候选版本验收通过。** 股票页面从日 K 回包获取同批九转标记，候选代码已删除旧 `/api/v1/wealth/market/stock-detail/nine-turn` 及专用查询。管理员完成页面人工验收，本机隔离应用连接真实 Prod PostgreSQL 完成数值、读取和中断重试验收。实施顺序见[§6](#prod-stock-nine-turn-plan)，结果见[LLD 阶段 3](technical-indicator-nine-turn-low-level-design-v1.md#prod-stock-nine-turn-stage3-audit)。本地与指数的既有实施记录保留历史范围。

**2026-11-29｜指数日线九转阶段 5 已通过验收。** 上证和沪深 300 的正式 Prod 对照及独立审计通过。共 18 次正式只读请求，含原预算 17 次及单独授权的 1 次旧版沪深 300 普通首批补读。阶段 6 尚未开始。后端与阶段 6 页面同批发布，阶段 7 单独删除指数日线独立九转接口。 [方案 §7](#index-daily-nine-turn-retirement) · [阶段 5 最终审计](technical-indicator-nine-turn-low-level-design-v1.md#index-daily-nine-turn-stage-5-final-audit)

2026-11-22｜本地股票日线九转已切换，首屏与续页均从算子库取得九转标记。[本机切换后复验](technical-indicator-nine-turn-low-level-design-v1.md#10-本机切换后复验)

§1–4 记录九转算子及本地股票日线的首期实施。其他股票周期见[股票周月线方案](technical-indicator-stock-period-plan-v1.md)和[股票分钟线方案](technical-indicator-stock-minute-plan-v1.md)。

2026-11-25｜[本地指数九转](#local-index-nine-turn-plan)阶段 1–3 已通过本机隔离验收，待切换常用本地服务。

## 1. 目标与范围

把九转接入技术指标算子库。本地股票详情的日 K 首批和续页都从现有 `/kline` 取得九转标记。一次请求中，九转、日 K、MA、BOLL、MACD、KDJ 共用算子库准备好的同一批前复权行情。九转只用收盘价，复权仍由输入会话一次完成。页面继续用原有九转开关、标记样式和日期位置。

算子库首期注册日线九转。现有已启用的股票不复权日线、股票前复权日线与指数不复权日线可独立请求，股票前复权日线是主验收场景。业务接入限本地股票详情日线。股票分钟、指数详情、Prod 页面和 HTTP 合同继续走各自的现行链路。DG 九转数据集维持完整连续计数，独立九转接口继续服务现有调用方。前端切换随同批本地前后端一起验收。

## 2. 计算与展示规则

- 每根 K 线的收盘价和前第 4 根实际 K 线的收盘价比较。同向就连续计数，换向从 1 开始，相等或前面不足 4 根时归零。到 13 后同向保持 13，13 表示连续同向至少 13 次。这是现有九转比较规则加上计数上限。[DG 九转公式](../../lake_console/orchestrator/src/orchestrator/defs/nineturn_formula.py#L70)
- 对于首根目标 K 线，向前取 16 根即可算准封顶结果。连续 13 次比较最早发生在当前根向前第 12 根，还要取该根前第 4 根收盘价。历史不足时一直读到实际行情起点。单独算九转用自己的预热需求。与其他指标同算时，读取模块取各算子的最大历史需求，现有股票日 K 的预热已覆盖九转。[预热合并规则](../../packages/technical_indicators/src/goldenshare_technical_indicators/calculation/history.py#L38)
- 算子返回每根目标 K 线对应的 `up_count`、`down_count`。本地股票日 K 后端沿用现有标记规则组装图层。图上显示 1–9，恰好 9 时用原有完成样式，0 和 10–13 留空。[现有标记规则](../../src/biz/services/wealth/market/nine_turn/nine_turn_response_policy.py#L82)

## 3. 首批、续页与异常表现

| 场景 | 页面与接口行为 |
| --- | --- |
| 打开本地股票日线 | `/page-init` 先确定页面日期，`/kline` 一次返回日 K、指标、盘口、下一批截止日和 `nineTurnMarkers`。浏览器直接画标记。 |
| 向左翻页 | 沿用 `nextEndDate` 请求更早一批。回包包含这批的日 K、指标和九转标记，沿用既定的无盘口续页。旧数据、视野和整页日期保持稳定。前置行情只用于当批计算。 |
| 有 K 线但没有九转标记 | `nineTurnMarkers` 为 `[]`，K 线和其他指标正常显示。 |
| 九转计算导致本次 `/kline` 失败 | 沿用日 K 请求错误处理。首屏走日 K 加载错误，续页保留已显示的数据，下一次向左拖重试同一批。趋势通道继续独立查询并重试。 |

本地日线采用随日 K 回包的结果，首批、续页与开关九转时均无需再发独立的日线九转请求。每次请求沿用现有时限、数据量上限和取消清理策略。[实施细节与预算](technical-indicator-nine-turn-low-level-design-v1.md#5-预算与恢复)

## 4. 开发和验收顺序

1. **算子库。** 在现有注册表增加九转。验证 4 根比较、16 根预热、计数超过 9 和封顶、跨批与从历史中间请求的逐根一致性。以正式 DG 股票日线和股票复权因子做有界只读验收，并验证现有指标合算时共用行情及复权。
2. **本地股票详情。** 后端把九转与现有指标放入同一份日 K 计算指令。前端从同一回包取标记，清理本地日线独立请求。真实浏览器检查 500 根首批和续页、九转开关、无标记、换周期、失败重试以及日期和盘口稳定。回归 Prod 合同、股票分钟、指数及趋势通道，再确认本地切换。

文件位置、类和方法、验收步骤见[专项 LLD](technical-indicator-nine-turn-low-level-design-v1.md)。

<a id="local-index-nine-turn-plan"></a>

## 5. 本地指数日线和分钟线九转

2026-11-25｜本地指数日线与六档分钟九转接入已通过隔离验收。常用本机服务待正式切换。[阶段 1 审计](technical-indicator-nine-turn-low-level-design-v1.md#local-index-nine-turn-phase-one-audit) · [阶段 2 审计](technical-indicator-nine-turn-low-level-design-v1.md#local-index-nine-turn-phase-two-audit) · [阶段 3 审计](technical-indicator-nine-turn-low-level-design-v1.md#local-index-nine-turn-phase-three-audit)

迁移前，本地指数详情已用算子库计算日 K、分钟 K 和常用指标。日线页面另发九转请求，由本地后端用 DG 日线日期匹配 Prod 指数日线九转表 `core_serving.index_nineturn_daily`。分钟图和右侧「技术面」经独立九转接口读 DG 主要指数分钟九转成品 `gold/indicator/major_index_mins_nineturn`。本期迁移这两条链，页面继续使用原有九转开关、位置和 1–9 标记。[当前数据来源](technical-indicator-local-backend-source-audit-v1.html#index-active-daily-nine-turn)

- **日线。** 所有已接入本地日 K 的指数，用同一次算子请求计算日 K、常用指标和九转。浏览器从 `/kline` 取得首屏和续页的九转。每批最多 500 根，首屏以 `/page-init` 给出的交易日为准，翻页沿用 `nextEndDate`。日线摘要复用首屏回包。
- **分钟线。** 迁移现有的 5、15、30、60、90、120 分钟九转。算子复用本次请求所用的不复权分钟 K 线，90／120 分钟以已合成的 K 线为输入。行情接口 `/minutes` 一次返回这批 K 线及九转。现有常用分钟指标接口照旧单独加载，保留其失败时 K 线仍可显示的行为。1 分钟继续提供 K 线和常用指标，九转开放范围沿用现有页面。
- **技术面摘要。** 已加载的分钟周期直接用分钟图回包。打开技术面仍可查看其他周期，沿用 `/minute-nine-turn` 只取这些周期的九转，该接口同样改用算子库。切周期或切日期后，摘要和图表使用各自窗口对应的结果。
- **计算规则。** 复用 `nineturn`、现有 16 根独立预热规则和 13 封顶，展示仍只取 1–9。预热及各周期的实际读取量由算子库确定。股票、指数周月线、Prod、趋势通道专项和 DG 成品的生成任务均沿原范围推进。

| 阶段 | 主要任务和验收 |
| --- | --- |
| 1. 算子库 | 为本地 DG 指数启用六档分钟九转，用现有价格和合成路径验收日线及六档分钟的独立、同批计算，核对计数、预热、批次边界和错误行为。 |
| 2. 本地指数日线 | 后端把九转并入日 K，普通及本地调试页面的首屏、续页和日线摘要接新回包。实际接口和浏览器核对 500 根请求、1–9 标记及原独立请求退出。 |
| 3. 本地指数分钟线 | 后端把九转并入分钟行情，并迁移技术面摘要使用的独立分钟九转接口。实际接口和浏览器核对六档九转、1 分钟、90／120 合成、旧游标、摘要与图表复用及 Prod 路由回归。 |

每阶段按 LLD 做独立验收。阶段 2 和 3 分别核对页面停止读取相应成品。当时对旧数据集、生成任务和未迁移的独立日线接口只记录调用方。后续指数日线独立接口按 §7 退出。

<a id="prod-stock-nine-turn-plan"></a>

## 6. Prod股票日线九转接入与旧独立接口删除（2026-11-27）

### 6.1 目标及管理员确认

远程股票详情页从现有日K请求取得算子库计算的九转，不再读取Prod股票日线前复权九转成品。现有九转算子、比较前第4根收盘价、计数封顶13和图上只显示1—9的规则复用，不新写算法。管理员已确认删除旧独立接口；它原有的最多2000根、独立日期窗口及游标合同一并退出，不将旧地址转发为500根日K或保留读成品的后备路径。

本次目标调用顺序是：股票详情页 → 现有 `/stock-detail/kline` → 同次算子请求中的行情、原指标、趋势通道及九转 → 同批 `nineTurnMarkers` → 原九转图层。Prod继续用自身股票普通日线和股票复权因子，本地继续用DG来源。各环境的基础行情、复权口径、盘口、日期、请求参数及分页能力保持现有职责。

### 6.2 接入方式与合同范围

1. 股票日线计算清单统一包含九转。`paginated`只决定已有本地分页元数据，不再决定是否计算、校验或返回九转。由此普通本地日线请求和Prod日线也返回九转，不再保留“非本地分页日线没有标记字段”的口径。
2. 日K响应中的 `nineTurnMarkers` 为必有数组，按本批日期升序组装；有行情但无标记、合法空页均返回 `[]`。沿用 `tradeDate/tradeTime/direction/sequenceNumber/completed`，日线 `tradeTime=null`。周月线原本已有同名数组，保留其结果、日期和分页合同。
3. 股票页首屏在所有环境都校验并保存日K中的标记；本地续页仍随同批K线提交。保留页面初始化中本地与Prod的盘口差异和现有历史加载条件，Prod不新增本地式分页。九转开关只改变绘制，不发请求。
4. 九转失败、字段缺失、取消和重试跟随日K流程。移除股票页独立九转加载、失败状态和专用重试；不在错误时回读Prod九转表。指数九转、股票分钟及周月线、共享标记协议和绘图实现保持原用途。
5. 后端删除旧股票日线九转路由及专用查询，前端删除股票独立九转请求和类型；指数仍使用的共用client、registry、错误类型与展示组件保留。删除清单及混合测试处理见LLD §12.4。

### 6.3 数据读取、验收与不做事项

九转使用现有输入会话已复权的同批收盘价，不增加独立行情查询、股票复权因子读取或第二次复权。九转独立预热为16根；当前股票日线的既有趋势通道已要求500根，因此合并历史需求不会因增加九转而扩大。现有Prod业务查询读取本批日期、昨收、涨跌和股票每日指标，算子输入会话读取价格及预热，两者用途不同，不能仅凭都访问股票日线表便认定多算一次九转。本次不扩展为Prod通用读取优化。

验收覆盖同批数值与日期、首屏和本地续页、Prod普通与debug回包、OpenAPI、空标记、合法空行情、错误/取消/重试，以及股票页面独立九转请求清零。关键预期由独立字面样本或同批真实Prod输入复算产生；旧DG/Prod成品只作差异对照，不作为唯一正确答案。沿现有时限、内存与输入限制，正常、取消清理、同参重试和最后验收开销均记录，不提高限制掩盖问题。

DG生成、同步、sensor、数据文件、Prod表 `core_serving.equity_qfq_nineturn_daily`、模型及运营数据集卡片均不在本期删除范围。切换页面不等于DG停产或Prod表无人使用。不开新配置开关、不改变用户图表样式；开发、测试、共享包发布和正式部署分别按对应授权执行。阶段1的实际执行范围与结果见LLD §12.8。

### 6.4 实施顺序

| 阶段 | 任务 | 完成依据 |
| --- | --- | --- |
| 1. 后端同批计算与响应合同 | 日线固定包含九转，分页职责分开；组装、Python/TypeScript类型和OpenAPI同步 | Prod及本地普通日线均返回必有标记数组；原K线、四轨和周月线行为回归 |
| 2. 页面切换与旧代码清理 | 股票页直接消费同批标记；删除旧独立路由、查询、前端请求及无用测试，迁移混合测试 | 首屏、本地续页和开关不请求旧接口；旧路径与OpenAPI退出；共用指数/分钟代码仍有效 |
| 3. 有界真实验证与对照审计 | 用真实Prod来源核数值、读取与费用，浏览器验证交接；独立重读LLD、代码和证据 | LLD §12逐项对账，未覆盖项据实说明，交管理员review |

2026-11-27，阶段 1 完成后端同批输出及合同验收。阶段 2 完成股票页面切换、分钟错误迁移和旧接口清理，后端 183 项、前端 151 项隔离回归和构建通过。[阶段 2 审计](technical-indicator-nine-turn-low-level-design-v1.md#prod-stock-nine-turn-stage2-audit)

阶段 3 通过。贵州茅台 `600519.SH` 截至 2026-11-27 的 500 根日 K 与独立复算逐根一致，共 452 个标记。修改前后行情和股票复权因子查询次数相同，断开后资源释放及同参重试通过。页面采用管理员确认的人工验收结果。前后端作为同一候选完成验收，正式部署状态待另行核对。[人工验收记录](technical-indicator-nine-turn-low-level-design-v1.md#prod-stock-nine-turn-manual-acceptance) · [真实 Prod 只读验收及审计](technical-indicator-nine-turn-low-level-design-v1.md#prod-stock-nine-turn-stage3-audit)

<a id="index-daily-nine-turn-retirement"></a>

## 7. 指数日 K 随页返回九转及独立接口退场

**管理员已确认的顺序。** 阶段 5 先独立完成后端验收。阶段 6 的页面能读取本批九转状态并完成同页重试后，与阶段 5 后端同批发布。随后确认在用页面和受支持客户端已切换，再由阶段 7 单独删除 `GET /api/v1/wealth/market/index-detail/nine-turn` 及专用后端查询。现有页面收到标记数组就会跳过旧查询，并把空数组显示为暂无标记。前后端同批发布可让正常无标记、缺数和失败保持可辨。 [页面首批识别](../../wealth/src/features/index-detail/controller/useIndexDetailController.ts#L79) · [页面状态处理](../../wealth/src/pages/index-detail/IndexDetailPageView.tsx#L119)

**当前代码。** 本地指数日 K 已在同一次算子请求中计算并返回 `nineTurnMarkers`。Prod 上证 1–500 根走已有算子选页，计算和组装尚未加入九转。其余 Prod 指数以及上证 501–2,000 根走指数日线技术因子成品路径，九转仍由页面另查。上证算子日 K 沿现有游标续页，Prod 成品日 K 沿现有单页合同。 [路由分流](../../src/biz/api/wealth/market/index_detail.py#L165) · [本地同批回包](../../src/biz/queries/wealth/market/index_detail/index_detail_kline_query_service.py#L172) · [Prod 上证算子清单](../../src/app/dependencies/index_daily_technical_indicators.py#L48) · [Prod 上证组装](../../src/biz/queries/wealth/market/index_detail/index_detail_kline_query_service.py#L210) · [成品日 K](../../src/biz/queries/wealth/market/index_detail/index_detail_kline_query_service.py#L90)

| 顺序 | 方案和通过标准 |
| --- | --- |
| 5. 日 K 回包覆盖所有在用分支 | 本地及 Prod 上证现有算子日 K 共用本批行情和预热，成品日 K 只按已选交易日匹配指数日线九转成品，保留最大 2,000 根。普通和调试日线提供必有的 `nineTurnMarkers`、`nineTurnDataStatus`。成功无标记保持 `READY` 和空数组。成品九转读数或合同失败时，已取得的日 K 随九转 `ERROR` 返回。独立验收首批、已有续页及读取开销后交给阶段 6，继续提供旧接口。 [后端接入 LLD](technical-indicator-nine-turn-low-level-design-v1.md#index-daily-nine-turn-stage-5) |
| 6. 切换指数页面 | 普通和调试页的日线图、续页和技术面摘要使用本批标记与状态，九转出错可重试同一页。前后端联调通过后与阶段 5 同批发布，旧 HTTP 路由继续可用。 [页面切换 LLD](technical-indicator-nine-turn-low-level-design-v1.md#index-daily-nine-turn-stage-6) |
| 7. 单独删除旧支路 | 确认同批发布版本及受支持调用方已切换后，单独删除旧后端路由、专用查询、已退出的 HTTP 合同和只服务旧路径的测试。验收旧路由返回 404、OpenAPI 无该路由、分钟九转可用。 [路由退场 LLD](technical-indicator-nine-turn-low-level-design-v1.md#index-daily-nine-turn-stage-7) |

**阶段 5 验收边界。** 以阶段 4 提交为比较基线，先用隔离 PostgreSQL 和本地 Parquet 验证日 K、九转状态、首批和原有续页。正式验证另行授权，最多 12 次日 K、3 次旧九转对照、2 次取消和重试，共 17 次 Prod 只读请求。样本、逐次计数及停止条件见 [LLD §13.4](technical-indicator-nine-turn-low-level-design-v1.md#index-daily-nine-turn-stage-5-acceptance)。

清理范围是指数**日线**独立九转支路。技术面查看未加载分钟周期仍使用 `/minute-nine-turn`。Prod 成品日 K 继续使用指数日线九转成品，DG 数据生产、同步及正式数据各按其现行职责。候选版本的回包、OpenAPI、前后端及退场交接见[九转实施 LLD](technical-indicator-nine-turn-low-level-design-v1.md#index-daily-nine-turn-retirement-lld)。
