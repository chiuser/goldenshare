<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 股票涨跌幅分布（`stock_return_distribution`）

- 分类　市场统计
- 来源　DG，由股票日线汇总
- 单行粒度　交易日 × 涨跌幅区间
- 中文检索词　涨跌幅分布、涨跌分布、赚钱效应、收益率分布

用来区分涨跌家数与涨跌幅度。比较前先读区间边界和包含端点的约定。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `gold_stock_return_distribution` | gold | 交易日 | 分区文件 |

### `gold_stock_return_distribution`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `trade_date` | `DATE` | 交易日 |
| `down_gt_10_count` | `BIGINT` | pct_chg 小于 -10% 的股票数量 |
| `down_7_10_count` | `BIGINT` | pct_chg 大于等于 -10% 且小于 -7% 的股票数量 |
| `down_5_7_count` | `BIGINT` | 跌幅大于 5% 且小于等于 7% 的股票数量 |
| `down_3_5_count` | `BIGINT` | 跌幅大于 3% 且小于等于 5% 的股票数量 |
| `down_0_3_count` | `BIGINT` | 跌幅大于 0% 且小于等于 3% 的股票数量 |
| `flat_count` | `BIGINT` | 平盘股票数量，pct_chg 等于 0 |
| `up_0_3_count` | `BIGINT` | 涨幅大于 0% 且小于等于 3% 的股票数量 |
| `up_3_5_count` | `BIGINT` | 涨幅大于 3% 且小于等于 5% 的股票数量 |
| `up_5_7_count` | `BIGINT` | 涨幅大于 5% 且小于等于 7% 的股票数量 |
| `up_7_10_count` | `BIGINT` | 涨幅大于 7% 且小于等于 10% 的股票数量 |
| `up_gt_10_count` | `BIGINT` | 涨幅大于 10% 的股票数量 |
| `total_count` | `BIGINT` | 当日参与统计的股票总数 |

[返回数据集索引](../数据集索引.md)
