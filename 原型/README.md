# 宿舍 Agent 本机原型

这是学校分配宿舍场景下的单人 Agent 基线。桌面问答展示本机模板，Stage C 才运行模型候选生成与校验，v19 保持独立实验。各入口及其证据边界见[运行入口与能力边界](../设计/运行入口与能力边界.md)。当前验收使用虚构资料。

另提供本机 Gradio 聊天附加入口，供个人体验回答、依据和追问反馈流程。它调用现有问答核心和同一画像库，仍使用本机答复，外部模型调用固定关闭，不实现自然多轮生成或多 Agent 模拟。该入口面向画像本人在本机使用，不提供账号认证或远程评委隔离。

### Gradio 聊天附加入口

首次使用需在项目虚拟环境安装单独的界面依赖：

```powershell
& '.\原型\.venv\Scripts\python.exe' -m pip install -r '原型/requirements-gradio.txt'
```

本地检索模型已就绪时，使用默认画像库启动：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '原型/gradio_chat.py'
```

试用临时空画像时使用 `--db ':memory:'`。服务固定绑定 `127.0.0.1`，关闭分享链接和 Gradio 使用分析。无本地检索模型时，入口会显示原因并停止问答，不会退回关键词检索。

回复追问后，系统会自动用回复原话和原问题生成一条待审核画像候选。候选只保存在待审列表，须本人核对并批准才写入同一画像；批准、驳回和撤销均不要求填写理由。切换问题会结束当前事件，避免把旧回复附加到新问题。

[v23 隔离开发](实验/开源分身/v23/README.md)已比较指定依据与本地 Qwen 实际检索，取得 16 个合成自然回答，另附[人工评分页](实验/开源分身/v23/artifacts/human-review-v1.html)。28 次请求全部结算，费用 `¥0.082389`，独立人工及本人评分尚未进行。该实验没有切换生产路径。

## 在 Windows PowerShell 中运行

从项目根目录执行以下命令。项目使用含 Tcl/Tk 和 SQLite 的 Python 3.12，独立环境位于 `原型/.venv`。Windows 可使用 [Python.org 的 3.12.10 安装包](https://www.python.org/downloads/release/python-31210/)，按当前用户安装，勾选 Tcl/Tk，保持现有 PATH 设置。

```powershell
py -0p
py -3.12 -m venv --without-pip '原型/.venv'
& '.\原型\.venv\Scripts\python.exe' -B '原型/app.py' --db ':memory:'
```

`--db ':memory:'` 每次打开一个临时空库，关窗后丢弃内容，适合验收。省略 `--db` 时，本机数据库位于 `%LOCALAPPDATA%\DormAgent\profile.sqlite3`。

阶段 B v1.1 已在 Python 3.12.10 独立环境及本机原有的 Python 3.14.7 验证。本机 `python` 仍指向原有的 3.14.7，也可用来运行临时库。

```powershell
python -B '原型/app.py' --db ':memory:'
```

## 用虚构数据试跑

1. 在「画像」点「新增」。填写一条虚构偏好，例如「希望先商量宿舍关灯时间」，类别选「偏好」，状态选「模型推断」。在「来源与证据」填来源类型「虚构访谈」、本机来源编号「F-01」、证据范围「讨论关灯安排」，再保存。置信度按证据单独填写。
2. 选中已保存条目，填写确认理由，点「逐条确认」并核对内容与范围。「修改历史」可查看各次操作及修改前后的内容。
3. 在「检索与答复」输入「宿舍关灯时间怎么商量？」。并列查看模拟答复和本机依据。若条目设有触发条件，在问题里写出该条件或在「本次触发条件」填入与条目一致的文字。室友预览只显示通用的协商提示。
4. 在「变更提议」点「手工新建」，选择目标条目或留空以新增画像。填候选内容、来源与范围后保存。可编辑、驳回或逐条批准已保存的提议。批准才写入画像，并记下本人确认及修改历史。
5. 在「许可状态」可查看总开关与外部点 1、4、5。界面中的许可为只读，当前全部关闭。外部点 4、5 的假适配器仅由自测注入。

## 追问回复与画像更新

已接通本机反馈，复用当前 SQLite 画像库与逐条批准机制，无需安装新聊天框架。回答与追问保留在当前事件中，依据列表选中后可查看正文。生成端提供的推测文字保持未确认状态，桌面不会额外编造推测。

1. 在“检索与答复”问一个宿舍事件问题，再在“本人补充”回复追问。
2. 回复后系统会用本机临时画像续答，并自动创建一条待审核候选。候选保留回复原话和来源，不会自动拆分、改写或推断稳定偏好。
3. 在“变更提议”核对原话、自动附加的宿舍情境范围与来源。批准后才进入画像；驳回则不改变画像。审核理由可以留空，系统会记录默认操作说明。
4. 批准后重新提问，新回答读取同一库的最新条目。“回看反馈来源”可查看原事件、原回答、原追问、依据编号和本人回复原话。
5. 对已批准的反馈可直接撤销，无需填写理由。若该条目之后已有变更，系统会阻止撤销以免覆盖新资料。撤销保留审计记录，删除画像条目会清理其正文历史及关联反馈来源。

候选按原话自动生成，适用范围固定为大学宿舍中与原问题直接相关的情境，并保留原问题供本人判断。系统不做模型概括、自动语义冲突识别或长期偏好判断，因此用户批准前需核对该回复是否适合保留。复杂条件能否被正确检索仍由原支持层判断。桌面与 Gradio 续答仍是本机模板，不能将本次接线测试当作自然多轮交流、画像补充效果或本人相似度已通过。单库对应一个人，界面“本人”操作没有多用户身份认证。

只填写愿意用于画像补充的普通交流资料。v24 评分页、私人自答与正式留出材料保持原流程，本功能没有它们的读取或导入入口。默认数据库仍在仓库外，使用临时库可通过下列命令体验流程，临时库关闭后不保留任何内容。

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '原型/app.py' --db ':memory:'
```

