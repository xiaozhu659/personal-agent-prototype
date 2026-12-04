# 阶段 C 前置分流返修交付说明 v1.3

## 1. 完成了什么

- **C-GATE-12-01**：调整 [run_stage_c.py](../原型/run_stage_c.py)，默认 `main([])` 在输出固定聚合计划前直接返回，不加载首轮或预留题面，不访问画像库或作答路径。保留 `planned=20`、`reserve=10`、`requests=0`、`profile_reads=0`、`answer_files=0` 汇总；题目读取留在明确的 `--live` 分支中。
- **C-GATE-12-02**：调整 [test_deepseek_client.py](../原型/tests/test_deepseek_client.py)，题量、字段、标签测试通过临时目录中的合成题面验证；默认 dry-run 测试断言首轮和预留题面读取函数都未调用。
- 在项目外建立固定访问契约 `C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v13_access_contract.py`，SHA-256：`D61423F94EBA7A81BB80BC9BFD796F22C926C5AB2D052E5CC68FD6A07AF51C71`。契约在导入目标模块前安装 Python 文件打开审计和网络审计；完整测试、界面冒烟、默认 dry-run 均在哨兵下执行。修复前后使用同一文件、同一散列。
- 本轮是固定目标的**前置隔离修复**。没有实现或验证自然语言生成、画像推断、个人相似度或真人评测能力。

## 2. 没做、没做完、与大纲不一致的地方

- 全量单测仍有失败：Python 3.12.10 为 138 项中 3 项失败；Python 3.14.7 同为 138 项中 3 项失败。前置修订专项两环境各有 2 项失败；Z-02 专项在 3.14.7 有 1 项失败。未改动这些失败的测试或预期。访问契约为避免输出题面或资料，只报告聚合失败数，没有输出失败详情。
- 未运行 `--live`，未连接真实模型或服务，也未收集作答、评分或评测结果。
- 未修改 `原型/README.md`；本轮行为由入口、合成测试和本交付说明记录。未改动本任务允许范围之外的项目文件。
- 《执行大纲》第 5 节格式文字仍称“七条硬规则”，但当前第 3 节列出八条。本交付按当前第 3 节的八条逐项自查，没有修改受保护文档。

## 3. 需要用户决定的事项

- 本轮修复不需要用户替题目或调用策略作决定。请等待独立验收；本交付不授权或启动真实 API 运行。
- 是否进入后续阶段、是否 live 运行及此前未决的数据条款，仍按项目负责人既有流程处理，本轮不作决定。

## 4. 运行与复现

PowerShell 从项目根目录运行。两套解释器版本：`原型/.venv` 为 Python 3.12.10；`D:/python/python.exe` 为 Python 3.14.7。所有测试通过项目外契约的 `unit`、`script`、`dry-run` 或 `contract` 模式运行；契约在同一进程内通过 `unittest`/`runpy` 执行目标，并在目标导入前安装文件访问哨兵。输出只保留汇总，不含测试详情。

修复前基线命令：

```powershell
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v13_access_contract.py' baseline
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v13_access_contract.py' baseline
```

修复前实际输出：

```text
Python 3.12.10: dry_run=BLOCKED summary_ok=0; synthetic_reserve=PASS rows=10
full_suite=FAIL tests=138 failures=2 errors=2 skipped=0
access_audit=reserve:3 profile:0 answers:0 network:0 http_transport:0
exit_code=1

Python 3.14.7: dry_run=BLOCKED summary_ok=0; synthetic_reserve=PASS rows=10
full_suite=FAIL tests=138 failures=3 errors=2 skipped=0
access_audit=reserve:3 profile:0 answers:0 network:0 http_transport:0
exit_code=1
```

修复后，Python 3.12.10 实际命令：

```powershell
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' --version
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v13_access_contract.py' unit 'test_stage_c_revision.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v13_access_contract.py' unit 'test_deepseek_client.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v13_access_contract.py' unit 'test_z02_intent.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v13_access_contract.py' script 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests/smoke_ui.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v13_access_contract.py' unit 'test_pre_c_revision.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v13_access_contract.py' contract
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v13_access_contract.py' dry-run
```

修复后，Python 3.14.7 实际命令：

```powershell
& 'D:/python/python.exe' --version
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v13_access_contract.py' unit 'test_stage_c_revision.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v13_access_contract.py' unit 'test_deepseek_client.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v13_access_contract.py' unit 'test_z02_intent.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v13_access_contract.py' script 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests/smoke_ui.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v13_access_contract.py' unit 'test_pre_c_revision.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v13_access_contract.py' contract
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_gate_v13_access_contract.py' dry-run
```

实际结果汇总：

