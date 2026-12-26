# v41 协议校准三题受控探针

更新日期：2026-12-21

本目录为已冻结的 v41 生成提示准备一个小范围真实生成入口，用来纵向观察同一组三道开发题在 v41 下的主机接纳情况：`V38D04` 是否不再在自由槽位写“一次性”，`V38D07` 是否把数量锚点 `mode` 写对，`V38D05` 的单一提议形态是否保持。它只保存原始候选、主机接纳码、规范渲染和 `answer_trace`，不做语义复核、自然度评分、修字或重试。

冻结时只完成离线建设、假调用演练和冻结，当时不构成真实 API 授权，也没有真实报告、v41 台账、保存 Key 读取、真实画像或正式留出读取，费用增量 `¥0`。负责人随后明确回复“授权”，唯一一次真实生成已经执行、消费并保存；结果见文末“唯一一次真实小样”，上方硬门与离线演练保留授权前记录。`V40_UNIFIED_ANSWER_PROBE_3` 已消费，没有续用或重跑。

## 固定范围

- 复用 v38 冻结的三道合成开发题 `V38D04`、`V38D05`、`V38D07`，只用于纵向对照 v39、v40、v41，不是新留出集，也不读取真实画像、私人答案或正式留出。
- 模型固定 `deepseek-flash`，最多 `3` 次 `generation`，语义复核 `0` 次，程序请求上限 `3`。请求仍经现有 `JsonClient` 预算台账和运输边界。
- 每题至多一次生成，不做修字、重试、补跑或扩题。保守预留 `¥0.260364`，自设硬上限 `¥0.60`；预留不是实际账单。预留比 v40 的 `¥0.234444` 高，是因为同一三题使用的生成提示增加了协议校准说明、输入更长。
- 生成提示取自冻结的 `v41_protocol.GENERATION_PROMPT`，即 v40 封闭 JSON 合同原文加 `SCHEMA_CLARIFICATION`。主机验证仍是 v40 原代码；探针不新增或放宽任何验证，也不把提示说明当作模型已经遵守。

## 硬门

`run_probe.py plan` 只读核验 v41 与 v40 冻结、v41 生成提示摘要和 v38 累计回归门，然后打印计划，不读取 Key、预算台账或创建报告。

`run_probe.py live` 需要精确授权标记 `V41_SCHEMA_CLARIFICATION_PROBE_3` 和 `--use-saved-key`。缺少标记时立即返回 `POINT_DENIED`、退出码 `2`，发生在读取保存 Key、累计预算或创建输出之前；`execute(authorized=False)` 也有同样的失败关闭门。传入已消费的 `V40_UNIFIED_ANSWER_PROBE_3` 会被参数解析以退出码 `2` 拒绝，不会进入 Key、预算或报告路径。冻结授权前，`V41_SCHEMA_CLARIFICATION_PROBE_3` 只是程序门名，不是授权。

即使以后获得单独明确授权，也只能使用保存的 DPAPI 凭据、独立的 `v41_schema_clarification_three_probe_budget_ledger.json` 台账和未存在的仓库内或指定报告路径。不得复用已消费的 v40 授权或台账。

## 离线演练

假调用只产生三次 `generation`，每次都收到 v41 `GENERATION_PROMPT`，报告接线使用 v40 手写合同夹具：

- `3/3` 被原 v40 主机接纳，非法候选 `0`；`answer_trace` 中直接回答类型分布为 `judgment 1 / proposal 1 / unresolved 1`。
- `support_bundle` 在三条夹具中均为空，下一出口为 `follow_up 2 / none 1`；可见解释段最少 `0`、最多 `1`、合计 `1`。
- 事实锚点合计 `2`，主机自动改写 `0` 次，语义复核调用 `0` 次。
- 另以两个真实失败形状作对抗夹具：`V38D04` 在待确认事项追加“能否改为一次性、可调整的帮忙或提出替代办法”，仍整案 `VALIDATION_INVALID`；`V38D07` 把数量锚点 `mode` 改为 `duration_before_event`，仍整案 `QUANTITY_INVALID`。两条原始候选原样保存在报告里，没有渲染、`answer_trace` 或自动修正；`V38D05` 同轮仍以 `32` 字原样接纳，合计主机接纳 `1/3`。
- 旧 `{"claims": [], "follow_up": null}` 形状反例 `3/3` 以 `CANDIDATE_SHAPE` 拒绝，没有渲染、结构轨迹或复核。

