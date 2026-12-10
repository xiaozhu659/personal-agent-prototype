# 阶段 C 开工前修订 v1.5：区分同意状态与确认流程

## 使用方法

把下方「执行指令」整段交给执行模型。它完成后应停下等待独立验收；本轮不启动阶段 C。

## 执行指令

在 Windows 项目根目录 `C:/Users/yangq/Documents/Codex/软创项目` 完成一次有界的 Z-02 结构性修订。按顺序阅读：

1. `AGENTS.md`
2. `GitHub技术调研与优先级.md`
3. `执行大纲.md` 第 3、5、6 节
4. `决策记录.md` 第 10–14 节
5. `验收记录.md` 末尾的 v1.4、v1.4.1、v1.4.2 验收
6. `原型/core.py`、`原型/tests/test_z02_intent.py`、`原型/README.md`，以及必要的 `原型/model_gate.py`、`原型/profile_fields.py`、`原型/retrieval.py`

不得阅读画像条目、画像库或冻结库内容、原始访谈、截图、风格与倾向草案正文、逐条确认包。可以只读查询权限键和文件元数据。不得读取留出或评测数据；这两个目录当前不得创建。

### 本轮问题与边界

v1.4.1 修正了通用主题兜底，但 v1.4.2 固定契约在现有实现上仍为 19/21：日期确认和方案尺寸核对仍被当成确认是否同意的依据。继续给自由文本匹配添加词语会重复过去的修订方式。本轮要把两个不同问题分开：

1. **实际同意状态**：询问本人是否已接受某项具体安排时，现有画像没有针对该提议的同意事件记录。普通事实、推断偏好、日期、尺寸、登记信息或“喜欢先看方案”的流程偏好都不能证明本人已同意，也不能证明本人拒绝。原型必须保持“本次是否同意尚未由本人明确确认”，不调用点 4、不返回依据，并请本人针对具体方案明确答复。不得把“尚未确认”写成“不同意”。本轮不新增数据库字段、不迁移或改写 SQLite、不伪造同意历史。
2. **本人偏好的确认流程**：询问本人通常希望怎样了解方案并亲自决定是否接受时，只能使用一条直接表达该流程、对当前场景和条件适用的记录。若没有这样的记录，本机说明缺少适用的流程偏好依据，空依据、点 4 调用数为 0，并请本人说明偏好。日期安排、尺寸核对、登记、物品摆放等信息不能单独成为流程依据；只说查看方案、没有说本人如何作出接受/拒绝决定，也不够。不得把多个不相关条目拼成一个流程。

若有符合条件的流程偏好，沿用已有授权、状态和条件核验；点 4 只接收实际选中的流程依据。答复须由本机追加清楚说明：记录的是确认流程偏好，不代表本人已同意本次安排；本次是否同意仍需本人明确确认。点 4 仍只能选择依据编号和样式，不得改写、确认画像或更新任何记录。

现有画像结构没有具体提议的同意事件字段；不要在本轮把“无字段”包装成可用的本人同意状态。本任务只处理上述窄范围，不启动真实模型或外部服务。执行大纲、预算、服务商、模型、真实数据授权和留出安排仍未决。

### 固定验收契约

修订前已固定项目外脚本 `C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v15_contract.py`，SHA-256：`1719AF46D2CF44A92E0421E8504DE10AB69DD7F7581AF2B6912F9ECA22CE1AD5`。脚本只用虚构条目、内存 SQLite 和 `FakeAdapter`，修订前两套 Python 均为 0/30。必须原样保留脚本及预期；目标为 Python 3.12.10 与 3.14.7 各 30/30、socket 审计 0。

另外重跑以下历史契约，不得修改其文件或预期：

- `z02_v141_evidence_contract.py`，SHA-256 `6F256E123E56286E5C1A051D73ED6018E85C8584D769060AD3A6EC02E8FA8490`，目标 19/19。
- `z02_v142_evidence_contract.py`，SHA-256 `8F2C26603B359EF2302715CB36616965EE31F70A8A59437381E33A86341024BC`，目标 21/21。
- `z01_z02_v13_contract_verify.py`，目标 30/30。

