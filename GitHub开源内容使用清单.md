# GitHub 开源内容使用清单

核对日期：2026-12-07

本文只记录当前仓库实际保有的 GitHub 上游内容、项目内适配代码和仅用于设计的
参考方向。不是所有调研过的项目都已接入，也不能把“参考了方法”写成“复制了代码”。

## 一句话结论

当前主原型没有把任何完整的 GitHub 仓库作为运行时依赖导入。真正与开源上游关系最直接的
内容有三部分：

1. 主原型实际加载 `Qwen3-Embedding-0.6B` 和 `Qwen3-Reranker-0.6B` 两个模型权重，
   按 Qwen 官方公开用法使用本地 Transformers 推理；没有复制 Qwen 仓库代码。
2. 隔离实验路径保留了 `StanfordHCI/genagents` 的固定提交摘录，并改写其记忆排序和
   开放式生成结构；这部分不进入当前桌面主路径和 `run_stage_c.py` 的主答复链。
3. 隔离实验路径借鉴 `UKGovernmentBEIS/inspect_ai` 的分组统计结构，自己实现
   `report.py`；没有安装 Inspect AI，也没有导入其代码。
4. v5 隔离实验中的原子记录、中文 BM25、RRF 和逐主张证据选择是项目自写代码；
   `RefChecker`、`LongTracer`、`LettuceDetect` 等只用于方法调研，没有导入运行时。

`Open-Self`、`TwinBench`、`Second-Me`、`Doppelganger`、`Guardrails AI`、
`RefChecker`、`Instructor`、`Outlines`、`LongTracer` 等只用于设计或架构参考，
当前没有复制其代码、安装其运行时依赖或调用其模型。

## 当前实际运行链路

### 主原型和 Stage C 主入口

涉及入口：

- `原型/app.py`
- `原型/run_stage_c.py`
- `原型/run_real_profile_pilot.py`

主链路为：

```text
画像与适用条件
    -> Qwen3-Embedding-0.6B 召回 Top 8
    -> Qwen3-Reranker-0.6B 对完整题面做支持性重排
    -> DeepSeek API 生成结构化候选
    -> 本机通用规则校验
    -> 展示候选 / 追问 / 回退
```

其中：

- Qwen 两个模型是当前实际运行的开源模型权重。
- DeepSeek 是外部 API 服务，不是本项目从 GitHub 集成的开源仓库。
- 结构化候选协议、画像门禁、确定性校验和失败关闭代码是项目自研。
- 这一主链路没有 `import genagents`、`import inspect_ai` 或导入其他调研仓库。

### 隔离实验入口

涉及入口：

- `原型/实验/开源分身/run_pilot.py`
- `原型/实验/开源分身/pilot_pipeline.py`

实验入口使用：

- `retrieval_v2.py`：项目自写的条件优先过滤。
- `retrieval_ranking.py`：改写 GenAgents 的记忆归一化加权排序思想。
- `prompts.py`：改写 GenAgents 的“背景、对话、生成下一句”结构，并加入本项目
  独有的确认、推断、未知、依据编号、隐私和承诺边界。
- `generate.py`：项目自写的开放式候选解析和安全检查，不直接调用 GenAgents 或
  Inspect AI。
- `report.py`：借鉴 Inspect AI 的分组和确定性键序思想，按场景与维度统计。

这些文件属于隔离实验，不应被描述成已经替代主生产链路。

## 直接保有或改写的 GitHub 内容

### 1. StanfordHCI/genagents

| 项目 | 记录 |
| --- | --- |
| 仓库 | `https://github.com/StanfordHCI/genagents` |
| 固定提交 | `96854071ef4c2d79c93144c973c7820722d52bab` |
| 许可证 | MIT |
| 本地归属文件 | `原型/实验/开源分身/third_party/genagents/LICENSE` 和 `NOTICE.md` |

仓库中保有的上游摘录：

