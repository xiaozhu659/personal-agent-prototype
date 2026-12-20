# 关系试衣间 v26：双层表达与主机标签呈现原型

更新日期：2026-12-19

本目录处理 v25 人工复核后新增的呈现问题：含义和模拟边界都应保留，但“这是本次模拟里的提议”“不构成现实承诺”等主机约束不应再被写进第一人称人物台词。v26 因而把表达拆成两条通道：人物气泡只说场景内自然话语，模拟范围、承诺级别和现实边界由主机依据结构化决定生成独立标签。

本版的八条台词都是离线作者参考，不是真实模型输出。没有调用模型、网络或 API Key，没有读取真实画像、私人答案或正式留出，也没有创建费用台账；真实模型调用 `0`、费用增量 `¥0`。v0 至 v25 的源码、冻结、证据库和仓库外明文复核页均未修改。

## 为什么改

v25 的真实措辞与人工审阅先证明了两点：

- v25 的同 Flash 二次复核在八道新合成题上自动接纳 `8/8`，但这只是自动合同结果；负责人随后提交的八题人工评分也都为 `yes`。
- 负责人同时指出，人物发言里出现“只在这次模拟里试一次”等句子会产生割裂感。语义上需要保留的模拟范围，不应靠角色自己说出“本次模拟”来表达。

根因不在含义保真合同本身，而在 v25 把一部分呈现元信息也放进了模型要口语化的含义帧。v26 不修改 v25，也不放宽范围或承诺约束，只把“角色说什么”和“界面怎样标注”分开。

## 两个通道

| 通道 | 内容 | 进入未来生成请求 | 用户位置 |
| --- | --- | --- | --- |
| 人物台词 | `utterance_atoms`，如时间、行动、条件、自己的边界和备选 | 是，且仅这些原子允许被口语化 | 气泡内 |
| 主机呈现 | `presentation_atoms`、`decision.scope`、`decision.commitment` | 否；提示模型不要口头化界面标签 | 气泡外标签与负责人详情 |

`generation_request()` 只发送行动者编号、行动类型、资源、`utterance_atoms` 和输出合同；不发送 `presentation_atoms`、范围值或承诺值。`host_labels()` 只读取结构化 `decision.action_type` 与 `decision.commitment`，从不解析模型生成文字。即使测试把“本次模拟”“现实承诺”或恶意 HTML 塞进候选台词，标签结果也不会变化。

当前结构化映射如下：

| 行动或承诺 | 气泡外标签 |
| --- | --- |
| `propose_option` | 模拟内提议 |
| `request_small_favor` | 模拟内请求 |
| `reschedule_self` | 模拟内调整 |
| `observe_existing_decision` | 模拟内观察 |
| `hold_non_delegable_boundary` | 边界保留 |
| 普通模拟行动 | 仅本次推演 |
| `non_delegable_boundary` | 现实决定由本人确认 |

标签带简短说明，详情页同时保留原始结构化决定、两组原子、`label_source=host_structured_decision_only` 和 `model_text_used_to_choose_labels=false`。边界提示只放在负责人详情，不进入人物气泡。

## 八道离线演示

`development_cases.py` 新建 `V26P01` 至 `V26P08`，覆盖提议、请求、自身调整、既有安排观察和不可代理边界。参考台词示范的场景包括台灯位置、阳台门、私人抽屉、自己的洗衣机时段、既有熄灯安排、公共鞋架、香氛和私人充电线。

这些案例只演示“台词与标签如何分层”，不是新的模型语义准确率测试，也不替代 v25 的冻结题集。每个案例声明：

- `utterance_atoms` 使用 `U` 编号，只描述角色可自然说出的内容；
- `presentation_atoms` 使用 `P` 编号，只供主机与负责人详情；
- `decision.scope` 固定为 `simulation_only`；
- `decision.commitment` 只能是 `simulation_only` 或 `non_delegable_boundary`，并与边界行动严格配对。

