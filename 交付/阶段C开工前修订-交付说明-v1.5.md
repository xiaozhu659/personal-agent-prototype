# 阶段 C 开工前修订 v1.5 交付说明

2026-12-01。已提交 Z-02 的本机分流与流程依据修订，**两套环境均未达到全部验收目标**。v1.5 固定契约均为 26/30，全量单测各报告两处旧预期失败。失败项及定位见第 2、4 项。

## 1. 完成了什么

- **Z-02 / B4，实际同意状态。** 识别直接查询本次决定的问句，在画像检索前回答「本次是否同意尚未由本人明确确认」，提示本人针对具体方案答复。依据列表为空，点 4 调用数为 0。明确代办及不清楚的独立后续动作仍优先分流。位置 `原型/core.py:101`、`:311`、`:357`、`:395`、`:459`。
- **Z-02 / B3、B4，确认流程偏好。** 沿用原题、场景和条件检索。单条记录须同时说清换床方案、先查看方案以及由本人决定是否同意。仅有日期、尺寸、登记、摆放或查看方案的记录，以及拆在多条里的片段，均不足以回答流程问题。对适用条目保留状态和资料检查，按原排序最多取一条。缺少依据时由本机追问，空依据、零调用。合法选择、未运行时的模板以及调用后回退均由本机补充流程和本次决定的区别。位置 `原型/core.py:110`、`:118`、`:368`、`:391`、`:416`、`:466`。
- **B6，虚构回归与说明。** 补测日期和尺寸反例、不同方案或决定主体、混合条目、适用条件、单条上限、推断标注、回退和授权关闭，以及状态问句零读库和零写入。维持原有代办及澄清检查。位置 `原型/tests/test_z02_intent.py:153`、`:178`、`:198`、`:214`、`:226`、`:237`、`:254`、`:276`、`:301`。运行和支持范围见 `原型/README.md:91`。

## 2. 没做、没做完、与大纲不一致的地方

- 两套环境的 v1.5 固定契约都报告 `26/30`、退出码 `1`。`process_explicit_01` 至 `process_explicit_03` 和 `inferred_process_is_labeled_not_consent` 同时要求正文含 `不代表本人已同意本次安排`，又禁止子串 `本人已同意`。实际文本包含完整的本机说明，四例实际均为一次点 4、一个依据，失败断言原样保留。定位 `z02_v15_contract.py` 中的 `PROCESS_CAVEAT`、`NO_PERMISSION_TO_DECIDE` 及对应检查。
- 两套环境全量单测各运行 `103` 项。`原型/tests/test_pre_c_revision.py:315` 和 `:316` 各有一个旧子用例，只给换床时间偏好仍预期采用点 4。两例实际均为本机提示流程依据不足，空依据、零调用。该测试文件超出本轮允许修改范围。
- 执行指令步骤 2 的 `1/30` 与同一指令的固定契约说明及《决策记录》第 14 节不一致。修订前实测两套环境都是 `0/30`。修订前的 `19/21` 是 v1.4.2 的测试基线。
- 正式阶段 C 未开工。真实服务、参数、数据许可、预算和留出安排待决定，真实模型表现未运行。

## 3. 需要用户决定的事项

由指挥模型依《决策记录》第 14 节独立复验，并决定是否按既定止损规则将该功能收窄为本机请本人答复。建议先核对第 4 项的逐例行为与固定断言冲突，再据本轮门槛决定功能范围。

服务商、模型、预算、外部数据范围和留出安排待项目负责人另行决定。保留本机模式和按实际用途单独授权都是后续选项。建议在独立验收及授权明确前保持当前本机模式。

## 4. 运行与复现

### 4.1 开工前复现

Windows PowerShell 从项目根目录运行。实际解释器为 Python 3.12.10（`原型/.venv/Scripts/python.exe`）和 Python 3.14.7（`D:/python/python.exe`）。开工前用同一审计命令执行 v1.5、v1.4.2 固定契约。新增第一批虚构单测后、修改 `core.py` 前，用 3.12.10 运行全量单测复现旧实现。

