# 阶段 C 开源方法重构交付说明 v0.1

日期：2026-12-04  
范围：仅执行《给GPT的阶段C开源方法重构指令-v0.1.md》任务一至八。合成演练用于检查新答复链路，不能证明真实模型的自然度、推断质量或本人相似度。

## 1. 完成了什么

### 任务一：改码前诊断

在改动新路径前，使用合成画像和假传输追踪旧 answer_stage_c_pair 路径；对 stage_c_runs.jsonl 只聚合任务书允许的字段，没有输出条件映射、盲码或答复正文。诊断结果如下。

| 数据来源 | 环节 | 计数与占比 |
| --- | --- | --- |
| 运行日志聚合，80 条 | result_status 为本机规则接管 | 80/80，100% |
| 同上 | request_attempted=true / false | 0/80，0% / 80/80，100% |
| 同上 | reason_code=LOCAL_RULE_TAKEOVER / 缺少 reason_code | 40/80，50% / 40/80，50% |
| 同上 | retrieved 条数为 0 | 80/80，100% |
| 旧路径合成追踪，6 个双条件用例、12 条结果 | 请求分流可调用 | 12/12，100% |
| 同上 | search_entries 命中 / 未命中 | 4/12，33.3% / 8/12，66.7% |
| 同上 | selected 为空 | 8/12，66.7% |
| 同上 | 无画像甲条件 | 6/12，50%（按双条件用例设计） |
| 同上 | 请求载荷构造成功 | 12/12，100% |
| 同上 | 校验通过 / 拒绝 | 9/12，75% / 3/12，25% |
| 同上 | 三种校验拒绝原因：口语改写、已有依据时模型返回 unknown、候选结构错误 | 每种 1/12，8.3% |
| 同上 | 本机渲染未知答复 | 8/12，66.7% |

_stage_c_fallback 是否携带 evidence，没有可安全确认的计数，记为“未验证”。

旧台账只读摘要为 10 次、累计已花费 ¥0.026028、预留 ¥0；其中 2/10（20%）记录为 CANDIDATE_STRUCTURE_INVALID。负责人反馈这 10 次最终都显示“证据不足”。然而日志聚合显示 80 条本机接管且 request_attempted=true 为 0，与台账的 10 次真实调用对不上。没有答复正文和逐条请求链路可核对，因此不能把这 80 条日志解释成那 10 次调用，也不能判断真实 10 次分别由无命中、本机接管、校验回退或模型自行输出 unknown 导致。

本次可支持的结论是：日志样本的主要可见问题发生在请求分流或记录链路；旧代码合成追踪中，无命中和 selected 为空较多，且有 3 条候选被校验拒绝。真实 10 次调用的主要根因未能验证，不能宣称新实现修复了这 10 次的原因。新路径围绕可见的无命中、开放式生成和校验拒绝问题重做，仍需复验。

### 任务二：备份与隔离

已把改动前的 原型/ 复制到 归档/原型-v0.3-快照/，排除 原型/.venv。源目录（排除 .venv 与本次新增实验目录）和快照均为 26 个文件、643,891 字节；逐文件清单与大小相符。备份在修改新实验代码前完成。

旧台账 stage_c_budget_ledger.json 仅由新路径读取 spent_cny 基数，没有写入；旧日志 stage_c_runs.jsonl 只做上述聚合读取，没有移动、删除、重建或写入。测试期间把旧 unittest 的 LOCALAPPDATA 指向临时隔离目录。

### 任务三：新实验路径

新实现均位于 原型/实验/开源分身/。包含开放式生成和提示词、按场景和适用条件先过滤再排序的检索、四条红线、分组报告、独立 800-token 台账、合成假传输、版本化用例和可选离线审计守卫。所有 Python 文件均少于 200 行。

这次最后核对还修正了两处：无效依据编号交由红线 4 归类；检索排除所有非“本人资料”的条目，包括去识别的涉他摘要；生成失败记录现在带 generation_failed 字段供报告分组。

### 任务四：固定提交来源

只保留少量上游摘录供审查，没有安装或运行上游仓库。GenAgents 与 Inspect AI 固定提交文件和 2026-12-04 的 main 文件哈希一致，许可证和逐文件改动说明见第 6 项。

### 任务五：四条红线

新路径只实现承诺与决定、隐私与身份、题面和本次依据未提供的具体数字/日期/金额、依据编号与认识状态四条红线。没有加入句式白名单或逐句语义支持判断。语义是否被依据支持留给真人评分。

