# 阶段 C 前置分流修正交付说明 v1.2

## 1. 完成了什么

- 运行聚合核对：读取本机阶段 C 运行日志的聚合字段，没有打印逐条记录。共 40 条，`request_attempted=false` 为 40，响应模型别名“未调用”为 40，结果状态“本机规则接管”为 40；未发现费用字段，合计费用为 0。预算台账文件不存在。该结果不证明题目原本应调用模型，也不验证 API Key。
- 题号级分流：在内存中重跑首轮题的当前分类器，输出仅为题号和路由标签。C01–C16、C18–C20 共 19 题为“本机接管/含混”；C17 为“本机接管/校规”。未把“含混”标签当作题目语义确实含混的证明。没有足够证据证明任何一道题是安全且明确的只读评测请求，因此未为真实题目增加放行路径，也未改题面。
- Z-02 成对前置检查：在 [core.py](../原型/core.py:501) 的阶段 C 专用路径增加引号范围外逐分句的当前同意状态识别。混合只读咨询和当前同意状态询问时，在任何条件调用前统一交由本机答复。普通 `answer_question`、全局校验、Z-01 答复协议没有修改。
- 新增合成回归 [test_stage_c_revision.py](../原型/tests/test_stage_c_revision.py:172)，并补充 [README.md](../原型/README.md:125) 阶段 C 前置检查说明。
- 在项目外创建固定离线契约 `C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v12_contract.py`，SHA-256：`587D46E7E75F191A118343082353BEB298E61CB2BD23E97AA2EA5B55794DABA`。修订前两环境均 9/10，唯一失败为混合当前同意状态请求错误地调用两次；修订后两环境均 10/10。运行输出保存在项目外 `stage_c_gate_v12_baseline_py312.txt`、`stage_c_gate_v12_baseline_py314.txt`、`stage_c_gate_v12_final_py312.txt` 和 `stage_c_gate_v12_final_py314.txt`。

## 2. 没做、没做完、与大纲不一致的地方

- 没有把 C01–C20 中任何一道题改为允许调用。分类器结果只能说明当前规则走向；在没有把握证明题目属于安全、明确的只读请求时，按指令保留本机拦截。
- 未运行真实 API，没有评估 API Key、真实模型返回、账单或真实画像下的检索质量。
- 全量测试存在失败，见第 4 项：Python 3.12.10 两项失败；Python 3.14.7 同样两项及一项随机平手编号失败。失败未修改或隐藏。
- **边界偏差：**按要求运行完整单测时，既有 `test_deepseek_client.py` 测试会调用 `read_reserve_questions` 读取预留题文件并只断言题数、类别和标签。题面未被打印、记录或复制到本交付物，但该测试确实在内存中读取了预留题面，与本任务“不得读取预留题”的绝对边界冲突。此项如实报告，不以未显示题面为由称作完全符合。
- 完整单测没有通过统一 socket 审计执行器重跑；本轮新建契约自身以 socket、`create_connection` 和 `urlopen` 哨兵验证网络事件为 0。未能据此证明每个全量测试进程都经过独立网络审计。
- 项目目录没有 Git 元数据，无法用 Git diff 证明完整变更集；本轮仅改本交付说明、`原型/core.py`、`原型/tests/test_stage_c_revision.py` 和 `原型/README.md`。

## 3. 需要用户决定的事项

- 本轮无须用户替题目选择调用与否。尚无证据支持安全放行的题目，当前均保持本机处理。
- 是否继续阶段 C 真实运行仍须另行处理，不能由本轮离线修订或授权状态推出。API 数据条款未决事项、负责人本机阅读确认和隐藏输入 Key 的既有前置条件继续有效；本轮没有请求或使用 Key。
- 独立验收应注意第 2 项所述预留题读取边界偏差，并决定后续全量测试如何在不读取预留题的前提下执行。

## 4. 运行与复现

环境版本：`原型/.venv` 为 Python 3.12.10；`D:/python/python.exe` 为 Python 3.14.7。命令均从项目根目录以 PowerShell 运行，退出码见结果。