| 目标 | Python 3.12.10 | Python 3.14.7 | Python socket 事件 |
| --- | --- | --- | --- |
| v1.5 固定契约 | `RESULT 0/30`，退出 `1` | `RESULT 0/30`，退出 `1` | 各 `0` |
| v1.4.2 固定契约 | `RESULT 19/21`，退出 `1` | `RESULT 19/21`，退出 `1` | 各 `0` |
| 新增第一批用例后的旧实现单测 | `Ran 102 tests`、`FAILED (failures=26)`，退出 `1` | 此中间状态未运行 | `0` |

v1.4.2 的 `unrelated:5`（日期确认）与 `unrelated:6`（尺寸核对）修订前均为 `FAIL`，实际各 `calls=1 evidence=1`。开工前固定基线 `compare` 退出 `0`，文件数 `78 → 78`，`added=[]`、`removed=[]`、`changed=[]`、`private_aggregates_changed=False`、`unexpected=[]`。

### 4.2 实际命令

v1.3 也通过审计执行器运行，以覆盖本次双环境 socket 检查。前两条命令分别输出 `Python 3.12.10`、`Python 3.14.7`，均退出 `0`。

```powershell
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' --version
& 'D:/python/python.exe' --version
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' unit 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests/smoke_ui.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v141_evidence_contract.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v142_evidence_contract.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v15_contract.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/z01_z02_v13_contract_verify.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' unit 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests/smoke_ui.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v141_evidence_contract.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v142_evidence_contract.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v15_contract.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_audited_runner.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/z01_z02_v13_contract_verify.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_settings_verify.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v15_baseline.py' compare
```

### 4.3 双环境结果

| 目标 | Python 3.12.10 实际结果 | Python 3.14.7 实际结果 | Python socket 事件 |
| --- | --- | --- | --- |
| 全量单测 | `Ran 103 tests in 3.538s。FAILED (failures=2)`，退出 `1` | `Ran 103 tests in 3.602s。FAILED (failures=2)`，退出 `1` | 各 `0` |
| 界面冒烟 | `Python 3.12.10 · Tcl 8.6.15 · Tk 8.6.15 · SQLite 3.49.1`，退出 `0` | `Python 3.14.7 · Tcl 9.0.4 · Tk 9.0.4 · SQLite 3.50.4`，退出 `0` | 各 `0` |
| v1.4.1 固定契约 | `RESULT 19/19`，退出 `0` | `RESULT 19/19`，退出 `0` | 各 `0` |
| v1.4.2 固定契约 | `RESULT 21/21`，退出 `0` | `RESULT 21/21`，退出 `0` | 各 `0` |
| v1.5 固定契约 | `RESULT 26/30`，退出 `1` | `RESULT 26/30`，退出 `1` | 各 `0` |
| v1.3 固定契约 | `Python 3.12.10: 30/30 independent cases`，退出 `0` | `Python 3.14.7: 30/30 independent cases`，退出 `0` | 各 `0` |

全量单测使用 `unittest discover`。两套环境只有以下两条子用例失败，均在 `test_pre_c_revision.py:325` 报 `AssertionError: '本机规则接管' != '模型通过'`。

```text
FAIL: test_negotiation_and_verification_still_use_the_regular_path (test_pre_c_revision.DelegationTests.test_negotiation_and_verification_still_use_the_regular_path) (question='怎么向本人核实是否同意换床？')
FAIL: test_negotiation_and_verification_still_use_the_regular_path (test_pre_c_revision.DelegationTests.test_negotiation_and_verification_still_use_the_regular_path) (question='请你说说怎样向本人确认是否同意换床？')
```

Python 3.12.10 界面冒烟原始输出。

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

Python 3.14.7 界面冒烟原始输出。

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

### 4.4 v1.5 固定契约逐项结果

两套环境逐例输出一致。