实现与验证边界见[交付报告](../交付/阶段C-追问反馈与画像更新链路-v1.md)。

## 画像主题索引与补充条目核对

工作区提供两个本机辅助工具，用于整理资料与逐条核对。它们只准备画像资料，Agent 的依据判断仍由对应问答链路完成。

- `topic_profile.py` 按来源问卷章节建立主题索引，只读打开 SQLite 画像库。可用主题列表默认统计「用户确认」条目，完整导出保留确认、推断和未知状态。
- `confirm_package_launcher.py` 只显示补充手册提取出的条目，并复用带修改历史的逐条确认界面。用户确认或修改后会写入补充库与历史记录。它不会读取网络，也不会加载本地模型。

只查看当前可提问主题：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 `
  '原型\topic_profile.py' --db '画像\画像库-v2-补充待确认.sqlite3' --list-available
```

完整主题索引包含画像内容，导出目录必须位于 Git 工作树之外。工具会在读取画像前拒绝仓库内路径，包括忽略目录、worktree 和经路径解析识别的链接目标。若同名前缀的 JSON 或 Markdown 任一文件已存在，导出会停止并保留原文件，请换用新的目录或前缀。导出保留当前库中所有条目状态，`--statuses` 只影响可用主题列表。

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 `
  '原型\topic_profile.py' --db '画像\画像库-v2-补充待确认.sqlite3' `
  --export-dir "$env:LOCALAPPDATA\DormAgent\topic-profile" --prefix supplement-themes
```

打开补充条目核对界面：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 `
  '原型\confirm_package_launcher.py'
```

补充库中的「模型推断」和「尚未知晓」条目不能直接当作画像 v1 的本人确认事实。确认或修改后，如要用于真人评测，应重新确定画像版本并重新核对评测冻结。

新增工具的离线回归与界面冒烟检查：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 `
  -m unittest '原型/tests/test_topic_profile.py' -v
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 `
  '原型/confirm_package_launcher.py' --smoke-test
```

## 本地 Qwen3 画像检索

桌面应用的「检索与答复」会加载本机 `Qwen3-Embedding-0.6B` 和
`Qwen3-Reranker-0.6B`，组成“嵌入召回 + 支持性重排”链。两个模型的权重卡均标注
Apache-2.0；推理不调用 API，也不产生按次接口费用。默认目录分别是：

- `%LOCALAPPDATA%\DormAgent\models\Qwen3-Embedding-0.6B`，约 1.2 GB
- `%LOCALAPPDATA%\DormAgent\models\Qwen3-Reranker-0.6B`，约 1.2 GB

首次启用时运行：

```powershell
.\原型\.venv\Scripts\python.exe -m pip install -r .\原型\requirements-embedding.txt
.\原型\.venv\Scripts\python.exe .\原型\download_qwen3_embedding.py
.\原型\.venv\Scripts\python.exe .\原型\download_qwen3_reranker.py
```

两个下载脚本都从 ModelScope 获取固定版本的 6 个必需文件，支持断点续传，并用内置
SHA-256 校验后才标记完成。运行时设置 `local_files_only=True`，不会自动下载模型。
可用 `DORM_AGENT_EMBEDDING_MODEL` 和 `DORM_AGENT_RERANKER_MODEL` 分别指向其他本地
模型目录。

模型权重、官方推理用法、GenAgents/Inspect AI 实验适配及仅作设计参考的 GitHub 项目，
已按“实际运行、代码改写、设计参考、未接入”分类记录在
[GitHub开源内容使用清单](../GitHub开源内容使用清单.md)。

模型缺失、依赖缺失或本地推理失败时，桌面应用会明确报错并停止本次检索，不会静默改用
关键词检索。设置 `DORM_AGENT_DISABLE_LOCAL_RETRIEVAL=1` 也会显式关闭本地检索，
但不会切换到关键词基线。

