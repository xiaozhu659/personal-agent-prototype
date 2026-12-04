# 阶段 C 前置分流回归修复交付说明 v1.4

## 1. 完成了什么

- **C-GATE-13-01：**在 [test_pre_c_revision.py](../原型/tests/test_pre_c_revision.py) 用完整、虚构的换床确认流程记录验证两种指定核实问法；测试同时断言意图分类为只读、只调用点 4 一次、依据来自适用记录且答复通过现有结构校验。阶段 C 成对测试验证纯核实两条件正常调用，混合代办请求在任何调用前拦截甲乙两条件。基线失败来自旧测试给了普通时间偏好而非确认流程依据，故资料不足时的零调用原本是正确证据门禁行为；没有放宽证据规则或更改 Z-01/Z-02 答复协议。
- **C-GATE-13-02：**在 [core.py](../原型/core.py) 对完整流程记录排序：当前条件精确匹配优先，其次为检索分数，再按不含随机 ID 的规范化内容、条件和记录元数据稳定排序。现有选择仍最多向适配器发送一条完整记录。
- 在 [test_z02_intent.py](../原型/tests/test_z02_intent.py) 增加条件优先与同适用度平手用例。用相反的插入次序和人为构造的相反 ID 顺序验证选中内容稳定；断言适用条件、候选数及通过状态，不依赖具体生成 ID。
- 复用项目外 v1.3 契约 `C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v13_access_contract.py`，SHA-256 为 `D61423F94EBA7A81BB80BC9BFD796F22C926C5AB2D052E5CC68FD6A07AF51C71`；未修改该契约。新增项目外审计包装器 `C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v14_access_contract.py`，SHA-256 为 `B82F66C3797677F7CFD4DFF70253992454EEF4853C93FB05C67A187E448DE5B4`。包装器保留 v1.3 的文件、socket、HTTP 哨兵，并增加画像 SQLite 连接审计。
- 本轮属于阶段 C 前置回归修复，只准备并核对分流及候选选择，不实现或证明自然语言生成、画像推断、本人相似度或真人评测。

## 2. 没做、没做完或与大纲不一致的地方

- 无本轮范围内未完成项。未修改 `原型/retrieval.py`：现有检索已按活动条件过滤非通用记录，并保留通用记录；本轮只需在已有适用结果中优先精确条件并稳定打破平手。
- 未修改 `原型/README.md`：没有增加运行能力或改变接口；修复行为由代码、测试和本说明记录。
- 测试迁移：旧 `DelegationTests.test_negotiation_and_verification_still_use_the_regular_path` 中两条核实问法搭配的是普通时间偏好，却断言模型通过；实际为资料不足、点 4 零调用。移除这两个错误预期，新增完整流程依据及独立意图分类断言。旧 `RequestScopeTests.test_at_most_one_complete_process_record_is_sent` 只断言生成 ID，未断言记录适用条件；改为断言精确条件、最多一条记录和模型通过，并新增反转插入/ID 顺序的平手用例。
- 没有修改受保护文件、留出题面、评分模板或阶段 C 答复协议。

## 3. 需要用户决定的事项

- 本轮无新增待决定事项。请等待指挥模型独立验收；本说明不授权真实 API、作答/评分或进入下一阶段。

## 4. 运行与复现

从项目根目录使用现有 Python 3.12.10（`原型/.venv`）和 Python 3.14.7（`D:/python/python.exe`）。所有项目测试、冒烟和 dry-run 均经项目外审计包装器执行。实际版本分别为 `Python 3.12.10` 和 `Python 3.14.7`。实际命令如下，全部退出码 0：

```powershell
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' --version
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v14_access_contract.py' unit 'test_pre_c_revision.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v14_access_contract.py' unit 'test_z02_intent.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v14_access_contract.py' unit 'test_stage_c_revision.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v14_access_contract.py' unit 'test_deepseek_client.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v14_access_contract.py' contract
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v14_access_contract.py' script 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests/smoke_ui.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v14_access_contract.py' dry-run
& 'D:/python/python.exe' --version
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v14_access_contract.py' unit 'test_pre_c_revision.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v14_access_contract.py' unit 'test_z02_intent.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v14_access_contract.py' unit 'test_stage_c_revision.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v14_access_contract.py' unit 'test_deepseek_client.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v14_access_contract.py' contract
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v14_access_contract.py' script 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests/smoke_ui.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v14_access_contract.py' dry-run
```

实际结果：

