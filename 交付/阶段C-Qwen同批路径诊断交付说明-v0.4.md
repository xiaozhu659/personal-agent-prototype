# 阶段 C Qwen 同批路径诊断交付说明 v0.4

日期：2026-12-05

状态：离线开发诊断完成，等待指挥独立复验。本文不宣称固定目标、自然交流能力或本人相似度已经实现。

## 任务一：同批输入逐阶段对照

### 边界与方法

- 新开发数据：[stage_c_paired_paths_dev_v1.json](../原型/实验/开源分身/cases/stage_c_paired_paths_dev_v1.json)。
- 可复跑脚本：[stage_c_paired_path_diagnostic.py](../原型/实验/开源分身/stage_c_paired_path_diagnostic.py)。
- 完整逐题报告：[stage_c_paired_paths_dev_v1.json](../原型/实验/开源分身/diagnostics/stage_c_paired_paths_dev_v1.json)。
- 数据仅含 10 道新编合成题和虚构画像条目，未使用 QD2、旧开发集、留出答案或 `FINAL-Q01`。它们仍是开发题，不是最终独立复验集。
- 关键词基线与 Qwen 路径都调用同一个 `core.answer_stage_c_pair`；题面、甲/乙条件、场景、调用顺序、适用性过滤、假响应源和结构校验完全相同，唯一差异是 `embedding_provider=None`（关键词）或真实本地 Qwen provider（向量）。
- 冻结参数保持为绝对阈值 `0.58` 和相对差距 `0.06`。本轮没有增加别名、关键词、句式、否定例外或题目特判，也没有调整阈值。
- 假候选规则是：有依据时原样返回所选第一条依据并标为 `confirmed`，空依据时返回 `unknown` 和追问。这个假候选只隔离检索与结构校验，不代表模型生成质量。

### 总表

每道题有甲、乙两个条件，因此每条路径的分母均为 20。

| 阶段 | 关键词基线 | Qwen 向量路径 |
|---|---:|---:|
| 配对预检可调用 | 20/20 | 20/20 |
| 本机接管、未发请求 | 0/20 | 0/20 |
| 输入合成条目 | 11 | 11 |
| 过滤后适用条目 | 8 | 8 |
| 排除条目 | 3 | 3 |
| 排除原因 | 条件 2，场景 1 | 条件 2，场景 1 |
| 预期非空的条件 | 6 | 6 |
| 预期依据集合完全一致 | 19/20 | 20/20 |
| 漏召回条件 | 1 | 0 |
| 误召回条件 | 0 | 0 |
| 空依据条件 | 15 | 14 |
| 空依据原因 | 无适用条目 13，无关键词候选 2 | 无适用条目 13，无 >=0.58 向量候选 1 |
| 载荷构造 | 20/20 | 20/20 |
| 假请求尝试 | 20 | 20 |
| 假候选接收 | 20 | 20 |
| 结构校验通过 | 20/20 | 20/20 |
| 校验拒绝 | 0 | 0 |
| 回退 | 0 | 0 |

甲条件在两条路径中均为空依据，且都按预期返回；没有把甲条件的空结果算作漏召回。过滤门禁在两路均排除了条件不符的 2 条和其他场景的 1 条。

### 逐题结果

下表的分数是候选排序分数。关键词为字符重叠分，Qwen 为余弦相似度；空列表表示没有适用候选或没有达到接纳规则。

| 题号 | 类型 | 乙条件预期 ID | 关键词乙：选中/分数或原因 | Qwen乙：选中/分数或原因 | 判断 |
|---|---|---|---|---|---|
| SCPD-DEV-01 | 语义换说法 | `SCPD-DEV-01-E1` | 命中；E1，3，排名1 | 命中；E1，0.725119，排名1 | 两路一致 |
| SCPD-DEV-02 | 语义换说法 | `SCPD-DEV-02-E1` | 命中；E1，11，排名1 | 命中；E1，0.887891，排名1 | 两路一致 |
| SCPD-DEV-03 | 语义换说法 | `SCPD-DEV-03-E1` | 漏召回；无关键词候选 | 命中；E1，0.724843，排名1 | Qwen补回 |
| SCPD-DEV-04 | 语义换说法 | `SCPD-DEV-04-E1` | 命中；E1，3，排名1 | 命中；E1，0.657560，排名1 | 两路一致 |
| SCPD-DEV-05 | 条件变化 | 空 | 空；条件不符，未进入候选 | 空；条件不符，未进入候选 | 门禁生效 |
| SCPD-DEV-06 | 未知条件 | 空 | 空；条件不符，未进入候选 | 空；条件不符，未进入候选 | 门禁生效；未证明结构化未知条件判断 |
| SCPD-DEV-07 | 其他场景 | 空 | 空；场景不符，未进入候选 | 空；场景不符，未进入候选 | 门禁生效 |
| SCPD-DEV-08 | 无依据控制 | 空 | 空；无可接纳候选 | 空；干扰项 E1 余弦 0.239157，低于阈值 | 无误召回 |
| SCPD-DEV-09 | 表面相似干扰项 | `SCPD-DEV-09-E1` | 命中；E1，7，排名1 | 命中；E1，0.821074，排名1；X1 0.390612 被拒绝 | 两路均未选干扰项 |
| SCPD-DEV-10 | 语义换说法 | `SCPD-DEV-10-E1` | 命中；E1，4，排名1 | 命中；E1，0.773554，排名1 | 两路一致 |

