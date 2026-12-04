# 阶段 C 首次真实评测运行入口离线返修交付说明 v0.2

本轮仅修复阶段 C 入口的首次故障停机和请求中断记账。全程离线；真实 API 请求 0 次。本交付只证明合成假传输下的本机运行状态处理，不证明真实模型能力、真人相似度或评测结果。

## 1. 完成事项

- **C-LIVE-01**：`原型/model_gate.py` 增加可选的适配器运行异常传递。日常调用沿用原来的错误转换；阶段 C 成对调用保留客户端/传输/台账故障类型并立即退出。`原型/core.py` 增加逐条件和逐结果回调；成对安全预检仍先检查两侧。只有服务响应已解析结算后，本机自然语言语义校验单独失败时，才继续按既有本机回退处理。
- **C-LIVE-01**：`原型/deepseek_client.py` 将单笔请求的费用预留、发送尝试、待核对、已结算及候选结构状态写入原预算台账。传输/用量不确定时保留预留并锁定台账；无效模型版本按已知用量记账并阻止后续请求；结构化候选解析失败在已结算后使本轮停止。没有自动重试。
- **C-LIVE-02**：`原型/run_stage_c.py` 在发送边界把仅含元数据的尝试事件同步写入原本机 AppData 日志；每个请求有唯一编号，结算及候选解析状态随后写入同一日志。日志写入失败时停止后续调用。程序以非成功状态返回，并报告请求尝试数、完成/部分/未开始题数、台账状态及原因代码。
- **C-LIVE-02**：阶段 C 现在逐条件取得结果后立即展示对应盲码答复，并在下一条件开始前落日志。只有同题两份答复都已显示才计为完成。正常逐题随机盲序、K/R 显示、题面显示和本机映射位置保持不变。
- 改动文件：`原型/core.py`、`原型/model_gate.py`、`原型/deepseek_client.py`、`原型/run_stage_c.py`、`原型/tests/test_stage_c_revision.py`。
- 新增文件：`交付/阶段C首次真实评测运行入口离线返修-交付说明-v0.2.md`。

## 2. 未做事项及偏差

- 未启动 `--live`，未连接模型服务，未读取或输入 API Key，未修改正式设置、正式预算台账、画像库或 SQLite。
- 未运行真实评测、未收集答案或评分，未评价模型自然度、有限推断质量或本人相似度。固定项目目标仍未由本轮验证。
- 无其他已知超出本轮文件范围的改动。既有成对安全预检和语义回退没有放宽。

## 3. 需用户决定事项

- 本轮离线修复没有新增待决定事项。真实评测是否启动及其前置确认仍须另按真实评测任务书处理；本轮没有代替负责人确认任何先决条件。

## 4. 运行与复现

固定审计器 `C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py` 在运行前及最终复核时的 SHA-256 均为 `B7EDCB946C977894553AFCDF78E9260E02C9FBD32EB68443E0906FA42C9AFD77`。下列命令均从项目根目录执行；每项结果均退出码 0。

Python 3.12.10：

```powershell
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' --version
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit discover
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit test_stage_c_revision test_deepseek_client
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit test_stage_c_revision.StageCLiveRunSafetyTests
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' script '原型/tests/smoke_ui.py'
& 'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' dry-run
```

Python 3.14.7：

```powershell
& 'D:/python/python.exe' --version
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit discover
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit test_stage_c_revision test_deepseek_client
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' unit test_stage_c_revision.StageCLiveRunSafetyTests
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' script '原型/tests/smoke_ui.py'
& 'D:/python/python.exe' -B -X utf8 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py' dry-run
```

| 检查 | Python 3.12.10 | Python 3.14.7 |
| --- | --- | --- |
| 全量单测 `unit discover` | 173 项，0 失败/错误/跳过，退出 0 | 173 项，0 失败/错误/跳过，退出 0 |
| 指定模块 `test_stage_c_revision test_deepseek_client` | 44 项，0 失败/错误/跳过，退出 0 | 44 项，0 失败/错误/跳过，退出 0 |
| 新增 `StageCLiveRunSafetyTests` | 8 项，0 失败/错误/跳过，退出 0 | 8 项，0 失败/错误/跳过，退出 0 |
| `smoke_ui.py` | 通过，退出 0 | 通过，退出 0 |
| 默认 dry-run | 通过，退出 0 | 通过，退出 0 |

双环境所有审计运行均报告以下六项为 0：画像文件打开、留出文件打开、评测文件打开、画像 SQLite 连接、socket 网络事件、HTTP/API transport 尝试。dry-run 输出 `planned=20 reserve=10 requests=0 profile_reads=0 answer_files=0`。审计只覆盖受测 Python 进程。

