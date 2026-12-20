# v30 真实检索审计与模型先生成

v30 在已确认的真实画像上执行本地检索审计，并按负责人“模型先答，队友后答”的要求实现真实检索端到端运行器。v2 冻结后已在负责人明确授权下完成一次十二题模型生成；它不替换生产入口，不改变 v22 至 v29 的冻结结果。2026-12-19 已收到画像本人不含答案的完成回执和分类评分，尚未读取私人答案正文。

## 本轮证据边界

- 十二道题都使用新事件，覆盖现有九个宿舍主题；没有复用 v24 至 v28 的题面。
- 每题保留两至三条已经人工复核过的确认资料作为检索“锚点”。锚点衡量真实检索是否找回已知相关背景，不是穷尽金标准；未命中的其他返回项也不能直接算作无关。
- 关键词与本地 Qwen 两条路径都只读本机。审计明细和真实条目标识仅留在仓库外 AppData，仓库只保存聚合统计。
- v24 是已有真人开发证据，不充当新题的自答、正式留出答案或新评分；v30 仍需画像本人独立作答。v24 的依据由开发 Agent 出题时预选，模型作答时没有运行时检索；v30 才是本机 Qwen 真实检索后交给生成模型。
- 模型先生成已完成，队友随后交回完成回执和分类评分。私人答案只由本人在浏览器内对照，未进入项目、Agent 或 API。十题有可读候选：整体接受 `9/12`，另 `1` 题整体不适用、`2` 题因无候选未评分；没有整体拒绝。判断为 `yes 8/no 1/na 1/unrated 2`，事实、依据、推断、未知和承诺均 `yes 10/unrated 2`。这些是真实画像上的开发反馈，不是正式留出或本人相似度比例。

## 命令

所有命令使用项目虚拟环境的 Python 3.12：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\开源分身\v30\run_dev.py' plan
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\开源分身\v30\run_dev.py' prepare
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\开源分身\v30\run_dev.py' audit --private-out "$env:LOCALAPPDATA\DormAgent\development\v30-real-retrieval-e2e-v1\retrieval-audit.private.json" --summary-out '.\原型\实验\开源分身\v30\artifacts\retrieval-audit-summary-v1.json'
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\开源分身\v30\run_dev.py' receipt --receipt 'D:\由本人交回的\v30-completion-receipt.json'
```

`plan` 不读画像、凭据或任何答案。`prepare` 与 `audit` 只在仓库外创建材料；已有材料时拒绝覆盖。`receipt` 只接受严格的 `v30-completion-receipt.json`，它不是密码学证明，只能记录本人确认已完成或明确跳过，不能证明私人答案写了什么。模型先生成阶段不要求回执，评分阶段才要求。

## 独立作答包

默认位于 `%LOCALAPPDATA%\DormAgent\development\v30-real-retrieval-e2e-v1`，包含：

- `本人独立作答.html`：只在浏览器内运行、不联网。逐题作答或明确跳过后，先下载 `v30-private-answers.json` 由本人保管。
- `v30-completion-receipt.json`：由本人主动下载，只含题集哈希、完成/跳过数量和确认项，不含答案文字；可以交给开发侧。
- `preparation.json`、`题目.md`、`使用说明.txt`：题集、匿名锚点编号和流程说明，不含画像正文、模型候选或本人答案。

私人答案不放进项目目录，不交给 Agent，不送进 API。模型先生成后已在仓库外生成不含私人答案加载器的 `模型回答预览.html`，以及只在本人浏览器内加载私人答案对照的 `本人评分.html`；后者只导出分类评分。作答包仍不含模型候选，独立作答与模型预览分开使用。

为方便转交，现推荐使用 `%LOCALAPPDATA%\DormAgent\development\v30-韩旭宿舍新事件测评包.zip`。包内按顺序放置 `00-先读我.txt`、`01-本人独立作答.html`、`02-模型回答预览-作答后再打开.html`、`03-本人对照评分.html` 和 `题目.md`，本人不必等开发侧再次发送预览或评分页。说明要求先完成并下载私人答案和完成回执，再打开模型回答预览和对照评分；包内不含私人答案、运行报告、画像正文、凭据或答案。ZIP SHA-256 为 `7192C2144BA7896FCB8C386E2992550E991D30A4362FE57EC1D330D41F1761B0`。原来的 `v30-韩旭宿舍新事件独立作答包.zip` 保留为最小作答选项。

## 真实检索端到端运行器

隔离入口位于 `e2e/run_e2e.py`，具体命令、冻结与评分方式见 [端到端运行器说明](e2e/README.md)。当前仓库外冻结为 `%LOCALAPPDATA%\DormAgent\development\v30-real-retrieval-e2e-v1\e2e-freeze-v2.json`，清单 SHA-256 为 `7EB4BA55D32EAF44159698D1210A3C2023E05014DEC8503BB88E584667FCDEFD`。冻结固定 `deepseek-flash`、最多二十四次请求和保守预留 `¥2.723556`，并明确模型先生成、评分阶段才要求回执。本次十九次真实请求已全部结算，不自动重跑。

实际十二题中检索成功 `10`、空检索 `2`；生成 `10`、主机通过 `9`、复核接纳 `9`。十九次请求增量 `¥0.112317`，保守累计已用 `¥44.090474`、余额 `¥55.909526`，无待核对请求。`V30D02`、`V30D09` 未生成，`V30D12` 被主机拦截。后续本人评分显示：`V30D04` 被自动接纳，但判断项为 `no`；`V30D12` 被主机误拦，但本人对所有已评维度均为 `yes`。因此自动复核不是质量成绩。详见 [v30 本人评分与通用价值反馈](../../../../交付/阶段C-v30本人评分与通用价值反馈-v1.md)。

## 本地复验

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '.\原型\实验\开源分身\v30\tests' -q
```

测试只用合成资料，当前 v30 专项为 `21/21`，不代表真实画像检索效果或本人相似度。

## 本轮实测

真实审计的最终聚合保存在 `artifacts/retrieval-audit-summary-v1.json`（v28 载荷预过滤，146 条）和 `artifacts/retrieval-audit-all-scenes-v2.json`（检索器允许的宿舍与通用场景，255 条）。后者由 `diagnostics/audit_all_scenes.py` 生成，仅作口径对照，不修改冻结的检索规则。

两口径下关键词 top 3 命中锚点均为 `0/23`，本地 Qwen 均为 `7/23`（`30.43%`）；十六次漏项分布为适用性门 `11`、嵌入召回 `3`、支持性重排 `2`。通用场景加入后只多出一个未锚定 top 3 结果，没有增加锚点命中。真实正文、条目标识和逐条 trace 均未写入仓库。
