# 股票详情单日个股资金统计详细设计 v1

**2026-12-20 生产验收通过。** 管理员已确认田野详情页的日 K 和右栏个股资金统计均正常显示。[生产验收记录](#stock-flow-prod-acceptance)

2026-12-20。对应[已确认方案](stock-detail-money-flow-plan-v1.md)及[股票详情需求](stock-detail-benchmark-requirement-v1.md)。交付范围为右栏四档、圆环、净流入和独立查询。历史 M2 的初始化与日 K 查询范围不变。

## 1. 入口和影响面

CodeGraph 的 explore、callers、callees、impact 及全文检查定位到 StockDetailPage.loadStockDetail → buildStockDetailViewModel → getStockDetailViewModel，StockInfoRail 只由详情页装配。当前 StockMoneyFlowPanel、StockMoneyFlowRow、rightRail.moneyFlow、固定 conic-gradient 和示例断言一并迁出。保留板块和其他非目标能力，说明文字只再标注仍为示例的内容。旧静态字段审计保留为历史参照。

1. `src/app/api/v1/router.py` 复用详情页现有本地分支和正式根校验，单独挂载 stock_money_flow 路由。只有明确 dev/local 走 DG。现有 APP_ENV、GOLDENSHARE_LAKE_ROOT 的实际设置以 Settings 的 alias 为准。只在装配时选择一次，无新配置。生产继续由 API 会话读 PostgreSQL。不得在失败时换源。
2. `src/biz/api/wealth/market/stock_money_flow/router.py` 新增 GET `/api/v1/wealth/market/stock-detail/money-flow`。沿用 require_quote_access，tsCode 去首尾空格并大写，tradeDate 必填 ISO 日期。使用现有请求参数校验和服务端异常处理，无新异常码。鉴权不从前端透传角色。生产复用 get_db_session，本地资金查询只读 DG。两个环境的用户鉴权仍按原流程使用数据库会话。
3. `src/biz/queries/wealth/market/stock_detail/money_flow.py` 定义一致投影和主键查询。生产用 EquityMoneyflow 的 ts_code、trade_date 定位。`src/foundation/clients/local_lake/stock_money_flow_reader.py` 只打开 `silver/moneyflow/moneyflow/trade_date=YYYY-MM-DD/part-000.parquet`，文件名以传入 date 构造，不拼接股票代码。DuckDB 按文件内 DATE 和代码绑定参数，关闭 Hive 分区推断。仅取 buy、sell × elg、lg、md、sm 的八个 amount 和 net_mf_amount，使用源 DECIMAL(20,4) 的万元口径。路径及字段依据 [生产者](../../../../lake_console/orchestrator/src/orchestrator/defs/run_contracts/asset_column_schemas.py#L1205)和 [ORM](../../../../src/foundation/models/core/equity_moneyflow.py)。交易日目录与全量证券快照路径不同，现有 reference_data_reader 固定读 full 文件，不能直接套用。
4. `src/biz/services/wealth/market/stock_detail/money_flow.py` 完成金额与比例计算。`src/biz/schemas/wealth/market/stock_money_flow/dto.py` 定义响应。前端 stockDetailApiClient.ts 使用 wealthFetch，hook 放在 stock-detail，按当前初始化返回的代码与日期发起，不等待日 K。页面把模块状态传给 StockInfoRail 和独立 StockMoneyFlowPanel。统一格式化和现有 directionClass。组件只将服务端给出的比例转换成图形几何。
5. 既有页面的代码、请求日期或调试参数改变时，先前请求失效。以请求身份隔离组件状态，清理时取消请求与计时器。旧响应不写入新页面。切换分钟线、周月线、十字线、日线历史页和右栏标签不发新资金请求。

## 2. 响应与显示

[示例 JSON](stock-detail-money-flow-plan-v1.md)给出字段和单位。tsCode、tradeDate 均必有，数据日期为请求日期。status 为 READY、PARTIAL、EMPTY。netAmount 用源值，direction 按该值正、负、零、空分别给 UP、DOWN、FLAT、UNKNOWN。rows 有记录时按 elg、lg、md、sm 固定四行，size 对应档位。每行包含买入 buyAmount、卖出 sellAmount、净额 netAmount、净额方向 direction、条宽 barPercent 和圆环占比 sharePercent。金额与比例是 JSON 数字或 null，计算用十进制，百分数为 0 到 100。示例只对显示取两位小数。

- 单档买卖都在才做减法。净额为零显示 0.00，正数加正号。净额未知用 --，该行不绘制数值条。条宽按该行净额绝对值除以有效行绝对值最大值乘 100。最大值为零时已知条宽为零。
- 全部八项金额有效且合计大于零，才把各档买卖额之和除以总和乘 100。合计为零或缺少任意一项，四个 sharePercent 全为 null，圆环区域明确显示无占比，不绘制伪造扇区。源净流入独立缺失不抹去有效分档。九项中任何一项为空均标 PARTIAL。
- 初始化未完成不请求。发出后 loading。对应分区或股票行不存在时 EMPTY，rows 为空，源净额 null，展示“当日资金数据暂未更新”。不把停牌解释为零成交，不回溯。根未配置、不可访问、文件不可读或 HTTP 异常展示“资金数据加载失败”。按[交付清单 §2.10](../../system/module-delivery-checklist-v1.md)采用 5 秒前端超时，展示“资金数据加载超时”，不自动重试。加载和异常均不阻塞主图。
- 标题显示交易日和万元。保留原右侧栏宽度，各档同色圆点对应扇区，正负色只用于净额。买卖金额和构成比例在悬停或聚焦时可见，长数字不能覆盖其他栏。

## 3. 预算与恢复

一次有效初始化最多一次资金 GET，切股重取，失效请求取消。一次 GET 只读一个交易日的一个文件或做一次主键查询，九个输入金额、一行，输出至多四档。DG 单连接单线程、禁止落地临时数据，沿用现有本地 DuckDB 读取配置。无写入、后台补采、全历史扫描或额外源请求。中断无持久状态，重新打开一次与初次相同。验收按各环境各样本一次查询计，不把逻辑查询数当磁盘读取量。真实路由在接入 UI 前计时，最后再量浏览器发起到收到响应的时间。实测值不当作性能上限。

## 4. 编码门禁矩阵

对应[通用清单](../../system/module-delivery-checklist-v1.md)。下列每行覆盖该节全部检查项。

| 节 | 适用性、落点与验证 |
|---|---|
| 2.1 | 适用。核对独立需求补充、实施方案、本文和右侧栏现有实现。 |
| 2.2 | 适用。后端服务和 DTO 负责净额、方向、条宽、占比，真实路由对照字面预期。 |
| 2.3 | 适用。hook、面板验证加载、成功、空、部分、失败及超时。 |
| 2.4 | 适用。检查方向类、数值、颜色与万元标注，零值不显示为缺失。 |
| 2.5 | 适用。用延迟响应和换股复现请求竞态，检查长数、部分档和错误文案。 |
| 2.6 | 适用。同步原需求、方案、字段审计说明和本节，核对示例字段与路由。 |
| 2.7 | 适用。只将资金由 mock 切为 real，来源在面板可检查，不保留模拟回退。核对原板块与日 K 测试。回退见方案。 |
| 2.8 | 适用。核对真实 API、客户端声明、展示与示例。现有截图未表达真实数据状态，以独立需求补充为视觉依据。 |
| 2.9 | 说明适用。文案仅按需求展示，无坐标轴和固定刻度，测试圆环和条宽。 |
| 2.10 | 适用。参数化单行投影，无统计大结果集或专属聚合函数。SQLite 与独立 Parquet 验两路，记录端到端耗时。 |
| 2.11 | 不适用。无策略中心、注册键或新运行参数。 |
| 2.12 | 适用。审计本矩阵覆盖 2.1 至 2.18 后才编码。 |
| 2.13 | 适用。见白名单。无累计图。正负、比例、零分母用可执行断言。 |
| 2.14 | 无纵轴参数，不适用 y 域项。条长直接用 barPercent，测试不得重算比例。 |
| 2.15 | 无共享轴双图，不适用坐标对齐。检查环、条和长数不重叠。 |
| 2.16 | 适用。窄侧栏、日期、万元和金额检查，禁止挤压图表。 |
| 2.17 | 适用。按下节执行无业务替身的路由、浏览器真实资金请求与渲染。 |
| 2.18.1 | 单源。对照本地分区及生产表，验证缺数据不跨源。 |
| 2.18.2 | 契约。对照 JSON 日期、档位顺序、九个金额和可空场景。 |
| 2.18.3 | 配置。检查 dev/local 与 prod 分支、无效本地根不得转 PG。 |
| 2.18.4 | 默认。必传初始化日期，缺参拒绝，无隐式取今天。 |
| 2.18.5 | 顺序。断言四档固定、主键过滤。不提供用户排序。 |
| 2.18.6 | 性能。按第 3 节核实路由耗时、请求次数、并行与超时。 |
| 2.18.7 | 异常。保留原 HTTP 错误和日志，检查无数据与请求失败分开。 |
| 2.18.8 | 展示。核对真实响应、焦点提示、切股、失败隔离和无示例回退。 |

例外白名单：仅本模块以管理员已确认的独立需求补充代替未覆盖本次数据语义的 Figma 更新。模块源切换以单一 real 客户端和可检查的来源标记记录，不新增可切回固定示例的运行开关。其余无例外。

## 5. 编码前审计

2026-12-20 审计通过。对照五项授权、首期接口排除项、实际调用、两端数据和矩阵，未发现需要变更业务决定的问题。逐条检查 2.1–2.17 和 2.18 八条原则，链接、示例 JSON、各档差额、百分比和仓库文档完整性检查均通过。确认旧示例测试对四个固定项目的要求仅适用于变更前，应改验真实模块且保留非目标断言。验收结果另记，审计通过不代替开发和实际回归。

## 6. 验收命令和通过标准

- 根目录 `.venv/bin/python -B -m pytest -q -p no:cacheprovider tests/web/test_wealth_stock_money_flow_api.py tests/web/test_wealth_stock_detail_api.py tests/web/test_wealth_market_watchlist_api.py`。真实路由只替换权限和数据库会话边界。核验主键、字段、时间、正负零、缺行缺列、不可读、真实源净额不等于四项和。隔离样本的输入来源在测试中标注。只读实物核验独立于单元测试。
- `npm --prefix wealth run typecheck`、`npm --prefix wealth run test`、`npm --prefix wealth run build`。在仓库外的临时工作副本运行会写缓存的命令，使用已装依赖。单独运行 `npm --prefix wealth run test -- StockMoneyFlow StockDetailPage` 覆盖核心交互。
- 在隔离应用挂载正式资金路由，以本机只读 DG 2026-12-17 平安银行记录核验，不启动正式 Web。浏览器打开测试应用中的股票详情页，非目标接口使用独立样本，资金请求实际经过 HTTP 和正式查询，核对日期、单位、净额 3587.98、四行、方向、占比、买卖明细、超时提示及控制台和网络。最终验收记录写回本文。不得据此声明线上部署已验收。

## 7. 开发后验收记录

2026-12-20，单日个股资金统计通过开发环境验收。该阶段尚未部署，未修改 DG、生产数据库或其他资金数据集。未增加工程规则。新增独立 GET，未改变股票初始化、日 K、分钟线或自选股的接口。

### 7.1 业务决定与实测

| 决定 | 落点与验证 |
|---|---|
| 只读普通个股资金流向 | [查询](../../../../src/biz/queries/wealth/market/stock_detail/money_flow.py)与 [DG 读取](../../../../src/foundation/clients/local_lake/stock_money_flow_reader.py)投影相同的九项金额。本地请求核对生产 PostgreSQL 只读抽样，见下表。资金不依赖同花顺的空字段。 |
| 净流入独立、四档按净额显示 | [服务](../../../../src/biz/services/wealth/market/stock_detail/money_flow.py)与[路由测试](../../../../tests/web/test_wealth_stock_money_flow_api.py)保留源净流入。平安银行四档差额相加 0.01 万元，页面显示源净流入 +3587.98 万元。 |
| 条形和圆环含义分开 | [面板](../../../src/features/stock-detail/sidebar/StockMoneyFlowPanel.tsx)和[组件测试](../../../src/features/stock-detail/sidebar/StockMoneyFlowPanel.test.tsx)验证服务端比例、缺项和真实零值。平安银行四档条宽约 100%、66.07%、6.81%、27.12%，圆环约 21.13%、29.36%、28.60%、20.91%。 |
| 日期由初始化确定 | [请求控制](../../../src/features/stock-detail/controller/useStockMoneyFlow.ts)和[页面回归](../../../src/pages/stock-detail/StockDetailPage.test.tsx)验证日 K 未返回即可请求资金、切股取消、迟到响应丢弃、切日期重取、切分钟与右栏页签不重取。日 K 的历史加载不更换初始化对象。 |
| 本地和生产分别读取 | [路由装配](../../../../src/app/api/v1/router.py)只注册一次。测试覆盖显式 dev/local、生产、未指定环境、错误根目录和坏文件，无数据与失败分开。生产分支用隔离 SQLite 运行实际 ORM 查询。真实生产库只做只读核对，未在生产 Web 上发请求。 |

以下为 2026-12-17 正式 DG 文件经本地接口读回的结果。每股单独请求一次，按特大单、大单、中单、小单排列，金额均为万元。每股八个买卖额和净流入都与先前同日生产库只读查询一致。耗时为同一进程按表中顺序使用 TestClient 测量的单次值。

| 股票代码 | 源净流入 | 四档净额 | 请求耗时 |
|---|---:|---|---:|
| 000001.SZ | +3587.98 | +7581.34、-5008.90、-516.36、-2056.07 | 350.8 毫秒 |
| 300750.SZ | -46573.39 | -2568.06、-19241.75、+18928.97、+2880.83 | 9.1 毫秒 |
| 600519.SH | +16759.29 | +851.74、-17168.40、+16328.32、-11.66 | 8.5 毫秒 |
| 920023.BJ | 0.00 | 0.00、+195.14、-299.56、+41.84 | 7.7 毫秒 |

### 7.2 执行及边界

- 第 6 节后端命令追加 `tests/architecture/test_subsystem_dependency_matrix.py`，99 项通过，含资金接口 12 项。覆盖认证拒绝、日期和代码必填、精确匹配、部分缺失、全部为零、分母为零、缺行、缺文件、缺列和不可读。框架报告测试客户端和 HTTP 422 常量弃用警告。
- 第 6 节前端定向命令追加 `stockDetailMockAdapter`，36 项通过。全量命令 `npm --prefix wealth run test -- --maxWorkers=4`，199 个文件、1,847 项通过。类型检查、构建通过，构建提示主包超过 500 kB。隔离副本首次缺少外部测试夹具和品牌图片，按仓库原路径补齐后重验通过。
- 接页面前，平安银行 TestClient 首次只读实测 828.5 毫秒。完成后，用隔离 HTTP 应用挂载正式资金路由与构建产物，测试鉴权限定上述日期和平安银行，初始化、K 线、自选股、顶部指数用测试样本。Chromium 在 1240 × 900 视口打开 `/wealth/market/stock/000001.SZ`。最终一次资金 GET 返回 200，浏览器记录 379.6 毫秒。交易日、单位、颜色、四档、圆环、鼠标和键盘明细与示例一致，切换资料再回盘口仍只请求一次，无控制台错误或请求失败。另用人工长金额检查无横向溢出，用挂起的测试请求检查 5 秒超时，只有目标请求被取消，K 线主图保持可见。这些单次测量不代表生产耗时。
- 附加回归 `tests/web/test_wealth_index_detail_xxm_local_routes.py` 中 12 项通过、2 项失败。该文件第 153、233 行请求指数日 K 的 `limit=501`，现行[指数接口](../../../../src/biz/api/wealth/market/index_detail.py#L62)上限 500，返回 400。单独将本次修改的路由装配文件替换为 Git HEAD 原版在隔离进程复跑，同两项仍失败。未修改指数接口、测试或其上限。

<a id="stock-flow-release"></a>

## 8. 生产发布和验收设计

首次发布前只读审计。生产 dev-interface 当时为 `c6b684b8c`，工作区干净，GitHub 与 Gitee 为 `4d120156c`，本次功能提交的父版本为 `564b292d4`。生产到父版本共 21 个提交，其中 12 个尚未推送。除本次功能，快进会带入主要 ETF 历史趋势、资金集中程度、区间排行、放量成本估算、份额净增加日筛选及 DG 等已提交改动。未变更部署脚本、unit、技术指标包或数据库迁移。发布前已核对九项服务及启动入口，均为 active、enabled，Web 两个健康接口返回 200，未登录的初始化请求返回 401。

1. 对本次提交执行 `bash scripts/release-preflight.sh`，复用第 7 节业务回归，检查既有 ETF 改动。仅在合并发布范围获准、远端工作区干净且能快进时推送 dev-interface，核实 GitHub 和 Gitee 均指向本次提交。部署前再次检查生产 SHA、分支、工作区与镜像目标，任何漂移都先核对。
2. 由 goldenshare 用户在生产仓库执行 `RUN_FRONTEND_BUILD=0 RUN_WEALTH_BUILD=1 bash scripts/deploy-systemd.sh dev-interface --platform-only --skip-migration --skip-seed-default-source --skip-seed-moneyflow-multi-source --skip-sync-units --skip-realtime`。依据[入口](../../../../scripts/deploy-systemd.sh)及[分层脚本](../../../../scripts/deploy-layered-systemd.sh)，按已提交源码核验和按需安装技术指标包、安装主工程、在 wealth 执行 npm ci 和构建，执行 daemon-reload，仅重启 Web。跳过运营前端、迁移、两类初始化、unit 同步和其他服务重启。脚本的任务状态协调未传 `--apply`，按 [CLI](../../../../src/cli.py#L817)只预览。禁止改远程受管文件或重载 DG。
3. 正常执行一次发布。核对实际 SHA、服务进程、日志和双健康、登录保护、页面资源及资金显示。以第 7 节的 2026-12-17 样本逐股点查，一次完整对照最多四个单股单日查询，页面自身初始化及主图仍按原请求执行。记录实际使用的登录方式和覆盖范围，未登录 401 不作为正常金额验收。核对无权访问时不泄露金额。线上操作不进行同步、补录或全量读取。
4. 安装、构建和健康检查耗时以实际执行为准。失败或中断立即核对实际提交、已完成步骤、产物和进程，保留现场。继续或回退遵守[发布流程第 6 节](../../../../docs/release/release-process-v1.md)，不自动重复发布、不重置仓库。需要重跑时按完整安装检查、构建、Web 重启及上述验收重新计入开销，现有脚本不提供固定旧版本的原子回滚。

<a id="stock-flow-prod-acceptance"></a>
## 9. 生产验收记录（2026-12-20）

管理员首次部署资金统计版本 `77762a64a` 后，田野的资金接口返回 200，但日 K 预热读到了上市前行情，日 K 接口返回 500，详情页无法正常展示。生产随后发布[日 K 上市日修复 `24043b14e`](../../../../docs/architecture/technical-indicator-read-optimization-low-level-design-v1.md#prod-stock-listing-acceptance)，沿用已部署的财富前端。

管理员在已登录的浏览器中打开[田野（920023.BJ）2026-12-17 详情页](https://wealthworld.com.cn/wealth/market/stock/920023.BJ?tradeDate=2026-12-17)，确认日 K 和右栏资金统计均正常显示。下表为此次访问的 Web 服务日志，耗时只计服务端处理时间。

| 北京时间 | 请求 | HTTP 状态 | 耗时（毫秒） |
| --- | --- | ---: | ---: |
| 07:08:05 | 页面初始化 `page-init` | 200 | 42.18 |
| 07:08:05 | 单日个股资金统计 `money-flow` | 200 | 51.48 |
| 07:08:06 | 前复权日 K `kline`，请求 500 根 | 200 | 1,067.97 |

只读核对生产库普通个股资金流向 `core_serving.equity_moneyflow` 的同股同日记录，源净流入为 0.00 万元，特大单、大单、中单、小单净额依次为 0.00、+195.14、−299.56、+41.84 万元，与 §7.1 一致。净流入直接取源值，四档分别按买入减卖出计算。未登录访问资金统计和日 K 接口均返回 401。
