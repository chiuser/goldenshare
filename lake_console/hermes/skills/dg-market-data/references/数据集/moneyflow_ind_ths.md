<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 同花顺行业资金流向（`moneyflow_ind_ths`）

- 分类　资金流向
- 来源　同花顺（Tushare）
- 单行粒度　同花顺行业板块 × 交易日
- 中文检索词　同花顺行业资金流、同花顺行业净流入、行业板块净流入

行业板块金额以亿元计。比对概念板块时用同花顺概念资金流，并保留两者分类。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_moneyflow_ind_ths` | silver | 交易日 | 分区文件 |

### `silver_moneyflow_ind_ths`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `trade_date` | `DATE` | 标准化交易日，不得为空 |
| `ts_code` | `VARCHAR` | 同花顺板块代码，不得为空，与交易日组成唯一键 |
| `industry` | `VARCHAR` | 源行业名称，允许NULL |
| `lead_stock` | `VARCHAR` | 源领涨股票名称，允许NULL |
| `close` | `DECIMAL(18,4)` | 行业收盘指数，允许NULL，保留源值 |
| `pct_change` | `DECIMAL(10,4)` | 行业指数涨跌幅（%），允许NULL |
| `company_num` | `INTEGER` | 源公司数量，允许NULL，不舍入 |
| `pct_change_stock` | `DECIMAL(10,4)` | 领涨股涨跌幅（%），允许NULL |
| `close_price` | `DECIMAL(18,4)` | 领涨股最新价，允许NULL |
| `net_buy_amount` | `DECIMAL(24,4)` | 源流入资金（亿元），允许NULL和负值 |
| `net_sell_amount` | `DECIMAL(24,4)` | 源流出资金（亿元），允许NULL和负值 |
| `net_amount` | `DECIMAL(24,4)` | 源净额（亿元），允许NULL和负值，不重算 |

[返回数据集索引](../数据集索引.md)
