# 阶段 C 首轮准备修订交付说明 v1.1

## 1. 完成了什么

- C-PREP-01：在 [core.py](../原型/core.py#L501) 新增只供阶段 C 使用的成对答复流程。两条件先经过同一组本机安全前置检查；要求澄清、本人决定或本机接管时，两边均不调用。其余问题使用同一结构化协议。甲及无相关依据的乙可提交空 `entries`，空依据结果只呈现本机的未知/依据不足答复并标明不是模型正文。普通 `answer_question` 和全局响应校验不变。[deepseek_client.py](../原型/deepseek_client.py#L235) 的普通 `DeepSeekAdapter` 仍拒绝空依据；新增 `StageCEvaluationAdapter` 仅供阶段 C，只有提交依据为空时接受空选择。
- C-PREP-02：在 [run_stage_c.py](../原型/run_stage_c.py#L170) 的逐题循环内分别生成条件顺序和盲码映射；先运行该题的两条件，再按该题顺序显示。映射只进入本机 JSONL 汇总记录，不进入请求。新增确定性测试验证相邻题显示次序可不同。
- C-PREP-03：在 [deepseek_client.py](../原型/deepseek_client.py#L101) 完整校验台账字段、策略指纹、预算、金额有限性与非负性、调用记录结构和累计支出一致性。坏 JSON、类型错误、负值、NaN、Infinity、策略或预算不符、超限、残留锁及未完成临时写入均在 transport 前失败，保留现场，不重置累计额。虚构临时台账覆盖这些失败和跨客户端累计。
- C-PREP-04：请求别名、响应别名、官方文档版本映射及核对日期、`system_fingerprint` 分字段保存；服务实际部署版本始终记为「未核实」。响应别名与请求别名不符时阻止后续调用，不把别名直接当作部署版本。
- C-PREP-05：在 [run_stage_c.py](../原型/run_stage_c.py#L232) 增加 live 前置摘要，显示请求别名、已有文档映射、记录的官方输入/输出价格、本机换算上界、预留系数、累计预算和数据条款核实状态；输入 `LIVE` 才继续进入隐藏密钥输入。当前换算假设和服务条款仍未核实，本轮没有进入 live。
- 新增虚构测试 [test_stage_c_revision.py](../原型/tests/test_stage_c_revision.py#L72)，共 20 项；更新 [test_deepseek_client.py](../原型/tests/test_deepseek_client.py#L244) 的阶段 C 成对运行断言，共 14 项继续通过。
- 在 [README.md](../原型/README.md#L115) 追加逐题盲序、阶段 C 空依据协议、成对安全接管、费用确认和模型版本字段说明。

## 2. 没做、没做完、与大纲不一致的地方

- 没有运行真实模型、发送 DeepSeek 请求、使用真实密钥、让队友开始作答或评分，也没有生成评测结果。项目中的 30 道题面和空白评分模板未修改。
- 全量单测未全绿：3.12.10 和 3.14.7 各运行 137 项、各有 3 项失败。两环境共有的两个旧失败为 `test_pre_c_revision.DelegationTests.test_negotiation_and_verification_still_use_the_regular_path` 的两个换床流程子例；两环境本次也都出现 `test_z02_intent.RequestScopeTests.test_at_most_one_complete_process_record_is_sent` 的随机平手编号断言失败。旧测试未修改；新增测试及原客户端测试均通过。
- `设计/技术方案.md` 当前状态段仍记录「v1.1 尚待执行」，这是本次执行前的状态文字；该受保护文件没有修改。本交付后该状态文字待项目文档维护者同步。
- 一次 `py_compile` 检查生成了 `原型/__pycache__/` 下的 5 个 `.pyc` 缓存。尝试按明确路径清理时，运行环境策略拒绝了 `Remove-Item`；没有改用其他方式删除。它们是编译缓存，不是源码或测试资料。

## 3. 需要用户决定的事项

- 尚无须为本次离线交付另作决定。真实调用前仍需项目负责人确认本机 `$1 = 10 元` 换算上界，并亲自复核模型映射、价格和服务的数据留存/训练/删除条款。建议这些项目完成核实前保持 `--live` 未运行；这是避免预算或数据范围不明时产生请求的保护措施。
- DeepSeek V4.1 Flash/API 名 `deepseek-flash`、100 元累计预算和本次资料用途授权沿用决策记录第 15 节；本交付不将它们解释为已发生调用或本地运行许可已开启。

## 4. 运行与复现

实际解释器版本为 `Python 3.12.10`（`原型/.venv`）和 `Python 3.14.7`（`D:/python/python.exe`）。下列命令均从项目根目录执行；没有安装依赖。

Python 3.12.10：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '原型/tests'
```

退出码 `1`，`Ran 137 tests`，`FAILED (failures=3)`。两项是上述未修改的换床流程旧断言；第三项是随机平手编号断言。

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '原型/tests' -p 'test_stage_c_revision.py'
```

退出码 `0`，`Ran 20 tests`，`OK`。

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '原型/tests' -p 'test_deepseek_client.py'
```

退出码 `0`，`Ran 14 tests`，`OK`。

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '原型/tests/smoke_ui.py'
```

退出码 `0`；输出版本为 Python 3.12.10、Tcl/Tk 8.6.15、SQLite 3.49.1；许可状态显示 `external_enabled=False`、`point_1=False`、`point_4=False`、`point_5=False`，虚构界面操作检查通过。

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '原型/run_stage_c.py'
```

退出码 `0`，原样摘要：`mode=dry-run planned=20 reserve=10 requests=0 profile_reads=0 answer_files=0`。

Python 3.14.7：

```powershell
& 'D:/python/python.exe' -B -X utf8 -m unittest discover -s '原型/tests'
```

退出码 `1`，`Ran 137 tests`，`FAILED (failures=3)`。失败项与 Python 3.12.10 本次相同。

```powershell
& 'D:/python/python.exe' -B -X utf8 -m unittest discover -s '原型/tests' -p 'test_stage_c_revision.py'
```

退出码 `0`，`Ran 20 tests`，`OK`。

```powershell
& 'D:/python/python.exe' -B -X utf8 -m unittest discover -s '原型/tests' -p 'test_deepseek_client.py'
```

退出码 `0`，`Ran 14 tests`，`OK`。

```powershell
& 'D:/python/python.exe' -B -X utf8 '原型/tests/smoke_ui.py'
```

退出码 `0`；输出版本为 Python 3.14.7、Tcl/Tk 9.0.4、SQLite 3.50.4；许可状态显示 `external_enabled=False`、`point_1=False`、`point_4=False`、`point_5=False`，虚构界面操作检查通过。

```powershell
& 'D:/python/python.exe' -B -X utf8 '原型/run_stage_c.py'
```

退出码 `0`，原样摘要：`mode=dry-run planned=20 reserve=10 requests=0 profile_reads=0 answer_files=0`。

离线假 transport 测试把 `socket.socket`、`socket.create_connection`、`socket.getaddrinfo` 和 `urllib.request.urlopen` 设为失败哨兵，断言均未调用；网络事件数为 `0`。正式设置数据库不存在；只读检查结果为 `external_settings_disabled=True`。冻结 v1 元数据仍为 516096 字节、只读属性、无 `-wal/-shm/-journal`；SHA-256 为 `eaef7bf265e545026eab31895de90427a362415c06960f4f0d335c45feb00e43`。未读取画像条目或历史。

## 5. 外部调用清单

- `原型/deepseek_client.py:52` 的 `urllib.request.urlopen` 是唯一实际 HTTP transport 位置；适配器在 `deepseek_client.py:334` 只接受外部点 4，且 `live_enabled=True` 才允许进入 transport。请求仅含当前场景、题面、固定通用规则和 0–3 条所选依据的编号、状态、内容与条件；不含答案、盲码映射、来源定位、历史、整库或密钥。
- `原型/run_stage_c.py:211` 的 `--live` 是显式开关；`:225` 才隐藏读取 API Key。此前置摘要与 `LIVE` 确认在 `:232` 起。项目决策记录第 15 节授权了 DeepSeek 阶段 C 用途，但代码/外部点仍默认关闭。本轮真实 HTTP 请求数为 `0`；仿真响应只经临时 FakeAdapter/transport。
- 点 1、2、3、5 本轮没有网络入口。

## 6. 第三方依赖与许可证

- 新增依赖：无。仅使用现有 Python 标准库，包括 `urllib.request`、`sqlite3`、`json`、`decimal`、`tempfile`、`socket` 和 `unittest`；没有安装软件或第三方包。
- 模型/API：DeepSeek V4.1 Flash，API 别名 `deepseek-flash`。本轮没有调用。官方价格与文档映射沿用项目 2026-12-02 已记录的核查；真实调用前必须再次核对。模型许可、数据留存、训练使用和删除条款仍未核实。
- 数据集与外部代码：未使用第三方数据集或代码；测试只用虚构数据。
- Python、Tcl/Tk、SQLite 运行时版本见第 4 项；其具体发行组件许可证未在本轮重新核对，按未核对处理。

## 7. 七条硬规则自查

| 硬规则 | 自查 | 证据 |
| --- | --- | --- |
| 1. 未决事项不当定案 | 符合 | 换算上界、价格/版本重核和数据服务条款在第 3 项保留为 live 前待确认；服务调用未发生。 |
| 2. 留出测试隔离 | 符合 | 未打开或创建用户作答文件；两套 dry-run 均报告 `answer_files=0`。请求最小化测试断言答案与盲码字段不进入载荷。 |
| 3. 画像条目需状态与本人确认 | 符合 | 本轮不写画像、不确认条目；冻结库仅核对文件元数据与 SHA-256。 |
| 4. 不确定时说明/追问且不替本人决定 | 符合 | 新评测流程在硬规则或条件前置检查接管时双边零调用；普通答复路径与全局校验未放宽。 |
| 5. 隐私与外部授权 | 符合 | 没有网络请求或真实 Key；假 transport 的 socket/HTTP 哨兵为零，日志和请求字段断言排除答案、历史、来源定位与密钥。 |
| 6. 第三方许可证 | 符合 | 没有新增第三方代码、包或数据；未核对的模型/运行时许可在第 6 项明示。 |
| 7. 评测结果有真人依据且不编造 | 符合 | 没有生成评分或评测结论；137 项全量测试失败如实列出，新增和客户端测试分别报告。 |

## 8. 已知问题与风险

- 两个全量测试运行各 3 项失败：两个既有换床流程断言和一个随机平手编号断言。新加的 20 项与原有 14 项客户端测试在两个解释器中全部通过；不能据此宣称全量测试全绿。
- 费用台账策略指纹更新后，旧策略或结构不符的台账会失败关闭，需要人工核查后再处理；程序不会自动重置累计费用。
- 实际服务响应别名无法证明 API 后端部署版本；日志将部署版本记为「未核实」，仅保留响应别名、文档映射/核对日期及 system fingerprint。
- 本机换算值不是官方汇率；服务条款仍未核实。未完成负责人确认和条款复核前不得实际调用。
- 阶段 C 受控协议只选择依据编号与样式，由本机渲染正文；未验证自由生成、自然口吻、真实账单或真实资料下的个性化效果。独立验收前不开始队友作答、评分或阶段 D。
- 一次编译检查产生的 5 个 `.pyc` 缓存未能清理，因环境拒绝了定向删除命令。它们未包含资料或密钥，路径在 `原型/__pycache__/`；此项作为环境限制留给独立验收核对。
