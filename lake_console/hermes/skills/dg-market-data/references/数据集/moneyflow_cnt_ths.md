<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 同花顺概念板块资金流向（`moneyflow_cnt_ths`）

- 分类　资金流向
- 来源　同花顺（Tushare）
- 单行粒度　同花顺概念板块 × 交易日
- 中文检索词　同花顺概念板块净流入、同花顺概念资金流、概念板块净流入

概念板块金额以亿元计。用 net_amount 读取源净额，缺失保持为空。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_moneyflow_cnt_ths` | silver | 交易日 | 分区文件 |

### `silver_moneyflow_cnt_ths`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `trade_date` | `DATE` | 标准化交易日，不得为空 |
| `ts_code` | `VARCHAR` | 同花顺概念代码，不得为空，与交易日组成唯一键 |
| `name` | `VARCHAR` | 源概念名称，允许NULL |
| `lead_stock` | `VARCHAR` | 源领涨股票名称，允许NULL |
| `close_price` | `DECIMAL(18,4)` | 领涨股最新价，允许NULL |
| `pct_change` | `DECIMAL(10,4)` | 概念涨跌幅（%），允许NULL |
| `industry_index` | `DECIMAL(24,4)` | 源概念指数，允许NULL，保留源值 |
| `company_num` | `INTEGER` | 源公司数量，允许NULL，不舍入 |
| `pct_change_stock` | `DECIMAL(10,4)` | 领涨股涨跌幅（%），允许NULL |
| `net_buy_amount` | `DECIMAL(24,4)` | 源流入资金（亿元），允许NULL和负值 |
| `net_sell_amount` | `DECIMAL(24,4)` | 源流出资金（亿元），允许NULL和负值 |
| `net_amount` | `DECIMAL(24,4)` | 源净额（亿元），允许NULL和负值，不重算 |

[返回数据集索引](../数据集索引.md)
