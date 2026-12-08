# 市场总览｜主要指数技术实施方案 v1（implementation-design）

> 用途：把“主要指数”需求文档转成可实施技术方案。  
> 阶段：编码前。  
> 产物性质：实现设计基线（不写业务代码）。

---

## 1. 文档目的

1. 对应需求文档：  
   [major-indices-benchmark-requirement-v1.md](/Users/congming/github/goldenshare/wealth/docs/pages/market-overview/major-indices-benchmark-requirement-v1.md)
2. 本文目标：冻结主要指数模块的配置、查询、状态、异常与返回契约。
3. 本文不做：不落业务代码，不修改前端视觉，不改其他模块语义。

关联门禁：  
[major-indices-m2-coding-gate-v1.md](/Users/congming/github/goldenshare/wealth/docs/pages/market-overview/major-indices-m2-coding-gate-v1.md)

---

## 2. 代码现状审计（必须基于真实代码）

1. 现有数据模型已固定指数行情口径为 `index_daily_serving`：  
   [market-overview-api-model-design-v1.md](/Users/congming/github/goldenshare/wealth/docs/pages/market-overview/market-overview-api-model-design-v1.md)
2. 市场总览布局已固定主要指数区为 `2x5`：  
   [market-overview-baseline.md](/Users/congming/github/goldenshare/wealth/docs/pages/market-overview/market-overview-baseline.md)
3. 当前冲突与风险：
   - 指数名单若硬编码在前端，后续替换成本高且易漂移。
   - 若只验最终渲染，不验真实源加载过程，容易遗漏 `loading/error` 语义缺失。
4. 结论：
   - 名单定义收敛到后端配置；
   - 接口层仅返回已排序 10 行数据；
   - 前端继续纯渲染，并明确 `loading/ready/error` 三态。

---

## 3. 分层架构与目录落点

### 3.1 接口范围

1. 模块接口路径：`GET /api/v1/wealth/market/major-indices`
2. 是否整页聚合接口：否（模块接口）
3. 模块返回范围：仅 `majorIndices` 模块对象与必要状态字段

### 3.2 代码目录模板（按模块拆分）

```text
src/biz/
  api/
    wealth/
      market/
        major_indices.py
  queries/
    wealth/
      market/
        major_indices/
          major_indices_query.py
          major_indices_query_service.py
  schemas/
    wealth/
      market/
        major_indices.py
  services/
    wealth/
      config/
        strategy_config_service.py
        strategy_config_registry.py
        strategy_config_models.py
        definitions/
          major_indices.cn_a.v1.json
      market/
        major_indices/
          major_indices_status_resolver.py
          major_indices_exception_builder.py
```

---

## 4. 数据流与执行链路

1. 请求入口：`api.wealth.market.major_indices`
2. 参数校验：`market/tradeDate/debug`
3. 配置装载：`strategy_config_service` 读取主要指数名单定义
4. 主查询：`major_indices_query_service` 在 `index_daily_serving` 查询 10 指数
5. 名称补齐：关联 `index_basic` 填充 `subjectName`
6. 状态归并：`major_indices_status_resolver` 产出模块状态
7. 异常组装：`major_indices_exception_builder` 仅使用注册表异常码
8. 响应输出：`schemas.wealth.market.major_indices` DTO
9. 前端渲染态（真实源）：
   - 返回前：`loading`
   - 返回成功：`ready`
   - 请求失败或超过 5 秒：`error`
   - 禁止 silent fallback 回填 mock。

### 4.1 指数名单配置（冻结）

1. 文件位置：  
   `src/biz/services/wealth/config/definitions/major_indices.cn_a.v1.json`
2. 配置职责：只定义“哪 10 个指数 + 顺序”，不定义 UI 样式
3. 配置约束：
   - `indexCodes` 长度必须是 `10`
   - `indexCodes` 不允许重复
   - `market` 固定 `CN_A`
4. 读取入口：
   - `strategy_config_service.get_payload(module_key="majorIndices", market="CN_A")`

示例：

```json
{
  "definitionKey": "CN_A_MAJOR_INDICES_V1",
  "version": "1.0.0",
  "market": "CN_A",
  "indexCodes": [
    "000001.SH",
    "399001.SZ",
    "399006.SZ",
    "000688.SH",
    "000300.SH",
    "000905.SH",
    "000852.SH",
    "899050.BJ",
    "000510.SH",
    "000016.SH"
  ]
}
```

---

## 5. 查询编排策略

1. 主查询：
   - 从 `index_daily_serving` 按 `trade_date` + `indexCodes[10]` 查询。
2. 补列查询：
   - `index_basic` 按 `ts_code` 左连接补名称。
3. 顺序策略：
   - 结果按配置名单顺序重排，不按涨跌幅排序。
4. 缺失处理：
   - 某 code 当日无行情：保留占位行（`subjectCode` 存在，值字段可空）。
5. 空数据处理：
   - 全部 10 code 无数据：模块 `EMPTY`，页面可 `PARTIAL/EMPTY`（按整页规则）。

