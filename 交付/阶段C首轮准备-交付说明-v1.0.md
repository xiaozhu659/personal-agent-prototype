# 阶段 C 首轮准备交付说明 v1.0

## 1. 完成了什么

- C1：新增首轮题面 `留出/题面/阶段C-首轮20题-v1.md` 和独立的复测预留题面 `留出/题面/阶段D-复测预留10题-v1.md`。五类各 6 题；首轮每类 4 题，预留每类 2 题。题号顺序固定为 C01–C30。
- C1/C4：新增 `留出/README.md` 和空白评分模板 `评测/准备/阶段C-评分模板-v1.csv`。模板有 20 题 × 2 盲码，共 40 个空白评分行；无回答或自由文本列。
- C3：新增 `原型/deepseek_client.py`，通过标准库 `urllib.request` 实现点 4 适配器、JSON Output 响应校验、最少数据组装、无自动重试、费用预留和持久化台账。
- C3：新增 `原型/run_stage_c.py`。默认 dry-run 只核对题量并输出摘要；显式 `--live` 才进入隐藏密钥输入和评测路径。该入口会随机化每题甲乙展示次序并生成本机盲码映射；映射不进入请求。
- C6：新增 `原型/tests/test_deepseek_client.py`，14 项虚构数据离线测试覆盖 dry-run、点 4 门控、字段最小化、响应结构、预算、usage、超时、不重试、盲码、只读副本和运行日志。
- 运行说明：在 `原型/README.md` 末尾追加阶段 C 准备和限制说明。

题量核对：访谈题集解析到 70 个 B/D 题号；新题 30 道，五类分别为首轮 4、预留 2。按题面文本归一化精确比较，完全重复为 0；并人工核对问题主张以排除只换说法的重复题。没有读取访谈回答、图片、画像条目正文或历史正文。题面只涉及宿舍日常安排，不问姓名、联系方式、宿舍号、精确地址、证件、健康或家庭信息。

## 2. 没做、没做完、与大纲不一致的地方

- 本轮没有启用 `--live`，没有调用 DeepSeek，没有生成模型输出、运行结果或评测分数；也没有创建用户作答目录或评分结果。
- 现有点 4 协议只接受 1–3 个已检索依据编号和样式。甲条件不给画像时没有可引用依据，不能产生合规的模型候选。`run_stage_c.py` 将甲记为「未运行」，不造通用依据，也不把模板答复当模型输出。当前无法据此执行有效的同模型甲乙对照，须先决定无画像条件如何兼容受控协议。
- 全量旧测试未全通过。最后一次双环境结果：3.12.10 运行 117 项、失败 2 项；3.14.7 运行 117 项、失败 3 项。两边都失败的是 `test_pre_c_revision.DelegationTests.test_negotiation_and_verification_still_use_the_regular_path` 的两个「怎样向本人核实是否同意换床」子例。`test_z02_intent.RequestScopeTests.test_at_most_one_complete_process_record_is_sent` 的依据排序断言在本轮多次运行中间歇失败（最后一次在 3.14.7 失败、3.12.10 未失败）；它在本轮改动前 103 项基线中也失败过。本轮未改 Z-01/Z-02 规则或这些旧测试。
- 官方价格页当前显示的高峰未缓存输入价与输出价为美元计价，与 `决策记录.md` 第 15 节旧记录的人民币单价不同。代码按本轮实际核对的官方页面价格实现，并在下节披露保守换算假设；没有改受保护决策记录。
- DeepSeek 的数据留存、训练使用、删除条款未核实，按要求留待真实调用前复核。

## 3. 需要用户决定的事项

- 甲条件如何在不违反现有 Z-01「依据编号＋样式、本机渲染」协议的情况下提供可评分输出。选项是另行定义一个仍受控且允许零画像依据的响应类型，或调整甲条件评测问题；本交付不代为决定，也未修改协议。
- 费用闸使用 `$1 = 10 元` 作为保守换算上界和 2 倍安全余量。10 元不是官方汇率；建议真实调用前由项目负责人确认或指定更保守的人民币换算上界。正式 100 元预算不变。
- 真实调用前需复核官方模型版本、费率，以及服务的数据留存、训练使用和删除条款；未核实前不得进入真实评测。

## 4. 运行与复现

