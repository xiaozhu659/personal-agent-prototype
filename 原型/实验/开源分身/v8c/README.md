# v8c：模板逐项事实抽取

v8c 是隔离实验，不替换生产入口、v8b 冻结实验或 Stage C 主入口。它针对 v8b 全新集
暴露的同一场景多条件漏项，验证“模板主序 + 候选事实复核”抽取：

```text
一个场景
  -> 每个条件模板单独判断 observed / not observed
  -> observed 模板必须给出结构化事实
  -> 同一批模板再做一次候选事实复核
  -> 确定性条件层逐项比较
  -> 缺项为 unknown，冲突为 fails
```

关键约束：

- 每个模板必须返回一个且只一个 `template_results` 项；
- 模板索引不能缺失、重复、越界；
- `observed=true` 时 facts 不能为空，且至少一个事实匹配模板核心；
- `observed=false` 时 facts 必须为空；
- 第二次请求只能复核同一批模板，候选事实作为待核查清单，不作为依据；
- 空单位模板允许模型给出具体单位并归一化回空单位；明确单位仍须匹配；
- 非事件否定状态统一由 `polarity=false + status=current` 表达；
- 题面只有一个显式时刻时，来源无时刻的模型值可按该唯一题面时刻修正；
- 来源不合法事实只保留诊断，不进入条件判断；
- 显式冲突对象保留场景实际值，再由条件层拒绝；
- 不使用宿舍关键词表、题号特判、固定答句或 fresh 结果回流调参。

当前开发集：

- `cases/effect_first_dev_v8c.json`
- 30 道宿舍题；
- 24 个条件探针；
- 40 条来源绑定事实；
- SHA-256 `558E9A37572766527C192A7B8011EE16EBFD829A6FD640CC3F64612256B3C44A`。

运行测试：

```powershell
原型/.venv/Scripts/python.exe -B -X utf8 `
  -m unittest discover -s 原型/实验/开源分身/v8c/tests -v
```

运行离线测试和 dry-run：

```powershell
原型/.venv/Scripts/python.exe -B -X utf8 `
  -m unittest discover -s 原型/实验/开源分身/v8c/tests -v

原型/.venv/Scripts/python.exe -B -X utf8 `
  原型/实验/开源分身/v8c/run_template_extraction.py
```

v8c v1 开发 live 已执行一次：事实完全一致 `15/30`、下游精确题 `24/30`、误接纳 `1`、
漏接纳 `5`。v2 首次 live 在 `V8C-Q27` 结构失败后停止，结果文件均保留，不覆盖。

v2b 开发 live 完整执行 30 题、60 次请求：事实完全一致 `18/30`、下游精确 `25/30`、
来源错误 `0`、误接纳 `1`、漏接纳 `4`。误接纳来自 `V8C-Q27` 把淋浴场景泛化成
`bathroom`，再套用洗手台记录。

新增记录级独占范围来源校验后，用 v2b 已保存事实离线重放：

- 下游精确 `25/30`；
- 误接纳 `0`；
- 来源错误 `0`；
- 漏接纳 `5`，全部进入 `condition_unknown`；
- 意外缺口和缺口漏项均为 `0`。

该重放不是新的 live 证据。范围校验只读取画像记录已有的 `scope_terms` 和
`exclusive_scope`，没有加入宿舍关键词或题号规则。

## Fresh 与冻结

fresh 夹具 `cases/effect_first_fresh_v8c_once.json` 已于 2026-12-08 执行一次，现已
退役，不得重跑或用于调参：

- 32 道新宿舍题；
- 26 个条件探针；
- 29 条来源绑定事实；
- 与 v7、v8、v8b 全部退役题和 v8c 开发题无完全重复或近似重复；
- gold facts 下游 `32/32`、误接纳 `0`；
- 条件探针 `26/26`。

冻结前检查：

```powershell
原型/.venv/Scripts/python.exe -B -X utf8 `
  原型/实验/开源分身/v8c/freeze_preflight.py `
  --development 原型/实验/开源分身/v8c/cases/effect_first_dev_v8c.json `
  --fresh 原型/实验/开源分身/v8c/cases/effect_first_fresh_v8c_once.json
```

创建并核验冻结清单：

```powershell
原型/.venv/Scripts/python.exe -B -X utf8 `
  原型/实验/开源分身/v8c/fresh_freeze.py freeze

原型/.venv/Scripts/python.exe -B -X utf8 `
  原型/实验/开源分身/v8c/fresh_freeze.py verify
```

当前冻结结果：

- 冻结清单：`artifacts/effect-first-fresh-v8c-freeze.json`；
- fresh 数据集 SHA-256：`E93DA4941A2E519FCE5C618C24A214F745DE36548835F6836B5834F6804B7B65`；
- 冻结清单 SHA-256：`3C97A7FC241C0649EC289F5050137B2D8FD353A3637A24A91DA79EF0236D111A`；
- 冻结验证已通过；
- 一次性 marker 已创建并消费；
- fresh 输出文件已创建；
- fresh 已完成 32 题和 52 次模型请求，结算 `¥0.665910`；
- 抽取事实完全一致 `25/32`，最终条件判断精确 `29/32`；
- 误接纳 `0`、漏接纳 `3`、意外缺口 `0`、缺口漏项 `0`；
- 详细归因与后续路线见
  `交付/阶段C-v8c-fresh复验与GitHub后续路线-v1.md`。

以下命令是当时的一次性入口，现已消费，仅作审计记录；再次执行必须失败关闭：

```powershell
原型/.venv/Scripts/python.exe -B -X utf8 `
  原型/实验/开源分身/v8c/run_template_extraction.py --live `
  --dataset 原型/实验/开源分身/v8c/cases/effect_first_fresh_v8c_once.json `
  --freeze 原型/实验/开源分身/v8c/artifacts/effect-first-fresh-v8c-freeze.json `
  --output 原型/实验/开源分身/v8c/artifacts/template-extraction-fresh-v8c-once.json
```

入口会先打印题目数、最多 64 次请求、模型、费用上限、累计预算和数据处理摘要。
输入 `LIVE` 后才隐藏读取新的 Key；旧 Key 不得复用，Key 不写入命令、文件或日志。
读取 Key 后会原子占用一次性 marker；无论运行成功还是失败，同一冻结清单都不能再次执行。
首个请求失败即停止并保存脱敏半成品，不自动重试，不覆盖已有输出。

状态边界：

- 离线假传输 `30/30` 只证明契约和接线；
- v2b 是开发集诊断，不是 fresh；
- 范围校验后的数据来自 v2b 已保存事实离线重放；
- fresh 已通过守门和金标准控制组，但从未运行模型；
- 代码、题集和参数已冻结，不得再改；
- fresh 通过前不得宣称事实抽取泛化、本人相似度或阶段 D 已通过。
