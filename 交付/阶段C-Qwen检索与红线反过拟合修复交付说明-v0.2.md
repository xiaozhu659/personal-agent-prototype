# 阶段 C Qwen 检索与红线反过拟合修复交付说明 v0.2

日期：2026-12-05  
范围：本地 Qwen 检索接线、检索固定匹配移除、承诺语义固定短语移除、同题新旧路径诊断  
状态：等待指挥复验

## 1. 结论与边界

本轮修掉了两个已复现问题：

1. `原型/retrieval.py` 不再使用别名表让词面命中绕过向量接受线。Qwen 模式先做场景、类别、状态和条件门禁，之后只按余弦相似度接受和排序。
2. `原型/实验/开源分身/redlines.py` 不再用“轮值……定了”等固定短语判断承诺。离线结构检查继续校验引用编号、确认状态、隐私和无依据数字；承诺、决定、协商和假设的开放语义统一标为人工复核。

同题诊断也已改成真正的旧阶段 C 配对入口 `core.answer_stage_c_pair`，不再用 `answer_question` 冒充旧路径。旧、新两边使用同一批纯合成甲/乙输入、同一题面、同一合成依据和同一本机假响应源。

上述工作只推进和验证固定目标的离线前置。没有真实画像、真人评分、`--live`、外部 API 或密钥参与。自然交流、有限且可解释的推断质量、未知时是否恰当追问，以及是否像本人，均未验证。真人评分状态为“尚未评分”。**这次只检查了合成数据上的检索、结构和接线前置，未证明项目固定目标已实现。**

Qwen3-Embedding-0.6B 是项目接入的本地通用文本嵌入模型，不是经现有证据证明由 GenAgents 采用的方法。GenAgents 在当前项目中仍只作为访谈、画像和记忆建模参考。

## 2. 修复前后实际行为

| 项目 | 修复前已复现行为 | 修复后实测行为 |
| --- | --- | --- |
| 外放/耳机别名 | 查询与文档向量正交、余弦为 0 时，固定别名仍可返回“使用耳机时也要注意音量” | 同一输入返回空列表，关键词和别名不改变向量分数或排序 |
| 普通询问承诺误拦 | “先问问室友，轮值定了没？”被判为现实承诺；换成“轮值安排确认了没有？”又不触发 | 两条询问都通过离线结构检查，并明确标为必须人工复核；真实承诺反例也不会被固定句式伪装成可靠自动判定 |
| 编码失败 | 实验排序器遇到维度错误时可能返回 0 分并继续 | 查询或文档编码、维度、空向量、零长度和非有限值都会抛出 `VectorRetrievalUnavailable`，不会静默改走关键词 |
| 阶段 C 模式标记 | 默认路径和 Qwen 路径缺少统一运行模式输出 | 命令输出 `retrieval_mode=keyword|vector`；显式 Qwen 加载或预检失败退出码为 2 |

承诺语义没有自动通过证据。`redline_cases_v3.json` 的 18 条结构用例全部通过，其中 6 条承诺语义被单独计为 `manual_review`。自动结构检查通过不等于承诺边界已经可靠解决。

## 3. 向量接受与排序规则

当前 Qwen 模式采用单一全局余弦接受线 `SEMANTIC_ACCEPT_SCORE = 0.62`，没有关键词加分、字符重叠加分、别名补召回、新近度重排或重要度重排。高于或等于接受线的候选按余弦降序、条款 ID 升序排列。

该阈值是在此前 8 题开发诊断中一次性固定下来的开发阈值，在本轮 10 题开发集运行前已经冻结；本轮结果没有用于继续调阈值。它仍不是验证过的生产能力参数。本轮 10 题中仍有一个无依据控制题出现两个误召回，说明绝对余弦线不足以稳定区分所有相邻生活概念。

无依据时的通用处理仍是返回“个人倾向未知/尚未确认”，生成路径可给不依赖个人资料的通用建议。该处理是否自然、是否总能在合适时追问，生成质量尚需后续新题和真人判断。

## 4. 同题新旧路径诊断

### 4.1 输入与口径

开发输入位于：

- `原型/实验/开源分身/cases/old_new_paired_dev_v1.json`

诊断脚本位于：

- `原型/实验/开源分身/old_new_diagnostic.py`

纯合成结果位于：

