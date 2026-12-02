<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 指数每日指标（`index_daily_basic`）

- 分类　指数资料与行情
- 来源　Tushare
- 单行粒度　支持指数 × 交易日的每日指标
- 中文检索词　指数估值、指数市盈率、指数市净率、指数换手率

源接口有指定指数范围。查不到某指数时先核对覆盖。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `raw_tushare_index_daily_basic` | raw | 交易日 | 分区文件 |

### `raw_tushare_index_daily_basic`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | 指数代码 |
| `trade_date` | `VARCHAR` | 交易日期 |
| `total_mv` | `DECIMAL(20,4)` | 总市值（元） |
| `float_mv` | `DECIMAL(20,4)` | 流通市值（元） |
| `total_share` | `DECIMAL(20,4)` | 总股本（股） |
| `float_share` | `DECIMAL(20,4)` | 流通股本（股） |
| `free_share` | `DECIMAL(20,4)` | 自由流通股本（股） |
| `turnover_rate` | `DECIMAL(12,4)` | 换手率 |
| `turnover_rate_f` | `DECIMAL(12,4)` | 自由流通股本口径换手率 |
| `pe` | `DECIMAL(18,4)` | 市盈率 |
| `pe_ttm` | `DECIMAL(18,4)` | 滚动市盈率 |
| `pb` | `DECIMAL(18,4)` | 市净率 |

[返回数据集索引](../数据集索引.md)
