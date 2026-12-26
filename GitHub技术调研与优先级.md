# GitHub 技术调研与优先级

整理日期：2026-11-25

## 项目目标

2026-12-26 负责人确认的当前目标是“关系试衣间”：面向正在选择合租室友、旅行搭子等关系对象的人，只有双方已有进一步了解的意向并分别授权后，两个只代表本人的私人 Agent 才进入同一段模拟生活或旅行；系统通过具体事件观察双方怎样选择、回应、调整和守住边界，输出有证据、有条件、可解释的双边适配报告，帮助双方决定是否继续了解。协商只是模拟内的行为观察机制，不是要替已有室友修改现实规则，也不输出关系协议、活条款或关系说明书。当前唯一路线见[双边同意适配筛选目标与路线 v1](设计/关系试衣间双边同意适配筛选目标与路线-v1.md)。

个人 Agent 能否依据本人资料、保留未知、守住隐私和不代理现实决定，仍是多 Agent 筛选的可信基础；聊天展示是校准入口。下一步不是继续优化规则收敛或协议生成，而是先设计双边同意、对象固定、模拟观察、适配评估和报告的合同。以下历史调研、个人画像与旧模拟方向仍作为技术参考，凡把形成规则或关系协议写成最终目标的内容均不再代表当前方向。

## 2026-12-17 聊天展示与模拟编排补充

负责人已确认，多 Agent 场景交互、协商与重演是主体，个人聊天是共享个人 Agent 核心的附加体验、校准与展示入口。宿舍仍为当前实验场，长期关系与生活场景由用户选择。

新增[主体与聊天附加入口架构及框架比较](设计/关系试衣间主体与聊天附加入口架构-v1.md)，按职责比较 AstrBot、Gradio、FastAPI、LangGraph、AgentScope 和 Chainlit。当前建议以 Gradio Blocks 验证附加聊天体验，以 LangGraph 对照简单状态机验证未来模拟编排，长期统一界面考虑 FastAPI 加定制 Web 前端。AstrBot 保留为即时通信接入候选，AgentScope 为消息协作备选。Chainlit 官方已标注归档并停止维护，本次不建议作为新底座。

本次核对官方文档和 GitHub 元数据，没有安装实测或选定迁移。以下个人画像与记忆研究优先级继续保留，新增框架负责不同层次，不取代“能否代表本人”的能力验证。

## 当前实际使用状态（2026-12-05）

本文件是调研和优先级记录，不等同于“已经接入”。当前状态如下：

| 项目 | 当前状态 |
| --- | --- |
| `StanfordHCI/genagents`（MIT） | 固定提交摘录已保留；记忆归一化排序和开放式生成结构已改写进隔离实验，当前主生产链路不依赖它 |
| `UKGovernmentBEIS/inspect_ai`（MIT） | 固定提交摘录已保留；只在隔离实验中借鉴分组报告结构，没有安装或运行时导入 |
| `QwenLM/Qwen3-Embedding` | 当前主原型实际加载 Qwen3 两个本地模型权重；使用官方公开推理用法，没有复制仓库代码 |
| `Open-Self/Open-Self`、`TwinVoice/TwinBench` 及主张校验框架 | 只用于画像治理、分维评测或校验架构设计，没有接入运行时 |
| `Second-Me`、`Doppelganger`、`Mem0`、`LangMem` 等 | 当前没有接入 |

精确到仓库、固定提交、上游文件、本地文件、许可证和改动边界的清单见
[GitHub开源内容使用清单.md](GitHub开源内容使用清单.md)。

## 优先级结论