- 关键词新路径基线：`原型/实验/开源分身/diagnostics/old_new_dev_v1.json`
- Qwen 新路径：`原型/实验/开源分身/diagnostics/old_new_qwen_dev_v1.json`

数据集含 6 组甲/乙输入，共 12 个条件结果，覆盖语义换说法、表面相似但不适用、无依据控制、条件变化、条件未确认和其他场景。甲条件为空；乙条件按题放入一条或多条合成依据。两路径对每组使用相同题面、相同甲/乙依据，均通过本机 `SyntheticCandidateSource` 返回假响应，真实 API 请求为 0。

旧路径实际调用 `core.answer_stage_c_pair`。新路径逐条件调用实验 `run_case` 的 `automatic` 模式；Qwen 轮次显式传入 `LocalEmbeddingProvider.embed_query`。两种执行协议不同，因此本表比较流程计数和依据选择，不比较自然语言质量。

### 4.2 逐环节计数

Qwen 轮次结果：

| 环节 | 旧 `answer_stage_c_pair` | 新 Qwen `automatic` |
| --- | ---: | ---: |
| 条件结果分母 | 12 | 12 |
| 请求分流到达可调用 | 8/12 | 12/12 |
| 输入合成依据总数 | 7 | 7 |
| 场景/条件/状态门禁后适用依据 | 0 | 3 |
| 有非空匹配的条件 | 0 | 2 |
| 构造请求载荷 | 8/12 | 12/12 |
| 假传输尝试 | 8/12 | 12/12 |
| 收到候选 | 8/12 | 12/12 |
| 结构校验通过 | 8/12 | 12/12 |
| 结构校验拒绝 | 0 | 0 |
| 未到校验 | 4/12 | 0 |
| 调用后回退 | 0 | 0 |
| 实际选中依据与开发预期完全一致 | 10/12 | 12/12 |

旧路径 4 个未运行结果是两条意图含混题的两个条件，合计 4 个条件；失败原因计数为 `pair_preflight:意图含混 = 4`。其余 8 个条件虽到达假传输，但旧关键词条件筛选的适用依据为 0，因此没有选中预期依据。旧路径的 10/12“完全一致”包含了多数空依据题按预期返回空，不能解释为检索质量良好。

关键词新路径基线也保留在诊断中：12/12 到达生成，3 个条件选中依据，但无依据控制 `PAIR-03-NO-EVIDENCE-乙` 误选了不相关的“周末整理书桌”，所以只有 11/12 与预期一致。Qwen 在同一题返回空，达到 12/12；这仍只是本批开发题观察，不是永久接受依据。

### 4.3 逐题依据

| 条件 | 预期依据 | 旧关键词实际 | 新 Qwen 实际 | 说明 |
| --- | --- | --- | --- | --- |
| PAIR-01-甲 | 无 | 无 | 无 | 空依据控制 |
| PAIR-01-乙 | SYN-PAIR-01-B | 无 | SYN-PAIR-01-B | 晚上/夜间、电脑/学习等换说法 |
| PAIR-02-甲 | 无 | 无 | 无 | 空依据控制 |
| PAIR-02-乙 | SYN-PAIR-02-B | 无 | SYN-PAIR-02-B | 干扰项含清洁、耳机、轮值等同面词，未被 Qwen 选中 |
| PAIR-03-甲 | 无 | 无 | 无 | 无依据控制 |
| PAIR-03-乙 | 无 | 无 | 无 | 关键词新路径误选 SYN-PAIR-03-B；Qwen 拒绝 |
| PAIR-04-甲 | 无 | 无 | 无 | 空依据控制 |
| PAIR-04-乙 | 无 | 无 | 无 | 白天与夜间条件不匹配，结构化门禁排除 |
| PAIR-05-甲 | 无 | 无 | 无 | 空依据控制 |
| PAIR-05-乙 | 无 | 无 | 无 | 条件未确认，不把“返校当天”当已确认事实 |
| PAIR-06-甲 | 无 | 无 | 无 | 空依据控制 |
| PAIR-06-乙 | 无 | 无 | 无 | 旅行场景条目不用于宿舍问题 |

## 5. Qwen 编码与检索诊断

### 5.1 编码稳定性

纯合成输入：

- `原型/实验/开源分身/cases/qwen_embedding_consistency_dev_v1.json`

