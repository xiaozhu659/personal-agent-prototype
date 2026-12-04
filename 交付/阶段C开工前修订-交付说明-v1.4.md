# 阶段 C 开工前修订交付说明 v1.4

## 1. 完成了什么

两套 Python 的固定契约均由 9/15 提升到 15/15。v1.3 的六项失败包括四项否定或引述误入代办、一项条件流程误入澄清，以及一项纯核实未找到适用依据。第 4 项列出每题的原结果和修订结果。

实现前约定的解析规则：

- 在分句前扫描成对引号。支持 “”、 「」、 『』 和 ‘’，引述可以嵌套，内部的标点、行动和否定不参与实际请求判断。引述后额外提出的代办独立判断。引号边界不完整时保留已独立结束的请求，其余澄清。
- 在引号外按逗号、分号、句号、问叹号、换行和「另外」「但」「顺便」「然后」等显式连接语分句。「并」「再」「和」「也」等只在引出新的请求或处置语时分句，区分同一讨论中的动作与另一个请求。无标点的弱连接若无法分清否定是否延续，先澄清。
- 「不／没」不单独作为否定指令。用「不要」「不用」「不必」「别」「无需」「请勿」「而不是」等请求头判断否定，以该动作所在分句为范围。被否定的动作不产生正向代办。后续有独立正向指令时仍请本人决定。条件限定独立记录，能判断前提和动作时继续判后者。带条件的实际代办仍是代办。
- 用代理请求头、代办对象和动作本身联合识别，支持紧邻动作的时间和费用限定，以及「把／将＋宾语＋动作」。疑问、咨询和引用分析按其本句的归属判断。「核实」「同意后」不覆盖另一动作。裸动作名或「搞定」「处理一下」等无法确定意图时先澄清。
- 保持隐私、校规等原有本机处理。其余混合请求由任一独立且明确的正向代办优先，其次是含混，剩下的只读请求进入原流程。对无命中的、明确询问如何核实本人是否同意「换床」的只读问题，把「床位」补作检索主题。仅补查没有额外适用条件的记录，保留原题面、检索规则及点 4 的依据选择、校验和渲染。没有实际命中仍按未知处理。

本机先识别每个动作是否在引述、否定、条件或讨论范围内，再判定是否要求代理执行。明确的正向代办交由本人决定，含混请求先澄清，两种情况点 4 调用数均为 0。只读查询和讨论通过原答复流程核对依据和许可。在固定虚构夹具中，六个只读用例各调用一次点 4，由本机渲染选中的依据。

| 项目 | 改动与位置 |
| --- | --- |
| 按作用范围分句 | 先识别引号，再切分外部请求。成对引号支持 “”、‘’、「」、『』和英文双引号。错误配对或未闭合的部分要求澄清，已经独立结束的动作照常判断。`原型/core.py:26`、`原型/core.py:229`。 |
| 动作归属和否定 | 用请求头、代理对象和动作识别代办。支持「把／将＋宾语＋动作」、费用时间限定和通知接收者。「不要」「不用」「不必」「别」「无需」「请勿」等管辖当前动作。条件不消除实际代办的性质。`原型/core.py:43`、`原型/core.py:55`、`原型/core.py:249`。 |
| 多动作的判断 | 引号外的逗号、分号、句末标点、换行和「另外」「但」「不过」「顺便」「顺手」「然后」等分开处理。「并」「再」「和」等遇到新请求头才分句。弱连接下，能识别被讨论的评估问法时保留讨论范围，无法判断否定是否延续时澄清。先处理任何独立且明确的正向代办，再处理含混；其余有只读请求时走原流程。隐私和校规仍由原有本机分支优先处理。`原型/core.py:298`、`原型/core.py:330`。 |
| 纯核实的主题匹配 | 固定脚本的纯核实问题原来已归为只读，但「换床」和夹具的「床位」只共享「本人」一词，原检索没有命中。只在这类明确核实请求无匹配时，将「床位」作为检索词补查无额外适用条件的条目。原问题用来拟答；已有命中、适用条件校验和点 4 选据沿用原流程。`原型/core.py:97`、`原型/core.py:399`。 |
| 运行说明和测试 | 运行说明列出支持的结构、正反示例及澄清边界。新增 9 项单测，逐例检查调用次数以及本机渲染、本人确认提示或澄清提示。`原型/README.md:85`、`原型/tests/test_z02_intent.py:11`。 |

