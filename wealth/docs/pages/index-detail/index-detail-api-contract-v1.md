# 指数详情页正式 API / DTO 合同 v1

> 2026-11-30｜§5.9 的主要指数日线趋势通道合同已随 `43e72c650` 发布。本地和 Prod 正式只读验收通过，需求已收尾。 [正式验收记录](../../../../docs/architecture/technical-indicator-kline-composition-refactor-low-level-design-v1.md#major-index-daily-trend-channel-stage3-audit)

> 2026-11-30｜阶段 7 正式验收通过。Prod Web 版本 `252a0dc3f` 已移除旧独立日线九转，旧路径返回 404，OpenAPI 已移除该路径。日线九转继续随 §5.7 的日 K 返回。 [阶段 7 正式验收](../../../../docs/architecture/technical-indicator-nine-turn-low-level-design-v1.md#index-daily-nine-turn-stage-7-prod-acceptance)

> 2026-11-29｜合同 `1.8.0` 已随 `dcb79bad0` 发布。Prod 主要指数普通和核验日 K 统一使用基础行情和算子库，首屏盘口共用各指数起点。日线每页最多 500 根。Prod 普通页和调试 API 已通过正式只读验收。 [阶段 6 正式验收](../../../../docs/architecture/technical-indicator-nine-turn-low-level-design-v1.md#index-daily-nine-turn-stage-6-prod-acceptance) · [阶段 5 补充 LLD](../../../../docs/architecture/technical-indicator-nine-turn-low-level-design-v1.md#prod-index-daily-source-alignment-lld)

> 2026-11-25 历史记录。趋势通道专项第三阶段完成了上证日 K 四轨及普通、调试、OpenAPI 和页面类型的技术验收。 [原专项验收与收尾](../../../../docs/architecture/technical-indicator-trend-channel-low-level-design-v1.md#trend-stage3-results)

> 2026-11-29。合同 `1.7.0` 定义本地和 Prod 普通、核验日 K 的九转回包，见 §5.7。后端阶段 5 与页面阶段 6 同批发布。独立日线查询在阶段 7 退场前继续适用 §5.8。 [九转 LLD §13](../../../../docs/architecture/technical-indicator-nine-turn-low-level-design-v1.md#index-daily-nine-turn-retirement-lld)

> 2026-11-22。本地全部支持指数的日 K 首屏与向左翻页已验收，每批最多 500 根。见[日 K 合同 §5.7](#local-index-daily-kline-api)和[浏览器验收记录](index-detail-low-level-design-v1.md#local-index-daily-history-browser-acceptance)。

> 2026-11-22。合同 `1.5.0` 为阶段二指数周月线接口，适用范围见 §4.3 和 §5.6。阶段三页面接入另行实施。

> 2026-11-10。普通与核验接口拆分及主要指数量化结构读取见 [§11](#11-普通与核验接口拆分)。§10 保留拆分前的 r4.1 历史合同。

> 2026-11-05：上证日K接入合同 `1.4.0` 已定稿，待实现和验收。仅变更 §5.5 指定的上证日K请求。当前已实现合同仍为 `1.3.2`。趋势历史范围由[趋势接口合同 §5.1](../../../../docs/architecture/sse-daily-trend-channel-realtime-computation-low-level-design-v1.md#trend-history-range-api)定义。

> 2026-11-04：§10为已实施的本地r4日线识别配套摘要；完整字段和实现依据统一见[顶底识别LLD](index-detail-top-bottom-recognition-low-level-design-v1.md)§2—5，P3/P4及P5删后回归证据见其§20.7—20.8、§21.14.14和§22.16.6。当日只修正文书状态，§1—9所记的 `1.3.2` 接口及 `debugInfo` 规则照旧。

> 2026-11-04 用户验收通过：`1.3.2` 仅调整成分行情缺失的状态和异常触发，不增删响应字段。代码、隔离回归、本机真实只读 API 与页面已验证；本次收尾提交，不执行推送或部署，不表示生产已生效。§4.3、§6.3 的规则及[LLD §25](./index-detail-low-level-design-v1.md#index-constituent-missing-quote-20261020)记录本次实现与验收边界。

> 合同版本：`1.3.2`（已实现，2026-11-04 用户验收通过；本次不部署）
>
> 冻结日期：2026-10-20；`1.3.1` 历史冻结日期为 2026-08-17
>
> 状态：M1～M5-B 与 S7/M5 已实现；S7/M5 仅升级 page-init 九转 capability，不扩展股票详情或主要指数卡片 DTO。

## 1. 合同边界

本合同冻结三个正式日线接口及指数详情页的环境能力声明：

1. `GET /api/v1/wealth/market/index-detail/page-init`
2. `GET /api/v1/wealth/market/index-detail/kline`
3. `GET /api/v1/wealth/market/index-detail/weights`

趋势通道见 §5.9。两端日线九转随 §5.7 的日 K 返回。旧独立日线九转的退场状态见 §5.8。page-init 声明当前环境支持的九转周期。分钟图及技术面摘要的分钟九转取数见[本地分钟 API 合同](index-detail-minutes-api-contract-v1.md#34-九转)。

## 2. 全局序列化规则

1. 成功响应使用 lowerCamelCase；现有全局错误响应中的 `request_id` 保持 snake_case。
2. 所有日期为 `YYYY-MM-DD`，时间为带时区 ISO-8601。
3. 数值使用 JSON number；缺失值使用 `null`，禁止 `NaN/Infinity/"--"/0` 代替缺失。
4. 数组字段永远存在；没有元素时返回 `[]`，不返回 `null`。
5. 本文列出的响应字段在各自响应形状内均为 required；nullable 不等于 optional。日 K 的 `meta` 必有 `nextEndDate`，周月线见 §5.6。
6. 页面初始化、日线和权重的普通响应固定返回 `debugInfo: null`，各自的 `/debug/` 地址返回完整对象。
7. Pydantic DTO 使用 `ConfigDict(extra="forbid")`；TypeScript 不使用 index signature 或 `unknown` 扩展响应。
8. 数据库字段名只允许出现在 query/mapper，不进入 HTTP DTO。

## 3. 共用类型

```ts
type IndexDetailDataStatusValue = "READY" | "DELAYED" | "PARTIAL" | "EMPTY";
type IndexDetailDirection = "UP" | "DOWN" | "FLAT" | "UNKNOWN";
type IndexDetailSeverity = "info" | "warn" | "error";

interface IndexDetailPageContextDto {
  market: "CN_A";
  tradeDate: string;
  prevTradeDate: string | null;
  isTradingDay: boolean;
  sessionStatus: "PRE_OPEN" | "TRADING" | "BREAK" | "CLOSED";
  timezone: "Asia/Shanghai";
  generatedAt: string;
  source: "explicit" | "default";
}

interface IndexDetailDataStatusDto {
  status: IndexDetailDataStatusValue;
  expectedTradeDate: string;
  observedTradeDate: string | null;
}
```

`ERROR` 和 `FORBIDDEN` 不伪装成 HTTP 200 的 `dataStatus`：

1. Loading 是前端请求阶段。
2. 401/403 由认证层处理。
3. 404/400/500 使用错误响应。
4. `dataStatus` 只表达成功响应内的数据就绪程度。

状态优先级：`EMPTY > PARTIAL > DELAYED > READY`。HTTP 错误优先于所有成功状态。

### 3.1 debug 合同

```ts
type IndexDetailDebugModule =
  | "pageInit"
  | "quote"
  | "dailyBasic"
  | "breadth"
  | "kline"
  | "weights";

type IndexDetailExceptionModule =
  | "indexDetail"
  | "indexDetailPageInit"
  | "indexDetailKline"
  | "indexDetailWeights";

type IndexDetailExceptionCode =
  | "ID_REQUEST_INVALID"
  | "ID_NOT_FOUND"
  | "ID_SOURCE_EMPTY"
  | "ID_SOURCE_DELAYED"
  | "ID_FACTOR_PARTIAL"
  | "ID_BASIC_DAILY_PARTIAL"
  | "ID_BASIC_BREADTH_PARTIAL"
  | "ID_WEIGHT_EMPTY"
  | "ID_WEIGHT_CONTRIBUTION_PARTIAL"
  | "ID_QUERY_FAILED";

interface IndexDetailModuleDebugDto {
  module: IndexDetailDebugModule;
  status: IndexDetailDataStatusValue | "ERROR";
  expectedTradeDate: string;
  observedTradeDate: string | null;
  rowCount: number | null;
  missingCount: number | null;
}

interface IndexDetailExceptionDto {
  module: IndexDetailExceptionModule;
  code: IndexDetailExceptionCode;
  severity: IndexDetailSeverity;
  message: string;
}

interface IndexDetailDebugInfoDto {
  modules: IndexDetailModuleDebugDto[];
  exceptions: IndexDetailExceptionDto[];
}
```

debug 信息不得返回 SQL、Lake 绝对路径、环境变量、连接信息、凭据或 Python exception repr。

## 4. `GET /page-init`

### 4.1 请求

| 参数 | 类型 | required | 冻结规则 |
|---|---|---:|---|
| `tsCode` | string | 是 | trim + upper；必须属于 `majorIndices/CN_A` 10 code |
| `tradeDate` | ISO date | 否 | 隐藏锚点；页面不提供日期选择器 |

未知参数、日期或代码解析失败统一返回 `ID_REQUEST_INVALID`；code 语法合法但不属于 10 code 返回 `ID_NOT_FOUND`。

### 4.2 响应

```ts
interface IndexDetailIdentityDto {
  tsCode: string;
  name: string;
  market: string | null;
  category: string | null;
  publisher: string | null;
  tags: string[];
}

interface IndexDetailQuoteDto {
  tradeDate: string;
  point: number | null;
  change: number | null;
  changePct: number | null;
  direction: IndexDetailDirection;
  open: number | null;
  high: number | null;
  low: number | null;
  preClose: number | null;
  vol: number | null;
  amount: number | null;
}

interface IndexDetailDailyBasicDto {
  tradeDate: string;
  pe: number | null;
  peTtm: number | null;
  pb: number | null;
  turnoverRate: number | null;
  floatMv: number | null;
  totalMv: number | null;
}

interface IndexDetailConstituentBreadthDto {
  tradeDate: string;
  weightTradeDate: string;
  upCount: number;
  flatCount: number;
  downCount: number;
  totalConstituentCount: number;
  matchedCount: number;
  missingCount: number;
  dataStatus: IndexDetailDataStatusDto;
}

type IndexDetailPeriod = "day" | "week" | "month" | "m1" | "m5" | "m15" | "m30" | "m60" | "m90" | "m120" | "timeShare";
type IndexDetailMinuteFrequency = 1 | 5 | 15 | 30 | 60 | 90 | 120;
type IndexDetailNineTurnPeriod = "day" | "5" | "15" | "30" | "60" | "90" | "120";

interface IndexDetailPageInitResponseDto {
  pageContext: IndexDetailPageContextDto;
  asOfTradeDate: string | null;
  index: IndexDetailIdentityDto;
  quote: IndexDetailQuoteDto | null;
  dailyBasic: IndexDetailDailyBasicDto | null;
  constituentBreadth: IndexDetailConstituentBreadthDto | null;
  chartDefaults: {
    defaultPeriod: "day";
    availablePeriods: IndexDetailPeriod[];
    availableMainOverlays: Array<"MA" | "BOLL" | "TREND_CHANNEL">;
    availableIndicatorTabs: Array<"VOL" | "amount" | "MA" | "MACD" | "KDJ" | "BOLL">;
  };
  capabilities: {
    supportsTimeShare: boolean;
    supportsWeeklyMonthly: boolean;
    supportsMinute: boolean;
    minuteFrequencies: IndexDetailMinuteFrequency[];
    supportsTrendChannel: boolean;
    supportsNineTurn: true;
    nineTurnPeriods: IndexDetailNineTurnPeriod[];
    supportsTechnicalConclusion: false;
    supportsTradePlanEntry: true;
  };
  dataStatus: IndexDetailDataStatusDto;
  debugInfo: IndexDetailDebugInfoDto | null;
}
```

### 4.3 状态与字段规则

1. `pageContext.tradeDate` 是期望完成交易日。
2. `asOfTradeDate` 是该指数不晚于 `pageContext.tradeDate` 的最新行情日期，与 `quote.tradeDate` 一致，用作首批日 K 的 `endDate`。
3. 普通及核验盘口从同一根基础指数日线读取日期、四价、成交量和成交额。本地读 DG 普通指数日线，Prod 读 `core_serving.index_daily_serving`。盘口及日 K 共用该指数在当前环境核实的可服务起点。两端均映射 `close -> point`、`change_amount -> change`、`pct_chg -> changePct`，成交量单位为手，成交额为千元。direction 按涨跌幅的正、负、零及空值分别映射为 UP、DOWN、FLAT、UNKNOWN。
4. 无 quote：`asOfTradeDate=null`、quote/dailyBasic/breadth 为 null、页面 `EMPTY`。
5. `dailyBasic` 只查 `tradeDate=asOfTradeDate` 的 `pe/pe_ttm/pb/turnover_rate/float_mv/total_mv`；无同日行时为 null，不向前取旧值。
6. breadth 先取 `max(weight.trade_date) <= asOfTradeDate` 的源权重批次，再只保留能在 `security_serving` 识别为 A 股的成分：`security_type=EQUITY`、`exchange in (SSE,SZSE,BSE)`、`curr_type=CNY`。源批次中的 B 股不属于页面成分范围，不进入 `totalConstituentCount/missingCount`，也不触发 PARTIAL。
7. A 股成分的涨跌分类按以下优先级解析：同日 `equity_daily_bar.pct_chg` 非空时按 `> 0 / = 0 / < 0` 分类；同日行情为空但 `equity_suspend_d` 存在 `suspend_type=S` 时按 `pct_chg=0` 计入 FLAT；两者都不存在时才计入 missing。日线有值时不得被停牌记录覆盖。
8. `matchedCount` 表示已完成涨跌分类的 A 股成分数，包括有同日涨跌幅的成员和已确认停牌并按 FLAT 处理的成员。`upCount + flatCount + downCount = matchedCount`；`matchedCount + missingCount = totalConstituentCount`。
9. 无权重批次时 breadth 为 null；不是三项 0。
10. 同根基础指数日线的 `vol/amount` 缺失时，对应字段为 null，调试信息沿用 `ID_FACTOR_PARTIAL` 并注明缺失的行情字段。量额有缺项、dailyBasic 缺行或缺字段、breadth 为 null 均使 page-init 为 PARTIAL，对应调试码为 `ID_FACTOR_PARTIAL`、`ID_BASIC_DAILY_PARTIAL` 或 `ID_WEIGHT_EMPTY`。有效批次中的 A 股 `missingCount>0` 只记录覆盖事实，不单独令 breadth 或 page-init 为 PARTIAL。缺失成分不计入 flat，数量恒等式不变。
11. 无 partial 原因且 observed 早于 expected 时为 DELAYED。
12. `supportsTrendChannel=true` 只允许 `000001.SH`；其余 9 个 code 为 false 且 overlays 不含 `TREND_CHANNEL`。
13. 分钟能力关闭时，`availablePeriods` 不含分钟周期，`minuteFrequencies` 为空。两种指数周月线算子位置和对应接口同时就绪、运行配置支持每页 500 根时，`availablePeriods` 在 `day` 后列出 `week`、`month`，`supportsWeeklyMonthly=true`。否则两项均不开放。普通、核验接口的周月和本地分钟能力使用同一判断，默认仍为 `day`。
14. 仅普通、未指定 `tradeDate`、有日线报价的沪深指数按当日确认的生效名单决定 `supportsTimeShare`。仅为真时在 `availablePeriods` 末尾追加一次 `timeShare`。核验页、指定日期、无报价、范围外、读取失败或名单不可用均不开放。已确认休市允许打开查看状态。分时与 `supportsMinute` 独立，不扩展 K 线或九转参数。
15. 选中后独立调用 `GET /api/v1/realtime/index-rt-min?ts_code=000001.SH`。按[Prod 查询合同 §6](../../../../docs/architecture/realtime-index-minute-stream-low-level-design-v1.md#time-share-contract)和[分时 LLD §2](index-detail-time-share-low-level-design-v1.md)执行。顶层 `base_pending` 和正式分钟 `change / volume_direction` 必返，后两项允许空。错误见[统一登记](../../system/exception-code-registry.md)。
16. `supportsTradePlanEntry=true` 只表示顶部入口存在；技术结论和任何数据 effect 都不得触发交易动作。
17. `supportsNineTurn=true` 表示指数详情支持日线九转。当前窗口没有 1–9 标记时仍可返回空列表。本地和 Prod 按 §5.7、§5.8 取得标记。
18. 指数分钟行情能力启用时，`nineTurnPeriods` 返回 `day,5,15,30,60,90,120`，其余环境为 `["day"]`。
19. page-init 与 App 的两条分钟行情及独立分钟九转路由使用同一个指数分钟行情能力判断。页面按 `nineTurnPeriods` 判断九转能力。
20. 两端请求早于该指数核实的历史起点，或该日期及之前无可服务行情，返回成功空盘，`quote` 和 `asOfTradeDate` 为 null。源读取失败仍返回 HTTP 500 / `ID_QUERY_FAILED`。已发布行情落后于期望日期时，保留实际日期及现有状态优先级。

## 5. `GET /kline`

### 5.1 请求

| 参数 | 类型 | required | 默认/规则 |
|---|---|---:|---|
| `tsCode` | string | 是 | 同 page-init |
| `period` | `day` / `week` / `month` | 否 | 默认 `day`，周月线仅在 §4.3 所述能力就绪时开放。其它值拒绝。 |
| `endDate` | ISO date | 否 | 首批传 `page-init.asOfTradeDate`。日线及周月线续页传上一成功页的 `meta.nextEndDate`。包含此日，省略时日线沿用行情上下文，周月线取该指数最近实际日行情日期。 |
| `limit` | integer | 否 | 默认 300。日线和周月线范围均为 1–500。 |

日、周、月线的普通和调试请求传入 `startDate` 或 `adjustment` 均返回 HTTP 400 / `ID_REQUEST_INVALID`。本地和 Prod 使用同一参数规则。 [起始日退场设计](../../../../docs/architecture/technical-indicator-read-optimization-low-level-design-v1.md#prod-kline-start-date-retirement)

### 5.2 响应

```ts
interface IndexKlineBarDto {
  tradeDate: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  preClose: number | null;
  change: number | null;
  changePct: number | null;
  amplitude: number | null;
  vol: number | null;
  volDisplay: string | null;
  amount: number | null;
  factors: {
    ma: {
      ma5: number | null;
      ma10: number | null;
      ma20: number | null;
      ma30: number | null;
      ma60: number | null;
      ma90: number | null;
      ma250: number | null;
    };
    boll: {
      upper: number | null;
      middle: number | null;
      lower: number | null;
    };
    macd: {
      dif: number | null;
      dea: number | null;
      macd: number | null;
    };
    kdj: {
      k: number | null;
      d: number | null;
      j: number | null;
    };
  };
}

interface IndexDetailKlineResponseDto {
  pageContext: IndexDetailPageContextDto;
  indexRef: {
    tsCode: string;
    name: string | null;
  };
  period: "day" | "week" | "month";
  bars: IndexKlineBarDto[];
  meta: IndexDetailKlineMetaDto | IndexDetailSseKlineMetaDto;
  dataStatus: IndexDetailDataStatusDto;
  debugInfo: IndexDetailDebugInfoDto | null;
}

interface IndexDetailKlineMetaDto {
  count: number;
  limit: number;
  startDate: string | null;
  endDate: string | null;
}

interface IndexDetailSseKlineMetaDto extends IndexDetailKlineMetaDto {
  nextEndDate: string | null;
}
```

普通及核验的全部日线和周月线使用带 `nextEndDate` 的响应。

### 5.3 唯一字段来源

本地读取 DG 普通指数日线，Prod 读取 `core_serving.index_daily_serving`。一次算子请求使用同一批基础行情计算指标及九转。周月线按 §5.6。

| DTO | 来源 |
|---|---|
| 日期、四价、昨收、涨跌、涨跌幅 | 本批基础指数日线，`pct_chg -> changePct` |
| `vol/amount` | 同一根基础指数日线的量额，单位为手、千元 |
| `volDisplay` | 现有日线成交量格式化方法处理同一行成交量 |
| MA、BOLL、MACD、KDJ | 同批算子结果，MA 周期为 5、10、20、30、60、90、250 |
| amplitude | `(high-low)/preClose*100`，缺输入或昨收为 0 时为 null |
| 日线四轨、日线九转 | §5.9、§5.7 所列同批算子结果 |

### 5.4 排序、null 与状态

1. 日期按升序返回，`meta.count=bars.length`，`meta.limit` 是请求根数。
2. `meta.startDate=null`。显式休市日的 `meta.endDate` 仍是请求日期，日 K 最后一根以已选行情为准。
3. 正常历史不足按实际历史计算，MA、BOLL 未满窗口留空。起点以内有应到的行情却缺根，或指标结果日期、字段与目标不一致时，返回 HTTP 500 / `ID_QUERY_FAILED`。
4. 有行情但辅助量额等字段缺失，或窗口已满而原可用指标为空时，保留 K 线并按 `PARTIAL` 及原调试码呈现。

<a id="sse-daily-kline-api"></a>
### 5.5 指数日 K 历史分页

普通及核验接口、全部已支持指数适用。业务给算子提供截止日和期望根数，起点由数据源确定。Prod 的起点见[各指数已核实起点](../../../../docs/architecture/technical-indicator-nine-turn-low-level-design-v1.md#prod-index-daily-history-origins)，首屏盘口使用同一规则。

- `meta.nextEndDate` 必有。本页满额、起点内仍有更早行情时，取本页前一根的交易日。短页、空页和恰好满页到头时均返回 null。
- 将非空游标原样传为下一页 `endDate`。失败后用同指数、同截止日和根数重试。请求早于起点时返回 HTTP 200、`bars=[]`、`meta.nextEndDate=null` 和 `EMPTY`。
- 本次预期日期按截止日对应的最近开市日确定，实际末根日期作为观测日期。无可用开市日期时，空页的期望日期用本次查询上界。
- 普通接口的 `debugInfo` 为 null，核验接口给出相同业务回包和诊断对象。

### 5.6 指数周线和月线（1.5.0）

普通和核验路由均支持现有主要指数名单。复用原行情及指标字段，`period` 回显 `week` 或 `month`。每周期一根，按实际截止交易日正序返回。选页按实际截止日包含上下界。`meta.endDate` 是本次有效查询上界，`nextEndDate` 是本页之前最近一根的实际截止日。没有更早且符合范围的行情时，该字段为 `null`，满页、短页、空页均返回该字段。

周月行情来自 DG 的正式指数周线、月线 Silver，或 Prod 的 `core_serving.index_weekly_serving`、`core_serving.index_monthly_serving`。同次调用算子得到四价、量额及 MA、BOLL、MACD、KDJ，逐根核对实际截止日期后组包。量为手，额为千元，涨跌幅为百分数，`volDisplay` 与振幅算法沿用日线。指标历史不足时按已有有效行情计算，未满窗口的 MA、BOLL 留空。

按 `EMPTY > PARTIAL > DELAYED > READY` 归类。真实无历史时返回空页，有已有行情而更新未到预期交易日时保留实际数据，读源失败、应有历史缺根或结果日期对不上时返回 `ID_QUERY_FAILED`。普通 `debugInfo=null`，核验接口附加对应周期的诊断。

例如调用 `/kline?tsCode=000001.SH&period=week&endDate=2026-11-20&limit=500`，返回的 `meta` 为 `{"count":500,"limit":500,"startDate":null,"endDate":"2026-11-20","nextEndDate":"2017-02-10"}`。下一页把 `2017-02-10` 原样作为 `endDate`。详细日期及验收规则见[指数周月线 LLD](index-detail-weekly-monthly-low-level-design-v1.md)。

<a id="local-index-daily-kline-api"></a>
### 5.7 本地与 Prod 指数日 K 九转

两端的日线首屏和续页均按 §5.5 取得实际行情与前置历史，同一次算子请求从收盘价计算九转。每页必有 `nineTurnMarkers` 和 `nineTurnDataStatus`，其日期均对应本页行情。鉴权、请求 URL 和字段命名沿用原合同。独立九转查询见 §5.8。

```ts
interface IndexDailyNineTurnMarkerDto {
  tradeDate: string;  // YYYY-MM-DD，与本批实际日 K 交易日对应。
  tradeTime: null;
  direction: "UP" | "DOWN";
  sequenceNumber: 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9;
  completed: boolean;  // 第 9 根时为 true。
}

interface IndexDailyNineTurnFields {
  period: "day";
  nineTurnMarkers: IndexDailyNineTurnMarkerDto[];
  nineTurnDataStatus: {
    status: "READY" | "DELAYED" | "EMPTY" | "PARTIAL" | "ERROR";
    code: string | null;
    message: string | null;
    expectedEndDate: string;
    observedEndDate: string | null;
  };
}
```

- 标记按交易日升序，每日最多一枚。预热日期不返回。零计数及超过 9 的计数仍计入覆盖。普通地址返回 `debugInfo: null`，核验地址返回原诊断对象，两端九转字段相同。
- 九转期望日期取日 K 的 `dataStatus.expectedTradeDate`，观测日期取本页最后一个有合法九转结果的交易日。无行情或全未匹配为 `EMPTY / NT_SOURCE_NOT_READY`。部分日期未匹配为 `PARTIAL / NT_ALIGNMENT_PARTIAL`。全覆盖但观测日期早于期望日期为 `DELAYED / NT_SOURCE_NOT_READY`。全覆盖且达到期望日期为 `READY`，没有 1–9 标记时返回 `[]`。
- 行情读取、计算或日期字段验证失败沿用日 K 整页错误。统一算子路径的成功回包只填写按本页计算得出的九转状态。
- 阶段 6 普通页及调试页的首批和续页都读取同一份日 K 回包里的标记、状态和游标。盘口成功后，首批日 K 失败只以原参数重发日 K，续页失败保留已显示行情及原游标。图表和技术面日线摘要不再请求 §5.8，技术面分钟周期仍按原分钟合同补取。指数周月线沿用 §5.6。 [页面验收与重试](../../../../docs/architecture/technical-indicator-nine-turn-low-level-design-v1.md#index-daily-nine-turn-stage-6-isolated-audit)

<a id="local-index-daily-nine-turn-api"></a>
### 5.8 指数日线九转独立查询退场

阶段 7 已从本地和 Prod 配置移除 `GET /api/v1/wealth/market/index-detail/nine-turn`。Prod 已实测旧地址返回 HTTP 404，OpenAPI 无该路径。指数日线九转由 §5.7 的日 K 同批返回。分钟行为继续遵循[本地分钟 API 合同](index-detail-minutes-api-contract-v1.md#34-九转)。

旧接口的鉴权、参数、分页和结果说明见[阶段 6 历史合同](https://github.com/chiuser/goldenshare/blob/dcb79bad0299a3a11403606328267edb3b27c24e/wealth/docs/pages/index-detail/index-detail-api-contract-v1.md#local-index-daily-nine-turn-api)。线上版本、日志和请求结果见[阶段 7 正式验收记录](../../../../docs/architecture/technical-indicator-nine-turn-low-level-design-v1.md#index-daily-nine-turn-stage-7-prod-acceptance)。

<a id="index-trend-channel-operator-api"></a>
### 5.9 主要指数趋势通道随日 K 返回（扩展阶段 1 后端合同）

适用 `majorIndices / CN_A` 名单内十个指数的日线。普通 `GET /api/v1/wealth/market/index-detail/kline` 与对应 `/debug/kline` 沿用鉴权和日期参数，省略 `period` 按日线，省略 `limit` 按 300，每页允许 1–500 根。首批按截止日取数，续页用原 `meta.nextEndDate`。本地与 Prod 各自的游标和历史下界按 §5.5。普通及调试 `page-init` 均声明 `supportsTrendChannel=true`，`availableMainOverlays` 包含日线的 `TREND_CHANNEL`。周月线按 §5.6，分钟线按[分钟合同](index-detail-minutes-api-contract-v1.md)。

目标成功页每根 `bars[].factors` 在原 MA/BOLL/MACD/KDJ 外增加必有对象：

```ts
interface IndexTrendChannelFactorsDto {
  shortUpper: number; // 最高价的25周期EMA，指数点。
  shortLower: number; // 最低价的25周期EMA，指数点。
  longUpper: number;  // 最高价的90周期EMA，指数点。
  longLower: number;  // 最低价的90周期EMA，指数点。
}
// 每根日 K 的 factors.trendChannel 使用此类型，四个字段均必有且为有限数值。
```

四轨由同一次算子请求计算，与本批行情按日期对应。算子固定使用目标页前的 500 根预热，到历史起点不足 500 根时据实初始化。回包只包含目标页。扩展按相同输入窗口逐根核对独立 EMA，连续历史偏差的记录见[扩展 LLD §10.3](../../../../docs/architecture/technical-indicator-kline-composition-refactor-low-level-design-v1.md#major-index-daily-trend-channel-precision)。

`IndexDailyKlineFactorsDto` 和 `IndexDailyKlineBarDto` 声明四轨。两种环境的普通地址使用 `IndexDetailDailyKlineResponseDto`，调试地址使用 `IndexDetailDailyKlineDebugResponseDto`，两者共用日线数据模型。普通地址 `debugInfo` 为 `null`，调试地址返回现有诊断对象。

- 普通/debug 四轨、行情、日期、游标一致，单次请求只计算一次。两端日 K 的九转字段适用 §5.7，周月线适用 §5.6。
- 合法空页 `bars=[]`。短历史、满页恰好到头和空页的 `meta.nextEndDate` 均为 `null`。非空页缺轨、错位或非有限值沿用日 K 整页 `ID_QUERY_FAILED`。
- 扩展页面在阶段 2 接入。首批和续页使用同页四轨，开关只控制绘制。失败保留已加载内容及游标，重试按原日 K 参数。技术面摘要用首批最后一根。 [页面设计](../../../../docs/architecture/technical-indicator-kline-composition-refactor-low-level-design-v1.md#104-前端逐文件修改与交互)

上证原四轨的历史接入和验收见[趋势通道专项 LLD](../../../../docs/architecture/technical-indicator-trend-channel-low-level-design-v1.md#trend-stage3-results)。本节扩展按[当前 LLD §10.5](../../../../docs/architecture/technical-indicator-kline-composition-refactor-low-level-design-v1.md#105-推进验收与发布)推进。

## 6. `GET /weights`

### 6.1 请求

| 参数 | 类型 | required | 规则 |
|---|---|---:|---|
| `tsCode` | string | 是 | 同 page-init |
| `tradeDate` | ISO date | 否 | 隐藏锚点 |

不接受 `limit/offset/sort/weightDate`；服务必须返回选定源权重批次中的完整 A 股子集。

### 6.2 响应

```ts
interface IndexDetailWeightRowDto {
  conCode: string;
  name: string | null;
  weight: number;
  changePct: number | null;
  contributionPoint: number | null;
  direction: IndexDetailDirection;
}

interface IndexDetailWeightsResponseDto {
  indexRef: {
    tsCode: string;
    name: string | null;
  };
  contributionTradeDate: string;
  weightTradeDate: string | null;
  isEstimated: true;
  rows: IndexDetailWeightRowDto[];
  coverage: {
    totalCount: number;
    returnedCount: number;
    contributionAvailableCount: number;
    contributionMissingCount: number;
    isTruncated: false;
  };
  dataStatus: IndexDetailDataStatusDto;
  note: "基于最新月度权重估算，非指数公司官方归因";
  debugInfo: IndexDetailDebugInfoDto | null;
}
```

### 6.3 日期、完整性与贡献

1. `contributionTradeDate` 等于 page-init 同口径 `asOfTradeDate`；完全没有指数日线时取 expected date、rows 为空、状态 EMPTY。
2. `weightTradeDate=max(index_weight.trade_date) <= contributionTradeDate`，当前生产验收基线是 2026-07-31，但代码不硬编码。
3. A 股范围与 breadth 完全一致：`security_type=EQUITY`、`exchange in (SSE,SZSE,BSE)`、`curr_type=CNY`。B 股不返回，不计入 coverage；不得使用代码前缀判断 A/B 股。
4. A 股子集出现 null weight 或重复成分时返回错误，禁止过滤异常行后返回半批次。
5. rows 按四位小数的 `contributionPoint DESC NULLS LAST, weight DESC, conCode ASC` 返回：正贡献在前，其后依次为 0、负贡献和 `null`；不得按绝对值排序。`rows.length=totalCount=returnedCount`、`isTruncated=false`。
6. `contributionAvailableCount + contributionMissingCount = totalCount`。
7. 名称缺失保留行，以 code 展示；正常 A 股集合由 Security 身份确定，因此名称为空只属于字段缺失，不改变 A 股身份。
8. 贡献公式：`indexPreClose * weight/100 * constituentPctChg/100`。
9. 内部使用 `Decimal(str(value))`，不归一化权重、不按指数实际涨跌点缩放。排除 B 股后仍保留 A 股官方原始 weight，不把 A 股子集重新归一到 100%。
10. 输出值按 `0.0001 + ROUND_HALF_UP` 舍入后转 JSON number；UI 独立格式化 2 位和正负号。
11. `changePct` 优先取成分同日行情；同日行情为空但同日 `suspend_type=S` 时返回 `0`，`direction=FLAT`、`contributionPoint=0`，并计入 contributionAvailableCount。行情和停牌依据都不存在时才返回 null/UNKNOWN，贡献为 null。
12. 指数昨收存在时，仅 A 股成分同日行情及停牌依据缺失不再触发 weights PARTIAL 或 `ID_WEIGHT_CONTRIBUTION_PARTIAL`；无其它问题时按观测日返回 READY/DELAYED。保留完整 rows、null/UNKNOWN、贡献缺失数及 debug 模块 missingCount，前端贡献显示 `--`。指数昨收缺失时仍为 PARTIAL 并登记 `ID_WEIGHT_CONTRIBUTION_PARTIAL`。null 权重或重复成分继续报错，无批次继续 EMPTY，不将它们当成正常成分行情缺失。

## 7. 错误响应

沿用当前 `WebAppError` 形状：

```ts
interface IndexDetailErrorResponseDto {
  code:
    | "ID_REQUEST_INVALID"
    | "ID_NOT_FOUND"
    | "ID_QUERY_FAILED"
    | "unauthorized"
    | "forbidden";
  message: string;
  request_id: string | null;
}
```

正式三个日线接口只产生上述 `ID_*` 和认证层 code。`IM_*` 只由已启用的 local/dev 独立分钟合同产生，仍不得出现在 page-init/kline/weights。

| 场景 | HTTP | code |
|---|---:|---|
| 参数非法 | 400 | `ID_REQUEST_INVALID` |
| code 不属于 10 指数或身份不存在 | 404 | `ID_NOT_FOUND` |
| 配置缺失/非法、SQL 或映射失败 | 500 | `ID_QUERY_FAILED` |
| 上证新分支缺交易日、当页四价无效、补读或计算失败 | 500 | `ID_QUERY_FAILED` |
| 未登录/无权限 | 401/403 | 沿用认证层 `unauthorized/forbidden` |

`ID_SOURCE_EMPTY` 等状态型异常只在 `debugInfo.exceptions` 和结构化日志出现；用户看到的是稳定空态/局部状态，不直接显示异常码。

上证新分支的行情校验错误使用既有错误形状。可以定位到日期时，`message` 给出指数代码、交易日和具体原因，例如 `000001.SH 2026-10-15 收盘价缺失`。前端对当前请求显示这条消息，历史页保留已有缓存和画面。

## 8. 兼容与变更规则

1. v1 实现不得向股票详情、主要指数卡片或 Quote trend DTO 添加字段。
2. 新增 response 字段、修改 nullable/required、枚举值、来源或状态语义都需要提升合同版本并同步 LLD、M2 gate、后端 schema、前端类型和契约测试。
3. 技术结论、分钟数据和独立九转查询由各自合同管理。两端日 K 标记及状态由 §5.7 管理，page-init 声明九转能力与周期列表。
4. API 测试必须断言 `extra="forbid"`、debug null/object、非法字段、null 保留、字段来源和旧 DTO 无漂移。

## 9. 版本记录

| 版本 | 日期 | 变更摘要 |
|---|---|---|
| `1.8.0` | 2026-11-29 | 阶段 5 补充候选。Prod 主要指数日 K 统一算子计算，盘口与日 K 共用历史起点，单页最多 500 根。 |
| `1.7.0` | 2026-11-29 | 两端普通和核验日 K 必有九转标记及独立状态。阶段 5 后端与阶段 6 页面同批发布。 |
| `1.6.0` | 2026-11-25 | 本地指数普通和核验日 K 随首屏及续页返回九转标记，技术面摘要复用首屏 |
| `1.5.0` | 2026-11-22 | 指数详情周月线接口及能力声明，复用原行情和指标字段 |
| `1.4.0` | 2026-11-05 | 定稿上证日K新分支、`meta.nextEndDate`、完整性错误与16个指标回填，待实现和验收 |
| `1.3.2` | 2026-10-20 | 仅成分缺行情不再触发 breadth/page-init/weights PARTIAL 或两处提示；保留完整名单、null 与缺失计数，指数昨收缺失等原错误继续提示。工作区开发与本地技术验收完成，未部署 |
| `1.3.1` | 2026-08-17 | 权重股贡献列表改为按四位小数 `contributionPoint` 数值降序，缺失值置底；同贡献点按 `weight DESC, conCode ASC` 保持确定性；DTO 字段结构不变 |
| `1.3.0` | 2026-08-15 | S7/M5 升级指数 page-init 九转 capability：生产仅开放日线，local/dev 在同一 router capability 就绪时开放 5/15/30/60/90/120 分钟；指数 1 分钟永不开放，九转数据仍由独立接口提供 |
| `1.2.0` | 2026-08-12 | 成分范围统一收敛为 Security 事实字段识别的 A 股；B 股不进入 rows/coverage/missing；同日无行情但确认停牌的 A 股按 0%/FLAT 参与 breadth 与贡献；DTO 字段结构不变，提升版本以冻结语义变更 |
| `1.1.0` | 2026-08-11 | 外部数据源核对确认 factor 量额准确；page-init 与 Kline 的成交量、成交额统一取 `IndexFactorPro`，禁止 daily fallback；DTO 字段结构不变 |
| `1.0.1` | 2026-08-11 | 删除 A500/固定日期 warm-up 特例；MA null 改为依据同 code、同交易日实际有效历史根数动态判断，DTO 字段结构不变 |
| `1.0.0` | 2026-08-11 | 首次冻结 page-init/kline/weights 独立 DTO |


<a id="10-r4日线顶底识别目标合同"></a>

## 10. r4.1 日线顶底识别合同

r4.1 的同根 DIF 取消与新钝化、事件顺序、显示标志及版本身份见[顶底识别 LLD §23](index-detail-top-bottom-recognition-low-level-design-v1.md#r41-lld)。

本节普通响应必须没有debug键，debug请求才有独立debug对象；**不得套用§2.6对原page-init/kline/weights的debugInfo始终存在要求，也不得返回debugInfo、debug:null或空debug对象作兼容。**

本节说明已实施的独立`xxm-signals`接口，不向page-init/kline/weights添加识别字段。完整字段、空值、结构记录和校验要求唯一登记于[顶底识别LLD§2—5](index-detail-top-bottom-recognition-low-level-design-v1.md)，当前schema、query/API及直接消费者共同落实；不得从其他版本合同拼装字段。本次只同步文书，不重新迁移接口。

### 10.1 路由、环境与请求

`GET /api/v1/wealth/market/index-detail/xxm-signals`，鉴权保持；成功200已显式发送Cache-Control:no-store，错误沿原处理器不新增header。

| 参数 | 规则 |
|---|---|
| tsCode | 必填。trim+upper 后接受[指数扩展方案](../../../../docs/product/wealth-top-bottom-recognition-index-expansion-plan-v1.md)的九个指数。非法格式返回 400，其他合法标的返回 404 |
| period | 缺省day，只接受day |
| startDate/endDate | 可选非空YYYY-MM-DD，开始不得晚于结束；只筛响应窗口，不能截断建立识别状态所需前段 |
| limit | 缺省300，1..2000；指数页面显式1000，不改变接口默认值 |
| debug | 缺省或文本0普通，文本1辅助；空/true/01/2等非法值、未知或重复参数均400 |

必须由最终 Settings 显式 dev/local 才装配。生产、缺配置及未知环境不注册，框架返回 404，debug 不能绕过。本机日线识别按指数扩展方案读取 DG Silver `index_factor_pro` 完成根的原收盘、DIF、DEA 和 MACD 柱，不补值或重算实际指标。

### 10.2 普通与debug的完整字段

- 识别版本固定为 `xxm-direction-v0.5-r4.1`，`specHash` 绑定完整 `MAIN_SPEC`，旧响应按原身份校验拒绝。
- 普通根仅身份/source/points/events/meta/dataStatus；正常point保留原值、普通状态和方向，event为id/time/direction/type/displayOnChart（必填严格bool），类型只有DULL/STRUCTURE/CANCEL。普通响应没有debug字段。
- debug在相同普通字段之外，仅增加sourceInputId、同time的points、同id的events和统一structures集合。参照完整六字段为startTime/endTime/price/dif/priceAt/difAt；活动结构用activeStructureId，事件关联用relatedStructureId。
- 顶底统一结构状态为ASSESSING/FOLLOWING/FINISHED/DISAPPEARED，形成、首次反色、完整原Wave、当前同色段起点/根数、跟踪价格极值/日期及结束时点按LLD§2.3保存。不得输出等待记录、旧顶/底历史集合、旧历史追溯撤销事件，也不得以空数组/别名保留它们。
- 所有字段集合、required/null、原始数值/时间、类型和结构引用检查必须按LLD§5.3完整执行；不得仅依本节摘要省略内部校验。日线time保持YYYY-MM-DD。数值须有限、价格正，拒bool和字符串数字。

### 10.3 数据、关联及身份校验

历史point的活动结构表示该point当时的考核状态；查询截至时该记录可以已首次反色、正常结束或消失。必须按发生时点及查询截止分别校验，不因如今已进入后续跟踪或终态而拒绝合法历史点，也不得把未来终态泄露给更早asOf。窗口外形成、窗口内结束的结构引用须完整带齐。结构集合按LLD§4.2.1先做截至投影及全记录校验，再保留本窗引用、已发生变化或有效时间覆盖窗口的记录；无事件的FOLLOWING窗口及正常结束当天也须保留，过期且无本窗关联的记录不附带。普通仍不传structures，不为正常结束伪造事件。

已钝化的同根 B→A 只改本根活动参照。考核中的结构因 DIF 击穿 B 时，依 LLD §23.2 保留原取消及符合资格的同根新钝化。有效跟踪中的旧结构因价格突破消失时，继续按原规则评估新段，各事件保留各自关联。正常停止不报消失。READY/DELAYED/EMPTY和source/meta的空值与窗口关系按LLD§5.3执行，失败不得返回EMPTY或保留失效标签。

### 10.4 返回、预算、错误及消费者

query返回已校验bytes：完整内部校验→显式新建普通/debug投影→公开校验→一次编码→检查同一deadline和字节上限→API发送同一正文。禁止二次编码、修改缓存对象或debug失败降级普通成功。

总4秒（含共享等待、来源、恢复、完整/公开校验及编码），并发2、返回≤2000根/1MiB、缓存64MiB/16系列；客户端同一5秒截止覆盖网络、解码和最终显示。错误体及既有400/404/500/503、鉴权行为按[LLD§9](index-detail-top-bottom-recognition-low-level-design-v1.md#9-预算错误取消及数据读写边界)和现异常登记，不新增错误包装。

query、schema、API、直接Python调用、TS类型/解码/client/Hook和普通悬停已按LLD§11依赖顺序完成同步，不发布中间混配版本；消费者清单见LLD§11.2.6，P3证据见§20.7—20.8。保留核验工具已在P4使用前整体迁移，旧执行链在P5第二步交接后清退，分别见§21.14.14/§22.9；P5删后整体回归见§22.16.6。

2026-10-31 的 r4 修订已验收，依据见 LLD §19—20、§21.14.14 和 §22.16.6。旧结构从首次反色起逐根检查收盘突破，反色段、单根同色段和零柱都检查。单根同色段结束后继续跟踪，首个至少两根的同色段结束时正常停止，结束反色根不再检查。完整事件始终保留。同根同方向的旧 `CANCEL/structure_price_break` 与新 `DULL/activation` 并存时，前者 `displayOnChart=false`，后者为 `true`。普通与 debug 的根事件、显示标志、编号和顺序一致，debug 关联全部旧结构事实。r4.1 的 DIF 取消显示按 LLD §23.2 执行，当前指数范围及来源见 §10.1。


## 11. 普通与核验接口拆分

以下路径均相对于 `/api/v1/wealth/market/index-detail`。请求参数沿用各接口的日期、根数和标的定义。网址的 `?debug=1` 由网页路由处理，接口收到任何显式 `debug` 参数均按无效参数拒绝。

| 普通地址 | 核验地址 | 主要响应差异 |
| --- | --- | --- |
| `/page-init` | `/debug/page-init` | 普通 `debugInfo: null`，核验有原页面诊断 |
| `/kline` | `/debug/kline` | 普通 `debugInfo: null`，核验附对应周期诊断，首批和翻页均使用该地址 |
| `/weights` | `/debug/weights` | 普通 `debugInfo: null`，核验有原权重诊断 |
| `/xxm-signals`、`/minute-xxm-signals` | `/debug/xxm-signals`、`/debug/minute-xxm-signals` | 普通从主要指数量化结构数据集读事件，另读识别所用的 MACD（12、26、9）。回包字段见接入 LLD §8.3。核验沿用 §10 的完整计算回包 |
| `/xxm-key-point-forecast` | `/debug/xxm-key-point-forecast` | 同一输入的公开结论相同，核验额外返回原计算依据 |
| 无 | `/debug/daily-waves` | 原有结果和空结果的结构，波段按日期标在网页已有 K 线上 |

普通识别响应示例中的曲线点为 `{"time":"2024-09-24","close":2863.1255,"dif":-26.795,"dea":-37.117,"hist":20.645,"ordinaryState":null,"ordinaryDirection":null}`。当天没有事件时 `events=[]`，有曲线覆盖时 `meta.count` 仍包含该根 K 线。普通的上证日线 MACD 继续由原日线接口计算。

基础三项遇到旧 `debug` 参数返回 400 `ID_REQUEST_INVALID`，识别和预判分别返回 400 `XXM_REQUEST_INVALID` 和 `XXMF_REQUEST_INVALID`，波段返回 422 `DAILY_WAVE_INVALID_REQUEST`。旧 `/daily-waves` 返回 404。环境和权限见[拆分 LLD §2](index-detail-debug-separation-low-level-design-v1.md#2-冻结请求和响应合同)。 [接入 LLD §8.3](../../../../lake_console/docs/design/dagster-major-index-quantitative-structure-onboarding-low-level-design-v1.md#83-返回字段缺数据和页面行为)
