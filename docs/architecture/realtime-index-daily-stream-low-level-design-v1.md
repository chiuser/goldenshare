# 财势乾坤首页十大指数实时日线低层设计 v1

2026-12-14 · [接入方案、业务决定与源样本](/Users/congming/github/goldenshare/docs/architecture/realtime-index-daily-stream-plan-v1.md) · **技术评审稿，未编码、未部署、未启用。** 下文的新增符号、路径、错误码、示例和测试预期均为设计。Prod Token 权限已由管理员确认，不另行验权。

## 1. 实现入口和边界

目标是让同一份首页名单驱动请求和读取。源接口只在后台调用。行情只进 Redis，按指数独立更新。用户查询走现有行情鉴权，运营通过原配置中心管理。

| 位置 | 已核对的现状 | 本次拟改动 |
|---|---|---|
| [CLI 入口](/Users/congming/github/goldenshare/src/cli.py)和[采集启动函数](/Users/congming/github/goldenshare/src/cli_parts/realtime_handlers.py) | `realtime-collector-serve` 调用 `run_realtime_collector_serve`，启动时加载配置，循环调用 `run_due_cycle` 后等待 | 在同一服务管理指数线程的启停，注入名单、会话工厂和存储。保留现有命令、`--max-cycles`、原循环及其日志。 |
| [首页名单服务](/Users/congming/github/goldenshare/src/biz/services/wealth/market/index_detail/index_detail_universe.py) | `IndexDetailUniverseService.load_universe()` 通过 `StrategyConfigService` 读取 `majorIndices/CN_A`，返回版本和有序代码 | CLI 启动指数采集时调用，Biz 查询同源。仅向 Foundation 传版本和不可变代码序列。禁止 Foundation 或 Ops 导入 Biz。 |
| [统一采集器](/Users/congming/github/goldenshare/src/foundation/realtime/collector_service.py)和[采集时钟](/Users/congming/github/goldenshare/src/foundation/realtime/market_clock.py) | 股票、ETF 顺序执行，交易日历按交易所和日期查询 | 在 `src/foundation/realtime/` 新增 `index_rt_daily_collector.py` 负责独立定时和状态，`index_rt_daily.py` 负责请求、字段转换和行选择。指数请求不加入原串行队列。 |
| [源客户端](/Users/congming/github/goldenshare/src/foundation/clients/tushare_client.py)和[单次有界请求](/Users/congming/github/goldenshare/src/foundation/clients/bounded_tushare_call.py) | 普通 `call` 会传输重试。有界请求每次启动子进程，显式响应合同才按 Decimal 解析小数。已有 ETF 合同绑定 ETF 名单和频率 | 在两处补专用 `rt_idx_k/v1` 分支，沿用一次真实出站、无自动重试、无重定向、总期限及进程回收。专测现有 ETF 和其他分支不变。 |
| [Redis 存储](/Users/congming/github/goldenshare/src/foundation/realtime/state_store.py)、[键定义](/Users/congming/github/goldenshare/src/foundation/realtime/redis_keys.py)、[快照读取](/Users/congming/github/goldenshare/src/foundation/realtime/snapshot_reader.py) | 股票读当前批次，按批次发布时间算延迟。ETF 分钟已有独立存储入口 | 通过现有 Redis 客户端提供 `index_rt_daily_store.py`，按代码条件写和批量读。扩展可用、不可用和测试存储路径。保留原股票和 ETF 的键及读写规则。 |
| [Biz 行情路由](/Users/congming/github/goldenshare/src/biz/api/realtime.py)和[返回模型](/Users/congming/github/goldenshare/src/biz/schemas/realtime.py) | [App 路由](/Users/congming/github/goldenshare/src/app/api/v1/router.py)已挂载 `/api/v1/realtime` | 在原路由新增 GET，新增 `src/biz/queries/realtime_index_rt_daily_query_service.py` 负责参数、查询和涨跌幅，DTO 只暴露用户所需字段。 |

[架构基线](/Users/congming/github/goldenshare/docs/architecture/subsystem-boundary-plan.md)保持不变。代码审计已用 CodeGraph 的 explore、callers、callees、impact 定位采集、配置与查询。CLI 别名调用、按配置分支、前端消费和测试替身另外核对源码。无需新增 systemd 服务、数据集定义、执行计划、TaskRun、调度任务、迁移或行情历史表。

## 2. M1 · 核实请求周期和资源开销

### 2.1 请求与响应

