<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 指数月线行情（`index_monthly`）

- 分类　指数资料与行情
- 来源　DG 标准化
- 单行粒度　指数 × 月行情记录
- 中文检索词　指数月线、指数月K

DG 月分区对应逻辑窗口。按日期裁剪单一正式文件。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_index_monthly` | silver | 自然月 | 单文件 |

### `silver_index_monthly`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | 指数代码 |
| `period_start_date` | `DATE` | 自然周期首个开市日 |
| `trade_date` | `DATE` | 本根行情实际截至日 |
| `open` | `DECIMAL(18,4)` | 开盘点位 |
| `high` | `DECIMAL(18,4)` | 最高点位 |
| `low` | `DECIMAL(18,4)` | 最低点位 |
| `close` | `DECIMAL(18,4)` | 收盘点位 |
| `pre_close` | `DECIMAL(18,4)` | 窗口首日前收盘 |
| `change_amount` | `DECIMAL(18,4)` | 涨跌点位 |
| `pct_chg` | `DECIMAL(12,4)` | 涨跌幅百分数，1%为1.0000 |
| `vol` | `DECIMAL(20,6)` | 成交量，手 |
| `amount` | `DECIMAL(20,7)` | 成交额，千元 |

[返回数据集索引](../数据集索引.md)
