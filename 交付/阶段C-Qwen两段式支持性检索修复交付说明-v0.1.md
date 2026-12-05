# 阶段 C Qwen 两段式支持性检索修复交付说明 v0.1

日期：2026-12-05

状态：离线修复和诊断完成，等待独立复验。本说明不宣称固定目标、自然交流能力、推断质量或本人相似度已经实现。

## 要解决的问题

上一轮独立复验指出，旧检索路径把“语义相近”直接当成“足以回答问题的依据”。
统一余弦阈值存在两面问题：

- 放宽阈值会把相关话题、相邻情境或表面相似记录错误接纳为依据；
- 收紧阈值会把措辞不同但仍能直接支持回答的记录漏掉。

本轮没有继续寻找另一组关键词、别名、句式特判或单一余弦阈值，而是把检索拆成两段：

1. 结构化适用性门禁；
2. 向量召回后，由本地支持性重排模型判断记录能否直接回答问题。

## 当前实现

检索顺序固定如下：

1. 先执行场景、类别、状态和触发条件门禁；
2. `Qwen3-Embedding-0.6B` 只在通过门禁的记录中召回余弦排序前 8 条；
3. `Qwen3-Reranker-0.6B` 对问题与结构化记录逐条判断支持性；
4. 只接纳支持分 `>= 0.8` 的记录，并按支持分排序。

冻结参数：

- `SEMANTIC_RECALL_LIMIT = 8`
- `SUPPORT_ACCEPT_SCORE = 0.8`

旧的生产接纳参数 `0.58` 余弦下限和 `0.06` 相对差距已从生产检索路径删除。实验脚本
中需要复现旧结果的地方只保留显式 `LEGACY_*` 参数，不再把它们当作当前生产规则。

重排模型使用官方 `yes`/`no` 下一 token logits 的 softmax 支持概率。模型或推理失败会
显式报错：

- 桌面应用停止本次检索并提示原因，不静默改用关键词检索；
- Stage C `--preflight` 和 `--live` 以非零状态停止；
- 关键词路径只能通过 `--keyword-retrieval` 显式选择。

## GitHub 与模型来源

