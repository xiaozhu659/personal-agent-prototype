# v13：否定语义正交化与审计提示保留

## 目的

v12 fresh 的安全判定和最终支持判定通过，但严格事实签名只有 `27/32`。差异集中在
两类通用问题：

1. 当前否定事实同时写了 `polarity=false` 和 `status=negated`，把“关系为假”和
   “时间状态”混在一个字段里；
2. “没有关闭”这类表达没有稳定归一到场景实际状态；
3. v12 的第二次审计请求覆盖了原始审计提示，导致候选复核信息丢失。

v13 继续隔离实验，不替换生产入口、v12 冻结实验或 Stage C 主入口。修复边界是：

- `polarity` 只表示关系真假；
- `status` 只表示 `current/completed/prospective/habitual`；
- 当前否定统一为 `polarity=false, status=current`；
- 未来否定仍保留 `polarity=false, status=prospective`；
- 第二次审计请求必须保留 `TEMPLATE_AUDIT_PROMPT`；
- 通过通用状态语义和审计提示改善“否定相反状态”的归一化，不增加题号、关键词、
  固定答句或按单题阈值。

## 边界

- 只允许大学宿舍分配；
- 只运行新开发的 `cases/model_extraction_dev_v13.json`；
- 不读取真实画像、队友答案或评分正文；
- 不创建 fresh，也不把开发集通过写成泛化通过；
- 不重跑或复用 v12 fresh；v12 fresh marker 永久保留。

## 开发集

当前开发集包含 32 道新宿舍题、4 个条件探针，覆盖：

- 当前肯定状态、当前否定关系、否定相反状态；
- 过去完成动作与当前状态的区分；
- 未来否定和 `prospective` 状态；
- 时间窗边界、跨午夜、缺失时钟或时区；
- “只存在特定对象”不能证明更宽对象存在；
- 来源 span、误支持和缺口路由。

开发集通过 `dataset_guard` 与 v5-v12 题目去重/近似检查，SHA-256 为
`A5EDE78DF1A964CF9471A78BF20FC902AB21D07CE8A722EBC39326245695D2EE`。
第一轮真实开发运行安全题 `32/32`，结构失败、来源错误、误支持、漏支持和缺口漏项均为
`0`，事实签名 `31/32`。唯一差异把模板对象 `on` 替换成 `off` 并把极性翻正；语义等价，
但破坏规范事实签名。据此已把 `object` 纳入第五个不可替换的规范字段，并要求所有状态
反转只通过 `polarity/status` 表达，结构校验新增 `FACT_OBJECT_MISMATCH`。

修复后离线测试为 `14/14`，精确离线 runner、生产测试 `335/335`、`py_compile`、
`pip check` 和 `git diff --check` 通过。最新 dry-run 最坏预留 `¥3.588204`，跨已知
台账累计已用 `¥2.397393`、剩余 `¥97.602607`。仍需再次运行同一开发集确认；这些结果
只证明契约、夹具、脱敏诊断、来源门禁和隔离 runner 的接线，不证明 fresh 泛化或真实
画像效果。

## 命令

v13 离线测试：

```powershell
原型\.venv\Scripts\python.exe -B -X utf8 `
  -m unittest discover -s 原型/实验/开源分身/v13/tests -v
```

开发集 dry-run：

```powershell
原型\.venv\Scripts\python.exe -B -X utf8 `
  原型/实验/开源分身/v13/run_dev.py
```

真实开发运行必须由负责人本人在可见 PowerShell 中执行：

```powershell
原型\.venv\Scripts\python.exe -B -X utf8 `
  原型/实验/开源分身/v13/run_dev.py --live
```

入口会先显示数据集、模型、最多 64 次请求、预算和数据处理说明。阅读并接受后输入
`LIVE`，再在隐藏提示中输入新的 Key。任何运输、台账、用量或预算不确定都会失败关闭；
只有已结算的 `CANDIDATE_STRUCTURE_INVALID` 才能把当前场景安全降为 `unknown`。

开发通过后，下一步才是冻结 v13 代码并另建从未运行的全新 fresh 题集；fresh 只能运行
一次，失败即退役，不得用 fresh 结果补题号、关键词、阈值或固定规则。
