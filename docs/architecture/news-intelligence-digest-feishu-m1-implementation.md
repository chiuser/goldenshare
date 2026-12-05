# 新闻智能简报 M1 实施与验收记录

状态：**M1-0/M1-1/M1-2 已完成。旧教学集提交20条，旧盲标集提交0条。2026-10-03新版v3审核合同、表单、导入导出和10条真实预标注已实现并验证，新版教学集已导入10条，待用户试审；旧120条表单暂停。75项测试通过。M1-3、正式分类/摘要/排名质量及整窗性能仍未准入。**

依据：

- [新闻智能分类、摘要、排序与飞书推送方案 v1](/Users/congming/github/goldenshare/docs/architecture/news-intelligence-digest-feishu-plan-v1.md)
- [新闻智能分类、摘要、排序与飞书推送低层设计 v1](/Users/congming/github/goldenshare/docs/architecture/news-intelligence-digest-feishu-low-level-design-v1.md)
- [M0 测量与实机验证报告](/Users/congming/github/goldenshare/docs/architecture/news-intelligence-digest-feishu-m0-readonly-validation-2026-09-24.md)

## 1. 本切片目标与边界

本切片只提供历史离线回放所需的领域合同、三来源只读查询、确定性清洗、分层标签候选、保守聚类、抽样、评估、原子制品和模型进程安全适配器。

明确未做：数据库迁移、正式 Run/cursor/delivery 写入、现有 Wealth API/页面调整、常驻 Worker、飞书投递、模型微调和生产模型准入。

## 2. 硬口径映射

| 硬口径 | 实现位置 | 自动测试 |
|---|---|---|
| `news` 用 `news_time`、`major_news` 用 `pub_time` | `NewsIntelligenceReplaySourceQuery` | SQL 选择字段与窗口测试 |
| CCTV 只有内容日期，不伪造日内时间 | `stream_cctv_date`、`FrozenNewsItem` | CCTV 合同正反例 |
| PostgreSQL 查询事务必须只读 | `ensure_repeatable_read_only_transaction` | `SET TRANSACTION ... READ ONLY` 且每事务一次 |
| 不读取 `news.score` | 显式列查询 | 编译 SQL 负向断言 |
| 稳定 `sample_id`，内容变化由 `input_hash` 识别 | `freeze_news_item` | 稳定身份与内容变化测试 |
| 空内容和重复项不丢行 | `clean_candidate`、`mark_exact_duplicates` | reason code 与重复指向测试 |
| 默认短代表文本 128 tokens、模型端最大 512 | replay policy 与 model worker | 参数上限与代表文本测试 |
| 标签候选最多 4 个一级主题、6 个事件类型 | `build_label_candidates` | 上限与重点标签召回规则测试 |
| 语义聚类遇到时间/数字冲突不得合并 | `cluster_candidates` | 高相似但数字冲突负例 |
| 800 字且非单句才具备摘要资格 | `clean_candidate` | 800 字、短文、单句长文边界 |
| Top 30 / Top 15 和七维评分上限 | `ranking.py` | 七维完整性、分数上限与数量上限 |
| 三模型串行、Qwen 只绑定 loopback | `SerializedModelProcess`、`QwenLoopbackServer` | 超时清理、锁与非 loopback 拒绝 |
| 输出完整后同文件系统原子冻结 | `AtomicArtifactWriter` | 缺文件不发布、校验和篡改检测 |
| Argilla 保持 `sample_id/input_hash/taxonomy_version` | `argilla_exchange.py` | 导入导出身份往返测试 |
| v3辅助与独立任务物理分集，独立任务无建议 | `argilla_review.py`、`review_policy.py` | 独立字段/metadata白名单、接受/修改/未决、幂等与冲突测试；v2分集仅作历史证据 |
| Argilla 只允许 loopback，单实例最多1,000条 | `ArgillaHttpClient`、导入校验 | 非 loopback 与超限负向测试 |

## 3. 配置审计

M1 不新增生产 Settings 或远程环境变量。离线命令的显式参数和版本化代码策略如下：

| 配置 | 默认值 | 来源/持久化 | 作用域与消费者 | 生效与可见性 |
|---|---|---|---|---|
| `output_root` | `/data/disk/goldenshare/news-intelligence/m1` | CLI 参数 | 单次实验；Artifact Store | manifest 和命令行可见 |
| `model_root` | 无隐式默认 | 后续模型回放命令显式参数 | 单次模型进程 | 不写 Settings；启动时核验 |
| timezone / schedule | `Asia/Shanghai`；08/12/16/20/22 | 版本化 policy | Replay window builder | manifest 可见；边界测试 |
| source batch | 500 | query 构造参数 | 单次只读查询 | manifest 可见；必须为正数 |
| model limits | Embedding 1/512；NLI 16/512；Qwen 4 threads/1 parallel/2048 ctx | 版本化 model policy | 独立模型进程 | 只能调低；调高须重过 M0/M1 门禁 |
| deep analysis | 最大30 | 版本化 model policy | Qwen selector | M1 性能报告可建议调低 |
| summary | 800/12000 | 版本化 summary policy | 摘要选择器 | 边界测试；变更必须新版本 |
| Argilla API URL | `http://127.0.0.1:6900/api/v1` | CLI `--api-url`，版本化默认值 | M1 标注导入导出 | 仅 loopback；非本机 URL 直接拒绝 |
| Argilla credential | 无仓库默认密钥 | CLI `--api-key-file`；本机 `~/.config/goldenshare/news-intelligence/argilla/argilla_api_key`，权限0600 | 单次本机 CLI | 不打印密钥；不得写仓库或 Prod |
| Argilla workspace | `news-intelligence-m1` | CLI `--workspace`，版本化默认值 | 教学/盲标数据集 | 启动时要求唯一匹配 |
| Argilla dataset | `m1-taxonomy-v2-candidate-1-tutorial` / `m1-taxonomy-v2-candidate-1-blind` | 版本化代码常量与 Argilla PostgreSQL | 20条教学/120条盲标 | schema SHA-256 不一致时拒绝复用 |
| Argilla compose | `~/.config/goldenshare/news-intelligence/argilla/compose.yaml` | 本机私密运维目录 | Docker Desktop 当前本机用户 | 无仓库密钥；`docker compose ps` 可见 |
| Argilla 持久化 | Docker named volumes：PostgreSQL/OpenSearch/Redis/Argilla | Docker Desktop VM | 仅本机不超过1,000条临时标注任务 | 正式事实仍以 Prod HDD 版本化导出为准 |

## 4. 运行入口

生成试标包：

```bash
python -m src.scripts.news_intelligence_m1 prepare-pilot \
  --date YYYY-MM-DD \
  --experiment-id <immutable-id> \
  --output-root /data/disk/goldenshare/news-intelligence/m1
```

每个 `--date` 可重复。命令在一个 `REPEATABLE READ, READ ONLY` 快照中读取三来源，输出20条教学样本和120条盲标样本；如果任一来源无法满足40条盲标配额则失败，不生成不完整正式目录。

校验冻结目录：

```bash
python -m src.scripts.news_intelligence_m1 verify-artifacts <experiment-directory>
```

