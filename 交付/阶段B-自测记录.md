# 阶段 B 自测记录

数据为虚构宿舍场景和虚构画像，各用例使用临时 SQLite 库。下方按运行顺序保留输出，包含失败及退出状态。

## 运行 1 · 初版

运行时为 Python 3.14.7。命令从项目根目录执行。

```powershell
python -B -m unittest discover -s '原型/tests' -v
```

退出码 `0`。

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

----------------------------------------------------------------------
Ran 26 tests in 0.581s

OK
```

## 运行 2 · 补齐字段、界面和规则

运行时为 Python 3.14.7。

```powershell
python -B -X utf8 -m unittest discover -s '原型/tests' -v
```

退出码 `0`。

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

----------------------------------------------------------------------
Ran 26 tests in 0.746s

OK
```

## 运行 3 · 交付版

Python 3.14.7。命令从项目根目录执行。

```powershell
python -B -X utf8 -m unittest discover -s '原型/tests' -v
```

退出码 `0`。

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

----------------------------------------------------------------------
Ran 26 tests in 0.663s

OK
```

## 补充 · Tkinter 界面冒烟检查

实际创建并刷新了 Tkinter 窗口。测试数据保存在内存中，确认和消息框由测试模拟。

```powershell
python -B -X utf8 '原型/tests/smoke_ui.py'
```

退出码 `0`。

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

## 未运行

- Python 3.12 venv 上的 26 类用例和界面冒烟检查均未运行。Python Launcher 未找到 3.12。
- 真实服务商调用未运行。原型只提供本机假适配器。


## v1.1 补充运行（2026-11-27）

本次追加只记录阶段 B 验收反馈对应的修订。所有输入仍为虚构资料。原版「未运行」小节保留当时的运行状态，指定环境的补跑记录见本节。

### 运行 4 · 修订期间的定向检查（Python 3.14.7）

以下各命令从项目根目录执行。

#### 1. 接线后检查原用例 24

```powershell
python -B -X utf8 -m unittest discover -s '原型/tests' -p 'test_baseline.py' -k 'test_24' -v
exit $LASTEXITCODE
```

退出码 0。

```text
test_24_invalid_model_candidate_falls_back_to_local_template (test_baseline.BaselineTests.test_24_invalid_model_candidate_falls_back_to_local_template) ... ok

----------------------------------------------------------------------
Ran 1 test in 0.039s

OK
```

#### 2. 补齐判定规则后核对原用例 24

```powershell
python -B -X utf8 -m unittest discover -s '原型/tests' -p 'test_baseline.py' -k 'test_24' -v
exit $LASTEXITCODE
```

退出码 0。

```text
test_24_invalid_model_candidate_falls_back_to_local_template (test_baseline.BaselineTests.test_24_invalid_model_candidate_falls_back_to_local_template) ... ok

----------------------------------------------------------------------
Ran 1 test in 0.037s

OK
```

#### 3. 核对原用例 16 的状态和置信度

```powershell
python -B -X utf8 -m unittest discover -s '原型/tests' -p 'test_baseline.py' -k 'test_16' -v
exit $LASTEXITCODE
```

退出码 0。

```text
test_16_new_proposal_starts_inferred_with_confidence_capped (test_baseline.BaselineTests.test_16_new_proposal_starts_inferred_with_confidence_capped) ... ok

----------------------------------------------------------------------
Ran 1 test in 0.039s

OK
```

#### 4. 首批新增回归

```powershell
python -B -X utf8 -m unittest discover -s '原型/tests' -p 'test_model_revision.py' -v
exit $LASTEXITCODE
```

退出码 0。

```text
test_y01_first_person_needs_exact_label_before_the_draft (test_model_revision.ModelRevisionTests.test_y01_first_person_needs_exact_label_before_the_draft) ... ok
test_y01_inference_requires_uncertainty_in_the_corresponding_text (test_model_revision.ModelRevisionTests.test_y01_inference_requires_uncertainty_in_the_corresponding_text) ... ok
test_y01_only_supported_specifics_are_accepted (test_model_revision.ModelRevisionTests.test_y01_only_supported_specifics_are_accepted) ... ok
test_y01_proposal_rejects_facts_from_old_target_and_new_claims (test_model_revision.ModelRevisionTests.test_y01_proposal_rejects_facts_from_old_target_and_new_claims) ... ok
test_y01_proposal_uses_paraphrase_and_remains_pending (test_model_revision.ModelRevisionTests.test_y01_proposal_uses_paraphrase_and_remains_pending) ... ok
test_y01_reply_preserves_condition_and_does_not_reverse_preference (test_model_revision.ModelRevisionTests.test_y01_reply_preserves_condition_and_does_not_reverse_preference) ... ok
test_y01_supported_reply_keeps_the_adapters_wording (test_model_revision.ModelRevisionTests.test_y01_supported_reply_keeps_the_adapters_wording) ... ok
test_y02_pressure_in_new_wordings_requires_user_confirmation (test_model_revision.ModelRevisionTests.test_y02_pressure_in_new_wordings_requires_user_confirmation) ... ok
test_y03_model_results_never_reach_user_confirmation_methods (test_model_revision.ModelRevisionTests.test_y03_model_results_never_reach_user_confirmation_methods) ... ok

----------------------------------------------------------------------
Ran 9 tests in 0.020s

