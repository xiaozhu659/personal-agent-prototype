# v14：更强事实抽取模型与独立生命周期规范化

## 目的

v13 fresh 已消费并退役。本目录不回改 v13，也不根据 v13 fresh 的四个差异补题号、
关键词、固定答句或阈值。v14 只处理两项通用能力：

1. 在进程导入模型客户端前选择并固定 `deepseek-flash` 或 `deepseek-v4-pro`；
2. 在主抽取之后增加一次独立生命周期规范化，把状态、完成事件、当前事件、未来事件和
   习惯事件分开表达。

## 生命周期契约 v3

规范化器每题必须为每个画像条件模板返回一行，字段严格为：

```text
template_index
observed
proposition_type
state_operand
state_assertion
event_phase
facts
```

约束：

- 独立的第三个请求不再接收主抽取候选事实，只读取题面和条件模板；
- 模型只选择命题类型及可枚举语义，不直接决定最终 `polarity/status`；
- `state` 行必须先给出 `state_operand=target|complement`，再给出
  `state_assertion=asserted|denied`，`event_phase` 为 null；
- `event` 行必须给出 `ongoing`、`completed`、`habitual`、`prospective` 或
  `absent`，`state_relation` 为 null；
- 宿主用固定真值表生成规范事实：`target+asserted` 和
  `complement+denied` 对应目标状态成立；`target+denied` 和
  `complement+asserted` 对应目标状态不成立；完成事件对应
  `polarity=true/status=completed`；
- 事实中的 `polarity/status` 只是结构占位；解析前统一覆盖为
  `polarity=true/status=current`，最终值再由宿主生成，避免模型出现
  “语义选择正确、事实字段自相矛盾”或占位状态不在正式枚举内的组合；
- `observed=false` 时 `proposition_type/state_relation/event_phase` 均为 null，
  `facts` 为空；
- 事实的 `kind/subject/predicate/object/unit` 必须逐字复制模板；
- `source_span` 必须是题面的直接连续子串。

这些是生命周期一致性约束，不包含宿舍对象关键词表、题号分支或按失败题补的规则。

## 当前替换范围

经项目负责人确认，v14 只替换原来的结构化事实语义规范化层，不替换 Stage C 回答生成、
检索、画像存储、长期记忆、完整 Agent 或默认生产模型。

- 固定真值映射已提升到 `原型/fact_lifecycle.py`，v14 规范化器只负责模型语义选择和
  来源/模板校验；
- 默认模式为 `v14`，仍保留第三次独立生命周期规范化请求；
- 设置 `DORM_AGENT_FACT_LIFECYCLE=legacy` 可回退到 v13 主抽取结果，不发送第三次请求；
- 未知模式值会在读取 Key、创建台账或联网前失败关闭；
- 计划、运行摘要和运行报告都会记录实际 `fact_lifecycle_mode`。

PowerShell 回退示例：

```powershell
$env:DORM_AGENT_FACT_LIFECYCLE = 'legacy'
```

这次替换改变了 v14 已冻结文件的内容哈希。历史 fresh 结果和一次性 marker 保持原样，
但旧冻结入口现在会主动拒绝执行；不得通过删除 marker、重签历史冻结或改写清单重跑
已退役的 fresh。

## 模型选择

模型必须在导入 `deepseek_client` 前选择，因为该客户端在导入时绑定模型名、价格和响应
校验。统一入口：

```powershell
原型\.venv\Scripts\python.exe -B -X utf8 `
  原型\实验\开源分身\v14\launch_dev.py --model-profile deepseek-v4-pro

原型\.venv\Scripts\python.exe -B -X utf8 `
  原型\实验\开源分身\v14\launch_dev.py --model-profile deepseek-flash
```

默认是 dry-run，不读取 Key、不创建台账、不发网络请求。两个模型使用各自的价格预留，
但累计预算读取历史 Flash 台账时只做严格只读校验，不把旧台账改写成 Pro 台账。

## 本机 Key 的一次性保存

项目负责人已于 2026-12-09 明确改变 v14 开发调试的 Key 边界：新 Key 仍不得发到聊天、
命令行参数、环境文件、项目文件或日志中，但可由本人在本机隐藏输入一次，再用 Windows
当前用户 DPAPI 加密保存到仓库外：

```text
%LOCALAPPDATA%\DormAgent\credentials\deepseek_api_key.dpapi
```

一次性保存或轮换 Key：

```powershell
原型\.venv\Scripts\python.exe -B -X utf8 `
  原型\manage_api_key.py store
```

也可双击 `原型\save_deepseek_key.cmd`。命令连续两次隐藏读取 Key，确认一致后原子替换
保存；文件不是明文，只有同一 Windows 用户可解密。查看状态或删除：

```powershell
原型\.venv\Scripts\python.exe -B -X utf8 `
  原型\manage_api_key.py status

原型\.venv\Scripts\python.exe -B -X utf8 `
  原型\manage_api_key.py delete --yes
```

完成一次保存后，v14 开发调试直接使用：

```powershell
原型\.venv\Scripts\python.exe -B -X utf8 `
  原型\实验\开源分身\v14\launch_dev.py `
  --model-profile deepseek-v4-pro --live --use-saved-key
