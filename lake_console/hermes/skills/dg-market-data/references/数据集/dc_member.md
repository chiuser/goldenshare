<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 东方财富板块成分（`dc_member`）

- 分类　板块与行业
- 来源　东方财富（Tushare，历史经 DG 补录）
- 单行粒度　东方财富板块 × 成分证券 × 交易日
- 中文检索词　板块成分、概念成分股、板块有哪些股票、板块有哪些证券、行业成分股
- 业务键　`trade_date`、`ts_code`、`con_code`

ts_code 是板块代码，con_code 是成分证券代码。先按同日对应 dc_index.ts_code，再把 con_code 对到 daily.ts_code。没有股票日线的成员单列，原因用证券资料或停牌事实核验。登记历史起点为 2024-12-20。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_dc_member` | silver | 交易日 | 分区文件 |

### `silver_dc_member`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `trade_date` | `DATE` | 交易日 |
| `ts_code` | `VARCHAR` | 规范化东方财富板块代码 |
| `con_code` | `VARCHAR` | 规范化成分股票代码 |
| `name` | `VARCHAR` | 成分股票名称 |

[返回数据集索引](../数据集索引.md)