保留这三份历史脚本的所有原有预期。v1.4.2 指令不再执行；其 19/21 是修订前证据，不是本轮代码修改后的验收结果。

### 允许修改的文件

- `原型/core.py`
- `原型/tests/test_z02_intent.py`
- `原型/README.md`
- 新增 `交付/阶段C开工前修订-交付说明-v1.5.md`

不得改动 `决策记录.md`、`验收记录.md`、旧指令、旧交付物、其他代码、数据库、冻结快照或其属性。不得新增依赖、安装软件、创建外部调用或开启任何外部许可。

### 工作步骤

1. 复核上述问题和两种请求的语义边界。运行项目外 `z02_v15_baseline.py compare` 确认项目仍与指挥模型固定的开工前元数据基线一致；该脚本 SHA-256 为 `5DF60A81BE1A2139988ADEE9536418423BA513377ECA32F3E49BADFE6CFC370F`。不得重新 capture、修改或删除基线。
2. 先运行新的 v1.5 契约，确认仍为 1/30；同时确认 v1.4.2 契约的两个已知反例仍失败。不要先改测试预期。
3. 在 `test_z02_intent.py` 添加或调整虚构用例，清楚区分“当前是否已同意”和“偏好的确认流程”。保留原有 Z-02 分流、Z-01 受控答复和条件过滤。必须覆盖：状态问题在只有日期/尺寸/流程偏好/过期同意文本时仍为未知；确认流程的正反对照；混入多个无关条目时只传直接相关条目；模型推断标签保留；回答不写入画像、历史或许可设置。
4. 修正 `core.py`。先按请求类型分流，再分别处理：状态请求只能返回未知并请本人确认；流程偏好请求只允许一条本身表达完整确认流程且适用的记录进入点 4；找不到这样的记录则空依据、零调用。本轮不得靠扩大同义词、降低检索门槛或把未知内容转给模型来凑通过。若无法可靠实现正反分离，不要再增加逐句规则；如实报告 v1.5 契约失败并停下，交由指挥模型据预先约定的止损规则缩小此功能，不开始下一轮扩词修补。
5. 将实际行为与已知限制写入 `原型/README.md`，不写用户回答、截图文字、姓名或画像条目内容。
6. 使用现有带 socket 审计的 runner，在 Python 3.12.10 与 Python 3.14.7 分别执行全量单元测试、界面冒烟、v1.4.1、v1.4.2、v1.5 和 v1.3 固定契约。记录每项实际解释器版本、命令、退出码、结果和 socket 事件数。禁止网络调用。
7. 用 `z02_v14_settings_verify.py` 只读检查正式库与冻结库的总开关和点 1、4、5；核对无 SQLite 伴随文件。核对冻结库大小、修改时间、只读属性和 SHA-256 是否仍与冻结记录一致；确认 `留出/`、`评测/` 均不存在。不得查询任何画像条目、历史事件或内容。
8. 用 `z02_v15_baseline.py compare` 盘点新增、删除、改动和属性。预期仅允许本任务列出的三个既有代码/说明文件和一份 v1.5 交付说明改变；所有其他项目文件及两个私密目录的聚合元数据必须不变。
9. 新增八项齐全的 `交付/阶段C开工前修订-交付说明-v1.5.md`，按《执行大纲》第 5 节格式写出真实运行结果、契约逐项结果、文件范围、权限检查和未能验证项。不得只写总分。完成后停止，等待独立验收。

双环境命令从项目根目录运行：

```powershell
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' --version
& 'D:/python/python.exe' --version
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' unit 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests/smoke_ui.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v141_evidence_contract.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v142_evidence_contract.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v15_contract.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z01_z02_v13_contract_verify.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' unit 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests/smoke_ui.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v141_evidence_contract.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v142_evidence_contract.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v15_contract.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z01_z02_v13_contract_verify.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_settings_verify.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v15_baseline.py' compare
```
