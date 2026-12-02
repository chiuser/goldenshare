<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 股票身份映射（`stock_identity_map`）

- 分类　证券资料与交易日历
- 来源　DG 标准化
- 单行粒度　新旧股票代码与有效区间映射
- 中文检索词　旧代码、换代码、股票身份映射

按目标日匹配 valid_from、valid_to，避免把目前的代码倒填给历史记录。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_stock_identity_map` | silver | 快照或固定文件 | 单文件 |

### `silver_stock_identity_map`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `latest_ts_code` | `VARCHAR` | 标准股票代码 |
| `source_ts_code` | `VARCHAR` | 源代码或历史代码 |
| `valid_from` | `DATE` | 映射有效起始日期 |
| `valid_to` | `DATE` | 映射失效生效日期，可为空；有效范围不含当日 |
| `effective_list_date` | `DATE` | 标准股票上市日期 |
| `effective_delist_date` | `DATE` | 标准股票退市生效日期，可为空 |
| `identity_source` | `VARCHAR` | 映射来源枚举 |
| `confidence` | `VARCHAR` | 映射置信度枚举 |
| `reason` | `VARCHAR` | 映射原因 |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | 本次生成时间 |

[返回数据集索引](../数据集索引.md)
