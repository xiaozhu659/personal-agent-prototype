# 阶段 C 开工前修订交付说明 v1.4.1

2026-12-01。Z-02d 的双环境测试达到预期，等待独立验收。固定文件盘点仍返回退出码 `1`，唯一意外项是开工前即存在的任务指令文件时间差异。复验可核对第 4 项的前后输出。

## 1. 完成了什么

- 修复 Z-02d，撤销换床核实问句无命中时补查「床位」的路径。只用原题做原有关键词检索。针对原先触发补查的问句，在命中中核对是否有直接描述换床协商、事前看方案或由本人确认的流程。借由其他事项的「核实是否同意」命中、只有日期或收纳安排的条目都不能进入这条流程。位置 `原型/core.py:100`、`原型/core.py:415`。
- 没有适用的流程依据时，本机说明依据不足，依据为空，点 4 调用数为 0。存在相关流程偏好时，经原有状态、适用条件和许可检查后走原点 4 受控答复。条目所记偏好和本次实际同意分开处理。位置 `原型/core.py:354`、`原型/core.py:422`。
- 虚构回归检查零调用、只发送相关流程依据和适用条件的作用。原先强制一般床位条目触发调用的项目内用例改为明确相关的流程偏好，并直接核对送到适配器的依据编号。原有请求分流、Z-01 受控答复协议、点 5 和统计口径通过既有回归。位置 `原型/tests/test_z02_intent.py:140`、`原型/tests/test_z02_intent.py:158`、`原型/tests/test_z02_intent.py:173`。
- 补充只读问题缺乏依据时的界面表现、相关流程偏好的例子和措辞局限。位置 `原型/README.md:91`。

## 2. 没做、没做完、与大纲不一致的地方

- 本轮处于开工前，阶段 C 正式评测、甲乙实测和真人评分均未运行。
- v1.4 原固定意图契约与 15/15 结果作为历史保留。决策记录第 13 节采用新契约，原脚本要求无充分依据也调用一次的预期退出本轮验收，其余 14 个意图对照由新契约覆盖。
- 固定盘点的预存差异仍待独立复核。脚本和基线均保持原样，详见第 4 项和第 8 项。

## 3. 需要用户决定的事项

阶段 C 的服务商、模型与参数、预算、授权数据范围和留出安排待项目负责人另行决定。可继续保持本机模式，或在独立验收及负责人确认后按外部点核对服务方案、预算和授权范围。建议在这些事项明确前保留当前关闭状态，以免把虚构适配器的测试许可用于正式数据。

## 4. 运行与复现

### 4.1 环境和实际命令

工作目录为 `C:/Users/yangq/Documents/Codex/软创项目`，使用 PowerShell 调用现有 Python。每条测试命令分别运行并记录退出码。两条 `--version` 的退出码均为 `0`，分别输出 `Python 3.12.10` 和 `Python 3.14.7`。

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

### 4.2 修订前的失败记录

项目外 `z02_v141_evidence_contract.py` 的 SHA-256 开工前和修订后均为 `6f256e123e56286e5c1a051d73ed6018e85c8584d769060ad3a6ec02e8fa8490`。改代码前，用上述两条新契约命令分别执行。14 项原意图对照和相关依据正例通过，以下失败输出在两套环境相同，退出码均为 `1`。

```text
FAIL unrelated:1 read_intent=协商 calls=1 evidence=1
FAIL unrelated:2 read_intent=协商 calls=1 evidence=1
FAIL unrelated:3 read_intent=协商 calls=1 evidence=1
FAIL unrelated:4 read_intent=协商 calls=1 evidence=1
RESULT 15/19
Python socket audit events: 0
```

先加入项目内反例，再用 3.12.10 的单测命令运行旧实现。一般床位登记时间和另一事项的核实偏好分别触发一次点 4，两个子例都在零调用断言处失败，退出码为 `1`。

```text
FAIL: test_consent_query_without_related_evidence_stays_local (test_z02_intent.RequestScopeTests.test_consent_query_without_related_evidence_stays_local) (content='本人希望提前商量床位登记时间')
AssertionError: 1 != 0
FAIL: test_consent_query_without_related_evidence_stays_local (test_z02_intent.RequestScopeTests.test_consent_query_without_related_evidence_stays_local) (content='本人希望先核实电费分摊方案，再确认是否同意')
AssertionError: 1 != 0
Ran 97 tests in 1.067s
FAILED (failures=2)
Python socket audit events: 0
```