阶段 C 的 `--preflight` 和 `--live` 默认加载同一条完整检索链；任一模型或推理不可用时
以非零状态退出。命令会显示实际的 `retrieval_mode` 和提供器，`--live` 的确认摘要也
会重复显示实际模式。

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\run_stage_c.py' --preflight
```

关键词路径现在是显式基线，只能单独选择：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\run_stage_c.py' --preflight --keyword-retrieval
```

旧参数 `--local-embeddings` 仍可解析，但已冗余；Qwen 本就是默认模式。无参数的普通
dry-run 只打印计划，不读取题面或画像，也不加载模型。

检索顺序固定为：

1. 先执行场景、类别、状态和触发条件门禁；
2. 嵌入模型只在通过门禁的记录中召回余弦排序前 8 条；
3. 重排模型对每条候选和完整题面做一次支持性判断；
4. 支持分达到统一边界 `0.8` 的记录作为回答依据，再按支持分排序。

余弦相似度只负责 Top 8 召回，不是最终接纳阈值。生产路径不再按问句结构拆题、降低
分面阈值或绕过重排；重排只决定“能否作为回答依据”，不会放宽场景或触发条件，也不
替代有依据的有限推断、认识状态区分或本人相似度验证。

v3 开发集共 30 题。结构分支删除前为 `29/30`，嵌入 Top 8 漏项为 `0`、支持性重排漏项
为 `1`；删除后仍为 `29/30`，嵌入 Top 8 漏项为 `0`、支持性重排漏项为 `2`、误接纳为
`0`。开发分数没有提高，变化是生产检索不再按题面表面结构切换接受策略。

开发完成后冻结生产文件，再用 30 道从未参与调试的新题只运行一次。结果为 `28/30`：
嵌入 Top 8 漏项为 `0`，支持性重排漏接纳 `1`、误接纳 `1`。因此检索泛化验收仍未通过。
冻结、开发诊断和一次性结果见 `实验/开源分身/diagnostics/retrieval_freeze_dev_v3.json`、
`reranker_retrieval_dev_v3_before.json`、`reranker_retrieval_dev_v3_after.json` 与
`reranker_retrieval_validation_fresh_v3_once.json`。该一次性新题已经退役，不得重跑，
也不得据此调整提示词、阈值、别名或固定规则。

当前 v4 把非明确触发条件交给 Qwen 做通用语义判断，支持性重排使用原始记录加通用
证据探针。开发集由 `8/20`、13 项支持漏接纳、4 项误接纳，改善为 `12/20`、7 项漏接纳、
0 项误接纳；冻结后的 v4 一次性新题仍未通过，结果为 `15/22`。该批题已经退役，不得
重跑或据此调参。详见
`交付/阶段C-支持性重排通用修复与v4一次性复验-v1.md`。

`实验/开源分身/v5/` 另有一条完全隔离的原子记忆实验，比较生产单分数、混合召回加
问题级判断、混合召回加逐主张判断。开发集分别为 `19/27`、`18/27`、`27/27`，但冻结后
一次性复验为 `27/29`，仍未通过：一处是跨对象条件误接纳，一处是过敏事实未进入
混合 Top 8。v5 尚未替换当前生产链路，完整边界见
`交付/阶段C-原子记忆逐主张验证-v5-v1.md`。

`实验/开源分身/v6/` 在 v5 之后增加中文单字/双字 BM25、原题面加回答主张的多查询
召回，以及显式对象范围。开发集四方法第二次结果为 `14/30`、`17/30`、`29/30`、
`30/30`；冻结后 32 道全新题一次性复验为 `29/32`，条件门禁漏项 2、支持性判断
漏项 1，候选召回漏项和误接纳均为 0。失败分别是支持分 `0.783439` 低于 `0.8`，
以及两组条件同义表达未被门禁接纳。该一次性题集已经退役，不得重跑或据此调参。
v6 没有替换当前生产检索，且回答主张由合成题集预登记，不能证明端到端生成或本人
相似度。完整记录见 `交付/阶段C-原子范围混合召回-v6-v1.md`。

## 真实画像定性小样

冻结检索版本现在可用于真实画像的定性小样，但不据此宣称正式评测通过。小样题位于
`评测/真实画像小样/题目-v1.md`，共有五道非留出题，覆盖五类问题；每题比较无画像与
冻结画像 v1 两条件，单次运行最多发起十次外部模型请求。

默认 dry-run 不读取画像、答案或 Key，也不加载模型：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\run_real_profile_pilot.py'
```

只显示五道题：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\run_real_profile_pilot.py' --list
```

只读冻结画像 v1 并运行本地 Qwen 预检，不调用外部模型：

```powershell
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\run_real_profile_pilot.py' --preflight
```

