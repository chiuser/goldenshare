<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 股票基础信息（`stock_basic`）

- 分类　证券资料与交易日历
- 来源　Tushare
- 单行粒度　股票基础资料快照
- 中文检索词　股票资料、证券简称、上市日期

用于查当前基础资料。研究历史上市有效范围使用股票生命周期。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_stock_basic` | silver | 快照或固定文件 | 单文件 |

### `silver_stock_basic`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | 股票代码 |
| `symbol` | `VARCHAR` | 股票简称代码 |
| `name` | `VARCHAR` | 股票名称 |
| `area` | `VARCHAR` | 地域 |
| `industry` | `VARCHAR` | 所属行业 |
| `fullname` | `VARCHAR` | 股票全称 |
| `enname` | `VARCHAR` | 英文全称 |
| `cnspell` | `VARCHAR` | 拼音缩写 |
| `market` | `VARCHAR` | 市场类型 |
| `exchange` | `VARCHAR` | 交易所代码 |
| `curr_type` | `VARCHAR` | 交易货币 |
| `list_status` | `VARCHAR` | 上市状态；silver 层仅保留当前上市股票 |
| `list_date` | `DATE` | 上市日期 |
| `delist_date` | `DATE` | 退市生效日期；行情有效范围不含当日 |
| `is_hs` | `VARCHAR` | 沪深港通标识 |
| `act_name` | `VARCHAR` | 实控人名称 |
| `act_ent_type` | `VARCHAR` | 实控人企业性质 |

[返回数据集索引](../数据集索引.md)
