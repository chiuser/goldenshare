<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 东方财富大盘资金流向（`moneyflow_mkt_dc`）

- 分类　资金流向
- 来源　东方财富（Tushare）
- 单行粒度　交易日的东方财富市场资金流向
- 中文检索词　大盘资金流、市场主力资金、东财大盘资金

用源市场整体口径，金额以字段说明为准。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_moneyflow_mkt_dc` | silver | 交易日 | 分区文件 |

### `silver_moneyflow_mkt_dc`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `trade_date` | `DATE` | 标准化交易日，不得为空 |
| `close_sh` | `DECIMAL(18,4)` | 上证收盘指数（点），允许NULL |
| `pct_change_sh` | `DECIMAL(10,4)` | 涨跌幅或净占比（%），允许NULL，保留源值 |
| `close_sz` | `DECIMAL(18,4)` | 深证收盘指数（点），允许NULL |
| `pct_change_sz` | `DECIMAL(10,4)` | 涨跌幅或净占比（%），允许NULL，保留源值 |
| `net_amount` | `DECIMAL(24,4)` | 源净流入金额（元），允许NULL和负值，不重算 |
| `net_amount_rate` | `DECIMAL(10,4)` | 涨跌幅或净占比（%），允许NULL，保留源值 |
| `buy_elg_amount` | `DECIMAL(24,4)` | 源净流入金额（元），允许NULL和负值，不重算 |
| `buy_elg_amount_rate` | `DECIMAL(10,4)` | 涨跌幅或净占比（%），允许NULL，保留源值 |
| `buy_lg_amount` | `DECIMAL(24,4)` | 源净流入金额（元），允许NULL和负值，不重算 |
| `buy_lg_amount_rate` | `DECIMAL(10,4)` | 涨跌幅或净占比（%），允许NULL，保留源值 |
| `buy_md_amount` | `DECIMAL(24,4)` | 源净流入金额（元），允许NULL和负值，不重算 |
| `buy_md_amount_rate` | `DECIMAL(10,4)` | 涨跌幅或净占比（%），允许NULL，保留源值 |
| `buy_sm_amount` | `DECIMAL(24,4)` | 源净流入金额（元），允许NULL和负值，不重算 |
| `buy_sm_amount_rate` | `DECIMAL(10,4)` | 涨跌幅或净占比（%），允许NULL，保留源值 |

[返回数据集索引](../数据集索引.md)