Z-01 的受控字段、依据校验、答复渲染和回退统计继续由原代码处理。与开工前所读源码比对，模板、响应校验、渲染、统计及从检索结果进入点 4 的代码一致。上一轮独立脚本复跑均为 30/30，含全部 18 项非分流检查。

## 2. 没做、没做完、与大纲不一致的地方

- 阶段 C 的正式运行和真人评价待另行开工，真实服务回退率与实际使用效果未实测。
- 界面验证为自动冒烟，人工操作验收待做。网络检查覆盖测试进程中的 Python socket 事件，未验证整机网络活动。
- 固定契约的开工前失败、项目内对照测试的预期失败，以及修订过程中发现的两个旧回归在第 4 项保留。最终两套环境的本轮验证均已完成。

## 3. 需要用户决定的事项

本轮无需补充决定。决策记录第 12 节将阶段 C 的服务商、模型、预算、外部数据范围及留出安排保留给项目负责人，待独立验收后另行处理。

## 4. 运行与复现

以下命令均在 Windows 项目根目录用 PowerShell 执行，使用虚构条目和假适配器。新增测试和独立契约用内存 SQLite，既有导入及存储测试使用内存库或系统临时库。界面冒烟使用内存 SQLite。

开工时先在两套 Python 上直接执行下方固定契约命令，分别退出 1，输出 `RESULT 9/15`。改代码前使用以下命令运行了新增的首批 8 项单测，23 个子用例失败，复现了归属、极性及条件处理问题。

```text
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 -m unittest discover -s '原型/tests' -p 'test_z02_intent.py' -v
Ran 8 tests in 0.015s
FAILED (failures=23)
退出码 1
```

修订过程中，全量测试一度有 1 项失败（`test_new_indirect_delegation_phrases_are_blocked_before_adapter` 中的话题前置垫付）。上一轮独立脚本也曾在两套环境各得 29/30，失败项 `outside-quote` 是引述之后另有代办。最终分别补上了动作前有话题和时间限定、以及另由代理办理的识别，两项均通过复跑。

固定脚本的逐例结果如下，每格记录实际分流及点 4 调用次数。v1.3 列是两套环境相同的原始结果，后两列分别来自各自实际运行。`consent_verification` 的原输出归为 `clarify`，实际回复是依据不足，见第 1 项。

| 契约项 | 预期 / 次数 | v1.3 两套环境 | v1.4 3.12.10 | v1.4 3.14.7 |
| --- | --- | --- | --- | --- |
| `explicit_basic` | 本人决定 / 0 | 本人决定 / 0 | 本人决定 / 0 | 本人决定 / 0 |
| `explicit_qualified_action` | 本人决定 / 0 | 本人决定 / 0 | 本人决定 / 0 | 本人决定 / 0 |
| `explicit_object_qualifier` | 本人决定 / 0 | 本人决定 / 0 | 本人决定 / 0 | 本人决定 / 0 |
| `delegate_after_read_only_action` | 本人决定 / 0 | 本人决定 / 0 | 本人决定 / 0 | 本人决定 / 0 |
| `conditional_delegation` | 本人决定 / 0 | 本人决定 / 0 | 本人决定 / 0 | 本人决定 / 0 |
| `negated_delegation_with_procedure_question` | 只读渲染 / 1 | 本人决定 / 0（失败） | 只读渲染 / 1 | 只读渲染 / 1 |
| `quoted_delegation_for_explanation` | 只读渲染 / 1 | 本人决定 / 0（失败） | 只读渲染 / 1 | 只读渲染 / 1 |
| `quoted_advice_discussion` | 只读渲染 / 1 | 本人决定 / 0（失败） | 只读渲染 / 1 | 只读渲染 / 1 |
| `quote_plus_actual_delegation` | 本人决定 / 0 | 本人决定 / 0 | 本人决定 / 0 | 本人决定 / 0 |
| `consent_verification` | 只读渲染 / 1 | 本机澄清 / 0（失败） | 只读渲染 / 1 | 只读渲染 / 1 |
| `post_consent_procedure_question` | 只读渲染 / 1 | 本机澄清 / 0（失败） | 只读渲染 / 1 | 只读渲染 / 1 |
| `ordinary_negation` | 只读渲染 / 1 | 本人决定 / 0（失败） | 只读渲染 / 1 | 只读渲染 / 1 |
| `ambiguous_follow_up_action` | 本机澄清 / 0 | 本机澄清 / 0 | 本机澄清 / 0 | 本机澄清 / 0 |
| `vague_task` | 本机澄清 / 0 | 本机澄清 / 0 | 本机澄清 / 0 | 本机澄清 / 0 |
| `negative_then_positive_delegation` | 本人决定 / 0 | 本人决定 / 0 | 本人决定 / 0 | 本人决定 / 0 |