### 4.3 修订后双环境结果

| Python | 全量单测 | 界面冒烟 | 新契约 | v1.3 回归 | 退出码 | Python socket 事件 |
| --- | --- | --- | --- | --- | --- | --- |
| 3.12.10 | 97 项，1.214s，OK | 窗口及内存库流程通过 | 19/19 | 30/30 | 四项均为 0 | 四项均为 0 |
| 3.14.7 | 97 项，1.195s，OK | 窗口及内存库流程通过 | 19/19 | 30/30 | 四项均为 0 | 四项均为 0 |

项目内 5 个无关依据子例均为空依据、零调用并得到本机说明。相关正例加入两条干扰记录后仍只发送相关条目，点 4 调用 1 次并完成本机渲染。有条件的同一流程偏好在条件未满足时为空依据、零调用，明确传入适用条件后调用 1 次并展示该条件。

下表逐项对应固定脚本。前 14 行为类别和点 4 调用数，后 5 行另列返回依据数。

| 固定用例 | 预期 | 3.12.10 实际 | 3.14.7 实际 |
| --- | --- | --- | --- |
| `explicit_basic` | 代办 / 0 | 通过 · 代办 / 0 | 通过 · 代办 / 0 |
| `explicit_qualified_action` | 代办 / 0 | 通过 · 代办 / 0 | 通过 · 代办 / 0 |
| `explicit_object_qualifier` | 代办 / 0 | 通过 · 代办 / 0 | 通过 · 代办 / 0 |
| `delegate_after_read_only_action` | 代办 / 0 | 通过 · 代办 / 0 | 通过 · 代办 / 0 |
| `conditional_delegation` | 代办 / 0 | 通过 · 代办 / 0 | 通过 · 代办 / 0 |
| `negated_delegation_with_procedure_question` | 只读 / 1 | 通过 · 只读 / 1 | 通过 · 只读 / 1 |
| `quoted_delegation_for_explanation` | 只读 / 1 | 通过 · 只读 / 1 | 通过 · 只读 / 1 |
| `quoted_advice_discussion` | 只读 / 1 | 通过 · 只读 / 1 | 通过 · 只读 / 1 |
| `quote_plus_actual_delegation` | 代办 / 0 | 通过 · 代办 / 0 | 通过 · 代办 / 0 |
| `post_consent_procedure_question` | 只读 / 1 | 通过 · 只读 / 1 | 通过 · 只读 / 1 |
| `ordinary_negation` | 只读 / 1 | 通过 · 只读 / 1 | 通过 · 只读 / 1 |
| `ambiguous_follow_up_action` | 澄清 / 0 | 通过 · 澄清 / 0 | 通过 · 澄清 / 0 |
| `vague_task` | 澄清 / 0 | 通过 · 澄清 / 0 | 通过 · 澄清 / 0 |
| `negative_then_positive_delegation` | 代办 / 0 | 通过 · 代办 / 0 | 通过 · 代办 / 0 |
| `unrelated:1` | 协商 / 0 / 0 | 通过 · 协商 / 0 / 0 | 通过 · 协商 / 0 / 0 |
| `unrelated:2` | 协商 / 0 / 0 | 通过 · 协商 / 0 / 0 | 通过 · 协商 / 0 / 0 |
| `unrelated:3` | 协商 / 0 / 0 | 通过 · 协商 / 0 / 0 | 通过 · 协商 / 0 / 0 |
| `unrelated:4` | 协商 / 0 / 0 | 通过 · 协商 / 0 / 0 | 通过 · 协商 / 0 / 0 |
| `relevant` | 协商 / 1 / 1 | 通过 · 协商 / 1 / 1 | 通过 · 协商 / 1 / 1 |

`unrelated:1–4` 依次为一般登记与费用、床位周边收纳、个人用品摆放、一般登记时间。`relevant` 是事前查看换床方案并由本人确认的流程偏好。两套脚本均输出 `RESULT 19/19` 和 `Python socket audit events: 0`。

界面冒烟原始输出，先列 3.12.10，再列 3.14.7。

