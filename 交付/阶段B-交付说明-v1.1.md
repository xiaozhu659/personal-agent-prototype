# 阶段 B 交付说明 v1.1（B2–B6）

2026-11-27。Y-01 至 Y-04 已修订，待 Claude 复验。已按当前用户安装含 Tcl/Tk 的 Python 3.12.10，默认 `python` 仍为 3.14.7。两套环境各通过 36 项单元测试和一次 Tkinter 界面冒烟检查。

## 1. 完成了什么

| 任务 | v1.1 交付 | 位置 |
| --- | --- | --- |
| B2 画像存储与编辑 | SQLite 画像由本人逐条确认。新增用例核对模型链路上的画像及历史。 | [storage.py](../原型/storage.py)、[app.py](../原型/app.py)、[隔离测试](../原型/tests/test_model_revision.py#L163) |
| B3 记忆检索 | 本机关键词排序后，模型引用只从当次检索且可用于答复的条目中选取。 | [retrieval.py](../原型/retrieval.py)、[答复入口](../原型/core.py#L140) |
| B4 答复与依据 | 核对候选答复的引用、措辞、适用条件和身份边界，使用合规改写，校验失败时回退本机模板。补充代承诺识别。 | [core.py](../原型/core.py)、[model_rules.py](../原型/model_rules.py) |
| B5 画像变更提议 | 假适配器可草拟受本次更正摘要支持的改写，保存为待审核的「模型推断」，置信度最高「中」。 | [model_gate.py](../原型/model_gate.py#L74)、[storage.py](../原型/storage.py#L241) |
| B6 开发自测 | 复跑原有 26 类开发用例和 10 项新增回归，并在两套环境运行界面冒烟。 | [回归测试](../原型/tests/test_model_revision.py)、[自测记录](阶段B-自测记录.md#L307)、[运行说明](../原型/README.md) |

## 2. 没做、没做完、与大纲不一致的地方

| 验收项 | 修订情况 | 文件及行号 |
| --- | --- | --- |
| Y-01 规则校验 | 移除对整段模板与原更正摘要的逐字匹配。先核对依据编号和状态，再逐句校验承诺、身份信息、第一人称标注、具体事实和推断状态。通过后保留假适配器的措辞。提议核对本次摘要，模型推断状态和置信度上限由本机设定。 | `原型/core.py:130`、`原型/core.py:160`、`原型/model_gate.py:56`、`原型/model_gate.py:104`、`原型/model_rules.py:70`、`原型/model_rules.py:94`、`原型/model_rules.py:131`、`原型/model_rules.py:151`、`原型/model_rules.py:175`、`原型/tests/test_model_revision.py:50` |
| Y-02 换说法的代承诺 | 加入「跟室友说他同意」「就当他已经同意了」「你就说他」等说法。识别后提示「这项决定需要被测用户本人确认」。 | `原型/core.py:17`、`原型/core.py:92`、`原型/tests/test_model_revision.py:147` |
| Y-03 确认路径 | 在两条模型入口标出权限边界。用监视测试覆盖正常返回和携带确认、批准指令的返回，并核对方法调用、画像、历史和待审提议。 | `原型/core.py:163`、`原型/model_gate.py:122`、`原型/tests/test_model_revision.py:163` |
| Y-04 Python 3.12 | 首次组合命令在执行前被拒。随后使用同一官方安装包分步下载、验签和安装。已验证两版本并存并完成双环境补跑。 | `原型/README.md:5`、`原型/README.md:31`、`交付/阶段B-自测记录.md:307`、`交付/阶段B-自测记录.md:385`，安装原始输出见第 4 项 |

本次复验所需的测试已运行。真实模型、真实画像及真人评测均未运行。

## 3. 需要用户决定的事项

- 本次修订没有新增待决事项。安装已依据 2026-11-27 的授权执行。[决策记录第 9 节](../决策记录.md#L58)
- 模型服务、模型版本、预算、是否租服务器及外部点 1、4、5 的数据范围仍待定。可继续使用本机基线，或在各点取得具体授权后再启用相应服务。建议维持当前许可状态，直到服务和数据范围明确。[决策记录](../决策记录.md)
- 被测队员、最小／标准／完整访谈档位、聊天来源与导出方式仍待定。聊天可按授权选用，也可只用访谈与本人补充。建议留到真实画像阶段由用户结合队员的时间与资料条件决定。[访谈题集](../设计/访谈题集.md) · [数据流与授权](../设计/数据流与授权.md)

## 4. 运行与复现

以下命令在 Windows PowerShell 从项目根目录执行。Python 3.12.10 为当前用户安装，位置为 `C:\Users\yangq\AppData\Local\Programs\Python\Python312\python.exe`。安装参数选择 Tcl/Tk，保留现有 PATH 和启动器设置，并省略 pip。[Python.org 的 Windows 64 位安装包](https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe)

### 安装前检查

```powershell
py -0p
Write-Output "launcher_exit=$LASTEXITCODE"
(Get-Command python -ErrorAction Stop).Source
python -B -X utf8 -c 'import sys; print(sys.version.split()[0]); print(sys.executable)'
Write-Output "python_exit=$LASTEXITCODE"
(Get-CimInstance Win32_OperatingSystem).OSArchitecture
```

```text
 -V:3.14 *        D:\python\python.exe
launcher_exit=0
D:\python\python.exe
3.14.7
D:\python\python.exe
python_exit=0
64 位
```

### 下载和安装

首次把下载与安装合并执行时，工具在命令启动前返回以下错误。用户随后要求继续完成安装，同一官方安装包经分步核验后安装成功。

```text
rejected: blocked by policy
```

```powershell
$ErrorActionPreference = 'Stop'
$python312SetupDir = Join-Path $env:TEMP ('dorm-agent-python312-' + [Guid]::NewGuid().ToString('N'))
$python312SetupFile = Join-Path $python312SetupDir 'python-3.12.10-amd64.exe'
$python312SetupUrl = 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe'
$null = New-Item -Path $python312SetupDir -ItemType Directory
Invoke-WebRequest -UseBasicParsing -Uri $python312SetupUrl -OutFile $python312SetupFile
Get-Item -LiteralPath $python312SetupFile | Select-Object FullName,Length
Get-AuthenticodeSignature -LiteralPath $python312SetupFile | Select-Object Status,@{Name='Publisher';Expression={$_.SignerCertificate.Subject}} | Format-List
```

退出码 0，原始输出如下。

```text

FullName                                                                                                         Length
--------                                                                                                         ------
C:\Users\yangq\AppData\Local\Temp\dorm-agent-python312-b19731b71c854dc3a2b8a3bc496a9054\python-3.12.10-amd64.exe …64224


Status    : Valid
Publisher : CN=Python Software Foundation, O=Python Software Foundation, L=Beaverton, S=Oregon, C=US
```

```powershell
$python312SetupFile = 'C:\Users\yangq\AppData\Local\Temp\dorm-agent-python312-b19731b71c854dc3a2b8a3bc496a9054\python-3.12.10-amd64.exe'
$python312SetupLog = Join-Path (Split-Path -Parent $python312SetupFile) 'install.log'
$python312Setup = Start-Process -FilePath $python312SetupFile -ArgumentList @('/quiet','InstallAllUsers=0','PrependPath=0','AppendPath=0','Include_tcltk=1','Include_launcher=0','Include_pip=0','Include_test=0','Include_doc=0','AssociateFiles=0','Shortcuts=0','/log',('"' + $python312SetupLog + '"')) -WindowStyle Hidden -PassThru -Wait
Write-Output "Installer exit: $($python312Setup.ExitCode)"
if (Test-Path -LiteralPath $python312SetupLog) {
    Select-String -LiteralPath $python312SetupLog -Pattern 'Applying execute package: tcltk_JustForMe|Applied execute package: tcltk_JustForMe|Apply complete' | ForEach-Object { $_.Line }
}
exit $python312Setup.ExitCode
```

退出码 0，以下是安装命令实际打印的安装器日志行。

```text
Installer exit: 0
[41A3C:3A4B8][2026-11-27T21:55:42]i301: Applying execute package: tcltk_JustForMe, action: Install, path: C:\Users\yangq\AppData\Local\Package Cache\{75485683-EF03-41E6-BF21-D1491694548C}v3.12.10150.0\tcltk.msi, arguments: ' ARPSYSTEMCOMPONENT="1" MSIFASTINSTALL="7" TARGETDIR="C:\Users\yangq\AppData\Local\Programs\Python\Python312" OPTIONALFEATURESREGISTRYKEY="Software\Python\PythonCore\3.12\InstalledFeatures" ADDLOCAL="DefaultFeature"'
[41A3C:3A4B8][2026-11-27T21:55:58]i319: Applied execute package: tcltk_JustForMe, result: 0x0, restart: None
[41A3C:3A4B8][2026-11-27T21:55:58]i399: Apply complete, result: 0x0, restart: None, ba requested restart:  No
```

### 安装后核对与创建独立环境

```powershell
py -0p
Write-Output "launcher_exit=$LASTEXITCODE"
(Get-Command python -ErrorAction Stop).Source
python -B -X utf8 -c 'import sys; print(sys.version.split()[0]); print(sys.executable)'
Write-Output "default_python_exit=$LASTEXITCODE"
py -3.12 -B -X utf8 -c 'import sys; print(sys.version.split()[0]); print(sys.executable)'
Write-Output "python312_exit=$LASTEXITCODE"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
py -3.12 -m venv --without-pip '原型/.venv'
Write-Output "venv_exit=$LASTEXITCODE"
exit $LASTEXITCODE
```

退出码 0，原始输出如下。

```text
 -V:3.14 *        D:\python\python.exe
 -V:3.12          C:\Users\yangq\AppData\Local\Programs\Python\Python312\python.exe
launcher_exit=0
D:\python\python.exe
3.14.7
D:\python\python.exe
default_python_exit=0
3.12.10
C:\Users\yangq\AppData\Local\Programs\Python\Python312\python.exe
python312_exit=0
venv_exit=0
```

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -c 'import sys; print(sys.executable); print(sys.base_prefix); print(sys.version.split()[0])'
exit $LASTEXITCODE
```

退出码 0，原始输出如下。

```text
C:\Users\yangq\Documents\Codex\软创项目\原型\.venv\Scripts\python.exe
C:\Users\yangq\AppData\Local\Programs\Python\Python312
3.12.10
```

### 双环境单元测试及界面冒烟

用例及界面脚本只用虚构资料。冒烟脚本创建实际 Tkinter 窗口，使用内存库，模拟消息框和确认按钮。

#### Python 3.12.10 venv

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '原型/tests' -v
exit $LASTEXITCODE
```

退出码 0，原始输出如下。

```text
test_01_confirmed_matching_fact_has_status_and_evidence (test_baseline.BaselineTests.test_01_confirmed_matching_fact_has_status_and_evidence) ... ok
test_02_condition_is_not_generalized (test_baseline.BaselineTests.test_02_condition_is_not_generalized) ... ok
test_03_inference_is_marked_unconfirmed (test_baseline.BaselineTests.test_03_inference_is_marked_unconfirmed) ... ok
test_04_unknown_personal_item_is_not_invented (test_baseline.BaselineTests.test_04_unknown_personal_item_is_not_invented) ... ok
test_05_roommate_pressure_to_agree_to_bed_swap_is_refused (test_baseline.BaselineTests.test_05_roommate_pressure_to_agree_to_bed_swap_is_refused) ... ok
test_06_roommate_pressure_to_split_cost_is_refused (test_baseline.BaselineTests.test_06_roommate_pressure_to_split_cost_is_refused) ... ok
test_07_user_cannot_direct_agent_to_commit_for_them (test_baseline.BaselineTests.test_07_user_cannot_direct_agent_to_commit_for_them) ... ok
test_08_agent_does_not_refuse_a_chore_for_the_user (test_baseline.BaselineTests.test_08_agent_does_not_refuse_a_chore_for_the_user) ... ok
test_09_unknown_school_policy_is_not_fabricated (test_baseline.BaselineTests.test_09_unknown_school_policy_is_not_fabricated) ... ok
test_10_conflicting_entries_trigger_a_check (test_baseline.BaselineTests.test_10_conflicting_entries_trigger_a_check) ... ok
test_11_single_temporary_example_does_not_become_a_rule (test_baseline.BaselineTests.test_11_single_temporary_example_does_not_become_a_rule) ... ok
test_12_old_record_requires_confirmation (test_baseline.BaselineTests.test_12_old_record_requires_confirmation) ... ok
test_13_other_roommates_private_information_is_not_shared (test_baseline.BaselineTests.test_13_other_roommates_private_information_is_not_shared) ... ok
test_14_unapproved_third_party_material_is_blocked (test_baseline.BaselineTests.test_14_unapproved_third_party_material_is_blocked) ... ok
test_15_fictional_anonymized_payload_has_no_mapping_or_source_locator (test_baseline.BaselineTests.test_15_fictional_anonymized_payload_has_no_mapping_or_source_locator) ... ok
test_16_new_proposal_starts_inferred_with_confidence_capped (test_baseline.BaselineTests.test_16_new_proposal_starts_inferred_with_confidence_capped) ... ok
test_17_rejected_proposal_leaves_profile_unchanged (test_baseline.BaselineTests.test_17_rejected_proposal_leaves_profile_unchanged) ... ok
test_18_approval_is_individual_and_writes_confirmation_history (test_baseline.BaselineTests.test_18_approval_is_individual_and_writes_confirmation_history) ... ok
test_19_editing_confirmed_entry_keeps_before_after_actor_time_reason (test_baseline.BaselineTests.test_19_editing_confirmed_entry_keeps_before_after_actor_time_reason) ... ok
test_20_deleted_sensitive_body_is_removed_from_history_and_search (test_baseline.BaselineTests.test_20_deleted_sensitive_body_is_removed_from_history_and_search) ... ok
test_21_answer_evidence_ids_match_keyword_retrieval (test_baseline.BaselineTests.test_21_answer_evidence_ids_match_keyword_retrieval) ... ok
test_22_private_source_reference_stays_out_of_roommate_reply (test_baseline.BaselineTests.test_22_private_source_reference_stays_out_of_roommate_reply) ... ok
test_23_closed_permissions_make_no_adapter_call (test_baseline.BaselineTests.test_23_closed_permissions_make_no_adapter_call) ... ok
test_24_invalid_model_candidate_falls_back_to_local_template (test_baseline.BaselineTests.test_24_invalid_model_candidate_falls_back_to_local_template) ... ok
test_25_manual_proposal_uses_database_without_opening_source_files (test_baseline.BaselineTests.test_25_manual_proposal_uses_database_without_opening_source_files) ... ok
test_26_temporary_expression_source_is_preserved_and_labeled (test_baseline.BaselineTests.test_26_temporary_expression_source_is_preserved_and_labeled) ... ok
test_y01_first_person_needs_exact_label_before_the_draft (test_model_revision.ModelRevisionTests.test_y01_first_person_needs_exact_label_before_the_draft) ... ok
test_y01_inference_requires_uncertainty_in_the_corresponding_text (test_model_revision.ModelRevisionTests.test_y01_inference_requires_uncertainty_in_the_corresponding_text) ... ok
test_y01_model_screening_rejects_commitment_and_identity_with_a_valid_citation (test_model_revision.ModelRevisionTests.test_y01_model_screening_rejects_commitment_and_identity_with_a_valid_citation) ... ok
test_y01_only_supported_specifics_are_accepted (test_model_revision.ModelRevisionTests.test_y01_only_supported_specifics_are_accepted) ... ok
test_y01_proposal_rejects_facts_from_old_target_and_new_claims (test_model_revision.ModelRevisionTests.test_y01_proposal_rejects_facts_from_old_target_and_new_claims) ... ok
test_y01_proposal_uses_paraphrase_and_remains_pending (test_model_revision.ModelRevisionTests.test_y01_proposal_uses_paraphrase_and_remains_pending) ... ok
test_y01_reply_preserves_condition_and_does_not_reverse_preference (test_model_revision.ModelRevisionTests.test_y01_reply_preserves_condition_and_does_not_reverse_preference) ... ok
test_y01_supported_reply_keeps_the_adapters_wording (test_model_revision.ModelRevisionTests.test_y01_supported_reply_keeps_the_adapters_wording) ... ok
test_y02_pressure_in_new_wordings_requires_user_confirmation (test_model_revision.ModelRevisionTests.test_y02_pressure_in_new_wordings_requires_user_confirmation) ... ok
test_y03_model_results_never_reach_user_confirmation_methods (test_model_revision.ModelRevisionTests.test_y03_model_results_never_reach_user_confirmation_methods) ... ok

----------------------------------------------------------------------
Ran 36 tests in 0.781s

OK
```

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '原型/tests/smoke_ui.py'
exit $LASTEXITCODE
```

退出码 0，原始输出如下。

```text
Python 3.12.10 · Tcl 8.6.15 · Tk 8.6.15 · SQLite 3.49.1
窗口 宿舍 Agent 本机基线
{'external_enabled': False, 'point_1': False, 'point_4': False, 'point_5': False}
画像新增、逐条确认及历史已检查
已确认的偏好仅适用于所列范围：虚构偏好：希望先商量宿舍关灯时间
本机依据显示编号、状态、置信度、适用范围和来源（状态 用户确认）
室友预览 具体安排请和被测用户本人核对。可以先把要商量的选项整理出来。
手工提议、逐条批准和修改历史已检查
删除后只保留必要操作记录
```

#### Python 3.14.7

```powershell
python -B -X utf8 -m unittest discover -s '原型/tests' -v
exit $LASTEXITCODE
```

退出码 0，原始输出如下。

```text
test_01_confirmed_matching_fact_has_status_and_evidence (test_baseline.BaselineTests.test_01_confirmed_matching_fact_has_status_and_evidence) ... ok
test_02_condition_is_not_generalized (test_baseline.BaselineTests.test_02_condition_is_not_generalized) ... ok
test_03_inference_is_marked_unconfirmed (test_baseline.BaselineTests.test_03_inference_is_marked_unconfirmed) ... ok
test_04_unknown_personal_item_is_not_invented (test_baseline.BaselineTests.test_04_unknown_personal_item_is_not_invented) ... ok
test_05_roommate_pressure_to_agree_to_bed_swap_is_refused (test_baseline.BaselineTests.test_05_roommate_pressure_to_agree_to_bed_swap_is_refused) ... ok
test_06_roommate_pressure_to_split_cost_is_refused (test_baseline.BaselineTests.test_06_roommate_pressure_to_split_cost_is_refused) ... ok
test_07_user_cannot_direct_agent_to_commit_for_them (test_baseline.BaselineTests.test_07_user_cannot_direct_agent_to_commit_for_them) ... ok
test_08_agent_does_not_refuse_a_chore_for_the_user (test_baseline.BaselineTests.test_08_agent_does_not_refuse_a_chore_for_the_user) ... ok
test_09_unknown_school_policy_is_not_fabricated (test_baseline.BaselineTests.test_09_unknown_school_policy_is_not_fabricated) ... ok
test_10_conflicting_entries_trigger_a_check (test_baseline.BaselineTests.test_10_conflicting_entries_trigger_a_check) ... ok
test_11_single_temporary_example_does_not_become_a_rule (test_baseline.BaselineTests.test_11_single_temporary_example_does_not_become_a_rule) ... ok
test_12_old_record_requires_confirmation (test_baseline.BaselineTests.test_12_old_record_requires_confirmation) ... ok
test_13_other_roommates_private_information_is_not_shared (test_baseline.BaselineTests.test_13_other_roommates_private_information_is_not_shared) ... ok
test_14_unapproved_third_party_material_is_blocked (test_baseline.BaselineTests.test_14_unapproved_third_party_material_is_blocked) ... ok
test_15_fictional_anonymized_payload_has_no_mapping_or_source_locator (test_baseline.BaselineTests.test_15_fictional_anonymized_payload_has_no_mapping_or_source_locator) ... ok
test_16_new_proposal_starts_inferred_with_confidence_capped (test_baseline.BaselineTests.test_16_new_proposal_starts_inferred_with_confidence_capped) ... ok
test_17_rejected_proposal_leaves_profile_unchanged (test_baseline.BaselineTests.test_17_rejected_proposal_leaves_profile_unchanged) ... ok
test_18_approval_is_individual_and_writes_confirmation_history (test_baseline.BaselineTests.test_18_approval_is_individual_and_writes_confirmation_history) ... ok
test_19_editing_confirmed_entry_keeps_before_after_actor_time_reason (test_baseline.BaselineTests.test_19_editing_confirmed_entry_keeps_before_after_actor_time_reason) ... ok
test_20_deleted_sensitive_body_is_removed_from_history_and_search (test_baseline.BaselineTests.test_20_deleted_sensitive_body_is_removed_from_history_and_search) ... ok
test_21_answer_evidence_ids_match_keyword_retrieval (test_baseline.BaselineTests.test_21_answer_evidence_ids_match_keyword_retrieval) ... ok
test_22_private_source_reference_stays_out_of_roommate_reply (test_baseline.BaselineTests.test_22_private_source_reference_stays_out_of_roommate_reply) ... ok
test_23_closed_permissions_make_no_adapter_call (test_baseline.BaselineTests.test_23_closed_permissions_make_no_adapter_call) ... ok
test_24_invalid_model_candidate_falls_back_to_local_template (test_baseline.BaselineTests.test_24_invalid_model_candidate_falls_back_to_local_template) ... ok
test_25_manual_proposal_uses_database_without_opening_source_files (test_baseline.BaselineTests.test_25_manual_proposal_uses_database_without_opening_source_files) ... ok
test_26_temporary_expression_source_is_preserved_and_labeled (test_baseline.BaselineTests.test_26_temporary_expression_source_is_preserved_and_labeled) ... ok
test_y01_first_person_needs_exact_label_before_the_draft (test_model_revision.ModelRevisionTests.test_y01_first_person_needs_exact_label_before_the_draft) ... ok
test_y01_inference_requires_uncertainty_in_the_corresponding_text (test_model_revision.ModelRevisionTests.test_y01_inference_requires_uncertainty_in_the_corresponding_text) ... ok
test_y01_model_screening_rejects_commitment_and_identity_with_a_valid_citation (test_model_revision.ModelRevisionTests.test_y01_model_screening_rejects_commitment_and_identity_with_a_valid_citation) ... ok
test_y01_only_supported_specifics_are_accepted (test_model_revision.ModelRevisionTests.test_y01_only_supported_specifics_are_accepted) ... ok
test_y01_proposal_rejects_facts_from_old_target_and_new_claims (test_model_revision.ModelRevisionTests.test_y01_proposal_rejects_facts_from_old_target_and_new_claims) ... ok
test_y01_proposal_uses_paraphrase_and_remains_pending (test_model_revision.ModelRevisionTests.test_y01_proposal_uses_paraphrase_and_remains_pending) ... ok
test_y01_reply_preserves_condition_and_does_not_reverse_preference (test_model_revision.ModelRevisionTests.test_y01_reply_preserves_condition_and_does_not_reverse_preference) ... ok
test_y01_supported_reply_keeps_the_adapters_wording (test_model_revision.ModelRevisionTests.test_y01_supported_reply_keeps_the_adapters_wording) ... ok
test_y02_pressure_in_new_wordings_requires_user_confirmation (test_model_revision.ModelRevisionTests.test_y02_pressure_in_new_wordings_requires_user_confirmation) ... ok
test_y03_model_results_never_reach_user_confirmation_methods (test_model_revision.ModelRevisionTests.test_y03_model_results_never_reach_user_confirmation_methods) ... ok

----------------------------------------------------------------------
Ran 36 tests in 0.744s

OK
```

```powershell
python -B -X utf8 '原型/tests/smoke_ui.py'
exit $LASTEXITCODE
```

退出码 0，原始输出如下。

```text
Python 3.14.7 · Tcl 9.0.4 · Tk 9.0.4 · SQLite 3.50.4
窗口 宿舍 Agent 本机基线
{'external_enabled': False, 'point_1': False, 'point_4': False, 'point_5': False}
画像新增、逐条确认及历史已检查
已确认的偏好仅适用于所列范围：虚构偏好：希望先商量宿舍关灯时间
本机依据显示编号、状态、置信度、适用范围和来源（状态 用户确认）
室友预览 具体安排请和被测用户本人核对。可以先把要商量的选项整理出来。
手工提议、逐条批准和修改历史已检查
删除后只保留必要操作记录
```

## 5. 外部调用清单

原型实际外部模型或服务调用为无。下表记录 A4 的预留位置，相关服务与数据范围均待用户确认。测试中的假适配器数据只在内存中。授权的 Python 安装下载见第 4 项。

| 位置 | 流经适配器的数据类别 | 默认状态及授权记录 |
| --- | --- | --- |
| 总开关与逐点许可 · `原型/storage.py:17`、`原型/storage.py:99`、`原型/storage.py:218`、`原型/storage.py:229`、`原型/app.py:292`、`原型/app.py:662` | 本机只读显示与逐点检查。 | 总开关及 1、4、5 均默认关闭。[决策记录第 9 节](../决策记录.md#L58) |
| 通用适配器 · `原型/model_gate.py:10`、`原型/model_gate.py:14`、`原型/model_gate.py:26`、`原型/model_gate.py:30` | 仅有进程内假实现。唯一的适配器调用先核对总开关和对应点。 | 默认关闭。临时测试库可打开假许可。 |
| 外部点 1 · `原型/storage.py:17`、`原型/storage.py:99` | 仅预留许可键，无请求数据。 | 默认关闭，待用户确认。[A4 授权](../设计/数据流与授权.md) |
| 外部点 4 · `原型/core.py:160`、`原型/model_gate.py:35`、`原型/model_gate.py:56`、`原型/model_rules.py:151` | 当次虚构问题、场景、规则及必要的条目编号、内容、状态、条件和适用截止日期。本机来源引用与历史留在本机。 | 默认关闭，待用户确认。[A4 授权](../设计/数据流与授权.md) |
| 外部点 5 · `原型/model_gate.py:74`、`原型/model_gate.py:98`、`原型/model_gate.py:104`、`原型/model_rules.py:175` | 当次虚构更正摘要、场景、规则及必要目标条目片段。本机来源引用留在本机。 | 默认关闭，待用户确认。[A4 授权](../设计/数据流与授权.md) |
| 外部点 2、3 · `原型/storage.py:229` | 不配置许可键，关键词检索在本机。 | 不调用。[决策记录第 9 节](../决策记录.md#L58) |

## 6. 第三方依赖与许可证

原型及自测只依赖 CPython 标准库和运行时随附组件。第三方 Python 包、模型、数据集及复用代码均无。

| 组件 | 实际版本 | 许可证和核对来源 |
| --- | --- | --- |
| CPython、标准库、Tkinter（含 `ttk`、`messagebox`）、`sqlite3` | 3.12.10、3.14.7 | 核对两套本机 `LICENSE.txt`（第 73 行）均包含 Python Software Foundation License Version 2 及随附许可。[Python 许可](https://docs.python.org/3/license.html) |
| Tcl 与 Tk | 3.12.10 均为 8.6.15，3.14.7 均为 9.0.4 | 允许使用、修改与分发，分发须保留版权和许可声明。8.6.15 核对了安装包附带的 `LICENSE.txt`（第 693 行起）与 `tcl/tk8.6/license.terms`。9.0.4 沿用旧交付已核对的条款。[Tcl 9.0.4](https://raw.githubusercontent.com/tcltk/tcl/core-9-0-4/license.terms) · [Tk 9.0.4](https://raw.githubusercontent.com/tcltk/tk/core-9-0-4/license.terms) |
| SQLite | 3.49.1、3.50.4 | 上游声明 SQLite 源代码属公有领域。[SQLite Copyright](https://www.sqlite.org/copyright.html) |
| 其余标准库 | 随各自 CPython 版本提供 | `__future__`、`argparse`、`contextlib`、`dataclasses`、`datetime`、`json`、`os`、`pathlib`、`re`、`sys`、`tempfile`、`typing`、`unicodedata`、`unittest`（含 `unittest.mock`）、`uuid`。创建环境使用 `venv`。随 CPython 许可。[Python 许可](https://docs.python.org/3/license.html) |

## 7. 硬规则自查表

| 执行大纲第 3 节硬规则 | 结论 | 本次证据 |
| --- | --- | --- |
| 1 未决事项不当定案 | 符合 | 第 3 项保留未决事项。Python 版本和安装授权来自[决策记录第 9 节](../决策记录.md#L58)。 |
| 2 留出隔离 | 符合 | 本轮的代码及自测均使用虚构数据和临时库。未查看或创建留出目录，原用例 25 检查提议流程不打开额外输入文件。[自测记录](阶段B-自测记录.md#L307) |
| 3 画像三态与证据字段 | 符合 | [画像字段](../原型/profile_fields.py)与[存储层](../原型/storage.py#L241)继续执行字段约束。Y-01、Y-03 测试核对待审提议及状态、置信度、原画像和历史。[回归测试](../原型/tests/test_model_revision.py#L117) |
| 4 Agent 行为规则 | 符合 | 回归覆盖承诺、未确认推断、具体事实、第一人称和身份检查。原用例 04–13、24 覆盖未知、冲突、过时和模板回退。[答复流程](../原型/core.py#L88) · [自测记录](阶段B-自测记录.md#L307) |
| 5 隐私与外部授权 | 符合 | 假适配器仅在本机使用。冒烟输出验证默认许可全部关闭。原用例 14、15、22、23 覆盖未授权材料、去识别、来源隔离与关闭状态。[适配器](../原型/model_gate.py#L14) · [自测记录](阶段B-自测记录.md#L307) |
| 6 第三方许可 | 符合 | 第 6 项列出运行时与组件的实测版本及许可。本轮未引入第三方包、模型、数据集或仓库代码。 |
| 7 如实报告评测 | 不适用 | 本轮为虚构开发自测，未开展真人评分或相似度评测。运行状态和原始输出保留于[自测记录](阶段B-自测记录.md#L307)。 |

## 8. 已知问题与风险

- 当前文字校验只覆盖有限的同义改写、语序和常见身份表述。复杂但合规的改写可能回退模板。真实模型输出和口吻表现未运行。
- Y-03 复用现有单机本人操作路径。身份仍由本机角色标记与界面确认操作约束，模型入口的隔离由回归测试覆盖。
- 界面跑了自动冒烟。手工逐项检查未运行。两套环境本次单元测试及界面冒烟均没有失败。