这些是假调用的接线与失败关闭证明，不是模型在 v41 提示下的真实行为证据。摘要始终记录 `host_acceptance_is_not_semantic_quality=true`、`trace_counts_do_not_score_naturalness=true`、`schema_clarification_is_not_host_relaxation=true`。

## 验收与冻结

- 探针专项 `10/10`；`run_probe.py`、`probe_freeze.py`、`test_run_probe.py` 通过 `py_compile`。v41 合同专项 `10/10`、v40 原探针专项 `7/7` 保持通过。
- 未带标记执行 `live --use-saved-key` 实测返回 `POINT_DENIED`、退出码 `2`；传入已消费的 v40 标记被参数解析拒绝、退出码 `2`。两者都未读 Key 或预算，也未创建输出。
- 冻结 `artifacts/probe-freeze-v1.json`：格式 `v41-schema-clarification-three-probe-freeze-v1`，`2,413` 字节，文件 SHA-256 `b621a2b6b3e8b3fc5e744a31dae47916db8993350068857e0b58df1ca14d8362`，冻结点 `20261221T101620043671Z`。
- 冻结绑定 v38 冻结 SHA-256 `c0bb1608d0c922f7bcec73f177898fd988f6b895322b9b26d7836225eb884011`、v39 冻结 `4e13948442da23e0dd27df62da9a0422e5523d8fb93be5a37774b3fef588931e`、v40 冻结 `9a512a7d4bb647444b76011dac6089083f0d951fac7fa6f4e32998c605ace7dc`、v41 冻结 `ba2ea69a2c2195364505b46423bae21e30a86dadfa79aeb118d934b3f14d76d6`。
- 冻结同时绑定 v41 生成提示 SHA-256 `508343660d05603e0fd55d6841c2ccc7b2b8be42d18f4199dbe912d74edc2211`、追加说明 SHA-256 `f196e068358a1b5546edcffe5a1dd3c962e7019bdbf72bddb23f98eae2557a63`，以及探针源码摘要 `run_probe.py` `551e18440d5eac6cb599115e93015b2d986197ea45a15ed6f3697ce151b69ccc`、`probe_freeze.py` `7ffa17d59b9bf30985b74a553f7b84afe68d346e8e1367bb2b2128416dd04f5d`。
- 冻结记录 `real_authorization_granted=false`、`real_model_calls=0`、`network_requests=0`、`fee_delta_cny=0`。没有 v41 真实报告、台账或模型输出。

## 授权前边界（历史）

冻结时准确状态是“v41 提示修订与三题受控探针均已离线冻结，探针硬门、假调用和旧失败形状失败关闭均已验证；真实模型调用 `0`、费用增量 `¥0`，累计保守账保持已用 `¥48.416633`、剩余 `¥51.583367`，尚无 v41 真实小样”。

是否运行真实小样需负责人另行明确授权保存的 DPAPI 凭据、`deepseek-flash`、三道固定题各生成一次、零复核、总请求最多 `3` 次、保守预留 `¥0.260364` 和硬上限 `¥0.60`。该授权随后已单独给出并被唯一一次 live 消费，不得重跑。

## 唯一一次真实小样

负责人随后针对上述精确范围明确回复“授权”。唯一一次 `live --authorization V41_SCHEMA_CLARIFICATION_PROBE_3 --use-saved-key` 已执行并消费：保存的 DPAPI 凭据、`deepseek-flash`、`V38D04/V38D05/V38D07` 各生成一次，共 `3` 次真实 `generation`、语义复核 `0` 次，没有修字、重试、补跑或扩题。授权已消费，不得重跑。