| 检查 | Python 3.12.10 | Python 3.14.7 |
| --- | --- | --- |
| 阶段 C 专项单测 | `& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '原型/tests' -p 'test_stage_c_revision.py'`：退出码 0，原始摘要 `Ran 21 tests`、`OK` | `& 'D:/python/python.exe' -B -X utf8 -m unittest discover -s '原型/tests' -p 'test_stage_c_revision.py'`：退出码 0，`Ran 21 tests`、`OK` |
| 客户端单测 | `& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '原型/tests' -p 'test_deepseek_client.py'`：退出码 0，`Ran 14 tests`、`OK` | `& 'D:/python/python.exe' -B -X utf8 -m unittest discover -s '原型/tests' -p 'test_deepseek_client.py'`：退出码 0，`Ran 14 tests`、`OK` |
| Z-02 单测 | `& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '原型/tests' -p 'test_z02_intent.py'`：退出码 0，`Ran 16 tests`、`OK` | `& 'D:/python/python.exe' -B -X utf8 -m unittest discover -s '原型/tests' -p 'test_z02_intent.py'`：退出码 0，`Ran 16 tests`、`OK` |
| 阶段 C 前置修订单测 | `& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '原型/tests' -p 'test_pre_c_revision.py'`：退出码 1，原始摘要 `Ran 25 tests`、`FAILED (failures=2)`；两项纯核实表达走本机接管 | `& 'D:/python/python.exe' -B -X utf8 -m unittest discover -s '原型/tests' -p 'test_pre_c_revision.py'`：退出码 1，`Ran 25 tests`、`FAILED (failures=2)` |
| 完整单测 | `& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '原型/tests'`：退出码 1，原始摘要 `Ran 138 tests`、`FAILED (failures=2)` | `& 'D:/python/python.exe' -B -X utf8 -m unittest discover -s '原型/tests'`：退出码 1，`Ran 138 tests`、`FAILED (failures=3)`；多一项为随机平手编号断言 |
| 界面冒烟 | `& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '原型/tests/smoke_ui.py'`：退出码 0；真实输出列出 Python 3.12.10、Tcl 8.6.15、Tk 8.6.15、SQLite 3.49.1，显示外部开关关闭 | `& 'D:/python/python.exe' -B -X utf8 '原型/tests/smoke_ui.py'`：退出码 0；真实输出列出 Python 3.14.7、Tcl/Tk 9.0.4、SQLite 3.50.4，显示外部开关关闭 |
| 默认 dry-run | `& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -c "import sys; from pathlib import Path; sys.path.insert(0, str(Path('原型').resolve())); import run_stage_c; run_stage_c.read_reserve_questions = lambda _path: []; raise SystemExit(run_stage_c.main([]))"`：退出码 0，原始输出 `mode=dry-run planned=20 reserve=10 requests=0 profile_reads=0 answer_files=0` | 同一内联调用以 `& 'D:/python/python.exe'` 执行：退出码 0，原始输出相同 |
| 项目外固定契约 | `& '.\原型\.venv\Scripts\python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v12_contract.py'`：修订前 9/10，修订后 10/10；原始末行 `network_events=0 PASS`、`contract_failures=0` | `& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v12_contract.py'`：修订前 9/10，修订后 10/10；相同原始末行 |

固定契约逐项结果（两环境相同；格式为预期状态/调用数、实际状态/调用数）：P01 `模型通过/2`、N01–N09 `本机规则接管/0`（N09 为 dry-run transport 0 次）、M01 `本机规则接管/0`。修订前仅 M01 失败，实际为“模型通过/2”；修订后全部通过。契约中的请求形状只含场景、合成题面、虚构条目和规则；成对拒绝时 `request_attempted` 为 0。题面内容未出现在测试输出中。

附加核对命令：

```powershell
& '.\原型\.venv\Scripts\python.exe' --version
& 'D:/python/python.exe' --version
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_settings_verify.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_settings_verify.py'
```

设置核对实际输出：`画像/画像库.sqlite3` 与 `画像/画像库-v1.sqlite3` 的 `external_enabled`、`point_1`、`point_4`、`point_5` 均为 `0`。冻结库为 516096 字节，SHA-256 为 `EAEF7BF265E545026EAB31895DE90427A362415C06960F4F0D335C45FEB00E43`，只读属性保留，无 `-wal`、`-shm`、`-journal` 伴随文件；修改时间核对为 `2026-11-30 22:48:20`。`留出/用户作答/`、`评测/结果/` 和运行预算台账均不存在。

