# 关系试衣间 v40：basis 模型可见合同对齐与单行动真实烟雾

更新日期：2026-12-20

v40 在全新隔离目录中修订 v38/v39 暴露的 `basis` 合同缺口，并用一次最小真实烟雾验证。它不是新的决策算法：仍由冻结 v33 主机负责协商与二次校验，v40 只把结构化依据究竟长什么样明确写给模型，同时保持解析器和主机严格拒绝错误形状。

负责人回复“继续修改 然后授权”后，先完成本版离线修改、测试和冻结，再据此执行唯一一次 v40 真实烟雾。该次授权只覆盖 `V40D01` 的 `synthetic-sutang` 一个行动机会，最多生成 `1` 次且仅当候选完整解析后允许复核 `1` 次；实际生成 `1`、复核 `0`，授权已消费。v38、v39 的源码、冻结、台账与仓库外证据未修改。

## 修改内容

- `decision_contract.py` 删除含糊的 `basis_sources: own_private_fact / existing_public_decision`，改成结构化的 `output_contract.basis`：数组 `1..3` 项，每项必须且只能含 `source_kind`、`source_id`、`epistemic_status`、`statement`，不允许额外字段。
- `source_kind` 的模型可见枚举只有 `own` 与 `public`。`own` 引用当前行动者自己的 `private_state.facts`：`source_id` 复制 `fact_id`，`epistemic_status` 复制该 fact 的状态，`statement` 逐字复制完整 `text`。`public` 引用 `public_history` 已有行动：`source_id` 复制 `decision_id`，`epistemic_status` 必须是 `public_record`，`statement` 逐字复制该行动的 `public_summary`、`question` 或 `boundary.text` 之一。
- 请求明确要求不得改写、概括、截断、补充或拼接；同一 `source_kind + source_id` 不能重复。模型若输出旧描述值 `own_private_fact` 或 `existing_public_decision`，解析器仍以 `DECISION_BASIS_INVALID` 拒绝。
- `natural_adapters.py` 的生成系统提示同步写入上述完整结构、四键、枚举、来源绑定与逐字规则；请求重建继续按 v40 合同逐字段重建并比对，任何合同改写以 `DECISION_REQUEST_INVALID` 失败关闭。
- `controlled_provider.py`、`offline_ports.py`、`decision_evidence_vault.py`、`run_decision_development.py` 与 `cases.py` 为隔离后的 v40 身份；没有放宽 `_parse_basis`、v33 `_validate_basis`、模型复核或主机校验。`V40D01` 至 `V40D06` 的场景内容与 v38 对应开发集相同，只变更隔离版本命名。

## 离线验证与预算

v40 专项 `13/13`、v38 回归 `20/20`、v39 回归 `8/8`，九个 v40 Python 文件通过 `py_compile`。专项覆盖：

- 模型实际收到的系统提示和用户 JSON 都含完整 `basis` 结构、四键、`own/public` 枚举及旧值禁用说明。
- 精确形状可由严格解析器接纳；旧枚举、额外键、缺键、错误容器均继续报 `DECISION_BASIS_INVALID`。
- 篡改请求中的枚举或换回旧 `basis_sources` 会在重建时以 `DECISION_REQUEST_INVALID` 拒绝。
- 即使脚本复核返回接纳，主机仍以 `BASIS_OWN_SOURCE_REWRITTEN` 拒绝被改写的依据。
- 禁网离线烟雾只完成一个行动机会：脚本生成 `1`、复核 `1`、接纳 `1`、脚本行动 `ask`、停止原因 `decision_budget_reached`、真实网络 `0`。该 `ask` 是离线夹具，不是真实输出。
- v40 完整六案离线兼容演练仍完成 `6/6` 案、`19` 个决定、脚本接纳 `19/19`、真实网络 `0`；它只证明新合同未破坏接线，不证明真实模型正确率。
- 授权错误、缺凭据、已有目录或台账、预算不足、仓库内运行目录均在读取 Key 前拒绝；冻结可检出篡改和源码漂移；v38/v39 旧产物哈希保持不变。

完整依据结构使六案通用生成请求字节上界从 v38 的 `37,748` 增至 `39,877`。v40 最小烟雾按该单请求上界计算：

| 项目 | v40 计划上限 |
| --- | ---: |
| 生成 | `1` 次，最多 `39,877` 字节，输出上限 `2,400` token |
| 复核 | 条件允许 `1` 次，最多 `48,720` 字节，输出上限 `1,536` token |
| 生成保守预留 | ¥0.296862 |
| 复核保守预留 | ¥0.329184 |
| 合并保守预留与本轮硬上限 | ¥0.626046 |

这些是按请求字节和输出上限得到的保守预留，不是实际账单。v40 完整六案计划若将来另获授权，24 次决定的合并保守预留为 `¥15.025104`，v40 程序硬上限设为 `¥16.00`；v40 完整 `live` 未取得授权、没有执行，两本完整运行默认台账均不存在。

