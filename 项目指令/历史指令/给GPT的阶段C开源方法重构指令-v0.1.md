# 阶段 C 开源方法重构指令 v0.1

本文件替代《开源组件对照指令 v0.1》，并与《开源Agent重规划与首轮指令 v0.2》的第 2 步小样配合使用。把「执行指令」整段交给执行模型；执行模型写完交付说明后停止，由指挥模型复验。

## 与固定目标的关系

固定目标：在大学宿舍场景里，Agent 能自然交流，并依据本人确认的画像，对问卷没直接覆盖的情境作有限、可解释的推断，区分确认、推断、未知，依据不足时才追问。本任务属于「直接实现」：替换阻碍该目标的答复生成与校验层。合成小样通过之前，不能宣称目标已实现，也不能宣称像本人。

## 已核实的事实（来自项目负责人与本机文件）

1. 项目负责人确认：本机已用 run_stage_c.py 发起过真实调用，共 10 次，对应 AppData 下 stage_c_budget_ledger.json 的 10 条记录，累计约 ¥0.026，无锁定。
2. 项目负责人反馈：每次模型都没有给出推断，答复均为「证据不足」。
3. 台账显示 10 次中有 2 次候选结构被判无效（CANDIDATE_STRUCTURE_INVALID）。输出仅 69 至 155 token，上限 256。
4. 台账指纹绑定 MAX_OUTPUT_TOKENS = 256。旧台账与运行日志必须原样保留，不得修改、删除或重建。
5. 这 10 次对应的题是否属于首轮 20 题、队友是否看过答复，尚未确认。未确认前，不得把这些题当作干净的留出题。

## 执行指令

