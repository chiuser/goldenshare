# 七个 Tushare 资金流向数据集实施细则与 P0 收尾

> 2026-11-18同花顺两字段预检的内存检查修正已完成源码及隔离验收，157项回归通过，Raw更新sensor已恢复原RUNNING状态。执行、成本及验收见[第82.34节](#moneyflow-ths-precheck-memory-20261117)，对应[原方案第86.27节](dagster-moneyflow-tushare-onboarding-plan-v1.md#moneyflow-ths-precheck-memory-20261117)。本步先补文档再实施，尚未正式加载修复，未补数。

> 2026-11-16四日正式补数完成：四个Raw和四个自动Silver均完整成功，文件主审及独立审计通过，结果见[第82.33节](#moneyflow-ths-four-day-execution-20261116)。仍有源端缺码/NULL，已保存在各日Raw metadata；未重采11月10～13日、未手动Silver或调整队列。以下准备/排队状态保留当时时间边界。

> 2026-11-16 13:26复核：管理员已启动DG，代码位置、守护进程、两项资金流job/check及四个sensor正常，新股票范围说明已加载，具备提交四日正式补数的条件，见[第82.32节](#moneyflow-ths-live-readiness-20261116)。本次已提交第一步准备文档3792bb3eb，只做只读复核，未启动/重载服务或提交补数；以下11:08的停服结论保留为历史。

> 2026-11-16第一步准备完成：11月4、5、6、9日正式补数的执行、继续和验收已补齐，数据、代码及上游准备通过，见[第82.31节](#moneyflow-ths-four-day-recovery)。本机DG当前停止，下一步须恢复现有整套服务；daemon恢复后会继续评估原保存RUNNING的125个sensor及2个schedule，不能当成只重载同花顺。本步未启动服务或提交任务，四日尚未补好；以下运行和发布状态保留各自时间边界。

> 2026-11-16新增确认及开发完成：同花顺个股资金流向按目标日沪深A股范围忽略多余股票，不因多余代码整日失败；Sensor、Raw和两轮稳定性统一处理，见[第82.30节](#moneyflow-ths-extra-code-filter)。已先改文档，再完成开发、930项测试及独立审计，本轮改动随本次提交归档，未推送；本轮未执行正式重载或四日补数。第82.29节的失败记录保持，此前“仅过滤明确未上市股票、其它额外代码继续失败”的建议已被本次决定替代。

> 2026-11-16收尾进展：原七个资金流数据集P5三日自动功能验收及现行运行说明已完成，见[第74.9节](#moneyflow-p5-closeout-20261116)。另行执行的此前历史业务缺口补数中，11月11～13日Raw及自动Silver已成功，11月4、5、6、9日当时因来源多出未上市股票而失败；部分日期仍有缺码/NULL，不宣告历史数据全部补齐。失败及补数记录见[第82.29节](#moneyflow-ths-history-backfill-20261116)，后续确认的新规则及开发结果见第82.30节。24项仅为历史内存峰值未记录，与业务数据缺口无关；以下11月15日及更早状态保留为历史。

> 同花顺个股资金流向当前实施口径见[第82节](#moneyflow-ths-manual-gap-repair-decisions)及[原方案第86节](dagster-moneyflow-tushare-onboarding-plan-v1.md#moneyflow-ths-manual-gap-repair-decisions)。截至2026-11-15，阶段0.5准备、阶段1～5开发/验收及第六阶段正式切换、11月10日单日验收与独立审计均已完成。第五阶段已提交96625f804；第六阶段正式执行、页面及四sensor恢复结果见[第82.27节](#moneyflow-ths-stage-6-preparation)，结果随本次文档提交归档，未推送。新增每日指标共享代码隔离验收见[第82.28节](#moneyflow-ths-daily-basic-shared-acceptance)。本次不关闭原七资金流P5多真实交易日观察；已否决的通用补漏、防御和10日Silver轮询不作为待处理事项，历史章节按当时范围解释。

<a id="report-attachment-cleanup-20261103"></a>

> 2026-11-03附件清理：相关恢复请求/响应、轮询、旧脚本和测试输出等过程附件已删除；下文旧附件清单、数量、命令和裸路径保留为当时记录，不表示文件仍存在，也不要求重跑任务。保留说明及最终结果，具体范围见[清理LLD20.17](dagster-stk-mins-qfq-staging-write-plan-and-low-level-design.md#2017-其余恢复过程附件的清理2026-11-03)。

保留资金流最终结果：[49项最终验收](../../reports/moneyflow_p4_continuation_recovery_20261017/formal_recovery/49-final-acceptance.json)、[正式收尾](../../reports/moneyflow_p4_continuation_recovery_20261017/formal_recovery/closeout.json)。


> 2026-10-19修复：已删除七表成功旧日期每日重采分支，246项隔离回归通过。正式代码服务不可达且共享复权修改未验收，尚未加载本次修复；详见§75.5/原方案§80.1。

> 历史阶段状态（2026-10-18）：P0～P4开发、历史登记和49项接续完成，12类异常证据已整理，原7项补缺已验收并提交`cd89b4b04`。尚待P5至少3个不同真实交易日的自动采集验收（已验收0/3）及最终交付。本机后台DG已按管理员要求停止，等待管理员手动启动；持久化sensor开关未改变。当前剩余事项及真实交易日验收安排见§74/原方案§79；代码清退已按§73.19完成并提交`b9c91390`。09:02只读检查DG未运行，等待管理员手动启动。

日期：2026-10-06；最近整理：2026-10-18。§1的影响面描述和§2～71的设计、实现与执行结果保留各阶段记录；其中“未实现”“待后续”“尚未提交”等均有当时的时间边界，不能越过后续验收当作当前状态。P4最终结果见§70.27.7/70.28，异常证据见§70.29.6，7项补缺结果见§71.16，当前收尾见§72。

历史启用验收（2026-10-17 23:37；服务启停现状见§72）：数据接续49/49及21个sensor实际RUNNING均已验收，21次真实首次tick正常SKIPPED，98文件/49来源收据/100原生任务保持，P4关闭。当时尚待P5真实自动日更及异常/修订证据。异常证据后已按§70.29.6整理完成，真实交易日观察仍待，不能提前关闭整体接入。

历史状态（2026-10-13 14:11）：上次执行记录和两份文档已提交cdfed8af，未推送。另一项历史复权因子开发仍在进行，DG共用检查及分钟指标代码有未提交修改，代码尚未稳定，见§68.4。10-08大盘尚未登记、运行或生成文件；21个自动更新触发器继续关闭，一次只跑一个资金流任务的设置保持。管理员“现在执行”的时间许可保留，待另一项开发完成并核对实际代码后继续。P4整体和P5未完成。

## 1. 硬口径和影响面

七表22点等原基线不直接代表本次单数据集的新设计。同花顺个股本轮20点、源端缺失上限、两个metadata和手动补数的例外统一见第82节；实际代码仍须单独核对。

七个接口分别构成七个独立数据集；每个有独立 Raw/Silver、分区、job、sensor、check、checkpoint 和来源证明。全部只取 Tushare；历史以 Prod raw_tushare 为基线，未来由 DG 请求 Tushare。不引入 BIYING、融合、Prod日更就绪门禁、证券池裁剪或派生资金值。配额已满足；22:00登记当天分区、上海时区、正式SSE日历、不把登记等同采集成功。

当前调用链为资源→有界分页→writer→文件check→asset/job→sensor/catalog。CodeGraph explore命中了分页会话及BSE调用，但结果混入同名符号；已直接核验 resources.py、tushare_request_policy.py、duckdb_connection.py、cn_a_trade_day_sensor.py、dc_board_partition_sensor.py。现有无时钟门禁的calendar-only helper不能直接满足22:00；使用有same_day_register_start参数的注册helper，限定本次七个注册器，不改变既有注册器。

改动落点沿用原方案§12，并按数据集拆分模块。moneyflow_mkt_dc已完成资产、sensor及历史event执行器代码和隔离验收，两日样本及全量正式历史事件登记已通过；moneyflow_ind_ths已完成资产/check/job/catalog、三个STOPPED sensor、只读历史预演、可恢复事件执行器和冻结清单，两日及全量正式历史登记均已通过；moneyflow_cnt_ths与moneyflow_ind_dc全量历史登记也已关闭；moneyflow_dc独立资产/check/job/catalog及隔离验收已通过，三个STOPPED sensor、readiness及历史只读预演已通过；可恢复登记执行器和冻结清单、两日及全量正式历史登记均已通过；moneyflow_ths独立资产/check/job/catalog、sensor/readiness、执行器及全量正式历史登记已通过；moneyflow独立定义、三个STOPPED sensor/readiness和4067日只读预演已通过，本表正式登记执行器、两日及4067日全量历史登记也已完成，见§61～63.3。生产DatasetDefinition/request builder、Web/API、其他资产消费者均不改变。无子系统边界或依赖矩阵变更。

## 2. 日更完成、异常与修订

本节原规则中，已成功日期每日复核的安排已由第75节取消。本次同花顺个股的源端覆盖、日期及接续变更以第82节为准；同花顺个股本轮已确认彻底移除原20%历史行数阻断，当前源码尚未修改；其它数据集不扩大调整。

1. 每次执行单位=一个数据集×一个交易日。显式trade_date和合同fields，分页2000、offset递增；短页结束，恰好2000行必须继续请求结束页。日期错、缺字段、非法精度、重复键均停止，不能截断或静默去重。单轮业务行数≤20000；两轮行数不相加作为业务行数。
2. DC板块同一轮依次请求行业/概念/地域；未来日更每类均须非空并完整结束。历史只验证冻结的实际分类集合，不套三类规则。其余六接口非空；大盘恰好1行。带schema的空响应标记source_pending，不发布空文件或成功check；无schema是错误，不能转成空。
3. 第1轮全量业务数据持久化到候选；从最后一页完成起间隔60秒再读取第2轮，规范化后的key/业务字段摘要相同才通过source_stable。两轮共享64次请求、300秒预算，包含分类、间隔和重试。间隔是观测方法，不是源端最终性保证；成熟历史样本不能证明未来盘后从不修订。
4. 空结果/两轮不同/暂时网络错误可由下一tick重采；同日自动最多6次attempt，之后等待运营复核。分页或schema/身份/精度错误直接阻断，不重复盲试。既有暂时错误分类和有限退避复用，最多3次重试，最小请求间隔1秒；认证或契约错误不重试。已核对现有SDK 1.4.29客户端默认timeout=30秒，复用该资源不修改其他消费者；每页前检查剩余总预算，不足一个请求超时预算不领取新页。实测脚本的20秒只是本轮探测设置。
5. 数量异常是诊断而非全市场证明：与前5个已通过日期行数中位数比较，下降超过20%进入人工复核；前5日不足使用09-30已验证基线。DC板块按类比较。上升不因数量变化删行；仅执行最大行数和身份/schema规则。运营不能凭一个任意宽松开关放绿，须留下来源证据并修正规则/合同后重新检查。无需额外股票池/板块目录资产依赖。
6. 每日22:00之后，注册器首次tick登记当日；600秒是最小评估间隔，不保证墙钟22:00:00完成。停机恢复从正式日历补遗漏登记；登记不请求源站。更新sensor最近10个expected交易日、每tick最多1run，优先当天、再未完成日期；已成功Raw不因到期而重采，有active run则不重复。超过10日的未接续日期进入明确历史接续计划，不被热窗口吞掉。
7. 已成功Raw每日重采安排已由第75节取消，现行选择器跳过已ready的Raw。本次同花顺个股也不增加metadata驱动的自动回查，补数由管理员手动选择日期；内容相同且Silver已处理时跳过重复生成。历史Raw成功到Silver的接续按第82节，不以最近10日或22点限制。运营修复与自动writer互斥，不能靠run_key证明物理文件唯一writer。
8. 文件合同成功仅证明“显式请求已完整结束、观测稳定、存储合约通过”，不宣称源站涵盖全部证券。既有低覆盖样本证明不能用当前上市集合做全历史完整门禁。materialization和check记录来源行数、请求/分页/分类、两轮时间/hash、校验结果及更新身份；metadata使用既有builder和goldenshare命名空间。源修订的具体更新值只由源取得，不计算还原。

## 3. 截止、缺口及历史来源

七数据集此次规划C_d均固定2026-09-30，起点见下方卡片；不把执行日变动自动纳入已冻结历史计划。MCP SSE日历2026-10-01..12确认首个后续交易日2026-10-08。P3执行前重新读取范围内计数/hash，变化日期批次停止并保留证据，重新冻结后再读；C_d仍不自动漂移。P5开始时取(C_d,切换日]的expected日期减已就绪日期作为明确接续集合，先登记/补采全差集，再进入最近10日自动热窗口。

历史忠实复制Prod已有记录。已知11个整日缺口：5个源端仍不可取得，按管理员决定接受且不造空成功；6个源端可取得共10968条，另DC2026-05-19缺3143键。共14111个缺键列在收尾JSON，不自动混入Prod-only bootstrap。正式历史补录需要单独列精确日期/键/来源/行数并批准；P0不是补录执行授权。

DC2026-05-19：Prod2812、源5955，无Prod独有键；212个已有键的值不同。主要close211、pct_change173，少量资金字段；不能据此推断原因是复权或源修订。保持Prod基线并保留两侧值证据，不自动覆盖。补“缺键”和修“已有值”是两个独立执行范围，P3前对补录范围取得批准。

THS2024-12-19/20/23：源/Prod均2行，所有选定字段一致，忠实迁移并说明低覆盖。普通moneyflow2010-01-04/03-30分别834/830行，源/Prod逐键逐字段一致，不按今天证券数量补造。其余历史日期只证明冻结来源计数/键唯一，不声称逐证券源覆盖全量审计已做。

## 4. 日期批次、直接生成候选与预算（当前方案）

七表统一按日期批次读取：单个dataset、明确日期集合、年内最多20个交易日且合计最多100000行。来源读取unit、候选生成unit和复核unit采用同一日期集合；按日期/本数据集业务键排序，不以代码边界续跑。只读入口沿用现行psql脚本，每次一个短只读事务，SQL超时120秒。来源COPY在内存接收后直接生成每天的Raw/Silver候选，不保存来源CSV，不生成跨日期Parquet spool，不进行二次重分区。完整实现步骤见§19。

按P0逐日计数重新计算，日期批次共423个，普通moneyflow由旧141个代码块改为217个日期批次。初采和独立复核共846个读取事务，计划统计最多14个事务时连接基线860次；每事务按BEGIN/SET/读取/ROLLBACK四条语句计，读取3384条加统计56条，语句基线3440条。上述不含失败重试/恢复；新APPLY计划需冻结总尝试数、SQL/连接预算并持续扣账，不能重置累计时间。它们是旧计数样本上的规划值，正式执行前刷新来源统计并重新冻结。

使用既有connect_configured_duckdb和DuckDBConnectionSettings的局部profile：512MB、1线程、existing_no_spill、临时目录为当前staging操作目录、有效spill上限0B，禁止扩展下载；实际RSS上限768MiB。COPY按64KiB字节块接收，一次内存传输缓冲≤32MiB，先释放初采解析缓冲/关系，再开始复核，禁止两轮全批业务数据同时常驻Python或积攒全年数据。超过字节/行数/RSS上限时停止并保留已有候选，不落CSV或启用spill兜底。

空间预算仍为七表操作合计新增占用≤32GiB、首次准入空闲≥64GiB，包含每日两层候选、正式新增输出、失败现场和控制文件；来源CSV和spool文件数均为0。staging与正式路径必须同st_dev。恢复检查待完成批次空间并计入已有文件，不自动清理现场。原8GiB来源CSV和65536个spool文件预算退役，不能转换成额外可用空间。

累计总执行预算保留12小时，单次读取及单批转换各120秒，提升/事件最多100日期一批。846次读取均耗尽120秒的算术上限为28.2小时，说明必须以实际日期查询吞吐验证12小时准入，不能靠单次超时掩盖总预算。旧代码块22.673秒、53/80/160分钟及3～6小时估算不用于新路线。当前全历史耗时暂无法估算；新样本超预算则停止重新评估，不切回代码块，不擅自加索引或放宽限制。

checkpoint记录新路线版本、dataset、截止日、plan/schema/count hash、日期批次ID和明确日期集合、逐日来源证明、阶段、文件path/hash/rows、完成量/总量、累计时间/SQL/连接/字节和最后更新时间。没有after_key/through_key/last_key或spool阶段。候选生成、复核、逐文件提升分别记录；os.replace只承诺单文件原子性。事件补录仍在物理文件对账通过后另行批准，历史check事件默认最近20日/层、最多280，其余日期保留物理证据。

以下为P0计数证据重算的日期路线计划，不是当前Prod刷新或新路线性能实测。两层Parquet大小沿用单日样本外推，仅作空间参考；生成时仍逐文件计量。

| 数据集 | 行数/日期 | 日期批次=读/生成unit | 最大批行数 | 最大单日行数 | 正式两层文件 | 两层Parquet估算MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `moneyflow` | 14,089,300/4067 | 217 | 99,839 | 5,572 | 8134 | 2610.1 |
| `moneyflow_cnt_ths` | 192,009/495 | 26 | 7,890 | 395 | 990 | 22.9 |
| `moneyflow_dc` | 4,278,673/739 | 46 | 99,888 | 6,106 | 1478 | 542.0 |
| `moneyflow_ind_dc` | 364,012/739 | 40 | 20,620 | 1,031 | 1478 | 64.0 |
| `moneyflow_ind_ths` | 44,460/494 | 26 | 1,800 | 90 | 988 | 7.6 |
| `moneyflow_mkt_dc` | 839/839 | 44 | 20 | 1 | 1678 | 4.2 |
| `moneyflow_ths` | 2,191,645/431 | 24 | 99,070 | 5,222 | 862 | 272.2 |
| 合计 | 21,160,938/7804 | 423 | ≤100,000 | — | 15,608 | 3523.0 |

## 5. 配置审计与实现/测试落点

上述是已批准运行预算；当前历史常量/消费者尚待按§19迁移，统一集中于defs/run_contracts/moneyflow.py，无运营可编辑宽松开关，无新增env/数据库配置。消费者为request adapter、writer、bootstrap planner、check、七对sensor；代码发布/reload后生效，实际参数/预算/超限reason写入运行metadata。TUSHARE_TOKEN继续既有env，SDK1.4.29和现DG endpoint为实測基线；不打印token、不切换Prod凭据。历史C_d/来源hash仅属于冻结manifest，执行必须校验manifest，不从cursor猜来源阶段。目录沿用paths.py，正式raw/silver和独立staging，不用旧湖。

日更客户端使用既有资源身份与token、既有30秒请求超时；预算会话复用BoundedCodePageRequestSession.execute_pages并consume_page/retain_rows=False。金额优先保留十进制表示，禁止pandas固定15位序列化伪差异；不静默round。资源返回数值到Decimal(str(value))的合法性及不可表达整数/精度负例须在P1证明；若需要改共享resource合同，先完成全部query消费者审计再实施，本LLD不授予无审计共享修改。

| 硬口径 | 实现点（待开发） | 正反验证（待P1/P2） |
| --- | --- | --- |
| 七个独立身份，非一数据集七来源 | contracts、partitions、assets、jobs、catalog、sensor | 14资产/7分区合同；某数据集失败不得串改其他状态 |
| fields/date/分页及三分类 | source_readiness/moneyflow.py、Raw writer、bounded session | 短页/满页后结束页；缺scope/重复/错日/64次或300秒超限失败 |
| 十进制/schema/NULL/单位保真 | asset_column_schemas、Raw/Silver writers/checks | 真样本逐字段读回；浮点尾数/非法精度/NULL变0负例 |
| 22:00及日历权威 | partitions、moneyflow sensors、time-gated注册helper | 21:59不登记当日、22:00可登记、节假日不登记、停机漏日补登记；禁止无门禁calendar-only复用 |
| 60秒两轮稳定及异常/修订 | source collector、check、update cursor | 两轮一致/不一致/空/error；旧hash不重写、新hash推进对应Silver；不把稳定当全证券完整 |
| 不访问Prod日更/Ops池/其他源 | Raw source、job selection | fakeclient请求白名单/负向静态扫描；只含本数据集Raw或Silver选择 |
| 有界bootstrap、恢复和原子文件 | bootstrap planner/file/event模块 | 取消/退出/恢复/幂等/冲突/不同st_dev；文件失败不得绿事件；P3真实小样本再验收 |
| sensor热路径与唯一writer | guard、bounded batch readiness、统一run_key/cursor builder | ≤10日/1run、active互斥、cursor≤8KiB、无全历史深扫；未绿Raw不得触发Silver |

不新增通用状态数据库或summary资产；运行状态用现有run/check/materialization/cursor。P1不注册正式分区、写正式Lake/事件、执行job或启用sensor。测试模块按tests/test_moneyflow_{d}.py逐数据集开发，fixture隔离；共享纯合同/分页测试限定资金流消费者。测试不能访问正式instance/token/Lake。

## 6. 七张逐数据集 7A 实施卡

每张卡与原方案§4显式字段顺序联合使用。无对象池；运营输入为单日/明确日期范围，日期范围在planner展开为日unit，不将ts_code/content_type/limit/offset暴露为任意运营过滤。Raw/Silver字段同名，不添加业务派生；日期唯一类型变更。所有业务列可空性按真实Prod列记录；关键身份必须非空，DC板块ts_code允许空。字段描述必须沿源文档标注原单位，definition schema是稳定事实，运行观察schema不能替代。

### `moneyflow`

- 来源：Prod `raw_tushare.moneyflow`（只读bootstrap）/ Tushare `moneyflow`（日更）；起点2010-01-04、C_d=2026-09-30；4067日期、14,089,300行，整日缺口无。唯一键 `trade_date+ts_code`；金额单位万元/量手，负值/NULL不重算或补0。
- 定义：`raw_tushare_moneyflow`、`silver_moneyflow`；专属分区`cn_a_moneyflow_trade_days`；job分别`raw_tushare_moneyflow_update_job`、`silver_moneyflow_update_job`，更新sensor分别为job名加`_sensor`，注册器`cn_a_moneyflow_trade_day_sensor`；check分别`raw_tushare_moneyflow_file_contract_check`、`silver_moneyflow_standardization_check`。
- 路径：`raw/tushare/moneyflow/trade_date=YYYY-MM-DD/part-000.parquet`和`silver/moneyflow/moneyflow/trade_date=YYYY-MM-DD/part-000.parquet`；run候选位于`data_lake_staging/moneyflow/<operation_id>/moneyflow`。Silver仅依赖本Raw。
- 请求：显式全部下表字段；单日trade_date、limit2000、offset0起，不按代码展开；实际09-30每轮3请求/5572行，日更两轮最多64次/300秒/每轮20000行，空不成功。默认/显式/关键字段、无参数/对象/点/区间/分页样本见P0证据对应api条目，不以近期无参响应替代全历史。
- 7A实测：源/归一化/Raw/Silver读回均5572行，reject0、差异0；CSV856108字节、Raw541201、Silver541177；隔离转换0.3281秒。当前bootstrap为217日期批次/8134正式文件；旧141代码块路线已退役；只读事务/512MB/0spill/20日期及100000行边界见§4。失败最小重跑源unit或单日候选，checkpoint按实际文件；P3才验证正式提升和中断恢复。

| 字段（原顺序） | Prod类型/可空 | Raw物理类型 | Silver物理类型 | 转换与消费者 |
| --- | --- | --- | --- | --- |
| `ts_code` | VARCHAR/NO | VARCHAR | VARCHAR | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `trade_date` | DATE/NO | VARCHAR | DATE | YYYYMMDD→DATE；分区日一致；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_sm_vol` | BIGINT/YES | BIGINT | BIGINT | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_sm_amount` | DECIMAL(20,4)/YES | DECIMAL(20,4) | DECIMAL(20,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `sell_sm_vol` | BIGINT/YES | BIGINT | BIGINT | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `sell_sm_amount` | DECIMAL(20,4)/YES | DECIMAL(20,4) | DECIMAL(20,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_md_vol` | BIGINT/YES | BIGINT | BIGINT | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_md_amount` | DECIMAL(20,4)/YES | DECIMAL(20,4) | DECIMAL(20,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `sell_md_vol` | BIGINT/YES | BIGINT | BIGINT | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `sell_md_amount` | DECIMAL(20,4)/YES | DECIMAL(20,4) | DECIMAL(20,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_lg_vol` | BIGINT/YES | BIGINT | BIGINT | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_lg_amount` | DECIMAL(20,4)/YES | DECIMAL(20,4) | DECIMAL(20,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `sell_lg_vol` | BIGINT/YES | BIGINT | BIGINT | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `sell_lg_amount` | DECIMAL(20,4)/YES | DECIMAL(20,4) | DECIMAL(20,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_elg_vol` | BIGINT/YES | BIGINT | BIGINT | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_elg_amount` | DECIMAL(20,4)/YES | DECIMAL(20,4) | DECIMAL(20,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `sell_elg_vol` | BIGINT/YES | BIGINT | BIGINT | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `sell_elg_amount` | DECIMAL(20,4)/YES | DECIMAL(20,4) | DECIMAL(20,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `net_mf_vol` | BIGINT/YES | BIGINT | BIGINT | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `net_mf_amount` | DECIMAL(20,4)/YES | DECIMAL(20,4) | DECIMAL(20,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |

### `moneyflow_cnt_ths`

- 来源：Prod `raw_tushare.moneyflow_cnt_ths`（只读bootstrap）/ Tushare `moneyflow_cnt_ths`（日更）；起点2024-09-10、C_d=2026-09-30；495日期、192,009行，整日缺口2024-11-04, 2025-01-20, 2026-07-09。唯一键 `trade_date+ts_code`；金额单位亿元，负值/NULL不重算或补0。
- 定义：`raw_tushare_moneyflow_cnt_ths`、`silver_moneyflow_cnt_ths`；专属分区`cn_a_moneyflow_cnt_ths_trade_days`；job分别`raw_tushare_moneyflow_cnt_ths_update_job`、`silver_moneyflow_cnt_ths_update_job`，更新sensor分别为job名加`_sensor`，注册器`cn_a_moneyflow_cnt_ths_trade_day_sensor`；check分别`raw_tushare_moneyflow_cnt_ths_file_contract_check`、`silver_moneyflow_cnt_ths_standardization_check`。
- 路径：`raw/tushare/moneyflow_cnt_ths/trade_date=YYYY-MM-DD/part-000.parquet`和`silver/moneyflow/moneyflow_cnt_ths/trade_date=YYYY-MM-DD/part-000.parquet`；run候选位于`data_lake_staging/moneyflow/<operation_id>/moneyflow_cnt_ths`。Silver仅依赖本Raw。
- 请求：显式全部下表字段；单日trade_date、limit2000、offset0起，不按代码展开；实际09-30每轮1请求/387行，日更两轮最多64次/300秒/每轮20000行，空不成功。默认/显式/关键字段、无参数/对象/点/区间/分页样本见P0证据对应api条目，不以近期无参响应替代全历史。
- 7A实测：源/归一化/Raw/Silver读回均387行，reject0、差异0；CSV41312字节、Raw24197、Silver24173；隔离转换0.0105秒。bootstrap 26导出unit/26写窗口/990正式文件；只读事务/512MB/0spill/20日期及100000行边界见§4。失败最小重跑源unit或单日候选，checkpoint按实际文件；P3才验证正式提升和中断恢复。

| 字段（原顺序） | Prod类型/可空 | Raw物理类型 | Silver物理类型 | 转换与消费者 |
| --- | --- | --- | --- | --- |
| `trade_date` | DATE/NO | VARCHAR | DATE | YYYYMMDD→DATE；分区日一致；Raw/Silver writer与check，暂无新增业务消费者 |
| `ts_code` | VARCHAR/NO | VARCHAR | VARCHAR | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `name` | VARCHAR/YES | VARCHAR | VARCHAR | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `lead_stock` | VARCHAR/YES | VARCHAR | VARCHAR | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `close_price` | DECIMAL(18,4)/YES | DECIMAL(18,4) | DECIMAL(18,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `pct_change` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `industry_index` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `company_num` | INTEGER/YES | INTEGER | INTEGER | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `pct_change_stock` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `net_buy_amount` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `net_sell_amount` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `net_amount` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |

### `moneyflow_dc`

- 来源：Prod `raw_tushare.moneyflow_dc`（只读bootstrap）/ Tushare `moneyflow_dc`（日更）；起点2023-09-11、C_d=2026-09-30；739日期、4,278,673行，整日缺口2023-11-22。唯一键 `trade_date+ts_code`；金额单位万元，负值/NULL不重算或补0。
- 定义：`raw_tushare_moneyflow_dc`、`silver_moneyflow_dc`；专属分区`cn_a_moneyflow_dc_trade_days`；job分别`raw_tushare_moneyflow_dc_update_job`、`silver_moneyflow_dc_update_job`，更新sensor分别为job名加`_sensor`，注册器`cn_a_moneyflow_dc_trade_day_sensor`；check分别`raw_tushare_moneyflow_dc_file_contract_check`、`silver_moneyflow_dc_standardization_check`。
- 路径：`raw/tushare/moneyflow_dc/trade_date=YYYY-MM-DD/part-000.parquet`和`silver/moneyflow/moneyflow_dc/trade_date=YYYY-MM-DD/part-000.parquet`；run候选位于`data_lake_staging/moneyflow/<operation_id>/moneyflow_dc`。Silver仅依赖本Raw。
- 请求：显式全部下表字段；单日trade_date、limit2000、offset0起，不按代码展开；实际09-30每轮4请求/6024行，日更两轮最多64次/300秒/每轮20000行，空不成功。默认/显式/关键字段、无参数/对象/点/区间/分页样本见P0证据对应api条目，不以近期无参响应替代全历史。
- 7A实测：源/归一化/Raw/Silver读回均6024行，reject0、差异0；CSV786991字节、Raw400078、Silver400054；隔离转换0.0537秒。bootstrap 46导出unit/46写窗口/1478正式文件；只读事务/512MB/0spill/20日期及100000行边界见§4。失败最小重跑源unit或单日候选，checkpoint按实际文件；P3才验证正式提升和中断恢复。

| 字段（原顺序） | Prod类型/可空 | Raw物理类型 | Silver物理类型 | 转换与消费者 |
| --- | --- | --- | --- | --- |
| `trade_date` | DATE/NO | VARCHAR | DATE | YYYYMMDD→DATE；分区日一致；Raw/Silver writer与check，暂无新增业务消费者 |
| `ts_code` | VARCHAR/NO | VARCHAR | VARCHAR | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `name` | VARCHAR/YES | VARCHAR | VARCHAR | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `pct_change` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `close` | DECIMAL(18,4)/YES | DECIMAL(18,4) | DECIMAL(18,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `net_amount` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `net_amount_rate` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_elg_amount` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_elg_amount_rate` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_lg_amount` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_lg_amount_rate` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_md_amount` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_md_amount_rate` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_sm_amount` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_sm_amount_rate` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |

### `moneyflow_ind_dc`

- 来源：Prod `raw_tushare.moneyflow_ind_dc`（只读bootstrap）/ Tushare `moneyflow_ind_dc`（日更）；起点2023-09-12、C_d=2026-09-30；739日期、364,012行，整日缺口无。唯一键 `trade_date+content_type+name`；金额单位元，负值/NULL不重算或补0。
- 定义：`raw_tushare_moneyflow_ind_dc`、`silver_moneyflow_ind_dc`；专属分区`cn_a_moneyflow_ind_dc_trade_days`；job分别`raw_tushare_moneyflow_ind_dc_update_job`、`silver_moneyflow_ind_dc_update_job`，更新sensor分别为job名加`_sensor`，注册器`cn_a_moneyflow_ind_dc_trade_day_sensor`；check分别`raw_tushare_moneyflow_ind_dc_file_contract_check`、`silver_moneyflow_ind_dc_standardization_check`。
- 路径：`raw/tushare/moneyflow_ind_dc/trade_date=YYYY-MM-DD/part-000.parquet`和`silver/moneyflow/moneyflow_ind_dc/trade_date=YYYY-MM-DD/part-000.parquet`；run候选位于`data_lake_staging/moneyflow/<operation_id>/moneyflow_ind_dc`。Silver仅依赖本Raw。
- 请求：显式全部下表字段；单日trade_date、limit2000、offset0起，三分类fan-out，每类非空；实际09-30每轮3请求/1031行，日更两轮最多64次/300秒/每轮20000行，空不成功。默认/显式/关键字段、无参数/对象/点/区间/分页样本见P0证据对应api条目，不以近期无参响应替代全历史。
- 7A实测：源/归一化/Raw/Silver读回均1031行，reject0、差异0；CSV191269字节、Raw95067、Silver95043；隔离转换0.0346秒。bootstrap 40导出unit/40写窗口/1478正式文件；只读事务/512MB/0spill/20日期及100000行边界见§4。失败最小重跑源unit或单日候选，checkpoint按实际文件；P3才验证正式提升和中断恢复。

| 字段（原顺序） | Prod类型/可空 | Raw物理类型 | Silver物理类型 | 转换与消费者 |
| --- | --- | --- | --- | --- |
| `trade_date` | DATE/NO | VARCHAR | DATE | YYYYMMDD→DATE；分区日一致；Raw/Silver writer与check，暂无新增业务消费者 |
| `content_type` | VARCHAR/NO | VARCHAR | VARCHAR | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `ts_code` | VARCHAR/YES | VARCHAR | VARCHAR | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `name` | VARCHAR/NO | VARCHAR | VARCHAR | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `pct_change` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `close` | DECIMAL(18,4)/YES | DECIMAL(18,4) | DECIMAL(18,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `net_amount` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `net_amount_rate` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_elg_amount` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_elg_amount_rate` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_lg_amount` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_lg_amount_rate` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_md_amount` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_md_amount_rate` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_sm_amount` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_sm_amount_rate` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_sm_amount_stock` | VARCHAR/YES | VARCHAR | VARCHAR | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `rank` | INTEGER/YES | INTEGER | INTEGER | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |

### `moneyflow_ind_ths`

- 来源：Prod `raw_tushare.moneyflow_ind_ths`（只读bootstrap）/ Tushare `moneyflow_ind_ths`（日更）；起点2024-09-10、C_d=2026-09-30；494日期、44,460行，整日缺口2024-11-04, 2025-01-20, 2026-07-09, 2026-08-05。唯一键 `trade_date+ts_code`；金额单位亿元，负值/NULL不重算或补0。
- 定义：`raw_tushare_moneyflow_ind_ths`、`silver_moneyflow_ind_ths`；专属分区`cn_a_moneyflow_ind_ths_trade_days`；job分别`raw_tushare_moneyflow_ind_ths_update_job`、`silver_moneyflow_ind_ths_update_job`，更新sensor分别为job名加`_sensor`，注册器`cn_a_moneyflow_ind_ths_trade_day_sensor`；check分别`raw_tushare_moneyflow_ind_ths_file_contract_check`、`silver_moneyflow_ind_ths_standardization_check`。
- 路径：`raw/tushare/moneyflow_ind_ths/trade_date=YYYY-MM-DD/part-000.parquet`和`silver/moneyflow/moneyflow_ind_ths/trade_date=YYYY-MM-DD/part-000.parquet`；run候选位于`data_lake_staging/moneyflow/<operation_id>/moneyflow_ind_ths`。Silver仅依赖本Raw。
- 请求：显式全部下表字段；单日trade_date、limit2000、offset0起，不按代码展开；实际09-30每轮1请求/90行，日更两轮最多64次/300秒/每轮20000行，空不成功。默认/显式/关键字段、无参数/对象/点/区间/分页样本见P0证据对应api条目，不以近期无参响应替代全历史。
- 7A实测：源/归一化/Raw/Silver读回均90行，reject0、差异0；CSV9427字节、Raw8078、Silver8054；隔离转换0.0062秒。bootstrap 26导出unit/26写窗口/988正式文件；只读事务/512MB/0spill/20日期及100000行边界见§4。失败最小重跑源unit或单日候选，checkpoint按实际文件；P3才验证正式提升和中断恢复。

| 字段（原顺序） | Prod类型/可空 | Raw物理类型 | Silver物理类型 | 转换与消费者 |
| --- | --- | --- | --- | --- |
| `trade_date` | DATE/NO | VARCHAR | DATE | YYYYMMDD→DATE；分区日一致；Raw/Silver writer与check，暂无新增业务消费者 |
| `ts_code` | VARCHAR/NO | VARCHAR | VARCHAR | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `industry` | VARCHAR/YES | VARCHAR | VARCHAR | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `lead_stock` | VARCHAR/YES | VARCHAR | VARCHAR | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `close` | DECIMAL(18,4)/YES | DECIMAL(18,4) | DECIMAL(18,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `pct_change` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `company_num` | INTEGER/YES | INTEGER | INTEGER | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `pct_change_stock` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `close_price` | DECIMAL(18,4)/YES | DECIMAL(18,4) | DECIMAL(18,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `net_buy_amount` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `net_sell_amount` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `net_amount` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |

### `moneyflow_mkt_dc`

- 来源：Prod `raw_tushare.moneyflow_mkt_dc`（只读bootstrap）/ Tushare `moneyflow_mkt_dc`（日更）；起点2023-04-17、C_d=2026-09-30；839日期、839行，整日缺口2026-07-09。唯一键 `trade_date`；金额单位元，负值/NULL不重算或补0。
- 定义：`raw_tushare_moneyflow_mkt_dc`、`silver_moneyflow_mkt_dc`；专属分区`cn_a_moneyflow_mkt_dc_trade_days`；job分别`raw_tushare_moneyflow_mkt_dc_update_job`、`silver_moneyflow_mkt_dc_update_job`，更新sensor分别为job名加`_sensor`，注册器`cn_a_moneyflow_mkt_dc_trade_day_sensor`；check分别`raw_tushare_moneyflow_mkt_dc_file_contract_check`、`silver_moneyflow_mkt_dc_standardization_check`。
- 路径：`raw/tushare/moneyflow_mkt_dc/trade_date=YYYY-MM-DD/part-000.parquet`和`silver/moneyflow/moneyflow_mkt_dc/trade_date=YYYY-MM-DD/part-000.parquet`；run候选位于`data_lake_staging/moneyflow/<operation_id>/moneyflow_mkt_dc`。Silver仅依赖本Raw。
- 请求：显式全部下表字段；单日trade_date、limit2000、offset0起，不按代码展开；实际09-30每轮1请求/1行，日更两轮最多64次/300秒/每轮20000行，空不成功。默认/显式/关键字段、无参数/对象/点/区间/分页样本见P0证据对应api条目，不以近期无参响应替代全历史。
- 7A实测：源/归一化/Raw/Silver读回均1行，reject0、差异0；CSV388字节、Raw2612、Silver2588；隔离转换0.0042秒。bootstrap 44导出unit/44写窗口/1678正式文件；只读事务/512MB/0spill/20日期及100000行边界见§4。失败最小重跑源unit或单日候选，checkpoint按实际文件；P3才验证正式提升和中断恢复。

| 字段（原顺序） | Prod类型/可空 | Raw物理类型 | Silver物理类型 | 转换与消费者 |
| --- | --- | --- | --- | --- |
| `trade_date` | DATE/NO | VARCHAR | DATE | YYYYMMDD→DATE；分区日一致；Raw/Silver writer与check，暂无新增业务消费者 |
| `close_sh` | DECIMAL(18,4)/YES | DECIMAL(18,4) | DECIMAL(18,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `pct_change_sh` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `close_sz` | DECIMAL(18,4)/YES | DECIMAL(18,4) | DECIMAL(18,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `pct_change_sz` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `net_amount` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `net_amount_rate` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_elg_amount` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_elg_amount_rate` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_lg_amount` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_lg_amount_rate` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_md_amount` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_md_amount_rate` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_sm_amount` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_sm_amount_rate` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |

### `moneyflow_ths`

- 来源：Prod `raw_tushare.moneyflow_ths`（只读bootstrap）/ Tushare `moneyflow_ths`（日更）；起点2024-12-19、C_d=2026-09-30；431日期、2,191,645行，整日缺口2026-07-06, 2026-07-09。唯一键 `trade_date+ts_code`；金额单位万元，负值/NULL不重算或补0。
- 定义：`raw_tushare_moneyflow_ths`、`silver_moneyflow_ths`；专属分区`cn_a_moneyflow_ths_trade_days`；job分别`raw_tushare_moneyflow_ths_update_job`、`silver_moneyflow_ths_update_job`，更新sensor分别为job名加`_sensor`，注册器`cn_a_moneyflow_ths_trade_day_sensor`；check分别`raw_tushare_moneyflow_ths_file_contract_check`、`silver_moneyflow_ths_standardization_check`。
- 路径：`raw/tushare/moneyflow_ths/trade_date=YYYY-MM-DD/part-000.parquet`和`silver/moneyflow/moneyflow_ths/trade_date=YYYY-MM-DD/part-000.parquet`；run候选位于`data_lake_staging/moneyflow/<operation_id>/moneyflow_ths`。Silver仅依赖本Raw。
- 请求：显式全部下表字段；单日trade_date、limit2000、offset0起，不按代码展开；实际09-30每轮3请求/5215行，日更两轮最多64次/300秒/每轮20000行，空不成功。默认/显式/关键字段、无参数/对象/点/区间/分页样本见P0证据对应api条目，不以近期无参响应替代全历史。
- 7A实测：源/归一化/Raw/Silver读回均5215行，reject0、差异0；CSV618534字节、Raw339557、Silver339533；隔离转换0.0434秒。bootstrap 24导出unit/24写窗口/862正式文件；只读事务/512MB/0spill/20日期及100000行边界见§4。失败最小重跑源unit或单日候选，checkpoint按实际文件；P3才验证正式提升和中断恢复。

| 字段（原顺序） | Prod类型/可空 | Raw物理类型 | Silver物理类型 | 转换与消费者 |
| --- | --- | --- | --- | --- |
| `trade_date` | DATE/NO | VARCHAR | DATE | YYYYMMDD→DATE；分区日一致；Raw/Silver writer与check，暂无新增业务消费者 |
| `ts_code` | VARCHAR/NO | VARCHAR | VARCHAR | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `name` | VARCHAR/YES | VARCHAR | VARCHAR | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `pct_change` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `latest` | DECIMAL(18,4)/YES | DECIMAL(18,4) | DECIMAL(18,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `net_amount` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `net_d5_amount` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_lg_amount` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_lg_amount_rate` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_md_amount` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_md_amount_rate` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_sm_amount` | DECIMAL(24,4)/YES | DECIMAL(24,4) | DECIMAL(24,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |
| `buy_sm_amount_rate` | DECIMAL(10,4)/YES | DECIMAL(10,4) | DECIMAL(10,4) | 原值/原单位；无改名或过滤；Raw/Silver writer与check，暂无新增业务消费者 |

## 7. 收尾验收与后续阶段

P0证据：17个历史日期/接口复核；6个源端可补整日+1个缺键日明确，5个源不可取得缺口接受；DC已有值差异独立保留；THS最早3日及普通2个低覆盖日逐字段一致。七接口09-30重测两轮，各18320行/32次总请求，跨轮至少60秒间隔且全部key/业务摘要一致。七数据集隔离列式转换18320行无reject/差异；单日期实验峰值RSS约144MiB，原100000行样本约190MiB；它们不是正式全历史峰值证明。

P0 Go范围：源参数/字段/身份/分页、已知历史差异清单、日更完成与异常设计、截止交接、逐数据集7A和有界性能设计。剩余实测门禁明确归P1/P2隔离测试、P3历史代表样本/正式apply、P4事件/definitions集成、P5日更真实运行至少3个交易日；这些没有冒充完成。首个P1目标是moneyflow_mkt_dc，之后才行业/概念/东财板块，一轮一个数据集。

历史补录及212个旧值处理仍需P3阶段明确执行范围；当前默认忠实Prod已有值，不影响P1编码准备。开发授权、正式Lake/事件/分区写入、启用自动化均单独按阶段批准。本段为P0收尾时的历史状态：当时未自动进入P1。其后管理员明确授权P1，进度见§8；没有安装依赖或写业务库、正式DG状态。

证据：[收尾JSON](/Users/congming/github/goldenshare/lake_console/reports/moneyflow_p0_closeout_20261006.json)、[原P0合同](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-moneyflow-tushare-p0-contract-audit-v1.md)、[原方案](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-moneyflow-tushare-onboarding-plan-v1.md)。平台依据：[Dagster分区](https://docs.dagster.io/guides/build/partitions-and-backfills)、[checks](https://docs.dagster.io/guides/test/asset-checks)，本地编码/schema/性能/模板规则优先落实当前项目语义。

## 8. P1-A moneyflow_mkt_dc候选能力验收（2026-10-06）

目标与依据：管理员“提交修改，然后进入P1”；遵循本文§3/4/5及原方案，一轮只做大盘资金流。以下代码路径相对于lake_console/orchestrator。

| 硬口径 | 当前代码 | 验收证据 |
| --- | --- | --- |
| 15字段、日期键、单日1行、十进制精度不静默舍入 | run_contracts/asset_column_schemas.py与run_contracts/moneyflow.py | 固定字段、错日、非法日、缺字段、多行、非法数值、溢出和不可安全表示浮点负例；NULL和负值保留 |
| 两轮完整读取、至少60秒间隔、共用64次/300秒预算 | source_readiness/moneyflow.py，复用BoundedCodePageRequestSession | 稳定、空结果、两轮变化、共享请求预算、超时预算与等待取消测试 |
| 第一轮先持久化候选；只有第二轮相同才ready | io/moneyflow_raw_writer.py | 变化/取消保留首轮候选，receipt仍collecting；重用operation拒绝覆盖 |
| Silver仅转换日期类型，不修改源数值 | io/moneyflow_silver_writer.py | Raw VARCHAR到Silver DATE，全部金额/NULL逐行双向EXCEPT一致；文件篡改阻断 |
| 物理schema、单行和日期严格检查 | checks/moneyflow.py纯函数，无Dagster装饰器 | 损坏文件、错日、类型/业务值变化阻断 |
| 局部512MB/1线程、0spill、不自动安装扩展 | run_contracts/moneyflow.py经既有DuckDB设置对象传递 | effective settings检查0bytes与extensions关闭；共享资源默认不变 |
| 候选禁止落正式Lake，隔离且不覆盖 | 两个writer路径预检与目录独占创建 | 正式路径、Volumes根、相对路径、路径穿越、根及子目录symlink负例；Silver正式路径在读取前拒绝 |

测试文件tests/test_moneyflow_moneyflow_mkt_dc.py使用fake Tushare、fake clock与临时目录，包含P0已保存的真实大盘样本读回；本轮未再次请求源站，60秒测试由虚拟时钟推进，不能作为真实新日更运行证据。大盘正常路径为两次请求、每轮1行，常驻行缓存最多1行；文件和读取数量固定有界。失败不提升正式文件，不发成功事件。候选receipt与sha256只作为本切片证据；跨进程续跑、原子正式提升及正式事件恢复留给P3/P4。

验证：大盘27项与共享请求策略15项，共42项通过；现有asset governance 12项及474子测试通过；run contract static gates 113项通过，后二者使用现有stock_suspend_confirmed_test_runner保护入口。初次直接pytest缺少保护support模块；正确入口初次发现新增模块不在冻结清单，本轮仅把五个新增纯模块加入CONSUMER_SOURCE_FILES精确只读清单，复测通过，网络及正式资源保护不变。

CodeGraph使用codegraph_explore分析fetch_daily_basic_pages相关采集入口、共享请求会话及消费者，结合当前resources、分页会话、DuckDB连接、路径、schema和测试实现逐项复核；开发后sync/status。影响面限定资金流纯合同/采集/候选writer/检查与精确测试清单，未修改共享Tushare资源行为、Prod DatasetDefinition、API或前端，未改变子系统依赖矩阵。当前未产生资金流active asset/check，治理回归证明现有catalog/check对账保持一致；正式编排边界尚待P4集成验收。

状态：本轮首个候选能力切片已通过隔离验收，已提交0bd4de4f；整个P1未完成。其余六个数据集及日更正式执行未覆盖。下一切片为moneyflow_ind_ths；bootstrap、正式提升、资产编排与至少3个交易日日更观察仍按P3/P4/P5门禁分别验收。

## 9. P1-B moneyflow_ind_ths实施约束（开发前冻结）

依据本文§6行业7A与原方案，当前仅实现候选能力，不接入正式Definitions或调度。12字段、trade_date+ts_code唯一键、金额亿元、业务NULL/负数原样保留；不能用行业股票求和替代来源。全部显式fields，单日trade_date+limit2000+offset请求，不按板块代码展开。短页结束，整页仍取结束页；跨页重复、错日、缺字段、非法精度阻断。两轮至少间隔60秒，完整业务键与全部字段集合一致才ready，顺序改变不视为变化。

复用现有资金流候选路径/连接/receipt能力前，使用CodeGraph检查其大盘调用方和测试；抽出实际共用的候选目录/连接/文件hash/receipt模块，所有已有大盘消费者同步迁移，不保留双轨。新增行业合同、分页采集、Raw/Silver writer和纯物理check；共享TushareResource及分页会话不改。逐页JSON来源先持久化，DuckDB SQL负责字段、数值、键校验和列式写Parquet，不在Python累积全轮数据或逐行转换。

| 性能与执行边界 | 冻结值及验收方式 |
| --- | --- |
| unit/范围 | 一个行业数据集、一个日分区；无枚举展开。真实20260930样本90行/12字段，本轮MCP复核90行；P0已核验默认、显式与关键身份字段、无时间/对象/点/区间及SDK分页 |
| 请求/行数 | 页2000；通常两轮各1次共2次；每轮最多20000行（10满页+结束空页），最多两轮22次，无重试；重试合计纳入既有64次/300秒预算，不重置 |
| 内存/扫描 | Python只保留单页；DuckDB局部512MB/1线程/0spill，逐页JSON→typed temp table，最多20000行每轮；数值与重复用SQL，最终两轮双向EXCEPT，排序写文件 |
| 写入/文件/恢复 | 仅隔离候选；最多20个非空页JSON、两个Raw（第二个用于复核）、一个Silver和一个receipt，共24文件；单页/单文件持久化，operation独占目录，错误保留候选；正式原子提升和跨进程恢复P3实现 |
| 时间/空间 | 两轮最少60秒间隔；300秒拒绝线包含请求与转换；沿用日更既有30秒超时、每页前后取消检查，不改变配额。以90行9.4KiB CSV样本外推双轮20000行约4MiB来源，候选与临时表加余量按32MiB规划；512MB/0spill超限直接失败，禁止扩大配置 |
| 正反验收 | tmp目录/fake source与clock、真实公开90行fixture读回，分页满页与终止页、乱序稳定、字段或键变化、同数量换键、跨页重复、超行数、精度/整数/NULL/负值、预算/取消、篡改与正式路径拒绝；大盘回归证明抽取复用行为保持 |

本轮不执行真实DG job、动态分区、正式Lake或event写入；新日更及历史缺口处理仍留给后续对应阶段。以下为本轮完成后的验收记录。

### 9.1 实现与硬口径对账

| 合同 | 代码落点（相对orchestrator） | 正反证据 |
| --- | --- | --- |
| 独立行业身份、12字段、两层类型、亿元和源值 | run_contracts/asset_column_schemas.py与moneyflow_ind_ths.py | 真实90行读回；白酒源50/34/15原样保留，不改算成16；业务None与负值保留，非法NaN/Infinity阻断 |
| 分页、满页终止、共享预算、60秒间隔与取消 | source_readiness/moneyflow_ind_ths.py | 2000行需结束页；每轮20000行成功、再多1行拒绝；64次/300秒共享，重试计数不重置，Silver合计执行耗时也计入300秒；逐页及等待取消均阻断 |
| 逐页持久化、严格精度/整数、键唯一 | io/moneyflow_ind_ths_raw_writer.py与run_contracts/moneyflow_ind_ths.py | 错日、空键、缺字段/多字段、跨页重复、舍入/溢出、boolean、不可表达float负例；reject reason带最多3个字段/键/数值样本 |
| 完整两轮集合一致，顺序独立 | checks/moneyflow_ind_ths.py | 乱序通过；同数量换键/改值与数量变化拒绝，首轮Raw和页证据保留，receipt仍collecting |
| Silver仅改日期，来源证明完整 | io/moneyflow_ind_ths_silver_writer.py | Raw/复核文件hash及物理合同再次读回，双向EXCEPT；Silver逐字段对账、篡改/损坏/重复/错日及覆盖冲突负例 |
| 隔离候选、内存和路径保护 | io/moneyflow_candidates.py与run_contracts/moneyflow.py | 正式/穿越/相对/symlink路径拒绝；512MB/1线程/0spill沿用；行业页前后及Silver检查768MiB进程峰值，超限阻断，不放宽 |
| 不新增正式编排或Prod依赖 | 仅纯helper与测试；现有保护runner精确只读清单 | 现有catalog/check治理对账与静态门禁通过；无资金流asset/check装饰器、job/sensor/分区注册、API或前端改动 |

共用目录、连接、file hash与receipt抽到io/moneyflow_candidates.py，大盘全部消费者及测试同步迁移；旧market_candidate_directory/connection与write_market_receipt引用已清零，没有别名或兼容双轨。使用CodeGraph codegraph_explore核验上述调用链、共享execute_pages会话及测试影响；未改共享资源/paging实现或子系统依赖矩阵。正式资产编排与其跨模块消费者尚待P4单独验收。

配置对账：MONEYFLOW_MAX_ROWS_PER_ROUND=20000和MONEYFLOW_MAX_RSS_BYTES=768MiB均是§4/5已批准预算的集中代码常量，位于run_contracts/moneyflow.py，无新增env/Settings/数据库来源。前者由行业collector及物理check消费；后者由行业collector和Silver writer消费，基于进程peak RSS拒绝；依赖既有页2000/64次/300秒与DuckDB512MB/1线程/0spill，代码发布后生效。实际rows/requests/retries/elapsed_ms/peak_rss_bytes写候选receipt，P4再接运行metadata；测试覆盖等于/超过行上限、内存超限与共享预算。MONEYFLOW_FIXTURE_CHILD仅隔离测试入口使用，不是生产配置或可放宽预算开关。

### 9.2 来源与隔离验收

2026-10-06通过tushareMcp复核moneyflow_ind_ths：20260930显式全部12字段90行；默认字段90行且全字段与显式结果相同；显式trade_date/ts_code及对象881142.TI返回1行，身份一致。MCP没有limit/offset参数入口，分页沿用同日P0保存的SDK实测证据，本轮以分页替身正反验证实现，不伪称MCP实测分页。无时间/对象/点/区间行为引用P0冻结证据，未重新跑全历史。公开90行结果保存在tests/fixtures/moneyflow_ind_ths_20260930.json。

新行业53项、大盘27项、共享策略15项，共95项隔离测试通过。现有治理回归12项及474子测试通过，合同静态门禁113项通过，后二者使用现有保护测试启动器，仅补充6个新纯模块精确只读清单；没有扩大网络、正式资源或目录权限。源端/归一化/Raw/Silver为90/90/90/90，reject0、全字段差异0；测试不把行业数固定为90。非有限数值拒绝；只把显式None作为业务NULL，不猜测非有限值的来源含义。

新进程代表样本：真实90行fixture两轮→Raw/Silver读回0.967秒（含pytest启动）、峰值RSS182.06MiB；每轮20000行/22请求/两层读回1.865秒（含pytest启动）、峰值621.12MiB，低于768MiB拒绝线。时间间隔使用fake clock，以上耗时不包含真实60秒等待或网络，不能用于承诺真实日更耗时。两个大规模fixture在清空环境的新Python进程运行：一次合并运行曾因不同fixture累积进程原生分配峰值触发拒绝线，单次大样本独立执行通过；未提高预算，也未在测试中关闭内存保护。/usr/bin/time -l的内核统计读取被沙箱限制，测量改用Python getrusage，实际数值明确来自测试进程。

历史状态：P1-B行业候选能力已完成隔离验收并提交141edd3a；P1-A已提交0bd4de4f。当时下一轮为moneyflow_cnt_ths，其实施与当前状态见§10。§9表中行业独立模块为该次提交的路径，已在§10整体迁移为共用THS板块模块，不再作为当前代码入口。历史bootstrap/正式原子提升及跨进程恢复属于P3，正式Definitions和事件属于P4，真实新日更观察属于P5。

## 10. P1-C moneyflow_cnt_ths实施约束（开发前冻结）

依据§6概念7A实施卡，本轮只完成独立概念数据集的候选能力。固定12字段，`trade_date+ts_code`唯一键；`name`、`industry_index`分别区别于行业的`industry`、`close`，`industry_index`为DECIMAL(24,4)。金额仍为亿元，源NULL、负值、net_amount原样保留；Silver只转换日期，禁止股票求和或买卖差额重算。

复用行业处理能力前已使用CodeGraph核验collector、Raw/Silver writer、物理check和全部测试消费者。原行业模块统一迁移为moneyflow_ths_board模块，调用必须显式指定独立dataset；只接受moneyflow_ind_ths与moneyflow_cnt_ths，schema、API、目录与receipt身份来自同一固定选择。全部行业消费者同步迁移，删除旧实现，不留兼容别名；既有大盘与正式catalog、Definitions、API、前端消费者不改。

性能、配置与验收冻结：单日单数据集、页2000，满页需结束页；两轮至少60秒且全部键/值一致。每轮最多20000行，无重试最多22请求；重试共用既有64次/300秒预算，转换计时不重置。单页JSON持久化、DuckDB SQL批量校验，512MB/1线程/0spill与768MiB进程峰值拒绝线沿用，不新增env/Settings/数据库配置，不提高预算。消费者为共用collector/check/Silver writer，receipt记录行数、请求、重试、耗时和峰值。最多24个候选文件，双轮来源约4MiB，连同候选/临时表按32MiB规划；超行数/内存/时间直接失败，错误保留候选。

本次MCP显式12字段查询20260930返回387行；默认字段与关键身份字段继续核验。MCP不支持limit/offset，分页依据P0 SDK实测及隔离分页正反测试，不将替身当成真实分页。源端/归一化/Raw/Silver与逐字段差异须对账；增加概念真实fixture、name/industry_index类型及行业字段串入负例、跨数据集路径/receipt拒绝、上下限、取消、两轮变化、精度、篡改测试，回归已有行业和大盘能力。

本轮不执行正式Lake写入、DG job、动态分区、event或Prod写入。历史bootstrap、正式原子提升/恢复留给P3，正式编排留给P4，新交易日实跑留给P5。

上限性能核验发现逐字段JSON提取存在重复解析成本：DuckDB逻辑表合计约10MiB，进程峰值在不同运行间明显波动，曾达781.80MiB并正确阻断。按[DuckDB官方多路径提取建议](https://duckdb.org/docs/current/data/json/json_functions)，改为一次提取字段值列表、一次提取类型列表；页处理后释放source_json/source_page临时表，仅保留当前轮typed表。字段语义和拒绝条件不变，不调整参数或预算；性能结果以改后新进程实测为准，不将单次复测通过当成收尾。

### 10.1 实现与硬口径对账

| 硬口径 | 当前代码（相对orchestrator） | 验收证据 |
| --- | --- | --- |
| 概念独立12字段、身份和源单位，Silver仅改日期 | run_contracts/asset_column_schemas.py、run_contracts/moneyflow_ths_board.py | 真实387行全字段读回；源95/75/19保留19，NULL/负值不补不重算；实际Parquet类型与独立12字段字面合同一致，industry_index超过行业close的精度范围仍合法 |
| 两个数据集复用处理代码但不混来源 | 共用模块所有入口要求dataset；io/moneyflow_candidates.py按dataset隔离 | 同operation/date下概念、行业目录和receipt不同；API与fields随各自身份固定；错dataset、跨路径、行业字段/columns、错receipt拒绝 |
| 页2000、整页结束页、共享64次/300秒、两轮60秒 | source_readiness/moneyflow_ths_board.py | 概念完整2000页需结束页；20000行/22请求成功、超1行阻断；重试共享、等待/页后取消、时间/内存拒绝；空源不ready |
| 逐页证据与SQL批量严格校验 | io/moneyflow_ths_board_raw_writer.py、run_contracts/moneyflow_ths_board.py | JSON先持久化；多路径提取值和类型，不逐行Python转换；缺/多字段、重复键、错日、精度/整数/非有限数值/boolean拒绝，诊断最多3样本 |
| 乱序稳定、全字段差异为0、源证据完整 | checks/moneyflow_ths_board.py、io/moneyflow_ths_board_silver_writer.py | 双向EXCEPT，物理schema与键检查；改值、同数量换键、数量变化及篡改/损坏拒绝；Raw和verification哈希、日期、身份、行数、60秒证明再次核验 |
| 无正式编排、无新配置/全局预算更改 | 5个THS共用模块及候选/schema模块；现有保护runner仅改5个精确文件名 | 大盘与行业回归、现有catalog/check治理和合同静态门禁通过；无资产/check装饰器、job/sensor/partition/event、Prod合同、API/前端变更 |

CodeGraph使用codegraph_explore核验入口、调用关系和测试消费者；搜索确认旧industry函数与5个旧模块引用在当前Python代码中清零，全部消费者迁移，无旧别名。开发后codegraph sync/status确认索引最新。影响限于候选内部共享实现与测试，不改变主体子系统边界、依赖矩阵或正式Dagster入口；正式资产与编排消费者留待P4核验。

### 10.2 来源与隔离验收（2026-10-07）

通过tushareMcp请求20260930：显式全部12字段387行，默认字段387行且按键排序后全字段一致；885955.TI显式trade_date/ts_code返回1行，身份一致。公开结果保存tests/fixtures/moneyflow_cnt_ths_20260930.json。源端/归一化/Raw/Silver为387/387/387/387，reject0，业务字段差异0。不是新交易日日更验收，也未真实调用当前collector等待60秒；本轮候选使用实测公开fixture和fake clock，真实两轮分页/间隔依据P0已保存SDK证据。

本地0371接口文档写单次最大5000，MCP描述与P0无参数样本为4000；本轮没有复测源端最高可传limit，不把4000条样本认定为接口硬上限。实际实现固定2000，低于两种已记录口径。MCP无limit/offset入口，分页正反例为隔离替身，P0 SDK证据另行保留。

概念64项、既有行业53项、大盘27项、共享策略15项，共159项隔离测试通过。保护启动器的治理回归12项及474子测试、合同静态门禁113项通过；仅将原5个行业纯模块文件名换成共用模块的精确只读清单，不扩大目录、网络或正式资源权限。Ruff致命错误基线与改动文件默认规则通过。

优化后新进程测量：387行真实fixture两轮→Raw/Silver读回0.775秒，peak RSS192.27MiB；每轮20000行/22请求/两层读回连续3次1.467/1.456/1.535秒，峰值324.03/308.66/342.61MiB，均低于768MiB。耗时含pytest启动，使用fake clock，不含真实60秒间隔或网络，不作为真实日更耗时承诺。此前781.80MiB失败保留为性能问题证据；优化消除了每字段重复解析并释放页临时表，未关闭拒绝门禁或提高预算。上限正反例仍在独立进程运行，避免不同操作原生分配峰值累计污染验收。

历史状态：本轮moneyflow_cnt_ths候选能力完成并提交c9fcf389；当时整个P1尚未完成，下一轮为moneyflow_ind_dc。§10共用模块在§11整体迁移为moneyflow_board，之后在§13扩展普通个股并整体迁移为moneyflow_daily；当前代码入口以§13为准。历史Prod bootstrap、正式Lake提升及恢复、DG编排与真实新日更分别属于P3/P4/P5。
## 11. P1-D moneyflow_ind_dc实施约束（开发前冻结）

依据§6 DC板块7A，本轮只完成moneyflow_ind_dc候选能力。18字段固定顺序与类型；唯一键为trade_date/content_type/name，name与分类必须非空，ts_code只校验可空文本，不能当主键。三类为行业/概念/地域，单日分别分页请求，每轮三类都必须非空，禁止默认响应代替显式三类请求。源单位元、NULL及负值保留，不计算超大单/大单合计来替代源net_amount；Silver只转换日期。

本节记录P1 DC阶段实施事实；这些共用模块在后续§13整体迁移为moneyflow_daily，当前入口以§13为准。复用前使用CodeGraph核验THS合同、collector、Raw/Silver writer、checks及测试调用链。将5个moneyflow_ths_board模块整体迁移为moneyflow_board模块，字段、业务键与请求scope由固定dataset合同选择。DC使用三scope与三字段业务键，THS保持原单scope与date/code键；调用均要求显式dataset。所有THS消费者、测试和保护runner精确源码清单同步迁移，无旧别名/双轨，不改变大盘、共享TushareResource/paging默认行为、catalog、正式编排或主体依赖矩阵。

| 性能/配置边界 | 本轮冻结值与验收 |
| --- | --- |
| unit/范围 | 一个DC板块数据集、一个日分区、固定3分类；MCP20260930为496/504/31行，合计1031；无代码枚举 |
| 请求/行数 | 页2000，短/空页结束，整页继续；每轮合计最多20000行，三类各至少1行；两轮通常6请求，最坏不含重试26请求（每轮10整页+最多3结束页）。共享64次/300秒含重试和转换，不按分类/轮重置 |
| 文件/持久化 | 候选按operation/dataset/date独占；页文件按round/scope/offset隔离，先持久化JSON；每轮最多12非空页，两轮24页加Raw/verification/Silver/receipt共28文件，失败保留证据。正式提升/跨进程恢复仍在P3 |
| 内存/磁盘/时间 | Python单页，JSON批量多路径提取与页表及时释放；DuckDB512MB/1线程/0spill，进程峰值768MiB、两轮间隔60秒、请求30秒超时沿用。真实1031行191KiB CSV外推双轮20000行约7.1MiB，候选/临时表按32MiB规划；超行数/内存/时间直接失败，不扩大配置或配额 |
| 配置来源/消费者 | 全部预算来自run_contracts/moneyflow.py集中常量，无新增env/Settings/DB配置；固定3分类来自moneyflow_board源合同，collector/page writer/file check消费，receipt按实际scope记录行数与请求/重试/耗时/峰值；发布代码生效，无运营参数扩展 |
| 验收 | 真实1031行fixture读回，独立18字段类型与源值断言；三类缺失/空类/串类、跨scope分页/同名不同类/相同或NULL代码、三键重复、错日、字段和精度、共享预算/取消、两轮变更、篡改/覆盖/正式路径、合计20000行边界；回归全部THS与大盘消费者 |

默认字段同日1031行包含三类；与三类显式18字段合并后全字段一致；行业BK1216.DC显式trade_date/content_type/ts_code/name返回1行。P0已保存无参/对象/点/区间及SDK分页行为，本轮MCP没有limit/offset入口，不把隔离分页替身当成真实源分页。

本轮不触发正式DG job/sensor/分区/event，不写正式Lake或Prod。P1-C已提交c9fcf389；P1-D开发结果在本节继续对账。

### 11.1 实现与硬口径对账

| 硬口径 | 代码落点（相对orchestrator） | 正反证据 |
| --- | --- | --- |
| 独立18字段、三字段业务键、可空code、金额元 | run_contracts/asset_column_schemas.py、run_contracts/moneyflow_board.py | 独立字段顺序与物理类型断言，源1031行读回；同名不同类、同code不同名、NULL code均合法；同类同名换code仍为重复；NULL/负值/净额原样保留，构造与大小单合计不同的净额仍保留 |
| 显式三分类、每类分页/非空、合计行数和请求预算 | source_readiness/moneyflow_board.py | 三类合计20000行而非各20000；满页与结束页、每类offset重置、两轮合计26请求成功；每类各轮为空拒绝；响应串类/未知类拒绝，64次/300秒跨scope/轮不重置 |
| 逐页持久化与严格SQL转换 | io/moneyflow_board_raw_writer.py、run_contracts/moneyflow_board.py | page按round/scope/offset持久化；多路径提取、页表释放；三键重复、错日、缺/多字段、舍入/溢出/boolean/非有限值拒绝；诊断三字段业务键与field/value样本最多3行、每字段80字符 |
| 全字段稳定与三分类物理覆盖 | checks/moneyflow_board.py | 行顺序改变通过，换键/改值/数量变化拒绝；物理缺类、未知类、重复、坏schema/日期/name拒绝；不能只凭总数1031成功 |
| 来源证明与仅日期转换 | io/moneyflow_board_silver_writer.py | Raw/复核文件hash、日期、身份、行数及scope行数再次验证；双向EXCEPT；篡改、错scope行数、覆盖、跨数据集路径和合计耗时拒绝 |
| 取消与资源/正式边界 | 共用候选路径/连接与现有保护测试runner | 类间及稳定等待取消，已持久化页/首轮Raw保留而不ready；内存超限在源请求前拒绝；正式路径拒绝；现有catalog/check与静态门禁通过，正式对象未新增 |

三类collector共享一个BoundedCodePageRequestSession，未修改共享TushareResource、request policy默认值或全局DuckDB设置。scope_row_counts为本次实际候选证据：DC记录三类行数，THS记录all行数；Silver以物理查询对账，不新增状态表、汇总资产或配置开关。两类THS原单scope请求/字段/业务键保持，页目录统一为round-N/scope-N/page-offset.json；尚无正式候选消费入口或生产文件需兼容。

CodeGraph codegraph_explore覆盖板块合同、collector、Raw writer、物理check及测试消费者；全量搜索确认当前Python代码中旧moneyflow_ths_board模块、ths_board函数及类引用清零。5个模块、两组THS测试与保护runner同步迁移，无旧别名/双轨。影响限于候选内部能力，不改变主体子系统依赖矩阵或Prod合同，不接业务API/前端；正式catalog、assets、checks、jobs、sensors及事件仍归P4验收。

### 11.2 来源与隔离验收（2026-10-07）

实测通过tushareMcp：20260930行业/概念/地域显式18字段分别496/504/31行，合计1031；默认字段单日1031行也包含三类，排序后与显式三类合并全字段一致；行业BK1216.DC显式trade_date/content_type/ts_code/name返回1行。公开fixture为tests/fixtures/moneyflow_ind_dc_20260930.json，源端/归一化/Raw/Silver为1031/1031/1031/1031，reject0，业务字段差异0。测试不将每日三类行数锁定为496/504/31，实际门禁为每类非空、分页完整与两轮稳定。

这批实测DC源net_amount恰与buy_elg_amount+buy_lg_amount一致，不能据此改成派生字段；不重算规则另用构造差异、NULL/负值样本验证。无参默认5000行及显式/关键身份SDK行为参考P0保存证据；MCP不支持limit/offset，本轮分页与等待为隔离替身，源端SDK分页与真实两轮间隔继续引用P0实测，不伪称本次真实执行日更collector。

DC新增66项，既有行业53项、概念64项、大盘27项、策略15项，共225项隔离测试通过。现有保护启动器治理回归12项及474子测试、合同静态门禁113项通过；只替换5个共用模块的精确只读文件名，未放宽目录、网络或正式资源权限。Ruff致命错误基线与本轮改动默认规则通过。

新进程性能测量：1031行真实fixture两轮→Raw/Silver读回1.000秒、peak RSS196.62MiB；三类合计20000行/两轮26请求/20来源页JSON1.688秒、326.80MiB；另一20000行分布/两轮24请求/24来源页JSON加4个候选文件共28文件1.691秒、302.34MiB。均低于768MiB拒绝线，未关闭内存保护或提高预算。时间含pytest启动，使用fake clock，不含真实60秒间隔或网络；不作为真实日更耗时承诺。三个大规模fixture在独立进程执行，避免操作间原生分配峰值累计污染验收。

状态：moneyflow_ind_dc候选能力完成，本次提交归档。原方案P1限定的四个小数据集候选能力均已完成独立隔离验收；管理员已要求P1收尾并进入P2，收尾对账见§12。七数据集整体接入未完成，P3历史bootstrap/正式提升与恢复、P4正式编排/事件、P5真实新交易日日更尚未执行。

## 12. P1阶段收尾（2026-10-07）

P1的开发和隔离验收范围已完成：moneyflow_mkt_dc、moneyflow_ind_ths、moneyflow_cnt_ths、moneyflow_ind_dc四个独立数据集，各自固定字段/类型、身份、Raw/Silver候选和物理校验。大盘、THS行业、THS概念分别已提交0bd4de4f、141edd3a、c9fcf389，DC板块与本收尾记录本次提交归档。代码消费者、原方案和各轮验收见§8–11。

| P1退出要求 | 完成证据 |
| --- | --- |
| 数据集独立，不融合来源或混身份 | 四个字段合同、候选目录与receipt分别保存；共用处理代码使用固定dataset合同，错身份/跨目录拒绝 |
| 完整分页、两轮稳定、源值/精度/NULL保留 | 大盘1行、行业90行、概念387行、DC板块1031行公开样本独立读回；负例覆盖空源、串分类、错键/日期、重复、非法精度、变化、预算、取消及篡改 |
| 有界列式处理与性能预算 | 页2000、合计20000行/轮、64次/300秒、60秒间隔、DuckDB512MB/1线程/0spill、进程768MiB；各轮来源样本与上限测试见原记录，无预算放宽 |
| 全部实现/消费者迁移、现有治理不回退 | 225项隔离测试、治理12项及474子测试、合同静态113项通过；旧helper引用清零，CodeGraph sync/status确认最新，Ruff与文档完整性检查通过 |
| 阶段执行边界清楚 | 未修改Prod合同/入口、未写正式Lake或DG状态，未新增正式编排；正式提升/恢复、编排/事件、新日日更分别归P3/P4/P5，未冒充本阶段验收 |

P1可以收尾。按管理员本次指令进入P2，顺序为普通moneyflow、moneyflow_dc、moneyflow_ths，每轮独立验收。本轮先开发普通moneyflow，不同时改三个个股数据集，不进入P3/P4/P5正式执行。

## 13. P2普通moneyflow开发约束与验收

本轮目标：按§6普通moneyflow合同实现独立日批Raw/Silver候选能力。依据本地0170接口文档、P0分页实测及本轮MCP实测。20260930全市场显式20字段返回5572行，包含348行.BJ；000001.SZ默认20字段与全市场样本一致，额外显式trade_count返回78542。trade_count不属于本次Prod raw的20字段投影，继续显式只取批准字段，不能自动扩充合同。

| 开发硬口径 | 实现与验证要求 |
| --- | --- |
| 一个数据集/一个交易日/全市场 | dataset=moneyflow；trade_date+ts_code唯一键；不传ts_code、不读股票池、不按交易所/上市状态过滤；真实5572行全部读回含348行.BJ |
| 独立20字段和物理类型 | ts_code在trade_date之前；9个量字段BIGINT、9个金额DECIMAL(20,4)，全部数值可空；量手、金额万元、负值及源净额保留，不换算或重算 |
| 请求量/分页/时间 | limit=2000，每轮offset从0递增；5572行3页，两轮通常6请求；间隔至少60秒，两轮及重试累计64请求/300秒，单次30秒；满2000行须取结束页，20000行上限22请求；空结果未就绪 |
| 内存和持久化 | 进程峰值768MiB，DuckDB512MB/1线程/禁止spill；Python仅一页JSON，SQL多路径提取与转换，逐页保存、每轮落Parquet；不得加载全日Python行用于正式转换；真实5572及20000行隔离压力验证 |
| 严格转换/完成 | BIGINT小数与64位溢出、金额超4位/16整数位、非有限值/boolean拒绝；重复键/错日/字段增删拒绝；两轮全字段一致；Silver仅日期转换，hash/物理行数/来源证明再次对账 |
| 取消/失败/隔离边界 | 每页及等待检查取消，失败留下未就绪候选证据；本轮仅临时隔离目录，不写正式Lake/DG事件/分区，不执行历史bootstrap；正式提升与续跑属于P3 |
| 配置来源与生效 | 复用run_contracts/moneyflow.py集中预算及固定moneyflow合同，无新增env/Settings/DB/运营输入；collector/writer/check消费，receipt显示请求/重试/行数/耗时/峰值；随代码发布生效 |

复用审计：CodeGraph explore核验合同→collector→Raw/Silver writer→physical checks及三类板块测试调用链。5个moneyflow_board候选模块整体迁移为moneyflow_daily，固定dataset选择独立合同；所有实现、测试、保护runner精确文件清单同步迁移，不保留旧入口或别名。普通moneyflow加入候选白名单，只扩展BIGINT校验及无可空文本列的合法情况；三个板块的字段/业务键/请求scope不变，大盘单行模块不变。尚无正式API/前端/catalog/Dagster资产消费者，不改变主体依赖矩阵或共享TushareResource行为。

### 本轮实现和逐项对账

| 约束 | 当前代码落点 | 验收证据 |
| --- | --- | --- |
| 独立字段/类型/主键/全市场 | run_contracts/asset_column_schemas.py、run_contracts/moneyflow_daily.py | 独立字面量20字段顺序/类型；5572源行全字段读回一致，含348行.BJ；构造退市代码不裁剪；请求仅date/limit/offset，无对象池或证券枚举 |
| 数值/单位/NULL保真 | run_contracts/moneyflow_daily.py、io/moneyflow_daily_raw_writer.py | 9个BIGINT逐字段±64位边界/NULL通过，小数与溢出拒绝；9个金额逐字段溢出/多余小数拒绝，正负DECIMAL(20,4)极值通过；全部NULL原样读回，源净额与合计不一致仍保留 |
| 分页/共享预算/取消 | source_readiness/moneyflow_daily.py | 3页×2轮=6请求，20000行22请求含结束页；超单页/单轮、缺schema、空、跨页重复拒绝；重试累计、不重置预算；逐页与60秒等待取消，耗时包含转换与等待 |
| 完成/来源证明 | checks/moneyflow_daily.py、io/moneyflow_daily_silver_writer.py | 两轮数量/键/任一数值改变阻断；Raw/复核hash和物理行数对账；receipt身份/来源/scope数量篡改拒绝；Silver仅日期变DATE；坏schema/日期/重复物理文件拒绝 |
| 资源与隔离 | io/moneyflow_candidates.py及上述writer | 768MiB守卫、512MB/1线程/0spill；正式/退役/跨数据集目录、覆盖和未知数据集拒绝；逐页落JSON、每轮落Parquet；无正式Lake或DG写入 |

普通moneyflow独立测试127项，加P1及请求策略225项，合计352项通过。仅将压力样本由常量数值强化为真实5572行数值循环后，对该测试再次验收通过。受保护治理runner为12项+474个子测试通过，静态run-contract为113项通过；精确源码清单只替换5个迁移文件名，未扩大网络/正式路径权限。修改文件默认Ruff及全src/tests致命错误基线通过。CodeGraph explore审计完整实现/测试影响面，sync/status索引同步；无新增API/前端/Prod合同消费者或依赖矩阵变化。

### 隔离性能和物理证据

| 样本 | 源/Raw/Silver行数 | 请求/页文件 | Raw/Silver字节 | 全候选字节 | Raw到Silver耗时 | 峰值RSS |
| --- | --- | --- | --- | --- | --- | --- |
| MCP真实20260930 | 5572/5572/5572，reject=0，全字段差异=0 | 6/6 | 541201/541177 | 6908211 | 0.713秒 | 201.0MiB |
| 真实数值循环、唯一代码压力样本 | 20000/20000/20000，reject=0 | 22/20 | 1756537/1756513 | 24262085 | 2.110秒 | 419.7MiB |

两个样本分别在新进程、临时目录验证，60秒等待及请求间隔用fake clock模拟，耗时不含真实网络和等待；不能当成盘后真实日更耗时。压力样本保留真实金额/量差异，不仅重复同一行常量；进程峰值仍低于768MiB，不调整门禁。MCP本轮不暴露limit/offset，分页真实源证据沿用P0 SDK的2000/2000/1572，本轮验证collector精确参数与全部样本转换。源码、公开fixture及[结构化证据](/Users/congming/github/goldenshare/lake_console/reports/moneyflow_p2_moneyflow_evidence_20261007.json)留档。历史全量耗时、长任务恢复、磁盘预算与正式原子提升仍由P3实测，不从本轮日样本外推完成。

历史状态：P2普通moneyflow候选能力及隔离验收已完成并提交973d580d；当时下一轮为moneyflow_dc，当前进度见§14。P2整体未收尾，P3/P4/P5尚未执行。

## 14. P2 moneyflow_dc开发约束与验收

普通moneyflow已提交973d580d。本轮按管理员指令推进moneyflow_dc，继续一个数据集、一个日分区的候选能力开发和隔离验收。依据§6 DC个股7A卡、本地0349接口文档、P0真实分页和本轮MCP实测。显式15字段的20260930点查询得到6024行且键全部唯一：SZ3154/SH2522/BJ348。000001.SZ默认15字段与全市场样本一致，显式身份/名称/主力净额字段亦一致。源数量高于普通moneyflow并非错误；只保留本接口事实，不用其他接口或股票池裁剪。

本地0349写单次最多6000条，MCP元数据写8000；本轮实际单次返回6024，已超本地描述。P0已实测2000/2000/2000/24分页，实施仍固定limit=2000，不用单次上限作为全日完成判断。无参数/对象/区间行为沿用P0证据，不将无参近期窗口当成完整历史。

| 硬口径/性能与配置 | 本轮落点和验收要求 |
| --- | --- |
| 身份与字段 | 独立15字段，trade_date+ts_code键；name可空且不作为键；金额万元、价格元、比例%保持，源净额不重算；固定schema选择与候选白名单仅新增moneyflow_dc |
| 请求量与范围 | 1日、1全市场scope，无代码枚举/对象池/上市状态或市场过滤；每轮6024行4页、两轮8请求；显式date/15 fields/2000/offset，不传content_type；每轮20000上限22请求含两次结束页 |
| 持久化和扫描 | 真实样本8页JSON、3个Parquet与receipt共12文件；压力20页JSON、3Parquet与receipt共24文件；只在临时隔离目录，SQL按页转换和全字段集合对账，无join或全日Python转换；正式同文件系统提升/checkpoint/续跑仍归P3 |
| 预算与拒绝 | 64请求/300秒累计含重试、转换和60秒间隔；768MiB峰值、DuckDB512MB/1线程/0spill；页超2000、日超20000、缺字段/错日/重复/数量或全字段不稳定阻断；空结果未就绪，不补零或去重 |
| 严格精度 | 金额DECIMAL(24,4)，close DECIMAL(18,4)，涨跌幅/占比DECIMAL(10,4)；NULL和负值原样保留；舍入、溢出、boolean/非有限值拒绝；全部字段逐项正反验证 |
| 隔离验收和耗时 | 6024真实值读回差异0/reject0；20000真实数值循环压力及超限/取消验收；预算预计60秒等待加8个请求和日转换，网络未测前不承诺真实日更耗时；候选空间按真实压测实录；不运行正式DG/Prod/Lake写入 |
| 配置与影响面 | 复用run_contracts/moneyflow.py集中常量、paths.py及既有resource凭据/30秒超时，无新增env/Settings/DB/运营输入；collector/writer/check通过固定dataset消费，receipt保存源身份、数量/请求/重试/耗时/峰值；发布代码生效 |

CodeGraph explore核验daily schema、collector、Raw/Silver writer、checks及4个已有数据集测试链；当前复用行为符合本卡，仅扩展独立字段合同和dataset白名单，通用算法不改。既有负例中的“未接入moneyflow_dc”将在本轮同步改为尚未接入moneyflow_ths，保留未知dataset禁止路径。没有正式API/前端/catalog/DatasetDefinition消费者变更，不改变架构依赖矩阵。

### 实现与硬口径对账

| 约束 | 代码与测试落点 | 验收结果 |
| --- | --- | --- |
| 独立身份/15字段/主键/单位 | asset_column_schemas.py、moneyflow_daily.py；test_moneyflow_moneyflow_dc.py | 字面量字段顺序和Raw/Silver类型，金额万元/价格元/比例%原样读回；6024行全部保留含BJ348；同名称不同code合法，同code换名称仍为重复，NULL name合法；源净额不等于大小单合计也不改写 |
| 严格精度和NULL | 复用daily SQL数值与文本校验；独立12数值字段逐项测试 | 各字段正负最大精度通过，超4位小数/整数位溢出/boolean/非有限值逐字段拒绝；NULL与全0值保留，不当成停牌过滤条件；空code/错日/非法name/unsafe DOUBLE拒绝 |
| 分页/两轮完整集合/预算 | source_readiness/moneyflow_daily.py、io/moneyflow_daily_raw_writer.py | 每轮0/2000/4000/6000两轮8请求，全字段双向EXCEPT差异0；名称/数字/键/数量修订均阻断；满页结束页、跨页重复、超页/超日、请求预算/重试、转换耗时与取消测试通过 |
| 来源证明与物理对账 | checks/moneyflow_daily.py、io/moneyflow_daily_silver_writer.py | receipt来源/身份/行数/scope/hash/累计时间再次核验；篡改、坏schema/日期/键、重复/业务差异、覆盖/跨dataset文件、正式和退役目录拒绝；Silver只改日期 |
| 配置/回归边界 | io/moneyflow_candidates.py、新增DC固定schema选择；3个既有测试文件更新尚未接入负例 | 通用collector/writer/check算法和预算不改；未知dataset负例迁为moneyflow_ths，跨dataset禁止仍保留；无新增可编辑参数、正式资产/编排或依赖方向 |

新增113项独立测试通过；普通moneyflow、P1四数据集与请求策略352项回归通过，共465项。修改文件默认Ruff规则与全src/tests致命错误基线全部通过。受保护治理12项+474子测试、静态run-contract113项通过，runner精确源码/隔离权限清单没有修改。CodeGraph explore审计前述复用入口、调用链、测试消费者及跨数据集边界，sync/status索引同步；无正式API/前端消费者需要迁移，主体依赖矩阵不变。

### 隔离性能与来源证据

| 样本 | 源/Raw/Silver | 请求/页文件 | Raw/Silver字节 | 全候选字节 | 处理耗时 | 峰值RSS |
| --- | --- | --- | --- | --- | --- | --- |
| 20260930真实MCP | 6024/6024/6024，reject0，15字段差异0 | 8/8 | 406655/406631 | 5828098 | 0.679秒 | 246.2MiB |
| 真实数值循环且代码唯一 | 20000/20000/20000，reject0 | 22/20 | 1069973/1069948 | 18523173 | 1.601秒 | 379.2MiB |

两次测量分别使用新进程和临时目录；含Raw/Silver生成及物理读回，网络、1秒请求间隔和60秒稳定等待由fixture/fake clock替代，不代表真实盘后耗时。压力样本使用真实字段数值和名称，未弱化预算或开启spill。完整源分页真实行为沿用P0 SDK证据，本轮MCP核验身份/默认/显式字段并用真实6024行逐字段对账。源单次上限差异已补回本地0349文档，未改默认分页或运营输入。[结构化证据](/Users/congming/github/goldenshare/lake_console/reports/moneyflow_p2_moneyflow_dc_evidence_20261007.json)及公开fixture留档。

历史状态：moneyflow_dc候选能力及隔离验收完成，已提交79514a11；当时P2剩moneyflow_ths，当前进度见§15。P3历史bootstrap/正式提升与恢复、P4正式DG编排/事件、P5真实新日更尚未执行，不能视为七数据集已正式接入。

## 15. P2 moneyflow_ths开发约束与验收

moneyflow_dc已提交79514a11。本轮按管理员指令推进moneyflow_ths候选能力，依据§6 THS个股7A卡、本地0348文档、P0分页证据与本轮MCP实测。20260930显式13字段得到5215行，SZ2899/SH2316，业务键全部唯一；000001.SZ默认13字段及显式date/code/name/latest/net/net_d5与全市场样本一致。实测本日不含BJ，只保留源结果，不从另一个接口补股票；通用身份合同也不禁止未来或历史源返回BJ。

| 硬口径/性能与配置 | 实现点与正反验收要求 |
| --- | --- |
| 独立13字段/主键 | schema与daily固定选择新增moneyflow_ths，主键trade_date+ts_code，name可空且不入键；latest保留字段名，禁止替换为DC的close |
| 五日净额与单位 | 金额万元、latest元、占比/涨跌幅%；net_d5_amount是源五日主力净额，原样保留且不依赖前4个分区，不用日净额重算；NULL/负值/零值不改写 |
| 范围/请求/文件 | 1日×1全市场scope，无股票池/证券枚举/市场过滤；显式date/13 fields/limit2000/offset，实际每轮3页、两轮6请求；候选6页JSON+3Parquet+receipt共10文件，20000上限两轮22请求/24文件 |
| SQL扫描与预算 | 按页JSON多路径提取、SQL转换/COPY/全字段集合校验，无join或全日Python转换；64请求/300秒累计含重试/转换/60秒间隔；768MiB峰值、DuckDB512MB/1线程/0spill；真实5215和20000真实数值循环压力测量耗时/空间 |
| 严格精度/完成 | 5金额DECIMAL(24,4)、latest DECIMAL(18,4)、4比例DECIMAL(10,4)，逐字段正负边界/多余小数/溢出/非有限值/boolean测试；错日/重复/缺字段/串字段阻断；两轮全部字段稳定、hash和行数物理对账，Silver仅日期转换 |
| 失败与隔离 | 每页和等待检查取消，超页/超日/请求/时间/内存失败留下未就绪候选；不覆盖、不补空、不去重；仅临时隔离目录；正式原子提升/checkpoint/退出续跑仍归P3，正式DG编排归P4，新日更实测归P5 |
| 配置和生效 | 复用moneyflow.py预算、paths.py及resource凭据/30秒超时，不新增env/Settings/DB/运营输入；collector/writer/check按固定dataset消费，receipt记录身份/请求/重试/行数/耗时/峰值，随代码发布生效 |

CodeGraph explore已审计daily合同、分页collector、Raw/Silver writer、checks及5个既有消费者测试；通用算法符合本卡且不修改。既有“尚未接入moneyflow_ths”负例迁为明确unknown_moneyflow，保留未知dataset查询与IO前拒绝以及跨dataset保护，不用已接入数据集作“未知”样本。新增范围只包含独立schema、白名单、公开fixture、测试及原方案对账，无Prod DatasetDefinition/API/前端/catalog或架构依赖矩阵变化。

预估日执行为60秒稳定间隔加6请求与日文件转换，不在网络未实测时承诺精确耗时；候选磁盘用下述实际fixture/压力结果核实。P0真实源分页为2000/2000/1215，MCP不提供limit/offset，本轮验证当前collector精确参数与完整5215行读回。

### 实现与硬口径对账

| 约束 | 代码与测试落点 | 验收结果 |
| --- | --- | --- |
| 13字段/独立身份/主键 | asset_column_schemas.py、moneyflow_daily.py、moneyflow_candidates.py；test_moneyflow_moneyflow_ths.py | 字面量字段顺序和物理类型；真实5215行、SZ2899/SH2316全字段差异0；NULL名称合法，同code换name重复拒绝；构造BJ/退市代码不裁剪，实际样本不自行补BJ |
| latest/源5日净额/单位 | 独立THS schema与日期-only Silver writer | latest仍为最新价元，net/net_d5及大小单金额万元，比例%；当日孤立候选保留与日净额不同的五日净额，不读取前四日；最新价改名close、缺net_d5均拒绝；两轮仅latest或net_d5变化仍阻断 |
| 数值/NULL/精度 | 复用daily SQL校验，独立10数值字段逐项正反测试 | 5金额/1价格/4比例全部正负边界通过，多余小数/溢出/boolean/非有限值拒绝；NULL/零值/负净额保留，净额不重算，unsafe DOUBLE阻断 |
| 有界分页/失败/取消 | 复用collector/Raw writer/checks | 实际两轮6请求；满页结束页、跨页重复、超页/超日、共享请求与时间预算、重试累计、页后与等待取消均通过；两轮name/键/值/数量修订拒绝，失败候选不就绪 |
| Silver/物理来源 | daily Silver writer/checks | receipt身份/来源/行数/scope/hash/累计耗时再次对账；坏文件/schema/日期/键/重复/业务差异、跨dataset、覆盖、正式及退役目录拒绝；Silver仅日期类型变更 |
| 配置/消费者迁移 | 固定THS schema/白名单及4个既有测试文件 | 未改变通用算法、预算、资源和正式编排；未知dataset样本统一为unknown_moneyflow，仍在源请求和IO前拒绝；无新增配置或反向依赖 |

新增THS个股104项及既有465项，七数据集/请求策略联合569项通过。修改文件默认Ruff及全src/tests致命错误基线通过；受保护治理12项+474子测试、静态run-contract113项通过，保护runner源码清单/隔离权限没有变更。CodeGraph explore审计合同→collector→Raw/Silver→checks及已有5个消费者测试链，sync/status索引同步；没有正式API/前端/Prod合同消费者迁移或主体依赖矩阵变化。

### 隔离性能与物理证据

| 样本 | 源/Raw/Silver | 请求/页文件 | Raw/Silver字节 | 全候选字节 | 处理耗时 | 峰值RSS |
| --- | --- | --- | --- | --- | --- | --- |
| 20260930真实MCP | 5215/5215/5215，reject0，13字段差异0 | 6/6 | 336371/336347 | 4498646 | 0.602秒 | 270.2MiB |
| 真实数值循环、代码唯一 | 20000/20000/20000，reject0 | 22/20 | 1142325/1142300 | 16802274 | 1.457秒 | 330.9MiB |

两样本各在新进程、临时目录生成并读回；耗时含候选Raw/Silver与物理对账，不含真实网络、1秒限流等待或60秒稳定间隔。压力样本保留真实名称和数值，没有扩大768MiB/512MB门禁或开启spill。不能将本轮性能或成熟历史样本稳定视为盘后真实新日更验收。[结构化证据](/Users/congming/github/goldenshare/lake_console/reports/moneyflow_p2_moneyflow_ths_evidence_20261007.json)和公开fixture留档。

历史状态：moneyflow_ths候选能力及隔离验收完成，当时P2具备收尾条件。其修改由本次提交归档；最新P2收尾/P3开发进度见§16～17，正式历史bootstrap、DG编排与新日更仍未执行。

## 16. P2候选能力阶段对账

| 方案P2退出要求 | 证据 | 当前结论 |
| --- | --- | --- |
| 三个个股逐个独立Raw/Silver合同和候选 | 普通§13、DC§14、THS§15，各自字段/类型/键/单位/目录/receipt | 完成候选开发，不合并来源、不改变Prod入口 |
| 股票范围与全字段精度 | 5572/6024/5215真实值全部读回差异0；BJ/退市/NULL/零值/负值及全部数值字段边界正反样本 | 保留各源范围，不能声称三个源证券集合相同或绝对无遗漏 |
| 分页与有界压力 | 三个20000行样本，两轮各22请求；请求/时间/行数/内存/取消守卫；峰值419.7/379.2/330.9MiB | 均在768MiB门禁内；真实网络耗时与全历史吞吐尚未由本轮证明 |
| 共享能力语义与回归 | CodeGraph调用链核验；七数据集/策略569项，受保护治理与静态合同门禁，Ruff | 合同选择共享流程、独立业务身份；通用算法与正式依赖方向未改 |

管理员2026-10-07要求P2收尾并进入P3。按上述四项退出条件，P2候选能力开发及隔离验收收尾；THS修改及本次收尾记录由本次提交归档。正式样本必须另行冻结命令、日期、读写范围及冲突处理并获批。全历史迁移与14个正式资产接入仍须P3/P4/P5独立验收，不能把P2收尾理解为已正式接入。

## 17. P3历史规划与受限导出SQL开发范围（2026-10-07，旧路线记录）

以下保留402c8452当时的实现和验收。当前§4/§19已替代其代码块读取和后续spool安排；历史数字与测试不作为新路线通过证据。

当时依据§3～5及原方案P3，先实现纯历史规划器`defs/bootstrap/moneyflow_history_plan.py`和受限SQL builder；入口只接受单个批准dataset、明确截止日和有界逐日计数，不读取数据库、Lake或instance，不创建CLI/APPLY入口。七表分别规划，不合并数据。验收读取P0公开逐日计数CSV，只产生临时/报告证据。

| 硬口径 | 代码与验收落点 |
| --- | --- |
| 七张raw_tushare表/固定业务列；不能任意SQL、标识符或来源 | schema选择器复用当前Raw/Silver字段合同；未知dataset与内部字段负例，SQL只生成受限COPY TO STDOUT |
| 只规划Prod已有日期；不生成缺日或改变历史分类/覆盖 | 输入非空、日期唯一、行数正整数且与distinct key数一致；历史2行日、行业独有早期日与缺日样本保留 |
| 写窗口年内≤20日、≤100000行；六表读窗相同 | 贪心批次划分及边界测试；单日超过行数预算拒绝，不拆日伪装完整 |
| 普通moneyflow读unit按(ts_code,trade_date)≤100000 | 计划记录预期行数及后续待CSV读回的边界；下一unit必须传实际after_key，复核可指定实际through_key；不从日期计数编造证券边界，禁止OFFSET |
| 来源计数/schema/计划变化阻断；计划不等于执行许可 | 确定性hash包含逐日来源计数、Raw/Silver字段、键和读写预算；SQL生成前重建并核验计划，篡改与旧schema负例 |
| 每unit只读、4条SQL、120秒 | BEGIN READ ONLY / SET LOCAL / COPY / ROLLBACK；显式日期格式、NULL文本和排序；SQL静态正反验收，不用正式资源执行测试 |

配置审计：新增`MONEYFLOW_HISTORY_MAX_ROWS_PER_UNIT=100000`、`MONEYFLOW_HISTORY_MAX_DATES_PER_WINDOW=20`、`MONEYFLOW_HISTORY_MAX_DATE_FACTS=20000`、`MONEYFLOW_HISTORY_SQL_TIMEOUT_SECONDS=120`，集中于`defs/run_contracts/moneyflow.py`。前三项约束sourceunit/窗口/规划输入，最后一项约束生成SQL；仅本历史planner/builder和测试消费，代码发布生效，无env/数据库/页面开关。20,000条规划日期事实的上限约束输入及排序内存，当前七表共7,804条；它不是历史业务行数上限。后续执行器仍须实现§4全部累计时间/空间/内存/checkpoint门禁，本轮不宣称这些运行期门禁已落地。

已使用CodeGraph explore审计既有bootstrap与资金流合同消费链。既有ETF bootstrap混合Tushare采集、基础资产与分区语义，不适合本族Prod历史来源；不复用其计划/批准状态。只复用资金流固定schema/date校验，历史规划不调用日更collector、两轮稳定receipt或DC三分类每日完整判断。新增module无asset/job/sensor/check定义，不改变Prod DatasetDefinition、API/前端和主体依赖矩阵；保护测试runner只增加该纯module精确只读源码路径。

本轮完成后P3仍需：有界CSV流式导出与独立来源复核、逐unit checkpoint、CSV→spool→分日候选、历史校验、同文件系统提升及故障/取消/退出/续跑/幂等验收。之后才形成正式样本命令与精确范围供批准；正式全量文件和事件不能提前标完成。

### 本轮实现与隔离验收结果

上述planner/builder已实现。按P0逐日CSV重建七个独立计划，与§4基线逐表一致：共21,160,938行/7,804个数据集日期、347个sourceunit、423个写窗口、15,608个预计正式两层文件。两遍来源读取预计694事务，加至多14统计连接为708连接、2790条SQL。这些是规划数量，文件尚未生成，未重新查询当前Prod。普通141个读unit只冻结行数和续跑方式，实际after/through边界必须由后续CSV/checkpoint证明，不能拿计划hash充当来源内容hash或执行批准。

基于同一公开计数证据的新进程规划及七表首unit SQL生成耗时0.057秒，峰值RSS79,970,304字节（76.3MiB）。只处理有界日期元数据，不含导出、DuckDB转换或提升耗时，不能据此推断历史执行吞吐。源CSV证据hash、逐表schema/count/plan hash和边界待验状态在[moneyflow_p3_history_plan_evidence_20261007.json](/Users/congming/github/goldenshare/lake_console/reports/moneyflow_p3_history_plan_evidence_20261007.json)留档。

新增66项测试包含七表全范围真实计数对账、年界/20日/100000行、缺日/2行历史、未知源/非法计数/日期/键/超限generator、计划篡改、固定SQL及字面量转义、下一unit缺边界拒绝和无执行入口静态门禁。新增与七数据集/策略联合635项通过；最终NULL字面量改为显式E字符串，避免服务端standard_conforming_strings差异后，66项定向再验通过。SQL排序使用源DATE列而不是to_char输出别名，不为CSV日期格式引入全量排序表达式。受保护治理12项+474子测试、静态合同113项通过；修改文件默认Ruff、全src/tests致命错误基线及文档完整性通过。CodeGraph sync/status已同步，runner仅新增一个精确只读源码路径，没有扩大资源写入或网络权限。

P3首轮历史规划能力完成，整个P3未完成；下一轮是有界导出与checkpoint开发/隔离恢复验收。本轮无Prod/Lake/DG正式执行，也未创建APPLY命令或将计数计划标为正式来源内容已复核。

## 18. P3有界导出与checkpoint开发范围（2026-10-07，旧路线记录）

以下保留ada58b50提交的旧来源CSV实现/测试，当前路线和下一轮工作以§19为准。THS、P2收尾及P3首轮规划已提交402c8452。当时只实现历史来源CSV导出、独立复核与跨进程checkpoint；不做spool/Parquet转换、正式提升、资产或事件接入。新增`moneyflow_history_export.py`负责单unit状态机、`moneyflow_history_csv.py`负责列式校验、`moneyflow_history_source.py`负责现行psql入口流式适配。测试使用隔离目录、可控COPY来源及真实公开fixture，不读取正式数据库/Token/Lake/instance。

| 硬口径与预算 | 落点/验收 |
| --- | --- |
| 只能受限七表SQL，每次COPY一个unit，只读/120秒 | source adapter自行调用§17 builder，沿用bash scripts/psql-remote.sh -f及安静psql参数，禁止任意SQL/连接字符串/来源开关；两个64KiB管道缓冲，stderr不回显；取消/超时终止整个子进程组 |
| 单CSV≤32MiB、来源所有文件≤8GiB、总执行≤12小时、RSS≤768MiB | 集中常量；流写前后与等待期间检查；開始磁盘空闲≥64GiB。来源文件计量含失败现场和复核文件；后续32GiB总占用、st_dev及spool上限仍在转换/提升阶段验收 |
| 默认单writer、逐unit推进，不领取后续unit | 单unit API要求前序来源unit已verified，普通下一页边界从前序CSV证明读取；不提供并行/CLI入口，本阶段尚不允许正式运行；正式入口仍须维护窗口/唯一writer门禁 |
| 来源行数/字段/日期/唯一键/精度严格，历史低覆盖和DC早期分类保留 | 固定列顺序header，DuckDB512MB/1线程/0spill；CSV一次加载临时关系后做SQL聚合/精度/键验证，不拉业务行到Python；普通代码块校验排序和前后边界，六表逐日期计数与计划一致；DC允许历史行业独有日、代码空值 |
| 原子单文件持久化、checkpoint与来源证明独立 | history_export独立staging子目录、独占attempt目录；CSV完整校验/fsync后os.replace，checkpoint记录plan/schema/count hash、unit、边界、path/hash/rows、阶段、数量/字节/更新时间。CSV rename与checkpoint不是整体事务 |
| 取消/退出/中途崩溃/幂等/来源变化 | 阶段exporting/exported/verifying/verified/blocked；恢复校验已完成CSV hash。rename已完成而checkpoint未更新时重新审计并接回；partial保留并新attempt重跑；同一范围两次CSV hash/行数/键一致才verified，差异blocked，禁止覆盖/自动接受新值 |
| 不绕过累计时间预算 | 每attempt先持久化120秒预算预留，正常结束/取消按实际耗时结算；未正常退出的attempt保留预留，恢复时不会免费重置预算。预留是保守计费、不是声称实际耗时120秒 |

配置审计：在`defs/run_contracts/moneyflow.py`新增`MONEYFLOW_HISTORY_MAX_CSV_BYTES=32MiB`、`MONEYFLOW_HISTORY_MAX_SOURCE_BYTES=8GiB`、`MONEYFLOW_HISTORY_MAX_ELAPSED_SECONDS=43200`、`MONEYFLOW_HISTORY_MIN_FREE_BYTES=64GiB`、`MONEYFLOW_HISTORY_STREAM_BYTES=64KiB`；沿用120秒/RSS/512MB/线程常量。只供上述三个helper及测试消费，代码发布生效，无env/Settings/数据库/页面输入。checkpoint仅作为已批准离线来源工作证据，不新增运行状态事实源或catalog。正式路径沿用当前paths.py及staging guard，恢复路径只由固定目录规则生成，不接受checkpoint任意路径。

性能范围：最多100000业务行/32MiB一个sourceunit；初导出+复核每unit两次COPY；每CSV一次列式加载，后续校验扫描内存关系，最多20000条日期元数据。每attempt至多SQL/partial/CSV与checkpoint文件，不把完整业务CSV/行列表载入Python。P0的10万行COPY约22.673秒仍是规划依据，本轮隔离测试只验证适配器/持久化/校验/恢复成本，不代替正式年度/分桶吞吐。全部来源CSV仍最多347×2个成功文件，失败现场按8GiB共同计费并超限阻断，不清理现场以绕开预算。

CodeGraph explore已核验planner→builder和既有候选路径/连接/hash消费链。日更Raw/Silver stable receipt不能充当Prod历史证明，日更DC三分类完整check也不能直接复用；只复用固定schema、数字lexical SQL和受限DuckDB连接。主体依赖矩阵/API/Prod合同不变；受保护runner仅追加新helper精确源码路径。正式导出与正式写入本轮均未执行。

### 实现细节与验收（本次提交归档）

三个helper已实现。adapter通过既有脚本的`--env-file <repo>/.env.web.local -f <attempt>/source.sql -- -q -X -v ON_ERROR_STOP=1`固定现行连接文件，防止调用进程的ENV_FILE改变来源；不向调用方暴露环境文件/DSN参数，不改脚本本身。已有PSQL_BIN选择仍由脚本处理。本轮没有读取或输出连接文件内容、Token或数据库凭据。

CSV先分64KiB块计算hash、引号字节奇偶和末尾换行，拒绝不完整传输，再做列式字段/键/日期/精度校验。隔离负例发现DuckDB strict_mode仍可能忽略末尾未闭合引号，不能只凭行数通过；该样本现明确拒绝。采用`allow_quoted_nulls=false`，区分未加引号的NULL标记和加引号的真实`\N`文本。业务行不拉回Python，业务校验留在DuckDB临时关系。

恢复时重审完成CSV的hash及真实键/计数证明，不信任checkpoint可编辑的last_key。有界本地重审会额外扫描CSV，不新增Prod查询，也纳入本操作时间预算。首次开始须64GiB空闲；已有冻结操作恢复时检查下一双CSV的容量，不重复要求初始64GiB，以免恢复被自身文件阻断。progress保存阶段、unit、完成/总数、字节、实际/保守预留时间、COPY事务尝试数和wall-clock更新时间；CSV与checkpoint分别fsync和replace。没有并行或全历史运行入口，调用者须独占操作目录。

新增58项通过，含七表独立成功/幂等、取消、阶段恢复、实际os._exit后新进程续跑、rename与checkpoint间退出、同键同行数值变化、修改边界/路径、残缺CSV、源子进程组终止及资源拒绝。联合plan66项和候选/策略569项共693项通过（48.83秒）；固定连接文件参数调整后58项再验通过。受保护治理12项+474子测试、静态合同113项、默认Ruff和全src/tests致命错误基线通过。CodeGraph sync/status与文档/链接检查通过。

| 隔离样本 | 源/导出/复核行数 | CSV每份字节 | 导出/校验/复核耗时 | 新进程峰值RSS |
| --- | --- | --- | --- | --- |
| 普通moneyflow公开真实数值fixture | 5572/5572/5572，reject0 | 747817 | 0.439秒 | 196.3MiB |
| 普通moneyflow真实数值循环、100000唯一测试代码 | 100000/100000/100000，reject0 | 13427932 | 2.924秒 | 278.5MiB |
| moneyflow_ths公开真实数值fixture | 5215/5215/5215，reject0 | 517168 | 0.317秒 | 194.0MiB |

各样本独立新进程/临时目录流写，两份CSV hash、键/日期/精度一致；完成后幂等恢复重审，COPY仍为2次。压力CSV低于32MiB，峰值低于768MiB；无spill、扩展下载或扩大预算。数据来自公开MCP fixture并适配Prod CSV日期格式，不是本轮真实Prod导出；耗时不含网络/数据库，不能作为全历史SLA。[结构化证据](/Users/congming/github/goldenshare/lake_console/reports/moneyflow_p3_history_export_evidence_20261007.json)留档。

旧来源unit能力已提交ada58b50，整个P3尚未完成。当时的CSV→spool步骤已取消，下一轮按§19迁移日期直接生成候选和来源复核，之后才是正式提升与物理对账。全量入口还须串起来源统计刷新/内容复核、七表合计SQL/连接/时间/空间预算和唯一writer。本helper处理单个独立dataset来源操作，不把各自12小时/8GiB门禁冒充七表合计门禁。正式样本仍须精确命令与范围批准，来源CSV verified不代表正式数据或DG事件ready。

## 19. 日期直接生成的实现与验收细则（2026-10-07，当前方案）

### 19.1 目的与明确边界

管理员已批准七表按日期批次读取并直接生成每天的候选，取消旧代码keyset导出和spool。当前链路如下：

```text
冻结一个dataset的一批日期及逐日行数
  → Prod只读COPY这一批日期，有界内存接收
  → DuckDB校验字段/键/数值，直接生成每日Raw候选
  → 对应Raw直接生成每日Silver候选
  → 独立重读相同日期批次，与候选逐键逐字段复核
  → 全部候选校验通过，逐文件提升并checkpoint
```

“一次生成”表示业务输出第一次落盘就是最终每日结构的Raw/Silver候选；仍有必要的文件读回、Raw→Silver转换和独立来源复核。没有持久化来源CSV、第二份复核业务文件、年度spool或按代码生成后的重新归堆。正式目标仍为paths.py定义的Raw/Silver路径，staging只在`/Volumes/datasource/data_lake_staging`；不会新增Lake层级或合并七个dataset。

### 19.2 日期plan与只读SQL

1. 每个unit包含dataset、unit_id、明确有序日期集合、逐日row_count/distinct_business_keys、历史实际分类集合和schema/count/plan hash。年内≤20日、总量≤100000行；普通moneyflow与其他六表使用同一日期规划语义。日期缺口不扩成空成功，低覆盖和早期DC仅行业的历史事实保留。
2. 查询只允许该dataset固定表和业务字段，条件使用明确日期集合。排序采用源DATE字段和同日业务键；moneyflow不再使用(ts_code,trade_date)范围条件、after_key/through_key、深OFFSET或代码循环。SQL按行数上限+1做溢出探测，出现第100001行即拒绝，不能用LIMIT100000静默截断。单日自身超100000行则停止重新评估，不按代码切分。
3. 只通过现行`bash scripts/psql-remote.sh --env-file <repo>/.env.web.local -f <受控SQL> -- -q -X -v ON_ERROR_STOP=1`入口。BEGIN READ ONLY、SET LOCAL 120秒、COPY TO STDOUT、ROLLBACK构成单次短事务；不新增DSN、env配置或数据库直连，不修改脚本/Prod索引。
4. 新plan必须更换路线版本/hash身份；旧代码块计划及exported/verified CSV checkpoint直接拒绝，不能转译边界或保留双轨。旧CSV文件保留为历史现场，不作为新输入，也不在本任务自动清理。

### 19.3 有界接收与直接产出

COPY仍可使用CSV作为传输协议，金额保持十进制文本、NULL为未引号的`\N`、真实同名文本有引号；业务数据不保存成CSV文件。现行adapter保留64KiB块读取及进程组取消，sink改为单批最大32MiB的内存缓冲；不使用会自动落盘的缓冲器。完整COPY成功并核验header/末尾换行/引号完整性后，由局部DuckDB连接的read_csv(path_or_buffer)列式读取可寻址内存对象，显式字段类型，不做自动类型推断、忽略坏行或Python逐行处理。[DuckDB Python关系API](https://duckdb.org/docs/current/clients/python/relational_api)提供该接收入口；现有项目环境、参数和峰值行为仍须P3-A隔离验证，不新增/安装依赖来绕过门禁。

内存关系先保留词法值，复用当前严格数值精度/整数/溢出检查，再显式CAST成合同类型；源DATE转换成Raw的YYYYMMDD，Silver仅改成DATE。批次逐日行数、业务键、分类、NULL/负值按冻结合同验证；大盘1行，其他历史日期按实际来源行数，不套当日上市数或未来DC三类要求。

一批最多100000行，在DuckDB内一次形成合法列式关系；每个日期通过SQL/COPY直接输出各自Raw候选，再从该Raw生成Silver，最多20个日期/40个候选文件。按日期遍历只用于最多20个最终文件的调度，禁止Python逐行insert或扫描所有历史块；不先写一个跨日中间Parquet。生成后释放接收缓冲和临时关系，复核时读取已有Raw，不再同时保留初采全批内存。

独立复核重读完全相同日期集合并在内存解析，与当前批Raw按显式业务字段双向集合差、逐日计数和键唯一性对账；Raw与Silver再按日期类型映射逐字段比较。不能只比较字节数、文件存在或总行数。变化时记差异数量/最多20个样本并blocked，保留第一次候选，不写第二份CSV/Parquet，不自动覆盖。两个短事务的相同结果仅证明该批观测稳定，不宣称全历史跨事务一致快照。

### 19.4 持久化、取消与恢复

unit阶段为planned、reading、candidates_complete、verifying、verified、promoting、complete或blocked；逐日期、逐层记录候选path/hash/rows和正式提升事实。checkpoint包含§4列出的路线身份和累计预算，采用独立临时控制文件fsync/replace；候选文件完成校验后再登记，checkpoint与多文件不称整体事务。

- 接收或候选未完成时退出：内存字节自然丢弃，partial候选留现场；新attempt重读这一日期批次并重新生成，重跑成本最多当前日期unit，不能把半个日期文件当完成事实。
- 完整候选生成后退出：从真实文件核验schema/日期/键/精度/行数/hash，重新做独立来源复核后才能verified；不因JSON标完成便跳过复核。读取尝试和时间预扣，崩溃不重置总预算。
- 提升途中退出：逐文件对账正式hash和候选hash，已提升且一致的文件幂等接回；未提升文件继续，冲突停止。Raw成功但Silver尚未成功时保持未就绪。rename后checkpoint写失败不回滚实际正式文件。
- 每个日期unit、接收块、复核、生成日期文件及提升前后检查取消；正在COPY时停止自有进程组。DuckDB超时/取消使用现有interrupt能力。取消后不领取下一unit，保留已提升文件、checkpoint和异常现场。
- 仅一个writer操作这一范围；历史执行和未来日更互斥。progress每unit及至少每30秒显示阶段、日期批次/当前日期、完成/总量、字节、累计SQL/连接/时间和最后更新时间；全历史ETA在实测前写“暂无法估算”。

### 19.5 预算配置审计与代码影响面

配置迁移已按本节批准边界实施，集中在`defs/run_contracts/moneyflow.py`，只由日期读取adapter、bootstrap writer/planner和保护测试消费，代码发布生效，无新增env/Settings/数据库/页面输入。既有日更常量和消费者不变；引用审计及旧项清零结果见§20；七表全量累计预算仍待操作入口实现。

| 配置/口径 | 新路线用途与迁移要求 | 测试/运维证据 |
| --- | --- | --- |
| 20日期/100000行、120秒/12小时、512MB/1线程/0spill、RSS768MiB、64KiB接收 | 沿用集中边界；七表全部日期unit，重试/恢复计入同一操作与七表累计预算 | 年界/行数/时间/内存/累计预算耗尽负例；显示实际预算和拒绝原因 |
| 旧MONEYFLOW_HISTORY_MAX_CSV_BYTES=32MiB | 替换为接收缓冲字节上限这一明确职责，所有历史调用及测试同步迁移，不留旧名兼容；值不放宽 | 超过32MiB停止；完整传输/引号/NULL负例；无自动落盘或spill |
| 旧MONEYFLOW_HISTORY_MAX_SOURCE_BYTES=8GiB、spool8GiB/65536文件口径 | 来源CSV及spool均取消；旧来源文件预算常量与消费者退出新链，不能用于允许额外中间业务文件 | 隔离执行产物清单只有每日候选与控制证据，来源CSV/spool为0 |
| 启动空闲64GiB、新增总占用32GiB | 保留七表合计边界，包含已有失败现场/候选/正式新增输出；恢复按剩余工作检查 | 计量实际文件/空间；不足拒绝，不清理现场、不自动扩大 |
| 截止日、日期集合、operation ID、新plan版本/hash | 显式人工输入/冻结控制证据，不能从cursor或代码键推断 | 旧plan/checkpoint、日期越界、跨dataset、任意SQL/路径拒绝 |

本轮用codegraph_explore核验build_moneyflow_history_plan→history_schema/daily_schema、history_export→plan校验和source→SQL builder链；图未识别全部测试边，以当前test_moneyflow_history_plan/export及七表候选回归直接核验为准。影响范围为历史plan/source/export/csv模块、相应测试和保护runner；复用既有schema、候选路径、严格数值及物理check。没有Web/API/Prod DatasetDefinition消费者迁移，不改变子系统依赖矩阵或其他数据集配置。旧helper迁移前已完成引用审计，当前实现/消费者迁移及CodeGraph补查见§20。

### 19.6 新P3步骤和验收清单

按原方案§24.2的P3-A到P3-F执行；当前下一步是日期查询/接收准入与旧历史代码迁移，不开发spool。模板§7A/§18对账如下：

| 硬口径 | 下一轮代码/测试落点 | 隔离或获准真实验收 |
| --- | --- | --- |
| 七表日期unit、直接每日产物 | history_plan/source、日期writer；清零after/through/last_key和旧CSV入口 | 423批参考计数；SQL日期条件；代码遍历反例；无CSV/spool业务产物 |
| 类型/字段/分类/缺口保真 | 当前schema与strict SQL、Raw/Silver文件check | 七表真实公开样本；早期2行/行业独有/NULL/负数；源=Raw=Silver/reject理由/逐字段读回 |
| 来源变化不能绿 | 日期复核、checkpoint状态和物理check | 同键同量但值变化、缺键/多键、错日、满批+1溢出、残缺COPY反例 |
| 内存/请求/空间有界 | 日期sink、局部DuckDB、累计预算 | 单日与近10万行日期批次，真实日期查询计划/耗时；峰值RSS/32MiB/0spill；中途超限停止 |
| 退出/取消/幂等/冲突安全 | unit checkpoint、逐文件提升、独占writer | 真实子进程退出后新进程恢复；生成/复核/rename边界；状态写失败不回滚；不同st_dev/正式hash冲突拒绝 |
| 正式文件/事件/日更分开 | 精确样本命令、批次CLI、后续P4/P5 | Lake样本/全量、DG事件、日更分别获批并读回；未执行不得预填通过 |

普通moneyflow的日期查询计划、实际索引与吞吐需刷新核验；旧代码块COPY22.673秒和CSV隔离693项测试不证明新方案性能/恢复通过。如果日期路线超预算，应记录证据并修订日期批次或单独提出索引方案，禁止自行回退代码导出、自行改Prod索引或以安装依赖解决。当前已完成日期代码迁移和候选隔离验收（§20）；P3尚未收尾，正式数据、事件和自动化状态未改变。


## 20. 日期历史代码迁移、约束对账和隔离证据（2026-10-07）

### 20.1 目标、改动与边界

依据原方案§24、本LLD§19及接入综合模板§7A/§18，移除旧代码keyset和业务CSV持久化，迁移到固定日期批次直接产出。原设计文档已先提交`44904bb0`；本节记录随后代码迁移，不覆盖§17～18历史记录。

| 文件 | 当前职责及实际变化 |
| --- | --- |
| `defs/bootstrap/moneyflow_history_plan.py` | 七表统一`MoneyflowHistoryUnit(dates,row_count)`，新revision/hash；删除source_units/windows双轨与after/through参数；固定日期IN查询，LIMIT100001 |
| `defs/bootstrap/moneyflow_history_source.py` | 请求只含plan/unit/受控SQL路径，沿用原psql白名单入口、64KiB接收块、stderr排空和子进程组取消 |
| `defs/bootstrap/moneyflow_history_receive.py` | public read_csv(BytesIO)词法接收，严格日期/键/数值/NULL验证、列式CAST、历史文件检查及独立来源差异；不持久化CSV |
| `defs/bootstrap/moneyflow_history_candidates.py` | 单unit内存接收→每日Raw→对应Silver→独立来源复核；逐日hash/checkpoint、真实文件恢复、独占锁和持久化时间预扣 |
| `defs/run_contracts/moneyflow.py` | MAX_CSV_BYTES改为MAX_BUFFER_BYTES=32MiB，MAX_SOURCE_BYTES退出、MAX_DISK_BYTES=32GiB；无旧名兼容，日更常量不变 |
| 测试与保护runner | 删除旧export测试，改为history_candidates测试；plan测试改日期语义，保护精确源码清单替换旧csv/export路径 |

旧`moneyflow_history_csv.py`、`moneyflow_history_export.py`已删除；当前源码中旧参数名仅用于拒绝旧checkpoint和负向测试。所有历史调用方已迁移，没有Web/API/Prod DatasetDefinition消费者；没有新正式asset、job、sensor、partition、事件、CLI入口或配置来源。没有Lake正式写入、数据库写入或依赖矩阵变更。

CodeGraph使用`codegraph_explore`、`codegraph_impact`分析旧plan→schema、export→plan/source、source→SQL及消费者；用全量rg补齐图未覆盖的测试和保护清单。迁移后执行根索引`codegraph sync/status`，四个现行历史模块可在根索引files查询中检出；无需子项目重建索引。仍须真实核验的是Prod日期查询执行计划和全量操作入口，不是未迁移的Web消费者。

### 20.2 硬口径落点与验收

| 约束 | 代码及测试证据 |
| --- | --- |
| 七表独立，日期明确、年内20日/100000行，缺日和早期低覆盖不补造 | planner的日期事实、统一unit、schema/count/plan hash；P0基线、年界/21日/行数/缺口/篡改测试 |
| 不按代码读取，无业务CSV/spool，无第二份复核数据 | date IN +源DATE/同日键ORDER BY；BytesIO→DuckDB SQL COPY每日文件；旧参数TypeError/旧目录拒绝和产物清单断言 |
| NULL/负值/十进制/整数及身份保真 | 关闭自动推断/坏行忽略，na_values与allow_quoted_nulls=False；复用strict numeric SQL并明确CAST；负值/可空身份外字段/带引号NULL文本/溢出与精度负例 |
| 历史分类不套未来要求，源变化不能verified | receive记录unit实际分类；历史物理schema/日期/键检查与Raw/Silver相等，独立来源与Raw双向EXCEPT；早期行业独有、排序变化、同键同量金额变化测试 |
| 恢复按真实候选，取消后不领取新unit | 固定路径、逐日hash/rows复审；完整候选恢复重读来源、不重写文件；接收退出/完整候选退出的新进程恢复，后续unit须前序verified且文件实际通过 |
| 原生计算能取消，预算不放宽 | 100ms watcher+DuckDB interrupt，进程组终止；32MiB/64KiB、120秒/12小时预扣、768MiB/512MB/0spill和空间拒绝测试；单日100000行通过，100001行拒绝 |

实际字段/分类集合并未凭空放入P0只含逐日总数的CSV：日期plan冻结日期/行数/键数，unit初采source_proof记录并持久化真实分类；恢复依据候选与新来源逐字段一致。正式全量来源刷新入口仍需把外部历史分类证据一起冻结，当前helper不是这一入口。

单个操作目录使用fcntl锁，JSON/进度更新在同一锁内串行，独立临时控制文件fsync后os.replace；候选COPY到.parquet.partial，fsync/replace后逐日记hash。候选累计占用以新增文件stat计量，不在每个文件完成后重扫所有此前批次；进入/恢复及异常现场只做受控目录元数据对账。SQL控制文件计入占用；业务数据文件只有每日Raw/Silver。progress持久化阶段、明确日期、当前日期、完成/总unit、接收字节、COPY/连接/SQL数和时间，ETA明确“暂无法估算”。完整unit重放会新增一次来源复核，因此重放不是零COPY；不会改写既有候选。

### 20.3 实测及尚未完成项

本地使用现有DuckDB1.5.2，没有安装依赖。内存read_csv能保持未引号\N为NULL、引号同名文本为字符串，并保持DECIMAL精度；连接关闭后接收对象释放。六个既有公开MCP样本（普通5572、DC6024、THS5215、DC板块1031、THS行业90、THS概念387）在日期路线源/Raw/Silver行数及逐字段相等；大盘1行合约构造样本通过。上述不是本轮真实Prod导出，也不是七表源站重新审计。

10万行压力样本使用普通moneyflow真实数值循环，生成20个日期/每日5000个唯一键；初采与独立复核两次读取，共40个每日文件。最终新进程处理4.381秒、重放2.187秒、峰值398.05MiB；内存接收13420214字节，候选及控制文件19638243字节。隔离测试仅把启动空闲空间探测设为128GiB，没有放宽行数、内存、时间、缓冲或运行空间预算；不作为正式磁盘准入证明。源/Raw/Silver均100000、reject0、差异0，无CSV或spill；重放仅新增一次复核且候选hash不变。最终耗时、峰值RSS、字节、样本hash和当前源码hash见[结构化证据](/Users/congming/github/goldenshare/lake_console/reports/moneyflow_p3_date_candidates_evidence_20261007.json)。耗时不含远端查询、网络、正式提升或事件，不能外推为整个历史完成时间。

最终联合回归691项通过，其中新日期历史专项122项、既有七表/策略569项。受保护治理12项/474子测试及静态合同113项通过，Ruff默认改动检查/全src与tests致命规则及文档完整性检查通过。治理/静态由原保护启动器执行，工具提权仅用于当前环境不支持嵌套sandbox-exec，不扩大正式资源测试权限。真实进程退出分别返回37/38并由新进程成功续跑；接收中退出保留120秒预扣，正常完成初采后退出保留已记录实际耗时，不把它误当未完成步骤的预扣。

本轮仅单dataset单日期unit候选能力。其12小时/32GiB限制作用于该dataset/cutoff操作目录，不可冒充七表合计边界已闭合；全量runner仍须统一累计SQL/连接/重试/时间/空间及日更互斥。正式提升promoting/complete、同文件系统/正式冲突/提升中取消恢复、外部分类冻结和真实Prod日期查询吞吐也尚未实现/验证。本轮不提供APPLY入口，不生成正式Lake或Dagster成功事实。下一步先补真实日期查询准入证据，再按§19/原方案§24逐项实现全量控制和批准范围内的正式样本；整个P3尚未完成。本节代码随后已提交6f7c4ea9，当前只读核验及下一步见§21。


## 21. Prod日期查询与内存接收实测（2026-10-08）

### 21.1 范围、执行依据与边界

管理员要求“提交修改，然后继续推进”。上一轮日期helper、测试和文档已提交`6f7c4ea9`；本轮只推进§19.6所列日期查询/接收准入，不执行正式写湖、索引DDL、DG登记或事件。沿用开发、数据湖接入、Dagster及Prod只读导出skills；CodeGraph explore读取history_export_sql/source/receive链，直接核验实现和消费者。没有业务代码、配置、合同或子系统依赖变化。

连接固定为`bash scripts/psql-remote.sh --env-file <repo>/.env.web.local -f <受控SQL> -- -q -X -v ON_ERROR_STOP=1`；所有事务BEGIN READ ONLY/ROLLBACK，SQL超时120秒。七表共105个字段投影按当前schema白名单，精确日期集合从既有P0逐日计数选择，单日/近期批次/最大行数批次再加两个早期日期；单批年内≤20日/≤100000行，COPY保留LIMIT100001溢出探测。没有重新统计全历史，更未把目录reltuples估值当精确计数。

先用小目录查询核验PostgreSQL16.13、七对象relkind=r、18个索引及批准字段类型，做23个EXPLAIN；日期集合相同的DC板块近期日/近期批次在实际读取时去重，得到22个样本。七个最大行数批次各多读一次，共29次COPY/116条COPY事务语句、806567行；目录/EXPLAIN、一次普通最大批次EXPLAIN ANALYZE及索引大小查询另占3个事务，总计32个。EXPLAIN ANALYZE只针对已冻结的18日/99839行样本，不为摸清规模扫描全表。

### 21.2 实测、数据口径及证据

采用现行PsqlMoneyflowHistorySource、history_candidate_connection和receive_history_rows；临时驱动只建立受限sink，64KiB接收/32MiB上限/512MB DuckDB/1线程/0spill/RSS768MiB。COPY在BytesIO完整接收后做严格词法、日期、主键、字段数值与归一化校验，释放内存，不调用候选writer。本轮不声称已实测每日文件生成、正式磁盘空间或提升。

| 最大行数代表批次 | 日期数 | 源/归一化行数 | 单次接收MiB | 两次COPY秒 |
| --- | --- | --- | --- | --- |
| `moneyflow` | 18 | 99,839 | 15.02 | 12.109 / 14.766 |
| `moneyflow_cnt_ths` | 20 | 7,890 | 0.82 | 0.837 / 1.111 |
| `moneyflow_dc` | 17 | 99,888 | 12.83 | 7.621 / 6.882 |
| `moneyflow_ind_dc` | 20 | 20,620 | 3.70 | 1.869 / 2.067 |
| `moneyflow_ind_ths` | 20 | 1,800 | 0.18 | 0.706 / 0.556 |
| `moneyflow_mkt_dc` | 20 | 20 | 0.00 | 0.430 / 0.428 |
| `moneyflow_ths` | 19 | 99,070 | 11.42 | 6.674 / 6.816 |

每次源=归一化行数，29次reject均0。七个双读批次source_sha256、逐日行数、历史分类均相同，仅证明各批两次观测稳定，不是全历史一致快照。近期单日2026-09-30分别为普通5572、DC个股6024、THS个股5215、DC板块1031、THS行业90、THS概念387、大盘1行，均与选定日期计数一致。THS 2024-12-19仍2行；DC板块2023-09-12为86行、scope只有行业；不能以当前三分类要求判旧历史缺失。

22样本/29次完整读取与校验合计95.793秒，最大缓冲15753317字节（15.02MiB），进程峰值402.55MiB。全部通过硬预算；业务CSV、候选、正式文件、DuckDB spill为0。一次source侧EXPLAIN ANALYZE的PostgreSQL排序产生约18.6MiB临时读写，这是Prod数据库的排序空间，与DG DuckDB禁止spill是两件事。

[本轮结构化证据](/Users/congming/github/goldenshare/lake_console/reports/moneyflow_p3_date_query_profile_20261008.json)集中保存完整registry、23个查询计划、真实目录、29次证明及耗时、一次ANALYZE、SQL及源码hash。临时控制文件在`/private/tmp/moneyflow-date-profiling-20261008`，无业务落盘；归属本P3任务，报告冻结并本地验真后删除一次性prepare/profile/freeze驱动，保留受控SQL和只读证明供下一轮复测。未新增常驻脚本或第二套执行入口。

### 21.3 普通moneyflow的读取放大与准入判断

其他六表都有valid/ready的trade_date前导索引，代表计划使用索引/位图读取。普通moneyflow仅有valid/ready的`pk_moneyflow(ts_code, trade_date)`；当前RawMoneyflow模型也只有该主键，没有日期前导Index。普通单日虽可使用主键第二列条件，但不能据此判定日期批次高效。

最大批次日期为2026-08-19..09-11中的18个冻结交易日、99839行：并行Seq Scan→Sort→Gather Merge→Limit，数据库执行11.469109秒；Shared Read Blocks=399690、block_size=8192，共3274260480字节，等于目录记录的当前整张堆表约3.05GiB。三路扫描每路平均Rows Removed by Filter=4663154，表明绝大部分行被过滤；该平均值不能用来冒充精确全表行数。

以既有P0普通217批、首次初采/独立复核434次为条件估算：若均重复同样整表计划，表扫描量约1.292TiB、仅数据库执行约82.96分钟；实际COPY代表批次为12.109/14.766秒。缓存命中、其他日期范围、网络和候选/提升开销均会改变总耗时；表扫描量不等于必然物理磁盘读取量。当前没有触及120秒/12小时拒绝线，问题是Prod反复扫表的负载，而非内存接收失败。

因此：日期读取/内存接收代表样本通过；六表具备后续实现依据；普通moneyflow全量负载先决定索引优化或明确接受当前扫描成本。不能自行回退代码路线、缩成大量单日请求掩盖放大、改变索引或宣称全P3通过。七表计数/真实历史分类再冻结、统一12小时/32GiB/SQL/连接/重试预算、唯一writer、原子提升/冲突/取消恢复和完整链性能仍待开发/验收。

### 21.4 日期前导索引原提案（历史记录；后续获准实施见§22）

建议只给`raw_tushare.moneyflow`新增非唯一B-tree，保持现有主键和所有业务字段语义：

```sql
CREATE INDEX CONCURRENTLY idx_raw_tushare_moneyflow_trade_date_ts_code
ON raw_tushare.moneyflow (trade_date, ts_code);
```

trade_date放首列用于日期筛选，ts_code对应同日稳定排序；不加入宽金额列，不重建表、不改主键、不增加DG配置。实施范围应为RawMoneyflow的Index声明与接真实Alembic head的新迁移，先审计所有实际消费者和迁移执行入口，不凭日期/文件名猜head。迁移开发获确认后进行，Prod执行仍需精确操作和单独授权，不能借本轮“继续推进”直接执行DDL。

PostgreSQL并发建索引避免普通写入被建索引锁阻塞，但需要两遍扫描，会增加CPU/IO并等待相关事务；不能置于普通事务块内，失败可能遗留invalid索引。[PostgreSQL16官方CREATE INDEX文档](https://www.postgresql.org/docs/16/sql-createindex.html)。执行前必须核验真实可用空间、长事务、已有同名索引及当前负载，并确认迁移入口支持事务外并发语句。现有同字段主键468402176字节（446.70MiB）仅作新索引量级参考，不是新增索引/构建临时空间承诺；不能照此数字断言磁盘足够。

建后先只读核验valid/ready/definition，再对本报告相同最大/近期批次重做EXPLAIN和有界COPY，比较扫描块、耗时、行数及两次业务证明；索引存在本身不算性能验收。优化效果现在尚无实证。若取消、失败或invalid，停止并保存现场，不自动DROP/REINDEX/重试。若决定暂不加索引，应在原方案明确接受普通434次整表读取的条件成本，再推进累计执行预算；两个选择都保持批准的日期路线。

本轮只读验收记录及原文档更新尚未提交。源码/测试八项hash与6f7c4ea9的691项隔离验收证据一致；本轮没有源码改动，因此未重复跑该套件。文档/JSON核验结果以本轮最终交付为准。P3全量和正式样本、P4/P5均未完成。

## 22. 获准的普通moneyflow日期索引实施（2026-10-08）

### 22.1 授权、影响面及执行前准入

管理员对§21.4补索引方案回复“确认。做吧”，本轮据此开发并执行该单项索引，不扩大到正式Lake、DG状态或业务同步。目标为`raw_tushare.moneyflow`新增非唯一`(trade_date, ts_code)`索引；现有`(ts_code, trade_date)`主键、字段类型、单位、时间模型、请求及发布路径不变。仅物理访问路径调整，不新增数据集、不修改DatasetDefinition/DatasetExecutionPlan；不引入BIYING处理或跨系统依赖。

CodeGraph explore覆盖RawMoneyflow/历史SQL/source和消费者，但存在同名符号噪声；直接核验模型注册、DAOFactory→GenericDAO→BaseDAO.bulk_upsert、DatasetWriter的raw_std_publish_moneyflow分支和MoneyflowReconcileService日期查询。DAO冲突键从原主键取值，索引不参与幂等；前端/API消费serving字段而非此索引，不需迁移合同。八个DG历史源码/测试hash与前轮验收版本不变；本轮正式执行只使用现行psql入口，不改部署脚本/通用Alembic env。

本地`alembic heads`与Prod `public.alembic_version`均为20261002_000183；新迁移`20261008_000184_add_moneyflow_date_index.py`的down_revision接该真实head。Prod PostgreSQL16.13，堆表3274260480字节、原主键468402176字节；`pg_lsclusters`只读确认16/main路径`/var/lib/postgresql/16/main`，同文件系统空闲53761024KiB（约51.27GiB）。预检没有>60秒事务、prepared transaction、目标表锁等待或并发建索引。初次读data_directory被数据库角色权限拒绝，事务退出后删去该受限参数并改用SSH只读目录/磁盘核验；未改权限、连接地址或配置。

| 本轮范围/资源 | 约束及拒绝条件 |
| --- | --- |
| 对象/写入 | 1张表、1个新索引、1条CREATE INDEX；仅完成后更新本次Alembic版本，不改业务行/主键、不执行旧迁移或安装部署 |
| 规模/空间 | 现有P0约1400万行仅作量级参考，不新增全表COUNT；并发索引约两遍表扫描，已有索引约447MiB作参考，实际构建空间另测；一次操作磁盘准入≥8GiB，不承诺最终索引固定大小 |
| 时间/锁 | CREATE所在会话statement_timeout=15min、lock_timeout=15s；非DDL核验120秒；源码固定迁移会话SET/RESET，无env/Settings/数据库持久配置或运营输入 |
| 事务/恢复 | Alembic autocommit_block让CREATE在事务外执行；成功索引独立持久化，版本最后提交，不声称二者原子。前后检查完整定义、valid/ready/live、非唯一/非主键；只接受已完整且完全一致的索引续跑 |
| 失败/取消 | 任何失败/超时/invalid/定义不符停止，保留真实索引状态和报告；不自动DROP/REINDEX/重试、不标迁移完成。客户端中断后只读核验实际状态，再决定是否可安全续跑 |
| 执行入口 | 本地只生成真实单revision离线SQL，经原psql-remote.sh一次执行；首尾保护检查实际版本，不能stamp或应用无关迁移；不执行部署、pull或服务重启 |
| 进度 | 自有psql应用名标记；长建索引每≤30秒只读pg_stat_progress_create_index，最多90次，展示真实phase/blocks/tuples及耗时；未有准确分母时不虚构百分比/ETA |
| 复测 | 同一最大/近期批次和2026-09-30单日，分别最多100000行/20日；双读source hash/日期计数/严格字段校验；同批EXPLAIN ANALYZE对比扫描量；不写CSV、候选或正式Lake |

模型增加Index声明；迁移采用并发CREATE IF NOT EXISTS前后严格核验，拒绝错误/未完成同名索引，不能只凭IF NOT EXISTS判完成。自动downgrade拒绝删除本次获准索引，后续移除需独立审查。采用[Alembic事务外区段](https://alembic.sqlalchemy.org/en/latest/api/runtime.html#alembic.runtime.migration.MigrationContext.autocommit_block)；本轮只执行单revision，不改全库事务制度。

执行前35项最小回归通过：3项新测试验证并发SQL事务边界/严格校验、原DAO真实ON CONFLICT键保持和禁止自动删除，另32项覆盖现有迁移/锁等待、归一化、reconcile和writer。Ruff通过，单revision离线SQL仅一个索引CREATE和对应版本UPDATE。Prod实施及建后性能结果待下节真实回填，不预填通过。


### 22.2 Prod实施、物理读回及相同批次复测

通过现行psql入口一次执行本地Alembic生成的精确183→184离线SQL，首尾版本保护检查防止错版本或无关迁移；并发CREATE在事务外，valid/ready/完整定义通过后才提交对应版本UPDATE 1。2026-10-08 10:29:52.940至10:30:16.309（上海时区），整个受控执行23.370秒，exit0、stderr为空，没有重试、DROP、REINDEX、stamp、部署或服务重启。首个进度查询时构建已结束，未以空进度记录冒充阶段百分比。

独立只读读回：`public.alembic_version=20261008_000184`；新索引valid=true/ready=true、nonunique，定义与迁移完全一致，444432384字节（423.84MiB）；原主键仍为(ts_code, trade_date)，大小468402176字节不变。源盘剩余53289316KiB（约50.82GiB），未触发8GiB准入线。目录/索引DDL只改变访问结构，业务行不更新；迁移版本表的对应版本更新不混称业务数据写入。

三组SQL/日期/字段/行数与§21完全相同，每组独立读两遍：最大18日99839行、近期12日66697行、2026-09-30单日5572行，6次COPY/344216行。源=归一化行数、reject0，六次source_sha256和逐日计数均与建索引前相等，两遍各自稳定。历史截止日仍2026-09-30，不导入未来日期、不产生CSV或候选；数据接收/严格校验共33.815秒，峰值392.55MiB，预算未放宽。

| 相同普通moneyflow样本 | 单次行数 | 建前COPY秒 | 建后两次COPY秒 |
| --- | --- | --- | --- |
| `max_batch` | 99,839 | 12.109 / 14.766 | 7.638 / 7.716 |
| `recent_batch` | 66,697 | 6.794 | 5.082 / 5.030 |
| `recent_day` | 5,572 | 2.288 | 0.669 / 0.703 |

三组EXPLAIN均为Limit→新日期索引Index Scan，不再走整表扫描/排序。最大批次实际99839行，数据库执行从11469.109ms降至129.153ms；Shared Read Blocks从399690降至2871（8KiB块），Shared Hit Blocks从92变为71620，source排序临时读写从2375/2381块变为0/0。新索引扫描会多次命中已有缓冲块，不把读块×8KiB或缓存命中总量冒充唯一数据量/真实磁盘IO。两个测量时刻的缓存和网络并未控制，不能保证全历史也有同样倍数提速；完整COPY仍包含字段文本序列化、连接及传输，本次最大批次实测约7.7秒，应据此而非0.129秒估计实际读取阶段。

普通moneyflow代表查询的访问结构和接收准入已通过，原§21.3缺索引问题关闭，不再需要管理员接受434次整表扫读。§21旧1.29TiB/83分钟条件估算只作为优化前证据，不能用于新全量预测。七表P3-A来源计数/真实分类整批冻结、累计SQL/连接/重试/12小时/32GiB/唯一writer、候选/提升全链P3-D性能和正式样本仍未完成；这次索引验收不提前关闭P3。

[本轮索引及复测结构化证据](/Users/congming/github/goldenshare/lake_console/reports/moneyflow_p3_date_index_acceptance_20261008.json)保存权限错误及修正、预检/磁盘、实际执行SQL/log/hash、迁移版本/有效索引、三组计划、6次来源证明和代码hash，不含凭据或业务行。三个源码/迁移/测试文件与原方案/本LLD、前轮只读报告和新报告待提交；Prod已应用184，下一次源码发布必须包含该迁移，不能以stamp或无关升级掩盖源码未发布状态。此操作不需重启现有API/DG服务，未把模型源码发布冒称完成。最小回归35项、Ruff、CodeGraph sync/status均通过；全历史691项未重复执行，历史helper没有变化。

临时retest/freeze驱动在证据冻结后删除；受控SQL、目录/执行/复测证明保留在本任务`/private/tmp/moneyflow-date-index-20261008`，无常驻入口、业务CSV、Lake或DG状态写入。

## 23. 七表统一历史控制入口（2026-10-08，开发依据）

上一轮模型/迁移、两份来源及索引报告、方案/LLD和测试已提交6e25d6e0。依据§19/原方案§24，本轮只开发来源冻结与七表共享的候选执行入口，不开发正式提升、CLI、资产或事件。七表仍各自保存plan/checkpoint/每日Raw/Silver；操作级控制文件不是第八个数据集，也不合并七源字段。

### 23.1 硬口径、配置审计与验收设计

1. 日期和字段从现行合同取得；固定显式截止日。通过原psql入口对每表做两次有界聚合，冻结批准列的真实类型、逐日行数/键数及DC实际历史分类。不读取业务金额/证券行或系统字段，不按代码游标、当前证券池或三分类日更规则裁剪。聚合行数最多20000日期、DC最多60000分类行，额外一行用于发现超限；小控制JSON在≤32MiB内存内接收，持久化为JSON，不生成业务CSV。
2. 两次聚合必须完全相同；单日计数/键/无效身份/字段类型不符则阻断。单表完整冻结证据逐表持久化，七表齐全才原子冻结cohort manifest。恢复完整manifest时每表再做一次只读聚合，与冻结类型/日期/分类逐项一致，不能只信缓存计划；变化则停止，不自动刷新计划或覆盖旧候选。
3. 共用既有Store/Control及日期候选核心；不是在七个单表预算外再套摘要。七表共用一个12小时/32GiB账本，步骤120秒预扣，COPY/连接/SQL在启动前持久化计数，崩溃保留预扣。新增唯一请求上限为14+2×实际unit数+14；最后14次仅用于人工恢复/失败尝试，无自动重试。既有P0参考423批时正常860连接/3440 SQL，上限874连接/3496 SQL，实际冻结后重算。
4. 唯一writer锁位于staging的moneyflow命名空间，单unit与cohort入口都必须取得；同一或不同operation ID不能并发运行历史writer。单unit入口拒绝加入已有cohort操作，旧单表操作目录不自动接管。未来正式日更的锁接入仍属于P4，当前不能冒称已有日更互斥生效。
5. 已完成unit保存checkpoint真实hash及日期/行数摘要。恢复只对闭合前缀检查实际文件hash/路径与已验收checkpoint，不重复对全部历史文件逐日解码或重抓已完成来源；当前未闭合unit仍使用原候选复核恢复链。完成标记/JSON不一致、文件缺失或被改即阻断。最终完整候选复核只标candidates_verified，不代表正式提升/事件完成。
6. Store从操作根统计七表候选、控制及失败现场，首次/恢复只做一次受控元数据盘点，每个新文件按stat增量记账；不在每日结束重扫全历史。启动64GiB/最大32GiB、RSS768MiB、DuckDB512MB/1线程/0spill、32MiB接收/64KiB块不放宽。

配置审计：仅新增run_contracts/moneyflow.py的固定七表名单和MONEYFLOW_HISTORY_EXTRA_REQUESTS=14；前者为来源白名单，后者为全操作人工恢复余量。均为版本化代码合同，无env/Settings/数据库/页面输入，来源metadata builder、cohort planner/Control及测试消费；变更即operation identity变化，随源码发布生效。其余集中预算值保持不变，新的cohort manifest/progress记录实际上限、使用数、阶段、dataset/local及global unit、完成/总量/百分比、最后更新时间和ETA“暂无法估算”。

CodeGraph explore覆盖日期候选核心→Store/Control→source/receive→schema；直接源码核验补齐测试、保护runner及路径消费者。影响范围仅bootstrap元数据/统一控制、原候选核心/transport、集中历史名单/恢复余量及测试。日期业务SQL、七表字段/精度、正式路径、Prod/Web合同和依赖矩阵不变；没有新增Dagster definition或resource。

验收：用七表真实公开fixture做源/Raw/Silver行数与逐字段候选检查；反例覆盖缺表、错类型、日期/分类变化、键重复、旧目录接管、全操作预算不能因换dataset重置、请求上限预扣、跨operation锁、闭合文件篡改、取消及真实进程退出后续跑。实际Prod只读验收仅调用来源冻结，预计14短事务/56 SQL，依据已有21160938行量级做受限聚合，不读取业务明细或执行候选writer；冻结控制证据放本任务/private/tmp并汇总到reports。候选性能先在隔离临时目录验证，正式样本另行批准；本轮不写移动盘或正式DG。

### 23.2 实现、计划对账与真实验收

入口为bootstrap/moneyflow_history_cohort.py的freeze_moneyflow_history_cohort和build_moneyflow_history_cohort_candidates；前者只冻结控制事实，后者使用同一上下文生成候选。新增moneyflow_history_metadata.py固定SQL/有界解析；原PsqlMoneyflowHistorySource只增加metadata方法，仍走固定psql脚本和连接文件。控制JSON经COPY TEXT的UTF8十六进制传输，避免CSV长字段上限和反斜杠转义歧义；32MiB限制作用于传输字节，解码后≤16MiB。不持久化业务CSV，不新增运行配置或任意SQL输入。

| §23.1硬口径 | 真实代码落点 | 验收证据 |
| --- | --- | --- |
| 独立七表、明确日期/类型/键/历史分类 | metadata固定白名单SQL/validate；cohort._manifest重建七份现行日期plan，hash含合同与集中预算 | 七表SQL正例及非法日期/表名、缺表/错类型/NULL日期/重复键/分类/超限负例；Prod两次冻结完全相同，历史早期允许只有行业 |
| 来源两轮冻结与恢复拒绝漂移 | _metadata逐请求proof、source-freeze逐表证据、_freeze完整cohort原子落盘；恢复每表再读一次 | 首轮14请求与恢复7请求；完整/半途冻结后改变日期计数或类型被拒绝，来源不会自动刷新 |
| 七表真正共享12h/32GiB/请求余量 | _operation仅创建一个Store/Control；_build_unit接受共享实例；source请求前计数/连接/SQL持久化；_manifest上限2×7+2N+14 | 12小时/全操作磁盘/请求上限负例、换dataset不中断账本、计数不一致拒绝、真实os._exit后120秒预扣与17次请求保留，恢复累计36次且第一表不重抓 |
| 唯一writer与旧目录拒绝 | <staging>/moneyflow/writer.lock，单unit/cohort两入口共用；cohort-control identity标记 | 不同operation互斥；单unit不能加入cohort；旧单表目录拒绝接管 |
| 已闭合前缀与当前unit的不同恢复路径 | closed_units保存checkpoint hash/日期计数；_closed_prefix仅hash复核已验收字节；未闭合仍走原物理/来源双检查 | 已闭合Raw/receipt/全局完成计数篡改阻断；取消/真实进程退出后新进程续跑；七表样本恢复无业务COPY、全部文件hash不变 |
| 内存、磁盘与步骤准入 | 原32MiB流接收/768MiB RSS/512MB单线程0spill；Store单次启动元数据盘点有取消/RSS/120秒保护，文件stat增量；异常保留现场再盘点 | 真实冻结96.25MiB/恢复103.02MiB；候选290MiB；32GiB稀疏文件反例，32MiB全cohort JSON与原256KiB单unit receipt分开读，账本>256KiB可恢复而单unit上限未放宽 |

全cohort JSON/账本上限32MiB，普通单unit receipt仍256KiB。初始/恢复目录盘点为准入检查，限120秒且可取消；已进入执行的来源/候选/hash复核步骤预扣120秒并持久化，异常退出保留预扣，正常完成按实耗冲回。全局progress包含阶段、dataset/local/global unit、完成/总量、百分比、请求/连接/SQL、最后更新时间及无法可靠估算的ETA；冻结前总unit尚未知时百分比为NULL，不伪造全历史进度。元数据聚合、候选与闭合前缀恢复都消耗同一时间/请求账本，不为每表创建新账本。初始盘点和小控制文件的载入/计划重建属于有界准入，不将其计入已开始步骤的持久执行秒数。

Prod事实及逐表行数/日期/批次表见原方案§28：14次只读聚合77.891秒，7次恢复聚合35.978秒，累计21连接/84 SQL，21,160,938行/7,804日期/423批，与P0一致；源类型、日期、计数和分类均不变。来源聚合允许受限扫描既有已知规模的日期/身份索引，不是为发现未知规模新增全表COUNT；每事务120秒、READ ONLY、批准投影、LIMIT额外一行和聚合计数检查共同约束，不读取金额/证券明细。

候选测量为六表公开fixture与大盘既有负值/NULL合成样本（修正§23.1“七表真实公开fixture”的笼统说法）：5572/387/6024/1031/90/1/5215行，共18,320行，源=归一化=Raw=Silver、reject0、差异0。新进程完整cohort构建1.285秒、恢复0.019秒、峰值290MiB，共14文件；第一次28连接/112 SQL（fake metadata与业务COPY），恢复仅7个fake metadata读取，累计35/140，候选hash全部不变。最大10万行批次和正式提升耗时仍待P3-D，不能用此单日样本代替。

新专项最终38项，原日期历史122项，最终历史160项；此前联合七表/请求策略727项通过，其中36项新cohort测试，最后两项大账本与计数不一致测试通过并重跑全部160历史项。保护runner仅新增两个精确bootstrap源码清单条目，没有扩大隔离权限；治理12项/474子测试、静态合同113项均通过。默认Ruff改动检查、全src/tests致命规则、文档完整性/新链接及diff检查通过。CodeGraph explore覆盖原候选核心→source/receive/schema，query确认新cohort入口，sync/status当前；直接代码核验补齐测试、路径及保护runner。不存在Prod DatasetDefinition/API/前端合同变更，也没有foundation反向依赖或需要人工迁移的消费者边界。

[本轮结构化证据](/Users/congming/github/goldenshare/lake_console/reports/moneyflow_p3_cohort_evidence_20261008.json)保留完整批准聚合SQL、真实类型/日期/分类、21次hash与计数、候选共享账本/checkpoint、最终代码hash与测试结果。Prod恢复实测后只补全进度百分比、账本JSON写入上限与两项账本测试，最后160项覆盖最终代码；源SQL与真实执行文件逐字一致。测试/private/tmp操作不能搬作正式完成证明；本轮不写正式Lake/DG，不发事件。下一轮仍需逐文件原子提升/幂等恢复，以及明确授权的正式样本与全链性能；P3不提前关闭。

## 24. 逐文件历史提升（2026-10-08，当前开发依据）

七表来源冻结、共享候选与测试/证据已提交a55645ee。管理员要求继续下一步；依据§19.4与原方案§24/§28，本轮只开发默认preflight的提升helper、隔离样本/恢复与性能验收。无新增CLI、资产/catalog、事件或日更入口；正式写湖仍须P3-E精确样本范围批准。本轮不操作移动盘、Prod或正式DG。

### 24.1 硬口径、影响面与预算

1. 只接受当前七表cohort、固定截止日、完整verified候选前缀和原checkpoint真实hash；逐项重建manifest/plan并核验来源两轮证明、日期计数和冻结DC分类。提升使用已独立复核的来源证明，不重新读取Prod；来源再次读取仍属于候选阶段，不在提升中发起业务或元数据请求。
2. 路径集中新增paths.py的raw_moneyflow_path/silver_moneyflow_path，固定批准布局raw/tushare/{dataset}/trade_date={day}/part-000.parquet、silver/moneyflow/{dataset}/trade_date={day}/part-000.parquet。正式根仅paths.py的DEFAULT_LAKE_ROOT，正式staging仅DEFAULT_LAKE_STAGING_ROOT；隔离测试允许可信系统临时目录下互不包含的lake/staging。拒绝相对路径、符号链接、任意移动盘/旧根、层/日期/数据集越界；正式根需已挂载且存在，不由helper创建。
3. 默认apply=False，仅核验并记录staging控制证据；apply=True才逐文件提升。整个cohort先做hash/目标冲突/邻居Parquet/同st_dev/目录准入；当前unit再复用audit_history_day做有界schema/日期/键/精度/Raw-Silver全业务字段对账，一批≤20日/40文件。不能把单文件存在或JSON绿色代替物理核验，不对全部历史逐日期解码；已验收完成前缀恢复仅检查真实文件hash和checkpoint链接。
4. 同hash正式目标幂等复用；不同hash或布局停止，无覆盖/备份/删行/重导/自动重试。Raw先于对应Silver；单文件fsync后同文件系统os.replace，随后同步源/目标目录并hash读回，再原子checkpoint。Raw成功Silver失败时日期未完成，不发事件。取消、进程退出、状态写失败不回滚实际文件；rename已发生而checkpoint未闭合时从正式hash接回。
5. 原verified候选checkpoint和closed_units hash保持不可变；每unit另有promotion.json，链接cohort/promotion合同及candidate checkpoint，保存promoting/complete与逐文件intent/complete。根promotion-contract.json绑定明确lake根/原计划，目标根不能在恢复时换。进入提升后原候选入口拒绝再生成，防止重建已移走候选；操作级writer锁与同一Control/Store继续复用。
6. 操作目录盘点加上由逐文件意图与实际正式目标确认的已提升字节，32GiB不能因rename释放额度或恢复而重置；现存相同正式文件不冒充新增写入。文件intent先落盘，未完成intent的实际目标也纳入空间。完成文件/行数/日期按实际读回汇总，候选完成数与提升完成数分别记录；阶段百分比基于当前提升文件量，不在提升途中仍显示候选100%。

本轮无新env/Settings/DB/页面配置或预算常量。apply是本次动作意图，默认false；lake_root/staging_root沿现行固定路径合同，仅临时测试根是隔离入口；新promotion版本/拒绝冲突策略是版本化恢复合同，变更会阻断旧提升状态。原12h/32GiB/120秒步骤、64GiB首次准入、32MiB/64KiB、768MiB RSS、512MB/1线程/0spill与874最大来源请求均不放宽；提升不消耗来源请求，但预检/hash/当前unit校验/逐文件提升计入同一持久时间账本。消费点为bootstrap提升helper、cohort/候选恢复与测试；随代码发布生效，progress保存拒绝原因和真实完成量。

| 规模/性能项 | 冻结量级与本轮拒绝/验收 |
| --- | --- |
| 范围 | 7独立dataset，423unit、7804数据集日期、15608最终文件、21160938行；单unit≤20日/100000行/40文件，提升批次不超过原100日门禁 |
| 来源/SQL | 提升阶段0 Prod/Tushare请求；当前unitDuckDB复用原完整校验，只扫该unit实际Raw/Silver，已完成前缀不重复深解码；所有调用有取消/120秒保护 |
| IO/临时目录 | 全操作一次有界文件hash/冲突预检，最多候选+相同已有目标各一遍；当前unit再hash/物理校验/读回，后续resume已闭合前缀hash复核。无Parquet复制/转换/spool、没有新增spill；rename不新增业务字节，控制JSON逐文件增量 |
| 提交/恢复成本 | 单文件os.replace和checkpoint，不能宣称多文件事务；重跑最多当前未闭合unit完整校验，其余hash接回。source与target不同st_dev、hash/路径/布局不符即停止 |
| 空间/耗时 | 原两层约3523MiB仅参考，本轮隔离真实fixture和接近10万行样本测hash/校验/提升/恢复耗时、实际字节/RSS；全历史网络与正式盘吞吐未测，不外推SLA |

CodeGraph explore覆盖cohort→closed_prefix/Control→候选audit、原索引/周线提升例；直接核验paths、现行Raw/Silver校验、运行账本及测试补齐图遗漏。新增moneyflow_history_promote.py和集中路径，候选/共享控制仅迁移移动后恢复、实际空间与进度消费者；保护runner增加精确源码清单，不扩权限。七表字段/类型、Prod/API/前端合同、日更语义与主体依赖矩阵不变。

验收包含七表正例、同hash复用、不同目标/邻居冲突及全范围先拒绝、跨设备/符号链接/错误根/旧状态、未verified来源、候选篡改、取消/真实进程退出/rename与checkpoint之间退出、状态写失败保留正式文件、恢复不重导且预算/字节不重置、Raw完成Silver未完成不算成功、大账本和空间拒绝。原历史160项和七表/策略569项回归，治理/静态/Ruff/文档门禁按本轮影响复核。正式样本仅形成可审阅的命令/日期/目标/冲突清单，不提前执行。

### 24.2 实现、隔离验收与剩余条件

入口为 `bootstrap/moneyflow_history_promote.py` 的 `promote_moneyflow_history_cohort`，默认 `apply=False`。它只接受完整、已独立来源复核的七表候选操作，不请求 Prod/Tushare；路径来自 `paths.raw_moneyflow_path/silver_moneyflow_path`。`promotion-contract.json` 固定来源 cohort、闭合候选 hash、目标根及冲突策略，各 unit 的 `promotion.json` 保存逐文件意图和完成事实。原候选 checkpoint/closed_units 不变，控制 ledger 继续使用同一个 Store/Control。开始提升后，原冻结/候选入口在唯一 writer 锁内、创建 Store 和改进度前拒绝，避免重新导出被移走的文件或漏算已提升空间。

| §24.1硬口径 | 实现落点 | 验收 |
| --- | --- | --- |
| 七表已验证来源、原计划和闭合证明 | `_frozen/_promotion_contract/_closed_prefix` 重建身份并核验 checkpoint/source proof/实际文件 hash | 未 verified、修改来源 scope、checkpoint/文件被改均停止；七表正例及原历史160项 |
| 全范围先检查，当前批完整物理对账 | `_preflight/_file_location/_target`；候选 `_audit_files` 通过可解析的混合路径复用原 `audit_history_day` | 后面一表有冲突或邻居文件时，一个文件也不提升；即使篡改文件与 receipt/hash 同时一致，非 Parquet 仍被 `history_columnar_error` 拒绝 |
| 原子提升、相同内容幂等、不同内容拒绝 | `_promote_file` 先写 intent，fsync、同设备 `os.replace`、目录同步/hash 读回，再落逐文件 complete | 七表实际临时目录提升；相同目标全部复用，禁止复制/重写；不同内容/跨设备/符号链接/错误根拒绝 |
| 取消、退出和状态失败保留已完成文件 | `_promotion_state` 与 `_file_location` 从 staging/正式目标解析实际位置；部分 unit 重审，闭合 unit 仅 hash 复核 | 三处取消；两个真实子进程在 rename 后、receipt 后 `os._exit(23)`，新进程恢复成功；状态写失败后实际文件仍在，续跑接回 |
| 同一空间/时间/来源请求账本 | Store 的外部字节盘点复用原32GiB准入；`_moved_bytes` 包含 intent 后实际已移入的正式文件；Control 继续120秒步骤预扣 | 恢复保留崩溃120秒预扣与累计计数；只统计 staging 尚未超限时，补入已移入正式区的字节仍触发同一个磁盘门禁；提升新增来源请求0 |
| 完成量来自文件事实 | 根 progress 分别保存 promoted_files/dates/rows/units，日期和行数仅在 Raw/Silver 都闭合后累加；恢复先重算 | Raw 提升后取消，日期/行数完成量仍0；完整七表才到100%，不会把候选100%误作提升完成 |

性能测量只写 `/private/tmp/moneyflow-promotion-20261008`，真实正式根、DG instance 和 Prod 写入均为0。六表使用已发布的20260930公开 fixture，大盘使用负值/NULL合成样本；不是本轮重新读取生产数据。最大批次将普通 moneyflow fixture 的5000个独立证券扩展到20个合成日期，构成100000行单 unit；其余六表仍使用单日样本。日期扩展仅用于隔离压力测量，不是历史日期补齐。

| 隔离样本 | 行数/数据集日期/文件 | 候选构建 | 提升前预检 | APPLY | 同内容重跑 | 进程峰值RSS |
| --- | --- | --- | --- | --- | --- | --- |
| 七表单日 | 18320 / 7 / 14 | 1.272秒 | 0.018秒 | 0.154秒 | 0.022秒 | 314.23MiB |
| 普通10万行/20日加其余六表 | 112748 / 26 / 52 | 5.521秒 | 0.043秒 | 0.459秒 | 0.046秒 | 466.09MiB |

两组实际 Raw/Silver 文件字节分别2,828,944和21,328,166；恢复账本含控制与已移入目标字节，分别2,871,030和21,381,157，不能因 staging 的 Parquet 清空而归零。源/归一化/Raw/Silver行数一致、reject0、业务差异0；提升前后与重跑每个文件 hash 都与原验证 receipt 一致，原候选 checkpoint 字节不变。首次候选28次 fake 来源请求/112 SQL，提升和重跑不新增来源请求。这些耗时包含当前批物理校验、fsync/rename/hash/checkpoint，不包含真实数据库/网络、正式盘吞吐或事件；并行执行两个隔离样本时测得，不是全历史 SLA。512MB/1线程/0spill、768MiB RSS等预算不变。

新增提升36项，联合原历史160项及七表/策略569项，共765项通过（75.50秒）。受保护治理原 runner 12项/474子测试、静态合同113项通过，精确清单只增加提升 helper，不扩隔离权限。改动默认 Ruff、全 src/tests 致命规则、diff 和文档门禁通过。CodeGraph explore/impact/sync/status核验共享 audit 与恢复、路径消费者；图中不完整的测试边由当前源码核验补齐。没有新增业务 API/CLI、Dagster definition/resource 或跨子系统依赖，无需迁移 Prod/前端消费者。

[本轮结构化证据](/Users/congming/github/goldenshare/lake_console/reports/moneyflow_p3_history_promotion_evidence_20261008.json)保留两组文件/receipt hash、完整进度/实际字节、代码 hash、测试日志 hash及硬口径对账，不含凭据。两组最终测量均从新隔离目录完整构建，未放宽生产合同。

本轮关闭逐文件提升开发与提升侧隔离恢复验证，补齐 P3-D 的本机候选/检查/提升测量；不关闭 P3-D 正式盘性能、P3-E 或整个P3。当前 helper 只接受完整 cohort，尚不能把全历史操作裁成任意正式日期样本。下一步须先补同一执行链的有界真实来源样本入口：明确日期白名单、逐表预期行数、真实冻结/复核证明、同设备路径/冲突清单和准确命令，完成隔离验证后才提交正式写湖批准；不得删除 manifest 日期、伪造 Prod 证明或直接执行全量来代替最小样本。正式样本还需确认维护窗口/当前日更 writer 状态；历史 writer 已共享锁，P4日更接锁仍未激活。CLI、资产/分区事件、全历史和P4/P5继续后置；`files_complete` 只代表文件阶段完成，不能当作正式资产/事件验收。

## 25. 显式日期样本入口（2026-10-08，当前开发依据）

管理员要求提交并继续§24下一步。上一轮九个资金流文件已独立提交 `e3ccb04c`，逐项内容与§24验收一致，未推送。本轮只补同一 bootstrap 链的有界日期样本输入及正式样本命令，不新增CLI/asset/check/resource/event，也不执行正式文件提升。

### 25.1 硬口径、配置审计与性能门禁

1. 现有 freeze/build/promote helper 增加关键字参数 `selected_dates=None`，None仍表示原截止日以前的完整来源范围。显式样本必须是已排序、无重复的ISO日期tuple，非空且≤既有20日窗口上限、全部≤cutoff；不接收字符串/list/任意SQL，不提供对象过滤。样本每表总行数≤既有100000行unit上限，元数据发现超限就在业务COPY前停止。使用相同七表名单，不增加“七源合成数据集”。
2. 日期名单直接进入 metadata SQL 的 `trade_date IN (DATE ... )`，保留NULL日期身份拒绝检查，不先聚合全历史再筛选。元数据结果回显 selected_dates；parser/validator核验完全一致，并拒绝名单外事实。逐日/键/实际历史DC分类由同一次真实来源聚合取得；默认全历史SQL/结果合同保持不变。
3. 样本身份使用独立版本，包含明确日期名单与每表样本行数上限；原cohort manifest包含真实snapshot与对应plan，不能从完整manifest删日期。相同operation ID改变日期、变成全历史、改变截止日或预算均拒绝；promotion同样要求显式传入原日期意图，并重新核验身份与proof。缺某一天保留真实缺口并在样本manifest列出missing_dates；一个表在整个名单内都没有数据则停止，不制造空Parquet/完成事实。
4. 原日期业务COPY只使用冻结plan中实际日期，所有approved字段、精度、历史NULL/分类保持不变；两次元数据冻结、两次来源业务复核、候选完整验证、逐文件提升与恢复全复用原能力。同一namespace writer与Store/Control，32GiB/12h/RSS768MiB/512MB/0spill不放宽，不创建另一个样本状态实体或test-mode。恢复来源计数改变即停止，不自动刷新。
5. 本轮真实验证仅freeze样本控制事实，控制/SQL/proof放本任务/private/tmp，走原 `PsqlMoneyflowHistorySource` → `bash scripts/psql-remote.sh`。仅批准七表目录字段类型及选中日期的行/键/NULL/分类聚合，READ ONLY、120秒/事务、LIMIT额外一行；不读取金额/证券明细、不写候选/正式Lake/DG/Prod。业务候选与提升仍只用隔离fixture。本轮末列准确正式命令、工作目录、operation ID、两根路径、日期/行数/目标/冲突与恢复条件，正式写湖另行批准。
6. 正式样本候选调用显式传入 `expected_cohort_hash`，与本轮真实只读冻结的完整日期/类型/计数/分类合同一致才允许业务COPY。该参数默认None，已有全历史调用不变；一旦传入，批准意图保存在原progress，续跑省略参数仍执行原hash核验，换hash停止。比较在同一次14请求来源冻结后完成，不额外先freeze再build，避免平白多读7次元数据并耗掉恢复余量。

配置审计：selected_dates和expected_cohort_hash是单次bootstrap动作意图，不是env/Settings/数据库/页面配置；默认None由当前helper显式定义，样本日期名单持久化于原cohort-control/cohort/source-freeze/progress及promotion合同，批准hash保存在同一progress的reviewed_cohort_hash。唯一新固定值是样本身份版本；日期/行数拒绝线复用run_contracts/moneyflow.py的20日/100000行常量，无新预算。消费点为metadata request/SQL/parser、cohort身份/manifest/冻结/业务plan和候选准入、promotion frozen校验和测试，随代码调用生效；progress/manifest对运营显示选中和实际日期、缺失日期/行数、批准hash、请求/时间预算及阶段。

| 项 | 本轮设计预算与待实测 |
| --- | --- |
| 代表范围 | 2024-12-19与2026-09-30，来自§23真实冻结的共同日期；早日DC行业-only、近期日三类；七表预计29783行/14数据集日期/14跨年unit/28两层文件，须本轮只读刷新 |
| 请求与事务 | freeze两轮14连接/56 SQL；完整候选另28连接/112 SQL，正常合计42/168，原14次人工恢复余量后上限56/224；每COPY有界、事务结束ROLLBACK。提升0源请求；恢复freeze另7连接/28 SQL也消耗余量 |
| 最大输入 | ≤20显式日期×7表，每表合计≤100000行，总≤700000行/140数据集日期/280文件/最多140跨年unit；超出停止，不自动拆成新的样本或全历史 |
| 计算与IO | 原≤32MiB内存接收、64KiB流块，DuckDB按真实冻结unit生成每日Raw/Silver，当前unit完整校验；原checkpoint与原子提升，不写CSV/spool/spill/备份。正式文件不重编码 |
| 耗时/空间 | 两日来源聚合按已有日期索引预计主要是14次连接开销，初估10～30秒，实际回填；隔离两日转换/提升预计秒级，不能外推正式盘。仍以120秒步骤/12h累计/32GiB/RSS768MiB拒绝，首次64GiB准入 |
| 验收 | SQL名单与业务COPY范围正反例、日期/类型/数量/名单外结果、缺口/全空、跨年/超总行数、相同operation换范围拒绝、默认全历史回归、取消/进程退出/幂等与预算延续；Prod仅两轮有界真实聚合，正式文件写入另批 |

CodeGraph explore覆盖metadata→source固定入口→cohort/plan→promotion及调用方，直接源码审计补齐所有validator/parser与单unit/测试消费者；没有Prod DatasetDefinition、Web/前端、日更或active Dagster定义消费者。按模板§7A/§18，历史文件入口的时间输入、执行unit、缺口/完成审计分开：名单是请求意图，unit只含源实际日期，缺失日期不自动判错或补数据；整个表全空不能进入本次七表样本。既有API/CLI行为与依赖矩阵不变。

### 25.2 实现与真实只读、隔离验收结果

本轮已经完成显式日期入口。上一轮九文件逐文件提升已独立提交 `e3ccb04c`，未推送；本节代码、测试、报告与原方案/LLD回填尚未提交。`freeze_moneyflow_history_cohort`、`build_moneyflow_history_cohort_candidates` 和 `promote_moneyflow_history_cohort` 接受同一 `selected_dates`；不传时保留原全历史入口，七表默认SQL与§23实际执行版本的SHA256逐项相同。样本是另外一个完整操作，不裁剪原全历史manifest；同一个operation不能切换日期、截止日、预算或全历史/样本身份。

真实Prod只读通过原 `PsqlMoneyflowHistorySource` / `scripts/psql-remote.sh`，仅查询七表批准字段类型和这两天的数量、键、NULL与分类聚合。每表两次，共14个短READ ONLY连接、56条SQL；4.029秒、峰值87.02MiB，两轮一致。SQL在聚合前使用准确日期名单，保留NULL日期哨兵；最终代码生成的SQL与这14次实际执行文本/hash相同。没有导出金额/证券业务明细，没有写Prod、正式Lake/staging或DG。与全历史冻结范围相比，只核验了本次明确的两个日期：

| 独立数据集 | 2024-12-19行数 | 2026-09-30行数 | 合计 |
| --- | --- | --- | --- |
| moneyflow | 5106 | 5572 | 10678 |
| moneyflow_cnt_ths | 388 | 387 | 775 |
| moneyflow_dc | 5790 | 6024 | 11814 |
| moneyflow_ind_dc | 86 | 1031 | 1117 |
| moneyflow_ind_ths | 90 | 90 | 180 |
| moneyflow_mkt_dc | 1 | 1 | 2 |
| moneyflow_ths | 2 | 5215 | 5217 |
| 合计 | 11463 | 18320 | 29783 |

七表两天均实际存在，无缺失日期。早日DC板块只有行业86行且ts_code允许NULL；近期日包含行业/概念/地域，沿用冻结的真实分类口径。两天跨年，因此形成14个日期unit、14个数据集日期、28个Raw/Silver文件。只读来源合同hash为 `19358e2bc422173cc42e6119386124a629a25f943989e52bd01a6b927ccbdc98`。正式执行重新读取元数据后必须等于它；类型/行数/日期/分类漂移时先停，不能靠更换hash或扩大日期继续。

代表性业务链只在 `/private/tmp/moneyflow-selected-20261008/isolated-reviewed` 测量：六表近期日使用公开fixture，早日按真实数量/分类构造测试行，大盘使用负值/NULL合成值。不是实际Prod金额或早日证券数据，不能用来宣称源业务值已验收。元数据严格匹配本轮真实冻结，候选实际启用上述批准hash核验；源替身/归一化/Raw/Silver共29783行一致，reject0、业务差异0，28文件总4,712,754字节。构建2.239秒、预检0.035秒、提升0.331秒、幂等重跑0.043秒，峰值358.55MiB；提升后/重跑hash与原receipt一致，原checkpoint不变。候选42次fake请求，提升及重跑新增来源请求0。它证明入口与恢复链可用，不是正式磁盘或真实传输SLA。

| §25.1硬口径 | 当前代码点 | 正向与拒绝验收 |
| --- | --- | --- |
| 精确日期意图及默认行为 | metadata的`validate_moneyflow_history_selected_dates/sql/parser`；cohort的`_cohort_identity/_metadata/_freeze` | 七表SQL前置IN；默认SQL原hash；非法/注入/重复/无序/超过20日/晚于cutoff拒绝且不创建操作、不请求来源 |
| 实际日期与缺口分开 | metadata validator、原`build_moneyflow_history_plan`、cohort `_manifest` | 跨年实际日期进入原unit；一表缺一天只记missing_dates、不生成空文件；整表全空、名单外事实、类型/键错误拒绝 |
| 不变的操作与预算 | 原 `_operation/Store/Control`，sample identity | 相同operation切换日期或全历史拒绝；每表总行数超过100000在业务COPY前停止；仍共用原时间/空间/连接账本 |
| 经审查的来源才能导出业务 | 候选builder的`expected_cohort_hash`，progress `reviewed_cohort_hash` | 正确hash仍为42请求；错误hash只有14元数据请求、0业务COPY；续跑省略hash仍拒绝，换hash/非法持久hash拒绝 |
| 原完整校验与逐文件恢复 | 原候选/列式audit、promotion `_frozen/_preflight`，同一日期意图 | 28文件完成；省略日期提升拒绝；同内容重跑不改文件；真实子进程完成首unit后退出，新进程49请求续跑且闭合文件hash不变 |
| 取消与提升失败安全 | 沿用原候选Control/逐文件intent/complete链 | 联合原候选与提升用例覆盖中途取消、rename后退出、状态写失败、预算延续和部分正式文件接回；本次新日期用例覆盖真实退出/续跑 |

新日期入口39项通过；联合原历史/提升及七表日更/请求策略共804项通过（79.70秒）。受保护原runner治理12项/474子测试、静态合同113项通过，改动默认Ruff、全src/tests致命规则通过。CodeGraph explore、metadata/builder impact、sync/status已核验；builder符号图只有自身/file边，测试与promotion/parser/unit消费者补查实际源码，没有依赖模糊项被默认放行。没有修改Prod DatasetDefinition、业务API/CLI、Dagster definitions或子系统依赖矩阵。

正式路径只做stat/glob：两根目录已挂载且同为设备16777244，当时空闲约2.66TiB，28目标不存在且无邻居Parquet/符号链接；拟用operation和共享writer.lock不存在。当前assets/jobs/sensors/catalog源码没有七表日更writer，P4仍未激活。这是当时的只读事实，不能保证未来没有其他进程；正式执行需重新核对并占用人工维护窗口，不自动启停服务。实际源SQL、类型/计数/分类、逐请求证明、隔离文件/hash/字节、28准确目标、代码及测试日志hash保存在[本轮结构化证据](/Users/congming/github/goldenshare/lake_console/reports/moneyflow_p3_selected_dates_evidence_20261008.json)。

### 25.3 待批准的正式两日样本执行清单

本节是可审查的下一步，不是本轮已执行记录。批准范围仅七表×2024-12-19和2026-09-30：从真实Prod读取批准投影，直接构建每日候选，再提升到正式Raw/Silver；不执行全历史、DG资产/分区事件、sensor、日更或P4/P5。工作目录固定 `/Users/congming/github/goldenshare/lake_console/orchestrator`；使用现有 `.venv/bin/python3`，不安装或同步依赖。helper不读写Dagster instance，因此不使用任何 `DAGSTER_HOME`。

候选与控制目录为 `/Volumes/datasource/data_lake_staging/moneyflow/history-sample-20261008`。正式目标由 `paths.py` 给出，每个表/日期各一个：`/Volumes/datasource/data_lake/raw/tushare/{dataset}/trade_date={date}/part-000.parquet` 和 `/Volumes/datasource/data_lake/silver/moneyflow/{dataset}/trade_date={date}/part-000.parquet`；28个完整路径见上面报告的formal_sample_proposal.targets。没有Gold或其他目标。

执行前确认维护窗口无其他七表writer、移动盘挂载/权限/空间、目标无冲突。共享namespace锁只约束复用该锁的历史helper，不能声称覆盖任意外部进程。第一步在同一次候选构建中读取两轮真实元数据并核对已审计hash；随后按14个日期unit各读两次业务COPY，共59566源行，两遍不是重复写入行数。正常42连接/168SQL，上限56/224，包括失败与恢复；无自动重试或额度重置。以下为准确命令，在上述工作目录分别执行：

```bash
.venv/bin/python3 -B - <<'PY'
import json
import os
import shutil
from pathlib import Path
from orchestrator.defs.bootstrap.moneyflow_history_cohort import build_moneyflow_history_cohort_candidates
from orchestrator.defs.bootstrap.moneyflow_history_source import PsqlMoneyflowHistorySource
from orchestrator.defs.paths import DEFAULT_LAKE_ROOT, DEFAULT_LAKE_STAGING_ROOT
lake, staging = Path(DEFAULT_LAKE_ROOT), Path(DEFAULT_LAKE_STAGING_ROOT)
assert lake.parent.is_mount() and lake.is_dir() and staging.is_dir()
assert lake.stat().st_dev == staging.stat().st_dev
assert all(os.access(p, os.R_OK | os.W_OK | os.X_OK) for p in (lake, staging))
assert shutil.disk_usage(staging).free >= 64 * 1024**3
result = build_moneyflow_history_cohort_candidates(
    staging_root=staging, operation_id='history-sample-20261008', cutoff='2026-09-30',
    selected_dates=('2024-12-19', '2026-09-30'),
    expected_cohort_hash='19358e2bc422173cc42e6119386124a629a25f943989e52bd01a6b927ccbdc98',
    source=PsqlMoneyflowHistorySource(),
)
print(json.dumps(result, ensure_ascii=False))
PY
```

第二步预检28个候选/实际目标的完整hash、目录、同设备和冲突，再复用原当前unit物理校验。下面 `apply=False` 不提升文件，但会在正式staging保存预检和promotion合同，所以也包含在本次待批准正式动作范围内：

```bash
.venv/bin/python3 -B - <<'PY'
import json
from pathlib import Path
from orchestrator.defs.bootstrap.moneyflow_history_promote import promote_moneyflow_history_cohort
from orchestrator.defs.paths import DEFAULT_LAKE_ROOT, DEFAULT_LAKE_STAGING_ROOT
result = promote_moneyflow_history_cohort(
    staging_root=Path(DEFAULT_LAKE_STAGING_ROOT), lake_root=Path(DEFAULT_LAKE_ROOT),
    operation_id='history-sample-20261008', cutoff='2026-09-30',
    selected_dates=('2024-12-19', '2026-09-30'), apply=False,
)
print(json.dumps(result, ensure_ascii=False))
PY
```

只有预检通过才执行第三步。它逐文件fsync/同文件系统`os.replace`，读回实际hash后登记完成；不同内容/跨设备/错误布局停止，不覆盖、复制、重编码、删除或备份文件。提升源请求为0：

```bash
.venv/bin/python3 -B - <<'PY'
import json
from pathlib import Path
from orchestrator.defs.bootstrap.moneyflow_history_promote import promote_moneyflow_history_cohort
from orchestrator.defs.paths import DEFAULT_LAKE_ROOT, DEFAULT_LAKE_STAGING_ROOT
result = promote_moneyflow_history_cohort(
    staging_root=Path(DEFAULT_LAKE_STAGING_ROOT), lake_root=Path(DEFAULT_LAKE_ROOT),
    operation_id='history-sample-20261008', cutoff='2026-09-30',
    selected_dates=('2024-12-19', '2026-09-30'), apply=True,
)
print(json.dumps(result, ensure_ascii=False))
PY
```

完成验收须读回原cohort/progress、候选checkpoint与逐文件promotion receipt，核对实际Raw/Silver日期/schema/主键/逐字段摘要和源两轮证明：源/归一化/两层均29783行、拒绝0，14数据集日期/28文件全部完成，正式每文件hash与已校验候选一致；将实际网络/磁盘耗时、RSS/字节、冲突及恢复情况回填本节。隔离4.71MB仅是测试值，真实字节以receipt为准；不因此新增预算或宣称整个P3完成。

中断保留已闭合unit和已移入文件，阶段进度及预算来自原staging账本，不删目录/重导全量/改manifest。候选未完成时只用相同第一条命令续跑（冻结复核额外7请求消耗原余量）；进入提升后只能重复第二/三条命令接回实际文件，不再调用候选builder。进程退出保留原120秒步骤预扣；连接、12小时、32GiB、768MiB RSS等原限额耗尽时停止，不能换operation绕过。来源或正式文件发生变化先解释差异并复核，不能自动改批准hash。重跑同内容以原checkpoint核验，不重新读取业务COPY。维护窗口、权限和实际目标须执行前再次确认；本轮没有启动、停止或写入正式服务。

本轮关闭显式日期样本入口及只读/隔离准备，正式28文件样本待阶段批准。按 `lake_console/orchestrator/AGENTS.md` 的正式环境门禁第3条，正式staging和Lake变更仍需精确批准；本轮授权的开发、隔离测试及Prod只读已完成，不能用只读通过替代正式文件验收。P3-D正式盘测量/P3-E和整个P3继续未关闭；全历史及P4/P5后置。

## 26. 获准正式两日样本验收完成（2026-10-09，当前进度）

管理员明确要求“提交修改，然后批准按清单执行”。先将§25的三个历史模块、日期入口测试、报告与两份原设计七文件独立提交 `b4567b43`，未推送；随后执行§25.3原三条命令，不修改Python代码或扩大日期。operation仍为原清单的 `history-sample-20261008`，日期仍2024-12-19/2026-09-30，批准来源hash保持 `19358e2bc422173cc42e6119386124a629a25f943989e52bd01a6b927ccbdc98`，不会因执行跨日另建操作绕过预算。

执行前重新只读核对：正式Lake/staging已挂载，可读写/遍历且同设备16777244，空闲2,933,093,388,288字节；28目标及邻居Parquet不存在，无符号链接；本次operation/共享锁文件不存在，对应moneyflow writer进程匹配0。当前资产/job/sensor/catalog没有七表日更writer。随后按原helper取得共享namespace锁；没有自行停启服务。工作目录、两根正式路径与批准字段/日期不变，无Dagster instance/`DAGSTER_HOME`/事件/动态分区操作。

真实来源冻结两轮与批准hash一致后，在正式staging直接构建每日候选。14个日期unit全部verified，源/归一化/Raw/Silver数量分别与§25.2逐表逐日表一致，共29783行，reject0。14个元数据读取加28个业务COPY，共42个只读连接/168SQL、两轮业务输入59566行；所有请求均走原psql入口与批准投影，不是公开fixture。第二轮业务来源与第一轮生成的Raw逐字段集合差异0，Raw/Silver按原标准化合同对账通过。

预检完整28候选hash、14原checkpoint、目标权限/布局/冲突与同设备，全为可新增文件、复用/冲突0；只有全部通过后才APPLY。28文件逐一原子移入正式Raw/Silver并读回hash后落逐文件complete；14个数据集日期、29783行、14unit全部完成，stage为files_complete。使用同一APPLY命令重跑通过，原候选checkpoint字节/hash和正式文件hash不变，无新来源请求或业务文件写入。未人为取消正式执行；真实退出/取消恢复证据仍来自§24～25的隔离验收，不能宣称本次正式盘做过故障注入。

| 正式执行步骤 | 整个进程耗时 | 峰值RSS | 新增来源请求 |
| --- | --- | --- | --- |
| 真实冻结、构建、独立来源复核及候选检查 | 21.02秒 | 248.98MiB | 42 |
| 提升前完整预检 | 0.50秒 | 87.13MiB | 0 |
| 当前unit物理检查、fsync/原子提升/hash/checkpoint | 1.11秒 | 212.30MiB | 0 |
| 同内容幂等重跑 | 0.61秒 | 89.64MiB | 0 |

耗时/RSS由本机 `/usr/bin/time -l` 记录整个命令进程，包含启动/import/输出，并非单独的SQL或rename计时。正式28文件实际4,753,392字节，与隔离合成值的字节数不同，不能互借；全部属于Raw/Silver，没有Gold。最后一次共享账本累计步骤时间21.026秒、retained_bytes4,857,359、42/56个已用来源连接，原120秒步骤/12小时/32GiB/768MiB RSS/512MB单线程0spill门禁均未触发，未调整预算。

最终只读持有原writer锁的共享读锁，复用原 `audit_history_day` 对实际正式28文件做schema、日期、业务键唯一性、逐字段Raw/Silver一致性检查，并核验原checkpoint与两轮来源proof；临时DuckDB只用/private/tmp，不写正式目录。14个日期/29783行全部通过，正式文件hash/大小与已验证候选及promotion receipt一致，源差异0、拒绝0，无候选Parquet或.partial遗留。该只读物理对账0.349秒、峰值176.94MiB，未新增源查询，也未修改progress。早日DC板块实际行业86行；近期日行业496、概念504、地域31，合计1031。两日实际样本ts_code NULL均0，不把隔离NULL测试值当成Prod事实；历史允许NULL及名称身份合同不变。

正式执行前39项日期入口测试再次通过（6.86秒）、改动Ruff通过；代码/文档/804项联合与受保护测试日志hash均与上轮验收一致，提交后没有改代码，不重复整套测试冒充正式验收。CodeGraph sync/status保持根索引最新，本轮无API/CLI、配置、DatasetDefinition、Dagster definitions或依赖矩阵变更。实际来源SQL/证明、14原checkpoint、28候选/正式hash与大小、逐文件promotion事实、三条批准命令及重跑结果、权限/writer核验和真实计时均在[正式样本证据](/Users/congming/github/goldenshare/lake_console/reports/moneyflow_p3_formal_sample_evidence_20261009.json)。报告不含凭据或业务明细值；临时审计驱动在归档源码/hash后移除，正式控制/receipt/SQL与文件均保留。

P3-E精确正式样本退出条件已通过，P3-D早期低覆盖/近期完整日的真实磁盘链路测量已补齐。本次不关闭整个P3：原方案§24.2的P3-D整体成本汇总与P3-F分批全历史仍待推进。下一步以已有真实查询/大批次接收、隔离10万行转换和本次正式提升证据形成全历史请求/时间/空间成本、完整目标冲突清单及精确执行计划，再获批推进。21160938行/7804数据集日期/15608文件仍是未执行的全历史参考，不能把28文件样本计作全量；现有两个日期届时只允许同hash幂等复用，不删样本或覆盖差异。P4资产/catalog/job/sensor/事件和P5真实日更仍后置，files_complete不代表DG资产或分区ready。

## 27. 全历史成本汇总与 P3-F 准确执行清单（2026-10-09，当前进度）

### 27.1 本轮只读结果及执行硬口径

本轮按§26下一步完成准备，未执行正式全历史。七表截至2026-09-30的来源聚合重新读取两轮，14连接/56 SQL、69.65秒、95.58MiB，字段类型/日期/行数/键/DC分类均与原全历史合同一致。来源合同hash为`05dacb35cebe7deb9a581329621fc775dd86311e80b8a7810e9b47abb9b2a618`。各表范围与成本表见[原方案§32](/Users/congming/github/goldenshare/lake_console/docs/design/dagster-moneyflow-tushare-onboarding-plan-v1.md:603)。完整来源SQL/证明、423个准确unit和15,608个目标、28既有文件hash、估算输入/公式、代码hash及下列全部命令保存在[本轮证据报告](/Users/congming/github/goldenshare/lake_console/reports/moneyflow_p3_full_history_plan_evidence_20261009.json)。

| 硬口径 | 代码点及当前验证 |
| --- | --- |
| 七表独立；源实际日期保留缺口 | metadata validator→`build_moneyflow_history_plan`→cohort `_manifest`；重新生成全部plan/hash与原冻结相同，423批次全部符合20日/100000行/不跨年 |
| 经审查合同才能读取业务 | builder `expected_cohort_hash`及持久`reviewed_cohort_hash`；39项入口验收包含错误hash和续跑绕过拒绝，本轮确认代码hash未变、14真实源SQL与当前builder逐项一致 |
| 每批两次源读＋全字段完整校验 | `_build_unit/receive_history_rows/source_difference`；既有真实日期最大批次及正式样本验收复用，拒绝与两轮差异不得非零 |
| 全部候选完成后才能提升 | promoter `_frozen`必须423个closed unit；尚无“构建一批立即提升”的执行能力，清单不假设有 |
| 全局冲突检查、逐文件原子提升/复用 | `_preflight/_closed_prefix/_promote_file`；28样本真实hash本轮一致，候选hash仍须执行时对比；不同内容拒绝，不覆盖 |
| 同操作预算与续跑 | `_operation/_Store/_Control`＋原逐文件intent/complete；既有804项联合覆盖取消/退出/续跑/幂等/状态写失败；本轮代码不变，不声称做过新的正式故障注入 |
| 聚合收尾，不能用events代表文件 | 每批物理校验＋最终全部文件hash/源proof/按年日期行数汇总；收尾聚合函数在28既有正式样本只读通过，错日期/错行数/漏文件反例被拒绝，正式全量仍待执行 |

CodeGraph explore已覆盖metadata/source/plan/cohort/receive/io/promote及测试；同名`_freeze`混入其他模块的边由实际moneyflow源码补查，不据此推断QTF依赖。根索引status最新。本轮只改原方案/本LLD及报告，没有代码、配置、依赖、API/CLI、DatasetDefinition或active asset/job/sensor改动。

### 27.2 执行量、资源和风险

全量21,160,938行、7,804数据集日期、423unit、15,608个两层文件；七表每层各自保存实际日期。28个样本来自两个已验收日期，每表4文件；当前全部hash/大小一致，目标清单外Parquet/符号链接/冲突0。预计新增21,131,155行/7,790数据集日期/15,580文件；复用28的条件是新候选hash仍与原正式文件一致，不能承诺在源金额修订后依然复用。

正常14元数据＋846业务COPY＝860 READ ONLY连接/3440 SQL，业务两次输入42,321,876行。每批独立短事务、ROLLBACK后结束，不使用全历史事务。每批的两次来源一致性不等于七表共同时间点快照；尾部计数刷新也不能证明同键资金值之后未修订。

参考总耗时2.46小时，计划范围2.5～7.5小时；两层Parquet约3.77GiB，工作空间约8.53GiB。原方案§32给出分项公式和实测出处，隔离fixture/合成值与真实Prod/正式SSD测量分开。120秒是单步骤门禁，9.29分钟预检估算是两次预检中多个步骤的总时间，不允许把一轮全范围布局循环放宽至分钟级；该布局循环完整候选规模的实耗尚未测得，触限即停。

固定874连接/3496 SQL、每步骤120秒、helper累计计费12h、32GiB总执行字节、首次64GiB空闲、RSS768MiB、接收32MiB/块64KiB、DuckDB512MB/1线程/0spill不变。首次源冻结仍在原候选build内完成；不要先单独freeze一次再build，浪费7次恢复余量。失败与恢复连接计入874；续跑的七表元数据复核另外7连接，原14余量最多容纳两轮完整复核且还要扣失败COPY，不能称无限重试。

正式两根挂载/权限已只读核对，同设备16777244，当时空闲约2.66TiB；拟操作目录不存在。执行前重新核对移动盘、目标文件、原writer及维护窗口。历史helper共用namespace writer锁，P4尚无七表active writer，但该锁不能保证任意外部进程不写同目录。没有自动停启服务或改调度。

### 27.3 待批准的准确命令与读写范围

工作目录固定`/Users/congming/github/goldenshare/lake_console/orchestrator`，使用现有`.venv/bin/python3 -B`，不安装/升级或同步依赖。helper不读写Dagster instance，无目标`DAGSTER_HOME`。operation为`history-full-20261009`，cutoff固定2026-09-30，默认全历史，不传`selected_dates`。写入仅该操作的正式staging及报告列出的Raw/Silver文件：

- 控制/候选：`/Volumes/datasource/data_lake_staging/moneyflow/history-full-20261009`；共享锁为其父目录`writer.lock`。
- Raw：`/Volumes/datasource/data_lake/raw/tushare/{dataset}/trade_date={date}/part-000.parquet`。
- Silver：`/Volumes/datasource/data_lake/silver/moneyflow/{dataset}/trade_date={date}/part-000.parquet`。
- 审计与进程计时证据：仅`/private/tmp`，归档报告不含业务明细值或凭据。

第一步：mount/权限/空间准入，通过原来源入口读取两轮元数据并比对已审计hash；一致后依次构建423批候选。每个unit独立持久化，内存与单批相关，不在进程内保留全历史业务数据。这里只保留有界CSV内存流，没有CSV落地、spool或按代码导出后再重分区：

```bash
.venv/bin/python3 -B - <<'PY'
import json
import os
import shutil
from pathlib import Path
from orchestrator.defs.bootstrap.moneyflow_history_cohort import build_moneyflow_history_cohort_candidates
from orchestrator.defs.bootstrap.moneyflow_history_source import PsqlMoneyflowHistorySource
from orchestrator.defs.paths import DEFAULT_LAKE_ROOT, DEFAULT_LAKE_STAGING_ROOT
lake, staging = Path(DEFAULT_LAKE_ROOT), Path(DEFAULT_LAKE_STAGING_ROOT)
assert lake.parent.is_mount() and lake.is_dir() and staging.is_dir()
assert lake.stat().st_dev == staging.stat().st_dev
assert all(os.access(p, os.R_OK | os.W_OK | os.X_OK) for p in (lake, staging))
assert shutil.disk_usage(staging).free >= 64 * 1024**3
result = build_moneyflow_history_cohort_candidates(
    staging_root=staging, operation_id='history-full-20261009', cutoff='2026-09-30',
    expected_cohort_hash='05dacb35cebe7deb9a581329621fc775dd86311e80b8a7810e9b47abb9b2a618',
    source=PsqlMoneyflowHistorySource(),
)
print(json.dumps(result, ensure_ascii=False))
PY
```

第二步：全部423个unit候选verified后，统一核验原checkpoint/候选hash和全部实际目标，确认新增15,580、同内容28、冲突0。`apply=False`会在正式staging写promotion合同和progress，因此它属于待批准正式步骤；源请求0：

```bash
.venv/bin/python3 -B - <<'PY'
import json
from pathlib import Path
from orchestrator.defs.bootstrap.moneyflow_history_promote import promote_moneyflow_history_cohort
from orchestrator.defs.paths import DEFAULT_LAKE_ROOT, DEFAULT_LAKE_STAGING_ROOT
result = promote_moneyflow_history_cohort(
    staging_root=Path(DEFAULT_LAKE_STAGING_ROOT), lake_root=Path(DEFAULT_LAKE_ROOT),
    operation_id='history-full-20261009', cutoff='2026-09-30',
    apply=False,
)
print(json.dumps(result, ensure_ascii=False))
PY
```

第三步：第二步无差异、精确范围不变才APPLY。APPLY仍先做完整预检，再以原当前unit物理校验和逐文件intent/同设备`os.replace`/读回hash/complete推进。不同内容停止，不覆盖、重编码、删除、备份或调用Kopia；源请求0：

```bash
.venv/bin/python3 -B - <<'PY'
import json
from pathlib import Path
from orchestrator.defs.bootstrap.moneyflow_history_promote import promote_moneyflow_history_cohort
from orchestrator.defs.paths import DEFAULT_LAKE_ROOT, DEFAULT_LAKE_STAGING_ROOT
result = promote_moneyflow_history_cohort(
    staging_root=Path(DEFAULT_LAKE_STAGING_ROOT), lake_root=Path(DEFAULT_LAKE_ROOT),
    operation_id='history-full-20261009', cutoff='2026-09-30',
    apply=True,
)
print(json.dumps(result, ensure_ascii=False))
PY
```

运行时按unit/逐文件读取原`progress.json`，记录stage、dataset、current_unit/file、completed/promoted/total、percentage、last_updated、连接和计费/字节；helper有步骤内更新时间，ETA仍“暂无法估算”。工具进程计时分别留存`/usr/bin/time -l`输出，不能把估算冒充实耗；shell包装仅将上述原命令的stdout/stderr写到/private/tmp，不改变helper参数、预算或范围。无需安装服务、增加自动化或初始化instance。

### 27.4 只读收尾、续跑和退出条件

第四步只读核验精确文件集、423个原checkpoint、两轮来源date/scope/row证明及逐文件promotion receipt；实际正式hash必须等于已通过schema、日期、主键和逐字段一致性的候选hash。接着按38个“数据集＋年份”及Raw/Silver共76组执行日期/行数汇总，严格区分Raw的YYYYMMDD与Silver的DATE，按实际filename与expected date/count对齐。只扫日期/数量，schema/key/金额一致性依据此前当前unit完整校验加实际hash未变，不重新逐日扫描全部字段。

准确只读Python命令完整正文及SHA256已归档报告`execution.commands.final_readonly_audit`，运行入口仍上述工作目录/`.venv/bin/python3 -B`，临时DuckDB仅/private/tmp、512MB/1线程/0spill；每unit hash检查与每年度聚合分别≤120秒、RSS≤768MiB。结果写`/private/tmp/moneyflow-full-20261009-final-audit.json`，不修改原控制文件。该命令正文目前只做AST核验；其中实际aggregate函数/SQL已在既有28正式文件进行正向及三项反例只读核验，整个全量命令未执行。

退出要求：每层21,160,938行，7,804数据集日期/423units/15,608文件全部完成，新增15,580/复用28；来源/归一化/两层数量一致、reject和两轮逐字段差异0；checkpoint不变、无计划外文件/.partial；连接/时间/空间/RSS实耗在原门禁内。`reuse`保留28个同hash候选在staging是当前代码行为，不能要求staging零Parquet或自动删掉；`move`的候选必须已移走。新的全量实际receipt/计时/聚合证据通过后才关闭P3-F和整个P3；P4/P5单独推进。

候选阶段中断，只重复第一条原命令，复核元数据及已闭合前缀，再从未完成unit继续；相同operation/cutoff/hash/日期意图/预算不得换。进程退出保留步骤120秒预扣；失败请求也计数。开始promotion后，只重复第二/三条命令，接回已移入文件与intent，禁止调用builder重建移走的候选。来源/目标变化或预算耗尽停止后先核清原因，不改hash、reset账本、清目录或创建新操作绕过。最终只读审计失败只重跑审计，保留已完成正式文件；审计输出已存在时使用独立临时证据文件名，不覆盖原证据或业务文件。

本轮只读准备完成，P3-D关闭，P3-F待精确范围批准。依据[orchestrator AGENTS正式执行门禁第3条](/Users/congming/github/goldenshare/lake_console/orchestrator/AGENTS.md:68)“已有批准只覆盖当时的精确范围”，§25.3两日批准不包含本节全量正式staging/15,580新增文件及28复用动作；批准后按上述清单执行，不扩展到DG分区、event、资产登记、sensor/job或日更。

## 28. P3-F 全历史实际执行与验收（2026-10-09，当前进度）

### 28.1 批准范围与执行链

管理员明确回复“继续推进，批准”，批准§27全量清单。原四条命令从准备报告逐字提取并保存SHA256，执行顺序为候选构建→独立全局预检→APPLY内部再次全局预检及逐文件提升→最终只读验收；四条原命令均成功退出。当前分支`dev-interface`及十个历史模块hash在各阶段核对不变。本节更新§27的待执行状态，不替换原命令、拒绝与恢复合同。

执行前15,608个目标与28个原样本指纹重核通过，未知文件/冲突/符号链接0、历史writer进程匹配0；正式Lake/staging挂载、可读写遍历及同设备16777244核验通过，空闲2,933,086,965,760字节。只读预查持原writer共享锁，实际helper持独占锁；不启停服务，也不声称锁能约束任意外部writer。

操作始终为`history-full-20261009`，cutoff2026-09-30，完整合同hash`05dacb35cebe7deb9a581329621fc775dd86311e80b8a7810e9b47abb9b2a618`。实际14次来源元数据证明与批准manifest完全一致；随后423个原日期unit各做两轮业务COPY，接收、归一化、候选schema/key/日期/逐字段及两轮证明完整校验，全部verified后才提升。来源SQL逐条按当前白名单builder重生成一致；860个连接均READ ONLY，3,440 SQL且ROLLBACK，无Prod写入。没有重试或拒绝；两轮业务字段差异0。

### 28.2 逐表实际结果

| 独立数据集 | 源/归一化/每层行数 | 实际日期 | unit | 正式文件 | 新增 | 同hash复用 |
| --- | --- | --- | --- | --- | --- | --- |
| moneyflow | 14,089,300 | 4,067 | 217 | 8,134 | 8,130 | 4 |
| moneyflow_cnt_ths | 192,009 | 495 | 26 | 990 | 986 | 4 |
| moneyflow_dc | 4,278,673 | 739 | 46 | 1,478 | 1,474 | 4 |
| moneyflow_ind_dc | 364,012 | 739 | 40 | 1,478 | 1,474 | 4 |
| moneyflow_ind_ths | 44,460 | 494 | 26 | 988 | 984 | 4 |
| moneyflow_mkt_dc | 839 | 839 | 44 | 1,678 | 1,674 | 4 |
| moneyflow_ths | 2,191,645 | 431 | 24 | 862 | 858 | 4 |
| 合计 | 21,160,938 | 7,804 | 423 | 15,608 | 15,580 | 28 |

每个数据集仍独立保存来源、计划、checkpoint及Raw/Silver；仅writer和预算共用。日期数是数据集日期之和，七表末日均2026-09-30；源缺口及历史DC分类保留，没有BIYING、证券池过滤、融合或计算补齐。两轮业务输入42,321,876行；最终每层21,160,938行，不把两轮行数相加作为业务数量。

全部候选完成后全范围预检无冲突；15,580文件经同文件系统原子移动及读回hash完成，28个已有文件因新候选hash完全相同而复用。423个原checkpoint字节hash及28个原正式样本hash前后不变。正式两层Parquet3,724,770,049字节（3.469GiB）；28个reuse候选仍留原staging，其他候选Parquet/.partial/计划外文件0。正式文件没有覆盖、删除、备份或重新编码，不调用Kopia；保留原控制与候选证据用于恢复/审计。

### 28.3 最终只读物理闭合

最终命令持共享只读writer锁，确认完整目标集、每个实际文件SHA256/大小、423个原checkpoint、两轮来源date/scope/row证明、promotion合同/逐文件complete receipt和原progress一致。按38组数据集年份、两层合计76组查询实际文件名/日期/行数；Raw严格解析YYYYMMDD、Silver使用DATE，并设置`hive_partitioning=false`，全部日期计数与批准范围相符。审计期间原cohort、progress、promotion合同及checkpoint不变。

汇总只投影日期和数量，字段一致性沿用每批完整校验及正式文件hash连续性；没有7,804次重复深扫，没有新增来源查询、正式文件/控制写入或Dagster访问。全量原四条命令本次已经实际执行，不再只引用AST或两日样本。验收结果写原`/private/tmp/moneyflow-full-20261009-final-audit.json`并归档执行报告。来源逐批两轮一致不等于所有日期处于同一数据库快照，也不证明源端未来不修订。

### 28.4 实耗与原预算

| 原命令阶段 | 完整进程秒数 | 峰值RSS MiB |
| --- | --- | --- |
| 构建 | 4,240.39 | 697.16 |
| 独立预检 | 11.62 | 137.59 |
| APPLY | 122.21 | 428.55 |
| 最终只读审计 | 16.86 | 503.81 |

以上`/usr/bin/time -l`包含启动/import/输出，合计4,391.08秒（73.18分钟），不含命令间的核对与等待。helper原账本计费4,356.21秒；实际保留执行字节3,731,024,757。连接860/874、SQL3,440/3,496、账本计费≤12小时、执行空间≤32GiB、首次空闲≥64GiB和RSS≤768MiB全部通过；32MiB接收/64KiB流块、DuckDB512MB/单线程/0 spill和单步骤120秒合同未改变。APPLY完整进程122.21秒覆盖多个步骤，不是单步骤超限；实际峰值697.16MiB高于隔离466.09MiB代理，仍在原门禁内。§27保守估算保留为执行前依据，不拿本次实耗承诺未来SLA。

### 28.5 收尾、证据与后置工作

执行意图、四条原命令/hash、实际SQL、全部原checkpoint与两轮证明、15,608文件hash、76组汇总、持续进度及完整计时归档[本轮执行报告](/Users/congming/github/goldenshare/lake_console/reports/moneyflow_p3_full_history_execution_evidence_20261009.json)，原方案§33同步。临时审计driver归档源码/hash后清理，不删除批准命令、日志、报告或正式staging业务/恢复证据。report按精确路径到数据集的批准清单分组，不用共享Silver目录中的`moneyflow`字符串推断身份。

当前原代码hash与39/804项已验收测试一致，本轮未重跑这些测试。没有正式故障注入或全量APPLY重放；取消、真实退出、续跑与幂等证据仍分别来自此前隔离及两日正式样本，不能冒充本次全量故障验收。CodeGraph explore与直接源码补核验覆盖历史来源/候选/提升链；无代码、配置、API/CLI、DatasetDefinition、active Dagster定义或依赖矩阵变更，文档/证据校验另记报告。

**P3-F及P3历史物理文件阶段关闭，P4/P5尚未执行。** 本轮Prod/Gold写入及DG instance/分区/event/job/sensor操作0，没有登记runless历史事件或启动自动化。下一步按原P4接入七个独立资产、catalog、job、sensor及历史事件；P5验证DG直连Tushare日更和22:00分区登记。修改未提交、未推送，本次批准只覆盖原四条全量命令与物理收尾。

## 29. P4 首个接入：大盘资金流资产与分区检查（2026-10-09）

管理员要求“推进P4”。沿用§6逐数据集实施卡、原方案§13的独立阶段验收及orchestrator逐个迁移规则，本轮先接入`moneyflow_mkt_dc`的资产/check/job/catalog；sensor及历史注册/事件下一步推进，整个P4不提前关闭。下列为编码前对账口径，不是正式资源执行结果。

### 29.1 本轮硬口径与落点

| 硬口径 | 实现点 | 正反验收 |
| --- | --- | --- |
| 独立Raw/Silver及专属分区，不混入另六源 | assets/moneyflow_mkt_dc.py、partitions.py、catalog/lake_assets.py、name_mapping.py | 精确2资产/2check/2job/1分区；无共享全局分区、额外源或其他资产selection |
| 15字段、金额/NULL保真，Silver只改日期 | 复用§6 schema及checks/moneyflow.py；新增checks/moneyflow_mkt_dc.py | 源/Raw/Silver均1行，负值/NULL保留；错日、类型、重复、金额差异拒绝 |
| 两轮完整来源稳定后才提升Raw | 原source_readiness/moneyflow.py及io/moneyflow_raw_writer.py→io/moneyflow_mkt_dc_update.py | 复用显式fields/date/分页/60秒/64次/300秒；空、不稳定、失败不写正式文件，不产生成功materialization |
| Silver只读同日已绿Raw，不重新拉源 | assets/moneyflow_mkt_dc.py、io/moneyflow_mkt_dc_update.py | 缺materialization/check、错误分区、失败check、实际Raw hash与materialization不符均拒绝；同日已绿正常转换 |
| 日更同值复用，源修订完整校验后逐文件更新 | io/moneyflow_mkt_dc_update.py | 数据相同不重写；变更仅本层文件原子替换；已有文件非法、目标在intent后变化、不同设备、symlink阻断；替换后退出可按原intent读回续跑 |
| 历史与日更共用原writer身份 | 将原私有锁实现抽至io/moneyflow_candidates.py，迁移全部历史调用与两项测试；锁文件仍moneyflow/writer.lock | 互斥和退出释放回归；不引入第二把锁、状态表、宽松配置或旧函数别名 |
| blocking check事件属于实际日期 | checks/moneyflow_mkt_dc.py显式asset和partitions_def | 隔离asset job产生的evaluation.partition及storage execution.partition均为请求日；注入错日/金额错误后仍执行原check，必须失败且归属正确日期 |
| job只选择本层资产和check | jobs/moneyflow_mkt_dc.py | Raw job只写Raw；Silver job只写Silver，不顺手更新Raw/calendar/basic；job没有源/SQL/writer业务逻辑 |
| definition与运行metadata分工，catalog只登记/对账 | 稳定schema/path/命名合同、统一metadata/tag builder及catalog | definition完整schema/path/source；运行URI/行数/实际hash/来源请求与receipt；业务资产/check/job不得依赖catalog生成或运行规划；治理测试反查registry全对账 |

最终名称沿用§6：`raw_tushare_moneyflow_mkt_dc`、`silver_moneyflow_mkt_dc`；check分别为`raw_tushare_moneyflow_mkt_dc_file_contract_check`、`silver_moneyflow_mkt_dc_standardization_check`；job分别为`raw_tushare_moneyflow_mkt_dc_update_job`、`silver_moneyflow_mkt_dc_update_job`；分区为`cn_a_moneyflow_mkt_dc_trade_days`。资产group=`moneyflow`、data_domain=`quote_data`，仅复用现有枚举。数据合同分别为`tushare_moneyflow_mkt_dc_raw_by_trade_date`、`standardized_moneyflow_mkt_dc_by_trade_date`，catalog声明历史只读Prod及runless能力，不表示正式事件已写。

### 29.2 安全、性能及配置审计

日更unit=1数据集×1日期×1层；Raw正常2次请求、每轮1行，沿用原64请求/300秒共享预算及至少60秒间隔。日期、fields、limit/offset均由原collector产生，不新增运营参数或修改TushareResource。没有对象池、分类展开或Prod日更查询。Raw候选最多source JSON/Raw/receipt，额外提升checkpoint；Silver只读本日Raw，独立run目录生成1候选与checkpoint。两层各1正式文件，现有单日公开样本约2.6KiB/层，含稳定间隔预计约1～5分钟，失败上限保持300秒；这不是网络SLA。DuckDB512MB/1线程/0spill、RSS768MiB沿用原合同；Python只编排与小量receipt/hash，大体计算使用原列式SQL。

正式路径仍为§6/paths.py，所有候选和控制文件在原正式staging的run目录。复用原namespace writer锁覆盖源采集、候选校验、目标重核及逐文件提升；锁竞争立即失败，不重新领取源请求。首写检查两根、挂载/权限/空闲及同设备；已有合法文件与候选业务字段相等时保留文件，否则保存旧hash及新hash intent，再核对旧hash、同设备os.replace、fsync和实际hash后登记complete。替换后complete写失败保留intent及正式文件，续跑只接受新hash；任何第三方变化拒绝，不覆盖非法旧文件、不清现场、不引入备份/Kopia。Raw更新和Silver更新独立原子，Silver不匹配当前Raw时check失败，不能声称两层一起原子。

Silver运行从本日Raw最近materialization及关联blocking check确认ready，另核对metadata中的实际文件hash和完整文件合同；日常只针对选中一天，不能用于全历史逐分区扫描。Silver标准化check重新校验Raw/Silver全字段一致，结果关联同分区Silver materialization。隔离检查最多2个文件/15列/各1行；暂不实现sensor热路径或全量event深扫。

无新增env、Settings、数据库或运营配置；路径由paths.py、运行预算由moneyflow.py、fields/schema由asset_column_schemas.py提供。新资产身份/分区/名称是definition合同，不是可调开关；全部消费者为本轮资产/check/job/catalog及既有治理测试，代码加载后生效。本轮所有运行仅临时Lake/staging、fake source/clock及隔离instance；正式Lake/Prod/DG读写为0，不reload正式code location、不启用sensor、不注册分区或补事件。

CodeGraph explore/impact覆盖候选writer、readiness、catalog及原writer锁调用方，并直接核验同名歧义边界；历史锁真实消费者只有单表candidate、cohort（promotion间接复用）及两项测试，本轮全量迁移，不保留旧私有别名。既有资源/Prod/API/CLI/DatasetDefinition与依赖矩阵不变。隔离job验收及defs静态验证使用现有.venv，不安装依赖；治理回归使用现有受保护启动器，精确增加新source发现清单，不放宽正式资源/网络保护。验证结果完成后回填本节。

### 29.3 实现与隔离验收结果

资产、check、job四个独立模块已实现并由现行defs loader发现；catalog新增两个事实卡/两个物理分区model，name mapping新增中文名，partitions新增一个专属分区定义。资产直接引用稳定schema/path/命名合同及统一metadata/tag builder；catalog只登记和治理对账，不生成资产或决定运行计划。两个check名字集中在原moneyflow合同，资产readiness、check decorator和catalog共用，未改变既有请求、字段和预算合同。历史私有锁已提取至io/moneyflow_candidates.py，全部真实消费者迁移，锁文件及行为不变；无旧别名、第二把锁、备份或恢复旧主链。

| 验证 | 实际结果及限制 |
| --- | --- |
| 资金流及历史最小回归 | 230项通过：候选/cohort/提升/显式日期及原大盘合同205项，加新资产25项；新资产最终再跑25项通过 |
| 分区job/check真实存储验收 | 临时SQLite instance及临时Lake/staging执行原Raw、Silver两个job。2026-09-30两项evaluation.partition与storage execution.partition均等于请求日且SUCCEEDED；错日/金额差异的原check均FAILED，并验证失败记录的存储partition仍为请求日 |
| 来源/归一化/写入 | fake source两轮各1行/各1请求，Raw=1、Silver=1，成功样本reject=0；15字段、Raw日期字符串/Silver DATE、NULL及负金额-123.4567保真。实际文件2562/2537字节；两个job含框架开销约1.00秒，60秒稳定等待使用虚拟时钟，不是实网吞吐或盘后SLA |
| 安全及恢复 | 同值保留mtime、源修订分层替换、非法旧文件/外部目标变化/文件symlink阻断；原writer互斥；intent后取消留下候选及checkpoint、按原操作续跑不请求源；Raw/Silver替换后退出、complete未写时读回续跑不重新采集/编码 |
| catalog治理 | 受保护runner两批共12项/480 subtests通过，身份、字段schema、来源文档、path、tags、blocking check规格一致；每批原生隔离自检及7个负例通过 |
| 完整definitions | 现有Dagster1.13.18环境执行dg check defs --use-active-venv --no-check-yaml成功；使用/private/tmp隔离DAGSTER_HOME并关闭telemetry，UV离线/禁止同步，不reload正式code location |
| 全局静态门禁 | 原受保护runner首批7通过/1失败后停止，后续未执行。失败为test_dc_board_m3_writers_keep_raw_only_bounded_boundary：当前另一项东财板块改动的assets/dc_board.py不满足“包含execute_bounded_pages字面量”的原断言（test_run_contract_static_gates.py:567）。未修改东财业务代码、跳过失败或放宽门禁，不能声称全局绿 |

损坏文件检查的隔离注入使用同asset key、同partition definition的测试asset stub保留坏文件，再执行原blocking check；不替代原Raw/Silver正常job验收，不在正式代码增加checks-only兜底。当前SDK仅选择check的job不能按这套分区方式执行，本轮没有提供该生产入口。分区check在当前SDK属于preview能力，未来升级须重新验证evaluation和storage partition，不能只看passed。

受保护runner精确补四个新资金流模块，以及当前工作区东财定义已import的dc_board_quote_coverage.py/dc_board_source_freeze.py只读源码依赖；原正式资源/网络保护未放宽。首次隔离instance的telemetry默认写用户目录失败，已改测试instance为telemetry=false；最终验收全部使用临时目录。既有P3报告仍保留原接受时的代码hash，本轮锁提取后的回归不冒充重新验收15,608个正式文件。Ruff、文档完整性及git diff --check通过；CodeGraph同步后状态为up to date。无子系统边界/依赖矩阵变更，没有修改架构快照。

命令、日志/hash、最终代码hash、请求参数、source receipt、实际check存储归属、临时文件hash及尺寸已归档[首个P4接入证据](/Users/congming/github/goldenshare/lake_console/reports/moneyflow_p4_mkt_dc_evidence_20261009.json)。本轮未调用Tushare实网或Prod，正式Lake/DG访问和写入均0；未提交、未推送。

本轮交付仅为首个数据集的资产/check/job/catalog代码及隔离验收，**整个P4保持未完成**。下一步先完成本表默认STOPPED的22:00分区注册及Raw/Silver更新sensor、有界cursor/readiness、历史event dry-run；正式definitions准入、分区/event写入仍须清单、独立批准与读回验收，不能在全局门禁未闭合时直接发布。随后按同样流程逐个接入其余六表，P5再做真实新增日期的Tushare采集和观察。

## 30. P4 大盘sensor与历史event预演设计（2026-10-09，编码前）

管理员要求提交并继续下一步。上一轮资产/check/job/catalog及P3报告已提交4e5f2f47。本轮落实原§2/§4：仅本表三个STOPPED sensor、窗口readiness和只读历史event预演，不启动自动化、不执行正式job/分区/event写入、不切换其他六表。原源参数、15字段、日期及文件合同不变。编码前已明确性能表和正反测试要求，最终按该清单验收。

### 30.1 硬口径与实现映射

| 硬口径 | 实现点 | 验收 |
| --- | --- | --- |
| 上海22:00登记当日，日历权威，登记不拉源/提交job | sensors/moneyflow_mkt_dc_sensor.py注册器复用有same_day_register_start的现行helper；当天优先，另一位置补最早遗漏 | 21:59/22:00、SSE节假日、漏日与当日同时存在、登记结果不含run，三个sensor默认STOPPED |
| 最近10个expected日、每tick最多1run、不越过未注册/非法文件与check问题 | 同模块更新器及asset_guards/moneyflow_mkt_dc_readiness.py | 当日优先、缺partition、错日旧check/新mat、目标实际hash改变、100条记录截断均fail closed；10日之外明确离线处理 |
| 历史C_d边界不漂移、不自动回抓Prod历史缺口 | 更新器自动日期下限固定2026-10-01，来自已批准C_d=2026-09-30；注册器仍从本表2023-04-17开始 | 历史缺事件不能触发Tushare回抓；P5需先核对(C_d,切换日]差集，超过10日不得由热窗口吞掉 |
| Raw有限重试与每日复核，schema/精度/预算错误不能盲试 | 原exception补retryable字段（默认false）；mkt collector用现有failed_pages.retryable分类；Raw asset写结构化STEP_FAILURE metadata；sensor只读取字段 | 空源/不稳定/已识别临时网络可重试，认证/schema/预算/文件问题停止；每业务日每观察自然日最多6attempt；完整采集仍只在job，sensor不请求源 |
| Silver只消费当前已绿Raw修订，不拉源 | readiness同时核对Raw/Silver；Silver run key使用Raw实际file hash，不使用storage id | Raw hash改变且自身已绿、Silver旧check仍绿且旧file hash未变时可标准化新Raw；失败check/文件变化不自动修复；同hash不重复 |
| 幂等、互斥及小游标 | 复用run key/RunRequest/cursor/tag builders；两层共用原writer及既定moneyflow_tushare_writer池名 | active run阻断；新run key含日期/自然日/attempt或Raw hash，禁止event storage id；cursor最多10日的小attempt/verified_on状态，目标2KiB、硬8KiB |
| 事件预演仅认可P3已校验并提升的文件，不制造ready | bootstrap/moneyflow_mkt_dc_event_preview.py只读原cohort/checkpoint/promotion及实际文件；最近20日完整check，分批100日期 | hash/行数/日期/来源证明/提升状态变动即拒绝；统计缺注册、materialization差集和最近40个check，无report_runless_asset_event/分区写入/APPLY入口 |

readiness不逐日查事件：每资产一次partition-filtered materialization（最多100条），一次精确check key执行历史（最多100条；当前SDK仅支持单partition filter，批量路径以check key过滤并严格匹配记录partition及最近mat identity）。每层仅1个blocking check，最多两层/4次读取；记录不足以证明最近identity时阻断，不扩大扫描。实际文件hash与该mat hash相等才继承完整check语义；Silver还必须记录并匹配本日Raw hash。不新增另一份ready事实源或状态manifest。

### 30.2 配置与性能审计

所有值集中在现有run_contracts/moneyflow.py，持久化为源码，无env/Settings/数据库开关，代码加载生效，sensor定义/诊断cursor可见：REGISTER_START=time(22,0)、SENSOR_INTERVAL=600、SENSOR_WINDOW=10、AUTO_ATTEMPTS=6、EVENT_RECORD_LIMIT=100、SENSOR_START=2026-10-01、MKT_HISTORY_START=2023-04-17、RECENT_CHECK_DAYS=20、EVENT_DATE_BATCH=100、WRITER_POOL=moneyflow_tushare_writer、READINESS_FILE_MAX_BYTES=65536。新增文件hash门禁在读文件前检查stat，超过64KiB只阻断自动判断，不重写文件；两层10日最多hash 1.25MiB。这些落实原设计，不修改原source/历史预算；池容量1仅是启用前正式instance配置检查，本轮不配置池或启用。全部消费者：本表三个sensor、readiness、事件预演、两层资产及测试；无可编辑宽松开关。

| 路径 | 读写及预算 | 验收/拒绝 |
| --- | --- | --- |
| 注册tick | 原helper最多3次日历SQL、1个SSE日历文件，读取专属注册集合；本表自起点最多20000日期；仅返回≤2个注册请求 | 22:00以后当日优先，超过日期/游标预算拒绝，不拉源，不实际写instance |
| 更新tick | 22:00前直接返回，不做事件/Parquet重读；窗口≤10日；本表1次SSE日期SQL（DESC LIMIT 10，避免通用helper先全量fetchall）；≤2次active查询、1次注册集合、最多4次readiness读取及1次run读取/1条失败event | 每次返回≤1run，最多20个约2.6KiB文件hash、0数据SQL/0spill；最多100 mat/check/run记录每查询，饱和且尚未覆盖所需最新日期，或证据不足时停止。临时样本验证查询次数、文件数和耗时，不把fake时钟当网络SLA |
| 历史预演 | 仅本表839日期/1678正式文件；原44个date unit证明；逐文件hash，最近20日/40文件完整字段check；其他日期沿用P3 hash连续性。metadata按≤100日期批读取，原check key各≤100记录，无逐日期event查询 | 不读Prod/Tushare，不改控制/文件，不写事件；读前后control hash一致，缺失/变动/截断停止。预估文件仅约4.2MiB，局部DuckDB512MB/1线程/0spill、RSS768MiB、步骤120秒；实际另测，历史总event差集只是计划数量 |

重试以同业务日、观察日的六个标准RunKey和持久化运行记录为准，游标不负责累计上限；未创建的请求重复返回同一key，不消耗下一次尝试。Dagster为失败资产自动留下未执行check记录时，不将它冒充实际check失败；只有无mat、无check evaluation、无正式文件才可进入源错误重试判断。

CodeGraph explore覆盖注册helper、cursor/run key、calendar及readiness调用链；impact对exception的边少于真实消费者，已补AST全量调用审计，现有构造均只有一个reason参数。新增retryable默认false保持既有str/异常类型/参数语义，只有mkt来源路径显式标记可重试；不修改其他六源。新sensor文件遵守*_sensor.py命名。按本表运行记录的只读partition tag过滤，新增此文件到现有RunsFilter(tags=...)的精确读取许可；RunRequest/run_tags写入规则不放宽。新sensor身份须加入原static gate精确登记清单和受保护runner的精确源码清单，不跳过失败；既有东财门禁问题保留独立处理。正式只读预演若需要访问本机DG服务，使用规定权限与只读持续授权，不借此初始化instance、reload或写schema。隔离测试先完成。


### 30.3 实际实现、验证和未执行项

三项sensor、批量readiness和只读事件预演已落地；schema、源参数及其他六表合同未修改。Raw资产将原MoneyflowContractError的明确retryable属性保存为Failure metadata，不通过错误文字猜测；该属性默认false，其他消费者保持原异常字符串/类型语义。游标不能放大重试次数，未创建的请求重放同key，持久化六次RunKey耗尽后停止。原最新绿色check仍须目标identity/hash一致；失败资产导致的未执行check不会冒充真实FAILED evaluation。

新增测试test_moneyflow_mkt_dc_sensors.py和test_moneyflow_mkt_dc_event_preview.py：真实隔离partitioned job/check存储、时间/假日/当日优先、六次持久化尝试及cursor丢失、源错误分类、文件hash预算、旧check/新mat、历史proof变更与native runless事件复用/错误target等正反样本。首次23项和全资金流837项通过，追加五种已有事件样本及unit symlink读取前拒绝后，事件模块最终11项通过；治理12项/480 subtests和完整静态门禁113项通过，未跳过此前东财失败。实际shared defs CLI加载及CodeGraph同步完成。

正式只读预演覆盖原cohort hash 05dacb35cebe7deb9a581329621fc775dd86311e80b8a7810e9b47abb9b2a618，本表839日期/839行、44 unit、1678文件，hash总4,362,800字节；最近20日执行100条字段/日期/标准化SQL，40文件通过，90个控制文件前后不变，21次metadata查询，约1秒完成。正式差集839分区、1678 mat、最近40 check，当前正式写入0。实际结果与最终源码/日志hash归档[本轮证据](/Users/congming/github/goldenshare/lake_console/reports/moneyflow_p4_mkt_dc_sensor_event_preview_evidence_20261009.json)。最近20日按本表实际来源日期取，不制造历史空日。

CodeGraph explore用于注册/calendar/cursor/run-key/readiness入口和调用链，impact用于MoneyflowContractError；后者索引边不完整，补AST构造审计并实测全资金流。无需人工确认新的主体边界；正式池容量、definitions准入和事件写入的业务授权仍是执行前条件。下一步事件执行器的取消/退出/续跑/幂等及正式精确清单尚未实现；没有新增隐式APPLY、job或sensor启用入口。

## 31. P4 大盘历史分区与事件登记执行器（2026-10-09，编码前）

管理员批准提交并继续§30的下一步，上一轮已提交fe3510e2。本轮仅实现moneyflow_mkt_dc的可恢复事件登记，使用隔离instance验收；正式分区、event、pool/sensor/job写入仍等待本轮准确清单批准。新入口不加入自动Definitions，不改变既有job/sensor/API/CLI，不重写任何Parquet。

### 31.1 硬口径、实现点及正反验收

| 硬口径 | 实现点 | 验收 |
| --- | --- | --- |
| 只认原P3已闭合的日期和文件 | 原event_preview提取共享只读physical proof与原生event state；新events helper冻结cohort/control/file hash、路径、所选日期和目标instance identity | 保持旧preview返回合同；拒绝缺文件、symlink、错误cohort/checkpoint/promotion、范围外日期、错误实例或计划hash。只允许选择原实际来源日期，不登记或绿化源缺口 |
| 执行前先冻结完整计划，再按登记→物化→最近检查→读回顺序 | 新bootstrap/moneyflow_mkt_dc_events.py；显式apply，默认只读；staging/moneyflow/<原operation>/events/<plan_hash>下plan与checkpoint | dry-run不建目录/锁/控制文件，不写instance；样本选择最近两日，全量仍是839日期/1678 mat/40 check，不创建run/backfill |
| 计划身份不包含event storage id | 日期、源cohort、文件和control hash、instance连接身份构成plan hash；check在执行时使用原生最新mat的storage_id/run_id/timestamp | 写入后退出、游标或checkpoint滞后，依靠原生事件重新对账；正确已有mat/check复用，冲突/FAILED/错误target拒绝，不删除或覆盖事件 |
| 物化元数据及check语义统一 | 复用materialization/check builders和既有字段schema；mat带实际file_sha256、Silver raw_sha256、原checkpoint/cohort与plan hash；仅最近20个原实际日期写blocking check | 旧日期只有mat，不伪造check；最近日期执行同一个Raw/Silver字段标准化helper。native runless check必须有正确partition和mat target，读回后可被现有batch readiness识别 |
| 每个已提交事件保留、续跑幂等、取消及时 | staging checkpoint逐事件原子保存并fsync，唯一moneyflow namespace writer lock；每次API前后取消检查、每批实际读回；原生事件是完成事实，checkpoint只记进度 | 中途取消/实际子进程退出、事件成功后checkpoint失败、重复执行、缺失/过大/坏checkpoint、锁冲突、文件或实例变化；已提交事实不回滚。进度单调，包含阶段/当前日/层/完成量/总量/%/更新时间/耗时 |
| 唯一writer和维护窗口 | 与原日更/历史共用moneyflow/writer.lock；执行前及批次前查两个job active状态 | active run拒绝，其他调用抢锁拒绝；正式执行前保证三个sensor停止、人工维护窗口独占。不保证任意外部事件写入的事务原子性，冲突读回即停止，不做数据库删事件回滚 |

instance identity只读取SDK现有storage配置/路径，不调用get_run_storage_id：当前实现可能在缺UUID时自动插入。正式只允许已存在的本机goldenshare_dagster PostgreSQL、关闭自动建表的原适配器；连接身份包含driver/host/port/database/user，不包含密码或read-only会话options。隔离测试绑定实际临时SQLite数据库路径；在计划和执行之间换instance即拒绝。

### 31.2 配置、容量和性能门禁

新拒绝预算集中追加原run_contracts/moneyflow.py：EVENT_MAX_WRITES=4096（分区键+mat+check工作项上限），EVENT_MAX_SECONDS=600（单次APPLY上限），EVENT_MAX_METADATA_READS=256（单次原生查询API调用上限）；源码持久化、代码加载生效，无env/Settings/数据库开关，消费者只有event helper及对应测试；通过dry-run结果、checkpoint和CLI进度可见。其余复用DATE_BATCH=100、RECORD_LIMIT=100、RECENT_CHECK_DAYS=20、unit120秒、DuckDB512MB/1线程/0spill、RSS768MiB及原路径/锁。全部拒绝上限在冻结计划中记录，不能由运营随意放宽。

| 路径 | 真实规模与读写预算 | 验收/拒绝 |
| --- | --- | --- |
| 计划/预检 | 全历史839日期/44 proof unit/1678文件，hash约4.36MB；最近20日40文件、100条字段SQL；无Prod/Tushare请求/分页、无数据写入 | 复用§30已实测约1秒的proof，计划写前完整冻结；最多20000历史日期，所选工作项不得超过4096。计划JSON≤32MiB，checkpoint≤256KiB；目标或hash变化立即拒绝 |
| 登记/物化 | ≤100日期一批；本表9批登记、1678个原生mat事件，每次调用独立持久化 | 正式预期839个新partition键、1678 mat；不包全历史数据库事务，每事件后保存progress、批后读回。取消/进程退出保留已提交事件，读实际事件补齐，不能按checkpoint盲跳 |
| 最近检查 | 仅原最近20日期，40个原生blocking check；每个check绑定执行时读取的mat | 一批≤100日期；每check之前同语义审计并检查对应Raw/Silver实际hash；已有FAILED/check target变化或元数据冲突停止，不重写文件 |
| 事件metadata | 单次查询最多100记录，按asset+日期批，check按精确key；不逐日期查历史 | ≤256个metadata读取API；截断且不能覆盖所需日期时拒绝；native写API的内部SQL另计，不把API调用数当数据库SQL数。总工作项2557，正常物化/check写1718次+分区批9次 |
| 可恢复与观察 | 原staging内原子替换plan/checkpoint，逐事件保存；锁与文件hash共同保证范围 | 初步预算≤10分钟、单批≤120秒；实测隔离native事件吞吐、控制文件fsync、查询次数/耗时/内存和代表性取消—续跑—读回。PG真实写入延迟留给获批正式样本，不把SQLite值冒充PG SLA |

官方runless入口及check文档已核对：[External assets instance API](https://dagster.io/docs/api/dagster/external-assets-instance-api)、[Partitioned asset checks](https://dagster.io/docs/guides/test/asset-checks)。本机SDK1.13.18的实际签名/原生存储行为仍作为实现与隔离验收依据，不使用最新版文档推断本机行为。CodeGraph覆盖原preview、writer锁、只读instance及其他数据集事件登记的调用链；读回/取消与锁语义以当前源码补核。原preview承载共享proof/state；新增event_plan冻结计划与实例身份，events负责登记和续跑，不建立新ready事实源。

### 31.3 实际验收（2026-10-10）

执行器已实现：默认只读，显式apply才登记；计划包含原cohort、90个控制文件hash、所选日期的Raw/Silver hash及实际存储身份。每次取得原共用writer后重新验计划，按≤100日期批处理；每个原生事件成功后原子保存checkpoint并fsync。取消或退出保留已提交事件；续跑重读原生事实，即使checkpoint缺失或比真实事件落后也不重复登记。坏hash、提前声称完成、非法阶段、过大文件或symlink checkpoint均拒绝。进度观察失败记录错误但不回滚事件；checkpoint保存失败停止领取新事件，后续重读恢复。

新执行器34个场景与旧preview/sensor/history promote65个场景最终联合回归99项通过，约81.41秒，日志见证据。原生临时instance验证真实子进程在事件提交后、checkpoint写入前os._exit(47)，重启补齐剩余三事件且复用原storage id；另有取消（包含最后一次读取期间取消）、checkpoint写失败、进度回调失败、错误实例/文件/控制/plan、active run/锁冲突、FAILED/stale check、事件截断、预算耗尽和范围外日期反例。首次两个反例测试用到了本机record不支持的namedtuple._replace，已改为实际构造函数；839日测试fixture的metadata也改为模拟真实源的≤64KiB流式分块，不放宽生产限制。跨上海午夜的联合回归发现原sensor测试使用固定NOW与实际日志时间，修正测试日志工厂为同一虚拟时间，18项sensor全部通过。上述修正只改测试，未跳过失败或改生产日期逻辑。

真实SQLite样本：101来源日期对应101键/202物化/40检查、343工作项，83次metadata读取、252次原子保存；同规模839来源日期对应839键/1678物化/40检查、2557工作项，229次读取、1749次原子保存，约8.6秒。最大日期批100；最近20日以外不写check。最终耗时、fsync累计/最慢值及进程peak RSS见本轮证据，不把本机SQLite速度当正式PG承诺。所有原P3控制文件、正式布局临时Parquet、来源请求次数前后保持不变；没有源站/Prod请求。旧日期子集重放不生成check。

受保护治理12项/480 subtests、完整静态门禁113项通过；runner只增加两个新资金流模块的精确只读路径。全defs隔离加载成功，无CLI/API/sensor行为变化，无主体边界或依赖矩阵变更。CodeGraph explore覆盖原proof/事件/锁/instance调用链，impact确认原preview没有其他业务调用方；索引未列出测试调用，已核对直接消费者并保持原11项测试返回合同。正式业务授权是唯一后续执行边界。

### 31.4 精确正式清单与批准后命令

2026-10-09 23:57（上海）首次正式只读，2026-10-10 00:06使用最终执行器复核，两个plan hash及差集不变：本机goldenshare_dagster PostgreSQL、关闭自动建表且默认只读。90个原控制证明未变；839来源日期为2023-04-17～2026-09-30。没有已有可复用分区或事件。两份JSON列全实际日期、1678文件hash及全部原证明，不以日期区间冒充完整日期清单：

| 清单 | 精确范围与待写量 | plan_hash |
| --- | --- | --- |
| [两日样本](../../reports/moneyflow_p4_mkt_dc_event_registration_sample_plan_20261010.json) | 2026-09-29、09-30；2分区键、4物化、4检查，总10工作项 | 90639d04bd102597671856d0d3d9584ca80cf5799d4d77b35190e5cd0c92e319 |
| [全量](../../reports/moneyflow_p4_mkt_dc_event_registration_full_plan_20261010.json) | 原839实际日期；839分区键、1678物化、40检查，总2557工作项 | e699ce04e04ed8e792a95ff72140251945aa282cda0b18ed25972517357ce92d |

两日预检7次metadata读取、约0.42秒；全量预检23次、约0.51秒（含两个active job查询）；整个计划生成加预检约2.04秒。plan JSON分别20956/389490字节（默认JSON编码口径；归档含缩进），低于32MiB。APPLY会在预检、取得writer及最终验收三次完整核对physical proof，最近检查阶段另外审计20日；全量单次预计229次metadata读取API，低于256上限，由839日隔离样本进一步验证。事件1718个，每事件独立提交，外加最多9次分区批登记；不包全历史事务。

**本次未执行以下写入命令。** 按方案§35.3，先批准两日样本并在维护窗口保证三个sensor停止、没有本表active job或其他人工writer；样本读回通过后再独立批准全量。全量计划包含已登记样本，执行时会实际复用，因此样本通过后剩余837键、1674物化、36检查。该清单不包含reload、池配置、启用sensor、正式job或其他六表。

在`lake_console/orchestrator`目录，先用同一文件执行只读预检，`daily_basic_event_instance()`不传writable；批准对应清单后，使用已有环境执行：

```bash
.venv/bin/python3 -B - <<'PY'
import json
from pathlib import Path
from orchestrator.defs.bootstrap.daily_basic_event_instance import daily_basic_event_instance
from orchestrator.defs.bootstrap.moneyflow_mkt_dc_events import report_market_moneyflow_history_events

# 第一阶段仅两日样本；全量须另行批准后改为full清单，并核对对应plan_hash。
plan = json.loads(Path('../reports/moneyflow_p4_mkt_dc_event_registration_sample_plan_20261010.json').read_text())
assert plan['plan_hash'] == '90639d04bd102597671856d0d3d9584ca80cf5799d4d77b35190e5cd0c92e319'
with daily_basic_event_instance(writable=True) as instance:
    result = report_market_moneyflow_history_events(
        instance=instance, plan=plan, apply=True,
        progress=lambda item: print(json.dumps(item, ensure_ascii=False), flush=True),
    )
print(json.dumps(result, ensure_ascii=False))
PY
```

执行后再次默认只读预检：样本差集应为0，两日两层readiness全绿且native check partition/target一致；全量结束后839键、1678 mat及40 checks差集为0。物理文件和90个原控制hash必须与清单相同。若预算、active run、身份或hash变化，停止并回报；取消用KeyboardInterrupt，已提交事件保留，以同一冻结清单续跑。checkpoint位于`/Volumes/datasource/data_lake_staging/moneyflow/history-full-20261009/events/<plan_hash>/checkpoint.json`，不能通过编辑它改变完成事实。

最终日志、源文件hash及实际值归档[登记执行器证据](../../reports/moneyflow_p4_mkt_dc_event_registration_evidence_20261010.json)。本次正式登记、reload、sensor启用及job执行均为0，P4仍未完成；下一步按上述两日清单批准后做正式样本。

## 32. P4 大盘历史事件正式两日样本验收（2026-10-10）

§31保留执行器交付时“尚未正式登记”的历史事实；本节为最新执行结果。管理员已明确批准上一轮提出的两日样本；原12文件提交为02fa9045，未推送。本轮目标只覆盖2026-09-29、09-30的2分区/4物化/4检查，未获得或执行全量批准。

### 32.1 执行入口、边界与恢复

工作目录`/Users/congming/github/goldenshare/lake_console/orchestrator`，使用已有`.venv/bin/python3 -B`，目标instance home为`/Users/congming/.goldenshare/dagster_home`。按§31.4的冻结sample plan执行，plan hash为90639d04bd102597671856d0d3d9584ca80cf5799d4d77b35190e5cd0c92e319；本机goldenshare_dagster PG、should_autocreate_tables=False。执行前和后使用默认事务只读适配器，只有登记阶段显式writable=True。没有启动或升级数据库，没有改变连接配置。

临时审计/执行脚本为`/private/tmp/moneyflow-p4-mkt-dc-formal-sample-20261010.py`，具体操作：

```bash
# 执行前纯只读预检（已执行）
.venv/bin/python3 -B /private/tmp/moneyflow-p4-mkt-dc-formal-sample-20261010.py
# 精确两日登记及其后只读验收（已执行一次）
.venv/bin/python3 -B /private/tmp/moneyflow-p4-mkt-dc-formal-sample-20261010.py --apply
```

脚本只加载已提交清单，复用原helper，不改其行为或新增正式CLI。读取三个sensor的原生持久化状态时采用PostgresScheduleStorage、只读URL、关闭自动建表；扫描106条sensor记录，三项本表sensor无持久化状态，源码默认STOPPED，未发现启用状态。两项job的active查询通过，原namespace锁提供唯一writer。正式Lake/staging目录已存在、无root symlink、剩余空间约2.93TB；不写探测文件或创建移动盘根。

正式写入仅为2个cn_a_moneyflow_mkt_dc_trade_days动态分区、4条runless materialization、4条runless blocking evaluation，及staging内sample plan/checkpoint。登记不包全历史数据库事务；每事件后保存checkpoint并fsync。完整日志和脚本hash已归档；取消/失败保留已提交事件，按同一清单恢复，不能删除原生事件回滚。该一次性样本脚本要求初始差集2/4/4，因此样本完成后不得再次用其--apply；续跑/幂等使用§31.4的原helper入口，默认只读重放检查已通过。

### 32.2 实际结果及硬口径对账

| 硬口径 | 实际证据 |
| --- | --- |
| 批准范围不扩大 | 仅两日、2键/4物化/4检查，总10工作项，completed=10、stage=complete；无job/backfill/sensor/pool变更，无其他六表写入 |
| 有界成本与持续进度 | APPLY约1.77578秒，53个metadata读取API（不含维护检查、前后验收与写API内部SQL）；进度单调，checkpoint=complete/100%，没有触发600秒/批120秒/RSS768MiB/读取256次预算 |
| native identity正确 | 四个mat storage id为7438584～7438587；run_id均为空；四个check都是SUCCEEDED/passed/blocking，partition分别对应两日，target storage_id/run_id/timestamp逐项匹配；这些id仅作诊断，不放入plan hash或RunKey |
| 完成事实来自原生事件与物理文件 | 默认只读postflight差集0/0/0，Raw/Silver两日四项readiness全部ready；sample checkpoint仅提供进度，不替代完成判断 |
| 原物理证明不变 | 样本和原全量proof再核1678文件hash及90个原控制hash；与旧cohort/checkpoint/promotion一致，无Parquet改写或源端请求；历史缺口没有补事件或制造绿灯 |
| 维护状态不变 | 前、写前、后均只读检查sensor状态，无本表启用记录；没有reload、pool配置或job，代码/子系统依赖边界不变 |

完整结果、事件身份、checkpoint、原数据hash和准确日志见[两日正式验收报告](../../reports/moneyflow_p4_mkt_dc_event_registration_formal_sample_evidence_20261010.json)。之前22份moneyflow报告及两份冻结plan保持原字节，不将旧“正式写入0”的报告改成现在的结果。

### 32.3 下一阶段准确剩余清单

全量清单仍使用§31.4已提交的full plan，hash e699ce04e04ed8e792a95ff72140251945aa282cda0b18ed25972517357ce92d，不重新生成或排除样本日期；原生状态会实际复用样本。只读全量预检completed=10/2557，缺837键/1674物化/36检查，剩余2547工作项。核验所用23次读取API、约0.49秒，未执行全量写入。

下一步需独立批准full plan：scope仍仅moneyflow_mkt_dc原839来源日期，实际新增837分区及1710个事件，最近20日检查总量最终为40。准确入口沿用§31.4，将JSON路径换为`../reports/moneyflow_p4_mkt_dc_event_registration_full_plan_20261010.json`，核对上述full hash后显式apply=True；其余参数、目标、锁和拒绝预算不变。

正式两日样本约1.78秒不能作为全量时长保证；若按剩余工作项简单线性放大，约7.5分钟，仍只是粗估（样本包括固定预检/最终审计成本）。完整执行保持≤600秒、每批≤120秒、≤256次metadata读取，不达标停止，保留已登记事实续跑，不提高预算或重写文件。本轮只修改本方案、总方案和新增验收报告；P4整体未关闭、P5未执行。

## 33. P4 大盘全量历史事件正式执行与后验（2026-10-10）

本节回填原§31.4和§32.3全量清单获批后的实际执行，不改执行器、冻结计划或预算。管理员批准原文为“提交修改，然后批准按全量清单执行，继续推进”。样本收尾先提交c1058a05，实施代码仍为02fa9045已验收版本，七个登记相关源码/测试hash保持一致。CodeGraph explore确认executor→共享native state及instance适配器链路，直接代码核对维护状态查询和正式加载入口；本轮无contract消费者迁移或人工待确认的新依赖边界。

### 33.1 准确执行入口与范围

工作目录`/Users/congming/github/goldenshare/lake_console/orchestrator`，仅使用现有`.venv/bin/python3 -B`，不安装依赖。只读预检后执行以下原helper薄driver，driver源码/hash及日志归档到本节报告。driver固定读取原全量JSON、校验原hash/839日/2557工作项，再调用§31的原生执行器，维护状态只读检查不做start/stop。

```bash
.venv/bin/python3 -B /private/tmp/moneyflow-p4-mkt-dc-formal-full-20261010.py
.venv/bin/python3 -B /private/tmp/moneyflow-p4-mkt-dc-formal-full-20261010.py --apply
```

默认命令只读；实际两条命令日志分别写入`/private/tmp/moneyflow-p4-mkt-dc-formal-full-preflight-20261010.log`和`/private/tmp/moneyflow-p4-mkt-dc-formal-full-apply-20261010.log`。薄driver的首次APPLY断言批准差集837/1674/36，不能将此首次命令用作任意恢复入口；如出现部分完成，恢复仍按§31使用同一冻结plan和原helper，重读原生事实，只补剩余。本次一次完成，没有实际取消、退出或再次APPLY；恢复与幂等故障注入沿用已记录的隔离验收，不冒充本次正式结果。

正式instance仍为`/Users/congming/.goldenshare/dagster_home`的本机PG goldenshare_dagster，存储关闭自动建表。读阶段PG事务默认只读，写阶段仅显式writable=True；telemetry关闭。目标仍为历史operation history-full-20261009，cutoff 2026-09-30，原cohort hash与文件证明不变。

唯一新增控制目录：

```text
/Volumes/datasource/data_lake_staging/moneyflow/history-full-20261009/events/e699ce04e04ed8e792a95ff72140251945aa282cda0b18ed25972517357ce92d/
  plan.json
  checkpoint.json
```

原样本目录/事件复用；不更改原90控制文件或1678正式Parquet，不把checkpoint当第二份完成事实源。未使用Kopia或旧Lake。

### 33.2 硬口径对账与实际成本

| 原硬口径 | 正式证明 |
| --- | --- |
| 只登记原实际来源日期 | 839日期仍为2023-04-17～2026-09-30；仅新增837键，原样本两键复用 |
| 物化指向已验收文件 | 新增1674条，两层总1678；每条partition及file hash匹配，Silver匹配同日Raw hash |
| 最近20实际来源日检查 | 新增36条，原4条复用；合计40 SUCCEEDED、passed、blocking，target storage_id/run_id/timestamp均正确 |
| 不以checkpoint跳过 | 全量native读回完成2557项；默认预演差集为0；原样本4个mat identity未变化 |
| 文件/控制不变 | 原90控制SHA与1678正式文件全部匹配冻结证明，文件写入0；最近20日两层正式SQL通过 |
| 有界API/时间 | APPLY30.140秒，helper metadata229次，原600秒/单批120秒/256次上限未触发；Native写API内部SQL及外围验收另计 |
| 原生持久化与进度 | 新增1710原生事件及837分区，2557/2557，checkpoint complete/100%，输出completed单调；已提交原生事实不依赖临时报告 |
| 当前可消费检查 | 最近20日按10日期一批运行原readiness，两层40项均ready；不逐日深扫839日、不补早期check |
| 业务边界 | Prod/Tushare请求0、Parquet写入0、reload/pool/sensor/job变更0、其他六表P4写入0 |

执行前staging空闲约2.93TB、两根已挂载且无根symlink。真实PG全量成本已落档，不再以样本线性外推7.5分钟作为结果；本次30秒仅为本次实际执行，不是通用SLA。本轮无代码修改，复核既有99项代码SHA及原25份报告/manifest，未重复运行或将此前测试冒充新测试。文档完整性和差异检查结果回填报告；无主体分层、依赖矩阵、DatasetDefinition、现行API/CLI或配置变更。

### 33.3 下一阶段只读准入结果

使用本机正式webserver `http://127.0.0.1:3000/graphql`发纯query，10秒超时、响应上限2MiB。原生workspace返回orchestrator / __repository__ LOADED，85 jobs/95 sensors中可见本表两个job和三个STOPPED sensor（默认亦STOPPED）；只查询身份和维护状态，不宣称运行进程源码与工作区逐字一致，不请求reload。

本表pool尚无持久化limit，实际slot0、pending0。原只读事件适配器刻意没有run coordinator，原生get_concurrency_info在pool缺limit时会访问coordinator默认配置，本轮首次只读调用因此失败且未写入；后改用既有native表的3次定键只读查询读取limit/slot/pending，不改适配器、不构造新实例或落配置。缺少已确认容量1，故目前不能判定自动化准入通过。

正式SSE日历按原sensor SQL读取2026-10-01～审计当日最近10交易日，结果为2026-10-08、10-09；本表两日partition/Raw/Silver均缺。历史截止后的这两个明确日期是后续接续窗口；本轮不采源，不证明源可用性，不登记新分区或生成候选。接续边界不能漂移回9月历史；日更登记时间仍上海22:00。

下一开发切片沿原P4卡片接入moneyflow_ind_ths，再逐个推进其余；本表pool容量1和三个sensor的启用另列精确运维清单并独立准入，P5真实日更及两日接续仍后置。全量历史阶段已关闭，整个P4未关闭。完整原生身份、控制证明、日志/hash与上述准入只读结果见[全量正式证据](../../reports/moneyflow_p4_mkt_dc_event_registration_formal_full_evidence_20261010.json)。

## 34. P4 同花顺行业资产接入（2026-10-10，编码前设计）

管理员要求“提交修改吧，然后继续推进下一个开发切片”，对应§33.3指定的moneyflow_ind_ths。上一轮全量登记收尾提交059ec20b。本轮仅接入该表Raw/Silver、分区、两个blocking checks、两个独立job和catalog；不添加sensor、历史event入口或正式运行。本节继承§6的完整12字段实施卡与模板§7A，不修改P0/P1来源、金额亿元或历史494日期/44460行事实，不补源缺口。

### 34.1 开发硬口径与消费者

| 硬口径 | 代码落点 | 正反验收 |
| --- | --- | --- |
| 一个源对应独立数据集 | assets/checks/jobs各moneyflow_ind_ths.py；专属cn_a_moneyflow_ind_ths_trade_days；registry/name_mapping | 两job分别仅选择本层与本层check，Silver仅依赖本Raw；不得选择大盘、calendar或股票池 |
| 源端12字段保真 | 复用daily_schema/daily_fields及build_daily_moneyflow_raw_candidate；不修改builder参数 | 单日90行真实归档fixture、NULL/负值/精度；错字段、错日、重键、空或两轮不同不发布 |
| 两轮稳定且完整 | 一个既有collect_daily_moneyflow session，单日trade_date、limit2000、offset递增、60秒间隔 | 分页及结束页由原候选测试覆盖；正式资产job读回源/Raw/Silver行数与请求参数；不按代码或当前目录裁剪 |
| 当前已绿Raw才能供Silver | 原asset_readiness_status，精确同日最新mat identity/file hash，随后核对实际Raw hash | 无check、错日、hash变更阻断，无源请求；不是只看文件存在 |
| 候选验证与正式check共用SQL | audit_daily_moneyflow_file/equality/standardization；check显式partitions_def、blocking=True | 实际partitioned job及native check存储同日SUCCEEDED；错日/资金差异有FAILED原生记录 |
| 发布协议只维护一份 | 将mkt_dc_update的路径/挂载/空间、intent/fsync/逐文件replace协议抽取io/moneyflow_update_publication.py；两表直接消费 | 大盘原25项回归；两表取消、替换后退出、幂等、旧目标变化/symlink/非法文件反例，原大盘revision和入口不变 |
| 行业完整来源证明 | io/moneyflow_ind_ths_update.py：receipt的dataset/date/count/scope/request/gap、两轮文件hash和SQL业务集合相等 | 90行计数，不套大盘恰好1行；复核文件缺失/被改/receipt跨表不得提升；原candidate迁移后可用目标与未迁移verification核对 |
| 正式资源不作测试 | fake源/虚拟时钟、临时Lake/staging/SQLite instance；治理使用原受保护runner | 正式Lake/PG/event/sensor/job/Prod读写0；本轮源复核未取得新结果，不能计作真实运行 |

正式名称固定为§6卡片中的两asset、两check、两job及专属partition。definition登记schema/source/path，runtime只登记实际行数/hash/observed columns；不将catalog改为factory/planner，不增加Gold、配置页、Prod DatasetDefinition或API。中文dataset名为“同花顺行业资金流向”。手动job使用明确partition_key，无新增run config参数；每次仅一个日期，不解析run key。

CodeGraph explore覆盖大盘asset→update与source契约，impact update_market_moneyflow_raw覆盖大盘Raw入口；索引未列完整测试及私有monkeypatch消费者，已直接源码核对本表候选/SQL、现行readiness、catalog及大盘definition测试。发布协议提取迁移所有调用与测试注入点，不保留旧协议副本、旧别名或兼容模式。生产Web/API/前端没有本资产消费者；其他五表尚无active资产，不因共用candidate能力而接入。

### 34.2 性能、配置及验证边界

| 项目 | 已有样本与本轮上界 | 拒绝与验证 |
| --- | --- | --- |
| 日期/身份/枚举 | 每次1日，trade_date+ts_code；不展开行业成员或证券对象；90行真实归档样本 | 非目标日期、重键或空拒绝；单轮≤20000行 |
| Tushare分页 | 90行时两轮各1请求；整页必须结束页；每轮最多11页，两轮最多22页，重试仍受共享64请求/300秒预算 | 原collector不改；有限重试、30秒请求预留及60秒稳定间隔；配额管理员已确认充足 |
| 列式读写 | Raw/verification各1日≤20000行，Silver候选≤20000行；两层正式各1文件，样本约8KiB/层 | 原DuckDB512MB、1线程、existing_no_spill，RSS≤768MiB；SQL集合对账，不Python明细计算 |
| 原子边界/恢复 | 共用moneyflow/writer.lock；每文件intent→os.replace→读回complete，Raw/Silver非整体事务 | 重读candidate/target/verification、实际hash；不自动删除候选、回滚事件或备份 |
| 空间/耗时 | 沿用挂载、同设备、首次空闲64GiB；正常日预计60秒等待加两请求和秒级本机IO，网络耗时无新实测 | 既有源300秒/RSS/磁盘拒绝线不放宽；隔离耗时分开，不把虚拟等待当网络SLA |
| Lake/DG正式操作 | 本轮0写入，无reload/pool/sensor/job/dynamic partition/event操作 | 后续历史登记另立清单；现有988历史文件不重建 |

无新增env/Settings/数据库/可调预算配置。稳定schema、paths、请求预算、pool名称来自原合同，新增check名称集中run_contracts/moneyflow.py；其消费者仅本表assets/checks/catalog与测试，definition加载生效，metadata/check和catalog对运营可见。共享发布协议新增必传dataset及validator属于内部调用合同，不是运营配置；大盘显式传原dataset和原audit，原checkpoint revision不变。

来源证据已读取P0归档：默认字段12个、显式全字段和身份关键字段、无参数/对象/时间点/区间/SDK分页；2026-09-30源/Prod均90行、两轮各90且业务差异0；复用fixture。当前MCP未暴露limit/offset，分页依据仍是归档SDK实测。本轮额外两次MCP请求等待未完成已停止等待，没有结果；不能把它写成成功、空数据或新源行为结论。在线Dagster文档请求连接失败；使用dagster-expert参考、现行1.13.18官方SDK实现和既有partitioned checks实测校准API，并通过本轮隔离job重新验证。不修改Tushare参数或字段合同，P5仍须真实新增日期验收。

### 34.3 本开发切片验收通过

实现两个独立资产、两个blocking检查、两个独立job、专属动态分区及中文catalog。Raw按明确交易日完整采集行业，Silver只读取同日已绿且实际hash匹配的Raw；12字段、亿元、NULL和负值保持原合同，仅日期标准化。目录治理发现新资产源文档链接误指DC，已修正为0343 THS文档并全量重跑通过。

| 硬口径与验证 | 本轮实际结果 |
| --- | --- |
| 独立身份、来源证明、同日readiness、发布及恢复 | 行业30项与大盘25项共55通过；包含不串表、无Raw/check/错日/变更hash阻断、receipt四类损坏、退出/取消后续跑和幂等，23.32秒 |
| 分页、金额/整数精度、两轮稳定、物理合同 | 既有行业和大盘候选测试80通过，5.35秒；未放宽20000行、64请求、300秒、512MB或64GiB准入 |
| 90行真实归档样本端到端 | 2026-09-30源样本两轮各90；第二轮逆序，Raw/Silver各90、reject 0、双向业务集合一致；2请求，明确12fields、limit2000/offset0；样本881142.TI的行业/56公司/净额14亿元读回一致 |
| 原生partition/check归属 | 两层同日SUCCEEDED且checked_row_count=90，check target storage_id/run_id/timestamp与各自实际物化一致；不是只验证函数返回True |
| 单日文件/隔离成本 | Raw8110B、Silver8086B；两个job合计531.434毫秒，fake请求/虚拟60秒时钟，不能外推真实源耗时或正式SLA |
| catalog与全库门禁 | 受保护runner治理12项及486个subtests通过；静态113项全部通过，runner完整15批无skip或权限放宽 |
| 完整definitions | dg check defs --use-active-venv --no-check-yaml成功；独立/private/tmp instance、telemetry关闭、UV离线/no-sync、不加载正式凭据或提交job |
| 源码/文档 | 改动文件Ruff和src/tests致命检查通过；文档完整性与diff检查记录于报告；CodeGraph explore/impact用于预审，开发后sync/status为up-to-date |

发布协议仅抽取一份，原大盘公开入口和checkpoint revision保持不变，全部内部调用及测试注入点迁移；没有兼容副本、额外配置或子系统依赖变化。原26份资金流历史报告/清单逐字匹配059ec20b；本次不将既有P0真实接口证据冒充新请求结果。模板§7A的来源、字段、单位、预算、恢复与验证映射见§6/§34.1～3及[本轮证据](../../reports/moneyflow_p4_ind_ths_evidence_20261010.json)。

本轮正式Lake/Prod/PG/分区/event/sensor/job/pool写入及reload全部0。本表既有494日/988历史文件没有重建或本轮重新扫描，不将本轮隔离验收宣称为正式日更验收。当前切片完成，整个P4仍开放、P5未进入。下一开发切片为本表22:00分区注册、Raw/Silver更新sensor和有界历史登记预演；正式登记及启用仍需精确清单和对应阶段批准。

<a id="moneyflow-ind-ths-automation"></a>

## 35. P4 同花顺行业 sensor 与历史预演（2026-10-10）

管理员要求提交并继续§34.3下一切片；资产接入已提交5033dc1f。本轮仅实现本表三sensor与只读历史预演，原494来源日期/44460行/988物理文件沿用P3冻结证明；不补源缺口，不实现本表APPLY，不启用sensor、不改pool或reload。

### 35.1 硬口径、共享能力和影响面

| 硬口径 | 代码与消费者 | 正反验收 |
| --- | --- | --- |
| 三个独立STOPPED sensor | sensors/moneyflow_ind_ths_sensor.py；注册cn_a_moneyflow_ind_ths_trade_day_sensor，更新分别为两job名加_sensor | 同行业分区/job身份；统一tags为quote_data+partition/raw/silver+partition_registration/asset_update；无Tushare resource，无跨表run/state |
| 上海22:00、SSE日历 | 原trade_day注册helper，行业历史起点2024-09-10；更新起点仍2026-10-01 | 当日22点前不登记；历史漏登记可恢复，22点后当日优先加最早缺日，最多2键；非交易日不造当日键；更新22点前不读资源/event |
| 最近10日、每tick一个run | 将大盘evaluator/注册编排移到moneyflow_update_selection.py，两表各自明确contract绑定，保留大盘入口 | 当前日优先、再未完成日、再每日复核；active run阻断；缺分区、坏check/hash、查询饱和阻断；不对十日逐日调用event API |
| 绿check精确归属且实际文件匹配 | 共用batch_moneyflow_readiness，纯事件身份+hash；两表独立assets/checks/paths | storage_id/run_id/timestamp全部一致，限100记录/查询；缺文件/symlink/超64KiB/变更阻断；Silver新Raw hash只在已绿时提交 |
| 有限重试和cursor独立 | 既有run_key与六次attempt，run records为权威；cursor身份绑定本表job/partition | 请求重放不烧attempt、cursor丢失仍最多6次；坏JSON/超8KiB/跨表cursor拒绝；10日状态目标2KiB |
| 临时源错误显式标记 | 当前collect_daily_moneyflow沿用mkt分类：failed_pages全部retryable且非预算错误才允许；source_pending和source_unstable允许下一tick重采；Raw候选complete_round按原SQL的不稳定原因标记，归一化/精度/schema/重复仍永久失败 | 实际失败job原生metadata读回；空/两轮不同/timeout可重试，权限/schema/精度/预算不重试；无需改参数或field合同 |
| 冻结历史仅本表证明 | 抽取history_event_preview中的proof/state到moneyflow_history_event_preview.py；每表入口固定绑定；大盘plan/APPLY保留原入口及revision | 全988文件hash/54控制，最近20日两层同正式SQL；每100日一查询，不逐日readiness；跨cohort/篡改/缺文件/旧check失败阻断 |
| 默认纯只读 | preview_industry_moneyflow_ths_history只暴露查询，无apply/lock/checkpoint/save；正式只读使用既有daily_basic_event_instance默认read-only | 缺分区/两层mat/最近check明确差集；写入trap、重复预演不改文件/event；不创建instance/DDL、不调用sensor evaluation |

为避免主逻辑复制，新增固定内部MoneyflowAutomationContract仅绑定已接入mkt_dc/ind_ths的身份、check、分区起点，不生成Definitions，不消费catalog运行，不是运营配置。其字段和消费者统一落在run_contracts/moneyflow_automation.py，来自既有moneyflow常量/明确schema身份；无env、Settings、DB或开关新增，定义加载生效，cursor/tags/metadata对运营可见。两表共用运行预算，不增加额度。

CodeGraph search/explore定位evaluate_market_moneyflow；impact覆盖batch_market_moneyflow_readiness的sensor、测试、历史APPLY读回，market_moneyflow_history_proof覆盖plan与APPLY。直接源码补核私有monkeypatch、preview只读方法和现有daily_basic_event_instance初始化关闭行为。迁移全部内部调用和测试注入点，公开大盘入口保留为长期数据集适配器，不保留协议副本。通用collector只有daily Raw writer消费，六表候选测试；目前仅行业资产消费该writer，其他五表未启用，因此本轮不会批量启动其他数据集。source错误分类属于原§2已确认自动化语义补齐，不改API/request/field或物理校验通过条件；SQL本身保持纯校验，仅在采集边界给不稳定错误标记。

### 35.2 性能与验证预算

| 项目 | 设计上界/依据 | 超限处置与验收 |
| --- | --- | --- |
| 注册器 | SSE calendar 1文件，原helper最多3 SQL，2次dynamic partition读取；返回≤2键，注册数≤20000 | 21点前不造当天键；过大分区拒绝；只返回SensorResult，不执行正式登记 |
| Raw更新tick | 最近10 expected，日历1 SQL/文件；2 active-run查询、1分区读取、2 readiness查询、1 run-record查询、最多1失败记录查询，共≤7 native API；每查询≤100记录，物理hash≤10文件/640KiB | 查询饱和、hash超64KiB或坏证据停止；1个RunRequest；实际10日profiling，不以单日代替 |
| Silver更新tick | 日历1 SQL，2 active+1分区+4 readiness，≤7 native API；hash≤20文件/1280KiB，无源请求 | 1 RunRequest；Raw未绿/坏Silver不提交；仅已绿Raw修订允许重建Silver |
| 本地热路径成本 | 单日行业真实归档90行约8KiB/层；日历仍由既有资源读取，不新增DuckDB配置；稳定路径目标<1秒，隔离10日上限2秒 | 测试记录SQL/API/hash文件/字节/cursor/耗时；超过停止分析，不升窗口或读历史兜底 |
| 行业全历史预演 | 494日/44460行/26日期批次；988文件hash，约7.6MiB仅估算；54个已有控制；2×ceil(494/100)+2check+1partition=13 native读取 | 每unit≤120秒、RSS≤768MiB；控制前后hash，SQL只深检最近20日两层40文件、20组标准化对账，不把文件数当SQL语句数；关闭spill；未知范围/改变文件拒绝 |
| 预演输出/后续登记 | 只输出/tmp或repo报告；预期494键、988物化、40check，共1522工作项/1028event，当前差集必须正式读回确认 | 正式0写入；预演不实现APPLY。本表可恢复事件执行器是下一切片，正式样本/全量另按清单批准 |

本轮隔离测试使用fake源/时钟、临时Lake/staging/SQLite；大盘sensor/preview/plan/APPLY回归，六表候选回归，受保护sensor-tags/catalog/static与完整defs加载。正式只读预演只读取现行Lake与既有本机PG，不连接Prod/Tushare，写报告在/private/tmp；先检查代码及方法无隐含写入。历史源缺口不得加进登记日期集合。官方sensor/partition文档已本轮读取，实际版本API继续由既有SDK和隔离原生记录验证。

### 35.3 本切片验收通过，历史登记仍待执行器

三个独立sensor已定义并默认STOPPED，沿用600秒最小评估间隔：专属分区注册器、Raw更新、Silver更新。登记当天分区的时间仍为上海22:00；注册器可以恢复更早的历史漏登记日。两层更新仅处理2026-10-01之后最近10个SSE交易日，一次提交一个日期；临时源错误按原方案允许有限重采，schema、身份、精度和预算错误继续阻断。没有开启sensor、提交job或reload正式代码位置。

| 硬口径与验证 | 实际结果与证据边界 |
| --- | --- |
| 行业注册/更新/重试/cursor与身份隔离 | 23项通过；包含22点门禁、行业起点、跨表/跨层cursor拒绝、原生失败metadata、两轮数量/业务变化可重试、六次持久化attempt上限 |
| 六表采集与两表定义回归 | 582项通过，72.67秒；字段、分页、精度、取消/退出恢复、定义合同未放宽；fake源与临时时钟 |
| 大盘sensor/预演/可恢复事件执行器及行业预演 | 76项通过，81.84秒；包含重复纯读取、坏cohort/控制/文件拒绝、原生check identity与跨表事件隔离；保留原大盘入口和revision |
| 10日行业热路径 | 隔离SQLite中运行真实job，使用90行归档样本改写为明确的合成未来日期；Silver tick 23.420毫秒，日历1 SQL、native读取7次、20文件161960B、cursor595B，tick源请求0；不是未来源端实测或正式SLA |
| 正式行业冻结历史 | 上海2026-10-10 23:30左右纯只读预览，494实际来源日期、44460行、26日期批次、988文件8004292B全部匹配；54控制前后不变；最近20来源日40文件/20组SQL对账通过 |
| 正式原生差集 | 494分区键待登记，Raw/Silver各494物化与20最近检查待补；没有可复用本表事件。合计1522工作项/1028事件；13次native读取（1分区+10物化+2检查），预览0.8259秒 |
| 最终源码与定义门禁 | 受保护静态113项完整15批、catalog12项/486 subtests通过，无skip或权限放宽；去除正式凭据的临时instance中完整dg check defs通过；18个改动Python文件Ruff与全src/tests致命检查通过 |

本轮先用CodeGraph search/explore/impact审计共享调用链，再迁移大盘/行业适配器、全部内部调用和测试注入点；最终sync/status核对索引。变更仅在orchestrator及对应设计、治理/拓扑和证据报告，无Prod DatasetDefinition、API/CLI、前端或主体依赖矩阵变化。正式Tushare/Prod请求、Parquet写入、分区/event/job/sensor/pool变更及reload全部0。原27份资金流历史报告/清单匹配5033dc1f。

验证期间一次无文件参数的Ruff format误扫其他Python文件；逐文件AST核对后，557个本轮未改文件恢复原HEAD内容，两个测试清单恢复后仅重加本轮7条读取路径及3个sensor身份。最终受保护静态与catalog已重新完整通过，误格式化不进入交付。曾发现共享proof局部变量覆盖dataset contract及静态sensor身份清单未更新，均已修正并重跑相关完整套件，没有跳过失败项。

结果见[本轮证据](../../reports/moneyflow_p4_ind_ths_automation_evidence_20261010.json)。本切片完成，P4仍开放、P5未进入。下一切片只开发本表可恢复事件登记执行器，冻结两日样本与全494日清单；正式样本及全量APPLY分别按清单批准，不把本轮继续开发授权扩展为正式登记、sensor启用或其他五表接入。

## 36. P4 行业历史事件可恢复登记（2026-10-10，编码前）

管理员要求提交并推进§35.3下一步；行业调度和只读预演已提交bf6fa7bf。本轮按原§31登记协议接入moneyflow_ind_ths，范围仅执行器、隔离验收和只读冻结清单。正式登记、reload、pool或sensor启用不在本轮执行范围。

### 36.1 硬口径与实现、消费者、验收

| 硬口径 | 实现落点与消费者 | 正反验证 |
| --- | --- | --- |
| 一份协议、两表独立身份 | 从大盘提取moneyflow_event_plan.py与moneyflow_history_events.py；大盘/行业event_plan与events各为长期固定数据集适配器；共享固定automation contract | 原大盘34场景回归；原正式样本/全量plan逐字再构造对账，原revision/hash不变；行业适配器拒绝大盘清单，不调用其他五表 |
| 只认P3冻结日期、文件及实际行数 | common history proof从本表plan.date_counts追加行业entry.row_count；保留大盘原entry形状；本表plan冻结dataset/revision、54 controls、日期/两层hash/行数与本机storage identity | 行业90行实际归档、89/90不同日计数；缺少/伪造row_count即使重算plan hash也拒绝；范围外日期、坏文件/control/实例拒绝；不按当前股票或行业对象池裁剪 |
| 默认纯只读、显式APPLY | report_industry_moneyflow_ths_history_events默认apply=False；原适配器关闭DDL、默认read-only；readonly只查两job active及批量native差集 | 重复预演不建目录/锁、不写plan/checkpoint/分区/event；apply非bool拒绝；不加入Definitions、不新增CLI或自动触发 |
| 分区→物化→最近20日check→读回 | 专属cn_a_moneyflow_ind_ths_trade_days，两层物化含冻结行数/实际hash/原checkpoint；Silver绑定Raw hash；check先复用正式industry SQL并核对冻结行数，再绑定mat三字段身份；执行器核对已有行业mat/check记录的行数元数据 | 旧日期只物化、不伪造check；两层原生记录count正确；FAILED/stale/错hash/错行数或上游修订冲突停止；最终批量差集0和少量readiness验收 |
| 逐事件持久化、幂等恢复 | 沿用writer.lock、events/<plan_hash>/plan.json与checkpoint；每native event后fsync原子保存；native事实为完成依据 | 中途取消、实际子进程在event后checkpoint前退出、状态写失败、进度回调失败、缺失/滞后/伪造checkpoint、重放；保留已提交事件，不删除或回滚 |
| 维护窗口与预算 | 每批查本表两job active及instance identity；所有native读取和写入前后取消；原600秒/单批120秒/256读取/4096项不变 | active run/锁冲突/symlink/超时/读写或内存预算拒绝；隔离494日期全规模，记录API、批宽、fsync、RSS和耗时；正式执行前另确认三sensor停止和独占writer |

CodeGraph explore/impact覆盖build/validate_market_moneyflow_event_plan与report_market_moneyflow_history_events；部分同名token搜索混入其他域，直接核验当前实现、唯一测试调用与测试monkeypatch/子进程脚本。迁移全部内部消费者和测试注入点；大盘公开函数签名保留，不保留重复协议或兼容开关。没有生产Web/API/前端、DatasetDefinition或主体依赖矩阵变更。

### 36.2 配置审计、性能与验收边界

没有新增env、Settings、DB配置、resource、预算参数或可调开关。唯一新增稳定身份industry_moneyflow_ths_history_events_v1落在原固定automation contract的event_revision，消费者为plan builder/validator和执行器；定义加载生效，在冻结清单/进度可见。继承§31.2原拒绝预算，日期及行数取已冻结证明，不从运营输入拼装。

| 路径 | 明确规模/成本 | 拒绝/验收 |
| --- | --- | --- |
| 全证明与计划 | 494实际日期、44460行、26历史unit、988文件8004292B、54控制；最近20日40文件/20组正式SQL；无源对象/枚举/分页/Prod/Tushare请求 | proof每次≤120秒、RSS≤768MiB、DuckDB512MB/1线程/0spill；plan≤32MiB；坏hash或未知日期拒绝。两份计划生成可以各完整读proof，不能改成全494日SQL深扫 |
| 两日样本 | 2026-09-29、09-30；2键/4mat/4check，总10项；冻结每日期row_count，拒绝固定1或固定90 | 临时真实SQLite取消—退出—续跑—读回；正式PG写入另批准，预计本机秒级不能作PG承诺 |
| 全量登记 | 494键/988mat/40check，总1522项/1028事件；登记5个≤100日期批，物化5批、检查1批；每原生写独立提交，不包全历史事务 | ≤4096项/600秒/每批120秒/256读取；metadata每query≤100，日期批≤100；预算不足停止，保留已提交事实 |
| 原子边界/进度 | staging内plan/checkpoint保存，checkpoint≤256KiB；逐事件完成量/总量/%/当前日层/阶段/更新时间与耗时，API读前进度更新 | 状态写失败不回滚事件；停止领取新unit；重读native identity而非checkpoint跳过；不添加新数据库实体 |
| 最小与容量证明 | 90行业行归档fixture；不同日期89/90行；完整494日期临时文件/native instance，以当前正式行数和event数量证明预算 | 文件/hash/源调用数前后不变、旧日期check为0、重复执行新增为0；只写隔离目录，不能宣称P5或PG正式写入通过 |

复核官方[runless instance API](https://dagster.io/docs/api/dagster/external-assets-instance-api)、[asset checks](https://dagster.io/docs/guides/test/asset-checks)、[partitions](https://dagster.io/docs/guides/build/partitions-and-backfills/partitioning-assets)与安装SDK1.13.18；原runless检查的internal target API继续按本机隔离原生记录验收，不升级依赖。后续形成精确两日/全量JSON及命令，正式业务批准仍分两阶段。

### 36.3 执行器与隔离验收完成（2026-10-11收尾）

共享plan与可恢复执行协议分别落在moneyflow_event_plan.py、moneyflow_history_events.py，大盘与行业各有固定适配器。行业清单逐日绑定P3的row_count，物化、检查和已有事件读回都核对该数量；大盘继续保留单行语义、原revision、公开入口及计划格式。正式原两份大盘清单通过重新构造校验，plan hash分别仍为90639d04bd102597671856d0d3d9584ca80cf5799d4d77b35190e5cd0c92e319和e699ce04e04ed8e792a95ff72140251945aa282cda0b18ed25972517357ce92d，文件字节未改。

| 硬口径与验收 | 本轮实际结果 |
| --- | --- |
| 行业恢复、原大盘回归与两表预演 | 103项全部通过，119.02秒；涵盖逐事件取消、实际子进程在写event后保存checkpoint前退出、幂等重放、缺失/滞后/伪造checkpoint、进度回调失败、active run、互斥锁、预算及错误实例/文件/计划 |
| 行业行数与身份 | 归档真实90行fixture；另造明确89/90行两日样本，Raw/Silver物化及blocking检查原生读回数量正确、target storage_id/run_id/timestamp一致；七类重算hash的错row_count清单、跨表清单、已有事件错行数均拒绝 |
| 全494日容量 | 临时Lake/SQLite以归档90行业行改写为494个合成日期，44460行；1522/1522工作项、1028事件、494键完成，141次metadata读取，最大日期批100；重复执行新增0，旧日期不伪造check |
| 本机隔离成本 | APPLY 5.296秒，1047次原子控制文件保存合计0.386秒、最慢3.329毫秒；进程peak RSS约424.9MiB。源请求、Parquet和原控制hash不变；该数字不作为正式PG耗时或源端SLA |
| 受保护门禁 | 静态113项完整15批、catalog12项/486 subtests通过；runner只增加四个明确源码读取路径，无skip或权限放宽，正式资源拒绝区前后未变 |
| 完整definitions与源码 | 去除正式凭据、临时instance、UV离线/no-sync下完整dg check defs成功；11个本轮Python文件Ruff和全src/tests致命检查通过；文档完整性、diff及CodeGraph sync/status见报告 |

计划硬口径对账：表独立身份/正确数量由固定contract、proof、plan和原生metadata测试覆盖；最近20日检查由共享执行器及全494日容量测试覆盖；纯只读由默认入口和写入trap覆盖；逐事件提交及恢复由临时原生instance、实际退出/取消/重放验证；预算和拒绝条件由现有常量及超限反例验证。模板§7A的来源、范围、时间、资源、性能与恢复继续使用§6/§36.1～2，原P3 source counts是历史事实，不用合成样本证明未来源端可用性。

全量正式PG登记成本、维护窗口、正式check/readiness读回尚未验收，必须由获批样本与全量执行补齐；sensor启用、pool容量1和P5真实日更仍后置。CodeGraph explore/impact已用于共享协议及调用方预审，直接补核私有测试和子进程注入点；开发后sync/status为up-to-date。变更仅orchestrator内部协议、适配器、测试和两份设计/报告，无主体依赖矩阵、Prod DatasetDefinition、API/CLI或前端变化。原28份资金流报告/清单逐字匹配bf6fa7bf。本轮正式写入及Prod/Tushare请求全部0，结果见[执行器证据](../../reports/moneyflow_p4_ind_ths_event_registration_evidence_20261010.json)。

### 36.4 精确正式清单、命令与后续边界

上海2026-10-10 23:57纯只读生成与预检，目标为既有goldenshare_dagster PG，默认read-only、关闭自动建表。完整证明覆盖2024-09-10～2026-09-30的494个实际来源日期、44460行、988文件8004292B及54控制hash；逐文件hash一致，SQL深检仍仅最近20来源日两层40文件/20组标准化对账。原operation为history-full-20261009，cutoff为2026-09-30；两份清单列精确日期和逐日row_count，不把日期区间或源缺口当待补日期。

| 冻结清单 | 实际待登记范围 | plan_hash |
| --- | --- | --- |
| [两日样本](../../reports/moneyflow_p4_ind_ths_event_registration_sample_plan_20261010.json) | 2026-09-29、09-30；每日期90行业行；2键、4物化、4检查，总10项/8事件 | 72cab9be9af8b53cf47463acce087598dfe31c402161bf9c792149d2bb4a7e3b |
| [全量](../../reports/moneyflow_p4_ind_ths_event_registration_full_plan_20261010.json) | 原494来源日；494键、988物化、最近20日40检查，总1522项/1028事件 | 7dbc2c4f08774552f6f0fafa8f423338980d53fb262a300ce09506e4a1cbdc1c |

只读差集与上表一致，当前completed=0。样本生成0.370秒、预检0.377秒/7次native读取；全量生成0.307秒、预检0.409秒/15次读取，均含本表两job active查询。两份文件分别13760/270910B；整个生成/预检及大盘清单一致性验证2.582秒。正式APPLY仍三次核对完整proof，并独立审计最近日期，141次读取是隔离全规模执行值，正式必须继续遵守256次/600秒/批120秒门禁，不能从只读或SQLite速度承诺PG速度。

**以下正式写入尚未执行。** 下一步先按两日清单批准样本，在执行前只读确认三个本表sensor均STOPPED、两job无active run、无其他人工moneyflow writer；运行使用当前已验收源码及独占writer。确认正式加载代码身份与本轮源hash的范围，不能用“definitions已加载”替代源版本核对。完成样本后读回四条原生check的partition/target、两日两层readiness与物理证明，再独立批准全量。全量复用样本，剩余492键/984物化/36检查，总1512项/1020事件。本清单不含reload、pool配置、sensor启用、job执行或其他五表。

在lake_console/orchestrator目录，先用同一清单做默认只读预检：

```bash
.venv/bin/python3 -B - <<'PY'
import json
from pathlib import Path
from orchestrator.defs.bootstrap.daily_basic_event_instance import daily_basic_event_instance
from orchestrator.defs.bootstrap.moneyflow_ind_ths_events import report_industry_moneyflow_ths_history_events

plan = json.loads(Path('../reports/moneyflow_p4_ind_ths_event_registration_sample_plan_20261010.json').read_text())
assert plan['plan_hash'] == '72cab9be9af8b53cf47463acce087598dfe31c402161bf9c792149d2bb4a7e3b'
with daily_basic_event_instance() as instance:
    result = report_industry_moneyflow_ths_history_events(instance=instance, plan=plan)
print(json.dumps(result, ensure_ascii=False))
PY
```

**只有取得对应两日清单批准并通过上述维护预检后**，执行以下命令：

```bash
.venv/bin/python3 -B - <<'PY'
import json
from pathlib import Path
from orchestrator.defs.bootstrap.daily_basic_event_instance import daily_basic_event_instance
from orchestrator.defs.bootstrap.moneyflow_ind_ths_events import report_industry_moneyflow_ths_history_events

plan = json.loads(Path('../reports/moneyflow_p4_ind_ths_event_registration_sample_plan_20261010.json').read_text())
assert plan['plan_hash'] == '72cab9be9af8b53cf47463acce087598dfe31c402161bf9c792149d2bb4a7e3b'
with daily_basic_event_instance(writable=True) as instance:
    result = report_industry_moneyflow_ths_history_events(
        instance=instance, plan=plan, apply=True,
        progress=lambda item: print(json.dumps(item, ensure_ascii=False), flush=True),
    )
print(json.dumps(result, ensure_ascii=False))
PY
```

全量独立批准后，命令仅将清单文件换为moneyflow_p4_ind_ths_event_registration_full_plan_20261010.json，并将assert hash换为7dbc2c4f08774552f6f0fafa8f423338980d53fb262a300ce09506e4a1cbdc1c；同样先默认只读预检，再APPLY及后验。默认只读差集应归零；样本两日四项readiness及全量最近20日40项readiness应全绿，全部988文件和54原控制hash不变。旧日期只登记物化，不伪造check或补源缺口。

取消可用KeyboardInterrupt，已提交原生事件保留；用原冻结清单续跑。checkpoint位于`/Volumes/datasource/data_lake_staging/moneyflow/history-full-20261009/events/<plan_hash>/checkpoint.json`，它只记录进度，不能编辑后作为完成依据。触发预算、active run、锁、实例、hash或既有行数冲突时停止并报告，不改源证明或放宽门禁。本开发切片完成，P4保持开放，P5未进入。

## 37. P4 行业历史事件两日正式样本通过（2026-10-11）

管理员要求“提交修改吧。然后推进下一步，执行吧”，对应上轮明确提出的§36.4两日正式样本。执行器、隔离验收和精确清单已在当前dev-interface提交为6039fd37，未推送。本轮只执行moneyflow_ind_ths的2026-09-29、09-30，plan hash仍为72cab9be9af8b53cf47463acce087598dfe31c402161bf9c792149d2bb4a7e3b，不扩展为全量登记、启用sensor或执行job。

### 37.1 实际范围、维护状态和原生读回

上海2026-10-11 15:04～15:05，先纯只读预检，再通过原daily_basic_event_instance(writable=True)及行业固定适配器完成登记，目标DAGSTER_HOME为`/Users/congming/.goldenshare/dagster_home`，数据库为既有本机goldenshare_dagster PG，自动建表关闭。正式命令在lake_console/orchestrator目录使用既有.venv：

```bash
# 只读预检；无正式写入。
.venv/bin/python3 -B /private/tmp/moneyflow-p4-ind-ths-formal-sample-20261011.py
# 已获准的精确两日APPLY及默认只读后验；不选择全量。
.venv/bin/python3 -B /private/tmp/moneyflow-p4-ind-ths-formal-sample-20261011.py --apply
```

该临时审计驱动只复用§36.4现行入口，增加同库只读sensor维护检查、原生身份/数量读回、readiness与全量剩余差集，不新增仓库CLI或Definitions入口。脚本/日志hash和具体结果归档[正式样本证据](../../reports/moneyflow_p4_ind_ths_event_registration_formal_sample_evidence_20261011.json)。恢复仍用原两日清单及同一执行器，不编辑checkpoint、不删除原生事件、不重新生成历史文件。

| 检查与实际操作 | 结果 |
| --- | --- |
| 写前维护核验 | 本表两job无active run；原生查询扫描106个sensor状态，三个行业sensor没有持久化启用记录；当前进程实际导入的三个定义默认STOPPED；写前再次读取，写后结果相同，状态变更0 |
| 执行源码身份 | 新Python进程直接导入当前提交的适配器/共享执行器，11个已验收Python文件hash不变，实际加载的项目源码逐项匹配6039fd37；不依赖code location执行job，未reload；不宣称驻留服务所有源码hash已核对 |
| 正式新增 | 专属cn_a_moneyflow_ind_ths_trade_days增加2键，Raw/Silver各2条物化及2条blocking检查；总10工作项/8原生事件 |
| 行数与检查归属 | 两日每层均90行、source_row_count=90、checked_row_count=90；四条check均SUCCEEDED/passed/blocking，partition及target storage_id/run_id/timestamp与本层实际物化全部一致 |
| 原生身份 | 物化storage id为7441784～7441787，仅诊断记录，不进入计划身份；Silver同时绑定同日Raw hash |
| 后验 | 默认只读样本缺分区/物化/检查均0；两日两层readiness四项均ready；checkpoint为complete、10/10、100%，完成量单调 |
| 执行成本 | APPLY 1.538秒、53次helper metadata读取、60条进度记录；维护状态及外部前后验另计，53不是底层SQL总数。未触发或放宽600秒/批120秒/256读取门禁 |
| 物理证明 | 前后完整proof重构校验原494日/44460行/988文件8004292B和54控制hash，最近20来源日两层40文件SQL对账；额外控制hash复核一致，Parquet改写0 |

正式写入仅上述分区、runless物化/check及staging内冻结plan/checkpoint/互斥锁。没有Prod/Tushare请求、job执行、sensor evaluation或启停、pool配置、reload、Parquet写入、全量APPLY或其他五表接入。原31份资金流报告/清单逐字匹配6039fd37；本轮代码、源字段/参数、API/CLI、配置、路径及依赖矩阵均未改。

### 37.2 后续全量范围和边界

正式只读已再次验证原494日全量清单，hash仍为7dbc2c4f08774552f6f0fafa8f423338980d53fb262a300ce09506e4a1cbdc1c，现已完成10/1522项。全量将复用本次四条物化身份，实际剩余1512工作项：492分区键、984物化、36检查，共1020原生事件。其纯只读预检15次native读取、约0.419秒；该数字与两日APPLY成本均不能代替正式全量预算验收。

下一步按§36.4独立批准原全量清单，然后在同一维护/源码/独占writer条件下执行与读回；仍保持600秒、批120秒、256次读取、每批100日期等硬门禁，触限保留已提交事实并停止。全量后验要求494键、988物化和最近20来源日40检查差集0，物理证明不变，近期readiness按有界批次核验。更早日期只保留物理证明/物化，不伪造绿check，不补源缺口。

本轮两日正式样本阶段完成，全量行业登记未执行，P4仍开放、P5未进入。全量批准不自动覆盖pool容量1、sensor启用、代码reload或真实日更；这些仍按各自精确清单推进。

## 38. P4 行业全量历史事件正式登记完成（2026-10-11）

管理员回复“提交吧。然后继续推进”，对应§37.2明确的原494日全量清单。样本收尾的两份文档和报告已在当前dev-interface提交5e705f45，未推送；行业执行器及11个已验收Python文件与6039fd37一致。本轮执行原清单hash 7dbc2c4f08774552f6f0fafa8f423338980d53fb262a300ce09506e4a1cbdc1c，不重新生成或改变范围，源缺口保持原样。

### 38.1 执行及读回

工作目录lake_console/orchestrator，目标为`/Users/congming/.goldenshare/dagster_home`对应的既有本机goldenshare_dagster PG。先默认只读预检，再获准APPLY；自动建表关闭，三个sensor无持久化启用记录且当前定义默认STOPPED，两job无active run，使用原moneyflow writer互斥。

```bash
.venv/bin/python3 -B /private/tmp/moneyflow-p4-ind-ths-formal-full-20261011.py
.venv/bin/python3 -B /private/tmp/moneyflow-p4-ind-ths-formal-full-20261011.py --apply
```

临时驱动仅调用§36.4同一行业适配器，按冻结清单做有界原生读取、维护检查、最近20日readiness和样本身份读回，不新增正式CLI或运行入口。取消或失败保留已提交事实，续跑使用原清单；不能编辑checkpoint跳过原生验证，不删除/回滚事件或重写文件。

| 验收项 | 上海2026-10-11 15:19正式结果 |
| --- | --- |
| 本次新增 | 492分区键、984物化和36条blocking检查，共1512工作项/1020事件 |
| 最终原生事实 | 全494分区、988物化和最近20个实际来源日40检查齐；默认只读差集0/0/0，checkpoint complete、1522/1522、100% |
| 行数与身份 | 逐日物化row_count/source_row_count等于清单原date_counts；40检查checked_row_count正确，均SUCCEEDED/passed/blocking，partition和target三字段与本层物化完全一致；Silver绑定同日Raw hash |
| 样本复用 | 09-29、09-30的四条物化storage id 7441784～7441787保持不变，没有重复登记样本 |
| 近期readiness | 每批10日读取，两批共40项Raw/Silver全部ready；旧日期只有物化与物理证明，不伪造检查 |
| 性能及恢复 | APPLY 17.301秒，141次helper metadata读取，1164条进度记录，完成量单调；每日期批≤100，原600秒/批120秒/256读取门禁未触发或放宽。维护与外部前后验、写API内部SQL另计 |
| 物理及控制证明 | 原494日/44460行、988文件8004292B和54控制hash前后匹配；SQL深检仅最近20来源日两层40文件/20组标准化对账；Parquet改写0 |

实际执行进程加载的项目源码hash与5e705f45匹配，执行器由新进程直接调用，不依赖code location运行job；原32份资金流报告和清单保持原字节。正式写入仅上述分区、runless事件及staging中的冻结plan/checkpoint/互斥锁，没有Prod/Tushare请求、job执行、sensor evaluation或启停、pool修改、reload、Parquet写入或其他五表接入。源码、源参数/字段、配置、API/CLI和主体依赖矩阵没有变更。完整原生身份、日志/hash、对账及后续只读准入见[全量正式证据](../../reports/moneyflow_p4_ind_ths_event_registration_formal_full_evidence_20261011.json)。

### 38.2 本表历史登记关闭，后续条件仍明确

| 后续条件 | 上海15:20只读结果 | 后续边界 |
| --- | --- | --- |
| 行业历史事件 | 全量原生差集0，最近40项readiness通过 | 本表历史登记关闭，不重放写入 |
| 正式服务definitions | orchestrator / __repository__为LOADED，但返回的job/sensor清单未包含行业两个job和三个sensor | 代码已实现且隔离defs验收通过；日更前需独立批准加载当前代码并核对身份。本轮未reload，不能把历史事件完成当成日更可启动 |
| 请求执行池 | moneyflow_tushare_writer无持久化limit、slot=0、pending=0；三个有界表读取，没有初始化coordinator或自动配置 | 按既有合同在日更准入阶段配置容量1并读回，本轮不修改 |
| 接续边界 | cutoff=2026-09-30，sensor start=2026-10-01；正式SSE日历最近10日窗口仅10-08、10-09，两日行业partition/Raw/Silver均缺 | 这是待接续日期，不是源可用性证明；真实请求和日更验收仍在后续获批阶段 |
| 其他五表 | 尚待原P4独立资产/check/job/sensor及历史事件接入 | 下一开发切片沿原实施卡接入moneyflow_cnt_ths，不合并数据集或提前启用七表 |

日历审计仅1次有界SQL及1次专属分区查询；workspace只读GraphQL与池三个有界查询均0写入，无sensor dry-run、cursor保存或job提交。行业历史登记阶段关闭，整个P4保持开放，P5未进入；代码加载、pool、sensor和真实日更分别按后续精确清单准入。当前行业历史事实已完整登记，正式服务尚未加载其job/sensor这一差距已明确记录。

## 39. P4 同花顺概念资产接入（2026-10-11，编码前对账）

管理员要求“提交修改吧，然后继续推进moneyflow_cnt_ths”。行业全量登记收尾已提交70ee1cc9。本轮按§6概念7A实施卡，只接入独立Raw/Silver、专属分区、两个blocking checks、两个独立job和catalog；sensor、历史登记、正式资源执行属于后续切片。沿用P0/P1真实来源证据和P3既有495日/192009行/990文件，不重建历史或补源缺口。

### 39.1 硬口径与实际代码落点

| 硬口径 | 代码与消费者 | 正反验收 |
| --- | --- | --- |
| 一个源对应独立数据集 | assets/checks/jobs各moneyflow_cnt_ths.py，专属cn_a_moneyflow_cnt_ths_trade_days，catalog/name_mapping | §6确定的两asset/check/job名称；job仅选本层及本层check，Silver只依赖本Raw，不选行业、大盘、日历、股票池 |
| 概念12字段与精度保真 | 既有daily_schema/fields、Raw candidate和SQL checks；industry_index为DECIMAL(24,4) | 已归档09-30真实387行fixture，经原采集接口替身进入partitioned job；NULL/负值/高精度原值不重算、补0或成员裁剪；坏字段/日期/重复/空/两轮不同拒绝 |
| 同日完整两轮来源证明 | 行业日更helper迁到io/moneyflow_daily_update.py，Raw/Silver函数要求显式dataset；本轮仅允许ind_ths、cnt_ths | receipt必须匹配dataset/date/count/scope/request/gap，Raw及verification hash/SQL集合一致；跨表receipt、篡改verification不能发布 |
| Silver必须消费同日已绿Raw | 现行asset_readiness_status、最新mat identity及实际Raw hash；候选标准化只转换日期 | 缺/错日check、最新Raw已变、更改文件阻断；Silver不请求Tushare |
| 原子提升协议只有一份 | 继续使用moneyflow_update_publication，逐文件intent/replace/complete与namespace互斥 | 取消、replace后退出和幂等续跑；坏旧文件、symlink、空间/设备、外部变更反例；不复制协议或备份 |
| check真实分区和物化归属 | checks显式partitions_def与blocking，复用audit_daily_moneyflow_file/standardization | 原生job/check存储与target storage_id/run_id/timestamp同日；错日与字段差异产生FAILED检查 |
| 定义契约与运行事实分开 | definition使用既有schema/source/path/中文名称；runtime只记录实际计数/hash/observed columns | catalog治理对账；不把registry改成factory，不新增Gold、Prod合同、API或配置 |

CodeGraph search/explore定位行业asset→update及相关sensor，impact update_industry_moneyflow_ths_raw覆盖行业入口；索引未完整识别测试monkeypatch，直接源码补核全部引用。行业asset与definition测试、受保护runner源文件白名单同步迁移到共用日更helper，删除旧helper，不留别名或兼容副本。大盘更新helper不变；行业job/asset/check/sensor名称及checkpoint口径不变。Web/API、前端和Prod DatasetDefinition没有本资产消费者，主体依赖矩阵不变。

### 39.2 性能、配置及验收边界

| 项目 | 既有证据与执行上界 | 拒绝与验收 |
| --- | --- | --- |
| 对象/日期/枚举 | 每次1日、trade_date+ts_code，无概念成员展开；09-30真实样本387行 | 非目标日期、空、重键拒绝，单轮最多20000行 |
| 请求/分页 | 原collector显式12字段、trade_date/limit2000/offset0起；样本两轮共2请求，单轮最多11页含结束页，两轮22页，重试共享64次/300秒 | 原有限重试、30秒请求预留与60秒稳定间隔；不改源参数；配额已确认够用，超预算停止 |
| 文件/SQL/内存 | Raw/verification各1日，Silver候选1日，两层正式各1文件；既有样本24197/24173B | 共用SQL完整字段集合对账；DuckDB512MB/1线程/0spill、RSS768MiB；不Python计算资金或跨历史扫文件 |
| 发布与事务 | 每次一层一文件，共用moneyflow writer互斥、同文件系统replace、checkpoint读回 | 两层不声称整体事务；取消或退出保留已提交文件和现场，按原operation/date实际hash续跑 |
| 空间与耗时 | 沿用挂载/同设备/首次空闲64GiB；正常预期60秒等待加两请求及本机IO，隔离本机耗时需实测 | 源300秒/RSS/空间拒绝线不放宽；虚拟时钟不代表真实网络SLA |
| 正式范围 | 本轮正式Lake/PG/Prod/Tushare写入或请求、job/sensor/pool/reload/事件/分区操作均不执行 | 使用临时Lake/staging/SQLite及替身；495日历史保持原证明，后续另做历史只读预演 |

无新增env、Settings、数据库、run config或可调预算；check名称为run_contracts/moneyflow.py的固定身份常量，消费者仅本表assets/checks/catalog及测试，definitions加载生效，运营可从metadata/check/catalog查看。源字段、类型、路径、pool和所有预算继续来自原合同。复用统一候选/发布并显式指定dataset，不让源返回行决定数据集身份。

验收先跑概念真实归档fixture的隔离job及上述反例，回归行业、大盘和两表候选；再用原受保护runner执行catalog与static gates，隔离dg check defs，执行改动文件Ruff、src/tests致命检查、文档完整性和CodeGraph sync/status。不使用正式凭据或实例、不安装依赖。依据为§6/§10/§34、接入模板7A及性能规范；官方assets/partitions/checks文档与本地dg check参考已核对。

### 39.3 本轮代码与隔离结果，完整验收尚未关闭

独立资产/check/job/catalog已按§39.1落地，行业日更实现已整体迁到moneyflow_daily_update.py，所有代码/测试消费者显式传dataset，旧helper删除。没有修改源参数、字段、金额、正式Lake路径或子系统边界。

| 验收项 | 实际结果与限制 |
| --- | --- |
| 概念及行业definitions定向测试 | 64项通过；概念独立身份、字段保真、源失败、跨表receipt、检查归属、取消与Raw/Silver replace后续跑覆盖。之后修正测试侧schema读取为单次DESCRIBE，并在下列回归中复跑387行验收通过 |
| 相关回归 | 概念/行业候选、大盘definitions、行业sensor及历史事件，加更新后的387行概念job，共211项通过；源替身/虚拟时钟/临时Lake和SQLite，未访问正式资源 |
| 已归档来源样本 | 09-30全387行，源每轮/Raw/Silver为387/387/387，reject0；12字段逐值匹配fixture，industry_index为DECIMAL(24,4)，日期标准化正确；885955.TI的概念名、128家公司、净额19保留 |
| 原生检查 | 两层均SUCCEEDED/passed，同09-30分区，target storage_id/run_id/timestamp绑定对应物化；Silver只读同日已绿Raw，源请求合计两次，显式12字段及trade_date=20260930/limit2000/offset0 |
| 隔离规模与耗时 | Raw24534B、Silver24510B，均低于既有64KiB小文件门禁；两job总532.680ms，60秒稳定间隔由虚拟时钟推进，不能作为真实网络或正式SLA |
| Ruff | 所有本轮修改Python文件默认检查和src/tests的E9,F63,F7,F82通过 |
| 受保护catalog治理 | 第一批通过；第二批在本轮范围外stock_weekly_checks导入新增stock_weekly_file_checks时阻断，报ModuleNotFoundError。该新增周线文件未进入当前受保护源清单，不能计作全库通过 |
| 受保护static gates | 第一批读取本轮范围外新增prod_db/stock_weekly_adj_delivery.py被capability拒绝，PermissionError；未放宽门禁或补录周线清单 |
| 完整dg check defs | 隔离/private/tmp DAGSTER_HOME、无正式凭据、UV离线/no-sync执行，因本轮范围外stock_weekly_adj_run.py导入psutil而失败；项目现有环境未安装该套件，没有自行安装或修改周线实现 |

当前dev-interface另有未提交股票周线开发，相关文件在本轮执行期间继续变化。依据根AGENTS硬约束29，停止跨模块验收与下一切片，不创建分支/worktree、不撤销或修补他人改动、不绕过受保护runner。待该开发解决新增模块清单与环境依赖，再原样重跑catalog/static gates/完整defs，全部通过后才能关闭概念资产切片。当前只能确认本表代码和定向隔离测试通过，不能宣称完整Definitions验收通过、正式服务已加载或日更可启动。

结果、实际job证据、来源及修改清单见[本轮证据](../../reports/moneyflow_p4_cnt_ths_evidence_20261011.json)。原历史报告/清单保留原字节；正式Lake/Prod/PG/分区/event/sensor/job/pool写入、真实源请求和reload均0。下一步先解除上述全库验收阻塞；概念sensor和495日历史只读预演后置，P4仍开放、P5未进入。

### 39.4 第1步完整门禁复验（2026-10-11 上海22:48），尚未关闭

管理员批准只先做下一计划第1步：重跑受保护catalog、static gates和完整隔离defs，依据实际结果回填，不进入sensor或历史登记。概念资产提交为b2793920；复验时HEAD为b49d9cdc，周线开发已提交。概念切片13个代码/测试文件逐个hash与原证据一致，原34份资金流报告和清单保留原字节，既有64项定向与211项回归结果仍对应这些源文件；本轮未重复声称重新运行这些测试。

| 验收项 | 本次实际结果 | 当前原因 |
| --- | --- | --- |
| 完整隔离dg check defs | 退出0，All definitions loaded successfully | 临时DAGSTER_HOME、telemetry关闭、无正式凭据，UV离线/no-sync/no-download；上轮psutil阻塞已消失 |
| 受保护catalog治理 | 启动器退出1，第一批8项在collection阶段阻断，完成0项；子进程退出4 | test_asset_governance_contracts导入assets/stock_weekly.py，第46行需要stock_weekly_adj_run；该文件存在且已提交，但不在runner的consumer源清单，受保护导入报ModuleNotFoundError |
| 受保护static gates | 启动器退出1，第一批第一个测试失败，后续批次未执行 | test_confirmed_input_has_only_declared_physical_readers逐文件读取defs；新增prod_db/stock_weekly_adj_delivery.py不在相同源清单，受保护读取报PermissionError |

两个受保护入口各自原生自检通过且完成7个隔离负例，正式资源哨兵hash前后不变；这些不是catalog或完整static suite通过。直接核对runner的CONSUMER_SOURCE_FILES及source_files_for_scope，确认失败属于周线新增模块与受保护测试能力清单未同步，不能解释为套件未安装、源码文件不存在或资金流业务断言失败。下一步需由周线开发收齐新增模块的真实导入闭包，并在原受保护入口审计、同步精确清单，再重跑两项完整门禁；不允许给整个源码目录开放读取权限或绕开runner。完整defs已通过，除非源码再变，无需因另外两项失败重复运行。

本次只更新方案和[第1步复验证据](../../reports/moneyflow_p4_cnt_ths_acceptance_evidence_20261011.json)，未修改资金流或周线Python代码、测试策略、依赖和配置，也没有正式资源操作。周线现已提交，当前阻塞不再是§39.3所述的未提交工作区冲突；本轮批准范围是原样复验，未包含周线受保护能力清单迁移。依§39.2完整门禁验收条件停止后续切片，概念资产完整验收尚未关闭，P4仍开放，P5未进入。§39.3及旧失败日志保留，当前状态以本节为准。

### 39.5 第1步受保护源清单校准（2026-10-11，执行前约束）

管理员要求“提交，然后继续推进”，先将§39.4复验记录提交1a980036，再解除这两项门禁阻塞。本轮目标只关闭概念资产/check/job/catalog切片完整验收；不进入sensor、历史预演或正式操作。修改范围为受保护runner的CONSUMER_SOURCE_FILES及本节验收记录；资金流和周线业务实现、源参数、正式路径、配置、套件不变。

CodeGraph explore定位周线闭合批接收链，impact(source_files_for_scope)定位policy_for和run_isolation_child；同名搜索混入其他域，实际Python AST补核导入闭包。周线b49d9cdc新增6个源码文件，传递闭包49个，缺失集合恰为这6个：defs/prod_db/stock_weekly_adj_delivery.py、defs/run_contracts/stock_weekly_adj_delivery.py、defs/stock_weekly_adj_delivery.py、defs/stock_weekly_adj_feed.py、defs/stock_weekly_adj_run.py、defs/stock_weekly_file_checks.py。顶层无正式资源执行；唯一带调用的赋值为DeliveryHeader字段名tuple。只把这6个现存普通文件加入consumer精确读取清单，不用目录subpath，不自动发现或开放其他路径。

| 硬口径与代码点 | 正反验收及预算 |
| --- | --- |
| CONSUMER_SOURCE_FILES恰新增上述6项，其他scope和policy生成函数不变 | AST对比原清单与新清单，传递闭包无遗漏、无额外路径；比较其他scope清单及函数源码hash |
| 使用原受保护runner，不修改测试断言、用例数、连接替身或隔离策略 | 完整catalog和static gates原入口执行；各批原生隔离自检及7个负例，拒绝资源哨兵不变，零正式连接 |
| 仅本地源码和临时隔离产物，无正式Lake/PG/Prod/Tushare | 正式日期/对象/请求/分页/文件写入均0；临时产物/private/tmp，现有每批60秒/100MiB与隔离DuckDB预算不放宽 |
| 完整门禁全部通过才关闭资产切片 | 源清单变化后重新隔离完整dg check defs；Ruff、文档、diff和原35份历史报告hash检查；任何失败如实保留，不计为全库通过 |

测试清单是测试能力声明，不是新运营配置，不改变正式Definitions或主体依赖矩阵。验证可能暴露此前collection失败掩盖的其他断言问题，若出现需核对当前合同，不能改断言凑通过。最终结果待实际执行后回填，P4开放、P5未进入。

### 39.6 第1步完整验收收尾（2026-10-11）

按§39.5只补6个精确源文件路径，AST对比确认无删除项、无新增重复项，其他顶层语法树完全不变，policy_for、其他scope、测试选择与预算均未修改。顶层导入只形成定义，不执行周线闭合批接收。原缺失模块原因已修复，没有改测试业务断言或扩大正式资源权限。

| 验收项 | 实际结果 |
| --- | --- |
| 受保护catalog治理 | 完整2批，12项测试及492个subtests全部通过，批次进程累计5320ms |
| 受保护static gates | 完整15批，113项全部通过，批次进程累计23799ms；未跳过或xfail |
| 隔离与资源 | 17批各自原生自检及7个负例通过；拒绝资源哨兵hash前后不变，connection_count合计0；仍使用原sandbox-exec和受控临时资源 |
| 完整definitions | 临时DAGSTER_HOME、关闭telemetry、无正式凭据及UV离线/no-sync/no-download，完整dg check defs通过；另做最终源码hash前后核验 |
| 代码与文档检查 | runner默认Ruff、src/tests致命检查、文档完整性、diff检查及新增报告链接检查通过；CodeGraph sync/status完成 |
| 原证据与业务范围 | 原35份资金流报告和清单原字节保留；原概念资产12个其他代码/测试文件hash不变，runner变化仅上述6路径；没有新来源实测或正式操作 |

其他周线任务在本轮期间修改io/stock_weekly_raw.py和stock_weekly_adj_delivery.py，这两项非本轮修改、不提交或回退。本轮逐批核对受保护suite记录的全部source hash与当前源码一致；传递导入闭包仍恰缺原6项，最终defs验证记录前后hash一致。复验不能证明这些周线业务改动的业务正确性，只证明本次共享门禁及完整Definitions在对应源码状态通过。

至此moneyflow_cnt_ths独立资产/check/job/catalog切片完整验收关闭。§39.3～39.4的失败记录与旧日志保留，最新结果见[第1步收尾证据](../../reports/moneyflow_p4_cnt_ths_asset_closeout_evidence_20261011.json)。本轮仅测试清单、两份原设计文档及新证据变化，主体边界和依赖矩阵不变；P4整体仍开放、P5未进入。下一独立切片为概念三个STOPPED sensor及495日历史有界只读预演；尚未实现或执行，不登记分区/event、不加载代码、不配置pool、不启用sensor、不跑正式job。

## 40. P4 同花顺概念 sensor 与历史只读预演（2026-10-11，执行前对账）

管理员要求“提交，继续推进后续开发”；§39收尾已提交96475a31。本轮只实现moneyflow_cnt_ths三sensor及只读历史预演。依据§6独立实施卡、§10/P4范围、§35已验收的行业共用能力和接入模板7A；历史沿用P3冻结495实际来源日/192009行/990文件，不补源缺口、不重导历史、不实现本表APPLY或冻结执行清单。正式Lake与既有Dagster PG只读审计遵守持续授权，禁止初始化实例、DDL和其他正式写入。

### 40.1 硬口径、消费者与配置审计

| 硬口径 | 代码落点与影响面 | 正反验收 |
| --- | --- | --- |
| 三个独立STOPPED sensor | sensors/moneyflow_cnt_ths_sensor.py；cn_a_moneyflow_cnt_ths_trade_day_sensor及本表Raw/Silver两job名加_sensor | 600秒间隔、quote_data及对应partition/raw/silver tags、专属分区；不依赖tushare资源、不提交其他表job |
| 上海22:00登记当日，历史起点2024-09-10 | register_moneyflow_trade_days固定概念合同；更新沿用2026-10-01之后最近10个SSE日 | 22点前不造当日键；历史可恢复；22点后当日优先加最多1个旧缺日；非交易日不造当日键；更新22点前不读event/文件 |
| 每tick最多1run且cursor不串表/层 | MoneyflowAutomationContract增加固定概念身份，复用moneyflow_update_selection与batch_moneyflow_readiness；新增概念readiness适配器 | current day优先、缺分区/active/坏check/hash/饱和阻断，有限6次持久化attempt与请求重放；行业或大盘cursor、Raw到Silver cursor均拒绝 |
| 绿check准确归属与实际hash | 两层实际storage_id/run_id/timestamp匹配；本表专属check名字、文件与上游hash | 单日原生job/check验收；错归属、坏/缺文件/symlink/超过64KiB、Raw更新后旧Silver阻断；Silver仅绿Raw新hash可重建 |
| 历史只读取冻结概念证明 | bootstrap/moneyflow_cnt_ths_event_preview.py固定绑定；共用proof/state/SQL验收；概念entry显式携带源每日row_count | 错cohort、未闭合/篡改控制、缺/改正式文件拒绝；原生差集只查询本表，不复用行业/大盘事件；重复预演文件和事件不变 |
| 三表历史revision各自固定 | event_revision改为三表显式映射，原大盘和行业值及所有现行入口保持不变，概念为concept_moneyflow_ths_history_events_v1 | 三值逐项断言；未知数据集或篡改身份拒绝；大盘/行业sensor、preview和event执行器回归 |
| 身份治理同步，不绕开门禁 | 静态sensor身份增加3项；受保护runner精确增加新sensor/readiness/preview源码路径 | 完整sensor-tags、catalog、static和隔离defs；不放宽目录权限、跳过测试或改预算 |

CodeGraph explore/impact审计MoneyflowAutomationContract及行业入口，实际源码补核全部合同消费者：sensor选择器、delivery_readiness、两表preview/proof、history_events的plan/APPLY和其原适配器、相关测试与受保护runner。共享验证允许增加固定概念合同，但本轮没有概念APPLY适配器或正式执行入口。共用proof只给ind_ths/cnt_ths提供每日row_count，大盘返回形状不变；不新增通用Definitions factory、协议副本或兼容链。

配置与身份继续来自run_contracts/moneyflow.py、moneyflow_automation.py、paths.py及既有resources。新增的是固定概念asset/check/job/partition/起点/中文标签和revision身份，不是运营可调配置；无env、Settings、DB、run config或预算新增，消费者如上，definitions加载生效，运营从sensor tags/cursor和预演报告可见。600秒、22点、10日、6次、100记录、20最近来源日、100日批次、120秒unit、512MB/1线程/0spill与768MiB RSS均保留。

### 40.2 性能与真实只读验收边界

| 范围 | 已知规模/预算 | 验收与拒绝策略 |
| --- | --- | --- |
| 分区注册 | 1个SSE日历文件、原helper最多3 SQL/2分区读，返回最多2键，分区总数最多20000 | 仅SensorResult；隔离验证当日优先、历史起点及22点/假日，不在正式实例evaluate_tick |
| Raw tick | 最近10日，日历1 SQL；最多7 native读取/每查询100记录，hash最多10文件/640KiB，最多1run | 源请求0；饱和/坏check/hash/超过64KiB停止，不读历史兜底 |
| Silver tick | 最近10日，日历1 SQL、2 active+1分区+4 readiness=7 native读取；最多20文件/1280KiB | 387行真实归档样本改为明确合成未来日期，实际20个job验证；目标<1秒，测试上界2秒，cursor目标2KiB/硬上界8KiB，tick不请求源 |
| 历史冻结预演 | 495实际来源日/192009行/26日期unit、990文件；实际字节和控制文件数正式只读读回 | 所有文件hash匹配冻结证明；SQL仅深检最近20来源日两层40文件/20组标准化对账；每unit120秒、RSS768MiB、DuckDB512MB/1线程/0spill；未知/变更证明拒绝 |
| 原生历史差集 | 1专属分区读+2×ceil(495/100)物化查询+2最近check查询，共13 native读取 | 不逐日readiness；最多预期495键+990物化+40checks=1525工作项/1030事件，必须读回实际差集，不预填 |
| 读写与事务 | 正式Prod/Tushare请求0；正式Lake/staging/PG写入0；既有PG read-only/10秒statement timeout/关闭autocreate | 报告只写/private/tmp或repo；不锁写、不保存cursor、不登记事件/分区、不改pool或reload，不以只读通过表示正式服务已加载 |

隔离测试使用临时Lake/staging/SQLite和fake源/时钟，保留真实归档387行全字段事实；注册/选择/重试/cursor与原生物化归属反例均须通过。真实只读验收仅运行固定概念preview入口及已有默认read-only instance适配器。官方[sensor文档](https://dagster.io/docs/guides/automate/sensors)及dagster-expert参考已核对默认STOPPED、最小间隔和run-key语义，实际SDK通过隔离原生记录验证。结果执行后回填；整个P4保持开放，P5未进入。

### 40.3 本切片验收通过，历史正式登记后置

三个独立sensor已实现且默认STOPPED：cn_a_moneyflow_cnt_ths_trade_day_sensor、raw_tushare_moneyflow_cnt_ths_update_job_sensor、silver_moneyflow_cnt_ths_update_job_sensor。注册器上海22:00后优先当天最多再补1个历史漏日；Raw/Silver更新继续使用最近10个实际SSE日与各自专属job/check/partition/cursor，tick不接触Tushare。概念history revision为独立固定值，原大盘/行业值与入口保留；没有新增可调配置或正式执行入口。

| 验收项 | 实际结果与限制 |
| --- | --- |
| 概念sensor/身份/重试/readiness | 30项通过；包括真实原生job/check、21点不读资源、22点/假日/历史起点、六次持久化attempt、重复run-key及跨表/跨层cursor、篡改固定合同拒绝 |
| 概念历史preview | 修正测试误用行业check常量后15项全部通过；坏文件/控制/cohort/symlink、失败或旧check目标阻断，行业/大盘事件不复用，源每日row_count保真。首次3项失败日志保留，修正的是测试归属，未改业务断言或放宽proof/state |
| 大盘、行业及通用合同回归 | 两表sensor、preview、历史plan/APPLY及sensor-tags共147项通过，135.82秒；临时文件/SQLite、fake源/时钟；没有正式运行 |
| 10日概念热路径 | 用真实归档387行字段、明确合成未来日期及20个实际隔离job；Silver tick 22.914ms，日历1 SQL、native读取7次（2 active/1 partition/2 mat/2 check）、20文件490440B、cursor595B，tick源请求0；不是新源端请求或正式SLA |
| 正式冻结历史纯只读 | 495实际来源日、192009行、26日期unit，990文件24402584B全部匹配；54控制前后不变；最近20来源日两层40文件/20组标准化SQL对账通过 |
| 正式原生差集与成本 | 待登记495专属分区，Raw/Silver各495物化和20最近check；可复用事件0，合计1525工作项/1030事件。13次native读取（1 partition/10 mat/2 check），0.8409秒，formal_writes=0 |
| 完整治理与源码 | 受保护catalog12项及492 subtests、static113项/15批均通过；17批原生自检/各7负例及拒绝哨兵不变；完整隔离defs通过且前后源码hash一致；9个本轮Python文件Ruff、src/tests致命检查、文档/diff/链接、CodeGraph sync/status通过 |

CodeGraph explore/impact及直接源码完成共享合同全部消费者审计；变更限3个固定概念适配器、共享automation合同/proof entry、2个新测试、静态身份/受保护源清单及两份原设计文档。大盘/行业preview形状及历史revision不变，主体依赖矩阵、Prod DatasetDefinition、API/CLI、源参数和字段不变。受保护suite记录的所有source hash与当前一致；其他周线工作原样保留。原36份资金流报告和清单保留原字节，详情见[概念自动化证据](../../reports/moneyflow_p4_cnt_ths_automation_evidence_20261011.json)。

正式动作只有既有PG和Lake/staging的只读预演，没有Prod/Tushare请求、Parquet或正式staging写入、动态分区/event/job/sensor/pool变更、依赖安装或reload。不能把源码及隔离defs通过当成正式服务已加载或sensor可启用。本切片关闭，P4仍开放、P5未进入；下一独立开发切片为概念可恢复历史事件执行器及两日/495日冻结清单，正式样本及全量APPLY各按精确清单批准。


## 41. P4 同花顺概念历史登记执行器与冻结清单（2026-10-11，执行前）

管理员要求提交并推进概念历史登记执行器、两日样本和全量清单；上一切片已提交76d61613。本轮批准开发、隔离验收和正式只读计划生成，未包含正式APPLY。沿用§36已验收的共享协议，为概念增加固定event-plan和events适配器；原市场、行业入口和清单保持原语义。

### 41.1 硬口径、消费者与验收映射

| 约束 | 实现与消费者 | 本轮验收 |
| --- | --- | --- |
| 单独概念数据集，仅冻结P3实际来源日期，不补源缺口；截止2026-09-30 | moneyflow_cnt_ths_event_plan固定CONCEPT_THS合同→共享moneyflow_event_plan→proof | 伪造/重复日期拒绝；跨市场、行业、概念清单拒绝；两日和全495日精确清单 |
| 原生分区、物化和check为续跑事实，checkpoint只作进度；默认apply=False | moneyflow_cnt_ths_events→moneyflow_history_events；同实例身份与plan_hash绑定 | 默认0写入、取消、真实子进程退出后续跑、checkpoint失败不丢已提交事件、幂等重放 |
| 概念每一天行数以冻结Prod证明为准，不固定387；12字段，Silver只标准化 | 共享执行器已有_row_count；扩展两处行业专属行数守卫到概念；metadata/check/readiness消费者 | 两日386/387隔离行数；重算hash伪造行数拒绝、旧事件错误行数拒绝、SQL计数不符不发布绿check |
| Raw/Silver全部历史物化，只有最近20个实际来源日补blocking checks | 共享分阶段执行器、原生storage_id/run_id/timestamp精确绑定 | 495日容量：495分区+990物化+40检查；旧日不能伪造check成功 |
| 冻结证明先核验全990文件和54控制，APPLY前后再次核验；冲突/活跃run停止 | proof/validate/native state/既有writer lock | 文件、控制、计划、实例、锁、活跃run、预算和取消反例；正式只读不创建events目录 |

CodeGraph explore/impact已用于共享入口审计；分词混入同名report/plan，impact未连通两个固定适配器，因此直接核验共享plan、writer、proof、市场/行业适配器、readiness、原生存储及测试。全部现行消费者是orchestrator内的固定历史适配器和隔离测试，不涉及Prod DatasetDefinition、request builder、API、前端或主体依赖矩阵。

### 41.2 配置、成本及执行边界

不新增配置或CLI。固定概念身份取已提交CONCEPT_THS_MONEYFLOW_AUTOMATION，budget仍取run_contracts/moneyflow.py：100日/批、4096工作项、600秒/次、120秒/unit、256 metadata reads；DuckDB512MB/1线程/no-spill、RSS768MiB、20近期来源日、每查询100条，来源请求0、Parquet写入0。既有预算只由plan、writer、proof消费，修改后需重新冻结计划；本轮不改变默认值、环境/Settings/数据库、pool或sensor配置。

两日样本选择2026-09-29与2026-09-30，预计2分区+4物化+4检查=10工作项/8事件；全量495日/192009概念记录，预计1525工作项/1030事件。全量native预演13次元数据读取，APPLY隔离容量预计141次读取、1050次控制原子保存；深SQL只20组。上述为执行前估算，须以本轮真实只读与隔离测量回填，不承诺正式PostgreSQL耗时。单事件独立提交、分区每100日一批，无全历史数据库事务；逐事件保存进度，源端行数与SQL不符/预算耗尽fail closed。checkpoint原子os.replace并fsync，退出后保留已提交事件，续跑同一清单、同一实例；不能改checkpoint跳过工作。

两份新计划只写仓库reports，本轮不写正式staging/events、Lake、Dagster原生分区或事件。正式样本APPLY和全量APPLY分别按精确清单批准，维护核验/reload/pool/sensor启用和P5另行推进。验收覆盖新concept suite、旧两表plan/APPLY回归、受保护catalog/static gates、完整隔离defs、Ruff、文档/diff/链接及旧报告hash保留。


### 41.3 执行器、恢复与容量验收完成

概念固定适配器为moneyflow_cnt_ths_event_plan.py与moneyflow_cnt_ths_events.py。前者绑定concept revision/identity/proof，后者默认只读；共享writer的既有事件行数与近期SQL计数守卫均覆盖行业、概念。Raw/Silver物化记录逐日来源行数、12字段、文件hash、cohort/cutoff，近期blocking检查绑定storage_id/run_id/timestamp。时间输入、执行单位、freshness分别沿§6卡片、P3实际来源日和近期检查，不把源缺口造成功。

| 验收 | 实际结果 |
| --- | --- |
| 概念恢复 | 46项通过，66.45秒；默认只读、逐事件取消、真实子进程退出、checkpoint缺失/伪造/保存失败、进度回调失败、续跑、幂等 |
| 行数与独立身份 | 两日386/387行物化/check读回正确；七种假计数、旧事件错计数、SQL错计数、市场/行业交叉清单拒绝；只写概念专属分区/资产 |
| 旧市场/行业 | 79项通过，114.07秒；正式旧四份冻结清单重新构造相等，文件字节和plan_hash不变 |
| 495日容量 | 归档387行fixture改为495个明确合成日期，共191565行；临时SQLite完成495分区+990物化+40检查=1525项；旧日不造check，重放不重复；来源与Parquet不改 |
| 成本 | 隔离APPLY7.8053秒，141次native读取，日期批≤100；RSS558841856B（约533MiB）；1049次控制原子保存合计0.5699秒、最慢10.752ms；不作为正式PG耗时承诺 |
| 完整门禁 | 首轮及第一次刷新catalog12项/492 subtests、static113项/15批、完整隔离dg check defs通过；17批各7负例、正式连接0、拒绝哨兵不变；5个Python文件Ruff和src/tests致命检查通过。随后其他源码再次变化，当前完整门禁待复验，不能关闭切片 |

首次concept suite45项通过，容量用例因§41.2多估一次保存失败。494和495日都是5个分区批，新增1日只增加2条物化保存；准确模型为1030事件+5分区批+11批读回+plan/初始/最终进度3次=1049。只改测试预期并重跑全部46项，未改产品行为或放宽门禁，旧日志保留。

首次完整门禁后，另一周线任务改了defs/prod_db/stock_weekly_adj_delivery.py，无新增导入，资金流代码/清单无变化。保留其修改，重跑catalog、static和完整defs全部通过；刷新时suite源hash和defs前后hash一致。随后周线继续改动defs/bootstrap/stock_weekly_history.py、defs/bootstrap/stock_weekly_history_cli.py及defs/prod_db/stock_weekly_adj_delivery.py，刷新证据已不能代表当前工作区。概念本轮5个Python源hash不变，46/79项及冻结清单仍有效，但完整门禁未关闭。按根AGENTS第29条不另建分支/worktree绕过，停止下一阶段，待周线源码稳定后重新做完整隔离验收；保留两轮成功日志和当前差异，不能反复追赶可变源码后预填通过。原37份资金流报告/清单原样保留，详见[执行器证据](../../reports/moneyflow_p4_cnt_ths_event_registration_evidence_20261011.json)。

计划对账：固定日期/身份/只读由adapter、plan校验及跨表/假日期反例证明；行数由proof、metadata、两个writer守卫及数量反例证明；20日check/100日批由容量证明；原生续跑由取消、实际退出、checkpoint失败/重放证明；冻结文件和预算由文件/控制/实例/活跃run/时间/读取上限反例及正式只读证明。§6卡片、§36和§41继续覆盖接入模板的来源、时间、执行、资源、性能和恢复。没有新增API/CLI、资源、配置、asset/check/job/sensor定义或主体依赖矩阵，P4仍开放、P5未进入。

### 41.4 精确清单与下一阶段边界

上海2026-10-11 23:51生成；既有goldenshare_dagster PG默认只读、禁止自动DDL，并禁止分区/event写入API。operation=history-full-20261009，cutoff=2026-09-30，cohort_hash=05dacb35cebe7deb9a581329621fc775dd86311e80b8a7810e9b47abb9b2a618。proof验证990文件24402584B、54控制及最近20来源日标准化对账。两份计划仅保存仓库reports，逐份读回并重构相等，正式staging/events库存前后相同，正式写入0。

| 清单 | 精确范围与当前缺口 | plan_hash |
| --- | --- | --- |
| [两日样本](../../reports/moneyflow_p4_cnt_ths_event_registration_sample_plan_20261011.json) | 2026-09-29、09-30，各387行，共774行；2分区+4物化+4检查=10项/8事件 | 728f979259727100dab6bf7598a491f64a7fd8254e3255ddfa85e93de6426d5b |
| [全量](../../reports/moneyflow_p4_cnt_ths_event_registration_full_plan_20261011.json) | 2024-09-10～2026-09-30的495个精确来源日，192009行，逐日379～395行；495分区+990物化+最近20日40检查=1525项/1030事件 | ff4a6fd4ab4dc4f98eb1ee479c9938a6d3076d0d95949455211f51b2c1329c77 |

样本文件13761B、生成0.4961秒、预检0.3922秒/7次native读取；全量271926B、生成0.2933秒、预检0.4489秒/15次读取，均含2次active查询。旧四份清单校验及新清单生成/预检/重构合计4.0325秒。样本完成后全量按原生事实差分，预计剩493分区+986物化+36检查=1515项/1022事件；保留完整全量清单，不改hash或范围。

下一步先待并行周线工作区稳定，完整复验当前catalog/static/defs；全部通过后才按两日精确清单准入正式样本，写前核验本表三个sensor的持久化状态、两job无active run、当前源码hash/同一实例、无其他人工writer和维护窗口；隔离defs不能替代正式维护核验。样本完成后读回四条check的partition/target、两日两层readiness与物理证明，再独立准入全量。正式PG成本、正式check/readiness和sensor实际加载状态尚未验收。不删除原生事件、不手改checkpoint、不重建Lake或引入备份，异常续跑同一plan_hash。

从lake_console/orchestrator目录做默认只读样本预检：

```bash
.venv/bin/python3 -B - <<'PY'
import json
from pathlib import Path
from orchestrator.defs.bootstrap.daily_basic_event_instance import daily_basic_event_instance
from orchestrator.defs.bootstrap.moneyflow_cnt_ths_events import report_concept_moneyflow_ths_history_events
plan = json.loads(Path('../reports/moneyflow_p4_cnt_ths_event_registration_sample_plan_20261011.json').read_text())
assert plan['plan_hash'] == '728f979259727100dab6bf7598a491f64a7fd8254e3255ddfa85e93de6426d5b'
with daily_basic_event_instance() as instance:
    print(report_concept_moneyflow_ths_history_events(instance=instance, plan=plan))
PY
```

仅获准该清单且维护核验通过后，才在同一入口显式用daily_basic_event_instance(writable=True)、apply=True及逐unit progress。此为后续约束，本轮未执行；不新增CLI、不包含reload、pool、sensor启用、日更job、P5或其他四表。


2026-10-12收尾附记：本轮两份文档的资金流报告链接、新计划canonical hash/文件hash、原37份报告保留与git diff --check均通过。全仓check_docs_integrity在其他任务未跟踪的docs/product/xxm-macd-structure-research-v1.md报3处dead-absolute-links（带行号路径），不属于本轮文档；不改该任务文件，也不把全仓门禁记为通过。当前概念执行器、测试和两份冻结清单已完成，本开发切片因共享周线源码变动及全仓文档门禁未关闭；稳定工作区后复验，不进入正式APPLY。


### 41.5 完整门禁复验与收尾范围（2026-10-12，修改前）

管理员要求提交上轮并检查阻塞、继续完整门禁和收尾。10文件已提交f872faaa，不动旧两份冻结计划或已归档证据。当前709个DG Python源码在约90秒观察内hash相等，3处研究文档链接阻塞已由其他任务修正，全仓文档初检通过；这只证明本次观察稳定，不能承诺之后不变。

受保护catalog完整初检通过，static第一批因读取新defs/bootstrap/stock_weekly_adj_bootstrap.py被sandbox拒绝而停止。CodeGraph explore/impact已预审，分词结果混入其他weekly符号，直接核验CLI/history到新bootstrap的真实导入，以及32文件传递导入闭包；只有该新模块不在CONSUMER_SOURCE_FILES。它在模块导入时定义函数/类，不创建reader或执行Prod/文件写入；这些操作只在显式调用路径。修改仅在stock_suspend_confirmed_test_runner.py的consumer固定源码元组增加该一个精确只读路径，policy模板、其他scope、网络/正式资源拒绝区、预算、测试断言不改，不允许目录级读取或安装。

随后复验完整catalog/static/isolated dg check defs。完整当前源码与受保护runner、suite前后hash必须一致；若别的任务继续改共享源码，不能把旧suite输出记作当前通过。资金流业务、测试源码和旧40份报告/计划必须hash不变；新样本和全量冻结计划只读重构/预演，正式分区/event/Lake/staging写入、reload/pool/sensor/job动作均0。来源字段/日期/配置和主体依赖矩阵不变。Ruff、致命检查、文档/diff/报告链接和CodeGraph同步作辅助门禁，不能替代完整native与defs验收。


### 41.6 完整当前门禁通过，概念历史登记开发切片关闭（2026-10-12）

§41.5初始catalog12项/492 subtests通过，static第一批的PermissionError已精确定位为新周线bootstrap源码读取清单遗漏。只给CONSUMER_SOURCE_FILES增加defs/bootstrap/stock_weekly_adj_bootstrap.py一条路径，其32文件导入闭包其余文件已在清单中；完整catalog重新12项/492 subtests通过，static完整113项/15批通过。17批各7个原生负例、拒绝哨兵不变、正式连接0；完整隔离dg check defs退出0，UV离线/no-sync/no-download、无正式凭据、telemetry关闭。runner完整Ruff、全src/tests致命检查、CodeGraph sync/status、文档/diff/报告链接通过。旧3处研究文档链接由其他任务修正，本轮没有改其文件。

工作区仍有其他任务的未提交文件，不声称干净。初始约90秒709个DG源码hash无变化；随后整个门禁前后1133份DG源码及顶层测试快照相等，受保护各批suite源码和defs前后hash均与当前工作区匹配。验收基于HEAD f872faaa与当时周线未提交源码的完整hash事实，不仅靠HEAD判断版本，不承诺后续共享工作区不会再变。当前没有脏文件阻塞，§41.3～4及10-12附记的旧阻塞解除，保留原失败/刷新记录。概念业务及测试源码未改，46项恢复、79项市场/行业回归和495日容量沿用已提交且hash一致的证据，本轮未重复跑这些无变化的业务测试。

两份原冻结计划在既有正式PG只读重构和预演通过，文件及plan_hash不变，正式events控制库存不变；样本2分区/4物化/4检查，7次native读取，1.0588秒；全量495分区/990物化/40检查，15次读取，0.4866秒。计时包括库存核对，不能外推正式APPLY。proof重新核验冻结文件/控制及最近20来源日完整标准化；两日/全量仍未登记，现有completed=0。原40份资金流报告和清单均逐字保留。当前原生事实和源码身份、具体批次及初始失败保留在[完整收尾证据](../../reports/moneyflow_p4_cnt_ths_event_registration_closeout_evidence_20261012.json)。

计划对账：§41.1～2日期/身份/来源行数/恢复/批次/check口径继续由已提交业务与46/79项证据证明；§41.5新增当前全门禁与精确源码只读能力由当前17批负例和完整defs证明；物理证明/计划不改由本轮正式只读预演、canonical hash及旧40份文件hash证明。没有业务边界/主体依赖矩阵、API/CLI、配置、源参数、正式Lake路径变更，唯一代码改动为受保护reader源码清单，不涉及周线业务。正式分区/event/Lake/staging写入、job/sensor、状态/cursor/pool/reload、来源请求和安装均0。

**概念历史登记执行器与冻结清单开发切片现已关闭。** 整个P4仍开放，P5未进入；正式样本和全量各后置精确清单批准。下一阶段具备先执行2026-09-29/30两日正式登记的技术条件，执行前仍核验三个sensor实际持久化状态、两job无active run、当前代码身份、独占writer及维护窗口。样本后读回4条check的partition/target和两日两层readiness/物理证明，再单独进入495日全量；预计复用样本后剩493分区/986物化/36检查=1515项/1022事件。未批准正式APPLY，本轮不推进这些动作，也不把“开发收尾”记成P4或P5完成。


## 42. moneyflow_cnt_ths两日正式登记样本（2026-10-12）

### 42.1 执行前范围、授权与门禁

管理员在§41.6开发收尾后要求“提交吧，然后继续推进”，按上轮明确的下一阶段执行两日正式登记；收尾4文件已提交9ecce77e。本次只执行已冻结sample_plan_20261011.json，plan_hash=728f979259727100dab6bf7598a491f64a7fd8254e3255ddfa85e93de6426d5b，日期2026-09-29/30，每日387行。范围为2个cn_a_moneyflow_cnt_ths_trade_days动态分区、Raw/Silver各2条materialization、各2条blocking check，共10项/8事件。495日全量APPLY、sensor启用/evaluation、job、reload、pool、来源请求及Parquet改写不在本次范围。

当前CodeGraph explore已追到固定concept adapter、共享登记引擎、readiness及正式instance adapter；没有新增产品代码、配置、资产契约或主体依赖。当前工作区另有4个周线源码变化，与旧完整门禁快照不同；不把旧全门禁记作当前全仓通过。实际样本进程加载的资金流及依赖源码逐文件核对旧验收hash及9ecce77e提交，执行前后再次核验；不改其他任务文件。

只读预检实际completed=0、缺2键/4物化/4检查，7次helper native读、0.8165秒。当前3个sensor定义默认STOPPED，实际原生状态须未启用；两job须无active run。既有PG adapter默认read-only、自动DDL关闭、单SQL 10秒；APPLY显式writable=True，writer独占并再次校验计划、来源控制、全部物理hash与active run。sensor写前/写后只读核对，不更改状态。API依据继续采用[Dagster asset checks文档](https://docs.dagster.io/guides/test/asset-checks)与现有已验收runless实现，当前不改平台API。

| 成本或门禁 | 本次口径 |
| --- | --- |
| 来源与文件 | Prod/Tushare请求0；复核P3冻结495日192009行、990文件24402584字节及54控制hash；最近20来源日40层文件SQL与20次标准化比较 |
| 业务写入 | 2分区/4物化/4检查，逐独立事件提交，不使用全历史长事务；Parquet写入0 |
| staging | 仅现有moneyflow/history-full-20261009/events/样本plan_hash的冻结plan、原子checkpoint及writer锁；无备份/Kopia |
| 单批与上限 | 100日/批、4096项、600秒总预算、120秒单unit、256次helper native读、DuckDB 512MB单线程不spill、RSS 768MiB |
| 耗时与磁盘 | 正式样本实测后记录，不把只读耗时外推APPLY或全量；执行前staging空闲必须大于32MiB |
| 拒绝条件 | 源码/身份/hash漂移、sensor启用、active job、writer冲突、预算超限或检查失败立即停止；不删事件、不编辑checkpoint，按相同清单和native事实续跑 |
| 验收 | 精确读回4条check的partition及storage_id/run_id/timestamp target、774行来源/物化/checked计数、两日两层readiness；相同样本幂等重放0新键/事件；原全量清单剩493键/986物化/36检查 |

执行目录/命令：/Users/congming/github/goldenshare/lake_console/orchestrator，使用现有.venv，不同步或安装依赖。临时driver只负责固定清单调用和证据读回，不进入正式Definitions；本轮责任人为当前任务，归档后不再作为新的生产入口维护。默认命令只读，正式命令增加--apply。INSTANCE_HOME固定/Users/congming/.goldenshare/dagster_home，连接现有本机goldenshare_dagster；不启动完整instance或正式job。

```bash
.venv/bin/python3 -B /private/tmp/moneyflow-p4-cnt-ths-formal-sample-20261012.py
.venv/bin/python3 -B /private/tmp/moneyflow-p4-cnt-ths-formal-sample-20261012.py --apply
```

本节先记录获准范围与门禁，不预填执行成功。正式结果另见§42.2。


### 42.2 正式样本与幂等重放验收通过

正式预检扫描106条native sensor状态，三个概念sensor均无持久化启用记录，当前导入定义默认STOPPED；APPLY前、后及重放后状态相同。两个概念job的active-run guard在预检和执行各批均通过。52份资金流/正式adapter源码与前轮验收hash一致，实际加载83份项目源码前后均与9ecce77e及原验收hash相等。其他任务继续改周线文件，本次没有加载其bootstrap/候选/提升/CLI链；没有把先前1133源码全仓门禁称作当前完整通过，也没有修改它们。

新增2个动态分区、4条物化和4条blocking检查，10/10项完成。两日每层row_count/source_row_count/checked_row_count均387，合计每层774行；4条check均SUCCEEDED且passed/blocking，partition与日期相同，target.storage_id/run_id/timestamp逐条匹配对应物化。Raw与Silver两日4个readiness均ready。APPLY引擎实测1.4522秒、53次helper native读取、60次进度回调，完成量单调；读取计数不包含外部sensor/pre/postflight或native写内部SQL，不把样本耗时外推全量SLA。

相同冻结样本再以APPLY重放，完成仍10/10，新增分区0、事件0；之后事件ID/时间/行数与第一次读回一致，sensor状态未改变，原子checkpoint为complete/100%。样本及原495日计划文件/hash不变；重新构建物理证明核对全部990个文件和54个来源控制，最近20来源日标准化SQL通过，Parquet改写0。

原全量冻结清单保持plan_hash=ff4a6fd4ab4dc4f98eb1ee479c9938a6d3076d0d95949455211f51b2c1329c77，正式只读预演completed=10/1525；后续只需493键/986物化/36检查=1515项、1022新事件，复用样本4条物化和4条check，不重生成或删减全量清单。全量APPLY本轮未执行，须下一阶段单独批准；P4整体仍开放，P5未进入。

本轮执行完整结果见[两日正式样本证据](../../reports/moneyflow_p4_cnt_ths_event_registration_formal_sample_evidence_20261012.json)。旧41份报告与冻结清单按9ecce77e提交逐字保留。文档对账：§42.1精确范围和身份由固定adapter/原计划验证，维护状态由native读取与active guard，文件事实由冻结proof/标准化SQL，事件正确性由native精确target读回与batch readiness，幂等由同清单真实APPLY重放证明。来源/API/CLI/配置/主体依赖矩阵和正式Lake路径均不改，本次只增DG事件、样本staging checkpoint、两份文档及新报告；job/sensor/reload/pool/来源请求/安装均0。


## 43. moneyflow_cnt_ths冻结全量历史登记与收尾（2026-10-12）

### 43.1 执行前范围、授权与性能门禁

管理员明确要求“提交修改，然后批准按冻结全量清单执行，继续推进moneyflow_cnt_ths的全量历史登记和收尾”。§42两日样本的3文件已提交a9973d19。只执行原full_plan_20261011.json，文件SHA256=37860dae065606ccf28ca901cf512c2e4ad4887f2aaecb21b5226ef3640fa400，plan_hash=ff4a6fd4ab4dc4f98eb1ee479c9938a6d3076d0d95949455211f51b2c1329c77；不重生成或删改冻结清单。

目标是2024-09-10至2026-09-30的495个实际来源日，192009行/层，Raw/Silver共990文件、24402584字节，54个来源控制，cohort=05dacb35cebe7deb9a581329621fc775dd86311e80b8a7810e9b47abb9b2a618。全部历史登记495分区/990物化，只为清单最近20个来源日登记40条blocking check，共1525项；不能把更早日期“未补check”记成已ready，也不能补造来源历史缺口。

全量只读预检completed=10，缺493键/986物化/36检查，需写1515项/1022事件，15次helper native读、0.8326秒。样本4物化及4check需保留原ID、target与timestamp。三个sensor原生状态未启用、当前定义默认STOPPED，两个job active guard通过。52份资金流/adapter源码及实际加载83份项目源码仍与旧验收和a9973d19提交一致；CodeGraph explore已核对固定adapter到共享引擎和readiness的边界。其他任务周线脏文件与文档提交保留，不将旧全仓门禁称作当前通过。

初次driver在连接前因其他任务文档提交720ce5a9使HEAD变化而停止，正式读写0。校正临时driver的版本门禁：要求a9973d19是HEAD祖先，实际加载源码继续逐文件对照该提交和验收hash，执行前后再核验。允许无关文档提交不降低业务源码身份门禁；不存在产品代码、契约或配置变化。

| 项目 | 本次范围与上限 |
| --- | --- |
| 来源、文件与SQL | Prod/Tushare请求0；全部990文件/54控制hash；仅最近20来源日40层文件及20次Raw/Silver标准化深核，不做495日逐日readiness深扫 |
| DG写入 | 最多493分区/986物化/36检查；已完成样本复用；每独立事件提交，100日期/批，原清单与native事实驱动幂等续跑 |
| staging与Lake | 仅既有moneyflow/history-full-20261009/events/全量plan_hash的plan、原子checkpoint与writer锁；Parquet写入0、无Kopia/备份 |
| 执行上限 | 1525项低于4096项；总600秒、单unit120秒、helper native读256次；PG单SQL10秒，DuckDB512MB/1线程/no-spill，RSS768MiB |
| 预计成本 | 相同引擎行业494日实测17.3009秒/141读，仅作为约几十秒的规模参考；本概念全量以实际测量为准，不能由样本外推SLA；staging空闲须大于32MiB |
| 拒绝与恢复 | 身份/hash漂移、sensor启用、active job、writer冲突、文件/检查错误或预算耗尽即停止，不删除已提交事件、不改checkpoint；同清单读native事实继续，不能扩大范围或放宽预算 |
| 收尾 | 495键/990物化/最近20日40check精确集合与逐项target、日期行数正确；最近20日每10日一批readiness共40项；真实全量APPLY重放0新键/事件；全部物理/control/样本事实不变 |

执行目录/正式instance仍为§42.1的orchestrator及/Users/congming/.goldenshare/dagster_home、本机既有goldenshare_dagster。现有.venv与默认只读adapter，不安装、同步依赖或自动DDL。命令如下，APPLY仅调用当前固定concept入口，不经code-location job/sensor；进度逐项输出、取消/退出后按持久化native事实恢复。临时driver归档后不作为新正式入口维护。

```bash
.venv/bin/python3 -B /private/tmp/moneyflow-p4-cnt-ths-formal-full-20261012.py
.venv/bin/python3 -B /private/tmp/moneyflow-p4-cnt-ths-formal-full-20261012.py --apply
```

本轮不启用sensor、触发job、reload、改pool、请求源、改写Parquet或推进其他数据集；P4整体仍开放，P5未进入。成功结果另记§43.2，不预填完成。


### 43.2 全495日正式登记及收尾通过

本次补493个动态分区、986条物化和36条blocking check，共1515项/1022新事件，累计1525/1525项完成。最终cn_a_moneyflow_cnt_ths_trade_days与冻结495个来源日期集合一致，Raw/Silver累计990条物化，每日row_count和source_row_count均与冻结date_counts相同，合计每层192009行。最近20来源日40条检查均SUCCEEDED、passed且blocking，partition逐条匹配日期，target.storage_id/run_id/timestamp精确对应当前物化；每10日一批的两层readiness合计40/40 ready。更早475日不补check，本轮不声称它们已具备检查型ready。

APPLY实测18.4033秒、141次helper native读取、1166次进度回调，完成量单调，未触发或放宽预算。逐独立事件提交，原子checkpoint complete/1525/100%；相同冻结全量清单真实APPLY重放3.7094秒、141读，新增0分区/0事件，990物化及40检查身份、时间和计数均不变。两日样本4物化及4check的原ID/target/time复用，不删改或覆盖样本证据。

预检与执行前后83份实际加载项目源码均与a9973d19及旧验收hash一致，52份资金流/正式adapter源码hash一致；同工作区无关文档提交和周线修改保留。当前三个concept sensor无持久化启用记录，直接导入定义默认STOPPED，执行前、后及重放后native sensor库存一致；active-run guard各批通过。仅写授权全量native分区/event及既有staging plan/checkpoint/writer锁，正式Parquet未写；全990文件/24402584字节和54来源控制hash仍匹配冻结P3，最近20来源日标准化SQL语义复核通过。原两份计划文件/hash和此前42份报告/清单均逐字保留。

另作正式只读日更边界盘点：09:42上海时间当前workspace LOADED，两个concept update job已存在，但三个concept sensor尚未加载；不能用workspace LOADED推断当前源码全部已加载。moneyflow_tushare_writer无持久化limit、slot/pending均0，不改pool。现有日历在10月1日至今支持10月8、9、12三日，当前无概念分区及Raw/Silver文件；这只说明现有日期/文件边界，没有请求源或证明源站可取，10月12日当时也尚未到22:00，不记作日更失败。正式日更需后续独立批准加载当前代码、核对定义身份/既有pool方案，并完成真实Tushare验收和sensor启用，不能以历史登记代替P5验收。

本轮完整证据见[全量正式历史登记与收尾证据](../../reports/moneyflow_p4_cnt_ths_event_registration_formal_full_evidence_20261012.json)。计划对账：原计划不改由文件/hash与同cohort重构验证；全部日期/事件集合和行数由native读回对账；40条check正确性由精确target和最近20日标准化/readiness证明；可重复执行由真实全量重放0新增证明；文件事实由全部物理/control hash证明；停止自动触发由native状态及直接导入边界证明。原46项概念执行器与79项市场/行业回归沿用hash一致验收，未重复跑未变化产品测试；旧全仓门禁仅是当时源码快照，本轮不声称当前周线并行代码完整验收。文档/diff/链接与报告hash辅助检查不能替代上述正式结果。

**moneyflow_cnt_ths的P4全量历史登记切片关闭。** 已关闭的是历史物理文件与DG事件识别，sensor启用和真实日更未执行。资金流API/CLI/配置/契约、主体依赖矩阵及Lake路径不变；没有新增产品源码或Definitions，job/sensor evaluation、reload、pool修改、来源请求、安装均0。当前P4已有moneyflow_mkt_dc、moneyflow_ind_ths、moneyflow_cnt_ths三表历史登记关闭，其余四表P4仍待逐表开发和验收，P4整体开放、P5未进入。


## 44. moneyflow_ind_dc的P4独立资产/check/job/catalog切片（2026-10-12）

### 44.1 编码前范围及硬口径

管理员要求“提交修改，然后继续推进moneyflow_ind_dc的P4”；§43概念全量收尾的3文件已提交8335cf3c。本轮按§6东财板块7A和§10/P4，接入独立Raw/Silver、专属动态分区、两个blocking check、两个独立job及catalog/name_mapping；sensor/历史预演/登记另分切片，正式PG/Lake/Prod/Tushare请求或写入均0，reload/pool/sensor/job不执行。沿用P0/P1真实接口与1031行归档fixture、P3冻结739来源日/364012行/1478文件，不重导或补造历史。

CodeGraph explore核对concept assets→daily_update→原collector/candidate/check/publication；impact(_assert_daily_update_dataset)定位两个THS资产及Raw/Silver路径，直接核验该显式发布白名单和测试消费者。白名单只加入已获准moneyflow_ind_dc，其他未接入数据集继续拒绝；本轮不扩展MoneyflowAutomationContract或history事件协议。现有src.foundation/API/前端不消费这些DG新资产，主体依赖矩阵不改。遵守接入模板7A、asset schema contract与性能治理规范；核对本地0344源文档、Dagster官方assets/partitions/checks文档及已安装SDK，不凭接口名猜口径。

| 硬口径 | 实际代码点与正反验收 |
| --- | --- |
| 独立一源一数据集，不合并7源 | 新assets/checks/jobs/moneyflow_ind_dc.py，专属cn_a_moneyflow_ind_dc_trade_days，catalog/name_mapping；各job只选本层asset/check，Silver只依赖本Raw，拒绝跨表/跨日receipt |
| 三类完整、固定18字段，唯一键日期+类别+名称 | 复用daily_fields/key_fields/request_scopes和既有collector/candidate/check；明确行业/概念/地域每轮分别分页、每类非空，两轮稳定；NULL ts_code、同代码不同名称允许，重复三元键/缺类/串类/错日拒绝 |
| 源金额元、NULL/负值/精度保真，不自行计算 | Silver仅日期转DATE；真实归档1031行全字段字面expected对账，source/Raw/Silver计数一致且reject0，禁止缩放或用大小单合计覆盖net_amount |
| 发布与恢复协议只有一份 | shared daily_update显式白名单加入DC，receipt/count/scope/hash/gap验真；原namespace writer锁与候选校验/单文件replace/checkpoint，不复制协议；验证取消、replace退出与幂等续跑 |
| Silver必须同日已绿Raw且最新身份/hash未变 | 当前asset_readiness_status、最新mat identity及物理hash；缺/失败/过期check或改文件阻断，Silver请求源0 |
| 正式checks归属与事实源 | blocking+显式partitions_def，复用物理schema/日期/三元键/三类和标准化SQL；隔离真实job/native event check partition/target三字段读回，错误文件产生FAILED |
| 定义事实与运行事实分开 | schema/path/source_doc由既有固定合同进入definition metadata及catalog；runtime仅row_count/hash/observed columns；无新Gold、运营输入、配置或平台contract |

### 44.2 成本、配置与验收

| 项 | 本轮口径/门禁 |
| --- | --- |
| 日期/对象/类别 | 每次1日，3类别，不展开板块成员；历史既有739日仅复用旧证据；真实09-30 fixture1031行=496行业+504概念+31地域，不把这组数量硬编码为每日生产要求 |
| 请求与分页 | trade_date+content_type+limit2000+offset，显式18fields，两轮最少6请求，单轮最多13页含结束页/两轮26页；重试共享64次/300秒，30秒请求预留和60秒轮间隔不改；三类任一空/超预算拒绝 |
| 文件与SQL | 每日Raw/verification各一候选、Silver一候选，每层正式一文件；实际文件大小与隔离job成本据实归档；单次Raw物理check3 SQL，标准化9 SQL，完整字段集合对账，不全历史深扫 |
| 内存与空间 | 原DuckDB512MB/1线程/no-spill、RSS768MiB、同设备与首次空闲64GiB，不放宽预算；隔离测试虚拟时钟不代表真实网络SLA |
| 事务/恢复 | 每层每文件独立intent/replace/complete，namespace独占，取消/退出保留已提升文件及候选；按原operation/date和物理事实续跑，不备份/Kopia，不声称两层整体原子性 |
| 配置审计 | 无新env/Settings/run config/数据库配置；仅新增两check固定身份常量，在moneyflow.py定义，消费者本表assets/checks/catalog及测试，随definitions加载生效，运营从metadata/catalog/check可见；既有路径、pool、预算和源字段不改 |
| 验收范围 | 新DC隔离job/反例+原DC候选+THS资产及未批准数据集负例回归；原受保护catalog/static gates、完整隔离dg check defs、Ruff/致命检查、文档/链接/源码hash；共享工作区有其他任务修改，若门禁或源码稳定性失败如实保留，不放宽断言或完整通过口径 |

受保护runner仅新增三个精确只读源码路径assets/checks/jobs/moneyflow_ind_dc.py，其他scope、policy、网络/正式资源拒绝区、预算不改。当前白名单原概念负例中DC项在新增接入后已失去“未批准”前提，应从该负例集合移除，并在新增DC真实正向与跨表/非法dataset反例证明范围；不是允许其他数据集发布。本轮先落约束，不预填验收完成。

完整catalog验收还需同步test_asset_governance_contracts.py的显式ACTIVE_ASSET_DEFINITIONS清单，加入本表两层资产，让原有metadata/tag/schema/check全量断言覆盖新资产；不修改断言或排除新资产。首次门禁发现144项catalog与142项测试清单不一致，按此消费者登记修正，完成后重跑。


### 44.3 独立资产切片及完整隔离门禁通过

已接入Raw/Silver两个独立asset、cn_a_moneyflow_ind_dc_trade_days、两个分区blocking check、两个单层job与catalog/name_mapping。共享daily_update只增加已批准DC数据集，固定18字段、三元键、三分类、源金额元和NULL/负值/精度保留；没有复制来源采集、候选或提升协议，没有扩展sensor/历史事件合同。受保护runner只增加三条精确源码读取路径，catalog测试显式资产清单新增两项，原断言不改；概念负例仅移除已失去“未批准”前提的DC项，其他禁止数据集仍有反例。

新DC专项42项及包含其在内的资金流回归339项全部通过。覆盖三类每轮非空、分别分页及2000行整页结束请求、缺字段/错日/串类/重复键/两轮变化拒绝；代码可空、同代码不同名称允许；Silver缺同日绿Raw、其他日期、过期或失败check、物理hash变化均阻断且不请求源。候选receipt/分类/verification hash错误、跨表receipt、取消后保留候选、Raw/Silver replace后退出续跑、同内容不重写及来源修订均有验收。旧DC候选和THS/市场链回归通过，不把原来源/API合同改成新口径。

P1归档2026-09-30真实样本1031行经本轮假源、虚拟时钟进入隔离job，行业496/概念504/地域31。两轮共6次假源调用，显式18fields、trade_date/content_type/limit2000/offset0；Silver追加调用0。输入每轮、Raw、Silver及两层checked_row_count均1031，reject0，18字段逐值完全一致。Raw95073字节、Silver95049字节；两job实测0.6735秒，但轮间60秒由虚拟时钟模拟，不能当作真实网络耗时或日更SLA。额外读回临时instance的两条native check，均SUCCEEDED/passed、partition=2026-09-30，target.storage_id/run_id/timestamp逐项等于对应当前物化；Raw的scope_row_counts另核合计1031。未把归档fixture重放称作新的Tushare实测，也不把输入计数伪写为不存在的运行metadata字段。

完整受保护catalog门禁12项/498子断言、static门禁113项均通过，共17批，每批7个原生网络/正式资源拒绝反例通过；没有改隔离策略。完整隔离dg check defs --use-active-venv --no-check-yaml加载成功，使用临时HOME/DAGSTER_HOME与现有虚拟环境，未安装或同步依赖。改动文件Ruff、全DG src/tests致命检查、文档完整性通过；全部1138份DG源码及测试在回归和完整门禁前后hash一致，先前43份资金流报告/清单逐字不改。CodeGraph sync/status完成，根索引up to date；其他任务已提交或未提交修改均保留，本次验收只对应记录的1138文件快照，不能代替其他任务的功能验收。

首次fixture结果读取误用了SDK事件函数，改成event_specific_data.materialization；首次catalog门禁因测试资产清单漏两项而报144/142，补齐消费者后重跑通过；Ruff的导入顺序与dict字面量问题已修正。完整证据及源码/日志/native身份见[东财板块P4资产验收](../../reports/moneyflow_p4_ind_dc_evidence_20261012.json)。计划对账：独立身份由catalog/job/partition测试证明；日期+类别+名称与字段保真由三类正反样本及1031行全字段对账证明；发布/取消/退出由原协议真实临时文件重放证明；Silver绿Raw门禁由native状态及hash反例证明；检查归属由临时instance精确target读回证明；性能上限由旧DC分页预算与本轮整页反例证明，未放宽上限。

**moneyflow_ind_dc的P4资产/check/job/catalog切片关闭。** 本轮新增或修改assets/checks/jobs、partition/check身份、共享发布白名单、catalog/name_mapping及相关测试，回填原方案/LLD并增加证据。没有生产DatasetDefinition/API/CLI/配置或主体依赖矩阵变更；正式PG/Lake/source/job/sensor/reload/pool/事件写入均0。下一切片接三个默认STOPPED sensor及739来源日历史只读预演，仍按P3冻结364012行/层和1478文件；历史缺类按冻结实际范围，不套未来日更三类非空规则。历史执行器、两日/全量清单及正式登记继续各自验收与批准，整个P4仍开放、P5未进入。


<a id="moneyflow-ind-dc-automation"></a>

## 45. moneyflow_ind_dc三个STOPPED sensor与739日历史只读预演（2026-10-12）

### 45.1 编码前范围、命名与影响面

管理员批准本切片；上一资产切片已提交872bc135，未推送。复用现行单表自动编排与P3冻结证明，新增固定BOARD_DC_MONEYFLOW_AUTOMATION和三个独立sensor，不做正式sensor evaluation、reload、启用、pool修改、job运行、分区或event写入。历史执行器、两日样本、全量执行清单留在下一切片。

| 硬口径 | 代码落点及正反验收 |
| --- | --- |
| 默认STOPPED且不在sensor请求来源 | sensors/moneyflow_ind_dc_sensor.py；cn_a_moneyflow_ind_dc_trade_day_sensor、raw_tushare_moneyflow_ind_dc_update_job_sensor、silver_moneyflow_ind_dc_update_job_sensor；min interval600秒，resources只有lake_root/duckdb，定义及无来源调用反例 |
| 上海22:00登记当天，最多另补一个历史漏登记日 | register_moneyflow_trade_days复用固定cn_a_moneyflow_ind_dc_trade_days，历史起点2023-09-12；交易日/假日/22点前/起点前反例；输出仅SensorResult |
| 每tick最近10交易日最多一个单日job | evaluate_moneyflow_update复用2026-10-01日更新起点、SSE日历DESC LIMIT10；每层mat/check各1次limit100，active job各1次limit1，分区1次；不扫描739日事件或SQL |
| 跨表/跨层cursor拒绝，丢cursor不重置重试 | 固定合同身份、8192B cursor上限、原生run key最多6次；无消费request重复同key，临时错误可重试，权限/字段/精度/身份错人工处理 |
| 最新真实green check+mat+文件才ready | asset_guards/moneyflow_ind_dc_readiness.py封装共用readiness；精确target三字段、hash、无symlink，Silver核对Raw hash；原三表64KiB保留，DC单独预算及超预算拒绝 |
| 历史分类按P3实际事实，日更新仍必须三类非空 | bootstrap/moneyflow_ind_dc_event_preview.py封装共享历史proof；历史分支复用audit_history_day，按manifest snapshots的日期/类别/行数核对最近20日；仅行业的早期历史合法，日更缺概念/地域仍拒绝，不生成缺口 |
| 历史739日/364012行每层/1478文件，原证明不改 | 同history-full-20261009、cutoff2026-09-30、cohort05dacb35cebe7deb9a581329621fc775dd86311e80b8a7810e9b47abb9b2a618；验证全部本表文件hash与原控制文件，proof entries包含每日row_count及scope_row_counts；控制/文件变化、跨cohort/跨表事件拒绝 |
| 正式只读采用真实PG但没有写路径 | daily_basic_event_instance默认readonly、default_transaction_read_only=on、statement_timeout10秒、should_autocreate_tables=False；包装只暴露分区/mat/check读取，临时脚本及报告只写/private/tmp |
| 原门禁覆盖全部新定义而不放宽隔离 | protected runner仅增sensor/readiness/preview三个精确源码路径；static gate增三个期待身份；两个sensor标签HTML同步；全量受保护catalog/static及隔离defs，旧3表回归 |

CodeGraph explore/impact已审计固定automation合同、注册/selector、readiness、历史proof及event plan/engine消费者；当前代码复核确认历史audit_daily_moneyflow_standardization会要求三类，不能直接复用到早期DC历史。仅共享历史入口增加DC专用history audit分支，日更checks/collector不改。无Prod DatasetDefinition/API/CLI、主系统依赖矩阵变更；固定历史执行adapter未接入，不能把preview通过当成正式登记已可执行。后续执行器须审计共享engine的每日计数验证消费者。

### 45.2 性能与配置审计

| 项目 | 固定上限、拒绝策略与证据 |
| --- | --- |
| 新预算常量 | MONEYFLOW_IND_DC_READINESS_FILE_MAX_BYTES=4*1024*1024，在run_contracts/moneyflow.py唯一声明，持久化为源码，无env/Settings/数据库/运营覆盖项；唯一生产消费者共用readiness的固定DC分支，随definitions加载生效；超限返回file_hash_budget且不hash |
| 新预算依据 | 实际1031行Raw95073B/Silver95049B已超过原64KiB；现行每轮20000行按样本体积约1.84MB/文件，DC4MiB提供有界余量，不能保证任意字符串都通过；最长tick20文件最多80MiB顺序hash，实际10日fixture约1.9MB；旧三个数据集仍用64KiB，未知合同拒绝 |
| 日更sensor成本 | 两层最多2mat+2check+2active run+1partition+1日历SQL；最多20文件hash，无来源请求，cursor实际<2048B、10日隔离tick<2秒；不放宽源端64call/300秒、512MB DuckDB/1线程/no-spill、RSS768MiB、writer/pool预算 |
| 历史proof成本 | 仅本表40个已完成P3 unit、1478文件hash、82控制文件；最近20日期做20次Raw/Silver历史标准化及各1次分类group by（8 SQL/日期），不对739日逐日深扫；按冻结分类行数和日期总行数核对，不将fixture固定分类数量当成每日要求 |
| 历史native读取 | 分区1次、每层ceil(739/100)=8次mat、每层1次最近check，共19次helper查询；limit100，分区/date facts最多4096；截断或已有事件身份/hash/target不符拒绝 |
| 事务与取消 | 无正式事务写入、无锁/目录创建、无计划/checkpoint变更。现有proof每文件取消检查、每unit120秒与RSS限制；正式预演驱动另设120秒进程上限，只读中断可从同冻结事实重跑 |
| 正式验证命令 | 工作目录lake_console/orchestrator，现有.venv/bin/python3 -B执行/private/tmp下DC只读驱动；固定Lake/staging根及既有/Users/congming/.goldenshare/dagster_home/dagster.yaml readonly native adapter，查询上述两asset/check及专属partition set；无Tushare/Prod请求，不执行sensor，输出临时JSON后归档 |

官方依据：[Dagster sensors](https://docs.dagster.io/guides/automate/sensors)说明default_status与run_key去重，[partitions](https://docs.dagster.io/guides/build/partitions-and-backfills)说明分区模型；实际语义仍以当前源码、临时native instance正反验收和正式只读读回为准。本节为编码前约束，结果另据实填写。


### 45.3 实际验收与正式只读结果

三个独立sensor已按§45.1身份及标准tags接入，default_status均STOPPED、min interval600秒，依赖只有lake_root/duckdb。sensor不调用Tushare，不合并三个数据集的历史或cursor，不新增运营参数。共用固定合同仅增加BOARD_DC身份；共用readiness只为DC使用4MiB文件预算，原市场/行业/概念三表64KiB保持原样，超预算在hash前拒绝。历史proof入口复用audit_history_day，按冻结每日行数及分类核对；早期仅行业的历史正例通过，同文件日更三类检查拒绝；分类总数相同但分布不同、总行数偏差都有反例。

资金流专项及旧市场/THS sensor、历史proof/提升回归共303项通过，其中新DC sensor/preview50项；两个新测试文件仅整理import后，50项再跑通过。受保护catalog12项/498子断言、static113项及完整隔离dg check defs通过，所有原生拒绝反例按原policy执行，没有改断言、删反例或跳过完整套件。项目cwd下改动文件Ruff和DG src/tests致命检查通过。完整回归/门禁期间1143份源码及测试hash一致；随后只有两份新测试import排序修正，当前1143份hash与修正后快照一致，所有产品源码保持原hash，最终50项与正式预演据此复验。先前44份资金流报告/清单逐字保留，共享工作区其他任务脏文件不改。CodeGraph sync/status根索引up to date，无主体边界/依赖矩阵变更。

隔离10日期sensor使用归档1031行fixture，经临时native Raw/Silver job产生20个文件后实际tick：2mat+2check+2active run+1partition+1日历SQL，20次hash共1901220字节，0.0253秒、cursor590字节，tick来源调用0。没有把假源/虚拟时钟重放称作新Tushare实测；这些结果证明sensor有界读取，不代表日更网络SLA。

2026-10-12使用既有readonly PG adapter执行本表正式只读预演，并同事实重复执行：739来源日、每层364012行、40个P3 unit、1478个正式文件共70542522字节，82控制文件hash均未变。最近20来源日Raw/Silver schema、日期、三元主键、全部字段一致性、每日行数与实际分类核对通过；20次深核共160 SQL，其余日期依赖已冻结P3证明及当前文件hash。helper native查询实测19次（1partition+16mat+2check），首次1.1672秒、重跑0.6305秒，两次结果完全一致；1724次hash调用包含同一控制文件多次复核，不将它写成1724个文件。

| 目前原生缺项 | 实际只读预演结果 |
| --- | --- |
| 专属动态分区 | 待登记739个，当前可复用0个来源日 |
| Raw/Silver物化 | 各739条待登记，共1478条；现有可复用0条 |
| 最近20来源日blocking检查 | 各20条待登记，共40条；现有可复用0条 |
| 后续正式写入量 | 739分区键+1518事件=2257项；此处只是预演计数，没有执行或冻结APPLY清单 |

真实readonly连接配置default_transaction_read_only=on、statement_timeout10秒、should_autocreate_tables=False；包装仅开放三类原生读取。没有初始化正式instance、job/sensor evaluation、reload、启用sensor、pool调整、分区/event/正式Lake或staging控制文件写入、Prod/Tushare请求、安装。定义STOPPED已从当前源码直接读回，不把它称作已reload进当前workspace或已审计全部持久化sensor状态。

计划对账：独立命名/标签/STOPPED由专属测试和完整静态门禁证明；22点/假日/起点与有限重试由临时native正反例证明；readiness身份、hash、最新check与上游修订由真实临时job和反例证明；历史分类边界由冻事实scope/row proof与日更反例证明；739日期/1478文件/82控制hash由正式只读读回证明；无正式写入由readonly adapter与只读包装的入口审计保证。首次测试辅助函数名错误和首条广域命令的不存在测试文件已纠正，最终正确路径全部通过；证据区分初始失败与最终验收。

本轮源码、日志hash、原生门禁报告及全部正式文件/control hash见[DC sensor与739日只读预演证据](../../reports/moneyflow_p4_ind_dc_sensor_event_preview_evidence_20261012.json)。本切片关闭，P4整体仍开放，P5未进入。下一步开发固定DC历史登记执行器，校准共享engine的每日计数/分类消费者，完成隔离恢复/幂等/预算门禁及两日样本、冻结全量清单；正式分区/event写入仍需对应精确清单批准。


<a id="moneyflow-ind-dc-event-registration"></a>

## 46. moneyflow_ind_dc历史登记执行器、两日样本与冻结全量清单（2026-10-12）

### 46.1 编码前范围与硬口径

管理员要求继续推进§45.3下一切片。上一sensor/preview修改保留，当前dev-interface开发，不创建分支/worktree，不处理其他任务脏文件。本轮只接固定DC事件PLAN/执行adapter和对应共享验证，做临时native SQLite恢复/容量验收，生成正式只读两日样本和739日全量冻结清单；本轮不提交、推送或执行正式APPLY。正式分区、event、Lake/staging控制写入、sensor evaluation/reload/启用、pool修改、来源请求均不包含。

| 硬口径 | 实现与正反门禁 |
| --- | --- |
| 固定DC身份、默认只读 | bootstrap/moneyflow_ind_dc_event_plan.py、moneyflow_ind_dc_events.py仅绑定BOARD_DC_MONEYFLOW_AUTOMATION，共用原moneyflow_event_plan/history_events；拒绝其他三表清单、篡改身份、日期与bool以外apply |
| 原P3事实与精确范围不可改 | 同operation/cutoff/cohort、739日364012行每层1478文件；每entry冻结row_count及scope_row_counts；validate重建同原证明，错行数、同总数错分类及改hash拒绝，不计算补缺口 |
| metadata必须与每日事实一致 | DC物化row_count/source_row_count、18个observed_columns及scope_row_counts；最近20日检查checked_row_count与同分类事实，target.storage_id/run_id/timestamp精确绑定；已有事件错行数/分类拒绝且不覆盖 |
| 历史分类与未来日更分开 | 共享历史proof与engine复用同一DC冻结分类SQL helper；早期719合成单行业日期不补check，后20日完整三类真实归档fixture；实际正式最近20日照旧深核，不放宽未来collector/check三类规则 |
| 每unit可恢复、原生事实续跑 | 原事件逐条提交、分区每100日一批；原writer锁及plan/checkpoint原子保存复用，无长历史事务；取消/进程退出保留已提交event，原生读回胜过cursor/checkpoint，缺失checkpoint、观测写失败、幂等重放有正反例 |
| 性能与共享消费者保持边界 | 只扩DC到共用两处row_count守卫和专属分类metadata守卫，原market/THS事件metadata与六份旧冻结清单不变；CodeGraph explore/impact核对固定adapter、plan/proof、engine/readiness和测试，主系统契约与依赖矩阵不变 |
| 完整隔离门禁 | 新DC events suite及原三表events回归，DC sensor/preview回归；受保护runner仅新增两个bootstrap精确源码路径，原拒绝policy与断言不改；完整catalog/static/isolated defs、Ruff、文档/链接、稳定源码和旧45份报告hash |

### 46.2 性能、配置与正式只读计划

| 项目 | 预算/执行方式 |
| --- | --- |
| 全量范围 | 739来源日，364012行/层，1478个已存在Parquet约70.5MB；无源请求、分页或Parquet生成；739分区+1478物化+40最近check=2257工作项/1518事件，检查只最近20日 |
| 两日样本 | 2026-09-29、2026-09-30；行数及分类从P3逐日事实读回，不假定两天相同；2分区+4物化+4check=10工作项/8事件，只生成清单与只读预检 |
| 文件/SQL成本 | proof复核1478文件与82控制hash，最近20日同源历史标准化与分类深核160 SQL；APPLY后续多次重建proof并深核，仅20日检查阶段再核，不对739日反复SQL；512MB/1线程/no-spill，RSS768MiB |
| 原生预算 |100日/批，limit100；计划不读取event ID作身份，绑定既有PG/临时SQLite实际storage；full默认预检预计21次helper读含2active，隔离full APPLY预计207次读，低于256；上限4096项/600秒总/120秒unit不变 |
| 控制写入成本 | 临时739日APPLY预计1546次原子保存=1518事件+8分区批+17批读回+plan/初始/最终3次；逐事件checkpoint最多256KiB、plan32MiB，保存失败保留已提交事件；全量与样本正式APPLY成本待批准后实测，不外推SQLite/只读耗时 |
| 内存/持久化 | Python仅日期、文件hash、3类聚合和事件编排，单事件独立持久化；不将364012行明细放内存；formal执行本轮0，计划JSON只在仓库reports，temp scripts/临时SQLite在/private/tmp |
| 配置审计 | 无新增env/Settings/数据库/run config；固定revision/partition/check沿§45合同，既有budget、路径、锁、pool不改；新增metadata仅DC日期分类事实，消费者共享writer native readback和专属测试 |
| 真实只读验证 | 现有daily_basic_event_instance(writable=False)，已有本机goldenshare_dagster PG，强制readonly、10秒statement_timeout、should_autocreate_tables=False；包装暴露原生只读storage identity/分区/mat/check/active run查询，无写方法；原生只读PLAN与report(...apply=False) |
| 拒绝与恢复 | 当前source/hash/identity漂移、active job、错误event/check、writer冲突、取消/预算立即拒绝；不删事件、不改原清单/checkpoint、不初始化正式instance；正式异常后续同plan_hash按原生事实续跑 |

正式驱动命令从lake_console/orchestrator用现有.venv/bin/python3 -B调用/private/tmp/moneyflow-ind-dc-events-20261012/formal_plans.py，固定Lake=/Volumes/datasource/data_lake、staging=/Volumes/datasource/data_lake_staging、operation=history-full-20261009、cutoff=2026-09-30、cohort=05dacb35cebe7deb9a581329621fc775dd86311e80b8a7810e9b47abb9b2a618，只读既有/Users/congming/.goldenshare/dagster_home/dagster.yaml native adapter；只写仓库reports与/private/tmp日志，不写正式staging/events。两份JSON读回后重新构造相等、原45报告逐字保留。维护核验、正式样本APPLY、全量APPLY各自等待精确批准。

官方[report_runless_asset_event](https://dagster.io/docs/api/dagster/internals#dagster.DagsterInstance.report_runless_asset_event)定义资产事件不归属run；本次沿已批准直写补录模式，不称Dagster backfill。当前安装SDK与临时native读回决定实际partition/target/metadata语义。本节为编码前约束，完成后按真实结果对账，不预填通过。


### 46.3 执行器、恢复与容量验收完成

固定DC入口moneyflow_ind_dc_event_plan.py与moneyflow_ind_dc_events.py已接入，共用plan/proof/history_events协议，不复制锁、checkpoint或事件写入机制。DC每日期row_count及实际scope_row_counts进入冻结entry；Raw/Silver物化保留source_row_count、18个observed_columns和分类行数，最近20日检查记录checked_row_count和同分类事实。已存在事件计数/分类不符拒绝，不覆盖；plan自行重算hash不能伪造事实。共用行数守卫新增DC，分类SQL从前一proof抽成同一helper供proof和检查阶段复用；原三表metadata与清单结构不改。

| 验收项 | 实际结果 |
| --- | --- |
| DC专项 | 57项通过，67.21秒；默认只读、取消、真实子进程退出47、缺失/伪造/错误checkpoint、保存失败、进度观察失败、续跑与幂等 |
| 日期/分类/行数 | 两日1030/1031隔离fixture计数及18字段/分类metadata读回正确；七类假行数、五类假scope、原生错/缺scope与行数、SQL错计数、check阶段scope失败、跨原三表清单均拒绝 |
| 原链回归 | 175项通过，171.14秒；原三表events、DC sensor/preview均覆盖；正式旧三表六份样本/全量冻结清单重新验证相等且文件/hash不变 |
| 739日期容量 | 719个合成单行业日期各1行+最近20个三类1031行归档fixture日期，共21339行；临时SQLite完成739分区+1478物化+40检查=2257项，旧日期不生成check，重放不重复、来源/Parquet不改 |
| 容量成本 | 8.2396秒，207次helper native读，批次≤100；RSS458752000B（437.5MiB）；1546次原子控制保存共0.6204秒，最慢11.044ms；此为临时SQLite测试，不能代替正式PG APPLY耗时 |
| 完整门禁 | 受保护catalog12项/498子断言、static113项/15批、完整隔离dg check defs通过；合计17批每批7个原生拒绝反例通过；改动文件Ruff及DG src/tests致命检查通过，未放宽policy/断言 |

首次DC测试55通过/2失败，是新反例构造错误地用AssetCheckEvaluation._replace；按当前SDK及旧测试的显式构造方法修正，57项全部重跑通过，产品实现没有因测试失败放宽。最终1146份DG源码及测试在完整门禁、只读PLAN前后hash相等，原45份资金流报告/清单逐字保留；其他任务修改保留，不宣称它们业务功能已验收。CodeGraph explore/impact和sync/status覆盖fixed adapter、shared plan/proof/writer/readiness/native metadata消费者，根索引up to date；无主体边界、依赖矩阵、DatasetDefinition、API/CLI、配置、来源请求或日更合同修改。

### 46.4 正式只读样本与全量清单

上海2026-10-12 12:10左右在既有goldenshare_dagster PG强制readonly/禁自动DDL adapter下生成；目标仍为P3冻结history-full-20261009/cutoff2026-09-30/cohort05dacb35cebe7deb9a581329621fc775dd86311e80b8a7810e9b47abb9b2a618。逐份JSON读回和重新构造完全相等；所有entry逐日行数等于scope合计，范围为2023-09-12～2026-09-30的739个实际来源日、364012行/层，每日86～1031行。文件/control hash核验复用全部1478正式文件和82个P3控制证明；正式events目录库存前后相等。

| 清单 | 精确范围与当前缺项 | plan_hash |
| --- | --- | --- |
| [两日样本](../../reports/moneyflow_p4_ind_dc_event_registration_sample_plan_20261012.json) | 2026-09-29、09-30各1031行，共2062行；每天行业496/概念504/地域31；待2分区+4物化+4check=10项/8事件 | 86e1014ec5fbfee902d2ff0269c379882513243502e108012b58e12bb2be4ab1 |
| [全量](../../reports/moneyflow_p4_ind_dc_event_registration_full_plan_20261012.json) | 739日/364012行，待739分区+1478物化+最近20日40check=2257项/1518事件 | c47968312063d88aa523f5e46e7e36e3d0444eb5254d7bd02e42af58d1acd417 |

样本20059B、默认预检0.4772秒/7次native读取含2active；生成、读回及重构全过程2.1182秒。全量465398B、默认预检0.6333秒/21读含2active；对应全过程1.8419秒。加上原六份清单验证，本轮正式只读驱动6.1781秒。没有请求Prod/Tushare、写任何正式分区/event/Parquet/staging control、运行sensor/job、reload、启用sensor、改pool或安装；新增两JSON只保存仓库reports。本轮没有提交或推送。

样本以后完成时，完整全量清单保持原hash，根据native事实差分预计剩737分区+1474物化+36检查=2247工作项/1510事件；不重写全量计划或删除样本证据。正式样本APPLY尚未批准/执行，正式check/readiness结果未取得，不能把只读/临时SQLite结果称作正式登记完成。

默认只读样本预检命令（从lake_console/orchestrator，现有.venv，禁止同步/下载）：

```python
import json
from pathlib import Path
from orchestrator.defs.bootstrap.daily_basic_event_instance import daily_basic_event_instance
from orchestrator.defs.bootstrap.moneyflow_ind_dc_events import report_board_moneyflow_dc_history_events
plan = json.loads(Path('../reports/moneyflow_p4_ind_dc_event_registration_sample_plan_20261012.json').read_text())
assert plan['plan_hash'] == '86e1014ec5fbfee902d2ff0269c379882513243502e108012b58e12bb2be4ab1'
with daily_basic_event_instance() as instance:
    print(report_board_moneyflow_dc_history_events(instance=instance, plan=plan))
```

### 46.5 计划对账与下一阶段准入

§46.1独立身份/默认只读由固定adapter、PLAN hash/instance重建和跨表负例证明；每日计数/分类由冻结proof、复用SQL、metadata和原生读回反例证明；100日批/20日check由739日期容量证明；取消/退出/观测错误与幂等由真实临时native持久化和子进程验收证明；739正式来源日与文件事实由实际PG只读清单读回与P3 hash证明；读取/内存/时间上限由预算反例、207读和RSS实测证明。源码与源文件不是checkpoint可随意替代的事实；无正式写入由readonly连接、apply=False和无写API的包装入口保证。

本轮完整源码/日志/native门禁、容量、正式只读及两份计划hash见[DC历史登记执行器证据](../../reports/moneyflow_p4_ind_dc_event_registration_evidence_20261012.json)。两份文档/本轮链接/报告结构作辅助门禁，不能代替上述实际验收。

**DC历史登记执行器与清单开发切片关闭。** 下一步先按两日清单取得正式样本阶段批准，写前核验本表三个sensor持久化状态未启用、两job无active run、维护窗口、writer互斥、当前源码及同一storage/hash、staging空闲大于32MiB；隔离Definitions不证明正式workspace已加载新定义。本表正式样本批准不包含reload、pool、sensor启用、日更job或全量APPLY；样本读回四check partition/target、来源/checked计数、分类、四readiness及幂等后，再独立准入冻结全量清单。P4整体仍开放，P5未进入。


<a id="moneyflow-ind-dc-formal-sample"></a>

## 47. P4东财板块历史事件两日正式样本（2026-10-12）

### 47.1 本轮授权、执行范围与恢复方式

管理员在上轮已明确展示两日样本清单及其10项/8事件后要求“继续推进吧。”，本轮据此执行该正式样本，739日全量仍需独立批准。沿用§46验收的固定DC adapter和共享writer，不修改产品代码或新增CLI/配置。当前dev-interface HEAD为9d8d25d1（其他任务提交），本任务执行源码以§46报告的1146份源码/测试hash为验收依据，不能把它说成已提交或已reload。工作区无关修改保留。

固定输入是[两日清单](../../reports/moneyflow_p4_ind_dc_event_registration_sample_plan_20261012.json)：2026-09-29、09-30，每日每层1031行，行业496/概念504/地域31；只登记cn_a_moneyflow_ind_dc_trade_days的2键、raw_tushare_moneyflow_ind_dc与silver_moneyflow_ind_dc的4物化，以及对应4条blocking check。plan_hash=86e1014ec5fbfee902d2ff0269c379882513243502e108012b58e12bb2be4ab1，文件SHA256=d0b320a760d64599bf279556da706d6fbe9d6917665aa3150540bb733437278e。operation=history-full-20261009、cutoff=2026-09-30、cohort=05dacb35cebe7deb9a581329621fc775dd86311e80b8a7810e9b47abb9b2a618均不变。

工作目录/Users/congming/github/goldenshare/lake_console/orchestrator，使用既有.venv/bin/python3 -B。只读预检命令为`.venv/bin/python3 -B /private/tmp/moneyflow-ind-dc-formal-sample-20261012/run.py`，批准的样本登记命令加`--apply`；临时驱动复用固定helper，不进入正式Definitions。目标是/Users/congming/.goldenshare/dagster_home对应的既有本机goldenshare_dagster PG，默认read-only，只有样本APPLY及同清单幂等重放显式writable=True，禁止自动DDL。读取现有sensor状态、两个job的active状态、原生事件、全部1478个冻结Lake文件及82份来源控制；只写该样本动态分区/事件、既有staging中的events/<plan_hash>/plan.json及逐项checkpoint、namespace writer锁，以及/tmp日志/仓库报告。正式Lake只读，不请求Prod/Tushare，不reload、启用/evaluate sensor、调整pool或执行job。

维护门禁：三个本表sensor的native持久化状态均未启用，实际导入默认STOPPED；两个job无active run，writer锁独占；当前源码和所有已冻结文件/control hash一致，Lake=/Volumes/datasource/data_lake、staging=/Volumes/datasource/data_lake_staging根已存在、无根symlink、同设备，staging空闲超过32MiB。原生查询单SQL10秒、100日一批、600秒总预算、256次helper native读/768MiB RSS门禁沿用，驱动进程限120秒，进度逐项写/tmp并flush/fsync。

失败或取消时保留已经提交的native事实及checkpoint；继续使用同一清单和固定helper幂等续跑，不编辑checkpoint、不删除事件、不重建历史文件。写后逐条读回partition、row/source/checked计数、分类、18个observed_columns、check的storage_id/run_id/timestamp精确target，四个readiness须通过；同清单真实APPLY重放须0新增事件/分区且原生ID不变，再只读计算冻结全量剩余差集。以下验收结果在执行后追加，不预填通过。


### 47.2 正式样本、读回与幂等重放通过

本轮完成的是历史数据的DG登记：两日Raw/Silver文件早已在P3落湖，本轮把它们对应的分区、物化和检查写入DG，未重新采集或生成Parquet。只读预检实际缺2键/4物化/4检查，耗时0.6930秒/7次helper native读；全量预检仍缺739键/1478物化/40检查，0.5781秒/21读。

原生sensor查询扫描106条状态，本表三项均没有持久化记录，实际导入默认STOPPED；写前、写后及重放后状态和全库存name/status hash一致。两个job的active guard各批通过，writer锁独占成功。当前60份资金流/正式adapter源码及83份实际加载项目源码与上一轮验收相符；全部1146份DG源码/测试hash前后不变，故沿用§46隔离门禁，本轮没有重新运行产品测试或reload，亦没有把正式code-location进程的源码版本称作已核验。

| 正式验收 | 实际结果 |
|---|---|
| 首次APPLY | 10/10项，2分区键、4物化、4blocking checks；1.9173秒，53次helper native读 |
| 行数/分类 | 两日每层各1031行，source_row_count/checked_row_count一致；行业496、概念504、地域31，每个物化18个observed_columns |
| 原生物化身份 | 09-29 Raw/Silver storage_id=7450761/7450762；09-30 Raw/Silver=7450763/7450764，均为runless记录 |
| 检查target及就绪 | 四检查partition正确、SUCCEEDED/passed/blocking，storage_id/run_id/timestamp精确指向对应物化；两日两层四个readiness全部ready |
| 写后差集 | 样本缺分区/物化/检查均0 |
| 同清单真实重放 | 1.7966秒/53次helper native读；新增键和事件均0，物化ID/timestamp和检查target、分类及计数前后相等 |
| checkpoint及进度 | complete/10 of 10/100%；首次APPLY60条进度记录，完成量单调，逐项持久化；重放checkpoint同样complete |
| 空间/内存 | 执行前staging空闲2928877031424字节，Lake/staging同设备；驱动峰值RSS380256256字节，约362.6MiB，未触发拒绝预算 |

只读/hash/SQL、native写内部SQL、sensor维护查询和额外读回的计数边界分开：53只统计helper native读，不声称整个驱动只执行53条PG SQL。来源证明保持739日/364012行每层/1478文件/70542522字节及82控制hash；最近20实际来源日深核语义，未对全部739日重新跑深核SQL。驱动额外保留原其他三表冻结证明，总计5408份Lake/来源控制文件hash前后相同，48份既有报告和清单逐字保留。正式staging只新增本样本plan/checkpoint并使用既有namespace锁；无正式Parquet写入。

完整记录和临时驱动/日志hash见[两日正式样本证据](../../reports/moneyflow_p4_ind_dc_event_registration_formal_sample_evidence_20261012.json)。计划硬口径对应：独立DC身份与精确范围由固定adapter/冻结清单校验；维护与互斥由native sensor查询、各批active guard和writer锁；文件/历史分类由P3 proof及现行SQL复核；原生正确性由逐条target/metadata读回与batch readiness；恢复幂等由同清单真实APPLY重放。没有修改产品代码、API/CLI/配置或主体依赖矩阵，其他工作区修改保留，本轮未提交或推送。

### 47.3 下一步全量准入

**两日正式样本阶段完成，DC全量历史登记尚未执行。** [739日冻结全量清单](../../reports/moneyflow_p4_ind_dc_event_registration_full_plan_20261012.json)保持原plan_hash=c47968312063d88aa523f5e46e7e36e3d0444eb5254d7bd02e42af58d1acd417及原文件SHA256；正式只读差分已确认10项完成，剩737分区+1474物化+36检查=2247项/1510事件，0.5921秒/21读。全量须保留本样本原生物化身份、target和文件，不重新生成清单或覆盖样本证据。

全量需独立批准该冻结清单；批准后重新核验维护状态、active job、源码/storage/来源及物理hash、空间和writer互斥，按原逐项checkpoint执行并读回。样本PG实测不能作为全量SLA；全量仍受§46既定预算约束。全量批准不包含reload、pool配置、sensor启用或真实日更。P4整体仍开放，P5未进入。


<a id="moneyflow-ind-dc-formal-full"></a>

## 48. P4东财板块739日全量历史登记（2026-10-12）

### 48.1 本轮批准、只读准入和执行清单

管理员在上轮明确提出原冻结全量清单及剩737分区/1474物化/36检查后要求“提交修改，然后继续推进”。本轮先将此前sensor/readiness/preview、事件执行器及两日正式样本等24个任务文件提交为5883ae7a，未推送，工作区其他任务修改保留；随后按该全量清单完成登记和验收。本轮没有产品代码、配置、CLI、contract或依赖矩阵修改，不扩展到sensor启用、code-location reload、pool配置、正式job和P5日更。

固定输入是[原739日全量清单](../../reports/moneyflow_p4_ind_dc_event_registration_full_plan_20261012.json)，plan_hash=c47968312063d88aa523f5e46e7e36e3d0444eb5254d7bd02e42af58d1acd417，文件SHA256=e2c0ab5adbf3a3348d51636ec6a084b4219dd9acf869f3588d4fcc26512f8158。覆盖2023-09-12～2026-09-30的739个实际来源日、每层364012行；已有两日样本10项原样复用，只新增737个cn_a_moneyflow_ind_dc_trade_days键、Raw/Silver的1474条物化和最近20来源日的36条blocking check，总2247项/1510事件。历史缺口保留，不补造日期或资金值；20日之外不补check，也不把它们说成event ready。

只读准入确认上述差集、样本10项齐全、原生target和源文件一致。本表三个sensor无持久化启用记录、当前定义默认STOPPED，两job无active run；60份相关源码、83份实际导入源码既匹配§46验收，也匹配5883ae7a提交；1146份DG源码/测试快照不变，沿用原隔离门禁。冻事实1478文件/70542522字节、82来源control不变，并额外保留其他三表P3证明共5408文件/control与49份报告/清单。执行前只读记录原三表分区、物化/check原生ID与timestamp摘要，写后须相同，样本checkpoint保持原hash。

工作目录/Users/congming/github/goldenshare/lake_console/orchestrator，命令`.venv/bin/python3 -B /private/tmp/moneyflow-ind-dc-full-20261012/run.py`默认只读，获批登记命令加`--apply`。目标是/Users/congming/.goldenshare/dagster_home对应的既有本机PG goldenshare_dagster，原adapter自动DDL关闭；只有全量登记及同清单真实重放显式writable=True。Lake=/Volumes/datasource/data_lake只读，staging=/Volumes/datasource/data_lake_staging，两根既有/无根symlink/同设备。写入仅限该全量分区/event、既有staging/moneyflow/history-full-20261009/events/<plan_hash>/plan.json与逐项checkpoint及namespace writer锁，另写/tmp进度/日志和仓库报告。

预算沿用§46：100日期/批、4096工作项上限、600秒helper总/120秒unit、256次native读、RSS768MiB，SQL单次10秒、DuckDB512MB/1线程/no-spill。全量隔离APPLY已测207读、8.2396秒；两日PG样本1.9173秒仅是准入证据，不外推全量SLA。驱动包络660秒，运行中逐项保存进度并flush/fsync，外部持续读取进度；每个批次active guard，独占writer成功后再次校验。

中断保留已提交事件和checkpoint，用原清单原执行器幂等续跑，不改checkpoint或删除原生事实。验收通过聚合集合差异和批量原生读回证明739键/1478物化/40最近检查齐全，核对每日row/source/checked计数、实际分类、18个observed_columns及精确check target；仅最近5来源日抽取10个readiness，避免全历史逐分区深扫。再对同全量清单真实APPLY重放，新增必须0、原生物化/check身份及样本保持；物理文件、控制、旧报告和其他三表原生摘要不变。以下结果在执行后追加。


### 48.2 全量正式登记、读回和重放通过

本轮准入预检缺737键/1474物化/36检查，completed=10，0.9905秒/21次helper native读；两日样本10项保持。整个预检驱动3.1111秒，包含维护状态、样本/全量native读取和原三表事实摘要。APPLY重新预检后独占writer，复用样本原生记录，完成如下：

| 验收项 | 正式实际结果 |
|---|---|
| 首次全量APPLY | 2257/2257项，新增737分区、1474物化、36检查；26.5388秒、207次helper native读 |
| 写后集合/计数 | 739键、1478物化、40最近检查齐全，缺分区/物化/check均0；预检读回0.8855秒/21读 |
| 内容metadata | 每层累计364012行，各日row/source计数及实际分类均匹配冻结清单；每个物化18个observed_columns |
| 原生checks | 2026-09-02～09-30最近20实际来源日，40条SUCCEEDED/passed/blocking，partition、checked计数、分类、精确storage_id/run_id/timestamp target均正确 |
| 有界就绪验收 | 最近5实际来源日09-23、24、28、29、30，两层10个readiness全部ready；未逐日扫描739日readiness |
| 全量真实APPLY重放 | 5.7220秒/207读，新增分区/event均0；1478物化的ID/timestamp及40检查自身record ID/event timestamp、target和metadata前后相同 |
| 样本保留 | 原两日4物化、4检查自身身份和target均不变，原样本checkpoint hash=8ee3e111b3306d9145fdde93b68e6d9acd2337358c2bb9764f83bfc72e10d4e0 |
| 进度/恢复 | 首次APPLY1723条真实进度记录，完成量单调；逐事件checkpoint持久化，最终complete/2257/100%，重放后同样complete |
| 时间/内存/磁盘 | 全部驱动含预检/登记/读回/重放39.1292秒，峰值RSS433930240B约413.8MiB；staging空闲2928876863488B，未触发预算拒绝 |

207是helper native读预算值，不含native写内部SQL、源proof的hash/SQL、sensor维护和额外聚合读回，不冒充总PG SQL次数。本次实测完成的就是冻结739日范围，不把26.54秒作为未来规模的固定SLA，也未重新做正式故障注入；取消/退出/续跑边界继续引用§46的隔离验收和此前样本。

三个DC sensor原生状态未启用、当前导入默认STOPPED；写前/后/重放后106项sensor name/status库存一致，两job active guard每批通过。60份相关源码、83份实际加载源码与5883ae7a及原验收hash相符，1146份源码/测试快照不变。DG正式code-location进程源码没有另行核验或reload，本次是新进程直接调用已提交helper，不是正式job/sensor evaluation。

DC冻结1478文件/70542522字节、82控制仍匹配P3，最近20来源日深核按原协议进行；没有对739日全量重新做标准化深核SQL。包括原三表在内5408份Lake/control hash与49份既有报告/清单逐字保留。原大盘839键/1678物化/40检查、THS行业494键/988物化/40检查、THS概念495键/990物化/40检查的原生ID/timestamp摘要前后相同，未扩展到其他表。正式Parquet/Prod/Tushare/source/job/sensor/reload/pool操作均0；只新增本DC分区/event及全量plan/checkpoint和锁。

完整审计、逐日原生身份/计数、sample保留、真实重放、源码与临时驱动/日志hash归档[全量正式登记证据](../../reports/moneyflow_p4_ind_dc_event_registration_formal_full_evidence_20261012.json)。本轮验收文件和两份方案的收尾变更尚未提交；先前24个文件已提交5883ae7a，未推送。文档完整性、链接/hash与限定diff另列报告，不重复运行源码未变的产品测试。

### 48.3 切片关闭与后续边界

**moneyflow_ind_dc的P4全量历史登记及本表历史接入阶段关闭。** 历史源缺口按冻结实际范围保留；最近20来源日有green check，不宣称更早日期已有事件check ready。资产/check/job/catalog、默认STOPPED sensor/readiness、预演、执行器、两日及全量正式登记已分别验收，原方案硬口径由固定身份/清单、native集合/metadata/target、历史scope SQL/P3证明、持久化checkpoint与幂等重放一一落实。

整个P4仍开放，P5真实日更未进入。下一开发切片按原顺序推进moneyflow_dc的独立Raw/Silver资产、checks、jobs和catalog，先审计已验收P2/P3的字段/日期/文件及实际消费者，再列影响面和专项验收；不自动启用本表sensor或日更，也不夹带另两表。正式操作继续按各自精确清单批准。


<a id="moneyflow-dc-p4-definitions"></a>

## 49. P4东财个股独立定义接入（2026-10-12）

### 49.1 开发目标、范围与前置审计

管理员要求先提交板块全量收尾，再推进moneyflow_dc的P4接入。上轮三份收尾文档/报告已提交4486b08f，未推送。本轮只接入moneyflow_dc的独立Raw/Silver、两条blocking check、两job、专属动态分区与catalog；传感器、历史预演/登记及正式日更分后续切片。依据§6的逐表7A卡、§14的P2真实源验收、§28的P3逐日物理验收与原方案，不改变源字段、请求模型或历史导出方式。

CodeGraph explore核查assets/moneyflow_ind_dc.py及update_daily_moneyflow_raw/update_daily_moneyflow_silver，impact追踪共享发布入口；索引遗漏的别名消费者用当前代码引用审计补齐，包括THS行业/概念、DC板块assets、daily请求/候选/审计、catalog、Definitions加载和测试。Source readiness、daily schema、15字段schema及标准化checks均已支持moneyflow_dc；只扩展正式daily publisher的固定允许集合，不重写已验收P2管线，不新增兼容路径。新增定义文件自动由现有Definitions loader加载。Prod DatasetDefinition/ExecutionPlan、业务API、前端与主体依赖矩阵不变。

### 49.2 硬口径、代码点与验收

| 硬口径 | 落地代码 | 正向/负向验证 |
| --- | --- | --- |
| 每源独立数据集，两层两job/check及专属分区 | assets/checks/jobs/moneyflow_dc.py、partitions、catalog/name_mapping、moneyflow check names | Definitions加载、精确job选择、catalog、独立分区，不执行其他数据集 |
| 15源字段，日期+股票代码主键；名称可空；金额万元，保留NULL/负值，不重算 | 既有moneyflow_daily schema/request/candidate/audit；新definition metadata | 存档实测6024行全字段读回，BJ348/SZ3154/SH2522；同名不同代码允许，同码不同名拒绝；缺字段/空代码/重复键/越日期拒绝 |
| 单日全市场，不按对象池/板块/市场切割 | 既有daily_request_scopes=(None,)、显式fields和单日分页 | 源参数严格只有trade_date/limit/offset；2000整页必须取空尾页；两轮行序改变可接受、字段变化拒绝 |
| Raw稳定后发布，Silver只读同日最新绿Raw及匹配hash，日期唯一转换 | 既有daily update、公用writer锁/receipt/checkpoint；独立Raw check与Silver门禁 | 错日期、旧check、失败check、hash变更、字段不等均拒绝；原生检查target精确对应物化 |
| 逐文件原子提升、可恢复且不污染其他源 | 既有candidate/file hash/atomic replace/checkpoint；dataset命名空间 | replace后退出与意图后取消续跑不重采；幂等/修订与异源receipt隔离；未批准数据集写前拒绝 |

无新增配置项。复用MONEYFLOW_WRITER_POOL现有并发池、固定64请求/300秒/20000行、512MB单线程DuckDB无spill、RSS768MiB及已有正式Lake/staging根；配置来源和所有消费者沿用原moneyflow run contract与paths定义，既有预算测试继续回归。新增分区名与check名只是独立身份，不是运营可调配置。

一日是执行unit，候选和checkpoint逐文件持久化，不开全历史事务。固定分页2000；6024行两轮8次请求，60秒稳定间隔，20000行整页需空尾页，两轮最多22次页请求，仍受包含重试的64请求/300秒总预算限制。超过行数、时间、内存或源不稳定立即拒绝发布；本轮隔离时钟不能外推正式网络耗时。P3已有739实际来源日、每层4278673行，缺口2023-11-22保持；本轮不会重生成历史文件。

隔离验证使用现有项目.venv、fake source/clock、临时Lake与SQLite instance；完整受保护catalog/static、其他已接入四表及P2回归、隔离Definitions、Ruff和文档完整性门禁必须通过。正式物理只读抽验一个既有日期，不能当作正式job运行验收。旧报告不改。正式instance/PG/event/分区、Lake与staging control写入、reload、sensor启用、pool配置及Tushare请求均为0。

Dagster依据：[asset metadata](https://docs.dagster.io/guides/build/assets/metadata-and-tags)、[partitioned blocking checks](https://docs.dagster.io/guides/test/asset-checks)、[dynamic partitions](https://docs.dagster.io/guides/build/partitions-and-backfills/partitioning-assets)。复用现有项目版本已使用的API，并以隔离原生执行确认，不安装/升级依赖。执行后追加实测结果；P4整体开放、P5未进入。


### 49.3 接入验收完成，正式登记未进入

moneyflow_dc的两层资产、两job、两条分区blocking check及专属cn_a_moneyflow_dc_trade_days已经接入。catalog新增两条物理文件合同与两个分区模型，使用既有15字段schema；name_mapping标注东财个股。共享daily publisher只新增固定moneyflow_dc允许项，原三表消费者与拒绝未知来源边界保持。完整catalog消费者测试同步补入这两个实际资产，受保护启动器只新增三份定义源码到精确只读清单，不放宽正式资源或网络权限。

| 验收 | 当前实际结果 |
| --- | --- |
| 独立原生定义/job/check | 39项通过；job仅选择自身一层，两个checks归属同日，原生target的storage_id/run_id/timestamp精确匹配物化 |
| 存档真实源行完整读回 | 2026-09-30的6024行，两轮分页8请求，第二轮倒序仍一致；Raw/Silver各6024行，15字段全值一致、reject0；SZ3154/SH2522/BJ348，未裁剪市场 |
| 单位、身份、缺值 | 金额万元，源net_amount不按分项重算，NULL名称和数值、负值保留；同名异码允许，同码异名拒绝，错日期/空代码/缺字段/板块多余字段/不稳定源阻断 |
| Raw到Silver门禁及恢复 | 无绿Raw、其他日期、过期或失败check、物理hash变化不生成Silver；字段差异check失败。两层replace后退出、意图后取消续跑、幂等修订及异源receipt隔离均通过 |
| 原链回归 | 原四表P4定义与七表P2候选测试共683项通过，89.80秒；moneyflow_dc原P2保留113项精度/20000行/22请求/分页/时间/取消/预算验证 |
| 完整受保护门禁 | catalog12项/504子断言及static113项通过，全部原生resource gate和denied区域不变；隔离完整Definitions加载通过，改动文件Ruff及全DG致命错误检查通过 |
| 正式物理只读 | 同日两文件各6024行/6024唯一键，15字段Raw/Silver保真，P3原hash和bytes匹配；0.2482秒，写前后hash不变，不访问正式instance、不运行正式job或check |
| 证据稳定性 | 最终1150份DG源码/测试hash在完整门禁期间不变，原49份资金流报告逐字保留；CodeGraph根索引同步及impact复核完成 |

存档样本两个job用fake source/clock、临时Lake和native SQLite执行1.0224秒，不把它说成真实盘后请求性能或正式日更验收。正式物理Raw=70fda8fd7a63552c3b5d5ea99e48cf1583ed5fc207f9a21f85e68da7f72afad4、Silver=ac089a2ddd393bce9429e38d0ca5daab80a03d022418c66fd5e77515f91714f2，分别406655/406631字节，与P3原样本证明相同。历史739日全范围的P4登记尚未执行，不用单日抽验推断全量event ready。

初轮测试有一项把重复身份reason误写为duplicate_identity，既有审计实际按file_count_date_or_key拒绝；测试对齐既有合同后39项全部通过。初轮catalog发现显式消费者清单未包含两个新资产（146对144）；补齐真实资产后完整12项/504子断言通过，未减少测试或放宽断言。受保护启动器的独立macOS沙箱不能在工具沙箱内嵌套启动，按工具提权运行原有拒绝策略通过，无业务操作或安装权限扩展。

[本轮报告](../../reports/moneyflow_p4_dc_evidence_20261012.json)归档源样本、原生job/check、物理只读、源码/旧报告hash和门禁证明。无Prod合同、Web/API或依赖矩阵变更，无新增配置、源请求、正式Lake/staging control/PG/event/分区写入，无reload、sensor启用、pool配置或正式job执行。上轮收尾提交4486b08f未推送，本轮新增接入修改未提交。

本切片已关闭，P4整体保持开放、P5未进入。下一切片接本表三个默认STOPPED sensor、专属file/event readiness和739历史来源日的有界只读预演；仍沿22:00登记当日分区、最近10日期和单tick单run口径。之后再开发登记执行器及两日/全量冻结清单，正式执行按精确阶段清单批准。


<a id="moneyflow-dc-automation"></a>

## 50. P4东财个股sensor、就绪判断及739日只读预演（2026-10-12）

### 50.1 本轮授权、命名与硬口径

管理员要求先提交上一切片，再继续本表三个STOPPED sensor、就绪判断和739历史来源日只读预演。资产切片16个文件已提交0e432a94，未推送。本轮沿§6/§14/§28/§49及新增DG模板7A，新增固定STOCK_DC_MONEYFLOW_AUTOMATION、三个sensor、独立readiness/preview薄入口与测试；原方案和LLD先落本节，再编码。正式登记执行器、两日/全量冻结APPLY清单留到下一切片，本轮不触发正式job/sensor evaluation，不reload、启用、改pool、注册分区或补event。

| 硬口径 | 实现与正反验收 |
| --- | --- |
| 每源独立身份、默认STOPPED、sensor不请求源 | sensors/moneyflow_dc_sensor.py：cn_a_moneyflow_dc_trade_day_sensor、raw_tushare_moneyflow_dc_update_job_sensor、silver_moneyflow_dc_update_job_sensor；间隔600秒、resources只有lake_root/duckdb，定义与Source调用次数反例 |
| 标签统一且为静态分类 | build_sensor_tags：quote_data / partition / partition_registration，quote_data / raw / asset_update，quote_data / silver / asset_update；同步治理/拓扑HTML与完整static清单 |
| 上海22:00登记当天，最多再补一历史漏日 | 复用register_moneyflow_trade_days，固定cn_a_moneyflow_dc_trade_days，history_start=2023-09-11；22点前/假日/起点前/异源分区反例，输出SensorResult不调用写接口 |
| 更新仅最近10交易日，每tick最多一个单日job | 复用evaluate_moneyflow_update：SSE日历、2026-10-01起点、DESC LIMIT10、当日优先；active job阻断，不在热路径查739日期 |
| 最新同日物化+完整green check+物理hash才ready | asset_guards/moneyflow_dc_readiness.py封装batch_moneyflow_readiness；target storage_id/run_id/timestamp精确匹配，blocking/通过、无symlink/hash匹配，Silver绑定对应Raw hash；跨日/旧check/错hash/上游修订/超限反例 |
| cursor与有限重试独立 | dataset/layer固定身份，8KiB硬上限，原生run key为每日6次权威计数；丢cursor不重置尝试，临时错误重试，权限/字段/精度失败人工处理 |
| 历史只用实际来源日，不补缺口或拼资金值 | bootstrap/moneyflow_dc_event_preview.py复用P3冻结proof：739日期、每层4278673行、46unit、1478文件；2023-11-22缺口保留，最近20日核查date+ts_code/15字段及冻结每日行数，proof entry含row_count但不含板块scope |
| 原证明/事件不改，已有事实不匹配则拒绝 | 固定history-full-20261009、cutoff2026-09-30、cohort05dacb35cebe7deb9a581329621fc775dd86311e80b8a7810e9b47abb9b2a618；全文件/control hash、精确原生mat/check及batch集合查询；冻结文件/control/cohort、event hash/target变化反例 |
| 原consumer完整回归，无正式写路径 | 固定合同只加本表；旧四表revision/身份/metadata/文件预算保持，完整catalog/static与隔离Definitions。正式readonly adapter禁止自动DDL和事务写，仅包裹三类native读取，旧报告逐字保留 |

CodeGraph explore/impact已核查sensor、固定automation contract与batch readiness；索引对别名/属性消费者不完整，用当前代码引用补齐selector、history proof、event plan/engine、四表固定adapter和测试。新增合同保持现有class shape和旧四表revision不变；本表event_revision=stock_moneyflow_dc_history_events_v1作为独立身份，未增加正式执行adapter。Prod DatasetDefinition/request builder、Web/API/CLI及主体依赖矩阵不变。源字段、请求策略、万元单位、NULL/负值/北交所保留沿已验收P2/P4，不新增源请求。

### 50.2 性能、配置与正式只读边界

| 项目 | 成本、上限与拒绝策略 |
| --- | --- |
| 新固定预算审计 | MONEYFLOW_DC_READINESS_FILE_MAX_BYTES=4*1024*1024，唯一源码声明run_contracts/moneyflow.py，无env/Settings/数据库/运营覆盖；唯一生产消费者batch_moneyflow_readiness的固定moneyflow_dc分支，随definitions加载生效；超限返回file_hash_budget且不hash，UI/日志通过cursor reason显示 |
| 预算依据与影响 | 已实测6024行单日Raw406655B/Silver406631B，超过旧64KiB；按20000行样本比例约1.35MB/文件，4MiB为有界余量，不承诺任意字符串长度。市场/THS行业/概念仍64KiB，DC板块仍其独立4MiB，新旧预算分别正反验证 |
| 日更tick | 最多2mat+2check（limit100）+2active run（limit1）+1partition+1日历SQL，最多20文件/80MiB顺序hash，无Tushare请求；Raw提交时额外1个选中日run records及临时错误时1个failure记录读取，不称只有7次总查询；10日期fixture实测目标<2秒、cursor<2KiB，硬上限8KiB |
| 历史proof | 仅本表46已完成unit、1478文件/585570020B hash、94份cohort/progress/逐unit控制证明；最近20日做标准化全字段SQL及冻结行数核查，其余依赖P3完整schema/主键/值证明+当前hash，不逐日期重新扫描全明细 |
| 历史native读取 | 1partition+每层ceil(739/100)=8次mat+每层1次recent check=19次helper读取；单批100日期、limit100、记录截断/既有revision/target不匹配拒绝；无739日期逐日readiness循环 |
| SQL/内存/事务 | DuckDB512MB/1线程/no-spill，RSS768MiB；单unit120秒，原生PG statement_timeout10秒/default_transaction_read_only=on、should_autocreate_tables=False；预演驱动总120秒包络，无正式写事务 |
| 持久化/取消/恢复 | 只读取消每文件检查，可中断后从同一冻结事实重跑；不建正式锁、目录、plan或checkpoint。已有writer锁只用rb共享锁避免并发历史修改；报告/驱动/日志仅/tmp及仓库，不引入状态实体 |
| 实际验收 | isolated fake source/clock/native SQLite：身份、22点/假日、重试、check/hash、10日batch成本与旧链；正式739日只读预演及同事实重跑，全物理/control/旧报告hash不变，无Prod/Tushare访问 |

正式驱动工作目录lake_console/orchestrator，命令`.venv/bin/python3 -B /private/tmp/moneyflow-dc-automation-20261012/formal-preview.py`，用既有/Users/congming/.goldenshare/dagster_home/dagster.yaml的readonly native adapter，固定Lake=/Volumes/datasource/data_lake、staging=/Volumes/datasource/data_lake_staging，仅读本表两asset/check和分区。写范围只有/private/tmp日志JSON及本轮仓库报告。正式源API、分区/event/正式文件/staging control、job/sensor/reload/enable/pool全部0。

官方依据：[Dagster sensors](https://docs.dagster.io/guides/automate/sensors)、[dynamic partitions](https://docs.dagster.io/guides/build/partitions-and-backfills/partitioning-assets)。default STOPPED与run_key不是正式执行证据，当前SDK与隔离native验收决定实际语义。以下据执行结果回填，不预填通过，P4整体开放、P5未进入。


### 50.3 本切片验收通过，正式登记尚未执行

三个sensor已按独立moneyflow_dc身份接入，默认STOPPED、600秒最小间隔和quote_data静态标签通过完整定义/static校验。注册器保持上海22:00后登记当日、最多再补一历史漏日；SSE假日、22点前和2023-09-11起点前不会登记当天或越界日期。更新器只取最近10交易日、每tick至多一个单日job；sensor资源没有Tushare，Silver只消费同日最新绿Raw及对应hash。

就绪判断核对最新同日物化、SUCCEEDED/passed/blocking检查、target的storage_id/run_id/timestamp和物理文件hash，不能只凭文件存在放绿。跨数据集或层cursor、旧check、错hash、Raw修订、过大文件、饱和截断和既有event不匹配均拒绝；6次持久化run key的重试上限不因cursor丢失重置。共享合同只增加固定本表身份，旧四表revision和readiness预算不变；本表4MiB预算超限在hash前拒绝。

| 验收项 | 实际结果 |
| --- | --- |
| 新sensor/readiness/history preview测试 | 51项通过，31.22秒；包括实际来源日期不补缺口、最近20日冻结行数变化拒绝、739日19次有界读取、旧四表revision不变 |
| 原链回归 | 四表sensor/preview/可恢复事件执行器及本表已提交definition测试共381项通过，300.34秒；使用隔离Lake/staging/native SQLite及现有项目.venv |
| 十日热窗口 | 存档6024行样本复制到10个隔离日期，20个真实原生job/check；tick读取2mat+2check+2active run+1partition+1日历SQL，20文件/8132860B hash，0.0247秒，cursor570B，源请求0 |
| 739日正式只读预演 | 两遍一致：Raw/Silver各4278673行，46unit、1478文件及585570020B完整hash、94份控制证明不变；最新20来源日15字段/date+ts_code/标准化及冻结行数一致 |
| 正式预演成本 | 每遍1partition+16批mat+2check=19次native helper读，分别1.6939/0.8047秒；最长文件424480B，低于本表4MiB上限，无正式写入 |
| 正式就绪状态 | 最近10来源日独立只读判断共4次native查询，两层均file_without_materialization、ready=false；文件完整不等同历史事件已登记 |
| 待登记数量 | 739partition、Raw739+Silver739物化、最近20日/层共40checks；合计1518条event、2257个登记unit，2023-11-22不造空分区 |
| 完整受保护门禁 | catalog12项/504子断言、static113项/15批全部通过；每批resource gate、denied区域不变和退出码均通过；仅新增三份精确允许源码 |
| 完整性 | 隔离Definitions加载、改动Python Ruff、全DG致命错误、文档完整性和diff空白检查通过；最终1155份DG源码/测试hash在最终门禁期间不变，原50份报告逐字保留；CodeGraph根索引同步完成 |

[本轮证据](../../reports/moneyflow_p4_dc_sensor_event_preview_evidence_20261012.json)归档两遍正式proof、1478文件/94控制hash、native查询数、逐日冻结行数、十日窗口和完整门禁。正式PG使用只读事务、should_autocreate_tables=False；已有writer.lock只读共享打开，没有创建正式目录、锁、plan或checkpoint。正式file/control/partition/event写入、源请求、job/sensor evaluation、reload/enable/pool变更均为0。默认STOPPED是源码定义状态，不能据此声称正式workspace已加载或持久化sensor状态已复核。

隔离十日日期是合成未来日期，6024行来自既有实测归档；25毫秒不能外推实际盘后网络请求耗时或正式日更已验收。历史最新20日追加全字段SQL，其他日期依赖P3已验收证明与本轮全文件hash；不声称重新向源端逐证券查全历史。初轮测试复制时误把600秒断言改成800，修正测试后51项通过，产品间隔没有修改；临时readiness报告字段名修正后只读核验通过。

上一资产切片已提交0e432a94，未推送。本轮sensor/readiness/预演代码及文档/报告尚未提交。本切片关闭，P4整体仍开放、P5未进入。下一切片开发本表可恢复历史登记执行器、隔离两日样本和739日冻结全量执行清单；正式APPLY及sensor启用仍按精确阶段批准，不把这次只读预演当作执行授权。


<a id="moneyflow-dc-history-events"></a>

## 51. P4东财个股可恢复历史登记执行器、两日样本与739日冻结清单（2026-10-12）

### 51.1 编码前目标、依据与硬口径

上一sensor/readiness/只读预演切片16个文件已提交06a68313，未推送。管理员要求继续本表历史登记执行器、两日样本和739日全量冻结清单。本轮按§6/§14/§28/§49/§50及DG模板7A，开发固定入口、沿现行恢复协议做隔离native SQLite样本/容量验收，并从正式PG只读构造样本和全量PLAN。两日正式APPLY、本表全量正式登记及任何reload/enable/job不在本轮范围，不能把清单冻结当成正式执行。

| 硬口径 | 真实代码点与正反验证 |
| --- | --- |
| 单独本表身份、默认只读 | 新bootstrap/moneyflow_dc_event_plan.py和moneyflow_dc_events.py绑定STOCK_DC_MONEYFLOW_AUTOMATION，复用build/validate_moneyflow_event_plan与report_moneyflow_history_events；apply默认False且只接受bool，拒绝其他四表plan及错误storage/revision |
| 完整冻结事实，不补缺口 | 739个实际来源日，每层4278673行；plan固定P3 operation/cutoff/cohort、94control hash、每日期两文件hash及row_count；重建验证阻断篡改日期/行数/hash/control/instance，2023-11-22不造空日期 |
| 原生metadata与物理计数一致 | 复用_materialization/_evaluation与history_schema；15 observed_columns、row_count/source_row_count、checked_row_count与target三字段；不加入板块scope_row_counts。共享engine两处daily行数守卫加moneyflow_dc，原四表逻辑保持；假既有/源count不能复用或发布绿check |
| 只最近20来源日补check | 旧日期只登记物化；最近20日复用同日15字段/date+ts_code标准化SQL与冻结行数后才发布绿check。739日容量检查40事件，早期日期不强行日更全证券覆盖或补check |
| 逐unit持久化与恢复 | 分区100日一批、event逐条native提交；原namespace writer锁、plan/checkpoint原子保存复用，无全历史数据库事务。取消每读/写前后检查，真实子进程事件后退出/缺失checkpoint/保存失败/观察失败后按native差分续跑，幂等不重复且不删除事件 |
| 运行预算与进度 | 复用4096工作项、600秒总、120秒批、256 metadata读、100日期/批、limit100、DuckDB512MB/1线程/no-spill、RSS768MiB；当前stage/date/layer/completed/total/percent/updated_at持续输出；预算耗尽、active/writer冲突阻断 |
| 全消费者和隔离门禁 | CodeGraph explore/impact加当前引用补齐四固定adapter、plan/proof/engine/readiness/tests；新本表events测试、旧四表events及本表sensor/preview回归；受保护runner只加两个精确源码，不放宽拒绝policy，catalog/static/defs/Ruff/docs均验证 |

CodeGraph解析到共享planner的四固定入口与writer直接调用方，但对partial别名和部分测试消费者不完整；已用当前代码引用补齐所有实现方/测试。新增薄入口不改变共用函数签名、现有plan形状、旧四表revision/metadata或已冻结清单。Prod DatasetDefinition、请求builder、API/CLI、资源/资产/check/sensor/分区定义和主体依赖矩阵均不改；本表15源字段、万元/NULL/负值/北交所沿P2/P4，不新增源请求。

### 51.2 成本、配置、恢复与正式只读边界

| 项目 | 本轮测算与拒绝策略 |
| --- | --- |
| 正式范围 | 739来源日、4278673行/层、1478既有文件/585570020B；0证券枚举、0源请求/分页/Parquet生成；739partition+1478materialization+40recent checks=2257工作项/1518event，低于4096 |
| 两日样本 | 2026-09-29为6023行，09-30为6024行，共12047行/层；2分区+4物化+4check=10项/8event；隔离样本另用6023/6024归档fixture，不冒称正式执行 |
| proof与SQL | 每次build/validate重建1478文件hash及94controls，最近20日全字段标准化+冻结计数SQL；执行检查阶段另核20日，不对739日逐分区readiness。Python只编排日期/hash/事件，不读取427万行明细，spill0 |
| native只读成本 | 两日默认预检7 helper读含2active，全量21读含2active；100日批/limit100防截断。相同facts反复重构必须得到相同plan_hash，旧四表八份冻结PLAN再验证保持原hash |
| 739日隔离容量 | 早期719合成日期各1股票行，最近20日期完整6024行fixture，共121199行；临时SQLite需完成2257项/1518event，预计207 native读、17phase batch、1546次原子控制保存，全部低于既有预算。必须记录耗时/RSS/每save成本，不能外推正式PG APPLY耗时 |
| 持久化/取消 | 单事件提交即事实，逐event checkpoint最多256KiB，frozen plan最多32MiB，原子写入+fsync，100日期批最多120秒；进度/checkpoint失败保留已提交事件，续跑原native状态差分，不依据checkpoint跳过实际检查、不删除event回滚 |
| 配置与互斥 | 无新增env/Settings/DB/run config；固定STOCK_DC合同和原event预算/paths/namespace writer锁沿既有已审计消费者，旧预算/revision保持。历史登记运行与本表daily两个job互斥active guard；只读driver已有writer.lock以O_RDONLY共享锁，不新建正式锁或events目录 |
| 正式只读 | daily_basic_event_instance(writable=False)，既有本机goldenshare_dagster，强制readonly、10秒SQLtimeout、禁自动DDL；仅原storage identity、分区、mat/check和两job active查询，report(...apply=False)。只写/private/tmp日志及仓库reports两PLAN，不改正式staging control |

正式只读driver从lake_console/orchestrator运行现有`.venv/bin/python3 -B /private/tmp/moneyflow-dc-events-20261012/formal-plans.py`，固定Lake=/Volumes/datasource/data_lake、staging=/Volumes/datasource/data_lake_staging、operation=history-full-20261009、cutoff=2026-09-30、cohort=05dacb35cebe7deb9a581329621fc775dd86311e80b8a7810e9b47abb9b2a618，既有/Users/congming/.goldenshare/dagster_home/dagster.yaml readonly adapter。plan保存仓库reports，正式event目录库存/旧51份报告前后hash不变；正式源API、partition/event/file/control写入、sensor evaluation、job、reload/enable/pool/安装均0。

全量正式耗时尚未实测；临时SQLite容量和正式只读只证明本轮成本/一致性。样本以后执行后全量原plan不改，按native差分预计剩737分区+1474物化+36checks=2247项/1510event。正式APPLY前重新验证当前hash/storage/source、active状态、维护窗口、sensor未启用、空间与writer互斥；两日样本和全量分别按精确清单批准。

依据：[runless asset event](https://dagster.io/docs/api/dagster/internals#dagster.DagsterInstance.report_runless_asset_event)、[dynamic partitions](https://dagster.io/docs/guides/build/partitions-and-backfills/partitioning-assets)、[asset checks](https://dagster.io/docs/guides/test/asset-checks)。原生事件不归属于run，沿已批准直写补录模式，不称Dagster backfill；本地当前SDK隔离持久化/target读回决定实际行为。下面在验收后回填，P4整体开放、P5未进入。


### 51.3 执行器、两日隔离样本及739日容量验收通过

moneyflow_dc_event_plan.py与moneyflow_dc_events.py仅绑定STOCK_DC_MONEYFLOW_AUTOMATION，复用原build/validate/report主链，不复制锁、checkpoint、原子写入或事件机制。共享engine的两处每日行数守卫增加moneyflow_dc：既有物化的row_count/source_row_count和检查的checked_row_count必须匹配冻结每日行数；检查阶段全字段SQL返回行数必须相等。原四表metadata、plan形状、revision与预算保持；本表15个observed_columns没有板块分类字段。

| 验收项 | 实际结果 |
| --- | --- |
| 本表执行器与恢复 | 49项通过，74.04秒；默认只读、精确身份/预算/日期反例、取消及最终读时取消、子进程实际退出47、checkpoint丢失/伪造/保存失败、观察失败、幂等重放均通过 |
| 每日行数与metadata | 隔离两日6023/6024行，共12047行/层、10项/8event；四物化/四检查15字段、source/checked行数及target storage_id/run_id/timestamp一致，无scope_row_counts；四ready、reject0，重放新增0 |
| 反向边界 | 重算hash仍造假行数、错误native物化/source/check计数、错上游hash、失败/旧check、饱和记录、异instance/control/file、active/writer冲突、非bool apply和其他四表清单均拒绝，不覆盖既有event |
| 739日期容量 | 临时SQLite完成739分区+1478物化+最近20日40检查=2257项/1518event；719个合成日期各1股票行、最近20日期完整6024行归档，共121199行；旧日期无check，来源/Parquet不改、幂等重放不重复 |
| 容量实测成本 | 最终运行8.8395秒，207次helper读，batch最大100；峰值RSS640630784B（约611MiB），低于768MiB；1546次原子控制保存共0.6088秒、最慢8.527ms |
| 原链回归 | 原四表events与本表sensor/preview共233项通过，236.25秒；旧四表八份正式冻结清单重建验证通过且hash不变 |
| 完整受保护门禁 | catalog12项/504子断言、static113项/15批通过；17批resource gate/denied区域/退出码均通过；runner只增两个精确bootstrap路径，拒绝policy与断言不放宽 |
| 完整性与稳定性 | 隔离Definitions、改动Python Ruff、全DG致命错误、文档/链接/空白门禁通过；最终1158源码/测试hash在最终门禁与只读PLAN期间相等，旧51份报告逐字保留；CodeGraph根索引同步完成 |

两日隔离样本使用既有09-30真实归档fixture复制到合成日期，首日截取6023行；用于检验不同每日计数、字段/target和幂等，不声称这些值就是正式09-29源行。正式两日清单来自原P3冻结的真实每日文件与行数。容量测试验证739日期编排/恢复及最近20日完整行规模，不把121199隔离行等同正式4278673行，也不外推临时SQLite8.8秒为正式PG APPLY耗时。

### 51.4 正式只读两日与全量冻结清单

正式PG使用既有goldenshare_dagster只读连接、10秒SQLtimeout、禁自动DDL，仅读原storage identity/分区/mat/check及两job active状态；已有writer.lock以O_RDONLY共享打开，没有创建正式锁/events目录。两PLAN从P3 operation=history-full-20261009、cutoff=2026-09-30、cohort=05dacb35cebe7deb9a581329621fc775dd86311e80b8a7810e9b47abb9b2a618重建，保存仓库reports时先完整读回校验，再原子冻结；JSON读回和再次构造相等。本表1478文件/585570020B与94控制hash保持。

| 冻结清单 | 精确范围、当前缺项与成本 | plan_hash |
| --- | --- | --- |
| [两日样本](../../reports/moneyflow_p4_dc_event_registration_sample_plan_20261012.json) | 2026-09-29为6023行、09-30为6024行，共12047行/层；2分区+4物化+4check=10项/8event；22105B，默认预检0.7806秒/7读含2active，生成/验证/重构3.5328秒 | 5624f20348a7bb103cd620a92fce765f638c2763f74fa5a46109d06aa9c0ebbb |
| [739日全量](../../reports/moneyflow_p4_dc_event_registration_full_plan_20261012.json) | 2023-09-11～2026-09-30，4278673行/层、每日2812～6106行；739分区+1478物化+40最近check=2257项/1518event；404934B，默认预检0.8694秒/21读含2active，对应全过程2.9459秒 | 5ce84b78a5f9f9960d520400e6485ff71dd78018c85efbf19b52afd71e87642c |

包括旧四表八份清单再验证，正式只读driver共9.7319秒；正式events目录文件库存前后相同。2023-11-22未进入清单，不补空记录。源请求、正式分区/event/Parquet/staging control写入、job/sensor evaluation、reload/enable/pool/安装全部0。两日和全量APPLY均未执行，不能把文件完整或预检通过说成已登记。样本正式成功后全量计划hash保持，根据native差分预计剩737分区+1474物化+36checks=2247工作项/1510event。

默认只读样本预检入口（lake_console/orchestrator，现有项目.venv，禁同步/下载）：

```python
import json
from pathlib import Path
from orchestrator.defs.bootstrap.daily_basic_event_instance import daily_basic_event_instance
from orchestrator.defs.bootstrap.moneyflow_dc_events import report_stock_moneyflow_dc_history_events
plan = json.loads(Path('../reports/moneyflow_p4_dc_event_registration_sample_plan_20261012.json').read_text())
assert plan['plan_hash'] == '5624f20348a7bb103cd620a92fce765f638c2763f74fa5a46109d06aa9c0ebbb'
with daily_basic_event_instance() as instance:
    print(report_stock_moneyflow_dc_history_events(instance=instance, plan=plan))
```

### 51.5 计划对账与下一阶段准入

固定身份/默认只读由两个薄入口、实际storage/hash重建与四表交叉负例验证；每日计数/15字段由冻证明、共享SQL守卫、metadata/target及native错误计数反例验证；批次和最近20日检查由739容量及207读验证；取消/退出/观测失败与幂等由native SQLite持久化和真实子进程验证；正式范围/文件/控制事实由只读PG预检及两份冻结PLAN、旧八份清单再验证证明。所有硬口径完成，无Prod合同、API/CLI、主系统依赖矩阵、资源/资产/分区或日更合同改动，无新增配置。

[本轮验收报告](../../reports/moneyflow_p4_dc_event_registration_evidence_20261012.json)保留完整代码快照、隔离容量/样本、原生门禁和正式只读proof/plan证据。上一切片已提交06a68313，未推送；本轮新执行器、测试、文档和三份报告尚未提交，其他任务修改保留。

本开发切片关闭，整个P4开放、P5未进入。下一阶段为按冻结两日样本清单获批后正式登记：写前核验本表三个sensor持久化状态未启用、两job无active、维护窗口、writer互斥、当前源码/storage/hash及staging空闲大于32MiB；样本必须读回4mat/4check的partition/target/source与checked计数、四readiness和幂等重放。样本批准不包含全量、reload、sensor启用、pool或日更job；样本验收后再独立推进同一739日全量清单。


<a id="moneyflow-dc-formal-sample"></a>

## 52. P4东财个股两日正式样本登记（2026-10-12）

### 52.1 执行前清单与边界

管理员明确批准“按冻结两日清单执行，继续推进 moneyflow_dc 的正式样本登记和读回验收”。先将§51执行器、测试及两份冻结清单等10个任务文件提交为9f61abea，未推送；其他工作区修改保留。本轮不修改产品代码，目标是验证正式PG中历史文件的登记及就绪状态，沿用§51的固定adapter和共享可恢复执行器，不改变API、CLI、配置、依赖矩阵。

固定输入为[两日清单](../../reports/moneyflow_p4_dc_event_registration_sample_plan_20261012.json)，2026-09-29每层6023行、09-30每层6024行，合计每层12047行。plan_hash=5624f20348a7bb103cd620a92fce765f638c2763f74fa5a46109d06aa9c0ebbb，文件SHA256=ed911805fbfbc5dfe6deb8ffc00c3d97aaf860357d0d8c900dd43c5685a142c8。operation=history-full-20261009、cutoff=2026-09-30、cohort=05dacb35cebe7deb9a581329621fc775dd86311e80b8a7810e9b47abb9b2a618均不变。写入上限为cn_a_moneyflow_dc_trade_days的2键、raw_tushare_moneyflow_dc和silver_moneyflow_dc的4物化，以及raw_tushare_moneyflow_dc_file_contract_check和silver_moneyflow_dc_standardization_check的4条blocking检查，共10项/8事件。临时驱动对两个写API额外限制为这两日和本表身份。

工作目录为/Users/congming/github/goldenshare/lake_console/orchestrator。只读预检完整命令为`.venv/bin/python3 -B /private/tmp/moneyflow-dc-formal-sample-20261012/run.py`；获准正式样本命令为`.venv/bin/python3 -B /private/tmp/moneyflow-dc-formal-sample-20261012/run.py --apply`，包含同清单幂等重放和读回。现有项目venv启动干净子进程，HOME位于临时目录，禁止环境自动同步、下载或安装。native adapter显式读取/Users/congming/.goldenshare/dagster_home/dagster.yaml，只连接既有本机goldenshare_dagster PG、关闭自动DDL；默认只读，仅两日APPLY及其重放使用writable=True，不加载scheduler/launcher。

| 门禁 | 本轮核验及失败行为 |
| --- | --- |
| 维护与身份 | 三个本表sensor导入默认STOPPED且native持久状态未启用；两个job无active；已存在writer.lock独占；1158份已验收源码/测试及实际导入源码hash一致。未核验code-location服务器源码，不把直接helper执行当成已reload。 |
| 文件与空间 | 既有正式Lake与staging根、同设备、非根symlink、staging空闲大于32MiB；94份冻结来源控制和1478个本表文件完整hash一致；已有四表物理证明、历史事件控制和55份既有报告保持。 |
| 有界成本 | 单SQL10秒、100日期/批、600秒helper总预算、120秒单批、256次helper native读取、RSS768MiB；DuckDB512MB/1线程/no-spill。临时驱动120秒上限；额外维护、四表原生读回和hash核验另行计量，不混同helper读预算。 |
| 正式写范围 | 只写本两日分区/8事件，以及既有staging/moneyflow/history-full-20261009/events/本样本plan_hash/plan.json和逐项checkpoint、既有writer锁；报告和进度写仓库reports或/private/tmp。正式Parquet、来源、job、sensor、pool、reload均无写入。 |
| 恢复与验收 | 分区批/单事件为提交unit；逐项原子checkpoint，取消或失败保留已提交事实，按同hash续跑；不手改checkpoint或删除事件。写后4物化/4检查逐条核对日期、15字段、行数、cohort/plan/file/upstream hash与storage_id/run_id/timestamp target，四readiness均须通过。同清单重放须0新增，旧四表原生事实身份不变。 |

全量清单只做差分只读预演，不执行全量APPLY。正式执行结果在以下追加，执行前不预填通过。依据已核对当前代码及CodeGraph的report_moneyflow_history_events、read_stock_moneyflow_dc_event_state、batch_stock_moneyflow_dc_readiness；官方[runless API](https://docs.dagster.io/api/dagster/internals#dagster.DagsterInstance.report_runless_asset_event)、[分区](https://docs.dagster.io/guides/build/partitions-and-backfills)、[checks](https://docs.dagster.io/guides/test/asset-checks)与现有SDK语义保持一致。


### 52.2 正式登记与读回结果

执行成功，实际新增2分区、4物化、4检查，10/10项完成，checkpoint为complete/100%。两日每层行数分别6023、6024，与冻结来源及检查计数一致；每条物化记录15个真实业务字段，没有板块scope字段。Raw/Silver物化ID分别为09-29的7452309/7452310、09-30的7452311/7452312。四条native检查均SUCCEEDED、passed=True、blocking=True，日期及storage_id/run_id/timestamp精确target与对应物化一致；file/cohort/checkpoint/plan/cutoff及Silver raw_sha256均读回相符。四个batch readiness结果均ready。

正式首次APPLY实测2.7752秒、53次helper native读、60条单调进度，整个驱动峰值RSS428621824B（408.8MiB）；同清单真实重放2.4057秒/53读，0新增键、0新增事件。重放前后物化ID、时间、check target及计数完全相同。逐项checkpoint用于恢复观察，原生持久化事实仍是续跑依据。本轮没有真实取消动作；取消/失败/退出恢复由§51隔离回归覆盖，不能把本次成功重放说成正式取消恢复演练。

三个本表sensor在native的106份记录中均没有持久化记录，当前源码导入默认STOPPED；这证明未发现启用记录，不证明正式code location已加载三个定义。本轮未reload或evaluate sensor；前后全sensor状态inventory hash一致。两个本表job各批active guard通过，既有writer锁独占。正式Lake1478个本表文件及94份来源控制与冻结证明一致；连同旧四表共6978份物理/控制文件hash保持，旧16份历史事件plan/checkpoint保持，55份既有仓库资金流报告逐字保持，1158份源码/测试及83份实际加载源码保持。旧四表全部原生分区/物化/check target身份读回一致，正式数据和其他任务工作区修改保留。

完整证据见[两日正式样本验收](../../reports/moneyflow_p4_dc_event_registration_formal_sample_evidence_20261012.json)。本轮文件变化只有本LLD、原接入方案及该新报告，未改变产品代码、API/CLI/配置或依赖边界。正式动作只有上述2键/8事件及本样本staging计划/checkpoint；来源请求、Parquet写入、job、sensor变更、pool配置、安装和reload均为0。

### 52.3 全量差分与下一阶段

[原739日冻结全量清单](../../reports/moneyflow_p4_dc_event_registration_full_plan_20261012.json)的plan_hash=5ce84b78a5f9f9960d520400e6485ff71dd78018c85efbf19b52afd71e87642c及文件SHA256保持不变。样本后正式只读预演0.8401秒/21次helper native读，确认已完成10项，剩737分区、1474物化、最近20来源日中余下18日的36检查，共2247项/1510事件。全量未执行；下一阶段按原冻结清单独立批准并重新核验维护/源码/物理证明后执行，保留本样本原生身份与检查target。全量PG耗时尚未经真实APPLY测量，不能将样本耗时直接外推承诺。

本两日正式样本阶段关闭；moneyflow_dc全量登记、整个P4和P5真实日更仍未关闭。硬口径已对账：精确身份/范围由冻结hash和固定adapter及临时写白名单保证，维护由native查询/active guard/writer锁保证，文件由冻结hash和现行DuckDB SQL保证，检查关联由native逐条读回保证，就绪及幂等由四readiness和0新增真实重放保证。无需管理员重新拍板本次已批准的两日范围。


<a id="moneyflow-dc-formal-full"></a>

## 53. P4东财个股739日全量历史登记（2026-10-12）

### 53.1 明确授权、固定清单与执行约束

管理员明确批准“按冻结全量清单执行，继续推进 moneyflow_dc 的全量历史登记和收尾”。本轮先将§52两日样本的两份文档及验收报告提交为e33a9c92，未推送，其他任务工作区修改保留。本轮只完成本表P4历史登记，不改产品代码、API/CLI、配置、资源或主体依赖矩阵；沿用已验收固定stock DC adapter和共享执行器。CodeGraph已复核report_moneyflow_history_events的调用链、native状态读取、逐事件提交/checkpoint、检查SQL和恢复边界，源码1158文件须仍匹配§51验收，实际导入源码须同时匹配e33a9c92提交。

[原739日冻结全量清单](../../reports/moneyflow_p4_dc_event_registration_full_plan_20261012.json)保持plan_hash=5ce84b78a5f9f9960d520400e6485ff71dd78018c85efbf19b52afd71e87642c、文件SHA256=5eb49184a8cb6089cdab5b0600405e7ad28bb3cbfe9ffd7cbbbfa362575d5987。实际来源日2023-09-11～2026-09-30，每层4278673行，1478个Parquet文件/585570020B，94份来源控制；2023-11-22缺口保留。operation=history-full-20261009、cutoff=2026-09-30、cohort=05dacb35cebe7deb9a581329621fc775dd86311e80b8a7810e9b47abb9b2a618不变。全量总2257项，原样复用两日样本10项，只新增737个cn_a_moneyflow_dc_trade_days键、raw_tushare_moneyflow_dc和silver_moneyflow_dc的1474物化，以及最近20实际来源日中的36条对应blocking check，总2247项/1510事件；不额外造日期或更早check。

工作目录/Users/congming/github/goldenshare/lake_console/orchestrator，完整只读预检命令`.venv/bin/python3 -B /private/tmp/moneyflow-dc-full-20261012/run.py`；已获准正式全量命令`.venv/bin/python3 -B /private/tmp/moneyflow-dc-full-20261012/run.py --apply`，含同清单真实幂等重放及读回。现有项目venv/干净HOME、禁止下载同步安装；native adapter显式读取/Users/congming/.goldenshare/dagster_home/dagster.yaml对应的既有本机PG goldenshare_dagster，自动DDL关闭，默认read-only，仅全量APPLY及重放writable=True。临时写白名单限定本表冻结日期、分区/asset/check身份和full plan_hash，禁止重写样本两日事件。

| 门禁/成本项 | 实施和拒绝口径 |
| --- | --- |
| 维护和身份 | 三个本表sensor无启用持久状态，源码默认STOPPED；两job每批无active；已有writer锁可独占、取得锁后再次验证；源码、同一instance storage身份、冻结计划及文件hash一致。任一冲突停止保留事实，不切换分支或环境。 |
| 读取及来源 | helper21读预检，全量协议207次native元数据读已隔离验证；另读取维护状态、原四表有界native身份和本表集合/metadata；全1478文件及94控制hash与P3相符，深SQL限定最近20来源日，非739日逐日深扫。来源请求/分页0，无新业务行或Parquet文件。 |
| 时间、内存及空间 | 100日期/批、4096工作项、600秒helper总、120秒unit、256次helper native读、SQL10秒、RSS768MiB；DuckDB512MB/1线程/no-spill。staging既有、同设备、根非symlink、空闲大于32MiB；驱动660秒上限。真实全量耗时执行后记录，不以两日样本外推SLA。 |
| 写入和事务 | 单事件持久化/分区100日批，逐项原子checkpoint，无全历史事务。只写批准分区/event，以及staging/moneyflow/history-full-20261009/events/本全量plan_hash/plan.json、checkpoint和既有锁；进度逐项写/tmp并flush/fsync，报告写仓库。正式Lake只读，无Prod/Tushare、job、sensor evaluation/启用、pool或reload。 |
| 取消/失败与续跑 | 每批/读/事件前后既有cancel/time/RSS检查。中断保留native已提交unit和checkpoint，按原清单原hash幂等续跑；不删除事件、不手改checkpoint、不重建文件。观测回调失败不回滚已提交事实。 |
| 集合及metadata验收 | 核对739分区/1478物化/40最近check齐全、每日row/source/checked行数与15字段，cohort/file/checkpoint/cutoff/plan及Silver raw hash匹配；check partition和storage_id/run_id/timestamp target精确匹配。样本原生身份和原plan/checkpoint保持，旧四表身份保持。 |
| 有界就绪与幂等 | 最近5来源日09-23/24/28/29/30两层共10个readiness须ready；不做全历史逐日readiness。全量真实重放新增必须0，1478物化和40检查自身ID/timestamp/target前后不变。 |

原56份仓库资金流报告/清单、旧16份其他四表历史事件控制、本表样本2份event控制，以及6978份冻结物理/control文件保持。隔离正反测试与受保护门禁沿用§51且必须hash不变；本轮用正式读回验收批准动作，不拿正式资源做测试或故障注入。执行结果以下追加，不预填通过。


### 53.2 全量登记、验收和重放通过

上轮获批全量命令在聊天中断后继续运行，并正常退出，退出码0。没有重新启动全量APPLY；本轮先读回原进程完成结果，再单独执行无写入的复核。原冻结计划和实际完成事实如下：

| 验收项 | 正式结果 |
| --- | --- |
| 准入差集 | 已完成样本10项，缺737分区/1474物化/36检查；helper1.3279秒/21读，只读驱动4.2620秒 |
| 首次全量登记 | 2257/2257项完成，新增737分区/1474物化/36检查；27.5267秒/207次helper native读 |
| 聚合读回 | 739分区、1478物化、40最近检查齐全，缺口均0；Raw/Silver每层累计4278673行，各日row/source计数均匹配冻结清单 |
| metadata | 每条物化15个observed_columns，没有板块scope；cohort/file/checkpoint/cutoff/plan及Silver raw_sha256相符，样本仍用原sample plan_hash |
| 原生检查 | 最近20实际来源日的40条SUCCEEDED/passed/blocking，日期、checked计数、file/plan hash与精确storage_id/run_id/timestamp target正确 |
| 有界就绪 | 最近5来源日09-23/24/28/29/30，两层10个readiness全部ready；未逐日深扫739日readiness |
| 同全量清单重放 | 6.6044秒/207读，0新增键/事件；1478物化的ID/timestamp及40检查自身record ID/event timestamp、target与metadata保持 |
| 样本保留 | 两日原4物化/4检查自身身份与target不变，原样本plan和checkpoint未改；checkpoint SHA256=c8bbb5672c24af46b2ad77ebcdafce3cdb1c21a2030ebaab82e480635adc77f1 |
| 进度及成本 | 首次APPLY1723条真实进度，完成量单调；最终checkpoint complete/2257/100%。整个原驱动44.1049秒，峰值RSS391086080B（373.0MiB），staging空闲2928859779072B，未触发预算拒绝 |
| 恢复后只读复核 | 另开只读进程，helper1.1942秒/21读；整个复核3.5327秒，正式写入0。2257项齐全，原生身份/target/metadata与原APPLY后一致，10 readiness仍ready，full plan/checkpoint相符 |

207为helper预算内元数据读，不含写API内部SQL、来源proof hash/SQL、维护状态和额外native读回，不当作总PG SQL次数。27.53秒是这次精确范围的实测，非未来规模SLA。正式源文件没有重写；1478文件/585570020B与94来源控制保持P3证明，最近20来源日按原SQL/check语义核验，没有把739日期重新全部做标准化深核。更早日期保留物理和物化证明，不声称已有green check/event ready；2023-11-22历史缺口仍保留。

所有原四表native分区、物化ID/timestamp和check精确target前后一致；6978份冻结物理/control、56份旧仓库报告、旧16份四表event控制以及本表样本2份event控制保持。正式events目录只新增本full plan_hash的plan.json和checkpoint.json。三个本表sensor在106份native记录中仍无启用持久状态，当前源码默认STOPPED；两job active guard通过，前后sensor状态库存一致。68份相关源码和83份实际加载源码匹配已提交e33a9c92及验收hash，1158份DG源码/测试快照不变，未重复运行源码未变的隔离产品门禁。

只读复核的临时比较器起初将内存tuple与已保存JSON数组直接比较，造成旧四表比较断言误报；按JSON表示归一化后同一只读核验通过，失败日志保留在证据中。没有修改产品代码、事件或控制文件来规避问题。聊天中断不等同于正式执行取消；本轮没有在正式资源做故障注入，取消/退出/失败续跑能力仍由§51隔离回归证明。

完整原执行、恢复只读复核、逐日原生计数/身份、check target、样本保留及驱动/日志hash归档于[全量历史登记验收报告](../../reports/moneyflow_p4_dc_event_registration_formal_full_evidence_20261012.json)。本轮只变更两份原方案文档和该新报告，尚未提交；前一两日样本收尾已提交e33a9c92，未推送，其他任务工作区修改保留。

### 53.3 本表历史接入收尾与后续

**moneyflow_dc的P4全量历史登记及本表历史接入阶段关闭。** 独立Raw/Silver资产、checks、jobs、catalog、默认STOPPED sensor/readiness、只读预演、可恢复执行器、两日与全量正式登记均已分别验收。硬口径落点：固定身份和全量范围由原清单hash/adapter/临时写白名单保证；来源真实范围由P3冻结证明保证；逐日行数/15字段及检查关联由native读回与SQL保证；恢复边界由逐项checkpoint、原生事实为准和0新增真实重放保证；性能由207读/27.53秒/373MiB实际结果保证本次范围合格。

整个P4仍开放，P5真实日更未进入。下一独立开发切片按原顺序推进moneyflow_ths的P4接入，先按原模板审计其已验收P2/P3证据及当前消费者，列出资产/check/job/catalog的范围和门禁后实施。本轮不进入下一表，不reload、启用sensor、调整pool或执行正式job，不改变22:00日更设计；这些后续动作按各自阶段推进。


<a id="moneyflow-ths-p4-definitions"></a>

## 54. P4同花顺个股独立定义接入（2026-10-12）

### 54.1 开发目标、范围与依据

moneyflow_dc全量历史登记收尾三份文件已提交fea34b23，未推送。本轮按管理员指令推进moneyflow_ths的P4第一片：独立Raw/Silver资产、两条blocking checks、两job、专属动态分区和catalog。依据本LLD§6逐表7A卡、§15真实源验收、§28历史物理验收、原方案及现行数据集接入模板。sensor、readiness扩展、历史预演及登记执行器分后续片验收；本轮正式执行写入不在范围内。

CodeGraph explore核查相邻个股资产及共享日更入口，impact分析update_daily_moneyflow_raw；索引对别名消费者覆盖不足，直接当前代码补核四个daily资产、候选/请求/检查、测试、catalog和Definitions加载。P2已有13字段固定schema、单日分页及SQL标准化实现；本轮只给daily publisher增加固定moneyflow_ths允许项。原定义测试中尚未接入THS的负例同步移除，未知源/未接入moneyflow/异源receipt拒绝保留。没有Prod DatasetDefinition/ExecutionPlan、API或前端消费者改变，不改变主体依赖矩阵，不新增旧实现兼容路径。

### 54.2 硬口径、落点与验证预算

| 硬口径 | 实现落点 | 正向与反例验证 |
| --- | --- | --- |
| 一个源一个数据集，两层两job/check，专属分区 | assets/checks/jobs/moneyflow_ths.py、partitions、moneyflow check names、catalog/name_mapping | 完整Definitions/catalog；单job只执行本层；分区和检查归属本表，不混合DC或板块 |
| 13字段、日期+股票代码主键，名称可空，证券不裁剪 | 既有THS schema/daily request/候选/check；新定义metadata | 存档实测5215行全字段读回；SH/SZ保留，构造BJ允许；同名异码合法，同码异名、空码、错日、缺/多字段拒绝 |
| latest不改名，net_d5_amount保留源值；金额万元、NULL/负值不重算 | 既有13字段schema、SQL Raw/Silver标准化 | latest与5日净额逐值对账；构造源净额不等于分项和；DC close字段替换及关键字段篡改拒绝 |
| 单日完整结果，两轮稳定、明确fields，Silver不请求源 | 既有daily collector/publisher；专属资产/check | 仅trade_date/limit/offset，2000整页查空尾页，乱序通过、源值变化/空源拒绝；同日最新绿Raw与匹配hash才能写Silver |
| 每文件原子提升、checkpoint可恢复、其他源隔离 | 既有writer锁、run候选、receipt、publication；按dataset命名空间 | replace后退出、意图后取消、幂等重放和修订；异源receipt不复用、未知来源I/O前拒绝 |

配置审计：本轮没有新增配置。复用run_contracts/moneyflow.py的writer pool与2000页、20000行/轮、64请求（含重试）、300秒、两轮60秒间隔、DuckDB512MB/1线程/无spill和RSS768MiB；路径来自paths.py正式Lake及staging常量。消费者为现行daily collector、candidate/audit/publisher及本表资产/check，预算由定义测试和原P2负例共同验证。新增分区/check名是固定身份，不是运营开关；生效依现有Definitions loader，正式reload另阶段处理。

| 成本与边界 | 本片方案 |
| --- | --- |
| 执行unit/对象/分区 | 一个完整来源日期，不按代码或市场展开；隔离2个资产/2文件，正式只读抽验1日期；历史431日、每层2191645行沿P3，不重生成或逐日深扫 |
| 请求/分页/行数 | 存档2026-09-30实测5215行，每轮3页，两轮6请求；每轮上限20000行，整页空尾页两轮22请求，仍受64次含重试总上限限制 |
| 扫描/写量/磁盘 | 两轮逐页落候选，SQL双向全字段比较、Silver仅日期转换；§6原候选样本Raw339557B/Silver339533B为既有预算参考；正式P3文件与隔离执行结果以本轮实测为准；512MB单线程无spill，run临时目录；正式空间和文件不改 |
| 提交/失败恢复 | 每文件校验后同文件系统os.replace、checkpoint持久化，无全历史DB事务；失败重跑本日候选或本文件，取消后不领取下一unit；隔离退出/续跑证据 |
| 耗时/拒绝策略 | 正式源含至少60秒稳定等待，全部请求/等待受300秒约束；隔离fake clock耗时不当网络SLA。行数、时间、内存、schema/identity/hash或稳定性超界即拒绝发布；只读单日审计30秒/RSS768MiB上限 |

验收用项目现有.venv、fake source/clock、临时Lake及native SQLite；新定义真实行fixture测试、五表原P4/七表P2回归、完整受保护catalog/static、完整Definitions、Ruff和文档完整性都必须通过。最终门禁期间源码/测试hash稳定，原56份moneyflow报告保留。正式既有文件仅只读验证schema/主键/13字段等价及P3 hash，不运行正式asset/check，不访问正式instance，不调用Tushare。正式Lake/staging control/PG/分区/events写入、reload、sensor、pool变更和安装均0。P4整体开放，P5未进入；完成后再记录实测，不能提前宣告历史登记完成。


### 54.3 独立定义验收收尾

moneyflow_ths独立Raw/Silver、两条分区blocking checks、两job和cn_a_moneyflow_ths_trade_days已接入；catalog新增两资产及两分区模型，name_mapping登记同花顺个股。共享daily publisher仅增加moneyflow_ths固定允许项；其他四个daily资产入口不改，原测试中的尚未接入THS负例移除，未知moneyflow、未知来源和路径穿越的写前拒绝仍测试。catalog实际资产清单及受保护runner只读源码清单同步新增，不放宽正式资源或网络边界。原P2字段/request/collector/writer/check算法及配置不改。

| 验收项目 | 本轮实测 |
| --- | --- |
| 新独立定义与原生job/check | 41项通过，20.43秒；job仅选本层，检查分区与materialization同日，storage_id/run_id/timestamp精确target相符 |
| 存档真实5215行 | 2026-09-30两轮分页各3请求，offset0/2000/4000，第二轮倒序；Raw/Silver各5215行、13字段全值一致、reject0；SH2316/SZ2899，没有凭其他源补BJ；构造BJ源代码可正常保留 |
| THS字段/单位/身份 | latest不改名，源net_amount/net_d5_amount不按分项或日净额重算；万元/NULL/负值保留。同名异码允许，同码异名拒绝；DC close替换、缺/多字段、空码、错日、空源、两轮d5变化都阻断 |
| 上游及恢复门禁 | 同日最新绿Raw和hash才可生成Silver；无Raw、异日、旧/失败检查、物理hash变化拒绝。Silver的latest/d5/net字段修改检查失败；replace后退出、意图后取消续跑、幂等修订及异源receipt隔离通过 |
| 原链完整回归 | 已接入五表P4定义与七表P2共716项通过，104.79秒；包括THS原P2精度、分页、20000行/22请求、重试/时间/内存/取消负例；原MCP样本没有重新请求 |
| 完整受保护/加载门禁 | catalog12项/510子断言、static113项通过，原生resource gate通过，denied区域不变；隔离完整Definitions加载、14份改动源码Ruff及全DG致命检查通过 |
| 正式既有文件只读 | 2026-09-30两文件各5215行/唯一键，Raw/Silver13字段保真；0.2425秒/RSS163168256B，P3原hash/bytes一致，前后未改变；不访问正式instance或执行正式job/check |
| 证据与影响 | 最终1162份DG源码/测试hash在完整门禁期间及报告归档时不变；56份旧moneyflow报告逐字保留；根CodeGraph sync/status已确认最新。Prod合同、API/前端和主体依赖矩阵不变 |

存档样本两job实际执行0.8763秒，使用fake source/clock和隔离SQLite，不能作为真实盘后请求耗时或日更验收。正式P3 Raw336371B、Silver336347B，hash分别d68f42062195bf7a7f74bc794f74a56c0f6814c9f4a8700a4f8fe7fe9db32775、b40f28495e8217140aac53ef97894d1be948609260fc347bab7c3a685bf8a0b3；这是正式文件实测，与§6旧候选编码字节数不同，以P3证明和本轮读回为准，不修改历史候选记录。

完整测试、存档源全字段、原生target、正式物理只读、预算、旧报告及源码hash已归档至[本轮结构化报告](../../reports/moneyflow_p4_ths_evidence_20261012.json)。现有SDK的分区check preview和job partitions_def弃用提示保留，未升级或安装；原生分区/check归属已经实测。本轮正式Lake/staging control/instance/PG/event/分区写入、源请求、reload、sensor评估/启用、pool变更及正式job/check执行均0。隔离临时资源写入仅用于本片验收。

**本定义切片关闭，moneyflow_ths历史登记阶段未进入，P4整体开放，P5未进入。** 前轮已提交fea34b23，未推送；本轮14份源码/测试、两份方案文档和一份新报告尚未提交，其他任务文件保留。下一独立片按原方案接三个默认STOPPED sensor、专属file/event readiness与431历史来源日有界只读预演，继续沿22:00登记当日分区、最近10日期、单tick单run口径；之后再做可恢复历史执行器及两日/全量冻结清单，正式执行按准确阶段清单批准。两个历史源缺口2026-07-06/2026-07-09保留。


<a id="moneyflow-ths-automation"></a>

## 55. P4同花顺个股sensor、就绪判断及431日只读预演（2026-10-12）

### 55.1 本轮授权、命名与硬口径

管理员要求先提交上一切片，再继续本表三个STOPPED sensor、就绪判断和431历史来源日只读预演。资产切片17个文件已提交f4095071，未推送。本轮沿§6/§15/§28/§54及新增DG模板7A，新增固定STOCK_THS_MONEYFLOW_AUTOMATION、三个sensor、独立readiness/preview薄入口与测试；原方案和LLD先落本节，再编码。正式登记执行器、两日/全量冻结APPLY清单留到下一切片，本轮不触发正式job/sensor evaluation，不reload、启用、改pool、注册分区或补event。

| 硬口径 | 实现与正反验收 |
| --- | --- |
| 每源独立身份、默认STOPPED、sensor不请求源 | sensors/moneyflow_ths_sensor.py：cn_a_moneyflow_ths_trade_day_sensor、raw_tushare_moneyflow_ths_update_job_sensor、silver_moneyflow_ths_update_job_sensor；间隔600秒、resources只有lake_root/duckdb，定义与Source调用次数反例 |
| 标签统一且为静态分类 | build_sensor_tags：quote_data / partition / partition_registration，quote_data / raw / asset_update，quote_data / silver / asset_update；同步治理/拓扑HTML与完整static清单 |
| 上海22:00登记当天，最多再补一历史漏日 | 复用register_moneyflow_trade_days，固定cn_a_moneyflow_ths_trade_days，history_start=2024-12-19；22点前/假日/起点前/异源分区反例，输出SensorResult不调用写接口 |
| 更新仅最近10交易日，每tick最多一个单日job | 复用evaluate_moneyflow_update：SSE日历、2026-10-01起点、DESC LIMIT10、当日优先；active job阻断，不在热路径查431日期 |
| 最新同日物化+完整green check+物理hash才ready | asset_guards/moneyflow_ths_readiness.py封装batch_moneyflow_readiness；target storage_id/run_id/timestamp精确匹配，blocking/通过、无symlink/hash匹配，Silver绑定对应Raw hash；跨日/旧check/错hash/上游修订/超限反例 |
| cursor与有限重试独立 | dataset/layer固定身份，8KiB硬上限，原生run key为每日6次权威计数；丢cursor不重置尝试，临时错误重试，权限/字段/精度失败人工处理 |
| 历史只用实际来源日，不补缺口或拼资金值 | bootstrap/moneyflow_ths_event_preview.py复用P3冻结proof：431日期、每层2191645行、24unit、862文件；2026-07-06/07-09缺口保留，最近20日核查date+ts_code/13字段及冻结每日行数，proof entry含row_count但不含板块scope |
| 原证明/事件不改，已有事实不匹配则拒绝 | 固定history-full-20261009、cutoff2026-09-30、cohort05dacb35cebe7deb9a581329621fc775dd86311e80b8a7810e9b47abb9b2a618；全文件/control hash、精确原生mat/check及batch集合查询；冻结文件/control/cohort、event hash/target变化反例 |
| 原consumer完整回归，无正式写路径 | 固定合同只加本表；旧五表revision/身份/metadata/文件预算保持，完整catalog/static与隔离Definitions。正式readonly adapter禁止自动DDL和事务写，仅包裹三类native读取，旧报告逐字保留 |

CodeGraph explore/impact已核查sensor、固定automation contract与batch readiness；索引对别名/属性消费者不完整，用当前代码引用补齐selector、history proof、event plan/engine、五表固定adapter和测试。新增合同保持现有class shape和旧五表revision不变；本表event_revision=stock_moneyflow_ths_history_events_v1作为独立身份，未增加正式执行adapter。Prod DatasetDefinition/request builder、Web/API/CLI及主体依赖矩阵不变。源字段、请求策略、万元单位、NULL/负值/北交所保留沿已验收P2/P4，不新增源请求。

### 55.2 性能、配置与正式只读边界

| 项目 | 成本、上限与拒绝策略 |
| --- | --- |
| 新固定预算审计 | MONEYFLOW_THS_READINESS_FILE_MAX_BYTES=4*1024*1024，唯一源码声明run_contracts/moneyflow.py，无env/Settings/数据库/运营覆盖；唯一生产消费者batch_moneyflow_readiness的固定moneyflow_ths分支，随definitions加载生效；超限返回file_hash_budget且不hash，UI/日志通过cursor reason显示 |
| 预算依据与影响 | 已实测5215行单日Raw336371B/Silver336347B，超过旧64KiB；按20000行样本比例约1.29MB/文件，4MiB为有界余量，不承诺任意字符串长度。市场/THS行业/概念仍64KiB，DC板块与DC个股仍各自独立4MiB，新旧预算分别正反验证 |
| 日更tick | 最多2mat+2check（limit100）+2active run（limit1）+1partition+1日历SQL，最多20文件/80MiB顺序hash，无Tushare请求；Raw提交时额外1个选中日run records及临时错误时1个failure记录读取，不称只有7次总查询；10日期fixture实测目标<2秒、cursor<2KiB，硬上限8KiB |
| 历史proof | 仅本表24已完成unit、862文件/281281240B hash、50份cohort/progress/逐unit控制证明；最近20日做标准化全字段SQL及冻结行数核查，其余依赖P3完整schema/主键/值证明+当前hash，不逐日期重新扫描全明细 |
| 历史native读取 | 1partition+每层ceil(431/100)=5次mat+每层1次recent check=13次helper读取；单批100日期、limit100、记录截断/既有revision/target不匹配拒绝；无431日期逐日readiness循环 |
| SQL/内存/事务 | DuckDB512MB/1线程/no-spill，RSS768MiB；单unit120秒，原生PG statement_timeout10秒/default_transaction_read_only=on、should_autocreate_tables=False；预演驱动总120秒包络，无正式写事务 |
| 持久化/取消/恢复 | 只读取消每文件检查，可中断后从同一冻结事实重跑；不建正式锁、目录、plan或checkpoint。已有writer锁只用rb共享锁避免并发历史修改；报告/驱动/日志仅/tmp及仓库，不引入状态实体 |
| 实际验收 | isolated fake source/clock/native SQLite：身份、22点/假日、重试、check/hash、10日batch成本与旧链；正式431日只读预演及同事实重跑，全物理/control/旧报告hash不变，无Prod/Tushare访问 |

正式驱动工作目录lake_console/orchestrator，命令`.venv/bin/python3 -B /private/tmp/moneyflow-ths-automation-20261012/formal-preview.py`，用既有/Users/congming/.goldenshare/dagster_home/dagster.yaml的readonly native adapter，固定Lake=/Volumes/datasource/data_lake、staging=/Volumes/datasource/data_lake_staging，仅读本表两asset/check和分区。写范围只有/private/tmp日志JSON及本轮仓库报告。正式源API、分区/event/正式文件/staging control、job/sensor/reload/enable/pool全部0。

官方依据：[Dagster sensors](https://docs.dagster.io/guides/automate/sensors)、[dynamic partitions](https://docs.dagster.io/guides/build/partitions-and-backfills/partitioning-assets)。default STOPPED与run_key不是正式执行证据，当前SDK与隔离native验收决定实际语义。以下据执行结果回填，不预填通过，P4整体开放、P5未进入。


### 55.3 本切片验收收尾

三个独立sensor已接入，默认STOPPED、最小间隔600秒，静态标签和完整Definitions校验通过。上海时间22:00后优先登记当天，最多再补一个历史漏登记日；假日、22点前和2024-12-19起点前的日期按约定拒绝。更新器只看最近10交易日，每次最多提交一个单日job。sensor不请求Tushare；Silver必须对应同日最新绿Raw及其hash。

就绪判断同时核对最新同日物化、SUCCEEDED/passed/blocking检查、精确storage_id/run_id/timestamp target和文件hash。文件存在但没有物化不能放绿，旧检查或Raw修订不能误放行Silver。跨源/跨层cursor、超大文件、读取截断、冻结行数或已有事件不匹配均拒绝；每日6次原生run key重试不因丢cursor重置。共享合同只增加固定THS身份和本表4MiB预算，旧五表revision与预算不变。

| 验收项 | 实际结果 |
| --- | --- |
| 新sensor/readiness/preview | 53项通过，31.23秒；覆盖22点/假日/起点、重试、同日check/hash、异源隔离、冻结行数与源缺口不补算 |
| 原五表回归及本表定义 | 483项通过，454.0秒；五表sensor、预演、可恢复登记执行器，以及moneyflow_ths已提交定义；隔离native SQLite/Lake/staging |
| 十日热窗口 | 存档5215行样本复制到10个隔离日期，两层20个原生job/check；tick为2mat+2check+2active run+1partition+1日历SQL，顺序hash20文件/6727180B，0.0253秒、cursor575B、tick源请求0 |
| 正式全历史只读 | 两遍结果一致：431来源日，每层2191645行，24unit、862文件/281281240B及50控制hash保持；每个文件hash/bytes同时匹配P3原审计，最近20来源日13字段、date+ts_code及冻结行数核验通过 |
| 历史读取成本 | 每遍1partition+10批mat+2check=13次helper原生读取，耗时1.3089/0.6583秒；最大文件340787B，小于4MiB，未逐日深扫事件 |
| 正式十日readiness | 两层20个判断为file_without_materialization、ready=false；2mat+2check读取，没有把文件存在当作已登记 |
| 待登记清单 | 431分区、Raw431+Silver431物化、最近20来源日两层40检查：902条event、合计1333项工作；2026-07-06和2026-07-09缺口保留 |
| 完整受保护门禁 | catalog12项/510子断言、static113项/15批通过；逐批resource gate、denied区域保持及退出码核对通过；runner只新增三份精确源码条目 |
| 完整性与影响 | 隔离Definitions、改动Python Ruff及全DG致命检查通过；最终1167份DG源码/测试在完整门禁期间保持，原57份moneyflow报告逐字保留；根CodeGraph已同步。主体依赖矩阵、Prod契约和API/CLI/前端不变 |

[本轮证据](../../reports/moneyflow_p4_ths_sensor_event_preview_evidence_20261012.json)保存两遍完整proof、862物理/50控制hash、逐日冻结行数、原生查询数、十日热路径及完整门禁。正式PG使用只读事务、should_autocreate_tables=False；已有writer.lock只读共享打开，没有创建正式锁、目录、plan或checkpoint。正式file/control/partition/event写入、源请求、job/sensor evaluation、reload/enable/pool变更均0。三个STOPPED是源码默认值，不宣称正式workspace已加载或持久化状态已验收。

十日日期为合成未来日期，5215行来自既有实测归档；25毫秒不能外推正式网络请求耗时。最近20来源日追加全字段SQL，其余日期依据P3完整证明与本轮逐文件hash，未重新向Tushare请求全历史。本轮只关闭sensor、就绪判断和只读预演这一片；P4整体开放、P5未进入。上一17文件已提交f4095071未推送，本轮尚未提交。下一步开发THS可恢复历史登记执行器、隔离两日样本和431日冻结全量清单；正式登记与sensor启用仍各按精确阶段批准。THS正式执行adapter及其row_count写入/读回校验尚未在本轮接入，不能用通用engine可接受固定合同推定该阶段已经完成。


<a id="moneyflow-ths-history-events"></a>

## 56. P4同花顺个股可恢复历史登记执行器、两日样本与431日冻结清单（2026-10-12）

### 56.1 编码前目标、依据与硬口径

上一sensor/readiness/只读预演切片16个文件已提交2c23180d，未推送。管理员要求继续本表历史登记执行器、两日样本和431日全量冻结清单。本轮按§6/§15/§28/§54/§55及DG模板7A，开发固定入口、沿现行恢复协议做隔离native SQLite样本/容量验收，并从正式PG只读构造样本和全量PLAN。两日正式APPLY、本表全量正式登记及任何reload/enable/job不在本轮范围，不能把清单冻结当成正式执行。

| 硬口径 | 真实代码点与正反验证 |
| --- | --- |
| 单独本表身份、默认只读 | 新bootstrap/moneyflow_ths_event_plan.py和moneyflow_ths_events.py绑定STOCK_THS_MONEYFLOW_AUTOMATION，复用build/validate_moneyflow_event_plan与report_moneyflow_history_events；apply默认False且只接受bool，拒绝其他五表plan及错误storage/revision |
| 完整冻结事实，不补缺口 | 431个实际来源日，每层2191645行；plan固定P3 operation/cutoff/cohort、50control hash、每日期两文件hash及row_count；重建验证阻断篡改日期/行数/hash/control/instance，2026-07-06/2026-07-09不造空日期 |
| 原生metadata与物理计数一致 | 复用_materialization/_evaluation与history_schema；13 observed_columns、row_count/source_row_count、checked_row_count与target三字段；不加入板块scope_row_counts。共享engine两处daily行数守卫加moneyflow_ths，原五表逻辑保持；假既有/源count不能复用或发布绿check |
| 只最近20来源日补check | 旧日期只登记物化；最近20日复用同日13字段/date+ts_code标准化SQL与冻结行数后才发布绿check。431日容量检查40事件，早期日期不强行日更全证券覆盖或补check |
| 逐unit持久化与恢复 | 分区100日一批、event逐条native提交；原namespace writer锁、plan/checkpoint原子保存复用，无全历史数据库事务。取消每读/写前后检查，真实子进程事件后退出/缺失checkpoint/保存失败/观察失败后按native差分续跑，幂等不重复且不删除事件 |
| 运行预算与进度 | 复用4096工作项、600秒总、120秒批、256 metadata读、100日期/批、limit100、DuckDB512MB/1线程/no-spill、RSS768MiB；当前stage/date/layer/completed/total/percent/updated_at持续输出；预算耗尽、active/writer冲突阻断 |
| 全消费者和隔离门禁 | CodeGraph explore/impact加当前引用补齐五固定adapter、plan/proof/engine/readiness/tests；新本表events测试、旧五表events及本表sensor/preview回归；受保护runner只加两个精确源码，不放宽拒绝policy，catalog/static/defs/Ruff/docs均验证 |

CodeGraph解析到共享planner的五固定入口与writer直接调用方，但对partial别名和部分测试消费者不完整；已用当前代码引用补齐所有实现方/测试。新增薄入口不改变共用函数签名、现有plan形状、旧五表revision/metadata或已冻结清单。Prod DatasetDefinition、请求builder、API/CLI、资源/资产/check/sensor/分区定义和主体依赖矩阵均不改；本表13源字段、万元/NULL/负值及源证券范围沿P2/P4；latest与源net_d5_amount保持，不新增源请求。

### 56.2 成本、配置、恢复与正式只读边界

| 项目 | 本轮测算与拒绝策略 |
| --- | --- |
| 正式范围 | 431来源日、2191645行/层、862既有文件/281281240B；0证券枚举、0源请求/分页/Parquet生成；431partition+862materialization+40recent checks=1333工作项/902event，低于4096 |
| 两日样本 | 2026-09-29为5214行，09-30为5215行，共10429行/层；2分区+4物化+4check=10项/8event；隔离样本另用5214/5215归档fixture，不冒称正式执行 |
| proof与SQL | 每次build/validate重建862文件hash及50controls，最近20日全字段标准化+冻结计数SQL；执行检查阶段另核20日，不对431日逐分区readiness。Python只编排日期/hash/事件，不装载219万行明细，spill0 |
| native只读成本 | 两日默认预检7 helper读含2active，全量15读含2active；100日批/limit100防截断。相同facts反复重构必须得到相同plan_hash，旧五表十份冻结PLAN再验证保持原hash |
| 431日隔离容量 | 早期411合成日期各1股票行，最近20日期完整5215行fixture，共104711行；临时SQLite需完成1333项/902event，预计141 native读、11phase batch、921次原子控制保存，全部低于既有预算。必须记录耗时/RSS/每save成本，不能外推正式PG APPLY耗时 |
| 持久化/取消 | 单事件提交即事实，逐event checkpoint最多256KiB，frozen plan最多32MiB，原子写入+fsync，100日期批最多120秒；进度/checkpoint失败保留已提交事件，续跑原native状态差分，不依据checkpoint跳过实际检查、不删除event回滚 |
| 配置与互斥 | 无新增env/Settings/DB/run config；固定STOCK_THS合同和原event预算/paths/namespace writer锁沿既有已审计消费者，旧预算/revision保持。历史登记运行与本表daily两个job互斥active guard；只读driver已有writer.lock以O_RDONLY共享锁，不新建正式锁或events目录 |
| 正式只读 | daily_basic_event_instance(writable=False)，既有本机goldenshare_dagster，强制readonly、10秒SQLtimeout、禁自动DDL；仅原storage identity、分区、mat/check和两job active查询，report(...apply=False)。只写/private/tmp日志及仓库reports两PLAN，不改正式staging control |

正式只读driver从lake_console/orchestrator运行现有`.venv/bin/python3 -B /private/tmp/moneyflow-ths-events-20261012/formal-plans.py`，固定Lake=/Volumes/datasource/data_lake、staging=/Volumes/datasource/data_lake_staging、operation=history-full-20261009、cutoff=2026-09-30、cohort=05dacb35cebe7deb9a581329621fc775dd86311e80b8a7810e9b47abb9b2a618，既有/Users/congming/.goldenshare/dagster_home/dagster.yaml readonly adapter。plan保存仓库reports，正式event目录库存/旧58份报告前后hash不变；正式源API、partition/event/file/control写入、sensor evaluation、job、reload/enable/pool/安装均0。

全量正式耗时尚未实测；临时SQLite容量和正式只读只证明本轮成本/一致性。样本以后执行后全量原plan不改，按native差分预计剩429分区+858物化+36checks=1323项/894event。正式APPLY前重新验证当前hash/storage/source、active状态、维护窗口、sensor未启用、空间与writer互斥；两日样本和全量分别按精确清单批准。

依据：[runless asset event](https://dagster.io/docs/api/dagster/internals#dagster.DagsterInstance.report_runless_asset_event)、[dynamic partitions](https://dagster.io/docs/guides/build/partitions-and-backfills/partitioning-assets)、[asset checks](https://dagster.io/docs/guides/test/asset-checks)。原生事件不归属于run，沿已批准直写补录模式，不称Dagster backfill；本地当前SDK隔离持久化/target读回决定实际行为。下面在验收后回填，P4整体开放、P5未进入。


### 56.3 可恢复执行器、两日样本及冻结清单验收完成

本表独立planner/validator和登记入口已接入，共用恢复算法保持；共享engine只将moneyflow_ths加入已有行数校验：既有物化的row_count/source_row_count、既有检查checked_row_count与冻结每日计数相符，最近20日检查前SQL行数必须相符。13个observed_columns保留latest和net_d5_amount，检查绑定精确storage_id/run_id/timestamp；不加入板块scope。默认apply=False，错误bool、异源清单、storage/文件/control/行数变化和读取截断均阻断。

| 验收项目 | 结果 |
| --- | --- |
| 新执行器测试 | 50项通过，60.68秒；取消、真实子进程事件后退出、缺失/损坏/超大checkpoint、保存/观察失败续跑、幂等、active/writer互斥、错误计数及跨五表清单拒绝 |
| 原链回归 | 五表可恢复events及THS sensor/preview共284项通过，297.47秒；隔离SQLite/Lake/staging，源请求和正式资源均未使用 |
| 隔离两日样本 | 5214/5215行、13字段、4mat/4check精确target、reject0；10/10项完成，0.2756秒/53读，重放0.2033秒、0新增，物理/来源control保持 |
| 431日隔离容量 | 411个单行日期+最近20日完整5215行，共104711行；1333/1333项，新增431分区/902event，4.9175秒、141 native读，RSS峰值580.9MiB，低于768MiB |
| 原子控制成本 | 921次plan/checkpoint保存，合计0.3263秒，最长0.0014秒；100日批读取，只有最近20日40checks |
| 正式只读清单 | 两PLAN完整重建相同；样本预检7读/0.5307秒，全量15读/0.5681秒；均completed0、formal_writes0，尚未登记 |
| 旧清单/事实 | 旧五表十份sample/full PLAN重建验证通过、hash保持；862本表文件/281281240B与原审计一致，50来源controls及20既有event控制文件不变；全部只读驱动9.5678秒 |
| 完整门禁 | catalog12项/510子断言、static113项/15批resource gate通过，拒绝区域保持；完整隔离Definitions、改动Ruff与全DG致命检查通过，最终1170源码/测试hash保持，原58报告逐字保留，CodeGraph根索引同步 |

两份清单均只保存在仓库reports，不创建正式staging/events目录；plan内部不含event storage_id，因此样本执行后全量清单保持原hash，下一次按原生差分续跑。外部文件sha256和内部plan_hash各自校验，不混为一个值：

| 清单 | 范围与工作项 | 内部plan_hash | JSON文件sha256 |
| --- | --- | --- | --- |
| [两日样本](../../reports/moneyflow_p4_ths_event_registration_sample_plan_20261012.json) | 09-29/09-30，10429行/层；2partition+4mat+4check=10项/8event；12675B | c62919f2df2ecb6f925d9c121a521888b622899ae4938563d77a559af4b37147 | cf7624f3292f026b88d3a6582c80c573666a5815461c3326636edcc34ba4ffe7 |
| [431日全量](../../reports/moneyflow_p4_ths_event_registration_full_plan_20261012.json) | 2024-12-19至2026-09-30实际来源日，2191645行/层；431partition+862mat+40check=1333项/902event；236072B | eb867fc0e4c58e8816cff0888079b3f2fc06b24230612b34b5e2eac3552d35ea | 8f81291b7ddf181e4843a22ce4f398bc2abd8b70d6874d2513d2f463b9f9edd0 |

两处源缺口2026-07-06/07-09不造空日期；只有最近20实际来源日补check。样本正式执行后预计剩429分区、858物化、36checks，共1323项/894event，仍使用原全量清单。完整proof、清单、计数、查询、旧十PLAN及恢复/容量证据见[执行器验收报告](../../reports/moneyflow_p4_ths_event_registration_executor_evidence_20261012.json)。

隔离样本不是正式09-29源明细；容量日期也不是交易日清单，而是用合成日期测算法规模。隔离SQLite的4.9秒不能视为正式PG全量耗时。正式PG只读、禁自动DDL，正式Lake/staging control/分区/event写入、源请求、job/sensor evaluation、reload/enable/pool/安装均0，无Prod契约、API/CLI和主体依赖边界变更。文档完整性、相对链接和限定diff检查另行核验，不代替上表语义测试。

本开发片关闭，P4整体仍开放、P5未进入。上一16文件已提交2c23180d未推送；本轮代码、两份方案、两PLAN及新报告尚未提交。下一阶段按冻结两日清单获批后正式登记，执行前复核持久化sensor未启用、两job无active、维护窗口、当前源码/storage/hash、writer互斥和staging至少32MiB空间；必须读回4mat/4check身份/target/行数、四readiness及0新增重放。两日批准不包含431日全量、reload或sensor启用。


<a id="moneyflow-ths-formal-sample"></a>

## 57. P4同花顺个股正式两日历史登记和读回验收（2026-10-12）

### 57.1 执行前范围、命令与验收约束

上一执行器、两份冻结清单和验收证据十文件已提交b4e1a5e0，未推送。管理员本轮明确批准“按冻结两日清单执行，继续推进moneyflow_ths的正式样本登记和读回验收”。本轮落实§56已确认的样本步骤，不修改Python主代码、配置、definitions或源契约。P4整体开放，P5未进入；以下实际结果在执行后回填，不预填通过。

| 项目 | 本轮精确执行约束 |
| --- | --- |
| 日期与数量 | 仅2026-09-29/09-30，来源5214/5215行，共10429行/层；分区cn_a_moneyflow_ths_trade_days；2partition+Raw2/Silver2materialization+两层4checks=10项/8事件 |
| 授权清单 | sample内部plan_hash=c62919f2df2ecb6f925d9c121a521888b622899ae4938563d77a559af4b37147；文件sha256=cf7624f3292f026b88d3a6582c80c573666a5815461c3326636edcc34ba4ffe7；两个hash分别核对，不能替换清单 |
| 正式入口 | report_stock_moneyflow_ths_history_events复用原engine；既有daily_basic_event_instance适配器加载/Users/congming/.goldenshare/dagster_home/dagster.yaml，localhost goldenshare_dagster、禁自动DDL、SQL10秒timeout；preflight/readback用只读事务，APPLY和幂等重放才用writable=True |
| 写前门禁 | fresh Python导入源码与已验收1170源码/测试hash一致；三个sensor源码默认STOPPED，持久化无RUNNING，若未保存状态须记为缺失、不能称持久STOPPED；两job无active、当前维护执行授权、writer非阻塞互斥、同盘staging至少32MiB、原7888物理/control、20event控制、执行前62份既有moneyflow文件（61份JSON及1份CSV）及冻结清单保持 |
| 精确写边界 | 只允许两日分区和raw_tushare_moneyflow_ths/silver_moneyflow_ths及各自检查；driver再加日期/asset/check配对白名单。只沿原writer锁写sample plan_hash目录下plan.json/checkpoint.json及原子保存partial；不写Parquet，不登记431日全量，不调用Prod/Tushare，不reload/enable/job/pool或安装 |
| staging控制路径 | /Volumes/datasource/data_lake_staging/moneyflow/history-full-20261009/events/c62919f2df2ecb6f925d9c121a521888b622899ae4938563d77a559af4b37147；正式Lake仍为/Volumes/datasource/data_lake，仅只读，不创建其他控制目录 |
| 预算与恢复 | 原4096项/600秒总/120秒批/256 helper读/100日期批/DuckDB512MB单线程no-spill/RSS768MiB预算不变；driver总120秒。逐事件native提交并原子checkpoint，持续stage/date/layer/completed/total/percent/updated_at；失败保留已提交事实，沿原清单差分恢复，不删除事件或回滚业务事实 |
| 读回验收 | 同正式instance读回2分区、4mat、4SUCCEEDED/passed/blocking check，row_count/source_row_count/checked_row_count与冻结每日数一致，reject0、13观察字段、文件/来源hash与Silver Raw绑定；check精确target storage_id/run_id/timestamp正确；Raw/Silver两日共4ready，真实重放0新增且所有身份不变 |
| 保持原清单 | 全量plan_hash=eb867fc0e4c58e8816cff0888079b3f2fc06b24230612b34b5e2eac3552d35ea及文件sha256=8f81291b7ddf181e4843a22ce4f398bc2abd8b70d6874d2513d2f463b9f9edd0保持；只读复核样本后剩429分区+858物化+36check=1323项/894event，不在本轮执行；2026-07-06/07-09缺口保留 |

工作目录固定/Users/congming/github/goldenshare/lake_console/orchestrator。只读预检命令`.venv/bin/python3 -B /private/tmp/moneyflow-ths-formal-sample-20261012/run.py`；获批执行、只读读回和0新增幂等重放命令`.venv/bin/python3 -B /private/tmp/moneyflow-ths-formal-sample-20261012/run.py --apply`。driver只用现有.venv，不uv sync、不传PYTHONPATH、不加载登录shell/token；临时脚本和日志在/private/tmp，结论归档仓库reports。原生writer不是code-location job执行，因此不宣称正式workspace当前已加载新源码；本轮import源hash验证当前批准的独立执行进程。

依据沿§56官方[runless asset event](https://dagster.io/docs/api/dagster/internals#dagster.DagsterInstance.report_runless_asset_event)和[asset checks](https://dagster.io/docs/guides/test/asset-checks)，以及当前适配器/engine/批量readiness真实代码。CodeGraph explore核对固定入口→共享writer/state及本表readiness调用链；索引对别名调用和部分测试覆盖不完整，已读当前实现补齐。API/CLI、主体依赖矩阵和配置不变。产品源码/测试不变，本轮复用§56全部已通过门禁，新增验收为正式预检、真实APPLY/读回/重放及文档完整性。


### 57.2 正式两日登记、读回和幂等重放验收通过

2026-10-12 20:25（上海时间）按批准清单完成正式样本登记，写入2个分区、4条物化和4条检查，10/10项完成。真实进程使用b4e1a5e0当前源码与正式PG；没有执行code-location job或sensor。只读预检样本7次helper读/1.0907秒，全量15读/0.9098秒；首次正式APPLY1.9518秒/53读，真实重放1.9856秒/53读、0新增分区/事件，所有样本物化和检查身份/target不变。driver峰值RSS367.1MiB，空间约2.93TB，既有预算保持。读取次数是原helper计数，不包含额外维护状态审计、旧五表读回、hash和底层SQL；不拿样本耗时外推全量。

| 日期 | 每层来源/物化/检查行数 | Raw / Silver物化storage_id | Raw / Silver检查execution_id | 就绪 |
| --- | --- | --- | --- | --- |
| 2026-09-29 | 5214 / 5214 / 5214 | 7456993 / 7456994 | 1599362 / 1599363 | 两层ready |
| 2026-09-30 | 5215 / 5215 / 5215 | 7456995 / 7456996 | 1599364 / 1599365 | 两层ready |

每层累计10429行；4mat均记录13个observed_columns、来源计数、reject0、file/cohort/checkpoint/plan hash与cutoff；Silver对应同日Raw摘要。4check均SUCCEEDED/passed/blocking，partition与每日checked_row_count正确，target storage_id/run_id/timestamp精确指向上表同层物化。两日检查阶段重新执行完整13字段/date+ts_code标准化SQL和冻结行数校验；latest、net_d5_amount及万元/NULL/负值口径沿原合同。原文件完全未改，不重新调用源站。

60条进度记录完成量单调并以complete结束；正式sample plan/checkpoint保存于§57.1指定目录，checkpoint total=completed=10、stage=complete、percent=100。执行前正式库存扫描106条sensor记录，本表三sensor均无持久化记录，源码默认STOPPED；不是“已持久化STOPPED”，没有新建或启用状态。执行前后及重放后的完整sensor name/status库存摘要一致，两个job无active；原五表3306分区/6612物化/200最新检查的分区集合、物化storage_id及检查execution_id/run_id/timestamp/target均前后一致。

7888份冻结物理/来源控制文件、20份既有event控制、执行前61份JSON及1份CSV、1170源码/测试全部hash保持；本表862文件/281281240B、50来源control逐文件匹配原P3证明。新增staging控制只有本样本plan.json/checkpoint.json，无遗留partial；两份仓库冻结PLAN hash与字节均保持。深SQL范围为证明最近20来源日和两日检查；没有重跑431日每行全字段SQL，其他日期依据已验收P3完整证明和本轮逐文件hash。

[正式样本验收报告](../../reports/moneyflow_p4_ths_event_registration_formal_sample_evidence_20261012.json)保存预检、真实写入、原生event/check身份、4ready、0新增重放、进度、原文件/控制/源码/旧事件与报告指纹。未改产品代码，复用§56已有50项执行器测试、284项回归和完整catalog/static/defs/Ruff门禁；本轮新增真实正式验证和文档完整性/链接/diff检查。不重复正式取消实验，恢复行为来自已验收隔离进程退出/取消测试。API/CLI/配置和主体依赖矩阵不变；源请求、Parquet写入、reload、sensor evaluation/enable、job、pool、安装均0。

样本片关闭；P4整体开放、P5未进入。下一独立阶段按原431日全量PLAN批准执行；原hash不改，native差分已实测completed10/1333，剩429分区+858物化+36检查=1323项/894event，预演15读/0.5869秒。全量应复用这4条样本物化及4条检查，不新增重复；源缺口2026-07-06和07-09保留。b4e1a5e0已提交未推送，本轮两文档和新报告尚未提交；没有获得全量、reload或启用批准。


<a id="moneyflow-ths-formal-full"></a>

## 58. P4同花顺个股431日全量历史登记与本表收尾（2026-10-12）

### 58.1 执行前约束、完整命令与验收计划

上一两日正式样本收尾的两文档及报告已提交d8f3e45c，未推送。管理员本轮明确批准按原冻结全量清单执行moneyflow_ths全量历史登记和收尾。本轮执行§56～57已确认的全量步骤，按原生事实差分补录；不修改产品Python、配置、definitions或源契约。下列实际结果执行后回填，不预填通过；本表历史片收尾不等于整个P4关闭或P5真实日更已运行。

| 项目 | 精确口径、代码点、预算与验收 |
| --- | --- |
| 原始冻结清单 | moneyflow_p4_ths_event_registration_full_plan_20261012.json：2024-12-19至2026-09-30的431实际来源日，每层2191645行；内部plan_hash=eb867fc0e4c58e8816cff0888079b3f2fc06b24230612b34b5e2eac3552d35ea；文件sha256=8f81291b7ddf181e4843a22ce4f398bc2abd8b70d6874d2513d2f463b9f9edd0。两种hash分别验证，原清单不重建替换 |
| 差分与已有样本 | 总431partition+862materialization+最近20来源日40checks=1333项；样本10项已完成，本次预期剩429分区+858物化+36checks=1323项/894event。已有09-29/30四mat storage_id=7456993～7456996，四check execution_id=1599362～1599365及target/metadata、样本plan/checkpoint全保留 |
| 固定事实与范围 | STOCK_THS_MONEYFLOW_AUTOMATION、report_stock_moneyflow_ths_history_events→原shared engine；P3 operation=history-full-20261009、cutoff=2026-09-30、cohort=05dacb35cebe7deb9a581329621fc775dd86311e80b8a7810e9b47abb9b2a618。2026-07-06/07-09源缺口不创建空分区、不算资金值；13源字段/latest/net_d5_amount及万元/NULL/负值保持 |
| 原生读取与互斥 | dry-run15 helper读含两job active；100日期/批、每批limit100，预计APPLY及重放各141 helper读，256硬上限；初次读现有facts、原writer.lock非阻塞独占、每phase批active guard及storage identity复核，读取截断、wrong rows/hash/target和writer/active冲突拒绝 |
| SQL与文件 | 重建862文件/281281240B及50来源control当前hash，匹配P3原证明；最近20来源日重复13字段/date+ts_code标准化和冻结计数SQL；其他411日期依据P3已验收证明+当前hash，不做431日逐分区readiness或全明细重扫；0源请求/分页/证券枚举/Parquet写入 |
| 执行预算 | 原4096工作项、600秒每helper调用总、120秒当前批、RSS768MiB、DuckDB512MB/1线程/no-spill保持；整个driver660秒超时包络。原431日隔离容量141读/4.9175秒、921次原子保存不外推正式PG；已有正式两日约1.95秒，旧DC全量仅用于预算参考，实际耗时/RSS待记录 |
| 原子保存与取消 | 分区100日一批、event逐条native提交、逐项checkpoint fsync+原子replace，plan≤32MiB/checkpoint≤256KiB，无全历史事务。进度含stage/date/layer/completed/total/percent/updated_at；每读写前后预算/取消检查；失败已提交事实保留，沿原冻结清单差分续跑，不按checkpoint盲跳、不删除event回滚 |
| 写前正式门禁 | 既有DG home/storage、禁自动DDL、10秒PG timeout；当前dev-interface提交及1170源码/测试hash、runtime加载源码Git blob核对；本表三sensor源码STOPPED、持久化无RUNNING（缺失须如实记录），两job无active，本轮维护执行批准；正式Lake/staging同盘、staging≥32MiB/可写；既有7888物理/control、22event控制及执行前moneyflow报告保持 |
| 精确写边界 | driver对白名单再约束：仅431原来源日中尚缺的429日期，本表partition、raw_tushare_moneyflow_ths/silver_moneyflow_ths物化；check只允许最近20日中未登记的18日对应两层且asset/check配对正确，不写样本日期。只新增全量plan_hash目录plan.json/checkpoint.json及原子保存partial |
| 正式instance与路径 | 既有/Users/congming/.goldenshare/dagster_home/dagster.yaml；localhost goldenshare_dagster，daily_basic_event_instance默认readonly、仅APPLY/重放writable=True、should_autocreate_tables=False；正式Lake=/Volumes/datasource/data_lake只读，staging=/Volumes/datasource/data_lake_staging，原namespace writer锁 |
| 全量读回与重放 | 同正式instance分批读回431分区、862mat、40最新checks及1333项完成；每mat行数/来源数、13字段、reject0、file/cohort/checkpoint/plan/cutoff和Silver Raw摘要正确，按层总2191645；check SUCCEEDED/passed/blocking且精确target，近5日两层10ready；真实全量重放0新增、全部身份不变；再以新只读进程独立复验 |
| 保持与阶段边界 | 原五表3306分区/6612mat/200最新check身份、sample四mat/four check及两个control保持，最终event控制仅旧22+本全量2。0Prod/Tushare、Parquet、reload、sensor evaluation/enable、job、pool或安装；API/CLI/配置/主体依赖矩阵不变 |

工作目录/Users/congming/github/goldenshare/lake_console/orchestrator；只读预检命令`.venv/bin/python3 -B /private/tmp/moneyflow-ths-full-20261012/run.py`；按已批准全量执行、只读读回及0新增幂等重放命令`.venv/bin/python3 -B /private/tmp/moneyflow-ths-full-20261012/run.py --apply`；新进程独立只读复验命令`.venv/bin/python3 -B /private/tmp/moneyflow-ths-full-20261012/readback-run.py`。临时driver/log在/private/tmp；只沿现有.venv，禁止uv sync、PYTHONPATH或登录shell/token装载。正式staging新增目录固定/Volumes/datasource/data_lake_staging/moneyflow/history-full-20261009/events/eb867fc0e4c58e8816cff0888079b3f2fc06b24230612b34b5e2eac3552d35ea，不改样本目录或来源control。

依据沿§56～57当前实现、已验收50项执行器测试/284项回归及完整受保护catalog/static/defs/Ruff；本轮1170源码/测试不变，复用产品门禁，新增正式全量预检/APPLY/读回/重放与文档检查。CodeGraph explore核对THS固定planner/writer/state/readiness，别名调用与部分测试识别不足以当前实现补齐；只走fresh process直接native API，不宣称workspace已reload或日更已验收。官方[runless event](https://dagster.io/docs/api/dagster/internals#dagster.DagsterInstance.report_runless_asset_event)和[asset checks](https://dagster.io/docs/guides/test/asset-checks)沿原已批准补录模式，不称Dagster backfill。


### 58.2 全量登记、独立只读复验和本表历史片收尾通过

2026-10-12 20:38（上海时间）按原冻结431日清单完成全量登记；首次APPLY新增429分区、858物化、36checks（894event），复用已有样本10项，原生完成1333/1333、100%。所有工作项由原生事实读回确认，不能仅靠checkpoint判断完成。没有删除旧event或重写任何Parquet。

| 实际验收 | 数量、成本与结果 |
| --- | --- |
| 最终历史范围 | 2024-12-19至2026-09-30共431实际来源日，cn_a_moneyflow_ths_trade_days分区集合完全相符；Raw431/Silver431物化，合计862，40检查只覆盖最近20来源日两层 |
| 行数与字段 | Raw/Silver各2191645行；每个物化row_count/source_row_count与冻结每日计数一致、13 observed_columns、reject0；file/cohort/checkpoint/plan/cutoff正确，Silver精确绑定同日Raw摘要；保留latest、源net_d5_amount和万元/NULL/负值 |
| 检查与就绪 | 40check均SUCCEEDED/passed/blocking，分区及checked_row_count一致；storage_id/run_id/timestamp精确指向最新同日同层物化；09-23/24/28/29/30两层10ready，未对431日逐个做readiness |
| 样本身份 | 09-29/30四mat storage_id7456993～7456996、四check execution_id1599362～1599365、target、全部metadata及sample plan/checkpoint hash与上轮证据一致；全量没有重发样本 |
| 只读预检 | 全量completed10/1333，待补429/858/36；0.8716秒/15helper读；样本完整10/10，0.4994秒/7读；driver4.3501秒，0正式写入 |
| 正式执行与进度 | 首次APPLY18.8205秒/141helper读，1038条进度、完成量单调且complete结束；driver含预检/读回/重放/旧事实核验共31.1796秒，峰值RSS395.6MiB、低于768MiB，未触预算拒绝 |
| 实际幂等重放 | 完整431日清单重放3.9994秒/141读，0新增分区/event；862物化、40检查的全部身份/target/metadata与首次执行后一致 |
| 独立新只读进程 | 20:39复验通过，驱动3.0577秒；原helper0.9824秒/15读，completed1333/1333且三类缺失均0，原生数量/按层行数/10ready、全部身份和plan/checkpoint匹配，无正式写入 |
| 既有事实与控制 | 原五表3306分区/6612mat/200最新check身份及完整sensor name/status库存摘要保持；7888冻结物理/来源控制、22既有event控制（含sample2）、执行前62JSON+1CSV、1170源码/测试hash保持；只新增全量目录plan.json/checkpoint.json，无partial遗留 |

本表862文件/281281240B和50来源controls仍逐文件匹配P3及§56证明；recent20来源日的13字段/date+ts_code、标准化和冻结行数复验通过，其余411日依据已验收P3完整证明+本轮hash，未全明细重跑431日SQL或请求源站。2026-07-06/07-09两处源缺口不造空分区、不计算补齐；不存在“每天所有证券必须有行”的额外门禁。

本表三个sensor在正式106条库存中仍无持久化记录，当前源码默认STOPPED；不是“已持久化STOPPED”，未reload/启用或执行sensor。两更新job无active。fresh Python过程加载源码与已验收1170文件snapshot及d8f3e45c的Git blob一致；没有验证或改变正式code-location加载状态。计数读取为helper内计数，额外维护/旧五表/独立读回、文件hash和底层SQL不在141次内。18.8秒是本表已冻结事实的正式历史事件登记耗时，不能替代未来Tushare日更耗时或最终性证明。

完整预检、APPLY、物化/检查逐日身份与行数、进度、重放、新只读复验、源文件/控制/旧事件/报告指纹归档于[全量登记验收报告](../../reports/moneyflow_p4_ths_event_registration_formal_full_evidence_20261012.json)。原[全量PLAN](../../reports/moneyflow_p4_ths_event_registration_full_plan_20261012.json)内部plan_hash=eb867fc0e4c58e8816cff0888079b3f2fc06b24230612b34b5e2eac3552d35ea、文件sha256=8f81291b7ddf181e4843a22ce4f398bc2abd8b70d6874d2513d2f463b9f9edd0保持；正式staging保存同一payload，checkpoint complete1333/1333、percent100。

本轮没有产品代码改动；沿用§56的50项执行器测试、284项回归和完整受保护catalog/static/defs/Ruff，以当前1170源/测试hash和runtime Git blob核对确认可复用。新增验证为真实获批全量登记/读回/幂等、独立新只读验收和文档完整性/链接/diff检查；未重复正式取消实验，恢复语义仍来自已验收的隔离子进程退出/取消/保存失败测试。API/CLI/配置及主体依赖矩阵不变，Prod/Tushare、Parquet写入、job、reload、sensor evaluation/enable、pool和安装均0。

本表P4历史接入阶段关闭，P4整体仍开放、P5未进入。当前六表已有独立asset/check/job/catalog及历史事件链；moneyflow仍未建立对应active资产/catalog/sensor和历史登记链，下一独立开发片应先接入moneyflow的资产/check/job/catalog，按原方案逐片验收，不在本轮自行编码或执行。此前d8f3e45c已提交未推送，本轮两份收尾文档及新报告尚未提交；其他工作区改动保留。


<a id="moneyflow-p4-definitions"></a>

## 59. P4传统个股独立定义接入（2026-10-12）

### 59.1 目标、依据和改动边界

moneyflow_ths全量历史收尾三文件已提交03019748，未推送。按管理员指令及已确认原方案，本轮推进moneyflow第一片：raw_tushare_moneyflow、silver_moneyflow、两条blocking checks、两个update job、cn_a_moneyflow_trade_days及catalog/name_mapping。依据本LLD§6的逐表7A卡、§15/P2真实源证据、P3历史物理验收、现行接入模板及性能治理规范。sensor、专属readiness、4067历史来源日预演和登记执行器留后续片；不运行正式job、不reload或写正式分区/event/Parquet。

CodeGraph explore核查相邻资产、日更publisher和check，impact核查update_daily_moneyflow_raw；索引别名覆盖不足，直接代码引用补齐五个daily资产、schema/request/collector/candidate/publication、catalog和测试消费者。20字段契约及P2请求策略复用，不改Prod DatasetDefinition/ExecutionPlan、API/CLI/前端或主体依赖矩阵。新分区/check/job名是独立身份。共享publisher固定允许项增加moneyflow；四份既有定义测试中“尚未接入moneyflow”负例相应移除，未知源、market专用链错误入口及路径穿越的拒绝保留。

### 59.2 开发约束、落点与测试

| 硬口径 | 代码落点 | 正反验证 |
| --- | --- | --- |
| 每源独立，Raw/Silver各自job和分区blocking check | assets/moneyflow.py、checks/moneyflow_stock.py、jobs/moneyflow.py、partitions、run_contracts/moneyflow.py、catalog | 实际Definitions/catalog与原生分区target；单job仅本层、无其他源混入 |
| 20源字段、trade_date+ts_code主键，金额万元/成交量手 | 既有asset_column_schemas、moneyflow_daily request/candidate/check及新metadata | 存档5572行20字段读回，含真实BJ348行；不按市场或对象池裁剪，空码/错日/重复/缺多字段拒绝 |
| BIGINT成交量、DECIMAL(20,4)金额；NULL/负值及源net_mf_vol/net_mf_amount不重算 | 既有SQL词法/精度校验、Raw/Silver标准化 | 全字段独立expected，非整数/溢出/布尔/精度超界拒绝；构造源净值与分项不一致仍保留；净量/净额/买入量篡改检查失败 |
| 单日trade_date/limit2000/offset，无代码展开；两轮稳定 | 既有daily collector/Raw publisher | 5572行每轮3页，两轮6请求；满页空尾页、乱序通过、空源或两轮净量变化失败；显式20字段 |
| Silver仅日期转DATE，绑定同日最新绿Raw及hash | 新Silver资产、原readiness与全字段check | 无Raw、跨日、旧/失败check、hash变化拒绝，Silver不请求源 |
| 已校验候选逐文件原子发布及持久checkpoint | 原writer锁/candidate/receipt/publication | replace后退出/意图后取消续跑、幂等修订、异源receipt隔离，禁止项在I/O前失败 |

配置审计：不新增配置。沿run_contracts/moneyflow.py的2000分页、每轮20000行、64请求（含重试）、300秒（含稳定等待）、两轮间隔60秒、RSS768MiB及DuckDB512MB/1线程/无spill；路径由paths.py唯一声明，writer pool保持现状。消费者为现行daily collector/candidate/audit/publisher与新资产/check；固定Python声明随definitions加载生效，无env/Settings/数据库覆盖。原P2预算负例和本片native job共同验收。没有新运营开关、状态表或summary资产。

| 性能/恢复项目 | 本片预算和验证 |
| --- | --- |
| unit、对象、历史、分区与枚举 | 完整单来源日，不按代码/市场展开；每次两层2文件；历史4067日/14089300行每层、8134文件沿P3，本轮不逐日深扫；无枚举扩张 |
| 请求、源行数与写入 | 存档09-30实测5572行、每轮3页/两轮6请求、reject0；20000行满容量两轮含空尾页22请求，含重试仍受64总上限 |
| SQL/磁盘/内存 | 按页落候选、两轮全字段SQL比较、Silver日期类型转换；P2样本Raw541201B/Silver541177B和压力候选约24.3MB供预算，正式编码字节以只读实测为准；配置512MB/1线程/无spill，单run临时目录 |
| 持久化/事务/取消 | 每文件先完整校验再同盘os.replace及checkpoint；没有全历史数据库事务。取消不领取下一unit，已提升文件保留；按持久receipt/checkpoint及物理hash幂等恢复，不备份/Kopia |
| 时间与拒绝 | 真实日更含至少60秒稳定间隔且全部请求等待受300秒上限；fake clock不当网络SLA。行数、请求、时间、RSS、schema/主键/hash、精度/稳定性超界拒绝；只读单日审计30秒/RSS768MiB |

编码前正式只读09-30两文件已经核对：每层5572行、全部20字段一致，SH2320/SZ2904/BJ348，P3文件hash和bytes不变，0.3382秒。只用既有正式writer.lock只读共享锁，不访问instance、不执行正式check。现有项目.venv、fake source/clock、临时Lake/staging和native SQLite用于功能验收；六表原定义/七表P2回归、完整受保护catalog/static、隔离全Definitions、Ruff及文档门禁通过后才收尾。原63份moneyflow JSON报告逐字保留，最终完整门禁源码/测试hash需保持稳定。实施结果后填，本片结束不等于历史登记或P4整体完成，P5未进入。

编码前补核文件名：checks/moneyflow.py是既有市场级纯SQL校验，被P2/P3和mkt_dc消费；本表checks独立放checks/moneyflow_stock.py，避免同名覆盖及导入环。旧市场helper及全部消费者不改，最终check名称仍沿§6批准身份。


### 59.3 定义切片验收收尾

本表独立Raw/Silver、两条分区blocking checks、两个单层update job、cn_a_moneyflow_trade_days及catalog两资产/两partition models已接入；checks放moneyflow_stock.py，原moneyflow.py市场SQL helper和消费者保留。daily publisher仅增加固定moneyflow允许项；既有其他源、数据路径和请求/标准化算法不改。两条check固定名称沿§6，显式分区与asset一致，Silver只依赖本表Raw。不新增sensor、配置、summary或状态表。

| 验收项目 | 当前实测 |
| --- | --- |
| 新本表隔离原生job/check | 48项通过，20.30秒；单job仅选本层，check同日且target storage_id/run_id/timestamp与最新materialization一致 |
| 存档真实源5572行 | 明确20字段，两轮各3页，offset0/2000/4000、第二轮倒序；Raw/Silver各5572行、reject0、20字段全值一致，SH2320/SZ2904/BJ348 |
| 数值、单位及禁止项 | BIGINT量手、DECIMAL(20,4)金额万元保留；源净量/净额与分项不一致、NULL和负值不改。非整数、BIGINT溢出、布尔、超安全浮点、超精度/金额范围拒绝。错日/空码/重复/缺多字段/THS字段替换、空源或净量两轮变化无成功事件 |
| 上游及恢复 | 无Raw、异日、旧/失败check或hash变化拒绝Silver；净额/净量/买入量篡改check失败；replace后退出、意图后取消续跑、幂等重放及修订、异源receipt隔离通过 |
| 原链回归 | 六表原P4定义及七表P2共749项通过，116.22秒；原分页、精度、20000行/22请求、重试/时间/内存/取消门禁保留 |
| 完整治理和加载 | 现有受保护runner的完整catalog12项/516子断言、static113项通过；各批resource gate通过、denied区域不变。只增加三个新definition文件到精确可读清单，不弱化拒绝和限额。隔离全Definitions、15份变动Python Ruff与全DG致命检查通过 |
| 正式物理只读 | 09-30两文件各5572行/唯一键，20字段保真，P3 hash/bytes一致且前后不变；0.3382秒/RSS175570944B，不访问正式instance、不运行正式job/check |
| 范围与证据保留 | 1174份DG源码/测试hash在最终门禁期间及报告生成时保持；63份旧moneyflow JSON报告逐字保留；CodeGraph explore/impact及根sync/status已完成。主体依赖矩阵、Prod契约、API/CLI/前端不变 |

存档样本两job执行1.0078秒使用fake source/clock与临时SQLite，不当作真实网络或盘后日更耗时。正式P3样本Raw541201B、Silver541177B。真实历史规模从P3全量执行报告复核：2010-01-04至2026-09-30共4067日、每层14089300行、8134文件、2750606591B；本轮未深扫或重生成全部历史，不宣称本表正式分区和历史event已登记。

依据当前已验收P2 MCP实测与P0 SDK分页证据，未修改源参数/字段合同，本片没有重复调用源。定义设计前本轮重新查阅Dagster官方assets/resources/partitions/checks文档；沿当前已安装SDK，保留既有显式partitioned check的preview及job partitions_def弃用提示，原生归属已验证，没有升级或安装。临时门禁驱动首次使用了启动器不支持的suite别名，参数解析即拒绝，改为现有完整suite文件名后通过；没有绕过启动器或放宽测试策略。

[本轮结构化验收报告](../../reports/moneyflow_p4_moneyflow_evidence_20261012.json)保存全字段源读回、原生job/check、P3物理指纹、成本、完整门禁及旧报告/源码hash。正式Lake/staging control/instance/PG/event/分区写入、正式job/check、源请求、reload、sensor evaluation/enable、pool和安装全部0；隔离临时写入仅用于验收。文档完整性和本片相对链接/锚点检查需通过，不能替代语义验收。

本定义切片关闭，moneyflow历史登记阶段未进入，P4整体开放、P5未进入。本轮15份源码/测试、两份方案文档和一份新报告尚未提交，其他任务工作区改动保留。下一独立片接三个默认STOPPED sensor、专属file/event readiness与4067历史来源日有界只读预演；沿上海22:00登记、最近10交易日/单tick最多1run，历史不逐日深扫。之后再做可恢复执行器和两日/全量冻结清单；正式执行按阶段精确清单批准。


<a id="moneyflow-automation"></a>

## 60. P4传统个股sensor、就绪判断及4067日只读预演（2026-10-12）

### 60.1 开发目标、边界与硬口径

上一独立定义切片18文件已提交d93cd771，未推送。管理员明确要求推进moneyflow三个STOPPED sensor、就绪判断及4067历史来源日只读预演。依据本LLD§6/§14/§28/§59、已确认原方案、现行DG接入模板7A及性能规范，本节先于代码记录约束和预算。新增STOCK_MONEYFLOW_AUTOMATION固定身份、三个sensor和readiness/preview薄入口；正式登记执行器、两日/全量冻结APPLY清单留下一片。本轮不运行正式job/sensor evaluation、不reload/启用、改pool、登记分区/event或写正式Lake/staging。

| 硬口径 | 代码落点与正反验收 |
| --- | --- |
| 每源独立且三个默认STOPPED，不在sensor请求源 | sensors/moneyflow_sensor.py：cn_a_moneyflow_trade_day_sensor、raw_tushare_moneyflow_update_job_sensor、silver_moneyflow_update_job_sensor；600秒最小间隔，仅lake_root/duckdb；定义/标签/调用次数测试 |
| 上海22:00后优先当天、最多再补一漏登记日 | register_moneyflow_trade_days固定cn_a_moneyflow_trade_days/history_start2010-01-04；22点前、假日、起点前和其他源分区反例；隔离evaluate_tick只返回请求 |
| 更新仅最近10交易日、每tick最多一job | evaluate_moneyflow_update：SSE日历、2026-10-01日更起点、DESC LIMIT10、当天优先；active run阻断；热路径不查4067日期 |
| 最新同日物化/green blocking check精确target及文件hash才ready | asset_guards/moneyflow_readiness.py→batch_moneyflow_readiness；storage_id/run_id/timestamp、hash及无symlink；Silver绑定Raw hash；跨日/旧或失败check/篡改/hash预算反例 |
| 独立cursor，尝试次数由原生run key约束 | 固定dataset/layer、cursor8192B硬上限；丢cursor不重置六次每日attempt；临时源错误可重试，权限/字段/精度失败阻断 |
| 20字段、量手/金额万元及源净量/净额保留 | 复用P2/P4 schema/request/SQL；5572行存档native job读回、真实BJ348行；本片不改字段/源参数、不新增请求或市场过滤 |
| 历史只用冻结来源日期和证明 | bootstrap/moneyflow_event_preview.py→shared history proof；operation=history-full-20261009、cutoff2026-09-30/cohort05dacb35cebe7deb9a581329621fc775dd86311e80b8a7810e9b47abb9b2a618；217unit/8134文件、最近20日schema/主键/20字段及冻结每日行数；proof保留row_count，无scope派生 |
| 原事件/证明不匹配则拒绝，不冒充登记完成 | 全文件/control当前hash与P3一致；每批100日期读取原生事实、截断/旧revision/错upstream/错target反例；已有文件无物化必须not ready；只读接口无写方法 |
| 旧六表不改语义，完整门禁 | 共享合同只增加本表、旧revision与预算保持；测试/治理HTML/静态清单同步，完整catalog/static、Definitions及原六表回归；64份旧JSON报告逐字保留 |

CodeGraph explore/impact覆盖sensor、固定automation合同、batch readiness、history proof/native state和shared event engine；索引对别名消费者不完整，用当前源码补核selector、六表adapter及全部测试。新增合同不改class shape或原六表revision，不增加正式APPLY入口。Prod DatasetDefinition/ExecutionPlan、API/CLI/前端及主体依赖矩阵不变。模块名现存无冲突；原checks/moneyflow.py市场helper不动。

### 60.2 配置审计、性能和只读执行约束

| 项目 | 预算、来源和拒绝策略 |
| --- | --- |
| 新固定文件预算 | MONEYFLOW_STOCK_READINESS_FILE_MAX_BYTES=4*1024*1024，唯一源码run_contracts/moneyflow.py；唯一生产消费者batch_moneyflow_readiness的固定moneyflow分支，无env/Settings/DB/配置文件覆盖，随definitions加载生效；超限reason=file_hash_budget且不hash，cursor可见，正反测试 |
| 配置依据/依赖 | 09-30实测Raw541201B/Silver541177B；P2 20000行压力Raw1756537B/Silver1756513B，小于4MiB。它只限制日更hash，不改schema或支持任意长字符串；其他六表64KiB/独立4MiB预算保持；依赖512MB/1线程/无spill和RSS768MiB原预算，无新运营开关 |
| 日更热路径 | 最多2mat+2check（limit100）+2active run（limit1）+1partition+1日历SQL，最多20文件/80MiB顺序hash；Raw选中日另读1批run records，失败时另读1条failure记录；source请求0、最多1run；10日5572行fixture测量目标<2秒/cursor<2KiB，硬上限8KiB |
| 历史规模/扫描 | P3已实测4067日/每层14089300行、217已完成unit、8134文件/2750606591B；436份cohort/progress/逐unit checkpoint/promotion控制。每文件当前hash，最近20日才深验Raw/Silver全字段及冻结行数，其余依据P3完整证明；不逐日扫描全明细、不导出或写Parquet |
| 原生事件成本 | 1partition+每层ceil(4067/100)=41次mat+每层1次recent check=85次helper读；100日期/100记录边界与截断拒绝，禁止4067次逐日readiness |
| SQL/DB/时间 | DuckDB512MB/1线程/no-spill、RSS768MiB、单unit120秒；正式PG statement_timeout10秒/default_transaction_read_only=on、should_autocreate_tables=False。每遍预演120秒包络/逐文件取消检查，两遍一致性复验驱动270秒上限，运行期间输出进度；原预算不因容量扩大放宽 |
| 取消/恢复与持久化 | 只读可中断后从相同冻结证明重跑；只打开既有writer.lock的rb共享锁，不创建正式目录/锁/plan/checkpoint。报告/driver/log只写/private/tmp和仓库，不新建运行状态实体，无写事务/备份/Kopia |
| 隔离验收/正式只读 | fake source/clock、临时Lake/native SQLite验收22点/身份/retry/check/hash/10日性能；容量4067日期85次查询反例。正式两遍全来源日proof与native差集、最近10日readiness，原文件/control/报告不变；不是正式sensor/job测试 |

正式预演工作目录/Users/congming/github/goldenshare/lake_console/orchestrator，命令`.venv/bin/python3 -B /private/tmp/moneyflow-automation-20261012/formal-launch.py`；只读readiness命令`.venv/bin/python3 -B /private/tmp/moneyflow-automation-20261012/readiness-launch.py`。使用既有/Users/congming/.goldenshare/dagster_home/dagster.yaml解析的只读native adapter，不自动DDL/不加载schedule storage，不读token。正式Lake=/Volumes/datasource/data_lake、staging=/Volumes/datasource/data_lake_staging，仅读本表两asset/check和分区。输出只在临时目录和仓库。正式文件/control/PG/event/分区写入、源API、job/sensor evaluation、reload/enable/pool/安装均0。

官方依据：[Dagster sensors](https://docs.dagster.io/guides/automate/sensors)、[partitions](https://docs.dagster.io/guides/build/partitions-and-backfills/partitioning-assets)，当前SDK原生隔离结果决定实际语义。default STOPPED定义不证明workspace已reload或持久状态；以下结果执行后回填，P4整体开放，P5未进入。


### 60.3 本切片验收收尾

三个独立sensor已接入，默认STOPPED、最小间隔600秒。上海22:00后优先登记当天，最多补一个历史漏登记日；22点前、假日和2010-01-04起点前拒绝登记。更新只看最近10交易日，每tick最多一job；sensor不请求Tushare，Silver绑定同日最新绿Raw及对应hash。STOPPED指源码默认定义，正式workspace没有reload或启用，不据此宣称持久sensor状态已验收。

就绪判断核对最新同日materialization、SUCCEEDED/passed/blocking check和精确storage_id/run_id/timestamp target，再核对物理hash与Silver raw_sha256。已有文件但没有物化不能放绿；旧check、失效check、Raw修订、异源/异层cursor、hash预算和读取截断均有拒绝反例；丢cursor不重置每日6次原生run key尝试。共享实现只加本表固定身份、row_count核对和4MiB预算，原六表身份/revision/预算及接口保留。

| 验收项 | 实际结果 |
| --- | --- |
| 新sensor/readiness/preview | 55项通过，32.01秒；22点/假日/起点、每日重试与cursor、旧/失败check/hash、上游修订、冻结行数、异源隔离、合成缺日不补算、4067日/85次读取和截断拒绝 |
| 原链回归 | 593项通过，487.63秒；原六表sensor、预演和可恢复事件执行器，以及moneyflow已提交定义；隔离native SQLite/Lake/staging |
| 十日热窗口 | 存档5572行样本复制到10个隔离日期，两层20个原生job/check；tick为2mat+2check+2active run+1partition+1日历SQL，顺序hash20文件/10823780B，0.0259秒、cursor555B，tick源请求0 |
| 正式全历史只读 | 两遍一致：2010-01-04..2026-09-30共4067来源日，每层14089300行、217unit、8134文件/2750606591B和436控制hash不变；各文件sha256/bytes同时匹配P3原审计，最近20来源日20字段/date+ts_code/冻结行数核验通过 |
| 历史读取成本 | 每遍1partition+82批mat+2check=85次原生helper读取，耗时5.7461/5.0194秒；最大文件553963B<4MiB；没有4067次逐日事件查询或全明细SQL深扫 |
| 正式十日readiness | 两层20个判断均file_without_materialization、ready=false；2mat+2check查询，不以文件存在代替已登记 |
| 待登记数量 | 4067分区、Raw4067+Silver4067物化、最近20来源日两层40检查：8174条event，合计12241项工作；本表不继承THS缺日清单，不造空分区 |
| 完整治理门禁 | 受保护catalog12项/516子断言、static113项/15批通过；逐批resource gate/denied区域保持/退出码核对通过，runner仅新增三份精确源码条目 |
| 完整性和影响 | 全Definitions隔离加载、11份改动Python Ruff及全DG致命检查通过；1179份DG源码/测试在完整门禁期间保持，64份旧报告逐字保留；根CodeGraph sync/status通过。主体依赖矩阵、Prod DatasetDefinition/ExecutionPlan、API/CLI/前端不变 |

[本轮证据](../../reports/moneyflow_p4_moneyflow_sensor_event_preview_evidence_20261012.json)保存两遍完整proof、8134物理/436控制hash、逐日冻结行数、原生查询数、十日热路径及完整门禁。正式PG只读事务、should_autocreate_tables=False；既有writer.lock仅只读共享打开。没有创建正式目录/锁/plan/checkpoint，正式Lake/staging control/partition/event写入、源请求、job/sensor evaluation、reload/enable/pool/安装全部0。

十日为合成日期和存档5572行样本，约26毫秒不能外推真实网络日更耗时；两遍历史hash速度也不等于源请求速度。最新20来源日追加全字段SQL，其他日期依据P3完整证明及当前逐文件hash，不重新请求历史。本轮只关闭sensor、readiness和只读预演这一片，P4整体开放、P5未进入。上一片已提交d93cd771未推送，本轮尚未提交。下一片是本表可恢复历史登记执行器、隔离两日样本与4067日冻结全量执行清单；正式登记按精确阶段批准。本表row_count写入/读回须随执行器接入，不能用shared engine已有本表身份推定已完成。


<a id="moneyflow-stock-history-events"></a>

## 61. P4传统个股可恢复历史登记、两日样本和4067日冻结执行清单（2026-10-12）

### 61.1 目标、依据、范围与编码前约束

上一片16文件已提交e22a68e3，未推送。管理员批准开发本表可恢复登记执行器、隔离两日样本与4067日全量冻结清单。依据原方案§6/§14、LLD§28/§31/§59/§60、当前已验收六表planner/publisher、接入模板7A和性能规范。新增bootstrap/moneyflow_stock_event_plan.py与bootstrap/moneyflow_events.py固定入口；共享moneyflow_event_plan.py保持原结构。本表单源独立，不新增asset/job/sensor/CLI，不改20字段、金额万元/数量手、NULL/负值/源净量和净额，不引入股票池过滤。

4,067日共12,241工作项，不能组成一个可APPLY的旧格式plan：现行max_work_items=4096会提前拒绝，直接提高上限又会突破256次读取。当前批准上限适用于每次独立APPLY，因此全量冻结清单由五个有序独立plan组成：1000/1000/1000/1000/67日，依旧覆盖同一个moneyflow数据集，不能解释成五数据集。各plan共享同一P3来源证明/截止/正式instance身份，按原生日期排序无重复无遗漏。planner只读一次完整proof，再用原_assemble按范围冻结；不重复五次扫描2.75GB文件。不改变原六表清单和预算，不重置同一个plan的读取计数来绕过门禁。

| 硬口径 | 当前代码落点及正反测试 |
| --- | --- |
| 默认只读、固定本表身份 | build_stock_moneyflow_event_plan/build_stock_moneyflow_event_plans/validate_stock_moneyflow_event_plan→原planner；report_stock_moneyflow_history_events→原publisher、apply=False；异源plan/其他instance/nonbool apply拒绝，不接Definitions |
| 全量有界五单元 | plural builder一次proof、1000来源日切段；每段max4096项/256读/600秒、内层100日期/120秒；4067来源日精确覆盖、单一4067日plan拒绝、不同源revision保持、尾段不造空日 |
| 行数事实 | proof每日期row_count；原_row_count/materialization/check metadata直接使用，state读回dagster/row_count、source_row_count与checked_row_count；加入moneyflow到两处固定验证集合，错误已有计数拒绝，不覆盖 |
| 物理绿后才登记 | 每plan重验P3全部8134文件hash/436控制及最近20来源日完整20字段/date+code/冻结行数；check阶段只对本plan与最近20来源日的交集执行同一SQL/冻结计数，不扩到更早日期 |
| 可恢复及幂等 | 原publisher原生分区/mat/check为完成事实；分区100日提交、每event持久化，plan.json/checkpoint.json fsync+os.replace；取消/真实进程退出/观测失败后重读native只补差集，checkpoint不能冒充完成 |
| 唯一writer和实例 | 原moneyflow writer全命名空间互斥、每批检查两job active，真实storage身份不包含event ID；计划/control/path/symlink/文件hash/旧revision/旧check target变化拒绝 |
| 进度/拒绝 | 每提交和批量读回输出stage/current_date/layer/completed/total/percent/updated_at/elapsed/reads；观察回调失败不回滚事件，checkpoint失败停止但保留已提交event；超时/读取/写入/RSS预算拒绝 |
| 样本和容量 | 存档5572行fixture构造隔离两日5571/5572差异，20列metadata及精确原生check target、累计10项/8event；1000日真实临时文件/native容量、4067日五plan覆盖和恢复；真实正式两日只读取实际计数，不能用合成计数冒充 |
| 完整门禁 | 原六表events和本表definitions/sensors/preview回归、完整受保护catalog/static、隔离defs、默认Ruff；65旧JSON、12旧冻结清单和DG源码hash保留；主体依赖矩阵/Prod/API/CLI不变 |

CodeGraph explore/impact覆盖shared plan、publisher、THS/DC/板块/行业/概念/大盘fixed adapters、proof/native state与测试；别名impact不完整，以当前实际imports和六表源码补核。此次仅完成已批准本表fixed adapter和metadata计数门禁，不改已有planner/publisher参数或原六表revision/limits。

### 61.2 配置与成本审计

| 项 | 设计上限/拒绝/测量方法 |
| --- | --- |
| 本表新切段常量 | MONEYFLOW_STOCK_EVENT_PLAN_MAX_DATES=1000，唯一来源run_contracts/moneyflow.py；源码持久化，无env/Settings/DB/运营覆盖，唯一生产消费者build_stock_moneyflow_event_plans，导入生效，不reload正式workspace。每个plan显式entries/limits运维可见；测试999/1000/1001/4067边界、一次proof、exact date coverage/固定旧预算 |
| 常量依据与依赖 | 当前最坏1000日且含20最近检查：3*1000+40=3040项，按现行publisher全新登记最多251 helper读取，均低于4096/256；无recent的1000日3000项/225读，尾67日241项/53读。依赖100日期batch、20来源日check、256读取及4096工作上限；不是源请求参数 |
| 真实来源/范围 | P3 operation history-full-20261009、cutoff2026-09-30、cohort05dacb35cebe7deb9a581329621fc775dd86311e80b8a7810e9b47abb9b2a618；2010-01-04..2026-09-30共4067日、每层14089300行、217unit、8134文件/2750606591B、436control；不访问Prod/Tushare |
| 读取/SQL | 全量五子清单共用一次完整proof；两日sample单独重验，重建一致性检查同样重读proof；正式预览分别validate重验proof，不缓存掉真实hash。一个sample default preview7native；四个1000日plan各23native、尾67日7native；全量clear list default preview99native，不是底层SQL数。完整后全范围native差集另85读；不逐日期readiness |
| 写入量 | 本轮正式0；批准后sample2分区/4mat/4check=10项/8event，全量4067分区/8134mat/40check=12241项/8174event；前四plan各3000项/2000event，尾241项/174event。只有本表已有文件登记，不写Parquet或其他源 |
| APPLY预算 | 五独立plan各≤600秒/256native/4096项/100日期批/批120秒/RSS768MiB；完整列表静态最多3000秒/1280读/12241项。全新登记预计225*4+53=953native，外部85读及维护检查另计。批准全量前用样本真实成本再准入，不能把隔离SQLite耗时当PG SLA |
| 内存/文件/spill | 原DuckDB512MB/1线程/0spill，单JSON完整proof/plan32MiB，checkpoint256KiB；native每次≤100条、物化条目只保存4067级file facts而不是14089300业务明细。候选生成/提升为0，正式只读existing writer.lock rb共享开，不创建目录/锁/control |
| 恢复与跨单元 | 每单元独立plan_hash/plan/checkpoint，未完成单元先重读native差集再续跑；已完成单元重放零写且身份保持，再推进后续。全量清单记录五子plan顺序/hash/路径和覆盖总数；没有另一份“已完成”状态表，也不以清单完成标记代替native最终85读对账 |
| 冻结产物/批准边界 | 本轮只在仓库reports保存两日plan、五个分段plan和汇总冻结执行清单，记录各内部hash/外部sha256。正式staging/PG/partition/event写入、source/job/sensor/reload/enable/pool/安装均0；正式sample与五单元full分别按清单批准 |

官方依据：[Dagster instance/runless API](https://docs.dagster.io/api/dagster/internals)、[metadata](https://docs.dagster.io/guides/build/assets/metadata-and-tags)、[asset checks](https://docs.dagster.io/guides/test/asset-checks)。本轮用已安装SDK和隔离native storage确认，不升级依赖。全量清单是范围和审批依据，不是正式完成事实；结果执行后回填，P4整体开放、P5未进入。


### 61.3 本开发片验收完成

本表固定planner/validator、五单元builder及登记入口已接入。共享engine只将moneyflow加入已有行数验证集合，原六表参数/revision/预算保持。物化记录20个observed_columns和冻结逐日行数，检查使用SQL读回计数并绑定精确storage_id/run_id/timestamp；默认apply=False，异源、storage、文件/control、行数、旧check target变化与读取截断拒绝。

| 验收项目 | 实际结果 |
| --- | --- |
| 本表执行器 | 57项通过，246.79秒；取消、真实子进程退出、丢失/错误checkpoint、保存或观察失败、续跑/幂等、active/writer互斥、错误计数、跨六表拒绝、999/1000/1001/4067边界及一次proof |
| 原链回归 | 原六表events及本表definitions/sensors/preview共384项通过，415.35秒；隔离SQLite/Lake/staging，不请求真实源 |
| 隔离两日 | 存档09-30源构造5571/5572行两日，20列、4mat/4check精确target、reject0；10/10项、0.2471秒/53读，重放0.1893秒、0新增，物理/来源control保持 |
| 1000日最坏单元 | 980单行旧日加最近20日5572行，共112420行；3040/3040项、2040event、251native读；11.8888秒，2074次原子保存/0.8936秒，最长0.0135秒 |
| 4067日五单元 | 合成日期容量，不是正式来源历史；115487行、12241/12241项、8174event、953native读，单元读取[225, 225, 225, 225, 53]，每单元均在4096项/256读/600秒内；仅最近20日40checks |
| 持久化/内存 | 五单元APPLY合计58.4785秒；8313次原子plan/checkpoint保存，累计3.1162秒、最长0.0045秒；RSS峰值635.2MiB<768MiB |
| 正式只读冻结 | 两次完整重建样本与五子plan相同；sample预检7读，五子plan23/23/23/23/7读，共99读；均completed0/formal_writes0。首次驱动55.9364秒；完整门禁通过后最终等值重建56.1223秒，六子plan及总清单内外hash保持，PG只读/禁自动DDL |
| 物理/原清单 | 8134文件/2750606591B和436来源control保持，文件sha256/bytes同时匹配上一P3-backed正式审计；原六表12份sample/full重建验证通过、65份旧报告逐字保留，正式events目录清单不变 |
| 完整门禁 | 受保护catalog12项/516子断言、static113项/15批通过；逐批resource gate、拒绝区域和退出码通过。隔离Definitions、六份改动Python默认Ruff与全DG致命检查通过；最终1182源码/测试hash保持，根CodeGraph同步 |

隔离容量使用合成日期、较早单行文件和最近20日存档5572行样本，测量登记算法规模；不等于4067正式来源日的业务覆盖或正式PG耗时。正式清单覆盖的是P3实际2010-01-04..2026-09-30来源日，每层14089300行；09-29/09-30真实文件只读冻结行数为5571/5572，样本源值仍须正式登记后读回。只有最近20实际来源日追加完整字段SQL，早期依据P3闭合证明及当前逐文件hash，不补THS缺日或重算任何资金值。

[执行器验收报告](../../reports/moneyflow_p4_moneyflow_event_registration_executor_evidence_20261012.json)保存容量/恢复/原生读回、8134物理/436控制事实、原12清单、完整门禁及源码hash。全部正式Lake/staging control/partition/event写入、Prod/Tushare请求、正式job/sensor evaluation、reload/enable/pool/安装均0；主体依赖矩阵、Prod DatasetDefinition/ExecutionPlan、API/CLI及前端不变。开发中两处测试表达错误已修正并整套重跑：合计953读不能与单元256读上限混比，跨源测试引用真实已存在的固定函数名。

### 61.4 冻结清单与下一阶段

六份子清单沿用既有可恢复事件plan格式；全量总清单使用stock_moneyflow_frozen_execution_list_v1，仅记录有序范围、子清单路径及内外hash，不作为完成状态，不可直接传给publisher。正式APPLY时核对总清单manifest_hash和文件sha256，再按顺序给固定publisher传入各原格式子plan；每个子plan独立重验当前物理/控制证明和native差集，已完成单元重放零写，失败单元先续跑，未领取单元不启动。

| 清单 | 冻结范围 | 内部plan_hash | JSON文件sha256 |
| --- | --- | --- | --- |
| [两日样本](../../reports/moneyflow_p4_moneyflow_event_registration_sample_plan_20261012.json) | 2026-09-29..2026-09-30；2来源日；11143行/层；10项 | 45aadf69d0f719f5cecf525932c6ce65a2b40b33915d201602b694d12ae63444 | a4951d3a1ab8043666977f95b47839efad29e128416cda42029b35f1921309de |
| [full_unit_01](../../reports/moneyflow_p4_moneyflow_event_registration_full_unit_01_plan_20261012.json) | 2010-01-04..2014-02-24；1000来源日；2149165行/层；3000项 | 698ce6c0ba7b04e895c4b08027278255c54b7d40e26669cfa153e5acfe844edf | f1965bd2c5f8c601647207bad830e9d94871b77175fc68cd1abcc2b53c1404af |
| [full_unit_02](../../reports/moneyflow_p4_moneyflow_event_registration_full_unit_02_plan_20261012.json) | 2014-02-25..2018-03-27；1000来源日；2625320行/层；3000项 | 1f054cd3bfb1d52bf31df9a276021efa58832de9be0c64ff26b9cbf1680c68e9 | 23ab172f749fe68c516e006fcd5210b6ddb8f992197c302cdd53b07962223df5 |
| [full_unit_03](../../reports/moneyflow_p4_moneyflow_event_registration_full_unit_03_plan_20261012.json) | 2018-03-28..2022-05-12；1000来源日；3910246行/层；3000项 | 0d0ae62d5f9fdcdde3c6812288f1fd45dcb8f7dfa53eef57e7500a9f15115de4 | 49746c56591a3d9bf6f5b77dc18d26fcc135489a1da7115ca462c5ed31f38cae |
| [full_unit_04](../../reports/moneyflow_p4_moneyflow_event_registration_full_unit_04_plan_20261012.json) | 2022-05-13..2026-06-26；1000来源日；5042058行/层；3000项 | cfefb1077989bed00b5070d9a26917afc60bbc4bb70685346e06290d5255c5fc | 64c4909ddb4bc35e75175979751f67d11faab4f201c7014125e25177664aa5bf |
| [full_unit_05](../../reports/moneyflow_p4_moneyflow_event_registration_full_unit_05_plan_20261012.json) | 2026-06-29..2026-09-30；67来源日；362511行/层；241项 | 026108aeccb54667ee9fba4ff4ac24be8c564040d3a06447e2f9a1d4f278e216 | 81b0b68726d1d6cc8bc54e45717fa8ea1a3da692ab663f2911e4240bbddd2595 |

[4067日冻结总清单](../../reports/moneyflow_p4_moneyflow_event_registration_full_plan_20261012.json)：manifest_hash=578f70c1119a5cd901726c2103fd0703ac309b348c6cc4d3b3d70cc26245ea55，文件sha256=c1fcd6a100533b1a7556f832e4e52590d960884ea022a6bab484256980fd0f90，4361B。精确覆盖4067分区/8134物化/最近20来源日40checks，共12241工作项/8174event；五子清单无重复无遗漏，同一正式storage身份/cohort/截止，仍是一个独立数据集。全量全新APPLY预计953helper读，完成后另做85次全范围native差集读回；单元预算不得互相借用，最大静态总预算1280读/3000秒，原读取/时间/内存/写入门禁不变。

正式只读冻结工作目录为/Users/congming/github/goldenshare/lake_console/orchestrator，命令`.venv/bin/python3 -B /private/tmp/moneyflow-events-20261012/formal-launch.py`，临时驱动/日志在/private/tmp，只开既有writer.lock为只读共享锁，不创建正式目录或状态。驱动重建并比对冻结内容，拒绝覆盖已存在但不相同的清单；正式PG adapter为writable=False、should_autocreate_tables=False。该命令可复现本轮冻结证据，正式登记后completed应按native事实变化，不能仍要求completed0。

本开发片关闭，P4整体仍开放、P5未进入。上一片e22a68e3已提交未推送，本轮六份Python、两文档、七份冻结JSON和一份验收报告尚未提交；其他工作区修改保留。下一阶段按冻结两日清单获批后登记2分区/4mat/4check、读回精确身份/target/20字段/行数和两层四readiness，并实际重放0新增。执行前复核持久sensor未启用、两job无active、维护窗口、当前源码/storage/hash、writer互斥和staging至少32MiB空间，再冻结具体正式驱动命令；本轮没有构造或调用正式APPLY命令。

两日样本批准不含全量。样本正式完成后，全量原冻结清单hash保持，预期剩4065分区/8130物化/36checks，共12231项/8166event；实际按native差集为准。再以样本正式PG成本测算五单元、独立批准全量并最终全范围对账。sensor启用、正式job、reload与P5保持独立阶段。


<a id="moneyflow-formal-sample"></a>

## 62. P4传统个股正式两日历史登记与读回验收（2026-10-13）

### 62.1 已批准范围、依据与执行约束

上一开发片16文件已提交feb54805，未推送。管理员本轮明确批准按原冻结两日清单正式登记并读回；仅2026-09-29/09-30的cn_a_moneyflow_trade_days、raw_tushare_moneyflow和silver_moneyflow各2物化、各2 blocking检查。原文件每层5571/5572行、20字段、reject0。sample plan_hash=45aadf69d0f719f5cecf525932c6ce65a2b40b33915d201602b694d12ae63444，外部sha256=a4951d3a1ab8043666977f95b47839efad29e128416cda42029b35f1921309de；全量manifest_hash=578f70c1119a5cd901726c2103fd0703ac309b348c6cc4d3b3d70cc26245ea55、文件sha256=c1fcd6a100533b1a7556f832e4e52590d960884ea022a6bab484256980fd0f90，五子清单只读，不APPLY。

| 硬约束 | 当前实现与本轮核验 |
| --- | --- |
| 精确两日写入 | 固定report_stock_moneyflow_history_events/STOCK_MONEYFLOW_AUTOMATION；driver再次限制2日/2asset/2check/专属partition，最多2key+8event；不传五子plan或总清单进入APPLY |
| 源码与真实实例 | 已接受1182源码/测试快照，运行时已加载模块hash一致；dev-interface，feb54805必须为当前HEAD祖先，全部1182源码hash保持。既有daily_basic_event_instance对应正式home、PG goldenshare_dagster，禁自动DDL/初始化，readonly使用default_transaction_read_only=on |
| 维护/互斥/空间 | 三个本表sensor源码STOPPED且持久状态不得RUNNING；两job无active，既有writer.lock独占非阻塞测试通过、publisher内真正独占；挂载、无symlink、同设备、staging至少32MiB。当前管理员精确批准为维护窗口 |
| 只读先行 | 默认驱动预检sample，原publisher重验8134文件/436控制及最近20日完整SQL；4067日全scope使用85次批读native差集，原六表98次批读身份对照，不逐日readiness |
| 行数和身份 | 4mat验证20 observed_columns/source及row_count/file/cohort/cutoff/checkpoint/reject/Silver raw_sha256；4check须SUCCEEDED/passed/blocking、checked_row_count与精确storage_id/run_id/timestamp target；两日两层4ready |
| 可恢复与重放 | 原publisher逐key batch/逐event提交、同plan_hash plan/checkpoint原子持久化；异常保留native事实，重复同命令补差集，不删事件。实际重放0key/0event且身份保持；再独立新只读进程复验 |
| 保留事实 | 73既有JSON/既有CSV、1182源码/测试、P3全部15608文件/来源控制、原六表native身份及24旧event控制保持；只新增本sample的plan/checkpoint |
| 范围外 | 不导出/请求Prod或Tushare、不写Parquet、不启动job或执行sensor、不reload/启用、不改pool/配置/契约，不进入全量/P5 |

CodeGraph explore核对固定publisher→共享engine→native读回、adapter/readiness及实际imports；driver只编排既有已验收入口，不改正式Python/定义/catalog/字段合同或主体依赖矩阵。依据[Dagster instance/runless API](https://docs.dagster.io/api/dagster/internals)、[checks](https://docs.dagster.io/guides/test/asset-checks)、模板7A及性能规范；使用现有SDK，不安装/升级。

### 62.2 成本、完整命令与阶段顺序

| 项目 | 上限与拒绝策略 |
| --- | --- |
| 写入 | 最多2partition+4mat+4check=10项/8event，仅登记既有4日层文件；源请求/候选/Parquet写入0，只新增events/<sample_hash>/plan.json、checkpoint.json |
| 来源 | cutoff2026-09-30/cohort05dacb35cebe7deb9a581329621fc775dd86311e80b8a7810e9b47abb9b2a618/operation history-full-20261009；样本11143行/层。全量4067日/14089300行每层仅读 |
| 原预算 | 100日batch/4096项/256native读/600秒/每unit120秒/RSS768MiB；DuckDB512MB/1线程/0spill；隔离sample53读/~0.25秒不是正式PG SLA，记录真实APPLY/重放/driver耗时 |
| 外部审计 | 本表完整范围85native读、sample5读、原六表98次批读，mat/check每请求limit100；sensor仅native一次只读inventory，超过2000条拒绝。全P3文件只核对sha/bytes、不把业务明细读到Python |
| 事务/恢复 | PG statement_timeout10秒；分区batch和每event独立提交，无全历史长事务，checkpoint fsync+os.replace。失败不回滚既有事件或Parquet，按native差集续跑，不信任checkpoint完成数 |
| home/目录 | 工作目录/Users/congming/github/goldenshare/lake_console/orchestrator；正式home=/Users/congming/.goldenshare/dagster_home；Lake=/Volumes/datasource/data_lake，staging=/Volumes/datasource/data_lake_staging |
| 最终验收 | 新进程writable=False，4mat/4check/4ready、85次全scope缺口、sensor/active/source/native/物理/control复验；仅读模式不创建正式目录/锁/control |

临时driver由本任务负责，仅/private/tmp保存本次证据，不进入active Definitions或新增正式CLI/配置；样本收尾后不作为日更入口，不可用于全量。命令：

1. 默认只读预检：`.venv/bin/python3 -B /private/tmp/moneyflow-formal-sample-20261013/run.py`。
2. 预检绿后执行已批准两日及实际0新增重放：`.venv/bin/python3 -B /private/tmp/moneyflow-formal-sample-20261013/run.py --apply`。中断后用相同清单/hash重跑此命令，以native事实补差集。
3. 独立新进程只读复验：`.venv/bin/python3 -B /private/tmp/moneyflow-formal-sample-20261013/run.py --verify`。

全量子plan只核对外部sha、内部plan_hash和总manifest_hash，不执行。样本后预期完整scope完成10/12241项，剩4065partition/8130mat/36check，共12231项/8166event，以native差集为准。执行结果随后回填，P4整体开放、P5未进入。


执行前工作区核验：另一任务新增f3bd42cb文档提交，仅改两份周线文档；1182验证源码hash全部保持，因此使用实现提交feb54805作为祖先及源码hash锚点，记录实际execution HEAD，不把HEAD字符串相等当作源码等价。另一任务将pyproject/uv.lock拟升级至1.13.26，实际已验收.venv仍Dagster1.13.18/Postgres0.29.18/DuckDB1.5.2；本任务不安装/同步或修改该依赖变更。直接现有解释器，并在每次分区/event写入前核验这三个runtime版本；版本变动则停止，已提交native事实保持。依赖文件当前hash和执行版本落入证据。


### 62.3 执行前环境变动与当前阻塞（未登记）

默认只读预检通过，sample完成0/10项，缺2分区/4物化/4检查；全范围缺4067分区/8134物化/40检查。随后另一已授权升级任务将共享.venv从Dagster1.13.18/Postgres0.29.18切换为1.13.26/0.29.26，DuckDB仍1.5.2。本任务正式命令在任何instance打开、分区或事件写入前被verify_runtime拦截；没有apply.json、没有样本checkpoint，本次正式写入0。此前62.2末段是预检时版本，不能据此认定当前仍1.13.18。

升级后的.venv为软链接，实际环境目录是本项目venv.bak/dg-1.13.26。受保护启动器tests/stock_suspend_confirmed_test_runner.py的policy_for只允许读取PROJECT/.venv；完整catalog门禁第一批在启动Python时被sandbox-exec拒绝，尚未执行8个测试，不是业务断言失败。既有启动器不得绕过；新SDK下隔离功能测试仍在运行，结果随后落报告，不能代替完整门禁。本任务不回退/安装/移动环境，不修改其他任务的pyproject、uv.lock或升级记录，不将1.13.18的完整门禁结果冒充1.13.26的通过结果。

#### 待管理员确认的最小修正方案

这是升级后受保护测试启动器的兼容修正，尚未修改正式源码。目标仅是让当前隔离门禁支持已存在的软链接虚拟环境，不能扩大正式数据访问能力。

| 项 | 具体范围 |
| --- | --- |
| 实现 | tests/stock_suspend_confirmed_test_runner.py的policy_for及其路径校验；解析当前PROJECT/.venv，验证实际目录后仅追加该精确环境目录的只读权限；不得放开整个venv.bak、仓库、/Volumes、正式.goldenshare或网络，不新增CLI/env配置 |
| 拒绝策略 | 环境不存在、目标不是目录、目标越界、环境标识不符或执行中软链接目标变化时拒绝；原源码逐文件白名单、隔离临时区写权限和正式资源拒绝保持 |
| 测试 | 真目录与当前软链接环境正例；越界/不存在/非目录/错误环境及变化目标反例；I03-I08原隔离测试、完整catalog与static门禁复跑，逐批核对resource gate和denied区域；所有套件使用原启动器，不用直接pytest代替保护 |
| 验收 | 新SDK下本表57项、原六表及本表384项、完整catalog12项/516子断言、static113项、隔离Definitions和Ruff；更新受影响源码快照并保留旧基线，原冻结JSON和来源/物理事实不变 |
| 继续条件 | 上述修正经确认且门禁全绿后，固定新运行版本、重做正式只读预检，再执行原已批准两日登记/读回/0新增重放/独立复验；不进入全量、不启用sensor |

CodeGraph sync/status已确认根索引最新；impact policy_for覆盖run_isolation_child/run_isolation_batch/run_startup_gate_batch/main，共6个符号。当前实际调用与policy源码再次核对。该修正只涉及测试启动器，不改变业务数据集、生产契约、API/CLI和主体依赖矩阵。依据本目录AGENTS“有专项受保护测试启动器时…不得绕过它直接运行pytest”及设计确认门禁，修正设计待确认；不能把样本登记批准扩大成隔离安全边界修改批准。


### 62.4 已批准修正与复验范围

管理员随后明确答复“批准修正并继续两日登记”。按62.3实施最小修正，仅变更tests/stock_suspend_confirmed_test_runner.py和tests/test_stock_suspend_confirmed_isolation.py：验证当前.venv真目录或直接指向本项目venv.bak子目录的软链接、pyvenv.cfg为普通文件且prompt=orchestrator/include-system-site-packages=false、Python与当前解释器一致；只允许这个精确环境真实目录的读取。记录真实路径、目录dev/inode、配置sha256和解释器，启动子进程前再次比对身份；执行命令固定已验证环境真实路径，软链接更换不能改道到另一目录。不新增CLI或env/Settings配置，不放行整个venv.bak，也不修改既有数据/网络拒绝或隔离区写入能力。

10个环境路径正反案例与原6个退出案例均由原保护启动器执行；测试只在已允许临时区构造环境路径，不安装解释器或依赖。复验发现原基础resource白名单缺少当前paths.py的静态导入闭包，补入moneyflow.py、asset_column_schemas.py、column_schema.py和stock_monthly.py四个已存在源码的精确只读路径，直接阅读当前imports确认，无source执行请求/资源构造副作用、不放行目录。此处属于原启动器准入修正，不修改这些业务文件或contract。最终还需I03-I08、完整catalog/static、两份测试默认Ruff及所有原冻结事实对账全绿。

共享SDK升级后功能回归已完成：本表57项通过（271.69秒），原六表events及本表定义/sensor/preview384项通过（417.41秒）；这些业务源码与原1182快照相同，仅上述2测试文件因已批准修正允许更新。原1.13.18结果保留，新增1.13.26证据单独记录，不能覆盖旧验收报告。新版本隔离Definitions和全DG致命Ruff通过。门禁最终完成后，正式执行驱动绑定1.13.26/0.29.26/1.5.2及本轮新增源码快照，再只读预检与原两日APPLY。


### 62.5 正式两日登记收尾完成

2026-10-13上海时间00:39完成两日登记，00:40完成实际重放，00:41完成独立只读复验。实际使用Dagster1.13.26、dagster-postgres0.29.26、DuckDB1.5.2；共享升级由另一任务完成并提交082cb66d，本任务没有安装、切换环境或启动/重启服务。开始时的环境版本拦截与隔离门禁故障记录保留；管理员批准修正后才继续，未绕过保护。

| 验收 | 实际结果 |
| --- | --- |
| 2026-09-29 | 原始层和标准化层各5571行；物化storage_id分别7458801/7458802，检查execution_id分别1599481/1599482 |
| 2026-09-30 | 两层各5572行；物化storage_id分别7458803/7458804，检查execution_id分别1599483/1599484 |
| 正式写入 | 2个动态分区、4条物化、4条通过的blocking检查，完成10/10项；只新增本样本plan.json/checkpoint.json。每条检查都绑定对应物化的storage_id/run_id/timestamp，行数与冻结清单相符，20字段及来源hash/截止/cohort一致，reject0 |
| 就绪 | 两日两层共4项均ready；新进程writable=False独立复验事件身份、检查target、就绪、checkpoint全部一致，正式写入0 |
| 重复执行 | 实际再次APPLY同一sample plan，新增分区0、事件0；原4物化/4检查身份完全不变，checkpoint完成10/10 |
| 实测成本 | APPLY10.7393秒/53次helper读取，实际重放10.4997秒/53次；整个执行驱动含前后只读审计45.6053秒，峰值496.8MiB<768MiB。独立只读驱动16.9933秒，峰值418.5MiB；进度60条、完成量单调 |
| 保留 | P3全部15608文件sha256与字节数保持；848来源控制、24旧事件控制、原六表原生登记身份、73旧JSON与1CSV全部保持。只有已批准的2测试文件更新，其余1180源码hash不变；新增样本控制文件恰为2个 |
| 完整门禁 | 新SDK下57项执行器、384项原链回归、catalog12项/516子断言、static113项/15批、I03-I08及新增10路径+原6退出案例全部通过。逐批resource gate和拒绝区域核验通过；隔离Definitions、2测试默认Ruff、全DG致命检查和文档检查通过 |

隔离启动器最终基础源码白名单为38个精确文件：补齐资源真实导入闭包的9个现存源码，不放行源码目录。虚拟环境只读权限只针对当前已验证真实目录与软链接入口；严格解析所需的目录祖先只允许metadata，不允许读取目录中的数据。真实环境路径、标识、配置摘要与解释器会在启动前再次核验；错目标、错标识、缺文件和执行前变更均有负向案例。SDK在本次每次分区/event写入前核验；当前已加载正式源码及1182源码/测试hash在阶段前后与最终再次核对，源数据集代码及契约没有变化。

[正式样本验收证据](../../reports/moneyflow_p4_moneyflow_event_registration_formal_sample_evidence_20261013.json)保存批准、版本变动与修正、新版本完整门禁、2日实际计数、8事件精确身份/target、原六表身份、物理/control/源码保留、实际重放及独立复验证据。样本与全量manifest、五子plan内外hash全部保持，既有正式PG identity没有变化。本轮执行头082cb66d含另一任务的依赖升级提交，实现提交feb54805仍是祖先；本任务新增2测试、2文档和1报告待提交，未推送。

本两日样本阶段关闭。P4整体仍开放、P5未进入；没有请求Prod/Tushare、写Parquet、运行job、执行或启用sensor、修改pool、进入全量。原三个sensor源码STOPPED，正式持久状态本轮前后均未出现RUNNING，本任务没有reload或改变调度状态。

下一阶段是原4067日五单元冻结清单的全量历史登记，须单独批准。当前原生差集：完成10/12241项，剩4065分区、8130物化、36检查，共12231项/8166事件；全量终验另85次批读。每单元仍100日期批、4096项/256读/600秒/768MiB，静态总上限1280读/3000秒，不扩大预算。两日样本实测含完整文件证明重验，不能按“4067/2倍总耗时”推算全量，更不能把隔离SQLite耗时当正式PG保证；执行驱动按五子plan原顺序逐单元准入、原生差集续跑、逐单元真实计时，超限即停并保留提交事实。全量清单不变，sensor启用及真实日更仍为后续独立阶段。


<a id="moneyflow-formal-full"></a>

## 63. P4传统个股全量历史登记（2026-10-13）

### 63.1 本轮批准与固定执行约束

管理员已要求先提交样本修改，再批准原冻结全量清单执行。五文件样本片已提交9f904f2e，未推送。本轮只执行§61的五个子清单；总manifest是执行顺序清单，不能直接传给publisher。manifest_hash仍为578f70c1119a5cd901726c2103fd0703ac309b348c6cc4d3b3d70cc26245ea55，五个子plan内外hash和原预算不变。4067来源日、每层14089300行、8134物化和最近20来源日40检查；原样本10项保持，预期本轮新增4065分区/8130物化/36检查。以原生差集为准，不以checkpoint冒充完成。

| 硬约束 | 实现与核验 |
| --- | --- |
| 逐子单元执行 | 原report_stock_moneyflow_history_events及共享engine，不改正式源码。临时driver仅按ordered_units顺序传原child，写入代理限制当前child的日期、2asset、专属partition及最近日期2check；单次写入计数不得超过child原工作范围 |
| 原预算 | 每child日期批100、4096项/256helper读/600秒/单批120秒/RSS768MiB，DuckDB512MB/1线程/0spill，PG statement_timeout10秒。五次初始APPLY静态上限3000秒/1280读；超限停止，不增加限额，不用反复重置计数绕过预算 |
| 预检 | 固定当前1.13.26/0.29.26/1.5.2运行版本，复核1182源码与上轮全绿门禁hash、5冻结清单hash/实例身份、互斥/挂载/同设备/32MiB可用空间。正式只读全scope85helper读及每child有限预演，全部通过后才能APPLY |
| 维护与范围 | 正式home=/Users/congming/.goldenshare/dagster_home、PG goldenshare_dagster；三个本表sensor不得RUNNING、两个job不得active；原publisher每批检查job、持有既有writer锁。无Prod/Tushare请求、Parquet写入、job/sensor执行或启用、reload、配置/定义/字段合同变更 |
| 持久化/恢复 | 分区按batch、event逐条独立提交，无全历史长事务。每child仅新增events/<hash>/plan.json与checkpoint.json；native身份是续跑依据。失败保留提交事实，同冻结child补差；事件误写不得直接删除回滚 |
| 独立验收 | 每child完成后有界原生批读核对所有mat的20字段/行数/来源hash/cohort/cutoff/checkpoint及check精确target；随后实际同child零新增APPLY重放，身份不变。重放是已完成单元的独立验收调用，沿用原600秒/256读，禁止用于重启未完成超预算unit |
| 全量验收 | 五child完成后全scope85次批读汇总4067keys/8134mat/40check；最近20日两层共40readiness，禁止4067日期逐日深扫。新只读进程再次核验全部身份、五个complete checkpoint、原样本和原六表身份/调度库存 |
| 保留 | 75既有moneyflow报告、15608 P3文件sha/bytes、848来源控制、26既有event控制、1182源码/测试及原六表native身份保持；最多新增五child共10个event控制文件。源码或环境变动则停止重新核验 |

使用CodeGraph explore核对固定入口→共享publisher→原生批读和readiness；调用面只在orchestrator内部，不影响主体依赖矩阵。官方依据为[instance API](https://docs.dagster.io/api/dagster/internals)和[checks](https://docs.dagster.io/guides/test/asset-checks)，模板7A和性能规范沿用。源/Parquet处理已由P3完成，本轮不新增字段或源参数契约。

### 63.2 完整命令、观察与外部审计成本

工作目录/Users/congming/github/goldenshare/lake_console/orchestrator，临时驱动仅/private/tmp/moneyflow-formal-full-20261013内保存本轮证据，不成为正式CLI或日更入口：

1. 原清单只读预检：`.venv/bin/python3 -B /private/tmp/moneyflow-formal-full-20261013/run.py`。
2. 顺序执行五child及各自零新增重放：`.venv/bin/python3 -B /private/tmp/moneyflow-formal-full-20261013/run.py --apply`。
3. 新进程只读独立复验：`.venv/bin/python3 -B /private/tmp/moneyflow-formal-full-20261013/run.py --verify`。

driver在每个child前后重新核验环境/已加载源码/全源hash和保留事实，publisher内每批active检查、每事件checkpoint和进度输出；/private/tmp另记逐child进度JSONL和阶段结果。取消后不领取新child；任何失败停止后续child。正常同命令续跑依赖native差集，不信任临时结果标记。原生终验每次完整scope85helper读；child状态21/21/21/21/5，外加最近检查最后child2读，五child合计91读。每child只读publisher另有active2读，五child预演合计101读；原六表身份98读。以上外部只读审核和零新增重放的成本与初始APPLY分列，不隐藏在1280读预算内；每个独立调用仍有界。全范围event明细只保存有限元数据，不读取业务明细到Python；全P3文件以sha/bytes证明不变。

执行结果待回填。此前样本和冻结证据保持历史原文；本轮批准不包含sensor启用或P5真实日更，P4整体仍开放。


#### 63.2.1 最终就绪窗口限制与只读收尾

五child已全部登记、读回、实际重放0新增；全scope已读回12241/12241项。临时driver最终调用readiness时一次传20日，现行batch_moneyflow_readiness只允许MONEYFLOW_SENSOR_WINDOW=10，因此抛readiness_window并停止。这是临时审核调用粒度错误，所有正式登记已提交且无须重做，不修改现行窗口、sensor或源代码。原失败apply.json/log原样保留，不能把其passed=false改为通过。

只读收尾按当前10日合同拆成2个批次，合并最近20日两层40项readiness；每批每层mat/check各1次helper，合计8次。只使用daily_basic_event_instance默认writable=False，重新核对全范围事件、五checkpoint精确内容、原样本事件身份、原六表、全部物理/control/hash和调度库存。样本身份核验与全量partition总数分别判断，避免把新增历史分区当成样本身份变更。首次收尾结果冻结，再由独立新只读进程比较全部身份和36个event控制hash。正式publisher与原预算均不变，后续不再APPLY。

实际收尾命令（同§63.2工作目录/home）：`.venv/bin/python3 -B /private/tmp/moneyflow-formal-full-20261013/run_closeout.py`；独立复验为`.venv/bin/python3 -B /private/tmp/moneyflow-formal-full-20261013/run_closeout.py --verify`。临时驱动拒绝--apply并且只打开只读instance；20日期拆分严格使用当前MONEYFLOW_SENSOR_WINDOW，不引入新配置。原初始APPLY脚本保留，未在运行中修改。


### 63.3 全量登记与独立验收完成

2026-10-13T01:46:04.879258+08:00，按原冻结五child顺序完成。正式结果为4067个动态分区、8134条物化、最近20来源日40条通过的blocking检查，共12241/12241项；每层14089300行，与来源证明一致。原样本2分区/4物化/4检查保持身份，本轮新增4065分区、8130物化、36检查。没有填造源缺失日。

| 单元 | 新分区 | 新事件 | 首次登记实测 | 实际同清单重放 |
| --- | --- | --- | --- | --- |
| 1 | 1000 | 2000 | 45.903秒/225读 | 15.670秒/225读，新增0 |
| 2 | 1000 | 2000 | 40.197秒/225读 | 16.650秒/225读，新增0 |
| 3 | 1000 | 2000 | 46.066秒/225读 | 16.413秒/225读，新增0 |
| 4 | 1000 | 2000 | 47.453秒/225读 | 12.448秒/225读，新增0 |
| 5 | 65 | 166 | 11.397秒/53读 | 8.126秒/53读，新增0 |

五次首次APPLY合计191.017秒/953次helper读；五次零新增重放合计69.307秒/953读。全部原预算通过；helper读取不等于底层SQL语句数。包括预检、前后读回、保留核验与重放的完整driver为349.087秒，首次driver最终审核因readiness_window停止，其整个进程峰值未记录；五次正式publisher全程执行768MiB内存门禁。随后只读收尾27.001秒、峰值556.5MiB；独立新只读进程23.642秒、峰值540.3MiB，均低于768MiB。各child完成量单调，逐event/batch持久化与进度记录通过，记录最大间隔13.256秒。

所有8134物化逐条核对20字段、精确行数、文件/上游hash、cohort、cutoff和来源checkpoint；40检查核对SUCCEEDED/passed/blocking、checked_row_count及storage_id/run_id/timestamp target。逐child真实零新增重放保持全部身份；最后完整scope85次批读及独立新进程再次读回一致，五个checkpoint均complete。最近20来源日两层40项readiness全部通过；旧历史未逐日补check，不把每个历史日宣称为严格ready。

全部15608 P3文件sha256/bytes、848来源控制、75既有资金流报告、26旧事件控制、1182源码/测试、原样本mat/check身份及原六表原生身份保持。恰好新增五child的10个plan/checkpoint控制文件。三个本表sensor仍源码STOPPED，持久库存没有RUNNING，本轮前后106条sensor身份/状态库存一致；无active本表job。没有Prod/Tushare请求、Parquet写入、job/sensor执行或启用、reload、安装/升级或配置/契约变化。

最终readiness首次调用20日被现有10日上限拒绝；原APPLY报告passed=false和错误记录保持，并明确区分五个正式单元已完成与最终审核尚未完成。后续两次仅用新只读进程，按现行MONEYFLOW_SENSOR_WINDOW分为2批，合计8次readiness helper读、40项全部ready；正式写入0。样本mat/check身份与全量partition总数分别核对，新增checkpoint全文及36个event控制hash精确一致。初始运行脚本保持原样，修正限于临时只读审核调用粒度；正式publisher、清单和预算不变。

[全量正式验收证据](../../reports/moneyflow_p4_moneyflow_event_registration_formal_full_evidence_20261013.json)保存五单元、全范围8134物化/40检查身份、真实重放、独立复验、成本与保留证据。本轮只有两文档与此报告新增修改待提交，未推送；原样本片提交9f904f2e。七个数据集的历史登记均已完成；本表P4历史阶段关闭，整个P4仍需调度启用前收口，P5真实日更未进入。下一阶段应审计历史截止后的接续窗口、七族源/目标当前状态和调度准入，再按独立批准启用；不能把历史登记批准扩大为日更启用。


## 64. P4调度收尾：七表接续窗口与启用条件只读审计（2026-10-13）

### 64.1 目标、依据与执行边界

管理员要求先提交上一轮，再审计七表日更接续窗口和sensor启用条件。上一轮两份文档与moneyflow全量验收报告已提交为`7bcf268a`，未推送。本轮依据原方案§3、§8、§11、本文§2及§63.3、DG性能治理规范和当前源码，审计范围为正式日历、历史原生身份、最近检查、接续文件、已加载定义、持久化sensor状态、运行状态、专属池和锁。仅更新本节、方案§69及审计报告，不实施发现的修正。

正式只读审计于上海时间2026-10-13 09:09执行。数据库连接使用既有`daily_basic_event_instance()`默认只读模式、禁止自动建表；schedule storage复用相同只读连接。池容量用三条明确SELECT读取，事务`transaction_read_only=on`，没有调用可能执行reconcile写入的`get_pool_limits/get_concurrency_keys`。日历由既有`connect_configured_duckdb`读取，512MB、1线程、existing_no_spill、临时目录为已有`/private/tmp`、spill为0、禁止扩展下载；只取日期/计数元数据，不把业务全表拉进Python。锁用已有文件的只读描述符探测并立即解锁，不创建或截断文件，不调用会创建锁的writer helper。

审计未执行sensor评估、启用/停用、游标更新、reload、job、分区或event写入、Tushare请求、正式Lake/staging写入及安装。纯源码定义导入不等于sensor评估。Lake健康写入canary也未运行，因此本次目录/磁盘检查不能代替获准执行时的原有写盘门禁。

证据：[P4调度接续审计报告](/Users/congming/github/goldenshare/lake_console/reports/moneyflow_p4_scheduling_continuation_audit_20261013.json)。临时审计驱动及输出位于`/private/tmp/moneyflow-p4-scheduling-audit-20261013`，报告记录驱动摘要。临时序列化首次将SDK的浮点`create_timestamp`当成datetime，已阅读当前SDK定义修正并从头重跑；两次均无正式写入。成功审计阶段6.613秒、RSS峰值318.281MiB；资产/run有界元数据读295次，另sensor清单2次、池SELECT6次、只读事务确认2次，合计305次，不含两次只读GraphQL请求。该耗时不代表日更或真实网络性能。

### 64.2 接续窗口：已有历史结束，不等于新增数据已接上

七表bootstrap截止日均为2026-09-30，日更选择起点`MONEYFLOW_SENSOR_START=2026-10-01`。正式SSE日历10月31个日历日期完整且无重复；10月1日至7日没有expected交易日。审计时已完成的交易日为10-08、10-09、10-12；10-13是交易日，但当日分区应等上海22:00后才登记。当前代码的Raw/Silver更新选择在22:00前直接返回`before_window`，先前日期也不会在白天自动补采。注册器可以白天补已结束日期，22:00后优先当日。

| 数据集 | 已登记历史来源日 | 历史物化 / 最近绿检 | 当前应接续三日 | 今晚22:00后集合 | bootstrap保留的整日来源缺口数 |
| --- | ---: | ---: | --- | --- | ---: |
| moneyflow_mkt_dc | 839 | 1678 / 40 | 10-08、10-09、10-12 | 前三日加10-13 | 1 |
| moneyflow_ind_ths | 494 | 988 / 40 | 同上 | 同上 | 4 |
| moneyflow_cnt_ths | 495 | 990 / 40 | 同上 | 同上 | 3 |
| moneyflow_ind_dc | 739 | 1478 / 40 | 同上 | 同上 | 0 |
| moneyflow_dc | 739 | 1478 / 40 | 同上 | 同上 | 1 |
| moneyflow_ths | 431 | 862 / 40 | 同上 | 同上 | 2 |
| moneyflow | 4067 | 8134 / 40 | 同上 | 同上 | 0 |

三日合计21个“数据集×日期”，分别需要21个Raw和21个Silver执行；今晚四日合计28个，分别需要28个Raw和28个Silver执行、56个正式目标文件。这是审计时的待接续数量，不是自动扩日的执行批准。三日及10-13在七表中都没有分区、Raw/Silver文件和物化：Raw readiness为`missing_materialization`，Silver为`raw_not_ready`，符合尚未采集的事实，不属于历史收尾失败。21个sensor没有持久化记录，当前加载定义和有效状态全部STOPPED；尚未首次启用时记录不存在是正常状态，不是丢游标。

当前四日都在最近10个expected日期窗口内，窗口外接续差集为0。按当前正式日历，第11个截止后交易日为10-22：若届时10-08仍未完成，就会滑出热窗口。启用前须重新冻结`(2026-09-30,执行边界]`全部应接续日期减已就绪日期的差集；不能只把sensor打开后假定历史接续已完成，也不能把窗口扩成全历史扫描。超过10日的差集使用明确日期清单的接续执行，不混入Prod bootstrap或历史缺口补录。

### 64.3 已满足的启用前提与本次验证边界

1. 当前正式DG为1.13.26，`orchestrator`代码位置健康。只读GraphQL确认全部21个sensor、14个独立job、14个Raw/Silver资产与14个blocking checks已加载；资产绑定各自动态分区，Silver依赖同日对应Raw，14个资产均声明`moneyflow_tushare_writer`。sensor默认及有效状态均STOPPED、最小间隔600秒；登记sensor不提交job，更新sensor目标各自对应job。最小间隔不是22:00:00的准点承诺，[Dagster sensor文档](https://docs.dagster.io/guides/automate/sensors)与当前实现口径一致。
2. SENSOR、BACKFILL、SCHEDULER、QUEUED_RUN_COORDINATOR、MONITORING、ASSET、FRESHNESS七类daemon健康。当前项目code server、webserver、daemon进程中只核验了`TUSHARE_TOKEN`存在且非空，没有把凭据写入报告、打印、散列或更换token；这不证明本次新日期的接口权限或源站晚间发布时间。
3. 七表7804个历史来源日的原生分区/15608项物化/280个最近检查身份与已验收结果一致。每表最近20来源日分为两组各10日复跑物理hash与关联check readiness，280项全绿。更早历史文件本轮未重扫，沿用未改变的P3及全量收尾证据。当前14个job各自有界查询的运行记录均为空，无本族active run。
4. 正式Lake与staging路径正确、外盘已挂载、同设备、raw/silver/gold与DuckDB临时目录存在；空闲约2.66TiB，高于64GiB既有门槛。共用writer.lock未占用，探测未修改锁内容。
5. 当前源码/测试1182个文件摘要与全量收尾基线一致，75份既有moneyflow JSON报告未变；审计前后正式日历摘要、21个sensor状态、专属池状态一致。审计不改变边界、依赖矩阵、API/CLI、请求参数或合同。

### 64.4 开发前审计发现的三个问题（最新处理结果见§65.4）

**A. 日更注册器仍从历史起点登记。** `moneyflow_update_selection.register_moneyflow_trade_days`传入`min_trade_date=contract.history_start`，而更新选择器只处理10-01以后。正式日历减冻结来源集合确认：mkt_dc缺2026-07-09；ind_ths缺2024-11-04、2025-01-20、2026-07-09、2026-08-05；cnt_ths缺2024-11-04、2025-01-20、2026-07-09；dc缺2023-11-22；ths缺2026-07-06、2026-07-09，共11个数据集日期。启用现行注册器会把这些已有来源缺口登记成没有文件、且日更不会处理的空分区。例如mkt_dc今晚首次登记会选择10-13和07-09，而不是10-13和10-08。

这11项不是本轮新发现的源端不可补结论：其中源端无法取得的部分按既有决定接受，源端可补的部分仍须独立批准。整日缺口与DC05-19的部分缺键也不能混为一类。本轮不能借分区登记把任何历史缺口纳入源采集。

待批准的最小修正：七表共用日更注册器的下界改为既有`MONEYFLOW_SENSOR_START`，保持`contract.history_start`、历史冻结清单及bootstrap校验不变，不改其他家族的通用注册helper。正反例须覆盖全部七表：历史来源缺口不登记、09-30及以前不登记、10-01后已结束交易日补登记、22:00前不登记当日、22:00后当日优先再补一个旧接续日、非交易日不登记、已登记不重复、最多两key/tick及资源/游标有界。

**B. 专属写入池只有代码名称，没有正式容量。** native`concurrency_limits`和`concurrency_slots`没有`moneyflow_tushare_writer`记录，pending为0；实例当前全局`max_concurrent_runs=1`、pool粒度run。因此现有全局队列提供串行保护，但不能宣称专属池容量1已落实。writer.lock还用于排斥手工/bootstrap执行，不能把锁冲突失败代替排队。

配置审计：配置名为native专属pool `moneyflow_tushare_writer`的limit；本次读取为未配置，目标明确为1；持久化在正式Dagster PostgreSQL的concurrency表，由现有native配置入口设置，作用域是已加载的14个Raw/Silver资产，生效于后续运行的队列准入。没有新env、Settings、前端开关、额外限流器或安装。消费者是这14个asset/job及native queued run coordinator；依赖是当前run粒度、已声明pool、全局队列与writer.lock；运营可通过native pool状态和只读SELECT核验容量、claimed及pending。设置后须读回limit=1、有效槽位1且无异常占用，其他池与全局并发配置不变。原方案§8的Raw专属池措辞须校准为14个Raw/Silver共用同一容量1池，以符合唯一物理writer边界；只配置native容量需要另行正式写入批准。

**C. 六表没有执行既定的行数下降门禁。** 本文§2第5条已要求以前5个已通过日期的行数中位数为基线，下降超过20%转人工复核，前5日不足则用已验证09-30基线，DC板块按类比较。当前六表资产→`update_daily_moneyflow_raw`→`collect_daily_moneyflow/build_daily_moneyflow_raw_candidate`→file checks只核验非空、每轮≤20000、分页闭合、两轮行数/字段一致及schema/身份，没有前5日、中位数、09-30或分类下降比较。两个稳定的低行数响应仍可能发布，不能把两轮相等当成该门禁已通过。大盘固定恰好1行，不需要另一个相对数量阈值。

待批准实施沿用已有规则，不新增任意放绿开关：只在Raw run中、正式提升前读取同表目标日期之前最多5个已通过且物理证据一致的日期，用现有事件/readiness与既有连接做有界核验；不把逐日全历史Parquet扫描放进sensor。数量不足5时只用已验证09-30基线，无法验证基线则阻断，不把缺基线当成无异常。DC板块分别比较行业/概念/地域并记录参考日期、行数和关联证明。下降`>20%`保留候选、给出明确非自动重试的人工复核原因，不提升、不发成功交付；刚好20%、增长、NULL金额与合法零值按原规则处理，不裁剪证券、不造数。落码前须进一步审计既有metadata/receipt字段落点与全部消费者，给出≤5日期、event查询、文件hash/SQL/RSS和基线缺失的明确预算。测试至少覆盖稳定但显著少行、刚好20%、增长、分类各自下降、数量不足5的09-30回退、失效/缺失基线阻断、无正式提升及无成功事件。历史bootstrap接受的真实低覆盖不因此重新否决。

### 64.5 后续顺序与阶段验收

结论是**审计完成，尚不具备直接启用条件**。本轮不实施A/C、不设置B，不进入P5正式执行。

1. 下一开发切片先修正A并补齐C，按已写明的范围补正反例及性能预算，复跑受保护门禁；没有request builder/fields/源参数变更。不动bootstrap、七表数据集划分或其他家族sensor。CodeGraph本轮用了explore、search、callers；callers只返回5个注册入口，已直接核验七个当前源码入口/导入定义及实际加载清单，不把不完整索引当成完整影响面。实施前继续核验C的事件、metadata/receipt消费者与测试，并回填原方案和LLD。
2. 开发通过并提交后，重新只读读取当前日历、差集、目标文件、native状态和writer互斥，冻结专属池设置、精确接续日期/Raw-Silver job/目标路径、sensor启用及失败停机清单。正式配置/分区/job/sensor写入按阶段取得批准；本轮审计授权不涵盖这些动作。
3. 按批准清单先设置并读回专属池容量1，再加载已验收代码并检查全部21个sensor仍STOPPED。优先让登记器登记接续窗口，核对只新增C+1以后目标日期，不创建11个历史缺口分区；更新sensor只有窗口所需分区齐全才发run，不能把首次`missing_partition`算作源站故障。
4. 先对moneyflow_mkt_dc做一个已成熟接续日的真实Raw→blocking check→Silver→blocking check→readiness读回，再按清单接续该表全部日期，确认无误后逐表推进其余六表。登记与启用按表推进，更新sensor每tick至多一个run；已active不重复，失败按既有限次/非重试规则处理，文件已落但check未绿时先停下复核。每天22:00后优先当日，旧接续日期仍必须逐项闭合。
5. 七表全部接续差集清零，并核验21个sensor有效RUNNING、目标/游标正确、池/锁无异常、实际job/materialization/check和物理数据闭合后，才能关闭P4调度接入。P5仍按原要求做至少3个不同交易日的真实采集、源/规范化/写入行数及拒绝原因、修订/取消续跑/幂等和源端晚间稳定性验收；成熟日期接续可作为明确验收样本，但不能替代尚未观测到的未来日更或宣称源站最终性。

按09-30实际行数及每页2000的短页结束规则估算，每个七表交易日两轮请求约32次：mkt_dc/ind_ths/cnt_ths各2、ind_dc三类共6、dc8、ths6、moneyflow6。三日约96次、四日约128次，不含重试或未来行数变化，也不是新源实测。Raw每个run仍最多64次/300秒，每轮最多20000行、RSS768MiB；每个Raw两轮至少间隔60秒，三日21个Raw仅稳定等待累计至少21分钟，四日28个至少28分钟。三日Raw活动执行预算之和105分钟、四日140分钟，不包含queue、600秒tick、其他job、Silver/check及失败重试，不能作为整个接续的墙钟上限或ETA。当前ETA暂无法估算，管理员已确认配额充足，不再审计配额。停机或变更日期范围后必须重新冻结，不自动扩容或扩大热窗口。


## 65. P4日更登记起点与数量下降门禁开发（2026-10-13）

### 65.1 已批准目标、硬口径与实现落点

管理员明确要求提交审计后，按§64/方案§69修正七表日更登记起点、补齐六表行数下降门禁并复跑完整门禁，先不启用sensor。审计文档和报告已提交`4a8ce2fa`。本轮只开发并隔离验收，不配置正式pool，不reload、启用或评估正式sensor，不登记分区/events，不执行正式job，不写正式Lake/staging，不安装依赖或变更源请求。

| 硬口径 | 代码落点 | 正反例 / 验收 |
| --- | --- | --- |
| 七表登记只取10-01以后 | moneyflow_update_selection.register_moneyflow_trade_days，复用MONEYFLOW_SENSOR_START | 七表历史缺口、09-30以前不登记；22:00前/后、休市、当日优先、幂等与每tick最多2key |
| 历史起点/bootstrap/其它注册家族保持 | 不改contract.history_start或通用calendar注册helper | 当前七个历史起点及bootstrap源码保留，既有历史回归 |
| 六表Raw提升前必须校验数量 | 新asset_guards/moneyflow_row_count.py，经moneyflow_daily_update调用，六个Raw asset传入context.instance | 实际job稳定少行失败、无Raw提升/成功物化，六个调用方静态及实际验证 |
| 基线必须来自同表、目标日前、已通过且物理一致的日期 | 原生materialized partition聚合元数据选最近最多5个日期，再复用batch_moneyflow_readiness(layers=raw) | 未通过、过期target、损坏文件/计数、未来日期不得冒充基线；候选基线失效直接阻断，不略过错误找更宽松历史 |
| 不足5日只回退已验证09-30 | guard沿用bootstrap截止，目标日必须晚于回退日期；重新验证该日事件/check/文件 | 回退正确、缺失或失效回退阻断；不凭文件存在或注册key放绿 |
| 下降超过20%人工复核 | 原整数计数以current*100 < baseline*80判定；前5个计数取中位数，DC按行业/概念/地域分别比较 | 超过20%失败、等于20%通过、增长通过、分类独立下降，即使总数不降也失败；NULL和合法零金额不删行 |
| 失败保留候选且不自动盲重试 | 现有receipt增加row_count_guard结果，再抛retryable=False的MoneyflowContractError；原asset错误metadata路径复用 | 源两轮稳定仍可被数量门禁拒绝，原目标摘要不变，候选/证明可读回；重放重新核验，不信任旧receipt里的passed |
| 不增加任意开关或新状态实体 | 常量统一放run_contracts/moneyflow.py，结果通过既有receipt和metadata builder | 无新env/DB表/resource/asset/check/job/sensor；保留21个STOPPED定义与现有身份/schema/路径/run key |
| 门禁在Raw run，sensor不深扫基线 | guard复用当前候选DuckDB连接，持有原writer.lock期间执行；Silver与bootstrap不调用 | 每tick旧预算不变；单run扫描最多5个Raw基线文件；取消/恢复/无源重采回归 |

已审计全部生产调用方为六个assets/moneyflow*.py，均由既有context提供instance；没有外部API/CLI调用该内部helper。测试中直接调用入口的六份definitions测试同步迁移必填instance，其他源候选/历史入口保持。六个_result通过既有build_materialization_metadata将result附加字段放入goldenshare命名空间，readiness只消费file/raw hash，event历史证明消费者不要求receipt字段集合完全一致；新增row_count_guard仅为运行诊断，不作为run key或完成身份。中位数/分类计数只对少量汇总整数运算，业务行仍由DuckDB处理。

基线日期聚合使用当前SDK的get_materialized_partitions，仅列本asset的日期键，不加载全历史event payload；其实现为native索引聚合只读查询。日期事实沿用现有20000上限；选择最新五个目标日前已物化日期，全部核验当前blocking check及物理hash，任何一个失效立即阻断，不通过跳过坏基线来寻找更低行数。历史初次接续的最近五日均已完成最近检查；若未来异常记录令基线失效，按既定人工复核处理。通过后SQL核对真实行数与dagster/row_count，DC同时核对scope_row_counts；源数量异常不宣称全市场覆盖率下降，更不按现有证券池补值。

### 65.2 性能预算、常量审计与验证方式（编码前）

| 项目 | 单Raw run成本 / 上界 |
| --- | --- |
| 对象、日期、枚举 | 1表×1目标日；最多5个基线日；DC三类，其余all一类 |
| native读取 | 1次materialized日期聚合（返回最多20000日期事实），1次有界materialization及1次check批读，各limit100；不逐日查询原生事件 |
| 基线文件及业务行 | 最多5个Raw；每文件沿用64KiB或4MiB readiness预算，合计最多20MiB；每文件最多20000行，合计100000行，不进入Python业务row循环 |
| DuckDB/hash | 复用512MB/1线程/no-spill候选连接；每文件schema/身份/计数/分类SQL合计最多4条，最多20条；hash先由readiness验证，SQL后再次确认，最多40MiB摘要读取；无join、临时业务落盘或额外连接 |
| 请求与输出 | 基线0源请求、0业务写入；日更仍64次/300秒、两轮间隔60秒、每轮20000行、RSS768MiB；新增receipt汇总最多5条证据，保持既有64KiB控制文件限制 |
| 提升及失败 | 每目标一个os.replace/checkpoint，不改变原协议；门禁失败前0提升，保留原目标及候选，不自动清理或备份 |
| 时间与空间 | 数量校验计入原Raw300秒总预算，每次native读/SQL前后检查取消、时间和内存；仅汇总receipt新增少量KiB，配额不再审计，无新磁盘/限流配置 |
| 拒绝 | 日期事实>20000、事件饱和且证据不足、文件超预算、基线缺失/失效、计数不一致、数量下降>20%、总时间/RSS超限均停止，不放宽或回退全历史深扫 |
| 验证 | 隔离真实Parquet/native target检查及六表job；最大基线文件/日期事实的边界反例；获准只读实际六表×最近5日量测，不执行正式check/job |

新增常量审计：MONEYFLOW_ROW_COUNT_BASELINE_DAYS默认5、MONEYFLOW_ROW_COUNT_FALLBACK_DATE默认2026-09-30、MONEYFLOW_ROW_COUNT_MAX_DROP_PERCENT默认20；来源与持久化均为run_contracts/moneyflow.py版本化合同，无env/DB/可编辑运营参数，消费者仅新guard和相关测试。下界继续消费已有MONEYFLOW_SENSOR_START，既有20000事实/RSS/时间/文件上限不新增双份配置。生效方式为后续经批准加载代码；运营从receipt/materialization goldenshare/row_count_guard或既有Failure.reason_code观察。测试证明无关闭门禁/任意放绿开关，不调整专属池或全局并发。

完整验收拟包含七表全部moneyflow功能回归和请求策略、catalog governance全部逻辑/子断言、run-contract static全部逻辑/批次、I03-I08及启动/运行环境保护反例、隔离Definitions、改动源码/测试Ruff、全DG致命Ruff、文档和whitespace。治理/隔离继续调用原受保护启动器；新增guard若进入consumer静态源码清单，只更新精确只读文件清单，不扩大目录/正式Lake/数据库/网络权限。实际结果在本节后续记录，不预填通过。

### 65.3 实现、消费者迁移与测试对账

本轮代码落点如下，正式sensor和job尚未执行：

| 批准口径 | 当前实现 | 隔离验收落点 |
| --- | --- | --- |
| 七表日更只登记C+1以后 | moneyflow_update_selection.register_moneyflow_trade_days使用已有MONEYFLOW_SENSOR_START；七个wrapper保持原名、600秒、STOPPED | test_moneyflow_registration_boundary覆盖七表×22点前后，以及历史缺口/09-30/节假日/重放/每tick≤2key/游标≤8192B；七份既有sensor测试同步校准历史登记断言 |
| 前五日中位数，不足用已验证截止日 | 新asset_guards/moneyflow_row_count只聚合native日期键并批读最新五日或09-30的交付；核对check target、文件hash、schema、真实整数行数 | test_moneyflow_row_count的五日非均匀数量/未来排除/回退/坏基线不跳过/缺失与失效原生证明/记录行数不一致/文件及日期事实超预算 |
| 六表提升前拦截数量下降 | 六个Raw资产传context.instance到现有update_daily_moneyflow_raw；guard在原候选、复验及分类计数校验之后、publish_moneyflow_update_file之前执行 | 六表实际隔离Raw job都验证稳定的少行响应失败、0成功mat、0目标提升、候选仍在且retryable=false |
| DC板块逐类比较，下降超过20%复核 | 每类独立比较整数count×100与median×80；不受其他类别增长影响 | 一类下降且总量增长仍失败；刚好20%及增长通过；native分类计数与物理分类不同则阻断 |
| 失败、续跑不覆盖事实 | 在原receipt增写row_count_guard；任何重放重新查native和物理基线，不信任receipt的passed标记 | 现有目标hash保持、伪造旧passed后续跑仍阻断、候选保留、不重复请求；原退出/取消/幂等/修订回归保留 |
| 资源有界，不进入sensor扫描 | 使用同一个候选DuckDB连接和现有writer互斥；native批读、每SQL前后预算检查 | 五文件正例恰好20条SQL、取消在第三条SQL后不再读取；超文件预算拒绝；实际六表30文件只读量测 |

六份definitions测试使用真正的隔离Raw Parquet和绑定准确materialization target的native绿色检查作为09-30基线；基线生成放在单独临时测试目录，不污染用于断言“失败前无IO”的执行staging。测试目标日移为10-08；既有09-30归档样本只在测试内映射trade_date，其他字段、键、数量与金额逐字段验收保留，不能把它写成新的源站实测。bootstrap/cohort/冻结历史清单与正式文件不受影响。

原受保护启动器仅在精确只读源文件清单加入新guard，不扩大目录或正式资源权限。首次在外层沙箱内调用被sandbox_apply拒绝；使用工具许可后在本机运行同一启动器，catalog、static、root-guard、I03—I08及启动器自身反例都通过，未绕过原隔离。既有sensor测试仍期待历史起点登记的断言已按批准的新口径修正；首次完整功能回归为未完成证据，不计为通过，最终从头完整运行。

CodeGraph开发前使用explore/impact审计共享Raw helper、登记器和readiness；impact只列出部分符号，已用当前源码核验六个Raw调用方、六份直接调用测试和七表sensor消费者。改动后执行根目录codegraph sync/status，索引正常；没有更改主体依赖矩阵、跨域边界、DatasetDefinition、API/CLI、来源字段/请求参数、run key或历史身份。

完整功能回归首次单进程收集1742项，大历史样本后的进程累计峰值内存令既有assert_moneyflow_memory_budget连续报memory_budget_exceeded，结果为826通过/557失败/359错误，不能算完整门禁通过。同一history_candidates文件独立进程实际65通过，新增38项也独立通过。为隔离测试之间的进程累计峰值，最终全套按43个测试文件各启动干净进程、最多3进程并行，各用独立临时HOME/basetemp，记录每文件用例数、退出码、独立父进程RUSAGE_CHILDREN峰值、耗时和日志摘要，再对账总1742项。此调整只改变临时测试驱动的批次，不改生产768MiB上限、源预算或测试断言，不以单进程的部分通过替代完整复验。

### 65.4 最终完整复验与本开发片收尾

最终43个资金流向/请求策略测试文件各用干净进程复跑，**1742项全部通过**，包含新增24项数量门禁与14项七表登记边界；总墙钟462.422秒，最高单进程峰值630.203MiB，小于既有768MiB上限。每文件都有退出码、数量、耗时、峰值、原pytest命令及日志摘要；全量前后本族源码/测试摘要一致。没有跳过失败用例，也没有提高生产预算。此前未完成及失败尝试保留，不能计作本轮通过证据。

原受保护门禁通过：catalog 12项逻辑检查（含资产/目录逐条子断言）；run-contract static 113项/15批；root-guard 13逻辑项在5631源码文件的6批审计中通过；I03—I08、I07的15项启动反例，以及启动器6项退出/10项运行环境路径反例通过。各实际测试批次resource gate与denied区保持均核对通过；故意拒绝启动的反例按原启动器的预期阻断结果验收。隔离dg check defs、改动34份Python的默认Ruff、全DG致命Ruff、文档及whitespace通过。CodeGraph根索引sync/status正常。

真正只读的六表基线均为09-23、09-24、09-28、09-29、09-30这五个已交付日期：

| 数据集 | 中位数基线 | 五文件字节数 | 完整单表读取耗时 |
| --- | --- | --- | --- |
| moneyflow_ind_ths | 90 | 40,560 | 0.314秒 |
| moneyflow_cnt_ths | 387 | 121,830 | 0.056秒 |
| moneyflow_ind_dc | 行业496 / 概念504 / 地域31 | 475,383 | 0.071秒 |
| moneyflow_dc | 6,022 | 2,040,975 | 0.052秒 |
| moneyflow_ths | 5,211 | 1,589,918 | 0.074秒 |
| moneyflow | 5,569 | 2,717,066 | 0.130秒 |

总共30个Raw文件、18次helper native读及120条SQL，基线检查没有源请求；完整初次审计1.175秒、峰值233,668,608B。结束后10:19:29再次独立只读复查，总耗时1.559秒、峰值227,000,320B：30份基线的日期/行数/分类/hash/mat身份与初次一致；七表分区及最新Raw/Silver身份保持，合计7804个历史分区；21个sensor有效及默认状态都STOPPED。专属池仍未配置，未对native做容量写入。既有75份验收JSON摘要保持。

本切片**开发与门禁收尾完成，正式调度接续尚未执行**。没有正式分区/event/job/sensor/池或Lake写入，没有源请求、依赖安装或服务reload。七表独立数据集、历史起点/源缺口、字段、API/CLI和主体依赖边界保持。本轮修改尚未提交；上一轮已提交4a8ce2fa，未推送。

完整证据见[本开发片验收报告](../../reports/moneyflow_p4_daily_guard_evidence_20261013.json)。后续先提交本轮，再重新核对实际日期、hot window、分区与物理/原生差集、池和writer互斥，冻结准确正式配置与接续清单；按§64.5的阶段批准推进容量1、代码加载、逐表接续与sensor启用。当前仍不能关闭整个P4或开始宣称P5真实日更验收通过。

最终报告sha256为486782be3790d3be0fd4cc91e77562044b8ab985ca47b3aaedf8cd8fb966c551，169,082B；报告内列清37个本轮文件（34份Python、2文档、1报告）、逐批日志与原权限报告摘要、三项版本化常量及资源预算，便于下一轮限定范围提交。其他工作区修改未纳入本轮。

## 66. P4专属池与成熟接续清单冻结（2026-10-13）

### 66.1 本轮授权、提交与实际差集

上一开发片37文件已提交为`6386dbd4`，未推送。管理员本轮批准的是“刷新七表日更接续窗口，冻结专属池容量1的配置及正式接续执行清单，先不启用sensor”。本轮只读审计、保存清单和更新本文/方案§71；**没有设置池容量、重载代码、登记分区、提交job、评估/启用sensor或调用Tushare**。

12:41:43上海时间的正式SSE日历确认：10-01～10-07、10-10～10-11休市；已成熟接续日为10-08、10-09、10-12。每表都缺这三个日期的注册、Raw和Silver交付，共21个数据集日期。10-13是交易日，但未到22:00，仅列后续候选，**不在本次正式接续范围中**；到22:00再独立刷新/冻结并批准后，才可增加当天七个日期单元。本次Raw/Silver任务最早按既定晚间窗口于今天22:00提交，容量配置/加载/已成熟日期登记的批准顺序另见下文。

| 数据集 | 历史已登记日期 | 本次固定接续日期 | 计划文件 / job / mat / check |
| --- | ---: | --- | ---: |
| moneyflow_mkt_dc | 839 | 10-08、10-09、10-12 | 各6 |
| moneyflow_ind_ths | 494 | 同上 | 各6 |
| moneyflow_cnt_ths | 495 | 同上 | 各6 |
| moneyflow_ind_dc | 739 | 同上 | 各6 |
| moneyflow_dc | 739 | 同上 | 各6 |
| moneyflow_ths | 431 | 同上 | 各6 |
| moneyflow | 4067 | 同上 | 各6 |
| 合计 | 7804 | 21个数据集日期，21个待登记key | 各42 |

七表15,608历史物化身份、最近20来源日280项检查及280份物理交付就绪仍与已验收事实一致。11个历史来源缺口全部排除；不将其登记成日更空分区，不重新bootstrap。21个已加载sensor的默认和有效状态都STOPPED，持久化中没有这21条状态记录属于现行默认停用情形；没有写入cursor或停用状态来“制造”此结论。14个正式资产均声明同一个moneyflow_tushare_writer池，分区名、blocking check和Silver只依赖本表Raw已从当前服务读回。

实例全局max_concurrent_runs仍1、pool粒度run；目标池无limit/slot记录，pending为0。当前唯一已配置的gold_stk_mins_qfq_writer容量1必须保持。七表及全实例均无active run，writer.lock只读互斥探测无占用；正式根与staging同设备、挂载正常，空闲2,927,652,409,344B，高于64GiB既有门槛。只做POSIX可写权限读取，没有写canary，不能把权限读取写成实际写入验收。

### 66.2 两份冻结清单与配置口径

[容量1配置清单](../../reports/moneyflow_p4_writer_pool_capacity1_plan_20261013.json)：sha256=80d8283d7c577e2662459e9637e3f1ef318b935f85a9de997c1062232a13233d，120,521B。配置唯一目标是native pool moneyflow_tushare_writer的显式limit=1；由现有setConcurrencyLimit调用set_concurrency_slots落入正式PG的concurrency_limits/concurrency_slots，不写自定义SQL、不新增env/Settings/表或限流服务。14个Raw/Silver资产共用，作用于后续run粒度队列准入；实例全局配置、其他池和writer互斥不变。运营通过原生pool页面及只读SQL观察。

批准后执行的请求已冻结为`setConcurrencyLimit(concurrencyKey:"moneyflow_tushare_writer",limit:1)`，成功后必须读回显式limit1、一个有效未占用slot、pending0和其他池配置保持。若已经满足该状态，验证后跳过setter；若与冻结前提不同则停下，不清除claims/pending、不删除池、不自动改全局并发。冻结不是配置已应用，当前真实容量仍未设置。

[成熟三日正式接续清单](../../reports/moneyflow_p4_daily_continuation_mature_plan_20261013.json)：sha256=7eef98524390c6f1b64dfe449e55c6a3be33f979fb9beeb043ac178c7631a772，307,900B。清单逐项列出21个日期单元的专属分区名、原Raw/Silver job、资产/check、正式目标路径、标准run key、native请求参数、依赖与读回条件。不是数据回填入口，不借runless event把文件登记成成功；使用原有完整job及blocking check，不选单独op或check绕过数据采集。

Raw身份使用现有build_repair_attempt_run_key，固定目标日、观察日2026-10-13和attempt1；现有最多六尝试规则不改变，本清单不授权额外尝试。Silver key依赖尚未生成的Raw SHA，冻结的是既有builder的严格绑定方式：只从本日当前已绿Raw的native metadata读取SHA，重新核对文件和check target，绑定后保存实际请求再提交。不得传占位符、人工改hash或另造完成身份。原生分区tag由现有PartitionedConfig生成，不新增项目自定义tag。

重要限制：当前GraphQL launchRun没有run_id输入，也不会因同run_key自行去重。本清单要求独占运营执行、21个sensor保持STOPPED、提交前查询标准身份，每个动作只发一次POST；超时、错误或身份歧义必须先停下读回，不盲重发。active等待、成功且当前物理/native交付完整则跳过；失败/取消/不完整交付转人工处理。Native事实和原run-scoped候选/checkpoint负责续跑，临时进度文件不能充当成功依据，不删除已完成事实。

### 66.3 顺序、加载阻断与有效期

1. 获准后先设置/读回容量1；另行批准当前code location加载，确认实际使用已验收的moneyflow代码且全部21sensor继续STOPPED。
2. 按获准的范围用native addDynamicPartition只登记清单中的成熟key；保持sensor不启用、不评估。若只批准首样本，只操作moneyflow_mkt_dc的10-08一个key与对应两个job；全范围登记21key不能借首样本批准执行。
3. 先执行moneyflow_mkt_dc 10-08的Raw→准确绑定的blocking check→Silver→准确绑定的blocking check，读回schema/日期/键/字段/数量/源证明/file hash/Raw关联及两层readiness。**到此停止，取得独立样本验收**；清单中stop_after_first_market_sample不是可关闭开关。
4. 后续获准后完成大盘另外两日，再按行业THS、概念THS、板块DC、个股DC、个股THS、普通moneyflow顺序逐表逐日推进。每次一个job、每个日期Raw通过后才可提交Silver；每表读回差集清零才能进入下一表。
5. 最终核对本范围新增21key、42目标文件、42mat和42准确绑定的绿色blocking check，以及历史身份保持。21sensor继续STOPPED；长期日更启用和P5真实日更验收仍是后续阶段。

**代码加载目前有额外阻断。** 冻结期间同工作区另一项周线开发新增了jobs/stock_weekly_event_backfill.py和ops/stock_weekly_bootstrap_checks.py，并修改共享configs及周线bootstrap模块；后续引用审计确认已有实际job/ops消费者，不能再当作“只有无运行影响的历史helper”。七表moneyflow代码仍与6386dbd4的1742项验收摘要一致，但shared code-location reload会一并加载这些在建定义。因此冻结清单显式标记source_reload_blocked，当前不能直接加载/提交正式接续job。保留他人修改，等待其收尾及加载范围确认；不通过临时分支/worktree或覆盖文件绕过。工作区稳定后须重新核对完整来源摘要、当前窗口/原生差集、准确加载范围，再冻结可执行版本；本轮不批准这项周线开发或其正式执行。

本次观察日与Raw身份固定为10-13，有效期至10-14 00:00上海时间。跨日、源码/日历/配置/目标范围漂移、已有active/锁占用、身份无法确认、文件或check不一致均停止后续动作并重新冻结剩余差集；已在运行的job继续读回其真实终态，保留已提交事实。10-22为截止后第11个交易日，10-08会退出现行十日热窗口；不能通过本清单自动扩大sensor窗口或让过期计划继续运行。

### 66.4 成本与本轮验证

只读审计实测6.669秒、峰值338.656MiB，记录314个有界资产/run/helper读，加上sensor/池等辅助读取及3个只读GraphQL请求；400次helper/300秒/768MiB预算未触发。最近检查按十日分批，事件查询各limit100；基线六表各5日真实Raw核验，120条SQL，0源请求。预算不将SQL内部次数冒充一次外部数据采集。

以09-30已观测分页量估算，成熟三日约96次Tushare请求，预计42文件/42job；这是估算，不是新源实测或数量保证。每Raw仍最多64请求/300秒、每轮20000行/RSS768MiB，最多5个基线文件、20条额外SQL；21个Raw的请求硬上限之和1344，活动预算之和105分钟，稳定等待累计下限21分钟。队列、初始化、Silver/check和源异常另计，整段墙钟ETA暂无法估算。清单将native job观察限定每10秒一次、最多120次/20分钟；超观察预算停止后续提交，不能把仍在运行的job标成成功。管理员已确认配额充足，不再审计账户额度。

现有CLI的pool set、job launch、dg launch只执行--help，未连接正式instance执行。65份pool/reload/注册/job请求在当前安装的GraphQL schema中完成纯语法和输入类型校验；它不执行resolver、不构造正式instance，也不等同真实job成功或GraphQL写权限通过。此前Silver空交付应为raw_not_ready的判断已按当前readiness语义校准，未通过的组合草稿只保留在/private/tmp，完整校验后才发布最终三份冻结文件。Frozen全套仍apply_authorized=false。

完整证据见[冻结与只读验收报告](../../reports/moneyflow_p4_continuation_freeze_evidence_20261013.json)，sha256=11396eb1cb8abcd47bc5ba7abaf307ae77cbc3922a8869c1779f2af397fbb318，254,786B。本轮只新增三JSON和修改两原文档，不改变API/CLI、主体依赖矩阵、数据集或sensor行为；CodeGraph explore覆盖登记器七个调用方、数量门禁与标准request/run-key builder，未索引完整的新周线定义部分已直接核验当前源码引用。P4/P5仍未关闭。


## 67. 共享工作区与加载阻断复核（2026-10-13）

管理员本轮要求先提交，再检查共享工作区是否稳定和加载阻断是否解除，仅在具备条件后刷新七表接续窗口、重新冻结可执行清单，保持sensor停用。上一轮3报告/2文档限定提交已完成：`a5e18e44af7927378dfe34b6c2e578f742f68cf5`，未推送，其他修改保留。本轮只新增复核报告并更新两份原设计文档，不改正式代码、配置、API/CLI或依赖矩阵。

13:31:29上海时间，746项源码/项目配置摘要与上一轮冻结完全相同，七表1742项验收对应的129项源码摘要没有漂移；本次审计前后源码和待加载清单也一致。**这只能证明短时间内没有改动，不能证明共享开发已验收收尾。** 5份tracked周线bootstrap/共享configs仍有未提交修改，jobs/stock_weekly_event_backfill.py和ops/stock_weekly_bootstrap_checks.py仍为untracked。当前definitions.py依旧通过load_from_defs_folder加载同一defs目录；新job导入新op，新op消费StockWeeklyBootstrapEventChecksConfig及周线bootstrap，周线/月线CLI也引用已改模块。因此上一轮加载阻断仍成立，不把“文件hash暂时没变”当作可以重载的依据，也不覆盖他人文件或切换临时工作区规避。

正式服务两次只读读回一致：21个moneyflow sensor默认/有效均STOPPED，14个job仍在，新增周线raw_stk_period_bar_adj_week_event_backfill_job尚未加载。原生PG连接确认transaction_read_only=on；moneyflow_tushare_writer仍没有limit或slot、pending0，其他gold_stk_mins_qfq_writer显式容量1保持，全实例active runs为空。没有进行重载来验证未验收的周线代码，没有正式pool/分区/event/Lake写入、job提交、sensor评估/启用、Tushare请求或依赖安装。

本轮条件检查不通过，**不进入日期窗口刷新及新可执行清单冻结**。原三份冻结文件SHA保持，仅作为12:41观察的历史目标/请求证据；不能将其旧日期、观察日run key或有效期自动延期。待共享周线改动收尾、明确加载范围后，重新核验完整源码摘要、日历/成熟窗口、原生/文件差集、pool/active/writer维护条件，再冻结剩余范围；容量配置、正式加载和首样本仍按阶段执行，不启用sensor。

完整证据见[共享工作区与加载阻断复核报告](../../reports/moneyflow_p4_shared_workspace_recheck_20261013_133129.json)，sha256=934a1d0500c05d27037b3aa4b98f488a2bc288ba1a799d2ecfdc2275c7283994，124,975B。成功只读阶段实测0.542秒/RSS177MiB，2个只读GraphQL、4条SQL、1次有界active run读取；此前临时查询缺少闭合括号返回HTTP400，已定位并经本地schema校验后修正，合计3个只读请求，未执行任何mutation。CodeGraph explore用于共享job/op/config/加载入口分析，泛名索引未完整覆盖新周线符号，缺项以当前源码和import引用核验补足。阻断明确保留，不以文档或GraphQL静态校验替代正式加载验收。P4整体与P5仍开放。


### 67.1 共享开发提交后的复验与可执行清单重新冻结

本轮结束检查发现另一周线任务已提交`5a25e578cb4f45998fe58a8a5666da982b42f4da`，此前7项源码全部纳入该提交，orchestrator/src没有未提交文件；前节13:31的阻断记录保留为当时事实，已由本节后续复核取代。周线提交对应当前job/op/config源码及正式补录结果见周线原LLD A21，记录193项专项验收、真实样本及全量读回；本任务没有重新执行周线job或改变其自动化状态。共享根分支仍dev-interface，其他Web/研究修改不进入此code location的加载范围。

重新核验当前definitions.py及新增周线job→op→config/bootstrap引用：defs按原load_from_defs_folder加载，新周线入口是手动job，不新增自动触发器。使用现有项目环境、隔离/private/tmp DAGSTER_HOME和无正式凭据的环境运行`dg check defs --use-active-venv --no-check-yaml`，exit0/All definitions loaded successfully，日志sha256=bd69366b36ad5660d01287093fbb54f56a4260e8584ae7213c233675486feb1a。本次实际加载解析包含新周线定义；不将其他任务文档或源码“已提交”单独当作加载验收。CodeGraph根索引已sync/status正常。七表1742项原验收对应129项源码/测试摘要仍完全相同，没有重跑已有功能测试或安装依赖。

13:34:46上海时间正式只读刷新：七表都缺10-08、10-09、10-12的登记/Raw/Silver交付，共21key、42目标文件/原job/物化/准确绑定blocking check；10-13未到22点仍只列候选，排除当前执行范围。四日均在现有10日热窗口内；不扩大窗口或把11项来源缺口接入日更。7804历史key/15608物化身份和最近280check/物理就绪保持。21个已加载sensor默认/有效STOPPED、14资产/job/check合同仍准确，当前服务尚未重载新源码。全实例active0，writer锁未占用；目标池未配置/pending0，其他gold_stk_mins_qfq_writer显式容量1及全局run上限1/run粒度保持。正式根/staging同设备且空间门槛满足，没有写canary。

新清单以当前已提交源码5a25e578及746项源码/项目配置摘要冻结，dependencies_dirty_at_freeze为空、source_reload_blocked=false、workspace_loading_condition_cleared=true；**原共享源码加载阻断已解除，可执行范围和请求已重新冻结，但尚未应用配置或启动任务。** 原三份目标清单和前节阻断报告均保持原SHA，不覆盖或延期它们。

| 新冻结文件 | SHA256 | 字节 |
| --- | --- | ---: |
| [专属池容量1配置](../../reports/moneyflow_p4_writer_pool_capacity1_refrozen_plan_20261013.json) | bf14ac492260460c072224904562ec45b58323561c53d510403552a70cc316e1 | 119,956 |
| [成熟三日正式接续](../../reports/moneyflow_p4_daily_continuation_mature_refrozen_plan_20261013.json) | 644066a66d5665b8e5f317371032b7eccb46eadce2732d845fa0280dc84af56b | 307,347 |
| [重新冻结与只读证据](../../reports/moneyflow_p4_continuation_refreeze_evidence_20261013.json) | 1d72e8be8d48e72a7faf61e80d834c3cc88676c0394bb0288dc3ce9ae9a7f948 | 254,982 |

顺序和恢复沿用§66/方案§71的已确认规则：按阶段批准设置容量1并读回、加载这一准确源码并确认七表21sensor仍STOPPED及手动周线入口正确；只登记获准的成熟key，先moneyflow_mkt_dc 10-08一个key/Raw→check→Silver→check首样本后停止独立验收，再批准剩余范围。原完整job、不选op/check、标准Raw身份、Silver只绑定当前已绿Raw SHA、GraphQL每动作单次提交及超时先读回、native差集续跑和既有预算保持。不能把清单标记可执行理解为本轮已批准正式写入；apply_authorized仍false，ready_for_formal_launch_now仍false，仅剩容量/加载/晚间窗口/首样本等既定阶段门禁。21个sensor全程保持STOPPED。

清单观察日10-13，正式Raw/Silver最早22:00；有效期仍10-14 00:00上海时间。到22点并不会自动把10-13加入本次范围，若纳入须重新刷新/冻结并批准；跨日或源码/日历/配置/目标差集漂移停止下一动作，保持已完成事实。本轮没有reload、pool配置、分区/event/Lake写入、job或sensor评估/启用、Tushare请求或安装。

本次完整只读刷新7.743秒/RSS352.656MiB、314个有界helper/asset/run读和3个只读GraphQL；原400读/300秒/768MiB门槛内，六表30基线文件共120SQL通过，81份既有moneyflow报告摘要保持。65份pool/reload/登记/job请求在安装版本GraphQL schema中纯语法/输入类型校验通过，没有resolver执行。成熟三日估算96源请求，Raw硬上限合计1344、活动预算合计105分钟、稳定等待下限21分钟，总墙钟ETA仍暂无法估算；不审计配额、不增加预算。P4整体与P5仍未关闭。

## 68. 专属池、冻结源码加载与大盘首样本执行（2026-10-13）

管理员本轮已明确批准按§67.1新冻结清单设置并读回容量1、加载冻结源码，以及moneyflow_mkt_dc首样本执行与验收，保持sensor停用。上一轮6文件已提交5424ccd0，未推送；冻结文件保持原SHA和apply_authorized=false，其静态标记不取代本轮明确批准。本次精确范围仅原生容量setter一次、共享code location加载一次、10-08大盘一个key及Raw/Silver两个完整job；不操作剩余20key/40job，不启用或评估21sensor。

正式执行工作目录为/Users/congming/github/goldenshare/lake_console/orchestrator，DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home，入口为原http://127.0.0.1:3000/graphql。临时driver位于/private/tmp/moneyflow-p4-market-sample-20261013；不安装、改正式Python或yaml，日志不输出凭据。

| 步骤 | 完整执行命令/请求 | 读写与验收 |
| --- | --- | --- |
| 前置只读 | python3 /private/tmp/moneyflow-p4-market-sample-20261013/run_audit.py | 原314次有界读模型，核验历史、21sensor、pool/active/锁/文件/日历及129验收源码摘要，不写正式事实 |
| 容量设置 | python3 /private/tmp/moneyflow-p4-market-sample-20261013/run_control.py pool | 子进程固定项目.venv/bin/python3 -B、上述工作目录/HOME，POST清单原setConcurrencyLimit(concurrencyKey=moneyflow_tushare_writer,limit=1)，原生limit/slot写；只读读回显式1/一个未占slot/pending0，其他池和全局配置保持 |
| 冻结代码加载 | python3 /private/tmp/moneyflow-p4-market-sample-20261013/run_control.py reload | POST清单原reloadRepositoryLocation(repositoryLocationName=orchestrator)，更新code location，不启停服务/sensor；读回loaded状态/serverId/版本/新增手动周线job及14资产合同、全部21sensor STOPPED |
| 首样本 | 原清单units[0]的registration及Raw请求，Silver只绑定该日当前已绿Raw SHA | 单key/2job/2文件/2物化/2准确绑定blocking check，最终两层物理与native就绪；到此停止，不进入余表 |

每次mutation前检查完整746项冻结源码/项目配置摘要、code location所属工作区、日历、正式concurrency配置、无active及writer锁；写请求先在/private/tmp原子保存request和sent_or_about_to_send状态，只发一次。HTTP异常/超时或失败后保留已成功容量、实例与文件事实，先读回，不再次发送不明请求，不删除pool/claims/pending、分区、事件或文件。reload不得越过尚未提交的共享源码。原生事实为续跑依据，临时状态只用于避免无依据重复提交。

本轮13:44:19正式预检7.688秒/RSS328.297MiB、314次有界读通过，成熟日期仍三日、全active0、pool未设置、21sensor STOPPED、历史/日历/旧报告/129项源码保持。临时driver的runtime/资产GraphQL查询已在当前安装schema静态校验。依据沿用原批准设计、[官方并发文档](https://docs.dagster.io/guides/operate/managing-concurrency)、[官方asset check文档](https://docs.dagster.io/guides/test/asset-checks)及本地1.13.26 mutation实现，正式结果待读回记录。

注意§67.1冻结的source_job_not_before仍为10-13 22:00，现在尚未到窗口；本轮先执行获准的容量与加载，Raw/Silver不得自行提前。到窗口时再次按当前文件/native身份核验，若跨日/漂移/冲突按原清单停止并重冻；不把10-13加入首样本，不新增调度器、后台等待服务或自动启用sensor。

### 68.1 已执行准备与单次历史首样本时点提案

容量原生setter及读回完成：moneyflow_tushare_writer显式limit1、一个未占用slot、pending0，其他pool和全局配置保持。已批准的冻结源码reload完成，serverId变更，新手动周线job在加载范围，14资产/分区/检查/Raw依赖合同准确，21sensor仍STOPPED，无job提交。具体响应和读回证据保留/private/tmp/moneyflow-p4-market-sample-20261013的pool_evidence.json/reload_evidence.json，最终报告随后汇总。

**待确认的仅是这一处时点例外：** 当前本次手动目标10-08早已成熟，原asset/writer没有22点限制；22点限制来自自动sensor和本次清单的统一source_job_not_before。建议本轮只允许units[0]的10-08大盘一个key/两个完整job于容量和加载验收后立即执行。其余20日期单元、当日10-13候选、自动登记/日更22:00、全部STOPPED sensor、标准run key、60秒两轮稳定、原请求/预算和首样本后停止均保持。原清单文件不覆盖；仅在管理员明确批准此提案后，保存单次首样本时点批准附录、当前精确请求及同一source/plan摘要再执行。没有确认时继续遵守原22:00时点，不能把“批准按原清单”推定为提前执行授权。

### 68.2 已批准现在处理10月8日的大盘数据

管理员随后明确答复“现在执行”。本次只提前执行10-08的大盘手动验证：登记一个日期，运行原始数据下载及检查任务，再运行整理文件及检查任务。每天自动更新仍保持22:00，当前21个自动触发器全部关闭；其他日期和六表不执行。原清单文件保持，单次批准记录在/private/tmp/moneyflow-p4-market-sample-20261013/sample_timing_authorization.json，绑定原清单SHA、一个key和两个job，不作为任意提前运行的开关。

在前述正式工作目录与DAGSTER_HOME执行命令依次为`python3 /private/tmp/moneyflow-p4-market-sample-20261013/run_sample.py register`、`raw`、`silver`、`accept`；这些参数只代表本次三项操作和读回，不扩展日期或数据集。Raw/Silver仍使用原清单完整任务请求，Silver绑定刚验证通过的同日Raw文件SHA；各步骤先核对当前源码、已加载版本、池/active/锁和21个停用状态，再保存请求，只提交一次。每10秒最多120次观察运行，失败或超时停止下一任务，不盲重发。读回复用原文件/整理检查规则，核对15字段、日期/行数、两轮源证明及文件hash、真实任务/物化/检查关联；完成这一天后停止。正式结果随后记录。


### 68.3 已完成的设置和代码加载，以及当前停下的原因

管理员本轮批准设置、加载和处理10-08大盘数据，随后明确答复“现在执行”。上一轮4报告/2文档已提交5424ccd0，未推送；本次时间许可已记录，后续无需再问是否允许现在处理这一天。

13:47:34完成后台“一次只运行一个资金流任务”的设置，原生moneyflow_tushare_writer显式limit1、一个未占用slot、pending0读回正确；其他gold_stk_mins_qfq_writer容量1和全局设置保持。13:47:54完成DG代码加载，serverId实际变更、手动周线任务已加载、14资金流资产的任务/分区/检查/依赖准确、21个自动触发器都保持STOPPED。前后新只读进程确认7804历史日期、15608物化记录、最近280检查和280份文件就绪保持，84份既有报告SHA保持。

准备登记10-08日期时，其他开发又修改了共用的checks/adj_factor_checks.py，并新增bootstrap/stock_adj_factor_history_repair.py及stock_adj_factor_history_repair_candidates.py；对应测试也仍未提交。修改包含正式复权因子检查函数，不是单纯文档。当前工作区代码已经与本次批准的完整摘要不同；虽然129项资金流源码/测试摘要没变，也不能绕过整个DG加载和运行的代码一致性要求。依据根AGENTS第29项保持当前工作区，不使用别的分支/worktree、不覆盖或移走其他人的改动。

登记driver在任何写请求前停下；紧接着的Raw driver也被同一检查拒绝，在发送请求前停止。13:59:43独立只读确认大盘仍839日期，10-08未登记，两层目标文件都不存在、物化0、两个资金流任务运行记录0。没有请求Tushare、写文件或补造成功记录；两个临时driver退出不能说成正式任务运行失败。一次只运行一个任务的设置和已经完成的代码加载保留，全部自动更新仍关闭。Silver没有提交，这一天尚未验收完成。

本轮新增[设置、代码加载与大盘执行结果报告](../../reports/moneyflow_p4_pool_reload_market_sample_evidence_20261013.json)，sha256=18e566ea5e769f19e110d73fd0c159aae7e1a1ca2a009e35e5b8749f2d8719bc，469,325B，并更新两份原设计文档，尚未提交。报告保留准确请求/原生响应、加载前后serverId/资产、两次历史审计、最后独立读回和“现在执行”的批准；正式变更只有一次容量setter和一次代码加载，日期/任务/数据写入都是0。文档及报告不改变代码、API/CLI或依赖边界。

下一步先等复权因子开发收尾，再核对完整代码和加载范围、更新本次允许运行的版本及实际日期/文件差集，然后只完成10-08大盘下载和整理验收。当前不能继续使用已漂移的代码，也不自动扩大到余下20日期单元；整个P4和P5仍未完成。


### 68.4 再次检查另一项开发是否完成（2026-10-13 14:11）

管理员要求先提交，再检查代码是否稳定；具备条件才继续10-08大盘下载、整理和检查，自动更新保持关闭。上次3文件已限定提交cdfed8af，未推送，其他修改保留。

直接读取“周线月线dg集成”当前任务，仍为active/inProgress；该任务正在处理25股历史复权因子及下游修复，目前还在明确旧数据问题的检查范围。当前Git代码也证实未完成：adj_factor_checks.py仍未提交（91行新增/116行删除），两份历史修复工具及测试未提交；检查期间又出现stk_mins_qfq_macd_kdj.py的修改。完整代码与上次批准版本有4项文件差异，129项资金流源码/测试本身保持，不能据此忽略共用代码尚未完成。

14:11:10新只读进程确认一次只跑一个任务的设置保持（显式limit1、一个未占slot、pending0），全active0；21个资金流自动触发器默认及有效均STOPPED。大盘仍839个已登记日期，10-08尚未登记、两层文件都不存在、物化0、两项任务均无运行记录。旧84份报告与上一轮执行报告SHA保持，本轮没有新增日期、提交任务、请求Tushare、写Lake、重载代码、配置池或安装依赖，也没有去修改另一项开发。

本轮条件不满足，按根AGENTS第29项和原方案的代码一致性要求停止，不换工作区或越过检查。时间许可已获得，不需要再次问是否能立即处理历史数据；下一步等共用代码开发完成、核对实际版本及加载范围后，再只处理10-08大盘。当前这一天仍未验收，P4整体/P5未完成。

证据见[开发完成情况与大盘状态检查](../../reports/moneyflow_p4_market_sample_development_recheck_20261013_141110.json)，sha256=fe5bc83545d02b43baf6996b68490126a404d86ccecbe6b18b54442e2bf9e1eb，113,612B。本轮只新增此报告及更新两份原文档，尚未提交；不改代码、API/CLI、依赖边界或正式数据。


## 69. 按10月17日审计恢复后台并完成首日样本

管理员已批准按审计建议的下一步执行。本轮只恢复DG后台、更新已过期的执行清单和临时检查脚本，然后完成已批准的moneyflow_mkt_dc / 2026-10-08一个日期。七表独立、历史事实、正式字段、资产/check/job、每日22:00和21个自动触发器STOPPED均保持；其余48个数据集日期不执行。§68的“现在执行”许可保留，不再把手动历史样本限制到22点。

### 69.1 恢复方式和影响

10-17审计确认7个后台心跳停在03:39，虽然进程仍在，队列不能正常领取任务。安装版本的dagster/_cli/dev.py表明父进程统一管理webserver和daemon，单独杀子进程会使父进程关闭整个服务。因此使用现有启动入口整体恢复DG，不改依赖、配置或安装包。本机PG、CH和Prod CH隧道的现有只读探测均通过，全部复用。

执行命令：在`/Users/congming/github/goldenshare/lake_console/orchestrator`运行`.venv/bin/python3 -B /private/tmp/moneyflow-p4-resume-20261017/run_recover.py`。脚本先读回无活动任务、资金流并发1及21个开关关闭，再向核对过身份的旧DG父进程45785发送SIGINT；等待它按安装版本原有退出流程关闭子进程，全部退出后仅调用一次`/Users/congming/github/goldenshare/lake_console/bin/lake-dg-start`。正式DAGSTER_HOME为`/Users/congming/.goldenshare/dagster_home`，endpoint为`http://127.0.0.1:3000/graphql`。不初始化/升级数据库，不手工删除锁，不强行启动第二份DG。

恢复会让原有89个已开启的其他sensor继续原本工作，保留它们现有状态；资金流21个sensor仍关闭。DG页面会短暂断开；没有活动任务才允许停止。若旧进程不退出或新后台未恢复心跳，则保留日志并停止，不盲目重复启动、不切换工作区。后台连续两次有新心跳且七表状态正确后才能提交样本。

### 69.2 更新清单与检查边界

10-17已成熟日期为10-08、09、12、13、14、15、16，七表共49个数据集日期、98个完整任务；这只是待办范围，本轮执行仅首个日期的两个任务。旧10-13清单不覆盖、不延期，生成包含当前日历、源码摘要、实际缺口、运行身份和有效期限的新清单。

临时执行脚本不再以“orchestrator任意未提交文件”一刀切阻断。改为记录本轮当前源码并在每次动作前后逐文件核对，明确84份已验收生产代码保持、共享字段/路径/SQL及14个catalog条目语义保持、当前Definitions隔离加载通过，正式加载的14资产/分区/check/上下游依赖正确。其他历史修复工具的稳定修改经引用审计不进入资金流执行链；新发生的源码漂移、配置/日历变化、加载失败、活动任务或writer冲突仍停止。检查脚本自身用临时文件覆盖允许的稳定无关改动及拒绝相关代码漂移、过期清单等反例，不访问正式资源。

### 69.3 首样本硬边界和预算

只登记10-08一个key，依次提交原有完整Raw job和Silver job，不选子步骤、不补造事件、不改sensor cursor。Raw标准身份使用当前观察日期及attempt1，Silver身份只绑定读回通过的同日Raw SHA。每个mutation先持久化请求再发送一次，结果不明时先查原生记录，不重发。两次任务独立等待成功、检查准确绑定本次物化，再做15列/日期/一行/两层转换及来源凭证读回后停止。

预算沿用已验收实现：一个对象/日期、2个正式文件、每层1行15列；通常2次Tushare请求，两轮至少相隔60秒，Raw至多64请求/300秒/768MiB；每任务观察上限20分钟。DuckDB以单日小文件及512MB/1线程/no-spill验收，无全量扫描、join或行循环；正式逐文件候选校验和同盘原子提升不变，失败保留已完成文件和请求/原生运行事实。重跑只读回已有身份，不覆盖不明文件。新清单、实际命令、恢复结果和样本结果见§69.4～69.5，不把准备完成当作样本已成功。


### 69.4 本轮执行前读回

原入口已恢复DG，7项后台心跳连续更新，21个资金流自动触发器保持关闭。恢复后的其他原有调度正常补跑，未改它们开关或优先级；提交样本前再次确认无活动或排队任务。完整历史身份7804日期/15608物化、最近280项文件就绪及检查保持。当前84份已验收生产源码未变；当前全部723份生产Python文件及pyproject/uv.lock共725项登记摘要，隔离Definitions加载通过。当前保护测试启动器相对旧回归版本已有其他专项变动，旧1742项只作为当时验收，未声称本轮重跑；本轮临时检查8项独立反例/正例通过，不访问正式资源。

[当前七表接续清单](../../reports/moneyflow_p4_continuation_current_plan_20261017.json)sha256=23c97f499500b33365c8daa33e07572c74af17147bc0dfe3f71eb45c1be4522d，共49日期单元/98任务，147份请求通过安装版本GraphQL输入校验。全范围估算224次源请求，仅供后续计划；本轮唯一获准项是10-08大盘、一个key/两个完整job，旧容量设置不重复、服务启动已经加载当前代码，不再重载一次。清单到10-18零点失效；原10-13文件保持原内容。

执行命令在orchestrator目录依次为`.venv/bin/python3 -B /private/tmp/moneyflow-p4-resume-20261017/run_sample.py register`、同入口参数`raw`、`silver`、`accept`。每步通过当前源码/日历/配置、加载身份、后台健康、无活动任务及21个开关关闭检查后，才发送该步请求。只用正式完整job写两份候选并校验提升，读回它们实际生成的事件/检查；不得直接制造成功记录。请求和返回在发送前后分别落盘，出现失败/未知结果就停止下一步并查原生事实。


### 69.5 首日正式样本完成及收尾

10-17按本轮范围完成，仅新增moneyflow_mkt_dc / 10-08一个日期的登记。Raw完整任务`7f9ea4b6-171b-4177-b545-0d245b768e38`及Silver完整任务`06491beb-e782-4898-85f9-1b110f8cbfb0`均SUCCESS。原生Raw物化7627129、检查1633880；Silver物化7627157、检查1633881，检查均SUCCEEDED/passed/blocking，目标storage_id、run_id及timestamp准确对应本次物化。没有手工补造事件、单选步骤或自动重发。

来源实际为Tushare两次请求、零重试，两轮间隔60.167秒，采集60.436秒。Raw/Silver各1行15列；Raw日期VARCHAR `20261008`转成Silver DATE `2026-10-08`，其余14列类型和值逐项一致。正式Raw 2612B，SHA256=303338656986d7a84cb07d1baca2b544b9877915df3089156f9f18e46e10ce0b；Silver 2588B，SHA256=d5e1f303bfe1e232f9e43e4c6274d161ddcd520c9ad1d4472c0a4ec07a2b790a。两个文件均通过原有候选校验及逐文件提升，Silver身份准确绑定该Raw摘要。实际源端1行、归一化1行、Raw写入1行、Silver写入1行、拒绝0；两层查询各1行。

后续独立只读对账7.092秒/RSS330.938MiB、314次有界读取：原7804历史日期及15608物化身份未变，最近280项历史检查和物理交付保持；本轮只新增一个日期和两次成功任务，资金流当前登记总数7805。其余48个数据集日期仍未登记/生成文件/产生物化，没有暗中继续执行。725项当前生产源码及项目配置在首尾一致，113个已加载sensor开关全部保持，其中资金流21个仍STOPPED，其他原已开启的89个不变；后台7项心跳持续正常。原容量1只读核对，未再次设置，也没有额外重载。

当前工作区只增加两份报告并更新原方案与LLD，临时执行脚本位于/private/tmp；没有修改正式Python、配置、API/CLI、依赖矩阵或安装包，没有提交/推送。本轮隔离Definitions加载、临时脚本8项测试、147份请求输入校验、正式单日样本及最终原生/物理对账分别形成证据；不把既有1742项测试冒充本轮复跑，也不把成熟历史日样本等同未来当天22点的源最终性验证。

[恢复与正式样本验收报告（附件已清理）](dagster-moneyflow-tushare-low-level-design-v1.md#report-attachment-cleanup-20261103)，SHA256=62ca1015abf602ec9debe5cd8c4071791f8459b13faefabc166861dc246a6ac2，496002B。报告保留当前计划摘要、三次准确mutation请求/原生返回、两层来源/文件/检查证据以及首尾七表只读事实。DG最初停止工作的触发原因仍未确认，本轮确认的是原入口恢复和后续持续正常工作，不声称已修复底层软件缺陷。

本轮按首样本验收边界停止。下一阶段是大盘剩余6天及其他六表各7天，共48个数据集日期/96个完整任务，沿原七表顺序推进；执行前须按当时实际缺口和日期更新清单，不能跨日沿用本清单。之后仍有自动更新启用及P5真实日更验收，须遵守原有阶段边界，本轮未开启。


<a id="moneyflow-continuation-lld"></a>

## 70. 七表按日期接续执行工具：开发前设计

### 70.1 本步目标、现状与明确边界

本节落实上一轮方案审计发现的8项缺口，作为开发依据；方案总览见[实施方案§75](dagster-moneyflow-tushare-onboarding-plan-v1.md#moneyflow-continuation-design)。本节开工设计及§70.13保留当时记录；用户随后批准提交、开发并修正复验，**本步开发验收及10-09正式单日验证已完成，当前结果见§70.19；§70.14、§70.16保留此前失败与准备记录。** §69是已完成的大盘单日操作记录，不能把其中的临时脚本当作七表工具实现。

本步只增加一个运营命令行工具：对明确清单里的“数据集＋日期”，调用原有完整Raw/Silver任务，读取它们真实生成的文件、物化和检查，支持工具退出后的继续观察和跳过已验收日期。它不自己采集业务数据、生成Parquet、补发物化或检查，也不接入新的调度链。

范围固定为七个独立Tushare数据集。以10-17 14:18验收为基准，剩余48个日期单元/96个完整任务：大盘10-09、12～16共6天，另外六表10-08、09、12～16各7天。大盘10-08已经成功，只保留其证明，不再下载。真正执行前按当时事实更新差集；48是已知待办数，不是以后永远不变的日历。

以下边界不变：原七表资产/job/check/partition/sensor名称、字段类型/单位/NULL/证券范围、Tushare请求与分页、行数下降规则、正式Lake和staging路径；日更仍22:00，21个资金流sensor全程STOPPED。11项历史整日来源缺口及此前部分缺键/已有值差异不进入本工具；不读Prod、不使用biying、不改Ops/Web/ClickHouse、不安装依赖、不设置容量或重载/重启DG、不修改其他家族的开关。不新增资产、数据库表、另一套业务完成状态或可任意选择来源的框架。

### 70.2 当前代码依据与复用范围

已用CodeGraph `codegraph_explore`分析`MoneyflowAutomationContract`、`update_daily_moneyflow_raw/silver`、`batch_moneyflow_readiness`，并直接核对正式资产入口、文件提升函数、命令请求与测试。跨系统消费者不变：本步只调用orchestrator的固定合同和本机Dagster，生产API、前端和Prod数据模型不消费新工具，也不新增对src.foundation/ops/biz/app/qtf的依赖。

| 已有依据 | 本步如何使用 | 不允许偷换的语义 |
| --- | --- | --- |
| `defs/run_contracts/moneyflow_automation.py` | 固定七表的资产、任务、检查和分区身份 | 不从输入JSON自行拼出第八个数据集或任意job |
| `run_contracts/asset_column_schemas.py`、`moneyflow_daily.py`、`paths.py` | 核对每层实际字段、键、分类和路径 | 不把大盘1行15列套到六表，不新增字段合同副本 |
| `checks/moneyflow.py`及`checks/moneyflow_daily.py` | 单日文件/转换验收复用现有完整语义 | 不只检查文件存在、行数非零或任务SUCCESS |
| `asset_guards/moneyflow_delivery_readiness.py` | 按表、每批至多10日读取同日两层事件与物理摘要 | 保留准确的检查绑定及Raw/Silver摘要关联；记录不足即停止，不无限翻页找绿检 |
| `io/moneyflow_mkt_dc_update.py`、`io/moneyflow_daily_update.py` | 仍由原正式任务调用，工具不直接调用writer | 两轮稳定、字段/键校验、六表数量基线、候选校验及逐文件提升全部保留 |
| `io/moneyflow_update_publication.py`及`io/moneyflow_candidates.py` | 读取已产生的receipt/checkpoint，保留原写文件锁 | 工具单实例锁必须独立；不能拿住writer.lock后等待任务来写文件 |
| `bootstrap/daily_basic_event_instance.py` | 默认`writable=False`读取现有PG，禁止自动DDL | 不用它提交任务/补事件，不设置`writable=True` |
| `run_contracts/run_keys.py` | 复用两个标准builder | 不解析run key生成参数，不把event storage id写入身份 |

临时`/private/tmp/moneyflow-p4-resume-20261017/sample.py`是审计反例：写死数据集、日期、行数、列数及请求目录，只适用于已完成的一天；其`control.py`没有跨进程提交锁，`gate()`还会在识别本人上次运行前因全实例active而停止。新的实现按本节职责重新编写，不复制这些限制再层叠条件。原报告和脚本保留历史追溯，不删除或覆盖。

### 70.3 文件职责、入口与参数审计

新代码放在`lake_console/orchestrator/src/orchestrator/`下的独立工具包，位于`defs`扫描范围之外。以下是拟新增文件，不是已有实现：

| 拟新增位置 | 单一职责 | 主要验收落点 |
| --- | --- | --- |
| `moneyflow_continuation_cli.py` | 解析plan/inspect/apply三种操作，打印进度和退出原因 | `tests/test_moneyflow_continuation_cli.py` |
| `moneyflow_continuation/contract.py`及包说明 | 固定七表顺序、工具预算、输入/输出结构 | `tests/test_moneyflow_continuation_plan.py` |
| `moneyflow_continuation/plan.py` | 日期白名单、当前差集、新旧清单衔接、原完整任务请求构造/校验 | 同上 |
| `moneyflow_continuation/state.py` | 只读核对run、物化/check、文件/来源证明，计算下一步动作 | `tests/test_moneyflow_continuation_state.py` |
| `moneyflow_continuation/submission.py` | 工具单实例锁、请求记录的持久化、一次提交及不确定结果核对 | `tests/test_moneyflow_continuation_submission.py` |
| `moneyflow_continuation/execution.py` | 逐表逐日编排、等待原任务、停止与进度汇总 | `tests/test_moneyflow_continuation_execution.py` |
| `tests/test_moneyflow_continuation_integration.py` | 新工具与当前真实job/asset/check的隔离链路验证 | 使用真实定义、临时instance/Lake和假源 |

不改旧CLI行为、`definitions.py`、正式asset/job/check/sensor、共享resources、run-key builder、受保护测试启动器或pyproject依赖。不把工具模块导入active Definitions，不再保留一条临时脚本正式执行链。后续若发现必须越出此表，先回原方案/LLD说明原因、影响与测试，满足确认规则后才改。

命令形式如下，实现状态见§70.14；能执行命令不代表已批准正式apply：

```text
工作目录 /Users/congming/github/goldenshare/lake_console/orchestrator
.venv/bin/python3 -B -m orchestrator.moneyflow_continuation_cli plan --scope-file <明确日期白名单.json> --output <新清单.json> [--parent-plan <旧清单.json>]
.venv/bin/python3 -B -m orchestrator.moneyflow_continuation_cli inspect --plan <清单.json>
.venv/bin/python3 -B -m orchestrator.moneyflow_continuation_cli apply --plan <清单.json> --expect-plan-sha256 <已确认摘要>
```

不提供`--force`、`--retry-failed`、任意job/SQL/URL/Lake根、扩大窗口、放宽质量检查或启用sensor参数。`apply`既可首次执行，也可在同一有效清单下继续观察，是否提交由真实状态决定，不依赖另一个危险的“重跑所有”选项。`dg launch`的本地执行语义不替代现有服务队列，本工具使用已验证的本机GraphQL完整job请求；语法及版本仍以安装版本schema和CLI参考为准。

| 参数或设置 | 默认、来源与持久化 | 消费者/依赖、生效与可见性 |
| --- | --- | --- |
| `scope-file` | plan必填，无隐含“截至今天”；只含七表与明确ISO日期 | plan校验固定合同、日历、09-30截止及授权白名单；新交易日仅提示，不自动加入 |
| `parent-plan` | 可选已有清单；跨日继续时必须提供包含旧请求身份的父链 | plan/state核对父链摘要、同一批准范围和提交记录；只保留或缩小范围 |
| `output`、`plan`、`expect-plan-sha256` | 运营显式文件/摘要，不进入env、DB或前端 | output只允许已有`/private/tmp`或仓库`lake_console/reports`下的新普通文件，拒绝覆盖、符号链接及正式Lake/staging/instance路径；apply拒绝不匹配摘要、过期或含占位符的实际请求 |
| 实例、endpoint、repository | 复用正式INSTANCE_HOME、本机`http://127.0.0.1:3000/graphql`、`orchestrator/__repository__`；写进清单 | 读回实际身份；不允许CLI换地址。plan/inspect只读PG/GraphQL，apply只放行登记与launchRun |
| 工具控制目录 | 固定`/Volumes/datasource/data_lake_staging/moneyflow/continuation/`；会话按批准的日期集合摘要寻址 | 仅apply在已批准执行时创建；plan/inspect不得创建目录/锁。仅记录请求与恢复线索，不作为成功事实源 |
| 工具上限 | `ContinuationPolicy`集中定义§70.10的新工具预算，值写入清单并打印；不暴露调大参数 | plan/submission/execution/state共同消费；变更必须同步两文档、测试和确认，不散落脚本常量 |
| 原Raw/SQL/质量预算 | 复用`run_contracts/moneyflow.py`和原writer实际配置，默认不变 | 工具不得覆盖64次/300秒/768MiB及DuckDB512MB/1线程；容量1由原生队列维持 |

这是新增CLI输入与固定工具策略的配置审计；没有新增系统env、Settings、DB配置或用户页面。Tushare凭据由原任务资源获取，工具不读取/复制token，不把环境、连接密码或完整异常堆栈写进报告。

### 70.4 七表验收方式和固定执行顺序

开发时真实生产者校准：`partition_set`字段表示动态分区定义（`cn_a_moneyflow…_trade_days`），用于登记及资产分区核对；原生run的`dagster/partition_set`标签则是`<job_name>_partition_set`。Dagster 1.13.26完整任务会生成该标签，并将两个完整执行步骤写入`step_keys_to_execute`。已只读核对10-08原Raw/Silver任务及安装版本生产代码。新工具按完整job的原生标签和完整两步骤核对，不能要求标签等于动态分区名，也不能把原生保存的完整步骤误判为运营请求子步骤。请求仍不包含step/asset/check选择字段。

开发输入细化（2026-10-17）：`scope-file`采用`{"units":[{"dataset":"…","trade_date":"YYYY-MM-DD"}],"verification":{"path":"绝对证据路径","sha256":"文件摘要"}}`。verification只引用只读审计证据，不是新增业务参数或批准开关。证据必须包含当前运行依赖文件摘要、日历/instance配置摘要、当前serverId及14资产/21开关读回、隔离Definitions验证报告的路径和摘要；工具逐项重新比对，不接受单独的`approved=true`。依赖按七表入口及本工具的本地Python导入闭包计算，含共享模块；全库存另外记录。隔离报告须注明实际命令、退出码、覆盖的源码摘要及无正式凭据/隔离instance事实，不能用报告文件存在代替其内容核对。正式使用前由只读审计生成这份证据；本轮只在临时资源测试证据读取和拒绝分支。

固定顺序为大盘→THS行业→THS概念→DC板块→DC个股→THS个股→moneyflow；每表日期升序。同日Raw及其blocking check完成后，才提交同日Silver及其blocking check。本工具每次最多拥有一个尚未终结的资金流任务，不提前把整批任务塞入队列。

| 数据集 | 当前Raw/Silver列数 | 业务键 | 来源与数量核对 |
| --- | ---: | --- | --- |
| moneyflow_mkt_dc | 15 | trade_date | 两轮各恰好1行，逐字段保真及日期类型转换 |
| moneyflow_ind_ths | 12 | trade_date、ts_code | 非空、键唯一、两轮一致、前5日数量基线 |
| moneyflow_cnt_ths | 12 | trade_date、ts_code | 同上 |
| moneyflow_ind_dc | 18 | trade_date、content_type、name | 行业/概念/地域三类齐全、分别两轮一致及数量比较 |
| moneyflow_dc | 15 | trade_date、ts_code | 完整分页、非空、两轮一致及数量基线 |
| moneyflow_ths | 13 | trade_date、ts_code | 同上，保留此接口自己的证券覆盖 |
| moneyflow | 20 | trade_date、ts_code | 同上，不加其他接口/股票池过滤 |

列数只是当前代码核对结果，运行时比较现有完整schema，不以“列数相同”代替字段名/类型正确。Raw/Silver行数必须与真实来源receipt/verification证明一致，不能把09-30行数写成未来固定行数。六表每次Raw执行时按已有实现重新取得前5个已交付日期的基线，不使用计划生成时缓存的基线；下降超过20%即停止，DC逐类核对，不能因总数增长忽略某类下降。

完成一个日期必须同时满足：原生run成功；同日最新物化存在；对应blocking check成功且target的storage_id/run_id/timestamp准确绑定该物化；正式文件schema/日期/键/行数/摘要及来源证明正确；Silver绑定当前同日已绿Raw摘要且全字段转换一致。存储事件id只用于核对，不进入请求身份。新增六表的第一个日期先完整验收并保存表级样本报告；在已批准的同表清单范围内通过后连续执行剩余日期，不为每一天另造审批步骤。表级验收失败即停止整个会话，不跳过去把后续日期算完成。

### 70.5 清单生成、已完成差集和跨日继续

1. 输入只能是已明确的`(dataset, trade_date)`白名单。本阶段单清单至多49项；当前预计48项，超过上限须先拆分清单及核对整体范围，不自动提高上限。日期必须大于09-30、存在于正式SSE开市日历，并在生成时已经成熟；当天未到22点不纳入，休市日拒绝。历史整日缺口不能混进来。
2. 按表、每批至多10日读取登记、Raw/Silver交付和job事实，将每项分为“已验收”“仅登记”“待Raw”“Raw在跑”“Raw已绿待Silver”“Silver在跑”“需人工处理”。已登记不是完成；已有绿Raw只补Silver；两层完整就绪只记录跳过，不再请求源。不能再要求所有表缺同一组日期，也不能要求所有目标文件都不存在。
3. 新清单保存：格式版本、父清单/批准范围摘要、精确日期/顺序、生成与观测失效时间、管理员批准范围/依据及其明确期限（如有）、当前源码/依赖/隔离加载/正式加载身份、日历与实例配置摘要、每项原始事实及下一动作、固定完整任务/分区/check/目标路径、预算、原请求身份和sensor关闭要求。清单完整校验后原子发布；旧文件不覆盖。计划阶段不登记日期、不发送mutation、不调用sensor评估，不写正式staging。
4. 根清单保存完整批准白名单，范围摘要由排序后的`dataset/date/asset/job/check/partition_set/正式目标路径`及现有schema字段名/类型的规范JSON生成，不含观察日、当前源码commit或临时进度。子清单无论剩余项如何减少，都继承根范围摘要和原控制目录；本轮实际执行项只能是根白名单子集，不能按“剩余日期”重新算摘要另开目录。字段/目标合同变了不得接续原批次，先修订设计。这个摘要只定位请求记录，不表示文件自行授予权限，也不是业务完成证明。
5. 每个Raw动作首次记录时，用既有`build_repair_attempt_run_key(subject=raw_asset,repair_scope_id=trade_date,attempt=1,attempt_scope=原动作登记日)`生成身份；一旦已有持久化意图或原生run，跨日继续也沿用原身份。仅连`request.json`都未创建的动作可在子清单中确定当前日期身份；已有准备请求即使尚未创建send_intent，也保持原请求内容和身份，不覆盖旧文件。不能仅换观察日就再提交一次。
6. Silver身份在提交前通过现有builder绑定刚读回的同日已绿Raw SHA，不在实际请求中发送占位符。跨日子清单继承已提交动作的run_id、run key、请求摘要及未决意图；重新核对源/日历/代码/文件，已完成仍跳过，新成熟日期只列建议范围，不自动合并。
7. 清单的**观测有效期**为生成日次日00:00上海时间；过期先停止新的登记/任务提交，仍可inspect和读回已有任务。它与业务授权分开：同一剩余范围、处理规则及读写边界已经明确批准且未被管理员限定到期时，只需按父链重新只读核对、生成新清单并记录继承的授权依据，不为同一范围重复请示。管理员若明确限定批准时间/准确请求版本，则严格遵守该限制；新增日期、失败重试、改变合同/预算/写入范围等不继承旧许可。任何新清单都不能把旧大盘一天的授权扩成48项，原已提交身份和已完成事实保持。

### 70.6 工具防重复、请求记录与单次提交

工具锁为`continuation/executor.lock`，与`moneyflow/writer.lock`是两个文件。apply打开前校验路径、挂载/同盘/空间及无符号链接，再用`flock(LOCK_EX|LOCK_NB)`持有工具锁到会话退出；第二份工具在任何mutation前退出，不删除/重建锁绕过竞争。不同清单也用同一把工具锁，防止交叠范围同时推进。它不阻塞原正式job使用writer.lock；worker只在原写入阶段持有原锁。

控制目录按`<批准范围摘要>/<dataset>/<date>/<register|raw|silver>/`分开，不能像单日脚本一样复用全局`raw_launch`、`raw_delivery.json`。每动作分别保留不可改写的`request.json`（准备好的请求/身份）、`send_intent.json`（即将或可能已经发送）及`response.json`（实际原始响应）；`observation.json`只原子更新最后观察。只有request而没有send_intent，才能在核对原生仍未开始后认定尚未进入发送阶段。它们用于避免重发和定位run，不是第二份业务成功账本；删除/损坏记录不能令工具假定“从没提交”。

请求流程固定如下：

1. 在锁内先读取原生登记/运行/交付与既有请求记录，检查§70.7。查找job＋partition＋原run key；还须检查同job/partition是否有未被本批记录覆盖的运行。查询返回上限3；重复或无法解释的运行即停止，不能挑一个成功的使用。21个资金流sensor必须关闭，本批日期不得与外部人工维护并行。
2. 重新验证白名单、当前允许动作、清单有效性、源码/加载、日历/配置、原生队列与写入维护条件。只允许精确addDynamicPartition和原有完整launchRun；请求中不得含任意job、子步骤选择、预算覆盖或额外源参数。
3. **先独占创建request，再独占创建send_intent并持久化，最后才允许一次POST。** 两文件均拒绝覆盖，文件和父目录分别fsync；一旦send_intent存在就进入“可能已发送”，即使实际尚未调用网络也不能自动重发。请求包含数据集/日期/层、请求JSON摘要、标准身份、原生查询的已知状态、时间下界和预算。原响应拒绝覆盖；观察文件采用同目录临时文件→flush/fsync→os.replace→目录fsync。响应/进度写失败即停止新提交，不能回滚已提交业务数据。
4. GraphQL `launchRun`不按run key自动去重。读取操作可在预算内重试；登记/launch不使用HTTP自动重试。异常、超时、响应损坏或退出后“可能已发送”的记录先按原身份读回：仅找到一个与提交前状态、job/分区/来源位置/run config/请求身份一致的run时接回观察；找到多个、找不到、服务仍不明时都停止，**没有查到不等于可以重发**。
5. 只有完整持久化状态能证明该动作还在“准备、未进入可能发送阶段”，且当前原生/文件事实也没有对应写入时，才允许首次发送。已写发送意图但进程在真正POST前退出，也保守按不确定处理，不猜测。
6. 动态分区登记超时后只读核对精确key：存在则继续，重复登记不作成功次数；不存在且发送结果仍不明则停止。不得删除分区、run、事件、claims、pending或候选来制造可重跑状态。

### 70.7 状态判断表与恢复限制

**先识别并核对本工具已经提交的run，再决定是否存在冲突。** 不能先用“全实例active为空”挡住自己的续跑。以下每个分支都须有独立测试：

| 当前真实状态 | 唯一允许的动作 | 禁止动作 |
| --- | --- | --- |
| 未登记，且无文件/物化/运行/未决意图 | 登记清单内这一天，读回后重新判断 | 批量登记所有未批准日或历史来源缺口 |
| 已登记，Raw尚无文件/物化/运行，且从未发送Raw | 提交一个完整Raw任务 | 因日期已登记直接算完成 |
| 原记录Raw/Silver run为QUEUED/STARTING/STARTED/CANCELING等未终态 | 只继续观察该run_id | 生成新身份或再次launch |
| Raw成功且检查/文件/来源证明齐，Silver尚未发送 | 绑定Raw摘要，提交一个完整Silver任务 | 重采Raw或写入不同日期Silver |
| 两层已成功并满足全部交付条件 | 读回并跳过，增加已验收数 | 为了生成本地成功文件再跑一次 |
| 收到成功响应但本地结果未保存，或响应未知 | 按§70.6核对原生唯一运行；可确认则接回，否则停止 | 用“本地无response”判断未提交 |
| run成功但相应物化/check缺失、失败、过旧；文件已落但无完整原生交付 | 停止并记录精确不一致，保留文件和运行事实 | 补造绿事件、自动覆盖或只补跑子check |
| run失败/取消，或源为空/不稳定/数量下降/身份错误 | 停止并保留reason code、候选及来源证据 | 本工具自动加attempt、换run key、跳过错误继续后续日期 |
| 找到未记录的同日运行、重复运行、文件与摘要冲突、Raw发生新修订 | 停止，重新审计范围/来源再形成修复方案 | 按最新文件随意重新绑定Silver或覆盖既有数据 |
| 清单/源码/加载失效，但有已提交run | 停止新写请求，按run_id读回真实终态；数据验收待重新核对有效依据 | 把停止工具写成任务失败，或把未验收run写成日期完成 |

本步“可恢复”明确只指：工具中断后找回已有任务、继续等待，以及保留已验收日期并接上尚未提交的下一层。它**不承诺失败任务换run_id以后自动复用旧候选**。现有asset用`context.run.run_id`作为operation_id，已有同operation_id的文件恢复测试不能替代新run重试验收。失败后的候选复用、已有文件但无事件、真实修订等修复，必须按具体现场另立原方案内的修复步骤；当前命令没有这条隐藏重试链。这是明确停止策略，不是等待开发时临时决定。

### 70.8 正常排队、停止与可见进度

其他原已开启的89个sensor保持原状态。其他数据集有正常运行/排队任务时，允许本工具把当前唯一一个资金流任务提交原生队列等待，不改全局并发1、不插队、不停别人的任务。提交前目标资金流池仍须显式容量1、无不明占用；观察本人queued/running时允许它正常占槽/等待，不能仍要求claimed/pending均为0。发现另一个资金流writer或人工bootstrap维护则停止新提交，不清理其锁/槽位。

正常停止方式为当前工具Ctrl-C/SIGTERM：在每个本地动作、mutation前和状态轮询间检查停止标志；一旦收到，不再登记/领取/提交下一动作，保存当前run_id和原生状态后退出。本步不发送terminateRun，不声称后台任务随工具取消；需要取消正式job时沿用另行批准的现有原生操作。进程被强制结束时依靠已持久化意图和原生run恢复，不在finally里删除请求记录。

每10秒最多轮询一次当前run；只负责输出的定时器可每10秒打印最后已确认状态和等待时长，不读写业务或增加完成数，并单独保留“最后实际进展时间”，不能用定时输出冒充推进。提交、排队、下载/整理、检查、验收各阶段均输出当前表/日期/层、已验收数/批准总数、已登记数、已提交数、当前run_id、原生状态、等待时长、最后更新时间和reason code；每次有界I/O前后可更新阶段，正常运行不连续30秒无输出。打印“仍在等待”不增加已完成数，进度只在真实交付核验后增加，续跑初始数由原生事实重建。ETA显示“暂无法估算”。

每个原任务观察上限120次/20分钟，起点与累计次数写入请求记录，重启工具不重置。到观察上限仍在运行：标明“任务仍在后台，本工具停止观察和新提交”，保留run_id，不标失败/取消；后续inspect可读回，重新安排观察预算须显式说明，不能悄悄无限等待。跨午夜、后台失去心跳、源码/配置改变也先停止新动作；已有run真实结果仍须与工具退出原因分开记录。

### 70.9 源码和加载证明的更新规则

先保存当前整个orchestrator源码/项目配置清单，再逐项确认资金流运行实际依赖：七表asset/job/check/sensor、两类writer、publication/readiness/数量基线、字段/路径、资源、SQL/连接、标准请求/身份及本工具源码。相关依赖、共享定义或加载入口有变化时必须重新对账和跑受影响隔离测试；不能只凭文件名认为无关。

稳定的未提交文件本身不构成拒绝依据。当前周/月线改动已涉及paths、schema及catalog；已核对资金流路径/schema符号未变，但这不等于整个代码位置已经重新加载验收。其他改动须明确是否进入加载范围，并保留核对结论；无关且未进入实际运行/加载闭包的改动，不为了追求全仓干净而反复停工，也不据此修改/提交他人文件。

开发验收须使用无正式凭据、隔离DAGSTER_HOME的当前Definitions加载结果。正式apply必须绑定当前已确认代码加载记录/serverId，核对14资产的job/分区/check/依赖和21个开关。清单记录整个源码库存供审计，真正的写前比较必须依据已核验的运行/加载依赖清单；不能仅因全库存中无关文件摘要改变就阻断，也不能把共享路径/schema文件整份排除。若按符号判断无关，需记录所比较AST符号和导入/调用闭包依据，未能证明无关就停止确认，不能自己猜。发生未经确认的代码加载、运行依赖变化或无法解释的新模块时停止新提交；本工具绝不自行reload、重启或修复共享开发。若只是本工具包新增且未进入Definitions，须说明这一点，不能无故再重载一次。相关源码在每次新写动作前及每个日期验收后比较；无关变化单列审计，不修改原清单摘要或“默认忽略所有变化”。

工具退出结果固定区分：0表示当前命令正常完成，报告必须另有`mode`及交付结果，plan生成成功不能当作数据完成；2表示输入/清单无效；3表示事实冲突或需要人工处理；4表示仍有后台运行、预算到期或待继续观察；SIGINT正常停止返回130。apply的报告只有批准项全部验收后才能标`complete=true`，部分完成必须保留剩余项、当前run和原因。

### 70.10 性能测算和拒绝条件

工具元数据的有界实现补充：源码库存最多3000个文件、导入依赖闭包最多1000个文件、单动作目录最多8个控制文件（含中断残留临时文件），均收敛到`ContinuationPolicy`；超界停止，不能递归扩大读取。原采集的请求/时间/SQL内存上限直接引用既有moneyflow合同常量，不在新工具复制一套可调整值。

以下均为开发约束，不是新实测结果；原账户配额已确认够用，不再审计配额。实际行数估算引用10-17验收报告中的09-30物理行数，不能冒充48天的实测：90、387、1031、6024、5215、5572行，加大盘每天1行，预计本批约128239行/层；未来合法增长不因此裁剪。

| 项目 | 本步预算/估算及处置 |
| --- | --- |
| 对象、日期、枚举 | 固定七表；当前48个日期单元，单清单最多49；仅DC板块按现有三类请求，不能把三类拆成新数据集 |
| 正式动作量 | 当前最多48个新增key、48 Raw＋48 Silver完整任务、96正式文件、对应96物化/96blocking检查；若已完成则减少，不增加补造事件 |
| 源请求与分页 | 预计222次请求，含两轮，DC板块各类分别分页；已有每Raw64次/300秒、每轮20000行、page size2000保持，工具不能自行重试源 |
| 等待与总时长 | 两轮间隔累计至少48分钟；48个Raw活动预算合计至多4小时，不含排队/Silver/check，不能写成整批ETA。最多96个任务各120次状态观察；会话到观测失效时停止新动作；须先按§70.5重新核对和生成子清单，不能直接改旧文件有效期 |
| 计划/汇总只读 | 默认先按表≤10日批量读取，单次plan/最终汇总至多400次有界helper/原生读、300秒、RSS768MiB；不重扫7804天历史。超限保留未完成审计结果，不能发布可执行清单 |
| 执行只读 | 每日最多5个转换（登记、Raw提交/验收、Silver提交/验收），每转换≤40次有界读；每原任务另≤120次轮询。当前48项上界`48×5×40＋96×120=21120`次，另计划/汇总各≤400次；进程重启继承已用计数，不从0再给预算。每run查询≤3条，readiness沿现有100事件/检查上限；读回未知响应也记入对应转换预算 |
| 常驻内存 | 当前一个日期的控制/汇总元数据，≤49项计划元数据；业务行不进入工具内存，不能读取整批业务JSON/Parquet明细 |
| DuckDB与scan/join | 复用单日完整校验和SQL全字段对账，512MB/1线程/no-spill；无跨日期join。Raw数量门禁最多读前5个基线文件，并按当前执行时事实取得；不重复在sensor中扫描 |
| 磁盘和控制文件 | 沿用新增总量32GiB、启动可用≥64GiB门槛；计入本批run-scoped候选和验证文件，不能只算96正式文件。控制清单≤4MiB、单动作请求/响应/观察文件各≤64KiB、整批工具控制文件≤16MiB，不保存业务明细、token或无界事件日志 |
| 持久化与事务 | 原job逐文件校验/os.replace/checkpoint不变；工具每动作fsync后提交，状态文件逐个原子替换。无覆盖48日期的长PG事务，无远程库事务；业务写入由原job自己的正式边界负责 |
| 唯一写入和重试成本 | 一把独立工具锁＋原生队列/资金流容量1＋原writer锁；工具恢复优先读原run，新增重复源请求应为0；正式job失败重跑不在本步能力和预算内 |

预计行数和请求量不构成质量“应等于”值；只使用真实源与当前合同。超时间/内存/读取/空间预算、schema/分类/行数门禁失败、不明运行、源码/加载冲突和开关变化均停止新动作。不能自动改预算、删文件腾空间、换来源或跳过坏日期。控制目录空间应按本批已知run目录有界统计，只遍历本批原生run_id对应、已核验的dataset/date运行目录，每run最多512个普通文件、相对深度最多8，遇到符号链接或超界即停；该新增工具策略同样集中在ContinuationPolicy并写入清单。统计调用数在隔离压力测试中测量；不得全盘递归扫描所有历史staging来算一次余量。

### 70.11 硬口径—实现—测试对应表

下列拟新增测试以当前固定七表生产合同和既有真实报告/来源文档为依据；字段名/类型/日期/主键/空值及分类样本须先与生产者核对。expected使用独立字面值，不调用被测planner生成预期。计划阶段不预填任何“通过”。

| 编号/必须做到的事 | 代码点 | 正反验收 |
| --- | --- | --- |
| C01 只允许七表和明确成熟日期，不增加历史缺口/新日期 | contract、plan | 七表完整样本；未知表/休市/09-30前/当天未成熟/越权日期拒绝；不完整plan不发布 |
| C02 按真实各表字段/键/分类验收，复用原完整job | contract、state、submission | 15/12/12/18/15/13/20列及三类独立金样本；同列数错字段、错类型、重复键、缺分类、子步骤选择拒绝 |
| C03 已完成跳过、Raw完成只补Silver | plan、state、execution | 真实定义隔离链路；仅登记不算完成，Raw/check缺失不能继续，过旧Silver/摘要冲突停止 |
| C04 跨进程只提交一次 | submission | 两个真实子进程同时启动，第二个在POST前退出；检查后崩溃/意图后崩溃/响应后崩溃均不盲重发；锁与writer不同且不死锁 |
| C05 未知响应按原生事实核对 | submission、state | 服务已创建但响应丢失可接回；未查到、多条、不同job/日期/config/位置不得重发或误认 |
| C06 本人active接回观察，正常其他任务可排队 | state、execution | 本人queued/started不触发全局active拒绝；别人正常job不被取消/改优先级；另一个资金流维护者阻断 |
| C07 跨日保持已发送身份，剩余差集不重复 | plan、submission | 午夜前意图、午夜后父子清单继续；已完成不重采，旧Raw identity不换日；新日期不自动加入、旧清单不能发送 |
| C08 正式失败和残缺交付明确停止 | state、execution | 文件已提升但mat/check缺失、FAILED/CANCELED、数量下降/分类异常、Raw新修订：保留原事实且无后续POST/绿事件；不得承诺新run复用旧operation_id |
| C09 退出工具与取消原任务分开 | execution、CLI | Ctrl-C/SIGTERM、强制进程退出、观察超时；不领取下一动作、不发送terminateRun；原run仍可完成并由下次读回 |
| C10 恢复事实不靠本地“成功”标记 | state、submission | 伪造/损坏/丢失控制文件、路径越界/符号链接、已有未记录run均不能重复写；状态写失败不回滚业务文件/原生run |
| C11 资源与进度有界 | contract、execution、state | 49项元数据压力、≥10日拆批、记录/文件/查询上限反例；每10秒观察、预算不因重启重置、完成量只随真实交付单调增加 |
| C12 自动化与其他项目保持 | CLI、submission静态门禁 | Mutation白名单只含登记/launch；拒绝sensor评估/开关、pool setter、reload、runless event、Prod访问及任意源/根/配置覆盖 |
| C13 源码/配置/加载证明按实际影响更新 | plan、state | 相关代码/实际加载漂移阻断，无关稳定脏文件不一刀切；旧加载证明不能冒充当前；21 sensor非STOPPED即停止 |

新功能测试按现有项目`.venv`、临时HOME/instance/Lake及无正式凭据的方式运行；实际GraphQL提交边界用本机隔离假服务/确定响应替身，双进程竞争须用真实OS文件锁而不是mock锁。原受保护的catalog/static/root-guard与I03～I08仍用原受保护启动器，不把普通新功能测试冒充这些门禁。基础回归保留七表已有定义/写入/基线/恢复测试。只重跑本步触达和依赖变动实际影响的范围；若共享字段、路径或请求行为发生变化，则先停止并扩大消费者审计，不能默认沿用1742项旧通过。受保护测试始终使用原启动器和隔离资源；新模块不在允许清单时先补相应设计，不绕过或扩大为整个目录可读。隔离集成至少使用当前真实Raw/Silver job及checks完成七表最小链路，按真实来源合同构造输入，明确假源未覆盖真实网络。

### 70.12 开发顺序、正式样本和退出条件

本步开发按同一目标分为：先实现纯计划/合同/状态判断，再实现独立锁/持久化/单次提交，最后接入编排/CLI/隔离链路。每部分完成必须按C01～C13对账，不得先跑正式48项再回补测试。开发前重新记录当前代码、实际依赖和加载影响；其他周/月线改动不在本步提交范围。没有改变模块边界或共享合同，不更新主体依赖矩阵/CodeGraph架构快照。

开发完成的必要证据：新工具测试和上述相关回归通过，当前Definitions在无正式凭据的隔离环境加载通过，Ruff新文件默认规则及现有致命错误基线通过，文档与相对引用检查通过，C01～C13逐项列出测试/验证/未覆盖项。测试数量不替代真实来源/执行证据。

正式执行分开批准，不能从本次写文档推定。建议下一执行范围为大盘10-09这一天两个完整任务：用新工具在Raw已提交后正常停止工具（不取消job），再用同一请求身份接回，确认只出现一个Raw run、一次两轮来源采集、两层交付正确；再次调用同一清单应新增0请求/0登记/0run。该真实样本专门补工具继续观察边界，不重做已通过的10-08。结果不符则停止，不进入剩余清单。

新工具样本通过后，在明确批准的完整剩余清单内逐表处理；其他六表第一天完整读回验收后继续同表剩余日期。失败任务修复、sensor启用、未来新交易日及P5至少3个交易日验收均不属于本步开发或上述一个日期样本许可。最终批量退出条件是批准范围每项都有准确的原生/物理证明，已完成不重跑，未决/失败/停止数明确、完整历史保留证据充分，21资金流sensor仍STOPPED；未完成项不能省略或标成整个P4完成。

### 70.13 设计审计对账（开工前记录）

下表及本小节末尾是写设计时的审计事实；当前实现与未通过项统一见§70.14，不再以当时的“未实现”描述当前代码。

| 前次审计问题 | 已写明的决定 | 后续怎样证明，不冒充已完成 |
| --- | --- | --- |
| D1 仅有大盘一天及1行15列 | §70.3固定新工具职责，§70.4逐表真实合同，复用原完整任务 | C01～C03及七表隔离链路；新工具未实现 |
| D2 两份工具可能重复提交 | §70.6独立全局工具锁、动作意图先持久化、单次POST | C04/C05/C10跨进程与崩溃测试，正式样本新增运行数读回 |
| D3 本人active被挡、响应丢失不明 | §70.7先认本人run；§70.6唯一原生结果核对，不明即停 | C03/C05/C06，不能只测HTTP正常返回 |
| D4 跨日身份变化且清单假设全缺 | §70.5真实差集、父子清单、继承原身份、过期不发送 | C07及已完成/半完成独立样本，子清单缩小范围不改根记录目录 |
| D5 文件恢复被误当成正式新run续跑 | §70.7限定为继续原run观察；失败后停止，无隐藏重试入口 | C08/C09；新run复用旧候选不在本步声称范围 |
| D6 其他正常调度导致阻断、退出语义不清 | §70.8沿原生队列排队，工具退出不取消job，观察有上限 | C06/C09/C11；不修改89个现有开关 |
| D7 八项旧检查未覆盖批量工具 | §70.11完整正反测试与真定义隔离集成，§70.12明确正式样本 | 开发完成后逐项补实证，不把旧1742或八项算新工具通过 |
| D8 工作区和加载证明已变化 | §70.9区分实际依赖和无关修改，重新验收加载影响 | C13；本轮静态核对不代表当前整个Definitions已重新加载 |

本轮完成原方案/LLD互引与本地链接核验、14个Raw/Silver字段结构核对、48项/96任务/222请求/128239行估算和21120次执行读上界算术对账，8项审计问题与13条实现/测试硬口径均有唯一落点。文档检查未访问正式资源、未运行功能测试。

本轮静态审计已给这8项问题逐项确定处理方式，并对照当前真实代码/消费者和原性能规则校核设计；**结论仅为文档设计缺项已补齐，不是新工具已实现、已测试或获准正式执行。** 后续若实测证明某个前提不成立，必须先回本节及方案§75修订影响和验证，再满足已有确认规则进入下一动作，不能以临时脚本绕过。

### 70.14 2026-10-17实现、实测及验收阻塞（修正前记录）

以下为问题发现时的历史事实；修正后状态及复验结果见§70.16。

用户批准“提交修改，如果没有新的卡点就推进完成本步”后，先提交三份原文档/根规则，提交号`d631ae974`；随后按§70.3新增七个工具源码文件和六份测试，未更改已有Dagster定义、共享合同、受保护启动器或其配置。CodeGraph开工分析覆盖原合同、writer、readiness及调用入口，开发后执行`codegraph sync/status`，索引正常；没有跨子系统依赖、Lake路径或架构矩阵调整。

工具已经实现plan/inspect/apply、固定七表和成熟SSE日期白名单、父子范围限制、跳过已验收/仅补Silver、独立跨进程锁、请求和发送意图先持久化、未知响应核对、观察原run、失败停止、信号停止、持久化读取/观察预算、代码/配置/加载核对及有界文件核验。它不直接写业务Parquet或补造事件。原生分区标签/完整步骤的真实差异已先同步§70.4再修正新工具。

证据文件：

- [开发及验收报告](../../reports/moneyflow_p4_continuation_development_20261017.json)：本轮源码摘要、99项新测试、267项相关回归、C01～C13测试映射、真实只读结果、未通过门禁及日志摘要。
- [隔离Definitions加载报告](../../reports/moneyflow_p4_continuation_definitions_isolated_20261017.json)：实际命令`.venv/bin/dg check defs`、退出0、临时instance/无正式凭据、113个依赖文件及736项源码库存；加载前后库存一致。它只证明隔离加载，不能代替正式serverId/加载确认。

99项新测试覆盖真实双进程锁竞争、意图后真实进程退出、实际SIGINT/SIGTERM、真实本机假HTTP服务响应丢失、独立原生身份反例、49项压力、代码/加载漂移和文件遍历边界；新测试进程峰值RSS为368492544字节，低于768MiB。七表隔离链路使用当前真实Raw/Silver job、asset check、临时SQLite事件存储和Parquet，来源/时钟及HTTP提交边界使用替身。in-process测试适配器显式核对它与正式GraphQL在origin及空asset selection上的差别，没有放宽正式validator；正式native identity另以独立反例及10-08既有任务只读核验。每表重复调用均新增0源请求/0任务；故意损坏文件后停止。267项既有回归分别在新进程运行，覆盖七表定义/写入/恢复/来源及数量门禁；不宣称真实网络采集或正式队列恢复已验收。

另外用新只读backend核对既有正式`moneyflow_mkt_dc / 2026-10-08`：9次原生读取，两层各1行，准确绑定原run、物化、blocking检查、当前摘要和来源证明，判为complete。没有重新提交、登记、采集或写湖。原Raw/Silver run分别仍为`7f9ea4b6-171b-4177-b545-0d245b768e38`及`06491beb-e782-4898-85f9-1b110f8cbfb0`。本轮未作任何正式mutation、启用sensor、设置容量、reload或重启服务。

| 未通过项 | 当前代码/实测依据 | 本步处理与退出条件 |
| --- | --- | --- |
| B1：受保护启动器仍要求已删除文件 | `tests/stock_suspend_confirmed_test_runner.py:263`仍列`defs/bootstrap/stock_weekly_event_files.py`；文件已由`09ea909fd`正式删除，当前Git无该路径。目录治理和run-contract静态套件均在启动器预检退出，不能记为测试断言通过 | 保留原失败日志，不恢复退役实现、不拓宽目录读权限、不改启动器。后续须先审计重构后的精确文件白名单/消费者并完成修正设计和既有确认，再改并复跑 |
| B2：根门禁将历史报告中的测试名误作运行引用 | 原启动器执行根门禁，到第三份源码切片失败；`tests/architecture/test_lake_console_retirement_guardrails.py:160`扫描`moneyflow_p4_daily_guard_evidence_20261013.json`，命中的只是其中保存的测试函数名称，无实际被禁命令或import | 保留不可改写的历史报告，不删字段迎合检查。后续须审计运行代码、运行配置与历史证据的识别边界，保留真实禁用引用的反例测试，再修正原门禁并复跑 |

上述两项在本轮首次实测发现，说明此前开工审计没有覆盖测试基础设施当前可运行性；不能用历史通过或本轮366项通过替代。**当前状态为“功能实现及局部验收完成，完整开发收尾阻塞”，不满足§70.12全部退出条件。** 新增实现和本小节记录留待提交；正式10-09样本、剩余48项、自动更新及P5均未开始。本次授权未扩展到受保护启动器/根门禁修正，下一步先落实其方案与审计，满足原确认要求后处理B1/B2；通过后再回到§70.12既定正式样本顺序。

### 70.15 两项测试问题的修正设计（2026-10-17，用户已批准修正并复验）

目标是消除§70.14的B1/B2，让原检查真实运行；不恢复周线旧实现、不削弱网络/正式Lake/数据库隔离、不删除历史报告，不借本步登记分区、运行正式job、切换sensor或重载服务。用户本轮已明确要求“马上修正这俩问题，然后复验，继续推进”，覆盖以下测试修正及隔离验证，无需重复请求同一授权。

**代码与影响面审计。** 已核对原启动器`source_files_for_scope/policy_for`、consumer套件真实imports及当前defs文件库存，CodeGraph检索后用当前代码补足测试文件未清晰索引的部分。isolation/adapter/regression/root-guard源码列表均无失效路径；仅consumer列表残留6项：`stock_weekly_event_files.py`、`stock_weekly_event_instance.py`、`stock_weekly_events.py`、`stock_weekly_history.py`、`stock_weekly_adj_bootstrap.py`和`prod_db/stock_weekly.py`。它们已被周/月线重构提交`09ea909fd`删除，现行调用方为`stock_period_history`及其CLI；保留的旧CLI明确抛出retired错误，不能写入。删除这6个失效权限条目，保留上述拒绝入口的测试读取权限。

consumer用于真实全量定义导入/AST审计，当前还必须读取5个已存在的新模块：`defs/bootstrap/stock_period_silver_cli.py`、`defs/checks/stock_period_silver_checks.py`、`defs/io/stock_period_silver.py`、`defs/run_contracts/stock_period_silver.py`、`defs/stock_period_silver.py`。已逐项读取其imports：它们与现有周/月线asset/check/catalog相连，其余本地依赖已在精确列表内。只新增这5个普通文件字面路径，不自动收集目录、不新增目录递归权限；consumer唯一文件数从728变为727。其余4种scope保持原列表，原runtime目录身份校验、network deny、正式路径deny及启动/计数/skip/xfail门禁保持。`CONSUMER_SOURCE_FILES`本身是原有隔离配置：默认仍为精确静态tuple，来源/持久化为原启动器源码，仅consumer套件消费，下次生成隔离policy生效，不新增env、DB、CLI或全局设置。

**历史证据与运行代码分开。** 根门禁保留Git跟踪/非忽略新文件的完整库存，以及所有Python文件的真实退役import检查。将现有运行引用判断提成测试文件内纯函数：只将`lake_console/reports/`下的`.json`识别为报告数据，允许包含测试名称/历史引用；不排除整个reports目录。该目录中的`.py/.sh/.mjs`仍检查，正式代码/配置路径下的JSON/YAML仍检查，名称相似的`reports_backup`也不能绕过。原错误报告只保存了`cases`里的测试函数名，不是运行配置，不改写其内容。新增独立字面正反样本，证明历史报告允许、真正命令/import/配置仍能抓住；根套件固定断言数随新增参数样本同步，原断言不减少。

**实现文件。** 仅修改`orchestrator/tests/stock_suspend_confirmed_test_runner.py`、根`tests/architecture/test_lake_console_retirement_guardrails.py`，新增`orchestrator/tests/test_protected_test_runner_inventory.py`核对当前真实文件库存和失效/符号链接拒绝。两份资金流原方案/LLD同步记录；既有周/月线实现、共享脏文件及旧执行证据不改。

**验证与预算。** 先用新增反例证明修正前失败，再复跑原consumer目录治理、run-contract静态、asset-check增量治理、root-guard与I03～I08；这些仍只通过原受保护启动器执行，不直接pytest绕过。新增启动器静态库存测试只读本地源码，使用项目现有venv和临时资源，无Dagster/网络/正式数据访问。复跑资金流99项新测试；上一轮267项既有回归代码/依赖未变，保留其摘要，不为测试基础设施修正重复源采集。根门禁仍按原每1000文件切片，原完整Git库存不缩减；每child沿原时限/资源/失败即停策略。只保存小型元数据/日志到临时目录和reports，不读写业务行、无源请求；无新增数据量/事务/配额成本。

中断保留日志后重跑测试，不撤回或改写业务事实；失败不跳过、不降断言、不扩大文件/网络权限。完成条件是新增正反样本、上述原门禁、当前隔离Definitions、Ruff和文档检查全部通过，并记录准确数量和代码摘要，再将本步开发验收状态改为完成。若发现新的真实依赖差异，先回本节说明具体路径和调用方再调整，不恢复旧代码或盲放行整个目录。正式单日样本与全量接续继续遵守§70.12的阶段边界。

§70.15复验补充：B1修正后目录治理已能执行；静态套件暴露一个同源的旧断言问题：`test_gold_wealth_market_turnover_keeps_single_json_integrity_check`按三行源码字符串寻找`GOLD_WEALTH_MARKET_TURNOVER_CHECKS`，当前catalog只是排版成一行，真实值仍是唯一integrity检查。已读取真实赋值、check定义及目录治理消费者，并对全静态套件可解析的多行assertIn做只读核对，仅发现这一处失配。修正范围补入`tests/test_run_contract_static_gates.py`该断言：解析实际赋值AST，要求赋值唯一且字面tuple恰为原单一检查名称；原JSON类型、唯一check断言均保留，113个逻辑测试不减少。补同方法内独立单/多行及空/多项/错名样本；不修改catalog或期望业务值。该修正是完成原静态复验所必需，继续按本轮已批准的修正/复验范围执行，原隔离边界和正式动作禁区不变。

§70.15增量治理对账补充：原目录/静态检查已通过后，增量治理套件实际执行发现测试矩阵未登记七表Raw/Silver共14个资产及已存在公告Raw资产。已读取七表真实blocking checks、`moneyflow_delivery_readiness`及各sensor转发的`MoneyflowAutomationContract`，确认检查参与同日就绪判断；当前通用测试适配器仅识别AssetReadinessSpec，漏识别这类合同。公告实际有file_contract、delivery_reconciliation两个blocking check，无对应sensor readiness入口；正式保留清单也未包含这些资产。只在已被其他任务修改的`tests/test_asset_check_incremental_governance.py`新增独立资金流/公告段：category保持KEEP_BLOCKING_DAGSTER、retention_allowed=False；资金流readiness=True、公告False；测试实际消费者发现补识别sensor模块中真实导入并转发的MoneyflowAutomationContract。保留周/月线原有未提交段，不重排或收走他人差异，不改生产检查、retention列表或任何调度。对账仍由原6个完整方法核对catalog、实际checks和实际consumer，补独立保护断言，不能仅把缺项过滤掉。该项属于本轮完整复验中发现的测试清单缺失，按用户要求修正后复验；不是新增数据集或业务能力。

§70.15当前工作区刷新：收尾核对发现16:05周/月线另有实际修改：两个period合同变化，并新增`defs/asset_guards/stock_period_silver_readiness.py`。已读取该文件及两个合同的新增接口，内容只服务周/月线update/event evidence，不修改资金流合同；但当前全量defs审计确需读取新模块。白名单在已审计5项之外再补此1个普通文件，consumer现为728项；仍不开放目录，不改动这些他人源码。旧隔离加载证明因此不能继续当作当前证明，最后一次验收须重新采集库存和加载结果；资金流源码本身未变，不凭“无关”跳过实际影响核对。若加载前后库存再次变化，则该次证明作废，不标当前验收通过。

### 70.16 两项问题已修正、开发验收完成及下一步准备

本轮按用户指令完成§70.15修正，并以原受保护启动器完成复验；当前本步开发状态从“验收阻塞”变为“开发验收完成”，不是P4全部完成。证据见[复验报告](../../reports/moneyflow_p4_continuation_gate_recheck_20261017.json)、[本轮隔离加载报告](../../reports/moneyflow_p4_continuation_gate_recheck_definitions_20261017.json)。先前失败报告和10-13历史报告全部保留，已核对后者与当前Git HEAD的字节摘要相同。

| 要求/修正 | 真实落点及证据 |
| --- | --- |
| 周线旧文件不再需要 | 读取现行stock_period历史实现、旧CLI的retired拒绝及`09ea909fd`删除事实；consumer移除6条失效路径，按当前imports/全定义发现补入6个精确普通文件，最终唯一文件数728。其余4种scope列表不变，不使用exists过滤来默默丢检查 |
| 历史报告误报消除 | 根测试先按用途判断文件，报告目录JSON仅作为数据；同目录Python/Shell/JS、正式目录JSON/YAML及相似目录仍检查。11个独立正反样本通过；真实Python退役import检查仍覆盖原完整Git库存 |
| 拒绝坏权限条目 | 新增8项启动器库存测试；修正前实际2失败/6通过，修正后8项全过，包括真实缺文件、符号链接必须拒绝，当前defs发现与显式名单逐项对账 |
| 格式变化不改变合同 | 静态检查改读实际AST唯一赋值及原单元素tuple；单/多行都接受，空、多项、错名拒绝，原JSON类型及唯一check断言保留；113项逻辑测试不减少 |
| 治理记录与生产者一致 | 仅补测试矩阵漏登的14资金流资产及公告Raw资产，读取现行真实checks与readiness消费者；blocking/不进入专用retention的现状保持，原周/月线未提交段保留。6项原方法及180个子测试通过 |
| 原门禁真实复跑 | 目录治理12项、run-contract静态113项、增量治理6项通过；root-guard每切片24逻辑用例，8个切片均通过，完整Git库存7633项，无删减；I03～I08全部通过，包含启动防护正反、Python/native网络隔离及正式根拒绝 |
| 新工具仍正确 | 七表接续工具99项加库存8项，共107项最新复验通过，无skip/xfail代替通过；七个工具源码摘要与上一轮一致。此前267项既有回归保留其原日期/摘要，本轮不冒充重跑 |
| 当前隔离加载与边界 | 临时HOME/instance、无正式凭据执行`.venv/bin/dg check defs`，退出0，加载期间737项源码库存稳定；113项资金流依赖在收尾核对一致。Ruff新库存/根测试默认规则、项目致命错误检查及文档检查通过 |

本轮实际修改4份已有测试文件、增加1份库存测试，并同步两份原文档和新增复验报告；没有修改资金流业务代码、共享目录/依赖矩阵、正式Lake路径、asset/check/job/sensor、源请求或保留执行逻辑。测试代码层的新增读取严格为上文逐项审计的普通文件；I03～I08证明原网络、正式数据与启动边界未放宽。

**共享工作区的准确限制。** 隔离加载之后，三个既有周/月线模块又有修改：`stock_period_silver_readiness.py`、`stock_period_silver_cli.py`、`stock_period_silver.py`。它们不在已审计的113项资金流执行/工具导入闭包内；全库存文件集合未新增/删除，相关路径与当前摘要已单列在复验报告。不能声称整个共享项目源码从此不变，也不因此重跑资金流源采集或退回旧实现。本步结论绑定报告时间与资金流依赖；下一正式动作仍按§70.9重新核对当时实际源码/加载证明。隔离报告不是正式服务加载批准。

继续完成了下一步的只读准备：正式实例中`moneyflow_mkt_dc / 2026-10-09`未登记、无两层交付，确为已成熟SSE开市日；21个资金流sensor全部STOPPED；资金流池显式容量1、未占用、无pending，daemon/14资产合同读回通过。下一动作应从登记这一天开始，再按§70.12执行Raw提交后停止工具/接回原run/Silver/重复零新增的样本。此处只读准备不构成可执行清单或正式写入授权，正式源码加载绑定尚需在该步骤核对；未悄悄扩大到剩余48项。

本轮正式mutation、分区登记、运行提交、Tushare请求、写湖、开关修改、容量设置、reload及服务重启均为0。源码/文档/报告改动尚未提交或推送；后续按用户提交指令白名单处理，不混入周/月线他人修改。

§70.16末次核对补充：在上述全套复验通过、生成报告之后，周/月线继续修改了`run_contracts/stock_period.py`与`run_contracts/stock_period_silver.py`，另有4个period helper实现变化。两个合同位于保守导入闭包内，**末次核对已不再与本轮隔离加载摘要一致**；不能沿用上文“生成报告时一致”的事实证明当前正式加载。五份本次修正测试的摘要未变，全套测试通过记录保留，但正式执行就绪为False，已追加`post_report_recheck`及精确路径/时间。不自行修改、回退或锁住周/月线实现，不因此重复重跑已经通过的测试；待共享代码稳定后，刷新受影响验证与正式加载绑定，再进入10-09正式样本。本步已完成测试缺陷修正和对应复验，不能据此声称共享工作区从此稳定或正式样本可以直接运行。

### 70.17 10月9日大盘单日执行说明与当前代码审计

**目标及边界。** 按用户本轮继续推进指令，执行§70.12既定的 `moneyflow_mkt_dc / 2026-10-09` 单日真实验证。本次最多登记1个日期、启动2个原有完整job、生成Raw/Silver各1个文件及其原有检查；预期每层1行15列、Tushare两轮共2次请求、0 reject。21个sensor保持STOPPED，另外47项、所有Prod数据库、共享周/月线修改和配置setter均不在本步范围。不取消Dagster后台任务，不改调度时刻。

**开工核对。** 2026-10-17 16:45正式只读核对：当天已成熟且SSE开市，尚未登记，没有Raw/Silver文件、物化或任务，下一步确为register。84份已验收资金流业务源码摘要均与已验收记录相同；对提交7bed457a148e26b08398bf8d29b361d98626d9fc的共享符号比较确认：paths中的lake_path/raw_moneyflow_path/silver_moneyflow_path，14项moneyflow字段定义，以及目录moneyflow相关35项节点（含14个分区枚举、14个分区模型调用和7个Raw资产构造；补充独立核对14个Raw/Silver构造全部相同）AST保持。共享period合同新增completion/update函数只由周/月线消费者使用；资金流路径、检查及writer不调用它们。CodeGraph explore已检查dependency_files/verification的调用方，再以当前导入与AST核对补足动态Definitions加载边界。当前113项依赖整文件摘要及737项库存已重新采集，隔离Definitions加载通过且前后稳定，不修改工具白名单或忽略共享文件。正式14资产/job/分区/check/依赖读回吻合，21开关STOPPED；绑定serverId 906ed8b6-8fd2-4f1f-b724-3ce491b35e69。新工具位于defs外，不需要reload。

**具体操作。** 工作目录为 `/Users/congming/github/goldenshare/lake_console/orchestrator`，正式DAGSTER_HOME为 `/Users/congming/.goldenshare/dagster_home`；SDK查询仍通过已有只读入口，唯一正式变更走固定本机GraphQL。只读准备已保存 `/private/tmp/moneyflow-sample-20261017-pp5aj2f8/verification.json`（SHA256 2356a8705568b81a09f838d44391e3c9159201caca133b52a55565780927ecc1）及scope.json。命令：

```sh
.venv/bin/python3 -B -m orchestrator.moneyflow_continuation_cli plan --scope-file /private/tmp/moneyflow-sample-20261017-pp5aj2f8/scope.json --output /private/tmp/moneyflow-sample-20261017-pp5aj2f8/plan.json
.venv/bin/python3 -B -m orchestrator.moneyflow_continuation_cli inspect --plan /private/tmp/moneyflow-sample-20261017-pp5aj2f8/plan.json
.venv/bin/python3 -B -m orchestrator.moneyflow_continuation_cli apply --plan /private/tmp/moneyflow-sample-20261017-pp5aj2f8/plan.json --expect-plan-sha256 369da01df15dfa733ac74e76a48952cf1a6bf2abdd2208d040d5eb0e3fbaba1a
```

先在日志及持久回执看见Raw run id，再仅向CLI进程发送SIGTERM；停止退出后运行同一apply命令接回原run，不给Dagster job发取消信号。写前再次核对完整依赖、服务、日历、配置、一次一个资金流任务及物理冲突；新动作前发现真实变化立即停止。请求/发送意图/回执按既定工具规则保存在正式staging的moneyflow/continuation下，不改写旧请求，不靠重发处理未知结果。正式文件仍经原候选检查和同文件系统原子提升。

**预算和验收。** 一个日期、最多3项mutation、2个完整job；Raw正常两轮请求间隔至少60秒，上限64请求/300秒/20000行、768MiB RSS，SQL 512MB/1线程/不spill；正式新增文件预计约5KiB，保留原32GiB写入/64GiB余量门槛。每个job间隔10秒读回、最多120次/20分钟，预算持久化，排队不伪造完成；超时仅停止新提交，保留后台任务及接回依据。源码变化不终止已提交任务，先观察原run。仅两层run成功、检查准确绑定对应物化、物理schema/日期/键/行数/摘要、来源两轮证明、Raw/Silver逐字段转换全部一致，才计本次1/1完成；停止/接回必须证明只有一个Raw run、两次来源请求。随后同一apply应0新增登记/0新增job/0新增源请求。结果、命令和准确清单SHA另行追加，不能提前标完成。当前总体接续仍1/49，剩48，单日通过后才变2/49、剩47。

### 70.18 实测恢复阶段错误的修正设计

**已观测原因。** 16:47登记10-09并提交Raw run 23b6eeee-9189-44bb-a812-0951bc20a5c7；仅停止CLI后退出130，后台仍STARTED。恢复apply只看registered就将phase设raw；随后重复收取Raw阶段读额度，已有raw预算从首轮检查累计至40而触发read_budget。此前假原生边界guard不读数据库，未覆盖真实写前检查的读量，原单元通过不能证明此项真实恢复已经通过。

**实现及影响面。** 只改defs外`moneyflow_continuation/execution.py`与对应execution测试，不改请求、Journal、额度常量、共享业务文件或CLI参数。阶段必须由已经完成的初始原生/物理snapshot的next_action决定：待注册→register，无Raw→raw，Raw已绿→silver；若原run仍在执行，直接用既有journal及run id进入wait_run观察，成功后再进入下一阶段，不重复计入上次提交阶段预算。初始snapshot仍严格验证原任务身份、检查及文件，未登记/失败/非本工具任务等原拒绝保留。poll预算和所有旧action预算保持，不清零、不加额度、不新增Raw。

**验收及继续。** 先在隔离资源构造原生已提交、Raw阶段预算恰为40的反例，分别覆盖后台仍运行和已成功两种恢复时机；修正前必须失败，修正后只新增Silver一个job，Raw仍只有原run、raw预算仍40，未绕过新写前guard；已有超时/源码变化/过期/未知结果/49单元/真实七表job回归一并复验。只读观察已有Raw不等待修正，不取消任务。随后重新生成无正式凭据的当前Definitions证明及113项完整依赖证据，以原单日plan为parent生成同范围子清单保留root/request/run，更新源码证明；不能改原plan或budgets.json。新清单SHA写入执行记录后用原CLI接回并完成单日验收；其他47项和21个自动更新边界保持。性能、读写路径及失败处理沿用§70.17，修正不扩大任何预算。

§70.18执行前复验：两项恢复反例修正前均退出4而失败，修正后与七表真实job/Parquet隔离链路及原新工具回归共109项通过（15.85秒），Ruff及文档检查通过。最初将测试临时根放入允许输出的/private/tmp，导致既有“禁止输出目录”反例前提不成立；已纠正测试命令使用默认隔离临时目录，未修改该测试或产品边界。后台原Raw已成功，只读子清单判定下一步silver。当前隔离Definitions再次通过，113依赖/737库存保持，正式serverId及21停止状态不变。保留原plan及所有40次Raw检查记录，子清单 `/private/tmp/moneyflow-sample-20261017-pp5aj2f8/repair1/plan.json` SHA256=19000c4b0ef4a4d4e1fda26939ba158d551c180802497b58b9c9c5329f1213e1，parent SHA=369da01df15dfa733ac74e76a48952cf1a6bf2abdd2208d040d5eb0e3fbaba1a，root_scope_digest保持2934652b347cc928bbbb7576638baf05955bb65d3c4c026ac9ba1deeb7ed5f5a。下一命令为同一工作目录下 `.venv/bin/python3 -B -m orchestrator.moneyflow_continuation_cli apply --plan /private/tmp/moneyflow-sample-20261017-pp5aj2f8/repair1/plan.json --expect-plan-sha256 19000c4b0ef4a4d4e1fda26939ba158d551c180802497b58b9c9c5329f1213e1`；读取原Raw事实并仅启动尚缺Silver，不重新登记或下载。

### 70.19 单日验证已完成及后续准确待办

2026-10-17 16:53独立只读验收通过，详见[10-09正式单日验收](../../reports/moneyflow_p4_continuation_market_20261009_acceptance_20261017.json)（SHA256 6ec3adbdc089626f0070b3a881a2e3486924c75f130f869e48d807b60bb3a2bf）。本步正式变更仅登记1个日期、启动2个完整job、生成2份文件及原有2条物化/2条blocking检查，来源请求2次；没有sensor变更、配置setter、reload、Prod访问或其他日期写入。

| 层 | 原生run id | 物化 / check id | 结果 | 正式文件 |
| --- | --- | --- | --- | --- |
| Raw | 23b6eeee-9189-44bb-a812-0951bc20a5c7 | 7630545 / 1636315 | SUCCESS，1行15列 | 2612B，SHA256 5a1b514102d11e3bac35be81841833a8b10d0c6ff36f1056313569182eaec0df |
| Silver | 09d2f9ee-903f-4fdb-adc6-d93d93b7361b | 7630573 / 1636316 | SUCCESS，1行15列 | 2588B，SHA256 f17e61165ae320ebd827dd939a60fea5c8eca8eb01b8de1dcae65eb672ce31ba |

检查target的storage_id、run_id及timestamp均准确绑定对应物化；Raw来源凭证记录2请求、稳定间隔60.196303秒，源端/归一化/两层写入各1行、reject 0，Raw日期VARCHAR到Silver DATE及其余14字段逐项通过原检查。初次工具SIGTERM退出130，原Raw持续执行；旧版本恢复曾因read_budget退出4，按§70.18修正后，原Raw已成功，新工具直接转Silver，只新增1个整理任务。正式实测覆盖“停止后接回已完成的同一Raw”；“接回时Raw仍运行”的修正路径由新增隔离反例覆盖，不虚称又做了第二次真实下载实验。全部旧清单、请求和预算保留，Raw提交检查计数仍40。再运行相同子清单退出0、complete=true，独立读回每层恰好1个run/物化/准确绑定check，两次来源采集未增加。

修正后工具、库存及七表真实job/文件/检查的隔离回归109项全部通过，新增两项反例修正前均失败，Ruff和文档检查通过。资金流84份业务代码保持，当前113依赖/737库存隔离Definitions验证通过，正式14资产合同、serverId和21停止状态保持。[当前隔离加载](../../reports/moneyflow_p4_continuation_sample_definitions_20261017.json)与[源码/服务核对证据](../../reports/moneyflow_p4_continuation_sample_verification_20261017.json)已持久保存。先前267项原业务回归和完整受保护门禁沿用本日先前记录，本次未重复冒充复跑；没有业务字段、API/CLI参数或依赖矩阵变化。

**准确进度与下一步。** 只针对10-08、09、12～16七个成熟交易日重新只读核对七表，共49项，203次有界读取、未扫描全部历史。已完成2项（大盘10-08、10-09），剩47项/94个完整任务：大盘剩5天，其他六表各7天。7804项历史接入结果保留。已生成[剩余47项清单](../../reports/moneyflow_p4_continuation_remaining_plan_20261017.json)，SHA256 5d3da048513b7d99cd0051280f42c83bd2451182a625b1c15b9fb784d677b252，未apply；该清单及其代码证明保存于仓库reports，避免仅依赖临时目录。下一阶段按该范围接续，先各新表首日完整验收再继续同表，沿用§70的预算/原生恢复/不重发规则。当前单日步骤已收尾，没有未观察的活动资金流run；21自动更新保持STOPPED，启用及P5真实调度验证继续待办。

### 70.20 整体第一步：47项正式接续执行说明

**目标、授权与禁止项。** 用户本轮明确要求按方案继续并完成整体第一步，授权承接§70.19已列出的剩余47项/94完整任务。父清单为`lake_console/reports/moneyflow_p4_continuation_remaining_plan_20261017.json`，SHA256=5d3da048513b7d99cd0051280f42c83bd2451182a625b1c15b9fb784d677b252，47项、root_scope_digest=79c34e4ed75be094554311d6b46d29f5be11ae2d1310303a85f5f32dc39628d0。完成这一清单及独立物理/原生对账为本轮终点，21个sensor始终STOPPED；不启用调度、不进入P5、不新增成熟日期、不重跑大盘10-08/09、不补历史来源缺口，不访问Prod/BIYING、不修改其他家族、配置或重载服务。

**当前代码及影响。** 原CLI、固定七表合同、原完整job及原检查不变。执行路径为CLI→plan/verification→既有状态核对/持久请求→固定GraphQL登记及launch→原生队列→原Raw/Silver writer与checks→物理和原生验收。84份已验收资金流业务源码保持；本次开工发现`run_contracts/stock_period_silver.py`增加周/月线`resume_from_execution_id/recovery_run_id`，当前catalog只导入该模块的check_names；资金流工具、七表asset/writer/check不调用新增函数。读取实际模块及import消费者核对后，仅更新无正式凭据的隔离加载、当前113项完整依赖和737源码库存证明，旧证明/旧清单保留，不修改shared period实现。CLI仍在defs之外，不需要reload；每次新动作由原guard重新验证源码、已加载14资产/21开关、日历、实例配置、容量1、挂载/空间及无冲突写入。

**执行分段与命令。** 工作目录`/Users/congming/github/goldenshare/lake_console/orchestrator`，正式DAGSTER_HOME=`/Users/congming/.goldenshare/dagster_home`。只用当前项目.venv。新源码证据与13段的scope/plan/精确SHA、正式控制请求和运行身份分别保存；每个子清单均通过CLI plan的`--parent-plan`继承同一47项root，不能新增或重置旧请求/预算。大盘5天；其他六表每表先10-08一天，独立读回完整schema、键/日期、源两轮/数量门禁/行数、摘要及精确mat/check绑定并保存表级样本报告，再处理同表10-09、12～16六天。每一日期仍Raw成功且准确绿检后才启动Silver。执行入口模板如下，实际绝对路径和摘要在开始该段前登记：

```sh
.venv/bin/python3 -B -m orchestrator.moneyflow_continuation_cli plan --scope-file <本段scope.json> --output <新的本段plan.json> --parent-plan /Users/congming/github/goldenshare/lake_console/reports/moneyflow_p4_continuation_remaining_plan_20261017.json
.venv/bin/python3 -B -m orchestrator.moneyflow_continuation_cli apply --plan <本段plan.json> --expect-plan-sha256 <本段实际SHA256>
```

只读准备文件位于`/private/tmp/moneyflow-full-20261017-fv3pao_e`，最终证明、13段清单/命令、表级样本与总验收持久保存至reports。正式请求及逐动作观察沿原工具保存到`/Volumes/datasource/data_lake_staging/moneyflow/continuation/<原root>`；每job候选沿原staging/run_id/dataset/date，正式文件仍只在`/Volumes/datasource/data_lake/raw|silver`，无跨日期长事务。

**性能及失败规则。** 此次47个日期、最多47次登记/94次launch、94份正式文件及各94条物化/准确blocking检查；预估220次来源请求、每层约12.8万行。47轮稳定等待合计至少47分钟，Raw活动预算上限235分钟，不含排队/整理，不给出虚假整批ETA。原单Raw64请求/300秒/每轮20000行/768MiB、SQL512MB/1线程/no-spill、每动作40读、每run120次10秒观察及20分钟、总新增32GiB/余量64GiB保持；不并行占用资金流任务。计划和汇总每命令≤400读/300秒；固定13段额外只读规划成本有界（首日1项、同表后续最多6项），不能用重复执行规避动作或poll持久预算。每段只读初始核验及每表首日读回单独记录，最终49项汇总复用有界批读，不深扫7804日历史。

中断先观察原run并使用原请求和预算接续，不重发；跨日只生成同范围、同root的剩余子清单，原授权继续覆盖，不自动扩大。原任务失败/未知响应、物理或check不一致、数量/分类门禁、相关代码/服务变化或预算超限均停止新动作、保留成功日期和现场。无关源码变化须按实际调用与加载核对后更新证明，不能擅自忽略全部shared文件；不取消其他调度，不修复或覆盖源数据来造绿检。每60秒内报告当前表/日期、实际完成数、剩余数和等待/失败原因。

**验收。** 每个新表首日保存真实来源行数、规范化/Raw/Silver行数、reject及原因、表合同/全字段转换、准确run/mat/checktarget及文件摘要。47项全部两层就绪后，独立有界核对全49项的原生唯一run/物化/通过检查、当前文件及源证明，当前接续49/49、剩0；对同根完整剩余清单再apply必须0新登记/0新job/0新来源请求。记录实际请求/耗时/读取/文件及行数、原7804日历史结论保持、所有21sensor仍STOPPED，然后完成本步方案对账。测试沿用上一轮109项及原业务/受保护门禁记录，若生产代码不变不重复声称复跑；本轮增加的是正式执行证据，不拿隔离结果替代。

§70.20执行前记录：当前隔离Definitions通过，113依赖保持；加载后改变的两个period helper不在该依赖闭包内，按原verification规则记录为无关变化，不重跑资金流采集或扩大读取权限。13段的绝对清单路径、SHA256、完整plan/apply命令已保存于[执行命令清单](../../reports/moneyflow_p4_continuation_full_20261017/execution_manifest.json)，当前源码及隔离加载证据也保存在该目录。首段为moneyflow_mkt_dc 10-12～16五日，plan SHA256=e3a083379fc08df15a4f3639feb26c091bb43a367c2b046fa3eb63edabfb72d9，执行其原CLI apply命令，首段写前guard已只读通过；准备阶段正式mutation为0。表级首日验收后才运行manifest中下一段，不把命令清单存在当作实际数据完成。

### 70.21 单次启动前失败恢复设计与继续执行

**现场事实与为何需要新处理。** 2026-10-17 18:16:15，第十一段因`moneyflow_ths / 2026-10-14` Silver原生run 656aa7d0-94c5-477e-a72e-452a48618d2c失败而退出3。引擎记录为启动RPC的`DagsterUserCodeUnreachableError`/嵌套`Stream removed`，队列标记失败后，迟到worker 3228记录“Ignoring a run worker that started after the run had already finished”并退出；当前PID已不存在。无RUN_START/STEP_START、业务物化或实际check评估，只有创建run时的计划事件。正式Silver目标及该run的Silver staging目录均不存在；原Raw run 4bc448cd-db99-4441-9c21-a2ab7f999101成功且绿检/来源证明完整，5215行，SHA256=d813d99b7739b622d358fb8cc58916c816b0c3371c93474c0bb079244e2e1fc9。当前runtime再次检查通过、serverId仍906ed8b6-8fd2-4f1f-b724-3ce491b35e69，21个sensor均STOPPED。证据：[事件及错误链](../../reports/moneyflow_p4_continuation_full_20261017/failure-engine-cause.json)、[全部末次事件](../../reports/moneyflow_p4_continuation_full_20261017/failure-last-events.json)。只能确认这次启动连接中断和无业务执行，不能凭此声称已定位底层网络断流的永久原因；目前无须重启或reload。

旧能力不能直接接回：当前DefaultRunLauncher继承RunLauncher.supports_resume_run=False，Instance.resume_run也只允许IN_PROGRESS状态，不允许将FAILED原run改回执行中。当前工具的snapshots/reconcile要求同日每层最多一个run，Journal已持久保存本次失败响应；直接多发一次会破坏原合同。§70.7明确禁止自动失败重跑，故单列本恢复步骤。管理员在收到本节具体恢复问题后表示“刚才程序暂停更新了，现在可以继续推进了”，本轮据此继续该一次恢复及原剩余范围，不扩大为通用失败重试。

**精确范围。** 只新增一次上述Silver完整任务；沿用原Raw、原日期、原七表合同与根记录目录。原失败run/status/events/request/response/poll和提交预算完整保留，不删除、不改状态、不复写旧请求。禁止Raw重采、业务步骤/质量失败重试、已有Silver文件但缺交付的恢复、源修订、任意其他failed run、任意来源/根/配置/子步骤选择、递归重试及开启sensor。恢复再次失败即停止，不能自动申请第二个run。完成后仅继续原剩余10项中的其他9日：THS个股10-15/16、moneyflow10-08/09/12～16。整体成功仍为49项，不把一次失败从历史中抹掉。

**原生请求依据及读写。** 已读安装版dagster_graphql/schema/roots/mutation.py的GrapheneLaunchRunReexecutionMutation与implementation/execution/launch_execution.py的launch_reexecution_from_parent_run；原生支持parentRunId＋ALL_STEPS＋继承父tags，可得到保留父子关系的完整job新run，不传局部asset/op/check选择，也不靠run key自动去重。候选请求已保存为[明确请求草案](../../reports/moneyflow_p4_continuation_full_20261017/proposed_silver_reexecution_request.json)，executed=False，不代表已执行。请求为launchRunReexecution(reexecutionParams:{parentRunId:"656aa7d0-94c5-477e-a72e-452a48618d2c",strategy:ALL_STEPS,useParentRunTags:true})；parent ID为String，实际query与变量须在安装schema纯验证通过后使用。新run继承原job/partition/config/标准Silver run key，parent_run_id/root_run_id明确指向原失败run，仍应恰有原asset＋blocking check两个步骤。

**参数/配置审计。** 不新增env、Settings、数据库配置或业务开关。拟在本工具明确scope/子plan增加可选`launch_recovery`描述，默认无恢复（None）；仅允许1项，字段含dataset、trade_date、layer=silver、failed_run_id、Raw SHA及有摘要的只读失败证据。字段由本次运营批准范围生成，持久保存在新子清单，不能由错误消息自动推导批准。plan/CLI负责结构、原47项范围和单次上限；state负责真实父run/原请求/步骤和文件事实；submission负责独立发送意图；execution只在描述明确且全部门槛通过时动作；inspect和最终报告保留失败事实。旧无恢复清单仍按同一合同的默认无恢复语义执行，不能悄悄将它解释成通用重试许可。依本轮继续指令生成新证据/子清单并记录准确SHA；不得修改旧47项或13段清单。

**实现位置及全消费者审计。** CodeGraph explore已覆盖CLI→plan.request_for→Journal.read/submit_once→NativeBackend.snapshots/reconcile→execution.apply/inspect及对应测试，当前代码逐项确认：

| 落点 | 必须同步的行为 |
| --- | --- |
| moneyflow_continuation/plan.py、CLI | 明确解析/验证可选恢复描述，parent子清单只缩范围；原普通计划不产生重执行请求 |
| 独立moneyflow_continuation/recovery.py | 集中单次描述验证、失败前置条件及原生完整重执行请求；不能把特殊判断散落在七个业务writer |
| state.py | 对指定父run做有界事件、原请求、终态/worker退出/无业务副作用核验；严格区分已知启动失败与唯一有效子run，其他额外/未知/部分执行失败仍拒绝 |
| submission.py | 增加固定silver_reexecution动作目录（原silver目录并列），同一47项root内独立request/send_intent/response/observation；原记录不改；按parent＋标准身份只读接回，不明响应不重发 |
| execution.py | 原记录无恢复描述时仍失败停止；有明确描述时只提交一次完整重执行，观察它并验收；成功后正常下一日期，重复调用0新提交 |
| tests/test_moneyflow_continuation_*及新的恢复测试 | 更新每个真实消费者，普通失败反例保持，新增原生父子/明确许可/不确定结果/旧日志保护/预算/字段文件合同反例 |
| 本轮只读验收工具与报告 | 对这一个日期明确报告1个启动失败＋1个成功Silver；只计真实ASSET_CHECK_EVALUATION，区分失败run的计划记录；其他48项仍唯一正常run |

不修改资产、jobs、checks、sensors、catalog、Lake字段/路径、Tushare参数、资源和全局并发，不影响Ops/Web/qtf/Prod或架构依赖矩阵。重执行仍在原CLI受控动作中，不复制旧临时正式驱动链。新底层helper及恢复分支须覆盖所有上述调用方，不允许只在最终验收时过滤掉失败来冒充完成。

**执行前门槛。** 同日Raw成功且准确绿检/当前文件/来源凭证及固定SHA保持；父run确为原Journal已发送/响应绑定的这个Silver完整任务，FAILURE、父链无已有恢复；有明确的队列启动/IPC失败和worker最终退出记录，且不存在RUN_START/STEP_START/业务物化/实际check评估、正式Silver或任何该run候选目录。原始事件查询有界，截断或不明即拒绝；不得只匹配一句错误文本。原生服务/当前源码与加载、21个停止状态、单资金流任务、日历、挂载/空间和原父范围再次核对；有任一实质变化就停止。

**身份与幂等。** 原失败记录只读保留。新固定动作silver_reexecution单独fsync请求与发送意图后仅一次POST；读回须找到唯一parent_run_id正确、继承同job/partition/config/Raw run key和完整步骤的子run，不能只选最新成功。HTTP超时或进程退出仍先读parent关联及原意图；未找到不盲重发，已有子run则只观察。该父ID只许一个子run，第三个同层run或其他父链都拒绝。NativeBackend的“同日最多1run”只对清单明确记载且证明无副作用的这一个已知失败改为“原父失败＋唯一有效子run”，在报告中完整暴露两者；Raw和其他日期仍原口径。不能笼统忽略FAILED/CANCELED。

**性能预算与失败处理。** 原47项提交上限94增加为95，仅多1次原生重执行POST、1次独立发送/观察动作及1个Silver候选/正式文件；Tushare新增请求0，Raw活动、每轮行数、768MiB RSS、SQL512MB/1线程/no-spill、32GiB新增/64GiB余量等原界限不变。新动作读≤40、观察≤120次/20分钟、每次10秒；原预算不清零，新动作单独持久计数，不把上限扩给其他日期。启动失败证据读取≤20条该run事件、≤3条同日运行，超界拒绝。重执行成功前不得继续另外9日；再次失败或未知状态保留并停止，不再造新的恢复。恢复后预期原47项94次成功任务＋保留的1次启动失败；全49项98次成功任务＋该1次失败，实际物化/通过检查仍每层49条，不增加补造事件。

**测试、验收与批准顺序。** 先确认本节及额外1次Silver提交，再进入生产Python修改。隔离反例至少覆盖：无描述拒绝、错误dataset/date/layer/parent/Raw SHA、运行未终止、已有子run、存在RUN_START/STEP_START/物化/check/候选/正式文件、原请求不符、任何非指定失败与第三run、子run只执行局部步骤、HTTP丢响应及重启接回、旧记录/预算保持、第二次调用0提交。使用本次真实事件顺序与独立字面父子身份作为fixture依据，不用待测helper生成expected；新父子链与原七表真实job/SQL/文件隔离回归分开说明证据范围，并复跑已有109项及受影响静态/隔离加载/Ruff/文档门禁。完成后刷新源码证明、生成明确恢复子清单和准确请求SHA，通过原CLI只执行1次Silver，读回同日5215行13列及全字段转换、新run/物化/精准check target和Raw SHA；只此一步通过后才接回原剩余9日并完成49项全验收与重放。2026-10-17管理员已要求继续推进，本轮先实施及验证本节，再执行这一次恢复和原剩余9日；不设置pool/reload，49项验收前不声称第一步完成。


§70.21执行前实测（2026-10-17 19:11）：恢复代码覆盖plan/CLI、Journal、NativeBackend与apply/inspect，42项新恢复测试通过；完整旧109项加首批41项恢复测试共150项通过，补充原生reconcile绑定测试1项随后通过，合计151项不同用例。临时HTTP端口及受保护启动器子进程使用工具规定的提权执行；没有以正式资源做测试。原受保护目录治理及113项静态门禁通过，项目Ruff致命基线、本次文件默认规则和文档检查通过。当前隔离Definitions加载通过，114份依赖、740份源码清单加载期间稳定，84份已验收资金流生产文件及共享moneyflow AST均保持；当前正式服务身份未变、14资产合同一致、21sensor停止，无须reload。

本轮精确四段命令见[恢复及余下执行清单（附件已清理）](dagster-moneyflow-tushare-low-level-design-v1.md#report-attachment-cleanup-20261103)。工作目录仍为orchestrator，正式DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home，CLI只读PG并通过原生GraphQL提交，写入只限原已批准Raw/Silver目标及其run staging/事件和同一控制根。第一段仅THS个股10-14 Silver，plan SHA256=e014216c4b972eeb4463cfba3ef364689b922591b9129bf9cf7e0003ebc0d603；完整命令为 `.venv/bin/python3 -B -m orchestrator.moneyflow_continuation_cli apply --plan /Users/congming/github/goldenshare/lake_console/reports/moneyflow_p4_continuation_recovery_20261017/01-ths-oct14-silver-plan.json --expect-plan-sha256 e014216c4b972eeb4463cfba3ef364689b922591b9129bf9cf7e0003ebc0d603`。当前只读plan已验证原失败全部10条事件、worker退出、5215行Raw原摘要及无Silver/候选；没有提前POST。中断仍只读接回原恢复任务，响应不明不重发；成功读回后继续其余三段，不启用sensor。


§70.21恢复结果及源码核对刷新：10-14 Silver新run 3a5b03dc-c6c1-4284-b6c0-e981e26576ea已SUCCESS；独立读回确认5215行13列、两层全字段转换/摘要和真实blocking检查target正确，原失败run仍FAILURE；本次恢复新增来源请求0。当前40/49、剩9。CLI在成功后的源码检查因catalog摘要变化退出3，未继续任何下一日期；不是恢复任务失败，不能再提交第二个恢复任务。对比当前代码及已验收commit的AST，catalog变更仅周/月线Raw/Silver的3处notes说明，资金流35节点及84份生产文件保持；不涉及资金流数据合同或调用。按§70.9重新做当前隔离加载及源码证明，生成原47项同根新只读清单和3段剩余执行清单（THS两日、moneyflow首日、其余六日）；保留本节一次恢复描述，旧清单/记录/预算不改、不启用sensor，不因无关说明文字变更重跑数据。刷新仅更新当前核验依据，执行日期、完整job、预算及一次恢复上限均保持。


源码核对刷新已完成：114份当前依赖及740份源码加载期间稳定，正式服务serverId保持、21sensor停止。新的同范围总清单SHA256=b4b01f914d89e56068e47605ac8e466f4c8f7b8650a8670b844ac23de0a46cc7；三段剩余命令见[刷新后的执行清单（附件已清理）](dagster-moneyflow-tushare-low-level-design-v1.md#report-attachment-cleanup-20261103)。先执行THS 10-15/16，清单SHA256=d8f58632ef3335855c5e3d123c2be043a0587a7385cf0fea4f495f7f99d61b9e；其后moneyflow首日及六日摘要分别为77c87df9ece4751ec14529d6f01612b08c6102625c69ff0af601c577ed004d48、89d4d1cd865e2b26b170555582f7de37773ea699d828676a29969f08d0d71681。旧执行退出及恢复成功分别记录；本次不新增恢复任务或重写旧请求。


### 70.22 最终汇总前去除重复任务查询

**目标及当前依据。** 在§70.21的同根47项只读实测中，38项完成、9项待做时snapshots已耗396次读取。state.snapshots每层已按job＋partition读过至多3个run并拒绝重复，却在有Journal时又调用reconcile，重复按同样日期读一次、按run key再读一次。全部47项完成预计450次，超过原400次上限；不能通过提高上限、过滤失败或分次清零掩盖。CodeGraph已覆盖snapshots→reconcile/validate_run、CLI plan/apply/inspect及测试消费者。此步是完成原第一步验收所需的有界读取修正，不改变业务任务及外部契约。

**实现及硬边界。** 只改state.snapshots：复用本轮已经查到的唯一run，直接用validate_run核对原Journal完整job、partition、标准run key、空配置、origin、完整步骤，再核对持久化intent和原响应绑定；两层各少2次重复查询。原submit_once中的写前/写后reconcile继续独立实时查询，不复用缓存；重复run、错误key/日期/父链、未知响应、原失败拒绝、绿检及物理文件验证均保持。单次恢复仍按§70.21完整父子核验并保留失败，不能把本优化扩展为忽略失败。预计完整47项约266次snapshots读取，最终49项含额外事件汇总仍≤400；原300秒、768MiB、动作40次及所有写入预算不变。无新增配置，无源码加载或服务变更，无正式数据写入。当前THS两日正式段结束后再改本工具，避免在运行中改变依赖导致guard中止；之后刷新当前隔离Definitions/源码证明和同范围剩余清单，不改变已提交身份及持久预算。

**测试及验收。** 新增独立字面run key/原生run合同样本，断言snapshots每层只查1次且错误key、重复run、无intent、错误响应仍拒绝；先证明旧代码的查询次数断言失败，再修正。复跑受影响状态/提交/控制器/恢复和七表隔离真实job链路、Ruff/静态/加载/文档；用正式只读快照验证读取下降和当前全部已完成日期事实保持。剩余7日沿原完整job执行；最终49项独立审计、原47项重放0新增均必须在原预算内通过。失败/中断仍保留原请求、已成功日期与预算，不放开自动重试或sensor。


§70.22开发复验已通过：旧代码次数断言实际4次、预期2次而失败，4个身份反例原本通过；修正后5项全部通过，全156项隔离回归（含原七表真实job/检查/Parquet和42项恢复测试）、原受保护113项静态、Ruff致命基线及本次默认规则均通过。当前114依赖、740源码隔离加载稳定；仍无正式Definitions、源参数、配置或业务文件合同变更。

当前THS两日已结束并独立验收，各5215行，两层共4任务/4物化/4实际绿检、来源请求12，reject0。当前总42/49，剩moneyflow7日。更新当前核对依据后的精确命令见[最终剩余执行清单（附件已清理）](dagster-moneyflow-tushare-low-level-design-v1.md#report-attachment-cleanup-20261103)，同根47项SHA256=3566965e64feed34092a4f32c614eacf057159f884dd9bd686a9172c1a989b70，moneyflow10-08首日SHA256=a3ee1a2fc9185f213c47a0fb194b03f12430be67ccddedfa6a842ceb3e47bb1a，余六日SHA256=73cf2c14ce03bfb6323228898b517e44381e1aec3d75f8471516108e2e36c2c9。沿原CLI按manifest执行，Python加-u只确保进度日志即时可读，不改变业务参数；正式home、路径、停止/续跑及原预算不变。首日独立读回后才继续六日。


moneyflow10-08首日独立验收已通过（19:21）：两层各5572行20列、原始与规范化全字段转换正确，来源两轮6请求、retry0、reject0，准确绿检及物化均绑定成功run。证据见[首日验收（附件已清理）](dagster-moneyflow-tushare-low-level-design-v1.md#report-attachment-cleanup-20261103)。当前43/49，依原命令清单继续10-09、12～16六日，SHA256=73cf2c14ce03bfb6323228898b517e44381e1aec3d75f8471516108e2e36c2c9；无新增范围和源码修改。


### 70.23 新发现：60秒等待边界错误及待确认的单日Raw恢复

**已证实的失败。** 2026-10-17 19:27，moneyflow10-13 Raw run ca3d12ad-717e-4291-a87f-6c2a3d37204a在真实STEP_START之后失败。原生STEP_FAILURE异常链为ValueError: sleep length must be non-negative，准确堆栈指向defs/source_readiness/moneyflow_daily.py:91。该循环先用clock判断未满60秒，经过guard（包含另一次时间读取）后又用clock计算sleep；如果刚好跨过60秒，会传入负数。第一轮Raw候选已写完，收据仍collecting，无第二轮、无正式Raw/Silver、无物化或实际check评估，故不能把第一轮直接提升或报成功。大盘采集器source_readiness/moneyflow.py:74～76存在相同实现。现有测试Clock只有sleep才推进，遗漏了代码运行期间跨过边界的真实情况；此前测试通过不能证明这个边界安全。

当前已完成45/49；moneyflow10-08、09、12已通过，10-13失败，10-14～16未执行。六日CLI已经退出3，未跳过失败日期。既有THS10-14单次Silver启动恢复已用完，不能把§70.21的批准挪用于本次已开始业务的Raw失败。下面是待确认的新修复及执行方案，未修改生产采集器、未reload、未重试该Raw。后续§70.24审计证明只修等待不足，必须一并闭合该节的恢复、进度、总时限、加载和验收要求，不能把本节初稿当成已经可执行。

**修复目标、范围与依据。** CodeGraph已审计collect_daily_moneyflow→daily_raw_writer→daily_update→六个daily Raw资产及相应测试，同时追到大盘collect_market_moneyflow独立writer。首先修正两个既存采集器的同一等待计算错误：每轮先guard，再读取一次remaining；remaining≤0直接退出，否则sleep(min(1,remaining))，再次循环仍执行取消/300秒/RSS门禁。保留两轮独立请求、至少60秒的真实间隔、分页/字段/行数/内容一致性及所有拒绝条件；不缩短等待、不吞ValueError、不改Tushare参数、配置、schema、job、check、sensor或DatasetDefinition。修复同时覆盖7表的同类缺陷，已经完成的45项不重采。

**生产代码加载及影响面。** 修改仅两个source_readiness模块及独立回归；恢复控制涉及现有plan/CLI、recovery、state、submission、execution与全部测试消费者。实现前核对当前差异和CodeGraph影响面，不能改周/月线或共享合同。修复验证后，核对无活动资金流任务，按现行code location加载流程加载当前修正源码，再刷新当前隔离Definitions、原生14资产合同、21停止状态和依赖证明；不重启DG服务，不修改并发/pool或启用sensor。正式加载的完整GraphQL请求须先按安装版schema验证并列入本节执行清单，不能以只读名义调用reload。

**单日恢复的明确输入与持久记录。** 原launch_recovery（已执行Silver）保持原值及全部证据。拟新增可选collection_recovery，默认None、最多1项，只绑定本次moneyflow/10-13/Raw父run、首轮候选摘要、完整失败证据引用；不得由错误文本自动推断批准。plan/CLI验证root范围及不可更换父run；recovery集中验证这类真实等待失败，不复用“无业务执行”的启动失败断言；Journal固定新增raw_reexecution动作目录，原raw/request/intent/response/预算及候选全部只读保留。原生仅一次ALL_STEPS父run重执行，产生新run和新候选目录，重新完成两轮下载，不复用collecting候选；原run仍FAILURE。子run须同job/日期/空配置/标准原Raw key、parent/root均指原父、完整asset+blocking check。没有批准项或未知/额外父子、第三个同层run、其他业务失败均拒绝。不能做成通用retry-failed开关，也不支持第二次恢复。新Raw成功且准确绿检/来源证明通过后，原正常Silver按新Raw摘要执行，然后才进入10-14～16。

**执行前门槛及副作用核对。** 固定父run确为原Journal已发送并有响应的完整Raw任务，终态FAILURE、worker退出，事件有界≤60条且不截断；唯一STEP_FAILURE为上述ValueError且堆栈准确指向等待计算，必须无STEP_SUCCESS、业务物化、实际check评估或正式Raw/Silver。候选只允许已核对的首轮目录、raw.parquet及collecting收据，没有第二轮验证或promotion；独立按现行20列/主键/日期审计首轮并固定摘要。此旧候选仅证明现场，不作为正式数据。原Raw已实际请求来源，缺少最终收据中的计数，必须明确已存在的成功分页数和未知重试数，不能声称请求为0或精确总请求数已知。

**预算及中断。** 原47项最大任务尝试从95增为96，仅增加本次Raw恢复1次提交；原成功目标仍94个完整任务，全49项最终98成功＋2保留失败。失败父候选和新候选均计入原32GiB/余量64GiB；由于collecting收据没有elapsed_ms，不改旧收据，按已验证事件绑定并保守占用单Raw完整300秒活动预算，计入原4小时总上限。失败请求按已有成功分页数作为下界、原单run64请求作为上界计账；新run仍≤64请求/300秒/768MiB、每轮≤20000行、等待≥60秒，预期新完整两轮6请求。新raw_reexecution动作≤40读、观察≤120次/20分钟/10秒，旧计数不清零；元数据总命令≤400读/300秒。仅明确这一个失败允许collecting证据改按上述保守计量，其他不完整收据仍拒绝。写前持久化新请求/发送意图，响应不明先读原生唯一子run，未找到不盲重发。新恢复失败即停、不递归重试；传输失败、源修订、质量或数量失败仍保留现场并停止。

**测试及验收。** 独立时钟夹具必须模拟在循环判断、guard、计算remaining之间自然跨过60秒，先证明旧代码对六表及大盘都能传负数失败；修正后断言每次sleep严格为正、第二轮请求前真实间隔≥60秒、时间未满不提前、取消/超时仍拒绝。不得让测试时钟只有sleep才走时。复跑7表采集/真实job/check/Parquet回归、156项控制回归及受影响保护/静态/Ruff/加载。恢复新增反例覆盖未授权/错父/错候选/实际业务成功或正式文件/非该错误/额外子run/部分选择/响应丢失/旧记录预算保持/失败不再重试/重复0新增。修复及加载通过后先只执行10-13完整Raw＋Silver并独立读回，成功再继续三日；全49项独立验收须同时保留2失败与2条计划但未评估的check记录，原47项重放0新增。完成前不得把45/49写成第一步完成。


§70.23只读收尾补充：独立核对已完成45项、每层105996行，共90份正式文件、90次成功任务、90条真实物化及90条准确通过检查，核验311读、原400上限保持。另保留THS10-14启动失败和moneyflow10-13等待失败，整个49项范围当前92次任务（90成功＋2失败），无活动资金流任务，21sensor仍STOPPED。详见[45项独立验收与剩余状态（附件已清理）](dagster-moneyflow-tushare-low-level-design-v1.md#report-attachment-cleanup-20261103)。失败Raw首轮5574行20列、3个持久化成功分页，collecting收据无最终request/retry计数；完整成功来源收据证明200次请求，失败任务额外请求下界3、原策略上界64，整个范围当前来源请求只能报告203～264，不能伪称精确总数203。证据见[失败现场（附件已清理）](dagster-moneyflow-tushare-low-level-design-v1.md#report-attachment-cleanup-20261103)。此首轮未提升，既有45项不重采；新恢复问题已向管理员明确提出，尚未收到答复前不修改采集器、加载或提交新Raw。


### 70.24 剩余四日前置风险审计（先审计，不开发或重试）

管理员要求在修复之前检查未完成任务的风险，避免继续逐个碰错。本轮范围仅moneyflow10-13～16的下载、60秒核对、分页/限时/取消、Raw/Silver发布、失败任务接续、当前源码加载、查询/空间预算、45项保护及49项最终验收/零新增重放。依据为当前代码、原生失败证据、原控制记录、安装版SDK、原方案§75.16和本LLD§70.23；使用CodeGraph核对采集器→request session→writer→publication→asset/job/check，以及CLI→plan/Journal→state→execution。只读正式DG及Lake；隔离实验只用/private/tmp、假源/时钟/临时实例，原生产代码与tests不修改，不请求Tushare、不reload、不注册/重试、不启用sensor、不改周/月线。

审计单位为4日/8个预期成功job、原2个保留失败和全49项验收。正式审计每命令≤400读取/300秒、只读事件每失败≤60条、同日运行≤3条；只枚举指定4日和现有47项控制根，不扫描7804日历史。文件只校验指定候选/基线及已完成45项摘要；隔离风险实验内存≤768MiB、每用例≤20秒，最多12类场景，不联网、不用真实凭据。失败实验记录当前真实结果及独立预期，不修改实现或期待值来造通过；结论必须区分确定缺陷、尚未实现的恢复要求、已有保护、外部残余风险和未知项。结束时将每项对应到代码/实验/现网只读证据及修复验收条件，回填原方案和本LLD。若实测发现§70.23恢复设计还不完整，先补齐该设计，不直接编码。审计报告使用原本轮reports目录，原证据不覆盖；工作中断可从保存的报告接续，不触发业务任务。


**§70.24审计结论：目前不具备继续正式执行的条件。** 2026-10-17 20:40只读复核仍为45/49，90份文件的摘要/行数及成功交付全部保持。四日均为成熟交易日；moneyflow10-13只有原失败Raw，14～16无任务及正式文件。资金流任务无活动者，池容量1且空闲，21sensor均STOPPED；日历和instance配置保持，挂载及同设备正常，剩余空间约2.66TiB，超过64GiB要求。读取288次、约5.85秒、正式写入0、Tushare请求0。完整证据见[剩余风险审计报告（附件已清理）](dagster-moneyflow-tushare-low-level-design-v1.md#report-attachment-cleanup-20261103)。

| 项目 | 核对到的真实问题 | 修复或继续前要求 |
| --- | --- | --- |
| R1 等待边界 | 两个采集器都可在真实走时/提前醒来后传入负数sleep；隔离实验均复现-0.00015秒 | 每轮guard后只计算一次剩余时间，到点退出，否则只等正数；两处同时修，测试覆盖自然走时、提前醒来、取消及预算，等待仍至少60秒 |
| R2 Raw失败接续 | 现工具只允许指定Silver启动恢复；直接再启动Raw会被判重复。同一控制根读失败collecting收据时，disk_budget已只读复现raw_activity_proof | 全部plan/CLI、父子识别、Journal、提交/观察、状态流转和磁盘/活动预算同时迁移；只恢复指定10-13 Raw；失败预算保守300秒，旧记录/候选不改。新Raw成功必须进入普通Silver，不能误走Silver恢复的“完成”分支 |
| R3 进度和只读状态 | 先完成1项、后失败1项的独立样本，apply返回完成0/剩2；inspect直接抛异常，无法看到逐项事实 | 先统计已ready事实再决定停止，失败仍禁止提交；inspect保留全清单成功/失败/待做事实和明确错误退出码，不能因为一个失败把已完成进度清零 |
| R4 请求总时限 | 安装版SDK的timeout=30是连接/读空闲超时；300秒检查只能等阻塞调用返回后执行，不保证到点结束。慢速分块本地假源以0.1秒timeout执行约0.277秒仍成功 | 先补完整的资金流专属总截止时间及取消设计，再实施。需能终止进行中的请求并释放资源；不能只改大timeout、用仍在后台跑的Future替代，或擅改全项目TushareResource/global配置。所选机制、平台/线程限制、进程或连接成本及资源释放必须验证，本轮尚未选定/实现，不得声明300秒硬终止已具备 |
| R5 当前加载依据 | 当前serverId为1dee22e1-cff8-4af2-8195-f70354f9c35a，旧证明为906ed8b6-8fd2-4f1f-b724-3ce491b35e69；114份依赖及源码成员均未变化 | 修复后重新核对当前源码与加载，刷新隔离Definitions和正式14资产/21停止状态依据；不得因标识变化盲目reload。确需加载修正源码才按授权加载一次；保持原完整47项parent/root，生成剩4日子清单，跨午夜只刷新同范围，不重置原预算 |
| R6 最终验收 | 当前只读验收脚本只识别原Silver父失败；增加Raw恢复后，重复run及计划检查会再次被判错。不能靠临时脚本跳过失败冒充完成 | inspect/实际验收/重放统一识别两组明确父子。全49项预期98成功任务＋2保留失败=100任务，98份正式文件/物化/实际通过检查，2条“计划但未评估”记录单列；不得删除父失败或把计划记录算实检。验收逻辑和命令保存进现有受维护入口/证据，不只留在/private/tmp |

**测试及证据边界。** 新增审计实验未改生产代码或仓库tests：两种采集器的时间边界均复现；一项已完成+一项失败的进度错误复现；inspect失败丢逐项事实复现；丢HTTP响应的独立替代原生边界实测仍只有一次POST及一个原run。另用现有独立真实5572行公开夹具、跨页/尾页、同量内容变化、取消/预算、hash和逐文件提升/接回等37项针对性隔离回归全部通过。它们证明现有保护，不证明尚未实现的Raw原生父子恢复。特别是原test_exit_after_replace_resumes_without_source_or_rebuild保持operation_id=resume直接调用helper，不能据此声称更换Dagster run ID后的整条链已验收。

R4的官方依据为[Requests超时文档](https://requests.readthedocs.io/en/latest/user/quickstart/#timeouts)，本机Tushare1.4.29/Requests2.34.2源码也已核对。HTTP实验仅127.0.0.1、无效测试token、单次假请求，未访问Tushare或正式资源。隔离实验见[边界结果（附件已清理）](dagster-moneyflow-tushare-low-level-design-v1.md#report-attachment-cleanup-20261103)及[慢响应结果（附件已清理）](dagster-moneyflow-tushare-low-level-design-v1.md#report-attachment-cleanup-20261103)。测试失败场景按现行代码原样记录，没有改预期或实现凑通过。

**本轮修复应合在一次完整交付中。** 复用已有原生重执行、Journal及受控提交能力，不再复制第二套正式执行器/临时writer。配置继续沿现行来源；若总截止时间设计需要新增或改变参数，必须先补默认、持久化来源、全部消费者、生效范围及测试，不得散落脚本和常量。R3只改变观测完整性，绝不能放开任何失败后的写入。R6不可只改报表，须与真实父子/文件/check合同同迁移。上述实现均需沿原方案确认后开展；本轮没有编码或提交正式任务。

**修复后的整段隔离演练。** 在临时资源中一次走完“45项已完成保持→原失败Raw及首轮现场→一次显式新Raw→新Raw准确绿检→普通Silver→后续三日→全49项验收→原47项重放0新增”。至少插入：发送后丢响应、控制器退出接回、已完成项后遇失败、错误父链/候选/部分步骤、观察超时以及慢速HTTP总截止时间。新Raw恢复不得调用旧Raw提交目录或旧动作预算，不得直接记complete；普通提交的写前/写后独立原生核对不省略。最终report必须有成功、保留失败、未执行和来源请求未知范围，不能用“统计0”掩盖错误。此整段通过才允许正式恢复；正式先仅10-13读回，再10-14～16，保持原顺序。

**成本和后续中断规则。** 剩余4个日期，最多新增3次日期登记、8个成功job/8份文件；预计正常24次来源分页请求，硬请求上限仍每Raw64、四日总新增≤256，不计原失败任务未知请求。Raw总活动预算仍4小时，旧失败按300秒保守计入；SQL512MB/1线程/no-spill、进程族内存768MiB、总文件32GiB/余量64GiB保持，R4新增资源成本未测完不得认为预算通过。每动作40读、观察120次/20分钟（包含排队）、全命令400读/300秒不增加；最终49项及新增Raw父子分支须实测在此上限内，不能分次清零规避。控制进程退出不取消后台任务，先找同一run接回；已批准原范围内控制接回、只读证明刷新、跨日同root子清单刷新不重复请求业务批准。真正源内容不一致、20%下降、文件/检查不一致或新的未授权业务失败仍停止，不能为减少暂停而吞错。

10-13已只读审计前五来源日，行数中位数5572，首轮5574未触发行数下降；但第二轮与14～16实际返回尚未请求，不能提前宣称源端全部可用。旧Silver历史恢复还用数字PID检查进程是否存在，未来PID复用可能造成误报；当前未触发，最终验收用例需区分已完成交付事实和无关PID，不能引入广泛进程管理功能。外部断网、服务退出、真实源修订和文件发布后未形成原生交付等无法靠本次审计保证不发生；后者须独立处理，不能把现有逐文件checkpoint等同于任意原生失败可自动恢复。

### 70.25 剩余四日的完整修复设计（开发前记录；实现结果见§70.26）

#### 70.25.1 目标、依据和禁止项

本节对应原方案§75.18，按管理员本轮“先完成方案和LLD，再开始修复代码”的指令编写。它完成技术选择和开发约束，不表示管理员已经批准新Raw恢复或源码加载，也不是实现/正式验收报告。§70.24中“总截止时间尚未选定”是当次审计事实，现由本节明确；原风险报告不改写为通过报告。

最近一次正式只读证据为2026-10-17 20:40：45/49完成，两层各105996行，90份文件/成功任务/物化/实际通过检查；保留2次失败。剩余仅`moneyflow / 2026-10-13、14、15、16`。本轮写文档不重新读湖、不调用源端。执行范围固定到这四日；两处采集器修复覆盖同类缺陷，但不重采其他六表或已完成45项，不处理历史缺口，不扩到新日期，不启用21个sensor，不进入P5。源接口字段、分页、日期、schema、asset/check/job名称、run key生成口径和并发配置保持。

依据包括当前两个source_readiness采集器、`resources.TushareResource.call`、`tushare_request_policy._BoundedRequestRunner`、两套Raw writer/update/publication、`moneyflow_continuation`及CLI、原生失败事件、四份remaining_risk报告和当前安装版Tushare1.4.29/Requests2.34.2。CodeGraph本轮使用`codegraph_explore`核对`effective_runs`、`disk_budget`与控制入口影响面；索引未完整给出的动态resource调用、临时验收脚本和SDK边界以当前代码补查。无Foundation/Ops/Biz/QTF或前端消费者，不改变主体依赖矩阵。

#### 70.25.2 硬口径与实现位置对账

下表是后续开发清单；所有“修改/新增”均指待开发，不能读成已经实现。路径相对`lake_console/orchestrator/src/orchestrator/`。

| 硬口径/风险 | 真实实现位置及待改动 | 必须取得的证据 |
| --- | --- | --- |
| R1 60秒核对间隔不能缩短、sleep不能负数 | `defs/source_readiness/moneyflow.py`、`moneyflow_daily.py`；循环每次先guard，单次读取`remaining=60-(clock()-first_end)`，≤0退出，否则sleep(min(1,remaining)) | 两处旧实现均被自然走时/提前唤醒反例抓住；修后间隔≥60，sleep>0，取消/预算仍拒绝 |
| R4 来源请求必须可停止 | 新增`defs/source_readiness/moneyflow_transport.py`与`moneyflow_request_worker.py`，仅上述两个采集器显式调用；`defs/io/moneyflow_daily_update.py`及`moneyflow_mkt_dc_update.py`传下原Raw截止点；共享`resources.py`及`tushare_request_policy.py`不改 | 同安装版SDK的真实本地慢分块、阻塞、取消、崩溃和退出试验；无遗留请求进程；参数/返回及原重试分类一致，预算不重新起算 |
| R2 只恢复指定Raw一次 | `moneyflow_continuation/plan.py`、`recovery.py`、`submission.py`、`state.py`、`execution.py`及`moneyflow_continuation_cli.py`统一接受新说明、识别父子、选择动作、计账、接回 | 原生ALL_STEPS完整job父子、独立控制记录/预算、新目录/两轮、新Raw→普通Silver；所有未授权反例拒绝 |
| R3 失败不能抹掉完成数 | `execution.Progress/apply/inspect`及CLI退出码转换；`state`逐项采集时保留可读事实和错误，写入判断继续严格 | 字面“一项完成、一项失败”应为1/2及原因，未读事实不得算待做；失败退出3，POST=0；心跳不伪造业务进度 |
| R5 只用当前代码与加载依据 | 现有`state.verification/guard`、`plan.make_plan/validate_plan`及原报告生成流程 | 改动依赖全部纳入当前证明；隔离Definitions通过；正式加载与14资产、21停止状态绑定；跨日不扩范围/不清预算 |
| R6 真实交付与两次失败一起验收 | 新增`moneyflow_continuation/acceptance.py`只读汇总，由原CLI增加`audit`子命令；复用`state`身份、文件SQL和父子识别，不复制正式提交器 | 49项98成功＋2失败、98实检和2计划未评估分开；47项重放零新增，错误父/额外任务仍拒绝 |

新增模块只承载上述稳定职责，不另造正式执行脚本。现有`defs/assets/moneyflow.py`与check/job/catalog/sensor合同保持不变；两个update只增加原Raw截止点向下传递，writer通过已有collection_options转交，候选验证、唯一writer锁、逐文件checkpoint及原子提升不变，不搬到请求子进程。源请求合同没有修改，本步不为了修复再次访问Tushare进行资料探测。

测试消费者必须同步迁移：现有七个`tests/test_moneyflow_moneyflow*.py`、`test_moneyflow_row_count.py`及相关定义/sensor用例，`test_moneyflow_continuation_{plan,state,submission,execution,recovery,cli,integration}.py`，已有只读验收报告生成逻辑。运行前用当前`rg --files`确认路径，不按历史测试清单猜。新增传输/Raw恢复/验收测试按职责命名；原受保护启动器不修改、不绕过，不能恢复已清退的文件白名单。

2026-10-17开发授权及低成本隔离约束：管理员已要求提交方案后按本节修复和隔离演练，正式加载/恢复仍不在本轮范围。旧采集/文件/job测试继续使用原假源；在`tests/conftest.py`登记一个非自动fixture，只由明确标记的资金流测试使用，显式替代请求传输层，避免旧假源用例每页启动进程。真实传输测试不使用该fixture，单独以本地SDK/HTTP验证；整段控制演练先用极小字面状态覆盖49项和两个父失败，新增4日再用小型真实Parquet/job链核对，不能为凑数量重复生成45项大文件。只对受影响回归做一次完整运行，失败修复后只重跑受影响项；最后统一静态/加载验收，不重复全仓测试。

#### 70.25.3 可停止请求的技术选择和边界

**选择及理由。** 每次真实HTTP尝试启动一个资金流专用请求子进程，串行执行、结束后回收，最多同时1个；不建跨日期常驻服务或进程池。父进程仍执行现有采集器、60秒等待、分页及request session，子进程只用已解析token重建现行`TushareResource`并调用其`call(api_name,params,fields)`。每页数据返回后，仍由原writer校验、写候选和核对两轮；子进程无正式路径或instance输入，不负责业务发布。保持外层64次尝试/普通错误至多3次重试和原退避，不在子进程再加重试。

不选线程Future，因为超时返回不能结束仍在请求的线程；不选在Dagster处理进程设置SIGALRM，因为它占用进程级信号、只在主线程执行Python处理器且长C调用可能延迟处理。独立子进程允许操作系统直接结束网络/DNS/解码，不用等SDK自己返回。Python[信号文档](https://docs.python.org/3.13/library/signal.html#execution-of-python-signal-handlers)、[子进程文档](https://docs.python.org/3.13/library/subprocess.html#subprocess.Popen.communicate)与[Requests超时文档](https://requests.readthedocs.io/en/latest/user/quickstart/#timeouts)是机制依据；当前安装版源码已确认普通timeout只是连接/读空闲上限。设计只支持当前macOS和经测试的POSIX环境；能力缺失在首次HTTP之前明确拒绝，不静默退回无截止时间的旧调用。

**计时。** 全部采用单调时钟。两个update在现有`started=perf_counter()`处派生`raw_deadline=started+300`，作为内部collection_options经原writer传给采集器，不能由CLI/resource/env配置覆盖。采集器独立调用时以自身开始时间+300为上限；进入正式update时取传入截止点与自身上限的较早者。原Raw预算不重置，传输每次从该固定截止点取剩余值。发起前仍预留原30秒：剩余≤30秒直接`request_budget_exceeded`，不创建新请求。单次30秒从创建子进程之前计起，包含启动、SDK调用、IPC接收及回收；最后2秒留给结束进程。SDK本身仍按现行空闲timeout工作，但子进程的工作截止点是`min(单次开始+28秒, Raw截止-2秒)`，不存在网络持续滴流就延长的路径。完整响应也必须在该点之前收齐、合法且子进程正常退出，否则不能返回成功页。

到工作截止点：发TERM，最多等1秒；仍未退出则KILL，最多再等1秒，确认回收后抛非重试的`MoneyflowContractError("source_total_deadline")`，这一Raw停止。不能把本地强制截止包装成可重试socket错误。取消优先级高于超时：父进程每≤0.1秒检查现有`check_cancel`，原样传播取消，在finally关闭通信端并结束/回收自有子进程；不改Dagster信号处理。结束失败则`source_worker_cleanup_failed`并停止整个接续，不释放后启动新请求。成功页、普通源错误、取消及异常都必须走同一finally。

这里保证的是进行中的网络请求不会因SDK空闲超时语义而无限占用处理进程，并在预算内开始并完成正常OS下的终止流程；**不声称操作系统进程创建、磁盘fsync、不可中断内核I/O或整台机器停顿能被Python精确限在300秒内**。原Raw的SQL/文件边界检查仍有效；若终止确认超过预算，报告实际超时并停止，不能报成功、调大预算或领新任务。20分钟控制器观察上限只限制观察，不是取消后台任务的依据。

**通信与保密。** 使用标准库`subprocess.Popen`和非阻塞管道/`selectors`，固定当前项目解释器、`shell=False`、`-B`，仅运行内部worker模块。请求正文经stdin传入，≤64KiB，只含已解析的token、API名、白名单业务参数、显式fields及截止点；未解析EnvVar或空token在创建请求前拒绝，token不得进argv、日志、报告或临时文件。只有非敏感的单调时钟工作截止点通过内部argv传入，使子进程启动后即可设OS计时器，随后与输入正文核对相同值；不是新增运营参数。子进程环境移除正式DG/Prod数据库凭据和TUSHARE_TOKEN，只保留解释器所需环境及当前请求实际使用的代理/证书环境，不新造网络配置。白名单API只含本七表，日期/分页/fields仍取现行合同，禁止任意URL/任意callable入口。新模块被Definitions发现导入时仅定义函数/类，不启动进程、设信号、读取token或访问网络；worker执行仅限内部main入口。

stdout只有一次长度受限的结果帧：8字节无符号大端body长度、有界JSON body、8字节无符号大端子进程峰值RSS（bytes），合计≤32MiB。子进程发送完body后用RUSAGE_SELF读取自身峰值再发送尾部，父端须收齐并确认正常退出；缺尾部不能接受。父进程按≤64KiB分块非阻塞接收，每块之间检查截止、取消及资源，不得在poll后直接调用可能无限阻塞的整帧recv。stderr不直接传播SDK栈或请求正文。结果为现行columns/rows/metadata的有界JSON；Decimal沿用现有writer的十进制字符串序列化，非有限数字和错误类型仍交原合同拒绝，不能转成NULL/0；不得通过传输补缺列或重排字段。超长/截断/多帧/非法结构直接拒绝，不把其视为空页。单次返回后才发下一页，无预取，无累计全日期数据。

子进程在导入SDK前用系统默认终止动作的`SIGALRM/setitimer`设定自己的工作截止时间；不是在父进程装Python信号处理器。stdin读完一条输入后保持连接，由一个仅监测父端EOF的守护线程在父进程消失时退出该请求进程；即使该线程受阻，子进程自己的系统计时器仍限定其生命周期。正常父进程始终负责wait回收；子进程不得派生下级进程。父进程被强杀后的实际退出时延列入隔离验收，不宣称父进程被强杀时还能同步写完整来源收据。

**错误合同。** 子进程将普通SDK异常先用当前`classify_tushare_error`归类，只传category/retryable及脱敏错误类型，不传token或完整原异常。父进程按固定类别重建可被现行分类器识别的异常：合同错误→ValueError，非重试错误→PermissionError，权限/参数→状态403的HTTPError，限流→429，暂时错误→503，非标准响应→TushareResponseError；逐类断言父端分类与原category/retryable完全一致。未知类别、矛盾retryable或worker非正常退出均非重试拒绝，不猜源错误。纯socket超时/断网仍按原策略处理，强制总截止和取消不能重试。共享分类器不加资金流特例。

**资源及测试接缝。** 进程成本计入原预算：父进程和当前自有请求子进程RSS合计≤768MiB，退出后另记子进程峰值；不能各给768MiB。利用当前POSIX的`/bin/ps`只读取这两个确切PID的RSS（无全系统枚举、无终止无关PID），该本地调用超时复用0.1秒poll限值，首次及至多每1秒采样，前后均检查取消/截止。仍活着却读不到有效值即拒绝；若已确认正常退出且完整结果在手，按尾部峰值核验，不把正常PID消失误报成内存读取错误。回收后以现有resource.getrusage的父峰值加该child自报峰值作保守核验（macOS/Linux单位按现有helper一致换算），超过总预算拒绝该页；不是把各页子进程峰值相加。异常退出、没有峰值尾部或尾部值不合法均不得接受该页，不得把取不到的RSS按0计。通信超限同样结束自有请求、停止本Raw。采样不是内核级内存预留，短时分配峰值仍需上述退出核验和独立隔离实测；不安装psutil或改全机限制。资源证据写本轮开发/运行日志，原收据peak_rss_bytes含义不改、不伪填为进程合计。请求不落临时页文件，原staging页、候选和收据仍由writer统一管理。

单元测试可显式注入请求函数，必须注明绕过了传输边界；生产默认只能走上述worker，不得按“对象不是TushareResource”自动转同步调用。传输集成测试用无凭据、仅监听127.0.0.1的真实慢响应服务和安装版SDK；仅测试夹具可替换worker内部SDK地址，生产入口不接收URL。七表隔离job用明确的假源覆盖文件链，再以独立传输集成连接这两个边界；不得声称mock job已经证明真实网络截止。现有源码/测试和原受保护启动规则若不能支持该边界，先报告并修订设计，不绕过启动器。

#### 70.25.4 配置审计与性能预算

所有值集中在现有`defs/run_contracts/moneyflow.py`（采集）与`moneyflow_continuation/contract.py`（控制），不在脚本/页面复制；不新增env、配置表、resource参数或UI开关。新增的是资金流内部固定限值，进入源码依赖摘要，随下次代码加载生效。来源token仍是现行TushareResource已解析配置；不持久化到控制记录。

| 配置名/来源 | 值及作用 | 消费者、生效及测试 |
| --- | --- | --- |
| 现有MONEYFLOW_REQUEST_TIMEOUT_SECONDS / MAX_ELAPSED_SECONDS | 30/300秒，值保持；从“请求前预留”落实为传输也执行该上限 | 两个采集器、writer/update、专用传输；截止点/启动成本/取消/重试累计测试 |
| 新MONEYFLOW_WORKER_CLEANUP_SECONDS | 2秒，包含在原30/300内；TERM和KILL各最多1秒 | 仅专用传输和worker；到点回收、失联、无法回收测试；不计成可额外放宽的时长 |
| 新MONEYFLOW_WORKER_POLL_SECONDS / RSS_SAMPLE_SECONDS | 0.1/1秒；分别为取消/截止检查和确切PID内存读取间隔 | 专用传输；无忙轮询、取消延迟、PID退出竞态、RSS读取失败测试 |
| 新MONEYFLOW_WORKER_INPUT_MAX_BYTES / RESULT_MAX_BYTES | 64KiB/32MiB；单页IPC上限，最多持有当前页；不累计两轮 | 专用传输和worker；边界长度/截断/非法帧/内存测试；超限拒绝不截短 |
| 现有来源策略 | 页2000、每轮20000、每Raw64尝试、间隔60秒、原重试/限流/退避 | 两个采集器及原session；新增worker不自行重试，调用参数与普通错误分类对照 |
| 现有SQL/空间/RSS | 512MB/1线程/no-spill；进程合计768MiB；总32GiB、余量64GiB | 原SQL/writer/guard及传输；失败父候选与新目录均计入，不加备份/快照 |
| 现有控制上限 | 清单/审计400读/300秒；动作40读；观察120读/1200秒、10秒间隔；每unit最多5次转换；Raw累计4小时 | 原meter/Journal/guard；失败父保守300秒，新恢复单独计数并总计；续跑不清零 |
| 新collection_recovery，清单JSON | 默认None、最多1个明确说明；不是环境开关，不自动开启 | plan/CLI/recovery/Journal/state/execution/acceptance；新清单产生时生效，逐项身份验证，见下一节 |

剩余四日最多新增3次日期登记、8个成功job、8份正式文件；正常预计每Raw两轮各3页，即共24次来源请求，单Raw仍≤64、四日新增总≤256。每尝试最多1个串行子进程，正常24次启动、硬上限256次，不在等60秒期间保留请求子进程。启动/IPC/退出单页额外成本验收目标≤2秒；正常样本每Raw预期60秒等待＋6页网络/进程/校验成本，目标≤120秒、硬拒绝仍300秒。目标值是待测预算，不是实测结论；不达目标先分析，不得调大硬上限。新增消息、结果和两进程峰值均纳入768MiB实测。

最终49项限定这7个交易日做文件/事件复验；不读7804日历史明细，不读取Prod。现有45项验收作为前后对照；最终严格文件SQL复验沿现有`NativeBackend.audit`，不以旧报告直接替代当前文件事实。预计查询在原311次45项验收基础上增加4日及父失败核对，仍必须≤400/300秒，实测超限不能拆命令清零规避。根规则的全数据集读取审批继续适用；本设计没有批准全历史扫描，若实施出现该需求，先说明必要性/范围/成本并取得批准。

#### 70.25.5 指定Raw恢复说明、父子身份和计账

新清单仍用format=1，在现有可选说明中增加`collection_recovery`；缺省规范化为None。历史不可变清单和原Journal不重写；新清单和CLI消费者同步校验此唯一语义，不另开第二种正式执行模式。原`launch_recovery`逐字继承，不替换已验收Silver说明。Raw说明固定字段如下（摘要须取现有证据计算，不手工捏造）：

```json
{
  "dataset": "moneyflow",
  "trade_date": "2026-10-13",
  "layer": "raw",
  "failed_run_id": "ca3d12ad-717e-4291-a87f-6c2a3d37204a",
  "first_round_sha256": "63739fcb41a8fc65f198b4933199c0352435730b78bd2b6be670cfa1a24a83b4",
  "evidence": {"path": "原失败证据的仓库绝对路径", "sha256": "生成清单时计算的64位摘要"}
}
```

上面的evidence占位是结构说明，不是可执行输入。实际引用原`moneyflow-oct13-failure.json`，路径必须通过原safe_path/报告目录约束、≤64KiB，读取前校验SHA；仅取脱敏必要字段比对，不另造无来源证据。必须只含这些字段、UUID/SHA格式正确、unit属于原root；首次增加必须来自原47项完整父清单，之后父清单已有说明时只允许原样继承。父清单过期仅可用于证明旧范围/身份，不可apply；新执行子清单须当日有效。

原根SHA/范围以原47项清单为准：root_scope_digest=`79c34e4ed75be094554311d6b46d29f5be11ae2d1310303a85f5f32dc39628d0`。先从完整47项parent建立包含两份恢复说明的新完整47项清单，再派生13日、14～16和剩4日清单；不能从4日parent反向扩回47日。控制根仍为原`.../moneyflow/continuation/<root_scope_digest>`。所有旧请求/意图/响应/观察预算、父失败及首轮文件只读保留。

仅对此Raw，recovery确认：父任务为原Raw Journal拥有、原响应绑定的完整任务，FAILURE且无父链；≤60条完整事件（读61条以探测截断），确有RUN/STEP开始、唯一STEP_FAILURE对应负数sleep的ValueError及准确模块/语句、worker结束；无STEP_SUCCESS、物化或实际check评估。首轮5574行20列、3页及摘要与原证据一致，receipt仅collecting，第二轮/verification/promotion/正式Raw/Silver均不存在。错误类型或文件/事件现场不匹配立即拒绝。首次重执行前检查父worker已结束；只管理本次拥有的worker，不使用无关PID存在性判定已验收交付失效。

Journal新增固定动作`raw_reexecution`，与原`raw`、`silver`和`silver_reexecution`分开；动作到物理层显式映射，不能靠“不是raw就当silver”。复用现有`launchRunReexecution(parentRunId, ALL_STEPS, useParentRunTags:true)`，提交前后仍独立查原生唯一性。新run必须同job/日期/空配置/完整asset+blocking check，parent/root指原Raw，继承原Raw run key（包含原尝试日期，跨午夜不得按新日期重造key）。只允许一个这样的child；普通同层最多1run，只有这两个指定恢复层可见1父＋1子；第三个、无说明的重复run、错父、错key或部分步骤全部拒绝。

生产者路径校准：`moneyflow_daily_raw_writer.consume_page`实际写`round-1/scope-1/page-{offset}.json`，本次moneyflow只有scope-1；旧失败报告的file字段只保存页文件名，不含scope目录。恢复必须按这一真实层次核对唯一scope-1及0/2000/4000三页，不能按文件名反推它们直接位于round-1。以真实writer先写完首轮再中断的隔离样本验证该边界。

disk_budget按run去重统计原失败目录与新目录，按物理target去重统计文件；`raw_reexecution`必须走Raw来源收据/目标而非Silver。仅已验证的本次失败父collecting收据允许保守占用300秒；其他无elapsed_ms收据仍`raw_activity_proof`。新Raw用自己的最终elapsed_ms，并保留原4小时累计上限；控制转换仍最多5次/unit，本次13日为Raw重执行＋Silver两次，不因新增动作扩大上限。原47项94成功任务＋2失败最多96尝试；整个49项最多100，新增恢复再次失败即停，不能递归加次数。

开发前成本细化：原失败5574行候选的独立SQL核对在每个控制命令首次识别时完成一次；同一backend实例后续提交前/后的重复识别，必须仍重读父事件并重核证据、候选、三页及收据摘要，只有这些输入和unit均完全相同时才复用本命令已通过的SQL结论。缓存最多一个明确父候选，不跨进程、不写控制记录；任何摘要/范围变化即重新校验或拒绝。这样避免把同一旧候选重复SQL扫描挤入40读动作额度，正式新Raw/正常提交的前后独立查询、来源两轮和文件验收均不省略，预算不增加。

成功45项最终收据证明200次来源请求，旧失败只能证明3～64次，因此当前203～264；后续成功4日若各6次，则完整成功收据共224，整体227～288，实际须用新收据重算，不能预填。保留未知区间，不根据新run成功去补造旧父请求数。worker异常导致新收据不完整时同样报告未知，不伪报0；该新失败不在本次可恢复授权内。

#### 70.25.6 状态转换、进度与续跑

1. **只读识别现场。** unit先取完整可读事实，再计算完成数；一般FAILURE仍阻止写入。指定父失败保留在`preserved_failures`，不混入当前有效child；未知失败保持blocked。`next_action`不在读取成功事实之前抛出并清空整个结果。
2. **Raw重执行。** 新动作有独立request/send_intent/response和持久预算。无child且无发送意图才能提交一次；有意图却响应不明，先查同父唯一child，有则接回，没有则明确uncertain并停止，不能盲目重发。

   响应确已丢失时，原HTTP response文件继续缺省，不能伪造响应补齐记录。最终验收以原request/send_intent绑定、唯一原生读回、正确父子/完整job及准确交付共同证明该动作，并单列“HTTP响应丢失、原生读回确认”；不能让执行器已经支持的接回在验收时报成缺response。若response存在仍逐字绑定run；没有意图、错原生身份或没有唯一child继续拒绝。
3. **接回观察。** 已有自有child只观察同run、原started_at/读取次数保持。控制器退出不取消后台任务；额度用尽/20分钟到点停止新增操作，不按新清单日期重置额度，也不自动取消任务。原生取消沿现有Dagster机制，资产check_cancel负责清理请求worker。
4. **Raw交付。** child SUCCESS仍须物化/准确绿检/新Raw来源收据/文件摘要一致才算Raw ready；之后动作必须是普通`silver`，以新Raw摘要生成原标准请求，不能套Silver恢复的完成分支。child再失败、文件已发布却无完整原生交付、质量不通过等均停止，不再造第二个child。
5. **完成及后三日。** 普通Silver成功且文件/check绑定新Raw才完成13日，独立读回后按14→15→16逐日执行。每日前五来源日基线当时再核对，保留20%下降拒绝；不跳过13日或用未验收候选构造基线。
6. **已完成恢复的验收。** 旧Silver与新Raw各自的原父退出事件、固定证据和父子关系保持验证；一旦已有准确child SUCCESS交付，不再用历史数字PID是否被别的程序复用否决它。首次提交child前仍要求原worker结束；未知/实际活动同job保持拒绝，不因PID误报问题而删除并发保护。

Progress保留现有字段，增加`remaining/blocked/unknown/preserved_failures`等可核验汇总及当前dataset/date；完成数只来自两层ready事实，与是否准备提交分开计算。`inspect`逐项返回完整成功/失败/待做/未读事实与原因，发现业务阻塞退出3，输入错误2，停止130、观察超限4沿用原值；原先“未完成但正常待做”的inspect仍退出0。读取本身出错时将该unit标unknown，不能假称无任务或未开始；全局证明无效仍禁止执行。不得catch所有错误后继续写入。进度至少每10秒可见，心跳只更新reported_at；last_actual_progress_at只随真实任务/日期/阶段推进变化。

#### 70.25.7 受维护的只读验收和精确执行顺序

R6只扩充原工具，不再依赖`/private/tmp`中只认识旧Silver失败的脚本。拟新增的只读命令为：

```text
工作目录 /Users/congming/github/goldenshare/lake_console/orchestrator
解释器 .venv/bin/python3 -B -u
模块 -m orchestrator.moneyflow_continuation_cli
audit --plan <当前有效完整47项清单> --expect-plan-sha256 <实际SHA> --output <新报告绝对路径>
```

此行是设计时的CLI合同；当前已在§70.26实现并隔离验证audit，但**占位命令仍不可执行，不能当成已批准的正式命令**。audit从明确47项及已验收大盘两日组成49项，逐项`unit_identity`去重校验；只按既定7日期查询，不扩大root、不写Journal/动态分区/事件/业务文件、不POST mutation，仅创建新本地报告。报告输出不得覆盖旧证据。复用`NativeBackend`的批量readiness、准确check与文件SQL、统一父子识别；保留独立的字面目标计数与SQL聚合交叉检查，不能只把`next_action==complete`当成物理验收。snapshot原重复查询优化保持，正式提交的前后独立核对不省略。

最终报告必须包括：每unit两层文件路径/hash/行数/主键/日期/全字段转换/来源和发布依据，成功run/原父/child与实际check引用，按身份去重的全49和原47计数、2条计划未评估检查、来源请求精确部分和未知区间、21停止状态、当前版本/源码/加载依据、读取/耗时/RSS及正式副作用计数。49项目标98成功＋2失败=100run；98文件/物化/实际通过检查，2计划未评估单列。90份已验收文件和原收据须与45项基线摘要相同。失败或未执行报告完整现状，不得把目标数写进实际结果。

开发及隔离验收通过后，顺序固定：

| 顺序 | 动作与准入 | 输出/停止条件 |
| --- | --- | --- |
| 1 | 核对本步代码/文档/测试，取得设计确认后开发，整段隔离演练及全部门禁 | 记录实际通过及未覆盖边界；未通过不加载、不正式恢复 |
| 2 | 核对当前源码/配置/正式加载、资金流及共享code location的活动/排队任务；确需更新修正模块且获授权、确认不会干扰正在使用该location的任务后才加载一次 | 原schema验证的reloadRepositoryLocation请求和完整工作目录/home/范围填回执行清单；有冲突等待/报告，不取消别人的任务、不重启服务、不启用sensor |
| 3 | 隔离Definitions/114依赖基线（以当时实际新增依赖数为准）/14资产/21停止状态刷新，从完整47项parent生成完整及4日子清单 | 新SHA、当日有效期、原root/旧预算和两份恢复说明；不得复用过期SHA或虚构当前serverId |
| 4 | 满足此次Raw恢复批准后，原apply只处理13日，原生Raw child→普通Silver | 新两层准确读回、旧5574行首轮保留、45项未变；失败即停 |
| 5 | 13日验收通过后，按原范围依次apply14～16，每日读回 | 最多3登记/6普通job；不跨缺口 |
| 6 | 当前完整49项audit，然后原47项apply重放并前后比对 | 0新增登记/任务/物化/实际检查/来源请求/正式文件改变，保留两个失败；形成第一步收尾记录 |

步骤2～6届时沿原本轮reports目录保存精确输入JSON、绝对路径、SHA和命令，并填写`DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`、现行GraphQL和正式Lake/staging根；当前没有未来源码摘要或新清单，故不编造值。正式加载和Raw恢复不能用本轮文档指令代替阶段批准；原范围内纯只读证明刷新/控制接回不重复索要已有授权。跨午夜重新生成同root/同unit子清单、保留预算；不得借日期过期重跑已绿Raw或改run key。未来新增真正业务失败应另行审计，不能用本节自动放行。

#### 70.25.8 测试矩阵和证据独立性

| 组 | 最小正向与反向样本 | 通过条件/证据边界 |
| --- | --- | --- |
| 等待 | 两个采集器，时钟每次读取自然前进、guard跨点、提前唤醒、刚好到点、等待中取消/300秒到点 | 旧实现复现负数，修复后无负数、未满不提前、≥60秒；expected由字面时间线计算 |
| 传输合同 | 安装版SDK＋本地假HTTP，独立20列2000行/尾页样本、空但有列、无列、错序/类型、Decimal及NaN；逐类普通源错误 | API/params/fields、列顺序及值不变，错误分类与原独立金样本一致，普通重试次数/退避保持 |
| 请求生命周期 | 每次小块但总时间超限、DNS/响应不返回替身、半帧/超长帧、正常返回却进程未退出、worker崩溃、父进程强杀、SDK期间取消、ps失败/RSS超限 | 在缩小时限的隔离测试中真实结束并回收，无后台请求继续；另外实测一次正式30秒预算的本地慢响应，记录TERM/KILL/退出延迟和总耗时。无正式token/网络；全局300秒用独立单调时钟/累计样本验证 |
| Raw恢复 | 当前脱敏原生事件合同、原失败JSON/摘要，唯一child完整ALL_STEPS；未授权、错父/根/key/日期/证据、非该错误、出现正式文件/实检、第三run、部分步骤 | 先验证真实生产者字段再建夹具；恰好1次重执行，新目录两轮，旧记录逐字保持；新失败不递归 |
| 持久预算/接回 | 原raw预算用尽、collecting旧父300秒、旧＋新目录/target去重、发送后丢响应、无响应无child、控制退出后child运行/成功 | 一次POST；有child接同run，无child不盲发；原计数不清零；Raw恢复成功只进入普通Silver |
| 进度/验收 | 字面1完成1失败、1未知、两组父子及2计划未评估、PID被无关进程复用、错误实际check/文件摘要、49/47统计 | 数量与单位事实一致、错误退出码准确、失败后0POST；计划记录不算实检，错误/额外父子仍拒绝 |
| 整段隔离 | 45项受保护基线→指定Raw父失败→新Raw→普通Silver→后三日→49项audit→47项重放，插入丢响应/退出/超时 | 用临时Dagster/文件、独立源样本和实际SQL/Parquet/check；两处传输和控制的mock边界单列。原45 hash不变，预期98成功＋2失败，重放0新增 |

完整回归涵盖原156项资金流控制/七表job/check/Parquet基线及新增相关测试；上次37项风险针对性通过只作原保护证据，不冒充新功能通过。按当前真实路径选测试，不通过filter/skip/改预期掩盖失败。受影响的catalog/静态/目录/启动器门禁按原启动器运行；项目致命Ruff、本次改动文件默认Ruff、无正式凭据隔离`dg check defs`、文档检查和`git diff --check`均须通过，不装依赖。传输测试涉及监听/子进程时按工具权限执行，不能把沙箱拒绝误报为业务失败。

单元、传输集成、隔离job和正式执行四种证据分开。真实Tushare第二轮及14～16来源状态只有正式阶段才知道，不能通过假源“预先保证”。若实际安装版进程/IPC成本或编码规范使本设计不可实现，先回原方案和本节修订，禁止改走无时限同步请求、改大预算或先修一半正式运行。

#### 70.25.9 设计轮审计与交付状态（历史记录，后续实现见§70.26）

本轮逐项复核了R1～R6的代码位置、消费者、读写边界、状态转换、失败/取消/续跑、配置来源、成本及测试。设计决定已具体化：R4采用可终止的专用请求子进程；R2用一次明确Raw原生父子重执行并迁移所有控制消费者；R3保留完整逐项事实；R5刷新当前依据而非盲目重启；R6进入原工具的受维护只读验收。原§70.23“只改两个采集器”的范围由本节对账表扩展为必要的传输/控制/验收修复；无共享Tushare调用行为变化、无新增自动更新/业务字段/主体依赖。

当次代码与方案审计没有遗留“之后再选择机制”的设计空白；尚待取得的是**设计确认后的实现、真实本地传输性能/资源验证、整段隔离结果和正式阶段批准/执行证据**，这些不是已经通过的结果。若任何门禁失败，准确报告失败项、已完成量及剩余范围，保留记录并停止写入。本轮仅更新原方案与本LLD，未修改修复生产代码或测试、未安装、未加载、未调用源端、未正式恢复；整体第一步仍45/49，不能写成完成。

本轮文档交付校验：六项风险均已映射到实现位置和正反验收，九个设计小节齐全；审计报告记录的10份修复相关源码当前SHA仍一致。`scripts/check_docs_integrity.py`与这两份文档的`git diff --check`通过；另核对本次新增仓库引用和测试路径。文档完整性脚本不扫描lake_console的全部链接，也不证明传输、恢复或正式任务通过，故不将上述检查写成开发验收。

### 70.26 修复实现、隔离验收与剩余正式边界

#### 70.26.1 授权、目标及改动对账

本轮指令为“提交修改，然后按照方案和LLD来推进修复和隔离演练”，并要求尽可能小成本。已先提交`61650e27`（两份设计及四份风险报告），再按§70.25开发。下列是实际实现，不是新执行授权。全部43份本任务Python路径、SHA、原始日志/XML、命令和覆盖边界记录在[验收报告（附件已清理）](dagster-moneyflow-tushare-low-level-design-v1.md#report-attachment-cleanup-20261103)及同目录`repair_isolated/`，新实现尚未提交。

路径以下相对`lake_console/orchestrator/`。CodeGraph使用`codegraph_explore`审计入口/调用/恢复影响面，完成后`codegraph sync/status`确认仓库根索引最新（4210文件）；动态SDK与原生Dagster事件补读现行代码、安装类型和生产者。正式加载、共享服务活动和真实来源行为仍需下阶段核验，未声称CodeGraph代替运行证明。无Foundation/Ops/Biz/QTF、前端或主体依赖矩阵变化。

| 设计硬口径 | 实际代码 | 独立验收 |
| --- | --- | --- |
| R1 保留60秒间隔及取消/总预算，只等待正数 | `src/orchestrator/defs/source_readiness/{moneyflow,moneyflow_daily}.py` | `test_moneyflow_recovery_boundaries.py`四项真实缺陷反例先在旧代码失败，修复后通过；原采集器时钟/取消测试保留 |
| R4 请求真正可结束、30秒含启动/回收、Raw300秒不重算 | 新`moneyflow_transport.py`/`moneyflow_request_worker.py`；两处update沿已有collection_options传原deadline；限值在`defs/run_contracts/moneyflow.py` | 安装版SDK经本地假HTTP、2000行独立样本；慢分块完整30秒、取消/TERM无效/KILL、父退出、错误分类、坏帧/超限及RSS不可读均拒绝或回收 |
| R2 只允许指定失败Raw恢复一次并接普通Silver | `moneyflow_continuation/{plan,recovery,submission,state,execution}.py`、原CLI | `test_moneyflow_collection_recovery.py`15项，真实5574行/20列旧候选合同、scope-1分页、摘要变化拒绝、唯一父子、丢响应接回、错误父/第三run拒绝；旧collecting按300秒计账，不改原收据 |
| R3 失败仍显示已完成数量；未知不能当未做 | `execution.py`、`state.py`及CLI | 字面1完成1失败/未知；逐项事实保留，inspect阻断退出3，不发送新任务；现有控制/CLI回归 |
| R5 当前依赖必须能加载，不能沿用旧证明 | 专用worker显式import进入依赖闭包；原verification/guard保持 | 临时home、无正式凭据Definitions通过；117依赖/744源码稳定，当前逐份SHA仍相符；本轮没有正式加载证明 |
| R6 全49真实交付与保留失败分别计数 | 新`moneyflow_continuation/acceptance.py`，原CLI新增audit；输出位置先验证再读数据 | `test_moneyflow_continuation_acceptance.py`12项＋四日实际job/check读回；错误check所属run/target、额外任务和误计planned均拒绝；响应丢失时凭原intent及唯一原生成功事实接受，不伪造响应 |

配置及读写边界均按§70.25.4：新增内部限值集中为回收2秒、轮询0.1秒、RSS抽样1秒、输入64KiB、输出32MiB，无新env/数据库/页面开关。token只走stdin，不进argv/日志/中间文件；传输worker不写湖/数据库/事件。POSIX/信号计时器、可执行`/bin/ps`、有限deadline及真实字符串token均在启动前验证，不支持则拒绝；当前macOS已测，未声明其他平台通过。共享`defs/resources.py`和`tushare_request_policy.py`与提交基线无差异。通用字段、参数、分页、重试分类、并发、sensor和run key口径不变。

恢复读取的证据仅限仓库reports或`/private/tmp`，必须先验路径再验SHA；旧候选分页按真实生产者`round-1/scope-1/page-{0,2000,4000}.json`验证。单命令内旧候选SQL可复用，但cache绑定unit/父run/证据SHA/候选SHA/receipt SHA；事件与文件摘要继续核对，不跨进程持久复用，正式提交前后独立核对保持。两组恢复说明及旧消耗继续继承，不能跨日重置身份或预算。新恢复再次失败仍停止，没有自动放行其他失败。

#### 70.26.2 最小隔离演练及成本

没有为隔离验收重新生成已完成45项的大文件，也没有发真实Tushare请求。`tests/conftest.py`的非autouse fixture只在明确标记的资金流旧假源测试替代传输；真实传输用例不使用它。

1. 全49项状态/统计和两组父失败用明确替代存储验证45→49、完整47项重放零新增；安装版原生事件和check target类型真实，外层查询存储为替身。因此这部分不是98次真实job，也不是正式49项物理验收。
2. `test_moneyflow_continuation_four_days.py`只为剩四日各造3行，使用临时Dagster SQLite、真实job、Parquet/SQL及阻塞check，实际8次成功任务，保留1次真实失败；假源请求8次、控制提交11次（含3次登记）。模拟提交已落地但HTTP响应丢失，再接回同一原生run，重放0新增。临时文件读回经实际acceptance记录校验。正式GraphQL/来源边界和旧失败父证据在本测试明确替代，旧候选与父证据分别在R2用例验证，不冒充该临时失败等同正式旧父。
3. 单动作最多34读，已计入22次正式守卫读取等价成本（HTTP运行态2、日历2、池4、活动任务14），限额40；全演练meter95读。没有上调400读/300秒总审计、观察120次/20分钟等既有限额。300秒Raw及一分钟等待用独立时钟验证，不为四日演练真实等待四分钟。
4. 请求传输16个不同用例分批全部通过。安装版SDK本机2000行一页实际0.907秒，请求计时833.34毫秒；子进程峰值189513728字节，父子峰值保守合计上界347389952字节（约331.3MiB），限额768MiB。另一次正常返回＋完整30秒慢分块试验通过，用例总耗时30.26秒；这是测试运行时间，不是承诺每次业务请求在该耗时返回。父进程检查总deadline、子进程独立计时器、TERM/KILL及回收保证无后台继续请求；未声称真实源网络永远成功。

证据没有覆盖正式GraphQL/shared PostgreSQL的实际重执行、当前共享池状态、真实来源日期数据或未来修订，也未验证其他平台。正式13日第二轮、14～16行数和外部网络结果仍待实际执行。不能把上述隔离完成转换成49/49正式完成。

#### 70.26.3 实际门禁与执行顺序

受影响33个模块完整跑一次，**1203项通过、0失败/跳过，339.481秒**；命令保存在`repair_isolated/moneyflow-full-repair-command-20261017.json`。随后增加worker能力/token前置拒绝、证据路径前置拒绝两处小边界，仅重跑对应恢复/验收/四日/前置测试，**29项通过，7.261秒**；不将此前完整回归误写为两处追加后的全量重跑，也不重复长测试。传输快速分组12项、最终2000行测量1项、先前正常/慢分块1项及RSS/父退出分组均通过，存在重叠，不相加冒充更多不同用例。

原受保护测试启动器未改动或绕过；静态、catalog与root-guard均记录regression_suite_passed。43个本任务Python文件默认Ruff通过，项目致命错误基线通过。隔离Definitions无正式凭据、exit0，117依赖/744源码加载期间不变，最终文件摘要逐份复核仍一致。文档完整性检查、本任务diff空白检查及17份持久化证据/43份代码测试摘要复核全部通过；这些检查不代替业务验收。原始日志、XML、Definitions和文件SHA已复制进reports，报告不只依赖临时目录。

本轮正式reload、job、源请求、日期登记、Lake写入、sensor变更全部0，也未刷新正式只读状态。20:40的45/49（两层各105996行、90份成功交付、2次失败、21个sensor关闭）只作最近证据，不声称它是本轮现场复验。原45项仍待正式前后摘要比对，49项目标98成功＋2失败/98文件/98物化/98准确通过检查、2planned单列仅是正式验收目标。

后续严格继续§70.25.7步骤2～6：先按7日期有界核对当前环境、加载依据及任务，再在满足阶段授权后加载修正代码和重新生成同root清单；先13日Raw唯一child→普通Silver读回，再14～16；最后全49项audit、原47项零新增重放。旧清单SHA或上次serverId不可直接执行，本节不虚构新的正式命令/证明。源码加载和Raw恢复仍按阶段授权，不能把本轮修复/隔离指令延伸成正式写入；21个自动更新保持关闭，P5不进入。当前剩余的是正式恢复和收尾，不是继续修补隔离验收。

### 70.27 本轮正式审核、代码加载与四日恢复执行记录

#### 70.27.1 执行范围及准入

管理员本轮已批准提交修复并按计划推进正式审核、数据恢复及验收，覆盖§70.25.7步骤2～6。修复提交`db67e7d8`，本轮不再要求重复批准。仍仅moneyflow10-13～16，严格先13日Raw唯一原生child→普通Silver→读回，再14～16。21sensor保持关闭，其他45项、历史7804项及P5不进入写入范围。

当前正式审核见[preflight.json（附件已清理）](dagster-moneyflow-tushare-low-level-design-v1.md#report-attachment-cleanup-20261103)：2026-10-17 22:47，45/49、90文件摘要不变、原两次失败与剩四日动作准确，无活动或排队任务；14资产、21停止、专用并发容量1且空闲、同盘及空间门禁通过。117依赖/744源码与已通过的隔离Definitions逐份一致；审核NativeBackend计数272读，另4条只读池SQL，合276读/5.76秒，0正式变更/0源请求。因本次变更真实采集器、截止点传递及请求worker，必须加载当前代码一次，不能只凭资产名称相同视为代码已更新。

#### 70.27.2 原生代码加载的精确操作

工作目录`/Users/congming/github/goldenshare/lake_console/orchestrator`，解释器`.venv/bin/python3 -B -u`，现有instance home `/Users/congming/.goldenshare/dagster_home`，GraphQL `http://127.0.0.1:3000/graphql`。薄操作记录脚本为`/private/tmp/moneyflow-formal-recovery-20261017/reload.py`，仅执行原方案已有`reloadRepositoryLocation(repositoryLocationName:orchestrator)`；精确body已保存`formal_recovery/reload-request.json`，按安装版schema验证后发送，不启停服务、不改配置/池、不启用sensor、不启动job、不写Lake。

发送前重新核对源码/config/calendar及无活动/排队共用任务，持久化原请求和发送意图；最多发送一次。响应不明保留原意图，仅只读核对加载事实，禁止盲发第二次。读回14资产合同、版本、serverId、21STOPPED和源码摘要；源码漂移或加载错误即停止，不进入数据恢复。加载及此后正式job所运行的源码均绑定当前依赖摘要，而不是只绑定提交号（工作区另有未提交的catalog文档说明，其当前字节已在隔离证据中）。旧失败/候选/控制日志保持。

#### 70.27.3 清单刷新与数据执行约束

加载读回通过后保存新verification（当前runtime、源码依赖、隔离Definitions、正式日历/config摘要）；从完整47项父清单`final/00-all-current-plan.json`生成同root的新完整清单，增加既定10-13 collection_recovery并继承THS10-14 launch_recovery，再生成单日子清单。调用原`orchestrator.moneyflow_continuation_cli plan/apply/inspect/audit`，不新增正式数据驱动器。精确命令、SHA、home、Lake/staging根和输入路径在`formal_recovery/execution_manifest.json`中逐份生成并在首次apply前核对。本节不预填尚未生成的SHA。

请求量正常预期四日24次、硬上限各64/合256，原30秒请求、300秒Raw、两轮≥60秒、前五日下降20%拒绝、768MiB、动作40读及累计预算均保持。13日只恢复一次，任何新失败停止，不递归。逐日inspect与物理文件/准确check/来源收据确认后才处理次日。终验仅7日期全49，保留两失败/两planned，98成功文件/任务/物化/实检目标；原90文件及收据hash保持，47项重放零新增。跨午夜按§70.25.7原范围更新有效期，不重置root/run key/控制消耗。最终实际数量、行数、请求区间、命令及未覆盖边界回填本节；尚未发生的加载和恢复不算完成。

#### 70.27.4 加载读回与首次apply前的精确清单

原生加载已成功且仅一次，serverId由`1dee22e1-cff8-4af2-8195-f70354f9c35a`变为`622f590d-45b0-47b3-99dd-fc54145f0c32`；14资产及21STOPPED读回通过。新verification SHA256=`4beeea0907a53d55f99d61403520bfeb6a97bd5db3bcf808b73addc94f662ce5`，依赖/库存与加载前一致，未提交任何数据任务。

[精确执行清单（附件已清理）](dagster-moneyflow-tushare-low-level-design-v1.md#report-attachment-cleanup-20261103)已生成并逐份只读核对，包含完整argv、绝对路径及SHA。完整47项SHA=`b036e672b870ad7e9a4368befb85c9e889456d1b4d1290e0d6f212e7de89bf42`，root仍`79c34e4ed75be094554311d6b46d29f5be11ae2d1310303a85f5f32dc39628d0`，有效期至2026-10-18 00:00上海时间。

| 执行顺序 | 单日清单（均在formal_recovery/） | SHA256 |
| --- | --- | --- |
| 1 | 01-moneyflow-2026-10-13-plan.json | 5f709a1311031f893ba1c033b2916aa62fdab6ebd3982755931b817f906ff646 |
| 2 | 02-moneyflow-2026-10-14-plan.json | 2117e4b42bbdfd239ba052db75ec10e868e29c5d1d706a8e7a384192d535477e |
| 3 | 03-moneyflow-2026-10-15-plan.json | 337e0ac92275437a5d40b66a1162a098005c84cdc12549753b722fa8ad55fe60 |
| 4 | 04-moneyflow-2026-10-16-plan.json | 2a8d41856a1cb0f36a866b9947c362ab1d516ce217d2a16144be68a342f76e97 |

每一步只调用清单对应的原CLI apply命令；日志写新文件，完成后原CLI inspect及独立按真实SQL/物化/check/收据读回，确认前45项保持再进入下一日。最终audit和47项重放使用同一完整清单及原控制目录，命令亦在执行清单中，不能另造root。正式读写边界及停止条件沿§70.27.1～3；没有逐日完成证据前不执行下一日。

#### 70.27.5 逐日正式恢复与独立读回

10-13已通过原apply及inspect，再独立SQL/Parquet/物化/check/收据读回通过：两层各5574行，6次源请求、0重试，Raw来源阶段72478.50毫秒。Raw child=`863def44-10b5-412a-99a7-dbc407967806`，父仍`ca3d12ad-717e-4291-a87f-6c2a3d37204a`；普通Silver=`daa1a755-e96d-4192-ab47-060cc318dac0`。原90文件/45收据摘要保持，旧5574行候选仍在，21sensor停止。独立审核38读，通过后进入14日；本时点46/49，后三日未提前记完成。证据见formal_recovery/01-moneyflow-2026-10-13-acceptance.json。

10-14按下一单日清单完成并独立读回：两层各5574行，6次请求/0重试，Raw来源70798.63毫秒；Raw=`1ff1d4e1-e4d5-4e15-b829-22fd823d4f31`，Silver=`081a560f-a15b-46e9-8706-810cc68d7645`。原90文件/45收据、旧失败候选和21STOPPED保持，36读。证据formal_recovery/02-moneyflow-2026-10-14-acceptance.json；通过后进入15日，本时点47/49。

10-15按下一单日清单完成并独立读回：两层各5576行，6请求/0重试，Raw来源72352.35毫秒；Raw=`26bdcd5c-a53d-466a-bb03-80689a0e8f43`，Silver=`2d24458e-a2ff-42c4-8d55-0ea319e1a9d9`。原90文件/45收据、旧失败候选和21STOPPED保持，36读。证据formal_recovery/03-moneyflow-2026-10-15-acceptance.json；通过后进入16日，本时点48/49。

10-16按最后单日清单完成并独立读回：两层各5577行，6请求/0重试，Raw来源73280.90毫秒；Raw=`bf937cb4-155d-4294-a45f-79b884a05d72`，Silver=`f8f5497d-6eb2-4878-a18e-4b0b2debfea2`。原90文件/45收据、旧失败候选和21STOPPED保持，36读。证据formal_recovery/04-moneyflow-2026-10-16-acceptance.json。本时点逐日完成49/49，统一audit和47项重放尚须验收，不据逐日成功提前关闭步骤。

#### 70.27.6 全49项正式audit通过，进入原47项零新增重放

原受维护CLI audit已通过：49/49、98成功任务/98文件/98物化/98准确通过检查，两次原失败及两条未评估planned保留，共100原生任务；两层各128297行，共19828828字节。成功收据224请求、0已知重试；旧失败仍保留3～64未知区间，整体227～288，不伪造精确总数。90份旧文件、45份收据摘要均保持。审核339读、5.293秒、峰值342851584字节，未越400读/300秒/768MiB门禁。证据formal_recovery/49-final-acceptance.json。

现在按已记录execution_manifest的replay_command，对相同完整47项清单执行原apply。先对原root下精确动作文件及budgets保存摘要（不扫其他控制根或全部历史）；执行后重新运行同范围49项只读audit并比较49份交付记录、98文件/收据、实际任务/物化/check总数和runtime。两次audit输出分别49-final-acceptance.json及49-replay-acceptance.json；薄只读控制摘要工具为/private/tmp/moneyflow-formal-recovery-20261017/control_fingerprint.py，before/after命令已记入执行清单。本动作只验证幂等性，不允许借重放新增任何日期登记、任务或来源请求；差异即不通过，保留证据并停下，不靠修改预期消除差异。

#### 70.27.7 正式恢复和零新增重放全部通过

重放后同范围audit通过：49/49、98成功任务/文件/物化/实际通过检查、2失败/2planned，共100原生任务，两层各128297行。原47范围94成功＋2失败=96；未把planned计为实检。重放前后49交付记录（含全部98文件及来源收据摘要）、totals和runtime完全相同；精确控制根下573个动作/预算文件逐份SHA一致。新增登记/任务/物化/实检/来源请求/正式文件改变均0，见formal_recovery/47-replay-control-after.json及49-replay-acceptance.json。apply日志的registered47/submitted94表示现有已完成事实，不是这次新增数量。

本轮四日共24次真实Tushare请求、0重试；8个新完整成功job、8份文件/物化/准确检查、3日期登记，两层各新增22301行，未拒绝行。Raw来源时长约70.8～73.3秒，含两轮至少60秒间隔，未改变300秒/64请求/768MiB及下降20%门禁。原失败父run、5574行首轮、3页、旧收据及旧执行消耗都保留；两次原失败仍在，不通过删除事件或无界重试处理。

两轮全49只读审核分别339读/5.293秒/342851584字节RSS和339读/5.474秒/329728000字节RSS；在400读/300秒/768MiB内。逐日独立读回分别38/36/36/36读；原45项文件与收据保持。真实源6请求/日证明源端完整分页→两轮5574/5574/5576/5577行→两层同数→真实阻塞check通过；该结论只覆盖此次日期及观察窗口，不替代未来日更和来源最终性。成功收据总请求224，旧失败只能确认3～64，整体仍227～288，旧失败重试总数未知。

本轮操作为1次代码location加载（无服务重启）、1次指定Raw原生重执行、3次普通Raw及4次普通Silver；最终加载serverId仍622f590d-45b0-47b3-99dd-fc54145f0c32，14资产合同和21默认/实际STOPPED保持。无sensor启用、无其他数据集写入、无7804历史日期重扫、无schema/源参数/共享策略/配置或主体依赖矩阵改动。临时操作脚本只按原CLI及原生reload执行，原文及SHA已存formal_recovery/operation_sources/供复核，不作为新正式采集主链。完整执行清单、输入和新文件SHA、每日证据、全量前后验收及零新增结果索引见[closeout.json](../../reports/moneyflow_p4_continuation_recovery_20261017/formal_recovery/closeout.json)。

§70.25.7步骤2～6均有实际证据，故数据接续第一步关闭；之前§70.26的“正式恢复待后续”保留为当时交付状态，由本节实际结果接续。原P4自动启用、P5真实日更及历史源缺口不在此次完成范围，21sensor继续停止。新增正式执行记录/本节与方案§75.21尚未提交、未推送，修复代码提交db67e7d8已完成。

### 70.28 既有21个自动更新触发器启用方案与执行门禁

#### 70.28.1 目标、依据与范围

对应方案§75.22，管理员“完成前三步”已授权提交旧记录、启用前审计及逐表正式启用，不重复申请批准。本步不新增生产实现；资金流117依赖、原七个sensor模块、moneyflow_update_selection、原生Dagster1.13.26 GraphQL及已验收49项为依据。CodeGraph explore确认登记/更新共用helper各七个调用方，补读真实resource/health/原生start/stop/tick schema及原生生产者，不凭名称推断只读。修复提交db67e7d8、正式接续记录提交ed79cba5，P4历史与数据接续保持；P5三交易日观察不在本轮完成范围。

硬口径：七个独立数据集，各3个sensor；工作目录/Users/congming/github/goldenshare/lake_console/orchestrator，home=/Users/congming/.goldenshare/dagster_home，GraphQL=http://127.0.0.1:3000/graphql，正式Lake=/Volumes/datasource/data_lake，staging=/Volumes/datasource/data_lake_staging。保持默认STOPPED，通过原生持久状态启动为RUNNING，不修改源码默认值；不配置新全局参数、不改并发池/服务、不重启、不为此reload、不修改其他线程文件。

#### 70.28.2 当前代码和首次启动行为审计

资金流所有117份依赖与70.27证明一致；另5份复权支持模块已变、2新增，均不在资金流闭包，记录实际摘要及加载状态，不发布这些未完成改动。已有资金流代码不变，所以不以无关源码变化为由重复跑1203项大回归或重载共享location。正式审计验证加载serverId/原生14资产合同、21停止、daemon、当前任务、容量1及空闲/互斥、日历/config和依赖，已验收98文件/49来源收据与最新成功run/check绑定；用七日期或≤10日期批次，不扫描7804历史明细。

当前helper先检查22:00，再查每表Raw/Silver活动任务；登记器从10-01后SSE开市日补漏，最多当日+1个漏日；更新器只查最近10个expected开市日，一tick最多1个run，有active不提交。Raw已ready且物化为本观察日时自动记verified_on，今日不再采；其他已ready旧日按既有每日最多一次复核。Silver只在Raw已绿且缺Silver或上游hash变化时请求，身份绑定Raw hash。恢复后的原父失败不直接作为ready依据，首次预演必须验证现在的成功交付与最新任务不会被旧失败误判。

实读日历确定当前窗口；截至23:02原49项Raw的物化时间全部为10-17，若现场仍相同且10-17休市，则首次21个触发器应0新分区、0job/源请求/文件变化。没有证明前不启用，任何预演意外request或阻断均停止复核，不改游标造all_ready。未来窗口每日正常源请求估算32次/七表日期，7日全部复核约224次，10日约320次（不含重试），可能最多70个Raw/70个对应Silver更新，只有实际hash变化才需后者；原每Raw64请求/300秒/两轮≥60秒、20%数量门禁及本族串行保持，tick最小600秒，不承诺墙钟22:00:00完成。未来自动行为已由启用授权承接，不能拿本次首次0请求保证未来也0请求。

#### 70.28.3 配置、读写边界与低成本验证

无新增配置。持久启停来自原生sensor状态表，经startSensor/stopSensor GraphQL写入；消费者为现有daemon及各sensor；即时/下次tick生效，状态/tick/cursor可从Dagster读回。默认源码STOPPED不变，显式RUNNING持久状态在正常重载后仍由原生逻辑处理。600秒、22:00、10日、六次attempt和token均沿现行来源，token不打印/落盘。启用范围严格白名单21名字，其他sensor状态前后保持。

静态审计已发现LakeRootResource.ensure_available_for_run会执行现行可读写健康canary（创建后读回删除），不是纯只读；DuckDBResource默认managed连接也可能创建temp目录。因此启用前的helper决策预演只在明确替代这两项resource副作用后执行：lake根只读检查所需目录/os.access，DuckDB使用既有configured helper的512MB/1线程/existing_no_spill连接；真实PG由daily_basic_event_instance默认只读、禁自动DDL，实际helper/日历/分区/原生事件/check/文件hash判断不替代，返回的cursor只存本地证据，不写正式游标、不执行RunRequest。登记器所需log只用于本地日志。不把这层预演声称为完整原生tick；正式启用后的daemon首次tick才验收真实resource/状态/游标路径。正常sensor固有健康canary在启用授权范围内，不能将其误报为新增业务Parquet写入。

已有sensor隔离回归及上轮1203项证据在生产代码/测试摘要一致时复用；只补当前真实7日期决策、游标复算和schema/操作边界验证。隔离Definitions若当前共享库存有变化，只在无正式凭据的临时home做一次加载确认，禁止隐式依赖同步/安装，不将其当正式reload。审计/预演单命令≤400读取/300秒/RSS768MiB；窗口≤10日期/数据集、cursor≤8KiB、各tick目标<30秒、不得逼近60秒RPC超时；采样记录实际query/hash次数与耗时。若超限/读取失败不放宽预算。

#### 70.28.4 正式启用、失败和续跑

先实读确认预演零动作、已验收文件/收据/当前成功check保持且依赖/加载一致，再按moneyflow_mkt_dc、moneyflow_ind_ths、moneyflow_cnt_ths、moneyflow_ind_dc、moneyflow_dc、moneyflow_ths、moneyflow顺序逐表；每表登记→Silver→Raw。使用当前安装schema验证的startSensor(sensorSelector:{repositoryLocationName:orchestrator,repositoryName:__repository__,sensorName:<固定名>})，21项最多各1次POST。每次新目录保存request、发送意图和response并读回实际RUNNING后再下一项。响应不明先只读查该sensor真实状态/原意图，已RUNNING接回，不盲重发或换身份。既有RUNNING且可证明本步骤已执行的只读接回；不重置cursor、lastTick或attempt。

每表启动后等该表3个sensor产生本次启动后的实际完成tick；应为SUCCESS或正常SKIPPED、无error、runIds空、无新增分区，cursor身份/时间/窗口正确，Raw reason=all_ready、Silver=all_ready。每10秒更新当前表/已启用数/已确认tick数；单表观察≤120秒、≤12轮，每轮对当前表3sensor批读（限1～2条tick），从持久操作记录保留起始时间，控制器退出不取消原生进程。超时停止下一表并报告，不反复重置观察时间。如果daemon评估尚未完成，不能只凭RUNNING宣布正常。未来3天观察另做，不在本轮等待。

任何失败、非预期run、新增坏文件/未绿检查、依赖或加载漂移，停止继续启用；只对本轮明确已启用的资金流sensor按原生stopSensor(id:<本次读回sensorState.id>)关闭并读回STOPPED，保留原请求/响应、游标和数据，不reset、不删除、不取消其他任务。业务任务若已在运行，停止sensor不等于取消任务：保留并只读观察，实际业务失败另行审计，不恢复到旧文件或自动发新attempt。控制器退出后下次从保存的state/tick及发送意图接回，不再start同项。

#### 70.28.5 执行记录与验收

本步证据目录lake_console/reports/moneyflow_p4_sensor_activation_20261017/，操作临时目录/private/tmp/moneyflow-sensor-activation-20261017/。薄操作脚本仅复用原生GraphQL启停和只读核验，不新建正式CLI/采集执行器；每阶段开始前将具体argv、工作目录/home/endpoint、输入SHA和21请求/停止body写execution_manifest.json，原文/SHA最终归档。审核结束才生成精确启用清单，未生成的SHA不预填。

退出条件：21个明确sensor实际RUNNING、各自本轮首次原生完成tick正常（含skip）、当前七日缺口0、98份文件/49来源收据和准确check/run事实保持、首次新任务/来源请求/数据变化0、池/锁/daemon及其他sensor状态无异常。源码默认STOPPED保持，不改变主体边界；关闭P4调度接入，但P5≥3交易日、故障恢复/修订与最终整体交付仍待后续。未满足哪一项就逐项报告，不用空源/伪造cursor或手动job代替自动触发链验收。

#### 70.28.6 当前审计与正式启用前的精确依据

审计已通过，197读/2.931秒/RSS281591808字节。21个实际helper决策及Raw游标再评估均无请求，98个物化/准确检查/原生run绑定和98文件/49收据摘要与23:02验收保持。SSE窗口确认为10-08、09、12～16共7日，10-17休市；所有Raw最新成功物化都为本观察日，首次应0新任务。当前隔离Definitions再次通过，117依赖/746源码稳定；资金流117依赖完全未变。另7份复权支持文件（含2新增）记录为无关变化，未纳入发布，不reload正式location，现有serverId/14资产合同仍与已验收版本相同。

精确21项启动/停止body、真实sensor ID、逐表顺序及命令见[execution_manifest.json](../../reports/moneyflow_p4_sensor_activation_20261017/execution_manifest.json)，SHA256=`e5bdcd3122fa6943baa3af0e9147e3be015def7441d64773e17fff61cfd32c2a`。每个body已用当前schema/变量纯校验，未执行resolver；只读准备2次HTTP。正式命令（上述工作目录/home）为`.venv/bin/python3 -B -u /private/tmp/moneyflow-sensor-activation-20261017/activate.py`，脚本内固定核对该SHA及21白名单，持久意图后单次原生POST。它只操作既有sensor开关、读取tick并记录报告，不能发launchRun/registerPartition/reload。每项身份/载入/源码/calendar/config/旧文件和收据再次核对，表级120秒/12轮观察不重置，失败执行仅针对本轮已启动项的原生stop。正常情况下本轮无job、无新分区、无源请求；首次真实tick的健康canary/游标/状态写入按§70.28.3明确边界验收。

本节仅完成审计和精确执行准备，21项尚未启动，不提前写成P4完成。首次真实tick及启用后的独立读回还必须取得实际证据。

#### 70.28.7 实际启用完成，进入独立读回

23:35:13原生21项启动均成功，按七表顺序每表3个RUNNING后等待3个真实完成tick，再进入下一表；全21首次tick正常且无任务/分区请求。共87次只读边界调用，21次明确原生start POST，无stop/reload/配置变化。每表观察2轮、约10秒，无预算重置或手动评估正式sensor。原始动作请求/发送意图/响应、逐表accepted和actual tick/cursor均已保存，不把只读预演当成实际tick证据。

独立最后读回命令为上述工作目录及home下`.venv/bin/python3 -B -u /private/tmp/moneyflow-sensor-activation-20261017/readback.py`，准确argv及脚本SHA见final-readback-command.json；仅查21状态/实际tick、原7日期的14资产批量readiness、按日期过滤原生任务及文件/收据摘要、池/锁和其他sensor状态。它复用先前全49项的物理SQL验收并用当前摘要/准确检查身份证明未改变，不再次扫全历史或重采数据。任何异常不关闭P4，必须关闭本轮已启用项并报告；通过前不声称独立收尾完成。

#### 70.28.8 独立验收通过，关闭P4

按本节完整顺序完成21次startSensor，7表各3个实际RUNNING且启动后21次真实tick全部SKIPPED/无error，无RunRequest/动态分区请求；每表2轮观察约10秒，实际最长tick0.616645秒。原生请求/发送意图/响应逐项保存，未遇响应不明或新失败，不触发stop；没有reset游标、手动evaluate正式sensor或手动launchRun。源码默认STOPPED与显式持久RUNNING分开报告，不将默认值改成RUNNING。

独立新进程只读验收48读/1.026111秒/RSS198098944字节，通过21状态/准确首次tick及cursor身份、七日期批量readiness、按日期过滤的原生任务集合、98文件/49收据摘要、专属池空闲/锁和其他sensor状态。原49交付、98准确检查/成功任务、两失败=100原生任务全部保持；首次新分区/任务/源请求/物化/check/业务文件改变为0。全部14资产合同、117依赖、正式serverId622f590d-45b0-47b3-99dd-fc54145f0c32及原配置保持，无reload/服务重启/并发更改。完整证据见[final-readback.json](../../reports/moneyflow_p4_sensor_activation_20261017/final-readback.json)与[closeout.json](../../reports/moneyflow_p4_sensor_activation_20261017/closeout.json)。

审核前隔离Definitions117依赖/746库存加载成功，资金流依赖不变；7份无关复权支持文件没有被本轮修改、提交或重载。当前阶段复用已通过的生产代码/测试和1203项回归及既有完整49项SQL验收，只新增真实现场预演/原生tick/摘要和准确身份复核。操作记录脚本5份语法核验、3个非白名单名称反例拒绝、42个原生start/stop body均经安装schema校验；原生启用实际21次，预演0副作用。临时脚本原文归档operation_sources/供追溯，不作为新的正式CLI/采集主链。资源canary正常发生并清理，只声明业务数据无新增，不谎称本轮零正式写入。

§64.5第五项和本节退出条件满足，P4调度接入关闭；P5仍需至少3个不同交易日的实际自动采集/字段与行数/耗时/资源、暂时失败与非重试错误、修订/续跑/幂等证据。首次真实skip只证明启用及当前判断正确，不证明未来源端一定成功，也不替代P5。后续新步骤仍先写回原方案和LLD，不借本次启用自动扩大历史补缺或改变热窗口。前三步完成；本轮新启用报告及两文档尚未提交、未推送，旧接续记录提交ed79cba5已完成。


### 70.29 P5异常证据对账（执行前设计）

#### 70.29.1 目标、范围与代码审计

本步承接方案§75.24，只完成“提交启用记录”和“异常证据整理”。启用记录已提交07dd36df；这里不运行正式job，不开关sensor，不重新加载共享代码。当前代码由CodeGraph `codegraph_explore`检查`evaluate_moneyflow_update`及Raw/Silver更新调用链，并直接核验七表sensor/definition测试、两个更新器、采集/传输、行数检查和恢复控制器。影响限于orchestrator现有链路及本步文档/报告，无Foundation/Ops/Biz/QTF、Web/API或依赖矩阵调整。

当前关键语义：Raw仅明确临时错误可自动重试，未知失败停止；六次持久run key不能被丢游标重置。Silver按同日Raw摘要识别修订；Raw未通过或文件/检查不符不能继续。文件发布按已有intent/checkpoint及原子替换续接；提交不明先找既有run，不能重复POST。六表行数下降门禁与大盘恰好一行分别检查，不能把六表规则套到大盘。

#### 70.29.2 对账清单和证据边界

| 项目 | 当前实现位置 | 必须找到的独立验收 |
| --- | --- | --- |
| 临时错误 | sensors/moneyflow_update_selection.py；source_readiness/moneyflow*.py | 七表真实临时失败metadata可重试；超时后成功及请求计数另有采集测试 |
| 不可重试错误 | 同上及字段合同 | 七表非法精度真实失败后停止；不得发布空/非法文件 |
| 尝试上限 | sensors/moneyflow_update_selection.py | 七表六个持久key用完后，即使cursor丢失也不再提交；该用例替代错误分类，不能独自证明分类 |
| 取消和进程退出 | source_readiness/moneyflow_transport.py及worker；采集器 | 保留页/候选、取消结束自有进程、父进程退出也结束请求；SDK实验为本地假HTTP |
| 文件发布中断 | io/moneyflow_*update.py及既有发布helper | Raw/Silver替换后checkpoint失败可续接；不重新请求来源、不损坏旧文件 |
| 提交响应不明 | moneyflow_continuation/submission.py（含Journal） | 丢响应只提交一次；只有意图无run时停止；真实子进程退出后保留不明状态 |
| 重复执行 | 更新器及continuation控制器 | 内容相同不重写；正式原47项重放0新增，573控制文件保持 |
| 源端修订 | sensors/moneyflow_update_selection.py；更新器/readiness | 七表Raw修订后Silver判为待更新；独立job测试证明Silver更新且来源请求不增加 |
| 文件/检查不符 | asset_guards及blocking checks | 七表错日期/摘要/检查身份不能被当成就绪；已有成功不能掩盖坏文件 |
| 行数下降 | asset_guards/moneyflow_row_count.py；六表Raw更新器 | 六表从5行降为1行不得发布，候选保留且非临时失败；分类下降不能由总量增长掩盖。大盘单行合同独立验证 |
| 预算边界 | run_contracts/moneyflow.py；采集/传输 | 64请求、300秒Raw、30秒请求含回收等现有边界的拒绝与资源回收证据；不为审计重新等待 |
| 正式恢复 | continuation recovery及原正式报告 | 两个失败父run保留、新Raw/Silver成功及49项独立验收；不把手动恢复说成daemon自动重试 |

复用的测试夹具依据原源接口字段合同与真实生产者；本步不修改夹具或预期。源错误/分钟等待可用明确假源与独立时钟，真实Parquet/临时Dagster/check不能被mock替代；进程生命周期另用安装版SDK的本地回环实验证明。sensor发请求判断和job实际处理由各自测试证明，这不等于正式daemon遇错后全链已演练。未来真实自动交易日仍须验收，不用休市skip或手动历史job充数。

#### 70.29.3 文件、执行和成本边界

只读当前仓库代码、Git对象和已归档报告；写入仅限两份原文档、`lake_console/reports/moneyflow_p5_exception_evidence_20261018/`与/private/tmp的本次审计临时文件。报告保存12项映射、实际JUnit testcase身份、当前源码/测试及旧报告SHA256、验证方法和未覆盖项；审计脚本仅作本次验证动作原文归档，不注册Definitions或新增正式CLI。

不新增配置、env或持久业务状态；正式Lake/staging、正式Dagster home/数据库、网络和来源读取/写入均为0。不启动测试子进程或请求，不重复长回归。审计只用Python标准库读取文本/JSON/XML和Git只读命令，单文件≤16MiB，最多1000个文件/总读取≤128MiB，预期小于10秒，不加载业务Definitions。报告可覆盖本次尚未完成的审计输出，旧证据不可改；失败必须非零退出并列明不一致，不生成完成结论。中断重跑只重复本地读取，没有正式续跑动作。

退出条件：12项均有代码和通过证据映射；七表对应测试不得漏表，参数化用例不得只按函数名算通过；所引用报告原摘要一致，当前相关源码/测试与已验收提交或固定摘要一致；测试替身、正式恢复、未来交易日的证明边界明确。若证据足够，不为增加测试数新增重复测试。若存在真实缺口，先记录缺口并补齐精确隔离设计再实施，不降标准。

本步完成只关闭异常证据整理，不关闭P5整体。后续仍是至少3个不同交易日的真实自动采集、行数/字段/检查与请求/耗时/资源记录，以及据此进行最终操作文档和项目收尾；本轮不新建未来提醒或计划任务。


#### 70.29.4 唯一补测：父进程退出的具名证据

证据核验第一次在“父进程退出”项停止，未生成完成报告：旧日志仅有三项通过的汇总，缺逐项身份。这里调整§70.29.3“不启动测试”的范围，仅执行现有`tests/test_moneyflow_transport.py::test_parent_death_closes_real_inflight_sdk_request`一次，补具名JUnit和完整命令/日志；不新增或修改代码/夹具，不重复30秒实验。

已逐行核验该测试：安装版SDK访问127.0.0.1随机端口的临时HTTP服务器；20字段独立fixture、假token；创建本测试独占的父/请求子进程，确认一条请求已发出后结束该父进程，断言连接两秒内断开、子进程退出，finally清理仅本测试进程组。请求子进程使用现有环境白名单，剔除正式Dagster/数据库/Tushare凭据；pytest入口也移除DAGSTER_HOME、TUSHARE_TOKEN、PGPASSWORD、DATABASE_URL。测试既不加载正式instance也不读写Lake。该transport专项不是受保护静态启动器的测试目标；沿既有专项命令执行，不改或绕过静态启动器。

执行目录`lake_console/orchestrator`，命令：`env -u DAGSTER_HOME -u TUSHARE_TOKEN -u PGPASSWORD -u DATABASE_URL .venv/bin/python3 -B -m pytest -q -o junit_family=legacy --junitxml=/private/tmp/moneyflow-p5-parent-exit-20261018.xml tests/test_moneyflow_transport.py::test_parent_death_closes_real_inflight_sdk_request`。如工具需要本地loopback/进程权限，按工具提权机制申请；不增加业务审批。本轮用户已批准完成异常证据整理及必要隔离补验。

最多1个测试、1次本地假源请求，预期小于5秒、总上限40秒、临时响应最多1行；没有业务明细计算或正式数据读写。失败保留日志并停止该项结论，不能改成skip或降低断言；超时由外层终止本次测试并检查其专属进程。重跑只能在分析原因后按同一隔离范围进行，不反复盲试。JUnit必须记录该精确名称、1 passed/0失败/0跳过，之后才并入12项证据表。旧匿名日志仍保留，不修改成具名记录。


#### 70.29.5 同一匿名日志的第二条身份补证

逐项匹配全部用例后确认，旧匿名三项日志的另外两条是2000行容量和RSS读数失败；容量已有具名JUnit可复用，只有`test_rss_observation_failure_ends_owned_request`仍缺具名记录。父进程退出已单独通过，不能把这次审计脚本停止说成业务测试失败；它没有生成完成报告。

补测仅该现有函数一次：沿§70.29.4相同env清理/目录/解释器/pytest参数，改JUnit为`/private/tmp/moneyflow-p5-rss-exit-20261018.xml`，目标为`tests/test_moneyflow_transport.py::test_rss_observation_failure_ends_owned_request`。测试启动自身的sleep临时请求进程，替代`_pair_rss`抛出明确`source_worker_rss_unavailable`，断言拒绝且workers fixture确认进程和管道全部结束；不发HTTP，不读正式进程或正式资源。最多1用例、预期小于3秒、40秒总上限；没有独立采集/文件输入，不能用其证明真实内存采样值准确。本轮累计2条既有用例，不重复父退出或2000行/30秒测试。通过后分别保留两份JUnit及命令，证据审计仍要求所有12项完整才输出完成。


#### 70.29.6 实际验收与计划对账

本步代码/方案审计及归档核验通过，12/12类已映射到实际代码、138个不同测试用例及所需正式历史证据；不是本轮运行138条测试。117依赖、43修复文件均与原摘要一致，34个相关测试模块与db67e7d8逐字相同；总计323份固定摘要核验通过。最终本地核验334份文件/7244105字节、约0.78秒，无业务Definitions加载。没有业务、测试、配置、源参数、主体边界/依赖矩阵或Lake路径变化。

§70.29.2每条验收的具体模块/函数、参数化case名称、JUnit路径、源码行和SHA均保存在[evidence.json](../../reports/moneyflow_p5_exception_evidence_20261018/evidence.json)；人读结论见[证据表](../../reports/moneyflow_p5_exception_evidence_20261018/README.md)。第一次核验因旧匿名日志缺逐项身份而停止，没有形成通过结论；依§70.29.4～5补跑两条现有用例后完整核验通过。父进程退出1 passed（suite 2.411秒）；RSS读取失败1 passed（suite 0.530秒），均0错误/失败/跳过；精确命令、XML和日志各自归档。前者1次本地假HTTP、后者0次HTTP；正式读取/写入/源请求/新故障注入均0。没有绕过静态启动器或改测试预期，旧1203项及后续29项的时间边界说明保持。

12项中：临时/致命错误及尝试上限由七表临时原生失败/持久key证明；取消/发布中断由真实临时文件和拥有的进程证明；丢响应由控制器替身、本地真实HTTP和进程退出分别证明；重复执行另有正式573控制文件/49交付/98文件不变记录；修订由七表sensor判断和实际临时job处理分别证明；坏文件/check身份及六表下降/大盘单行合同均有反例；时间、请求、内存边界复用独立假时钟及真实安装SDK回环证据；两次正式失败及一次性获批恢复另有历史正式验收。上述边界不能互相冒充，不将一次手动恢复称为自动重试，也不将休市skip称为真实交易日采集。

前两项已完成：启用记录07dd36df已提交；本步异常证据与文档随后已提交`78b444d53`；该次操作未推送。下一阶段仍只按原P5收集至少3个不同交易日真实自动更新及其运行/数据/成本，再进行最终运行文档和项目收尾。本步不新增其他开发切片，不需要新的实现决策，不提前宣布整体接入完成。

## 71. 从Prod定点补齐DG历史数据（补充LLD；2026-10-18，原7项正式验收完成）

### 71.1 目标、范围和来源依据

承接原方案§76：管理员先补齐Prod，DG再导入五个数据集的7个明确日期；Raw、Silver都要补齐，不修改Prod。本轮交付仅方案和LLD，不进入编码或正式写入。7项名单、00:36只读基线、源端资料依据及14111条缺失见§76.2与P0原始对账；其中源端数量已在本次对话逐项用MCP身份字段再次核对，Prod已用日期条件count复查，DG已查14个精确文件路径。当前没有逐字段重新核验7日来源，不能把这些计数当成补录完成证据。

输入严格为`moneyflow_mkt_dc: 2026-07-09`、`moneyflow_ind_ths: 2026-07-09/2026-08-05`、`moneyflow_cnt_ths: 2026-07-09`、`moneyflow_ths: 2026-07-06/2026-07-09`、`moneyflow_dc: 2026-05-19`。截止标记仍2026-09-30，作用仅为历史范围边界，不把查询展开成截止日前全表。五表使用[历史字段合同](../../orchestrator/src/orchestrator/defs/bootstrap/moneyflow_history_plan.py)，不给字段加列，不读api_name/fetched_at/raw_payload等内部字段；不使用BIYING、证券池、旧Lake或Kopia。

### 71.2 当前实现与最小改动落点

CodeGraph `codegraph_explore`追到source→date plan→candidate→promotion及event plan；`codegraph_impact`确认`publish_moneyflow_update_file`消费者为大盘/六表日更更新器，单unit候选函数目前没有其他正式调用入口。动态调用和全历史证明限制已直接阅读实现补齐；没有Foundation/Ops/Biz/QTF、Web/API消费者需要迁移。

| 当前文件/能力 | 本步复用方式 | 必须保留的边界 |
| --- | --- | --- |
| `bootstrap/moneyflow_history_metadata.py` | 单表`selected_dates`元数据请求及验证 | 不用None作为日期默认值，名单外禁止COPY；元数据SQL的NULL日期统计可保留，不能借此读取全量明细 |
| `bootstrap/moneyflow_history_plan.py` | 每个明确日期一个plan/unit，固定字段COPY SQL | 不把7项展开成“七表×四日期”；沿现有类型、主键、日期规则 |
| `bootstrap/moneyflow_history_source.py` | `PsqlMoneyflowHistorySource`及可取消有界管道 | 固定psql入口、READ ONLY、120秒；无任意SQL/DSN/表名参数 |
| `bootstrap/moneyflow_history_candidates.py`、`moneyflow_history_receive.py` | `build_moneyflow_history_unit_candidates`生成两轮一致的Prod Raw/Silver候选；`audit_history_day`实际校验 | 单日候选复验和source proof保持；不伪造cohort或把合并候选说成完整Prod镜像 |
| `io/moneyflow_update_publication.py` | 经本次计划校验后调用`publish_moneyflow_update_file`，逐文件CAS、intent、原子替换及恢复 | 函数没有“只补缺键”保护；调用前必须自己完成§71.4的旧值保留证明及目标旧摘要核对 |
| `io/moneyflow_candidates.py`及配置连接 | 路径/摘要/全资金流writer锁、512MB/1线程/no-spill连接 | 不新增锁实现，不在持有该锁时再次调用会自行获取同锁的候选入口 |
| `run_contracts/moneyflow_automation.py`与`metadata.py` | 固定asset/partition/check身份及现有metadata builder | 不修改既有自动化合同、字段或cursor版本 |
| `bootstrap/moneyflow_history_events.py`、`moneyflow_history_event_preview.py` | 复用原生事件协议、检查绑定和SQL验收语义 | 旧完整入口依赖全七表cohort且拒绝旧物化摘要变化，不直接执行、不放宽旧validator |

计划新增一个内部入口`defs/bootstrap/moneyflow_history_supplement.py`，集中负责7项范围校验、持久总预算、阶段推进、DC合并和本次原生事件接回；不注册active Definitions，不新增正式job/sensor或通用force开关。测试落在`tests/test_moneyflow_history_supplement.py`；如模块需进一步拆分，先回填本节，不能自行复制7套实现。正式操作薄脚本只调用该入口和既有GraphQL API，不自行实现导出/合并/写事件主逻辑。旧API/CLI及全历史cohort、promotion、event validator行为保持。

本次publisher的`audit_file`参数沿既有更新器绑定：大盘用`audit_market_moneyflow_file`，其余用`partial(audit_daily_moneyflow_file, dataset=...)`，以满足其`(connection, path, day, silver=...)`接口；`audit_history_day`用于两层成对的历史验收，不能当作单文件callback传入。底层函数签名和语义保持不变。

### 71.3 操作计划与配置审计

每份执行计划必须有版本、operation_id、计划SHA、代码摘要、正式instance只读身份、两根目录、固定截止日、7项有序列表、当前schema/日期/键数、源端身份依据和Prod两轮证明、目标旧文件SHA/大小、已有最新物化/check身份、动作阶段及写入上限。条目分别为`insert_day`（6项）或`append_missing_keys`（仅DC/05-19）。同一operation_id更改任一日期、数据集、来源、目标或保留规则均拒绝；新operation也不能借改名字重复登记已完成事实。

| 配置/输入 | 默认与来源/持久位置 | 消费者、生效方式与验收 |
| --- | --- | --- |
| 来源连接 | 复用`.env.web.local`与`PsqlMoneyflowHistorySource`，计划不保存凭据 | 只读source；每次沿现有psql入口；禁止env/DSN覆盖参数 |
| 路径 | 正式`/Volumes/datasource/data_lake`；候选`/Volumes/datasource/data_lake_staging/moneyflow/<operation_id>/...` | 原路径helper/validator；执行前核对挂载、同设备、拒绝符号链接/旧路径；/private/tmp仅操作报告 |
| 数据范围和模式 | 无宽泛默认值；必须显式传入并核对上述7项及模式，写入本次计划 | source、merge、publisher、event全部使用同一计划；增删日期/换模式反例必须0业务COPY/写入 |
| 既有共享限值 | 复用32MiB接收、512MB DuckDB/1线程/no-spill、768MiB RSS、单SQL120秒、64GiB最低余量 | 当前`run_contracts/moneyflow.py`及connector；本步不改其默认，不扩大其他数据集预算 |
| 本次更窄上限 | 每日候选≤10000行、总来源候选≤20000行；业务COPY14正常/最多16；元数据10正常，总只读连接24正常/最多26；已消耗数持久保存 | 补录入口计划中的固定政策，不新增env/DB/页面配置；读取/重试前计费，重启不清零，超限拒绝 |
| 操作成本 | 本次全部staging/控制证据≤128MiB、活动处理≤1200秒、DG元数据读取总计≤400次 | 含样本、恢复及开关核对，不能分表重置；预计2～5分钟只是估计，首次样本实测后复核 |
| 执行开关 | `apply=False`；物理发布、runless登记与暂停/恢复开关按审核清单分别批准 | dry-run只读正式环境，不能暗藏canary/目录/分区写；候选生成也是staging写入阶段，不能混称只读 |

候选API内部的`_Control`只记录本unit的业务COPY；新入口须在传入的source适配层对`copy`和`metadata`都先持久计费，根账本统一约束全部7项的连接/语句/耗时/磁盘。不能仅把每unit局部进度相加当成已有全局限额，也不能在补第2张表时重新开始计时。根账本写入失败时不发下一次来源请求。

单unit候选的路径以`operation_id+dataset+cutoff`识别，不能在同一个子operation下为THS或行业的两个日期分别传入不同plan，否则第二次会触发现有`history_plan_changed`。父补录计划固定派生每日期的`candidate_operation_id = parent_operation_id + "-" + YYYYMMDD`；每条仍是单日plan/unit-0，dataset维度由原路径保留。根计划保存7项到子路径的唯一映射，子ID不是可自由输入的新执行计划，所有子项共用父预算，不得借派生ID重置计费。仅遍历这7个子目录及父控制目录做空间核对，最多512个本操作文件，不能扫描整个staging。

上述更窄预算是拟新增补录入口的运行限制，不改变现行通用组件常量；消费者只有该入口和其测试。计划/进度报告显示阶段、当前表/日期、候选/发布/登记完成量、总数、最后更新时间、累计读取/时间及停止原因，ETA不确定时写“暂无法估算”。没有新增页面、服务或数据库状态表。

### 71.4 Prod就绪、候选生成和DC缺键合并

1. 管理员完成相应Prod任务后，按五表各自明确日期读一次元数据。审核Prod任务结束及当前无同日写入，不能只凭成功状态认定数据完整；复用同次可靠来源证据，缺失时对7日各做一次MCP日期/代码身份查询，确认返回未达到接口截断上限、日期正确、无重复，Prod候选键集合与来源一致。最多7个点请求，不拉其他日期；权限/截断/空结果不明时停止，不能换成全历史请求。
2. 逐日调用既有单unit候选构建：第一次COPY直接生成当日Prod Raw/Silver候选，第二次独立COPY逐字段验证。7项各自单unit，源行数当前合计16923、两轮33846；生成后五表再读一次元数据，比较schema、日期/键数保持。若数量与设计基线不同，先更新本步计划/预算与清单，不自动把未知差异纳入写入。
3. 六个`insert_day`必须在预检时确认对应两层目标都不存在。若已存在，只能在同一补录操作的持久证据能够解释时接回；未知文件、仅一层存在、其他写入者或旧事件不匹配均停止，不能一概覆盖。
4. DC旧Raw/Silver先通过物理合同、逐字段转换、已有物化文件摘要及当前同日检查核对，固定旧文件SHA和旧事件身份。原历史登记只保证最近20来源日检查，不能要求05-19一定已有check：若该日缺检查，本次只读完整SQL建立基线证明，不伪造旧passed事件；若已有同日检查，则核对其实际状态/目标物化，失败或过期先停止分析，不能继承别日绿灯。通过实际SQL确认：旧键是Prod候选键的子集；旧键数=2812，新增键数应由当前对账得到（本次基线3143）。有旧键不在Prod、重复键或错日期即停止。现有值与Prod的差异数量只作旁证，不能成为自动覆盖理由；此前212是历史数字，不要求重采后必定还是212。
5. DuckDB SQL生成最终Raw：`SELECT <合同字段> FROM old_raw UNION ALL SELECT <合同字段> FROM prod_raw ANTI JOIN old_raw USING (trade_date,ts_code)`，按原业务键排序后`COPY ... TO parquet`；所有Parquet读取显式`hive_partitioning=false`。不是Python逐行合并，不插入NULL/0代替来源值。
6. 合并前后双向EXCEPT证明旧键对应的全部字段保留；新键对应值与Prod候选双向EXCEPT为0；最终键集合=Prod键集合、无重复、日期唯一。然后从合并Raw按`history_schema`的同一合同字段投影，仅将trade_date从YYYYMMDD转换成DATE，生成最终Silver并调用现有物理标准化SQL核对。不要调用要求Tushare两轮receipt的日更Silver candidate builder并伪造其证明；本输入是历史Prod候选加DG旧记录。
7. 合并证明记录旧Raw/Silver摘要、Prod候选摘要、缺键集合摘要/数量、保留/新增/最终行数、最终两层候选摘要及SQL差异计数。与Prod的来源候选证明分开保存，不改写原receipt，不把合并结果的摘要塞回Prod镜像证明。旧Raw被原子替换后，恢复仅需核对已持久证明所绑定的候选/新文件摘要，不能要求重读已不存在的旧Raw或重新从Prod推算旧值；不复制旧文件作备份。

### 71.5 发布、自动更新与原生登记

正式前保存七表14个Raw/Silver更新sensor的原状态/身份/cursor摘要，只暂停原来RUNNING的这些项并读回；7个日期登记器和其他sensor不动。等相关活动/排队任务归零；发现其他资金流writer持锁则停止，不抢锁或取消任务。七表更新器共用`moneyflow/writer.lock`且为非阻塞获取，只停目标五表不足以避免另一表与本步冲突。

候选构建入口自行持有/释放现有writer锁；跨入发布/登记阶段再次获取同一锁并重新核对目标摘要、正式instance、计划和来源证明，不能外层持锁再调用单unit入口造成嵌套锁冲突。每个阶段重进都核对累计预算；全部写入串行。不修改原并发池、600秒评估间隔、22点、10日窗口、2026-10-01自动更新起点或默认STOPPED。

先完成该日期两层候选全量校验，再逐文件调用现有publication helper；DC调用前必须将当前旧摘要与计划基线比较，防止helper把“刚刚读到的新文件”误当成已批准旧基线。Raw/Silver分别os.replace，不声称两文件整体原子。日期未完成两层和SQL读回之前，不登记新的成功物化/check。已有DC旧事件保留，文件更新过程中的旧检查不能被当成新文件通过。

本次不调用要求完整cohort的旧`report_moneyflow_history_events`主入口，也不放宽其`history_event_existing_revision`。补录入口复用固定自动化合同、metadata builder和原生`report_runless_asset_event`：核对/补注册对应动态分区，写Raw物化→实际Raw检查并绑定该新物化→Silver物化→实际Silver标准化检查并绑定该新物化。全部7项都生成准确检查，不受旧“最近20来源日”抽查范围限制。metadata保存当前file_sha256、行数、Silver的raw_sha256、补录计划SHA/operation_id/来源及DC合并证明引用；不用假的cohort_hash，不伪造run或job成功。

原生状态是续接依据：写前按明确asset+partition查询当前物化/check；同计划、同文件摘要且绑定准确则接回，无则单次追加。DC只允许从计划所列旧storage_id/旧摘要前进到新摘要；发现另一操作或未知修订停止，不能忽略已有冲突。事件已提交、checkpoint未写时，按计划身份和原生记录接回；不能只看本地计数重发。保持旧物化/check/失败记录，禁止删除或reset。

当前预期12份新增文件、2份更新文件，14条新物化、14条新检查，至多6个新增partition key；DC原key复用。动作实际缺项在正式前逐项算出，不强行凑数；样本已完成的项在余下清单中只读接回。纯检查失败时不写passed事件，记录原因/有限样本并停，不以“登记”掩盖业务错误。

完成后独立进程读回7项文件/准确检查，再按原状态恢复本次暂停的sensor并读回，cursor不重置。若失败但尚未动正式文件，确认原数据事实保持、无活动写入后恢复原状态；若已有文件更新且该日期未完整交付，保持本次更新sensor暂停、显式报告已完成/剩余和具体原因，待同清单续接完成再恢复；不能在finally里无条件全部开启。恢复开关失败单独显示为未收尾，不回滚已提交数据，不自行重启daemon或reload代码。该入口不接active Definitions，正常不需要加载共享location。

### 71.6 持久阶段、中断和幂等

全部7项已accepted且文件/原生证据仍匹配时，重放在只读预检后直接返回；不再暂停/恢复sensor，不重新请求Tushare或Prod，不为重放另建候选。这样最终零新增验收也包含0开关变化。

每项按`planned → prod_verified → merged_or_passthrough_verified → raw_published → silver_published → events_complete → accepted`持久推进；总计划另保存原sensor状态、累计预算、样本完成及原生动作发送意图/响应。只有两层文件和准确事件都完成才增加“完成日期”。每个来源请求、单文件替换、原生事件前后检查取消和预算，长SQL沿现有可中断连接；不能把全7项置于长数据库事务。

- 完整Prod候选已验证时，发布/登记重放只查候选/目标摘要、证明和原生记录，0新增业务COPY；本次适配以已有验证证明作为续接依据，不盲目重调会独立复查来源的单unit构建入口。
- 在候选读取中断且无完整验证证明时，可重新读取该日，旧attempt保留并计入总预算；只有2次额外读取余量，耗尽即停止报告，不能换operation_id清零续跑成本。
- 替换前取消保留候选/旧目标；替换后checkpoint失败由原publication协议按intent和新目标摘要接回，不重建旧文件，不还原到旧版本。新目标与新候选不符、候选被改、旧基线被另一写入者改动均停止。
- 原生写入丢响应，先只读查相同身份；查不到明确结果时保持“不明”并停止，不盲重发。跨进程重启前先恢复原操作计划/暂停状态，不重新抓取一份新计划覆盖现场。
- 总阶段、行数、读取次数和已耗时间都从持久状态恢复；报告必须显示当前真实完成量，不把错误项导致整个完成数归零。每次重放的只读成本也计入上限。

### 71.7 性能和请求量

| 项目 | 本次基线/预算 | 拒绝条件与核验 |
| --- | --- | --- |
| 处理规模 | 五表7个单日unit；Prod候选16923行，DC旧2812行；最终每层16923、净增14111 | 不读名单外日期，不做全局明细；source/旧目标变化先更新审核依据 |
| Prod读取 | 元数据前后各5次＋每unit独立COPY两次14次=24连接/96语句；最多26/104 | 元数据请求与COPY均先计费；无自动重试；源只读COUNT例外不能扩大成全历史明细 |
| 来源返回 | 两轮业务读取33846行；MCP预检0～7次身份点查询，最多20000身份行 | MCP返回到单次上限、字段/日期/键异常或证明不足停止，不自行无限翻页 |
| DG读取/输出 | 旧DC两文件有界读取；7项候选/发布文件复核；最终14文件、约几MiB，精确大小由候选给出 | 不全历史hash/逐日readiness；审计只围绕14路径和对应原生事件 |
| 内存/磁盘 | 原32MiB缓冲、DuckDB512MB/1线程/no-spill、进程RSS768MiB保持；本操作staging/控制证据≤128MiB，现有最低空闲64GiB保持 | 含候选、校验、中断保留attempt、合并文件及证据；超限停止，不安装扩展、不spill或做快照 |
| 时间/观测 | 预计2～5分钟待实测；SQL≤120秒、累计活动≤1200秒、DG元数据读取≤400次 | 暂停等待不重复清零；等待已有任务单次≤120秒，不取消它们；超时结束本次预检并报告 |
| 正式动作 | 业务job0；文件12新增/2更新；物化14、检查14、分区新增≤6；候选和发布分段，sensor最多28次stop/28次start | 每类动作独立计数；实际原本STOPPED不操作；开关和资源canary不得伪称“零正式写入” |

本次只读审计与将来补录均不需要全局数据读取。开发/执行前若认为必须全局读某数据集明细，须按根“数据集全局读取审批”说明范围/方式/成本并另获批准，禁止拆批绕过。不得为本方案追加全7804日期审计、全21百万行比较或重分区。

### 71.8 测试和真实验收清单

先复用现有`test_moneyflow_history_plan.py`、`test_moneyflow_history_candidates.py`、`test_moneyflow_history_selected_dates.py`、`test_moneyflow_history_promote.py`及`test_moneyflow_dc_events.py`对应能力；不修改其已有预期来迎合补录。新补录测试必须覆盖下表，不用数量代替语义。

| 硬口径 | 正向证明 | 反例必须拒绝 |
| --- | --- | --- |
| 只处理7项 | FakeSource记录SQL，明确7个单日unit；源=两层候选行数/字段正确 | None日期、七表×日期展开、其他源/表/日期、scope或plan摘要改变，0业务COPY/正式写入 |
| Prod已补齐 | 真实合同小样本/独立预期键集合与当前候选一致 | 只有任务成功但少键、空日、截断、重复键、schema/字段/日期错误 |
| DC只补缺 | 独立3行金样本：DG旧2行、Prod3行且一个旧键数值不同，最终旧2行不变、仅新增第3行；NULL/负值保留 | 整日替换覆盖旧值、旧键丢失/重复/错误日期；不得调用merge helper生成expected |
| 来源证明分离 | Prod全候选证明与合并证明各自摘要可读回，最终Silver与合并Raw一致 | 把合并候选当Prod逐字段一致、伪造Tushare两轮receipt/cohort |
| 原子发布/恢复 | 复用真实临时文件和os.replace；Raw替换后退出、Silver替换后checkpoint失败均可续接 | 外部改旧目标、新候选篡改、路径/跨设备/符号链接，保留已提交文件，不覆盖冲突 |
| 原生事件不重复 | 临时Dagster SQLite、真实Parquet/SQL，旧DC物化及已有check保留，新检查准确绑定新物化；旧历史无同日check可经完整基线SQL进入；丢响应/退出续接0重复 | 旧绿检查冒认新文件、只更Raw就记完成、未知旧revision、伪passed、只有checkpoint无原生事件 |
| 自动更新隔离 | 14个更新sensor实际状态替身/当前schema验证，原本STOPPED保持、注册器不动 | 未暂停共同writer就写、活动任务未结束、无条件finally开启、游标reset或开其他sensor |
| 成本与进度 | 一个计划跨7项累计，取消/重启/样本后续跑均不清零；完成量单调 | 超128MiB/1200秒/400读/26连接、重复COPY、失去预算仍继续 |

隔离集成只用3行DC和1行大盘等字面样本、临时instance与临时Lake，不访问正式源或故障注入；复用原传输/30秒实验，不重新等待长稳定轮次。源字段夹具以本地原接口文档、P0真实样本和当前Prod生产者为依据，错误fixture标注为反例。新增测试运行规则：开发前确认`tests/test_moneyflow_history_supplement.py`存在后，从orchestrator目录用现有`.venv/bin/python3 -B -m pytest -q -o junit_family=legacy --junitxml=/private/tmp/moneyflow-history-supplement.xml tests/test_moneyflow_history_supplement.py`执行；再只跑受影响既有模块中的相关用例，总隔离验收预算≤120秒，不人为等待60秒、30秒或拉取真实网络。共享helper若未修改，不重复其整套回归；若发生必须修改共享helper的范围变化，先更新本节/方案并按影响面补相应回归。默认Ruff只检查本步新改Python文件，原受保护静态/目录/catalog检查通过既有启动器执行，不改其库存或豁免规则。若环境不能满足预算，先解释实测瓶颈再调整方案，不能跳过负向断言。以上均使用现有环境，不安装包、不绕过受保护启动器。

正式先做大盘1行的2文件/2物化/2检查及分区读回，再按同清单完成剩6项。最终验收需同时满足：五表7项键集合完整；六项新增字段与Prod逐字段相同；DC旧2812行保留、新键值与Prod一致；两层schema/日期/键/行数/转换一致；14文件摘要与14准确物化/检查绑定一致；旧DC事件保留；更新sensor恢复原状态；同一清单重放0新增业务COPY/文件变化/分区/物化/check。任何来源变化导致实际规模不同，先刷新该计划及文档中的准确数字，再进入正式apply，不提前填通过。

### 71.9 本轮设计审计结论与后续授权

审计已处理当前实现不适配的位置：旧cohort七表共同范围、旧promotion拒绝不同摘要、旧事件validator拒绝修订、单unit同数据集多日期的plan路径冲突，以及旧历史只保证最近20日check而非05-19必有check；选择单unit候选＋现有publication＋范围专用事件接回，保持旧保护不变。已审计共享writer、日期窗口、readiness的file_sha256/raw_sha256/准确check绑定消费者；已将DC缺键与已有值修订分开，并补齐Raw后退出、事件后退出、暂停状态恢复和计费续接设计。上述结论来自当前代码，CodeGraph影响面与人工核对补足边界已列§71.2。

本方案具备指导下一步补录入口开发和最小隔离验收的内容，但入口/新测试尚未实现，不能把本节称为新增代码验收。正式执行清单还需等待Prod补齐后产生当前来源/目标/原生身份及源码SHA，再按阶段批准数据/事件写入和短暂停止/恢复更新器。现在不实施任何正式操作；不把本轮写文档的授权当作补录批准。若后续改成DG直采或允许覆盖已有值，先回填原方案和本LLD、审计新成本与范围，再继续。

本轮文档门禁：原文档相对引用、7项/16923总行/14111增量对账及`git diff --check`通过；全仓`check_docs_integrity.py`通过。未运行新增补录测试或正式操作，这些仍属于后续开发/执行验收，文档检查不能替代它们。

### 71.10 Prod就绪核验及代码缺口复核（2026-10-18 01:03）

方案提交78b444d5后，按管理员要求对7项做有界只读核验：[完整报告](../../reports/moneyflow_history_supplement_prod_ready_audit_20261018.json)。五表7日Prod日期/代码投影共16923条，键集合与00:36已获取的MCP身份记录完全相同，缺/多/重复/空键均0；一个只读事务7条查询，每日LIMIT10001防止不受控返回，无全历史明细扫描。DG14个精确路径中六日12文件仍不存在；DC05-19两层均2812条/2812键，两层键集合一致且为Prod子集，差3143键；合计缺14111条/层。DC当前Raw SHA为67e22f627a79ffa4ad1abafe964e224b988bcbce4e8439ef7e6534f564c44d96，Silver为9ea615b7de45f2400a0e66e4d16dc2f0f18a69f0d6b9a4e334903d2a56f29fbd，仅作本次审核事实，正式执行前重新核对，不当成无期限执行授权。

代码复核使用CodeGraph explore并直接阅读：`build_moneyflow_history_unit_candidates`确实可复用单表日期plan及来源复验，但同dataset/cutoff共享plan路径，仍按§71.3固定派生子operation防冲突；现有cohort仍强制七表；旧promotion和event state仍分别拒绝已有不同文件摘要/物化修订。`moneyflow_history_supplement.py`当前不存在，所以不是“只跑现成命令即可完成”。需要新增范围专用入口、DC保留旧值的ANTI JOIN合并、修复文件的新事件/准确检查接回及其隔离测试；不修改旧validator或新增全历史读取。Prod已补齐不消除这几项代码缺口，既定方案保持。

此次未读业务金额字段，未逐字段确认新Prod所有值，也未用正式instance跑测试；完整字段/精度、候选两次独立来源比较、旧值保留、实际物化/check身份、暂停恢复和幂等执行继续按§71.4～8验收。没有源端新请求、Prod写入、DG写入、原生事件、sensor开关、代码加载或业务实现修改。此报告不替代正式执行清单，不将数据就绪说成新增补录代码验收通过。

### 71.11 编码前的接口及恢复审计（2026-10-18）

本轮目标为补齐代码和低成本隔离验收，再只读审计正式条件。正式Lake/staging、sensor、分区和事件本轮均不写。新增以下文件，均位于`defs/bootstrap/`，不接入active Definitions：

| 文件 | 职责和接口 |
| --- | --- |
| `moneyflow_history_supplement.py` | `prepare_moneyflow_history_supplement`只读生成7项审核计划；`apply_moneyflow_history_supplement`要求显式apply及计划摘要，串行协调来源、暂停恢复、发布和事件；样本模式只发布首项，候选共用同一计划 |
| `moneyflow_history_supplement_control.py` | 固定7项范围、计划/源码/instance身份、原子JSON、根预算和进度；读取与执行共享固定限制，不加env或运维配置 |
| `moneyflow_history_supplement_files.py` | 旧文件基线、已验证来源receipt接回、SQL缺键合并和证明、受控逐文件发布；复用现有候选、连接、发布组件 |
| `moneyflow_history_supplement_events.py` | 原生按asset+partition读取、旧身份固定、新物化/check精确绑定、intent和丢响应接回；不改旧cohort validator |
| `moneyflow_history_supplement_sensors.py` | 固定14项更新器GraphQL状态/stop/start，复用当前NativeBackend HTTP；不提供任意sensor参数，不操作登记器或cursor |

计划包含固定scope、日期/代码身份证据、五表前置metadata、目标两层旧摘要/行数/事件身份、正式instance身份、源码摘要及固定路径。真实正式数量须与§76.2一致；隔离样本允许缩小行数，日期和数据集仍固定7项。来源证据必须明确提供，不能把Prod自身键集合当作Tushare证据。准备阶段SQL只写临时审计目录，不创建正式staging；5次metadata读取纳入后续父账本。`apply=False`只验证计划及当前事实，不能产生staging、canary或开关操作。

实际Dagster版本支持`get_asset_check_execution_history(..., partition_filter=PartitionKeyFilter(key=day))`，本步按明确日期查询，不从最近若干个其他日期的check推断。每次读取均计入根400次上限。旧历史缺同日check允许物理SQL验证进入；存在的同日check必须准确绑定旧物化、状态成功。新check必须绑定本次新物化storage_id，成功报告前已完成真实文件SQL；事件已提交但本地落盘失败时以原生记录接回。已有intent而读不到结果时停止为结果不明，不自动重发。

先生成全部7项来源候选并完成五表后置metadata对比，才允许发布首项。每项来源候选receipt独立保留；合并结果另存证明。父操作目录复用`moneyflow_writer_lock`作控制器生命周期锁；候选调用自身持资金流共享锁，合并/发布/登记再分别持共享锁。最多7个不同子operation（按日期派生，dataset仍是路径维度），所有开销共用父账本，不能复用子ID重新计费。阻塞来源请求先持久预留120秒；进程正常返回按实际耗时结算，进程退出则保留预留，避免重启清空时间。线程内取消/心跳和目录预算检查沿已有0.1/0.2秒检查回调；根进度最多间隔30秒输出阶段/日期/完成量及累计开销。父根加7个子根的字节/文件检查不得扫描整个staging。source COPY≤16、metadata≤10、总连接≤26，总SQL≤104，其他限额仍为§71.7。

发布前只接受计划中的旧摘要或本操作已持久证明的新摘要；publication checkpoint中的candidate/prior/published摘要须与父证明一致，不得借已有checkpoint绕过目标CAS。候选已被移动到目标时按intent接回；原来源receipt和DC保留旧值的证明不变。原生动作先写intent，按原生事实接回；部分日期已变更且未验收则不恢复自动更新。全部7日已验收后重放只读，不暂停更新、不请求Prod、不创建文件或追加事件。样本停点完成后保持本操作暂停状态，剩余项续跑验收完成后才按最初状态恢复。

测试入口`tests/test_moneyflow_history_supplement.py`及必要拆分测试文件，使用字面三行DC（金样本旧值、NULL、负数与Prod旧键不同值）与其余六日各一行；真实临时Parquet、原publication、临时SQLite Dagster实例，Source和更新器替身仅替代网络。须覆盖范围/摘要/类型拒绝、缺键旧值保留、旧历史无check、准确新check、事件和发布中断续跑、零COPY重放、计划/目标篡改、暂停恢复、取消及预算持续。GraphQL请求另用已安装schema纯验证；新接口不依赖真实网络测试。pytest显式使用独立的`--basetemp=/private/tmp/moneyflow-supplement-tests-<本轮编号>`，因为现有instance身份校验只允许`/private/tmp`，不能为macOS默认临时目录放宽边界。共享helper不修改，按§71.8仅补受影响旧例及原启动器静态/目录/catalog门禁；隔离目标总计120秒以内，禁止真实稳定轮次等待。正式审计复用已有源身份证据，若需字段边界只读验证最多抽取两条指定日Prod记录，不扩大到全历史，也不将隔离通过说成正式数据已补齐。

编码自审补充：前后metadata正常共10次，2次额外来源连接的恢复余量由COPY和metadata共用，总连接26不变，故metadata独立上限为12（COPY仍16），不能两类各自再加2。后置每表通过即保存结果，恢复只补未完成表。预算在来源请求前及每个候选/发布阶段检查；已全部验收的只读重放使用内存中的受限读取计数，不回写完成账本，满足0文件变化。准备阶段元数据读取数和活动耗时写入计划，在执行根账本初始化时继承，不漏算准备阶段；正式候选和金额字段完整验证仍留在获得执行批准之后。

DC合并中断时若尚未保存完整证明，旧正式文件仍在，允许在新的合并attempt子目录重做SQL，不额外读取Prod；保留失败候选并继续计入512文件/128MiB限制，不删除旧文件。暂停请求丢响应但原生状态已是STOPPED时，可按原id/cursor和已持久intent确认成功，再恢复原RUNNING状态；状态仍不明确则停止，不重发。

真实SDK审计补充：已安装Dagster的`asset_check_executions`对asset/check/run_id/partition有唯一约束，runless使用空run_id，因此同日同名旧runless检查不能直接追加第二条。2026-10-18本次7项逐日检查均不存在，不影响当前范围；预检若后来出现旧runless检查必须在发布前拒绝，不能删旧记录、改库、伪造run或另起check名称绕过。原§71.4的“已有同日check可进入”仅在其来自实际任务、与旧物化准确绑定且不会占用空run_id约束时成立。未来出现该冲突须重新审计并确认方案，当前入口不承诺通用检查修订能力。反向测试使用真实原生物化修订使旧check绑定失效，不能制造违反SDK存储约束的测试输入。

### 71.12 候选审核与发布必须分段

本节把既有§76.5第3～4项落实为代码硬停点，并非新增数据范围。公开维护函数增加`publish=False`（默认）、`expected_candidates_sha=None`两个显式参数，只有本入口和隔离测试消费；来源为调用者传入并与父目录`candidates.json`逐项校验，不是新增env、持久配置或服务开关。`apply=False`仍全程只读。`apply=True,publish=False`生成7项来源候选、后置metadata、DC合并证明，写下包含7项两层摘要/证明摘要的候选清单，确认正式文件未变后恢复原更新状态并返回；不登记分区/事件。正式执行前将该清单及摘要纳入审核。

`apply=True,publish=True`必须在任何来源/开关/文件动作之前，核对管理员已审阅的`expected_candidates_sha`和现有候选清单。缺摘要、摘要不符、与父计划/逐项证明不符均拒绝；本阶段不能边生成未知候选边发布。继续复用已验证来源、DC证明和同一账本，0新增Prod COPY或metadata；重新暂停原RUNNING更新器，核对文件与事件没有未知变化，然后执行大盘样本停点或剩余项。样本完成后依§71.11保持暂停，全部验收后恢复原状态。全部accepted只读重放仍无需暂停或重导。

正常多一次暂停/恢复循环，最多28次stop和28次start（实际按原RUNNING数量）；元数据读取仍≤400、正常来源24/最多26连接、1200秒、128MiB和512文件不变。暂停请求与恢复请求每轮分别按intent/原生状态接回，不复用上一轮“已暂停”作为当前事实。部分正式文件已变更时禁止退回候选生成阶段去恢复开关，只能继续原发布清单；生成阶段中断则保留候选与账本，按旧基线确认未改正式文件再恢复更新器。隔离端到端必须使用同一两段入口，不能为测试绕过候选摘要门禁。正式审计只生成只读审核计划，尚无正式候选摘要时，结论只能为“具备进入候选生成准备的条件”，不能称已获得正式发布批准。

读取预算复核：每层事件登记后的原生读回同时验证完整物化metadata和准确check绑定，当日接受无需马上重复同样读取；全部7日完成后仍另做独立物理/原生读回，保持验收强度。恢复用例须额外再做一次完整只读重放，累计读取不得超过400，不能只测无中断的正常路径。

### 71.13 开发与只读验收记录（2026-10-18 01:46）

当前进展以原方案§76.9为准，§71.1/9/10中的“待开发”是此前设计/来源审计的历史状态。本步5个模块已实现，`tests/test_moneyflow_history_supplement.py`46项通过，复用真实字段和日期SQL合同13项通过，共59项/47.06秒；静态113项、catalog治理12项和原根边界门禁通过，未改受保护启动器或共享validator。硬口径→代码→正反测试映射、源码SHA、只读范围、临时证据及残余边界在[开发就绪报告](../../reports/moneyflow_history_supplement_development_readiness_20261018.json)。没有新的asset/check/job/sensor定义或跨Foundation/Ops/Biz/QTF依赖，既有API/CLI行为保持。

最小链路用真实临时Parquet、publication和SQLite原生事件验证；只有网络Source/开关用替身，不能据此声称正式全量金额通过。实际Prod另按05-19明确两个代码抽取2行，完整历史合同转换与SQL检查0拒绝；首个临时审计脚本误将接收buffer置于开头，修正审计脚本后独立重读两行验证，共2次两行查询、4行读取，没有修改生产实现或正式数据。五表7日metadata和此前MCP身份依据仍完整，01:46实际DG文件/事件/开关/活动任务/写锁复核通过。

隔离正常计费为COPY14、metadata10、连接24、原生读取327；最重恢复读取371，后续独立只读重放累计400。候选阶段结束时正式文件/事件不变且更新器恢复；没有候选摘要不能发布。全部通过后0新增业务COPY、0文件变化、0重复事件/开关动作，不靠删checkpoint或换operation清账。旧runless检查唯一约束已按§71.11在发布前拒绝；当前实际14项旧check均缺，因此没有这一阻断。

[只读计划](../../reports/moneyflow_history_supplement_readonly_plan_20261018.json)及其摘要见§76.9，尚无正式`candidates.json`。后续先按`apply=True,publish=False`生成候选并恢复开关，审核两层与来源/合并证明后，才按`publish=True,expected_candidates_sha=<审核摘要>`进入样本或其余发布。候选阶段使用只读instance；正式事件发布必须显式构造原helper的`writable=True`实例并先核对其角色写权限，禁止用写探测替代审核。每阶段按原方案授权，正式命令/目标实例/读写边界在执行前列清，不安装依赖或加载共享Definitions。本轮只读结论为可进入候选准备，正式数据补齐仍未执行、每层缺口14111条保持。

### 71.14 本轮正式执行与执行前预算修正

目标、授权和7项范围承接原方案§76.10。先修正`moneyflow_history_supplement_sensors.idle`的读取方式：当前每轮对14个job分别`get_runs(limit=1)`，读取预算会被正常的全14项RUNNING及样本续跑耗尽。CodeGraph explore追到prepare/apply调用方，直接阅读SDK的`RunsTable`、SQLite/Postgres `run_storage.connect`，确认可用同一原生连接执行`SELECT run_id FROM runs WHERE pipeline_name IN (<固定14个job>) AND status IN (<现有ACTIVE状态>) LIMIT 1`。使用SDK表定义构建绑定参数SQL；只返回最多一个任务ID，不读run_body，不扫描其他job，不引入其他数据表。每轮通过父Control计费一次，仍等任务归零，最多120秒，不取消任务；不能为预算改成只看某一个job或无限扩大限额。

改动范围仅该内部函数及其测试；没有新配置/存储/Definitions/CLI/业务合同。临时SQLite中通过真实`run_storage.add_run(DagsterRun(...))`造当前SDK合同的运行记录，验证14个job中任一个QUEUED/STARTED都会阻断、无关job不阻断、单次一次只读查询；不再mock已不调用的get_runs。另加14个更新器全RUNNING的候选—样本—剩余6项—只读重放用例，确认预算≤400、COPY14/metadata10/连接24、原开关及cursor恢复、0重复文件/事件。重跑原59项和原静态门禁，不修改旧预期来掩盖来源或登记错误。

正式执行使用当前orchestrator `.venv/bin/python3 -B`，工作目录`/Users/congming/github/goldenshare/lake_console/orchestrator`。受审临时脚本`/private/tmp/moneyflow-supplement-execute-20261018.py`只提供固定步骤`review/candidates/sample/complete/audit`，每步命令为`.venv/bin/python3 -B /private/tmp/moneyflow-supplement-execute-20261018.py <步骤>`。不是新增持久CLI。准备读取当前五表7日metadata及旧14目标/原生记录，复用已有Tushare身份证据，按固定白名单字段/日期通过原psql只读入口COPY；正常源读取24连接/96语句、16923行两轮，最多26/104。正式instance固定`/Users/congming/.goldenshare/dagster_home`，PostgreSQL `goldenshare_dagster`，不自动建表或加载Definitions。

`review`只读并保存仓库执行清单及临时审计文件；先读回DB角色对原生事件/分区表及sequence的写权限，禁止写探测。`candidates`按`apply=True,publish=False`只写`/Volumes/datasource/data_lake_staging/moneyflow`本操作及派生7子目录，暂停后恢复原14项；逐字段/键/日期/精度/两层转换及DC原2812行不变、新3143行一致的SQL通过才保存候选清单和摘要。审核者按本轮授权对照这些明确条件审核，不以本地checkpoint代替数据或原生事实；出现差异停止。

`sample`和`complete`使用同一执行计划、同一候选摘要及`daily_basic_event_instance(writable=True)`，依次只发布大盘07-09和剩余6项，样本属于原7项、不重复导出。正式仅新增12文件/更新DC2文件、追加14物化/14准确检查、最多6分区；14个更新器按两阶段原状态暂停/恢复，登记器及其他开关不动。异常保留已完成文件和逐项证据；未完成的正式发布保持暂停，续接同一计划，不删除旧文件/事件，不重置成本。全部accepted后`audit`独立进程核对14文件schema/键/行数/摘要、准确原生绑定、旧DC事件保留及原开关/cursor，然后同计划只读重放确认0新增COPY/事件/文件/开关。独立审计查询单独受限≤80次，不参与任何写入，执行器自身累计仍≤400；不使用全历史扫描或实际交易日观察替代本次7项验收。

执行前结果：原59项加16项本轮针对性用例共75项通过，53.84秒；原受保护启动器113项静态检查和变更文件Ruff通过。排队fixture按当前SDK补齐实际RemoteJobOrigin记录，没有降成其他状态或mock查询。正式只读`review`已成功，五表7日计数未变、14项RUNNING，新的批量任务查询在真实PostgreSQL通过；原生5表SELECT/INSERT/UPDATE及关联sequence USAGE均具备，显式可写instance的`transaction_read_only=off`已只读查询确认，未试写。当前[正式执行计划](../../reports/moneyflow_history_supplement_execution_plan_20261018.json)以本轮源码和现场为准，取代上轮仅供审阅的旧源码计划；尚未生成候选时不得称正式数据已补齐。

#### 71.14.1 正常检查时间更新造成的误判

实际首次candidates在`apply`创建操作目录之前报`supplement_sensor_baseline_changed`。只读差异证据在`/private/tmp/moneyflow-supplement-execution-20261018/sensor_change_readonly.json`：仅THS Raw cursor的`evaluated_at`变化，其余完整JSON相同，14项状态/id均保持。实际生产者`moneyflow_update_selection.py:115`的before_window分支每次调用`build_sensor_cursor(evaluated_at=now,...)`，`run_contracts/cursors.py`将其序列化为顶层观测时间，不是处理进度。不改变“cursor不重置”的要求。

修正在本次补录内部`moneyflow_history_supplement_sensors.py`增加cursor及单项/整组状态比较函数，供transition、apply预检/完成重放及受审脚本使用；不改共享cursor生产者、schema或现行更新器。字节相同（包括None/现有文本测试值）直接通过；不同值必须都是当前schema 1的完整8键JSON，`evaluated_at`须为合法带时区ISO时间，其余7项递归完全相同，才允许只去掉该时间比较。id/status/集合完整性仍精确匹配，禁止忽略runtime_state、reason、计数、日期或其他新增字段，不能通过更新时间掩盖任何进度改变。只读取、不提交新的cursor值。

补齐时间自然更新的真实生产者夹具和完整两阶段用例，反向覆盖进度/日期/身份/状态/非法时间/未知schema/新增字段变化；原75项保持。旧误判发生前尚无本操作目录，先保留原plan及差异记录，再将原五表metadata、源键、旧目标/事件不变的依据与修正后源码、最新开关观察值重新绑定为执行清单；不重复Prod请求或清零已发生的候选成本（目前0）。本步正式范围和预算不变，继续原7项修复。

结果：85项隔离/既有合同测试通过，52.79秒，原113项受保护静态门禁通过。真实cursor每次正常检查更新时间的两段+样本+全量+重放用例通过，进度/日期/数量/身份/状态/schema/非法时间/新字段9类反例均拒绝。原计划保存在临时审计目录`plan_before_cursor_fix.json`；对首次拒绝和两次额外只读查询保守追加31次读取、60秒活动预算，仍遵守原400/1200上限，没有已发生的COPY被清零。父计划准备读取现71，候选生成后累计133。

正式7项候选及独立SQL审核已通过，具体摘要和数量见原方案§76.10及[候选审核](../../reports/moneyflow_history_supplement_candidate_review_20261018.json)。尚无正式文件/事件变化，Source连接24/COPY14/metadata10，14更新器已恢复；执行者依据本轮完整修复授权和既定全部条件核验通过，接下来只向`sample`/`complete`传入上述同一候选摘要，不再读取Prod。cursor恢复/审计比较仅允许正常检查时间自然变化，原处理进度必须不变。

#### 71.14.2 样本通过后共享源码发生变化的安全收尾

大盘07-09样本已发布，独立进程验证两层各1行、SQL/摘要/2物化与2准确检查绑定通过，source计费仍24连接、14COPY、10metadata，父读取168。继续complete时，在任何剩余写入之前被`execution_code_changed`拒绝。只读差异证据`code_difference_readonly.json`确认仅`stock_adj_factor_history_repair_cli.py`从计划59bf68d3摘要变为ec81949a，其他资金流执行模块及其余源码都与清单相同；Git HEAD也在本任务执行期间由其他操作推进。本任务没有修改该复权CLI，禁止覆盖其他任务改动或绕过发布入口的源码核对。

安全收尾仍属本轮已批准的暂停/恢复范围：先逐项核对全部正式目标，只有样本两文件与已审核候选一致、其余12路径仍符合旧基线，且样本原生物化/check准确、剩余6项仍未accepted；再确认14个更新job均无活动任务。因为唯一已改变日期已完整验收，不存在半个日期的未完成发布，允许按原规则恢复原14个RUNNING更新器，保持处理进度/cursor、不重置任何值。使用原计划中摘要仍匹配的现有transition函数，只做失败收尾；不调用被拒绝的publish，不改任何业务文件、旧事件或计划摘要。保存共享源码差异、实际文件/事件、开关恢复结果和未完成清单。原source/候选/计划/账本完整保留，源码阻断未解决前不领取剩余项。

后续须先按根AGENTS“工作区存在阻塞…必须停下…等待用户处理或明确授权”协调共享工作区。本次整个orchestrator源码清单的保守核对范围过大，不能把“另一个CLI变化”说成资金流算法变化；需要单独明确如何审核并更新本次执行代码依据、保持原数据计划/已登记身份和候选证明可续接，再按“方案及LLD先于代码”落地。不临时改plan哈希、伪造code_identity、不删除进度或重导已完成来源。此处尚未授权源码例外或恢复他人文件。

安全收尾于02:21完成，见[实际报告](../../reports/moneyflow_history_supplement_shared_source_blocker_20261018.json)：原14个RUNNING更新器全部恢复，cursor没有reset；收尾业务文件/事件写入0、Prod读取0。父账本累计连接24、COPY14、metadata10、DG读取188、物化2、检查2、新分区1；阶段为`waiting_for_shared_source_review_updates_restored`。已经接受的仅第0项大盘样本，其余6项仍未接受，文件基线保持；源、候选、原计划及进度保留。再次对比完整源码清单仍仅该复权CLI不同，无新增Python文件；外部提交`98b0817c0`不会自动解除旧计划的源码差异。

当前不是“全部修复完成”或“可直接重跑complete”的状态。新的源码审核与续跑方式尚待明确，暂不修改原计划、候选摘要或原生身份，不因开关已恢复就领取其余日期。85项本轮隔离/合同测试和受保护静态113项通过，不能代替未完成6项的正式文件、检查绑定和最终幂等验收。

### 71.15 经批准修正检查范围及原操作续跑设计

管理员已允许保留共享改动、修正检查后继续补录。本节在代码修改前完成。目标仅为解除无关复权CLI对本操作的误阻断，并让原7项在同一计划、候选和账本下完成；禁止篡改旧计划、重新导出、绕过检查、覆盖其他任务源码、扩大日期或已有值修订范围。

**当前依据与影响面。** CodeGraph explore/impact确认`code_identity`的消费者为prepare和validate；直接阅读apply、临时执行脚本和完整旧计划发现两处整工程相等检查（control及执行脚本）。静态AST核对四个真实入口：`moneyflow_history_supplement`、`moneyflow_history_source`、`daily_basic_event_instance`、`moneyflow_continuation.state`，本地导入闭包74文件，包含catalog/name mapping、所有引用schema、checks/readiness、paths、DuckDB和publication；所有父包初始化文件也执行，必须包括。闭包唯一子进程为原`psql-remote.sh`，无动态Python导入；间接种子为`major_indices.cn_a.csv`。复权CLI及planning不在闭包。此分析不授权修改共享catalog或放宽这些真实依赖。

**代码与配置。** 新增`defs/bootstrap/moneyflow_history_supplement_code.py`只负责有界AST依赖发现及文件摘要；采用上述固定四入口，追踪绝对本地import/from和父包初始化，拒绝未经审计的相对import；共享模块整文件计入。最多150个Python依赖、每文件≤2MiB，总体≤16MiB；路径必须位于工程src下、拒绝symlink和缺失的模块来源。额外固定核对project的`pyproject.toml`、`uv.lock`、上述CSV及仓库`scripts/psql-remote.sh`，不读取或输出.env密钥。仅本地文件读取，无网络、DB或新配置项；固定预算是本步骤实现边界，非env/页面/DB配置。现control的`code_identity()`转为调用该模块；公开prepare/apply的业务语义保持。

**源码审核记录。** `validate_plan`及apply增加可选`source_review`、`expected_source_review_sha`参数，默认None。无记录时必须与计划源码清单完整相等，不把旧整工程清单投影后自动放行。有记录时必须同时提供摘要，记录只含revision、`plan_sha256`、`prior_code_sha256`、`candidates_sha256`及完整新`code`五项；分别绑定原计划、旧源码清单、已核验候选和当前完整依赖清单。任意缺项、多项、错摘要或当前相关源码变化均拒绝。它是显式重新审核代码的依据，不能伪称原源码未改变；没有自动生成并无条件信任新hash的路径。正式记录由本任务在设计、代码和测试审核完成后生成，临时执行脚本显式固定其摘要并传入新接口，替换原整工程相等断言。

apply须在任何正式写入前确认原父目录已有候选且其摘要与审核记录相同；原计划文件、候选文件和每项证明不修改。第一次正式续跑在父控制锁内原子保存`source-review.json`并把摘要存入原state；已有记录/摘要必须完全相同，不可重写换版本。只读审计不能首次保存记录。中断若只保存记录而尚未保存state，下次允许同一记录接回；state已绑定但记录丢失/变化则停止，不自动重建。完成后只读重放核对同一记录，不写state或重发事件。每日期发布前重核相关源码及审核记录，避免检查后源文件变化。数据计划身份、候选身份和所有已有/新增事件的原计划关联不变；新代码依据由同一操作内审核记录追溯，不新增资产、表、配置或第二条业务状态链。

**续跑与失败。** 保留当前1项accepted及188次读取等账本，先以新审核记录只读核对14文件及原生记录、开关/相关活动任务；依照原候选继续6项，Raw/Silver与登记失败恢复仍按§71.4～6。14个更新器仅在正式续跑期间暂停、完整读回后恢复原状态，不reset游标、不改登记器或22点规则。失败仍保留原文件/checkpoint与候选，不能因代码检查修正清零计费或删除旧样本。正式命令仍从orchestrator目录调用`/private/tmp/moneyflow-supplement-execute-20261018.py complete`和`audit`，正式instance仍为`/Users/congming/.goldenshare/dagster_home`，写入仅原7项的14文件/对应原生记录与14开关，源码审核记录仅写原staging父目录。无需reload或重启服务。

**性能及验收。** 本步代码扫描≤150文件、≤16MiB，每次仅本地AST/hash；正式业务范围、读取/输出行数、文件和source连接不变。续跑新增Prod读取0、最多补12物化/check，原累计DG读取≤400、活动≤1200秒、staging≤128MiB/512文件。沿用原候选字段、旧DC保留证明；隔离测试使用临时工程证明真实Python绝对import、共享模块和包初始化均纳入，复权CLI变化不影响摘要，但共享依赖/源码/集合/锁文件/命令变化会拒绝；symlink、缺失模块、相对import与超限拒绝。用真实临时Lake/SQLite覆盖样本完成后恢复开关、代码重新审核、剩余6项续跑、旧plan/candidates摘要不变、候选COPY不重复、原生记录无重复、无审核/错审核/审核篡改/已绑定后丢失拒绝，以及完成只读重放0写。关键预期用字面文件集合/7项数量/旧DC字面值，不用待测helper生成expected。总测试目标≤120秒，受保护静态检查仍走原启动器、不更改规则或测试库存。正式最终结论只在实际14文件、14准确检查和原更新器状态读回后填写。

续跑前再次精算当前188次读取后的余量：文件预检不读DB，开关1次、活动任务1次；正式续跑预计176次（暂停15、任务1、已完成样本4、剩余6项113、全7项最终准确记录28、恢复15），合计366。最终独立进程只读重放本身已核对全部14对物化/check（28次）及开关（1次），不得在同一审计脚本前后重复同一轮28次检查、再重复开关查询；另外只查旧DC物化2次及七项动态分区的单次有界集合查询，总计最终审计32次、总计398次。原engine每项发布前的原生基线检查保持，不能为省读跳过。最终审计前在同一父账本预留32次，实际查询须符合该清单；预留在正式完成阶段保存，审计及幂等重放本身保持0写。暂停/源异常等已消耗次数不清零；若任务等待导致余量不够，则在领取下一项之前停止，不盲试突破400。预算中的外部审核不能另建从零计数的Control来隐去成本。

实现后的本地单次扫描实测约0.16秒、79文件（75个Python及4个固定依赖/脚本/种子），无DB、网络或依赖安装。隔离测试必须显式使用`--basetemp=/private/tmp/...`，不能依赖系统默认`/private/var/folders/...`，因为现行补录合同只允许临时Lake位于`/private/tmp`；首次测试未指定该参数，70个夹具在scratch路径检查处拒绝，未执行对应业务验收，该次结果不得报通过。修正的是测试命令，不放宽路径合同或修改夹具预期。

本节代码和审计已完成：[源码审核记录](../../reports/moneyflow_history_supplement_source_review_20261018.json)摘要`6ef4fd6a24b907eadb638ebf49a12b6e5f4fa053b4ee92dcfc130fb6594d7f28`；[审核及测试依据](../../reports/moneyflow_history_supplement_source_review_audit_20261018.json)确认相对旧清单仅本次补录入口/control及外部复权CLI变化，新增本域源码审核模块，其他资金流实际依赖保持。91项隔离/合同测试通过，123.98秒，比120秒目标多3.98秒；完整真实文件/SQLite恢复测试与重复本地源码检查产生该耗时，未请求正式资源或人为等待，不因这4秒差异扩展业务优化范围。最后增加已存审核记录丢失/换版本/缺显式传入和“记录保存后state尚未绑定”的针对性断言，12项复验4.44秒通过。原受保护静态113项、默认及致命Ruff通过；不再重跑无关全量回归。静态启动器首次在外层沙箱内无法启动macOS sandbox-exec，随后经工具提权按原启动器执行通过，未更改隔离规则。

正式依次执行临时脚本`resume-review`、`complete`、`audit`；源码审核摘要已作为脚本字面值固定，校验完整新依赖集合，原数据计划及候选摘要仍是§71.14中的原值。`resume-review`仅保存本操作计费/审计证据，实际文件和原生记录不写；逐日期原生基线及样本准确记录由随后complete入口在写入前验证。complete成功后在原state记录最终32次查询的预留，正式累计计数加预留不得超过400；最终audit在独立进程消费这32次，只读查询和实际文件校验，不重复第一轮原生查询或开关查询，不更改state。审计开始在临时证据目录留标记，若中断不盲目重新消费整个32次预算，先核对已保留证据再决定恢复。当前尚未宣称剩余6项已正式补齐。

### 71.16 原7项正式修复及验收收尾（2026-10-18 02:36）

上述修正及原操作续跑已按顺序完成。源码审核记录实际保存至原父目录`source-review.json`，state绑定审核摘要`6ef4fd6a24b907eadb638ebf49a12b6e5f4fa053b4ee92dcfc130fb6594d7f28`，旧计划和候选仍分别是`e698725123f1d974d8c35672c5560f101ae44fe64680c2a6875d89c4cdcc9bee`、`be18a6763c8c2eaf1e3acd205ffd4e88e6b9d1c2f5e73b4fa6522cc9e5807eb5`。源码差异没有通过改写旧计划、修改原生身份或重新导出来消除。

`resume-review`保存当前文件及来源证明校验结果、更新器状态和活动任务查询，父读取188→190；正式complete按原候选接续，最终7项accepted，父读取190→366，14物化/14检查/6新增分区。没有新COPY/metadata或第8个日期。实际两层分别16923行，每层净增加14111行；逐项行数见方案§76.13。DC两层5955行，其中原2812行保留、新3143行与Prod候选一致。最终报告为[独立验收结果](../../reports/moneyflow_history_supplement_completion_20261018.json)，包含全部14文件路径/摘要、旧DC原生身份、准确检查与恢复状态及重放结果。

最终独立进程对实际14文件执行完整schema/日期/键/行数/转换SQL，逐份hash与原已批准候选一致；通过只读重放内的28次原生查询核对14对物化/检查准确绑定，通过一次原生开关快照核对14个原RUNNING状态；额外两次指定storage_id读取证明旧DC物化7453633/7453634保留，一次`DynamicPartitionsTable`精确七对(name,date)、LIMIT8的集合查询确认全部分区存在。共32次，沿用complete末尾在state保存的预留，不以新Control从零预算隐去读取。执行366＋最终32＝398≤400；原state中`counts.reads=366`和`final_audit_reserved_reads=32`分别保留，报告明确两者合计。审计及重放没有修改state、文件、分区、事件、开关或cursor，返回`complete/accepted=7/replay=True/writes=0`，审计前后state摘要一致。

开发约束对账：相关依赖变化由新源码闭包和显式审核摘要拒绝；原计划/候选/7项范围由原validate和审核父身份共同约束；DC旧值由原独立SQL证明及最终候选摘要约束；正式文件用原发布协议逐文件原子提升，原生记录用既有准确绑定验收；暂停恢复与计费沿同一父state，不新增配置、定义或跨子系统依赖。CodeGraph explore/impact和实际AST/源码核对已记录于§71.15，未发现需要人工确认的调用或业务边界。静态/隔离测试与真实正式验收分别列证，未将原测试通过当成数据补齐。

本次补缺已完成，不再领取正式写入；原源端缺口、早期覆盖不足、DC已有字段修订与未来交易日运行验证不属于这7项修复。源码、文档及报告随后已按本任务清单提交`cd89b4b04`；该次操作没有推送、reload、重启、安装依赖或改动其他任务源码。

自动更新开关次数另作实际对账：§71.7的28次stop/start是正常候选、发布两轮的设计数；本次样本完成后因共享代码变化安全恢复、经批准续跑再暂停/恢复，实际共三轮，各42次stop和start，全部只涉及原14项，最终状态仍与执行前一致。这额外一轮已由§71.14.2的安全收尾和§71.15的批准续跑覆盖，读取开销包含在上述398次内，不增加业务job、来源请求或重复事件。


## 72. 后台服务停止及收尾审计（2026-10-18）

### 72.1 操作设计与审核

对应原方案§77。目标仅停止已识别的后台DG并整理现有文档；辅助代码只读审计。操作依据为进程父子关系、安装的`dg dev`说明及正式instance只读活动任务统计（全部活动状态0项）。停止对象为主进程81192和已确认的子进程81219/81243/81244/46319/48671；先TERM主进程，最多等待45秒，必要时仅TERM确认残留的原子进程，再核对进程和127.0.0.1:3000监听。不发sensor mutation、不更新数据库或Lake、不终止数据库服务、不重启；停止期间网页与自动调度均不可用，持久化开关保持原状态。中断后重新只读识别原进程再继续，不盲目复用PID，不扩大范围。

代码审计范围为本需求的history、supplement、continuation、运行时请求/检查及相关测试和临时执行脚本，核对真实入口、依赖、固定历史日期及复用范围。结果写回本节；不删除代码、测试、checkpoint或报告。本地源码审计不访问业务明细，文档修改不影响架构边界、API或调度规则；只做必要文档检查，不重复完整数据验收。

### 72.2 本次停止结果与文档处理

只读查询正式instance的全部QUEUED/NOT_STARTED/STARTING/STARTED/CANCELING状态，计数均为0；未读取业务明细。向已核对的主进程81192发送TERM后，网页81243、调度81244及代码进程81219/46319/48671均已退出；两轮进程核验及端口核验确认原启动组无残留、TCP3000无监听。未发KILL，未操作数据库进程、sensor开关、游标或业务数据，未重新启动。后续由管理员手动启动；已保存的21个启用状态不会因停止进程而改为STOPPED。

本次仅整理原方案、本文和P0合同的状态说明：用实际提交`78b444d53`/`cd89b4b04`纠正尚未提交描述，用§71.16纠正文首仍称补缺未开发/未执行的描述，初始影响面补齐moneyflow已完成登记事实。长篇重复的文首进度改为最终章节导航，详细阶段记录仍在原节；旧JSON和报告生成时的未提交字段保留为历史。P5至少3个不同真实自动采集交易日仍为0/3，验收项目沿§70.29.6，不用手动任务或休市SKIP替代。当前没有获批范围内的剩余补缺或开发项。

### 72.3 辅助代码审计结果（只审计，未删除）

**依据与范围。** CodeGraph explore覆盖supplement、continuation、history入口，impact核对`apply_moneyflow_history_supplement`与`report_moneyflow_history_events`；同名audit结果混入其他模块，因此另读当前具体实现。AST核对orchestrator当前src和tests的绝对import：相关辅助代码46模块（历史31、补缺6、接续9），32个测试文件直接引用；辅助代码集合以外的src未发现显式导入它们。此结果不代表启动时完全不加载：`definitions.py`使用`load_from_defs_folder`，现有安装版`components/core/decl.py`会遍历defs目录并导入Python模块，bootstrap不在忽略名单内。未启动DG或为本次审计加载整套Definitions，不能把“没有业务调用”说成“没有加载成本”。本次没有实测启动耗时，不把存在导入直接定性为性能故障。

| 代码 | 当前真实用途/限制 | 审计建议 |
| --- | --- | --- |
| `defs/source_readiness/moneyflow_transport.py`、`moneyflow_request_worker.py` | `moneyflow.py`和`moneyflow_daily.py`实际调用，用于每次日更请求、取消和超时回收 | 保留；不是一次性恢复脚本 |
| `defs/io/moneyflow_*`、assets/checks/sensors、asset_guards/run_contracts | 日更使用候选校验、Raw/Silver发布、源修订判断和对应检查 | 保留，不随历史接入完成清理 |
| 31个历史导入/登记模块中的共用能力 | 按日期Prod读取、候选生成与逐文件恢复、正式读回；补缺仍导入plan/metadata/source/receive/candidates/event_plan等，单表入口也有对应测试 | 保留为明确的手动历史维护能力；未发现旧代码导出路线需要再删除，不因首次全量完成整批删除 |
| `defs/bootstrap/moneyflow_history_supplement*.py`共6文件 | control.SCOPE写死原7项日期与行数；主入口仅支持该范围，完成后只读重放仍用这组模块；没有新日期维护入口 | 原7项已结束，可列入整组清理审核；当前仍可读回原操作，不能声称可直接用于任意未来补缺 |
| `moneyflow_continuation_cli.py`和`moneyflow_continuation/` | plan/inspect/apply支持七表截止2026-09-30之后、每次最多49项的显式日期；CLI仍暴露audit，其他模块相互调用 | 保留手动接续能力；不把整个目录当作一次性代码删除 |
| `moneyflow_continuation/acceptance.py` | DAYS固定2026-10-08～16的7个交易日，只验原49项，并要求两次原恢复记录 | 一次性验收部分，可列入清理审核；删除前同步CLI的audit子命令、其分支和相关测试，属于入口行为变更，须明确批准 |
| `moneyflow_continuation/recovery.py`中的Raw恢复部分 | `validate_collection_descriptor`固定moneyflow/2026-10-13及失败run `ca3d12ad-717e-4291-a87f-6c2a3d37204a`，并要求原47项；execution/state/plan/submission/acceptance仍引用本模块 | 一次性Raw恢复部分可列入清理审核；不能删整个文件，Silver恢复与其他调用须分别保留或迁移 |
| 32个直接消费者测试文件及其他日更回归 | 测试共用历史能力、维护入口、错误拒绝及真实文件处理 | 保留；未来能力正式退出时再同步删除对应专用测试，不能以“只被测试引用”为理由直接删除 |
| `/private/tmp/moneyflow-supplement-execute-20261018.py`与`/private/tmp/moneyflow-sensor-activation-20261017/activate.py` | 本轮补缺/启用临时执行脚本；不是Git内维护入口，后续日更不调用它们 | 不再用于新日期；报告和原操作证明保留，本次未删除临时文件 |
| `reports/moneyflow_p5_exception_evidence_20261018/audit_source.py.txt` | 归档只读审计原文，非可执行入口 | 保留证据，不当作运行时死代码 |

6个补缺文件完整名单：`moneyflow_history_supplement.py`、`moneyflow_history_supplement_code.py`、`moneyflow_history_supplement_control.py`、`moneyflow_history_supplement_events.py`、`moneyflow_history_supplement_files.py`、`moneyflow_history_supplement_sensors.py`。其依赖不是6个相互独立的文件：主入口调用后五者，control依赖code，events/files/sensors依赖control，主入口及code有专用测试。删除前必须决定是否保留原操作只读重放能力，之后同步处理调用与测试，不能只删主入口或把固定日期改成任意日期来假装通用化。

旧`moneyflow_history_export.py`和`moneyflow_history_csv.py`当前源码中均不存在；spool仅见禁止旧路线的回归用例名。`moneyflow_history_plan.moneyflow_history_export_sql`现按plan内明确日期生成SQL，仍被`MoneyflowHistoryCopyRequest.sql`调用，不属于旧按代码导出残留。未发现需要立即删除才能继续日更的中间代码；可清理项的确认和实施不包含在本次审计内。任何后续清理先补原方案/本LLD、列清入口变化和最小回归，再获删除/入口调整授权；不得删正式候选、checkpoint、原失败记录或证据来代替清理代码。

### 72.4 本轮检查及交付边界

仓库文档检查`python3 scripts/check_docs_integrity.py`通过；它只扫描根docs，不能代替本次lake_console文档核验，故另外核对这三份资金流文档的全部本地链接（识别已有`:行号`写法），目标文件均存在。三文件`git diff --check`通过。没有修改业务代码，未重复运行数据/网络或完整回归测试，未把本地AST审计当成运行验收。仅三份文档有本轮差异，其他任务工作区保持；本轮未提交或推送。管理员手动启动后继续§70.29.6的真实交易日验收；辅助代码删除只作为审计建议，尚未实施。


## 73. 已完成历史操作的专用代码清退LLD（2026-10-18，已实施并完成本节验收）

> §73.1～14保留设计交付时范围和状态；实施授权、命令纠正与实际结果见§73.15～19。当前入口已清退，不能从设计段中的旧路径恢复执行。

### 73.1 目标、依据及权限

对应原方案§78，接续§72.3的审计。本轮是设计交付，不进入源码/测试修改或正式执行。目标是删除已经完成、范围写死、后续日更不会调用的专用能力，同时明确维护入口和通用检查如何保留；不能靠“看起来没用”删文件，也不把它们改成一个新通用平台。

设计时HEAD为`b476f1bccf53e363815ed5566df1b56f16bca60a`；下表7个待删和5个待改源码相对HEAD无差异。代码行号指此时版本，实施以函数/类名定位，不能按旧行号机械删行。CodeGraph explore分析Raw恢复/49项验收，impact分析`validate_collection_descriptor`、`collection_evidence`；索引未完整追到别名调用，另用当前src/tests的AST import及仓库Python/shell/TOML搜索补齐。没有读取业务明细、重新跑旧操作或连接Tushare来制定本设计。

正式操作依据：原7项已全部accepted、最终读回通过且重放writes=0，见[补缺完成报告](../../reports/moneyflow_history_supplement_completion_20261018.json)；原49项及旧父失败保留见§70.27.7和对应[正式收尾报告](../../reports/moneyflow_p4_continuation_recovery_20261017/formal_recovery/closeout.json)。本设计不撤回这些历史结果，但清退后不再承诺用现行代码重放已退出的专用入口。

需确认的实施范围是：下述源码/测试删除、CLI audit退出、清单format=2和旧格式退出、原操作专用重放退出、两个临时脚本删除。管理员只要求编写LLD，不视为这些删除和入口变化已经获准。不得顺带修改受保护测试启动器、正式服务、配置、数据或其他需求源码。

### 73.2 保留能力与不会改动的对象

| 必须保留 | 当前代码依据 | 本次约束 |
| --- | --- | --- |
| 七表独立Raw/Silver日更 | `defs/assets/moneyflow*.py`、`defs/jobs/moneyflow*.py`、`defs/sensors/moneyflow*_sensor.py`及update_selection | 不改资产/任务/21个sensor身份、22:00登记、最近10交易日、请求字段和分页 |
| 请求取消/超时/真实子进程回收 | `defs/source_readiness/moneyflow.py`、`moneyflow_daily.py`→`moneyflow_transport.py`→`moneyflow_request_worker.py` | 全部保留；不能因旧Raw恢复退出而删除日更请求保护 |
| 发布、行数下降与文件/检查判断 | `defs/io/moneyflow_*`、`defs/checks/moneyflow*.py`、`defs/asset_guards/moneyflow_delivery_readiness.py`及moneyflow_row_count | 全部保留；文件摘要、实际物化/检查对应和Raw→Silver来源绑定不变 |
| 按日期Prod历史维护与事件登记 | `defs/bootstrap/`下其余31个moneyflow模块、`daily_basic_event_instance.py` | 保留原字段、精确日期、候选校验和逐文件恢复；不把source/receive/plan等共用代码随补缺模块删掉 |
| 普通手动接续 | CLI的plan/inspect/apply，continuation的contract/plan/state/execution/submission | 范围仍七表、2026-09-30之后、一次≤49项；不新增任意目标或失败强制重试开关 |
| Silver启动失败的受控恢复 | recovery的`ACTION="silver_reexecution"`、`validate_descriptor/event_facts/validate_failure/worker_absent` | 保留原全部业务未执行证明、父子任务关系、Raw摘要绑定、只提交一次及失败即停止 |
| 源码/运行环境检查 | state的`source_inventory/dependency_files/verification/guard/runtime` | 原文件集合/内容/日历/配置/加载/并发/剩余空间检查保留，不为让旧清单继续使用而过滤删除文件 |

特别说明：`NativeBackend.runtime()`当前要求21个相关sensor实际STOPPED，故手动接续不是在日更已开启时随意运行的入口。保留该条件，不因清退而停sensor、放宽条件或宣称接续命令可直接在当前开关状态执行。

`batch_moneyflow_readiness`判断已保存的字段摘要、物化、准确通过检查和Raw→Silver关系，不导入补缺模块，也不重新调用补缺的源码检查。删除专用生产者不应使已生成数据失效。后续隔离验证须覆盖带`supplement_plan_sha256`附加metadata的runless成功记录仍可ready，错摘要/错检查仍不ready；不改readiness代码来迎合测试。

### 73.3 精确删除清单：7个源码文件

下表路径相对`lake_console/orchestrator/src/orchestrator/`。整文件删除，不搬入legacy、utils、备用目录或报告作为可执行副本；表内函数/类的完整清单附于本节末尾。

| 文件 | 删除原因与调用方处理 |
| --- | --- |
| `defs/bootstrap/moneyflow_history_supplement.py` | prepare/apply限定原7项，原操作已结束；唯一仓内直接调用来自专用测试，随本节删除 |
| `defs/bootstrap/moneyflow_history_supplement_code.py` | AST源码摘要仅服务该补缺；control导入和专用测试一起退出；不能误删state中的通用依赖检查 |
| `defs/bootstrap/moneyflow_history_supplement_control.py` | SCOPE/CUTOFF/LIMITS、Control/Source及路径/账本只服务原7项；其余5模块和专用测试引用同步删除 |
| `defs/bootstrap/moneyflow_history_supplement_events.py` | 原7项的baseline/accepted/register等；只被主入口和专用测试引用，不改已写事件或其他历史登记工具 |
| `defs/bootstrap/moneyflow_history_supplement_files.py` | 原7项候选、旧DC2812行保留合并及发布；只被主入口和专用测试引用，不保留其固定行数/日期变体 |
| `defs/bootstrap/moneyflow_history_supplement_sensors.py` | 原14更新器的本次暂停/恢复协调，只被主入口和专用测试引用；删除代码不操作开关/游标 |
| `moneyflow_continuation/acceptance.py` | DAYS固定7日/49项、45项旧基线和两次旧恢复；调用方为CLI.run的audit分支、专用验收测试、四日演练，分别按§73.5/7处理 |

**整文件退出的代码点（当前行号，仅供定位）：**

| 文件 | 当前函数/类 |
| --- | --- |
| `moneyflow_history_supplement.py` | `_metadata`（68～78）；`prepare_moneyflow_history_supplement`（81～190）；`_readback`（193～214）；`_review_partial`（217～251）；`_candidate_manifest`（254～265）；`_prepare_candidates`（268～356）；`apply_moneyflow_history_supplement`（359～569） |
| `moneyflow_history_supplement_code.py` | `_require`（18～20）；`_module_path`（23～26）；`dependency_paths`（29～72）；`supplement_code_identity`（75～95） |
| `moneyflow_history_supplement_control.py` | `require`（53～55）；`digest`（58～63）；`report_progress`（66～67）；`read_json`（70～75）；`save_json`（78～79）；`code_identity`（82～83）；`validate_code`（86～106）；`target`（109～113）；`file_hash`（116～119）；`child_directory`（122～128）；`root_directory`（131～137）；`validate_plan`（140～204）；`Control`（207～346）：`__init__`, `save`, `check`, `disk`, `charge`, `read`, `intent`；`Source`（349～379）：`__init__`, `_call`, `copy`, `metadata` |
| `moneyflow_history_supplement_events.py` | `metadata`（23～27）；`facts`（30～45）；`valid_check`（48～66）；`baseline`（69～94）；`unchanged_baseline`（97～109）；`_materialization_identity`（112～125）；`accepted`（128～135）；`register`（138～264） |
| `moneyflow_history_supplement_files.py` | `date_plan`（39～45）；`keys`（48～61）；`audit_pair`（64～72）；`candidates`（75～121）；`_difference`（124～128）；`merge_dc`（131～204）；`final_candidates`（207～268）；`publish`（271～325） |
| `moneyflow_history_supplement_sensors.py` | `same_sensor_cursor`（24～53）；`same_sensor_state`（56～64）；`same_sensor_snapshot`（67～70）；`snapshot_body`（73～84）；`Updates`（87～124）：`__init__`, `snapshot`, `set_status`；`transition`（127～172）；`_active_update_run`（175～185）；`idle`（188～196） |
| `acceptance.py` | `acceptance_units`（48～60）；`native_deliveries`（63～193）；`accepted_records`（196～277）；`verify_completed_baseline`（280～311）；`audit`（314～414） |

这些模块常量和import随整文件退出，尤其是SCOPE、CUTOFF、LIMITS、ROOT_MODULES、START/STOP/FIELDS/NAMES及验收DAYS。不从中抽取新的共享模块，也不保留为应付旧调用的空函数。其他31个历史模块及常量不在删除范围。

### 73.4 recovery.py逐函数清退与保留

路径`src/orchestrator/moneyflow_continuation/recovery.py`，不能删除整文件。

| 代码点 | 当前行号 | 目标行为 |
| --- | ---: | --- |
| `RAW_ACTION` | 17 | 删除；不再存在raw_reexecution动作 |
| `RECOVERY_ACTIONS` | 18 | 精确改为`frozenset({ACTION})`，保留ACTION和REEXECUTE原值 |
| `action_layer` | 22 | 只将ACTION映射为silver；register/raw/silver原样；对其他动作明确拒绝，不能把raw_reexecution当普通层传下去 |
| `descriptor` | 26 | layer=raw恒返回None，layer=silver才查launch_recovery；其他layer拒绝。移除collection_recovery选择和读取 |
| `recovery_actions` | 31 | 仅在当前unit有Silver恢复描述时返回`(ACTION,)`，否则空tuple；不枚举RAW_ACTION |
| `validate_collection_descriptor` | 37～70 | 整函数删除，原日期、失败UUID、47项限制退出 |
| `collection_evidence_path`、`collection_evidence` | 73～101 | 整函数删除；仅为旧Raw读取路径和旧sleep_fn失败证据，不改变通用safe_path/read_json |
| `validate_collection_failure` | 334～424 | 整函数删除，含旧源码行91、sleep_fn错误及原60条事件核验 |
| `validate_collection_candidate` | 427～489 | 整函数删除，含5574条/20列、3页及旧receipt校验/`_collection_candidate_audit`缓存赋值 |
| `request` | 151 | 保留Silver父任务重执行请求；开头明确要求描述layer=silver、匹配unit且Raw摘要一致。任何Raw描述都拒绝，不能只删if后留下不校验的分支 |
| `effective_runs` | 245～331 | 先明确只接受silver；保留父FAILURE、根关系、旧请求/响应、Raw摘要、事件序列、worker退出、无父候选、子关系及send_intent校验。删除所有Raw else、collection验证、Raw还要求Silver目标不存在的分支；action固定ACTION，保留返回的旧父失败说明 |
| `validate_descriptor/matches/event_facts/validate_failure/worker_absent` | 104～148、158～242 | 保留原语义及反例；Silver父失败后的已有文件、活动worker或业务执行事件仍必须拒绝 |

删除Raw专用函数后，移除未用的`REPO`导入；POLICY、file_hash、read_json、safe_path、os/re/UUID仍用于Silver，不误删。直接给request/effective_runs传Raw描述的负向用例必须在任何父任务读取或HTTP提交前失败；仅删除入口但底层还能执行不算清退完成。

### 73.5 CLI与清单格式：同步退出旧入口

只改`src/orchestrator/moneyflow_continuation_cli.py`和`moneyflow_continuation/plan.py`，不新增CLI、兼容参数或自动转换脚本。

**CLI.parser（24～43）。** 删除audit子parser及其三个参数；plan/inspect/apply现有参数保持。`audit`应由argparse以退出码2拒绝，发生在main打开instance之前；help中不再出现audit。不得保留同名命令打印“已退出”后返回成功。

**CLI.run（46～134）。** scope字段集合只允许必需`units/verification`和可选`launch_recovery`；含collection_recovery（包括None）按scope_fields拒绝，早于calendar、verification、snapshot和输出写入。make_plan实参去掉最后的collection_recovery。计划文件校验仅apply要求摘要，inspect仍按原语义读计划；原`args.mode in {"apply","audit"}`改为apply，整段acceptance导入/audit/report写入删除。保留plan/inspect/apply返回与错误处理。main不新增新后端、不放宽只读instance或正式操作授权。

**plan.make_plan（114～180）。** 删除参数`collection_recovery`、父清单继承分支、47项完整父范围要求及输出键；`format`固定输出2。保留launch_recovery继承/不允许改父描述、root_units和parent_sha256约束、日期/49项上限/时区及到期逻辑。

**plan.validate_plan（183起）。** 首先要求format=2和mode=plan；然后明确禁止出现collection_recovery键（含None），保留现行其他键语义，不趁清退扩展清单契约。只导入并调用validate_descriptor校验launch_recovery，不再导入Raw校验函数。旧format=1全部按plan_format拒绝；format=2夹带旧键按scope_fields拒绝。不从旧清单自动删字段或修改格式号，不把旧父清单当新计划生成器的合法输入。

**使用边界。** 原旧操作的清单、账本、候选、来源证明与报告保留原字节；不做原地迁移、不重置预算、不自动继续旧47/49项。新格式计划只能基于清退后的代码/依赖和经确认的日期重新生成、重新审核授权。state.verification仍会因源码文件集合/依赖变化拒绝旧证明，这是应有行为，不能为复用旧hash而忽略已删除文件。CLI已有inspect能核对新格式的精确清单，但不是原49项固定验收的等价替代，不声称输出同样报告。

### 73.6 状态、执行和账本中Raw分支的清退

| 文件及函数 | 必须删除/修改 | 必须保留 |
| --- | --- | --- |
| `execution.py` imports、`apply`（157～299） | 移除RAW_ACTION import；删除两处phase映射的`RAW_ACTION: "silver"`项 | ACTION映射、register→raw→silver、观察已有任务、停止后不领新任务、预算累计、进度、失败停止整批和不自动取消后台job |
| `state.py` recovery imports（71～82） | 删除RAW_ACTION、collection_evidence等Raw专用导入，保留仍在调用的Silver/共用函数 | 不动ReadMeter、HTTP超时、来源依赖/环境检查与物理审计 |
| `NativeBackend.disk_budget`（535～618） | 删除“旧Raw receipt只有collecting而无elapsed_ms，按300秒计入”的整个特殊分支；所有实际Raw receipt统一按原正常分支校验elapsed_ms | 仍要求数值非负且小于MONEYFLOW_MAX_ELAPSED_SECONDS、累计Raw活动时间、文件数/字节/剩余空间限制；缺elapsed_ms不当0、不能忽略损坏receipt |
| `NativeBackend._unit_snapshot`（803～880） | recovery只可能来自Silver，action改为`ACTION if recovery else layer`；删除Raw恢复选择路径 | Raw失败仍被next_action阻断；Silver的ready/摘要、effective_runs和保留父失败说明；已拥有活动任务观察与准确文件/check绑定 |
| `NativeBackend.reconcile`（676～719） | RECOVERY_ACTIONS现在仅Silver；保留共用调用结构，在恢复分支显式确认silver/Raw摘要，不保留Raw分叉 | 原普通分区/任务唯一性检查、请求身份校验、丢响应只读对账、不盲目重发 |

`submission.py`不改源码：Journal.action_dir/body/size及submit_once消费RECOVERY_ACTIONS、descriptor和recovery_actions，集合缩为Silver后自然拒绝Raw动作。必须用测试证明`journal.read/prepare/submit_once(...,"raw_reexecution",...)`按journal_scope拒绝，且尚未创建动作目录、消耗预算、调用guard/reconcile/mutate。不能给它加旧动作兜底。`contract.py`不改，POLICY的49项/请求/内存/空间/轮询上限保持；`state.source_inventory/dependency_files/verification/guard/runtime`也不改现行比较规则。

### 73.7 测试逐文件处理：退出专用检查，保留通用检查

路径均相对`lake_console/orchestrator/tests/`。删除专用能力的测试是随能力正式退出，不是为了让剩余实现过测；历史JUnit/日志和用例身份保持为原版本证据，不能把删除后数量减少写成原全部用例仍通过。

| 文件 | 精确处理 |
| --- | --- |
| `test_moneyflow_history_supplement.py` | 整文件删除；其prepare/apply、旧2812行合并、14开关协调、源码重新审核均属于退出的7项专用实现；不删除共用历史/发布/日更相关测试 |
| `test_moneyflow_history_supplement_code.py` | 整文件删除；当前无其他生产消费者，不把专用AST扫描器迁入共享层 |
| `test_moneyflow_collection_recovery.py` | 整文件删除，含full_parent/setup/RawRecoveryNative、固定失败及5574行夹具；先移除四日演练和acceptance测试对它的导入 |
| `test_moneyflow_continuation_acceptance.py` | 删除固定49项的bundle及其余专用测试；先把`test_unknown_unit_is_not_clean_absence_or_a_write_permission`迁到execution测试。该例只用state.snapshot和unit_decisions，不依赖acceptance，不应跟着退出 |
| `test_moneyflow_continuation_execution.py` | 增加上述通用unknown反例，保持其独立字面snapshot/error断言；原停止/续跑/预算/49项控制器等测试保留。这里49项是数量上限测试，不是原49个特定日期验收，不删除 |
| `test_moneyflow_continuation_cli.py` | 保留危险参数拒绝和安装版GraphQL schema测试；增加audit解析拒绝、help只列三命令、旧scope键拒绝且fake后端调用0次、旧格式文件不能进入run分支、apply摘要要求仍在 |
| `test_moneyflow_continuation_plan.py` | plan_for自然生成format=2；增加输出无collection_recovery、format1/旧键含None拒绝、旧parent拒绝；原七表字面合同/日期/49项/父范围和Silver占位参数检查保留 |
| `test_moneyflow_continuation_state.py` | 增加普通Raw缺elapsed_ms或非数字仍拒绝、不出现原collecting特例；Raw失败仍阻断；补充runless成功metadata附带supplement_plan_sha256时仍ready及错hash/check拒绝，使用真实临时文件/SQLite，不导入待删模块 |
| `test_moneyflow_continuation_four_days.py` | 保留一个四日真实临时Raw/Silver job演练，按下述说明改写；删除对collection_recovery/acceptance的导入、旧失败父创建、旧验证monkeypatch和旧5574行假设 |
| 新增`test_moneyflow_code_retirement.py` | 本需求清退的静态/局部调用检查：7源码/4专用测试路径确实不存在、src/tests无旧模块导入和动态模块字符串、Raw专用声明/调用消失、动作集合只有ACTION；构造一个旧导入和一份恢复RAW_ACTION声明的小临时源码证明扫描能抓住反例。报告文本/文档/当前负向字面输入不当残留 |

**四日演练的实现口径。** 保留原测试函数`test_four_day_native_files_lost_response_restart_and_zero_repeat`，日期用测试自己的字面四日`2026-10-13/14/15/16`；测试日期是可人工理解的例子，不是生产范围限制。使用原`support.env`、`support.sample(day=...)`、`support.pages`和LocalJobsBackend；原2026-10-08/09/12三份各3行基线继续通过`seed_moneyflow_baseline`构造，不调用退出的setup/full_parent。

移除ReexecutionJobsBackend，改为LocalJobsBackend的局部测试子类：保留每次guard计入原22次模拟读取；mutate先执行super，只有第一次普通Raw的LAUNCH在真实临时job成功后主动丢响应一次，其余返回正常。不拦截REEXECUTE、不创建失败父或重执行子任务、不绕过恢复验证。先按submit_once提交首日register，再提交Raw并确认丢响应；之后以原Journal根先运行一次apply完成，再重建后端并运行一次apply验证进程重新接回同一本地记录。重建后复用同一实例/Lake/Journal，不清空持久记录；重建前保存旧后端posts数量和来源calls，重建后的新后端posts必须为0，两次合计仍为12，不能拿新对象计数清零冒充全程没有提交。来源calls仍累计，第二次不能新增请求。

独立预期为：4个分区、8个SUCCESS任务、8份新增正式模拟文件、8个对应通过检查（不把前置三日基线算在内）、每文件3行、8次假源请求、12次mutation=4注册+4Raw+4Silver；首日Raw只有send_intent、没有response但可从原生成功事实接回，重复运行新增mutation/源请求/文件变化均0。原11次提交/9个run/1个失败父的预期退出。直接用`backend.snapshots`的proof、SQLite真实记录、receipt和文件摘要核对结果，删除acceptance.accepted_records/Path映射；不重新写一个49项验收函数。读取预算仍≤40/动作、未因异常重置，record_property清楚标明假源/假时钟/HTTP适配替代及新的12/8计数。

**保留且必须复验的现有文件。** `test_moneyflow_continuation_recovery.py`保持Silver恢复反例及原合法请求schema检查；submission测试保持双进程互斥、丢响应、退出重连、预算不重置；integration测试保留七表各1日真实临时job/check/Parquet；七表definitions/sensor和共用history/candidates/events测试不随专用模块清退删除。受保护启动器的113项固定清单不含本节待删测试，当前无需改启动器或数量阈值。

### 73.8 完成结果、报告及临时脚本如何保留

1. `lake_console/reports/moneyflow_history_supplement_*.json`、P4正式恢复目录、P5异常证据README/JSON/XML/log及`audit_source.py.txt`全部保留原字节。归档中的旧路径、SHA、旧用例数是当时事实，不能替换成清退后代码或重新生成报告掩盖已删文件。
2. 在本LLD和原方案标注：清退后查看历史报告和Git中的`cd89b4b04`及当时恢复代码；这些历史代码只用于阅读，不恢复到现行src或对正式环境执行。已关闭专用操作不再提供当前代码的重放入口；若以后发现这些历史日期数据变化，先按新事实重新设计，不用恢复旧脚本绕过现行检查。
3. state.verification及P5归档审计原文若引用清退前文件集合，旧字节核验脚本将不能在现行树原样跑通；这是版本变化，不能继续引用“334份当前文件已核验”或篡改旧名单。P5后续依据清退后代码、现有真实读回和新的交易日证据验收，不能把已退audit当未来3日验收器。本次不开发新的P5验收平台。
4. 以下两个临时文件可随源码清退最后退出，**只删这两个文件本身**：`/private/tmp/moneyflow-supplement-execute-20261018.py`、`/private/tmp/moneyflow-sensor-activation-20261017/activate.py`。实施前确认不是symlink、内容仍是本次脚本、没有进程在执行，记录SHA256和原操作/报告对应；有变化或缺少身份依据则先停，不用模糊通配符删目录。已不存在则记“原文件已不在”，不能创建空文件再删。
设计时两个临时脚本的SHA256如下；实施时字节不同则不删除，先核对变更原因，不执行脚本来判断身份。

| 文件 | 当前SHA256 |
| --- | --- |
| `/private/tmp/moneyflow-supplement-execute-20261018.py` | `787e2838bc527ecb7f16b25372e930c4d1797de5c11f75696e9a7e8496e9cb0b` |
| `/private/tmp/moneyflow-sensor-activation-20261017/activate.py` | `46c426f9dac2f98b5466ad6a6f9328e5e4b7a3ee57a3ae5834b3a6b84c914d5b` |

5. 正式Lake/staging、原操作的plan/state/candidates/source-review/proof/receipt、writer锁、旧父/子任务、动态分区、物化和check全部保留。不删除临时脚本所在父目录，不清理其他/tmp内容、依赖环境、`.venv`或venv.bak，不执行Kopia或重新发布。

### 73.9 源码实施顺序、共享工作区及中断处理

本轮仅编写本节；以下步骤均为获确认后的实施清单。

1. **先核对再开工。** 仍在dev-interface；读取本节精确名单的Git差异和源文件版本，确认无他人改动。复用已归档7项/49项完成事实；补缺仅核对`/Volumes/datasource/data_lake_staging/moneyflow/history-supplement-20261018/supplement/state.json`（≤1MiB）的stage=complete及7个item全部accepted。49项接续没有集中state.json，不能发明一个状态文件；用closeout.complete、49项零变化重放和原根摘要`79c34e4ed75be094554311d6b46d29f5be11ae2d1310303a85f5f32dc39628d0`，再结合本次进程/已有executor锁的只读占用核对确认未在续跑，不重新扫描573份记录。锁核验不新建锁文件、不覆盖锁内容。读取正式业务文件/明细0，staging状态最多1文件；状态缺失、未完成、锁被持有或有原操作进程时先停止，不清退它的恢复代码。
2. **确认不会被DG边改边加载。** 只读检查DG进程及是否有本次CLI/临时执行脚本在运行；前次停止记录不代表此时仍停着。管理员已启动时，不擅自再杀；先取得本次维护停止许可，确认退出后才删改。无临时worktree、分支或目录替身。修改期间不启动DG，不reload，不测试正式端口。
3. **记录保留基线。** 从当前源码/声明提取七表14资产、14任务、21sensor、14阻断检查的准确名字、分区、字段、路径和调度配置；固定本次明确名单的源码/测试及保留报告摘要到/private/tmp审计文件，不复制业务文件。已知非本任务脏文件（如catalog）保留，比较同一审计前后字节，不假定它等于HEAD。
4. **迁移仍有效的检查。** 先迁移unknown用例、改写四日演练并准备CLI/清单/Raw拒绝及readiness反例。此时可暂时有失败测试，不能以skip或mock消除待退入口的真实调用；不把中途状态提交/启动。
5. **一次完成源码与测试。** 按§73.4～6更新CLI、plan、recovery、state、execution，同批删除7源码和4专用测试；submission/contract/通用历史和日更源码不动。消除全部实际调用后再运行测试收集，不在源码内留兼容路径。
6. **验收和对账。** 按§73.10～12执行，失败只修改本节已列路径；需要扩范围或发现新消费者则先补两文档审核。全部通过后写明每项删除、保留检查和实际数量，不提前启动服务。
7. **最后退出临时脚本。** 在源码验收通过、归档证据对应确认且无脚本进程后，精确删除两个临时文件；再做一次静态引用与diff检查。此动作不授权删任何目录或数据。

中断时保留已改源码及测试和审计记录，不接触数据；恢复前核对实际已改名单及内容，再继续未完成步骤。中途因导入失败不能启动DG。若整体撤回，只从已记录的Git版本精确恢复本次代码差异；不能执行整仓git reset/clean或覆盖无关脏文件。本轮之前已有三份文档整理未提交，保留其内容，不用HEAD整文件覆盖文档。Git提交仅在管理员要求时白名单提交；恢复历史源码也不是获准恢复正式写入入口。

### 73.10 最小验证命令及成本

所有Python测试在`/Users/congming/github/goldenshare/lake_console/orchestrator`，用现有`.venv/bin/python3 -B`，不uv sync、不安装、无正式凭据。测试资源全部来自临时目录和SQLite，来源为已标注的假源/本地进程；不得指向正式DAGSTER_HOME、Lake、数据库、3000或Tushare。

**第一组：静态/局部回归。** 一次执行，不每改一行重跑整组：

```bash
.venv/bin/python3 -B -m pytest -q tests/test_moneyflow_code_retirement.py tests/test_moneyflow_continuation_cli.py tests/test_moneyflow_continuation_plan.py tests/test_moneyflow_continuation_state.py tests/test_moneyflow_continuation_submission.py tests/test_moneyflow_continuation_execution.py tests/test_moneyflow_continuation_recovery.py
```

**第二组：最小真实临时文件与任务。**

```bash
.venv/bin/python3 -B -m pytest -q tests/test_moneyflow_continuation_integration.py tests/test_moneyflow_continuation_four_days.py tests/test_moneyflow_history_candidates.py::test_multiple_explicit_dates_generated_without_spool tests/test_moneyflow_mkt_dc_events.py::test_native_registration_readiness_and_idempotent_replay --basetemp=/private/tmp/moneyflow-retirement-integration-full-20261018
```

上述文件还包含本地HTTP断响应等合同测试；必须使用支持本机回环的工具权限运行，HTTP只在127.0.0.1随机端口、真实来源请求0。历史事件SQLite只能放在上述/private/tmp临时根。首次命令遗漏的实际纠正与结果见§73.17。

七表integration合计7个日期/数据集单元，四日演练4个；这两组共26次假源调用（18+8），对真实源请求0，新增临时文件/任务只按小样本运行；四日最大每层12条，七表integration的moneyflow_mkt_dc/ind_ths/cnt_ths各1、ind_dc/dc/ths/moneyflow各3行，每层共15条。候选与历史登记用既有有界小夹具，不拉历史或全市场；日志只写/private/tmp。fixture先从真实字段合同与现有来源定义样本独立核对，预期不要调用待测统计函数来生成。

**第三组：原受保护静态检查及现有catalog治理。** 不改启动器：

```bash
.venv/bin/python3 -B tests/stock_suspend_confirmed_test_runner.py --scope regression --suite test_run_contract_static_gates.py
.venv/bin/python3 -B tests/stock_suspend_confirmed_test_runner.py --scope regression --suite test_asset_governance_contracts.py
.venv/bin/ruff check --no-cache --select E9,F63,F7,F82 src tests
```

另外对§73.12所列5个改动源码、5个改动测试和1个新测试执行`.venv/bin/ruff check --no-cache <11个精确路径>`默认规则，不把删除路径传给Ruff。七表保留的资产和sensor测试使用已确认存在的以下14文件，不使用可能匹配待删测试的通配符。下方14文件清单是范围，不再作为同一进程完整执行命令；依§73.18逐文件执行、结果保存在临时根外，并及时清理本轮自建测试根，不能再次累计全部SQLite超过128MiB：

```bash
.venv/bin/python3 -B -m pytest -q tests/test_moneyflow_mkt_dc_definitions.py tests/test_moneyflow_ind_ths_definitions.py tests/test_moneyflow_cnt_ths_definitions.py tests/test_moneyflow_ind_dc_definitions.py tests/test_moneyflow_dc_definitions.py tests/test_moneyflow_ths_definitions.py tests/test_moneyflow_definitions.py tests/test_moneyflow_mkt_dc_sensors.py tests/test_moneyflow_ind_ths_sensors.py tests/test_moneyflow_cnt_ths_sensors.py tests/test_moneyflow_ind_dc_sensors.py tests/test_moneyflow_dc_sensors.py tests/test_moneyflow_ths_sensors.py tests/test_moneyflow_sensors.py
```

候选重放测试和事件小样本分别证明保留的history导入/登记入口没被删；不要求重跑全量历史。

**Definitions加载。** 在测试隔离进程中按现有`test_major_index_mins_technical_definitions.py::test_project_definitions_register_exactly_fourteen_assets_and_seventy_checks`使用的`project_defs()`路径加载一次全工程并检查资金流14/14/21/14身份，操作本身不得执行job/sensor或探测正式资源。新retirement测试在临时DAGSTER_HOME、缺省正式凭据已移除、对网络连接和正式路径读写明确拒绝的条件下进行；若现有导入会访问正式资源，停止并说明实际调用，不给它加放行。不为清退运行正式`dg check defs`或新建正式instance。

预算：无真实源请求、无业务SQL、无正式文件/事件/调度写入；局部测试优先≤120秒，总隔离检查目标≤5分钟，临时产物≤128MiB（不含既有解释器），不并行跑持有全局monkeypatch的测试。单组超过120秒先读取已有日志确认阶段，不盲目重跑；超预算不跳过失败，也不扩大到全量数据。CLI/readiness测试的有界读取数单独记录为测试事实，不冒称正式审计。本轮设计只核对命令/路径和代码，不提前记测试通过。

### 73.11 完整验收矩阵

| 要求 | 正向证据 | 必须拒绝的反例 |
| --- | --- | --- |
| 专用源码与调用一并退出 | 7源码/4专用测试不存在，全部其余Python可解析、测试可收集 | 残留import、from包导入、动态旧模块字符串、RAW_ACTION或旧collection函数声明/调用 |
| CLI只保留三命令 | plan/inspect/apply参数和输出路径规则仍有效 | audit/--force等在parser拒绝；旧scope键即使为None也不能被忽略，fake后端0调用 |
| 清单版本变更明确 | make_plan输出format2、无旧字段；Silver父范围及根摘要不变 | format1、旧parent、format2夹带collection_recovery、只改格式号但未更新依赖证明不能执行 |
| 旧Raw动作无法从底层提交 | 普通Raw缺数据可执行原采集动作 | 直接调用旧动作、Raw恢复描述给request/effective_runs、旧失败Raw仍强行跳过；0mutation/0动作目录写入 |
| Silver恢复没被破坏 | 原schema、合法父子任务、丢响应后只读认领、重复0提交 | 父已业务执行、worker未退出、错误Raw摘要、子关系错、第二次失败、模糊状态再发 |
| 正常Raw预算仍严格 | elapsed_ms按原范围累计且跨重启不归零 | 旧collecting receipt缺耗时不得再特殊放行，NULL/非数字/负数/超限均拒绝 |
| 已补数据仍被日更识别 | 临时runless物化/check及附加补缺metadata正常ready | 改文件hash、错check目标、旧Silver Raw摘要、读取错误均不当缺数据重采 |
| 通用unknown检查保留 | 原独立snapshot/error例迁入execution | 存储失败不得返回register/raw/silver或任何提交许可 |
| 日更与历史维护未变 | 七表隔离任务、声明/调度前后相同，日期候选和事件登记小样本通过 | 资产/check改名、sensor/字段/路径变化或bootstrap共用模块缺失 |
| 真实临时多日续接 | 四日8成功任务、12提交、8源请求，重建后端后重复0新增 | 靠旧父替身、acceptance替身、清空Journal或把旧失败改成功凑通过 |
| 历史证据与数据保留 | 明确列出的报告摘要、保护源码及原操作文件前后相同 | 改旧JSON/hash、删候选/checkpoint、重写历史文件、恢复旧可写代码替代清退 |

P5的真实自动交易日证据与本次隔离证据分别记录。以上通过只说明本次清退范围满足设计，不能据此宣布资金流项目整体完成或未来交易日已采集。

### 73.12 本次允许变更的完整文件范围

以下路径相对`lake_console/orchestrator/`；新增/修改/删除必须逐项对账，未列文件不自行扩展。

- **删除7源码：** §73.3所列6个`src/orchestrator/defs/bootstrap/moneyflow_history_supplement*.py`精确文件及`src/orchestrator/moneyflow_continuation/acceptance.py`。
- **修改5源码：** `src/orchestrator/moneyflow_continuation_cli.py`；`src/orchestrator/moneyflow_continuation/plan.py`、`recovery.py`、`state.py`、`execution.py`。
- **删除4测试：** `tests/test_moneyflow_history_supplement.py`、`test_moneyflow_history_supplement_code.py`、`test_moneyflow_collection_recovery.py`、`test_moneyflow_continuation_acceptance.py`。
- **修改5测试：** `tests/test_moneyflow_continuation_cli.py`、`test_moneyflow_continuation_plan.py`、`test_moneyflow_continuation_state.py`、`test_moneyflow_continuation_execution.py`、`test_moneyflow_continuation_four_days.py`。
- **新增1测试：** `tests/test_moneyflow_code_retirement.py`，只检查本次明确退出的代码与保留Definitions/拒绝路径，不扫描磁盘其他数据或增加运行时约束。
- **文档：** 本LLD和原方案回填设计与后续实际验收；不改P0历史证据、不新建平行主方案，不改根docs/README中其他任务内容。
- **仓库外：** §73.8精确2个/private/tmp文件；不在Git提交范围，删除结果单独记录。

合计源码/测试22个路径（11删除、10修改、1新增），另2份原文档、2个仓外临时文件。pyproject.toml、uv.lock、catalog、paths、schema、正式配置、受保护启动器、submission/contract、日更与其余历史模块以及全部已归档报告不在改动范围。

### 73.13 设计审计结论与实施前尚需确认

本设计已补齐上一轮审计没展开的调用：Raw恢复的CLI/plan/state/execution各处分支、receipt耗时特例、四日演练对旧夹具与acceptance的引用、unknown通用用例迁移，以及旧源文件证明在删除后的失效说明。src/tests AST核对的7个待退模块外部消费者已在§73.3/7覆盖，仓库脚本/TOML搜索没有发现其他现行入口；两个临时脚本属于明确仓外调用方。bootstrap会被现行Definitions遍历导入，故专用工具删除仍需隔离加载核验，不能凭没有业务调用就跳过。

没有设计期需要新装依赖、新数据库、新权限或扩大数据修复范围的前提。需要管理员审阅的是§73.1/5/8列明的能力退出和旧入口/清单不再使用；实施前再只读确认工作区、无未完成操作及DG停机条件。若实情与这些前提不同，先说明具体冲突、同步两文档，不临时放宽校验或恢复旧入口。当前仅两份文档写入，任何源码、测试、脚本、服务和正式数据操作均未实施。

### 73.14 本轮设计交付的实际核验

本轮已核对21个现有待删/待改源码测试路径、14个保留definitions/sensor测试文件及3个精确测试函数；新增retirement测试只是设计路径，未创建。两个临时脚本只读记录摘要，未执行/删除。两文档的新章节编号无重复，312处本地链接目标存在；仓库`check_docs_integrity.py`及这两文档`git diff --check`通过。待改源码相对设计基线仍无差异。这里只证明设计依据、路径/命令和文档一致，未运行上述实现回归，未修改源码/测试、未连接正式服务、未操作数据、未提交或推送。下一步是审阅本节明确的清退范围与入口变化，获确认后再按§73.9实施。


### 73.15 提交后实施前审计（2026-10-18 07:36）

管理员已要求提交文档，并在条件满足后推进本设计。三份本需求文档（原方案、LLD、P0历史报告说明）已白名单提交`f06909310`，未推送；没有混入其他任务修改。原§73.1/13/14中的“待审阅、未获实施确认”保留为设计交付时状态，当前为有条件实施已授权，停机条件尚未满足。

逐项只读审核结果：

- 当前仍为dev-interface；7待删源码、5待改源码、4待删测试、5待改测试共21个现有路径相对HEAD无差异，新retirement测试尚不存在，没有本任务路径被他人修改的阻塞。
- 原补缺state文件存在、≤1MiB、stage=complete，7个item全部accepted；只读该精确state，没有重新读取14份Parquet或写状态。
- 原正式接续closeout.complete=true，根摘要与§73.9一致，49项零变化重放已归档；没有重新扫描573份控制记录。原executor及补缺锁未发现进程占用，未创建或改变锁文件。
- 正式instance只读聚合查询当前全部活动状态：QUEUED/NOT_STARTED/STARTING/STARTED/CANCELING均0。此查询仅确认07:36时任务状态，不保证以后不会新增任务，不代替真正停止前复核。
- **当前阻塞为DG已重新启动。** 新主进程52097，父62139；网页52249监听127.0.0.1:3000，调度52250。不能依据§72的旧退出记录认定现在仍停机。管理员前次要求自行手动启动，按§73.9.2须取得这次停止许可后才能在同一工作区删改可能被自动加载的源码；本轮未发送信号、未停sensor、未写运行状态。
- 本地保留对比记录位于`/private/tmp/moneyflow-retirement-baseline-20261018.json`，包含21个目标和806个保留源码/报告/原state的摘要，不复制业务文件。保留摘要用于识别本次误改；若后续他人修改无关源码，应核清归属，不能把无关变化当作本任务需修复的代码或放宽实际依赖检查。

已发出本次停机许可请求，等待管理员回复。当前审计结论为：源码与原操作完成条件已满足，服务运行条件未满足，因此尚未开始代码/测试删除或临时脚本清理。获准停止后，应先再次只读核对活动任务、确认实际PID及其子进程，再正常退出当前这一组DG，保留数据库/Lake/持久化sensor开关；确认原进程和3000监听退出后才按§73.9继续。不重启服务，仍由管理员手动启动。若管理员要求保持运行，则只保留本次审核结果，不以复制工程、改旁路入口或忽略DG加载来继续清退。


### 73.16 获准停止并实施清退

管理员已明确回复“允许停止，继续清退”，覆盖§73的代码/测试清退及此次维护停止。执行前再次核对主进程仍为52097、网页52249、调度52250；正式instance全部活动状态计数0。21个目标与§73.15记录摘要完全相同，原7项state仍complete/全部accepted，无新增本任务源码阻塞。先正常退出本组DG并核实原进程组和3000监听消失，再执行§73.4～12；不修改数据/事件/开关，不重新启动服务。原方案/LLD和实施结果继续在原文回填，历史报告原字节保留。


### 73.17 隔离测试命令补充与首轮结果

清退源码和测试已按§73.4～7改动。第一组168项通过（14.23秒），其中新Definitions加载在禁止网络/正式路径打开条件下完成，14资产/14任务/21sensor/14阻断检查保留；无正式操作。Ruff首次发现两个新测试的嵌套if/导入格式，已仅在允许的测试文件修正；5源码及6个新增/改动测试的默认Ruff、全src/tests致命Ruff通过。

第二组首轮15 passed、1 failed、1 error/12.87秒，不能称全组通过：失败是既有`test_actual_http_response_loss_has_one_post_and_no_automatic_retry`需要在127.0.0.1随机端口启动本地假HTTP，工具沙箱拒绝bind；错误是共用历史事件样本只允许SQLite位于/private/tmp，默认pytest临时路径在/private/var。原§73.10只描述文件内七表样本，漏列其余现有合同用例和该本地回环访问/临时路径要求，这是测试命令设计遗漏，不是可以放宽实现或删除用例的理由。

补充后的执行方式：保留已通过15项（含四日8任务/12提交/8假源调用以及日期候选），只补跑上述HTTP用例及历史事件用例两项，命令加`--basetemp=/private/tmp/moneyflow-retirement-targeted-20261018`；HTTP用例经工具权限升级启动其拥有的127.0.0.1随机端口，1次本地模拟POST、无正式3000/Tushare/DB访问，不改变源码、测试断言或受保护启动器。未来运行第二组完整命令也必须显式该临时根及支持本地回环的权限方式。预算中的真实源请求仍0，本地假HTTP另计1，不把它混为正式接口请求或掩盖首轮未通过情况。


### 73.18 七表回归临时空间的纠正

14个保留definitions/sensor模块在同一pytest进程执行时，每例SQLite/文件夹具一直保留到整轮结束。只读核对发现本任务自建`/private/var/folders/0x/12zkmckd1hb2vfp3w4vb7w480000gn/T/pytest-of-congming/pytest-1855`累计381724KiB，超过§73.10的128MiB预算。已仅向本任务pytest进程74733发INT；原JUnit保存399项完成且无失败/错误/跳过，整轮因主动中断退出1，不能说原完整命令已通过。中断发生在pytest报告钩子时另有stash KeyError，不改生产代码或吞错误来消除它，未完整报告的用例归入待验证。

修正执行方式，不扩大代码范围或提高空间上限：先用同14个精确测试文件`--collect-only -q`取得当前完整用例身份，与原399项XML逐项对账，只认有完整testcase且无failure/error/skipped的记录；然后按文件执行未覆盖用例，每批使用新建/private/tmp独立临时根，结果XML/log保存在该根之外，单批完成后清理本批新建测试目录。保留第一轮命令、日志/XML及超限数值，不能把新批次当成原命令一直在预算内。400项左右的数据集合同是同一原范围，不再重跑已完成用例。

仅清理上述已确认由本次进程产生的pytest-1855目录（进程已结束、目录非symlink、XML及命令记录已在/private/tmp），以及本次新建分批测试临时根；不删除pytest-of-congming父目录、其他pytest编号目录、旧临时执行脚本的父目录或任何正式Lake/staging/DB。这是测试自建资源收尾，不是业务数据清理。清理前记录所有文件数/逻辑字节，剩余批次每批核对临时产物≤128MiB，预算保持。此次估算不足如实保留，后续同类验证应按文件估算峰值，不能把单例小数据量等同整轮小空间。


### 73.19 清退实施完成及最终对账

**实际代码。** §73.12的22个源码/测试路径全部按表处理：删除7源码及4专用测试，修改5源码及5测试，新增`test_moneyflow_code_retirement.py`；没有新增运行时模块或兼容入口。CLI仅保留plan/inspect/apply，audit在parser拒绝；清单format=2且拒绝旧collection_recovery字段/format1/旧父计划。Raw专用恢复函数、动作、耗时兜底及全部调用已移除；Silver受控恢复与submission、contract、日更和31个共用历史模块保留。unknown通用用例迁移、四日演练改写、runless补缺metadata及错误检查反例均已落地。

**计划到代码及证据的逐项对账。**

| 原硬要求 | 实际代码/测试落点 | 实际结果 |
| --- | --- | --- |
| 只退出原7项及固定49项专用代码 | §73.3七文件、四专用测试删除；retirement静态检查及反例 | 路径已消失，剩余src/tests可解析且无旧模块import/动态字面导入；新检查能抓住反例 |
| 旧入口及清单不能继续执行 | CLI.parser/run、plan.make_plan/validate_plan、CLI/plan反例 | audit/旧字段含None/旧格式/旧父拒绝，apply摘要要求仍在；没有自动转换或替代空命令 |
| Raw专用分支真正退出而非只删入口 | recovery、state、execution、Journal直调拒绝测试 | Raw request/effective_runs/action_layer及Journal旧动作被拒绝，后端/动作目录0写；坏耗时正常拒绝 |
| Silver/普通接续不损坏 | 原recovery/submission/execution与七表integration、四日演练 | 丢响应/幂等/父子绑定/互斥/预算保留；四日8 SUCCESS任务、12提交、8假源请求，换后端后0新增，8文件各3行与准确检查齐全 |
| 旧补缺数据仍能被日更识别 | state新增真实临时文件/SQLite/runless检查反例 | 正常附加metadata可ready，坏文件或错check仍拒绝；readiness源码未改 |
| 不动运行时数据合同/保护文件 | 初始基线的806个保留源码、历史报告及原补缺state | 全部SHA256逐份一致；含原state及已关闭报告。非本任务catalog既有差异字节也保持 |
| 没有遗漏保留测试 | 原14文件collect清单与399项XML、剩余两批35+12逐项并集 | 446个当前用例完全覆盖，无漏项、重复充数、失败或skip；原中断及超限记录保持 |
| 临时脚本仅退精确两项 | §73.8两脚本SHA256及进程核对 | 字节与设计一致且无执行进程后精确删除，父目录和其他临时文件不删 |

**实际测试。** 首组168项通过；后续22项针对复验包含21个已有用例及新增的“源码清单少文件也必须拒绝”反例，首组当前不同用例合计169。第二组17项中首轮15通过，HTTP和历史事件两项按§73.17修正命令后均通过，无源码/断言放宽。14保留模块446项按§73.18完成（399+35+12）；与前述用例身份合并为632个不同pytest用例。原受保护启动器113项静态方法及12项catalog治理方法均通过（不将subtests另加到用例数），共757项，不把针对复跑重复相加。默认Ruff、全src/tests致命Ruff、文档检查、链接及diff检查通过。CodeGraph已sync/status，索引为up to date；本次仅退出orchestrator内部专用入口，不改变主体业务分层、依赖矩阵或共享资产合同。

**证据位置。** `/private/tmp/moneyflow-retirement-acceptance-summary-20261018.json`、`moneyflow-retirement-baseline-20261018.json`、`moneyflow-retirement-remaining-20261018.json`、`moneyflow-retirement-final-test-batches-20261018.json`及对应unit/integration/targeted/final-contracts/datasets/batch日志和XML记录实际命令、数量与阶段。静态及治理日志分别为`moneyflow-retirement-static-20261018.log`、`moneyflow-retirement-governance-20261018.log`。临时脚本删除记录为`moneyflow-retirement-temporary-script-deletions-20261018.json`。新临时测试调度脚本首次把collect返回的仓库相对node ID用于子工程cwd，退出4/0用例；路径已按实际cwd归一化，日志保持，不计作测试失败或通过。一次本地修改调度脚本的变量缺失在启动pytest之前退出，随后修正，不涉及业务源码或数据。原正式报告未改写为本轮报告。

**成本偏差如实保留。** 原大组219.56秒、临时目录逻辑378203018字节/物理381724KiB，未达到原128MiB预算；停止后清理仅本任务自建目录。两批剩余用例分别20.66秒/89107634字节、10.66秒/49187673字节，均低于128MiB，且各批目录完成后已清理。不能声称整轮从未超预算，也不因超限丢弃已通过证据或跳过剩余用例。已将执行指导改为逐文件收尾，后续不再沿用一次累计全部数据库的命令。

**正式环境及剩余边界。** 本轮仅获准正常停止DG，停止前全部活动任务0，原52097启动组及3000监听均已消失，未重新启动。除只读元数据/一个精确staging state外，无正式数据读取、源请求、业务job、事件/分区/文件写入、sensor开关/游标操作；正式数据库和Lake/staging保留原样。两个旧临时执行脚本已退出。本轮代码及收尾文档已提交`b9c91390`，未推送（原设计文档提交f06909310已完成）。本次代码清退范围没有剩余实现/验收项；P5仍需至少3个不同真实自动交易日及最终交付，不能用本轮隔离回归替代。管理员可自行手动启动DG，原持久化开关与22:00规则保持。


## 74. 真实交易日自动更新验收与最终交付（对应原方案§79）

> 2026-11-16校准：第74.1～74.6节为2026-10-18历史安排。现行执行口径见第74.7节，运行说明见第74.8节；旧统一22点、21个sensor、长期保留分页JSON和工程reports新增附件的规定已被替代。至少三个真实自动交易日的条件保持；管理员已接受24项历史内存峰值未记录不阻断功能验收，具体不得与资金流业务数据缺口混淆。本轮随后新增的七日历史补数按第82.29节单独执行，三日审计不替代补数。

### 74.1 目标、范围和开工条件

本节将§70.29.6、§72和§73.19的剩余事项集中成可执行步骤，不新增开发需求。代码清退提交`b9c91390`已完成；真实自动交易日已归档验收0/3。2026-10-18约09:02只读进程/端口检查未见DG运行；没有连接正式instance或读取业务文件。管理员手动启动后，才进入实际自动运行观察。本轮不启动服务、不切开关、不请求来源、不执行job/check、不写分区、事件、游标或Lake。

恢复后首先只读核对：实际加载当前七表代码、网页及调度正常、21个既有sensor处于原已批准启用状态、正式根和staging可用、SSE日历覆盖目标日期。磁盘剩余及路径条件沿现行`assert_moneyflow_update_roots`，不改64GiB剩余空间要求和同文件系统要求。发现加载错误、开关变化或运行冲突时只记录事实，先处理相应前提；本节不是改开关、热加载或新手动修复的授权。

### 74.2 当前代码依据及检查身份

| 检查事项 | 当前代码依据 | 验收采用的事实 |
| --- | --- | --- |
| 七表各自Raw/Silver资产、job、分区及检查 | `defs/run_contracts/moneyflow_automation.py`及七个`defs/sensors/moneyflow*_sensor.py` | 7个独立数据集、14资产、14job、21sensor、14个阻断检查，不合并来源 |
| 日期及自动触发 | `defs/sensors/moneyflow_update_selection.py`、`defs/run_contracts/moneyflow.py` | 上海22:00；SSE实际开市日期；最近10交易日；sensor最小间隔600秒，不能承诺恰好每600秒完成一次 |
| 自动与手动任务区分 | 真实sensor tick与run关联；安装版Dagster的`SENSOR_NAME_TAG`为`dagster/sensor_name` | 对照本表Raw/Silver sensor名、run ID、日期及run key；只有标签而没有对应tick关联不足以认定自动任务 |
| 源字段、主键、板块分类 | `defs/run_contracts/moneyflow_daily.py`、`asset_column_schemas.py`、大盘`moneyflow.py` | 默认主键为日期/ts_code；DC板块为日期/content_type/name且行业、概念、地域都覆盖；大盘一天恰好1行 |
| 来源及两轮一致性 | `defs/source_readiness/moneyflow_daily.py`、`defs/io/moneyflow_daily_raw_writer.py`、`moneyflow_raw_writer.py` | 使用实际run的receipt及原有来源页/大盘source.json、verification文件；两轮间隔≥60秒，不能重新请求当前源后冒充当时的响应 |
| Raw/Silver内容及成功检查 | `defs/checks/moneyflow_daily.py`、`moneyflow.py`、`defs/asset_guards/moneyflow_delivery_readiness.py` | schema、日期、键、行数、字段转换；文件摘要与物化对应；check的storage_id/run_id/timestamp绑定正确；Silver的raw_sha256等于当前Raw摘要 |
| 下载和整理的发布记录 | `defs/io/moneyflow_daily_update.py`、`moneyflow_mkt_dc_update.py`、`moneyflow_update_publication.py` | 实际来源记录、单文件发布结果和run终态；只观察，不重新发布或写成功事件 |

本节只阅读并引用上述实现，不修改共享合同、默认值、目录职责、主体分层或依赖矩阵。六表仍使用既有行数下降规则，大盘使用单行规则；不重新设计源请求或扩大已批准范围。

### 74.3 每个日期的执行顺序和通过条件

1. **选日期。** 只读查询正式交易日历目标日期的SSE/is_open，等待该日22:00后的实际自动更新。至少3个不同开市日期，可以不连续；一日七表全部通过才增加1天。尚未完整的日期继续标待验，不预先填写将来的日期或数量。
2. **查实际自动运行。** 对七表分别记录登记sensor的判断与分区事实、Raw/Silver对应tick和run、排队/启动/结束时间及终态。任务尚在排队或运行时不验成失败或成功；核对完成任务时也保留此前失败尝试，不能只筛选SUCCESS掩盖错误。人工补跑可另作修复证据，但不充当该表本日自动采集通过证据。
3. **核对下载。** 按Raw物化中的source_proof_path定位该run的receipt，检查来源tushare、日期、row_count、两轮间隔、请求/重试数与摘要；六表核对指定run的两轮来源页及verification，结合已确认源字段/类型核对Raw，板块分三类统计。大盘核对source.json、row_hash及单行合同，不要求它具备六表专用verification文件。来源记录与文件不符或证据已清理时标待验，不能只凭“job成功”补写结论。
4. **核对整理及检查。** 仅读取本表本日Raw/Silver，统计日期、键和行数，按现行schema核对字段名/类型/NULL规则，按既定日期转换核对业务字段及差异计数。检查成功必须绑定本次物化和文件摘要，Silver引用的Raw摘要必须一致；不运行正式asset check来制造新的绿记录。读前和读后确认摘要未变，若期间发生正常修订，保留旧观察并重新绑定最终版本，不能混合两个版本。
5. **记录成本。** 每表列出来源请求数、重试数、receipt.elapsed_ms、run排队与执行时长、文件大小和可取得的内存读数。Raw采集/发布仍按现行单元64次来源请求、单次请求30秒、300秒总预算、768MiB内存上限核对；排队时间单列，不把排队算成300秒请求超时。正常自动重试沿现行按日期/尝试日最多6次规则，不因验收重置。Silver不请求来源；记录其实际时长，不凭本节新设不存在的Silver300秒超时。
6. **逐表、逐日落结论。** 每表记录通过/待验/失败与理由，七表全通过且成本证据齐备才将日期计入三日。重复只读检查复用已归档且摘要未变的记录，不重复加次数；至少21个数据集日期、42份正式文件验收完成后再进入§74.6。

**内存证据的现有边界。** 六表Raw receipt保存peak_rss_bytes；大盘receipt与Silver结果没有该字段，不能补造0或从任务成功反推出准确峰值。对没有持久读数的任务，在真实自动运行期间可只读采样已核实run所属的执行进程及请求子进程，记录PID/采样区间/间隔/样本最大值；采样最多每秒一次、每个任务最多300秒，任务结束即停，不读取无关进程。该结果只能称采样最大值，不能称连续峰值，也不能据此声称证明所有瞬时内存均低于上限。若未赶上任务，资源观察项保留待补，等待后续真实自动运行补取；不人工重跑、不新装监控或新增后台程序。已有隔离预算拒绝测试仍是上限执行的独立证据，不能用采样替代它，亦不能用测试替代真实资源记录。

### 74.4 读取与记录成本、失败和再次核验

本验收为一次一个日期、一次一个数据集的只读检查，不进入sensor判断路径，不全历史深扫、不访问Prod、不新增Tushare请求。正式文件固定为该日14个精确路径：Raw使用`raw_moneyflow_path`，Silver使用`silver_moneyflow_path`；来源只读已选run对应staging目录，不递归整个staging。按当前readiness上限，大盘每文件64KiB、其余每文件4MiB，单日正式文件总大小最多48.125MiB；每个文件最多4次有界读取，不能用整湖glob代替精确路径。六表单轮≤20000行，来源记录每表读取≤64MiB、非空页文件≤64个，receipt/发布记录各≤64KiB；超限先停止该项并说明，不能默默扩大到全量明细读取。

Dagster元数据必须按本表job、sensor、asset/check及日期过滤：每表每层最多100条run、100条物化、100条check；tick每sensor每轮最多100条，并使用run关联去精确定位需要的tick，不扫全实例tick/event。达到记录上限而仍不能确认完整性时停止，先调整方案，不把截断结果当没有失败。数据库每次语句超时沿只读入口10秒；离线文件核对每表预期数秒、总上限60秒，DuckDB单线程/512MB、临时空间≤128MiB。进程观察独立于文件核对并适用§74.3的300秒上限；不长期占住数据库事务等待自动任务。每表完成即显示进度和保存小结，不连续执行一整晚才输出结果。

只写验收报告，不修改正式数据、sensor、游标、任务或检查。连接失败、来源不齐、文件被修订、元数据截断或超预算时保留已完成小结及具体原因，停止受影响检查；再次核验从该表/日期开始，已有其他日期通过记录保持，不重跑来源或初始化instance。离开最近10交易日窗口的缺口按原历史维护规则单独处理，不能通过扩大日常窗口解决。发现必须修代码或正式修数据的问题，先同步原方案/LLD和精确授权范围，再实施。

### 74.5 归档安排和当前进度

后续按真实业务日期在`lake_console/reports/moneyflow_p5_daily_acceptance_YYYYMMDD/`保存人读说明和逐表小结，每日新增报告≤2MiB；只保存必要SQL/查询条件、计数、schema、差异摘要、每表最多3条字段样本、run/tick/check身份、文件SHA256与来源记录引用，不复制整日明细、token、数据库配置或完整日志。正式业务数据只读，审计临时文件在/private/tmp自有目录，验收后只清理本次自建临时资源。尚未执行时不创建空目录或伪造报告。

| 验收顺序 | 实际交易日期 | 七表自动任务及数据 | 资源记录 | 当前结论 |
| --- | --- | --- | --- | --- |
| 第1个交易日 | 待实际运行后填写 | 待验 | 待验 | 未计入 |
| 第2个交易日 | 待实际运行后填写 | 待验 | 待验 | 未计入 |
| 第3个交易日 | 待实际运行后填写 | 待验 | 待验 | 未计入 |

现有12类异常证据已按§70.29.6完成，不要求正式环境再次出现或人为制造每一种错误、修订。真实日更若恰有异常，另记录实际处理经过，不将既有隔离演练冒称正式自动恢复。当前没有创建未来提醒、定时审计或新增验收CLI；已退固定49项audit不能用于本节。

### 74.6 最终交付与本轮文档核验

三日验收后，回填原方案§79及本节的实际日期、逐表结果和报告链接，再整理七表入口/两层路径、22:00自动更新、正常等待/失败原因、现有尝试上限、长期停机/历史维护与源修订的操作说明，以及已接受的历史缺口、早期覆盖不足和DC原值差异范围。只在上述全部完成后标记P5和整体交付完成；不追加Gold、融合、Prod发布或新数据集需求。

本轮只补齐执行说明及提交状态，已逐项核对上述当前代码、安装版sensor标签、现有异常报告与清退记录。未发现新的已确认待开发项；待观察的真实性能与自动调度行为必须保留未验收结论。本节文档通过检查不等于三日数据已验收，也不构成DG启动或任何正式变更授权。

本轮文档验收：仓库`python3 scripts/check_docs_integrity.py`三组通过；两文档312处本地链接目标存在，新增章节无编号重复，限定两文档的`git diff --check`通过。已提交清退实现无后续差异，未重复执行既有757项测试；本轮没有源码、配置、依赖边界或正式运行变化。


### 74.7 本次P5收尾执行口径（2026-11-16）

**目标和范围。**完成原七个资金流数据集的三日证据核对及运行说明，不新增业务功能或生产Python。范围为东方财富大盘资金流向moneyflow_mkt_dc、同花顺行业资金流向moneyflow_ind_ths、同花顺概念资金流向moneyflow_cnt_ths、东方财富板块资金流向moneyflow_ind_dc、东方财富个股资金流向moneyflow_dc、同花顺个股资金流向moneyflow_ths、Tushare个股资金流向moneyflow。CodeGraph和当前moneyflow_automation.py、moneyflow_update_selection.py、moneyflow_ths_sensor.py、moneyflow_daily_update.py、moneyflow_mkt_dc_update.py及moneyflow_ths_page_cleanup.py已核对，采用下列现行口径：

| 硬口径 | 代码与验收 |
| --- | --- |
| 自动运行时间 | THS个股20点登记/源预检，Raw成功事件接续Silver，不等22点；另六类保持原22点。7登记＋7 Raw＋7 Silver＋1个THS分页清理，共22个sensor；本步不改开关或游标 |
| 三日必须真实自动 | 14个原job均要有sensor标签及保存该run_id的真实tick，物化与check完整绑定storage_id/run_id/timestamp。手动11月10日Raw不计数；保留失败尝试，正常有限重试后自动成功不能误拦 |
| 覆盖和NULL | THS缺整条严格小于25，名称及10个数值字段NULL允许并记录，不要求两个名单都空。其它五个明细保留原20%规则，大盘保持单行。已确认的NULL/漏返保留旧值及新合法非NULL优先规则不变 |
| 来源与最终Raw | 收据raw_sha256/row_count是来源候选，物化file_sha256/row_count是最终文件；THS合并后可不同，源2行/最终3行不是错误。Silver输入摘要必须是最终Raw摘要 |
| 成功分页清理 | THS只清理新成功Raw的page-*.json，保留收据、来源Parquet及发布记录；P5不再要求分页JSON必须存在。旧五类明细及旧THS的raw.parquet可能已提升到正式Raw，沿真实producer使用仍在的候选或已提升的正式Raw，再核对verification；大盘核对source.json、收据及实际来源Raw |
| 原检查与独立核对 | 不重跑正式check或重下源。原检查完整绑定且文件摘要一致后，核对行数/合同及最多3个主键样本；独立审计按Raw样本直接核对日期转换和其余字段，不调用待验转换函数生成expected。所有Parquet读取明确hive_partitioning=false |

**候选和适用范围。**初审只看近期而建议等待未来日期，已按完整聚合纠正。2026-10-19～11-15窗口按14个原job聚合，2026-11-03、11-02、10-30各有14个不同自动成功job、自动失败0，选为本轮三个候选。42个确切run的tick和成功blocking check均存在且完整绑定，21份Raw收据均在；不能只凭成功计数直接通过。这三日THS是当时版本，不用于证明新20点/两个名单/原生成功事件链；新行为分别引用阶段5测试及阶段6正式单日，不伪造或补写旧metadata。

**读取、成本和边界。**正式PG只读事务，不创建instance、不调用job/check/sensor评估、不重启服务、不写状态/Lake、不访问Prod或请求Tushare。42个run各读tick/物化/check各1条，加run及selector查询各1条，共128条显式SELECT，实测3.134620秒；后续复用。先前状态/计数/索引核对另计；初次多表连接计数触发3秒只读时限后，改用现有job索引及已核实原生tags结构聚合，时限未提高。

stat确认42份正式文件共8,252,320字节，18份verification.parquet及3份大盘source.json共4,120,015字节，均存在。旧source raw.parquet已提升时不误报丢失。本次只读取这些明确文件、21份小收据及对应发布记录，不递归Lake/staging。现行readiness文件大小条件为大盘每份64KiB、六类明细每份4MiB，三日正式文件集合上限3×(2×64KiB＋12×4MiB)=144.375MiB；这是集合大小上限，不是实际磁盘I/O。控制记录沿read_moneyflow_update_control的64KiB合同，原始source.json按本次stat，不套控制记录上限。

主审逐正式文件核SHA和count；来源按收据核摘要、行数，正式Raw兼作来源时复用该次结果。独立进程再核SHA及每文件最多3个主键样本，完成前后身份核对，不重算全日数值字段或扫描NULL。正式count及样本为42×2=84条SQL，18份额外来源Parquet各一次count共18条，本轮文件SQL模型102条，交易日历另计；失败/重复成本单列。SQL数不称磁盘read次数或独立股票数。DuckDB沿原512MB/1线程且禁止spill，临时文件仅本任务/private/tmp；PG沿本轮已有临时只读入口3秒语句时限，不改正式配置。完整七表验收耗时尚无本轮实测，不套旧60秒保证。

每表完成保存临时小结及进度，中断按确定run_id、摘要和已完成项目继续；原正式检查和来源不重复执行。证据不符停止该表，保留已通过项目，不启动修复任务或扩大读取。最后独立验收复用已确定原生身份，以再次文件摘要和样本为主。有效结果只回填本节及原方案第79节，临时产物收尾清理，不新增工程reports附件或第二份状态表。

**资源已确认。**18个明细Raw有真实peak_rss_bytes；3个大盘Raw和21个Silver共24项没有持久峰值，不能填0、用测试冒充当时实测或事后补造。管理员已明确选择“历史未记录，按实收口”：其它验收全通过时，这24项如实记录为历史内存峰值未保存，保留现行资源限制及适用测试，不再单独阻断功能交付。24项不是交易日缺口、股票缺码或字段NULL，不免除任何业务数据补数。管理员随后明确要求此前业务缺口都应补齐，另按第82.29节处理。

### 74.8 现行运行说明（2026-11-16）

1. **日更。**正式DG沿原lake-dg-start入口和原实例。THS个股20点后先查目标日源端代码集合，缺整条0～24只且分页/日期/代码合法才提交Raw；实际下载仍完整13字段两轮，成功后自动Silver，清理sensor独立清分页、不等Silver。另六类继续原22点；评估间隔不等于完成时限，源延迟先看原tick/任务原因。
2. **看缺失。**在THS Raw指定日期、本次物化中看goldenshare/missing_record_codes和goldenshare/null_value_codes，分别是最终Raw缺整条和可空业务字段含NULL的股票；名称计入。无当日文件与有文件但名单非空区别记录，不到Silver反查。旧物化没有新字段不能读成空名单，不补写历史绿记录。
3. **人工补数。**源端修复后选原raw_tushare_moneyflow_ths_update_job及YYYY-MM-DD日期分区整日重取，无逐只代码参数；新非NULL更新，源NULL/漏返不抹旧值/旧行。新Raw成功后正常接续Silver，已成功但名单非空的Raw不自动循环重采。其它六类按其数据集选择原Raw/Silver任务及同日分区，不混用供应商。
4. **失败。**Raw失败/取消保留错误和失败分页，不触发Silver/成功清理；人工新Raw是新run，重新花两轮请求，不冒称旧目录分页续传。Silver失败/取消只人工选原silver_moneyflow_ths_update_job同分区恢复，无源请求；同内容已提交过不自动反复重投。清理失败不回滚成功Raw，按确切run另列人工处理范围，不重采Raw强迫清理。
5. **路径与检查。**以正式物化和完整绑定的blocking check为事实。正式文件在/Volumes/datasource/data_lake的原raw/silver路径，候选和收据在/Volumes/datasource/data_lake_staging/moneyflow/<run_id>/<dataset>/<YYYY-MM-DD>。保留原候选校验和os.replace；旧事件、失败记录、收据和发布记录保留，只有获准成功清理自动删分页。不引入备份、旧湖或Kopia。
6. **交付边界。**历史三日、THS新版单日、隔离测试和实时资源采样分别注明，不互相冒充。源站仍缺的记录/字段按名单展示，不从其它供应商拼值；早期覆盖不足、无法可靠补齐及DC原值差异沿原已接受结论。不为P5造任务、扩大重试、恢复已退入口或增加监控服务。

<a id="moneyflow-p5-closeout-20261116"></a>

### 74.9 三日功能验收、运行说明及独立复核完成（2026-11-16）

2026-10-30、11-02、11-03三个真实交易日均通过，P5按原要求完成3/3。共42个真实自动SUCCESS任务，逐一核实原sensor标签、包含该run_id的真实成功tick、物化及blocking check的storage_id/run_id/timestamp完整关联；自动失败0。21份来源收据、42份正式Raw/Silver文件及18份额外verification.parquet、3份大盘source.json存在。主审核对摘要、行数和完整字段；独立进程再次核60份Parquet摘要，并按字面样本核对Raw到Silver的日期转换及其余业务字段，21个数据集日期全部通过。以下每行的来源、最终Raw及Silver行数相同：

| 交易日 | 数据集 | 行数 | Raw运行ID | Silver运行ID |
| --- | --- | ---: | --- | --- |
| 2026-10-30 | 东方财富大盘资金流向（moneyflow_mkt_dc） | 1 | 5a3c3fa1-f961-47fa-b40a-4c8534ba1e04 | dbda6a46-9978-4dfe-a221-5e4d8b638262 |
| 2026-10-30 | 同花顺行业资金流向（moneyflow_ind_ths） | 90 | 0681ab74-c41f-4a0f-8de9-06d99c8b0d8e | 6c57b6a7-202a-4def-8a1f-3f5e14bf6bfd |
| 2026-10-30 | 同花顺概念资金流向（moneyflow_cnt_ths） | 386 | 8a2685a6-dca4-43f7-8ff1-aa18292360eb | 537c512c-593b-47e3-9665-5e1cf39dee3d |
| 2026-10-30 | 东方财富板块资金流向（moneyflow_ind_dc） | 1043 | 13e57085-49bd-4660-8825-dee59882da1b | d1bcc003-5b2f-4b80-a2eb-63e0f640d260 |
| 2026-10-30 | 东方财富个股资金流向（moneyflow_dc） | 5667 | f02de1b5-ac25-4c11-bb4a-93b32abe8da2 | 8b54d18b-3ba6-4faf-a8cb-c7315785fb37 |
| 2026-10-30 | 同花顺个股资金流向（moneyflow_ths） | 4857 | 72b04554-33bd-48fa-826d-992750178108 | 6d96f2ff-143a-4d01-8f5a-57d0ef512fb7 |
| 2026-10-30 | Tushare个股资金流向（moneyflow） | 5577 | c30479f0-fa7d-49c7-9a4f-d9f8a5d49cd2 | aa69413a-9c3e-4310-9584-756e33db4e56 |
| 2026-11-02 | 东方财富大盘资金流向（moneyflow_mkt_dc） | 1 | e06b244a-064d-4fd9-8d69-83b7de42214d | d09f785e-1820-469a-be8a-344827026454 |
| 2026-11-02 | 同花顺行业资金流向（moneyflow_ind_ths） | 90 | 04516137-c63e-45a3-92cf-292b165ca951 | d20d6021-aafa-4a91-ad8b-88c0b67b686e |
| 2026-11-02 | 同花顺概念资金流向（moneyflow_cnt_ths） | 386 | c3495ced-2456-4aa4-b711-5e12962f27fe | 05fe7941-afd7-4f1a-8f64-982f24f3a190 |
| 2026-11-02 | 东方财富板块资金流向（moneyflow_ind_dc） | 1058 | 9b263d40-4f3a-4a96-a1e6-dcbd8af95f29 | 97f14105-f3c8-4020-a985-39c589713edc |
| 2026-11-02 | 东方财富个股资金流向（moneyflow_dc） | 6031 | 4e610a90-b3bf-4a46-a4c6-72182051564e | 38056834-99bf-4130-a752-b3f554e1be52 |
| 2026-11-02 | 同花顺个股资金流向（moneyflow_ths） | 4647 | 5cf0686a-fedf-4277-8a94-8571d7802bbf | 1649f0a3-7eeb-44f9-b386-df8091b15e53 |
| 2026-11-02 | Tushare个股资金流向（moneyflow） | 5577 | 28759970-4af1-4f9b-9f05-97140c5013dc | b496eba5-0b1b-4489-a68b-febc7444012c |
| 2026-11-03 | 东方财富大盘资金流向（moneyflow_mkt_dc） | 1 | 0bd935b2-8fd2-4f83-b7f7-16ac8cdadf4a | 3f00a2fc-e15e-4050-a7d4-f3a5fb37520f |
| 2026-11-03 | 同花顺行业资金流向（moneyflow_ind_ths） | 90 | b0e63b02-cc76-4b41-87eb-956de03e64b0 | 43fd5a19-e716-447d-a680-afa72fd95e14 |
| 2026-11-03 | 同花顺概念资金流向（moneyflow_cnt_ths） | 386 | 4189dbf4-3f04-4077-8e32-51dff3262c1a | a2f3d238-efcc-4d83-a250-a285286b60ce |
| 2026-11-03 | 东方财富板块资金流向（moneyflow_ind_dc） | 1058 | a90ee842-8fbc-41da-94ca-8077d9523aed | ffce8cb6-29d4-4a70-987b-3e7ba08baa93 |
| 2026-11-03 | 东方财富个股资金流向（moneyflow_dc） | 6031 | da0b580b-b5b1-4085-895a-e8f831d5c93a | 430f5895-daf0-4564-a079-ecbd90b49484 |
| 2026-11-03 | 同花顺个股资金流向（moneyflow_ths） | 4638 | 63b895ba-ef65-41b1-a414-95f37b88b6db | af892989-1b89-4c35-a0e1-a419291b1f01 |
| 2026-11-03 | Tushare个股资金流向（moneyflow） | 5578 | 9c1e6828-4115-4784-a855-809f0abea744 | 59286347-9925-410d-bea6-06afb5be0387 |

三日来源收据记载的94次请求、0次重试均发生于历史任务，不是本次新增请求。来源两轮最短间隔60.025429秒，采集最长75.118605秒；18个明细Raw保存的最大内存峰值425,230,336字节（405.53125MiB），低于原768MiB。另24项按管理员确认如实标为“历史内存峰值未记录”，不填0、不以测试替代。Raw运行66.900313～82.634196秒、Silver运行4.922649～6.510798秒；42个运行均没有持久化入队/出队事件，因此不能给出准确队列时长。创建至开始的等待包含启动，Raw为3.982318～184.169552秒、Silver为3.806609～228.646846秒，不能冒称纯排队。

本次P5核对不启动任务、不写正式状态或Lake、不请求来源。明确PG查询累计137条（含最初3秒超时的失败计数及128条原生身份核对），文件主审60条SQL/0.269146秒；独立42条样本SQL及1条日历SQL/0.335394秒，另初审1条日历SQL，合计104条业务SQL。独立核57对样本、114条样本行，不说成57只不同股票；60份Parquet再次摘要也不是新增60份文件。运行时长核对1条PG/0.450381秒包含在137条内。保留查询失败的实际成本，未提高只读时限、修改断言或掩盖失败。

现行运行说明已完成第74.8节。三日同花顺个股资金流向是当时版本，仅证明原七表三日自动功能，不证明本轮新增20点、两个名单及原生成功事件；这些另由阶段5/6对应证据覆盖。旧历史缺口不能因三日通过被免除；管理员随后追加的七日补数见第82.29节，目前仍有四日未成功，整体业务缺口尚未全部收口。有效结果记录于原方案与本LLD，未新增工程reports附件。

## 75. 已成功日期不得因跨日重新下载（对应原方案§80）

### 75.1 依据、范围与硬要求

CodeGraph query/impact定位共用`evaluate_moneyflow_update`及七个sensor包装，影响面30个符号；直接审计七表测试、readiness、writer和run key，未发现Prod/API/前端消费者。正式只读59个run及对应事件见`/private/tmp/moneyflow-night-audit-20261019/`。核心错误位于Raw分支：全部ready后仍按verified_on是否为今天选择日期；这种状态不证明数据缺失。七表合用该判断，因此只改这个分支，不另写选择器或下载器。

| 硬要求 | 实现位置 | 验证 |
| --- | --- | --- |
| 已ready的日期跨日、周末、游标丢失或带旧状态都不重采 | `defs/sensors/moneyflow_update_selection.py` Raw分支只选not ready，移除写verified_on及兜底选日 | 七表分别真实临时Raw+准确检查，次日及下个开市日、无游标/旧游标均0请求；修复前必须失败 |
| 旧成功后一次失败复核不能把成功数据变成缺失 | 同上，不因当日无新物化而读取失败run重新发请求 | 七表保留真实成功及后来的失败run，跨日仍all_ready |
| 当日缺失优先、旧日缺失可接续 | 同上保留现行order/not ready | 七表同日及旧日都缺时先今天；今天成功后选旧缺日，sensor不请求源 |
| 临时失败/六次限制、坏文件/check、Silver正常Raw修订仍有效 | 原重试、readiness、Silver分支不修改 | 复跑七个原sensor模块，不删除或放宽既有反例 |
| UI说明与实际行为一致 | 七个`moneyflow*_sensor.py` Raw description | 描述不再承诺每日重采已完成日期；sensor名/间隔/默认状态不变 |

既有cursor不清空、不迁移；原verified_on字段即使保留在旧状态里也不再参与选日，不新建兼容入口或转换器；原格式校验保留。数据同值是否复用及人工指定日期重采仍由原writer处理，本步不删除这项人工能力。新日采集的两轮稳定性验证仍保留，不能将“取消跨日重采”理解成取消同一次采集的来源校验。

### 75.2 精确文件与隔离验收预算

修改8个源码：共用`defs/sensors/moneyflow_update_selection.py`和七个`defs/sensors/moneyflow{,_mkt_dc,_ind_ths,_cnt_ths,_ind_dc,_dc,_ths}_sensor.py`的Raw说明。修改七个已有`tests/test_moneyflow{,_mkt_dc,_ind_ths,_cnt_ths,_ind_dc,_dc,_ths}_sensors.py`，复用各自真实临时SQLite、Parquet、来源/时钟替身，新增上述跨日和正常补采反例；仅两份原方案/LLD同步。其他源码、配置、受保护测试启动器、已有报告和共享工作区改动均不动。

先在原实现上仅运行七表新增跨日反例，记录实际失败身份，不修改预期迎合错误实现；随后删除错误分支并跑七个完整sensor模块。使用本项目`.venv/bin/python3 -B -m pytest -q`，每文件新建`/private/tmp/moneyflow-no-repeat-20261019/`内独立basetemp，日志/XML放该测试目录外；每文件结束保存证据后清理本文件自建临时目录。单文件空间≤128MiB、时间≤60秒；超限立即停自有测试并保留完成记录，核清后只补未覆盖用例，不重复累计全套SQLite。七文件预计≤7分钟，真实源请求/正式文件读写为0；临时金样本及单轮假源每表几行。Ruff默认检查8源码/7测试、全src/tests致命规则、文档/diff检查，以及隔离完整Definitions加载。加载回归复用既有禁止正式路径/网络的用例，不新增正式入口。

代码删除后sensor原有10日有界元数据/文件摘要读取不扩大；全部ready时直接返回all_ready，不读取重试记录或请求来源。因日更成功而进行Silver接续的成本不变；修复不能取消真正缺失日期的补采。中断开发用Git/当前差异继续，不改正式游标；测试中断按已完成XML身份补验，不重读业务历史。最后验收最多七表×一轮只读元数据，读取最多100条/表/layer，仅读来源记录、运行及check，不全历史hash或明细。

### 75.3 正式生效、失败与退出条件

修复只减少自动任务，不要求数据库或Lake迁移。代码/隔离回归通过后，以现行正式instance和代码位置orchestrator为目标只读审计活动任务及加载状态；复用现有`reloadRepositoryLocation`能力、原HTTP接口和已装SDK验证，最多一次加载请求，不手动执行sensor/job/check，不改开关/游标，不重跑两次已失败的旧任务。命令/请求在执行前按实际状态列清；读取每次≤20秒，加载后最多3次状态核验、间隔≤10秒，总观察≤60秒，不反复重启或加载。

共享工作区若存在会随整位置加载而进入正式环境的未审核改动，先完成目标代码及证据，再说明具体文件/影响和所需处理；不扩大批准范围加载其他任务半成品。HTTP/代码服务不可达或加载失败时保留原失败与本次证据，只报告未生效，不修改数据库伪造健康。没有资金流活动任务也不等于可擅自停止DG；本步不停止/重启管理员服务。

生效后只读确认代码位置正常、sensor说明已更新，观察原daemon正常tick/新任务记录：已有成功旧日期不再因跨日触发；未完成日期的正常自动接续保留。不能用一次无任务观察替代隔离测试，也不能把已创建任务的结束解释为新代码再次提交；旧失败记录不删除。若加载条件未满足，必须明确代码修复与正式生效的差别，不能宣称线上已经完成。最终回填本节实际修改、失败前后证据和正式状态；P5至少3个真实自动交易日仍另行验收。


### 75.4 首次回归及夹具纠正

修复前七表35个新增反例均因错误选择/错误阻断失败，0夹具错误。删除重采分支后，首个完整模块39项通过、2项失败：新增旧游标夹具依赖原实现会生成runtime_state，未考虑无状态时builder合法省略该可选字段。依据现行cursor_payloads合同，改为显式创建可选容器后放入独立字面旧状态，断言不变、不修改实现迎合测试。原失败日志/XML保留；仅补这2项，其余6模块及Definitions按原范围执行，不重跑已通过39项。两次临时脚本相对路径与cwd不符，其中一次使后续pytest筛选0用例；另一次在修改fixture之前停止。均改绝对路径，不计为缺陷复现或通过。


### 75.5 本轮最终对账与正式未生效的原因

硬要求均按§75.1落地。修改共用Raw分支并同步七个Raw说明，7表分别新增6例：跨日周末/开市日×无游标/旧游标4例、旧成功后失败仍跳过1例、今天与旧缺口正常接续1例。原重试/次数上限/坏文件/准确check/Silver真实修订测试均保留并通过；旧verified_on不再生成或决定下载，不清空已有cursor。不改变业务分层/依赖矩阵，没有新入口、配置、数据格式或运行时兼容层。

原实现35个缺陷反例失败、0fixture错误。首次修复后普通moneyflow模块39项成功、2个新增fixture因可选runtime_state省略失败，按§75.4修正独立字面旧状态构造后仅补2项通过；其余六模块及Definitions通过。剩余批次分别1、1、24、29、36、36、39、40、1项，共207项；与首轮39个成功用例取并集恰为当前collect的246项，无漏项/skip/重复充数。单模块最大27.16秒、93803208字节，均低于60秒/128MiB。保留首轮失败及原35项失败证据，新增夹具断言未放宽，生产实现没有为fixture报错增加兜底。

证据在`/private/tmp/moneyflow-no-repeat-20261019/acceptance.json`（246个当前身份与对应XML、15个源码/测试摘要）、before、batch-0和后续逐文件XML/log及remaining-regressions.json。最终对账先因collect使用仓库相对路径、JUnit身份同带仓库前缀而未归一化停止，未启动任何测试；按两者真实路径归一化后246身份完全相同，不改或补造测试结果。Ruff默认及全src/tests E9/F63/F7/F82通过；CodeGraph query/impact覆盖七包装及30个符号，sync/status为up to date。源码/测试仅修改原清单15路径，两份原文档同步；其他任务变化保留。

正式只读复核两次均为orchestrator代码服务不可达，错误`Could not reach user code server`；loadStatus=LOADED时locationOrLoadError实际为PythonError，不能把这个字符串或网页PID86902存活当成加载成功。共享复权工作区正式执行函数及新writer/审计模块存在未验收修改，[原日线前复权LLD20.22](dagster-stock-daily-qfq-asset-low-level-design.md)明确“未完成，停止等待LLD补充review”。按§75.3和根AGENTS共享工作区边界，不把未验收修改随整位置重载一并投入正式运行，不撤销他人修改或另建分支/工程绕开。本轮正式操作仅元数据只读；正式重载/重启、开关/游标修改、任务/源请求/数据写入均0。

当前结论：本次代码修复复杂度低，代码与隔离验收已完成；正式生效受当前代码服务故障和共享未验收修改阻挡，尚不能证明在线sensor已使用新逻辑。下一动作是共享工作区具备正式加载条件后按§75.3加载一次并只读验收。两次旧失败保留，不自动重新下载已ready日期。不提交或推送，不提前关闭P5三日真实日更验收。

<a id="moneyflow-ths-20261104-recovery"></a>

## 76. 2026-11-04同花顺个股资金流补齐

对应[原方案第81节](dagster-moneyflow-tushare-onboarding-plan-v1.md#81-2026-11-04同花顺个股资金流补齐)。本次只处理`moneyflow_ths`的`2026-11-04`分区，两层沿`defs/jobs/moneyflow_ths.py`原入口和`defs/assets/moneyflow_ths.py`原检查。写入范围为本日两份正式Parquet、其原生Dagster记录和`/Volumes/datasource/data_lake_staging/moneyflow`下原任务控制文件。保留全部原字段、日期和键校验，保留已有sensor开关、游标、分区和其他交易日数据。

1. 原Raw job为`raw_tushare_moneyflow_ths_update_job`。`update_daily_moneyflow_raw`经`collect_daily_moneyflow`按目标日采集两轮，页长2,000，每轮最多20,000行，至少间隔60秒，共用64次请求和300秒采集及提交预算。用原近五个已物化Raw日期比较行数，必要时使用原合同固定基准。候选和核对文件通过原校验、锁和同文件系统原子发布。原512MB DuckDB、一线程及64GiB磁盘余量门禁继续生效。预检空余2,885,886,255,104字节。正常提交一次本日Raw。
2. `raw_tushare_moneyflow_ths_file_contract_check`通过后，沿原`silver_moneyflow_ths_update_job`接续。`update_daily_moneyflow_silver`仅读同日已通过Raw，转换日期类型并逐字段对账。Silver sensor已运行，优先跟踪它提交的本日run。只读确认仍无同日有效任务时，可提交一次原Silver job。该步骤源请求为零。
3. 提交使用现有正式服务和已安装GraphQL schema。工作目录为`/Users/congming/github/goldenshare/lake_console/orchestrator`，实例为`/Users/congming/.goldenshare/dagster_home`，selector固定`orchestrator/__repository__`及对应原job，`runConfigData={}`，tag为`dagster/partition=2026-11-04`和原job对应的`dagster/partition_set`。Raw命令如下，必要时Silver沿同一命令形状读取`launch-silver.json`并写入`launch-silver-response.json`。

   ```bash
   curl --fail-with-body --silent --show-error --max-time 25 \
     http://127.0.0.1:3000/graphql -H 'Content-Type: application/json' \
     --data-binary @/private/tmp/dg-ths-recovery-20261104.RpPVlCeS/launch-raw.json \
     --output /private/tmp/dg-ths-recovery-20261104.RpPVlCeS/launch-raw-response.json
   ```

4. 提交回执不明确或观察中断时，以指定日期和job查询已有run并继续观察。恢复观察只消耗状态查询，成功的步骤直接验收复用。任务失败时保留原reason、任务记录及业务staging，按原门禁停止后续步骤。另行确认后确需重跑未完成Raw时，按原两轮、64次请求及300秒预算另计一轮。Silver续跑范围仍为同日Raw和Silver。
5. 验收读取两个精确run的物化、对应阻断检查及其绑定，核对Raw原收据的采集轮次、行数和基准判定。对两个精确Parquet只做stat和footer行数核对，Silver还须绑定本次Raw摘要。验收直接使用原任务检查，读取范围为两个目标文件及本次运行记录。有效结果留在本节，提交和观察的临时文件存放于`/private/tmp/dg-ths-recovery-20261104.RpPVlCeS`，收尾清理。

<a id="moneyflow-ths-20261104-result"></a>

### 76.1 运行结果

2026-11-05 23:30:51—23:30:55（北京时间），正式Raw任务 `27b89f4b-b19e-4bf3-9e43-9f541f35d450` 以 `FAILURE` 结束。原数值合同返回 `source_numeric_contract`，`retryable=false`，在Raw资产步骤中止，未产生Raw物化或执行对应阻断check。23:32逐只按 `trade_date=20261104` 复核，Tushare MCP均返回本日股票记录，大单、中单、小单净流入占比均为NULL。

| 股票代码 | 股票 | 原Raw错误字段 |
| --- | --- | --- |
| `600802.SH` | 福建水泥 | `buy_lg_amount_rate` |
| `002300.SZ` | 太阳电缆 | `buy_lg_amount_rate` |
| `002578.SZ` | 闽发铝业 | `buy_lg_amount_rate` |

任务日志最多显示三条异常样本。执行后的定点stat确认两层目标均缺失。依第76节失败分支结束本次补数，保留原任务及业务staging。正式执行只有一次Raw提交，本次没有成功输出，Silver与文件行数验收均未达到前置条件。必要事实已写入本节，清理本轮临时GraphQL请求和响应文件。

## 77. 2026-11-06同花顺个股资金流缺口核验

原Raw任务`5c5f5522-f3f2-4e00-8805-54cc87cb8b25`因`source_numeric_contract`失败。错误样本为`300237.SZ`、`300313.SZ`、`601188.SH`的`net_d5_amount=NaN`。11月8日用Tushare MCP按目标日逐只核对，三只记录的该字段均为空。沿原`TushareResource.call`读取`300237.SZ`的11月5日、6日，只投影代码、交易日及该字段。原响应两天分别为数值与JSON null，SDK构造DataFrame后11月6日成为浮点NaN。原writer把NaN交给校验并拒绝整批，Silver无同日任务。

本次停在只读核验。补齐前需先确认资金流下载如何保留源端JSON null，并验证真实非有限数值仍被拒绝。Raw校验通过后沿既有Silver入口接续。两份11月6日文件仍缺失。

<a id="moneyflow-ths-20261027-recovery"></a>

## 78. 2026-10-27同花顺个股资金流补齐

2026-11-08管理员已批准本日两层恢复。原日失败任务为`cfadc217-b3d4-4ca6-9312-5d15a8a5b41f`与`2cfc3cb5-e9f0-4a85-878c-86832182d120`，均报`source_numeric_contract`。本轮只读按原2000行分页得到2000、2000、1221行，合计5,221个唯一键，13字段在原始响应和SDK转换后均通过原逐页校验。正式预检确认目标日已登记，两份目标文件缺失，两层均无活动任务，Lake与staging同设备且满足原64 GiB余量。

先使用最新失败父任务`2cfc3cb5-e9f0-4a85-878c-86832182d120`、`FROM_FAILURE`、`useParentRunTags=true`续跑一次，保持原日分区和空配置。原Raw两轮采集相隔至少60秒，以预核每轮3页估计正常6次请求，保留实际结束页、原最多64次及300秒预算和行数基准。Raw两轮一致及原阻断检查通过后，优先接已有Silver；本机当前尚未到原22:00时点，若无本日Silver任务，手动提交一次原Silver job。Silver只读本日Raw及其检查和摘要，仅生成同日Silver。两层候选由原入口校验并同盘提升。失败保留原证据并停在当前层，响应不明按原日期和运行编号先查；验收只看本日两份文件元数据、原检查和交付绑定。

在`/Users/congming/github/goldenshare/lake_console/orchestrator`工作目录连接既有本机Dagster（`/Users/congming/.goldenshare/dagster_home`）。Raw命令如下；Silver使用同一命令形状，将请求和响应文件名中的raw换为silver，selector为`orchestrator/__repository__`及`silver_moneyflow_ths_update_job`，空配置、原目标分区及对应分区集标签。

```bash
curl --max-time 25 --fail-with-body --silent --show-error \
  http://127.0.0.1:3000/graphql -H 'Content-Type: application/json' \
  --data-binary @/private/tmp/dg-ths-recovery-20261027.QX0EFa/launch-raw.json \
  -o /private/tmp/dg-ths-recovery-20261027.QX0EFa/launch-raw-response.json
```

### 78.1 执行结果

2026-11-08（北京时间）Raw续跑`866108e5-ae23-4d71-b174-b8e8c6981524`于17:14:16开始、17:15:33成功。两轮共6次请求，相隔60.03秒，各5,221行，内容摘要一致。候选通过原行数门禁，基准为5,218行。Raw原检查通过，绑定当日物化`7950694`。

原Silver传感器当时尚未到22:00，预检无该日任务，按批准范围手动提交原Silver任务`adde4421-8ad1-4009-9bc6-d3d092ededd7`，于17:16:02成功。原标准化检查通过，绑定当日物化`7950722`，并核对其引用的Raw SHA-256与本次Raw一致。

两份正式文件分别为336,266和336,242字节，Parquet元数据均为5,221行，读取期间文件未变化。恢复范围仅为10月27日的两层数据。本轮临时请求、响应和核验文件在收尾时清理，正式运行记录及交付收据作为验收依据。

<a id="moneyflow-ths-daily-null-visibility"></a>

## 79. 同花顺个股资金流向按日空值查看（2026-11-11）

本节保留最初NULL记录方案、代码核对和历史样本。当前实施统一见第82节，尤其以两个Raw metadata字段、缺码小于25和仅手动补Raw为准；本节未知字段范围不因新增名单而自动获确认。

### 79.1 已确认目标与当前差距

管理员要求每天更新完成时，把有空值的股票代码放进当天的一个metadata字段。本节此前将名单归属Silver，是设计错误。源端字段缺值在Raw采集时就已存在，Raw补数应能直接从本层记录了解这些缺值，Silver尚未完成也应能查看Raw已下载记录的字段缺值。因此，本轮修订记录位置为同花顺个股资金流向Raw资产 `raw_tushare_moneyflow_ths` 指定交易日的物化metadata。

当前 `defs/checks/moneyflow_ths.py` 的 `_check` 只记录检查结果、行数、文件路径和分区。`defs/checks/moneyflow_daily.py` 检查字段合同、日期、主键、行数及 Raw/Silver 一致性，尚未按业务字段统计空值或输出完整缺失股票清单。现有 `failed_row_count=0` 表示原检查未发现违反其合同的记录，不能用它推断所有可空字段都有值。

2026-11-11 09:28（北京时间）对11月4日的源端只读复核，通过原2000行分页收到2000、2000、1218行，合计5,218个唯一日期与股票代码组合。13字段通过原Raw逐页校验，10个数值字段均未见NULL或NaN。此结果只覆盖该日一轮源端读取，正式两轮稳定性及两层补数须另行验收。11月4、5、6、9、10日的连续文件缺口继续按实际日期验收。第77节的源端NULL保留问题已确认为本次记录方案的前置事项，须在正式接入验收时覆盖该真实错误路径。

### 79.2 每日物化metadata记录方式

使用一个metadata字段 `goldenshare/null_value_codes`，值为排序、去重的股票代码JSON数组。一天有多只股票存在空值时全部列入，一只股票存在多个空字段仍只记录一次。没有空值时保存空数组。管理员在DG的 `raw_tushare_moneyflow_ths` 资产选择交易日，打开对应Raw文件版本的物化metadata查看名单。Dagster支持用JSON元数据展示这类数组。[Dagster元数据文档](https://docs.dagster.io/api/dagster/metadata)

当前 `defs/assets/moneyflow_ths.py` 的Raw函数已经把日更结果交给 `_result → build_materialization_metadata`，后者对额外字段统一加 `goldenshare/` 前缀。新增名单沿此现有链路保存，并绑定本次发布Raw的文件摘要。页面查看和Raw补数定位直接读取Raw自己的事件记录。此字段描述本次Raw文件中的源端字段缺值，原Raw检查和下游使用条件仍分别按现有合同判断。

### 79.3 名单语义、待确认范围及拟实施位置

名单记录源端已返回、并被保存进本次Raw文件的记录中，纳入统计的业务字段有NULL的股票代码。当前合同13列扣除交易日、股票代码两个必填字段，得到股票名称和10个数值字段共11个可空业务字段。股票名称起初未获确认，管理员现已明确纳入；最终NULL统计范围为上述11个可空业务字段。交易日和股票代码缺失仍按原合同拒绝，合法零值及负值保持原语义，大单、中单、小单净流入占比的合计不作为完整性条件。名单只存股票代码。

| 当前代码位置 | 本步职责与影响 |
| --- | --- |
| `defs/io/moneyflow_daily_raw_writer.py` | 复用原两轮来源采集和候选校验，保留源端NULL，提供计算名单所需的已验证Raw候选 |
| `defs/io/moneyflow_daily_update.py` | 在既有单日Raw更新中，只为 `moneyflow_ths` 生成名单，并使其对应本次发布文件，保持原发布锁和文件版本核验 |
| `defs/assets/moneyflow_ths.py` | 复用 `_result` 将名单写入本次Raw物化metadata |
| `defs/checks/moneyflow_daily.py` | 复用现有文件和转换核验，保持原检查合同 |
| `defs/run_contracts/asset_column_schemas.py` | 读取现行字段名称、类型和可空规则，保持源值语义 |
| `defs/run_contracts/metadata.py` | 复用 `build_materialization_metadata` 承载本数据集名单 |
| `defs/paths.py` | 通过 `raw_moneyflow_path` 获取单日精确文件 |
| `tests/test_moneyflow_moneyflow_ths.py`、`tests/test_moneyflow_ths_definitions.py` | 核验名单、物化metadata和现有日更合同 |

本轮使用 `codegraph_explore` 核对 `raw_tushare_moneyflow_ths → update_daily_moneyflow_raw → build_daily_moneyflow_raw_candidate` 及Raw结果到物化metadata的传递，确认Raw已有可扩展的结果入口。共享采集、发布和metadata函数仍有其它资金流消费者，开发前须针对最终实现完成定向影响面核验。

### 79.4 查询范围与性能依据

正式Raw路径使用 `/Volumes/datasource/data_lake/raw/tushare/moneyflow_ths/trade_date=<交易日>/part-000.parquet`。生成名单复用原Raw执行连接，对完成原两轮一致性核验的单日Raw候选做SQL筛选，并使输出名单对应实际发布的Raw内容。若续跑时候选已提升，先按原checkpoint和摘要核对正式Raw，再从该版本恢复名单。名单计算不得读取Silver或按日期通配符扩大为历史扫描。DuckDB的 `512MB`内存、1线程和关闭spill来自现有Raw候选连接配置。

| 动作 | 可核对的读取或输出范围 |
| --- | --- |
| 生成名单 | Raw更新过程中对单日文件执行一次筛选，按最终确认字段的 `IS NULL` 条件筛选，按股票代码去重、排序，仅返回代码列 |
| 行数范围 | 原文件合同 `MONEYFLOW_MAX_ROWS_PER_ROUND=20000`，有效单日最多20,000条股票记录，名单最多同样数量 |
| 源端及数据库访问 | 名单计算复用已采集Raw，本计算本身新增的Tushare和Prod请求数均为0，Raw采集继续沿原请求规则 |
| Raw补数定位 | 查询指定日Raw的当前文件版本及其物化metadata，从本层取得有空值的代码；旧记录无名单时按尚未记录处理 |
| 页面打开成本 | 读取所选物化记录中已有的metadata，打开页面引起的Lake文件扫描数为0 |

5,218行是11月4日源端实测，不能作为所有日期的行数上限。实际列读取字节数、生成名单耗时、代码数组序列化字节数及Dagster事件体积尚未测量，当前不填写估计值或保证值。开发前以独立NULL/零值/负值样本核验查询，再按现行20,000行合同核验输出规模，取得有依据的预算，并计入Raw采集后的校验、中断续跑及最终验收成本。现有 `read_moneyflow_update_control` 对receipt和发布checkpoint使用64KiB读取上限，完整名单进入物化metadata，不能直接塞入这些受限控制文件。若需真实Lake计时，限定一个指定日期、一份Raw文件和上述字段投影，复用只读授权进行有界测量。

### 79.5 状态、修订、失败与验收

旧Raw事件缺少 `goldenshare/null_value_codes` 字段表示当时没有记录此项，不能解释为当天没有空值。只有成功检测后写入的空数组才表示对应Raw文件在统计范围内没有字段缺值。名单生成失败时不得用空数组替代。原Raw物化后的正式检查可能再发现异常，管理员仍须结合原任务和检查判断Raw是否完成、是否可供Silver使用，名单本身不能代替这些检查。

名单归属于Raw物化记录，复用该记录的交易日、运行时间和 `goldenshare/file_sha256` 关联本次发布Raw。源端补齐后，按目标日重新下载并校验Raw，更新Raw及其新物化metadata；某股票在全部统计字段均已有值时从新名单中移除，仍有空值则继续保留。Silver随后依据更新后的Raw整理，并沿原检查核对两层逐字段一致。旧Raw物化记录保留当时名单并遵守现行Dagster事件保留规则。生成名单及异常续跑须受现有发布锁和版本核验约束，失败不得回滚已提交业务文件；metadata持久化失败后的准确终态和续跑步骤仍须在开发前补齐验证。

后续测试至少覆盖全部有值、单字段为空、多字段为空、最终确认的名称处理、合法零值和负值、去重排序、旧记录无字段、Raw文件缺失、Silver尚未生成也能查看Raw名单、名单定位不读取Silver、源端补齐后的Raw名单修订及中断续跑。预期名单使用可人工核算的独立样本，核验最终Raw物化metadata中的实际值及文件对应关系。正式页面验收需看到指定交易日的实际Raw物化记录，本步尚未实施或执行正式更新。

### 79.6 当前状态

管理员已确认由Raw记录源端字段缺值，Raw补数使用本层记录，Raw更新后刷新名单，再由Silver消费更新后的Raw。空值检测已确认包括股票名称及10个数值字段。源端NULL保留接入的具体实现、事件体积和失败续跑等审计事项仍须补齐，当前仅更新原方案与LLD。

### 79.7 已确认的采集和Silver接续原则

源端JSON null必须在采集入口保持为Python None，写入Raw和Silver后仍为NULL。真正的NaN和无穷值按原合同拒绝。当前 `TushareResource.call` 经第三方Tushare SDK创建pandas表格，会使数值列中的源端null失去原始含义。本次设计采用直接解析源端JSON的方向。仓库已有 `orchestrator/tushare_download` HTTP实现，`source_response.py` 的JSON解析保留None，并拒绝非有限常量；当前该组件仅注册 `stk_factor_pro`，同花顺个股资金流向尚未接入。正式开发前须按其完整源合同和业务入口完成接入设计、性能及真实边界验证，不能直接宣称可替换。

管理员已明确要求去掉Silver任务启动时重复确认Raw物化记录、成功检查及对照该记录摘要的步骤。当前对应代码为 `defs/assets/moneyflow_ths.py` 中Silver函数调用 `asset_readiness_status`、获取最新Raw物化记录并检查其摘要。设计调整后，Raw是否可用由Silver sensor在提交前判断，Silver任务直接消费本次加工实际读取的Raw。Silver结果仍需如实记录其使用的Raw版本，原候选校验、发布与两层逐字段一致性检查分别验收。具体代码点和影响面须在开发前补齐，不能把源数据版本记录再次实现成已删除的就绪检查。

管理员已明确提出取消Silver sensor独立的22点限制，理由是有可用Raw时应立即进入接续判断。当前公共选择器 `evaluate_moneyflow_update` 对Raw和Silver均使用22点判断，且要求最近10交易日全部登记，今天未登记可能阻挡其它已有Raw的日期。后续设计需让Silver针对可接续的Raw日期独立判断，登记时间的最新提议见后续讨论。此项修改范围先限于本次讨论的同花顺个股资金流向，共用选择器的其他消费者须做影响面审计。

管理员已进一步确认第80节的两项方向。第一项是Raw成功事件自动接续目标日Silver，覆盖历史日期空值补数；第二项是20点登记，以及同接口、指定目标日、投影股票代码和交易日的源端代码齐备预检。预期股票集合、失败重试和实现迁移等细节仍须核验补齐，当前没有修改运行代码或正式状态。

<a id="moneyflow-ths-source-readiness-discussion"></a>

## 80. Raw补数自动接续与20点源端预检方案（2026-11-11）

本节保留最初确认过程。20点登记及Raw成功接续Silver的方向继续有效，源端覆盖的放行条件改按第82节小于25只执行；对已成功Raw的缺口不增加自动回查。

### 80.1 已确认的Raw成功后接续同日Silver方案

管理员已同意让现有Silver sensor根据 `raw_tushare_moneyflow_ths_update_job` 的成功事件接续 `silver_moneyflow_ths_update_job`，传递该次Raw更新的目标交易日。日更和历史日期补数都沿同一Raw更新入口完成。当前原Raw任务包含采集、发布及对应阻断检查，正式任务成功表示这些步骤已完成。Dagster原生 `run_status_sensor` 支持监控指定任务成功并请求另一个任务，任务分区可从上游运行标签取得。[运行状态sensor文档](https://docs.dagster.io/api/dagster/schedules-sensors)

sensor提交前确认该日Silver尚未使用当前Raw内容，以交易日和Raw内容摘要组成去重依据，复用现行run key构建能力。Raw再次运行但内容没有变化且Silver已齐备时跳过；Raw内容因空值补齐而变化时接续目标日Silver。接续由成功Raw的日期驱动，不将历史补数日期排除在最近10交易日窗口之外，也不再等待22点。Silver任务执行时消费实际正式Raw并如实记录所用版本，去掉第79.7节已明确删除的重复就绪查询。

具体实现须先审计现有sensor类型、已有游标和成功事件消费位置。若采用原生运行状态sensor，需设计同名sensor的游标切换和停止期间成功事件的恢复，不能把现有JSON游标直接当作新类型游标读取。提交回执不明时先查已有同日期、同Raw版本的Silver任务，避免重复提交。Silver失败后保留Raw和失败记录，从Silver恢复；同一run key在Dagster只创建一次任务，不能把重复返回同一个key宣称为自动重试。失败重试方式及预算待后续讨论固定。

本节接续目标及成功事件驱动方向已确认，尚未切换sensor类型、游标或开关，原生成功事件接续和上述异常路径尚未做运行验收。

### 80.2 两字段源端预检的实际证据

管理员提议以同接口、目标日期和股票代码集合判断源端是否齐备。2026-11-11 12:49—12:52（北京时间）先用Tushare MCP请求 `moneyflow_ths(trade_date=20261110, fields=ts_code,trade_date)`，再通过DG当前 `TushareResource.call` 以同日、同两字段和原2000行页大小复核。DG页偏移0、2000、4000分别返回2000、2000、1210行；总计5,210行及5,210个唯一代码，日期全部为20261110，沪市2,312个、深市2,898个，没有北交所代码。两个调用入口的数量和交易所分布相同。本轮只读取这两个字段，没有据此验收数值字段。

对同一目标日的正式股票日线文件，仅查询代码集合及集合差异计数，并对沪深差异取三个代码样本。结果如下。

| 交易所 | 同日股票日线代码数 | 源端两字段返回代码数 | 股票日线有、源端无 | 源端有、股票日线无 |
| --- | --- | --- | --- | --- |
| 上海 | 2,315 | 2,312 | 3 | 0 |
| 深圳 | 2,903 | 2,898 | 5 | 0 |
| 北京 | 355 | 0 | 355 | 0 |
| 合计 | 5,573 | 5,210 | 363 | 0 |

三个沪深差异样本为联亚药业 `301569.SZ`、绿控传动 `301655.SZ`、欣兴工具 `301677.SZ`。当前股票基础信息记录其上市日期分别为2026-10-15、2026-08-20和2026-07-30，均早于目标日。源端没有这些记录的原因本轮尚未确认，不能将其当作合法排除项。

同日目标日期过滤后的股票基础信息全状态快照和当前上市快照均有5,580个代码，其中沪市2,319、深市2,906、北交所355。它们与实际股票日线代码集合也不完全相同。股票基础信息文件更新时间为11月10日17:16/17:18，股票日线为17:37。数量及集合差异来自本轮只读查询，不把“当前上市”默认等同为目标日资金流应返回范围。

以上事实证明两字段请求可以执行，也证明预期代码集合仍需定口径。它们不能证明源端应该包含哪些交易所、停牌股票或其他特定证券。正式门禁必须先以独立来源及已核实接口覆盖规则确定预期集合，不能直接将本次实际返回集合认定为齐备集合。

### 80.3 已确认的20点登记和Raw日更预检流程

Raw和Silver当前共用 `cn_a_moneyflow_ths_trade_days`，登记一次目标日期即可供两层使用。管理员已确认由原登记器在交易日20点起登记当天，Raw sensor随后对准备同步的目标日执行源端预检。Silver继续响应Raw成功事件，已有历史分区的补数接续全天判断。20点表示登记和开始探测的时点，实际Raw更新时间取决于源端何时满足齐备条件。

对于目标日T，先由独立来源形成该日预期代码集合，再使用完整的 `moneyflow_ths` 源接口合同请求同接口，仅投影 `ts_code` 和 `trade_date`。按接口分页取齐，验证返回日期为T且代码非空、无重复，分别计算预期集合缺少的代码和源端多出的代码。按第82节现行确认口径，缺失0至24只且其它条件正常可提交，25只及以上等待；同日合法停牌额外记录保留，不要求两个集合完全相等。源调用失败或超过本轮预算也不提交，保留清楚的sensor评估原因。

预检只覆盖“是否少了整条股票记录”。已返回股票记录中允许为NULL的业务字段按第79节保留并记录Raw metadata，不能把两字段预检通过解释为全部数值字段已有值。正式Raw采集仍取完整业务字段，并在候选发布前核对实际下载代码集合，防止预检后缺码达到25只仍被发布；两轮稳定性、原字段、日期和主键检查保留，同花顺个股原20%历史行数阻断已决定从链路彻底移除，实施范围见第82节。

预检范围先限一个准备同步的目标日期，避免每次sensor评估重新请求最近10天。原日更请求页大小是2000，本轮5,210行样本需要三次分页请求，少取字段没有减少这三次请求。后续需核定探测间隔、单轮请求和耗时上限、分页中断恢复及配额影响，明确预检消耗和正式Raw尝试次数分别计量。现行600秒评估间隔只能作为当前事实，不能未经测量直接认定满足新增源调用预算。

### 80.4 待讨论和开发前审计事项

| 项目 | 当前事实与需确定内容 |
| --- | --- |
| 预期代码集合 | 管理员已决定在本数据集完整度检查中排除北交所，并同意合法停牌股票额外返回。沪深应交易集合按目标日确定，上市退市边界及权威来源仍须核准；覆盖小于25只的明确条件及其它当前口径见第82节 |
| 20点的配置范围 | 当前 `MONEYFLOW_REGISTER_START=22:00` 被七个资金流数据集共用，本次先讨论同花顺个股资金流向，不能直接修改共享常量扩大到全部消费者；配置落点与消费者清单须审计 |
| 两字段投影 | 当前新下载组件 `DownloadTask` 没有投影字段输入，`RequestBuilder.build_page` 固定请求完整合同字段。需要在保留完整13字段源合同的前提下设计两字段预检，不能新增同数据集的两字段子合同，也不能宣称现有组件已支持直接接入 |
| Silver事件接续 | 确定现有sensor身份、游标迁移、去重、失败重试和历史目标日处理，保留已拍板的去掉启动时重复检查及独立22点限制 |
| 性能和验证 | 核对源请求超时与sensor执行预算，测量预检开销，覆盖错日、重复、缺少/多出代码、源端延迟及预检后实际下载变化的反例 |

本轮只更新原方案和LLD，并完成上述指定日、指定字段的真实只读核验。第79节及本节两项总体方案已获管理员确认，预期股票集合与实施细节仍在核验，未修改运行代码或执行正式写入。

<a id="moneyflow-ths-history-coverage-20261111"></a>

### 80.5 六个交易日源端覆盖回溯结果

管理员同意前述两项方案后，要求再向前回溯几个交易日。2026-11-11 13:37完成11月3、4、5、6、9、10日的同接口核对，日期来自正式SSE交易日历。使用DG当前 `TushareResource.call`、原2000行页大小，仅投影 `ts_code` 和 `trade_date`，每个日期三页，共18次源请求。所有返回日期均为请求日，六天重复代码数均为0。本轮以同日正式股票日线代码集作为独立对照，不将其预设为最终资金流预期范围。

| 目标日 | 沪深股票日线唯一代码 | 资金流源端唯一代码 | 沪深日线有、源端无 | 源端有、沪深日线无 | 同日北交所日线代码 | 源端北交所代码 |
| --- | --- | --- | --- | --- | --- | --- |
| 2026-11-03 | 5,216 | 5,218 | 1 | 3 | 354 | 0 |
| 2026-11-04 | 5,218 | 5,218 | 1 | 1 | 354 | 0 |
| 2026-11-05 | 5,217 | 5,219 | 0 | 2 | 354 | 0 |
| 2026-11-06 | 5,218 | 5,219 | 0 | 1 | 355 | 0 |
| 2026-11-09 | 5,218 | 5,218 | 1 | 1 | 355 | 0 |
| 2026-11-10 | 5,218 | 5,210 | 8 | 0 | 355 | 0 |

沪深缺少代码及日期如下。名称和上市日期取自本轮股票基础信息快照；当前名称仅帮助识别，不用于判断历史资金流覆盖。

| 股票代码 | 股票名称 | 上市日期 | 本轮源端缺少的交易日 |
| --- | --- | --- | --- |
| `002731.SZ` | 萃华退 | 2014-11-04 | 11月3、4日 |
| `301569.SZ` | 联亚药业 | 2026-10-15 | 11月10日 |
| `301655.SZ` | 绿控传动 | 2026-08-20 | 11月10日 |
| `301677.SZ` | 欣兴工具 | 2026-07-30 | 11月9、10日 |
| `301688.SZ` | 格林生物 | 2026-09-02 | 11月10日 |
| `301716.SZ` | 鸿富诚 | 2026-09-29 | 11月10日 |
| `601091.SH` | 沈鼓集团 | 2026-09-17 | 11月10日 |
| `688827.SH` | N钶锐 | 2026-11-10 | 11月10日 |
| `688828.SH` | 国仪公司 | 2026-08-11 | 11月10日 |

11月10日缺少的八只股票中，除当天上市的 `688827.SH` 外，其余七只均有11月6日股票日线；该日资金流源端覆盖了全部沪深日线代码，因此这七只在11月6日已有源端记录。这不支持将它们解释为固定不覆盖的股票集合。

13:40通过同一DG入口，追加三个按股票代码、11月3日至10日区间、仍只取代码和交易日的请求，确认批量缺口不是一次分页对比偶然造成。

| 区间请求代码 | 实际返回交易日 |
| --- | --- |
| `002731.SZ` | 11月5、6、9、10日，仍缺3、4日 |
| `301677.SZ` | 11月3、4、5、6日，仍缺9、10日 |
| `002623.SZ` | 六个目标交易日全部返回 |

另用Tushare MCP按单股和相同区间请求，北交所安徽凤凰 `920000.BJ` 与11月10日上市的 `688827.SH` 均返回空数组。北交所结果仅说明这六天样本未返回，官方当前接口说明没有明确写出北交所覆盖边界，本轮不能据此宣称永久不支持。[Tushare接口说明](https://tushare.pro/document/2?doc_id=348)

源端相对股票日线额外返回的代码，逐日查询正式 `silver_stock_suspend_daily`，结果全部是 `suspend_type='S'` 且 `suspend_timing` 为NULL的全日停牌记录。

| 目标日 | 源端额外返回的全日停牌股票 |
| --- | --- |
| 11月3日 | `000972.SZ`、`002623.SZ`、`601326.SH` |
| 11月4日 | `002623.SZ` |
| 11月5日 | `002623.SZ`、`300237.SZ` |
| 11月6日 | `002623.SZ` |
| 11月9日 | `002623.SZ` |
| 11月10日 | 无 |

例如11月4日两边沪深代码数同为5,218，但股票日线有而源端无的是 `002731.SZ`，源端有而股票日线无的是全日停牌的 `002623.SZ`。仅比较数量会漏掉这个差异；直接比较集合完全相等，又会把源端返回的合法停牌记录一并判为不齐备。

这与第80.3节“使用哪个独立预期集合做完全匹配”的范围直接相关。管理员已同意用目标日应交易股票衡量覆盖，并允许源端额外返回同日合法停牌记录，进一步明确北交所从本数据集预期集合排除。该排除来自管理员的维护范围决定，不把六日样本扩大为接口永久能力结论。源端少数缺口的放行条件已经按第82节固定为小于25只，当前尚未修改运行代码。

补充物理事实为11月3日现有Raw文件footer只有4,638行，本次源端返回5,218行，行数相差580。本轮没有做该Raw的完整业务值比对，也未重写文件，不能把行数差直接宣称为已修复的代码缺口。其余五个目标日Raw文件仍缺失。

审计范围合计为18次按日分页、3次DG逐股区间请求和2次MCP单股区间请求。单日处理计时包含该日源请求、代码差集统计和Raw footer查询，六日合计1.795秒，排除解释器启动、交易日历读取、跨日诊断和MCP请求；它是本次样本实测，不是源端耗时保证或正式sensor预算。本轮源请求只取两个身份字段，未验收资金流数值字段的空值或精度。结论和执行结果保留本节，临时脚本及审计结果收尾清理。

<a id="moneyflow-ths-partial-source-sync-proposal"></a>

## 81. 先保存已有数据建议的讨论收口（历史记录）

此前曾建议取消缺失必须为零的条件而不另设缺失数量上限，并讨论对已成功但名单非空的日期自动回查。管理员最终明确小于25只的放行条件，并决定不增加自动回查、由自己手动补Raw。原建议不再作为开发或正式执行依据，当前完整口径见第82节。

此前已发现的实现差距继续保留：现有Raw整体替换候选，尚未实现第82节已确认的合并规则；原任务来源收据与最终文件行数须各自如实记录，但不新增逐行来源追踪；共用选择器有七类资金流消费者，不能顺带修改其它数据集。缺失名单仍位于Raw，而非Silver；原源端NULL转换问题仍是前置修复。对应实施落点和待确认事项已收敛到第82节，不以另建入口绕过。

<a id="moneyflow-ths-manual-gap-repair-decisions"></a>

## 82. 同花顺个股资金流向当前实施口径（2026-11-15，阶段6正式验收完成）

### 82.1 范围、状态与依据

本节与[原方案第86节](dagster-moneyflow-tushare-onboarding-plan-v1.md#moneyflow-ths-manual-gap-repair-decisions)共同收敛已确认决定，替代第79～81节中不一致的讨论。只涉及同花顺个股资金流向 `moneyflow_ths`：Raw资产 `raw_tushare_moneyflow_ths`、Silver资产 `silver_moneyflow_ths`、原Raw/Silver更新任务、共用日期分区及本数据集sensor。名称、其它资金流数据集和Prod链路不因本节改变。

本轮已核对当前代码，使用 `codegraph_explore` 覆盖Raw/Silver更新、资产入口、共用选择器和行数判断。共用 `evaluate_moneyflow_update` 有七个资金流家族消费者，Raw/Silver更新及metadata helper也有其它消费者，后续不能直接修改共用22点常量或放宽所有数据集。原同花顺概念、行业资金流向是否停用没有形成执行决定。

本节补数主链的设计准备已经完成：完整流程和消费者范围见第82.13节，实施前配置及有界性能证据见第82.14节，Raw暂时源不齐和THS错误映射的确认见第82.15.3、82.15.4节，Silver保留原标识及不做旧提交迁移见第82.16节，新增阶段0.5及其与阶段1的测量、测试衔接见第82.17节。本次已确认事项均有实现位置、边界和验收要求，没有尚待管理员拍板的业务事项；进程复用仍是待实测后判断的候选，不是已确认的实施选型。阶段1～4已完成代码及隔离验收，第三阶段结果见第82.22节，第四阶段的Silver成功接续、独立更新流程及重复检查删除见第82.24节；阶段5整链、指定日真实源只读核验和独立审计已完成，见第82.26节。阶段6正式切换、两个成功监听器初始化、2026-11-10单日Raw自动接续Silver及独立审计已完成，四sensor恢复RUNNING，详见第82.27.11节。分页JSON清理按第82.12节实现，其本次正式自动清理结果也已在第82.27.11节验收。原七资金流P5多真实交易日观察和最终运行说明仍保留，不将单日人工Raw计入三日真实自动更新验收。历史证据继续按其记录日期解释，不据旧文档推断当前Dagster实际开关或加载状态。

### 82.2 日期、预期范围和缺失计数

1. 自动日更使用上海时区。Raw与Silver共用 `cn_a_moneyflow_ths_trade_days`，从交易日20:00起登记一次当天分区，Raw sensor随后检查源端。20点是开始登记及探测时间，不是保证更新成功的时点。
2. 对照目标交易日沪深A股应交易代码，排除北交所。历史补数按所选历史交易日核对，不使用执行当天上市状态。源端额外返回同日合法停牌股票时保留，不能以“股票日线没有该代码”直接判错；停牌事实只从现行最终 `silver_stock_suspend_daily` 按目标日期核验。
3. 预检调用同一 `moneyflow_ths` 接口，使用目标日期，仅请求 `ts_code`、`trade_date`，按既有分页规则完整取齐。预期集合确定复用 `defs/stock_trading_universe.py:stock_trading_universe_ctes`，取目标日上市期间的沪深A股，减去最终全日停牌股票；不从资金流回包或股票日线实际已有代码反推。生命周期和目标日最终停牌按现有检查核验；来源不可用、集合为空或未算完则等待，不拿小集合放行。步骤见第82.13.2节。
4. 缺失代码为“目标日应交易的沪深代码减本轮实际返回唯一代码”。先验证返回日期、空键和重复，再计算差集；合法停牌额外代码不能抵消缺失，不能只比较两边总行数。

| 本轮检查结果 | 动作 |
| --- | --- |
| 缺0至24只，分页、身份和响应正常 | 可提交目标日Raw任务 |
| 缺25只或更多 | 不提交本轮Raw日更，在sensor评估中说明数量和等待原因 |
| 源调用失败、空响应、分页未结束、无有效字段、缺列、错日、重复或非法主键 | 不按缺失容忍放行，保留准确原因，按相应既有失败规则处理 |
| 其它未允许的多出代码 | 不能自行归为合法停牌或裁掉后放行，先按源合同核验 |
| 已返回记录中存在字段合同允许的NULL | 不计入缺整条记录的25只限制，按第82.4节处理 |

25是管理员指定的业务上限，严格含义为“缺失数 < 25”，不写成“≤25”，不转成没有依据的百分比或源端完整保证。达到25只后尚未保存Raw，就没有本次成功Raw物化metadata；sensor保留等待原因，不能为展示缺口伪造成功物化或空文件。

自动预检只是提交条件。Raw实际完整下载后的候选还须执行相同目标范围和小于25只判断，防止预检缺24只、下载时变成25只仍被发布。之后按最终保存Raw计算名单。本次已确认旧行保留与按字段合并，不能以合并后仍有旧记录为由绕过本轮源端覆盖检查。

### 82.3 完整下载、NULL和校验的职责

正式Raw继续请求现行完整13个业务字段。源字段、源类型及单位沿用 `RAW_TUSHARE_MONEYFLOW_THS_SCHEMA` 和[同花顺个股资金流向源说明](/Users/congming/github/goldenshare/docs/sources/tushare/股票数据/资金流向数据/0348_个股资金流向（THS）.md)，不建立同一接口的两字段子合同，不新增本地辅助列到源合同中。两字段预检是请求投影，不能代替正式下载全部业务字段。

源端JSON null在读取入口保持为Python None，Raw及后续Silver仍保留NULL；真正NaN和正负无穷继续拒绝。此前准备阶段发现的THS经SDK DataFrame及注册仅有股票技术因子专业版的问题，已由阶段1解决：THS worker复用单次HTTP/JSON解析，完整13字段合同已登记，RequestBuilder支持内部字段投影；DownloadTask和运营输入保持不变。TushareResource及其它六类资金流仍保留原SDK行为，没有将所有NaN一概替换为None。实现及验收见第82.19节；阶段2已在原sensor接入同一两字段预检，完整Raw下载继续使用13字段。

原完整分页、两次独立读取、两轮内容稳定性、日期/唯一键/类型/精度及候选文件校验继续保留。缺失股票容忍只放宽明确的覆盖差集，不能吞掉请求失败、分页错误或字段错误，也不重算源端净额、不填零、不要求大中小净占比合计为100%。

“后置检查”在本方案只指原任务已有的正式检查，不是新加补数扫描：
- Raw任务包含 `raw_tushare_moneyflow_ths_file_contract_check`，核对同日Raw文件合同；任务整体成功须包括它通过。
- Silver任务包含 `silver_moneyflow_ths_standardization_check`，核对交易日转DATE，以及其它字段、NULL、行数与该日实际Raw逐字段一致。

Raw物化事件可能早于原正式检查完成，所以看到文件或metadata不等于本次Raw任务成功，也不能据此提前提交Silver。

### 82.4 两个Raw metadata字段

| 字段 | 当前确认的含义 |
| --- | --- |
| `goldenshare/missing_record_codes` | 目标日应交易沪深股票中，最终保存Raw没有整条记录的股票代码 |
| `goldenshare/null_value_codes` | 最终Raw已有记录中，纳入统计的业务字段存在NULL的股票代码 |

两个字段均为去重、排序的代码JSON数组，属于对应日期Raw物化记录，关联实际Raw文件摘要。股票多字段NULL只列一次，合法零值和负值不列入；两份名单不能合并，也不能把NULL股票算作缺整条记录。管理员已明确股票名称也计入，最终统计范围为股票名称和10个数值字段共11个可空业务字段；任一字段为NULL即列入该代码。日期和股票代码本身是必填键，不通过记入NULL名单来接收非法行。

名单生成读取本次最终Raw候选或经checkpoint验证的已发布同版本Raw，不读取Silver，不为发现缺口重扫历史。页面查看直接读已保存metadata。补数重新计算名单，已补出的代码或全部统计字段都有值的代码才从对应新名单移除；旧物化记录保留当时事实。

只有成功计算并保存的 `[]` 才表示该版本无相应欠缺。旧事件没有字段表示未记录，计算失败或预期集合未知也不能伪装成 `[]`。两个名单描述欠缺，不替代任务及正式检查结果。合法范围内名单非空不阻断成功Raw后的Silver。

当前 `defs/assets/moneyflow_ths.py` 的 `_result → build_materialization_metadata` 已有额外结果传递入口，后续沿该入口承载这两个字段。当前receipt和发布checkpoint读取有64KiB上限，完整代码数组不能直接塞入这些控制文件。名单必须与实际保存版本对应，不能只保存sensor预检时的名单。

### 82.5 人工补Raw与明确不做的自动回查

管理员已决定自行查看欠缺并手动补数，不增加按metadata自动回查和自动补Raw。不得因已成功Raw的任一名单非空就周期性请求源端、重跑该日或新增回查窗口/频率/次数。尚未成功的当日日更继续检查源端和处理既有允许的暂时失败，这不是对已成功Raw的自动补缺。

人工操作复用现有 `raw_tushare_moneyflow_ths_update_job`：在DG选需要补数的已登记日期分区，例如 `2026-11-10`，发起新运行。当前Raw资产直接传入 `trade_date=context.partition_key`，不需要在运行配置中再写一份日期，也不新增日期、股票名单或“是否补数”业务输入。日期未登记先按现有流程处理，不能以配置文字绕过分区。[Dagster日期分区说明](https://docs.dagster.io/guides/build/partitions-and-backfills/partitioning-assets)

现有采集函数按目标日期完整分页重新获取13字段，不具备按metadata名单定点下载模式。本次不另建补数job。人工发起不要求先手工执行sensor，也不等待20点或22点；完整下载候选在任务内承担同样的小于25只覆盖判断和其它原质量检查，不能因绕过sensor而绕过条件。

手动补数按目标交易日和股票代码合并：本轮通过合同检查的非NULL值采用新值，本轮NULL保留旧非NULL值，本轮未返回的旧行保留，新合法行补入。名称和10个数值字段均遵循该规则，合法零值和负值也属于可采用的新值。两个名单重新按最终Raw计算，不因失败破坏原文件或清空名单。详细边界见第82.10.1节。当前源码仍整份替换，已确认规则尚未实现，不能把选择日期运行等同于合并保护已上线。

### 82.6 Raw成功后自动接续Silver及手动恢复

日更及人工历史日期补Raw完整成功后，由原 `raw_tushare_moneyflow_ths_update_job` 的成功事件接续原 `silver_moneyflow_ths_update_job`，使用该次Raw任务的目标交易日。只有物化事件、失败或取消均不触发。接续不受22点、20点或最近10交易日限制。

同日同一Raw内容只自动提交一次：从未提交且Silver未齐备时首次提交；已有运行中、排队、成功、失败或取消的自动提交时均不重复提交。相同事件重复消费也只核对已提交结果。失败、取消或文件检查失败一律由管理员在原Silver job选择同日分区手动运行，不自动重试、不重新下载成功Raw、不添加重试次数、退避间隔或补跑队列。后续真正不同的Raw内容完整成功，才构成另一次首次自动更新，不视为对旧失败的自动重试。

Silver任务启动时删除再次查询Raw物化、成功检查以及对照该物化摘要的重复就绪步骤；同花顺个股改用独立Silver更新流程，不再调用要求`expected_raw_hash`的共用整段流程，不能把重复检查藏到下层。原共用函数仍服务其它五类资金流向，保留它们的参数和现有行为；只抽取确实相同的候选生成操作继续复用，不把摘要参数改成可选或新增数据集开关。保留实际输入文件摘要、候选安全发布、交易日转DATE、NULL和业务值保真，以及实际Raw/Silver逐字段一致性检查。具体拆分见第82.23节。人工Silver同样从实际Raw加工，不增加第二个日期或版本业务参数。

管理员确认任务使用现有单队列，文件不从其它途径修改。本次不为人工交错补数设计并发处理，不改队列，不新增锁、版本副本、并发状态表或等待新Raw版本的逻辑，也不要求相应极端场景测试。原有writer互斥和单文件安全发布继续沿用，不把已有文件安全措施扩展成新的并发方案。

普通sensor改为同名原生成功事件sensor时，按第82.13.5节完成一次部署切换；同一次提交若回执不明，沿Dagster已保存请求和原key的查询/复用处理，不换另一标识投递，也不新增项目自己的回执查询或重试流程。这是原生首次提交的结果核对，不是失败重试。当前没有需管理员再选择的Silver重试方案。

### 82.7 文件、观测失败、中断与恢复

正式文件只在 `/Volumes/datasource/data_lake/raw|silver`；候选和执行staging只在 `/Volumes/datasource/data_lake_staging`。继续使用已有writer互斥、完整候选校验、同文件系统逐文件原子提升、checkpoint与幂等核验，不使用旧Lake根或Kopia，不声称Raw和Silver同时原子提交。

发布前失败或取消保留旧文件和旧名单。发布后metadata或正式检查失败，保留已经提交的新文件和真实checkpoint，不回滚、不伪报成功、不接续Silver。管理员再次启动原Raw job时仍选择目标日期，按整日重新下载、核验、合并、生成名单并完成发布和检查；新运行ID使用自己的staging，不无请求继承旧运行。此路径不新增metadata专用修复job或第二套恢复入口，也不承诺恢复时无需源请求。已提交数据作为旧Raw参与合并，避免本次漏返或NULL抹掉已有值；详细分步状态见第82.13.4节。

Raw成功而Silver失败或取消时保留Raw及名单，由管理员手动重跑原Silver job恢复，不自动重试。只有实际缺失已解决才改对应名单；源端仍无数据、取消或停止尝试都不意味着缺口消失。文件内容不变且已正确保存时复用既有正式文件，不为产生新的文件版本而重复写入。

### 82.8 配置与数量预算依据

| 项目 | 已有依据或本次决定 | 使用边界 |
| --- | --- | --- |
| 20:00登记和预检开始 | 管理员明确决定 | 仅同花顺个股自动日更；人工历史补数和成功Raw后的Silver接续不受此时点限制 |
| 缺失数 < 25 | 管理员明确决定 | 预检及实际候选覆盖；不计字段NULL，不按额外停牌股票抵消 |
| 旧20%数量门禁与历史基准 | 管理员确认彻底移除 | 仅本数据集停止读取历史数量基准、比较20%和生成旧判定；不转告警或保留兼容开关 |
| 页大小2000、每轮行数上限20000 | 当前 `run_contracts/moneyflow.py` | 当前Raw来源合同；预检若复用，须明确绑定及超限行为 |
| 两轮间隔至少60秒 | 当前来源采集合同 | Raw完整采集保留，不重复加到Silver或页面查看 |
| 单次源请求30秒、Raw累计最多64次/300秒 | 当前来源合同 | 是当前执行限制，不保证新增预检及补数合并自动满足 |
| 600秒sensor最小间隔、最近10交易日、未完成任务六次尝试 | 当前共用选择器合同 | 不是预检可占用600秒的许可，不转换成metadata驱动自动补缺，也不作为历史Raw成功接续Silver的日期上限 |
| 候选SQL 512MB、1线程、禁止spill | 当前moneyflow候选连接 | 继续有界单日处理；不能当作已测新实现内存或耗时保证 |

设单轮返回N条且按2000行短页结束，在每次完整页仍需继续请求的现有算法下，无重试请求数为 `floor(N / 2000) + 1`，含整除时的空末页。自动日更的一次成功预检加Raw两轮，若三次返回规模相同且没有额外请求，则为该值的三倍；人工整日更新不经过sensor额外预检，Raw两轮为该值的两倍。这是按步骤推导，不是新配额或保证。

2026-11-11审计取得的11月10日历史样本N=5210，三页，故该条件下预检3次加Raw两轮6次合计9次；人工整日重取为6次。2026-11-12源端复查为5218条，页数推导不变，见第82.14节。原60秒稳定等待、网络、候选校验、发布及metadata成本另计，不把请求数当耗时。第80.5节六日合计1.795秒含其它审计动作，只是旧样本实测，不能套作sensor预算。

新增预检必须先核定真实sensor评估时限、源请求取消、分页终止、重试和累计耗时，不能把Raw的300秒预算直接搬到sensor。Raw名单统计、已确认的旧行合并、metadata事件体积、Silver首次接续、人工失败重跑及最终验收的读写和耗时都须计入本步预算。11个可空业务字段对应的NULL名单最多随当前单日行数上限增长，缺整条记录名单成功发布时最多24个；实际序列化和有界耗时已按第82.14节取得样本，不将样本当任意输入的上界。合并处理须计入两轮源候选、最终合并候选及旧正式Raw读取的成本，不为追溯保存旧Raw备份或新增来源清单。页面查看读取已存metadata，不新增Lake扫描。

20点与25只的代码/配置落点确定为本数据集自动化合同，来源、持久化、消费者、关联关系和运维可见性按第82.13.6节统一维护。仅THS生效，不改全局常量使另外六类资金流同时改变，不新增运营开关。实施前时间和体积样本已记录于第82.14节；开发后的真实调用组合继续按第82.13.7节验收，不把样本扩写成性能保证。

### 82.9 代码影响与验收对应

| 当前代码或测试 | 本步需要对账的内容 |
| --- | --- |
| `defs/sensors/moneyflow_ths_sensor.py`、`moneyflow_update_selection.py`、`run_contracts/moneyflow_automation.py` | 本数据集20点登记、有界源预检、缺24/25选择、已成功Raw不自动补缺；共用消费者隔离 |
| `defs/resources.py`、`tushare_download/source_response.py`、`contracts/__init__.py`、`request_builder.py` | 当前SDK转换路径、完整13字段JSON接入、合法NULL与非有限值区分、两字段投影不得另建子合同 |
| `defs/io/moneyflow_daily_raw_writer.py`、`moneyflow_daily_update.py`、`asset_guards/moneyflow_row_count.py` | 真实下载覆盖、已确认按字段合并、仅THS彻底移除20%调用及历史基准依赖、既有源收据与最终文件计数分开 |
| `defs/assets/moneyflow_ths.py`、`run_contracts/metadata.py` | 两个metadata字段与最终文件绑定、删除Silver启动及下层helper的重复事件就绪依赖，记录实际输入版本 |
| `moneyflow_continuation/state.py`及其测试 | 删除THS对row_count_guard的读取/通过要求，以及源行数、源摘要和verification必须等于合并后最终Raw的旧条件；保留实际有效的源下载、最终文件、发布检查 |
| `defs/source_readiness/moneyflow_transport.py`、`moneyflow_request_worker.py`、`defs/stock_trading_universe.py` | 同一采集入口接入HTTP NULL保真；预检2字段和正式13字段分别校验；复用应交易集合，不新增平行入口 |
| `defs/jobs/moneyflow_ths.py`、`defs/partitions.py`、`defs/paths.py` | 保留原job与日期分区输入、目标日传递和正式路径；不另增业务日期参数或补数入口 |
| `defs/checks/moneyflow_daily.py`、`checks/moneyflow_ths.py` | 原Raw文件检查、Silver转换与逐字段一致性继续复用；名单不能代替原检查 |
| `tests/test_moneyflow_ths_sensors.py`、`test_moneyflow_ths_definitions.py`、`test_moneyflow_moneyflow_ths.py`、`test_moneyflow_row_count.py`、`tests/tushare_download/` | 扩展本次边界与真实缺陷回归，不能只以测试通过宣称源接入已验收 |

至少逐条覆盖以下验收；独立字面样本与真实生产者字段合同对应，不从待测helper生成预期：

| 场景 | 必须证明的结果 |
| --- | --- |
| 缺0、24、25只；北交所不返回 | 0和24允许，25不允许；北交所不计缺失，不能误拦正常日更 |
| 两边总数相同但少1只、多1只合法停牌 | 记录真正缺少代码，保留合法额外股票，不把总数相等当齐备 |
| 预检缺24只、完整下载缺25只 | 不发布，不沿用旧预检名单 |
| 请求失败、空响应、不完整分页、错日、重复、缺列 | 不由缺失容忍条件放行，保留明确原因 |
| 原始JSON null、真实NaN/无穷、零值、负值 | NULL保真；真实非有限值拒绝；零和负值不列NULL名单 |
| 无欠缺、多字段NULL、旧物化未记录、统计失败 | 两个名单正确、去重排序；未知与失败不冒充空数组；股票名称NULL必须计入 |
| Raw不缺行但存在NULL，或Raw缺行且其它行有NULL | 分别记录，NULL不占25只额度，Silver不因合法名单非空被永久拦住 |
| 已成功Raw名单非空，多次sensor评估 | 不产生自动补Raw请求，不反复下载该日 |
| 20点后日更、手动历史日期与执行日期不同 | 登记和预检采用本数据集20点；人工任务处理选定日期，不等待22点或改成今天 |
| Raw已有旧行、源端少返回或已有值被修订 | 新非NULL更新、旧NULL填补、新NULL保留旧值、漏返旧行保留；最终名单按合并结果计算 |
| 无历史5日或09-30数量基准，或旧基准检查失败 | 本数据集不再调用/读取旧基准、不受原20%判定影响；满足新覆盖条件继续原质量检查 |
| 来源记录范围与计数 | 不新增逐行/逐字段来源或额外来源metadata；既有receipt记录本轮返回，既有物化行数记录最终Raw |
| 发布前失败或取消 | 旧正式文件和旧物化名单保持，不触发Silver |
| 发布后metadata或正式检查失败 | 保留已提交的新文件和checkpoint，不回滚或伪报成功；不触发Silver，人工重跑原Raw整日任务恢复 |
| Raw成功、内容变化；内容不变且Silver已提交/从未提交 | 新内容首次接续；同内容已提交无论成功或失败均不自动再投；从未提交时允许首次提交 |
| 历史日期Raw成功、单队列正常执行 | 接续目标日不受22点或10日限制，删除重复事件就绪检查，实际输入版本记录准确；不增加人工交错补数并发场景要求 |
| Silver失败/取消、同内容Raw再次成功 | 不自动重试或重投；人工单独重跑原Silver任务，成功Raw不重下 |
| 首次提交回执不明、普通sensor切换 | 只核对原提交标识，不重复创建；新原生游标初始化不补投旧失败，切换后历史日期新Raw成功仍正常接续 |
| 已提升文件后metadata失败，中断续跑 | 不回滚文件、不伪报成功；名单和版本恢复正确，开销纳入预算 |
| 本次修改与其它六类资金流 | 其它消费者的日期、字段、检查和调度行为不被顺带改变 |

正式源验收至少覆盖一个明确日期的最小完整下载链，验证13字段、NULL保真、实际候选覆盖及最终名单；页面验收看到目标日Raw真实物化中的两个数组。沿用已存在的来源证据，只补不足的有界验证，不在本轮文档整理时重新下载全历史或运行正式job。

### 82.10 本轮拍板与实施前收口

此前三项业务待定内容现已全部确认：股票名称计入NULL名单；按本轮合法非NULL值更新、对本轮NULL或未返回的旧行保留旧数据；只在同花顺个股链路彻底移除原20%历史行数阻断。本轮还明确不新增逐股票、逐字段的来源追踪，保留已有任务和文件记录即可。以上不再作为等待管理员选择的事项，也不把旧建议中的“保留全部旧非空值不更新”或“改20%门禁为告警”当作当前口径。

上述工程事项已按第82.13节细化：预期集合复用现有上市与停牌规则；保留原采集入口并接入JSON NULL保真和字段投影；废弃判定及下游错误等式同次删除；Raw失败人工整日重跑，Silver失败只人工重跑Silver；成功事件仅做首次接续。管理员确认单队列前提，不增加人工交错操作并发机制。当前没有待管理员选择的业务事项；来源接入、配置、性能和消费者回归仍须按该节取得实施证据，不能将文档细化写成代码已完成。分页清理独立按第82.12节记录。

#### 82.10.1 旧记录与本轮源端新值（已确认规则）

按目标交易日和股票代码合并，源端本轮完整13字段已通过类型、日期、唯一键、两轮稳定性及小于25只覆盖检查后，执行以下规则。“非NULL”包括合法零值、负值及通过原合同的文本，不按数值大小选择，也不把非法值、缺列或缺分页当作NULL来保留旧值掩盖错误。

| 同一目标日、同一股票的情况 | 最终Raw采用的值 |
| --- | --- |
| 旧Raw没有该股票，本轮返回合法记录 | 新增本轮记录，允许的字段NULL继续保留 |
| 旧字段为NULL，本轮有合法非NULL值 | 填入本轮值 |
| 旧字段与本轮字段均非NULL，值有变化 | 采用本轮值，接受源端非空修订 |
| 旧字段非NULL，本轮该字段为NULL | 保留旧字段值 |
| 新旧该字段均为NULL | 仍为NULL，登记NULL名单 |
| 旧Raw有该股票，本轮整条未返回 | 保留该旧行 |
| 没有旧Raw文件 | 直接以本轮通过检查的记录生成Raw |

示意金额单位万元：旧值1000、本轮1200，最终为1200；旧值1000、本轮NULL，最终仍1000；旧NULL、本轮1000，最终为1000。这些是解释规则的独立样例，不是本轮新发现的股票异常。

合并只使用同一目标日的数据，完整13字段、源单位和主键保持。既有源端两轮稳定性校验继续比较本轮两份源数据，不要求含旧行的最终Raw与单轮源回包完全相等，也不能伪造该相等。最终Raw仍执行原schema、目标日期、键唯一、行数和安全发布检查，不提高原单日行数上限。旧Raw在既有writer互斥下读取，原子提升前沿用目标版本核验；不为追溯另存一份旧Raw备份。

两个名单只描述最终Raw：本轮漏返但已保留旧行的股票不在缺整条记录名单中；本轮NULL但最终保留旧非NULL值的股票不在NULL名单中。两边都无记录或最终仍有字段NULL才继续登记。源端本轮缺失达到25只仍不得因旧Raw可补足而绕过源端覆盖限制。最终Raw业务内容未变且Silver已处理该版本时，不重复重写或生成Silver。

#### 82.10.2 原20%行数检查（本数据集彻底移除）

当前源码仍有以下旧机制：`moneyflow_row_count_baseline` 取目标日前最近5个已物化日期，验证其就绪后以行数中位数为参考；不足5个日期且目标日晚于2026-09-30则采用2026-09-30基线，基准不足或不就绪也会阻断。`moneyflow_row_count_decision` 在本轮行数低于参考80%时拒绝，发布前抛出 `row_count_drop`。示意参考5000行时，4000恰好减少20%不因该降幅拒绝，3999会拒绝。

管理员现已确认，以上旧机制从同花顺个股更新链彻底退出：不读取前5日或09-30数量基准，不执行20%比较，不因旧基准缺失/检查失败阻断，不再为本次THS运行生成旧 `row_count_guard` 判定，也不改成告警、备用旧分支或新增开关保留。源端两字段预检及实际完整下载均使用已确认的目标日缺码小于25规则。

这是删除历史数量基准阻断，不是删除所有行数与质量检查。本轮响应行数、键唯一、完整分页、两轮稳定性、原单日上限、候选文件和最终Raw/Silver内容一致性继续检查。数量基准 helper和常量若仍被其它数据集使用，只保留其它消费者所需部分；不能整文件删除而影响其它数据集，也不能以共用为由让THS继续走旧检查。本次还必须删除 `moneyflow_continuation/state.py` 对THS的 `row_count_guard.passed` 读取和阻断、源行数等于最终合并行数、源摘要等于最终摘要、最终Raw等于单轮verification的旧假设及其无效测试。共用代码只保留其它数据集仍需的旧数量判断，THS不保留空壳、备用分支、兼容开关或改告警逻辑。历史receipt、物化metadata或日志中的既有记录不清除、不改写；停止依赖旧字段不等于改写历史事实。

#### 82.10.3 “来源记录”的现有位置与本次边界

当前代码已有任务、文件和分页数据记录，未实现把最终Raw每只股票、每个字段对应到某次请求的专门追踪。本轮按管理员要求不新增后者，不增加来源辅助列、逐字段映射、其它用于来源追踪的metadata字段、单独来源表、清单或报告。

现有代码会在 `/Volumes/datasource/data_lake_staging/moneyflow/<运行ID>/moneyflow_ths/<目标交易日>/` 下生成以下内容：

| 已有位置 | 当前代码记录的事实 | 本次处理 |
| --- | --- | --- |
| `round-1/scope-1/page-<offset>.json`、`round-2/scope-1/page-<offset>.json` | `consume_page` 保存并在下载时读取的分页记录；当前是SDK转换后的数据，不是HTTP响应原文 | Raw任务及其文件检查完整成功后清理；失败或中断保留，不建立每字段的请求来源映射 |
| `receipt.json` | `source=tushare`、dataset、日期、本轮返回行数/分类计数、两轮候选摘要、请求/重试数、耗时及稳定间隔 | 保持本轮源请求语义，不把保留的旧行计为本轮返回 |
| `promotion-raw.json` | 已有旧目标摘要、本轮发布候选摘要、发布后摘要、reuse/replace及intent/complete阶段 | 沿用文件发布与恢复记录，不另存旧Raw备份或逐行来源 |
| 当天Raw物化metadata | 既有 `dagster/row_count`、`goldenshare/file_sha256`、`goldenshare/source_proof_path` 等任务和文件信息 | 行数和正式文件摘要对应最终Raw，收据位置仍指本轮既有receipt；新增内容仅为已确认的两个欠缺名单 |

上述为原代码保存方式。管理员已确认按第82.12节修改分页保留规则：成功后清理分页JSON，失败或中断保留；receipt、发布记录、摘要及verification继续保留。原Raw结果目前把receipt的row_count直接用于物化行数，是因为当前候选未合并；合并后源返回行数可能与最终Raw行数不同，必须让既有receipt继续描述本轮源数据、既有物化行数和文件摘要描述最终文件，不能继续直接混用。复用原有位置校准事实，不为区分这两个数量新增一套来源追踪。

例如旧Raw有A、B，本轮只返回B、C且通过本次源端覆盖条件，最终保留A、更新B、新增C，共3行；本轮receipt仍记录实际返回2行，Raw物化的既有行数字段记录3行。原两轮源候选与verification证明本轮2行稳定，既有发布checkpoint证明最终候选与正式文件一致。实现需在当前writer、发布器及其消费者中同步适配，不能伪称最终3行全部来自本轮，也不能以管理员不要求逐行追踪为由删掉已有文件安全校验或记录错误数量。

### 82.11 前一轮文档整理的阶段边界

前一轮业务决定已回填原方案和本LLD，旧未定表述已更新；该轮没有修改运行代码、schema、调度开关或正式数据，没有执行补数、注册分区、加载服务或提交代码。合并规则、旧20%链路移除及现有记录语义适配仍须按本节完成实现审计、必要测试和有界真实验收，不能将文档确认当作已上线。本轮单独授权的分页清理见第82.12节。


### 82.12 成功Raw任务分页JSON清理

#### 82.12.1 本步目标、范围和当前依据

2026-11-11管理员批准落实清理逻辑并清理已有遗留分页。本步只处理同花顺个股资金流向：原Raw job及其blocking file check完整成功后删除本次下载分页；失败、取消、执行中、未知任务或未通过检查的运行均保留。不是取消下载时的分页落盘，也不是删除正式Raw、来源收据、发布恢复资料或Dagster事件。

代码依据为 `defs/io/moneyflow_daily_raw_writer.py:consume_page`、`defs/io/moneyflow_daily_update.py:update_daily_moneyflow_raw/update_daily_moneyflow_silver`、`defs/jobs/moneyflow_ths.py` 的完整检查选择及 `moneyflow_continuation/state.py` 的收据消费者。CodeGraph已核对共用下载/更新helper及七类资金流消费者；本步不改这些共用函数、不改已有三个同花顺个股sensor、不改catalog、schema、分区或源请求合同。原两字段欠缺名单、合并规则等业务改造继续按前文实施审计，不能借本步宣称完成。

[Dagster官方成功事件sensor说明](https://docs.dagster.io/guides/automate/sensors/run-status-sensors)及[隔离测试说明](https://docs.dagster.io/guides/automate/sensors/testing-run-status-sensors)已通过Context7核对；本机项目现有Dagster为1.13.26，不安装或升级。采用SUCCESS事件，而非asset写完或单步骤success hook，以免检查失败、取消或后续步骤失败时提前清理。

#### 82.12.2 实现位置和删除条件

新增 `defs/io/moneyflow_ths_page_cleanup.py`：接收已有运行身份与该运行Raw文件检查结果，限定原Raw job、SUCCESS状态、日期分区、对应Raw asset及原文件检查名称且passed为真；使用既有 `moneyflow_candidate_directory` 和路径约束定位目录。非本任务或检查不满足时不删除。

只列举 `/Volumes/datasource/data_lake_staging/moneyflow/<运行ID>/moneyflow_ths/<交易日>/round-1/scope-1/` 和 `round-2/scope-1/` 下符合 `page-<非负整数offset>.json` 的普通文件。删除前完成该运行全部候选路径核对；路径、符号链接或文件数量不符合现行合同则报错并保留，不递归删目录、不跟随符号链接、不删除其它JSON或Parquet。文件已经清理时重做结果为零，正常缺少第二轮目录并不视为待下载或触发补数。

新增 `defs/sensors/moneyflow_ths_page_cleanup_sensor.py` 的 `raw_tushare_moneyflow_ths_page_cleanup_sensor`：仅监听 `raw_tushare_moneyflow_ths_update_job` 的SUCCESS，同次运行最多查询一条Raw检查事件，再调用上述helper。不会提交RunRequest、请求来源、做Raw/Silver内容扫描或新增metadata。沿用QUOTE_DATA/RAW/ASSET_UPDATE定义标签；默认STOPPED，和现有正式sensor一样在正常发布时启用。本轮只交付代码与执行已授权历史文件清理，不加载code location或启停sensor，以免加载当前工作区其它未交付修改。

历史清理使用同一helper，先按精确运行ID从现有Dagster PostgreSQL只读查询任务状态、日期分区和检查记录，冻结到本任务 `/private/tmp` 清单，执行前重查成功条件并核对文件设备、inode、修改时间及大小。数据库只读事务，不初始化Dagster实例或迁移数据库；不能仅凭目录名、receipt阶段或当前正式Raw已绿判定某次历史运行成功。

#### 82.12.3 配置、失败、中断和续做

不新增环境变量、配置文件、运营参数、清理频率或保留天数。staging根复用现行 `DEFAULT_LAKE_STAGING_ROOT`，监控job与原check名称复用本数据集合同，分页数量上界复用 `MONEYFLOW_MAX_REQUESTS=64`。sensor启停仍由现有Dagster机制控制，不增加另一份状态。

以单次成功运行为单位，路径验证完成后逐文件unlink；删除中断或文件系统错误只影响剩余分页，错误对sensor可见，不回滚正式文件、修改成功状态或重新采集。恢复时对同一成功运行重做helper，已删文件不重新创建，只清理剩余文件。Dagster成功事件sensor不承诺因一次删除报错就自动重放旧事件，漏清理时沿同一helper人工重做；不新增无限重试或定期扫盘。失败或中断的原采集现场保留，清理任务自身中断不把已完整成功的原Raw任务改判为失败。

#### 82.12.4 性能和读写预算

| 路径 | 可核对的开销及依据 |
| --- | --- |
| 正常自动清理 | 1次成功事件、最多1条同运行检查事件、2个固定scope目录；每个分页来自一次成功源请求，故文件数不超过现行64次源请求上限。超过即拒绝，不删除。只查文件身份和大小、unlink，不读取JSON内容、Parquet或正式文件摘要；源请求、SQL明细计算、业务写入均为0 |
| 中断后继续 | 再核对同一运行和检查、列举同2个目录；最多再次检查原64个文件中的剩余项，不恢复已删除文件或重新请求源 |
| 已有文件盘点 | 只扫描资金流staging第一层运行目录和其中moneyflow_ths的日期/两个固定分页目录。实测第一层446项，46次运行203个分页，117925432字节（文件大小），目录盘点0.136秒；业务内容读取0 |
| 历史冻结清单 | 实测46个运行ID的定向只读状态、分区和检查查询；31次SUCCESS且同次文件检查通过，186个分页、106574218字节，已分配块106962944字节；15次FAILURE的17个分页、11351214字节保留。含状态查询审计实测0.155秒；不能把这些只读耗时当作删除保证 |
| 历史执行与最后验收 | 仅本清单31次运行、186个unlink候选；再次定向核对原46次运行状态及成功运行检查，核对冻结文件身份。完成后对本清单203个分页检查存在性，校验这46次运行中的收据/发布记录/Parquet及正式Raw/Silver文件身份未变。只做stat，不扫描业务内容或全湖。任一身份变化停下保留；执行实测耗时和释放空间回填原文 |

自动清理耗时尚无实测，不编造秒数保证；上界按本次有界文件操作数量说明，隔离测试用64个文件验证边界，并记录实测。历史释放量分别报文件大小与已分配块，不以全盘剩余空间差代替准确结果。

#### 82.12.5 测试、验收和本步交付

新增 `tests/test_moneyflow_ths_page_cleanup.py`。依据当前producer真实文件命名、原job选择、原Raw检查名称及Dagster成功事件合同构造夹具：成功且检查通过时仅删两轮分页；failed/canceled/started、错job、无检查/检查失败/错asset或check、缺分区均不删；其它JSON、receipt、checkpoint、verification、正式文件及其它数据集不变；同运行重复为零；中断后剩余文件可继续；符号链接和超64页拒绝且不先删部分文件；一次sensor处理只查同次运行一条检查、不扫描历史。

隔离集成用当前Dagster构造真实job成功和blocking check失败事件，再调用成功清理入口，证明只有完整成功时删除；不把模拟源数据声称为Tushare真实接入验收。本功能不修改源请求，不新增真实Tushare请求。所有测试资源和结果写 `/private/tmp`，使用项目现有`.venv`，运行定向pytest、修改文件Ruff、文档完整性和差异检查。

正式历史清理先输出准确范围，按管理员已批准的成功分页清理执行，不再另求一次业务许可。外置盘删除及本机PostgreSQL访问按工具要求申请文件/网络执行权限，不把工具权限代替任务授权。验证通过后回填清理文件数、空间、保留原因与未启用sensor边界；不提交代码，不删除本任务之外的历史报告。


#### 82.12.6 本步验收与正式清理结果（2026-11-11）

- 已实现 `cleanup_moneyflow_ths_pages` 和 `raw_tushare_moneyflow_ths_page_cleanup_sensor`；既有共用下载器、Raw/Silver业务更新代码及其它资金流不改。
- 定向隔离测试17项通过，最终实测1.14秒，包含Definitions中的sensor注册、真实Dagster成功事件调用、blocking check失败、64/65文件边界、失败/取消/未通过检查不删、符号链接拒绝、只清理本次分页、重复清理和中断后继续。真实集成只覆盖隔离Dagster事件与文件删除，不冒称完成真实源下载或正式sensor启用验收。
- 新增代码及测试的Ruff完整检查通过，项目 `E9,F63,F7,F82` 检查通过；文档完整性检查通过。不安装或升级依赖。
- 正式历史清理复用了同一helper，执行前再次只读核验冻结运行状态、分区和同次检查，并核对186个文件身份。实际删除31次成功Raw运行的186个分页，文件大小106574218字节（约101.64MiB），已分配块106962944字节（约102.01MiB）；这不是用全盘空间差测得的释放量。
- 15次失败运行的17个分页全部保留，文件大小11351214字节。执行后186个目标文件均已消失，181处保留文件/路径的设备、inode、大小、修改时间和已分配块与执行前一致，覆盖收据、发布记录、Parquet、失败分页及对应日期正式Raw/Silver路径。验证只做文件身份核对，不扫描或重新计算业务内容。
- 本次历史执行连同再次定向状态查询、删除和最后验收实测0.145秒；只对本次31个运行/186个文件有效，不作未来自动清理耗时保证。数据库采用只读事务，没有初始化实例、写事件、改cursor、登记分区或触发job。
- 正式code location未加载，新sensor默认STOPPED且未启用，本步自动清理代码尚未生效。当前工作区存在其它未交付修改，本轮不通过重载服务把它们一并加载。方案中的其它业务改造仍按既有实施前审计推进，不随本步标记完成；未提交代码。


#### 82.12.7 治理清单遗漏与修复（2026-11-11）

本线程新增 `raw_tushare_moneyflow_ths_page_cleanup_sensor` 时漏改 `tests/test_run_contract_static_gates.py:EXPECTED_SENSOR_DEFINITION_IDS`，也漏跑 `test_sensor_definitions_use_registered_definition_tags` 所属治理suite，导致其它线程全局扫描时报告多出定义。此遗漏由本线程造成。此前17项隔离功能测试、Ruff与文档检查通过不能代替该治理验收，不将旧记录改写为当时已经通过全部治理检查。

修复目标和范围：仅给已有稳定sensor身份补一个清单项 `sensors/moneyflow_ths_page_cleanup_sensor.py:raw_tushare_moneyflow_ths_page_cleanup_sensor`；不改生产sensor、标签、job、扫描器、断言、测试方法库存或受保护启动器，不增加skip/xfail，也不调整其它线程已有定义。现有检查会扫描全部定义，分别拒绝重复、清单缺失、多出定义及未登记标签，新增sensor已经具备合法标签，因此补齐事实清单即可。

验证使用项目现有解释器，从orchestrator运行 `.venv/bin/python3 -B tests/stock_suspend_confirmed_test_runner.py --scope regression --suite test_run_contract_static_gates.py`。该原入口固定113个方法、每批最多8项并沿用每批60秒保护；本轮不增加用例、批次数或超时配置。所有输出写本任务/private/tmp目录，子进程沿用启动器自建隔离目录；不安装依赖、不读取正式Lake业务内容、不运行正式Dagster实例、任务或sensor。失败时保留具体结果，不能改清单以外的规则掩盖失败；中断后按已完成批次记录核对，未完成检查不得计为通过。最终验收包含该113项suite、修改测试文件Ruff、文档完整性、diff及清单差异只有本sensor一项；实测结果完成后回填。

实际结果：已补齐上述唯一sensor身份，清单集合只增加这一项、没有删除其它项；除清单赋值外，测试文件AST与修复前完全一致，原113个测试方法和全部断言未改。原受保护启动器15批全部通过，实际完成113个方法、失败0，批次子进程执行时间累计17.802秒（不含隔离目录和批次准备）。每批exit_code=0、资源隔离检查通过、禁止访问的测试目录保持不变。修改测试文件Ruff、文档完整性及diff检查通过。没有重跑另一线程的1092项股票技术因子回归，也不引用其结果作为本次治理修复证据；未修改业务sensor、启停服务或执行正式任务。此前功能测试通过记录保留，遗漏治理验收的说明同时保留。

### 82.13 本轮细化后的完整执行说明（2026-11-11，主链待实现）

#### 82.13.1 已拍板前提与实施范围

管理员确认使用现有单队列，文件不从其它途径修改；人工交错补数不是本次需要处理的场景。不新增并发保护、队列改造、版本副本或相关测试要求。Silver所有失败和取消均人工处理，不实施自动重试。废弃规则必须连同THS下游依赖和无效测试同次删除；不能只让上层不调用而保留下层旧阻断。

本节只把已确认方向细化为开发约束，不实施Python修改、代码加载、任务、事件、配置或正式数据写入。实际代码依据为本轮CodeGraph及原文件核对；影响面包括应交易集合、原资金流worker、源合同与单次HTTP传输、Raw合并/metadata、Silver成功事件接续和历史验收消费者。Prod和其它六类资金流不在业务变更范围。

#### 82.13.2 预期集合、预检及发布前复核

1. 沿原最近10交易日、优先当日及未完成Raw日期的选择规则；本数据集从20点开始登记、预检。已成功Raw即使名单非空也不进入补采。Raw未成功日更现有临时源错误处理保持，不把Silver人工重跑决定扩大为改动所有任务重试规则。
2. 预期股票取 `silver_stock_lifecycle` 目标日处在上市期间的沪深A股；调用 `stock_trading_universe_ctes`，使用目标日最终 `silver_stock_suspend_daily` 扣除全日停牌。上市日包含，退市日起排除；盘中停牌仍在应交易集合。生命周期使用现有 `silver_stock_lifecycle_ready_for_trade_date`，停牌使用现有目标日检查规格；不把有合法schema的空停牌日误作缺失，不从过期物化或只有文件存在推断就绪。
3. 历史日期按所选交易日计算上市/退市和停牌，不按执行日当前上市状态。生命周期完整性不足、目标日最终停牌未完成或预期集合无法算完时返回等待，不改用股票日线已有代码缩小预期。每日股票日线仍是有界验收参考，不作为这个集合的生成来源。
4. 一个tick只预检一个选定目标日，同接口、同目标日、仅ts_code/trade_date，按2000行分页，满页继续到短页或合法空末页。请求失败、不完整分页、缺列、错日或重复/非法键立即停止本次预检并返回明确原因；不在tick内叠加另一层请求重试，下一次仍按原最小评估间隔检查。预检未通过不创建Raw运行，不消耗已经提交Raw任务的尝试次数。
5. 应交易集合减实际源代码集合为缺失；合法全日停牌记录若源返回则保留，但不要求必须返回。按第82.30节，目标日上市期间沪深A股范围之外的多余股票统一忽略，不再因额外代码失败；包括北交所、B股、未上市、已退市及生命周期中不存在的代码，不限定为“仅已证明未上市”。完整响应的字段/类型、日期、主键、分页等原合同保持。额外股票不能抵消缺失。缺0～24只可提交，25只及以上继续等待。
6. 手动Raw不先跑sensor，但在任务内计算同一目标日集合。完整两轮13字段在同一保留范围内比较稳定性，再对本轮保留源数据执行同一覆盖条件；通过后才合并旧Raw。不能用旧行补足后把本轮源缺25只伪装为可发布。两轮稳定性只比较本轮两份来源中范围内记录，不比较合并后的旧行，也不让范围外记录增减或修订导致失败。

#### 82.13.3 NULL保真与现有下载能力的接入

保留 `collect_daily_moneyflow → call_moneyflow_source → moneyflow_request_worker` 这一条入口，保留现有请求期限、取消、父子进程退出与输出大小约束。修改worker内部THS的传输绑定，复用 `tushare_download/http_transport.py:HttpProTransport` 的单次HTTP及 `source_response.py:parse_http`；不再经过DataFrame，不在失败后回退SDK。已有HTTP传输没有隐藏重试，分页和Raw请求重试仍由现有资金流请求会话负责，避免两层累计重试。

此处第一阶段沿用每页请求一个进程的现有生命周期，不将进程复用混入NULL修复。按第82.17节先完成阶段0.5的审查和测量准备，再在本阶段HTTP接入验收中分段计时；取得证据后才判断是否另行细化、批准复用改造。新增计时只在隔离测试实现，不改变正式worker结果协议或增加正式metadata。

没有直接套用 `TushareDownloader.download` 的原因已核对当前代码：该入口按完整日期unit汇集并交付内存结果，当前资金流已有逐页落盘、两轮独立比较、共享64次/300秒限制和可中断worker。为本次需求替换整条链会改变交付单位和预算；复用其现有单次传输/解析层即可保留已确认语义，不另写第二套HTTP解析，也不重新引入NULL转NaN问题。

接入改动明确为：
- 在DG下载组件登记moneyflow_ths完整13业务字段合同和HTTP绑定，字段顺序/类型/含义/日期及分页规则逐项对照本地doc_id=348和现行Raw schema；不增加本地辅助列、不修改Prod副本。保持现行2000页大小，该值低于源文档6000行单次上限。
- `RequestBuilder.build_page` 增加仅内部调用的可选 `request_fields`，默认完整合同字段；显式投影必须是完整合同中的有序、去重非空字段集合。DownloadTask及运营输入不增加投影参数，现有股票技术因子专业版调用不传此值，仍获取全部字段。预检传ts_code/trade_date，正式Raw传完整13字段；源响应缺列由对应业务调用方拒绝，下载层不补字段或NULL。
- 原worker输入校验同步允许THS两种明确字段形状，其它资金流保持原形状；请求参数仍由合同builder校验和生成，底层传输不猜日期、对象或分页参数。token沿现有resource读取；地址沿DG下载组件的 `read_tushare_connection` 读取现有 `TUSHARE_BASE_URL`，缺省为已有HTTPS地址。`TushareResource` 当前只有token，没有地址属性；THS worker输入需明确增加 `base_url` 并经stdin传入，其它六类保持原输入形状。不写凭据到日志、metadata或收据。具体对应关系和配置审计见第82.14.2节。
- HTTP配置装配使用本资金流既有期限、768MiB父子进程内存限制及32MiB worker结果限制，不直接启用完整下载器2GiB、45秒的默认任务预算。内部配置沿用现有ConfigurationSnapshot字段，不新增环境变量或运营参数；Raw仍受单次30秒、总300秒及原取消约束。
- 响应JSON null保留None，数值按已有Decimal解析；返回的None/Decimal沿既有页面JSON序列化和DuckDB列式转换进入Raw，不做全量NaN替换。真正的非有限值、缺列、错类型和精度错误仍拒绝。新增投影的调用方和测试至少覆盖RequestBuilder、原完整下载路径、资金流worker、预检与Raw；股票技术因子专业版的完整字段行为必须有回归。

#### 82.13.4 Raw合并、两个名单及失败恢复

以一个目标日为执行单位。新源行通过原13字段检查和小于25只规则后，使用DuckDB按trade_date、ts_code做FULL OUTER JOIN，11个可空业务字段使用COALESCE(本轮值,旧值)。新行补入、本轮漏返旧行保留；合法0、负数、文本同样采用新值。无旧Raw时直接使用本轮通过检查的数据。不由Python逐行merge，不提高原20000行上限。

两轮源候选仍为原 `raw.parquet` 和 `verification.parquet`；合并结果生成该run staging内的 `raw-merged.parquet`，经原完整候选检查后由既有发布器提升，发布checkpoint记录该最终候选和正式文件的摘要。额外候选是合并及原子发布所需文件，不复制旧正式Raw作为备份，也不增加来源追踪资料。既有Parquet保留规则继续按第82.12节，本次不扩大磁盘删除范围。

两个名单在最终候选关系上用SQL计算并排序去重：预期集合减最终Raw键得到missing_record_codes；最终Raw的name及10个数值字段任一NULL得到null_value_codes。相同股票只列一次，0和负值不列NULL。候选、正式文件版本及物化名单对应；receipt继续记录本轮源行数和源候选摘要，物化行数/文件摘要记录最终Raw。Raw资产组装结果时，仅将这两个数组明确包装为 `dg.MetadataValue.json`，再交给已有metadata builder；不为此修改通用helper的其它消费者。名单不塞入64KiB控制文件，不新建表或来源清单。

| 失败发生位置 | 保留什么 | 下一步 |
| --- | --- | --- |
| 预检通过，但Raw实际完整候选缺整条记录达到25只 | 原正式文件和原物化名单不变，失败staging保留 | 按暂时源不齐处理，明确retryable=true；仅原Raw sensor适用日期及原尝试上限内，源端预检再次通过后可重新提交。手动历史补Raw不因此新增自动补数 |
| 源请求、稳定性、覆盖、合并或提升前校验失败 | 原正式文件和原物化名单不变，失败staging保留 | 原允许的Raw暂时源错误处理继续；管理员需要时手动运行原Raw job |
| 已提升Raw，尚未保存metadata或正式检查未通过 | 保留已提交新文件、receipt和发布checkpoint；旧事件仍是旧版本事实，不拿它冒充新文件的成功名单 | 不触发Silver；管理员选同日重跑原Raw整日任务，使用新run目录，重新下载并与已提交Raw合并、生成名单和检查 |
| Raw整体成功，Silver失败/取消 | 成功Raw、两个名单及恢复资料保留 | 管理员只重跑原Silver job，不自动重试或重下Raw |
| 成功后的分页清理失败 | 原Raw成功状态、正式文件和名单保留，未删分页保留 | 按已有清理helper人工继续，不触发业务重采 |

上述人工重跑是按日期重做一个有界unit，不宣称恢复旧进程内状态，也不新增无源请求metadata修复入口。Raw每次人工重跑的请求预算仍是两轮整日下载，写入前后均按实际文件和原发布规则核验。重复执行且业务内容未变化时复用正式文件，但仍保存本次真实名单和结果，不因文件没改就漏写metadata。

#### 82.13.5 Silver首次接续、去重、人工重跑与切换

同名 `silver_moneyflow_ths_update_job_sensor` 改为只监听原Raw job SUCCESS的run status sensor，删除同花顺Silver进入旧选择器的调用及对应旧轮询测试，不使用最近10日/22点Silver路径。这是已确定的修改，不再作为待讨论的可能性；Raw未成功日期的既有补采窗口及其它数据集选择器保持。事件回调读取本次成功Raw的目标日期和file_sha256，只核对该日Silver是否已有该实际内容的成功结果；尚未完成时按原key返回原Silver任务请求。具体存储接口、单次返回量、文件读取和分支见第82.23.3节。是否已有同key自动提交由Dagster现有运行查询及跳过/复用处理，不另写一套历史判重查询，实际只创建一次。

2026-11-12串联审计纠正：此前规定仅用dataset/trade_date/file_sha256调用 `build_batch_id`，与该方法强制要求producer_run_id的现行合同冲突，该技术做法撤回。本次按实际资产内容更新，继续使用现行 `build_asset_update_run_key(subject="silver_moneyflow_ths", unit_id=目标日+":"+最终Raw文件摘要)`，保留原输出 `silver_moneyflow_ths:<YYYY-MM-DD>:<64位Raw文件摘要>`。不加入Raw运行ID，不使用build_batch_id，不新增upstream_batch_id字段，也不改变统一builder和其它消费者。成功事件决定触发时机，日期和最终Raw内容决定是否重复，核对依据及隔离结果见第82.16节。

去重只用于首次自动提交，同一标识已有任务无论排队、运行、失败、取消或成功均不再自动创建。相同Raw内容的新成功事件也不能自动重试以前失败的Silver。若首次提交回执不明，继续使用原key，由原生流程识别已有运行：NOT_STARTED复用同一个run_id继续原提交，已启动或终止状态跳过；不换新标识试发，也不将复用尚未启动的原提交误写成重新运行失败任务。没有次数递增、自动退避或失败补跑任务。手动恢复从DG选择原Silver job和日期分区启动新运行，不要求管理员填写提交标识或重跑Raw。

同花顺个股Silver由独立流程读取该日正式Raw、记录实际摘要、转日期并完成原Raw/Silver检查；删除该资产的asset_readiness_status、二次物化查询、旧事件摘要参数及下层同义阻断。其它五类共用流程继续保留原检查，日期转换与候选校验等相同操作按第82.23.4节复用。原候选提升、实际文件安全、schema及逐字段一致性保持。按管理员确认的单队列执行前提，不增加交错更新分支。

部署时停用旧普通Silver sensor，清除其旧自定义cursor并初始化同名原生成功事件cursor；初始化不发历史补数请求，切换期间不发起本数据集Raw。保持原Sensor名、目标job、代码位置及仓库身份，并继续使用原run_key，已有运行防重复记录直接生效，无需旧提交迁移或新旧两套标识查询。初始化后先保持Raw自动更新暂停，完成指定单日正式验收后再恢复正常日更；之后任意业务日期的新Raw成功事件都可接续。完整命令、分页清理sensor的首次初始化及恢复顺序统一见第82.27节。切换前已经失败或缺失的Silver由管理员手动处理，不以迁移名义自动重试或扫全历史；游标初始化只改变事件消费起点，不删除或改写已有运行记录。正常停机后沿已保存的原生cursor继续处理尚未消费的成功事件；cursor不能确认时人工核对，不清空后假装全部处理完成。正式切换须在本步代码完成、隔离测试和部署范围审计后执行，本轮不操作sensor。

#### 82.13.6 配置来源和完整删除范围

| 项目 | 来源/持久化及消费者 | 生效及可见性 |
| --- | --- | --- |
| THS登记20点 | `STOCK_THS_MONEYFLOW_AUTOMATION` 增加typed `register_start`，仅THS赋20:00；其它家族默认继续引用原22:00合同。登记器和Raw选择器只从该合同读取，不再给THS写页面/脚本常量 | 代码合同，随正常代码发布生效；sensor说明和等待原因显示实际时间，不新增运营开关 |
| 缺码严格小于25 | 同一自动化合同增加typed `missing_record_limit`，THS为25，其它家族无本次覆盖放行配置；预检、任务内源候选覆盖及测试共用它 | 代码合同；等待原因显示目标日和实际缺码数，25本身为管理员指定值，不转成比例 |
| 原请求及资源限制 | 2000页大小、每轮20000行、64次Raw请求、30秒单请求、300秒Raw时限、60秒两轮间隔、512MB DuckDB/1线程和768MiB进程限制继续来自原moneyflow合同 | 不新增环境配置，不把新HTTP默认值代替原限制；在原运行结果中记录实际请求/耗时 |
| 执行与重跑 | 原job与日期分区、原队列、原生成功事件cursor；Silver失败仅人工重跑 | 不加重试配置、并发开关、版本输入或新job；不改其它家族的运行规则 |

删除清单至少包括：THS对 `moneyflow_row_count_baseline/decision` 的调用及历史基准查询；旧row_count_guard生成；`moneyflow_continuation/state.py` 对该旧判定存在/通过的要求；本轮source行数/摘要必须等于合并后最终Raw的旧等式；最终Raw必须等于单轮verification的旧比较；THS Silver任务启动及下层重复上游就绪查询和旧事件摘要依赖；THS原Silver最近10日/22点轮询接续路径、包装函数的silver选项及其无效测试。其它五类仍使用的共用expected_raw_hash参数、其它数据集的Silver选择器分支不属于删除对象。不得留下THS无作用参数、空helper、兼容开关、旧失败分支或只改成告警。阶段3已完成其中Raw及历史验收清退，阶段4只落实余下Silver部分。

保留仍有意义的校验：源下载当时两轮稳定性、receipt的源行数与源verification对应、verification文件摘要、最终文件与物化file_sha256和发布checkpoint对应、实际Raw/Silver内容一致性。历史验收改为分别核对本轮来源和最终文件，不再强行令两者相等。源端2行、最终合并3行是合法例子，2记在原receipt、3记在原物化行数中，不新增来源字段。共用数量helper/常量若仍被其它资金流使用，只保留其它消费者确实需要的部分；THS调用和旧要求必须清零，历史事件/收据不改写。

实施前后均做符号和字段的完整引用核对，覆盖日更、人工Raw/Silver、continuation计划/检查/执行、bootstrap消费者及相应测试。测试中为源候选自身两轮相等所设的断言仍按真实输入用途核验，不把它误删成“所有相等检查都无意义”。当前已证实的漏项是最终文件验收入口，不能只修日更而遗漏它。

#### 82.13.7 数量推导、性能核验和验收矩阵

| 步骤 | 数量或成本依据 |
| --- | --- |
| 一次源预检 | 一个目标日、一轮两字段；单轮N不超过现行20000行，短页结束的请求数floor(N/2000)+1，最多11个成功分页请求（N恰好20000时含空末页）；失败立即结束本次预检，不在tick内重试 |
| Raw完整采集 | 同日两轮，成功分页请求最多22个；源临时失败的请求总数仍不得超过现行64次及300秒预算；60秒稳定等待包括在现行流程中，不另乘余量 |
| 已有真实样本 | 2026-11-11审计取得的11月10日历史样本N=5210，预检3次，Raw两轮6次，自动日更共9次无重试请求；人工Raw重跑6次。2026-11-12复查源端已为5218条，见第82.14节；页数推导仍相同。不把六日审计1.795秒当作生产sensor执行预算 |
| 合并及名单 | 一个旧Raw、两轮源候选及一个合并候选，按列式SQL单日处理；源记录与最终记录分别受既有行数合同约束。名单和必要统计在最终候选关系计算，不扫描Silver或历史分区 |
| 手动失败重跑 | Raw按同日两轮重新下载和合并，预算与一次Raw相同；Silver只读该日Raw并生成/检查该日Silver，不请求源，不恢复全历史。已提交文件继续作为事实保留 |
| 最后验收 | 优先复用已核实合同和证据；隔离测试覆盖矩阵，真实验收仅指定交易日的最小完整链路。文件清理验收不重复执行，按第82.12.6节已有记录说明 |

预检与普通sensor仍受实际部署的RPC评估期限约束。实施前必须核对真实期限，再把上游就绪读取、集合查询、每页请求、取消/worker退出、最后校验及cursor返回计入同一次评估；不能用600秒最小间隔作为运行时限，不能擅自调大RPC超时或部署配置。用已有worker的绝对deadline和取消能力停止源请求，未完整取齐不得提交Raw；超预算保留等待原因，下次正常评估重做该日，不在cursor塞完整股票名单。

2026-11-11整理时，新预检成本、合并峰值内存、两个数组序列化体积和事件写入开销尚未测量；2026-11-12已按第82.14节补齐有界样本及组合成本。样本不构成所有网络情况下的耗时保证，实际预检必须受该节的共享期限约束；主链完成后仍须验收真实调用组合，不能拿准备阶段替身证明主链已实现。两个数组不得塞入64KiB控制文件，不新增“为保存名单而建的表/文件”。

在第82.9节已有矩阵上补齐以下独立验收：单队列正常Raw成功后首次自动接续；相同内容Silver失败/取消后多次事件和评估均不再自动提交；人工仅重跑Silver成功且不触发任何源请求；新Raw内容成功可首次接续；发布前失败保持旧文件，发布后失败保留新文件且人工Raw整日重跑恢复；不存在旧数量基准/row_count_guard仍可验收新THS；源2行合并3行不误判；所有THS旧判定和无效参数引用清零；其它六类资金流和股票技术因子专业版完整字段不变。原先要求处理人工交错补数的并发用例撤销。

#### 82.13.8 本轮状态

单队列前提、Silver失败仅人工处理和下游旧逻辑完整删除已确认；源集合、下载接入、合并/metadata、人工恢复、首次Silver接续及迁移均已有明确路径。当前没有业务待拍板项。主链Python仍未实施；2026-11-12实施准备的实测和接入细节见第82.14节。本轮只补齐准备和原文，不部署、不触发任务、不写正式Lake/数据库，也不再清理既有磁盘文件。分页清理已有代码、17项隔离测试和历史清理结果继续按第82.12节解释，不将其标成主链全部完成。

### 82.14 实施准备核验（2026-11-12）

本步授权及读取边界见原方案第86.7节。目标只为补齐第82.13.7节实施前测量、worker接入对应关系和重叠文件依据，不实现第82.13节主链。依据为当前资金流worker/传输/选择器、DG已有HTTP传输/解析/请求构造器、现行Raw字段及本地源文档doc_id=348；用CodeGraph核对共用调用方，保持其它六类资金流与股票技术因子专业版调用不变。

临时验证先使用现有环境和独立 `/private/tmp` 目录：核对已运行进程的超时白名单配置，不显示凭据；对2026-11-10执行一次目标日集合查询及源端两字段分页，并以一个股票完整13字段核对JSON边界；上游检查只读目标资产/日期的最新事件和当前文件。名单、合并及事件保存以该日输入和明确的20000行人工容量样本在临时目录验证，不调用正式asset/job/sensor，不使用正式instance写测试事件。HTTP单次传输只请求一次，重试由已有资金流会话负责；中断后删除无用临时输出，再用已取得的本日有界输入继续，最后验收不追加源请求。

数量预算：真实源两字段最多floor(20000/2000)+1=11页，另一个代码完整13字段1次；MCP先核对一个代码的两字段1次，因此本步源请求合计最多13次，遇失败即停、不重试。容量样本仅两个20000行输入及一个最多20000行的合并输出，执行SQL合并/名单及一次隔离事件写入；缺整行名单容量按源缺失小于25取24，NULL名单按最终20000行上限取20000。内存和结果仍对照现有768MiB及32MiB限制，不增加生产预算。实测耗时、磁盘及中断/继续成本见下文，样本通过和正式执行验收分别说明。

#### 82.14.1 单日样本、期限和成本

本机当前项目Dagster版本为1.13.26。只读检查当前gRPC代码进程和Web进程，均使用 `/Users/congming/.goldenshare/dagster_home`，未设置 `DAGSTER_SENSOR_GRPC_TIMEOUT_SECONDS` 或 `DAGSTER_GRPC_TIMEOUT_SECONDS`；本机 `dagster.yaml` 没有覆盖sensor/code-server期限。安装版本的 `dagster/_grpc/utils.py:default_sensor_grpc_timeout` 回落到60秒，与[官方Sensor超时说明](https://docs.dagster.io/deployment/troubleshooting/sensor-timeouts)一致；600秒仍只是本资金流sensor的最小评估间隔。本次没有调用正式sensor或验证daemon实际发起一次评估。

源端核验于2026-11-12进行，目标日为2026-11-10。MCP先按 `000001.SZ` 请求ts_code/trade_date，取得该日一条记录；随后用现有 `HttpProTransport` 对同日两字段按2000分页，实际3页分别2000、2000、1218条，合计5218个不重复且日期正确的代码。生命周期和最终停牌生成的应交易集合也为5218只，但集合并不相同：缺 `688828.SH`，额外 `688053.SH` 在当日最终停牌文件中为全日停牌。因此缺失为1只，按已确认的小于25只覆盖规则可通过，不能仅凭两个5218相等判断齐备。该日Raw文件及成功物化均不存在；本次没有补Raw，也未核验全日13字段是否全部满足写入合同。

另对 `000001.SZ` 以完整13字段请求一次，字段名称/顺序与现行Raw及doc_id=348一致。实际新增源请求为MCP 1次、HTTP 4次，共5次，全部无重试。此单代码样本本次未包含NULL；NULL及非法非有限数值的验证使用下一节明确的人工反例，不把人工反例当作源端实际返回。

| 测量项 | 条件、结果及证据边界 |
| --- | --- |
| 上游和目标日事件读取 | 本地PostgreSQL连接强制只读，读取生命周期、目标日最终停牌、目标日Raw的最新物化和检查，共0.101671秒，包含建连和表结构核对；不是正式sensor全窗口事件调用耗时。生命周期现行contract/key_integrity/domain三项检查和停牌现行三项均通过并绑定对应物化；其它已退出的旧生命周期检查不作为本次准入要求。 |
| 目标日应交易集合 | 复用现行生命周期SQL及 `stock_trading_universe_ctes`，沪深A股上市期间减全日停牌；SQL取得5218只用0.041081秒。输入生命周期131980字节、当日最终停牌705字节，读前后文件身份未变。 |
| 同接口两字段真实分页 | 三页分别0.215406、0.186438、0.250494秒，共0.652337秒；该次源调用进程峰值RSS为120979456字节。此值不包含每页worker启动。 |
| 单代码13字段真实请求 | 0.097662秒；只证明本次单代码的完整字段边界，不替代Raw两轮全日验收。 |
| worker启动、HTTP、解析、管道及退出 | 把已取得的5218个真实键按原三页回放到本机HTTP测试服务，使用假token、受控子进程和现有父进程传输，三页共1.517521秒，父进程峰值146341888字节。只有尚未实施的两字段输入校验由临时替身允许，不能声称正式worker已经支持两字段。此项含本机回放IO，不从中扣出一个未经独立测量的“纯启动耗时”。 |
| 返回前小型摘要 | 临时98字节日期/原因摘要序列化0.0000106秒；不在cursor保存完整名单。生产完整cursor与 `SensorResult` 在主链验收时按真实结构验证。 |
| 容量合并及名单 | 现行13字段Raw类型、两个各20000行人工输入、FULL OUTER JOIN/COALESCE、最坏20000个NULL代码，并写一个临时候选；合计0.014260秒，候选101863字节。人工输入中的业务字段全NULL，用于验证名单容量和行数；不是任意文本、数值组合的内存或文件大小数学上界。另有独立字面样例证明新1200覆盖旧1000、新NULL保留旧1000、漏行保留、零和负值采用新值。 |
| metadata保存及读回 | 容量样本的两个数组为24个缺整行代码和20000个NULL代码，`AssetMaterialization`序列化260845字节，完整事件261385字节；序列化0.005614秒。临时SQLite事件保存0.047963秒、读回0.006715秒，数组逐项相同。它证明现有事件/JSON类型可承载该名单，不把SQLite耗时当成正式PostgreSQL耗时保证。32MiB限制是worker分页结果限制，不额外把它定义为metadata上限。 |
| 容量测量总成本 | 单代码真实行的隔离合并与20000行人工容量验证、两次独立临时事件保存和读回，合计1.027590秒；进程峰值245972992字节，低于既有768MiB限制。该次临时目录文件合计3395655字节，含隔离instance，不是正式Lake额外占用量。 |

把事件读取、集合SQL、真实三页、三页worker回放及摘要序列化逐项相加，为0.101671+0.041081+0.652337+1.517521+0.0000106=2.312621秒。这是组合步骤的累计样本成本，含回放IO；不是一次真实正式sensor的完整tick实测、不是最慢耗时保证，也不据此乘无依据的系数。

预检的期限落实为以下内部调用规则，不新增配置项、不更改部署超时：

1. 从sensor进入即记录实际RPC期限的绝对截止点；当前为60秒，取已安装Dagster的 `default_sensor_grpc_timeout()` 所用配置，不再复制一个60秒常量或新增环境变量。上游读取、集合SQL、后续请求及返回均使用同一次评估的时钟。上游不就绪或本地步骤已超时即等待，不请求源。
2. 源端全部分页共享一个现有 `MONEYFLOW_REQUEST_TIMEOUT_SECONDS`（30秒）窗口，不按页累计30秒。该数直接复用原单请求上限，作为一次轻量源预检的整体上限；既有Raw完整采集的64次/300秒及稳定等待不变。源阶段不得晚于整次评估的截止点。SQL须可按同一截止点interrupt，不能执行120秒历史SQL预算。
3. `call_moneyflow_source` 仅对THS的ts_code/trade_date形状允许使用剩余窗口；当前“剩余不足30秒就拒绝”若原样复用，会让30秒预检窗口第一请求也被拒绝，实施时必须同步修正这一分支。每个worker仍取 `min(单请求截止点,预检共享截止点)-现有2秒清理预算`，不足清理预算不再创建worker。其它六类及THS完整13字段Raw保留原30秒准入和退出行为，不扩大共用helper的行为变化。
4. 失败或未在共享窗口内完整取完时，不创建Raw请求，不在tick重试、不在cursor保留半批代码；下次正常评估重新取该日。完整成功后才检查集合和构造RunRequest。预检慢到超时只产生等待或本次失败，不把局部分页当作已齐备。
5. 中断/续查成本有明确边界：一次未完成预检最多已发11个请求，下次重做仍最多11个，不累积历史；源码现有2秒worker清理限制继续生效。Raw人工重跑仍是两轮整日下载，不借本次准备新增自动补缺。最后验收只用指定单日最小链路，不追加全历史扫描或第二套完整计算。

#### 82.14.2 HTTP与现有worker的对应关系

接入位置仅为原 `moneyflow_request_worker` 内 `api_name == moneyflow_ths` 分支：复用HTTP单次传输，不调用完整 `TushareDownloader.download`，不影响其它六类原SDK分支。正式输入/结果的具体对应如下，禁止交给实现阶段临时猜测。

| 对象 | 实施规则 |
| --- | --- |
| 完整合同 | DG下载组件新增moneyflow_ths完整13业务字段及HTTP绑定；字段名/顺序/类型来自doc_id=348及现行Raw，主键字段不可NULL，其余11字段允许NULL。不建立两字段子合同。 |
| 输入参数 | 从现有stdin取得api_name/params/fields/deadline，THS额外有base_url；使用现有单日unit及RequestBuilder校验/生成trade_date、limit=2000和offset。预检指定ts_code/trade_date，完整Raw用13字段；只允许这两种worker字段形状。显式投影按调用方给定顺序发送和校验，“有序”不要求与完整合同的相对顺序一致，否则会误拒绝已确认的ts_code/trade_date。 |
| 地址和token | token继续来自TushareResource；父进程向 `read_tushare_connection` 传入环境的内存副本，其中TUSHARE_TOKEN固定为该resource.token，不改变进程环境；地址仍读取现有TUSHARE_BASE_URL，未设置则用已有 `https://api.tushare.pro`。这避免函数重新使用另一份环境token。THS stdin key集合增加base_url，父/子输入校验及测试同步；其它六类key集合保持原样。worker不读取工程env文件、不在argv传token、不让日志或错误携带响应原文/凭据。 |
| 期限和内存 | ConfigurationSnapshot仅作为已有配置对象组装，不使用完整下载器45秒/2GiB默认值。单请求HTTP期限取worker当时剩余绝对期限；连接期限不超过既有5秒和剩余期限，读期限不超过剩余期限；父进程仍检查768MiB父子内存及32MiB结果框。源端预检另遵循上节共享30秒。 |
| 成功页 | `AttemptOutcome.page.fields → columns`；逐页 `SourceRecord.as_mapping() → rows`；metadata保持原api_name、params、fields、row_count、fetched_at含义。继续返回精确的ok/columns/rows/metadata四个key，用原长度框和峰值RSS尾部传回，不把SourcePage对象直接塞入原协议。None保持JSON null，Decimal沿原_decimal_json转文本，Raw用现行精确DECIMAL校验。 |
| 合法空末页 | 有正确字段列表、items=[]是成功空页；缺data/缺字段的无有效响应不是成功。fields缺列、错日、重复/非法主键仍由业务校验拒绝，不由下载组件补列、补值或去重。 |

错误对应以现有 `moneyflow_transport.source_error` 和 `classify_tushare_error` 的字面合同为准：

| HTTP结果/错误码 | worker交付及原父进程行为 |
| --- | --- |
| PERMISSION_OR_PARAMETER（1201） | category=source_permission_or_parameter，retryable=false；原父进程按权限/参数错误终止。 |
| RATE_LIMIT（1202） | category=rate_limit，retryable=true；仅现有Raw请求会话决定是否重试。sensor预检本次立即等待，不在tick内重试。 |
| TRANSIENT_SOURCE（1203） | category=transient，retryable=true；网络超时/暂时故障交原会话处理，不能在HTTP层再叠加重试。 |
| NO_VALID_RESPONSE（1204） | category=source_response_unclassified，retryable=true；保持当前零字段响应走TushareResponseError的既有规则。 |
| SOURCE_PROTOCOL（1205） | 先区分错误来源：响应JSON损坏、非有限值及字段/值形状错误仍为source_or_data_contract/false；HTTP读取抛出的BadStatusLine/LineTooLong等连接协议错误按现行requests包装成ConnectionError的暂时错误语义处理，不能仅凭1205一律判定不可重试。只在THS接入处按已有cause_type对应，不修改通用HTTP分类。 |
| UNCLASSIFIED_SOURCE（1501） | 源接口返回未知业务错误且没有网络cause_type时仍为non_retryable/false；实际DNS解析gaierror和TLS的SSLError按旧SDK包装成requests.ConnectionError及其子类的行为，对应transient/true。不能把未知业务消息也归为网络错误，不修改股票技术因子专业版等消费者的原分类。 |
| CONFIGURATION/CONTRACT/INPUT（1001/1101/1102） | category=source_or_data_contract，retryable=false；本地输入或合同错误直接停止。 |
| CAPACITY/CLEANUP（1302/1304）及本地内存/资源关闭失败 | 不伪装成成功或可重试源错误；沿当前worker本地致命失败退出126，父进程按source_worker_failed等现有错误停止。父进程自身内存和结果大小拒绝继续保留原具体原因。 |
| CANCELLED（1401） | 取消由原父进程check_cancel与worker终止负责，原取消异常继续传回调用者；父进程消失走原lifeline退出125。child意外退出125且父进程未取消时仍为失败，不误报任务成功或正常空页。 |

普通源错误仍交付原ok=false/category/retryable/error_type；error_type仅是无敏感内容的错误类型，不由父进程动态导入或还原异常。没有新增自动重试层、逐代码来源记录或运营参数。

配置审计：本步不新增持久化配置。TUSHARE_TOKEN无默认值，仍以已有resource注入的值为本次事实；TUSHARE_BASE_URL有现有HTTPS默认值。当前DG工程中地址的既有读取者为 `tushare_download/configuration.py:ConfigurationLoader` 和 `defs/stock_period_source.py:PeriodHttpConfig`，后者不在本次修改范围；现有完整下载入口和股票技术因子专业版通过前者消费。本次新增消费者是THS父/子请求链，值通过stdin固定到单次请求，环境变化按原进程重载方式生效，不改其它env文件、Prod副本或周月线配置；无需UI开关。30秒、2秒、768MiB、32MiB分别沿run_contracts/moneyflow.py现有请求、清理、内存及结果限制；配置对象不得另写同义环境变量。主链测试必须覆盖resource.token与另一份环境token不同时的取值、地址缺省/显式值、敏感值不入日志、其它六类原输入不变。

本步22项独立临时断言通过：13字段JSON null/Decimal进入现有Raw逐页写入后仍为NULL/精确数值；0和负值保留；NaN/正负Infinity拒绝；两字段解析、合法空末页与无有效响应区分；权限、限流、暂时及未知错误分类；9类源/输入错误能经原source_error还原为预期category/retryable。人工字段样本独立来自doc_id=348和现行Raw类型。另有前述真实HTTP及真实进程回放。这些只证明接入办法和已有边界可用，正式THS合同登记、RequestBuilder投影、worker分支仍待主链开发，不把临时替身计为这些代码已实现。

#### 82.14.3 重叠文件的已有改动

准备开始时HEAD为 `1e5949686`；期间其它线程提交后HEAD前进，不做reset、rebase或回退。以下两个目标文件的内容从准备开始到核对结束未变，均仍为更早的未提交修复；本步不修改或提交它们。

| 目标文件 | 当前工作区内容及后续保留方式 |
| --- | --- |
| `defs/sensors/moneyflow_update_selection.py` | SHA256为 `1a53e558f1c8abf371df993f987e231606b991a59a6c964de983c7985495bcb5`；相对已提交版增加1行、删除20行，删除每日verified_on复核再下载，Raw窗口已齐备即all_ready。该修复与本次“成功但名单非空不自动补采”一致，继续保留。THS新增预检/20点规则仅进入该数据集分支，其它六类保持现有工作区行为。 |
| `defs/sensors/moneyflow_ths_sensor.py` | SHA256为 `1c72d26c65ad5b943441a3f15b526c523a17d6e3ad07fa5e84ff07700ec1cb91`；只有1行说明文字替换。后续按本次实际20点/预检行为更新说明，同时保留成功Raw不重复下载的含义。 |

这两个差异已可明确保留，没有发现代码冲突，不再把“文件未提交”本身列为业务开工阻断。后续修改前复核内容；若仍是以上内容，直接在当前dev-interface工作区保留并开发本次分支。此前七类资金流其余sensor说明及测试仍属原改动，不因共享文件而一起纳入本次提交；提交前按实际差异划分范围，不整批stage其它线程文件，不删除或覆盖它们。已获准保留的防重复下载行为必须有七类回归，不能因另写THS预检入口而恢复每日复核重采。

#### 82.14.4 验证、实施位置和开工结论

2026-11-12使用项目现有环境，在工程外临时目录运行 `test_moneyflow_transport.py` 及七类资金流sensor测试：261项通过，耗时190.38秒。传输测试包括真实受控子进程、30秒请求期限、取消时终止子进程、截断/超大结果和原错误类别；sensor测试包括已成功Raw跨日不再下载、失败复核不覆盖原成功事实、优先当日未完成日期和原有调度规则。仅有现有依赖的弃用/预览警告。它们证明现有工作区修复和传输基础仍有效，不证明尚未编写的源预检、合并、metadata或Silver首次接续已经通过。

实施任务保持在原第82.13节，下面明确本步补齐内容的代码及后续回归位置：

| 已补齐口径 | 主链实施位置及必要验收 |
| --- | --- |
| 单日源预检和共享期限 | `defs/sensors/moneyflow_update_selection.py` 的THS选择分支和THS专用source_readiness；THS sensor使用现有Tushare resource，组装声明与测试同步。`test_moneyflow_ths_sensors.py` 及新增THS源预检测试覆盖完整三页、24/25、合法额外停牌不抵消缺码、源分页失败/错日/重复、上游不就绪、共享deadline超时均不提交；须有快速完整页可以提交的正例，不得用每页预算误拦正常变化。 |
| 两字段输入和HTTP接入 | `moneyflow_transport.py`、`moneyflow_request_worker.py`、DG完整合同/绑定、`RequestBuilder.build_page`；扩展 `test_moneyflow_transport.py` 和下载组件request_builder/source_response测试。证明两字段可在共享剩余期限内请求、完整13字段和其它六类仍保留原30秒准入，未知字段/重复投影拒绝，父子结果及9类错误的对应精确，容量/清理/取消不伪成功。 |
| 合并、两个名单与事件 | 原日更Raw writer/publication/资产结果和相应THS测试，保留列式SQL；验证真实已有字段与NULL的独立字面值、缺整条记录和NULL两个数组、name计入、排序去重、物化后数组能读回。新主链完成后按真实cursor/SensorResult及正式事件类型补一次单日隔离链，不能把本次98字节摘要替身当作完整框架返回验收。 |
| 重叠修复保留 | 继续以当前两个已核对文件为起点；七类现有sensor测试应保持通过。既有未提交修复不以本次名义整体提交，其余六类不进入THS新预检分支。 |

测量使用的DuckDB均关闭spill和扩展自动安装/加载，仅写临时目录；PostgreSQL事务强制只读。真实源仅5次请求，正式文件身份不变。临时instance均在本任务目录，未初始化/写入正式instance；没有安装依赖、改配置、启停sensor、运行正式job、补Raw/Silver或再次清理正式staging。有效结果已回填本节，临时脚本、响应、隔离instance和测试文件收尾删除，不新建长期报告。

开工结论纠正记录：本节测量和原有测试继续有效，串联审计发现原Silver提交方法与共用合同不符时，已撤回提前给出的“具备编码条件”。管理员确认的Raw临时源不齐及THS错误映射见第82.15节；此后按实际需求核对并确定保留原Silver标识，见第82.16节，不再沿错误批次方法实施。主链尚未开发，不能凭准备阶段样本或既有测试宣称新分支已验收。

### 82.15 串联审计后的说明与确认（2026-11-12）

本节记录串联审计提出的两个问题背景，以及管理员确认的Raw暂时源不齐和THS错误映射规则。两个标识问题随后已按第82.16节完成核对并纠正，不再列为待讨论项。本次只修改原方案和LLD等文档，不修改Python、共用合同、正式配置、历史任务、cursor或Lake数据，不运行正式任务、不请求源端，不引入全历史迁移或新的状态表。

#### 82.15.1 为什么共用方法要求上游运行ID

`producer_run_id` 指生成本批结果的那一次上游任务运行编号，用于本链路时才对应Raw运行ID。调用者从现有任务上下文取得它，不需要管理员另填一个参数。这是仓库自己的批次合同，不是Dagster强制要求所有下游判重都使用上游运行ID。

历史依据：2026-06-11提交 `95253d9c0` 引入 `run_contracts/run_keys.py` 时已要求payload包含producer_run_id；[原运行治理方案第5节](dagster-run-key-governance-optimization-plan.md)和[LLD第7.1节](dagster-run-key-governance-low-level-design.md)规定前复权股票分钟线MACD/KDJ修复从真实前复权因子修复批次接续。原需求中，同一天、同一批受影响股票重新修复一轮，下游需要识别新的上游执行；因此将真实上游运行ID加入摘要。当前 `build_gold_stk_mins_qfq_factor_repair_check_metadata` 仍按producer_run_id与股票代码摘要调用该方法，重复看到同一轮结果不重复提交，新上游运行形成另一批结果。

本次同花顺个股资金流向已经确认的是日期及实际Raw内容判重：Raw运行A和B即使运行编号不同，只要日期和文件内容相同，Silver仍只自动提交一次。上述批次方法不能直接充当本次内容判重方法。之前将仅有dataset/trade_date/file_sha256的payload写成可调用方式，是本方案的选型错误；不得通过填假producer_run_id或更改所有其它消费者来掩盖它。随后核对确定继续使用现有asset-update标识，具体纠偏及验证见第82.16节。

#### 82.15.2 旧提交记录的范围和成本

已有任务及其提交标识保存在Dagster任务记录中，不在Raw/Silver文件中。本次真实需求是：以后某日Raw成功时，识别该日期和该份内容是否已经自动提交过Silver，包括失败或取消的提交。它不要求复制、改写、重新提交所有历史任务，也不要求全局读取湖数据。

改为成功事件触发不需要更换现有提交标识。本次已经核对并确定保留原日期和文件摘要对应的asset-update字符串，原记录直接继续用于防重复，没有历史数据迁移这一步，也不需要新旧标识查询、兼容分支或全量导入。与现行规范的对应及真实隔离记录验证见第82.16节。

开发成本只保留本来需要的成功事件回调、原标识构造、提交前状态判断及切换回归；旧记录迁移、改写和额外兼容查询均不需要。本次没有依据给出主链开发工时，不把下节的小型核验耗时当作开发耗时；不建立全历史清单、不读取所有旧任务明细，不修改共用请求构造器。

#### 82.15.3 Raw下载后缺码达到25只（管理员已确认）

预检缺失小于25只但Raw实际完整候选缺失达到25只时，按暂时源不齐处理。必须在覆盖检查失败处明确使用 `MoneyflowContractError(..., retryable=True)`，由原Raw资产继续输出现有 `goldenshare/retryable=true`；不依赖该异常默认false。保留旧文件、旧名单及失败staging，不合并/发布不足覆盖的新候选、不接续Silver。

“可重试”仅表示原Raw sensor可按既有范围和尝试限制再次提交：仍须下一次源端预检通过，仍受 `MONEYFLOW_AUTO_ATTEMPTS` 及原请求/时间限制；不增加任务内部自动RetryPolicy、额外循环、回查窗口或新重试次数。原sensor范围外的历史手动补数不因此变成自动补数；已成功Raw也不按两个名单自动回查。错误日期、非法主键、重复、缺列、类型或精度错误仍沿原不可重试规则。管理员认为源数据库抖动可能造成这一现象；本方案按观察到的暂时源不齐处理，不把该原因写成已查明事实。

回归须覆盖“预检24、Raw25拒绝且retryable=true、源恢复且再次预检通过后原sensor可继续”和原次数上限；同时证明合法0/24不误拦、确定性错误不自动重试、已成功Raw仍跳过。

#### 82.15.4 HTTP错误来源对应（管理员已确认）

仅在 `moneyflow_request_worker` 的moneyflow_ths接入处，根据现有 `AttemptFailure.code`、`cause_type` 区分真实网络错误与源端业务消息，再转换为原category/retryable/error_type。共用HTTP传输、`classify_tushare_error`、其它六类资金流及股票技术因子专业版原行为保持；不增加错误兜底、请求重试层或业务参数。

必须覆盖：DNS解析错误及TLS错误继续对应原SDK的可重试连接错误；HTTP连接协议读取失败与损坏JSON分开；未知源端业务消息仍不可重试；NULL、真实NaN/无穷和错误字段形状仍按数据合同处理。只有来自真实网络调用的cause_type可用于网络对应，不能根据源端msg文字猜测成网络故障。对照代码包括现行requests适配器、通用HTTP的 `_io` 和父进程 `source_error`；不以“新category能经原解码器读回”代替新旧错误行为对照。

上述规则已确认，尚未写入运行代码。原22项临时断言和261项既有回归保留其原覆盖范围；主链开发时补充此节的正反例，不宣称旧测试已证明新增对应和暂时源不齐分支。

### 82.16 按日期与Raw内容继续使用原提交标识（2026-11-12）

管理员要求以实际业务需求纠正不适合的批次选型，并核对保留原标识的办法。本步目标为核实既有字符串及Dagster防重复依据，纠正原方案、LLD和相关运行规范；不开发主链、不修改builder或其它消费者，不部署、不写正式任务记录或Lake。依据为当前THS共用选择器、run_keys、已安装Dagster sensor提交代码和已有成功事件资产更新实例。

已核实的实现为 `build_asset_update_run_key(subject=contract.silver_asset, unit_id=目标日+":"+最终Raw文件摘要)`，固定得到 `silver_moneyflow_ths:<YYYY-MM-DD>:<64位Raw文件摘要>`。本次继续使用此字符串和统一builder，Sensor名称、目标job及代码位置/仓库身份保持不变；只将触发时机改为Raw任务完整成功。不同Raw运行只要日期和实际内容相同，仍对应同一标识；实际内容变化则得到不同标识。不将producer_run_id加入该key，也不改用build_batch_id或新增upstream_batch_id字段。

对应现行规范的依据：`gold_stk_mins_qfq_macd_kdj_daily_update_job_sensor` 已是run_status_sensor，其 `_run_request_for_trade_date` 仍使用build_asset_update_run_key。普通资产更新与按上游批次消费是不同业务需求，不能由sensor装饰器类型决定采用哪种标识；本次保持普通资产更新身份，不改变前复权修复和周/月线真实批次交付的规则。规范中原先“所有上下游触发均需批次ID”的笼统表达同步澄清，不能再次据此误选方法。

已安装Dagster的 `fetch_existing_runs` 按run_key取已有记录，再匹配Sensor名称及代码位置对应的仓库；没有用普通sensor/run_status_sensor类型区分已有记录。`_get_or_create_sensor_run` 遇到已启动或终止的同key任务直接跳过，NOT_STARTED复用已有运行，均不创建第二个任务。因此本次无需迁移、改写或全量核对旧提交；事件回调只处理本次成功Raw的日期和摘要，并保留原有“Silver已成功消费该内容则跳过”的判断。旧事件游标仍按第82.13.5节正常切换，不能将事件游标与持久的运行防重复记录混为一谈。

本步已执行的隔离核验安排：使用项目现有环境和工程外临时目录，生成字面日期/摘要样本验证原key不变、Raw运行ID不参与、不同内容或日期产生不同key；只在临时SQLite实例保存6种运行状态的人工Silver记录，调用已安装Dagster的上述查询及复用/跳过方法，验证旧普通Sensor记录可由同名成功事件Sensor继续识别；另用不同Sensor或仓库的人工记录证明不会串用。远程代码位置仅用描述对象，没有启动服务、加载正式Definitions或执行任务。边界为单个临时实例、6条目标状态记录和2条隔离反例，未读正式历史；恢复及最后核对复用同一组样本，没有源请求或新增性能限制，临时目录已清理。实际结果如下，不把它当作主链端到端验收。

核验结果：13项临时断言通过，使用8条人工任务记录，验证步骤合计0.323467秒。字面key完全保持；FAILURE/CANCELED/SUCCESS/QUEUED/STARTED旧记录被跳过，NOT_STARTED复用同一run_id，调用前后任务数不增加；其它Sensor或仓库的相同key不串用；新日期和新内容没有被旧记录拦住。使用真实临时SQLite、实际普通及成功事件Sensor定义和已安装Dagster查询/跳过函数；远程Sensor的代码位置描述由替身提供，没有启动代码服务或评估正式Sensor，也没有执行Raw/Silver任务。该耗时是本组有界核验，不是主链开发工时或生产延迟保证。

实现仍落在原THS成功事件Sensor内，复用现有key及RunRequest builder。回调确认Silver尚未成功消费该内容时返回原key请求，由Dagster现有查询识别已提交记录并跳过或复用，不新增项目自己的历史提交扫描和重复判重实现；不按Raw运行ID或事件storage id构造新身份。摘要必须取最终已发布Raw的file_sha256；原发布器对业务内容相同的候选复用原正式文件，因此不能用本轮源候选或重编码候选的摘要制造新版本。原成功、失败及取消的自动提交都继续阻止同内容自动再投，人工恢复仍用原Silver job及分区。

相关文档同步：原方案第86.9节、两份运行治理文档的本次内容更新小节及CODING_STANDARDS的适用范围已同步。共用Python、当前THS Python、正式配置及数据均未修改；其它线程已有文档差异保留。临时脚本、实例和核验结果收尾删除，有效结果只保留在本节。原按执行批次生成新key的路线和旧提交迁移预设均撤回，本项选型已纠正；新主链开发及整体验收仍按原范围进行。

<a id="moneyflow-ths-stage-0-5"></a>

### 82.17 阶段0.5：取数进程开销评估与阶段1验收准备（2026-11-12，前置准备已完成）

#### 82.17.1 目标、顺序和边界

目标是分清每页进程启动、初始化、HTTP及解析、结果传递和退出各花多少时间，并核验内存与停止行为，据此判断是否值得改变进程使用方式。阶段0.5先完成静态评估和测试准备；正式HTTP分支尚未开发，不提前假定其成本，也不为填满阶段0.5先开发一套HTTP或复用实现。阶段1按第82.13.3、82.14.2节完成接入后执行本节规定的实测，并把结果回填本节。阶段0.5准备完成与阶段1测量通过分别记录。

本次范围只含同花顺个股资金流向及其必要共享调用审计。阶段0.5不修改生产worker生命周期、引入线程或进程池、常驻服务、并发请求、自动重试层或新的运营配置；不改变20点登记、缺失小于25只、两个Raw名单、合并、Silver事件及原run_key规则。进程复用是可能的后续设计，不是本节已经授权开发的内容。正常开发顺序为[原方案第86.10节](dagster-moneyflow-tushare-onboarding-plan-v1.md#moneyflow-ths-stage-0-5)所列0.5、1、2、3、4、5、6。

#### 82.17.2 当前代码依据与影响面

| 位置 | 已核对的事实及本步用途 |
| --- | --- |
| `defs/source_readiness/moneyflow_daily.py:collect_daily_moneyflow` | 单日两轮，每页调用原传输，两轮等待60秒；用于确定正常请求数量、等待和总预算，不在本步移走分页或稳定性校验 |
| `defs/source_readiness/moneyflow.py`、`moneyflow_transport.py:call_moneyflow_source` | 大盘及另外六类日更共同使用原传输；父端每次Popen并在完整结果和正常退出后接受该页。不能凭修改函数名或可选参数假定消费者无影响 |
| `defs/source_readiness/moneyflow_request_worker.py` | 只读一条请求、设一次绝对期限、返回一帧后退出；另一个线程读取stdin监测父进程消失。复用不能只加循环，否则后续请求可能被该监测线程读取，且旧计时器、父端退出判断均不适用 |
| `tushare_download/http_transport.py`、`source_response.py` | 复用已有单次HTTP和NULL/Decimal解析；HTTP仍是同步调用，不能只在线程外停止等待就声称实际请求已结束 |
| `tests/test_moneyflow_transport.py` | 已有受控真实子进程、慢响应期限、取消、父进程退出、坏帧、容量与RSS拒绝验证；保留其真实边界，不换成假源后声称进程行为已通过 |
| `tests/tushare_download/test_tushare_download_http_integration.py`、`test_tushare_download_source_response.py` | 已有本地HTTP、真实解析和协议反例，沿其方法准备THS样本；不会以下载组件测试代替新THS接入测试 |

本轮使用CodeGraph `codegraph_explore` 核对采集器、传输及调用链，并以当前源码补齐共享调用和测试消费者。该链位于独立DG工程，不修改Prod、主系统API或前端。若后续实施修改共用传输，七类资金流及股票技术因子专业版的已确认相关回归继续按第82.14节执行，不能只跑THS新测试。

#### 82.17.3 分步开发及测试准备

1. **阶段0.5核对基线。** 记录当次代码版本、相关文件差异、现有期限和结果边界、已验证合同及旧测量条件。第82.14.1节三页1.517521秒包含回放IO，不是纯启动时间；第70.26节SDK单页结果和261项回归190.38秒也不能替代新HTTP的测量或人力工时。当前没有足够依据认定进程启动是主要耗时。
2. **阶段0.5准备独立夹具和计时设计。** 字段名、顺序、日期及数值语义以本地doc_id=348和现行Raw schema为依据；业务字段NULL、零、负值及精确小数使用独立字面预期。容量样例沿2026-11-10已核实的5218条规模，人工构造2000、2000、1218三页，offset为0、2000、4000。正式测试准备保存在 `tests/fixtures/moneyflow_ths_worker_stage05.json`，只含字面样本、分页边界和生成规则，不保存整日大文件或新增执行入口；临时三页仅在工程外生成、校验和清理。人工代码只用于请求、传输及容量测试，不证明全部代码真实上市或源端当前齐备；不读正式湖文件或重取源数据来生成夹具。
3. **阶段1实现已确认接入。** 按第82.13.3、82.14.2、82.15.4节完成完整合同/绑定、内部字段投影、THS输入地址、HTTP结果及错误适配；先保留原每页进程方式。登记新增合同时，同步 `test_stk_factor_pro_contracts.py:test_formal_registry_and_http_mapping_have_one_current_contract` 中写死的单合同、单绑定预期，使其精确覆盖实际批准的登记集合；股票技术因子专业版字段、版本、绑定及拒绝规则保持，不放宽为只检查“包含”。未完成前不加入依赖不存在符号的测试，也不以skip/xfail把缺失实现标成通过。
4. **阶段1增加隔离计时。** 扩展原传输测试，并在拟新增的 `tests/test_moneyflow_ths_worker_performance.py` 内放THS具名夹具和计时用例。用现有测试专用 `_command` 及受控worker包装记录时间；新增测量记录只写本任务临时目录，不改变正式stdout结果帧、业务异常、日志合同或metadata，不增加生产配置、入口参数或测量框架。测试包装必须调用实际THS父端、worker、HTTP和解析，不再用SDK回放冒充新HTTP接入。
5. **阶段1执行正常及必要反例。** 正常分页使用实际父子进程及只监听127.0.0.1的测试HTTP服务、假token；核对完整行内容、请求顺序及退出，再记录耗时和内存。另复用已获取的含NULL小样本，在工程外调用现有Raw写入器并读回，独立断言NULL、零、负值和精确数值，避免只证明JSON解析。错误、超时、取消及结果边界按下表和原阶段1矩阵验证。
6. **阶段1回填结论。** 保存实际版本、条件、分段耗时、内存、请求/启动次数、结果和局限到本节；临时记录用于核对后清理，不另建长期报告。先判断现路径是否满足原要求，再判断有无值得继续评估的启动开销。不预设加速比例或节省秒数，不以一次样本或启动次数减少宣布稳定性能提升。

阶段0.5的准备不等于第3～6步已经执行。它不以尚未取得阶段1实测为开工阻断，也不免除阶段1交付实际测量的要求。开发、运行测试和正式操作继续按各阶段授权推进，本轮仅修改文档。

#### 82.17.4 计时与内存记录方法

父子进程沿当前绝对期限使用的同机 `perf_counter`，统一记录秒；正常每页定义以下事件，不将重叠计时重复相加：

| 事件或区间 | 含义 |
| --- | --- |
| t0 | 父进程创建本页子进程之前 |
| t1 | 子进程受控包装开始执行、尚未导入业务模块 |
| t2 | 实际HTTP单次传输调用之前，输入接收、校验及配置装配已完成 |
| t3 | 实际HTTP及JSON解析返回之后 |
| t4 | 父端收齐并校验传输结果、确认子进程正常退出并完成本页清理之后；不含后续Raw写入及业务检查 |
| t1−t0、t2−t1 | 分别为进程启动，以及初始化/输入接收/装配；第二项不是纯模块导入时间 |
| t3−t2、t4−t3 | 分别为HTTP及解析，以及结果交付/校验/退出清理；不将未独立观测到的网络、解析或序列化时间再人为拆分 |

每页总耗时为t4−t0，上述相邻区间之和须与其相符；完整单日总耗时另记录，包含实际两轮等待和测试自身开销，不由分页耗时冒充。测量日志写盘计入测试开销，不扣除未经测量的包装成本。初始化占比可用各页(t2−t0)之和除以各页(t4−t0)之和描述，只能称该样本的启动及初始化占比，不能直接推成复用可节省的比例。

保留父进程与每个子进程的现有峰值RSS和检查结果；离散采样只称采样值，不称连续峰值。若以后进入复用对照，还须观察各页结束后的占用、60秒等待期的常驻内存及退出后回收，区分峰值下降与占用时间变长；不能从进程数量减少推断内存一定减少。

#### 82.17.5 测试及验收对应

| 检查内容 | 必须取得的证据 |
| --- | --- |
| 完整13字段正常分页 | 三页两轮共6次本地HTTP、6次串行worker启动；各页、两轮和独立预期逐项一致，最后1218条短页结束；正常完成后无遗留子进程 |
| 两字段预检传输 | ts_code/trade_date三页共3次本地HTTP；字段顺序正确，全部分页共享原30秒期限，在剩余不足30秒但仍足够时可完成；不把此项当阶段2正式sensor验收 |
| NULL和数值 | 股票名称及数值NULL原样保留，零/负值不丢失，精确小数写临时Raw后读回一致；NaN、正负无穷、错误类型和精度拒绝。合法空末页与无有效响应分开 |
| 期限、取消与父进程退出 | 沿原真实传输用例证明慢响应会终止、取消和父退出会结束请求；本地期限耗尽、取消、父退出或结果协议等终止失败不领后续页、不伪报空页成功；普通可重试源错误仍只由原请求会话按既有范围和次数处理。单次计时覆盖启动、收发及清理，总预算不重置 |
| 错误和容量 | 既定HTTP类别及实际cause_type映射、截断/超大帧、异常退出、RSS超限或无法读取仍按原合同停止；不增加下载组件或worker内部重试 |
| 原消费者 | 其它六类资金流原输入和失败规则、股票技术因子专业版完整字段行为保持；沿第82.14.4节对应测试验收 |

正常计时新增请求为6+3=9次本地HTTP；NULL写入读回复用已取得的小样本，不新增源请求。9不是整个回归suite的请求总数，失败反例和既有套件按各自具名用例执行、单独记录，不将既有261项记录冒充新分支已通过。

若后续获得复用原型的独立授权，一组正常成对比较才是2种方式×3页×2轮=12次本地HTTP，且两边必须使用同一HTTP、导入、配置、响应、校验和测量方法。旧SDK与新HTTP不可充当这两种方式；完整任务耗时、启动次数、内存及60秒等待分别报告，不擅自删除原等待。12仅是该正常对照组，不包含异常试验或之前阶段1的9次计时请求。

#### 82.17.6 配置、读写、成本、中断及继续

- 本轮阶段0.5文档审计不运行请求、worker、job或sensor，真实源请求和正式数据写入均为0；后续隔离计时只访问本地HTTP、假token和任务临时目录，不读取正式DG实例、数据库或Lake。测试环境继续用项目现有`.venv`，不安装依赖，不改env文件或正式配置。
- 页大小2000、单请求30秒、清理2秒、完整Raw请求与稳定等待共享原300秒/64次上限、父子768MiB、结果32MiB全部沿第82.14节和现行资金流合同；两字段共享30秒。它们是执行约束，不是承诺整个pytest、OS调度或临时文件操作严格限于这些时间。实际30秒截止和60秒等待用真实时间核验；总期限不重置等计时逻辑可用独立可控时钟，不为每个反例反复等待完整300秒。
- 人工容量输入只保留同一个5218行三页样例和当前页，不累积多日、全市场历史或两轮完整返回副本；字节数在固定夹具序列化后先记录，不能拿单帧32MiB当整个临时目录空间上限。测量不做DuckDB全湖扫描，临时Raw读回只针对独立小样本，使用原no-spill及禁自动安装/加载扩展约束。
- 启动、收发、返回和清理按现有单请求及总期限检查。测试失败或中断立即停止该用例、结束并回收本测试自有进程/服务，保留准确失败原因；不把失联或半帧当作成功，不触碰正式DG进程。再次执行仅重跑未通过用例，不重复已通过整套回归，不重发真实源请求；各次实际开销累记，不能只报告最后一次成功。
- 最后验收复用已有固定夹具和测试记录，核对结果、实际请求/启动次数及本测试进程/连接已回收，必要文件可读回，之后清理无用临时文件。原测量1.517521秒及回归190.38秒只作为历史参考；新测试总耗时和开发工时尚无实测依据，不承诺半天/一天或凭空放大预算。试验代码、暂停重跑和最后核对的实际耗时都要记录。
- 正式DG会从当前工作区启动取数子进程，正式源码修改前须按获准维护安排核对本数据集sensor及在途Raw任务，确保正式采集不会读到开发中的改动。正式启停、加载、恢复均须单独落实操作范围与授权，本次文档更新不执行这些动作；阶段0.5不新建分支或worktree绕开当前工作区规则。

#### 82.17.7 结论及是否进入复用改造

阶段0.5准备完成的条件是：当前实现和共享消费者已核对，独立样本、计时、成本边界、正反测试、失败/继续及第一阶段交接均写清；不得据此宣布新HTTP实测或进程复用已验收。阶段1必须交付实际HTTP正常及失败路径证据和分段成本。若现路径满足已确认预算且没有足够优化收益证据，就保持每页进程并继续阶段2；若现路径不满足原质量或执行预算，阶段1失败，先查因，不用“以后复用”放过本次验收。

只有实际开销支持继续评估时，才另行补齐复用进程的完整设计和对应测试，再评审、授权、实施。该设计至少解决本节列明的正常每页完成与任务最终退出、后续请求与父退出监测不争读输入、逐请求计时与总期限、错误后按原重试规则重建、逐页释放、取消/父退出及60秒空闲回收等问题。不能把本节的评估清单当成这些通信和生命周期问题已经设计完成；也不为保留停止能力而擅自改变线程、重试或运营入口合同。

本次没有预设收益百分比、自动选型阈值或新的资源上限。后续结论需给出实际节省秒数、总耗时中的占比、内存及占用时间变化、必须增加的代码和状态、原保证的测试结果与建议，再由管理员决定是否扩大开发范围。没有稳定对照证据时明确写“证据不足”，不以扩大测试、全量读取或提高预算凑出优化结论。

#### 82.17.8 本次文档审计和状态

本小节最初编写时仅补充原方案和本LLD；随后获准的阶段0.5准备执行及独立审计见第82.18节，当前HTTP分支、计时测试及复用原型仍未开发或运行。静态串联已明确以下衔接：阶段0.5前置准备不依赖阶段1代码；实际测量留在阶段1验收；两边同HTTP才能讨论进程复用收益；普通回放不是纯启动耗时；测量不新增业务metadata；原进程停止保证、共享消费者及正式工作区维护边界保留。业务口径没有新增待拍板事项，进程复用的实施决定仍留到取得证据后。

本节完整覆盖的是评估准备及现有每页进程方式的阶段1测量验收，不是尚未选定的复用进程生产设计。主链尚未实施，新增计时测试尚未运行，本次未授权或执行正式操作，均不得记为已经完成。本次仓库文档完整性三组检查通过，另针对两份Lake文档新增链接和显式锚点逐项核对通过，差异空白检查通过。与本轮修改前的文件核对，已有业务正文和其它线程差异保留，只更新当前状态、第一阶段计时衔接说明并追加本节及原方案对应小节；不将文档检查通过扩大为运行代码或正式数据已验收。

<a id="moneyflow-ths-stage-05-complete"></a>

### 82.18 阶段0.5执行约束、交付与独立审计（2026-11-12，准备已完成）

#### 82.18.1 本次授权和实施前约束

管理员已授权严格按第82.17节推进阶段0.5，并在完成后独立审计。本次只执行第82.17.3节前两步及其准备验收：核对代码、准备人工夹具、列清测量和测试对应；不进入该节第3～6步的HTTP开发和实测。阶段1的正常9次本地HTTP和可能后续对照的12次本地HTTP都不在本次执行。

当前基线HEAD为 `a74374cc3decbf8941e71e3f4d6d1a82d987f2c4`，工作区为dev-interface；两份原文档已有未提交改动，保留原内容。开始前在本任务临时目录记录19个相关源码/现有测试文件的SHA256，完成时再次比较。当前THS HTTP合同尚未登记、worker仍调用SDK、只接受完整字段；这些是阶段1已知差距，不提前修改或伪报通过。

本次正式改动只允许两份原方案/LLD及一个测试夹具 `lake_console/orchestrator/tests/fixtures/moneyflow_ths_worker_stage05.json`；夹具仅位于测试目录，正式取数模块没有新增读取者。临时生成与独立复核脚本、七份展开样例及输出均放 `/private/tmp` 本任务目录，完成核对后清理；不新增生产模块、测试框架、待跳过的HTTP测试或永久过程报告。

| 硬要求 | 本次落实与独立验收 |
| --- | --- |
| 原字段合同与NULL口径 | 分别读取doc_id=348输出表和Raw列合同，不从待测消费者反推；13字段顺序一致，两个键非空，名称和10数值允许NULL |
| 独立人工数据 | 以固定字面样本和生成规则准备三页；独立复核程序不调用生成器，不用生产解析器生成expected |
| 期限与生命周期保持 | 源码确认单次30秒、总300秒、60秒间隔、64次请求及父子退出规则；本次不启动worker或改变计时器 |
| 测量和后续测试可执行 | 将t0～t4对应实际函数，列清既有测试和阶段1需补场景；未来实际调用、CPU/内存数据仍待阶段1 |
| 改动边界 | 相关19个源码/测试文件前后摘要一致；新增文件只含测试数据，不能调用源接口、实例或正式Lake |
| 独立审计 | 使用单独进程重新读合同和样例，核对分页、完整值、精度、NULL、投影及边界，并用故意改坏的临时副本证明复核会拒绝错误 |

#### 82.18.2 固定样本、数量和继续成本

正式夹具声明人工样本、目标日期20261110、独立代码序号1～5218，代码为六位十进制序号加`.SZ`。第一条代码000001.SZ的11个可空业务字段全部为NULL；第二条000002.SZ及后续默认行使用以下独立字面值：名称“人工样本”，pct_change=-1.2345、latest=10.2301、net_amount=-1234.5678、net_d5_amount=9007199254740993.0001、buy_lg_amount=0、buy_lg_amount_rate=0、buy_md_amount=12.3456、buy_md_amount_rate=1.2501、buy_sm_amount=-12.3456、buy_sm_amount_rate=-1.2501。大数的整数部分超过2的53次方，且保留四位小数，用于后续证明HTTP/Raw未经过浮点数损失；它是刻意构造的合同样本，不是市场观测。四位小数依据当前Raw的DECIMAL列定义。

展开完整字段三页、代码/日期投影三页，以及前两条的小样本一份，共七份临时JSON；代码/日期顺序固定为ts_code、trade_date。完整字段和投影各5218行，小样本2行，文件累计序列化5218+5218+2=10438行，独立人工代码仍是5218个，不能混称10438只股票。每次只生成或复核当前页，最多2000行；三页边界为000001～002000、002001～004000、004001～005218，最后1218行。

独立复核另生成六份单页错误副本，只用于字段、日期、重复代码、小数精度、NULL及投影顺序的拒绝验证，不计入上述七份正常样例。一次正常复核加六次错误复核最多七次；按每次都读完七份正常样例推导，临时记录核对次数上限为7×10438=73066，实际错误复核可提前拒绝。此数是重复审查的记录次数，不是独立股票数或真实数据读取量。

本次真实源请求、本地HTTP请求、worker运行、job/sensor评估、数据库/正式Lake读写均为0。只有本地文件和人工数据操作，不读业务数据、不运行DuckDB、不安装依赖。临时字节数由实际序列化记录，不能套32MiB帧上限；记录准备、独立复核、失败重跑和最后验收的实际时间及内存，不预设无依据的秒数保证。若准备或复核失败，保留准确失败结果，仅重做失败步骤，累计报告成本；退出不留下后台工作。

#### 82.18.3 本次独立审计方法和完成条件

独立复核只读正式夹具、本地源文档、Raw schema及七份临时展开样例，用标准库JSON按Decimal读取。它不导入生成脚本、不调用待接入HTTP或生产解析器；关键预期另写独立字面值。先确认正常样例可通过，再分别改变临时副本中的字段、日期、重复代码、小数精度、NULL值和投影顺序，证明这些真实偏差均被拒绝。拒绝仅证明准备材料与已冻结样本相符，不声称新HTTP、Raw写入或任务取消已验收。

人工复核另外检查：t0对应父端创建前、t1对应受控包装入口、t2/t3对应实际HttpProTransport.fetch_page前后、t4对应call_moneyflow_source返回且finally清理完成；正常6+3次与未来12次的预算各有适用范围，普通源错误仍由原请求会话处理；阶段1未实现的测试必须明确待补。完成条件为以上准备材料、合同/样本复核、禁止项核对及文档检查全部通过，结果回填原方案和本节；阶段0.5准备通过不代表性能优化、新HTTP或正式运行完成。

#### 82.18.4 阶段1测试和测量交接清单

以下为已核对的现有测试及明确的补充位置，阶段0.5只准备和审计，不执行HTTP、worker或原261项回归。拟新增方法名用于明确测试职责，不表示当前文件/方法已经存在。

| 验收对象 | 现有依据及阶段1必须执行/补充的内容 |
| --- | --- |
| 完整13字段、三页两轮和t0～t4 | 复用 `test_moneyflow_transport.py:test_installed_sdk_single_page_capacity_cost` 的真实进程观察方式；在拟新增THS性能测试中补 `test_ths_full_fields_rounds_and_cost`，实际走THS HTTP，验证六页结果而非SDK替身 |
| 两字段及共享期限 | 参考HTTP集成测试 `test_real_response_reads_use_remaining_deadline_after_headers`，补 `test_ths_projection_shared_deadline`，验证三页共享期限、正常剩余时间不误拦及取到一半超时不交付齐备 |
| NULL、零、负值、四位小数和大数 | 现有解析测试 `test_empty_valid_fields_and_actual_missing_business_columns_preserve_values` 只证明通用解析；补 `test_ths_null_and_exact_numbers_reach_raw`，使用本次字面样本，实际HTTP返回后写临时Raw并独立读回 |
| 30秒停止、取消及父进程退出 | 原 `test_installed_sdk_round_trip_and_normal_30s_stream_deadline`、`test_cancel_kills_owned_worker_even_if_term_is_ignored`、`test_parent_death_closes_real_inflight_sdk_request` 保留；补新THS HTTP分支的相同边界，验证连接和子进程回收，不把SDK路径通过直接当作HTTP通过 |
| 错误、输入及容量 | 保留原错误分类、坏帧、RSS读取失败等测试；按第82.14.2、82.15.4节逐项验证THS错误适配及本次五个非法数值样本。普通可重试源错误沿原会话，worker无新增重试 |
| 注册清单与共享消费者 | 当前 `test_formal_registry_and_http_mapping_have_one_current_contract` 在第106行断言CONTRACTS只有股票技术因子专业版、第116行断言绑定数为1。THS登记后这两项预期必然需同步；改成精确登记集合/绑定对应，仍独立证明股票技术因子专业版原合同和完整字段，不删除、放宽或跳过测试。七类资金流回归仍按第82.14.4节 |
| 60秒间隔、总预算和未来复用 | 正常两轮仍实际等待60秒，总预算包含等待；本阶段不新建复用原型。若以后获准复用，另补输入监测不争读、每页计时重设、空闲存活/内存及最终退出等设计和测试，再作同HTTP成对对照 |

上述注册清单调整是此前交接说明漏列的阶段1实施影响，本次独立审计已发现并补齐；不是当前代码已经失败或阶段0.5缺少选型决定。本阶段未修改测试或新增合同。

#### 82.18.5 本次结果、基线和独立审计结论

实际新增的正式人工夹具为2767字节，SHA256为 `b7cc81913493a13b55b515c7f207f3c09679573601395ffcc333ef84a9e9b6e1`。阶段1需要加载小数时应按Decimal读取，不能先将该大数转成float再生成响应。固定夹具和生成规则可重新展开下表，不长期保存重复的全日JSON。

| 临时正常样例 | 行数 | 字节数 | SHA256 |
| --- | --- | --- | --- |
| full-0.json | 2000 | 250188 | c50dfca24ecf3ac6c59f8687cc8ce5db314c36f0154db5bf34957f3059609920 |
| full-2000.json | 2000 | 250233 | 3c7b3f37450c7e968e125b6c7e2bbb6493f05d3c823fc7859005d04aebcfdeeb |
| full-4000.json | 1218 | 152483 | 19a79d4c18cb4ed1b00be4a99015682c221ccdca7465cd725444e4c0d9d63a48 |
| keys-0.json | 2000 | 50064 | cfe4257379f47390e30a9b8c39af7d04f831e622e3df67035a0798b1782c81fa |
| keys-2000.json | 2000 | 50064 | 3b0af9e76f4ad1275a535930a3ef87896df2052ce12f3d65d63b4ec20db648a2 |
| keys-4000.json | 1218 | 30514 | fef8f15ebeb271611e7437c1d06e5fe25ab4224e628b4b6343bb11b7e49df573 |
| golden.json | 2 | 438 | d3bcc670f24dbe4537328d0389644bdb5f646dc7920bd5a7c0a3b39279f83f94 |

正常展开样例合计10438条序列化记录、783984字节；六份错误副本合计1301051字节。两组合计2085035字节仅指样例数据，不含脚本、文档基线和输出。核对时任务临时目录有20个文件、逻辑大小3586343字节；这是该时点实测，不当作磁盘分配块或后续阶段空间上限。

样例准备程序内部计时0.059135秒、进程峰值RSS20234240字节；独立复核程序内部累计0.118776秒，其中正常样例复核0.051695秒、进程峰值RSS29392896字节。它们只覆盖这两段本地准备程序，未计入前后读规则、静态分析、文档修改和收尾检查，不能说阶段0.5全部工作只用了这段时间，也不是HTTP或worker性能。

独立复核结果：13字段顺序与源文档和Raw一致；11个可空字段、四位小数、大数、零/负值、完整分页与投影通过；字段、日期、重复代码、过多小数位、NULL被改为零、投影顺序六份副本均被按相应原因拒绝。五个非法数值样本定义也独立核对；没有运行生产解析器或Raw写入器来生成预期。此处是1组正常样例和6类错误样例的准备材料复核，不是新HTTP的7项测试。

另以只读AST核对现有12个请求和资源常量、两个直接生产调用入口及六类日更加东财大盘共七类资金流的共享关系。19个相关源码/现有测试文件前后SHA256一致；清单为readiness下四个moneyflow文件、daily Raw writer、三个moneyflow/列schema合同、resources、下载组件的http_transport/source_response/request_builder/configuration/dataset_transport_mapping及contracts/__init__、传输测试、HTTP集成测试、解析测试和股票技术因子专业版合同测试。按相对orchestrator路径排序，将每项“路径、制表符、SHA256、换行”拼接后再取SHA256，清单摘要为 `2acf619dd5b6866ea186564c20928339389fcc4f6afdedb6a809a17c04b55a48`。

本次独立审计结论：阶段0.5的前置审查、人工样本、测量与测试交接和成本/失败边界符合第82.17节。注册清单预期需同步这一项已补入阶段1步骤，没有剩余阶段0.5阻断；未新增业务决定、未提前进入HTTP或进程复用。真实源请求、本地HTTP请求、worker、job/sensor运行、数据库及正式Lake读写均为0。收尾再次确认19个相关文件摘要未变，独立复核结果为1组正常样例及6类错误副本符合预期；仓库文档完整性三组、新增链接/锚点及差异空白检查通过，正式夹具摘要未变。任务临时脚本、展开样例、错误副本、基线副本和输出均已清理，只保留正式小夹具及原方案/LLD中的有效结论。阶段1仍须实际完成其全部接入与运行验收。

<a id="moneyflow-ths-stage-1-complete"></a>

### 82.19 第一阶段实施约束与验收（2026-11-13，已完成隔离验收）

管理员已停止正式DG服务和守护进程，并要求推进第一阶段。实施前只读核实未发现Dagster或资金流worker进程，相关七类Raw任务没有QUEUED/NOT_STARTED/STARTING/STARTED/CANCELING记录；数据库事务强制只读。本轮不启动正式DG，不改sensor开关、动态分区、正式事件或Lake数据。起点HEAD为 `06f5cb74b0a0abddb9b3ddf4285f23a3c1723812`，当前dev-interface；本阶段目标源码及现有直接测试文件无未提交差异，原方案/LLD中其它既有差异保留。

本阶段目标仅为第82.13.3、82.14.2、82.15.4、82.17～82.18节已确认的HTTP接入和实测；进程仍每页创建一次。20点/股票集合预检、Raw合并与两个名单、旧20%清退、Silver成功事件均不在本轮实现。

| 硬口径 | 实现位置 | 正反验收 |
| --- | --- | --- |
| 完整13字段、2个非NULL键、11个可NULL业务字段 | 新 `tushare_download/contracts/moneyflow_ths.py`；登记CONTRACTS和HTTP BINDINGS | 独立读取doc_id=348和Raw列合同；缺/重/未知字段不补值，NULL、大数、零/负值到临时Raw读回 |
| 只增加内部投影，默认仍完整字段 | `RequestBuilder.build_page(..., request_fields=None)`新增keyword-only参数；显式值为非空、无重复的合同字段tuple，按调用者给定顺序 | 完整下载及股票技术因子专业版默认全部字段不变；空、重复、未知投影拒绝；两字段顺序ts_code/trade_date可通过 |
| 沿原单日请求与进程入口 | `moneyflow_transport.py`及`moneyflow_request_worker.py`的THS分支；其它六类原输入和SDK分支不改 | THS只接受原13字段或指定2字段，父子结果仍原长度框、四个成功key和峰值尾部；无SDK回退 |
| 地址和token按原配置来源 | THS父端以resource.token覆盖环境的内存副本，再用现有read_tushare_connection读取地址；stdin新增base_url | resource与环境token不同仍用resource；地址缺省/显式值正确，凭据不进argv、日志和metadata；其它六类仍五个输入key |
| NULL入口保真 | THS worker内复用HttpProTransport.fetch_page和既有JSON解析，将SourcePage转回原TushareResult形状 | 实际HTTP、worker、父端、临时Raw链验证；真实NaN/无穷及Raw错误类型/精度拒绝，不替换成NULL |
| 限期和错误规则保持 | parent保留30秒/2秒清理；仅THS两字段允许共享窗口剩余不足30秒，创建前仍预留现有清理及一次poll时间 | 其它完整Raw准入仍30秒；两字段三页共享一个deadline、取消/父退出真回收；九类普通错误及本地致命错误、TLS/DNS/连接协议区别正确 |
| 共享消费者迁移完整 | 注册清单测试改精确双合同及双绑定；其余RequestBuilder调用不传投影 | 下载组件、股票技术因子专业版合同、原传输与七类资金流sensor回归；不放宽或跳过旧测试 |
| 计时只在隔离测试 | THS专用HTTP测试和性能测试、工程外受控wrapper | t0～t4及父子RSS、6次完整/3次投影请求及真实60秒等待，退出后无遗留；不改正式stdout或新增metadata |

接入细化：完整参数定义列明doc_id=348的ts_code/trade_date/start_date/end_date，limit/offset由分页规则表达；本次只登记实际需要的BY_POINT单日模式，不扩展区间或运营输入。worker从既有YYYYMMDD参数转换为单日unit的ISO日期，经validate_task/UnitPlanner/RequestBuilder生成源参数；不手写第二套参数builder。分页继续2000、offset从0按2000推进，短页/空页结束。调用单次HttpProTransport，不调用完整下载器或内部重试循环。

HTTP配置显式使用原768MiB、输入64KiB、剩余绝对期限，连接期限不超过既有5秒；内部max_retries=0和空退避序列不增加重试层，原Raw会话继续负责源错误尝试。仅THS两字段准入的最小剩余为既有2秒清理加0.1秒poll，不是新运营配置或额外预算；worker剩余不足现有poll所需时间时沿绝对期限终止，不误报成本地配置错误。普通完整Raw保持原30秒准入和总300秒/64次限制。

错误转换只在THS worker：根据AttemptFailure或DownloadError的code/cause_type生成原字面category/retryable，经现有source_error还原后交原分类器；不改共用HTTP或分类器。DNS、SSL错误族及BadStatusLine/LineTooLong只按实际IO的cause_type归入暂时错误，源业务未知消息仍不可重试。CAPACITY、CLEANUP、cleanup_errors及MemoryError走原本地致命退出126；内部取消退出125，父端取消仍原样传播。fetch_page自带finally关闭本次资源并暴露关闭失败，不再叠加请求或关闭失败兜底。

测试范围：新增THS合同、投影、HTTP worker、错误和性能测试，扩展原投影/登记清单测试；现有七类sensor和传输、下载组件及股票技术因子专业版合同按影响面回归。所有测试、日志和计时产物用项目现有环境及本任务/private/tmp；完整正常计时6次、两字段3次，共9次本地HTTP，错误反例和原套件单独计账。单日完整计时包含一次真实60秒等待，硬停止实测保留30秒；总预算分支可用可控时钟，不重复等满300秒。临时Raw只写既定小样本，DuckDB沿现有no-spill和禁扩展安装约束，不扫描正式文件。

真实源只核对000001.SZ/20261110一个对象、一个交易日完整13字段，最多一次MCP只读请求，不全市场读源；它用于核对真实生产者字段和值，不替代实际新HTTP的隔离集成或声称正式端到端运行。来源事实已在本地doc_id=348和第82.14节核验；新增源样本、隔离测试与正式执行的证据分别报告。

取得的上述一条真实源返回另作一次本地HTTP回放，经实际worker、父端和现有Raw写入器写入临时Raw并独立读回。只增加一次本地请求，真实源仍只请求一次；人工性能样本及9次正常计时不变，不把本地回放写成新HTTP直连正式源验收。

失败、中断和收尾：每个测试用例失败即保留原因并回收自有子进程/本地服务；不重启正式DG或扩大限额。先完成定向验收，失败只重跑受影响用例；已有测试保持通过后不无故反复运行。计时、请求数、源码与计划逐项对账及最后校验回填本节，清理无用临时产物。阶段1通过只代表本步接入和停止/性能要求通过，阶段2及后续业务仍待授权推进。

#### 82.19.1 代码与合同交付

本阶段已按上表完成六个生产文件和四个测试文件：新增moneyflow_ths完整源合同及两个THS测试文件，修改原worker、父端传输、合同登记、HTTP映射、RequestBuilder及两个已有测试文件。原 `test_moneyflow_transport.py` 无差异，阶段0.5人工夹具SHA256保持不变。股票技术因子专业版合同登记测试改为精确两合同、两绑定集合，原字段、版本及拒绝断言均保留。

实际链路为原单日采集器→原父端→原worker的THS分支→现有单次HTTP/JSON解析→原结果帧→原Raw写入器。源端NULL不再经过DataFrame，None直接保留；Decimal沿既有结果序列化为精确文本，Raw按原DECIMAL列接收。两个键仍不能为空，名称及10个数值可为空，合法零和负数保持。缺列、错日、真实NaN/正负无穷、错误数值类型及超过Raw小数位均仍拒绝。只给THS增加内部两字段请求及stdin地址，另外六类仍走原SDK且保留原五个输入key；未修改通用HTTP、解析器、TushareResource或请求分类器。

2026-11-13用MCP只读请求000001.SZ、20261110及显式13字段一次，返回1行，字段顺序与合同一致，股票名称“平安银行”、latest=11.86、net_amount=-3456.58。取得的真实源返回随后在本地HTTP回放，经实际父子进程写临时Raw并独立读回：源行数1、返回行数1、写入行数1、目标行数1、拒绝0，回放步骤0.783410秒。该请求没有扫描全市场或正式Lake；MCP源核对与本地新HTTP集成分别成立，未声称新HTTP已直连正式源或正式Raw任务执行成功。

#### 82.19.2 实测成本及进程使用结论

以下是现有每页进程方式、人工5218条样本、127.0.0.1服务及假token的实测秒数。完整字段为2000/2000/1218三页×两轮，投影为同三页一次；各页使用真实进程、HTTP和解析。各相邻区间之和已独立核对等于t4−t0，测量包装和记录开销未人为扣除。

| 正常组 | 请求/worker次数 | 启动累计t1−t0 | 初始化累计t2−t1 | HTTP及解析累计t3−t2 | 交付及清理累计t4−t3 | 分页累计t4−t0 |
| --- | --- | --- | --- | --- | --- | --- |
| 完整13字段，两轮 | 6/6 | 0.124886 | 2.694015 | 0.279272 | 0.268534 | 3.366708 |
| ts_code/trade_date | 3/3 | 0.035645 | 1.283106 | 0.045495 | 0.014658 | 1.378904 |

完整单日采集实测65.171162秒，含实际稳定等待60.010063秒及原采集检查、分页和测试自身开销；不把3.366708秒说成完整任务耗时。完整字段单页0.509475～0.638144秒；子进程峰值最大155516928字节，父子峰值相加的保守上界最大315998208字节。投影三页共享同一个原30秒deadline，合计1.381109秒；单页0.454504～0.464016秒，子进程峰值最大140509184字节，父子峰值相加上界最大302170112字节。父子峰值未必同时发生，相加值不称连续实测峰值；两组均通过原805306368字节（768MiB）限制。

持续响应的THS请求实测28.078573秒即停止，沿原30秒中预留2秒清理的规则；取消和父进程退出均真实关闭连接、回收本次worker。另用共享8秒测试窗口取得首个2000行投影页后让第二页持续响应，第二页按同一个deadline终止，没有第三页和完整日结果；该8秒仅是故障测试窗口，不新增正式配置。

本地样本确有初始化开销：完整六页启动及初始化累计2.818902秒，占分页累计耗时约83.73%，占含等待的65.171162秒约4.33%。这不是复用可节省的秒数或收益比例；尚未运行相同HTTP的复用对照，更不能外推正式网络耗时。现路径已满足原30秒/300秒及768MiB要求，阶段1继续保留每页进程，不增加复用开发；如管理员后续决定优化，仍须先补齐第82.17.7节的独立设计和授权。

#### 82.19.3 测试、独立复核与边界

| 验收组 | 结果与实际开销 |
| --- | --- |
| 内部投影及合同清单首批 | 23项通过，0.14秒；随后包含在下面466项中，去重统计不重复计数 |
| THS合同、HTTP→worker→Raw及错误反例 | 首批41项通过，8.30秒 |
| THS超时、取消、父退出、七类输入隔离及空页/本地内存错误 | 补充12项通过，32.69秒；与首批不重叠 |
| THS三页两轮、共享期限和中途超时 | 3项通过，73.50秒，包含真实60秒等待和故障窗口 |
| 共享下载组件及股票技术因子专业版合同 | 205项通过，属于下面同一次466项回归；覆盖默认完整字段、投影反例、HTTP/SDK解析及原消费者 |
| 原资金流传输与七类sensor | 261项通过，与上述205项合计466项；本次合并回归170.35秒，不改旧sensor业务口径 |
| 注册与静态治理 | 原受保护启动器15批、113个方法全部通过，批次子进程执行时间累计18.015秒，不含批次准备；未修改测试清单或保护规则 |
| 静态及文档 | 修改文件默认Ruff、src/tests致命规则、原文档链接/锚点、仓库文档完整性及本次diff空白检查通过 |

去重共56项THS专门用例＋466项共享回归＋113项治理＝635项通过；没有skip/xfail或失败被吞掉。上述秒数为各pytest组内部时间，不包括阅读、修改、隔离启动器准备、人工审查和最后收尾，不当作完整开发工时。THS测试本地HTTP为30次：正常计时9、其余成功/失败/停止反例21；另有真实源单行的本地回放1次，不混入正常9次计时。真实源MCP请求仅1次，旧回归的HTTP和SDK请求另属其原测试，不混称这31次。

完成后以独立只读进程核对源码AST、原基线、测试记录和计时；原SDK调用只处在THS以外分支，THS只有一次fetch_page且无循环重试；原父退出监测、Decimal序列化、父端结果解码/回收及资源环境过滤保持。通用HTTP/解析器、请求策略、原采集器和DownloadTask完整字段入口均无差异，人工夹具摘要未变；记录10个本轮Python文件摘要用于收尾核对，按相对orchestrator路径排序，将每项“路径、制表符、SHA256、换行”拼接后再取SHA256，清单摘要为 `af9892873438c99cbe3a41f177720a8605e33baab8c7b009ec8a58912832049c`。CodeGraph使用explore/impact追到原采集器、父子进程、RequestBuilder、page_download完整字段消费者、合同登记与对应测试；完成后sync/status通过。没有主系统API、前端或跨子系统依赖变化，也没有待人工确认的新增边界。

首次独立审查脚本选错了main中的条件表达式（取到峰值单位换算，而非result赋值），修正为明确检查result赋值后复核通过；该失败不涉及生产实现或测试预期修改。收尾确认10个Python文件仍与验收摘要一致，两个原文档的既有内容除明确当前状态外均保留，本地链接目标共336处均存在；DG和本次测试取数进程均未运行。临时审查、基线、样本、计时及测试产物在有效结果落回本节后清理，正式小夹具和测试保留。本阶段没有新增asset、resource、check、partition、job或sensor定义，不改Lake路径，不写正式数据库/文件/事件，不启用DG。阶段1隔离交付完成；阶段2～6及正式发布继续按原顺序独立推进，不能据此宣布已能按缺失名单补数或自动接续Silver。


<a id="moneyflow-ths-stage-2"></a>

### 82.20 第二阶段执行约束、开发顺序与验收（2026-11-13，已完成隔离验收）

本步已经管理员明确授权，严格复用第82.13.2、82.13.6、82.14.1和82.14.4节，不改业务口径。阶段1提交为1c850c524，当前dev-interface；开工再次只读确认DG及moneyflow worker均停止，当前安装版本sensor RPC默认60秒。不启动正式DG，不评估正式sensor、不提交任务、分区或事件，不写正式Lake。两个原文档及四个已有目标文件的当前内容在工程外记录摘要；共享选择器/THS sensor仍与第82.14.3节的更早修复一致，保留这些修复及其它线程差异。

#### 82.20.1 硬口径、代码位置及消费者

| 硬要求 | 本步实现位置 | 必须取得的验收 |
| --- | --- | --- |
| 只对THS从20点登记、Raw预检 | moneyflow_automation.py的MoneyflowAutomationContract增加typed register_start、missing_record_limit；THS为20:00/25，另外六类默认原22:00/无覆盖配置 | THS 19:59等待、20:00可登记及预检；另外六类仍22点；THS旧Silver轮询暂保留22点，不提前进入阶段4 |
| 原选日/次数保持 | moneyflow_update_selection.py沿原窗口、活动任务、ready、失败和六次run key判断；仅可提交THS Raw的分支在item.update及RunRequest之前调用新预检 | 当日优先、只一个目标日；已成功、活动运行、不可重试、次数用尽、日期未登记时不请求源；源预检失败不增加attempt、不保存半批代码 |
| 同接口完整两字段分页 | 新defs/source_readiness/moneyflow_ths.py；调用阶段1call_moneyflow_source，不调用完整Raw collector、不回退SDK | 字段固定ts_code/trade_date，目标日YYYYMMDD、2000/offset分页；短页/合法空末页结束；跨页重复、错日、NULL/非法键、缺列、超行数/页大小、未结束及源错误均不提交 |
| 目标日应交易集合 | 同新文件调用silver_stock_lifecycle_ready_for_trade_date及最终停牌的AssetReadinessSpec；复用silver_cny_stock_lifecycle_select/stock_trading_universe_ctes | 真正读取临时生命周期和最终停牌文件：上市日含、退市日不含、盘中停牌保留、全日停牌扣除、B股及北交所不入应交易集合；缺上游/失败或错目标check、旧快照、空集合均等待 |
| 严格差集及合法额外停牌 | 预期减本次唯一源代码；额外代码只允许本集合中合法全日停牌 | 0/24放行、25阻断；两边总数相同但缺1/多1不能判齐备；合法额外不能抵缺失，其它额外不能裁掉放行 |
| 期限、SQL及清理 | 从THS Raw evaluator进入记录perf_counter和default_sensor_grpc_timeout所得同次deadline；THS日历和集合查询用moneyflow_candidate_connection及受控Timer.interrupt；源分页再共享min(评估deadline,源开始+30秒) | 消耗本地时间后不重置60秒；慢SQL真实中断且Timer cancel/join；三页共用30秒，失败不领后续页；worker仍阶段1原停止/取消能力；不得调高部署超时 |
| 资源与框架结果 | 只给THS Raw sensor增加tushare required_resource_keys，沿已有resource token/base_url配置；原cursor/result builders | 用真正SensorDefinition.evaluate_tick及临时持久instance验收，返回原SensorResult/RunRequest且cursor保持小，不把完整名单写cursor；登记器/Silver/其它六类不新增源资源 |

MoneyflowAutomationContract是既有固定代码合同，字段名、值及消费者已在第82.13.6节确认；不新增env、Settings、数据库或运营开关。register_start默认引用原MONEYFLOW_REGISTER_START；missing_record_limit默认None，仅THS为25；require_moneyflow_automation_contract仍拒绝修改过的未知合同，不放宽身份检查。完整引用审计覆盖七类sensor、交付readiness、历史事件/continuation及合同测试，Prod、API和前端没有消费者。

#### 82.20.2 具体实现与失败处理

新文件只放本数据集的预检。load_moneyflow_ths_universe读取一次目标日的上市及全日停牌集合，返回expected和full_day_suspended两个frozenset，供本步预检使用，并为阶段3任务内同一口径保留复用点；本步不接入Raw任务的覆盖/合并。MoneyflowThsSourceReadiness只返回reason和预期数/源行数/缺码数，不保存源记录或完整名单；ready只在完整结束、全部身份检查通过且missing_count<25时成立。源错误只输出现有分类或固定reason，不把响应原文、凭据和动态异常文本放入cursor。

元数据按既有事件模式：生命周期要求物化日期不早于所选交易日并通过当前contract/key_integrity/domain三项；最终停牌要求目标分区准确物化及当前三项blocking check对应该物化。合法schema空停牌分区可用；不读raw suspend_d或自行叠加固定事实。上游读取沿既有有界API，在前后检查同一deadline，不新增外层进程或元数据库查询框架。两个资产最多2次limit=1物化查询、6次既有CHECK_HISTORY_LIMIT=5000的检查查询，即请求记录上限2+6×5000=30002；这是沿既有helper的上限，实测调用/返回记录数另记，不能说只读取8条事件。

THS日历查询及集合SQL走同一现有512MB/1线程/no-spill连接策略，临时目录使用已有DEFAULT_DUCKDB_TEMP_DIRECTORY；不新建目录、扩展、文件或持久状态。每个连接在当前评估deadline之前用Timer调用interrupt，finally先cancel/join再关闭连接；不让Timer影响下一次查询。新预检把预期集合的文件/SQL错误、上游未就绪、源合同/分类错误转换为明确等待结果；未知编程错误、KeyboardInterrupt和本地MemoryError不吞掉。父端源请求仍按既有方式回收，源预检不重试。

一次源预检最多N=20000行、floor(N/2000)+1=11次请求（20000整除需空末页），只保留当前页和最多20000个源键；本次分页达到上限但未结束不得成功。每次失败后下一个正常tick从该日offset=0重做，最多同样11次，不恢复半页，不改变原已提交Raw任务六次限制。预检在原可提交条件和run key选择后、attempt写入和RunRequest之前；失败时不写正式数据或伪造Raw成功。

#### 82.20.3 证据、成本、步骤与验收

已核对真实生产者代码及2026-11-13正式文件footer schema，未读取业务明细：生命周期10列、is_cny_stock为BOOLEAN、list_date/delist_date为DATE，文件131779字节；2026-11-10最终停牌4列、trade_date为DATE、suspend_timing可空，705字节。试图使用本机不存在的pyarrow读取footer后即改用项目既有DuckDB DESCRIBE，无安装操作。独立夹具按这两份真实合同构造完整列，关键预期用字面日期/代码，不从待测函数生成expected。源接口沿doc348、阶段1显式13字段的真实单代码样本及第82.14.1节真实两字段三页证据；本步不重复真实源请求、不全市场重读源或正式Lake。实际新预检到sensor返回用本地HTTP、假token、临时文件和临时SQLite完整验证，不能说正式日更已验收。

正常容量沿阶段1人工5218代码，预检三页2000/2000/1218，增加3次本地HTTP/3次实际worker启动；其它边界用具名人工小样本和必要本地失败响应，分别记账。2026-11-13阶段1三页实测1.381109秒、父子RSS相加上界302170112字节，只作同方式已有样本，不保证新完整tick耗时。新完整tick须实际记录SQL/文件/元数据API/源页数、整体elapsed和cursor字节；上游两文件读取、最后比较和SensorResult序列化均计入60秒；源仍30秒，父子768MiB，结果32MiB、输入64KiB不放宽。恢复和最终核对复用相同临时样本及测试记录，不追加全历史/正式数据扫描。

开发顺序：①本节与原方案落档，核对维护/当前源码/合同及影响面；②实现typed合同、THS连接与集合/分页预检；③接入原选择器和资源声明；④同步已有THS测试的20点/资源语义，原选择器回归明确隔离新源预检，不把替身算新链验收；⑤新增独立源/上游/期限反例及真实本地HTTP→worker→原sensor evaluate_tick三页链；⑥按影响面回归七类sensor、THS定义及自动化合同、第一阶段短链、受保护治理，Ruff/文档对账；⑦完成后另以只读审查和独立预期核对计划、源码、测试及版本，补足发现问题，再回填并清理临时文件。不重复已通过的阶段1两轮60秒性能组。

本步必须覆盖0/24/25、同数量不同集合、合法全日及盘中停牌、历史上市/退市、北交所/B股、缺/错目标check和快照、合法空停牌、完整/错误分页、空源/缺列/错日/重复/非法键、请求异常、共享期限/慢SQL、cursor无名单、元数据和SQL调用数、成功Raw及六次尝试边界。不得用skip/xfail或放宽断言掩盖遗漏。中断测试只结束本任务自有进程/连接/Timer，失败保持原因，只重跑受影响用例；有效结果写回原方案/LLD后清理工程外产物。阶段2只交付登记与预检，不表示已具备Raw合并名单或Silver成功事件接续；正式服务仍停止，后续阶段另行推进。


第二阶段补充的消费者核对：tests/test_moneyflow_registration_boundary.py独立遍历七类登记器，但把所有家族固定为22点。它必须同步改为THS在20点、其它六类在22点，并增加19/20/21/22点字面时刻反例；原历史日期排除、漏登记补齐和STOPPED断言保留。临时原生sensor验收使用当前安装版本的partition_loading_context绑定同一临时instance，每个tick另建context并以cursor参数传入上次结果，不混用context.update_cursor与SensorResult.cursor。这些是测试/框架接入细化，不新增业务口径。


#### 82.20.4 实现结果和计划逐项对账

本阶段已完成7个Python文件（4个生产文件、3个测试文件）及两份原方案/LLD。生产文件为moneyflow_automation.py、moneyflow_update_selection.py、moneyflow_ths_sensor.py、新source_readiness/moneyflow_ths.py；测试为原THS sensor测试、原七类登记边界测试、新test_moneyflow_ths_source_readiness.py。原先更早的成功Raw不重复重采修复保留，未顺带修改其它六类文件。没有新增asset、resource类、check、partition、job或sensor定义，仅THS Raw sensor新增既有tushare资源依赖。

| 已确认硬口径 | 实际验收证据 |
| --- | --- |
| THS 20点、其它六类22点 | typed register_start/missing_record_limit只在THS为20:00/25；七登记器19/20/21/22点共28个用例，原历史缺口边界和STOPPED保持。THS旧Silver轮询仍22点，不在本步接入源 |
| 目标日应交易集合 | 实际临时完整10列生命周期及4列最终停牌文件；上市日、退市日起排除、历史D状态仍有效、全日/盘中/复牌、B股及北交所、合法空停牌均有独立字面预期；不读取股票日线或raw停牌来缩小范围 |
| 准确上游事件和文件 | 临时原生物化和check；缺事件、其它分区、失败/非blocking/错误目标、旧快照、缺文件及空预期集合均不调用源 |
| 严格小于25及差集 | 缺0/24允许、25阻断；相同总数而少1/多1合法停牌仍认缺1；合法额外不抵缺，其它额外不能裁掉放行 |
| 完整源及共享预算 | 真实本地HTTP→阶段1真实worker→实际原生sensor返回一个RunRequest；缺列、错日、非法键、跨页重复、空响应、超页/超行数、半批失败不放行；20000行加空末页11请求可完成，超过上限停止；普通源错误不在tick重试 |
| 尝试、cursor及不重采 | 两次预检失败不增加attempt，已有attempt=2原样保留；请求未完成不打印未经计算的0缺失/0返回，不存半批代码；已成功、活动任务、不可重试失败及六次用尽均不会调用预检。原run key及历史手动入口未改 |
| 期限和退出 | 60秒从THS Raw evaluator入口计，日历/集合SQL同deadline真实interrupt并join Timer；上游本地阶段耗尽不再请求源；所有源页共用源阶段开始后的30秒，取min整次截止点，未按页重置；本地取消/内存/未知编程错误未吞掉 |
| 配置和消费者 | 既有固定合同、原tushare token/base_url、统一DuckDB受限连接；没有新env、运营开关或跨工程依赖。七类共同消费者、THS定义、登记、原HTTP短链和治理按影响面验收 |

正常5218条人工容量组：2000/2000/1218共3次本地HTTP及3个实际worker，真正SensorDefinition.evaluate_tick总1.587847秒；包括日历、原选日/就绪判断、上游状态、集合SQL、源请求、最后校验及框架返回。业务SQL为2次（日历及集合），连接配置核验另有4次；集合读取生命周期/目标日最终停牌两份文件。上游有2次limit=1物化及6次limit=5000检查查询，样本实际返回8条记录；不是所有情况下只读取8条。源页共用同一deadline，cursor为666字节、不含完整名单，未实际运行Raw job。三页均通过原父子768MiB及32MiB结果检查，未另测连续峰值，不能将阶段1内存样本套为本次峰值。

上述是127.0.0.1、假token及临时实例/文件的正常完整tick，不是正式源网络性能保证。本轮真实源请求0，正式业务明细读取0；正式只读仅两个具体Parquet文件的footer schema。未启动、重载DG或评估正式sensor，正式分区/运行/事件及Lake写入均为0。本地HTTP累计11次：正常完整tick3次、两个失败框架验收尝试各3次、阶段1短链2次；前述失败不额外请求真实源，不把11次混称正常源预检页数。

#### 82.20.5 测试结果、失败修正和独立审计

| 验收组 | 结果及实际成本 |
| --- | --- |
| 新THS源预检/上游/原生框架 | 去重49项全部最终通过；有界重跑按下述失败记录解释，不能只记录最后10项6.181秒便说完成了全部49项 |
| 既有THS选择器 | 40项通过，24.993秒；增强“不请求预检”的3项另行定向3.421秒通过，属于原40项，不重复计数 |
| 六类原sensor、THS定义、七登记器 | 205+39+28=272项通过，同次157.308秒；没有放宽其它六类口径 |
| 第一阶段短链 | 2项通过，2.057秒；验证NULL到临时Raw及两字段剩余窗口，没有重跑已通过的60秒两轮性能组 |
| 静态治理 | 原受保护入口15批、113个方法全部通过；批次子进程累计18.629秒，不含隔离准备；定义身份清单未新增或放宽 |
| 独立复核发现后的定向验收 | 说明配置来源2项0.756秒、未知数量/attempt保留2项1.784秒，均为上面已有方法，不重复计数 |

去重最终为49+40+272+2+113=476项通过，未增加skip/xfail。最初测试共有10次失败记录，均已保留并对应修正：无运行ID的分区检查重复写入导致3项临时SQLite唯一约束失败；测试context没有显式注入资源导致3项未进入业务；原生RunRequest解析缺少当前版本partition_loading_context、复用context.update_cursor与返回cursor冲突各1项；把30秒源窗口错误地从整个tick开始计、直接假设空runtime_state不会被既有builder删除各1项。修正均依据当前安装Dagster、cursor builder和原LLD既定窗口，未改业务阈值或放宽断言。源预检原38项首轮35过/3失败11.117秒；证据夹具6项重验3.425秒；原生首轮3项失败2.462秒；完整41项39过/2失败15.193秒；剩余2项再次发现上述断言问题3.603秒；受影响用例加新增反例10项6.181秒最终通过。各数字为对应pytest内部耗时，重复方法去重统计，不能当完整开发工时。一次带-k的组合命令未选中计划中的2个短链，已经另以明确节点补跑，不把未选中计为通过。

独立审计使用工程外新进程，不导入本次测试模块/夹具/预期生成器。先按LLD复核源码AST、仅THS分支、七类固定合同、资源、请求顺序、attempt写入前预检、原成功跳过、共享截止点及Timer清理；再另造2026-10-08/不同代码的30条完整生命周期和合法空最终停牌，写临时原生事件，用独立字面6条/5条源返回验证缺24允许、缺25阻断。独立运行没有真实源请求、没有Raw job或正式操作；最后一次复核内部0.702842秒通过。初次复核通过后的一次复跑因审查脚本重复使用已存在目录中断，已改为每次独立临时目录再通过，不涉及生产变更。汇总各XML最新用例结果确认363个非治理方法无未解决失败，另113项受保护治理通过。

独立复核同时收口两处说明问题：sensor描述中的20点/25只改为直接读取同一自动化合同；源预检未完成时不把未知数量显示成0，完整覆盖失败仍显示准确缺码数量。对应定向测试通过，源码复核再次完成。未发现本阶段剩余实现冲突或待拍板事项。CodeGraph explore/impact及当前引用核验覆盖共享选择器、七个包装/登记器、固定合同、原readiness、历史continuation与测试；没有Prod、前端/API或跨子系统变更。完成后sync/status复核，并以修改文件默认Ruff、全src/tests致命规则、文档及diff检查收尾。

7个本轮Python文件按相对orchestrator路径排序，将“路径、制表符、SHA256、换行”拼接后取摘要为2d7f663cb040491524f8cde6e6e3f842182cb1d4a1e9b8eb841c675d171b2ccb。任务临时目录在一次收尾统计时逻辑文件合计452608593字节，含多轮临时SQLite/Parquet和输出，不是磁盘分配或上限；有效结果写回后清理本任务及15个受保护批次临时目录。阶段2隔离交付完成；本段记录当时提交前状态，后续提交c95c385f6见第82.21节。该次验收结束时正式DG继续停止；阶段3Raw真实候选覆盖/合并/两个名单和旧20%清退、阶段4Silver成功事件及后续整体/正式验收尚未进入。


<a id="moneyflow-ths-stage-3-preparation"></a>

### 82.21 第三阶段实施清单与开工条件（2026-11-14，开工前依据，结果见第82.22节）

本次授权只补齐开工审计发现的文档缺口，沿第82.2～82.10、82.13.4、82.13.6～7节已确认业务规则。阶段1提交1c850c524、阶段2提交c95c385f6；后者7个代码/测试文件的摘要仍为第82.20.5节记录的2d7f663cb040491524f8cde6e6e3f842182cb1d4a1e9b8eb841c675d171b2ccb。本次没有修改实现、启动服务、运行测试任务或请求真实源。主方案第86.4节漏更的SDK、22点和无预检描述已纠正；历史记录保留当时范围。

#### 82.21.1 本阶段目标、禁止项与当前代码依据

第三阶段只实现同花顺个股资金流向Raw的实际源覆盖、同日旧记录合并、两个metadata名单和旧20%依赖清理。继续原Raw job、日期分区、writer互斥、HTTP worker、完整13字段和源单位，不新增业务输入、配置项、表、来源追踪、job、sensor或备份。正式路径仍为/Volumes/datasource/data_lake，run staging仍为/Volumes/datasource/data_lake_staging。Silver仍由现行实现读取最终Raw；成功事件及删除启动重复检查属于阶段4，不在本步提前修改。

当前代码与调用方已用CodeGraph explore和实际文件核对：update_daily_moneyflow_raw仍整份发布raw.parquet，向所有六类日更个股/板块消费者统一执行旧数量检查；publish_moneyflow_update_file具有候选校验、旧目标检查、语义相同复用、intent/complete及移动后恢复能力。Raw资产_result已经转交结果metadata，通用metadata builder有其它资产消费者；不得为本步改变通用JSON处理。moneyflow_continuation/state.py:NativeBackend.audit仍把receipt行数/摘要及verification与最终Raw等同，需要同步修改。现行完整源合同及独立字段夹具继续来自本地doc_id=348、现行Raw schema及阶段1/2已核实边界。

| 实现位置 | 本阶段具体动作 | 保留与边界 |
| --- | --- | --- |
| defs/io/moneyflow_daily_update.py:update_daily_moneyflow_raw | 仅dataset=moneyflow_ths分支接入目标日集合、源候选覆盖和合并；来源校验与最终发布分开；返回最终行数、发布摘要和两个数组 | 原函数签名、两轮源校验、其它消费者原行为及取消/预算检查保留；不改Silver入口或expected_raw_hash |
| defs/source_readiness/moneyflow_ths.py:load_moneyflow_ths_universe | 复用阶段2现有集合读取，Raw传本次started+300秒绝对截止点 | 不调用两字段预检、不重启60秒sensor期限、不再请求一轮源；沪深A股、上市/退市和最终全日停牌规则保持 |
| defs/io/moneyflow_ths_raw_merge.py（计划新增） | 只放本数据集的源覆盖SQL、同日FULL OUTER JOIN/COALESCE和最终名单/计数查询，不增加类或执行入口 | 现有raw writer只生产来源两轮，发布器只负责文件提升；现有模块没有按字段合并能力，单独放本数据集SQL可避免把11字段规则散入共用六类流程。复用现有schema、连接、源集合和发布器，不另写采集或发布框架 |
| defs/assets/moneyflow_ths.py:_result及Raw资产 | 只将missing_record_codes、null_value_codes显式包装dg.MetadataValue.json；最终row_count交标准参数，其余现有源信息沿用 | 不能将数组塞receipt/checkpoint；通用build_materialization_metadata不改，Silver无名单时保持原结果处理 |
| defs/asset_guards/moneyflow_row_count.py | 移除THS在旧数量基准消费者集合中的登记；Raw THS分支不调用baseline/decision、不写row_count_guard | 仍使用旧规则的其它数据集保留原函数、常量和失败语义，不能整文件删除或转告警 |
| moneyflow_continuation/state.py:NativeBackend.audit | THS分别验证本轮源文件/receipt和最终文件/物化/发布checkpoint；删除THS旧guard与来源等于最终文件的要求 | 保留其它六类各自既有规则、文件/日期/主键、来源稳定和正式文件证明；不清理或改写旧事件 |
| defs/catalog/lake_assets.py中raw_tushare_moneyflow_ths条目 | 说明同接口两轮、任务内目标日覆盖、旧行/旧非NULL保留及最终metadata；保持13列、路径、来源、检查和写入政策 | 只改该Raw条目相关说明，保留文件已有其它改动；Silver条目留阶段4核对。不改注册表结构或枚举，不把该模块变成运行时事实查询 |
| defs/io/moneyflow_daily_raw_writer.py、moneyflow_update_publication.py、checks/moneyflow_daily.py、checks/moneyflow_ths.py | 复用原来源候选、纯文件检查、发布和Raw正式check | 本步不为统一风格重构健康共用代码；如真实实现必须改变本表之外的语义，先停下同步方案并复核影响 |

#### 82.21.2 为什么本轮来源2行而最终文件可以有3行

以下A、B、C只是独立人工股票代号，均代表同一目标交易日的合法沪深A股，不是真实源抽样。假定当天应交易集合为{A,B,C}，其它11个可空业务字段均合法且有值；净流入示意值单位为万元。

| 股票 | 旧Raw净流入 | 本轮源端两轮均返回 | 最终Raw |
| --- | --- | --- | --- |
| A | 100 | 未返回A整条记录 | 保留旧A及100 |
| B | 200 | B为250 | 采用本轮B及250 |
| C | 旧Raw无C | C为300 | 新增C及300 |

源端实际返回B、C共2行，源端缺A一只，先通过缺失小于25检查；两轮自身必须稳定。最终Raw有A、B、C共3行，缺整条记录名单为[]，本例NULL名单也为[]。receipt.row_count=2、receipt.scope_row_counts={all:2}及raw_sha256/verification_sha256描述本轮来源；物化dagster/row_count=3、goldenshare/file_sha256及发布checkpoint描述最终文件。结果中的既有scope_row_counts若继续输出也应对应最终3行，不能从来源receipt原样当作最终统计；receipt本身不因此改写。

历史验收应证明来源的2行真实、两轮一致，以及最终3行的文件/物化/发布记录一致。不得伪造“源端返回3行”，也不得因2不等于3拒绝合法补数。另一反例必须证明：即使旧Raw可补足全部代码，本轮源端缺25只仍在合并前失败；本例不能作为放宽源覆盖门槛的理由。NULL保留也按同一原则：本轮NULL被旧非NULL补足后，不再列入最终NULL名单。

#### 82.21.3 按顺序实现原Raw任务

1. 开工先复核当前dev-interface、阶段2摘要、目标文件和既有脏文件；确认正式DG服务、守护进程及取数worker停止。记录本步范围及基线。本节不授权编码或正式写入；必要正式只读仍遵守根AGENTS既有授权、有界读取及全局读取审批，不能由开发授权扩大范围。
2. 沿原writer互斥和单日目录，记录原Raw更新函数started和300秒deadline。用load_moneyflow_ths_universe获取所选日期expected/full_day_suspended，生命周期或最终停牌未就绪、文件不合法或集合为空即失败，不缩小集合。日期使用原partition_key，不要求运营重复填日期；不将20点或sensor的30秒源窗口套到手动Raw。
3. 无本运行receipt时沿原完整13字段两轮采集；已有合法同运行receipt时沿原恢复路径校验其来源。两轮raw.parquet、verification.parquet和receipt保持本轮来源含义，先执行原schema/日期/唯一键/精度/稳定性和源摘要、行数核验。
4. 在本轮源候选上一次SQL核对expected减实际代码的缺失数，并核对无法解释的额外代码；合法全日停牌额外行保留。缺25只或以上抛出现有MoneyflowContractError且retryable=true，不合并、不提升、不物化；后续只沿原未成功Raw自动范围和次数处理。非法身份、分页或字段错误继续原确定性失败规则，不把它们当源暂缺。
5. 首次发布时按trade_date、ts_code合并本轮源与旧正式Raw，11个业务字段采用COALESCE(新值,旧值)，明确ORDER BY原主键。无旧Raw时也生成相同路径的raw-merged.parquet，只复制本轮关系的值；这样原两轮源文件均保留，同一运行的发布候选路径固定。若同运行已有完整合并候选但尚无发布checkpoint，先用一次SQL核对其与本轮来源及当前旧目标合并关系相等，合法则复用而不重写；不可读、内容不符或不完整则停止并保留现场，由新run按原整日任务处理，不静默删候选重做。最终仍受原20000行/schema/分区/唯一键和已有文件预算约束，不提高上限，不复制旧Raw作为备份。
6. 在最终候选上一次SQL取得最终row_count和两个去重排序数组；missing取expected减最终键，null取name及10个数值字段任一NULL。合法0、负数和源端修订值按原合同处理。预期集合未知或查询失败必须失败，不能输出[]。同运行发布checkpoint已存在时先按既有文件/摘要确认状态：候选尚未移动则用原候选继续，已移动则从checkpoint确认的正式文件计算名单；不重新以已提升目标充当“旧Raw”再生成候选。始终验证来源文件，不用最终合并文件顶替来源。
7. 沿原publish_moneyflow_update_file的intent、reuse/replace、os.replace、正式读回和complete恢复。目标内容等价时保留原正式文件，名单对应同一业务内容；不为产生新版本重复写文件。新增SQL前后及发布/返回前检查原取消、内存和同一deadline，慢SQL须能按该截止点interrupt，Timer在finally取消并join；超时仍为原request_budget_exceeded，不扩大期限或引入第二套取消框架。
8. 返回结果将receipt源事实与最终统计明确分开，row_count覆盖为最终值、file_sha256取实际published_sha256，两个数组在Raw资产_result包装JSON。仍执行原Raw文件blocking check，任务整体成功后才允许已有分页清理。此阶段不改变Silver sensor；新成功事件接续和删除Silver重复上游检查在阶段4实现。

#### 82.21.4 现有证明、失败与中断后继续

| 对象或位置 | 本阶段正确含义与核验 |
| --- | --- |
| raw.parquet、verification.parquet及receipt | 本次源候选、二次验证及实际来源数量/摘要；新合并流程保留这两份Parquet。完整分页和源稳定性继续有效，不能删除所有相等校验 |
| raw-merged.parquet、promotion-raw.json、正式Raw及物化 | 最终候选、原发布状态、实际保存文件及其行数/摘要/两个名单；候选移动后依原checkpoint核验正式文件，复用时按实际旧文件摘要绑定 |
| 现有历史验收 | 新THS验收分别核对源两文件、receipt和最终正式文件/物化/checkpoint，不读Silver来生成名单；来源摘要不再必须等于最终摘要。沿现有文件与摘要确认原发布状态：来源候选若已由原发布记录移动到正式路径，只有该发布记录确认其原候选身份且正式文件与receipt源摘要一致时，才能用该文件核验本轮来源；不能因源文件缺失任取合并目标替代。不增加版本开关或迁移旧收据 |
| 来源或合并/名单/发布前失败 | 旧正式Raw及旧物化名单不变，失败目录保留；本轮不能产生成功交付。缺25按上条retryable处理，其余沿既有错误类别 |
| 同运行在intent或replace后中断 | 保留候选、源文件和checkpoint；以同operation_id核验后继续原发布，已验证来源不重复请求，已提升的同版本文件不重写，名单重新从已确认候选或正式文件计算。这是原helper的同运行恢复，不是新运营入口 |
| 文件已提升但metadata失败/正式check失败 | 保留已提交文件及checkpoint，不回滚或伪报成功；管理员选择同日原Raw job，新run用自己的staging重新整日两轮下载，与现有Raw合并并重新生成名单。不得以新run无请求继承旧staging |
| 旧事件无两个字段 | 保持未记录的历史含义，不填[]、不扫历史补写字段；本阶段的新成功Raw物化必须有两个JSON数组 |

文件与观测写入的边界保持原规则：只有已成功写入并发布的文件才能产生对应结果；事件保存失败不删除已提交文件。两个名单都在原物化记录中，页面打开不扫描文件。成功分页清理只删除两个固定round目录中的page JSON，保留新增合并候选及所有Parquet；已有清理实现不扩大删除范围。失败或中断现场不在本步清理。

#### 82.21.5 旧20%完整删除与测试迁移

仅THS从moneyflow_row_count_baseline的消费者集合、update_daily_moneyflow_raw的baseline/decision调用和row_count_guard生成退出。NativeBackend.audit不再为THS读取该旧guard、查询旧基准，或要求源行数/摘要/verification等于最终Raw。其它消费者仍保留原规则；历史来源两轮相等、收据与来源相等、正式文件与发布/物化相等和Raw/Silver标准化一致性继续各自核对。

tests/test_moneyflow_row_count.py:test_all_six_jobs_stable_drop_retains_candidates_without_success当前把moneyflow_ths放在旧失败参数中，必须移出THS并同步方法名称，使剩余5个原消费者继续验证旧规则；不是删掉整个测试或改成所有数据集成功。另加THS正常反例：没有前5日/09-30基准、旧基准损坏或本轮来源行数比旧基准减少超过20%，只要本轮目标集合覆盖与原质量检查通过，就应成功，且不调用旧数量helper、不生成row_count_guard。正常减少的样例按目标日期构造独立应交易集合，不把旧参考日期股票数当作当天集合。

Raw资产测试原先只种旧数量基准，阶段3改用真实合同的目标日生命周期10列及最终停牌4列和准确原生物化/check；已有独立样例和字段依据见阶段2，不用被测集合函数生成expected。Shared env只在明确测试选择/调度的用例隔离新覆盖判断，新的Raw完整链路不得用“总是通过”的覆盖替身代替上游/文件/HTTP边界。

#### 82.21.6 请求、SQL、文件与恢复预算

以下是当前代码和计划动作逐项推导，属于开发验收对照，不是已有实测或新配置。只处理一个日期；行数上限、请求/时间/内存限制均来自现行moneyflow合同，不增加系数或余量。

| 范围 | 依据、数量与拒绝方式 |
| --- | --- |
| 源请求与JSON | 单轮N>0且N≤20000，2000行分页，成功请求floor(N/2000)+1，非空页ceil(N/2000)。两轮成功请求最多22，非空页JSON最多20个；空终止页不写JSON。临时失败仍共用原64次请求、30秒单请求与300秒Raw更新函数，不叠加两字段预检或隐藏HTTP重试 |
| 目标日上游 | 每次Raw进入最多调用一次现有集合helper；沿现有2次limit=1物化和6次limit=5000检查查询，最大请求记录数2+6×5000=30002，集合SQL1次。既有取消/运行状态查询另计并在链路实测记录，不把8次误称整个任务的全部Dagster读取 |
| 文件关系 | 只涉及6个Parquet路径：生命周期、目标日最终停牌、本轮raw、verification、raw-merged及目标Raw；同一路径提升前后内容可变化。来源与最终每份≤20000行；不读历史基准、其它日期、Silver或Prod。不把同一文件多次SQL引用算成不同文件，也不把SQL次数当磁盘I/O量 |
| 新处理SQL | 除现有来源校验外，集合1次、实际源覆盖1次、COPY合并1次、最终计数及两个数组合并查询1次，共4次。源覆盖查raw，COPY查raw及存在的旧目标，名单查询只查最终候选或经checkpoint确认的目标；没有为名单再写一份表或清单 |
| 来源与发布检查 | audit_daily_moneyflow_file每次3条SQL：DESCRIBE、行数/日期/主键聚合、scope计数；audit_daily_moneyflow_equality每次2个DESCRIBE及1次双向差集，共3条。原更新函数的两份源检查/独立scope/两轮相等为3+3+1+3=10条；保留这10条，删除的是旧历史数量查询 |
| 发布器原开销 | 无旧目标首次replace为9条SQL；有旧目标且内容相同reuse为10条；有旧目标且内容不同replace为13条。由原发布器候选检查3、存在时旧目标检查3及比较1、实际replace前候选检查3、最后目标检查3分别相加。沿用原重复安全核验，不在本步顺手重构 |
| 正常完整Raw SQL | 设P为两轮非空页总数，P≤20。当前每个非空页成功路径11条SQL，两轮complete_round合计12条；完整采集为11P+12。加来源复核10、新处理4、发布器9/10/13及原Raw正式check3，分别为11P+38/39/42；P=20时为258/259/262条。统计包括CREATE/DROP/COPY/DESCRIBE等业务execute，不含连接设置及配置核验；连接设置、实际文件扫描和耗时在验收单列，不把该推导变成额外SQL配置上限。实现若改变计划步骤，须先重算和同步本节，不能为凑数删检查 |
| 历史Raw验收 | 最终文件检查3、源第一轮检查3、verification检查3、来源scope1及来源两轮相等3，共13条业务SQL；文件摘要及原生事件读取另计。仅选定目标日/运行，沿既有continuation单动作读取、空间及时间限制，不扩为全历史核验；只修改THS分支 |
| 同运行继续的SQL | 已有合法receipt而无发布checkpoint时不再执行来源采集的11P+12；完成合并或核对已有合并关系各1次，故连原正式check分别为26/27/30条（无旧目标/同内容/不同内容）。已有intent且尚待replace时，集合1+来源复核10+源覆盖1+名单1+发布6+正式check3=22；已移动或complete时发布只需3条，合计19。若前一步失败即停止，未完成的请求/SQL不记作成功；这些数字同样不包含配置、文件hash和原生事件读取 |
| 内存、控制文件与事件 | 原512MB SQL、1线程、no-spill、768MiB进程限制保留。正式/来源文件沿既有THS 4MiB readiness及验收文件预算，不放宽它来接受更大的合并结果。receipt/checkpoint仍≤64KiB，不塞名单；两个数组分别最多24和20000个代码。既有容量样本事件261385字节/峰值245972992字节来自第82.14.1节，只证明该人工样本，不是任意名称/金额的文件大小保证，也不将worker的32MiB结果限制误作metadata上限 |
| 时间与中断后继续 | 300秒的现有执行范围是Raw更新函数：上游读取、下载、60秒等待、来源校验、合并、名单、发布/读回均使用同一deadline；新增SQL不重置计时。资产metadata包装/事件保存和原正式check在函数之外，分别测量并计入完整任务验收，不虚称已有300秒覆盖Dagster排队或整个终态墙钟。超出函数预算不再提升；已提升后失败保留真实文件。一个新run人工恢复仍最多64次请求/300秒函数预算；同operation_id恢复不重下已验证来源，但核验/名单/发布继续受本次入口预算，不能把多次入口累计说成一次300秒内完成 |

上述SQL推导按现行insert_daily_moneyflow_page的成功分支11次execute（错误诊断的限量样本查询另计）、complete_round、正式check和publish函数逐行核对。没有本步的新实测结果，禁止把旧0.014260秒容量合并或1.587847秒预检当作完整Raw耗时。正式文件预算以run_contracts/moneyflow.py和现有readiness/验收为依据；超过既有可验收大小须在发布前拒绝，不能先发布成功再让下游因文件预算阻断。

最后验收复用本次独立小样本和既有来源合同，不新增真实源读取。容量组使用既有20000行上限的人工数据，并明确最终并集也≤20000；另造新旧各自合法但合并后超过20000的反例，验证原最终合同仍拒绝。单次完整本地HTTP链保留真实至少60秒两轮间隔，Raw函数仍300秒拒绝；其它组合用明确的假时钟验证规则，不能将假时钟耗时当真实性能。中断或失败只回收本测试自有资源，重跑受影响用例，最后计入核验/临时目录清理成本；没有依据的整体测试工时不预填数字。

#### 82.21.7 文件、测试及独立验收对应

| 文件/验收入口 | 正向与反向要求 |
| --- | --- |
| 计划新增tests/test_moneyflow_ths_raw_merge.py | 按真实13字段及独立字面expected验证新非NULL修订、旧NULL补齐、新NULL保留、漏行保留、新行、无旧文件、同名异码、跨日期拒绝；name和10数值逐项NULL、0及负值；最终20000行允许、并集超限拒绝，不由实现函数反算expected |
| tests/test_moneyflow_ths_source_readiness.py及新Raw覆盖用例 | 源缺0/24允许、25阻断且retryable=true；旧Raw能补足也不能绕过；额外合法全日停牌不能抵缺失；缺上游/错日/坏schema/空集合不发布。阶段2预检测试保持，不在Raw重新调用两字段预检 |
| tests/test_moneyflow_ths_definitions.py | 真实临时Raw job及原check，验证两个JSON数组、最终行数/实际文件摘要、源receipt独立、列表去重排序、同内容reuse仍记录名单、历史日期手动运行；从未有Silver也能保存Raw名单。迁移原env上游，保留无关字段和身份测试 |
| test_moneyflow_ths_definitions.py已有退出/取消/幂等测试 | intent前取消保持旧文件；合并候选已完整落盘但未写intent时核对后复用，不完整或被改坏则停止；同operation_id在intent/replace后继续且不重复请求、源文件不丢；新run恢复必须重新两轮并正确合并；metadata包装失败或check失败保留已提升文件。观察失败不伪报成功，不提前增加阶段4事件触发测试 |
| tests/test_moneyflow_row_count.py | 第82.21.5节指定THS退出旧失败参数，其它5个原消费者保持旧20%边界及错误基准拒绝；新增THS没有基准/基准坏/正常行数下降仍通过的反例，证明旧helper没有被调用 |
| tests/test_moneyflow_continuation_state.py、test_moneyflow_continuation_integration.py | 正常源2/最终3且无row_count_guard通过；来源两轮不同、源receipt错误、verification摘要错误、最终物化行数错误或发布摘要错误仍拒绝；其它六类事实与动作序列保持。原冻结历史bootstrap只验证其原冻结来源，不为本次合并去掉真实合同检查 |
| tests/test_moneyflow_ths_http_worker.py及现有fixtures | 复用阶段1真实边界和独立13字段顺序；最小新增本地HTTP→真实worker→原Raw job→最终文件/metadata/check链使用人工A/B/C型输入和假token。显式说明旧A来自旧Raw，本轮HTTP只返回B/C；不把回放或人工样本说成真实源新请求 |
| test_moneyflow_ths_definitions.py中的catalog核对及相关catalog治理 | 同花顺个股Raw目录条目与真实新行为对齐，字段/路径/检查/注册身份保持；其它条目和既有脏文件内容不变 |
| 七类sensor及受影响其它Raw definitions测试 | 已成功Raw不重采、六次尝试及20点/22点原边界；只测试选择器时可明确隔离覆盖，真实Raw链不得靠该替身通过。按实际共同调用方选择回归，不把阶段2的476项旧结果算成本步新通过 |
| tests/test_run_contract_static_gates.py | 仍用原受保护runner运行113项/15批，不改清单、断言、启动器或skip/xfail；本步不新增Dagster定义，不能再漏治理检查。现有metadata/字段和JSON能力回归按影响面覆盖 |

完整链路至少同时证明：receipt源两轮2行、最终3行、来源与最终摘要各自对应文件、两个名单JSON及原Raw check绑定此次物化。无NULL和仍有NULL、缺行被旧Raw补足和真正仍缺行分别有独立字面名单；旧事件没有字段不能等同[]。慢SQL真实interrupt及Timer回收、预算内正常变化不误拦、取消/恢复和超限不提升均有测试。原Silver人工标准化烟雾只验证实际合并Raw能按原字段/NULL规则加工，不修改其启动检查或自动sensor。

开工补充（2026-11-14）：管理员已在8194bdfb2文档提交后授权实施第三阶段。仅在本步专用SQL模块增加基于原候选连接的deadline interrupt上下文，保证300秒时限及Timer清理，不改通用连接或第二阶段sensor。测试共享上游输入放tests/moneyflow_ths_upstream_support.py，schema和原生check绑定沿阶段2真实合同；普通集成样例采用独立声明的沪深代码集合。原三市场字段回归中的合法北交所记录改由旧Raw保留、本轮来源为沪深，继续验证字段合同不被改变；原5215条归档回归声明为人工构造的归档代码生命周期，用于13字段与文件传递回归，不宣称该归档提供了真实生命周期。新完整覆盖链另用独立字面应交易集合和真正上游文件，不从资金流返回反推生产应有集合。专用函数、测试辅助及相关夹具属于本步实施清单，尚未形成运行验收结果。

#### 82.21.8 开发顺序与本轮文档收口

随后获准开发时依次执行：冻结本阶段硬口径和代码/测试基线 → 新增独立源覆盖/合并/名单金样本 → 实现THS Raw分支和现有发布恢复衔接 → 接入JSON metadata → 迁移THS旧20%消费者/测试并同步Raw目录说明 → 运行定向、共享及原受保护治理 → 独立核对代码/文件/事件与本节逐条约束 → 回填实际请求、SQL、文件/事件大小、耗时、失败及恢复结果并清理自有临时目录。先完成本节的文件和影响面审计，再改代码；中途发现规则与真实接口或代码矛盾则停止说明，不叠加临时兜底。

本轮仅完成文档准备：当前代码状态已纠正，第三阶段目标、禁止项、实现位置、配置/读写边界、正常和异常恢复、逐步成本与测试均有落点；新增独立样例已解释来源2行/最终3行。准备依据复用阶段1/2真实合同及第82.14节样本，不以文档更新宣称第三阶段功能、实际SQL次数、性能或正式数据已验收。后续仍须获得第三阶段开发授权，阶段4～6及正式部署不随本节自动推进。


本轮文档复核结果：168个相关源码/测试及现有目录/metadata合同文件的前后SHA256一致；两份原文档除明确当前状态及新增本阶段准备外的既有正文和脏文件内容保留。338处本地链接目标及两处本阶段显式锚点通过核对，仓库文档完整性和两文件差异检查通过。另以当前源码AST排除5处错误诊断查询，确认单个成功非空页为16-5=11次execute，正常完整SQL模型及恢复分支已按上表复算；这是代码/文档核验，不是新Raw实现或SQL实测。本轮真实源请求、正式数据/事件/任务/分区写入和DG启停均为0；没有运行第三阶段业务测试，没有提交或推送。工程外临时基线和复核产物在本段保存有效结论后清理。


第三阶段回归补记（开发中，2026-11-14）：完整回归发现dependency_files对所有相对导入一律拒绝，而现有tushare_download/__init__.py及包内模块使用合法相对导入，导致历史验收的来源清单本身停止。此前HTTP接入后漏核验这一消费者。先补入本节实施范围，再仅在原源码依赖遍历中按当前包名解析相对模块、沿原orchestrator目录和文件数上限继续核对；不修改下载包、不放宽业务证明、不扩大到第三方/Prod，越过包根的错误相对导入仍拒绝。原continuation integration测试增加真实包依赖及错误包根反例。其它两处失败属于本轮测试衔接：默认样例引入000002.SZ后旧不稳定反例与它重号，应改成独立000003.SZ保持跨轮新增行的原意；十日期未来样例需显式生成覆盖这些日期的生命周期物化时刻和停牌事件，不能用10月9日的快照证明之后日期。上述修正不修改生产日期、覆盖、稳定性或重试规则。首次本地HTTP响应丢失用例因测试未用允许本机端口的执行环境失败，后续只定向使用合适权限复验，不据此修改实现。


共享CLI回归另发现一处既有夹具假设：test_plan_output_new_file_only_and_digest将pytest的tmp_path当作非法输出目录，但本轮按仓库规则将basetemp明确放在/private/tmp，该路径正是原new_plan_output允许的目录。生产函数先核对output_location再写文件，行为正确；只将反例改成明确在允许目录外、父目录不存在的绝对路径，保持原拒绝断言，不改变CLI、写入白名单或预算。本项加入tests/test_moneyflow_continuation_cli.py测试迁移范围，定向复验，不将原路径误称生产故障。


<a id="moneyflow-ths-stage-3-complete"></a>

### 82.22 第三阶段交付、预算实测与独立审计（2026-11-14，隔离验收完成）

管理员已授权先提交准备文档，再实施第三阶段并独立审计；准备文档已提交8194bdfb2。开工维持dev-interface并只读核对无正式DG/守护进程/资金流worker，基线包括168份相关代码/测试及目录合同文件和两份原文档。阶段3开发不包含正式写入、启停或发布授权；当前开发改动尚未提交，工作区其它线程差异保留。

#### 82.22.1 按方案落地与边界核对

| 硬口径 | 本次实际落点和结果 |
| --- | --- |
| 不新增取数入口及字段合同 | 原完整13字段、HTTP worker、两轮和来源校验不变；Raw只复用load_moneyflow_ths_universe一次，传当前Raw deadline，不调用两字段预检。字段/schema、job、partition、paths和第二阶段生产sensor未改 |
| 源覆盖先于旧Raw合并 | update_daily_moneyflow_raw仅THS分支调用专用覆盖SQL，再merge；0/24放行，25阻断且retryable=true，旧Raw可以补足也不绕过。合法停牌额外行不抵消缺失，其它额外拒绝 |
| 11字段按新非NULL优先 | 新moneyflow_ths_raw_merge.py使用源/旧Raw FULL OUTER JOIN、COALESCE和显式主键排序；没有旧文件也保留两份源候选并生成固定merged候选；0、负数、名称、修订值、NULL和漏返旧行均有独立字面测试 |
| 两份名单只对应最终Raw | 同模块一次SQL求最终计数、missing和null；Raw资产_result仅把两个数组包装JSON，通用metadata builder未改。name和10数值任一NULL即列入，排序去重、无欠缺写[]；原receipt保留源计数/摘要，返回物化行数及scope改为最终统计 |
| 原安全发布和继续 | 发布器本体未改；原intent/reuse/replace、逐文件os.replace、目标读回继续。已有无intent的完整merged候选核对后复用；intent/replace后同operation_id不重采；新run按原整日两轮。Raw专用连接按同一deadline interrupt并cancel/join Timer，发布器THS取消回调同时检查预算，超时不能在intent后继续提升 |
| 旧20%完整退出THS | THS从旧baseline消费者集合移除；更新函数只在其它分支读/写旧guard。NativeBackend.audit仅THS改为分别验证两份来源及最终文件，源2/最终3合法，无guard也通过；错误源行数/摘要、verification或发布证明仍拒绝。保留其他消费者所需规则，不重写旧收据/事件 |
| 目录及共享边界 | 只更改raw_tushare_moneyflow_ths目录条目相关notes，目录文件原有其它差异保留。独立AST对照确认update_daily_moneyflow_silver、Silver资产函数、旧quantity decision未变，Raw公开签名及原非THS baseline try/except未变；26份关键sensor/job/check/下载组件文件摘要与开工基线相同 |
| 未进入阶段4 | Silver原启动就绪检查、expected_raw_hash和22点普通sensor均保持；只以既有人工Silver标准化烟雾证明最终Raw可加工，不宣称成功事件接续已实现 |

生产文件6份：defs/io/moneyflow_daily_update.py、新defs/io/moneyflow_ths_raw_merge.py、defs/assets/moneyflow_ths.py、defs/asset_guards/moneyflow_row_count.py、defs/catalog/lake_assets.py、moneyflow_continuation/state.py。测试/辅助7份：新tests/test_moneyflow_ths_raw_merge.py、新tests/moneyflow_ths_upstream_support.py，以及原THS definitions、THS sensors、row_count、continuation integration、continuation CLI测试。未新增asset、resource类、job、check或sensor定义，未新增环境/Settings/数据库配置或来源追踪字段。

#### 82.22.2 真实合同、样本和测试衔接

上游按阶段2已核实的完整10列生命周期/4列最终停牌schema生成临时文件，并创建准确绑定物化的当前检查。普通覆盖样本使用独立声明代码；归档5215行及十日期性能组的生命周期明确标为人工归档代码集合，不能据此宣称真实上市/停牌覆盖。原合法BJ字段回归保留，native输出三市场的场景由旧Raw保留合法BJ、本轮只返回沪深实现，不修改源字段合同或资金数值。

最小完整HTTP样本只访问127.0.0.1并使用假token，两个真实worker完整执行原13字段和原Raw job/正式文件check，原stability等待未伪造。最后一次源2/最终3的任务耗时61.482393秒，包含两轮至少60秒的实际间隔；2个请求/worker、64条业务execute、4个受限连接。P=2、有旧目标且内容变化，11P+42=64，与第82.21.6节逐项模型相符。连接设置在受限连接内部、未计入64；原生事件/取消查询不混作DuckDB SQL。实际页面、正式源网络及PostgreSQL写入延迟未验收，不用这个回放承诺生产耗时。

完整HTTP样本共做三次：首次全链通过；补充SQL/连接计数后再次通过；发布前预算回调收口后对最终生产代码再次通过。任务内部实测分别61.517522、61.357554、61.482393秒，pytest含启动分别63.516、63.082、63.128秒；共6次本地HTTP，不是三种真实源样本。共享第二阶段预检回归另用三页本机HTTP，HTTP回执丢失反例只发一次本机POST；本轮真实Tushare请求0。

20000行人工容量组：新旧各自合法但并集40000行的反例在发布前被原最终20000行合同拒绝；正常输出20000行、20000个去重排序NULL代码、missing=[]。最终Parquet101863字节，经真实_result组装的临时事件保存/读回完整名单，事件序列化262030字节。合并/名单、溢出反例及临时SQLite事件保存/读回合计0.343999秒，pytest3.113秒；前者不含在此前完成的两轮输入生成，使用假取数时钟，不作为完整Raw真实耗时。早一轮只验SQL的容量组为0.072851秒，不把后续事件读回额外成本隐藏在旧数中。保留原512MB/1线程/no-spill、768MiB、单请求30秒/64请求/Raw函数300秒和4MiB文件限制，没有抬高预算。

#### 82.22.3 回归结果与失败处理

| 验收组 | 最终覆盖和实际执行记录 |
| --- | --- |
| 新Raw合并与元数据 | 91个不同用例最终通过：首组80项16.896秒，后续新增7项4.664秒；包含新预算反例的23项定向复验15.007秒，完整HTTP和最后2项名单/reuse3.412秒；大名单事件增强后单项3.113秒。不将重复方法再加总 |
| THS旧definitions/sensor、旧数量、continuation state/integration | 首次169项165通过/4失败68.674秒；修正后6项定向14.446秒通过，其中包括新增相对包根反例。该组最终170个不同方法，无未解决失败 |
| 其它Raw定义和continuation计划/执行/提交/恢复/CLI | 308项首轮307通过/1失败142.479秒；不合法输出位置反例纠正后单项1.043秒通过。六类其它Raw主链和原行为保持 |
| 六类原sensor、七类登记及阶段2预检 | 282项通过150.519秒，含三页真实本地worker预检；原20点/22点、ready不重采、尝试及源错误边界保持 |
| 原受保护治理 | 同一个113方法suite均按原runner执行15批；首轮批次子进程累计20.044秒、最终生产源码收口后17.600秒，再次全过。仍只算113个不同方法，无清单或保护规则放宽 |

按XML用例身份及每个方法最后结果对账，普通pytest为91+170+308+282=851个，另原治理113个，共964项最终通过，无新增skip/xfail。首4项本机烟雾4.087秒、已有方法定向复验及三次HTTP均属于上述方法，不重复计数。表中为各pytest或runner内部时间，不能直接相加当开发工时或生产性能保证。

初期5个失败均已定位并保留说明：①迁移默认样例引入000002.SZ后，旧跨轮不稳定反例重号，实际变成不可重试的重复键；改成独立000003.SZ，原稳定性/重试断言保留；②十日期样例沿用较早生命周期时间和小集合，补齐明确人工未来as-of及归档代码上游文件后保持原批量查询/哈希预算；③此前HTTP接入漏核验dependency_files，其拒绝合法相对导入，按现有Python包根解析后真实下载包闭包151文件可核对，越过包根仍拒绝；④本机回执丢失用例首次执行权限不支持本机端口，定向用正确隔离权限复验，未改实现；⑤CLI旧反例误把位于/private/tmp的tmp_path视为非法目录，改为明确在允许范围外的无父目录路径，原output_location拒绝、生产入口与白名单未改。不吞异常、不删业务断言、不以跳过消除失败。

#### 82.22.4 独立审计与最终范围

独立脚本在工程外新进程执行，不导入本次测试模块、夹具或expected生成器。使用2026-10-15及不同SH/SZ代码、独立完整13列DECIMAL输入：旧A=8、B=11；源B=13但中单字段NULL、C=17。实际合并保留A、B中单旧11并更新其它合法字段、补C，最终缺D、NULL代码只含A。实测源覆盖24允许、25拒绝；真实临时原生物化/check与原发布器、JSON结果及NativeBackend.audit证明源2/最终3可验收，把来源收据改成3则必须拒绝。脚本另核对公共签名、原非THS逻辑、重要文件摘要、包依赖及全部XML最后结果，首次完整复核内部1.004035秒通过；无真实源或正式环境操作。

审计脚本首次在构造额外小样本时，COPY嵌套位置参数的绑定方式不适用于当前DuckDB，按现行写入器同样的命名参数改正后复核通过；生产实现及独立业务expected未改。这是审查脚本问题，不隐去，也不据此放宽任何业务检查。源码/用例/预算复核未发现本阶段剩余冲突。CodeGraph explore/impact覆盖Raw共享调用方、原发布器、行数helper、历史验收及依赖清单verification；源码同步和静态检查按本次范围完成，不涉及Prod、API、前端或主体子系统依赖矩阵变更。

本次13个Python文件按相对orchestrator路径排序，将“路径、制表符、文件SHA256、换行”连接后再取SHA256，结果为ee0badbeb0c841cb767ee539dd3d99e65ad9e79aec8d3acf7afc0cf38cb8dfbe。保留目录条目及两份文档内更早未提交内容；无关文件不纳入本次开发。任务临时目录一次收尾统计的逻辑文件合计777324898字节，含多轮临时SQLite、Parquet、基线及输出，不是实际磁盘分配或生产占用；两轮保护runner的30个自有临时目录另按准确报告清单清理。有效记录回填后不保留重复过程附件。

开发与隔离验收已完成，当前未提交开发改动、未推送。正式源请求、正式数据/事件/任务/分区写入、DG启停均为0。第三阶段通过不代替阶段4成功事件与去掉Silver启动重复检查，也不代替阶段5～6整链/正式单日验收。正式DG在随后发布前仍须按原流程确认维护及加载范围，本轮不操作。


最终收尾复核：13份本阶段Python文件仍与上述验收摘要一致，338处本地链接及两处完成锚点核对通过；修改文件默认Ruff、全src/tests致命规则、文档完整性、差异空白和CodeGraph同步状态通过。独立脚本在最终代码和全部最新XML上再次通过，851个非治理方法无未解决失败，原最终113项受保护治理通过；DG及取数worker只读检查仍无运行进程。未暂存或提交开发文件；临时审计、测试输出和本次30个保护runner目录均按自有清单清理，保留原方案/LLD、实现、测试和必要小夹具。

上述为第三阶段提交前的验收记录；随后代码、测试及本阶段文档片段已提交1d44ed56b。下面单独规定第四阶段，不把历史记录中的“尚未提交”或“主链待开发”当作当前状态。

<a id="moneyflow-ths-stage-4-preparation"></a>

### 82.23 第四阶段实施说明与开工审计（2026-11-14开工依据，执行结果见第82.24节）

#### 82.23.1 目标、已确认边界和明确不做事项

本阶段只完成同花顺个股资金流向Raw完整成功后接续Silver、Silver独立更新流程、删除其旧轮询和启动重复Raw就绪检查，以及必要的消费者和测试迁移。依据第82.6、82.13.5、82.16节及本轮讨论。阶段3提交1d44ed56b已在当前dev-interface历史中；当前HEAD还包含其它任务提交，不切分支、不回退、不把其它差异纳入本任务。

管理员已明确以下事项，不再列为待拍板、待恢复或额外开工阻断：

- 同花顺个股Silver单独组织更新流程；相同的日期转换、文件校验、候选安全发布继续复用。其它五类共用Silver更新流程的既有检查保留，不把expected_raw_hash改成可选，不加数据集开关或策略类。
- 同花顺Silver最近10日/22点轮询及其调用路径必须删除。Raw未完成日期的原补采窗口、20点登记和源预检不改，其它资金流向不随本次迁移。
- 任务使用现有单队列，文件没有其它途径修改。不设计人工交错补数、版本副本、等待新Raw或新并发锁，不增加相应极端情形测试。
- 不因可能发生的数据库断连、回调异常或其它通用基础设施故障，给Dagster新增补漏sensor、回查窗口、事件重放、待办表、备用cursor、重试队列或监控项目；不修改Dagster包或部署配置，不专门注入这些通用故障。此前把该通用机制列为本阶段必须补救的开发缺口，结论撤回。原生错误记录和已保存请求恢复继续由Dagster处理，不另封装一套。
- Silver运行失败、取消或正式检查失败仍只人工恢复。相同内容已有自动提交不再新建运行；新的Raw内容完整成功可首次提交。没有metadata驱动的自动补Raw，也不新增自动重试。
- 本节读取数量是具体实现范围，验收场景仍沿既有矩阵；没有已经发现的第四阶段性能故障，不另设性能优化项目、不编造耗时保证或抬高现有限制。

本轮授权仅补齐原方案/LLD并审计，不实施本节Python、测试或正式切换。随后获得第四阶段开发授权后，只进入代码和隔离验收；阶段5整链收尾及阶段6正式加载/游标初始化/指定单日运行仍分别按原流程推进。

#### 82.23.2 当前代码、完整影响面与实现位置

当前真实链路为：moneyflow_ths_sensor.py的普通Silver sensor → evaluate_stock_moneyflow_ths(silver=True) → 共用evaluate_moneyflow_update的22点/10日分支 → 原Silver job → silver_moneyflow_ths中的Raw物化/检查/摘要查询 → update_daily_moneyflow_silver(expected_raw_hash=...) → 原候选生成、发布及正式检查。此链路尚未切换，不把本节设计写成已实现。

CodeGraph explore/impact覆盖Silver资产、共享更新函数、readiness与选择器，符号同名及部分调用方结果不完整，已补用当前源码全引用核对：update_daily_moneyflow_silver的六个资产调用方为moneyflow_ths、moneyflow、moneyflow_dc、moneyflow_ind_ths、moneyflow_cnt_ths、moneyflow_ind_dc；moneyflow_mkt_dc使用另一原有更新函数。shared readiness还供Raw、其它资金流、行数基准及continuation使用，不能整份删除。没有Prod、API、前端消费者或主体分层变更。

下表路径均相对lake_console/orchestrator：

| 文件/已有能力 | 第四阶段精确改动或核对要求 |
| --- | --- |
| defs/sensors/moneyflow_ths_sensor.py | 同名silver_moneyflow_ths_update_job_sensor改为@dg.run_status_sensor，SUCCESS、monitored_jobs仅原Raw job、request_job为原Silver job；保留STOPPED、600秒最小间隔及原分类tags。回调通过既有LakeRootResource注入取得路径，不需要duckdb/tushare；登记器与Raw sensor保持。evaluate_stock_moneyflow_ths只服务Raw，移除其silver选项和全部THS Silver调用 |
| defs/sensors/moneyflow_update_selection.py | 保留其它数据集仍使用的共用Silver分支、Raw未成功补采和原签名；THS Silver生产调用清零，不新增THS专用轮询、绕过分支或无用兼容参数。若本文件没有剩余THS Silver专用代码，不为制造差异修改健康代码 |
| defs/assets/moneyflow_ths.py | silver_moneyflow_ths删除asset_readiness_status、最新Raw物化二次查询、expected_hash及传参；改调下面的独立Silver更新函数。只读消费同日Raw，原资产key、deps、字段、partition、metadata builder和取消入口保留。Raw资产和两个名单不改 |
| 新defs/io/moneyflow_ths_silver_update.py | update_moneyflow_ths_silver只组织本数据集的实际Raw读取、一次实际摘要记录、候选与安全发布；无instance、expected_raw_hash或额外业务输入。按第82.23.4节实现，不复制六套整个更新函数 |
| 新defs/io/moneyflow_daily_silver_update_candidate.py | build_daily_moneyflow_silver_update_candidate从原共用函数抽取同日Raw文件校验、原日期转换COPY及候选对账，供THS独立流程和原五类流程调用。不查询事件/历史，不判断任务是否可触发，不发布正式文件 |
| defs/io/moneyflow_daily_update.py | 只把原Silver函数中上述相同候选操作委托给新writer；其它五类expected_raw_hash参数、前后核对、调用契约、SQL语义和发布行为保持。Raw函数不改，不给整段Silver函数加THS条件开关 |
| 既有checks/moneyflow_daily.py、io/moneyflow_update_publication.py、moneyflow_candidates.py | 直接复用原schema/日期/唯一键/逐字段对账、受限连接、摘要、writer互斥、intent/reuse/replace/checkpoint。不得新增或弱化校验，不为本次搬移其它健康helper |
| defs/catalog/lake_assets.py、THS资产/job/sensor说明 | 只校准silver_moneyflow_ths相关说明为成功事件接续、任务直接加工实际Raw；保留字段/path/check/分区合同和其它已有差异。原jobs/moneyflow_ths.py、paths.py、partitions.py、检查定义不需新入口或改名 |
| moneyflow_continuation/state.py及bootstrap/事件消费者 | 审计仍沿原Silver job和raw_sha256/file_sha256事实工作，实际调用若无旧函数参数不修改；dependency_files沿现有相对导入解析自然包含新writer，原范围/数量合同不放宽。不得因本次拆分恢复旧20%或来源等于最终文件的错误等式；不改写既有收据/事件 |
| 测试 | 迁移test_moneyflow_ths_sensors.py、test_moneyflow_ths_definitions.py对旧Silver轮询/共用函数及旧expected_raw_hash的直接调用；按下面矩阵增加THS成功事件及独立writer测试，复用上游support。原五类definitions、其余六类sensors、registration、continuation integration/state和受保护治理覆盖共享影响 |

2026-11-14开发中纠正文件落点：仓库已有io/moneyflow_daily_silver_writer.py及build_daily_moneyflow_silver_candidate(raw, trade_date, dataset)，供原六类来源候选验收测试使用，会核对receipt和verification.parquet，不能拿来替代日更从正式Raw生成Silver的操作，也不能覆盖其签名。原文件完整保留；本次抽取只落在上表独立的moneyflow_daily_silver_update_candidate.py。CodeGraph未列出这些测试调用，已按当前全部引用补齐六份test_moneyflow_moneyflow*.py消费者；必须原样运行它们，证明原入口仍可用，不迁移这些旧测试迎合本次误改。此修正不改变已确认业务范围、SQL、读取预算或原五类日更合同。

不新增asset、job、check、resource类、分区、配置项、表、来源追踪或运营输入。Sensor保持同一模块/函数身份，分类仍为quote_data/silver/asset_update；因此治理预期身份清单不新增另一项，但必须验证新定义类型及完整Definitions，避免再次漏验治理。

#### 82.23.3 每条成功事件的读取、分支和原生去重

日期直接取RunStatusSensorContext.partition_key（原生框架已由成功Raw运行的dagster/partition传入）；Raw运行ID取context.dagster_run.run_id。当前原Raw job只选一个分区的Raw资产及其一个检查，因此下述一次Raw物化查询不需要扩大为历史扫描。只监听该job的SUCCESS，不因单独物化事件、失败、取消或其它job触发。

| 步骤 | 实际接口及读取范围 | 单次业务回调上限/分支 |
| --- | --- | --- |
| 本次Raw日期 | 直接读上下文partition_key | 额外查询0次；不用当前日期/日历/最近10日替代人工选定历史日 |
| 本次最终Raw摘要 | event_log_storage.get_records_for_run(本次Raw运行ID, of_type=ASSET_MATERIALIZATION, limit=1, ascending=False)；读goldenshare/file_sha256 | 1次、最多1条；取这次运行的最终Raw摘要，不改成源候选摘要或该日期后来最新物化，不重新查Raw检查或读Raw文件 |
| 该日Silver已有物化 | fetch_materializations(AssetRecordsFilter(asset_key=silver_moneyflow_ths, asset_partitions=[目标日]), limit=1) | 1次、最多1条；读取goldenshare/raw_sha256、file_sha256及物化关联信息。不存在或其Raw摘要与本次不同，直接进入原key请求分支，不用旧内容失败挡新内容 |
| 同内容Silver原成功检查 | get_asset_check_execution_history(原THS Silver check key, limit=1, status={SUCCEEDED,FAILED}, partition_filter=PartitionKeyFilter(key=目标日)) | 仅已有Silver记录的Raw摘要等于本次时查询1次、最多1条。筛选已执行结果，未执行的PLANNED不能覆盖原通过事实；按原readiness语义核对passed/blocking及target_materialization_data的storage_id、run_id、timestamp均对应上述物化 |
| 已完成Silver文件 | silver_moneyflow_path(root, moneyflow_ths, 目标日)；沿原路径及摘要核验 | 仅同内容且检查通过时读取该文件摘要至多1次；沿现行MONEYFLOW_THS_READINESS_FILE_MAX_BYTES=4MiB及路径规则，不执行DuckDB、不读业务明细、不取其它日期 |

接口已核对当前安装Dagster 1.13.26源码：get_records_for_run支持运行/类型/limit；fetch_materializations支持单分区过滤；SqlEventLogStorage.get_asset_check_execution_history在SQL中应用asset/check、partition_filter、status和limit。项目test_moneyflow_continuation_four_days.py已有同接口单日期用法。不是先取整个检查历史再在Python里过滤；不把最新“通过”结果单独筛出来掩盖后来的失败。

同内容且原检查及文件均对应时返回“已完成”；相同内容已有物化但原检查失败、缺失/不对应或文件不符，沿既有原因交人工处理，不新建自动修复。物化缺少Raw摘要不是“已经完成”的证据，不默认伪造摘要。不存在Silver物化，或其Raw摘要与本次不同（包括旧记录未保存该摘要）时，才进入首次请求分支，继续使用第82.16节原key；已有同key自动运行无论成功、失败、取消、排队或运行中，由Dagster原生判重识别，不在回调额外查询运行历史。不同Raw内容可以首次接续；相同内容失败不能换key再投。两个Raw名单非空不增加Silver门禁。

由上表逐项相加，我们编写的单条回调最多3次记录存储接口调用、返回最多3条记录，最多核对1份同日Silver文件摘要；这不是数据库内部SQL总条数，也不是整个Dagster tick的全部查询。框架读取成功事件/运行记录、按原key查重及保存/提交请求沿原生流程，不额外包装、限制或新增配置。回调读取Raw物化时，事件自身包含的两个JSON名单仍可能随事件反序列化，但不扫描、复制名单或用它选补数对象；第82.22节名单事件容量证据继续有效，不虚称只传输了两个标量。

#### 82.23.4 独立Silver更新流程及相同候选操作的复用

独立update_moneyflow_ths_silver的输入仅lake_root、staging_root、operation_id、trade_date和原check_cancel，数据集固定moneyflow_ths。原资产直接传context.partition_key及本次Silver运行ID。没有instance、expected_raw_hash、源接口或第二个版本/日期参数；不从sensor run_key反解析执行参数。

build_daily_moneyflow_silver_update_candidate以已有connection、raw、candidate、trade_date、dataset、checkpoint为输入，返回原Raw行数。抽取边界为原update_daily_moneyflow_silver中的count=audit_file及“checkpoint不存在时，核对已有候选或执行原COPY，再做候选标准化对账”这一段。保留原调用次序和列式SQL，不顺手合并/删除原校验；该helper只读本日Raw及候选、最多生成一个本日候选，checkpoint只判断既有发布阶段，不查Dagster、不执行提升。原五类流程调用它后仍按原expected_raw_hash进行核对和发布；接口签名与资产调用方不变。

THS独立流程按顺序：原路径/根校验和候选定位 → 原moneyflow namespace writer互斥及取消检查 → 同日Raw文件校验与上述候选生成 → 取实际Raw文件摘要一次 → 原内存检查 → publish_moneyflow_update_file(raw_hash=实际摘要) → 原最终Raw/Silver逐字段对账 → 返回实际row_count、raw_sha256、最终file_sha256及promotion_mode。实际摘要同时进入原发布checkpoint和物化metadata；取消的是对照旧物化摘要的重复门禁，实际输入文件记录仍保留。文件不存在、schema/日期/主键不合法继续由原文件校验拒绝。

正式Raw只读，正式Silver仍为/Volumes/datasource/data_lake/silver下原分区文件；本次候选和promotion-silver.json仍在/Volumes/datasource/data_lake_staging/moneyflow/<Silver运行ID>/moneyflow_ths/<目标日>/。只有本日Silver可能经原逐文件os.replace提升，不创建Raw副本、不改变原Raw/Silver行数/字段/日期/NULL口径，不使用旧Lake根或Kopia。

发布前失败/取消保持旧Silver；发布后metadata或正式检查失败保留已提交文件和真实checkpoint，由管理员选择原Silver job同日分区恢复，不重采Raw、不回滚文件或生成新恢复入口。同operation_id继续复用原intent/已发布文件语义；新运行从该日实际Raw重新加工，不要求继承旧运行目录。只保留现有恢复行为，不增加交错版本场景或异常补漏机制。

#### 82.23.5 配置、读取与执行成本依据

| 项目 | 来源、数量及适用范围 |
| --- | --- |
| Sensor定义 | 沿原名称/代码位置/仓库身份、STOPPED、MONEYFLOW_SENSOR_INTERVAL=600秒及分类tags；600秒是最小评估间隔，不是执行预算或立即启动保证。原生run status cursor由Dagster保存，不再使用THS Silver自定义10日cursor |
| Sensor执行时限 | 沿Dagster实际RPC配置，安装版本default_sensor_grpc_timeout默认60秒的来源及已有部署只读证据见第82.14.1节；不把它复制成新业务常量，不调大部署超时，不为纯记录读取回调另加计时器或失败重试。开发时在隔离评估中记录实际耗时，正式部署配置按阶段6复核 |
| 回调读取 | 第82.23.3节推导：单事件、单日期，最多3次业务记录查询、3条返回记录、1份Silver文件摘要，业务DuckDB与源请求均0；4MiB文件限制沿既有moneyflow合同。SDK内部事件批量/查重不混算进3次，不新增查询计费器或运行开关 |
| Silver输入与输出 | 一个日期、固定13列；原MONEYFLOW_MAX_ROWS_PER_ROUND=20000行。只转日期，不join/合并股票，不扩大输入行数；读取一份Raw，最多生成一个Silver候选，核对同日旧Silver。候选大小随实际编码记录，不用行数凭空推导字节上界 |
| SQL/进程 | 原moneyflow_candidate_connection的512MB、1线程、禁止spill及原768MiB进程检查保留；原受限连接和正式check不新增配置。原300秒/64请求是Raw来源采集合同，不挪作Silver或Dagster整个任务的墙钟保证 |
| 发布与恢复 | 复用原intent/complete、reuse/replace和同文件系统逐文件提升。恢复只核对本日期Raw、候选/目标及小型checkpoint；不追全历史。新人工Silver运行仍只加工本日，不产生源请求 |
| 时间与空间证据 | 第82.16节已验证原key及原生提交去重；第82.22节已证明最终合并Raw可由原Silver加工，但均不冒充新回调实测。开发后在必要单日隔离链记录回调、候选/发布、正式检查、恢复及最终读回各自耗时、文件字节和临时占用；不增加无来源的秒数、余量或磁盘限额，不以未测新代码为由先扫正式数据 |

按当前checks/moneyflow_daily.py，单次audit_file为3条业务execute（schema、日期/键/数量、分类数量），一次audit_standardization为3+3+3=9条（Raw与Silver各3、逐字段相等3）。按原发布器保留的校验顺序，新候选且首次写入共3+1+9+3+3+3+9=31条；已有旧Silver且内容变化再加旧目标校验3和内容比较1，为35条；已有旧Silver且内容不变省去提升前候选复核3，为32条。完整候选已存在但尚无intent时，去掉COPY的1条、增加原有候选复核9条，分别31-1+9=39、35-1+9=43、32-1+9=40条。已有intent但尚未replace为3+3+3+9=18条；已经replace或complete为3+3+9=15条。以上均是THS独立更新函数的正常分支推导，不包括连接SET、事件存储、取消查询或正式asset check；原正式Silver标准化check另为9条业务execute。它们是开发对账模型，不是本轮实测、新硬限额或要求优化原校验次数；失败分支按停止位置记录实际执行数。

最后验收复用测试已经生成的单日文件、物化和检查，只读回同日结果并核对实际输入/输出摘要、13字段与NULL、原日期类型及两个Raw名单未变，不重新下载源或重算历史。测试中断根据已完成用例记录补未完成项，临时文件仅在/private/tmp本任务目录；有效结果写回原文后清理，不因补跑而重跑不受影响的全部回归。

#### 82.23.6 开发顺序、独立预期和验收矩阵

随后获得开发授权时依次执行：冻结当前相关代码/测试基线 → 新增能区分旧轮询与成功事件的测试 → 从原共用函数抽取相同候选操作并验证其它五类行为 → 实现THS独立Silver流程并清零该资产旧就绪查询/参数 → 原同名sensor接入单日读取与原key → 迁移THS旧测试、校准目录说明 → 运行受影响回归与原受保护治理 → 独立按本节对账并回填实测。每一步范围变化先改本节，不在开发后补口径。

| 验收位置/样例 | 正向及禁止项 |
| --- | --- |
| THS成功事件测试 | 用真实临时SQLite和原生sensor定义/evaluate_tick；先初始化原生cursor，再产生Raw成功事件，证明登记以外的历史日、20点/22点前事件均按Raw原日期请求，不查日历、不进入旧选择器、不请求源。Raw仅物化后失败、取消及其它job成功不触发 |
| 读取计数与已有事实 | 按本节3次/3条/1文件逐分支断言，种入其它日期记录证明存储过滤只读目标日；Raw摘要来自本次运行而非同日最新其它记录。Silver相同内容原成功结果跳过；PLANNED不覆盖已执行结果，检查必须绑定正确物化，真正失败不可被较早通过遮蔽；不用测试要求项目防御基础设施故障 |
| 原生去重 | 复用第82.16节真实临时instance及原生查询/复用方法：重复事件、同内容新Raw运行、旧普通sensor创建的同key成功/失败/取消/排队/运行中均不新建；NOT_STARTED复用同run_id；不同内容首次允许。保持sensor/仓库隔离，不新增项目运行历史扫描或改key |
| THS独立writer与原job | 按实际完整13列合同，独立字面样例含名称NULL、数值NULL、零/负值和源2行合并后3行；实际Raw直接加工且不读任何Raw事件/检查。日期转DATE，其余值/行保真；metadata的raw_sha256取实际文件。新的THS调用没有expected_raw_hash，原五类仍验证它；原共用入口拒绝非法dataset的反例保留，固定THS函数不新增任意dataset输入 |
| 已有文件安全与人工恢复 | 复用原取消、intent前/后、replace后及complete恢复用例，证明旧文件保持或新文件保留、同操作继续可读回且无源请求；同内容复用正式文件。Silver失败/取消/正式check失败后只人工原job恢复，不增加自动补数；不注入额外网络/数据库故障或测试交错更新 |
| 最小隔离链 | 使用原Raw job/现行生产者生成临时成功物化及真实文件检查（源用明确替身、原13字段和受限文件），经新原生sensor评估得到请求，再执行原Silver job并读回文件/metadata/check。假源/时钟及手动执行请求的替代边界写清，不冒充正式daemon投递；原生防重复/提交结果核对单独用上行SDK测试证明 |
| 共享回归及治理 | 原六类test_moneyflow_moneyflow*.py候选验收（原入口完整保留）、原五类Silver及全部六类其它资金流sensor/登记保留原行为；THS Raw源预检、合并名单不回归。continuation/state及integration核对实际输入/输出摘要；catalog/Definitions与同名新sensor类型通过。原test_run_contract_static_gates.py仍走stock_suspend_confirmed_test_runner.py，清单/保护规则不放宽；Ruff及文档/差异检查通过 |

fixture以原真实生产者和既有13列Raw/Silver schema、当前检查关联结构为依据；直接给出独立日期/字段/摘要预期，不调用被测函数生成expected。隔离测试不访问正式token、Dagster instance、PostgreSQL或Lake；不安装依赖。开发阶段无新增Tushare真实请求必要，既有来源合同和阶段1～3证据继续复用；阶段5获准的最小真实只读核验及阶段6单日正式验收另计，不强行作为本步编码前置条件。

#### 82.23.7 开工审计结论与正式边界

本轮仅文档补齐及静态核对；未实施上述新模块、未运行新Silver任务或原生成功事件sensor。已确认的三个问题分别收口为：Silver整段共用改为本数据集独立流程及底层操作复用；通用基础设施故障补漏明确不做，不再作为阻断；读取及测试已有业务规则细化为本节单日期实现和可复算数量，不再作为新的业务选择或专项性能工程。

本轮开工审计已通过：当前代码、原契约、全部相关调用方与SDK接口支持本节步骤；171份相关代码/测试摘要与本轮开工基线一致，第三阶段提交在当前历史中。源码AST与分支算式核对了3/9条基础校验和31/35/32、39/43/40、18/15条更新SQL模型，均区分正常生成与原恢复分支；没有把候选已存在时省去的COPY误计入恢复成本。两份文档344处本地Markdown链接目标（含文件名:行号语法）存在，新显式锚点唯一；仓库文档完整性三组及两文档差异空白检查通过。临时链接核对脚本首次把合法的:行号当成文件名而误报，这是核对脚本错误；修正路径解析后通过，未改链接迁就脚本。

本轮只读进程检查未见DG服务、守护进程、资金流取数worker；没有新业务测试、Dagster定义加载/评估、源请求、正式实例初始化或数据/事件写入。两文档的原有其它差异保留，本轮变化仅为当前状态提示及第82/86节获准内容，Python、测试、配置和暂存区未改。没有尚待管理员拍板的业务问题，也没有因已否决事项留下的待处理要求。结论为具备推进第四阶段代码开发和隔离验收的准备条件；不是第四阶段功能已验收、正式服务已加载或生产触发已授权。

正式切换沿第82.13.5节留在阶段6：同名sensor停旧、初始化原生cursor时暂停本数据集Raw、初始化不补历史，然后正常启用；其它共享工作区改动是否可一并加载另按发布审计核对。本轮不改运行开关、cursor、队列、分区、正式事件或文件，不启动/停止DG，不提交或推送。

<a id="moneyflow-ths-stage-4-complete"></a>

### 82.24 第四阶段执行、修正与独立审计结果（2026-11-14）

#### 82.24.1 范围与实际改动

管理员授权先提交准备文档，再严格实施第四阶段并独立审计。准备文档已按限定片段提交ba1a6a0e2，未推送；随后在同一dev-interface工作区实施本阶段。只读确认DG服务、守护进程和资金流worker停止，未自行启动服务、切分支或改正式开关。原工作区其它改动保留。

最终本阶段Python改动为7个生产文件和4个测试文件。生产文件为defs/assets/moneyflow_ths.py、defs/sensors/moneyflow_ths_sensor.py、defs/io/moneyflow_ths_silver_update.py、defs/io/moneyflow_daily_silver_update_candidate.py、defs/io/moneyflow_daily_update.py，以及仅校准同花顺个股Silver说明的defs/jobs/moneyflow_ths.py和defs/catalog/lake_assets.py。测试为原test_moneyflow_ths_definitions.py、test_moneyflow_ths_sensors.py，以及新增test_moneyflow_ths_silver_handoff.py、test_moneyflow_ths_silver_update.py。后两份分别27和14个用例。没有修改共享选择器、readiness、原发布器、合同、资源、路径、分区或Dagster包。

开工前171份相关代码/测试中，不属于最终改动范围的165份与基线摘要一致，包含原moneyflow_daily_silver_writer.py及其消费者；正式Raw更新函数、Raw资产函数和另外六类资产文件均保持。CodeGraph explore/callers/impact用于分析入口和共享影响；其测试调用结果不完整，已按当前源码全引用补齐原候选生成消费者。最终codegraph sync/status显示索引已同步；没有主体分层、API或前端合同变化，没有需要另行确认的消费者边界。

#### 82.24.2 硬口径与实现、验收对账

| 已确认要求 | 最终实现及证据 |
| --- | --- |
| Raw任务连同检查完整成功才接续 | 原同名Silver sensor改为原生run_status_sensor，仅监听原Raw job的SUCCESS，目标仍为原Silver job；临时原生evaluate_tick验证完整成功触发、仅物化后检查失败/取消不触发、其它job成功不触发 |
| 人工补历史Raw后接续，不等22点或扫描10日 | 日期来自成功Raw上下文，摘要来自该次Raw运行的最终物化；历史日、其它日期干扰和较新无关Raw事件样例均通过。THS Silver旧选择器调用及silver选项已移除，Raw原20点/未成功日期补采窗口保持 |
| 只读目标日的必要记录 | 分支计数证明首次/不同内容2次业务查询、同内容最多3次，分别最多2/3条记录；同内容成功时最多1次该日Silver文件摘要，其它日期及全历史不读。回调无业务SQL、来源请求、Raw检查查询或Raw文件读取；Dagster内部读取/查重单列，不纳入上述3次 |
| 同内容只自动提交一次，失败只人工 | 沿原silver_moneyflow_ths:日期:最终Raw摘要。真实临时instance与安装SDK原生fetch_existing_runs/_get_or_create_sensor_run验证旧sensor同key成功/失败/取消/排队/运行中不新建，NOT_STARTED复用原run_id；同内容的新Raw运行仍不重启失败Silver，不同内容可首次请求。不新增运行ID标识、项目历史运行扫描、自动重试或补漏机制 |
| 原成功事实不能被错误记录遮蔽 | 原检查按单日期及已执行状态过滤，PLANNED不遮蔽先前完成结果；最新失败不能被更早成功替代，检查必须绑定同次物化。缺检查、错关联或Silver文件不符交人工处理；缺少旧raw_sha256不能冒充已消费本次内容 |
| THS独立加工实际Raw，取消重复启动门禁 | 独立update_moneyflow_ths_silver无instance/expected_raw_hash输入，不读Raw事件或检查，只记录实际Raw摘要。没有Raw物化也能直接按原Silver job加工合法同日文件；实际Raw合法值改变可正常加工，不再被旧预期摘要误拦。日期、13字段、NULL、零/负值及最终逐字段对账保持 |
| 其它五类保留原检查，已有候选入口保持 | 共享日更Silver的签名、前后expected_raw_hash核验和发布流程保持；只抽取原count/COPY/候选检查，AST核对与原代码相同。原moneyflow_daily_silver_writer.py字节与基线一致，六类旧候选测试不改输入/断言，补跑527项通过；五类日更原job入口另在最终代码各复验一次 |
| 沿原文件安全、取消与恢复 | 九个生成/复用/候选/intent/已发布/完成分支的SQL数量与第82.23.5节一致；原取消、发布前后中断、同操作继续、同内容复用和正式检查失败后人工Silver恢复通过。保留原512MB/1线程/no-spill、768MiB检查、原路径、writer互斥和逐文件原子提升，无新增版本副本或并发机制 |
| 完整字段和两个Raw名单 | 实际原Raw job的假源两轮各2行，按阶段3合并最终Raw 3行，经原生成功sensor得到请求，再执行原Silver job，最终3行13字段/实际Raw摘要/正式检查正确，原Raw两个名单未被Silver改写；有允许的欠缺名单也不阻断接续 |

dependency_files沿既有相对导入自动包含两个新模块，当前共153份（基线151份加本次2份），不修改其范围或放宽上限。没有恢复THS旧20%判断、来源数量等于最终合并数量等错误要求。

#### 82.24.3 原预算、恢复与最后验收的实际成本

以下为临时小样本中独立更新函数的实测，不是生产墙钟保证；不包含来源下载、队列、Dagster事件保存和正式asset check。原正式Silver检查仍另执行9条业务SQL，不把Raw的300秒/64请求合同套成Silver限制。正常与恢复的实际SQL数均与事先逐项推导一致，没有为通过测试删原检查。

| 分支 | 业务SQL条数 | 最终复验样本秒数 |
| --- | --- | --- |
| 新候选、首次写入 | 31 | 0.022345 |
| 新候选、旧目标变化 | 35 | 0.024485 |
| 新候选、旧目标相同 | 32 | 0.024307 |
| 已有候选、首次写入 | 39 | 0.024910 |
| 已有候选、旧目标变化 | 43 | 0.027908 |
| 已有候选、旧目标相同 | 40 | 0.026713 |
| intent后、尚未replace继续 | 18 | 0.016269 |
| 已replace、complete尚未落盘继续 | 15 | 0.014770 |
| complete后继续 | 15 | 0.013943 |

上述3行小样本Raw为2146～2147字节，Silver为2127～2128字节；变化由样例编码产生，不宣称任意字段长度均有此大小。原20000行容量合同样本，最终Raw101863字节、Silver101838字节，独立更新函数0.053337秒，20000行及NULL保真；该计时从输入准备后开始，不是完整job或网络耗时，也不是内存上界。

临时原生sensor评估的源2行/最终3行样本，最后一次0.009572秒，评估期间源请求0；计时包括SDK上下文/分区解析，不等同纯回调时间。原Raw采集使用显式假源及假时钟，未重复等待真实60秒，完整真实worker/HTTP及60秒间隔的阶段3证据继续按原适用范围引用。原生去重另用真实临时运行存储验证，未宣称已完成正式daemon投递。

最后验收只读回测试已生成的对应日期文件、事件及检查，核对13字段、DATE类型、NULL和输入摘要；独立审计另读回两行，不再次请求来源或全历史扫描。中断恢复只处理同日候选/目标/checkpoint，实际18/15条SQL见上表；测试补跑仅针对修改或失败位置，已通过且未受影响的回归不全量重跑。没有调大超时、内存、请求量或文件上限。

#### 82.24.4 测试范围与发现问题的修正

按JUnit的classname+用例名对重复执行去重，最终普通pytest为1431项，全部通过：新增成功接续/独立writer41项、原THS定义及sensor79项、其它Raw/Silver定义和接续363项、其它sensor/登记/来源预检/完整定义/退役/数量及历史接续331项、原Raw合并90项、补齐的六类旧候选生成527项。原受保护治理test_run_contract_static_gates.py通过现有stock_suspend_confirmed_test_runner.py原生运行，15批113个方法全部通过；最终代码更正后整组复跑仍113项通过，重复次数不增加独立用例数。总计1544项。最终Ruff本次11文件默认规则、全src/tests的E9/F63/F7/F82检查通过。

分组实际时间仅用于说明本轮验证成本，不作未来限额：最初THS81次执行57.722秒、接续17次19.658秒、writer14次14.482秒、原生补充9次6.198秒、共享364次142.904秒、其它sensor等331次172.557秒、Raw90次22.533秒；部分含下述失败或重复，不能把各组执行次数相加冒称独立用例数。最终新41项复跑34.917秒、五类原job最小复验5项5.620秒、六类旧候选527项19批累计45.689秒。原生状态去重的6种运行状态均有测试，不增加基础设施故障注入。

本轮有以下错误，均已在最终代码及测试证据中纠正，未用skip、改业务预期或放宽合同消除失败：

- 最初2个回归在旧代码按预期失败，分别证明旧sensor不是成功事件、旧Silver会因缺Raw物化拒绝合法文件；新路径均通过。
- 我把仓库已有moneyflow_daily_silver_writer.py误当新文件，覆盖了旧来源候选入口，且最初共享回归漏了它的六类测试。独立审计当时也漏了这项，所以先前“其它消费者保持”的结论撤回。补取原行业稳定样例后真实出现签名TypeError；先纠正第82.23.2节和原方案文件落点，再恢复原文件，抽取操作移至独立新模块。原六类测试代码与断言均不修改，527项最终通过；最终独立审计增加旧文件字节核对。没有正式数据或服务受影响。
- 3个测试接入错误分别是误用安装SDK没有的run_status公开属性、get_job_success_event方法，以及原生动态分区评估缺partition_loading_context。按已安装Dagster 1.13.26实际接口和原分区合同修正测试，未改生产合同或绕过分区检查。
- 既有“HTTP响应丢失”本地端口测试首次未按所需权限启动，权限错误导致失败；原代码和断言不改，仅正确启动后该项1.440秒通过。最终治理复跑首次也因启动权限方式错误，sandbox-exec未开始执行用例；保留失败原因后按原受保护运行器所需权限重新执行，113项全部通过。这是我的执行方式错误，不是数据或Dagster运行缺陷。

原Raw合并90项本轮未重跑其唯一real_http_worker约60秒用例：原Raw和传输未改，已在阶段3完整验收；本次将它明确deselected，不计入1431项，也不声称重验真实源。已有两字段三页localhost worker回放和上述本地单次HTTP响应丢失恢复实际执行；真实Tushare请求始终0。旧候选容量用例仍逐例独立进程，其余按文件运行，所有输出/fixture/SQLite/Parquet在本任务工程外临时目录，无仓库运行缓存、包安装或依赖升级。

#### 82.24.5 最终独立审计与交付边界

更正后单独启动审计进程，不导入本次测试模块、夹具或expected生成器。源码审核核对Raw函数/资产不变、共享Silver参数和抽取之外流程与原AST一致、原候选入口完整保持，以及回调无旧窗口/时间选择、运行ID新标识、重试或补漏代码。另用2026-10-15、600101.SH与000101.SZ的独立完整13列样本，覆盖名称NULL、数值NULL、零/负值，原Raw文件检查 → 真实临时SQLite成功事件 → 原生sensor → 原Silver job/原检查 → 13列独立字面结果读回全部通过，最终0.808827秒。

该独立链的Raw生产者显式替换为写入上述两行文件并返回正确metadata的小资产，不声称验证来源采集；原Raw文件检查、原生sensor及Silver生产代码未替换。独立审计本身未替换磁盘容量检查，临时目录所在卷满足原限制。此前使用原Raw job的源2/最终3链由普通隔离测试覆盖，两者证据范围分别记录。独立程序同时核对最终11份代码摘要、1431个普通用例最新通过结果及最终113项治理结果，审计通过，第四阶段无剩余阻断。

最终11文件按相对orchestrator路径排序，把每项“路径、制表符、文件SHA256、换行”拼接后取SHA256，结果为4fddf53dd1db5e4b8410c06c0c78aab66542a2bc5cfe80904b9a434aadf518c4；原文件恢复及最终41项复跑后代码未再变化。有效结果仅回填两份原文档，相关临时审计/测试产物按任务所有权核对后清理，不保留另一套长期过程附件。

本轮源请求、正式DG分区/job/sensor评估/事件/Lake写入及服务启停均为0，正式DG仍停止；没有配置变化、旧提交迁移、自动Raw回查、Silver自动重试、通用基础设施补漏或交错更新防御。第四阶段代码与隔离验收完成，开发改动与本节验收记录随本次提交归档，未推送或加载。阶段5整链收尾和阶段6正式sensor切换、cursor初始化及指定单日验收均未进入，不能据本轮结果宣布正式链已启用。

最终收尾核对：两份文档345处本地Markdown链接目标存在，第四阶段新锚点唯一，第82/86节之前仅更新页首当前状态，其余历史段落与本轮开工原文一致；仓库文档完整性三组和本次差异空白检查通过。依赖清单实际返回路径字符串，临时核对脚本最初误按Path访问name属性，已修正核对脚本；生产函数及153份依赖范围均不变。正式DG和测试进程最终只读检查均未见运行，暂存区为空。

本次临时产物已清理：本任务独立临时目录，以及核对所有权后的31个治理临时目录（两轮各15个成功批次，另1个未启动成功的批次）；未清理其它线程目录或正式Lake/staging文件。


<a id="moneyflow-ths-stage-5-preparation"></a>

### 82.25 第五阶段执行顺序、只读源核验与开工条件（2026-11-14准备，11-15执行结果见第82.26节）

#### 82.25.1 目标、依据与禁止项

第四阶段已经提交a6595fe51，未推送或正式加载。本阶段依据第82.9、82.13.7、82.20～82.24节，把已有HTTP预检、完整Raw采集/合并/两个metadata名单、Raw成功事件和独立Silver更新串起来验收，再完成一个指定日期的真实源只读核验。不是重新开发阶段1～4，也不是运行整个DG。2026-11-14准备时仅获补文档授权；随后管理员明确批准第五阶段及本节两步样例纠正，实际执行见第82.26节，正式任务不在该授权内。

后续第五阶段只允许补下述一个最小整链测试及必要测试接线、只读核验临时脚本和两份原文档的验收记录。没有计划中的生产Python、公共函数签名、配置、字段、资产/job/check/sensor、run key或业务规则变更。若实际验收发现生产缺陷，先说明真实错误和影响，回填原方案/LLD并按获准修复范围处理，不借验收顺手改生产代码。

保持20点登记、沪深目标日应交易集合、排除北交所、源端缺整条记录严格小于25、原两轮稳定性、合法NULL保真及按新非NULL优先合并、两个最终Raw名单和原13字段。Raw成功后首次接续；同内容不重建已提交Silver，失败仅人工。不开发进程复用、通用基础设施补漏、自动重试、人工交错更新防御、逐字段来源追踪或额外页面。正式sensor切换、cursor初始化、正式任务和页面查看实际metadata留在阶段6。成功分页清理沿第82.12节已有验收，不重复开发、重跑历史清理或新增一次清理验收。

#### 82.25.2 当前代码、可复用证据和文件范围

| 现有落点 | 本阶段如何使用；不能冒称什么 |
| --- | --- |
| tests/test_moneyflow_ths_source_readiness.py::test_native_tick_real_three_page_http_worker_and_cost | 已覆盖原Raw sensor两字段分页/截止时间/正确RunRequest，但没有执行Raw job；复用其临时日历、生命周期、最终停牌与受限DuckDB配置方法 |
| tests/test_moneyflow_ths_raw_merge.py::test_real_http_worker_raw_job_merge_metadata_and_check | 已覆盖localhost HTTP→真实worker→原Raw job/合并/metadata/原check及真实60秒间隔；没有接新Silver sensor。复用HTTP服务、ths_probe和原job方法，不另写下载入口 |
| tests/test_moneyflow_ths_silver_handoff.py::test_native_tick_handoff_merged_raw_and_silver_roundtrip | 已覆盖原Raw job→原生成功sensor→原Silver job/check，但源为替身、时钟为测试时钟；复用原生cursor、分区、请求和原job执行方法，不把它当真实HTTP全链 |
| tests/moneyflow_ths_upstream_support.py、tests/test_moneyflow_ths_http_worker.py | 复用完整10列生命周期/4列最终停牌生产合同及临时事件绑定、假token、localhost响应与进程回收观测。原definitions.env固定2026-10-08且替换取数时钟，不能不加区分地拼到2026-11-10预检；新用例必须统一日期、资源和真实时钟 |
| defs/source_readiness/moneyflow_transport.py、moneyflow_request_worker.py、io/moneyflow_daily_raw_writer.py | 真实源只读核验直接用现行HTTP worker和build_daily_moneyflow_raw_candidate，不经过SDK DataFrame、MCP结果转换或完整下载器的另一条路径；不修改这些入口 |
| defs/io/moneyflow_ths_raw_merge.py、moneyflow_daily_silver_update_candidate.py | 只读核验复用源覆盖、最终名单、4MiB检查和仅转换日期的候选生成；使用本轮完整源候选、无旧Raw，不引入正式Raw内容或补正式分区 |
| 原六类候选生成、其它五类日更Silver、另外六类sensor、continuation与股票技术因子专业版消费者 | 按当前实现/依赖摘要与阶段1～4记录逐条对账；未变且证据仍适用的部分复用，不为凑数量重跑。不覆盖原moneyflow_daily_silver_writer.py，也不更改其它消费者的expected_raw_hash合同 |

新增测试落在tests/test_moneyflow_ths_full_chain.py，首次开工已确认该路径不存在；这是测试组合，不是新业务入口。原三段测试可复用其适用部分，但不能直接代替缺失的组合。本阶段不复制整套资产、writer或readiness，不在生产模块增加测试开关。临时审计脚本、SQLite、Parquet、日志、JUnit和计数均放在本任务独立/private/tmp目录，结果归回本节；不在仓库reports增加过程附件。没有Prod、API、前端或主体分层变更。

#### 82.25.3 后续获得第五阶段授权后的执行顺序

1. 冻结本次相关源码、测试、合同及有效已有证据的摘要；核对dev-interface与阶段4提交，不回退其它线程提交、不收集无关差异。明确区分本次新增验证、沿用旧结果和未执行项。阶段4的1431项普通/113项治理是已记录结果，不能不经核对写成第五阶段新跑通过。
2. 先实现并执行下面的一个localhost整链用例。它只有假token和临时资源，先完成，失败则停止并定位，不先访问真实源。保留输入和独立预期，禁止修改业务断言、扩大mock范围或放宽预算迎合错误。
3. 按第82.9节矩阵逐项对账。已有24/25边界、错日/重复/缺列、NaN/无穷、名称NULL、漏行/源修订、发布与人工恢复、原生去重及其它消费者证据仍适用则复用；只补新增接线、实际变化或没有有效证据的用例。不把这些已有能力重复开发成新功能。
4. 本地整链通过后执行第82.25.5节的一次真实源只读核验。它与pytest隔离，不把正式凭据交给自动化测试，不执行正式DG入口。源端状态和本地实现问题分别记录。
5. 做一次独立收尾核对：另起临时进程，不导入本次新测试的expected生成器，按独立字面预期读回整链产生的三行/13字段、两个Raw JSON名单、原检查关联、实际输入摘要和原run key；核对真实源统计、源码摘要、必要回归和治理记录。只读已生成的结果，不重新请求源或重算历史。
6. 结果写回本节及原方案第86.18节，再检查文档/差异，删除本任务无用临时文件。没有实测前不得预填通过。两个证据部分均通过且无未处理错误，才能关闭阶段5；正式加载仍不能随之执行。

#### 82.25.4 一个最小localhost整链用例（2026-11-15按管理员确认纠正）

固定测试交易日2026-11-10，预检时钟为上海时间该日20:00；只替换“当前时间”，两次Raw任务各自使用真实计时和至少60秒稳定间隔。同一个临时实例只登记此日，按完整生产合同生成日历、生命周期和最终停牌；原资产/job/check、HTTP worker、源覆盖、合并、metadata和原生Silver成功接续真实执行。

原样例错误：先造A/B旧Raw且不保存对应成功物化，再要求自动sensor创建补数任务，会被现行file_without_materialization正确交人工处理；若旧Raw已有成功记录则自动sensor应跳过。第一次实际测试在发起HTTP前失败，证明样例不成立，不是生产代码缺陷。此前3请求/108条SQL的样例安排撤回。2026-11-15管理员确认改为下面同日连续两步，保留现行自动与人工边界，不改生产代码、不伪造旧Raw成功或在预检/任务间塞入旧文件。

声明A=000001.SZ、B=600000.SH、C=000002.SZ，应交易集合A/B/C，无全日停牌，按完整13列给出独立字面输入和预期，包含零/负值；不得由被测函数生成expected。

1. 空日期自动日更：开始没有Raw文件或该日成功物化；先初始化临时原生Silver cursor，不补历史。两字段预检返回A/B，源缺C一只，允许请求原Raw job；两轮完整字段均返回A=100、B=200，A名称为JSON null，其余业务字段合法非NULL。原Raw成功保存2行，缺记录=[C]、NULL代码=[A]，来源receipt=2行，原check绑定此物化。成功事件接续原Silver任务，生成完整2行，DATE/NULL及其它字段保真。读回两层各一次，核对字面预期。
2. 人工补Raw：把本机模拟源改为B=250、C=300，业务字段均非NULL。按同日分区直接执行原Raw job，沿两轮完整采集及实际覆盖条件，不要求自动Raw sensor重新提交。原两轮源均2行，保留第一次任务产生的A，更新B，新增C，最终Raw=3行，缺记录=[]、NULL代码=[A]；不读取或制造另一份旧Raw。新的Raw成功事件自动接续同日Silver，得到完整3行；实际Raw摘要改变，原run key按新内容形成，核对metadata/check/文件。再读回两层各一次。

两次Silver评估/执行均不得产生HTTP请求；重复原生评估不再请求已处理内容。同内容跨运行防重复、已成功Raw名单非空不自动重采、失败只人工等沿已有独立证据，不增加第三次Raw任务。新样例第一步有明确原文null响应，可证明这条HTTP→Raw→Silver实际保真路径；阶段1其它类型/非法值协议证据继续复用。

预计5次localhost HTTP/worker：第一次预检1次，两次Raw任务各两轮各1次，均为2行短页；原Raw/Silver各执行2次。两次稳定等待共120秒；这不是完整测试总耗时。所有HTTP仅127.0.0.1及假token，SQLite/文件均在/private/tmp本任务目录，不宣称正式daemon投递或真实源可用。

#### 82.25.5 一次指定日的真实源只读核验

真实目标固定2026-11-10，理由是第82.14/82.19节已有同日两字段完整分页、单代码13字段和上游合同证据，便于核对，避免任意换日或扩展历史。源端返回量以本次实际为准，旧5218行只是分页估算依据。当天不可取得、字段/身份错误、缺码达到25或两轮不稳定时记录真实原因，停止本次源核验，不换日期、改股票集合、只取某只股票或改走SDK/MCP来制造通过。

本部分作为单独只读审计执行，不调用正式job/sensor，不打开或创建任何正式/临时Dagster instance，也不读写正式事件/cursor。用现有配置读取方式在内存取得token和TUSHARE_BASE_URL，凭据不进入argv、日志或临时文件；不改配置、安装依赖或启停服务。MCP及先前真实核验的合同证据仍保留，但不能代替此次待验收HTTP worker的实际结果，也不额外重复下载同日数据。

具体读写与核对顺序：

1. 只读正式上游silver_stock_lifecycle及2026-11-10的silver_stock_suspend_daily，使用现行silver_cny_stock_lifecycle_select和stock_trading_universe_ctes，限定目标日在市沪深A股，输出应交易/同日全日停牌代码，不导出生命周期全历史明细。复用完整生产schema和已核实语义，不从资金流反推股票池。这里只验证来源覆盖，不冒充正式事件readiness；真实事件readiness已由临时整链执行，正式运行仍沿原链检查。若指定上游文件或合同不可用就停止，不自行更新上游。该读取是目标日过滤/必要列投影，不扩大为数据集全局明细读取。
2. 用build_daily_moneyflow_raw_candidate(dataset="moneyflow_ths", trade_date="2026-11-10", staging_root=本任务临时目录, operation_id=本次临时标识)，不传假clock/sleep_fn或替换transport。原collector经现行HTTP worker执行两轮完整13字段请求，形成临时raw.parquet、verification.parquet、receipt及原分页JSON；沿原稳定性、类型/精度、日期/主键、行数和资源限制。
3. 显式字段顺序为trade_date,ts_code,name,pct_change,latest,net_amount,net_d5_amount,buy_lg_amount,buy_lg_amount_rate,buy_md_amount,buy_md_amount_rate,buy_sm_amount,buy_sm_amount_rate。请求由原RequestBuilder生成trade_date=20261110、limit=2000、offset=0/2000/4000…；不传ts_code、start_date、end_date，不把页大小改为源文档列出的6000，不新增两字段请求。两字段预检由上面的本地整链及阶段2真实来源证据负责。
4. 对临时Raw/verification复用原4MiB文件限制和本轮源覆盖检查。以无旧Raw方式核对本轮候选，复用moneyflow_ths_raw_metadata计算这份候选的两个名单；没有“合并正式旧Raw”，不能把正式数据中的已有值带进只读核验。receipt和两轮文件摘要/数量分别对应实际来源，缺码限制仍先于任何结果解释。
5. 用build_daily_moneyflow_silver_update_candidate在同一临时目录、已有受限连接中生成一个未发布Silver候选，checkpoint路径不存在，只执行原日期转换/候选对账；不调用正式publisher。核对13字段、行数、DATE和逐字段一致性，保留真实NULL。当前源已无NULL时如实记录0，不为找NULL另扫日期；人工NULL正反例继续证明原错误已修复。
6. 最后仅对已经生成的同日临时数据做一次核对：Raw/Silver各一次SELECT读回最多A/B/C三个已声明代码的完整13字段，再对第一轮分页JSON一次有界查询核对相同代码的源值；全日行数、键唯一和NULL汇总沿前述原检查/名单统计，不再完整下载一遍。源代码不含某样本时记录缺席，不自动请求替代代码；临时Raw/Silver应按实际存在集合一致，不把缺少某个展示样本误当新的发布规则。两个名单只是本次候选的核验结果，不伪造物化或页面已显示。现有分页JSON是worker返回后的分页记录，不是HTTP响应原文；不新增原文留存。JSON null到None的解析边界沿阶段1独立协议证据，并由纠正后localhost第一步的A名称原文null补充整链证据；真实源部分不能把同一份解析结果自比当独立源原文核验。

通过结果需明确记录：实际源请求/重试和页数、两轮源行数、Raw/verification/Silver候选行数、缺整条记录/NULL代码数、源与候选NULL对应样本、拒绝/过滤原因、13字段、文件摘要与字节、实际资源与耗时。任何确定性拒绝都解释到具体原因；不静默去重、删行、填值或放宽合同。临时统计和样本仍不是新增正式metadata字段或长期来源追踪。

#### 82.25.6 请求、SQL、文件、时间与空间依据

| 项目 | 本阶段适用范围和推导 |
| --- | --- |
| localhost整链 | 单日应交易3只；首次自动Raw/Silver各2行，再人工补Raw/Silver各3行。1次预检+两次Raw各2轮=5次localhost请求/worker，真实源请求0；fixture与业务执行分开计数 |
| localhost正常SQL | 第一次空日：预检2+无旧Raw的P=2模型60+Silver新写31+原Silver check9+两层读回2=104；第二次人工：Raw变化64+已有Silver变化35+原Silver check9+两层读回2=110；合计214。每个Raw模型已含原Raw check，不重复加。连接SET、fixture构造、原生事件/取消查询不算业务SQL；条件分支模型不转成新配置，不为凑数删校验 |
| 真实源范围与分页 | 仅2026-11-10、同花顺个股资金流向、完整13字段两轮，不读其它来源。设一轮实际N，0<N≤20000，每轮成功请求floor(N/2000)+1（整页含空终止页），两轮最多22次成功请求；非空页总数P=2×ceil(N/2000)≤20。旧N=5218样本预计两轮6次请求，不固定本次返回必须5218 |
| 真实源失败限制 | 沿原单请求30秒、64次累计请求及300秒collector预算和原有限临时错误重试；两轮至少60秒等待计入，不增加外层重试/补日期。300秒不是整个审计/测试的墙钟保证，前后集合/候选统计、事件与最后验收各自计时。成功页数上限不等于允许无限失败请求 |
| 真实源SQL/连接 | 原writer为11P+12条；只读上游集合1 + 源覆盖1 + 两个名单同次统计1；仅生成新Silver候选为Raw检查3+COPY1+标准化9=13；最后Raw/Silver/第一轮JSON样本各一次查询=3。合计11P+31，P=6时97，P=20时251条业务execute。分别使用上游集合、原Raw writer、后验核对3次受限连接；连接配置/资源检查不混算。失败分支按停止位置记录，不把这组候选SQL算成正式Raw/Silver job开销 |
| 文件与内存 | localhost使用3份临时上游（日历/生命周期/目标停牌）、旧/最终Raw同一路径、来源Raw/verification/合并候选及Silver候选/目标路径；同路径提升前后不是两份独立文件。真实只读仅2份正式上游及3份临时Parquet（Raw/verification/Silver候选）、原receipt与最多20个非空分页JSON。原512MB/1线程/no-spill、768MiB进程、32MiB worker结果框、4MiB验收文件和64KiB控制文件限制保持；只按实测汇总临时字节，不把SQL引用次数或这些限制相加冒称真实磁盘占用 |
| 时间证据与验收开销 | 阶段3同条件Raw样本61.482393秒，阶段4Silver新写样本0.022345秒，均只按原样本范围引用。本地整链有两组、真实源有一组两轮采集，计划实际稳定等待共3×60=180秒；它不含请求/退出/SQL/事件，不是总耗时上限。新增整链、真实源整体墙钟及最终读回/清理尚无实测，列为本阶段验收记录，不编造余量或将600秒sensor间隔当执行时限 |
| 最后核对 | localhost先读首次2行、再读补数后的3行Raw/Silver，真实核验只读同日候选及第一轮分页中的三个指定样本；全日已做过的schema/唯一键/稳定性及名单证据复用。独立审计另读这些小样本和小型事件记录，不再次联网、不扫历史文件 |

该表不改变任何正式配置。真实源完整调用只有一次安排；失败/中断后结束为未通过，不在本阶段脚本中自动再启动一个完整下载。完成下载但后验中断时保留对应receipt/两轮候选并只继续后验；累计源请求不清零。未完成下载不能声称原writer可续传分页：它拒绝已有operation目录；确需重做时须先记录已发生请求/耗时及新的整日成本，修订本次执行记录和预算后再安排，不能复用新目录掩盖重复费用或自行另换日期。

#### 82.25.7 失败、中断后继续和回归选择

本地整链失败保留本任务临时日志/文件，先确认是业务错误、夹具合同错误还是启动权限错误；只修实际错误，再复跑受影响用例，失败不记作通过。生命周期/停牌/日期/字段夹具仍按真实生产者校验，不能因为直接导入了旧测试就默认合同一致。worker及本地HTTP结束后回收自有进程；中断只重跑这个未完成的新用例，不把其它已通过回归全部再跑一遍。

成功Raw或Silver后的后验失败只读保留结果继续核对，不重下源、不运行正式恢复入口。发布前后取消、intent/complete继续、失败Silver人工原job恢复等已有生产行为与测试按第82.21/82.23节复用；不新增故障注入或实际损坏正式文件。真实源拒绝不触发本数据集或其它数据集任务，保留源状态说明；本地整链通过和真实源未通过必须分别呈现，不能互相替代。

回归采用矩阵与摘要，不采用全部重跑：新增用例与受影响测试先跑；原六类候选527项、其它五类Silver/六类sensor、continuation和阶段1股票技术因子专业版/HTTP组件证据若源码与依赖未变且范围适用可沿用；有变化或证据不足才选相应已有套件补验。治理仍使用原stock_suspend_confirmed_test_runner.py运行test_run_contract_static_gates.py，原清单/保护规则不改；如生产定义未变，可沿用阶段4的113项并核对最终摘要，不能把沿用写成新跑。需要复跑时使用运行器所需权限，不绕到普通pytest；Ruff按本次实际修改的测试文件及原致命错误基线运行。

#### 82.25.8 完成条件与本次文档核对

阶段5后续完成必须同时满足：第82.9及82.13.7节每条业务要求有适用代码和正反证据；新增整链按独立13列预期通过；一次真实指定日完整下载及候选核验通过；源码/测试摘要一致、旧候选入口和其它消费者不回归；必要治理/静态及文档核对通过；实际成本、沿用证据及未覆盖正式范围如实回填；无未处理的实际错误。原成功分页清理证据继续有效，不以“串联”为由再清理正式历史。正式页面、正式事件投递、加载和游标切换均不计入本阶段已完成。

2026-11-14准备记录：当时仅补齐这两份原文档，未增加测试或第五阶段数据核验脚本、未运行pytest/原生sensor/job、未请求真实Tushare或MCP、未访问正式实例或数据、未改配置/开关、未提交或推送。CodeGraph分析原候选writer、更新链和真实调用方，补用当前测试源码核对原三段的替代边界；本地doc_id=348、完整13字段合同和安装SDK对应规则已核对。Dagster官方[成功事件测试文档](https://dagster.io/docs/guides/automate/sensors/testing-run-status-sensors)用于原生上下文依据，示例中的get_job_success_event不适用于当前安装版本，沿已验收的get_run_success_event及partition_loading_context用法，不复制过时示例。

本阶段目标、范围/禁止项、已有入口及测试落点、日期/字段/请求与文件边界、失败/继续、可复算成本、验收和阶段6分工均已明确；没有新增业务待拍板项。文档核对通过后具备第五阶段测试和只读核验的准备条件；执行仍须后续第五阶段授权，本次不提前执行或预填成功。

本次最终静态核对：206份相关生产/测试Python摘要未变，6个现有函数/测试落点存在，唯一拟新增整链测试文件尚未创建；348处本地Markdown链接目标存在，新增锚点唯一，当时108/97/251条SQL及6/22次成功请求的算术核对通过；108对应的业务样例后来证实错误，已按第82.25.4节撤回，不能继续作为有效执行模型。页首状态和阶段5表格之外的原文保留，文档完整性三组、两文档差异空白检查通过，暂存区为空。有效结果只归入这两份原文档，工程外本任务文档编辑/核对临时文件收尾清理。

第五阶段开工对账补充（2026-11-14）：已获管理员本轮执行授权，准备文档提交9c621bdf7。发现并纠正本节“源B/C均非NULL”与“新样例证明原文null解析”的矛盾；复用已有独立协议证据，不改变三个股票的字面预期、业务规则或生产代码。其它线程新增daily_basic绑定和conftest的专用fixture已核对，不改变moneyflow_ths绑定及原moneyflow显式fixture；本阶段沿当前工作区冻结摘要，保留无关改动。

2026-11-15执行纠正已获管理员明确确认：原3请求/108条SQL样例因自动/人工入口混用而撤回；现按本节两次真实Raw运行串联，5请求/214条业务SQL。首次失败、静态检查20处Decimal写法纠正及后续实际结果均如实回填，不弱化生产检查或测试业务预期。


<a id="moneyflow-ths-stage-5-complete"></a>

### 82.26 第五阶段开发、真实源只读核验与独立审计结果（2026-11-15）

#### 82.26.1 实施范围与样例纠正

管理员批准先提交准备文档，再严格执行第五阶段；准备文档已提交9c621bdf7，随后又明确批准第82.25.4节的同日两步样例。新增文件只有[整链测试](../../orchestrator/tests/test_moneyflow_ths_full_chain.py)，原方案和本LLD同步纠正样例并归档结果；没有生产Python、公共合同、配置、资产/job/check/sensor或正式路径变更。

最初测试由我错误地先造无成功物化的旧Raw，再要求自动sensor补采。第一次在HTTP请求前1.86秒失败，file_without_materialization是现有正确行为；若已有成功Raw，sensor也应跳过。这个错误在测试方案，不在生产实现。按管理员确认，改成“空日期自动采集A/B→Silver；同日人工补Raw的B/C→自动Silver”，没有伪造旧成功记录、在预检后塞文件、替换readiness或放宽断言。原3请求/108条SQL安排撤回；静态检查发现的20处Decimal整数字面写法也已纠正。配置检索曾因范围错误显示本机凭据，随后停止该检索；凭据未写入测试、文档或本次运行产物。

本地只使用假token、127.0.0.1 HTTP服务、完整生产schema的临时上游和SQLite实例。仅预检的“当前时间”为2026-11-10上海20:00，原collector两次均真实等待；HTTP、worker、原Raw/Silver资产、原检查、源覆盖、合并、metadata和原生成功sensor未替换。调用实际worker的观测程序禁止SDK与非本机地址，并核对自有进程退出、输入输出管道关闭。

#### 82.26.2 本地完整流程实测

新增单个测试通过，pytest总耗时125.31秒，测试主体123.455185秒，5次localhost HTTP、5个真实worker，真实源请求0。原Raw及原Silver各执行2次。

| 步骤 | 实际结果 |
| --- | --- |
| 空日期自动日更 | 预检A/B缺C一只，生成目标日Raw请求；两轮13字段均A=100、B=200，A名称为JSON null。Raw最终2行，missing_record_codes=[000002.SZ]，null_value_codes=[000001.SZ]；原生成功事件生成Silver请求，Silver2行/13字段正确 |
| 同日人工补Raw | 原Raw任务直接取B=250、C=300；保留首次任务得到的A=100，更新B并新增C，Raw最终3行。missing_record_codes=[]，null_value_codes=[000001.SZ]；新成功事件生成原Silver请求，Silver3行/13字段正确 |
| 请求与去重 | 一次两字段预检加两次Raw各两轮，共5次；两次Silver评估/执行和重复原生评估均不请求源，重复评估不再生成任务。实际Raw摘要改变；两次run key均为原silver_moneyflow_ths:日期:最终Raw摘要 |
| 原检查与字段 | 四次任务全部成功；原Raw检查和Silver标准化检查通过、关联同次物化。两轮各读回Raw/Silver一次，完整13字段逐值核对，Raw日期VARCHAR转Silver DATE；名称NULL、零值和负值保真 |

业务execute实测：预检2，首次Raw60，首次Silver含原检查40，两层读回2；人工Raw64，已有Silver更新含原检查44，两层读回2；成功回调0。合计214，与第82.25节逐项模型相等，fixture/连接配置与事件存储查询不混算。两次实际稳定间隔分别60.017603秒和60.013741秒；没有调大预算。

四次真实临时运行及物化/检查存储编号：Raw首次0c4605f5-9f9d-4237-8818-9c1f819b4921对应22/23，Silver首次940cf7a2-58bc-4bab-8c65-b89d25b7dbfc对应28/29，Raw补数12c404c6-6096-464f-ab8e-d6c57280f0e2对应34/35，Silver补数bbe5851a-10ac-4d90-a31d-78cdb79aad11对应40/41。这些只属于本次已清理的临时实例，不是正式DG运行身份。

| 本地文件/版本 | SHA256 |
| --- | --- |
| 首次最终Raw | 546b7fc97290a21bf3c979819ca89733e4b30e515c4f49df8962a75b20db9d15 |
| 首次Silver | 83c90765b73dff3b9bda5fb3d6f887f240fc8c912dd4a9e68cba0498194d89d1 |
| 补数最终Raw | dd2a3cfc388bb17c885666e7a05feb59b6e07b26bb2e19fab24fcd8f168e38ea |
| 补数Silver | 5e7c6e7aa2cdbd71a748292d340c564546abac9be763f769aade45935636a737 |

没有第三次Raw采集；“已成功Raw即使名单非空不自动重采”、同内容跨运行/六种已提交状态不重投、Silver失败仅人工等，沿阶段2～4的独立证据，不把一次原生tick当正式daemon投递验收。

#### 82.26.3 2026-11-10真实源只读核验

单独进程用既有环境变量在内存取得凭据，通过原build_daily_moneyflow_raw_candidate和HTTP worker完整采集；没有正式或临时Dagster instance，没有job/sensor/事件/分区或正式Lake写入。只读正式生命周期的目标日有效沪深代码和该日最终停牌；所有候选及统计均位于本任务/private/tmp目录。没有追加两字段请求、换日、SDK/MCP回退、正式Raw合并或失败外层重试。

| 实测项目 | 结果 |
| --- | --- |
| 预期与合法停牌 | 目标日应交易5218只，全日停牌7只；源返回5219条，其中应交易股票全部存在，多出的1条符合合法停牌范围；缺整条记录0、非法额外代码0 |
| 请求/分页/稳定性 | 两轮各2000/2000/1219，共6次成功HTTP、6个非空页、重试0；两轮均5219行，稳定间隔60.007431秒，内容摘要一致 |
| NULL与名单 | missing_record_codes=[]；null_value_codes=[002019.SZ,002731.SZ,300152.SZ,300490.SZ,601330.SH]。5只股票存在合法NULL，未拒整页；NULL按原标准化检查保留到临时Silver，不把它们计入缺整条记录数量 |
| 候选/字段/拒绝 | Raw、verification及临时Silver均5219行，完整13字段，日期转换及全字段标准化检查通过；拒绝/过滤0，无静默删行或填值。未引入正式metadata或页面展示 |
| 三个指定样本 | 000001.SZ、000002.SZ、600000.SH均存在；Raw/Silver/第一轮分页记录的完整13字段核对一致。net_amount依次-3456.5800、-2760.5000、5756.0200；这三个展示样本无NULL。实际5只NULL的整体保真由原全字段标准化检查证明，不再额外请求或扩展样本 |
| SQL/连接 | 上游集合1，原Raw writer78，覆盖/名单/临时Silver/三处样本18，合计97=11×6+31；3次受限连接，沿512MB/1线程/no-spill，未加新配置 |
| 时间/内存/文件 | 全过程65.850798秒，collector65.748555秒，原记录峰值272498688字节（259.875MiB）；不是未来上界。Raw333598字节、verification333598字节、Silver333574字节，三份Parquet共1000770字节，均小于4MiB；后验写出结果前本源核验目录统计4691761字节，含6个分页JSON及控制文件，不冒称实际磁盘块或新增正式空间 |

真实Raw/verification SHA256均386b310258953224176c545aa9490e96e447f78176e0d62a4c8e762fc8cf38bc；临时Silver为14d566eee6883fd039cd679f85c798d08ef31e6ed669d4131e3735adb2675c30。源本次已较早期样本变化，5218旧源行数只作分页估算，不能反过来要求本轮固定5218。

原分页JSON是worker解析后的记录，不能冒称HTTP原文。原文JSON null保真由第一阶段独立协议测试与本次localhost A名称原文null的完整链路证明；真实源部分证明实际合法NULL通过原文件/标准化检查，没有把相同解析结果自比冒称独立原文验证。正式页面查看两个名单属于阶段6。

#### 82.26.4 逐项对账、回归与独立审计

| 第82.9/82.13.7节要求 | 适用实现/证据与本轮补足 |
| --- | --- |
| 日期、预期集合、0/24/25及失败门禁 | run_contracts/moneyflow_automation.py、moneyflow_update_selection.py、source_readiness/moneyflow_ths.py及stock_trading_universe.py；阶段2完整正反样本继续适用；本轮从20点空日预检实际发出原日期请求，真实源按5218只预期验证 |
| 完整13字段、内部两字段投影、NULL/非法数值 | 原THS绑定、HTTP parse和原worker；阶段1合法/非法协议证据不变，本轮完整合同用例复验，localhost原文null穿过Raw/Silver，真实源5只NULL保真 |
| 合并、两个最终名单、旧20%及下游旧条件删除 | moneyflow_daily_update.py、moneyflow_ths_raw_merge.py、metadata及moneyflow_continuation/state.py；阶段3逐字段正反/失败与恢复证据继续适用，本轮真实来源2行→合并3行及准确名单串联验证 |
| 原Raw/Silver任务、原检查及实际输入摘要 | 原jobs/assets/checks及独立Silver updater；两次原Raw和两次原Silver、独立字面13列结果及原检查关联，实际读取摘要与对应Raw一致 |
| 首次接续、同内容去重、人工恢复及清退旧轮询 | 原生THS成功sensor与阶段4原生存储六状态/失败人工证据；本轮两次不同内容首次接续、重复tick不重复请求；不恢复旧最近10日Silver轮询/22点或启动重复检查 |
| 其它消费者、旧六类候选与清理 | 阶段4原六类候选527项、其它定义/任务/sensor及continuation等既有证据按未变实现沿用；原候选writer保持，清理17项及既有历史清理不重跑，不将这些旧通过计作本轮新测试 |

第五阶段开工冻结的207份相关源码/测试截至最终核对SHA256均未变化。相对阶段4提交有14份已有其它线程变化：六类sensor只变说明文字，六个对应测试各新增3个测试函数（参数展开合计36项），conftest只增未自动启用的daily_basic替身fixture，HTTP绑定只增daily_basic。逐个AST核对六个测试文件原函数/断言均保持；THS绑定、moneyflow显式fixture和生产行为不变。本轮新增36项及THS完整字段合同1项共37项复验通过，24.50秒，221项未选中不计入通过；新增整链1项通过125.31秒。

治理沿原受保护stock_suspend_confirmed_test_runner.py运行test_run_contract_static_gates.py，15批113项全部通过，既有方法库存、清单、运行器和隔离边界不改。本轮新执行的独立测试为1+37+113=151项，全通过；原1431项普通回归仍按第82.24节的历史范围引用，不能写成本阶段新跑1431项。新增测试Ruff默认规则及全src/tests的E9/F63/F7/F82通过，原文档完整性三组和差异检查通过；warning为现有Dagster弃用提示及record_property/JUnit兼容提示，属性已实际保存读回，没有skip或吞错。

独立收尾进程不导入新测试或审计的expected生成器，以另外写出的A/B/C完整字面预期读回：首次来源2行、第二次来源2行、最终Raw3行、最终Silver3行；再有界读回真实源已批准的三个代码。共6次Parquet查询，另以SQLite只读连接核对四个任务SUCCESS、四组物化/检查的storage_id/run_id/timestamp一致，两个JSON metadata、原日期/最终摘要run key与Silver输入摘要一致；复核源码和文件SHA256、源收据/资源统计及测试实际接线。该独立进程0.244395秒，额外源请求0、正式访问0；没有全局扫描或重下来源。首次Silver文件已由第二次正常任务更新，独立审计不制造旧版本副本；首次完整结果由原测试的即时读回及保存事件证明。

最终新增测试SHA256为5e9b69932aab36b64c34795909495e855fe0f45c07e90217bdc9518a57f51692。CodeGraph使用codegraph_explore核对THS预检、原Raw/Silver更新与实际接续调用方，再按当前源码及原测试确认替代边界；无主体层级、Prod、API、前端或跨工程合同变更。原生sensor测试依据安装Dagster 1.13.26及已核实官方成功事件测试说明，不复制旧示例中的不存在方法。

#### 82.26.5 完成结论与正式边界

第五阶段要求已完成，独立审计通过，无剩余开发阻断或新增业务待拍板项。当前只增加整链测试并同步原方案/LLD；生产实现和业务口径未改。正式DG启停、正式任务/sensor评估、分区/cursor/事件/数据库/Lake写入、推送均为0；阶段6尚未进入，不据此宣布正式日更已启用。9c621bdf7是已完成的准备文档提交，本次测试及验收记录尚未提交。

有效结果归入本节及原方案第86.19节；本任务测试、来源候选、SQLite、日志和审计脚本，以及逐个核对所有权/批次/成功结果的15个治理临时目录在最终核对后清理，不触碰其它线程目录、正式Lake/staging或失败历史分页。没有安装/升级依赖、改开关或重跑正式历史清理。

最终收尾核对：两份文档344处本地链接目标存在，新锚点唯一，第82/86节之前的历史正文除页首状态外保持；207份开工摘要及新增测试摘要一致，暂存区为空。只读进程核对未见本任务worker或DG服务。已实际删除本任务独立临时目录及日志明确列出的15个治理目录，清理实测0.153487秒（仅本次范围）；没有删除其它线程或正式数据。有效结论已归入本节，文档完整性三组和最终差异检查通过。


<a id="moneyflow-ths-stage-6-preparation"></a>

### 82.27 第六阶段正式切换与指定单日验收LLD（2026-11-15，执行及独立审计完成）

**本次执行授权及开工核对。**管理员已明确要求按本节推进第六阶段并在完成后独立审计。以下“本轮只补文档、尚未执行”为制定LLD时的历史记录，不再代表当前授权。执行范围、顺序、成本和失败处理均沿本节，不新增生产代码。每日指标共享变化已按第82.28节验收；随后提交2b3d8a1ee的股票技术因子专业版历史事件工具，已核对原专项第22.33节及当前代码：日更发布只提取原metadata构造方法，独立字面合同覆盖，原检查及字段保持；历史补录入口不在本阶段调用。该专项既有全局绑定登记断言失配单列保留，不称全仓回归全绿，也不影响本次同花顺资金流运行。开工源码身份、四sensor/游标、目标日文件和在途任务以本次正式操作前的有界只读记录为准；执行结果回填本节。

#### 82.27.1 目标、范围和授权边界

第五阶段测试及两份原文档的对应片段已提交96625f804，完整结果见第82.26节。第六阶段不再开发生产代码；目标是在现有正式DG启用已验收的同花顺个股资金流向补数链，切换同名Silver sensor、初始化两个成功事件sensor，并用2026-11-10一个日期完成真实Raw→自动Silver及成功分页清理验收。选择该日依据是第82.26节已有同日真实13字段/两轮源证据，且本轮08:29只读核对两层正式文件均缺失；不扩大为历史批量补数。

管理员本轮只要求补齐LLD，当前不执行下列正式命令。以后第六阶段正式执行授权须覆盖：现有四个同花顺个股sensor的临时启停/游标切换，现有DG启动，一次原Raw任务及原生接续Silver，当次成功分页清理，验收通过后恢复登记器/Raw并保持两个成功监听器启用。授权不包含其它sensor开关、其它日期的人工任务、Prod写入、runless补录、重新清理历史、依赖安装、重建实例或数据库迁移。恢复正常日更后的原自动任务按既有窗口运行，另记实际运行，不冒称本次单日验收的一部分。

保持原13字段、沪深目标日集合/排除北交所、缺整条记录严格小于25、名称及10个数值字段NULL名单、两轮稳定性、新合法非NULL优先及旧记录保留规则。原Raw/Silver名称、分区、队列、提交标识、来源收据、检查及正式路径不改。没有新组件、配置项、维护服务、补漏sensor或备用游标，不新增自动整日任务重试；原Raw分页内有限临时错误重试保持。不处理管理员已排除的人工交错补数场景。原七资金流P5的多真实交易日观察目标不由本次一个数据集的单日验收自动关闭。

#### 82.27.2 当前状态和为什么必须先暂停Raw

2026-11-15独立进程以只读事务核对现有goldenshare_dagster：DG webserver/daemon/资金流worker未运行，3000未监听，活动任务计数为0；登记器、Raw、Silver的持久化状态仍为RUNNING，Silver游标是旧自定义格式，分页清理sensor尚无持久化记录。不能把服务停止或代码的default_status=STOPPED解释成数据库已停用。正式Lake和staging存在、同设备，已有空间满足64GiB门槛；这只是当时事实，执行前只读复核，不进行写探测。

当前Dagster 1.13.26的run_status_sensor第一次看到空/非法游标时，只保存最新成功事件位置并返回初始化SkipReason，不回放既有成功任务。Silver和分页清理都使用此机制。因此先暂停本数据集自动Raw和登记器；两个成功sensor的首次真实daemon评估均已保存原生游标后，才提交验收Raw。不能用sensor preview、测试评估或临时instance初始化替代正式游标落库。

| Sensor完整名称 | 当前持久化事实 | 单日验收期间 | 验收通过后的正常状态 |
| --- | --- | --- | --- |
| cn_a_moneyflow_ths_trade_day_sensor | RUNNING、自定义登记游标 | STOPPED，原游标保留 | 恢复RUNNING，继续原20点登记 |
| raw_tushare_moneyflow_ths_update_job_sensor | RUNNING、自定义Raw游标 | STOPPED，原游标保留 | 恢复RUNNING，继续20点后源覆盖预检及未成功日期补采 |
| silver_moneyflow_ths_update_job_sensor | RUNNING、旧自定义Silver游标 | 停旧；仅第一次删除旧游标，再RUNNING并确认原生初始化 | RUNNING，沿已保存的原生游标继续 |
| raw_tushare_moneyflow_ths_page_cleanup_sensor | 无记录，代码默认STOPPED | RUNNING并确认原生初始化 | RUNNING，只清理新成功Raw的分页 |

Silver最小间隔沿MONEYFLOW_SENSOR_INTERVAL=600秒；分页清理未显式配置，沿安装SDK默认30秒。间隔不是完成时限；取两条sensor各自的实际tick/游标为准。Raw和登记器在单日验收全部通过前保持暂停，其它数据集的开关不动；其它原有任务可能正常排队，不能为本次验收取消它们。

#### 82.27.3 当前代码、共享发布范围与开工门槛

原正式入口为src/orchestrator/definitions.py，load_from_defs_folder加载同一代码位置；启动不会只加载本次提交的三个文件。第六阶段LLD准备时的10个orchestrator生产文件已分类核对；随后新增的每日指标两个事件文件另按第82.28节验收：

- 六个其它资金流Raw sensor仅说明文字变化，去除description后AST与HEAD一致；相关新增36项回归在阶段5通过，不要求本轮提交或撤销这些文件。
- defs/catalog/lake_assets.py当前差异为格式，完整AST与HEAD一致。
- defs/bootstrap/stk_factor_pro_bootstrap_source.py、stk_factor_pro_history.py及defs/run_contracts/stk_factor_pro.py的逻辑差异为股票技术因子专业版bootstrap专用的查询超时/续跑窗口授权。引用核对仅落在专属bootstrap链；对应[原LLD第22.24～22.26节](dagster-stock-technical-factor-onboarding-low-level-design-v1.md)已有44/56项隔离证据及11月14日正式续跑完成记录。本阶段不调用该bootstrap、不更改其批准、窗口或配置，也不把其未提交本身当作资金流阻碍。

按路径排序，将每项“仓库相对路径、制表符、文件SHA256、换行”拼接取SHA256，当前10文件组合摘要为db2aa2367bcd7788cdc3d698ef8837e613ac122683cc67ec1b42feb937f51f76。它记录本次实际核对基线，不是新运行开关；执行前若出现新逻辑差异，核对真实影响及相应验收，不能只因文件仍脏就清空、另建工作区或要求全部并入本次提交。

CodeGraph explore与直接引用核对覆盖THS成功接续、原Raw/Silver和清理入口；共享bootstrap变化另以当前调用方及原专项对账。正式加载前核对完整Definitions仍来自orchestrator/__repository__、THS四sensor/两job/两check存在、资源指向当前正式根，且没有新引入未验收的日更变化。不得通过修改代码位置名称或换一个实例绕开发布范围核对。

本阶段实际修改范围为正式运行状态和目标日文件，不预设生产Python开发；若发现实际代码缺陷，停止正式步骤，先回到原方案/LLD明确原因和修复范围。第五阶段151项、本地真实HTTP整链及一次真实源只读核验继续按原范围使用，不默认重跑全部回归或再次只读下载同日来源。

#### 82.27.4 执行入口、配置和读写范围

所有命令工作目录固定/Users/congming/github/goldenshare/lake_console/orchestrator，使用现有.venv；DAGSTER_HOME固定/Users/congming/.goldenshare/dagster_home，原PostgreSQL数据库goldenshare_dagster。沿用户既有登录环境读取TUSHARE_TOKEN、TUSHARE_BASE_URL及原资源变量，不输出值、不加载仓库根.env、不另存凭据，不安装或隐式同步依赖。

| 对象 | 范围与处理 |
| --- | --- |
| Dagster身份 | code location=orchestrator，repository=__repository__；原三个sensor稳定selector已与只读保存值逐个核对。临时gRPC socket会随原生加载变化，不固定或复用旧socket，不新建代码位置 |
| 原任务/分区 | raw_tushare_moneyflow_ths_update_job及自动silver_moneyflow_ths_update_job；cn_a_moneyflow_ths_trade_days中的2026-11-10；不新建业务日期参数 |
| 正式数据 | /Volumes/datasource/data_lake/raw/tushare/moneyflow_ths/trade_date=2026-11-10/part-000.parquet及silver/moneyflow/moneyflow_ths同日part-000.parquet；没有其它数据文件的人工写入 |
| 上游读取 | 人工Raw实际读取完整生命周期中目标日有效沪深集合和目标日最终停牌；日历仍由原登记/自动Raw选择器消费，暂停期间不另扫日历。沿原Raw就绪和集合实现，不执行上游更新；管理预检只核这两文件存在及原分区/运行状态，不事先再运行完整上游SQL/check |
| 候选与控制 | /Volumes/datasource/data_lake_staging/moneyflow/<各自run_id>/moneyflow_ths/2026-11-10/；Raw的receipt.json、raw.parquet、verification.parquet、raw-merged.parquet及promotion-raw.json；Silver的silver.parquet及promotion-silver.json，沿原实际写法 |
| 自动删除 | 仅本次成功Raw目录round-1/scope-1及round-2/scope-1下page-*.json。保留源Parquet、收据和发布记录；合并/Silver候选可能已经os.replace到正式目标，不要求旧候选路径仍存在 |
| 管理状态 | 仅上述四sensor状态、Silver旧游标一次删除、两个原生游标/tick，以及原两任务/物化/check/提交记录；不删除旧任务或事件，不改队列和其它sensor |
| 临时操作记录 | 请求/响应、只读状态摘录和脚本只放本任务独立/private/tmp目录。阶段结束将有效结果写回本节/原方案，清理自建临时文件，不把过程附件放仓库reports |

源请求、数据覆盖、Raw健康检查及实际文件检查仍由原任务执行。管理预检不新增源请求或写健康探针；原asset的现有健康检查保持。Raw/Silver使用既有writer pool及候选完整校验、同设备逐文件os.replace和checkpoint，不引入备份/Kopia或双轨实现。

#### 82.27.5 正式执行顺序和具体命令

下面是以后获准执行时的顺序，本轮未运行。正式操作前先以只读SQL/原生有界接口保存四个指定sensor状态/游标类型、活动任务计数、目标日最近Raw/Silver运行、目标分区是否已登记、文件身份/空间及源码基线；目标上游文件必须存在。目标分区用has_dynamic_partition的点查询（原SQL LIMIT 1），不导出全分区集合。当前两层缺失；如已由其它获准工作完成，读回已有事实，不为重复验收再下源。

**第一步：在DG和daemon仍停止时暂停原三个sensor。**原CLI的-m参数默认位置名会随模块名改变，-l只负责选择、不负责改名；因此复用当前dg dev生成的python_module工作区形状，把同样的模块/工作目录/位置名写到本任务临时workspace。安装SDK的旧autoload路径不用于本次切换。下面的临时文件没有新配置项或独立代码位置；通过-w让原CLI准确识别现有orchestrator/__repository__，稳定selector与已有三条记录一致。每条命令临时加载当前代码位置，只改指定sensor状态，不启动daemon、不执行sensor或job。

```bash
cd /Users/congming/github/goldenshare/lake_console/orchestrator
export DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home
THS_STAGE6_DIR="$(mktemp -d /private/tmp/dg-ths-stage6.XXXXXX)"
cat > "$THS_STAGE6_DIR/workspace.yaml" <<'YAML'
load_from:
  - python_module:
      module_name: orchestrator.definitions
      working_directory: /Users/congming/github/goldenshare/lake_console/orchestrator/src
      location_name: orchestrator
      executable_path: /Users/congming/github/goldenshare/lake_console/orchestrator/.venv/bin/python
YAML
.venv/bin/dagster sensor stop -w "$THS_STAGE6_DIR/workspace.yaml" -l orchestrator -r __repository__ cn_a_moneyflow_ths_trade_day_sensor
.venv/bin/dagster sensor stop -w "$THS_STAGE6_DIR/workspace.yaml" -l orchestrator -r __repository__ raw_tushare_moneyflow_ths_update_job_sensor
.venv/bin/dagster sensor stop -w "$THS_STAGE6_DIR/workspace.yaml" -l orchestrator -r __repository__ silver_moneyflow_ths_update_job_sensor
```

读回三条状态为STOPPED，原Raw/登记游标仍保留。分页清理当前无记录、默认STOPPED，无须为制造记录多运行一次stop；若续做时已有RUNNING记录，先按同一命令形式只暂停它并保留已初始化游标。没有确认暂停成功不启动DG。

**第二步：只在首次切换时删除Silver旧自定义游标。**确认它确为旧格式且未初始化为原生游标后执行；Raw和登记器的自定义游标不删除。

```bash
.venv/bin/dagster sensor cursor --delete -w "$THS_STAGE6_DIR/workspace.yaml" -l orchestrator -r __repository__ silver_moneyflow_ths_update_job_sensor
```

该原CLI把cursor置空并采用当前sensor类型，不删除已有运行、tick或提交记录；Raw/登记器的状态数据不变。已保存合法原生游标时跳过本命令，不能在中断后重复清空并跳过尚未消费的成功事件。

**第三步：按现有正式入口启动DG并核对加载结果。**

```bash
/Users/congming/github/goldenshare/lake_console/bin/lake-dg-start
```

该入口复用登录环境和当前.venv，检查原本机PG/ClickHouse/Prod ClickHouse隧道，需要时按其已实现行为启动原依赖，随后同时启动webserver与daemon。其副作用属于正式启动范围，不调用Kopia或包管理器安装。若当前服务已由管理员启动，不重复启动/重启，先重新核对本步状态。其它数据集原开关不改，可能正常运行；本数据集Raw/登记器仍暂停。

通过下述只读workspace查询确认locationEntries里orchestrator的locationOrLoadError为RepositoryLocation、仓库为__repository__，不能只看loadStatus字符串或HTTP端口；再核对本数据集新Silver定义和清理定义存在。加载失败或有未识别新源码变化就停在此步，不重启循环。

**第四步：依次启用两个成功监听器，等待真实初始化。**按现有http://127.0.0.1:3000/graphql发送下面Start请求，selector分别为silver_moneyflow_ths_update_job_sensor、raw_tushare_moneyflow_ths_page_cleanup_sensor。每个回应均核对__typename=Sensor及sensorState.status=RUNNING。观察原daemon的首次tick，读回两条正式cursor，并用当前RunStatusSensorCursor.is_valid确认；两条均有合法保存游标、初始化没有历史补数请求后才进入下一步。此时Raw/登记器仍STOPPED，不运行preview或手工调用回调初始化。

**第五步：仅提交一次2026-11-10原Raw任务。**保存原Launch请求/回应和run_id；只提交Raw，Silver由原生成功sensor正常创建，不能手动Silver代替这项自动验收。原Raw任务内部仍执行全字段两轮、目标日覆盖和合并，不另加两字段源请求；这里使用人工补数入口，不取消正常Raw sensor中的源端预检。请求参数保持如下：

```json
{"selector":{"repositoryLocationName":"orchestrator","repositoryName":"__repository__","pipelineName":"raw_tushare_moneyflow_ths_update_job"},"runConfigData":{},"executionMetadata":{"tags":[{"key":"dagster/partition","value":"2026-11-10"},{"key":"dagster/partition_set","value":"raw_tushare_moneyflow_ths_update_job_partition_set"}]}}
```

该对象是Launch的executionParams变量，核对__typename=LaunchRunSuccess及run.runId。只按响应和原任务实际状态跟踪；回执不明时保持暂停，按同日原运行记录人工确认，不自动重发请求。Raw失败/取消，不会接续Silver或成功清理；保留真实错误，不能以放宽25只、跳过检查或换日完成验收。

**第六步：验收本次Raw成功后的两个独立动作。**Raw连同blocking check完整SUCCESS后，Silver sensor应提交同日原Silver任务，run key仍为silver_moneyflow_ths:2026-11-10:<最终Raw SHA256>；清理sensor独立清理该Raw的分页JSON。清理只依赖Raw成功，不等待Silver成功，所以Silver失败时分页可能已经清理；收据/源Parquet/发布记录仍保留。只读核对目标任务、对应物化/check、实际文件及当次清理tick，不能为了检查再执行一次asset check或重新下载。

**第七步：单日验收全部通过后恢复正常日更。**用同一Start请求分别恢复cn_a_moneyflow_ths_trade_day_sensor及raw_tushare_moneyflow_ths_update_job_sensor，两个成功监听器保持RUNNING。读回四条状态及两个合法原生游标；已有Raw/登记游标不重置。恢复意味着原自动调度继续按20点及最近10日未成功范围工作，之后正常任务另记，不再人为扩大本次单日Raw提交数量。

#### 82.27.6 管理请求形状及只读观察

复用既有HTTP接口，不新增服务或运营参数。以下四个文档已用本机安装dagster_graphql的create_schema/validate离线验证，仅证明语法和字段符合当前schema，没有实际发送GraphQL或创建正式任务。

```graphql
query Workspace { workspaceOrError { __typename ... on Workspace { locationEntries { name loadStatus locationOrLoadError { __typename ... on RepositoryLocation { name repositories { name } } ... on PythonError { message } } } } } }
mutation Start($selector: SensorSelector!) { startSensor(sensorSelector:$selector) { __typename ... on Sensor { name sensorState { status } } ... on PythonError { message } } }
mutation Launch($executionParams: ExecutionParams!) { launchPipelineExecution(executionParams:$executionParams) { __typename ... on LaunchRunSuccess { run { runId status } } ... on PythonError { message } } }
query Run($runId:ID!) { runOrError(runId:$runId) { __typename ... on Run { runId status pipelineName } ... on PythonError { message } } }
```

Start的selector固定repositoryLocationName=orchestrator、repositoryName=__repository__，只有本节列明的sensorName变化。每次正式请求写入本任务/private/tmp中的JSON，复用原curl --data-binary @请求文件/-o响应文件方式；请求中只有以上query/variables，不含源token。HTTP客户端时限沿当前DagsterGraphQLClient默认timeout=300秒，不修改服务端期限；使用curl时对应--max-time 300。该300来自管理客户端，不能混同Raw采集300秒或当作任务排队期限。

只读观察按明确里程碑进行：暂停读回、加载读回、两个游标保存、Raw终态、Silver/清理结果、恢复开关。已有run_id用Run查询，不扫描全历史；尚未得到Silver run_id时只按原Silver job、目标日期和本次Raw成功时间有界查询最近1条，随后固定其run_id。清理tick按该sensor、本次Raw成功时间及skip_reason中的“已清理该次成功Raw运行”结果提示过滤，读取匹配的最近1条；SQL可用tick_body::jsonb ->> 'skip_reason'读取原字符串，不因JSON的Unicode转义漏掉。清理回调返回SkipReason，SDK不为该分支额外生成DagsterRunReaction，所以不要求origin_run_ids中存在Raw ID；结合本阶段唯一Raw成功、结果提示以及该run目录分页确实消失、必要文件保留核对，不误取后续无事件tick或初始化tick。若观察时尚未完成，记录当前阶段后等待原daemon/队列，继续只读同一运行，不再次启动任务或清游标；无新增常驻轮询程序。续核次数实际累计记录，不把600/30秒当完成上限，也不编造固定轮询次数/总耗时保证。

#### 82.27.7 性能、数量和恢复成本

| 项目 | 当前依据和本阶段模型 |
| --- | --- |
| 正常管理写入 | 当前快照原三个sensor停用3次+Silver旧cursor删除1次，共4次离线CLI；两个监听器启动2次+唯一Raw提交1次+恢复登记/Raw2次，共5次HTTP写请求。新清理sensor不先制造stop记录；中断后的未完成动作按真实状态计数，不机械重做全部命令 |
| 加载和本机依赖 | 4次CLI各会加载一次原代码位置，正式启动1次，实际耗时分别记录。原StartupPolicy的查询/就绪/启动单项值为10/30/40秒，沿原入口使用，不累加冒称DG整体保证；gRPC加载、原任务排队和tick等候另记。未经正式执行尚无这些步骤墙钟实测，不用阶段5的125秒或66秒替代 |
| Raw源请求 | 只有2026-11-10完整13字段两轮；无额外预检或指定股票请求。实际一轮N≤20000时成功请求为2×(floor(N/2000)+1)，最多22次；非空页总数P=2×ceil(N/2000)≤20，重试仍受原64次累计/300秒/单次30秒约束，两轮至少60秒。沿最新N=5219样本预计6次请求，不要求执行时恰好5219 |
| Raw/Silver业务SQL | 无旧目标的Raw模型11P+38（包含原Raw check），Silver首次31+正式check9=40；最终验收count两次及两个三代码样本两次=4条SQL，独立验收再读两层三代码样本=2条，合计11P+84。P=6时150，P=20时304。fixture、连接SET、管理/事件存储查询及页面读取不混算，不再运行一次全字段check/全日NULL统计 |
| 元数据查询 | 操作预检仅四sensor的单组有界读取（最多5条以发现多余身份）、活动任务分组计数、一个分区点查询、两job目标日各最多1条运行；首次两个原生cursor初始化各读最新成功事件最多1条。新Silver业务回调最多2次各1条读取，清理回调额外读取本次Raw检查1条；原生框架自身游标/判重读取按第82.23.3节单列，不冒称业务0SQL等于整个Dagster无查询 |
| 最终事件读回 | 仅本次Raw/Silver各1条物化及其原检查、两条指定sensor当前状态/本次相关tick（清理结果按skip_reason过滤）、各自原run_id/提交标识；每次有明确filter及limit，不读最近10日Silver窗口。等待/恢复次数以R记，按同一组有界读取的实际R次汇总，不把无实测的等候成本写成0 |
| 文件/空间 | 正式只发布2个同日Parquet；run目录内沿原两源候选/合并候选/Silver候选及小收据/checkpoint，候选提升前后同路径迁移不相加为备份。成功清理P个非空分页JSON，最新样本P=6；原helper拒绝超过64页文件，不扫其它run。沿4MiB验收文件、512MB/1线程/no-spill、768MiB父子进程、32MiB结果框及64KiB控制文件限制，两名单不塞入控制文件/cursor。最后读回仅目标日计数及指定样本，不扫业务历史 |
| 原始结果与时间 | 第82.26节真实只读源5219行、6请求、65.850798秒、259.875MiB及Raw333598/Silver333574字节只作同日样本。正式任务多了事件/发布/队列，正常总时间尚无实测。最终独立审计、状态等待和清理分别计时，不预填正式耗时或新空间上限 |
| Raw失败后人工重跑 | 本阶段不自动重新提交整日Raw任务，原单页暂时错误重试保持；管理员选择原Raw整日任务时是新的run_id/目录，重新进行完整两轮源请求，不能声称免费续传或继承旧源目录。已有目标时Raw为11P+42，源/重试上限不变；额外请求/SQL按每次实际累加，先保留前次成本与失败，不能清零记录掩盖重复费用 |
| Silver失败后人工重跑 | 原Silver job只读同日Raw、无源请求，新的run_id不借用旧run staging。已有目标相同/变化时新候选32/35+原check9=41/44条；无目标时仍40条。底层同operation的18/15条恢复证据按第82.24.3节适用，不把它们套为新人工job成本或另造恢复入口 |

单日正式源请求只安排一次Raw采集；出现需人工重跑的失败，先报告实际失败和已发生成本，再按管理员明确选择恢复，不在本节偷偷循环采集。管理HTTP回执不明、代码位置不可用、通用基础设施故障只按已有原生记录和人工处理，不新增补漏机制或故障注入测试。

#### 82.27.8 失败、中断与按已完成步骤继续

- 在启动DG前某条stop/旧cursor清除未完成：DG保持停止，保存已经完成的状态，后续只补未完成命令；清除后的空cursor尚未初始化时Raw继续暂停。
- 已启动但某个成功sensor未完成原生初始化：不提交Raw，不重启循环；已初始化的另一个cursor保留，只继续未完成的正常首次tick。若cursor已经合法而Raw尚未提交，直接继续单次Raw提交，不再delete。
- Raw失败/取消：不触发Silver/成功清理；保留已发布文件/checkpoint（如有）及失败分页，按真实状态停止验收，不回滚旧文件，不恢复自动Raw。重跑仍由管理员选原Raw完整日期任务。
- Raw成功但Silver失败/取消或接续未形成：保留已成功Raw，Silver仅按管理员选择手动运行原任务恢复，源请求0；不能通过重新采Raw强制重投同内容Silver。成功清理可能已完成，不把它误当Silver成功。
- 清理未完成或失败：文件/任务事实分别保留，只核对本次run的原生清理tick。已有同一helper支持幂等继续，但本阶段不直接重扫历史或自动调用helper补删；需要管理员明确选择时仍只处理该run，不开发新清理入口。
- 两任务及清理均完成、收尾核对或恢复开关中断：只读原run_id、两个名单/摘要及cursor，完成尚未完成的验收/启用；不重下来源、不重做已完成清理、不清空已推进的原生cursor。任一步有实际错误都如实记录，不能用恢复RUNNING冒称验收已完成。

记录用于继续的是原Dagster运行/物化/check/tick/cursor和原发布记录，不创建新待办表、来源字段或备用状态服务。正常执行不增加人工交错操作防御。

#### 82.27.9 正式验收、独立复核与文档退出条件

| 必须证明的结果 | 实际验收方法；不重复开发的证据 |
| --- | --- |
| 初始化顺序正确且不补旧成功事件 | Raw/登记器暂停期间，两个真实daemon初始化tick及合法保存cursor，历史Raw/Silver请求没有增加；原生首次tick行为沿安装SDK和阶段4/5正反测试 |
| 原Raw完整成功且名单保存 | 本次Raw SUCCESS，原blocking check通过且storage_id/run_id/timestamp对应本次物化；读取goldenshare/missing_record_codes和goldenshare/null_value_codes两个JsonMetadataValue。名单以本次真实源/合并结果为准，不强制复现旧5只NULL或旧5219行，不扫Silver生成缺失名单 |
| 真正自动接续Silver | 由同名sensor创建原Silver job、分区2026-11-10；原日期/最终Raw摘要run key及实际输入raw_sha256一致。两层行数/完整13字段、Raw日期字符串与Silver DATE、NULL/零负值按原正式检查及3代码样本核对；没有手动Silver代替自动验收 |
| 页面确实能查看 | 正式DG目标日Raw本次物化页面直接看到两个metadata JSON数组；Silver页面看到本次输入摘要、行数和通过检查。页面只展示已保存metadata，不建设查询页或另扫文件 |
| 成功分页清理且保留必要文件 | 该Raw对应的清理tick记录删除数量/字节；仅其两轮scope-1下page-*.json消失，receipt、源Raw/verification、发布记录及两个正式文件保留。已有17项清理边界/失败与继续证据沿用，不重跑历史清理 |
| 恢复后状态正确 | 单日全部验收后四sensor RUNNING，两个成功sensor保持各自原生cursor，登记/Raw原游标保留；没有修改其它sensor开关或旧任务/事件 |

最后由独立进程复核本次真实事件/文件：不导入阶段5 expected生成器、不再联网下载；读取两个正式文件的三个固定代码000001.SZ、000002.SZ、600000.SH最多各3行/13字段，核对日期转换、逐字段对应、实际摘要及两条原check完整关联。行数、覆盖/NULL统计沿本次原检查及前述计数和物化名单，不另跑全日字段统计。文件hash只读本次2文件，不扫历史；阶段5已证明人工NULL和合并反例，不能为了验收在正式文件制造NULL或漏行。

收尾必须分别记录：正式加载/游标切换、Raw/Silver run_id与状态、物化/check身份、两个真实名单、源请求/重试/行数/耗时/资源、正式路径/hash/字节、清理数量/字节及保留文件、四sensor终态、独立审计和全部实际管理/查询/恢复成本。有效结果只回填本节及原方案第86.20节，清理自建临时产物；不预填成功、不把之前已清理的临时SQLite当正式事实。

#### 82.27.10 本轮文档准备验证与边界

本轮只补原方案/LLD。已核对当前CLI stop/cursor/list的本机--help、实际stop/cursor实现、同一defs加载路径、已安装SDK首次原生cursor逻辑及清理条件；初稿曾选另一条autoload路径，现已纠正为与现有DG一致的python_module工作区；临时workspace通过安装SDK配置解析，不启动代码服务。纯SDK对象验证orchestrator/__repository__的三个既有selector与只读持久化身份一致。四个GraphQL文档通过当前本机schema的离线parse/validate；没有实际发送请求或运行CLI stop/cursor/start，没有创建正式/临时Dagster instance、启动gRPC/DG或触发job/sensor，没有改变正式游标/文件/开关。

依据为[Dagster CLI sensor文档](https://dagster.io/docs/api/clis/cli)、当前安装1.13.26实际实现和第82.24/82.26节适用证据；官方最新文档不代替安装版本核对。CodeGraph加当前调用引用核对用于影响面；本阶段没有新合同/API/前端/主体分层或生产源码变更。准备内容已经具体覆盖目标、共享发布范围、配置/读写、停用与首次初始化、单日任务、成本及中断后继续、正反证据和退出条件；正式执行及页面/自动投递结果仍未验收。

本轮最终独立文档复核通过：现行python_module临时workspace配置解析及三个稳定selector一致；四个GraphQL文档和Raw executionParams变量通过安装schema检查；4次CLI/5次HTTP写入、11P+84及P=6/20时150/304条SQL推导一致；10份既有生产源码摘要未变，两个原文档的历史正文前缀保持，347处本地链接目标存在、新锚点唯一、暂存区为空。原文档完整性三组和两文件差异检查通过；本任务临时审计/配置验证产物收尾清理，正式命令、源请求与状态写入均未执行，文档尚未提交。


#### 82.27.11 本次正式执行与独立审计（2026-11-15）

**正式操作与自动接续。**开工HEAD为2b3d8a1ee，记录orchestrator下819份Python源码身份；最终独立核对差异0。操作前活动任务0、11月10日分区已登记、Raw/Silver均无文件，正式Lake与staging同设备，可用空间2,818,000,199,680字节。原三个sensor保存RUNNING，Silver为旧游标，清理sensor无记录。按本节顺序执行3次原CLI stop和1次cursor --delete；读回均STOPPED，仅Silver游标清空，Raw/登记原游标与操作前相同。原入口启动DG，日志21:43:42记录启动服务、21:43:47提供webserver；依赖均复用已有服务，workspace实际为orchestrator/__repository__，没有安装、迁移、手工事件补录或其它sensor开关修改。

两个成功监听器经真实daemon初始化：Silver tick 3611881（21:46:15.654414），清理tick 3611884（21:46:16.199681），均SKIPPED/Initiating并保存合法RunStatusSensorCursor，初始record_id同为8091560，run_ids/run_requests为空；此时Raw/登记仍暂停。初始化完成后只人工提交一次原Raw的2026-11-10分区。实际结果如下，时间均为北京时间：

| 项目 | 正式事实 |
| --- | --- |
| 原Raw运行 | 84b7f777-2186-4efc-89ce-a0df4986ad5a；21:46:54.943299开始，21:48:09.637180成功，运行74.693881秒 |
| Raw物化及原检查 | 物化8091607，原raw_tushare_moneyflow_ths_file_contract_check记录1782046/SUCCEEDED；passed/blocking为真，storage_id、run_id和timestamp完整对应 |
| 自动Silver提交 | 原sensor的真实tick 3612255/SUCCESS，21:56:22.482902；仅一个run_id，无手工Silver。原run key为silver_moneyflow_ths:2026-11-10:386b310258953224176c545aa9490e96e447f78176e0d62a4c8e762fc8cf38bc，run的dagster/sensor_name对应原Silver sensor |
| Silver运行及原检查 | fc1d0476-4860-4e39-aa6e-f4ee4e8aa391；21:56:25.787820开始，21:56:30.769758成功，运行4.981938秒；物化8101540，silver_moneyflow_ths_standardization_check记录1786845/SUCCEEDED，完整绑定通过 |
| 自动接续等待 | Raw成功至Silver开始496.150640秒；沿原600秒最小评估间隔等待下一真实tick，没有修改间隔、手工评估、清游标或重复采Raw |
| 采集和资源 | 真实完整13字段两轮，共6请求、0重试，收据采集耗时68,615.958208毫秒，稳定间隔60.026415秒；收据peak_rss_bytes=368,295,936，即351.234375 MiB。没有追加两字段预检或指定代码请求 |
| 最终两层文件 | 均5,219行、完整13字段。Raw为333,598字节，SHA256=386b310258953224176c545aa9490e96e447f78176e0d62a4c8e762fc8cf38bc；Silver为333,574字节，SHA256=14d566eee6883fd039cd679f85c798d08ef31e6ed669d4131e3735adb2675c30。目录见第82.27.4节，不读取其它日期 |
| 两个Raw名单 | goldenshare/missing_record_codes为[]；goldenshare/null_value_codes为[002019.SZ,002731.SZ,300152.SZ,300490.SZ,601330.SH]。正式事件中的两值均为JsonMetadataValue；页面接口也返回两个JsonMetadataEntry，不扫描Silver生成名单 |
| 成功分页清理 | tick 3611953/SKIPPED，21:48:31.176776；skip_reason记录清理6个JSON、3,689,844字节。只核对本次Raw run目录，分页0个；receipt.json（480字节）、raw.parquet/verification.parquet（各333,598字节）、promotion-raw.json（593字节）保留。没有重扫或清理其它历史运行 |

**文件及独立审计。**主审计仅两次count及两层各一个三代码样本，最终通过实测0.181116秒。另起独立进程，从正式PG重新读取两个run、两条物化和两条检查，核对完整关联、自动提交tags及原run key；只计算本次两文件SHA，并各读取000001.SZ、000002.SZ、600000.SH三行13字段。Raw日期为VARCHAR/20261110、Silver为DATE/2026-11-10，其余字段逐项相同；输入Raw摘要等于最终Raw文件摘要。独立审计通过，实测0.316186秒，没有调用第五阶段expected生成器、重下来源或重新运行全日检查/NULL统计。

**如实保留的审计脚本错误和额外成本。**临时观察脚本首次按id取tick，未用现有selector_id/timestamp索引，触发3秒只读时限；按实际索引纠正，没有提高时限。随后保存PG时间字段时漏做类型转换，再纠正。文件审计的主、独立脚本最初都遗漏正式读取合同的hive_partitioning=false，DuckDB按trade_date目录推断日期，原VARCHAR断言因此失败；查明正式检查及Silver生产者均明确关闭该行为后，只修正临时SQL，原断言和正式代码/数据保持。失败执行共多3条业务SQL、独立PG查询6条和对同两文件的2次摘要读取；失败读回不能作通过证据。与第82.27.7节模型对账：原任务144条业务SQL为沿已验证代码推导，最终实际验收9条（正常6条＋失败3条），合计153条为推导总数，不冒称对正式任务逐条插桩的实测。连接配置、CLI/daemon及PG元数据另记，额外源请求0。

**页面验收。**浏览器工具最初两次连接均30秒超时，Codex打开请求仅返回queued，未得到页面画面。管理员首次确认Raw两个JSON可见；确认时Silver尚未生成，已明确撤回将该次回答用于Silver目视验收的做法，并在Silver实际成功后按其确切run_id再次询问。随后连接恢复，本线程已自行打开准确的2026-11-10分区：Raw页面显示84b7f777、5,219行和两个完整JSON名单；Silver页面显示fc1d0476、5,219行和386b3102开头的完整Raw摘要，Checks页显示Passed、blocking、目标分区2026-11-10、checked_row_count=5219、failed_row_count=0，并链接本次Silver run。此时两层页面验收已直接完成，管理员无需再回答第二个确认；未将旧2024-12-20分区或浏览器加载中的None视为本次结果。验收期间登记/Raw一直暂停，随后仅执行原定两次恢复请求。

**恢复、成本和结论。**22:06:42验收后开始两次原Start恢复请求，响应均为Sensor/RUNNING；22:07:19.797695正式只读读回四sensor均RUNNING，Silver和分页清理的两个原生游标均合法。Raw/登记游标在恢复前始终与开工原值一致，未重置；恢复后允许原正常评估继续推进。22:07:23.274919按原Raw job和恢复时间只取最近1条，尚无新增正常Raw运行；这是该时点事实，不禁止以后原自动日更，也不把它们算入这次唯一人工Raw验收。DG保持运行，没有重启循环、失败任务重跑或手工Silver。

显式管理共4次CLI、5次HTTP写请求；另有4次显式HTTP只读请求（workspace、Raw状态、Raw页面数据、Silver状态）。临时观察/主审计/独立审计累计68条显式PG SELECT，包括失败查询；浏览器页面查询、原生CLI/daemon内部存储调用和连接配置未插桩，不冒称包含在68条内。业务SQL按上文为9条实测验收、144条原任务模型推导；两次独立尝试对同两文件共读取4次摘要，没有扫历史。开工观察21:41:26.046343至恢复读回22:07:19.797695累计1,553.751352秒，含浏览器连接、人工确认等候、原sensor间隔及审计修正，不作为服务时限或源请求耗时；本次没有重新采源的恢复成本。

源码独立审计时819文件差异0；随后的收尾对比发现其它线程新增defs/bootstrap/daily_basic_history.py的history_cost_estimate统计依据分支，并有文档提交415065c3c。已读其真实差异和唯一调用方daily_basic_history_cli.py:120：仅历史工具的统计费用说明，未进入同花顺Raw/Silver/sensor或日更读写，未改变本次已验收链；不把它当本次开发、不回滚或并入本次文件。正式文件/事件和恢复开关均符合第82.27.9节；第六阶段单日正式验收与独立审计通过。原七资金流P5多真实交易日观察仍按原范围保留。本轮无生产源码改动、无新测试或依赖安装，变更只有本次正式状态/目标日数据及两份原文档。

**收尾。**文档完整性原三组检查和两文件git diff --check通过，未改暂存区。最后服务检查脚本最初以连字符程序名匹配，漏掉实际由-m dagster_webserver及-m dagster._daemon启动的进程；按真实命令确认PID 2979/2980及3000端口正常，DG没有中断或重启。全部有效结果已归回原文档，随后只删除本任务/private/tmp/dg-ths-stage6.k548CU，实测0.005254秒；其中仅临时请求/响应、审计脚本和观察结果，不含正式数据。没有删除收据、源Parquet、发布记录、其它线程文件或停止运行中的DG。两份结果文档随本次文档提交归档，未推送。

<a id="moneyflow-ths-daily-basic-shared-acceptance"></a>

### 82.28 新增每日指标共享代码独立隔离验收（2026-11-15）

第六阶段复审期间，工作区新增每日指标历史事件的daily_basic_events.py、daily_basic_history_cli.py及替换事件测试，尚无当时版本的完成记录，因此暂停正式启动。管理员随后要求先做该项验收。本节只复核这项共享代码，不执行第六阶段正式切换、每日指标正式历史PLAN/APPLY、Prod访问或正式事件写入。

验收依据为[每日指标扩充方案/LLD第7、32～34节](../../../docs/datasets/daily-basic-limit-status-expansion-plan-and-low-level-design-v1.md)：只处理已提升日期、K取冻结范围、旧runless检查能够替换，同日非空待完成集合只运行一次原作业检查子集，空集合不执行，部分成功按原生结果继续，明确失败停止，普通首次导入及只读路径不变。CodeGraph explore加当前调用引用核对确认仅由每日指标历史CLI/替换链消费；没有改同花顺资金流或正常日更入口。

本轮从orchestrator的现有.venv独立执行每日指标11个测试文件，**187项全部通过，22.24秒**，其中新增替换事件用例16项。覆盖22日期的真实临时18→19列文件替换与旧事件更新、同日期双检查一次run/单项剩余/空集合、PLANNED无结果续做/活动run阻断/明确失败停止、报告保存失败后的事实恢复、日期锁、CLI执行模式、受控持久化实例装配，以及现有来源、本机HTTP、检查、readiness和sensor回归。只用/private/tmp及临时SQLite/Parquet/localhost假源，正式token和DAGSTER_HOME从测试进程环境移除，不访问正式来源/实例/Lake。

另按原stock_suspend_confirmed_test_runner.py执行受保护test_run_contract_static_gates.py：15批113项全部通过，没有修改清单、运行器或断言。本轮新执行定向检查总数为187+113=300，没有将原线程的300项重复相加，也不把子断言或warning计成新增用例。三个变更文件Ruff默认规则通过。原专项第34.3节已记录的另一全仓治理文件5项存量失败保留，不因本次定向通过宣称全仓全部通过。

另起独立进程，不导入新测试或expected生成器，直接读回受控实例装配用例的持久化SQLite和3行19字段Raw：一个SUCCESS检查run（0af0cfaa-fd20-45d1-b79f-d4a981d499c5），执行计划和实际运行仅含原文件合同/来源覆盖两个检查，未选择Raw asset；两个evaluation对应物化storage_id=1，检查存储ID=5/6，目标storage_id/run_id/timestamp及分区一致。三个代码000001.SZ、201872.SZ、920964.BJ及全部19列按独立字面值核对，状态0/NULL、B股保留、旧数值/NULL/零负值正确，文件读回前后SHA一致。独立读回0.188693秒、正式访问和真实源请求均为0。

该装配用例的输入物化由夹具手工登记，不是事件APPLY生成；独立脚本最初将它误当发布输出，查询了未保存的observed_columns，并误按独立列查询运行快照。这是我的样本/存储形状判断错误，按真实夹具生产者及SQLite schema纠正了脚本，产品代码、原测试及断言均未修改。该独立读回只证明持久化装配、只检查执行、绑定与文件保真；真实事件APPLY的19字段metadata由前述22日替换用例实际执行验证，不扩大为正式PostgreSQL集成。

原线程已提交本版为c0f3913fa；本轮执行前、执行后及该提交中的三个文件SHA逐字节一致：

| 文件（相对orchestrator） | SHA256 |
| --- | --- |
| src/orchestrator/defs/bootstrap/daily_basic_events.py | 2471a4a3badc8037c5e71c8a4a4a583f0ba7db4dccf3305696aa180ef3a6a450 |
| src/orchestrator/defs/bootstrap/daily_basic_history_cli.py | 08dc722ccaf6f2d2d09d135465736cbe213347784e64d8cd5c9bc09948c1fa41 |
| tests/test_daily_basic_replacement_events.py | d3e921a5a2098a6d8f051df539581434c6d2e0d62faae494850911af37339c6e |

结论：此前标出的每日指标这项共享代码隔离验收通过，该项发布准备阻碍解除。资金流已有阶段和第82.27节执行顺序不改；本结论仅覆盖本节三文件，不替代正式执行前对随后其它工作区变化的发布范围核对，也不批准每日指标正式历史执行。本轮未修改生产源码或原测试、未触碰他人暂存区、未启动DG、未切sensor/cursor或写正式数据。本任务有效结果只归本节及原方案第86.21节，原测试/审计及所有权确认后的15个治理临时目录收尾清理。

<a id="moneyflow-ths-history-backfill-20261116"></a>

### 82.29 此前七日业务数据缺口补数（2026-11-16）

> 本节保留最初七日批次及01:13时的部分成功、部分失败记录。原四个失败日期后来已按[第82.33节](#moneyflow-ths-four-day-execution-20261116)正式补数并独立验收通过；本节中的“尚未完成”不再作为当前整日文件状态。

**目标和授权。**管理员明确要求此前业务缺口都要补好。24项历史内存峰值未记录的确认不涉及业务数据、不能免除补数；P5三日审计也不代表历史缺口已补。本步在原已上线任务上补齐已确认的7日同花顺个股资金流向Raw/Silver，不改生产代码。11月4～13日的8个SSE开市日期、七类资金流各两层共112个路径已定点stat：仅moneyflow_ths缺11月4、5、6、9、11、12、13日的14个文件；11月10日两层已有且阶段6通过，不重复采集。另六类该范围未发现缺整日文件，不把stat当作字段质量验收。

**执行起点。**7个日期都在cn_a_moneyflow_ths_trade_days登记，6个旧Raw为FAILURE，11月13日无旧任务，无现存同日Silver；四THS sensor均RUNNING。生命周期及7日最终停牌文件存在；管理操作只核存在，实际就绪和源覆盖仍由原Raw执行，不重复上游重SQL/check。Raw更新、独立Silver及成功sensor三个关键源码无额外Git差异，沿已验收阶段1～6实现、既有正式实例和单队列。原服务及两个原生游标保持，不停开关、不清游标、不注册新分区。

**具体步骤、入口和边界。**

1. 在/Users/congming/github/goldenshare/lake_console/orchestrator使用现有.venv，临时请求/响应及审计只放本任务/private/tmp。复用第82.27.6节已验证的Launch/Run GraphQL及http://127.0.0.1:3000/graphql，当前workspace仍须为orchestrator/__repository__；不加载根.env、输出凭据、安装依赖或直接创建正式instance。
2. 对固定7日期分别人工提交一次raw_tushare_moneyflow_ths_update_job。executionParams沿第82.27.5节，runConfigData={}，tags仅原dagster/partition目标日期及dagster/partition_set=raw_tushare_moneyflow_ths_update_job_partition_set。按日期保存每次LaunchRunSuccess的run_id；回执不明先核原运行，不重发；已有活动同日任务则沿原run观察，不制造重复。
3. 沿原队列运行，每次Raw保留完整13字段两轮、至少60秒稳定性、沪深目标日集合/停牌事实、源端NULL保真与严格小于25覆盖规则；新值/旧值合并规则不变，不追加两字段预检、逐股请求或放宽门槛。用户要求补齐不授权补造源端空值。
4. 每个完整成功Raw由原silver_moneyflow_ths_update_job_sensor自动接续同日Silver，仍用日期＋最终Raw摘要run key；不手动Silver代替正常自动验收，不改变600秒间隔。清理sensor独立处理各成功Raw。读回精确run/物化/check、两个JSON名单和对应目录，不扫最近10日Silver窗口。其它正常任务可按原队列执行，不取消或改优先级。
5. Raw某日失败/取消，保留原因和分页，不给该日再发整日Raw、不放宽25；其它独立日期可按本批一次授权继续。Silver失败不重采Raw强迫重投，按实际错误及原同日期Silver人工恢复规则处理。尚未成功的日期不能写已补好；不新增自动整日重试、通用补漏或恢复入口。

**数量、性能和恢复。**正常显式写请求仅7次原Raw Launch，sensor开关/游标/分区写入0；7个自动Silver及清理为原生后续。每日期源行数N≤20000、页长2000，成功请求2×(floor(N/2000)+1)≤22，7日合计≤154；仍受各日期64次总尝试、单次30秒、采集/发布300秒及768MiB原限制，不能将7×300秒说成批次完成时限。阶段6同源5219行/每日期6请求/Raw运行74.693881秒只是样本，7日预计7×6=42次成功请求，实际分别记录。排队、启动和监听等待另记；一次提交不保证何时完成。

7日均无旧目标，沿原Raw 11P+38和首次Silver40条业务SQL模型；每日期最终count/样本4条＋独立样本2条，合计11P+84。P=6时每日期150、7日1050条为推导，不冒称正式任务插桩实测。主审count/样本每日期4条、独立每日期2条；元数据按7个明确run及本次成功时间各取对应最近1条，等候次数实际累计，不编造固定查询次数/总耗时。文件只新增本批14份正式Parquet及各run的原staging，512MB/1线程/no-spill、同设备os.replace和64GiB空间门槛保持，不复制备份或调用Kopia。成功只清各自page-*.json，旧失败目录、收据、来源Parquet及发布记录不删除。

中断后按本批已保存run_id和原生记录继续观察；已成功日不重下源，已提交未终态日不重复Launch，未提交日才继续。需要新的整日Raw重跑时先保留已发生成本及原因，不能冒称旧目录分页续传。本批验收和独立审计复用原checks；只读两层实际行数、完整13字段、三个固定股票000001.SZ/000002.SZ/600000.SH样本及文件SHA，所有Parquet读取明确hive_partitioning=false。两个Raw名单逐日按本次真实结果保存；NULL合法保留，不因源尚未补值就造0或拼其它来源。

**退出条件。**7日14个原任务全部完整SUCCESS、自动来源明确、14条原check完整绑定，行数/合同/摘要及样本一致，每个成功run分页清理和必要文件保留通过，资源/请求/耗时和两个名单如实回填本节及原方案第86.22节，另起独立进程复核。若源仍缺记录/字段，逐日列实际名单与门槛结果，不把任务成功说成100%无空值。未执行前不预填成功；本步补完后才可将管理员本次要求的历史业务缺口记为已处理。

**首批失败诊断范围。**11月4、5、6日新Raw均因source_extra_codes失败，未发布。先只读已下载来源候选的日期/代码与该目标日原stock_trading_universe_ctes预期/停牌集合做计数，不新请求源。诊断明细沿本步最多3个代码样本，只对这些代码查生命周期，核对是否合法停牌、B股、上市/退市日期或源端错码；不导出整个股票池，不重复正式上游check，不放宽域检查或删除失败记录。若需要改变现行采集合同或修上游事实，先写明当前实现、真实数据与已确认口径的冲突，等待明确决定，不以补数绕过。

**本批实际结果与独立审计（截至2026-11-16 01:13，尚未全部补齐）。**固定7日各提交一次原Raw，共7个不同run_id；实际4个Raw失败、3个Raw成功。3个成功Raw均由原sensor自动接续同日Silver并成功，原生物化/检查完整关联，两个JSON名单、13字段、行数、摘要和三个固定股票样本通过。独立进程重新只读正式PG和文件核对这6个成功任务，三日全部通过；没有用人工Silver代替自动任务。

| 目标日 | Raw运行 | 自动Silver运行 | 两层行数 | 最终Raw缺记录数／失败来源缺数 | 最终Raw有NULL代码数 |
| --- | --- | --- | ---: | --- | ---: |
| 2026-11-04 | 33d40b8d-1353-4b34-b32f-9ffd8bcf2d51 FAILURE | 未创建 | 未发布 | 来源缺1 | 未生成最终名单 |
| 2026-11-05 | b4e53285-8014-4797-98c3-e34517e7ffca FAILURE | 未创建 | 未发布 | 来源缺0 | 未生成最终名单 |
| 2026-11-06 | 9f389b59-9420-4b27-a2fd-a2d3d7b5a755 FAILURE | 未创建 | 未发布 | 来源缺0 | 未生成最终名单 |
| 2026-11-09 | d4fdf424-6daf-45ef-8d2d-25fbed6bcfe9 FAILURE | 未创建 | 未发布 | 来源缺0 | 未生成最终名单 |
| 2026-11-11 | e5139579-60e9-434c-8e2d-714260d317ff SUCCESS | a2248305-149e-4648-b08b-512ca9e65225 SUCCESS | 5219 | 0 | 27 |
| 2026-11-12 | 23888f93-6518-4ad3-92c8-4578adeb6eeb SUCCESS | 761202f8-38c7-41b2-8b10-20dc892c8e16 SUCCESS | 5219 | 0 | 166 |
| 2026-11-13 | ba2f12a9-8a73-4d03-a156-d621caf095c9 SUCCESS | 14b6ff9c-4829-4313-8cbf-347160db3e89 SUCCESS | 5211 | 5 | 1472 |

11月13日缺整条的5只为301697.SZ、301707.SZ、301717.SZ、600491.SH、603580.SH，少于25，按已确认规则发布；其余两个成功日期缺整条名单为空。27、166、1472是各日“至少一个可空业务字段为NULL”的代码数，不是缺整条数；完整列表已保存各日本次Raw物化的goldenshare/null_value_codes，未从Silver反扫或造0。任务成功和恢复整日文件不能解释为这些日期已经100%无缺码、无NULL。

4个失败均为source_extra_codes：来源在每个目标日都多出688827.SH，11月4日另缺1只、其它三日缺0只。只读已下载来源候选和沪深生命周期核实，该股list_date为2026-11-10；正式股票日线对该股11月4、5、6、9日count均0，11月10日count为1。四个来源候选确实各含请求日期、代码688827.SH和名称钶锐锶，10个数值字段均非NULL，不是空壳行。当前writer读取源行trade_date并拒绝日期不符，未把其它日期改写为目标日。现行规则拒绝任何预期/合法全日停牌集合以外代码，所以按当前合同拦截、没有发布四日正式文件，也没有触发其Silver。

这是来源提前返回未上市股票与当时整日拦截规则之间的实际问题。当时曾建议仅排除生命周期明确证明目标日尚未上市的记录；管理员随后明确应统一忽略目标范围外股票，原狭窄建议撤回，已按第82.30节完成开发和隔离验收。本节保留01:13时未改代码、未重投四日的历史事实；四日当前仍未正式重跑，不从失败候选绕过原入口发布。后续四日重新采集按同源样本预计另24次请求，不能冒称复用旧目录免费续传。

**实际成本与保留。**本批7次明确Raw Launch，实际两轮来源42次请求、0重试；四个失败各6次请求也已计入，没有因为失败而抹去费用。3个成功Raw来源采集68.498951～68.916557秒，记录峰值最大376,045,568字节；失败四日来源采集67.268933～68.763207秒。原sensor和单队列照常运行，未改600秒间隔。5次观察共20条PG SELECT；最终主审12条文件SQL，独立18条PG及6条样本SQL，独立耗时0.316264秒。首轮诊断3条、四日额外代码/缺码诊断8条、单股来源/日线定点核对9条、数值NULL形态4条业务SQL，均无额外来源请求；这些是本批已明确记录项目，不冒称全部链路逐条插桩总数。

三个成功Raw的原清理tick分别3618587、3618638、3618672，合计清18个page-*.json、11,124,204字节；各自receipt.json、raw.parquet、verification.parquet、promotion-raw.json均保留且分页剩0。四个失败run按原规则保留分页和收据，不清历史失败记录。阶段6的11月10日未重复。三日成功和四日失败均回填原方案第86.22节；四日未发布、11月13日仍缺5只以及源端NULL继续如实展示，因此本次“此前缺口全部补好”的要求尚未全部完成。

<a id="moneyflow-ths-extra-code-filter"></a>

### 82.30 忽略目标日股票范围外记录（2026-11-16，开发及隔离验收完成）

**目标、范围和禁止项。**管理员已确认多余股票应忽略，不应整日失败，并要求先改LLD再开发。本节替代第82.13.2节旧额外代码阻断及第82.29节“仅过滤明确未上市”的待选建议，不新增业务待拍板项。仅改变同花顺个股资金流向moneyflow_ths的目标日范围筛选；其它六类资金流业务行为、源接口13字段/单位/HTTP参数、20点登记、严格小于25、NULL保真和两个名单、旧值合并、成功事件自动Silver、仅人工重试、成功分页清理、原请求/内存/截止点及发布规则保持。无新配置、metadata、任务、状态表、下载组件或逐代码请求；不修改Prod及跨工程字段契约。正式加载与四日重跑不在本步开发授权中。

**开工时的代码及影响面。**已用CodeGraph explore/impact及当前实现核对：源预检在source_readiness/moneyflow_ths.py:check_moneyflow_ths_source_ready直接以source_extra_codes阻断；io/moneyflow_ths_raw_merge.py:assert_moneyflow_ths_source_coverage有相同阻断；共享source_readiness/moneyflow_daily.py还比较两轮全部源行数，io/moneyflow_daily_raw_writer.py和io/moneyflow_daily_update.py比较全部来源记录；moneyflow_continuation/state.py:NativeBackend.audit同样要求两轮总行数/内容相同。因此只删两处raise不满足要求。真正THS Silver job已使用独立moneyflow_ths_silver_update，不读来源候选；build_daily_moneyflow_silver_candidate仅是现存独立来源候选转换能力，没有正式调用方，本步不把它重新接回THS任务。

**股票范围和顺序。**

1. 复用目标日生命周期/最终停牌检查及stock_trading_universe_ctes：上市日包含、退市日排除、只取沪深CNY股票。应交易集合为范围内股票减全日停牌；保留集合为应交易与合法全日停牌的并集。盘中停牌仍属于应交易。不是按执行日现存上市股票或从资金流回包反推范围。
2. 预检完整分页、校验日期/键/重复/字段及原总行数上限后，用应交易减实际源代码算缺码。范围外代码忽略，不能抵消缺码；源只返回范围外股票按原空源语义等待。source_count保留本次实际返回的唯一源记录数。合法全日停牌返回则保留、不返回不计缺；缺0～24只允许、25及以上等待。
3. 原Raw仍两轮完整字段采集，按真实回包长度决定翻页/结束页及20000行/64尝试/300秒/单次30秒/至少60秒间隔。完整源响应原字段、类型、日期、唯一键和非有限值校验不撤销，不能借范围过滤把坏日期、重复或非法数值当正常空值；本步处理合法记录中股票超范围的问题。
4. 两轮原始raw.parquet及verification.parquet保留，receipt.row_count/scope_row_counts仍是第一轮实际源行数，两份摘要分别对应各自完整来源文件。稳定性只比较两份来源在同一个保留集合内的完整13字段，额外股票增减、名称/数值修订及因此导致的全部源行数变化不再失败；保留股票增减或任一业务值变化仍source_unstable且沿原暂时源错误处理。
5. 发布前对本轮应交易覆盖执行小于25，不能靠已有Raw补足后绕过。源和旧Raw按原新非NULL优先/旧非NULL保护/漏返旧行保留合并，最终只保留目标日范围内股票；合法全日停牌保留。最终缺记录、NULL名单按最终文件生成，仍完整13字段/日期/键/行数检查和原子发布。范围外行不进入正式Raw或Silver，不新增其名单字段。
6. 历史验收分别核来源和最终文件，不再要求THS两轮完整源行数相同。来源hash和第一轮实际行数仍验证，verification仍验证完整schema/日期/主键、原上限与自身已保存hash；按同一目标日范围比较两轮保留记录。沿既有source_proof_path和发布记录，不新增来源追踪。

| 硬口径 | 实现位置及消费者 | 必须验收 |
| --- | --- | --- |
| 预检忽略范围外但缺码不抵消 | source_readiness/moneyflow_ths.py；moneyflow_update_selection既有调用不改 | 未上市、退市、B股、BJ、未知代码都不单独失败；相同总数仍能发现缺码；24/25、非法分页/日期/重复保持 |
| 目标日集合只有一份语义 | 抽取同模块moneyflow_ths_universe_sql供原loader和历史审计使用；不抽新配置或通用层 | 上市/退市边界、合法停牌及空最终停牌保持，不增加sensor原生查询或全历史窗口 |
| 来源稳定性按保留集合 | checks/moneyflow_daily.py的equality增加内部可选ts_codes；Raw builder增加内部allowed_codes，仅THS实际更新传值；完整源收据不改 | 源2行/次轮1行但保留1行可成功；范围外值变化成功；范围内任一字段/代码变化失败 |
| 下载量与比较量分开 | source_readiness/moneyflow_daily.py读取complete_round返回的比较行数，返回None时仍使用原下载行数；writer始终明确返回比较行数 | receipt真实第一轮行数、翻页offset、20000行和64尝试不能按过滤后少量值计算；其它数据集原完整比较不变 |
| Raw只发布目标范围 | io/moneyflow_daily_update.py、moneyflow_ths_raw_merge.py；删除旧extra SQL/阻断和无用suspended参数 | 合并前缺25仍阻断；合并保留旧合法行/非NULL/零负值；额外股票不在最终文件或两个名单 |
| 历史核对不误报 | moneyflow_continuation/state.py:NativeBackend.audit按共享目标日SQL取保留集合，来源与最终分开；其它分支不变 | 源2行/最终1行、两轮源数量不同均可验收；坏摘要/文件/正常股票修订仍拒绝 |
| 字段说明和消费者一致 | 仅asset_column_schemas.py的THS股票代码说明及其派生Silver说明，catalog沿原schema引用 | 13字段/类型/顺序/单位保持，去掉THS“不裁剪证券范围”的错误说明，其它六类不变 |

**性能和读写边界。**正常自动路径只预检一个原目标日；手动Raw不额外预检。源请求次数仍按每轮全部源行数N计算floor(N/2000)+1，两轮来源可分别为N1/N2，合计floor(N1/2000)+floor(N2/2000)+2，不按过滤行数估请求。原N≤20000/单页2000/64次总尝试保持；四个已下载日期各6请求只是已有样本，本步正式源新增0次。只需复用doc348、本轮已下载候选的2个代码完整13字段样本及既有生命周期证据；不再次请求Tushare或全局明细读源。

过滤及比较在原DuckDB SQL进行，Python只传已存在的有界代码集合，不逐行处理全市场业务值。保持512MB/1线程/no-spill、768MiB及4MiB文件限制，源两份/合并候选/可能的同日旧Raw文件数不增，不复制正式文件或备份。每轮complete_round增加1条保留行数count，共2条SQL；EXCEPT比较和COPY只加范围谓词，不新增语句或扩大日期。沿原模型首次Raw从11P+38变为11P+40、已有目标更新从11P+42变为11P+44；P为两轮非空页数。例如现有HTTP P=2更新样本64→66条SQL、4个原连接不变；两次Raw的原整链214→218条。它们是依实际执行语句推导，实施后核对实测，不提高上限掩盖额外工作。

历史审计每次THS Raw额外1条目标日集合SQL，读取同一份生命周期及目标日最终停牌两个已知文件，不重复其Dagster就绪检查；其它数据集0增量。SQL数不是文件打开次数或磁盘I/O。中断后沿同run原receipt/发布记录及原子提升继续，仍重新检查源文件摘要、保留范围稳定和本轮缺码；若已有完整源候选，不再花两条生成时的count或重下源。新run按原两轮重新采集。本轮临时实例/Parquet/日志、pytest basetemp、XML和独立审计全部在/private/tmp/moneyflow-ths-extra-filter.V9xZaE；不写正式PG/Lake、开关、cursor、分区或启动服务。

**测试、独立审计及退出条件。**先增加能使原source_extra_codes/整轮计数/全来源比较失败的反例再修改。针对THS源预检、Raw合并/历史审计/原生metadata、HTTP worker→Raw、原Raw/Silver定义及整链增加/迁移测试；其它五类共享候选和历史消费者定向回归，原受保护治理runner清单/断言不改。覆盖额外代码各类、合法停牌、只返回额外代码、缺24/25、额外行变化和数量差异、范围内行变动、满页全部额外仍须继续分页、非法日期/重复/字段/NaN、原NULL/旧值合并、失败保留、未增加请求及原预算。新增缓存两代码HTTP验收与现有HTTP用例一样，使用真实时钟与原worker，另花一次真实至少60秒稳定等待；不把模拟零起点时钟的deadline交给真实worker。重复键原错误metadata包含source_duplicate_key及实际样本，不假设只保存无明细的短字符串。

原tests/test_moneyflow_ths_definitions.py的旧夹具要求合并保留BJ，与本次“最终只保留目标日沪深A股”冲突；改为同时提供应保留的旧沪深代码000002.SZ和应过滤的旧BJ，独立断言三只沪深保留、BJ消失，数值/NULL/检查不变。原tests/test_moneyflow_ths_sensors.py的不稳定“新增股票”样本000003.SZ未加入其生命周期，按本次决定应忽略；为继续证明正常范围内新增必须失败，先在独立上游夹具明确声明该股属于目标日股票范围，再执行原失败/可重试断言。两处不得通过放宽产品检查或删除负向断言来消除失败。

真实边界复用此前11月4日失败源候选，最多读取000001.SZ/688827.SH两条完整业务记录；标明来源路径/run_id/日期，保留原始值，不将消费者假设当源合同。用该小样本或既有真实合同样本经真实localhost HTTP/原worker及隔离Raw job核目标范围，不使用正式token或SDK/MCP回退；其它数据变化反例明确为人工样本。结束后独立新进程不导入测试expected，核隔离文件的独立字面代码/数值/NULL、事件/检查/来源hash/第一轮实际行数与最终行数、保留稳定范围和请求量。性能实测、失败原因、CodeGraph影响面及原规则逐条对账回填本节和原方案第86.23节；通过只说明开发/隔离验收，不提前写正式四日已补齐。

#### 82.30.1 开发、测试和独立审计结果（2026-11-16）

按本节先完成原方案/LLD和代码影响面审计，再增加8个能够使原实现失败的回归（5个范围外代码预检、3个范围外行修订/增减），修复前全部按原extra/stability阻断失败。随后只改上述8个正式Python文件、5个既有测试文件，新增一个两条真实缓存源记录的JSON夹具；无新增模块、组件、配置、metadata、正式入口或跨工程改动。

源预检已删除额外代码整日阻断，Raw覆盖SQL删除旧extra计数及无用suspended参数；共享比较接受内部代码集合，Raw实际调用同时将应交易/合法全日停牌传给源比较和最终合并。共享collector区分实际下载计数与比较计数，真实第一页/结束页、限量、请求数和收据不按过滤结果改写。THS Raw及历史审计不再假设两轮全部源行数相同，仍核源文件各自hash/完整物理合同、第一轮真实行数和最后发布记录。其它五类明细的完整来源比较与计数保持，东方财富大盘独立路径未改。THS股票代码说明及派生Silver说明已与正式保留范围一致，13字段/类型/单位不变。

**实际测试。**按JUnit classname＋用例名取最后结果去重，817项普通测试全部通过：共享六类候选及历史消费者580项，THS预检/Raw合并及补齐范围用例157项，原定义/sensor 79项和原自动HTTP整链1项。原受保护stock_suspend_confirmed_test_runner.py执行15批113个不同治理方法通过，未改清单、启动器、断言或skip；总计930项独立用例通过，不将重跑或独立脚本重复相加。仅保留真实已有弃用/record_property警告，不声称全仓测试全部通过。

覆盖未上市/退市/B股/BJ/未知代码、目标日上市/退市边界、合法全日停牌返回/不返回、缺24/25、范围外全NULL记录不污染名单、只回范围外、整页2000只范围外仍继续offset=2000、实际下载20001条仍拒绝、两轮范围外行数/值变化、范围内行数/字段变化仍失败、非法日期/重复/数值、旧合法行与NULL保护和旧范围外行过滤、来源/最终行数不同的历史验收、原请求/取消/文件/内存上限。

**真实边界与性能。**本轮对11月4日旧失败run只做一条SQL、最多2代码完整13字段投影（000001.SZ、688827.SH），无新的真实来源请求。小夹具保留来源run/date/path，000001.SZ真实net_amount为1120.4400、latest为11.7400，其它字段沿真实值；不将688827.SH的合法零值解释为NULL。经真实localhost HTTP/原worker，两轮源2条→1条，最终Raw/Silver均1条，只含000001.SZ；第一轮receipt仍2条、两份来源摘要各自正确，两个JSON名单为空、原checks通过。此项重跑的两用例组共63.27秒，包含一次真实60秒稳定等待；缓存样本证明源合同和本机接入，不冒称本轮已请求远端Tushare。

原P=2已有目标HTTP验收实际2请求/2worker、4连接、66条业务SQL、61.270829秒，符合原64＋两轮各一条count。原自动预检→Raw→Silver，再人工补Raw自动Silver的完整链路123.368280秒、5次localhost HTTP/worker、两次真实60秒等待，SQL为预检2、Raw62/66、Silver40/44、两次读回各2、成功回调0，合计218，符合原214＋4。最终A保留100、B更新250、C新增300，原缺记录/NULL名单、run key/实际输入摘要及完整check关联仍通过。容量样本按20000个代码执行新范围过滤后保留20000行、NULL名单20000个；该筛选/合并/metadata记录段0.302317秒，文件101863字节、事件262034字节；40000行未过滤的合并溢出仍拒绝。该值不包括来源生成或整个任务耗时，不扩大为任意输入保证。

**独立审计。**另起工程外新进程，不导入测试模块/夹具expected或待验转换/合并函数，使用独立字面13字段/代码/数值结果。只读隔离SQLite与临时Parquet，核三种范围外变动及真实两代码共4组、8个Raw/Silver成功任务，原物化/检查run_id/storage_id/timestamp完整关联、名单/摘要/日期/全部业务值、两份来源与最终行数均正确。8条SQLite查询、16条小文件业务SQL、0.344825秒通过；无额外HTTP或正式访问。以下均为隔离测试运行，不能当成正式四日补数：

| 样本日 | 两轮完整源行数 → 最终行数 | 隔离Raw运行ID | 隔离Silver运行ID |
| --- | --- | --- | --- |
| 2026-10-08 | 4 / 4 → 3 | 84a8eeab-62db-45fa-9057-9c460ecadcca | 1237bd13-9e83-4f3e-8a66-464a38d2db41 |
| 2026-10-08 | 4 / 5 → 3 | a374d719-1119-4ec9-b6a9-b951ee94855e | 3902742e-f556-44d5-bedc-b4f7f24d6417 |
| 2026-10-08 | 4 / 3 → 3 | 32b09c8f-e8c4-452e-aa60-f8bb63088bca | 2ca918f7-b094-446d-83a3-e877f0ab1970 |
| 2026-11-04 | 2 / 1 → 1 | c932bb51-92c9-4401-956d-6d08dee71485 | 7c4ce887-eb03-436d-8e45-dd5fa883b79b |

**失败和纠正。**修复前8项失败用于证明实际旧缺陷，不计成功。首轮定向148通过/1失败，是我漏用已有HTTP用例所需本机端口权限，按正确权限再执行后通过，未改产品断言。新增测试曾将零起点模拟clock交给真实worker而得到request_budget_exceeded，另一个重复键断言误以为错误不带样本；依据真实worker时钟和当前writer/asset的原错误合同，仅纠正新测试，再跑2项全部通过。原定义/sensor回归还发现两处我漏迁移的旧夹具：BJ旧行保留、范围外新增视为不稳定，按上段已明确新业务规则迁移后整组79项通过。所有失败及耗时保留，不提升预算、不吞错或降低正常股票变化的负向断言。

**退出及范围。**本步开发与隔离验收完成，独立审计未发现剩余阻断。原文档完整性三组、13个变更Python默认Ruff、全src/tests致命规则和限定差异检查通过；CodeGraph explore/impact覆盖builder、预检/合并、共享校验和历史消费者，sync/status确认仓库索引最新。影响局限DG，未改变Prod、Web/API或前端依赖，无需人工补认接口边界。14个Python/JSON文件按orchestrator相对路径排序，将路径＋制表符＋SHA256＋换行拼接后取摘要为86fc6cb6af650338eb9c4377244f7841aaf7e9b1f276f5d77e8d8fd88b9acb12；原两个文档及其它线程既有改动分别保留。结果随本次提交归档，未推送；未执行正式代码重载、启停、job/sensor、分区/cursor/事件或正式Lake写入；11月4、5、6、9日依旧尚未正式重跑。本次/tmp产物及从本轮治理日志确认归属的15个临时目录在有效结果回填后清理，不触碰其它线程或原失败staging。

最终收尾：14个实现/测试/夹具文件摘要与上述值一致，930项最新结果无剩余失败；限定Ruff、文档完整性及空白检查通过。已实际删除本任务临时目录和从本轮日志逐一确认的15个治理临时目录，清理2.062162秒。原正式数据、失败staging、运行中的DG和其它线程文件均保留，暂存区为空，开发结果随本次提交归档，未推送。

<a id="moneyflow-ths-four-day-recovery"></a>

### 82.31 同花顺个股资金流向四日补数正式执行说明（2026-11-16，第一步准备完成，尚未正式执行）

#### 82.31.1 本次目标、授权和当前结论

管理员本轮只要求执行下一步计划中的第一步：补齐四日正式执行说明，审计DG运行状态、待加载代码和上游依赖，然后汇报。本轮只读审计与文档修改，不启动/停止/重载服务，不提交job、执行sensor/check、注册分区、写cursor/event或正式Lake，不访问Tushare。以下第2～4步为后续具体执行依据，须按相应阶段明确授权推进，不能因本节写完整便执行。

目标只有2026-11-04、11-05、11-06、11-09同花顺个股资金流向moneyflow_ths的原Raw及自动Silver，正常共4个原Raw人工提交、4个自动Silver，最多新增8份正式文件。不重采11月10～13日，不改变其它数据集、源接口13字段、原20点/小于25/NULL和旧值保护/600秒接续/人工失败处理/成功分页清理；多余股票按已提交64822ee77、第82.30节忽略。原7日批次4个失败run及42次来源请求保留，不将新的4日重跑当旧目录续传。

**第一步结论。**数据、代码和依赖准备通过，但实际DG webserver、daemon、code server均已停止，3000端口无监听。故后续第2步应为“恢复现有整套DG并核实加载”，当前不能只发reload。PG持久状态有125个sensor和2个schedule为RUNNING、另9个sensor为STOPPED；恢复daemon会恢复这些原自动化评估，并可能产生其它数据集任务。本次第一步授权不包含这一整套服务恢复，也不允许为只跑本数据集而擅自停用其它自动化、建新实例或绕过原队列。

#### 82.31.2 正式起点及上游核对

2026-11-16 10:45～11:09（上海时间）只读固定DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home、goldenshare_dagster。QueuedRunCoordinator、concurrency.runs.max_concurrent_runs=1及pool run粒度保持；两次活动任务统计均0。四日已登记在cn_a_moneyflow_ths_trade_days，无需新增分区；最新Raw仍是第82.29节的33d40b8d、b4e53285、9f389b59、d4fdf424四个FAILURE，四日没有Silver运行，两层8个目标文件均不存在。此处短ID仅便于阅读，完整ID沿第82.29节，不据短ID提交操作。

SSE交易日历逐日各一条且均is_open=true。当前silver_stock_lifecycle最新物化8056736，来自92dea638-0b26-45a6-878c-a1e877fae5da，上海11月13日，满足四个目标日新鲜度；5,923行/10字段。四日silver_stock_suspend_daily分别8、7、7、6行/4字段，物化7873555、7898336、7922953、7964257。五组共15项最新检查均SUCCEEDED/passed/blocking，storage_id/run_id/timestamp完整绑定各自最新物化；对应文件存在、字段/类型与当前asset_column_schemas一致、行数与原物化一致。没有重新执行这些检查，不以只有文件存在或数量相同替代原检查。

同一个moneyflow_ths_universe_sql只做目标日计数，未返回全市场代码明细：

| 目标交易日 | 应交易沪深A股数 | 合法全日停牌数 | 当前目标状态 |
| --- | ---: | ---: | --- |
| 2026-11-04 | 5218 | 6 | 已登记；Raw/Silver均缺文件 |
| 2026-11-05 | 5217 | 7 | 已登记；Raw/Silver均缺文件 |
| 2026-11-06 | 5218 | 6 | 已登记；Raw/Silver均缺文件 |
| 2026-11-09 | 5218 | 6 | 已登记；Raw/Silver均缺文件 |

生命周期/最终停牌取目标日含义，上市日包含、退市日排除；实际完整Raw仍执行原上游就绪及集合读取，本步不替代任务自身输入验证。旧失败run的4份小收据仍raw_candidate_ready，8份完整来源Parquet共2,675,670字节，逐份SHA与各自原receipt一致；仅核必要来源身份，不再次全字段比较或请求源。旧诊断缺码1/0/0/0、额外股票均688827.SH沿第82.29节引用，新正式结果仍以实际新请求为准。

两个正式根/Volumes/datasource/data_lake与/Volumes/datasource/data_lake_staging同设备16777244，可用空间实测2,816,235,188,224字节，高于原64GiB门槛。本机权限核对均可写，未创建写探针；受限只读进程曾返回os.access=false，不能据此判断磁盘只读，已用本机只读权限核实。正式数据仍限原raw/silver，staging仍在原根，不能使用旧湖、备份或Kopia。

四个THS sensor均保存RUNNING，两个成功事件游标为合法RunStatusSensorCursor；原登记/Raw为原schema_version=1。末次只读复核四状态和游标摘要与初审一致，本步未写入。后续不清空/覆盖游标，允许daemon正常推进，不能把正常推进误当本步篡改。

| sensor | 保存状态 | cursor字节 | 本次只读SHA256 |
| --- | --- | ---: | --- |
| cn_a_moneyflow_ths_trade_day_sensor | RUNNING | 776 | a94ae813f985e6d9922559b153227a00264bbf4fb34a0601809a4b493c4934cc |
| raw_tushare_moneyflow_ths_page_cleanup_sensor | RUNNING | 142 | 97e12f19842da5c64b623bc70ec65ef77948677c3c0e257e8342f95506412966 |
| raw_tushare_moneyflow_ths_update_job_sensor | RUNNING | 1150 | d243c7ecc3d392f97a2a8f36ab9328090664d7e1466f492e2f64bcce570cad23 |
| silver_moneyflow_ths_update_job_sensor | RUNNING | 142 | 97e12f19842da5c64b623bc70ec65ef77948677c3c0e257e8342f95506412966 |

#### 82.31.3 本次待加载代码范围和证据

64822ee77的8个实现、5个测试和1个缓存样本共14文件与提交逐字节一致，组合SHA仍86fc6cb6af650338eb9c4377244f7841aaf7e9b1f276f5d77e8d8fd88b9acb12；第82.30.1节930项及独立审计适用，本轮未重跑。CodeGraph explore及实际调用核对确认股票技术因子专业版的新上游读取只由该数据集sensor/assets调用，不进入THS采集/比较链。

相对上次阶段6归档c210c18f3，当前HEAD生产差异10份：本次8份与ab3019634的股票周/月线原日补跑2份。后两份只将源日期等于原日改为不得早于原日，并传已有expected_dates/上海实际执行日上限；其原LLD第13.10节有63项及其余周月线最终501项适用回归记录，不把这些历史结果说成本轮新跑。未修改周月线代码或执行其任务。

初审另有11份已存在的未提交源码，本次不并入、不撤销：6份其它资金流sensor只有description变化、catalog完整AST与HEAD一致；4份逻辑是股票技术因子专业版专属，具体如下。bootstrap三份沿其原LLD第22.24～22.26节已验收的超时/续跑窗口处理；readiness沿第22.35节修复Raw上游检查无分区的真实合同，对应原94项及受保护Definitions单项结果已有记录，本次只核源码、合同和直接消费者，不宣称重新运行。收尾复核又纳入下表最后两份每日指标历史导入代码，当前未提交源码合计13份。

| 当前文件（orchestrator/src/orchestrator相对） | 已核实差异 | 当前SHA256 |
| --- | --- | --- |
| defs/asset_guards/stk_factor_pro_readiness.py | 股票技术因子专业版专属逻辑 | 505f56247d25d77baa987bcc5b2ba19cbe973a87f91fee3cd7a212cce86e5487 |
| defs/bootstrap/stk_factor_pro_bootstrap_source.py | 股票技术因子专业版专属逻辑 | 20b54b845febef3d8f1cdb3e820b3ad37edd6c0e2f03a3325f268d3f4d25e117 |
| defs/bootstrap/stk_factor_pro_history.py | 股票技术因子专业版专属逻辑 | 80e1a60ad2193c9ae7b7cd33d9fa9bb759b277e50d66faad755ff84c529924f8 |
| defs/catalog/lake_assets.py | 仅格式，AST一致 | fdb42f5c93bdd0d02c1815fd0ab201231940853c544a176a4c00b1003ea1972f |
| defs/run_contracts/stk_factor_pro.py | 股票技术因子专业版专属逻辑 | bf51abaa3dc348db003de1324f828bf487059958cdf9e660cab3b69478e2209f |
| defs/sensors/moneyflow_cnt_ths_sensor.py | 仅description/说明，剔除说明后AST一致 | 5c5995af3b671093196934a218da1c45254a401a1b59cb1a3018d188bde4067a |
| defs/sensors/moneyflow_dc_sensor.py | 仅description/说明，剔除说明后AST一致 | b402b0c627dd4275e1f296ae1a97483278f83d1526dfee1733a8626c636bbe91 |
| defs/sensors/moneyflow_ind_dc_sensor.py | 仅description/说明，剔除说明后AST一致 | 57f0f234e44fdfb59867f2a5687a74bf9e860739c55d3e1d9a7812aa127b0d8c |
| defs/sensors/moneyflow_ind_ths_sensor.py | 仅description/说明，剔除说明后AST一致 | 34c3fe10fabf5996bd309931329192a35a65adf3fcc07e2d324664f276e1c12f |
| defs/sensors/moneyflow_mkt_dc_sensor.py | 仅description/说明，剔除说明后AST一致 | 3ec156a98612e6ff1cabfe231e4390e9cc4fbd5a76d01f821c8c38003834161c |
| defs/sensors/moneyflow_sensor.py | 仅description/说明，剔除说明后AST一致 | 193d0b7ab5f86799dbbca56e61daf7db9fc0a4a858bc6cfcfb5a04a55c246c36 |
| defs/bootstrap/daily_basic_events.py | 每日指标显式字段扩充，交付记录注明各字段来源 | ee1ee51551b6896e4d148661dd188759b609a1219ca0ae60e11f962f2b4db0c4 |
| defs/bootstrap/daily_basic_history.py | 每日指标显式字段扩充，保留原18字段、仅补收盘涨跌状态 | ee30f777c9919a060824b96d625ee5fd0497f23f2cceafbdd7be12350ac1c963 |

初审11份组合摘要ac9e58679e1786deb66a6a11ea4e0ca570f74b25b2ef5e4a9988042bfd0004fd保持；当前13份按仓库相对路径排序，以路径＋制表符＋SHA＋换行拼接，组合摘要59395c0d7621ad2970a8c42d1619dc625dca53e11703297482d0bf8beea7d281。合并已提交10份为本次23份发布差异，组合摘要fafe75b3d5c5d43c5345a3d636cbc7ffbcb3847029ab2d34aeec02dd80bbab11。后两份沿每日指标扩充原方案/LLD第41节，CodeGraph explore及真实调用核对只有原历史导入CLI和事件计划使用；新分支只在replace_existing显式启用，不进入同花顺链或普通日更，原专项222项隔离验收已有记录，本轮未重跑或正式执行。后续启动前核这组身份及新增变化，不因文件仍脏就认定资金流不能推进。股票技术因子专业版两sensor在PG没有持久状态记录，源码默认STOPPED，也不在125条保存RUNNING名单中；本次不启用它们或运行其manual_date/bootstrap。不能把“没有记录”误写成读到了两条STOPPED记录，启动后仅读回其有效状态。

正式入口仍orchestrator/definitions.py的load_from_defs_folder、当前dev-interface原工作区；不另建分支/worktree，不复制少数文件制造单独代码位置。DG停服期间无法核实实时workspace，不能将离线schema验证写成正式Definitions已加载；恢复后必须确认orchestrator/__repository__、原两job/两check/四sensor存在且正常加载。

#### 82.31.4 后续第2步：恢复现有DG并核对加载

所有后续命令工作目录固定/Users/congming/github/goldenshare/lake_console/orchestrator，沿现有.venv/正式DAGSTER_HOME及登录环境；不输出token或PG URL、不读仓库根.env、不安装/同步依赖、不初始化/迁移数据库。只读入口已核代码并实际执行一次：

```bash
bash /Users/congming/github/goldenshare/lake_console/bin/lake-dg-start --check-only
```

PG localhost:5432、本机CH 127.0.0.1:9000、既有Prod CH隧道127.0.0.1:19000均真实查询就绪，命令返回0且明确未启动DG/修改服务。探测只用PG标量/表存在及CH SELECT 1，不读取Prod业务表。原入口不会安装/initdb；健康依赖复用，缺失或查询不通过沿原失败逻辑报告，不擅自重建。

管理员明确批准恢复整套DG后，先刷新端口/活动任务和上述代码身份，再沿唯一入口：

```bash
bash /Users/congming/github/goldenshare/lake_console/bin/lake-dg-start
```

原入口进入.venv/bin/dg dev，启动网页和daemon；以工具原生会话保持服务，不另造nohup/后台入口。本阶段恢复会让保存RUNNING的125个sensor及2个schedule继续评估；不能承诺整套平台仅产生本次8个任务，也不取消/改优先级腾空队列。四个THS开关及全部cursor保留，不重复阶段6旧游标初始化或删除。数据生产仍按原规则，启动不直接等同四日补成。

服务恢复后用原只读Workspace查询确认orchestrator/__repository__和加载状态，再读原两job/四sensor及状态；确认新代码范围/THS正式股票范围说明已加载、无PythonError。此为恢复成功退出条件，不在本阶段提交四日Raw。若执行前服务已由管理员恢复，不重复启动，按实际workspace状态判断是否需一次原reload_repository_location('orchestrator')；该操作会重载整个代码位置，不是只刷新THS。依据当前已安装1.13.26 SDK及官方文档，成功应为WorkspaceLocationEntry内RepositoryLocation/SDK SUCCESS；PythonError、ReloadNotSupported或RepositoryLocationNotFound均失败，不能继续提交。只在已有服务上使用该分支，本轮没有调用它。

启动中断保留已就绪PG/CH/隧道及已有自动化状态；先核现有服务，不能重复启动或清库/清游标恢复。代码加载失败保留错误，不用新实例或旧湖绕过，不继续发Raw。单纯基础设施问题沿原入口及人工处置，不新增通用恢复机制。

#### 82.31.5 后续第3步：四日原Raw及自动Silver

按阶段授权，在第2步退出条件完成后，只对上述4个日期各提交一次原raw_tushare_moneyflow_ths_update_job。复用第82.27.6节原Launch GraphQL/curl入口，selector固定orchestrator/__repository__/原job，runConfigData={}，executionMetadata只有原dagster/partition=所选YYYY-MM-DD和dagster/partition_set=raw_tushare_moneyflow_ths_update_job_partition_set。不新增日期配置、代码参数、标签或来源入口。第1日模板已以本机安装schema离线校验，另三日仅替换分区值：

```json
{"executionParams":{"selector":{"repositoryLocationName":"orchestrator","repositoryName":"__repository__","pipelineName":"raw_tushare_moneyflow_ths_update_job"},"runConfigData":{},"executionMetadata":{"tags":[{"key":"dagster/partition","value":"2026-11-04"},{"key":"dagster/partition_set","value":"raw_tushare_moneyflow_ths_update_job_partition_set"}]}}}
```

正式POST仍用http://127.0.0.1:3000/graphql、Content-Type:application/json、原curl --data-binary @请求文件/-o响应文件及--max-time 300；该300是已有管理客户端时限，不是整个补数完成保证。请求/响应和只读审计只保存于该次独立/private/tmp，不保存凭据。每次成功回执固定run_id；回执不明先核原job/分区/提交时刻的原记录，不盲发第二次。同日已有活动运行则继续观察原run；已出现完整成功则复用结果，不能重采11月10～13日或修改既有失败历史。

四个Raw仍使用完整13字段两轮、真实分页与请求预算；同一目标日保留集合内稳定、小于25覆盖后合并/过滤，两个名单按实际最终Raw保存。只有原任务连同blocking check完整SUCCESS，原silver_moneyflow_ths_update_job_sensor才按日期＋最终Raw摘要自动接续原Silver，源请求0；清理sensor独立清理各成功Raw分页，不等Silver。不触发sensor preview/evaluation替代daemon，不改600秒、不手动Silver冒充正常自动验收，不新增已成功Raw欠缺循环补采。

Raw新失败/取消保留原因、已用请求和分页，不在本批自动整日重采；其它独立日期沿本批一次范围处理。Silver失败/取消保留成功Raw，按既有管理员手动同日Silver处理，不重采Raw强迫再次接续、不自动重试。中断后按已保存run_id/原生记录继续，已提交/已成功日不重复Launch；每次新的Raw仍是新的两轮请求，不宣称继承旧失败候选免费续传。

#### 82.31.6 后续第4步：原生和物理验收

仅核本次4日8个明确run：SUCCESS、自动Silver标签/run key、物化和原blocking check storage_id/run_id/timestamp完整关联；Raw两个JsonMetadataValue、最终行数/摘要、Silver实际输入Raw摘要正确。按原合同核13字段、Raw字符串日期/Silver DATE、计数及000001.SZ/000002.SZ/600000.SH最多三代码样本；若源端合法缺失其中某码，不要求硬凑三条，已存在行必须Raw/Silver对应。把688827.SH的出现数合入两层计数查询，四日正式数据应为0；其它范围行为由已通过测试和实际生产筛选承担，不重跑全日数值/NULL扫描或旧历史接续工具。

成功清理按各自run目录两轮scope-1的page-*.json消失及receipt、来源Parquet、发布记录保留核实；tick只取原清理selector及本次Raw成功之后的相关小记录，不能用一条泛化skip结果冒称四日均清理。原4个失败目录及旧收据/事件不删除。独立新进程再次只读本次文件/摘要/样本及原生身份，不导入待验转换函数生成expected。各日缺记录和NULL名单、请求/耗时/已用成本如实回填本节和原方案；有文件、任务成功不等于源端100%无缺码/NULL。只有四日8个完整成功、检查/文件/自动接续及成功清理均通过才记整日缺口恢复；实际源欠缺继续明确列出。

#### 82.31.7 数量、成本及继续时的边界

- 本次第一步：30条明确只读DG PG查询（初审27＋末次3），原check-only另1条PG标量/存在查询及2条CH SELECT 1；0个Tushare请求、0个DG GraphQL HTTP、0个job/check/sensor执行及正式写入。文件审计最终12条业务SQL；初次11条成功后有1条day保留字别名语法失败，纠正后12条重做，共24条尝试，未写数据。8份旧来源候选只核SHA、小收据至多4×64KiB，Parquet为5上游＋1日历＋8旧来源共14个固定文件；8个目标仅stat缺失，不做历史通配或全市场明细导出。
- 后续恢复入口正常一次；当前3依赖健康，原脚本复用。原StartupPolicy 10秒单次查询/30秒就绪/40秒启动不改；代码加载、队列及全平台自动化任务不假造固定总时限。若服务已恢复才走一次原reload分支，不能同时无条件重做两条路径。
- 本批4次Raw Launch，正常4个自动Silver；不额外做两字段预检。每Raw N1/N2≤20000、页长2000，无重试成功请求floor(N1/2000)+floor(N2/2000)+2≤22，四日≤88；原每Raw64总尝试/300秒/单次30秒/768MiB及至少60秒间隔不变。旧四日每次6请求，所以预计4×6=24次只是同源历史样本推导，不要求恰好原5219行；失败后的新整日请求另计，不能抹去原批已用42次。全平台其它自动化请求不在本批这些上限内。
- 当前8个正式目标均缺。每Raw为11P+40、首次Silver40，加主审2层计数/2样本4条和独立2层样本2条，共11P+86；两轮非空页P=6样本为152条/日、4日608条。这是按第82.30节已实测模型推导，不称正式全链插桩实测。已有目标的新人工Raw为11P+44，Silver沿已有41/44模型；同run已有来源时不重复生成时2条保留行数count，新run仍完整重新取。
- 最终主审按已知run状态一组1条、8份物化/检查各1条共16条、四清理结果各1条、四sensor状态一组1条，完整一次模型22条PG；追加只读观察按实际R累加。独立沿原每run状态/物化/check各一条，共8×3=24条PG。原生框架内部读取和启动正常tick另记，不说成只有这些SQL，也不把R预填0。中断复核只继续已知run和未完成项，不重下已成功源/重跑原正式check。
- 主审与独立各只对8个正式文件读摘要，既有每份4MiB合同下集合≤32MiB；行数与最多三代码样本按上述24条业务SQL总计（4日×6）处理，不称24次磁盘I/O或24只独立股票。DuckDB仍512MB/1线程/no-spill；同设备逐文件os.replace、原checkpoint和64GiB空间要求保持。run staging和正式文件不当备份重复计价，不新增来源追踪、状态表或恢复入口。

#### 82.31.8 第一步实际记录和退出状态

第一步已完成：本机PG明确transaction_read_only=on，27条初审0.174351秒、3条末次0.073964秒；末次运行状态为上海11:08:52，DG三类进程均无、3000无监听、活动任务0。原--check-only0.951秒通过PG/CH/隧道，不启动DG、不创建锁或实例。文件最终审计0.234018秒、12条SQL，五份上游合同/数量和四日日历通过、8目标仍缺、8份旧来源SHA一致；没有重新执行15项已通过检查。

静态发布审计确认本次14文件摘要与64822ee77相同，当前13份既有变化按上述分类冻结；周/月线、股票技术因子及每日指标专属证据分别回原专项核对，未做无关开发/安装或重跑已有测试。6个管理GraphQL文档（Workspace/Job/Sensor/Run/Launch/原SDK Reload）及原Launch变量通过已安装dagster/dagster-graphql/dg-cli1.13.26的离线schema验证，HTTP0。真实workspace/加载仍须留给第2步，不能用离线验证冒称服务已恢复。

临时查询第一次以day作列别名导致只读语法错误；已改target_date并保留24次尝试成本。代码清单一次因从orchestrator工作目录使用仓库根相对pathspec得到空集合而被断言中止；改为显式仓库根后初审确认已提交10＋既有11=21，收尾纳入两份每日指标并行修改后为23，未误判为无变化。这些是本次审计脚本错误，不是数据/产品缺陷，均未写正式对象。

开发准备完成后的第二遍独立进程审计通过：重新对照已取得的原生记录、文件统计和摘要，核验15项上游检查绑定、四日缺口、四sensor状态与cursor、当前23份源码及本次14文件身份，复算本节请求/查询模型，并核新增小节链接。不追加真实数据读取或正式执行。仓库文档完整性三项检查及本次两份文档diff空白检查通过；新增Lake文档链接由上述独立审计单独核实，不能把只扫描根docs/的检查扩大解释。

本轮只修改原方案及本LLD；临时审计和配置/协议验证只在/private/tmp/moneyflow-ths-preflight-0z5ueijn，有效结果已回填并于收尾清理该目录，保留原失败现场及其它任务目录。第一步数据/代码/依赖准备通过；下一步须以恢复现有整套DG、保留127项保存RUNNING自动化的真实影响为范围推进，不能直接执行原假设的单纯reload。本步没有启动/重载、手动提交、源请求或业务文件/状态写入，四日仍未补好。

<a id="moneyflow-ths-live-readiness-20261116"></a>

### 82.32 DG启动后的补数条件复核（2026-11-16，13:22～13:26）

**范围及提交。**管理员要求提交第一步文档，并告知DG已启动，核对能否进入下一步。已提交3792bb3eb，仅含本两份原文档的第一步提示及82.31/86.24节，共151行新增；同文件更早改动及其它工作区修改保留，未push。本轮随后只做只读审计，不启动/停止/reload、评估sensor、改cursor、提交job或写正式Lake；不把“看看能否推进”扩大为四日执行。

**服务和代码已加载。**正式127.0.0.1:3000/graphql真实查询返回orchestrator为LOADED、__repository__存在，无加载PythonError；加载时刻上海13:18:16.396467。7类必需daemon均healthy且无心跳错误，队列仍maxConcurrentRuns=1。原Raw和Silver均为可执行分区asset job，各自一个blocking check已注册，两个资产均为原13字段。实时字段metadata中ts_code已显示“正式数据只保留目标日上市期间沪深A股，含源返回的合法全日停牌股票”，不是只看到网页启动就判定加载成功。

本次14个实现/测试/样本文件逐字节仍等于64822ee77，组合SHA为86fc6cb6af650338eb9c4377244f7841aaf7e9b1f276f5d77e8d8fd88b9acb12；其中8个源码的最后修改均早于本次加载。82.31节的13份未提交源码身份也均未变，没有新增生产源码差异，原已提交10份及这13份的23份范围保持。继续复用930项既有测试，不冒称本轮重跑；本轮不需要额外重载。

**自动接续和队列。**四个同花顺个股sensor均有效RUNNING，最近tick均正常SKIPPED、无错误：登记和Raw当前尚未到20点，Silver与分页清理没有待处理成功事件。间隔保持登记/Raw/Silver各600秒、清理30秒；这些正常skip不阻止人工指定历史日期运行Raw。服务已正常推进部分cursor，本任务未清空或回写。股票技术因子专业版两sensor有效STOPPED，本次未启用。

13:24只读队列计数：raw_tushare_stk_factor_pro_update_job有1个STARTED，raw_index_global_update_job有1个QUEUED，同花顺个股无活动任务。其它任务是既有工作，不取消或调优先级；新补数遵守原单队列，提交后可能等待，不据此判定不能补数，也不估算无依据的等待时间。原125个sensor及2个schedule仍保存RUNNING，9个sensor保存STOPPED。

**四日起点及上游。**11月4、5、6、9日分区均存在；最新Raw仍为82.29节原四个FAILURE，无同日Silver，正式两层8份文件仍不存在。生命周期与四日最终停牌的最新物化仍为8056736/7873555/7898336/7922953/7964257，上游原运行全部SUCCESS，15项最新检查均SUCCEEDED/passed/blocking且storage_id/run_id/timestamp完整绑定。5份文件的字段/类型及5,923/8/7/7/6行与原物化一致，SSE四日各一条开市记录；同一现行SQL只输出应交易/全日停牌聚合计数，仍为5218/6、5217/7、5218/6、5218/6，没有导出代码明细。两正式根同设备16777244，13:25可用空间2,816,127,307,776字节，高于原64GiB门槛。

**结果和下一步。**具备82.31第3步四日正式补数条件；管理员自行启动已经完成第2步的服务前提，本轮补齐其只读加载验收，无需再次启动或reload。后续按阶段授权，对四个日期各提交一次原raw_tushare_moneyflow_ths_update_job，成功后由原sensor自动Silver及成功分页清理，再执行第4步验收。保留原失败现场，不重采11月10～13日。此处通过仅证明本地执行条件；本次没有请求Tushare，源端缺码/NULL及两轮稳定性仍以实际新任务为准，不能预先宣称四日已补好。

**本轮验证及开销。**一个只读GraphQL HTTP，直接DG PG31条查询（首轮10条、修正后21条，明确transaction_read_only=on），DuckDB共23条SQL尝试（首次10条成功后1条绑定错误，修正后12条成功），0新Tushare、0主动job/check/sensor执行及业务写入；GraphQL服务内部SQL未插桩，不能算入31条直接查询。成功PG复核0.126195秒，最终文件与代码核对0.567422秒，不作为整个服务或排队性能保证。独立新进程再次对照已取证据核验加载、健康、队列、上游绑定、四日缺口及原代码身份通过，不追加真实查询或扫描。文档完整性及限定diff检查随本轮收尾执行。

本次临时审计脚本有两处我写错的合同读取：把生命周期AssetKey当字符串，以及把Silver日历的trade_date误写成源端cal_date。已分别按当前对象path和实际Silver字段合同纠正后重新验证，失败查询成本计入上段；没有修改产品、测试预期或正式对象。临时文件仅位于/private/tmp/moneyflow-ths-live-readiness-xhycigwz，结果归回本节后收尾清理，不删除原失败或其它任务目录。

收尾：第二遍独立进程审计、文档完整性三组、新增章节链接及两份文档diff检查均通过；本轮临时目录已删除，原失败及其它任务目录保留。3792bb3eb只提交第一步准备内容，本节及本次最新提示为随后新增的未提交审计记录；暂存区为空，未push，未启动四日补数。

<a id="moneyflow-ths-four-day-execution-20261116"></a>

### 82.33 四日正式补数执行（2026-11-16）

管理员在82.32通过后明确要求推进并完成汇报，本轮执行82.31.5～82.31.7既定四日原Raw、自动Silver、成功清理及独立验收；不扩大至11月10～13日，不启停/重载DG、修改生产代码、状态开关、cursor或队列，不重试整日Raw。正式入口仍当前orchestrator目录、正式DAGSTER_HOME、127.0.0.1:3000/graphql的原Launch，runConfigData={}，原job及日期/partition_set两个tag不变。读写、失败/中断/继续及性能沿82.31，不另设规则。

13:32执行前刷新：工作区dev-interface，本次14文件SHA保持86fc6cb6af650338eb9c4377244f7841aaf7e9b1f276f5d77e8d8fd88b9acb12；新增每日指标提交62bfaaf2b未改变同花顺链。正式workspace已加载、必需daemon健康、单并发保持，四sensor RUNNING，四日期已登记、最新Raw仍原失败、无Silver、8正式目标均缺；挂载同设备且可写，空闲2,816,069,828,608字节。队列有一个股票技术因子专业版运行、两个全球指数Raw等待，本批按原队列提交，不干预其它任务。上游沿82.32已核证据，原Raw仍自行核输入。

本轮临时产物仅/private/tmp/moneyflow-ths-fourday-run-lvfq9jvr；原四失败目录的分页数量/字节与收据SHA已记录，验收时复核保留。四份Launch请求已按已安装1.13.26 schema离线验证，原HTTP两轮与预算不改。执行前直接只读PG5条及只读GraphQL1次，无源请求、无正式写入；后续成功回执逐一保存run_id，再按原生状态继续，不盲目重发。

13:33:50四个原Raw均已一次提交并获LaunchRunSuccess/QUEUED，等待原队列；不把提交回执当作成功验收：11月4日ee187249-e887-401b-85b7-1f298ecb7f55，11月5日2d2b9f4c-540d-4969-a235-f27a4fb02719，11月6日2b01a7bb-0300-4805-96cd-a4a121d9425f，11月9日8cf76145-3177-4048-b20b-a296c366ce42。后续仅跟踪这些run及其同日自动Silver，失败不自动重发整日Raw。

14:05四个Raw均完整SUCCESS，物化/检查完整关联；最终行数5218/5219/5219/5219，缺记录数1/0/0/0，有NULL代码数0/1/1/2。四个来源收据行数分别5219/5220/5220/5220，来源与验证SHA均与原失败run一致，不能因最终Raw行数不同就把来源收据改成最终行数。缺整条为11月4日002731.SZ；NULL名单为11月5、6日各002731.SZ，11月9日002731.SZ和601330.SH。两份名单均为当日Raw实际JSON metadata，不回扫Silver生成。四个成功清理tick3629320/3629368/3629404/3629440分别明确清6份分页，合计24份、14,791,988字节，收据/来源Parquet/发布记录保留，原失败目录未清理。

**多日期接续的实际等待。**我此前没有把此项等待说明完整。已核实当前1.13.26 RunStatusSensorDefinition在回调返回RunRequest后即结束本轮；本数据集回调每次返回一个RunRequest，所以四个Raw成功事件需四轮接续，不是一轮提交四个。Silver上次14:00评估时Raw尚未成功，14:10下一轮先接续11月4日；余下三轮仅按最小600秒间隔推导还需至少3×600=1800秒，再另计实际评估/排队/运行，不能保证14:40整点完成。此为既有SDK和600秒配置的实际行为，等待计入监听时间，不改间隔、开关、回调或人工Silver，不扩展为本轮优化。

**正式结果及独立验收完成（15:02）。**四个原Raw和四个原sensor自动Silver均完整SUCCESS，8个blocking check均通过，storage_id/run_id/timestamp及check分区逐项绑定；没有失败重发、人工Silver或额外源预检。任务末次成功为上海15:00:09.642620，15:02完成最后原生状态核对。四日的整日文件缺口已恢复；源端缺整条和字段NULL仍按下表保存，不能解释为源数据100%齐全。

| 交易日 | Raw运行（SUCCESS） | 自动Silver运行（SUCCESS） | 源端首轮行数 | 每层正式行数 | 缺整条股票数 | 有NULL股票数 |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| 2026-11-04 | ee187249-e887-401b-85b7-1f298ecb7f55 | c484992c-9ca9-45a2-9119-562355b634ca | 5219 | 5218 | 1 | 0 |
| 2026-11-05 | 2d2b9f4c-540d-4969-a235-f27a4fb02719 | 261ad7a6-78b0-4868-b6f0-8f7d3611f23a | 5220 | 5219 | 0 | 1 |
| 2026-11-06 | 2b01a7bb-0300-4805-96cd-a4a121d9425f | 0b1ea08b-bec5-4755-857d-8ff77a9a5f7b | 5220 | 5219 | 0 | 1 |
| 2026-11-09 | 8cf76145-3177-4048-b20b-a296c366ce42 | 30a2886e-7cda-49a4-ba18-cfd53732171d | 5220 | 5219 | 0 | 2 |

缺整条只有11月4日002731.SZ，1＜25；有NULL名单分别为空、002731.SZ、002731.SZ、002731.SZ及601330.SH，名称和10个可空数值字段沿原NULL口径。两份完整名单均在对应Raw物化的goldenshare/missing_record_codes与goldenshare/null_value_codes，不从Silver反扫生成，不补0、不混其它来源。每份正式文件的688827.SH计数均0，源端5220行、最终5219行正常通过；四日来源摘要与原失败候选一致，本次成功来自已确认的范围外记录过滤，没有声称源站已经修正。

| 交易日 | Raw物化／检查ID | Silver物化／检查ID | Raw SHA256 | Silver SHA256 |
| --- | --- | --- | --- | --- |
| 2026-11-04 | 8109910／1788252 | 8119800／1790699 | 40493cf053ee671478d2ab1b2b36f4e0328bb99849f84cad4262369837cee1cb | 43a54008f22653f638c9377a3196a82af790d7de963b935dd8ddd358ac24aace |
| 2026-11-05 | 8109935／1788253 | 8119825／1791820 | 4e74c292c65aa76c732f6341f3fa2e5cb636881c3fe8d793fbb3a5bfffb44676 | cd73f09df30f0f3ede45eeb6de870951d77c46c25b2e7ca13ae71396ae59d388 |
| 2026-11-06 | 8109960／1788254 | 8119850／1792861 | 6ac00277e675c9c63acefe29dd44e0d4556f0ec8a9ab5632b17eec5492344a1c | 9ef1aa27b0949b212a8b4896757ef786aae665bcce25ca1331bb2344d7de6ce7 |
| 2026-11-09 | 8109985／1788255 | 8119875／1793822 | 5c9d35f8eacb08967a0727c4d4781a0399cd15fa801a20c2ce094717f316434b | ebf9efb3868decf3f0c73c123650e490755c9e3f0d5c27934fa7eba84da5a395 |

**验收边界。**主审对8份正式文件计算SHA并按日核两层count、688827.SH出现数和000001.SZ/000002.SZ/600000.SH三代码样本，16条SQL通过；13字段、Raw YYYYMMDD VARCHAR／Silver DATE及其余业务值对应一致。每层各累计20,875行，按日分别核对，没有把跨日期行数当成独立股票数。8份正式文件合计2,675,120字节，为文件大小合计，不称实际物理读盘量。

另起独立进程，不导入writer、转换、合并或测试expected函数，使用原完整13字段的独立字面合同、已确认日期与样本规则重新读回原生记录/文件，24条PG＋8条样本SQL通过，耗时0.265166秒。原8个运行的状态、分区、物化/检查身份、自动sensor标签、日期＋最终Raw摘要run key、Silver实际输入Raw摘要、12对三代码样本、两个JsonMetadataValue、收据/来源/发布记录及旧失败现场均通过。另1条独立PG查询以清理tick游标直接关联Raw的PIPELINE_SUCCESS，4条逐一对应本次4个run，不能用泛化SKIPPED冒充清理。四次分别清6份分页，合计24份、14,791,988字节；对应receipt.json、raw.parquet、verification.parquet、promotion-raw.json保留，原四失败目录的24份分页、14,791,988字节及收据SHA均未变。

**实际成本、排队和资源。**本轮仅4次原Raw Launch POST，4个Silver由原sensor创建；本机管理HTTP为1次只读workspace＋4次Launch。新Tushare请求24次（每Raw6次）、重试0，两轮最少60秒保持，四份来源采集累计274.060946秒，来源记录最大RSS372,277,248字节，未超过原768MiB约束。此前七日批次42次请求仍保留，两个批次合计42＋24＝66次，不含11月10日、测试或其它自动任务；没有把失败请求成本抹掉。

从首个Raw创建13:33:50.216982至最后Silver结束15:00:09.642620共5179.425638秒，约86分19秒。首个Raw排队1568.537795秒；4个Raw实际各运行73.120600～75.141290秒，4个Silver各5.050165～5.304374秒。四个Silver实际创建于14:10:20.531672、14:20:21.817993、14:30:24.706161、14:40:29.124972，随后因既有股票技术因子修复任务占用单队列，直到14:59:33.669757才开始依次执行。首个Silver排队2953.138085秒，包含后三次sensor轮次，两者重叠，不相加作批次耗时；全程没有取消或提高优先级、修改600秒或增加并发。

直接只读PG共101条：执行前5＋42次观察62＋队列/中途sensor核对7＋独立清理关联1＋独立身份24＋最后时间/开关2。全部只读；原生框架内部SQL未插桩，不计入这个直接查询数。主审16及独立8条本批文件SQL合计24，主审0.266951秒；正式Raw/Silver沿82.31的608条业务SQL推导模型，不冒称正式插桩实测。为解释排队，另外只读前序运行进度、事件计数和1,352字节控制计划；一次控制Parquet的schema读取因IO Interrupted system call中止，未取明细、未重试、未据此修改本批输入或规则，该1次尝试另记。没有对其它业务数据做全量读取。

**收尾边界。**四个相关sensor末次均保存RUNNING，最近tick无错误；没有改开关/cursor、启停/reload服务、分区、生产代码或其它业务日期。11月10～13日未重采；连同82.29中此前11月11～13日的成功记录，本次已确认七日整日文件缺口均已处理，源端欠缺仍分别保留原日metadata。当前复核及执行结果随本次文档提交归档，未推送；文档/代码身份检查和临时文件清理已完成，不删除正式失败现场。

最终收尾已完成：本次14文件与64822ee77仍逐字节一致，组合SHA保持86fc6cb6af650338eb9c4377244f7841aaf7e9b1f276f5d77e8d8fd88b9acb12；复用原930项代码验收，不重复声称本轮重跑。原文档完整性三组、新增章节链接及两份文档限定diff检查通过，暂存区为空。有效结果已归入本两份原文档；已删除本轮/private/tmp/moneyflow-ths-fourday-run-lvfq9jvr（39文件、233,304字节），并确认此前同主线/private/tmp/moneyflow-closeout.Ss2VJ1的46份缓存/脚本/请求均在本轮开始前生成、无后续更新或符号链接，结果已归档后删除（2,170,643字节）。仅清理这两个已确认归属的审计临时目录；正式Lake、当前成功收据/来源/发布记录、原失败staging及其它任务目录保留。本轮只回填原方案和LLD，未新增生产代码；结果随本次提交归档，未推送。

<a id="moneyflow-ths-precheck-memory-20261117"></a>

### 82.34 同花顺两字段预检的内存检查范围（2026-11-17确认，11月18日源码及隔离验收完成）

#### 82.34.1 目标、当前依据和影响面

本节对应原方案86.27及管理员本次确认，只解决共享DG代码进程占用导致预检被误拦。原768MiB是MONEYFLOW_MAX_RSS_BYTES=768×1024×1024=805,306,368字节；不改变该值或增加配置。原方案及本LLD“父子768MiB”在完整下载任务中继续适用，两字段预检按本节改为仅本次取数子进程；不把共享代码进程总体内存治理并入本数据集。

代码依据：source_readiness/moneyflow_ths.py通过固定ts_code/trade_date投影调用call_moneyflow_source；moneyflow_transport.py已有projection判断，但_pair_rss及接受完整结果前的峰值判断仍无条件计入父进程。run_contracts/moneyflow.py的moneyflow_peak_rss_bytes读取RUSAGE_SELF，因此取得的是整个调用进程全部线程自启动以来的峰值，并非当前请求新增占用。Python官方resource文档已通过Context7核对。11月16日晚5条原生tick均memory_budget_exceeded、没有目标日Raw/Silver run；17日23:03共享代码进程RSS为7,742,406,656字节，16日具体数值及命中的两个检查点未保存，不能补造。

CodeGraph callers/impact核对预检、collect_daily_moneyflow及直接集成测试；源码补核collect_market_moneyflow。三个生产入口分别覆盖同花顺预检、六类完整日数据及东方财富大盘完整下载。没有前端/API或跨工程契约消费者。原传输和worker真实帧、正常退出、异常分类、配置/输入白名单及测试夹具已核对，不能新增取数入口或重写进程生命周期。

修改白名单：source_readiness/moneyflow_transport.py、tests/test_moneyflow_transport.py、tests/test_moneyflow_ths_http_worker.py及必要的test_moneyflow_ths_worker_performance.py断言；这两份原方案/LLD。原source_readiness、sensor、worker、768MiB常量及下载组件合同不改；其他测试可运行，不因失败放宽原业务预期。目录下其他线程已有改动逐字保留，不暂存、不提交。

#### 82.34.2 两处检查的实现、配置和读写边界

| 位置 | 两字段预检 | 完整字段下载及原其它资金流 |
| --- | --- | --- |
| 原_pair_rss私有检查 | 改为能表达本次请求的私有方法；仅查询取数子进程PID，当前RSS有效且≤768MiB | 查询调用进程及取数子进程，两者有效、合计≤768MiB |
| 完整结果/正常退出后的峰值检查 | 保留帧内取数子进程峰值0＜peak≤768MiB，不以共享父进程峰值拒绝 | 子进程峰值本身有效，且与本任务调用进程峰值合计≤768MiB |

由现有api_name=moneyflow_ths且fields恰为(ts_code,trade_date)的projection布尔值控制内部检查，不新增函数外部参数、env、Settings、数据库配置或CLI开关。取数子进程真正超限、PID/RSS不可读或帧/峰值非法仍沿原错误拒绝，已有finally负责终止、等待和关闭管道。父进程峰值只读取一次供完整下载检查与原日志复用；现有pair_peak_upper_bytes日志如继续记录，必须是真实父子峰值和，预检时允许大于768MiB，不能改填子进程峰值冒充合计或将其当作已通过的预检上限。

预检仍只读目标日期两列，页2000、每轮最多20000行、结果帧上限32MiB来自现有合同；父端仅保留当前页及有界代码集合。30秒源端期限与外层sensor截止、2秒子进程清理、取消、原字段/分页检查均保持。正式下载仍走原完整字段、两轮及父子合计检查。正式Lake/staging、Prod和Tushare请求在本轮隔离测试中均为0，不以真实下载证明修复。

#### 82.34.3 维护、失败、中断和恢复

管理员本次另行明确允许：临时暂停同花顺Raw更新sensor、等待在途Raw结束，修改和验收后恢复原开关。执行前用只读GraphQL确定code location、精确sensor和原状态，及raw_tushare_moneyflow_ths_update_job在五类活动状态中的任务；只停止这一条sensor，不改cursor或其它sensor/schedule，不取消任务。不初始化instance或迁移存储。若发现活动Raw，等其自然结束并核对；未停稳或状态不可确认不改源码。

本轮只暂停/恢复开关，不reload代码位置，不启停整套服务或提交业务任务。源码修改及隔离验收完成后，恢复原状态并读回；失败、中断也执行同一恢复，不自动补数或扩范围。父进程当前内存与历史峰值的正常变化不能触发本次预检拒绝；真实子进程超限仍拒绝并清理。测试失败只修本次代码或有独立合同依据的直接测试，不扩大预算、skip或吞异常。需要改变确认口径时先回本节讨论。

#### 82.34.4 测试和独立预期

| 硬要求 | 正向/反向及证据 |
| --- | --- |
| 共享调用进程当前RSS高不误拦 | 用原ps观察边界提供超过768MiB的父进程数值、合法子进程值；实际本机HTTP/worker返回固定两列，旧实现失败、新实现成功；不能把传输整体mock掉 |
| 共享调用进程历史峰值高不误拦 | 当前RSS正常，仅替换父进程峰值观察为大于上限；完整两字段结果能返回；旧实现因第二个检查失败 |
| 子进程真实超限仍拒绝 | 当前RSS观察和返回帧峰值分别给出等于上限、上限加1字节等独立边界；等于可接受、超过或无有效观察拒绝，两字段和完整字段均覆盖；失败后本任务自有进程已结束、管道关闭 |
| 完整下载保持父子合计 | 七类完整字段请求在父进程当前或历史峰值导致合计超限时仍拒绝；正常既有真实本机HTTP/字段/源错误/期限用例通过，不把完整字段按预检放宽 |
| 原生命周期和业务规则保持 | 回归原超时、取消、父退出、坏帧、RSS观察失败及THS原生预检→Raw→Silver隔离链路；缺失24/25、非法源日期/重复、分页和NULL沿原独立合同断言 |

关键样本复用moneyflow_ths_worker_stage05.json及既有本机HTTP构造器，固定字段与预期独立于本次内存算法。内存替身仅替代进程观察，不替代真实传输、解析或检查；使用768MiB边界和明确大于边界的人工数值，不分配7GiB。先在原代码上运行两条误拦回归保存失败，再修改生产代码并验证通过；真正超限及完整下载反例不能因提前返回绕开需要的检查点。

#### 82.34.5 正常、失败后继续和最后验收的成本

| 项目 | 本步模型及来源 |
| --- | --- |
| 正式请求/写入 | 正式源、Lake/staging、Prod、业务事件与分区写入均0；管理动作仅该Raw sensor停止、恢复及有界状态读回 |
| 正式算法 | 不新增取数进程/HTTP/文件数；预检当前RSS每次原采样仅改查一个PID，返回峰值检查仍用同一帧。日志复用同一次父峰值观察，不重复取值 |
| 新回归 | 当前RSS/历史峰值两种情形×两种请求用途；HTTP次数按实际抵达本机服务计数，当前RSS提前拒绝可能0次，结果峰值拒绝发生在已返回之后；额外子进程边界使用小帧或观察替身，不重取正式源 |
| 原回归 | 原THS三页预检为3次本机HTTP；完整5218行两轮为6次、包含原60秒等待。七表完整字段输入回归7类；超时/取消各沿具名既有窗口，不把这些样本当正式耗时保证 |
| 测试资源 | 现有orchestrator .venv，所有夹具/日志/pytest临时目录位于本任务/private/tmp，关闭pytest缓存及字节码生成；不安装、同步依赖或写仓库过程产物 |
| 失败后继续 | 每次测试尝试的实际耗时/失败原因保留；只重跑修改影响或失败用例，已通过全套不重复。失败fixture及本测试自有进程按归属清理，不碰正式失败现场 |
| 最后验收 | 汇总已保存结果及代码差异/文档检查，零业务数据查询；必要最终状态只读核对原sensor已恢复。没有当前正式环境的新代码运行或源端性能实测，不宣称加载/补数完成 |

数值均沿既有合同或上述样本步骤；开工前尚无本轮全套耗时实测，不制造固定秒数或余量，实际测试数量和成本见下节。确认当前分支dev-interface，白名单外脏文件保留；不创建分支/worktree、不提交或推送。

#### 82.34.6 实施、计划对账与隔离验收结果（2026-11-18）

本节设计先于源码修改完成。管理员明确授权临时暂停并恢复该Raw更新sensor后，11月17日23:47:30（北京时间）读取原RUNNING状态并停止，读回STOPPED，五类活动状态的Raw任务为空；没有取消任务。11月18日00:00:22恢复并读回RUNNING，sensor标识、cursor、lastRunKey与暂停前逐项一致，活动Raw任务仍为空。只执行该开关的停止/恢复及有界管理查询，没有修改其他开关、cursor、分区或事件。

源码只改[moneyflow_transport.py](../../orchestrator/src/orchestrator/defs/source_readiness/moneyflow_transport.py)：私有实时检查改名为_check_request_rss，以原projection判断决定是否查询父PID；预检只查取数子进程，完整字段仍查父子合计。接收完整帧后，子进程峰值必须在0～768MiB之间（不含0、包含上限），只有完整字段继续以父子峰值和拒绝；日志仍记录真实父子峰值和。没有改变常量、投影识别、请求、帧、生命周期、公共接口或配置。原私有名只有同模块调用与直接测试引用，已一并迁移，没有保留旧名或新增兼容入口。

| 已确认要求 | 代码与测试落点 | 本轮证据 |
| --- | --- | --- |
| 共享调用进程当前/历史用量高不误拦预检 | _check_request_rss及完整帧峰值判断；test_moneyflow_ths_http_worker.py的test_precheck_memory_excludes_shared_parent | 真实本机HTTP、真实取数子进程与解析；只替换OS内存观察。旧源码4项中2项预检失败、2项完整下载超限拒绝通过，修复后4项通过 |
| 子进程本身超限或观察无效仍拒绝；上限不放大 | test_moneyflow_transport.py的test_request_rss_checks_only_owned_processes、test_child_current_rss_over_limit_ends_request、test_returned_peak_preserves_exact_limit及原观察失败用例 | 当前RSS按ps的KiB检查；返回帧按字节检查，包含768MiB等于/超过及无效0值。错误请求仍结束并回收本次子进程 |
| 七类完整字段下载保留父进程检查 | 同文件test_all_full_field_downloads_keep_parent_limit，7类各测当前RSS及历史峰值；既有正常下载回归 | 14项超限反例通过；既有正常HTTP/字段及性能用例通过。没有将七类完整下载按预检放宽 |
| 原超时、取消、坏帧、父退出、清理及业务处理保留 | 原transport、HTTP worker、source_readiness、worker_performance、full_chain五个测试模块 | 定向32项与其余125项互不重复，共157项通过；无失败、错误、跳过。两次Raw合并及原生Silver自动接续均在临时instance和临时Lake通过 |
| 性能断言符合本次用途且日志真实 | test_moneyflow_ths_worker_performance.py的record_page_cost | 预检检查子进程峰值；完整字段仍检查父子峰值和。两者均断言日志中的合计大于子进程值，不伪造合计 |
| 范围、依赖和运维状态不扩大 | CodeGraph callers/impact及当前源码引用核验，结束时sync/status | 三个生产入口覆盖同花顺预检、六类日采集与大盘采集；没有跨工程/前端消费者。索引已同步；原sensor状态恢复。无未确认的新边界，正式常驻进程加载仍未验收 |

测试使用现有orchestrator .venv，以-B、PYTHONDONTWRITEBYTECODE=1和-p no:cacheprovider关闭仓库输出，basetemp及隔离DAGSTER_HOME均位于本任务/private/tmp。TUSHARE_TOKEN使用测试值，TUSHARE_BASE_URL设为本机不可用地址，需HTTP的用例显式连接自己的本机测试服务；没有访问正式Tushare。内存边界数值是有明确单位的人工观察，不是真实分配超限内存。小帧用例仅验证进程通信和内存拒绝，真实HTTP用例覆盖取数接入；两者均不能替代正式DG加载或真实源同步验收。

实际执行成本按已保存JUnit记录：首次旧源码回归因筛选名称错误未选中测试，0.673秒、退出码5，不计为通过；修正筛选后4项旧源码回归1.847秒，2个预检失败符合预期，2个完整下载反例通过。修改后定向32项2.548秒，其余125项288.820秒，不重复运行已通过集合。原有Dagster/Pydantic/SQLite及record_property警告保留，未skip或吞异常。此后汇总记录时一度把浮点属性当成对象，修正的只是临时结果读取方式，未修改测试或重跑测试。

性能用例本次实测（均为本机样本，不作正式源性能保证）：

| 路径 | 本轮实测 |
| --- | --- |
| 5218行两字段预检 | 3次本机HTTP，1.428秒；最大子进程峰值141,836,288字节，原日志最大父子峰值和474,988,544字节 |
| 5218行完整字段两轮 | 6次本机HTTP，65.217秒，含原60秒稳定等待；最大子进程峰值160,284,672字节，最大父子峰值和493,436,928字节 |
| 预检→两次Raw合并→自动Silver | 5次本机HTTP/5个取数子进程，123.792秒；两次稳定间隔分别60.016和60.009秒，临时Raw文件第一次合并后2行、第二次3行，名单、文件摘要及Silver触发按独立预期核对 |

上述性能来自各具名测试，已包含在125项回归耗时中，不能再次累加成整套耗时；各页峰值是该页的峰值，不将最大值相加。失败后继续仅修正上述筛选与汇总方式，没有扩大预算或范围。结束验收复用结果、白名单差异及有界sensor读回，没有全局数据读取、正式Lake/staging/Prod写入或源请求；没有修改执行入口、reload、重启或触发正式job。未安装或更新依赖，未暂存、提交或推送。

修改Python文件的ruff检查、orchestrator全src/tests的E9/F63/F7/F82检查通过；根文档完整性三组检查通过，另核对本轮Lake文档链接和显式锚点，白名单git diff --check通过。原方案和LLD既有正文（含其他任务已有差异）保留，本次只加顶部当前状态及本节/方案86.27。后续仍须独立安排正式加载并验收，再处理11月16日同花顺个股资金流向Raw与Silver缺口；本节不认定这些已完成。

2026-11-18管理员随后明确授权提交本轮修改。此次仅提交同花顺个股资金流向预检内存修正的源码、直接测试及本节新增文档和顶部状态；两份文档的其他既有差异保留在工作区。以上“未提交”描述实施结束时的状态，正式加载及11月16日补数仍不包含在此次提交中。

## 2026年11月18日同花顺个股资金流原因核验（2026-11-19，只读）

当前复用source_readiness.moneyflow_ths原门禁及字段ts_code/trade_date，后一次仅临时收集原请求已返回的代码以定位缺失，不改生产者或放宽验证。应有5,217、源5,207、missing26，阈值严格<25，Raw/Silver未执行。缺失代码为000524.SZ、001232.SZ、300214.SZ、301569.SZ、301583.SZ、301655.SZ、301660.SZ、301677.SZ、301686.SZ、301689.SZ、301699.SZ、301716.SZ、301717.SZ、301718.SZ、600405.SH、600491.SH、601091.SH、601123.SH、601369.SH、688801.SH、688806.SH、688825.SH、688827.SH、688828.SH、688836.SH、688837.SH。仅这些26股的同日日线/生命周期核验确认均有正成交量/成交额、18日已上市且未退市，全日停牌已由原门禁排除；不能以可能停牌或刚上市猜测认定正常。源集合另有16个应有集合外代码（其中7全日停牌），所以5,217-5,207=10不能用作缺失数。门禁/物理数据/任务状态分开：目前是源未满足既有覆盖条件，并非已提交任务失败，Tushare内部原因尚未披露。只读代码投影、同日26股证据及计数外无历史行情读取、正式任务或文件写入；无需代码修改/新增测试。

**2026-11-19 03:38:11末次源复核。** 仅按18日原代码投影门禁复查，仍为expected5,217/source5,207/missing26，ready=false、reason=source_missing_codes，未满足严格<25。未修改源门槛或启动Raw/Silver正式任务；此前仅针对缺失26股的真实成交/生命周期证据仍保留，不把总行数差10误作缺码数。


## 83. 2026年11月16—19日同花顺个股资金流向补齐LLD（2026-11-21）

### 83.1 目标、授权和当前代码依据

本步对应原方案第87节，管理员明确要求补16—19日、Raw成功再接Silver，20日等源端。本次纯正式执行，不修改生产代码、公式、13字段合同、对象范围、分区、768MiB内存限制、缺失少于25只、两轮稳定等待、sensor开关/cursor/600秒间隔或全局单任务队列。

已核对原jobs/moneyflow_ths.py两个独立job及原blocking check选择、assets/moneyflow_ths.py两个入口、io/moneyflow_daily_update.py::update_daily_moneyflow_raw、io/moneyflow_daily_raw_writer.py和source_readiness/moneyflow_daily.py完整两轮下载、io/moneyflow_ths_silver_update.py同日Raw生产Silver，以及sensors/moneyflow_ths_sensor.py原成功监听器。Raw原入口人工选择历史日不受20点窗口限制；THS不调用旧数量基线分支。原共享候选、逐文件发布及锁继续使用，不新增执行入口或数据状态表。

复用本会话源审计及最近15个开市日物理审计：截至21日09:49，16—20日Raw/Silver均缺文件、对应原任务为空；截至10:04，16—19日源代码覆盖已齐，20日缺50。实际写入前只刷新目标四日原任务/文件及正式队列与挂载身份，不再重复请求两字段源、不重读13日前资金流明细。四日当前目标源返回5218、应有5217、缺失0，后续完整字段仍由原job独立验收，来源变化按原合同处理。

### 83.2 精确入口和逐日顺序

工作目录固定/Users/congming/github/goldenshare/lake_console/orchestrator，正式DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home；使用现有http://127.0.0.1:3000/graphql、orchestrator/__repository__，不启动或重启服务。逐日依次取2026-11-16、2026-11-17、2026-11-18、2026-11-19，原任务配置均为{}，保留完整原job/check selection。

| 顺序 | 原job与分区 | 前提及处理 |
| --- | --- | --- |
| 每日Raw | raw_tushare_moneyflow_ths_update_job，dagster/partition=该日 | 先查同日原job；已有任务跟踪或复用成功结果，无任务才经原队列提交一次 |
| 每日Silver | silver_moneyflow_ths_update_job，同一分区 | 必须先确认Raw完整SUCCESS、目标物化和关联原检查通过；先查原监听器是否已经提交，如有则跟踪，否则人工提交原job一次；Silver成功及关联检查通过后才进入下一日 |

GraphQL沿原第82.33节已核实的launchRun(executionParams)，selector仅使用上述location/repository/job，runConfigData={}，executionMetadata.tags包含目标分区。人工Raw沿现有build_repair_attempt_run_key，subject=raw_tushare_moneyflow_ths、repair_scope_id=业务日、attempt=1、attempt_scope=2026-11-21；若发现该身份已使用，先核对原运行，不另换标识。Silver沿原build_asset_update_run_key(subject="silver_moneyflow_ths", unit_id=业务日+":"+实际Raw的goldenshare/file_sha256)。不把原Raw运行ID加入标识，不伪写sensor标签或cursor。请求/响应和临时验收仅存/private/tmp/dg-moneyflow-ths-recovery-20261116-19-20261121。

每次人工提交完整命令为：

```bash
curl --fail-with-body -sS http://127.0.0.1:3000/graphql --max-time 25 -H 'Content-Type: application/json' --data-binary @/private/tmp/dg-moneyflow-ths-recovery-20261116-19-20261121/<日期>-<raw或silver>.launch.json --output /private/tmp/dg-moneyflow-ths-recovery-20261116-19-20261121/<日期>-<raw或silver>.launch-response.json
```

只提交缺少的原任务，不本地in-process执行、不直接调用writer、不补报事件或新增分区。Raw成功监听器及原分页清理监听器继续原运行；清理本身不作为业务数据完成证明。本次不提交20日任务，原sensor状态和源覆盖门槛保持。

### 83.3 读写与性能预算

每Raw使用原目标日沪深人民币股票生命周期筛选和最终全日停牌事实，先确认原上游交付，再按原接口完整13字段、2000行分页独立下载两轮，两轮至少间隔60秒。刚测每日期5218条，故正常每轮ceil(5218/2000)=3页，每日期2×3=6次、四日24次请求；异常重试仍受原每任务64次请求及300秒总预算，不提高任何限值。按来源不变估算，两轮四日累计返回2×4×5218=41744条源记录；这不是独立股票数，也不是最终写入行数保证。

预计每层四份按日文件，各层4×5218=20872行；无旧目标文件时只处理这八份新文件。Silver只读取同日正式Raw，原流程做日期标准化和逐字段对账，不再次请求Tushare或读取其他日期资金流文件。Raw两个名单由最终Raw计算、作为JSON metadata保存；Silver记录真实Raw摘要。正式文件按原路径raw/tushare/moneyflow_ths/trade_date=<日期>/part-000.parquet和silver/moneyflow/moneyflow_ths/trade_date=<日期>/part-000.parquet；业务staging按原run目录，候选及目标同文件系统原子提升，不创建备份或调用Kopia。

先只读确认正式根与staging存在、同设备、可访问和当前剩余空间，记录实际值；不写探测文件、不按旧样本设空间余量。原512MB/单线程DuckDB、768MiB任务父子内存规则保持，管理员未要求本步做额外内存调查。正常四次原60秒稳定等待串行合计至少240秒；第82.33节同实现样本Raw每次73—75秒、Silver约5秒，仅为既有实测参考，队列和原监听器等待不计作单次取数耗时，也不承诺固定完成时间。采用人工Silver前先排除已有运行，可避免为等待下一次600秒tick而重复提交。

失败/中断保留正式成功文件、原运行、原失败现场及业务staging，停止本批后续人工提交，不自动重发。重跑前只核对未完成步骤原run、来源/收据与目标；Raw再执行仍承担该日同样两轮下载和候选/检查，Silver再执行仅承担该日Raw和候选/检查，成功步骤不重做。本次没有新业务状态持久化、源预检循环、全历史读取或检查任务。

### 83.4 验收和收尾

每步成功时只读取该精确run的终态、目标日物化及原check，核对asset、partition以及targetMaterialization的storage_id/run_id/timestamp；任一不符不得推进。记录原Raw元数据的请求/重试数、来源和最终行数、missing_record_codes/null_value_codes；原Silver的raw_sha256必须对应本次Raw的最终file_sha256。缺失名单和字段NULL按实际保存，不因代码覆盖缺失0就提前声称所有字段齐全。

最后对八份目标文件各做一次集合式代码/日期计数及前后stat，观察Raw日期YYYYMMDD、Silver DATE、每层各日实际行数和日期一致；不重新请求源、全量逐字段比对、额外check或资金流计算。日期和主键合同由原生产检查及本次物理计数分别证明，原检查不因最终验收重复执行。四日全部通过才能宣布本批补齐；20日不纳入通过项。运行中的查询只跟踪本批精确run，不重复深查已通过的步骤；结果回填本节及原方案第87节，必要小型证据保存于本任务/private/tmp目录，不新增工程内过程报告。本步不提交Git。


### 83.5 正式结果与独立有界验收（2026-11-21，10:28）

前置只读核对时间10:16:37：四日八份目标文件均缺失，两个原job在四日均无运行，专属分区均已登记，队列无活动样本；正式根及staging同设备且可访问，当前可用空间2748573933568字节，仅作为当时实测，不设新余量。此后只经第83.2节原入口提交八个任务，没有重启、reload、修改sensor/cursor或安装依赖。

| 日期 | Raw开始—结束（21日，北京时间） | Silver开始—结束（21日，北京时间） | 各层行数 | 原检查 |
| --- | --- | --- | ---: | --- |
| 2026-11-16 | 10:16:59—10:18:12 | 10:19:00—10:19:05 | 5218 | 两项均通过且关联本次物化 |
| 2026-11-17 | 10:19:47—10:21:01 | 10:21:40—10:21:45 | 5218 | 两项均通过且关联本次物化 |
| 2026-11-18 | 10:22:25—10:23:40 | 10:24:27—10:24:32 | 5218 | 两项均通过且关联本次物化 |
| 2026-11-19 | 10:25:23—10:26:37 | 10:27:10—10:27:15 | 5218 | 两项均通过且关联本次物化 |

八个完整run ID见原方案第87.1节及acceptance.json。实际Raw物化存储编号依次为8296152、8296284、8296340、8296396，Silver为8296218、8296312、8296368、8296424。每步均核对完整SUCCESS、同日asset/partition及check目标storage_id/run_id/timestamp；八项原检查通过，未重新执行检查。四份Raw的missing_record_codes与null_value_codes均为空JSON数组。四个Silver均在Raw成功及检查通过后提交，goldenshare/raw_sha256分别等于本次同日Raw的goldenshare/file_sha256，提交标识保持原日期加Raw摘要。

本次为人工逐日接续，不把八个运行写成自动触发证据。最终两次按原job及四日/20日过滤的运行列表查询，确认各层四个SUCCESS且run ID与已验收集合完全一致、无重复或20日运行。原监听器保持原设置；本次没有等待或改造600秒监听规则。当前完整源端代码已齐及完整13字段生产验收均成功，不依靠此前内存拦截记录判断本次结果。

最终物理验收10:27:50完成：只用既有DuckDB、两次按层集合查询读取八份文件的ts_code/trade_date，核对各日行数、代码/日期键和代码数均5218，Raw文件内日期为YYYYMMDD，Silver文件内日期为DATE；逐文件前后stat稳定。不重新计算字段、不重新请求源、不额外计算文件SHA、不重复扫描历史。原Silver逐字段对账check已经通过，物理计数只证明本次八份目标文件的日期和记录，不替代全部源端质量。

四次Raw各6次请求、重试均0，合计24次；实际两轮间隔依次60.038456708、60.029216168、60.049031750、60.060634959秒。Raw原生耗时依次73.758396、74.313311、74.552060、73.830132秒，Silver依次5.126135、5.197059、5.181873、5.120988秒。文件压缩大小按日期分别为Raw/Silver：336070/336046、333997/333973、333038/333014、333677/333653字节，合计2673468字节，不冒称实际IO或内存用量。全部步骤一次成功，没有整日重跑或中断续跑开销。

已对照本步硬口径：四个批准日期及原job/原检查落在真实运行；Raw先成功再Silver由逐步原生记录和输入摘要证明；原门槛/内存/两轮/字段/单位保持由未修改生产代码、原下载元数据及检查证明；20日未执行由最终运行清单证明；最终验收只读取目标文件，未扩成全历史或全目录审计。此前源端缺50的结论仍限前次10:04观测，本次未再请求20日。

全部有效证据合并保存于/private/tmp/dg-moneyflow-ths-recovery-20261116-19-20261121/acceptance.json，包含前置状态、八个原生运行/物化与检查绑定、metadata名单及摘要、物理结果、请求计数和最终运行清单。原正式事件、日志及业务staging不清理；临时请求、响应、状态副本和执行辅助脚本在结果归档后删除。本轮仅新增原方案第87节及本节执行记录，随本次提交归档。

<a id="moneyflow-ths-nov20-25-recovery"></a>

## 84. 2026年11月20、23、24、25日同花顺个股资金流向补齐LLD（2026-11-26）

### 84.1 范围与执行前检查

本批按原方案第88节和管理员本轮授权，仅补2026-11-20、2026-11-23、2026-11-24、2026-11-25。11月26日17:02的代码投影核对分别缺0、2、3、20只，按原规则缺码少于25只可进入生产任务。两字段的检查用于判定能否推进；正式任务按当前代码重新验证完整源数据。执行前确认在线code location、原两任务及原检查、四个专属分区、队列现状、目标任务与文件冲突，以及正式Lake与staging同设备且可写。空间使用实测，不新增硬限制。不重复做源两字段探测或全历史审计。

### 84.2 正式入口和写入顺序

复用第83.2节。工作目录 `/Users/congming/github/goldenshare/lake_console/orchestrator`，正式 `DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`，HTTP接口 `http://127.0.0.1:3000/graphql` 的 `orchestrator/__repository__`。`jobs/moneyflow_ths.py` 原两个job均按本资产及其原blocking check定义选择。保持 `runConfigData={}`，按正式分区提交 `raw_tushare_moneyflow_ths_update_job`。该日期Raw已完整SUCCESS且物化及关联检查通过后，查同日 `silver_moneyflow_ths_update_job`，已有成功监听器提交时跟踪已有任务，暂无时人工经同一队列接续。任一次人工提交前再按原job、日期去重。Raw用原 `build_repair_attempt_run_key`，以该业务日、`attempt=1`、本次执行日2026-11-26为身份。Silver沿原 `build_asset_update_run_key`，以业务日与本次Raw的 `goldenshare/file_sha256` 为身份。运行终态与回执有歧义时按同日原job查询，避免重发。两层及验收通过后才进入下一日。

人工提交使用原 `launchPipelineExecution`，请求和响应文件均放本次 `/private/tmp` 目录。每个原job的完整命令如下，其中 `<日期>` 和 `<层>` 替换为本节所列业务日及 `raw` 或 `silver`：

```bash
/usr/bin/curl --fail-with-body -sS http://127.0.0.1:3000/graphql --max-time 25 -H 'Content-Type: application/json' --data-binary @/private/tmp/dg-moneyflow-ths-recovery-20261126.aNArdI/<日期>-<层>.launch.json --output /private/tmp/dg-moneyflow-ths-recovery-20261126.aNArdI/<日期>-<层>.launch-response.json
```

`io/moneyflow_daily_update.py` 读取当日生命周期、最终全日停牌事实、完整Tushare源数据和目标状态。原候选、逐文件checkpoint及锁继续使用。Silver沿 `io/moneyflow_ths_silver_update.py` 仅消费这份同日Raw。正式目标为 `/Volumes/datasource/data_lake/{raw/tushare,silver/moneyflow}/moneyflow_ths/trade_date=<日期>/part-000.parquet`，原业务staging为 `/Volumes/datasource/data_lake_staging/moneyflow/<run_id>/moneyflow_ths/<日期>`。候选完整校验后同文件系统逐文件原子提升，原Dagster任务、物化和检查正常登记。其他分区、开关、游标、代码位置、配置、Prod、数据库业务表和技术指标不在本次执行范围。

### 84.3 成本、失败与验收

按17:02实读的5,220、5,217、5,216、5,199个源股票代码估算，原2000行分页每轮3页、每次Raw正常两轮6次、四日共24次请求。按来源不变，两轮累计返回41,704条按日记录，两层各产出4份文件、每层预计20,852行。实际行数及缺码由正式运行记录。原每Raw累计64次请求、300秒总采集预算、至少60秒两轮间隔、512MB DuckDB单线程及768MiB任务内存约束继续生效。四次稳定等待串行合计至少240秒。第83.5节同链路Raw约74秒/日、Silver约5秒/日仅供观测参考，实际排队另计。Silver无源请求。末次对账读取八份目标文件的日期、代码及行数，读回八条物化和其对应的检查记录，按日期核对输入与输出摘要。期间状态查询固定本批job、partition或run ID；查找日志限本次失败run。

遇到正式任务失败、取消、检查未通过或读回不一致，保留本次运行、正式成功文件、收据和staging，后续日期暂缓。续跑先复用已验收的日期和层，重新提交Raw时仍要付出同日期完整两轮、等待和检查，重新提交Silver只读同日Raw并执行本层候选和检查。HTTP回执不明先按任务与日期核对。每层验收要求原job SUCCESS、原blocking check通过且准确对应本次同日物化，正式文件日期一致、代码键唯一、行数和物化一致。Silver记录的 `goldenshare/raw_sha256` 对应同日已验收Raw。报告按实际记录Raw的缺码和字段NULL两个名单，以及源请求次数。复用原任务内的检查，不额外触发检查任务。四日全部通过才关闭该批，执行结果回填本节和原方案第88节。临时验收证据仅保存在本次 `/private/tmp` 目录。

### 84.4 正式结果

17:09:32确认四日专属分区均已登记、DG原队列没有活动任务、八份正式文件和对应任务都不存在。Lake、staging可读写且位于同一设备，实测可用空间2,714,682,036,224字节。code location处于LOADED，两原job在线。11月26日按下表的北京时间顺序执行，一天两层验收后推进下一天。

| 交易日 | Raw运行时间 | Silver运行时间 | 各层行数 | Raw缺码 | Raw字段空值代码数 |
| --- | --- | --- | ---: | ---: | ---: |
| 2026-11-20 | 17:09:56–17:11:11 | 17:11:43–17:11:49 | 5,220 | 0 | 0 |
| 2026-11-23 | 17:12:18–17:13:34 | 17:14:05–17:14:11 | 5,217 | 2 | 0 |
| 2026-11-24 | 17:14:41–17:15:58 | 17:16:29–17:16:35 | 5,216 | 3 | 0 |
| 2026-11-25 | 17:17:06–17:18:21 | 17:18:53–17:18:58 | 5,199 | 20 | 0 |

| 交易日 | Raw运行ID | Silver运行ID | Raw物化／检查存储编号 | Silver物化／检查存储编号 |
| --- | --- | --- | --- | --- |
| 2026-11-20 | `63fe7ae8-815c-4517-b144-5db0d5a15b78` | `861b1a31-f59a-4de6-b245-73787f2dbc09` | 8421332／8421341 | 8421360／8421369 |
| 2026-11-23 | `12a2419d-735a-4438-aad1-067bff60dfe6` | `d144b07d-91fd-4e0f-a295-a59fbdb66d10` | 8421388／8421397 | 8421416／8421425 |
| 2026-11-24 | `8b95f69d-6ea9-4877-95dc-b43b98907d86` | `34891452-7ba1-4243-b7ad-b13c8ed3430f` | 8421460／8421469 | 8421628／8421637 |
| 2026-11-25 | `2ce176fb-1745-4386-9daf-19af51f17bf3` | `129b3cb5-cec0-40ed-8385-0fb998290f7f` | 8421720／8421729 | 8421848／8421857 |

八次原job均经原队列人工提交。四次Raw各6次源请求、0次重试，共24次，实际运行约75–77秒/日，Silver约5秒/日。逐层确认运行SUCCESS、原blocking check通过且对应本次分区物化、实际Parquet当日日期与行数正确且代码唯一、读前读后文件身份一致。原Silver逐字段对账通过且记录的Raw输入摘要与本次Raw最终摘要一致。实际八份文件共2,658,566压缩字节。17:19:22复查四日八个原运行均无重复，实际目标文件均在。缺码完整名单、原物化摘要、前置与最终证据位于本节的 `acceptance.json`。未修改代码、阈值及现行任务配置，本节和原方案记录本次结果。

<a id="moneyflow-ths-nov26-recovery"></a>

## 85. 2026年11月26日同花顺个股资金流向补齐LLD（2026-11-27）

### 85.1 范围与正式入口

按原方案第89节，仅处理 `2026-11-26` 专属分区，复用第83.2–83.4节及第84节已验收的两个原任务、原blocking check和原队列。当前正式DG为 `orchestrator/__repository__`，`DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`。执行目录为 `/Users/congming/github/goldenshare/lake_console/orchestrator`。用 `moneyflow_continuation.plan.request_for` 生成现有 `launchRun(executionParams)` 请求，配置为 `{}`。Raw任务 `raw_tushare_moneyflow_ths_update_job` 使用业务日11月26日、执行日11月27日及attempt 1的原修复run key。Silver任务 `silver_moneyflow_ths_update_job` 使用业务日及已验收Raw的文件摘要作为run key。提交前确认分区已登记、目标层的文件和原任务、同资产在途任务与正式Lake/staging同设备且可用。有同日任务时读其原记录并跟踪。Raw成功且检查绑定本次同日物化后，优先跟踪原成功监听器接续的Silver，按同日重查后才允许人工接续。

```bash
cd /Users/congming/github/goldenshare/lake_console/orchestrator
/usr/bin/curl --fail-with-body -sS http://127.0.0.1:3000/graphql --max-time 25 -H 'Content-Type: application/json' --data-binary @/private/tmp/dg-moneyflow-ths-20261126-run.ahz58A/raw.launch.json --output /private/tmp/dg-moneyflow-ths-20261126-run.ahz58A/raw.launch-response.json
```

需人工接续Silver时，沿同一命令把两处 `raw.launch` 替换为 `silver.launch`。沿当前writer读取当日沪深股票生命周期及最终全日停牌事实，由原任务读取完整13字段，以原staging候选校验、checkpoint和单文件原子替换发布。正式目标只有 `/Volumes/datasource/data_lake/raw/tushare/moneyflow_ths/trade_date=2026-11-26/part-000.parquet` 和 `/Volumes/datasource/data_lake/silver/moneyflow/moneyflow_ths/trade_date=2026-11-26/part-000.parquet`。正式记录随原任务写入。提交范围限定同日分区，沿用现有配置、sensor、cursor、代码位置和数据门槛。

### 85.2 成本、中断和验收

按22:14 Tushare的5,217只估算，原2000行分页每轮3页，两轮预计6次请求和累计10,434条返回记录，若来源不变，两层各发布1份预计5,217行。沿用原至少60秒两轮间隔、累计64次请求与300秒采集预算及现行内存限制。Silver读取同日Raw，不请求源。第84.4节同实现的Raw实测75–77秒、Silver约5秒，可作为运行观察参考，排队与sensor等待单列。终态验收只读取两个目标文件的代码、日期和行数以及原任务、物化、检查和摘要。

提交回执不明先按原任务、分区和run key核对，禁止盲目重发。失败、取消或验收不符时保留原运行、正式成功文件和相关staging，按原恢复流程处理。若后续续跑，已验收层直接复用，Raw未完成需重新承担该日两轮完整下载，Silver未完成只承担同日Raw读回和本层原检查。两层均须为SUCCESS，检查通过并与本次物化关联，文件日期一致、代码唯一且行数等于物化计数，Silver记录的输入摘要须等于同日Raw摘要。最终记录实际源请求、缺码与字段空值，以及两层物理证据。

### 85.3 正式执行及验收（2026-11-27）

提交前确认专属分区已登记、正式代码位置已加载、两个原job及其检查存在、同日无任务和文件。Lake与staging设备号同为16777244，可用空间实测2,714,015,191,040字节。Raw经原队列提交，排队约105秒，实际运行78.5秒，源请求6次、重试0次。Raw通过后，同日Silver尚无任务，随后经原队列人工提交，实际运行约7秒。

| 层 | 运行ID | 北京时间结束 | 物化存储编号 | 日期核验及行数 |
| --- | --- | --- | --- | --- |
| Raw | `f24cfd26-7594-4eab-b79c-e7b78085dd15` | 22:21:03 | 8433318 | 字符串 `20261126`，5,217行 |
| Silver | `8768a60e-8dd4-4411-aefa-59b57ea5b3fd` | 22:22:15 | 8433346 | DATE `2026-11-26`，5,217行 |

22:22:35再次查得两层各一条SUCCESS，原检查通过且对应同日物化。两份文件各有5,217个唯一代码，各自文件摘要与物化一致，Silver记录的输入摘要与Raw一致。两层实际共661,562压缩字节。Raw物化记录缺码为 `002570.SZ`、`300602.SZ`、`600301.SH`、`601515.SH`，字段空值代码为0只。两层更新sensor均仍为运行状态。验收证据保存于 `/private/tmp/dg-moneyflow-ths-20261126-run.ahz58A/acceptance.json`。

<a id="moneyflow-nov30-import-recovery"></a>

## 86. 2026年11月30日四项资金流向失败恢复

### 86.1 执行前检查

四条失败日志指向 `defs/io/index_weight_raw.py` 的 `read_parquet` 导入。当前代码从 `duckdb_sql` 导入，隔离环境已通过全定义加载。正式 DG 代码位置 `orchestrator/__repository__` 已加载，四个专属分区已登记，七个拟用选择均已通过正式 `executionPlanOrError`，每项仅包括预期资产与原检查，个股资金流向只检查的计划仅含原 Raw 检查。正式 Lake 和 staging 同设备且可写，目标分区无活动运行。行业 Raw 已验收，有90行。个股 Raw 有5,581行，文件摘要与原物化8470704一致，缺关联的正式检查。同花顺概念板块和东方财富大盘 Raw、四项 Silver 文件均缺。

### 86.2 正式步骤和执行边界

工作目录为 `/Users/congming/github/goldenshare/lake_console/orchestrator`，正式 `DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`。沿第82.27.6节的 HTTP 客户端，`curl --fail-with-body -sS --max-time 300 http://127.0.0.1:3000/graphql -H 'Content-Type: application/json' --data-binary @<请求文件> -o <响应文件>`。请求存本次独立的 `/private/tmp` 目录。使用 `launchPipelineExecution`，空运行配置、原任务和原分区集合标签，`dagster/partition=2026-11-30`。加入本次恢复标签，提交回执和运行号逐步记录。

| 数据集 | Raw | Silver |
| --- | --- | --- |
| 东方财富大盘资金流向 | `raw_tushare_moneyflow_mkt_dc_update_job` | `silver_moneyflow_mkt_dc_update_job` |
| 同花顺概念板块资金流向 | `raw_tushare_moneyflow_cnt_ths_update_job` | `silver_moneyflow_cnt_ths_update_job` |
| 同花顺行业资金流向 | 沿用已验收的当日 Raw | `silver_moneyflow_ind_ths_update_job` |
| 个股资金流向 | `raw_tushare_moneyflow_update_job`，`assetSelection=[]`，仅选择 `raw_tushare_moneyflow_file_contract_check` | `silver_moneyflow_update_job` |

同一数据集 Raw 文件及关联检查就绪后再接 Silver。每次提交前复查原任务和分区，有活动运行就跟踪，有合格结果就复用。提交回执不明，按原任务、日期和恢复标签核对再继续。某层失败保留正式文件、原运行、检查和候选，停止该数据集的后续提交，其余独立数据集按原范围继续。后续续跑从未完成的一层开始。本次保持原队列、原阻断检查、sensor状态和游标，只使用现有单日任务，不改代码、分区或源覆盖规则。

两项缺失 Raw 各执行原单日两轮下载，沿代码的60秒稳定性间隔、每任务64次请求与300秒采集边界。概念资金流分页每页2,000行、每轮上限20,000行。已存在的两个 Raw 使用现有文件，个股只检查不重新下载。每个 Silver 读取同日一个 Raw 文件，生成一个候选并逐文件原子发布。恢复共最多新增六个正式文件，个股 Raw 的只检查运行只新增 Dagster 状态与检查记录。中断后已完成层通过原有文件和事件核对复用，尚未完成的 Raw 或 Silver 保持相同的单日边界。最终只读八个目标文件和对应的最近物化、检查、任务证据，核对日期、行数、原检查的目标，以及 Silver 记录的 Raw 摘要。个股 Raw 须保留原摘要和原物化。

### 86.3 正式执行及验收

北京时间2026年11月30日22:49:00验收通过。七条新运行均为SUCCESS，八项原阻断检查均通过并指向对应物化。独立只读核验八份文件的结构、日期、行数和文件摘要，四项 Silver 的输入摘要与实际 Raw 一致。

| 数据集 | Raw物化和检查 | Silver运行和物化 | Raw、Silver各自的行数 |
| --- | --- | --- | ---: |
| 同花顺概念板块资金流向 | `16afff53-9569-4995-b5bf-321046dd5a9a`，8484353 | `e1e39a40-75e8-4c1c-aa25-aea8acf999ee`，8484431 | 386 |
| 同花顺行业资金流向 | 复用 `ad368326-6244-449c-b7de-8ea6fc3d0b7f`，8470583 | `644dc718-ef52-4250-a21d-c0f6c489e3a9`，8484297 | 90 |
| 东方财富大盘资金流向 | `42f29d58-4e38-4a37-b70b-ff430cf74a0d`，8484325 | `e363171c-889e-4051-95e1-157275055aed`，8484406 | 1 |
| 个股资金流向 | 保留原物化8470704，补检查 `10d2eb08-d37b-4a5a-8083-193d3f09c21d` | `69da2630-0a12-49c7-8410-e3afff5d9e19`，8484381 | 5,581 |

本轮两个 Raw 各请求2次，共4次，实际两轮间隔分别为60.03秒（同花顺概念板块）和61.14秒（东方财富大盘）。个股只运行原检查，文件摘要和物化编号与执行前相同。八份文件共1,184,686压缩字节，验收明细保存于 `/private/tmp/dg-four-moneyflows-recovery-20261130.mLlMMU/acceptance.json`。

<a id="moneyflow-ths-nov27-recovery"></a>

## 87. 2026年11月27日同花顺个股资金流向补齐

### 87.1 范围和执行

仅处理已登记的 `2026-11-27` 分区。12 月 2 日 00:22 的源端两字段原预检应有 5,219 只，返回 5,220 只，集合对账实际缺 1 只，满足缺码少于 25 只。执行前复核现有任务、文件和 Lake、staging 同设备及可用状态。有同日活动任务则跟踪，已有验收结果则复用。

工作目录为 `/Users/congming/github/goldenshare/lake_console/orchestrator`，正式 `DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`，位置 `orchestrator/__repository__`。沿第85.1节的原提交方式，在本次 `/private/tmp` 目录保存请求及回执。以 `moneyflow_continuation.plan.request_for` 生成 `launchRun` 请求，使用 `/usr/bin/curl --fail-with-body -sS http://127.0.0.1:3000/graphql --max-time 25 -H 'Content-Type: application/json' --data-binary @<请求文件> --output <响应文件>`。先提交 `raw_tushare_moneyflow_ths_update_job`，分区为 11 月 27 日，修复尝试日为 12 月 2 日，空配置。Raw 成功且关联检查通过后，跟踪原成功 sensor 已接续的 `silver_moneyflow_ths_update_job`。若同日尚无 Silver 运行，用同日 Raw 文件摘要构造原 run key 并人工接续。执行边界只含该日两层原任务和检查。

### 87.2 开销、失败处理和验收

源端 5,220 条代码，以原每页 2,000 条估算，两轮各 3 页、预计共 6 个请求。原完整 13 字段、至少 60 秒的稳定间隔和已有采集预算均生效。Raw 重新验证当天股票范围和实际缺码，按原流程验证候选、原子替换；Silver 只读同日已验收 Raw，再经原检查对账。每层新增一份文件和相应原生运行、物化及检查。原 sensor、游标、分区和覆盖门槛保持。

回执不明确时先查原任务、分区与 run key，禁止重复提交。失败保留已有成功层、原运行和业务 staging；从未验收层续跑，Raw 续跑仍承担同日两轮开销，Silver 只承担同日 Raw 的读取、转换和原检查。最终验收两层运行成功、原检查绑定该层同次物化，物理文件行数、日期、唯一键及摘要正确，Silver 引用的 Raw 摘要与实际一致，并记下本次真实源缺码、字段空值和请求数。

### 87.3 11月27日正式执行及验收

北京时间 12 月 2 日 00:26:47 验收通过。两个原任务逐层经正式队列人工提交，各运行一次。Raw 于 00:26:34 成功，Silver 于 00:26:46 成功。正式读回确认日期、主键、行数、文件摘要和各层原检查的物化关联均一致。Silver 记录的 Raw 输入摘要等于实际 Raw 摘要。

| 层 | 正式运行 | 物化编号 | 行数 | 文件字节 |
| --- | --- | --- | ---: | ---: |
| Raw | `4cf23347-56ed-4dbf-ad0b-4a850f747306` | 8554446 | 5,220 | 339,581 |
| Silver | `1531fb26-c18c-4b6e-a824-4c3a325a88fb` | 8554474 | 5,220 | 339,557 |

Raw 实际 6 次源请求，两轮间隔 60.05 秒。原记录缺码为 `002819.SZ`，有记录的股票字段空值名单为空。两层验收明细见 `/private/tmp/dg-moneyflow-ths-20261127-recovery.tIVi9v/acceptance.json`。

<a id="moneyflow-ths-nov30-dec01-recovery"></a>

## 88. 2026年11月30日和12月1日同花顺个股资金流向补齐

### 88.1 范围和正式入口

范围为已登记的 `2026-11-30`、`2026-12-01` 两日 Raw 和 Silver。12 月 3 日 08:29 的原预检分别应有 5,221、5,216 只，源端返回 5,214、5,211 只，逐代码对账缺 8、11 只。执行前沿第 87.1 节复核已有任务、分区、正式文件、Lake 和 staging 可用且同设备。对已有合格交付不重复提交。

工作目录为 `/Users/congming/github/goldenshare/lake_console/orchestrator`，正式 `DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`。使用 `moneyflow_continuation.plan.request_for` 构造空配置的原任务请求，Raw 修复尝试日为 `2026-12-03`，Silver 使用对应 Raw 摘要。由 `/usr/bin/curl --fail-with-body -sS http://127.0.0.1:3000/graphql --max-time 25 -H 'Content-Type: application/json' --data-binary @<请求文件> --output <响应文件>` 提交至正式队列。每个交易日先完成 `raw_tushare_moneyflow_ths_update_job` 及关联原检查，再跟踪同日自动接续的 `silver_moneyflow_ths_update_job`，未自动提交时经同一队列人工接续。按 11 月 30 日、12 月 1 日顺序执行。正式发布、检查和文件回读沿原链路，保持现有 sensor、分区、游标和覆盖门槛。

### 88.2 开销、失败处理和验收

按本次源端每日期约 5,200 只及原每页 2,000 条估算，每日两轮各 3 页、预计 6 个源请求，两日预计 12 个。每个 Raw 沿原 13 字段、至少 60 秒稳定间隔及已有单次 64 请求、300 秒和内存上限；预检不替代正式两轮。Silver 只读同日 Raw，原候选均经校验后按文件原子发布。共最多四次原任务、四份正式文件。异常时先按同日原任务、分区及 run key 查重，保留已有成功层及现场，重试从未验收层开始，未验收 Raw 仍按两轮成本计，未验收 Silver 只重读同日 Raw。某日失败不推进该日下游，另一个授权日期仍可独立核对后推进。

最终核对四个目标任务的成功状态及原检查与物化的关联，用当日文件核验 schema、日期、行数、唯一键及摘要。Silver 记录的 Raw 输入摘要须与实际 Raw 一致，记录每个正式 Raw 的真实缺码、字段空值和源请求数。验收只读四个目标文件及本次运行记录。

### 88.3 正式执行及验收

北京时间 12 月 3 日 08:42:05 验收通过。两日依次通过正式队列人工提交，各层各运行一次，原阻断检查均通过并指向对应物化。四个文件的 schema、日期、行数、唯一键及摘要均通过读回核对。两日 Silver 的 Raw 输入摘要分别对应实际 Raw 文件。

| 交易日 | Raw 运行及物化 | Silver 运行及物化 | 两层各自的行数 | Silver 完成时间 |
| --- | --- | --- | ---: | --- |
| 11 月 30 日 | `88ad026d-6533-435e-9653-6b986566db15`，8594803 | `d3b5018c-40e2-4953-a726-b50ca00c4e90`，8594831 | 5,213 | 08:40:17 |
| 12 月 1 日 | `a5746d62-add9-46ae-8a9f-eae738e6bb26`，8594875 | `d461656a-770d-4eba-92b0-f1f4a095adcd`，8594903 | 5,210 | 08:42:04 |

两日 Raw 各实际发送 6 个源请求，两轮间隔分别为 60.03 秒、60.02 秒。正式缺码依次为 8 只、11 只，已有记录的字段空值名单均为空。缺码列表、文件摘要及运行明细见 `/private/tmp/dg-moneyflow-ths-recovery-20261130-20261201.qtMaJa/acceptance.json`。

<a id="moneyflow-ths-november-completeness-recovery"></a>

## 90. 2026年11月同花顺个股资金流向缺口复查与补齐

### 90.1 目标、范围和源端证据

以原流程使用的当日上市范围及全日停牌记录，为 11 月 21 个交易日核对 Raw、Silver。两层日期文件均在，11 月 16 至 20 日无缺码和字段空值，其余 16 日在北京时间 12 月 4 日逐日进行两字段探测和完整 13 字段核对。每日期完整字段按原每页 2,000 行有界读取，共 3 页，股票代码和交易日必须唯一且日期正确。按原 Raw 合并规则复核，源字段为空时保留现有非空值。只有本次源端能补齐既有缺码、合并后无字段空值、并已登记的日期可执行。

| 交易日 | 执行前两层各自缺码 | 执行前两层各自字段空值代码数 | 源端复查后可补齐 |
| --- | ---: | ---: | --- |
| 11 月 13 日 | 5 | 1,472 | 是 |
| 11 月 23 日 | 2 | 0 | 是 |
| 11 月 24 日 | 3 | 0 | 是 |
| 11 月 25 日 | 20 | 0 | 是 |
| 11 月 26 日 | 4 | 0 | 是 |
| 11 月 27 日 | 1 | 0 | 是 |
| 11 月 30 日 | 8 | 0 | 是 |

源端复查显示，11 月 2 至 4 日仍缺萃华退（`002731.SZ`）一只。11 月 5、6、9、10、11、12 日均已返回该代码，现有文件与本次源数据合并后该代码仍有字段空值。这九个日期均有股票日线成交且无全日停牌记录，留待源端补齐。股票生命周期在 11 月 13 日退市生效，当天起从应有股票范围移除。

### 90.2 正式任务、失败处理和验收

按表中日期逐日执行。正式 Dagster 工作区和 GraphQL 客户端沿第 88.1 节，先核对原任务执行计划中的写入步骤和阻断检查、分区、正式文件及 Lake 和 staging 的同设备关系。使用原 `moneyflow_continuation.plan.request_for` 创建空配置的整项任务，Raw 修复尝试日为 12 月 4 日。先用 `raw_tushare_moneyflow_ths_update_job` 重新采集并验收 Raw。Raw 验收通过后，按本次 Raw 文件摘要跟踪或提交 `silver_moneyflow_ths_update_job`，避免同日重复运行。正式写入只使用原候选校验、逐文件检查点和原子发布。保持 sensor、分区登记、游标和原任务门槛。

预计每日期每轮 3 页、两轮约 6 个源请求，七日合计约 42 个正式下载请求。沿原 Raw 的每次最多 64 个请求、300 秒及两轮至少相隔 60 秒的约束。按第 83.5 节的实测耗时和同样页数估算，单日 Raw 约 75 秒、Silver 约 5 秒，七日任务执行合计约 9 分钟，另计排队和读回。中断后查运行标识、同日 run key 和本次文件，先核对已有成功层与当前摘要，回执不明先查重。需重跑 Raw 时仍承担该日两轮，需重跑 Silver 时只读取当日 Raw。某日执行失败或源端数据再次出现缺口时，停在该日未通过的层，继续检查其余已授权日期。

验收只读七日的十四份目标文件、当日业务股票范围和对应 Dagster 运行。逐日确认原生运行和关联检查、schema、行数、日期、唯一键和文件摘要，两层应有股票缺码和字段空值均为零，且 Silver 引用本次正式 Raw 摘要。记录实际请求次数、稳定间隔、运行编号及文件读回结果。

### 90.3 正式执行与验收

北京时间 12 月 4 日 00:50:24，七个交易日逐日通过验收。十四次原任务均由同一正式队列提交且成功，十四项关联检查都绑定到本次对应物化。两层逐日读回均为零缺码和零字段空值，日期、主键、schema、行数、文件摘要匹配，Silver 记录的输入摘要逐日等于正式 Raw 摘要。两层各合计 36,547 条按日记录。

| 交易日 | Raw 运行及物化 | Silver 运行及物化 | 两层各自的行数 | Silver 完成时间 |
| --- | --- | --- | ---: | --- |
| 11 月 13 日 | `07d43ae6-4ab8-4782-8ab9-8989a113710d`，8600101 | `a0386b7b-5679-47f6-b72a-475c36f3ce5d`，8600129 | 5,221 | 00:40:25 |
| 11 月 23 日 | `fd3e1795-60a4-4f74-9fb4-e6b3dd5a2f60`，8600157 | `a501df5b-0702-49cd-88f5-4174a25c0e6d`，8600185 | 5,221 | 00:42:01 |
| 11 月 24 日 | `656f4fe1-929d-4457-9aa5-8cf7becbfd50`，8600213 | `e80ff411-3970-4126-b467-08203f58f7c6`，8600241 | 5,221 | 00:43:51 |
| 11 月 25 日 | `9995a6bb-7235-42e3-b5b3-28509679c557`，8600272 | `3d93cee5-fb12-4b66-ba33-836e74a8a8a1`，8600325 | 5,221 | 00:45:35 |
| 11 月 26 日 | `163bcfed-0fab-4d6e-9ae3-d86bca137518`，8600353 | `27afd6aa-aafa-4d70-ad11-2a69470bbb2b`，8600381 | 5,221 | 00:47:07 |
| 11 月 27 日 | `d0165c80-a96a-4c0e-8f67-cec6d1b24562`，8600409 | `5895be34-b435-472c-86be-328221aecf2d`，8600437 | 5,221 | 00:48:46 |
| 11 月 30 日 | `e576027d-013b-488e-b147-e928dc5314b4`，8600465 | `4c121da5-cce9-4da1-9b55-011fef3fb6e9`，8600493 | 5,221 | 00:50:23 |

七个 Raw 正式下载合计 42 次源请求、0 次重试，实际最短两轮间隔为 60.02 秒。十四次任务的原生运行耗时合计 587.4 秒，排队和读回另计。11 月 16 至 20 日两层本来就完整，复核通过。11 月 2、3、4、5、6、9、10、11、12 日因源端仍有萃华退缺口，本批保留原文件。源端对账和运行读回明细见 `/private/tmp/dg-moneyflow-ths-november-20261204.nuZb7t`。

<a id="moneyflow-window-checks-lld"></a>
## 91. 资金流向检查记录的交易日范围（2026-12-15，设计已确认）

### 91.1 要恢复的行为与影响

对应[原方案第 95 节](dagster-moneyflow-tushare-onboarding-plan-v1.md#moneyflow-window-checks)。2026-12-14 的东方财富个股资金流向未产生任务。以当晚 23:53:13 的 Raw 评估为准，12 月 1 至 11 日的 9 份产出各有指向该产出且通过的检查，检查记录编号最大为 1940609。12 月 13 日补入的历史分区占用最近 100 条，编号最小为 1997253。修复前的代码先取 100 条再按日期过滤，导致 9 个交易日全被漏掉。14 日缺新文件本应允许提交，不能放弃 9 天的检查来放行。

CodeGraph 的 explore、impact、callers、callees 和源码核对覆盖 `defs/sensors/moneyflow_update_selection.py`、`defs/asset_guards/moneyflow_row_count.py`、七类资金流向入口和 `moneyflow_continuation/state.py`。同花顺个股 Silver 成功回调另有单分区查询，板块标准集后补及历史预演各有独立逻辑，均不改。无前端、API、字段、路径、作业、资源、分区、调度或配置变更。接续工具的 Counted 仍对每次存储调用计数。

### 91.2 读法和开销

1. 只改 `defs/asset_guards/moneyflow_delivery_readiness.py`。保留 `batch_moneyflow_readiness` 现有日期检查和物化查法。Dagster 1.13.26 的 `PartitionKeyFilter` 仅支持单键，逐日调用会把一次查询放大到十次。现有日报函数按目标物化关联且处理空分区，股票周期函数限定专属资产，均不能代替资金流向先取检查再辨别错绑的规则。
2. 沿本项目 SQL 事件存储的 `index_connection()`，使用 Dagster 的 `AssetCheckExecutionsTable`、与已安装版 `get_asset_check_execution_history` 相同的列和 `AssetCheckExecutionRecord.from_db_row`。一条 SELECT 同时指定资产键、检查名、分区在传入交易日集合内，按检查执行表 id 倒序，最后应用原 `MONEYFLOW_EVENT_RECORD_LIMIT=100`。不预选成功、不预选特定物化，保留 `latest_moneyflow_check_evaluations` 对真正执行过的检查的取舍。记录饱和且不足以判定时仍拒绝。物化查询本身已截断且缺日期时可在查检查前按原原因停止。
3. 保留最近检查的状态、blocking、目标存储编号、运行号、时间戳、文件 SHA-256、Silver 消费 Raw 摘要的判定。只读故障不授权生产。无历史分页、兜底查询或新状态。按现有 10 日窗口，每层最多各 1 次物化和检查查询，每次返回至多 100 条，两层最多 4 次、400 条，非数据库实际扫描量。前五日行数核对另调用一次 Raw 单层查询。每层至多按日期各验一个文件，东方财富个股单文件上限 4 MiB，十日双层上限 80 MiB，其他数据集沿用原值。查询不下载、不写湖、不写实例。中断重来仍用同一上限，最终核对读取测试结果，正式查询耗时未实测。

### 91.3 隔离验收

- 在 `tests/test_moneyflow_dc_sensors.py` 用原生产作业、临时实例与假源生成本期真实物化和检查，再添加同一检查的 100 条窗口外历史记录。验证旧实现误拦，修改后已有日期不重复，缺失日期可提交，Raw 基线通过，Silver 正确接续。检查实际数据库返回范围和数量。窗口内最新失败、错绑、检查未执行、截断及摘要变化沿原合同验证。
- 七份 `tests/test_moneyflow*_sensors.py` 中原先监听旧 SDK 方法的计数改为在 `tests/moneyflow_baseline_support.py` 统一监听实际批量 SQL，保留每层一次与 100 条上限，覆盖单日和十日场景。复跑行数基线、接续和事件相关隔离回归。只用本项目已有环境，输出放任务专属临时目录。失败停在本步，修正后用新临时实例重新验证。
- 本步不重载、不触发正式 sensor、不做正式补数。后续 12 月 14 日的生产恢复另核当时实际加载代码、任务、分区和文件，防止重复提交。

### 91.4 隔离结果

临时实例的同一用例在修改前将应提交日期判为 `readiness_record_limit`，修改后通过原始层行数基线、产出、标准层接续和不重复提交的核对。七组传感器测试、行数基线、接续状态及东方财富个股资金流向原生事件登记与重放用例合计 326 项通过，用时 204.42 秒。另加入同一窗口内 100 条检查缺另一日期的断言后，物化与检查两项截断测试复跑均通过。全项目 Ruff 致命错误检查和本次修改文件的默认规则检查通过。隔离实例使用 SQLite 和替代数据源，未以正式数据库做试跑。正式 PostgreSQL 事件存储的接口按已安装代码核对。

<a id="moneyflow-dec14-recovery"></a>
## 92. 2026 年 12 月 14 日东方财富个股资金流向正式恢复设计（两层已补齐）

**正式只读复核。** 北京时间 12 月 15 日 15:46，按资产、检查名和 12 月 1 日至 14 日的十个交易日筛选。前九个交易日共 18 份产出均匹配最新实际检查的目标编号、原运行号和时间戳，均为阻断检查且通过。12 月 2 日、4 日原始层最新检查由另一次任务执行，核对的是原产出，不能要求复查任务编号等于生产任务编号。逐文件核对 SHA-256 和标准层所用的原始层摘要全部一致，18 份文件逻辑大小共 7,283,200 字节。14 日两层都无产出。该日股票日线 6 项检查通过，按现行 `audit_moneyflow_coverage` 用同日成交量大于零的 5,578 个不同股票代码复核覆盖，另报多出或缺少代码。以上未执行正式作业。

1. 使用当前 `dg dev` 的本机工作区，工作目录 `/Users/congming/github/goldenshare/lake_console/orchestrator`，服务的 `DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`。管理员已重载 `orchestrator`。北京时间 12 月 15 日 15:56 只读核实，代码位置更新时间为 15:54:38，加载状态为 `LOADED`，返回 `RepositoryLocation`。东方财富个股资金流向和板块成分的四个资产与原单分区作业均可见。重载不代表 14 日分区已补齐，未重复重载。
2. 使用 `defs/jobs/moneyflow_dc.py` 两个原作业和对应检查。补数获准后通过本机 GraphQL 逐条使用 `launchRun`，选择 `orchestrator/__repository__` 中与请求文件同名加 `_update_job` 的完整作业，配置为空，只标记 `dagster/partition=2026-12-14`。每次提交前核对分区已登记、文件仍缺、无相同在途或成功任务。发现自动接续则只验收。先核对 Raw 任务成功、匹配本次物化的文件检查通过、正式文件的日期、主键、行数、摘要，再进入 Silver。最后核对 Silver 标准化检查、行数、文件摘要以及引用的 Raw 摘要。未逐股核定应交易名单时不得宣称全市场齐全。
3. `defs/run_contracts/moneyflow.py` 限定单日 Raw 两轮间隔至少 60 秒，每页 2,000 行，每轮上限 20,000 行，最多 64 次请求、300 秒取数预算。原基线读前五个已物化日，按第 91 节查检查。Silver 不重新取源。准备文件在 `/Volumes/datasource/data_lake_staging`，正式根 `/Volumes/datasource/data_lake`，仅 `raw/tushare/moneyflow_dc` 和 `silver/moneyflow/moneyflow_dc` 的 `trade_date=2026-12-14/part-000.parquet`。终验各读当日文件及当次事件，按每层文件检查上限 4 MiB，两份逻辑大小最多 8 MiB。排队、写入、终验耗时未测。中断先查运行与文件，已成功层不重做，若须重做失败层需另获授权，Raw 再做一轮最多另用 64 次请求，禁止重试覆盖未知文件。正式任务产生原生记录，可能引发已有下游自动更新。

```bash
cd /Users/congming/github/goldenshare/lake_console/orchestrator
curl --fail-with-body -sS http://127.0.0.1:3000/graphql -H 'Content-Type: application/json' --data-binary @/private/tmp/dg-recover-20261214.teP705/raw_tushare_moneyflow_dc.json
curl --fail-with-body -sS http://127.0.0.1:3000/graphql -H 'Content-Type: application/json' --data-binary @/private/tmp/dg-recover-20261214.teP705/silver_moneyflow_dc.json
```

### 92.1 首次执行结果与再次采集条件

12 月 15 日 15:59:20，运行 `4d9e2eff-b1af-49eb-b6a2-8a048772b82b` 在 `moneyflow_daily_raw_writer.py` 两轮对账处报 `source_unstable`，事件 9007911 标明可重试。读取该次运行的两份候选，仅用于分析。两轮各 6,040 行，均为目标日，代码集合相同，包含当日股票日线有成交的 5,578 个代码，另有 462 个代码。按键逐字段比对仅 `920160.BJ` 不同，收盘价分别为 16.19、16.04 元，涨跌幅分别为 0.81%、0.82%。同日日线收盘价 16.19 元、涨跌幅 0.8095%。不能从中任选一轮发布。该次在进入行数基线前已停止，无新物化，未接续标准层。

**再次采集方案（已另行批准一次）。** 为排除瞬时变化，重查无文件、无在途或成功运行后，按本节前述同一工作目录和两条命令分别提交。只新增一次独立 Raw，另用最多 64 次请求、300 秒取数预算，写入新运行目录，不重用失败候选。不放宽两轮稳定、行数基线、发布或检查条件。若通过，复核该代码及当日覆盖情况，再补尚未提交的 Silver 一次。中断先读回，不追加第三次，终验同上。

### 92.2 第二次执行与原始层复核

12 月 15 日 16:04:57，原始层作业 `236cac6f-1c3d-4824-a086-804c0b30e02f` 成功，物化编号 9008015。两轮取数间隔 60.035 秒，共 8 次请求、零重试。重新下载的两份候选及正式文件 SHA-256 一致。原文件检查通过且指向该次物化。正式文件 403,214 字节，6,040 行，股票代码互不重复，日期全部为 2026 年 12 月 14 日。上面的命令仅为本次恢复留档，临时请求不能作为将来重跑的依据。

- **代码覆盖。** 按 `defs/checks/moneyflow_daily.py` 的东方财富个股资金流向范围，股票日线当日成交量大于零的 5,578 个不同代码均有记录。另有 462 个代码，按这批代码匹配股票生命周期和当日停牌记录。341 个已到退市生效日，4 个上市期间全日停牌，分别为 `002305.SZ`、`301611.SZ`、`603213.SH`、`688130.SH`。其余 117 个在本次读取的股票生命周期和原始股票基本资料中均未匹配。其中 114 个以 200、201 或 900 开头，另 3 个为 `301639.SZ`、`600849.SH`、`688815.SH`。仅凭代码不判断证券类别或有效性。按原合同保留源记录，未将这些额外代码算入应有股票。
- **价格差异。** 在 5,578 个相同代码中，收盘价仅 `920160.BJ` 北矿检测有差异。若将股票日线的四位涨跌幅再四舍五入到两位，有 22 处不同。改用日线的（收盘价 − 昨收价）÷ 昨收价 × 100，以十进制四舍五入到两位，21 处一致，仍只有北矿检测不同。资金流向稳定返回 16.04 元、0.82%，股票日线原始层和标准层均为 16.19 元、0.8095%，昨收 16.06 元。两轮相同只表明该来源稳定，不能消除跨来源差异。未改写价格或改变发布条件。

### 92.3 标准层及最终核对

12 月 15 日 16:09:12，标准层运行 `37c3963e-04cd-43ac-a2df-6184b38ffb08` 成功，物化编号 9008068，标准化检查通过且匹配本次产出。正式文件 403,190 字节，6,040 行。把日期转为同一格式后两层逐字段双向差集为零。标准层记录的输入 SHA-256 与正式原始层一致。两层文件合计 806,404 字节。重查 12 月 1 日至 14 日的十个交易日，20 份文件均与物化摘要和目标检查匹配，逐日标准层输入摘要也一致。未在正式环境人工评估传感器，未验证下一轮定时触发。

## 93. 同花顺个股资金流向日更发布与日报核对（2026-12-20）

沿用现有两轮取数、允许的全天停牌范围和逐字段保留非空值规则。按[日报低层设计第 29 节](dagster-daily-data-audit-low-level-design-v1.md#ths-flow-audit)在原两条 SQL 内分别统计本次源端三列空值和合并后应有股票的八个资金流向字段。保留原缺码、含空值代码两份明细。新增名单摘要、数量和字段统计与当日最终文件摘要一同发布，续跑按原检查点重算，不写入下载回执。Silver 标准化仍按全部字段双向核对，日报核对输入版本后复用 Raw 的结论。入口、计算口径、预算、失败处理、隔离回归和 12 月 18 日验收均以该节为准。

<a id="moneyflow-dc-dec24"></a>

## 94. 2026 年 12 月 24 日东方财富个股资金流向补采与采集进程内存检查

### 94.1 优先补数和日报验收

本节落实[原方案第 98 节](dagster-moneyflow-tushare-onboarding-plan-v1.md#moneyflow-dc-dec24)。CodeGraph explore、impact 与当前调用点交叉核对了采集、写入、检查、传感器、日报及测试。12 月 24 日原运行 `7f0b0279-7a0a-4b07-9c13-ef35fed4936e` 的回执为 collecting，第一轮 2,000 + 2,000 + 2,000 + 44 行，第二轮无落页。22:19:02 报 page_request_failed:source_worker_rss_unavailable，retryable=false。按现行 batch_moneyflow_readiness，至 24 日的十个开市日前九日两层均就绪，24 日无正式文件和物化。只使用前五日作为原任务行数基线。正式依赖图中 Raw 直接下游只有同日 Silver。日报还核对 Raw 覆盖及 Silver 的输入版本。

1. 按第 92 节复用 defs/jobs/moneyflow_dc.py 原单分区作业。每次提交前只读查位置、登记分区、已有运行与文件。只在该层仍缺且没有冲突运行时提交，遇自动接续则跟踪已有运行。由本机 GraphQL launchRun 选择 orchestrator/__repository__ 的 raw_tushare_moneyflow_dc_update_job、silver_moneyflow_dc_update_job，空配置，仅 dagster/partition=2026-12-24。实例 DAGSTER_HOME 为 `/Users/congming/.goldenshare/dagster_home`。下列命令逐条按条件执行，HTTP 等待按既有 30 秒单请求时限，失联先查运行，不自动重发。

```bash
cd /Users/congming/github/goldenshare/lake_console/orchestrator
curl --noproxy '*' --fail-with-body -sS --max-time 30 -H 'Content-Type: application/json' --data-binary @/private/tmp/dg-moneyflow-20261224.QRWoJw4s/raw.json http://127.0.0.1:3000/graphql
curl --noproxy '*' --fail-with-body -sS --max-time 30 -H 'Content-Type: application/json' --data-binary @/private/tmp/dg-moneyflow-20261224.QRWoJw4s/silver.json http://127.0.0.1:3000/graphql
curl --noproxy '*' --fail-with-body -sS --max-time 30 -H 'Content-Type: application/json' --data-binary @/private/tmp/dg-moneyflow-20261224.QRWoJw4s/summary.json http://127.0.0.1:3000/graphql
curl --noproxy '*' --fail-with-body -sS --max-time 30 -H 'Content-Type: application/json' --data-binary @/private/tmp/dg-moneyflow-20261224.QRWoJw4s/reload.json http://127.0.0.1:3000/graphql
```

2. 原任务按 run_id 在 `/Volumes/datasource/data_lake_staging/moneyflow` 写候选和检查点。完整验证后同卷原子发布至 `/Volumes/datasource/data_lake` 下 raw/tushare/moneyflow_dc、silver/moneyflow/moneyflow_dc 各自的 trade_date=2026-12-24/part-000.parquet。不得搬用旧候选、改原记录或覆盖未知文件。正常两轮约 8 次，预算按原方案 §98。逐层运行成功，核对阻断检查对应物化编号、原运行与时间戳、文件摘要、实际日期、主键、字段和行数。Raw 以已验证股票日线当日 vol>0 的代码为准，核实覆盖和名单外数量，不能因名单外代码删源行。Silver 必须关联同版 Raw，日期标准化后全部字段双向差集为空。
3. 优先验收已有日报自动刷新。仅仍未纳入且无在途汇总时，按 daily_data_audit/jobs.py 单次提交 daily_data_audit_summary_job，audit/business_date 和 generate_data_audit_summary 的 business_date 均为 2026-12-24，changed_asset_keys 仅这两项。只更新日报原生记录，核对财势读取的最新成功汇总，不手工发消息。按原 4 MiB 每份文件的就绪限制，五日基线一次最多 20 MiB、目标两层一轮最多 8 MiB 逻辑文件，核摘要和逐字段 SQL 分别计次，沿用 512 MB、单线程 DuckDB。中断后按运行号和原检查点读回已发布层，核对同一日文件和事件，已成功层不再提交。失败或未知结果先查明原因，额外正式重采须按授权范围处理。重载只在 §94.2 通过后，无在途冲突时对 orchestrator 执行 reloadRepositoryLocation，确认 LOADED、原传感器状态及最新评估。队列、汇总及重载耗时以实测为准。

### 94.2 采样失败处理、费用与自检清单

本节替换 §70.25.4 中 ps 超时复用轮询时间及采样失败一律拒绝重试的部分。原实现先执行 ps，命令失败时未复核进程是否已结束。MoneyflowContractError 继承 ValueError，tushare_request_policy.classify_tushare_error 会在外层读取 retryable 前把它当合同错误。只在资金流向传输和采集处修正，保留原全局策略、定义、事件字段和数据湖合同。

| 约束 | 具体实现 | 隔离验证 |
| --- | --- | --- |
| 必须区分正常退出和采样失败 | source_readiness/moneyflow_transport.py 在采样前、命令返回及出错时核对进程状态。已退出时继续原退出码、完整帧、峰值及结果校验。仍存活但没有有效观测时结束本页，finally 回收 | 正常退出前后、采样与退出重合、异常退出、坏帧或缺尾均分别验证 |
| 分开超时，禁止拖过工作截止 | 原 0.1 秒只控制通信轮询。用本机隔离进程按 24 日正常 8 页、每页首次采样一次测量 ps，另模拟延迟和卡住。以原 1 秒采样周期为单次观测可用窗口，受剩余工作时间裁剪，实测核实后启用。保持 30 秒请求含 2 秒清理、取消和原总预算 | 验证跨过原轮询时限、截止优先、取消和清理。没有额外采样循环、新进程种类或默认依赖 |
| 临时失败只重试原页 | 活进程 ps 超时用原分类器识别的 TimeoutError，保留本地采样原因。分页原 offset 最多重试 3 次，原退避 1、2、4 秒。连续失败无合格结果，未耗尽总预算才随原 goldenshare/retryable 进入 sensors/moneyflow_update_selection.py 的原调度。传感器每个目标日每天至多 6 次尝试，沿用持久化运行键 | 故障后同页恢复不重写前页，连续失败无产出，验证重试标记、重复调度和尝试上限。每次重试计入原 64 次和 300 秒，原传感器 600 秒间隔及十日窗口不变 |
| 禁止把其他异常认作暂时超时 | 权限、命令错误、缺 PID 或读数无效、真实超限、取消、工作截止、坏帧仍拒绝。七类完整下载仍核父子合计 768 MiB，同花顺两字段预检只核子进程，失败交原预检返回 | 真实限值及超限、权限、错误输出、预检与七类全字段回归 |
| 记录定位依据，禁止泄露凭据 | 在 moneyflow_transport.py 区分原因、耗时和进程状态，在 moneyflow_daily.py 和 moneyflow.py 复用失败页的作用域、轮次及 offset。保留原错误和检查语义，不写请求正文、令牌或行数据 | 验证最终原因、页码偏移、状态和耗时，非采样错误不改变。只读核对自动化、日报和消费者，不改 API 或前端 |

隔离使用 orchestrator 既有 .venv，清除正式凭据与实例环境，仅用临时目录、测试进程和本机回环假源，先在旧实现复现再修改。覆盖 tests/test_moneyflow_transport.py、test_moneyflow_dc_sensors.py、市场资金流向及同花顺预检、现有七类相关回归。执行工程致命规则、改动文件完整 Ruff、文档及空白检查。隔离中断只重跑未完成的用例组，不增加正式取数。真实补采证明当前交付，重载后核对正式生效和不重复运行，不在正式环境制造采样失败。

### 94.3 执行前复核与独立验收范围

12 月 25 日 17:52 发现当日股票日线参考文件的设备号变动。正式记录为 16777244，本机为 16777240。文件编号 56874123、长度 269,225 字节和两个纳秒时间均未变，原六项检查通过。daily_data_audit/evidence.py 的 verified_stock_daily 仍返回空。按现有 checks/moneyflow_dc.py、checks/moneyflow_daily.py，这只影响附带的覆盖证据，不影响原始层采集、文件阻断检查或标准化对账。按原授权独立补齐并直接按日期、代码、成交量核实覆盖，未获同版证明前不宣称日报齐备。另行确认上游判定范围，不改写股票日线或历史检查。

**采样预算核实。** 隔离父进程和一个等待输入的子进程上连续执行与正式任务相同的双 PID 采样。8 次各为 25.685、24.690、23.563、24.203、24.231、24.090、24.638、23.774 毫秒。正常样本均小于原 100 毫秒轮询值，不能据此断定 24 日的失败原因。允许单次采样用完已有 1 秒观测周期，仍受工作剩余时间约束，不跨到下一周期另行等待。此值来自采样间隔，不是把样本随意放大。

### 94.4 12 月 25 日正式补采结果

北京时间，按 §94.1 分别提交一次。两层对应日期的动态分区已登记，均无同表在途任务，两根目录同卷，执行前剩余 2.4 TiB。原失败记录保留。

| 项目 | 东方财富个股资金流向 Raw | 东方财富个股资金流向 Silver |
| --- | --- | --- |
| 运行编号 | `c7458614-dc03-4eb6-aada-d4145c2347ab` | `50e3d93a-8b5b-4b54-9eb3-82861fb5e2e1` |
| 物化时间和编号 | 17:53:58，9202473 | 17:54:51，9202622 |
| 正式运行耗时，不计排队 | 80.44 秒 | 5.90 秒 |
| 文件字节数 | 401,038 | 401,014 |
| 正式文件 SHA-256 | `85c440834da83d3a6ed67d46294bfeff0f378251d158cb44df2b52b5deb355fe` | `6c8989593c3dfb3b043966569d0b69d4982b0d8f610ec986bfe761a2d6e019ce` |

原始层采集 72.956 秒，两轮间隔 60.012 秒，8 次请求，重试 0 次，采集回执进程峰值 390,823,936 字节，前五日基线 6,042 行。两个任务均成功，当次阻断检查通过、匹配各自原始物化，文件摘要和 Silver 输入引用均匹配。两份文件各 15 列，6,044 个唯一代码，日期全部正确，统一交易日期类型后全字段双向差集均为 0 行。独立对照股票日线均覆盖 5,573/5,573，只在资金流向中出现的 471 个代码按合同保留，不计入应有成交股票。原始层文件合同检查的覆盖字段为空，需和上述核对结果区分。

24 日股票日线生产运行 `839a3b50-198e-4fb5-bd5e-fab9fd80d94f` 成功。按 io/stock_silver_publication.py 的 stock_silver_directory 精确定位该目标、该运行的原发布回执。状态 promoted，候选文件前四项与物化版本匹配，当前正式文件的 SHA-256 与原回执均为 `d3cc7b4ffaf8eb7727b5ef44fd3775c70e8abd4f72d446ca185064ca96dcddec`。仅把回执用于核实正式文件内容，没有从暂存路径读取行情代替正式文件。

<a id="moneyflow-dc-remount"></a>

### 94.5 股票日线设备号变化后的同版核实和原检查补跑

**目标与限制。** 管理员追加授权以 §94.3、§94.4 实际证据修复资金流向的股票日线引用。CodeGraph explore、impact 及直接引用核实到 daily_data_audit/evidence.py 的 verified_stock_daily 同时服务神奇九转及晚到检查。只让 checks/moneyflow_daily.py 的东方财富个股分支及 sensors/stock_daily_audit_coverage.py 传入本次消费者身份。其他消费者保持原判断。日报 summary.py 的 _production_coverage 核对目标 Raw 版本，_moneyflow_source 用同版 Raw 及标准化检查确认 Silver，财势 DataAuditReader 读最新成功结果，均不改变。禁止修改 stat_version、覆盖旧证据、替换股票日线、删源行或新增全局开关。

1. 按原六项检查与物化绑定核对。五项文件属性相同时直接返回。不相同仅当设备号一项不同、当前消费者为 raw_tushare_moneyflow_dc 时查该次成功生产运行。按 assets/stock_daily.py 的 root_run_id 或 run_id、正式目标绝对路径，经 io/stock_silver_publication.py 的 stock_silver_directory 定位单份原发布回执，禁止扫描目录或使用别的运行回执。使用原发布模块的路径和摘要算法，隔离验证使用临时根。
2. 只接受 promoted、目标匹配、候选标识前四项与原物化一致的回执。原子替换可能改变 ctime，因此候选只核前四项，当前正式文件和原物化仍核除设备号外全部四项。校验正式 Parquet 的 SHA-256 并复核读取前后属性。原校验通过后继续返回当前实际版本，消费端查询交易日期和成交量后再次核对。缺失、内容变化、原检查失败或未能证明为同版均不提供覆盖，不回写回执或物化。
3. 仅此分支每次判定增读一条运行、单份回执和一份同日股票日线，按 24 日实际大小为 1,861 + 269,225 = 271,086 字节。重试或再次验收各自重复同样范围。无全历史读取、额外源请求或写湖。原传感器每次只为最新日判断。测试用临时实例和临时文件模拟仅设备号变化、无有效回执、内容改变、检查失败、其他属性改变、其他消费者及原正常路径，先复现后修改。真实只读复核 §94.4 的同版判定。
4. 沿用 §94.1 工作目录、实例和单次重载。正式补查前核对原始层文件仍匹配 9202473，查无在途或已匹配的覆盖检查。使用原 raw_tushare_moneyflow_dc_update_job、空配置、dagster/partition=2026-12-24、audit/target_file_version 绑定原始层当前已发布版本。assetSelection 为空列表，assetCheckSelection 只选 raw_tushare_moneyflow_dc_file_contract_check。先以 executionPlanOrError 只读核对仅一个检查步骤，随后按下列命令提交一次。响应不明先查原运行和事件，禁止盲重发。

```bash
curl --noproxy '*' --fail-with-body -sS --max-time 30 -H 'Content-Type: application/json' --data-binary @/private/tmp/dg-moneyflow-20261224.QRWoJw4s/coverage.json http://127.0.0.1:3000/graphql
```

5. 补查只产生原检查记录，验证无新物化、检查绑定原运行及物化、应有 5,573 只全部覆盖、缺少和多出各 0。按 §94.1 优先用已刷新的汇总，必要时仅刷新两项。核原始层及标准层审核结果、输入版本、其余项及财势读取结果。保持两个资金流向文件和股票日线内容不变。

### 94.6 隔离验证与覆盖检查准备

旧版传输回归首次 8 个采样断言失败。改用子进程已收到请求再退出、更贴近真实时序的样本后，旧实现仍误报正常退出和异常退出，并丢掉失败页的轮次、偏移。新实现把超时和出错原因分开，先检查退出、取消与工作截止。完整下载的采样超时使用原分类器支持的 TimeoutError，同花顺预检继续返回不可用原因。页面错误复用原失败记录中的位置。对市场资金流向只补本地采样失败信息，其他源错误保留原有脱敏口径。

- test_moneyflow_transport.py 的自有进程试验中，两轮各为 2,000 + 1 行，第二轮第二页采样超时，实际尝试偏移依次为 0、2,000、0、2,000、2,000，只有四页交给写入端。此例用人工字段、时钟和指定采样故障替代真实行情、等待及该次 ps，进程、协议、分页和回收走实际代码。补测含市场错误分类的 22 项通过。
- test_moneyflow_dc_sensors.py 以临时实例和替代传输验证第二轮重试成功及四次尝试仍超时，无合格结果时不发文件，失败事件带位置且能触发原自动接续。全局请求分类、尝试上限、旧运行状态均未更改。没有把 24 日的未知底层故障追认为已证实的超时。
- 股票日线同版用例在旧版按设备号差异返回空，在新版按原发布器回执、物化和六项隔离检查确认覆盖。使用临时 Parquet 和临时 Dagster 实例，模拟设备号变化与检查结果。补测其他属性变化、摘要不符、缺回执、错误目标、未完成发布、读取时版本变动和检查失败，以及已发布 Raw 只选原覆盖检查。tests/test_daily_data_audit_evidence.py、test_stock_daily_history.py、test_stock_silver_publication.py、test_stk_nineturn_sensors.py 和东方财富个股资金流向的传感器、定义测试共 226 项通过，132.95 秒。新增的读取期间变化和延迟复查断言另在最终用例通过。
- 正式只读核对新版本代码已能确认 §94.4 的股票日线，未指定资金流向消费者时仍拒绝设备号不同的文件。18:04:16 的自动日报 `e1cd9b20-2aad-4126-b327-27d3f232e6d5` 把两条记录更新为已更新、待确认。原 Raw 检查 2183683 未含覆盖证据，Silver 待 Raw 通过覆盖判断。检查预览只含 `raw_tushare_moneyflow_dc_raw_tushare_moneyflow_dc_file_contract_check`。

### 94.7 重载、正式单项补查及日报验收

- 资金流向、请求策略和传输回归 34 份测试文件共 1,450 项通过，用时 816.21 秒。覆盖七类全字段任务、同花顺两字段预检、本机回环 HTTP、两轮等待、原超时／取消、内存限值及传感器。与 §94.6 的几组测试有重复，不相加。主回归在补充股票日线判定之前启动，涉及该变动的东方财富个股任务与传感器已在 §94.6 另行回归。工程致命规则、11 份修改 Python 默认 Ruff、文档完整性及差异空白检查通过。原依赖的测试警告仍在。
- 12 月 25 日北京时间 18:10:48，在途任务为零时重载 orchestrator 一次，读回 LOADED，Raw、Silver 及日报自动刷新传感器均保持 RUNNING，各 600 秒。未启停传感器、修改游标或重启服务。重载前后预览均只有一个检查步骤。
- 18:11:05 单项检查运行 `2f378160-440f-46c4-88c1-ce12b6c88257` 成功，检查记录 2183796 关联原始物化 9202473 的运行、时间和正式文件。应有 5,573 只、实际覆盖 5,573 只、缺少和多出均为 0。只产生检查，物化事件数为 0，无下载。两层各自仍只有 §94.4 中的一条物化，哈希与原记录一致，股票日线内容摘要也未变。
- 当时无在途汇总，按 §94.1 提交仅指定两项的任务 `b1a61865-e0cb-4c56-a7c9-8bf83a6297e5` 并成功。财势 DataAuditReader.read 读到 18:11:24 生成的最新成功汇总。原始层复用检查 2183796，标准层复用检查 2183696 并确认同版输入，两项均已更新、齐备。标准层显示 6,044 行。与上一次自动汇总按资产逐条比对，178 项不变，只有两项发生变化。共 180 项，齐备 163、缺口 0、待确认 0、不适用 17。正式验收覆盖补采、标准化、重载、单项检查及财势查询。实际补采发生在修复之前，使用原作业。未在正式环境制造内存采样失败。

重载后的自然评估分别为 18:13:20 标准层、18:13:56 日报刷新、18:14:28 原始层。两层均因尚未到 22:00 正确跳过，日报确认无晚到产出或检查，三者均未提交任务。最新日报仍为上述成功运行。此处只验证当时的实际窗口及无重复提交，未提前验证当晚 22 点后的自然取数。执行后临时请求、测试目录和过程日志已清理。


## 2026-12-25 数据盘重挂载后的版本核验

原东方财富个股资金流向专用的股票日线回执核验扩展为共用核验，保留六项检查、成功生产运行及原发布约束。适用[统一方案](dagster-lake-file-version-plan-v1.md)和[文件版本 LLD](dagster-lake-file-version-low-level-design-v1.md)，仅覆盖本处跨运行的设备号判定。历史执行结果不变。