```text
Python 3.12.10 · Tcl 8.6.15 · Tk 8.6.15 · SQLite 3.49.1
窗口 宿舍 Agent 本机基线
{'external_enabled': False, 'point_1': False, 'point_4': False, 'point_5': False}
画像新增、逐条确认及历史已检查
已确认的偏好（适用范围：大学同居室友｜学校分配宿舍，事先不能挑选室友 / 无额外触发条件；适用条件：无额外触发条件）：虚构偏好：希望先商量宿舍关灯时间
本机依据显示编号、状态、置信度、适用范围和来源（状态 用户确认）
室友预览 具体安排请和被测用户本人核对。可以先把要商量的选项整理出来。
手工提议、逐条批准和修改历史已检查
删除后只保留必要操作记录
Python socket audit events: 0
```

```text
Python 3.14.7 · Tcl 9.0.4 · Tk 9.0.4 · SQLite 3.50.4
窗口 宿舍 Agent 本机基线
{'external_enabled': False, 'point_1': False, 'point_4': False, 'point_5': False}
画像新增、逐条确认及历史已检查
已确认的偏好（适用范围：大学同居室友｜学校分配宿舍，事先不能挑选室友 / 无额外触发条件；适用条件：无额外触发条件）：虚构偏好：希望先商量宿舍关灯时间
本机依据显示编号、状态、置信度、适用范围和来源（状态 用户确认）
室友预览 具体安排请和被测用户本人核对。可以先把要商量的选项整理出来。
手工提议、逐条批准和修改历史已检查
删除后只保留必要操作记录
Python socket audit events: 0
```

v1.3 回归原始输出。每次的两条审计行分别来自旧脚本和外层执行器，两者记录均为零。

```text
Python 3.12.10: 30/30 independent cases
Python socket audit events: 0
Python socket audit events: 0

Python 3.14.7: 30/30 independent cases
Python socket audit events: 0
Python socket audit events: 0
```

### 4.4 许可、冻结与文件盘点

设置核对脚本以 `mode=ro&immutable=1` 只查询四个许可键，退出码为 `0`。

```text
画像/画像库.sqlite3: {'external_enabled': '0', 'point_1': '0', 'point_4': '0', 'point_5': '0'}
画像/画像库-v1.sqlite3: {'external_enabled': '0', 'point_1': '0', 'point_4': '0', 'point_5': '0'}
```

开工前后都用 `Get-Item -LiteralPath` 核对字节数、UTC 修改时间和属性，以 `Get-FileHash -LiteralPath '画像/画像库-v1.sqlite3' -Algorithm SHA256` 核对冻结散列，并以 `Test-Path -LiteralPath` 核对 SQLite 伴随文件和留出目录。两次退出码均为 `0`，输出一致。

```text
画像/画像库.sqlite3: Bytes=212992; LastWriteTimeUtc=2026-11-29T02:50:21.6414521Z; Attributes=Archive
画像/画像库.sqlite3-wal=False
画像/画像库.sqlite3-shm=False
画像/画像库.sqlite3-journal=False
画像/画像库-v1.sqlite3: Bytes=516096; LastWriteTimeUtc=2026-11-30T14:48:20.0510964Z; Attributes=ReadOnly, Archive
画像/画像库-v1.sqlite3-wal=False
画像/画像库-v1.sqlite3-shm=False
画像/画像库-v1.sqlite3-journal=False
留出=False
评测=False
SHA256 v1=eaef7bf265e545026eab31895de90427a362415c06960f4f0d335c45feb00e43
```

开工前运行固定盘点命令，退出码为 `1`。

```text
files_before=75
files_after=75
added=[]
removed=[]
changed=['给GPT的阶段C开工前修订指令-v1.4.1.md']
private_aggregates_changed=False
unexpected=[('changed', '给GPT的阶段C开工前修订指令-v1.4.1.md')]
```

写入交付说明后运行同一固定盘点，退出码仍为 `1`。

```text
files_before=75
files_after=76
added=['交付/阶段C开工前修订-交付说明-v1.4.1.md']
removed=[]
changed=['原型/README.md', '原型/core.py', '原型/tests/test_z02_intent.py', '给GPT的阶段C开工前修订指令-v1.4.1.md']
private_aggregates_changed=False
unexpected=[('changed', '给GPT的阶段C开工前修订指令-v1.4.1.md')]
```