## 唯一一次真实烟雾

真实运行位于仓库外 `%LOCALAPPDATA%\DormAgent\development\v40-minimal-decision-smoke\run-1`，编号 `13f6103a07e1a926633510b22361fa8b`。

| 项目 | 实际结果 |
| --- | --- |
| 状态 | `stopped` |
| 致命码 | `DECISION_TEXT_INVALID` |
| 失败阶段 | `candidate_parse`，发生在复核和主机决定接纳之前 |
| 决定尝试 | `1` |
| 生成运输 | `1`，凭据 `saved_dpapi`，请求与响应模型别名均为 `deepseek-flash` |
| 复核运输 | `0`，凭据 `not_loaded` |
| 模型复核接纳 | `0` |
| 主机行动 | `null` |
| v33 主机完成决定 | `0` |
| v33 宿主影子外部调用 | `0`，只是冻结 v33 引擎的宿主影子值 |
| 底层外部模型调用 | `1` |

`DECISION_TEXT_INVALID` 是冻结解析器通用 `_exact_text` 校验的错误码，可能来自条款、问题、边界、依据字段或公开摘要等任一处，可能发生在依据解析之前或其中。脱敏报告没有字段级诊断，因此不能声称 `basis` 已经通过，也不能断言某句文本过长、为空或含非法空白。可以确认的是：候选没有生成完整可解析决定，复核端没有被加载，真实行动未被接纳。本轮没有读取或导出仓库外 DPAPI 明文。

## 实际费用与证据

唯一一次生成使用输入 `1,733` token、输出 `145` token，实际结算 `¥0.006939`，低于单次 `¥0.296862` 保守预留。生成台账 `ready`、待核对 `0`、预留 `¥0.000000`；默认复核台账未创建。保守累计由已用 `¥45.267308`、剩余 `¥54.732692`，变为已用 `¥45.274247`、剩余 `¥54.725753`；历史两笔待核对记录保持。实际费用只增加 `¥0.006939`，但一次真实请求的授权已消费，失败不恢复。

仓库外单批证据保存 `1` 条尝试并重载通过：生成原文 `1` 份，复核原文 `0` 份，`plaintext_exported=false`。公开报告与仓库文档不含候选正文、Key、Bearer 或 `Authorization`。

## 封存产物

| 产物 | 大小 | 文件 SHA-256 |
| --- | ---: | --- |
| `artifacts/development-freeze-v1.json` | 5,527 字节 | `a380d5dbd2b36d512e331f41cc04ab5830ad792edb3d0ca5e9fba0153091c2a0` |
| `artifacts/offline-development-rehearsal-v1.json` | 5,295 字节 | `4a47992e5083f6bcc8e2776f4607aec4166fc824ee19abc8632ac2685bf22cd9` |
| 仓库外 `run-1/live-report-v1.json` | 6,512 字节 | `52bd882e0f79c063d556546d17e2a3f66245b210318174f4c52be51d8cf28afd` |
| 仓库外 `run-1/decision-evidence-batch-01.dpapi` | 2,118 字节 | `e714f21d7278787aa4f4fb78ef41135656fcdc9d20e9ed0b20dc1847affc7cea` |
| `%LOCALAPPDATA%\DormAgent\v40_decision_smoke_generation_budget_ledger.json` | 814 字节 | `b019f16254fad50518a8f378d97f4e7d734eb1a7b24654fa43f7da55e9e7732f` |
| `%LOCALAPPDATA%\DormAgent\v40_decision_smoke_reviewer_budget_ledger.json` | 未创建 | 不适用 |

冻结内部摘要为 `e426bbfd310af52c3f50bcc37491762a8ef2ebc0821217f3703d5d58be1f1121`，绑定 18 个源码/依赖摘要、单案文档和完整单行动计划。离线报告 `evidence.reloaded_verified=true`，其脚本行动 `ask` 不得写成真实结果。

## 当前状态与下一步

准确状态是：**v40 已补齐 `basis` 的模型可见结构、枚举与绑定规则，离线测试和冻结通过；随后唯一一次真实小样生成 `1`、复核 `0`、接纳 `0`，因通用 `DECISION_TEXT_INVALID` 在候选解析阶段失败关闭，授权已消费。** 这证明真实运输、结算、证据保存与严格失败关闭再次工作，不证明模型已稳定遵守合同、依据正确、行动合理或具备语义质量。

v40 默认生成台账和仓库外 `run-1` 现已存在，不得删除、覆盖、重试或补跑；v40 完整六案运行未获授权。只靠改合同加一次盲测仍没有定位到具体非法文本字段，下一步若继续修改，应先取得对本轮 DPAPI 候选的本机只读明文诊断许可，或至少先做覆盖其余嵌套字段的离线合同审计与更细的脱敏失败诊断设计；在没有字段级证据前，不应再花 API 猜改或扩大调用次数。明文诊断本身调用模型 `0` 次、费用 `¥0`，但会读取真实模型原文，须另行明确授权。
