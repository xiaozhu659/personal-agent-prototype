# 阶段 C 首次真实评测运行入口离线返修交付说明 v0.3

本轮仅处理 C-LIVE-03：运行日志与费用台账的字段和值边界。项目固定目标仍未由本轮验证；本交付只记录合成数据、假传输下的离线结果。真实 API 请求为 0。

## 1. 完成事项

- C-LIVE-03，请求事件、评分结果和停机日志现在经过按事件类型定义的字段白名单及值枚举；持久化入口再次校验字段集合。日志中的每条依据只保留条目编号和画像状态，适用条件、适用范围、画像正文、题面、答复、追问、请求/响应正文和密钥均不写入。
- C-LIVE-03，响应模型别名仅在精确等于请求模型 `deepseek-flash` 时按原名记录；其它响应值固定为“未核实”。文档映射仅在模型别名匹配时记录固定映射 `DeepSeek-V4.1-Flash-1017`；部署版本保持“未核实”。指纹只记录“已返回，未记录原值”“未返回”或“未调用”。以上规范化发生在日志、错误状态和台账使用响应字段之前。
- C-LIVE-03，有可信 usage 但响应模型不匹配时按既有规则结算为 `settled_unverified` 并停止整轮；用量无法核实时保留费用预留并标记待核对。预算仍为累计人民币 100 元，费率策略及策略指纹未改。
- C-LIVE-03，旧版台账读取仍兼容。读取/汇总不会写回；在合成旧台账的正常记账写回时，保留历史金额和累计支出，并将旧服务自由文本规范化为固定状态。损坏台账和残留锁继续失败关闭、保留现场。
- 改动文件：`原型/run_stage_c.py`、`原型/deepseek_client.py`、`原型/tests/test_stage_c_revision.py`、`原型/tests/test_deepseek_client.py`。
- 新增文件：`交付/阶段C首次真实评测运行入口离线返修-交付说明-v0.3.md`。没有改动其它项目路径。

修复前，固定独立探针在 Python 3.12.10 和 3.14.7 均为 12/14、退出码 1：非空适用条件进入尝试和结果日志；响应模型名与指纹自由文本进入日志及台账。修复后，两环境均为 14/14、退出码 0。

## 2. 未做事项及偏差

- 未启动 `--live`，未连接 DeepSeek 或其它外部服务，未读取、查找或输入 API Key。没有真实模型、鉴权、账单或部署版本结果。
- 未读取或修改正式运行日志、预算台账、正式设置、画像库或个人 SQLite。测试仅使用虚构记录、内存/临时数据库、假传输和临时台账。
- 未进行真人作答、评分或能力判断。本轮未验证自然语言质量、有限推断准确性或本人相似度；固定项目目标仍待后续真人盲评验证。
- 执行大纲第 5 节称硬规则为七条，而第 3 节实际列出八条；本交付按第 3 节八条逐项自查。

## 3. 需要用户决定的事项

本轮没有新增待决定事项。是否进行真实评测以及相关先决条件仍须由负责人另行确认；本轮没有代为确认或授权。

## 4. 运行与复现

两个固定审计脚本执行前及执行后散列均符合指令，脚本未修改：

- `stage_c_nl_v01_audit.py`：`B7EDCB946C977894553AFCDF78E9260E02C9FBD32EB68443E0906FA42C9AFD77`
- `stage_c_live_v02_independent_audit.py`：`91E9DC9C9B459CB3A64B4184C66F9FA872CE22CEE9930EA25C6C92941B9A6289`

以下命令均从项目根目录执行，均带 `-B -X utf8`。Python 3.12.10 命令：

```powershell
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 --version
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit discover
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit test_stage_c_revision test_deepseek_client
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit test_stage_c_revision.StageCLiveRunSafetyTests
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit test_stage_c_revision.BudgetLedgerValidationTests.test_valid_cumulative_ledger_and_call_history_validate_across_instances
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit test_deepseek_client.DeepSeekClientTests.test_model_and_fingerprint_are_normalized_before_metadata_or_ledger_write
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' script '原型/tests/smoke_ui.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' dry-run
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_live_v02_independent_audit.py'
```

Python 3.14.7 命令：

```powershell
& 'D:/python/python.exe' -B -X utf8 --version
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit discover
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit test_stage_c_revision test_deepseek_client
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit test_stage_c_revision.StageCLiveRunSafetyTests
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit test_stage_c_revision.BudgetLedgerValidationTests.test_valid_cumulative_ledger_and_call_history_validate_across_instances
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit test_deepseek_client.DeepSeekClientTests.test_model_and_fingerprint_are_normalized_before_metadata_or_ledger_write
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' script '原型/tests/smoke_ui.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' dry-run
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' script 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_live_v02_independent_audit.py'
```

