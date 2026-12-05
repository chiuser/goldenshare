# ETF 实时成交额异动监控重构方案 v1

状态：旧实时判断与 ETF 专用通知已从仓库代码退出。新算法与新机器人待评审。
创建日期：2026-08-22
最近更新：2026-12-05（旧自动告警链退出，未核验生产启停）
上游方案与 LLD：[主要ETF（国家队）实时行情](/Users/congming/github/goldenshare/docs/architecture/realtime-etf-minute-stream-plan-v1.md)

<a id="retire-legacy-etf-alerting"></a>

## 旧实时异动判断与通知退出方案及 LLD

2026-12-05，管理员确认弃用旧 ETF 成交额异动算法及其飞书通知。本步骤只退出这条自动告警链。行情采集、监控池与规则管理、历史告警查询、分钟统计及手工归档继续提供原有功能。新的识别算法和机器人另行评审。

退出前，实时采集 CLI 在 `etf_rt_daily` 批次成功后另开数据库会话。旧服务用已启用监控池与 ETF Basic 资格的交集读取 Redis 快照，对相邻批次累计成交额求差，聚合最新的 1、5、15 分钟窗口。历史基准取最近最多 5 个有统计记录日期的同一时段平均值，少于 3 个日期就跳过。规则按 ETF、分组、全局依次匹配，通过阈值和冷却判断后写入告警，符合发送条件时再调用 ETF 专用飞书服务并回写投递结果。

| 位置 | 改动与保留边界 |
| --- | --- |
| [采集 CLI](/Users/congming/github/goldenshare/src/cli_parts/realtime_handlers.py) | 删除 ETF 批次成功后专用的监控会话、调用及日志。通用采集循环、批次日志、等待、退出和服务命令保持原合同。 |
| Ops 旧监控服务和 ETF 专用飞书发送服务 | 删除实时判断、告警新增、发送和投递状态回写。告警表、历史字段、查询服务与配置 API 保留。Ops 任务完成通知继续使用原有签名和发送服务。 |
| [快照差额计算](/Users/congming/github/goldenshare/src/foundation/realtime/etf_volume_metrics.py) | 删除只被旧判断调用的 1、5、15 分钟聚合。保留 [手工归档服务](/Users/congming/github/goldenshare/src/ops/services/etf_realtime_minute_archive_service.py) 调用的 `build_etf_minute_metrics_for_trade_date` 及其计算、缺失处理和存储行为。 |
| [Settings](/Users/congming/github/goldenshare/src/foundation/config/settings.py) | 删除唯一消费方为 ETF 旧发送服务的两个空字符串默认字段 `ETF_REALTIME_ALERT_FEISHU_WEBHOOK_URL`、`ETF_REALTIME_ALERT_FEISHU_WEBHOOK_SECRET`。旧 env 文件按 `Settings.model_fields` 取值，退场键未被读取时不影响启动。任务通知的 webhook、签名和超时配置保留，现有环境文件由原部署流程管理。 |

代码和数据边界由 CodeGraph `explore`、`callers`、`impact` 与应用入口、调用点和测试的精确搜索交叉核对。既有运行不迁移或清理四张监控表及 Redis 数据。每批将少一次旧监控数据库会话，新增告警查询、写入和飞书请求均为零。采集器失败或中断后仍按现有采集逻辑继续，历史告警投递状态照原记录读取，不补判或补发。隔离回归无需访问正式数据库、Redis、Tushare 或飞书。

验收以一个成功的 ETF 日线批次验证通用 CLI 日志仍输出且仅打开配置及采集会话。定向运行实时采集和 Health、手工分钟归档、监控池和规则 API、带历史告警的查询及任务完成飞书通知测试。代码退出的验收不依赖生产新增告警或旧监控日志。

本地验收共 88 项通过。新增回归在旧实现上捕获成功批次后额外打开的告警会话，退出后仅打开配置与采集会话。含旧 ETF 通知键的临时配置能正常加载，共用的任务通知设置可读。文档完整性、差异检查和 Ruff 均通过。

## 1. 当前边界

- ETF 实时日线采集照常发布行情批次，旧的批次后置判断与发送路径已移除。
- `ops.etf_realtime_monitor_pool / etf_realtime_monitor_rule / etf_realtime_alert / etf_realtime_minute_stat` 四表继续承接配置、历史告警和分钟归档。候选路由 `/eligible-etfs`、新增和重新启用监控对象、设置 ETF 级规则的资格校验继续使用 ETF Basic。
- 历史告警的记录、等级和投递状态可从现有接口与页面查询。监控池启用和规则配置是已保存的运营设置，等待新算法接入后再评审其使用方式。
- [分钟归档服务](/Users/congming/github/goldenshare/src/ops/services/etf_realtime_minute_archive_service.py)和 [CLI](/Users/congming/github/goldenshare/src/cli.py) 的 `ops-archive-etf-realtime-minute-stats` 继续读取快照、生成分钟统计并按原合同写入。早期文档提出的归档退场仍需另行审计和批准。