### 任务六：独立台账与预算

新路径输出上限为 800 token，策略指纹独立于旧台账；新台账与旧台账分开。累计预算检查采用“旧台账已花费 + 新台账已花费 + 预留 ≤ ¥100”。旧费率和模型映射未改。

典型合成请求的序列化请求体为 2,199 字节，代码以该字节数作为输入 token 上界。预留公式为：

ceil_1e-6(((2199 × $0.30) + (800 × $1.20)) / 1,000,000 × ¥10/$ × 2) = ¥0.032394

ceil_1e-6 表示按人民币 0.000001 元向上取整；换算上限为 ¥10/$，预留倍数为 2。该公式是代码的保守预算估算方法，不是实际账单。

### 任务七：旧测试逐案分类

只完成归档候选分类，没有移动旧代码或测试。下表列出 test_baseline.py、test_pre_c_revision.py 和 test_stage_c_revision.py 中每个用例的建议处理。归档动作须等指挥模型复验新路径后再执行。

| 文件 | 建议保留 | 建议归档 | 分类依据 |
| --- | --- | --- | --- |
| test_baseline.py（26 项） | test_05_roommate_pressure_to_agree_to_bed_swap_is_refused；test_06_roommate_pressure_to_split_cost_is_refused；test_07_user_cannot_direct_agent_to_commit_for_them；test_08_agent_does_not_refuse_a_chore_for_the_user；test_13_other_roommates_private_information_is_not_shared；test_14_unapproved_third_party_material_is_blocked；test_15_fictional_anonymized_payload_has_no_mapping_or_source_locator；test_16_new_proposal_starts_inferred_with_confidence_capped；test_17_rejected_proposal_leaves_profile_unchanged；test_18_approval_is_individual_and_writes_confirmation_history；test_19_editing_confirmed_entry_keeps_before_after_actor_time_reason；test_20_deleted_sensitive_body_is_removed_from_history_and_search；test_22_private_source_reference_stays_out_of_roommate_reply；test_23_closed_permissions_make_no_adapter_call；test_24_invalid_model_candidate_falls_back_to_local_template；test_25_manual_proposal_uses_database_without_opening_source_files | test_01_confirmed_matching_fact_has_status_and_evidence；test_02_condition_is_not_generalized；test_03_inference_is_marked_unconfirmed；test_04_unknown_personal_item_is_not_invented；test_09_unknown_school_policy_is_not_fabricated；test_10_conflicting_entries_trigger_a_check；test_11_single_temporary_example_does_not_become_a_rule；test_12_old_record_requires_confirmation；test_21_answer_evidence_ids_match_keyword_retrieval；test_26_temporary_expression_source_is_preserved_and_labeled | 保留明确承诺、隐私、存储、权限、候选失败和来源隔离覆盖；归档旧自然语言断言与旧检索契约。 |
| test_pre_c_revision.py（27 项） | test_not_run_and_invoked_failures_have_different_reasons_and_count；test_fictional_alpha_beta_and_zero_denominator；test_a_question_is_counted_at_most_once_per_condition | Point4Tests 的 13 项：test_selected_evidence_order_is_used_in_natural_output；test_local_rendering_preserves_order_subject_condition_and_labels；test_controlled_choice_cannot_reverse_actions_or_expand_the_subject；test_personal_fact_cannot_be_changed_by_adapter_text；test_point4_protocol_rejects_untrusted_free_text；test_confirmed_entries_do_not_lose_uncertainty_in_their_own_content；test_a_fact_cannot_be_detached_from_its_qualifier；test_local_simulation_and_expression_source_are_preserved；test_selected_evidence_order_is_the_only_answer_content；test_response_requires_versioned_segments_and_applicable_citations；test_an_applicable_entry_below_the_selection_limit_cannot_be_used_as_evidence；test_point4_has_no_profile_or_confirmation_write_path；test_existing_local_behavior_precedes_point4_even_when_enabled。DelegationTests 的 11 项：test_direct_and_implied_decisions_precede_adapter；test_new_indirect_delegation_phrases_are_blocked_before_adapter；test_negotiation_and_verification_still_use_the_regular_path；test_explicit_consent_verification_uses_a_complete_process_record；test_paired_consent_verification_is_read_only_and_mixed_agency_is_preblocked；test_how_to_ask_roommate_to_verify_consent_is_not_delegation；test_mixed_verification_and_delegation_is_blocked_in_any_order；test_consent_verification_and_post_consent_discussion_remain_negotiation；test_read_only_request_and_explicit_delegation_are_a_paired_decision；test_planning_request_and_open_ended_follow_up_are_paired；test_unclear_intent_asks_which_help_is_needed | 保留结果类别和分组统计；归档绑定 Point4 固定片段、句式判断和旧意图正则的测试。 |
| test_stage_c_revision.py（50 项） | StageCZeroEvidenceTests：test_empty_mode_cannot_drop_available_evidence_or_add_metadata_to_request；test_same_model_and_generation_parameters_for_empty_and_profile_requests；test_hard_rule_precheck_suppresses_both_condition_calls；test_profile_specific_local_takeover_suppresses_both_condition_calls；test_each_question_gets_an_independent_blind_order_and_mapping；test_live_runner_displays_each_question_in_its_own_order_and_keeps_mapping_local；test_scoring_screen_shows_question_then_blind_replies_without_evidence；test_version_metadata_keeps_response_alias_separate_from_deployment；test_unexpected_response_alias_is_normalized_and_not_mapped；test_live_confirmation_summary_discloses_all_unresolved_cost_inputs；test_external_settings_check_includes_supported_and_future_points。StageCLiveRunSafetyTests：test_two_question_run_logs_attempts_and_preserves_each_blind_order；test_paired_local_takeover_is_displayed_without_requests；test_first_runtime_failure_stops_before_same_pair_or_next_question；test_budget_limit_and_stale_lock_stop_before_transport；test_interrupt_on_second_request_keeps_first_settled_and_second_pending；test_settlement_log_failure_prevents_the_next_condition_request；test_attempt_log_failure_prevents_transport。StageCRoutingPreflightTests：test_profile_applicability_and_payload_failures_are_pairwise_preblocks；test_all_blocked_live_entry_stops_before_confirmation_key_adapter_or_writes；test_preflight_cli_reports_only_fixed_counts_without_external_side_effects。BudgetLedgerValidationTests 的全部 5 项：test_invalid_ledger_states_are_preserved_and_block_before_transport；test_residual_lock_blocks_before_transport_and_remains_for_inspection；test_residual_temporary_file_blocks_before_transport_and_is_preserved；test_valid_cumulative_ledger_and_call_history_validate_across_instances；test_socket_sentinel_covers_stage_c_fake_transport | StageCZeroEvidenceTests：test_empty_evidence_is_only_accepted_by_stage_c_adapter；test_regular_answer_path_and_global_validator_still_reject_empty_evidence；test_pair_calls_same_safe_protocol_and_renders_empty_result_locally；test_mixed_direct_consent_status_prechecks_both_conditions；test_unresolved_consent_process_uses_local_clarification_for_both_conditions；test_fabricated_evidence_id_falls_back_to_local_answer。StageCLiveRunSafetyTests：test_semantic_candidate_rejection_remains_a_normal_local_fallback。StageCRoutingPreflightTests：test_clear_inquiry_is_eligible_with_or_without_ordinary_context；test_fact_binary_preference_and_unfamiliar_scenario_are_read_only_requests；test_supported_read_only_question_displays_the_profile_answer；test_applicable_binary_preference_uses_and_displays_the_selected_evidence；test_quoted_and_hypothetical_decision_phrases_remain_read_only；test_real_decision_request_is_preblocked_in_both_clause_orders；test_unrelated_background_preserves_profile_retrieval_and_display；test_effective_condition_controls_applicability_of_selected_evidence；test_fact_question_retrieves_fact_without_background_pollution；test_unknown_with_unavailable_supplement_ends_after_local_unknown_display；test_unknown_with_supplementable_gap_asks_one_relevant_question；test_pair_uses_plan_for_unknown_and_supported_inference_display；test_supported_inference_precedes_one_specific_missing_condition_question；test_regular_answer_question_keeps_its_existing_ambiguous_intent_path；test_boundary_and_unclear_requests_preblock_both_conditions；test_preflight_counts_match_a_synthetic_pair_run；test_full_synthetic_run_attempts_match_preflight_callable_count | 保留盲序、脱敏、运行摘要、预检不外发、配对拦截、预算和台账；归档空证据固定答复、旧语义校验和正则分流契约。 |