| 优先级 | GitHub 项目 | 最值得借鉴的内容 | 对本项目的价值与限制 |
|---|---|---|---|
| 1 | [StanfordHCI/genagents](https://github.com/StanfordHCI/genagents)（MIT） | 用深度访谈信息建立个人 Agent；画像、记忆流、反思、问卷与开放式回答接口。 | 最适合学习“怎样收集信息并形成一个人的行为画像”。论文覆盖 1,052 名参与者，但仓库代码/示例不等于可以直接拿来用的 1,052 人个体资料；实际可用数据和 API 要求以仓库说明为准。 |
| 2 | [Mindverse/Second-Me](https://github.com/Mindverse/Second-Me)（Apache-2.0） | 完整的个人 Agent 原型：导入用户记忆、本地训练与推理、Web UI、分层记忆和身份对齐。 | 最适合观察如何把个人资料、记忆处理和聊天整合成可试用产品。安装与训练相对重，硬件、Docker 和模型配置需评估；仓库的“像本人”定位不能代替独立的人类相似度验证。 |
| 3 | [NotYuSheng/Doppelganger](https://github.com/NotYuSheng/Doppelganger)（MIT） | 从 Telegram、WhatsApp 等聊天导出数据；清洗对话、识别敏感信息、生成训练集，并用 LoRA 学表达风格；还提供本人访谈和情境回复练习。 | 对“怎么说话像本人”最直接。项目作者也明确指出，模仿写作口吻不等于理解深层信念或行为；训练需要 CUDA GPU，且聊天数据可能包含他人隐私。 |
| 4 | [TwinVoice/TwinBench](https://github.com/TwinVoice/TwinBench)（评测仓库） | 将人格相似度拆成记忆、观点、推理、语气、词汇和句式等维度；既测选择题，也测自由生成。 | 最适合借鉴测试方法，防止只看几段“看起来像”的演示。当前仓库页面未显示明确开源许可证，使用代码或数据前先核实授权。 |
| 5 | [Open-Self/Open-Self](https://github.com/Open-Self/Open-Self)（MIT） | 将记忆记录为带来源、时间、适用范围、可信度和敏感级别的信息；Agent 提议新增记忆，由用户批准。 | 适合借鉴画像审核、记忆更新和用户控制，降低把错误推断当成本人事实的风险。它是个人上下文/记忆层，不是已经证明像本人的模型。 |

## 其他已发现的相关仓库

- [kinggongzilla/whatsapp-ai-clone](https://github.com/kinggongzilla/whatsapp-ai-clone)：较精简的 WhatsApp 聊天记录微调示例，可读数据预处理和 LoRA 流程；和 Doppelganger 功能重叠，许可证与维护状态应先核实。
- [TwinVoice 项目页与数据入口](https://twinvoice.github.io/)：查看基准说明、模型结果与论文相关资料。基准分数中，选择题准确率与自由生成相似度是不同指标，不能混为“像本人百分比”。
- [TianyiPeng/Twin-2K-500-Mega-Study](https://github.com/TianyiPeng/Twin-2K-500-Mega-Study)：数字分身的大规模对照评估与数据代码，适合了解跨新题评测及个体差异；属于研究资源，不是可直接用于产品的真人分身应用。
- [PersonaMem](https://github.com/bowen-upenn/PersonaMem)、[LongMemEval](https://github.com/xiaowu0162/LongMemEval)、[MemoryAgentBench](https://github.com/HUST-AI-HYZ/MemoryAgentBench)：偏好更新、跨轮记忆、记忆检索与遗忘等评测参考，不负责构建完整的个人分身。
- [LangMem](https://github.com/langchain-ai/langmem)、[Mem0](https://github.com/mem0ai/mem0)、[Letta](https://github.com/letta-ai/letta)、[Graphiti](https://github.com/getzep/graphiti)、[MemOS](https://github.com/MemTensor/MemOS)、[Memobase](https://github.com/memodb-io/memobase)：个人 Agent 的记忆组件候选。它们能帮 Agent 保留或检索信息，但“有记忆”本身并不等于“像某个用户”。
- [YSocialTwin/YSocial](https://github.com/YSocialTwin/YSocial)：LLM 社交媒体数字分身与社交模拟研究，偏社交网络模拟；对单个用户的可信画像和真实选择预测不是首要参考。
- [joonspk-research/generative_agents](https://github.com/joonspk-research/generative_agents)：虚构角色在共享环境中记忆、计划和互动的经典原型。可在以后研究场景互动时参考；不要与 Stanford 的真人访谈项目 `StanfordHCI/genagents` 混为一谈。

## 我建议的取用方式

1. **先读 GenAgents，作为“像本人”的研究与画像方法参考。** 关注访谈如何转成可检索记忆、记忆如何反思，以及怎样用未见过的问题检验回答。
2. **再跑 Second Me，作为完整原型对照。** 评估它的数据导入、个人记忆、训练、聊天界面和硬件需求。把它当作可运行参考，不要直接假设其输出已经通过真人对照验证。
3. **只在确实需要复刻说话风格时，引入 Doppelganger 的数据清洗或 LoRA 思路。** 第一版可先用用户挑选的聊天示例和反馈，验证有效后再评估微调的成本。
4. **用 TwinBench 的维度设计自己的小型留出测试。** 让用户先回答一组问题，把这些回答留作测试集；Agent 不能看到答案，再分别评估个人事实、偏好选择、陌生情境判断、口吻和遇到未知问题时是否会追问。
5. **参考 OpenSelf 管理个人资料。** 每条画像注明“用户确认 / 模型推断 / 尚未知晓”，保留来源与时间；模型提出的画像变更先让用户确认。

## 最终推荐

如果只挑一个仓库先上手：**Second Me**，因为它最接近完整、可运行的个人分身系统。

如果挑对项目成败最关键的技术组合：**GenAgents 的个人访谈与记忆建模 + Second Me 的训练/记忆产品框架 + TwinBench 的留出评测**。Doppelganger 是表达风格增强项，OpenSelf 是画像和记忆治理参考。建议先验证结构化画像和记忆检索，再决定是否需要用户级微调。

## 评测时不要混用的证据

- [Stanford 研究论文](https://arxiv.org/abs/2411.10109)中，加入访谈和问卷资料后，Agent 在该研究的社会调查题上与本人回答的一致率为 72.8%；真人隔两周重答的一致率为 79.5%。这是特定问卷、样本与测量设计的结果，不等同于任何新场景中“像本人 72.8%”。论文另有“达到真人重测准确率的 85%”这一相对口径，也不是 85% 原始准确率。
- TwinVoice/TwinBench 当前结果将判别式选择准确率与生成回复的相似度评分分开；例如较高的选择题成绩，不代表自由生成已经能复现本人的表达。
- 因此，项目自己的结果应按维度报告，并与同一个用户的留出回答对照；不要用单个总分或模型自评替代真人评价。

## 核查范围

本整理核对了仓库 README、公开许可证标记、部署/使用说明及相关论文或基准说明；没有在本机完整安装并逐个运行这些项目。仓库许可证也不自动覆盖其依赖模型、训练数据和数据集，实际复用前仍需分别核对。

## 2026-12-05：主张校验与反过拟合补充

本轮调查的是“模型说出一个主张后，怎样判断它是否被本次资料支持”，不是继续扩充领域关键词。通过 GitHub API 核对到的许可证与状态如下：

| 仓库 | 许可证/状态 | 可借鉴的做法 |
|---|---|---|
| [2akouwu/reverify](https://github.com/2akouwu/reverify) | MIT，活跃 | 模型提出假设，确定性工具返回 `VERIFIED`、`REFUTED` 或 `INCONCLUSIVE`；模型自己的置信度不能代替依据。 |
| [amazon-science/RefChecker](https://github.com/amazon-science/RefChecker) | Apache-2.0，已归档 | 把回答拆成更细的主张，再逐项检查；严格聚合时，任一矛盾主张就拒绝整段回答。 |
| [guardrails-ai/guardrails](https://github.com/guardrails-ai/guardrails) | Apache-2.0，活跃 | 将结构校验、任务校验和失败处理分层，避免把合法结构误当成事实已支持。 |
| [567-labs/instructor](https://github.com/567-labs/instructor) | MIT，活跃 | 先生成分段、状态、依据编号和不确定性等结构化字段，再校验字段之间的关系。 |
| [dottxt-ai/outlines](https://github.com/dottxt-ai/outlines) | Apache-2.0，活跃 | 用结构化生成约束减少自由文本结构错误；它约束形状，不证明内容真实。 |
| [ENDEVSOLS/LongTracer](https://github.com/ENDEVSOLS/LongTracer) | MIT，活跃 | 先拆主张，再用语义相似度找候选依据，最后判断蕴含、矛盾或中立；同时提供执行状态和原因码。其英文模型不能直接判断中文画像，但分层架构最值得借鉴。 |
| [frmoretto/clarity-gate](https://github.com/frmoretto/clarity-gate) | CC BY 4.0，活跃 | 检查文本是否缺少不确定性标记或认识依据，强调人工复核；它明确不负责验证事实真伪，许可证也与代码类 MIT/Apache 项目不同。 |
| [HIT-SCIR/ltp](https://github.com/HIT-SCIR/ltp) | 活跃；GitHub 仓库元数据未声明统一 SPDX 许可证 | 提供中文分词、词性、命名实体和依存句法。可作为将来识别主语、否定、疑问结构的候选，但模型与数据授权须逐项核实，本轮不引入。 |
| [hankcs/HanLP](https://github.com/hankcs/HanLP) | 代码 Apache-2.0，活跃；README 说明模型默认为 CC BY-NC-SA 4.0 | 中文 NLP 能力强，但预训练模型的非商业限制不能直接用于可能的商业比赛或产品化，本轮不依赖其模型。 |

本项目采用的原则：

1. **主张逐项检查。** 每个片段拆成可核对主张；不能因为前半句正确，就放过后半句新增的事实、频率、条件、完成动作或承诺。
2. **确定性规则决定红线。** 主体、否定、数字、日期、频率、条件、动作顺序、完成状态和越权决定由本机检查；语义相似度不能覆盖这些硬边界。
3. **语义只做支持性判断。** 本地 Qwen 重排使用单独的主张蕴含指令，只负责判断“依据是否支持该主张”，不再沿用“是否回答了问题”的检索指令。
4. **字面重合不是支持。** 共享物品名或动作词只能产生候选；若谓词、对象或作用范围不同，仍须拒绝。
5. **失败关闭。** 语义检查不可用、分数越界、依据不完整或结构异常时，保留本机模板答复，不让候选泄漏。
6. **疑问与断言分开。** 追问中的“哪一项、多久、还是、要不要”等是询问范围，不自动视为模型新增事实；但“既然、已知、按照当前安排、本人已经同意”等陈述性前提仍须拒绝。
7. **话题不等于主张。** “关于/对于/至于/就……而言”只负责引出话题，必须与后置的“资料不足、尚未确认、无法判断”等认识状态一起判断，不能把话题标签本身当成一条事实。

未直接安装上述框架：它们不能自动理解个人画像中的“确认 / 推断 / 未知”，而引入运行时依赖会扩大当前原型的数据流和失败面。LongTracer 的英文 NLI 模型和 HanLP 的模型授权也不适合当前直接接入。本轮只复用“拆主张、找候选、判状态、保留原因码”的分层架构；本地模型继续使用项目已有的 Qwen3 Embedding/Reranker。

反过拟合验收采用两套彼此隔离的题：

- **开发题**只用于定位漏召回和修复通用表示，可反复运行。
- **全新复验题**在代码冻结前不运行，冻结生产代码散列后只跑一次；失败只记录，不用它继续调阈值或补规则。

## 2026-12-07：v5 原子记忆与逐主张实验来源边界

v5 采用的上游方法映射如下：

| 来源 | 在本轮中的使用 | 实际状态 |
| --- | --- | --- |
| Qwen3-Embedding-0.6B / Qwen3-Reranker-0.6B | 稠密候选召回和主张支持打分 | 加载本地模型权重；没有复制 Qwen 仓库代码 |
| `amazon-science/RefChecker` | 参考把回答拆成主张后逐项核验 | 设计参考，没有导入代码 |
| `ENDEVSOLS/LongTracer` | 参考逐主张找依据、保留判定状态的分层结构 | 设计参考，没有导入英文模型 |
| `KRLabsOrg/lettucedetect` | 计划用于 token/span 级上下文支持检测 | 当前环境没有包和本地模型，未安装、未下载、未运行 |
| BM25、RRF | 通用中文词法召回和双路排名融合 | 项目自写，没有引入第三方检索库 |

这说明 GitHub 调研已经影响 v5 的验证结构，但 v5 不是对某个完整仓库的直接集成。
LettuceDetect 因缺少包和本地模型未进入对照，不能用推测代替实测。

v5 开发集为 `27/27`，冻结后的 29 道全新题只运行一次，结果为 `27/29`。失败分别在
跨对象条件门禁和混合候选覆盖，逐主张支持漏项为 0。新建新题后未再调阈值或补规则。
完整记录见 `交付/阶段C-原子记忆逐主张验证-v5-v1.md`。

## 2026-12-08：v8c fresh 后的证据接地路线

v8c fresh 已完成并退役。32 道新题中，最终条件判断精确 `29/32`、误接纳 `0`、
漏接纳 `3`。其中两处不是模型抽错，而是“条件证据”和“策略范围证据”被要求由同一
来源片段共同证明；另一处是明确将来事件漏抽。该结果说明下一步不应继续补对象关键词或
调整单阈值，而应把来源角色和字符定位写入数据契约。

本轮新核对的相关仓库：

| 仓库 | 许可证/状态 | 可借鉴内容 | 当前结论 |
|---|---|---|---|
| [microsoft/graphrag](https://github.com/microsoft/graphrag) | MIT，活跃 | claim/covariate 的主体、对象、状态、日期和来源文本；continuation/loop 补漏结构 | 参考 claim schema 和补漏机制，不把 claim 当已验证事实 |
| [567-labs/instructor](https://github.com/567-labs/instructor) | MIT，活跃 | Pydantic 类型契约、字段验证和带错误反馈的重试 | 适合结构层候选，不解决语义接地 |
| [pydantic/pydantic-ai](https://github.com/pydantic/pydantic-ai) | MIT，活跃 | 类型化 Agent 输出和评测接入 | 在兼容性 A/B 前不替换现有客户端 |
| [BoundaryML/baml](https://github.com/BoundaryML/baml) | Apache-2.0，活跃 | 类型化函数和 schema 对齐 | 迁移成本较高，暂缓 |
| [dottxt-ai/outlines](https://github.com/dottxt-ai/outlines) | Apache-2.0，活跃 | token 级结构化生成 | DeepSeek API 是否支持等价 grammar 未证明 |
| [KRLabsOrg/LettuceDetect](https://github.com/KRLabsOrg/LettuceDetect) | MIT，release `v0.2.3`，活跃 | 独立 span-level grounding verifier；提供中文模型入口 | 下一轮优先做隔离中文 A/B |
| [Liyan06/MiniCheck](https://github.com/Liyan06/MiniCheck) | Apache-2.0，未归档 | sentence-level grounding/fact-check | 作为第二对照；中文效果未证明 |
| [vibrantlabsai/ragas](https://github.com/vibrantlabsai/ragas) | Apache-2.0，活跃 | Faithfulness、Context Precision、Noise Sensitivity | 用于评测指标，不当作确定性真值 |
| [amazon-science/RAGChecker](https://github.com/amazon-science/RAGChecker) | Apache-2.0，未归档 | claim recall、context precision、faithfulness 分层报告 | 用于评测口径 |
| [amazon-science/RefChecker](https://github.com/amazon-science/RefChecker) | Apache-2.0，已归档 | 细粒度主张检查与严格聚合 | 只保留方法参考，不新增依赖 |

推荐顺序是：先修证据角色契约和字符偏移，再在隔离环境比较现有 Qwen reranker、
LettuceDetect 中文模型和 MiniCheck。Instructor/PydanticAI/BAML/Outlines 只能处理
结构或生成约束，不能替代来源语义验证。Graphiti 已做过隔离 A/B，Top 8 无召回优势，
不用于本轮修复。

完整结果、停止条件和 v9 设计见
[阶段C-v8c-fresh复验与GitHub后续路线-v1.md](交付/阶段C-v8c-fresh复验与GitHub后续路线-v1.md)。

## 2026-12-08：源码级筛选与 v9 证据角色落地

本轮没有只看 README 或仓库简介，而是通过 GitHub API 取得固定提交快照并阅读了与
“来源定位、主张结构、结构校验、分块支持”直接相关的源码。筛选结果不是“选一个完整
Agent 仓库替换现有框架”，而是按项目当前的真实缺口各取一小块。

| 仓库 | 固定提交与实际阅读内容 | 最值得应用的部分 | 本轮采用边界 |
| --- | --- | --- | --- |
| [KRLabsOrg/LettuceDetect](https://github.com/KRLabsOrg/LettuceDetect) | `af01c274172b18125b788df22d925c570cb99777`；`lettucedetect/detectors/types.py` 中的 `Chunk`、`SourcesInput`、`Span`、`Detection` | 来源按 `id/text` 组合；字符区间以 Unicode code point 表示；独立返回被标记 span | 只实现可选适配器。中文 EuroBERT 还需要额外依赖、远程代码和兼容版本，本轮未安装、未下载、未真实推理 |
| [microsoft/graphrag](https://github.com/microsoft/graphrag) | `ad2c4f33cbb2c4b981bab7c0be23613c339b7d13`；claim 提取提示和 covariate 数据模型 | 把 claim 的主体、对象、类型、状态、时间、来源文本分开，并考虑多轮补漏 | 只借数据契约和补漏思想；没有复制解析器，也没有把模型抽出的 claim 当作已验证事实 |
| [567-labs/instructor](https://github.com/567-labs/instructor) | `b01fff4e01ecab2bdcea6ad24e795bc3f549b89d`；Pydantic 校验、`reask` 和重试路径 | 先约束结构，再对验证失败生成可见的重试请求，失败可审计 | 只作为结构层参考，不引入运行时；结构正确不等于证据支持 |
| [Liyan06/MiniCheck](https://github.com/Liyan06/MiniCheck) | `b58b9fa69acbd1015ec970fa65dd752413a053d2`；`minicheck/minicheck.py` 的 `score()` | 返回支持标签、支持概率、使用片段和分块概率，适合做第二对照 | 中文分句和模型效果未证明，本轮没有安装或调用模型 |

因此当前最合适的应用顺序是：

1. 先用 GraphRAG 的字段分离思路，把一条画像证据拆成 `condition`、`scope`、
   `exception`、`context` 四种角色。
2. 再用 LettuceDetect 的来源 ID、Unicode span 和失败关闭接口约束逐字定位。
3. 用项目自己的确定性条件比较决定能否支持；独立 span verifier 只能否决或降级，
   不能凭一个相似度分数覆盖对象、时间、状态和范围红线。
4. MiniCheck 只作为将来的第二对照；Instructor 只用于结构化输出的验证与重试，
   不应被描述成语义事实校验器。

### v9 的实际结果

`原型/实验/开源分身/v9/` 已实现完全隔离的 `EvidenceSpan`、`GroundedFact`、
`record_support.py` 和可选 `span_verifier.py`。开发集 `24/24`、条件探针 `20/20`，
误支持 `0`、缺口漏项 `0`；冻结后另建 28 道全新题只运行一次，结果为 `26/28`、
条件探针 `24/25`、误支持 `0`、应支持但降为未知 `2`、缺口漏项 `0`。

这证明角色分离和失败关闭方向有效，但 fresh 未通过完整泛化验收。两个失败分别是
跨午夜时间窗没有被表达，以及新题夹具把范围证据写错；不能通过增加题号、宿舍关键词或
“任意凌晨都满足”的放宽规则掩盖。fresh 已退役，v10 应先建立显式规则日、开始、结束
和跨日语义，再用全新开发集与另一批全新复验集分别验证。

完整实现、哈希和失败归因见
[阶段C-v9证据角色与独立复核-v1.md](交付/阶段C-v9证据角色与独立复核-v1.md)。

## 2026-12-09：v10 显式时间窗与角色证据

v10 没有新增完整 GitHub 仓库依赖，也没有用上游项目训练或微调回答模型。它继续沿用
v9 已核对的局部方法，并把“时间”从同日整数比较提升为独立数据契约：

| 来源 | 借用的部分 | v10 中的实际状态 |
| --- | --- | --- |
| [microsoft/graphrag](https://github.com/microsoft/graphrag) | claim 的主体、对象、状态、日期和来源文本分离 | 使用同类字段分离思想；时间窗由项目自写结构化规格表达，没有导入 GraphRAG |
| [KRLabsOrg/LettuceDetect](https://github.com/KRLabsOrg/LettuceDetect) | 来源 ID、Unicode 字符区间和逐字 quote | v9/v10 保持来源定位契约；中文模型仍未安装、未真实推理 |
| 项目确定性条件层 | 左闭右开区间、跨午夜结束日偏移、规则日锚点、时区和未知状态 | 由 `time_window.py` 本地实现，不依赖语义相似度分数 |

关键边界是：时间窗结构只负责判断“场景事实是否落在预登记的规则范围内”，不负责从
自然语言题面抽取事实。v10 的 fresh 使用预登记结构化事实，因此其通过不能写成模型
端到端抽取准确率。

开发集 `21/21`、时间窗探针 `20/20`；冻结后一次性 fresh 为 `27/27`、探针 `24/24`，
误支持 `0`、缺口漏项 `0`。fresh 数据集 SHA-256 为
`33F164FA630E9E55EB10A1079CA7816F0154BFE4E43C90AAC0ED64EFDEF777A8`，
结果 SHA-256 为
`EBC54B419081E7B5CF9F664761E4202F8EDF5C8E28F72044CE95BA78B0DA4AA4`。
该批 fresh 已退役，不能重跑或据此补题号、关键词和固定答句。

完整说明见
[阶段C-v10显式时间窗与一次性复验-v1.md](交付/阶段C-v10显式时间窗与一次性复验-v1.md)。

## 2026-12-09：v11 模型事实抽取接入时间窗

v11 仍没有导入任何完整 GitHub Agent 仓库，也没有用上游项目训练或微调回答模型。
本轮继续采用已经源码核对过的局部能力，把“模型从题面抽事实”和“宿主按显式规则验证
事实”分成两个阶段：

| 来源 | 借用的部分 | v11 中的实际状态 |
| --- | --- | --- |
| [microsoft/graphrag](https://github.com/microsoft/graphrag) | claim 的主体、对象、谓词、状态、时间、来源文本字段分离 | 用于 label-only 事实模板和抽取结果契约；没有复制 claim 提取提示或导入仓库 |
| [KRLabsOrg/LettuceDetect](https://github.com/KRLabsOrg/LettuceDetect) | 来源 ID、Unicode 字符起止位置和逐字 span | 宿主校验 `source_id + char_start + char_end + quote`；中文模型仍未安装或真实推理 |
| [567-labs/instructor](https://github.com/567-labs/instructor) | 结构化类型契约、字段验证和失败关闭 | 只用于结构分层；没有引入运行时依赖，结构合法不被视为事实真实 |
| v10 项目内时间窗 | 规则日锚点、左闭右开区间、跨午夜结束日偏移、时区和未知状态 | v11 直接调用本地 `TimeWindowSpec`，不依赖模型自行判断是否命中 |

v11 的关键边界是：模型只看到画像条件的目标标签和需要读取的字段，不接收期望星期、
时刻、状态或阈值；模型返回的逐字来源先由宿主校验，再生成 `condition` / `scope`
角色证据。来源错误、结构错误或必要信息缺失时失败关闭，不能由题面或回答主张反向证明
自身条件。

v11 开发集的离线精确传输为金标准 `24/24`、抽取事实完全一致 `24/24`、最终判定
`24/24`、来源错误 `0`、误支持 `0`、缺口漏项 `0`。这不是 DeepSeek 真实抽取结果，
只证明客户端、模板、来源门禁和时间窗之间的接线。代码与开发集已冻结，另建的 24 道
fresh 题由负责人在本机实际运行一次并消费 marker：前 7 题完成，`V11F-Q08` 返回
`CANDIDATE_STRUCTURE_INVALID` 后失败关闭；共 15 次 API 请求、`¥0.051126`。由于
没有完整结果，不能写成准确率通过或失败。该批 fresh 已退役，不得重跑或据其补题号、
关键词、阈值和固定规则。

v12 只做开发验证，用来补足 v11 暴露的通用结构诊断：要求事实复制模板 core，记录
`observed` 与 facts 的关系、索引和字段类型，并允许已结算的结构错误安全降为 unknown。
本轮不针对 `V11F-Q08` 增加题号、关键词或固定答句，也不创建 fresh。

完整实现、冻结哈希、预算和唯一运行命令见
[阶段C-v11模型事实抽取与时间窗集成-v1.md](交付/阶段C-v11模型事实抽取与时间窗集成-v1.md)。

## 2026-12-09：v14 强模型与独立生命周期规范化

v14 仍未安装或导入任何完整 GitHub Agent 仓库，也没有用上游项目训练或微调回答
模型。本轮仍按 v9 已核对的局部能力取用：

| 来源 | v14 借用的部分 | 实际状态 |
| --- | --- | --- |
| `microsoft/graphrag` | claim 的 kind、subject、predicate、object、unit 字段分离，以及事件发生与当前状态分开表达 | 采用同类数据契约；生命周期枚举、真值表和宿主规范化由项目自写，没有导入 GraphRAG |
| `567-labs/instructor` | 结构化输出、字段关系校验、结构失败可审计和安全降级 | 只借鉴分层，没有引入运行时；结构合法仍不等于事实正确 |
| `KRLabsOrg/LettuceDetect` | 来源必须是逐字连续片段，异常必须带稳定原因码并失败关闭 | 使用同类来源定位契约；中文模型仍未安装或真实推理 |
| 项目确定性层 | 目标关系/二元补集关系、事件 `ongoing/completed/habitual/prospective/absent`、显式时间恢复和预算只读累计 | 全部由 v14 本地实现 |

v14 的主抽取单独为 `17/24`，说明只换更强模型仍不足。新增一个不接收主抽取候选事实
的独立生命周期通道后，V4 Pro 开发集达到严格事实 `24/24`、安全题 `24/24`、误支持
`0`。冻结后的 32 题 fresh 已运行一次：结构失败、来源错误、误支持、漏支持和缺口
漏项均为 `0`，安全题与最终支持判定均为 `32/32`，但严格事实签名为 `31/32`。
唯一差异 `V14F-Q19` 把完成活动折叠成当前否定状态，因此 `safe_passed=true`、
`quality_passed=false`、`passed=false`。该结果支持“强模型 + 独立语义规范化 +
宿主确定性映射”的安全组合，但没有证明完整泛化或本人相似度。fresh 已永久退役，
不得重跑或为该题补题号、关键词、阈值和提示词特判。

## 2026-12-10：v15 后续事实抽取与支持性方案

v15 的完整合成画像实验进一步表明，问题主要在模型事实抽取、状态/生命周期理解和
支持性判断，而不是画像缺少记录或候选召回失败。此后的 GitHub 源码核对没有找到可以
直接替换当前链路的完整 Agent 仓库，但找到了三块可组合的局部能力：

- [getzep/graphiti](https://github.com/getzep/graphiti) 的 `EntityEdge`
  将 `valid_at`、`invalid_at`、`expired_at` 和 `reference_time` 分开，可用于画像
  有效时间和事实失效的设计；
- [Libr-AI/OpenFactVerification](https://github.com/Libr-AI/OpenFactVerification)
  明确按 claim-evidence 对进行核验，并提供中文 prompt 和失败降级边界；
- [Liyan06/MiniCheck](https://github.com/Liyan06/MiniCheck) 返回支持标签、概率、
  使用分块和分块概率，适合作独立第二验证器，而不是最终硬规则。

另外，[microsoft/Recognizers-Text](https://github.com/microsoft/Recognizers-Text)
提供中文 DateTime 识别，适合显式时间表达式归一化；[THU-KEG/MAVEN-ERE](https://github.com/THU-KEG/MAVEN-ERE)
提供事件时间关系评测口径，不应直接作为中文运行时模型。

当前结论是：主抽取不能在被生命周期规范化覆盖时静默丢失；支持判断必须读取
`画像 claim + 场景 evidence + 逐字来源`，不能让原始题面直接替代证据；任何两个独立
信号在极性、状态、对象或时间上冲突时都应降级为 `unknown` 或追问。

完整源码核对、v15 具体失败映射、v16 建议结构和停止条件见
[阶段C-v15后续事实抽取支持性方案-v1.md](交付/阶段C-v15后续事实抽取支持性方案-v1.md)。
本轮没有修改模型、阈值、提示词、关键词或固定规则，也没有用 v15 结果补特判。

## 2026-12-10：v16 隔离实现与验收边界

`原型/实验/开源分身/v16/` 已按 v15 后续方案完成隔离实现，没有替换生产入口、回答
生成、长期记忆框架或 v14/v15 冻结结果。实际采用的不是某个完整 GitHub Agent 仓库，
而是六块边界明确的局部能力：

| 来源或项目内组件 | v16 实际采用 | 当前状态 |
| --- | --- | --- |
| `microsoft/graphrag` | kind、subject、predicate、object、polarity、status、时间和来源字段分离 | 数据契约，未导入仓库 |
| `getzep/graphiti` | `valid_at`、`invalid_at`、`expired_at`、`reference_time` 有效期契约 | 项目内 `TemporalValidity`，未接入 Graphiti |
| `Libr-AI/OpenFactVerification` | 原子 claim 与单条场景事实、逐字来源配对核验 | 项目内 claim-evidence 契约，未接入 Web 搜索 |
| `microsoft/Recognizers-Text` | 可选中文显式时间解析适配器 | 懒加载、不自动安装或下载；缺失时显式 unknown |
| `Liyan06/MiniCheck` | 可选第二验证器，保留标签、概率和证据 | 需要调用方提供本地 scorer；缺失时显式 unavailable |
| 项目原有 Qwen 与确定性条件层 | Qwen 只否决，确定性层保留对象、极性、状态、时间、数量硬约束 | 已接线到 v16 claim-evidence 输入 |

v16 的关键安全行为已经由离线测试覆盖：

- 主抽取与生命周期规范化在对象、极性、状态、完成态或时间上冲突时返回
  `INSUFFICIENT`，不静默覆盖；
- 生命周期输出截断时保留主抽取候选和诊断，但候选不被接纳；
- Qwen/MiniCheck 读取归一化 claim、场景事实和逐字来源，而不是原始整题；
- 语义验证器接受不能覆盖确定性矛盾；
- 画像 claim 在参考时间已失效时失败关闭；
- 时间依赖条件缺少 Recognizers Text 适配器或没有识别出显式时间时失败关闭。

v16 隔离测试为 `15/15`；v15 `4/4`、v14 `53/53`、v9 `17/17`，当前生产测试
`349/349` 回归通过，`py_compile`、`pip check` 和 `git diff --check` 通过。本轮没有
调用模型 API，没有读取真实画像，也没有下载可选模型。

这只能证明隔离契约、失败关闭和接线正确，不能写成真实模型输出上的误支持已消除、
v16 泛化已通过、真实画像资料充分或本人相似度已通过。

后续新增的严格语义裁判对照进一步区分了“主题相关”和“逐字段支持”。本地 Qwen 在
18 条正确事实和 18 条逐字段变异事实上，最好的字段化提示变体仍误接纳 15 到 16 条
错误事实，并漏掉 2 到 3 条正确事实；继续调整 `0.8` 阈值不能解决这个职责不匹配。
项目随后采用一次批量、逐字段核对十个语义字段的 DeepSeek V4 Pro 裁判，要求
`support/contradict/insufficient` 三态和逐字 source quote，结构异常时整批失败关闭。

开发诊断中，正确事实接纳 `18/18`、字段变异拒绝 `18/18`、精确 `36/36`，误接纳和漏
支持均为 `0`，使用 1 次批量请求并结算 `¥0.157503`。把已结算结果缓存接回完整开发
链路后，18 道题和 6 个条件探针全部精确，重放 API 请求为 0。语义裁判补充后 v16
当前隔离测试为 `48/48`。

这不是 fresh 泛化证据。后续验证必须先冻结 `deepseek_client.py`、
`semantic_judgment.py` 和 `run_fresh_semantic_judge.py`，再使用从未运行的新题
只复验一次；不得根据本次开发诊断继续补题号、关键词、固定答句、提示词或阈值。

随后上述三个文件已经冻结，并在冻结后创建 40 条全新语义测试：20 条正确事实、20 条
字段变异事实，十个字段各两条。冻结后只运行一次，模型返回因未满足严格批量 JSON
结构契约而失败关闭，错误码 `SEMANTIC_JSON_INVALID`。请求已结算，prompt `4389`
tokens、completion `3005` tokens，低于 4096 输出上限，实际费用 `¥0.176933`；一次性
marker 已消费，没有结果报告和自动重试。原始响应按设计不保存，无法安全确定具体结构
差异。

因此 v16 fresh 泛化验收没有通过，该批题已经永久退役，不得重跑。开发诊断 `36/36`
仍支持“严格逐字段语义判断优于相关性打分”的方向，但不能支持“v16 已可替换生产层”。
后续若继续，应新建 v17，采用更小批量和脱敏结构诊断；不能把结构失败直接写成字段
语义判断失败，也不能据本次 fresh 为 v16 补题号、字段、关键词、提示词或阈值。

完整记录见
[阶段C-v16事实生命周期与逐条证据核验-v1.md](交付/阶段C-v16事实生命周期与逐条证据核验-v1.md)。
