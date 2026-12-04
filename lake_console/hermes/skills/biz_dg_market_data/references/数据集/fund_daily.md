<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 基金日线行情（`fund_daily`）

- 分类　基金与 ETF
- 来源　Tushare
- 单行粒度　场内基金 × 交易日
- 中文检索词　基金日线、场内基金行情、基金收盘价

保留源字段与覆盖范围。专项 ETF 行情另有 etf_daily。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `raw_tushare_fund_daily` | raw | 交易日 | 分区文件 |

### `raw_tushare_fund_daily`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | Tushare 基金代码；Raw 保留接口返回的全部代码 |
| `trade_date` | `VARCHAR` | 交易日；Raw 为 YYYYMMDD 字符串，Silver 标准化为 DATE |
| `pre_close` | `DOUBLE` | 前一交易日收盘价，源端允许为空 |
| `open` | `DOUBLE` | 当日开盘价，源端允许为空 |
| `high` | `DOUBLE` | 当日最高价，源端允许为空 |
| `low` | `DOUBLE` | 当日最低价，源端允许为空 |
| `close` | `DOUBLE` | 当日收盘价，源端允许为空 |
| `change` | `DOUBLE` | 源站原始涨跌额字段，不改名、不修值 |
| `pct_chg` | `DOUBLE` | 源站原始涨跌幅，单位为百分比 |
| `vol` | `DOUBLE` | 成交量，沿用 Tushare 基金日线单位 |
| `amount` | `DOUBLE` | 成交额，沿用 Tushare 基金日线单位 |

[返回数据集索引](../数据集索引.md)