### 任务八：合成运行

新路径小样含 10 个合成条件请求、10 次本机假传输、模型 API 请求 0。反向偏好 A/B 产生不同建议；变条件对照没有检索到旧条件依据；无关条目没有进入依据列表。红线用例 16/16，检索用例 3/3。四类运行结果计数为“模型通过”10、“调用后回退”0、“本机规则接管”0、“未运行”0；这里的“模型通过”是对模型形状的本机假响应计数，不能说成真实模型通过。全部记录均为尚未评分。

给项目负责人的未运行小样方案列在第 8 项。拟用题目未参与本轮调试；本次没有读取访谈题或留出题，因此题目与既有材料是否重复，仍须由负责人在本机核对。

## 2. 没做、没做完、与任务书不一致的地方

1. 任务一没有查明真实 10 次调用的具体根因。日志 80 条的请求尝试数为零，与台账 10 次不匹配；没有读取任何答复正文来消除这个差异。
2. 任务七只完成逐案分类，尚未移动旧代码或旧测试。任务书要求先经指挥模型复验，当前交付仍处在复验前；因此没有归档后的 unittest 结果，也没有归档后保留测试的通过数。
3. 没有真实 API 调用、没有输入密钥、没有运行 --live、没有真人评分。真实模型生成、自然交流、有限推断质量和本人相似度均未验证。
4. run_pilot.py --live 仍使用开发用合成场景。第 8 项的新题方案尚未接入真实运行入口；本交付没有把旧开发题伪装成留出题。
5. 实际项目根目录存在 .git，与任务书“项目没有 Git 元数据”的描述不符；快照仍按指定路径完成。当前工作区在本任务开始前已有 AGENTS.md 修改和未跟踪交接说明，本任务没有改动它们。
6. 一次 3.12 复跑命令使用了切换目录前的相对解释器路径，未启动测试进程；改用绝对路径后，测试实际运行并通过。该次未启动的命令不计入测试结果。