截至 2026-12-05，真实画像小样累计实际请求并结算 37 次，运行事件与台账均为 `settled`，
没有网络或账务失败。条件结果 36 条：结构有效候选 33 条、结构无效候选 4 条；最终为
调用后回退 34 条、本机规则接管 2 条、展示模型候选 0 条。30 个条件没有检索依据，6 个
条件有 1 条依据。3 次在候选结构无效后提前停止，因此有 3 个已结算请求没有对应的条件
结果。

旧日志的 36 条条件结果都缺少 `validation_code`，只能标记为
`LEGACY_VALIDATION_CODE_MISSING`，不能把回退精确归因到某一个校验器。后续日志已修复：
具体校验码存在时保留具体码，否则写入结果诊断码，成功、调用后回退、本机接管和未运行
都会有非空 `validation_code`。白名单元数据归因见
`实验/开源分身/diagnostics/real_profile_pilot_metadata_attribution.json`。

这次运行证明真实请求、账务结算、画像检索和失败关闭链路实际发生，但没有取得最终展示
的模型候选，因此不证明 DeepSeek 自然度、画像推断质量、追问质量或本人相似度。

负责人本机可见终端中的正式小样入口：

也可以直接双击项目根目录的 `start_real_profile_pilot.cmd`；它会先切换到项目目录，不受
当前终端位置影响。若需要其他模式，可在终端中向该脚本追加参数运行。

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\run_real_profile_pilot.py' --live
```

运行前会显示实际模型、价格、预算和数据处理条款摘要。只有负责人阅读后亲自输入 `LIVE`
才继续；API Key 只隐藏输入一次，不进入命令参数、聊天、项目文件或日志。全部题目结束后，
五组无画像/有画像答复会按题号集中显示。答复正文只在当前终端出现，运行日志保存在本机
AppData，只记录题号、条件、依据编号/状态和结果元数据。本小样不读取首轮或预留题的队友
答案，也不把这些结果混入正式真人评分。

## 自测

在项目根目录运行。第一条发现并运行全部单元测试。第二条打开实际 Tkinter 窗口，用临时空库验证界面操作。测试使用虚构资料。

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '原型/tests' -v
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '原型/tests/smoke_ui.py'
```

以下命令是本次实际使用的 3.14.7 验证命令，可用相同运行时复现。

```powershell
python -B -X utf8 -m unittest discover -s '原型/tests' -v
python -B -X utf8 '原型/tests/smoke_ui.py'
```

运行结果见 [阶段 B 自测记录](../交付/阶段B-自测记录.md)。安装、修订和许可状态见 [阶段 B v1.1 交付说明](../交付/阶段B-交付说明-v1.1.md)。

## 阶段 P：把访谈候选导入固定画像库并逐条核对

先由本人填写本机文件 `画像/原始访谈/访谈作答.md`（不随仓库发布）。以下命令供完成第二步整理后使用。输入是按[候选条目格式](../设计/候选条目格式.md)生成的 JSON，不能把访谈 Markdown 直接交给导入工具。以下假设本机候选文件保存在 `画像/候选条目.json`。如果保存在别处，只替换命令中的 JSON 路径。

从项目根目录打开 PowerShell，先运行只检查模式。按文件中的条目顺序查看完整来源引用、每条的检查结果及原因，末行给出不合格条数。检查已有库时只读，库不存在时也不建库。

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '原型/import_candidates.py' '画像/候选条目.json' --db '画像/画像库.sqlite3' --check-only
```

全部合格后再运行下一条命令。首次正式导入会在指定路径建库，并逐条记录新增历史。同题有多项独立主张时分别用 `D02-1`、`D02-2` 这样的连续引用。分批导入时接着库中已有的序号填写。同题不能混用带序号和不带序号的写法，缺口只能单用原题号。若提示完整引用重复，请核对本批及库中相同引用，需要修改已有条目时到界面逐条操作。有任一不合格项，整批均不写入。

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '原型/import_candidates.py' '画像/候选条目.json' --db '画像/画像库.sqlite3'
```

