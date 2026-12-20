# 关系试衣间 v39：单案单行动最小真实烟雾

更新日期：2026-12-20

v39 是建立在冻结 v38 决策合同与 Flash-only 客户端之上的薄烟雾层，不是新的决策引擎。它只为一个行动机会提供受控真实调用：首案 `V38D01` 的行动者 `synthetic-sutang` 最多尝试一次生成；只有候选完整解析通过，才允许加载复核端并最多调用一次。负责人明确批准这一次最小范围后，唯一一次真实运行已经执行并消费授权，状态为 `stopped`，失败码 `DECISION_BASIS_INVALID`。

本版属于关系试衣间 v39，与“开源分身”无关。v39 未修改 v0 至 v38、旧冻结、旧台账或仓库外旧证据。

## 获准范围

- 外层精确授权标记：`V39_MINIMAL_DECISION_SMOKE`；调用已冻结 v38 客户端时由 v39 运行器映射为 v38 自有标记，不改变 v38 源码。
- 案例：仅 `V38D01`「熄灯后的机械键盘时段」；行动者：`synthetic-sutang`。
- 限制：`max_rounds=1`、`max_decisions=1`，只允许一个行动机会。
- 生成：`deepseek-flash`，最多 `1` 次，输出上限 `2,400` token，保守预留 `¥0.284088`。
- 复核：`deepseek-flash`，最多 `1` 次，输出上限 `1,536` token，保守预留 `¥0.329184`；只在候选完整解析成功后加载复核端。
- 合并上限：最多 `2` 次请求，保守预留 `¥0.613272`。
- 真实路径使用保存的当前用户 DPAPI Key，只写仓库外新运行目录与独立 v39 台账；不回退 v38 完整 `48` 次计划。

上述金额是按请求字节和输出上限计算的保守预留，不是实际账单。

## 真实运行结果

唯一一次运行位于仓库外 `%LOCALAPPDATA%\DormAgent\development\v39-minimal-decision-smoke\run-1`，运行编号 `0afef0f2bb31c6684665b15b5403ee60`。

| 项目 | 实际结果 |
| --- | --- |
| 状态 | `stopped` |
| 致命码 | `DECISION_BASIS_INVALID` |
| 失败阶段 | `candidate_parse`，发生在复核和主机决定接纳之前 |
| 决定尝试 | `1` |
| 生成运输尝试 | `1`，凭据来源 `saved_dpapi` |
| 复核运输尝试 | `0`，凭据来源 `not_loaded` |
| 模型复核接纳 | `0` |
| 主机接纳行动 | `null` |
| v33 主机完成决定 | `0` |
| v33 宿主影子外部调用 | `0`，只是冻结 v33 引擎的宿主影子值 |
| 底层外部模型调用 | `1` |

公开报告没有候选正文。冻结解析器只有在候选通过严格 JSON、顶层形状、行动与先前字段校验后才会进入 `_parse_basis`，因此 `DECISION_BASIS_INVALID` 表明问题落在 `basis` 结构校验；公开报告不足以确定是条数、键集合、来源枚举、标识还是文本中的哪一项。生成原文已保存在仓库外 DPAPI 证据中，本轮没有导出或读取明文。

`smoke_action_opportunity_completed=true` 只表示唯一的一次行动机会已留下记录，不表示行动成功。`automatic_scripted_acceptance_is_not_semantic_quality=false` 表示这次 live 运行没有使用离线脚本自动接纳；本次脚本或自动接纳同样为 `0`。离线演练中的脚本 `ask` 不是本次真实输出，真实 `host_validated_action` 为 `null`。

## 费用与证据

唯一一次生成请求使用输入 `1,232` token、输出 `131` token，实际结算 `¥0.005268`，低于单次 `¥0.284088` 保守预留。生成台账状态 `ready`、待核对 `0`、当前预留 `¥0.000000`；复核台账没有创建，因此没有复核调用或费用。

保守预算清单从运行前已用 `¥45.262040`、剩余 `¥54.737960`，变为运行后已用 `¥45.267308`、剩余 `¥54.732692`；历史两笔待核对记录保持。实际请求次数上限已由这一次尝试消费，失败不恢复授权。

仓库外 `run-1/decision-evidence-batch-01.dpapi` 保存 `1` 条尝试并重载校验通过：生成原文捕获 `1` 份，复核原文 `0` 份，后者因候选未通过解析而未请求。报告记录 `plaintext_exported=false`；本轮文档不含候选正文、Key、Bearer 或 `Authorization`。

## 无需新增调用即可确认的合同问题