| 本地文件 | 上游来源 | 当前用途 |
| --- | --- | --- |
| `third_party/genagents/interaction_excerpt.py` | `genagents/modules/interaction.py` 的 utterance 相关函数 | 仅保留供审查，不被实验运行时导入 |
| `third_party/genagents/utterance_v1_excerpt.txt` | 生成式 Agent 的 utterance 提示模板 | 只借“背景、对话、下一句、JSON”结构 |
| `third_party/genagents/memory_retrieval_excerpt.py` | `genagents/modules/memory_stream.py` 的 retrieve 和归一化辅助 | 只借归一化加权排序思想，不被运行时导入 |

项目内实际适配：

| 文件 | 采用方式 | 没有采用的部分 |
| --- | --- | --- |
| `原型/实验/开源分身/retrieval_ranking.py` | 用纯 Python 改写近因性、相关性和重要性的归一化加权排序，默认权重为 `(0,1,0.5)`，候选最多 12 条 | 不引入 NumPy、OpenAI 嵌入、上游 Agent 类或完整 MemoryStream |
| `原型/实验/开源分身/prompts.py` | 采用开放式对话和结构化 JSON 的消息组织方式 | 上游没有的确认/推断/未知区分、依据编号、隐私和承诺限制由本项目自行编写 |
| `原型/实验/开源分身/generate.py` | 使用模型生成开放式候选，再由本机解析和检查 | 不调用上游的 `chat_safe_generate`、`get_self_description` 或嵌入接口 |

边界：

- 上游完整仓库没有安装。
- 上游摘录文件没有被实验运行时 import。
- 当前主生产路径不依赖 GenAgents。
- 真实模型质量不能归因于 GenAgents 上游效果。

### 2. UKGovernmentBEIS/inspect_ai

| 项目 | 记录 |
| --- | --- |
| 仓库 | `https://github.com/UKGovernmentBEIS/inspect_ai` |
| 固定提交 | `0a915cb47c4c8bd172225399b8af29888dbd7422` |
| 许可证 | MIT |
| 本地归属文件 | `原型/实验/开源分身/third_party/inspect_ai/LICENSE` 和 `NOTICE.md` |

仓库中保有的上游摘录：

| 本地文件 | 上游来源 | 当前用途 |
| --- | --- | --- |
| `third_party/inspect_ai/grouped_excerpt.txt` | `src/inspect_ai/scorer/_metrics/grouped.py` 的分组逻辑 | 仅作审查和结构参考，不被运行时导入 |

项目内实际适配：

- `原型/实验/开源分身/report.py` 自己实现按场景、维度、结果状态分组。
- 保留了确定性键排序思想。
- 去掉了 Inspect AI 的 `Metric`、`SampleScore`、NumPy 和强制总分。
- 增加“未评、生成失败、调用后回退、本机接管、未运行”等本项目状态。

边界：

- Inspect AI 不是当前模型的推理组件。
- 没有安装 Inspect AI。
- 没有复制其评测框架或数据集。
- 这部分只影响实验报告，不改变模型回答。

## 当前模型权重和代码来源

### Qwen3 Embedding / Reranker

| 组件 | 当前用途 | 来源和许可 |
| --- | --- | --- |
| `Qwen3-Embedding-0.6B` | 画像候选 Top 8 召回 | ModelScope `Qwen/Qwen3-Embedding-0.6B`，权重卡标注 Apache-2.0 |
| `Qwen3-Reranker-0.6B` | 完整题面的支持性重排 | ModelScope `Qwen/Qwen3-Reranker-0.6B`，权重卡标注 Apache-2.0 |

项目中的 `原型/local_embedding.py` 和 `原型/local_reranker.py` 使用
Transformers 公开加载方式实现本地推理。Qwen 官方 GitHub
`QwenLM/Qwen3-Embedding` 的使用说明被用于核对推理方式，但项目没有复制该仓库源代码。
该 GitHub 代码仓库没有可检测到的仓库级许可证元数据，因此本轮只采用公开 API 用法；
实际纳入的是权重卡标注 Apache-2.0 的 ModelScope 模型文件，不是 Qwen 仓库源码。
模型文件由 `download_qwen3_embedding.py` 和 `download_qwen3_reranker.py` 从
ModelScope 固定文件清单下载，并校验文件大小和 SHA-256。

### 通用推理依赖

以下第三方包属于实际安装的运行时依赖，不是项目复制或修改的仓库源码：

