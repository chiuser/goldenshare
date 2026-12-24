# 文档目录索引（重构后）

> 2026-09-05 M5：旧 Console 的 86 份方案及 3 份模板已退出工作树；必要历史结果合入 [初始化与修复总账](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-bootstrap-legacy-links.md)。
> 新湖接入使用 [正式 Dagster 模板](/Users/congming/github/goldenshare/lake_console/docs/templates/dagster-dataset-onboarding-template.html) 与 [性能治理](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-data-pipeline-performance-governance.md)。旧 Console 代码已在 M6 同轮清退；M6 没有删除物理数据。
> 2026-09-05 M8：用户确认的 106 个旧湖对象及 D01–D05 已精确删除；[执行结果与逐项绝对路径清单](/Users/congming/github/goldenshare/lake_console/docs/design/legacy-lake-console-kopia-old-lake-bootstrap-retirement-low-level-design-v1.md#retirement-m8-results)见 LLD §16.15。正式数据、共享目录、ignored 环境与配置保留。
> 2026-09-06：用途审计后另获批准的 5 项旧 Console 本机环境/产物/配置已移入废纸篓；[精确清单、保留范围和恢复映射](/Users/congming/github/goldenshare/lake_console/docs/design/legacy-lake-console-kopia-old-lake-bootstrap-retirement-low-level-design-v1.md#retirement-local-env-results)见 LLD §16.16。其他环境、配置和共享目录未清理。

## 1. 快速必读（S0）

说明：

- 当前数据维护唯一主链为 `DatasetDefinition -> DatasetExecutionPlan -> IngestionExecutor -> TaskRun`。
- 旧同步架构与历史切换文档已下线，不再保留在主文档目录中。

- [子系统架构基线（目录职责、依赖矩阵、现存差距与护栏）](/Users/congming/github/goldenshare/docs/architecture/subsystem-boundary-plan.md)
- [Goldenshare 仓库整体上手总览 v1（HTML）](/Users/congming/github/goldenshare/docs/architecture/goldenshare-repository-onboarding-overview-v1.html)
- [DG 研究数据业务目录（HTML；分类、来源、生成关系与字段合同；静态源码快照，运行覆盖未核验）](/Users/congming/github/goldenshare/lake_console/docs/architecture/dagster-research-dataset-catalog.html)
- [财势乾坤数据中心：本地 DG 每日数据审计方案 v1（一期业务口径已确认）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-daily-data-audit-wealth-data-center-plan-v1.md)
- [本地 DG 数据审计：逐资产规则、评审进度与触发方式](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-daily-data-audit-rules-review-v1.md)
- [财势乾坤本地 DG 每日数据审计 LLD v1（编码入口、接口、证据和验收）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-daily-data-audit-low-level-design-v1.md)
- [财势乾坤数据审计飞书提醒方案 v1（卡片已评审，接入设计待评审）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-daily-data-audit-feishu-notification-plan-v1.md)
- [财势乾坤数据审计飞书提醒 LLD v1（判定、投递、跳转及验收）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-daily-data-audit-feishu-notification-low-level-design-v1.md)
- [量化研究数据基座能力框架与三期建设规划 v1（HTML；8项能力、5大方向、上游需求与三期节奏；总体方案待审阅，非实施授权）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-research-data-foundation-plan-v1.html)
- [财势量化平台（QTF）架构方案（M1–M3 基础已实现；旧 M4 已否决，纠偏待实施）](/Users/congming/github/goldenshare/docs/architecture/qtf-quant-platform-architecture-v1.html)
- [QTF 低层设计（含九个现行 API 与 M4R 目标分界；不授权迁移或真实研究）](/Users/congming/github/goldenshare/docs/architecture/qtf-quant-platform-low-level-design-v1.md)
- [Foundation 研发基线](/Users/congming/github/goldenshare/docs/architecture/foundation-current-standards.md)
- [Ops 当前契约（统一版）](/Users/congming/github/goldenshare/docs/ops/ops-contract-current.md)
- [前端当前强约束（统一基线）](/Users/congming/github/goldenshare/docs/frontend/frontend-current-standards.md)
- [数据集开发说明模板](/Users/congming/github/goldenshare/docs/templates/dataset-development-template.md)
- [Biz 数据集开发说明模板](/Users/congming/github/goldenshare/docs/templates/biz-dataset-development-template.md)
- [工作流开发说明模板](/Users/congming/github/goldenshare/docs/templates/workflow-development-template.md)

### 权威入口判定

- 当前运行时行为、API 契约和数据字段：以代码、测试、配置与实际运行事实为准。
- 系统边界与依赖方向：统一看子系统架构基线；数据研发与 Ops 契约分别看对应基线。
- 数据集语义与执行事实：分别看数据集定义、执行计划、日期语义专题及其代码/测试；不维护手工数量快照。
- 专题方案与 LLD：用于补充局部设计和决策背景；与当前代码冲突时不能替代当前事实源。
- 验收记录、研究报告、历史/冻结文档：用于追溯证据，不作为当前实现依据。

## 2. 目录结构（当前）

```text
docs/
  architecture/  # 架构基线、边界、收敛计划
  ops/           # 运营后台契约、流程与专题
  datasets/      # 数据集研发与策略文档
  frontend/      # 前端治理、设计与交付规范
  platform/      # 对上业务接口规范
  release/       # 发布流程
  product/       # 产品需求与原始材料
  templates/     # 开发模板
  sources/       # 数据源接口说明（源站文档镜像/摘要）
  governance/    # 文档治理与待整合清单
```

## 3. 架构与治理（S1）

2026-09-10：抓取并发并入执行计划基线；旧 ETF 激活池两份历史归入 Basic LLD；新闻方案并入新闻 LLD。七份专题收敛为三份，独有决策与历史验收保留，[逐项去向](/Users/congming/github/goldenshare/docs/governance/docs-information-architecture-v1.md#architecture-three-batches-20260910)见治理记录。

2026-09-08：数据集架构专题由 11 份收敛为 4 份，保留定义、执行、日期、Serving Light；七份旧枚举/专项/索引的有效内容已并入，不再保留重复入口。[逐文件去向与未完成目标边界](/Users/congming/github/goldenshare/docs/governance/docs-information-architecture-v1.md#dataset-topics-consolidation-20260908)见治理记录。

2026-09-08：原独立依赖矩阵、Platform 拆分与 Ops 收敛基线已并入“子系统架构基线”；旧 Foundation 上手指南的有效入口并入“Foundation 研发基线”，原发布治理规范收窄为多源专题。[逐项合并去向与旧待办处理](/Users/congming/github/goldenshare/docs/governance/docs-information-architecture-v1.md#architecture-consolidation-20260908)见治理记录；旧全文可从 Git 历史恢复。

- [CodeGraph 架构快照（当前代码事实，2026-08-22）](/Users/congming/github/goldenshare/docs/architecture/codegraph-architecture-snapshot.md)
- [旧 Lake Console/Kopia 清退收口与历史方案（已批准范围完成；不再作为待办）](/Users/congming/github/goldenshare/docs/architecture/legacy-lake-console-and-kopia-retirement-plan-v1.md)
- [旧 Lake Console、Kopia 与旧湖迁移适配器清退 LLD v1（165 份文档矩阵 / M8 结果 §16.15 / 本机残留清理与恢复映射 §16.16）](/Users/congming/github/goldenshare/lake_console/docs/design/legacy-lake-console-kopia-old-lake-bootstrap-retirement-low-level-design-v1.md)
- [多源映射与发布规则（仅多源专题）](/Users/congming/github/goldenshare/docs/architecture/dataset-publish-governance-spec-v1.md)
- [DatasetDefinition 数据集定义与职责](/Users/congming/github/goldenshare/docs/architecture/dataset-definition-single-source-refactor-plan-v1.md)
- [DatasetExecutionPlan 执行计划与可靠执行（含源端并发与历史 M6 验收边界）](/Users/congming/github/goldenshare/docs/architecture/dataset-execution-plan-refactor-plan-v1.md)
- [数据集日期模型消费指南 v1](/Users/congming/github/goldenshare/docs/architecture/dataset-date-model-consumer-guide-v1.md)
- [实时行情流维护说明（合并两份 HTML；公共链路、股票日线/分钟与历史验收）](/Users/congming/github/goldenshare/docs/architecture/realtime-market-data-stream-technical-plan-v1.md)
- [财势乾坤首页十大指数实时日线接入方案 v1（已部署，采集关闭）](/Users/congming/github/goldenshare/docs/architecture/realtime-index-daily-stream-plan-v1.md) · [低层设计 v1（3 秒采集、Redis 当日行情、查询 API 与验收）](/Users/congming/github/goldenshare/docs/architecture/realtime-index-daily-stream-low-level-design-v1.md)
- [Prod 指数实时分钟采集、Redis 缓存与查询接口方案 v1（本地已实现，未部署，首期上证指数）](/Users/congming/github/goldenshare/docs/architecture/realtime-index-minute-stream-plan-v1.md) · [低层设计 v1（5 秒采集、按代码扩展、分时查询与验收）](/Users/congming/github/goldenshare/docs/architecture/realtime-index-minute-stream-low-level-design-v1.md)
- [A股实时分钟 M3 开市真实验证记录（历史验收记录）](/Users/congming/github/goldenshare/docs/architecture/realtime-stock-minute-m3-open-market-validation-2026-06-01.md)
- [股票当日分时按需方案（未开发；配置合同待拍板、补充时段待验证）](/Users/congming/github/goldenshare/docs/architecture/realtime-stock-intraday-minutes-on-demand-plan-v1.md)
- [ETF 实时日线维护说明（生产已暂停，含恢复流程和历史验收）](/Users/congming/github/goldenshare/docs/architecture/realtime-etf-daily-stream-plan-v1.md)
- [主要ETF（国家队）实时行情方案与 LLD（14 只 ETF 的五个分钟周期，Redis 三日留存，待评审）](/Users/congming/github/goldenshare/docs/architecture/realtime-etf-minute-stream-plan-v1.md)
- [ETF 基础信息与下游身份边界（D1–D20；生产证据截至 2026-08-29）](/Users/congming/github/goldenshare/docs/architecture/etf-basic-rebuild-and-downstream-data-audit-cleanup-plan-v1.md)
- [ETF Basic 治理 LLD（含旧池退场账本；保留当时 SZ/实时待验证据）](/Users/congming/github/goldenshare/docs/architecture/etf-basic-rebuild-and-downstream-data-audit-cleanup-low-level-design-v1.md)
- [ETF 历史分钟维护说明（已合并 LLD；Basic 资格、只读 Preview 与 2026-08-29 指定区间验收）](/Users/congming/github/goldenshare/docs/datasets/etf-mins-dataset-development.md)
- [ETF 日线与复权因子 DG 数据湖接入技术方案 v1（已结案，历史与日常链验收及治理门禁已闭环）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-etf-daily-data-onboarding-plan-v1.md)
- [ETF 份额规模 DG Raw 接入方案 v1（第 2 阶段隔离验收通过）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-etf-share-size-raw-onboarding-plan-v1.md)
- [ETF 份额规模 DG Raw LLD v1（含第 1、2 阶段独立审计）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-etf-share-size-raw-low-level-design-v1.md)
- [Prod 股票复权周/月线对齐DG方案（设计已补齐，未开发）](/Users/congming/github/goldenshare/docs/datasets/stock-weekly-adj-refresh-plan-v1.md)
- [Prod 股票复权周/月线对齐DG详细设计（含同周期源记录选择）](/Users/congming/github/goldenshare/docs/datasets/stock-weekly-adj-refresh-low-level-design-v1.md)
- [股票周线行情（复权）开发说明（设计已补齐，未实现）](/Users/congming/github/goldenshare/docs/datasets/stk-period-bar-adj-week-dataset-development.md)
- [股票月线行情（复权）开发说明（设计已补齐，未实现）](/Users/congming/github/goldenshare/docs/datasets/stk-period-bar-adj-month-dataset-development.md)
- [DG 周/月Raw与Silver方案（先删旧Raw再直接源重建；仅上市、新码；待开发）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-stock-weekly-alternate-source-raw-backfill-plan-v1.md)
- [DG 周/月直接源共享LLD（先删后建、全部21列、每日当前周期、取消恢复）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-stock-weekly-alternate-source-raw-backfill-low-level-design-v1.md)
- [DG 月线直接源LLD（每日当前月、2020年2月双日期源记录保留）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-stock-monthly-raw-onboarding-low-level-design-v1.md)
- [周/月线历史交付记录（截至2026-10-09；不是本轮关闭结论）](/Users/congming/github/goldenshare/reports/stock_period_raw_closeout_20261006.md)
- [DG 股票周线 M0 核验（日期边界、三接口分页、Prod规模、Decimal性能样本及剩余门禁）](/Users/congming/github/goldenshare/reports/stock_week_m0_assessment_20261003.md)
- [DG 股票周线 M1 开发验收（纯合同、规划器、真实dry-run与隔离治理回归）](/Users/congming/github/goldenshare/reports/stock_week_m1_assessment_20261003.md)
- [DG 股票周线 M2 验收（有界采集、checkpoint、取消和续跑）](/Users/congming/github/goldenshare/reports/stock_week_m2_assessment_20261003.md)
- [DG 股票周线 M3 验收（年度候选、原子提升和退出恢复）](/Users/congming/github/goldenshare/reports/stock_week_m3_assessment_20261003.md)
- [ETF 日线与复权因子 DG 数据湖接入 LLD v1（已结案，固定治理回归与事后修复证据已补齐）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-etf-daily-data-onboarding-low-level-design-v1.md)
- [ETF 日线与复权因子 DG 接入 P0 真实验证报告（开发门禁已通过，21:00 复验转为启用前门禁）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-etf-daily-data-onboarding-p0-audit-2026-09-02.md)
- [ETF 日线与复权因子 DG 接入 P2 最小真实样本验收（通过，仅写隔离目录）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-etf-daily-data-onboarding-p2-real-sample-2026-09-02.md)
- [上证日线趋势通道维护说明（LLD、六项决定、未来扩展与已知差距）](/Users/congming/github/goldenshare/docs/architecture/sse-daily-trend-channel-realtime-computation-low-level-design-v1.md)
- [技术指标计算内核组件设计 v1（HTML；组件设计、实现与历史阶段记录；正式消费者接入见股票日线专题）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-kernel-component-design-v1.html)
- [技术指标计算内核代码级LLD v1（HTML；内核代码合同、有限预热、执行与阶段验收记录）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-kernel-low-level-design-v1.html)
- [技术指标算子库整体详细设计 v1（待评审；计算指令、取数、算子、输出与类清单）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-operator-library-low-level-design-v1.md)
- [技术指标算子库实施 LLD v1（待评审；现状审计、文件级改动、迁移与验收）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-operator-library-implementation-lld-v1.md)
- [技术指标算子库算子清单（HTML；现有实现、逐项公式选型、上下游依赖与预热）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-operator-catalog.html)
- [Hermes 接入 DG 数据与技术指标方案 v1（数据 Skill、公开数据范围、中文检索、只读查询与按需计算）](/Users/congming/github/goldenshare/lake_console/docs/design/dg-hermes-data-tools-plan-v1.md)
- [技术指标算子库首批扩充方案 v1（Wilder ATR、独立 EMA、MACD 与趋势通道迁移、肯特纳通道）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-first-expansion-plan-v1.md)
- [技术指标算子库首批扩充 LLD v1（实现位置、预热推导及样本、四阶段验收）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-first-expansion-low-level-design-v1.md)
- [技术指标算子库第二批扩充方案 v1（四阶段已验收，TAQ、WR、RSI、DMI 与 ADX）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-second-expansion-plan-v1.md)
- [技术指标算子库第二批扩充 LLD v1（实现分工、预热实测及四阶段验收）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-second-expansion-low-level-design-v1.md)
- [技术指标算子库第三批扩充方案 v1（已验收，CCI、MFI、CR、VR）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-third-expansion-plan-v1.md)
- [技术指标算子库第三批扩充 LLD v1（跨批派生窗口、共享滚动求和与四阶段验收）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-third-expansion-low-level-design-v1.md)
- [技术指标算子库第四批扩充方案 v1（已验收，BIAS、BBI、ROC、MTM、DFMA）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-fourth-expansion-plan-v1.md)
- [技术指标算子库第四批扩充 LLD v1（共享均值稳定性、三阶段验收）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-fourth-expansion-low-level-design-v1.md)
- [技术指标算子库第五批扩充方案 v1（PSY 心理线、BRAR 人气意愿指标）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-fifth-expansion-plan-v1.md)
- [技术指标算子库第五批扩充 LLD v1（算子复用、预热与两阶段验收）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-fifth-expansion-low-level-design-v1.md)
- [技术指标算子库第六批扩充方案 v1（TRIX 三重指数平滑，已验收）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-sixth-expansion-plan-v1.md)
- [技术指标算子库第六批扩充 LLD v1（TRIX 预热、分页与总回归）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-sixth-expansion-low-level-design-v1.md)
- [技术指标算子库第七批扩充方案 v1（EMV、滚动 ASI，OBV 暂缓）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-seventh-expansion-plan-v1.md)
- [技术指标算子库第七批扩充 LLD v1（EMV、滚动 ASI 与两阶段验收）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-seventh-expansion-low-level-design-v1.md)
- [技术指标算子库第八批扩充方案 v1（连涨连跌、新高新低、薛斯通道 II）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-eighth-expansion-plan-v1.md)
- [技术指标算子库第八批扩充 LLD v1（整页计数、XSII 预热与三阶段验收）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-eighth-expansion-low-level-design-v1.md)
- [技术指标算子库读取优化方案 v1（待评审；按截止日和根数取行情、减少重复查询）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-read-optimization-plan-v1.md)
- [技术指标算子库读取优化 LLD v1（待评审；文件、SQL、接口和分阶段验收）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-read-optimization-low-level-design-v1.md)
- [股票与指数 K 线指标组装架构改进方案 v1（待评审；日线、周月线调用流程与行为等价验收）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-kline-composition-refactor-plan-v1.md)
- [股票与指数 K 线指标组装架构改进 LLD v1（待实施；交叉引用、文件迁移与验收）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-kline-composition-refactor-low-level-design-v1.md)
- [指数周线、月线接入技术指标算子库方案 v1（阶段一已实现并完成只读验收）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-index-period-plan-v1.md)
- [指数周线、月线接入技术指标算子库 LLD v1（DG／Prod 读取、日期、单位与独立验收）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-index-period-low-level-design-v1.md)
- [股票周线、月线算子库需求 v1](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-stock-period-requirements-v1.md)
- [股票周线、月线接入技术指标算子库方案 v1（股票详情周月线已验收）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-stock-period-plan-v1.md)
- [股票周线、月线接入技术指标算子库 LLD v1（DG／Prod 读数及验收、详情设计）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-stock-period-low-level-design-v1.md)
- [九转算子及本地股票详情接入方案 v1（本地股票日线九转已切换）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-nine-turn-plan-v1.md)
- [九转算子及本地股票详情接入 LLD v1（计算、日 K 回包和前端验收）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-nine-turn-low-level-design-v1.md)
- [趋势通道算子及股票、上证接入方案 v1（阶段一算子已实现；股票、上证业务未接入）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-trend-channel-plan-v1.md)
- [趋势通道算子及股票、上证接入 LLD v1（四轨、0.01 误差、500 根分页和独立清理阶段）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-trend-channel-low-level-design-v1.md)
- [本地后端股票与指数技术指标来源（HTML）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-local-backend-source-audit-v1.html)
- [股票分钟独立接口与通用行情旧接口清退方案](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-unused-http-retirement-plan-v1.md)
- [股票分钟独立接口与通用行情旧接口清退 LLD](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-unused-http-retirement-low-level-design-v1.md)
- [本地股票分钟线接入技术指标算子库方案 v1（已完成本地接口及页面验收）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-stock-minute-plan-v1.md)
- [本地股票分钟线接入技术指标算子库 LLD v1（含三个阶段验收记录）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-stock-minute-low-level-design-v1.md)
- [计算算子共享包落地方案 v1（0.1.0 已完成迁移及本地验收）](/Users/congming/github/goldenshare/docs/architecture/calculation-operator-shared-package-plan-v1.md)
- [计算算子共享包 LLD v1（源码迁移、独立安装和行为对照）](/Users/congming/github/goldenshare/docs/architecture/calculation-operator-shared-package-low-level-design-v1.md)
- [技术指标计算内核前端接入要求 v1（HTML；后续1000根分页、提前500根加载、取消与空结果；当前内核外部约束，页面未实施）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-kernel-frontend-integration-requirements-v1.html)
- [股票详情页日线技术指标正式接入方案 v1（HTML；原API和页面不变，一次返回全部现有指标；有界来源核验通过、步骤1＋2完成；步骤3代码及普通验证完成；11项续跑通过，P/R未执行）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-kernel-stock-daily-api-integration-plan-v1.html)
- [股票详情页日线技术指标接入代码级LLD v1（HTML；文件/函数/原DTO映射、D4复用、实际发送、清理及固定验收；来源核验和设计复审通过；步骤1＋2完成；步骤3普通验证18项通过；历史失败保留，P/R未执行）](/Users/congming/github/goldenshare/docs/architecture/technical-indicator-kernel-stock-daily-api-integration-low-level-design-v1.html)
- [上证指数日线趋势通道 M4 只读与性能验收报告（历史验收快照）](/Users/congming/github/goldenshare/docs/architecture/sse-daily-trend-channel-m4-readonly-performance-validation-2026-08-10.md)
- [股票日线趋势通道 Lake 数据集接入技术方案 v1（M0 已通过，待开发）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-stock-daily-trend-channel-dataset-onboarding-plan-v1.md)
- [股票日线趋势通道 Lake 数据集接入 LLD v1（M0 已通过，待开发）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-stock-daily-trend-channel-dataset-onboarding-low-level-design-v1.md)
- [股票日线趋势通道 M0 只读规模与性能验证报告（M0 已通过）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-stock-daily-trend-channel-m0-readonly-performance-validation-2026-09-01.md)
- [Serving Light 现行读取与刷新边界](/Users/congming/github/goldenshare/docs/architecture/core-serving-light-design-v1.md)
- [新闻智能分类、摘要、排序与飞书推送方案 v1（已完成评审并形成 LLD；尚未开发或执行 M1）](/Users/congming/github/goldenshare/docs/architecture/news-intelligence-digest-feishu-plan-v1.md)
- [新闻智能分类、摘要、排序与飞书推送 LLD v1（M0 数据/容量盘点已完成；模型基准待单独授权）](/Users/congming/github/goldenshare/docs/architecture/news-intelligence-digest-feishu-low-level-design-v1.md)
- [Goldenshare 新闻原稿清洗总方案 v1（一期已本地实现，待 Prod 隔离验收）](/Users/congming/github/goldenshare/docs/architecture/news-intelligence-cleaning-plan-v1.md)
- [Goldenshare 新闻原稿清洗一期低层设计 v1（代码接线、测试及开工审计）](/Users/congming/github/goldenshare/docs/architecture/news-intelligence-cleaning-low-level-design-v1.md)
- [新闻智能简报 M0 只读测量报告（2026-09-24；30 窗口、HDD/硬件与来源门禁）](/Users/congming/github/goldenshare/docs/architecture/news-intelligence-digest-feishu-m0-readonly-validation-2026-09-24.md)
- [新闻关联与股票详情事件展示维护说明（已合并技术方案；2026-09-01/09-09 两阶段结案）](/Users/congming/github/goldenshare/docs/architecture/news-stock-linking-low-level-design-v1.md)
- [`top_list` 维护说明（当前批次版本选择；历史迁移不可重跑）](/Users/congming/github/goldenshare/docs/architecture/top-list-business-identity-and-source-version-plan-v1.md)
> 本节中涉及旧 `lake_console/backend`、Kopia 或旧 Lake Root 的条目，均保留作历史实现/方案证据；不作为当前 Dagster Lake、新开发、迁移、bootstrap、修复或写湖依据。当前正式 Lake 规则以根目录 `AGENTS.md` 和 `lake_console/orchestrator/src/orchestrator/defs/paths.py` 为准，禁止新增或调用 Kopia。


## 4. Ops 运营（S2）

2026-09-09：手动维护与时间模式两份旧方案的有效内容已并入 [Ops 当前契约 §11](/Users/congming/github/goldenshare/docs/ops/ops-contract-current.md#manual-maintenance) 与 API 参考；Workflow 保留独立清单。五份收敛为三份的去向见 [整合记录](/Users/congming/github/goldenshare/docs/governance/docs-information-architecture-v1.md#ops-manual-consolidation-20260909)。

- [Ops 运营后台 API 全量说明 v1](/Users/congming/github/goldenshare/docs/ops/ops-api-reference-v1.md)
- [Ops TaskRun 执行与观测契约（已并入分页进度与 ETA；历史运行验收待核实）](/Users/congming/github/goldenshare/docs/ops/ops-task-run-observability-redesign-plan-v1.md)
- [Ops 任务完成后处理 Worker 运行契约（刷新、条件审计、通知及失败边界）](/Users/congming/github/goldenshare/docs/ops/ops-task-completion-side-effect-worker-plan-v1.md)
- [Ops 自动任务日期策略 v1（现行七种策略与日期传导）](/Users/congming/github/goldenshare/docs/ops/ops-schedule-calendar-policy-plan-v1.md)
- [Ops 自动任务能力契约 v1（已合并 LLD；P5 生产迁移验收待核实）](/Users/congming/github/goldenshare/docs/ops/ops-automation-capability-contract-plan-v1.md)
- [Prod周线执行计划故障修复方案与LLD（2026-10-24）](/Users/congming/github/goldenshare/docs/ops/ops-scheduler-failure-recovery-plan-and-low-level-design-v1.md)
- [Ops 新闻日内高频自动任务方案 v1（已实现并结案，2026-09-01）](/Users/congming/github/goldenshare/docs/ops/ops-intraday-news-high-frequency-schedule-plan-v1.md)
- [Ops 数据集展示目录 v1（现行来源与消费边界；分组最终确认待核实）](/Users/congming/github/goldenshare/docs/ops/ops-dataset-catalog-view-plan-v1.md)
- [Ops Biz 数据集投影契约 v1（合并一期与 LLD；部署验收待核实）](/Users/congming/github/goldenshare/docs/ops/ops-biz-dataset-auto-projection-plan-v1.md)
- [Ops Freshness 现行契约（策略、状态投影、查询边界与退场结论）](/Users/congming/github/goldenshare/docs/ops/ops-freshness-policy-explicit-mapping-plan-v1.md)
- [股票分钟行情源站探测说明（现行样本、日期与配置边界；历史生产验收待核实）](/Users/congming/github/goldenshare/docs/ops/ops-stk-mins-remote-source-probe-plan-v1.md)
- [指数日线源站探测说明（已合并 LLD；保留样本池、日志修复和历史验收）](/Users/congming/github/goldenshare/docs/ops/ops-index-daily-remote-source-probe-plan-v1.md)
- [分钟线任务执行隔离与运维说明（已合并 LLD；领取、取消、CLI 与部署边界）](/Users/congming/github/goldenshare/docs/ops/ops-stk-mins-dedicated-worker-execution-lane-plan-v1.md)
- [`kpl_list` 次日发布适配与自动维护方案 v1（现行链路与配置缺口；历史生产验收待核实）](/Users/congming/github/goldenshare/docs/ops/ops-kpl-list-next-day-release-plan-v1.md)
- [指数日线完整性审计、补漏与激活池说明（现行机制；历史生产验收未独立核实）](/Users/congming/github/goldenshare/docs/ops/ops-index-daily-completeness-reconciliation-plan-v2.md)
- [生产 PostgreSQL HDD 历史迁移记录（分钟线与筹码迁移合并；非当前操作手册）](/Users/congming/github/goldenshare/docs/ops/prod-postgresql-hdd-migration-history-v1.md)
- [指数与股票技术因子全量迁至 HDD 方案 v1（待确认；仅迁移后验收 300/2000 查询；未执行迁移）](/Users/congming/github/goldenshare/docs/ops/factor-pro-full-hdd-migration-plan-v1.md)
- [Ops 实时流监控：页面与健康状态（四组接口、轮询及异常边界）](/Users/congming/github/goldenshare/docs/ops/ops-realtime-market-data-page-design-v1.md)
- [Ops 实时流配置中心：配置、发布与生效（已合并 M1–M8 有效清单与原型要求；历史验收单列）](/Users/congming/github/goldenshare/docs/ops/ops-realtime-config-center-technical-plan-v1.md)
- [主要 ETF 1 分钟异动监控方案（六日回放与播报策略）](/Users/congming/github/goldenshare/docs/ops/ops-etf-realtime-volume-anomaly-monitor-plan-v1.md) · [低层设计 v1（行情输入、判断与飞书播报，待评审）](/Users/congming/github/goldenshare/docs/ops/ops-etf-realtime-volume-anomaly-monitor-low-level-design-v1.md)
- [运维工作流目录与实现清单](/Users/congming/github/goldenshare/docs/ops/ops-workflow-catalog-v1.md)
- [基础主数据刷新：ETF 基础信息失败后继续方案 v1（本地已实现并审计；未部署）](/Users/congming/github/goldenshare/docs/ops/ops-reference-data-refresh-etf-basic-continue-plan-v1.md)
- [基础主数据刷新：ETF 基础信息失败后继续 LLD v1（41 项验证通过；含真实写入最小接入与取消边界；未部署）](/Users/congming/github/goldenshare/docs/ops/ops-reference-data-refresh-etf-basic-continue-low-level-design-v1.md)
- [每日收盘后维护临时移除股票技术面因子方案 v1（本地已实现并审计；未部署）](/Users/congming/github/goldenshare/docs/ops/ops-daily-market-close-stock-factor-pro-pause-plan-v1.md)
- [每日收盘后维护临时移除股票技术面因子 LLD v1（本地 27 步；53 条验证通过、1 条既有失败；未部署）](/Users/congming/github/goldenshare/docs/ops/ops-daily-market-close-stock-factor-pro-pause-low-level-design-v1.md)
- [审查中心使用与查询说明（指数激活池、板块口径与审计导航）](/Users/congming/github/goldenshare/docs/ops/ops-review-center-design-v1.md)
- [审查中心功能审计（2026-10-26：页面、API、数据检查范围、自动补齐边界与测试证据）](/Users/congming/github/goldenshare/docs/ops/ops-review-center-capability-audit-20261026.md)
- [Tushare 数据集审计与公共事实模型（HTML，2026-10-30：91 个数据集的方法参数、公共日期和每日股票交易事实、生成复用与审计组合）](/Users/congming/github/goldenshare/docs/ops/prod-dataset-audit-classification-20261030.html)
- [日期完整性与日期对象矩阵审计说明（已合并对象矩阵及性能专项；区分现行机制、限制和历史验收）](/Users/congming/github/goldenshare/docs/ops/dataset-date-completeness-audit-design-v2.md)
- [多源对账工具与后续需求（现行 CLI、阈值边界及未实施平台设想）](/Users/congming/github/goldenshare/docs/ops/reconcile-capability-requirements-v1.md)
- [Tushare 请求执行规则阅读入口（旧逐数据集表已退出维护；保留特殊规则去向）](/Users/congming/github/goldenshare/docs/ops/tushare-request-execution-policy-v1.md)

说明：旧任务 API、旧状态表退场、任务显示名收口等过渡方案已并入 [Ops 当前契约（统一版）](/Users/congming/github/goldenshare/docs/ops/ops-contract-current.md)、[Ops API 全量说明](/Users/congming/github/goldenshare/docs/ops/ops-api-reference-v1.md) 与 TaskRun 当前基线，主索引不再保留独立历史文档。

## 5. 数据集研发（S3）

- [股票每日指标扩充需求：Prod/DG 收盘涨跌状态方案与 LLD（扩充待开发；维护进度与 DG 日期锁已隔离修复，未部署）](/Users/congming/github/goldenshare/docs/datasets/daily-basic-limit-status-expansion-plan-and-low-level-design-v1.md)

- [DG国际指数10月4日补探测及近期分区收尾方案与LLD（2026-10-26；写入修正与单日重执行已完成，131项隔离回归通过）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-index-global-recovery-20261026-plan-and-low-level-design.md)

- [申万 SW2021 行业分类 `index_classify` Prod 数据集 LLD v1（M0–M5 已完成，M6 历史事实与回补暂缓）](/Users/congming/github/goldenshare/docs/datasets/index-classify-sw2021-low-level-design-v1.md)
- [申万 SW2021 行业成员 `index_member_all` Prod 数据集 LLD v1（M0–M5 已完成，M6 历史事实与回补暂缓）](/Users/congming/github/goldenshare/docs/datasets/index-member-all-sw2021-low-level-design-v1.md)
- [申万 SW2021 行业日行情 `sw_daily` Prod 数据集 LLD v1（M0–M5 已完成，M6 历史事实与回补暂缓）](/Users/congming/github/goldenshare/docs/datasets/sw-daily-sw2021-low-level-design-v1.md)
- [A股市场温度/情绪与 Walk-forward 指标口径说明 v1](/Users/congming/github/goldenshare/docs/datasets/market-mood-metrics-and-walkforward-spec-v1.md)
- [Prod 指数日线现行机制与周、月线切换及更新方案](/Users/congming/github/goldenshare/docs/datasets/index-series-active-sync-mechanism.md)
- [指数分钟成交量归一化、入库保护与页面展示方案 v1（阶段 2 隔离试点已验收，待正式切换）](/Users/congming/github/goldenshare/docs/datasets/index-minute-volume-normalization-plan-v1.md)
- [指数分钟成交量归一化、入库保护与页面展示 LLD v1（阶段 2 隔离试点已验收，待正式切换）](/Users/congming/github/goldenshare/docs/datasets/index-minute-volume-normalization-low-level-design-v1.md)
- [深证成指 DG 历史日线量额修复方案与验收记录 v1（最近三年已验收）](/Users/congming/github/goldenshare/docs/datasets/index-volume-normalization-plan-v1.md)
- [Prod 指数周线和月线低层设计 v1（待审阅）](/Users/congming/github/goldenshare/docs/datasets/prod-index-period-low-level-design-v1.md)
- [DG 指数周线、月线数据集方案与低层设计 v1（周月分区、完整历史文件；复用 DG 日线 Silver，组件取得正式周期值；未开发）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-index-period-onboarding-plan-and-low-level-design-v1.md)
- [指数基础信息维护说明（当前输入、日期存储与权重回退；market 来源口径差异单列）](/Users/congming/github/goldenshare/docs/datasets/index-basic-source-alignment-fix-plan-v1.md)
- [板块日线字段与存储说明（合并 DC 主键与 THS 估值方案；区分 Raw 视图与双层写入）](/Users/congming/github/goldenshare/docs/datasets/board-daily-fields-and-storage.md)
- [DG 东财概念、风格与特殊板块映射方案 v1（首版正式发布验收通过）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-dc-concept-classification-plan-v1.md)
- [DG 东财概念、风格与特殊板块映射低层设计 v1（首版正式发布验收通过）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-dc-concept-classification-low-level-design-v1.md)
- [DG DC 板块暂未形成行情处理 LLD v1（代码与隔离回归完成，生产验收待执行；复用核心 check 保存覆盖明细）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-dc-board-quote-availability-low-level-design-v1.md)
- [股票周/月线维护说明（已并入日期指南 §4，含接口来源与执行入口）](/Users/congming/github/goldenshare/docs/architecture/dataset-date-model-consumer-guide-v1.md#period-anchors)
- [资金流多源融合与对账说明（现行发布、CLI/Seed 副作用与未实现质量建议分列）](/Users/congming/github/goldenshare/docs/datasets/moneyflow-multi-source-fusion-strategy-v1.md)
- [Dagster 七个 Tushare 资金流向数据集接入技术方案 v1（基线已提交，P0核验中；Prod Raw 历史初始化、DG 直采日更）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-moneyflow-tushare-onboarding-plan-v1.md)

说明：资金流 6 数据集的拍板结论已并入各自正式开发文档（不再维护独立拍板清单）。

2026-09-10：DC 主键修复、THS 估值扩表两份旧方案已合入板块日线说明；index_basic 原路径保留并改为现行说明。历史迁移不是再次清表或重跑的授权，[合并去向与验证边界](/Users/congming/github/goldenshare/docs/governance/docs-information-architecture-v1.md#dataset-field-repairs-consolidation-20260910)见治理记录。


主要数据集开发说明：

- [A股业绩快报 `express` 当前设计与维护说明（可修订事实；事故、历史验收与当时未闭环证据分列）](/Users/congming/github/goldenshare/docs/datasets/equity-express-low-level-design-v1.md)
- [A股财务指标 `fina_indicator` 维护说明（已合并 LLD；保留 2026-08-29 生产验收关闭结论）](/Users/congming/github/goldenshare/docs/datasets/fina-indicator-dataset-development.md)
- [A股利润表 `income` 维护说明与财务三表共用规则（已合并 LLD；保留 2026-08-30 初始范围 Prod 验收）](/Users/congming/github/goldenshare/docs/datasets/income-dataset-development.md)
- [A股资产负债表 `balancesheet` 维护说明（已合并 LLD；保留 2026-08-30 初始范围 Prod 验收）](/Users/congming/github/goldenshare/docs/datasets/balancesheet-dataset-development.md)
- [A股现金流量表 `cashflow` 维护说明（已合并 LLD；保留 2026-08-30 初始范围 Prod 验收）](/Users/congming/github/goldenshare/docs/datasets/cashflow-dataset-development.md)
- 财务三表原 LLD 已并入各自维护说明，共用规则集中在 income；[合并去向与保留边界](/Users/congming/github/goldenshare/docs/governance/docs-information-architecture-v1.md#cyq-biying-financial-docs-consolidation-20260910)见治理记录。
- [公募基金九数据集接入总览与分批推进计划 v1（B0–B4 已生产验收；B7 fund_portfolio M0–M3 已生产验收，尚未历史回补或创建 schedule）](/Users/congming/github/goldenshare/docs/datasets/public-fund-nine-dataset-onboarding-program-plan-v1.md)
- [公募基金 B0：观察快照直出最小地基 LLD v1（已实现）](/Users/congming/github/goldenshare/docs/datasets/public-fund-b0-observed-snapshot-foundation-low-level-design-v1.md)
- [公募基金 B1：基金管理人与业绩基准库 LLD v1（已实现并完成生产验收）](/Users/congming/github/goldenshare/docs/datasets/public-fund-b1-static-reference-low-level-design-v1.md)
- [公募基金 B2：基金列表 LLD v1（M3 生产验收通过，尚未创建 schedule）](/Users/congming/github/goldenshare/docs/datasets/public-fund-b2-fund-basic-low-level-design-v1.md)
- [公募基金 B3：基金经理 LLD v1（M3 生产验收通过，尚未创建 schedule）](/Users/congming/github/goldenshare/docs/datasets/public-fund-b3-fund-manager-low-level-design-v1.md)
- [公募基金 B4：基金规模 LLD v1（B4-FS-M3 生产验收通过，尚未创建 schedule 或回补历史）](/Users/congming/github/goldenshare/docs/datasets/public-fund-b4-fund-share-low-level-design-v1.md)
- [公募基金 B4：基金分红 LLD v1（B4-FD-M3 生产验收通过，尚未创建 schedule 或回补历史）](/Users/congming/github/goldenshare/docs/datasets/public-fund-b4-fund-div-low-level-design-v1.md)
- [公募基金 B7：基金持仓 LLD v1（M3 生产验收通过，尚未历史回补或创建 schedule）](/Users/congming/github/goldenshare/docs/datasets/public-fund-b7-fund-portfolio-low-level-design-v1.md)
- 公募基金七份已接入发现审计已并入以上 LLD，不再保留重复正文；[合并去向与保留证据](/Users/congming/github/goldenshare/docs/governance/docs-information-architecture-v1.md#sw-public-fund-docs-consolidation-20260910)见治理记录。未接入的[基金净值](/Users/congming/github/goldenshare/docs/datasets/fund-nav-onboarding-discovery-audit.md)与[基金技术面因子](/Users/congming/github/goldenshare/docs/datasets/fund-factor-pro-onboarding-discovery-audit.md)继续保留发现审计。
- [BIYING 股票日线维护说明（Raw-only；表名元数据差异单列）](/Users/congming/github/goldenshare/docs/datasets/biying-equity-daily-dataset-development.md)
- [BIYING 资金流向维护说明（Raw→Std→共享 Serving 发布）](/Users/congming/github/goldenshare/docs/datasets/biying-moneyflow-dataset-development.md)
- [ETF 基准指数维护说明（现行过滤器、表与日期模型）](/Users/congming/github/goldenshare/docs/datasets/etf-index-dataset-development.md)
- [ETF 日线维护说明（Raw/Serving 两阶段与 Basic 发布筛选）](/Users/congming/github/goldenshare/docs/datasets/etf-fund-daily-dataset-development.md)
- [ETF 申赎清单维护说明（已合并 LLD；Basic 资格、上市日裁剪与半年窗口）](/Users/congming/github/goldenshare/docs/datasets/etf-sh-cons-dataset-development.md)
- [ETF 份额规模维护说明（已合并 LLD；交易日 unit 内分页，不读 Basic）](/Users/congming/github/goldenshare/docs/datasets/etf-share-size-dataset-development.md)
- [ETF 每日持仓组合（深市）维护说明（已合并 LLD；Basic 资格、上市日裁剪与月窗口）](/Users/congming/github/goldenshare/docs/datasets/etf-sz-cons-dataset-development.md)
- 2026-09-10：资金流、剩余财务与 ETF 三批共 10 份收敛为 6 份；四份重复 LLD 已并入对应维护说明。[逐文件去向、保留证据与验证边界](/Users/congming/github/goldenshare/docs/governance/docs-information-architecture-v1.md#moneyflow-financial-etf-docs-consolidation-20260910)见治理记录。
- [基金复权因子维护说明（Prod Raw/Core 双写、可选代码过滤）](/Users/congming/github/goldenshare/docs/datasets/fund-adj-dataset-development.md)
- [融资融券汇总维护与源端探测说明（Raw-only/view、时间规则与运行限制）](/Users/congming/github/goldenshare/docs/datasets/margin-dataset-development.md)
- [融资融券明细维护与低层设计（direct-serving、独立 probe；正式响应缺字段校验仍有缺口；生产记录截至 2026-08-03）](/Users/congming/github/goldenshare/docs/datasets/margin-detail-low-level-design-v1.md)
- [DG 两融与市场交易统计接入方案 v1（四项 Raw 正式验收及五项指标口径）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-market-margin-raw-onboarding-plan-v1.md)
- [DG 融资融券交易汇总 Raw LLD v1（历史和自动日更已验收）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-margin-raw-low-level-design-v1.md)
- [DG 融资融券交易明细 Raw LLD v1（历史和自动日更已验收）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-margin-detail-raw-low-level-design-v1.md)
- [DG 沪深市场每日交易统计 Raw LLD v1（历史和晚间日更已验收）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-daily-info-raw-low-level-design-v1.md)
- [DG 深圳市场每日交易概况 Raw LLD v1（历史和晚间日更已验收，保留源缺报记录）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-sz-daily-info-raw-low-level-design-v1.md)
- [每日涨跌停价格维护说明（Raw-only/view、业务消费者与完整性审计）](/Users/congming/github/goldenshare/docs/datasets/stk-limit-dataset-development.md)
- [股票开盘与收盘集合竞价维护说明（已合并两份接入文档；Raw-only/view、独立迁移与历史验收）](/Users/congming/github/goldenshare/docs/datasets/stk-auction-dataset-development.md)
- 原开盘、收盘说明已并入以上文档；[合并去向与保留边界](/Users/congming/github/goldenshare/docs/governance/docs-information-architecture-v1.md#stk-auction-docs-consolidation-20260910)见治理记录。
- [神奇九转指标](/Users/congming/github/goldenshare/docs/datasets/stk-nineturn-dataset-development.md)
- [神奇九转指标 Lake prod-raw-db 导出方案](/Users/congming/github/goldenshare/docs/datasets/stk-nineturn-prod-raw-db-lake-export-plan.md)
- [Dagster 神奇九转数据集接入方案](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-stk-nineturn-dataset-onboarding-plan.md)
- [Dagster 神奇九转数据集接入 LLD](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-stk-nineturn-dataset-onboarding-low-level-design.md)
- [25股历史因子及DG下游修复方案（暂停、后置；周/月Raw及Silver完成后另行确认）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-stock-adj-factor-history-repair-plan-v1.md)
- [25股修复LLD（R1/R2已提交、R3暂停现场及未实施优化）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-stock-adj-factor-history-repair-low-level-design-v1.md)
- [股票历史分钟维护说明（现行 Prod 模型、成交额读取及整窗 unit）](/Users/congming/github/goldenshare/docs/datasets/stk-mins-dataset-development.md)
- [Prod 股票分钟行情成交额精度改造方案 v1（阶段 2 已切换，待首批数据验收）](/Users/congming/github/goldenshare/docs/datasets/stk-mins-amount-precision-plan-v1.md)
- [Prod 股票分钟行情成交额精度改造 LLD v1（含阶段 1 验收和阶段 2 切换记录）](/Users/congming/github/goldenshare/docs/datasets/stk-mins-amount-precision-low-level-design-v1.md)
- [指数历史分钟维护说明（激活池、默认五频与存在性探测；后续生产验收未复核）](/Users/congming/github/goldenshare/docs/datasets/index-mins-dataset-development.md)
- [主要指数历史分钟线数据集开发说明（Lake/Dagster，开发完成，待独立运维验收）](/Users/congming/github/goldenshare/docs/datasets/major-index-mins-dataset-development.md)
- [指数四浪反弹失效与趋势反转量化回测方案 v1（独立专项案例，暂缓实施）](/Users/congming/github/goldenshare/docs/datasets/index-wave4-trend-reversal-backtest-plan-v1.md)
- [波浪浪型识别开源源码学习与 Goldenshare 适配审计 v1（通用波浪主线，G2 第一轮已执行）](/Users/congming/github/goldenshare/lake_console/docs/design/elliott-wave-source-study-and-goldenshare-adaptation-audit-v1.md)
- [通用波浪识别 G0 冻结合同 v1（D01～D10 已确认，G1 已验收，G2 第一轮已执行）](/Users/congming/github/goldenshare/lake_console/docs/design/index-wave-g0-generic-contract-v1.md)
- [通用波浪识别 G1 纯内核实现与验收记录 v1（F01～F44 已通过）](/Users/congming/github/goldenshare/lake_console/docs/design/index-wave-g1-core-implementation-and-acceptance-v1.md)
- [通用波浪识别 G2 真实数据只读验证与概率校准记录 v1（日线通过，120 分钟带缺口）](/Users/congming/github/goldenshare/lake_console/docs/design/index-wave-g2-readonly-real-data-validation-v1.md)
- [Dagster 股票分钟线连续性治理专项方案（HTML，M1-M8 已落地 / 后续 M9-M10 待收口）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-stk-mins-continuity-governance.html)
- [Dagster 股票分钟线连续性治理 LLD（HTML，M1-M8 已落地 / 后续 M9-M10 待收口）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-stk-mins-continuity-governance-low-level-design.html)
- [股票历史分钟行情存储瘦身与滚动冷热治理方案 v1（表结构已实施；P0 安全复审完成，备份门禁 No-Go，生产迁移待单独授权）](/Users/congming/github/goldenshare/docs/datasets/stk-mins-storage-slimming-plan-v1.md)
- [股票技术面因子维护说明（已合并 Raw 直出与历史重刷方案；区分存在性门禁、规划顺序和恢复限制）](/Users/congming/github/goldenshare/docs/datasets/stk-factor-pro-dataset-development.md)
- [股票技术因子 DG 接入技术方案 v1（前交易日优先且仅补一次、因子就绪后启动、先存完整回刷名单；手动历史repair、adj_factor为准及全天停牌例外已确认，未开发）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-stock-technical-factor-onboarding-plan-v1.md)
- [股票技术因子 DG 接入 LLD v1（草案；日期保护、上游前置、名单时序及分阶段发布细化；手动repair入口及停牌例外已细化，工程验证见正文）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-stock-technical-factor-onboarding-low-level-design-v1.md)
- [tushare数据下载组件业务使用文档 v1（HTML；调用示例、六模式、回调、取消、错误码与排障；真实数据集待登记）](/Users/congming/github/goldenshare/lake_console/docs/architecture/tushare-download-component-usage-v1.html)
- [tushare数据下载组件技术方案（HTML；组件开发已收尾，四单元/六模式及26项对账；真实数据集接入另行验证）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-tushare-request-common-module-comparison-v1.html)
- [tushare数据下载组件 LLD v1（HTML；组件开发已收尾，167项隔离验证通过；真实数据集接入另按T15推进）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-tushare-download-component-low-level-design-v1.html)
- 原复权变化重刷、Raw 直出两份方案已并入以上说明，不再作为独立执行指引；[合并去向与保留边界](/Users/congming/github/goldenshare/docs/governance/docs-information-architecture-v1.md#stk-factor-docs-consolidation-20260910)见治理记录。
- [指数技术因子维护说明（已合并接入方案与 LLD；区分手动/自动输入、轻量探测与历史验收）](/Users/congming/github/goldenshare/docs/datasets/idx-factor-pro-dataset-development.md)
- 原指数技术因子 LLD 已并入以上说明；[合并去向与保留边界](/Users/congming/github/goldenshare/docs/governance/docs-information-architecture-v1.md#idx-factor-docs-consolidation-20260910)见治理记录。
- [每日停复牌维护说明（Prod Raw-only/view、事实身份与消费者边界）](/Users/congming/github/goldenshare/docs/datasets/suspend-d-dataset-development.md)
- [本地 DG 停牌历史确认事实持久化与统一消费技术方案 v1（S0–S5完成；旧CSV退出、回归及专项环境清理完成）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-stock-suspend-confirmed-facts-technical-plan-v1.md)
- [本地 DG 停牌历史确认事实持久化与统一消费 LLD v1（§18.35：156个逻辑用例通过、精确清理及保留项对账；TODO关闭）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-stock-suspend-confirmed-facts-low-level-design-v1.md#s5-final-closeout)
- [本地 DG 停牌历史确认事实 S0 审计清单 v1（来源、日历、6,166 个输入文件及现有效果已核验；仅只读）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-stock-suspend-confirmed-facts-s0-audit-checklist-v1.md)
- [ST 股票列表](/Users/congming/github/goldenshare/docs/datasets/stock-st-dataset-development.md)
- [ST 历史缺日修复工具（已实现；apply 重算、整日审查与双表写入边界）](/Users/congming/github/goldenshare/docs/datasets/stock-st-missing-date-reconstruction-plan-v1.md)
- 2026-09-10：ETF、Prod 分钟与历史修复三批共 10 份收敛为 8 份；[逐文件去向与保留边界](/Users/congming/github/goldenshare/docs/governance/docs-information-architecture-v1.md#etf-minute-repair-docs-consolidation-20260910)见治理记录，不改变代码或生产数据。
- [个股资金流向（THS）](/Users/congming/github/goldenshare/docs/datasets/moneyflow-ths-dataset-development.md)
- [个股资金流向（DC）](/Users/congming/github/goldenshare/docs/datasets/moneyflow-dc-dataset-development.md)
- [概念板块资金流向（THS）](/Users/congming/github/goldenshare/docs/datasets/moneyflow-cnt-ths-dataset-development.md)
- [行业资金流向（THS）](/Users/congming/github/goldenshare/docs/datasets/moneyflow-ind-ths-dataset-development.md)
- [板块资金流向（DC）](/Users/congming/github/goldenshare/docs/datasets/moneyflow-ind-dc-dataset-development.md)
- [大盘资金流向（DC）](/Users/congming/github/goldenshare/docs/datasets/moneyflow-mkt-dc-dataset-development.md)
- [新闻快讯](/Users/congming/github/goldenshare/docs/datasets/news-dataset-development.md)
- [新闻联播文字稿](/Users/congming/github/goldenshare/docs/datasets/cctv-news-dataset-development.md)
- [新闻通讯](/Users/congming/github/goldenshare/docs/datasets/major-news-dataset-development.md)
- [DG 新闻通讯接入方案 v1](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-major-news-onboarding-plan-v1.md)
- [DG 新闻通讯低层设计 v1](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-major-news-onboarding-low-level-design-v1.md)
- [上市公司公告](/Users/congming/github/goldenshare/docs/datasets/anns-d-dataset-development.md)
- [DG 上市公司公告接入技术方案 v1（单job九日更新；中断与隔离验收完成，未重载）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-anns-d-onboarding-plan-v1.md)
- [DG 上市公司公告接入 LLD v1（613项回归；取消、九日恢复及测量结果见第17节）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-anns-d-onboarding-low-level-design-v1.md)
- [上市公司公告同步完善技术方案 v1（P0；缺值保存、完整覆盖及历史任务恢复）](/Users/congming/github/goldenshare/docs/datasets/anns-d-sync-technical-plan-v1.md)
- [上市公司公告同步完善 LLD v1（P0；身份、持久化、预算、迁移及验收矩阵）](/Users/congming/github/goldenshare/docs/datasets/anns-d-sync-low-level-design-v1.md)
- [上市公司公告 PDF 本地归档技术方案 v1（DG 来源、限速与续跑）](/Users/congming/github/goldenshare/docs/datasets/anns-d-pdf-download-technical-plan-v1.md)
- [上市公司公告 PDF 本地归档 LLD v1（外盘门禁、文件恢复与台账维护）](/Users/congming/github/goldenshare/docs/datasets/anns-d-pdf-download-low-level-design-v1.md)
- [上证E互动问答](/Users/congming/github/goldenshare/docs/datasets/irm-qa-sh-dataset-development.md)
- [深证互动易问答](/Users/congming/github/goldenshare/docs/datasets/irm-qa-sz-dataset-development.md)
- [券商研究报告](/Users/congming/github/goldenshare/docs/datasets/research-report-dataset-development.md)
- [券商每月荐股](/Users/congming/github/goldenshare/docs/datasets/broker-recommend-dataset-development.md)
- [每日筹码及胜率维护说明（按交易日分页；Raw/view 与历史测量分列）](/Users/congming/github/goldenshare/docs/datasets/cyq-perf-dataset-development.md)
- [DG 每日涨跌停价格接入方案 v1（7 个 Raw 字段，待评审）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-stk-limit-onboarding-plan-v1.md)
- [DG 每日涨跌停价格低层设计 v1](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-stk-limit-onboarding-low-level-design-v1.md)
- [DG 每日涨跌停名单接入方案 v1（19 个 Raw 字段，待评审）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-limit-list-d-onboarding-plan-v1.md)
- [DG 每日涨跌停名单低层设计 v1](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-limit-list-d-onboarding-low-level-design-v1.md)
- [DG 同花顺涨跌停榜单接入方案 v1（M9.5 日更已启用，待交易日验收）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-limit-list-ths-onboarding-plan-v1.md) · [低层设计 v1](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-limit-list-ths-onboarding-low-level-design-v1.md)
- [DG 股票收盘封板与连板天梯自主计算方案 v1](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-stock-limit-streak-plan-v1.md) · [低层设计 v1](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-stock-limit-streak-low-level-design-v1.md)
- [DG 东方财富最强板块统计自主计算方案 v1（M11.4 设计已通过）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-dc-board-strength-plan-v1.md) · [低层设计 v1](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-dc-board-strength-low-level-design-v1.md)
- [DG 同花顺板块列表接入方案 v1](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-ths-index-onboarding-plan-v1.md) · [低层设计 v1](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-ths-index-onboarding-low-level-design-v1.md)
- [DG 同花顺板块成分接入方案 v1](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-ths-member-onboarding-plan-v1.md) · [低层设计 v1](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-ths-member-onboarding-low-level-design-v1.md)
- [DG 同花顺板块日线行情接入方案 v1](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-ths-daily-onboarding-plan-v1.md) · [低层设计 v1](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-ths-daily-onboarding-low-level-design-v1.md)
- [每日筹码分布维护说明（股票×1095自然日窗口；股票池回退差异单列）](/Users/congming/github/goldenshare/docs/datasets/cyq-chips-dataset-development.md)
- [DG 筹码分布估算与逐笔成交验证（研究记录，含交互图）](/Users/congming/github/goldenshare/docs/datasets/cyq-distribution-research-v1.md)
- [股票历史基础列表](/Users/congming/github/goldenshare/docs/datasets/bak-basic-dataset-development.md)
- [北交所新旧代码对照](/Users/congming/github/goldenshare/docs/datasets/bse-mapping-dataset-development.md)
- [股票曾用名](/Users/congming/github/goldenshare/docs/datasets/namechange-dataset-development.md)
- [ST 风险警示事件维护说明（已合并字段修复 LLD；历史事故、迁移边界与验收证据分列）](/Users/congming/github/goldenshare/docs/datasets/st-dataset-development.md)
- [上市公司基本信息](/Users/congming/github/goldenshare/docs/datasets/stock-company-dataset-development.md)
- 2026-09-10：资金流、新闻资讯与基础资料三批共 21 份整理为 20 份；ST 字段修复 LLD 已并入事件维护说明，其余保留独立合同。[逐文件处理与证据边界](/Users/congming/github/goldenshare/docs/governance/docs-information-architecture-v1.md#moneyflow-news-reference-docs-consolidation-20260910)见治理记录。

## 6. 前端、业务与发布（S4）

- 财势探查「主要ETF（国家队）监测」（第 1 阶段真实 DG 对账完成，待验收确认） [技术实施方案 v1](../wealth/docs/pages/wealth-exploration/major-etf-monitor-implementation-design-v1.md) · [低层设计 v1](../wealth/docs/pages/wealth-exploration/major-etf-monitor-low-level-design-v1.md)
- 财势探查「主要ETF（国家队）净申赎监测」（第 1 阶段独立审计通过，待确认） [方案 v1](../wealth/docs/pages/wealth-exploration/major-etf-monitor-net-subscription-product-plan-v1.md) · [LLD v1](../wealth/docs/pages/wealth-exploration/major-etf-monitor-net-subscription-low-level-design-v1.md)
- [上证指数详情页日线接入方案 v1（四组指标、分页与图层日期对齐，待评审）](/Users/congming/github/goldenshare/wealth/docs/pages/index-detail/index-detail-daily-kline-integration-implementation-design-v1.md)
- [指数详情页周线、月线实施方案 v1（阶段三本机真实页面验收通过）](/Users/congming/github/goldenshare/wealth/docs/pages/index-detail/index-detail-weekly-monthly-implementation-design-v1.md)
- [指数详情页周线、月线 LLD v1（接口与真实页面验收）](/Users/congming/github/goldenshare/wealth/docs/pages/index-detail/index-detail-weekly-monthly-low-level-design-v1.md)
- [财势乾坤交易助手技术实施方案 v1（核验草稿；本金分配边界已确认，账户期间计算已展开，未编码）](/Users/congming/github/goldenshare/wealth/docs/pages/trading-assistant/trading-assistant-implementation-design-v1.md)
- [我的自选分组能力技术实施方案 v2（十项评审修订已确认并回填；尚未开发）](/Users/congming/github/goldenshare/wealth/docs/pages/watchlist/watchlist-grouping-implementation-design-v2.md)
- [我的自选分组能力低层设计 v2（含代码审计、修订对账与三阶段门禁；尚未开发）](/Users/congming/github/goldenshare/wealth/docs/pages/watchlist/watchlist-grouping-low-level-design-v2.md)
- [财势天下登录页视觉改版与鉴权接入技术方案 v1（开发完成，待用户部署验收）](/Users/congming/github/goldenshare/wealth/docs/pages/login/login-page-auth-design-v1.md)
- [财势天下登录页视觉改版低层设计 v1（修订 v1.2，含登录校验脱敏与开发对账）](/Users/congming/github/goldenshare/wealth/docs/pages/login/login-page-auth-low-level-design-v1.md)
- [前端技术选型历史决策（保留取舍，不作为新建工程指令）](/Users/congming/github/goldenshare/docs/frontend/frontend-technology-and-component-selection.md)
- [前端当前强约束（统一基线）](/Users/congming/github/goldenshare/docs/frontend/frontend-current-standards.md)
- [前端交付流程规范 v1](/Users/congming/github/goldenshare/docs/frontend/frontend-delivery-workflow-v1.md)
- [前端设计 Tokens 与组件目录 v2](/Users/congming/github/goldenshare/docs/frontend/frontend-design-tokens-and-component-catalog-v1.md)
- [前端组件 Showcase v1（HTML 对照）](/Users/congming/github/goldenshare/docs/frontend/frontend-component-showcase-v1.html)
- [前端数据集审计页面设计 v1（第一期历史设计；现行日期／对象矩阵机制见 Ops 主说明）](/Users/congming/github/goldenshare/docs/frontend/frontend-date-completeness-audit-page-design-v1.md)
- [前端治理历史记录（Phase0–6、Overview 与 Ops 事实消费审计）](/Users/congming/github/goldenshare/docs/frontend/frontend-governance-rollout-plan-v1.md)
- [前端质量门禁与截图回归（已合并矩阵和 smoke 说明）](/Users/congming/github/goldenshare/docs/frontend/frontend-regression-and-baseline-workflow-v1.md)
- [行情主系统接口规范](/Users/congming/github/goldenshare/docs/platform/quote-detail-api-spec-v1.md)
- [远程部署历史审计（2026-05/06；不代表当前生产状态）](/Users/congming/github/goldenshare/docs/release/remote-server-deployment-overview-v1.html)
- [发版流程 v1](/Users/congming/github/goldenshare/docs/release/release-process-v1.md)
- [本地/生产操作边界（含启动脚本自动安装前提）](/Users/congming/github/goldenshare/docs/release/local-prod-operation-boundary-v1.md)

## 7. 数据源接口说明

- [数据源接口说明目录规范](/Users/congming/github/goldenshare/docs/sources/README.md)
- [Tushare 接口说明目录](/Users/congming/github/goldenshare/docs/sources/tushare/README.md)
- [Tushare 接口总索引（CSV）](/Users/congming/github/goldenshare/docs/sources/tushare/docs_index.csv)
- [BIYING 接口说明目录](/Users/congming/github/goldenshare/docs/sources/biying/README.md)

## 8. 文档治理

- [生产 PostgreSQL 存储空间优化治理专项 v1（既有专项与 stk_mins 原专项记录；本轮新工作不再追加）](/Users/congming/github/goldenshare/docs/governance/prod-postgresql-storage-space-optimization-program-v1.md)
- [生产 PostgreSQL 存储治理 v2（一期12项已结案；Track A及独立TODO不自动结案）](/Users/congming/github/goldenshare/docs/governance/prod-postgresql-storage-space-optimization-program-v2.md)
- [生产 PostgreSQL raw 直出一期 LLD（12项生产切换及自然M3b均已结案，历史证据截至2026-08-31）](/Users/congming/github/goldenshare/docs/governance/prod-postgresql-raw-direct-serving-phase-one-lld-v1.md)
- [文档治理入口与合并记录（当前入口、待办边界、历史去向）](/Users/congming/github/goldenshare/docs/governance/docs-information-architecture-v1.md)
- [文档维护基线 v1](/Users/congming/github/goldenshare/docs/governance/docs-maintenance-baseline-v1.md)
- [工程风险登记簿](/Users/congming/github/goldenshare/docs/governance/engineering-risk-register.md)

## 9. 产品原始材料

- [Goldenshare 新闻筛选与播报产品说明 v1](/Users/congming/github/goldenshare/docs/product/goldenshare-news-screening-and-digest-product-guide-v1.md)
- [股票和指数详情页量化结构需求方案 v1（页面本机验收记录与后续数据接入入口）](/Users/congming/github/goldenshare/wealth/docs/system/detail-chart-quantitative-structure-requirements-v1.md)
- [财势乾坤顶底识别产品文档 v1（唯一正式r4、仅本地；P5整体验收通过）](/Users/congming/github/goldenshare/docs/product/wealth-top-bottom-recognition-product-v1.md)
- [财势乾坤顶底识别技术方案 v1（当前实现、合同与交付依据；P5已验收收尾）](/Users/congming/github/goldenshare/wealth/docs/pages/index-detail/index-detail-top-bottom-recognition-technical-design-v1.md)
- [财势乾坤顶底识别LLD v1（当前规则、编码、测试及交付对账；P5已验收收尾）](/Users/congming/github/goldenshare/wealth/docs/pages/index-detail/index-detail-top-bottom-recognition-low-level-design-v1.md)
- [定量结构方法研究（r4.1 本地验收通过）](/Users/congming/github/goldenshare/docs/product/quantitative-structure-method-research.md)
- [财势乾坤r4指数扩展方案 v1（九指数五周期，本机DG取数及验收已收尾）](/Users/congming/github/goldenshare/docs/product/wealth-top-bottom-recognition-index-expansion-plan-v1.md)
- [财势乾坤r4指数扩展LLD v1（DG实测与页面验收收尾，见§18）](/Users/congming/github/goldenshare/wealth/docs/pages/index-detail/index-detail-top-bottom-recognition-index-expansion-low-level-design-v1.md)
- [DG 主要指数量化结构 Gold 数据集接入方案 v1（结果字段、同日触发和历史初始化）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-major-index-quantitative-structure-onboarding-plan-v1.md)
- [DG 主要指数量化结构 Gold 数据集详细设计 v1（开发及隔离验收已完成，正式历史初始化待执行）](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-major-index-quantitative-structure-onboarding-low-level-design-v1.md)
- [财势乾坤顶底识别P4耗时优化专项方案 v1（P4已收尾；性能优化4—7批保留TODO）](/Users/congming/github/goldenshare/docs/product/wealth-top-bottom-recognition-p4-performance-optimization-plan-v1.md)
- [顶底识别P5代码/测试逐文件审计清单（103文件，第二步执行结果已登记）](/Users/congming/github/goldenshare/wealth/docs/pages/index-detail/index-detail-top-bottom-recognition-p5-code-audit-v1.csv)
- [顶底识别P5报告逐文件审计清单（3503原文件及221收敛目标，第二步执行结果已登记）](/Users/congming/github/goldenshare/wealth/docs/pages/index-detail/index-detail-top-bottom-recognition-p5-reports-audit-v1.csv)
- [顶底识别P5测试用例审计与清理记录（14组已处理；第三步3193/332，含证据复用）](/Users/congming/github/goldenshare/wealth/docs/pages/index-detail/index-detail-top-bottom-recognition-p5-test-case-audit-v1.md)
- [顶底识别P5测试用例逐文件检查清单（63项，第三步3193/332的逐项验证及复用）](/Users/congming/github/goldenshare/wealth/docs/pages/index-detail/index-detail-top-bottom-recognition-p5-test-case-audit-v1.csv)
- [修订后r4与历史r2、r4识别结果对比方案 v1（独立专项、922根、保护现有代码；设计已编写，未开发或执行）](/Users/congming/github/goldenshare/docs/product/wealth-r4-historical-comparison-plan-v1.md)
- [r4历史识别对比专项LLD v1（固定版本进程、通信、合计内存、失败回收及测试设计；未开发或执行）](/Users/congming/github/goldenshare/docs/product/wealth-r4-historical-comparison-low-level-design-v1.md)
- [徐小明r2历史算法与实现总结 v0.5（历史核心规则登记；非当前源码说明）](/Users/congming/github/goldenshare/docs/product/xxm-direction-algorithm-plan-v0.5.md)
- [徐小明r2历史实现说明 v0.5（设计开发记录；非当前运行代码说明）](/Users/congming/github/goldenshare/wealth/docs/pages/index-detail/index-detail-xxm-implementation-and-low-level-design-v0.5.md)
- [徐小明r4历史研究方案 v0.1（B1/B2/v2及922根对照；非正式产品入口）](/Users/congming/github/goldenshare/docs/product/xxm-r4-implementation-plan-v0.1.md)
- [徐小明r4历史研究LLD v0.1（独立计算及当时验收；非正式产品实施入口）](/Users/congming/github/goldenshare/wealth/docs/pages/index-detail/index-detail-xxm-r4-low-level-design-v0.1.md)
- [徐小明v0.6历史研究和日线工具记录（完整两位/旧执行链已清退；独立算术与波段能力保留）](/Users/congming/github/goldenshare/docs/product/xxm-next-implementation-plan-v0.6.md)
- [徐小明v0.6历史实现与清退记录（旧r3删除说明；完整两位/旧执行链已清退）](/Users/congming/github/goldenshare/wealth/docs/pages/index-detail/index-detail-xxm-next-implementation-low-level-design-v0.6.md)
- [徐小明研究、算法与实施文档 v0.6（r4.1 当前交接与历史分类时间线）](/Users/congming/github/goldenshare/docs/product/xxm-research-and-implementation-v0.6.md)
- [徐小明研究冻结与接续（2026-10-24历史冻结/归档与交接；非当前开工门禁）](/Users/congming/github/goldenshare/docs/product/xxm-research-handoff-20261024.md)
- [徐小明研究交接（2026-10-19历史时点；非恢复旧运行器指令）](/Users/congming/github/goldenshare/docs/product/xxm-research-handoff-20261019.md)
- [徐小明方向识别研究算法方案 V0.1（r2历史方案、决策及执行记录；非当前运行入口）](/Users/congming/github/goldenshare/docs/product/xxm-direction-algorithm-plan-v0.1.md)
- [上证关键高低点条件预测方案 V0.1（§36为已实施r4配套摘要；§1—35为历史）](/Users/congming/github/goldenshare/wealth/docs/pages/index-detail/index-detail-xxm-key-point-forecast-implementation-plan-v0.1.md)
- [徐小明MACD钝化、结构与历史撤销研究（原始历史研究及证据限制；非当前规则）](/Users/congming/github/goldenshare/docs/product/xxm-macd-structure-research-v1.md)
- [财势乾坤数据中心与上市公司公告产品方案 v1（产品规则与Figma R1已确认；查询API完成、页面待开发）](/Users/congming/github/goldenshare/docs/product/wealth-data-center-announcements-product-plan-v1.md)
- [财势乾坤数据中心与公告技术方案 v1（Figma/产品对照，DC2查询后端完成、页面待开发）](/Users/congming/github/goldenshare/wealth/docs/pages/data-center/data-center-announcements-implementation-design-v1.md)
- [财势乾坤数据中心与公告 LLD v1（查询、后台下载、精确恢复与编码门禁）](/Users/congming/github/goldenshare/wealth/docs/pages/data-center/data-center-announcements-low-level-design-v1.md)
- [三指数次日上涨概率回测小方案 v1](/Users/congming/github/goldenshare/docs/product/index-next-day-probability-backtest-plan-v1.md)
- [缠论教学：沪深300结构与逐日确认案例 v1](/Users/congming/github/goldenshare/docs/product/chan-theory-csi300-teaching-guide-v1.md)
- [缠论买点预判与买卖区间盈利验证方案 v1（分钟基准已完成，单变量A对照见第14节；账户回测未执行）](/Users/congming/github/goldenshare/docs/product/chan-signal-prediction-and-profit-experiment-plan-v1.md)
- [单股缠论五年回测方案 v1（蔚蓝锂芯30分钟前复权策略回测已完成；按股数分批买卖）](/Users/congming/github/goldenshare/docs/product/stock-chan-share-position-backtest-plan-v1.md)
- [指数及缠论旧实验归档（历史结论、教学案例与四组压缩证据）](/Users/congming/github/goldenshare/reports/index_market_history_20260913/README.md)
- [指数窗口个股缠论研究 v1（历史；首批回放及提速完成，已暂停扩批并转向独立单股回测）](/Users/congming/github/goldenshare/docs/product/stock-chan-index-window-research-plan-v1.md)
- [东财行业财务分析归档说明（已承接 v1；非实时报告）](/Users/congming/github/goldenshare/docs/product/dc-industry-financial-analysis-report-plan-v2.md)
- [2026年前三季度A股行业景气度、全年预测与投资价值研究方案 v1（三项方法及九张象限图设计已确认；正式计算及报告已完成，局限见正文）](/Users/congming/github/goldenshare/docs/product/a-share-industry-prosperity-2026q3-research-plan-v1.md)
- [2026年前三季度A股行业研究详细计算口径与执行设计 v1（公式/权重、象限图、正式计算结果与分层验收）](/Users/congming/github/goldenshare/docs/product/a-share-industry-prosperity-2026q3-calculation-methodology-v1.md)
- [行业研究方案一致性审计（2026-11-01；确认状态、样本覆盖、ROE、基准诊断及敏感性规则核对；未试算）](/Users/congming/github/goldenshare/reports/a_share_industry_prosperity_2026q3_plan_consistency_review_20261101/README.md)
- [行业研究象限图设计核对记录（2026-11-01；6张主图、3张专项图及三项方法确认；未试算）](/Users/congming/github/goldenshare/reports/a_share_industry_prosperity_2026q3_quadrant_design_20261101/README.md)
- [研究方法修订核对记录（2026-11-01；审计问题逐项对应、原文归档与待review参数）](/Users/congming/github/goldenshare/reports/a_share_industry_prosperity_2026q3_method_review_20261101/README.md)
- [2026年前三季度A股行业研究Prod覆盖审计（2026-10-31；历史财报、扣非、估值及行业缺口；未修改数据）](/Users/congming/github/goldenshare/reports/a_share_industry_prosperity_2026q3_coverage_20261031/README.md)
- [财务指标重同步后的覆盖审计（2026-11-01；2024历史已补、最新公告缺口与保留项目需求）](/Users/congming/github/goldenshare/reports/a_share_industry_prosperity_2026q3_coverage_20261101/README.md)
- [财务指标再次补充后的复核（2026-11-01 13:16；主要缺口已补，剩余5个待更新/源空，暂无新增重点补数项）](/Users/congming/github/goldenshare/reports/a_share_industry_prosperity_2026q3_coverage_20261101_recheck/README.md)
- [申万行业财务景气报告（正式版已归档）](/Users/congming/github/goldenshare/docs/product/sw2021-industry-financial-analysis-report-plan-v1.md)
- [申万行业周期拐点雷达（已归档原型，非预测验收）](/Users/congming/github/goldenshare/docs/product/sw2021-industry-turning-point-radar-plan-v1.md)
- [行情图表页接口需求说明](/Users/congming/github/goldenshare/docs/product/行情图表页接口需求说明_基于当前数据基座.md)
- [财势乾坤交易系统需求说明（PDF）](/Users/congming/github/goldenshare/docs/product/财势乾坤交易系统需求说明.pdf)