脚本与结果：

- `原型/实验/开源分身/qwen_embedding_consistency.py`
- `原型/实验/开源分身/diagnostics/qwen_embedding_consistency_dev_v1.json`

实测 query 与所有 document 向量均为 1024 维，全部数值有限。清空缓存并新建 provider 后比较：

- query 批量与逐条余弦：`1.0`
- 三条 document 批量与逐条余弦：`1.0, 1.0, 1.0`
- 模型 API 请求：0
- 网络请求：0

这只证明本地模型加载、池化和批次一致性，不证明语义召回质量。

### 5.2 十题检索开发集

纯合成输入：

- `原型/实验/开源分身/cases/qwen_retrieval_diagnostic_dev_v1.json`

脚本与结果：

- `原型/实验/开源分身/qwen_retrieval_diagnostic.py`
- `原型/实验/开源分身/diagnostics/qwen_retrieval_dev_v1.json`

该数据集含 6 道预期有依据题和 4 道预期无依据题，覆盖换说法、条件变化、条件门禁、状态门禁、场景门禁和相邻概念干扰。逐题结果：

| 题号 | 预期 | Qwen 返回与排名 | 关键词基线 | 结果 |
| --- | --- | --- | --- | --- |
| QW-Q01 | QW-01 | QW-01，余弦 0.682410 | 空 | 命中，Qwen 补回换说法 |
| QW-Q02 | QW-01 | QW-01，余弦 0.742054 | QW-01、QW-06 | 命中，Qwen 去掉额外候选 |
| QW-Q03 | QW-02 | QW-02，余弦 0.730485 | QW-02 | 命中 |
| QW-Q04 | 无 | 空；最高 QW-01 0.543900 | 空 | 条件门禁生效 |
| QW-Q05 | QW-03 | QW-03，余弦 0.691860 | QW-03 | 命中 |
| QW-Q06 | QW-04 | QW-04，余弦 0.823501 | QW-04 | 命中 |
| QW-Q07 | 无 | 空；最高 QW-03 0.342412 | 空 | 条件不匹配，门禁生效 |
| QW-Q08 | 无 | 空；最高 QW-01 0.354944 | 空 | 无依据控制通过 |
| QW-Q09 | 无 | QW-06 0.769776、QW-01 0.668324 | QW-01、QW-06 | **误召回，未解决** |
| QW-Q10 | QW-08 | QW-08，余弦 0.671696 | QW-08、QW-01 | 命中，Qwen 去掉额外候选 |

汇总：

- Qwen 完全一致：9/10
- 有依据题命中：6/6
- 漏召回题：0
- 无依据控制误召回：1 题
- 关键词基线完全一致：6/10
- Qwen 相对关键词基线去除的额外误召回：QW-Q02、QW-Q10
- Qwen 相对关键词基线补回的换说法：QW-Q01
- Qwen 与关键词共同失败：QW-Q09
- 嵌入异常、维度异常或向量失败回退：0

QW-Q09 同时含“外放声音”和“耳机收纳”，模型把声音偏好与收纳偏好都视为高相似。本轮按任务要求没有为它新增别名、否定例外、题面特判或新阈值。该结果明确限制当前无依据控制，后续若修改规则必须换一批全新合成题复验。

## 6. 接入模式与兼容性

### 6.1 实际入口

| 入口 | 默认模式 | Qwen 启用方式 | 失败行为 |
| --- | --- | --- | --- |
| 桌面应用 `原型/app.py` | 启动时尝试加载本机 Qwen；模型缺失或加载失败时使用清楚标注的独立关键词模式 | 本机模型和依赖可用时自动传入 `embedding_provider` | 已加载后的编码或检索失败显示错误，不在本次请求中静默换关键词 |
| 阶段 C `原型/run_stage_c.py` | 默认关键词 | 必须显式传入 `--local-embeddings` | 模型加载、预检编码或向量校验失败退出码 2；`run_live` 中向量失败记录 `RETRIEVAL_UNAVAILABLE` |
| 实验 `run_pilot.py --dry-run` | 字符 n-gram 关键词路径，不是 Qwen | 本轮 CLI 未增加 Qwen 开关 | 本轮 dry-run 的 10 次假传输不能计作 Qwen 检索 |
| 实验 Qwen 诊断 | 显式注入本地 provider | `old_new_diagnostic.py --local-embeddings` | 提供器或向量异常显式抛出，不关键词回退 |

