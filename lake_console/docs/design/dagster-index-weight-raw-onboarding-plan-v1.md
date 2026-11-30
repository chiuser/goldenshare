# DG 指数成分权重 Raw 接入方案 v1

更新日期 2026-11-30。阶段 1 已完成代码和隔离验收。此前已核验指定历史月份、下载器分页及 Prod 历史起点。正式样本和历史回补尚未执行，证据见配套 [LLD](dagster-index-weight-raw-low-level-design-v1.md)。

## 1. 目标和范围

在 DG 保存主要指数的原始成分批次和权重，供后续按历史行情日期选择当时可用的成分名单。本次交付只涵盖独立 Raw 资产、检查和运行入口，成分股涨跌统计、成分查询接口及页面接入另行设计。

首期使用现行 Wealth `majorIndices / CN_A` 中已核实的十只指数。DG 按本项目自己的版本化清单维护这十个代码及起始月，运行时由该清单生成待补分区。现有 DG 主要指数行情 seed 另有第十一条代码 `000680.SH`，该代码仍由已有行情专项管理。本次指数权重范围按下表确认。 [Wealth 名单](../../../src/biz/services/wealth/config/definitions/major_indices.cn_a.v1.json) · [DG 行情 seed](../../orchestrator/src/orchestrator/seeds/market/major_indices.cn_a.csv)

| 对象 | DG 起始月 | Tushare 已核对的批次 |
| --- | --- | --- |
| 上证综指 `000001.SH`、深证成指 `399001.SZ`、创业板指 `399006.SZ`、沪深 300 `000300.SH`、中证 500 `000905.SH`、中证 1000 `000852.SH`、上证 50 `000016.SH` | 2019-12，作为 2020 开年用的前置批次 | 七只均有 2019-12-31 和 2020-01-23 两批 |
| 科创 50 `000688.SH` | 2020-07 | 2020-07-31，50 行 |
| 北证 50 `899050.BJ` | 2022-11 | 2022-11-30，50 行 |
| 中证 A500 `000510.SH` | 2024-09 | 2024-09-30，500 行 |

2020 年开年可用的最新一批是 2019-12-31，按现有成分统计规则，批次日期须不晚于观察日。三只随后发布的指数从各自发布月开始，保留源端的实际批次日期。 [成分批次选择规则](../../../src/biz/queries/wealth/market/index_detail/index_detail_query.py#L117) · [科创 50 发布](https://www.sse.com.cn/market/sseindex/diclosure/c/c_20200619_5130634.shtml) · [北证 50 发布](https://www.bse.cn/notice/200013612.html) · [中证 A500 资料](https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/000510factsheet.pdf)

## 2. 来源和同步方式

- 直接请求 Tushare `index_weight`，至少 2,000 积分。每次指定一个 `index_code` 以及首月首日到末月月末的 `start_date/end_date`，显式传 `fields`、`limit`、`offset`。日常更新查一个自然月。历史对同一指数连续取最多 12 个自然月，页长 7,000，满页继续。沿用 Prod 按代码和区间取数的方式。 [Tushare 官网](https://tushare.pro/document/2?doc_id=96) · [Prod 请求构造](../../../src/foundation/ingestion/request_builders.py#L746)
- 权重是月度数据，Raw 保留 `index_code`、`con_code`、`trade_date`、`weight` 四列。使用 `(index_code, trade_date, con_code)` 唯一键。一个月有多批时全部保存。源端 2026 年 10 月的沪深 300 整月请求返回 10 月 30 日的 300 行，只查 10 月 31 日为空。Prod Raw 和 Serving 最早为 2025-12-31，沪深 300 最早为 2026-03-02。同步不能用推算的月末日期替换真实批次日期。 [Prod Raw 定义](../../../src/foundation/models/raw/raw_index_weight.py#L11)
- 2026 年 10 月十只共 5,283 行，各指数权重之和在 99.99 至 100.01，按源值保存。上证综指 2025 年 11 月至 2026 年 10 月实际取得 26,824 行，页数为 `7000 + 7000 + 7000 + 5824`，四列与独立分段查询一致。单月核验也覆盖了短页和满页续取。全年区间共发 4 次请求，按同样页长逐月取需 12 次。

## 3. Raw 交付和进度

每个指数月份写一份 Parquet。历史取齐整个区间后，按记录的真实 `trade_date` 分月核对代码、列和唯一键，在正式 Lake 外写逐月候选。单月正式作业复用已验证候选，发布时无需重复查 Tushare。空缺月份单列待核，各指数和各月份独立发布与续跑。

配置、目录、资产、作业、分区、检查、写入与验收均按本数据集独立推进。首期使用手动月更和按批回补。后续自动化的触发时刻需有月末到齐证据，并单独确认。

| 阶段 | 交付与通过条件 |
| --- | --- |
| 1. 独立 Raw 开发及隔离验收 | 在临时 DG 和 Lake 验证单月和年度窗口、跨年分月、同月两批、短页和满页续取、错指数与重复键、恢复及四列读回。验证发布历史候选时源请求为零。 |
| 2. 正式样本验收 | 经批准选 2019 年 12 月上证综指、2020 年 7 月科创 50、2022 年 11 月北证 50、2024 年 9 月中证 A500、2026 年 10 月中证 1000。逐单位对账完整字段、原始批次日期、逻辑页数、键、文件与检查，量出正式批次开销。 |
| 3. 分批正式补录 | 经批准，按清单为每只指数合并连续未完成月份，每个区间最多 12 个月。取齐后逐月交给原生作业发布。先验七只指数的 2019 年 12 月前置分区，期间允许同区间较新的月份一并准备。对账物理文件、事件和待核空月份后再推进后续区间。 |

阶段 2 之前要核验正式版本、队列、源凭据及同设备 staging。各阶段保持独立审批与证据，执行细节见 [LLD](dagster-index-weight-raw-low-level-design-v1.md)。[DG 接入模板](../templates/dagster-dataset-onboarding-template.html#source-contract-budget)
