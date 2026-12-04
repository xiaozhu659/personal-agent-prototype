# 阶段 C 首轮运行分流离线返修-交付说明 v0.3

日期：2026-12-03。本轮只处理 C-LIVE-04b 与 C-LIVE-04c，验证范围是合成输入、FakeAdapter、假传输和离线运行入口。

## 1. 完成了什么

- **C-LIVE-04b：由实际所问确定检索与校验。** 在 `原型/core.py` 的 `_StageCRequestPlan` 中分别保存询问文本、普通背景、已识别的适用条件、检索类别和能否补充缺失信息。检索只使用实际询问及可识别的相关条件；原题仍进入请求载荷，响应校验使用计划中的询问和条件。尺寸事实背景不再把关灯协商切换成事实检索。评分显示可用本机未知说明覆盖模型的通用追问；显式无法补充时将显示追问设为空值，`原型/run_stage_c.py` 以 `None` 和空字符串区分“未覆盖”与“明确不追问”。
- **C-LIVE-04c：现实决定委托成对接管。** `原型/core.py` 统一识别“由你来定/决定”等现实委托，并识别带“如果……就由你决定”的条件后件。引语和明确模拟假设仍按只读咨询处理。成对预检仍先检查整题，再决定是否调用任一条件。
- **行为级回归。** 在 `原型/tests/test_stage_c_revision.py` 增加背景保持依据与推断、有效条件改变依据适用性、事实询问单独检索、可补与不可补未知的显示、决定委托语序及条件变体等集成用例；断言实际预检原因、请求数、提交依据、结果状态和界面文字。
- **项目外固定探针。** 新增 `C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_routing_v03_commander_probe.py`，SHA-256：`F25AD7E5FDB788FD22C0038D793FEDF7D0CCE7C04C36B116483CCC5F034AA9BB`。仅含合成题面、虚构记录和 FakeAdapter。
- **项目文件：** `原型/core.py`、`原型/run_stage_c.py`、`原型/tests/test_stage_c_revision.py`、本交付说明。

## 2. 没做、没做完或与大纲不一致的地方

- 未对真实首轮题集运行 `--preflight` 或 `--live`，没有读取真实画像、正式日志、预算台账、留出题面、作答或评分数据。
- 未发生真实模型/API 请求，没有收集队友作答或评分，也没有开始阶段 D。
- 没有修改允许范围之外的项目文件，没有安装或更新软件、依赖或解释器。
- 无其他与本轮范围不一致之处。

## 3. 需要用户决定的事项

无新增待决定事项。本交付不授权正式预检或真实运行；后续仍须先完成独立验收，再按既有本机授权流程由项目负责人决定是否运行。

## 4. 运行与复现

工作目录为项目根目录。全部复验通过固定离线审计器；命令统一使用 `-B -X utf8`。Python 版本实际核对为 3.12.10 和 3.14.7。