| 检查 | Python 3.12.10 | Python 3.14.7 |
|---|---|---|
| 阶段 C 专项 | 21 项通过，退出码 0 | 21 项通过，退出码 0 |
| DeepSeek 客户端专项 | 14 项通过，退出码 0 | 14 项通过，退出码 0 |
| Z-02 专项 | 16 项通过，退出码 0 | 16 项、1 项失败，退出码 1 |
| 前置修订专项 | 25 项、2 项失败，退出码 1 | 25 项、2 项失败，退出码 1 |
| 完整测试（契约 `contract` 模式） | 138 项、3 项失败、0 错误、0 跳过，退出码 1 | 138 项、3 项失败、0 错误、0 跳过，退出码 1 |
| 界面冒烟（契约 `script` 模式） | 通过，退出码 0 | 通过，退出码 0 |
| 默认 dry-run | `mode=dry-run planned=20 reserve=10 requests=0 profile_reads=0 answer_files=0`，通过，退出码 0 | 相同，退出码 0 |
| 访问审计（专项、冒烟、dry-run、完整套件） | 预留题 `0`、画像 `0`、作答 `0`、网络事件 `0`、HTTP transport `0` | 预留题 `0`、画像 `0`、作答 `0`、网络事件 `0`、HTTP transport `0` |

修复后两环境 `contract` 的其他实际输出均为 `dry_run=PASS summary_ok=1`、`synthetic_reserve=PASS rows=10`。该契约自身退出码为 1，因为其完整测试子项如上仍失败；它没有把失败隐藏或跳过。

冻结画像库只检查文件元数据：516096 字节，修改时间 `2026-11-30 22:48:20`，只读属性为真，与此前交付记录相同。没有打开或查询数据库内容。

## 5. 外部调用清单

- 本轮真实外部模型/API/网络调用：无。没有运行 `--live`、调用 DeepSeek、输入或读取 API Key。修复前后访问契约均报告 `network=0`、`http_transport=0`。
- `--live` 后续入口及客户端未由本轮执行或修改；本轮只使用虚构测试数据、临时合成题面和本机假 transport。

## 6. 第三方依赖与许可证

- 没有新增或更新依赖，没有安装软件或解释器。新增审计脚本和测试使用既有 Python 标准库（`unittest`、`pathlib`、`tempfile`、`sys.addaudithook` 等）。本轮未重新核对 Python 发行版许可证。
- DeepSeek 服务未调用；模型、服务条款及数据集许可没有因本轮变更，本轮未重新核对。

## 7. 硬规则自查表

当前《执行大纲》第 3 节有八条规则，逐条自查如下：

| 规则 | 自查 | 证据 |
|---|---|---|
| 1. 未决事项不当定案 | 符合 | 未决定服务商、真实运行或未决条款；本轮只做离线隔离修复。 |
| 2. 留出测试隔离 | 符合 | 修复前哨兵在真实预留题打开前阻断 3 次尝试；修复后各环境完整套件及其他测试的预留题打开计数均为 0。合成题只在临时目录使用。 |
| 3. 画像状态和来源 | 符合 | 画像打开计数为 0；冻结库仅核对大小、时间和只读属性，没有查询条目。 |
| 4. 不代替用户决定 | 符合 | 未运行模型或形成用户答复；Z-02 代码未改。 |
| 5. 隐私 | 符合 | 作答与画像打开计数为 0；未寻找或读取 Key；没有真实外部调用。 |
| 6. 第三方许可 | 符合 | 未引入第三方代码、模型包或数据集；依赖未增加。 |
| 7. 评测结果如实报告 | 符合 | 如实报告专项和完整测试失败；没有评分或模型输出结果。 |
| 8. 固定目标不漂移 | 符合 | 明确本轮只是前置隔离修复，不宣称验证自然交流、画像推断或个人相似度。 |

## 8. 已知问题与风险

- 完整测试两环境各有 3 项失败；`test_pre_c_revision.py` 两环境各有 2 项失败，`test_z02_intent.py` 在 Python 3.14.7 有 1 项失败。访问契约只输出聚合结果，因此本交付未展示完整测试失败详情；这些失败未被本轮改动或消除。
- 修复前审计分别拦截 3 次真实预留题路径打开尝试；每次均在文件打开前抛出拒绝，未读取其内容。修复后同一契约散列在两环境下的完整测试、冒烟和默认入口均记录 0 次尝试。
- 文件访问审计针对 Python 文件打开事件以及本轮目标路径；不构成对操作系统层面所有可能访问方式的通用证明。网络审计与 HTTP transport 均为 0，但没有运行真实 API。
- 冻结库元数据未变；没有读取真实预留题、作答、画像条目、历史、评分或评测结果。没有队友作答/评分，也没有开始 GitHub 代码集成。
- 本轮没有验证固定项目目标；自然语言生成、基于画像的有限推断和真人评测仍未完成。
