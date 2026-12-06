# 主要 ETF（国家队）实时分钟行情方案与 LLD v1

2026-12-06 开发准入复审稿。ETF 实时日线已在生产暂停，开发先暂停至本稿评审完成。下文新增代码、配置和 Redis 合同为拟议实现。历史源站实测提供离线依据，固定 14 只的真实响应和调度参数待开市验证。

[日线暂停记录](/Users/congming/github/goldenshare/docs/architecture/realtime-etf-daily-stream-plan-v1.md#etf-rt-daily-pause) · [监控业务方案](/Users/congming/github/goldenshare/docs/ops/ops-etf-realtime-volume-anomaly-monitor-plan-v1.md) · [监控 LLD](/Users/congming/github/goldenshare/docs/ops/ops-etf-realtime-volume-anomaly-monitor-low-level-design-v1.md) · [历史开市实测](/Users/congming/github/goldenshare/docs/architecture/realtime-etf-minute-r0b-open-market-validation-2026-08-26.md)

## 1. 交付范围和现有代码

从[固定名单](/Users/congming/github/goldenshare/config/wealth/major-etf-monitor-codes.json)取沪市 9 只、深市 5 只。五个周期分别请求 Tushare 最新一根已闭合分钟 K 线。Redis 按北京时间保留当日和前两个自然日，休市日照常计入。交易日 D 的数据固定在 D 加三天的北京时间 00:00 到期，例如 12 月 4 日的数据于 12 月 7 日 00:00 到期。重试和更新沿用同一到期时刻。

ETF 分钟接入统一采集器，Foundation 内部读入口交付行情。ETF 实时日线、ETF Basic、Ops 监控池、手工归档、旧告警、Wealth 查询和 ETF 历史数据维护沿用各自合同。阶段 1 的持久化范围仅含既有配置表的新对象及独立 Redis 行情键。业务 HTTP API、WebSocket、DatasetDefinition 及 TaskRun 均在阶段范围之外。收盘将本功能实际采到的五周期分钟证据交给[独立 Ops 归档](/Users/congming/github/goldenshare/docs/ops/ops-etf-realtime-volume-anomaly-monitor-low-level-design-v1.md#etf-monitor-eod-archive)，在 PostgreSQL HDD 上留存。采集器通过内部读接口提供数据和缺口，日终流程负责数据库写入。

| 当前代码依据 | 复审结果 |
| --- | --- |
| [统一采集器](/Users/congming/github/goldenshare/src/foundation/realtime/collector_service.py)、[交易日历](/Users/congming/github/goldenshare/src/foundation/realtime/market_clock.py) | 现行采集按启动后的间隔排程，同步依次执行。可复用交易日历，午休和收盘后的最后一根由 ETF 窗口规则处理。 |
| [运行配置](/Users/congming/github/goldenshare/src/foundation/realtime/runtime_config.py)、[初始化](/Users/congming/github/goldenshare/src/foundation/realtime/runtime_config_seed_service.py)、[配置中心](/Users/congming/github/goldenshare/src/ops/services/realtime_config_service.py) | 当前三条配置均必需，缺行影响采集器和配置中心。初始化入口可只补缺行。 |
| [Tushare 客户端](/Users/congming/github/goldenshare/src/foundation/clients/tushare_client.py)、[有界调用](/Users/congming/github/goldenshare/src/foundation/clients/bounded_tushare_call.py) | 普通调用有连接和读取重试。已有有界调用禁止内部重试和重定向，但会启动子进程、按字节限制读取，通用路径会把小数转成二进制浮点。ETF 路径需独立响应合同并实测组装、限流、进程和 HTTP 耗时。 |
| [Redis 状态存储](/Users/congming/github/goldenshare/src/foundation/realtime/state_store.py) | 现有快照按批次写入、相对 TTL 和最近批数清理。可复用连接。现有 lease 释放分两步，新行情提交和释放须原子核对所有权。 |

## 2. 代码落点和调用顺序

<a id="etf-realtime-retention-lld"></a>

| 文件或消费者 | 拟实施职责 |
| --- | --- |
| `src/foundation/realtime/etf_rt_min.py` | 生成收盘窗口、实现请求 provider、行归一和 `EtfRtMinCollector`。provider 返回源行，collector 负责窗口选择和提交。 |
| `src/foundation/realtime/etf_rt_min_store.py` | 使用统一连接装配，集中定义独立行情键、窗口状态、原子写入、到期和有界读取。 |
| [统一采集器](/Users/congming/github/goldenshare/src/foundation/realtime/collector_service.py)、[CLI](/Users/congming/github/goldenshare/src/cli_parts/realtime_handlers.py) | 依原顺序处理现有流，随后最多处理一个到期 ETF 分钟窗口，ETF 下一到期时点计入循环休眠。 |
| [配置目录](/Users/congming/github/goldenshare/src/foundation/realtime/config_catalog.py)、[运行配置](/Users/congming/github/goldenshare/src/foundation/realtime/runtime_config.py)、[初始化](/Users/congming/github/goldenshare/src/foundation/realtime/runtime_config_seed_service.py)、[版本回报](/Users/congming/github/goldenshare/src/foundation/realtime/config_apply_state.py) | 增加第 4 个配置对象和版本，使用现有发布校验、修订、启动加载及生效回报。 |
| [Ops 配置服务](/Users/congming/github/goldenshare/src/ops/services/realtime_config_service.py)、[配置页面](/Users/congming/github/goldenshare/frontend/src/pages/ops-realtime-config-center-page.tsx) | 接入对象列表、详情、校验、发布和修订。展示固定名单、周期、源端身份和应用版本。页面从元数据读取字段，不生成交易网格。 |
| [Tushare 客户端](/Users/congming/github/goldenshare/src/foundation/clients/tushare_client.py)、[有界调用](/Users/congming/github/goldenshare/src/foundation/clients/bounded_tushare_call.py) | 增加仅匹配 ETF 实时分钟接口的显式合同。单次只发一个 HTTP 请求，其他调用方继续使用所选的现有请求和解析合同。 |

调用顺序为统一采集器 → 取到期窗口 → 检查当前预算 → 请求 → 校验源响应 → 原子保存 K 线和窗口状态 → 更新 Health 与日志。监控通过内部读取接口获得已提交结果。

## 3. 配置和发布

配置对象键为 `etf_rt_min`，沿用 `foundation.realtime_runtime_config`、`ops.config_revision` 和配置中心鉴权。源接口 `rt_etf_min`、SSE 交易日历、交易时段、五周期、三日留存及固定名单为锁定字段。启动和产物验收校验 14 个唯一沪深代码，按现有 JSON 数组顺序组装请求。配置只保存启用状态和调度预算。

| 拟定可配置字段 | 校验及生效 |
| --- | --- |
| `enabled` | 布尔值，初始化 `false`。关闭时零 ETF 分钟源请求，现存数据按原时刻到期。 |
| `first_request_delay_seconds`、`retry_offsets_seconds`、`window_deadline_seconds` | 从 K 线结束时刻算起的整数秒。初次等待非负，初次偏移小于截止，重试列表严格递增、晚于初次请求且早于截止。空列表表示仅首次尝试。最大尝试数为 1 加列表长度。 |
| `source_timeout_seconds`、`max_calls_per_minute`、`lease_ttl_seconds`、`max_response_bytes` | 正整数，分别为单次超时、滚动 60 秒出站数、有效领取期和单次响应字节上限。HTTP 启动前再核对时间、预算和所有者。领取期覆盖调用和提交，提交时仍核对所有权。 |
| 未实测参数 | 关闭配置允许待测字段为空。启用前要求填入经实测、评审的值。按多周期排程及限制后的真实 HTTP 开始时间复核请求预算，现行等间隔公式仅适用于旧对象。 |

时间字段复用现有整数输入，重试列表通过页面字段元数据增加整数数组控件并由服务端校验。关闭草稿保留空值。原对象字段、默认值、加载错误、发布 API 路径均沿用现行合同。配置记录使用现有 JSON，无新表或 Alembic 迁移。

隔离环境先验证旧三行 → 新版产物用现有 `ops-seed-realtime-runtime-config` 先预览再按获准范围 `--apply` → 核对只增关闭的第 4 行 → 切换读取新配置的 Web 和采集器 → 核对四对象和 Redis 应用版本。初始化可重跑，旧行和修订保持原值。初始化失败或缺行时保持旧版本。已初始化但未切换时旧版仍读原三行。切回旧代码前先确认新对象关闭，留存修订和行情。正式启用单独发布并核对应用版本。

## 4. 窗口、请求和响应

### 4.1 交易时间与领取

北京时间 SSE 交易日按上午、下午独立对齐。1 分钟包含独立 09:30 及连续交易的 240 根。5、15、30、60 分钟首个结束时刻分别为 09:35、09:45、10:00、10:30。午休没有新增窗口。11:30、15:00 最后一根可在闭合后的有效期限内完成，交易日判定与窗口领取分开。

每个窗口计算下一尝试时刻和截止时刻。同刻可执行的共同闭合窗口按 1、5、15、30、60 分钟排序，其他等待任务按下一尝试时刻排队。先执行旧流已到期工作，然后重新取时钟。ETF 每轮最多领取一个窗口的一次尝试，重试回到队列，等待时交还循环。发起前要求剩余时间足以容纳调用及写入。下一次唤醒取旧流和 ETF 下一到期时刻的较早值。离线测试分别注入北京时间和单调时钟。错过且源已前进的窗口只记缺口，历史修复走现有独立流程。

`next_due_window(now, window_states)` 返回当前可领取目标和下一检查时间。一个窗口的重试由其配置偏移和已预约序号驱动。若同一个目标尚未出站且受暂时限流，保留尝试序号并以下一可预约时刻重新排队。若剩余时间已无法执行，写 `gap` 及原因。短时限流或网络错误在预算内回队。配置、权限或字段合同错误终止本窗并上报。Redis 断连后退出本次工作并按读回恢复。已发请求超时占用原有尝试。

### 4.2 请求和行归一

```text
api_name = rt_etf_min
params   = {"ts_code": "<14 只逗号分隔代码>", "freq": "<1MIN/5MIN/15MIN/30MIN/60MIN>"}
fields   = ts_code,freq,time,open,close,high,low,vol,amount
```

[官方说明](https://tushare.pro/document/2?doc_id=416)确认多代码、五周期、成交量为股、成交额为元。正式请求无 topic、日期、分页和通配符。`freq` 响应字段来自[历史实测](/Users/congming/github/goldenshare/docs/architecture/realtime-etf-minute-r0b-open-market-validation-2026-08-26.md)，官方返回字段表未列，开市按固定名单复核后冻结。拟校验响应频率。若实测有频率不回传该字段，先核实按请求频率辨识的条件，再更新设计。

ETF 有界调用用独立请求许可，五个频率共用 Redis 滚动请求账本，许可不足直接由调度器按最早可预约时间回队。现有 Tushare 限速默认在调用内等待且计数在进程内。拟为此 ETF 合同增加只接收已获许可的入口，避免重复等待和重启后配额清零。其余调用方继续走原入口。ETF 响应合同采用精确数字解析并校验表头和行宽。单次调用禁止重定向和内部重试。分别记录等待、子进程启动与回收、实际出站、返回和提交，开市核对预约与实际出站的时间差。许可后重新检查截止，超过则取消出站并保留预约证据。子进程方案若无法满足实测时效，先重新评审传输实现。

归一类型 `EtfMinuteBar(trade_date, ts_code, freq, minute_end, open, close, high, low, vol, amount_yuan, received_at)`。按经验证的源格式解析 `time`，输出带北京时间时区的结束时间。源大写周期统一为内部 `1min/5min/15min/30min/60min`。Redis 数值用十进制字符串，读取转 Decimal。有效零成交额保留，缺失、非有限和负成交额记录为异常。价格和量的可空、零值类型按正式样本确认，资料未齐时离线夹具使用已有证据和独立反例。

| 响应情况 | 对当前窗口的处理 |
| --- | --- |
| 当日同频、同结束时刻、代码合法 | 保存有效根。 |
| 上一窗口、上一交易日 | 当前该代码仍缺，旧行记入诊断。 |
| 该代码的源时刻超过当前目标 | 记录目标根已不能从最新接口取得。其他代码继续判断。超前行不作为本窗口数据写入。 |
| 错频、名单外、非法字段、同响应重复 | 记录原因。重复导致无法确认时，这个代码本次记缺失，合法的其他代码可提交。 |
| 再读同一业务键 | 相同数据幂等。不同数据保留首个已发布值并记录冲突，实测若发现源确有更正，再评审更正口径。 |

## 5. Redis 读写与恢复

拟定独立前缀 `rt:etf:min`，日期键用 `YYYY-MM-DD`，Hash 字段用北京时间 `HH:MM`，值带完整结束时间。

| Redis 键 | 存储 |
| --- | --- |
| `rt:etf:min:bars:{trade_date}:{freq}:{ts_code}` | Hash。field 为结束时刻，value 为归一行情及 `published_at`。 |
| `rt:etf:min:windows:{trade_date}:{freq}` | Hash。field 为结束时刻，value 含状态、收到和缺失代码、源已前进代码、尝试序号、下一尝试时点、异常计数和更新时间。 |
| `rt:etf:min:lease:{trade_date}:{freq}:{minute_end}` | 本次唯一领取令牌。接手、提交和释放核对原子所有权。 |
| `rt:etf:min:requests` | ZSET，以 Redis 的预约时刻为分数，以窗口身份和尝试序号为成员。每次预约裁剪 60 秒外记录，TTL 覆盖最近 60 秒，跨午休和重启沿用。 |

`read_etf_minute_window(trade_date, freq, minute_end)` 一致读取窗口状态和最多 14 根 K 线，返回按固定名单排序的 `bars`、`expected_codes`、`missing_codes`、`state`、逐根 `published_at` 和 `window_updated_at`。`published_at` 记录在 Redis 内的写入时刻。独立读者首次读回用于验证实际可读时效。`read_etf_minute_series(trade_date, ts_code, freq, start, end)` 按相应有界时间网格取字段并按时序返回。收盘归档按交易日对五个周期遍历这些有限字段，依据窗口终态保留源端覆盖和缺口。Redis 不可用显式报错。

| 窗口状态 | 语义 |
| --- | --- |
| `not_ready` | 无有效根且未结窗。 |
| `partial` | 已提交部分有效根且窗口仍可采。 |
| `complete` | 14 只均有有效根。停牌等例外按真实源证据另行核定，避免把缺行当成零值。 |
| `gap` | 截止、预算用尽或源已前进后仍缺，保留有效根并记录原因。 |
| `expired` | 内部读接口依固定到期时点派生，返回空。 |

`reserve_attempt(window, token, now)` 原子检查令牌、交易日到期、窗口预算与滚动配额。许可成功时同时写尝试序号及请求账本，返回关联编号。配额不足时返回下一可预约时间，不增加窗口序号。预约后进程退出保留该次占位并单列执行未知，实际出站日志独立计数。用记录的出站时刻验证滚动预算是否满足，预约不是已经发出请求的证据。

`commit_window_attempt(window, token, attempt_id, rows, outcome)` 在一个 Redis 原子操作中比较令牌、窗口状态和到期点，写入当次有效根与窗口状态，为涉及的行情和窗口键设定同一绝对过期时间。使用条件脚本实现比较与写入。读取窗口时在同一 Redis 事务中取该时点的窗口 field 和全部预期行情 field。重放保留已发布行的首次发布时间。过期令牌或已经到期的日期拒绝写入，释放用原子比对删除，避免旧令牌影响接手者。Health 写失败不回滚行情。

启动后按交易日、时钟和精确窗口记录找恢复范围。完全到齐及终止缺口的窗口跳过，仍能获取的窗口按持久化尝试序号继续。断连恢复先读回同一窗口，再决定是否写入或补采。错过且源已前进的期间按可推导的窗口标缺口。禁止用进程内尝试数或最新批次指针推断恢复结果。

运行日志用 `tushare_etf_rt_min_{freq}` 标识频率，附交易日、结束时刻、尝试编号、出站与返回、已存及缺失数、终止原因、Redis 提交和当前应用配置版本。沿用现有 Health 键空间按频率写最近尝试、最近可读窗口和错误摘要。监控计算使用精确的窗口读取接口。

## 6. 阶段 1 验收和阶段 4 的开市核验

| 检查 | 通过的证据 |
| --- | --- |
| 初始配置与发布 | 只有旧三行的隔离库先预览再初始化，仅补关闭的第 4 行。重跑保留原行及版本。切换后配置中心、修订、采集器应用版本一致。验证关闭零 ETF 请求。 |
| 请求与时序 | 五周期逐一校验 14 个具体代码、参数和字段。覆盖周末、09:30、午休、11:30/15:00 之后的最后一根、同刻到期、慢请求、滚动限流与股票调度。验证出站尝试和重试日志可对账。 |
| Redis 与失败 | 隔离 Redis 核对幂等、部分到齐到完整、UTC 与北京时间到期、跨周末、到期后重试、断连读回和领取过期后接手。窗口终态与有效数据一起读回。 |
| 开市源合同 | 覆盖普通分钟、开盘、午休边界、五周期共同闭合和收盘。以 14 只批量为主，挑沪深代表代码同窗单只核对。追踪同一窗口分批到齐和复读稳定性。历史分区发布后核对同代码、同频率、同结束时间的成交额。 |
| 开市耗时与上线 | 先做有界只读源验证，再在隔离 Redis 验证真实写入。记录闭合到首只可用、14 只齐备和 Redis 读回，检查共享采集器其他流耗时、滚动出站以及原日线无新增批次。正式启用后按一个完整交易日对账。 |

开市取样可按下表安排。先用独立、只读的固定名单请求取得响应合同和分批到齐，随后同样本口径接入隔离 Redis。交易日或实际时段有变化时随交易日历调整。

| 拟测时点 | 读取范围和通过依据 |
| --- | --- |
| 09:30、09:31 | 各取 1 分钟，区分独立起始根和普通连续根。 |
| 11:30、13:01 | 分别取五周期和 1 分钟，确认上午最后一根闭合、午休无新目标及下午首根身份。 |
| 14:00、15:00 | 各取五周期，测同刻排队、各周期到齐时间，以及收盘后最后一根的可用时间。 |

上述初次样本共 `1 + 1 + 5 + 1 + 5 + 5 = 18` 个频率窗口。每一次重复拉取、代表单只对照及隔离链路验证另计。执行前按时点列出要观察到的传播区间、采样间隔和额外请求数，记录请求开始/完成、响应行数及字节数、有效与缺失身份、写入完成和首次读回。用这些数据校准首次请求、重试、单次及窗口截止、字节和滚动请求预算，旧全市场候选值留作历史对照。实际预约时刻和出站时刻分别统计。

正常日首次请求为 `241 + 48 + 16 + 8 + 4 = 317` 次，闭合 K 线最多 `317 × 14 = 4,438` 根。配置最多重试 `r` 次时，全日调度尝试上界为 `317 × (1 + r)`，实际出站还受截止和滚动频控限制。重启沿用剩余预算，额外探测另计。同刻五周期有五个首次任务待调度，实际滚动 60 秒峰值须通过出站时间测量。

三个自然日均开市时最多 `4,438 × 3 = 13,314` 根、`14 × 5 × 3 = 210` 个行情 Hash、`5 × 3 = 15` 个窗口 Hash。一日最多 317 个窗口字段。恢复按当日有界窗口读回，最终验收读取 70 个行情序列，最多 4,438 根。另计短期领取键和 Health。字节、实际耗时和重启开销在隔离环境和开市核验记录。

现有回归覆盖[采集器](/Users/congming/github/goldenshare/tests/test_realtime_collector_service.py)、[配置加载](/Users/congming/github/goldenshare/tests/test_realtime_runtime_config.py)、[状态存储](/Users/congming/github/goldenshare/tests/test_realtime_state_store.py)和[配置 API](/Users/congming/github/goldenshare/tests/web/test_ops_realtime_config_api.py)。新增用例应独立断言 ETF 源身份、出站次数、时间边界、到期和恢复。夹具标明官方或历史实测依据。
