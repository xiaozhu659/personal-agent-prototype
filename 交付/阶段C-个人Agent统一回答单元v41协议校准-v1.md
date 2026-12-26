# 阶段 C：个人 Agent 统一回答单元 v41 协议校准

日期：2026-12-21

## 背景与决定

v40 唯一一次三题真实小样主机接纳 `1/3`：`V38D05` 以单一 `43` 字提议被接纳；`V38D04` 因未决 `checks` 第 `4` 项里的“一次性”以 `VALIDATION_INVALID` 拒绝；`V38D07` 因数量锚点 `mode="duration_before_event"` 以 `QUANTITY_INVALID` 拒绝。两例失败都是模型在新结构里没有写对旧合同已有的字段取值或措辞边界。

负责人要求修复这些问题后，在全新 `原型/实验/开源分身/v41/` 只修订模型可见的生成前提示，不改主机验证。本决定用于明确 v41 的范围：把两处说明缺口补在生成之前，主机仍按 v40 原代码逐项核验，失败就失败关闭，不自动修字、不自动改枚举、不放宽边界。

## 改动内容

`v41_protocol.py` 的 `GENERATION_PROMPT` 由冻结的 `V40_GENERATION_PROMPT` 原文加一个空行（`\n\n`）再追加 `SCHEMA_CLARIFICATION` 组成，v40 原文保持逐字前缀。追加说明只做两件事：

1. 写清 `quantity.mode` 只能精确写 `remaining` 或 `after`，分别说明主机渲染为“距离……还有……”和“……将在……后开始”；明确指出 `mode` 不是 `facts.role`，不得填 `duration_before_event` 等角色名或自然语言说明，`value`、`unit`、`fact_id` 必须与同一 `fact` 完全对应。
2. 写清 `topic`、`checks`、`follow_up`、`proposal.action` 是自由槽位：可以复述题面、确认资料或 `facts` 已明确给出的同一数量或频率，但不得自行新增任何数量、时长、金额、日期、次数或固定频率，点名“一次”“一次性”“两次”“每天”“每周”“每月”；询问缺口用“多少”“是否”等不含具体值的问法；表达临时、可调整、范围小的帮忙改用“可调整的帮忙”“范围较小的帮忙”等措辞；`direct.proposal` 的“一次”由主机模板渲染，`action` 自身不写。

`direct.judgment.text` 等解释性正文的来源与数字边界没有改动，这次校准没有为它新增数字许可。

## 主机严格性保持不变

v41 的 `validate_candidate`、`render_candidate`、`render_validated`、`answer_trace` 四个入口直接重新导出 v40 原函数，测试以对象身份核对。没有 v41 版验证分支、自动改枚举、自动删“一次性”或任何放宽。对照结果：

- 三个 v40 合法夹具 `V38D04/V38D05/V38D07` 经 v41 入口的轨迹与 v40 完全一致。
- 按真实输出复现的 `V38D04` 失败形状仍以 `VALIDATION_INVALID` 拒绝；`V38D07` 的 `duration_before_event` 形状仍以 `QUANTITY_INVALID` 拒绝。
- `remaining` 与 `after` 都仍合法且原样渲染，主机不替模型改选；`V38D05` 的单一提议仍是 `43` 字原样。

这证明主机没有被改松，也证明修复只存在于提示层；它不证明模型在新提示下会遵守。

## 测试与冻结

v41 专项 `10/10`，覆盖提示前缀与两条校准内容、两种数量模式含义、四个入口对象身份、三个夹具轨迹不变、两个真实失败形状仍失败关闭、两种合法模式不被自动改写、`D05` 提议形态不变、冻结确定性与防篡改、落盘冻结与当前源码一致。v40 原专项 `24/24` 与 v40 冻结 `verify` 复跑通过，v38 累计回归门保持 `21/21`。

冻结 `原型/实验/开源分身/v41/artifacts/development-freeze-v1.json`：格式 `v41-schema-clarification-freeze-v1`，`7,061` 字节，文件 SHA-256 `ba2ea69a2c2195364505b46423bae21e30a86dadfa79aeb118d934b3f14d76d6`，冻结点 `20261221T101300541883Z`，绑定 `50` 个源码或依赖摘要。生成提示 SHA-256 `508343660d05603e0fd55d6841c2ccc7b2b8be42d18f4199dbe912d74edc2211`，追加说明 SHA-256 `f196e068358a1b5546edcffe5a1dd3c962e7019bdbf72bddb23f98eae2557a63`，v40 旧冻结文件 SHA-256 `9a512a7d4bb647444b76011dac6089083f0d951fac7fa6f4e32998c605ace7dc`，`host_validation_source="v40_protocol_unchanged"`。

冻结对照：合法 v40 夹具 `OK`，D04“一次性”形状 `VALIDATION_INVALID`，D07 未登记模式 `QUANTITY_INVALID`，`host_still_rejects_both_real_failure_shapes=true`。冻结记录 `real_authorization_granted=false`、`real_model_calls=0`、`network_requests=0`、`fee_delta_cny=0`。

## 费用、范围与结论

本轮真实模型调用 `0`、网络请求 `0`、保存 Key 读取 `0`、真实画像或正式留出读取 `0`、费用增量 `¥0`；累计保守账保持已用 `¥48.416633`、剩余 `¥51.583367`，历史两笔待核对不变。未新增真实探针、报告或台账，未修改 v0 至 v40、关系试衣间的源码、冻结、报告和已消费授权。v40 专项与冻结复跑只是只读验证，不构成对已消费授权 `V40_UNIFIED_ANSWER_PROBE_3` 的重跑。

v41 的准确状态是“两处生成提示缺口已离线修订、测试并冻结，主机严格性与合法夹具轨迹不变；尚无 v41 真实模型结果”。模型在 v41 下是否稳定写对枚举、是否改用不含数量或频率的措辞、改写后是否自然完整，仍未知。若要验证，需在独立探针目录另建受控入口并冻结新范围，再单独取得授权；不能从本轮“修复”推定 API 授权。详见 [v41 README](../原型/实验/开源分身/v41/README.md)及[冻结记录](../原型/实验/开源分身/v41/artifacts/development-freeze-v1.json)。
