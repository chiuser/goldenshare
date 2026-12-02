# 股票分钟独立接口与通用行情旧接口清退方案

2026-12-02。管理员已授权完成四条接口的分阶段清退。代码候选、隔离验收和正式发布分别记录。配套 [LLD](technical-indicator-unused-http-retirement-low-level-design-v1.md) · [来源审计](technical-indicator-local-backend-source-audit-v1.html#other-routes)。

阶段 1 和 2 已完成代码和隔离验收。阶段 3 已完成 Prod 发布后验收，两条通用行情旧接口正式退场。本机 Web 的验收证据限于本地配置的隔离应用。[Prod 发布验收记录](technical-indicator-unused-http-retirement-low-level-design-v1.md#prod-retirement-acceptance)

## 目标与依据

股票分钟页已从 `/api/v1/wealth/market/stock-detail/minutes` 同批获取分钟行情、MACD、KDJ 和适用周期的九转。逐条核查了实际路由、两个前端、后端、工具脚本和测试，四条待清退 GET 均无仓库内业务调用。引用来自测试和历史记录。通用行情两条地址仍在本地和 Prod 注册，仓库外调用由发布前的访问日志核验。

| 阶段 | 清退范围 | 验收 |
| --- | --- | --- |
| 1 | 本地股票详情 `/api/v1/wealth/market/stock-detail/minute-indicators`、`/api/v1/wealth/market/stock-detail/minute-nine-turn` | 开启本地分钟能力时，两条旧路由均返回 404，OpenAPI 移除；合并接口仍从同一批 K 线回包，分钟周期、九转、分页和错误保持原合同；指数分钟独立指标和九转照常。 |
| 2 | 本地及 Prod 的 `/api/v1/quote/detail/page-init`、`/api/v1/quote/detail/kline` | 两环境旧地址返回 404，OpenAPI 移除。交易日历、通用相关信息以及公告继续工作。Wealth 股票和指数仍用各自的日 K 与盘口入口；股票周月线交付仍校验实际发布的数据。 |
| 3 | 正式切换及收尾 | 复查目标环境的旧路由调用证据，确认发布前适用范围。部署候选后核对版本、OpenAPI 和旧地址 404。保留现行业务合同及原有回退版本。 |

阶段 1 和 2 各自完成隔离验收和代码审计后进入下一阶段。正式日志有真实业务调用时，先核对调用方及用途，暂停对应接口发布。正式切换依各环境的既有部署流程和可执行回退版本。此次无需部署前端、重建数据、修改算子、改 DG Sensor 或调用行情接口做正式预检。