环境：项目虚拟环境为 Python 3.12.10；另一现有解释器为 Python 3.14.7。未安装软件或第三方包。`py -0p` 输出确认 3.12 与 3.14 并存，默认星号仍指向 `D:/python/python.exe`。

实际运行的 dry-run 命令，两套环境退出码均为 0，输出相同：

```text
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '原型/run_stage_c.py'
mode=dry-run planned=20 reserve=10 requests=0 profile_reads=0 answer_files=0

& 'D:/python/python.exe' -B -X utf8 '原型/run_stage_c.py'
mode=dry-run planned=20 reserve=10 requests=0 profile_reads=0 answer_files=0
```

新增测试，两套环境均退出码 0：`Ran 14 tests ... OK`。Fake HTTP transport 和 socket 哨兵断言 `socket.socket`、`socket.create_connection`、`socket.getaddrinfo` 均 0 次；dry-run 还阻断了对 `urllib.request.urlopen` 的调用。

完整单测命令分别为：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '原型/tests'
& 'D:/python/python.exe' -B -X utf8 -m unittest discover -s '原型/tests'
```

两条均退出码 1。3.12.10 输出 `Ran 117 tests`、`FAILED (failures=2)`；3.14.7 输出 `Ran 117 tests`、`FAILED (failures=3)`。失败项见第 2 项。新增的 14 项在两套解释器分别运行均通过。

界面冒烟命令分别为：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '原型/tests/smoke_ui.py'
& 'D:/python/python.exe' -B -X utf8 '原型/tests/smoke_ui.py'
```

两条均退出码 0。实际输出分别报告：Python 3.12.10 / Tcl 8.6.15 / Tk 8.6.15 / SQLite 3.49.1；Python 3.14.7 / Tcl 9.0.4 / Tk 9.0.4 / SQLite 3.50.4。两次均显示 `external_enabled=False`、`point_1=False`、`point_4=False`、`point_5=False`，并完成界面虚构数据操作检查。

DeepSeek 官方页面于 2026-12-02 核对：

- 模型和价格：<https://api-docs.deepseek.com/quick_start/pricing>，列出 `deepseek-flash` 对应 `DeepSeek-V4.1-Flash-1017`；高峰未缓存输入 `$0.30 / 1M tokens`，输出 `$1.20 / 1M tokens`。
- Chat Completions：<https://api-docs.deepseek.com/api/create-chat-completion>，核对 `/chat/completions`、模型字段、usage 和响应字段。
- JSON Output：<https://api-docs.deepseek.com/guides/json_mode>，核对 `response_format: {"type":"json_object"}`；官方说明仍可能产生空内容或截断，客户端保留本机校验。
- Thinking Mode：<https://api-docs.deepseek.com/guides/thinking_mode>，核对 `thinking.type` 开关。请求关闭 thinking 并固定 `max_tokens=256`、`temperature=1.0`、非流式。

费用闸公式：

```text
调用前预留 = 2 × 10 × (请求 UTF-8 字节数 × $0.30 + 256 × $1.20) / 1,000,000 元
usage 后累计估算 = 10 × (prompt_tokens × $0.30 + completion_tokens × $1.20) / 1,000,000 元
```

请求 UTF-8 字节数作为输入 token 保守上界；上限 1,000,000 字节，输出上限 256 token。输入全部按未缓存高峰价计，换算上界 10 元/美元，另乘 2 倍安全余量。台账为本机 `%LOCALAPPDATA%/DormAgent/stage_c_budget_ledger.json`，按策略指纹跨启动累计；不含请求正文、答案或密钥。usage 缺失、模型不符、输出超出预留界、传输结果不明、台账异常或预算不足会阻止后续请求，不自动重试。实际账单仍以服务商为准。

私密状态只读核对：`画像/画像库-v1.sqlite3` 为 516096 字节、只读属性、无 `-wal/-shm/-journal`；SHA-256 为 `eaef7bf265e545026eab31895de90427a362415c06960f4f0d335c45feb00e43`，与阶段 P6 已记录散列一致。只读查询 settings 得 `external_enabled=0`、`point_1=0`、`point_4=0`、`point_5=0`；没有读取条目或历史。正式应用库当前不存在，未创建；`留出/用户作答/` 不存在。未运行 `--live`。

## 5. 外部调用清单