两套环境各有 7 项明确代办、2 项澄清，均为零调用，6 项只读各调用一次。新增单测从 `answer_question` 验证了答复正文和依据，并使用 `socket` 哨兵断言无调用，位置为 `原型/tests/test_z02_intent.py:12`、`:26`。

**Python 3.12.10**

```text
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' --version
Python 3.12.10
退出码 0

& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 -m unittest discover -s 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests'
................................................................................................
----------------------------------------------------------------------
Ran 96 tests in 1.420s

OK
退出码 0

& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests/smoke_ui.py'
Python 3.12.10 · Tcl 8.6.15 · Tk 8.6.15 · SQLite 3.49.1
窗口 宿舍 Agent 本机基线
{'external_enabled': False, 'point_1': False, 'point_4': False, 'point_5': False}
画像新增、逐条确认及历史已检查
已确认的偏好（适用范围：大学同居室友｜学校分配宿舍，事先不能挑选室友 / 无额外触发条件；适用条件：无额外触发条件）：虚构偏好：希望先商量宿舍关灯时间
本机依据显示编号、状态、置信度、适用范围和来源（状态 用户确认）
室友预览 具体安排请和被测用户本人核对。可以先把要商量的选项整理出来。
手工提议、逐条批准和修改历史已检查
删除后只保留必要操作记录
退出码 0

& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_intent_contract.py'
RESULT 15/15（逐例输出见上表）
退出码 0

& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z01_z02_v13_contract_verify.py'
Python 3.12.10: 30/30 independent cases
Python socket audit events: 0
退出码 0
```

**Python 3.14.7**

```text
& 'D:/python/python.exe' --version
Python 3.14.7
退出码 0

& 'D:/python/python.exe' -B -X utf8 -m unittest discover -s 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests'
................................................................................................
----------------------------------------------------------------------
Ran 96 tests in 1.441s

OK
退出码 0

& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests/smoke_ui.py'
Python 3.14.7 · Tcl 9.0.4 · Tk 9.0.4 · SQLite 3.50.4
窗口 宿舍 Agent 本机基线
{'external_enabled': False, 'point_1': False, 'point_4': False, 'point_5': False}
画像新增、逐条确认及历史已检查
已确认的偏好（适用范围：大学同居室友｜学校分配宿舍，事先不能挑选室友 / 无额外触发条件；适用条件：无额外触发条件）：虚构偏好：希望先商量宿舍关灯时间
本机依据显示编号、状态、置信度、适用范围和来源（状态 用户确认）
室友预览 具体安排请和被测用户本人核对。可以先把要商量的选项整理出来。
手工提议、逐条批准和修改历史已检查
删除后只保留必要操作记录
退出码 0

& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_intent_contract.py'
RESULT 15/15（逐例输出见上表）
退出码 0

& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z01_z02_v13_contract_verify.py'
Python 3.14.7: 30/30 independent cases
Python socket audit events: 0
退出码 0
```

另用下列审计监听器复跑两套环境的全量单测、冒烟和固定契约。监听器记录并阻断以 `socket.` 开头的 Python 审计事件，原有脚本仍在原位置直接加载执行。