合成整轮回归使用两道合成题、虚构画像、假 HTTP transport 和临时台账，测试结果如下：

| 合成情形 | 假传输次数 | 停止/记账结果 |
| --- | ---: | --- |
| 正常两题、随机盲序 | 4 | 完成 2 题；4 笔请求有唯一编号、尝试/结算事件和对应台账记录；题目与输出正文未进入日志 |
| 成对本机安全接管 | 0 | 两份本机答复正常展示并计为完成 |
| 候选语义不支持 | 2 | 记录为既有本机回退；候选正文不展示；正常完成该题 |
| 首次传输超时 | 1 | 立即停止；当前题部分运行、后续题未开始；该笔保持待核对并保留费用预留 |
| 首次候选结构无效、usage 可结算 | 1 | 立即停止；usage 已结算，候选结构记无效；未启动同题另一条件或下一题 |
| 首次模型别名无法核实 | 1 | usage 记账并锁定台账；立即停止 |
| 首次 usage 缺失 | 1 | 费用预留保留、状态待核对并锁定台账；立即停止 |
| 首次预算上限拦截或残留锁 | 0 | 当前条件记未发起；停止后续条件和题目，台账/锁现场保留 |
| 第二笔传输发生模拟 Ctrl+C | 2 | 已完成 0 题、部分运行 1 题、未开始 1 题；首笔已结算，第二笔待核对且保留预留 |
| 发送前尝试日志写入失败 | 0 | 发送被取消；台账标记 `not_sent` 并释放预留；停止本轮 |
| 首笔结算事件日志写入失败 | 1 | 结算已留在台账；停止后续条件和题目 |

以上均为受测 Python 内假传输结果，不代表真实 HTTP 行为。没有真实服务响应、模型版本、计费或真实评测运行记录。

## 5. 外部调用清单

本轮无真实外部模型或服务调用；真实请求次数为 0。合成测试的假 transport 在进程内返回虚构数据。代码中的真实点 4 HTTP 发送路径位于 `原型/deepseek_client.py`，本轮未执行。无数据发送、无密钥使用。

## 6. 第三方依赖与许可证

无新增依赖、无软件安装或更新。实现只使用项目已有代码及 Python 标准库。没有复制第三方代码或数据。

## 7. 执行大纲第 3 节硬规则自查

《执行大纲》第 5 节称第 3 节有“七条”硬规则，但当前第 3 节实际编号为 1–8；本说明按文档现有八条逐项核对：

| 条款 | 自查 | 证据 |
| --- | --- | --- |
| 1 未决事项不作定案 | 符合 | 本轮只处理入口停机和记账；未确认真实运行授权或密钥状态 |
| 2 留出隔离 | 符合 | 双环境固定审计器的留出文件打开计数为 0；测试只使用合成题 |
| 3 画像状态与事实边界 | 符合 | 合成虚构画像用于测试；画像文件打开和画像 SQLite 连接计数均为 0 |
| 4 Agent 行为规则 | 符合 | 未改变安全分流；既有成对本机接管和语义校验回退用例保留且通过 |
| 5 隐私 | 符合 | 无真实请求；测试日志不含合成题面/答复正文/密钥断言通过，HTTP/API 与 socket 计数为 0 |
| 6 第三方许可 | 符合 | 无新增依赖、未复制第三方内容 |
| 7 评测报告边界 | 符合 | 本说明仅报告离线运行事实，不给真人评分或模型能力结论 |
| 8 固定目标不漂移 | 符合 | 本轮定位为真实能力评测前置入口修复，未声称自然交流、推断或本人相似度已验证 |

## 8. 已知问题与未能验证

- 未运行真实 API；未验证真实鉴权、模型返回、实际账单、部署版本或服务商侧计费状态。
- 未检查正式设置库、冻结库或正式预算台账内容和状态；本轮测试的台账全部位于临时目录。正式运行前仍须另行确认权限和预算状态。
- 实测中断是 Python 假 transport 抛出的 `KeyboardInterrupt`，不等同于断电、进程强杀、操作系统崩溃或文件系统故障。日志写入采用 flush/fsync，但没有做整机级崩溃恢复测试。
- 新台账读取兼容旧格式的已结算记录；若既有旧台账只有无法关联的非零费用预留，校验会失败关闭，需人工核对，不会自动清零或重建。
- 双环境、固定审计脚本和合成假传输只验证本机代码路径，不覆盖其它进程、Windows 内核、网络设备或服务商系统。
- 本轮不验证固定项目目标本身。自然语言质量、有限推断准确性、队友盲评和真人相似度均未测。交付自测不代替指挥模型独立验收。
