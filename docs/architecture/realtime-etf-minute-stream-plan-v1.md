# 主要ETF（国家队）实时行情方案与 LLD v1

2026-12-06 更新。原 ETF 实时日线已在生产暂停。新版范围为 14 只 ETF 的五个分钟周期和 Redis 三日留存。ETF 实时分钟尚未开发，源接口和性能待开市核验。原方案创建于 2026-08-24。

[ETF 实时日线维护说明](/Users/congming/github/goldenshare/docs/architecture/realtime-etf-daily-stream-plan-v1.md) · [ETF 实时成交额异动监控方案](/Users/congming/github/goldenshare/docs/ops/ops-etf-realtime-volume-anomaly-monitor-plan-v1.md) · [ETF 实时分钟流 R0B 开市验证](/Users/congming/github/goldenshare/docs/architecture/realtime-etf-minute-r0b-open-market-validation-2026-08-26.md) · [Tushare ETF 实时日线](/Users/congming/github/goldenshare/docs/sources/tushare/ETF专题/0400_ETF实时日线.md) · [Tushare ETF 实时分钟](/Users/congming/github/goldenshare/docs/sources/tushare/ETF专题/0416_ETF实时分钟.md)

## 1. 目标与范围

只请求并保存「主要ETF（国家队）监测」既有名单内的 14 只 ETF 实时分钟行情。交易时段内可以读取逐只、逐周期的行情，收盘后可按日期查询 Redis 内尚未过期的数据。原 ETF 实时日线独立暂停，生产状态见 [ETF 实时日线维护说明](/Users/congming/github/goldenshare/docs/architecture/realtime-etf-daily-stream-plan-v1.md#etf-rt-daily-pause)。

- **对象**为 [现有名单](/Users/congming/github/goldenshare/config/wealth/major-etf-monitor-codes.json) 的沪市 9 只、深市 5 只。名单用于生成上游请求，禁止全市场通配符和请求后才裁范围。ETF Basic 和 Ops 告警监控池均不决定行情采集范围。
- **周期**为 `1MIN/5MIN/15MIN/30MIN/60MIN`。使用源接口提供的各周期已闭合 K 线，逐根留存。
- **三日留存**的拟定口径为北京时间当日和前两个自然日，休市日照常计入。以源行情交易日为分区，在该日期加三个自然日的北京时间 00:00 到期。重试、重启和更新均不顺延。例如 12 月 4 日的行情在 12 月 7 日 00:00 到期。
- **交付顺序**先核验固定名单在开市时的五个分钟周期，再验收 Redis 三日留存，供 1 分钟异动判断和飞书通知消费。沿用统一实时采集器，不新增服务、业务 API、WebSocket、数据集维护入口或数据库写入链。

## 2. 当前代码与源证据

| 当前链路 | 已核对的行为 | 本阶段影响 |
| --- | --- | --- |
| [统一采集器](/Users/congming/github/goldenshare/src/foundation/realtime/collector_service.py) → [Redis](/Users/congming/github/goldenshare/src/foundation/realtime/state_store.py) | 采集器支持股票实时日线、股票实时分钟和 ETF 实时日线。ETF 实时分钟尚无 provider、调度和读写实现。 | ETF 分钟按闭合时间调度，增加独立的按交易日读写序列。 |
| [ETF 实时日线](/Users/congming/github/goldenshare/src/foundation/realtime/etf_rt_daily.py) 与 [手工分钟归档](/Users/congming/github/goldenshare/src/ops/services/etf_realtime_minute_archive_service.py) | 原配置按两段通配符请求 `rt_etf_k`。手工归档读取 Redis 日线快照计算差值。 | 保留历史查询和原有归档入口。新版行情及异动判断直接取闭合分钟线。 |

**日线历史证据。** 2026-06-03 实测上海单只请求需带 `topic=HQ_FND_TICK`，深圳段用空 topic，显式字段须含 `trade_time`。当时沪深通配符合计返回 2,206 行。历史记录验证了单只和通配符，尚缺同市场 9 只、5 只显式批量请求的开市实证。 [日线验证记录](/Users/congming/github/goldenshare/docs/architecture/realtime-etf-daily-stream-plan-v1.md#etf-daily-open-market-validation)

**分钟历史证据。** Tushare 文档说明 `rt_etf_min` 接受逗号分隔的多个代码。2026-08-25 至 2026-08-28 实测的请求是 `ts_code=5*.SH,1*.SZ`、单个 `freq`、显式 `fields=ts_code,freq,time,open,close,high,low,vol,amount`，无 `topic`。每个代码返回对应周期最新一根。实测全市场曾返回 2,325 至 2,332 行，名单内请求的条数、开闭市数据和延迟仍需用固定 14 只验证。 [开市验证](/Users/congming/github/goldenshare/docs/architecture/realtime-etf-minute-r0b-open-market-validation-2026-08-26.md)

## 3. 请求方案

| 数据 | 拟采用的请求 | 开工前核验 |
| --- | --- | --- |
| 实时分钟 `rt_etf_min` | 每到一个周期闭合点，将 14 个明确代码组成一个请求，按单个频率传参。 | 验证五个周期都能用同一组 14 个代码。抽查单只与批量身份和字段一致，同一窗口重读结果稳定。分别记录开盘、共同闭合点、午休与收盘的到齐时间。 |

以实际发给 Tushare 的代码串为验收依据。响应返回名单外代码时记录源异常，不写入名单外行情。实际 HTTP 尝试数、源返回量和耗时在同一开市窗口按同口径记录。当前 `TushareHttpClient.call()` 会走共享限速和底层连接重试，配置中心的请求段计数无法反映所有 HTTP 尝试。 [Tushare HTTP client](/Users/congming/github/goldenshare/src/foundation/clients/tushare_client.py)

## 4. 低层设计（LLD）

<a id="etf-realtime-retention-lld"></a>

### 4.1 名单与配置

1. Foundation 启动时读取随版本发布的现有有序名单，校验 14 个唯一沪深代码，生成分钟请求代码串。运行时按进程固定名单。Ops 配置中心通过同一 catalog 展示只读范围，前端不维护副本。正式发布前验证服务工作目录与发布产物中能读取同一份文件。
2. ETF 分钟独立于 `etf_rt_daily` 的启停及日线批次留存。分钟纳入统一实时配置和应用版本回报，接口名、名单与五个周期由 catalog 定义。运营侧使用现行发布与重启入口。启用初始值拟为关闭，开市调度、请求超时、重试及共享预算以实际接口核验后评审的值为准。与股票实时流共享采集进程和 HTTP 资源，试跑须核对其延迟。

### 4.2 时间、业务键与 Redis 读写

1. 使用北京时间和 SSE 交易日历。正常日连续竞价分钟终点为 `09:31–11:30` 与 `13:01–15:00`，`09:30` 只进入 1 分钟序列。更长周期分别在每个交易时段内对齐，首根 5 分钟为 `09:31–09:35`，午休没有新根。收盘后允许完成当日最后一个已到期的分钟窗口。
2. 分钟记录以 `trade_date + ts_code + freq + 结束时间` 唯一识别，用源 `time` 定位结束时间，保留 OHLC、成交量和成交额，单位及类型先用实样核对。
3. Redis 单独建立按「交易日、ETF 代码、周期」定位的行情 Hash，字段用结束时间。使用现有 Redis 连接和事务，在同次写入设定该日固定到期时刻。内部读者按指定日期、代码、周期取有界序列并按时间排序，最新时间及根数由已存数据得出。读取已过期日期返回空结果，失败后重试同一根不增加条数。
4. 分钟响应校验交易日、频率、结束时间、代码和同响应唯一性。名单内逐只写入有效闭合 K 线，完整状态只在目标窗口全部应有记录到齐时发布。旧窗口行、缺行与重复键须能定位，不生成 0 值行情。状态上报失败不影响已经保存的行情。

### 4.3 调度、失败和重启

1. 分钟只在对应周期到期时请求。共同到期按 `1MIN、5MIN、15MIN、30MIN、60MIN` 排队，一轮只领取一个到期分钟频率，保留股票采集执行机会。使用现有 lease 和限速机制约束并发。初次请求、重试和截止时间由开市实测确定。调度重试按真实 HTTP 尝试计数，避免同时触发底层自动重试。
2. 每次写前核对目标窗口与数据身份，迟到响应按源时间归属。重启从 Redis 已写记录恢复当前仍可获取的窗口，已完整的窗口不重新请求。源端只返最新一根，错过且源已前进的窗口记为缺口。从已发布的 ETF 历史分钟行情按同代码、频率和时间核对缺口。盘中或历史补拉另行确定接口、权限和请求预算。
3. 启用前验证名单、配置应用状态和首个分钟窗口的身份与范围，收盘后对账各周期。旧日线批次沿用现有到期规则。

### 4.4 容量、请求数与验收成本

以下为正常完整交易日、14 只均有有效观测的推导值。停牌、合法空响应和源数据缺失须分别说明，实际记录数允许随有效数据减少。

| 周期 | 每只每日 | 14 只每日 |
| --- | ---: | ---: |
| `1MIN` | 241 | 3,374 |
| `5MIN` | 48 | 672 |
| `15MIN` | 16 | 224 |
| `30MIN` | 8 | 112 |
| `60MIN` | 4 | 56 |
| 合计 | 317 | 4,438 |

- 三个自然日都开市且数据齐全时，共 `4,438 × 3 = 13,314` 根 K 线，分布在 `14 × 5 × 3 = 210` 份序列。字节数以隔离 Redis 使用实际响应字段测量，记录序列开销、峰值及到期回收。
- 每窗口一次 14 只批量调用，首次请求数是 `241 + 48 + 16 + 8 + 4 = 317` 次/正常交易日。共同闭合点有 5 个频率待调度。重试和核验请求另计。实测源行数、HTTP 尝试数和从请求到 Redis 可读的耗时。
- 重启校验按当前待处理周期检查现有 Redis 记录，只续采未完成且仍在当前源窗口内的部分。最后验收读取 1 个完整日 `14 × 5 = 70` 份序列、最多 4,438 根 K 线和对应来源证据。三日到期验证在隔离环境跨日期读回，运行成本包含提前读回、到期和重复写入。历史数据样本与源批次按 14 只、指定日期和频率限制范围。
- 原开市验证普通请求约 0.5–0.8 秒，观测最大 4.449 秒。旧名单在共同闭合点或收盘曾需要 35–46 秒到齐。历史曾提出闭合后 +15/+30/+45 秒尝试、+55 秒截止、每窗最多 3 次、8 秒请求墙钟、70 秒 lease 与 20 次/分钟的初始源预算。这些是旧候选值；用 14 只、现有共享调用链重测后，评审初次请求、重试、重启和同刻多个频率的可行预算再编码。

### 4.5 测试与验收

| 验收项目 | 正向与反向证据 |
| --- | --- |
| 源端范围及配置 | `rt_etf_min` 每次按明确名单请求，窗口齐备时覆盖 14 只。注入名单外代码、通配符、重复代码、缺少交易所后缀与缺配置样本，确认请求范围。配置页名单、采集器实际使用的参数与日志一致。 |
| 交易时间及数据身份 | 有界源样本覆盖 `09:30`、午休前后、共同闭合和 `15:00`。核对错日、错频、源端旧窗口、部分代码迟到和同响应重复键。正常分时及部分迟到可继续保存各自已闭合行情。 |
| 留存和恢复 | 分钟重复投递只占一根，写入后重启保持已存数据。验证跨午夜、跨周末、三日到期和接近过期时补写，过期日不会重新出现。Redis 故障后的重启仅续采源仍能取得的窗口，缺口可定位。 |
| 消费者和失败隔离 | 在 ETF 实时日线关闭时核对分钟行情发布和监控读取。测试名单内正常行情、缺行情和序列写入失败，确认已启用的股票实时流继续调度，既有历史告警仍可查。 |
| 隔离与生产确认 | 使用隔离 Redis 先对账各周期条数、时间和 OHLC、成交量、成交额，并检查过期是否按北京时间生效。获准启用后验收一个完整交易日，以实际请求参数、记录数、源数据与既有采集延迟为证据。 |

现有回归入口为 `tests/test_realtime_etf_rt_daily.py`、`tests/test_realtime_runtime_config.py`、`tests/test_realtime_collector_service.py`、`tests/test_realtime_state_store.py`、`tests/web/test_ops_realtime_config_api.py`、`tests/web/test_realtime_api.py` 和 `tests/web/test_etf_realtime_minute_archive_service.py`。定向覆盖配置与监控页面测试。新分钟合同和 Redis 过期行为增加针对性用例，金样本以源实际输出和独立时点推算为依据。

## 5. 评审前的证据与边界

本方案评审前已用 CodeGraph 沿现行 provider、运行配置、统一采集器、Redis 与 Ops 读侧核对实现，并检查了固定名单的现有加载位置。待补证据为分钟 14 只批量结果和完整时间边界、共享客户端下的请求和耗时预算、三日容量与过期验证。

2026-08 的源端实测与 2026-09 的旧池退场记录保留作历史依据。原全市场通配符、依赖旧 ETF 激活池的生产范围和容量估算在本阶段不使用。用户范围已明确，须完成源接口核验和低层设计评审后推进开发。
