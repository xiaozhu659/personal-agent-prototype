# 阶段 C：关系试衣间 v35 受控 Flash 表达执行准备

更新日期：2026-12-20

## 结论

关系试衣间 v35 在第一阶段离线表达合同之后，已补齐默认关闭的 `deepseek-flash` 生成/复核适配器、独立费用台账、DPAPI 延迟加载、单次失败关闭、预算门与仓库外分批证据捕获。它为后续真实表达小样提供了可冻结、可离线演练、未授权即拒绝的执行包，但没有执行真实调用，也没有取得真实调用授权。

本轮没有读取保存的 API Key、真实画像、私人答案或正式留出，没有访问真实模型网络，真实调用 `0`、真实费用增量 `¥0`。离线报告中的脚本运输报告外部调用 `36` 次只是假运输计数，真实网络计数明确为 `0`；脚本复核不判断中文语义，不能把自动接纳 `18/18` 写成自然度、语义保真、本人相似度或真实模型质量。

## 默认关闭的 Flash-only 端口

`v35/natural_adapters.py` 定义两个独立端口：

| 端口 | 固定模型 | 最多调用 | 单次输出上限 | 本轮保守预留 |
| --- | --- | ---: | ---: | ---: |
| `v35-decision-expression-deepseek-flash-generator` | `deepseek-flash` | 18 | 700 token | `¥0.568152` |
| `v35-decision-expression-deepseek-flash-reviewer` | `deepseek-flash` | 18 | 4096 token | `¥2.276784` |

两端共最多 `36` 次请求，生成与复核合计保守预留 `¥2.844936`，单端口和整轮硬上限均为 `¥3.00`。金额按请求字节与输出上限计算，是保守预留，不是实际账单。模型固定 `deepseek-flash`，不使用 Pro；两端端口、提示词、台账与调用独立，但仍是同一模型的二次调用，`same_model_two_call_review=true`、`review_model_independence=false`。

客户端复用已冻结 v25/v23 的运输、凭据加载、预算、台账和异常处理。未传入 v35 精确授权标记时 `live_enabled=false`，调用直接报 `LIVE_AUTHORIZATION_REQUIRED`，不读取凭据、不创建费用台账。额外或旧版授权标记在构造时即报 `AUTHORIZATION_INVALID`。

## 单案执行与证据

`v35/expression_execution.py` 只对主机已经固定的 v34 公开决定执行一次生成、一次严格候选解析和一次复核。公共 row 仅含案例/决定编号、行动类型、封存帧与候选摘要、`verdict`、主机标签代码、调度计数和布尔边界，不保存模型候选或复核正文；`host_suffix_appended=false`、`model_text_used_to_choose_labels=false`。

私有原文沿用 v24 DPAPI 证据格式，单文件最多 `8` 例。`18` 个案例因此拆为三批：

- `wording-evidence-batch-01.dpapi`：第 `1` 至 `8` 例；
- `wording-evidence-batch-02.dpapi`：第 `9` 至 `16` 例；
- `wording-evidence-batch-03.dpapi`：第 `17` 至 `18` 例。

离线演练只在系统临时目录中使用进程内假密文，写入、重载并校验三批证据后随临时目录删除，不产生仓库内明文或可用密文。真实 `live` 路径才使用当前用户 DPAPI，或由测试显式注入的假密文；公开报告不导出正文。

准备过程中修复了一处实际接线缺陷：外层执行器把已由运行器授权和建账的端口交给内层合同时，没有声明这是受控外部调用，导致脚本运输报告 `2` 次调用后合同以 `EXTERNAL_MODEL_CALL_INVALID` 拒绝全部案例，而运行器仍可能错误地写成完成。现在执行层显式向合同声明受控外部调用；同时把 `EXPRESSION_PROVIDER_INVALID`、`EXPRESSION_CALL_COUNT_INVALID` 和 `EXTERNAL_MODEL_CALL_INVALID` 加入运行器致命停止码。修复后同一临时冻结演练为 `18/18`，不是通过放宽候选、复核或标签规则取得。

## 计划、冻结与运行门

`v35/run_expression_development.py` 提供 `plan/freeze/offline/live`：

- `plan` 读取 v34 固定的 `18` 条公开决定，逐例计算生成 wire 请求和“最长 300 字气泡”复核上界请求的保守预留，列出端口、模型、调用数、案例摘要与预算。
- `freeze` 生成独立 v2 冻结，绑定投影案例、计划、授权标记、三批证据格式和 `15` 个源码/依赖摘要，记录 `real_model_calls_executed=0` 与 `live_requires_separate_authorization=true`。
- `offline` 用脚本生成与脚本复核运输走完整客户端、独立台账、逐案执行、三批临时证据与重载；它不需要套接字，不读取真实 Key，也不启用真实网络。
- `live` 要求精确标记 `V35_CONTROLLED_DECISION_EXPRESSION`，随后还要求显式 `--use-saved-key` 或测试注入读取器。错误授权、未选凭据、已有运行目录、已有任一独立台账、冻结无效/漂移、预算不足和计划超限均在读取 Key 前拒绝；运行目录与台账不覆盖、不重跑。

