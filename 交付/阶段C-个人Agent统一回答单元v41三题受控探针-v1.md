# 阶段 C：个人 Agent 统一回答单元 v41 三题受控探针

日期：2026-12-21

## 决定与范围

v41 协议校准完成离线冻结后，负责人回复“继续”。按前几版惯例，本轮把“继续”落实为在独立目录 `原型/实验/开源分身/探针/v41-schema-clarification-three-v1/` 建成受控小样入口、假调用演练与冻结，不当作真实 API 授权，也没有沿用已消费的 v40 授权。

固定复用三道合成开发题 `V38D04/V38D05/V38D07`，模型 `deepseek-flash`，最多 `3` 次 `generation`，语义复核 `0` 次，程序请求上限 `3`。每题至多一次生成，不修字、不重试、不补跑、不扩题，不读取真实画像、私人答案或正式留出。保守预留 `¥0.260364`，自设硬上限 `¥0.60`；预留比 v40 的 `¥0.234444` 高，是因为生成提示增加了 v41 协议校准说明、输入更长，二者都不是实际账单。

探针只调用冻结的 `v41_protocol.GENERATION_PROMPT`（v40 原文加 `SCHEMA_CLARIFICATION`），主机仍是 v40 原代码。报告保存原始候选、主机接纳码、规范渲染和 `answer_trace`，不自动改写，不把提示说明当作模型已遵守。

## 硬门与隔离

`run_probe.py plan` 只读核验 v41 与 v40 冻结、v41 生成提示摘要和 v38 累计回归门，打印计划，不读取 Key、预算或创建报告。

`run_probe.py live` 需要精确标记 `V41_SCHEMA_CLARIFICATION_PROBE_3` 和 `--use-saved-key`。未带标记实测返回 `POINT_DENIED`、退出码 `2`，发生在读取保存 Key、累计预算或创建输出之前；`execute(authorized=False)` 同样失败关闭。传入已消费的 `V40_UNIFIED_ANSWER_PROBE_3` 会被参数解析以退出码 `2` 拒绝。若未来单独授权，只能使用保存的 DPAPI 凭据和独立台账 `v41_schema_clarification_three_probe_budget_ledger.json`，不得复用 v40 授权或台账。

冻结授权前，`V41_SCHEMA_CLARIFICATION_PROBE_3` 只是程序门名，不构成授权。

## 离线假调用演练

假调用只产生三次 `generation`，每次传入 v41 生成提示，并以 v40 手写合同夹具验证报告接线：

- 三条手写夹具 `3/3` 经 v40 原主机接纳，非法候选 `0`；直接回答类型 `judgment 1 / proposal 1 / unresolved 1`，`support_bundle` 均为空，下一出口 `follow_up 2 / none 1`，可见解释段最少 `0`、最多 `1`、合计 `1`，事实锚点合计 `2`，主机自动改写 `0`，语义复核调用 `0`。
- 真实失败形状对抗夹具：`V38D04` 的待确认事项追加“能否改为一次性、可调整的帮忙或提出替代办法”后仍整案 `VALIDATION_INVALID`；`V38D07` 的 `mode` 改为 `duration_before_event` 后仍整案 `QUANTITY_INVALID`。两条原始候选原样保存在报告行里，没有渲染、`answer_trace` 或自动修正；同轮 `V38D05` 仍以 `32` 字原样接纳，合计主机接纳 `1/3`。
- 旧 `{"claims": [], "follow_up": null}` 形状反例 `3/3` 以 `CANDIDATE_SHAPE` 拒绝，没有渲染、结构轨迹或复核。

这些只是探针接线、提示传递和主机失败关闭的离线证明，不是模型在 v41 下的真实行为。摘要固定记录 `host_acceptance_is_not_semantic_quality=true`、`trace_counts_do_not_score_naturalness=true`、`schema_clarification_is_not_host_relaxation=true`。

## 测试与冻结

探针专项 `10/10`，覆盖三次生成计划、保守预留与上限、v41 提示由 v40 原文加说明组成、假调用结构轨迹、两条真实失败形状仍失败关闭且候选未改、旧形状拒绝、未授权不读 Key、缺标记拒绝、已消费 v40 标记被参数解析拒绝、冻结确定性与防篡改、落盘冻结与源码一致。`run_probe.py`、`probe_freeze.py`、`test_run_probe.py` 通过 `py_compile`；v41 合同专项 `10/10`、v40 原探针专项 `7/7` 保持通过。

冻结 `原型/实验/开源分身/探针/v41-schema-clarification-three-v1/artifacts/probe-freeze-v1.json`：格式 `v41-schema-clarification-three-probe-freeze-v1`，`2,413` 字节，文件 SHA-256 `b621a2b6b3e8b3fc5e744a31dae47916db8993350068857e0b58df1ca14d8362`，冻结点 `20261221T101620043671Z`，保持 `real_authorization_granted=false`、`real_model_calls=0`、`network_requests=0`、`fee_delta_cny=0`。

冻结计划绑定 v38 冻结 `c0bb1608d0c922f7bcec73f177898fd988f6b895322b9b26d7836225eb884011`、v39 冻结 `4e13948442da23e0dd27df62da9a0422e5523d8fb93be5a37774b3fef588931e`、v40 冻结 `9a512a7d4bb647444b76011dac6089083f0d951fac7fa6f4e32998c605ace7dc`、v41 冻结 `ba2ea69a2c2195364505b46423bae21e30a86dadfa79aeb118d934b3f14d76d6`、v41 生成提示 `508343660d05603e0fd55d6841c2ccc7b2b8be42d18f4199dbe912d74edc2211`、追加说明 `f196e068358a1b5546edcffe5a1dd3c962e7019bdbf72bddb23f98eae2557a63`，以及探针源码摘要。

## 费用、边界与下一步

本轮真实模型调用 `0`、网络请求 `0`、保存 Key 读取 `0`、真实画像或正式留出读取 `0`、费用增量 `¥0`。没有 v41 真实报告、台账或模型输出，累计保守账保持已用 `¥48.416633`、剩余 `¥51.583367`，历史两笔待核对不变。未修改 v0 至 v41 的冻结源码、v40 探针、已消费授权或关系试衣间文件。

当前准确状态是“v41 提示修订与三题受控探针均已离线冻结，硬门、假调用和旧失败形状失败关闭已验证；真实效果未知”。若负责人随后针对保存的 DPAPI 凭据、`deepseek-flash`、固定三题各一次生成、零复核、最多 `3` 次请求、保守预留 `¥0.260364`、硬上限 `¥0.60` 明确授权，唯一一次 live 才可消费 `V41_SCHEMA_CLARIFICATION_PROBE_3`。运行后仍需人工逐题阅读原始候选与失败码；即使主机接纳提高，也不等于自然度、语义忠实、本人相似度、独立裁判或正式留出通过。详见 [探针 README](../原型/实验/开源分身/探针/v41-schema-clarification-three-v1/README.md)、[探针冻结](../原型/实验/开源分身/探针/v41-schema-clarification-three-v1/artifacts/probe-freeze-v1.json)及 [v41 README](../原型/实验/开源分身/v41/README.md)。