- `原型/deepseek_client.py:18` 声明官方 Chat Completions URL；`:50` 的 `urllib.request.urlopen` 是唯一真实网络调用位置。`:229`、`:242` 起的适配器限定 `point == 4` 且 `live_enabled=True`；默认 `live_enabled=False`。实际发送字段只包含当次场景、题目、通用规则和最多三条适用依据的 id、状态、内容、条件，不含来源定位、画像历史、用户答案、条件盲码或密钥。
- `原型/run_stage_c.py:196` 将 `--live` 设为显式开关；`:209` 用 `getpass.getpass` 隐藏读取 Key。Key 不写环境变量、命令参数、项目文件、台账或日志。
- 外部点 1、2、3、5 没有客户端或网络路径。点 4 许可只在评测内存对象中临时开放；正式设置文件只读检查，不改写。
- 本轮 `--live` 零次；DeepSeek 推理请求为 0。仅对官方文档网页发出读取请求，不包含推理调用或任何项目资料。

## 6. 第三方依赖与许可证

- Python 3.12.10、Python 3.14.7；仅使用标准库 `urllib.request`、`sqlite3`、`tkinter`、`json`、`decimal`、`tempfile` 等；没有安装第三方 Python 包。Python 许可证来源：<https://docs.python.org/3/license.html>（本轮未逐条审阅许可证文本）。
- SQLite 3.49.1 / 3.50.4 随运行时提供；SQLite 项目标注为 public domain，来源：<https://www.sqlite.org/copyright.html>（本轮未单独核对条款）。
- Tcl/Tk 8.6.15 / 9.0.4 随本机 Python 构建提供；具体发行构建和许可证未单独核实，参考：<https://docs.python.org/3/library/tkinter.html>。
- DeepSeek V4.1 Flash / API 名 `deepseek-flash`：外部托管模型/API，不是本机依赖包；本轮仅核对官方模型及价格页。模型使用许可、数据留存、训练和删除条款未核实：<https://api-docs.deepseek.com/quick_start/pricing>。
- 数据集：未使用第三方数据集。测试资料均为本轮虚构编写，无第三方数据许可证。

## 7. 七条硬规则自查

| 硬规则 | 自查 | 证据 |
| --- | --- | --- |
| 1. 未决事项不当定案 | 符合 | 模型、预算来自现有决策；甲条件协议、汇率上界和服务数据条款仍标待决定/待核实。 |
| 2. 留出测试隔离 | 符合 | 用户答案从未读取或创建；题面与评分模板不含答案；`留出/用户作答/` 不存在；dry-run 输出 `answer_files=0`。 |
| 3. 画像状态与确认 | 符合 | 本轮没有真实画像写入、确认或提议；冻结 v1 仅只读核对设置，不查询条目正文。 |
| 4. 行为规则 | 符合 | 未改 `原型/core.py`、`model_gate.py` 或 Z-01/Z-02 规则；点 4 仍由本机校验并渲染。 |
| 5. 隐私授权 | 符合 | 未向 DeepSeek 发送项目资料；假 transport 测试检验字段最小化、隐藏 Key 和 0 socket 事件；live 默认关闭。 |
| 6. 第三方许可证 | 符合 | 无新增第三方包或数据集；模型和部分运行时许可未核实的范围已在第 6 项列明。 |
| 7. 评测结果按维度且不编造 | 符合 | 未生成评测结论、评分或相似度；全量测试失败如实记录。 |

## 8. 已知问题与风险

- 甲条件无画像与当前受控输出协议冲突，是实际甲乙同模型对照的阻断项。
- 两套解释器全量测试各有三个既有失败。新增 14 项测试两套均通过，但不能据此宣称全量测试通过。
- 当前模型名是 API alias；官方价格页将其映射到指定版本，接口响应同时提供 alias 与 system fingerprint。真实运行仍需核实 alias/版本是否变化。
- 费用转换使用本地保守上界，不等同于官方汇率或账单；官方费率会变化，真实运行前要重核并确保台账策略指纹不被重置。
- 数据留存、训练使用、删除能力未核实；实际请求前仍须核实。真实调用未运行，响应时间、实际计费及服务端行为都未验证。
- 受控响应只选依据和样式，不能评估自由文本生成或自然口吻相似度；表达口吻类题只可按本机渲染输出评分。
- 60 分钟限制和超时保留规则写入隔离说明，当前是执行说明而非自动计时器；本轮没有开展作答或评分。
- 该交付是离线准备，不代表阶段 C 评测已经开始或通过。等待独立验收。
