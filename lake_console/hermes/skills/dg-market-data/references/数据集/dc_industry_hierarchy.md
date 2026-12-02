<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 东方财富行业层级（`dc_industry_hierarchy`）

- 分类　板块与行业
- 来源　东方财富行业层级与 DG 维护
- 单行粒度　行业分类节点
- 中文检索词　东财行业层级、一级行业、二级行业、行业父节点

按 node 和 parent 字段确认层级。当前分类快照和历史成员表的交易日含义不同。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `silver_dc_industry_hierarchy` | silver | 快照或固定文件 | 单文件 |

### `silver_dc_industry_hierarchy`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `ts_code` | `VARCHAR` | 当前行业板块 BK 代码 |
| `name` | `VARCHAR` | 东方财富行业名称 |
| `industry_level` | `INTEGER` | 行业等级，允许值为 1、2、3 |
| `industry_level_name` | `VARCHAR` | 东方财富行业等级名称 |
| `parent_ts_code` | `VARCHAR` | 直接父级行业代码；一级行业为空 |
| `parent_name` | `VARCHAR` | 直接父级行业名称；一级行业为空 |
| `root_ts_code` | `VARCHAR` | 所属一级行业代码 |
| `root_name` | `VARCHAR` | 所属一级行业名称 |
| `hierarchy_path` | `VARCHAR` | 人类可读行业层级路径 |
| `is_leaf` | `BOOLEAN` | 是否为叶子行业 |
| `display_order` | `INTEGER` | 东财层级表展示顺序 |
| `baseline_version` | `VARCHAR` | 版本化行业层级 seed 版本 |
| `source_received_date` | `DATE` | 运营收到该版东财层级表的日期 |
| `code_reference_trade_date` | `DATE` | 补齐 BK 代码所用 dc_index 交易日 |

[返回数据集索引](../数据集索引.md)
