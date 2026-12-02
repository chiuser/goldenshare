<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 基金复权因子（`fund_adj`）

- 分类　基金与 ETF
- 来源　Tushare
- 单行粒度　基金 × 交易日的复权因子
- 中文检索词　基金复权因子、基金复权

按基金代码及日期和对应行情关联。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `raw_tushare_fund_adj` | raw | 交易日 | 分区文件 |

### `raw_tushare_fund_adj`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | Tushare 基金代码；Raw 保留接口返回的全部代码 |
| `trade_date` | `VARCHAR` | 交易日；Raw 为 YYYYMMDD 字符串，Silver 标准化为 DATE |
| `adj_factor` | `DOUBLE` | 基金复权因子，原样保留 |
| `discount_rate` | `DOUBLE` | 贴水率，允许为空；有限极端值原样保留 |

[返回数据集索引](../数据集索引.md)