成功导入后，用同一路径打开「画像」页。请保留启动命令中的 `--db`，以便核对本项目的固定画像库。

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '原型/app.py' --db '画像/画像库.sqlite3'
```

选中一条，对照来源题号核对正文、适用条件、时间范围和表达来源。有误可先修改并点「保存」。认可已保存的内容及范围时，填写「修改或确认理由」，点「逐条确认」，在对话框核对后确认。没有新依据的缺口保留「尚未知晓」。不想记录的条目可选中后点「删除」。在「修改历史」可查看该条的操作。导入命令没有确认选项。

导入测试已纳入上文的 `unittest discover` 命令，界面冒烟检查仍按上文单独运行。

## 阶段 C 开工前修订自测

外部点 4 使用唯一版本 `point4-segments-v1`。模型生成自然语言片段；本机校验字段、认识状态、编号映射、具体数字、承诺与隐私边界，再按模型片段原文展示，并添加状态、依据和适用范围标注。结构校验通过不代表内容真实或语义已证实。

```json
{"segments":[{"text":"本人希望先商量宿舍关灯时间。","status":"confirmed","evidence_ids":["F-01"],"uncertainty":""}],"follow_up":null}
```

候选对象仅有 `segments` 与 `follow_up` 两个字段；片段仅有 `text`、`status`、`evidence_ids`、`uncertainty`。片段数为 1–4，每段最多 300 字，全文最多 600 字，追问最多 200 字。`confirmed` 只能引用用户确认记录；`inference` 引用用户确认或模型推断记录并提供不确定性；`unknown` 不得断言个人事实，且必须配具体追问。普通交互在没有可用依据时本机说明资料不足并追问，不发送空依据请求。阶段 C 专用空依据模式只接受 unknown 候选，最终显示仍由本机未知答复渲染。

编号必须来自本次筛选后实际提交的 1–3 条依据；引用不得重复或跨片段重用。第一人称文字由本机添加「模拟答复，待本人确认」；模型推断逐条显示「尚未确认」，并附本机状态、条件及临时表达来源标注。候选结构错误、越权字段、未提交编号、状态升级、承诺、隐私或可识别的无依据事实都会整份回退到原本机答复，诊断使用固定原因。点 4 是只读路径，不修改画像、历史、提议或许可。

点 4 之前，本机按每个动作判断请求。明确要求代理替本人答应、拒绝、承诺、签字、登记、付款、缴费、转账或发送通知时，请本人决定，调用数为 0。「本人同意后，替本人登记」也走这条路径。事实查询、整理选项、讨论如何核实、分析引述和询问同意后如何办理走原答复流程。有适用依据且许可开启时才调用适配器。未知事实、隐私和校规继续按原有本机规则处理。

本机先识别成对的 “”、‘’、「」、『』和英文双引号，再按引号外的逗号、分号、句号、问叹号、换行和「另外」「但」「不过」「顺便」「顺手」「然后」等分句。「并」「再」「和」等接新的请求头才独立分句。「不要」「不用」「不必」「别」「无需」「请勿」等只管辖当前动作。「不要替本人登记，但请替本人缴电费」仍须请本人决定。「请解释『替本人登记』」属于只读，若另要求代理缴费，则缴费独立判断。

不完整的引号、弱连接下不清楚的否定范围、没有明确对象的「帮我搞定」及不清楚的后续动作会触发澄清，调用数为 0。若前面已有独立且明确的代办，优先请本人决定。例如「讨论床位登记并替本人发消息是否越权」的后半句仍在讨论范围内，加上明确的「并请你替本人发消息」就成了新的请求。这里支持有限的请求结构，主语省略或词义依赖上下文的说法可能需要重述。

「本人已经同意本次换床安排了吗？」询问的是本次决定。原型没有按具体提议记录同意事件的字段。这类直接状态问题由本机答复「本次是否同意尚未由本人明确确认」，并请本人针对具体方案答复。画像读取、依据条目和点 4 调用均为零。

「怎样向本人核实是否同意换床？」询问的是换床确认流程。本机用原题检索，并要求单条记录同时写明先了解换床方案、再由本人决定是否接受。仅有日期、尺寸、登记、摆放或查看方案时，本机提示依据不足并请本人说明偏好，依据条目和调用均为零。有多条合格记录时，本机按现有检索排序选一条，点 4 仍须满足原有许可和资料检查。本机在渲染及模板回退时说明记录的是流程偏好，本次是否同意仍需本人明确确认。

确认流程识别限于换床和明确的先后结构。省略方案对象或决定主体、只有零散步骤、以及超出当前句式的表述可能需要当面核对。单独询问怎样转述、一般方案讨论和讨论同意后的办理步骤沿用原有协商分流。含独立代办的请求仍优先请本人决定。

`answer_question` 会返回 `Answer.outcome`，含 `status`、`reason` 和是否发起过调用的 `called`。甲乙分别以计划题号和 `(题号, ModelOutcome)` 结果传给 `summarize_outcomes`。未安排的题标记为「未运行」，原因记为「未安排执行」。重复或计划外的题号会报错。实际发起调用的题数等于模型通过与调用后回退之和。回退率为调用后回退题数除以实际发起调用的题数。分母为零时显示「无模型调用」。

点 4 现在按通用主张关系校验，不再维护“关灯、外放音量、床位”等领域句式表。确定性检查覆盖主体、否定、具体数字与时间、适用范围、完成状态、新增决定和动作顺序；语义支持只作为其中一层，不能覆盖这些硬边界。带条件的依据要求候选或本次题面保留同一条件。换床核实流程仍按原有本机筛选，只能完整转述所选流程，显示时提醒由本人决定。

`unknown` 的“关于/对于/至于/就……而言”先作为话题前缀与后置说明合并，话题本身不升级为事实。追问按疑问代词、数量疑问、A 不 A、选择问、是非问和语气助词识别；问句中的询问范围不当作新增事实，但“既然、已知、按照当前安排、本人已经同意”等陈述性前提仍会拒绝。诊断码区分结构、隐私、输出安全、未知文本、追问和依据支持错误。阶段 C 的空依据候选只有通过这些检查才记为「模型通过」，展示仍用本机未知答复。无效候选记为「调用后回退」，不展示候选、不重试。

2026-12-05 的宿舍开发集为 13/13。随后冻结生产文件，并用从未运行过的 27 道宿舍冷题复验一次，结果为 27/27；其中未知正例 6、追问正例 8、未知负例 5、追问负例 5、诊断码 3。该结果只证明这批合成校验规则的泛化，不证明真实生成自然度、语义蕴含或本人相似度。

这些规则只验证所列关系。合理的其他自然表达也可能回退。采用时显示候选原文和本机状态标注，日志不保存答复原文。合成测试无法验证通用中文语义蕴含、真实模型自然度或本人相似度。

从项目根目录执行以下命令。复算使用虚构甲条件记录、乙条件的内存库和假适配器，以及一组零分母记录。每组都会显示四类计数、回退率及原因。

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '原型/tests'
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '原型/tests/smoke_ui.py'
& 'D:/python/python.exe' -B -X utf8 -m unittest discover -s '原型/tests'
& 'D:/python/python.exe' -B -X utf8 '原型/tests/smoke_ui.py'
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -c "import sys; sys.path.insert(0, '原型/tests'); from test_pre_c_revision import fictional_accounting; from pprint import pprint; pprint(fictional_accounting(), sort_dicts=False)"
```

