# GitHub 技术调研与优先级

整理日期：2026-11-25

## 项目目标

先做好一个能在个人记忆、偏好、判断和表达方式上接近用户的 Agent。当前优先验证“它是否像这个人”，暂不扩展到双 Agent 场景、应用流程或后续产品功能。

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
