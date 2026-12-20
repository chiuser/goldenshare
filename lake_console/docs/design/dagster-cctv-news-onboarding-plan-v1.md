# DG 新闻联播文字稿接入方案 v1

日期 2026-12-04。管理员已确认直接接入 Silver、三项独立实现、Prod 历史导入和日常文件检查。本方案只覆盖新闻联播文字稿（`cctv_news`），实施前需完成本数据集的 LLD、真实样本及执行授权。

## 目标与边界

把 Prod 已有的新闻联播文字稿快速导入 DG，并持续保存每天的文字稿。首批历史覆盖 **2020-01-01 至 2026-12-03**。起点来自前轮对 Prod 按日期索引的只读核验，截止日采用管理员更新后的口径。导入预检核对该范围实际日期，范围内缺日才查 Tushare。2017 年已有 Tushare 可用样本，首批范围以前的历史留待另行确认。

本数据集直接生成 Silver。Prod 已保存处理后的日期、标题和正文，适合直接导入。同一条链从 Tushare 收到日常数据时按下文规则处理。长期保存归一化后的段落数据，后续如需重建原始响应须重新向源端取数。现有 Prod 表、任务、视图和页面继续由各自入口提供服务。

新闻联播拥有独立的字段映射、历史入口、checkpoint、调度、锁、写入、检查和测试。其他新闻资产是否存在或是否成功都不影响它。Tushare 请求使用工程的 [TushareDownloader](../../orchestrator/src/orchestrator/tushare_download/download_api.py)，单独增加本接口的源契约和 HTTP 路由登记。DuckDB 连接、Prod 只读资源、资产目录和 run key 沿用工程现有入口。新闻业务逻辑留在本数据集内。

代码职责按数据集归属落在 `defs/assets`、`defs/jobs`、`defs/schedules`、`defs/checks`、`defs/io`、`defs/prod_db` 和 `defs/bootstrap`。文件名用 `cctv_news` 标识本数据集，LLD 定具体落点。共享目录仅登记本资产的名称、字段和分区，下载器注册本接口。日更、补缺和续跑共用本数据集内的规则。

## 资产事实和字段

| 项目 | 方案 |
| --- | --- |
| 数据集与资产 | `cctv_news` · 新闻联播文字稿 · `silver_cctv_news` |
| 归类和登记 | Silver，拟登记现有 Prod 业务域 `news` 对应的 DG 分类及资产组 `news`。本资产单列 Catalog、中文名和分区模型 |
| 日更与历史来源 | Tushare `cctv_news` 用于日更及指定缺日，Prod `raw_tushare.cctv_news` 用于已获准历史批次 |
| 时间分区 | 北京时间自然日，分区键 `YYYY-MM-DD`，由播出日期确定，含周末和节假日 |
| 正式文件 | `/Volumes/datasource/data_lake/silver/news/cctv_news/news_date=<YYYY-MM-DD>/part-000.parquet` |
| 日常入口 | `silver_cctv_news_update_job` · `silver_cctv_news_update_schedule` |
| 唯一资产检查 | `silver_cctv_news_file_exists_check`，登记为本资产唯一 blocking check，绑定同一日期分区。目录列 `news_date` 仅用于定位文件 |
| 写入与事件 | 同文件系统按日原子替换。正常运行依文件提交记录物化。历史文件验收与 Dagster 历史事件补录分别执行 |
| 资源和执行 | 本资产专有 staging、锁和进度。历史 Prod 只读，列式生成候选。文件检查只访问目标路径 |

| DG 文件字段 | 类型 | Prod 来源 | Tushare 来源及处理 |
| --- | --- | --- | --- |
| `date` | DATE，必填 | `date` | `date`，`YYYYMMDD` 解析为播出日期 |
| `title` | VARCHAR，必填 | `title` | `title`，去首尾空白 |
| `content` | VARCHAR，必填 | `content` | `content`，去首尾空白，保存段落正文 |
| `row_key_hash` | VARCHAR，必填 | DG 从前三列计算 | 与 Prod 导入路径使用同一计算 |

