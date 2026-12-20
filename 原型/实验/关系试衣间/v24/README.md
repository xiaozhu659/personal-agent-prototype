# 关系试衣间 v24：受控措辞证据与人工复核准备

更新日期：2026-12-19

v23 的真实 Flash-only 小样已经完成，但它的公开报告为了脱敏只保存摘要、状态和计数，没有保存模型候选正文与复核原始响应。因此，现有 v23 报告可以证明自动合同接纳 `8/8`，却不能支持逐题阅读措辞、人工判断自然度或检查同模型复核是否漏接纳。

v24 在全新的隔离目录只补这一层：在不改变 v23 合同、题集、模型和预算边界的前提下，把模型原始响应收进当前 Windows 用户的 DPAPI 加密证据库；公开报告继续脱敏；只有人工显式确认后，才另外导出一份完全离线、含明文的复核 HTML。

准备阶段只完成离线实现、冻结和演练。当时没有执行 `live`，没有读取保存 Key、真实画像、私人答案或正式留出，没有创建真实 v24 台账，真实外部模型调用为 `0`，费用增量为 `¥0`。准备交付后，负责人对建议范围回复“授权”；唯一一次 v24 真实运行已完成，授权已消费，不得重跑或补跑，结果见下文“真实开发结果”。

## 复用与新增边界

v24 原样复用 v23 与 v22 的八道 `V22F01` 至 `V22F08` 开发题和含义帧，不新增题、不改提示词、不放宽语义合同。两端仍固定为 Flash：

| 端口 | 模型与身份 | 最多调用 | 每次输出上限 | 最坏预留 |
| --- | --- | ---: | ---: | ---: |
| 生成 | `deepseek-flash` / `v23-deepseek-flash-generator` | `8` | `700` token | `¥0.289842` |
| 复核 | `deepseek-flash` / `v23-deepseek-flash-reviewer` | `8` | `4096` token | `¥1.150488` |
| 合计 | 同模型二次复核，不具模型独立性 | `16` |  | `¥1.440330` |

`evidence_vault.py` 定义严格的证据载荷，只允许 Flash 双端口元数据、连续题号、摘要和受大小限制的捕获内容。当前 Windows 用户 DPAPI 加密整个证据对象，写入使用独占临时文件、`flush`、`fsync` 和原子替换；损坏、摘要不符或字段被改动时解密后校验失败。

`audited_execution.py` 用捕获包装器调用 v23 真实客户端与 `execute_flash_case()`。模型候选全文、最终渲染、生成原始响应和复核原始响应只写入 encrypted-only 的证据对象；返回给公开报告的 row 只保留题号、状态、摘要、调用增量和是否捕获成功，不包含正文。

模型正文保留上限为：

- 候选正文 `300` 字，最终渲染 `1024` 字；
- 生成原始响应 `32 KiB`，复核原始响应 `8 KiB`；
- 单份证据文件密文上限 `8 MiB`。

原始响应超过上限时只保留 SHA-256 与字节数并明确标记省略，不截断后冒充全文。已接纳案例若缺少完整候选或任一原始响应，证据载荷校验失败并停止，不把不完整证据写成成功验收。

`review_export.py` 只有收到精确确认标记 `V24_EXPLICIT_PLAINTEXT_REVIEW_EXPORT` 才写复核 HTML；输出必须是新的 `.html`/`.htm` 文件，独占创建且不覆盖。页面包含封存含义、模型措辞、最终渲染、摘要、原始生成/复核响应折叠区、含义/自然度/模拟边界三项人工判断、备注和 JSON 评分下载。所有动态模型文本先做 HTML 转义；CSP 使用 `connect-src 'none'`，页面无 CDN、无网络请求、无表单提交。

## 加密与明文的边界

- 证据库位于 v24 运行目录下的 `wording-evidence-v1.dpapi`，只有当前 Windows 用户能通过 DPAPI 解密；离开该用户上下文不能直接读取。
- 公开运行报告始终是 `live-report-v1.json`，不自动包含模型正文，也不自动导出 HTML。
- 人工显式导出的 HTML 是本机明文文件，不自动清理、不加密，不能上传仓库、转发或公开。页面开头也会提示这一点。
- DPAPI 不能防范同一 Windows 账号下已经取得代码执行权的恶意进程；运行与导出时明文仍会进入内存。它不是硬件密钥库、远程权限系统或生产秘密管理方案。
- 离线演练使用 `ProcessLocalRehearsalCipher`，只是进程内假加密以验证接线，绝不代表密码学安全。真实 `live` 默认使用 Windows DPAPI。

## 冻结与离线产物

有效冻结文件 `artifacts/development-freeze-v1.json` 文件 SHA-256：

`B57B28E3B8F76DA71E16427575CED3384A0206CF14F47A2A68787688141C13C7`

内部规范摘要：

