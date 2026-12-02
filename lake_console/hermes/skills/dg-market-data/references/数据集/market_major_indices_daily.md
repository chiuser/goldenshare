<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 主要指数日线（`market_major_indices_daily`）

- 分类　指数资料与行情
- 来源　DG 指数日线汇总
- 单行粒度　主要指数 × 交易日
- 中文检索词　主要指数日线、主要指数涨跌、大盘指数表现

用于一组主要指数的同日横向比较。查具体指数的其他历史数据也可检索 index_daily。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `gold_market_major_indices_daily` | gold | 交易日 | 分区文件 |

### `gold_market_major_indices_daily`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `trade_date` | `DATE` | 交易日 |
| `rank` | `INTEGER` | 主要指数展示顺序，来自 seed 固定排序；历史早期可能不连续 |
| `ts_code` | `VARCHAR` | 指数代码 |
| `display_name` | `VARCHAR` | 指数展示名称 |
| `open` | `DOUBLE` | 当日开盘点位 |
| `high` | `DOUBLE` | 当日最高点位 |
| `low` | `DOUBLE` | 当日最低点位 |
| `close` | `DOUBLE` | 当日收盘点位 |
| `pre_close` | `DOUBLE` | 前一交易日收盘点位 |
| `change_amount` | `DOUBLE` | 收盘点位相对前收盘点位的变动值 |
| `pct_chg` | `DOUBLE` | 涨跌幅，百分比 |
| `vol` | `DOUBLE` | 成交量，沿用 silver_index_daily / Tushare 指数日线口径 |
| `amount` | `DOUBLE` | 成交额，沿用 silver_index_daily / Tushare 指数日线口径 |

[返回数据集索引](../数据集索引.md)