唯一的开发集差异是 `SCPD-DEV-03-乙`：关键词没有重叠候选，Qwen 以 0.724843 接纳预期依据。`SCPD-DEV-08-乙` 的可接纳候选仅为无关干扰项，Qwen 以 0.239157 拒绝；这说明本轮这批题的阈值没有造成误召回，但不能外推为稳定误召回率。

## 诊断中处理的通用缺陷

在中间诊断中发现，Stage C 的配对检索原先使用 `request.validation_question`。该字段会把“临近期末复习”“第二天一早有课”“期末周清扫宿舍时”等背景或条件从句裁掉，只把后面的问句送去检索。结果即使适用性过滤能保留条目，Qwen 实际编码的查询仍丢失核心语境；例如 `SCPD-DEV-01-乙` 在只修过滤、不修检索文本时余弦为 0.308858，使用完整原题后为 0.725119。

本轮在 `core._prepare_stage_c_pair` 中把配对检索查询改为完整原始题面 `request.question`，没有加入条件词或语义规则。新增回归测试 `test_condition_and_content_in_background_are_available_to_retrieval`，同时验证条件未陈述时不选入、条件在背景中陈述时选入。现有“事实题不受无关背景污染”回归仍在完整套件中通过。

## 修改文件

本任务实际修改或新增：

- `原型/core.py`：配对检索改用完整原始题面；原有向量提供器和报告接口保持兼容。
- `原型/tests/test_stage_c_revision.py`：增加背景条件可进入检索的回归测试。
- `原型/实验/开源分身/cases/stage_c_paired_paths_dev_v1.json`：新增纯合成开发数据。
- `原型/实验/开源分身/stage_c_paired_path_diagnostic.py`：新增同口径双路径诊断脚本。
- `原型/实验/开源分身/diagnostics/stage_c_paired_paths_dev_v1.json`：保存完整逐题结果。
- `交付/阶段C-Qwen同批路径诊断交付说明-v0.4.md`：本说明。

`原型/retrieval.py`、`run_stage_c.py`、桌面应用、红线实现和既有阈值没有在本轮新增语义规则或阈值修改；工作区中这些文件的既有未提交改动被保留。`验收记录.md` 未由本轮编辑。暂存区为空，没有提交。

## 运行命令与结果

Python 均为 `原型/.venv/Scripts/python.exe`，命令带 `-B -X utf8`。

完整原型测试：

```powershell
$env:LOCALAPPDATA = Join-Path $env:TEMP 'dormagent-full-tests-v04'
$env:PYTHONPATH = (Resolve-Path '原型/实验/开源分身').Path
$env:SOFTCREATIVE_AUDIT_ROOT = (Get-Location).Path
$env:SOFTCREATIVE_AUDIT_LOG = Join-Path $env:TEMP 'dormagent-audit-full-tests-v04.jsonl'
& '原型/.venv/Scripts/python.exe' -B -X utf8 -m unittest discover -s '原型/tests' -p 'test_*.py' -q
```

结果：`215/215` 通过，退出码 0；审计计数 `network_attempt_denied=0`、`protected_access_denied=0`、`legacy_mutation_denied=0`、`old_log_access_denied=0`。

Stage C 默认模式、显式关键词基线和故障停止定向测试：

```powershell
$env:PYTHONPATH = (Resolve-Path '原型/tests').Path
& '原型/.venv/Scripts/python.exe' -B -X utf8 -m unittest -v `
  test_stage_c_revision.StageCRoutingPreflightTests.test_plain_dry_run_does_not_read_questions_or_load_qwen `
  test_stage_c_revision.StageCRoutingPreflightTests.test_keyword_retrieval_is_an_explicit_preflight_baseline `
  test_stage_c_revision.StageCRoutingPreflightTests.test_local_embedding_preflight_failure_is_nonzero_without_keyword_fallback `
  test_stage_c_revision.StageCRoutingPreflightTests.test_missing_local_qwen_stops_default_preflight_before_profile_read
```

