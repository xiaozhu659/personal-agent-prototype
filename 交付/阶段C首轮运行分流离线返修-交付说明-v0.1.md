# 阶段 C 首轮运行分流离线返修 - 交付说明 v0.1

## 1. 完成了什么

- **C-LIVE-04 阶段 C 成对分流**：在 `原型/core.py` 增加阶段 C 专用意图判定。先检查隐私、学校政策、真实同意状态和代办/承诺边界，再判断是否含有清晰的只读问题。普通背景可与清晰问题并存；事实查询、二选一偏好、假设情境和表达建议可进入原有阶段 C 协议。真正含混或边界不清的输入仍由本机处理。日常 `_request_intent` 与 `answer_question` 没有改变。
- **预检与实际调用共用计划**：`stage_c_pair_preflight` 和 `answer_stage_c_pair` 共用同一个成对计划构造器，使用相同的意图、画像适用性及载荷检查。固定首要原因分为“意图含混、行为边界、依据适用性、载荷校验、可调用”。成对任一条件触发本机规则时，两条件均在任何适配器调用前拦截。
- **离线预检与零可调用停止**：在 `原型/run_stage_c.py` 增加 `--preflight`，只显示固定状态和聚合计数，不创建适配器、不提示确认或密钥、不写运行日志或预算台账。`--live` 也先执行同一预检；零题可调用时，在确认及密钥提示前停止。
- **合成端到端回归**：在 `原型/tests/test_stage_c_revision.py` 加入 10 项分流、预检和入口测试，覆盖背景前后对照、事实/偏好/情境建议、混合代办与隐私/同意边界、含混意图、画像适用性、载荷错误、整轮假运行对账、全拦截时的入口停止，以及日常路径不变。
- 变更文件：`原型/core.py`、`原型/run_stage_c.py`、`原型/tests/test_stage_c_revision.py`、`交付/阶段C首轮运行分流离线返修-交付说明-v0.1.md`。

## 2. 没做、没做完或与大纲不一致的地方

- 未用真实首轮题面和冻结 v1 计算 20 题的实际可调用数。开发、复验和演示全部使用合成题面与虚构画像；真实数据预检留给负责人在本机主动运行。
- 未运行 `--live`，未连接真实模型或 API，未读取或请求任何 API Key，未读取正式运行日志或预算台账。
- 未验证模型生成质量、服务端鉴权/计费、真实题面逐题分流或本人盲评；本轮只验证离线分流与调用前路径。
- 没有修改允许范围以外的项目文件。没有新增软件、依赖、模型或数据集。
- 开发期首次定向运行曾因共享计划漏带流程标记出现 8 个子场景错误；修复计划字段后，随后一次运行仅有 3 个新测试断言的本机未知文案预期不匹配，调整新断言后通过。最终矩阵无失败。没有修改旧测试。

## 3. 需要用户决定的事项

- 本轮没有新增待决定事项。若负责人后续需要查看真实首轮路由计数，可在项目根目录本机运行下列只读预检命令；该命令会按现有方式读取首轮题面与冻结 v1，不需要密钥，也不会联网或写日志/台账：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\run_stage_c.py' --preflight
```

- 本轮没有运行这条真实数据命令。真实评测及任何外部调用仍须另行按现有授权流程处理。

## 4. 运行与复现

项目根目录为 `C:/Users/yangq/Documents/Codex/软创项目`。两套解释器均使用 `-B -X utf8`。固定审计器在每次测试、脚本或 dry-run 调用中包裹受测程序。

固定审计器：`C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py`，SHA-256：`B7EDCB946C977894553AFCDF78E9260E02C9FBD32EB68443E0906FA42C9AFD77`。

固定独立探针：`C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_live_v02_independent_audit.py`，SHA-256：`91E9DC9C9B459CB3A64B4184C66F9FA872CE22CEE9930EA25C6C92941B9A6289`。

合成分流诊断脚本：`C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_pair_routing_diagnosis.py`，SHA-256：`D79D2302039F054ED8256EF5F78015379905B01E4D9187A7E2603EC8A911B9DB`。三个项目外脚本均保持原样。

| 检查 | Python 3.12.10 实际命令与结果 | Python 3.14.7 实际命令与结果 |
| --- | --- | --- |
| 完整单测 | `& '.\原型\.venv\Scripts\python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit discover`：184/184，退出 0 | `& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit discover`：184/184，退出 0 |
| 阶段 C 与客户端模块 | `& '.\原型\.venv\Scripts\python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit test_stage_c_revision test_deepseek_client`：55/55，退出 0 | `& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit test_stage_c_revision test_deepseek_client`：55/55，退出 0 |
| 新增分流/预检用例 | `& '.\原型\.venv\Scripts\python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit test_stage_c_revision.StageCRoutingPreflightTests`：10/10，退出 0 | `& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit test_stage_c_revision.StageCRoutingPreflightTests`：10/10，退出 0 |
| 意图与 Z-02 回归 | `& '.\原型\.venv\Scripts\python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit test_pre_c_revision test_z02_intent`：44/44，退出 0 | `& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit test_pre_c_revision test_z02_intent`：44/44，退出 0 |
| 界面冒烟 | `& '.\原型\.venv\Scripts\python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' script '原型/tests/smoke_ui.py'`：通过，退出 0 | `& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' script '原型/tests/smoke_ui.py'`：通过，退出 0 |
| 默认 dry-run | `& '.\原型\.venv\Scripts\python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' dry-run`：退出 0，`requests=0 profile_reads=0 answer_files=0` | `& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' dry-run`：退出 0，`requests=0 profile_reads=0 answer_files=0` |
| 固定独立探针 | `& '.\原型\.venv\Scripts\python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_live_v02_independent_audit.py'`：14/14，退出 0 | `& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_live_v02_independent_audit.py'`：14/14，退出 0 |
| 修复后合成分流诊断 | `& '.\原型\.venv\Scripts\python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_pair_routing_diagnosis.py'`：退出 0 | `& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_pair_routing_diagnosis.py'`：退出 0 |

