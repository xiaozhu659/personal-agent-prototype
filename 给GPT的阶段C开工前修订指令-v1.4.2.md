# 阶段 C 开工前修订 v1.4.2

本轮只修复 v1.4.1 独立复验发现的证据相关性过宽问题。阶段 C 不开工；服务商、模型、预算、真实数据范围及留出安排仍未确认。完成后停下等待独立验收。

## 执行指令

在 Windows 项目根目录 `C:/Users/yangq/Documents/Codex/软创项目` 完成本轮修订。依次阅读 `AGENTS.md`、`GitHub技术调研与优先级.md`、`执行大纲.md` 第 3、5、6 节、`决策记录.md` 第 10–13 节、`验收记录.md` 末尾的 v1.4.1 验收，以及当前 `原型/core.py`、`原型/tests/test_z02_intent.py`、`原型/README.md`。不得阅读画像条目、历史快照、原始访谈、截图、风格与倾向草案正文或逐条确认包。

### 问题与目标

v1.4.1 的 14 项意图对照、4 项旧无关依据反例和 1 项相关正例均通过，但独立扩展探针发现两个反例仍进入点 4：

- `本人希望换床安排由本人确认具体日期`
- `本人希望换床前先核对方案尺寸`

它们表达日期安排或尺寸核对，不足以说明本人希望如何确认是否同意换床。现有固定的 v1.4.1 契约不可修改，继续作为历史回归。不得通过扩展同义词、降低检索门槛或强制调用满足测试。

项目外新固定契约为 `C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v142_evidence_contract.py`，SHA-256：`8F2C26603B359EF2302715CB36616965EE31F70A8A59437381E33A86341024BC`。共 21 项：14 项原意图对照、6 项无关依据反例（含上述两项）、1 项直接相关流程偏好正例。当前两套 Python 均为 19/21；只有两个新增反例失败。不得修改、删除、复制进项目或改变脚本预期。

目标：

1. 6 项无关条目均应得到本机“没有足够的适用依据”答复、空依据、点 4 调用数为 0。
2. 明确描述“换床前先查看方案，再由本人确认是否同意”的适用条目，应只选中该条目并恰好调用点 4 一次；不得推断本次已经同意。
3. 保留 14 项意图分流、Z-01 受控答复、状态与适用条件筛选，以及既有点 5 和统计行为。

### 修改边界

允许修改且仅限：

- `原型/core.py`
- `原型/tests/test_z02_intent.py`
- `原型/README.md`
- 新增 `交付/阶段C开工前修订-交付说明-v1.4.2.md`

执行前用项目外的 `C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v142_baseline.py capture` 建立元数据基线；结束后用同脚本 `compare`。脚本只记录项目文件状态及两个私密目录的聚合元数据，不读取其文件内容。除上述允许路径外不得有新增、删除或改动；不得改动任何 SQLite 文件或许可设置。

### 工作步骤

1. 先确认新增两个失败用例能在当前实现下失败，使用内存 SQLite、虚构条目和 `FakeAdapter`。把两个反例加入项目测试。
2. 修正相关性判断，使日期安排、确认日期、核对方案尺寸等同主题信息不能作为同意流程依据。只读意图与可用证据相关性分开判断；没有证据则留在本机。
3. 保持直接相关正例通过：有明确、适用的 consent 流程偏好时，点 4 只收到实际选中的相关条目。不得用模型输出代替本机原文、状态或条件，也不得从偏好推断同意。
4. 不修改历史固定脚本。两套环境均须重跑 97 项现有/新增单测、界面冒烟、v1.4.1 固定契约 19/19、新 v1.4.2 固定契约 21/21 和 v1.3 回归 30/30。实际单测数量以运行输出为准。通过项目外 `z02_v14_audited_runner.py` 执行，逐项记录退出码和 Python socket 事件数；不得连接网络或调用真实服务。
5. 用 `z02_v14_settings_verify.py` 只读核对正式库与冻结库的总开关及点 1、4、5；核对 SQLite 伴随文件、冻结库大小/修改时间/属性/SHA-256，并确认 `留出/`、`评测/` 仍不存在。不得读取 SQLite 条目或历史。
6. 用 `z02_v142_baseline.py compare` 盘点文件状态。交付说明按《执行大纲》第 5 节写齐八项，如实写明性能边界及未能验证项，完成后停下。

双环境命令从项目根目录运行：

```powershell
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' --version
& 'D:/python/python.exe' --version
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' unit 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests/smoke_ui.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v141_evidence_contract.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v142_evidence_contract.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/z01_z02_v13_contract_verify.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' unit 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests/smoke_ui.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v141_evidence_contract.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v142_evidence_contract.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z01_z02_v13_contract_verify.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_settings_verify.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v142_baseline.py' compare
```

