# 阶段 C 首次真实模型评测运行记录 v0.1

2026-12-03。首轮真实评测未运行。真实 API 请求尝试 **0 次**，完成 **0 题**，未运行 **20 题**。

## 变更文件

- `原型/run_stage_c.py` 在每道题开始时立即显示题号和题面，再按原有逐题随机次序展示两条 K/R 答复。评分展示保留通过校验的答复、不确定性及追问，省略条件、映射和依据明细。引用依据的本机模板在评分界面使用已有室友预览。日志继续使用原元数据路径。
- `原型/tests/test_stage_c_revision.py` 增加虚构评分展示用例，覆盖通过校验和回退两种情况，检查调用前显示题面、两条盲码答复、屏幕隔离以及题面和答复不进入日志。原有随机顺序测试同步检查题面行。
- `交付/阶段C首次真实模型评测运行记录-v0.1.md` 记录本轮离线验证和真实运行状态。

## 双环境离线验证

下列命令在项目根目录执行。两个解释器的 `--version` 实测结果分别为 `Python 3.12.10` 和 `Python 3.14.7`。

```powershell
$auditPath = 'C:/Users/yangq/AppData/Local/Temp/b_verify/stage_c_nl_v01_audit.py'
Get-FileHash -Algorithm SHA256 -LiteralPath $auditPath
foreach ($evaluationPython in @(
    'C:/Users/yangq/Documents/Codex/软创项目/原型/.venv/Scripts/python.exe',
    'D:/python/python.exe'
)) {
    & $evaluationPython --version
    & $evaluationPython -B -X utf8 $auditPath unit discover
    & $evaluationPython -B -X utf8 $auditPath unit test_stage_c_revision
    & $evaluationPython -B -X utf8 $auditPath unit test_deepseek_client
    & $evaluationPython -B -X utf8 $auditPath unit test_stage_c_revision.StageCZeroEvidenceTests.test_scoring_screen_shows_question_then_blind_replies_without_evidence
    & $evaluationPython -B -X utf8 $auditPath script '原型/tests/smoke_ui.py'
    & $evaluationPython -B -X utf8 $auditPath dry-run
}
```

| 检查 | Python 3.12.10 | Python 3.14.7 |
| --- | --- | --- |
| 全量单测 | 165 项，0 失败，退出 0 | 165 项，0 失败，退出 0 |
| `test_stage_c_revision.py` | 22 项，0 失败，退出 0 | 22 项，0 失败，退出 0 |
| `test_deepseek_client.py` | 14 项，0 失败，退出 0 | 14 项，0 失败，退出 0 |
| 新增展示测试 | 1 项，0 失败，退出 0 | 1 项，0 失败，退出 0 |
| `smoke_ui.py` | 通过，退出 0 | 通过，退出 0 |
| 默认 dry-run | 通过，退出 0 | 通过，退出 0 |

修复前在 Python 3.12.10 上运行新增展示用例，两个子用例均因缺少题面行而失败。表中为最终改动后的复跑结果，单测均无跳过。

两套环境的默认 dry-run 均输出 `mode=dry-run planned=20 reserve=10 requests=0 profile_reads=0 answer_files=0`。首轮和预留题量来自代码常量。运行未进入密钥输入分支。

审计脚本 SHA-256 为 `B7EDCB946C977894553AFCDF78E9260E02C9FBD32EB68443E0906FA42C9AFD77`。上表每次最终运行的六项计数均为 0，分别为 `profile_open_attempts`、`heldout_open_attempts`、`evaluation_open_attempts`、`profile_sqlite_connections`、`network_events` 和 `http_api_transport_attempts`。界面冒烟使用虚构资料和临时库。计数覆盖受测 Python 进程，整机访问不在此次审计范围内。

## 模型及费用

- 计划请求别名为 `deepseek-flash`。代码记录的 2026-12-02 文档映射为 `DeepSeek-V4.1-Flash-1017`。响应别名、实际部署版本、`system_fingerprint` 和 token usage 均无服务返回值。
- 本轮新增 API 费用估算为 **0 元**。当前执行账户默认位置未发现阶段 C 预算台账文件或锁文件，本轮未创建、重置或删除台账。此处只统计本轮费用。

## 受控停止原因与未能验证事项

- 按运行指令第 2 节，本对话尚未收到项目负责人对首轮作答已完成且隔离、队友可现场评分、旧密钥已撤销且新密钥已准备，以及本次同意和人民币 100 元累计上限仍有效的明确确认。本轮未启动真实入口，未进行终端移交或现场条款确认。
- 默认位置未发现正式设置库文件。按代码，设置库缺失时以关闭处理。此次只核对文件存在性，未打开正式设置库或冻结库，也未更改外部调用许可。
- 两套 Python 的假传输诊断复现了整轮入口未在首次错误时立即停机。使用两道合成题，首次模拟超时后，临时台账阻止了后续传输，整轮入口仍处理两题并产生 4 条条件记录，mock transport 共 1 次。首次返回无效候选结构时，入口仍继续处理后续条件和题目，mock transport 共 4 次。两个诊断均为零真实请求。立即停机行为超出本轮界面修复的授权范围，属于独立的真实运行阻断项。
- 真实服务鉴权、响应与计费、可交互终端的实人评分流程，以及自然交流、有限推断和未知时追问的表现均未验证。交付后等待独立验收。