真实运行中，运输异常、响应或 usage 结构不可核实、模型编号错配、端口身份或调用计数不符均失败关闭，不继续下一例。运输或响应结构异常只尝试一次并进入 `pending_reconciliation`；错误模型进入 `blocked`。本版没有自动补跑、重试或追加调用。

## 本轮机器产物

v1 的 `development-run-v35.json`、`demo-summary-v35.json`、`development-freeze-v1.json` 均保持原哈希，没有重写。新增：

| 产物 | 大小 | 文件 SHA-256 |
| --- | ---: | --- |
| `v35/artifacts/development-freeze-v2.json` | 42,500 字节 | `fa39b379a85f9a08aca973591fad84627492f37d6ddbd12269897ccf554e5efa` |
| `v35/artifacts/offline-flash-development-rehearsal-v1.json` | 52,501 字节 | `61991b6837fb635dce57a17fdbef884eee4ce1e71e02ae365ef660ff61f4c1b8` |

v2 冻结格式为 `relationship-fitting-room-v35-decision-expression-freeze-v2`，内部 `freeze_sha256` 为 `2d1f45c9608fb4f09a2d819efdd2e92be6188a29628ede68e76cb7372bc2a8b3`。离线报告格式为 `relationship-fitting-room-v35-offline-flash-expression-rehearsal-v1`，状态 `completed`、致命错误为空：

- 案例 `18`，接纳 `18`、拒绝 `0`；
- 脚本生成运输 `18` 次、脚本复核运输 `18` 次，脚本报告外部模型调用 `36` 次；
- 真实网络调用 `0`、真实费用增量 `¥0`；
- 三批临时证据 `8/8/2`，候选原文与复核原文各捕获 `18`，冻结摘要绑定与重载校验通过；
- 两本临时演练台账均 `ready`，公开报告不含候选/复核正文、合成测试 Key 或 `Authorization`。

## 验证

关系试衣间 v35 第一阶段离线合同专项 `11/11`，本轮 Flash 执行准备专项 `11/11`，v35 相关源码与测试通过 `py_compile`；回归 v34 `12/12`。执行准备测试覆盖：

1. 计划严格为 `18` 例、最多 `36` 次请求，三个预算值精确匹配，端口身份独立且模型固定 Flash；
2. 实际 wire 生成请求仍不含私人 `basis`、`conditions`、`scope`、`labels`、边界结构、内部决定摘要，候选输出合同仍只有 `speaker_id` 与 `utterance_text`；
3. v2 冻结可重建，案例篡改、源码漂移和 v1 旧冻结冒充均拒绝，v1 三份产物哈希不变；
4. 两客户端默认关闭，调用报 `LIVE_AUTHORIZATION_REQUIRED`，测试凭据读取数与外部调用数均为 `0`，台账未创建；
5. `live` 对缺失、旧版和额外授权均在读取 Key、预算、冻结或创建目录前拒绝；未选凭据也拒绝；
6. 已有运行目录、已有台账和少 `¥0.000001` 的预算均在读取 Key 前拒绝；
7. 假运输完整 `live` 完成 `18/18`、生成/复核各 `18`、三批证据 `8/8/2` 捕获并重载、两本测试台账 `ready`，报告和密文字节均无合成 Key、`Authorization` 或原子正文；
8. 运输异常只尝试一次且不调用复核，进入 `pending_reconciliation`；usage 结构异常同样停止；错误模型进入 `blocked`，复核调用均为 `0`；
9. 禁用套接字仍可完成离线演练，临时证据库重载后删除，公开报告保持无正文。

## 边界与下一步

当前准确状态是：**v35 受控表达适配器与执行包已实现、已冻结、离线假运输通过，真实调用 `0`、真实授权未取得。** 离线 `18/18` 与假运输完整 `live` 只证明接线、门控、预算、台账、证据捕获和失败关闭，不证明真实 Flash 的中文自然度、逐原子保真、本人相似度或独立裁判能力；同 Flash 二次复核仍不独立。

下一步只有负责人另行明确批准模型、最多 `36` 次请求、范围与 `¥2.844936` 保守预留后，才可运行一次真实的 v35 受控表达开发小样。授权后仍按一次性开发运行执行，不自动重试、补跑或追加；真实接纳后还需导出另行获准的本机明文复核，再由负责人判断气泡质量。真实 Flash 自主决定行动、把表达接回 v34 完整多日时间线、SQLite、持久化工作台、分支重演、更多角色与场景都尚未实现。

本交付属于关系试衣间 v35，与仓库另一条线的“开源分身 v35”无关。
