<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 国际指数日线（`index_global`）

- 分类　指数资料与行情
- 来源　Tushare
- 单行粒度　全球指数 × 源交易日
- 中文检索词　全球指数、海外指数、国际指数行情

按源市场的交易日解释日期。和 A 股同日对比前核对时区和收盘先后。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_index_global` | silver | 交易日 | 分区文件 |

### `silver_index_global`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | 国际指数代码 |
| `trade_date` | `DATE` | 交易日 |
| `open` | `DOUBLE` | 当日开盘点位 |
| `high` | `DOUBLE` | 当日最高点位 |
| `low` | `DOUBLE` | 当日最低点位 |
| `close` | `DOUBLE` | 当日收盘点位 |
| `pre_close` | `DOUBLE` | 前一交易日收盘点位 |
| `change_amount` | `DOUBLE` | 收盘点位相对前收盘点位的变动值 |
| `pct_chg` | `DOUBLE` | 涨跌幅，百分比 |
| `swing` | `DOUBLE` | 振幅，百分比 |
| `vol` | `DOUBLE` | 成交量，沿用国际指数日线口径 |
| `amount` | `DOUBLE` | 成交额，源站允许为空 |

[返回数据集索引](../数据集索引.md)