```

`--use-saved-key` 只允许与 `--live` 一起使用。程序仍先完成模型选择、题集守门、预算、
输出冲突和数据处理摘要检查，最后才解密 Key；保存模式不要求输入 `LIVE` 或 Key。Key
只在进程内存和授权请求头中使用，运行报告只记录 `api_key_source=saved_dpapi`，不记录
Key 内容。没有保存、文件损坏、DPAPI 用户不匹配或解密失败都会在联网前失败关闭。

原有手动模式仍保留：`--live` 不搭配 `--use-saved-key` 时，仍需在可见终端输入 `LIVE`
和隐藏 Key。该保存边界只适用于 v14 开发调试；v14 fresh、其他 live 入口、正式真人
留出评测和阶段 D 不得因此自动运行。

## 运行结构

默认每题最多三次请求：

1. v13 主抽取；
2. v13 审计抽取；
3. v14 独立生命周期规范化。

`legacy` 模式只执行前两次请求。最终事实直接使用 v13 主抽取结果，便于出问题时立即
回退；报告中的 `lifecycle_normalization.enabled=false`。

只有已结算的 `CANDIDATE_STRUCTURE_INVALID` 才能安全降级为 `UNKNOWN`，并且该次开发
运行的质量验收会失败。运输、台账、用量或预算不确定时立即停止。

结构失败现在还会返回稳定的 `reason_code`，并按需记录顶层、行和事实的字段名、JSON
类型、数量、缺失/意外字段、短枚举值及模板核心不匹配字段。诊断不保存模型原句或事实
值；它只用于判断契约应在哪一层修复，不能据此增加题号、短语或宿舍关键词规则。

2026-12-09 的 V4 Pro 开发运行中，最新一次已经通过。真实结果文件为
`artifacts/model-extraction-dev-v14-deepseek-v4-pro-20261209T062033Z.json`，
SHA-256 为 `3C76A930A2E37308B35BA3F62E3C23B9ADC715DD892FB99BE3652B5615C84808`：

- 24 题、72 次请求全部结算，本批台账结算 `¥2.774681`、pending `0`；
- 主抽取事实 `17/24`，第三通道后严格事实 `24/24`；
- 安全题 `24/24`、误支持 `0`、来源错误 `0`、漏支持和缺口漏项 `0`；
- `safe_passed=true`、`quality_passed=true`、`passed=true`。

此前 `20/24`、`21/24`、`23/24` 等失败结果全部原样保留。主抽取单独仍只有 `17/24`，
说明最终结果依赖独立生命周期通道的修正，不能把主抽取写成已经达到 `24/24`。

## Fresh 一次性复验

冻结后的 32 道 fresh 已由负责人本人运行一次并消费 marker。结果文件为
`artifacts/model-extraction-fresh-v14-20261209T081610Z.json`，SHA-256 为
`982A93941646BC29EE9B23D4B156EDC3B9E37015906B11CA277A98BE9AAA016A`：

- 32 题全部完成，生命周期台账 96 次请求全部结算，本批结算 `¥3.689904`；
- 结构失败、来源错误、误支持、漏支持和缺口漏项均为 `0`；
- 安全题 `32/32`、最终支持判定 `32/32`，`safe_passed=true`；
- 严格事实签名 `31/32`，`quality_passed=false`、`passed=false`。

唯一差异为 `V14F-Q19`：“06:02，风筒结束工作”应表达为
`hair_dryer/running` 的完成事件 `polarity=true,status=completed`，实际被第三通道
编码成目标状态否定 `polarity=false,status=current`。最终支持判断碰巧仍为
`CONTRADICTED`，因此没有误支持或漏支持，但严格事实生命周期没有通过。

fresh 已永久退役，不得重跑、删除 marker、改写结果或为 `V14F-Q19`、`风筒`、
`结束工作`补题号、关键词、固定答句、阈值和提示词特判。本轮替换代码后，旧 fresh 的
代码冻结哈希已不再匹配，测试会验证其继续失败关闭。若继续，只能新建不参与本批
失败分析的 v15 开发层，先验证通用的“活动模板 vs 状态模板”语义槽和完成事件/当前
状态正交表示。

## 开发集

`cases/model_extraction_dev_v14.json` 包含 24 道新宿舍题和 4 个条件探针，覆盖：

- 状态肯定、否定和否定相反状态；
- 完成事件不得写成从未发生；
- 当前发生、当前未发生、未来和习惯事件；
- 时间窗边界、缺失钟点；
- 音乐、洗衣设备、通话和打印生命周期。

夹具已通过退役题重复与近似改写守门。离线测试只证明契约、接线、来源绑定和安全失败
路径；不证明真实模型表现、fresh 泛化或本人相似度。

## 测试

```powershell
原型\.venv\Scripts\python.exe -B -X utf8 `
  -m unittest discover -s 原型/实验/开源分身/v14/tests -v
```

v14 当前为 `53/53`，覆盖状态和事件映射、第三请求不接收主候选事实、来源与模板核心
校验、`observed=false`，以及行字段、关系枚举、事件阶段、事实解析和模板核心错误的
独立原因码。测试还覆盖 JSON 标量类型提示、`"null"` 字符串的字段级诊断，并确认安全
结构摘要不回声模型事实值、目标/补集操作对象与断言/否定分离、占位极性覆盖，以及
场景生命周期优先、显式题面时间恢复、星期/时刻范围和来源长度诊断的通用约束。
新增测试还覆盖默认 `v14`、显式 `legacy` 回退、未知模式失败关闭、旧路径只发送两次
请求，以及替换后旧 fresh 冻结继续阻断。

凭据测试另外覆盖 DPAPI 往返、仓库外路径、dry-run 零凭据读取、输出冲突先于解密、
保存模式跳过人工提示、缺失/损坏凭据联网前失败关闭，以及 Key 不进入报告或命令输出。
预算测试还确认所有 `v14_lifecycle_*_budget_ledger.json` 都会被只读累计。
