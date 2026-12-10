# 阶段 C 开放式生成实验

本目录是隔离实验路径。`cases/pilot_scenarios_v1.json` 至 v3 均为开发回归题；`cases/pilot_scenarios_v4.json` 是固定代码和提示词后准备的新合成小样题。运行时只接受 `synthetic_only` 题集和 `SYN-` 依据编号。

从项目根目录运行离线自动取证：

```powershell
$env:LOCALAPPDATA = Join-Path $env:TEMP 'softchuang-stagec-test'
原型/.venv/Scripts/python.exe -B -X utf8 原型/实验/开源分身/run_pilot.py --dry-run --dataset cases/pilot_scenarios_v1.json --mode automatic
```

直接给经过资格检查的依据运行生成对照：

```powershell
原型/.venv/Scripts/python.exe -B -X utf8 原型/实验/开源分身/run_pilot.py --dry-run --dataset cases/pilot_scenarios_v1.json --mode generation-comparison
```

未来首轮真实模型小样的入口必须显式指定 v4 新题集和生成对照模式：

```powershell
原型/.venv/Scripts/python.exe -B -X utf8 原型/实验/开源分身/run_pilot.py --live --dataset cases/pilot_scenarios_v4.json --mode generation-comparison
```

上面是真实运行入口说明；首轮真实运行必须明确指定标为新合成试跑的 v4 或更新题集，并使用 `generation-comparison`。开发题 v1 至 v3 会被拒绝；如果 v4 用于调试，须改标为开发题并换新 v5 题集复验。首轮直给合成依据通过后，后续同题比较才可显式使用自动取证模式。本轮没有运行 `--live`，没有输入 `LIVE` 或密钥，模型 API 请求数为 0。生成对照绕过自动相关性选择和排序，仍按场景、明确条件、有效期、隐私和合成数据范围筛选。未确认的条件不作为依据，并单独传给生成提示。条件适用性只由结构化条件事实判断，字符 n-gram 只用于候选的相关性排序。

运行时仅使用 Python 标准库和项目现有模块。`third_party/` 中的 MIT 许可证、来源、固定提交和改动说明随实验保留。

上游固定提交、实际改写代码、许可证、仅设计参考和未接入项目的完整划分见
`../../../GitHub开源内容使用清单.md`。

`redline_cases_v3.json` 中专门覆盖承诺、决定、协商和假设的题目标为 `commitment_semantics_cases_only` 人工语义复核范围。普通生成记录不再逐条附加人工复核标记；自动检查只拦截可确定的结构、隐私、无依据具体信息和引用状态问题，不能把自动通过当成承诺语义安全。

`qwen_retrieval_strategy_diagnostic.py` 使用 `cases/qwen_retrieval_diagnostic_dev_v2.json` 比较通用查询指令和统一接纳规则：

```powershell
$model = Join-Path $env:LOCALAPPDATA 'DormAgent/models/Qwen3-Embedding-0.6B'
$env:LOCALAPPDATA = Join-Path $env:TEMP 'softchuang-qwen-dev-v2'
$env:DORM_AGENT_EMBEDDING_MODEL = $model
原型/.venv/Scripts/python.exe -B -X utf8 原型/实验/开源分身/qwen_retrieval_strategy_diagnostic.py --output 原型/实验/开源分身/diagnostics/qwen_retrieval_strategy_dev_v2.json
```

该开发集在代码冻结后不再继续用于调参；同题新旧路径诊断和 Qwen 检索诊断都只使用本目录的虚构开发数据，不读取真实画像、答案或留出题。

`reranker_retrieval_diagnostic.py` 比较旧余弦接纳与“嵌入召回 top 8 + 支持性重排”路径。
开发集可继续用于通用方法回归：

```powershell
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
原型/.venv/Scripts/python.exe -B -X utf8 `
  原型/实验/开源分身/reranker_retrieval_diagnostic.py `
  --dataset 原型/实验/开源分身/cases/reranker_retrieval_dev_v1.json `
  --output 原型/实验/开源分身/diagnostics/reranker_retrieval_dev_v1.json
