# wealth 文档索引

`wealth/docs` 是财势乾坤行情系统前端工程的本地文档基线。

外部 Drive 文档已经按类别归档到 `reference/`。实际编码必须优先读取本目录中的本地资料，避免依赖聊天记录或远程文档记忆。

## 目录分层

```text
docs/
  reference/              # Drive 原始资料本地拷贝与索引
  system/                 # 系统级：工程、设计、组件、开发原则
  templates/              # 模块开发模板（需求/实施/门禁）
  pages/                  # 页面级：页面需求、API contract、实现提示词
    login/
    market-overview/
    trading-assistant/
    wealth-exploration/
    stock-detail/
    index-detail/
    watchlist/
```

## 文档优先级

发生冲突时，按以下顺序处理：

1. 用户最新明确指令。
2. 当前实际页面的 DOM、CSS、共享组件与已验证交互行为。
3. `system/` 下的当前系统基线。
4. `pages/` 下的页面设计、模块三件套和编码门禁。
5. `reference/` 中的 Drive 原始资料。

第 2 项是当前视觉事实源。`reference/` 只保留历史设计意图、原型与评审记录，不能覆盖已落地页面的真实尺寸、布局、组件结构、交互、数据模型或 API 契约。

## Drive 原始资料

- [Drive 原始资料索引](./reference/README.md)
- [市场总览 V4 Showcase 原型（历史视觉参考）](./reference/showcase/market-overview-v4.html)
- [市场总览 V1.1 Showcase 原型（历史视觉参考）](./reference/showcase/market-overview-v1.1.html)
- [Design Token 原始文档 v0.2.7（历史参考）](./reference/design/03-design-tokens-v0.2.7.md)
- [组件规范原始文档 v0.7（历史参考）](./reference/design/04-component-guidelines-v0.7.md)
- [市场总览 API 草案 v0.5（历史参考，不作为实现契约）](./reference/api/market-overview-api-v0.5.md)
- [P0 数据字典 v0.5（历史参考，不作为实现契约）](./reference/api/p0-data-dictionary-v0.5.md)
- [Codex 实现提示词原始文档](./reference/codex/market-overview-codex-prompt-v1.md)
- [Review v2 原始文档](./reference/review/market-overview-html-review-v2.md)

`reference/` 保存从 Drive 拷贝到本地的原始资料，包括历史版本、review、Logo、HTML Showcase、设计文档、API 与数据字典。它用于防止后续开发只依赖聊天记录或远程 Drive 记忆。

注意：`reference/api/**`、旧 Codex prompt、旧产品稿中的 API 路径和字段结构是历史输入材料，不再作为当前工程实现契约。当前 API、数据模型、字段映射、测试门禁以 `system/` 与 `pages/` 下的当前基线和模块三件套为准。

编码前应先读取当前页面实现和系统基线，再按需使用 `reference/` 中的 Showcase、Design Token、组件规范和 review 变更单补足视觉/产品背景。`reference/api/**` 不得直接作为实现依据。

当前页面事实源：

1. 全局 token 与基础工具样式：`../src/styles/design-tokens.css`、`../src/styles/global.css`。
2. 共享顶部栏：`../src/shared/ui/top-market-bar/`。
3. 市场总览：`../src/pages/market-overview/` 与 `../src/features/market-overview/`。
4. 股票详情：`../src/pages/stock-detail/` 与 `../src/features/stock-detail/`。
5. 指数详情：`pages/index-detail/`；M1～M5-B/P10 已完成后端、共享图表、Loaded/状态页、趋势通道、本地七频正式 Gold canonical bars + Gold technical、Mock 清零与生产分钟路由 404 的环境隔离；九转 M6-D 与日线数据/性能最终生产验收已于 2026-08-22 收口，生产版本为 `57ece8a3`。
6. 当前正式视觉与组件规则：[设计系统基线](./system/design-system-baseline.md)、[组件规范基线](./system/component-guidelines-baseline.md)。
7. API/数据字典：以 `pages/market-overview/` 下各模块当前版本三件套和 `api-contract-baseline.md` 为准；板块速览当前规划版本为 v2，其 v1 只解释切换前代码；`reference/api/*` 仅保留历史参考。

