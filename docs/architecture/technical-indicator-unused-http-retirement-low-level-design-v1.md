# 股票分钟独立接口与通用行情旧接口清退 LLD

2026-12-02。配套 [清退方案](technical-indicator-unused-http-retirement-plan-v1.md)。接口清单和阶段目标以方案为准。

## 1. 开工审计

- 用 CodeGraph `codegraph_explore` 和实际请求、符号引用核对两组路径。股票页的 `fetchStockMinuteChart()` 只请求 `/stock-detail/minutes`。App 分别挂载股票和指数的分钟路由。股票旧独立指标只在测试、历史 DG 验收脚本中有调用，股票旧独立九转只在测试有调用。指数独立分钟指标由主图调用，独立分钟九转由技术面调用。
- Quote 两个旧路由分别是 `QuoteQueryService.build_page_init()`、`build_kline()` 的唯一产品入口。运营前端仍请求 `/api/v1/market/trade-calendar`，经 `src/biz/api/market.py` 调用同一类的 `build_trade_calendar()`。`related-info` 调用 `resolve_instrument()`、`build_related_info()` 及 `_load_concepts()`，`announcements` 调用 `build_announcements_placeholder()`。代码和合同中无从 Wealth 入口回调这两条通用路由的分支。
- 旧 Quote 周月线接口被部分真实 PostgreSQL 测试用作交付读回。去掉旧接口前，要把交付验证改为读取实际写入的服务表。它们承担的取消、恢复、撤回、数据保护、前后复权值校验要继续执行。
- 本地和 Prod 隔离候选均可开发。仓库外调用的证据只影响正式切换。新发现的在用入口须核对后再决定该入口的发布。

## 2. 阶段 1 — 股票分钟

| 路径 | 修改范围及依赖 |
| --- | --- |
| `src/app/api/v1/router.py` | 在 `_include_local_minute_router()` 去掉股票独立九转挂载，保留股票合并路由与两条指数独立路由。 |
| `src/biz/api/wealth/market/stock_detail_minute_nine_turn.py`、`stock_detail_minutes.py`、`nine_turn_query_params.py` | 删除股票独立九转模块、`get_stock_minute_indicators()`、`parse_stock_nine_turn_freq()`。保留 `get_stock_minute_bars()` 的参数、权限及错误映射；保留指数的公共解析函数。 |
| `src/app/dependencies/stock_minute_technical_indicators.py` | `run_stock_minute_page()` 去掉仅供旧接口使用的 `output`、`session` 和独立读取分支，继续用 `read_chart()` 和原运行预算、取消、响应体限制。 |
| `src/biz/queries/wealth/market/stock_detail_minutes/` | `StockMinuteQueryService` 去掉 `read_indicators()`。`StockMinuteCalculationReader` 只接受股票合并页，保留 bars 游标、支持的九转周期、原来的 `CalculationRequest` 和事实组装。 |
| `src/biz/queries/wealth/market/stock_minute_nine_turn/`、`src/biz/services/wealth/market/nine_turn/stock_minute_nine_turn_response.py` | 删除独立读法、证券查询及其专用错误类。原 `to_response()` 移至股票分钟九转组装函数，供 `read_chart()` 调用，日期、标记、调试字段及嵌套游标的值保持一致。组装只接收已读行情及查数时间，直接复用现有九转响应规则。 |
| `src/biz/schemas/wealth/market/stock_detail_minutes.py` | 仅删 `StockMinuteIndicatorsResponseDto`，保留合并页使用的指标行类型。 |

隔离验收用实际应用路由覆盖本地分钟开启和 Prod，核对旧地址 404 与 OpenAPI。将 `tests/web/test_stock_detail_minutes_api.py` 中直接测旧地址的断言删掉，保留合并页的同批行情、指标、短周期、游标、取消与错误用例。原独立股票九转测试退场，指数九转和分钟接口组单独回归。区别于旧独立接口，合并页的 `nineTurn` 组装继续执行。

## 3. 阶段 2 — 通用行情

| 路径 | 修改范围及依赖 |
| --- | --- |
| `src/biz/api/quote.py` | 删除 `get_quote_detail_page_init()`、`get_quote_detail_kline()` 及仅供它们使用的导入。保留相关信息、公告及路由挂载。 |
| `src/biz/queries/quote_query_service.py` | 删除 `build_page_init()`、`build_kline()` 及两者独有的价格概要、日周月行情、技术因子覆盖、业务侧指标及格式转换。保留 `resolve_instrument()`、`build_related_info()`、`_load_concepts()`、`build_announcements_placeholder()`、`build_trade_calendar()` 和 `ResolvedInstrument` 身份字段。 |
| `src/biz/schemas/quote.py` | 清理两份旧回包及专用的证券、价格、图表默认值、K 线行和分页结构。交易日历、相关信息和公告 DTO 保留。模型、服务表、Serving Light 和公共配置均由自身专题管理。 |
| `tests/web/test_quote_api.py` | 保留交易日历和适用的鉴权覆盖，新增旧地址退场断言，补断言相关信息和公告仍可访问。 |
| `tests/test_stock_period_adj_p2_pg.py`、`tests/test_stock_period_adj_p4_integration.py` | 去掉仅属于旧接口的月线分页验证；保留临时 PostgreSQL 的实际服务表读回，核对证券、周期、日期、前后复权、撤回、恢复及重放。Wealth 股票周月线的 API 行为用现行测试回归。 |
| `tests/integration/test_quote_qfq_parity_with_pro_bar.py` | 删除只测旧查询的手工源端对照，使用现行股票日线既有复权回归判断仍在用的路径。 |
| `docs/platform/quote-detail-api-spec-v1.md`、来源审计 HTML、`docs/release/release-process-v1.md` | 标明两个旧地址的候选状态，保留历史合同。发布验收引用现行保留接口和旧路径退出条件。 |
| `docs/architecture/core-serving-light-design-v1.md`、股票分钟和读取优化 LLD | 标明旧通用行情读法作为历史记录。替换已经删除的独立股票分钟测试链接，保留原验收口径与结论。 |

