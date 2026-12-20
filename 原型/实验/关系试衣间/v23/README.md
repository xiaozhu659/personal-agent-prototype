# 关系试衣间 v23：Flash-only 双端口自由措辞开发准备

更新日期：2026-12-19

v22 已经给出“含义帧 -> 自由措辞 -> 真实 v38 -> 语义复核”的离线合同，但没有真实请求端口。v23 在全新的隔离目录为下一轮小样补齐可冻结、可预算、可失败关闭的双端口运行器。

负责人随后明确：后续项目真实模型调用统一只用 Flash，不再使用 Pro。因此 v23 在尚未执行任何真实调用时，把原准备方案全部改为 `deepseek-flash`：

- 生成端固定 `deepseek-flash`，端口身份 `v23-deepseek-flash-generator`；
- 复核端固定 `deepseek-flash`，端口身份 `v23-deepseek-flash-reviewer`；
- 两端仍是独立端口，各有不同提示词、调用计数、风险预留和仓库外台账；
- 两次请求使用同一个模型，因此这是同模型二次复核，不是独立模型裁判，错误可能相关；
- `V22F01` 至 `V22F08` 原样复用，只允许每端每道题最多一次尝试，不自动重试、修复或覆盖报告。

准备和离线验证阶段没有真实模型调用，没有读取保存 Key、真实画像、私人答案或正式留出，费用增量为 `¥0`。随后负责人回复“授权”，本次按已冻结的 Flash-only v2 方案完成唯一一次真实开发运行；授权已消费，不得重跑或补跑。真实结果为 `8/8` 自动接纳、16 次请求全部结算、增量费用 `¥0.076572`，详见下文“真实开发结果”。

## 两个端口固定了什么

| 端口 | 模型与身份 | 最大输出 | 本轮最多调用 | 最坏保守预留 |
| --- | --- | ---: | ---: | ---: |
| 生成 | `deepseek-flash` / `v23-deepseek-flash-generator` | `700` token | `8` | `¥0.289842` |
| 复核 | `deepseek-flash` / `v23-deepseek-flash-reviewer` | `4,096` token | `8` | `¥1.150488` |
| 合计 | 同一 Flash 模型、两个不同端口 |  | `16` | `¥1.440330` |

生成提示词要求按封存含义帧自由措辞，并遵守 v22 给定的单条 `inference_text` 合同。实际 HTTP 请求来自 v22 `generation_request()`，不含隐藏固定原句或离线参考改写。

复核提示词要求逐原子判断蕴含，并报告范围、强度、说话者、现实承诺、新增声明和禁止蕴含。实际请求来自 v22 `review_request()`，不含隐藏固定原句。提示词明确说明这是同一 Flash 模型的第二次语义复核，不能自称为独立模型判断。v22 复核报告最多 8192 字节，常含中文逐原子说明；v23 将复核输出上限设为 4096 token，避免合法的长拒绝报告先被端口截断。截断本来也只会失败关闭，但会浪费已计费请求。

`flash_execution.py` 保留 v22 的含义帧、真实 v38、复核报告解析与绑定校验，同时强制生成与复核实际模型都必须是 `deepseek-flash`、端口身份必须不同。每个接纳结果显式写入 `same_model_two_call_review=true` 与 `review_model_independence=false`。

## 预算与冻结

生成请求由八道固定题唯一确定，计划按实际生成 HTTP 字节和 Flash 费率计算。复核正文取决于模型候选，无法在运行前确定，因此计划用 v22 允许的最长 300 字候选构造上界：

- 最短可被 JSON 扩大的字符按控制字符六字节转义计；
- `rendered_text` 加上 v22 固定不确定性；
- `candidate_digest` 固定为 64 个十六进制字符。

每道题的 4096-token Flash 复核预留以这个最坏合法序列化计算，八次合计 `¥1.150488`。运行器把实际 HTTP 请求逐个送进相同的 Flash 费率和风险乘数检查，两个端口仍分别结算。`¥1.440330` 是计划累计最坏预留，不是预计实际账单；实际费用由结算后的 token 用量写入独立台账。

默认台账在仓库外：

- `%LOCALAPPDATA%\DormAgent\v23_generation_budget_ledger.json`
- `%LOCALAPPDATA%\DormAgent\v23_reviewer_budget_ledger.json`

