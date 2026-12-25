# 25股修复LLD v1：R3/R4/R5完成记录

> 2026-12-19 [股票复权因子日更自动补齐](#adj-daily-completion-lld)已完成开发和专项隔离验收。正式 DG 已加载新配置，数据齐备时两层均正常跳过。第 32.6 节列出隔离验证范围和既有治理问题，[第 32.7 节](#adj-reload-20261219)记录重载后的自然评估及待验证事项。

> 2026-12-14 [T+14 之后的历史复查 §30.11](#adj-revision-older-lld)三项设计已确认，落实 §30.1 的排期。[步骤 1 日期和上限](#adj-revision-older-step1)、[步骤 2 只读比较](#adj-revision-older-step2)、[步骤 3 中断恢复和日报、通知核对](#adj-revision-older-step3)已通过隔离验收。[步骤 4 整体验收及性能验证](#adj-revision-older-step4)已通过。[首批启用](#adj-revision-older-activation)已获确认，待核实 12 月 15 至 18 日的实际运行。历史复查未启用，§30.10 调度不变。

> 2026-12-14 [首次正式交接 §30.9](#adj-revision-handoff-20261214)已验收，未结 0 项。[定时复查 §30.10](#adj-revision-schedule-20261214)已正式开启，首轮自然触发尚待验收。

> 2026-12-13 [第一步 §29.5](#adj-revision-accepted-20261213)已完成正式修正、文件验收和改动日源值复查。[第二步 §30.6](#adj-revision-development-20261213)常规复查、自动改值和复验已通过隔离验证，未启用。[跨日跟踪和恢复 §30.7](#adj-revision-tracking-20261213)中的步骤 1 至 5 已通过隔离验收，尚未启用。[日报取证 §30.8](#adj-revision-report-boundary) 已通过隔离验证，未部署。[本机 Wealth 展示](dagster-daily-data-audit-low-level-design-v1.md#adj-report-wealth-acceptance)已通过隔离验收，未部署。[飞书提醒](dagster-daily-data-audit-feishu-notification-low-level-design-v1.md#adj-notice-acceptance)已完成隔离回放，未试发、未启用。对应[资产设计 §18–19](dagster-adj-factor-asset-design.md#adj-revision-plan-20261213)。

> 2026-11-25 股票复权因子历史重刷已正式完成。[§26](#adj-factor-history-refresh-lld-20261125)保留执行口径，[§26.12](#adj-factor-refresh-publish-20261125)记录 3,134 个交易日的正式发布和读回结果。对应[资产设计 §16](dagster-adj-factor-asset-design.md#adj-factor-history-refresh-plan-20261125)。原 25 股专项和 §25 的执行记录供追溯。

> 2026-11-01附件精简：本页所引恢复过程附件已按管理员指令删除，相关链接转到对应README的清理说明；原数量、操作和历史结论保留，旧裸路径不表示文件仍存在。

> 2026-10-29 专项已完成。九个旧日共补回 301139.SZ 九条，28 日 Silver 为 5,580 行，10 次原作业成功、40 项原检查通过。§25.9–§25.12 保留修正、当时停点及后续分钟链完成记录。[资产设计 §15](dagster-adj-factor-asset-design.md#adj-factor-retired-retention-plan-20261028)

更新：2026-10-18。R4正式文件修复及收尾已完成：31资产、11,425个COMMITTED、4,363个SKIPPED、失败0；原R4状态FILES_COMPLETE_EVENTS_PENDING、completed=15,788不改。收尾修正及原实现结果见§22.9。R5步骤1—6现已完成：31条实际观察记录、31写/63读约1.4931秒，29项隔离测试和一条原生DG页面抽看通过，详见§24.9—§24.10。未重新读取行情、下载、计算或改写正式文件；原plan/hash及报告保留。Prod、serving和sensor操作未执行；第7步专用工具清退及必要断言迁移已完成，见§23.7；本轮按清退白名单提交，不推送。

§1—§13是已完成R3及历史证据；§14—§22保存R4设计和执行结果，R4收尾修正已提交b476f1bcc。R5文档先提交a536bf63，再完成§24步骤1—6；第7步已按§23完成；专项源码/测试已退出，原执行材料与DG观察记录仍保留。原准备/计算/提升记录不再作为R5待执行步骤。

## 1. 整改前实现、根因与消费者

| 代码 | 整改前已核实行为 | R3落点 |
| --- | --- | --- |
| bootstrap/stock_adj_factor_history_repair.py | FactorRepairScope、approved_repair_asset_keys、repair_price_dates、指纹闭包与冻结合同 | 业务范围/公式不改；新runtime纳入实现闭包，验证结论及索引交给上下文复用 |
| _execution.py:load_repair_plan/execute_repair_candidates | 每阶段重新加载/全输入hash，逐重放/文件批次启动worker；轮询和COPY调用全目录扫描 | 一次准入、顺序长驻worker、增量计量和真实取消 |
| _candidates.py:RepairCandidateInputs/read_repair_candidate_record/build_repair_target_candidate | 每target重建输入字典、重复hash/投影校验；已有完成文件仍跑业务SQL，audit构造replacement重新计算 | 共享身份/投影索引；先验证完成证据，复用后不再算价/扫描完整候选 |
| _indicators.py:replay_indicator_task/_persist_fragment | 先计算公式，后看receipt；完成片段再执行query双向EXCEPT；候选构建反复遍历所有task | 先恢复有效片段/任务，再算未完成后缀；结果/state共用重放、目标反向索引 |
| _cli.py | inspect会请求源并做完整库存；build/audit按既有phase/selection执行 | 本轮不运行inspect/freezer；公开动作/参数不改，audit改用已封存证据而非第二次重算 |

CodeGraph callers/impact已核对协调器、重放及直接测试，合同与候选链另以当前源码核对；图中动态import/路径调用缺项由源码补核。前一轮正式只读assetNodes确认31资产均已加载，范围外消费者仅prod_core_stock_daily_qfq_nineturn。没有前端/API或跨子系统代码变更。

旧profile实测：指标525个worker，目录清点17,340次/7,817.42秒，占worker时间92.2%；SQL94.21秒、fsync1.68秒。停止后单次目录扫描约0.65—0.72秒、计划加载约0.73—0.75秒。旧指标阶段9,212.99秒是历史夹具实测，不是正式市场ETA；不再用旧双全链或简单百分比外推作为验收目标。

<a id="indicator-repair-audit-20261012"></a>
## 2. 本次固定业务范围和真实输入

对象及2,489键逐股日期唯一沿总方案§2；31资产精确为：

| asset key | 数量/路径布局 | 写入边界 |
| --- | --- | --- |
| raw_tushare_adj_factor、silver_adj_factor | 2；按trade_date共享文件 | 只替换批准因子键，Silver沿当前CNY/list_status=L和合法上市区间 |
| gold_stock_daily_qfq | 1；按trade_date共享文件 | 七价字段；实际因子影响日及实际后继行，量额不变；688689从2021-01-27统一日线基准 |
| gold_stk_mins_qfq_{1,5,15,30,60,90,120}m | 7；freq/ts_code/year | 仅该股实际因子影响日期，标准K线输入映射不改 |
| gold_stock_daily_trend_channel、gold_stock_daily_trend_channel_state | 2；按trade_date共享文件 | 原核、上市初始化/停牌carry、真实上一expected state，至独立已有末端 |
| gold_stock_daily_qfq_nineturn | 1；按trade_date共享文件 | 完整历史九转及4根close context，输出受影响范围 |
| gold_stk_mins_qfq_macd_kdj_{1,5,15,30,60,90,120}m及对应_state_资产 | 14；结果按股/年，state按日共享 | 原参数、上一expected日seed、8根context、1024-bar核，结果/state分开裁输出 |
| gold_stk_mins_qfq_nineturn_{30,60,90,120}m | 4；freq/trade_date共享 | 完整历史计数，不从截断窗口重新起算、计数可超过9 |

路径和schema沿LAKE_ASSET_CATALOG、defs/paths.py和现行run_contracts/asset_column_schemas.py，不重定义一套。正式只读依赖为silver_stock_daily、silver_stk_mins_1/5/30/60m、silver_stock_basic、silver_stock_lifecycle、silver_trade_calendar，以及必要的旧价格/seed/context。范围外输入不成为写入目标；候选优先或已验证no-op，禁止退回旧正式价格。

25股均当前CNY上市；775个股票/资产组合当前末端已核实：日线及日指标/state为2026-10-16；分钟行情/结果及state最后行情为当天15:00。依然分别记录29下游的725个端点，禁止默认把price tail当result/state tail，或补原不存在键。

688689早期日线基准1.054、当前1.0597，保留其日线全历史扩展；其余24股100有效样本基准一致，仅支持不新增扩围，不升级为全历史正确结论。R3不重做这两项审计，也不因21个预选日期没有行情追加完整性排查。

周/月Raw、Silver、未复权行情和基础事实均不改。prod_core_stock_daily_qfq_nineturn的sensor当前RUNNING，只监听gold_stock_daily_qfq_nineturn_update_job成功；R3不调用这个job、不伪造普通repair成功run、不写事件或serving。

## 3. 一次准入与运行上下文

以2026-10-17休市、正式输入稳定且截至10月16日为本轮已确认事实。复用总方案§6现有证据，不再请求源、追最新端点、重审基准/上市池/日历、遍历正式库存或周期性hash正式数据。代码变化只影响对应实现与隔离验收证据，不触发对不变正式数据重新审计。

新增本专项内部stock_adj_factor_history_repair_runtime.py，承载一个运行上下文，不建全局服务、数据库表或长期账本。身份键为plan_hash、实现指纹闭包、规则版本及本次selection；派生缓存还带原件/候选/no-op模式、overlay、seed/context及前序receipt。启动时校验计划/范围/请求，建立source/target/unit/task反向索引。新runtime纳入repair_implementation_files，旧hash不改。

runtime只依赖专项合同及现有纯IO/身份能力，由execution/candidates/indicators调用；不能反向import这三个调用模块。业务证明由原候选/指标模块生成并交给上下文管理，避免为共享缓存引入循环依赖或移动公式核。

输入只在本次隔离执行首次实际使用时取得与计划一致的FileIdentity强证据，之后运行内直接复用，不按target/轮询/phase重复核验。未使用的全市场校验输入不预先全量hash；确属原blocking必要输入时按批次首次使用并缓存。已有合法封存证据可以直接建立其输入/输出绑定，不靠一个validated布尔值放行。

同一协调器内factor→price→indicator共享上下文；阶段切换不重做范围、库存或已完成输入核验。CLI另起进程时只恢复指定计划和其已有记录，不重新审计市场；局部必需输出身份按恢复表验证一次。禁止在计划加载、子进程入口、每target三处分别做相同全量验证。

父进程的准入结论绑定原plan/hash、实现闭包和selection，随init携带有界摘要；worker不再自行执行完整load_repair_plan校验链。跨phase需要的已核实输入/投影/候选由原封存record和receipt恢复为本地索引：验证其完整摘要和计划绑定，不重读已稳定的正式原件。worker只检查本次work涉及的证明闭包，不能每批重建全部记录索引。首次使用且尚无强证据的隔离输入仍验证一次；不为传缓存复制全plan或建立独立缓存库。

## 4. Worker和连接复用

保留现有父进程监护、继承plan锁和顺序执行，默认每个phase复用一个worker与一条configured DuckDB连接；月/年逻辑批次仍是工作单元，不再意味着新建进程。结果/state共用单股/频率重放。活跃股/频率切换后释放其大表/计算缓存，不能把全部历史长期留在Python或DuckDB临时表里。

内部_worker改用有界JSON消息：init绑定plan_path/expected_hash/phase/coordinator_pid/plan_lock_fd；work沿原unit_index/targets或replay_task_index；finish结束该phase。每条消息沿用当前16KiB门禁，工作按既有批次分发，不把全plan/全文件清单塞进消息。子进程解码计划和建本地索引一次，仅核请求子集及父绑定，不重复正式库存和全输入hash。正常回应ready/batch_done/finished为有界摘要；错误沿有界stderr及退出状态交给父进程处理，不另造错误消息协议，也不在stdout累积全量记录。

父进程按每条消息读取输出，不把整个worker生命周期的多条消息累计成16KiB。进度继续沿既有active/checkpoint，不另建状态框架。公开CLI build/audit、--phase、--full、--sample-target及其范围和完成语义保持；生产入口、所有内部worker/test launcher一次迁移，不能保留旧协议或旧扫描路径兜底。

正常的同phase批次共享worker内索引、已核实身份和连接；另一phase新worker从原封存记录接续缓存证据，不重复数据审计。stderr只保留有界诊断，不能随长驻时间无界累积。init就绪、每批结果和finish必须分别确认；EOF/错误/父退出后停止分发，保留已完成记录，不能把缺消息当成功。

进程复用是本次设计选择；小样本应测启动、加载、内存和取消。若实际需要更改此选择，先回写本两文档并说明实测依据，不以资源隔离为由恢复逐文件重复加载。

## 5. 增量空间计量与预留

一次性读取本run既有文件/receipt建立计量，覆盖候选、片段、inputs、JSON及temp；新执行和同一进程内阶段切换只建一次。逐文件记录已包含的路径/字节可直接归并，不为每个缓存/worker重扫目录。已有checkpoint可恢复总量和未结预留；崩溃后只核未结路径，账目缺失/对不上时才允许对本run做一次重建扫描。收尾把完整文件清单和计量合并为一次对账。

写入前预留本unit所需空间，按当前剩余候选额度设置原RLIMIT_FSIZE，按剩余spill额度设置DuckDB max_temp_directory_size；完成后按实际字节结算，失败/取消退回未使用预留并保存已完成记录。候选/临时文件在rename前后只调整所有权和实际增量，不能双计或漏计。小型JSON使用已知payload字节及落盘stat计量。

COPY前保留轻量disk_usage和本unit预留判断，不递归目录；worker轮询只读进度和合并后的RSS，不能调用repair_storage_totals。spill由DuckDB额度约束，不能为了观测spill每秒walk。唯一写者由原plan锁及父监护保证，不新增锁服务或监听器。

总量重建/收尾扫描仍拒绝symlink、目录权限/I/O错误；只容忍已列举文件在原子rename后的lstat FileNotFoundError。未知归属文件或计量不符停止，不删除现场。该保护检查本任务实际产物，不用于假想网络更新或反复确认休市数据未变。

## 6. 完成成果先识别，业务只验证一次

| 状态/边界 | 应做的必要工作 | 不能再做 |
| --- | --- | --- |
| 新片段 | 使用已解析输入、原kernel计算一次，COPY/读回/强身份封存一次 | 为核对行数再次执行完整公式query |
| 已完成片段/任务 | 验plan/task/窗口、seed/context、前序receipt及所绑定输出，恢复其state后跳过 | 先跑kernel再读receipt；已完成query双向重算 |
| 部分完成 | 保留已封存前缀，从最后完成state继续未完成后缀；九转计数/4根context不断 | 从首窗口或年初重新计算 |
| 新完整候选 | 同目标汇集所有25股修改，一次COPY；一次schema/键/范围/保留行及原blocking语义，保存业务证明和record_hash | 按股票分别重写同一共享文件；再算一遍公式证明输出 |
| 已封存候选/no-op | 身份、完整业务证明及覆盖绑定适用时直接复用；no-op保持原件 | 再执行validate_repair_business_file或构造replacement |
| 最终audit | 用既有proof、receipt、输出身份和目标集合汇总完整性；缺证明明确未通过 | 重跑prepare_repair_replacement、指标kernel、COPY或整批业务SQL |

“验证一次”覆盖完整输入/输出与现行blocking语义，不是删check。schema/唯一键/合法范围、源键覆盖、范围外双向EXCEPT ALL、量额不变和文件持久化均有独立意义；对每个新候选或同批集合只做一次。公式、递推、跨年和首期正确性由独立金样本证明。运行记录保存各项结论及绑定，不让validated=true替代完整证明。

完整业务证明写入原record/receipt并纳入record_hash，至少绑定证明版本、plan/实现/规则、asset/unit/目标原件、输出强身份、批准键集合、输入/overlay/seed/context/前序receipt摘要，以及实际schema/键/范围/保留行/原blocking检查结果。缺项或检查不通过不能封存；旧record不得只补一个成功字段升级。行数和变化计数取本次实际物化结果/选行事实，不能再次执行完整公式query来计算expected。

缓存的强证据在同一运行上下文内复用。进程重启只对本次要复用的输出/receipt强身份验证一次并缓存；未知文件、损坏/不完整receipt、错误归属/依赖或未完成记录不能当成功。只重做真正未完成部分，不借“恢复”发起市场或历史完整性重审。旧实现/不同范围的证据不能套用到新计划。

## 7. 持久化、取消和资源边界

正式Lake唯一/Volumes/datasource/data_lake，正式staging唯一/Volumes/datasource/data_lake_staging；R3只用/private/tmp专属临时Lake/run与隔离instance，禁止网络和正式资源访问。保留旧现场，不改旧plan/hash。候选→校验→fsync→原子rename→目录同步→逐文件完成记录沿原实现边界，不引入备份/快照，也不声称多文件整体原子。

复用现有receipt/checkpoints/active/checkpoint.json；必要计量摘要及未结预留写入原checkpoint，不新建长期状态表、缓存库或新的运行账本文件。提交产物在记录前中断时，以已绑定候选/输出身份补记；未知残留拒绝，不重新算已经完成的文件。缺失业务证明不能靠补一个成功标志修复。

这条恢复要求在原逐文件record内落地：候选校验、fsync后，先持久化包含输出强身份、范围及输入依赖的transfer_proof/transfer_hash和commit_pending，再原子rename并补记提交状态。价格候选同时已有完整业务证明；指标候选先保留真实的business_pending，恢复时复用已写文件，只完成尚无持久化证据的blocking校验。批次业务证明必须绑定各目标输出hash；若部分文件已完成登记，同批剩余文件可复用这份完整证明，不能再COPY或重算。没有保存成功证明的检查仍须执行，不补造通过；旧格式或未知残留不能冒充这一状态。不新增记录文件、表或公开动作。

取消在消息/批次、SQL/片段/文件提交边界检查，取消后不领新work。父TERM/KILL后本任务worker退出、锁释放；已完成文件/receipt保留。按实际最后emit时间提前调度，真实可见更新间隔≤30秒；完成量只在封存后增加，不能伪造业务进度。SQL可中断，ETA不可靠就明确不估算。

## 8. 现有配置审计与性能预算

不新增配置。所有工程额度由stock_adj_factor_history_repair.py的RepairBudget或REPAIR_PLAN_MAX_BYTES给出，冻结到新隔离plan；不是env/Settings/业务API参数，运行进度/结案报告展示实际采用值。不得暗套共享DuckDB 16GB默认或周/月Raw临时6GiB。

| 名称/现值 | 消费者及失败处理 |
| --- | --- |
| plan192MiB | load/freeze编码与请求绑定；真实超限拒绝，不静默截断 |
| memory_limit=2GiB、threads=2 | configured DuckDB；所有SQL/COPY显式使用专项settings |
| max_rss=4GiB | 父子合并RSS及worker退出；实测超限受控停止、保留成果 |
| max_spill=2GiB | 增量计量及DuckDB temp上限；不能省门禁或每秒扫temp |
| max_candidate_bytes=10GiB | 写入预留、RLIMIT_FSIZE及完成结算；超限拒绝 |
| max_stock_batch_rows=100000 | 既有单股片段，含8/4根context；不扩成全历史常驻内存 |
| progress_interval=30秒 | 取消/业务进度上限，按实际最后emit提前调度，不放宽 |
| 既有工作批次≤64、消息16KiB | 只约束逻辑批次/单条内部消息，不强制一批一进程或限制整股历史 |

这些额度/批次是已有工程选择，不新增更紧限制。需要调整时给出当前样本/资源测量并回写两文档，不能改旧plan。本轮无新配置来源或运维开关。

本轮开工复用：25股、31资产、725个下游端点、325组单股/族/频率重放意图；实际候选文件数由新隔离夹具目标并集确定，不套用旧1778记录或“328164输入/15743目标”的历史容量测算。正式目标清单及真实全市场体积不在R3启动时重测。

性能验收记录计划解析/校验次数、强hash文件/字节、目录遍历、源扫描/业务验证次数、kernel/COPY、worker/连接数、RSS/spill/实际输出。进程内阶段切换及轮询的目录扫描增量必须0；完成成果恢复的kernel/COPY/业务SQL必须0。新文件只有一次完整验证和一次合并提交；没有新实测前不承诺正式耗时。

## 9. 开发步骤、文件与影响面

| 步骤 | 文件白名单/落地 | 对应小样本与失败边界 |
| --- | --- | --- |
| A 上下文及计量 | 新_runtime.py；_execution.py；合同.py仅实现闭包/上下文验证接入 | 现有plan范围/实现绑定、唯一写者；累积目录只一次建账、预留/结算/崩溃恢复及超额拒绝。问题只定位本unit，不重审正式数据 |
| B 成果复用 | _candidates.py、_indicators.py接统一上下文，移动完成识别、共享投影/依赖索引和证明 | 完成片段/候选0重算；部分完成续后缀；损坏、缺证明、错seed/context/overlay拒绝，不放宽业务结果 |
| C 进程复用 | _execution.py的内部_worker请求、父监护/消息与连接生命周期；直接测试launcher同步 | 同phase多批共用worker/连接，OOM/SQL取消/TERM/KILL无残留，消息仍有界；不能加入公开CLI动作或旧协议兜底 |
| D 验收收尾 | 现有6份专项测试及原两文档，必要直接消费者回归 | 小样本模型通过后固定版本，单条25股链内取消/重启/续跑/汇总；失败只修受影响项，不先重跑完整链 |

现有测试文件为tests/test_stock_adj_factor_history_repair.py、_candidates.py、_execution.py、_indicators.py、_replay.py、_full_chain.py；可新增test_stock_adj_factor_history_repair_runtime.py集中验证运行上下文/计量，不新建长期CLI或治理框架。_cli.py只有实际调用受内部签名迁移影响时才改适配，参数/请求源口径不改。现有公式核、assets/jobs/checks/sensors、catalog/schema/paths、AGENTS、Prod/API/前端均不改。

先用CodeGraph及当前源码核对所有内部request/receipt/函数消费者，同步迁移上述测试；不恢复已清退的源码逐文件权限登记。改动在当前dev-interface，保留原R3未提交改动及其他任务内容，不新建分支/worktree。共享文件差异不明时先报告，不能整文件回滚或整仓提交。

## 10. 正反测试与最终验收

测试以真实生产者/schema及已核对的小样本合同为依据，预期使用独立字面值；故障样本明确标注。禁止访问正式Lake、staging、instance、token/网络/Prod。以下按受影响路径隔离验证，不每个用例请求真实源：

| 检查 | 正向 | 反向/拒绝 |
| --- | --- | --- |
| 范围和端点 | 25股/31资产、688689日线起2021-01-27、末端10月16日/15:00，结果/state分别裁范围 | 空对象变全市场、非25股、无依据扩其他24股全历史、超已有端点/增加原不存在键 |
| 价格与指标 | 原七价/量额、Silver七频映射、正确seed/context、趋势carry、九转连续与跨年字面金样本 | 机械上一交易日、回退旧价格、错seed/缺依赖、截断九转或从年初重置state |
| 一次验证 | 同一完整目标汇集多股只COPY/业务验证一次，范围外保留行相同 | 不可用证据/no-op/半成品冒充成功、篡改其他股票/量额或缺实际blocking条件 |
| 输入/缓存 | 首次强校验后稳定输入及投影/索引复用；后续阶段不重审正式输入 | 第一次准入时错plan/实现/规则/原件、输出同大小/还原mtime篡改、错overlay/前序receipt拒绝；这些故障注入不变成正常流程重复扫描 |
| 预算和目录 | 建账→预留→结算与实际相同，轮询/COPY不全扫；空余预留释放 | 真超额、free-space不足、未知文件、symlink/权限/I/O/记账失配拒绝；原子rename瞬时消失可容忍 |
| 恢复 | 全完成及部分完成后重启，已封存输出身份不变、kernel/COPY/业务SQL=0，只续未完成后缀 | 损坏或不完整receipt、错误归属/候选/seed绑定不能复用，不把旧R3记录接到新hash |
| 进程与取消 | 顺序多批复用worker/连接；新消息协议、真实进度、取消后保留成果/释放锁 | 子进程脱离父进程、取消后领新work、超内存/消息超额/SQL不可取消仍继续均拒绝 |
| audit与收尾 | 复用完整业务证明，目标覆盖/文件事实/预算一次汇总，无新kernel/COPY | 缺目标/缺证明/坏输出不能通过；不靠同一公式第二次全量计算刷绿 |

小样本选最长1m、共享日文件多股、跨年、累计目录与部分完成；可合并在同一夹具中，计数器证明成本模型，不另造全市场数据。修改期间只跑受影响用例；固定实现后一次必要直接回归及相关Ruff，禁止全仓/历史bootstrap默认回归。

最终只跑一条25股全链，在其中中断/重启/续跑；原临时产物保留，通过逐文件proof和字面金样本及未改行证据对账，不再克隆第二份完整正常链或再次重放audit。完成后同ID空操作恢复验证只读证据、0重算。不要求先完成全部R3测试才允许开发A/B/C；缺陷是本阶段要解决的工作。

## 11. 本轮开工审计结论

| 前置项 | 本轮核对结论 |
| --- | --- |
| 目标/边界 | 只做R3代码整改和隔离验收，正式写入、事件/serving、sensor及周/月建设全部排除 |
| 范围/当前端点 | 已有最新只读审计确认25股仍上市、31资产及775组合到10月16日；直接复用，不再查询 |
| 基准范围 | 24股100有效样本未新增混基准证据、688689阳性对照命中；抽样边界明确，不新增“全历史排除一切错误”的开工审计 |
| 消费者与实现落点 | 当前入口/函数及测试已定位；CodeGraph缺项由源码和已有正式依赖图补核，无未确认业务契约/新配置/公开CLI变更 |
| 旧现场和版本 | 两现场仍在，plan hash未改，末端10月13日；正常链749/749但audited/all_chain_ready未通过，取消链130/749；新实现建新隔离plan，不强续 |
| 环境与授权 | 开工审计时现有orchestrator .venv与隔离测试框架可用，当前dev-interface；四个原R3脏文件保留。随后获准执行A—D；未安装套件或操作正式资源 |
| 重复动作 | 计划/输入缓存、预算计量、完成识别、一次业务验证和单条完整链均有具体落点；不会以休市数据可能变化追加审计 |

**开工时结论：可以进入R3代码整改与隔离验收，没有需要先重做市场/因子/基准/完整性审计的前置项。** 原重复开销与未完成验收属于A—D开发内容。后续已先完成小样本成本/恢复验证，再执行一次固定版本全链，结果见§13；正式操作仍未获本轮授权。

<a id="r1-candidate-development-20261014"></a>
<a id="r1-acceptance-fixes-20261014"></a>
<a id="r3-nonredundant-execution-20261015"></a>
<a id="history-repair-execution-design"></a>
<a id="adj-factor-current-listed-migration"></a>
<a id="r0-readonly-audit-20261012"></a>
<a id="r0-source-provenance-20261012"></a>
## 12. 已完成历史与保留现场

R1提交75e86447，R2提交5ef585f9e9abe053db13e214b572a96e0c2ee909；原合同/独立公式/恢复测试保留，历史通过只证明其当时版本，不升级为新runtime验收。2026-10-13因子Silver上市规则迁移已完成，Raw未改，不重复执行；与本25股数值修正分开。原R0的2,489个非舍入差异为本批范围依据，本轮未请求源重审。

旧隔离根/private/tmp/r2-tests-ff4463b7-6810-4070-9847-baf1832e5f84/test_full_25_stock_chain_cance0/，run_id分别0cf90e14-b2d0-407c-b7b7-813595b57bc4和3b98a680-9f5f-4ec2-a48f-ad8188b1026b，plan hash分别1ac8d8238786276c6f2930d994f7f034f5c59ae1419a186828a2c11792a5fd87和94073ce777fcfc6a33cbc1dbf761743212289b9b7845822fed4c57a3f1167240。正常链1,778封存记录/1,491候选，取消链1,159封存/877候选，receipt各1,874；这些仅为保留现场数量，不作为新目标数量。

暂停证据/private/tmp/r3_safe_pause_summary_20261015.json、r3_pause_evidence_20261015.json、r3_pause_preserved_manifest_20261015.json、r3_pause_profile_20261015.json和旧日志保留。暂停时2,848原输入无漂移、进程退出和锁释放；10月17日已核对旧计划/现场仍在及本任务进程0，不再重hash该输入集。本轮新范围和基准证据唯一见总方案§6；临时文件都不是日常/生产依赖。

## 13. 本轮实现与隔离验收对账（2026-10-17）

### 13.1 实现范围与逐项结果

代码白名单为§9的合同、runtime、execution、candidates、indicators共5文件，以及原6份专项测试和新增runtime测试共7文件。合同仅把runtime加入实现指纹闭包；未修改公式、RepairBudget、字段、CLI、assets/jobs/checks/sensors、catalog/schema/paths或Prod消费者。新协议已迁移内部worker及所有直接测试launcher；没有旧协议兜底。

| 已确认要求 | 实现位置 | 正反测试与实际结果 |
| --- | --- | --- |
| 范围、末端及合同不扩大 | execution.load_repair_plan、candidates.repair_target_scope及原合同 | 本轮66项合同测试通过；错误范围、缺目标/依赖、实现漂移、消息超界拒绝；25股链到10月16日/15:00，不改周/月 |
| 首次验证后复用输入/投影 | runtime.RepairRuntime、candidates.RepairCandidateInputs及prepare_repair_replacement | 强hash首次执行、热缓存不重复探测路径，锚点/日期索引每股一次；错误原件、缺依赖、错overlay及同大小/还原mtime损坏在新上下文拒绝；最后缓存调整后12项定向复测通过 |
| 计量不反复扫描 | runtime.RepairStorageLedger、execution.check_repair_storage/bounded_repair_copy | 累积目录预留/实际结算、失败写入/JSON临时文件恢复；空间不足、真超额、symlink、权限/I/O、未知文件（含0字节）拒绝。全链扫描2次，均限本run；文件归属来自计划及task/receipt清单，不靠字节总量掩盖未知产物 |
| 完成成果0重算 | candidates.read_repair_candidate_record/build_repair_target_candidate、indicators.replay_indicator_task/read_indicator_task | 先读完整proof再执行SQL；完成任务不跑kernel，片段数字顺序恢复，部分任务只续后缀；缺证明、坏receipt/候选、错seed/context拒绝；整链证据audit和全完成续跑业务SQL/kernel/COPY=0 |
| 文件提交中断可恢复 | candidates.resume_repair_candidate_transfer、indicators.seal_indicator_batch及原record | rename前/后中断、批次部分登记均复用已写文件；价格0 SQL/COPY补记，指标只完成未封存检查或复用已有完整批次证明。只读reader/audit仍拒绝commit_pending，不能替执行器做写恢复 |
| worker/连接顺序复用 | execution.serve_repair_worker/run_repair_candidate_worker/execute_repair_candidates | 多批次一worker/连接；原父监护、锁和真实RSS拒绝保留。父TERM/KILL、子进程提前退出、OOM/SQL取消、超额输出均隔离验证；取消后worker退出、锁释放，成果保留 |
| 原业务语义及范围外保留 | candidates.validate_repair_business_file、indicators.audit_indicator_batch及原kernel | 七频独立字面金样本、跨年、停牌carry、九转连续、result/state独立末端通过；范围外股票/量额损坏、错前序行/未冻结输入/缺实际检查仍拒绝；未用同一公式第二次全量重算 |
| 单条隔离链与正式边界 | tests/test_stock_adj_factor_history_repair_full_chain.py | 一份新plan内三阶段取消续跑，之后只做proof审计和全完成续跑；隔离guard禁止网络、正式Lake/staging/instance及输入写入，正式操作0，不启动正常日更job或触发serving |

182项必要回归分组通过（runtime/execution/candidates 55；indicators/replay 15；合同66；进程/目录/加载等46）。最后仅调整输入索引复用后，针对受影响路径重跑12项，含2项新增；最终全链再通过1项，去重合计185项。182项不能写成“最终版本重新跑过182项”：未变组件复用本轮证据，末次变更由12项定向复测和最终全链覆盖。Ruff致命错误基线、本次12份Python默认规则、文档完整性及diff空白检查均通过。没有全仓pytest、历史bootstrap或第二条计算链。

CodeGraph已用explore、callers/impact及CLI sync/status核验协调器→worker→候选/重放→runtime和直接测试消费者；动态调用缺项以源码补核。改动只在orchestrator内部，无跨子系统依赖方向、API/前端或正式资产定义变化。图索引已同步；它不代替实际代码与隔离证据。

### 13.2 最终单条25股链与性能实测

最终实现闭包32文件的SHA256映射保存在final-implementation.json，排序JSON的SHA256为1499172645789273c32d3db2a5b912bf05bbff6efe88f6bca333ee9a2ef4d0d4，最终测试后复核未变。新隔离run_id为1c3bcd35-b0d5-4271-8c81-83ecdcf38923，plan_hash为93f85d83c5321c5a629ec0ae4aad8a379c0858711c827887228e7b3705cdf61e；旧计划未改。

夹具使用25目标股和1只保留行对照股，2,847个冻结输入，31资产、1,778目标、325个重放任务。因子2×2,489=4,978行变更；价格326行、指标104,423行是本夹具结果，不是正式Lake变更统计。实际1,492候选、286 no-op（价格279、指标7），不强凑旧记录数量。

| 阶段 | 完成目标 | 续跑阶段实测秒数 | proof audit秒数 | 全完成续跑秒数 |
| --- | ---: | ---: | ---: | ---: |
| 因子 | 740/740 | 23.248 | 6.466 | 6.327 |
| 价格 | 289/289 | 18.238 | 6.217 | 6.050 |
| 指标/state | 749/749；重放325/325 | 128.635 | 70.435 | 68.323 |

全测试351.485秒包含夹具/计划构建、三阶段取消及上表三种执行，不是170.122秒的续跑阶段合计。取消延迟因子0.135秒、价格0.020秒、指标0.056秒；最大真实可见进度间隔1.903秒。成功退出的worker共9个，另3个在阶段取消时退出；每阶段各一次已取消worker及一次续跑worker，之后audit和全完成续跑各3个。audit不建DuckDB连接；全完成续跑仅连接配置，不在工作unit执行SQL/COPY/kernel。

峰值父子RSS1,192,247,296字节（约1.11GiB），峰值staging 65,864,975字节（约62.81MiB），最终候选5,925,006字节、input投影22,771,098字节，spill为0。沿§8原预算，无额度调整。目录扫描恰好2次：首次建账及最终归属/计量对账，扫描限本任务临时run，不是全局数据扫描；两次之间7,333次轻量存储门禁合计约1.260秒。正常完成worker记录SQL/COPY/hash/fsync等明细供定位，取消worker未写最终profile，不能用汇总冒充包含取消过程的精确总量。

小样本先验证累计计量、最长1m、共享文件及跨年/恢复路径，再跑上述一次完整链。旧profile和新夹具/版本不同，只能证明重复目录扫描从调用链退出，不能直接给出同比提速百分比或正式市场ETA。proof审计和全完成续跑仍需验证本次使用的record/输出强身份，耗时已分别列出；没有隐藏为0耗时，也未再次计算公式。

### 13.3 证据位置与阶段结论

证据均保留在/private/tmp：

- /private/tmp/dg_r3_implementation_20261017/：final-implementation.json及fixed-a.xml、fixed-b.xml、fixed-c.xml、fixed-d.xml、input-reuse-r2.xml、full-chain.xml。full-chain.xml记录1项通过、0错误/失败。
- /private/tmp/dg-r3-final-chain-20261017/test_full_25_stock_chain_cance0/staging/stock_adj_factor_history_repair/run_id=1c3bcd35-b0d5-4271-8c81-83ecdcf38923：新plan、候选、projection、record、receipt、checkpoint和日志，未清理或改指纹。
- 同级r3-evidence/run_id=1c3bcd35-b0d5-4271-8c81-83ecdcf38923/：r3-isolated-acceptance.json、r3-progress.jsonl、r3-worker-metrics.jsonl、r3-full-chain.jsonl、r3-directory-scans.jsonl。观测日志在run目录外，避免测试自身污染计量。

**结论：R3 A—D代码及隔离验收通过；正式25股修复未执行，不推进R4。** 所有正式操作为0；没有请求源、扫描正式数据、写正式Lake或移动盘staging、重载定义、写事件、启停sensor、重置水位或动Prod/serving，其他任务改动保留。

边界仍需明确：现有CLI inspect包含完整库存收集，属于未修改、未执行的后续正式规划入口。R3隔离通过不能授权其全量读法；后续如推进正式冻结/候选/提升，须先按25股范围和现行全局读取规则另行评审，不直接启动inspect，也不把这一范围外改造混入本轮。

## 14. R4目标、当前依据、改动文件与消费者

### 14.1 本步目标和禁止项

本步实现并验收正式25股候选→正式文件的安全提交。范围唯一沿总方案§2及本文§2，不重新审计另外24股是否混基准，不重新验证周/月，不创建原来没有的行情/指标键。正式末端固定2026-10-16，分钟为15:00；更早seed/context只读。31资产、25股、2,489批准因子键、688689日线2021-01-27例外不变。

R3证明了候选计算和隔离恢复；它没有实现R4正式提升。R4完成文件修复后，DG materialization/check事件仍待R5，不发布serving、不伪造日更job成功、不启停或重置sensor/schedule，不重载定义。不新增配置中心项、业务API、数据集或长期状态服务，不安装依赖、不新建分支/worktree，不引入备份/快照。

### 14.2 本轮开工时核实的代码缺口

下表保留开工断点及其修正位置，不表示这些缺口至今未处理；当前交付结果见§22.4。

| 当前实现 | 核实的缺口 | R4修正落点 |
| --- | --- | --- |
| _cli.main仅inspect/freeze/build/audit；execute_repair_candidates始终按单phase候选返回 | 无正式提升入口，无完整正式提交状态 | 新_promotion模块和promote动作；单phase完成不能代替全链通过 |
| _collect_profiles已移入新_planning并收敛到目标股，但_cli.main仍沿原流程取源/启动inspection，未调用prepare_scoped_repair_inputs | 独立准备复用尚未接入真实CLI，旧准备路径不能算已迁移完毕 | freeze只接唯一有界planner；inspect保留可选只读诊断，正式流程不先运行它 |
| freeze_stock_factor_repair已部分支持本run准备；当前要求writer_guard返回含idle的dict，_cli.main的回调却只抛错、不返回 | 真实CLI与freeze合同不一致；同run准备和冻结恢复也未整体验收 | 按§15删除准备/freeze的重复guard及强制窗口对象，只保留promote实际写入前的冲突回调；接入同版准备/冻结幂等路径 |
| inspect_repair_writers仍以enabled_triggers和active_runs共同决定idle | RUNNING仍被当作阻塞，而不必要的cursor/旧事件深审尚未实现 | idle仅依据实际相关活动/排队任务；稳定前提直接采用管理员确认，不开发触发器预测系统 |
| _promotion._check_window已要求approval/valid_until并在每个文件前比较时钟，且写checkpoint.execution_window；合同验证还强制maintenance_window | 已写出的期限门禁不符合本次确认口径 | 删除这些字段要求、检查和续期分支；不得只是不增加CLI参数而保留内部过期失败 |
| read_repair_candidate_record绑定原件旧hash且要求候选仍在staging | 正式os.replace后候选已移走，不能继续按“未提升候选”读取 | 候选证明保持不变；正式恢复用专属逐文件提交记录与正式输出身份，不绕过reader的原件保护 |
| runtime已有checkpoint区块合并；协调器与新准备/全链/提升流程尚未完整接线 | 局部测试不能证明各写方整合后仍保留彼此区块 | 各直接写方统一使用现有合并能力，以交错写入和取消恢复反测保留计量及其他区块，不另建状态框架 |

本次用CodeGraph codegraph_callers复核freeze_stock_factor_repair的CLI/测试消费者，以及promote_repair_files尚无调用方这一事实；源码检索补核动态调用和8个专项模块的引用，未发现日常asset/job/sensor调用专项入口。R4合同消费者包括freeze/validate_repair_scope_contract、validate_price/indicator_units、load_repair_plan、RepairRuntime/proof、候选/指标批次验证、CLI worker/launcher、准备/提交器和9份专项测试。合同修改须同时迁移这些消费者，不能只改planner或测试；此处不涉及前端/API或跨子系统依赖调整，不重新审计市场数据。

### 14.3 开发文件白名单

以下路径均相对lake_console/orchestrator；新增模块已有部分工作代码，待完成项以§14.2、§22为准，不能把表中设计当作已实现。

| 文件 | 具体内容 |
| --- | --- |
| src/orchestrator/defs/bootstrap/stock_adj_factor_history_repair.py | 新版计划/修复证明合同、精确validation_paths；freeze承接本run准备记录；删除强制maintenance_window和freeze的writer_guard，修正RUNNING与实际写者判断 |
| 同目录stock_adj_factor_history_repair_cli.py | inspect/freeze接唯一准备函数，promote参数路由；本次删除准备专用_inspect_worker分支，内部冻结调用传入明确的旧下载目录，不新增公开CLI参数；不保留旧全市场准备分支 |
| 同目录stock_adj_factor_history_repair_planning.py | prepare_scoped_repair_inputs、_collect_profiles、RepairPreparation.unit/seal的源/文件去重、准备记录及容量汇总；本次改为当前程序直接调用，复用旧下载，删除准备进程发送/等待、RSS检查及内存门禁；不动候选计算模块 |
| 同目录stock_adj_factor_history_repair_promotion.py（新增） | audit_repair_chain_for_promotion、seal_repair_candidate_chain、promote_repair_files及逐文件恢复；删除_check_window/valid_until/执行窗口区块，统一writer_guard；唯一正式写入模块 |
| 同目录stock_adj_factor_history_repair_execution.py | 新合同准入、专项能力锁接入、准备进度取消复用、完整indicator结束时封存整链证明；提升开始后禁止再build/audit；删除无生产调用方的旧全市场覆盖helper，将其直接测试迁移到§15.2的修复范围/保留行语义 |
| 同目录stock_adj_factor_history_repair_runtime.py | 新版proof/索引及身份复用；checkpoint区块合并；准备/提升产物归属与本run计量；不新增业务公式 |
| 同目录stock_adj_factor_history_repair_candidates.py | 受影响键/保留行证明接新合同；候选reader保持严格，不把正式恢复强塞到候选半成品恢复 |
| 同目录stock_adj_factor_history_repair_indicators.py | 准确裁剪跨文件校验关系和声明证明范围，复用原谓词和原kernel，退出全市场价格/指标库存依赖 |
| tests/test_stock_adj_factor_history_repair_planning.py、test_stock_adj_factor_history_repair_promotion.py（新增） | 有界准备、真实临时文件提升、故障/退出/恢复及无正式资源访问 |
| 原7份test_stock_adj_factor_history_repair*.py及原两文档 | 按实际合同变更迁移直接消费者及断言；R3证据标明旧版本，不整包默认重跑 |

表中“同目录”均指src/orchestrator/defs/bootstrap/。不改现行计算核、共享普通check、assets/jobs/sensors、catalog/schema/paths、Dagster库、AGENTS、Prod及前端。若发现必须改这些范围外内容，先给具体冲突和证据，不能顺手扩围。

## 15. R4内部合同、证明范围及CLI

### 15.1 统一新版合同，不接旧计划续写

R4新执行统一使用plan.version=2、runtime.PROOF_VERSION=2，准备及正式提交记录也带version=2；kind和25股业务范围沿原合同。新增字段的目的是声明有界依赖、修复校验范围和正式提交依据，不改变价格/指标公式或日常Dataset合同。实现完成后所有本专项生产者、验证者和测试消费者统一迁移；新入口拒绝旧version或缺少新字段，不加兼容兜底。现有v1计划、R3证据及原hash只作历史，既不重写为v2，也不接入正式修复。

| 冻结内容 | 要求与消费者 |
| --- | --- |
| 原scope/source_rows/anchors/endpoints/units/target_preimages | 保留精确对象、日期、结果/state端点及原件强身份；仍验证31资产完整、目标唯一归属 |
| dependency_scope | 声明25股、每资产实际输入日期/年度、seed/context、前序实际行、必要完整历史范围和每条依赖用途；targets与只读依赖分开 |
| validation_scope | 明确repair_scoped_v2、受影响股票/键/日期、完整文件结构检查及范围外行守恒；不得仅存validated=true |
| validation_paths及source_inventory_paths | 只含上述闭包需要的真实路径；年度行情/结果路径的ts_code必须属于25股；共享日期文件按需要的日期并集列出，无全市场年度扩展 |
| source_fingerprints和implementation_fingerprints | 去重文件强身份及当前完整实现闭包；包含新planning/promotion模块。一次建立，在同版稳定前提下复用，不逐phase重复hash |
| preparation_binding | 只绑定run_id、请求、实现及准备记录摘要；管理员的休市稳定前提记在现有执行单/日志中，不新增必须持久化的业务计划字段 |

source_inventory_paths的“完整”指完成本25股逻辑范围所需的源文件，不再指该数据集全市场库存。所有验证器同时改成依据dependency_scope验证精确闭包；缺目标所需前序行、seed、片段或源键仍拒绝，不能借收敛范围漏掉真实依赖。

删除现有未验收代码对plan.maintenance_window的强制要求，不引入替代窗口字段；checkpoint不再新写execution_window，不用valid_until决定计划、候选或记录能否恢复。准备/freeze在稳定前提下退出重复写者核对：删除prepare_scoped_repair_inputs与freeze_stock_factor_repair的writer_guard参数、调用和相应窗口返回/保存，不保留空回调占位。promote将window_guard改为writer_guard，只在§17实际写入开始时调用一次，遇真实冲突抛FactorRepairError，无冲突返回None，不验证返回dict、approval或期限。生产者、加载器、验证器、CLI及全部测试同次迁移，不保留None/dict双口径或旧窗口兼容分支。已有未验收草稿与旧证据不原地改字段/hash；代码固定后用新隔离run验证，不借文档修订重下成功源片段或重扫正式数据。

### 15.2 修复证明的准确含义

1. 每个完整候选仍检查全文件schema、主键/NULL及原行数，按现行规则检查文件自身的字段、日期、频度等合法性；按批准键替换，未选行只做一次双向EXCEPT ALL，量额不变。
2. 跨文件source/result/state覆盖、lifecycle、停牌carry及前序state的业务谓词沿原纯SQL，关系输入统一过滤为该批真实受影响股票/键，相关源和结果必须以相同对象范围比较；不能只过滤一边或跳过原错误条件。年度单股文件本来只属于目标股，共享文件的非目标行不参与重新审计其全历史依赖。
3. proof同时记下受影响键原blocking谓词的实际结果、完整文件结构检查、批准键集合、范围外行守恒、输入/overlay/seed/context/receipt摘要及输出强身份。缺项或失败不能封存；不能因“不想扫描”把失败改成通过。
4. 证明是“本次25股修复符合业务规则，其他行未被改动”，不是“全市场所有旧数据重新审计通过”。R4不产生普通Dagster绿色check事件，也不替R5决定补录口径。若某个谓词无法在本次精确闭包内等价校验，停下报告具体check和依赖，不能退回全市场扫描或静默删除该check。
5. 同一文件汇集所有命中股票后只COPY、验证、提交一次；完整证明封存后，收尾/恢复只核绑定和实际文件身份，不再做业务SQL或重放公式。v1全市场proof不能改个标志就变成v2。

若现有正式check包装函数只接收文件路径，专项适配器使用它下层的同版纯SQL规则与准确关系投影，不修改普通check接口。尤其不能把只含25股的lifecycle直接交给检查全文件所有股票的包装器，造成非目标行“身份缺失”，再靠删条件放行；目标关系、lifecycle/source/result/state必须同范围，完整文件的结构和未改行守恒另行保留。该边界须有真实schema小样本反测。

### 15.3 CLI及保持的行为

原inspect/freeze/build/audit及其scope、as-of/end、phase、full/sample参数保留。inspect/freeze的读取范围修正为上述合同；inspect仍不创建run/候选/事件。原--maintenance-confirmed仅表示操作者确认本次动作，freeze仍须显式提供；它不表示期限或数值来源日期。正式流程不先inspect再freeze重复准备；freeze内部完成一次准备并保存成果。新promote仅接完整计划，不支持sample-target或只提升某个phase。不新增--maintenance-until或其他截止参数，不做时区/自动过期/续期实现。

```text
python -B -m orchestrator.defs.bootstrap.stock_adj_factor_history_repair_cli promote \
  --plan <正式run的plan.json> --expected-plan-hash <新hash> --dry-run

python -B -m orchestrator.defs.bootstrap.stock_adj_factor_history_repair_cli promote \
  --plan <同一plan.json> --expected-plan-hash <同一hash> --maintenance-confirmed
```

实际命令中的python必须是本项目现有.venv/bin/python3；正式执行单填写绝对工作目录、正式根、run_id和DAGSTER_HOME，不使用上面的占位符直接执行。dry-run与maintenance-confirmed互斥；前者仅stdout返回清单/摘要，不写checkpoint或修补不完整记录。实际提升必须有维护确认和对应正式授权，不能把此前开发或dry-run授权当写入授权。没有新增env/Settings/配置文件项。

## 16. 一次有界准备、冻结及真实候选

### 16.1 准备输入与去重模型

复用总方案§6的范围/末端/基准证据。本次25股区间因子与10月16日因子已经下载保存，分别25份，区间共2,489行。准备必须使用§16.2明确引用的50份记录，网络请求为0；不能因本地处理代码改变或记录校验失败改为重下。原下载接口/字段/分页不改，也不请求行情、不重复测连通。这里只做来源复用和后续必要规划，不再验证全市场。

| 输入族 | 规划与读取方式 | 必须退出的旧动作 |
| --- | --- | --- |
| 因子/锚点 | 25股批准键日期并集；Raw/Silver目标精确路径；当前lifecycle只投影25股必要列 | 用源差异重选股票，重做全市场因子差异或身份审计 |
| 日线及其前序行 | 按已知端点、各股实际行情及688689例外提取日期索引，上一行取实际源行；同一历史扫描同时产出需要的profile/九转计数 | 每股、每资产重复读全部共享历史，先全市场枚举再过滤 |
| 分钟价格/结果 | 仅25股、实际freq/year并集；Silver选源仍1/1/5/5/30/30/60，对共享日期源做25股必要列投影并缓存 | ts_code=*/year=*全市场年度glob，收集其他股票年度行情/结果作validation_paths |
| 递推结果/state | 精确上一expected日seed、8/4根context及各自已有末端；九转必要历史只提取目标股键/价格 | 把seed只读范围变成输出，截断计数，按自然日猜前序，重新核全市场覆盖 |
| 共享目标文件 | 用明确日期路径读原文件，候选合并及一次保留行校验必须处理完整文件 | 因文件含其他股票而审计那些股票全历史或另外枚举其年度文件 |
| 容量和身份 | 上述唯一文件清单一次footer/stat和强身份；每个输入记录用途，可被多个资产复用 | 每phase全目录库存、每worker再次完整输入hash |

读共享文件以生成/保全目标文件是本次必要I/O，不等于有权读取该数据集全市场历史明细。DuckDB关系必须显式投影列、过滤股票/时间；整个数据集的全局读取不属于本设计。九转等算法确实需要目标股完整历史时，范围就是这些股票至固定末端，不替换为任意短lookback，也不读取其他股票明细作审计。

### 16.2 同一个程序完成准备、复用下载及取消

**目标和范围。** 当前没有证据证明准备存在内存不足。本次不控制或优化准备内存，不设置内存验收前置。prepare_scoped_repair_inputs在当前程序内依次调用因子、日线、七个分钟频率和文件清单的现有函数，完成后交给原冻结函数。保留这些工作顺序和完成记录，不把它们变成10个另行启动的程序。

**具体代码改动。** run_repair_inspection继续负责顺序和合并；run_repair_preparation_phase直接调用inspect_repair_phase，不调用Popen/communicate，不发送或接收整包JSON。原inspect_repair_worker名称及内部入口已删除，所有直接调用与测试同步迁移，不保留旧别名或备用分支。_cli删除只供准备使用的_inspect_worker路由、父子请求字段和相应导入；inspect/freeze/build/audit/promote公开动作与参数不变。候选执行器的worker、指标计算、正式提交和全链证明均不在本次重写范围。

**撤销准备内存要求。** 删除准备代码的峰值RSS采样、父子RSS相加、超内存拒绝及以回收内存为由的程序拆分；准备不读取RepairBudget.memory_limit/max_rss来设置专项限制。不把2GiB/4GiB或新上限藏入准备函数、测试和文档，也不要求运行前做内存实验或运行后以峰值作为通过条件。DuckDB仍使用现有统一连接入口及其正常配置，保留其他既有参数，不改共享默认配置、配置来源或其他任务；本次没有新增配置项。候选阶段既有参数不因这项准备修正自动改变。

**已下载来源。** 唯一原目录为/Volumes/datasource/data_lake_staging/stock_adj_factor_history_repair/run_id=cd61cbdb-f1c0-4e27-bbc7-e17f3dfd18a7/checkpoints/preparation/。25份source结果和25份anchor结果原样保留，不删除、覆盖或修改旧request/record_hash/实现指纹。新代码使用新run；现有内部准备及冻结调用接收执行单明确指定的旧来源目录，不新增公开CLI动作/参数，不自动搜索staging、按时间选run或读取未知来源。

来源复用只做一次：核对原request与每份记录的参数绑定、25股逐股日期、字段、覆盖和record_hash，确认2,489行区间因子及25个10月16日因子齐全。原记录的实现绑定只用于确认其原归属，不要求它等于新处理代码的指纹。通过后把原result写入新run现有准备记录，按新请求/实现生成新记录自身的hash，并在该记录保留旧记录路径和原record_hash。新记录不改变旧记录，也不把旧计算结果冒充新结果。来源hash、参数或内容不符时立即报错，不能触发Tushare请求、修补旧记录或另选来源。

本次内部冻结调用必须明确提供上述目录；新执行单在代码修正验收后填写新run和该调用，不得直接重用§22.5的旧freeze命令。普通公开入口的参数保持原样，本次来源复用不新建长期命令、配置或状态服务。

**保存、取消和恢复。** 新run仍只写批准staging中的现有checkpoints/preparation及原plan。每步完成后保存结果；同参数、同代码续跑直接复用完成记录，不重跑已完成SQL。正在执行SQL时可响应取消并中断，停止后关闭查询、释放写锁，不进入下一步。取消前已经保存的结果保留；SQL或保存失败不标记这一步完成。主程序被强制结束后不会留下另一个准备程序继续运行，恢复依据仍是已保存记录。

进度从当前函数直接报告已读取来源、已处理SQL/文件和当前步骤；保留原进度与取消要求，不伪造完成量。慢处理可以继续执行，0.1秒及其他观察间隔都不是数据传递或SQL完成时限；不得调大原等待时间作为修复。需要停止SQL时沿现有DuckDB中断做法处理，不再启动另一个计算程序，也不引用周/月业务配置。

**读写和性能。** 只读取这50份已保存小记录及25股实际必要文件；来源检查一次、共享文件依旧去重，结果只保存到新run，不写正式Lake或instance。没有新增内存控制、内存测量或专项内存测试。耗时只记录实际来源读取、必要SQL、文件处理及保存，不预报百分比收益；不得为这次修正扫描正式数据、重下来源或跑完整R3公式链。

### 16.3 冻结与身份复用

freeze允许本run已经存在自己的合法准备记录，但拒绝已有不同plan、未知目录或无对应plan的候选/正式提交痕迹。冻结前合并成功单元一次，验证25股/31资产/输入闭包/目标唯一归属及原预算，原子生成唯一plan.json。不得先造能执行的残缺plan再补字段。

若plan已原子冻结但命令在返回前中断，重进相同run/request/实现时只读校验并返回原plan/hash，不再规划、请求源或重写计划。恢复入口读取已有JSON前同样先检查原192MiB计划额度，不能先解析再进入加载器检查；不新增额度或配置。若此run已开始正式提升，返回实际状态并引导promote恢复，不能清空、重新freeze或回到build。不同请求/实现仍拒绝直接接手旧计划。§16.2允许新run引用旧下载结果，但不改变这一计划保护，也不复用旧代码计算结果。

源/原件强身份按唯一文件首次建立一次；同版准备中已有完整强证据且stat版本仍一致时可复用，不能只信存在或mtime。plan绑定这些真实身份和准备摘要。运行内/后续阶段在已确认的稳定前提下，凭同一文件版本及plan绑定复用已核身份，不能freeze已hash一遍，worker又把同一输入全部hash一遍。真正首次使用且没有强证据的文件仍校验一次；复用的输出在重启时按对应范围验证，不hash未使用的潜在库存。

真实内容/版本冲突、新实现或管理员明确改变稳定前提时，停止并报告，不通过stat/缓存掩盖已知变化。休市、无更新任务是本次已确认前提，不周期性查网络、读事件/cursor或扫描数据证明它仍成立；时间流逝本身不使准备成果失效。

### 16.4 候选计算与全链封存

沿现有factor→price→indicator顺序，复用R3同phase worker/连接、输入投影、逐文件/片段记录和单run计量。31资产的每个目标必须有完整候选或合法no-op；结果/state分别覆盖到各自端点，实际未改行/量额保持。取消或崩溃只续未完成后缀，不重新请求数值源。

最后一个完整indicator阶段结束后，seal_repair_candidate_chain汇总本计划全部record/receipt与目标集合一次，验证三阶段齐全、无sample/待提交/缺证明、输出身份及预算。它不再执行业务SQL或公式；成功在原checkpoint.candidate_chain保存绑定摘要、31资产覆盖、完整/候选/no-op数量、实际字节和封存时间。后续dry-run读取此证据，不另跑三个audit来重复计算。

每phase摘要继续只表示本phase完成。全链提升准入由专门汇总结果表达，不能把某phase的completed或all_chain_ready字段手工改真。候选封存后保持不变；正式提升开始后拒绝重新build/audit，明确引导使用同plan的promote恢复，避免对已替换原件重新算旧候选。

## 17. 休市稳定输入、唯一写者与读写边界

### 17.1 不以RUNNING状态代替实际写者判断

本次直接采用管理员已确认的“休市、没有相关数据更新任务”。不开发sensor触发预测，不再读取旧SUCCESS、tick、cursor、continuity欠账来重新证明此前提；不要求sensor必须STOPPED，不运行sensor evaluator，不提出截止时间参数。稳定前提属于本次操作依据，不是通用调度算法。

inspect_repair_writers保留已有的相关资产/job选择与活动run只读查询，修正idle只由实际相关活动/排队run决定，enabled_triggers仅作摘要，不参与拒绝。沿当前Dagster状态枚举查询，不新增状态、回看日期或数据库字段；__ASSET_JOB沿真实asset_selection排除明确不相交对象，其他无法证明不相交的实际相关run报告具体job/run，不猜安全。

正式promote尚有文件待写时，在取得本专项锁后至多调用一次该有界检查；同一命令内不按文件、phase或预览重复查询。准备/freeze/build按已确认前提执行，不另加一次全instance写者审计。只读dry-run和全完成幂等返回不查询写者。中断后重新开始一次写入命令时沿同一边界核对一次，不读取旧事件队列，也不重审市场范围。

若真实发现冲突run、已核实的相交手工写进程或文件版本异常，停止并报告具体证据；不得终止其他任务或用停sensor消除冲突。不为了假想的手工写者反复枚举所有系统进程；同任务竞争由§17.2锁直接拒绝。已有有界检查结果写入本次日志即可，不新增持久化许可对象、签名、续期协议或长期状态表。

正向验收必须证明sensor RUNNING不再阻塞、没有旧cursor/事件/continuity查询、每次实际写入命令最多一轮活动run检查；负向证明真正相交的活动/排队run及同任务竞争仍拒绝。测试使用隔离instance/替身和现有状态合同，不连接正式instance。

### 17.2 锁能保证什么

复用fcntl.flock，在专项正式staging父目录使用一个固定writer.lock约束本专项准备、候选及提升协调器，同时保留原plan锁和父进程监护；隔离测试使用自己的临时父目录。锁文件不存业务状态，退出后内核释放，不能删除锁文件解锁。此锁仅约束本工具，普通任务无更新按管理员确认执行，不声称锁能约束普通job。

实现上沿_promotion.repair_writer_lock复用同一能力锁，补入_execution.execute_repair_candidates，避免不同run同时build或一边build一边promote。_cli.freeze外层持锁，prepare_scoped_repair_inputs接收并向准备worker传递已有父锁句柄，不再次竞争该锁；在同一持锁上下文调用freeze原子落plan后才释放，不能prepare返回先放锁再无锁freeze。worker复用父锁保护及父进程监护，不独立竞争同一锁造成自锁。获取顺序统一为能力锁→plan锁；只读inspect/dry-run不创建锁或目录，不新增锁服务。

正式命令明确run_id，候选/提升还须完整plan；冻结前准备记录是不可执行草稿。同专项竞争拒绝，不开第二协调器。取消后不领新单元，已进入原子替换临界段的文件完成目录同步/状态收尾后退出；本任务worker退出、锁释放，成果保留。仍需写入的恢复沿§17.1核对一次实际写者，随后只读本run记录及所需文件身份；不重核市场、上市池、末端或基准。

删除_promotion._check_window及每文件期限检查、window_guard参数、checkpoint.execution_window写入，promote使用§15.1的writer_guard。_planning不再收集/返回window，准备/freeze删除对应回调。保留原--maintenance-confirmed和正式动作授权，不再要求approval/valid_until；日志时间仅用于观察，不参与计划准入或自动失效。若管理员明确改变稳定前提或出现真实冲突，受控停止并讨论；不因跨阶段、重启、午夜或时钟变化要求新计划/重算。

### 17.3 路径和观测边界

正式Lake只允许/Volumes/datasource/data_lake，候选/准备/提交记录只允许/Volumes/datasource/data_lake_staging的本run。新run形如stock_adj_factor_history_repair/run_id=<新UUID>，不能用R3临时根或旧run。冻结/提升边界核对挂载、同文件系统、目标归属、symlink和可用空间；不能在正式目标旁创建临时文件。

DAGSTER_HOME仅用于读取现有instance状态/已有分区事实；配置读取及数据库查询继续只读，不初始化instance或写探测记录。CLI不import或执行asset job来写文件；不改数据库、分区、事件、sensor/schedule/cursor。此处读Dagster状态不表示修复其他数据库。本轮不新增sensor状态/水位首尾快照审计；以代码和隔离写入计数证明本工具没有状态写入。

RUNNING的sensor可正常tick并自然推进cursor；验收要求本专项对调度/水位写入为0，不要求两次全局状态快照逐字相同，不把其他任务的合法推进回滚或当作本任务失败。

## 18. 全链准入与逐文件正式提升

### 18.1 全链准入，不能只看到一个文件成功

audit_repair_chain_for_promotion只沿plan.units/target_preimages及其record/receipt建立索引，不glob正式Lake或重放业务SQL。必须同时满足：

1. plan/hash、version、实现闭包、25股/31资产、批准日期及固定端点完整；来源和目标路径属于批准根。
2. 冻结目标集合与成功候选/no-op记录集合完全一致，目标只能有一个owner；每条记录有新版完整proof，非sample，无commit_pending/business_pending；三个phase各自覆盖本phase目标，其并集覆盖本计划全部目标。
3. 每条record_hash、proof的plan/实现/规则/范围/依赖摘要、overlay、seed/context和receipt链均匹配；输出hash/实际字节与持久化文件事实一致。缺一条目标或证明即未就绪，不能补造成功。
4. 全链封存摘要绑定排序后的目标/record_hash/输出hash集合、变更行数、候选/no-op数量与字节；没有使用全市场库存或旧v1证明升级。
5. 实际提升还须取得正式写入授权、保留--maintenance-confirmed确认，并满足§17的专项锁、一次实际写者核对及路径/同文件系统/空间条件。没有期限字段；dry-run不能替代正式授权。

candidate_chain封存是现有checkpoint中的一段证据，不是新的Dagster资产或数据库状态。promote --dry-run只读取它及必要绑定，输出plan_hash、整链是否齐全、按资产汇总的将替换/no-op/已完成/待完成数量、字节、完整目标清单引用及停止原因，不默认向stdout倾倒全部文件记录，不重新执行validator/kernel/COPY，也不修复缺失封存或查询写者。

候选输出的强身份由生成/读回时取得；同版稳定输入的有效证据复用。新进程只验证这次要使用的输出/提交记录，建立一次缓存；同一次命令内准入、逐文件提交、最终对账共用，不对同一稳定文件反复hash。第一次正式提交之前，全链必须齐全，不能先提升因子再等待指标候选补齐。

### 18.2 正式逐文件checkpoint

在已有checkpoints树新增promotions/<sha256(target_relative_path)>.json，只有plan内目标可以创建。它是本次正式提交的逐文件checkpoint，不是新长期账本；候选record及业务proof保持原样。每条至少保存：

| 字段组 | 内容 |
| --- | --- |
| 归属 | version、run_id、plan_hash、implementation_binding、asset_key、unit_id、target_relative_path |
| 原证据 | candidate_record_hash、candidate_chain摘要、preimage_sha256、candidate_sha256、candidate_relative_path、candidate_bytes、no_op |
| 提交状态 | PREPARED/COMMITTED/SKIPPED；准备/完成时间；本文件操作前后实际路径和身份 |
| 持久化与计量 | 源/目标同文件系统信息、rename及目录同步事实、输出身份读回证据、候选字节扣减归属 |
| 完整性 | 本条checkpoint_hash，绑定上述字段；不能以exists/size或一个成功布尔值代替 |

总checkpoint保留preparation、candidate_chain、promotion和storage_accounting等明确区块；不新建execution_window许可区块。各写方只合并自己的区块，不丢弃另一区块。不在总JSON中每提交一文件重写全部文件明细，详细进度来自上述独立记录，避免O(目标数²)元数据写入。

runtime.owns_artifact必须按plan目标派生这些路径，并登记合法的准备记录、最终清单和临时JSON；不放宽成任意前缀都可信。未知归属、symlink或真实计量不符仍拒绝，包含0字节未知文件。

### 18.3 一文件的实际提交顺序

以批准的固定排序处理：Raw因子、Silver因子、日线/分钟价格、指标结果、对应state；同一资产内部按逻辑日期/股年及路径排序。目标范围在提交前已冻结，执行期间不发现新目标、不随文件是否存在改变清单。

1. 检查取消、本文件归属和持锁上下文，不重复查询Dagster或比较期限。验证已有正式提交记录；若已COMMITTED/SKIPPED且对应输出事实一致，直接计入完成，不重写。
2. 对待处理目标，核对冻结原件版本/旧hash，以及已验收候选强身份。有效稳定上下文内直接复用已核身份；不能接受第三种内容。no-op要求候选hash等于旧hash且没有候选文件，记录SKIPPED即可，不改正式文件。
3. 写入PREPARED checkpoint并fsync其文件及目录，绑定本条不可变候选record和旧/新hash。这个记录必须在rename前成功；失败不替换。
4. 通过现有存储预留机制持久化“候选源路径即将移出staging”的未结计量，保持最多一个当前文件。候选文件已完整校验/fsync；再核对路径/设备及该文件版本，持有必要文件描述符，调用一次os.replace(candidate, formal_target)。禁止跨卷copy兜底，禁止在正式目标旁写临时文件。
5. fsync正式目标父目录及候选原目录，完成正式输出身份读回。可将已强校验候选hash经同设备/同inode、大小及实际原子rename证据绑定到正式路径；不能仅凭size/mtime继承，也不要求再跑一次Parquet业务SQL。若这些物理证据不足，才对该文件读取一次强身份。
6. 结算候选/staging实际减少的字节，保存COMMITTED及读回证据。若此时状态写失败，不回滚文件、不重新COPY；如实停止并从PREPARED恢复。
7. 发出真实进度，包含阶段、asset/路径、已提交/跳过/剩余数量、实际字节、最后更新时间和已耗时。只有文件持久化并登记后才增加完成量；取消到达原子替换临界段时先完成本文件状态收尾，再退出，不领取下一个。

移动发生在同一文件系统，正式文件内容来自原已验收候选。对已提交的下游依赖，_promotion的只读定位器使用其正式目标作为同一输出hash的所在地；不能再调用要求候选仍在staging的旧reader来判错，也不能把这个定位器用于候选计算、回退到未修原件或绕过proof。具体为_read_record调用runtime.restore_binding时只核证明与依赖归属、不向身份缓存恢复旧preimage；_output_location再读取实际位置的强身份，避免把已提交的新文件误判为旧文件。普通候选reader仍保留原有严格行为。源码/plan不匹配仍停止，不能改实现hash续跑。

提升准入读取计划及输出身份时复用既有取消/进度回调，进度报告真实已核目标数和hash读取字节，遵守原≤30秒门禁，不将“还在hash”计为正式提交。预检、逐文件提交和收尾共用本次身份缓存，不新增扫描或心跳状态。

## 19. 取消、崩溃及恢复状态表

恢复先验同plan/实现和提交记录归属；尚需写入时沿§17取得锁并做一次有界实际写者核对，再按下表处理本文件。全完成后的只读结果核验不查询写者、不要求新确认或期限。只检查当前未结路径及准备复用的输出，不重新枚举Lake、请求源或计算指标。

| 提交记录与文件事实 | 恢复动作 | 禁止动作 |
| --- | --- | --- |
| 无提升记录；正式目标仍为旧hash；候选及全链proof完整 | 正常进入PREPARED并提交 | 未封存全链就先写正式文件 |
| PREPARED；目标旧hash；候选新hash仍在 | 继续同一提交，复用校验/输入/输出 | 重下来源、重建候选或重算原检查 |
| PREPARED；目标新hash；候选已移走 | 验证正式新输出与原提交绑定，补目录同步、计量及COMMITTED | 把目标当input_drift后另造计划，或再次替换 |
| COMMITTED；目标新hash；候选已移走 | 保留成果，计入已完成并跳过 | 重新计算或覆盖同文件 |
| 合法no-op/SKIPPED；目标旧hash=新hash | 只核身份/记录绑定，保持正式文件不动 | 为凑文件数生成/提升空变化候选 |
| 仅时钟变化、跨阶段或进程重启，输入/实现及成果仍合法 | 沿原plan/hash续剩余；已完成文件直接复用 | 人造到期失败、追加截止参数或为时间变化重算成果 |
| 管理员明确改变稳定前提，或发现实际相交写者 | 受控停止、保留成果并报告；讨论实际冲突的处理 | 自行改参数/hash、重算成果或操作其他任务 |
| 目标第三种hash、输出缺失、错归属/错record_hash、未知候选 | 停止，报告具体文件/预期/实际，保留现场 | 删除残留、认领未知文件、吞错误或改hash |
| 非no-op候选缺失且目标仍旧hash，或新目标与残留候选同时出现且无一致提交事实 | 停止并报告不一致；不自动重新生成 | 在已部分提升的混合输入上重新跑build |
| 替换前/后checkpoint写入或fsync失败 | 保留实际文件，报告该边界；下次按PREPARED/目标事实恢复 | 声称全链完成或回滚已替换业务文件 |

候选阶段与正式阶段是不同恢复边界：候选commit_pending表示临时文件提交；本节PREPARED表示正式文件提交，二者不能混用。所有记录保留原plan/hash，不通过改指纹迁移旧成果。

取消及TERM/KILL测试只处理身份已核实的本任务父/子进程。沿R3父监护、进程组、锁和SQL中断能力；父退出后worker退出，锁自动释放。已COMMITTED文件及候选片段不删除。实际最后emit沿原≤30秒门禁，hash/SQL/批次使用现有可取消检查点，不设置新的更紧额度。

计量恢复沿原checkpoint.storage_accounting及未结源路径处理：候选已移出则扣减一次，仍在则不扣；JSON临时文件仅清理本预留拥有的确切路径。不得因为候选搬到正式目录就继续计入staging，也不得重复扣减。账目缺失或实际对不上时才允许对本run重建一次，不默认重扫所有目录。

完成后的重复promote只读本plan及逐文件提交证据并返回幂等完成；不重新执行业务SQL、kernel、COPY或os.replace，不重新取源。数据丢失/真实损坏如实失败，不能把幂等误写成无条件返回成功。

“全部完成”包括收尾报告和总checkpoint完成。如果各文件已经COMMITTED但报告/总完成记录写入失败，续跑只补本run报告和完成记录，不再写正式文件、不查询实际写者；只有报告和总记录也完成后才走完全只读的幂等返回。已声明完成却缺失必要报告视为真实证据缺失并报告，不能静默成功。

## 20. 一次收尾、性能模型与拒绝策略

### 20.1 正式文件收尾

逐文件身份读回已经在提交时完成。最终一次收尾将冻结目标集合与COMMITTED/SKIPPED集合做集合对账，确认覆盖、唯一归属、正式路径/输出身份及实际变更数量；检查失败/未完成为0，再汇总已有读回及候选业务/保留行证据。正常流程不再逐文件重新跑业务SQL、重放公式或第二次整文件hash；只在某条读回缺失/不一致时定位该文件。

生成本run的reports/promotion_manifest.csv与必要的failures.csv：包含asset、目标、状态、旧/新hash、是否实际替换、候选record引用、实际变更行数、批准修改范围、提交/读回时间、reason_code。变更行数和批准范围使用候选阶段已保存的实际事实，不能为导出CSV再扫描行情、重算公式或新做逐行差异计算。无错误时failures可仅含表头；不隐去不一致记录。

逐文件提交失败时，失败明细写本run当前目标、已存在提交状态及原异常，不回滚文件；只使用已有record/已完成条目，不重新查业务数据。若空间、权限或状态写入故障导致明细也无法落盘，保留原异常并附上报告失败原因，从已有PREPARED/COMMITTED事实恢复，不能因补报告覆盖原失败或宣称成功。

本run初次建账、最终归属/计量对账各一次递归扫描；准备/phase切换/预览/轮询/COPY不新增walk。最后一次扫描只覆盖本run产物，已移出的候选由正式提交证据解释，正式Lake不递归扫描。结束报告明确“正式文件已完成、DG事件待R5”，不伪造绿灯，不触发消费者验证job。

### 20.2 性能预算和量测依据

以下候选计算的既有参数保留为阶段记录：plan192MiB、DuckDB2GiB、RSS4GiB、线程2、spill2GiB、候选10GiB、单股片段100000行、消息16KiB及逻辑批次≤64。本次不改候选和正式提升设置。准备步骤按§16.2撤销专项内存限制、采样、相加与验收；不套用候选的2GiB/4GiB，也不新增替代上限或配置。准备仍保留计划体积、路径归属及实际写入空间检查，这些不用于证明或限制内存。

以下F为精确只读依赖文件数，T为唯一目标文件数，C为实际候选数，N为no-op数，T=C+N。正式数量尚未测量，本轮不扫湖来填表。

| 成本 | 预算/读取模型 | 如何取得依据 |
| --- | --- | --- |
| 对象/日期/资产 | 25股、31资产、2,489因子键，逐股范围及固定末端 | 直接复用原范围及审计；日期索引只为真实规划读取一次 |
| 数值源 | 本次直接复用已保存50份结果，新增请求0；只核原参数、字段、覆盖和记录hash一次 | 原记录路径、原record_hash及新run准备记录；不再测连通或比较全市场 |
| 规划/指纹 | F/T唯一清单一次；共享历史必要列/股票关系按输入族复用；强身份按唯一文件一次 | 准备checkpoint统计SQL数、路径数、读入字节、hash字节及耗时 |
| 候选生成 | 原kernel真实所需行，T目标各合并/验证一次；C次文件COPY，N不写 | 实际R3式profile和记录；COPY片段与候选分别计数，不混成目标文件数 |
| staging峰值 | 实际候选、必要投影/重放片段、metadata及受控spill；无备份/源文件全量复制 | footer原体积+小样本压缩/投影实测+增量计量；预留沿原安全系数，读源本身体积不当作必须复制的空间 |
| 正式提升 | C次同卷os.replace和目录同步；JSON/身份读回；无COPY/公式/重放 | 有界临时样本测提交/状态/fsync吞吐；现场按实际字节/文件更新估计 |
| 最终对账 | 目标/提交记录集合一次归并；本run归属/计量一次扫描 | 复用每文件读回和保留行证明；不重扫正式数据集 |

space_required_bytes改按实际需要落盘的候选/投影/片段/metadata及spill测算，保留现行安全系数；不再把全市场只读年度输入体积重复预留。已完成staging成果从剩余需求中扣除。每次COPY前保留轻量disk_usage、预留/RLIMIT及spill配额，不walk；正式rename不复制整文件，计量随候选移出减少。

具体以剩余待落盘候选、投影/片段、metadata和计算阶段尚需spill之和乘原6/5系数，按字节向上取整；既有文件不再重复预留。进入纯提升阶段后不执行DuckDB、无需新spill，不再为已经结束的计算额外预留2GiB；只保留本阶段实际metadata需求及已有未结计量。候选10GiB/实际spill2GiB等原额度仍约束对应阶段，不通过预留模型调整偷偷放宽。测试须覆盖“提升无需再预留整批候选/计算spill”和真实空间不足仍拒绝。

R3实测351.485秒和约1.11GiB只作结构/隔离证据，不能推出正式ETA。开发先测小样本新增准备/提交路径，正式freeze用去重footer/输入行及已有吞吐给出区间估计；源等待、共享大文件和未知阶段明确不确定，运行中显示实际进度，不能伪造剩余时间。

不可接受条件包括：准备又回到全市场年度枚举；同一稳定输入按phase重复扫描/hash；已完成文件再次kernel/COPY/replace；完整文件按25股分别重写；无进度超过原门禁；真实超预算/空间不足/实际写入冲突。命中后停止并定位，不以增加无关审计、缩业务范围或吞异常通过。时间流逝不是拒绝条件。

## 21. R4隔离正反测试及证据要求

只使用项目现有环境、临时Lake/staging、替身及隔离instance；正式路径、网络/token、事件及调度写入均拦截。读取真实生产者/schema和已存在金样本确定夹具，不按消费者查询反推字段。故障输入明确标注；预期值独立于待测实现。

| 项目 | 正向验收 | 反向/必须拒绝 |
| --- | --- | --- |
| 合同/消费者 | v2生产者→准入→候选/指标→全链→提升字段一致；新模块在实现闭包 | v1、缺scope/依赖/证明、错plan/实现、少资产/目标、重归属、错端点；旧源码/计划不能直接执行 |
| 有界准备 | 临时目录放目标25股和无关股票/年度哨兵；所需共享文件正确投影/保留，源单元/库存/锚点去重 | 哨兵文件一旦被枚举为依赖、打开/强hash即失败；漏前序行/seed/context、缺所需源/结果键仍拒绝 |
| 修复校验范围 | 使用原SQL谓词和字面小样本校验目标股；完整文件结构/保留行守恒一次 | 仅过滤一边掩盖覆盖差、丢量额/其他股票、错seed/carry/九转、写出范围外键或冒充普通全市场check |
| 同一程序准备 | 用真实小文件直接走准备函数和冻结入口，复用这批2,489行；各步按顺序完成，故意放慢仍正常返回；没有准备用Popen/整包发送 | 测试若用预设汇总替代被验收的准备函数，不能算通过；禁止恢复旧worker入口、用更长等待时间或内存控制代替修复 |
| 准备来源与恢复 | 新run承接原50份下载结果、保留出处和原hash；取消后同版只续未完成SQL | 禁止Tushare请求；缺记录、错股票/日期、字段或hash不符仍拒绝；不得改旧记录、接手旧计划或旧计算结果 |
| 准备取消与退出 | 真实SQL执行中取消、TERM退出，SQL结束且锁释放；已保存步骤不丢，重启只续后续 | 取消后进入下一步、把失败步骤记完成、残留另一个准备程序或为续跑重下数据都失败 |
| 稳定前提与写者 | RUNNING且无实际冲突run仍可写；freeze无guard，promote的writer_guard返回None可接通；没有期限字段、跨时钟可恢复；实际写入命令最多一轮有界查询，全完成/dry-run为0轮 | 真正相关活动/排队run和本专项竞争仍拒绝；旧事件/cursor/continuity查询、逐文件重复查询、自动操作sensor及时间过期门禁不得出现 |
| 全链准入 | 每目标完整proof/no-op，三阶段集合齐全，纯汇总后才准入 | 只完成factor/price、sample、缺目标/receipt/业务项、第三种hash、手改all_chain_ready，任何一项都不能写正式文件 |
| 正式替换 | 真实临时候选经原子rename成为目标；同卷fsync/身份/计量/COMMITTED完整；no-op不写 | 错根/越界路径/symlink、跨卷、权限/空间不足、错误hash/归属拒绝；不得copy兜底或删现场 |
| 崩溃与取消 | PREPARED前、写后、rename前后、目录同步/COMMITTED前后分别注入；同plan仅续未完成 | 状态失败回滚业务文件、候选丢失后偷偷重算、父退出留worker、取消后领新文件、未持久化即报完成 |
| 幂等与依赖 | 两个以上关联文件部分提升后重启；已提交输出从正式路径按原hash解析；全完成再运行0 SQL/kernel/COPY/replace | 候选已移走误判缺输入、重复扣字节、丢candidate_chain/计量区块、把未提升旧原件当修复overlay |
| 收尾/事件边界 | T与提交/no-op集合、实际字节和CSV一致；正常流程目录扫描仅本run首尾，正式操作替身计数可核 | 旧proof冒充新实现验收、漏失败清单、重复全历史复算、触发普通job/DG事件/serving或操作sensor |

单文件提交/状态机用真实临时Parquet和进程故障测试；完整集合准入可用独立字面元数据夹具验证集合/绑定，并明确这只是元数据层测试，不把替身说成31资产真实计算。至少一条小链使用当前真实候选生产者输出接正式单文件提交器、退出/续跑和读回，独立断言具体价格/保留行/身份；不能用替身绕过被声称验收的文件边界。全31资产真实候选及正式根准入在获准正式执行阶段完成，不为开发测试再重跑完整R3计算链。

开发期间只重跑实际受影响用例。版本固定后跑必要直接回归、源码默认Ruff及致命错误基线、文档检查和diff检查；旧185项、旧32文件指纹及旧25股夹具作为历史，不冒充新v2验收。交付必须列“要求→代码→正/反测试→证据→通过/未完成”，区分静态、单元、隔离、正式事实。

## 22. 开发顺序、正式执行单及完成判定

### 22.1 开发阶段

| 步骤 | 必须落地 | 进入下一步的条件 |
| --- | --- | --- |
| D1 合同纠偏与有界准备接通 | .py的validate_repair_scope_contract/freeze删除强制窗口字段及freeze回调；_planning删除guard和window收集/返回；_cli.freeze接prepare_scoped_repair_inputs，把source_rows/anchors/observed/preparation同次交给freeze；已冻结同run直接只读返回；所有直接消费者同步迁移 | 缺依赖/错绑定拒绝；无窗口字段、无截止参数且真实CLI能接通；已完成准备0重复请求/SQL；未知run拒绝；准备至冻结持锁不中断 |
| D2 唯一写者与候选接线 | .py的inspect_repair_writers仅以实际相关run判idle；_execution接能力锁及v2关系；完整indicator成功后调用seal_repair_candidate_chain；_runtime/_candidates/_indicators复用原缓存/计量/范围proof | RUNNING不阻塞，无cursor/旧事件查询；同任务竞争拒绝；目标缺键、错carry/seed和范围外行改动仍拒绝；缺phase/目标不能封存 |
| D3 正式提升及恢复接通 | _promotion删除_check_window、window_guard、execution_window及逐文件时钟检查，按§15统一writer_guard；_cli增加promote互斥参数/路由；沿§18—§19提交记录、正式输出定位和字节扣减 | 真正相交活动run拒绝；每次实际写入最多一轮查询；临时文件rename前后取消/退出可恢复；dry-run/全完成0写入/0写者查询；不重算、不重复扣字节 |
| D4 收尾及开发交付 | _promotion按已有事实输出CSV；9份直接测试按实际修改验证；原两文档填要求→代码→正反测试→版本证据→完成/未完成 | 只有当前固定代码的必要回归可作新验收；范围和性能计数符合§20—§21，正式未执行明确；按届时明确白名单提交 |

D1—D4细化此前前三个主要步骤的代码整改、正式替换能力和隔离验收，不增加一轮市场审计。D1—D4的旧版交付记录见§22.4；其中“准备可正式执行”的结论已由§22.5实际失败撤回。当前必须先按§22.6修正准备，正式任务暂停。代码固定后只集中跑必要回归；不为每个小修复重跑25股完整公式链。不推送、不改变其他任务脏文件；无源码/字段依据或发生范围外依赖冲突时先报告。

### 22.2 获准后的正式执行清单

每个正式步骤先核对该步授权，不把“可以审计”当“可以写”。一份执行单完整写明以下内容，不复制多个相互漂移的runbook：

1. 当前dev-interface固定实现/提交及完整指纹；25股、逐股日期、688689例外和10月16日末端；管理员已确认的休市、无相关更新任务前提；实际工作目录和已有解释器；只读DAGSTER_HOME来源；正式Lake/staging绝对路径；新run_id；原预算及本次操作授权。代码未验收不开始；没有期限参数或重新核验休市的步骤。
2. **正式准备/freeze。** 当前暂停，§22.6修正完成并报告后再更新执行单。保持25股、as-of/end 2026-10-16及688689起点；内部冻结调用明确传入新run和§16.2旧下载目录，不直接重放旧freeze命令。只写新run准备/staging和plan，不再取源、不先inspect、不加准备内存验收；源引用、profile和计量按§16保存，输出新plan_path/hash、真实F/T和体积。
3. **真实候选。** 同一plan/hash依次build --phase factor、price、indicator --full。正式目标不写；成功片段与文件直接复用。最后封存全链、准备预览清单，不再重复三次业务audit。任一阶段失败停在该处，不带缺口进入提升。
4. **提升预览。** promote --dry-run打印完整清单引用及按资产汇总的变更/跳过/待完成数量、实际字节和停止原因。若预览或容量需要调整执行范围，先确认，不自动推进；正常预览无正式写入、无状态修补、无写者查询。
5. **正式提升。** 在已有明确正式写入授权下，promote --maintenance-confirmed使用同plan/hash。持有本专项能力锁后仅做一轮相关实际活动/排队任务核对，逐文件按§18提交，不逐文件查instance。命令动作仅来自冻结计划，不新增目标。
6. **取消/失败恢复。** 保留日志、候选、提交记录、plan/hash和已替换文件；报告阶段、完成/未完成、当前文件、worker/锁退出及原因。同实现、同plan且没有实际冲突时，用同一promote命令只续剩余；不要求补期限或为时间变化重算。真实输入/实现冲突或管理员改变稳定前提时停止讨论，不能改hash强续。
7. **一次收尾。** 用已有逐文件读回证据与目标集合归并，核对实际修改范围、候选/no-op/提交和空间；输出manifest/失败CSV、耗时和峰值。本任务对其他正式数据、调度状态和水位写入为0，不补DG事件；报告R4文件完成或明确未完成。

正式准备/候选与正式提升可分别授权；执行单须明确本次获准停在哪一步。未知实际文件数和耗时在准备完成后报告，不引用历史13,005/15,743或夹具1,778为本次事实。所有新意外先停下来定位，不用恢复/验收名义扩大数据读取或写入。

### 22.3 此前部分开发证据与本轮开工断点

以下保留2026-10-17的部分开发状态及开工前缺口。它们不代表当前交付状态；本轮依D1—D4补齐的结果见§22.4。

| 已落地部分 | 当前证据及实际限度 |
| --- | --- |
| v2计划/范围/proof合同、年度依赖限25股 | 基础合同和新反例拒绝旧版本、缺范围、错绑定及重算hash后的无关年度文件；原7份消费者仍需最终集中迁移/接线验收 |
| 唯一planning模块、准备单元复用、Gold日期索引与九转计数同次读取 | 临时年度目录哨兵、已完成SQL/强身份复用、错误参数/实现/源版本、未知文件和取消反例通过；尚未接入freeze完整正式入口，不宣称准备退出/续跑全链通过 |
| 因子与指标跨文件关系按实际股票/日期裁剪 | 完整文件结构/保留行仍保留；目标关系不从现有输出反推，缺键反例仍显示2条源/1条结果。SQL在读取时过滤，避免先物化非目标行再删除 |
| promotion模块的逐文件提交和专属恢复定位器 | 真实临时文件正常替换、rename后异常、COMMITTED登记失败、第三种内容及错绑定反例通过；真实日线候选生产者接提交器，独立字面价格和控制股保持通过。这是单文件/状态机验收，不是31资产正式提升验收 |
| runtime checkpoint合并及提升阶段计量 | 已有runtime正反测试通过；正式提升不再重复预留计算spill；完整协调器、全链封存、CLI及最终CSV接线仍待验收 |

2026-10-17工作版本的scoped-current.xml共92项通过；macd-scoped-recheck.xml单项通过，合计93个不同用例。证据目录为/private/tmp/dg_r4_development_20261017/，版本绑定见其中current-development-evidence.json。早先independent.xml保留18通过、1失败的记录：新增作用域SQL漏写AS导致解析失败；已修正，并先以四列真实SQL投影的小样本验证范围/缺键，再单独复跑原失败MACD用例通过，没有重跑92秒的日线/分钟公式组合用例或25股完整链。旧R3结果仍仅作旧版证据。

开工时撤回了--maintenance-until、旧SUCCESS/continuity深审和窗口续期方案，明确必须删除代码中的强制窗口/回调对象要求，并补齐CLI、能力锁及全链封存。上述内容已在本轮实施，不能将撤回的方案重新列为待确认项或前置卡点。

93项旧证据仍仅支持当时的部分实现，本轮不提升其结论。正式修复及必要DG登记完成后，再依§23清退专项工具；不在中途中断恢复能力，不重新扫描市场或复审已定范围。

### 22.4 原开发和隔离验收记录（2026-10-18正式准备失败前）

| 已确认要求 | 实现位置 | 正向及反向证据 | 结果 |
| --- | --- | --- | --- |
| 仅25股/31资产，依赖有界，原范围/公式不变 | 合同v2、_planning及_candidates/_indicators的修复关系 | scope/旧版本/重hash扩围拒绝；无关年度哨兵不读；真实日线候选控制股保持；独立MACD首根字面结果、范围关系2条源/1条结果仍拒绝 | 通过，未正式生成31资产真实候选 |
| 删除期限和重复调度审查 | .py、_planning、_cli、_promotion | 无maintenance_window/valid_until/execution_window/window_guard生产引用；CLI拒绝未批准截止参数；RUNNING允许，真实QUEUED任务拒绝；实际提升每次只核一轮，dry-run/全完成0轮 | 通过，无sensor/cursor写入 |
| 准备/freeze接线、成功单元复用及原计划预算 | _cli._freeze、prepare_scoped_repair_inputs、RepairPreparation、freeze | 真实CLI接准备和冻结；替身仅代源及SQL元数据。50次基础源调用，注入中断后总51次、首股2次不重下，已冻结重入0新增请求/0分区重读；锁从准备持有至落plan；超192MiB先拒绝、不读JSON；已进入提升时返回实际PROMOTING并引导promote，不误报仍是新冻结 | 通过，网络真实请求0 |
| 候选锁、全链封存与禁止错误阶段重入 | execute_repair_candidates、seal_repair_candidate_chain | 实际协调器/子进程配元数据协议替身，完整phase接通封存、缺price拒绝；同plan锁互斥；单phase/sample不冒充全链；已有promotion后不能回build/audit | 通过，元数据测试不宣称公式全链验收 |
| 原子替换、取消/崩溃后只续剩余 | _promotion及runtime.restore_binding的正式定位分支 | 真实临时Parquet生产者→提交器、独立价格及保留行；rename后异常、登记失败、第三种hash拒绝；两文件取消后仅续剩余；proof不向正式恢复缓存注入旧身份；全完成0替换 | 通过，正式Lake写入0 |
| 状态/报告故障不回滚成果 | _write_reports、正式提交记录及元数据收尾 | 全文件已提交、报告失败后只补报告/总记录，不查写者/不改文件；提交失败CSV区分ATTEMPT_FAILED与实际checkpoint状态，保留原异常 | 通过 |
| 本任务进程退出及锁释放 | _execution父监护、继承的plan/能力锁 | 真实子进程取消、checkpoint失败后续跑；TERM/KILL父退出后worker及本任务孙进程退出、锁释放 | 通过，只处理隔离任务进程 |
| 非必要不重复、没有正式操作 | 唯一planner、范围proof、缓存、增量计量、已完成分支 | 退出旧全市场覆盖helper及其旧消费者；准备/完成结果不重请求/SQL/COPY；预算/空间反例保留；本轮无全局数据扫描、正式网络请求、Lake/staging/instance写入或调度操作 | 通过 |

证据目录：/private/tmp/dg_r4_completion_20261018/，汇总acceptance.json包含120个去重通过用例、各自JUnit来源及34文件实现指纹。final-core.xml为105通过；final-real-producer.xml为4通过；final-process.xml中4通过及2个夹具目录不符失败，后者按其既有/private/tmp合同仅重跑为final-termination.xml的2通过。此前完整执行器回归17通过、候选回归31通过不额外计入本表，旧R3和旧93项亦不混算。

末次只补了同run恢复入口的两点：_planning在读JSON前检查既有计划额度；_cli对已进入提升的run返回实际状态并引导promote。仅重验该入口的两个真实CLI成功/续跑用例及一个稀疏超额反例，最后结果为final-freeze-complete.xml的3通过；最初反例夹具的父目录/临时根设置错误及修正结果均保留。另补最终协调器接封存的2个小用例（final-coordinator-seal.xml）及提升后build/audit均拒绝的2个反例（final-stage-boundary.xml）。按影响面分批重跑，没有再次跑全套或25股完整公式链；具体版本差异在acceptance.json明确记录。

开发中先前失败证据不删除：沙箱禁止ps导致的进程测试失败，以获准本机隔离方式重验；正式恢复旧身份缓存导致的失败在promotion-new-before.xml，修正后取消/续跑及第三种内容拒绝通过。测试中的源/SQL/计划加载替身与真实文件/进程边界分别标明，不能把元数据测试解释为正式输入验收。

本轮源码默认Ruff、致命错误基线和diff检查通过；9份专项测试可正常收集，文档检查另登记于交付。没有安装依赖、建立分支/worktree、重载定义或实施工具清退；其他任务改动保留。CodeGraph已执行impact/callers及修改后的sync/status，影响收敛到8个专项模块、9份直接测试和原两文档，没有跨子系统依赖调整。

**当时的交付结论已撤回其中“准备可以正式执行”的部分。** 120项原结果保留，但CLI准备测试替代了实际准备调用，未覆盖本次卡住的步骤。后续§22.5已有正式失败，必须先按§22.6修正并做直接验证，不能继续引用本节宣称没有障碍。 R5必要DG登记和§23工具清退保持后续顺序，不夹带推进。

### 22.5 本轮正式执行单与实际进展（2026-10-18）

**目标与授权。** 管理员本轮要求“提交修改，然后按照方案，继续推进”，据此执行§22.2的准备/freeze→factor/price/indicator真实候选→只读提升预览→正常后的正式提升→一次收尾。范围固定为总方案§2的25股/2,489批准因子键及本LLD§2的31资产；只有688689.SH日线基准扩至2021-01-27。末端2026-10-16、分钟15:00；已确认休市无相关更新任务，不新增期限或重复核验。未知文件、真实写者、真实合同/范围冲突、预算超限立即停在当前阶段。R5登记、事件、serving、Prod、周/月链路、sensor状态/水位和专项工具清退均不操作。

**固定版本与证据。** 执行启动时dev-interface的HEAD为af43a9029，本轮17文件暂被并行任务混入该提交且8份专项源码与已验收版本一致。随后该任务自行拆开误混提交，仅提交其自身3文件；本任务复核暂存17文件及源码指纹后已独立提交355ee217c。执行所用源码与最终355ee217c一致，未改写其他任务提交，未推送。执行前34份实现指纹与/private/tmp/dg_r4_completion_20261018/acceptance.json全部一致，复用120项隔离验收，不重跑完整公式链。当前工作区其他改动保留；不重载定义。原范围/末端/基准审计沿§14—§16原证据，不重新扫描市场或请求价格历史。

**当次执行的环境、路径与预算（历史，不再作为准备要求）。** 工作目录/Users/congming/github/goldenshare/lake_console/orchestrator，现有.venv/bin/python3；DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home，CLI只读事务查询已注册分区及正式提升开始时的相关在途run。Tushare沿现行TushareResource，token来自现有环境，不输出、不改配置。Lake=/Volumes/datasource/data_lake；staging=/Volumes/datasource/data_lake_staging。两根无symlink、同卷，初始可用空间2,923,885,355,008字节。原RepairBudget保持plan 192MiB、DuckDB 2GiB/2线程、总RSS 4GiB、spill 2GiB、candidate 10GiB、stock batch 100,000行、进度30秒；实际容量由本次准备/预览输出，超限不自行放宽。预计基础因子请求50次，实际文件数与耗时未测，不用夹具推算。

**当次run与命令（仅保留历史，不得作为修正后的续跑命令）。** 新run_id=cd61cbdb-f1c0-4e27-bbc7-e17f3dfd18a7，run_root=/Volumes/datasource/data_lake_staging/stock_adj_factor_history_repair/run_id=cd61cbdb-f1c0-4e27-bbc7-e17f3dfd18a7；原计划、旧R3及其他任务目录均不动。stdout/stderr按阶段分别保存至/private/tmp/dg_r4_completion_20261018/formal-<phase>.log（首次创建，后续异常重入另编号）；执行单完整34份指纹及命令参数在同目录formal-execution.json，不含token。

```bash
cd /Users/congming/github/goldenshare/lake_console/orchestrator
export DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home
.venv/bin/python3 -B -m orchestrator.defs.bootstrap.stock_adj_factor_history_repair_cli freeze --scope 000430.SZ:2025-12-29:2026-07-03 --scope 000615.SZ:2025-12-29:2026-07-03 --scope 000691.SZ:2026-01-05:2026-07-03 --scope 000697.SZ:2025-11-27:2026-09-22 --scope 000793.SZ:2026-06-22:2026-07-03 --scope 000908.SZ:2026-03-11:2026-07-03 --scope 001331.SZ:2026-06-26:2026-06-29 --scope 002012.SZ:2026-07-06:2026-09-22 --scope 002117.SZ:2024-06-25:2024-11-14 --scope 002200.SZ:2025-12-12:2026-07-03 --scope 002713.SZ:2025-12-30:2026-09-22 --scope 002742.SZ:2025-12-10:2026-07-03 --scope 002822.SZ:2025-12-30:2026-07-03 --scope 300091.SZ:2026-02-12:2026-09-22 --scope 300093.SZ:2025-11-20:2026-07-03 --scope 300125.SZ:2025-12-29:2026-07-03 --scope 300159.SZ:2025-12-24:2026-07-03 --scope 300176.SZ:2026-08-21:2026-09-07 --scope 300506.SZ:2025-12-22:2026-07-03 --scope 600016.SH:2023-06-01:2023-06-21 --scope 600165.SH:2025-12-10:2026-07-03 --scope 600717.SH:2026-06-23:2026-07-03 --scope 603221.SH:2026-08-18:2026-09-22 --scope 688109.SH:2025-09-25:2026-09-22 --scope 688689.SH:2026-06-29:2026-07-07 --as-of 2026-10-16 --end 2026-10-16 --daily-basis-start 2021-01-27 --run-root /Volumes/datasource/data_lake_staging/stock_adj_factor_history_repair/run_id=cd61cbdb-f1c0-4e27-bbc7-e17f3dfd18a7 --maintenance-confirmed
# freeze成功输出的原plan_path、原plan_hash原样用于以下动作：
.venv/bin/python3 -B -m orchestrator.defs.bootstrap.stock_adj_factor_history_repair_cli build --plan PLAN_PATH --expected-plan-hash PLAN_HASH --phase factor --full
.venv/bin/python3 -B -m orchestrator.defs.bootstrap.stock_adj_factor_history_repair_cli build --plan PLAN_PATH --expected-plan-hash PLAN_HASH --phase price --full
.venv/bin/python3 -B -m orchestrator.defs.bootstrap.stock_adj_factor_history_repair_cli build --plan PLAN_PATH --expected-plan-hash PLAN_HASH --phase indicator --full
.venv/bin/python3 -B -m orchestrator.defs.bootstrap.stock_adj_factor_history_repair_cli promote --plan PLAN_PATH --expected-plan-hash PLAN_HASH --dry-run
.venv/bin/python3 -B -m orchestrator.defs.bootstrap.stock_adj_factor_history_repair_cli promote --plan PLAN_PATH --expected-plan-hash PLAN_HASH --maintenance-confirmed
```

准备/候选仅写本run staging；正式提升才按冻结清单逐文件替换Lake。每阶段成功才进入下一阶段，不加inspect或重复业务audit；预览容量或范围有冲突先汇报。正式提升持能力锁后只核一轮相关写者，no-op不写，按§18持久化提交意图、同卷os.replace、fsync和读回。失败/取消保留全部证据及已提交文件，按原plan/hash仅续剩余，不重下成功片段、不改旧指纹、不清根、不回滚。最后只归并已有记录生成manifest/failures，不全局扫描或重算公式。

**当前进展：STOPPED_BEFORE_FREEZE。** 已发起上述唯一一次freeze，25份区间来源和25份锚点保存成功，区间共2,489行。factor规划worker未完成任何profile，尚无plan.json、checkpoint.json或candidates目录；正式文件替换、事件和sensor操作均为0。没有重复下载或重试整条命令。

**本次新阻塞与停止证据。** _planning.run_repair_preparation_phase把约196,243字节真实请求交给Popen.communicate(input=initial, timeout=0.1)，首次超时后设initial=None。当前解释器的subprocess.Popen._communicate仅在input非空时登记stdin可写事件；若首次超时发生在发送完请求之前，后续轮询不再发送余下字节，也不关闭stdin，worker的sys.stdin.read等待剩余输入/EOF。重新核对测试后确认：CLI准备测试把实际准备调用替换成了预先准备的汇总结果，没有真正执行两个程序传数据这一步；先前“只是测试数据较小”的解释不准确。原120项不能证明实际准备可以完成，其他已覆盖结果仍保留，正式准备完成结论不成立。这是本任务实现缺陷，不是源数据变化、内存不足或正式Lake错误。

身份核实后的本任务协调器84749收到TERM，现有退出保护清理worker85109；两者已确认退出，能力writer.lock已确认释放。50份来源、原request绑定及实现指纹和日志原样保留；没有改写旧hash或清理目录。具体记录为/private/tmp/dg_r4_completion_20261018/formal-stop.json、formal-stop-result.json及formal-freeze.log。

**当前处理。** 任务保持停止。管理员已要求按§16.2改为同一个程序完成准备，明确本次不做内存控制；原“只修两程序通信、调大等待或先验收内存”的做法撤回。本轮只修正文档，尚未实施代码或重启任务；开发顺序见§22.6。

### 22.6 本次准备修正的开发与验收结果（2026-10-18）

方案修订提交79cad8958后，管理员已授权“先修改代码，然后仅做需要的测试”。本轮按下表第2、3步开发和隔离验证，只创建临时测试run，不创建正式run或运行正式数据处理；完成先报告，不自动恢复正式任务。

| 步骤 | 落地内容 | 完成条件 |
| --- | --- | --- |
| 1 文档修正 | 原两文档撤销准备专用程序拆分、2GiB/4GiB门禁及内存测试；明确已有50份来源复用、当前停止事实及旧结论撤回 | 当前口径无矛盾，已完成记录与待开发明确分开 |
| 2 准备代码修正 | 仅_planning和_cli：当前程序直接顺序调用，删除Popen/communicate及_inspect_worker；内部调用明确接收旧来源目录，新run记录来源；接上真实进度、SQL取消、保存和恢复 | 无准备内存参数/检查、无旧发送分支；源请求0，旧run/hash不改；公开CLI参数及其他模块不变 |
| 3 直接隔离验收与报告 | 修改tests/test_stock_adj_factor_history_repair_planning.py，用真实临时输入走新准备函数，复用已下载内容；覆盖慢处理、取消、退出、续跑和来源拒绝 | 不替代本次被验收步骤；来源损坏/错范围拒绝；正式根/网络写入0、内存专项测试0；只重跑直接受影响测试并记录结果 |

本次代码文件白名单比§14.3原R4范围更小：stock_adj_factor_history_repair_planning.py、stock_adj_factor_history_repair_cli.py、tests/test_stock_adj_factor_history_repair_planning.py及本两文档。原候选/指标/正式提升模块、普通资产/调度、共享资源和其他任务均不改。若实际发现必须改白名单外文件，先报告具体原因，不顺手扩围。

CodeGraph explore/impact及当前源码已核对prepare_scoped_repair_inputs→run_repair_inspection→准备调用，CLI冻结入口和直接测试为消费者。图对动态调用和测试不完整的地方已由源码补核；删除内部准备入口不改变公共CLI。既有准备函数本就可以直接调用，改动不是把两程序等待换成另一种两程序等待，也不另建执行框架。

验收不再包含内存峰值、额外内存预算或为证明占用而做的实验；不以性能理由新增批次/并发/时限，不跑全仓或25股完整公式链，不补市场审计。只记录本次必要步骤耗时与实际完成数，未测收益不作承诺。完成后更新原文档逐项说明结果和未完成项，正式执行继续停在原断点，待后续指令。

**本轮完成情况。** 上表第2、3步已经完成，源码/测试及本记录未提交。只修改两份准备/入口源码、一份直接测试和原两文档；没有改候选/指标/提升模块、全局配置、普通调度或其他任务。

| 要求 | 实现及必要验证 | 结果 |
| --- | --- | --- |
| 同一个程序完成准备 | _planning.run_repair_preparation_phase直接调用inspect_repair_phase；删除Popen/communicate及_cli._inspect_worker。真实临时因子Parquet通过当前函数读取和SQL，PID保持当前程序 | 通过；未替代被验收的准备步骤 |
| 撤销准备内存控制 | 删除准备的resource/ps、RSS字段/相加/拒绝及专项memory_limit；统一连接使用现有正常配置。两个入口的进度消费者均改读completed_sql，不再取已删RSS字段 | 默认Ruff、致命错误基线及直接进度用例通过；未做内存专项测试 |
| 来源复用及错误拒绝 | read_saved_repair_sources读取明确旧目录，逐记录核原绑定/record_hash/范围，写入新run的source_origin。6个缺记录、坏hash、错代码/日期/字段/请求反例拒绝；新旧实现指纹不同仍可合法承接下载结果 | 通过；无网络请求、不改旧记录/hash |
| 慢SQL及取消 | 真实SQL故意超过0.1秒仍返回42；实际长SQL取消后终止，连接可继续读回42。单独本任务测试进程TERM退出130，锁释放，已保存42直接复用，仅未完成步骤执行并得到43 | 通过；生产准备不再启动另一程序，测试用临时资源 |
| 实际下载内容及恢复 | 只读取原51个小JSON到/private/tmp副本；25股、2,489行区间因子、25个10月16日因子。新run导入50记录并实际完成因子准备，在daily前按测试约定取消；重入时factor没有再次执行，50条来源及已完成factor记录保留 | 通过；phase调用为factor、daily、daily，整段因子准备只执行一次；原下载副本全部hash不变 |

必要测试只跑tests/test_stock_adj_factor_history_repair_planning.py：27项15.19秒通过；末次仅迁移inspect进度消费者，单独补测1项0.55秒通过，没有重跑27项。共28个不同用例。旧CLI冻结测试仍仅验证入口/锁/状态，SQL汇总使用替身，不能把它算为31资产实际准备通过；本次实际SQL依据上表真实临时文件及真实下载内容验证。

证据目录/private/tmp/dg_r4_prepare_fix_20261018/，necessary-tests.xml、progress-consumer.xml、actual-download-preparation.json和acceptance.json分别保存用例、实际数据及最终三文件指纹。实际数据测试的临时输入生成0.611秒，准备和取消续跑共0.320秒；这些不是正式Lake耗时或后续全部步骤的估算。没有请求源、扫描正式数据或计算下游指标，正式文件写入/事件/sensor操作均为0。

**结论范围。** 这次出错的准备调用、来源复用、取消和续跑已修正并通过直接验证；没有运行真实31资产完整候选或正式文件替换，不把当前结果扩成整项R4完成。正式任务保留原断点，不自动恢复；后续执行使用新run、明确旧来源目录并记录当前新指纹，不能原样重放§22.5的旧命令。

### 22.7 修正后继续正式任务的执行单（2026-10-18）

管理员最新指令“提交，然后继续推进正式任务”授权按§22.2继续准备/freeze、factor→price→indicator真实候选、提升预览、正常后的正式替换及一次文件对账。范围仍为25股/31资产/2,489批准因子键，截止2026-10-16/分钟15:00，688689例外不变。直接采用已确认休市、无相关更新任务前提；不增加期限、重新审计市场或请求源。R5事件、serving、Prod、sensor状态/水位及工具清退均不操作。

固定代码98b0817c（本次5文件），28项直接验证及实际下载内容测试沿§22.6证据，不再重跑。完整34份实现指纹、授权和环境记录在/private/tmp/dg_r4_formal_resume_20261018/execution.json。准备没有专项内存检查；计划192MiB、候选10GiB、spill及后续候选计算的既有参数不在本次改变范围。任何真实输入/实现/范围冲突、权限/空间错误或对应阶段超限停止报告，不改旧hash或强行放行。

新run_id=157bb543-51f1-43c1-9080-d2a9ee45d9e8，run_root=/Volumes/datasource/data_lake_staging/stock_adj_factor_history_repair/run_id=157bb543-51f1-43c1-9080-d2a9ee45d9e8；source_root固定为/Volumes/datasource/data_lake_staging/stock_adj_factor_history_repair/run_id=cd61cbdb-f1c0-4e27-bbc7-e17f3dfd18a7。旧目录只读，按§16.2导入原50份下载结果， source=None确保不能请求Tushare。新来源记录、准备、计划和候选只写本run正式staging；正式替换仅由原promote按冻结目标执行。两正式根同卷、无symlink，本次初始剩余空间2923862462464字节。

工作目录/Users/congming/github/goldenshare/lake_console/orchestrator；解释器现有.venv/bin/python3，DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home。只读instance沿现有_readonly_instance（已注册分区及正式替换开始时的一轮实际相关写者）；不重载定义。一次性/private/tmp/dg_r4_formal_resume_20261018/prepare.py只构造已批准25股范围，并调用现有_freeze(args,scopes,None,source_root=固定旧run)；不复制源下载、规划SQL或写湖实现，不增加公开CLI参数/配置或长期命令。

```bash
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg_r4_formal_resume_20261018/prepare.py
# 使用准备成功返回的原plan_path与plan_hash，依次执行：
.venv/bin/python3 -B -m orchestrator.defs.bootstrap.stock_adj_factor_history_repair_cli build --plan PLAN_PATH --expected-plan-hash PLAN_HASH --phase factor --full
.venv/bin/python3 -B -m orchestrator.defs.bootstrap.stock_adj_factor_history_repair_cli build --plan PLAN_PATH --expected-plan-hash PLAN_HASH --phase price --full
.venv/bin/python3 -B -m orchestrator.defs.bootstrap.stock_adj_factor_history_repair_cli build --plan PLAN_PATH --expected-plan-hash PLAN_HASH --phase indicator --full
.venv/bin/python3 -B -m orchestrator.defs.bootstrap.stock_adj_factor_history_repair_cli promote --plan PLAN_PATH --expected-plan-hash PLAN_HASH --dry-run
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B -m orchestrator.defs.bootstrap.stock_adj_factor_history_repair_cli promote --plan PLAN_PATH --expected-plan-hash PLAN_HASH --maintenance-confirmed
```

各阶段stdout/stderr单独保存在该临时证据目录formal-prepare.log、formal-factor.log等，不覆盖旧日志；只有上一步成功才进入下一步。不再运行额外inspect或三次业务audit。异常时现有保护退出、释放锁并保留所有已完成片段/文件，报告准确位置；同版未完成工作按原run/hash续跑。最终只归并既有提交与读回记录，不重复计算或扫描正式数据。实际数量、文件变化和结果在此节补记。

**当前状态。** 正式准备已成功，50份下载记录复用，区间因子2,489行，源请求0；新plan_path=/Volumes/datasource/data_lake_staging/stock_adj_factor_history_repair/run_id=157bb543-51f1-43c1-9080-d2a9ee45d9e8/plan.json，plan_hash=124b37e739fa490828428ed4038c96557eecaff89765fb7fac9d9312c172f1b8，原hash不改。实际输入26,586文件，目标15,788文件，plan 40,221,246字节，目标原体积合计2910004068字节；完整按资产数量见/private/tmp/dg_r4_formal_resume_20261018/plan-summary.json。因子候选702/702完成，用时32.212秒，Raw/Silver合计4,978处键值修改（同一2,489键分属两资产）；结果保存在formal-factor.log及factor-result.json。价格候选1,649/1,649完成，用时230.153秒，changed_rows=799,128，no-op文件11，峰值RSS 2,047,524,864字节；结果保存在formal-price.log及price-result.json。指标阶段已完成325/325组计算、13,437/13,437个逐文件候选（其中4,352个no-op，changed_rows=1,517,157），用时4,573.323秒；但所有批次完成后，等待worker关闭连接并返回finished时，父子进程RSS达到4,334,190,592字节（4.03653GiB），超出既有4GiB 39,223,296字节（37.406MiB），被repair_rss_budget_exceeded停止。checkpoint为FAILED且all_chain_ready=false，尚未封存全链，不能进入预览/提升或标记正式验收通过。全部15,788个目标均已保存逐文件完成证据，合计no-op 4,363个、待替换11,425个；未重新下载，正式替换/事件均为0。协调器及worker已退出，现有writer.lock和plan锁只读核对均已释放。停止证据见/private/tmp/dg_r4_formal_resume_20261018/interrupted_report.md及interrupted-state.json、indicator-interrupted.json。计划/hash、来源、候选及日志全部保留；不自动续跑、不改代码/预算或hash，先讨论退出阶段内存门禁和已有成果接续方式，后续仍需全链汇总、预览、正式替换及一次文件对账。

### 22.8 本次6GiB续跑（2026-10-18，管理员已批准）

**目标、授权和范围。** 管理员明确“使用6G的上限来继续推进任务”。§22.7的15,788个目标逐文件完成记录和325组指标计算结果全部保留，续跑只复用这些结果并完成尚未执行的全链汇总、预览、正式替换及一次文件对账。范围、日期、25股、31资产、2,489因子键、688689例外及R5/Prod/serving/sensor排除项不变。此次6GiB是本任务明确授权，不再沿用“不得套用周/月Raw额度”来阻止该调整。

**当前代码及必要性。** execute_repair_candidates中两个RSS检查都读取本模块RepairBudget构造器的max_rss；该构造器已支持具名参数，原默认4GiB。worker仅上报RSS，实际超限判定在协调器。原34份源码身份、plan_hash及候选证明均未变化；修改默认源码会使原计划的实现身份失效，本次没有必要修改源码或迁移证明。采用一次性执行脚本，仅在调用原CLI的当前程序内把执行模块使用的构造器设为functools.partial(原构造器,max_rss=6*1024**3)，调用结束或异常后finally恢复；不替换SQL、计算、验证、hash、文件或状态函数，不改变worker源码。脚本只放本任务/private/tmp证据目录，任务结束不留下长期入口。

| 配置 | 来源、值及生效位置 | 消费者、边界和失败处理 |
| --- | --- | --- |
| 本次max_rss | 管理员本轮授权；6,442,450,944字节；一次性脚本具名传给既有RepairBudget | execute_repair_candidates的等待及批次返回两处检查共用；超过6GiB仍受控停止、清理本任务worker并保留成果。开始日志记录原4GiB和本次6GiB，退出恢复原工厂，无env、数据库、配置文件或全局默认变化 |
| 其他参数 | 原RepairBudget逐字段不变 | DuckDB2GiB、2线程、spill2GiB、candidate10GiB、plan192MiB、批次/消息/进度保持原值；正式提升沿原实现，不增加新的计算或内存门禁 |

**改动及影响面。** 仅本节及原方案记录口径；一次性执行脚本与直接隔离测试放/private/tmp/dg_r4_formal_resume_20261018。正式Python源码、API/CLI、definitions、catalog、字段、公式、依赖矩阵均不改。CodeGraph explore/impact已核对RepairBudget、execute_repair_candidates、load_repair_plan、worker、候选封存及promote；动态CLI调用由当前源码补核。其他任务修改不处理。

**执行和恢复。** 使用原run_id=157bb543-51f1-43c1-9080-d2a9ee45d9e8、plan_hash=124b37e739fa490828428ed4038c96557eecaff89765fb7fac9d9312c172f1b8；不freeze、不改plan或旧记录。现有项目.venv/bin/python3 -B运行一次性脚本，脚本透传原build --phase indicator --full参数。现有恢复函数先验证有效receipt/候选再跳过；325组计算及13,437个文件的kernel/COPY/业务验证新增量必须0，不能为了生成阶段摘要重算。原锁、父进程监护、取消、hash和损坏拒绝完整保留。失败沿同一run/hash保留现场；真实数据/范围/实现冲突或6GiB超限仍停止报告，不自行继续放宽。

**性能与最小验证。** 基础源请求0、公式重算0、候选重写0；恢复仅读取当前计划及其已绑定记录/输出身份并按运行上下文复用，随后沿§22.2完成一次封存及原预览/提交；不全局扫库或重测真实连通。已有指纹和配置构造器审计直接复用。仅补隔离小样本：原默认仍4GiB、本次6GiB且其他字段相同；两处RSS检查在4GiB以上6GiB以内可完成、超过6GiB仍拒绝并退出；异常恢复原工厂；真实临时候选续跑不执行kernel/COPY/业务验证，错误hash/范围/损坏仍拒绝。用字面RSS替身验证边界，不分配6GiB试验，不重跑全套或25股计算链。实际正式恢复耗时未知，按日志如实记录，不用旧计算时间外推。

**正常后续。** 原指标阶段完成并真实封存后，按§22.2运行同plan/hash的promote --dry-run，正常则promote --maintenance-confirmed。正式写入仍为逐文件同卷原子替换、读回、checkpoint；结束合并原提交记录和报告一次对账，不再重算。每步日志另存，不覆盖§22.7失败现场；最终实际结果补回本节。R5事件和工具清退不执行。

**本次验证及执行记录。** 5项直接隔离用例通过：原默认及异常恢复；等待与批次返回两处各验证5GiB通过、7GiB拒绝并确认worker退出；成功候选续跑kernel/COPY/业务校验新增均0，错hash/越界/坏候选仍拒绝。首跑3通过，另外两项只因测试正则未跨多行stderr匹配而失败，生产拒绝语义正确；改为核对worker_failed前缀和确切candidate_drift异常后，仅重跑这两项并通过。记录见execution-6g-tests.xml、execution-6g-corrupt-assertion.xml及execution-6g.json；临时执行脚本Ruff和文档完整性检查通过。没有修改正式源码或默认预算，准备按同run/hash、6GiB续跑原指标阶段。

**正式执行结果及新的停止位置。** 6GiB已经生效，原run/hash/34份源码身份不变。325组计算及13,437个指标候选全复用，新增kernel_windows/copy_calls/business_validations均0；等待/批次采样峰值4,524,720,128字节（约4.214GiB）。真实全链封存通过，chain_hash=a5e9cdb7eb42f5149a934094bea24a44158513f66f4be4602246a10a099adf8a；31资产/15,788目标的预览与原清单完全一致。正式提交已处理全部目标：11,425个COMMITTED、4,363个SKIPPED，逐文件完成记录齐全，failures.csv失败行0；candidate_bytes=0、spill_bytes=0、pending为空。跨资产changed_stock_rows合计2,321,263，不等于唯一源行数。

在全部文件提交和_write_reports之后，runtime.storage.reconcile()抛repair_unowned_artifact，未写最终FILES_COMPLETE_EVENTS_PENDING，当前promotion仍PROMOTING。只读定位：promote_repair_files新建的RepairRuntime未装入indicator_tasks，终态owns_artifact仅从indexes取这份清单，空集合误拒了本任务已生成的合法指标receipt。首个命中inputs/indicator_replay/56a94b73805caca5fbde41d5adcbc536a20cdca80ddfb001420a287f0278ee85/segment-1.json（4,298字节，非symlink）；它对应当前计划唯一一项120分钟MACD/KDJ任务，且task.json已引用。此次定位仅看该run元数据和一份marker/receipt，没有复扫行情。

协调器/worker退出、writer.lock及plan锁均已释放。新冲突按原约束停止；**数据文件已修复，任务收尾尚未验收通过**。不删除该合法片段，不篡改完成状态或旧hash，不回滚/重写已提交文件，不重新下载、计算或生成候选。建议仅修正清点时从当前冻结计划取得一次完整任务清单，再沿原提交记录完成剩余清点及结束状态；该修正尚未实施，待讨论其方案和原计划/提交证据承接方式。事件、Prod、serving、sensor及工具清退均为0。详细记录见/private/tmp/dg_r4_formal_resume_20261018/promotion-interrupted.md、promotion-interrupted.json、file-results.json及formal-promote.log；正式逐文件清单在原run的reports/promotion_manifest.csv，此前失败现场完整保留。

### 22.9 收尾清点的最小修正与本次结束状态（2026-10-18，已授权）

**目标和根因。** 管理员已批准修正文档后修复并完成收尾，明确复用已有结果、不重新下载/计算/重写已修复文件。§22.8已完成全部15,788目标。错误在最后reconcile：promote_repair_files新建RepairRuntime后未像候选协调器那样从冻结计划调用indicator_replay_tasks，owns_artifact终态读取空列表，遂误拒合法segment记录。现有提交单元测试的字面样本没有指标片段目录，未覆盖这个真实边界；本次必须补有实际marker→receipt→output引用的小样本，不能替换掉归属检查让它通过。

**源码最小修改和影响。** 只改stock_adj_factor_history_repair_promotion.py：在取得原锁、按原规则处理实际写者后、创建RepairStorageLedger之前，通过现有indicator_replay_tasks(plan)填入当前上下文一次；沿现有函数缓存，不改_runtime叶子模块、不新增其对计算模块的依赖。不在dry-run或已结束幂等返回前做这项额外工作。只新增这几行初始化和tests/test_stock_adj_factor_history_repair_promotion.py的直接回归，另更新原两文档。CodeGraph explore/impact已核对入口、CLI、任务生成、上下文、归属清点及测试；没有日常asset/job/sensor、Prod、API/前端或依赖矩阵变化，不新增配置或长期CLI。

**原计划及结果承接。** 原plan绑定34份源码，直接修改提交模块后用新源码重开旧promote会被现行实现身份检查正确拒绝。因此本次先保持原源码不变，使用/private/tmp/dg_r4_formal_resume_20261018内一次性收尾脚本，在原load_repair_plan完整校验、原能力锁及plan锁下建立RepairRuntime，调用原indicator_replay_tasks装入清单，再只执行原提交函数最后未完成的步骤。顺序为：原audit_repair_chain_for_promotion验证全部COMMITTED/SKIPPED及输出/读回绑定；确认原报告与完成记录对应、failures为空、计量pending为空；原RepairStorageLedger.reconcile清点本run；原persist写FILES_COMPLETE_EVENTS_PENDING及完成数。任何未提交/RECOVER/缺证明/真实漂移一律拒绝，不调用_commit_file、build、COPY、kernel或源请求，不重写报告/提交记录/正式文件，不手填一个成功标志代替核对。原plan/hash/候选证明及全部逐文件记录不变，不跳过或替换身份验证。

该脚本只是补齐本次遗漏的调用上下文并执行原收尾步骤，不成为第二条修复主链或长期恢复框架。正式收尾使用98b0817c绑定的原源码；日志同时保存脚本身份和原34份源码身份。收尾完成后才在原位置应用上述初始化修正，再运行直接回归；这时不再启动修复命令、不把新源码冒充原计算版本。保留98b0817c及原plan/提交事实供后续登记独立读取，不改旧hash以迁就工作区代码。

**执行、读写及失败边界。** 同原run_id=157bb543-51f1-43c1-9080-d2a9ee45d9e8和plan_hash=124b37e739fa490828428ed4038c96557eecaff89765fb7fac9d9312c172f1b8。工作目录、现有.venv/bin/python3 -B及正式根沿§22.7。只有当前run的checkpoint清点/结束状态允许写；Lake文件只按已有提交身份读回一次，报告只读；不访问网络或正式instance，不查写者（文件均已提交，沿原函数该分支的0次查询规则）。进程上限沿已确认6GiB，不新增其他限制。取消/异常释放原锁，保留已提交文件和所有报告，不清目录、不改旧记录；清点不一致或其他新错误按原规则停止，不能重写计量强行通过。

**性能与证据。** 源请求、SQL、公式、COPY及正式文件替换新增均0。只对本run已封存15,788个目标的提交/读回证据做一次接续核对，复用预览和原CSV；只做尚未完成的一次run目录元数据清点，不扫描市场或Lake目录，不重跑完整性审计。此前预览/提交同类核对约分钟量级，仅作预计1—3分钟依据，不设新的硬耗时门禁。实际记录耗时、hash文件/字节、现有函数字节清点结果、状态写入和0重算/0重写，不为报告重复取源或复核。

**正反隔离验证和顺序。** 先用临时根验证本次仅收尾脚本：真实旧提交入口在冷上下文、有合法指标marker/receipt/output时复现unowned错误，补齐上下文后能通过；所有文件已提交才允许收尾，部分未提交、未知文件、未被marker引用的片段、缺失marker或symlink仍拒绝，拒绝时不写完成状态；成功后目标身份及原plan/报告不变。隔离样本只证明提交与归属合同，不声称公式或31资产完整链重新验收。正式收尾通过后应用几行源码修正，在同一真实promote入口验证冷上下文成功及上述禁止项；只跑受影响的小用例，不重跑25股/全仓。默认Ruff、致命错误基线、文档完整性检查和显式文件diff对账按现有要求执行。若中断，继续当前一步；已经结束的正式run不重复执行正式命令来测试幂等。

**交付条件。** checkpoint.promotion.status=FILES_COMPLETE_EVENTS_PENDING、completed=15,788；11,425 COMMITTED/4,363 SKIPPED、失败0及原文件证据保持；清点通过、无pending、锁释放；源码修正及隔离回归通过。结束状态表示R4文件修复完成，DG事件仍待R5，不写事件/serving，不操作Prod、sensor或工具清退，不包含其他任务改动。

**实施和验收结果。** 本节方案先落文档；保持原34份源码身份后，6个收尾脚本隔离用例通过（另只重跑加强后的4项反例），正式仅收尾脚本退出0。原load_repair_plan检查不变，原audit核对全部已提交输出及CSV，补齐indicator_tasks后原reconcile通过，persist写入FILES_COMPLETE_EVENTS_PENDING/completed=15,788。11,425 COMMITTED、4,363 SKIPPED、文件失败0不变，原报告大小/mtime不变；candidate_bytes=0、spill_bytes=0、pending为空；锁释放。日志时间跨度约79.99秒，RSS峰值5,555,863,552字节（约5.17GiB），未超过6GiB。仅一次接续身份读取18,271文件/3,006,276,129字节；清点沿原函数字节统计，未为补文件数再扫目录。下载、业务SQL/公式、COPY及正式文件替换新增均0。

完成后才修改_promotion：锁内、创建计量前增加原indicator_replay_tasks(plan)调用，共5行；没有改_runtime、API/CLI或默认预算。新回归在修改前已真实触发同一repair_unowned_artifact，修改后4项新增及2项既有直接回归共6通过，覆盖冷上下文合法记录、未知/未引用零字节文件/缺marker拒绝、报告失败接续及全完成返回不重写。临时脚本6项隔离验证同时覆盖部分未提交和symlink拒绝。默认Ruff、致命错误基线、文档完整性及diff检查通过；CodeGraph explore/impact与sync/status完成，边界/依赖矩阵不变。源码mtime晚于正式完成日志已验证，没有让新源码冒充原plan计算版本；当前不再重开该run或执行修复命令。

完整逐项对账、实际版本及指标见/private/tmp/dg_r4_formal_resume_20261018/finish-report.md与finish-result.json；正式完成日志formal-finish.log，回归证据finish-tests.xml、finish-rejections.xml、census-before-fix.xml、census-after-fix.xml。旧失败现场保留。原4GiB和后续清点停点仅供追溯；R4正式文件和结束状态均完成，R5事件及工具清退仍未执行。本轮提交范围只有提交模块、对应测试及原两份文档，不推送，其他任务改动保留。

<a id="23-专项工具清退与证据保留"></a>
## 23. 专项工具清退与证据保留（第7步，已完成）

### 23.1 目标、时机及责任边界

本工具仅为本次DG 25股修复服务，任务结束后不保留为日常CLI或通用修复平台。清退的必要条件是：R4正式文件修复及§20一次对账完成；后续必要DG登记和验收完成；本run没有未完成文件、待补登记或仍需使用工具的恢复动作。这些结论直接引用已有完成记录，不再请求源、算公式、扫正式Lake或重做完整性审计。

R4正式文件修复及R5登记验收均已完成，分别见§22.9和§24.10；31项登记已完整保存，当前没有待补文件、登记或恢复动作。管理员已批准按本节实施第7步。周/月首个真实日常交付仍待原窗口验收，但当前日常链没有引用本工具，不作为保留本工具的条件。本专项没有其他系统的数据修复或发布任务，清退条件不追加其他任务。

清退只改专用源码、专用测试及原两份文档中的活动入口说明。没有配置中心、数据库schema、部署、服务重启、sensor操作或新清退命令；不建立保留天数、到期任务、自动清理状态表或权限登记。

### 23.2 专用模块、入口及直接消费者清单

以下路径相对lake_console/orchestrator，现有专用实现合计9个，均已实现且完成本次用途；按逐文件清单清退，不使用前缀递归删除：

| 删除候选 | 清退前必须消除的直接依赖 |
| --- | --- |
| src/orchestrator/defs/bootstrap/stock_adj_factor_history_repair_cli.py | python -m专项入口、inspect/freeze/build/audit/promote路由及仍有效的运行说明 |
| src/orchestrator/defs/bootstrap/stock_adj_factor_history_repair.py | 专项scope/budget/plan/证明合同、冻结器、实现闭包及writer检查；登记/报告若仍需调用它则先完成对应工作 |
| src/orchestrator/defs/bootstrap/stock_adj_factor_history_repair_execution.py | 专项worker/协调器、子进程启动模块路径及协议引用；确认本任务进程已退出 |
| src/orchestrator/defs/bootstrap/stock_adj_factor_history_repair_runtime.py | 专项上下文、身份缓存、计量及checkpoint消费 |
| src/orchestrator/defs/bootstrap/stock_adj_factor_history_repair_candidates.py | 专项因子/价格候选生成及reader；不删除它调用的日常价格核 |
| src/orchestrator/defs/bootstrap/stock_adj_factor_history_repair_indicators.py | 专项指标重放/片段/证明适配；不删除它调用的日常指标核 |
| src/orchestrator/defs/bootstrap/stock_adj_factor_history_repair_planning.py | 专项有界准备及准备worker入口 |
| src/orchestrator/defs/bootstrap/stock_adj_factor_history_repair_promotion.py | 专项提升、正式恢复定位器、清单汇总及能力锁实现 |
| src/orchestrator/defs/bootstrap/stock_adj_factor_history_repair_events.py | §24的31资产完成登记已完成；随本专项退出，不下沉为日常服务 |

本轮CodeGraph impact/callers及当前源码检索均未发现9个模块之外的生产调用方；直接引用只在这9模块和下列10份测试内。现有CLI使用python -m入口，没有包命令注册。动态worker模块字符串在本清单内同步退出；没有前端/API或跨子系统消费者。若实施时出现新的共享调用方，报告具体依赖，不按文件名猜“都是临时的”，也不顺手删除调用方或下沉成新的通用平台。

现有直接测试共10份：tests/test_stock_adj_factor_history_repair.py，以及同前缀_candidates.py、_execution.py、_runtime.py、_indicators.py、_replay.py、_full_chain.py、_planning.py、_promotion.py、_events.py。只删除专用于该工具的夹具、协议和恢复测试；其中独立字面价格/公式断言按下一节处理后才可删除，不能整批按前缀先删。

repair_implementation_files的34文件是计算/校验指纹闭包，不是清退范围。stock_daily_qfq.py、stk_mins_qfq.py、stock_daily_trend_channel.py、stk_mins_qfq_macd_kdj.py、qfq_nineturn.py、nineturn_formula.py、stock_factor_price_checks.py，以及共享checks、paths、schemas、partitions、DuckDB和普通历史采集能力均保留。日常asset/job/sensor定义、保留数据集和sensor状态/水位不动。

### 23.3 独立金样本与执行证据保留

| 对象 | 清退处理 |
| --- | --- |
| 正式Lake中的因子、价格、指标结果/state | 全部保留；不删目录、不还原旧值、不重新导出或生成副本 |
| Dagster历史、已有分区、检查/物化记录、sensor状态及水位 | 保留；清退不调用instance写接口，不清理数据库 |
| 新修复run的原plan/hash、source_rows/anchors及其必要数值来源、实际修改清单和失败/收尾报告 | 原样保留并在原文档登记准确路径及版本；不能只保留hash而删除唯一数值依据 |
| 解释完成结果/恢复边界所需的receipt、候选record/proof、正式提交checkpoint、日志及版本证据 | 原样保留，包含证明已提交正式输出所需的绑定链；清退源码不改变既有JSON/CSV/hash |
| 旧R3计划、候选/重放片段、receipt/checkpoint及历史报告 | 不改不删，保留旧版本身份，不冒充新验收 |
| 其他候选、spill、临时文件及staging目录 | 不随代码清退删除；本次没有产物删除授权，不递归清空run根、专项父目录或其他任务目录 |

现有日常独立金样本tests/test_stk_mins_qfq_formula_golden_contracts.py、test_stk_mins_qfq_macd_kdj_formula_golden_contracts.py、test_stock_daily_trend_channel_formula_golden.py、test_qfq_nineturn_formula_golden.py和test_nineturn_formula.py全部保留。清退前核对专项中的test_seven_frequency_literals_and_quantities、test_macd_replay_uses_price_candidate_and_literal_first_bar、test_all_seven_frequencies_share_literals_and_carry_across_years的独立业务断言：普通金样本已等价覆盖的直接复用；确有独有断言则移入相应现有普通测试，直接调用日常核，保留字面预期与来源，不引用将删除的专项夹具/模块。不为清退重跑一条完整修复链。

证据仍放原位置，不做文件备份/快照、不修改旧指纹，也不新建证据存储服务。以后若确需删除执行产物，须明确哪些确切路径已不被证据链/登记/恢复引用再单独处理，不夹带进本次代码清退。

### 23.4 清退顺序、读写范围和中断处理

1. **引用既有完成事实。** 在原两文档记录R4实际完成、必要DG登记验收及无需恢复的证据引用；有未完成项就保留相关工具，不重复查行情或跑任务来“证明完成”。
2. **做一轮直接引用核对。** CodeGraph callers/impact加源码检索，仅围绕§23.2的9模块/10测试、模块字符串和登记消费；不借机审计全仓或全部调度。引用是空还是未消除应写清楚，不能凭文档结论删除。
3. **迁移必要金样本后清退专用代码。** 以当前dev-interface精确文件白名单删除/修改，检查动态import/worker模块字符串和测试收集引用同步清零。保留共享实现和无关未提交改动，不创建分支/worktree，不新增旧入口兼容壳。
4. **执行有限的隔离验证。** 静态引用、测试收集和现有日常定义的隔离加载证明没有悬空import；只运行确实受迁移影响的独立金样本/直接回归。不加载正式code location，不访问正式instance/Lake，不请求Tushare，不运行已删除的修复命令。
5. **更新关闭记录并按授权提交。** 原两文档保留目标、实际范围、实施版本、证据路径、清退文件及验证结果；活动步骤标记已完成/工具已退役，历史命令明确不可再执行，不增加新runbook。不推送、不部署、不清理执行目录。

清退期间若中断，文件改动由Git当前差异说明；继续处理白名单剩余项，不重复修复业务数据。发现未知调用方或共享依赖则停在该文件并报告，不恢复整套旧入口或删除共享能力来绕过。源码清退不触碰执行产物，因此不需要设计新的数据删除/回滚/续期状态机。

清退成本仅为上述文件和直接引用的静态读取、必要测试收集/隔离加载及有影响的金样本回归；源请求、业务SQL、行情文件hash、Lake目录扫描及正式写入均为0。不新增内存、并发或耗时上限；实际耗时记录即可，不用市场规模估算代码清退成本。

### 23.5 清退验收清单

| 检查 | 正向结果 | 反向保护 |
| --- | --- | --- |
| 工具及引用退出 | §23.2的实际专用模块和命令入口退出，包含R5届时新增的登记模块；生产调用/动态模块路径及测试收集无悬空引用 | 尚有DG登记/恢复依赖则不提前删；不得留兼容入口或定时自动运行入口 |
| 共享与公式保留 | 普通定义隔离加载正常；共享核/检查/分区/路径和独立金样本仍可用；必要迁移断言通过 | 不把34文件指纹闭包或所有含repair名称的实现当删除清单；不以删测试掩盖断言丢失 |
| 正式数据及证据 | 变更白名单只有专用源码/测试和原两文档，原执行证据引用保留 | 测试拦截正式路径、instance写入和网络；任何清目录/改旧JSON/hash/事件/sensor操作均不得发生 |
| 中断与范围 | 白名单内部分改动可继续收尾，无关任务差异保留 | 未知调用方停止并报告；不能为清退重跑bootstrap/修复或清空staging |

本节的完成前提已经满足；实施及验收按下节的准确位置推进。§1—§22及§24保留历史设计和执行依据，原修复/登记命令仅供追溯，不再执行，也不因源码清退而改原plan/hash。

### 23.6 本轮实现位置、测试迁移和执行约束

本轮只删除§23.2的9模块和10份专用测试；只在现有test_stk_mins_qfq_formula_golden_contracts.py及test_stk_mins_qfq_macd_kdj_formula_golden_contracts.py保留独有断言。不改日常生产核、配置、job、sensor、catalog、schema或路径。原两份文档更新实施结果；周/月总方案及两份LLD仅纠正文首和当前边界中仍称R3暂停的过时状态，注明当前25股修复完成；其中有日期的历史暂停记录不批量改写。

| 专项独立断言 | 保留位置和具体调用 | 字面预期及拒绝错误的依据 |
| --- | --- | --- |
| 七频价格、数量、首时刻及量额 | 现有QFQ金样本新增一例，直接调用build_canonical_gold_stk_mins_qfq_select_sql；只造一个股票、一个交易日、1/5/30/60分钟临时输入，复用同批因子 | 1/5/15/30/60/90/120分别241/48/16/8/4/3/2行，首时刻沿原专项字面表；10×1.5/2=7.5，量额总量分别按原源集合守恒。已有普通测试继续证明四价和不合法因子拒绝，不重复搬一套相同断言 |
| MACD/KDJ第一根字面值、七频及跨年/停牌承接 | 现有MACD金样本新增一例，直接调用write_gold_stk_mins_qfq_macd_kdj_rows；每频率仅3个实际行情行，按2023→2024→2025无行情承接→2026分三次写入临时根 | close从5到7.5，原字面六值0.19943019943019943/0.039886039886039886/0.3190883190883191/60/53.33333333333333/73.33333333333333；2025的state除日期外等于2024，2026继续原状态而非重新初始化。下一根EMA/六值用12/26/9、9/3/3独立有理数手算，expected只写字面值，不调用生产helper生成 |

输入字段以现有普通测试的schema/行构造器及实际日常生产者为依据，不能引用将删的专项夹具。MACD普通测试现有调用及新增调用均显式传本测试临时temp_directory，沿当前DuckDBConnectionSettings其他默认值，不接触正式默认临时目录；这只是隔离测试设置，不新增生产配置或额度。

读写与预算：只读源码和可信完成报告，19份源码/测试删除、2份普通测试修改及5份原文档当前状态/结果同步；正式行情读取、SQL、源请求、Lake/staging写入和正式DG调用均0。测试SQL仅在临时根，QFQ每种输入最多241行、MACD共21个源行；没有全市场或日期×检查循环。重复/中断后只处理Git白名单剩余文件，保留已迁移断言；最后验收只是静态引用、测试收集、一次隔离定义加载及两份受影响金样本回归，不重新运行修复链或R5登记。

执行顺序沿§23.4：先完成本文和原方案的状态/位置说明；迁移上述断言；精确删除19文件；运行两份金样本（同时完成直接相关测试收集）及一次普通Definitions隔离加载，再跑默认Ruff、致命错误基线、文档/diff检查。隔离加载只构造定义，不运行job/check/sensor、不初始化资源；使用本任务临时DAGSTER_HOME、无真实token的环境，并拦截网络、正式路径打开/写入、DagsterInstance获取。失败只修本清单遗漏；出现未知共享依赖或计划冲突就停止报告，不扩展清退。

收尾在本节记录实际文件、命令、测试数和耗时，并按白名单提交；CodeGraph在删除后sync/status。其他任务dirty内容和正式证据不在本轮变更名单中，不推送、不重载或部署。

### 23.7 第7步实施与验收结果（2026-10-18）

第7步已完成：以23b227fed为清退前版本，删除§23.2列明的9模块和10份专用测试；只改两份普通金样本，以及原方案/LLD和周/月三份文档的当前状态。没有保留兼容命令、把旧工具下沉或新增日常服务；日常生产源码、公式核、资源设置、catalog和资产身份均未改。原19文件的具体版本仍可从Git追溯，历史执行命令已停止使用。

| 原硬口径 | 实际落点及新证据 | 结果 |
| --- | --- | --- |
| 修复/登记完成才清退，不重验数据 | 直接复用§22.9、§24.10及清退前复核报告；没有再打开原plan/CSV、重下源或重新计算 | 通过；原R4/R5材料、Lake、staging和DG事件不改不删 |
| 精确退出9模块/10测试 | 按§23.2逐文件删除；源码/脚本/配置检索模块名、FactorRepairScope、approved_repair_asset_keys和register_repair_completion均无匹配 | 通过；无日常调用方或命令注册残留；无前端/API或跨子系统变更 |
| 独立金样本保留 | QFQ普通测试新增七频字面价格、行数、首时刻及量额；MACD普通测试新增七频、原六个字面值、2023→2024→2025无行情state→2026继续计算；原普通金样本保留 | 通过；不引用已删夹具，expected独立手算，不改生产算法 |
| 直接测试及正常变化 | .venv/bin/python3 -B -m pytest -q tests/test_stk_mins_qfq_formula_golden_contracts.py tests/test_stk_mins_qfq_macd_kdj_formula_golden_contracts.py | 9 passed、19 subtests passed，2.29秒；包含现有错误因子/不完整窗口拒绝和合法跨年/无行情日期承接 |
| 普通定义可加载 | 临时verify.py defs构造并validate_loadable；180资产可加载，核对7个保留资产、4个周/月job、2个Silver sensor | 通过，约1.7648秒；网络、SQL、正式路径和instance获取拦截均未触发；没有运行job/check/sensor或重载正式定义 |
| 静态及范围 | 两份修改测试默认Ruff，DG src/tests致命错误基线；19文件删除后codegraph sync/status为up to date | 通过；只提交本轮26文件，不推送，其他任务改动保留 |

有一次不必要的扩大：临时验证脚本曾收集整个DG测试目录，5,753项完成收集、23处报stock_suspend_confirmed_test_support找不到。这些是其他专项需要专用启动器的测试，与本次删除无引用关系。本轮没有修改这些测试、补模块或绕过其启动要求，也没有把这次收集写成通过；收回到原§23.4要求的有限验证，两份相关金样本的实际运行已经完成其收集，无需重复跑全目录。原失败记录保留在collect.log/collect.json，不作新增清退门槛。

本轮证据目录/private/tmp/dg_step7_retirement_20261018：golden.xml保存实际金样本结果，defs.log/defs.json保存隔离定义加载，collect.log/collect.json保留上述扩大收集的失败。没有新增长期测试框架或源码权限登记。小样本成本仅临时21条指标源行及每种最多241条的价格源行，不外推市场耗时或增加内存/耗时上限。中断/最后验证的成本均只限白名单差异、直接测试和定义构造；未重跑R3/R4/R5。

另发现其他任务未提交的docs/datasets/price-adjustment-business-semantics-v1.md第95行有3个旧源码/测试链接，仍把专项描述为暂停。它们是说明引用，不是程序调用或本轮活动入口；按保留其他任务改动的要求，本轮不修改该文件，交付时明确指出应由该文档任务同步。没有把相对链接尚待同步说成全仓文档语义已经全部通过，也不为此扩大代码清退范围。

本轮正式源请求、行情SQL/读取/hash、Lake或移动盘staging写入、事件写入、sensor/水位、部署/重载均0。源码清退不删除执行产物，原完成记录继续可供查看。周/月首个真实Raw→Silver交付仍等原周一19:30窗口，与本工具退出无依赖；本专项没有其他开发或清退待办。

## 24. R5完成登记：审计、实现细节和验收（已完成）

### 24.1 本轮审计依据与结论

本节只设计如何把已经完成的25股修复记入DG，不设计第二次文件修复或历史分区补绿。本轮管理员明确“现有完成记录可信，可直接采用”。因此采用原完成记录中的数量、校验结论和文件身份，不为登记重读行情、重算公式、重新hash文件或逐份验证候选证明。

| 当前事实 | 本轮实际核对的依据 | 对R5的直接约束 |
| --- | --- | --- |
| R4已经完成 | 原run的checkpoint.promotion及reports/promotion_manifest.csv；§22.9的finish-result.json/finish-report.md | 15,788目标=11,425 COMMITTED+4,363 SKIPPED，失败0；不再运行prepare/freeze/build/audit/promote |
| 原结果和当前工作区代码版本不同 | 原plan绑定98b0817c的34份源码；收尾后5行修正已提交b476f1bcc；execution.load_repair_plan会验证当前源码 | R5直接读取可信完成材料；不调用旧loader，不修改原hash，也不把当前源码冒充当时计算版本 |
| 31资产身份和布局仍在 | 当前LAKE_ASSET_CATALOG及其路径/分区定义；本轮按原CSV资产集合逐一匹配31项 | 只引用既有资产，不加asset/check/job或修改catalog |
| 文件分区不等于DG分区 | 实际record中年度分钟文件partition_key=year=2025；catalog和assets/stk_mins.py、stk_mins_qfq_macd_kdj.py仍按交易日分区 | 不把year=2025、股票代码/年或unit.calendar_dates登记成交易日分区；原unit的calendar_dates共8,743日，包含非修复日期，不能直接展开 |
| 已有校验是本次范围的证明 | _runtime.business_proof/restore_binding、_candidates.validate_repair_business_file、_indicators的实际business_validation，以及每类取1份的真实候选/提交记录 | checks.blocking=true是专项校验摘要，未列出逐个普通check的全市场结果，不能直接变成这些check的成功事件 |
| 当前观察记录为空 | 沿现有_readonly_instance，设置只读事务，31资产各fetch_observations(limit=1)，返回0条，约0.7409秒 | 可规划31条新观察记录；不据此声称旧物化/check不存在。本轮不扫描这些历史 |
| API和消费者均可明确 | 本机Dagster 1.13.26的report_runless_asset_event支持AssetObservation；stock_period_update.report_completion_events已有同类写法 | 直接采用API，不复用周/月特定字段和消费者，不为31条说明创建真实job或改Dagster库 |

CodeGraph已使用explore、impact、status，覆盖promote→提交记录/报告、report_file_events、report_completion_events、周/月补事件调用与直接测试；当前源码补核catalog、proof、sensor和本机Dagster接口。当前读取观察记录的生产消费者是周/月Raw两资产的完成通知；本专项31资产不在其监听范围。相关因子/指标修复及Prod九转sensor监听既有指定job的成功，另有日常sensor读物化、检查和文件事实；本节不产生这些事件或run状态。没有业务API、前端或跨子系统依赖改动。

本轮只读证据在/private/tmp/dg_r5_design_20261018/current-evidence.json，含31项catalog/check身份、实际分资产完成数及31次观察查询结果。官方依据：[外部资产事件API](https://docs.dagster.io/api/dagster/external-assets-instance-api)、[资产观察记录](https://docs.dagster.io/guides/build/assets/metadata-and-tags/asset-observations)。官方描述用于确定事件含义，本机源码和现行生产者用于确定实际可调用参数；不凭线上新版本猜测本机能力。

### 24.2 目标范围和事件含义

**本次选择31条AssetObservation，每资产1条，partition=None，记录“该资产在本次25股修复中的完成结果”。** 这是资产级说明，不声明整个资产刚被重新生成，也不改变其交易日分区定义。R5完成只表示本次修复已登记，不表示重新建立了所有历史分区的普通物化/check或全市场ready状态。

管理员已确认可以采用这种供人查看的记录。DG能识别观察事件并保存、展示其内容；“25股修复完成”等新增内容由本专项定义，目前没有程序消费它们，不触发后续任务，也不改变数据行数、文件数、分区物化或检查状态。原生事件历史会增加31条记录，不能把观察事件数量与数据行数或物化次数混为一谈。

查看位置已在当前DG页面核对：Catalog→选择资产→Events→Filter→Type选择Observation，点击对应事件查看说明和Metadata。例如gold_stock_daily_qfq的页面是http://127.0.0.1:3000/assets/gold_stock_daily_qfq?view=events。正式登记后只抽看1条代表记录，核对资产、修复数量、范围和证据引用是否可读；不逐资产点击31遍，不新建前端页面或自动化UI测试框架。

原文件数量由现有CSV归并如下；R5事件数按资产数计算：

| 既有资产（名称沿§2，频率逐项展开） | 资产/观察数 | 目标文件 | COMMITTED | SKIPPED |
| --- | ---: | ---: | ---: | ---: |
| Raw/Silver adj_factor | 2 | 702 | 702 | 0 |
| gold_stock_daily_qfq | 1 | 1,383 | 1,372 | 11 |
| 七频分钟QFQ | 7 | 266 | 266 | 0 |
| 日趋势结果及state | 2 | 2,766 | 2,766 | 0 |
| 日线QFQ九转 | 1 | 1,383 | 100 | 1,283 |
| 七频分钟MACD/KDJ结果 | 7 | 301 | 301 | 0 |
| 七频分钟MACD/KDJ state | 7 | 5,719 | 5,719 | 0 |
| 30/60/90/120分钟九转 | 4 | 3,268 | 199 | 3,069 |
| 合计 | 31 | 15,788 | 11,425 | 4,363 |

R5不补普通绿色check，也不新建一个“修复check”绕过原检查。现有完成证明及其范围通过观察记录的metadata引用即可；SKIPPED数量明确表示无需改文件，不冒充新写入。本节不顺带修复旧物化/check的历史缺项。若以后另有建立历史分区ready的目标，应另行说明依据与必要性，不能混入本次31条完成登记。

### 24.3 原材料读取、一次归并及记录内容

固定来源：

- run_root=/Volumes/datasource/data_lake_staging/stock_adj_factor_history_repair/run_id=157bb543-51f1-43c1-9080-d2a9ee45d9e8。
- run_id=157bb543-51f1-43c1-9080-d2a9ee45d9e8，plan_hash=124b37e739fa490828428ed4038c96557eecaff89765fb7fac9d9312c172f1b8。
- chain_hash=a5e9cdb7eb42f5149a934094bea24a44158513f66f4be4602246a10a099adf8a；原数值来源、计算身份及结果均不改。
- 首次只读plan.json、checkpoint.json、reports/promotion_manifest.csv和reports/failures.csv。原plan约40.22MB，只解析一次；CSV逐行汇总的是文件元数据，不是行情明细。

读取函数只完成消费这些材料所需的核对：根目录/文件无symlink且归属固定run；run/hash相同；R4已到FILES_COMPLETE_EVENTS_PENDING/completed=15,788；candidate_chain的资产/目标/替换/跳过数量与原CSV一致；failures无数据行。CSV只允许这31资产、COMMITTED或SKIPPED，目标路径与原plan的target_paths一一对应且无重复、无漏项，candidate_record_hash及输出hash保持非空且格式正确。原完成记录可信，不重新读取31,576份候选/提升JSON来证明它们曾经通过，也不校验26,586份输入或当前34份实现身份。

原proof、readback和chain作为已完成的证据引用，不重新运行restore_binding、audit_repair_chain_for_promotion、RepairStorageLedger或任何业务check；不检查Lake目录、文件mtime/内容或重新比对全市场。若消费材料本身出现缺项、错run/hash或矛盾，报告具体材料并停止，不重修数据或重算“补证据”。

每条AssetObservation仅使用一个本专项metadata键goldenshare/adj_factor_history_repair，值为小型JSON，字段如下；不借用周/月COMPLETION_METADATA_KEY：

| 字段 | 来源和准确含义 |
| --- | --- |
| version | 登记内容格式1，仅供本专项记录和恢复，不是业务schema或配置版本 |
| run_id、plan_hash、chain_hash、asset_key | 原run、原plan、已封存chain及当前归并项 |
| target_files、committed_files、skipped_files、failed_files | 该资产的实际文件数量；failed_files=0，前三者相加关系明确 |
| validation_scope | 固定文字“本次25股批准范围，范围外行未改；未重验全市场普通检查”，对应§15.2；原准确股票/日期/端点由scope_reference指向plan中的该asset unit |
| scope_reference、manifest_reference、proof_reference | 原plan/asset、原CSV及checkpoints/candidates和checkpoints/promotions目录引用；不复制完整历史、文件列表或大proof进入事件 |
| ordinary_checks_reported | false；不把专项checks.blocking=true解释成普通check通过 |
| token | 对以上字段按既有repair_hash计算，再附入JSON；计算时不包含token自身。同一内容的恢复沿用同一token，不引入随机值或当次登记时间 |

description使用“25股修复完成：本资产替换X个文件，无需修改Y个文件；范围和依据见附带记录”。不要把跨文件行数相加写成dagster/row_count，也不把CSV路径冒充数据文件的dagster/uri或在运行metadata重写column_schema。登记发生时间使用真实DG时间；R4完成时间及修复末端保留在原证据中，不伪造日更时间。

登记内容由上述字段确定后，对内容计算一个token，用于同一run/资产的重复调用识别。token仅对这条小型JSON计算，不是行情hash、不改plan_hash。已经确定的31条内容保存在R5报告，续跑不重新读取/归并原CSV和plan。

### 24.4 DG写入、取消、记录失败和恢复

新建同run的reports/r5-registration.json，保存version、原run/hash/chain引用、31条确定的登记内容及token、各条实际storage_id、完成数和最后更新时间。这只是本次登记及恢复报告，不是新的日常状态表、资产或服务；不改原checkpoint的R4终态，不覆盖原CSV/failures或旧日志。R4的EVENTS_PENDING是R4当时的结束事实；R5是否完成以31条实际观察记录和这份报告说明。

顺序固定：

1. **只读预览。** 给出31个asset key及内容、各资产替换/跳过数、读写清单；默认dry_run=True，写DG事件为0，不创建正式R5报告、不打开写锁。预览输出可保存在本任务/private/tmp目录并供同次正式登记复用，不重复归并源材料。尚有R5报告则直接识别当前进度，不重建另一批内容。
2. **一次登记只允许一个本任务程序。** 复用原repair_writer_lock，锁内读取/保存R5报告；正式入口不调用任何文件修复函数，也不扫描其他任务或全局job状态。只为避免本任务重复登记取得锁，不把其他任务是否RUNNING当成R5门槛。
3. **逐资产写并立即读回。** 每条之前检查取消。先查该资产最新观察记录、保存其storage_id作为本次写入前的位置，再保存这条待登记内容；随后调用instance.report_runless_asset_event(dg.AssetObservation(...))，读回准确内容和实际storage_id，立即原子保存到R5报告。第一条就是正式清单第一项，不造“测试成功”事件；读回成功才继续其余30项。
4. **DG已写、报告未保存时只补记录。** 恢复时，已保存storage_id的条目按ID批量读回复用；待登记条目仅查该资产在保存位置之后、恢复时最新位置之前的观察记录，匹配完整内容及token。找到一条即补保存ID，不再发事件；同token但内容不同或多条匹配均报告冲突，不删除旧事件或强行通过。
5. **真实失败不盲试。** API明确失败或结果不确定都先保存能保存的进度并退出；不得立即重发。下次先查询前述窄范围确认是否已写，再决定补缺。取消后不领取下一资产；已经写入的事件和所有文件保留。报告保存失败不回滚DG已写事件，更不能回滚R4文件。
6. **统一读回一次。** 31项登记/复用完成后，使用ASSET_OBSERVATION及31个storage_id的过滤一次取回，逐项比对asset、partition=None、完整内容/token和唯一性；匹配才把R5报告标记完成。再次调用完成入口只读这份报告及31个ID，写事件0、原材料归并0、行情操作0。

本机AssetRecordsFilter和EventRecordsFilter没有tags过滤参数，不能设计一个本机不存在的“按token查询”API。恢复查询使用已有after_storage_id/before_storage_id及cursor分页（每页100只是取数大小，不是任务上限），只查本次待登记开始之后的观察记录；不扫物化/check历史、不扫描全库。其他用途的观察记录不改不删，不要求其metadata满足本专项合同。首次未有本专项报告时先核对该资产最新观察记录；若已是完全相同的本run内容，直接采用其ID。

31条事件逐条持久化，不宣称整体事务原子。误写后DG历史也不删除或改数据库；停下来说明具体ID、错误及建议的追加说明方式，经确认后处理，不能用再发一个“通过”掩盖。锁通过上下文退出释放，TERM/取消不改业务文件；KILL后依靠上述DG实际记录恢复，不新增worker、父进程监护或0.1秒轮询。

按ID读回一致表示31条登记完成；R5最终关闭还须完成§24.7的一条页面抽看。如果事件已保存而页面暂不可访问，明确报告“登记完成，页面验收未完成”，保留ID，不重发事件或重新运行数据任务。

### 24.5 实现文件、依赖、配置和权限

| 位置 | 拟落地内容 | 不允许的外溢 |
| --- | --- | --- |
| bootstrap/stock_adj_factor_history_repair_events.py（新增） | 只读完成材料、归并31条内容；注入instance执行预览/登记/恢复；返回实际事件ID和数量 | 不导入execution/planning/indicators或调用loader、promote、业务核、DuckDB和网络source |
| tests/test_stock_adj_factor_history_repair_events.py（新增） | 真实字段的小型字面材料及临时instance，验证实际观察事件/恢复/禁止项 | 不使用正式instance/Lake，不以mock替代声称已验收的DG写入和读回 |
| 原方案及本LLD | 当前依据、字段、顺序、恢复、预算、测试和实际执行结果；§23同步登记模块退出范围 | 不混入其他任务或另建一套运行手册 |

模块内部只分三个职责：read_completed_repair_summary(run_root, expected_plan_hash)返回来源引用及31资产计数；repair_completion_observations(summary)形成确定的31条内容/token；register_repair_completion(instance, run_root, expected_plan_hash, summary=None, dry_run=True, cancel=None, progress=None)完成预览、登记和恢复，返回每资产storage_id、新增/复用数及完成状态。register先检查已有R5报告；报告已含确定内容时不再调用前两个函数，首次才使用调用方已取得的summary或读取原材料。只有后续获准的正式入口显式传dry_run=False才进入写入；instance由调用方显式传入，模块导入不能连接正式instance。

可复用本专项现有repair_hash、check_repair_path、atomic_repair_json和repair_writer_lock的纯元数据/锁能力；不修改这些共享调用点或34文件实现指纹清单。临时执行入口只调用新登记函数，不增加现有CLI动作、参数、job或defs注册。正式操作无需重载，因此不会把其他任务未提交代码带入正式code location。

无新增配置项。正式执行解释器固定为现有orchestrator/.venv/bin/python3 -B，工作目录/Users/congming/github/goldenshare/lake_console/orchestrator，DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home。现有dagster.yaml的Postgres配置是DG事件存储来源；不打印凭据、不修改配置、不初始化/升级/迁移instance。只读预览沿已有只读保护；正式登记另经批准后使用同一现有instance的写接口，不能把只读失败当成需要改数据库或重装依赖。

正式登记的完整命令和临时入口实际文件身份在开发/隔离验收后补入本节，固定原run/hash及新登记代码版本，并在登记前向管理员展示准确预览和命令。管理员本轮已授权推进步骤1—6，正常后继续，不重复请求同一范围授权；本轮不编造一个尚不存在的命令就宣称可执行。原root/CLI/指纹均不改。

读写边界：读当前run上述元数据和本次DG观察记录；写仅DG的31条观察记录、本run的r5-registration.json及其原子写临时文件、原能力锁、本任务日志。Lake行情、其他run、原R4材料、分区、sensor状态/水位、物化/check、run/job状态、serving均无写入。scope引用不会转成请求范围；不读取源站或正式行情，也不借R5运行普通更新/修复job。

### 24.6 性能和不重复工作的验收

| 工作 | 范围、次数及依据 |
| --- | --- |
| 原完成材料 | 初次解析一次plan/checkpoint和CSV，归并15,788条文件元数据为31项；之后复用R5报告的确定内容，不逐文件再开证明或行情 |
| DG写入 | 首次最多31条观察记录；单条成功即持久化，续跑只补实际缺项；0物化、0check、0run、0分区/水位修改 |
| DG读取 | 正常首次31次最新观察查询、31次写后读回、最后1次按ID集合读回，约63次轻查询；恢复按已保存ID批量读取，只为未确认项查询本次登记开始后的窄范围 |
| 行情和计算 | 源请求、行情枚举/读取/hash、SQL、公式、COPY、候选/正式文件改写全部0；不做股票/日期×检查循环 |
| 进程和内存 | 同一程序完成31条登记；常驻内容为原元数据及31项摘要，无worker/消息传输；不新增RSS检查或配置，不沿用候选4GiB门禁阻塞登记 |
| 实测与估算 | 本轮31次只读查询约0.7409秒；这不是写入性能。正式写入/读回预计秒到分钟量级，开发隔离验证记录真实31条耗时及调用数后校准，不用旧数小时候选计算估算 |
| 进度 | 每条确认后输出资产、已登记/31、当前动作和真实耗时；处理未确认项时如实说明“正在确认是否已写入”，不伪造业务进度或新增耗时拒绝门槛 |

预览、第一条正式登记及剩余30条沿同一批内容，不在每个步骤重验来源。固定版本后只集中运行本节直接测试和规定静态检查；失败只重跑受影响小用例，不跑全仓或完整25股链。R4公式/文件范围的旧通过证据只说明R4，本次新增的DG登记必须有新隔离证据，不能拿旧结果冒充。

### 24.7 正反测试和最终验收清单

关键夹具以当前plan/checkpoint/CSV字段及真实proof/readback样本为依据，字段来源在测试中标明；数量和期望内容使用独立字面值。小场景至少有一个共享日期文件资产、一个年度文件资产和一个全SKIPPED资产；31资产集合和总数另用独立列明的清单验证，不由待测函数生成expected。

| 要求 | 正向验证 | 反向/失败验证 |
| --- | --- | --- |
| 只登记可信完成结果 | 完成材料一次归并得到31项和准确替换/跳过数 | 错run/hash、非最终状态、failures非空、缺/重/越界目标、未知资产拒绝，事件0 |
| 不把文件目录当DG日期 | 真实临时instance接受31资产级AssetObservation、partition=None，年度文件只作为原清单引用 | 不出现year=2025分区、虚构日期分区、全历史calendar_dates展开或新动态分区 |
| 专项证明不冒充普通check | 事件明确scope及ordinary_checks_reported=false，原check/物化记录保持 | 拦截AssetCheckEvaluation/AssetMaterialization/run/job/defs写入，任何调用使测试失败 |
| 单条持久化和DG真实读回 | 使用当前Dagster临时instance写入、取回并独立断言类型、资产、metadata、实际storage_id | 默认/显式dry-run不能写事件、报告或锁；错资产/内容/token/ID拒绝，不把API返回或报告自称成功当成真实写入 |
| 页面可见性 | 正式登记后，按§24.2路径在原生DG页面抽看1条Observation，确认资产、修复数量、范围和证据引用可查看 | 不能仅凭本地报告声称页面已验收；页面暂不可访问时单独报告，不重发已写事件、不重跑数据，也不逐资产重复查看 |
| 重复和完成重放 | 第二次调用新增事件0，已有ID复用；全完成不再读原plan/CSV | 只存在本地完成标志而DG记录缺失/不匹配时不能成功，不自动重写或删历史 |
| 写入后报告失败 | DG事件已写但报告原子保存失败，恢复从本次位置找到实际事件，只补记ID | 禁止重复发事件、回滚事件或碰R4文件；结果不确定时先查再处理 |
| 取消和退出 | 在第1条、处理中及第30条之后取消/退出，完成成果和锁状态正确，恢复只登记剩余项 | 取消后不得领下一条；TERM/KILL后不丢已有事件，也不启动计算worker |
| 当前接口真实可用 | 临时instance实测fetch_observations的after/before/cursor及按ID集合读回，覆盖穿插其他用途观察记录 | 不构造本机不支持的tags过滤；同token内容冲突/重复匹配拒绝，外来记录不改不删 |
| 读写及成本 | 统计31条写入和正常约63次读取；原材料只归并一次；0行情/公式/源请求 | 用失败替身拦截Lake文件打开、业务SQL、hash文件、source、loader/promote、sensor/分区操作 |
| 路径、范围和退出 | 只写本run新R5报告/锁和DG观察；隔离允许临时根 | symlink、其他run报告路径、覆盖原plan/hash/CSV/checkpoint拒绝；不改其他任务文件 |

临时instance及字面元数据证明登记边界，不声称又验证了R4价格或公式。开发交付运行本份直接测试、修改Python文件默认Ruff、全项目致命错误基线和文档/diff检查；只有实际改动共享行为才增加相应直接消费者回归。当前两份文档修订不运行上述尚不存在的测试，不访问正式资源试验API。

### 24.8 分阶段授权与完成报告

1. **先提交方案。** 管理员已确认方案及步骤1—6；先提交原两份文档，再开始开发，不能把授权写成已开发/已登记。
2. **开发及隔离。** 只实施§24.5两份代码/测试及原文档，报告实际调用数、测试、限制与精确正式命令；测试不操作正式资源。现有R4完成事实直接复用。
3. **按本轮授权登记及一次对账。** 先展示31条预览和实际命令，正常后登记；首条读回后完成其余，最后按31个实际ID一次对账并在DG页面抽看1条。R5报告完整且页面抽看通过才关闭R5；遇新冲突停下报告，不启动第7步或其他任务。

最终报告逐项列出31资产及实际storage_id、新增/复用数量、15,788/11,425/4,363/0的来源引用、失败或取消的准确位置、真实耗时、0行情操作，以及DG页面入口和1条抽看结果。原plan/hash、R4 checkpoint/报告及其他任务改动均保留。必要材料不一致或DG新错误立即停下来说明，不新增门禁、扩大审计或带错误继续。

R5完成后，按§23已落档的独立步骤清退专用代码，保留本次新登记模块/测试的退出清单及登记报告/事件；本轮不提前删除工具、执行产物或数据。

### 24.9 本轮准确入口、预览和隔离证据

文档已先提交a536bf63。开发只新增§24.5两份文件，原共享函数、34份计算实现、catalog和公开CLI均未修改。登记模块的SHA256为4f4c5edea842d6060f76040a456d9ec4aa0a1e8e9efef652bacc515b39d72b90；本次临时入口/private/tmp/dg_r5_implementation_20261018/register.py的SHA256为b354c6223a2766dce9b277ec403b83f91b9c451126394220ca3a170cf27a5e7e。该入口仅用于本轮登记，不是新增长期CLI；文件身份与当前Git基线a536bf63共同说明本轮执行版本。

首次预览已经通过新读取函数，约0.3964秒读取和归并原四份完成材料，得到31资产、15,788目标、11,425替换、4,363跳过、失败0；DG事件写入0，正式R5报告尚不存在。确定内容保存到/private/tmp/dg_r5_implementation_20261018/summary.json、preview.json及preview.csv；正式登记沿同一summary，不第二次读取原plan/CSV。预览仅消费元数据，不访问DG数据库，故不需要发起只读事务；正式阶段才打开已存在的Postgres instance。

执行目录固定/Users/congming/github/goldenshare/lake_console/orchestrator；准确命令如下：

```bash
.venv/bin/python3 -B /private/tmp/dg_r5_implementation_20261018/register.py preview
DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home .venv/bin/python3 -B /private/tmp/dg_r5_implementation_20261018/register.py register > /private/tmp/dg_r5_implementation_20261018/register.log 2>&1
```

已核对现有dagster.yaml使用storage.postgres；不输出凭据、不初始化instance。入口只允许AssetObservation，实际读取/写入调用计数另存本任务result.json；正式R5报告只写原run下reports/r5-registration.json及同目录原子临时文件，锁沿能力父目录原writer.lock。正式登记若失败，保留日志与已有事件，按§24.4恢复，不能重新计算文件。

隔离正常31条登记实测约0.3378秒、31写/63读；完成重放新增0、仅按31个ID读取1次，不改R5报告。该耗时来自临时Dagster存储，不能当作正式Postgres耗时。取消在1/16/30条后，真实子进程TERM/KILL，写后报告失败、API结果丢失、101条其他用途观察记录穿插和cursor分页、重复/内容冲突及来源拒绝均已覆盖；本机get_event_records有弃用提示，但当前1.13.26实际支持按storage_ids读取，本次不为消除提示扩大到接口替换。

上述预览之后才实施正式登记，结果见下节；预览本身不作为正式登记证据。

### 24.10 步骤1—6实际执行结果和对账

2026-10-18 09:14:51（Asia/Shanghai）登记完成：31项新增、0复用，实际事件ID为7634150—7634180；逐项读回后，最后按31个ID统一读取一次，asset/partition=None/完整内容/token和唯一性全部一致。正式耗时约1.4931秒，实际31写/63读，与本节模型一致；原材料初次归并约0.3964秒，正式阶段未再读取原plan/CSV。入口进程正常退出，没有worker；锁在既有上下文退出时关闭。

本run的reports/r5-registration.json为complete/completed=31。原R4 checkpoint、plan/hash、CSV、文件和旧日志均不改；原R4的FILES_COMPLETE_EVENTS_PENDING仍如实保留。R5完成并不把普通check改绿或触发本批以外的任务。

| 已确认要求 | 实现位置及本轮新证据 | 结果 |
| --- | --- | --- |
| 先提交方案，再开发 | a536bf63先提交；只新增登记模块和直接测试 | 通过 |
| 直接采用可信完成记录，不重复验行情 | read_completed_repair_summary只读四份元数据一次；预览与正式沿同一summary；15,788=11,425+4,363、失败0 | 通过；行情/下载/hash文件/SQL/公式/COPY/改写均0 |
| 准确31条供人查看的记录 | repair_completion_observations及register_repair_completion；31原生AssetObservation、partition=None、范围说明和ordinary_checks_reported=false | 通过；无物化/check/run/job/分区写入 |
| 幂等、恢复和真实错误拒绝 | 真实临时Dagster测试完成重放；1/16/30条后取消，TERM/KILL，写后报告失败和API结果丢失，101条外来记录及分页，错ID/内容/来源/路径/重复拒绝 | 通过；已写事件不重发，不删或回滚旧结果 |
| 不误挡正常变化 | 32个小型目标、共享日/年度路径、全SKIPPED资产、额外CSV列及其他用途观察记录 | 通过；不把15,788或每页100当通用上限 |
| 固定版本有界回归 | final-tests.xml：29 passed，4.86秒；新增两文件默认Ruff、DG src/tests致命错误基线、文档完整性及diff检查 | 通过；未跑全仓/25股计算链 |
| 预览后登记、一次收尾 | preview.json/preview.csv先展示，随后准确命令执行；result.json保留31次实际写入与63次读取计数 | 通过；无第二次来源归并或全局扫描 |
| 页面确实可见 | gold_stock_daily_qfq→Events→Observed，storage_id=7634175；描述显示替换1372、无需修改11；已打开Show JSON核对1383/1372/11/0、原run/hash、范围及引用 | 通过；只看1条，未新建前端，查看后恢复原页面 |
| 保留其他任务及边界 | 现有CLI、catalog和共享计算实现未改，不重载、不启停sensor或改水位，不推进Prod/serving；第7步未执行 | 通过；最终按四文件白名单提交，不推送 |

完整隔离结果：/private/tmp/dg_r5_implementation_20261018/final-tests.xml；正式命令日志：register.log；最终逐项结果：result.json、result.csv及acceptance.md（均在同一临时目录）。登记的持久结果同时保存在原run的reports/r5-registration.json和DG事件存储，不依赖临时报告存续。

| 既有asset key | 实际DG storage_id |
| --- | ---: |
| gold_stk_mins_qfq_120m | 7634150 |
| gold_stk_mins_qfq_15m | 7634151 |
| gold_stk_mins_qfq_1m | 7634152 |
| gold_stk_mins_qfq_30m | 7634153 |
| gold_stk_mins_qfq_5m | 7634154 |
| gold_stk_mins_qfq_60m | 7634155 |
| gold_stk_mins_qfq_90m | 7634156 |
| gold_stk_mins_qfq_macd_kdj_120m | 7634157 |
| gold_stk_mins_qfq_macd_kdj_15m | 7634158 |
| gold_stk_mins_qfq_macd_kdj_1m | 7634159 |
| gold_stk_mins_qfq_macd_kdj_30m | 7634160 |
| gold_stk_mins_qfq_macd_kdj_5m | 7634161 |
| gold_stk_mins_qfq_macd_kdj_60m | 7634162 |
| gold_stk_mins_qfq_macd_kdj_90m | 7634163 |
| gold_stk_mins_qfq_macd_kdj_state_120m | 7634164 |
| gold_stk_mins_qfq_macd_kdj_state_15m | 7634165 |
| gold_stk_mins_qfq_macd_kdj_state_1m | 7634166 |
| gold_stk_mins_qfq_macd_kdj_state_30m | 7634167 |
| gold_stk_mins_qfq_macd_kdj_state_5m | 7634168 |
| gold_stk_mins_qfq_macd_kdj_state_60m | 7634169 |
| gold_stk_mins_qfq_macd_kdj_state_90m | 7634170 |
| gold_stk_mins_qfq_nineturn_120m | 7634171 |
| gold_stk_mins_qfq_nineturn_30m | 7634172 |
| gold_stk_mins_qfq_nineturn_60m | 7634173 |
| gold_stk_mins_qfq_nineturn_90m | 7634174 |
| gold_stock_daily_qfq | 7634175 |
| gold_stock_daily_qfq_nineturn | 7634176 |
| gold_stock_daily_trend_channel | 7634177 |
| gold_stock_daily_trend_channel_state | 7634178 |
| raw_tushare_adj_factor | 7634179 |
| silver_adj_factor | 7634180 |

R5完成；后续第7步工具清退已按§23完成。本节是当时登记过程的历史记录，不是再次登记的入口。

<a id="adj-factor-retired-retention-20261028"></a>

## 25. 退市因子保留与九键恢复LLD（2026-10-29，已批准实施）

### 25.1 本次硬口径与日期边界

对应资产设计§15，不把旧13日L-only迁移重新执行。普通Silver新生成范围的起点是因子的业务日期`2026-10-28`，不是进程启动时间。自该日起，不因股票当前状态D删除已有历史；日期早于28日不全量重建。管理员已确认的唯一历史写入例外为301139.SZ的九个键：10月15、16、19、20、21、22、23、26、27日，各从同日Raw补回1.0079。

Raw、Prod、生命周期、行情股票池、schema、正式asset/job/check名称、原QFQ覆盖检查及修复公式不改。P、未知身份、非CNY不扩大。退市日及其后Raw提供的因子可保留，但不能因此创建行情、要求所有退市股票每天有源因子或触发退市后的历史repair。

### 25.2 当前代码及真实输入依据

| 当前位置 | 已核实行为 | 本次处理 |
| --- | --- | --- |
| `duckdb_sql.py:adj_factor_current_listed_stock_select/silver_adj_factor_select` | 先取当前L，再按上市/退市区间过滤；D全部消失 | 改为因子专属的允许保留及必需覆盖规则，所有调用方同步迁移，不保留旧L-only分支供运行时兜底。 |
| `assets/adj_factor.py:_silver_filter_counts/write_silver_adj_factor_partition` | 使用同一旧集合，整分区覆盖 | 28日起从Raw生成；旧日只能显式定点补缺，不做全Raw重建。 |
| `stock_factor_price_checks.py`及`adj_factor_lake_readiness.py` | actual与当前L expected双向比较，D为多余 | 分开检查允许记录、必须覆盖和新日期Raw保留一致性。 |
| `sensors/stock_adj_factor_sensor.py` | 最近10日可因生命周期变化重建旧Silver | 旧日期禁止普通重建；新增D不再令合法已有历史成为多余。真实旧缺口继续报告，不跳过。 |
| `stk_mins_qfq.py:build_adj_factor_changed_codes_sql/build_gold_stk_mins_qfq_factor_repair_plan` | 全部当日因子参与比较，缺前因子可挡住整批 | 在比较前限定目标业务日计算对象；保留真正的缺前因子、新上市和因子变化分类。 |
| `stock_daily_qfq.py:build_stock_daily_qfq_factor_changed_codes_sql` | 全部两日共同因子变化均进名单；周月也调用它 | 所有调用方显式传入目标日及生命周期；周月原listed收口保留。 |
| `bootstrap/adj_factor_silver_history.py:_rebuild_batch_comparison` | 旧迁移只允许删除，新增即拒绝 | 不用于九键恢复；同步新合同并拒绝旧合同计划，不再把删除D作为新规则。 |
| `assets/adj_factor.py:_replace_parquet_from_query` | 目标旁`.tmp`，替换前无完整候选规则校验 | 只对因子Silver改为staging、候选校验、原子提升及回执。 |

依据为当前代码、原测试、CodeGraph影响面、Raw与生命周期的指定代码样本；源字段合同为本地`docs/sources/tushare/股票数据/行情数据/0028_复权因子.md`（doc_id=28）。不改源参数，无重新请求源站的必要。已核301139.SZ当前D、上市日2022-07-08、退市日2026-10-28；九个Raw值均1.0079、Silver对应零行。28日Raw值1.1319只是保留样本，不是九键恢复值或历史重算依据。

### 25.3 一处定义保留和覆盖规则

在DG因子专属合同/SQL模块集中定义生效日，不新增env、数据库配置或页面开关。将`adj_factor_current_listed_stock_select`改为语义准确的因子保留选择函数并迁移所有调用，不留下旧名对应另一套筛选。

1. **允许保留的记录**：生命周期存在，`is_cny_stock=true`、`list_status IN ('L','D')`、代码与上市日合法，因子业务日期不早于上市日。退市日期不再是存储上界。P及未知状态仍排除。每条因子必须有限、正数、非空，键唯一且日期等于目标分区；不做填值、补日期或吞异常。
2. **每日必须覆盖的对象**：目标日上市有效区间内的原上市股票必须覆盖。对28日起才退市的股票，退市前已有历史也必须保留，不能因现在D而删除；即旧日期覆盖纳入`list_status='D' AND delist_date >= DATE '2026-10-28' AND list_date <= target_trade_date AND target_trade_date < delist_date`。28日前已退市、原迁移已清退的历史不新增补齐义务。D的退市日及以后不因身份而每天要求一行。
3. **28日起源记录保留一致性**：同日Raw中满足第1条的键、值与Silver双向相等；与第2条覆盖检查分开。源缺少目标日在市股票仍报错；源没有某退市代码时，不凭生命周期补一行。
4. **旧分区**：不对Raw全部退市数据做差异恢复；检查允许合法已有D，验证第2条及既有字段/键/值规则。因子分区通过不代替下游针对实际历史行情的逐键因子覆盖检查。

共享SQL须给出允许对象、必须对象、Raw应保留记录三种明确结果；writer、过滤统计、正式四检查、候选检查、batch readiness和重建评估调用同一规则。batch一次加载小型生命周期及各日期Raw/Silver必要三列，按业务日期连接，不在Python逐股处理，不逐日期回调单日readiness。四个正式check名称保持；内部`listed_stock_only`说明及诊断改为允许保留的股票身份检查，不能继续声称D均不合法。

### 25.4 旧日补缺及配置边界

复用`silver_adj_factor_update_job`，为Silver asset增加可选的运行配置`restore_missing_keys`，默认`[]`，内容为`{ts_code, trade_date}`对象列表；`trade_date`使用`YYYY-MM-DD`文本，与既有分区日期逐项校验，不新增另一种分区输入。仅由此次人工运行的`run_config`提供，不加入环境、Settings、数据库、sensor自动请求或对外产品界面。生效立即限于该run，不持久化为全局开关。代码和日期须合法、键不得重复，列表冻结到执行记录；**空列表绝不代表全市场**。

本次正式执行单只允许九个已确认键，例如`{ts_code: '301139.SZ', trade_date: '2026-10-15'}`；每个run只取列表中与其原分区键相同的键，分区不在清单中或当日子集为空即拒绝。业务日期早于28日时，普通writer没有此显式列表即拒绝重建；sensor不生成带该配置的历史恢复请求。历史工具不能绕过此边界做旧日整分区Raw重建。日期不早于28日的正常writer使用新保留规则；若同时传入旧日恢复配置则拒绝，不能用它裁剪当日完整输出。

旧日算法在原有Silver三列上做插入式合并：

1. 冻结该日Raw、Silver、生命周期输入身份与明确股票名单；先严格校验原Silver的三列名称、顺序及类型，不允许通过投影丢额外列或UNION隐式改类型。只取Raw中名单内、日期匹配且值有效的记录。
2. 目标无键则插入；目标同值则无需修改；目标异值、任一来源重复键、Raw缺键、身份或日期不符则失败，不覆盖旧值。
3. 旧Silver去除授权键后的三列集合必须与候选完全相同，行数不变；本次总新增最多九行。没有实际差异的分区不替换文件。
4. 同一配置重放幂等；不能以“保留D”为由加入名单之外的其他退市记录。

旧日统计单独说明：`source_eligible_row_count`是Raw中符合保留规则的记录数，不能误写成本次选入数；旧日`selected_row_count/restored_row_count`只计实际从Raw插入的授权缺键，`preserved_row_count`计原Silver保留行，二者之和等于输出行数。`rejected_row_count`在此模式表示源中本次未选入的行数，metadata明确`write_mode=restore_missing_keys`，不把未选旧退市行描述为已恢复。正常新日期仍按完整源筛选统计。

原历史迁移工具不能直接复用：其比较器、plan不变量、changed筛选、事件及续跑均按removed_rows删除计数，放开一个新增判断会使新行被跳过或破坏恢复。因此本轮不为它重新开发全量重建能力；原入口名保留，正式规划及写入入口统一明确拒绝`legacy_current_listed_rebuild_retired`，包括尝试借旧工具生成28日以后全量计划。共享选择/校验引用迁到新规则，旧L-only计划不得执行，已完成报告和计划保留只读查看。九键恢复及新日常更新均走原Silver job。未来确需恢复通用全量重建，须另定范围与方案，不算本轮待办或已实现能力。

### 25.5 候选、提交和中断

只重整因子Silver写入；Raw通用writer不在本轮改动清单。使用`defs.paths.DEFAULT_LAKE_STAGING_ROOT`，新增本数据集的路径helper，在`/Volumes/datasource/data_lake_staging/adj_factor/silver/run_id=<publication_id>/trade_date=<D>/`保存候选、冻结输入及publication回执，禁止正式Lake旁的`.tmp`，禁止备份和Kopia。现有`LakeRootResource`没有staging方法，不臆造该接口或用旧config推断路径。

`write_silver_adj_factor_partition`增加显式`publication_id`参数，由asset固定传`context.dagster_run.root_run_id or context.run_id`，不允许helper生成随机身份。首次运行使用本run id；原生reexecution沿同一个root run id寻找原回执。人工续跑必须针对原run走原生reexecution，不能把新建独立run声称为原执行续跑，也不扫描staging猜测目录。独立新run即使对九键执行幂等无修改，也不能据此伪称已经补齐另一原run的回执。

候选完成一次字段/日期/唯一键/有限正值/身份/覆盖检查；新日期另核Raw保留一致性，旧日另核只有授权键插入。检查通过后重核输入与目标stat身份、同设备及writer空闲，逐文件`os.replace()`。提升前持久记录原输入身份、候选的设备号/inode/字节数/mtime_ns及一次SHA256，状态为待提升；提升后记录已提交。一份分区完成后才处理下一份。候选摘要用于识别‘已替换但回执未完成’，不是安排正式目标的三次摘要扫描；正常提升后只核对应身份和必要计数。

中断前未提升不改正式文件；已提升结果保留。若已替换而回执尚未写完，下一次先处理待提升记录：比较正式目标与已记录候选的设备号/inode/字节数/mtime_ns，并仅为该故障分区读一次目标SHA256，匹配才补齐已提交回执。rename可能改变ctime，不能将ctime用于候选与正式目标相等判断。必须先识别已提交结果，再核原输入；不能因为原Silver已经被合法替换就用旧输入stat守卫堵死恢复。来源后来变化时保留已提交事实并停止其他动作，不回滚。目标既不是原输入也不匹配候选时停止人工核查，不能重新生成所有已完成分区，也不能将当前目标当成旧输入再次插入。错误候选及回执保留供核查，不自动删除失败现场。

原job产生真实物化并执行原检查；事件或检查失败不回滚已提交文件。先用回执查已完成分区，再单独补未完成记录/检查，不能手写绿色事件。正常结果生成临时工作文件可在无活动引用后按明确清单清理；正式staging恢复依据不作为垃圾删除。

正常提升和无需替换两条路径在写完已提交回执、返回结果前，也必须再核Raw/生命周期身份。若来源在提交期间变化，保留已提交事实并使本run停止，不能只有续跑路径才检查该条件。

### 25.6 repair消费范围及参数迁移

分钟和日线因子变化builder均增加明确的生命周期路径和目标业务日输入，比较前按上市有效日期筛选目标日计算对象；已有CNY及状态边界不扩大。L采用`list_date <= target_trade_date AND (delist_date IS NULL OR target_trade_date < delist_date)`；D必须同时满足`delist_date IS NOT NULL AND list_date <= target_trade_date AND target_trade_date < delist_date`。当前D但历史目标日在已知退市日前的股票仍可参与，退市日及之后只保留其因子，不据此自动修历史。函数、planner、executor、sensor、metadata/hash生产者及测试全部迁移相同计算对象，不能仅在最终执行时过滤而保留旧名单hash。

真实生命周期合同允许D且`delist_date=NULL`，上游没有拒绝它。此类代码保留源因子，但不自动纳入repair，计划另列`list_status`、缺失退市日期及代码诊断；不能分类为正常在市、新上市、无变化或修复完成，亦不能造成其他正常在市股票被跳过。人工明确指定修复此类股票时应拒绝执行并要求先核清生命周期，不用虚构日期或将NULL当永久在市。此排除规则只控制自动计算对象，不删除其任何因子。

分钟repair executor把生命周期加入`plan_input_paths`和原输入身份检查；保留新上市代码与真正缺前日因子的分类。旧退市源记录首次进入Silver、前日无因子，不得令整批`can_execute_repair=False`；目标日在市股票真正缺前日因子则继续失败。日线repair的原变化比较公式和阈值不改，只收窄到应计算对象。周/月调用同一builder时传入当前遍历的`day`及生命周期，保留最终`changed & listed`和原有通知、receipt、恢复规则，不重跑已完成周/月数据。

普通QFQ价格计算、历史行情需要的因子覆盖、MACD/KDJ及九转公式不改，不加Raw因子兜底。正式补分钟数据前先核新job生成的repair名单，不人工指定/删除名单；其历史读取须按实际范围另行明确，本次因子小文件预算不覆盖它。

### 25.7 测试与开发对账

测试先使用当前Raw三列和生命周期字段合同，采用独立字面样本：301139.SZ上市2022-07-08、退市2026-10-28，15—27日Raw因子1.0079、28日1.1319。人为错误样本须标明用途，expected不能由被测helper生成。全部使用临时Lake/staging及隔离DG资源。

| 硬口径 | 必须通过的正例与反例 |
| --- | --- |
| 退市后保留源因子 | 28日及后D有Raw行则原值保留；源无行不填造，不要求所有D每天一行。 |
| 不扩大其他股票类型 | P、未知、非CNY及上市前记录继续拒绝或按原明确过滤统计排除；不能静默改变范围。 |
| 在市覆盖保护 | 合法L数据正常通过；在市代码缺Raw因子、无效值、重复键仍失败，不能因放开D而忽略。 |
| 旧日仅补明确键 | 九日各增加一条；其他代码/值不变；空名单、分区不在键清单、候选有清单外变更、异值、重复、源缺键均拒绝。 |
| 未来再次退市 | 另一只原L股票以后变D时，已有退市前因子仍被接受；普通job/sensor不重写28日前分区或删D。 |
| 原检查与readiness一致 | 同一合法/非法候选分别通过正式检查、candidate检查和batch；混合27/28日批次按各自日期规则，不串集合。 |
| repair对象正确 | 新保留旧D缺前因子不阻断；目标日在市缺前因子仍阻断；D在已知退市前历史日正常比较；退市后的变化不扩名单；D且退市日期NULL保留源因子、单列诊断且不当作永久在市，人工指定修复则拒绝。 |
| 其他消费者不变 | 日线与分钟名单hash同源；周/月相同listed样本的变化名单、通知和恢复结果不变。 |
| 写入安全与恢复 | 候选失败/输入变化/目标变化不替换；替换前中断、替换后回执失败、重放同值及只继续未完成分区均覆盖。 |
| 范围及性能 | 不访问正式资源、不请求Tushare、不读分钟历史；正常10日batch复用同批数据，新增生命周期仅读一次，无逐日深扫回退。 |

优先回归`test_adj_factor_contracts.py`、`test_adj_factor_current_listed_policy.py`、`test_adj_factor_checks.py`、`test_adj_factor_lifecycle_rebuildability.py`、因子batch/sensor测试、`test_stk_mins_qfq_factor_repair_contracts.py`、`test_stk_mins_qfq_sql_helpers.py`、日线QFQ/repair及周月factor_changes相关测试和catalog静态门禁；新写入恢复测试独立覆盖上述故障。旧测试若明确断言“退市后删除全部历史”，应按本次业务决定重写，而不是同时保留两套运行语义。

开发完成逐条对账本表的真实代码、测试和有界验证；只跑必要回归，不用全仓测试数量代替业务证明。文档完整性与`git diff --check`通过只证明文档结构，不证明正式数据恢复。正式defs检查和代码重载按其实际读写行为单独确认，不用初始化正式instance冒充只读验证。

### 25.8 性能预算、正式执行卡和停点

现有证据21个小文件合计1,242,729B：9旧日各Raw/Silver、28日Raw/Silver、生命周期。只读核验已取得，不再扫整个因子历史或任何分钟年度文件。正式因子步骤预算含候选、原检查、逐键对账、一次中断后仅未完成分区续跑和最终验收：读32MiB、写4MiB、额外空间4MiB，0次Tushare请求；不是新增DuckDB内存/超时/并发限制。repair名单验证只用两日小因子和生命周期，不为此读取历史分钟行情。

前一轮已完成文档评审，管理员本轮批准严格按LLD开发并完成Silver因子此处修正，停在股票分钟链补数前。正式执行前补齐实际run_config、DAGSTER_HOME、原sensor开关、writer空闲、输入身份及逐日执行清单。正式动作固定为九键恢复→28日因子→原检查及有界收尾；不自动扩大到其他历史。下游28日QFQ/repair/指标/九转未获本轮执行授权，其年度读写也不包含在本节。

全部过程无全历史事务、备份或全局审计。出现清单外差异、源缺键、异值、并发写入、输入变化或回执不清即停；已提交数据保留，不自动整批重跑。当前进展按§25.9记录，不把设计规则表当成实现或执行完成证据。

### 25.9 本轮开发及执行记录

管理员本轮原话为“按照lld推进开发……完成silver复权因子的这一处修正。停在股票分钟链补前”。据此只实施本节的因子开发、隔离验收、九键及28日Silver修正，不运行股票分钟QFQ、repair或指标任务。当前分支dev-interface；其他工作区改动不纳入本任务。

2026-10-29 07:45只读预检确认无活动run，相关sensor均RUNNING。基线保存于`/private/tmp/dg_adj_factor_implementation_20261029/initial-runtime.json`。因工作区代码会被正式code location加载，先隔离受影响writer，避免开发中或因子补回后自动触发下游：仅停止silver_adj_factor_update_job_sensor、gold_stock_daily_qfq_update_job_sensor、gold_stock_daily_qfq_factor_repair_job_sensor，以及stock_mins_qfq_daily_sensor、stock_mins_qfq_factor_repair_sensor、gold_stk_mins_qfq_macd_kdj_daily_update_job_sensor、gold_stk_mins_qfq_macd_kdj_repair_job_sensor、gold_stk_mins_qfq_nineturn_update_job_sensor八项；不停止daemon、Raw、其他数据集或调整并发。通过本机3000端口GraphQL原生stopSensor，身份来自现有只读instigator记录；只变这八个开关，不修改cursor、事件或动态分区。

因子正式验收后，因子及日线三项按原开关恢复；五项股票分钟下游保持停止，以落实本轮停点，并明确记录待管理员继续分钟链时恢复。任何停止失败先保存已完成状态并停止后续正式动作，不扩大清理或改用直接SQL写状态。正式命令均在orchestrator目录，使用现有.venv，不安装或uv自动同步依赖；DAGSTER_HOME固定为`/Users/congming/.goldenshare/dagster_home`。

开发验收已完成：规则组80项及18个子测试、相关静态5项；repair消费者166项及12个子测试；最终writer/原生job合并24项，其中真实`execute_job + ReexecutionOptions.from_failure`验证已替换而回执失败后仅提升一次、root/parent继承、原4检查绑定retry真实物化。全部有效测试显式隔离DuckDB临时目录；初轮遗漏临时目录隔离的结果已撤回，不作为验收。全项目Definitions在临时DAGSTER_HOME验证可加载，目标job只执行1个Silver asset。CodeGraph已sync/status。独立审计发现的提交后来源核对、旧日统计和旧输入schema三处均已补回本LLD并修复，复审无新增阻断。

08:09正式只读预检再次核实21个小文件仍为1,242,729B、九键仍缺、Raw值均1.0079、28日源值1.1319、生命周期D且退市日28日。同设备及挂载通过，staging空闲约2.9TB。旧九日Silver计数依次5572/5573/5573/5573/5574/5575/5576/5576/5576，每日只加1；28日当前5576，新保留SQL预期5580，新增的4条是28日当日源记录，不是恢复其他旧历史。输入身份及摘要见`formal-preflight.json`。

正式执行卡：先确认无活动run后，仅用GraphQL `reloadRepositoryLocation(repositoryLocationName: "orchestrator")`使已验证代码生效，不重启DG/daemon。用`launchRun`触发原job，selector固定`repositoryLocationName=orchestrator / repositoryName=__repository__ / jobName=silver_adj_factor_update_job`；旧日`runConfigData.ops.silver_adj_factor.config.restore_missing_keys`为上述九个明确键，每个run保留原`dagster/partition`标签、只处理该日子集。按15/16/19/20/21/22/23/26/27日顺序，每日SUCCESS、单个真实Silver物化和4条绑定该物化的原检查全部通过后再提交下一日。最后28日使用空runConfig，按新日常保留规则执行。

触发脚本只编排上述原job及读取结果，不在脚本中计算或写Parquet；保存每次请求、返回run id、终态、原检查和当日计数。观察请求超时只停止后续提交，不取消已提交job，不加运行限额。失败即停，不自动另起同范围新run；如需获准续跑使用原生FROM_FAILURE身份，保留所有正式已提交文件。执行入口为`/private/tmp/dg_adj_factor_implementation_20261029/execute_factor_jobs.py`，已有预检摘要作为输入；最终材料归档到`lake_console/reports/dg_adj_factor_retention_20261029/`，临时脚本随后清理。

收尾只核10个本次分区、40项原检查、九键/28日源保留、Raw与生命周期身份不变及本次publication已提交；repair只读取27/28日小因子和生命周期生成名单，不运行repair。复用逐日已验证计数，不再做全局审计或读取分钟年度文件。

### 25.10 硬口径、实现及验收对账

下表实现均位于`lake_console/orchestrator/`。没有新增asset、job、check、分区或环境配置；原Silver asset只增加默认空列表的`restore_missing_keys`运行配置，范围、持久化和所有消费者按§25.3—§25.5执行。

| 方案/LLD要求 | 实际代码 | 测试及真实证据 |
| --- | --- | --- |
| 28日起允许保留已知CNY L/D源因子，覆盖集合与保留集合分开，不要求所有D每日有行 | `defs/run_contracts/adj_factor.py`单一日期常量；`defs/duckdb_sql.py`的retained/required谓词；`defs/stock_factor_price_checks.py`、`defs/checks/adj_factor_checks.py`、`defs/asset_guards/adj_factor_lake_readiness.py` | `test_adj_factor_retained_source_policy.py`及原contract/check/readiness测试：有/无D源行、退市日及以后、旧日新退市、上市前/非CNY/P/未知、在市缺因子、错值/重复及混合日期batch；正式28日5,580行和4项原检查通过 |
| 旧日仅恢复明确缺失键，其他行、三列schema及值不变；空列表不能变成全市场重建 | `defs/assets/adj_factor.py`运行配置与writer；`defs/io/adj_factor_silver_candidate.py`配置归一化、旧schema检查、仅插缺行、逐字段差异校验 | `test_adj_factor_silver_publication.py`覆盖同值重放、异值/缺源/重复/越界/空配置及旧schema错误；正式九日各仅新增1条、值均1.0079 |
| 日常sensor不再触发旧日整分区删除，旧删除型历史工具不可继续写 | `defs/sensors/stock_adj_factor_sensor.py`日期边界及新required集合；`defs/bootstrap/adj_factor_silver_history.py`旧写入口明确拒绝 | `test_adj_factor_lifecycle_rebuildability.py`、`test_adj_factor_silver_history.py`、`test_adj_factor_silver_rebuild.py`及静态门禁；旧计划仍可读，未重跑或重建其他旧历史 |
| 候选只能在正式staging，检查后同设备原子替换，失败保留依据，仅续未完成项 | `defs/paths.py`因子publication路径；`defs/io/adj_factor_silver_publication.py`锁、输入/目标身份、planned/prepared/committed回执；Silver asset使用原生root run id | writer故障测试覆盖替换前、替换后回执失败、源变化、目标变化、并发、schema和恢复；`test_adj_factor_job_reexecution.py`真实临时instance的原job及FROM_FAILURE重执行，证明只提升一次、检查绑定retry真实物化；正式本批无需续跑 |
| repair只按目标日在市对象比较，不把D无退市日期视为永不退市，不放宽真正缺因子错误 | `defs/duckdb_sql.py`repair集合；`defs/stk_mins_qfq.py`、`defs/stk_mins_qfq_factor_repair.py`、`defs/stock_daily_qfq.py`及其sensor/hash调用方；分钟repair输入身份增加生命周期 | `test_adj_factor_repair_retired_scope.py`及分钟/日线原回归：新保留旧D缺前因子不阻断、在市缺前因子仍失败、退市前历史目标日仍入选、D无日期另列诊断/人工强推拒绝；正式27/28日只读名单均16股、301139.SZ排除 |
| 周/月结果、通知和恢复不变；普通QFQ/指标公式不改、不读Raw兜底 | `defs/stock_period_update.py`只迁移builder的生命周期及目标日期参数，保留`changed & listed`；价格及指标核未改 | 原周/月update/combined/integration/recovery及日线趋势相关回归；无周/月正式重跑、无分钟历史读取 |
| 不增加全历史扫描、重复候选摘要或运行限制 | 一次候选完整校验；正常10日batch复用同批关系，新增生命周期读取不逐日深扫；恢复仅在需要时核对目标摘要 | 规则组10日×5,000股合成批次及查询量约束；实际仅本次10日因子和生命周期输入、原检查及收尾；预算仍为读32MiB/写4MiB/额外空间4MiB，未采集底层实际I/O字节，不能把预算当作实测 |

有效隔离结果按组保留：规则80项/18子测试，相关静态5项，repair消费者166项/12子测试及独立临时HTTP/DG/CLI/取消续跑集成，最终writer和原生job合并24项。组间可能有覆盖重叠，不将其相加宣称独立业务用例数。所有有效测试显式使用临时Lake、staging、DuckDB临时目录和DG资源；初轮不完整隔离的结论已撤回并重新验证。一次较宽performance测试文件在收集时因既有`stock_suspend_confirmed_test_support`导入失败，未作为通过证据，也没有为此改其他专项；本轮必要的有界batch覆盖已独立通过。repair消费者默认Ruff尚有原有未修改`date.today()`的DTZ011提示，未借本次改变时间语义；相应E9/F/I/UP及本轮writer静态检查通过。正式生产者schema和九键合同依据来自本次有界预检；测试不冒充正式执行。

CodeGraph已使用status/explore/impact/callers并在修改后sync，覆盖共享SQL、分钟/日线repair、周/月调用、check/readiness、sensor及历史入口；图中动态路径以当前源码补核。没有Prod、前端/API或跨工程contract变更；无仍待人工确认的本轮代码边界。分钟链后续正式运行及其历史读写范围仍未授权、未执行。

### 25.11 正式完成记录、清理及后续TODO

10月29日08:32:42—08:35:14按执行卡完成九个旧日和28日的原`silver_adj_factor_update_job`，共10次SUCCESS，无失败、无自动重跑。每次4项原检查全部通过，且asset key、run id和目标物化storage id均对应本次真实物化。九个旧日Silver行数分别变为5,573/5,574/5,574/5,574/5,575/5,576/5,577/5,577/5,577；各只补回301139.SZ一条1.0079，其他行原值保留。28日从5,576变为5,580，保留该股1.1319及新规则允许的真实源行；新增4条仅为28日源记录，不扩大旧日恢复。10份Raw和生命周期摘要不变。逐日run id、请求、物化、检查、计数和提交回执见[执行证据](../../reports/dg_adj_factor_retention_20261029/execution-result.json)。

08:37只读核对27/28日因子及生命周期，分钟与日线repair变化名单均16股；新上市0、无法判断0、缺前日因子0，301139.SZ在退市当日排除。此处未执行repair、不读任何价格历史。08:38恢复因子及日线3项sensor的原RUNNING状态；08:39只读确认这3项RUNNING，5项分钟链STOPPED，其他记录到的开关不变，自本批开始没有分钟链job新run。没有清cursor、补runless事件或调整并发、内存、时间限制。

08:39登记的历史TODO（已由下方§25.12的后续完成记录关闭）：后续经管理员批准继续股票分钟链时，核清实际job生成名单及年度/历史读取范围，再按QFQ日更→因子repair→MACD/KDJ日更→指标repair→九转推进，并恢复下列5项sensor：`stock_mins_qfq_daily_sensor`、`stock_mins_qfq_factor_repair_sensor`、`gold_stk_mins_qfq_macd_kdj_daily_update_job_sensor`、`gold_stk_mins_qfq_macd_kdj_repair_job_sensor`、`gold_stk_mins_qfq_nineturn_update_job_sensor`。当时保持停止是该阶段的明确停点，不得在该阶段收尾时自动开启。

本轮5个合成测试目录及7个临时编排/控制文件已按精确清单清理，释放测试目录1,777,355字节；触发脚本已逐字节归档为`execute_factor_jobs.py.txt`，SHA256为`f2956c1a864f7f8f484f22c0295b82551cef303d620ede4715287e8f6f0b855a`，原可执行临时脚本已删除。正式staging提交记录、恢复依据及锁文件保持，不做“垃圾清理”。详细清单、最终开关、测试及独立复审边界见[本轮完成报告](../../reports/dg_adj_factor_retention_20261029/README.md)。管理员随后批准归档了该因子修正阶段的实现、测试和执行材料。分钟链后续完成记录见 §25.12。

2026-10-29后续授权：管理员在本节修改提交`876cc6a8`后要求继续28日股票分钟链及完成后审计28日缺口。§25.11的停点是上一阶段完成事实，不再作为拒绝后续工作的理由；新的原job顺序、具体历史范围及五sensor恢复见[分钟链原方案/LLD §17](dagster-stk-mins-qfq-staging-write-plan-and-low-level-design.md#17-2026-10-28股票分钟链补齐方案和执行lld2026-10-29)。新历史范围取得单独批准后才执行，不重开九键/28日因子写入，不再扫描已完成因子历史。

<a id="adj-factor-20261028-minute-followup"></a>

### 25.12 后续分钟链及sensor待办已完成

2026-10-29取得本轮28日具体历史范围批准后，按QFQ日更→因子repair→MACD/KDJ日更→指标repair→九转的顺序，各运行一次原job并全部成功。28日分钟链25个资产补齐，81项原检查全部通过；两个repair采用原因子job自动确定的16股名单、2014-01-02至2026-10-28范围及同一真实批次，未人工调整名单。九转前16股×4频共64组27日seed核验全部匹配。没有重跑已经完成的Raw/Silver及本节九键/28日Silver因子修正。各run和验收依据见[分钟链完成记录§17.13](dagster-stk-mins-qfq-staging-write-plan-and-low-level-design.md#1713-五阶段补齐完成sensor恢复及最后单日计数)。

10:40:16恢复§25.11历史TODO中的5个分钟sensor，读回全部RUNNING，cursor修改0；该TODO已关闭，原08:39停点和原执行记录保留。证据：[恢复记录（附件已清理）](../../reports/datasets_recovery_20261028_20261029/README.md#报告附件清理2026-11-01)。最后一次28日DG物理计数为180项catalog、159项审计、21项排除；157项有数据，仅主要指数日线九转Gold及其Prod两项缺失，未核实及零行均0，分钟链25项全部有数据。该单日计数与本节因子修正验收分别保留于[本轮分钟链报告](../../reports/datasets_recovery_20261028_20261029/README.md)，不重复读取或恢复已完成因子历史。428/123/128GiB仍是事前读写及空间预算，不能将其写成实际累计设备I/O。

<a id="adj-factor-history-refresh-lld-20261125"></a>

## 26. 股票复权因子历史重刷 LLD（2026-11-25，正式文件验收完成）

### 26.1 范围、入口和授权

按 [资产设计 §16](dagster-adj-factor-asset-design.md#adj-factor-history-refresh-plan-20261125) 对账 `2014-01-02` 至 `2026-11-24` 全市场 DG Raw 股票复权因子 `raw_tushare_adj_factor` 和 Silver 股票复权因子 `silver_adj_factor`。按同日实际源值修正已有键，按管理员确认的条件补齐退市以前缺失的 Silver 键，保留源端少返回的旧记录。其余源端独有键保留逐键证据，审计确认后再处理。

人工维护入口为 `defs/bootstrap/adj_factor_history_refresh_cli.py`。`adj_factor_history_refresh.py` 编排 `prepare` 和 `publish`，`adj_factor_history_refresh_events.py` 只在显式选择 `register-events` 时加载。准备参数为显式起止日期和执行标识，后续动作及续跑使用同一标识、检查点和封存结果。路径取 `defs/paths.py` 定义的正式湖与正式 staging。全量明细读取、正式发布、确有需要的 DG 事件登记分别按获准范围执行。日更、显式旧日补缺及下游作业继续使用各自现行入口。

### 26.2 现行依据及复用范围

| 边界 | 当前实现 | 本次复用 |
| --- | --- | --- |
| 源数据 | `defs/assets/adj_factor.py` 中 `raw_tushare_adj_factor` 按日取数；`defs/tushare_api_io.py` 提供 `iter_tushare_pages` | 使用现有 Tushare resource、分页和 Raw schema，整日源数据进入本次 staging |
| Silver 生命周期筛选 | `defs/duckdb_sql.py` 的 `silver_adj_factor_select`、`adj_factor_retained_stock_select` 及保留条件定义已知人民币、上市或退市身份和日期范围。`adj_factor_silver_candidate.py` 的历史入口按显式键只补缺 | 复用现有筛选和标准化。新增离线对账逻辑承担旧值修正和此类退市前缺口补齐 |
| 检查和就绪 | `defs/checks/adj_factor_checks.py` 的 Raw 3 项、Silver 4 项检查。`stock_factor_price_checks.py` 及 `asset_guards/adj_factor_lake_readiness.py` 提供候选和物理核对 | 沿用正式规则，按本方案验证键集合和逐键值。保留日常检查名称、窗口及最低覆盖规则 |
| 文件发布 | `defs/io/adj_factor_silver_publication.py` 的文件和输入身份核对、原子提升及回执恢复 | 分层校验目标及候选，通过后逐文件发布和读回。Raw 使用自身契约及目标 |
| DG 观测 | `defs/sensors/readiness.py` 按资产分区查物化及与其绑定的检查 | 对指定的资产及日期，确认实际文件、输入和检查事实后追加。使用现有资产、检查和 [Dagster 外部事件接口](https://github.com/dagster-io/dagster/blob/master/docs/sphinx/sections/api/dagster/external-assets-instance-api.rst) |

此前 CodeGraph `explore` 及源码核对已覆盖候选、发布、批量就绪规则、日线及分钟变化名单、周月线取数和日报版本核对。下游使用这次改值与 Silver 补齐证据分析历史行情差异。正式执行前核对相关写入和自动触发的实际停更状态。

### 26.3 逐日合并和对账

1. 从正式交易日历取得目标日期，核对 Raw、Silver 文件清单、输入身份和 DG 已注册分区。未注册的分区列明，登记依现行授权。读取两层 `ts_code`、`trade_date`、`adj_factor`，及生命周期所需代码、币种标志、状态、上市日、退市日字段。
2. 按 [Tushare 接口合同](../../../docs/sources/tushare/股票数据/行情数据/0028_复权因子.md) 发起 `adj_factor(trade_date=YYYYMMDD, limit=6000, offset=…)` 请求。拿到短页或空末页后检查字段、日期、键唯一及因子是有限正数，记录请求时间、页数及结果身份。整日空响应、分页未完或错误响应列为取数失败。
3. Raw 用本层旧键与同日源左联。共同键按合法源值，少返回的旧键按原值。源端有而旧 Raw 缺失的键列入待审。Silver 使用现行筛选后的源记录对账，更新共同键并保留源端少返回的旧值。若 Tushare 返回了旧 Silver 键，但该键现在未通过生命周期筛选，按生命周期规则记录并核查该分区。
4. **直接补齐 Silver 的集合。** 在符合现行 Silver 规则的同日源记录中，取旧 Raw 已含、旧 Silver 未含该股票和日期的键。对照股票生命周期，要求为人民币退市股票，且 `list_date <= trade_date < delist_date < 2026-10-28`。截止日使用 `ADJ_FACTOR_RETIRED_RETENTION_START_DATE`。补入值从同日 Tushare 取，验收等于同日合并后 Raw 的值。逐键保存源值、旧 Raw 值、上市及退市日期和补入原因。其余 Silver 源端独有键逐项列入待审，按股票和日期去重并保留两层状态。
5. **验收候选。** Raw 键集合等于原 Raw，Silver 键集合等于原 Silver 与第 4 项集合的并集。两层每个已改值都等于同日源值，少返回逐键等于旧值，Silver 每个新增值可在合并后 Raw 找到。按现行规则执行日期、schema、唯一键、生命周期和覆盖检查。`2026-10-28` 起还执行现行同日 Raw 与 Silver 一致性检查。待审项或已保留旧值造成正式检查冲突时，记录受影响日期、具体键和原因，待核实后发布。
6. 将每个日期的候选、改值、Silver 新增、少返回、待审证据及检查点写入 `/Volumes/datasource/data_lake_staging` 的本次执行目录。任一层内容有变化就将该层列为待发布，包括只新增 Silver 记录的日期。封存实际范围、候选身份、输入身份及校验结果。

### 26.4 正式文件验收、按需事件登记和续跑

| 环节 | 完成依据 | 失败及续跑 |
| --- | --- | --- |
| 准备 | staging 中的逐日对账、候选、校验和检查点已保存，封存待发布文件及身份 | 已验证且身份一致的日期直接复用。分页中断从未完成日期重新取一次完整日，按现行客户端行为退出 |
| 发布与文件验收 | 核对封存范围、目标、候选和依赖身份，按日期先 Raw 后 Silver，只替换内容变化的文件。逐文件记待替换身份与摘要，同文件系统 `os.replace()` 后读回并核对 §26.3 的规则，保存最终文件身份和真实结果。内容同值的文件保存核对结果。两层均读回通过或确认同值后，记录该日期的文件结果 | 替换后未落回执，按待替换摘要核对目标后补回执。Raw 已替换而 Silver 未替换时，从核对 Raw 提交身份后继续。候选或目标与封存身份冲突时，保留现场待核实 |
| 按需登记 DG | 由 `register-events` 消费明确核定的资产及日期，限于需要 DG 或日报证明本次发布的范围。按文件读回和实际校验结果，追加本次物化及对应 Check，Check 指向本次物化。原物化、Check 和运行记录作为原发布证据保留 | 结果不确定时按本次执行标识、资产及日期查询已登记记录，只补剩余事件。登记进度单独保存，已通过文件验收的结果可继续用于历史补数对账 |

**文件验收和 DG 状态。** 历史补数以逐文件读回和校验为准，仅做文件验收的日期保留原 DG 记录，文件阶段可独立完成。直接替换文件不会生成新物化。旧成功状态仍对应原发布，旧 Check 的物化 ID 也不会改变。原先没有成功记录的日期不会因文件替换在 DG 自动转为成功。依据为 [Dagster 外部资产说明](https://docs.dagster.io/guides/build/assets/external-assets)及 `defs/sensors/readiness.py` 的检查关联逻辑。

**日报所需的新版证据。** 对已核定要求日报确认本次发布的日期，按 `daily_data_audit/dependent_evidence.py` 确认 Silver 指向实际 Raw 和股票生命周期输入。2026-10-28 起的复权因子齐备对账还核对 Silver 覆盖 Check 与物化的运行关联及 `rule_passed`。若本批登记了新版 Raw，Silver 文件内容同值，但该日期的消费者确实要求新版 Raw 与 Silver 的关联，则先用新版 Raw 校验 Silver，再为这个同值文件登记真实的新版输入关联。日报读回按其原有日期范围和证据规则验收。必要输入证据缺失时记录待核实原因。

进度按准备日期、发布文件、文件验收及已选登记项分别记录。每次开始下一页、日期、文件或事件前检查停止信号。文件或事件已发生但回执未保存时，从该阶段的核对步骤续跑。

<a id="adj-factor-existing-keys-cost-20261125"></a>

### 26.5 文件、请求、空间和续跑工作量

| 项目 | 依据和推算方法 |
| --- | --- |
| 日期、行数和文件 | 正式日历 3,134 个目标交易日，两层各 3,134 份文件，实缺 0。Parquet 元数据为 Raw 13,118,649 行、122,346,567 字节，Silver 12,270,641 行、114,469,743 字节，合计约 225.85 MiB。此前只读核对 202 只股票，已知 2,743 个日期存在因子差异。全市场最多替换 6,268 份，具体取每层改值和补齐日期的并集 |
| 请求量和取数时间 | 首遍至少 3,134 次按日请求。旧 Raw 最大单日 5,586 行，13 个源样本均不足 6,000 行。按现行短页结束语义，单日 `n` 行需要 `floor(n / 6000) + 1` 次，整数满页含空末页。一日一页、串行、无额外限流等待时，按 §26.7 的 0.074–0.166 秒/日外推，约 232–520 秒纯取数。额外分页、限流和失败重取单计 |
| 本地处理与空间 | §26.9 同口径的 13 日读入已有响应、内存合并及核验共 0.337 秒，按每日期同成本外推约 81 秒。正式 staging 序列化、替换和读回另计。225.85 MiB 是旧文件压缩体积参照。Raw 原键不增，Silver 增加第 26.3 节的实际补齐键。峰值空间按实测候选、差异与审计清单、响应捕获、回执和 DuckDB 临时空间汇总 |
| DG 事件 | 仅文件验收的范围产生 0 条新事件。按需登记按 `4 × 已核定的 Raw 登记日期数 + 5 × 已核定的 Silver 登记日期数` 测算，每层日期只计一次。Silver 仅在实际需要新输入关联时计入同值文件。核定登记清单后再估时，实际吞吐量待验证 |
| 续跑和最终验收 | 计入检查点及身份核验、中断日期完整重取、状态不确定文件读回和逐日结果归并。按需登记阶段另计事件去重及读回。隔离恢复实测见 §26.7 |
| 补齐和审计 | 样本 1,883 条按已确认规则进入 Silver 补齐清单。全区间补齐数、涉及日期及其余待审量按实际对账统计。对其余待审键分别给出结论和证据 |

上述时间用于分项估算。正式文件阶段另计发布和最终读回，有 DG 登记清单时单计登记。历史行情、指标及 Prod 的工作量按因子改值和已有产物对账的实际范围另计。

### 26.6 验收和交付

| 验收项 | 检查数据与结果 |
| --- | --- |
| 按源改值 | 11 月 23 日 `920662.BJ` 从旧值 `14.0053` 改为源值 `1.064`。现行普通历史补缺入口遇到原值不同继续拒绝 |
| 少返回保留 | 2014-01-02 的 `000751.SZ` 源端缺行，原 Silver 值 `3.371` 保留，必需覆盖通过 |
| 直接补齐 Silver | 2014-01-02 的 `600832.SH` 旧 Raw 为 `17.155`，Tushare 为 `17.1552`，旧 Silver 缺失。样本须以 `17.1552` 补齐，且等于同日合并后 Raw 中的值。另证仅有此类新增时会发布 Silver 文件 |
| 其余键与现行检查 | 源端独有且旧 Raw 不存在、退市日及之后、日期无法确认、或无法归入旧规则缺口的样本，列出待审。缺行后低于现行最低覆盖、日期错误、重复键或错误身份，应得到对应失败结果。针对 2026-10-28 起同时核验同日 Raw 源一致性 |
| 失败与续跑 | 样本覆盖两层同值、单层及两层变化、分页中断、Raw 已提交而 Silver 尚未提交、替换后回执缺失。隔离验收证明文件阶段可独立完成及续跑 |
| 正式读回及下游输入 | 按资产及日期归并读回和校验结果，交付 Raw/Silver 改值、Silver 补齐、少返回保留、其余待审和未完成日期。下游使用清单核定股票、日期及实际行情差异 |
| DG 按需登记 | 验证仅文件验收时 DG 原事件保持且无新事件。指定登记时只追加核定范围，复查新 Check 的目标物化和适用的日报输入关联。验证事件写入结果不确定后可以安全续跑 |

回归使用现有 `test_adj_factor_retained_source_policy.py`、`test_adj_factor_silver_publication.py`、`test_adj_factor_checks.py`、`test_adj_factor_repair_retired_scope.py` 及日线、分钟、周月线相关测试。历史离线入口新增的行为和跨阶段恢复按上述样本覆盖。隔离检查与正式验收分别记录。

<a id="adj-factor-history-refresh-sample-20261125"></a>

### 26.7 前置取数及隔离恢复实测

2026-11-25 北京时间 09:24 首取、09:27 复取。用已安装 SDK、`TushareResource`、`iter_tushare_pages` 按真实字段及 `limit=6000` 取样。2014-01-02、2026-11-23、2026-11-24 各一页，分别返回 2,464、5,586、5,586 行，单页耗时 0.074、0.148、0.166 秒。11 月 24 日复取一页耗时 0.145 秒，与初次逐行一致。取数耗时不含进程启动、输出及限流等待。

前置四日期控制实验中，复用三个已完成检查点读取候选 205,464 字节，检查点耗时 2.29 毫秒。第四日重取一页后重新生成、校验和计算差异分别耗时 0.008、0.024、0.008 秒。11 月 23 日在 `/private/tmp` 的隔离原子替换中，模拟替换成功、回执未写，续跑核对 57,885 字节后补回执，耗时约 0.73 毫秒，未重复取数或替换。读回及检查约 14.34 毫秒。以上为隔离环境单分区和样本阶段的成本。


<a id="adj-factor-history-refresh-omissions-20261125"></a>

### 26.8 两个早期日期的缺键复核（2026-11-25）

复核范围仅为 `2009-01-05`、`2014-01-02` 及该两日少返回的 41 个股票日期键。用原取数入口重复按日查询，再设 `limit=1000` 强制分页。前一天两页为 `1000+574`，后一天三页为 `1000+1000+464`。拼接后的代码、日期、因子值与各自 `limit=6000` 的结果完全相同。41 个键逐股使用日期区间复查，29 次和 12 次均取数成功，但各自目标日始终无该键。窗口分别为 `2008-12-01` 至 `2009-02-27`、`2013-12-02` 至 `2014-02-28`。这些证据排除了本次按日分页漏取，能确认的是源接口的当前返回，无法据此确定源端移除时间。

| 当日旧 Raw 被少返回的键 | 2009-01-05 | 2014-01-02 | 两日合计 |
| --- | ---: | ---: | ---: |
| 旧代码仍有成交，同日新代码仍有因子 | 2 | 3 | 5 |
| 早于现行生命周期的上市日，均为北交所代码 | 1 | 5 | 6 |
| 其余，Tushare 当日日线无对应记录 | 26 | 4 | 30 |
| 合计 | 29 | 12 | 41 |

**换码的 5 条已核对到同一证券。** 现行股票身份映射和公司披露均支持 `000022.SZ → 001872.SZ`、`000043.SZ → 001914.SZ`、`300114.SZ → 302132.SZ`。旧 Raw 在这 5 个证券日期上同时有新旧代码，两套因子值各自相等。当前源端只在新代码返回因子，两代码的源日线仍同时返回，成交量各自相同。2014-01-02 正式 Silver 股票日线在这 3 对代码中已只保留新代码。结论限这两个样本日，不能推定整个历史和所有消费者都已正确处理换码。[招商港口换码公告](https://static.cninfo.com.cn/finalpage/2018-12-24/1205685040.PDF) · [招商积余年度披露中的换码记录](https://static.cninfo.com.cn/finalpage/2026-08-27/1225508382.PDF) · [中航成飞换码实施公告](https://static.cninfo.com.cn/finalpage/2025-02-15/1222544408.PDF)

**早于现行上市日的 6 条按既有 Silver 筛选规则不会纳入。** 2009-01-05 为 `920017.BJ`。2014-01-02 为 `920017.BJ`、`920047.BJ`、`920090.BJ`、`920139.BJ`、`920198.BJ`。这是对照当前生命周期得到的规则结果，不能反推旧 Raw 源记录无效，也不能作为删除 Raw 的依据。

**无当日行情的 30 条，部分已有独立停牌事实。** 2009 年样本中，8 个代码的公司披露证实样本日处于暂停上市期间，另外 18 个代码仍未逐一证实停牌或暂停上市。2014 年的 4 个代码均有暂停上市披露，湖中该日的 Raw、Silver 和 Gold 前复权日线均无对应记录。`000693.SZ` 的新源因子从其恢复上市日 `2014-01-10` 再出现。该组只能证明相关日期没有行情，不能单凭这一点判旧因子应撤回。

- 2009 年公告：[000156.SZ](https://static.cninfo.com.cn/finalpage/2012-03-06/60628416.PDF)、[000403.SZ](https://static.cninfo.com.cn/finalpage/2009-05-04/52034098.PDF)、[000498.SZ](https://static.cninfo.com.cn/finalpage/2012-10-24/61693484.PDF)、[000506.SZ](https://static.cninfo.com.cn/finalpage/2017-01-06/1202994201.PDF)、000529.SZ [暂停](https://static.cninfo.com.cn/finalpage/2008-09-03/42942073.PDF)及[恢复](https://static.cninfo.com.cn/finalpage/2015-04-25/1200910340.PDF)、[000672.SZ](https://static.cninfo.com.cn/finalpage/2009-05-06/52124271.PDF)、[000688.SZ](https://static.cninfo.com.cn/finalpage/2009-11-10/57275520.PDF)、[600854.SH](https://static.cninfo.com.cn/finalpage/2009-11-09/57269636.PDF)。
- 2014 年公告：[000693.SZ](https://static.cninfo.com.cn/finalpage/2014-01-10/63471125.PDF)、[000751.SZ](https://static.cninfo.com.cn/finalpage/2014-07-23/1200071837.PDF)、[600087.SH](https://static.cninfo.com.cn/finalpage/2013-08-24/62987864.PDF)、[600385.SH](https://static.cninfo.com.cn/finalpage/2014-07-31/1200090979.pdf)。

反例同样存在。以源端同日停复牌记录中 `S`、时段为空且无同日 `R` 为准，2009-01-05 有 47 个代码、2014-01-02 有 113 个代码同时满足全天停牌、同日无日线且仍返回因子。这两组覆盖了各日返回因子中所有无日线的代码。上表缺失且无日线的 30 个键，在源端同日停复牌响应中也没有记录。这说明两个样本日的因子返回与源端日线和停复牌覆盖有对应关系，仍需源端确认是否有意按此处理历史。Tushare 的日线合同明确停牌期间无日线，股票复权因子公开合同没有说明本次历史缺键是何种修订。附带的两次多代码区间日线返回为空，与按交易日查询中有成交的换码样本冲突，未用来判断是否有行情。[Tushare 复权因子说明](https://tushare.pro/document/2?doc_id=28) · [Tushare 日线说明](https://tushare.pro/document/2?doc_id=27) · [Tushare 停复牌说明](https://tushare.pro/document/2?doc_id=214)

**适用结论。** 已记录的源端少返回只说明本次响应缺少这些键。当前候选按 §26.3 保留各层已有记录及旧值，并留下缺键证据。

<a id="adj-factor-existing-keys-sample-20261125"></a>

### 26.9 现行口径的 13 日样本（2026-11-25）

复用 2014 年首个交易日、2015 年至 2026 年随机抽取的 10 个日期、2026-11-23 和 2026-11-24 已取得的源响应。只读旧 Raw、旧 Silver 和股票生命周期，按 §26.3 在内存对账、合并并核对候选，计时 0.337 秒。未请求新源数据或发布文件。

| 层 | 共有键改值 | 共有键同值 | 源端少返回并保留 | 直接补齐 | 其余待审 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Raw | 39,323 | 16,134 | 1,058 | 0 | 0 |
| Silver | 37,853 | 15,721 | 10 | 1,883 | 0 |

直接补齐的 1,883 条分布在 11 个日期、257 只股票。逐条核实同日 Tushare 和旧 Raw 均有值、旧 Silver 缺失，日期全部早于各股退市日，且各股在 2026-10-28 前已经退市。13 日候选验证 Raw 键集合未增减、Silver 仅增加判定集合，必需覆盖及适用的同日 Raw 一致性通过。2014-01-02 的 217 条中，`600832.SH` 补入 `17.1552`，`000751.SZ` 保留原值 `3.371`。11 月 24 日两层均同值。样本量仅反映这些日期。

此前只读对账确认 202 只股票有 216,437 条已有因子与源值不同，涉及 2,743 日。另有 240,431 条旧 Raw 键早于现行生命周期表记录的上市日，Tushare 本次未返回，按本方案保留旧值并记录。以上为全区间对账前的样本证据，正式发布结果见 §26.12。需要新版 DG 证据的范围另按 §26.4 核定。


<a id="adj-factor-history-refresh-isolated-20261125"></a>

### 26.10 离线入口实现及隔离验收（2026-11-25）

在 orchestrator 项目内使用 `.venv/bin/python3 -B -m orchestrator.defs.bootstrap.adj_factor_history_refresh_cli`。`prepare` 接受 `--operation-id`、`--start-date`、`--end-date`，`publish` 使用原 `--operation-id`。两者支持显式的 `--lake-root` 和 `--staging-root`。隔离准备需要 `--registered-days-file` 和 `--source-snapshot-dir`，正式路径拒绝这两种样本输入。手工事件阶段需要 `--event-scope`，内容为 `items` 对象列表，每项指定 `layer` 和 `day`。Silver 使用已核实的 `lifecycle_materialization_id`。Raw 同值时还需指定核实后的 `raw_materialization_id`，Raw 已变更时绑定该次离线刷新已登记的 Raw。

每个执行目录包含 `plan.json`、逐日准备检查点和 `sealed.json`。候选、源响应、差异 Parquet 和输入身份按日期保存，候选验证通过才进入发布。文件阶段通过逐层回执和最终 `published.json` 交付。已替换的目标可用封存摘要识别并重新读回，已有通过回执的目标核对身份后复用。

| 隔离范围 | 实际结果 |
| --- | --- |
| 2014-01-02 | Raw 改 2,212 条、保留少返回 12 条，Silver 改 2,012 条、补齐 217 条、保留少返回 1 条。读回 `600832.SH` 为 17.1552、`000751.SZ` 为 3.371 |
| 2026-11-23 | Raw 与 Silver 各改 4,720 条。两层读回 `920662.BJ` 均为 1.064 |
| 2026-11-24 | 两层内容同值，跳过替换，文件身份不变 |
| 准备中断及续跑 | 第一天写好检查点后中断。续跑原样复用该检查点，只加载后二日保存的源响应。第一天核对及续跑启动合计 0.009 秒 |
| 发布中断及续跑 | 2014-01-02 Raw 替换并读回后、通过回执落盘前中断。续跑从目标摘要识别并核验该文件，Raw 的文件身份不变，然后完成 Silver 和后二日。续跑发布及读回 0.052 秒。成功后用同标识重放 0.012 秒。另在 11 月 23 日样本中强制退出发布进程，使用同标识从新 CLI 进程续跑，Raw 文件身份保持，Silver 读回通过 |
| 文件和数据边界 | 三个交易日、六份复权因子文件，副本在 `/private/tmp`。准备了四份需提升的候选，共 94,399 字节。发布后执行目录剩余证据共 1,131,929 字节。验证复用源响应，新增源请求 0，正式湖、正式 staging 及正式 DG 事件写入 0 |

共 71 项定向测试及 16 个子测试通过，包括源端空整日、错日期、重复键、无效值、页未结束、少返回保留、源端独有进入待审、只补 Silver、不符截止规则、候选被改及替换后回执恢复。事件测试仅用临时 Dagster 实例，验证文件发布默认零事件，以及显式事件登记可以续跑且 Check 指向对应物化。Ruff 语法门禁及本次文件规则检查已通过。

纯取数延用 §26.5 的 232–520 秒条件估算。样本中准备第一日含启动约 0.101 秒，实际替换和读回单日最慢的 2014 年样本含故障及恢复约 0.031 秒。按这两个样本值乘 3,134 个日期，本地过程参考量级约 414 秒。与纯取数合计约 **11–16 分钟**，假设每日一页、源端无额外等待、正式盘吞吐量与隔离盘接近。该值用于维护窗口判断。正式取数持续配额、实际变动文件数、外置盘写入及读回吞吐量以正式阶段实测为准。维护窗口不足时停在候选阶段并保留检查点。正式读取和文件发布仍按分阶段授权，按需事件另行核定。

<a id="adj-factor-reviewed-keys-20261125"></a>

### 26.11 六个已审定的股票日期键

全量准备执行标识 `ab48f09c-7569-4e22-9b9c-9290709aa034`。该次对账保存的两日源响应、差异及文件身份是本节执行依据。管理员确认补两天共六条 Silver 股票复权因子，补齐 2026-02-03 同日 Raw 缺失的四键，并把 2015-05-20 的两个既有 Raw 值修正为同日源值。

| 因子日期 | 股票代码 | 同日旧 Raw | Tushare 源值 | 已核实情况 |
| --- | --- | ---: | ---: | --- |
| 2015-05-20 | 600832.SH | 17.3130 | 17.3131 | 退市当天，旧 Silver 筛选遗漏 |
| 2015-05-20 | 601299.SH | 1.1570 | 1.1565 | 退市当天，旧 Silver 筛选遗漏 |
| 2026-02-03 | 002231.SZ | 缺失 | 3.0945 | 旧 Raw 导入时已缺 |
| 2026-02-03 | 300344.SZ | 缺失 | 4.7435 | 旧 Raw 导入时已缺 |
| 2026-02-03 | 300391.SZ | 缺失 | 3.7863 | 旧 Raw 导入时已缺 |
| 2026-02-03 | 603056.SH | 缺失 | 1.0535 | 旧 Raw 导入时已缺 |

按日期使用独立 staging 执行目录。先核对原封存、同日源、正式文件及生命周期身份，按上述明细生成 Raw 候选。Silver 复用现行显式键补齐 SQL，输入为同日 Raw 候选。逐键对账核实其他记录逐字段相同、增加和改值的键等于明细、两层补入值等于同日源值。复用现行候选检查与逐文件发布回执，先 Raw 后 Silver。异常或目标身份冲突时保留现场，续跑识别已替换文件并读回；重跑只完成未验收文件。离线执行只访问列明的两天分区和证据，不触发 DG 作业、事件或下游。写入前以文件副本验证新增、改值、漏键拒绝和逐文件续跑。

两天旧 Raw/Silver 四文件共 156,201 字节，同日源响应和差异共 721,699 字节，日历和股票生命周期文件共 223,944 字节，输入文件合计 1,101,844 字节。每个批准日期至多生成两份候选。发布读回及续跑以实际候选与回执为准，追加读取止于该日期的证据、候选和目标文件。新增源请求 0 次。正式读回后把专项回执与原全量准备对账，原全量清单保留原始文件身份；后续全量发布前需重新准备这两天，复用已保存的同日源响应。

**正式结果。** 专项执行标识 `169cf1a3-3525-45be-a385-b33c17f46a2e`。北京时间 2026-11-25 14:33:44–14:33:45 发布并读回，进程实测 1.01 秒，四份候选共 87,527 字节。隔离验证使用这两天的文件副本，通过漏源键拒绝、Raw 已替换而回执未完成后的续跑及重复发布。正式复验逐份核对已审核候选的摘要、目标行数和上述六个键在两层的值。

| 因子日期 | Raw 读回结果 | Silver 读回结果 |
| --- | --- | --- |
| 2015-05-20 | 2,745 行，原有两键按源改值 | 2,486 → 2,488 行，补齐两键 |
| 2026-02-03 | 5,474 → 5,478 行，补齐四键 | 5,459 → 5,463 行，补齐四键 |

专项回执位于正式 staging 的 `adj_factor/history_refresh/169cf1a3-3525-45be-a385-b33c17f46a2e/published.json`。DG 事件写入和下游触发均为 0。专项发布改变了上述两日四份文件的身份。当时原全量批次停在准备阶段，后续清单修正和正式发布见 §26.12。

<a id="adj-factor-refresh-publish-20261125"></a>

### 26.12 在原执行目录修正候选并发布

管理员批准沿用 `ab48f09c-7569-4e22-9b9c-9290709aa034`。以 §26.11 已通过的专项回执为依据，在原 staging 仅修正 2015-05-20 的 Silver 候选及 2026-02-03 的 Raw、Silver 候选。基于现有候选补齐已核定键及值，并校验候选行数、键值与现行文件检查。2015-05-20 的 Raw 候选已含同值的两键，直接复用。更新两日逐层目标身份、候选摘要、动作计数和检查结果。原差异文件保留准备时证据，补数回执记录待审项如何消解。

修正每份候选使用同文件系统的临时输出。替换前保存两日更新所需的旧摘要及新候选身份。更新两个逐日回执后最后原子更新封存摘要；中断时按已保存身份续做这三份候选和两份回执。修正只涉及上述两日。随后以原离线入口 `publish` 执行，3,134 日候选中变动的 6,266 份文件逐份原子替换、读回和保存回执，逐日续跑。此次源请求为 0，不复制其余 3,132 日候选，不另跑全量对账，不执行 DG 事件登记或下游任务。

需修正的三份现有候选共 79,072 字节，另核对已包含同值两键的 16,258 字节 Raw 候选。修正与中断恢复的额外空间为这三份更新输出及两日回执，源响应保留在原位置。正式发布和读回的工作量按 6,266 份替换、两个同值分区文件检查和已记录回执续跑计算，实际耗时以本次运行实测为准。

**正式验收。** 北京时间 2026-11-25 14:52:46 至 14:53:23，`publish` 实测 36.57 秒，3,134 日全部完成，阻塞日期 0，Raw、Silver 各替换 3,133 份。2026-11-24 两层文件通过同值读回。专项补齐的六个键全部保留，两层与已核定源值一致。2015-05-20 读回 Raw 2,745 行、Silver 2,714 行。2026-02-03 读回 Raw 和 Silver 各 5,478 行。

两日候选修正依据和封存摘要保存在原执行目录的 `reviewed-keys-amendment.json`，正式读回结果位于同目录的 `published.json` 与逐层发布回执。此次新增源请求、DG 事件写入和下游触发均为 0。

## 27. 2026-11-25：复权因子下游 sensor 关闭执行

### 27.1 目标、依据和范围

管理员本轮明确授权梳理并关闭 DG 中复权因子相关下游 sensor。只操作现有 sensor 的启停开关，不修改数据或源码，不取消在途任务。原方案 §11 承接本步；§26 的因子历史发布结果保留，不因暂停下游重新执行或撤回。

通过正式 GraphQL 读取 187 个已加载资产的 `assetKey/dependencyKeys/jobNames` 和 129 个 sensor 的 `name/id/targets/sensorState`。核对当前源码、run-status 绑定和 CodeGraph 的 `load_factor_changed_codes` 调用方，确认股票周期历史修复虽然没有作为普通资产声明依赖，仍会读取相邻两日 `silver_adj_factor`。正式版本 1.13.26，位置 `orchestrator`，仓库 `__repository__`，3000 端口监听进程的 `DAGSTER_HOME` 为 `/Users/congming/.goldenshare/dagster_home`。

### 27.2 精确关闭名单及原状态

| 业务范围 | sensor | 原状态 |
| --- | --- | --- |
| 股票技术面因子更新 | `raw_tushare_stk_factor_pro_update_job_sensor` | RUNNING |
| 股票技术面因子专属交易日注册 | `stock_factor_pro_trade_day_sensor` | RUNNING |
| 股票日线前复权更新 | `gold_stock_daily_qfq_update_job_sensor` | RUNNING |
| 股票日线前复权历史修复 | `gold_stock_daily_qfq_factor_repair_job_sensor` | RUNNING |
| 股票日线前复权九转 | `gold_stock_daily_qfq_nineturn_update_job_sensor` | RUNNING |
| 股票日线前复权九转 Prod 发布 | `prod_core_stock_daily_qfq_nineturn_sync_job_sensor` | RUNNING |
| 股票日线趋势通道更新 | `gold_stock_daily_trend_channel_update_job_sensor` | RUNNING |
| 股票日线趋势通道历史修复 | `gold_stock_daily_trend_channel_repair_job_sensor` | RUNNING |
| 股票日线趋势通道专属交易日注册 | `stock_daily_trend_channel_trade_day_sensor` | RUNNING |
| 股票分钟前复权更新 | `stock_mins_qfq_daily_sensor` | RUNNING |
| 股票分钟前复权历史修复 | `stock_mins_qfq_factor_repair_sensor` | RUNNING |
| 股票分钟前复权 MACD/KDJ 更新 | `gold_stk_mins_qfq_macd_kdj_daily_update_job_sensor` | RUNNING |
| 股票分钟前复权 MACD/KDJ 历史修复 | `gold_stk_mins_qfq_macd_kdj_repair_job_sensor` | RUNNING |
| 股票分钟前复权九转 | `gold_stk_mins_qfq_nineturn_update_job_sensor` | RUNNING |
| 股票周线复权 Raw 更新 | `raw_stock_weekly_update_job_sensor` | RUNNING |
| 股票月线复权 Raw 更新 | `raw_stock_monthly_update_job_sensor` | RUNNING |
| 股票周线复权 Silver 更新 | `silver_stock_weekly_update_job_sensor` | RUNNING |
| 股票月线复权 Silver 更新 | `silver_stock_monthly_update_job_sensor` | RUNNING |
| 股票周/月复权 Raw 历史修复 | `raw_stock_period_history_repair_job_sensor` | RUNNING |
| 股票周/月复权 Silver 退市历史清理 | `silver_stock_period_retirement_cleanup_job_sensor` | STOPPED |

20 = 2 + 2 + 2 + 3 + 2 + 2 + 1 + 6。关闭运行中的 19 项；最后一项原本停止，不调用写入接口。两个专属分区注册 sensor 一并关闭；共享的股票、分钟线和 ETF 交易日注册保留，以免阻断其他数据集。

股票技术面因子 `stk_factor_pro` 的 Raw 资产直接声明 `raw_tushare_adj_factor`，并沿同一个任务发布 Silver；日线和分钟前复权读 `silver_adj_factor`，其后的九转、MACD/KDJ、趋势通道及发布属于间接下游。股票周/月线当期直接取源端复权行情，Silver 消费对应 Raw；历史修复使用本机因子变化名单，退市清理消费 Silver 完成记录。因此将周期复权这组的当期、历史、发布和清理 sensor 一并列入，避免遗漏同一组输出的自动入口。

### 27.3 保持原状及排除项

以下 4 项是复权因子自身的取数/标准化，不在本轮“下游”关闭范围，预检均 RUNNING：

- `raw_adj_factor_update_job_sensor`
- `silver_adj_factor_update_job_sensor`
- `raw_fund_adj_update_job_sensor`
- `silver_etf_adj_factor_update_job_sensor`

当前已加载图中 `silver_etf_adj_factor` 没有进一步的计算下游。普通股票日线、原始/未复权分钟线、指数周/月线、指数技术因子、原始股票九转、ETF 其他数据集、市场宽度、涨跌幅分布、资金流和综合审计保持。没有仅凭“技术因子”或“复权”字样扩大到所有指数或 ETF 任务。

停用是 Dagster DB 中的 sensor 状态变更，不是修改代码里的 `default_status`，也不是修改 Prod Ops 的调度。已提交的业务数据保持，关闭 sensor 不取消已有 job；已在执行的 tick 可能完成收尾，不能把开关关闭表述为没有任何在途动作。

### 27.4 执行方法、失败和恢复

官方传感器文档说明 UI/GraphQL 可以覆盖默认启停状态：[官方 API 文档](https://dagster.io/docs/api/dagster/schedules-sensors)。Context7 本次查询失败，改以官方文档和本机已安装的 GraphQL 定义核对；`dg api sensor --help` 表明该 CLI 面向 Dagster Plus，且只有读取命令，本地 OSS 关闭复用正式 GraphQL。

本机已读 `dagster_graphql/schema/sensors.py::GrapheneStopSensorMutation` 与 `implementation/fetch_sensors.py::stop_sensor`，原生接口使用已有 sensor 的复合 ID，调用 `instance.stop_sensor`。执行命令的工作目录固定为 `/Users/congming/github/goldenshare/lake_console/orchestrator`；目标正式实例是上述 `DAGSTER_HOME`，不新建或初始化实例。

临时入口：`.venv/bin/python -B /private/tmp/dg-adj-downstream-sensors-20261125/pause_sensors.py`。脚本只编排现有 `curl` 对本机 GraphQL 的请求，状态写入固定为下列 mutation，不增加自身状态表或重试。目标 ID、名称、旧状态和 job 绑定从 `targets.json` 取得；启动时重新读取当前名单和状态，身份不匹配即停。先关闭计算末端/发布和修复，再关闭上游计算及专属注册，避免关闭期间父任务完成继续触发子任务。

```graphql
mutation Stop($id: String!) {
  stopSensor(id: $id) {
    __typename
    ... on StopSensorMutationResult {
      instigationState { id name status repositoryName repositoryLocationName }
    }
    ... on PythonError { message }
    ... on UnauthorizedError { message }
  }
}
```

每项返回必须是正确位置/仓库、正确名称和 ID，且状态为 STOPPED，随后保存该次响应。出现 HTTP、GraphQL 或身份问题立即停止后续写入；保留已停状态，不为补齐结果切换到 SQL 直写、重启 daemon 或改 Definitions。中断续做先批量读回，原 STOPPED 不操作，已成功停止的不重复写，仅对尚为 RUNNING 的原目标调用一次。未来恢复需重新授权，并按原状态只对 19 项使用原生 `startSensor(sensorSelector: ...)`；不能自动开启原已停的清理项。

读取 sensor 元数据及最多 100 条活动任务元数据，不读取事件历史、业务数据或行情文件。预检活动任务实际返回 4 条：3 个无关排队任务、1 个无关运行中任务；本轮目标任务的运行中/排队数量为 0。不取消它们，不改全局队列或并发。

### 27.5 预算和验收标准

只对 19 个运行中目标各发 1 次原生停止 mutation；原 STOPPED 项写入为 0。最后通过 1 次批量状态查询读回所有 129 个 sensor，对照目标 20 个全部 STOPPED、其余 109 个启停状态不变。正式状态预检和最终读回均只访问已有实例元数据，不执行 sensor 函数、源探测、readiness、job 或检查。不得把正在运行 sensor 的 cursor 自然推进误判为本次改写；本步不发 cursor 更新请求。

Lake 文件、Tushare、Prod DB、动态分区和 Dagster event 写入均为 0；不改 service 或代码位置。19 次状态写入只涉及 sensor 开关，耗时及返回状态按实际记录验收，不预设无依据的性能保证。临时脚本、输入和响应位于 `/private/tmp`；正式结果在 §27.6 回填后删除无用临时文件。本轮不运行测试、不安装依赖、不提交或部署；验收依真实开关读回而不是隔离测试模拟。

### 27.6 正式结果

执行前范围、API、身份及恢复方式已审计，管理员的本轮关闭指令覆盖上述精确下游范围。北京时间 2026-11-25 19:00:01.264435 开始，19:00:01.775843 完成，包含停止前重新读取状态、19 次原生停止及最后批量读回，实测 0.511 秒。

| 验收项 | 真实结果 |
| --- | --- |
| 目标名单 | §27.2 的 20 个名称和复合 ID 均在正式位置匹配；job 绑定与预检一致 |
| 本次状态写入 | 19 次 `stopSensor` 均返回 `StopSensorMutationResult`，位置、仓库、sensor ID/名称和 STOPPED 状态正确 |
| 原已停项 | `silver_stock_period_retirement_cleanup_job_sensor` 不发 mutation，保持 STOPPED |
| 最终目标状态 | 20 个目标全部 STOPPED |
| 其他 sensor | 对 129 个 sensor 全量启停元数据逐项比较，剩余 109 个状态变化为 0 |
| 复权因子本身 | §27.3 的 4 个 Raw/Silver sensor 保持 RUNNING |
| 在途目标任务 | 最后按目标 job 名称筛选活动/排队记录，匹配 0 条；查询未达到 100 条边界 |
| 任务及数据写入 | 未触发、取消或补跑 job；未执行 sensor evaluation、readiness、资产检查、动态分区或 Dagster event 写入；未读取或写入 Lake 行情、Tushare 或 Prod DB |
| 代码与服务 | 无 Python/Definitions/default_status/cursor/并发配置变更；没有重载、重启、提交或部署 |

本轮实际本机 GraphQL 请求为 4 次只读元数据查询和 19 次停止 mutation。原始回执在临时目录完成逐项检查；全部有效名称、原状态、完成时间、恢复条件及数量已归入本节，临时编排脚本、响应及文件副本随后清理，不另建重复的过程报告。

本次只确认自动入口已停止，不以 STOPPED 证明业务数据正确、历史重刷完成或晚间数据已齐备。未来如需恢复，先核对当前代码和任务安排，再由管理员明确授权开启原 RUNNING 的 19 项；已停的退市清理项继续按其独立审批边界处理。

<a id="adj-factor-20261203-one-key"></a>

## 28. 2026年12月3日天广实复权因子补齐

### 28.1 范围与执行

本次只补正式 Raw 中 `920319.BJ / 20261203 / 1.0`，通过原 `silver_adj_factor_update_job` 生成同日 Silver。Tushare 单代码返回唯一合法值 `1.0`。12 月 4 日 00:18，按 Raw 原请求以 6,000 行页长读取单日三列，一页返回 5,588 行。与现有 5,587 行对账，新出现一个键、没有源端删键、已有 5,401 个键的值发生变化，按六位小数比较仍有 5,401 项差异。历史重刷入口要求 Raw、Silver 旧文件同时存在，不能用于本次 Silver 尚未发布的日期。

工作目录为 `/Users/congming/github/goldenshare/lake_console/orchestrator`，正式 `DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`。先查两项 job 的活动运行并确认目标日分区已登记、可信输入文件身份未变、正式 Lake 与 staging 同设备可用。用 DuckDB 对当日 Raw 原三列加上核定键，写至 `data_lake_staging/adj_factor/history_refresh/<执行标识>` 下的独立执行目录。沿原复权因子历史发布的操作锁和逐文件发布 helper，使用候选完整校验、文件身份和摘要检查、同设备 `os.replace()`、逐文件状态记录及原操作续跑；对计划中的目标日和键做绑定。以双向差集确认旧 5,587 行逐值保留，候选恰新增该键且共有 5,588 行。单文件检查复用 `audit_adj_factor_candidate_rules` 的 Raw 规则。失败保留候选和记录，身份变化即停，同一次提交不重复插入。

Raw 正式文件读回后用原 `raw_adj_factor_update_job` 的检查选择运行当日原检查，保留 Raw 原物化和原运行。原 Silver 任务用空配置按同日已登记分区提交，以 `/usr/bin/curl --fail-with-body -sS http://127.0.0.1:3000/graphql --max-time 25 -H 'Content-Type: application/json' --data-binary @<请求文件> --output <响应文件>` 进入原队列，回执不明时按任务和日期查重。Silver 自己生成、验证候选并发布，同日四项原检查绑定本次物化通过后再读回键值和行数。

### 28.2 预算及验收

输入为一份当日 Raw 及必要生命周期/日历事实，正式新增一个 Raw 键和一份同日 Silver。候选按现有 Raw 5,587 行加一个键估算；实际已有 Raw 56,673 字节，正式候选大小由读回记录。准备和发布共一次候选计算、一次原子替换、一次正式 Raw 校验；依次执行一个 Raw 检查任务和一个 Silver 原任务。收尾只核对这两份当日文件、已核定键和原检查，续跑复用已发布的合格文件及状态。先用隔离小样本验证补一键、保留已有值及重复执行，再进入正式路径。

### 28.3 正式执行及验收

隔离样本按一个已有键加一个核定键验收，重复执行读回同一提交结果。正式 Raw 候选双向差集只新增 `920319.BJ / 20261203 / 1.0`，原有 5,587 行无删改；候选校验、原子发布和读回完成。Raw 检查运行 `57b33513-5eab-4b9b-abea-f037689145ff` 于北京时间 12 月 4 日 00:21:17 成功，三项原检查均关联既有 Raw 物化 `8595030`。

正式 Silver 运行 `5eef6b31-76f6-4bc3-826b-8f7bc1c56f07` 于 00:21:46 成功，四项原检查均关联新物化 `8599974`。00:22:01 验收读回 Raw 和 Silver 各 5,588 行、天广实的因子均为 `1.0`。Silver 应覆盖缺失、非允许代码、实际源值缺失或多出均为零。逐文件摘要、行数和检查证据见 `/private/tmp/dg-adj-factor-20261203-raw-silver.AAVpSr/acceptance.json`。

<a id="adj-revision-fix-20261213"></a>

## 29. 第一步实施设计，修正 17 个交易日的股票复权因子

**2026-12-13 休市期间已发布并验收通过。** 对应[资产设计 §18](dagster-adj-factor-asset-design.md#adj-revision-plan-20261213)。沿用 §26 的维护入口和[资产设计 §15.3](dagster-adj-factor-asset-design.md#adj-factor-retired-retention-plan-20261028) 的保留规则。§29.1–29.4 保留执行前的审计、预算和验收方法，[§29.5](#adj-revision-accepted-20261213)记录正式结果。§28 的补键验收只证明当时批准的补键和两层检查结果。

### 29.1 同日核对依据

以正式上交所交易日历的开市日为准。对 2026-11-19 至 2026-12-11 的 17 日股票复权因子，用 Tushare MCP 按交易日各取一次 `adj_factor` 三列，与 DG 同日文件按 `(ts_code, trade_date)` 双向比较。[本地源文档](../../../docs/sources/tushare/股票数据/行情数据/0028_复权因子.md)和[官方说明](https://tushare.pro/document/2?doc_id=28)定义字段。实际历史维护按[现有取数入口](../../orchestrator/src/orchestrator/defs/bootstrap/adj_factor_history_refresh_cli.py)分页，MCP 样本不代替正式执行回执。

| 12 月 13 日观察 | 结果及处理 |
|---|---|
| 记录与值 | 源端 94,965 条，Raw、Silver 各 94,980 条。每层 89,539 条同值、5,426 条异值、15 条仅本地存在。源端单独新增 0 条。两层差异不能相加当作股票日期数。分日明细见[资产设计 §18.2](dagster-adj-factor-asset-design.md#adj-revision-plan-20261213)。 |
| 连续变化 | 11 月 23 日至 12 月 9 日的 13 个交易日，`600185.SH` 源值均为 7.3041，本地通常为 7.3040，12 月 3 日为 7.2890。`600567.SH` 源值为 4.2138，本地为 4.2141。单股区间查询和按日查询相符。两股在 11 月 19 日及 12 月 10 日、11 日两边同值。 |
| 仅本地存在 | 11 月 19 日、20 日各有 `000016.SZ`、`002731.SZ`、`301139.SZ`、`601059.SH`、`601198.SH` 五股，生命周期显示当日已退市。20 日另有 `600185.SH`、`600567.SH`、`688121.SH`、`688496.SH`、`688798.SH` 五股，当日源端停复牌查询均为停牌、时段为空且未见复牌。这 15 个键在本地同日股票日线均无行情。记录这些事实，不据此推测源端删键原因。 |
| 保留规则 | 当日上市有效的股票即使全天停牌仍须满足股票复权因子覆盖。源端本次少返回时按 §26 保留原值，不能认定其已被最新源值证实。11 月 20 日两股单独查询也为空，不跨日填值。天广实 `920319.BJ` 在 12 月 3 日两层与源值均为 1.0，须保留。 |

### 29.2 入口、休市窗口和审核顺序

在 `lake_console/orchestrator` 使用现有 `.venv`、正式 `DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home`。只读取既有 `cn_a_stock_current_trade_days` 登记、Silver 交易日历与股票生命周期。正式目标仅为 `/Volumes/datasource/data_lake` 下 `raw/tushare/adj_factor` 和 `silver/quote/adj_factor` 的 `trade_date=YYYY-MM-DD/part-000.parquet`。候选及其证据仅在 `/Volumes/datasource/data_lake_staging/adj_factor/history_refresh/<operation_id>`。不改 schema、分区、日更任务及既有七项检查。

1. **利用休市窗口。** 正式交易日历中 12 月 12 日、13 日休市，14 日开市。按管理员意见本次沿用原锁、身份检查和检查点，不改锁设计、不先停日更。执行前确认挂载、可写、同一文件系统、剩余空间、已有登记与旧文件，发布前核对同一目标日有无在途写入。休市不代表已停用维护任务。确有冲突只避开该次写入。跨到开市日或中断后再核对同日任务和输入身份，防止用旧候选覆盖更新后的文件。正式执行时另列命令、执行标识及范围。
2. **生成候选。** 获准后使用 `adj_factor_history_refresh_cli` 的 `prepare`，开始、结束日期固定为上述边界，执行标识为新 UUID。逐日使用现有 `TushareResource`，显式请求 `ts_code,trade_date,adj_factor`。Raw 日期保留 `YYYYMMDD`，比较时显式转为日期，Silver 写 `DATE`。复权因子按 `DOUBLE` 原值比较，不以舍入后的展示值决定更新。缺分区、缺文件、空日、分页中断、错日、重复键、非有限或非正值均不得作为有效同日输入。
3. **审核实际差异。** 读取 [prepare 的逐日回执](../../orchestrator/src/orchestrator/defs/bootstrap/adj_factor_history_refresh.py)、`source.json`、`differences.parquet`、`plan.json`、`sealed.json` 和候选摘要。逐日列出两层 `update`、`retain`、`review`、`restore`、`lifecycle_conflict` 及阻塞原因。只批准原键改值和原值保留，不把通用入口支持的 Silver 自动补键带进这次操作。核对代码、日期、旧值和新值，数量相等不能证明名单一致。
4. **确认发布范围。** 现有 `publish_history_refresh` 跳过 `blocked` 日期并继续处理其他 `ready` 日期，`ready` 也不等于所有待审项已经确认。发布前单独审阅全部日期，确保本次执行实际会写入的文件与批准清单一致。现有入口没有按股票挑选发布的开关。若只批准部分范围，按已批准且能由入口准确表达的日期重做准备，不能手改已封存的清单。因阻塞未完成的日期保留在验收表内。
5. **发布与读回。** 获准后对同一执行标识调用 `publish`。校验实现、日历、生命周期、原文件和候选身份，按日逐份先 Raw 后 Silver，仅对变化层执行 `os.replace()`，每一层都核对读回检查和回执。读者可能短暂看到两层不同版本，逐文件替换无法同时提交两层。只在两层均读回后交付该日差异。未变文件不重写。
6. **保留原 DG 事件。** 不执行 [register-events](../../orchestrator/src/orchestrator/defs/bootstrap/adj_factor_history_refresh_events.py)，不回写原业务日的日报。12 月 3 日、11 日正式日报分别引用股票生命周期物化 8595418、8656149。历史登记入口校验最新生命周期，原日报按所用输入版本核对，两者不能简单替代。交付本次执行标识、差异、两层回执及复验结论，保留原日报与事件作为原交付事实。
7. **重新取源。** 对实际改动日各取一套完整同日响应，按 §29.4 记录独立结果。使用现有只读取数及比较逻辑，不能把同一执行标识的 `prepare` 重放当作重新取源。此步骤不依赖第二步开发完成。若核对中断，保留文件验收结果，续查缺证据的日期。

### 29.3 中断、重取和容量

- 准备过程中按日保存检查点。未完成日从第一页重取，已完成日按原计划、文件身份与证据复核。已有封存结果时再次执行同一 `prepare` 会返回原清单。需获取新源值时用新执行标识，不能把续跑当作重新核对。
- 发布时 `prepared` 表示已记录替换意图。若替换成功而回执未写，先按摘要确认目标再完成读回。已 `verified` 的层复核目标身份，Raw 已完成时接续 Silver。原文件、候选、实现、日历或生命周期与冻结计划冲突时停止，列出已换文件和剩余范围，基于实际现状重新核定。不得删回执、强行重放或假定已整体回滚。
- 正常与恢复阶段均报告执行标识、阶段、业务日、当前层、完成与阻塞日数、实际取数页数、差异数、文件数、已用时间和最后完成点。按日汇总后核对总天数及未决项，不能只看进程退出状态。

| 项目 | 可复算的预算 |
|---|---|
| 请求与计算 | 页长 6,000，单日完整拉取为 `floor(当日行数 / 6000) + 1` 页，整页需再取末页。本次单日最多 5,590 行，若不变则首次 17 次。按日将一日响应与两层同日文件交给 DuckDB，不将 17 天明细常驻内存。 |
| 文件与空间 | 本次只读核对 34 份旧文件，Raw 合计 881,611 字节、Silver 合计 905,511 字节。另有日历 92,061 字节、生命周期 132,399 字节。预计替换的 26 份原文件共 1,427,194 字节。候选最多每层每天一份，另有源响应、差异、回执以及中断尝试。旧文件大小不能当作暂存空间上限，发布前按实际候选和剩余空间复核。 |
| 耗时与恢复 | [§26.7](#adj-factor-history-refresh-sample-20261125) 同类 11 月两日单页为 0.148 和 0.166 秒。仅按该样本外推，17 页取数约 2.52 至 2.82 秒。中断日若仍为单页，每次重取增加 1 页。完成日另计证据和文件身份复查。发布续跑无需重新请求源，替换次数以未提交的变化文件为限，另计状态不确定文件读回。 |
| 终验 | 逐日两层共 34 份回执及文件，对照封存输入和差异逐键核验。按 §26.7 的隔离单分区读回与检查 14.34 毫秒作同等工作量参考，34 次约 0.49 秒。另计独立差异核验、行情与指标读取、进程启动、限流和外置盘耗时，未实测总时长。本批补登记 0 条事件。 |
| 再次查源 | 预计 13 个实际改动日各一页，另取 13 次并核对 26 份正式文件。与首次准备合计 17 + 13 = 30 次源请求。按本表单页样本，第二次纯取数约 1.92 至 2.16 秒。实际改动日、分页、重试和阶段耗时另计。 |

### 29.4 两项验收结果和行情样本

| 每个目标日独立记录 | 判定依据 | 怎样处理 |
|---|---|---|
| 文件修正结果 | 以本次核定的源响应、批准改值清单、正式文件摘要、原检查和逐键读回为准。分层标明已验证、无需写入、未完成或失败。 | 任一应改层未验证，不能报该日修正完成。未改层核对未变。已完成日不因源端后续变化被改判为写错。 |
| 最新源值核对结果 | 对已改日用新的请求时间、响应摘要及当前文件版本，分别标明同值、再次变化、少返回或未核实。未改日标明未安排第二次请求。 | 再变化按新差异另列，第一步只交付清单，不自动再次写入。少返回保留，复验失败只补查。没有新请求不能报「与最新源一致」。 |

下列验收样本固定使用本次已核对数据。若正式准备时源值再次变化，保留样本作回归测试，正式读回按实际封存输入独立计算。

1. 使用独立查询对每层逐键做双向差集。旧键不丢、无未批准新增，批准改值等于封存的同日源值，保留与同值项等于原值。按原合约确认 Raw 三项和 Silver 四项对应规则，核对同日 Raw 与 Silver 以及生命周期覆盖。离线规则核验与正式 Dagster Check 事件分列。按 17 天列出已通过、阻塞、待审及未完成项。
2. 在本地股票详情读取链固定复权基准为 2026-12-11。在隔离输入复算后，再使用获准的正式文件做有界读回。若届时已出现更新的基准，按该股实际最新值另算实时预期，不直接套用固定样本。对于未变股票，用浦发银行 `600000.SH` 12 月 3 日收盘 10.35 元、当日及基准股票复权因子均为 17.3771 作对照。交通银行 `601328.SH` 在 12 月 10 日和 11 日的 2.7920、2.8474 均与源端相符，不能将这次正常变化抹平。
3. 宁德时代 12 月 3 日 Silver 的 1 分钟行情有 241 个不同时间点，15:00 收盘价 211.65 元、成交量 459,292 股。按资产设计 §18.1 的固定基准，日线和最后一分钟前复权收盘价均应为 211.65 元，分钟时间及成交量不变。11 月 27 日、30 日、12 月 1 至 3 日的日线原收盘价依次为 215.89、218.80、220.00、212.80、211.65 元，本次五天源值均为 1.9568。五日均价应为上述价格之和除以 5，即 215.828 元。此为独立手算预期，原 12 月 3 日值会得到约 214.44354 元。保留未提前舍入的输入。只验证现场计算，不改写历史指标文件。
4. [历史重刷测试](../../orchestrator/tests/test_adj_factor_history_refresh.py)已有分页中断、候选篡改、替换后回执缺失、待审键、事件重试用例。复用时补核本批同值、停牌少返回、两层都存错、单层中断及有阻塞日仍能部分提交的情况。正式准备前先审阅所需隔离测试范围，隔离测试通过不代替正式读回。

<a id="adj-revision-accepted-20261213"></a>

### 29.5 正式执行与验收（2026-12-13）

**范围和依据。** 北京时间 01:06:35 封存 17 个交易日的准备结果，逐日核对源响应、原文件、差异及候选。确认全部日期可发布、没有同日写入冲突。01:08:24 完成发布和逐层读回，01:12:17 记录终验。执行标识为 `a1f1cea2-eb9c-4c22-8cf8-11fd263bb327`。在 `lake_console/orchestrator` 使用 §29.2 的正式环境，分开执行以下命令，先审核完整清单再发布。

```sh
.venv/bin/python3 -B -m orchestrator.defs.bootstrap.adj_factor_history_refresh_cli prepare --operation-id a1f1cea2-eb9c-4c22-8cf8-11fd263bb327 --start-date 2026-11-19 --end-date 2026-12-11
.venv/bin/python3 -B -m orchestrator.defs.bootstrap.adj_factor_history_refresh_cli publish --operation-id a1f1cea2-eb9c-4c22-8cf8-11fd263bb327
```

**逐日结果。** 两层实际处理的股票和日期相同，改值、少返回保留均按每层计。每一日的待审、补键、生命周期冲突、阻塞和未完成数均为零。表中「同值」指发布后重新取源，与当天两层正式文件逐键相同。

| 交易日 | 首次源行数 | 每层行数 | 改值 | 少返回保留 | 两层文件读回 | 再次取源 |
|---|---:|---:|---:|---:|---|---|
| 2026-11-19 | 5,580 | 5,585 | 0 | 5 | 原样通过 | 未安排 |
| 2026-11-20 | 5,575 | 5,585 | 0 | 10 | 原样通过 | 未安排 |
| 2026-11-23 | 5,586 | 5,586 | 2 | 0 | 替换通过 | 同值 |
| 2026-11-24 | 5,586 | 5,586 | 2 | 0 | 替换通过 | 同值 |
| 2026-11-25 | 5,586 | 5,586 | 2 | 0 | 替换通过 | 同值 |
| 2026-11-26 | 5,586 | 5,586 | 2 | 0 | 替换通过 | 同值 |
| 2026-11-27 | 5,586 | 5,586 | 2 | 0 | 替换通过 | 同值 |
| 2026-11-30 | 5,586 | 5,586 | 2 | 0 | 替换通过 | 同值 |
| 2026-12-01 | 5,586 | 5,586 | 2 | 0 | 替换通过 | 同值 |
| 2026-12-02 | 5,587 | 5,587 | 2 | 0 | 替换通过 | 同值 |
| 2026-12-03 | 5,588 | 5,588 | 5,402 | 0 | 替换通过 | 同值 |
| 2026-12-04 | 5,588 | 5,588 | 2 | 0 | 替换通过 | 同值 |
| 2026-12-07 | 5,588 | 5,588 | 2 | 0 | 替换通过 | 同值 |
| 2026-12-08 | 5,589 | 5,589 | 2 | 0 | 替换通过 | 同值 |
| 2026-12-09 | 5,589 | 5,589 | 2 | 0 | 替换通过 | 同值 |
| 2026-12-10 | 5,589 | 5,589 | 0 | 0 | 原样通过 | 未安排 |
| 2026-12-11 | 5,590 | 5,590 | 0 | 0 | 原样通过 | 未安排 |
| 合计 | 94,965 | 94,980 | 5,426 | 15 | 17 天通过 | 13 天同值 |

**文件验收。** 每层 89,539 条同值、5,426 条改值、15 条保留，共 94,980 条。改值包括 §29.1 两只股票连续 13 个交易日的差异，12 月 3 日的 5,402 条中已含这两只。天广实当日仍为 1.0。11 月 19 日、20 日按 §29.1 保留的退市和停牌记录已核对原值，未获本次源值确认。独立按日核对日期格式、主键、数值、生命周期覆盖、两层一致性，并对预期结果和正式文件做双向差集，均无差异。34 份逐层回执均为 `verified`，26 份替换文件与候选摘要一致，8 份未改文件的身份及摘要保持原样。

**取数与耗时。** 首次 17 页，发布后独立请求 13 页，共 30 页。改动日复查 72,631 条，未发现新增、少返回或再次改值。其余 4 天未安排二次请求。26 份候选共 833,084 字节。按 `plan.json` 与 `sealed.json` 的落盘时间差，准备阶段约 4.14 秒。13 天复查从各日开始请求到读完该日响应的耗时合计约 2.14 秒，不含文件比对。两项均为本次样本，不能据此推算日更时段的接口余量。

**隔离验证和实际行情。** §29.4 引用的历史维护测试 13 项通过，另在隔离目录验证同值不改、少返回保留、两层同错、Raw 完成后中断接续 Silver，以及存在阻塞日时其他日期仍能提交。固定 12 月 11 日为基准，先用隔离输入复算，再用本地股票详情的价格读取和指标计算代码读取正式 Silver 文件。未调用 Web API。

- 宁德时代 12 月 3 日的股票复权因子从 1.8928 改为 1.9568。隔离旧值算出的日线与最后一分钟前复权收盘价均约 204.73 元，五日均价约 214.44354 元。正式读回两处收盘价均为 211.65 元，五日均价为 215.828 元。241 个分钟时间点、成交量和按基准换算的收盘价全部相符，15:00 成交量仍为 459,292 股。
- 浦发银行 12 月 3 日前复权收盘价仍为 10.35 元。交通银行 12 月 10 日、11 日的股票复权因子分别为 2.7920、2.8474，保留正常变动。

**证据及交接。** 本批执行目录为 `/Volumes/datasource/data_lake_staging/adj_factor/history_refresh/a1f1cea2-eb9c-4c22-8cf8-11fd263bb327/`。`acceptance.json` 记录每个日期的差异文件位置、两层发布回执、源响应时间与摘要、文件版本和验收结果，SHA-256 为 `9d993fc02372bfbd90ebbf8ece576b0d48da66331c89bae78205219dc317ba46`。原计划、封存清单和发布汇总分别见 `plan.json`、`sealed.json`、`published.json`。

本次离线核验覆盖 Raw 三项、Silver 四项检查对应规则。只读核对 DG，17 天原物化及其关联检查记录保留，新增物化和检查事件均为零。未改原日报、日更调度或历史指标文件。**本批未结事项为零。** §30 首次启用仍须核对实际间隔内应查未查的日期，不能把本批验收当作日后到期的复查。

<a id="adj-revision-monitor-20261213"></a>

## 30. 第二步实施设计，持续复查、自动改值和跨日跟踪

**2026-12-13 已确认维护原则。** 以[资产设计 §19](dagster-adj-factor-asset-design.md#adj-revision-monitor-plan-20261213)为业务依据。下文保留分步实施设计，已完成范围见[§30.6](#adj-revision-development-20261213)。当前[日更](../../orchestrator/src/orchestrator/defs/sensors/stock_adj_factor_sensor.py)核对最近 10 个交易日的物理就绪情况，[原检查](../../orchestrator/src/orchestrator/defs/checks/adj_factor_checks.py)和[日报](../../orchestrator/src/orchestrator/defs/daily_data_audit/dependent_evidence.py)能核对 Raw 与 Silver 的发布和对应关系。两层同为旧值时需要再次取源才能发现修订。

### 30.1 日期、入口与边界

- T 为被核对的原交易日，D 为本次计划复查日，另存实际取数时间。按正式上交所日历在 D 向前选第 1、第 14 个开市日。D 为 2026-12-11 时查 12 月 10 日和 11 月 23 日。T+1 与 T+14 都只比较同一日期的不同版本。休市不提交日常复查，日历不可确认、缺分区、文件缺失或应查未运行均单列，不能作同值结论。
- **较早历史核对。** 已确认要定期核对，以下是建议排期，未设为已批准的调度参数。按自然月形成清单，每月首个开市日只选批准起点以来、全月日期都已过 T+14 且未安排过第三次复查的完整月份。每个交易日按日期先后分摊，先处理 T+1、T+14，重复目标日只取一套响应并记录各自原因。月初冻结本轮范围，跨月未完成的日期优先接续，不因月切换丢失。该轮完成后仍可能有修订，接到明确更正线索时按指定日期复核。更早存量、排期起点和进一步重复核对按实测与批准范围安排，不默认从最早日期开始滚动扫全历史。
- **排期核算。** 若已批准日期数为 N、可安排的开市日为 B，按剩余日期数除以剩余可用日数向上取整分摊，且不超已核实的当日接口余量。若 B 为零或额度不足，保留未安排的日期及原因。首轮启用前核对 §29 结束日至启用日的交界、可能遗漏的复查和指定历史范围。基于实际请求、首次发现、较晚才发现和再次变化的分布确定配置，保留生效日。间隔变化时列明漏查与重复项。全局读取仍须单独审批。
- **调度。** 拟用 `raw_adj_factor_revision_audit_schedule` 提交 `raw_adj_factor_revision_audit_job`，默认关闭，按北京时间执行。09:30 为现有日更最早时点，不能据此断定可同时取数。先测日更时段余量再确定复查时刻，不让日更等待复查。调度只判日历与提交，不取源或扫描行情。正常提交按[统一构造器](../../orchestrator/src/orchestrator/defs/run_contracts/run_keys.py)以作业和 D 判重。D、间隔、明确补查的日期及续跑引用由配置传入，不从键反解。停机按指定区间列出漏掉的计划日，按原 D 补查，不把重启当天当作原 D。
- **职责。** 参照[历史维护入口](../../orchestrator/src/orchestrator/defs/jobs/raw_stock_period_history_repair.py)，作业只编排。拟由 `defs/ops/adj_factor_revision.py` 调用股票复权因子维护逻辑。单日分页、日期转换、差异查询及候选发布从[已有历史维护实现](../../orchestrator/src/orchestrator/defs/bootstrap/adj_factor_history_refresh.py)复用，公共逻辑放 `defs/adj_factor_revision.py`。保持原人工入口行为和原准备、发布阶段边界。提取前核实未结执行，原计划绑定脚本摘要，新增共享实现也须纳入新计划版本核验。不能让旧执行直接跨版本续跑。
- 只维护已有历史日期的既有键。缺失分区、首次生成和当日日更走原链路。正式 DG 新作业保留自身运行、输出摘要与读回凭证，不在日报或通知中写湖，不为原资产补登记物化或 Check，不重写原日报。沿用[现有资产字段定义](dagster-asset-schema-contract-design.md)，不改三层路径、表结构、动态分区或原有七项检查。调度与检查职责分别参照 [Dagster 调度](https://dagster.io/docs/guides/automate/schedules)与[资产检查](https://dagster.io/docs/guides/test/asset-checks)。

### 30.2 每个目标日只按已确认的范围自动改值

1. **先核对。** 取该日已登记分区、两层文件身份、当前生命周期与交易日历版本。沿用 `TushareResource`、`iter_tushare_pages` 和 `_read_day_source` 的单日三列及完整分页检查。用 `_build_differences` 的三方键并集，Raw 对原始响应，Silver 对按现行生命周期保留规则筛选的同日响应。保存来源、页数、取数时刻和摘要。不能用相邻日期因子变化代替同日比较。
2. **按键分流。** 合法源值、股票身份明确、两层均已有对应键且符合保留规则时，只修正与同日源值不同的层。自动处理不按数量或比例截断。两层和源端均相同则不重写。源端少返回按原值保留，记录[停牌事实](dagster-stock-suspend-confirmed-facts-low-level-design-v1.md)和生命周期，原因不明时注明未核实。新增、单层缺键及身份冲突转人工。自动路径禁止 `restore`、删键、跨日补值或把另一层的值当作源值。原人工历史补键能力不随之取消。
3. **生成和封存。** 使用这一轮完整校验过的同日响应准备候选，不重复下载同一轮输入。交互审核后重新发起的修正须重新取数。只替换已核定键的值，核对旧新键集合相等、非目标值不变、目标值等于源值和原检查全部通过。同日有人工事项时，能保留这些键且整份文件仍通过原检查才发布合法改值。否则整日暂缓，说明被什么问题阻塞。非法日期、重复、无效数值、空日或分页不完整均停止该日发布。有权生成候选不等于可以调用会连带补键的通用发布分支。
4. **发布。** 逐日使用独立执行标识，按 §29 同一正式根与暂存区逐份先 Raw 后 Silver，未变化层核实后跳过。复用历史写锁与现有 [Silver 按日发布锁](../../orchestrator/src/orchestrator/defs/io/adj_factor_silver_publication.py)的互斥范围，持续自动维护只在写入同一日时协调，避免与[自动重建](../../orchestrator/src/orchestrator/defs/asset_guards/adj_factor_lake_readiness.py)同时写入。不在网络取数或等待人工期间持锁，不给行情读取增加等待条件。此处针对第二步，不改第一步休市处理。版本变化或同日已有写入则重新核实，不能将旧候选强行覆盖。每层核实替换与读回，按 §29.3 从最后一个已确认步骤接续。
5. **分别复验。** 输出 §29.4 的两个结论。实际改动日读回后再请求一套完整源，只核对、不发布。源端再改保留本轮成功记录，将新差异交给下一轮单独处理，不在同一轮递归写入。若第二次请求失败，只续查最新源值。若正式文件读回失败，先核对提交状态，不因源端又变化把旧操作当作已完成。无需写入且已证实同值的键可以结案，少返回和人工事项仍按 §30.3 逐项判断。复验时发现的其他键另列，不能扩大已封存的发布范围。
6. **独立恢复。** 分页中断则该日从第一页重取。已完成日按原操作、输入摘要、文件和回执复核，不因另一日失败重复发布。恢复不能把部分完成视为整批完成。只补复验时传原运行、原目标日和差异摘要，不能重新推算 T+1、T+14。未完成发布遇到股票生命周期换版，按 §30.7.4 先核实旧提交，确认仍有未完成写入后再用新计划恢复。作业停用只停止新增调度，保留未结事项，原日更继续。

### 30.3 跨日待办怎样保留、去重和关闭

本节规定业务结果。[§30.7](#adj-revision-tracking-20261213)细化本步的读取范围、恢复顺序、处理凭证和验收。§30.4 的展示和通知另行实施。

**一个例子。** 假设 12 月 4 日复查 12 月 3 日宁德时代的复权因子，正式文件已由 1.8928 修正为 1.9568，随后取源失败。文件结果记成功，待办只剩「复验未完成」。12 月 7 日继续核对 12 月 3 日，不改写该日文件。若源值仍为 1.9568 就结案。若又变了，保存新的差异，再安排修正。12 月 7 日自己的行情是否齐备与该事项无关。此例使用 §29 样本说明流程，未实际执行。

| 对象 | 保存及合并方式 |
|---|---|
| 一条股票差异 | 按目标交易日、股票代码、事项原因关联。Raw、Silver 的旧值和处理进度分列，同一项不加倍计数。保存首次发现日、本次复查日、最近观察时间、源值、前后版本、执行标识和下一步。来源或运行编号变更只补充证据，不能单凭编号不同重复开单。 |
| 整日问题 | 未运行、分页失败、文件不可用等无可靠股票范围时，按应查目标日和失败步骤记一项。连目标日都未确定时保留计划复查日及原因。数量未知不填零或虚造全市场名单。 |
| 仍未解决 | 相同问题更新最近一次证据，保留首次发现时间和原处理进度。由修正失败转为仅待复验时保留关联，不再重放已经成功的步骤。需人工决定的键不因下一次复查自动取得新增或删除权限。 |
| 已解决或再发生 | 以明确的读回、同日复验或已核定的人工处理结果关闭。源端少返回时可以记录原值保留的处理决定，不能记为源值一致。复查失败、该日未再抽中、文件换版或新一日日更成功均不能结案。核定依据不变且持续少返回，按 §30.7.4 沿用原决定。源端恢复后再次缺失，另记批次，保留原记录。 |

**从上次确认的摘要接续。** 复用 DG 作业输出保存最近一次完整汇总的未结索引及仍有效的保留决定引用。每个未结目标日记录原因、数量、首次发现日和对应的明细引用及摘要，不把数千只股票明细塞进元数据或调度游标。每次刷新读取上一份已确认摘要，按本轮有变化的日期合并。未涉及的日期原样带入，明确结案的项从未结列表移出并留在本轮处理结果。正常执行、补查和复验均向同一个汇总步骤交付逐日回执，按前一索引版本串行合并，过期重放不能覆盖更新结果。

- 核对明细与逐日回执放在 `/Volumes/datasource/data_lake_staging/adj_factor/revision_audit/<run_id>/<目标日>/`，引用实际发布时的 §29 回执。未结事项和仍有效的保留决定所引用的证据均须保留，移出未结清单不能触发对仍有效证据的清理。行情只读正式文件。未发生事项或决定变化的日期只写核对摘要并沿用原明细引用。
- 逐日完成就保存结果。汇总未完成时，按已知运行和日期补取尚未合并的回执，原未结列表继续有效。日报读取最新尝试的状态和已确认结果，不能只筛选成功运行。首次启用时以 §29 已交付的未结清单和已核实的启用间隔缺口为起点。此后缺失回执、输入版本不符或无法读到上次索引，明确标为待核实并从对应运行恢复，不从空列表重建成功结论。新一轮按目标日先核实未完成的写入，再处理待复验和新到期事项。单日未解决不阻塞其他日期的核对。失败重试按原业务范围，不把全历史重扫作为启动条件。
- 复查、补查或复验更新当次处理日的日报，保留原交易日和首次发现时间。既往日报保留生成时的事实。若更新晚于该日报首次生成，按处理日和运行标识刷新此栏，不触发整批历史日报重跑。无本次运行时原未结事项继续可见，同时标明本次未完成。飞书投递记录只管消息，不能据其变更业务状态。

### 30.4 日报、Wealth 与飞书

1. 由[日报汇总](../../orchestrator/src/orchestrator/defs/daily_data_audit/jobs.py)附加独立的 `adj_factor_revision`，不改变原资产齐备统计。首次生成、迟到刷新、东方财富板块提前返回分支及补查后刷新都要保留该栏。对旧版报告，字段缺失显示未提供，不能当作零问题。原物化和 Check 仍按原规则判断当天交付。详见[日报 LLD](dagster-daily-data-audit-low-level-design-v1.md#adj-revision-wealth-lld)。
2. 本机 [DataAuditReader](../../../src/biz/services/wealth/data_center/data_audit.py)、[数据审计路由](../../../src/biz/api/wealth/data_center/data_audit.py)、[前端类型](../../../wealth/src/features/data-center/api/dataAuditApi.ts)和[页面](../../../wealth/src/pages/data-center/DataAuditPage.tsx)同步透传并展示同版结果。在股票复权因子条目区分「本次核对」「仍待处理」，同时显示文件结果和最新源值结果。页面不直接查询 Lake，不提供绕过审批的写入入口。
3. [飞书提醒 LLD](dagster-daily-data-audit-feishu-notification-low-level-design-v1.md#adj-revision-feishu-lld)定义异常挑选、合并和恢复。提醒使用同一日报与已有投递记录，按原目标日跟踪，不按每天的报告版本重复发送。接入范围仅为异常及已送达问题的恢复。现有单日试运行不等于定时发送已启用。

### 30.5 工作量、验证和启用

| 环节 | 预算和依据 |
|---|---|
| 调度与日报 | 调度只判日历和计划日，不请求源、不扫描行情或历史事件。日报取当次结果、上次未结索引和待合并运行回执。设上次未结目标日有 U 个，本次涉及 V 个目标日，合并处理至多 U + V 个日期条目，只对有变化的日期读对应明细。不能逐股查询事件。 |
| 单日取数 | 设本轮去重后需取源的目标日为 N 个，包括两次常规复查各自对应的日期、较早历史、补查和独立复验。新改值且需再次取源的日期为 M 个。按 §29.3 的页数公式分别累加，单页样本为 N + M 次。无其他任务且无变化时为 2 次，若两个日期都改值则 2 + 2 = 4 次。按 §26.7 单页样本，仅取数分别约 0.296 至 0.332 秒、0.592 至 0.664 秒。分页、重试和配额等待另计。 |
| 更早历史 | 正式日历中 2026 年 11 月有 21 个开市日。若该完整月份另获批准且均为单页，额外首次取数为 21 次，涉及 42 份不同的复权因子文件，改值后按实际日期另加复验。仅作容量算例，不扩大 §29 范围或承诺每月固定数量。 |
| 文件、恢复与终验 | 常规比较读 2N 份目标文件加日历、生命周期及必要的同日停牌文件。按日串行，DuckDB 按键集合处理。一个日期至多两份候选，核对本次实际更改层及未变层，M 个变化日最终逐层验证并复取源。失败页按日重取，已发布层不重复替换，未完成的源值复验每个日期另计一套分页。扫描次数、峰值内存、检查点恢复、独立读回、临时空间与端到端耗时分别实测。 |

**验收顺序。** 先核对 §29 的正式交付与未结事项，再按批准范围做隔离开发、验证、指定日期有界核验和上线审批。开发前核对当前取数配额、部署环境、原调用方、历史未完成执行和本轮影响的接口消费者。启用前在隔离环境测普通日、大量改值日、失败续跑和全部终验的开销。未经批准不启用调度、执行正式写入或发送飞书。

| 验证对象 | 正向与反向要求 |
|---|---|
| 复查日期 | 周末、长假和月切换按交易日选择，验证 12 月 11 日的两个日期。月内分摊、跨月积压、重复日期和停机补查不重不漏。未批准的更早范围不读取。 |
| 差异与文件 | 用 §29 宁德时代、连续两股、正常除权和未变样本。合法改值自动处理，集中合法变化也须能通过。停牌仍有因子、少返回、新增、缺层、冲突、重复、非法值和满页后空末页分别覆盖。证明禁止项没有进入正式候选。 |
| 两次验收 | 模拟 Raw 已换、Silver 未换、替换后回执缺失、复查时版本变化、写入成功后源端再改及新请求失败。验证逐层恢复、单独补查、原成功记录保留，不能重复写入或循环追源。 |
| 跨日 | 失败后次日报告仍有待办，多个明确执行结果合并时不互相覆盖。验证部分完成、最新运行失败、重复回执、恢复后再发生、晚到刷新、旧日报缺字段和两层同键去重。 |
| 接入 | 原资产的检查、当日统计和历史事件不变。验证 Wealth 列表与详情同版、只读权限、异常合并、正常改值静默、失败仅提醒一次和确认恢复。禁止在测试中向真实群发消息。 |

复用[历史维护测试](../../orchestrator/tests/test_adj_factor_history_refresh.py)、[日报证据测试](../../orchestrator/tests/test_daily_data_audit_evidence.py)，补充自动维护、跨日清单、Wealth 接口与页面和飞书隔离回归。各层测试与正式执行结果分列。两个复查时点、定期核对及个别专项都不能证明其余全部历史已无修订。

<a id="adj-revision-development-20261213"></a>

### 30.6 常规复查、改值和复验的开发范围（2026-12-13）

目标是按 §30.1–30.2 对每个原交易日独立完成核对、修正和复验，交付 §30.3 需要的逐日证据。[方案 §19.4](dagster-adj-factor-asset-design.md#adj-revision-development-plan-20261213)规定的后续汇总和接入不在本轮。§29.5 无未结事项。已核对已有两批历史重刷的封存和发布汇总，另两次专项有独立发布记录，未发现需要跨版本续跑的未完成重刷。正式环境现有 Raw、Silver 日更和日报处于运行状态，本轮不重载、不发起正式请求或写入。

| 约束和依据 | 实现位置与验证 |
|---|---|
| 只取计划日 D 之前的第 1、第 14 个上交所开市日。现有日更的 10 日窗口用于查缺，不能用来选这两个日期。 | `defs/adj_factor_revision.py` 核对日历完整性，`defs/ops/adj_factor_revision.py` 从明确配置读取 D，`defs/jobs/adj_factor_revision.py` 仅定义 `raw_adj_factor_revision_audit_job`。验证跨周、月切换、长假、休市和未知日历。 |
| 日更不等复查，调度不取源。现有 `TushareResource.call` 和 §29 回执只证明本批取数成功，不能给出日更时段共享额度。 | `defs/schedules/adj_factor_revision.py` 按传入的已核定时刻构造 `raw_adj_factor_revision_audit_schedule`，北京时间、默认关闭，使用现有作业名和日期构造运行键。只在隔离测试提供时刻，正式定时注册留到启用阶段。 |
| 原人工入口可补齐部分 Silver 键，自动作业只改两层都有、身份符合要求的原键。 | 从 `defs/bootstrap/adj_factor_history_refresh.py` 复用同日响应校验、差异、候选及读回。自动路径在生成候选前逐键区分改值、少返回保留和人工事项。保留同日停牌及退市事实，未确认时如实记录。人工入口继续独立验收补键。 |
| 发布沿用原检查点，不能持写锁取源，也不能覆盖换版的文件。 | 取源前记录原文件和上游身份。在准备与发布时复核，按日绑定原运行和执行标识。计划记录历史维护和共享实现摘要，旧版不跨版本续跑。从 `defs/io/adj_factor_silver_publication.py` 提取原按日锁，自动发布在历史维护锁内按同一日期与日更互斥。验证锁冲突、换版、替换后中断、仅一层完成及重复执行。 |
| 文件完成与最新源值结果分开，单日可独立恢复。 | 正常运行冻结 D 和对应目标日。按 §30.3 暂存路径保存原运行、目标日、差异摘要和逐日结果。续跑指定原运行、原 D、原目标日，仅补复验还须匹配原差异摘要。复查同值不写入，出现新差异单列，复验失败保留已提交事实。作业输出分日摘要，不发原资产事件。 |

工作量沿用 §29.3、§30.5。常规一次两个目标日，单页时首次 2 页，最多再核对 2 页。逐日处理，避免累积整批明细。同值日仅保留摘要与回执。恢复只处理原目标日，准备未完成重取该日，已封存复核候选，已发布只补所缺的复验。测试覆盖 §30.5 前三类与单日失败隔离，使用临时 Lake、临时 Dagster 实例和替代源验证，不代表正式接口配额、运行耗时或上线验收。

**实现与续跑。** [作业](../../orchestrator/src/orchestrator/defs/jobs/adj_factor_revision.py)调用[逐日处理](../../orchestrator/src/orchestrator/defs/ops/adj_factor_revision.py)。`planned_date` 指计划复查日，`intervals` 固定为 1、14。需要单独补查时，`target_date` 只能选本计划日应查的日期。原运行的 `scope.json` 保存日期与间隔，顺序按间隔恢复。原运行和目标日决定唯一的历史维护执行标识。新计划版本为 2，绑定历史维护及[复查逻辑](../../orchestrator/src/orchestrator/defs/adj_factor_revision.py)的实现摘要。旧版回执保留供追溯。

- 对 §30.3 目录下每个目标日的 `result.json`，先读 `file_status` 判断已发布、无需改写、阻塞或未完成，再读 `latest` 判断最新源与正式文件是否一致。`same_as_prepared` 比较两次完整响应的代码和数值，忽略返回顺序。源端一直少返回的记录仍标记为保留。发生新差异时只写 `latest_differences.parquet`，不在原运行再次改值。
- 续跑指定 `resume_run_id`、原 `planned_date` 和 `target_date`。只补复验时还要传回原 `difference_sha256`，复核正式文件版本后仅取该日新响应。文件换版时停止使用旧证据。阻塞或失败通过作业失败元数据交付，另一个日期已完成的结果保留。没有跨日汇总或自动关闭历史事项。

**隔离验收。** 使用项目环境 Dagster 1.13.26 加载完整定义，作业唯一，未注册正式定时触发。[调度构造函数](../../orchestrator/src/orchestrator/defs/schedules/adj_factor_revision.py)用隔离时刻验证休市跳过、北京时间与运行键。[新增测试](../../orchestrator/tests/test_adj_factor_revision.py)覆盖 32 项，连同 `tests/test_adj_factor_*.py` 原回归共 157 项通过。实际作业在临时实例执行，用替代源验证三列、日期和分页参数，未产生资产物化或检查事件。人工历史补键仍可用，自动路径遇到同类缺键只列待审。

同一测试进程逐项计时，计时从进入 `run_revision` 到返回或模拟中断，包括本地比较、检查点、应做的发布读回和替代源复验，不含夹具准备、Dagster 启动及网络。两日小样本一日改一条、另一日同值，耗时 156.52 毫秒，原运行重放 2.65 毫秒。按 §29.5 单日 5,588 条合成 5,402 条变化，耗时 152.94 毫秒，执行后暂存文件合计 408,972 字节。Raw 读回后中断样本耗时 65.19 毫秒，接续 Silver 和复验另用 29.74 毫秒。两日样本首次复验失败耗时 133.09 毫秒，单日补复验另用 17.93 毫秒。整组进程最高常驻内存为 285,409,280 字节，含解释器、测试框架和夹具。以上均为单次隔离观察，未测正式外置盘开销和日更时段共享额度。

<a id="adj-revision-tracking-20261213"></a>

### 30.7 跨日未解决问题跟踪和恢复（2026-12-13，步骤 1 至 5 已通过隔离验收）

**本步交付。** 按[资产设计 §19.5](dagster-adj-factor-asset-design.md#adj-revision-tracking-plan-20261213)，让同一个复查作业在下一次执行时找到上次未完成的日期，逐项恢复，交付「本次处理结果」和「仍待处理」两份可追溯的结果。§30.3 的宁德时代例子中，12 月 7 日只补 12 月 3 日的复验。12 月 4 日留下的失败记录仍能读到。

#### 30.7.1 现有能力和改动位置

2026-12-13 只读核对正式 DG，`raw_adj_factor_revision_audit_job` 已加载，运行记录为 0，未注册定时复查，股票复权因子 Raw、Silver 日更传感器均在运行。§29.5 的验收文件摘要与记录一致。这次核实不代表跨日恢复已在正式环境运行。

| 开发前的代码依据 | §30.7 的整体设计，步骤 1 至 4 的实现范围见 §30.7.7 至 §30.7.10，步骤 5 的整体验收见 §30.7.11 |
|---|---|
| [现有作业](../../orchestrator/src/orchestrator/defs/jobs/adj_factor_revision.py)只有一个操作。[操作入口](../../orchestrator/src/orchestrator/defs/ops/adj_factor_revision.py)逐日记录日志，最后交付 `planned_date`、`targets`。部分失败时通过 `dg.Failure` 交付。 | 保留作业、操作名和成功／失败语义。在操作入口读取前次结果、安排恢复、逐日保存回执、合并后交付摘要。在调用原发布逻辑前区分按原计划续跑、生命周期换版后重新准备、仅补复验。单日恢复异常也要归到对应日期，不能丢掉另一日的结果。 |
| [日期选择与差异分类](../../orchestrator/src/orchestrator/defs/adj_factor_revision.py)只选原计划日到期的日期，`classify_revision` 把多种原因合为 `review`。[历史维护](../../orchestrator/src/orchestrator/defs/bootstrap/adj_factor_history_refresh.py)的差异文件省略了两层的存在标志。 | 复用原日期选择和逐层发布。在自动路径归并为 `review` 前记录缺哪层、身份或生命周期冲突等具体原因，供首次比较和复验使用。限定在复查证据中，不改正式文件、人工补键规则或七项检查。修改共享文件前复核 `_implementation` 绑定的未完成执行，旧封存不得绕过版本检查。 |
| [逐日处理](../../orchestrator/src/orchestrator/defs/ops/adj_factor_revision.py)按原运行编号定位 `scope.json`、`result.json`。同一次操作续跑会更新原结果，已完成的复验可直接返回旧结果。 | 在[跨日跟踪模块](../../orchestrator/src/orchestrator/defs/adj_factor_revision_tracking.py)集中处理清单读回、去重、结案和版本合并。它不取源、不发布。保留原检查点供续跑，按**本次**运行另存处理证据，不能把再次返回的旧结果当成新观察。 |
| [日报读取](../../orchestrator/src/orchestrator/defs/daily_data_audit/evidence.py)的 `read_summary` 按业务日取最近成功输出，不能覆盖失败和中断。 | 本步只提供复查作业自身的结果。沿用[按运行读失败信息](../../orchestrator/src/orchestrator/defs/sensors/moneyflow_update_selection.py)和[定位上次终态运行](../../orchestrator/src/orchestrator/defs/asset_guards/stock_period_retirement.py)的查询方式，不套用其重试次数或业务条件。后续按 §30.4 接入。 |

#### 30.7.2 执行范围与输入

区分计划复查日 D、原交易日 T、本次实际处理日和实际观察时刻。处理日取本次运行开始时的北京时间日期，跨午夜保持不变。每次取源单独记带时区的时间。首次发现时间取最早有效证据，漏查另记应查日。补查不把 D 改成本次处理日。

以下输入按步骤加入 `RevisionConfig`，由 DG 保存运行配置，操作入口读取，当次生效。运营从运行配置和输出摘要核对范围。步骤 2 已实现 `first_planned_date`。步骤 4 已实现 `manual_decision`，填写方式见 §30.7.10。未改环境变量或[调度构造函数](../../orchestrator/src/orchestrator/defs/schedules/adj_factor_revision.py)。

| 输入和默认值 | 执行范围与限制 |
|---|---|
| 现有 `planned_date` 必填，`intervals` 固定为 1、14 | 常规执行按原上交所日历取到期日期。已完成交接后才自动带入历史未结项。休市无常规复查，日历无法确认时保留 D 和错误。 |
| 现有 `target_date`、`resume_run_id`、`difference_sha256` 均默认不传 | 指定 T 只处理该日，续跑须有原运行、原 D 和 T，补复验还须核对原差异摘要。读取未结清单用于合并，不能顺带对其他日期取源、写入或推进常规复查进度。 |
| 新增 `first_planned_date`，日常默认不传 | 首次常规交接明确传入 `2026-12-14`，代表首个应查的计划日 D。交接前已有单日运行记录仍可交接。已完成的交接不可重置。起点不设为所有运行的默认参数。 |
| 新增 `manual_decision`，默认不传 | 仅登记一项已核定的人工处理结果，包含事项编号、对应证据摘要、决定、理由、核定人、核定时间和审批或验收记录引用。绑定原 D、T 及适用的股票代码，不能与续跑或首次交接混用。只核实该项并合并结果，不调用取源和发布。 |

**首次交接。** 在 `revision_summary` 中分别记录是否已完成交接、首个计划日和已登记到的计划日。存在单日处理记录不代表已完成交接，已完成交接也不代表所有待办已解决。

1. 以 §29.5 验收摘要为交接依据。原批未结事项为零。已只读核对 11 月 19 日、20 日两份差异文件的 SHA-256 与 `acceptance.json` 相符，分别有 5、10 条两层均为 `retain` 且原值相同的记录。用 §29.1 已核定事实与原明细关联这 15 项保留决定，后续更近的有效观察优先。不得据此给其他少返回的记录自动结案。
2. 首次从 2026-12-14 至本次 D 逐个开市日生成 (D, T, 间隔)。若 D 早于起点，不初始化。按 §30.1 的正式上交所日历只读核实，12 月 14 日应查 12 月 11 日、11 月 24 日，15 日应查 12 月 14 日、11 月 25 日，16 日应查 12 月 15 日、11 月 26 日。每组前者为 T+1，后者为 T+14。上述日期是计划范围，本次只核对日历，未发起复查。
3. 先恢复尚未合并的执行，再按每组实际证据扣除交接前已覆盖的指定补查。原有未结项保留进度，缺少的登记待补。已核实完成或已有明确待办才算已登记。只有交接依据、起点和应查范围都已核实并在同一版确认后，才记交接完成。中断后继续原交接，重复相同输入不重置，不以新日期覆盖起点。读不出已有摘要时先恢复原证据，不能当作首次运行。
4. 此后只枚举上次已登记的 D 之后至本次 D 的开市日。日历有缺口不得跨过缺口推进进度。停机补查限核定区间，范围未核准或额度未测定时列出待补日期，不默认集中取源。启用时刻和配额仍按 §30.5 另行核定。

交接前的单日执行和超前完成的指定补查只按请求范围执行。对尚未登记的 D，在摘要暂留已覆盖的 (D, T, 间隔) 和回执引用，常规进度覆盖该 D 后移出。手工补查和迟到的旧计划不回退进度，也不影响别的计划日对同一个 T 的复查要求。

#### 30.7.3 怎样找到上次结果，怎样保存本次进度

**谁负责合并。** 只由复查作业的操作入口合并。正式实例当前为队列执行，`max_concurrent_runs=1`，作业内逐日串行。现有人工历史维护入口不写这份清单。沿用发布时的原锁，不在取源期间持有发布锁，不另建数据库或全局锁。正式启用前复核该运行条件。

跨日复查记录保存在 `/Volumes/datasource/data_lake_staging/adj_factor/revision_audit/` 下。原交易日的股票复权因子仍以正式 Lake 为准。作业开始时区分本次 DG 运行编号 R 与原处理编号 O，首次正常处理时两者相同，续跑时 R 会变。

| 位置 | 用途与写入时点 |
|---|---|
| `<R>/attempt.json` | 业务处理前按[现有检查点写法](../../orchestrator/src/orchestrator/defs/io/adj_factor_silver_publication.py)原子保存 R、前次已确认运行及摘要、上一笔未合并运行引用、交接状态、本次范围、D 与 T 的对应关系、原处理编号和准备执行的步骤。目标日无法确定时保留 D 和原因。换版后新计划开始前在同一运行检查点追加新旧操作关系，原关联不覆盖。 |
| `<O>/scope.json`、`<O>/<T>/result.json` | 沿用 §30.6 原范围与可更新的处理进度。发布依据仍在 `/Volumes/datasource/data_lake_staging/adj_factor/history_refresh/<operation_id>/` 的封存、分层回执和发布汇总中。不能用覆盖后的进度还原旧报告。 |
| `<R>/<T>/receipt.json` 和有变化时的 `items.parquet` | 每日处理完立即固定本次结果，记录 R、O、D、T、操作编号及换版前后关联、取源时刻、两层版本、文件结论、复验结论、失败步骤及证据摘要。先完成并校验明细，再写引用它的回执。明细按日保存仍待处理、本次结案的事项及仍有效的保留决定，旧版本不覆盖。明细无变化时回执引用前版明细。 |
| 本次作业的 `revision_summary` | 合并完成才输出。保留现有 `planned_date`、`targets`。新增摘要带格式版本、R、前版引用、是否已交接、交接起点、已登记到的 D、提前补查引用、本次处理日、分日结果、未结索引、有效保留决定的分日引用和内容摘要。版本由本次运行编号和摘要定位。索引只含分日原因、数量、首次发现、下一步、明细引用及摘要，不能内嵌逐股清单或源响应。 |

分日结果分别记录本次新增、继续、结案和沿用原决定的数量与回执引用。结案当次即从未结索引移出，仍保留本次处理记录。有效保留决定按 T 单列明细引用及摘要，不计入待办。只在涉及该 T 时读原明细，源端恢复或核定依据改变时移除对应决定的有效引用，保留原版本。没有取源的操作不填取源时间，未确定 T 的事项直接记在运行摘要中，不伪造交易日目录。文件按原始字节计算 SHA-256，汇总按固定字段顺序序列化后计算 SHA-256，不包含摘要字段自身。

1. **定位。** 按作业名查最近一次已结束的尝试，包含失败和取消。为区分操作开始前已取消的运行，在写好 `attempt.json` 后、业务处理前按[已有运行标签写法](../../orchestrator/src/orchestrator/defs/stock_period_history_repair.py)登记 `goldenshare/adj_factor_revision_started`。按作业名、该标签和结束时间取最近已进入处理的运行，排除当前运行。核对该次范围文件中的运行编号和原计划。运行标签仅用于定位。若继承标签而无本次范围，沿对应父运行核实是否实际进入了处理，不以继承标签证明已经处理。查不清时保留前版并标明待核实。未进入操作的计划由应查范围对照发现，不能当作同值。
2. **读回。** 按该运行和操作读取成功的 `STEP_OUTPUT` 或显式失败的 `STEP_FAILURE` 中的 `revision_summary`。复核版本、范围、前版引用和摘要。某天失败但已完整交代各天结果时，允许确认**含未结项**的清单，保留作业失败状态。只有已验证的汇总才能取代上一版。缺少结果时同时报告本次未完成和上次已确认情况。
3. **补合并。** 从最后一次进入处理但未输出有效汇总的运行开始，沿 `attempt.json` 记录的上一笔未合并运行逐次回溯，止于明确引用的已确认版。只有确认此前确实没有生成过汇总，才从 §29.5 和已知单日证据开始。按从早到晚的顺序，逐一对照计划中的 D、T、操作编号、已有回执及摘要。完整回执直接合并，不重复取源或写入。缺回执但有进度、封存或分层发布凭证时，按 §30.7.4 核实实际提交，补齐证据再决定剩余步骤。未开始的日期仍待办。缺引用、摘要不符或无法验证前版时保留可核实结果，停止依赖缺失证据的恢复及结案，按原运行查证。
4. **防止重复。** 按 R、T 及摘要识别逐日回执。同一份只合并一次，同一编号内容冲突先查证。提交前复核所依据的前版仍有效，在新汇总中写明已合并到哪次运行和对应回执引用。新汇总可读回并经验证后才推进，补合并中途再中断仍从原确认版按相同顺序重放。旧回执仅能补原证据，不能覆盖更新的决定或重开已结案事项。旧报告引用当时版本。未结事项和有效保留决定所依赖的证据不得清理，其余按原保留规则处理。

#### 30.7.4 逐日恢复与逐股结案

**同一件事怎样识别。** 股票按 T、股票代码、具体原因关联。首次出现时用这组信息和首次回执引用确定事项编号，再次观察时沿用编号。两层数值待修正属一项，从待发布到待复验只变进度。缺键、身份冲突、源端少返回分别记录。整日失败按 T 和失败步骤关联，T 未知先按 D 和失败步骤登记，目标明确后关联原记录。沿用有效保留决定不重复开单。恢复后又发生的缺失使用新的首次回执。明细保留首次发现与最近观察时间、原值、源值、分层进度、处理依据和下一步。各类数量按 T 和股票代码去重，不能把改值数和待复验数相加。整日影响范围未知时数量留空。

**执行顺序。** 补齐上次回执后，先核实未完成的发布，再补验已发布日期，最后处理其余已核定的补查和当次到期日期。按 T 合并执行理由，每日单独交付。待人工决定的股票不因进入下轮获得自动增删权限。

| 已有证据 | 恢复动作及结案依据 |
|---|---|
| 漏查、分页失败、没有完整源响应 | 按原 D 选择 T，从第一页重新取该日。完整比较后关闭对应的取数问题，逐股差异继续保留。某一步通过但下一步失败，保留已通过的事实。 |
| 已封存，发布未完成或替换后中断 | 先用分层回执和正式文件还原进度。原条件未变时按 `_publish_state`、`_publish_layer` 接续。股票生命周期换版走下文重新核实流程。其他版本冲突仍按 §30.2 停止旧操作并查明原因，不放宽原发布检查。 |
| `file_status=blocked` | 先区分检查未通过、输入不合格和人工事项。原封存的阻塞结果不会因反复读取而变化。确认阻塞原因已处理后，按原 T 重新核对，保留旧操作。没有处理依据时不重复发布。 |
| `verified` 且 `latest.status=unverified` | 若两层均已发布、读回且版本未变，即使股票生命周期文件已更新，也只按原 O、D、T 和差异摘要补复验。使用复验当次生命周期，日历更新不重选 T。复验取源失败仍只欠复验。 |
| `unchanged` 且 `latest.status=not_requested` | 该日无须改写，以首次完整比较为准。仍可能有少返回或待人工处理的键。不能只看文件未变就整日结案。 |
| 复验返回 `same`、`different`、`missing` | `same` 用完整比较和版本读回证明，另两种结果再读 `latest_differences.parquet`。确认旧事项在本次覆盖范围内，才按键结案。源值再变的键保留上次发布成功记录，另列新差异。不能由 `same_as_prepared`、总数或某键未出现在不完整结果中推定同值。 |
| 需要人工处理或源端少返回 | 缺键、身份冲突仍转人工。少返回保留原值，按下文判断原决定是否有效。运营核实人工决定及出处。涉及另行修正时，须核实对应的读回和复验。登记本身不得改值、补键、删键或把保留记为同值。 |

**股票生命周期文件换版，怎样接续未完成的发布。** 2026-12-07 至 2026-12-11 的五个交易日，正式 DG 每天都有股票生命周期物化。[股票基础信息作业](../../orchestrator/src/orchestrator/defs/jobs/stock_basic_update.py)调用[股票生命周期生成逻辑](../../orchestrator/src/orchestrator/defs/assets/stock_lifecycle.py)，以整文件替换的方式发布。即使相关股票没有变化，[历史维护入口](../../orchestrator/src/orchestrator/defs/bootstrap/adj_factor_history_refresh.py)的 `_load_sealed` 也会拒绝沿用旧文件身份。保留这一检查。以下逻辑由复查作业实施，范围限原 T。

1. **先查明上次实际写了什么。** 用 `read_sealed_plan` 核对原操作、封存摘要与实现版本，逐层比对旧文件身份、候选摘要、发布回执和当前正式文件。替换后尚未写完回执时，按已移动候选的校验方式核实正式内容并读回。若当日日更另行重建过 Silver，须结合这次发布的凭证与实际文件核实，不能仅凭旧文件身份改变认定完成。不能确认的转人工，不能用新计划掩盖旧提交。
2. **区分未完成写入与只欠复验。** 两层都已按原计划提交且读回通过，缺的是发布汇总时，先补齐已确认的证据，再按上表仅补所欠复验。尚有未完成的写入且生命周期已换版，保留原操作及已完成事实，停用旧候选。核实原 T 的登记、当前两层文件及最新生命周期，按 §30.2 重新获取 T 的完整源响应，按现有键和最新身份重新比较。不能把已写好的 Raw 数值当作 Silver 的源值。
3. **新计划只处理当前差异。** 按下文分配新的处理编号，关联原 O 和原事项。先将新旧操作关系写入本次执行范围，再准备和发布。两层原本都有、当前身份合法的记录按 §30.2 自动改值。已正确的层不重写。缺键或身份冲突逐项转人工，影响整日检查时暂停该日。若已全部同值则记录本次比较，无需再发布。实际改值后逐层读回并单独复验。再次中断从新操作接续，新的输入又换版时不得循环发布。原实现版本或其他输入不符的处理规则不变。

**原保留决定何时有效。** 每项决定保存原 T、股票代码、当时两层已有记录和数值、缺失情况、核定所用的股票身份、上市退市日期及相关停牌事实、人工核定记录和引用。比较原 T 实际涉及的事实，不能仅凭整份文件版本判定变化。按实际取源顺序核对首次比较和后续复验。如果首次比较时源端已恢复、复验时又缺失，也须停止沿用原决定。当前 `classify_revision` 记录停牌线索，不能仅凭缺少停牌文件推断正常交易，或据此自动作出新的保留决定。

| 本次完整核对发现 | 处理 |
|---|---|
| 同一 T、同一股票持续少返回，缺失情况、两层原值和核定依据均未变化 | 直接引用原决定，记「沿用核定保留」。不新增待办、不重复结案、不记为源值一致。 |
| 源端重新返回 | 对该键停止沿用原决定，保存恢复证据。同值则记录一致，异值按 §30.2 处理。此后再次缺失另记新事项，即使原值与以前相同也不能沿用已失效的决定。 |
| 原值、身份、缺失情况或相关事实已变 | 停止沿用原决定，按现状重新核对，不能自动增删。无法确认的转人工。 |
| 取源失败、部分响应或核定依据暂不可读 | 不能宣布恢复或沿用成功。保留原决定和待核实原因，补齐证据再判断，不因一次失败制造第二条相同问题。 |

**人工只处理指定事项。** 从最近确认的该日明细找到事项编号，核对原 D、T、适用的股票代码、具体原因、当前证据摘要及处理记录。以该日全部未结项和有效保留决定为基础，只改命中的一项，再按股票和日期重新统计。其他股票、同股其他原因、整日失败及其他日期原样保留。重复提交同一决定不再次计数。旧证据、决定与目标不匹配时不结案。仅登记处理结果不触发该日复查。

**原日期与新操作。** 续跑直接复用 O 及其原范围。换版后重新准备或下一轮处理新差异时用新的处理编号，不能向已完成的原操作请求重复发布。现有 `_scope` 只允许一份范围对应一个 D。一次运行补多个 D 时按原 D 分组，给每个新增的补查组分配独立编号，先保存到本次执行范围，再按原 D 校验 T。常规组沿用 R，换版重新准备的日期独立关联新编号。指定续跑仍传原 DG 运行编号，按 D、T 找到 O，并核对未结项记录的后续操作关系。若已换版重新准备，则从最新已确认关联的操作恢复，不再激活旧候选。只补复验还须与实际发布使用的差异摘要对应。单日的多个执行理由都记在同一份回执中。

**同日有多个理由。** 同一 T 本轮取得的一套完整新响应，只有所核对的正式版本、日期和范围都相符，才能同时交代本次到期复查。旧回执重放不能抵作新复查。恢复旧发布所依据的响应不能替代换版后重新取数。只补复验时发现新差异，即使该日又到期，也只登记新差异，不在同轮再次改写。未能覆盖的理由保持未结。新改值后的独立复验仍按 §30.2 另取一套响应。

#### 30.7.5 工作量、停止和恢复

沿用 §30.5 的逐日处理和单日分页计算。在每个日期开始前、分页之间和交付逐日结果后检查取消。已完成的替换先按原检查点核实，取消后不领取新日期。下表是按读写步骤推导的规模，未实测的耗时和内存不设假定数值。

| 环节 | 计算依据与验收记录 |
|---|---|
| 查找与合并 | 启动时分别定位最近已结束的尝试、最近进入处理的已结束运行，各取一条。遇到继承标签需核实父运行时，按实际关联另计读取次数。提交时再核对所依据的前版。设上次确认后有 K 次进入处理但未合并的运行，沿引用逐次读这 K 份范围及对应日期的回执，重合部分不重复读取。记录查询次数、事件数和字节，不逐股查事件。 |
| 日期与明细 | 核对 B 个计划开市日，每个 D 有两个间隔，至多 2B 组 (D, T)，重复 T 合并。沿用 §30.5，前次 U 个未结日期条目和本轮涉及的 V 个日期条目，合并至多处理 U + V 个日期条目，T 未知按 D 计。另按每个有有效保留决定的 T 计一个明细引用，每个提前覆盖的 (D, T, 间隔) 计一个补查引用。只读涉及日期的明细，按日释放，统计最大单日行数与字节。 |
| 取源与发布 | 仅合并回执、登记人工决定时取源和发布均为零。常规日单页时 2 次首次请求，两日都改值共 4 次。另有一个不重合的 T 只补复验时另取 1 次，不替换文件。沿用保留决定不额外取源。以上均假设无重试。 |
| 首次交接和生命周期换版 | 交接核对 §29.5 验收文件及其指向的 11 月 19 日、20 日两份差异文件。换版恢复先核对该 T 的旧封存、分层回执和两层正式文件，再按 §30.5 计入重新取源的 N 个日期。实际改值后，独立复验再计入 M 个日期。对一个单页且不与其他任务重合的 T，无重试时重新核对 1 次，发生改值时总计 1 + 1 = 2 次。已确认正确的层替换 0 次。 |
| 暂存、恢复与终验 | 每次进入处理新增一份执行范围，每个完成的 T 一份回执，需存明细的 T 各一份明细，换版时新旧操作各自的准备、证据和发布开销按 §30.5 分列。中断恢复只补缺失步骤。最终从隔离 DG 实例独立读回本版输出、核对本次每份新增回执和明细摘要，核对未动日期的引用、同日未处理事项和有效保留决定与前版一致。统计正常、中断前、续跑、最终读回各自的耗时、峰值内存、暂存字节、请求页数和替换次数。 |

上限取决于实际未结日期、核定补查区间及当日共享额度。§30.6 的小样本计时不覆盖上述合并、恢复和终验。新增工作量在作业内，不在日更传感器或调度判断中查历史。正式启用前按 §30.5 另行确认额度和允许处理的范围，超出部分保留待办，不擅自设重试次数、扩大日期或扫描全部历史。

#### 30.7.6 隔离验收与交付边界

沿用[单日复查测试](../../orchestrator/tests/test_adj_factor_revision.py)和[历史维护测试](../../orchestrator/tests/test_adj_factor_history_refresh.py)。新增[跨日跟踪测试](../../orchestrator/tests/test_adj_factor_revision_tracking.py)，先验证原作业没有跨日摘要，再验证步骤 1 的实现。下表列出 §30.7 全部步骤的验收目标。按 §29.1、§29.5 记录的事实构造隔离样本，不直接拿正式文件跑测试。使用临时 Lake、独立 DG 实例和替代源，跨运行重新读取结果。实际调用作业，保留真实逐日处理、正式格式文件、分层检查点、成功与失败事件。异常输入只用于对应反例。

| 用例与依据 | 独立判定通过的条件 |
|---|---|
| §30.3 宁德时代跨周复验 | 用独立的模拟交接日期验证原例，不改变正式起点。12 月 4 日已将 12 月 3 日的 1.8928 改为 1.9568，模拟复验失败。12 月 7 日常规执行自行找到该事项，对该日只补复验，两个文件身份不变。该日同值则本次列为已解决，下一次不再带入。旧失败凭证仍可读取。 |
| 同日多股与单项结案 | 沿用现有宁德时代、浦发银行、交通银行混合样本。两层改值只计一只。为同日构造多个待办，逐项登记其中一只的保留决定，断言其他股票、同股其他原因及整日未完成事项均未改变。重放不增加结案数，过期摘要或不匹配的处理记录不能结案。人工登记不取源、不改正式文件。 |
| 保留决定是否仍有效 | 用 §29.1、§29.5 的 5 + 10 条作为交接依据，未结数不增加。模拟同一 T 在两个复查时点持续缺失且证据相同，只沿用原决定，不记源值一致。覆盖整份文件换版但相关事实不变、原值或身份变化、停牌证据不全、重新返回同值或异值、跨轮及同轮恢复后再次缺失。恢复后再缺失按新问题登记，旧决定不得再次生效。 |
| 部分成功与进程中断 | 在 Raw 替换前后、Silver 读回后、逐日回执写完但汇总前、补合并途中分别中断。连续两次中断后重启，按回执逐项验证不丢失、不重写、不重复结案。一天失败、另一天成功仍可读出两天结论。取消、继承标签但未开始、回执缺失、前版损坏均不能伪报同值或清空待办。 |
| 股票生命周期换版 | 在 Raw 已发布、Silver 未完成时，按真实生产者的整文件替换方式换一份生命周期文件。先证明旧发布入口拒绝旧候选。股票范围和源值未变时，重新核实后 Raw 文件身份不变，只修 Silver 并复验。再测新源值变化、缺键、身份冲突、无法确认旧提交、另一次更新已修好 Silver、新计划再次中断。两层均已读回且版本不变的只补复验。 |
| 首次交接、补查与范围 | 按 §30.7.2 的日历样本，假设 12 月 16 日首次交接，已有 12 月 14 日计划中 12 月 11 日的完整核对证据。三天各两组，共 6 组，扣除已覆盖的一组还需 5 组。验证首次交接前有清单、交接中断再恢复、交接后重复传起点、上版损坏均不覆盖旧进度。另测休市、日历缺失、多 D 同 T、单日续跑，未核准范围不取源。 |
| 重放与再次发生 | 重放相同回执、晚到旧版、手工补查、复验源值再次变化、文件已换版分别验证。旧证据不覆盖新结果。同一轮不循环改写。真实新差异另行跟踪，原发布成功可追溯。 |
| 大量差异与对外影响 | 按 §29.5 及现有合成用例，在 5,588 条中模拟 5,402 条变动后复验失败，再恢复。按股票和日期核对数量，DG 摘要不含逐股值。对照 §30.7.5 记录开销，原资产新增物化和检查事件均为零。 |

**通过范围。** 逐项对照作业输出、明细、正式格式文件读回和实际调用记录。替代源仅验证请求和恢复过程，不能证明正式接口额度或生产耗时。本步不改原运行键、调度注册、日报、Wealth、飞书、周月线、Prod 或更早历史的排期，不向正式实例和 Lake 写入。步骤 1 至 5 的实测结果见 §30.7.7 至 §30.7.11。正式启用另行决定。

<a id="adj-revision-tracking-step1-20261213"></a>

#### 30.7.7 步骤 1 的实现和隔离验收（2026-12-13）

**目标与范围。** 同一件股票复权因子问题跨日不丢失、不重复，指定日期处理后可追溯原记录。[操作入口](../../orchestrator/src/orchestrator/defs/ops/adj_factor_revision.py)仍只处理原配置选定的日期。先加载前版、补合并中断的执行，再逐日处理并保存回执。成功和显式业务失败的作业都交付 `revision_summary`。处理前取消的运行只记尝试，不代替前次结果。

| 要求 | 本次核验 |
|---|---|
| 同一天分别跟踪不同股票和原因 | [分类代码](../../orchestrator/src/orchestrator/defs/adj_factor_revision.py)在合并为人工复核前保留具体原因。宁德时代两层改值只计一只，复验同值结案后，浦发银行源端少返回、交通银行两层缺键仍各保留一项。日历缺失只记计划日，整日取源失败的影响数量未知。 |
| 复验与结案 | 12 月 4 日修正 12 月 3 日的宁德时代股票复权因子，复验失败。12 月 7 日只处理另一个指定交易日时原待办不变。指定原运行、日期和差异摘要补验，只取原日一次，两层文件身份不变。复验再次改值时另记新差异。重复补验、重放旧的未改值结果均未清除更新的待办。 |
| 中断和证据校验 | [跨日跟踪模块](../../orchestrator/src/orchestrator/defs/adj_factor_revision_tracking.py)按运行恢复回执。分别在 Raw 替换前后、Silver 读回后、明细写完但回执未写、回执写完但汇总未交付时中断。核对已替换的层没有重写、已有明细没有被覆盖。连续两次未交付汇总后依次补合并。分页中断、逐日回执后取消、继承标签但操作未开始均保留未完成事项。旧回执或明细受损时停止该日处理，前版变动时拒绝交付冲突结果。 |
| 批量与对外影响 | 用 §29.5 的规模合成 5,588 只股票，改值 5,402 只。复验失败后按股票代码与事项编号逐一核实，指定补验后同一批 5,402 项结案，未结 0 项。作业摘要没有逐股值。原资产新增物化事件、检查事件均为 0。 |

**实测开销。** 使用临时 Lake、独立 DG 实例和替代源，按下表顺序在同一进程内测一次。正常执行先核对单日同值样本。批量样本完成两层发布后，复验请求失败，在作业交付汇总前模拟中断。指定续跑先合并原回执，再补复验。终验独立读取两次成功作业的事件、范围、三份逐日回执、两份逐股明细和批量日两层股票复权因子文件，核对摘要、未改日期的引用、股票代码、事项编号和数值。

| 阶段 | 耗时（秒） | 进程累计峰值常驻内存（字节） | 暂存净增（字节） | 替代源请求次数 | 两层文件替换次数 | 运行列表查询次数 | 事件查询次数／返回条数 | 事件序列化字节 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 单日同值 | 0.1151 | 273,154,048 | 7,134 | 1 | 0 | 2 | 0／0 | 0 |
| 批量改值至中断 | 0.2395 | 338,100,224 | 610,785 | 2 | 2 | 2 | 1／1 | 4,415 |
| 补合并与指定补验 | 0.1258 | 351,076,352 | 202,088 | 1 | 0 | 4 | 3／3 | 14,933 |
| 独立读回 | 0.0670 | 356,450,304 | 0 | 0 | 0 | 0 | 2／2 | 10,382 |

峰值取 macOS 进程的 `ru_maxrss`，含测试环境，不能按阶段相加。暂存净增按隔离暂存目录文件长度之差计算。请求含失败的一次，每次请求一页。运行列表和事件查询只计清单定位、读回及终验，事件字节按返回日志条目的序列化结果累计，重复读回重复计入。四阶段分别另查取消状态 8、9、4、0 次。两份明细各 5,402 行，分别为 198,120 和 198,286 字节。续跑摘要按紧凑 JSON 编为 UTF-8 后为 1,648 字节。以上为单次隔离样本，不能推算正式配额或生产耗时。

**验收边界。** 在 `lake_console/orchestrator` 运行 `tests/test_adj_factor_*.py`，180 项测试、18 个子测试通过，含[跨日跟踪测试](../../orchestrator/tests/test_adj_factor_revision_tracking.py)。全项目指定 Ruff 规则和本次 Python 文件检查通过。未使用正式实例执行作业，未请求真实源，未写正式 Lake 或正式暂存区。步骤 2 的交接、查漏和自动恢复记录见 §30.7.8。步骤 1 验收时尚未执行股票生命周期换版后重新准备、人工结案及保留决定复用、整体验收和正式启用。当时 `handoff_complete=false`，没有登记新的计划日起点或推进常规复查进度。

<a id="adj-revision-tracking-step2-20261213"></a>

#### 30.7.8 步骤 2 的实现和隔离验收（2026-12-13）

**目标。** 常规复查完成交接后，自动找回已开始但没做完的日期，识别停机期间未执行的计划。已登记到某个计划日表示该日应查的日期均有处理证据或明确待办。运营仍需查看未结清单。

**交接依据。** 只读核对正式 DG，复查作业运行数为 0，队列并发上限为 1。核对 §29.5 的验收文件和两份差异文件，摘要一致，原批未结为 0。11 月 19 日有 5 项核定保留，20 日有 10 项。两日分别有 5 只当日已退市，20 日另有 §29.1 核定的 5 只全天停牌。其中 `688121.SH`、`688496.SH` 的退市日分别为 12 月 4 日、11 日，11 月 20 日尚未退市。交接按原交易日核实，分日保存证据引用，不给其他少返回的股票自动结案。只读核对上交所交易日历 2026-11-24 至 2026-12-16，§30.7.2 的六组日期相符。

| 要求 | 实现及核验 |
|---|---|
| 显式交接，重复执行不重置 | [复查操作](../../orchestrator/src/orchestrator/defs/ops/adj_factor_revision.py)增加可选的 `first_planned_date`，仅首次常规交接指定 2026-12-14。早于起点不初始化，交接前单日执行不推进进度。验证起点错误、混用指定日期、重复交接、旧版及验收凭证损坏。 |
| 逐个计划日查漏 | [日期选择和交接](../../orchestrator/src/orchestrator/defs/adj_factor_revision_planning.py)按已登记进度核对日历，逐组核验超前补查回执。模拟 12 月 16 日首次交接，6 组扣除 1 组已查，执行当天到期的 2 组。12 月 14 日应查的 11 月 24 日、12 月 15 日应查的 12 月 14 日和 11 月 25 日均在 `pending` 中，`missed` 保留原计划日与间隔。补查范围和额度未核定时不集中取源。指定一日补查只消除对应待补项。日历缺口不推进，补齐后已确认休市的日期不再挂账。 |
| 先接续发布，再补复验，最后重新核对 | [跨日合并](../../orchestrator/src/orchestrator/defs/adj_factor_revision_tracking.py)从已确认清单和中断回执恢复，逐日记录操作编号、原计划日和执行理由。新取数按原计划日分组。续跑用 DG 运行编号找到实际处理编号，复验核对原差异摘要。模拟 Raw 已替换、Silver 未完成与另一个日期欠复验，实际顺序符合预期，已正确的层没有重写。文件版本不符只停止相关日期。 |
| 同一交易日的多个复查理由 | 模拟 12 月 11 日同时欠 12 月 14 日的复验且 12 月 31 日再次到期，只取一次新响应，两组理由均在同一回执。源值再次变化留到下一轮处理。复验完成但少返回某股时保留原问题与少返回事实，转待核，不反复重放旧复验。另测提前补查只覆盖原计划，旧回执不抵其他计划日。 |
| 交接中断与跨周自动恢复 | 交接首个日期交付后中断，重复相同输入只执行未开始的另一个日期。另按 §30.3 独立模拟 12 月 4 日交接，宁德时代 12 月 3 日的股票复权因子从 1.8928 修正为 1.9568，复验失败。12 月 7 日常规执行自动补验原交易日一次并结案，原文件身份、旧失败回执不变。模拟起点只用于隔离测试。 |

**实测开销。** 沿用 §30.7.7 的计量方式，在同一临时实例按下表顺序执行一次。该样本先提前完成 12 月 14 日计划中的 11 月 24 日。交接时处理 12 月 11 日，改值成功、复验取源失败，在作业输出汇总前中断。12 月 16 日重启，先补合并并复验原日，再查当日两项，12 月 15 日缺的两项保留待补。12 月 17 日常规执行后，独立读回三次成功输出、四份运行范围、七份逐日回执、两份明细、交接依据和改值日两层文件。核对事项编号、处理结果、未动日期和核定保留引用。

| 阶段 | 耗时（秒） | 进程累计峰值常驻内存（字节） | 暂存净增（字节） | 替代源请求次数 | 两层文件替换次数 | 运行列表查询次数 | 事件查询次数／返回条数 | 事件序列化字节 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 指定一日提前补查 | 0.1038 | 271,597,568 | 7,390 | 1 | 0 | 2 | 0／0 | 0 |
| 首次交接至中断 | 0.1410 | 280,805,376 | 17,187 | 2 | 2 | 2 | 1／1 | 4,432 |
| 自动恢复及当日复查 | 0.2848 | 284,033,024 | 21,952 | 3 | 0 | 4 | 3／3 | 14,960 |
| 下一常规日 | 0.2989 | 284,033,024 | 14,423 | 2 | 0 | 4 | 2／2 | 20,456 |
| 独立读回 | 0.0340 | 284,033,024 | 0 | 0 | 0 | 0 | 3／3 | 22,030 |

各阶段取消状态查询依次为 8、9、20、16、0 次。两份明细各 1 行，分别为 3,890 和 4,056 字节。自动恢复摘要按紧凑 JSON 编为 UTF-8 后为 3,098 字节。请求次数含复验失败的一次。数据来自临时 Lake、独立 DG 实例和替代源，不用于确定正式共享额度或运行时间。

**验收边界。** [步骤 2 测试](../../orchestrator/tests/test_adj_factor_revision_handoff.py)覆盖 24 个隔离用例。全组 `tests/test_adj_factor_*.py` 共 204 项、18 个子测试通过。全项目指定 Ruff 规则和本次 Python 文件检查通过。未注册定时复查，未执行正式交接，未请求真实源，未写正式 Lake、暂存区或实例。步骤 3 的股票生命周期文件换版恢复记录见 §30.7.9。步骤 4 的人工结案与保留决定复用见 §30.7.10。步骤 5 的整体验收和性能验证见 §30.7.11。

<a id="adj-revision-tracking-step3-20261213"></a>

#### 30.7.9 步骤 3 股票生命周期文件换版后的恢复（2026-12-13）

**目标和范围。** 股票复权因子复查在发布过程中中断，期间股票生命周期日更替换了整份文件。恢复时先核实原交易日已完成的写入，再决定是否需要重新比较。沿用 §30.7.2 的配置、原交易日登记和既有锁。旧发布入口仍拒绝使用原生命周期版本的候选，未改变历史维护、日更、调度和正式文件的合同。

| 恢复时的事实 | 实现和隔离验证 |
|---|---|
| 替换前后中断 | [换版恢复](../../orchestrator/src/orchestrator/defs/adj_factor_revision_recovery.py)核对原封存、实现版本、逐层回执、候选摘要和实际文件。Raw 替换前中断且新响应已恢复原值时，两层候选都留在原目录，零替换。Raw 已替换但回执未写完时，验证已移动的候选并读回，再补分层回执。 |
| 仍有差异 | [复查操作](../../orchestrator/src/orchestrator/defs/ops/adj_factor_revision.py)在锁外重新取原日数据。模拟宁德时代股票复权因子从 1.8928 改为 1.9568，Raw 已正确，Silver 仍为原值。恢复时 Raw 身份不变，Silver 替换一次，独立复验同值后结案。新响应改为 2.1234 时两层均按新值处理。缺键不补，源端少返回不删，身份冲突不自动改值。 |
| 两层均已完成，或日更另行修正 | 原两层发布均能证实，缺汇总时补汇总，只取一次复验响应。另用[日更写入函数](../../orchestrator/src/orchestrator/defs/assets/adj_factor.py)在隔离实例生成 Silver 发布凭证和分区物化事件。恢复时按该日最近一条物化及所属根运行定位凭证，核实原目标、Raw 输入、当前文件身份、摘要和读回结果。重新比较同值时仅取源一次，零替换，明细记录 Silver 由日更完成。 |
| 再次中断或重新取数失败 | [执行范围和逐日回执](../../orchestrator/src/orchestrator/defs/adj_factor_revision_tracking.py)先保存新操作及其对应的旧操作，再建立原进度中的后续操作引用。两次记录之间中断可补齐。沿原 DG 运行编号找到最新操作，保留原事项编号。重新取数失败后，[下次常规执行](../../orchestrator/src/orchestrator/defs/adj_factor_revision_planning.py)和指定续跑都沿用新编号，核对原先确认的两层文件及日历。补复验只接受实际发布使用的差异摘要。再次换版不在同轮循环发布。 |
| 原提交无法核实 | 封存缺失、凭证冲突、候选被改动、日历或两层文件来历不明时，停止相关日期的自动发布，保留人工核实事项。中断后若无法确认 Raw，按封存响应核对原先覆盖的股票，不用当前 Raw 推断结案。其他日期仍可处理。未完成发布时直接发起新的单日比较会被拦下，按原运行编号续跑可接续。下一次到期不能冲掉未核实的旧提交。 |

**实测开销。** 沿用 §30.7.7 的计量方式，在一个隔离实例按表中顺序执行一次。两只股票、每次一页，模拟先补查 11 月 24 日，再交接 12 月 14 日的计划。12 月 11 日的 Raw 刚替换、尚未记为已验证时中断。在两次执行之间调用[股票生命周期文件生产者](../../orchestrator/src/orchestrator/defs/assets/stock_lifecycle.py)替换生命周期文件，单独的换版操作不计入复查。重试同一计划后，再运行 12 月 15 日常规复查。

| 阶段 | 耗时（秒） | 进程累计峰值常驻内存（字节） | 暂存净增（字节） | 替代源请求次数 | 股票复权因子文件替换次数 | 运行列表查询次数 | 事件查询次数／返回条数 | 事件序列化字节 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 指定一日提前补查 | 0.1055 | 276,316,160 | 7,410 | 1 | 0 | 2 | 0／0 | 0 |
| 交接至 Raw 替换后中断 | 0.1079 | 284,966,912 | 7,830 | 1 | 1 | 2 | 1／1 | 4,432 |
| 换版恢复、修正 Silver 和复验 | 0.1658 | 294,387,712 | 24,551 | 2 | 1 | 4 | 3／3 | 15,525 |
| 下一常规日 | 0.1612 | 298,008,576 | 14,463 | 2 | 0 | 4 | 2／2 | 12,334 |
| 独立读回 | 0.0294 | 300,154,880 | 0 | 0 | 0 | 0 | 3／3 | 17,485 |

取消状态查询依次为 8、6、11、16、0 次。原操作目录中断时为 6,034 字节，补齐回执后为 6,277 字节，新操作目录为 5,952 字节，已计入暂存统计。独立核对 3 份成功输出、4 份执行范围、5 份逐日回执、2 份各 1 行的明细（3,904 和 4,011 字节）、新旧封存、原候选、两层实际数值及交接保留引用。原事项编号不变，旧 Silver 候选摘要不变，下一常规日无重复处理。恢复摘要按紧凑 JSON 编为 UTF-8 后为 2,044 字节。样本只反映这次隔离执行，无法推算正式接口余量或生产耗时。

**验收边界。** [步骤 3 专项测试](../../orchestrator/tests/test_adj_factor_revision_lifecycle.py)共 30 项。全组 `tests/test_adj_factor_*.py` 共 234 项、18 个子测试通过。全项目指定 Ruff 规则和本次 Python 文件检查通过。复查作业未新增资产物化或检查事件。未请求真实源，未执行正式交接、写入或注册定时复查。步骤 4 的单项人工结案和沿用保留决定见 §30.7.10。步骤 5 的整体验收见 §30.7.11。

<a id="adj-revision-tracking-step4-20261213"></a>

#### 30.7.10 步骤 4 单项人工结案和沿用保留决定（2026-12-13）

**目标和已有依据。** 落实 §30.7.2 至 §30.7.6。原 `_apply` 在收到新响应后移除整日保留引用，`_compare_items` 只处理未结项，无法识别同日部分股票仍符合核定条件。CodeGraph 的 explore、impact 和当前引用核对覆盖作业、配置、逐日复查、差异分类、交接、跨日合并和测试。日报、Wealth、飞书未接入。正式实例只读计数为 0 次复查运行，队列仍为串行。只读核对 §29.5 的两份差异和当前股票生命周期，15 项两层原值相同、身份和上市退市日期与核定记录一致。11 月 20 日另核对五股当日停复牌文件，均只有停牌且时段为空。两只后来退市，按原日仍属全日停牌组。

**运营怎样登记。** [原操作入口](../../orchestrator/src/orchestrator/defs/ops/adj_factor_revision.py)的 `planned_date`、`target_date` 分别传首次发现这项问题的 D 和 T。`manual_decision` 默认不传。传入时只读前版并处理这一项，不走日历选日、交接、取源或发布。不得同时传续跑编号、复验摘要或交接起点。沿用原操作的串行合并、取消检查和摘要校验。

- 从最新未结索引的 `items` 取明细 SHA-256 作为 `evidence_sha256`。在该明细中取 `issue_id`、`ts_code`、`reason`。填写决定 `decision`、理由 `rationale`、核定人 `approved_by`、含时区的核定时间 `approved_at`、审批或验收引用 `record_ref`。运营负责核实外部审批出处，系统保存原引用，核对待人工项、日期、原因、证据和适用的文件事实，不代办审批。
- `retain` 仅用于源端少返回的已有键。`close_without_change` 记录缺键或身份问题经人工核定无需变更。两者按该股核实原值和身份，不能代替另行修正。另行修正用 `corrected`，引用 §29.5 同格式的验收操作编号及 `acceptance_sha256`，核对原交易日、该股改动、两层真实文件、分层回执和最新源值复验，凭证不足不结案。不得借人工登记关闭待自动发布、待复验或整日失败。
- [跨日合并](../../orchestrator/src/orchestrator/defs/adj_factor_revision_tracking.py)沿用每日一份明细及回执。保存首次计划日、决定和核定依据，未结项与有效保留决定共用分日明细，摘要只存计数和引用。原交易日多项时只变更一项。重复决定不重复计数，过期或不匹配输入不能改变清单。写回执前中断保留前版，重新登记。回执已写完则补合并，不再次执行。手工登记不改变已覆盖日期或常规进度。
- 在[逐股处理代码](../../orchestrator/src/orchestrator/defs/adj_factor_revision_decisions.py)按同一交易日的股票代码匹配两层原值、缺失情况、身份及上市退市日期。按 §29.1 识别交接决定。退市依据只看原日适用事实。涉及停复牌的决定按当日记录核对停复牌类型和时段，缺少文件不能推定正常交易。原差异中的停牌线索仍由 `classify_revision` 提供。不改历史发布入口及其封存校验。按实际取源顺序逐次判断，不能因另一只股票恢复或整份文件替换撤销整日决定。
- 成本按 §30.7.5 计算。仅核对涉及的 T。人工登记一次读一日明细，按单股核对两层股票复权因子和生命周期，涉及停复牌时读该日文件。另行修正再核查一份验收、该日差异和两层回执。常规核对复用原逐日响应和差异，首次比较和独立复验各有一套响应。每套差异涉及需核对停复牌的少返回记录时，再按日集中读一次停复牌文件，记录该股全部类型与时段。只有已保留股票同时从两层和源响应消失，才为这些股票补查当前身份。均不逐股查 DG 或逐股读文件。仅交接的原决定按日引用 §29.5 明细。登记和补合并均零取源、零行情替换。只在隔离环境按 §30.7.6 做正反例，分别测首次比较、登记、中断恢复、再次核对和独立读回。

**逐项验收。** [专项测试](../../orchestrator/tests/test_adj_factor_revision_decisions.py)运行真实复查作业，使用临时 Lake、临时 DG 实例和替代源。交接用 §29.1 的股票代码，模拟数值和上市退市日期沿用步骤 2 夹具。另行修正的用例通过原历史维护入口生成候选、发布和读回，模拟 §29.5 的验收报告字段，核对两层实际文件和值。

| 要求 | 核验结果 |
|---|---|
| 单项登记 | 同日浦发银行少返回、交通银行两层缺键，登记前者后只剩后者。另测同一股还有待核实的改值事项、整日取数失败和另一日未完成，均原样保留。手工登记不改变日历覆盖、复查进度和原文件。 |
| 禁止错误结案 | 核定信息不完整、原计划或交易日不符、股票或原因不符、已更新或已损坏的证据均不能结案。另行修正只接受已改动该键、两层回执和读回相符且复验通过的记录。换成另一只股票的修正、错误摘要、错误分层回执或复验未通过均不结案。 |
| 按股沿用 | 交接前后分别复查 11 月 19 日、20 日，核定依据不变时 5、10 项沿用，新增待办为零。20 日的 `688121.SH` 恢复后剩 9 项，19 日引用不变。后来该股再次缺失只新增 1 项。11 月 20 日停复牌证据缺失时，退市 5 项仍沿用，另 5 项单独待核。补齐证据后沿用原决定，不重复结案。 |
| 沿用与失效的分界 | 文件换版但事实不变、另一只股票改值都不影响原决定。本股原值或上市日期变化、停牌时段变化或当日又有复牌，原决定失效。源值同值恢复、异值恢复、首次响应恢复而复验再缺失均逐次处理。两层和源端都失去已保留的键时转人工核实，不再计入沿用。缺少完整响应时保留原决定，本次不计沿用成功。 |
| 中断及重复提交 | 写回执前中断不计结案，重新提交可完成。写回执后中断先从该回执合并，重复提交计结案 0 次。已损坏的历史依据在后续复查取源前拦下，其他有依据的日期仍可处理。 |

**实测开销。** 沿用 §30.7.7 的口径按表中顺序各测一次。模拟 12 月 4 日复查 12 月 3 日，三只股票中一只同值、浦发银行少返回、交通银行两层缺键。先登记浦发银行的保留决定，再登记交通银行核定无须改动，第二次登记在逐日回执落盘后中断。重复提交后再按原日核对。新响应仍少返回浦发银行，沿用一次。交通银行仍缺键，新的比较记录本次发现。

| 阶段 | 耗时（秒） | 进程累计峰值常驻内存（字节） | 暂存净增（字节） | 替代源请求次数 | 股票复权因子文件替换次数 | 运行列表查询次数 | 事件查询次数／返回条数 | 事件序列化字节 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 首次比较 | 0.1321 | 279,068,672 | 15,633 | 1 | 0 | 2 | 0／0 | 0 |
| 登记浦发银行的保留决定 | 0.0449 | 280,133,632 | 9,103 | 0 | 0 | 4 | 2／2 | 10,524 |
| 登记交通银行后中断 | 0.0434 | 280,133,632 | 8,695 | 0 | 0 | 2 | 1／1 | 4,380 |
| 补合并和重复登记 | 0.0287 | 280,133,632 | 2,556 | 0 | 0 | 4 | 3／3 | 14,497 |
| 再次核对 | 0.1165 | 289,030,144 | 17,537 | 1 | 0 | 4 | 2／2 | 8,190 |
| 独立读回 | 0.0538 | 294,666,240 | 0 | 0 | 0 | 0 | 4／4 | 19,340 |

取消检查依次为 8、2、1、3、8、0 次。独立核实 4 份成功输出、5 份运行范围、5 份逐日回执和 4 份各 2 行的明细，明细分别为 4,587、6,164、6,262、6,235 字节。补合并后的摘要按紧凑 JSON 编为 UTF-8 共 1,689 字节。摘要不含股票代码，逐日保留引用、事项编号、决定和回执摘要相符，原文件身份与两层数值未变。以上是单次隔离样本，不能据此确定正式配额或生产耗时。

**验收边界。** 步骤 4 专项 42 项，股票复权因子全组 `tests/test_adj_factor_*.py` 共 276 项、18 个子测试通过。全项目指定 Ruff 规则和本次 Python 文件检查通过。只读核对过正式交接依据，未核定任何新的正式保留决定，未向真实源取数、写正式文件或启用调度。外部审批真实性由运营核实。步骤 5 的整体验收见 §30.7.11。

<a id="adj-revision-tracking-step5-20261213"></a>

#### 30.7.11 步骤 5 整体验收和性能验证（2026-12-13）

**对象及边界。** 按[方案 §19.5](dagster-adj-factor-asset-design.md#adj-revision-tracking-plan-20261213)、§30.5、§30.7.5 和 §30.7.6 验收步骤 4 提交 `713d9a7ca` 对应的作业。CodeGraph 的 explore、impact 和现行调用方核对覆盖复查作业、操作、日期选择、跨日合并、发布及复验，日报和前端尚不消费这份摘要。沿用原配置和测试资源，不调整正式运行逻辑。只读核实 §29.5 的交接凭证、队列和复查作业运行计数。全部测试使用项目环境、临时 Lake 和暂存区、隔离 DG 实例与替代源。仅模拟日期、响应和故障，保留真实逐日比较、分层发布、回执、合并与作业事件。临时测量程序和原始记录在本次验收结束后清理。

**核对方法。** 八组条件均按 §30.7.6 验收。实际入口为 `raw_adj_factor_revision_audit_job`。原测试已覆盖两次交付汇总前中断，本次在 `tests/test_adj_factor_revision_acceptance.py` 补测跨步骤执行中第一次中断发生在交付汇总前，第二次发生在已合并部分逐日回执时。核对前版、已交付回执、未处理股票和保留引用。重试仅做剩余步骤，禁止重复发布、重复结案和改写历史凭证。用同一组日期核实失效决定不会因旧回执重放而生效。出现不符时保留失败证据和原业务判断，不用放宽断言、额外取源或正式执行代替核实。

**测量口径。** 每个计划日按 1、14 个交易日各选一个目标日。按 §29.5 合成每个目标日 5,588 条，低于现行每页 6,000 条，替代源每次一页。两个同值日预计 2 次请求、零替换。两个目标日各改一只且涉及两层时，首次和复验共 4 次请求、4 次替换。单日 5,402 只两层改值，另一天同值，复验请求失败时共 3 次请求、2 次替换，留下 5,402 项。下轮补复验并查两个新日期共 3 次请求、零替换。再测未交付汇总和补合并途中中断，仅合并和独立读回均零取源、零替换。按日比较全部键值、状态和事项编号，独立核对全部新增范围、回执、明细摘要、保留决定和复查产生的事件。按 §30.7.7 计时、记录内存、暂存文件、源请求、实际替换、运行及事件查询量。单独量测 DuckDB 的 Parquet 扫描，区分执行计划中的扫描与实际磁盘读取。耗时、内存和空间无获准的数值上限，只报告实测。

**验收结论。** §30.7.6 八组隔离验收通过。步骤 5 只新增[连续中断和恢复测试](../../orchestrator/tests/test_adj_factor_revision_acceptance.py)并更新方案及本节。未改作业、合并、发布和日更代码。

| §30.7.6 要求 | 代码、样本及本次核对结果 |
|---|---|
| 跨周复验 | [交接测试](../../orchestrator/tests/test_adj_factor_revision_handoff.py)独立模拟 12 月 4 日改正 12 月 3 日宁德时代的 1.8928 为 1.9568，复验失败。12 月 7 日自动找回该日，只补复验，两层文件身份未变。再次执行无重复事项。 |
| 单项结案 | [人工决定测试](../../orchestrator/tests/test_adj_factor_revision_decisions.py)和新增用例中，登记浦发银行的决定没有取源或发布。交通银行待核项、另一交易日的复验及同股其他原因均保留。重复、过期或不匹配的决定不能新增结案。 |
| 保留依据 | [人工决定处理](../../orchestrator/src/orchestrator/defs/adj_factor_revision_decisions.py)逐股核对。交接的 5 项和 10 项没有增加待办。事实不变时换版仍有效，停牌证据不足时待核。恢复返回后再次缺失会有新事项编号，旧回执没有恢复过期决定。 |
| 部分完成和中断 | [跨日跟踪测试](../../orchestrator/tests/test_adj_factor_revision_tracking.py)覆盖分层中断、取消、缺回执、前版损坏和继承标签。新增用例在 3 份逐日回执交付后中断，又在合并第 1 份后中断。第二次没有新执行范围、取源或替换。重启后只合并原运行一次，3 份回执逐字节未变，两项原事项各结案一次。 |
| 股票生命周期换版 | [换版测试](../../orchestrator/tests/test_adj_factor_revision_lifecycle.py)验证旧候选不可直接使用，另测源值变化、缺键、身份冲突、原提交不明、其他运行已补齐及再次中断。新增用例实测在两次中断之间更换股票生命周期文件，恢复后只补修 12 月 14 日的 Silver，Raw 文件身份未变，12 月 11 日已完成的复验未重复。 |
| 交接与补查 | [日期选择和交接](../../orchestrator/src/orchestrator/defs/adj_factor_revision_planning.py)按原计划日查漏。模拟 12 月 16 日首次交接，6 组扣除已有凭证的 1 组，执行 2 组、保留待补 3 组。休市、日历缺口、多计划日同交易日、只查指定日及重复交接均按 §30.7.2 处理。 |
| 重放与再次发生 | [单日复查](../../orchestrator/tests/test_adj_factor_revision.py)、交接和跨日跟踪用例验证已完成的复验可以重用，旧观察不覆盖新结果。文件版本不符时停在相关日期，源值再变保留原发布成功记录，不在同轮循环写入。 |
| 大量改值与外部影响 | 以下两批各 5,402 项均按股票代码和原事项编号核对，最终未结 0 项。输出摘要不含逐股值。9 次作业调用逐次核对，资产物化和检查事件均为 0。 |

**测量方法。** 在 macOS 的项目环境使用 Dagster 1.13.26、DuckDB 1.5.2。表中日期均为 2026 年模拟计划日，临时交易日历周一至周五开市。8 个计划日共 16 个不同的目标日。每个目标日的两层输入各 5,588 行，初值均为 1.0。改值时将合成代码按序号从第 1 只到指定数量改为 2.0，独立按序号验算，集中改值日剩余 186 只仍为 1.0。替代源逐次核对接口、三列、目标日、每页 6,000 条和偏移 0。两次模拟失败请求都计入次数。

同一进程、同一隔离实例顺序执行，每行取一次实测。计时从作业调用到返回，含事件统计，不含构造输入、阶段间盘点和独立读回。最后一行单独计时。内存取进程截至该行的累计峰值常驻内存，包含环境和样本，不能逐行相加。暂存净增按阶段前后暂存区文件长度之差统计，不含隔离 Lake、实例及测量记录。替换只数实际成功移入两层目标路径的文件。运行查询统计定位前次运行的列表查询，取消检查单列。事件统计复查读取的输出和失败事件，字节按返回事件记录重新序列化计算。独立读回用隔离实例的事件重新取结果。

| 计划日和阶段 | 秒 | 累计峰值内存（字节） | 暂存净增（字节） | 请求 | 替换 | Parquet 扫描 | 运行查询 | 事件查询／条数 | 事件字节 | 取消检查 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 12 月 14 日首次交接 | 0.2660 | 339,574,784 | 15,526 | 2 | 0 | 96 | 2 | 0／0 | 0 | 16 |
| 12 月 15 日两日同值 | 0.2417 | 363,593,728 | 14,866 | 2 | 0 | 94 | 4 | 2／2 | 13,454 | 16 |
| 12 月 16 日两日各改一只 | 0.3664 | 381,468,672 | 826,638 | 4 | 4 | 106 | 4 | 2／2 | 13,836 | 18 |
| 12 月 17 日改 5,402 只后复验失败 | 0.3426 | 409,026,560 | 619,793 | 3 | 2 | 96 | 4 | 2／2 | 16,948 | 17 |
| 12 月 18 日补验并查当天两日 | 0.3961 | 427,343,872 | 217,824 | 3 | 0 | 100 | 4 | 2／2 | 23,988 | 19 |
| 12 月 21 日另一批复验失败，汇总前中断 | 0.3498 | 429,309,952 | 619,229 | 3 | 2 | 96 | 2 | 1／1 | 9,405 | 17 |
| 12 月 22 日补合并途中中断 | 0.0161 | 429,309,952 | 0 | 0 | 0 | 0 | 2 | 2／2 | 14,444 | 1 |
| 同日重启，补验并查当天两日 | 0.3334 | 446,316,544 | 217,384 | 3 | 0 | 100 | 4 | 3／3 | 23,849 | 21 |
| 12 月 23 日两日同值 | 0.2494 | 446,316,544 | 14,866 | 2 | 0 | 94 | 4 | 2／2 | 20,274 | 16 |
| 独立读回 | 0.1855 | 446,316,544 | 0 | 0 | 0 | 42 | 0 | 7／7 | 60,573 | 0 |

**扫描和暂存。** 另用相同输入和故障顺序重跑，以 DuckDB 的 JSON 执行记录逐条对应 SQL，统计实际执行的 `READ_PARQUET` 算子。每个算子本例均读 1 份文件，同一文件可重复出现。未把检查列定义、文件摘要计算或操作系统缓存计作 Parquet 扫描。常规同值的 94 次包括交易日历 4 次、股票生命周期 28 次、Raw 股票复权因子 26 次、Silver 股票复权因子 36 次。核对输入、候选及发布后质量检查都会用到同一批文件。补验并处理两个新日期增加 6 次，其中两层文件各 1 次、股票生命周期 2 次、原明细和新明细各 1 次。独立读回的 42 次为两层文件各 16 次、差异 4 次、事项明细 6 次。以上次数不能换算成磁盘实际读取量。计时轮暂存合计净增 2,546,126 字节。另在扫描轮逐次替换前和阶段结束时盘点，观测到的单阶段最大增量为两日各改一只时的 826,636 字节。盘点无法反映两次取样之间的瞬时峰值。

**独立读回。** 计时轮的 9 次调用共请求 22 次，成功替换 8 份文件。独立从事件读到 6 份成功摘要、1 份带完整清单的失败摘要。两次中断没有交付新汇总，补合并途中中断没有产生新执行范围。逐一验证 8 份执行范围、18 份逐日回执和 6 份明细的摘要、前版与引用关系。两份单行明细各 4,408 字节。两批开立和结案明细各 5,402 行，依次为 199,334、199,500、198,770、198,936 字节。两批均逐股核对原始值、源值、状态、原始回执和事项编号。最大一份作业摘要按紧凑 JSON 编成 UTF-8 为 2,961 字节。前述查询量随涉及的运行和日期变化，未逐股读取 DG 事件。

逐一核对 16 份计划及封存、逐日准备结果、4 个改值日的源记录与差异摘要、32 份分层发布回执及对应文件。Raw 的交易日为紧凑日期字符串，Silver 为日期。两层按代码、日期和逐股数值核对全部合成记录，并核对文件身份和各层检查结果。续跑会更新原操作的 `result.json`。两批各有一份从未复验更新为同值，与新回执一致。原失败回执、执行范围、明细和交接依据均未改写。

**正式交接依据与范围。** 只读复核 §29.5 的正式验收摘要与配置一致，17 个交易日均通过，34 份文件已验收，原记录替换 26 份，待处理、待核、阻塞和复验差异均为 0。只按验收记录指向的 11 月 19 日、20 日两份差异文件核对摘要及保留记录，分别为 5、10 只不同股票，两层原值相同且无源值。未重新扫描正式历史文件。正式队列配置同时运行上限为 1，正式复查作业运行计数为 0。隔离加载当前完整定义，复查作业唯一，未注册定时复查。

**回归与限制。** 在 `lake_console/orchestrator` 执行 `tests/test_adj_factor_*.py`，277 项测试、18 个子测试通过，77.89 秒。313 条弃用警告来自 Dagster 上下文和 Pydantic 兼容调用。全项目指定 Ruff 规则及新增文件检查通过。生命周期换版和人工登记分别见 §30.7.9、§30.7.10 的专项测量。本次只证明隔离场景和上述只读事实，未请求真实源，未正式交接、启用、写入或通知。正式启用前仍须核定共享额度、补查范围和执行时刻。

<a id="adj-revision-report-boundary"></a>

### 30.8 复查向日报交付的依据（2026-12-13，已确认）

对应[方案 §19.6](dagster-adj-factor-asset-design.md#adj-revision-report-stage)。§30.7 的结果仍由复查作业独占写入。日报、Wealth 和飞书都不运行 `RevisionTracking.load_previous()` 或 `_recover()`。后者在回执缺失时可能补写文件，读取页面和报表没有这项权限。

- [操作入口](../../orchestrator/src/orchestrator/defs/ops/adj_factor_revision.py)将 `revision_summary` 放在成功的步骤输出，或有完整汇总的显式失败事件。读取沿用[跨日跟踪](../../orchestrator/src/orchestrator/defs/adj_factor_revision_tracking.py)中只读的 `_output`、签名及引用核验。区分最近尝试与最近确认的索引，`previous_attempt` 不能代替 `previous`。
- 操作开始时按北京时间确定处理日。日期、实际本次运行、原操作运行和补合并来源分别取 `processing_date`、摘要的 `run_id`、回执的 `result.run_id` 和 `recovered[].run_id`。取证按本次回执引用定位。同一原操作的 `result.json` 会被后续复验更新，§30.7.11 的两份文件即为实证。禁止据此改写旧版结论。
- 统计以比较时的差异、各层实际动作、发布读回和最新未结状态为准。`new`、`continued`、`resolved`、`retained` 统计事项处理过程，同一股票可能同时出现于多类。文件状态 `unchanged` 也可能伴随缺键或少返回。不能靠相加或单一文件状态判定核对一致。
- 读取和验收统一见[日报 LLD §23](dagster-daily-data-audit-low-level-design-v1.md#adj-revision-wealth-lld)和[提醒 LLD §14](dagster-daily-data-audit-feishu-notification-low-level-design-v1.md#adj-revision-feishu-lld)。沿用现有作业事件及受引用的不可变凭证，不增加第二份可编辑的业务清单。暂存证据缺失只报告相应项无法核实，不在报表侧复原、清理或重新取源。

[日报读取实现](../../orchestrator/src/orchestrator/defs/daily_data_audit/adj_factor_revision.py)已按上述边界完成[隔离验收](dagster-daily-data-audit-low-level-design-v1.md#adj-report-acceptance)。作业中断后，若当时没有回执，日报不会补写。下一次复查完成恢复后，确认它的新版才使用补出的回执，按原业务日重新生成旧日报仍保留当时的待核状态。

<a id="adj-revision-handoff-20261214"></a>

### 30.9 首次正式交接结果（2026-12-14）

**范围与依据。** 按[方案 §19.7](dagster-adj-factor-asset-design.md#adj-revision-live-20261214)和 §30.7 交接。提交前核实 §29.5 验收文件及两份保留明细的摘要、上交所日历连续性、两天动态分区、4 份正式文件、正式队列与既有执行。正式 Lake 和暂存区同盘，作业配置已由正式 DG 只读校验，未重复提交、未注册分区。

**执行。** 通过本机 DG 队列向 `orchestrator` 提交一次 `raw_adj_factor_revision_audit_job`，[运行 510e7526-0572-4878-b394-182e96460ad3](http://127.0.0.1:3000/runs/510e7526-0572-4878-b394-182e96460ad3) 成功。计划日与首次计划日均为 2026-12-14，间隔 1、14，运行键 `raw_adj_factor_revision_audit_job:2026-12-14`。北京时间 00:14:16.969 至 00:14:19.340，DG 起止相差约 2.37 秒，不含排队时间。

| 原交易日 | 源页数 | 股票数 | Raw 和 Silver 独立读回 | 正式替换 |
|---|---:|---:|---|---:|
| 2026-12-11 | 1 | 5,590 | 各自与本次源值一致 | 0 |
| 2026-11-24 | 1 | 5,586 | 各自与本次源值一致 | 0 |

**独立验收。** 从 DG 原始输出核对暂存区本次执行范围、两份逐日回执和处理结果，分别验证文件摘要和内容签名。按各层日期类型校验交易日、股票代码唯一性、数量，分别重算代码与复权因子数值的摘要，与作业记录的本次源响应摘要一致。4 份文件的 SHA-256 均与 §29.5 发布摘要一致。最初验收脚本把结果签名当作业务字段，并经 JavaScript 转换了纳秒整数，导致比较失败。按原始 JSON 保留整数精度、单独验签后复核通过，未重发请求。两天均无需改值，按 §30.2 未再次取源。已交接并登记至 12 月 14 日，未结 0 项。11 月 19 日、20 日原有 5 项和 10 项保留决定继续有效，不算作本次取源一致。没有启用调度、发送通知或重刷周月线。

<a id="adj-revision-schedule-20261214"></a>

### 30.10 定时复查的时间、范围和执行控制（2026-12-14 已启用）

**目标。** 首次交接完成后沿用原作业，按 §30.1 和 §30.7 在开市日持续复查。先验证现有入口、正式调度和取数额度，再单独开启定时复查。只改定时触发的取数范围和请求次数。日更、手工单日处理、人工决定、原文件合同、资产检查、日报和通知入口不变。

**执行时间依据。** 已确认从 2026-12-15 起采用北京时间 00:14。前一日同一分钟已完成 §30.9 的两次真实请求。按正式运行起止区间核对 12 月 1 日至 14 日的 10 个工作日，取每天 00:14:00 至 00:15:00 左闭右开窗口。前 9 日没有 Raw 作业重叠，12 月 4 日有一次 Silver 股票复权因子作业（00:14:47 至 00:14:50）。14 日只有本次复查。队列并发上限为 1。股票复权因子当日更新最早 09:30，其他任务仍可能排队。账户未提供实时剩余额度，此抽样只说明本机已有负载，不能推断账号的保证容量。

**请求预算。** §29.5 的 17 个交易日及 §30.9 的两个目标日每次首次核对均只用 1 页。定时任务先按 2 个常规日期加 1 个额外续办日期计算，后者是同时推进旧事项的最小单位。单页假设下，每个日期首次请求 1 次，改值后独立复验再请求 1 次，共 (2 + 1) × (1 + 1) = 6 次。管理员已确认将 6 次设为每次定时执行的请求上限，属于运行选择。页长 6,000，每次最多返回 36,000 行，含重复核对。满页后的下一页、空末页、失败调用均占一次。§29.5 的正式准备阶段约 4.14 秒内完成过 17 页，仅作既往成功记录，不据此扩大额度。常规无变化两页，实际耗时见 §30.9。停机缺查只登记，新增补查范围仍需单独核定。

| 位置和已核对的现状 | 实施和验收 |
|---|---|
| [调度](../../orchestrator/src/orchestrator/defs/schedules/adj_factor_revision.py) 现有构造函数未注册。[定义入口](../../orchestrator/src/orchestrator/definitions.py) 自动加载定义。 | 复用原调度，默认关闭，时区 Asia/Shanghai，表达式 `14 0 * * *`。只读上交所日历，休市跳过，缺日历明确失败。使用 §30.1 的运行键与计划日，不重复传首次交接日期。首个开市日 12 月 15 日应查 12 月 14 日和 11 月 25 日。 |
| [日期选择](../../orchestrator/src/orchestrator/defs/adj_factor_revision_planning.py) 的 `_work` 目前会带入所有可自动恢复的日期。 | 通过 DG 的 `dagster/schedule_name` 区分本调度。只对定时运行限制额外日期。保留原发布、复验、重新准备顺序，同类优先较早日期。当天到期日期和待办重叠只查一次，不占额外日期。未选中项原样留下，不取数、不写入、不结案。已登记过的计划不会重复执行。 |
| [作业](../../orchestrator/src/orchestrator/defs/ops/adj_factor_revision.py) 通过 [逐页读取](../../orchestrator/src/orchestrator/defs/tushare_api_io.py) 取源，原来没有每次执行的额度。 | 在本作业实际发起每页请求前扣减，两次取源共用同一额度。第 7 次请求不得发出。准备时额度用尽不得发布残缺数据，复验时额度用尽保留已验收文件。记录原日期、失败步骤及额度用尽原因，沿用 [未结跟踪](../../orchestrator/src/orchestrator/defs/adj_factor_revision_tracking.py) 在后续恢复。手工运行不使用定时额度。 |
| 现有复查结果由作业及逐日回执保存，日报不参与调度。 | 按 §30.7 核对未结清单和继续执行，正式开关及漏跑人工核查直接看 DG。新调度不等待日报、Wealth 或飞书。日报接入应查时点另验，在此之前不能用日报的“未启用”判断调度是否漏跑。 |

**中断与验收开销。** 继续沿用 §30.7.5 的恢复及存储边界。每次定时执行最多主动处理 3 个目标日期，串行检查两层，最多涉及 6 份不同的正式股票复权因子文件，重读、候选文件、日历及上游文件分计。仅续办已验收文件的复验时只取源并核实原版本。中断后先合并旧回执，合并本身不耗源请求，下一次定时运行重新计算本次额度，保留原操作和各层进度。合并的旧回执数量不算作新取源日期。终验从 DG 读取本次摘要、对应日期的回执、明细及正式文件，独立核对不重取源，不扫描全历史。§30.7.11 的隔离计时只作相同场景的参照。

**不能误减当日范围。** 用计划日和交易日历选定的两天识别本轮常规日期。重复运行已完成的计划日仍返回空。若上次在登记后中断，恢复时即使新增日期清单为空，也不能把原计划中两天未完成的任务都算作额外旧日期而丢掉其中一天。原交接测试一次恢复两个旧日期，保留该手工运行断言。另测带本调度标签的运行，只接续其中优先的一天，下一次仍可查到另一项待办。补合并、已核准保留以及人工审核不消耗取源次数。

**上线步骤。** 按 §30.7 的隔离方式测试正常日、休市、日历缺失、多个旧日期与当日重叠、分页耗尽、取源失败、补验、手工不受影响及取消续跑。验证完整定义中作业和调度各一份，运行原回归及静态检查。确认工作区和运行状态，重载现有代码位置，先查调度默认关闭及时间，再只开启该调度。核验开关、下次计划时间和其他调度状态。异常时只停本次调度，保留已完成的文件和 DG 记录。首轮自然触发另查实际作业、取源和逐日回执，不以开关代替运行验收。

**2026-12-14 实施及正式启用结果。** 方案提交 `10265c866`，实现及测试提交 `b7c176407`。CodeGraph 的调用关系与当前代码均指向 `RevisionTracking.begin`、`plan_revision` 和 `_work`。在日期选择时按原日历目标保留常规两日，额外只选一个旧日期。在 `RevisionTracking.pages` 取每页前扣减本次定时运行的剩余请求数，未改通用 Tushare 请求、原历史发布或手工运行入口。达到上限时记录 `RevisionRequestLimit`，按原步骤继续处理未结日期。

- [定时复查测试](../../orchestrator/tests/test_adj_factor_revision_schedule.py)使用临时 DG 实例和人工文件，替换 Tushare 请求。初测 6 项中 4 项失败，原调度未注册，两个历史待办加两个常规日期的样本实际取数 8 次，且原逻辑没有拦住超额分页和复验。完成实现并补齐用例后 9 项通过。同一样本当次只办 3 天、请求 6 次，另一项保留到下轮。验证手工可完成 8 页，定时场景在准备超额时文件不变、复验超额后不重复发布。
- 在 `lake_console/orchestrator` 使用本项目虚拟环境，隔离运行 `tests/test_adj_factor_*.py` 和 `tests/test_daily_data_audit_adj_factor_revision.py`。310 项、18 个子测试通过，含上述 9 项，用时 147.66 秒。保留 319 条弃用和预览警告。Ruff 全项目 E9、F63、F7、F82 及所改 5 份 Python 文件默认规则通过。隔离加载完整定义并与正式记录比对，仅新增该调度。
- 正式实例 `/Users/congming/.goldenshare/dagster_home` 队列空闲后，通过本机 DG 重载 `orchestrator`。初始状态为 `STOPPED`，目标作业和首轮配置核对通过，随后仅开启 `raw_adj_factor_revision_audit_schedule`。北京时间 00:31 读回为 `RUNNING`，调度进程健康，`nextTick` 为 2026-12-15 00:14。重载前后 140 个作业名称、154 个传感器名称与开关、原 6 个调度的作业、时间、时区与开关均一致。股票复权因子复查仍只有 §30.9 的 1 次运行。
- **待自然触发验收。** 按正式上交所日历读取 11 月 25 日至 12 月 15 日的 21 个自然日，15 个开市日含计划日本身，故首轮目标为 12 月 14 日、11 月 25 日。届时核对实际运行和请求、两层结果及待办。此次没有提前提交该计划，也没有用开关状态代替首轮执行结果。

<a id="adj-revision-older-lld"></a>

### 30.11 T+14 之后的股票复权因子复查（2026-12-14，隔离验收通过，未启用）

**本步目标。** 按[资产设计 §19.8](dagster-adj-factor-asset-design.md#adj-revision-older-plan)，先判断再查一个完整月能发现多少现行复查未发现的差异，需要多少次请求。管理员已确认首批范围、时间与请求上限、只读比较三项安排，并同意在完成[启用前核对](#adj-revision-older-activation)后执行首批。只读指历史核对不改正式数据，仍须在 DG 和暂存区记录可核查的结果。§30.9、§30.10 已有常规核对、自动修正、复验和续办保持原样。

#### 30.11.1 现有证据能回答什么

12 月 14 日核对 §29.5 的 `acceptance.json`，文件大小 65,365 字节，SHA-256 与该节及 `accepted_history` 使用的值一致。按原交易日之后、12 月 13 日取数时已经过的上交所开市日数分组。12 月 13 日休市，计到 12 月 11 日。每个股票、交易日组合只计一次。

| 已经过的开市日 | 交易日数 | 首次源行数 | 本地改值 | 仅本地保留 |
|---|---:|---:|---:|---:|
| 16 和 15（11 月 19、20 日） | 2 | 11,155 | 0 | 15 |
| 14（11 月 23 日） | 1 | 5,586 | 2 | 0 |
| 少于 14 | 14 | 78,224 | 5,424 | 0 |
| 合计 | 17 | 94,965 | 5,426 | 15 |

11 月 24 日在 12 月 13 日查到 2 条改值，12 月 14 日按 T+14 再查已同值。已知改值只证明旧文件与当时响应不同，无法推断具体修改日。此前缺少已确认的 T+14 对照，不能从上表估算更晚修订率。首批分别统计本次文件差异及能用同日同股的 T+14 记录证实的后续变化。

**当前范围。** 只读查询正式 DG 的 `cn_a_stock_current_trade_days` 中 2026 年 11 月的分区，21 个键与上交所开市日逐一相符。按正式 [Raw、Silver 路径](../../orchestrator/src/orchestrator/defs/paths.py)逐日检查文件属性，各 21 份，分别 673,252 和 672,748 字节，共 1,346,000 字节。该检查不证明文件内容合格。本次没有读取全部股票复权因子明细，也没有请求 Tushare。

#### 30.11.2 日期与请求分配

1. 保持[定时入口](../../orchestrator/src/orchestrator/defs/schedules/adj_factor_revision.py)及作业名、运行键、配置中的间隔 1、14 不变。在[计划模块](../../orchestrator/src/orchestrator/defs/adj_factor_revision_planning.py)单独记录获准月份和生效计划日，默认无获准月份。首批只接受 2026 年 11 月，按上海日期 D 判断。仅原调度提交的新增常规计划可领取历史日期。休市、交接、手工、补查、指定续跑及重复的 D 均不另领。即使跨月也只接续原清单，完成后停止追加。未批准不提前预取。
2. 用正式 Silver 上交所日历，取原月所有开市日、月末至当月首个开市日之间的日历和当月剩余开市日。原月最后一个开市日之后的第 14 个开市日必须**早于**计划月首个开市日。到期相等时等下个月。11 月 30 日对应 12 月 18 日，12 月 1 日不能选，最早 2027 年 1 月 4 日可选。月初未运行时，下次符合条件的 D 按同一月初重新判断，只分摊到余下天数。缺日期、重复、开闭市不明时只暂停受影响的安排。首次确定范围时保存日期清单和依据。日历更新只复核相关日期，若改变已选范围，保留旧证据并列明增减，避免无声跳过或重查。
3. 先按 `plan_revision`、`_work` 原顺序执行。本轮原工作中有阻塞、未完成、失败步骤或常规日历错误，不取历史源。原工作涉及的日期及仍有常规待办的日期本轮不重复查，未核对的留在清单。既往已核定保留仍可核对，不因保留而把整天跳过。没有实际完成历史核对时不抵扣历史进度。
4. 设 N 为清单中尚无有效比较回执的日期数，B 为 D 至当月底含 D 的可用开市日数，W 为原 `work` 不同日期数。B 为零时顺延。否则按日期从早到晚，从可查项中最多选 `min(向上取整(N / B), 2, 4 - W)` 天。4 是两天常规加两天历史的已确认总数上限，较 §30.10 的最多 3 天增加 1 天。有 1 天额外续办时最多再选 1 天。两天的依据见下表。
5. 在[跟踪实现](../../orchestrator/src/orchestrator/defs/adj_factor_revision_tracking.py)共用本轮 `RevisionTracking.pages` 的剩余额度。每发一页前扣 1 次，失败、末尾空页、常规复验也扣。只剩 1 次仍可完成单页。若第 6 次恰好满页，停止，不发第 7 次，未完成的历史日下次从第一页重新取数。上限按一次定时运行调用源的次数计算，不能据此承诺账户余量或网络耗时。

**有界测算。** 取 2026-11-01 至 2027-06-30 的 SSE 日历，连续 242 个自然日，每日唯一且有开闭市标记，161 个开市日。按日期排序逐行拼接 `YYYY-MM-DD,0或1` 加换行，SHA-256 为 `f9b3547ae0d05b7465a556214bb43e7f9ad552c0645d85f362aceec9db0e1537`。下表是假设以后也逐月获准的排期回放。只有首行是本次已确认的范围。每月先带入上月未完成数，再加新月份。假设常规 2 次、每历史日 1 次，无异常及冲突。

| 原月份 | 月末最后交易日的 T+14 | 首个可安排日 | 新增日期 | 当月可用天数 | 每天最多 1 日时月末剩余 | 最多 2 日时需查两个历史日的天数 | 最多 2 日时月末剩余 |
|---|---|---|---:|---:|---:|---:|---:|
| 2026-11 | 2026-12-18 | 2027-01-04 | 21 | 20 | 1 | 1 | 0 |
| 2026-12 | 2027-01-21 | 2027-02-01 | 23 | 14 | 10 | 9 | 0 |
| 2027-01 | 2027-02-26 | 2027-03-01 | 20 | 23 | 7 | 0 | 0 |
| 2027-02 | 2027-03-18 | 2027-04-01 | 14 | 21 | 0 | 0 | 0 |
| 2027-03 | 2027-04-21 | 2027-05-06 | 23 | 18 | 5 | 5 | 0 |
| 2027-04 | 2027-05-25 | 2027-06-01 | 21 | 21 | 5 | 0 | 0 |

若原工作占 4 次、每个历史日要 2 页，或原工作占 5 次、历史日为单页，每天最多完成 1 日，结果与上表限 1 日相同。用满 6 次则一日也不能追加。另模拟 1 月 4 日缺跑，余下 19 天每天原工作占 2 次、历史日各 2 页，需 2 天各查 2 个历史日，其余 17 天各查 1 日。都只验证排期算术，不代表已获源额度或必能当月完成。

#### 30.11.3 作业、比对和记录

**为何单独记结果。** 用 CodeGraph 的 `codegraph_explore`、`codegraph_impact` 追踪计划、运行摘要和日报，再逐项核对配置、调用和实际读取。现有[日报](../../orchestrator/src/orchestrator/defs/daily_data_audit/adj_factor_revision.py)的 `_confirmed` 要求摘要日期与原计划目标集合相同，`_regular` 只认间隔 1、14。[飞书读取](../../orchestrator/src/orchestrator/maintenance/audit_notification_source.py)的 `read_plan_checks` 遇到一项间隔无效会放弃整组补查证明。以 2027-01-04 的日历目标 2026-12-31、12-14 构造隔离样本，调用实际 `_plan_checks` 和读取函数，两条均保留。混入 11 月 2 日且间隔为空时，三条全部不被采用。历史项不生成计划证明时，原两条均保留。此项只验证证据读取，没有运行通知或发消息。

| 位置 | 改动与边界 |
|---|---|
| `RevisionTracking.begin`、`load_previous`、`finish` | 原签名范围和摘要各增加独立可选的 `older_review`，纳入原有摘要校验。范围在取数前记录获准月份、生效日、清单与日历摘要、上次进度引用、D 和本次可选的 T。原工作和已有待办中的重叠日期在选取时排除，执行前再看原工作结果和剩余额度，只可少查，不临时扩大范围。原 `work` 和 `targets` 不增加历史项。输出只带范围引用、已完成日期与回执引用、剩余日期、未完成原因、分类计数、请求次数及耗时，不嵌股票明细。原有档案没有该字段时不改档。 |
| [复查作业](../../orchestrator/src/orchestrator/defs/ops/adj_factor_revision.py) | 在 `run_revision` 原有工作返回后、`tracking.finish()` 前按 §30.11.2 使用剩余额度。历史结果单列，不追加到决定常规失败的 `results`，不调用会准备和发布的 `_audit_day`。历史校验未通过或取数失败要在本轮摘要和日志明确列为未完成。取消及公共存储、运行签名错误沿用原失败和恢复规则，不能据此宣称本轮成功。 |
| [单日读取与比较](../../orchestrator/src/orchestrator/defs/bootstrap/adj_factor_history_refresh.py)及[差异分类](../../orchestrator/src/orchestrator/defs/adj_factor_revision.py) | 复用实际分页、检查和临时表，下述顺序内串行处理。禁止进入 `prepare_history_refresh`、候选生成、替换、独立发布复验或手工决定流程。不调用常规 `record`、`_apply` 清除旧事项。 |
| 日报、[通知恢复](../../orchestrator/src/orchestrator/maintenance/audit_notification_revision.py)和 Wealth | 历史项不进入常规 `days`、`plans`、`plan_checks`、`coverage`、`pending`、`retained` 或 `registered_through`，不抵漏跑、不清除通知。正常复查仍按原日期独立登记和结案。原日报、Wealth 接口及页面、飞书、股票周线和月线均无需修改。 |

**单日顺序。**

1. 核实目标动态分区已登记且允许处理、Raw 和 Silver 当日股票复权因子文件存在。用 `_identity` 记录两层和股票生命周期文件身份。沿用 `_prepare_day` 对现有文件的前置检查，空文件、日期错位、重复键或非法复权因子均不得算作已比较。文件问题单列，不创建分区或补数据。
2. 用原 `source_pages` 按 T 取 `ts_code,trade_date,adj_factor`，经共享计数器和 `_read_day_source` 校验偏移、结束页、非空、字段、日期、代码唯一及有限正值。用 `compare_source` 按同日同股核对两层，再用 `classify_revision` 分开数值差异、缺键、身份或生命周期冲突、源端未返回。需要时只查当日停复牌文件，缺文件不推断正常交易。仍缺源值的原核定保留、后来重新返回和新缺失分别列出，均不改原决定。
3. 按 `observation` 保存实际响应时间、行数、页偏移和按股票代码排序的数值摘要。用 `write_differences` 留存有差异的同股旧值、源值和原因。复核比较所用文件身份，发生变化则本次不能确认。只在 `/Volumes/datasource/data_lake_staging/adj_factor/revision_audit/<run_id>/older_review/<T>/` 留存本次证据，按原检查点写法先写明细再写带摘要的回执。回执绑定范围摘要、D、T、运行、输入身份、实际请求数、比较结果及明细摘要。逐日释放源行和代码集合。正式 Lake、Prod、原历史发布目录均无新增写入。
4. 比较完整与存在差异分开记录。只有完整比较且回执可验证的日期计入已查。发现差异保留明细交管理员复核，不能称为修正成功，也不因此每天重取同一天。未完成项列明原因，下次合格的定时运行继续处理。

**如何认定晚于 T+14 的变化。** 11 月的 21 个开市日中，前 16 个交易日的 T+14 早于首次交接。只有 11 月 24、25、26、27、30 日对应 12 月 14 至 18 日的五次计划，目前仅 §30.9 有交接实证。按这些计划日定向核实已确认的运行、原计划绑定、回执和实际取数时点。不能从最新 `coverage` 倒推历史，`_calendar` 在登记推进时会移除旧引用。可以用已核实的当时源明细，或用同日文件的全套代码、数值重算并匹配当时源摘要后还原当时各股数值。若只有两份不相同的整日摘要，不能判断哪只股票改过。缺依据、迟到补查、缺键、保留项分开报告，只把两次均有同股合法源值、前次确属 T+14 且后次值不同的计为已证实的后续变化。公布可对照的股票日期数及变动数，不将全月用作该比例的分母。

#### 30.11.4 中断、恢复和开销

- 正常合并仍使用上次已确认的 DG 摘要及其后未合并的运行。手工处理、常规失败或无新增目标时原样传递已确认进度，不能因该次不选历史日就清空清单。已确认范围内缺回执、引用不符或签名冲突时不得重新初始化该月或跳过问题日。只影响历史证据时暂停该项，记录原因。原公共证据无法确认时按 §30.7 处理。
- 每个历史日、每次翻页及确认回执前检查取消。对 `_recover` 找到的未合并运行独立核对历史范围与逐日回执。完整且匹配的只合并一次，已有明细但无完整回执的仍未完成。中断在收到响应与持久化之间，可能重取一次或多次，按实际请求计。重取不得拼接旧页。历史核对中断时，原常规回执仍走 §30.7 恢复，不能拿历史结果补常规证据。
- 暂停或结束首批时只停止领取历史日期，保留已确认记录及剩余清单。原定时复查继续。未完成日期数必须由批准清单减去有效日期集合得出，不能使用最后一个处理日期推算。

| 阶段 | 额外开销和核算方式 |
|---|---|
| 规划 | 本次单次日历查询含取回 242 行约 1.28 毫秒，4 组排期回放合计约 0.33 毫秒。11 月分区查询取回 21 个键约 2.51 毫秒，均不含建立连接。正式规划只读所需的日历区间和尚未完成的当月清单，不按股票查询 DG。 |
| 正常取数 | 每个成功的非空日有 R 行，页长 6,000，完整取数为 `向下取整(R / 6000) + 1` 次，含整页后的末页。无中断且均为单页时首批额外 21 次，涉及 42 份不同的股票复权因子文件，另读日历、生命周期及必要的同日停复牌文件。每轮至多多查 2 日即 4 份不同目标文件，正式运行所有请求合计最多 6 次、累计返回至多 36,000 行。不能把不同文件数当作实际扫描次数或字节数。 |
| 原有实测 | §29.5 首次 17 页、94,965 行，13 个改值日独立复验 13 页、72,631 行，累计 30 页、167,596 行，含重复核对。其余 4 日未另取第二次。准备约 4.14 秒，13 次复验取源累计约 2.14 秒。§30.9 两个常规日整轮约 2.37 秒。只作既往样本，不据此承诺新增工作耗时。 |
| 恢复 | 有 K 次未合并运行，沿原引用读取 K 份执行范围，额外至多检查 2K 份历史回执及其引用的明细。已确认回执合并不请求源，未完成的按日重新计算页数，每次定时运行仍受 6 次限制。失败次数未知，跨轮总请求数不设虚构上限。 |
| 首批验收 | 读获准清单和最终摘要，逐一核对 21 个日期引用的执行范围、回执与明细，按运行去重。对照 5 个原计划日的有效引用，仅在需要重算摘要时读对应日期的股票复权因子文件。核对运行请求统计需按实际参与运行数累计，包含失败、取消和未完成批次，无法还原的请求单列。验收不另取源。 |

#### 30.11.5 开发、隔离验收与首批验收

下表为已确认的实施顺序。步骤 1 只在原执行范围中单列历史日期选择结果，记录日历依据和未分配原因。用已确认进度作为选日输入，在常规工作结束后按实际结果及剩余额度逐日判断能否开始，使用隔离替代源验证分页。正式配置仍关闭。新增历史日期的真实比较、逐日回执与中断合并分别在步骤 2、3 完成。先补反例并验证原实现的实际行为，再实施各步。沿用 §30.7 的隔离实例、临时文件和替代源，预期值用独立的日期清单、逐页调用清单和可手算的股票样本。

| 步骤 | 代码和测试 | 验收条件 |
|---|---|---|
| 1 日期和上限 | 计划模块、`begin` 和 `pages`，扩充 [test_adj_factor_revision_schedule.py](../../orchestrator/tests/test_adj_factor_revision_schedule.py) | 默认关闭时逐项与 §30.10 相同。获准时 1 月 4 日先完成 12 月 31 日和 14 日，再核对 11 月 2、3 日。覆盖恰到 T+14、休市、日历缺失及正常更新、月初漏跑、续办占位、目标重叠、额度为 0 或 1、满页与空末页、跨月顺延及查完即停。验证不出现第 7 次调用。 |
| 2 只读比较 | 作业与单日比较，扩充 [test_adj_factor_revision.py](../../orchestrator/tests/test_adj_factor_revision.py) 和 [test_adj_factor_revision_tracking.py](../../orchestrator/tests/test_adj_factor_revision_tracking.py) | 覆盖同值、改值、源端缺失和恢复、退市和全日停牌、身份冲突、缺层、空日、非法值、输入换版、请求失败。检查实际调用、逐股明细和两层文件前后摘要，历史分支不准备、不发布。另设常规改值样本，仍按原规则修正和复验。 |
| 3 恢复与消费者 | 跟踪与合并、[日报测试](../../orchestrator/tests/test_daily_data_audit_adj_factor_revision.py)、[通知测试](../../orchestrator/tests/test_daily_data_audit_notifications.py) | 覆盖取数前、分页中、写回执前后、输出前中断，重复合并、回执损坏、中间插入手工决定、旧档和停用。逐项比较常规计划、待办、保留、漏跑和恢复结果。历史项不能遮掉两条有效证明，或使未完成的常规日期得到恢复。 |
| 4 验收 | 用正式结构的有界只读样本验证文件和已有回执，用隔离实例测正常、繁忙、中断恢复及终验 | 分别记录耗时、内存峰值、暂存字节、请求与实际返回行数、DG 查询和事件大小。与相同输入且关闭历史核对的运行对照，确认无额外调度和正式写入。替代源不能证明真实配额和检出率。 |

**正式执行条件。** 首批启用已获确认。启用前仍须核实 §30.10 实际运行、原日历及分区和可用请求证据。首批结束按 21 个日期逐一对账，列出完整比较、未完成、各类差异、可配对数与已证实的后续变化，给出追加请求和耗时。未完成数为零才可认定首批核对完成。无配对时结论为证据不足。是否扩大月份、是否自动修正分别评审，不从首批结果直接触发。

<a id="adj-revision-older-step1"></a>

#### 30.11.6 步骤 1 日期和请求上限（2026-12-14）

**已实现的范围。** CodeGraph 的 `codegraph_explore`、`codegraph_impact` 与当前调用核对覆盖计划、跟踪、复查作业、日报和测试。沿用[定时入口](../../orchestrator/src/orchestrator/defs/schedules/adj_factor_revision.py)、[既有请求计数](../../orchestrator/src/orchestrator/defs/adj_factor_revision_tracking.py)和[隔离调度测试方式](https://dagster.io/docs/guides/automate/schedules/testing-schedules)。本机项目使用 Dagster 1.13.26。没有新增调度、请求入口、资源、资产、检查、分区或回填，未重载 DG。正式配置 `OLDER_REVIEW_START = None`，不会因日历走到 1 月就自行启动。

| 约束 | 实现和验证 |
|---|---|
| 选日范围和入口 | [计划模块](../../orchestrator/src/orchestrator/defs/adj_factor_revision_planning.py)的 `plan_older_review` 只接受原调度的新常规登记。首批月份固定为 2026-11。复用原日历连续性校验，按计划月以前的开市日数判断是否严格超过 T+14。验证交接、手工、重复计划不领取，月初错过仍按月初判断，日历缺失、重复、标记不明只暂停受影响的历史安排。 |
| 数量和进度 | `RevisionTracking.begin` 在签名前单列 `older_review`，保留原目标。已有工作、原待办和本轮刚登记的漏查日期都不能重复选。原保留决定不占名额。摘要引用首次确定范围的执行记录，手工和重复运行传递原进度，选中不计完成。验证续办占位、保留、月末缺口、跨月顺延、日历正常更新、范围变动和完成后不再安排。 |
| 请求上限 | `older_review_dates` 要求常规目标回执齐备且没有阻塞、未完成或失败步骤，每个历史日期开始前检查剩余次数。原 `pages` 在每次翻页前扣减。隔离源覆盖剩余 0 次、1 次、满页后空末页及第 6 次满页，未发生第 7 次调用。步骤 1 仅在测试中消费这些日期，生产作业接入只读比较属于步骤 2。 |

**正式日历只读回放。** 用 §30.11.2 的编码方法核对 2026-11-01 至 2027-01-31 共 92 个自然日，SHA-256 为 `ccef205e73f9ea548d246b0a53c88d018727106800788c322dc6dc7efdbfd3a7`。仅在核验进程内模拟 1 月 4 日生效、上次已登记至 12 月 31 日、无待办和每日按计划完成。逐日调用实际 `revision_targets`、`plan_revision` 和历史选日函数。1 月 4 日常规为 12 月 31、14 日，另外选 11 月 2、3 日。1 月 5 日另选 11 月 4 日，1 月 29 日另选 11 月 30 日。共 40 个常规目标，21 个历史日期与日历逐项相同，后续不再领取。已完成日期集合为模拟输入，未请求 Tushare 或产生真实历史比较回执。

**额外开销。** 关闭、非新增计划和已完成时，历史选择不查日历。此次回放每次选择用现有禁用临时落盘的连接对同一份 Silver 交易日历做 1 次有界查询，每次返回 92 行。20 次历史选择累计 212.847 毫秒，单次 7.698 至 31.443 毫秒，包含连接和查询，不计常规计划、取源和作业排队。上次摘要引用模拟为空时，历史选择结果单独按紧凑 JSON 编码为 534 至 548 字节，不代表正式事件大小。恢复和整批验收仍按 §30.11.4 分阶段实测。

**隔离回归和限制。** 用项目现有虚拟环境，清除测试进程的正式实例路径和源令牌，采用临时 DG 实例、临时 Lake 和替代源。开发前直接核对签名执行范围，模拟已生效时原实现缺少 `older_review`，默认关闭的行为符合预期。开发后结果如下，各组包含重复用例，不能相加。

- 当前工作区[调度测试](../../orchestrator/tests/test_adj_factor_revision_schedule.py) 26 项通过，13.22 秒，10 条警告。其中包括 11 月日历缺 1 天时，1 月 4 日原两项仍正常完成。复查计划、跟踪、交接、决定、日报和通知等 7 份测试共 239 项通过，98.85 秒，15 条警告。
- 当前工作区另有未提交的股票生命周期发布调整，删除了 `assets/stock_lifecycle.py` 的 `_replace_parquet_from_query`。原 `test_adj_factor_revision_lifecycle.py` 仍导入它，`test_adj_factor_revision_acceptance.py` 又引用前者，导致两份测试无法收集。本步未改动该发布流程和这两份测试，当前工作区的整组回归尚未通过。
- 在临时目录导出 `fa57b84fe` 的 orchestrator 源码、测试和项目配置，仅覆盖本步的计划、跟踪和调度测试三份文件，逐份核对与当前工作区内容相同。以该版本运行 `tests/test_adj_factor_*.py`、`tests/test_daily_data_audit_adj_factor_revision.py`、`tests/test_daily_data_audit_notifications.py`，395 项和 18 个子测试通过，133.53 秒，320 条警告。该结果不覆盖上述并行改动。该次手动指定了 `PYTHONPATH`，整组验收依据已撤回，见 [§30.11.8 更正及复测](#adj-revision-older-step3)。
- 修改的 3 份 Python 文件通过 Ruff 默认规则，orchestrator 全项目通过 E9、F63、F7、F82 静态检查。步骤 1 不写正式 Lake 或正式 DG，不接入历史日取源，不发送通知。步骤 2、3、4 尚未实施。

<a id="adj-revision-older-step2"></a>

#### 30.11.7 步骤 2 历史日期只读比较（2026-12-14）

**执行边界。** 按 §30.11.2 至 §30.11.5 实现已选历史日的完整比较。CodeGraph 的 `codegraph_explore`、`codegraph_impact` 和当前实现核对表明，`_audit_day` 会准备并发布，`_recheck` 又要求已有发布回执，均不能直接用于首次只读比较。历史维护的 `_implementation` 还绑定了历史维护和差异分类模块的文件摘要。本步在 `defs/adj_factor_revision_older.py` 组合既有校验、分页、临时表和差异输出，不修改这两份被绑定的文件。在 `defs/ops/adj_factor_revision.py` 接入，只消费 `older_review_dates` 放行的日期。沿用原调度、实例、存储、请求和停止规则。未合并运行的补合并及消费者专项回归在步骤 3 实施，五个 T+14 计划日的逐一对照在步骤 4 验收。本步只报告当次观察，不能由文件不同判定源端在 T+14 之后改过值。

**记录和失败处理。** 复用 §30.11.3 的目录和回执规则。按日检查分区、两层股票复权因子文件和股票生命周期。按日期和股票代码分类，先前保留但源端恢复到同值的股票也要有记录。原保留来自已验收历史差异或常规复查的已核定明细，只读并核对引用。源端仍缺失、已重新返回和本次另有缺失分别记录，停复牌按同日事实保留。历史日验证或取数失败、翻页用尽额度只记录未完成，不影响常规结论。公共存储或签名错误、取消沿原规则中断。确认前核对输入身份和明细摘要，单日完成后释放响应和代码集合。完整回执只计一次，不完整的下一轮从第一页重新读取。

**开销和验收。** 沿用 §30.11.4 的预算。每个放行日只取一套分页，复用同一天的连接和临时表。每个已尝试日期至多新增一份回执和一份有差异时的明细，单轮最多两日。按 §30.11.5 步骤 2 覆盖正反例，同时对照原调度测试的计划顺序、独立日期与请求统计。用临时 DG、合成文件和替代源核验，正式文件仅限另行只读检查合同及有界样本。

**实现与核对。** [复查作业](../../orchestrator/src/orchestrator/defs/ops/adj_factor_revision.py)在常规工作结束后调用[历史比较](../../orchestrator/src/orchestrator/defs/adj_factor_revision_older.py)，使用同一分区查询和逐页计数。按原文件校验区分输入不合格与可核对的缺键，缺键不补行。复用 `compare_source`、`classify_revision`、`observation` 和 `write_differences`。明细中原有的 `raw_action`、`silver_action` 表示按常规规则可采取的动作，历史分支没有执行这些动作。单日回执保留输入身份、取数和分类证据，先写差异明细，再写回执并读回核对。原范围只通过 `older_review` 引用已查日和未完成日。只保存摘要、计数和原因到 DG，股票明细留在该次暂存目录。已完整比较不等于已修正。

**只读样本。** 另按代码查询 2026-11-20 的 Raw、Silver 股票复权因子各 2 行，`300750.SZ` 和 `600185.SH` 分别为 1.9568 和 7.304，两层相同。Raw 的日期为字符串 `20261120`，Silver 为日期，复权因子均为双精度。股票生命周期两行均为上市，停复牌文件中 `600185.SH` 有一条 S 且时段为空。该样本只验证输入字段、类型和同日含义，没有将正式文件接入测试，也不证明最新源值。

**隔离证据。** 接入前 3 个作业反例均只请求了常规日期，没有请求已选历史日。接入后，同值、常规与历史同时有改值、历史取源失败后继续三组均按预期执行。另发现初版对读取异常的捕获范围包括取消状态查询，注入 DG 状态查询错误时错误未传出。现限定仅在读取源分页时处理提供方异常，DG 状态错误、取消和存储错误继续传出。保留记录核对中，原 10 项有 9 项仍未返回、1 项按原值重新返回，另有 1 项新缺失。原决定及常规待办均未改动。停牌和当日复牌可同时出现，未据此另作保留决定。

| 2027 年 1 月隔离作业 | 历史日的替代源调用 | 观察结果 |
|---|---:|---|
| 4 日，两个历史日同值 | 2 | 11 月 2、3 日各 1 页，仅写两份回执。 |
| 4 日，常规和历史都不同 | 2 | 12 月 31 日按常规修正并独立复验，12 月 14 日按常规核对。两个历史日各有一股值不同，两层共 4 份原文件身份和值均不变，历史日没有准备候选。 |
| 4 日首次取源失败、5 日继续 | 2 + 2 | 11 月 2 日失败，3 日完成。5 日重查 2 日并推进 4 日，3 日的回执引用保持不变。验证的是已有摘要的接续，未验证进程中断补合并。 |

另从三组运行的暂存目录独立核对 8 份回执的签名、执行范围文件摘要、运行标识、计划日、目标日与两份差异明细的摘要。每个完整源样本 2 行，7 次完整比较单日耗时 23.203 至 41.941 毫秒，另 1 次失败 17.228 毫秒。时间从单日校验前到比较函数返回，含有差异时的明细写入，不含回执写入及读回。单份回执 804 至 1,279 字节，两份明细各 1,551 字节。实测只适用于本次隔离数据，不能外推正式取源耗时或配额。

**测试和边界。** [单日比较](../../orchestrator/tests/test_adj_factor_revision.py)、[逐日回执](../../orchestrator/tests/test_adj_factor_revision_tracking.py)、[定时作业](../../orchestrator/tests/test_adj_factor_revision_schedule.py)的历史复查专项 52 项通过，10.04 秒，8 条警告。覆盖同值、改值、两层缺键、身份及上市日期冲突、源端缺失与恢复、退市和停复牌记录、无分区、缺文件、空文件及空响应、非法值、换版、请求失败、末页额度、回执与明细损坏、公共存储错误和取消。当前工作区另按 §30.11.6 的 7 份测试回归，274 项通过，102.40 秒，15 条警告。

工作区内股票生命周期的并行修改仍使 §30.11.6 的两份旧测试无法导入。在独立临时目录以 `d54c0bff5` 为基线，只加入本步的历史比较、复查作业和上述三份测试，与工作区逐份比对相同。运行股票复权因子全部 `test_adj_factor_*.py` 及日报复查、通知两份测试，430 项和 18 个子测试通过，135.16 秒，320 条警告。各组用例有重叠，不能相加。该结果不代表其他未提交改动也通过整组回归。该次手动指定了 `PYTHONPATH`，整组验收依据已撤回，见 [§30.11.8 更正及复测](#adj-revision-older-step3)。按 orchestrator 项目目录运行的 5 份 Python 文件 Ruff 默认检查和全项目 E9、F63、F7、F82 通过。没有重载或操作正式 DG、写正式 Lake、请求 Tushare 或发送飞书消息。历史复查未开启。

<a id="adj-revision-older-step3"></a>

#### 30.11.8 步骤 3 中断恢复和日报、通知核对（2026-12-14）

**本步执行依据。** 按 §30.11.3 至 §30.11.5，在[跟踪模块](../../orchestrator/src/orchestrator/defs/adj_factor_revision_tracking.py)的 `_recover` 中保留原有常规日期处理。原实现只遍历 `targets`，写好历史回执但尚未输出时，下一轮会漏掉已完成的历史日期。在原有未合并运行链上另按 `older_review.selected` 逐日核实，复用[单日比较](../../orchestrator/src/orchestrator/defs/adj_factor_revision_older.py)写后读回的核验和计数。首份范围即使中断也保留，核对月份、清单、原计划日和上次摘要，禁止把常规日期写进历史进度。按日期保存原运行引用，不累加重放次数。失败回执保留原因，缺完整回执时不认定已查，下一次获准领取后从第一页重取。没有回执不能推断未发请求。

**按证据处理。** 已写回执要核对运行、执行范围文件摘要、计划日、目标日、签名和差异明细。已确认引用记录文件身份，后续按引用检查文件是否仍在。回执引用依赖内容摘要，仅文件时间变化时核对原摘要，内容相同继续使用。差异明细沿用原回执绑定的文件身份及内容摘要。原摘要没有历史项时继续原流程。只影响历史证据的损坏、缺失或错绑，保留原引用和原因，对应日期计入剩余，暂停该日期领取，其他日期和常规工作可继续。整份公共执行范围或摘要损坏仍按 §30.7 失败。手工决定、常规失败、重复运行及停用均不清空进度。不开新配置，不增加正式读写和通知入口。

**开销及验收。** 未合并的 K 次运行仍最多核实 2K 份历史回执及其引用的明细。已确认部分按已有引用核对文件身份，首批上限为 21 个交易日各一份回执及至多一份明细，依据为每日期只保留当前结果。若其中有 M 份回执身份变化但文件仍在，另对这 M 份原回执计算摘要。不扫描目录、事件或股票明细。合并前按每个选中的历史日期检查一次取消，沿用查询当前运行状态的办法，至多另查 2K 次。已确认引用核查不查 DG，恢复过程不请求源。终验和性能对照仍按 §30.11.4、§30.11.5 步骤 4 执行。本步在隔离 DG 中逐个中断，检查实际请求、恢复日期和保留的原回执。核对原日报两条证明、待办、保留和漏跑，通知账本以原计划两日齐备为恢复条件。只使用临时账本和替代发送端。

**测试基线更正。** §30.11.6、§30.11.7 的独立目录整组回归曾手动指定 `PYTHONPATH`，违反项目测试规则，撤回其作为整组验收的依据。当前工作区直接收集时，[生命周期恢复测试](../../orchestrator/tests/test_adj_factor_revision_lifecycle.py)导入的私有函数 `_replace_parquet_from_query` 已随生产者调整移除，连带复权因子验收测试无法收集。只调整临时样本，沿用生产者的 Parquet 写法和同目录整文件替换，保留原内容冲突、身份变化及恢复断言。该样本只验证复权因子对输入换版的行为。整组从 orchestrator 目录直接用项目虚拟环境复测。

**逐项验证。** 按 §30.11.5 使用临时 DG、替代分页源和合成 Lake。CodeGraph 的 `codegraph_explore`、`codegraph_impact` 及直接核对确认，日报的 `_confirmed`、`_read_window`、`_plan_checks` 只需原常规工作和合并记录。通知的 `read_plan_checks`、`_missed_plan` 只按原计划日、目标日和间隔确认补齐。未改变日报、Wealth 或飞书的生产代码和字段。

| 核对事项 | 隔离结果 |
|---|---|
| [中断和合并](../../orchestrator/tests/test_adj_factor_revision_schedule.py) | 最先增加的 12 个用例在修正前有 11 个失败，原手工决定一项通过。修正后，模拟 2027 年 1 月 4 日在取历史源前、翻到第 2 页、写完明细未写回执、写完首份回执、两份回执齐备尚未输出时中断。再在下一次合并后、输出前中断。重复运行原计划均未取源，分别保留 0、0、0、1、2 份历史回执。常规仍只合并 12 月 31 日和 14 日的两份结果。分页中断当天和下次实际请求的偏移依次为 0、2、0。 |
| [排期和剩余日期](../../orchestrator/src/orchestrator/defs/adj_factor_revision_planning.py) | 1 月 5 日常规均为 1 月 4 日和 12 月 15 日。上述前三组另取 11 月 2、3 日，第四组取 3、4 日，第五组只取 4 日。分别剩余 19、19、19、18、18 日。按五组各 5 次运行，独立核对 25 份执行范围签名和中断引用、12 份完整历史回执的签名及归属、5 份被引用的差异明细摘要。各回执记录 1 次请求、2 行。中断后未写回执的请求另看替代源调用，未计入上述回执数量。 |
| 证据损坏和手工处理 | 未合并回执签名损坏、错日、签名正确但执行范围摘要错绑、明细损坏，以及已确认回执缺失、改写或明细损坏，均只暂停 11 月 2 日，3 日不重复取数，4、5 日继续。另测仅改变回执时间，原先会误将 2 日计入剩余，按原内容摘要复核后仍认定已查。停用后保留原失败和成功引用。手工核定保留不取源，常规取源失败时不开始新的历史比较。 |
| [日报](../../orchestrator/tests/test_daily_data_audit_adj_factor_revision.py) | 关闭、开启、中断补合并三组都保留 1 月 4 日原计划两条证明，以及 12 月 14 日同时满足 12 月 15 日计划的一条证明。模拟跳过 12 月 15 至 31 日的 13 个计划日，按 26 个原目标扣除已补的 12 月 14 日，三组保留相同的 25 个待办日期、两日核定保留及登记进度。11 月 2 日发现改值，3 日取源失败，都未产生常规异常或补查证明。 |
| [飞书隔离回放](../../orchestrator/tests/test_daily_data_audit_notifications.py) | 1 月 4 日漏跑。5 日常规两日和历史两日均完成，原漏跑仍未恢复。6 日另补 12 月 31 日，账本只确认一日。7 日再补 12 月 14 日，同一事项才恢复，重复读取未再投递。恢复卡业务日为 1 月 7 日，正文保留原计划日 1 月 4 日及两个原交易日。使用临时 SQLite 和替代发送函数。 |

**回归结论。** 从 `lake_console/orchestrator` 使用项目 `.venv/bin/python -B -m pytest`，未指定 `PYTHONPATH`。已核实项目包从当前工作区 `src/orchestrator` 导入。20 份 `test_adj_factor_*.py`、日报复查和通知两份测试共 449 项及 18 个子测试通过，151.30 秒，320 条警告。将通知用例改为连续四个业务日后，另从当前工作区重跑日报复查和通知两份测试，96 项通过，38.07 秒，13 条警告。两组有重叠，不合计。8 份修改的 Python 文件通过 Ruff 默认检查，项目 `src` 和 `tests` 通过 E9、F63、F7、F82 检查。

**本步边界。** 仅验证隔离恢复及原有消费者。未重载正式 DG，未向 Tushare 取数，未写正式 Lake 或正式通知账本，未向飞书发消息。历史复查生效日仍未设置。正式结构有界样本、性能对照及首批终验开销在步骤 4 核对，正式启用另行确认。

<a id="adj-revision-older-step4"></a>

#### 30.11.9 步骤 4 整体验收及性能验证（2026-12-14）

**范围。** 按 §30.11.1 至 §30.11.5 核验正式样本、隔离整轮及终验开销。正式只读按 §30.9 的交接编号查一次原步骤输出，按 12 月 14 至 18 日核对已有作业。对照同一执行范围、两份回执和结果，按 11 月 24 日与 12 月 11 日的原目标分别重算两层数值摘要。按上交所 11 月至次年 1 月日历核对 11 月分区键和两层文件属性，检查首日 11 月 2 日文件结构。日期以北京时间为准。仅读这些指定日期，不运行正式作业，不调用正式源，不把正式文件、实例或令牌接到测试。未到期和无交接依据的日期分别列出。正式首批的源值变化、实际配额和检出率均不能用回放代替。

**核对路径。** 沿用 §30.7.11、§30.11.6 至 §30.11.8 的测试入口，使用[交接样本](../../orchestrator/tests/test_adj_factor_revision_handoff.py)、[隔离实例和替代源](../../orchestrator/tests/test_adj_factor_revision_tracking.py)、[原调度和日期样本](../../orchestrator/tests/test_adj_factor_revision_schedule.py)。从 12 月 14 日首次交接按原日历执行，保存 12 月 14 至 18 日各自的计划及 T+14 回执。1 月 4 日起只在隔离进程模拟获准，逐个开市日运行至 1 月末，下一次新计划验证查完即停。另在[验收测试](../../orchestrator/tests/test_adj_factor_revision_acceptance.py)固定整月排期、历史差异和五次原计划的回归。核对普通日、原工作用尽额度、历史回执落盘后输出前中断、补合并、月末和独立终验。中断沿原引用继续，独立验收中断可由原摘要和引用重读，最坏重复一次同范围读回，不取源或修改进度。

**测量办法。** 对相同输入分进程测关闭和开启。沿用 §30.7.11 的每日期 5,588 行合成样本，按页长 6,000 行验证满页和空末页。初次构造的股票生命周期中 6,000 只均已上市，5,588 行输入按现行 Silver 覆盖规则正确报缺 412 只。撤回该组测量，按模拟 1 月 5 日新上市 412 只调整，此日前每天 5,588 只，自该日起每天 6,000 只。1 月 6 日两个常规目标各改一只并复验，1 月 5 日两轮各用两页，12 月 16 日两轮各用一页，恰用完六次。普通、新增及重试均按单次最多 4 日、6 次请求检查。按阶段记录作业耗时、进程峰值常驻内存、暂存文件长度净增、请求和返回行数、运行和事件查询、取消检查、分区核实、事件及摘要字节。两组均逐日核对常规目标、调用和文件变化。另在两种配置各回放一次，按性能治理 §10 记录 DuckDB 的执行次数、引用 Parquet 的 SQL 次数和路径，计数轮不计入耗时样本。终验由最后的摘要直接定位 21 份历史回执和关联明细，按运行去重读执行范围，核实有依据的 5 份 T+14 回执。如需复原数值，仅按这 5 日重算。用同日同股的独立样本检验早期文件差异不能计作晚于 T+14 的变化。临时测量程序和输出只在本任务临时目录内，清理前将结论落回本节。无额外耗时合格线，按 §30.11.4 的范围、请求、可恢复性和读写边界验收。

**正式有界只读核对。** 2026 年 12 月 14 日按 §30.9 的运行编号和作业名核对本机 DG。使用 PostgreSQL 只读事务，限定北京时间 12 月 14 至 18 日的提交窗口，截至核验只见 14 日交接这一次成功运行。仅读取该运行复查步骤的原始输出一条。按原始 JSON 复核摘要签名、执行范围文件摘要与签名、常规目标、两份逐日回执和两份结果。登记到 12 月 14 日，未结 0 项。没有运行正式 Dagster 命令或初始化正式实例。

- 上交所 2026 年 11 月至 2027 年 1 月 92 个日历日连续，日历摘要与 §30.11.6 相同。11 月开市日和 DG 当月动态分区 21 个键完全相符。指定路径两层各 21 份文件，Raw 为 673,252 字节，Silver 为 672,748 字节。只读取这 42 份文件的属性，下面另取三个指定交易日的内容。
- 11 月 2 日、11 月 24 日、12 月 11 日两层分别为 5,581、5,586、5,590 行。Raw 日期为紧凑日期字符串，Silver 为日期，代码唯一、日期正确、数值为有限正数。两层按同日代码及数值分别计算的摘要逐日相同。11 月 2 日没有交接后的 T+14 记录，只能确认两层一致。
- 11 月 24 日的两层数值摘要都匹配 12 月 14 日北京时间 00:14:18.558998 的源响应，间隔 14。12 月 11 日匹配同日 00:14:17.929191 的源响应，间隔 1。11 月 25、26、27、30 日分别要等 12 月 15、16、17、18 日的计划，核验时均未到期。当前只有 11 月 24 日有已核实的前次 T+14 依据，也还没有首批后次观察。不能据此报告未发生晚修订。

**隔离验收环境。** 参照 [Dagster 作业执行文档](https://github.com/dagster-io/dagster/blob/master/docs/sphinx/sections/api/dagster/execution.rst)及本机实现，从 orchestrator 项目虚拟环境运行 Dagster 1.13.26 和 DuckDB 1.5.2。CodeGraph 的 `codegraph_explore`、`codegraph_impact` 未显示完整的装配和测试关系，另沿作业入口、跟踪、计划、分页和测试实例核实。项目测试沿用既有隔离实例、临时 Lake、替代源、模拟业务时钟和原定时标签。运行时仍走原作业、校验、回执、合并和事件读取。未新增正式入口或定时项。测试的手工提交行为不证明正式队列耗时。

每组用相同的合成交易日历和两层文件，逐份对照输入摘要。先通过 12 月 14 日交接及至 31 日的 14 次常规运行建立已确认进度。1 月 20 个开市日运行 20 次，另有 1 次中断后的同日重试。2 月 1 日再查 1 次。每个进程共 36 次调用，独立读回 70 份常规回执，实际更改均为 12 月 16 日、1 月 5 日的 Raw 和 Silver 共 4 个隔离文件。两种配置的常规请求顺序、目标、结果及文件变化相同，11 月文件均未变。首批日期全部领完，2 月 1 日保留进度，未再领取历史日期。

- 1 月 4 日正常完成 11 月 2、3 日。5 日比较 11 月 4 日后、输出前中断，恢复时只合并一次，未重取源。6 日原工作用满 6 次，预留的 11 月 5 日未查，7 日接着核对 11 月 5、6 日。此后至月末逐日核对剩余日期，最终 21 个交易日各一份有效回执。未发出第 7 次请求。
- 终验直接从 1 月 29 日的隔离摘要和已知 5 次原计划运行取得 6 条输出，按运行去重核实 19 份历史执行范围、5 份原计划执行范围，21 份历史回执、5 份 T+14 回执及两份差异明细。原计划绑定及取源时点均符合约定。只对有依据的 5 天读取隔离 Silver，同日整套数值重算并匹配前次摘要，再按后次明细重算并匹配后次摘要。共能对照 5 × 5,588 = 27,940 个股票与日期组合。隔离样本中 11 月 2 日的 5,402 个改值无 T+14 前次依据，11 月 24 日有 1 个可以证实的后续改值。两者未混计。该结果只检验计算方法，不能用作真实修订率。
- 月末独立读回不发请求、不写暂存。只核对既有摘要、回执、明细与 5 份用于还原前次值的文件，不按股查询 DG。关闭组不存在历史批次，终验只读取常规月末摘要，未把关闭组的耗时当作历史验收耗时。

**性能实测。** 首次对照中关闭组繁忙日耗时 1.7186 秒，另两组相同输入耗时 0.4521、0.4374 秒。为避免单次波动误导判断，合计运行三组，每组两种配置分进程串行，顺序依次为先开、先关、先开。以下每格为关闭 / 开启，分别取各组三次实测的中位数。合计行先在各进程求合计再取中位数。内存按 macOS 进程至该阶段累计常驻内存峰值，含输入和环境，不能按行相加。作业耗时从调用至返回，含作业内查询计量，不含准备、外部盘点及另取本次输出的时间。终验单独计时。暂存用阶段前后文件长度之差，不含隔离 Lake、实例和测量输出，也不代表瞬时磁盘峰值。请求和返回行数含常规复验及空末页，返回行数不代表不同股票数。

| 业务阶段 | 耗时（秒） | 进程峰值（字节） | 暂存净增（字节） | 源请求（次） | 实际返回（行） |
|---|---:|---:|---:|---:|---:|
| 1 月 4 日正常 | 0.3466 / 0.4688 | 432,160,768 / 406,110,208 | 14,821 / 23,456 | 2 / 4 | 11,176 / 22,352 |
| 1 月 5 日输出前中断 | 0.2871 / 0.3487 | 432,357,376 / 406,110,208 | 14,821 / 16,578 | 2 / 3 | 11,176 / 16,764 |
| 同日补合并 | 0.0302 / 0.0338 | 432,357,376 / 406,110,208 | 831 / 831 | 0 / 0 | 0 / 0 |
| 1 月 6 日用满额度 | 0.4521 / 0.4690 | 435,978,240 / 406,110,208 | 856,082 / 856,797 | 6 / 6 | 23,176 / 23,176 |
| 1 月 7 日顺延补查 | 0.2986 / 0.3989 | 435,978,240 / 406,110,208 | 15,040 / 17,855 | 3 / 5 | 11,588 / 22,764 |
| 其余 15 日合计 | 4.7647 / 5.6713 | 435,978,240 / 423,411,712 | 226,466 / 254,896 | 49 / 64 | 175,468 / 259,288 |
| 1 月 29 日月末 | 0.3140 / 0.3642 | 435,978,240 / 423,411,712 | 15,259 / 17,015 | 4 / 5 | 12,000 / 17,588 |
| 1 月合计 | 7.2173 / 7.9099 | 435,978,240 / 423,411,712 | 1,143,320 / 1,187,429 | 66 / 87 | 244,584 / 361,932 |
| 2 月 1 日查完停领 | 0.2901 / 0.3077 | 435,978,240 / 423,411,712 | 15,259 / 15,257 | 4 / 4 | 12,000 / 12,000 |
| 独立终验 | 0.0013 / 0.0515 | 435,978,240 / 423,411,712 | 0 / 0 | 0 / 0 | 0 / 0 |

下表计数限定在复查代码和独立终验发起的实例读取。运行列表为 `get_run_records`，事件为 `get_records_for_run`，本次每次取回一条。取消检查和分区核实分别统计 `get_run_by_id` 和 `has_dynamic_partition`。读回字节按返回的事件记录重新序列化计算。输出字节单独读取本次步骤的输出或失败事件并同法计算。摘要用紧凑 JSON 的 UTF-8 字节，中断时无摘要。计数不等于数据库底层 SQL 次数、物理网络流量或实际存储增量。

| 业务阶段 | 运行列表（次） | 事件（次） | 取消检查（次） | 分区核实（次） | 读回事件（字节） | 输出或失败事件（字节） | 摘要（字节） |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 月 4 日正常 | 4 / 4 | 2 / 2 | 16 / 24 | 2 / 4 | 13,950 / 13,948 | 6,974 / 8,892 | 1,981 / 3,767 |
| 1 月 5 日输出前中断 | 2 / 2 | 1 / 1 | 16 / 20 | 2 / 3 | 6,974 / 8,892 | 6,355 / 6,356 | 0 / 0 |
| 同日补合并 | 4 / 4 | 3 / 3 | 2 / 3 | 0 / 0 | 20,303 / 24,140 | 4,303 / 6,626 | 2,040 / 4,202 |
| 1 月 6 日用满额度 | 4 / 4 | 2 / 2 | 20 / 20 | 2 / 2 | 8,606 / 13,252 | 8,662 / 11,016 | 1,961 / 4,154 |
| 1 月 7 日顺延补查 | 4 / 4 | 2 / 2 | 17 / 25 | 2 / 4 | 17,324 / 22,032 | 7,047 / 10,178 | 1,981 / 4,895 |
| 其余 15 日合计 | 60 / 60 | 30 / 30 | 259 / 319 | 30 / 45 | 211,854 / 391,588 | 106,000 / 202,084 | 29,715 / 119,158 |
| 1 月 29 日月末 | 4 / 4 | 2 / 2 | 18 / 22 | 2 / 3 | 14,240 / 32,932 | 7,120 / 16,872 | 1,981 / 11,056 |
| 1 月合计 | 82 / 82 | 42 / 42 | 348 / 433 | 40 / 61 | 293,254 / 506,790 | 146,463 / 262,027 | 39,659 / 147,234 |
| 2 月 1 日查完停领 | 4 / 4 | 2 / 2 | 18 / 18 | 2 / 2 | 14,240 / 33,744 | 7,120 / 16,873 | 1,981 / 11,056 |
| 独立终验 | 0 / 0 | 1 / 6 | 0 / 0 | 0 / 0 | 7,120 / 51,544 | 0 / 0 | 0 / 0 |

**性能判断。** 三组 1 月作业累计耗时分别为 7.21726 / 8.11863、7.28656 / 7.90992、6.48043 / 7.69225 秒。逐组相减多 0.90137、0.62335、1.21181 秒，中位数 0.90137 秒。1 月增加 21 次请求、117,348 行，正好是 21 天各 5,588 行。单次最高 6 次请求、23,176 行，未超 §30.11.4 的 6 次、36,000 行。每组 1 月运行列表和事件读取次数都不变，取消检查增加 85 次，分区核实增加 21 次。暂存分别多 44,105、44,108、44,109 字节。历史回执和明细本身合计 29,805 至 29,809 字节，其余差额包括执行范围增长和其他文件长度波动。月末后已完成清单继续随摘要传递，单次摘要实测最大 11,058 字节。历史终验三次为 0.04926、0.05153、0.05297 秒。进程峰值有波动，不能从开启组测值较低推断历史核对能降低内存。计时未包含真实源响应等待或正式 DG 的数据库开销。

**DuckDB 读取核对。** 两种配置分别按相同场景再次执行，逐次计数 DuckDB 连接的 `execute`，包括连接设置核验。第二列计所有调用，第三列只计含 `read_parquet` 的调用，第四列按该阶段这些语句及参数中的文件路径去重。单条 SQL 可以引用多个文件，检查和比较也会重复读同一日期。计数不代表执行计划中的扫描算子数，也不推算磁盘读写量。独立计数轮未计入上面三组耗时。

| 阶段 | SQL 执行（次） | 含 Parquet 读取（次） | 不同 Parquet 路径（个） |
|---|---:|---:|---:|
| 正常 | 74 / 110 | 48 / 63 | 6 / 10 |
| 输出前中断 | 74 / 93 | 48 / 56 | 6 / 8 |
| 同日补合并 | 3 / 3 | 1 / 1 | 1 / 1 |
| 用满额度 | 106 / 109 | 54 / 55 | 14 / 14 |
| 顺延补查 | 74 / 109 | 48 / 63 | 6 / 10 |
| 1 月合计 | 1,515 / 1,915 | 967 / 1,136 | 76 / 120 |
| 查完停领 | 74 / 74 | 48 / 48 | 6 / 6 |
| 独立终验 | 0 / 7 | 0 / 7 | 0 / 7 |

逐项核对 1 月新增的 44 个文件路径，其中 42 个是 21 个历史日的两层股票复权因子文件，另外 2 个是 11 月 19 日和 20 日已有的核定保留明细。历史分支按日期逐日比较，不加载整月股票明细。日历和股票生命周期文件沿用常规工作的路径。补合并的唯一 Parquet 输入是日历，未重新读取源或两层股票复权因子文件。独立终验只读 5 份对应的 Silver 文件和两份差异明细。这里的性能样本为合成代码和取值，原核定保留股票的缺失、重新返回和停复牌判断另由 §30.11.7 专项测试覆盖。

**验收结论。** 步骤 4 的正式有界只读核对、隔离验收和性能对照通过。项目虚拟环境直接运行 `tests/test_adj_factor_*.py`、`tests/test_daily_data_audit_adj_factor_revision.py` 和 `tests/test_daily_data_audit_notifications.py`，共 450 项及 18 个子测试通过，186.36 秒，320 条警告。项目 `src` 和 `tests` 的 Ruff E9、F63、F7、F82 与本步修改的验收测试默认规则均通过。原调度唯一性、休市不提交、原时间和运行键、作业无资产物化或检查事件均有隔离回归。本步只增补测试与原方案、LLD，未改生产代码、资产、资源、检查、分区、调度、回填或 Lake 路径。无新增 sensor、readiness、游标或事件补录，相关专用门禁无新增适用项。

**正式启用前仍需核实。** 按 §30.11.5 等原定时复查实际执行，核实 12 月 15 至 18 日的运行和逐日凭证，复查当时日历、分区与共享请求额度。历史复查生效日仍为 `None`，未重载正式 DG、调用 Tushare、写入正式数据或发送通知。步骤 4 验收时尚待管理员确认，后续决定见 [§30.11.10](#adj-revision-older-activation)。首批真实 21 个日期逐日核对及是否继续扩大范围，均留待实际执行后决定。

<a id="adj-revision-older-activation"></a>

#### 30.11.10 首批启用确认与执行前核对（2026-12-14，待常规复查实际运行）

**决定与范围。** 管理员已确认请求额度够用，同意核验后从 2027 年 1 月 4 日起复查 2026 年 11 月的 21 个交易日。沿用 §30.11.2 至 §30.11.5，只读比较一次，逐日记录，查完即停。后续月份、自动修正历史数据和下游重刷均不在本次确认范围内。

**请求量。** 按 §30.11.2 的日历，假设 1 月 20 个开市日每天运行一次，常规两日各取一页，历史 21 日各取一页，没有额外续办、复验、失败或重跑，预计常规 20 × 2 = 40 次，历史追加 21 次，共 61 次。其中 19 天各 3 次，1 天 4 次。常规与历史共用单次运行的 6 次上限。20 × 6 = 120 次只适用于这 20 次运行，额外运行另计。管理员确认的是额度够用，本次未测账户每分钟剩余额度。

**12 月 14 日预查。** 北京时间 20:08 原调度 `raw_adj_factor_revision_audit_schedule` 只有一份，状态为 `RUNNING`，调度进程心跳正常。§30.9 的交接运行不能代替后续自然触发。按正式上交所日历和原复查作业的日期算法，待核的四轮如下，日期均为 2026 年。

| 北京时间原计划 | T+1 股票复权因子交易日 | T+14 股票复权因子交易日 |
|---|---|---|
| 12 月 15 日 00:14 | 12 月 14 日 | 11 月 25 日 |
| 12 月 16 日 00:14 | 12 月 15 日 | 11 月 26 日 |
| 12 月 17 日 00:14 | 12 月 16 日 | 11 月 27 日 |
| 12 月 18 日 00:14 | 12 月 17 日 | 11 月 30 日 |

- 2026 年 11 月至 2027 年 1 月的 92 个自然日与 §30.11.6 的日历摘要一致。11 月 21 个开市日与已登记分区一致，Raw、Silver 各 21 份股票复权因子文件，大小合计与 §30.11.1 一致。全月只核对文件属性。
- 单独核对首轮两个已登记的交易日。12 月 14 日两层各 5,590 行，11 月 25 日两层各 5,586 行。日期、代码唯一性、有限正数及按股票生命周期检查的覆盖范围通过。统一日期格式后按同日同股比对，两层没有缺键或复权因子值差异。上述结果不能证明与下一次源响应一致。
- 原作业及调度唯一性、调度时间及日历读取、关闭历史复查、仅新定时计划可领取、月份边界和整月完成后停止共 6 项隔离测试通过，用时 12.94 秒。生效日仍为 `None`。未重载 DG、手工提交作业、请求 Tushare、写入正式数据或发送通知。

**实际运行后如何核实。** 按表中原计划日逐一查调度记录、运行键、实际运行和已确认的输出。沿引用核对执行范围、逐日回执及摘要、实际取数时间和请求数。失败或中断时按 §30.11.4 追到后续已合并的凭证，分别列明未运行、仍未完成和迟到补查。按 §30.11.3 核定可用的 T+14 依据，不用调度开关、运行成功或最新汇总代替逐日证据。仍在执行的日期暂不下漏跑结论。复核当时的日历、11 月分区、实际请求消耗和共享额度，核验本身不重新取源。

**启用与停止。** 核实后按 §30.10 的重载流程执行。先把[计划模块](../../orchestrator/src/orchestrator/defs/adj_factor_revision_planning.py)的 `OLDER_REVIEW_START` 设为 `date(2027, 1, 4)`。[调度测试](../../orchestrator/tests/test_adj_factor_revision_schedule.py)的关闭用例显式设为 `None`，首日正例直接使用正式配置，验证生效前不追加，首日照常先查 12 月 31 日和 14 日，余量允许时才查 11 月 2 日和 3 日。通过 §30.11.5 回归后，核实工作区和正式运行状态，重载原代码位置，核对原调度时间、开关、下次计划和其他调度、传感器不变。无需新建调度或手工试跑。若需停止追加，只将生效日恢复为 `None` 并按同一流程核验，保留已有证据，常规复查继续执行。首批完成情况以 §30.11.5 逐日验收为准。

<a id="adj-recovery-20261218"></a>

## 31. 2026-12-18 泓毅股份单键恢复

按 §28.1 原工作目录、正式环境及原发布顺序执行。早盘 Raw 71,740 字节，实际 5,582 行，Silver 失败运行 `8299f8b0-82fd-45e4-8b6d-a8b70cf4cb9d` 未发布。当前生命周期应有 5,583 只，仅缺 `920097.BJ`。已验证当日分区、源值、同设备条件。执行前复核活动任务，先用隔离小样本核对补键、保值、重复执行和冲突拒绝。

使用本次临时目录内的单次调用文件，沿 `bootstrap/adj_factor_history_refresh.py` 的 `_operation` 锁、`_copy_query`、`_check_file`、`_publish_state` 和 `_publish_layer` 发布。操作标识 `433181c6-e504-4297-af35-5731f7bf9ca6`。绑定原文件身份与摘要、生命周期版本和单股单日真实值。仅一次生成 5,582 + 1 行 Raw 候选，双向差集必须只新增该键且值为 1.0，原有值不动，投影应无缺失。只写正式 staging，验收后同设备原子替换一份 Raw，读回一份并保存状态。中断按相同标识和摘要核对已完成步骤，变化或冲突即停止，不重复插入。

按 §28.1 仅运行 Raw 三项原检查，再以新运行提交原 Silver 单日作业并核对四项检查。禁止重跑 Raw 下载或复用失败 Silver 的旧输入。收尾只读目标日两份文件和生命周期，核对每层 5,583 行、补入键值、应有股票和原值投影；若中断，至多重做未完成的同日候选及同范围验收。不回写其他日期、补造事件、修改服务或调度。

### 31.1 执行结果

隔离小样本验证新增一条、保留原值、重复发布不重复插入、拒绝键冲突。正式候选双向差集新增一条、删除零条，原有 5,582 条逐值保留。发布回执为 `verified`。Raw 检查任务 `8abfd0cc-713e-457e-8f3f-c3a0451c8045` 的执行计划仅含三项检查，均通过并指向既有物化 `9092956`，未重新下载。Silver 运行 `edf9258f-1d79-4b80-92b9-e81b8ececb9e` 成功，四项检查均通过且指向本次物化。两层各 5,583 行，泓毅股份当日因子均为 1.0。应有股票缺失、非允许代码、与源投影不符和两层日期或数值差异均为零。

<a id="adj-daily-completion-lld"></a>

## 32. 股票复权因子日更补齐（2026-12-19）

[方案第 21 节](dagster-adj-factor-asset-design.md#adj-daily-completion)已确认。先在本地隔离验证，不重载正式代码位置、不触发正式运行。以下路径相对 `lake_console/orchestrator/src/orchestrator/defs`。

### 32.1 判定和调度

- `sensors/stock_adj_factor_sensor.py` 保留两个传感器、各自原作业、600 秒最小间隔、09:30 开始、最近十个目标交易日与注册缺口阻断。Raw 先走原整日下载选择，窗口全部通过后只检查首个尚无 Silver 文件的日期。Silver 按原选择顺序在首次生成前做同一缺口检查。已有 Silver 的生命周期重建和 2026-10-28 以前人工补缺不变。不得在 Silver 作业中请求源或写 Raw。
- 股票基础信息沿用原检查，生命周期必须满足目标日。用 `duckdb_sql.adj_factor_required_stock_select` 和同日 Raw 按代码求差，沿用上市生效、退市生效和真实退市记录保留规则。只取缺失代码，不按总行数推断。已有 `assess_silver_adj_factor_lifecycle_rebuildability` 仅适用于已存在的 Silver，不能拿它处理未生成的分区。新查询与日更候选校验共用。
- 原 `raw_adj_factor_update_job` 默认配置不变。补数显式配置在 `run_contracts/adj_factor.py` 构造，传入次数、缺失数和代码样本供追踪。仅作业当前读到的缺失清单可以发起请求。按日查询最近的 Raw 运行和必要的 Silver 运行，每种查询只取一条。排队、运行及取消中均等待。空结果或可重试的源异常不生成物化，下一轮在原窗口内用下一个次数重查。非法响应、校验失败、取消或执行中断保留现场，按原运行重新执行或核查后恢复。不得把失败当空结果自动放行。
- 每轮每个传感器至多一个请求。普通日期运行键不变。补数用 `build_repair_attempt_run_key` 按日期和次数判重，次数来自该日最近补数运行的显式配置。补数完成后沿用文件模式，检查 Raw 全部规则和覆盖，确认本次补数作业成功，再由 `build_asset_update_run_key` 按日期与已补齐 Raw 文件摘要提交 Silver。不从运行键解析参数，不引入事件编号。日报 `daily_data_audit/jobs.py` 仅在 Silver 逾期时依据同日补数运行补充原因、提交时缺失数和样本，保留逾期状态，不能将过去的缺失清单说成实时查询。明细由作业及暂存回执核实，不改变历史复查处置规则。

### 32.2 请求和发布

- `assets/adj_factor.py` 与 `io/adj_factor_completion.py` 仅使用原 Raw 资产、分区及三项检查。配置缺省仍由原下载函数调用。补数用 [Tushare 股票复权因子文档](../../../docs/sources/tushare/股票数据/行情数据/0028_复权因子.md)及通用 `iter_tushare_pages`。第 31 节复核的单股单日、显式三列和同日起止日期均返回泓毅股份同日值 1.0。每次仅传缺失股票、目标日，显式请求 ts_code、trade_date、adj_factor。必须恰好同股同日一条有限正数。重复、错码、错日、非法值或冲突停止，未完整取得不得部分发布。
- 复用 `io/adj_factor_silver_publication.py` 的同日写锁、目录检查及 `_publish_locked`。DG 队列配置 max_concurrent_runs 为 1，沿用同日发布保护，不增加新锁。使用原运行或重执行的根运行标识，在正式 staging 的 adj_factor/raw 下独立保存当次候选和回执。目标只允许同日 Raw，源为目标日生命周期，既有目标版本由发布器跟踪。写前核验既有 Raw 的原规则。候选与旧文件按三列双向比较，必须只有计划内新增且逐值相等，再核验唯一性、日期、数值和应有股票覆盖。发布前输入或目标换版即停。仅通过同设备原子替换发布，读回检查后产生真实物化和原检查。Silver 沿用原单日生成和四项检查。不得补造历史事件、改其他日期或启停下游。
- 计划阶段中断可重新计算，准备完成后复用原候选。替换后回执尚未完成按文件身份和摘要识别已提交写入。重复执行不得重新下载或重复插入已提交记录。补齐时禁止使用会覆盖已有值的整日重跑。现有历史修订的 `_prepare_day` 要求两层都有文件，新增键需人工核定，故只复用发布能力。

### 32.3 开销和验收清单

- 原十日批量判断保留。Raw 额外按时间顺序最多检查十个 Silver 路径是否存在，不据此判就绪。每个传感器只为选中的未交付日增加一次差集查询，输入一份同日 Raw 和一份生命周期。就绪后不增加源请求。补数作业重算差集。缺 M 只最多请求 M 次，源按同股同日唯一，每只取一页，超过一行直接拒绝，空或暂不可用时本轮停止，不在作业内循环重试。最小间隔 600 秒且每天 09:30 至午夜共 870 分钟，固定缺口且每轮都达提交条件时，单个传感器每天至多 87 轮。该上界不代表源端额度保证，账户实时余量未知。
- 每次补数只构建一份当日候选。旧文件 N 行，候选 N+M 行，比较使用两份文件及 M 条源值，验收再核对当日正式文件、缺口和七项检查。12 月 18 日样本为 5,582+1 行。准备前中断重新执行最多重复同一日取数和验证，准备完成后不再取源，替换后按回执读回一份目标。成本不含其他日期修订。日报仅在逾期时增加同日一次最近运行查询。
- 测试以两个交易日实际缺失代码为依据，用隔离生命周期、Raw 和替代源重放。正向覆盖普通完整日、上市生效日、非新股、多股、跨日和旧失败键后恢复。反向覆盖尚未上市、退市日、空源、源修订已有值、重复、错码、错日、非法值、上游未就绪和在途。验证替换前后中断、重试去重、保留原值、两层读回、检查关联、日报原因、现有生命周期重建与历史修订回归。用本项目虚拟环境运行隔离测试、静态门禁及 Ruff。正式上线和真实触发另按批准范围验收。

### 32.4 隔离验收方法

沿用第 32.3 节的验收范围。按 12 月 18 日实测应有 5,583 只、当日原始文件少一只及现行十日窗口构造合成样本。前九日各 5,582 条、末日增加一只应有新股。对比十日齐备与最后一日未交付两种状态。只看本地单次评估的 SQL 次数、引用的文件路径、最新运行查询次数和经过时间。使用测试时钟和替代上游就绪事件，不把隔离耗时作为正式环境承诺。无额外历史读取、正式调度或真实源请求。另核对原配置整日下载、重复评估、空返回后的跨轮补齐、错误响应、已有日期键失败及发布回执中断恢复。

### 32.5 减少普通日额外查询

核对 `sensors/readiness.py` 后确认基础信息两层和生命周期会分别查一次最新物化，另按 2 + 3 + 3 项检查各查询至多 5,000 条终态记录。不能用另一个要求所有快照同一时段的批量函数替换原规则。Raw 在原日更判断通过后，先对首个未交付日做一次差集预筛。生命周期文件不存在或无缺口时，不为补数读取上述事件和运行。如果存在缺口，仍须通过原基础信息与目标日生命周期检查，才可提交。预筛仅为排除无需补数的情况，不能据此放行 Silver。Silver 仍独立检查全部原条件和覆盖。用无缺口未交付样本验证 Raw 不查事件，另测过期生命周期拒绝提交。两传感器均只针对一个选中日期查状态，不批量遍历十日事件。

### 32.6 开发与隔离验收记录

在 [日更补齐测试](../../orchestrator/tests/test_adj_factor_completion.py)中使用真实的分区文件格式、股票生命周期规则、两个传感器判断、日更作业和七项原检查。交易日时钟、上游就绪事件和源响应使用替代数据。最初两例在旧代码下均错误返回首次 Silver 运行请求。修改后 22 例通过，其中 12 月 3 日场景实际先执行一次旧 Silver 请求并确认因缺失失败，再按补齐后的运行键验收成功。12 月 18 日场景从原配置整日下载开始，第二次请求只查缺失股票。独立核对 Tushare 单股单日三列，天广实和泓毅股份各返回一条 1.0。MCP 未暴露分页参数，通用分页参数及临时故障仅在隔离调用中验证。

- 两只缺失时第二只暂不可取，验证不物化、不触发检查、不改变原文件。下次全部取得后两层日期、行数与数值通过原检查，各检查绑定对应运行。旧值 2.25 保持不变。重复、错日、返回已有股票不同值、权限及非法值等九个反例均不写入，运行失败后不会循环提交。
- 在候选准备完成、文件已替换但回执未提交两处模拟中断。按同一标识恢复并重复执行，均只请求一次、只插入一次。原正常日测试原先只替代就绪状态，现补充真实格式的原始文件和生命周期文件。保留原运行键、游标及上游条件断言。测试扩充时误将错误源断言放入十日样本，已还原并重新执行。
- 第 32.5 节调整后，补齐和原日更合同联合回归 44 项及 2 个子测试通过。下表为其中一次十日样本结果。SQL 次数统计连接包装器收到的语句。文件数按 SQL 和参数中出现的不同文件路径计算，不代表磁盘读取次数。运行查询列只含补数按日期查询最近运行，不含动态分区读取与替代的上游就绪查询。模拟实例与本地耗时不能推断正式运行时间。

| 场景 | 传感器 | SQL 次数 | 文件路径数 | 最近运行查询次数 | 耗时（毫秒） |
| --- | --- | ---: | ---: | ---: | ---: |
| 十日已交付 | Raw | 42 | 21 | 0 | 28.07 |
| 十日已交付 | Silver | 83 | 22 | 0 | 60.84 |
| 第十日少一只股票且未生成标准文件 | Raw | 41 | 21 | 2 | 39.91 |
| 第十日少一只股票且未生成标准文件 | Silver | 80 | 21 | 2 | 71.48 |

CodeGraph 的 explore、callers、callees、impact 未完整识别装饰器和动态引用，另以两个作业选择、资产和检查实现、文件消费者、历史复查和日报调用点核对。没有修改对外数据列、历史复查、股票日线或分钟线前复权公式、前端及 Prod。日报复用现有原因字段，实际界面显示及正式调度待上线核验。

复权因子测试和相关日报复查、告警、部分送达回归合计 435 项及 18 个子测试通过，耗时 142.03 秒，pytest 报告 779 条警告。普通日预筛调整后单独重跑了上面的 44 项，数量有重叠。全目录 Ruff 致命错误检查与本次七份 Python 文件默认规则检查均通过。

第一次扩大回归时误用普通 pytest 执行两份有专用启动器的治理测试，资产治理中一项缺少提前加载的隔离支持模块。改用 `stock_suspend_confirmed_test_runner.py --scope regression` 后，`test_asset_governance_contracts.py` 共 12 项通过。运行合同全局静态检查仍未通过，专用启动器第七批停在 `stk_limit_history_cli.py` 直接连接 DuckDB 的旧问题。先前普通检查还报告了检查元数据、旧元数据键、游标原因、传感器标签和运行请求构造问题，共六项。对照 `2bd1e3962`，静态检查文件、涉及的涨跌停、连板模块和标签定义共八份源码逐字节相同。本次不改动这些文件或放宽检查。

本阶段未重载代码位置、修改调度、运行正式补数或写湖。上线前核对待加载代码和活动运行，获准后再执行重载并核验原开关、下次自然触发和正式交付。若出现异常，保留原运行及逐文件发布回执，按第 32.2 节核对已提交的文件，不回滚业务数据或整日重抓。

<a id="adj-reload-20261219"></a>

### 32.7 2026-12-19 正式重载与首次自然评估

本次只读核验管理员重载后，正式 DG 是否已加载股票复权因子补齐配置，以及已交付日期是否会重复提交。以下时间均为上海时间。未修改调度、手动触发作业或写入正式文件。

正式代码位置 `orchestrator` 于 10:09:35 加载成功。至 10:19:30 两次查询的版本标识一致，传感器、调度器及队列协调器心跳正常。原始作业配置 `ops.raw_tushare_adj_factor.config.completion` 已可见，包含 `attempt`、`missing_count` 和 `sample`。两个传感器均为 `RUNNING`，最短间隔仍为 600 秒，各自指向原日更作业。

| 股票复权因子传感器 | 重载后首次评估 | 评估编号 | 结果 | 提交作业数 |
| --- | --- | --- | --- | ---: |
| `raw_adj_factor_update_job_sensor` | 10:16:03 | 5288751 | `SKIPPED`，`all_ready` | 0 |
| `silver_adj_factor_update_job_sensor` | 10:19:13 | 5288939 | `SKIPPED`，`all_ready` | 0 |

两次评估均确认最近 10 个目标交易日已注册且齐备至 12 月 18 日。截至 10:21:04，运行库中两层日更及原始复查作业自重载以来无新运行，也无在途运行。12 月 18 日最新物化事件仍为 Raw `9092956` 和 Silver `9100663`。第 31 节补齐时的 3 项原始检查、4 项标准检查均成功且绑定各自的物化事件，本次没有重跑检查。

只读核对 12 月 18 日两层正式股票复权因子文件，文件标识、大小、时间戳和 SHA-256 分别与第 31 节补齐后记录一致。各 5,583 行、5,583 只不同股票，无错日、空值、非有限值或非正值。按当天生命周期应有 5,583 只，标准文件与原始文件均无缺失或范围外股票。泓毅股份 `920097.BJ` 两层均为 1.0。

正式交易日历显示 12 月 19 至 20 日休市，下一交易日为 12 月 21 日。此次验证通过的是已有数据齐备时的处理。真实缺股时能否只补缺失股票、保留已有值并继续生成标准文件，已有第 32.6 节隔离验证，须待正式日更实际遇到缺股后再按运行记录、两层文件和七项检查核验。


## 2026-12-25 数据盘重挂载后的版本核验

复权因子修订与恢复的来源、候选和正式文件均使用同一持久卷标识，保留原内容检查及中断后对账。适用[统一方案](dagster-lake-file-version-plan-v1.md)和[文件版本 LLD](dagster-lake-file-version-low-level-design-v1.md)，仅覆盖本处跨运行的设备号判定。历史执行结果不变。
