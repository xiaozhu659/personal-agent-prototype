# v17 小批次严格语义核验

`v17/` 是 v16 fresh 结构失败后的隔离修复层。它不修改 v16 冻结代码、生产入口、
真实画像或长期记忆后端，只验证“来源文本是否逐字段支持归一化事实”，并重点解决
一次提交 40 条时 JSON 结构不稳定的问题。

## 本层做了什么

- 仍使用 DeepSeek V4 Pro 的严格三态判断：`support`、`contradict`、
  `insufficient`。
- 默认每批 10 条，顺序执行；每批都要求 ID 集合完全一致、字段类型合法、
  `support_quote` 逐字来自同一来源。
- 任一批结构失败立即停止，不自动重试，不继续后面的批次。
- 只保存脱敏后的结构诊断：JSON 语法、顶层形状、缺失/重复/未知 ID、字段、
  verdict、quote、reason 等问题计数，不保存原始模型回答或来源内容到日志。
- `support` 必须为空 `mismatched_fields`；`contradict` 必须至少指出一个冲突字段。
- 评估同时区分：
  - 安全：错误事实不能被接纳；
  - 质量：字段变异必须判为 `contradict`，不能只用 `insufficient` 代替，并且
    必须命中实际变异的字段。

## 数据与冻结

- 开发集：20 条，10 个新宿舍场景，每个场景一条正确事实和一条字段变异事实；
  SHA-256 为 `046748F5CA2E3AD275DCBC073482C6E1FD091C7CBBFBC5C17A6B0B22887486EE`。
- 代码冻结：`artifacts/semantic-code-freeze-v17.json`，
  SHA-256 为 `DC5538CE52690F3F36B4B90099A65F74B8FCD1045C718E45E3FE0C1F2A0ED0F9`。
- 冻结后生成 fresh：40 条，20 个新宿舍场景，每个场景一条正确事实和一条字段变异；
  十个字段各覆盖两次，SHA-256 为
  `C008F385F9A0C41DB5D96EB41B738F13D8B349FD497BA92F4727EE66D5D53903`。
- fresh 封存清单：`artifacts/chunked-semantic-fresh-v17-seal.json`，
  SHA-256 为 `D4211DDF67511D694132BE90AF8E92D374AA4550F9386A4F9955558559467095`。
- live 必须同时匹配代码冻结、fresh 封存清单和题集 SHA；一次性 marker 已消费，
  该批 fresh 永久退役，不能重跑或据其失败/成功结果补题号、关键词、阈值、提示词。

## 结果

开发 live：

| 指标 | 结果 |
| --- | ---: |
| 正确事实接纳 | 10/10 |
| 字段变异拒绝 | 10/10 |
| 字段变异判为 `contradict` | 10/10 |
| 命中预期变异字段 | 10/10 |
| 误接纳 | 0 |
| 漏支持 | 0 |
| `insufficient` 代替矛盾 | 0 |
| 请求批次 | 2 |
| 结构有效批次 | 2/2 |
| 实际结算 | ¥0.098552 |

fresh 一次性 live：

| 指标 | 结果 |
| --- | ---: |
| 正确事实接纳 | 20/20 |
| 字段变异拒绝 | 20/20 |
| 严格 verdict 完全正确 | 40/40 |
| `contradict` 并命中变异字段 | 20/20 |
| 误接纳 | 0 |
| 漏支持 | 0 |
| `insufficient` 代替矛盾 | 0 |
| 请求批次 | 4 |
| 结构有效批次 | 4/4 |
| 输出截断 | 0 |
| 实际结算 | ¥0.192219 |

开发报告：
`artifacts/chunked-semantic-dev-v17-20261210T061744Z.json`，
SHA-256 为 `48B158A6344E9FAC100EB557DF1A7AA648BC31C39E72027653183EDFEB3FBC76`。

fresh 报告：
`artifacts/chunked-semantic-fresh-v17-20261210T062049Z.json`，
SHA-256 为 `48D62B0632536916267B136DAA6C50CC6846EB037C74A1C7C14E1A6322DBE4F0`。

本层累计实际结算为 `¥0.290771`，没有待核对请求。一次性 marker 位于
`artifacts/fresh-chunked-semantic-v17-once.marker`。

## 怎样理解结果

这次通过证明的是：

> 在冻结代码、独立合成 fresh 和 10 条小批次条件下，严格语义裁判能稳定区分
> 正确 source-fact 对与十个字段的变异对，且 JSON 结构不再出现 v16 的大批次失败。

它没有证明：

- 整个 v16 证据链、事实抽取、生命周期规范化或检索已经通过；
- 真实画像资料已经足够；
- Agent 的自然语言回答、有限推断或本人相似度已经通过；
- 可以跳过完整合成画像端到端复验直接替换生产支持层。

v15/v16 的完整合成画像离线重放仍只有 `21/36` 与金标准完全一致，因此下一步只能把
v17 当作候选语义验证器接回完整证据链，重新做端到端开发验证和新的冻结 fresh；
不能把本 README 的 `40/40` 写成整个项目完成度。

## 离线测试

```powershell
原型\.venv\Scripts\python.exe -B -X utf8 `
  -m unittest discover -s 原型\实验\开源分身\v17\tests -v
```

本次冻结前回归还通过：生产原型 `342/342`、v16 `48/48`、v17 `14/14`、
`pip check`、`py_compile`。这些测试只验证契约和接线，不替代 fresh。
