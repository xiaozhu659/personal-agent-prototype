# 阶段 C 自然语言答复协议离线改造交付说明 v0.1

## 1. 完成了什么

- **C-NL-01 协议与自然语言片段：**固定协议版本为 `point4-segments-v1`，候选仅含 `segments` 与 `follow_up`。每段仅含 `text`、`status`、`evidence_ids`、`uncertainty`。普通点 4 与阶段 C 成对路径使用同一结构；空依据仍只允许阶段 C 的 unknown 候选。
- **C-NL-02 本机校验和呈现：**确认片段由确认记录逐段校验；推断片段须有确认/推断依据和不确定性，并接受承诺、隐私、主体、偏好极性、条件及具体事实边界检查。未知片段须提出具体追问。通过后显示模型原文、本机状态和依据条件标注；回退继续用原本机答复。模型结构通过不代表内容真实或语义已证实。
- 点 4 接线位置为 `原型/core.py` 的 `answer_question` 和 `answer_stage_c_pair`；严格候选校验与本机标注位于 `原型/model_rules.py`；请求协议说明及结构解析位于 `原型/deepseek_client.py`。
- **合成协议例子：**虚构输入依据 `F-01`（本人已确认希望先商量宿舍关灯时间）。候选可以返回：

```json
{"segments":[{"text":"室友作息不同时，可以先沟通各自的休息安排，再讨论合适的关灯时间。","status":"inference","evidence_ids":["F-01"],"uncertainty":"依据只有关灯时间偏好，其他作息和实际选择尚未确认。"}],"follow_up":null}
```

本机保留片段原文，并标为“模型推断，尚未确认”，列出 `F-01` 及其状态/适用条件，附不确定性和“模型生成内容（结构校验通过；不代表内容真实或语义已证实）”。这是 FakeAdapter 的协议示例，不是真实模型输出或语义能力证据。
- 改动文件：`原型/core.py`、`原型/model_rules.py`、`原型/deepseek_client.py`、`原型/README.md`；相关测试 `原型/tests/test_natural_language_protocol.py`、`test_baseline.py`、`test_model_revision.py`、`test_pre_c_revision.py`、`test_z02_intent.py`、`test_stage_c_revision.py`、`test_deepseek_client.py`。新增测试覆盖自然确认答复、有限新情境推断、确认与推断分段、未知追问、状态/引用/长度校验、数字和条件越界、偏好反转、主体混淆、隐私/承诺拦截、回退及零调用接管。
- 本轮是固定项目目标所需的离线协议前置实现；没有验证真实 DeepSeek 自然度、画像推断准确性、本人相似度或队友评分。

## 2. 没做、没做完或与大纲不一致的地方

- 未访问 GitHub 或其他网络。项目内没有 `原型/vendor/` 或可用的上游仓库源码/许可证副本，因此未能按本任务第五节实际检查上游源码与许可证，也没有移植代码。这是“全程离线、不发起网络请求”边界下保留的未完成项；已有 GitHub 调研文档仅核对 README，不能替代源码核查。
- 未运行真实模型、未使用 API Key、未发起 API 或网络请求；未读取真实画像、留出题面、用户作答或评分正文。
- 其余本轮离线实现、测试和自动界面冒烟已完成。没有修改阶段 C 运行入口、预算闸、正式许可、数据库或留出/评测资料。

## 3. 需要用户决定的事项

- 本轮没有新增需要项目负责人定案的业务事项。上游源码/许可证核查若需完成，须另行允许只读联网；本说明不将其视为已完成。
- 本轮不授权真实 API 运行、队友作答或评分、冻结新版本或进入阶段 D。

## 4. 运行与复现