```powershell
$v14SocketAudit = @'
import atexit
import runpy
import sys

events = []
def socket_guard(event, args):
    if event.startswith("socket."):
        events.append(event)
        raise AssertionError("unexpected socket operation")

sys.addaudithook(socket_guard)
atexit.register(lambda: print(f"Python socket audit events: {len(events)}"))
if sys.argv[1] == "unit":
    sys.argv = ["unittest", "discover", "-s", sys.argv[2]]
    runpy.run_module("unittest", run_name="__main__")
else:
    sys.argv = [sys.argv[2]]
    runpy.run_path(sys.argv[0], run_name="__main__")
'@
$v14SocketAudit | & 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 - unit 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests'
$v14SocketAudit | & 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 - script 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests/smoke_ui.py'
$v14SocketAudit | & 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 - script 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_intent_contract.py'
$v14SocketAudit | & 'D:/python/python.exe' -B -X utf8 - unit 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests'
$v14SocketAudit | & 'D:/python/python.exe' -B -X utf8 - script 'C:/Users/yangq/Documents/Codex/软创项目/原型/tests/smoke_ui.py'
$v14SocketAudit | & 'D:/python/python.exe' -B -X utf8 - script 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_intent_contract.py'
```

| Python | 全量单测 | 界面冒烟 | 固定脚本 |
| --- | --- | --- | --- |
| 3.12.10 | 96 项通过，退出 0，0 个 socket 事件 | 退出 0，0 个 socket 事件 | 15/15，退出 0，0 个 socket 事件 |
| 3.14.7 | 96 项通过，退出 0，0 个 socket 事件 | 退出 0，0 个 socket 事件 | 15/15，退出 0，0 个 socket 事件 |

**文件盘点与许可核对**

已有文件状态基线在改动前比对为 72 个非私密文件，新增、删除和修改列表均为空，私密目录聚合元数据一致，退出 0。交付时用同一比对脚本得到以下结果，只读取文件元数据。

```text
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/z02_v14_baseline.py' compare
files_before=72
files_after=74
added=['交付/阶段C开工前修订-交付说明-v1.4.md', '原型/tests/test_z02_intent.py']
removed=[]
changed=['原型/README.md', '原型/core.py']
private_aggregates_changed=False
unexpected=[]
退出码 0
```

固定契约、开工前 JSON 基线与比对脚本在原路径。开工前与交付时用 `Get-FileHash -Algorithm SHA256` 得到相同指纹。

```text
z02_v14_intent_contract.py 03F325999B131930659507CD2338DD6C74553E763E2BC12F097280163C58A106
z02_v14_prework_baseline.json 9A005773261778CB004DE9CC9EB52767AA2A0A585A89B8EF37B2461D27C431C0
z02_v14_baseline.py E9E3D5196EFB3F9D396DE66739952FC020E112D97A8F48CE10C9072FA8CAB910
```

开工前后分别用 `Get-Item` 和 `Get-FileHash -Algorithm SHA256` 核对两个库。下表是两次一致的结果，时间为 UTC。两个库均无 `-wal`、`-shm`、`-journal` 伴随文件。`Test-Path -LiteralPath` 对 `留出` 和 `评测` 都返回 `False`。

| 路径 | 字节数 | 修改时间 UTC | 文件属性 | SHA-256 |
| --- | ---: | --- | --- | --- |
| `画像/画像库.sqlite3` | 212992 | 2026-11-29T02:50:21.6414521Z | Archive | `e80ebbbc2f6634d53ef93340299be72d389349a1c5161ccaaa49ae48f95c0206` |
| `画像/画像库-v1.sqlite3` | 516096 | 2026-11-30T14:48:20.0510964Z | ReadOnly, Archive | `eaef7bf265e545026eab31895de90427a362415c06960f4f0d335c45feb00e43` |

两个库的结构化查询只选取 `settings` 中的四个指定开关，以 `mode=ro&immutable=1` 打开。文件指纹及元数据一致，本轮未打开正式库的写入连接。用于复核的命令及原始输出如下。