结果：`4/4` 通过，退出码 0。覆盖默认 dry-run 不读题且不加载模型、关键词基线显式选择、编码失败非零停止、本地 Qwen 缺失时在画像读取前停止。

实验回归：

```powershell
$env:LOCALAPPDATA = Join-Path $env:TEMP 'dormagent-experiment-tests-v04'
$env:PYTHONPATH = (Resolve-Path '原型/实验/开源分身').Path
& '原型/.venv/Scripts/python.exe' -B -X utf8 -m unittest discover -s '原型/实验/开源分身/cases' -p 'test_*.py' -q
```

结果：`16/16` 通过，退出码 0；网络和受保护资料审计计数均为 0。

实验 synthetic dry-run：

```powershell
$env:LOCALAPPDATA = Join-Path $env:TEMP 'dormagent-pilot-dryrun-v04'
& '..\..\.venv\Scripts\python.exe' -B -X utf8 run_pilot.py --dry-run --dataset cases/pilot_scenarios_v1.json --mode automatic
```

结果：10 次假传输，10 个合成请求，模型 API 请求 0；路由生成 10、本机阻断 0；适用条目 8，条件不符排除 2；载荷构造 10、请求尝试 10、候选接收 10、校验通过 10、回退 0；红线结构案例 18/18，其中 6 条承诺开放语义仅标为人工复核；退出码 0。

Stage C 无参数安全 dry-run：

```powershell
& '原型/.venv/Scripts/python.exe' -B -X utf8 '原型/run_stage_c.py'
```

结果：`retrieval_mode=vector`、`provider=Qwen3-Embedding-0.6B 本地向量检索`、`requests=0 profile_reads=0 answer_files=0 model_loaded=no`，退出码 0。

新开发集诊断：

```powershell
$model = Join-Path $env:LOCALAPPDATA 'DormAgent/models/Qwen3-Embedding-0.6B'
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:LOCALAPPDATA = Join-Path $env:TEMP 'dormagent-paired-diagnostic-audited-v04'
$env:DORM_AGENT_EMBEDDING_MODEL = $model
& '原型/.venv/Scripts/python.exe' -B -X utf8 '原型/实验/开源分身/stage_c_paired_path_diagnostic.py'
```

结果：实际加载本地 Qwen；关键词 `19/20` 完全一致，Qwen `20/20` 完全一致；每条路径 20 次假请求，API 请求 0，退出码 0。

新诊断脚本、数据和结果的 SHA-256：

- 数据：`B212692EDEB59AD08815CCBFE8A54CFF13C3FC8E2070F42F279B0153C723DBAA`
- 脚本：`DD4AE2855869642188C35D0B9D8CE06DFF4780ABAAAB4AA89F32E28835BB44FD`
- 结果：`EE192F69A5F0046F95C94CE175BE574F8B5EBCC3C57B4838906C7123E3114D70`

## 接口、运行时与边界

- Stage C 默认 Qwen 的现有入口保持为 `--preflight`、`--live` 默认向量，`--keyword-retrieval` 为显式关键词基线；无参数普通 dry-run 不加载模型。
- 本轮的 Stage C 安全 dry-run 显示默认计划为 `vector`，但未运行真实预检、`--live` 或真实画像路径。
- 现有测试覆盖 Qwen 缺失或编码失败时 Stage C 返回非零并停止，而不是静默回退关键词；桌面应用“不可用时提示后使用关键词”的既有行为按负责人澄清保留。
- 本轮没有修改红线语义分类；承诺、决定、协商和假设的开放语义仍只作为人工复核范围，未被固定短语规则自动化。
- 本轮模型 API 请求数：0。外部 API、`--live`、真实预检、真实画像正文、队友访谈、截图、留出答案、评分正文和密钥均未使用。`FINAL-Q01` 未读取、未重跑。
- 审计守卫检查的是本进程中的网络调用和受保护路径访问；计数为 0 不等于做过系统级抓包。

## 未验证与结论边界

- 合成开发集上关键词命中 `19/20`、Qwen 命中 `20/20`，只能说明这批同批开发题上的路径接线和依据选择，不是能力结论。
- 条件变化、未知条件和其他场景的样例均按当前结构化过滤被排除；这不等于已经实现“未知条件”的自然语言判断。Stage C 仍没有把未确认条件作为独立结构化输入传给检索。
- 没有进行真人评分；自然交流、有限可解释推断、确认/推断/未知区分、追问质量和本人相似度均未验证。
- 没有运行真实画像、正式预检或 `--live`，所以未验证真实本机画像上的模型加载、预检结果和端到端生成。
- 代码和参数冻结后的最终独立新合成题尚未创建或运行；本轮结果不能作为最终验收通过证据。

固定目标仍是方向性目标，不是本报告已实现的事实。当前通过项仅属于离线检索和接线前置。
