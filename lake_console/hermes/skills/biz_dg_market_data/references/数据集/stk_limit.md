<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 每日涨跌停价格（`stk_limit`）

- 分类　股票行情与复权
- 来源　Tushare
- 单行粒度　股票 × 交易日
- 中文检索词　涨停价、跌停价、涨跌停价、涨跌停价格
- 业务键　`trade_date`、`ts_code`

用于查询股票当日涨停价和跌停价，价格单位为元。源端保留空值和极值，判断当日是否适用涨跌幅限制应另核适用规则。收盘封板统计使用 limit_list_d 的事件字段 limit。历史数据已验收到 2026-12-04，之后以实际分区可用性为准。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_stk_limit` | silver | 交易日 | 分区文件 |

### `silver_stk_limit`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `trade_date` | `DATE` | 交易日 |
| `ts_code` | `VARCHAR` | 证券代码 |
| `pre_close` | `DECIMAL(18,4)` | 源昨收价 |
| `up_limit` | `DECIMAL(18,4)` | 涨停价 |
| `down_limit` | `DECIMAL(18,4)` | 跌停价 |
| `exchange` | `VARCHAR` | 源交易所 |
| `asset_type` | `VARCHAR` | 源证券类型 |

[返回数据集索引](../数据集索引.md)