| 检查 | Python 3.12.10 | Python 3.14.7 |
| --- | --- | --- |
| 全量 `unit discover` | 174/174，0 失败/错误/跳过，退出 0 | 174/174，0 失败/错误/跳过，退出 0 |
| 指定模块 | 45/45，退出 0 | 45/45，退出 0 |
| `StageCLiveRunSafetyTests` | 8/8，退出 0 | 8/8，退出 0 |
| 合成旧台账与服务元数据用例 | 各 1/1，退出 0 | 各 1/1，退出 0 |
| UI 冒烟 | 通过，退出 0 | 通过，退出 0 |
| 默认 dry-run | 退出 0，`requests=0 profile_reads=0 answer_files=0` | 退出 0，`requests=0 profile_reads=0 answer_files=0` |
| 固定独立探针 | 14/14，退出 0 | 14/14，退出 0 |

固定探针修复前的两环境结果均为 12/14、退出 1；两项失败分别涉及适用条件进入两类日志，以及响应模型名/指纹自由文本进入日志和台账。修复后同一探针两环境均为 14/14。正常合成双题共 4 次假传输；成对本机接管为 0 次；非空适用条件不进入日志；错误模型名只尝试 1 次，usage 计入 `settled_unverified` 后停止；正确模型名加自由文本指纹可正常完成，指纹仅保存固定状态。合成旧台账读取不写回，正常写回保留 12.5 元历史金额并清除旧服务自由文本。

每一条固定审计运行的六项访问计数均为 0：画像文件打开、留出文件打开、评测文件打开、画像 SQLite 连接、socket 网络事件、HTTP/API transport 尝试。审计范围是受测 Python 运行时，不是 Windows 内核级或整机审计。

## 5. 外部调用清单

本轮无真实外部调用，真实 API 请求 0 次。代码保留的 DeepSeek 点 4 HTTP 发送路径位于 `原型/deepseek_client.py`，仅由 live 路径触发；本轮未执行该路径。所有用量、模型名和指纹测试均来自进程内假传输。

## 6. 第三方依赖与许可证

没有新增依赖、安装或更新软件，也没有复制第三方代码或数据。费用单价、人民币换算上界、100 元上限及预算策略指纹均未改。

## 7. 执行大纲第 3 节硬规则自查

| 条款 | 自查 | 证据 |
| --- | --- | --- |
| 1 未决事项不当定案 | 符合 | 本轮只修本机记录边界；未确认真实运行授权、Key 或条款状态。 |
| 2 留出测试隔离 | 符合 | 六项审计中留出打开为 0；测试仅用合成数据。 |
| 3 画像状态与事实边界 | 符合 | 日志依据字段仅包含条目编号和画像状态；画像文件及 SQLite 审计计数均为 0。 |
| 4 Agent 行为规则 | 符合 | 未改分流、承诺、依据或回退规则；停机、成对接管和语义回退回归均通过。 |
| 5 隐私 | 符合 | 双环境日志/台账合成断言排除题面、范围原文、服务自由文本和密钥；网络与 HTTP/API 计数为 0。 |
| 6 第三方许可 | 符合 | 无新增依赖或第三方代码/数据。 |
| 7 评测结果边界 | 符合 | 仅报告离线合成运行事实，不报告真人评分或模型能力。 |
| 8 固定目标不漂移 | 符合 | 本轮是盲评运行记录入口的前置修复；未声称自然交流或有限画像推断通过。 |

## 8. 已知问题与风险

- 不可信服务模型名会保守记为“未核实”并停止整轮；即使 usage 可核实也只按既有费率入账，不代表服务端部署版本得到确认。部署版本仍为“未核实”。
- 旧版台账只在合成临时文件上验证。若正式台账处于锁定、损坏或未决状态，入口仍应失败关闭；本轮没有读取正式台账。
- 项目目录没有 Git 元数据，无法生成 Git diff 或从仓库基线独立核验变更集合；本说明列出的变更仅限本轮允许文件。
- 没有真实 HTTP/API 调用，未验证真实服务行为、鉴权、真实计费、真实中断恢复或真人盲评。自然度、有限推断准确性和本人相似度仍未验证。

本轮交付是执行方的离线自测记录，不代替指挥模型独立验收，也不授权启动真实评测。