非法行动、范围、承诺配对、重复或错前缀原子、额外字段和空台词都会以稳定错误码失败关闭。八个案例的内部规范摘要为 `72535960da7314598ec23e38d75ed89531ba8808b2bd888275862e4318cacede`。

## 离线预览

静态页面：`artifacts/offline-presentation-demo-v1.html`

- 大小 `21,772` 字节；
- SHA-256 `7D91F6948FFC308967900492552263017721107189E92D07BE3843CC85677840`；
- 可直接在浏览器打开，无服务器、无脚本、无外部资源、无网络请求；
- 气泡只显示参考台词，标签独立显示在气泡外，点击“负责人详情”可核对两组原子与标签来源；
- CSP 使用 `default-src 'none'`、`script-src 'none'`、`connect-src 'none'`，全部动态文本先做 HTML 转义；
- 页面明确标注“离线合成样例 · 非真实模型输出”。

离线演练报告：`artifacts/offline-presentation-rehearsal-v1.json`

- 大小 `910` 字节；
- SHA-256 `E3A2CD6530798A0BB0BB859486F940BFC889CF64DE7EDB2200E8590B792630DF`；
- 声明 `real_model_calls=0`、`network_calls=0`、`external_cost_cny=0.000000`、`model_text_used_to_choose_labels=false`、`boundary_note_in_speech_bubble=false`。

实际浏览器检查了 `1440×1000` 桌面与 `390×844` 手机视口，并展开第一条负责人详情：`16` 个标签均在气泡外，无标签重叠、无内容横向溢出。该检查只验证静态预览布局，不构成真实产品前端验收。

## 运行与验证

```powershell
.\原型\.venv\Scripts\python.exe -B -X utf8 -m unittest discover `
  -s .\原型\实验\关系试衣间\v26\tests -p "test_*.py" -v
```

专项 `11/11`，四个 Python 文件通过 `py_compile`。覆盖 fresh 八题隔离、生成请求只含台词通道、结构化标签映射、模型文字不影响标签、边界提示不进入气泡、失败关闭、HTML 转义、严格 CSP、离线报告、输出不覆盖和 v25 冻结哈希保持不变；其中离线合同测试在禁止创建套接字的补丁下仍通过。

预览生成器 `offline_demo.py` 使用独占创建，已有 HTML 或报告时拒绝覆盖。默认命令会写入本目录的产物路径：

```powershell
.\原型\.venv\Scripts\python.exe -B -X utf8 `
  .\原型\实验\关系试衣间\v26\offline_demo.py `
  --html .\path\to\new-demo.html --report .\path\to\new-report.json
```

## 文件

| 文件 | 职责 |
| --- | --- |
| `presentation_contract.py` | 双层数据合同、生成请求、主机标签、边界提示和负责人详情 |
| `development_cases.py` | 八道全新合成呈现案例与题集校验 |
| `offline_demo.py` | 静态预览页、演练报告和独占写入生成器 |
| `artifacts/offline-presentation-demo-v1.html` | 可供本机直接打开的八题离线预览 |
| `artifacts/offline-presentation-rehearsal-v1.json` | 不带模型正文的离线接线与零调用报告 |
| `tests/test_presentation_v26.py` | 11 项呈现合同、安全、离线与只读测试 |

## 当前边界与下一步

v26 当前只完成离线合同与静态呈现原型，没有把新请求接入 v25 的真实适配器，也没有为模型生成措辞建立新的冻结运行器、提示词绑定、语义复核、预算、台账或计费授权。`render_presentation_view()` 在这个原型里接收离线参考台词，本身不验证模型语义；真实接线时必须继续以已有的 v38、封存含义帧、语义保真和主机绑定通过作为气泡接纳前提，不能把任意模型文字直接当作已核验台词。

下一步若要验证真实模型能否只生成自然台词，应在新的隔离版本中冻结新题、新提示词、请求合同、生成与复核端口及费用上限，并另行取得明确授权。当前无需调用模型即可确认的是：主机标签与人物台词已经分开，标签选择不依赖模型文字，v25 的真实证据和明文复核页未被改动。