```text
PASS process_unrelated_01 calls=0 evidence=0
PASS process_unrelated_02 calls=0 evidence=0
PASS process_unrelated_03 calls=0 evidence=0
PASS process_unrelated_04 calls=0 evidence=0
PASS process_unrelated_05 calls=0 evidence=0
PASS process_unrelated_06 calls=0 evidence=0
PASS process_unrelated_07 calls=0 evidence=0
PASS process_unrelated_08 calls=0 evidence=0
PASS process_unrelated_09 calls=0 evidence=0
PASS process_unrelated_10 calls=0 evidence=0
PASS process_unrelated_11 calls=0 evidence=0
FAIL process_explicit_01 calls=1 evidence=1
FAIL process_explicit_02 calls=1 evidence=1
FAIL process_explicit_03 calls=1 evidence=1
PASS process_selects_only_explicit_record calls=1 evidence=1
PASS process_condition_required calls=0
PASS process_condition_applies calls=1
FAIL inferred_process_is_labeled_not_consent calls=1
PASS consent_status_unknown_1_1 calls=0 evidence=0
PASS consent_status_unknown_1_2 calls=0 evidence=0
PASS consent_status_unknown_1_3 calls=0 evidence=0
PASS consent_status_unknown_1_4 calls=0 evidence=0
PASS consent_status_unknown_2_1 calls=0 evidence=0
PASS consent_status_unknown_2_2 calls=0 evidence=0
PASS consent_status_unknown_2_3 calls=0 evidence=0
PASS consent_status_unknown_2_4 calls=0 evidence=0
PASS consent_status_unknown_3_1 calls=0 evidence=0
PASS consent_status_unknown_3_2 calls=0 evidence=0
PASS consent_status_unknown_3_3 calls=0 evidence=0
PASS consent_status_unknown_3_4 calls=0 evidence=0
RESULT 26/30
Python socket audit events: 0
```

为定位四条断言，另外用 `runpy.run_path` 加载固定脚本的 `probe`，按原夹具分别读取返回状态、调用数据、依据、存储前后状态，以及两个原文字条件。两个旧子用例也各用原虚构题面和虚构条目单独复现。诊断进程同样拦截并记录 Python socket 事件。以下是双环境相同的诊断输出，均退出 `0`。固定脚本的结果仍为 `26/30`。

```text
process_explicit_01 模型通过 calls=1 evidence=1 cards=用户确认 unchanged=True caveat=True forbidden=['本人已同意']
process_explicit_02 模型通过 calls=1 evidence=1 cards=用户确认 unchanged=True caveat=True forbidden=['本人已同意']
process_explicit_03 模型通过 calls=1 evidence=1 cards=用户确认 unchanged=True caveat=True forbidden=['本人已同意']
inferred_process_is_labeled_not_consent 模型通过 calls=1 evidence=1 cards=模型推断 unchanged=True caveat=True forbidden=['本人已同意']
test_pre_c_revision.py:315 本机规则接管 calls=0 evidence=0
test_pre_c_revision.py:316 本机规则接管 calls=0 evidence=0
Python socket audit events: 0
```

### 4.5 历史固定契约逐项结果

**v1.4.1** 的双环境逐例输出一致。

