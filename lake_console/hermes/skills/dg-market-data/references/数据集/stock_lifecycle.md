<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 股票生命周期（`stock_lifecycle`）

- 分类　证券资料与交易日历
- 来源　DG 标准化
- 单行粒度　股票生命周期记录
- 中文检索词　股票生命周期、上市状态、退市、历史股票池

以目标交易日判断上市有效范围。历史集合不能用当前股票名单代替。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_stock_lifecycle` | silver | 快照或固定文件 | 单文件 |

### `silver_stock_lifecycle`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | 股票代码 |
| `symbol` | `VARCHAR` | 股票简称代码 |
| `name` | `VARCHAR` | 股票名称 |
| `exchange` | `VARCHAR` | 交易所代码 |
| `market` | `VARCHAR` | 市场类型；历史退市股票源站可能为空，仅作解释字段 |
| `curr_type` | `VARCHAR` | 交易货币 |
| `is_cny_stock` | `BOOLEAN` | 是否人民币计价股票 |
| `list_status` | `VARCHAR` | 上市状态，沿用 Tushare 原始值 |
| `list_date` | `DATE` | 上市日期 |
| `delist_date` | `DATE` | 退市生效日期，可为空；行情有效范围不含当日 |

[返回数据集索引](../数据集索引.md)
