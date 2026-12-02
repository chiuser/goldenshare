<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 股票月线（`stock_monthly`）

- 分类　股票行情与复权
- 来源　DG 标准化
- 单行粒度　股票 × 自然月的行情
- 中文检索词　股票月线、个股月K、月线行情

月分区锚点与 end_date 实际行情截止日期分别解释。取前复权月线时走算子。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_stock_monthly` | silver | 自然月 | 分区文件 |

### `silver_stock_monthly`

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
