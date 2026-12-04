<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 复权因子（`adj_factor`）

- 分类　股票行情与复权
- 来源　Tushare
- 单行粒度　股票 × 交易日的复权因子
- 中文检索词　股票复权因子、分红复权、除权因子

查询返回复权因子。需前复权价格或技术指标时通过算子工具，交代采用的基准日。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_adj_factor` | silver | 交易日 | 分区文件 |

### `silver_adj_factor`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | 股票代码 |
| `trade_date` | `DATE` | 交易日 |
| `adj_factor` | `DOUBLE` | 复权因子 |

[返回数据集索引](../数据集索引.md)