Embedding 和 mDeBERTa 已通过 `run-calibration-sample` 接入冻结试标样本的串行调度；Qwen loopback server、固定字段 Prompt、显式 GBNF 和应用侧 JSON 校验合同已经实现，但须在人工 taxonomy 试标后才能执行事实性与排名增益验收。当前不得把“适配器可运行”写成“模型或整窗已准入”。mDeBERTa 的 entailment/contradiction 索引从冻结模型 `config.json` 读取并校验；当前冻结制品实际为 `entailment=0/neutral=1/contradiction=2`，禁止硬编码常见但错误的索引顺序。多标签 zero-shot 分数按 [Transformers 官方 pipeline](https://github.com/huggingface/transformers/blob/main/src/transformers/pipelines/zero_shot_classification.py) 只对 contradiction/entailment logits 作二分归一化，不得把包含 neutral 的三分类 softmax 中 entailment 一列直接当成多标签概率。

模型样本回放：

```bash
python -m src.scripts.news_intelligence_m1 run-calibration-sample \
  --input-experiment <pilot-experiment-directory> \
  --experiment-id <immutable-id> \
  --model-root /data/disk/goldenshare/news-intelligence
```

该命令只处理冻结的20+120条样本，不会把六天全部原文送入模型。

本机 Argilla 导入：

```bash
python -m src.scripts.news_intelligence_m1 argilla-import \
  --input <pilot-experiment>/annotation_import.jsonl \
  --api-key-file ~/.config/goldenshare/news-intelligence/argilla/argilla_api_key
```

命令按 `sample_group` 分别写入教学集与盲标集；重复执行只核验 `external_id/input_hash/schema_sha256`，不重复建记录，也不会覆盖内容变化。盲标任务不导入模型 suggestions。已提交标注使用 `argilla-export` 导出到显式路径；导出只包含 `submitted` response，保留 `sample_id/input_hash/taxonomy_version/reviewer_id/annotation_round/submitted_at`，后续再把版本化结果写回 Prod HDD 冻结目录。

人工操作从 `http://127.0.0.1:6900` 登录，用户名为 `xiaoming0585`，密码只保存在本机0600私密文件 `~/.config/goldenshare/news-intelligence/argilla/argilla_password`。先完成 `m1-taxonomy-v2-candidate-1-tutorial` 的20条教学/讨论样本，确认理解一致后再开始 `m1-taxonomy-v2-candidate-1-blind` 的120条盲标。当前记录没有“候选新闻”和生成摘要，`same_event`、`summary_fact_check` 应选择“不适用”；不得凭空补造候选或摘要结论。

## 5. 当前验证

- M1、依赖矩阵和 legacy 护栏：49项通过；新增覆盖 loopback、教学/盲标分集、幂等导入、内容哈希冲突和只导出已提交标注。
- 现有新闻 DAO、页面去重、Wealth 新闻 API/Reader 回归：69项通过，只有既有 Starlette/httpx 弃用警告。
- 既有 M1 基线曾通过 Ruff；本轮现有虚拟环境未提供 Ruff，未自行安装依赖。新增代码已通过 `compileall` 和 `git diff --check`。
- 全仓测试：4,573项通过、10项跳过；当前沙箱禁止测试夹具绑定本机端口，导致345项本地 PostgreSQL类错误；另有33项非 M1 失败。`tests/news_intelligence/**` 无失败或错误，不能把该全仓结果表述为全绿。
- Prod 只读冻结实验：`m1-pilot-20260918-23-67185a66`，绑定 commit `67185a66`；`news=27,027`、`major_news=10,018`、`cctv_news=92`，共37,137条；来源内精确重复3,252条；试标导入包140条。完整制品为211 MiB，`SHA256SUMS` 复核通过，数据库事务为 `REPEATABLE READ, READ ONLY`。
- 首次模型回放 `m1-lightweight-pilot-25c08fb4` 暴露了 zero-shot 分数归一化错误：135个事件全部 `UNRESOLVED`。该制品保留为失败证据，不纳入质量评估。
- 修复后实验 `m1-lightweight-pilot-ec7b1cdf` 绑定 commit `ec7b1cdf`，`SHA256SUMS` 通过；140条候选形成135个事件，聚类规模为131个单条、3个两条、1个三条。临时阈值0.5下主题 `CLASSIFIED=95/UNRESOLVED=40`，事件类型 `CLASSIFIED=62/UNRESOLVED=21/NOT_APPLICABLE=52`；这些只证明推理语义已恢复，没有 gold label 前不构成准确率或阈值结论。
- 修复后140条轻量回放 wall-clock `511.34s`（约8.52分钟），主进程峰值 RSS `1,097,568 KiB`，模型子进程峰值 RSS `1,852,068 KiB`；结束后无模型进程、锁文件或监听端口残留。这是试标子集性能，不是最大整窗 `<60分钟` 准入证据。
- 2026-09-29 获得本机安装授权后，在当前 Docker Desktop 登录用户 `xiaoming0585` 的本机环境安装 Docker Desktop 4.93.0（Engine 29.8.1、Compose 5.5.1）；未向 Docker Hub 推送镜像、仓库或数据。
- Homebrew cask 因无交互 sudo 无法创建 `/usr/local/bin` 链接而回滚；随后使用 Homebrew 已校验下载的签名、notarized DMG 将 `Docker.app` 安装到 `/Applications`。CLI 使用当前用户目录 `~/.docker/bin`，未写系统级 CLI 链接，也没有 Homebrew cask receipt。
- Argilla 栈固定为以下多架构 manifest digest，本机实际拉取均为 `linux/arm64`：Argilla 2.8.0 `sha256:6f4af8fcf4b809d25aa88a6a4f8838dbacab9296c83b055a9a58f1db7526431a`，OpenSearch 2.18.0 `sha256:7f6fa1efee8f39e94ca30a0a31f95d866c8a99f25a86e6cf6691142d1eab4f9e`，PostgreSQL 14.17 `sha256:4836bc848e0d55e582f56d03f0ea89ee03fc33585cf46484f16233151613fd47`，Redis 7.4.2 `sha256:fbdbaea47b9ae4ecc2082ecdb4e1cea81e32176ffb1dcf643d422ad07427e5d9`。Argilla 只发布 `127.0.0.1:6900`，9200/5432/6379 均未发布到宿主机；遥测关闭。
- 合成冒烟数据集 `m1-deployment-smoke` 已完成登录、workspace、导入、提交标注、导出和整栈重启读回；重启前后 dataset/record ID 不变，证明 named volume 持久化有效，验收后已删除该合成集。初始化日志曾显示自动生成的 API key，已立即轮换；旧值失效，现有私密文件与数据库值一致。
- 冻结输入 `annotation_import.jsonl` 的 SHA-256 为 `4eab452317e98c88a4b8ed49cdd089c809a495e2acbdbab22c9f29fb6ce66f99`，共140条、140个唯一 `external_id`、140个有效 `input_hash`。正式教学集 ID `5f78d60f-3708-47d1-a308-8c1537687986` 已导入20条；盲标集 ID `295c93b8-f43f-473e-ac7a-25be6ab5972f` 已导入120条。第二次导入新增0条，当前两集已提交标注均为0。
- 正式140条任务导入后再次完成整栈重启，读回仍为教学20/盲标120且幂等新增0条；新增代码已通过49项聚焦测试。

## 6. 后续门禁

1. 保留旧20条教学标注，暂停旧120条盲标集；9月部署记录及旧命令仅是历史证据，不作为新版操作指导。
2. 依总体方案第8节及LLD 10.2.1实现新版审核合同，先真实预标注并导入10条演示；通过表单试审后再生成120条辅助审核。
3. 120条试审后间隔至少72小时做30条隐藏建议复标，报告单人自一致性及模型提示暴露局限；提交taxonomy review，通过后才生成正式800条。
4. 正式800条分600条辅助校准与200条独立验收。候选召回、Macro-F1与PR曲线正式门禁只能使用未参与调参的独立集，辅助接受率单列；临时0.5阈值尚未冻结。
5. 在 taxonomy 人工试标后完成 Qwen 摘要、事实核验和资源采样闭环。
6. 业务质量与最大窗口60分钟性能门禁未通过前不得进入M2。

### 6.1 本次修订执行约束（2026-10-03）

| 硬口径 | 实现落点 | 必须验证 |
| --- | --- | --- |
| 主题不混行业/关注标签，父子关系唯一 | Biz v3审核策略与主题选择器 | 父级停留、非法code、主副重复与祖先冲突 |
| 接受、局部修改、无法判断 | Biz审核结果归一化 | 无效预测不可接受；修改至少一项；未决必须原因 |
| 独立验收不显示建议 | App审核schema与导入器 | 盲标字段/metadata无预测，导出不得接受建议 |
| 预测必须原文证据与版本 | 预测构造器、审核导入导出 | 证据不在正文拒绝；sample_id/input_hash/版本稳定 |
| 旧标注不覆盖，10条先验 | 新版数据集与幂等校验 | 新名字；内容/预测冲突拒绝，不覆盖旧response |
| 独立集不能参与调参 | 正式抽样manifest与评估器 | 事件组隔离、角色过滤；暂未完成 |

本次 CodeGraph 分析覆盖审核schema、Argilla导入导出、Biz策略、M1脚本入口和测试消费者。改动保持App→Biz方向，不改变现有Wealth新闻API、页面去重、生产数据库或依赖矩阵。新表单只把原来分散的审核问题重组为合同，不新增移动端Debug或生产推送。

### 6.2 已实现与未实现（2026-10-03）

- Biz `review_policy.py`：唯一父路径、独立行业/关注标签、原文引文与模型revision校验、接受/修改/未决、独立任务禁止模型提示。
- App `argilla_review.py`：新版数据集schema、单一必答审核动作、清空标签操作、稳定身份与内容/预测冲突保护、建议/原始人工响应/最终结果分别导出。旧v2数据集和response不修改；旧命令只用于历史证据导出。
- M1新增显式命令 `argilla-review-import` / `argilla-review-export`。连接和凭据参数复用已审计的loopback合同，不增加端口、安装或生产Settings。
- `review_prelabel.py` / `review_demo.py`接入Prod冻结mDeBERTa：仅10条，规则缩小候选，主题最多4、事件类型最多6、二级最多3个同父候选；单模型串行。行业与关注标签为明示的字面规则，重要度保持UNKNOWN/NOT_ASSESSED，不冒充七维排名分析。CLI增加 `prepare-review-demo`。
- 聚焦测试新增26项；M1及三项架构护栏合计75项通过。
- 尚未完成：用户真实接受/修改/未决后的导出往返；行业定义与包含/排除示例细化；预标注质量纠偏、重要度预评、120条试审、30条复标和800条600/200事件隔离抽样。fake-only预测只在自动测试中使用，不导入用户工作台。

新版导入输入为JSONL，每条包含 `external_id`、`fields.title/content`、`metadata`（稳定身份、四个策略版本、`evaluation_role`、`prediction_exposed`）及辅助任务的 `machine_prediction`。预测必须含 `status=COMPLETE`、`prompt_version`、`model_revision`、九个审核字段值和逐字段原文引文/来源。COMPLETE只表示合同齐全，不表示准确、所有字段均已得出结论或已过质量门禁；UNKNOWN、UNRESOLVED必须保留。独立任务只允许原文和白名单身份/版本元数据，不含预测。导出路径必须不存在，避免覆盖旧审核事实；正式版本化导出仍需写回Prod HDD。

### 6.3 十条真实演示证据（2026-10-03）

- HDD实验：`/data/disk/goldenshare/news-intelligence/m1/m1-review-v3-demo-20261003`。输入沿用M1冻结文件，SHA-256 `4eab452317e98c88a4b8ed49cdd089c809a495e2acbdbab22c9f29fb6ce66f99`。未提交代码由manifest的 `code_tree_sha256=22e18d431aea34765c400bec935509deab997e2abf9cbd43be2a8d68a335eff4`识别，不能将基线commit当作已提交版本。
- 10条配额：news4、major_news3、cctv_news3。旧20条教学集实际无CCTV，因此CCTV3条取自原试标池；新角色全部TUTORIAL并标明预测已暴露，manifest保留原分组。它们永远不作为未受提示的独立验收样本，正式800条仍排除整个旧试标池。
- 真实NLI20个请求，总耗时69.85秒，子进程峰值RSS 1,296,152 KiB（约1.24GiB）。无Embedding/Qwen调用、数据库访问、正式业务表写入或消息发送。只输入标题/导语，不声称长文完整语义分析；原文完整呈现供审核。部分建议明显有待纠偏，临时0.5阈值不是准确率门槛。
- 本机数据集 `m1-taxonomy-v3-candidate-1-tutorial`，ID `ff72a42d-f8c9-43e0-8708-b4bf8bb2bd2a`，使用xiaoming0585工作区。首次导入10，重复导入新增0、已存在10；API读回验证内容及预测hash。当前无人工提交，真实导出为0条；接受/修改/未决全路径目前只有自动测试证据。浏览器当前未登录，尚未进行已登录界面核验；不得代替用户提交gold。
- Web/Ops运行前、期间、结束均active；结束pgrep无模型Worker/llama-server。vmstat期间/结束的一秒采样si/so均0，但宿主机既有swpd从1,159,724升至1,161,464 KiB。未采集全程进程级swap及服务p95，不能归因或宣称资源准入；后续性能试验必须补完整监测。
- 首次隔离打包被生产runtime包初始化导入阻断，模型未运行；已核查原因后使用不含生产runtime初始化的namespace工具包，不改变生产入口。实际工具目录为 `/data/disk/goldenshare/news-intelligence/m1/tooling-v3-review-20261003-ns`，初次失败目录留作诊断，不是实验事实。
- 下一步只请用户试审这10条。先核验表单是否能接受、局部改、清空和记录缺项；结合错误样本修订候选规则、定义和重要度预评，再扩展120条，不机械扩大当前未经校准的模型错误。

### 6.4 右侧原生预填修正（2026-10-03）

用户要求直接浏览右侧已选答案，而非依赖左侧文本。审计确认此前仅存机器建议文本与metadata，遗漏了Argilla原生Suggestions投影。依据本机2.8 OpenAPI与[官方审核指南](https://docs.argilla.io/latest/how_to_guides/annotate/#suggestions)，补充逐问题原生建议，文字证据保留。界面应使用Focus单条审核，批量视图不显示此类建议。

- `argilla_review.py`在导入/幂等重跑后补充Suggestions：只投影非空预测，保留原文、预测和身份hash；不预填review_action、不创建人工response，已有draft/submitted则跳过。冲突不覆盖，先完整审计再逐项PUT并GET验证。
- 实机首次写入遇到空多选422，核查后按当前版本约束跳过空列表，不补造NONE分类；幂等续跑保留已写项。现有10条共有61个原生Suggestions，review_action建议0，人工responses仍0。没有重跑模型或改正式HDD实验。
- `review_policy.py`允许ACCEPT提交与机器答案一致的预填值；EDIT按差异记录，不能把未改动的预填值算成人工纠偏。人工原始提交仍完整导出。
- 新增草稿保护、建议冲突及独立无建议测试，补充完整预填接受/修改测试；M1与三项架构护栏合计78项通过。CodeGraph query/impact覆盖Biz归一化、App导入导出、演示生成器、CLI和测试；不改变生产API与依赖矩阵。
- API读回确认建议已关联问题；本轮没有已登录界面的视觉核验或代替用户提交。请刷新现有教学集Focus界面试审。原有模型质量、重要度和M1准入限制不变。

### 6.5 十条真实提交与无损导出（2026-10-03）

用户已提交10条（ACCEPT4、EDIT6）。原导出遇到主副包含/行业矛盾就整批失败，且会覆盖显式事件类型、将遗漏的关注标签恢复为机器建议。上述属于程序和工作流缺陷，不将责任归给标注者，也不要求重标整批。

| 约束 | 代码 | 验证 |
| --- | --- | --- |
| 原始提交完整留档，不修改工作台 | App `export_reviews` | 原始response、原文、所有responses保留；真实10条只读导出 |
| 显式值不被状态清空覆盖 | Biz `audit_submission` | 行业与事件矛盾反例；负向状态仅补遗漏依赖字段 |
| 缺失非空建议不猜测 | 同上 | 部分ACCEPT缺事件、EDIT缺关注标签均待确认 |
| 无效单条不阻断整批，不能伪造gold | 无损导出合同 | 混合有效/无效测试；待确认final_values为空 |
| 旧任务不覆盖，HDD版本化冻结 | 现有AtomicArtifactWriter | 新实验目录、13个制品SHA256校验后原子重命名 |

- 实机结果：10条全部导出；5条合同有效、5条 `NEEDS_CONFIRMATION`，没有整体UNRESOLVED动作。合同有效不等于标签准确，不能将50%描述为模型准确率。
- 待确认：Claude主副包含；原油“无法判断行业”却选能源；南威“事件证据不足”却选价格异动；ETF文章遗漏关注标签；北京文化论坛ACCEPT遗漏原建议事件类型。只需确认这些争议，暂不扩展120条。
- 正式HDD归档：`/data/disk/goldenshare/news-intelligence/m1/m1-review-v3-audit-20261003-round1`。父实验输入/预测原样继承并记录manifest校验；新导出保留原文与所有原始responses。分类/聚类/摘要/排名均 `NOT_EVALUATED`；无新模型调用、数据库查询、生产业务写入或服务操作。manifest记录基线commit及未提交修复代码SHA，不能把基线当作修复已提交。
- 聚焦32项、全部M1及三项架构护栏86项通过。CodeGraph `codegraph_impact(export_reviews)`覆盖导出模块及测试；人工核验CLI、Biz归一化、原生建议投影和冻结消费者。保持App→Biz方向，无依赖矩阵变化。没有新增配置、安装或端口。
- 本轮完成导出端联动校验和保守清空语义；**没有修改现有Argilla题目、建议或人工答案，界面动态联动尚未实现**。后续表单简化和纠偏仍需完成闭环，不能将本轮视为M1-3或M1准入完成。人工确认后另存新轮次，保留本轮原始证据。

### 6.6 用户批准的五项纠偏（2026-10-03）

用户明确同意五项建议后，仅修改这些确认内容：Claude主主题为“科技→技术发展”、副主题清空；ESPO原油为具体能源行业；南威软件事件为可分类的市场价格异动；ETF关注标签仅金融市场；北京文化论坛记录 `LABEL_GAP`，不使用预测或观点，也不擅自新增会议类别。

- 新HDD实验：`/data/disk/goldenshare/news-intelligence/m1/m1-review-v3-audit-20261003-round2`，完整13个制品通过SHA256校验后原子冻结。第一轮保持不变。
- 10条快照现为9条合同有效、1条未决、0条待确认。北京文化论坛未决的最终值为空，不作为完整gold。教学样本仍不能代表独立准确率或M1准入。
- 保留首轮 `human_response/argilla_responses/machine_prediction/sample_id/input_hash/submitted_at/reviewer_id/annotation_round` 不变；5项纠偏单独存入 `adjudication_response` 与 `adjudication`，记录 `USER_APPROVED_CHAT`、批准文本、纠偏时间及 `adjudication_round=2`。这不是新的Argilla提交，也不是第二轮盲复标，不能用于单人一致性指标。
- 验证逐字段原始事实未变化、仅5条获得纠偏记录、剩余5条完整保持原样、纠偏后重新通过Biz校验；未决条不生成最终标签。无模型调用、Argilla写入、数据库访问或服务变更，无依赖矩阵变化。
- 本轮只落实批准的争议项，不扩大120条、不开始800条。下一步仍是简化表单联动和审计真实误分类；例如财政收入被建议为劳动主题等已接受结果也需要质量复核，不以合同有效掩盖语义错误。

### 6.7 提交后继续：预标注输入与候选召回（2026-10-03）

无损导出及批准纠偏记录已白名单提交 `5af2d34f`，未推送。随后继续审核输入质量，未改旧Argilla任务和HDD轮次。

- 10条冻结原文的静态回归发现：3条major_news和1条news的旧模型导语含HTML；HTML属性占用240字符截断空间。财政收入案例候选只含LABOUR，原油和汇率案例一级候选为空，是前置候选漏召回，不能只归因于模型不准。
- 修正Biz `review_prelabel.py`与App `review_demo.py`：共享可见文本构造器，先去标签/属性/注释/不可见代码再截断。行业和关注规则也只读可见文本，原文/身份/证据校验不变。提示词版本升demo-2，旧预测不原地升级。
- `policy.py`补财政预算、原油、汇率/兑美元主题触发及财政重点召回；公共预算收入/财政收入进入宏观数据候选。模型仍可低分未决，一级4/事件6上限及taxonomy不变。未修改财政新闻原始接受结果或将它自动当作纠偏gold。
- 硬口径测试覆盖：HTML长属性不吞导语、隐藏代码与注释不触发行业/兴趣、实体解码不伪造原始quote、纯代码/图片不调用模型、三个真实漏召回反例、低分不强制分类、财政政策讨论不误触发数据发布。假模型端到端验证App与Biz请求输入一致。
- CodeGraph explore覆盖预标注器、候选策略、文本清洗和调用者；实际核验已有清洗器仅正则去标签，不能隔离script/style内容，因此不复用其不匹配语义。新的HTMLParser只用于离线预标注，不改变现有回放清洗或Wealth API；保持App→Biz依赖。
- 本轮尚未重跑Prod真实NLI、未导入新任务、未实现界面动态联动或扩大样本；静态输入回归和假模型测试不能证明模型质量改善。下一步先准备新版本10条真实对照实验和表单简化方案；表单契约变更须单独确认，旧轮次继续保留。
- 验证：预标注聚焦14项；全部M1与三项架构护栏合计95项通过，文档完整性和diff检查通过。本轮7个文件的后续修正尚未提交。

### 6.8 同批十条真实对照结果（2026-10-03）

- 实验已冻结：`/data/disk/goldenshare/news-intelligence/m1/m1-review-v3-demo2-20261003`；逐条对照与已确认审核快照：`/data/disk/goldenshare/news-intelligence/m1/m1-review-v3-demo2-comparison-20261003-v1`。两者均完整13个制品校验通过。原10条身份、原文、input_hash和来源配额4/3/3不变，不覆盖旧预测、纠偏或Argilla。
- demo-2真实NLI23个请求，wall 21.712秒，子进程峰值RSS 1,389,636 KiB（约1.33GiB），代码树SHA `92fc040ccbf5575fbc32958b365308b86a256b3a415ad2da3fe399760bdc2929`。基线commit `5af2d34f`不包含本轮输入/候选修正，manifest的代码树SHA才识别实测代码。只使用冻结mDeBERTa，Qwen/Embedding/数据库调用为0。
- 5条机器字段值发生变化：原油主题由未决变为市场交易与价格；财政新增宏观数据发布事件；ETF与奇安信主题改为未决；涨停/创新药事件由预测观点变为政策发布。变化不能笼统当作改善。
- 分类仍存在明显问题：财政主题经济0.5732、劳动0.6259，仍选劳动；Claude科技0.3417仍未决；涨停文章仍未选用户确认的市场价格异动。财政候选漏召回已修，但主题模板、可见导语与全篇候选的一致性及歧义拒判仍需校准。原油行业词库未含原油，行业建议仍未知，未自动把已批准人工纠偏当作机器结果。
- 旧实验69.85秒与本次21.71秒受缓存、请求及输入差异影响，不宣称已验证性能优化收益。服务前/中/后active且NRestarts=0，结束无模型worker/llama-server；4个一秒间隔vmstat样本si/so=0，宿主机既有swap约978MiB。无全程swap/p95证据，不代表资源准入。
- 首次隔离启动包搜索路径缺失，模型未加载；使用显式HDD工具目录及PYTHONPATH后正常运行。工具路径 `tooling-v3-review-demo2-20261003-ns`，不部署生产代码，不安装或更改环境。
- 停止点：不扩大120条、不开始800条、不调低0.5阈值硬凑成功。先确认下述表单投影修订，再做同批小规模hypothesis与歧义回归；教学接受结果不是独立gold，质量指标仍NOT_EVALUATED。

### 6.9 表单投影简化提案（待用户确认，尚未编码/部署）

不变：17个一级主题、8个叙事二级、17个行业、15个关注方向、22个事件类型及业务标签code。仅改变Argilla的输入表示，从13题降为9题，不建设自定义前端。

| 新表单问题 | 对现有业务字段的投影 | 减少的矛盾 |
| --- | --- | --- |
| 审核动作 | ACCEPT/EDIT/UNRESOLVED；不预选 | 人工确认与机器建议分开 |
| 主主题或内容状态（单选） | 主题路径→CLASSIFIED；信息不足/边界不清/非新闻/拼接/异常→对应status与空topic | 不再独立填写主主题和内容状态 |
| 副主题（多选，含“无”） | 最多两个主题或空列表 | “无”明确清空，不是遗漏 |
| 行业领域或适用状态（多选） | 具体行业→SPECIFIC；无行业/未知为互斥控制项；跨行业可单选或附具体领域 | 不再独立填写industry_status；具体领域个数不自动推断跨行业 |
| 重点关注方向（多选，含“无”） | 标签列表或空列表 | 不再额外选clear_fields |
| 事件类型或适用状态（单选） | 22项→CLASSIFIED；不适用/证据不足/选项缺项→状态与空event，缺项另记LABEL_GAP | 不可能同时选择未知状态和确定事件 |
| 重要度档位 | HIGH/MEDIUM/LOW/UNKNOWN | 保留无法判断 |
| 无法判断原因 | 当前四类原因；必要时填写 | 缺项不伪装成原文不足 |
| 备注 | 原样留档 | 保留纠偏解释 |

“无/未知/缺项”是UI控制值，不新增taxonomy标签，导出时明确投影为空值和状态；机器空列表也投影成非空的“无”Suggestions，避免Argilla2.8拒绝空多选以及用户清空后字段消失。EDIT必须有完整核心答案，缺失不继承机器值；ACCEPT保持整份冻结建议的明确接受。核心问题由机器预填，是否可直接满足required校验必须用真实已登录界面验证，不能仅凭API设置宣称可用。

主副主题包含，以及行业“无/未知”与具体领域混选，仍由Biz校验捕获，不能承诺原生Argilla可动态禁用所有错误选项。新表单先只做10条冒烟与导出读回，不要求重标旧10条。新schema版本和新数据集名称单独冻结；v3旧数据不迁移、不覆盖，只保留历史读取入口。实现前需审计并一次性迁移新主链的schema、Suggestions投影、回答归一化、演示工具、CLI和全部测试，避免表单与导出两套口径。任何某轴缺项/未决均不作为该轴有效gold；不把表单简化等同于模型质量提升。

### 6.10 Qwen3.5-4B 直接筛选重要新闻试验（2026-12-04）

管理员授权后，在 Prod 新闻智能专用 HDD 下载并校验 llama.cpp 项目发布的 Qwen3.5-4B Q4_K_M 固定制品。Prod 直连 Hugging Face 主站超时，同一固定制品由 Hugging Face 官方 CDN 下载。实测文件为 3,032,091,584 bytes，SHA-256 与 [低层设计 §10.2.2](/Users/congming/github/goldenshare/docs/architecture/news-intelligence-digest-feishu-low-level-design-v1.md) 一致。沿用 llama.cpp b11146，单实例、4 CPU 线程、单并发、2,048 token 上下文，关闭思考模式。试验只读取既有 10 条冻结新闻样本，跳过 mDeBERTa 和 Embedding。现有 Qwen3-4B 权重继续作为历史基线。

| 检查 | 实测结果 |
| --- | --- |
| 输入覆盖 | 10 条有效记录。新闻快讯 4 条、新闻通讯 3 条、新闻联播 3 条。清除 HTML 后 10 条可见正文全部送入，截断 0 条 |
| 输出 | 10 条全部按结构返回，模型建议保留 4 条、普通 3 条、待核实 3 条 |
| 引文 | 2 条引文逐字匹配，其中保留 1 条、待核实 1 条。其余 8 条仅在统一全半角并忽略标点和空白后匹配。其中 7 条可唯一定位原文片段，1 条有多个可能位置。原始输出未改写 |
| 耗时 | 加载约 5.9 秒。10 条从首次启动到汇总耗时 308.0 秒。单条中位数 24.0 秒，最短 16.6 秒、最长 57.1 秒，包含单条输入整理和请求 |
| 资源与收尾 | 模型进程峰值 RSS 5,651,736 KiB（约 5.39 GiB），逐条采样的模型进程 Swap 最高为 0 KiB。同期宿主机 swap-in 增加 126 页，swap-out 增加 34,693 页，未测得其进程归因。Web、Ops Worker、Ops Scheduler 前后均运行且重启数未增加。试验进程退出，监听已关闭 |
| 旧人工结果 | 这 10 条中只有 3 条存在人工明确提交的重要度，其中 2 条低、1 条中，无明确高重要度。旧任务为辅助分类试审，这批样本不计算独立准确率或重大事件漏报率 |

本轮确认新版能在现有 Prod 运行，逐字引用要求下仅 1 条建议保留通过引文检查。格式归一化有助于定位原句，无法据此判断推荐理由或重要度是否正确。自动审核拦截了将新闻标题与导语读回本地的指令。实际完成了 Prod 原地的逐条结构、引文与样本身份复核，重要度和理由的人工逐条复核未完成。该轮不构成正式替换或最大窗口准入依据。

产物保存在 Prod 的 /data/disk/goldenshare/news-intelligence/m1/m1-qwen35-news-direct-20261204。其中 cases/ 为逐条记录，review.md 为原地查看的复核表，review-summary.json 和 normalization-audit.json 保存聚合与引文定位证据。原文及逐条模型输出留在 Prod。执行工具的隔离检查 5 项通过，覆盖损坏制品、无效响应、引文和空值处理、截断及恢复身份校验。

### 6.11 按管理员取舍调整提示词并复跑（2026-12-04）

管理员期望保留第 3、4、10 条，第 10 条必看。第二轮复用 §6.10 的 10 条新闻、模型和参数，核对两轮样本身份、输入哈希、送入正文长度完全一致，截断均为 0 条。对首轮执行工具做文件对比，只有系统提示词和结果目录发生变化。新提示词与固定输出语法的组合 SHA-256 为 `76da1e638e7b88e5365cddfe95183fa45e29340119f9ff080bb218e1173f242a`。

| 核对项 | 首轮 | 第二轮 |
| --- | --- | --- |
| 建议保留 | 1、6、7、10 | 3、4、7、10 |
| 普通 | 5、8、9 | 1、2、5、6、8、9 |
| 待核实 | 2、3、4 | 无 |
| 与管理员是否推送一致的条数 | 5/10 | 9/10 |
| 必看 | 首轮无此标记 | 无样本输出约定标记 |
| 引文逐字匹配 | 2/10，保留项 1/4 | 1/10，保留项 1/4。另 3 条保留项忽略格式后匹配，6 条普通项按允许口径留空 |
| 从首次启动到汇总 | 308.0 秒 | 341.4 秒 |

第 7 条仍为多选。首轮采用复牌涨停与此前披露的收购预案，第二轮转向正文后半段的医药工业规划、券商解读和公司进展，逐字引用的是华创证券对规划的解读。原文写明规划已于 9 月 18 日发布，文章是 9 月 21 日发布的行情综述。本批仍按管理员对整篇的明确取舍判定。第 10 条的理由正确识别了财政部公布的新全国性宏观数据，输出仍遗漏 `【必看】` 前缀，因此只记为保留。本轮未达到完整取舍和必看要求。该 10 条用于调整提示词，未做独立质量验收。

第二轮峰值 RSS 为 5,706,244 KiB，模型进程逐条采样的 Swap 最高为 0 KiB。试验退出后没有残留模型进程，监听关闭，Web/Ops 服务状态与重启数前后一致。两轮结果分别保存在 Prod 各自目录，第二轮目录为 /data/disk/goldenshare/news-intelligence/m1/m1-qwen35-news-direct-20261204-prompt-v2，`prompt-comparison.json` 含逐条读回和汇总。

### 6.12 固定第二轮提示词试跑另一批新闻（2026-12-04）

管理员随后确认原批第 7 条也可保留，因此 §6.11 的保留集合与修订后取舍一致。原批第 10 条仍漏掉必看标记。另取 10 条新闻试跑，沿用第二轮提示词、模型和推理参数。只读已有试标包及事件分组，未读原历史快照。新、旧批样本身份与旧回放已知事件分组均无重叠。新批次覆盖北京时间 2026-09-18 至 2026-09-23，新闻快讯 4 条、新闻通讯 3 条、新闻联播 3 条。冻结样本 SHA-256 为 `81548a5fd98f532530016e6fa65eb53618ee1626c7abd7e82c0b7af7f45b0c9e`。

10 条均完成一次调用。8 条保留、1 条普通、0 条待核实、0 条必看。第 5 条国安股份调研报道输出保留却缺少原文引文，按失败留档。9 条可解析结果均读入完整可见正文，失败条没有实际送入正文长度记录。8 条保留结果中 2 条引文逐字匹配，另外 6 条在忽略格式差异后能定位。第 4 条把媒体报道的 Anthropic IPO 计划当成公司正式公布，第 10 条把胡塞武装所称的袭击当成已确认。逐字或格式归一化匹配只核对引文本身。

管理员选择保留第 4、8、9、10 条。模型 8 条有效保留结果含全部 4 条，另外多选第 1、2、3、7 条。第 6 条模型判普通且未入选，第 5 条校验失败单列。本批保留判断包括隔夜全球要闻、高层双边会见、高层对国际青年交流的正式复信及地缘冲突进展。两条来源归属问题仍记录为理由错误。这次选择未另列必看，也未调整提示词。

本轮总耗时 431.5 秒，单条耗时中位数 36.3 秒，峰值 RSS 6,119,480 KiB。退出后未留模型进程，监听关闭，Web/Ops 服务状态和重启数前后一致。制品保存在 Prod 的 /data/disk/goldenshare/news-intelligence/m1/m1-qwen35-news-direct-20261204-prompt-v2-new-batch，`input` 保存冻结样本和校验，`cases` 保存逐条结果，`batch-review.json` 保存对照摘要。本轮无正式推送或上线结论。

### 6.13 合并取舍后复跑第二批新闻（2026-12-04）

按管理员明确的两批选项调整提示词，复用 §6.12 的 10 条原文、Qwen3.5-4B 权重及全部推理参数。逐条核对身份与输入哈希一致。本轮 10 条均送入完整可见正文，输出结构均通过。新提示词与输出语法的组合 SHA-256 为 `6616c0166bc0d87b3cae361a0e62da6207ee9fcc471b2d603c08baf13f56d6d9`。

| 检查 | 上一版 | 合并取舍后 |
| --- | --- | --- |
| 保留 | 1、2、3、4、7、8、9、10 | 1、2、4、8、9、10 |
| 普通 | 6 | 3、5、6、7 |
| 输出校验失败 | 第 5 条缺引文 | 0 条 |
| 必看标记 | 0 条 | 8、10 |
| 引文逐字匹配 | 3 条，其中保留项 2 条 | 保留项 3 条逐字匹配，另 3 条忽略格式后匹配。普通项按提示词留空 |

第 4、8、9、10 条全部选中，仍多选第 1 条早间精选和第 2 条国务院常务会议。第 1 条仍因综述内列出的事项而被保留。第 2 条模型仍把审议通过写成明确政策发布。第 8、10 条被额外标成必看，管理员对本批只指定了保留项，两条必看只记录为模型输出。

第 4 条模型注明特朗普的消息来自其表态，但将 Anthropic IPO 计划直接当成实质进展。原文是知情人士谈财务文件时间、其他媒体转述 IPO 或延至 11 月，稿件未引用公司确认。第 10 条模型准确抄录了双方称述的原标题，却在理由里写成「权威媒体确认沙特首都遭袭及联军拦截事实」。原文分别为胡塞武装所称的袭击和沙特主导联军所称的拦截，报道列出爆炸声与美方安全警示，未独立证实袭击命中。从输出结果看，本轮仍未满足仅保留目标四条及逐项注明消息来源与确认状态的要求。

运行总耗时 413.9 秒，单条中位 34.7 秒，模型峰值 RSS 6,120,092 KiB。结束后模型进程及监听已回收，Web/Ops 状态和重启数前后一致。结果及 `prompt-comparison.json` 保存在 Prod 的 /data/disk/goldenshare/news-intelligence/m1/m1-qwen35-news-direct-20261204-prompt-v3-new-batch。此批用于调整与复跑，没有独立质量验收。

### 6.14 新闻筛选 Agent 两批离线回放（2026-12-04 至 2026-12-05）

先补齐 [总体方案 §11.5](/Users/congming/github/goldenshare/docs/architecture/news-intelligence-digest-feishu-plan-v1.md) 与 [低层设计 §10.2.6](/Users/congming/github/goldenshare/docs/architecture/news-intelligence-digest-feishu-low-level-design-v1.md)，复用两批冻结原文、既有 Qwen3.5-4B 和模型适配器。在 Prod HDD 的 `/data/disk/goldenshare/news-intelligence/m1/m1-news-agent-20261204-v1` 串行回放 20 条。样本 ID、原文哈希和排序与各自最后一版旧结果逐项一致。新目录保存版本绑定、逐条阶段产物、资源摘要及 `comparison.json`；仅回读短标题、短结果和重点归属。代码、结果和运行边界限于本次离线试验，没有定时或飞书接入。

| 批次 | 旧版保留 | Agent 保留 | Agent 普通 | Agent 暂缓 | 必看 |
| --- | --- | --- | --- | --- | --- | --- |
| 第一批 | 3、4、7、10 | 4、7 | 1、2、5、6、9 | 3、8、10 | 无 |
| 第二批 | 1、2、4、8、9、10 | 2、8 | 3、5、6 | 1、4、7、9、10 | 第 2 条 |

第一批第 3 条把未来发布计划转为暂缓。第 7 条虽保留并识别了 ADC 项目进展，推荐理由却夹入“国际安全局势进展”。第 10 条进入溯源，模型两次用刊登方“央视网消息（新闻联播）”作为部分数据说法的说话人，且没有在该说法所引片段中定位到来源，最终暂缓。第二批第 2 条的筛选、溯源、复核均读入标题和全部 13 段正文，正文共 827 字。证据记录的是“审议通过”，简报按“重要政策正式发布”归类并标为必看。第二批第 1 条筛选响应未完整返回或解析失败，第 7 条溯源响应未完整返回或解析失败，均按暂缓统计。第 9 条在溯源引文归属校验失败。

第二批第 4、10 条第一步均判暂缓，未生成逐项归因简报。旧版第 4 条把 Anthropic IPO 计划当作实质进展，旧版第 10 条把报道当成确认袭击与拦截。按冻结原文人工复核，第 4 条中施密德为个人表态，财务文件最快可能数周内公布来自知情人士，IPO 推迟至 11 月为其他媒体报道，原稿未引述公司确认。第 10 条中胡塞武装称袭击利雅得及延布目标，沙特主导的多国联军称拦截一枚导弹，报道未独立证实命中。这两条人工复核未补进模型成绩。

共记录 20 条，模型生成调用 36 次（筛选 21、溯源 11、语义复核 4），耗时 1,837.39 秒，模型峰值 RSS 8,170,484 KiB，逐条采样模型 Swap 为 0 KiB。宿主同时段 swap-in 增加 108,237 页，swap-out 增加 156,794 页，未测得进程归因。退出后模型进程和监听已回收，Web/Ops 服务前后均 active 且重启数为 0。本地 84 项新闻智能测试及 16 项架构检查通过。按运行前的对照标准，两批取舍、必看和重点归因均未达到原预期。本次只反映这 20 条已知样本，不作为独立筛选准确率或整窗性能证据。

**管理员逐条复核（2026-12-05）。** 第二批第 2 条按重要政策发布类新闻判断，确认保留且标为必看。简报描述具体进展时写明会议审议通过了条例。第一批第 7 条的本轮结果不符合预期，其余结果可以接受。此次复核用于判断本轮取舍，第二批第 4、10 条实际止于初筛，未生成逐项归因结果。

### 6.15 第一批第 7 条事件分类和主体复核

按管理员要求只使用第一批第 7 条，绑定旧试验的样本 ID、输入哈希和原报道时间（北京时间 2026-09-21 18:42:08）。先更新 [总体方案 §11.5](/Users/congming/github/goldenshare/docs/architecture/news-intelligence-digest-feishu-plan-v1.md) 与 [低层设计 §10.2.7](/Users/congming/github/goldenshare/docs/architecture/news-intelligence-digest-feishu-low-level-design-v1.md)。冻结原文中，9 月 18 日为规划发布时间，FDA 临床试验申请获批由 Acepodia 宣布，博腾股份是项目服务伙伴。

第一次试验 `m1-news-agent-20261205-case07-review-v2` 的逐项复核合并回复达到 640 token，最终暂缓。第二次 `m1-news-agent-20261205-case07-review-bounded` 的四项分类完整返回，两项临床和商业化进展均不再标为国际安全，但复核仍用博腾股份作获批事件的主体，合并溯源又触及回复上限，最终暂缓。随后将溯源拆为逐事件执行，并且独立判定实际主体。程序按同事件核对两次主体认定；不同则暂缓该事件，其他候选独立复核。90 项本地新闻智能测试通过，包括新闻原文同句出现服务商与获批方的反例、错误候选不影响其他候选的回归，以及第二批第 2 条“审议通过且必看”的正向用例。第二批第 2 条没有在 Prod 重跑。

最后一次隔离回放 `m1-news-agent-20261205-case07-review-subject` 只运行同一个样本，**最终暂缓，未生成简报**。四项事件复核均返回完整。Acepodia 的 FDA 临床试验申请获批和凯莱英的 ADC 商业化进展均复核为行业或公司实质进展，没有国际安全分类。Acepodia 与博腾股份的角色在独立溯源中分别写对，但输出把证据编号当成转述来源，未通过来源检查。凯莱英主体填对，溯源输出混入博腾股份的另一项进展，未通过事件证据关联检查。9 月 18 日发布的医药工业规划仍被模型列为候选，其溯源未找到有效发布主体，最终未成为理由。康龙化成产能布局及投产计划判为普通。复跑记录可以区分“候选有看点”和“最终简报通过”，本条仍存在来源字段和证据绑定的质量问题。

最后一次共生成 11 次（筛选 1、事件复核 4、溯源 6），耗时 539.26 秒，模型峰值 RSS 为 6,608,752 KiB，采样模型 Swap 为 0 KiB。三次试验均回收模型监听，Web/Ops 状态一致。无调度或飞书调用。

### 6.16 第三批冻结新闻复跑（2026-12-05）

管理员接受上一轮结果后，按 [总体方案 §11.5](/Users/congming/github/goldenshare/docs/architecture/news-intelligence-digest-feishu-plan-v1.md) 和 [低层设计 §10.2.8](/Users/congming/github/goldenshare/docs/architecture/news-intelligence-digest-feishu-low-level-design-v1.md) 另挑 10 条。既有有界试标包按 ID、输入哈希、规范化标题和正文以及 135 个已知事件组排重。新批覆盖 9 月 18 日至 23 日，新闻快讯 4 条、新闻通讯 3 条、新闻联播 3 条。输入 SHA-256 为 `053f8c92389baf8c6ff8d6a6bba1b9eaa21a7c13cc7b915d28f6fbe5d3c8bd57`。Prod 运行前逐字对照 `screening_agent.py` 和两个 Skill 与 §6.15 最终试验一致；权重和推理参数也一致。此次只新添冻结批次入口，没有借该批结果改筛选口径。

10 条全部有记录，保留 0 条、普通 3 条（第 6、9、10 条）、暂缓 7 条、必看 0 条。第 1、3、4、5、8 条的初筛输出达到 320 token 预算，整条未得到可用分类。第 2、7 条进入溯源，最终均因来源证据未通过而暂缓。第 2 条原文是政治局决定修改文件稿后提交五中全会审议，事件复核将未来的审议写成已经通过；第 7 条原文支持智元发布落地案例视频，逐事件溯源又混入两部门 6 月的专项行动，返工还将证据编号当成转述来源。正式简报复核无调用。这批主要暴露了初筛回复截断、政策动作阶段错读和来源证据不匹配，暂缓条目仍需业务复核。

隔离目录为 `/data/disk/goldenshare/news-intelligence/m1/m1-news-agent-20261205-third-v1`，保存输入、逐条原始结果与 `comparison.json`。用时 1,082.36 秒，生成调用 19 次（初筛 11、事件复核 4、溯源 4），模型峰值 RSS 6,910,492 KiB，采样模型 Swap 为 0 KiB。模型和运行入口均退出，监听关闭，Web/Ops 服务前后状态一致。90 项本地新闻智能测试和文档检查通过。

### 6.17 第三批初筛、政策阶段和证据范围复跑（2026-12-05）

按 [低层设计 §10.2.9](/Users/congming/github/goldenshare/docs/architecture/news-intelligence-digest-feishu-low-level-design-v1.md) 修改初筛响应格式、截断分段恢复、原文政策动作校验和逐事件溯源范围。初次复跑第 1 条截断后分段时，模型给出 `VERIFY` 并列 8 个候选，保留诊断后终止该隔离进程并回收监听。响应语法约束修正后，在 `/data/disk/goldenshare/news-intelligence/m1/m1-news-agent-20261205-third-retest-checked` 重跑全部 10 条，原顺序、快照 SHA-256、每条 ID 与输入哈希均相同。

| 条目 | 旧结果 | 复跑结果及停点 |
| --- | --- | --- |
| 1 | 暂缓 | 暂缓；初筛截断后两段完整，复核找不到主体对应证据 |
| 2 | 暂缓 | 暂缓；政策阶段复核为拟提请审议，来源校验仍失败 |
| 3 | 暂缓 | 暂缓；初筛完整，后续候选复用了编号 |
| 4 | 暂缓 | 普通；筛选理由为假日休市及例行会议 |
| 5 | 暂缓 | 暂缓；按输入长度分段并完成初筛，后续事件类型或内容失效 |
| 6 | 普通 | 普通；日常网络安全宣传 |
| 7 | 暂缓 | 暂缓；智元视频候选通过复核，另一候选复用了编号，整篇未进入溯源 |
| 8 | 暂缓 | 暂缓；初筛完整，后续候选编号与该次调用不符 |
| 9 | 普通 | 普通；例行国防教育宣传 |
| 10 | 普通 | 普通；例行报道与日常产业动态 |

旧批五条因初筛截断暂缓，复跑十条均完成初筛。新批第 1 条仍触及一次回复上限，随后两个子段均完成。整批保留 0、普通 4、暂缓 6。第 2 条的原文动作锚点为“拟提请二十届五中全会审议”，复核已修正政策阶段。模型在事件复核把拟接收审议的五中全会列为主体，溯源提取出作出提请决定的政治局，但部分来源没有出现在所引片段，最终未出简报。候选编号的输出故障另外留档。

完整回放用时 1,240.06 秒，生成 25 次（初筛 15、事件复核 8、溯源 2），模型峰值 RSS 6,725,780 KiB，采样模型 Swap 为 0 KiB。运行后监听关闭，Web/Ops 状态一致。95 项本地新闻智能测试及 16 项架构检查通过。旧批第二批第 2 条“审议通过且必看”由本地回归核对，此次 Prod 仅使用第三批。

第 7 条另在 `/data/disk/goldenshare/news-intelligence/m1/m1-news-agent-20261205-third-retest-focus-07` 对整批已通过复核的智元候选补验。样本和片段与整批一致，两个溯源请求只收到并引用第 2、3 段，均未混入六月份两部门专项行动或该段编号。第 2 段明确写智元发布案例视频；第 3 段描述视频内容，模型单引第 3 段却写成“智元说”，而该段没有写明说话主体，故仍暂缓。补验耗时 103.51 秒，只执行该候选的溯源及必要返工，未改整批处置。进程和监听已回收，Web/Ops 状态一致。

### 6.18 按六类关注规则复跑第三批（2026-12-05）

按管理员确认的偏好更新 [总体方案 §11.6](/Users/congming/github/goldenshare/docs/architecture/news-intelligence-digest-feishu-plan-v1.md) 与 [低层设计 §10.2.10](/Users/congming/github/goldenshare/docs/architecture/news-intelligence-digest-feishu-low-level-design-v1.md)，启用隔离版 `six-interests-v1`。在 `/data/disk/goldenshare/news-intelligence/m1/m1-news-agent-20261205-third-interests-v1` 对第三批同一快照 SHA-256 `053f8c92389baf8c6ff8d6a6bba1b9eaa21a7c13cc7b915d28f6fbe5d3c8bd57` 执行模型事实提取和原文规则核对。十个样本 ID 和输入哈希均与前次相同。人工判断只在输出对照时使用。

| 条目 | 人工 | Agent | 通过规则的事件或观察理由 |
| --- | --- | --- | --- |
| 1 | 保留 | 保留 | 模型找到美国与丹麦、格陵兰签署安全协议，正文第 4 段支持 |
| 2 | 保留 | 保留 | 正文第 5 段支持政治局决定修改文件稿后提请五中全会审议，阶段为待审议 |
| 3 | 保留 | 保留 | 正文第 4 段支持欧盟成员国就延长对俄制裁三年达成一致 |
| 4 | 保留 | 保留 | 正文第 4 段支持商务部发言人发布何立峰率团赴美经贸磋商的正式安排 |
| 5 | 观察 | 观察 | 绝味食品说明新业务仍在模式验证，门店案例收为行业观察 |
| 6 | 普通 | 普通 | 例行网络安全宣传 |
| 7 | 观察 | 观察 | 原文支持智元发布商用案例视频，作为产业观察 |
| 8 | 必看 | 必看 | 模型找到正文第 14 段的日本央行决定，政策利率由 1.0% 上调至 1.25% |
| 9 | 普通 | 普通 | 例行国防教育活动 |
| 10 | 普通 | 普通 | 既有战略落实和地方发展综述 |

首次读回发现第 1、2 条把重复出现在正文开头的括号标题也作为证据。修正重复标题处理后，另在 `/data/disk/goldenshare/news-intelligence/m1/m1-news-agent-20261205-third-interests-evidence` 校验原始快照、身份、原文编号和模型返回，重新执行证据规则，不另调用模型，保留首次实跑。两条各由两个证据项减到一个。最终第 1、8 条来自模型提取后通过原文核对，第 2、3、4 条由确定性原文规则补召回。十条对照一致，第 8 条为唯一必看；本批无突发或关注范围外的入选事件，相关逻辑仅经过本地正反回归。

本轮 10 条耗时 1,013.01 秒、21 次模型生成，所有样本均有事实提取记录，无未恢复的提取错误。模型峰值 RSS 7,070,776 KiB，采样模型 Swap 为 0 KiB。批次退出后，模型进程和监听回收，Web/Ops 状态一致。105 项新闻智能测试、16 项架构检查、文档检查通过。未接入定时和飞书。

### 6.19 按同一关注规则回放第四批并发送一次飞书播报（2026-12-05）

按 [低层设计 §10.2.11](/Users/congming/github/goldenshare/docs/architecture/news-intelligence-digest-feishu-low-level-design-v1.md) 排除前三批 30 条冻结样本、相同原文和已有同事件组，抽出日期覆盖 9 月 18–23 日的 10 条（新闻快讯 4、新闻通讯 3、新闻联播 3）。冻结快照 SHA-256 为 `dc3394c00ab518d46af7e3a48c0f33fef548ed8907cc298cab5d78ba041421f2`。复用上一批校准后规则、Skill 与模型；只改此次抽样种子和排除清单。

Prod 隔离目录 `/data/disk/goldenshare/news-intelligence/m1/m1-news-agent-20261205-fourth-interests-v1` 保留输入和逐条结果。完成 10 条，保留 1 条（第 1 条金融界报道美国与丹麦及格陵兰签署安全协议）、普通 9 条，无必看、观察、暂缓、突发或范围外触发。此次第 1 条的样本身份和已有事件组与第三批不同，但报道的是第三批第 1 条同一协议，既有分组没有识别这两家媒体的同一事件。第 10 条《国内联播快讯》含最高人民法院发布民刑交叉司法解释，Agent 仍判普通，留作政策规则漏选复核。耗时 296.83 秒，模型调用 10 次，无提取错误。模型和监听已回收，Web/Ops 服务状态一致。

管理员明确授权后，按本批唯一 `KEEP` 事件发送一条飞书富文本播报，标明历史回放、报道出处以及该事件在第三批曾出现。首次在本机 TLS 证书验证阶段结束，未提交 HTTP 请求；显式使用本机系统根证书后，飞书返回 HTTP 200、`code=0`，一次正式请求获受理。此为手动发送，隔离回放入口和调度不变。文档仅留发送状态。
