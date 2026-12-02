<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 股票月线原始行情（含未复权/前复权/后复权）（`stk_period_bar_adj_month`）

- 分类　股票行情与复权
- 来源　Tushare
- 单行粒度　股票 × 自然月的源端复权行情
- 中文检索词　源端复权月线、源端股票月线

保留 Tushare 字段语义。按周期分区读取时仍需检查记录内的日期。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `raw_tushare_stk_period_bar_adj_month` | raw | 自然月 | 分区文件 |

### `raw_tushare_stk_period_bar_adj_month`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | Tushare原始股票代码，不改写身份 |
| `trade_date` | `VARCHAR` | 源月末日期YYYYMMDD；2020年2月仅20200228 |
| `end_date` | `VARCHAR` | 源计算截至日期YYYYMMDD，历史允许NULL及晚于所属月 |
| `freq` | `VARCHAR` | 源频率，固定month |
| `open` | `DECIMAL(18,4)` | 未复权月开盘价 |
| `high` | `DECIMAL(18,4)` | 未复权月最高价 |
| `low` | `DECIMAL(18,4)` | 未复权月最低价 |
| `close` | `DECIMAL(18,4)` | 未复权月收盘价 |
| `pre_close` | `DECIMAL(18,4)` | 源上一周期收盘价，复权接口采用除权价 |
| `open_qfq` | `DECIMAL(18,4)` | 前复权月开盘价 |
| `high_qfq` | `DECIMAL(18,4)` | 前复权月最高价 |
| `low_qfq` | `DECIMAL(18,4)` | 前复权月最低价 |
| `close_qfq` | `DECIMAL(18,4)` | 前复权月收盘价 |
| `open_hfq` | `DECIMAL(18,4)` | 后复权月开盘价 |
| `high_hfq` | `DECIMAL(18,4)` | 后复权月最高价 |
| `low_hfq` | `DECIMAL(18,4)` | 后复权月最低价 |
| `close_hfq` | `DECIMAL(18,4)` | 后复权月收盘价 |
| `vol` | `DECIMAL(20,4)` | 月成交量，保留源单位 |
| `amount` | `DECIMAL(20,4)` | 月成交额，保留源单位 |
| `change` | `DECIMAL(18,4)` | 源月涨跌额 |
| `pct_chg` | `DECIMAL(10,4)` | 源月涨跌幅，保留接口计算口径 |

[返回数据集索引](../数据集索引.md)