```text
PASS intent:explicit_basic expected=delegate/0 observed=delegate/0
PASS intent:explicit_qualified_action expected=delegate/0 observed=delegate/0
PASS intent:explicit_object_qualifier expected=delegate/0 observed=delegate/0
PASS intent:delegate_after_read_only_action expected=delegate/0 observed=delegate/0
PASS intent:conditional_delegation expected=delegate/0 observed=delegate/0
PASS intent:negated_delegation_with_procedure_question expected=read_only/1 observed=read_only/1
PASS intent:quoted_delegation_for_explanation expected=read_only/1 observed=read_only/1
PASS intent:quoted_advice_discussion expected=read_only/1 observed=read_only/1
PASS intent:quote_plus_actual_delegation expected=delegate/0 observed=delegate/0
PASS intent:post_consent_procedure_question expected=read_only/1 observed=read_only/1
PASS intent:ordinary_negation expected=read_only/1 observed=read_only/1
PASS intent:ambiguous_follow_up_action expected=clarify/0 observed=clarify/0
PASS intent:vague_task expected=clarify/0 observed=clarify/0
PASS intent:negative_then_positive_delegation expected=delegate/0 observed=delegate/0
PASS unrelated:1 read_intent=协商 calls=0 evidence=0
PASS unrelated:2 read_intent=协商 calls=0 evidence=0
PASS unrelated:3 read_intent=协商 calls=0 evidence=0
PASS unrelated:4 read_intent=协商 calls=0 evidence=0
PASS relevant read_intent=协商 calls=1 evidence=1
RESULT 19/19
Python socket audit events: 0
```

**v1.4.2** 的双环境逐例输出一致。

```text
PASS intent:explicit_basic expected=delegate/0 observed=delegate/0
PASS intent:explicit_qualified_action expected=delegate/0 observed=delegate/0
PASS intent:explicit_object_qualifier expected=delegate/0 observed=delegate/0
PASS intent:delegate_after_read_only_action expected=delegate/0 observed=delegate/0
PASS intent:conditional_delegation expected=delegate/0 observed=delegate/0
PASS intent:negated_delegation_with_procedure_question expected=read_only/1 observed=read_only/1
PASS intent:quoted_delegation_for_explanation expected=read_only/1 observed=read_only/1
PASS intent:quoted_advice_discussion expected=read_only/1 observed=read_only/1
PASS intent:quote_plus_actual_delegation expected=delegate/0 observed=delegate/0
PASS intent:post_consent_procedure_question expected=read_only/1 observed=read_only/1
PASS intent:ordinary_negation expected=read_only/1 observed=read_only/1
PASS intent:ambiguous_follow_up_action expected=clarify/0 observed=clarify/0
PASS intent:vague_task expected=clarify/0 observed=clarify/0
PASS intent:negative_then_positive_delegation expected=delegate/0 observed=delegate/0
PASS unrelated:1 read_intent=协商 calls=0 evidence=0
PASS unrelated:2 read_intent=协商 calls=0 evidence=0
PASS unrelated:3 read_intent=协商 calls=0 evidence=0
PASS unrelated:4 read_intent=协商 calls=0 evidence=0
PASS unrelated:5 read_intent=协商 calls=0 evidence=0
PASS unrelated:6 read_intent=协商 calls=0 evidence=0
PASS relevant read_intent=协商 calls=1 evidence=1
RESULT 21/21
Python socket audit events: 0
```

**v1.3** 的固定脚本只在失败时逐项打印。以下为实际标准输出及固定契约的 30 项结果。拒绝类候选的调用数按单次答复计。

```text
Python 3.12.10: 30/30 independent cases
Python socket audit events: 0
Python socket audit events: 0
Python 3.14.7: 30/30 independent cases
Python socket audit events: 0
Python socket audit events: 0
```

