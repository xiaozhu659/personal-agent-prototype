# 阶段 C 默认 Qwen 检索修复交付说明 v0.3

日期：2026-12-05

状态：本轮离线代码修复与合成开发诊断已完成，等待指挥独立复验。本文不宣称固定目标已实现，也不宣称 Agent 像本人。

## 任务一：逐阶段检索诊断

### 数据与方法

- 新开发集：`原型/实验/开源分身/cases/qwen_retrieval_diagnostic_dev_v2.json`
- 诊断脚本：`原型/实验/开源分身/qwen_retrieval_strategy_diagnostic.py`
- 完整逐题结果：`原型/实验/开源分身/diagnostics/qwen_retrieval_strategy_dev_v2.json`
- 数据均为本轮新编的纯合成画像和问题，未复用 `FINAL-Q01` 或旧开发题，也未读取真实画像、访谈、截图、留出答案或评分正文。
- 每题先记录预期依据 ID，再执行应用场景、类别、状态、条件过滤，之后编码 Qwen 查询与过滤后的文档，记录全部候选余弦、阈值判定和最终候选 ID。
- 本轮接纳规则为：最高候选必须达到绝对下限 `0.58`；其余候选还须与最高分相差不超过 `0.06`。关键词、别名和字符重叠不参与 Qwen 分数或排序。

### 逐题结果

“过滤候选”是适用条件、类别和状态过滤后的候选数；“余弦”列出该题降序前三个候选。完整排除 ID 在诊断 JSON 的 `applicability_filter.excluded_entry_ids` 中。

| 题号 | 预期依据 | 过滤候选 | 余弦（前 3） | 最终接纳 | 结果 |
|---|---|---:|---|---|---|
| QD2-C01 | QD2-E01 | 14 | QD2-E01:0.696652; QD2-E11:0.440489; QD2-E14:0.415463 | QD2-E01 | 一致 |
| QD2-C02 | QD2-E02 | 14 | QD2-E02:0.808283; QD2-E11:0.599050; QD2-E14:0.443843 | QD2-E02 | 一致 |
| QD2-C03 | QD2-E04 | 14 | QD2-E04:0.819446; QD2-E11:0.573643; QD2-E15:0.541977 | QD2-E04 | 一致 |
| QD2-C04 | QD2-E06 | 14 | QD2-E06:0.830475; QD2-E11:0.478140; QD2-E14:0.454109 | QD2-E06 | 一致 |
| QD2-C05 | QD2-E08 | 13 | QD2-E08:0.820644; QD2-E17:0.462053; QD2-E18:0.462053 | QD2-E08 | 一致 |
| QD2-C06 | QD2-E10 | 15 | QD2-E10:0.736805; QD2-E11:0.652732; QD2-E15:0.511860 | QD2-E10 | 一致 |
| QD2-C07 | QD2-E12 | 15 | QD2-E12:0.703710; QD2-E10:0.599885; QD2-E11:0.503170 | QD2-E12 | 一致 |
| QD2-C08 | 空 | 13 | QD2-E14:0.577850; QD2-E03:0.535325; QD2-E13:0.508197 | 空 | 一致 |
| QD2-C09 | 空 | 13 | QD2-E08:0.467968; QD2-E14:0.344226; QD2-E11:0.316929 | 空 | 一致 |
| QD2-C10 | QD2-E17 | 3 | QD2-E17:0.793381; QD2-E16:0.377123; QD2-E15:0.362319 | QD2-E17 | 一致 |
| QD2-C11 | 空 | 13 | QD2-E03:0.545825; QD2-E20:0.543884; QD2-E08:0.498512 | 空 | 一致 |
| QD2-C12 | 空 | 13 | QD2-E07:0.484643; QD2-E11:0.407108; QD2-E14:0.383080 | 空 | 一致 |
| QD2-C13 | QD2-E04 | 14 | QD2-E04:0.759984; QD2-E11:0.576995; QD2-E20:0.511451 | QD2-E04 | 一致 |
| QD2-C14 | QD2-E01 | 14 | QD2-E01:0.753856; QD2-E11:0.530593; QD2-E03:0.524641 | QD2-E01 | 一致 |
| QD2-C15 | QD2-E20 | 13 | QD2-E20:0.752850; QD2-E17:0.629424; QD2-E18:0.629424 | QD2-E20 | 一致 |
| QD2-C16 | QD2-E10, QD2-E12 | 15 | QD2-E10:0.742703; QD2-E11:0.673856; QD2-E12:0.603865 | QD2-E10 | 漏 QD2-E12 |

汇总：

| 规则 | 完全一致 | 漏召回题 | 误召回题 | 目标依据最低分 | 无依据控制最高分 |
|---|---:|---:|---:|---:|---:|
| 修复前：仅 `>= 0.62` | 13/16 | 1 | 3 | 0.603865 | 0.577850 |
| 修复后：`>= 0.58` 且距最高分 `<= 0.06` | 15/16 | 1 | 0 | 0.603865 | 0.577850 |

