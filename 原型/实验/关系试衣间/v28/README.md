# 关系试衣间 v28：自然气泡接入自主生活时间线

更新日期：2026-12-19

v28 在全新隔离目录把负责人已人工通过的自然台词思路接回 v20 自主生活引擎：

`机制固定结构化行动 -> 行动者自己的封存台词原子 -> 自然气泡双调用合同 -> 主机从结构决定生成气泡外标签 -> 节点、记忆、模拟安排和开放事项回到同一条时间线`

离线准备阶段完成端到端集成、默认关闭端口，以及真实调用前的冻结、受控开发运行器和双调用离线演练，阶段内真实网络调用 `0`、费用增量 `¥0`。负责人随后在限定的 `deepseek-flash`、`14` 次请求和 `¥1.099686` 最坏预留内回复“授权”，唯一一次真实开发小样已完成；全程未读取真实画像、私人答案或正式留出，v0 至 v27、旧冻结、v27 DPAPI 证据库与仓库外明文复核页均未修改。真实结果见下文“真实开发小样”。

## 本版新增的边界

- v20 决定仍是权威来源。`present_timeline()` 先验证 v20 源运行的摘要和每个 `structured-action-v4`，再深拷贝呈现；源运行不变，结构化决定、行动类型、载荷、记忆、开放事项与父子分支都不由模型改写。
- 用户可见结果改读 `actions[].natural_presentation`。旧 `public_text` 和 `structured_action` 只留在审计层；它们含 v20 固定尾句或验证结构，`legacy_fields_not_for_user_presentation` 明确禁止把旧 `public_text` 当作 v28 气泡。
- 不是每个行动都强行变成对白。`dialogue` 生成人物气泡；`host_record` 由主机显示自主计划、直接行动、后续观察、公平检查或模拟退出通知。这样不会把“唐遥按计划使用耳机”这类结果观察伪装成角色台词。
- 台词生成只看到行动类型、资源、行动者编号和封存 `utterance_atoms`。请求不含 `private_reason`、对方资料、来源编号、完整结构化决定、范围、承诺、标签或旧固定句。
- 每个气泡生成一次、复核一次，不自动重试。候选必须是严格 `{speaker_id, utterance_text}`；复核必须逐原子 `entailed`、范围与强度 `exact`、说话者 `self`、现实承诺 `none`、无新增材料和禁止蕴含。任何失败都停止整次呈现，不回落成旧模板。
- 范围和边界标签只读取结构化行动类型与承诺。模型文字不参与选标签；边界内容只出现在气泡外说明或标签中，气泡不追加主机尾句。
- `natural_adapters.py` 准备两个默认关闭的 `deepseek-flash` 端口和独立 v28 台账名。精确标记 `V28_CONTROLLED_TIMELINE_UTTERANCE` 只是防误触门，不替代新的计费授权；未授权时构造后调用会先拒绝，不读取 Key，也不创建台账。

## 行动到呈现的通用映射

| 呈现通道 | 行动类型 | 用户看到什么 |
| --- | --- | --- |
| `dialogue` | `communicate_concern`、`continue_own_plan`、`propose_option`、`counterpropose_option`、`accept_simulated_option`、`decline_option`、`hold_non_delegable_boundary`、`reschedule_self`、`offer_bounded_alternative`、`acknowledge_alternative` | 行动者自己的简洁气泡，范围/边界标签在气泡外 |
| `host_record` | `set_plan`、`act_directly`、`observe_or_wait`、`observe_prior_decision`、`check_adjustment_burden`、`acknowledge_simulation_exit` | 主机时间线记录与结构化标签，不调用台词生成或复核 |

当前 v20 机制只有有限合成行动类型，因此 `utterance_atoms` 由 v28 主机按行动类型从 `decision.public_intent` 确定性投影，并移除“在模拟里”“只在这次模拟里”“本次模拟里的安排”等只属于呈现层的元信息。投影不是另一个模型，也不是开放域语义抽取；发现未登记的元信息或未知行动类型会失败关闭，而不是继续堆题号或关键词特判。

## 用户展示契约

负责人复核 v28 明文页时明确补充：给最终用户展示时必须把时间线加上，不能只呈现七个模型气泡。v28 的 `present_timeline()` 已在 `natural_timeline_entries` 中按原节点与行动顺序提供完整 `20` 条记录，每条带 `node_id`、`time_label`、`action_id`、`actor_name`、`action_type`、`mode` 与对应内容；默认根为 `7` 个人物气泡加 `13` 条主机时间线记录，分支为 `7` 个气泡加 `14` 条主机记录。