## 系统级文档

- [系统定位基线](./system/wealth-system-baseline.md)
- [工程架构规范](./system/engineering-architecture.md)
- [模块级渐进替换开发规范 v1](./system/module-incremental-delivery-spec-v1.md)
- [模块交付通用清单 v1](./system/module-delivery-checklist-v1.md)
- [财势乾坤行情系统 Design System v1](./system/design-system-baseline.md)
- [财势乾坤行情系统组件规范 v1](./system/component-guidelines-baseline.md)
- [股票和指数详情页副图显示与隐藏方案 v1（主图下拉删除与 MA 显隐已验收，需求关闭）](./system/detail-chart-indicator-panel-visibility-implementation-design-v1.md)
- [股票和指数详情页副图显示与隐藏 LLD v1（含开发验证、管理员验收与结案记录）](./system/detail-chart-indicator-panel-visibility-low-level-design-v1.md)
- [股票和指数详情页量化结构需求方案 v1（本机页面验收通过）](./system/detail-chart-quantitative-structure-requirements-v1.md)
- [股票和指数详情页单阳测顶、单阴测底方案 v1（本轮已收尾）](./system/detail-chart-single-candle-price-target-implementation-design-v1.md)
- [股票和指数详情页单阳测顶、单阴测底 LLD v1（含实页验收与试用记录）](./system/detail-chart-single-candle-price-target-low-level-design-v1.md)
- [异常码注册表（统一管理）](./system/exception-code-registry.md)
- [策略配置中心 v1（统一策略读取）](./system/strategy-config-center-v1.md)
- [策略配置中心 M1 编码门禁 v1](./system/strategy-config-center-m1-coding-gate-v1.md)
- [策略配置中心一页式接入手册 v1](./system/strategy-config-consumer-guide-v1.md)
- [股票与主要指数详情页九转接入总方案 v1（M0-M6 已完成）](./system/detail-page-nine-turn-integration-implementation-design-v1.md)
- [股票与主要指数详情页九转接入低层设计 v1（M0-M6 已完成）](./system/detail-page-nine-turn-integration-low-level-design-v1.md)
- [股票详情九转纵向切片 M2 编码门禁与实施对账 v1（已通过）](./system/detail-page-nine-turn-m2-coding-gate-v1.md)
- [股票日线九转 M3 serving 发布门禁 v1（M3-A/M3-B/M3-C 已完成）](./system/detail-page-nine-turn-m3-serving-publication-gate-v1.md)

## 页面级文档

