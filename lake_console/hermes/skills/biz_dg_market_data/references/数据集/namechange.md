<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 股票曾用名（`namechange`）

- 分类　证券资料与交易日历
- 来源　Tushare
- 单行粒度　证券名称变更记录
- 中文检索词　曾用名、股票更名、名称变更

说明证券名称的有效期间。证券代码的历史映射查 stock_identity_map。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_namechange` | silver | 快照或固定文件 | 单文件 |

### `silver_namechange`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | 股票代码 |
| `name` | `VARCHAR` | 该名称区间内实际使用的证券简称 |
| `start_date` | `DATE` | 名称变更生效日 |
| `end_date` | `DATE` | 该名称使用结束日；当前仍有效时为空 |
| `ann_date` | `DATE` | 选中这段名称变更事实的公告日期；源站为空时保留为空 |
| `change_reason` | `VARCHAR` | 变更原因 |

[返回数据集索引](../数据集索引.md)