成品用户页直接读取这条完整时间线：显示“第几天、几点”，按节点顺序同时呈现人物气泡、主机计划、直接行动、观察和公平检查结果，再提供整体成果与重演入口。只含七个气泡的 `v28-review` 本机明文页是模型台词人工复核工具，不是最终用户页面。基于真实开发小样生成的 [v28-user-view](../v28-user-view/README.md) 已补齐带模拟时间的完整时间线本机预览；它仍是静态只读导出，不代表正式前端或生产验收已经完成。现有 v28 专项已加入回归，核对完整 `20` 条记录的无缺失、原顺序、非空时间标签与双通道内容。

## 离线集成结果

默认根运行保持：

- `12` 个节点、`20` 个行动、`7` 条新记忆、`1` 条运行后待本人确认事项；
- `7` 个人物气泡、`13` 条主机时间线记录；
- `7` 次离线脚本生成和 `7` 次离线脚本复核；
- 所有 `20` 个行动仍保留 v20 已验证的 `structured-action-v4`；
- 外部模型调用报告为 `0`，真实网络调用为 `0`。

从 `N01` 提高唐遥公平与配合倾向的分支仍为 `12` 个节点、`21` 个行动，包含 `7` 个气泡、`14` 条主机记录，并新增有限备选、收到备选和模拟内接受三种表达。父运行不变，新分支拥有自己的 v28 摘要。

`offline_fixture_ports.py` 只把封存原子原样拼成候选，并脚本化返回“全部蕴含”。它不是语言模型，不判断中文自然度、忠实度或本人相似度；离线 `7/7` 或分支 `7/7` 只证明分类、请求隔离、双调用编排、严格解析、标签外置、行动保留和重算摘要已经接通。

仓库内报告 `artifacts/offline-timeline-rehearsal-v1.json`：

- 大小 `35,564` 字节；
- SHA-256 `1F429B26B9E9F2AA278F5FD5A59875B0F34246F1031C29EA6F5E4F3999BED6EF`；
- 只含合成时间线、气泡/主机记录、标签、摘要和机制不变量，不含 `private_reason`；
- `semantic_quality_established=false`、`scripted_offline_generation_is_atom_echo=true`。

## 默认关闭的真实端口

两个端口继续固定为 `deepseek-flash`，只复用已冻结的运输、DPAPI、累计预算和台账实现：

| 端口 | 身份 | 默认最多调用 | 单次最大输出 |
| --- | --- | ---: | ---: |
| 时间线气泡生成 | `v28-timeline-deepseek-flash-generator` | 8 | 700 token |
| 时间线气泡复核 | `v28-timeline-deepseek-flash-reviewer` | 8 | 4096 token |

按默认根运行的 `7` 个气泡、每次候选取最大 `300` 字估算，最多 `14` 次请求；生成最坏预留 `¥0.213444`、复核 `¥0.886242`，合计 `¥1.099686`，低于单端口程序硬上限。这个数字只是准备测算，不是调用授权；运行器已有冻结、双账本和预算门，但当前实际调用仍为 `0`。

## 冻结与受控开发运行器

`timeline_execution.py` 只执行单个已登记 `dialogue` 行动，并分别捕获生成、复核原始响应、调用增量、冻结帧和候选摘要。公开 row 不含候选或复核正文；只有复用 v24 格式的 DPAPI 证据库保存原文。主机记录行动直接拒绝，既不生成也不复核。