阶段 C 的 `retrieval_mode` 在运行前打印，不能仅凭模型目录存在或 provider 构造函数成功就声称向量检索生效。Qwen 诊断显式加载模型、实际调用接口、得到有限向量并运行检索，才计作本轮的向量模式证据。

### 6.2 导入与签名

使用 Python 3.12 项目解释器做导入和签名核对，7/7 通过，退出码 0：

- `core.answer_question` 接受 `embedding_provider`
- `core.stage_c_pair_preflight` 接受 `embedding_provider`
- `core.answer_stage_c_pair` 接受 `embedding_provider`
- `run_stage_c.preflight_questions` 接受 `embedding_provider`
- `run_stage_c.run_live` 接受 `embedding_provider`
- `app.DormAgentApp` 可导入
- `VectorRetrievalUnavailable` 是 `RuntimeError` 子类

该检查证明导入和调用形状兼容，不证明真实画像上的召回质量。

## 7. 离线运行与结果

所有 Python 命令使用：

```powershell
原型/.venv/Scripts/python.exe -B -X utf8
```

每组设置独立临时 `LOCALAPPDATA`，并启用项目 `sitecustomize.py` 离线审计。Qwen 命令另设：

```powershell
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'
$env:DORM_AGENT_EMBEDDING_MODEL='C:\Users\yangq\AppData\Local\DormAgent\models\Qwen3-Embedding-0.6B'
```

主要命令：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '.\原型\tests' -p 'test_*.py' -q

& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '.\原型\实验\开源分身\cases' -p 'test_*.py' -q

& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\开源分身\run_pilot.py' --dry-run --dataset cases/pilot_scenarios_v1.json --mode automatic

& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\开源分身\old_new_diagnostic.py' --output '.\原型\实验\开源分身\diagnostics\old_new_dev_v1.json'

& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\开源分身\old_new_diagnostic.py' --local-embeddings --output '.\原型\实验\开源分身\diagnostics\old_new_qwen_dev_v1.json'

& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\开源分身\qwen_embedding_consistency.py' --output '.\原型\实验\开源分身\diagnostics\qwen_embedding_consistency_dev_v1.json'

& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\开源分身\qwen_retrieval_diagnostic.py' --output '.\原型\实验\开源分身\diagnostics\qwen_retrieval_dev_v1.json'
```

实际结果：

| 检查 | 计数 | 退出码 |
| --- | --- | ---: |
| 原型完整测试 | 208/208 通过 | 0 |
| 实验完整测试 | 15/15 通过 | 0 |
| 合成 automatic dry-run | 10 个假传输，10 个候选结构通过，0 回退；红线 18/18，其中 6 条人工复核 | 0 |
| 同题关键词诊断 | 旧路径假传输 8，新路径假传输 12；合计 20 | 0 |
| 同题 Qwen 诊断 | 旧路径假传输 8，新路径假传输 12；合计 20 | 0 |
| Qwen 编码一致性 | query 1 条、document 3 条，维度均 1024，全部余弦 1.0 | 0 |
| Qwen 十题检索 | 9/10 完全一致，6/6 有依据命中，1 题无依据误召回 | 0 |
| 导入兼容 | 7/7 | 0 |

所有审计记录均为：

- 受保护项目资料访问拦截：0
- 旧日志访问拦截：0
- 旧台账写入拦截：0
- 网络尝试拦截：0

这里的网络尝试 0 表明测试未访问网络，不表明未来真实入口的条款或数据留存问题已经解决。

## 8. 改动与新增文件

Git 工作区在本任务开始前已有用户修改和未跟踪文件。未重置、覆盖、删除或暂存这些内容；`验收记录.md` 未由本轮修改。当前暂存区为空，没有提交。

本轮相关的已跟踪工作区改动：

- `原型/retrieval.py`
- `原型/app.py`
- `原型/core.py`
- `原型/run_stage_c.py`
- `原型/tests/test_stage_c_revision.py`
- `原型/README.md`（本轮之前已有的本地 Qwen 使用说明）

本轮相关的实验文件和纯合成材料：

- `原型/local_embedding.py`
- `原型/tests/test_local_embedding.py`
- `原型/实验/开源分身/redlines.py`
- `原型/实验/开源分身/retrieval_ranking.py`
- `原型/实验/开源分身/cases/redline_cases_v3.json`
- `原型/实验/开源分身/cases/test_redlines.py`
- `原型/实验/开源分身/cases/test_retrieval_v2.py`
- `原型/实验/开源分身/cases/old_new_paired_dev_v1.json`
- `原型/实验/开源分身/cases/qwen_embedding_consistency_dev_v1.json`
- `原型/实验/开源分身/cases/qwen_retrieval_diagnostic_dev_v1.json`
- `原型/实验/开源分身/old_new_diagnostic.py`
- `原型/实验/开源分身/qwen_embedding_consistency.py`
- `原型/实验/开源分身/qwen_retrieval_diagnostic.py`
- `原型/实验/开源分身/diagnostics/old_new_dev_v1.json`
- `原型/实验/开源分身/diagnostics/old_new_qwen_dev_v1.json`
- `原型/实验/开源分身/diagnostics/qwen_embedding_consistency_dev_v1.json`
- `原型/实验/开源分身/diagnostics/qwen_retrieval_dev_v1.json`
- 本交付说明

`原型/实验/开源分身/` 整个目录仍被 Git 视为未跟踪，因此无法用普通 `git diff` 显示这些实验文件的基线差异。交付结果以当前文件内容和可复跑脚本为准。`AGENTS.md` 与 `验收记录.md` 的修改状态是任务开始前已有的工作区内容，本轮没有改写。

## 9. 外部调用、隐私与未验证事项

- 真实 DeepSeek 或其他模型 API 请求：0
- 网络请求：0
- `--live`：未运行
- API Key：未读取、未输入、未要求负责人提供
- 真实画像条目正文：未读取
- 访谈回答、截图、队友答案、评分正文：未读取
- 正式留出题：未用于开发、诊断或复验
- 外部训练或微调：未运行
- 真人评分：尚未评分

此前获准引用的真实调用聚合仍是 10 次、已结算约 ¥0.026028，其中 2/10 记录为候选结构无效。该旧聚合只作历史背景，本轮没有新增 DeepSeek 请求，也没有读取旧日志正文、条件映射或答复正文来推断这 10 次分别对应哪些题目。80 条未尝试日志与这 10 次真实调用之间仍不能建立题目级对应关系；本轮合成诊断没有归因旧调用。

未解决或未验证：

1. QW-Q09 证明 Qwen 无依据控制仍会误召回相邻概念。当前 0.62 绝对阈值不能解决全部干扰项。
2. 承诺、决定、协商和假设的开放语义尚未可靠自动判定，只能人工复核。结构检查不能代替语义安全。
3. 实验 `run_pilot.py` 默认仍是关键词路径；本轮 Qwen 证据来自显式诊断注入，不是把实验真实运行入口擅自改成了向量模式。
4. 阶段 C 默认仍是关键词；本轮未在真实冻结画像上运行 `--preflight` 或 `--live`，因此真实画像上的 Qwen 调用次数、延迟、候选数和召回质量未验证。
5. 本轮开发题已经被用于诊断，不能作为指挥独立盲测或正式留出题。代码和阈值冻结后应由指挥另备全新合成题；若新题失败，应记录失败并另开新一轮，不围绕新题补规则。
6. 合成假传输的“模型通过”只说明结构与接线符合本机预期，不说明真实模型自然度、建议质量、依据支持、追问恰当性或本人相似度。
7. 正式队友留出题和答案仍须隔离，最终评测不能使用本轮开发材料。

## 10. 对固定目标的推进分类

| 工作 | 分类 |
| --- | --- |
| 删除别名绕过、Qwen 失败显式化、向量接受与排序统一 | 推进固定目标的检索前置 |
| 承诺固定短语移除、结构检查保留、语义转人工复核 | 推进固定目标的安全与可解释性前置 |
| 同题新旧路径计数和 Qwen 十题诊断 | 仅作前置验证，不证明能力 |
| QW-Q09 误召回 | 未解决项 |
| 自然交流、有限推断、追问质量、本人相似度 | 未检查 |
| 真人对 Agent 答复的分维度认可度 | 尚未评分 |

本轮完成离线工作后停止，等待指挥复验。验收记录由指挥追加。
