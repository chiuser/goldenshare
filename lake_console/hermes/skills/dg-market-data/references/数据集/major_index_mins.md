<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 主要指数分钟线（`major_index_mins`）

- 分类　指数资料与行情
- 来源　DG 主要指数分钟行情
- 单行粒度　主要指数 × 分钟频率 × K 线时间
- 中文检索词　主要指数分钟线、大盘分钟线、主要指数分时

使用 DG 主要指数范围。所查周期须为已产出 K 线。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `gold_major_index_mins_1m` | gold | 交易日 | 分区文件 |
| `gold_major_index_mins_5m` | gold | 交易日 | 分区文件 |
| `gold_major_index_mins_15m` | gold | 交易日 | 分区文件 |
| `gold_major_index_mins_30m` | gold | 交易日 | 分区文件 |
| `gold_major_index_mins_60m` | gold | 交易日 | 分区文件 |
| `gold_major_index_mins_90m` | gold | 交易日 | 分区文件 |
| `gold_major_index_mins_120m` | gold | 交易日 | 分区文件 |

### `gold_major_index_mins_1m`、`gold_major_index_mins_5m`、`gold_major_index_mins_15m`、`gold_major_index_mins_30m`、`gold_major_index_mins_60m`、`gold_major_index_mins_90m`、`gold_major_index_mins_120m`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | 标准化指数代码 |
| `freq` | `INTEGER` | 业务分钟频率 |
| `trade_date` | `DATE` | 交易日 |
| `trade_time` | `TIMESTAMP` | 业务分钟 bar 收盘时间 |
| `open` | `DOUBLE` | 分钟 bar 开盘点位 |
| `high` | `DOUBLE` | 分钟 bar 最高点位 |
| `low` | `DOUBLE` | 分钟 bar 最低点位 |
| `close` | `DOUBLE` | 分钟 bar 收盘点位 |
| `vol` | `DOUBLE` | 成交量 |
| `amount` | `DOUBLE` | 成交金额 |
| `exchange` | `VARCHAR` | 交易所代码 |
| `vwap` | `DOUBLE` | 1m 保留源值，其它频率固定为空 |

[返回数据集索引](../数据集索引.md)
