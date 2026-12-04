<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# A股日线行情（`daily`）

- 分类　股票行情与复权
- 来源　Tushare
- 单行粒度　股票 × 交易日
- 中文检索词　股票日线、A股日线、个股日线、未复权日线、股票收盘价
- 业务键　`trade_date`、`ts_code`

未复权。价格和 change_amount 单位为元，pct_chg 单位为百分比，vol 单位为手，amount 单位为千元。与 dc_member 用同日、股票代码关联，后者的 con_code 对应本表 ts_code。停牌及适用股票范围另查停复牌和生命周期事实。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_stock_daily` | silver | 交易日 | 分区文件 |

### `silver_stock_daily`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | 股票代码 |
| `trade_date` | `DATE` | 交易日 |
| `open` | `DOUBLE` | 当日开盘价 |
| `high` | `DOUBLE` | 当日最高价 |
| `low` | `DOUBLE` | 当日最低价 |
| `close` | `DOUBLE` | 当日收盘价 |
| `pre_close` | `DOUBLE` | 前一交易日收盘价 |
| `change_amount` | `DOUBLE` | 收盘价相对前收盘价的变动值 |
| `pct_chg` | `DOUBLE` | 涨跌幅，百分比 |
| `vol` | `DOUBLE` | 成交量，沿用 Tushare 股票日线口径 |
| `amount` | `DOUBLE` | 成交额，沿用 Tushare 股票日线口径 |

[返回数据集索引](../数据集索引.md)