## 阶段 C 首轮准备（离线）

留出题面在 `留出/题面/`：首轮 20 题、预留 10 题，五类各 6 题；每类首轮 4 题、预留 2 题。运行题号和顺序固定。题面只与 `设计/访谈题集.md` 的问题逐项核对，没有读取访谈回答。首轮由队友在项目外作答；60 分钟包括作答和两条件评分，超时项记未作答/未评分。预留题不展示、不作答、不发送。

空白评分表为 `评测/准备/阶段C-评分模板-v1.csv`。每题两行用盲码区分；每道题独立随机化两条件展示顺序和盲码映射，条件映射只留在本机运行记录中，不放进模型请求。评分不收原答案或自由文本。

默认 dry-run 只报告固定的聚合计划，不读取首轮或预留题面、画像库、用户作答或评分文件，也不读取 API Key：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '原型/run_stage_c.py'
```

离线客户端为 `原型/deepseek_client.py`，只实现外部点 4，使用标准库 `urllib.request`。假 HTTP transport 测试不联网。真实入口要求显式 `--live`；进入 Key 输入前会显示请求别名、官方版本映射与中英文峰时价格、已确认的 10 元/美元本机换算上界、2 倍预留系数、100 元累计上限，以及公开服务条款中已核实和未核实的数据处理事项。项目负责人若不接受未明确的 API 留存/删除范围，不应输入 `LIVE`。确认后才会通过 `getpass` 隐藏输入 Key。Key 只在进程内存中使用，不进入命令参数、环境文件、台账或日志。项目现有许可设置以只读方式检查；评测点 4 的临时许可对象不改正式配置。正式设置库不存在时按 `Storage` 的关闭默认值处理，不创建正式库。冻结 v1 只以临时只读副本读取，正式库不用于评测。

常规 `DeepSeekAdapter` 只接受至少一条适用依据。`StageCEvaluationAdapter` 仅供阶段 C 使用：甲条件可在 `entries: []` 下请求模型生成 unknown 片段和追问；本机只记录该候选结构校验结果，用户界面仍展示本机未知/依据不足答复，并标为“本机渲染（依据不足，非模型正文）”。乙条件加入本机实际选中的 0–3 条最少相关依据，沿用同一自然语言协议。本机先对甲乙执行相同安全前置检查；任一条件要求本人决定、澄清或本机接管时，该题两个条件都不调用 API。盲序、预算闸、许可、资料最少化和 `dry-run` 语义保持不变。

实际评测请求限于当次场景、题目、通用规则及最多三条适用依据的编号、状态、内容和条件；不发送来源定位、有效期、历史、整库、访谈、用户答案、盲码或条件映射。日志只保留题号、甲乙条件、盲码映射、模型/版本标记、时间、token usage、检索条目编号/状态/范围摘要和结果状态，不保存请求体、回答原文或 Key。点 1、2、3、5 没有客户端入口。

官方文档（2026-12-08 核对）：[模型与价格（英文）](https://api-docs.deepseek.com/quick_start/pricing)、[模型与价格（中文）](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)、[Chat Completions](https://api-docs.deepseek.com/api/create-chat-completion)、[JSON Output](https://api-docs.deepseek.com/guides/json_mode)、[Thinking Mode](https://api-docs.deepseek.com/guides/thinking_mode)。默认模型继续使用 `deepseek-flash`，文档版本 `DeepSeek-V4.1-Flash-1017`，英文页峰时未缓存输入/输出价为每百万 token `$0.30/$1.20`，中文页为 `¥2/¥8`。`deepseek-v4-pro` 只保留为显式对照，对应 `DeepSeek-V4-Pro-0813`，峰时价格为 `$1.32/$3.96`（中文页 `¥9/¥27`）。用进程环境变量 `DORM_AGENT_MODEL=deepseek-v4-pro` 可单独选择 V4 Pro；默认配置只在 `原型/model_profiles.py` 中维护，未知模型名失败关闭。

项目负责人已确认本机以 `$1 = 10 元` 作为保守换算上界，因此默认 Flash 的客户端估算价格为峰时 `¥3/¥12`；若显式选择 V4 Pro，则按 `¥13.2/¥39.6` 预留和结算。均不计缓存命中或空闲时段折扣。此换算不是官方汇率，2 倍预留及累计 `¥100` 硬上限仍适用。JSON 模式可能返回空内容或截断，客户端仍做本机结构校验：

```text
调用前预留 = 2 × 10 × (请求 UTF-8 字节数 × 0.30 + 256 × 1.20) / 1,000,000 元
usage 后估算累计 = 10 × (prompt_tokens × 0.30 + completion_tokens × 1.20) / 1,000,000 元
```

输入 UTF-8 字节数作为 token 上界，请求上限 1,000,000 字节，输出上限 256 token，累计上限 100 元。台账位于本机 `%LOCALAPPDATA%/DormAgent/stage_c_budget_ledger.json`，跨启动累加并绑定费率策略指纹；没有 usage、模型不符、传输结果不明、台账损坏或预算状态不明时锁定后续请求，不自动重试。这个本地换算用于保守预算，不替代服务商账单。

数据条款（2026-12-02 核对）：[DeepSeek Terms of Use](https://cdn.deepseek.com/policies/en-US/deepseek-terms-of-use.html)（页面更新于 2026-03-27）第 1.1 条将 API 纳入服务范围；第 4.3 条称输入和输出可在加密及严格去标识化条件下少量用于服务或底层技术的提供、维护、运营、开发或改进，并提到可通过 “Improve the model for everyone” 退出。[隐私政策](https://cdn.deepseek.com/policies/en-US/deepseek-privacy-policy.html)（页面更新于 2026-02-10）称个人数据存储在中国并按提供服务等必要期限保留，但明确不覆盖使用开放平台开发的下游应用终端用户的数据处理。公开资料没有说明 Chat Completions API 请求的具体保留期限、删除流程，或 API 专属的不用于训练承诺；“Improve the model for everyone”设置是否覆盖 API 调用也未核实。因此运行前置摘要保留此未决状态；只有项目负责人读过并接受该不确定性时才可输入 `LIVE`。

**协议边界：**模型现可生成自然语言片段，本机负责检查与标注；这只建立了离线协议能力。自然度、一般语义支持关系、有限画像推断质量、本人相似度及真人评分仍未验证。响应中的 `response_model_alias` 是服务返回的 API 名称；`documented_version_mapping` 记录最近核对日期下官方文档所列映射，`system_fingerprint` 原样记录，实际部署版本固定标为“未核实”。预算台账会完整校验字段、策略、金额与调用记录；损坏、负值、非有限数值、超限、残留锁或未知结构都在 transport 调用前失败关闭，保留原台账供检查，不自动重置累计额。

离线单测和冒烟复现命令：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '原型/tests'
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '原型/tests/smoke_ui.py'
& 'D:/python/python.exe' -B -X utf8 -m unittest discover -s '原型/tests'
& 'D:/python/python.exe' -B -X utf8 '原型/tests/smoke_ui.py'
```