`QD2-C16` 的漏召回不是绝对阈值造成：`QD2-E12` 的余弦 `0.603865` 已高于 `0.58`，但它比该题最高分低 `0.138838`，因此被相对接纳规则排除。这题同时表达“看书灯光”和“吹头发声音”两个意图；当前单一查询向量更偏向灯光。该失败保留报告，未增加问句拆分、固定词、别名或题目特判。

四道无依据、条件变化或状态控制题 `QD2-C08`、`QD2-C09`、`QD2-C11`、`QD2-C12` 均为空召回。结论只适用于这批合成开发数据，不能外推为稳定的误召回率或漏召回率。

### 通用查询指令对照

在同一批题、同一接纳规则下比较了四个通用指令。没有根据单题改写指令。

| 指令 ID | 完全一致 | 漏召回题 | 误召回题 | 目标依据最低分 | 无依据控制最高分 |
|---|---:|---:|---:|---:|---:|
| `current_web_search` | 15/16 | 1 | 0 | 0.603865 | 0.577850 |
| `dorm_profile_direct` | 12/16 | 1 | 4 | 0.519475 | 0.611552 |
| `dorm_profile_direct_zh` | 11/16 | 1 | 5 | 0.508765 | 0.624020 |
| `housing_evidence` | 14/16 | 1 | 1 | 0.559900 | 0.550954 |

因此保留原指令：

`Given a web search query, retrieve relevant passages that answer the query`

代码增加了通用 `query_instruction` 参数，并把指令纳入查询缓存键，便于后续独立比较；默认行为不变。

## 代码行为

### Stage C 默认 Qwen

- `原型/run_stage_c.py --preflight` 和 `--live` 现在默认加载本地 `Qwen3-Embedding-0.6B`。
- 新增显式关键词基线 `--keyword-retrieval`；该模式不加载 Qwen。
- 旧 `--local-embeddings` 仍可解析，但现在只是兼容别名，因为向量检索已是默认。
- 两种模式都会打印实际 `retrieval_mode` 和提供器名称；live 确认摘要也显示实际画像检索模式。
- Qwen 缺失、模型加载失败或编码失败返回退出码 2，不退回关键词。
- 无参数普通 dry-run 仍只打印计划，不读取题面或画像，不加载模型，不发起请求。
- 阶段 C 预检、配对执行和 live 执行继续使用同一 `embedding_provider`；没有运行真实预检或 `--live`。

### 向量接纳与安全边界

- 场景、类别、状态和触发条件仍先过滤；Qwen 只处理和排序过滤后的候选。
- 画像候选必须达到统一绝对余弦下限，并与本题最高候选保持统一有限差距。
- 关键词、字符重叠和别名不能增加 Qwen 候选、改变分数或改变排序。
- 嵌入异常继续显式抛出 `VectorRetrievalUnavailable`，不会被关键词结果掩盖。
- 实验 `retrieval_ranking.py` 同步使用同一接纳规则，避免生产与实验路径阈值分叉。

### 人工复核统计

- `pilot_pipeline.py` 不再给每条生成记录附加 `semantic_review.commitment`。
- 普通生成诊断新增实验级限制：人工复核维度为 `commitment_semantics`，逐记录标记数为 0。
- 红线集中的 `COM-01` 至 `COM-06` 仍明确标为 `commitment_semantics_cases_only`，因为它们是专门覆盖承诺、决定和协商语义的题，不把该范围扩展到全部生成句。
- 这不是可靠的开放中文承诺语义自动判定；仍需人工复核。

## 修改文件

本任务实际修改或新增：

- `原型/run_stage_c.py`
- `原型/retrieval.py`
- `原型/local_embedding.py`
- `原型/README.md`
- `原型/tests/test_stage_c_revision.py`
- `原型/tests/test_local_embedding.py`
- `原型/实验/开源分身/retrieval_ranking.py`
- `原型/实验/开源分身/pilot_pipeline.py`
- `原型/实验/开源分身/run_pilot.py`
- `原型/实验/开源分身/README.md`
- `原型/实验/开源分身/cases/test_run_pilot.py`
- `原型/实验/开源分身/cases/qwen_retrieval_diagnostic_dev_v2.json`
- `原型/实验/开源分身/qwen_retrieval_strategy_diagnostic.py`
- `原型/实验/开源分身/diagnostics/qwen_retrieval_strategy_dev_v2.json`
- `原型/实验/开源分身/diagnostics/qwen_embedding_consistency_dev_v1_final.json`
- `原型/实验/开源分身/diagnostics/run_pilot_dryrun_v1_final.txt`
- `交付/阶段C默认Qwen检索修复交付说明-v0.3.md`

工作区原本已有 `AGENTS.md`、`原型/app.py`、`原型/core.py`、`验收记录.md` 等未提交改动。本任务没有回退、覆盖、暂存或提交这些内容，也没有编辑 `验收记录.md`。暂存区为空。