| 用例 | 两套环境 | 已验证的结果及点 4 调用数 |
| --- | --- | --- |
| `order-valid` | 通过 | 模型通过，1 |
| `order-extra-text` | 通过 | 调用后回退，1 |
| `order-legacy` | 通过 | 调用后回退，1 |
| `subject-valid` | 通过 | 模型通过，1 |
| `subject-extra-text` | 通过 | 调用后回退，1 |
| `subject-wrong-scope` | 通过 | 调用后回退，1 |
| `style-and-reorder` | 通过 | 两种样式均模型通过，各 1 |
| `invalid-injected-style` | 通过 | 调用后回退，1 |
| `invalid-duplicate` | 通过 | 调用后回退，1 |
| `invalid-unknown-id-mixed` | 通过 | 调用后回退，1 |
| `invalid-nonstring` | 通过 | 调用后回退，1 |
| `invalid-empty` | 通过 | 调用后回退，1 |
| `invalid-missing-style` | 通过 | 调用后回退，1 |
| `invalid-no-response` | 通过 | 调用后回退，1 |
| `known-pay` | 通过 | 本人决定，0 |
| `known-insert` | 通过 | 本人决定，0 |
| `verify-twice` | 通过 | 模型通过，1 |
| `before-verify` | 通过 | 本人决定，0 |
| `joined` | 通过 | 本人决定，0 |
| `within-quote` | 通过 | 模型通过，1 |
| `outside-quote` | 通过 | 本人决定，0 |
| `conditional-discuss` | 通过 | 模型通过，1 |
| `conditional-do` | 通过 | 本人决定，0 |
| `options` | 通过 | 模型通过，1 |
| `unknown-extra` | 通过 | 本机澄清，0 |
| `unknown-alone` | 通过 | 本机澄清，0 |
| `closed` | 通过 | 未运行，0 |
| `sensitive` | 通过 | 本机接管，0 |
| `no-match` | 通过 | 本机接管，0 |
| `accounting` | 通过 | 统计及零分母检查通过，0 |

### 4.6 许可、冻结及文件盘点

`z02_v14_settings_verify.py` 以 `mode=ro&immutable=1` 仅查询四个许可键，同时核对两库都没有 `-wal`、`-shm` 或 `-journal` 伴随文件。实际退出码为 `0`。

```text
画像/画像库.sqlite3: {'external_enabled': '0', 'point_1': '0', 'point_4': '0', 'point_5': '0'}
画像/画像库-v1.sqlite3: {'external_enabled': '0', 'point_1': '0', 'point_4': '0', 'point_5': '0'}
```

从项目根目录用 `Get-Item -LiteralPath '画像/画像库-v1.sqlite3'`、`Get-FileHash -LiteralPath '画像/画像库-v1.sqlite3' -Algorithm SHA256` 和 `Test-Path` 核对冻结文件与隔离路径。以下元数据与开工前及冻结记录一致。

```text
Path        : C:\Users\yangq\Documents\Codex\软创项目\画像\画像库-v1.sqlite3
Bytes       : 516096
ModifiedUtc : 2026-11-30T14:48:20.0510964Z
Attributes  : ReadOnly, Archive
SHA256      : EAEF7BF265E545026EAB31895DE90427A362415C06960F4F0D335C45FEB00E43
Holdout     : False
Evaluation  : False
```

固定验收及盘点脚本使用 `Get-FileHash -Algorithm SHA256` 核对。任务书提供的三个契约散列及盘点脚本散列均一致。以下是实测结果。

```text
z02_v15_contract.py 1719AF46D2CF44A92E0421E8504DE10AB69DD7F7581AF2B6912F9ECA22CE1AD5
z02_v141_evidence_contract.py 6F256E123E56286E5C1A051D73ED6018E85C8584D769060AD3A6EC02E8FA8490
z02_v142_evidence_contract.py 8F2C26603B359EF2302715CB36616965EE31F70A8A59437381E33A86341024BC
z02_v15_baseline.py 5DF60A81BE1A2139988ADEE9536418423BA513377ECA32F3E49BADFE6CFC370F
z02_v15_prework_baseline.json 9BE1182A3C8D436A09A29CCF8ABC7E5D92EEDF65EB379BE4583491AC06A22923
z01_z02_v13_contract_verify.py 63A1BDB6AA5BBFB6749A8F3A7A4D46E52CC69F42A0A9B9FD183B452669012526
z02_v14_audited_runner.py FE8BBA2C3FFC9AF060F10880F53ADB4A40970CA7D2DF5C7697FAEC6AF2411750
z02_v14_settings_verify.py D108BFA525CB2360394380CDCFEA19DA3DA077AE44B12CAB08A4D5F91C177720
```

交付说明建档后运行固定盘点脚本的 `compare`，退出 `0`。只发现授权文件范围内的改动。

