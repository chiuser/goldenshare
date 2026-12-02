<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 融资融券交易明细（`margin_detail`）

- 分类　融资融券
- 来源　Tushare
- 单行粒度　两融标的证券 × 交易日
- 中文检索词　两融明细、个股融资余额、个股融券余量

两融适用证券范围随日期变化。余额和余量使用各字段的金额或股数单位。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `raw_tushare_margin_detail` | raw | 交易日 | 分区文件 |

### `raw_tushare_margin_detail`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `trade_date` | `VARCHAR` | 交易日期，保留源格式 |
| `ts_code` | `VARCHAR` | 证券代码 |
| `name` | `VARCHAR` | 证券名称，历史数据允许为空 |
| `rzye` | `DOUBLE` | 融资余额，元 |
| `rqye` | `DOUBLE` | 融券余额，元 |
| `rzmre` | `DOUBLE` | 融资买入额，元 |
| `rqyl` | `DOUBLE` | 融券余量 |
| `rzche` | `DOUBLE` | 融资偿还额，元 |
| `rqchl` | `DOUBLE` | 融券偿还量 |
| `rqmcl` | `DOUBLE` | 融券卖出量 |
| `rzrqye` | `DOUBLE` | 融资融券余额，元 |

[返回数据集索引](../数据集索引.md)