累计库存继续复用项目已有的保守读取方式，会把历史重叠台账相加并全额计入待核对请求。v21 的唯一真实调用记录和两笔历史待核对不会被改写或重跑。v23 台账格式兼容该库存读取器，两本台账使用不同的端口身份和台账路径；真实运行已创建并结算两本 v23 台账，生成台账 SHA-256 为 `FA7C0B181F3A4F4BDB41047ACBC847D1833E32718BC4CA50D6EEEA80B68347AF`，复核台账 SHA-256 为 `98ECDA5D8AD0E59C4161792279D9D6AA9FA5E4FCAB84889CE118CAE5EC398B9A`。

有效冻结文件是 `artifacts/development-freeze-v2.json`，文件 SHA-256：

`A71DE1D6922C38ED1FA3A338CDF078145E6C5B8484992FE51FD2F1C243D3C5CC`

内部规范摘要：

`591765b3375461a30103d65a98aa40e75f67a2292aff65e890965d93f52e5e44`

它绑定 v23 适配器、Flash 执行合同、运行器、v22 合同/开发题/离线夹具/冻结文件、v20 表达端口、v38 校验及公共凭据、模型配置和费用读取源码，共 `16` 个源码与依赖摘要。上游 v22 冻结文件 SHA-256 为 `A5BE2886BD60B21E90F33CB40F1A0358419726779D8660637E4B6DC69589342C`，内部摘要为 `3e92140ef145e36b8aff1475e7c63af868e8ae9d4839b7b9c38cc1db3fcd2e28`。

`artifacts/development-freeze-v1.json` 是未执行即废止的旧 Pro 准备记录，不再通过当前源码校验，不得用于真实调用。

## 调用门槛

构造客户端不读 Key、不创建台账、不建立连接。每次生成或复核必须依次通过：

1. 构造时只接受未授权关闭态或精确 `V23_CONTROLLED_FIDELITY_DEVELOPMENT`；
2. 运行执行合同时再次确认生成与复核实际模型都为 `deepseek-flash`，且端口身份不同；
3. 每端调用数不超过 `8`，每端累计风险预留不超过冻结计划；
4. 本次累计预算足以覆盖实际请求的风险预留；
5. 凭据延迟加载并校验格式，默认只从 Windows DPAPI 保存项读取；
6. 持久化台账先预留、再标记尝试边界；
7. 每次恰好发送一次 HTTP 请求，不自动重试。

运输异常、响应 envelope 无法解析或响应不确定时，本次请求标记为待核对并锁定该模型台账，后续不再尝试。返回模型不符或 usage 超过请求/输出上界时结算为未核实并锁定。`finish_reason` 不是 `stop` 时费用已结算，但候选被拒绝且不会重试。请求正文、响应正文、API Key 和 Authorization 头不进入审计或台账；审计只保存请求摘要、安全计数和预留金额。