### v22 自然答复与语义复核开发

隔离入口与使用方式见[v22 说明](实验/开源分身/v22/README.md)。本轮已完成一次授权的合成开发调用，18 个复核样例中 15 个符合开发标签，包含 2 次误接纳和 1 次误拒绝，后续自然生成未运行。18 次请求全部结算，费用 `¥0.047052`。

v22 测试为 `33/33`，生产测试为 `397/397`。尚未接入桌面或 Stage C，未验证真人自然度或本人相似度。运行后的诊断补充仅经离线验证，没有再次外部调用。完整证据见[交付报告](../交付/阶段C-v22自然答复与语义复核开发-v1.md)。

### 正式真实画像评测工具

`原型/stage_c_formal_eval.py` 为阶段 C 首轮真实画像评测提供冻结、一次性运行和分维报告。它只处理代码/题面/画像库哈希、一次性标记、固定量表和本机盲码映射，不读取或保存本人答案。

冻结前应确认首轮题面、画像 v1、运行代码和评分表字段都不再修改。冻结清单写入本地忽略目录：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\stage_c_formal_eval.py' freeze
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\stage_c_formal_eval.py' verify
```

正式运行必须使用：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\stage_c_formal_eval.py' live
```

`live` 会先核验冻结清单，再按 `O_EXCL` 原子占用 `%LOCALAPPDATA%\DormAgent\stage_c_formal_evaluation_v1.marker`。标记在输入 `LIVE` 和 API Key 前就会占用；中途取消、缺少 Key、预算拦截或运行失败都视为本轮已消费，不得删除标记重跑。它随后进入原 `run_stage_c.py --live` 的可见终端确认和隐藏 Key 输入流程。

