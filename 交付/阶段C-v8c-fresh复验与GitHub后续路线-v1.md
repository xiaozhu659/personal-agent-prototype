# 阶段 C：v8c fresh 复验与 GitHub 后续路线 v1

日期：2026-12-08

## 结论

v8c fresh 已按冻结题集完整执行一次，不能再运行、改写或用于调阈值。结果不是单纯的
“模型抽取失败”：

- 32 道题全部完成；
- 实际结算 52 次模型请求，花费 `¥0.665910`；
- 抽取事实完全一致 `25/32`；
- 抽取阶段来源问题 `1`；
- 最终条件判断精确 `29/32`；
- 误接纳 `0`；
- 漏接纳 `3`；
- 意外缺口 `0`；
- 缺口漏项 `0`；
- gold facts 控制组 `32/32`；
- 草稿直出只有 `17/32`，并产生 15 个误接纳，说明结构化抽取和来源门禁确实承担了
  安全作用。

按“安全优先、漏抽进入 unknown/追问可以接受”的标准，这批 fresh 已经证明：

1. 没有把不确定内容包装成确定答案；
2. 没有跨画像记录误接纳；
3. 有 3 条可回答事实被过度保守地降为 unknown；
4. 尚不能把 `29/32` 写成事实抽取完全准确或本人相似度通过。

## 三个失败项

### 条件证据与策略范围被错误绑定

`V8CF-Q01` 的降雨事实抽取完全正确，但“雨点正砸在窗玻璃上”没有同时出现“伞”；
`V8CF-Q30` 的三十一摄氏度事实抽取完全正确，但温度来源没有同时出现“风扇”。当前
记录级范围校验要求同一个条件事实的来源片段再命中所引画像记录的独占范围，于是把正确
条件证据排除了。

这不是宿舍领域关键词缺失，而是证据角色混淆：

- 条件证据负责证明“当前是否下雨/温度是多少”；
- 策略范围负责证明“当前讨论对象是否属于借伞/风扇规则”；
- 两者可以由不同片段分别支持，不能强迫同一片段同时证明两件事。

### 事件状态漏抽

`V8CF-Q13` 明确表达“姨父半小时后会来，目前还没到”，但抽取器没有输出对应的
prospective 事件事实，条件层因此正确进入 unknown。该失败属于覆盖漏项，不是误接纳。

## GitHub 调研

本轮通过 GitHub API 核对了仓库用途、许可证、归档状态和最近推送时间。GitHub 项目
只能提供通用机制，不能直接用它们的演示分数替代本项目中文宿舍场景的 fresh 验证。

