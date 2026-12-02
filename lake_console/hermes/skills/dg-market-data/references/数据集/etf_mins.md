<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# ETF 历史分钟行情（`etf_mins`）

- 分类　基金与 ETF
- 来源　DG 标准化
- 单行粒度　ETF × 分钟频率 × K 线时间
- 中文检索词　ETF分钟线、ETF分钟K线、ETF分时

按频度和交易日取已落湖分钟行情。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_etf_mins_1m` | silver | 交易日 | 分区文件 |
| `silver_etf_mins_5m` | silver | 交易日 | 分区文件 |
| `silver_etf_mins_15m` | silver | 交易日 | 分区文件 |
| `silver_etf_mins_30m` | silver | 交易日 | 分区文件 |
| `silver_etf_mins_60m` | silver | 交易日 | 分区文件 |

### `silver_etf_mins_1m`、`silver_etf_mins_5m`、`silver_etf_mins_15m`、`silver_etf_mins_30m`、`silver_etf_mins_60m`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | 沪深 ETF 代码，非空 |
| `freq` | `VARCHAR` | 源端分钟频率，固定为当前资产频率 |
| `trade_time` | `TIMESTAMP` | 分钟 bar 时间，属于路径交易日 |
| `open` | `DOUBLE` | 源端开盘价，可为空；质量由 N3 审计 |
| `close` | `DOUBLE` | 源端收盘价，可为空；质量由 N3 审计 |
| `high` | `DOUBLE` | 源端最高价，可为空；质量由 N3 审计 |
| `low` | `DOUBLE` | 源端最低价，可为空；质量由 N3 审计 |
| `vol` | `BIGINT` | 源端成交量，可为空；质量由 N3 审计 |
| `amount` | `DOUBLE` | 源端成交额，可为空；质量由 N3 审计 |
| `vwap` | `DOUBLE` | 源端成交均价，可为空；质量由 N3 审计 |
| `exchange` | `VARCHAR` | 源分钟交易所原始值，不做改写 |

[返回数据集索引](../数据集索引.md)
