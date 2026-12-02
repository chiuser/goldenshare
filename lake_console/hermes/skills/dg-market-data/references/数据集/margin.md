<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 融资融券交易汇总（`margin`）

- 分类　融资融券
- 来源　Tushare
- 单行粒度　交易所 × 交易日的融资融券汇总
- 中文检索词　两融汇总、融资融券余额、市场融资余额

查市场或交易所整体时使用本表。单券数据查 margin_detail。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `raw_tushare_margin` | raw | 交易日 | 分区文件 |

### `raw_tushare_margin`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `trade_date` | `VARCHAR` | 交易日期，保留源格式 YYYYMMDD |
| `exchange_id` | `VARCHAR` | 交易所代码（SSE、SZSE、BSE） |
| `rzye` | `DOUBLE` | 融资余额，元 |
| `rzmre` | `DOUBLE` | 融资买入额，元 |
| `rzche` | `DOUBLE` | 融资偿还额，元 |
| `rqye` | `DOUBLE` | 融券余额，元 |
| `rqmcl` | `DOUBLE` | 融券卖出量 |
| `rzrqye` | `DOUBLE` | 融资融券余额，元 |
| `rqyl` | `DOUBLE` | 融券余量 |

[返回数据集索引](../数据集索引.md)
