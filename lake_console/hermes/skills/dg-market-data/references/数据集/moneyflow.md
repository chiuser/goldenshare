<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 个股资金流向（`moneyflow`）

- 分类　资金流向
- 来源　Tushare
- 单行粒度　股票 × 交易日的分单资金流向
- 中文检索词　个股资金流、小单流入、超大单流入、分单资金流

成交量用手，金额用万元。用源净额并标明来源。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_moneyflow` | silver | 交易日 | 分区文件 |

### `silver_moneyflow`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | 源股票代码，不过滤市场或上市状态，与交易日组成唯一键 |
| `trade_date` | `DATE` | 标准化交易日，不得为空 |
| `buy_sm_vol` | `BIGINT` | 小单买入量（手），允许NULL，保留源值 |
| `buy_sm_amount` | `DECIMAL(20,4)` | 小单买入金额（万元），允许NULL，保留源值 |
| `sell_sm_vol` | `BIGINT` | 小单卖出量（手），允许NULL，保留源值 |
| `sell_sm_amount` | `DECIMAL(20,4)` | 小单卖出金额（万元），允许NULL，保留源值 |
| `buy_md_vol` | `BIGINT` | 中单买入量（手），允许NULL，保留源值 |
| `buy_md_amount` | `DECIMAL(20,4)` | 中单买入金额（万元），允许NULL，保留源值 |
| `sell_md_vol` | `BIGINT` | 中单卖出量（手），允许NULL，保留源值 |
| `sell_md_amount` | `DECIMAL(20,4)` | 中单卖出金额（万元），允许NULL，保留源值 |
| `buy_lg_vol` | `BIGINT` | 大单买入量（手），允许NULL，保留源值 |
| `buy_lg_amount` | `DECIMAL(20,4)` | 大单买入金额（万元），允许NULL，保留源值 |
| `sell_lg_vol` | `BIGINT` | 大单卖出量（手），允许NULL，保留源值 |
| `sell_lg_amount` | `DECIMAL(20,4)` | 大单卖出金额（万元），允许NULL，保留源值 |
| `buy_elg_vol` | `BIGINT` | 特大单买入量（手），允许NULL，保留源值 |
| `buy_elg_amount` | `DECIMAL(20,4)` | 特大单买入金额（万元），允许NULL，保留源值 |
| `sell_elg_vol` | `BIGINT` | 特大单卖出量（手），允许NULL，保留源值 |
| `sell_elg_amount` | `DECIMAL(20,4)` | 特大单卖出金额（万元），允许NULL，保留源值 |
| `net_mf_vol` | `BIGINT` | 源净流入量（手），允许NULL和负值，不重算 |
| `net_mf_amount` | `DECIMAL(20,4)` | 源净流入额（万元），允许NULL和负值，不重算 |

[返回数据集索引](../数据集索引.md)
