# 关系试衣间 v46：有界多日模拟与失败报告如实计数

更新日期：2026-12-20

v46 是针对 v45 唯一真实运行暴露问题的全新纯离线修订。它不重写 v45 的真实报告、证据、台账或冻结，也不提供 `live` 命令。当前准确状态是：**纯离线实现、专项测试、冻结和假运输演练完成；真实模型调用 `0`、保存 Key 读取 `0`、费用增量 `¥0`，真实运行授权未申请也未取得。**

## 解决的问题

v45 在生命引擎外用一个包装器拦截第九次 `decide()`。前八次决策生成与复核已经完成，但第九次调用在发送前抛出 `V45_DECISION_CAP_REACHED`，生命引擎没有返回，已完成的公开决定、安排和记忆无法归档；异常报告还保留了初始化值 `decision_attempts=0`、`accepted_decisions=0`。

v46 把整案预算移入生活循环：

1. 每次生活协商只收到“整案上限减已用决定”的剩余额度，v33 主机在额度耗尽时正常返回已经接纳的记录，不再由外层包装器制造没有时间线的异常；
2. 到达整案上限后，主机写入 `simulation_stopped_case_decision_budget`，保留此前公开决定、模拟安排、私人记忆和时间线，取消尚未执行的模拟安排，把停止记录写入 `completion.stopped_at_entry_id`，并令计划模拟期提前结束；
3. 逐轮观察器记录决策端口尝试、阶段、模型复核结论和结果码。失败时分别报告端口已发生的尝试、模型复核接纳数、主机最终接纳数；主机未返回时保持 `null`，不再把初始化零值当作业务结果；
4. 冻结显式锁定 `real_live_entry_enabled=false`、`real_model_calls=0`、`saved_key_access=false`。CLI 只有 `plan`、`freeze`、`offline`。

## 离线结果

- 上限 `3`：完成 `3` 个决定和 `3` 条对应表达，注入运输记录 `12` 次端口调用；最后一条是主机预算停止记录，`completed_planned_period=false`、`budget_stopped=1`。此前完成的决定前缀已进入 v43，可从 SQLite 重开、展开、校验并只读重演。
- 正常上限 `8`：现有 `V34LIFE-A` 离线夹具完成 `7` 个决定和 `7` 条表达，注入运输记录 `28` 次调用；`decision_cap_hit=false`、`completed_planned_period=true`，没有误触发预算停止。
- 故障注入：第一次决策端口尝试完成生成和复核并被模型复核接纳，第二次在生成运输处失败。报告为 `decision_port_attempts=2`、`decision_model_review_accepted=1`、`host_committed_decisions=null`、`archive_is_null=true`；旧报告初始值 `0/0` 被单独保留为历史字段，不再代表已发生工作。

以上调用数、接纳数和失败都来自仓库内注入假运输，不是实际模型输出、实际账单或生产质量证据。

## 命令与复验

只打印范围：

```powershell
python -X utf8 '原型/实验/关系试衣间/v46/run_v46.py' plan
```

在新的空目录生成冻结：

```powershell
python -X utf8 '原型/实验/关系试衣间/v46/run_v46.py' freeze --output '<新的冻结文件>'
```

生成全部纯离线公开产物：

```powershell
python -X utf8 '原型/实验/关系试衣间/v46/run_v46.py' offline --output-dir '<新的空目录>'
```

专项测试：

```powershell
python -X utf8 -m unittest '原型/实验/关系试衣间/v46/tests/test_v46.py' -v
```

专项 `5/5`；回归 v43、v44、v45、v46 合计 `26/26`；四个 v46 Python 文件通过 `py_compile`，`git diff --check` 通过。

## 冻结与公开产物

- `artifacts/development-freeze-v1.json`：绑定 `24` 个源码与依赖文件，内部摘要 `f4c4905498253d754032c0d98839f0f5d81702079cc0e7c3ad8a5c1c4200b8f7`；
- `artifacts/bounded-rehearsal-v1.json`：上限 `3` 和正常 `8` 两组演练；
- `artifacts/failure-reporting-rehearsal-v1.json`：第二次生成运输失败的如实观察结果，只含摘要和计数，不含候选正文、Key 或 `Authorization`。

## 边界与下一步

v46 证明的是“整案额度到达时，主机可以保留已完成的决定前缀并以显式记录收束，再经过表达、封存、v43 归档和只读重演”。它没有把该循环接回真实网络入口，也没有恢复或补写 v45 的八轮真实结果。

下一步若要用真实模型验证该收束路径，应在全新隔离版本建立默认关闭的单案入口，复用 v45 客户端、预算、证据和归档机制，同时改用 v46 的有界生活循环与逐轮观察器；完成新的离线冻结后，再由负责人单独批准模型、范围、调用上限和保守预留。v45 已消费授权不得重跑。
