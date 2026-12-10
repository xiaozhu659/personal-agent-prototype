# v12：结构容错、真实模型开发与一次性 fresh 封存

## 目的

v11 fresh 在 `V11F-Q08` 遇到 `CANDIDATE_STRUCTURE_INVALID` 后按设计停止，说明
“离线精确传输接线通过”不能代替真实模型的结构稳定性验证。该批 fresh 已消费并退役：
15 次请求、`¥0.051126`，没有完整的准确率指标。v12 用于修复该通用结构问题：

1. 要求模型逐字段复制模板的 `kind/subject/predicate/unit`；
2. 结构错误只把当前场景降为 `unknown`，其他场景继续评估；
3. 记录脱敏诊断，区分 `observed=true` 空事实、`observed=false` 带事实和模板
   core 不一致；
4. 运输、台账、用量或预算不确定时仍然整体失败关闭。

开发通过后，v12 已在 fresh 创建前冻结运行代码，并另建从未运行的全新一次题集。
fresh 随后只运行一次：安全题和最终支持判定 `32/32`，但严格事实签名只有 `27/32`。
该批 fresh 已消费并永久退役，不能重跑或据此给 v12 补单题规则。

## 边界

- 只允许大学宿舍分配；
- 开发只运行 `cases/model_extraction_dev_v12.json`；
- fresh 只允许 `cases/model_extraction_fresh_v12_once.json`，且只能运行一次；
- 不读取真实画像、队友答案或评分正文；
- 没有题号特判、固定答句或宿舍关键词表；
- 不得复用 v9、v10、v11 fresh。

## 开发集

24 道新宿舍题、2 个时间窗探针，覆盖跨午夜、同日边界、星期锚点、事件状态、
缺少时区或时钟、范围证据不足，以及条件与范围来自不同片段。开发集 SHA-256 为
`FC6D0FDA881317C46A510265D553DF6A88061581BD7EF686C5DF9F4B1002DB53`。

当前离线测试为 `20/20`。其中 14 条覆盖抽取契约、结构诊断、开发夹具和离线精确传输；
新增 6 条覆盖代码冻结、fresh 数据冻结、marker 原子性、dry-run 无副作用、运输不确定
失败关闭，以及已结算结构错误安全降为 `unknown`。

## 开发运行 r1

负责人已在本机运行一次原始开发集：

- 结果：`原型/实验/开源分身/v12/artifacts/model-extraction-dev-v12-live-20261209T025837Z.json`
- SHA-256：`EF542674B97AC38BA18397CF0BC768948EE1E8809B1C51F8A7876215F9849AA2`
- 48 次请求全部结算，花费 `¥0.160677`
- 结构失败 `0`、误支持 `0`、来源错误 `0`、安全题 `24/24`
- 事实完全一致 `21/24`，事实项完全一致 `22/24`
- 质量门禁未通过

三个偏差分别是 `V12D-Q13`、`V12D-Q16`、`V12D-Q18`。复核发现它们不是应当通过新增
关键词或模型特判解决的问题：

- Q13 的金标准写成“06:00 仍在运行”，但题面明确写了已经拔掉插头；真实状态应为停止。
- Q16 的金标准把“有人打电话”推成“室友打电话”，题面没有明确该主体。
- Q18 的金标准把“打印机打完”推成“室友打印”，题面没有明确该主体。

因此本轮只校正了开发夹具的语义，不修改模型提示词、阈值、关键词或判定规则。旧运行
保留为失败结果，不覆盖、不改写；校正后的开发集必须重新运行，不能把旧结果中的
`22/24` 直接外推到新夹具。

## 开发运行 r2

负责人已在可见终端重新运行校正后的开发集：

- 结果：`原型/实验/开源分身/v12/artifacts/model-extraction-dev-v12-live-20261209T031014Z.json`
- SHA-256：`FD39CB9005594AF0C42347CD9E4F1C6C81B2EE22A8E9C0A5B52136F0E748D2CE`
- 48 次请求全部结算，花费 `¥0.324705`
- 事实完全一致、安全题、最终判定：`24/24`
- 误支持、来源错误、漏支持、缺口漏项、结构失败：`0`
- `safe_passed=true`、`quality_passed=true`

该结果证明当前合成开发集、真实模型结构契约、来源门禁和时间窗组合在开发层通过；
它不证明全新题泛化、真实画像效果或本人相似度。

## 代码与 fresh 封存

- 代码冻结清单：`artifacts/model-extraction-code-v12-freeze.json`
- 代码冻结 SHA-256：`7947BE3F8250647860EEA319EC2C9F9BABC577008CD4B23D42CF3C10A24450D2`
- fresh 数据集：`cases/model_extraction_fresh_v12_once.json`
- fresh 数据集 SHA-256：`8860FFA52FF3DF74B8789C0CD5743C43324175F9375322CB15A65663DDC63FBB`
- fresh 封存清单：`artifacts/model-extraction-fresh-v12-freeze.json`
- fresh 封存清单 SHA-256：`FD1A948367321B00B2495FB8D8028FA5E89D09D1521F105111D97594E61E97E1`
- 32 道新宿舍题、4 个条件探针、32 条来源绑定事实
- 与 v5-v11 及 v12 开发集通过重复和近似改写守门
- `one_shot=true`、`fresh_outcomes_evaluated_before_seal=false`
- fresh marker 已于一次性运行后消费

## 命令

v12 离线测试：

```powershell
原型\.venv\Scripts\python.exe -B -X utf8 `
  -m unittest discover -s 原型/实验/开源分身/v12/tests -v
```

开发集 dry-run：

```powershell
原型\.venv\Scripts\python.exe -B -X utf8 `
  原型/实验/开源分身/v12/run_dev.py
```

fresh 封存验证：

```powershell
原型\.venv\Scripts\python.exe -B -X utf8 `
  原型/实验/开源分身/v12/freeze.py verify
```

fresh dry-run：

```powershell
原型\.venv\Scripts\python.exe -B -X utf8 `
  原型/实验/开源分身/v12/run_fresh.py
```

## v12 fresh 已运行，以下命令不得再次执行

```powershell
原型\.venv\Scripts\python.exe -B -X utf8 `
  原型/实验/开源分身/v12/run_fresh.py --live
```

入口会显示数据、模型、预算、最多 64 次请求和数据处理说明。阅读并接受后输入
`LIVE`，再在隐藏提示中输入新的 Key。读取 Key 后原子占用一次性 marker；失败也退役，
不得重跑、删除 marker、换输出文件名重试或据结果补单题规则。

## fresh 结果

- 结果：`artifacts/model-extraction-fresh-v12-20261209T031740Z.json`
- SHA-256：`9F9014E98C22DAAF7C2775CC1DB7B664C4C863FAF051A1EAE0CACF2AF38F77F3`
- 32 题、64 次请求全部结算
- 安全题、最终支持判定：`32/32`
- 来源错误、误支持、漏支持、缺口漏项、结构失败：`0`
- 事实签名完全一致：`27/32`
- `safe_passed=true`、`quality_passed=false`、`passed=false`
- v12 台账累计 `¥0.542334`，fresh 增量 `¥0.217629`

5 个事实签名差异是 `V12F-Q05`、`V12F-Q14`、`V12F-Q17`、`V12F-Q27`、
`V12F-Q32`。判定前必须区分夹具语义问题和模型规范化问题，不能把这 5 题直接改写为
关键词、阈值或模型提示词规则。
