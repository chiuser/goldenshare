# Goldenshare 新闻原稿清洗一期低层设计 v1

2026-12-07 编制。方案一致性与开工条件见 §8。本稿规定拟实现的代码行为，运行数据仍以现有代码和冻结快照为准。

上位依据为[新闻原稿清洗总方案](/Users/congming/github/goldenshare/docs/architecture/news-intelligence-cleaning-plan-v1.md)。自动补证的出站边界沿用[新闻 Agent 原低层设计](/Users/congming/github/goldenshare/docs/architecture/news-intelligence-digest-feishu-low-level-design-v1.md#L569)。

## 1. 实施边界

新闻快讯、新闻通讯从现有冻结快照进入同一个 Biz 清洗入口。每篇得到可空的显示标题、可回查的段句、原始 `src` 与展示名、原稿来源线索和正文状态。清洗规则确定即可运行。版式接线包括标题与摘要去重、空标题处理和中文渠道名。

原始 Raw 数据、Serving Light 视图及快照内容由现有生产入口提供。清洗输出写入现有运行结果。新闻分类、跨批去重、模型策略、评分阈值、出处核对标准、批次调度、发送协议和回执机制由相应阶段继续负责。本文涉及回放恢复的是同一批次、同一输入和同一版本的结果复用。午报发现的超时积压和自动续跑属于另一项工作。

## 2. 现行调用链与修改边界

| 入口或消费者 | 已核对的实际行为 | 一期接入 |
| --- | --- | --- |
| `live_shadow_query.read_new_articles` 和 `live_shadow.materialize` | 两来源按发布时间只读。快讯没有 URL，通讯有可空 URL。原稿 JSON 包括读入阶段的 `display`，空标题时这个值可能是正文整行。账本与快照使用 SHA-256 校验。 | 保留读取字段、快照生产者、哈希、文件位置和实际发布时间。`display` 保留在已有快照合同里，清洗不把它作为标题输入。 [来源投影](/Users/congming/github/goldenshare/src/biz/queries/wealth/news_intelligence/live_shadow_query.py#L13) · [快照落盘](/Users/congming/github/goldenshare/src/scripts/news_intelligence_live_shadow.py#L57) |
| `window_replay.load_articles`、`Article.from_row`、`run_frozen`、`run_round` | 先校验哈希、构造 `Article`，再检查重复 ID。正常定时在 `run_frozen` 加载一次，进入 `run_round` 再加载一次。`Article.from_row` 当前复用预标注的压平文本。 | 验证快照后只清洗一遍，向筛选传入同一批已清洗的 `Article`。单篇无可见文本作为一条结果。 [快照加载](/Users/congming/github/goldenshare/src/scripts/news_intelligence_window_replay.py#L79) · [定时接线](/Users/congming/github/goldenshare/src/scripts/news_intelligence_scheduled_shadow.py#L33) |
| `formal_events`、`extract_batches`、`review_sections` | 规则读取 `Article.sections`。模型请求带各稿件的 `S` 编号，按同稿编号校验，输入超限时按稿或按编号拆分。评分路径会用标题当缺正文稿件的临时输入。 | `S` 仍由正文产生。小标题只作上下文。仅标题使用单独的候选输入视图，进补证前不能生成待发。 [规则入口](/Users/congming/github/goldenshare/src/biz/services/wealth/news_intelligence/window_screening.py#L118) · [合批与拆分](/Users/congming/github/goldenshare/src/biz/services/wealth/news_intelligence/window_screening.py#L262) |
| `evidence_recovery` | `prefetch_evidence`、`recover_event`、`_verify` 都通过 `article.display` 取标题。原始 `source` 是 `SOURCE_DOMAINS` 的查询键。 | 显示标题与补证参数显式分开。有效标题用于现有搜索，原始 `source` 继续供域名查找。核对条件、判断阈值和出站规则见 §5.3。 [补证入口](/Users/congming/github/goldenshare/src/biz/services/wealth/news_intelligence/evidence_recovery.py#L220) |
| `results.json`、`pending.json`、`ShadowLedger.finish_batch` | `results` 按稿件 ID 保存。定时把结果投影到既有账本。`finish_batch` 以条数完整、无技术失败、无 `unresolved` 或 `VERIFY` 判断完成。待发以现有事件键登记。 | 增加逐稿清洗字段和单稿不可用结论。沿用原表、原文件和完成判断。原稿字段、待发幂等键与卡片冻结机制不改。 [逐稿结果](/Users/congming/github/goldenshare/src/scripts/news_intelligence_window_replay.py#L176) · [批次完成判断](/Users/congming/github/goldenshare/src/app/runtime/news_intelligence/scheduled_shadow.py#L107) |
| `digest_items`、`feishu_delivery.card_item`、`feishu_card` 和预览脚本 | 即时标题与摘要各渲染一次。固定档正文第一行现在只取标题，已即时发过的条目不携带 `evidence`。离线预览单独映射中文渠道。 | 无标题时渲染现有证据文本一次。固定档即使该事实已发过即时卡，也保留无标题记录的事实文本。预览与正式卡片共用中文渠道映射。 [固定档组装](/Users/congming/github/goldenshare/src/biz/services/wealth/news_intelligence/scheduled_screening.py#L82) · [正式卡片输入](/Users/congming/github/goldenshare/src/app/runtime/news_intelligence/feishu_delivery.py#L20) · [预览](/Users/congming/github/goldenshare/src/scripts/news_intelligence_feishu_cards.py#L32) |

CodeGraph 已核对 `run_round → load_articles → Article.from_row`、证据编号、固定档组装与卡片调用，实际消费者再用符号搜索和代码复核。Argilla、预标注、早期 Agent 对照回放和外部网页读取使用的 `build_review_input` 或 `evidence_sections` 保留各自现行输入合同。固定档实验的向量去重脚本消费自己的冻结载荷。此次改动不增加 Web/API、前端、数据集或 Ops 任务合同。

## 3. Biz 清洗模块和类型

新增 `src/biz/services/wealth/news_intelligence/cleaning.py`，通过 `Article.from_row` 接入。模块只处理内存中的单稿文本和字段，与执行入口和网络分离。

| 名称 | 指定接口与约定 |
| --- | --- |
| `CLEANING_VERSION` | 初版用 `news-cleaning-v1`。随运行清单保存。标题、来源或原文定位规则变化时变更版本。 |
| `clean_article(title: str, body: str, source: str) -> CleanedArticle` | 固定顺序详见 §4。`source` 接收原稿 `src` 的字符串视图。原始来源值仍由原快照与 `Article.source` 提供。对可解析内容没有标题、正文或指定归属的情况返回明确结果。 |
| `source_display_name(source: str) -> str` | 将现有预览 `_SOURCES` 的九项相同映射迁到这个模块。准确映射 `sina` 等已确认的键。已是中文和表外非空值沿用，空值显示「来源未标注」。历史待发缺新字段时由展示入口调用同一映射。 |
| `RawSpan(field, start, end)` | `field` 为 `title` 或 `body`，从零起算，按 Unicode 字符位置记录左闭右开区间。只引用冻结原始字符串。`id` 和快照哈希由 `Article` 与批次清单提供。 |
| `TextBlock` / `EvidenceSentence` | 块包含顺序号、角色、可见文本和原文范围。角色为标题类上下文或正文。证据句包含全稿内连续的 `S` 编号、所属块编号、文本、原文范围。一个句子可带多个有序范围。独立小标题有块号及 `H` 上下文编号。 |
| `SourceNote` / `RemovedSpan` | `SourceNote` 含类型、原文值、可识别的媒体或机构名及范围。类型包括电头、署名、数据出处、具名发言线索。`RemovedSpan` 含去除原因及原文范围，记录重复标题、可分离电头或署名、页面推广及占位符。原文仍以快照为准。 |
| `CleanedArticle` | 字段为 `display_title: str | None`、`title_origin`、`title_spans`、`source_display`、`body_state`、`blocks`、`sentences`、`source_notes`、`removed_spans`、`compare_text`。`title_origin` 取原字段、首部括号标题、明确 HTML 主标题或缺标题。`body_state` 取 `BODY`、`TITLE_ONLY`、`NO_VISIBLE_TEXT`。 |

`Article` 增加尾部 `cleaned: CleanedArticle | None = None`，现有用位置参数构造的单元测试仍可直接建立测试稿。生产和冻结回放只能通过 `from_row` 提供 `cleaned`。该方法显式填入 `display=cleaned.display_title or ""`、`sections={s.number: s.text for s in cleaned.sentences}` 及 `title_only`。这样保留现有字符串字段与 `dict[int, str]` 消费合同，清洗结果仍能用空值表达无标题。`Article.source`、`published_at`、`original_url`、`id`、`number`、`representative` 分别沿用已有字段。清洗产物不承载新闻类别、重要性、确认结论或模型分流标签。

## 4. 清洗执行顺序和规则

### 4.1 可见文本与原文位置

1. 用 `_visible_blocks(raw, field, source)` 提取有顺序的块。纯文本在已有换行处形成块。HTML 以 `p/div/br/li/h1`–`h6` 等结构标签形成边界，内联标签保留前后文本顺序。图片无可见文字时不造句。脚本、样式、模板的内容及注释丢弃，标签属性不出现在证据里。对纯文本中的 `<INR=IN>` 等行情标识保留字面值。只有已知 HTML 标签才按标签语义消费，无法确认的角括号表达保留。
2. 标准库 `HTMLParser(convert_charrefs=False)` 逐个回调。预先计算原文各行的起始字符位置，以 `getpos()` 求原始起点。数据回调保存连续区间，实体回调从原位置取可识别实体并解码，解码后的字映射到原实体区间。内联标签和连续空白造成的显示间隔可以归一为单空格。紧邻的普通字符范围连续合并，跨标签或移除片段时保持多个区间。通过原文片段重新提取和拼接验证可还原证据，定位时使用原始范围。 [Python 3.13 HTMLParser 文档](https://docs.python.org/3.13/library/html.parser.html)
3. 对 12:15 同花顺已观测页面，仅在唯一且边界明确的 `div#contentApp` 外，剥离具有 `bottomSign` 类的关注推广段。容器不完整、有多个候选或推广其实位于文章容器内时保留文字。解析器遇到未显式关闭的网页标签时，保留已经提取的正文并关闭当前文本块。无法确认结构所属时不按容器规则删除。
4. HTML `h2`–`h6` 在存在紧随正文时作为小标题。像真实样本中独立加粗的「小知识」有单独块和后续解释段，可作为上下文。缺少后续正文的孤立块或普通短段落仍保留为可见正文。小标题与紧随后文关联，独立编号，保持事实句和它的边界。

### 4.2 标题、来源与可移除内容

按以下优先级处理，所有删除只作用于清洗视图。标题选择、来源提取可以由单元测试分别调用私有函数。

| 顺序 | 规则与反例 |
| --- | --- |
| 1. 可用原标题 | 保留明确的标题字段。仅栏目标签、电头文字及明确等于「首部可提取标题＋正文」的整行值不视为独立标题。原文正文首个完整句或首部 `【标题】` 的内文与原标题一致时，只去该范围。比较只剥外层成对括号、首尾空白和明确作为边界的句末 `。！？`，不抹掉正文中的数字、否定、条件、时间和内部分隔符。`【原标题】随后正文` 只剪到 `】`。无括号时须吻合第一完整分句或独立段。`原标题，称明日恢复通行` 须整句保留。 |
| 2. 从原稿提取标题 | 标题字段缺失时，首部明确的 `【标题】` 可提取。当前位置已明确是文章主标题的 `h1` 同样可用。正文中的普通 `<strong>`、多个无法区分的 `h1`、站点名及栏目标签不提升为标题。已知纯栏目标签如独立的「快讯」可以拒绝作为标题，其他有疑问的括号内容保留在正文。明确的独立标题与括号内容不同，则保留两者。 |
| 3. 保留无标题原貌 | 前两步均取不到标题时输出 `display_title=None`。单句和多段都保留正文、事件限定词和来源原句，不把第一个句子或来源名填入标题。 |
| 4. 明示电头与署名 | 只从正文起始边界提取经真实样本核准的格式，如具名媒体加「月日/电」、具名媒体「消息，」和明确地点后接「消息：」。尾部署名由独立署名块或文末独立括号匹配。初始文字形态的正例为财联社电头、证券之星电头、萨那地点提示、新华社署名。具名媒体以已确认九个中文名及实际署名媒体为依据。地点词由冻结样本验证后纳入规则，任意 `X消息` 不作为万能匹配。仅在边界明确时迁出并记录其原文范围。 |
| 5. 数据与发言线索 | 从明确的「本文数据来源于」等原句提取可见数据出处，从「据某具名机构消息」和「某具名机构表示」等句记录原文线索，原句继续留在正文。诸如「据交易所数据显示」的表述保留为原文线索，机构名留空。媒体名、电头日期、发言者和数据出处分别记录。缺项留空，保留多项独立出处。 |
| 6. 分隔符和分句 | 在确认标题重复时识别 `标题\|`和「括号标题后只剩竖线」这两类已见占位。单独只有分隔符的块丢弃。正文里的 `A\|B` 保留。对有效正文在各块内按 `。！？` 等明确边界分句，小数 `3.5`、百分比、原有符号照原文保留。日常段落靠真实边界编号，避免把下一段并入上一句。 |

首版 `_split_source_notes` 使用以下明确的边界。媒体电头要求匹配批准的九个渠道中文名或已验真的「新华社」「央视新闻」「证券之星」，后接 `月日＋电` 或 `消息` 及逗号、冒号或独立行结束。地点式电头首版支持已经验真的 `萨那消息：`，其余保留原文，后续可用独立样本增加。媒体尾署要求出现在正文最后的独立行或独立的一对括号内。`<p><strong>小知识</strong></p>` 作为同花顺样本中具有明确标记的上下文块。标题型、媒体型和地点型匹配使用各自的分支。

最后计算正文状态。有实际正文返回 `BODY`。有可用标题但正文仅是重复或占位返回 `TITLE_ONLY`，`sentences` 和 `compare_text` 为空。标题及正文均无可用文本返回 `NO_VISIBLE_TEXT`，写下可审阅原因。`无标题` 与 `无可用文本` 是两个条件，有正文的无标题稿仍返回 `BODY`。

`compare_text` 由有效的清洗块按原顺序拼接，每个块用换行分隔，保留正文分句边界与有意义的标题类上下文。既有同批判等只比较完全一致的非空值。日期、数值、否定词、留在正文的来源谓词等有区别时不会因同一主题合并。保存重复稿自己的清洗结果，引用模型证据时记录它来自哪篇原稿。第一期不加模糊匹配或跨批索引。

## 5. 现有运行链路接入

### 5.1 批次加载、落盘和状态

1. `load_articles(snapshot, digest)` 单次读取快照，先校验字节哈希与 JSON 顶层类型，再确认所有记录的必需字段及身份唯一，然后逐篇调用 `Article.from_row`。现有有效合同包含 `id/source/published_at/title/body/representative`。旧冻结回放可以没有 `original_url`、`source_type`，且 `display` 只保留在快照里。最新生产者已把 SQL 的空标题或正文投影为空字符串，加载层不将无此字段或类型错误当空稿。发布时间继续接受当前时区明确的 ISO 时间串。
2. `run_round` 的既有位置参数保留，新增可选的内部参数接收已加载窗口。窗口包含快照 SHA-256 和 `Article` 序列。对比 `binding["snapshot_sha256"]` 后使用。同一版本内 `run_frozen` 加载一次并传入 `run_round`，直接调用 `run_round` 的回放入口同样可自行加载。冷、热对照各自计量清洗时间，不能把重复加载的消除混进热轮吞吐。
3. `run_round.save` 把原稿 ID、`source`、`source_display`、标题及其来源、保留段句和原文位置、`body_state`、结构化来源、去除记录写回既有 `results.json` 的 `cleaning` 字段。对 `NO_VISIBLE_TEXT` 在分流前写 `decision="NO_VISIBLE_TEXT"`、`route="cleaning"`、`unresolved=False`、`events=[]`，评分模式下 `score=None`。它计入输入及已处理总数，单列 `no_visible_text`，不参与分数分布和播报。已有 `finish_batch` 及 `digest_items` 的完成和选稿判断可承接该结论。
4. 加载时先保留 `NO_VISIBLE_TEXT` 的稿件 ID，到汇总时按原稿计数。全为 `NO_VISIBLE_TEXT` 的批次在启动模型前识别。直接以 `server=None`、`model_ready=started`、`news_reader=None` 调同一 `run_round` 落盘和读回，`run_round` 在分流前记录这些单稿结果，不创建模型调用。定时和独立回放的冷、热入口都接这个条件。混合批内的其他稿照常筛选。快照不一致、输入合同错误、解析器的未预期异常或写入失败沿用技术失败，不能用 `NO_VISIBLE_TEXT` 代替。
5. `save` 从传入的本稿重新生成 ID、顺位、标题、来源和 `cleaning` 元数据。合并时这些值优先于传入的筛选结论，尤其要覆盖 `duplicate_of` 路径从代表稿复制的元数据。重复稿复用既有事件与评分时，`evidence_input_id` 指向代表稿。一般原稿的 `refs` 从 `evidence_input_id` 对应的 `cleaning.sentences` 反查，补证外页的 `refs` 仍由 `evidence_source` 标识，区分两份编号空间。

### 5.2 模型输入、仅标题与保留正文

`screening_agent.extract_batches` 增加可选上下文映射，内容按 `article.number` 和正文 `S` 号索引。构造当前分块请求时，只在所属正文之前写 `H` 编号和小标题内容。子批只带自己覆盖的段关联上下文，不拼入另一稿。同一个小标题在一份请求内只写一次。`grammar`、`validated` 与 `review_sections` 仍只接受实际送入的正文 `S` 编号。`importance_scoring.extract_batches` 转传该参数。原有分流规则继续检查 `Article.sections` 和适用的显示标题，不使用 `H` 本身认定事实。

`TITLE_ONLY` 的原稿 `Article.sections` 始终为空。评分入口在准备 `formal_events` 和 Qwen 输入时构造临时候选视图，把标题置于临时编号 `1`。对这一路径得到的规则事件和模型事件，在调用任何 `pending_messages` 前统一置 `eligible=False`、`urgency="REGULAR"`，保存原分项供现有 `needs_recovery` 判断。达到当前补证条件时，仍由 `evidence_recovery` 核对同一进展。只有 `_replace` 用对应外页证据得到的结果才可生成待发，未成功按业务待补证记录。写入 `results.cleaning` 的正文仍为空，标题可通过 `title_spans` 回查。未启用评分补证的旧回放模式以 `PENDING_EVIDENCE`、`unresolved=False` 保存仅标题业务状态，不创建待发。对 `BODY` 且显示标题为空，正文与编号照常进入现行筛选路径。

### 5.3 补证字段接口

- `prefetch_evidence` 和 `recover_event` 使用同一个公开查询词来源，即有效的原稿标题或明确提取到的原稿标题。继续使用现有 `title_query()` 和 `article.source`，阈值、源站规则、并发和失败归因沿用现行入口。
- 显示标题为空但有已允许的原稿 HTTPS 链接时，先按现行条件读取该链接。将 `title_query(article.display)` 作为可空的公开标题参数传给 `_verify`。无标题时，本地匹配词取现有候选 `event["evidence"]` 起首 250 字，沿用现有复核载荷的长度，标签注明「原稿事实线索」。词面重合仍调用 `title_overlap`。缺真实标题时，依赖精确标题的候选捷径保持关闭。该事实线索留在本机模型和载荷中，不作为 `reader.search` 或缓存预取的查询。
- 标题为空且没有可用原稿链接时，现有补证状态记录缺可用标题或原稿链接的原因，保留人工可追踪的候选。这样延续原低层设计的「外部只接收已发布标题」，消除原来以正文首行充作 `display` 时造成的出站混用。此情况可能少一次现行旧版能发出的搜索请求，验收单列有无原稿链接与是否确实发出请求，不调整高分标准或来源审核规则。 [现行外部边界](/Users/congming/github/goldenshare/docs/architecture/news-intelligence-digest-feishu-low-level-design-v1.md#L569)

### 5.4 来源显示和卡片正文

- 逐稿结果和新 `pending` 增加 `source_display`。`digest_items` 传递这个字段与现行选稿字段。`card_item` 对来自同一事件的 `evidence_source.credit` 沿用原有优先级。实际显示采集渠道时使用 `source_display`。旧待发没有此字段时使用同一套映射从 `source` 读出显示名。手动预览脚本删除自己的 `_SOURCES` 副本，使用共享映射，同时保留操作者显式指定的标题和摘要。
- 即时卡标题为空时省略粗体标题块，已核对的事实文本在正文区出现一次。标题存在时，摘要等于标题时省略摘要。摘要以同一标题开头且有整句、独立行或括号边界时只移除那一段标题，带数字或限定词的事实句仍完整显示。`NewsCardItem` 末尾增加 `summary_limit: int | None = None`。`card_item` 传入完整证据和现有上限 350，手动预览沿用自己的摘要字段。Biz 卡片内部先比较原文及剥离重复，再按 `summary_limit` 截取，然后调用 `_text()` 转义。消息大小检查沿用现有入口。
- 固定档有标题时维持当前版式。标题为空的入选事件，用已有事实证据作为普通正文行，保留时间和来源。`digest_items` 即使见到 `instant_accepted=True` 也为此类条目传递 `event.evidence`。已有证据字数上限作用于展示，正文空标题仍留空。这是可空标题的渲染分支。分组、排序、15 条上限、即时判重及冻结卡片行为均沿用现有实现。联播原稿分支、卡片签名和回执处理不经过这个分支。

## 6. 持久化、性能和回滚

**读写与续跑。** 继续使用已有版本目录、隔离运行目录及 `manifest.json/results.json/pending.json`，清洗元数据随结果写入。正常运行和隔离回放的 `binding` 都加入 `cleaning_version` 和 `cleaning.py` 的文件哈希，有改变执行结果的 Python 文件均列入现有 `code` 指纹。已有轮次使用原绑定和原版本恢复。用新版对相同快照验收时另选原有回放入口的新运行目录。快照写入时的既有账本事务继续负责保存输入及已见标识。

**中断处理。** 复用现有运行时 `write_json` 的临时文件、同步、原子替换和目录同步。已落盘且与绑定相符的逐稿结果可以读回。清洗本身可用原快照重算，已有待发沿用原键和已冻结载荷。终止信号、技术失败和读回缺项沿用现有退出分支，未完成的档次仍待齐备。运维上切回旧版时使用原运行目录与原绑定，旧版不会读取新版的中间文件。正式旧状态和卡片保留供排查。

**性能验收。** 现行整批目标 `TARGET_SECONDS=600`、上限 `WALL_LIMIT_SECONDS=900`，沿用业务确认值。清洗只遍历当前冻结批的文本与结构，不增加网络或模型调用，也不延长这两个时限。重用同次已清洗窗口，配置只随代码版本发布。现阶段没有可信的清洗耗时上限，研发验收用下列记录补齐。

| 场景 | 计量区间和证据 |
| --- | --- |
| 清洗本身 | 同一份快照分别用旧、新加载入口，从读取及 SHA-256 校验开始，计到全部清洗输出可供筛选。记录行数、原始字节、句数、失败数、秒数、进程峰值 RSS。用固定样本和独立冻结批分开记录。 |
| 冷、热完整批次 | 从开始读入到清洗、模型装载或复用、筛选、持久化、读回和端口释放。分项记录 Qwen 请求数、输入 token、失败和是否影响既有阈值。热轮明确模型和缓存是否复用，实际读回和进程退出计入墙钟。 |
| 中断后续跑 | 注入一批结果已落盘后的中断。首段实际运行、等待、第二段验证和重算清洗、跳过已完成及最终读回与释放分别计时。总墙钟以第一次开始至最终释放计算，另报各次实际执行。正式 900 秒范围及当前续跑能力据实登记，较晚的恢复实验放独立运行目录。 |

此前已确认 12:15 批共有 235 条，说明高峰输入规模。这个批次已参与例子设计，适合做结构回归。独立验收另取一批未用于规则设计的已冻结原稿，先标定预期再跑。清洗改造可进入实现评审，能否满足完整吞吐需以下游实测判断。 [冻结批次与抽样依据](/Users/congming/github/goldenshare/docs/architecture/news-intelligence-cleaning-plan-v1.md#L178) · [已有时间常量](/Users/congming/github/goldenshare/src/scripts/news_intelligence_window_replay.py#L26)

## 7. 编码顺序和验收

1. **单稿清洗。** 新增 `cleaning.py` 与 `tests/news_intelligence/test_cleaning.py`，按下表的原文字面预期验证字段和引用。现有的九项预览映射移到唯一处。
2. **现有窗口与结果接线。** 逐步接 `Article.from_row`、加载与批次结果、规则和模型的输入边界、自动补证的显示标题解耦。用已有 `test_window_screening.py`、`test_importance_scoring.py`、`test_evidence_recovery.py`、`test_live_shadow.py` 与 `test_scheduled_shadow.py` 扩展覆盖。保持 `test_review_prelabel.py` 等原有输入合同通过。
3. **卡片接线。** 扩展现有卡片与发送测试，确认预览、即时、固定档读取同一中文显示名，新增空标题与重复摘要正反例。隔离测试使用本地临时账本、临时目录和发送替身。
4. **固定样本及独立批验收。** 两版本消费同一真实快照，展示可审核的清洗前后，先检查原文差异和证据位置，再比较链路、异常及性能。只用冻结文件与隔离账本，飞书真实调用数必须为 0。使用真实生产者的快照，建表的 SQLAlchemy 替身只用于自动化回归。在明确隔离执行授权后再进行实际 Prod 样本回放。

| 检查 | 正向样本与独立预期 | 反例或必须保持的路径 |
| --- | --- | --- |
| 标题与格式 | 12 月 7 日 06:15 东方财富去首部重复标题，凤凰新闻拆出标题和电头。08:30 截图稿的显示标题为 20 字，正文仍是同一进展。 | 不同标题的正文、标题后同句的新事实都完整保留。12:15 第 160、130 篇分别保持一段、七段，两个显示标题均为空。显式 HTML 主标题和普通短 `p` 分别验证。 |
| 段句与位置 | 07:15 同花顺通讯的小标题和下一段两个编号，12:15 第 74 篇的首句 `body[80:175]`、其他字段范围用原稿独立校对。对实体、中文、小数和多原文区间验证等价还原。 | 混合标题、实体和正文的输入，标题保留为上下文而无法成为 `S` 引用。纯文本中 `<INR=IN>`、`-18.44`、时间和「尚未」保持。容器不明确时正常正文可读回。 |
| 来源字段 | 清洗逐项断言九项映射与既定中文表，查福鼎第 56 篇的新浪、新华社及医院原句，查同花顺电头和交易所数据出处。 | 已是中文、表外值、空值、多署名、匿名或未具名线索分别验证。原 `src`、原发布时间和 URL 仍在回放及账本中。 |
| 正文状态与坏稿隔离 | 福鼎第 81 篇、`【标题】 \|` 得到仅标题及空正文证据。脚本、空占位和正常稿混批，前者有独立结果，后者走正常筛选。 | 哈希错、缺必填字段、ID 重复、期中写入失败是技术失败。既有空批、全不可见批、业务待补证与技术未决的完成和待发结果分别核对。 |
| 补证与重复稿 | 已有标题的快讯触发原评分和补证入口，外页确认前只有线索，确认后才待发。两篇相同正文可沿用原判定，复制事件时能回查代表稿。 | 无标题、有已允许原稿链接的原句只作本地比对。无标题、无原稿链接没有正文外发。不同时间、数量、主体或确认措辞不因清洗丢信息。保持既有高分门槛、相同事件键及原始渠道查询参数。 |
| 卡片与恢复 | 即时、固定档及预览中文一致。无标题显示原句一次，固定档已即时发过的无标题项仍有事实正文。中途终止并同版续跑后结果及待发键一致。 | 正常独立标题、摘要里新事实、真实来源署名、合法原文链接和现有分组排序保留。版本不符禁止续用旧结果。已冻结消息保持原内容。 |

## 8. 方案一致性审计与开工判断

设计核对基于当前 `dev-interface` 代码和已记录的冻结样本。现行实现的新闻及子系统依赖基线测试通过 204 项。这个数字仅代表变更前的基线，新增的一期规则待实施后按 §7 验收。

| 上位方案要求 | LLD 落地及审计结论 |
| --- | --- |
| §3.1、§3.5 保留原标题、去重标题、电头及有界标题提取 | §4.2 明确精确比较和边界。无可靠标题时可空，已有文档中的分类和模型分流处置留到后续规则。结论一致。 |
| §3.2 分段保留且每条证据可回查 | §3、§4.1、§5.2 固定了 Unicode 区间、段句编号及 `H`/`S` 边界。预标注和独立外页读取沿用原合同。结论一致。 |
| §3.3 仅标题有线索、空稿不阻断整批 | §5.1、§5.2 逐条规定 `NO_VISIBLE_TEXT` 与既有 `VERIFY` 的区别，以及初筛线索进入补证、绝不充当正文。结论一致。 |
| §3.4 原始 `src`、中文名与原稿归属分开 | §3、§4.2、§5.4 明确唯一映射、来源事实和原文引用。原始 `src` 仍用于检索和回查。结论一致。 |
| §3.5 摘要不重复，原稿无标题时保持空值 | §5.4 消除现行卡片对非空标题的依赖。已发过即时的无标题稿仍有一行证据，现有卡片编排可以继续消费。结论一致。 |
| §1、§4.4、§5 保持一期范围、版本与安全执行 | §2、§5.3、§6、§7 指定只读快照、同版续跑、固定和独立样本、现有预算及零真实发送。显示标题与外部检索解耦只落实已有出站边界。定时积压尚需独立治理。结论一致。 |

**开工判断。** 一期清洗的输入、输出、调用位置、异常恢复和测试矩阵已明确，代码设计具备开工条件。产品规则没有新的待拍板项。正式运行仍按上一轮的暂停边界管理，隔离样本结果及整批耗时须在实现后验收。本文评审通过并取得实施授权后，可按 §7 开始本地实施。