```

`cases/reranker_retrieval_validation_once_v1.json` 是参数冻结后只运行一次的独立验证集。
已有结果不得用于继续调阈值、改指令或重复重跑；通用改进冻结后应另建从未参与调试的新题
复验。该 v1 验证集在本轮没有重跑。

以下 v2 记录只保留为历史证据，不代表当前生产实现。`cases/reranker_retrieval_dev_v2.json`
是 v0.2 分阶段漏召回修复使用的新开发集。
基线诊断中 30 条预期证据全部进入嵌入 Top 8，7 条未通过支持性重排；修复后冻结结果保存在
`diagnostics/reranker_retrieval_dev_v2_frozen.json`，33/33 题完全一致。冻结记录
`diagnostics/retrieval_freeze_dev_v2.json` 保存了参数、规则和生产代码哈希，并明确记录
冻结时全新验证集尚未创建。

`cases/reranker_retrieval_validation_fresh_v2.json` 在冻结后创建，并只运行一次到
`diagnostics/reranker_retrieval_validation_fresh_v2_once.json`。结果为 32 题中
28 题完全一致；29 条预期证据接纳 26 条，3 条漏项均在支持性重排，嵌入召回漏项为 0；
另有 1 条误接纳。该验证集已经用于复验，不得再用于调阈值、改指令或补题面规则后重跑。
本冻结版本结论为“部分通过”，完整记录见
`交付/阶段C-Qwen分阶段漏召回修复与全新复验交付说明-v0.2.md`。

当前生产检索以 v3 诊断为准。`cases/reranker_retrieval_dev_v3.json` 共 30 题；删除按问句
结构触发的分面、类别兜底和相对分差后，结果为 `29/30`，嵌入 Top 8 漏项为 `0`、支持性
重排漏项为 `2`、误接纳为 `0`。删除结构分支前后都是 `29/30`，变化是生产路径不再按题面
表面结构切换接受策略。诊断见 `diagnostics/reranker_retrieval_dev_v3_before.json` 与
`diagnostics/reranker_retrieval_dev_v3_after.json`。

开发完成后冻结生产文件，记录见 `diagnostics/retrieval_freeze_dev_v3.json`。
`cases/reranker_retrieval_validation_fresh_v3.json` 随后只运行一次，结果保存在
`diagnostics/reranker_retrieval_validation_fresh_v3_once.json`：30 题中 `28/30` 完全
一致，嵌入 Top 8 漏项为 `0`，支持性重排漏接纳 `1`、误接纳 `1`。该一次性题集已经退役，
不得重跑，也不得据此修改阈值、提示词、别名或规则。当前检索泛化验收仍未通过。

### v4 通用修复与一次性复验

`cases/reranker_retrieval_dev_v4.json` 是新的宿舍开发集。条件门禁改为“明确条件精确
匹配、其余条件由本地 Qwen Reranker 语义判断”，支持性重排改为原始记录加证据探针。
开发集结果为 `12/20` 完全一致，条件门禁和嵌入 Top 8 漏项均为 `0`，支持漏接纳 `7`，
误接纳 `0`。

冻结前运行：

```powershell
原型/.venv/Scripts/python.exe -B -X utf8 `
  原型/实验/开源分身/support_rerank_fresh_v4_once.py freeze
```

冻结后全新一次性复验只运行一次，结果为 `15/22` 完全一致：条件门禁漏项 `2`、嵌入
Top 8 漏项 `1`、支持漏接纳 `4`、误接纳 `1`，未知缺口正确路由。该批题集已经退役，
不得重跑或据此调参。冻结和结果分别保存在
`artifacts/support-rerank-fresh-v4-freeze.json` 与
`artifacts/support-rerank-fresh-v4-once.json`。

### v5 原子记忆与逐主张验证

