<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 股票分钟线（`stk_mins`）

- 分类　股票行情与复权
- 来源　DG 标准化
- 单行粒度　股票 × 分钟频率 × K 线时间
- 中文检索词　股票分钟线、股票分钟K线、个股分钟行情

已落湖的未复权分钟行情。截止点以实际返回 K 线为准。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_stk_mins_1m` | silver | 交易日 | 分区文件 |
| `silver_stk_mins_5m` | silver | 交易日 | 分区文件 |
| `silver_stk_mins_15m` | silver | 交易日 | 分区文件 |
| `silver_stk_mins_30m` | silver | 交易日 | 分区文件 |
| `silver_stk_mins_60m` | silver | 交易日 | 分区文件 |

### `silver_stk_mins_1m`、`silver_stk_mins_5m`、`silver_stk_mins_15m`、`silver_stk_mins_30m`、`silver_stk_mins_60m`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | 标准股票代码 |
| `freq` | `INTEGER` | 分钟频度，允许值为 1、5、15、30、60 |
| `trade_date` | `DATE` | 交易日 |
| `trade_time` | `TIMESTAMP` | 分钟 bar 时间 |
| `open` | `DOUBLE` | 标准化分钟 bar 开盘价 |
| `high` | `DOUBLE` | 标准化分钟 bar 最高价 |
| `low` | `DOUBLE` | 标准化分钟 bar 最低价 |
| `close` | `DOUBLE` | 标准化分钟 bar 收盘价 |
| `vol` | `DOUBLE` | 标准化成交量 |
| `amount` | `DOUBLE` | 标准化成交额 |
| `exchange` | `VARCHAR` | 标准交易所代码，允许值为 SSE、SZSE、BSE |

[返回数据集索引](../数据集索引.md)