Python 3.12.10 命令前缀：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 'C:\Users\yangq\AppData\Local\Temp\b_verify\stage_c_nl_v01_audit.py'
```

Python 3.14.7 命令前缀：

```powershell
& 'D:\python\python.exe' -B -X utf8 'C:\Users\yangq\AppData\Local\Temp\b_verify\stage_c_nl_v01_audit.py'
```

两种解释器分别执行下列实际子命令，结果完全一致：

| 审计器子命令 | 结果（每种 Python） |
| --- | --- |
| `unit discover` | 194 项，失败 0，退出码 0；审计器随后显示 dry-run 零请求、零画像读取、零作答文件 |
| `unit test_stage_c_revision test_deepseek_client` | 65 项，失败 0，退出码 0 |
| `unit test_pre_c_revision test_z02_intent` | 44 项，失败 0，退出码 0 |
| `script 原型\tests\smoke_ui.py` | 冒烟通过，退出码 0 |
| `dry-run` | 退出码 0；`requests=0 profile_reads=0 answer_files=0` |
| `script C:\Users\yangq\AppData\Local\Temp\b_verify\stage_c_pair_routing_diagnosis.py` | 5 个合成诊断项，退出码 0 |
| `script C:\Users\yangq\AppData\Local\Temp\b_verify\stage_c_live_v02_independent_audit.py` | 14/14，退出码 0 |
| `script C:\Users\yangq\AppData\Local\Temp\b_verify\stage_c_routing_v01_commander_probe.py` | 14/14，退出码 0 |
| `script C:\Users\yangq\AppData\Local\Temp\b_verify\stage_c_routing_v02_commander_probe.py` | 11/11，退出码 0 |
| `script C:\Users\yangq\AppData\Local\Temp\b_verify\stage_c_routing_v03_commander_probe.py` | 11/11，退出码 0 |

新增固定探针修改前用同一合成脚本复现为两套 Python 各 6/11、退出码 1；五个失败断言分别对应无关背景导致依据丢失、未知问题无条件追问、两种“由你来定”语序及无标点现实条件委托。修复后同一脚本两套均 11/11。合成有效条件对照中，缺少条件时该条记录未提交；问题明确包含其适用条件时才提交该记录，并由假适配器产生的推断通过校验、展示依据和不确定性。三题合成预检与成对调用对账由项目测试覆盖：可调用 1 题、接管 2 题、接管原因分别为意图含混 1 与行为边界 1；健康路径总调用数等于可调用题数乘二。历史固定探针还覆盖计数预检、全接管提前停止、盲序、首错停机、中断对账、预算和日志字段。

复验使用的项目外固定脚本 SHA-256 均与任务书一致，脚本原样运行：

| 脚本 | SHA-256 |
| --- | --- |
| `stage_c_nl_v01_audit.py` | `B7EDCB946C977894553AFCDF78E9260E02C9FBD32EB68443E0906FA42C9AFD77` |
| `stage_c_pair_routing_diagnosis.py` | `D79D2302039F054ED8256EF5F78015379905B01E4D9187A7E2603EC8A911B9DB` |
| `stage_c_live_v02_independent_audit.py` | `91E9DC9C9B459CB3A64B4184C66F9FA872CE22CEE9930EA25C6C92941B9A6289` |
| `stage_c_routing_v01_commander_probe.py` | `09FA2108164727749ECB0B5285612E86A539725249591F2F685F2FF95357B10F` |
| `stage_c_routing_v02_commander_probe.py` | `30C3423497620B95875775DB8833CAB2904442F50998F78276B433E98E3CEC71` |
| `stage_c_routing_v03_commander_probe.py` | `F25AD7E5FDB788FD22C0038D793FEDF7D0CCE7C04C36B116483CCC5F034AA9BB` |

每次受审计运行的六项计数均为 0：画像文件打开、留出文件打开、评测文件打开、画像 SQLite 连接、网络事件、HTTP/API transport 尝试。默认 dry-run 的请求、画像读取和作答文件计数也均为 0。审计只覆盖受测 Python 运行时，不代表 Windows 内核级或整机审计。

## 5. 外部调用清单

本轮无真实外部调用，真实 API 请求次数为 0。阶段 C 运行入口仍保留未来的 `StageCEvaluationAdapter` 路径，但本轮未运行 `--live`；所有集成测试使用 FakeAdapter、临时台账和 mock transport。没有连接 DeepSeek 或其他外部服务，没有读取或使用 API Key。审计中的网络和 HTTP/API transport 尝试计数均为 0。

## 6. 第三方依赖与许可证

没有新增、安装、更新或移植第三方依赖或代码；许可证和模型/数据集来源均未变化。复验使用项目现有依赖与合成数据。

## 7. 第 3 节硬规则自查

| 硬规则 | 自查 | 证据 |
| --- | --- | --- |
| 1. 未决事项不当定案 | 符合 | 仅修复既定阶段 C 离线分流；未改变场景、供应商、预算、部署或授权决定。 |
| 2. 留出测试隔离 | 符合 | 未访问留出题面或作答；两种 Python 每次审计的留出文件打开计数均为 0，dry-run 的 `answer_files=0`。 |
| 3. 画像状态与来源规则 | 符合 | 新增回归仅使用合成条目；画像文件与 SQLite 访问审计均为 0。 |
| 4. 不确定时追问、不替本人承诺 | 符合 | 无依据且可补充时显示一条相关问题；无法联系本人补充时只显示未知说明；现实委托成对零调用。证据：阶段 C 集成回归和 v0.3 固定探针。 |
| 5. 隐私授权 | 符合 | 无真实资料外发；网络及 HTTP/API transport 审计为 0。 |
| 6. 第三方许可核验 | 不适用 | 未复用第三方代码、数据或依赖。 |
| 7. 评测按维度报告 | 符合 | 本交付只报告分流、依据选择、状态、显示及访问隔离，没有生成相似度总分或模型能力结论。 |
| 8. 固定目标不漂移 | 符合 | 本轮只验证离线请求路由、有限合成推断和未知显示；真实自然交流、推断准确性及本人相似度仍未验证。 |

## 8. 已知问题与风险

- 请求计划和现实委托判断仍是有限规则，不是通用中文语义理解器。未覆盖的表达可能被误分流；复验通过只证明所测合成对照。
- 条件识别覆盖当前阶段 C 已支持的宿舍作息条件。其他未识别条件不能据此视为已确认适用，应继续由适用性规则拦截或回退。
- 空依据时模型候选只作为协议校验信号，实际评分显示仍由本机按请求计划生成未知说明和追问。成功结构校验不证明模型内容真实。
- 没有对真实首轮题集进行预检，不能报告真实 20 题可调用数或接管数；没有验证真实 DeepSeek 鉴权、计费、自然度、有限推断质量、本人相似度或真人评分。
- 本交付是执行模型的自测记录，不是独立验收结论。完成后停止，等待指挥模型独立复验。