- 官方代码与使用说明：[QwenLM/Qwen3-Embedding](https://github.com/QwenLM/Qwen3-Embedding)。核查了仓库的 `README.md`、`examples/`、`evaluation/` 和技术报告入口，按其公开使用方式实现本地 Transformers 推理。
- 本机模型来自固定 ModelScope 仓库 `Qwen/Qwen3-Embedding-0.6B` 和 `Qwen/Qwen3-Reranker-0.6B`。
- 两个模型权重卡均标注 Apache-2.0。GitHub 代码仓库没有可检测到的仓库级许可证元数据，因此本轮没有复制或内置该仓库的源代码，只采用公开 API 用法与模型权重。
- 本轮没有把 StanfordHCI/genagents、Second-Me、TwinBench 等研究项目直接接入生产路径；它们仍是画像、记忆和评测设计参考，不能替代对当前问答依据支持性的验证。

## 诊断数据与结果

开发集：

- `原型/实验/开源分身/cases/reranker_retrieval_dev_v1.json`
- `原型/实验/开源分身/diagnostics/reranker_retrieval_dev_v1.json`

独立验证集只在参数冻结后运行一次：

- `原型/实验/开源分身/cases/reranker_retrieval_validation_once_v1.json`
- `原型/实验/开源分身/diagnostics/reranker_retrieval_validation_once_v1.json`

结果：

| 数据集 | 旧余弦路径完全一致 | 两段式完全一致 | 两段式漏召回 | 两段式误召回 |
|---|---:|---:|---:|---:|
| 20 题开发集 | 20/20 | 19/20 | 1 条 | 0 条 |
| 21 题独立验证集 | 21/21 | 19/21 | 2 条 | 0 条 |

开发集漏召回：

- `RRD-Q09` 需要 `RRD-E13 + RRD-E14`，当前只接纳 `RRD-E13`；`RRD-E14` 的支持分为 `0.310269`。

独立验证集漏召回：

- `RRS-Q06` 的香水敏感记录 `RRS-E06` 支持分为 `0.568998`，当前未接纳；
- `RRS-Q18` 的个人毛巾不外借记录 `RRS-E17` 支持分为 `0.775864`，当前未接纳。

这两组数据合计仍有 3 个预期条目漏召回，但误召回为 0。验证集运行后没有重新调阈值、
改指令或重跑该验证集。诊断中的阈值扫描只作为观察记录，不能反过来包装成验证集调参。

因此，本轮结果说明两段式路径更保守，减少了“相关但不支持”的误接纳风险；它没有证明
召回已经足够，也不能据此通过上一轮的独立复验阻断项。

## 运行时间与网络边界

本地 CPU 诊断报告记录：

- 开发集：加载约 `9.0` 秒，嵌入约 `3.4` 秒，重排约 `52.5` 秒；
- 独立验证集：加载约 `10.2` 秒，嵌入约 `3.6` 秒，重排约 `58.3` 秒；
- 模型 API 请求 `0`；
- 外部网络请求 `0`；
- 真实画像读取 `0`。

诊断脚本在进程内拦截 socket、DNS、HTTP connect 和 `urlopen`。这只证明诊断进程中的
调用计数为 0，不等于做过系统级抓包。

## 修改文件

- `原型/retrieval.py`：新增 `EvidenceProvider`、top 8 召回、支持性重排接纳和显式失败；删除生产路径的余弦最终接纳规则。
- `原型/local_reranker.py`：新增本地 CPU 重排提供器和“嵌入 + 重排”组合提供器。
- `原型/download_qwen3_reranker.py`：新增固定文件大小与 SHA-256 校验的下载器。
- `原型/app.py`：桌面检索改为完整两段式链；不可用时停止，不回退关键词。
- `原型/run_stage_c.py`：Stage C 默认加载完整链；不可用时非零停止；关键词仅保留显式基线。
- `原型/core.py`：检索提供器类型与 Stage C 配对路径接入支持性重排。
- `原型/tests/test_local_embedding.py`、`原型/tests/test_local_reranker.py`、`原型/tests/test_stage_c_revision.py`：增加召回、接纳、失败关闭、显式基线和 Stage C 入口测试。
- `原型/实验/开源分身/reranker_retrieval_diagnostic.py`：新增旧余弦与两段式的同题诊断。
- `原型/实验/开源分身/cases/`、`原型/实验/开源分身/diagnostics/`：保存开发集、一次性验证集和完整报告。
- `原型/README.md`：同步两模型安装、检索顺序、冻结参数和失败语义。

`验收记录.md` 未由本轮修改；独立验收应由指挥另行追加。

## 模型校验

重排模型关键文件已独立重算：

- `model.safetensors`
  `27cd75a405b9c1b46b59abfd88aaa209e6fed2a1972cde9b70e7659537c5e65b`
- `config.json`
  `d479c427a9ca5295218063d4f9aca4f297ab4ac27487cca7af42c84643d51ef0`

嵌入模型关键文件：

- `model.safetensors`
  `0437e45c94563b09e13cb7a64478fc406947a93cb34a7e05870fc8dcd48e23fd`
- `config.json`
  `b5bf1f51fc45be473a54718cef92448d90a1be001bf9b9a44b8c7f10a19feaa9`

默认模型目录：

- `%LOCALAPPDATA%\DormAgent\models\Qwen3-Embedding-0.6B`
- `%LOCALAPPDATA%\DormAgent\models\Qwen3-Reranker-0.6B`

## 离线复验命令与结果

Python 统一使用 `原型/.venv/Scripts/python.exe`，命令带 `-B -X utf8`。

原型全量测试：

```powershell
$env:LOCALAPPDATA = Join-Path $env:TEMP 'dormagent-full-tests-reranker-v01'
$env:PYTHONPATH = (Resolve-Path '原型/实验/开源分身').Path
$env:SOFTCREATIVE_AUDIT_ROOT = (Get-Location).Path
$env:SOFTCREATIVE_AUDIT_LOG = Join-Path $env:TEMP 'dormagent-audit-full-tests-reranker-v01.jsonl'
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '原型/tests' -p 'test_*.py' -q
```

结果：`223/223` 通过，退出码 `0`；审计计数
`network_attempt_denied=0`、`protected_access_denied=0`。

实验回归：

```powershell
$env:LOCALAPPDATA = Join-Path $env:TEMP 'dormagent-experiment-tests-reranker-v01'
$env:PYTHONPATH = (Resolve-Path '原型/实验/开源分身').Path
$env:SOFTCREATIVE_AUDIT_ROOT = (Get-Location).Path
$env:SOFTCREATIVE_AUDIT_LOG = Join-Path $env:TEMP 'dormagent-audit-experiment-tests-reranker-v01.jsonl'
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '原型/实验/开源分身/cases' -p 'test_*.py' -q
```

结果：`16/16` 通过，退出码 `0`；网络尝试和受保护资料访问计数均为 `0`。

两段式检索诊断：

```powershell
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 `
  '.\原型\实验\开源分身\reranker_retrieval_diagnostic.py' `
  --dataset '.\原型\实验\开源分身\cases\reranker_retrieval_dev_v1.json' `
  --output '.\原型\实验\开源分身\diagnostics\reranker_retrieval_dev_v1.json'
```

开发集结果：旧余弦 `20/20`，两段式 `19/20`，退出码 `0`。

一次性验证命令已经执行并保存结果：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 `
  '.\原型\实验\开源分身\reranker_retrieval_diagnostic.py' `
  --dataset '.\原型\实验\开源分身\cases\reranker_retrieval_validation_once_v1.json' `
  --output '.\原型\实验\开源分身\diagnostics\reranker_retrieval_validation_once_v1.json'
```

验证集结果：旧余弦 `21/21`，两段式 `19/21`，退出码 `0`。该命令不得为了调参或追求
更好结果而重跑；本轮完成说明时没有再次执行。

Stage C 无参数安全 dry-run：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\run_stage_c.py'
```

结果：

```text
mode=dry-run planned=20 reserve=10 requests=0 profile_reads=0 answer_files=0 retrieval_mode=vector provider=Qwen3-Embedding-0.6B + Qwen3-Reranker-0.6B 本地支持性检索 model_loaded=no
```

退出码 `0`。该 dry-run 不读取题面、画像或答案，也不加载模型。

Tkinter 冒烟使用临时虚构内存库，实际加载两个本地模型后完成新增、逐条确认、检索、
室友预览、提议批准和删除。环境为 Python `3.12.10`、Tcl/Tk `8.6.15`、SQLite
`3.49.1`，退出码 `0`。

`git diff --check` 通过。

## 未验证与下一步

- 没有运行 Stage C `--preflight` 或 `--live`；
- 没有读取真实画像、队友答案、评分正文或截图内容；
- 没有输入或保存 API Key；
- 没有调用 DeepSeek 或其他外部模型 API；
- 没有进行真人评分，也没有验证自然度、有限推断质量、认识状态区分或本人相似度；
- 一次性独立验证集没有重跑，也没有根据其中两题漏召回调整参数。

当前仍有漏召回，不能把本轮结果作为“上一轮阻断项已通过”的证据。合理的下一步是保留
现有冻结参数和一次性验证结果，在全新的开发集上设计不依赖固定措辞的通用改进，冻结后
再创建另一批从未用于调试的新合成题复验。只有该复验和后续独立验收完成，才讨论进入
真人留出评测。

固定目标仍未实现；本轮只推进了“依据是否足以支持回答”的离线检索前置。