两种来源都先按上述口径得到日期、标题和正文，再把按固定顺序排列的三项编码为 UTF-8 JSON 数组并计算 SHA-256。日期在编码内使用 `YYYY-MM-DD`。同日同标题但正文不同的段落各自保存。Prod 的自增 ID 和抓取时间不参与身份。日期、标题或正文非法的行按 Prod 规则记录拒绝原因。候选字段或分区不符合合同则保留原文件，源异常不能登记为正常零行。稳定字段登记为 Dagster definition schema，样本读回关闭 Hive 目录列推断以检查物理字段。依据见 [Prod 数据集定义](../../../src/foundation/datasets/definitions/news.py)、[Prod 转换](../../../src/foundation/ingestion/row_transforms.py) 和 [源文档](../../../docs/sources/tushare/大模型语料/0154_新闻联播.md)。

## 历史导入、缺日处理和续跑

1. **盘点并冻结本次计划。** 只读取得获准日期范围内的日期集合和按日计数，区分 Prod 已有日期、已交付日期和待查缺日。冻结批次、字段规则版本、目标文件基线及每批允许的范围。首批闭区间共有 2,529 个自然日，按起止日期相差天数加一计算。计划以实查存在日期确定 Prod 覆盖，2,529 仅是同一范围最多可能的日期文件数。
2. **一次读一个有界范围。** 每批只用一次 Prod 只读事务，查询 `raw_tushare.cctv_news` 的 `date, title, content`，按日期索引筛选 `[起日, 结束日次日)`。使用服务端游标和受限 fetch batch 流式落到该次执行的 staging。每批完整读取后封存，已经封存的批次可重用。DuckDB 按日期批量去重并写日候选，避免逐日连接、逐行写盘和跨全历史长事务。 [公告历史源读取参考](../../orchestrator/src/orchestrator/defs/prod_db/anns_d.py)
3. **仅补日期集合之差。** 对 Prod 没有记录且未交付的日期，按日调用 Tushare，保存有效稿件。正常返回零行、源失败和权限问题分别记明原因，暂缺的日期保留在缺口清单。此前 Prod 和 Tushare 都未取得 2021-10-17 的稿件，下次执行仍按当前源结果判断。缺日保持缺文件，空文件不用于代替文字稿。
4. **验收后逐日交付。** 本批候选先全部核对字段、分区日期、去重后行数和必要读回。记录原目标指纹、候选指纹和待提交状态，对同一日期加写锁后，在相同文件系统执行 `os.replace()`，再登记交付依据。候选、锁、历史进度和日更进度均在 `cctv_news` 专用 staging 范围内。单日失败保留原目标和恢复证据。
5. **中断后按实际状态恢复。** 未封存的读取批次重新取数。封存后只重建未完成候选并提交未完成日期。若已经替换、进度尚未提交，核对正式文件与本次候选指纹一致后补记。目标指纹和计划不符时停止该日期，保留现有文件。最终按目录一次核对计划日期、成功交付日期和未补缺口，输出计数与缺口清单。