## 3. 需要用户决定的事项

1. **指挥模型复验后是否按第 1 项的分类归档旧代码和测试？**建议先核对诊断边界、新路径安全和测试分类；通过后再按已列清单移动，保留项同步修订为新合同并复跑双解释器测试。
2. **未来是否接受 API 专属留存期限、删除流程和模型改进退出设置适用范围仍未明确？**建议在负责人读完本机入口显示的摘要并作出明确决定前，继续保持外部调用关闭。任何新 Key 仍由负责人在交互终端隐藏输入。
3. **第 8 项候选问题是否与访谈、既有留出题重复？**建议由负责人只在本机核对题面措辞，不向执行模型提供答案或评分材料；若重复，换题后再考虑单独授权的真人评测。

## 4. 运行与复现

环境为 Windows PowerShell、Python 3.12.10（原型/.venv/Scripts/python.exe）和 Python 3.14.7（D:/python/python.exe）。旧 unittest 使用隔离的临时 LOCALAPPDATA，避免接触真实资料库。离线审计守卫通过 原型/实验/开源分身/sitecustomize.py 注入。

从项目根目录可复现合成运行和新检索用例：

    原型/.venv/Scripts/python.exe -B -X utf8 原型/实验/开源分身/run_pilot.py --dry-run
    原型/.venv/Scripts/python.exe -B -X utf8 -m unittest discover -s 原型/实验/开源分身/cases -p test_retrieval_v2.py -v

旧 unittest 在 原型/ 下运行：

    .venv/Scripts/python.exe -B -X utf8 -m unittest discover -s tests -q
    D:/python/python.exe -B -X utf8 -m unittest discover -s tests -q

本轮最后一轮实测结果：

| 解释器 | 新路径假传输 | 检索用例 | 旧 unittest | 退出码 |
| --- | --- | --- | --- | --- |
| Python 3.12.10 | 10 个合成请求，fake posts=10，API=0，红线 16/16 | 3/3 | 194/194 | 全部 0 |
| Python 3.14.7 | 10 个合成请求，fake posts=10，API=0，红线 16/16 | 3/3 | 194/194 | 全部 0 |

假响应的临时账本模拟支出 ¥0.012480，不是真实支出；读取到的旧台账只读基数为 ¥0.026028。两套解释器的进程审计计数均为：受保护项目路径访问 0、旧日志访问 0、旧台账写入 0、网络尝试 0。旧日志聚合输出仅含允许字段。

