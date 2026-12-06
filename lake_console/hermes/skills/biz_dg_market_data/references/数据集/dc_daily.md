<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 东方财富板块行情（`dc_daily`）

- 分类　板块与行业
- 来源　东方财富（Tushare）
- 单行粒度　东方财富板块 × category × 交易日
- 中文检索词　板块行情、板块涨跌幅、行业行情、概念板块行情、行业上涨家数、板块强弱
- 业务键　`trade_date`、`ts_code`、`category`

category 参与唯一键，三类为行业板块、概念板块、地域板块。价格为指数点位，amount 单位为元，涨跌幅、振幅和换手率单位为百分比。vol 保留源值。Tushare 官方文档标为股，DG 概念板块的实测单位为手（2026-12-03、2026-12-04 对账）。计算概念板块占全市场成交量比重时以 vol 乘 100 转为股。任务只统计 A 股且源板块包含其他证券时，按所需成分范围取数。统计上涨的行业数量时筛行业板块和 pct_change > 0。登记历史起点为 2024-01-02。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_dc_daily` | silver | 交易日 | 分区文件 |

### `silver_dc_daily`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | 规范化东方财富板块代码 |
| `trade_date` | `DATE` | 交易日 |
| `close` | `DOUBLE` | 板块收盘点位 |
| `open` | `DOUBLE` | 板块开盘点位 |
| `high` | `DOUBLE` | 板块最高点位 |
| `low` | `DOUBLE` | 板块最低点位 |
| `change` | `DOUBLE` | 板块变动值，保留源字段语义 |
| `pct_change` | `DOUBLE` | 板块涨跌幅，百分比 |
| `vol` | `DOUBLE` | 成交量 |
| `amount` | `DOUBLE` | 成交额 |
| `swing` | `DOUBLE` | 振幅，百分比 |
| `turnover_rate` | `DOUBLE` | 换手率，百分比 |
| `category` | `VARCHAR` | 板块分类，业务主键组成部分 |

[返回数据集索引](../数据集索引.md)
