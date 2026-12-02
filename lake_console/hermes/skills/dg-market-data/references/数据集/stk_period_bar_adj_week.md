<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 股票周线原始行情（含未复权/前复权/后复权）（`stk_period_bar_adj_week`）

- 分类　股票行情与复权
- 来源　Tushare
- 单行粒度　股票 × 自然周的源端复权行情
- 中文检索词　源端复权周线、源端股票周线

保留 Tushare 字段语义。使用前先看字段对应哪种价格口径。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `raw_tushare_stk_period_bar_adj_week` | raw | 自然周 | 分区文件 |

### `raw_tushare_stk_period_bar_adj_week`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | Tushare 原始股票代码 |
| `trade_date` | `VARCHAR` | Tushare 原始日期，YYYYMMDD 字符串 |
| `end_date` | `VARCHAR` | Tushare 原始日期，YYYYMMDD 字符串 |
| `freq` | `VARCHAR` | 源频度，固定 week |
| `open` | `DECIMAL(18,4)` | Tushare 源行情值，保留原单位与复权口径 |
| `high` | `DECIMAL(18,4)` | Tushare 源行情值，保留原单位与复权口径 |
| `low` | `DECIMAL(18,4)` | Tushare 源行情值，保留原单位与复权口径 |
| `close` | `DECIMAL(18,4)` | Tushare 源行情值，保留原单位与复权口径 |
| `pre_close` | `DECIMAL(18,4)` | Tushare 源行情值，保留原单位与复权口径 |
| `open_qfq` | `DECIMAL(18,4)` | Tushare 源行情值，保留原单位与复权口径 |
| `high_qfq` | `DECIMAL(18,4)` | Tushare 源行情值，保留原单位与复权口径 |
| `low_qfq` | `DECIMAL(18,4)` | Tushare 源行情值，保留原单位与复权口径 |
| `close_qfq` | `DECIMAL(18,4)` | Tushare 源行情值，保留原单位与复权口径 |
| `open_hfq` | `DECIMAL(18,4)` | Tushare 源行情值，保留原单位与复权口径 |
| `high_hfq` | `DECIMAL(18,4)` | Tushare 源行情值，保留原单位与复权口径 |
| `low_hfq` | `DECIMAL(18,4)` | Tushare 源行情值，保留原单位与复权口径 |
| `close_hfq` | `DECIMAL(18,4)` | Tushare 源行情值，保留原单位与复权口径 |
| `vol` | `DECIMAL(20,4)` | Tushare 源行情值，保留原单位与复权口径 |
| `amount` | `DECIMAL(20,4)` | Tushare 源行情值，保留原单位与复权口径 |
| `change` | `DECIMAL(18,4)` | Tushare 源行情值，保留原单位与复权口径 |
| `pct_chg` | `DECIMAL(10,4)` | Tushare 源行情值，保留原单位与复权口径 |

[返回数据集索引](../数据集索引.md)