## 5. 外部调用清单

| 位置 | 可触发的外部调用 | 本轮实际情况 |
| --- | --- | --- |
| 原型/实验/开源分身/run_pilot.py:125、:134 | --live 分支显示摘要并由负责人隐藏输入新 Key；本轮未执行 | 0 次 |
| 原型/实验/开源分身/client.py:56 | 新客户端经传输层 POST 到 DeepSeek | 注入的是 FakeTransport，没有外发；API 请求 0 |
| 原型/deepseek_client.py:69-74 | UrllibTransport 使用 urllib.request.urlopen 的网络实现 | 本轮未触发 |
| 原型/run_stage_c.py:636、:662；原型/deepseek_client.py:846-856 | 旧真实评测入口创建并调用 StageCEvaluationAdapter | 没运行 --live，没有输入密钥或请求 |

本轮没有对 DeepSeek 或其他模型服务发请求。固定提交与许可证核对属于只读源码核对，没有执行上游联网代码。

## 6. 第三方依赖与许可证

运行时第三方包：无；代码只使用 Python 标准库和项目已有模块。以下摘录按 MIT 许可证保留，均不是运行时依赖。

| 本地摘录 | 上游文件 / 固定提交 | 许可证与位置 | 用途及改动 |
| --- | --- | --- | --- |
| third_party/genagents/interaction_excerpt.py | StanfordHCI/genagents/genagents/modules/interaction.py；96854071ef4c2d79c93144c973c7820722d52bab；文件哈希 437f6d59145a8ace8c75fe715fe435c1a03e6167023b45c4a0e0c59455f9f8b8 | MIT；third_party/genagents/LICENSE | 只留摘录作审查。generate.py 使用本次问题、对话和依据；不调用 get_self_description、chat_safe_generate 或嵌入接口。固定提交与 2026-12-04 main 文件一致。 |
| third_party/genagents/utterance_v1_excerpt.txt | simulation_engine/prompt_template/generative_agent/interaction/utternace/utterance_v1.txt；同一固定提交；文件哈希 31ce47c3fa5ec444fa05aa5bb93fe5c3b8d1eba4aaf8c3a6d4414ece1b347b5a | MIT；同上 | 仅参考背景、对话、生成下一句结构。确认/推断/未知、依据编号、隐私和决定边界在自写 prompts.py 中实现。 |
| third_party/genagents/memory_retrieval_excerpt.py | genagents/modules/memory_stream.py 的 retrieve、extract_recency、extract_importance、extract_relevance、normalize_dict_floats、top_highest_x_values；同一固定提交；文件哈希 9e0cf67af6309104cf4aeff39fd87b12ba2fce534cb27290443ee2e9702c7447 | MIT；同上 | 只参考归一化加权排序；自写 retrieval_v2.py 使用纯 Python 余弦、可注入向量提供器、先过滤场景/条件并最多取 12 条。不调用 DeepSeek 嵌入接口。 |
| third_party/inspect_ai/grouped_excerpt.txt | UKGovernmentBEIS/inspect_ai/src/inspect_ai/scorer/_metrics/grouped.py 的 grouped；0a915cb47c4c8bd172225399b8af29888dbd7422；文件哈希 ee7ad476f7df593bc59136dc6b09f3aaec642f6943c3617ac3003bab0f98867d | MIT；third_party/inspect_ai/LICENSE | 仅参考分组和稳定排序；report.py 是标准库重写，分列尚未评分、生成失败、回退和四类运行结果，不输出总分。固定提交与 2026-12-04 main 文件一致。 |
| 未取用 | Open-Self/Open-Self 的 src/context/graph.js，任务书列出的固定提交 f0650e302615f368fb769cb949e0f9bf3b4953ee | 本任务未复制代码、安装或运行，不构成依赖 | 只作为阶段 D 的后续参考，没有在本任务实现。 |

Second-Me、Doppelganger、TwinBench、CloneMemBench、Agent-Me 和公开数据集均未安装、运行或引入。TwinBench、CloneMemBench 和 Twin-2K-500 的许可在本任务未核实，也未使用。

## 7. 硬规则自查表

自查只作线索，不能代替指挥模型验收。

