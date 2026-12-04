<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 沪深市场每日交易统计（`daily_info`）

- 分类　市场统计
- 来源　Tushare
- 单行粒度　市场或证券分类 × 交易日的汇总
- 中文检索词　市场交易统计、交易所统计、市场总市值

按字段区分市场和统计类别。跨类别比较前检查统计对象是否重叠。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `raw_tushare_daily_info` | raw | 交易日 | 分区文件 |

### `raw_tushare_daily_info`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `trade_date` | `VARCHAR` | 交易日期 |
| `ts_code` | `VARCHAR` | 市场分类代码 |
| `ts_name` | `VARCHAR` | 市场分类名称 |
| `com_count` | `BIGINT` | 挂牌数 |
| `total_share` | `DOUBLE` | 总股本，亿股 |
| `float_share` | `DOUBLE` | 流通股本，亿股 |
| `total_mv` | `DOUBLE` | 总市值，亿元 |
| `float_mv` | `DOUBLE` | 流通市值，亿元 |
| `amount` | `DOUBLE` | 成交额，亿元 |
| `vol` | `DOUBLE` | 成交量，亿股 |
| `trans_count` | `BIGINT` | 成交笔数，万笔 |
| `pe` | `DOUBLE` | 市盈率 |
| `tr` | `DOUBLE` | 换手率，% |
| `exchange` | `VARCHAR` | 交易所 |

[返回数据集索引](../数据集索引.md)
