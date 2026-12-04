<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# ETF 份额规模（`etf_share_size`）

- 分类　基金与 ETF
- 来源　Tushare
- 单行粒度　ETF × 交易日的份额规模记录
- 中文检索词　ETF份额、ETF规模、ETF份额变化

份额变化可以与价格比较。来源未提供的份额不能视为零。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `raw_tushare_etf_share_size` | raw | 交易日 | 分区文件 |

### `raw_tushare_etf_share_size`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `trade_date` | `VARCHAR` | 交易日期 |
| `ts_code` | `VARCHAR` | ETF代码 |
| `etf_name` | `VARCHAR` | ETF名称 |
| `total_share` | `DECIMAL(24,6)` | 总份额（万份） |
| `total_size` | `DECIMAL(24,6)` | 总规模（万元） |
| `nav` | `DECIMAL(18,8)` | 单位净值（元/份） |
| `close` | `DECIMAL(18,8)` | 收盘价（元） |
| `exchange` | `VARCHAR` | 源交易所标签 |

[返回数据集索引](../数据集索引.md)
