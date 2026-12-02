<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 东方财富板块分类（`dc_index`）

- 分类　板块与行业
- 来源　东方财富（Tushare）
- 单行粒度　东方财富板块 × 交易日
- 中文检索词　东方财富板块、板块分类、板块代码、板块上涨家数、行业上涨家数、板块下跌家数、主题分类
- 业务键　`trade_date`、`ts_code`

按 idx_type 区分板块类型，level 是行业层级。total_mv 单位为万元，涨跌幅和换手率单位为百分比，up_num/down_num 为源端成分计数。源统计与使用 DG 股票日线按成分重算的统计范围应分别交代。登记历史起点为 2024-12-20，具体日期按查询核对。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_dc_index` | silver | 交易日 | 分区文件 |

### `silver_dc_index`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | 规范化东方财富板块代码 |
| `trade_date` | `DATE` | 交易日 |
| `name` | `VARCHAR` | 板块名称 |
| `leading` | `VARCHAR` | 领涨股票名称 |
| `leading_code` | `VARCHAR` | 领涨股票代码 |
| `pct_change` | `DOUBLE` | 板块涨跌幅，百分比 |
| `leading_pct` | `DOUBLE` | 领涨股票涨跌幅，百分比 |
| `total_mv` | `DOUBLE` | 板块总市值，万元 |
| `turnover_rate` | `DOUBLE` | 板块换手率，百分比 |
| `up_num` | `INTEGER` | 上涨家数 |
| `down_num` | `INTEGER` | 下跌家数 |
| `idx_type` | `VARCHAR` | 板块类型 |
| `level` | `VARCHAR` | 行业层级 |

[返回数据集索引](../数据集索引.md)