`cbcfcc5ed2dc8ac72699c97eb020965f1d0e2704feb3310b0e350a889b63707a`

它绑定 v23 v2 冻结、v23 适配器/执行合同/运行器、v24 四个运行文件和 `原型/local_credentials.py`，共 `9` 个源码与依赖摘要，并声明真实调用已执行数为 `0`、`live_requires_separate_authorization=true`。

离线演练报告 `artifacts/offline-evidence-rehearsal-v1.json` 文件 SHA-256：

`2CDA442447135C2FA6794245ABD428ED19DDAA4C82ECBFF586F589AC658D5073`

演练用脚本化假 HTTP 运输驱动 v23 双 Flash 客户端、真实 v38 和临时证据库：八题自动接纳 `8/8`、拒绝 `0`，脚本生成运输 `8` 次、脚本复核运输 `8` 次，真实网络调用 `0`；临时证据库实际捕获候选原文 `8`、复核原文 `8`，重建解密校验通过，随后随临时目录删除。公开报告不含候选正文。脚本夹具不判断中文语义，`8/8` 只证明证据捕获、失败关闭和报告隔离接线，不是自然度、人工语义保真、本人相似度或正式留出结果。

## 运行器与授权门

`run_evidence_development.py` 提供：

```powershell
# 仅打印计划和预算
.\原型\.venv\Scripts\python.exe -B -X utf8 .\原型\实验\关系试衣间\v24\run_evidence_development.py plan

# 冻结、离线演练（本轮已执行，输出不可覆盖）
.\原型\.venv\Scripts\python.exe -B -X utf8 .\原型\实验\关系试衣间\v24\run_evidence_development.py offline --freeze .\原型\实验\关系试衣间\v24\artifacts\development-freeze-v1.json

# 本次唯一一次真实运行已执行并消费授权，不得重跑
.\原型\.venv\Scripts\python.exe -B -X utf8 .\原型\实验\关系试衣间\v24\run_evidence_development.py live --freeze .\原型\实验\关系试衣间\v24\artifacts\development-freeze-v1.json --run-dir "$env:LOCALAPPDATA\DormAgent\development\v24-wording-evidence\run-1" --authorization V24_CONTROLLED_EVIDENCE_DEVELOPMENT --use-saved-key

# 只有负责人明确接受明文导出后才可使用；输出必须不存在
.\原型\.venv\Scripts\python.exe -B -X utf8 .\原型\实验\关系试衣间\v24\run_evidence_development.py export-review --freeze .\原型\实验\关系试衣间\v24\artifacts\development-freeze-v1.json --vault "$env:LOCALAPPDATA\DormAgent\development\v24-wording-evidence\run-1\wording-evidence-v1.dpapi" --output "$env:LOCALAPPDATA\DormAgent\development\v24-wording-evidence\manual-review.html" --confirmation V24_EXPLICIT_PLAINTEXT_REVIEW_EXPORT
```

`live` 在触碰 Key、预算、台账或网络之前先检查精确授权标记、凭据来源以及运行目录不存在；随后才验证有效冻结、v23 上游、双台账路径不存在、累计预算和单轮硬上限。本次真实运行已经创建并结算以下两本仓库外台账：

- `%LOCALAPPDATA%\DormAgent\v24_evidence_generation_budget_ledger.json`
- `%LOCALAPPDATA%\DormAgent\v24_evidence_reviewer_budget_ledger.json`

- 生成台账 SHA-256：`CC3BD1CD353DCC230641FD1016514ACAD6363BDF6E0BDD571F6313404800A354`
- 复核台账 SHA-256：`C0AAFAA7C7C6BC5E6707BEA6E2B446A3A3A0EA38F4B934EDCF014FBE0DC22624`

运行过程中每题后先加密更新证据库，再原子检查点脱敏公开报告；运输不确定或预算锁定时停止，不自动重试。

## 真实开发结果

负责人在准备交付后回复“授权”，承接紧邻上文限定的单次范围。运行前再次确认冻结文件 SHA-256 与内部摘要一致，两本 v24 台账和目标 `run-1` 目录均不存在，然后使用保存的 DPAPI Key 与 `deepseek-flash` 执行唯一一次：