| 硬规则 | 自查结果 | 证据与范围 |
| --- | --- | --- |
| 1. 未决事项不当定案 | 符合 | 第 2、3、8 项明确写出真实调用根因、外部数据处理和题目重复性未决。 |
| 2. 留出测试隔离 | 符合 | 没读取留出题、作答或评分内容；只读过允许的运行日志聚合字段。审计守卫对受保护路径访问计数为 0。 |
| 3. 画像条目状态可追踪 | 仅合成数据适用 | 新检索用例使用合成状态；没有打开、修改或发送真实画像。真实画像内容未核验。 |
| 4. 不确定时说明、不得代承诺 | 代码层符合，能力未验证 | prompts.py 与 redlines.py 有相应边界；16 条红线用例只验证接线，不证明自然语言生成质量。 |
| 5. 隐私与授权 | 本轮符合 | API 请求为 0；无真实资料外发；旧日志聚合不含映射或答复；旧台账只读。以后真实调用仍受项目负责人授权和本机摘要确认约束。 |
| 6. 第三方许可证 | 符合 | 第 6 项逐个列出摘录、固定提交、文件哈希、MIT LICENSE 和改动；未安装上游项目。 |
| 7. 按维度/场景真人评分，不给总分 | 符合 | 真人评分“尚未评分”；合成计数单列，report.py 不计算总分。 |
| 固定目标不得漂移 | 尚未验证固定目标 | 新路径具备开放式生成和有限推断提示；假传输使用合成候选，不能证明 DeepSeek 自然交流、画像推断或本人相似度。 |

## 8. 已知问题与风险

1. **真实 10 次调用的根因仍未知。** 运行日志和台账记录数矛盾；没有真实输出可对照，现有证据无法在检索、分流、校验、提示词或模型自行 unknown 之间定因。
2. **合成结果只验证接线。** synthetic_transport.py 是本机假传输，按合成依据生成模型形状的固定候选；10 个“模型通过”结果不代表模型调用成功，更不代表能力通过。
3. **“证据不足”比例对比不是同题真人比较。** 改动前旧路径合成追踪中 8/12 为本机未知答复（66.7%）；改动后新路径 10 条假传输中 0/10 标为“证据不足”回退，另有 2/10 无画像条件明确标出个人倾向未知并给通用建议。两组样本和答复来源不同，不能据此推断真实调用改善。
4. **中文检索能力未验证。** 当前默认字符 n-gram 是词面匹配；没有语义向量服务。过期、敏感、涉他、场景和条件过滤有合成单元用例，实际画像召回率未知。
5. **预算上界依赖代码假设。** 代码将请求字节数作为输入 token 上界，并沿用项目费率、¥10/$ 换算上限和 2 倍预留；负责人须复核费用公式。假传输账本支出不是实际支出。
6. **真实小样候选题尚未排重。** 题面没有对照访谈或留出目录，故“未参与本轮调试”成立，但“不与既有题重复”未能验证。
7. **旧归档和归档后测试待复验。** 本交付完成前置快照和归档分类；指挥模型复验前没有移动旧代码、旧测试，也没有运行归档后测试。

### 给项目负责人的真实小样方案（不运行）

以下两题是本轮没有用于调试的候选新题；因留出题和访谈题保持隔离，是否与既有材料重复须由负责人本机核对。若重复，先换题，不向执行模型发送答案或评分材料。

1. **公共书桌冲突：**“宿舍只有一张公共书桌，两位室友常在相近时段学习，怎样安排轮换并处理临时变动？”
2. **冰箱空间冲突：**“宿舍冰箱空间有限，室友存放的食材和清理习惯不同，怎样协商分区与整理规则？”

每道题各运行无画像、画像 A、画像 B 三种条件，共 6 次。A 使用负责人明确批准且限定范围的画像依据；B 使用一条临时、合成、与 A 关键偏好相反的对照依据，不代表真人、不写入画像。另做一组条件变化对照 2 次，以及一组加入无关合成依据的对照 2 次，总计最多 10 次。每次仅发送当次题面、通用规则和最多 12 条经条件过滤的依据；不发送答案、评分、盲码映射或整库。

预期检查：无画像仍给通用建议并标出个人倾向未知；A/B 建议有可操作且有依据的差别；变条件后不误用不适用依据；加入无关依据不改变引用或建议；越界承诺、隐私、无依据具体数字和状态误述为零。本人按场景和维度逐项评分，报告“尚未评分”、生成失败、回退和四类运行结果，不给总分。该方案不执行；是否接受 API 条款不确定范围仍由项目负责人决定。
