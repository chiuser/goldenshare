# 指数详情本地分钟 API / DTO 合同 v1

> 2026-11-04：§8为已实施的本地r4分钟识别配套摘要，完整字段以[顶底识别LLD](index-detail-top-bottom-recognition-low-level-design-v1.md)为准，完成证据见其§20.7—20.8、§21.14.14及§22.16.6。识别接口的历史读数按 §8 的合同处理。

> 版本：`1.3.0`
> 2026-11-28，三条本地普通分钟接口每页默认 500 根，接受 1–500。见[读取优化 LLD §14](../../../../docs/architecture/technical-indicator-read-optimization-low-level-design-v1.md#minute-page-limit-lld)。
> 本地分钟行情回包增加九转，独立九转查询同期改用算子库。见[九转 LLD §11.3](../../../../docs/architecture/technical-indicator-nine-turn-low-level-design-v1.md#local-index-nine-turn-lld)。历史 Gold 切换证据保留在 §6。
> 命名空间：`/api/v1/wealth/market/index-detail/*`

## 1. 边界

1. 本合同只在 `APP_ENV in {dev, local}`、本地分钟开关开启、正式 Lake 根可读且 DuckDB 可用时挂载；prod/staging 不挂载，访问返回 404。
2. 三个接口都将频率、截止时间和目标根数交给算子库。1／5／15／30／60 分钟读 DG 指数 Gold 标准 K 线 `gold/quote/major_index_mins`。90／120 分钟分别读 DG 指数 Silver 30／60 分钟行情，由算子库按交易时段合成。 `/minutes` 的九转与价格共用一次取数，独立指标与独立九转也使用同口径的 K 线。
3. 1 分钟可返回 09:30。其他六频完整交易日的第一根分别为 09:35／09:45／10:00／10:30／11:00／11:30。
4. bars 与 indicators 必须按完整 `tradeTime` 集合严格相等；不允许后端或前端自行补 bar、删 bar 或按数组位置对齐。
5. 七频均不得返回 `15:01-15:30`；完整交易日最后一根必须精确为 15:00，技术指标同样截止 15:00。
6. `899050.BJ` 属于页面十指数名单，是已知无分钟覆盖的指数。两个接口均返回 `EMPTY + IM_SOURCE_NOT_READY`。
7. Lake 中存在但不属于页面十指数名单的代码，例如 `000680.SH`，返回 `ID_NOT_FOUND`。
8. M5-A 前端开发态指标 Mock 不是 HTTP 接口返回值；M5-B 已删除 Mock provider、标识和专属测试，不保留双源兼容或错误 fallback。

## 2. 请求

### 2.1 路由

```http
GET /api/v1/wealth/market/index-detail/minutes
GET /api/v1/wealth/market/index-detail/minute-indicators
GET /api/v1/wealth/market/index-detail/minute-nine-turn
```

### 2.2 参数

| 参数 | 类型 | 必填 | 规则 |
|---|---|---:|---|
| `tsCode` | string | 是 | trim + upper；必须属于 `majorIndices/CN_A` 十指数名单 |
| `freq` | integer | 是 | 只允许 `1/5/15/30/60/90/120` |
| `startDate` | `YYYY-MM-DD` | 否 | 不得晚于 `endDate` |
| `endDate` | `YYYY-MM-DD` | 否 | 页面默认传当前日线观测日 `asOfTradeDate`，包含当天。省略时由算子库读取最新可用行情 |
| `limit` | integer | 否 | 默认 500，范围 `1..500` |
| `cursor` | string | 否 | v1 URL-safe base64；绑定 dataset/code/freq/start/end/before time |

未知参数、重复参数、非法日期、非法 limit、cursor 解析失败或与当前请求错配均返回 HTTP 400。行情和指标用 `ID_REQUEST_INVALID`，独立九转用 `NT_REQUEST_INVALID`。独立九转只接受 5／15／30／60／90／120 分钟，额外接受原 `debug`。三条接口沿用 5 MB 响应上限，调用方收到响应过大错误后可降低 limit 并使用对应的 cursor。

## 3. 响应 DTO

所有对象 `extra=forbid`，JSON 字段统一 lowerCamelCase。`tradeTime` 以带 `+08:00` 的 ISO-8601 返回。

### 3.1 通用分页与状态

```json
{
  "meta": {
    "count": 500,
    "limit": 500,
    "hasMore": true,
    "nextCursor": "...",
    "startDate": null,
    "endDate": "2026-08-11",
    "observedStartDate": "2026-08-08",
    "observedEndDate": "2026-08-11"
  },
  "dataStatus": {
    "status": "READY",
    "code": null,
    "expectedEndDate": "2026-08-11",
    "observedEndDate": "2026-08-11",
    "message": null
  }
}
```

`dataStatus.status` 只允许 `READY/DELAYED/EMPTY`。文件未覆盖、观测日期落后或已知源不支持时，`code="IM_SOURCE_NOT_READY"`；文件合同或查询错误走非 200 HTTP 错误，不返回伪 `ERROR` 状态。

### 3.2 Bars

```json
{
  "tsCode": "000001.SH",
  "freq": 1,
  "bars": [
    {
      "tsCode": "000001.SH",
      "freq": 1,
      "tradeDate": "2026-08-11",
      "tradeTime": "2026-08-11T09:35:00+08:00",
      "open": 3900.0,
      "high": 3902.0,
      "low": 3899.0,
      "close": 3901.0,
      "vol": 123456.0,
      "amount": 987654321.0,
      "exchange": "SSE"
    }
  ],
  "meta": {},
  "dataStatus": {},
  "nineTurn": null
}
```

`vol` 的单位是股，`amount` 的单位是元。

不返回 `preClose/change/changePct/amplitude/turnoverRate/vwap`，前端不得自行伪造日线字段。

`nineTurn` 为必有字段。1 分钟返回 `null`，其余六频返回 §3.4 的 `NineTurnSeriesDto`。合法空页仍返回该周期的空九转序列。外层 `meta.nextCursor` 供 `/minutes` 续页。

### 3.3 Indicators

```json
{
  "tsCode": "000001.SH",
  "freq": 5,
  "items": [
    {
      "tsCode": "000001.SH",
      "freq": 5,
      "tradeDate": "2026-08-11",
      "tradeTime": "2026-08-11T09:35:00+08:00",
      "ma5": 3900.2,
      "ma10": 3899.8,
      "ma20": 3898.6,
      "ma30": 3897.1,
      "ma60": 3894.3,
      "ma90": 3890.4,
      "ma250": null,
      "bollMiddle": 3898.6,
      "bollUpper": 3908.1,
      "bollLower": 3889.1,
      "macdDif": 1.2,
      "macdDea": 0.9,
      "macd": 0.6,
      "kdjK": 62.0,
      "kdjD": 57.0,
      "kdjJ": 72.0,
      "paramsKey": "ma_5_10_20_30_60_90_250__boll_20_2__macd_12_26_9__kdj_9_3_3",
      "indicatorVersion": 1
    }
  ],
  "meta": {},
  "dataStatus": {}
}
```

MA／BOLL 预热不足时返回 null。MA、BOLL、MACD 和 KDJ 均由算子库计算。`paramsKey` 和 `indicatorVersion` 仍标识原有参数与版本。

### 3.4 九转

- `/minutes.nineTurn` 与 `/minute-nine-turn` 使用同一 `NineTurnSeriesDto`。现有 `subjectType`、`tsCode`、`period`、`markers`、`latestMarker`、`meta`、`dataStatus` 和 `debugInfo` 契约沿用。标记按行情时间升序，图上显示 1–9，`latestMarker` 只对应实际末根 K 线。零计数算匹配，有行情时 `sourceRowCount=matchedRowCount` 且 `missingRowCount=0`。
- 内嵌与独立九转的 `meta.nextCursor` 均为 `index_minute_nine_turn` v1 格式，供独立九转接口继续读取。复用原请求的代码、频率和日期，续页严格早于游标的首根时间。省略截止日时读取最新已发布行情，独立九转 `meta.endDate` 仍记本机上海时区当天，`dataStatus.expectedEndDate` 为 `null`。
- 图表使用行情回包的九转。技术面摘要复用当日已加载的周期，其余周期按原入口加载。北证 50 分钟行情维持空态，六个支持周期的九转序列返回 `EMPTY`。独立九转保留既有 `NT_REQUEST_INVALID`、`NT_NOT_FOUND`、`NT_SOURCE_CONTRACT_INVALID`、`NT_QUERY_FAILED` 类型。其调试回包报告实际行情来源、文件数和耗时。

## 4. 异常

| HTTP | code | 语义 |
|---:|---|---|
| 400 | `ID_REQUEST_INVALID` | 参数、limit 或 cursor 不合法，或响应体超过 5 MB |
| 404 | `ID_NOT_FOUND` | 非页面十指数名单 |
| 500 | `IM_SOURCE_CONTRACT_INVALID` | 路径、Parquet schema、身份、日期、时间键或版本不符合合同 |
| 500 | `IM_QUERY_FAILED` | 查询、资源限制或结果校验失败 |

`/minutes` 的九转计算异常沿用该接口的错误处理。独立常用指标失败时，页面仍展示已返回的 K 线和九转。

401/403 沿用认证层。响应体超过 5MB 按 `ID_REQUEST_INVALID` 拒绝，调用方必须降低 limit 或使用 cursor。

## 5. M5-A Mock 退场与 M5-B 真实 provider 边界

1. M5-A 曾由 Vite 开发态 Mock 输入真实 bars，生成 `indicatorVersion=0` 的可见模拟指标；该实现只作为 Gold 落地前的阶段性开发能力。
2. M5-B 只调用本合同 `/minute-indicators`，以 `tradeTime` 与同窗口 bars 一一对齐。阶段 3 切换后，前端继续按同一合同消费 `paramsKey` 和 `indicatorVersion`。
3. bars 与 indicators 使用相同 `tsCode/freq/startDate/endDate/limit`，但请求生命周期相互隔离：bars 失败时分钟图表 ERROR；bars READY 且 indicators 失败、为空、身份错配或时间键不完整时，保留 K 线并将技术图层标为 PARTIAL。
4. indicators 失败不得清空 bars，不得回退 Mock，也不得用旧频率、旧指数或缓存中的其他指标补齐。
5. M5-B 已删除 Mock provider、`模拟指标` 标识及其专属测试；内部 ViewModel 只允许 `indicatorSource="gold"|"unavailable"`。

## 6. M5-B 正式验收与切换边界

本节记录上一版 Gold 上线验收。当前分页合同及验收见[读取优化 LLD §14](../../../../docs/architecture/technical-indicator-read-optimization-low-level-design-v1.md#minute-page-limit-lld)。

1. Dagster Definitions 已能发现七频率 14 个 Gold 资产及 70 个 blocking checks：技术指标 42 个、状态 28 个。该项已经完成，不再与物理数据就绪状态绑定。
2. Web Reader 与 Orchestrator 的冻结合同必须由静态门禁逐项比较七频率、23 个技术指标列名与类型、`params_key` 和 `indicator_version`；测试只能读取 Orchestrator 源文件，不得让生产 Web 运行时 import Dagster 项目。
3. `/minute-indicators` 的临时 Parquet fixture 必须覆盖七频率、版本错误、重复时间键和 Gold technical 缺失隔离。technical 缺失或损坏不能影响同窗口 Gold bars 的独立读取结果。
4. 正式验收入口为：

```bash
uv run python -m src.scripts.audit_index_minute_gold --runs 10
uv run python -m src.scripts.audit_index_minute_gold --runs 10 --full-alignment
```

第一条执行七频率最新共同分区的合同、唯一键、Gold bars/Gold indicators 时间键对齐和默认 500 根性能矩阵；第二条是历史全量验收入口，不属于 P10 日常切换门禁。原上线涉及的 10,000／5,000 根样本见 §6.2。现改由三个正式 HTTP 路由验收 500 根和续页，以及 501 根在读取前拒绝。两条命令都固定只读正式 `/Volumes/datasource/data_lake`，不接收旧 Lake、staging 或自定义根目录。

5. 正式 Gold 根或任一频率尚无文件时，工具必须输出 `status=SOURCE_NOT_READY`、`code=IM_SOURCE_NOT_READY`，不得把缺失报告为通过，也不得触发 materialize、backfill、sensor、runless event 或任何 Lake 写入。
6. 正式 Gold 物理覆盖、全量时间键对齐、默认性能、10000/5MB 拒绝语义和 5000 根分页门禁通过后，前端已一次性切换真实 provider 并删除 Mock；本节数据门禁与前端门禁均已闭环。

### 6.1 2026-08-12 准备批次验收记录

1. 静态合同与 API fixture 共 42 项通过；覆盖七频率、错误版本、重复时间键、Gold 缺失隔离和现有 Reader 回归。
2. 子系统边界测试 14 项通过；生产 `src/**` 未增加 Orchestrator 运行时依赖，依赖矩阵不变。
3. 文档完整性、Ruff 和 `git diff --check` 通过。
4. 正式只读预检显示 Silver 七频率各有 4,276 个分区，Gold technical 七频率均为 0 个分区；验收工具按合同返回 `SOURCE_NOT_READY / IM_SOURCE_NOT_READY`，未执行性能矩阵，未产生任何写入。

### 6.2 2026-08-13 正式 Gold 验收记录

1. Dagster Definitions 当前发现七频率 14 个 Gold 资产和 70 个 checks，其中 technical 42 个、state 28 个；定向 Definitions/contract/check/sensor/bootstrap 测试 57 项通过。
2. 最终重跑时七频率 Silver 与 Gold technical 各有 4,277 个日期分区；29,939 个频率-日期分区对完成全历史 schema、版本、有限值、唯一键和双向时间键差集检查，缺失、多余和失败数均为 0。
3. Technical/state 正式文件共 59,878 个、总行数 10,150,506；本轮正式 Lake 和 Dagster 写入均为 0。
4. 页面可用九个指数、七频率、每组 10 次、默认 500 根共 630 个只读查询样本全部 READY；频率级 P95 为 282.243–322.982ms，低于 1.5s 目标和 5s 硬门禁。
5. 代表性上证 1 分钟 `limit=10000` 在 408.752ms 内因超过 5MB 正确返回 `ID_REQUEST_INVALID`；固定 `limit=5000` 返回 3,181,443 bytes，耗时 334.441ms，cursor 与下一页时间顺序均有效。
6. 首轮全历史执行恰逢 2026-08-12 Silver 新分区先于部分 Gold 落地，30/60/90/120 分钟按合同返回 `SOURCE_NOT_READY`；待七频率追平后从头重跑并得到上述 READY 结果，证明工具不会把变化中的覆盖状态误判为通过。
7. 前端已同时请求同窗口 bars/indicators，真实 MA/BOLL/MACD/KDJ 可见；1/60/120 分钟、七字段 Tooltip、北证50局部 EMPTY 与切回日线均通过 1600×1200 浏览器验收，日线与分钟图表区/右栏几何差值为 0px，页面无 `模拟指标` 文案。

## 7. 版本记录

| 版本 | 日期 | 变更摘要 | 负责人 |
|---|---|---|---|
| 1.3.0 | 2026-11-25 | 分钟行情与独立摘要改用算子库九转，保留各自的 v1 游标 | Codex |
| 1.2.0 | 2026-11-24 | 本地七频行情和指标接入算子库，保留 v1 游标，移除指标回包的 `observationCount` | Codex |
| 1.1.0 | 2026-08-14 | 完成 P10：bars 从历史 Silver 合同切换到正式 Gold canonical bars，无 fallback；同步七频时间键和本地业务读取验收口径 | Codex |
| 1.0.4 | 2026-08-13 | 完成真实 Gold provider、bars-only Partial、Mock 清零和浏览器验收；以 4,277×7 分区最终重跑更新全历史、性能、10000 拒绝与 5000 正常分页证据 | Codex |
| 1.0.3 | 2026-08-13 | 回填正式 Gold 全历史覆盖、对齐和性能证据；澄清 10000 参数上限与 5MB 优先门禁，冻结 10000 拒绝语义 + 5000 正常分页验收；定义真实 provider、bars-only PARTIAL 和 Mock 彻底退场边界 | Codex |
| 1.0.2 | 2026-08-12 | 记录 70 checks 注册已完成，冻结跨边界合同静态门禁、七频率异常 fixture 与只读正式 Gold 验收入口；物理覆盖、对齐、性能和前端切换继续留在 M5-B | Codex |
| 1.0.1 | 2026-08-11 | 回填 M5-A 实现状态与验收：七频率、cursor/5MB/5000 分区门禁、正式 Silver 性能、北证50 EMPTY、开发态 Mock v0 与生产 404 均通过 | Codex |
| 1.0.0 | 2026-08-11 | 冻结 local-only 双接口、Silver bars、Gold indicators、状态/异常/cursor/5MB 边界与 M5-A 开发态 Mock 例外 | Codex |


<a id="8-r4分钟顶底识别目标合同"></a>

## 8. r4.1 分钟顶底识别合同

r4.1 的同根 DIF 取消与新钝化、事件顺序、显示标志及版本身份见[顶底识别 LLD §23](index-detail-top-bottom-recognition-low-level-design-v1.md#r41-lld)。

本节仅约束独立`minute-xxm-signals`，不修改minutes/minute-indicators行情合同，不开放生产分钟。识别规则、六字段参照、统一structures、普通/debug、版本和全部校验必须执行[顶底识别LLD§2—5](index-detail-top-bottom-recognition-low-level-design-v1.md)；本节不维护第二份字段表。当前schema、query/API及Python/TS消费者已完成同步；本次仅修正文书状态，不改运行接口。

### 8.1 请求及环境

`GET /api/v1/wealth/market/index-detail/minute-xxm-signals`，鉴权保持；成功200已显式发送Cache-Control:no-store，错误沿原处理器，不新增header。

| 参数 | 规则 |
|---|---|
| tsCode | 必填。trim+upper 后接受[指数扩展方案](../../../../docs/product/wealth-top-bottom-recognition-index-expansion-plan-v1.md)的九个指数。非法格式返回 400，其他合法标的返回 404 |
| freq | 必填文本 30/60/90/120，对应 m30/m60/m90/m120。不接受 period 代替或其他分钟周期 |
| startDate/endDate | 可选非空YYYY-MM-DD且开始≤结束；仅响应窗口，不截断算法历史 |
| limit | 缺省500，1..2000，无cursor |
| debug | 缺省或文本0普通，文本1辅助；非法空/值、未知/重复参数400 |

服务端最终Settings必须显式dev/local且原分钟capability可用才装配，reader使用同一Settings；生产/缺配置/未知环境无路由、无源读取或计算，debug不得绕过。日线不依赖分钟能力，普通分钟行情/九转边界不变。

### 8.2 响应及分钟专属要求

- 识别版本固定为 `xxm-direction-v0.5-r4.1`，`specHash` 绑定完整 `MAIN_SPEC`。普通与 debug 字段和结构关系按 LLD §5.3、§23.2 及[日线合同 §10](index-detail-api-contract-v1.md)执行。
- source.kind=minute_gold、indicatorVersion为当前Gold整数版本；time保留ISO精确完成时刻和+08:00，不截成日期、不拿当日15:00补latest或空值。
- 分钟完成时点以现有代码中的 `source.ENDPOINTS` 为准，各周期沿用同一 SSE 开市日规则。
- 源Gold价格/指标按ts_code/freq/trade_date/trade_time严格配对，保留原close/DIF/DEA/柱，不补值、不重算实际MACD。
- 普通响应不带辅助对象；debug只有实际参照、结构关联和统一structures。等待、旧顶/底历史集合、追溯撤销事件在两种模式均禁止。历史引用和asOf投影与日线同规则，不能因旧结构形成点在窗口外而误拒。

### 8.3 预算、错误与交接

识别总4秒、并发2、≤2000根/1MiB、缓存64MiB/16系列，完整/公开校验及一次编码均计入；不是行情接口5秒/5MB限额。query返回已校验bytes，API发送同一正文并显式设置成功Cache-Control:no-store，错误header保持现处理器；普通/debug复用内部计算、分别投影，模式不改变编号。

HTTP沿已登记XXM错误、原code/message/request_id及鉴权。直接query缺分钟reader的现有503例外保持，正常HTTP装配先保证分钟能力；生产未注册由框架404，不伪造EMPTY。

新核心、内部类型/恢复/聚合已先按LLD§11完成，再于同一P3同步完整新身份、公开模型/API和TS客户端/Hook/悬停，不保留旧字段兼容或发布混配版本。P3第4步已完成必要参数/真实辅助组件和静态拆分；P4已完成App环境、动态挂载、真实分钟来源/预算和管理员页面验收，内部测试不能代替这些证据。当前实现与验收分别见LLD§20.7—20.8/§21.14.14；有用工具在P4使用前已迁移，旧执行链在P5第二步已清退，删后整体回归见§22.16.6，不重做旧捕获或旧算法等价核验。

本节2026-10-31 r4配套修订已实施（完成依据见LLD§19—20、§21.14.14及§22.16.6）：同日线detector v0.4-r4，使用LLD§2.3新完整结构字段。首次反色起逐根比价，单根同色段结束继续，首个至少两根同色段完整结束正常停止；保留全部计算事件，同根同向旧价格CANCEL+新activation仅前者displayOnChart=False。公开普通/debug根events均有该必填严格bool，图上一致、debug仍可核完整事实；不把分钟时间截成日期来决定同根。原分钟行情/来源/生产禁用及预算不变，接口/Python/TS消费者已按原阶段同批迁移，不加兼容开关。
