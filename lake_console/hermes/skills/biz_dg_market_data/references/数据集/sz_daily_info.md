<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 深圳市场每日交易概况（`sz_daily_info`）

- 分类　市场统计
- 来源　Tushare，深圳市场
- 单行粒度　深圳市场分类 × 交易日
- 中文检索词　深圳市场每日交易概况、深市交易概况、深市分类成交额
- 业务键　`trade_date`、`ts_code`

分区传 YYYY-MM-DD，返回的源字段 trade_date 为 YYYYMMDD。ts_code 是市场分类代码。成交金额和市值单位为元。比较或汇总前核对分类是否重叠。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `raw_tushare_sz_daily_info` | raw | 交易日 | 分区文件 |

### `raw_tushare_sz_daily_info`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `trade_date` | `VARCHAR` | 交易日期 |
| `ts_code` | `VARCHAR` | 市场分类代码 |
| `count` | `BIGINT` | 证券个数 |
| `amount` | `DOUBLE` | 成交金额，元 |
| `vol` | `BIGINT` | 成交量 |
| `total_share` | `DOUBLE` | 总股本 |
| `total_mv` | `DOUBLE` | 总市值，元 |
| `float_share` | `DOUBLE` | 流通股本 |
| `float_mv` | `DOUBLE` | 流通市值，元 |

[返回数据集索引](../数据集索引.md)
