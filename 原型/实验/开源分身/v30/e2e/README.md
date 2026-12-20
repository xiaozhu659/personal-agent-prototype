# v30 真实检索端到端运行器

本目录只用于隔离的 v30 真人开发，不替换生产入口，也不自动授权外部模型调用。负责人已明确以后遵循“模型先答，队友后答”：`live` 先生成并封存模型候选，`analyze` 评分阶段才要求完成回执。

- 生成前：`preparation.json` 与当前代码、画像和十二道题一致，已写入并校验 v2 冻结，负责人明确授权本次 `deepseek-flash` 调用。
- 评分前：画像本人已完成独立作答并交回严格格式的 `v30-completion-receipt.json`，它不含私人答案。
- 生成和评分均不读取私人答案正文；私人答案只在本人浏览器内加载对照。

当前状态（2026-12-19）：`e2e-freeze-v2.json` 位于 `%LOCALAPPDATA%\DormAgent\development\v30-real-retrieval-e2e-v1`，SHA-256 `7EB4BA55D32EAF44159698D1210A3C2023E05014DEC8503BB88E584667FCDEFD`，格式为 `v30-real-retrieval-e2e-freeze-v2`，明确记录 `evaluation_order=model_first_participant_second`、`receipt_required_for_generation=false`、`receipt_required_for_scoring=true`。冻结固定 `deepseek-flash`、最多 `24` 次请求、保守预留 `¥2.723556`。旧 v1 保留为历史但已失效，不再用于 live。本人回执与分类评分已通过 `analyze` 校验，原始私人答案未进入运行器或仓库；冻结源码不因评分到达而修改。

运行器先加载本地 Qwen，对允许的宿舍与通用安全确认资料做真实向量检索；每题只把前三条可发送依据交给 v28 生成提示，候选先过 v29 主机检查，再只复核主机合格候选。检索为空或依据冲突的题不调用模型。私人答案不进入运行目录、提示词或 API。

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\开源分身\v30\e2e\run_e2e.py' plan
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\开源分身\v30\e2e\run_e2e.py' freeze
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\开源分身\v30\e2e\run_e2e.py' verify --receipt 'D:\本人交回\v30-completion-receipt.json'
```

`plan` 会读取当前准备文件与画像合同，但不读私人答案、Key，不联网。`freeze` 只写仓库外冻结记录，不调用模型。`verify` 在评分准备时核验回执、冻结和预算，不调用模型。`live` 只需显式 `--authorization V30_REAL_RETRIEVAL_DEVELOPMENT` 和校验通过的 v2 冻结，不再要求或读取回执；本次授权已经使用，不自动重跑。

实际运行已在冻结后完成一次：十二题中检索成功 `10`、空检索 `2`；生成 `10`、主机通过 `9`、复核接纳 `9`。十九次请求全部结算，增量 `¥0.112317`，保守累计已用 `¥44.090474`、余额 `¥55.909526`，无待核对请求。`V30D02`、`V30D09` 未生成，`V30D12` 被主机拦截。

候选完成后在仓库外生成 `model-development.json`、无私人答案加载器的 `模型回答预览.html` 与本机 `本人评分.html`。推荐转交的 `%LOCALAPPDATA%\DormAgent\development\v30-韩旭宿舍新事件测评包.zip` 已把 `01-本人独立作答.html`、`02-模型回答预览-作答后再打开.html`、`03-本人对照评分.html`、`题目.md` 和 `00-先读我.txt` 放在同一个包内。说明要求本人先完成并下载私人答案和完成回执，再打开预览与评分；评分页在浏览器内加载私人答案后只导出 `v30-self-ratings.json`，私人答案不应回传。自动复核结果不是本人认可度，十二题开发读数参考为至少十题整体可接受，并单独检查隐私、捏造依据和未经授权承诺；它不是正式留出或生产通过门槛。冻结后不要修改其覆盖的运行器代码或参数。
