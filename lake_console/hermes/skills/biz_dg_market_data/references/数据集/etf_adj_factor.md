<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# ETF 复权因子（`etf_adj_factor`）

- 分类　基金与 ETF
- 来源　Tushare
- 单行粒度　ETF × 交易日的复权因子
- 中文检索词　ETF复权因子、ETF复权

与 ETF 行情按基金代码和交易日关联。注明复权基准。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_etf_adj_factor` | silver | 交易日 | 分区文件 |

### `silver_etf_adj_factor`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | Tushare 基金代码；Raw 保留接口返回的全部代码 |
| `trade_date` | `DATE` | 交易日；Raw 为 YYYYMMDD 字符串，Silver 标准化为 DATE |
| `adj_factor` | `DOUBLE` | 基金复权因子，原样保留 |
| `discount_rate` | `DOUBLE` | 贴水率，允许为空；有限极端值原样保留 |

[返回数据集索引](../数据集索引.md)