| 包 | 固定版本 | 许可证 | 上游 |
| --- | --- | --- | --- |
| `torch` | `2.9.1` | BSD-3-Clause | `https://github.com/pytorch/pytorch` |
| `transformers` | `4.57.3` | Apache-2.0 | `https://github.com/huggingface/transformers` |

版本来自 `原型/requirements-embedding.txt`，许可证来自当前 Python 3.12 环境中的安装包
元数据。项目没有修改这两个库的源码。

### DeepSeek

DeepSeek 通过 `原型/deepseek_client.py` 调用外部 Chat Completions API，不属于 GitHub
代码移植。请求、预算台账、JSON 输出解析和失败关闭均由项目自行实现。

## 只借鉴设计、没有复制代码的项目

| 项目 | 当前用途 | 是否进入运行时 |
| --- | --- | --- |
| `Open-Self/Open-Self` | 借鉴画像来源、状态、敏感级别、适用范围、提议审批和修改留痕；本项目用 SQLite 自行实现 | 否 |
| `TwinVoice/TwinBench` | 借鉴按记忆、观点、推理、语气、词汇、句式分别评测，避免只看总分 | 否 |
| `2akouwu/reverify` | 借鉴 `VERIFIED / REFUTED / INCONCLUSIVE` 的显式判定状态 | 否 |
| `amazon-science/RefChecker` | 借鉴逐主张检查和严格聚合 | 否 |
| `guardrails-ai/guardrails` | 借鉴结构校验、任务校验和失败处理分层 | 否 |
| `567-labs/instructor` | 借鉴结构化字段和字段关系校验 | 否 |
| `dottxt-ai/outlines` | 借鉴结构化输出约束，但不把结构正确当作内容正确 | 否 |
| `ENDEVSOLS/LongTracer` | 借鉴“拆主张、找依据、判断支持/矛盾/中立、保留原因码”的分层架构 | 否 |
| `KRLabsOrg/lettucedetect` | 调研 token/span 级幻觉检测和上下文支持判断；当前环境没有软件包和本地模型，未运行 | 否 |
| `HIT-SCIR/ltp` | 作为未来中文句法分析方向的调研对象 | 否 |
| `hankcs/HanLP` | 作为中文 NLP 候选调研；因模型许可限制未采用 | 否 |

## v5 原子记忆与逐主张实验

`原型/实验/开源分身/v5/` 是项目自写、完全隔离的检索实验，不替换主生产链路：

| 组件 | 当前实现 | 上游关系 |
| --- | --- | --- |
| 原子记录 | 一条记录只保留一个主要命题，并保留条件、例外、状态、有效期和来源 | 借鉴 Open-Self 的范围、来源和状态思想；没有导入其代码 |
| 混合召回 | Qwen dense + 中文 BM25 + RRF | BM25 和 RRF 由项目自行实现；没有安装第三方检索仓库 |
| 逐主张验证 | 对每条预登记回答主张分别寻找最佳证据，统一 `0.8` 边界 | 借鉴 RefChecker、LongTracer 的逐主张与严格聚合思想；没有导入其代码 |
| LettuceDetect 对照 | 未运行 | 当前虚拟环境没有包和本地模型，未联网下载 |

因此“v5 参考了 GitHub 上的方法”不等于“v5 已集成这些仓库”。v5 的一次性复验为
`27/29`，仍未通过；具体失败和边界见
`交付/阶段C-原子记忆逐主张验证-v5-v1.md`。

## v6 原子范围与混合召回实验

`原型/实验/开源分身/v6/` 同样是项目自写、完全隔离的组件实验，不替换主生产链路：

| 组件 | 当前实现 | 上游关系 |
| --- | --- | --- |
| 原子范围记录 | 单命题记录 + `scope_terms` / `exclusive_scope` + 条件、状态、有效期和来源 | 借鉴 Open-Self 的范围、来源和批准思想；没有导入其代码 |
| 中文 BM25 | 项目自写单字、双字和 ASCII 词法索引 | 没有安装第三方检索仓库 |
| 多查询召回 | 原题面 + 合成题预登记回答主张，分别做 Qwen dense / BM25 排序并用 RRF 合并 | Qwen 权重按公开用法加载；融合代码项目自写 |
| 逐主张验证 | 每条预登记主张单独支持判断，统一 `0.8` 边界，并执行显式对象范围约束 | 继续借鉴 RefChecker、LongTracer 的逐主张与严格聚合思想；没有导入代码 |
| LettuceDetect 对照 | 未运行 | 当前虚拟环境没有包和本地模型，未联网下载 |