| 检查 | Python 3.12.10 | Python 3.14.7 |
|---|---:|---:|
| `test_pre_c_revision.py` | 27/27 通过，退出码 0 | 27/27 通过，退出码 0 |
| `test_z02_intent.py` | 17/17 通过，退出码 0 | 17/17 通过，退出码 0 |
| `test_stage_c_revision.py` | 21/21 通过，退出码 0 | 21/21 通过，退出码 0 |
| `test_deepseek_client.py` | 14/14 通过，退出码 0 | 14/14 通过，退出码 0 |
| 完整测试（`contract`） | 141/141 通过，失败 0、错误 0、跳过 0，退出码 0 | 141/141 通过，失败 0、错误 0、跳过 0，退出码 0 |
| 界面冒烟（`script`） | 通过，退出码 0 | 通过，退出码 0 |
| 默认 dry-run | 通过；`planned=20 reserve=10 requests=0 profile_reads=0 answer_files=0`，退出码 0 | 同左，退出码 0 |

修订前在同一未修改的 v1.3 契约下，全量测试为 138 项：Python 3.12.10 有 2 项失败，Python 3.14.7 有 3 项失败；`test_pre_c_revision.py` 为 25 项中 2 项失败，`test_z02_intent.py` 为 16 项中 1 项失败。前置修订测试的预期是点 4 模型通过，实际为本机资料不足答复且零调用，因为夹具不含完整确认流程依据。Z-02 测试的预期是使用活动条件记录，实际选中了先插入且 ID 排序靠前的通用记录。失败由修订后的行为测试覆盖；没有删除、跳过或降低仍适用的测试。

每条定向测试命令及完整测试、冒烟、dry-run 命令输出的审计计数均为：真实预留题打开 `0`、用户作答打开 `0`、画像文件打开 `0`、画像 SQLite 连接 `0`、网络事件 `0`、HTTP transport `0`。访问哨兵没有触发。

## 5. 外部调用清单

- 本轮真实外部模型、API、网络调用：无。未运行 `--live`，未使用或查找 API Key。FakeAdapter 只在进程内的虚构单测中使用；审计器报告网络和 HTTP transport 均为 0。

## 6. 第三方依赖与许可证

- 未新增或更新依赖、软件或解释器。运行及审计使用现有 Python 标准库和项目既有代码；本轮没有引入第三方代码或数据集，故无新增许可证事项。

## 7. 硬规则自查

按《执行大纲》第 3 节当前八条规则逐项自查：

| 规则 | 自查 | 证据 |
|---|---|---|
| 1. 未决事项不当定案 | 符合 | 未决定服务商、预算、真实数据范围或后续阶段；本轮仅做离线回归修复。 |
| 2. 留出测试隔离 | 符合 | 审计期间真实预留题及用户作答打开次数均为 0；测试夹具为代码内虚构内容。 |
| 3. 画像状态和来源 | 符合 | 画像文件打开及 SQLite 连接次数均为 0；使用的记录均由临时 SQLite 和虚构文本构造。 |
| 4. 不替用户决定 | 符合 | 核实问题只读取流程偏好；直接或混合代办测试均在调用前由本机处理。 |
| 5. 隐私 | 符合 | 未读取个人资料或作答、未查找密钥；文件、网络和 HTTP 审计计数均为 0。 |
| 6. 第三方许可 | 符合 | 未复用或新增第三方代码、模型包或数据集；未新增依赖。 |
| 7. 评测结果如实报告 | 符合 | 只报告实际单测、冒烟、dry-run 与审计汇总；未产生或声称有真人评测结果。 |
| 8. 固定目标不漂移 | 符合 | 本轮明确为前置修复，没有宣称实现自然交流、画像推断或真人相似度。 |

## 8. 已知问题与风险

- 只读核实并不自动意味着有足够依据。没有适用的完整流程偏好记录时，系统应继续本机答复资料不足且不调用点 4；本轮未放宽此门槛。
- 当前条件的精确适用记录优先于通用记录；同适用级别按检索分数及稳定字段打破平手，不依赖随机 ID。若记录内容和所有稳定字段完全相同，所选记录在这些字段上语义等价。
- 审计器覆盖 Python 文件打开、SQLite 连接、socket 和 `urllib` HTTP transport 事件，不是 Windows 内核级访问监控。本轮无真实外部服务调用。
- 固定项目目标仍未验证：本轮没有实现或评测自然语言生成、有依据的有限画像推断、本人相似度，也没有队友作答或评分。没有开始 GitHub 代码集成或阶段 D。
