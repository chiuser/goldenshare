<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 财富市场成交额快照（`wealth_market_turnover`）

- 分类　市场统计
- 来源　DG 市场成交额汇总
- 单行粒度　交易日的市场成交额统计
- 中文检索词　市场成交额、全市场成交额、两市成交额、市场缩量、市场放量

total_vol 单位为股，total_amount 单位为千元。type=stock、market=CN_A 为沪深北 A 股。收盘对比按交易日筛 build_status=READY，比较日固定同一个 freq，每日只取一条 latest_trade_time 到 15:00 的汇总。各 freq 分别统计同一市场，不累加。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `gold_wealth_market_turnover` | gold | 交易日 | 分区文件 |

### `gold_wealth_market_turnover`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `type` | `VARCHAR` | 主体类型，首期固定 stock |
| `market` | `VARCHAR` | 市场标识，首期固定 CN_A |
| `trade_date` | `DATE` | 交易日 |
| `freq` | `SMALLINT` | 分钟周期，支持 1/5/15/30/60 |
| `build_status` | `VARCHAR` | 构建状态，Lake 文件只保存 READY |
| `latest_trade_time` | `TIMESTAMP` | 该交易日该频度内最新分钟点 |
| `total_amount` | `DECIMAL(20,2)` | 全市场成交额，单位千元 |
| `total_vol` | `BIGINT` | 全市场成交量 |
| `security_count` | `INTEGER` | 参与统计证券数 |
| `source_row_count` | `BIGINT` | 参与汇总的 silver 行数 |
| `points_json` | `JSON` | 完整分钟点数组，按 trade_time 升序 |
| `build_version` | `VARCHAR` | 构建版本，首期固定 v1 |
| `built_at` | `TIMESTAMP WITH TIME ZONE` | 本次生成时间 |
| `build_note` | `VARCHAR` | 构建说明，正常为空 |

[返回数据集索引](../数据集索引.md)