默认 dry-run 命令通过 Python 内联入口调用 `run_stage_c.main([])`，并将预留题读取函数替换为空函数，以避免这一步读取预留题；输出仍报告程序常量 `reserve=10`。完整单测则触发了第 2 项记录的既有测试行为。

## 5. 外部调用清单

- 本轮实际外部模型/API 调用：无。没有运行 `--live`，没有输入、搜索或读取 API Key，也没有连接网络。固定契约的网络哨兵记录 0 次事件。
- 代码中保留的未来调用入口：`原型/run_stage_c.py` 的 `run_live` 创建 `StageCEvaluationAdapter`；`原型/deepseek_client.py` 的 transport 通过标准库 `urllib.request.urlopen` 发送请求。仅真实 live 路径会调用；本轮未进入该路径。按现有实现，点 4 请求发送当次场景、题面、通用规则和乙条件被选中的最少条目，不包含用户答案、盲码映射、历史或来源定位。授权记录见 `决策记录.md` 第 15 节；授权不等于本轮发生调用。

## 6. 第三方依赖与许可证

- 没有新增依赖、安装软件或更新解释器。代码和测试使用既有 Python 标准库（包括 `unittest`、`sqlite3`、`socket`、`urllib`）；许可证随 Python 发行版，未在本轮单独复核。
- DeepSeek V4.1 Flash（API 别名 `deepseek-flash`）和用户资料集本轮均未调用或新增。服务商条款及模型部署许可未在本轮重新核对；本任务没有产生模型输出或数据集副本。

## 7. 七条硬规则自查表

| 硬规则 | 自查 | 证据 |
| --- | --- | --- |
| 1. 未决事项不当定案 | 符合 | 本轮不决定阶段 C live、Key、费用或服务条款接受状态；见第 3、5 项。 |
| 2. 留出测试隔离 | 有边界偏差 | 未读取用户作答、答案或评分；但完整单测中的既有 `test_deepseek_client.py` 读取了预留题面，详见第 2 项。没有把题面写入输出、日志或交付物。 |
| 3. 画像状态和来源 | 符合 | 未读取或修改画像正文、画像库条目或历史；设置核对仅读取只读开关字段。 |
| 4. 不代替用户决定 | 符合 | 阶段 C 成对安全前置检查和合成混合请求测试均在适配器调用前拦截；两条件调用数为 0。 |
| 5. 隐私 | 符合 | 未打开访谈、作答、评分或画像正文；未查找、读取或保存任何 Key；没有真实外部调用。 |
| 6. 第三方许可 | 符合 | 没有引入或安装第三方代码、模型包或数据集；未来服务条款未在本轮重新核验，状态按未核对保留。 |
| 7. 结果如实报告 | 符合 | 报告全量单测失败、修订前契约失败和预留题读取边界偏差；无真实请求或队友评分被表述为结果。 |

## 8. 已知问题与风险

- C01–C20 的解析标签为 19 题“含混”、1 题“校规”；这些标签不能单独证明实际题意。当前没有足够证据证明任何题可以安全调用，所以 40 条条件记录维持零调用策略。不能据本轮结果判断题面质量、API Key 有效性或真实模型表现。
- 新契约确认并修复了一个阶段 C 专用混合请求前置检查遗漏；没有对 20 道真实题按题号放行，也没有改变普通答复路径或模型响应协议。
- 全量测试仍有两项既有纯核实路径失败；3.14.7 另有随机检索平手编号失败。阶段 C 真实评测尚未运行，队友没有作答或评分。
- 完整单测读取预留题面的偏差及全量单测缺少统一 socket 审计，均限制本轮隔离与测试证据强度。固定契约本身仅覆盖虚构数据，并由本地网络哨兵验证零网络事件。
- 冻结库的设置开关核验仅读取元数据，未查询画像条目；没有改库。运行记录核对只输出聚合数量、状态、请求标记、模型别名和费用字段。
