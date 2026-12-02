<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 指数日线行情（`index_daily`）

- 分类　指数资料与行情
- 来源　DG 标准化
- 单行粒度　指数 × 交易日
- 中文检索词　指数日线、指数日K、指数收盘点位

一般指数日线和主要指数日线汇总可分开检索。指数收益需要明确采用的指数和日期。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_index_daily` | silver | 交易日 | 分区文件 |

### `silver_index_daily`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | 指数代码 |
| `trade_date` | `DATE` | 交易日 |
| `open` | `DOUBLE` | 当日开盘点位 |
| `high` | `DOUBLE` | 当日最高点位 |
| `low` | `DOUBLE` | 当日最低点位 |
| `close` | `DOUBLE` | 当日收盘点位 |
| `pre_close` | `DOUBLE` | 前一交易日收盘点位 |
| `change_amount` | `DOUBLE` | 收盘点位相对前收盘点位的变动值 |
| `pct_chg` | `DOUBLE` | 涨跌幅，百分比 |
| `vol` | `DOUBLE` | 成交量，沿用 Tushare 指数日线口径 |
| `amount` | `DOUBLE` | 成交额，沿用 Tushare 指数日线口径 |

[返回数据集索引](../数据集索引.md)