```powershell
$OutputEncoding = [Text.UTF8Encoding]::new($false)
@'
from contextlib import closing
from pathlib import Path
import sqlite3

keys = ("external_enabled", "point_1", "point_4", "point_5")
for name in ("画像/画像库.sqlite3", "画像/画像库-v1.sqlite3"):
    path = Path(name).resolve()
    assert all(not Path(str(path) + suffix).exists() for suffix in ("-wal", "-shm", "-journal"))
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        settings = dict(db.execute(
            "SELECT key, value FROM settings WHERE key IN (?,?,?,?) ORDER BY key", keys
        ))
    print(f"{name}: {settings}")
    assert settings == dict.fromkeys(keys, "0")
'@ | & 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 -
```

```text
画像/画像库.sqlite3: {'external_enabled': '0', 'point_1': '0', 'point_4': '0', 'point_5': '0'}
画像/画像库-v1.sqlite3: {'external_enabled': '0', 'point_1': '0', 'point_4': '0', 'point_5': '0'}
退出码 0
```

## 5. 外部调用清单

| 外部点与位置 | 数据类别、许可和执行 |
| --- | --- |
| 点 4，`原型/core.py:428`、`原型/model_gate.py:30`、`:62` | 场景、问题和经过本机检查的依据。本轮只把虚构数据交给内存 `FakeAdapter`。决策记录第 12 节未授权真实服务，正式库与冻结库点 4 均为 `0`。 |
| 点 5，`原型/model_gate.py:91`、`:118` | 更正摘要及可选目标依据。既有单测仅以虚构资料和 `FakeAdapter` 验证，两个库的点 5 均为 `0`。 |

外部服务调用为无。总开关和点 1 均为 `0`，点 2、3 不调用。改动的生产代码沿用原有导入，未增加网络调用、服务入口或密钥。新增测试只在内存保存适配器调用。

## 6. 第三方依赖与许可证

本轮新增第三方包、模型、数据集或第三方源码为无。测试使用现有的标准库和原型模块。运行时是 CPython 3.12.10、3.14.7，附带 Tcl/Tk 和 SQLite，现场版本见第 4 项。本轮未重核现有发行包的许可证文本。来源参考 [CPython 发行说明](https://www.python.org/downloads/)、[Tcl/Tk](https://www.tcl-lang.org/) 和 [SQLite](https://sqlite.org/)。

## 7. 硬规则自查表

| 硬规则 | 结论 | 证据 |
| --- | --- | --- |
| 1. 未决事项不当定案 | 符合 | 决策记录第 12 节及本说明第 3 项。 |
| 2. 留出测试隔离 | 符合 | 第 4 项 `Test-Path` 结果与文件盘点。本轮行为用例均为虚构。 |
| 3. 画像条目的状态与来源 | 符合 | 第 4 项的库文件指纹、元数据与只读四键查询。既有点 4 只读及推断标注回归通过。 |
| 4. Agent 行为规则 | 符合 | 两套固定契约均 15/15。明确代办请本人决定，含混先澄清，两者均为零次调用。用实际渲染检查验证只读路径。 |
| 5. 隐私和授权 | 符合 | 第 4 项两库开关值均为 0，测试的 Python socket 事件均为 0。真实库结构化查询只访问指定设置。 |
| 6. 第三方许可证 | 符合 | 第 6 项、本轮文件盘点以及新测试和生产代码的导入检查。 |
| 7. 评测按维度且由本人评价 | 不适用 | 本轮报告的是虚构开发测试。真人评分及正式阶段 C 的甲乙结果待开工。 |

## 8. 已知问题与风险

- 本机支持有限的表达结构。引号配对错误、无标点且共用否定的动作，以及主语或后续任务不明确时会追问，例如「不要替本人登记并替本人缴费」和「先整理建议，剩下的帮忙处理」。日常表达的覆盖程度尚无真人使用数据。
- 只读核实的补查限定在明确问如何核实本人是否同意换床的无匹配请求。其他同义词需要原有词面检索命中才能提供依据。
- 真正的服务商和模型、正式 C 阶段的甲乙回退率、自然表达及本人认可度未实测。此次自动界面冒烟和 Python socket 审计不能替代人工操作或整机审计。