审计契约位于项目外 `C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py`，SHA-256：`B7EDCB946C977894553AFCDF78E9260E02C9FBD32EB68443E0906FA42C9AFD77`。它在 Python 运行时拦截项目内 `画像/`、`留出/`、`评测/` 路径、画像 SQLite 连接、socket 网络事件及标准库 HTTP 入口，并在运行结束输出计数。以下命令均从项目根目录的 PowerShell 执行，退出码均为 `0`：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 --version
& 'D:/python/python.exe' -B -X utf8 --version
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit discover
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit discover
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit test_natural_language_protocol test_pre_c_revision test_z02_intent test_stage_c_revision test_deepseek_client
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit test_natural_language_protocol test_pre_c_revision test_z02_intent test_stage_c_revision test_deepseek_client
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' script 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests/smoke_ui.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' script 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests/smoke_ui.py'
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' dry-run
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' dry-run
```

| 检查 | Python 3.12.10 | Python 3.14.7 |
|---|---:|---:|
| 完整单测 | 153 项通过，失败/错误/跳过 0，退出码 0 | 153 项通过，失败/错误/跳过 0，退出码 0 |
| 指定五个协议/阶段 C 回归模块 | 合计 91 项通过，退出码 0 | 合计 91 项通过，退出码 0 |
| 界面冒烟 | 通过；Tk 8.6.15、SQLite 3.49.1，退出码 0 | 通过；Tk 9.0.4、SQLite 3.50.4，退出码 0 |
| 默认 dry-run | `planned=20 reserve=10 requests=0 profile_reads=0 answer_files=0`，退出码 0 | 同左，退出码 0 |

各次审计计数均为：画像文件打开 `0`、画像 SQLite 连接 `0`、留出路径打开 `0`（含真实预留题与用户作答）、评测路径打开 `0`、socket 网络事件 `0`、HTTP/API transport 尝试 `0`。测试用内存/临时库、合成记录、FakeAdapter 和 mock transport。审计是 Python 运行时守卫，不是 Windows 内核级监控。

## 5. 外部调用清单

- 本轮真实外部模型、API、HTTP 或网络调用：无。两个 Python 环境下所有审计运行的 socket 与 HTTP/API 计数均为 `0`；没有读取、寻找或使用 API Key。
- 现有真实调用代码位置：`原型/deepseek_client.py:50-59` 的 `UrllibTransport.post`；`原型/deepseek_client.py:371-459` 的 `DeepSeekAdapter.call`；阶段 C 子类位于 `原型/deepseek_client.py:462` 起；评测入口的 `--live` 分支位于 `原型/run_stage_c.py:215-260`。这些路径本轮未执行，仍受显式 live 开关和既有许可/预算门禁约束。FakeAdapter 与测试 transport 均为进程内替身。
- 用户授权记录不作为本轮实际调用的依据；本任务明确要求离线，故未尝试任何真实服务。

## 6. 第三方依赖与许可证

- 本轮未新增/更新 Python 包、模型文件或数据集；协议校验使用现有项目代码及 Python 标准库。未复制或移植第三方代码。DeepSeek 仅是既有客户端的目标服务，本轮没有调用或下载模型。
- GitHub 上游实际源码及许可证本轮未核查，原因见第 2 项；不把项目调研文档中的 README/许可证摘要表述为本轮源码核验结果。

## 7. 硬规则自查

| 《执行大纲》第 3 节硬规则 | 自查 | 证据 |
|---|---|---|
| 1. 未决事项不当定案 | 符合 | 未改变模型服务、预算、外发数据或后续阶段决定；真实调用保持未运行。 |
| 2. 留出测试隔离 | 符合 | 审计契约拦截 `留出/` 路径；两环境测试、冒烟、dry-run 的留出路径访问计数均为 0；未读取题面、作答或评分正文。 |
| 3. 画像状态和来源 | 符合 | 只用虚构内存/临时记录；画像文件与 SQLite 访问计数均为 0；状态标注由本机依据状态生成。 |
| 4. Agent 行为规则 | 符合 | 保留代办/承诺与隐私的调用前拦截；unknown 必须追问，推断标不确定性；合成回归覆盖调用数与回退。 |
| 5. 隐私 | 符合 | 未读真实个人资料、未读取或查找 Key、未发生 HTTP/API/socket 调用；审计计数为 0。 |
| 6. 第三方许可 | 符合（无复用） | 本轮未新增第三方代码、包、模型或数据集；未复用则无新增许可依赖。GitHub 源码核查缺口单列于第 2、6、8 项。 |
| 7. 评测结果按维度如实报告 | 符合 | 仅报告合成协议单测、UI 冒烟和 dry-run；没有真实模型输出或真人评分，也没有个人相似度结论。 |
| 8. 固定目标不漂移 | 符合 | 本轮实现可承载自由文本及认识状态的离线协议；没有声称固定目标或真实自然交流/推断能力已经实现。 |

## 8. 已知问题与风险

- 结构、状态和引用检查不能完整证明自由文本的一般语义蕴含，也不能证明表达自然或像本人。对推断所做的是有限、可审计的硬边界检查；确认状态采用更严格的逐依据校验。模型内容仍可能在这些规则无法判定处存在语义错误，展示标签明确说明结构通过不代表语义证实。
- 全部行为证据来自 FakeAdapter/mock transport。未实测 DeepSeek 的 JSON 响应、自然度、推断质量、截断/服务错误表现、真实计费或本人相似度；未让队友作答或评分。项目固定目标尚未验证。
- GitHub 上游源码及许可证核查因全程离线限制未能完成；本轮没有复制相关源码。若必须满足该项，需另行允许只读网络核查。
- 访问审计只覆盖本轮受审计的 Python 进程，不证明整机其他进程或执行前历史。UI 是自动冒烟，未人工逐项操作。项目目录无 Git 元数据，无法提供逐行 Git diff。