`v5/` 是完全隔离的实验路径，不替换生产应用、Stage C 主入口或真实画像小样链路。
它把画像记录限制为单命题原子记录，并比较三条同条件路径：

- `baseline_single_score`：生产单分数检索；
- `atomic_hybrid_question_score`：Qwen dense + 通用中文 BM25 + RRF 混合召回，
  再做问题级支持判断；
- `atomic_hybrid_claim_verify`：使用同一混合召回，但逐条回答主张分别寻找最佳证据。

开发命令需要显式指定尚不存在的输出文件：

```powershell
原型/.venv/Scripts/python.exe -B -X utf8 `
  原型/实验/开源分身/v5/experiment.py `
  --dataset 原型/实验/开源分身/v5/cases/atomic_claim_dev_v5.json `
  --output 原型/实验/开源分身/v5/artifacts/atomic-claim-dev-v5-new.json
```

开发集第二次结果为：生产单分数 `19/27`、问题级 `18/27`、逐主张 `27/27`。
逐主张分支随后被选中并冻结。冻结文件为
`v5/artifacts/atomic-claim-fresh-v5-freeze.json`，记录 9 个代码文件、开发记录来源
和 29 道新题的哈希。

冻结后的 29 道全新题只运行一次，结果保存在
`v5/artifacts/atomic-claim-fresh-v5-once.json`：完全一致 `27/29`，条件门禁漏项
`1`、混合候选召回漏项 `1`、逐主张支持漏项 `0`、误接纳 `1`。因此 v5 泛化验收
未通过。该一次性题集已经退役，不得重跑或据此调阈值、提示词、宿舍关键词和规则。

LettuceDetect 没有运行：当前虚拟环境没有对应包和本地模型，本轮也未联网下载。
完整结果、失败归因和边界见
`交付/阶段C-原子记忆逐主张验证-v5-v1.md`。

### v6 原子范围与混合召回

`v6/` 继续作为完全隔离的实验路径。它在 v5 基础上增加中文单字/双字 BM25、
原题面加回答主张的多查询召回，以及显式对象范围 `scope_terms` /
`exclusive_scope`。对象范围是通用结构化字段，不是按题面添加宿舍关键词。

v6 开发集 30 题的四方法第二次结果为：生产单分数 `14/30`、单字 BM25 加问题级
`17/30`、多查询加逐主张 `29/30`、增加对象范围后 `30/30`。这些结果只用于
组件选型。

开发完成后先冻结 9 个代码文件、共享记录、32 道新题和参数哈希，再离线运行一次：

```powershell
原型/.venv/Scripts/python.exe -B -X utf8 `
  原型/实验/开源分身/v6/freeze_once.py freeze

$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
原型/.venv/Scripts/python.exe -B -X utf8 `
  原型/实验/开源分身/v6/freeze_once.py run
