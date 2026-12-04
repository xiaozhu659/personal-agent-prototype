# 阶段 C 开工前修订 v1.4.1

要求阻止正确的零证据、零调用行为；新脚本本轮只处理验收记录中的 Z-02d：只读问题的意图判定与可用证据相关性被混为一谈。项目负责人已将本轮修订方向的判断与指挥权交给指挥模型；这不等于批准阶段 C 的服务商、预算、真实数据范围或留出安排。完成交付后停下，等待独立验收。

## 执行指令

在 Windows 项目根目录 `C:/Users/yangq/Documents/Codex/软创项目` 完成阶段 C 开工前修订 v1.4.1。依次阅读：`AGENTS.md`、`GitHub技术调研与优先级.md`、`执行大纲.md` 第 3、5、6 节、`决策记录.md` 第 10–13 节、`验收记录.md` 末尾的 v1.4 验收，以及当前 `原型/core.py`、`原型/tests/test_z02_intent.py` 和 `原型/README.md`。不得阅读画像条目、历史快照、原始访谈、截图、风格与倾向草案正文或逐条确认包。

### 本轮目标

修复 Z-02d，分开处理「用户请求属于只读咨询」和「是否有足够相关的个人依据可以交给点 4」。只读问题本身不构成必须调用模型的理由。删除或撤销 `原型/core.py` 中「换床」无结果时改用通用「床位」主题的兜底检索；不得通过扩大同义词、降低分数门槛或强制调用模型来满足测试。

- 意图明确为只读，但没有适用且语义相关的依据：本机答复资料不足，依据列表为空，点 4 调用数为 0。不能把同一主题词、相邻物品、时间安排或一般登记偏好当作同意换床的证据，也不能据此推断本人已同意。
- 存在明确相关的过程偏好时：沿用现有的检索适用条件、依据选择、点 4 权限、响应校验和本机渲染。假适配器应恰好调用一次，只收到实际选中的相关依据；不改变受控答复协议和 Z-01 行为。
- 明确代办与含混请求的既有分流不变。混合请求、否定、引用、条件和多动作的范围规则不变。

### 固定验收契约

指挥模型已在执行前固定项目外脚本 `C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v141_evidence_contract.py`，SHA-256 为 `6f256e123e56286e5c1a051d73ed6018e85c8584d769060ad3a6ec02e8fa8490`。修订前两套 Python 的结果均为 15/19：14 项原意图对照和相关依据正例通过，4 项无关依据反例失败。目标为两套环境 19/19。脚本只用虚构文字、内存 SQLite 与 `FakeAdapter`；不得修改、删除、复制进项目或改变预期。

原 `z02_v14_intent_contract.py` 和它的 15/15 结果是历史记录，不修改。该脚本把一个无充分依据的只读问句强制要求为一次模型调用，契约缺陷已在《验收记录》和《决策记录》第 13 节说明。不要用原脚本的这个调用次数保留其余 14 项预期。还须重跑 `z01_z02_v13_contract_verify.py` 的 30 项回归，两套环境全部通过。

### 修改边界

允许修改：

- `原型/core.py` 中与该证据检索兜底直接相关的部分。
- `原型/tests/test_z02_intent.py` 中本轮相关的虚构测试。
- `原型/README.md` 中本轮能力与限制说明。
- 新增 `交付/阶段C开工前修订-交付说明-v1.4.1.md`。

其他文件不得修改。执行前基线由项目外 `C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v141_baseline.py` 和 `z02_v141_prework_baseline.json` 固定；不得修改或删除。完成后用该比对脚本检查所有新增、改动、删除、属性及私密目录聚合状态，除上述允许路径外必须没有变化。

### 工作步骤

1. 先复读新的固定契约，确认 14 项分流对照、4 项无关证据反例和 1 项相关依据正例；不要把真实资料加入测试。
2. 改代码前为本轮加一条只读问题无相关依据测试，并确认它在旧实现下失败；正例必须直接涉及本人希望在换床前查看方案并由本人确认的流程偏好，不得写成本人已经同意。全部使用内存库、虚构条目和 `FakeAdapter`。
3. 删除或撤销通用别名检索。检查无关依据反例的点 4 调用数为 0、返回依据为空、本机说明依据不足；正例点 4 恰好调用 1 次，且所选证据只有相关虚构条目。仅当意图为只读且证据通过当前相关性、状态及适用条件筛选后才可进入点 4。
4. 保留现有 Z-02 分流和全部 Z-01 测试。不能修改旧固定脚本或让失败被跳过；如果 14 项旧意图对照受影响，修复实现，不放宽预期。
5. 通过带 socket 审计的执行器，在 Python 3.12.10 与 3.14.7 分别运行全量单测、界面冒烟、新固定契约和 30 项 v1.3 回归。记录实际版本、命令、退出码、项目内测试数、独立契约逐项结果及 socket 事件数。不得连接网络或启用任何真实服务。
6. 重跑 `z02_v141_baseline.py compare`；只读重查正式库和冻结库的总开关、点 1、4、5、SQLite 伴随文件；核对冻结 v1 大小、修改时间、只读属性和 SHA-256；确认 `留出/`、`评测/` 仍不存在。不得读取 SQLite 条目或历史。
7. 新增 `交付/阶段C开工前修订-交付说明-v1.4.1.md`，依《执行大纲》第 5 节写齐八项。说明 v1.4 缺陷、修正边界、19 项新契约的双环境逐项结果、30 项旧回归、单测及冒烟、文件基线结果、许可和依赖检查，以及未能验证的范围。不得只报总分。

双环境执行命令如下，均从项目根目录运行；使用审计执行器确保测试进程的 Python socket 事件为 0：

```powershell
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' --version
& 'D:/python/python.exe' --version
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' unit 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests/smoke_ui.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v141_evidence_contract.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/z01_z02_v13_contract_verify.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' unit 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests/smoke_ui.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v141_evidence_contract.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/z01_z02_v13_contract_verify.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_settings_verify.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v141_baseline.py' compare
```