v6 开发集为 `30/30`，冻结后的 32 道全新题一次性复验为 `29/32`，仍未通过。
失败是条件门禁 2 条、支持性判断 1 条；候选召回、对象范围拒绝和误接纳均为 0。
因此“v6 使用了 GitHub 调研中常见的混合召回、RRF 和逐主张方法”不等于
“已集成上述完整项目”，也不能把 `30/30` 开发集写成泛化通过。完整边界见
`交付/阶段C-原子范围混合召回-v6-v1.md`。

## v8b / v8c 事实抽取与候选复核

`原型/实验/开源分身/v8b/` 和 `v8c/` 为项目自写隔离实验，没有导入完整上游仓库：

| 组件 | 当前实现 | GitHub 关系 |
| --- | --- | --- |
| 来源守门 | 逐字定位来源片段，检查显式时刻、星期、比例、温度和事件状态 | 借鉴 RefChecker 的逐项核验和 Guardrails 的结构/任务分层；代码自写 |
| 模板逐项覆盖 | 每个条件模板必须返回独立 `template_results` 项 | 借鉴结构化字段和失败关闭思路；没有使用 Instructor 或 Outlines 运行时 |
| 候选事实复核 | 第一次输出作为待核查清单，第二次重新读取场景并纠正对象、状态和漏关系 | 继续借鉴 RefChecker “候选不等于支持”和 Guardrails 分层思想；没有调用上游模型 |
| 来源合法事实门禁 | 原始候选保留诊断，只有来源合法事实进入条件判断 | 项目自写 |

v8c v1 的真实开发结果为事实 `15/30`、下游 `24/30`、误接纳 `1`，因此未冻结。
v8c v2b 开发结果为事实 `18/30`、下游 `25/30`、来源错误 `0`、误接纳 `1`；通用范围
门禁离线重放后误接纳 `0`、漏接纳 `5`，全部进入 unknown。冻结后的 32 道 fresh 只运行
一次：最终条件判断精确 `29/32`、误接纳 `0`、漏接纳 `3`、意外缺口 `0`、缺口漏项 `0`。
该 fresh 已消费并退役，不得重跑或用于调参。详见
`交付/阶段C-v8c候选复核与来源门禁-v2.md` 和
`交付/阶段C-v8c-fresh复验与GitHub后续路线-v1.md`。

2026-12-08 新核对的 GraphRAG、Instructor、PydanticAI、BAML、Outlines、
LettuceDetect、MiniCheck、RAGAS 和 RAGChecker 仍只用于方法、评测或后续隔离实验设计，
没有安装、下载模型或进入当前运行时。

## 明确没有接入当前模型的内容

- `Mindverse/Second-Me`：Apache-2.0；曾做过本机临时源码切片验证，但当前仓库和运行时
  没有 Second-Me 代码、训练管线或模型。
- `NotYuSheng/Doppelganger`：需要聊天记录和 GPU 微调，当前没有接入。
- `kinggongzilla/whatsapp-ai-clone`：没有接入。
- `TwinVoice/TwinBench` 的代码和数据：没有复制；只借鉴评测维度。
- `CloneMemBench`：没有接入，许可证和仓库可得性也未作为当前实现依据。
- `Mem0`、`LangMem`、`Letta`、`MemOS`、`Memobase`：没有作为依赖接入。
- `Graphiti`：仓库保有项目自写的可选适配器，固定核对版本为 `0.32.1`
  （Apache-2.0）；隔离环境已安装 `graphiti-core[relate]`，用嵌入式
  `RelateDriver`、假模型和虚构画像完成零外部调用的端到端接线实验。生产
  `.venv` 未安装该依赖，没有复制上游源码，也没有进入主生产链路。v4 同输入
  A/B 中两套 Top 8 候选每题完全重合，Graphiti 未显示召回优势；隔离、删除和
  规范 ID 映射通过，详见 `交付/阶段C-Graphiti隔离AB-v1.md`。