```

一次性复验为 `29/32`：条件门禁漏项 2、支持性判断漏项 1，候选召回漏项、
对象范围拒绝、误接纳和未知缺口错误均为 0。失败分别是支持分 `0.783439` 低于
`0.8`，以及“快见底/余量不足三分之一”“语音通话/视频通话”两类条件语义未被
门禁接纳。该题集已经退役，不得重跑或据此调阈值、提示词和规则。

v6 没有替换生产检索或 Stage C 主入口；回答主张由合成题集预登记，因此不能据此
证明端到端主张生成、自然度或本人相似度。完整记录见
`交付/阶段C-原子范围混合召回-v6-v1.md`。

### v8 效果优先条件状态

`v8/` 是完整授权画像长上下文优先的隔离组件实验。第一模型读取完整画像并生成结构化
证据草稿，强模型事实抽取器提供具体场景事实，Python 只根据结构化事实判断时间、星期、
数量、对象和事件状态，随后由独立复核器检查每条主张。问题与回答主张不能证明自身条件。

开发集为 `30/30`，条件探针 `24/24`；第一模型草稿直出为 `14/30`，有 16 条误接纳。
冻结后全新一次性题当时记录为 `27/28`、条件探针 `19/20`、误接纳 0。后续 v8b
守门器发现该批题至少还有 `V8F-Q10` 的同类分钟编码错误，以及 `V8F-Q17`、
`V8F-Q18` 的来源片段不一致；因此该分数不能视为干净夹具证据。题集已退役，不得
重跑、修正后复用或据此调参。

本轮第一模型草稿为合成预录数据，未调用在线强模型；第二模型复核接口已实现但未调用
第二个在线模型。因此不能据此宣称强模型端到端效果或真实画像效果已经通过。完整记录见
`交付/阶段C-效果优先条件状态-v8-v1.md`。

### v8b 数据守门器与消融骨架

`v8b/` 在 v8 架构前增加失败关闭的评测数据守门器，并提供同题消融骨架：

- `dataset_guard.py` 检查来源片段逐字定位、显式钟点、星期、比例、温度和事件状态；
- `ablation.py` 比较草稿直出、金标准事实和注入式抽取事实；
- `freeze_preflight.py` 在开发集或全新题存在夹具错误、重复题或近似改写时阻断冻结；
- `deepseek_fact_extractor.py` 提供一题一次、严格 JSON、失败关闭的 DeepSeek 事实抽取适配器；
- `run_fact_extraction.py` 默认 dry-run，跨已知本机台账检查 100 元累计预算，live 需要可见终端确认和隐藏 Key。

新开发集包含 30 道宿舍题、24 个条件探针和 25 条来源绑定事实；与 v7/v8 旧题比较后
通过守门。条件探针为 `24/24`，金标准事实开发控制组为 `30/30`，加入冻结入口后的隔离测试 `28/28`。
草稿直出仍按预期出现误接纳，说明安全层和草稿层没有被混在一起计算。

默认 dry-run 已用假传输测试了 30 题完整运行、请求中途失败停止、脱敏半成品保存和
非交互终端阻断。一次受控探针实际请求了 `V8B-Q01`，结算 `¥0.002241` 后因候选
结构无效停止；随后只修改通用 JSON 类型契约和脱敏结构诊断，没有按该题增加特判。
旧版自由标签运行中，30 题全部结构有效，但事实完全一致仅 `8/30`、下游精确题 `19/30`，
误接纳 0、漏接纳 11，其中 21 题返回空事实，最大 completion 仅 183 tokens，不是截断。
字段规范化版随后在负责人本机真实运行：30 次请求全部结构有效并结算，事实完全一致
`23/30`、来源问题 `0`、下游精确题 `29/30`、误接纳 `0`、漏接纳 `1`。仍有 7 题事实签名
不完全一致，涉及周类型、访客完成态、空调状态、非通话事件、打印纸供给和对象遗漏；只有
`V8B-Q17` 影响最终接纳。该题保留为已知弱点，没有增加关键词或题号特判。

已新建 `cases/effect_first_fresh_v8b_once.json`：30 道未运行题和 24 个条件探针。来源守门、
金标准事实 `30/30` 和条件探针 `24/24` 通过后，使用 `fresh_freeze.py` 冻结代码、开发集、
复验集、模板来源、模型和参数。冻结清单为
`artifacts/effect-first-fresh-v8b-freeze.json`，SHA-256
`198F2B97D3F67974C5D1AA084B1C2D2E1E908DEED111066916FA9D5F1EBC6EE1`。
负责人随后在冻结后实际运行全新集一次：30 次请求全部结构有效并结算，事实完全一致
`23/30`、来源问题 `0`、下游精确题 `29/30`、误接纳 `0`、漏接纳 `1`。结果保存在
`artifacts/fact-extraction-fresh-v8b-once.json`，SHA-256
`0B1C28BA6A410D446E79DBBE09A0191F00F1066C0E5F7E2381F01F8234D9F048`。
唯一最终漏接纳是 `V8BF2-Q18` 在同一场景的多个条件中漏抽 `has_paper`；其余 6 个事实
不一致题均被安全拒绝或未知处理。该批全新题已退役，v8b 泛化验收未通过，不能把下游
`29/30` 写成事实抽取准确率。下一轮只能在新的隔离 `v8c` 开发集上验证通用多条件覆盖
和关系抽取。完整记录见 `交付/阶段C-v8b数据守门器与消融骨架-v1.md`。

### v8c 模板逐项抽取开发

`v8c/` 针对 v8b 暴露的“同场景多条件只抽到一个关系”问题，新增模板主序输出契约：

- `condition_templates` 中的每个模板都必须在 `template_results` 中有且只有一个同索引结果；
- `observed=true` 必须给出匹配该模板核心关系的事实，`observed=false` 必须不带事实；
- 显式冲突对象不会被模板对象过滤掉，而是保留实际值交给确定性条件层安全拒绝；
- 主抽取后，同一批模板再执行一次候选事实复核；候选只作为待核查清单，不用来证明自身；
- 运行器每题最多两次请求，首个失败停止，不自动重试，默认 dry-run。

新开发集为 30 道宿舍题、24 个条件探针和 40 条来源绑定事实，开发集 SHA-256 为
`558E9A37572766527C192A7B8011EE16EBFD829A6FD640CC3F64612256B3C44A`。它与
v7/v8/v8b 现有题集通过复用守门。

v8c v1 已真实运行 30 次请求：结构全部有效，事实完全一致 `15/30`、来源问题 `1`、
下游精确题 `24/30`、误接纳 `1`、漏接纳 `5`。失败说明模板结构只能保证“每项都回答”，
不能保证对象、状态和关系内容正确。v1 结果保留为开发诊断，不覆盖。

v8c v2 增加空单位归一化、候选事实复核、唯一题面时刻修正和来源合法事实门禁。
隔离测试 `20/20`、假传输 `30/30`；dry-run 为 30 个开发题、最多 60 次请求，
保守预留 `¥2.812056`，跨已知台账累计已用 `¥0.964863`，剩余 `¥99.035137`。
v2 尚未运行真实模型开发集，因此尚未冻结，也没有 fresh 题；离线结果不证明第二次
模型复核会纠正真实对象/状态。完整记录见
`交付/阶段C-v8c模板逐项抽取开发-v1.md` 和
`交付/阶段C-v8c候选复核与来源门禁-v2.md`。

### v9-v12：来源角色、时间窗与模型契约

- `v9/` 把场景条件、画像范围、例外和上下文拆成不同证据角色，并要求逐字来源定位；
  开发集 `24/24`，但冻结后的新题复验 `26/28`，未通过泛化验收。
- `v10/` 增加跨午夜左闭右开时间窗、规则日锚点和时区缺失失败关闭；开发集 `21/21`，
  冻结后新题复验 `27/27`、探针 `24/24`，已退役。
- `v11/` 把 v10 时间窗与真实模板抽取客户端接起来。离线精确传输为 `24/24`，但
  fresh 只完成前 7 题便在 `V11F-Q08` 结构错误处失败关闭，消耗 15 次请求和
  `¥0.051126`；该批已退役，没有完整准确率。
- `v12/` 通过通用 exact-core 校验、脱敏结构诊断和“已结算结构错误降为 unknown、
  其他不确定状态整体停止”来修复 v11 暴露的问题。校正后的开发运行达到事实完全一致、
  安全题和最终判定 `24/24`，误支持、来源错误、漏支持、缺口漏项和结构失败均为 `0`。
  随后冻结 32 道全新题并一次性运行：安全题和最终支持判定 `32/32`，来源错误、误支持、
  漏支持、缺口漏项和结构失败均为 `0`；事实签名完全一致 `27/32`，因此严格质量门禁
  未通过。5 个差异包含否定状态规范化、对象状态规范化，以及至少 2 个需复核的金标准
  语义问题。fresh marker 已消费，题集永久退役，不能据此给 v12 补单题规则。

以上均不证明真实画像相似度；不得根据 fresh 失败结果补题号、关键词或固定答句。

### v13：否定语义正交化与审计提示保留

`v13/` 是 v12 fresh 退役后的新隔离开发层。它不修改 v12 冻结代码或生产入口，只处理
v12 暴露的通用缺口：

- `polarity=false` 只表示关系为假，`status=negated` 不再作为当前否定状态；
- 当前否定统一为 `polarity=false, status=current`，未来否定保留 `prospective`；
- 第二次候选复核请求重新保留 `TEMPLATE_AUDIT_PROMPT`，避免审计说明被覆盖；
- 开发题覆盖否定相反状态、完成动作与当前状态、未来否定、对象范围和时间窗边界。

新开发集为 32 道宿舍题、4 个条件探针，已通过来源守门和 v5-v12 去重/近似检查；
SHA-256 为 `A5EDE78DF1A964CF9471A78BF20FC902AB21D07CE8A722EBC39326245695D2EE`。
第一轮真实开发运行安全题 `32/32`、误支持/来源错误/漏支持/缺口漏项均为 `0`，但事实
签名只有 `31/32`，唯一差异把模板对象 `on` 替换成 `off`。据此已把 `object` 纳入第五个
不可替换的规范字段，并新增 `FACT_OBJECT_MISMATCH` 结构校验；没有增加宿舍词表或题号
分支。修复后离线测试为 `14/14`，精确离线 runner、生产测试 `335/335`、`py_compile`、
`pip check` 和 `git diff --check` 通过。最新 dry-run 最坏预留 `¥3.588204`，跨已知
台账累计已用 `¥2.397393`、剩余 `¥97.602607`。仍需再次运行同一开发集确认；当前没有
fresh，不能写成真实泛化、真实画像效果或本人相似度已通过。

### v14：强模型选择与独立生命周期规范化

`v14/` 是 v13 fresh 退役后的隔离开发层，不修改 v13 冻结代码、结果或 marker。它完成
两项通用能力：

- `launch_dev.py` 在导入模型客户端之前固定 `deepseek-flash` 或 `deepseek-v4-pro`，
  避免运行中切换模型导致价格和响应校验错位；
- 主抽取后增加一次独立生命周期规范化，逐个模板分别判断目标状态、事件是否发生和
  当前是否持续。完成事件不能被写成从未发生，状态行不能混入完成、未来或习惯状态。

新开发集包含 24 道宿舍题和 4 个条件探针，已通过 v5-v13 全部开发题及退役 fresh 的
重复/近似改写守门；SHA-256 为
`1481743E0C7832CF05E09BB4CE56153148E3D5CD73A79AB8BFA5C9B7B7C61BE6`。

最新 V4 Pro 开发集达到严格事实、安全题和最终判定 `24/24`；冻结后 32 题 fresh 的
安全题和最终支持判定为 `32/32`，但严格事实 `31/32`，`quality_passed=false`，该 fresh
已永久退役。替换结构化事实生命周期层后，隔离测试 `53/53`、生产测试 `342/342`、
`py_compile` 和 `pip check` 通过；固定真值映射位于 `原型/fact_lifecycle.py`，默认
`v14`，`DORM_AGENT_FACT_LIFECYCLE=legacy` 可回退 v13 主抽取。
项目负责人可先通过 `原型/manage_api_key.py store` 在本机隐藏输入一次，
由 Windows 当前用户 DPAPI 将 Key 加密保存在仓库外；之后 v14 开发调试使用
`launch_dev.py --model-profile deepseek-v4-pro --live --use-saved-key` 时不再提示输入
`LIVE` 或 Key。原有人工输入模式仍保留，保存模式只覆盖 v14 开发调试，不放行 fresh、
正式真人留出评测或阶段 D。完整记录见 `交付/阶段C-v14强模型与生命周期规范化-v1.md`。