本次公开失败码与冻结代码中的一个模型可见合同缺口相互吻合：

- 生成请求的 `output_contract.basis_sources` 写的是 `own_private_fact` 与 `existing_public_decision`，没有给出每个 `basis` 元素的键集合或枚举映射。
- 实际 `_parse_basis` 要求每个元素精确包含 `source_kind`、`source_id`、`epistemic_status`、`statement`，且 `source_kind` 只能是 `own` 或 `public`。
- 生成系统提示只说明依据应逐字来自自己的事实或既有公开决定，没有把上述嵌套对象形状和 `own/public` 枚举完整写给模型。

因此可以确认“模型可见合同对 `basis` 欠说明，且来源说明用词与解析器实际枚举不同、没有给出映射”；仅凭公开报告，不能断言真实候选具体写错哪一项。是否本机解密原文做零 API 复核，须由负责人另行明确允许。即使不复核原文，也应先在新隔离版本把结构、键、枚举、来源编号引用方式和逐字约束写入模型可见合同，再另行授权新的单行动烟雾；不得修字、兼容、重试或重放本次原件。

## 文件与产物

| 文件或产物 | 说明 |
| --- | --- |
| `run_decision_smoke.py` | 单案单行动烟雾运行器，含 `plan/freeze/offline/live` |
| `tests/test_decision_smoke_v39.py` | 授权、预算、单行动限制、条件复核、证据与旧产物回归 |
| `artifacts/development-freeze-v2.json` | 真实运行采用的冻结；`3,523` 字节，文件 SHA-256 `8d98bce52a88bb5f0cef3bcc4d829681f25769eb36679778701b43727f02bd70`，内部摘要 `6be21fba225b7c99efa14f8c3ecc660c60fdab890f3113ffc90d1c6b4b9c57f2` |
| `artifacts/offline-development-rehearsal-v2.json` | 授权前离线基线；`5,194` 字节，文件 SHA-256 `21da572e81c5c56a87f5bab2d07bf6f2d90751c7a53b9ca8c1b225dbc6d60569`；脚本生成/复核各 `1`、接纳 `1`、脚本行动 `ask`，真实网络 `0` |
| `artifacts/development-freeze-v1.json` | 修正 live 报告标注前的历史冻结，未用于真实调用，不覆盖 |
| 仓库外 `run-1/live-report-v1.json` | `6,413` 字节，SHA-256 `1785c4be36d9700e5e94a2f5bcf4f611e72424a66411f63c45a3c02c1f8e5238` |
| 仓库外 `run-1/decision-evidence-batch-01.dpapi` | `2,070` 字节，SHA-256 `3f56c3817917aa012de546fece88fe7ab6b752d4722e9a05fb72e4507d905d9d` |
| `%LOCALAPPDATA%\DormAgent\v39_decision_smoke_generation_budget_ledger.json` | `814` 字节，SHA-256 `cc91a1fe134f145ac431e0117901cbbf2fcb36421c0fb99a6dc8fe09914e5375` |
| `%LOCALAPPDATA%\DormAgent\v39_decision_smoke_reviewer_budget_ledger.json` | 未创建 |

v2 冻结绑定 v38 冻结文件 SHA-256 `7ac9a198dd93a3f98e8814f6a7c7bea548ebbfcc25b2c2629e730e5b633a9b0c` 与内部摘要 `503cb529918fb598712ef49533f9641324cd7ddd3e2a5cea68059cc0600edc5f`。授权前专项 `8/8`、`py_compile` 与 v38 回归 `20/20` 通过；离线禁网演练在恰好一个行动尝试后停止，假运输验证成功形状为生成 `1`、复核 `1`，小写 `reason_code` 失败形状为生成 `1`、复核 `0`。

## 当前状态

准确状态是：**v39 单行动真实烟雾已执行一次，生成 `1`、复核 `0`、接纳 `0`，因 `DECISION_BASIS_INVALID` 在候选解析阶段失败关闭，授权已消费。** 本次证明真实运输、原文捕获、费用结算、条件复核门和严格失败关闭能工作，也确认 v38 所补的 `reason_code` 大写规则这次没有先触发失败；它不证明真实行动选择、逐字依据、边界判断、同模型复核质量、自然度、本人相似度或生产验收。

默认 v39 台账和 `run-1` 已存在，不得删除、覆盖、重试或补跑。v38 自有默认台账仍未创建，完整 `48` 次运行未获授权。下一步优先做零 API 的 v40 合同对齐与离线测试，不扩大真实调用；若需先看本次原文，则另取本机明文复核许可。