---

## 6. 状态与异常落地

1. `pageStatus`：沿用整页状态聚合规则。
2. `moduleStatus`（debug）：
   - `moduleKey=majorIndices`
   - `expectedTradeDate/observedTradeDate/lagDays/status/note`
3. debug 输出：
   - 仅 `debug=1` 返回；
   - 生产环境禁用。
4. 异常码（拟定）：
   - `MI_CONFIG_MISSING`
   - `MI_CONFIG_INVALID`
   - `MI_SOURCE_DELAYED`
   - `MI_SOURCE_EMPTY`
   - `MI_QUERY_FAILED`

---

## 7. 性能与缓存策略

1. 性能预算：P95 < 150ms（10 指数、单日查询）。
2. 首版策略：无 Redis，依赖小结果集 + 索引查询。
3. 二期缓存（可选）：`wealth:major_indices:{market}:{tradeDate}:{definitionKey}`。
4. 一致性：按交易日与定义版本失效。

---

## 8. 安全与权限

1. 鉴权依赖：沿用 `quote.read`（本期固定）。
2. 权限点：已登录且具备行情读取权限可访问。
3. 防误用策略：
   - 禁止非法 market；
   - 禁止非法 date 格式；
   - debug 输出生产禁用。

---

## 9. 测试与验证计划

1. 单元测试：
   - 配置长度必须 10；
   - 配置 code 不重复；
   - 查询结果按配置顺序输出。
2. 集成测试：
   - 正常/延迟/空数据/异常场景。
3. 冒烟验证：
   - 返回结构稳定；
   - 10 卡固定；
   - 前端布局无变化；
   - 前端行为满足 `loading -> ready` 与 `timeout(5s) -> error`。
4. 失败回滚与观测：
   - 配置异常时模块降级并输出结构化异常；
   - 不影响其他模块响应。
5. 范围约束验证：
   - 本轮只允许 `majorIndices` 模块切到 `real`；
   - 其他模块 source 保持原值不变。

---

## 10. 分期里程碑

1. M1（方案冻结）：定义、查询、状态、异常冻结。
2. M2（后端实现）：接口 + 查询 + 配置驱动落地。
3. M3（前端接入）：按既有 UI 组件接入，不变更样式交互。
4. M4（回归发布）：联调、性能回归、灰度验收。

---

## 11. 风险与缓解

1. 风险：配置误改导致非 10 条或重复 code。  
   缓解：registry 强校验 + 启动失败告警。
2. 风险：单指数缺日数据导致卡片空洞。  
   缓解：保留占位 + 模块 delayed/partial 语义。
3. 风险：前端擅自重排指数。  
   缓解：后端返回顺序即展示顺序，前端不排序。
4. 风险：真实源失败后静默回填 mock，掩盖线上数据故障。  
   缓解：门禁中禁止 silent fallback，并补行为过程测试。

---

## 12. 已确认清零项

1. 指数数量固定 10，不做数量配置化。
2. 指数名单后端可配置，前端不持有名单逻辑。
3. UI 样式与交互保持现状，不做变更。
4. 本轮无未决拍板项。

---

## 13. 版本记录

| 版本 | 日期 | 变更摘要 | 负责人 |
|---|---|---|---|
| v1 | 2026-05-08 | 首版：冻结主要指数模块配置与实现边界 | Codex |

## 14. 首页主要指数五分钟分时缩略图（2026-12-07）

