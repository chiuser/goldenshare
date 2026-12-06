<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 每日涨跌停名单（`limit_list_d`）

- 分类　股票行情与复权
- 来源　Tushare
- 单行粒度　股票 × 交易日 × 事件类型
- 中文检索词　涨停名单、跌停名单、涨跌停名单、涨停股名单、跌停股名单、炸板、连板
- 业务键　`trade_date`、`ts_code`、`limit`

收盘封板统计以本名单为准。用 filters 对事件字段 limit 做 eq 筛选，U 为涨停、D 为跌停、Z 为炸板。查询返回字段 limit 与请求的顶层最大返回行数 limit 各有含义。来源不统计 ST 股票，报告注明覆盖范围。分区缺失或结果截断时保留缺口。历史数据已验收到 2026-12-04，之后以实际分区可用性为准。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_limit_list_d` | silver | 交易日 | 分区文件 |

### `silver_limit_list_d`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `trade_date` | `DATE` | 交易日 |
| `ts_code` | `VARCHAR` | 证券代码 |
| `industry` | `VARCHAR` | 源端所属行业 |
| `name` | `VARCHAR` | 证券名称 |
| `close` | `DECIMAL(18,4)` | 收盘价 |
| `pct_chg` | `DECIMAL(10,4)` | 涨跌幅 |
| `amount` | `DECIMAL(20,4)` | 成交额 |
| `limit_amount` | `DECIMAL(20,4)` | 板上成交金额 |
| `float_mv` | `DECIMAL(20,4)` | 流通市值 |
| `total_mv` | `DECIMAL(20,4)` | 总市值 |
| `turnover_ratio` | `DECIMAL(12,4)` | 换手率 |
| `fd_amount` | `DECIMAL(20,4)` | 封单金额 |
| `first_time` | `VARCHAR` | 首次封板时间 |
| `last_time` | `VARCHAR` | 最后封板时间 |
| `open_times` | `INTEGER` | 开板次数 |
| `up_stat` | `VARCHAR` | 涨停统计 |
| `limit_times` | `INTEGER` | 连续封板次数 |
| `limit` | `VARCHAR` | 事件类型 U/D/Z |
| `swing` | `DECIMAL(12,4)` | 振幅 |

[返回数据集索引](../数据集索引.md)