报告 `artifacts/generation-three-20261221T101823124694Z.json`：`16,732` 字节，SHA-256 `d3bc19ce9f7665e8e258d122501fab3be3a9dc80ee8e0208693455114e4a1215`，状态 `completed`，计划与授权前探针冻结一致。主机接纳 `2/3`：

- `V38D04` 主机接纳。模型输出单一 `unresolved`、空依据组和一个 `follow_up`，`167` 字；第 `4` 个待确认事项写成“是否可改为范围较小、可调整的帮忙”，主题、全部 `4` 个事项和追问均通过，原始输出不含“一次性”或“一次”。整案规范渲染，没有解释段或锚点，自动改写 `0`。
- `V38D05` 主机接纳。模型输出单一 `proposal`，动作“和室友商量共同清理接水盘茶渍并约定可调整的分担方式”，原则 `G06`，规范渲染 `45` 字“可以先提议和室友商量共同清理接水盘茶渍并约定可调整的分担方式一次，之后再根据本人意愿调整。”；没有第二依据组或重复通用说明，自动改写 `0`。
- `V38D07` 整案以 `SLOT_INVALID` 拒绝，未渲染。模型这次用一个混合 `judgment` 同时引用 `V38D07E1`、`G02`、`G05`，`support_bundle=null`；数量锚点 `V38D07F1` 写成 `value=6`、`unit=minute`、`mode="remaining"`，模式已写对。只读逐组件检查显示 `direct`、引文锚点 `anchors[1]`、数量锚点 `anchors[2]` 分别通过；唯一失败是后续 `next.proposal.action`“先完成实验课签到，再向室友说明这次帮不上并商量替代办法”含有中文逗号并写成两个分句，触发 v40 原有 `action 夹带了独立分句或现实承诺` 的 `SLOT_INVALID`。局部通过不构成整案接纳。

只读 `analyze_result.py` 生成 `artifacts/post-run-analysis-v1.json`：`8,553` 字节，SHA-256 `aada707ad95934ec20768ee5f596125ae7dfc2dc620f0e702aa24ab9a68077f2`，记录完整验证、观察到的结构、逐组件诊断、规范渲染或轨迹、报告与台账摘要。它不调用模型、不修改报告、候选、提示或冻结源码；完整验证仍是唯一接纳边界。

三次请求输入 `4,703`、输出 `430` token，实际结算 `¥0.019269`。仓库外 `v41_schema_clarification_three_probe_budget_ledger.json` `2,028` 字节、SHA-256 `570fbe4b0e6a7d6e55e15975a06c7f896d767ecbf7364c56a3720506096ccbeb`，状态 `ready`、待核对 `0`、占款 `¥0.000000`；三条请求编号与报告一致且全部 `settled`。保守累计由已用 `¥48.416633`、剩余 `¥51.583367` 变为已用 `¥48.435902`、剩余 `¥51.564098`，台账数 `113→114`，历史两笔待核对保持。`¥0.260364` 是计划保守预留、`¥0.60` 是硬上限，二者都不是实际账单。

当前准确状态是“v41 唯一真实三题小样已完成并结算：主机接纳由同一三题 v40 的 `1/3` 变为 `2/3`；`V38D04` 不再写‘一次性’并被接纳，`V38D07` 的 `quantity.mode` 已正确写为 `remaining`，但整案改在其后续提议动作的逗号分句上以旧 `SLOT_INVALID` 失败关闭，`V38D05` 仍为单一提议、`45` 字”。两处目标形状都向预期方向变化，但仍是单一合成开发小样，不能写成修复已全面成功；没有独立语义复核、真人盲评、本人相似度或正式留出证据。授权已消费，按范围停止，不修字重跑、不追加 API、不自动创建 v42。
