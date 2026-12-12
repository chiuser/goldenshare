# 主要 ETF（国家队）实时分钟行情方案与 LLD v1

2026-12-06 阶段 1 记录。ETF 实时日线已在生产暂停。阶段 1 已完成离线开发，包含固定名单、K 线时间网格、Redis 行情读写、配置中心、请求处理及采集调度和恢复。Prod 工作目录当时部署 `cc157c2ec`，该版本的三项隔离 Redis 集成用例均通过。Prod 当时补齐默认关闭的 `etf_rt_min`，发布和应用版本均为 v1。

2026-12-07 正式发布时，生产五周期采集 `etf_rt_min` 已启用，发布和应用版本均为 v3。12 月 9 日完整交易日已核对生产只采 1 分钟线。[原正式发布记录](/Users/congming/github/goldenshare/docs/ops/ops-etf-realtime-volume-anomaly-monitor-low-level-design-v1.md#etf-monitor-live-launch) · [只采 1 分钟的修正轮次](#etf-realtime-one-minute-correction)

[日线暂停记录](/Users/congming/github/goldenshare/docs/architecture/realtime-etf-daily-stream-plan-v1.md#etf-rt-daily-pause) · [监控业务方案](/Users/congming/github/goldenshare/docs/ops/ops-etf-realtime-volume-anomaly-monitor-plan-v1.md) · [监控 LLD](/Users/congming/github/goldenshare/docs/ops/ops-etf-realtime-volume-anomaly-monitor-low-level-design-v1.md) · [历史开市实测](/Users/congming/github/goldenshare/docs/architecture/realtime-etf-minute-r0b-open-market-validation-2026-08-26.md)

**盘中名单扩至 16 只已通过本机开发审计，待生产核对和启用。** 此前 14 只采集和留存记录保留在本文。扩容的固定名单、按交易日生效、发送前校验、Redis 读写和采集定向验收，以[监控方案 §8](../ops/ops-etf-realtime-volume-anomaly-monitor-plan-v1.md#etf-realtime-watchlist-expansion)及[监控 LLD §10](../ops/ops-etf-realtime-volume-anomaly-monitor-low-level-design-v1.md#etf-realtime-watchlist-expansion-lld)为准。沿用原 `rt_etf_min` 的一批 `1MIN` 请求、补取、截止和留存。

## 1. 交付范围和现有代码

从[固定名单](/Users/congming/github/goldenshare/config/wealth/major-etf-monitor-codes.json)取沪市 9 只、深市 5 只。五个周期分别请求 Tushare 最新一根已闭合分钟 K 线。Redis 按北京时间保留当日和前两个自然日，休市日照常计入。交易日 D 的数据固定在 D 加三天的北京时间 00:00 到期，例如 12 月 4 日的数据于 12 月 7 日 00:00 到期。重试和更新沿用同一到期时刻。

ETF 分钟接入统一采集器，Foundation 内部读入口交付行情。ETF 实时日线、ETF Basic、Ops 监控池、手工归档、旧告警、Wealth 查询和 ETF 历史数据维护沿用各自合同。阶段 1 的持久化范围仅含既有配置表的新对象及独立 Redis 行情键。业务 HTTP API、WebSocket、DatasetDefinition 及 TaskRun 均在阶段范围之外。收盘将本功能实际采到的五周期分钟证据交给[独立 Ops 归档](/Users/congming/github/goldenshare/docs/ops/ops-etf-realtime-volume-anomaly-monitor-low-level-design-v1.md#etf-monitor-eod-archive)，在 PostgreSQL HDD 上留存。采集器通过内部读接口提供数据和缺口，日终流程负责数据库写入。

| 当前代码依据 | 复审结果 |
| --- | --- |
| [统一采集器](/Users/congming/github/goldenshare/src/foundation/realtime/collector_service.py)、[股票实时分钟](/Users/congming/github/goldenshare/src/foundation/realtime/stock_rt_min.py)、[交易日历](/Users/congming/github/goldenshare/src/foundation/realtime/market_clock.py) | 股票实时分钟按配置间隔轮询，保留源端 `time`，对时间只检查是否有值，整批发布并用内容差异生成变化记录。即使源仍返回上一窗口，也可能发布一批新快照。ETF 分钟按目标窗口校验每只源时间，并对尚未到齐的窗口补取。 |
| [运行配置](/Users/congming/github/goldenshare/src/foundation/realtime/runtime_config.py)、[初始化](/Users/congming/github/goldenshare/src/foundation/realtime/runtime_config_seed_service.py)、[配置中心](/Users/congming/github/goldenshare/src/ops/services/realtime_config_service.py) | 新版读取四条必需配置，初始化入口只补缺行。发布前应按第 3 节先补第 4 条默认关闭的配置。 |
| [Tushare 客户端](/Users/congming/github/goldenshare/src/foundation/clients/tushare_client.py)、[有界调用](/Users/congming/github/goldenshare/src/foundation/clients/bounded_tushare_call.py) | 普通调用有连接和读取重试。已有有界调用禁止内部重试和重定向，但会启动子进程、按字节限制读取，通用路径会把小数转成二进制浮点。ETF 路径需独立响应合同并实测组装、限流、进程和 HTTP 耗时。 |
| [Redis 状态存储](/Users/congming/github/goldenshare/src/foundation/realtime/state_store.py) | 现有快照按批次写入、相对 TTL 和最近批数清理。可复用连接。现有 lease 释放分两步，新行情提交和释放须原子核对所有权。 |

## 2. 代码落点和调用顺序

<a id="etf-realtime-retention-lld"></a>

| 文件或消费者 | 拟实施职责 |
| --- | --- |
| `src/foundation/config/major_etf_watchlist.py` | 从现有 JSON 读取并验证名单，保留配置顺序。采集和 Wealth 历史日线查询共用同一读取函数。 |
| `src/foundation/realtime/etf_rt_min.py` | 生成 K 线时间网格，组装请求并按目标窗口归一化返回行。 |
| `src/foundation/realtime/etf_rt_min_collector.py` | `EtfRtMinCollector` 按交易日和 Redis 进度选择窗口，领取后请求，提交本次数据和缺失证据并更新 Health。 |
| `src/foundation/realtime/etf_rt_min_store.py` | 使用统一连接装配，集中定义独立行情键、窗口状态、原子写入、到期和有界读取。 |
| [统一采集器](/Users/congming/github/goldenshare/src/foundation/realtime/collector_service.py)、[CLI](/Users/congming/github/goldenshare/src/cli_parts/realtime_handlers.py) | 依原顺序处理现有流，随后最多处理一个到期 ETF 分钟窗口，ETF 下一到期时点计入循环休眠。 |
| [配置目录](/Users/congming/github/goldenshare/src/foundation/realtime/config_catalog.py)、[运行配置](/Users/congming/github/goldenshare/src/foundation/realtime/runtime_config.py)、[初始化](/Users/congming/github/goldenshare/src/foundation/realtime/runtime_config_seed_service.py)、[版本回报](/Users/congming/github/goldenshare/src/foundation/realtime/config_apply_state.py) | 增加第 4 个配置对象和版本，使用现有发布校验、修订、启动加载及生效回报。 |
| [Ops 配置服务](/Users/congming/github/goldenshare/src/ops/services/realtime_config_service.py)、[配置页面](/Users/congming/github/goldenshare/frontend/src/pages/ops-realtime-config-center-page.tsx) | 接入对象列表、详情、校验、发布和修订。展示固定名单、周期、源端身份和应用版本。页面从元数据读取字段，不生成交易网格。 |
| [Tushare 客户端](/Users/congming/github/goldenshare/src/foundation/clients/tushare_client.py)、[有界调用](/Users/congming/github/goldenshare/src/foundation/clients/bounded_tushare_call.py) | 增加仅匹配 ETF 实时分钟接口的显式合同。单次只发一个 HTTP 请求，其他调用方继续使用所选的现有请求和解析合同。 |

调用顺序为统一采集器 → 取到期窗口 → 核对窗口截止和剩余尝试 → 请求 → 校验源响应 → 原子保存 K 线和窗口状态 → 更新 Health 与日志。监控通过内部读取接口获得已提交结果。

## 3. 配置和发布

配置对象键为 `etf_rt_min`，沿用 `foundation.realtime_runtime_config`、`ops.config_revision` 和配置中心鉴权。源接口 `rt_etf_min`、SSE 交易日历、交易时段、五周期、三日留存及固定名单为锁定字段。启动和产物验收校验 14 个唯一沪深代码，按现有 JSON 数组顺序组装请求。配置只保存启用状态及窗口请求参数。源站额度按管理员确认的每分钟 300 次考虑，复用通用客户端的限速设置。

| 拟定可配置字段 | 校验及生效 |
| --- | --- |
| `enabled` | 布尔值，初始化 `false`。关闭时零 ETF 分钟源请求，现存数据按原时刻到期。 |
| `first_request_delay_seconds`、`retry_offsets_seconds`、`window_deadline_seconds` | 从 K 线结束时刻算起的整数秒。初次等待非负，初次偏移小于截止，重试列表严格递增、晚于初次请求且早于截止。空列表表示仅首次尝试。最大尝试数为 1 加列表长度。 |
| `source_timeout_seconds`、`lease_ttl_seconds`、`max_response_bytes` | 正整数，分别为单次请求超时、有效领取期和单次响应字节上限。发起前核对目标窗口和领取状态。领取期覆盖调用和提交，提交时再次核对所有权。 |
| 未实测参数 | 关闭配置允许待测字段为空。启用前按开市样本填入首次等待、补取时间、窗口截止和传输参数。 |

配置中心未来为 `retry_offsets_seconds` 返回 `number_list` 控件元数据，前端把配置值类型补为可包含 `number[]`。每个输入对应一个补取秒数，可添加或删除。发布和校验原样提交按录入顺序排列的 JSON 整数数组，由服务端检查整数、严格递增以及首次请求和截止之间的范围，拒绝字符串数组、布尔值、重复值和倒序。设置待测时为 `null`，可随关闭草稿发布。`[]` 表示只尝试首次请求，启用时须选定数组及其余运行参数。清空所有输入与设为待测有独立操作，保存、回显、差异和修订保留 `null` 与 `[]` 的区别。时间单值沿用现有整数输入。原对象字段、默认值、加载错误和发布 API 路径沿用现行合同。配置记录使用现有 JSON，无新表或 Alembic 迁移。

发布新版前，旧版 Web 和采集器运行期间，先用新版产物执行现有 `ops-seed-realtime-runtime-config` 的预览，确认只待添加 `etf_rt_min`，再按获准范围执行 `--apply`。初始第 4 行为 `collector_feed`，`enabled=false`，待测参数存 `null`。读回四行确认只新增这一行、旧三行内容和修订未动，再切换新版 Web 和采集器并核对 Redis 应用版本。初始化仅补缺行，重跑零新增。初始化失败时继续留在旧版。配置中心当前三条仍沿用原校验，第 4 条用显式对象身份绑定编辑、校验和发布，读取或发布缺行时沿用现行错误。关闭时空值可保存，已填项依旧按类型和相互位置校验。启用时要求填写所有参数，单次超时须小于领取有效期，首次请求须能在窗口截止前完成。采集器读到默认关闭配置时发零个 ETF 分钟请求。切回旧代码前先确认新对象关闭，留存修订和行情。正式启用单独发布并核对应用版本。Prod 默认关闭配置的初始化与应用核对见第 6 节验收记录。

2026-12-07 确认旁路试跑初值。先在生产配置中心只发布 `etf_rt_min` 的关闭版本，`enabled=false`，无需在这一步重启采集器。以读取到的发布版本作并发校验，校验差异限于以下六个字段。发布后核对目标记录、审计修订、旧配置应用版本及 ETF 日线关闭状态，保留原配置用于回退。失败后先回读目标版本和现值，已一致时结束，避免重复发布。完成发布范围审计后，按获准窗口部署并核对应用版本。采集启用另行发布，完整旁路目标为 2026-12-08 交易日。

| 字段 | 试跑初值 |
| --- | --- |
| `first_request_delay_seconds` | 6 秒 |
| `retry_offsets_seconds` | 13、20 秒，以上时间均自该根 K 线结束起算 |
| `window_deadline_seconds` | 27 秒 |
| `source_timeout_seconds` | 6 秒 |
| `lease_ttl_seconds` | 7 秒 |
| `max_response_bytes` | 4,096 字节 |

开盘两根首次观测到目标行情时相对各自结束点约为 5.813、3.150 秒，14 只齐备时约为 9.061、5.398 秒。6 秒是试跑第一次等待及单请求超时初值，补取之间留足一次请求时间并满足采集截止的严格小于条件，最后一次在 20 秒发起时最晚在 26 秒完成。领取有效期按当前整数秒配置比超时多一秒。14 行九字段的 JSON 估算约 3.2 KB，4,096 字节先作回包上限，首次旁路核对实际情况。此步骤只读写一个配置对象和一条修订，使用已有配置校验和发布能力，不调用行情源站。

2026-12-07 午休通过生产配置中心的校验和发布接口提交停用版 v2，审计修订为 204。六个初值读回一致，ETF 分钟仍为关闭，collector 进程仍应用 v1，ETF 日线仍为关闭且发布和应用均为 v4，另外两条配置无变更。旧版前端不能编辑补取偏移数组，本次沿用已登录管理员会话调用同一配置中心接口，校验通过后整体提交。采集器重启与启用另行处理。

2026-12-07 12:39 已部署 ETF 候选 `9e14fc20f`，仅重启统一实时采集器。12:52 读回了关闭的 v2，采集器自动重启次数为 0，ETF 日线已应用关闭的 v4。管理员确认当日下午试跑。启用和恢复停用均走配置中心校验、发布和采集器受控重启，修改仅涉及 `etf_rt_min.enabled`。每次启动后核对发布与应用版本、首次可采集窗口和 ETF 日线状态。下午试跑步骤见[监控 LLD 的当日下午试跑](/Users/congming/github/goldenshare/docs/ops/ops-etf-realtime-volume-anomaly-monitor-low-level-design-v1.md#etf-monitor-afternoon-pilot)。

## 4. 窗口、请求和响应

### 4.1 交易时间与领取

北京时间 SSE 交易日按上午、下午独立对齐。1 分钟包含独立 09:30 及连续交易的 240 根。5、15、30、60 分钟首个结束时刻分别为 09:35、09:45、10:00、10:30。午休没有新增窗口。11:30、15:00 最后一根可在闭合后的有效期限内完成，交易日判定与窗口领取分开。

本轮 `etf_minute_end_times(trade_date, freq, is_trading_day=...)` 按交易日历已判定的结果，返回该日指定周期的北京时间结束时刻。休市日返回空，上午以 09:30、下午以 13:00 为分别起算的边界。09:30 只加在 1 分钟网格中。离线验收逐周期核对首末时间、午休断开及总窗口数。

每个窗口计算下一尝试时刻和截止时刻。同刻可执行的共同闭合窗口按 1、5、15、30、60 分钟排序，其他等待任务按下一尝试时刻排队。先执行旧流已到期工作，然后重新取时钟。ETF 每轮最多领取一个窗口的一次尝试，重试回到队列，等待时交还循环。发起前要求剩余时间足以容纳调用及写入。下一次唤醒取旧流和 ETF 下一到期时刻的较早值。离线测试分别注入北京时间和单调时钟。错过且源已前进的窗口只记缺口，历史修复走现有独立流程。

`next_due_window(now, window_states)` 返回当前可尝试的目标和下一检查时间。首次时间为窗口结束时刻加待测的等待秒数。若回包中的目标窗口未齐备，按下一配置偏移在同一窗口补取。全部 14 只到齐就结束该窗口，时间不足、尝试次数用尽或所有未到代码的源时间均已前进时，保存现有证据并写 `gap`。HTTP 错误单独记录，允许重试的网络错误或超时走同一个窗口的下一尝试时点。配置、权限或表头合同错误终止本窗并上报。Redis 断连后按已经读回的提交结果恢复。

每个偏移对应一个从 1 开始的尝试序号。已错过多个偏移时，只取当前最近的可执行偏移，早期未发送的偏移跳过，重启按持久化的最高序号继续。窗口剩余时间无法容纳完整的单次超时时结窗。限流等待后、领取前再次检查时间；网络传输超时及暂时性连接或服务错误按剩余偏移补取。固定名单和五周期用离线响应夹具模拟，测试时点只在测试中配置。实际首次等待、补取、超时、截止、领取期及字节上限由开市实测决定。

例如，目标是 10:30 的 1 分钟线。假如源站在 10:30:05 才准备好，10:30:02 请求只收到 10:29 时，10:30 保持 `not_ready`。在该窗口的下一次尝试中，假设 10:30:06 拿到 9 只的 10:30 和 5 只的 10:29，只提交前 9 只并返回 `partial`。余下 5 只到齐后转为 `complete`。首期监控按自己的截止时间或到齐时刻统一结算一次，部分行情可先读回用于时序测量。例子用于测试判断和推进，首次等待及补取偏移由开市实测确定。

### 4.2 请求和行归一

```text
api_name = rt_etf_min
params   = {"ts_code": "<14 只逗号分隔代码>", "freq": "<1MIN/5MIN/15MIN/30MIN/60MIN>"}
fields   = ts_code,freq,time,open,close,high,low,vol,amount
```

[官方说明](https://tushare.pro/document/2?doc_id=416)确认多代码、五周期、成交量为股、成交额为元。正式请求无 topic、日期、分页和通配符。`freq` 响应字段来自[历史实测](/Users/congming/github/goldenshare/docs/architecture/realtime-etf-minute-r0b-open-market-validation-2026-08-26.md)，官方返回字段表未列，开市按固定名单复核后冻结。拟校验响应频率。若实测有频率不回传该字段，先核实按请求频率辨识的条件，再更新设计。

ETF 复用客户端的有界调用、通用频控和出站前回调。出站回调核对本窗口截止与尝试身份。响应合同采用精确数字解析并校验表头和行宽，单次调用禁止重定向和内部重试。调度器根据回传 K 线时间决定是否补取。记录请求开始、返回、各只源时间和已有效提交的时间，以测定分钟线的实际就绪过程。

ETF 有界调用合同只绑定上表接口、两个入参和九个请求字段。返回表头须包含且仅包含九个字段，允许源站调整列顺序，按字段名映射。零行空表可用于继续等待。缺字段、重复字段、空响应结构和行宽错误终止本窗。逐行只允许固定名单中的代码进入行情和按代码缺失证据，名单外的行只计异常。单只重复返回整只作无效，其他合法行照常提交。源时间用仓库历史样本的北京时间日期和时分秒格式。价格及成交量接受有限数或空值，成交额为有限非负十进制数。

归一类型 `EtfMinuteBar(trade_date, ts_code, freq, minute_end, open, close, high, low, vol, amount_yuan, received_at)`。按经验证的源格式解析 `time`，输出带北京时间时区的结束时间。源大写周期统一为内部 `1min/5min/15min/30min/60min`。Redis 数值用十进制字符串，读取转 Decimal。有效零成交额保留，缺失、非有限和负成交额记录为异常。价格和量的可空、零值类型按正式样本确认，资料未齐时离线夹具使用已有证据和独立反例。

| 响应情况 | 对当前窗口的处理 |
| --- | --- |
| 当日同频、同结束时刻、代码合法 | 保存有效根。 |
| 上一窗口、上一交易日 | 本次尚未从源端取得该代码的目标根，记为未到。保留目标时刻和实际返回时刻，旧行不写入目标窗口。 |
| 该代码的源时刻超过当前目标 | 记录目标根已不能从最新接口取得。其他代码继续判断。超前行不作为本窗口数据写入。 |
| 错频、名单外、非法字段、同响应重复 | 记录原因。重复导致无法确认时，这个代码本次记缺失，合法的其他代码可提交。 |
| 再读同一业务键 | 相同数据幂等。不同数据保留首个已发布值并记录冲突，实测若发现源确有更正，再评审更正口径。 |

## 5. Redis 读写与恢复

拟定独立前缀 `rt:etf:min`，日期键用 `YYYY-MM-DD`，Hash 字段用北京时间 `HH:MM`，值带完整结束时间。

| Redis 键 | 存储 |
| --- | --- |
| `rt:etf:min:bars:{trade_date}:{freq}:{ts_code}` | Hash。field 为结束时刻，value 为归一行情及 `published_at`。 |
| `rt:etf:min:windows:{trade_date}:{freq}` | Hash。field 为结束时刻，value 含状态、收到和缺失代码、尝试序号、下一尝试时点、异常计数、缺失证据和更新时间。单窗按配置的尝试数保留请求开始、返回、结果写入 Redis 的时刻、返回行数、目标根覆盖数和按代码观察到的源结束时间及结果。 |
| `rt:etf:min:lease:{trade_date}:{freq}:{minute_end}` | 本次唯一领取令牌。接手、提交和释放核对原子所有权。 |

`read_etf_minute_window(trade_date, freq, minute_end)` 一致读取窗口状态和最多 14 根 K 线，返回按固定名单排序的 `bars`、`expected_codes`、`missing_codes`、`missing_details`、`state`、逐根 `published_at`、本窗 `attempts` 和 `window_updated_at`。`missing_details` 摘出当前缺失代码最近已知的源结束时间、缺失原因和相关尝试编号。`attempts` 按序保留上述证据和时间，供监控以自己的截止时间还原当时哪些结果已写入。缺少源时间时留空，区分未发起、尝试结果未到、请求失败、响应缺代码、返回旧根、返回更新的根及无效行。`published_at` 和尝试结果写入时刻使用同一 Redis 时钟，独立读者首次读回用于验证实际可读时效。`read_etf_minute_series(trade_date, ts_code, freq, start, end)` 按相应有界时间网格取字段并按时序返回。收盘归档按交易日对五个周期遍历这些有限字段，保留源端覆盖、缺口及其证据。Redis 不可用显式报错。

本轮由 `EtfMinuteStore` 接收已装配的 Redis 客户端。`write_etf_minute_window(...)` 接收同日、同周期、同结束时刻的有效根及一次带序号的尝试结果。一个 Redis 脚本检查交易日到期、闭合时刻、窗口终态和尝试是否已写入，并一起提交该次新增行情和窗口记录。窗口未齐而调用方声明结束时，写 `gap`。同一窗口重复提交同一尝试不增加记录，不回退状态。保留首次已发布行情和发布时间，后续尝试同键值不同记录代码供排查。读窗口以同一事务读取窗口和名单内的行情，读序列按当日包含起止时刻的网格取至多 241 个字段。内部接口只接受固定名单及五周期，成交额为有限非负十进制数，零值有效。请求前领取和断线后未知尝试的登记在接入调度时补齐，沿用下方领取合同。

| 窗口状态 | 语义 |
| --- | --- |
| `not_ready` | 无有效根且未结窗。 |
| `partial` | 已提交部分有效根且窗口仍可采。 |
| `complete` | 14 只均有有效根。停牌等例外按真实源证据另行核定，避免把缺行当成零值。 |
| `gap` | 截止、预算用尽或源已前进后仍缺，保留有效根并记录原因。 |
| `expired` | 内部读接口依固定到期时点派生，返回空。 |

`start_window_attempt(minute_end, freq, ...)` 在出站回调中原子检查领取状态、窗口截止、交易日到期和当前尝试序号。重启依窗口记录中已领取的最高尝试序号恢复。出站回调后、请求结果落回前退出的尝试保持结果未知，仍以窗口里的有效根和下一尝试时间判断是否继续补取。

`write_etf_minute_window(..., attempt=..., lease_token=..., deadline_at=...)` 在一个 Redis 原子操作中比较令牌、窗口状态和到期点，写入当次有效根与窗口状态，为涉及的行情和窗口键设定同一绝对过期时间。使用条件脚本实现比较与写入。读取窗口时在同一 Redis 事务中取该时点的窗口 field 和全部预期行情 field。重放保留已发布行的首次发布时间。过期令牌或已经到期的日期拒绝写入，释放用原子比对删除，避免旧令牌影响接手者。Health 写失败不回滚行情。

启动后按交易日、时钟和精确窗口记录找恢复范围。使用一次 Redis 管道按五个周期读当天网格的窗口状态，最多 317 项，排序只在当天进行。已齐和缺口终态跳过，优先处理仍可请求的窗口，再逐次登记错过的窗口，每轮至多一次源请求或一次截止结窗。等待领取过期时，以租约到期和窗截止两者的较早时点复查。Redis 领取脚本在设置令牌时同时为该序号写入结果未知的尝试，提交脚本核对令牌及截止并替换同序号记录，保存行情后释放对应令牌。旧进程的结果及释放均不能覆盖新进程。断连恢复先读回同一窗口，再决定是否写入或补采。逾期窗口原子记缺口，保留已到数据及未知尝试。已确认只返回更新窗口的缺失代码，后续按记录保留来源和原因。禁止用进程内尝试数或最新批次指针推断恢复结果。

运行日志用 `tushare_etf_rt_min_{freq}` 标识频率，附交易日、结束时刻、尝试编号、出站与返回、已存及缺失数、终止原因、Redis 提交和当前应用配置版本。沿用现有 Health 键空间按频率写最近尝试、最近可读窗口和错误摘要。监控计算使用精确的窗口读取接口。

## 6. 阶段 1 验收和阶段 4 的开市核验

| 检查 | 通过的证据 |
| --- | --- |
| 初始配置与发布 | 只有旧三行的隔离库先预览再初始化，仅补关闭的第 4 行。重跑保留原行及版本。切换后配置中心、修订、采集器应用版本一致。验证关闭零 ETF 请求。 |
| 请求与时序 | 五周期逐一校验 14 个具体代码、参数和字段。覆盖周末、09:30、午休、11:30/15:00 之后的最后一根、同刻到期与股票调度。用独立样本验证早请求全旧、部分到齐后补取、全部到齐即停止，以及截止仍缺时能按代码读回该窗口的源时间和尝试证据。 |
| Redis 与失败 | 隔离 Redis 核对幂等、部分到齐到完整、UTC 与北京时间到期、跨周末、到期后重试、断连读回和领取过期后接手。窗口终态与有效数据一起读回。 |
| 开市源合同 | 覆盖普通分钟、开盘、午休边界、五周期共同闭合和收盘。以 14 只批量为主，挑沪深代表代码同窗单只核对。追踪同一窗口分批到齐和复读稳定性。历史分区发布后核对同代码、同频率、同结束时间的成交额。 |
| 开市耗时与上线 | 先做有界只读源验证，再在隔离 Redis 验证真实写入。记录闭合到首只可用、14 只齐备和 Redis 读回，检查共享采集器其他流耗时以及原日线无新增批次。正式启用后按一个完整交易日对账。 |

开市取样可按下表安排。先用独立、只读的固定名单请求取得响应合同和分批到齐，随后同样本口径接入隔离 Redis。交易日或实际时段有变化时随交易日历调整。

| 拟测时点 | 读取范围和通过依据 |
| --- | --- |
| 09:30、09:31 | 各取 1 分钟，区分独立起始根和普通连续根。 |
| 11:30、13:01 | 分别取五周期和 1 分钟，确认上午最后一根闭合、午休无新目标及下午首根身份。 |
| 14:00、15:00 | 各取五周期，测同刻排队、各周期到齐时间，以及收盘后最后一根的可用时间。 |

上述初次样本共 `1 + 1 + 5 + 1 + 5 + 5 = 18` 个频率窗口。重复拉取、代表单只对照及隔离链路验证另计。记录每次请求开始、完成与返回源时间，分别识别最后一次只见旧线、第一次见到目标根、首次观察到 14 只齐备及 Redis 首次可读。首次等待优先参考最早有效单只和过早全旧的样本，补取间隔和窗口截止参考分批到齐过程。观测到目标根的最早返回时刻是准备完成时间的上界。旧全市场的时间用于对照，开市后用固定 14 只重新确认。

正常日首次请求为 `241 + 48 + 16 + 8 + 4 = 317` 次，闭合 K 线最多 `317 × 14 = 4,438` 根。配置最多补取 `r` 次时，全日调度尝试上界为 `317 × (1 + r)`。重启沿用目标窗口剩余尝试次数，额外探测另计。五周期共同结束时分别核对各自就绪和补齐时间。

三个自然日均开市时最多 `4,438 × 3 = 13,314` 根、`14 × 5 × 3 = 210` 个行情 Hash、`5 × 3 = 15` 个窗口 Hash。一日最多 317 个窗口字段。恢复按当日有界窗口读回，最终验收读取 70 个行情序列，最多 4,438 根。另计短期领取键和 Health。字节、实际耗时和重启开销在隔离环境和开市核验记录。

本轮离线读写验收限定一个交易日和固定名单，覆盖 Redis 中断后的读回、同一尝试重放、更早窗口过期、窗口与行情同时可读、截止缺口与旧源时刻。每次窗口读取至多 14 根，每次写入处理至多 14 根。存储恢复只读目标窗口，日内最终对账按前段推导的序列数和行数检查。

2026-12-06 离线复核运行实际 Lua 写入脚本，以测试替身提供 Redis 命令和时钟。完整日写入并按 70 个序列读回 4,438 根，覆盖旧根、部分到齐、补齐、缺口、提交回执丢失后读回、重复提交及绝对到期。

Prod 主机部署 `27d330519` 后，使用独立 Redis 7.0.15 临时实例，通过 Unix socket 运行[两项集成用例](/Users/congming/github/goldenshare/tests/test_realtime_etf_rt_min.py)，合计 2 项通过，耗时 1.19 秒。

- `test_redis_window_partial_replay_complete_and_recovery` 核对旧根只进入缺失证据、分批到齐、重新创建存储对象后读回和相同尝试不重复提交。用零成交额和高精度小数验证金额读回。后续回包值不同的代码记入冲突证据，保留首次已发布值和发布时间。
- `test_redis_three_day_retention_and_bounded_series` 核对缺口结窗后拒绝追加、周期隔离、当日范围有序读回、日期过期后拒绝写入。用 Redis `EXPIRETIME` 核对窗口和行情键的到期时刻均为交易日加三个自然日的北京时间零点。

测试完成后临时 Redis 实例退出，测试目录已清理。采集时延、请求领取过期后接手以及正式配置发布分别按对应阶段验收。

后续离线开发使用隔离配置库、模拟 Tushare 响应和模拟时钟，覆盖配置回显与发布、五周期的固定请求范围、旧线与部分到齐、休市关闭及收盘后最后一根。领取和提交的实际 Lua 脚本已用本地 LuaJIT 及 Redis 命令替身走通重复提交、明确到期和过期接手。

Prod 主机核对部署 `cc157c2ec` 后，通过独立 Redis 7.0.15 临时实例和 Unix socket 运行 3 项集成用例，全部通过，耗时 3.58 秒。

- `test_redis_window_partial_replay_complete_and_recovery` 验证旧线证据、分批到齐、重复提交及重新创建存储对象后的读回。
- `test_redis_three_day_retention_and_bounded_series` 验证三日绝对到期、过期窗口拒绝写入、周期隔离和有序序列读取。
- `test_redis_reclaims_expired_lease_and_preserves_unknown_attempt` 验证有效领取阻止重复领取，过期后允许接手，拒绝旧令牌提交，保留结果未知的原尝试和接手后的有效行情。

临时实例和测试目录均已清理。ETF 分钟源站采集未启用，尚待开市取样验证源端字段、就绪时序和到齐参数。

2026-12-06 16:50（北京时间）收尾核对，在 Prod 对 `foundation.realtime_runtime_config` 仅按主键读取 `etf_rt_min` 的启用标记和版本，返回零行。Redis 采集器应用记录缺少该对象，统一实时采集器的启动日志持续报 `realtime runtime config missing: etf_rt_min` 并自动重启。此次核对只读。

同日约 17:00，经预览确认只缺 `etf_rt_min` 后，用第 3 节的初始化命令实际新增 1 行。读回为 `collector_feed`、`enabled=false`、待实测参数为 `null`，原三条配置的内容和版本一致。采集器自动恢复，Redis 记录主进程 PID `3380197` 于 17:00:42 应用配置。PostgreSQL 发布版本与 Redis 应用版本逐对象一致，`etf_rt_min` 均为 v1，`etf_rt_daily` 仍关闭且均为 v4。17:00:56、17:01:22、17:02:12 三次读取均为 `active/running`，PID 一致，累计重启次数保持 254；应用后至最后一次核验的缺配置错误数为 0。ETF 分钟源站采集保持关闭。

现有回归覆盖[采集器](/Users/congming/github/goldenshare/tests/test_realtime_collector_service.py)、[配置加载](/Users/congming/github/goldenshare/tests/test_realtime_runtime_config.py)、[状态存储](/Users/congming/github/goldenshare/tests/test_realtime_state_store.py)和[配置 API](/Users/congming/github/goldenshare/tests/web/test_ops_realtime_config_api.py)。新增用例应独立断言 ETF 源身份、出站次数、时间边界、到期和恢复。夹具标明官方或历史实测依据。

<a id="etf-realtime-one-minute-correction"></a>

## 7. 修正轮次｜实时采集只保留 1 分钟

生产已切换为固定 14 只 ETF、每天 241 个 `1min` 窗口。首次及补取仍为一批 14 只，使用当前时间网格、截止及领取规则。Redis 按北京时间 00:00 滚动，保留当天及前两个自然日的行情，交易日 D 的行情在 D+3 日 00:00 到期。配置中心展示实际采集周期，既有长周期 Redis 键按原到期时点退出。历史分钟维护仍按现行合同运行。2026-12-09 生产采集日志只有 1 分钟周期。Redis 当日 241 个窗口均收齐，保存 3,374 根，行情键到期时间为 12 月 12 日 00:00。[生产核对](/Users/congming/github/goldenshare/docs/ops/ops-etf-realtime-volume-anomaly-monitor-low-level-design-v1.md#etf-monitor-correction-production-acceptance)

采集、收盘归档和删表迁移须同轮交付。归档改为北京时间 15:05 读取已结算的监控证据，并删除重复的实时行情归档表和写入链路。执行位置、配置边界、时序、测试和回退以[修正轮次方案](/Users/congming/github/goldenshare/docs/ops/ops-etf-realtime-volume-anomaly-monitor-plan-v1.md#etf-monitor-collection-archive-correction)及[修正轮次 LLD §9](/Users/congming/github/goldenshare/docs/ops/ops-etf-realtime-volume-anomaly-monitor-low-level-design-v1.md#etf-monitor-collection-archive-correction-lld)为准。§1–§6 保存五周期版本的实现与验收记录。
