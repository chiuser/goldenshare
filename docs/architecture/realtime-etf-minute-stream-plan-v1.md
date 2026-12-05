# 主要ETF（国家队）实时行情方案与 LLD v1

2026-12-05 已明确 14 只 ETF 和三日留存范围。方案与 LLD 待评审，ETF 实时分钟尚未开发，源接口和性能待开市核验。原方案创建于 2026-08-24。

[ETF 实时日线维护说明](/Users/congming/github/goldenshare/docs/architecture/realtime-etf-daily-stream-plan-v1.md) · [ETF 实时成交额异动监控方案](/Users/congming/github/goldenshare/docs/ops/ops-etf-realtime-volume-anomaly-monitor-plan-v1.md) · [ETF 实时分钟流 R0B 开市验证](/Users/congming/github/goldenshare/docs/architecture/realtime-etf-minute-r0b-open-market-validation-2026-08-26.md) · [Tushare ETF 实时日线](/Users/congming/github/goldenshare/docs/sources/tushare/ETF专题/0400_ETF实时日线.md) · [Tushare ETF 实时分钟](/Users/congming/github/goldenshare/docs/sources/tushare/ETF专题/0416_ETF实时分钟.md)

## 1. 目标与范围

只请求并保存「主要ETF（国家队）监测」既有名单内的 14 只 ETF 行情。实时日线和五个分钟周期使用同一份名单。交易时段内可以读取名单内逐只、逐周期的行情，收盘后可按日期查询 Redis 内尚未过期的数据。

- **对象**为 [现有名单](/Users/congming/github/goldenshare/config/wealth/major-etf-monitor-codes.json) 的沪市 9 只、深市 5 只。名单用于生成上游请求，禁止全市场通配符和请求后才裁范围。ETF Basic 和 Ops 告警监控池均不决定行情采集范围。
- **周期**为实时日线及 `1MIN/5MIN/15MIN/30MIN/60MIN`。日线逐只保存当天最新可用快照，同日更新同一条。分钟使用源接口提供的各周期已闭合 K 线，逐根留存。
- **三日留存**的拟定口径为北京时间当日和前两个自然日，休市日照常计入。以源行情交易日为分区，在该日期加三个自然日的北京时间 00:00 到期。重试、重启和更新均不顺延。例如 12 月 4 日的行情在 12 月 7 日 00:00 到期。
- **交付顺序**先验收日线源请求收窄和日线留存，再验收五个分钟周期。国家队动作识别、成交额异动算法、告警规则、通知机器人及历史归档改造另行评审。沿用统一实时采集器，不新增服务、业务 API、WebSocket、数据集维护入口或数据库写入链。

## 2. 当前代码与源证据

| 当前链路 | 已核对的行为 | 本阶段影响 |
| --- | --- | --- |
| [配置目录](/Users/congming/github/goldenshare/src/foundation/realtime/config_catalog.py) → [实时配置](/Users/congming/github/goldenshare/src/foundation/realtime/runtime_config.py) → [ETF 实时日线](/Users/congming/github/goldenshare/src/foundation/realtime/etf_rt_daily.py) | `etf_rt_daily` 用沪深两个通配符查询 `rt_etf_k`，默认每 60 秒一次。请求段来自 catalog，运行时校验按请求段数计算预算。 | 从同一名单生成显式请求。配置中心显示实际发出的请求段。 |
| [统一采集器](/Users/congming/github/goldenshare/src/foundation/realtime/collector_service.py) → [Redis](/Users/congming/github/goldenshare/src/foundation/realtime/state_store.py) | 当前保存日线批次、最新批次指针及事件。默认最近 3 批，旧批次会主动清理。股票实时分钟已经接入，ETF 实时分钟尚无 provider、调度和读写实现。 | 日线继续发布现有批次，增加按交易日读写的行情序列。ETF 分钟由统一采集器按闭合时间调度。 |
| [日线 Health](/Users/congming/github/goldenshare/src/ops/queries/realtime_feed_health_query_service.py) → [实时流监控页](/Users/congming/github/goldenshare/frontend/src/pages/ops-realtime-monitor-page.tsx) | 页面写明保存源端完整批次。Health 的 `eligible_etf_count` 是读取时整个 ETF Basic 可请求集合的数量，`eligible_snapshot_count` 是该集合与当前批次的交集数量。 | 保留两字段语义。页面说明改为只采集名单内 ETF，Basic 比例继续明确标作全市场 Basic 命中。采集验收单独核对 14 只的实到与缺失。 |
| [实时 CLI](/Users/congming/github/goldenshare/src/cli_parts/realtime_handlers.py) → [日线后置监控](/Users/congming/github/goldenshare/src/ops/services/etf_realtime_monitor_service.py) | 每个成功的日线批次会触发既有监控。监控按启用池与 ETF Basic 资格求交，从日线批次计算采样。 | 切换前只读比对启用池与 14 只名单。名单外若有已启用配置，记录哪些 ETF 会失去新样本，提交管理员确认。告警记录、池配置、阈值及飞书配置沿用原实现。 |