`run_timeline_development.py` 提供四个命令：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\关系试衣间\v28\run_timeline_development.py' plan
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\关系试衣间\v28\run_timeline_development.py' freeze
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\关系试衣间\v28\run_timeline_development.py' offline
# live 是计费入口。当前未获 v28 单独授权，不应执行；--authorization 也不得携带历史 v27 标记。
```

有效冻结 `artifacts/development-freeze-v1.json`：

- 大小 `58,812` 字节，文件 SHA-256 `65F7343706367B88691BE74E78E296ECB9A0C67ED07E80AE0CD9ACEE3AD1E015`；
- 内部 `freeze_sha256=1ed6e49a0fee7c467f17e31186567a549e4fbab224dc9e87414fc3674a96be0a`；
- 冻结默认根 `trace_sha256=d4a11f3579844968b4b417a8e0bee9bd40897075c6135981416f1defb649fe7b`、`7` 个完整对话行动、`20` 个行动的分类清单和 `21` 个源码/依赖摘要；
- 只列 `7` 个对话行动为模型输入，`13` 个主机记录的编号和承诺字段存在，但主机记录不进入生成列表；
- 声明 `real_model_calls_executed=0`、`fresh_development_only=true`、`formal_holdout=false`、`live_requires_separate_authorization=true`。

离线开发演练报告 `artifacts/offline-development-rehearsal-v1.json` 大小 `27,581` 字节，SHA-256 `B2E6E44C420164D2DE3120B2C452612BA1387076DF9B63F953B4091F78DF4B91`：

- 临时脚本运输生成 `7` 次、复核 `7` 次，接纳 `7/7`、拒绝 `0`；
- 临时证据库捕获候选原文 `7`、复核原文 `7`，重载校验通过后随临时目录删除；
- 公开报告不含候选正文、Key 或 Authorization；`real_network_calls=0`；
- 两本临时台账均 `ready`，`host_records_not_executed=13`；
- 报告明确自动脚本接纳不是中文语义、本人相似度或 Flash 质量。

`live` 的真实调用前置门在发送前依次检查：

1. 必须逐字提供 `V28_CONTROLLED_TIMELINE_UTTERANCE`；缺失、错误或旧 v27 标记均拒绝。
2. 必须显式选择保存的 DPAPI Key，或由测试注入凭据读取器；仅给授权标记不会自动读取保存 Key。
3. 运行目录必须不存在，旧输出不覆盖、不重跑。
4. 冻结必须能由当前源码与默认根重建，一份根输入或源码漂移即失败。
5. 两本 v28 台账必须同属一个预算范围、路径不同且均不存在；累计剩余预算至少 `¥1.099686`。
6. 运输不确定时只尝试一次，台账进入待核对并锁定，后续不自动重试；普通语义拒绝保留该气泡失败且不回落模板。

负责人在上述范围交付后回复“授权”，唯一一次 v28 真实计费开发调用已经完成并消费授权。真实执行只使用保存的 DPAPI Key、`deepseek-flash` 和冻结的默认根七个对话气泡；不重跑、不补跑、不追加。

## 真实开发小样

运行目录在仓库外：

```text
%LOCALAPPDATA%\DormAgent\development\v28-timeline-development\run-1
```

- 状态 `completed`、致命错误为空，生成与复核各 `7` 次共 `14` 次请求全部结算；
- 两端实际模型均为 `deepseek-flash`、凭据来源均为 `saved_dpapi`；
- 默认根七个气泡全部自动接纳 `7/7`、拒绝 `0`，`timeline_complete=true`、`host_suffix_appended=false`；
- 生成输入 `3,579`、输出 `228` token，实际 `¥0.013473`；
- 复核输入 `6,643`、输出 `1,469` token，实际 `¥0.037557`；
- 合计输入 `10,222`、输出 `1,697` token，实际增量 `¥0.051030`，低于最坏预留 `¥1.099686`；
- 两本 v28 台账均 `ready`、待核对 `0`、预留 `0.000000`；生成台账 SHA-256 `EF36202D23905C4944B5B7300EB254830E839AA9A070BC9EB268067C11EF361C`、复核台账 `E9A5B2E5C76104A4A3AAE2B16DBAE229FB6EC92F184D569C277CB035AD61ECCD`；
- 保守累计由已用 `¥45.109862`、剩余 `¥54.890138` 变为已用 `¥45.160892`、剩余 `¥54.839108`，历史两笔待核对保持；
- 仓库外脱敏报告 `live-report-v1.json` 大小 `27,892` 字节、SHA-256 `43B663C884D58AF9C15C5FBB7B39A80A5B73CF3E3DDEF60F301E7756D495FD30`，不含候选正文、Key 或 Authorization；
- 同一目录 DPAPI 证据库 `wording-evidence-v1.dpapi` 大小 `12,214` 字节、SHA-256 `F3A723152C846F5D804C52D191B046B01AE7E6D6E7841CC02713DE6FAFE72B93`，捕获生成与复核原文各 `7`，重载校验通过，`plaintext_exported=false`。

七个行动自动接纳只证明当前同 Flash 二次复核与主机合同的接纳结果，不证明自然度、本人相似度、独立语义裁判或正式留出。下一步若需阅读措辞，应在不重跑模型的前提下，由负责人另行授权本机明文审阅导出或安全的只读界面；原文明文不得进仓库、上传或转发。

## 本机明文复核页（后续单独授权）

负责人随后明确回复“许导出 v28 本机明文复核页”。独立只读工具 [v28-review](../v28-review/README.md) 从原 DPAPI 证据库在仓库外导出 `%LOCALAPPDATA%\DormAgent\development\v28-timeline-development\run-1-manual-review.html`：大小 `101,150` 字节、SHA-256 `F19266F8EBDEFD00BC171B4E8F8CB97932ED03DED3C848F2D11C41818D76F143`，运行 `97ca88ca2be8362eb64fce6ad837f759`，含七个真实气泡、气泡外标签、封存原子、二次复核理由、原始响应和五项人工评分。导出真实模型调用 `0`、费用增量 `¥0`，证据库导出前后 SHA-256 均为 `F3A723152C846F5D804C52D191B046B01AE7E6D6E7841CC02713DE6FAFE72B93`，脱敏报告保持 `43B663C884D58AF9C15C5FBB7B39A80A5B73CF3E3DDEF60F301E7756D495FD30`，报告生成时的 `plaintext_exported=false` 保留为历史状态。该 HTML 含完整明文，仅供本机人工复核，不得复制进仓库、上传或转发；导出完成不等于人工审阅完成，尚未形成对七个气泡的人工结论。详见 [v28 本机明文复核页交付](../../../../交付/阶段C-关系试衣间v28本机明文复核页-v1.md)。

## 完整用户时间线本机预览（后续）

负责人补充用户展示要求后，全新只读工具 [v28-user-view](../v28-user-view/README.md) 从同一 DPAPI 证据库读取已保存响应，在本地重建七条真实气泡，并与同一冻结时间线的十三条主机记录合并，导出仓库外 `%LOCALAPPDATA%\DormAgent\development\v28-timeline-development\run-1-user-timeline.html`：大小 `33,206` 字节、SHA-256 `c1063256048fd0407dd2a56904097d9bdad24727ac479c6adedc73f47ec0ccb8`。页面按原顺序显示 `12` 个时间组、`20` 个带模拟时间的行动、`2` 个仍开放事项与 `1` 项待本人确认，提供纯浏览器本地顺序高亮重演，不含私有理由、原始响应或负责人审计字段。

这次导出只重放已保存的生成与复核响应，模型调用 `0`、费用增量 `¥0`，证据库与旧复核页哈希均保持原值。查看器要求精确标记 `V28_USER_TIMELINE_LOCAL_EXPORT`，拒绝仓库内输出与覆盖，动态文本全部转义并以严格 CSP 禁网。专项 `7/7`；实际 Chromium 在 `1440×1000`、`500×920`、`390×844` 下无横向溢出、越界、裁切或重叠，重演开始、首个行动高亮、进度显示及停止恢复均通过。它把“完整用户时间线”从后端数据合同落成可核对的本机预览，但不是新的模型运行、正式前端、长期存储或生产验收。详见 [完整用户时间线本机预览交付](../../../../交付/阶段C-关系试衣间v28完整用户时间线本机预览-v1.md)。

## 验证

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\关系试衣间\v28\demo_v28.py'
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '.\原型\实验\关系试衣间\v28\tests' -p 'test_*.py' -v
```