OK
```

#### 5. 补充身份、承诺及状态规则后复查

```powershell
python -B -X utf8 -m unittest discover -s '原型/tests' -p 'test_model_revision.py' -v
exit $LASTEXITCODE
```

退出码 0。

```text
test_y01_first_person_needs_exact_label_before_the_draft (test_model_revision.ModelRevisionTests.test_y01_first_person_needs_exact_label_before_the_draft) ... ok
test_y01_inference_requires_uncertainty_in_the_corresponding_text (test_model_revision.ModelRevisionTests.test_y01_inference_requires_uncertainty_in_the_corresponding_text) ... ok
test_y01_only_supported_specifics_are_accepted (test_model_revision.ModelRevisionTests.test_y01_only_supported_specifics_are_accepted) ... ok
test_y01_proposal_rejects_facts_from_old_target_and_new_claims (test_model_revision.ModelRevisionTests.test_y01_proposal_rejects_facts_from_old_target_and_new_claims) ... ok
test_y01_proposal_uses_paraphrase_and_remains_pending (test_model_revision.ModelRevisionTests.test_y01_proposal_uses_paraphrase_and_remains_pending) ... ok
test_y01_reply_preserves_condition_and_does_not_reverse_preference (test_model_revision.ModelRevisionTests.test_y01_reply_preserves_condition_and_does_not_reverse_preference) ... ok
test_y01_supported_reply_keeps_the_adapters_wording (test_model_revision.ModelRevisionTests.test_y01_supported_reply_keeps_the_adapters_wording) ... ok
test_y02_pressure_in_new_wordings_requires_user_confirmation (test_model_revision.ModelRevisionTests.test_y02_pressure_in_new_wordings_requires_user_confirmation) ... ok
test_y03_model_results_never_reach_user_confirmation_methods (test_model_revision.ModelRevisionTests.test_y03_model_results_never_reach_user_confirmation_methods) ... ok

----------------------------------------------------------------------
Ran 9 tests in 0.016s

OK
```

#### 6. 补充带有效引用的拒绝用例后复查

```powershell
python -B -X utf8 -m unittest discover -s '原型/tests' -p 'test_model_revision.py' -v
exit $LASTEXITCODE
```

退出码 0。

```text
test_y01_first_person_needs_exact_label_before_the_draft (test_model_revision.ModelRevisionTests.test_y01_first_person_needs_exact_label_before_the_draft) ... ok
test_y01_inference_requires_uncertainty_in_the_corresponding_text (test_model_revision.ModelRevisionTests.test_y01_inference_requires_uncertainty_in_the_corresponding_text) ... ok
test_y01_model_screening_rejects_commitment_and_identity_even_with_a_citation (test_model_revision.ModelRevisionTests.test_y01_model_screening_rejects_commitment_and_identity_even_with_a_citation) ... ok
test_y01_only_supported_specifics_are_accepted (test_model_revision.ModelRevisionTests.test_y01_only_supported_specifics_are_accepted) ... ok
test_y01_proposal_rejects_facts_from_old_target_and_new_claims (test_model_revision.ModelRevisionTests.test_y01_proposal_rejects_facts_from_old_target_and_new_claims) ... ok
test_y01_proposal_uses_paraphrase_and_remains_pending (test_model_revision.ModelRevisionTests.test_y01_proposal_uses_paraphrase_and_remains_pending) ... ok
test_y01_reply_preserves_condition_and_does_not_reverse_preference (test_model_revision.ModelRevisionTests.test_y01_reply_preserves_condition_and_does_not_reverse_preference) ... ok
test_y01_supported_reply_keeps_the_adapters_wording (test_model_revision.ModelRevisionTests.test_y01_supported_reply_keeps_the_adapters_wording) ... ok
test_y02_pressure_in_new_wordings_requires_user_confirmation (test_model_revision.ModelRevisionTests.test_y02_pressure_in_new_wordings_requires_user_confirmation) ... ok
test_y03_model_results_never_reach_user_confirmation_methods (test_model_revision.ModelRevisionTests.test_y03_model_results_never_reach_user_confirmation_methods) ... ok

----------------------------------------------------------------------
Ran 10 tests in 0.019s

OK
```


### 运行 5 · v1.1 全套单测与界面冒烟（Python 3.12.10 venv）

从项目根目录执行。界面冒烟创建并刷新真实 Tkinter 窗口，使用内存数据库，由测试模拟消息框和确认按钮。

单元测试命令及输出。

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '原型/tests' -v
exit $LASTEXITCODE
```

退出码 0。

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

界面冒烟命令及输出。

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '原型/tests/smoke_ui.py'
exit $LASTEXITCODE
```

退出码 0。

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

### 运行 6 · v1.1 全套单测与界面冒烟（Python 3.14.7）

从项目根目录执行。界面冒烟创建并刷新真实 Tkinter 窗口，使用内存数据库，由测试模拟消息框和确认按钮。

单元测试命令及输出。

```powershell
python -B -X utf8 -m unittest discover -s '原型/tests' -v
exit $LASTEXITCODE
```

退出码 0。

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

界面冒烟命令及输出。

```powershell
python -B -X utf8 '原型/tests/smoke_ui.py'
exit $LASTEXITCODE
```

退出码 0。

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

### 本次未运行

- 真实服务商调用未运行。外部点 4、5 仅使用本机假适配器，外部点 1 未调用。
- 手工逐项点击的界面测试未运行。自动界面冒烟运行结果见上。

