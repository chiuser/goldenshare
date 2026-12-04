<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 指数成分权重（`index_weight`）

- 分类　指数资料与行情
- 来源　Tushare
- 单行粒度　指数 × 成分证券 × 权重观察日
- 中文检索词　指数成分、指数成份股、指数权重

按指数代码和月份定位文件，trade_date 才是权重记录的观察日。月份目录不能用作每日成分事实。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `raw_tushare_index_weight` | raw | 自然月 | 分区文件 |

### `raw_tushare_index_weight`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `index_code` | `VARCHAR` | 指数代码 |
| `con_code` | `VARCHAR` | 成分代码 |
| `trade_date` | `VARCHAR` | 源批次日期 |
| `weight` | `DECIMAL(20,8)` | 权重，保留源值 |

[返回数据集索引](../数据集索引.md)