本机 DG 版已完成开发与页面验收。实现提交为 `4466329df`，验收事实见[低层设计 §6](./major-indices-intraday-low-level-design-v1.md#6-页面验收与结案)。

### 14.1 目标和范围

在市场总览现有主要指数卡片的右侧增加五分钟分时折线。首版视觉见管理员确认的 [Figma 主要指数节点](https://www.figma.com/design/RADlZzREU4lPVviYfkLy6x/Goldenshare-Web?node-id=106-113)。2026-12-08 按管理员新要求，将折线沿左侧三行内容的中心对齐，落点和验证见[低层设计 §7](./major-indices-intraday-low-level-design-v1.md#7-折线垂直对齐调整)。折线下方使用同色渐变，横向虚线标出分时交易日的上一交易日收盘点位，设计见[低层设计 §8–9](./major-indices-intraday-low-level-design-v1.md#8-折线下方渐变)。现有 2 × 5 卡片的名称、代码、点位、涨跌额、涨跌幅及点击跳转按当前页面呈现。缩略图采用卡片现有行情色，无坐标轴、图例或独立交互。首版实现与验收见[低层设计 §5](./major-indices-intraday-low-level-design-v1.md#5-实施对账)。

### 14.2 取数依据与日期规则

1. [主要指数卡片](../../../src/features/market-overview/indices/MajorIndexPanel.tsx) 由 [主要指数接口](../../../../src/biz/api/wealth/market/major_indices.py) 提供十张卡片的日线快照。该接口还供顶部行情条及其他页面使用。分时缩略图单独取数，原接口继续提供日线快照。
2. 本机首版读 DG 主要指数五分钟行情 Gold 分区 `gold/quote/major_index_mins/freq=5/trade_date=YYYY-MM-DD/part-000.parquet`。抽查 `2026-12-04` 和 `2026-12-07`，首页名单各命中九只，每只 48 个五分钟时点，上午和下午各 24 个，首末时点为 09:35、15:00。按 `trade_time` 顺序取每根五分钟行情的 `close`，午休期间无数据点。
3. 北证 50（`899050.BJ`）曾有 Raw 历史数据，`2022-11-21` 和 `2025-10-30` 的 Raw 五分钟文件各有 55 条，`2025-10-31` 和 `2026-12-07` 样本均为零。现行 DG [历史范围](../../../../lake_console/orchestrator/src/orchestrator/defs/run_contracts/major_index_mins.py) 截止于 `2025-10-30`，Silver 对所有日期固定排除北证 50，主要指数 Gold 沿用 Silver 的代码范围。首页保留北证 50 卡片，缩略图区留空。
4. 分时读取直接使用 [首页交易日](../../../../src/biz/queries/wealth/market/context/market_page_context_query.py) `pageContext.tradeDate`。北京时间交易日 20:00 前读取上一交易日，20:00 起读取当天，休市日读取首页选定的最近交易日。以 12 月 7 日为例，19:59 读取 12 月 4 日，20:00 起读取 12 月 7 日。12 月 7 日样本文件的修改时间为北京时间 17:48，展示时点仍由首页交易日决定。页面打开或重新加载时取得日期，未新增盘中轮询。
5. 展示以目标日期九只指数的完整五分钟 Gold 数据为条件。目标日期未齐备时，首版按对应日期留空处理，原卡片仍显示首页快照。数据到齐后重新进入或加载页面即可显示。这样同一张卡片的数字与折线始终对应同一交易日。
6. 五分钟数据齐备时，分时接口另读 DG 上交所交易日历中的 `pretrade_date`，读取该交易日 DG Silver 指数日线的 `close`，在每只指数的分时记录中返回 `preClose`。参考线与折线同用一套纵坐标。参考值缺失时仍展示原分时数据。2026-12-07 的当日指数日线文件修改时间为 21:39，晚于分时展示的 20:00 切换点，因此直接读取已发布的上一交易日日线。`preClose` 字段已经管理员确认。

### 14.3 读取边界与验收

- 本机盘后版沿用现有 [本机指数分钟能力](../../../../src/foundation/config/local_minute_capability.py) 和行情鉴权，给首页单独提供一次批量读取。按日期直接定位一个 Gold 文件，用既有主要指数配置过滤代码，投影指数代码、时间和收盘点位。现有指数详情分钟接口按单指数读取历史分页，给首页逐卡调用会重复打开分区并可能取回其他交易日。
- 一次正常首页加载只发一个分时请求，读取一个指定日期的五分钟 Gold 文件。分钟齐备时，另读取一个交易日历文件和一个上一交易日的指数日线文件。按 Gold 十指数、每只 48 条的合同，单次响应最多 480 个分时点和 10 个昨收点位。按当前名单，首页九只指数共 432 个分时点和至多 9 个昨收点位。无 Dagster 任务、源站请求、Lake 或数据库写入。中断后重新加载与验收重复同一有界读取。
- 自动化测试覆盖 19:59、20:00、休市日和当天未齐备，用相邻日期和名单外指数作反例。页面验收以管理员确认结果为准，和自动化测试分开记录。
- 本机方案沿用现行 `dev/local` 指数分钟能力，生产发布另行确定服务数据来源。

### 14.4 通用原则与验收依据

| 原则 | 设计与验证 |
| --- | --- |
| 事实源单一 | 五分钟收盘点位只读指定日期的主要指数五分钟 Gold。真实路由断言日期、代码、首末点和点数 |
| 契约先行 | 新增缩略图接口独立于原有快照接口。返回结构、空态与错误见低层设计 §2，用真实路由回包验证 |
| 配置一致性 | 用现行 `StrategyConfigService` 读取首页名单，与已有 Gold 代码取交集。配置替换样例验证未硬编码九个代码或九行上限 |
| 默认行为显式 | 沿用首页交易日，目标日未齐留空。验证 19:59、20:00、休市日及当天未齐 |
| 排序与筛选确定性 | 先按已配置指数名单筛选，再按 `trade_time` 升序取每只指数的 `close`。验证名单外指数和反序输入 |
| 性能预算前置 | 一次分时请求，最多三个文件、480 个分时点和 10 个昨收点位，前端沿用 5 秒等待上限。首版实测见低层设计 §5，参考线验证见 §9 |
| 可观测与异常标准化 | 缺数据返回同日空数组，损坏或查询失败使用现有异常码。验证请求错误不会影响日线卡片 |
| 用户可见结果 | 真实 HTTP 响应驱动首页折线，验证样式、同日匹配、点击原有卡片和错误留空 |
