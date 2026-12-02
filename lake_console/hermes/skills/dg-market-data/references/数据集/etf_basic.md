<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# ETF 基础信息（`etf_basic`）

- 分类　基金与 ETF
- 来源　Tushare
- 单行粒度　ETF × 资料快照
- 中文检索词　ETF资料、ETF名单、ETF跟踪指数

快照 ID 标识实际快照。基金成立日、上市日和快照日期分别解释。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_etf_basic` | silver | 快照或固定文件 | 单文件 |

### `silver_etf_basic`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | 沪深场内 ETF 代码，后缀为 .SH 或 .SZ |
| `csname` | `VARCHAR` | ETF 中文简称，可为空 |
| `extname` | `VARCHAR` | ETF 扩位简称，可为空 |
| `cname` | `VARCHAR` | ETF 中文全称，可为空 |
| `index_code` | `VARCHAR` | 跟踪指数代码，可为空 |
| `index_name` | `VARCHAR` | 跟踪指数名称，可为空 |
| `setup_date` | `DATE` | 标准化设立日期，可为空 |
| `list_date` | `DATE` | 标准化上市日期，可为空 |
| `list_status` | `VARCHAR` | 上市状态，完整保留 L、P、D |
| `exchange` | `VARCHAR` | 沪深交易所代码 SH 或 SZ |
| `mgr_name` | `VARCHAR` | 管理人简称，可为空 |
| `custod_name` | `VARCHAR` | 托管人名称，可为空 |
| `mgt_fee` | `DECIMAL(12,6)` | 标准化管理费率，可为空 |
| `etf_type` | `VARCHAR` | ETF 类型，可为空 |

[返回数据集索引](../数据集索引.md)