隔离验收用实际 App 补查本地和 Prod 两组 OpenAPI 和四条旧路径的 HTTP 404。交易日历成功和鉴权、保留的 Quote 接口、Wealth 股票与指数日／周／月及分钟行为分别复核。任何阶段异常先对照保留路径，修复后只重跑受影响组；测试全过程使用临时文件和隔离数据库，无正式行情、源接口和任务提交。

## 4. 阶段 3 — 正式核验及回退

- 用现有只读运维通道查发布前访问记录。Prod 首先用最近一个已有记录的 Web 发布启动时刻（2026-11-30 20:29 北京时间）到核验时的实际访问日志，匹配两个 Quote 精确路径，剔除查询串，记录日志覆盖、方法、状态与命中数。沿用原九转退场核验的当前文件和至多两份轮转文件、每个配置日志路径最多 32 MiB；若有截断或权限失败，实际窗口列入记录。重复日志来源分别计数。股票分钟只挂本地，在本机旧运行日志可用时同样核对精确路径。未证实日志范围时如实记录证据边界。
- 正式部署使用相应环境的现有 Web 发布流程。发布前记录当前运行提交及可恢复版本，明确前端静态产物沿用当前版本，数据、DG 和调度均保持原操作。正式检查采用一次 OpenAPI，加每条适用旧地址一次无参数 GET：本地最多 5 次，Prod 最多 3 次。无参旧路由及 OpenAPI 不读行情。失败保存已发请求及证据，核对部署和访问边界后只补发未完成的检查；已耗尽的请求需另行确认。
- 出现已知消费者失效、仍挂旧地址或保留入口异常时先停止后续切换。记录问题和候选 SHA，按正式运行手册恢复此前确认的 Web 版本，再查服务状态和受影响接口。避免用追踪分支的普通部署脚本冒充固定 SHA 回退。

## 5. 执行记录

- 开工前隔离基线 70 项通过。两份文档与当前挂载、调用及测试引用核对一致，阶段 1 可开工。
- 阶段 1 隔离回归 88 项通过。实际分钟挂载函数在本地启用配置下移除两条旧地址，两路实测 404；本地合并接口及指数分钟接口继续通过原合同。生产源码中的独立股票分钟读取分支、旧接口函数、旧 DTO 和专用错误类型已清零。阶段 2 可开工。
- 阶段 1 最终复核 93 项通过，包含实际分钟回包的九转标记、游标及共用执行器取消测试。新增标记用例最初把取数窗口前的一根计入预期。用同一临时 Parquet 行情对照原提交和候选，整个回包逐字段相同，按实际窗口手工核对收盘价 15 高于往前第 4 根的 11，14:00 标记为向上第 1 根。
- 阶段 2 隔离回归 212 项通过，其中非 PostgreSQL 回归 139 项，股票 Prod 日线隔离回归 3 项，股票周月线交付与指数 Prod/本地 K 线 PostgreSQL 回归 70 项。首次运行的三个股票 Prod 日线用例因沙箱禁止绑定回环端口未执行到业务断言，获准用临时集群重跑后已通过。对实际 App 的 OpenAPI 路径集合逐项对照，本地只少 4 条、另 258 条路径相同，Prod 只少 2 条、另 243 条路径相同。候选两种配置的四条旧地址实测返回 404。交易日历、相关信息、公告以及其余独立指数分钟入口通过回归。独立对比源码确认保留的两个 Quote 路由函数和五个查询方法实现一致。
- 阶段 3 发布前 Prod 只读核验已采集。2026-11-30 20:29 至 2026-12-02 11:30，北京时间，Nginx 当前及两份轮转日志未截断，窗口内共 2,879 条访问（74 + 1,886 + 919），两条 Quote 旧路径各 0 次。Web 日志精确匹配也无结果。只汇总日志，生产业务请求、数据库查询与 DG 读取均为零。
- 2026-12-02 发布前复核时，Prod Web 在运行，工作目录为 `/opt/goldenshare/goldenshare`，提交为 `1ef833185`，进程自 2026-11-30 20:29 运行。本机原 Web 将日志输出到启动终端，未取得可回溯的访问记录。管理员将负责正式发布，发布后按 §4 验收。

<a id="prod-retirement-acceptance"></a>

### 5.1 Prod 发布后验收（2026-12-02）

管理员完成发布。Prod 工作目录于北京时间 11:56:55 更新到 `d99ba98d66dfd9de214401f59edc1ce26eca2d86`，`goldenshare-web.service` 于 11:58:12 在该目录启动。核验时服务为 `active/running`，两个路由文件与该提交一致。

北京时间 21:42 经公网入口发出 3 次无参 GET，无重试。结果如下。

| 访问路径 | 实际结果 |
| --- | --- |
| `/api/openapi.json` | HTTP 200，返回 243 条路径，与隔离 Prod 候选数量一致。两条旧 Quote 路径均已移除。相关信息、公告、交易日历和股票及指数日 K 路径均在。 |
| `/api/v1/quote/detail/page-init` | 应用返回 JSON HTTP 404。 |
| `/api/v1/quote/detail/kline` | 应用返回 JSON HTTP 404。 |

Prod 正式退场验收通过。保留入口本轮只核对 OpenAPI 注册，业务行为沿用阶段 2 隔离回归。股票分钟两条旧地址已通过本地配置的隔离验收，本轮未验证本机运行中的 Web。生产行情、数据库和 DG 请求均为零。