真实命令必须另获负责人的明确计费授权。授权后才可使用保存的 DPAPI Key 运行一次：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\关系试衣间\v23\run_fidelity_development.py' live --freeze '.\原型\实验\关系试衣间\v23\artifacts\development-freeze-v2.json' --output "$env:LOCALAPPDATA\DormAgent\development\v23-fidelity-development\live-report-v2.json" --authorization V23_CONTROLLED_FIDELITY_DEVELOPMENT --use-saved-key
```

输出文件必须不存在；运行器不覆盖、不自动补跑。上面这条命令已经执行唯一一次并生成 `live-report-v2.json`，授权已消费；再次运行会在输出路径存在处拒绝。

## 离线验证

`offline` 使用脚本化假 HTTP 运输，把参考候选和脚本化“全部蕴含”报告包成符合 DeepSeek envelope 的本地响应，再驱动真实 v23 客户端类、各自台账、`execute_flash_case()` 与真实 v38。它证明 Flash-only 约束、适配器和失败关闭接线可工作，不调用模型，也不证明脚本参考候选或复核报告具有真实语义质量。

报告 `artifacts/offline-transport-rehearsal-v2.json` 文件 SHA-256：

`04EC06A0F79DD2545FB88FB3DB9744C6579E22D857CD8439CCB0D183E104104C`

结果：`8/8` 主机接纳，脚本生成运输 `8` 次、脚本复核运输 `8` 次，真实网络调用 `0`。报告中的 `16` 是合成运输尝试数，不是真实外部模型调用数；报告显式记录同模型二次复核、非独立模型裁判，以及脚本结果不是自然度或语义质量、脚本复核器不是 NLI 或真实模型。

专项测试 `16/16`，覆盖：

- 未授权客户端不读凭据、不读预算、不创建台账、不发送；
- 错误授权标记在构造时拒绝；
- 真实客户端通过 v22 生成、v38、复核和摘要绑定；
- 生成与复核实际模型都固定为 Flash，两个端口身份不同；
- 相同端口身份即使模型正确也在发送前拒绝；
- 生成请求不含隐藏原句或参考改写，复核请求不含隐藏原句；
- 两本 Flash 台账分别记录各自端口，累计库存能读取两本台账；
- 每端本轮或累计预算不足都在读 Key、建台账和发送前停止；
- 运输异常、畸形 envelope、模型不符、usage 越界、未完整结束均不重试；
- 待核对会锁定后续，模型/usage 异常会阻止下一调用；
- 假 HTTP 运输驱动真实客户端完成八题，整个测试禁止创建套接字；
- 运行器 fake transport 全流程报告不含 Key、Authorization 或候选正文；
- 冻结不覆盖、可检出篡改或漂移，并绑定 v22 上游；
- 授权门先于冻结、凭据、预算与输出检查；
- 运输不确定时运行器处理一题后停止，复核端不发送也未建台账。

回归结果：v22 `10/10`、v21 `11/11`、v20 表达生成端口 `7/7`、v38 `19/19`、主项目 `431/431`。v23 的 Python 文件通过 `py_compile`，`git diff --check` 无空白错误。

## 真实开发结果

负责人在准备交付后明确回复“授权”。运行前确认报告、两本 v23 台账均不存在，有效冻结和计划一致，然后使用保存的 DPAPI Key 与 `deepseek-flash` 执行一次：

- 运行状态 `completed`，八道 `V22F01` 至 `V22F08` 全部处理，自动接纳 `8`、拒绝 `0`。
- 生成 8 次、二次复核 8 次，共 16 次请求，全部结算；两本台账均为 `ready`、待核对 `0`、预留 `0.000000`。
- 生成实际结算 `¥0.027870`，复核实际结算 `¥0.048702`，合计增量 `¥0.076572`。
- 保守累计已用由 `¥44.804984` 增至 `¥44.881556`，剩余由 `¥55.195016` 降至 `¥55.118444`；历史两笔待核对保持原状。
- 每道题的实际生成与复核模型字段均为 `deepseek-flash`，端口身份不同；每行继续显式记录 `same_model_two_call_review=true`、`review_model_independence=false`。

仓库外报告为 `%LOCALAPPDATA%\DormAgent\development\v23-fidelity-development\live-report-v2.json`，大小 `18,366` 字节，SHA-256 `ED43AC20B8F6DB73AA04CFA7CA9E0716A8C549CC2EF0F17B9BC4AB34A879EC3E`。报告不含 Key、Authorization 或候选正文，只保存摘要、状态和安全计数。

`8/8` 自动接纳只说明这八个合成含义帧在本轮生成、真实 v38 与同模型二次复核下全部满足当前自动合同。报告不保存候选正文，因此不能据此逐题阅读措辞自然度或由人工独立复核语义；也不能把结果写成独立模型裁判、本人相似度、NLI 准确率、正式留出或生产验收。生成与复核同属 Flash，仍可能共享错误。本次授权已消费，不重跑同一冻结。

## 文件

| 文件 | 职责 |
| --- | --- |
| `fidelity_adapters.py` | Flash 生成和 Flash 复核客户端、提示词、HTTP envelope、双台账、风险预留与失败关闭 |
| `flash_execution.py` | 同模型双端口执行合同，显式标记同模型二次复核且不具模型独立性 |
| `run_fidelity_development.py` | 计划、冻结、离线假运输、精确授权的 live 运行器、脱敏报告 |
| `artifacts/development-freeze-v2.json` | 有效冻结：八题、上游 v22、Flash 双端口计划及 16 个源码/依赖摘要 |
| `artifacts/offline-transport-rehearsal-v2.json` | 假 HTTP 运输经真实客户端的 `8/8` 接线结果 |
| `artifacts/development-freeze-v1.json` | 已废止、未执行的旧 Pro 准备记录 |
| `artifacts/offline-transport-rehearsal-v1.json` | 已废止的旧 Pro 方案脚本演练 |
| `tests/test_fidelity_development_v23.py` | 16 项预算、凭据、运输、Flash-only、冻结、运行器和离线集成测试 |

## 下一步

v23 的唯一一次授权已经使用，当前不自动追加调用。下一步应先审视这次 `8/8` 自动接纳能支持什么、不能支持什么：它证明 Flash-only 双端口合同在八个合成含义帧上完成了一次真实接线与自动接纳，没有留下可供人工阅读的候选文本。若之后需要评价自然度、人工语义保真或同模型复核漏接纳，应在新的隔离版本中先设计可审查但不泄漏原句的证据保留方式、人工抽样协议与新的明确授权，不能修改旧报告、覆盖冻结或借用本次授权重跑。
