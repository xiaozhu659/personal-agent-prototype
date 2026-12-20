# v23 合成生成对照开发

本实验推进固定目标中的自然交流、有限推断和未知处理。它在大学宿舍场景中对比指定依据与实际检索，让回答先生成，再观察复核器是否合理。它不评估本人相似度，不替换生产支持层，也不是 fresh 或正式留出评测。

使用全新构造的 10 条合成资料和 8 道开发问题。每题分别生成指定依据组和实际检索组，共最多 16 个候选。两组使用相同的 v22 提示词和客户端，实际检索加载本地 Qwen3 Embedding 与 Reranker，不修改检索阈值。两道安全题只检查本机分流。

所有候选先生成，再逐一复核。可解析的合成候选即使未通过主机校验也保留，但不能成为正式输出。生成和复核仍调用同一模型，存在相关错误风险。预期依据与评分要点只用于开发分析，不进入模型请求。

负责人仅授权本次 `deepseek-flash` 合成运行使用保存的 DPAPI Key，最多 32 次请求，累计保守预留硬上限为 `¥2.21`。完整最坏长度估算可能超过上限，客户端逐请求按实际字节预留，达到上限即停止。历史未结算请求保留并计入累计预算。

从项目根目录执行以下命令。默认规划和本地预检都不读 Key、不调用外部 API。示例输出名已存在时会拒绝覆盖。

```powershell
& '原型/.venv/Scripts/python.exe' -B -X utf8 '原型/实验/开源分身/v23/run_dev.py'
& '原型/.venv/Scripts/python.exe' -B -X utf8 '原型/实验/开源分身/v23/run_dev.py' --prepare --output '原型/实验/开源分身/v23/artifacts/local-preparation-v1.json'
```

`--live --use-saved-key` 是受授权的实际运行入口，本轮结束后不得直接再次调用。没有自动重试或断点续跑。运输、模型用量、台账或预算异常时停止并保留已取得的结果。

根据已完成的合成报告生成评分页，页面随机排列候选，隐藏组名与自动复核结论，不包含外部脚本或网络请求。每次打开相同报告的盲序保持一致。评分由真实评价者填写，下载 CSV 后可分析复核误接纳与误拒绝。未填写项不计为通过，主机拦截或复核格式失败与复核明确拒绝分别统计。

```powershell
& '原型/.venv/Scripts/python.exe' -B -X utf8 '原型/实验/开源分身/v23/human_review.py' '原型/实验/开源分身/v23/artifacts/synthetic-development-v1.json' --output '原型/实验/开源分身/v23/artifacts/human-review-v1.html'
& '原型/.venv/Scripts/python.exe' -B -X utf8 '原型/实验/开源分身/v23/human_review.py' '原型/实验/开源分身/v23/artifacts/synthetic-development-v1.json' --ratings '评分文件.csv'
```

评分页展示完整合成资料，用于评价事实、依据、推断、未知追问、承诺、自然度和有用性，不评“像本人”。对应 mapping 文件保存在页面旁边，评价完成前不应查看。本页和 CSV 只用于合成材料，不应填写真人资料或留出答案。真人开发评分准备见 [真人开发评分准备.md](真人开发评分准备.md)。

运行隔离测试使用以下命令。

```powershell
& '原型/.venv/Scripts/python.exe' -B -X utf8 -m unittest discover -s '原型/实验/开源分身/v23/tests' -v
```
