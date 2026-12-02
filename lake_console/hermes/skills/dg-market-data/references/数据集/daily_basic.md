<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 股票每日指标（`daily_basic`）

- 分类　股票行情与复权
- 来源　Tushare
- 单行粒度　股票 × 交易日的每日指标
- 中文检索词　股票估值、市盈率、市净率、个股换手率、个股市值

估值、换手和市值口径见字段。和 daily 按股票代码及交易日连接。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `raw_tushare_daily_basic` | raw | 交易日 | 分区文件 |

### `raw_tushare_daily_basic`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | 股票代码，不得为空 |
| `trade_date` | `VARCHAR` | 原始交易日，YYYYMMDD |
| `close` | `DECIMAL(18,4)` | 当日收盘价，元 |
| `turnover_rate` | `DECIMAL(12,4)` | 换手率，百分比原值 |
| `turnover_rate_f` | `DECIMAL(12,4)` | 自由流通股换手率，百分比原值 |
| `volume_ratio` | `DECIMAL(12,4)` | 量比，允许为空 |
| `pe` | `DECIMAL(18,4)` | 市盈率，允许为空或负值 |
| `pe_ttm` | `DECIMAL(18,4)` | TTM市盈率，允许为空或负值 |
| `pb` | `DECIMAL(18,4)` | 市净率，允许为空 |
| `ps` | `DECIMAL(18,4)` | 市销率，允许为空或负值 |
| `ps_ttm` | `DECIMAL(18,4)` | TTM市销率，允许为空或负值 |
| `dv_ratio` | `DECIMAL(12,4)` | 股息率，百分比原值 |
| `dv_ttm` | `DECIMAL(12,4)` | TTM股息率，百分比原值 |
| `total_share` | `DECIMAL(20,4)` | 总股本，万股 |
| `float_share` | `DECIMAL(20,4)` | 流通股本，万股 |
| `free_share` | `DECIMAL(20,4)` | 自由流通股本，万股 |
| `total_mv` | `DECIMAL(20,4)` | 总市值，万元 |
| `circ_mv` | `DECIMAL(20,4)` | 流通市值，万元 |
| `limit_status` | `INTEGER` | 收盘涨跌状态，0～6；允许源端为空 |

[返回数据集索引](../数据集索引.md)
