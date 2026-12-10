# v8b：结构化事实抽取与失败关闭

v8b 是隔离实验，不替换生产应用、v8 冻结实验或 Stage C 主入口。它保留
v8 的“长上下文草稿 -> 结构化场景事实 -> 确定性条件比较 -> 独立复核”
架构，新增数据守门器和同题消融骨架。

关键边界：

- 题面、事实、草稿和条件探针进入实验前必须通过 `dataset_guard.py`；
- 来源片段必须能在题面中逐字定位；
- 显式时间、星期、比例和事件状态必须与结构化字段一致；
- 新开发集会与退役题检查重复和近似改写；
- 草稿直出、金标准事实和抽取事实使用同一题面与同一主张；
- 当前不发起外部模型或网络请求，也不读取真实画像。

数据审计：

```powershell
原型/.venv/Scripts/python.exe -B -X utf8 `
  原型/实验/开源分身/v8b/dataset_guard.py `
  --dataset 原型/实验/开源分身/v8b/cases/effect_first_dev_v8b.json
```

运行隔离测试：

```powershell
原型/.venv/Scripts/python.exe -B -X utf8 `
  -m unittest discover -s 原型/实验/开源分身/v8b/tests -v
```

冻结前预检要求开发集与全新复验集都通过来源绑定，并检查两批题之间以及与
v7/v8 旧题之间是否存在重复或近似改写：

```powershell
原型/.venv/Scripts/python.exe -B -X utf8 `
  原型/实验/开源分身/v8b/freeze_preflight.py `
  --development 原型/实验/开源分身/v8b/cases/effect_first_dev_v8b.json `
  --fresh <尚未运行的全新题文件>
```

预检失败时不得生成冻结清单，也不得进入一次性复验。

`ablation.py` 中的模型事实抽取器、草稿生成器和独立复核器均通过参数注入。
离线测试只证明守门器和消融接线，不证明真实模型抽取准确率、自然度或本人相似度。

字段规范化版已在负责人本机完成 30 道开发题的真实抽取：30 次请求全部结构有效，
事实完全一致 `23/30`、来源问题 `0`、下游精确题 `29/30`、误接纳 `0`、漏接纳 `1`。
`V8B-Q17` 的隐含 `has_paper` 关系是唯一影响最终接纳的残余漏项，没有为该题增加特判。

全新一次性复验集为 `cases/effect_first_fresh_v8b_once.json`。冻结清单为
`artifacts/effect-first-fresh-v8b-freeze.json`，验证命令：

```powershell
原型/.venv/Scripts/python.exe -B -X utf8 `
  原型/实验/开源分身/v8b/fresh_freeze.py verify
```

冻结后的 fresh live 已由负责人一次性运行：30 次请求全部结构有效并结算，事实完全一致
`23/30`、来源问题 `0`、下游精确题 `29/30`、误接纳 `0`、漏接纳 `1`。结果文件为
`artifacts/fact-extraction-fresh-v8b-once.json`，SHA-256
`0B1C28BA6A410D446E79DBBE09A0191F00F1066C0E5F7E2381F01F8234D9F048`。

唯一最终漏接纳是 `V8BF2-Q18`：一个场景同时要求打印行为和自带纸张关系，模型只抽取
打印行为，遗漏 `has_paper`。另有 6 题事实签名不一致，但均由条件层安全拒绝或未知处理。
这证明失败关闭边界有效，不证明事实抽取泛化有效。该批全新题已退役，不得重跑或据此调
阈值、提示词、关键词和规则；下一轮须使用新的隔离 `v8c` 开发集验证通用多条件覆盖。

模型接入点：

```python
from fact_extraction import JsonCompletionFactExtractor
from ablation import run_ablation_with_extractor

extractor = JsonCompletionFactExtractor(complete_json_callback)
report = run_ablation_with_extractor(
    dataset_path,
    extractor=extractor,
    reviewer=independent_reviewer,
)
```

`complete_json_callback` 只负责把提示词发送给模型并返回严格 JSON 文本；网络、
鉴权、费用台账和数据处理授权由调用方注入。默认入口不会发起网络请求。