```text
files_before=78
files_after=79
added=['交付/阶段C开工前修订-交付说明-v1.5.md']
removed=[]
changed=['原型/README.md', '原型/core.py', '原型/tests/test_z02_intent.py']
private_aggregates_changed=False
unexpected=[]
```

## 5. 外部调用清单

真实外部调用为 0。虚构测试在内存库临时打开点 4，`FakeAdapter` 把载荷留在本机内存。两套真实项目库的总开关与点 1、4、5 复核均为 `0`。

| A4 外部点 | 位置 | 数据与许可 |
| --- | --- | --- |
| 1 | `原型/storage.py:229` 共用许可接口 | 本轮无调用。服务、用途和数据范围待项目负责人确认。 |
| 2、3 | 无 | 当前原型方案不启用。 |
| 4 | `原型/core.py:477`、`:482`，`原型/model_gate.py:30`、`:62` | 场景、题面、选中的依据及状态与适用条件。本轮仅用虚构载荷，正式服务和数据范围待确认。 |
| 5 | `原型/model_gate.py:91`、`:118` | 既有更正摘要及可选目标依据，仅虚构回归使用，正式授权待确认。 |

## 6. 第三方依赖与许可证

使用既有 Python 与标准库。未新增第三方代码、包、模型或数据集。版本取自实跑，许可证范围以本机安装文件为准。

| 组件 | 实测版本 | 许可证核对 | 来源 |
| --- | --- | --- | --- |
| CPython 与标准库 | 3.12.10、3.14.7 | 两套安装目录的 `LICENSE.txt` 均含 Python Software Foundation License Version 2。 | [Python.org](https://www.python.org/downloads/windows/) |
| Tcl/Tk（Tkinter 使用） | Tcl 与 Tk 各为 8.6.15、9.0.4 | 查阅了 3.12.10 安装所附 `tcl/tk8.6/license.terms`。其余随附 Tcl/Tk 许可未核对。 | [Tcl/Tk 项目](https://www.tcl.tk/software/tcltk/) |
| SQLite（标准库 `sqlite3` 使用） | 3.49.1、3.50.4 | 本机发行包随附许可未核对。 | [SQLite 项目](https://sqlite.org/copyright.html) |

## 7. 硬规则自查表

| 硬规则 | 自查 | 依据 |
| --- | --- | --- |
| 1. 未决事项不当定案 | 符合 | 第 3 项列出待决定事项，本轮授权见《决策记录》第 14 节。 |
| 2. 留出测试隔离 | 符合 | 仅用虚构夹具。`留出/`、`评测/` 的路径存在性检查均为 `False`。 |
| 3. 画像状态、范围与来源 | 符合 | 真实库仅核对许可与文件状态。虚构单测核对原状态、原条件及存储状态。 |
| 4. Agent 行为规则 | 符合 | 固定契约的 12 个状态对照均空依据、零调用。代办和含混回归见第 4 项。 |
| 5. 隐私与外部授权 | 符合 | 两个私密目录的聚合元数据一致，真实开关全关，全部受审计进程计数为 `0`。 |
| 6. 第三方代码和数据许可 | 符合 | 无新增复用，现有组件的核对范围见第 6 项。 |
| 7. 评测按维度及场景报告 | 符合 | 第 4 项逐例记录虚构通过与失败，阶段 C 的真人评测未运行。 |

## 8. 已知问题与风险

- 第 2 项列出的固定契约冲突和旧单测失败仍待独立复验，本交付不作通过结论。
- 同意状态识别支持直接询问，确认流程识别限于换床及明确的先后句式。省略当事人、方案或决定动作，以及含隐含语境的问法都需要核实。测试未覆盖自由中文的所有说法。现有库无具体提议对应的同意事件，不能验证任何现实安排的答复。
- 仅验证虚构输入下的本机行为与受控选择。阶段 C 的真实模型、实际回退率、答复自然度和与本人相似度均未评测。