| 项目 | 核对状态 | 可借鉴内容 | 本项目边界 |
| --- | --- | --- | --- |
| [microsoft/graphrag](https://github.com/microsoft/graphrag) | MIT，活跃 | claim/covariate 包含主体、对象、类型、状态、日期和 `source_text`；claim 抽取带 continuation/loop，用于补漏。 | 结构化 claim 不代表 claim 已被验证；不能直接承担本项目的条件真假判断。 |
| [567-labs/instructor](https://github.com/567-labs/instructor) | MIT，活跃 | Pydantic 类型模型、字段验证、验证失败反馈和重试。 | 主要解决结构和字段关系，不解决“引用片段是否真的支持事实”的语义问题。 |
| [pydantic/pydantic-ai](https://github.com/pydantic/pydantic-ai) | MIT，活跃 | 端到端类型化输出、工具调用和可记录评测。 | 作为 Python 契约层候选；引入前需证明与现有 DeepSeek OpenAI-compatible 客户端兼容。 |
| [BoundaryML/baml](https://github.com/BoundaryML/baml) | Apache-2.0，活跃 | 类型化函数、结构化输出和 schema 对齐。 | 迁移成本高于在当前客户端上补 Pydantic 契约，暂不作为第一选择。 |
| [dottxt-ai/outlines](https://github.com/dottxt-ai/outlines) | Apache-2.0，活跃 | token 级结构化生成约束。 | DeepSeek API 是否开放等价 grammar 约束尚未证明，不能把它当作现成修复。 |
| [guardrails-ai/guardrails](https://github.com/guardrails-ai/guardrails) | Apache-2.0，活跃 | 将结构校验、任务校验和失败处理分层。 | 可借鉴验证器流水线，不必整体引入运行时。 |
| [KRLabsOrg/LettuceDetect](https://github.com/KRLabsOrg/LettuceDetect) | MIT；最新 release `v0.2.3`；活跃 | 独立 span-level grounding verifier，返回不支持片段及字符位置；提供中文模型入口。 | 中文效果仍需本项目隔离 A/B，不能用仓库平均指标替代；适合作为独立复核器候选。 |
| [Liyan06/MiniCheck](https://github.com/Liyan06/MiniCheck) | Apache-2.0；仓库未归档；最近推送 2025-08 | sentence-level 文档与 claim 支持判断，可本地运行较小模型。 | 中文场景效果未在本项目证明；只能作为第二对照，不应直接替换现有校验。 |
| [vibrantlabsai/ragas](https://github.com/vibrantlabsai/ragas) | Apache-2.0，活跃 | Faithfulness 先拆 claim 再逐项检查；另有 Context Precision 和 Noise Sensitivity。 | 属于评测框架，可能再次依赖 LLM judge，不能当确定性真值。 |
| [amazon-science/RAGChecker](https://github.com/amazon-science/RAGChecker) | Apache-2.0；未归档；最近推送 2024-12 | claim recall、context precision、faithfulness、noise sensitivity 分层诊断。 | 适合评测口径，不负责修复抽取；可作为 v9 指标参考。 |
| [amazon-science/RefChecker](https://github.com/amazon-science/RefChecker) | Apache-2.0，已归档 | 细粒度主张检查与严格聚合。 | 只保留方法参考，不新增对归档仓库的运行时依赖。 |
| [getzep/graphiti](https://github.com/getzep/graphiti) | Apache-2.0，活跃 | 时序知识图和来源 episode。 | 本项目此前隔离 A/B 的 Top 8 与 Qwen 完全一致，没有召回优势；不用于解决本轮语义失败。 |

## 推荐架构

不整体替换当前框架，也不继续在 v8c 上补对象词。下一轮应建立完全隔离的 v9 开发实验：

### 1. 证据使用显式定位

模型不能只返回自由文本 `source_span`。每条事实至少返回：

- `source_id`；
- `char_start` / `char_end`；
- 精确 `quote`；
- 结构化事实三元组；
- `support_role`，只能是 `condition`、`scope`、`exception` 或 `context`。

本机代码用字符偏移重新截取原文，逐字比对 quote。偏移不合法时只能进入 unknown，
不能回退到模糊字符串包含。

### 2. 条件和范围分开验证

- `condition` 证据只证明当前状态；
- `scope` 证据证明讨论对象属于哪条画像规则；
- 一条记录可以同时需要多个证据角色，但不要求同一个 quote 同时覆盖所有角色；
- 范围证据必须来自当前场景或题面，而不是从画像记录回抄；
- 缺任一角色时输出 unknown 或一个具体追问。

### 3. 抽取器和复核器分离

第一模型只提出候选 claim；第二验证器返回：

- `SUPPORTED`；
- `CONTRADICTED`；
- `INSUFFICIENT`。

验证器不能接收金标准、期望条件值或题号。优先在隔离环境比较：

1. 当前 Qwen3-Reranker；
2. LettuceDetect 中文模型；
3. MiniCheck 小模型。

三者只比较同画像、同开发题上的逐 claim 结果。未完成真实中文 A/B 前，不选“最优”
模型，也不把模型自评分当成使用许可。

### 4. 结构化契约只解决结构问题

Instructor/PydanticAI 类仓库可以减少字段缺失和类型错误，但不能证明来源内容正确。
如果 v9 仍出现错误字段，再评估类型化运行时；如果结构正确但语义错误，继续更换 schema
框架没有意义。

## 评测口径

v9 必须分别报告：

1. 事实抽取完全一致；
2. 来源定位错误；
3. 条件证据漏项；
4. 范围证据漏项；
5. 误接纳；
6. 漏接纳转 unknown；
7. 意外缺口；
8. 缺口漏项；
9. 第二验证器与人工判定的混淆矩阵；
10. 请求数、延迟和费用。

安全门槛优先于完全一致率：

- 误接纳必须为 `0`；
- 来源越界必须为 `0`；
- 漏抽必须进入 unknown 或具体追问；
- unknown 不计作事实错误，但单独报告漏答率。

## 停止条件与反过拟合

- v8c fresh 已消费，永久退役，不重跑、不改写、不据此补关键词或规则；
- v9 只使用全新开发题定位通用证据角色问题；
- 开发完成后冻结代码、参数和题集；
- 另建从未运行的新题只复验一次；
- fresh 失败后不得回到同一批题调阈值；
- 若 v9 fresh 仍误接纳，更换独立验证器或抽取模型，不继续堆边界条件；
- 若只有漏抽而没有任何误接纳，优先保留 unknown，不为了追求全对破坏安全边界。

## 当前状态

- 已读取 fresh 结果并完成失败归因；
- 未修改 v8c 冻结代码、题集、参数或输出；
- 未重跑 fresh；
- 未安装、下载或运行新的 GitHub 项目；
- 未读取真实画像或队友答案；
- 下一步如需实施，应新建 v9 隔离目录和全新开发集。
