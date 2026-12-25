# DG 数据盘重挂载后的文件版本核验 LLD

2026-12-25。适用范围与变更顺序见[方案](dagster-lake-file-version-plan-v1.md)。本轮只在隔离工作树实施。

## 1. 版本、边界和失败规则

现有 checks/daily_audit_coverage.stat_version、io/stock_period_raw.file_version 和各 writer 将设备号写入跨进程版本。CodeGraph explore、callers、impact 和源码复核覆盖检查、sensor、日报、历史工具和财势 DataAuditReader。按 [Dagster 资产检查](https://docs.dagster.io/guides/test/asset-checks) 保持分区和目标物化关联。财势展示原报告，不自行比较文件。业务 schema 和 definition 不变。

使用 io/lake_file_version.py 作为版本生成与历史比对入口。正式文件和 staging 的五项版本仍为整数列表。首项以第 129 位标识后接完整的 128 位卷 UUID 整数，可逆且与 macOS 32 位设备号分离。其余项按 inode、size、mtime_ns、ctime_ns 的原顺序，保留整型精度。字典及 FileIdentity 中的 device 使用同一规则。通过本机 SDK sys/attr.h、getattrlist(2) 的 ATTR_VOL_INFO 和 ATTR_VOL_UUID 读取卷根，验证路径所属设备。不能确认卷时拒绝，不用默认盘号。避免子进程和每次查询磁盘管理工具，不跨挂载缓存设备号到 UUID 的映射。隔离路径和进程内观察仍可用原设备号。运行中比较同盘必须取当前 st_dev，不能用持久值替代。

旧版本由原发布事实解读。路径、日期、分区、生产任务、目标物化、检查等原有约束先照常执行。版本相同直接复用。只有旧设备号与现值不同且其余属性完全一致时才可走旧证据核验。按原目标物理 SHA-256 流式复核，前后检查文件属性，拒绝链接、错摘要、不同卷 UUID、不同文件编号或时戳。原有更严格的摘要校验保持执行。禁止把业务行摘要、Raw 摘要当成 Silver 文件摘要。两份已保存的历史事实相互比对时不访问今天已经换版的快照。对股票快照跨重启引用要求指向原发布、原发布对账和下游实际投影对账均通过、四项一致。不能把单纯忽略首项用于无关路径。依赖检查和运行标识引用同一发布版本，避免重新请求。只核实需要的文件，不从目录猜测运行或枚举回执。

## 2. 逐项落点与硬约束

| 场景 | 代码与处理 | 隔离验证 |
| --- | --- | --- |
| ETF 份额规模、同花顺板块列表、板块成分、板块日线行情、涨跌停榜单 | io/etf_share_size_delivery、asset_guards/ths_snapshot、sensors 下两个日更选择器和 assets/ths_index.published_info 共同验证目标摘要。成分采集的列表、检查点和 Silver 使用同一列表引用。保留 Raw 与 Silver 摘要绑定 | 已通过的旧文件不挡下一日。错日、缺检查、错误目标和被替换文件继续拒绝 |
| 股票日线及依赖 | daily_data_audit/evidence、io/stock_silver_publication、sensors/stock_daily_audit_coverage 核对六项检查和成功生产运行，按根运行定位 promoted 回执。个股资金流向和神奇九转共享。连板天梯核对前日、股票日线和当日输入，保留输入发布编号 | 原发布命中、错误运行、错候选、处理中断及重复请求 |
| 日报 | summary、index_minute_audit、jobs、dependent_evidence。通用指数分钟线按当次独立审计的目标及输入物理摘要匹配，缺上游不能复用。涨跌停榜单两层仍逐层判断。股票身份映射、银层分钟线校验实际引用 | 旧审计命中、输入篡改、错误指针、当前已换快照、未通过检查、哈希复用 |
| 其他检查和下游 | 股票和指数基础信息、曾用名、生命周期、每日涨跌停价格、前十大流通股东、股票分钟线及前复权和 MACD/KDJ、股票周月线、东方财富板块分类、成分复查、行情、资金流向、最强板块及本机技术指标覆盖。沿用各自检查和路径校验，统一新版本及批次摘要来源 | 同一磁盘卷不同挂载时版本一致。换卷或改变其他字段时阻止使用，不把新版误判为老版 |
| 恢复与发布 | 股票和指数日线、全球指数、分钟线、周月线、复权因子、停牌事实、历史缺口及基金零成交取证的回执和检查点复用相同卷标识。保留 history 的版本形状、目标前像、实际来源、已提交逐文件 checkpoint 和检查。只有原流程明确允许的 rename 比较可排除 ctime | 模拟进程中断、同卷续跑、错卷拒绝、输入漂移、跨盘提升拒绝。旧现场无充分依据时不写不删 |
| 不变范围 | 现场同盘检查、内存内读前读后保护、schema、日历、网络请求、消息、数据库、数据路径与运行方式 | 静态门禁与对应现有测试，拒绝绕过统一入口新增持久设备号 |

## 3. 性能、隔离和续跑

- 正常路径按既有目标逐文件取元数据，无内容扫描。卷查询为本机系统调用，不发网络请求，不查询历史表。新写版本复用原物化和回执，不增加文件。摘要缺失时不现场扫描多个可能的历史版本。仅旧版需要校验时流式读取精确文件，单次核验按路径、观察到的版本和预期摘要复用。读取中变化不得缓存成功。
- 同花顺两项滚动任务各 10 日 × 2 层，每项一批检查和每层一次最新编号、一次发布批读。ETF 份额规模 10 日 × 1 层，沿用一批编号、发布和检查。列表和成分各自核对当日两层。前次实测 50 份文件共 7,271,443 字节（其余 45 份 6,787,623 字节，加 24 日 75,049、16,463、15,960、188,186、188,162 字节），这是旧版首次补证成本样本。无法按此推导其他日的上限，实际按命中文件大小之和计。既有窗口外不读取。
- 通用指数分钟线各频度只读相应独立结果，12 月 24 日 5 + 7 份共 15,125,382 字节，Silver 的同一输入不重复读内容。股票日线按次最多查对应生产运行、读一份原运行回执和该日文件。日报不遍历历史，不读取业务行。历史作业每次只验证原计划的当前单元，额外成本按需要补证的原文件数和大小累计。续跑或重新验收视为新进程，按同样的冷启动成本重新核算，耗时须实测。大文件无批准预算不自动补扫。
- 本轮单元及隔离集成使用原项目解释器，独立源码和临时根，不初始化正式 instance。测试正反例以实际发布方和已核实的 24、25 日证据为准。禁用隐式安装，测试输出、缓存及 DuckDB 临时目录落 /private/tmp。本轮正式数据和事件的新增读写量为零。后续正式验收命令和范围待通知后再核对，禁止本轮重载、运行正式任务或刷新日报。

## 4. 补跑检查与历史复核的引用

东方财富个股资金流向 Raw 的迟到检查先核对请求指定版本。只有物化首项为旧设备号、其余属性相同且请求指定的就是这次发布时，才按同一交易日、同一资产查一次最近物化并核实物理摘要。文件大小沿用该数据集 MONEYFLOW_DC_READINESS_FILE_MAX_BYTES。东方财富板块资金流向沿用原请求的当前文件标记、Raw 运行编号和标准版本，旧版本摘要核验沿用 MONEYFLOW_IND_DC_READINESS_FILE_MAX_BYTES。两项只核对指定分区，超出原检查预算不采信。覆盖计数仍绑定原物化，读取前后比对现场版本。历史任务的预览不增加业务行扫描，草稿或中断现场缺可靠身份继续保留待核。

股票分钟线日更明确声明原始分钟线和股票日线依赖。日报按已加载的物化指针核对，复用已有入口的查询结果，不从当前文件倒推历史。股票身份映射只接受原投影对账齐备且缺少和多出均为零的历史引用。个股资金流向和神奇九转对已证实的股票日线使用原发布版本生成请求标识，读文件时使用实际观察到的版本。神奇九转 Raw 自身没有物理摘要，缺少证明时不能解除对目标文件的限制。

## 5. 2026-12-25 隔离验证与未执行范围

1. 以 36096a259 为基线，使用独立源码、项目现有解释器、临时 Lake、临时 Dagster 实例、隔离 DuckDB 和替代上游。对系统根目录实际调用 getattrlist 验证卷 UUID 读取。设备号改变、卷 UUID 改变均用临时目录模拟，没有重新挂载正式盘。持久版本经 Dagster 序列化读回，五项整数未丢失精度。
2. 合并执行 539 项通过，另有 22 个子用例通过。随后对股票身份映射新增正确引用和错误指针两例，整组 7 项通过，原有 5 项不重复计数。停牌固定事实专用 adapter 6 批通过 11 + 12 + 11 + 11 + 9 + 5 = 59 项。共 539 + 2 + 59 = 600 项独立用例通过，子用例另计。并非整个项目的全部测试。期间的测试函数引用错误和运行中修改源码引起的导入失败已纠正，合并测试使用固定业务代码重新启动。停牌测试未通过普通 pytest 收集，已改用专用启动器。各批系统隔离自检通过，未执行该专项历史迁移。
3. test_lake_file_version 和 test_stock_period_storage 验证同卷不同设备号、不同卷同内容、缺证、链接、原子替换、读取中变化、摘要缓存、批次版本、候选提升后中断续跑。新版本和缺少原摘要的旧版本不额外读文件内容。test_daily_data_audit_index_minute 验证重挂载后 Raw 和 Silver 复用原审计，两份文件各读一次摘要，重放无需扫描分钟键。test_daily_data_audit_evidence 覆盖原日线提升回执、错误检查、换版、股票分钟线和身份映射的历史指针。
4. test_ths_index、test_ths_member、test_ths_daily、test_limit_list_ths_sensor、test_etf_share_size_sensors 验证原始层和各自适用的标准层交付、下一日选择、已有检查失效及日报重算。test_stock_limit_streak 验证前一日与同花顺榜单输入。test_moneyflow_ind_dc_sensors 验证标准迟到后只请求检查。原子提升继续使用现场设备号。运行内的股票分钟线前复权、前复权神奇九转及 MACD/KDJ 读前读后身份保持现场设备号，只在生成持久引用时转换。
5. 全项目 Ruff 致命项检查、文档完整性和差异空白检查均通过。改动文件默认规则检查仅报 assets/stk_mins.py 原有 7 项，与基线逐项一致，本轮未改动。静态检查不能证明正式数据通过。
6. 暂未重载或执行正式任务，未刷新日报。未对正式卷、正式实例、历史文件做本轮验收。重挂载前没有卷 UUID 的中断记录，若原流程没有可核实的发布摘要、回执或对应的检查证据，则保留现场，不推定同版。上线前逐项核对方案列明的当日输入、旧检查点和在途任务。原工作区有 6 份重叠设计文档，合入时只追加本轮段落，不覆盖原有修改。

## 6. 2026-12-26 正式切换和 12 月 24、25 日验收

管理员已授权合入、提交、重载一个代码位置和重算两日日报。切换前确认主工作区的代码与隔离测试基线相符，保留运营中的文档修改。切换前后核对本机 127.0.0.1:3000 的 orchestrator、任务队列、自动任务开关及原日报。25 日早于重启的 50 份交付涉及 30 次成功运行，版本除设备号外一致，24 日同花顺板块日线和涨跌停榜单四个检查点均已发布。25 日对应的三个分区已登记。已有历史回执和检查点保持原样。原方案确定的摘要、独立检查、发布编号及日报核验预算继续适用。

工作目录为 /Users/congming/github/goldenshare/lake_console/orchestrator，目标实例 DAGSTER_HOME=/Users/congming/.goldenshare/dagster_home。使用现有 webserver 的本地工作区。一次重载仅更新 orchestrator，等待加载完成并核对时间戳、代码位置、作业和传感器状态，禁止重启服务或修改开关。日报分别只传指定业务日，按 jobs.py 的完整汇总路径读取该日目标及直接依赖，不传 changed_asset_keys，不手工触发其他传感器、检查、复查、消息或改写旧日报。每次只发起一份汇总，写入该次 DG 运行、标签及日报输出，原有自动任务仍按原配置工作。以最新成功输出和本次运行逐项交叉核对，区分正常等待、缺交付及证据不足。只读统计各日更新及齐备状态，核对 24 日全部 180 项、25 日实际应交付范围。超时先查运行和加载状态，不重发。重载失败时不提交日报，若已写入新版本，必须先核查涉及的文件和回执再决定恢复操作。缺数据的正式任务不包含在日报授权内。

```bash
curl -fsS --noproxy 127.0.0.1 -H 'Content-Type: application/json' --data-binary '{"query":"mutation ReloadLocation{reloadRepositoryLocation(repositoryLocationName:\"orchestrator\"){__typename ...on WorkspaceLocationEntry{name loadStatus updatedTimestamp locationOrLoadError{__typename ...on PythonError{message}}} ...on PythonError{message}}}"}' http://127.0.0.1:3000/graphql
curl -fsS --noproxy 127.0.0.1 -H 'Content-Type: application/json' --data-binary '{"query":"mutation Submit($p:ExecutionParams!){launchRun(executionParams:$p){__typename ...on LaunchRunSuccess{run{runId status}} ...on PythonError{message} ...on RunConfigValidationInvalid{errors{message}}}}","variables":{"p":{"selector":{"repositoryLocationName":"orchestrator","repositoryName":"__repository__","jobName":"daily_data_audit_summary_job"},"runConfigData":{"ops":{"generate_data_audit_summary":{"config":{"business_date":"2026-12-24"}}}},"executionMetadata":{"tags":[{"key":"audit/business_date","value":"2026-12-24"}]}}}}' http://127.0.0.1:3000/graphql
curl -fsS --noproxy 127.0.0.1 -H 'Content-Type: application/json' --data-binary '{"query":"mutation Submit($p:ExecutionParams!){launchRun(executionParams:$p){__typename ...on LaunchRunSuccess{run{runId status}} ...on PythonError{message} ...on RunConfigValidationInvalid{errors{message}}}}","variables":{"p":{"selector":{"repositoryLocationName":"orchestrator","repositoryName":"__repository__","jobName":"daily_data_audit_summary_job"},"runConfigData":{"ops":{"generate_data_audit_summary":{"config":{"business_date":"2026-12-25"}}}},"executionMetadata":{"tags":[{"key":"audit/business_date","value":"2026-12-25"}]}}}}' http://127.0.0.1:3000/graphql
```