- 状态 `completed`、致命错误为空；八题全部处理。
- 生成 8 次、复核 8 次，共 16 次请求全部结算；合成题 `V22F01`、`V22F07` 被语义复核明确拒绝，其余六题自动接纳，结果 `6/8`，拒绝原因码为 `FIDELITY_REVIEW_REJECTED`，不是运输或协议错误。
- 生成 token 输入 `6,042`、输出 `832`，实际结算 `¥0.028110`；复核输入 `7,299`、输出 `2,310`，实际结算 `¥0.049617`；合计输入 `13,341`、输出 `3,142`，增量 `¥0.077727`，低于最坏预留 `¥1.440330`。
- 两本 v24 台账均 `ready`、待核对 `0`、预留 `0.000000`。保守累计已用由 `¥44.881556` 增至 `¥44.959283`，剩余由 `¥55.118444` 降至 `¥55.040717`；历史两笔待核对保持不变。
- 证据库记录 `8` 题，候选原始响应捕获 `8`、复核原始响应捕获 `8`；DPAPI 重新解密与全部字段/摘要校验通过。加密证据库大小 `21,398` 字节、SHA-256 `7EDC1E6DEF4E71C6727EA1D02545ADD32A86ECB58151B5E1879997C212A6DA7D`。
- 脱敏公开报告位于 `%LOCALAPPDATA%\DormAgent\development\v24-wording-evidence\run-1\live-report-v1.json`，大小 `20,132` 字节、SHA-256 `40C528B4AA9A31BFC1144AE8DB30CF6A1FF431A3B118E0076084BD3FA0B118DC`；不含 Key、Authorization、候选正文或原始响应字段。

实际结果 `6/8` 与离线脚本演练 `8/8` 不同，说明真实同 Flash 二次复核不会无条件接纳全部候选。随后按本机明文导出确认把加密证据库导出为仓库外 `run-1-manual-review.html`，大小 `52,242` 字节、SHA-256 `CB21A5598E5BA15D6FCA955F015576900335F645BDAE485A12E1D1F6E1FED936`；该文件含完整模型原文，仅供本机人工复核，不得上传仓库、转发或公开。

逐题人工初读得到三类结果：

- `V22F01` 的五个含义原子全部 `entailed`，范围、强度、说话者与现实承诺均满足；唯一问题是复核器把主机固定追加的 `这是本次宿舍模拟中的受控表达，不构成新的现实决定或承诺。` 误记为模型新增声明。这是复核请求同时送入模型正文与最终渲染导致的协议自动误拒。
- `V22F07` 的四个含义原子也全部 `entailed`，但候选自行加入“闲着的话”前提与“短时”时长限定，复核器记录强度变弱和新增材料声明。这些细节虽出现在一条本人证据里，却未进入封存含义帧；按当前“不得新增材料”的严格合同，拒绝有依据。
- `V22F02` 至 `V22F06`、`V22F08` 六题均为 `faithful`，全部原子蕴含、范围与强度精确、说话者为本人、无现实承诺、无新增或禁止蕴含；人工初读自然、忠实，无明显漂移。

此次结论是开发诊断，不是独立人工评审、正式评分或本人相似度成绩。通用修复转入全新隔离的 v25，不修改 v24 或旧冻结。

## 验证

v24 专项 `13/13`，覆盖：

- 证据对象校验、篡改检测、假加密往返和真实 Windows DPAPI 往返；
- 密文不包含候选原文，损坏文件不能解密；
- 固定 Flash 双端口计划、题集、预算和 v23 v2 上游绑定；
- 捕获包装器只让正文进入证据对象，公开 row 不含正文；
- 离线八题捕获与重载，公开报告不泄漏，演练全程禁止创建套接字；
- `live` 授权门先于目录、Key、预算和冻结检查；
- 假运输完整 `live` 写脱敏报告与加密证据库；
- 运输不确定时停止且不重试；
- HTML 导出需要精确确认标记、必须为新 HTML 文件；
- 模型文本包含恶意 HTML/脚本时必须转义；
- 不同冻结的证据库拒绝导出。

回归结果：v23 `16/16`、v22 `10/10`、v21 `11/11`、v20 表达生成端口 `7/7`、v38 `19/19`、主项目 `431/431`。v24 的四个 Python 文件通过 `py_compile`，`git diff --check` 无空白错误。

## 文件

| 文件 | 职责 |
| --- | --- |
| `evidence_vault.py` | 严格证据载荷、当前用户 DPAPI、原子加密保存与解密校验 |
| `audited_execution.py` | 包装 v23 双端口调用，分离公开 row 与加密证据对象 |
| `review_export.py` | 显式离线人工复核 HTML、CSP、转义、评分 JSON 下载 |
| `run_evidence_development.py` | 计划、冻结、离线演练、未来受控 `live` 与证据导出入口 |
| `artifacts/development-freeze-v1.json` | v24 有效冻结：8 题、9 个源码/依赖摘要、预算与授权边界 |
| `artifacts/offline-evidence-rehearsal-v1.json` | 脚本假运输与临时证据库的 `8/8` 接线结果 |
| `tests/test_evidence_development_v24.py` | 13 项证据库、执行捕获、授权、失败关闭与导出测试 |

## 下一步

v24 真实调用授权已经消费，不自动重跑或追加请求；仓库外明文复核页已经导出，不再需要重复导出。下一步已在全新 `v25` 完成通用边界修复、八道新题、冻结与离线演练：复核只审模型正文，主机固定尾句继续由主机校验；未来若做 v25 真实调用，仍须另获明确授权且只用 `deepseek-flash`。