修复前，同一诊断中的独立明确问题为 2 次假调用；前置普通背景或另起背景句后为 0 次，两个条件均由本机接管。修复后，三种问法均为 2 次假调用并通过结构校验；代办仍为 0 次，隐私问题仍为 0 次。诊断里的 `intent` 字段来自未改动的通用 `_request_intent`，带背景的句子仍可能显示“含混”；阶段 C 新分类器不再把该通用结果单独当作阻断条件。

合成带依据路径使用了“普通背景 + 明确问题”，`CountingAdapter` 返回的已确认自然语言片段通过现有响应校验并出现在盲评显示层。无依据路径各发生两次假调用后仍显示本机未知说明和追问，不显示通用代办澄清。这里仅验证协议与展示接线，不代表模型能力。

合成 `--preflight` 入口输出示例（测试替换为两条合成题和空虚构画像，未读取真实题面/画像）：

```text
preflight_status=ready total_questions=2 callable_questions=1 local_takeover_questions=1 reason_intent_ambiguous=0 reason_behavior_boundary=1 reason_evidence_applicability=0 reason_payload_validation=0
```

另一个合成三题批次的计数为：可调用 1、本机接管 2，其中意图含混 1、行为边界 1、依据适用性 0、载荷校验 0。实际 `run_live` 假运行产生 2 次假传输，等于可调用题数乘以两条件；拦截题未发送。全拦截的 `--live` 入口测试退出 1，输出 `no_callable_questions`，并断言确认输入、密钥输入、适配器构造、日志及预算台账写入均未触发。

每次固定审计器输出的六项计数均为 0：画像文件打开、留出文件打开、评测文件打开、画像 SQLite 连接、网络事件、HTTP/API transport 尝试。审计范围仅覆盖受测 Python 运行时。

## 5. 外部调用清单

本轮无真实外部调用。没有运行 `--live`，没有发起网络、HTTP 或 API 请求，没有读取或传递真实 API Key。合成调用仅使用 `CountingAdapter`、`FakeAdapter`、`StageCEvaluationAdapter` 的临时 mock transport 和临时预算台账。固定审计器每次均报告 `network_events=0`、`http_api_transport_attempts=0`；dry-run 报告 `requests=0`。

## 6. 第三方依赖与许可证

本轮没有新增、更新、复制或移植第三方代码、依赖、模型或数据集；许可证变化为无。没有进行 GitHub 联网核查，也没有安装软件或依赖。

## 7. 硬规则自查

执行大纲第 3 节列有八条硬规则，逐条自查如下：

| 条目 | 结论 | 证据 |
| --- | --- | --- |
| 1. 未决事项不当定案 | 符合 | 只新增离线分流与预检，没有替负责人决定真实评测或外部调用；见本说明第 2、3、5 节。 |
| 2. 留出测试隔离 | 符合 | 复验仅用合成题面和虚构资料；固定审计器的留出文件打开计数为 0。 |
| 3. 画像记录状态与来源 | 符合 | 未改画像结构或记录；画像文件及 SQLite 访问审计均为 0。 |
| 4. 不代替本人决定或承诺 | 符合 | 代办、承诺、直接同意状态等边界先于调用检查；合成双条件拦截用例假调用为 0。 |
| 5. 隐私与授权 | 符合 | 未读取个人资料或调用外部服务；网络、HTTP/API、画像访问计数均为 0。 |
| 6. 第三方许可核验 | 不适用 | 没有复用第三方代码或数据，也没有新增依赖。 |
| 7. 按维度报告评测 | 不适用 | 没有真实模型输出或队友评分，本轮没有能力评测结论。 |
| 8. 固定目标不漂移 | 符合 | 本轮仅证明分流和调用前置路径；不宣称自然交流、画像推断或本人相似度已实现。 |

## 8. 已知问题与风险

- 首轮真实 20 题的实际路由计数尚未由本机预检得出；本轮没有读题面或冻结画像。后续可由负责人本机运行 `--preflight` 查看聚合计数，然后另行决定是否进入既定真实评测流程。
- 阶段 C 专用分类仍是受限的本机规则，不是通用意图理解。无法明确识别的表达继续本机接管；没有通过增加调用数来放宽安全门禁。
- 普通 `answer_question` 路径及其 `_request_intent` 保持原样。因此，通用诊断字段可能仍把“背景 + 明确问题”标为含混，而阶段 C 预检与成对执行会按专用分类处理。这是有意隔离的阶段 C 行为。
- 本轮没有验证真实 DeepSeek 的可用性、鉴权、费用、服务条款、模型输出质量或题目适用性；也没有收集作答或评分。预检通过不代表可执行真实调用，更不代表固定项目目标已实现。
- 访问审计只覆盖固定审计器内的 Python 运行时，不是 Windows 内核级或整机审计。
- 开发期已修复的两次定向测试问题详见第 2 节；最终双环境矩阵全部通过，无未解决测试失败。