上游的固定 14 只及三日留存方案单独推进。识别算法、阈值、历史基准、告警持久化和通知机器人另行评审。

## 2. 仍然有效的业务判断

1. `rt_etf_k.amount` 是盘中累计成交额，只能提供高频采样信号，不能把相邻批次差额冒充完整真实分钟成交额。
2. 真实分钟基准只能来自已发布为 final/valid 的实时分钟事实，或标准 `etf_mins` 历史表。
3. 现行 `rt_etf_k` 以通配符请求。按 2026-12-05 的新方案，日线与实时分钟请求均由既有 14 只名单决定，告警监控池仍负责规则及启用配置。
4. 历史分钟表由独立数据集维护；监控不得补数、修改或写入该表。
5. 告警事实必须先提交，Feishu 发送失败只能影响投递状态，不能回滚采集或告警事实。

## 3. 历史量化讨论

原方案曾讨论使用 `rt_etf_k` 的累计金额差形成 `1/5/15` 分钟采样值，再与上一开市日同窗口真实 1 分钟金额曲线比较。以下是当时尚未批准的设计问题，新算法的口径另行确定。

```text
事件键、窗口边界、09:30 特例
baseline 缺失处理
observe / alert / strong 阈值
跨窗口 cooldown
final/valid 分钟读取契约
旧表是否删除或重建
delivery 表结构
```

缺失分钟、累计金额下降、采样中断、跨午休或基准不完整都不能按 0 处理。这一质量原则可以继续保留，但必须在新 LLD 中用当前表结构和实际上游 contract 重新落地。

## 4. 已失效内容

1. 任何把旧 ETF 激活池写成实时分钟上游选择范围的设计。
2. 候选列表从旧池读取的页面契约。
3. 以历史 1,395 数量估算监控或 Redis 容量。
4. 在实时分钟范围未定前规划清表、重建规则/告警表或新增 delivery 表。
5. 旧阶段表、文件白名单和迁移顺序。

旧 LLD 的独有原则和重入问题已并入下节，不保留第二份阻塞说明。不能只把 active 改名为 eligible 后照旧编码，也不能把 Basic 资格自动当成实时分钟上游选择范围。

## 5. 重新开工门禁

重新设计前必须先完成：

1. ETF 实时分钟流范围、就绪、Redis 保存和 reader 契约拍板。
2. 对当前 monitor pool/rule/alert/minute stat、API、页面、Feishu 和归档 CLI 做新一轮 CodeGraph 审计。
3. 明确哪些现有历史数据保留、哪些 schema 真正需要变化，并单独取得清理授权。
4. 用标准 `etf_mins` 的真实覆盖证明上一开市日基准可用。
5. 配置项、请求预算、窗口时序、事务与通知失败隔离全部写入新 LLD 和测试矩阵。

在此之前，不执行 migration、清表、实时分钟开发、Feishu 改造或页面改造。

## 6. 新 LLD 必须补齐的合同

以下是未来重构的设计输入，不是现行实现已全部满足的验收结论：

1. final/valid reader 的类型、批次、时间、质量字段；监控池是否仍是计算子集，以及与上游覆盖如何求交。
2. 1/5/15 窗口、开盘/09:30、午休、收盘、上一开市日基准和事件键的精确算法；采样中断后重建锚点，累计金额按交易窗口重置。
3. 基准缺失或质量无效时不告警，不按零值；同一事件可升级严重度，同级不重复通知，cooldown 与重启续算必须有测试。
4. 现有 rule/alert/minute stat 的演进方案；逐表保留/迁移/删除清单，不能默认重建。Feishu 是否需要独立 delivery 表、告警提交/发送/回写顺序须另行设计。
5. 实时采集、监控计算、告警提交和通知的故障隔离；Ops 状态失败不得污染行情事实，监控不得写标准分钟表或自行补数。
6. 每批读取量、Redis 状态量、历史查询量、运行耗时及限流预算；API/前端、配置来源、负向测试和生产切换顺序。

当前不新增 monitor schema、不清历史数据、不扩归档 CLI、不实现分钟 reader、不改页面或发源请求。上游合同拍板且重新完成 CodeGraph 影响面审计后，再另行形成可执行 LLD。
