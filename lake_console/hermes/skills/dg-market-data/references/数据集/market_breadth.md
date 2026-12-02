<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 市场宽度（`market_breadth`）

- 分类　市场统计
- 来源　DG，由股票日线汇总
- 单行粒度　交易日
- 中文检索词　市场宽度、红盘率、上涨家数、涨跌家数、下跌家数、平盘家数、赚钱效应
- 业务键　`trade_date`

对目标日的标准股票日线以 pct_chg 的正、负、零分类。total_count 是参与统计行数，red_rate 是 up_count / total_count × 100 后保留两位，单位为百分比。统计对象随当日日线覆盖变化。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `gold_market_breadth_daily` | gold | 交易日 | 分区文件 |

### `gold_market_breadth_daily`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `trade_date` | `DATE` | 交易日 |
| `up_count` | `BIGINT` | 当日上涨股票数量 |
| `down_count` | `BIGINT` | 当日下跌股票数量 |
| `flat_count` | `BIGINT` | 当日平盘股票数量 |
| `total_count` | `BIGINT` | 当日参与统计的股票总数 |
| `red_rate` | `DOUBLE` | 上涨股票数量占总数的百分比，保留两位小数 |

[返回数据集索引](../数据集索引.md)
