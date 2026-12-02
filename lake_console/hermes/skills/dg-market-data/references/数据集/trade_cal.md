<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 交易日历（`trade_cal`）

- 分类　证券资料与交易日历
- 来源　交易所交易日历（Tushare）
- 单行粒度　交易所 × 自然日
- 中文检索词　交易日历、交易日、开市、休市、上一交易日
- 业务键　`exchange`、`trade_date`

trade_date 是日历日期，含闭市日。A 股日报先查 SSE 的 is_open，再选择实际需要查询的交易日。pretrade_date 是该交易所的前一交易日。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_trade_calendar` | silver | 快照或固定文件 | 单文件 |

### `silver_trade_calendar`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `exchange` | `VARCHAR` | 交易所代码 |
| `trade_date` | `DATE` | 交易日 |
| `is_open` | `BOOLEAN` | 是否开市 |
| `pretrade_date` | `DATE` | 上一交易日 |

[返回数据集索引](../数据集索引.md)