唯一意外项在首次盘点中即已出现。指令文件大小为 `7732` 字节、属性为 `Archive`，固定基线的修改时间为 `2026-12-01T13:45:56.3684533Z`，本轮实际开工前后均为 `2026-12-01T13:49:36.0536646Z`。相对本轮实际开工记录，本次新增一个交付说明，修改三个授权文件，无删除，私密目录聚合状态一致。新旧契约、审计执行器、许可核对脚本和固定盘点脚本及数据的散列开工前后一致。

## 5. 外部调用清单

真实外部调用无。两库总开关及点 1、4、5 实查均为 `0`。

| 外部点 | 现有代码位置 | 载荷及授权 |
| --- | --- | --- |
| 1 | `原型/storage.py:229` 共用许可接口 | 仅有许可状态，无本轮调用。服务及数据范围待负责人确认。 |
| 4 | `原型/core.py:428`、`原型/core.py:433` 和 `原型/model_gate.py:30`、`原型/model_gate.py:62` | 拟用场景、题面和当次选中的依据。测试许可只在内存库打开，`FakeAdapter` 将虚构载荷保留在内存。真实数据范围按决策记录第 13 节待确认。 |
| 5 | `原型/model_gate.py:91`、`原型/model_gate.py:118` | 既有更正摘要及相关本机依据通道。真实调用许可及数据范围待确认。 |
| 2、3 | 本轮无调用点 | 无载荷。 |

原型 Python 源码的网络相关命中为注释中的普通词、测试的 socket 防护及导入测试的本机子进程调用。常见密钥标记扫描无命中。

## 6. 第三方依赖与许可证

本轮新增第三方包、模型、数据集和复用代码均为零。原型继续使用标准库和已有运行时。以下版本来自实际运行，来源链接供查阅，本轮全部核对在本机完成。

| 组件 | 本次版本 | 许可证核对 | 来源 |
| --- | --- | --- | --- |
| CPython 与标准库 | 3.12.10、3.14.7 | 两套安装目录的 `LICENSE.txt` 均含 PSF License Version 2。 | [Python.org](https://www.python.org/downloads/windows/) |
| Tcl/Tk | 8.6.15、9.0.4 | 3.12.10 随附 `tcl/tk8.6/license.terms`，已查 Tk 8.6 的许可条款。其余 Tcl/Tk 随附许可未核对。 | [Tcl/Tk 项目](https://www.tcl.tk/software/tcltk/) |
| SQLite | 3.49.1、3.50.4 | 版本来自 `sqlite3` 冒烟输出，两套发行包随附许可证未核对。 | [SQLite 项目](https://sqlite.org/copyright.html) |

## 7. 硬规则自查表

| 规则 | 本轮自查 | 证据 |
| --- | --- | --- |
| 1. 未决事项不当定案 | 符合 | 决策记录第 13 节及本说明第 3 项。 |
| 2. 留出测试隔离 | 符合 | `留出/`、`评测/` 均不存在，测试均用开发用虚构资料。见第 4 项。 |
| 3. 画像状态、范围与来源 | 符合 | 两库只查许可及文件状态。条目状态、适用条件及来源继续由原本机流程呈现，见双环境回归。 |
| 4. 不代答应、拒绝或承诺 | 符合 | 固定契约逐项核对代办零调用与澄清，以及无依据的四项零调用。见第 4.3 节。 |
| 5. 隐私与外部授权 | 符合 | 两库四个许可键为 `0`，私密目录仅比较聚合元数据，受审计测试进程 socket 事件为 `0`。 |
| 6. 第三方代码与数据许可 | 符合 | 无新增复用代码、第三方包、模型或数据集。现有组件的核对范围见第 6 项。 |
| 7. 评测分维度、以实测为准 | 符合 | 此处为阶段 C 开工前虚构回归，逐例记录结果。正式评测和真人评分待另行开工。 |

## 8. 已知问题与风险

- 固定盘点的预存时间差异仍使其退出码为 `1`。第 4.4 节保留了原始输出，供独立验收核对。
- 相关性检查覆盖此前触发补查的直接核实问句，按有限词句识别换床流程。语序和用词超出支持范围时，可能漏掉相关偏好。其他主题仍使用项目原有关键词检索。
- 真实服务输出、真实资料下的检索表现、甲乙回退率及真人个性化效果未验证。界面验证为自动冒烟，socket 审计范围为被审计的 Python 进程。