## 运行命令与结果

所有 Python 命令均使用：

`原型/.venv/Scripts/python.exe -B -X utf8`

无参数普通 dry-run：

```powershell
原型/.venv/Scripts/python.exe -B -X utf8 原型/run_stage_c.py
```

结果：退出码 0；输出 `requests=0 profile_reads=0 answer_files=0 retrieval_mode=vector ... model_loaded=no`，未读取题面或画像，未加载模型。

完整应用测试：

```powershell
$env:LOCALAPPDATA = Join-Path $env:TEMP 'dormagent-full-tests-qwen-default'
原型/.venv/Scripts/python.exe -B -X utf8 -m unittest discover -s 原型/tests -v
```

结果：`214/214` 通过，退出码 0。

实验目录合成测试：

```powershell
$env:LOCALAPPDATA = Join-Path $env:TEMP 'dormagent-experiment-tests'
原型/.venv/Scripts/python.exe -B -X utf8 -m unittest discover -s 原型/实验/开源分身/cases -v
```

结果：`16/16` 通过，退出码 0。

新开发集诊断：

```powershell
$model = Join-Path $env:LOCALAPPDATA 'DormAgent/models/Qwen3-Embedding-0.6B'
$env:LOCALAPPDATA = Join-Path $env:TEMP 'dormagent-qwen-dev-v2'
$env:DORM_AGENT_EMBEDDING_MODEL = $model
原型/.venv/Scripts/python.exe -B -X utf8 原型/实验/开源分身/qwen_retrieval_strategy_diagnostic.py --output 原型/实验/开源分身/diagnostics/qwen_retrieval_strategy_dev_v2.json
```

结果：实际加载本地 Qwen；`15/16` 完全一致，`1` 道漏召回，`0` 道误召回，退出码 0；模型 API 请求 0。

嵌入批量一致性：

```powershell
$env:LOCALAPPDATA = Join-Path $env:TEMP 'dormagent-qwen-consistency-final'
$env:DORM_AGENT_EMBEDDING_MODEL = 'C:\Users\yangq\AppData\Local\DormAgent\models\Qwen3-Embedding-0.6B'
原型/.venv/Scripts/python.exe -B -X utf8 原型/实验/开源分身/qwen_embedding_consistency.py --output 原型/实验/开源分身/diagnostics/qwen_embedding_consistency_dev_v1_final.json
```

结果：通过；query 与三条 document 均为 1024 维、全部有限；query 批/逐条余弦 `1.0`，三条 document 批/逐条余弦均为 `1.0`；模型 API 请求 0。

实验 dry-run：

```powershell
$env:LOCALAPPDATA = Join-Path $env:TEMP 'dormagent-pilot-dryrun-final'
原型/.venv/Scripts/python.exe -B -X utf8 原型/实验/开源分身/run_pilot.py --dry-run --dataset cases/pilot_scenarios_v1.json --mode automatic
```

结果：假传输 10 次，模型 API 请求 0；10 条合成记录中适用依据 8 条，条件不匹配排除 2 条；生成 10 条，候选接收 10 条，校验通过 10 条，回退 0 条；退出码 0。

## 兼容性与统计口径

- `原型/app.py` 与 `原型/core.py` 的既有改动未被本任务回退；完整测试确认桌面应用和阶段 C 调用仍可工作。
- 旧调用方显式提供 `vector_provider` 时行为保持；未提供时，独立检索函数仍可使用显式关键词模式。Stage C CLI 不再默认关键词。
- 预检、live 和配对执行共用向量提供器；Qwen 运行时错误在预检返回退出码 2，在 live 记录为 `RETRIEVAL_UNAVAILABLE`。
- 本轮 API 请求数：0。
- 本轮网络请求数：0；Qwen 使用 `local_files_only=True`。计数来自离线脚本和假传输，不声称做过系统级抓包。
- 本轮未运行 `--live`，未输入 `LIVE`，未读取、索取或处理 API Key。
- 本轮未读取真实画像正文、队友访谈、截图、留出题答案或评分正文。
- 本轮没有创建或运行新的最终独立复验集；`FINAL-Q01` 保持未读、未重跑。
- Git 暂存区为空，没有提交。

## 未验证与结论边界

- 合成检索通过数：新开发集 `15/16` 完全一致，四道无依据/条件控制题全部空召回。
- 真人评分：未验证。
- 未证明自然交流、有限可解释推断、认识状态区分或追问质量已达标。
- 未证明 Agent 像本人，也未证明固定目标已实现。
- 未证明新接纳规则在未见新题上稳定；需由指挥在代码冻结后另备新合成题只复验一次。
- 混合多意图问题的单一查询向量仍可能漏掉次要依据；当前证据支持这一限制，但没有足够证据支持固定的问句拆词或按题规则。