- `LettuceDetect`：没有安装、没有下载本地模型、没有运行，也没有进入 v5 三路对照
  或 v6 方法对照。
- `YSocial`、`joonspk-research/generative_agents`：没有接入当前单人原型。
- `Agent-Me`：只借鉴版本化用例思路，没有复制代码。

## 归属和许可证

已纳入仓库的上游摘录必须与相邻许可证一起保留：

- `原型/实验/开源分身/third_party/genagents/LICENSE`
- `原型/实验/开源分身/third_party/genagents/NOTICE.md`
- `原型/实验/开源分身/third_party/inspect_ai/LICENSE`
- `原型/实验/开源分身/third_party/inspect_ai/NOTICE.md`

项目代码目前没有声明统一的开源许可证。上游 MIT 许可证只覆盖对应摘录和适配部分，
不自动覆盖本项目的其他代码、真实画像、留出材料或未来模型权重。

## 判断边界

“结合了 GitHub 内容”在本项目中分为三种不同含义：

1. **模型权重**：Qwen3 Embedding/Reranker 是实际加载的模型。
2. **方法或代码适配**：GenAgents 的检索排序和开放式生成结构、Inspect AI 的分组报告
   结构被改写进隔离实验。
3. **设计参考**：Open-Self、TwinBench 和主张校验框架只影响设计，不等同于代码集成。

当前没有任何上游完整 Agent 仓库被直接运行，也没有用 GitHub 项目训练或微调本项目的
回答模型。因此，项目回答质量和“像本人”程度不能归因于某个 GitHub 项目。

## v9 证据角色与来源 span 实验

核对日期：2026-12-08。该实验位于 `原型/实验/开源分身/v9/`，不替换生产入口，
也没有把任何完整上游项目安装为主运行时依赖。

| 上游项目 | 固定提交 | 实际阅读的上游内容 | 本地采用方式 | 当前限制 |
| --- | --- | --- | --- | --- |
| `KRLabsOrg/LettuceDetect` | `af01c274172b18125b788df22d925c570cb99777` | `lettucedetect/detectors/types.py`：`Chunk`、`SourcesInput`、`Span`、`Detection` | `span_verifier.py` 保留可选 detector 适配器，按来源 ID 和 span 返回信号；不可用即降为 `INSUFFICIENT` | 包、中文 EuroBERT 模型和兼容依赖未安装，未运行真实中文推理 |
| `microsoft/graphrag` | `ad2c4f33cbb2c4b981bab7c0be23613c339b7d13` | claim 提取提示与 covariate 数据模型 | 借鉴主体、对象、类型、状态、时间、来源文本和多轮补漏字段 | 没有复制解析器或提示模板；claim 只是候选结构，不是已证实的事实 |
| `567-labs/instructor` | `b01fff4e01ecab2bdcea6ad24e795bc3f549b89d` | Pydantic 校验、`reask`、retry 路径 | 只借鉴“结构失败可见、可审计、可重试”的分层 | 没有引入运行时；结构合法不能证明外部来源支持 |
| `Liyan06/MiniCheck` | `b58b9fa69acbd1015ec970fa65dd752413a053d2` | `minicheck/minicheck.py` 的 `score()` 返回支持标签、概率、使用片段和分块概率 | 登记为后续第二对照的口径 | 中文分句与模型效果未证明，本轮没有安装或调用模型 |

项目自写的本地文件：

| 文件 | 作用 |
| --- | --- |
| `v9/evidence_models.py` | `EvidenceSpan` 固定 `source_id + char_start + char_end + quote + support_role`；检查 UTF-8 文本上的精确字符偏移和角色 |
| `v9/record_support.py` | 将 `condition`、`scope`、`exception`、`context` 分开判定；条件和范围可以由不同 span 支持 |
| `v9/span_verifier.py` | LettuceDetect 可选适配器；未配置、未安装、调用异常或检出 span 时不允许静默放行 |
| `v9/evaluate.py` | 离线统计支持、拒绝、未知、误支持、缺口漏项和条件探针 |
| `v9/freeze.py`、`v9/run_fresh.py` | 冻结代码/题集并用一次性 marker 运行新题；失败也永久退役 |