**日线历史证据。** 2026-06-03 实测上海单只请求需带 `topic=HQ_FND_TICK`，深圳段用空 topic，显式字段须含 `trade_time`。当时沪深通配符合计返回 2,206 行。历史记录验证了单只和通配符，尚缺同市场 9 只、5 只显式批量请求的开市实证。 [日线验证记录](/Users/congming/github/goldenshare/docs/architecture/realtime-etf-daily-stream-plan-v1.md#etf-daily-open-market-validation)

**分钟历史证据。** Tushare 文档说明 `rt_etf_min` 接受逗号分隔的多个代码。2026-08-25 至 2026-08-28 实测的请求是 `ts_code=5*.SH,1*.SZ`、单个 `freq`、显式 `fields=ts_code,freq,time,open,close,high,low,vol,amount`，无 `topic`。每个代码返回对应周期最新一根。实测全市场曾返回 2,325 至 2,332 行，名单内请求的条数、开闭市数据和延迟仍需用固定 14 只验证。 [开市验证](/Users/congming/github/goldenshare/docs/architecture/realtime-etf-minute-r0b-open-market-validation-2026-08-26.md)

## 3. 请求方案

| 数据 | 拟采用的请求 | 开工前核验 |
| --- | --- | --- |
| 实时日线 `rt_etf_k` | 每轮按交易所生成两段候选请求。上海传 9 个明确代码与 `HQ_FND_TICK`，深圳传 5 个明确代码与空 topic。沿用显式日线字段。 | 交易时段用同市场单只作为对照，两段分别验证完整代码串、源返回身份、时间及字段。少回时先区分源发布时间、代码缺失与批量语法不支持。批量方式若不可用，先报告实测请求量和时延，重新评审。 |
| 实时分钟 `rt_etf_min` | 每到一个周期闭合点，将 14 个明确代码组成一个请求，按单个频率传参。 | 验证五个周期都能用同一组 14 个代码。抽查单只与批量身份和字段一致，同一窗口重读结果稳定。分别记录开盘、共同闭合点、午休与收盘的到齐时间。 |

两种请求都以实际发给 Tushare 的代码串为验收依据。响应返回名单外代码时记录源异常，不写入名单外行情。日线批量方式如获验证，每轮仍为 **2 次接口调用**，预期进入保存的代码最多 **14 只**。实际 HTTP 尝试数、源返回量和耗时在同一开市窗口按同口径记录。当前 `TushareHttpClient.call()` 会走共享限速和底层连接重试，配置中心的请求段计数无法反映所有 HTTP 尝试。 [Tushare HTTP client](/Users/congming/github/goldenshare/src/foundation/clients/tushare_client.py)

## 4. 低层设计（LLD）

<a id="etf-realtime-retention-lld"></a>

### 4.1 名单与配置

1. 复用仓库中现有的有序名单。Foundation 配置加载在启动时读取随当前版本发布的文件，校验 14 个唯一沪深代码，以此生成日线请求段和分钟请求代码串。运行时按进程固定名单。Ops 配置中心通过同一 catalog 展示只读范围，前端不维护副本。正式发布前验证服务工作目录与发布产物中能读取同一份文件。
2. 日线沿用 `etf_rt_daily` 的配置存储、版本和受控生效流程。同步核对 `request_segments`、`ts_code_pattern`、预算校验和配置中心详情。三日行情序列的到期规则独立于现有日线快照的 `snapshot_ttl_seconds` 与 `keep_recent_batches`。
3. 分钟纳入统一实时配置和应用版本回报。接口名、名单与五个周期由 catalog 定义。运营侧使用现行发布与重启入口。启用初始值拟为关闭，开市调度、请求超时、重试及共享预算以实际接口核验后评审的值为准。与股票实时流共享采集进程和 HTTP 资源，试跑须核对其延迟。

### 4.2 时间、业务键与 Redis 读写

1. 使用北京时间和 SSE 交易日历。正常日连续竞价分钟终点为 `09:31–11:30` 与 `13:01–15:00`，`09:30` 只进入 1 分钟序列。更长周期分别在每个交易时段内对齐，首根 5 分钟为 `09:31–09:35`，午休没有新根。收盘后允许完成当日最后一个已到期的分钟窗口。
2. 分钟记录以 `trade_date + ts_code + freq + 结束时间` 唯一识别，用源 `time` 定位结束时间，保留 OHLC、成交量和成交额，单位及类型先用实样核对。日线周期用 `D` 表示，每个交易日和代码只占一个位置，保存源 `trade_time` 及日线字段。源时间较晚的有效快照更新该条，源时间相同按批次接收顺序更新。上游若返回上一交易日的快照，原日线批次仍按现行合同处理，三日序列不把它写成今天的行情。
3. Redis 单独建立按「交易日、ETF 代码、周期」定位的行情 Hash。分钟字段用结束时间，日线固定一个字段。使用现有 Redis 连接和事务，在同次写入设定该日固定到期时刻。内部读者按指定日期、代码、周期取有界序列并按时间排序，最新时间及根数由已存数据得出。读取已过期日期返回空结果，失败后重试同一根不增加条数。
4. Redis 日线原批次先按现有流程发布。时间序列写入有独立错误记录，失败不回滚已发布批次或阻断既有监控调用。分钟响应校验交易日、频率、结束时间、代码和同响应唯一性。名单内逐只写入有效闭合 K 线，完整状态只在目标窗口全部应有记录到齐时发布。旧窗口行、缺行与重复键须能定位，不生成 0 值行情。状态上报失败不影响已经保存的行情。

### 4.3 调度、失败和重启

1. 日线沿用原有轮询。任一交易所请求出错时继续遵守现有批次发布规则。若响应未覆盖全部 14 只，记录实际到达及缺失代码。盘中数据正常时以最新值更新当日一条日线，最后快照时间如实保留。
2. 分钟只在对应周期到期时请求。共同到期按 `1MIN、5MIN、15MIN、30MIN、60MIN` 排队，一轮只领取一个到期分钟频率，保留日线和股票采集执行机会。使用现有 lease 和限速机制约束并发。调度重试在截止时间内排队，单次尝试只计一次真实 HTTP 请求，不叠加 transport 自动重试。
3. 每次写前核对目标窗口与数据身份，迟到响应按源时间归属。重启从 Redis 已写记录恢复当前仍可获取的窗口，已完整的窗口不重新请求。源端只返最新一根，错过且源已前进的窗口记为缺口。从已发布的 ETF 历史分钟行情按同代码、频率和时间核对缺口。盘中或历史补拉另行确定接口、权限和请求预算。
4. 生效前对照启用的告警对象与新范围。名单版本随发布核验，旧批次按原有清理流程过期。检查新代码启动、配置应用、首个日线批次和分钟序列的身份与范围，再执行收盘对账。

### 4.4 容量、请求数与验收成本

以下为正常完整交易日、14 只均有有效观测的推导值。停牌、合法空响应和源数据缺失须分别说明，实际记录数允许随有效数据减少。

| 周期 | 每只每日 | 14 只每日 |
| --- | ---: | ---: |
| 日线 `D` | 1 | 14 |
| `1MIN` | 241 | 3,374 |
| `5MIN` | 48 | 672 |
| `15MIN` | 16 | 224 |
| `30MIN` | 8 | 112 |
| `60MIN` | 4 | 56 |
| 合计 | 318 | 4,452 |

- 三个自然日都开市且数据齐全时，共 `4,452 × 3 = 13,356` 条行情，分布在 `14 × 6 × 3 = 252` 份序列，未计现有短期批次与运行观测。字节数以隔离 Redis 使用实际响应字段测量，报告序列开销、现有批次、峰值及到期回收，不能由根数直接推断。
- 分钟每窗口一次 14 只批量调用的首次请求数是 `241 + 48 + 16 + 8 + 4 = 317` 次/正常交易日。共同闭合点有 5 个频率待调度。另计日线 `每轮实际请求段数 × 当天实际轮次`、源接口重试与核验请求。日线和分钟都对比实测源行数、HTTP 尝试数以及从请求到 Redis 可读的耗时。
- 重启校验按当前待处理周期检查现有 Redis 记录，只续采未完成且仍在当前源窗口内的部分。最后验收需读取 1 个完整日 84 份序列、最多 4,452 条行情和对应来源证据。三日到期验证在隔离环境跨日期读回，运行成本包含提前读回、到期和重复写入。历史数据样本与源批次按 14 只、指定日期和频率限制范围。
- 原开市验证普通请求约 0.5–0.8 秒，观测最大 4.449 秒。旧名单在共同闭合点或收盘曾需要 35–46 秒到齐。历史曾提出闭合后 +15/+30/+45 秒尝试、+55 秒截止、每窗最多 3 次、8 秒请求墙钟、70 秒 lease 与 20 次/分钟的初始源预算。这些是旧候选值；用 14 只、现有共享调用链重测后，评审初次请求、重试、重启和同刻多个频率的可行预算再编码。

### 4.5 测试与验收

| 验收项目 | 正向与反向证据 |
| --- | --- |
| 源端范围及配置 | 两个接口每次的出站请求代码都是名单子集，各自一个完成的采集窗口覆盖 14 只。注入名单外代码、通配符、重复代码、缺少交易所后缀与缺配置样本，确认不会扩大请求范围。配置页锁定的请求段、采集器实际使用的参数与日志一致。 |
| 交易时间及数据身份 | 有界源样本覆盖 `09:30`、午休前后、共同闭合和 `15:00`。核对错日、错频、源端旧窗口、部分代码迟到和同响应重复键。正常分时及部分迟到可继续保存各自已闭合行情。 |
| 留存和恢复 | 日线新快照覆盖旧值，分钟重复投递只占一根，写入后重启保持已存数据。验证跨午夜、跨周末、三日到期和接近过期时补写，过期日不会重新出现。Redis 故障后的重启仅续采源仍能取得的窗口，缺口可定位。 |
| 消费者和失败隔离 | 延续日线批次触发原监控，测试名单内正常行情、缺行情和归档序列写失败的情况。核对日线 Health 及配置页面，Basic 命中分母仍来自 Basic。确认股票实时流调度、原告警计算及通知投递回归稳定。 |
| 隔离与生产确认 | 使用隔离 Redis 先对账各周期条数、时间和 OHLC、成交量、成交额，并检查过期是否按北京时间生效。获准启用后验收一个完整交易日，以实际请求参数、记录数、源数据与既有采集延迟为证据。 |

现有回归入口为 `tests/test_realtime_etf_rt_daily.py`、`tests/test_realtime_runtime_config.py`、`tests/test_realtime_collector_service.py`、`tests/test_realtime_state_store.py`、`tests/web/test_ops_realtime_config_api.py`、`tests/web/test_realtime_api.py` 和 `tests/web/test_etf_realtime_monitor_service.py`。定向覆盖配置与监控页面测试。新分钟合同和 Redis 过期行为增加针对性用例，金样本以源实际输出和独立时点推算为依据。

## 5. 评审前的证据与边界

本轮用 CodeGraph 沿日线 provider、运行配置、统一采集器、Redis 与 Ops 读侧核对实现，并检查了固定名单的现有加载位置。这次只更新文档，未发起新的 Tushare 请求、容量试写或运行采集器。待补证据为日线两个交易所显式多代码请求、分钟 14 只批量结果和完整时间边界、共享客户端下的请求和耗时预算、三日容量与现有告警池对账。

2026-08 的源端实测与 2026-09 的旧池退场记录保留作历史依据。原全市场通配符、依赖旧 ETF 激活池的生产范围和容量估算在本阶段不使用。用户范围已明确，须完成源接口核验和低层设计评审后推进开发。
