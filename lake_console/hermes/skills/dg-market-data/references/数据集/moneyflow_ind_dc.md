<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 东方财富板块资金流向（`moneyflow_ind_dc`）

- 分类　资金流向
- 来源　东方财富（Tushare）
- 单行粒度　东方财富行业或概念板块 × 交易日
- 中文检索词　东财行业资金流、东方财富板块资金、东财概念净流入

先核对源板块所属类别和代码，再与板块行情比较。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_moneyflow_ind_dc` | silver | 交易日 | 分区文件 |

### `silver_moneyflow_ind_dc`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `trade_date` | `DATE` | 标准化交易日，不得为空 |
| `content_type` | `VARCHAR` | 行业/概念/地域，与交易日和name组成唯一键 |
| `ts_code` | `VARCHAR` | 源DC板块代码，允许NULL，不作为唯一键 |
| `name` | `VARCHAR` | 源板块名称，不得为空，与交易日和分类组成唯一键 |
| `pct_change` | `DECIMAL(10,4)` | 板块涨跌幅（%），允许NULL |
| `close` | `DECIMAL(18,4)` | 源板块指数，允许NULL |
| `net_amount` | `DECIMAL(24,4)` | 源主力净额（元），允许NULL和负值，不重算 |
| `net_amount_rate` | `DECIMAL(10,4)` | 主力净额占比（%），允许NULL |
| `buy_elg_amount` | `DECIMAL(24,4)` | 源超大单净额（元），允许NULL和负值 |
| `buy_elg_amount_rate` | `DECIMAL(10,4)` | 超大单净占比（%），允许NULL |
| `buy_lg_amount` | `DECIMAL(24,4)` | 源大单净额（元），允许NULL和负值 |
| `buy_lg_amount_rate` | `DECIMAL(10,4)` | 大单净占比（%），允许NULL |
| `buy_md_amount` | `DECIMAL(24,4)` | 源中单净额（元），允许NULL和负值 |
| `buy_md_amount_rate` | `DECIMAL(10,4)` | 中单净占比（%），允许NULL |
| `buy_sm_amount` | `DECIMAL(24,4)` | 源小单净额（元），允许NULL和负值 |
| `buy_sm_amount_rate` | `DECIMAL(10,4)` | 小单净占比（%），允许NULL |
| `buy_sm_amount_stock` | `VARCHAR` | 源主力净流入最大股，允许NULL |
| `rank` | `INTEGER` | 源排序，允许NULL，不舍入，不用作唯一键 |

[返回数据集索引](../数据集索引.md)