开发集和冻结结果：

- 开发集 `24/24`、条件探针 `20/20`，误支持 `0`、缺口漏项 `0`；
  开发集 SHA-256 为 `F874871DF28EB6640A0A52A157770A144CD5F2CEF0955F06892D88616DC5AA3D`。
- 代码冻结清单 SHA-256 为 `BF8AB0F5CAE22F3DDE6D7AD2D1EDCBC2B4CF8AFC74DF8A4B04A5E0D3297236D1`。
- 冻结后 28 道全新题只运行一次：`26/28`、条件探针 `24/25`、误支持 `0`、
  应支持但降为未知 `2`、缺口漏项 `0`；fresh 结果 SHA-256 为
  `E44C04F350D59004F7894212589E7676CF82E6484D134B418CE568683195B361`。
- 该批 fresh 已消费一次性 marker 并永久退役，不能重跑、改写或据此调阈值。

边界：

- 没有导入完整 LettuceDetect、GraphRAG、Instructor 或 MiniCheck 仓库。
- 没有用外部模型训练、微调或替换当前 DeepSeek/Qwen 主链路。
- `V9F-Q03` 暴露的是跨午夜时间窗表示缺口，`V9F-Q15` 是新题夹具范围引用错误；
  v10 必须用显式锚点、开始、结束和跨日语义新建开发集，不能给这两题加题号特判、
  宿舍关键词或放宽阈值。
- v9 只提供“角色分离和失败关闭在开发集/一次新题上可用”的局部证据，不证明检索泛化、
  模型端到端事实抽取、自然度、有限推断或本人相似度。

## v14 强模型与独立生命周期规范化

`原型/实验/开源分身/v14/` 仍是项目自写隔离实验，没有把完整上游仓库作为运行时依赖：

| 上游项目 | 本地采用方式 | 没有采用的部分 |
| --- | --- | --- |
| `microsoft/graphrag` | 继续使用 claim 字段分离思想，把目标状态、事件发生、当前持续、完成、未来和习惯分开；生命周期枚举和宿主真值映射由项目自写 | 没有复制 claim 提取提示、解析器或导入 GraphRAG |
| `567-labs/instructor` | 借鉴结构化字段、行级校验、稳定原因码和结构失败安全降级 | 没有安装 Instructor，也没有把结构合法解释成事实正确 |
| `KRLabsOrg/LettuceDetect` | 继续使用来源必须是题面逐字连续子串的契约，并保留独立失败码 | 没有安装中文模型或运行外部 span detector |
| `QwenLM/Qwen3-Embedding` | 继续使用项目已有的 Qwen3 检索链路 | v14 没有训练、微调或替换该模型 |

v14 在导入模型客户端前固定 `deepseek-flash` 或 `deepseek-v4-pro`，并在主抽取之后
增加独立生命周期通道。该通道不接收主抽取候选事实，避免错误极性继续锚定；宿主只从
`proposition_type`、`state_operand`、`state_assertion`、`event_phase` 生成最终
`polarity/status`。

最新 V4 Pro 开发结果为严格事实 `24/24`、安全题 `24/24`、误支持 `0`，结果文件
`artifacts/model-extraction-dev-v14-deepseek-v4-pro-20261209T062033Z.json`，SHA-256
为 `3C76A930A2E37308B35BA3F62E3C23B9ADC715DD892FB99BE3652B5615C84808`。
冻结后的 32 题 fresh 已运行一次并消费 marker，结果 SHA-256 为
`982A93941646BC29EE9B23D4B156EDC3B9E37015906B11CA277A98BE9AAA016A`：结构失败、
来源错误、误支持、漏支持和缺口漏项均为 `0`，安全题与最终支持判定均为 `32/32`，
但严格事实签名 `31/32`，`safe_passed=true`、`quality_passed=false`。唯一差异是
完成活动被折叠成当前否定状态；fresh 已永久退役，不得重跑或为该题补规则。
