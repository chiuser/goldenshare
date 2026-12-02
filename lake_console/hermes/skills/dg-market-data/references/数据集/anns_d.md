<!-- 由 render_dataset_docs.py 生成。业务说明请编辑 datasets.toml。 -->
# 上市公司公告（`anns_d`）

- 分类　上市公司公告
- 来源　Tushare
- 单行粒度　上市公司公告记录
- 中文检索词　公司公告、上市公司公告、公告标题、公告日期

ann_date 为自然日，含非交易日。文件已生成且零行、文件缺失及有数据但筛选未命中是不同结果。公告 URL 和记录时间可空。

正式资产和字段合同。实际可用日期、标的及筛选范围以 MCP 详情和查询结果为准。

| 资产 | 数据层 | 分区含义 | 存储方式 |
| --- | --- | --- | --- |
| `raw_tushare_anns_d` | raw | 自然日 | 分区文件 |

### `raw_tushare_anns_d`

| 字段 | 类型 | 含义与单位 |
| --- | --- | --- |
| `ann_date` | `VARCHAR` | 源公告日期YYYYMMDD；用于自然日分区校验 |
| `ts_code` | `VARCHAR` | 源上市公司或债券代码；允许NULL |
| `name` | `VARCHAR` | 源名称；允许NULL |
| `title` | `VARCHAR` | 源公告标题；保留原值和NULL |
| `url` | `VARCHAR` | 源公告URL；允许NULL和空字符串 |
| `rec_time` | `VARCHAR` | 源发布时间文本；允许NULL，不转时区 |

[返回数据集索引](../数据集索引.md)