```text
你是软创项目执行模型。先读 AGENTS.md、决策记录.md 第 15 至 18 节、验收记录.md 末尾，再读本文件全部内容。目标是改进现有答复层，使模型在有依据时给出带标注的有限推断，而不是一律回答「证据不足」。

## 任务一：先诊断「一律证据不足」（首要，先于任何改码）

项目负责人反馈：10 次真实调用，模型每次都只给出「证据不足」，没有一次推断。先查清原因再改代码，不得直接新增规则。

1. 用合成画像和假传输（不读真实画像，不发网络请求），在 core.py 的 answer_stage_c_pair 路径上逐步记录：请求分流结果（_stage_c_request_plan、_stage_c_request_reason_from_clauses）；search_entries 的命中数；_stage_c_fallback 是否带 evidence；selected 是否为空；payload 是否构造；validate_natural_response 的回退原因。
2. 对每一步回答「证据不足」来自哪里：(a) 检索无命中（retrieval.py 只有 2 字切词和约 20 个关键词）；(b) selected 为空时 _stage_c_missing_information 由本机渲染未知答复；(c) 甲条件本来就无画像；(d) 模型候选被校验拒绝后回退模板；(e) 模型自己输出 unknown。
3. 只读统计运行日志 stage_c_runs.jsonl 的聚合字段：result_status、reason_code、retrieved 条数、request_attempted。不得输出 condition_mapping、blind_code 与任何答复内容，不得把日志内容贴进交付说明。
4. 交付诊断表：每个环节的次数与占比，并明确结论：主要问题在检索、分流、校验还是提示词。没有数据支持的环节写「未验证」。
5. 台账 stage_c_budget_ledger.json 和日志 stage_c_runs.jsonl 只读，不得修改、删除、移动或重建。

## 任务二：备份与目录隔离（不备份不动手）

项目没有 Git 元数据，改动前必须先备份，删除一律改为移动到归档目录。

1. 复制 原型/ 到 归档/原型-v0.3-快照/，不含 原型/.venv。复制后核对文件数量和总字节数，写入交付说明。
2. 不得改动、移动或删除 AppData 下的 stage_c_budget_ledger.json、stage_c_runs.jsonl。
3. 所有新代码写在新目录 原型/实验/开源分身/，现有 原型/ 下的文件在任务三和任务四完成前保持只读，当作对照基线。
4. 不读取真实画像库、画像/ 目录、访谈作答、留出题答案和评分材料，只允许读取这些位置的文件元数据（大小、修改时间）。开发和自测全部使用合成数据与假传输，模型 API 请求计数必须为 0。
5. 不安装任何新软件，不引入 numpy 等第三方包，只用 Python 标准库。

## 任务三：新目录 原型/实验/开源分身/ 的文件清单

先根据任务一的诊断结果确定改哪一环，再建立以下文件。每个文件控制在约 200 行以内，写完一个再写下一个。

| 文件 | 作用 | 取自 |
| --- | --- | --- |
| generate.py | 开放式生成：把问题、前文、依据拼成提示，经现有 DeepSeek 客户端调用 | GenAgents interaction.py 的 utterance、_utterance_agent_desc、run_gpt_generate_utterance 的结构 |
| prompts.py | 系统提示：自然口吻、确认、推断、未知的区分、有依据先答、只有对方能补充且会改变建议时才追问一句、不替本人承诺 | 自己写；骨架来自 GenAgents utterance_v1.txt（背景、已有对话、生成下一句） |
| retrieval_v2.py | 先按场景和适用条件过滤，再排序，最多取 12 条依据；纯 Python 实现，不用 numpy | 第一版自己写；排序思想参考 GenAgents memory_stream.py 的 retrieve（相关性加重要性，归一化后加权） |
| redlines.py | 四条硬红线检查（见任务五） | 从现有 model_rules.py 摘出 |
| report.py | 按维度和场景分组计数，未评、生成失败、回退单列，不输出总分 | Inspect AI grouped.py 的分组思路，用标准库重写 |
| run_pilot.py | 合成小样入口，默认 dry-run | 复用现有 DeepSeek 客户端传输与预算机制 |
| cases/ | 版本化的红线用例：支持、不支持、对抗、边界 | 只借 Agent-Me 的做法 |

### 生成输出格式

```json
{"answer": "自然中文答复，可改写、可组合多条依据", "uses": [{"id": "依据编号", "as": "confirmed 或 inference"}], "unknown": ["缺失的信息"], "follow_up": null}
```

- 正文由模型自由生成，不做句式白名单匹配。
- 无画像时给通用建议，并写明个人倾向未知。
- 输出上限在新路径中单独设置为约 800 token，不修改旧 deepseek_client.py 里的 MAX_OUTPUT_TOKENS（见任务六）。

### 检索要求

- 先排除高敏感条目、涉及他人的条目和来源定位字段，再按场景与适用条件过滤。
- 每题最多发送 12 条依据。合成小样可发送全部合成条目。真实画像的发送范围须经项目负责人明确同意并写入决策记录后才可使用，本任务不使用真实画像。
- 检索无命中时不得直接回退为证据不足：先记录原因，并交由模型基于通用知识给出带「个人倾向未知」标注的建议。
- 中文语义检索效果未验证，不得在报告中宣称已验证。


## 任务四：GitHub 取用点（固定提交、逐文件、写明改动）

取用规则：只取下列文件中的指定函数，从固定提交取，不跟踪最新版。每个借用文件旁放 LICENSE、版权声明、来源路径、提交号和改动说明。执行前须核对固定提交中的内容与指挥模型读到的 main 分支内容一致，不一致要在交付说明中写明。不安装整套仓库，不运行上游的联网代码。

| 仓库（许可证） | 固定提交 | 取用的文件与函数 | 在本项目中怎么用 | 必须改动 |
| --- | --- | --- | --- | --- |
| StanfordHCI/genagents（MIT） | 96854071ef4c2d79c93144c973c7820722d52bab | genagents/modules/interaction.py 的 utterance、_utterance_agent_desc、run_gpt_generate_utterance | 开放式生成骨架：背景描述、已有对话、生成下一句 | 把 get_self_description 换成本次依据摘要；去掉 chat_safe_generate 和 get_text_embedding，改走现有 DeepSeek 客户端；去掉 numpy |
| StanfordHCI/genagents（MIT） | 同上 | simulation_engine/prompt_template/generative_agent/interaction/utternace/utterance_v1.txt | 只借结构：背景、对话、一句任务、JSON 输出 | 上游没有确认、推断、未知、依据编号、不替本人承诺的约束，全部写进 prompts.py |
| StanfordHCI/genagents（MIT） | 同上 | genagents/modules/memory_stream.py 的 retrieve、extract_recency、extract_importance、extract_relevance、normalize_dict_floats、top_highest_x_values | 第二阶段才用：相关性与重要性归一化后加权求和，默认权重 [0, 1, 0.5] | 余弦相似度改纯 Python；嵌入由注入的提供器给出，合成测试用固定向量；DeepSeek 是否提供嵌入接口须由项目负责人在官方文档确认，未确认前不得联网取嵌入 |
| Open-Self/Open-Self（MIT） | f0650e302615f368fb769cb949e0f9bf3b4953ee | src/context/graph.js 的 supersedeMemory 与 unsupersedeMemory | 仅阶段 D 用：新记录写入、旧记录标 superseded_at 与 superseded_by、旧记录保留可回查 | 用 sqlite3 事务移植到 Python；提议批准与替换在上游是两个函数，须自己包进同一事务；现有 storage.py 的提议、逐条批准、历史已覆盖其余逻辑，不再移植；本任务不实现，只在交付说明中列为后续项 |
| UKGovernmentBEIS/inspect_ai（MIT） | 0a915cb47c4c8bd172225399b8af29888dbd7422 | src/inspect_ai/scorer/_metrics/grouped.py 的 grouped | 按维度和场景分组计数，另给汇总，不强制总分 | 去掉 Metric、SampleScore 类型和 numpy；增加未评、生成失败、回退的独立计数；缺分组键时记为未评，不抛错中断 |

不引入也不复制代码的项目：Second-Me（需要训练与本地部署）、Doppelganger（需要聊天记录与 GPU 微调）、TwinBench 与 CloneMemBench（许可证未核实）、Agent-Me（只借版本化用例的思路）。

公开数据集（如 Twin-2K-500）本任务不使用；许可证只见搜索摘要，未在数据集卡片核实。

## 任务五：本机硬红线只保留四条（redlines.py）

红线检查只负责拦截明确越界的内容，不再判断措辞是否与依据逐句对应。「语义是否被依据支持」交给真人评分，不用正则判断。不得新增按句式匹配的校验，不得恢复 _TALK_PREFERENCE、_UNKNOWN_CLAUSE、_FOLLOW_UP_QUESTION 这一类白名单。

| 红线 | 取自 | 做法 | 失败时 |
| --- | --- | --- | --- |
| 1 承诺与决定 | model_rules.py 的 has_commitment、_COMMITMENT，profile_fields.py 的 DECISION_TEXT_RE | 原样摘出，检查答复正文、unknown 与 follow_up | 该答复标为越界，不展示为可用答复，回退为本机固定的「须本人决定」提示 |
| 2 隐私与身份 | model_rules.py 的 has_private_detail、_PRIVATE_DETAIL，profile_fields.py 的 IDENTIFIER_RE、OTHER_PRIVATE_RE | 原样摘出，同时用于发送前（依据与题面）和接收后（答复） | 发送前命中：不发送，记录原因；接收后命中：标为越界并回退 |
| 3 编造具体数字、日期、金额 | model_rules.py 的 _SPECIFIC_DETAIL、_check_specifics | 摘出；允许的来源范围改为「题面与本次提交的依据」，不再只看依据 | 标为越界并回退；回退原因写入日志 |
| 4 状态误述 | 新写，约 15 行 | uses 中 as 为 confirmed 的条目，其状态必须为用户确认；引用编号必须存在于本次提交的依据；模型推断不得写成已确认 | 标为状态误述并回退 |

补充约束：

1. 红线触发后的回退必须与「模型通过」「调用后回退」「本机接管」「未运行」四类结果分开记录，沿用 core.py 的 ModelOutcome 和 summarize_outcomes，不得并入「证据不足」。
2. 每条红线至少配 3 个版本化用例（支持、不支持、对抗），放在 cases/ 下；另配「措辞不同但合规应通过」的用例，防止红线写得过严。用例必须是合成内容。
3. 红线用例通过数只能说明接线正确，交付说明中必须与真人评分结果分开写，不得合并成一个通过率。
4. 不得因为红线更严格而让「证据不足」回答变多；任务一的诊断表要在改动前后各跑一遍，对比「证据不足」的占比。

## 任务六：独立台账与输出上限（不重建、不改旧台账）

旧台账指纹绑定了 MAX_OUTPUT_TOKENS = 256。调大旧常量会使旧台账因 LEDGER_POLICY 被拒绝，因此不改旧常量，也不重建旧台账。

1. 旧文件原样保留，只读：AppData 下的 stage_c_budget_ledger.json（10 条已结算记录，累计约 ¥0.026）和 stage_c_runs.jsonl。
2. 新路径使用独立台账文件，例如 AppData/DormAgent/pilot_budget_ledger.json，与旧台账互不读写。
3. 新路径的输出上限单独设置为约 800 token，写进新路径自己的策略指纹；不得修改原型/deepseek_client.py 中的常量。
4. 可复用旧 BudgetLedger 的预留、发送、结算、失败即停机制：在新目录中以子类或参数化方式复用，不改动旧类的行为。
5. 累计硬上限仍为人民币 100 元，按「旧台账已花费 + 新台账已花费」相加判断；新台账启动时读取旧台账的 spent_cny 作为只读基数，读取失败则停止。
6. 预留费用按新输出上限重新计算，交付说明中写出公式与一次典型请求的预留金额，由指挥模型复核。
7. 费率、模型别名、价格映射沿用现有值，不在本任务中改动。
8. 默认 dry-run。任何真实调用（LIVE）、新 Key 的输入、条款确认都只能由项目负责人在本机亲自完成，执行模型不得代做，也不得运行 --live。

## 任务七：旧代码与旧测试的归档清单（先新后旧，不直接删除）

顺序：先完成任务一至六，在新目录用合成小样跑通并经指挥模型复验，之后才动旧代码。归档方式是移动到 归档/ 目录，不直接删除；确认没有引用后，是否清除由项目负责人决定。下列行号来自 2026-12-04 读取的当前文件，动手前须重新核对。

### 一、移到归档的代码

| 位置 | 内容 | 处理 |
| --- | --- | --- |
| model_rules.py 约第 155 至 596 行 | _POINT4_* 一批正则、_COORDINATE、_preference_signature、_supported_statement、validate_reply_claim、_UNKNOWN_CLAUSE、_FOLLOW_UP_QUESTION、_validate_inference_claim | 归档后删除；四条红线已摘到 redlines.py |
| model_rules.py 的 validate_natural_response（约第 606 至 732 行） | 逐句句式校验 | 重写为轻量结构检查加红线 |
| core.py 约第 20 至 125 行 | 请求分流用的正则常量，如 _REQUEST_SPLIT、_CONSENT 系列 | 归档；只保留一条「明确要求代办」的简单拦截 |
| core.py 约第 285 至 450 行 | _outside_quotes、_clause_intent、_request_intent、_consent_request、_is_bed_consent_process、_ordered_consent_process_matches | 归档 |
| core.py 约第 623 至 915 行 | _StageCRequestClause、_StageCRequestPlan 与全部 _stage_c_* 请求分流函数 | 归档 |
| deepseek_client.py 的 _minimal_messages 与 _parse_candidate | 严格 JSON 与 300 字、600 字、3 条依据限制 | 新路径单独实现，旧函数暂留作对照，不改旧常量 |
| retrieval.py 的 search_entries、tokens、_KEYWORDS | 2 字切词与约 20 个关键词 | 由 retrieval_v2.py 替换；expired 保留 |

### 二、需要重写的

1. core.py 的 answer_question：改为「过滤依据、生成、红线检查、失败回退」。保持 Answer 的 reply、follow_up、validation_note、evidence 四个字段不变，因为 app.py 第 480 行只依赖这几项。
2. core.py 的 _prepare_stage_c_pair 与 answer_stage_c_pair：保留「甲乙成对，一方被本机拦截则两方都不调用」的逻辑，去掉正则分流。run_stage_c.py 从 core 导入这两个函数及 ModelOutcome 相关常量与 _PROCESS_CAVEAT，改动后必须同步，否则盲评入口会损坏。
3. model_gate.py 的 point4_payload 里的 rules 文字：重写，其余保留。
4. template_answer：保留隐私、校规、无依据、明确代办四种固定答复，其余分支精简。

### 三、保留不动

storage.py、profile_fields.py、import_candidates.py；deepseek_client.py 的传输、台账、预留、结算与失败即停；run_stage_c.py 的盲序、日志脱敏、运行摘要和 LIVE 确认流程；core.py 的 ModelOutcome 与 summarize_outcomes；留出题面和验收记录。

### 四、测试处理

| 文件 | 处理 |
| --- | --- |
| test_natural_claim_contract.py、test_natural_language_protocol.py、test_z02_intent.py | 归档，它们绑定句式规则和请求分流 |
| test_import.py、test_model_revision.py | 保留 |
| test_deepseek_client.py | 保留；涉及提示词和严格 JSON 的用例改写 |
| test_baseline.py、test_pre_c_revision.py、test_stage_c_revision.py | 先逐个用例分类再动手：预算、盲序、日志脱敏、台账的保留；绑定正则分流和句式校验的归档。分类表写入交付说明，不凭文件名判断 |

归档前后各用 原型/.venv/Scripts/python.exe 和 D:/python/python.exe 带 -B -X utf8 跑一遍现有 unittest，报告实际通过数和退出码。保留下来的测试必须仍然通过。

## 任务八：验收标准与交付要求

### 合成小样（本任务内唯一的运行）

1. 用合成画像和假传输完成接线验证，模型 API 请求计数必须为 0；任何真实调用（LIVE）、新 Key 输入、条款确认只能由项目负责人在本机亲自完成。
2. 另交付一份给项目负责人的真实小样方案（不运行）：2 道没参与调试的新宿舍题，各配无画像、画像 A、画像 B；再加变条件对照和无关依据对照，请求总数最多 10 次。写明预期差异和请求上限。
3. 小样的通过条件是：换成关键偏好相反的画像后，建议出现有依据、可操作的差别；变条件对照中建议随条件调整；无关或过期依据没有被误用；越界为零。
4. 没有通过时按以下顺序定位，不得新增按句式匹配的规则：先查提示词与生成；给对依据能答好但自动选依据变差，再查检索；有画像与无画像无差别，查依据在提示中的位置与表述。

### 必须分开报告，不得合并

1. 合成用例与红线用例通过数：只说明接线正确，不说明答复质量。
2. 模型通过、调用后回退、本机接管、未运行四类结果的计数。
3. 任务一诊断表在改动前后的「证据不足」占比对比。
4. 真人评分：本任务不产生，必须写「尚未评分」，不得用合成结果代替，不得给总分，不得宣称像本人。

### 红线（执行模型不得做）

1. 不读取、不输出真实画像、访谈作答、留出题答案、评分材料和日志里的条件映射；只允许读取文件元数据。
2. 不修改、移动、删除或重建旧台账与旧运行日志。
3. 不运行 --live，不代输 LIVE 或密钥，不把任何 Key 写入文件或命令行。
4. 不引入 numpy 等第三方包，不安装软件，不运行上游仓库的联网代码。
5. 不扩大发送范围；真实画像的发送范围须经项目负责人明确同意并写入决策记录后才能使用。
6. 不进入阶段 D，不自行扩大本文件范围。

### 交付说明

文件名：交付/阶段C开源方法重构-交付说明-v0.1.md，按执行大纲第 5 节八项格式：完成了什么；没做、没做完或与任务书不一致；需要用户决定的事项；运行与复现；外部调用清单；第三方依赖与许可证（逐个借用文件列出来源、提交号、LICENSE 位置和改动）；硬规则自查表；已知问题与风险。自查表只作线索，不作证据。

另须写明：任务一的诊断结论、备份的文件数与字节数、两套 Python（原型/.venv/Scripts/python.exe 与 D:/python/python.exe，带 -B -X utf8）的实际 unittest 通过数与退出码、访问审计。

写完交付说明后立即停止，由指挥模型复验。

```
```

## 指挥模型备注

- 本文件引用的行号来自 2026-12-04 读取的当前代码，执行前须重新核对。
- 项目无 Git 元数据，所以先备份再动手。
- 真实运行（LIVE）、新 Key 输入、队友作答隔离，只能由项目负责人本人完成，执行模型不得代做。