依据[本地 doc_id 403](/Users/congming/github/goldenshare/docs/sources/tushare/指数专题/0403_交易所指数实时日线.md)、[官方说明](https://tushare.pro/document/2?doc_id=403)及接入方案 §2 的真实返回。固定接口 `rt_idx_k`，一次请求只传业务参数 `ts_code`。值由当次装配的名单依序用英文逗号连接。下面是 2026-12-14 的请求示例，禁止把示例名单再写入配置或采集代码。

```text
ts_code=000001.SH,399001.SZ,399006.SZ,000688.SH,000300.SH,000905.SH,000852.SH,899050.BJ,000510.SH,000016.SH
fields=ts_code,name,trade_time,close,pre_close,high,open,low,vol,amount
```

三种 MCP 取证分别为不传字段、显式传上述 10 列、显式传 `ts_code,name,trade_time,close,pre_close,vol,amount`。全部返回目标 10 只。正式请求固定全部 10 列。源文档列出分页参数，MCP 工具还列出 `topic`，这批代码无需分页或主题。无通配符、日期、频率、逐只重查或空参数全市场请求。未验证的其他调用模式不作为本设计前提。

| 源字段 | 处理及用途 |
|---|---|
| `ts_code`、`name` | 代码去首尾空格、转大写，须属于注入名单。名称去首尾空格，实测“北证50”等含尾空格。身份只按代码。 |
| `trade_time` | 按实测 `YYYY-MM-DD HH:mm:ss` 解释为上海时间，生成日级 `trade_date`。用于当天判断、逐只比较和展示。 |
| `close`、`pre_close` | 现价与昨日收盘点位。用同一源行计算涨跌幅，不能从另一批或盘后表补昨收。 |
| `open`、`high`、`low` | 当日开盘、最高、最低，写入完整日线，不对用户额外展开。 |
| `vol`、`amount` | 保存源成交量和成交金额。金额单位为元，成交量保持源值，不自行换算股或手。 |

客户端绑定接口、参数集合及请求字段。响应按 [TushareEnvelope](/Users/congming/github/goldenshare/src/foundation/schemas.py) 解包，保留原始小数精度。检查返回表头完整、无重复、每行宽度与表头一致，按列名取值，列顺序变化可接受。不能用不等长截断或缺字段补默认值。非成功业务码、缺数据结构、缺必需列或表头歧义按整轮失败。合法表头零行记录本轮全部缺失。

共用调用路径还包括 [Tushare 连接器](/Users/congming/github/goldenshare/src/foundation/connectors/tushare_connector.py)、[数据维护取源](/Users/congming/github/goldenshare/src/foundation/ingestion/source_client.py)和[每日指标涨跌停状态补录](/Users/congming/github/goldenshare/src/foundation/ingestion/daily_basic_limit_status.py)。新增分支须同时匹配接口和响应合同，在出站前拒绝错绑。原有 ETF 分钟、股票复权周期线、指数周月线、每日指标及未指定响应合同的调用继续按原规则执行。回归覆盖[有界请求](/Users/congming/github/goldenshare/tests/test_bounded_tushare_call.py)、[ETF 请求绑定](/Users/congming/github/goldenshare/tests/test_realtime_etf_rt_min_source.py)及各受影响的取源测试。

### 2.2 测量只解决性能问题

**本版不执行真实请求。** M1 先实现 §2.1 的单次请求与 §3.3 的定时计算，在隔离环境用固定响应核对出站次数、超时和精确解析。后续获准测量时复用这条路径，不另写绕过限速的探针，不额外发验权、通配符或单指数请求。M1 不挂入正式服务，不写正式 Redis、配置或行情库。M2 再接通实际采集线程和 Redis，重测含写入的完整周期。

- 一次观察取交易时段内部的一个完整分钟，按左闭右开安排 60 ÷ 3 = 20 个计划时刻。选择覆盖一次现有 ETF 分钟实际请求的分钟，以原采集日志对照时间。M1 只测独立调用，服务内两个线程是否互相影响由 M2 和 M5 验证。无并发重试，实际尝试数至多 20。重启只做剩余时刻，不补跑已错过的请求。这个样本用于定位耗时，不能代表全天。
- 分别记录计划时刻、线程实际唤醒、日历与领取耗时、限速等待、子进程启动、HTTP 发起及返回、响应字节数、解码和进程回收、归一化结束、每只 `trade_time`。M2 补隔离 Redis 写完时刻。持续时间用单调时钟，展示和逐项对照用带时区时间。现有 `before_request` 早于子进程内 HTTP 调用，不能当作网络发起时间。
- 按计划时刻逐笔对账，列出实际 HTTP 次数、相邻启动间隔、跳过次数与原因、返回/可用代码数、源时间差和总耗时。当前轮完成并释放执行资源的时间晚于下一计划时刻时，报告该次超期和漏次。源时间没变与采集未执行分开计。不能把 `20/50` 的额度占比当作节奏验收。
- 待测量项见 §3。正式调用所需的响应体上限和超时不能从 MCP 包装文本或 ETF 配置倒推。首次计量前先在本节记录已有适用的传输限制或单独确认的试测值和依据，再使用相同客户端计量。记录实测峰值及适用样本，不能把样本最大值直接宣称为源端上界。达不到周期时先分清进程启动、网络、排队和写入消耗，再复核实现。不得暗改周期、放宽超时掩盖漏次或并发追赶。

## 3. M2 · 配置与进程启动

### 3.1 配置合同

在 [配置目录](/Users/congming/github/goldenshare/src/foundation/realtime/config_catalog.py)登记第五个对象 `index_rt_daily`，类型 `collector_feed`，显示名“指数实时日线”。在 [常量](/Users/congming/github/goldenshare/src/foundation/realtime/constants.py)定义 `tushare_rt_idx_k`、源 API 和完整字段。由[运行配置](/Users/congming/github/goldenshare/src/foundation/realtime/runtime_config.py)构建 `RealtimeIndexRtDailyConfig`。下表区分本版技术选择与业务定值。

| 配置或事实 | 来源和初始值 | 谁使用、怎样改变 |
|---|---|---|
| `enabled` | 既有 `foundation.realtime_runtime_config.runtime_config_json`，新增记录为 `false` | 运营发布，采集器重启后应用。停用不再出站，不删除已有行情。 |
| `poll_interval_seconds`、`snapshot_ttl_seconds` | 本期固定 3 秒、86,400 秒，管理员指定。由配置目录锁定并只读展示 | 调度器、Redis 写入和配置详情共用。运营不能在本期改变业务口径。 |
| `max_calls_per_minute` | 目录锁定 50 次，依据[官方权限列表](https://tushare.pro/document/1?doc_id=290) | 将 `rt_idx_k` 接到 `get_realtime_tushare_max_calls_per_minute`，原有按接口的进程内限速器使用。每轮一批，计划 20 次/分钟。 |
| `exchange`、`collection_sessions` | 目录只读，SSE、09:30–11:30 与 13:00–15:00 | 用于开市日历和计划时刻，不用 SSE 过滤深市或北交所代码。 |
| 指数名单及版本 | [策略配置](/Users/congming/github/goldenshare/src/biz/services/wealth/config/definitions/major_indices.cn_a.v1.json)和[注册表](/Users/congming/github/goldenshare/src/biz/services/wealth/config/strategy_config_registry.py)，不复制进 DB | CLI 传入采集器，Biz 读相同名单，Ops 展示采集器报告的已加载版本和代码。换名单须让 Web 与采集器使用同一发布版本并核对两边读回。 |
| `source_timeout_seconds`、`max_response_bytes` | 新对象可编辑字段，关闭初值 `null` | 依据 M1 进程启动到解码交付的耗时、真实 HTTP 响应体大小和适用合同确定。限速等待与回收另计。 |
| `lease_ttl_seconds` | 同上，单位秒 | 从获取采集权到完成写入或中断回收，按完整占用时长设计。执行超时、Redis 操作和回收都要计入，不能直接套用轮询周期倍数。 |
| `stale_after_seconds` | 同上，单位秒 | 依据各代码行情时间、实际可读时间及正常更新间隔确定。只标记盘中延迟，不缩短存储有效期。 |
| 连接、鉴权 | 沿用现有 Tushare、Redis、DB 及 `QUOTE_API_AUTH_REQUIRED` 设置 | 不新增密钥副本、环境开关或页面取源参数。Prod 已核对行情鉴权开启。 |

技术参数未确定时允许保存关闭配置，启用时应具备有依据的正整数配置。运营编辑遵守现有整数控件，不允许布尔值假充整数。窗口、限速、响应上限、超时和延迟须用正常实测及超限反例复核。将 M1 的源端测量和 M2 的完整周期测量分别写回此表后再用于实际启用。

### 3.2 接入已有配置链

- [初始化](/Users/congming/github/goldenshare/src/foundation/realtime/runtime_config_seed_service.py)的默认构造、校验、`_build_seed_items`，运行配置的加载、构建、包导出和[应用状态](/Users/congming/github/goldenshare/src/foundation/realtime/config_apply_state.py)一起增加第五项。保留既有四项顺序。沿用必需记录缺行报错，禁止环境变量兜底。新版切换前先补关闭行，详见 §8。
- M2 同步处理 [Ops 配置服务](/Users/congming/github/goldenshare/src/ops/services/realtime_config_service.py) 的 `_OBJECT_SPECS`、`_build_valid_runtime_config`、`_validate_candidate`、`_effective_config_for_object`、`_locked_config_for_spec`、`_impact_for_spec` 和标签。当前有分支默认走 ETF 日线，必须显式识别指数对象。原四项的读取、校验和发布不能等到 M4 再修。
- 发布通过原 API 记录版本及 `ops.config_revision`，无变更不增加修订。采集器用进程启动时读取的配置，在原应用状态内报告第五项版本，关闭时也报告。Web 端获取连接的配置有进程缓存，不能据此判断发布已应用。查询所用延迟阈值随已生效配置写入运行状态，由读侧取得，不能提前采用未重启的草稿或新发布值。

### 3.3 定时和中断

1. 入口仍是 [goldenshare-realtime-collector.service](/Users/congming/github/goldenshare/scripts/goldenshare-realtime-collector.service)。仅启用时建立一个指数线程。线程拥有自己的源客户端和短数据库会话，日历查询结束即释放会话，不让等待或取源占用数据库事务。避免与主循环共享 Session。名单不可用时报告指数配置异常，不用代码里的默认名单，既有股票和 ETF 继续运行。
2. 按上海时区确定当日，调用 `RealtimeMarketClock` 核对 SSE 日历。两个时段分别按 `开市时刻 + n × 3 秒` 枚举，n 为非负整数，计划时刻不晚于该段结束。按下一计划时刻等待，可被停止信号唤醒。交易日历缺行或不可用不发请求，不能报告为正常成功。现有 `bool(session.scalar(...))` 会把缺行与休市合并，指数路径须保留原始日历结果来区分，旧路径行为不变。
3. 按计划时刻调度，不能依靠线程恰在 11:30:00.000000 或 15:00:00.000000 醒来。正常唤醒的末次计划仍执行。线程启动、重启或上轮返回后只等待未错过的下一时刻，不能在休市期间回放末次请求。请求返回时仍按源日期和代码核对，不因恰过收盘就丢弃本日有效回包。
4. 每次只运行一个指数请求，限速后、出站前确认未停止且本次仍可执行。使用独立的指数采集租约和唯一持有标识，领取失败不请求。Redis 记录已领取的最近计划时刻，同一时刻二次领取跳过。按持有标识原子核对写入和释放，过期的旧持有者不能删掉新租约或覆盖新结果。现有通用 `release_lease` 分开 GET 和 DELETE，不能直接承担该保证。复用[ETF 分钟存储](/Users/congming/github/goldenshare/src/foundation/realtime/etf_rt_min_store.py)的原子检查思路，不照搬分钟归档、补取和窗口进度。租约用于排除重复采集，不承诺网络中断下源端恰好一次。
5. 上一轮占用期间错过的时刻只计数。请求超时、被限速、返回错误或连接中断均不在本轮重试。下一计划时刻重新读取最新日线。停止时不再领取，通知有界请求退出，清理本线程资源。原 CLI 有限轮数运行结束也必须收回指数线程。线程意外结束需在运营状态中可见，主循环心跳不得冒充指数采集成功。

## 4. M2 · Redis 存储与逐只更新

### 4.1 数据结构

行情键为 `rt:feed:tushare_rt_idx_k:snapshot:{ts_code}`。每个值只保存一个指数一条日线，键中不放日期或轮次。下例取方案中的首轮上证指数样本。`received_at` 仅示意本地接收格式，未从 MCP 取得 Prod 的接收时刻。

```json
{
  "ts_code": "000001.SH",
  "name": "上证指数",
  "trade_date": "2026-12-14",
  "trade_time": "2026-12-14 14:04:11",
  "close": "3630.6945",
  "pre_close": "3629.0979",
  "high": "3648.4103",
  "open": "3630.0644",
  "low": "3622.6996",
  "vol": "43098003400",
  "amount": "592790060989.2",
  "received_at": "2026-12-14T14:04:14+08:00"
}
```

内部日级日期为 `date`，写 JSON 时转 ISO 日期。源时间保持秒级上海时间。行情数字以十进制定点字符串存储，不经二进制浮点中转，不在入 Redis 前为展示截位。接收时间与源时间分开，最新点位直接取 `close`。

同一前缀下另用 `:lease`、`:last_slot`、`:health` 分别表示在途持有者、最近一次领取的完整日期时刻及运行摘要。后两者只覆盖当前状态，不追加历史。原有 `realtime_config_apply_state` 继续记录各对象应用版本。10 个行情键不含这些状态键。不创建 `current_batch`、批次索引、快照历史或 Redis Stream。

### 4.2 一轮如何处理

1. 在内存按名单归组。只接收本次计划日且写入时仍为上海当天的源行。不能用请求日期重新标注昨日行情。名单外数据只统计，不拼接任意外部键。
2. 逐只选取本轮最新源时间。相同时间、相同业务字段的重复行合为一条。同一响应中最新时间相同但业务值冲突时无先后依据，仅保留该代码之前的有效值并记录冲突。不同轮次同秒有修订时，按后一次有效响应更新。不能用指数点位或成交量的增减代替时间顺序。
3. 代码、源时间、现价必须可用。数字字段应能表示有限的十进制值，源端明确给出的空值与表头缺列分开处理。昨收为 0 或空时保留点位，涨跌幅为空。其余非计算字段的空值原样保留，不拿上次值补齐，不把合法的零成交量当缺失。未知代码、无法定位交易时间或无有效现价的行不写，其他可用代码正常处理。
4. 每只在 Redis 内原子核对持有者、已有源时间和规范化业务内容，再决定是否覆盖。拟用短 [Lua 脚本](https://redis.io/docs/latest/develop/programmability/eval-intro/)和 [SET EX](https://redis.io/docs/latest/commands/set/)，将值和 86,400 秒有效期一起提交。比较只取业务字段，排除接收时间和展示格式差异。金额和价格不在脚本内转浮点。可将各代码操作集中发出，分别核对结果，不要求十个指数同时成功。
5. 只在确认写入后统计更新。回执中断时，按受影响键读回核对代码、时间和业务值。仍无法判断时标为未知，不把整批报告成成功，也不重发源请求。下一轮继续按 Redis 中的实际值判定。监控写入失败不能撤销已写行情。

| 已存记录与本轮输入 | 行情键 | 有效期与读取结果 |
|---|---|---|
| 首次有效、源时间推进，或后续请求同秒修订 | 新增或覆盖 | 自此次写入起 24 小时。时间推进但点位不变也要更新。 |
| 完全重复、时间倒退、漏回、无效、请求失败 | 不动 | 原有效期递减。仍可读当日旧值，按原行情时间判断延迟。 |
| 昨日残留、今天无有效回包 | 不动 | 业务查询返回缺失，即便键仍在。今天的第一条有效行情可直接替换昨日值。 |
| 服务重启、读取或健康上报 | 不动 | 不续期、不清库、不重建历史。 |

## 5. M3 · 对外行情 API

### 5.1 请求与返回

`GET /api/v1/realtime/index-rt-daily?ts_codes=000001.SH,899050.BJ`

- 调用[现有行情鉴权](/Users/congming/github/goldenshare/src/app/auth/dependencies.py)的 `require_quote_access`。Prod 的 `QUOTE_API_AUTH_REQUIRED=true`，无登录信息返回 401。保持原登录凭据、错误包装与请求 ID 机制。
- 一个 `ts_codes` 参数，单只也用同一字段。按英文逗号切分，去首尾空白、转大写、忽略空段，按首次出现顺序去重。复用指数代码语法，6 位数字加 `.SH`、`.SZ` 或 `.BJ`。至多 10 个不同代码，依据首页[名单模型](/Users/congming/github/goldenshare/src/biz/services/wealth/config/strategy_config_models.py)的固定容量。名单外但格式合法的代码列为缺失。只对名单内代码读 Redis。
- 通过[现有存储依赖](/Users/congming/github/goldenshare/src/app/dependencies/realtime.py)批量读取指定行情键和指数运行摘要。一次请求统一取上海日期，跨午夜按返回组装时的日期过滤。不得从普通指数日线、历史缓存、股票或 ETF 实时键补值。查询不触发采集。登录、基础配置和日历仍可按现有流程读库。
- 由 Foundation 按代码返回快照、源时间和延迟判断，Biz 计算涨跌幅。结果 `items` 和 `missing_ts_codes` 各自保留请求顺序，互斥且合并覆盖去重后的请求。建议成功响应设置 `Cache-Control: no-store`，避免跨日复用响应。

示例假定上证指数使用实测第三轮，北证50在这个测试场景下尚无当天记录。实际 MCP 三轮北证50均有返回。

```json
{
  "items": [
    {
      "ts_code": "000001.SH",
      "name": "上证指数",
      "trade_time": "2026-12-14 14:04:38",
      "point": "3631.9307",
      "change_pct": "0.0781",
      "stale": false
    }
  ],
  "missing_ts_codes": ["899050.BJ"]
}
```

| 字段 | 类型与含义 |
|---|---|
| `ts_code`、`name` | 代码字符串、去掉首尾空格的源名称。未提供名称时为 null。 |
| `trade_time` | 该指数本行的上海行情时间字符串。用户看到的不是批次收到时间。 |
| `point` | 点位字符串，取本行 `close`。 |
| `change_pct` | 百分数的十进制字符串，`0.0781` 表示上涨 0.0781%。昨收缺失或为零时为 null，不显示为平盘。 |
| `stale` | 盘中逐指数判断是否延迟。可判定时返回布尔值，非采集时段或无法取得有效阈值时为 null，不宣称实时。 |

计算用 `(close - pre_close) × 100 ÷ pre_close`。先按源值用 Decimal 计算，最后一步才格式化。示例 `(3631.9307 - 3629.0979) × 100 ÷ 3629.0979 ≈ 0.0780579659`。沿用评审前建议的四位小数字符串，拟用 `ROUND_HALF_UP`，参考[指数详情贡献点计算](/Users/congming/github/goldenshare/src/biz/services/wealth/market/index_detail/index_weight_contribution_builder.py)的舍入方式。这里是新接口的展示决定，原始值不受影响。舍入为零时统一返回 `"0.0000"`。

交易时段由市场时钟判定。盘中用查询时刻减本行源时间，大于已应用的 `stale_after_seconds` 时为 true，相等时为 false。停采期间若仍在交易时段且今天有值，继续展示真实时间，明确已停采的值标为延迟。午休和收盘后可查看今天最后收到的点位，`stale=null`。健康摘要缺失时不能把任何指数自动标成新鲜。只要行情值和所属日期可确定，监控字段缺失不应阻断行情读取。

### 5.2 边界和错误

| 场景 | 结果 |
|---|---|
| 无当天记录、所有请求代码均未采集、键已自然过期 | 200，`items=[]`，`missing_ts_codes` 返回全部请求代码。不会用昨日数据或 0 充当行情。 |
| 部分有值 | 200，只返回命中的当天记录，其余列为缺失。遗漏本轮但当天仍有值的代码继续返回其原时间。 |
| 未传、去空后无代码 | 400，`MISSING_TS_CODES` |
| 代码格式错误、通配符、超过名单容量 | 400，分别为 `INVALID_TS_CODE`、`UNSUPPORTED_TS_CODE_PATTERN`、`TOO_MANY_TS_CODES`。不截断请求。 |
| 未登录或凭据失效 | 401，沿用认证依赖的错误码。 |
| 名单不可读，或 Redis 无法读取行情 | 503，分别为 `REALTIME_FEED_UNAVAILABLE`、`REALTIME_STATE_UNAVAILABLE`。不能伪装成正常空集。 |

错误沿用 [WebAppError](/Users/congming/github/goldenshare/src/app/exceptions/web.py) 的 `code`、`message`、`request_id`。参数验证使用现有实时路由的业务错误方式，避免把缺少参数交给框架默认返回 422。旧股票查询的无批次响应不改动。

## 6. M4 · 配置发布和运行观测

- [管理员路由](/Users/congming/github/goldenshare/src/ops/api/realtime.py)复用 `/api/v1/ops/realtime/config/objects` 的列表、详情、校验、发布、修订及现有受控重启。发布带原版本号，冲突返回 409。以第五个对象自己的 `published_version` 和 `applied_version` 显示待重启、已应用或未知。采集线程是否在运行、有没有数据另列。
- [配置页面](/Users/congming/github/goldenshare/frontend/src/pages/ops-realtime-config-center-page.tsx)按 `fields` 渲染开关、整数和锁定值。提交完整可编辑字段，空的待测项保留 null。名单来源标明首页主要指数配置。加载后实际名单与版本由指数线程报告，Ops 不自行重读 Biz 文件，不把 ETF 的名单标签带到指数。
- 拟在 [Ops 查询](/Users/congming/github/goldenshare/src/ops/queries/realtime_feed_health_query_service.py)、[返回模型](/Users/congming/github/goldenshare/src/ops/schemas/realtime.py)和原管理员路由增加 `GET /api/v1/ops/realtime/index-rt-daily/health`。限管理员。对照当日实际键和 `:health`，原批次指标不能代表指数状态。

| 运营想知道什么 | 拟返回的主要信息 |
|---|---|
| 是否正在采集 | `enabled`、`collection_status`、`collector_id`、线程最近活动时间、已加载名单版本与代码。区分 disabled、market_closed、idle、open 和未知。 |
| 一次请求用了多久 | 最近计划时刻、实际请求时间、返回时间、请求耗时毫秒、最近成功写入时间、跳过次数和最近错误。 |
| 今天哪些指数还有行情 | 目标代码数、本轮返回行数、有效代码数、实际更新数、本轮漏回或异常代码、今日可读代码数及各自 `trade_time`。例如本轮只回 9 只但仍能读 10 只。 |
| 是否超频或停滞 | 当前采集进程最近 60 秒实际出站次数及统计时刻、最近失败原因、各代码的延迟状态。进程重启后按新进程统计，不声称是账号全部用量。 |

最近一分钟只保留统计所需的请求时刻，禁止把日内全部行情放入内存。计数按真实出站记录，区分领取、尝试和收到响应。子进程无回执而无法确认是否出站时单列未知。诊断不输出 Token、原始响应或连接串。

[监控页](/Users/congming/github/goldenshare/frontend/src/pages/ops-realtime-monitor-page.tsx)补独立的指数展示区和查询，类型放入 [realtime-types.ts](/Users/congming/github/goldenshare/frontend/src/shared/api/realtime-types.ts)。沿用服务端 `page_polling_enabled` 与 `recommended_poll_interval_seconds`，当前 Ops 常量为 60 秒，页面刷新不驱动 3 秒采集。用实际数据验证加载中、空、部分、失败、休市及恢复，原三个展示区不受影响。

## 7. 测试、资源和阶段验收

以下为待执行用例。实测源样本见方案 §2，不能把 MCP 的 JSON 行字典冒充 HTTP 的 `data.fields/items`。HTTP 夹具依据实际 [TushareResponse](/Users/congming/github/goldenshare/src/foundation/schemas.py) 和显式字段构造，真实集成须对照获准取得的有界原始响应。测试预期使用独立字面值，禁止调用同一计算函数生成。

| 约束与位置 | 正向验收 | 反例与中断恢复 |
|---|---|---|
| M1 源请求、名单和解析，§1–2 | 用 10 个真实代码核对一次 HTTP 请求及全部字段，交换返回列顺序仍正确。改测试配置内一只代码，采集和查询同时采用新名单。 | 反证代码写死、误发十次、附加日期、ETF 频率或通配符。缺列、重列、行宽错、非成功码、合法零行分别断言。 |
| M2 启动与时钟，§3 | 独立时钟覆盖 09:30、11:30、13:00、15:00，全天虚拟时钟应得 4,802 个计划时刻。模拟 ETF 正在请求，指数仍独立到时。 | 停用、午休、非交易日、进程下午启动均不补早盘。模拟跨过下一时刻、限速、子进程超时、CLI 有限轮数退出。核对真实请求数和线程回收。 |
| M2 逐只存储，§4 | 真实隔离 Redis 写入 10 只，检查完整值及剩余有效期。下一轮少北证50，其余九只更新。北证50仍是原值且到期时刻不变。 | 同秒相同、同秒修订、时间前进点位不动、跨交易所相差 2 秒、旧回包、错日、租约过期、竞争领取、写入后断连、状态写失败分别验证。不可因一只缺失清空十只。 |
| M3 计算与 API，§5 | 真实路由单查、多查、大小写、保序去重。实测上证样本应为 `3631.9307` 和 `0.0781`。人工算例昨收 100，现价 99 返回 `-1.0000`，现价 100 返回 `0.0000`。 | 昨收为零或空、未登录、无效代码、名单外代码、跨夜仍有键、全部缺失、Redis 断开。接口取数不得触发源客户端或盘后行情 SQL。 |
| M3 延迟，§5 | 阈值取测试配置，年龄等于阈值、超过阈值、午休、收盘后各自核对。只漏一只时该只按自身源时间判定。 | 持续重复旧行情、其余九只正常更新、健康信息缺失、服务重启。不得以本轮成功或重新写入接收时间掩盖停滞。 |
| M4 运营，§3、§6 | 从原四项初始化到第五项，默认关闭，管理员可查看、校验、发布、查看修订及应用版本。页面只读健康接口。 | 预览无写入、重复初始化零新增、缺行不悄悄补默认、版本冲突、无变化、非管理员、发布未重启、已重启但线程无数据。检查影响对象没有误报为 ETF。 |
| M5 联合运行，§8 | 对照同一代码、同一源时间的实际取源结果、Redis 与 GET 返回，核实 ETF 分钟任务仍在原窗口执行。 | 检查可恢复的关闭流程。破坏性故障、时钟跳变、模拟网络断开只在隔离环境执行。 |

**现有测试入口。** 迁移 [共享配置夹具](/Users/congming/github/goldenshare/tests/realtime_runtime_config_helpers.py)、[配置初始化](/Users/congming/github/goldenshare/tests/test_realtime_runtime_config_seed_service.py)、[配置接口](/Users/congming/github/goldenshare/tests/web/test_ops_realtime_config_api.py) 中固定四项的断言，保留原四项具体内容、顺序和版本的校验。回归 [CLI](/Users/congming/github/goldenshare/tests/test_realtime_collector_cli_contracts.py)、[统一采集器](/Users/congming/github/goldenshare/tests/test_realtime_collector_service.py)、[ETF 分钟调度](/Users/congming/github/goldenshare/tests/test_realtime_etf_rt_min_collector.py)、[实时查询](/Users/congming/github/goldenshare/tests/web/test_realtime_api.py) 和 [依赖矩阵](/Users/congming/github/goldenshare/tests/architecture/test_subsystem_dependency_matrix.py)。

拟新增 `tests/test_realtime_index_rt_daily_source.py`、`tests/test_realtime_index_rt_daily_collector.py`、`tests/test_realtime_index_rt_daily_store.py`，Web 用例放入现有实时接口组。[Web 公共夹具](/Users/congming/github/goldenshare/tests/web/conftest.py)默认换成内存存储，不能证明过期或脚本原子性。参照 [ETF 隔离 Redis 用例](/Users/congming/github/goldenshare/tests/test_realtime_etf_rt_min.py)，将真实隔离实例接入同一套生产者与 Web 路由。按写入前后 Redis 时间核对到期点，另用隔离键模拟过期读回。测试不得使用正式 Redis、清库或自动安装软件。前端改动时对配置和监控页面执行定向用例，再按前端基线做类型、规则、测试、构建和相关页面 smoke。

### 7.1 范围和开销

| 步骤 | 正常、恢复及最终核对 |
|---|---|
| M1 | §2 单分钟最多 20 次计划取源，完整返回时最多检查 200 个目标位置。异常退出不重做历史请求。按同一份时刻记录汇总，无额外源请求。 |
| M2 | 每轮一个在途请求，最多 10 个目标行情更新，另计领取、释放、健康记录及日历点查。按方案 §4 计日内计划量。常驻只保留当前名单、当前处理结果及短期统计。实际 HTTP 字节、进程开销和 Redis 内存待测。 |
| M2 中断 | 有界调用的回收路径含两次各最多 1 秒的 `join` 等待，第二次仅在首次仍存活时发生。两次等待参数之和 2 秒，不能当作退出总时限。恢复时不重扫日内行情。回执未知时最多核对本轮涉及的 10 个键。 |
| M3、M4 | 一次批查最多 10 个行情键和一个运行摘要，按需另读鉴权、配置和日历。一次全名单健康核对同样按 10 个目标计。配置初始化只核对五个对象，既有四项齐备时只新增一条。用户请求量未知，不推算 Redis 每秒吞吐。 |
| M5 | 使用正常采集的一个完整交易分钟核对实际时序，计划 20 次，额外取源 0 次。单查一次、全名单一次，共最多 11 个行情读取位置，另核对一次 10 个目标键和健康信息。两种查询会重复读同一代码，不能声称存在 11 只指数。中断时记录未覆盖项，恢复后用自然运行的后续窗口复核。 |

## 8. M5 · 生产切换、验收和退出

以下步骤均待相应授权。本文不执行配置初始化、发布、服务重启或真实采集。

1. **切换前。** 复核当前部署和配置版本、原四项启停、ETF 分钟运行情况、名单版本及已有日历覆盖。使用新版产物在旧 Web 和采集器仍运行时预览 `goldenshare ops-seed-realtime-runtime-config`。当前[初始化逻辑](/Users/congming/github/goldenshare/src/cli_parts/ops_handlers.py)会补所有缺行。若待新增集合不是仅 `index_rt_daily`，先核对是否先前已执行或存在其他缺项，不能捎带初始化其他对象。
2. **先补关闭行。** 获准后执行同一入口的 `--apply`，核对新增行类型、初始版本 1、关闭状态和待测字段。再次预览应无新增。若上次中断，先读回再决定是否继续。已有行不覆盖，不直接改库。旧四项内容、版本和启停不变。未补齐前不切换依赖五项配置的新程序。
3. **部署关闭版本。** 按发布流程同步 Web、采集器和获准的运营前端，确认[部署入口](/Users/congming/github/goldenshare/scripts/deploy-systemd.sh)包含实时采集服务。原服务的受控重启也会影响 ETF 分钟采集，优先放在非采集时段。检查配置已应用、指数零出站及原功能正常。仅修改文件不会自动生效。
4. **另行启用。** 把有依据的运行参数和开关通过配置中心校验、发布，读回预期版本后受控重启。核对应用版本、指数线程、名单、交易时段和最近请求。若发布后中断，先比较已发布和已应用版本。二者相同且状态正常时不重复发布或重启。
5. **盘中验证。** 记录 §7.1 的计划、实际时刻和每个代码最新源值。按同一源时间比较点位、昨收和涨跌幅。若读取间行情推进，使用同期已留的有界样本重新匹配，不能把两次市场变化判为计算错误。核验请求数不随查询次数增加，原 ETF 分钟无本次变更引起的漏采。短窗口通过仅证明该窗口，尚未观察的收盘、次日和长期稳定性分别记录。
6. **出现问题。** 指数采集影响原任务、持续超期或出现错误行情时，按授权通过配置中心关闭指数并受控重启，确认不再出站和原任务恢复。关闭采集不撤销当天已缓存的行情。涉及错误数据对外展示时，同步按发布流程撤回新路由或回退 Web 版本，不能仅靠停采。需回退程序时保留关闭配置、修订和现有 Redis 键，按有效期自然退出。不得清空其他行情或回写盘后表。

### 8.1 核验记录归属

本版已有证据只包括配置与代码审计、2026-12-14 的三轮 MCP 样本、当日 Prod 配置及既有 ETF 分钟日志。M1–M5 尚无实施验收结论。后续每步在此记录版本、环境、时间段、授权范围、实际请求量、通过项、未通过项和恢复结果。数值变更须同步 §3，业务范围变化同步原方案。