- [数据中心与上市公司公告产品方案 v1（产品/Figma R1已确认）](../../docs/product/wealth-data-center-announcements-product-plan-v1.md)
- [数据中心与上市公司公告技术方案 v1（Q1已提交；Q2直接查询/搜索及源码清退完成；正式迁移待后续阶段）](./pages/data-center/data-center-announcements-implementation-design-v1.md)
- [数据中心与上市公司公告 LLD v1（Q1已提交，Q2完成与验收见§24，Q3—Q4待实施）](./pages/data-center/data-center-announcements-low-level-design-v1.md)
- [财势天下登录页视觉改版与鉴权接入技术方案 v1（开发完成，待用户部署验收）](./pages/login/login-page-auth-design-v1.md)
- [财势天下登录页视觉改版低层设计 v1（修订 v1.2，含登录校验脱敏与开发对账）](./pages/login/login-page-auth-low-level-design-v1.md)
- [财势乾坤交易助手标杆需求 v1（v1.51；机器人配置失败即结束，下次重新保存）](./pages/trading-assistant/trading-assistant-benchmark-requirement-v1.md)
- [财势乾坤交易助手技术实施方案 v1（修订 138；M7 本地开发与隔离验收完成，真实飞书及部署待授权）](./pages/trading-assistant/trading-assistant-implementation-design-v1.md)
- [财势乾坤板块分析产品交互基线文档 v1](./pages/wealth-exploration/sector-analysis-product-interaction-baseline-v1.md)
- [财势探查｜板块分析技术实施方案 v1（五方法已完成；每日洞察 M22 代码完成，待远程验收）](./pages/wealth-exploration/sector-analysis-implementation-design-v1.md)
- [财势探查｜板块分析低层设计 v1（每日洞察 M22 代码完成，待远程验收）](./pages/wealth-exploration/sector-analysis-low-level-design-v1.md)
- [财势探查｜ETF 动态需求与交互基线 v1（桌面整体验收通过）](./pages/wealth-exploration/etf-activity-benchmark-requirement-v1.md)
- [财势探查｜ETF 动态技术实施方案 v1（第 3 阶段已验收收尾）](./pages/wealth-exploration/etf-activity-implementation-design-v1.md)
- [财势探查｜ETF 动态低层设计 v1（第 3 阶段验收见 §12）](./pages/wealth-exploration/etf-activity-low-level-design-v1.md)
- [财势探查｜主要ETF（国家队）监测技术实施方案 v1（第 3 阶段已验收收尾）](./pages/wealth-exploration/major-etf-monitor-implementation-design-v1.md)
- [财势探查｜主要ETF（国家队）监测低层设计 v1（第 3 阶段验收见 §9）](./pages/wealth-exploration/major-etf-monitor-low-level-design-v1.md)
- ETF 动态 · 最近一年单日复盘与盘后 16 只 ETF 分钟异动联动（阶段三验收通过，已收尾） · [单日复盘方案 §12](./pages/wealth-exploration/major-etf-monitor-net-subscription-product-plan-v1.md#etf-day-review-plan) · [复盘验收 §19.8](./pages/wealth-exploration/major-etf-monitor-net-subscription-low-level-design-v1.md#etf-review-acceptance) · [分钟设计 §8](./pages/wealth-exploration/major-etf-minute-volume-product-design-v1.md#etf-minute-review-plan) · [分钟验收 §14.6](./pages/wealth-exploration/major-etf-minute-volume-low-level-design-v1.md#etf-minute-review-acceptance)
- [财势探查｜成本估算待更新与历史缺失 §11.1](./pages/wealth-exploration/major-etf-monitor-net-subscription-product-plan-v1.md#etf-cost-status-plan) · [验收通过，已收尾，见 LLD §18.9](./pages/wealth-exploration/major-etf-monitor-net-subscription-low-level-design-v1.md#etf-cost-status-acceptance)
- [财势探查｜主要ETF成交额异动监测产品设计 v1（交互已确认）](./pages/wealth-exploration/major-etf-minute-volume-product-design-v1.md)
- [财势探查｜主要ETF成交额异动监测低层设计 v1（已接入本机 ETF 动态页）](./pages/wealth-exploration/major-etf-minute-volume-low-level-design-v1.md)
- 财势探查｜主要 ETF 申赎明细合计、热力图、连续申赎与强度排行 · [方案 §13](./pages/wealth-exploration/major-etf-monitor-net-subscription-product-plan-v1.md#etf-flow-analysis-plan) · [LLD §20](./pages/wealth-exploration/major-etf-monitor-net-subscription-low-level-design-v1.md#etf-flow-analysis-lld) · [双栏版已验收，见 §20.7](./pages/wealth-exploration/major-etf-monitor-net-subscription-low-level-design-v1.md#etf-flow-layout-acceptance)
- [财势探查｜主要ETF（国家队）净申赎监测方案 v1（四档区间见 §7，桌面时间滑块见 §8，组合、单只 ETF 与指数汇总见 §9）](./pages/wealth-exploration/major-etf-monitor-net-subscription-product-plan-v1.md) · [指数历史趋势、资金集中程度与选定区间排行见 §10](./pages/wealth-exploration/major-etf-monitor-net-subscription-product-plan-v1.md#etf-index-windows-plan) · [放量成本估算已验收，见 §11](./pages/wealth-exploration/major-etf-monitor-net-subscription-product-plan-v1.md#etf-cost-plan)
- [财势探查｜主要ETF（国家队）净申赎监测 LLD v1（自动筛查见 §13，四档区间见 §14，桌面时间滑块见 §15）](./pages/wealth-exploration/major-etf-monitor-net-subscription-low-level-design-v1.md) · [组合、单只 ETF 与指数汇总已验收，见 §16.6](./pages/wealth-exploration/major-etf-monitor-net-subscription-low-level-design-v1.md#etf-detail-acceptance) · [指数历史趋势、资金集中程度与选定区间排行本机验证见 §17.5](./pages/wealth-exploration/major-etf-monitor-net-subscription-low-level-design-v1.md#etf-index-windows-check) · [放量成本估算已验收，见 §18.6](./pages/wealth-exploration/major-etf-monitor-net-subscription-low-level-design-v1.md#etf-cost-acceptance)
- [沪深两融概览与走势开发方案 v1（本地交付已验收）](./pages/wealth-exploration/market-margin-implementation-design-v1.md)
- [沪深两融概览与走势 LLD v1（历史补录及收尾验收见 §9–10）](./pages/wealth-exploration/market-margin-low-level-design-v1.md)
- [财势探查｜每周复盘首期需求 v1（本机 DG 桌面版已验收，需求关闭）](./pages/wealth-exploration/weekly-review-benchmark-requirement-v1.md)
- [财势探查｜每周复盘首期技术实施方案 v1（已实施）](./pages/wealth-exploration/weekly-review-implementation-design-v1.md)
- [财势探查｜每周复盘首期 LLD v1（含验收与收尾记录）](./pages/wealth-exploration/weekly-review-low-level-design-v1.md#phase-one-closeout)
- [财势探查｜每周复盘首期验收用例 v1（已验收）](./pages/wealth-exploration/weekly-review-acceptance-cases-v1.md)
- [财势探查｜板块雷达产品设计方案 v1（首版研究稿）](./pages/wealth-exploration/sector-radar-product-design-v1.md)
- [财势探查｜板块雷达数据覆盖审计 v1](./pages/wealth-exploration/sector-radar-data-coverage-audit-v1.md)
- [市场总览页面基线](./pages/market-overview/market-overview-baseline.md)
- [市场总览板块两融榜产品方案 v1（页面验收通过）](./pages/market-overview/sector-margin-product-plan-v1.md)
- [市场总览板块两融榜交互基准 v1](./pages/market-overview/sector-margin-benchmark-requirement-v1.md)
- [市场总览板块两融榜技术方案 v1](./pages/market-overview/sector-margin-implementation-design-v1.md)
- [市场总览板块两融榜 LLD v1（含四榜对账和验收结论）](./pages/market-overview/sector-margin-low-level-design-v1.md)
- [市场总览 API 契约基线](./pages/market-overview/api-contract-baseline.md)
- [市场总览 API 与数据模型设计 v1](./pages/market-overview/market-overview-api-model-design-v1.md)
- [今日市场客观总结标杆需求 v1](./pages/market-overview/market-summary-benchmark-requirement-v1.md)
- [今日市场客观总结技术实施方案 v1](./pages/market-overview/market-summary-implementation-design-v1.md)
- [今日市场客观总结 M2 编码前门禁 v1](./pages/market-overview/market-summary-m2-coding-gate-v1.md)
- [榜单标杆需求（前后端贯通）v1](./pages/market-overview/leaderboard-benchmark-requirement-v1.md)
- [榜单标杆技术实施方案 v1（仅方案）](./pages/market-overview/leaderboard-implementation-design-v1.md)
- [榜单 M2 编码前门禁 v1](./pages/market-overview/leaderboard-m2-coding-gate-v1.md)
- [主要指数标杆需求 v1](./pages/market-overview/major-indices-benchmark-requirement-v1.md)
- [主要指数技术实施方案 v1（五分钟缩略图本机版已验收）](./pages/market-overview/major-indices-implementation-design-v1.md#14-首页主要指数五分钟分时缩略图2026-12-07)
- [主要指数五分钟分时缩略图低层设计与验收记录](./pages/market-overview/major-indices-intraday-low-level-design-v1.md#6-页面验收与结案)
- [主要指数 M2 编码前门禁 v1](./pages/market-overview/major-indices-m2-coding-gate-v1.md)
- [涨跌分布标杆需求 v1](./pages/market-overview/breadth-benchmark-requirement-v1.md)
- [涨跌分布技术实施方案 v1（仅方案）](./pages/market-overview/breadth-implementation-design-v1.md)
- [涨跌分布 M2 编码前门禁 v1](./pages/market-overview/breadth-m2-coding-gate-v1.md)
- [市场风格标杆需求 v1](./pages/market-overview/market-style-benchmark-requirement-v1.md)
- [市场风格技术实施方案 v1（仅方案）](./pages/market-overview/market-style-implementation-design-v1.md)
- [市场风格 M2 编码前门禁 v1](./pages/market-overview/market-style-m2-coding-gate-v1.md)
- [成交额总览标杆需求 v1](./pages/market-overview/turnover-benchmark-requirement-v1.md)
- [成交额总览技术实施方案 v1（仅方案）](./pages/market-overview/turnover-implementation-design-v1.md)
- [成交额总览分钟线快照长期方案 v1（HTML）](./pages/market-overview/turnover-minute-snapshot-plan-v1.html)
- [成交额总览分钟线快照 M2 编码前门禁 v1](./pages/market-overview/turnover-minute-snapshot-m2-coding-gate-v1.md)
- [成交额总览 M2 编码前门禁 v1](./pages/market-overview/turnover-m2-coding-gate-v1.md)
- [大盘资金流向标杆需求 v1](./pages/market-overview/money-flow-benchmark-requirement-v1.md)
- [大盘资金流向技术实施方案 v1（仅方案）](./pages/market-overview/money-flow-implementation-design-v1.md)
- [大盘资金流向 M2 编码前门禁 v1](./pages/market-overview/money-flow-m2-coding-gate-v1.md)
- [板块速览标杆需求 v2（盘后三级行业、概念热度与地域排行）](./pages/market-overview/sector-overview-benchmark-requirement-v2.md)
- [板块速览技术实施方案 v2（仅方案）](./pages/market-overview/sector-overview-implementation-design-v2.md)
- [板块速览 M2 编码前门禁 v2](./pages/market-overview/sector-overview-m2-coding-gate-v2.md)
- [板块速览低层设计 v2（代码审计与编码级落点）](./pages/market-overview/sector-overview-low-level-design-v2.md)
- [新闻速览、新闻通讯与阅读器技术实施方案 v3（图片增强 M2 本地实现完成，浏览器验收与部署待办）](./pages/market-overview/market-news-implementation-design-v1.md)
- [新闻弹窗阅读器视觉与安全基线 v3（图片增强 M2 本地实现完成，浏览器验收与部署待办）](./pages/market-overview/market-news-reader-implementation-design-v1.md)
- [新闻速览、新闻通讯与阅读器低层设计 v3（N20-N23 本地实现完成，浏览器验收与部署待办）](./pages/market-overview/market-news-reader-low-level-design-v1.md)
- [首页股票搜索技术实施方案 v1（已部署并通过用户验收，2026-09-02 结案）](./pages/market-overview/homepage-stock-search-implementation-design-v1.md)
- [首页股票搜索低层设计 v1（已部署并通过用户验收，2026-09-02 结案）](./pages/market-overview/homepage-stock-search-low-level-design-v1.md)
- [我的自选分组能力产品需求文档 v2（修订 v2.9；已部署，用户初步验证符合预期）](./pages/watchlist/watchlist-grouping-product-requirement-v2.md)
- [我的自选分组能力交互设计 v2（修订 v2.8；用户初步验证符合预期，最终交互验收由用户负责）](./pages/watchlist/watchlist-grouping-interaction-design-v2.md)
- [我的自选分组能力技术实施方案 v2（修订 v2.8；已部署，部署后只读核验正常）](./pages/watchlist/watchlist-grouping-implementation-design-v2.md)
- [我的自选分组能力低层设计 v2（修订 v2.7，第 25 节记录部署后只读核验与初步验证反馈）](./pages/watchlist/watchlist-grouping-low-level-design-v2.md)
- [我的自选产品与交互基准 v1（当前单列表及历史验收基线；分组目标见 v2）](./pages/watchlist/watchlist-benchmark-requirement-v1.md)
- [我的自选技术实施方案 v1（开发自测完成；未部署、未正式验收）](./pages/watchlist/watchlist-implementation-design-v1.md)
- [我的自选低层设计 v1（含开发对账与测试证据；未部署、未正式验收）](./pages/watchlist/watchlist-low-level-design-v1.md)
- [市场总览 Codex 实现提示词基线](./pages/market-overview/implementation-prompt-baseline.md)
- [市场总览 homepage 代码架构设计](./pages/market-overview/implementation-architecture-v1.md)
- [市场总览原生 Figma 设计稿还原计划 v1（历史准备稿，不得继续执行）](./pages/market-overview/market-overview-figma-reconstruction-plan-v1.md)
- [市场总览 Figma 像素级还原审计 v1](./pages/market-overview/market-overview-figma-pixel-audit-v1.md)
- [市场总览 Figma 像素级还原执行计划 v2（执行中，M0-M6 已完成，M7 验收持续进行）](./pages/market-overview/market-overview-figma-pixel-reconstruction-plan-v2.md)
- [市场总览 Figma 像素级验收账本 v1](./pages/market-overview/market-overview-figma-pixel-verification-ledger-v1.md)
- [市场总览 Figma 像素级执行运行手册 v1](./pages/market-overview/market-overview-figma-pixel-execution-runbook-v1.md)
- [股票详情页标杆需求 v1](./pages/stock-detail/stock-detail-benchmark-requirement-v1.md)
- [股票详情页技术实施方案 v1](./pages/stock-detail/stock-detail-implementation-design-v1.md)
- [股票详情页数据字段来源表（HTML）](./pages/stock-detail/stock-detail-field-source-audit-v1.html)
- [股票详情首屏与本地 DG 取数迁移方案 v1（待评审）](./pages/stock-detail/stock-detail-first-screen-and-local-dg-read-plan-v1.md)
- [股票详情首屏与本地 DG 取数迁移 LLD v1（待评审）](./pages/stock-detail/stock-detail-first-screen-and-local-dg-read-low-level-design-v1.md)
- [股票详情页 M2 编码前门禁 v1](./pages/stock-detail/stock-detail-m2-coding-gate-v1.md)
- 股票详情单日个股资金统计 · [实施方案](./pages/stock-detail/stock-detail-money-flow-plan-v1.md) · [详细设计与验收](./pages/stock-detail/stock-detail-money-flow-low-level-design-v1.md)
- [股票详情分钟线与分钟技术指标 API 标杆需求 v1](./pages/stock-detail/stock-detail-minutes-api-benchmark-requirement-v1.md)
- [股票详情分钟线与分钟技术指标 API 技术实施方案 v1](./pages/stock-detail/stock-detail-minutes-api-implementation-design-v1.md)
- [股票详情分钟线与分钟技术指标 API LLD v1](./pages/stock-detail/stock-detail-minutes-api-low-level-design-v1.md)
- [股票详情分钟线与分钟技术指标 API M2 编码前门禁 v1](./pages/stock-detail/stock-detail-minutes-api-m2-coding-gate-v1.md)
- [股票详情页 Figma 像素级还原执行计划 v1（M0-M7 已完成）](./pages/stock-detail/stock-detail-figma-pixel-reconstruction-plan-v1.md)
- [股票详情页 Figma 像素级验收台账 v1](./pages/stock-detail/stock-detail-figma-pixel-verification-ledger-v1.md)
- [指数详情页标杆需求 v1（开发与生产验收完成）](./pages/index-detail/index-detail-benchmark-requirement-v1.md)
- [指数详情页技术实施方案 v1（原版本已验收；成分缺行情修订 11 月 4 日用户验收通过）](./pages/index-detail/index-detail-implementation-design-v1.md)
- [指数详情页低层设计（LLD）v1（原版本已验收；成分缺行情修订见 §25，11 月 4 日用户验收通过）](./pages/index-detail/index-detail-low-level-design-v1.md)
- [指数详情页正式 API / DTO 合同 v1（1.3.2 成分缺行情状态修订用户验收通过）](./pages/index-detail/index-detail-api-contract-v1.md)
- [上证指数当日分时图实现方案 v1](./pages/index-detail/index-detail-time-share-implementation-design-v1.md) · [低层设计与编码门禁 v1](./pages/index-detail/index-detail-time-share-low-level-design-v1.md)（已部署，分时入口关闭，开市联调待验。消费 Prod 实时分钟，独立于本地分钟 K 线）
- [指数详情页普通请求与核验请求拆分 LLD v1（开发设计）](./pages/index-detail/index-detail-debug-separation-low-level-design-v1.md)
- [上证指数详情页日线接入方案 v1（四组指标、500根分页和图层日期对齐，待评审）](./pages/index-detail/index-detail-daily-kline-integration-implementation-design-v1.md)
- [指数详情页周线、月线实施方案 v1（阶段三本机真实页面验收通过）](./pages/index-detail/index-detail-weekly-monthly-implementation-design-v1.md)
- [指数详情页周线、月线 LLD v1（接口与真实页面验收）](./pages/index-detail/index-detail-weekly-monthly-low-level-design-v1.md)
- [指数详情本地分钟 API / DTO 合同 v1（P10 1.1.0 已冻结，Gold-only）](./pages/index-detail/index-detail-minutes-api-contract-v1.md)
- [财势乾坤顶底识别产品文档 v1（唯一正式r4、仅本地；P5整体验收通过）](../../docs/product/wealth-top-bottom-recognition-product-v1.md)
- [财势乾坤顶底识别技术方案 v1（当前实现、合同与交付依据；P5已验收收尾）](./pages/index-detail/index-detail-top-bottom-recognition-technical-design-v1.md)
- [财势乾坤顶底识别LLD v1（当前规则、编码、测试及交付对账；P5已验收收尾）](./pages/index-detail/index-detail-top-bottom-recognition-low-level-design-v1.md)
- [定量结构方法研究（r4.1，基于 r4，待实施）](../../docs/product/quantitative-structure-method-research.md)
- [财势乾坤r4指数扩展方案 v1（九指数五周期，本机DG取数及验收已收尾）](../../docs/product/wealth-top-bottom-recognition-index-expansion-plan-v1.md)
- [财势乾坤r4指数扩展LLD v1（DG实测与页面验收收尾，见§18）](./pages/index-detail/index-detail-top-bottom-recognition-index-expansion-low-level-design-v1.md)
- [财势乾坤顶底识别P4耗时优化专项方案 v1（P4已收尾；性能优化4—7批保留TODO）](../../docs/product/wealth-top-bottom-recognition-p4-performance-optimization-plan-v1.md)
- [顶底识别P5代码/测试逐文件审计清单（103文件，第二步执行结果已登记）](./pages/index-detail/index-detail-top-bottom-recognition-p5-code-audit-v1.csv)
- [顶底识别P5报告逐文件审计清单（3503原文件及221收敛目标，第二步执行结果已登记）](./pages/index-detail/index-detail-top-bottom-recognition-p5-reports-audit-v1.csv)
- [顶底识别P5测试用例审计与清理记录（14组已处理；第三步3193/332，含证据复用）](./pages/index-detail/index-detail-top-bottom-recognition-p5-test-case-audit-v1.md)
- [顶底识别P5测试用例逐文件检查清单（63项，第三步3193/332的逐项验证及复用）](./pages/index-detail/index-detail-top-bottom-recognition-p5-test-case-audit-v1.csv)
- [上证徐小明研究指标 V0.1 页面展示基准（历史标记视觉依据；当前页面验收见顶底识别v1的P4）](./pages/index-detail/index-detail-xxm-benchmark-requirement-v0.1.md)
- [徐小明r2历史算法与实现总结 v0.5（历史核心规则登记；非当前源码说明）](../../docs/product/xxm-direction-algorithm-plan-v0.5.md)
- [徐小明r2历史实现说明 v0.5（设计开发记录；非当前运行代码说明）](./pages/index-detail/index-detail-xxm-implementation-and-low-level-design-v0.5.md)
- [徐小明r4历史研究方案 v0.1（B1/B2/v2及922根对照；非正式产品入口）](../../docs/product/xxm-r4-implementation-plan-v0.1.md)
- [徐小明r4历史研究LLD v0.1（独立计算及当时验收；非正式产品实施入口）](./pages/index-detail/index-detail-xxm-r4-low-level-design-v0.1.md)
- [徐小明v0.6历史研究和日线工具记录（完整两位/旧执行链已清退；独立算术与波段能力保留）](../../docs/product/xxm-next-implementation-plan-v0.6.md)
- [徐小明v0.6历史实现与清退记录（旧r3删除说明；完整两位/旧执行链已清退）](./pages/index-detail/index-detail-xxm-next-implementation-low-level-design-v0.6.md)
- [徐小明研究、算法与实施文档 v0.6（历史分类时间线；当前入口为顶底识别v1）](../../docs/product/xxm-research-and-implementation-v0.6.md)
- [徐小明研究冻结与接续（2026-10-24历史冻结/归档与交接；非当前开工门禁）](../../docs/product/xxm-research-handoff-20261024.md)
- [上证徐小明研究指标 V0.1 实施方案与LLD（r2历史设计开发与执行记录；非当前运行入口）](./pages/index-detail/index-detail-xxm-implementation-and-low-level-design-v0.1.md)
- [上证关键高低点条件预测方案 V0.1（§36为已实施r4配套摘要；§1—35为历史）](./pages/index-detail/index-detail-xxm-key-point-forecast-implementation-plan-v0.1.md)
- [指数详情页 M0 生产因子审计 v1（2026-08-22 最终复验）](./pages/index-detail/index-detail-m0-production-audit-v1.md)
- [指数详情页 M2 编码前门禁 v1（全部关闭）](./pages/index-detail/index-detail-m2-coding-gate-v1.md)

## 模块开发模板

- [标杆需求模板](./templates/benchmark-requirement-template.md)
- [技术实施方案模板](./templates/implementation-design-template.md)
- [编码前门禁模板](./templates/coding-gate-template.md)

## 维护规则

1. 系统级规则写入 `system/`。
2. 单页面需求、API、验收写入 `pages/<page-key>/`。
3. 不要把系统级规则和页面级细节混在同一个文档。
4. Drive 文档更新后，必须同步更新本地基线，不允许代码实现与本地文档脱节。
5. 本目录文档只服务 `wealth` 工程，不替代仓库根 `docs/` 的数据基座与 ops 文档。
6. 新模块开发必须先按 templates 产出三件套文档（benchmark requirement / implementation design / coding gate），评审通过后才能进入编码。