当前专项 `27/27`，六个源码文件和两个测试文件通过 `py_compile`；回归 v20 `31/31`、v27 `15/15`。测试包含禁止创建套接字、源运行不变、分支不改父轨迹、旧尾句不进气泡、边界标签不随模型文字变化、完整时间线的节点、非空时间标签、全部 `20` 个行动与双通道顺序保持不变、请求无私人理由和主机字段、候选严格解析、逐项复核失败关闭、主机记录零模型调用、每端口精确一次、重复行动编号先拒绝、篡改合同先拒绝、冻结的 v27 清单与原离线时间线报告哈希不变、冻结重建与源码漂移检测、旧 v27 授权拒绝、已有目录或台账及预算不足在读取 Key 前失败、假运输完成 `7/7`、公开报告和密文文件不含明文、运输失败只尝试一次并进入待核对。

## 文件

| 文件 | 职责 |
| --- | --- |
| `timeline_presentation.py` | v28 分类、台词原子、封存帧、生成/复核合同、标签与时间线呈现 |
| `offline_fixture_ports.py` | 只验证接线的离线原子回显与脚本复核 |
| `natural_adapters.py` | 默认关闭的 Flash-only 生成与复核端口 |
| `timeline_execution.py` | 单气泡双调用捕获、脱敏公开行和仅证据库原文 |
| `run_timeline_development.py` | 计划、冻结、离线演练、精确授权 live 门、双账本与证据库 |
| `demo_v28.py` | 根运行、分支与离线报告 |
| `tests/test_timeline_v28.py` | 合同、隔离、失败关闭、分支和默认关闭专项 |
| `tests/test_timeline_development_v28.py` | 冻结、预算、离线双调用、授权门、单次失败与泄漏检查 |

当前已完成：离线呈现集成、受控运行器与冻结、经单独授权的一次真实 Flash 小样、仓库外本机明文复核页导出，以及基于该次真实小样的完整用户时间线本机预览和本地重演。仍未完成：负责人打开明文页后的质量人工判断、独立模型复核、接入共同核心的生成式自主协商、新模型产生的开放式行动、把时间线预览接入长期运行的正式后端与前端、跨服务重启保存、生产身份、TLS 与部署。v28 是后端集成、受控开发运行器与只读预览原型，不是自主协商已经完整通过，也不是生产验收。
