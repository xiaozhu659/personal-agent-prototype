# 关系试衣间 v38：reason_code 模型可见输出合同对齐与离线准备

更新日期：2026-12-20

v38 是全新隔离目录，只修正 v37 真实开发小样暴露的一个通用合同缺口：解析器要求 `reason_code` 为 2 至 80 个大写 ASCII 字母、数字或下划线，但模型实际收到的生成请求没有说明这一格式，系统提示也没有写明必须大写。v38 把同一规则同时写进模型可见请求与系统提示，并增加请求合同防漂移校验；解析器仍严格拒绝小写，不做修字、兼容、重试或回放。

本版属于关系试衣间 v38，与仓库中的“开源分身/v38”无关。v38 未修改 v0 至 v37、旧冻结、旧台账或 v37 仓库外真实证据。

## 修复内容

- `decision_contract.py` 中的 `_generation_output_contract` 统一构造模型可见合同。`output_contract.reason_code` 明确给出 `type=string`、`pattern=^[A-Z0-9_]{2,80}$`、长度 `2..80`、`ascii_uppercase_machine_code_only=true`，并说明只能使用大写 ASCII 字母 A-Z、数字 0-9 和下划线，举例如 `ASK_FOR_CLARIFICATION`，小写、空格、连字符和自然语言句子均不接受。
- `natural_adapters.py` 的生成系统提示再次明确同一大写机器码要求，并让模型以 `output_contract.reason_code` 为准确规则。生成请求与系统提示会在真实 HTTP 请求中一起发送。
- `context_from_generation_request` 重建上下文后，会重新计算完整 `output_contract` 并逐字段比较；改写正则、长度、格式说明或任何其他合同字段均以 `DECISION_REQUEST_INVALID` 失败关闭。
- `parse_decision_candidate` 的严格解析没有放宽。v37 实际失败的小写 `need_other_boundary_before_proposal` 仍在解析阶段以 `DECISION_REASON_CODE_INVALID` 拒绝；对应大写机器码 `NEED_OTHER_BOUNDARY_BEFORE_PROPOSAL` 才能通过结构解析。这里没有把 v37 原始证据取出修字后当作新样本。

## 隔离后的运行身份

- 授权标记：`V38_CONTROLLED_AUTONOMOUS_DECISION`，当前未取得，不代表已经授权。
- 生成端口：`v38-autonomous-decision-deepseek-flash-generator`。
- 复核端口：`v38-autonomous-decision-deepseek-flash-reviewer`。
- 两端固定 `deepseek-flash`，同模型二次复核仍不是独立模型裁判。
- 证据库格式：`relationship-fitting-room-v38-decision-evidence-v1`。
- 默认台账：`%LOCALAPPDATA%\DormAgent\v38_decision_generation_budget_ledger.json` 与 `v38_decision_reviewer_budget_ledger.json`；当前均未创建。
- 六道开发夹具更名为 `V38D01` 至 `V38D06`，场景内容保持 v37 的合成开发集，不针对真实失败改题。案例集摘要为 `725db158f3326edb20f3951b327c045a1c6dbca52682409bf09cd41fd23c8938`。

## 计划与预算

真实生成与复核仍各最多 `24` 次，共 `48` 次请求。新增模型可见合同使生成请求的保守字节上界由 `37,177` 增至 `37,748`：

| 项目 | v38 上限 |
| --- | ---: |
| 生成请求 | 24 次，单请求最多 37,748 字节，输出上限 2,400 token |
| 复核请求 | 24 次，单请求最多 48,720 字节，输出上限 1,536 token |
| 生成保守预留 | ¥6.818112 |
| 复核保守预留 | ¥7.900416 |
| 合并保守预留 | ¥14.718528 |
| 程序硬上限 | ¥15.00 |

这是按请求字节与输出上限计算的保守预留，不是实际账单。v38 冻结记录 `real_model_calls_executed=0`，当前真实模型调用 `0`、费用增量 `¥0`，未读取保存 Key、真实画像、私人答案或正式留出。

## 离线演练