首批全范围正文读取、正式写湖和事件补录单独授权。历史文件通过后，按实际已交付日期集合登记历史 materialization 和同分区文件检查事件，预计各一条／已交付分区。缺口不报成功事件。历史审计使用集合差和有界抽样。 [DG 性能治理](dagster-data-pipeline-performance-governance.md) · [接入模板 §7A](../templates/dagster-dataset-onboarding-template.html#source-contract-budget)

## 每日更新和检查

每天北京时间 22:35 由独立 schedule 请求当天播出日，cron 为 `35 22 * * *`。按计划触发时间的北京时间日期计算目标，包含周末和节假日。Tushare 官网注明每天 22:30 更新，管理员确认 DG 在五分钟后取数。改动只涉及新闻联播调度、当天分区的可用性和 Catalog 的调度说明。 [Tushare 新闻联播接口](https://tushare.pro/document/2?doc_id=154) · [当天日更切换](dagster-cctv-news-onboarding-low-level-design-v1.md#10-当天日更切换)

每次只请求一个 `date`，显式取 `date, title, content`。公共下载器采用本数据集的单日契约。Prod 当前页大小为 400，Tushare MCP 说明写单次最多 100。前轮用 MCP 仅投影 `date`，2026-12-03 返回 12 段。DG 页大小和 `limit/offset` 结束依据以开发前真实样本为准。只有成功取完并提交文件后才记本次交付。同一天重跑按段落键合并，历史和日更同日期互斥。源返回零行时保留已有文件并记录本次源结果，目标缺文件时按缺口报告并留给指定日期补采。

**日常 asset check 只有目标 `part-000.parquet` 的文件存在性。** 不打开 Parquet，不读条数、字段或正文，不访问 Tushare 或 Prod。采集错误记在运行结果，候选提交前的结构核验属于写入过程。调度初始为 `STOPPED`，正式启用单独验收。

## 性能和验收

| 范围 | 可确定的执行量与待实测项 |
| --- | --- |
| Prod 历史 | 每批一个只读连接与有界范围读取，最终每个已交付日期一个文件。前轮 Prod 36,995 段、2,488 个有记录日期是截止 2026-10-24 的观测，更新后的行数用本数据集预检取得 |
| Tushare | 日更一个日期，历史补缺每个缺日一次逻辑请求，实际请求量等于各日期的分页及重试次数之和。正常零行、失败、满页边界分别测 |
| 正常与续跑预算 | 记录最慢批次的行数、字节、读取与写入耗时、峰值内存、spill 和最大暂存空间。续跑最多重读当前未封存批次，已封存结果复用。另测目标核对和最后目录集合对账成本 |
| 拒绝条件 | 样本测不出可靠范围或峰值超出批准预算时缩小批次。路径冲突、卷不可用或候选未通过写入验收时不提升。数字上限在本数据集 LLD 中按样本填定 |

最小验收覆盖同一日期双源段落重复、正文不同的同标题段落、合法日期与错分区、缺日补到和补不到、周末 22:35 取当天、文件存在/缺失、读取中断与原子替换后中断。使用真实来源获准样本核对字段和去重结果，用隔离 Lake 验证文件和续跑。完成该数据集的 LLD 和下载器登记回归、资产目录静态核验后，再按独立申请执行正式历史样本、全量历史、事件及启用。

2026-12-04 批准正式历史小样本。范围为 2021-10-16 至 2021-10-18 和 2026-12-03，共四天。使用缺日前后两天验收 Prod 导入，用 12 月 3 日核对双源去重键，缺日按执行时的 Tushare 响应决定是否交付。执行范围限本数据集的样本日文件与相应 staging 回执。 [小样本执行和验收记录](dagster-cctv-news-onboarding-low-level-design-v1.md#7-正式小样本验收)

2026-12-04 确认补齐 2020-01-01 至 2026-12-03 的新闻联播历史，授权按批只读 Prod 日期、标题和正文，并写入该数据集的正式 Silver。缺日由 Tushare 公共下载器重新核实。正式 Dagster 事件、调度和其他新闻数据集另行确认。 [正式历史执行和对账](dagster-cctv-news-onboarding-low-level-design-v1.md#8-正式历史补齐)

2026-12-04 确认补录已交付分区的历史 Dagster 事件，并核对新闻联播日更调度的启用条件。按正式 Silver 文件和交付回执只为 2,528 个有文件分区登记物化和文件存在检查事件。启用条件核对以正式 code location 和现行日更定义为准。 [事件补录和日更核对](dagster-cctv-news-onboarding-low-level-design-v1.md#9-历史事件补录和日更启用核对)

2026-12-05 北京时间 22:35，正式调度首次按新规则成功更新当天播出日。12 月 5 日正式日文件已生成，同次运行的文件存在检查通过。调度保持 `RUNNING`，新闻联播的 2021-10-17 历史缺口保留。 [首轮正式验收](dagster-cctv-news-onboarding-low-level-design-v1.md#首轮正式验收)

## 新闻联播文字稿的日报齐备判断

用本次播出日的有效采集与已提交日文件核验。日更原有文件检查补记目标物化，无物化仍报文件缺失。更新和齐备分别判断。现有日文件交付、调度及文件检查的通过条件不变。共用[日报方案](dagster-daily-data-audit-wealth-data-center-plan-v1.md#news-daily-coverage)和[验收范围](dagster-daily-data-audit-low-level-design-v1.md#news-daily-coverage)。
