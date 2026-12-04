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
