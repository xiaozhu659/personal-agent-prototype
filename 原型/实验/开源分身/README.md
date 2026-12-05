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
