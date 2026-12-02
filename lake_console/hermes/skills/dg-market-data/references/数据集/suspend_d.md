<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 每日停复牌信息（`suspend_d`）

- 分类　证券资料与交易日历
- 来源　DG 标准化
- 单行粒度　股票 × 交易日的停复牌记录
- 中文检索词　停牌、复牌、全日停牌、临时停牌

使用合并后的停复牌事实。盘中停复牌事件不能等同于全日停牌。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_stock_suspend_daily` | silver | 交易日 | 分区文件 |

### `silver_stock_suspend_daily`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | 股票代码 |
| `trade_date` | `DATE` | 交易日 |
| `suspend_timing` | `VARCHAR` | 停牌时段；全日停牌为空，盘中停牌记录具体时段 |
| `suspend_type` | `VARCHAR` | 停复牌类型，S 表示停牌，R 表示复牌 |

[返回数据集索引](../数据集索引.md)
