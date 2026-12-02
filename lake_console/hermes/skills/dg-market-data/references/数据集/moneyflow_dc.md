<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 东方财富个股资金流向（`moneyflow_dc`）

- 分类　资金流向
- 来源　东方财富（Tushare）
- 单行粒度　股票 × 交易日的东方财富资金流向
- 中文检索词　东财个股资金流、东方财富个股资金流、个股主力净流入

个股主力净额单位为万元。源端股票覆盖和同花顺口径各自核对。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_moneyflow_dc` | silver | 交易日 | 分区文件 |

### `silver_moneyflow_dc`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `trade_date` | `DATE` | 标准化交易日，不得为空 |
| `ts_code` | `VARCHAR` | 源股票代码，不得为空，与交易日组成唯一键，不裁剪证券范围 |
| `name` | `VARCHAR` | 源股票名称，允许NULL，不作为唯一键 |
| `pct_change` | `DECIMAL(10,4)` | 涨跌幅（%），允许NULL，保留源值 |
| `close` | `DECIMAL(18,4)` | 最新价（元），允许NULL，保留源值 |
| `net_amount` | `DECIMAL(24,4)` | 源今日主力净流入额（万元），允许NULL和负值，不重算 |
| `net_amount_rate` | `DECIMAL(10,4)` | 主力净流入净占比（%），允许NULL |
| `buy_elg_amount` | `DECIMAL(24,4)` | 源超大单净流入额（万元），允许NULL和负值 |
| `buy_elg_amount_rate` | `DECIMAL(10,4)` | 超大单净流入占比（%），允许NULL |
| `buy_lg_amount` | `DECIMAL(24,4)` | 源大单净流入额（万元），允许NULL和负值 |
| `buy_lg_amount_rate` | `DECIMAL(10,4)` | 大单净流入占比（%），允许NULL |
| `buy_md_amount` | `DECIMAL(24,4)` | 源中单净流入额（万元），允许NULL和负值 |
| `buy_md_amount_rate` | `DECIMAL(10,4)` | 中单净流入占比（%），允许NULL |
| `buy_sm_amount` | `DECIMAL(24,4)` | 源小单净流入额（万元），允许NULL和负值 |
| `buy_sm_amount_rate` | `DECIMAL(10,4)` | 小单净流入占比（%），允许NULL |

[返回数据集索引](../数据集索引.md)
