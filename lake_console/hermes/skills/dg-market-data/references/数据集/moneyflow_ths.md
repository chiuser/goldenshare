<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 同花顺个股资金流向（`moneyflow_ths`）

- 分类　资金流向
- 来源　同花顺（Tushare）
- 单行粒度　沪深 A 股 × 交易日的同花顺资金流向
- 中文检索词　同花顺个股资金流、同花顺主力净流入、同花顺五日净流入

金额单位为万元。已核实 2026-11-30 和 2026-12-01 缺对应文件，查询缺失日保留日期并报告缺失。五日主力净额保留源值。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_moneyflow_ths` | silver | 交易日 | 分区文件 |

### `silver_moneyflow_ths`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `trade_date` | `DATE` | 标准化交易日，不得为空 |
| `ts_code` | `VARCHAR` | 源股票代码，不得为空，与交易日组成唯一键；正式数据只保留目标日上市期间沪深A股，含源返回的合法全日停牌股票 |
| `name` | `VARCHAR` | 源股票名称，允许NULL，不作为唯一键 |
| `pct_change` | `DECIMAL(10,4)` | 涨跌幅（%），允许NULL，保留源值 |
| `latest` | `DECIMAL(18,4)` | 源最新价（元），允许NULL，保留字段名和源值 |
| `net_amount` | `DECIMAL(24,4)` | 源资金净流入（万元），允许NULL和负值，不重算 |
| `net_d5_amount` | `DECIMAL(24,4)` | 源5日主力净额（万元），允许NULL和负值，不用日净额重算 |
| `buy_lg_amount` | `DECIMAL(24,4)` | 源今日大单净流入额（万元），允许NULL和负值 |
| `buy_lg_amount_rate` | `DECIMAL(10,4)` | 大单净流入占比（%），允许NULL |
| `buy_md_amount` | `DECIMAL(24,4)` | 源今日中单净流入额（万元），允许NULL和负值 |
| `buy_md_amount_rate` | `DECIMAL(10,4)` | 中单净流入占比（%），允许NULL |
| `buy_sm_amount` | `DECIMAL(24,4)` | 源今日小单净流入额（万元），允许NULL和负值 |
| `buy_sm_amount_rate` | `DECIMAL(10,4)` | 小单净流入占比（%），允许NULL |

[返回数据集索引](../数据集索引.md)