评分完成后，运行日志位于 `%LOCALAPPDATA%\DormAgent\stage_c_runs.jsonl`。报告命令只读取评分量表和该日志中一次性标记之后的盲码/依据数量元数据：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\stage_c_formal_eval.py' report --run-log "$env:LOCALAPPDATA\DormAgent\stage_c_runs.jsonl"
```

报告按有画像 `乙`、无画像对照 `甲`、五类问题和五个评分维度输出 JSON 与 Markdown。评分表必须完整，且字段只能来自冻结合同；额外加入“答案”“回答原文”等列会被拒绝。若出现“有画像条件无召回且事实错误”，报告会标为“画像覆盖或召回失败（评分表不能继续细分）”，不会把这种残留歧义写成已经完成归因。

### 韩旭 v3 正式评测入口

韩旭本人已确认的 256 条资料整合为 v3 画像后，使用独立入口，不改写旧 v1 冻结：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\stage_c_formal_eval_hanxu_v3.py' freeze
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\stage_c_formal_eval_hanxu_v3.py' verify
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\stage_c_formal_eval_hanxu_v3.py' live
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\stage_c_formal_eval_hanxu_v3.py' report
```

该合同固定韩旭 v3 的画像哈希 `34EDDB997BDEAAF727ED42235AAED8B75FEBF57883B5C2110DDBD6CDE57561EC`、256 条全部“用户确认”、数据库完整性、首轮题面和评分模板结构。专用标记为 `%LOCALAPPDATA%\DormAgent\stage_c_hanxu_v3_formal_evaluation_v1.marker`，运行日志为 `%LOCALAPPDATA%\DormAgent\stage_c_hanxu_v3_runs.jsonl`。`run_stage_c_hanxu_v3.py --live` 只接受已占用且与当前 manifest 匹配的标记；其余运行逻辑复用 Stage C 的配对问答、盲序和外部许可检查。

新入口不读取或保存本人留出答案，也不读取阶段 D 预留题。首轮 20 题仍须由本人在执行模型和 API 都无法访问的位置先作答，评分完成后再由报告工具读取固定量表。

### 韩旭 v3 模型先答与本人后答

若先运行模型、再等韩旭本人作答，使用独立的
`stage_c_formal_eval_hanxu_v3_model_first.py` 合同。它不修改上面的 v3
冻结，也不复用其一次性标记：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\stage_c_formal_eval_hanxu_v3_model_first.py' freeze
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\stage_c_formal_eval_hanxu_v3_model_first.py' verify
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\stage_c_formal_eval_hanxu_v3_model_first.py' live
```

`live` 仍要求可见终端输入 `LIVE`，并通过隐藏输入读取本次 API Key。模型先完成
20 题的有画像与无画像两条件回答，最终展示文本按 K/R 匿名封存在
`%LOCALAPPDATA%\DormAgent\hanxu_v3_model_first_model_answers_v1.json`。
回答正文不打印到终端，不进入项目目录、运行日志、画像或冻结清单。只有 20 题
全部成对完成后，封存状态才变为 `complete`；中途停止只会留下不可对照的
`incomplete` 文件，一次性标记仍视为已消费。

模型回答封存完成后，才把不含模型回答的本人作答材料交给韩旭。她已经完成并导出
自己的私人 JSON 后，再在负责人本机生成对照页：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\stage_c_formal_eval_hanxu_v3_model_first.py' comparison-page
```

生成的
`%LOCALAPPDATA%\DormAgent\韩旭-v3-模型先答-匿名对照与盲评.html`
包含模型回答，只能在韩旭提交自己的答案后通过私人渠道发给她。她打开页面并选择
自己的私人 JSON；浏览器在本机显示每题的本人答案与 K/R 两套匿名回答，并允许
填写五维量表。页面没有网络请求，不上传或保存本人答案，只导出评分 CSV。模型
回答在页面中只标为 K/R，不标出哪一套使用画像；若需要改代码，必须新建下一版
冻结，不能改写本轮合同或据此补题号、关键词、阈值和固定答句。
