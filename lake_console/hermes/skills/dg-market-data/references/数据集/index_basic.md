<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 指数基本信息（`index_basic`）

- 分类　指数资料与行情
- 来源　Tushare
- 单行粒度　指数基础资料快照
- 中文检索词　指数资料、指数代码、指数名称

先用指数代码定位指数，再用行情或权重表查目标日期。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_index_basic` | silver | 快照或固定文件 | 单文件 |

### `silver_index_basic`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | 指数代码 |
| `name` | `VARCHAR` | 指数简称 |
| `fullname` | `VARCHAR` | 指数全称 |
| `market` | `VARCHAR` | 市场或发布方市场分类 |
| `publisher` | `VARCHAR` | 发布方 |
| `index_type` | `VARCHAR` | 指数类型 |
| `category` | `VARCHAR` | 指数分类 |
| `base_date` | `DATE` | 基日 |
| `base_point` | `DOUBLE` | 基点 |
| `list_date` | `DATE` | 发布日期或上市日期 |
| `weight_rule` | `VARCHAR` | 加权方式 |
| `desc` | `VARCHAR` | 指数说明 |
| `exp_date` | `DATE` | 终止日期；有效指数通常为空 |

[返回数据集索引](../数据集索引.md)