`run_decision_development.py offline` 只使用确定性 v33 脚本策略和进程内假密文，模拟同一请求、严格解析、双端口、v33 主机二次校验、证据分批和公开报告。结果为六案完成 `6/6`、决定 `19`、脚本生成 `19`、脚本复核 `19`、自动接纳 `19/19`，九类行动全部覆盖；三批临时证据 `8/8/3` 保存生成与复核原文各 `19` 份并重载通过，随后删除。真实网络调用 `0`，公开报告不含候选正文或复核原文。

这些离线 `19/19` 只证明新合同、接线、主机拒绝和失败关闭，不证明真实 Flash 能稳定返回合法机器码、能作出合理行动选择或具有自然语义质量。

## 文件

| 文件 | 作用 |
| --- | --- |
| `cases.py` | 六道隔离后的合成决策案例 |
| `decision_contract.py` | 模型可见合同、防漂移校验、严格解析与复核合同 |
| `controlled_provider.py` | 双模型端口到 v33 主机合同的桥接 |
| `offline_ports.py` | 离线脚本生成与脚本复核夹具 |
| `decision_evidence_vault.py` | 仓库外 DPAPI 分批证据库 |
| `natural_adapters.py` | 默认关闭的 v38 Flash-only 适配器与系统提示 |
| `run_decision_development.py` | `plan/freeze/offline/live`，live 仍需单独精确授权 |
| `tests/test_autonomous_decision_v38.py` | 合同、隔离、预算、证据、失败关闭和旧哈希回归 |

## 产物与验证

| 产物 | 大小 | 文件 SHA-256 | 内部摘要 |
| --- | ---: | --- | --- |
| `artifacts/development-freeze-v1.json` | 25,362 字节 | `7ac9a198dd93a3f98e8814f6a7c7bea548ebbfcc25b2c2629e730e5b633a9b0c` | `503cb529918fb598712ef49533f9641324cd7ddd3e2a5cea68059cc0600edc5f` |
| `artifacts/offline-development-rehearsal-v1.json` | 32,056 字节 | `f3497641ea32ec8fc14636c9feb85c125e40650f5107a02b826069dd3b8b03cc` | 以冻结摘要 `503cb529…0edc5f` 绑定 |

冻结绑定 `17` 个源码与依赖摘要、六案和完整计划。v38 专项 `20/20`，七个实现文件与测试文件通过 `py_compile`；回归 v37 `19/19`、v36 `11/11`、v35 `22/22`、v34 `12/12`、v33 `18/18`、v23 `16/16`。v37 冻结与离线报告哈希保持 `44b3c49d2fff74838d6dc468398063684c7d5c36a6cc504fc721887540061fad` 与 `f271865170f3ad7d526c53f9882e33e57edaed6abffe79bac9d78a16340b3239`。

专项新增覆盖：模型实际收到的系统提示与用户请求都包含 `reason_code` 大写格式；小写失败形状继续被拒绝而对应大写机器码可通过解析；篡改模型可见合同会失败关闭；旧 v37 真实产物哈希不变。

## 复现

```powershell
python "原型/实验/关系试衣间/v38/run_decision_development.py" plan
python -m unittest discover -s "原型/实验/关系试衣间/v38/tests" -p "test_*.py" -v
```

`artifacts/` 已封存，不覆盖。`live` 默认关闭；当前没有 v38 真实授权，不得运行 `live`、读取保存 Key、创建真实台账或向 v37 旧运行目录补跑。获得新的明确授权时仍须写明模型、最多 `48` 次请求、范围、运行目录和 `¥14.718528` 保守预留，并遵守单次尝试与失败不重试。

## 下一步

当前准确状态是：**v38 的模型可见合同对齐、隔离身份、离线演练、冻结和文档封存完成；真实调用 `0`，费用增量 `¥0`，v38 授权未取得。**

是否执行一次新的真实开发小样，由负责人另行明确授权。即使未来获授权，也只能回答模型是否能遵守新的可见合同并进入复核与主机校验；真实行动选择质量仍需本机人工复核，之后才评估是否接回 v34 多日生活、v35 表达或 v36 时间线。v38 尚未修改或接入这些版本。
