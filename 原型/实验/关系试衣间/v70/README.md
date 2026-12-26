# 关系试衣间 v70：已完成分支的只读重载与取证

v70 只处理已经完成并消费授权的唯一 v69 真实反事实分支，提供独立进程中的只读归档重载、DPAPI 证据核验、台账核对和摘要取证。它没有真实运行入口，不读取保存的 Key，不访问网络，不写台账，也不修改归档。

## 真实运行结果

负责人批准的授权标记为 `V68_REAL_COUNTERFACTUAL_BRANCH_ONE_CASE`。v69 按授权前冻结范围执行一次后已消费该授权，不得重试、补跑或换目录再次调用。

- 状态：`archived`，`fatal_code=""`，真实模型输出。
- Run ID：`d350dc5ebe9ed69c7010c7846e0cb9f9`。
- 模型：决策生成、决定复核、表达生成和表达复核均为 `deepseek-flash`；同模型复核不是独立裁判。
- 实际使用：`2` 个决定、`2` 条表达、`8` 次真实请求；计划上限仍为 `4` 个决定、`16` 次请求，硬上限仍为 `¥8.00`。
- 真实案例：`V69LIVE-BRANCH-2526DD4C4EDC`；人工分支：`V67BR-2526DD4C4EDC`；派生自父案例 `V65LIVE-COND` 的 `before:life-entry-0002`。
- 林乔真实气泡：“我想提议，20:00到20:30试行一下，在共享提醒板上记一条备忘。另外说明一下，共享提醒板只记录双方已经同意公开的复习备忘，不把任何人的私人安排写上去。”
- 闻舟真实气泡：“好，我接受刚才关于共享提醒板的这个试行方案。”
- 最终条款逐字保留新增公开条件，唯一效果为 `simulation_reminder_board`，范围为 `simulation_only`，`human_confirmed=false`。主机在模拟内形成并观察到一次安排；没有现实提醒或现实动作，没有开放事项或待本人处理事项。

实际结算 `¥0.075321`：决策生成 `¥0.041871`、决定复核 `¥0.017796`、表达生成 `¥0.004512`、表达复核 `¥0.011142`。四本 v69 台账均有 `2` 次调用、全部 `settled`，占款 `¥0.000000`。保守预留 `¥7.129728` 和硬上限 `¥8.00` 是授权边界，不是实际账单。

## v70 的作用

冻结 v65 的独立加载器使用固定 `CASE_BINDINGS`，不会自动识别运行后新增的 v69 案例。真实归档本身完整，但直接在新进程中用旧固定绑定读取会报未知案例。

v70 在读取期间临时加入 `V65COND -> V69LIVE-BRANCH-2526DD4C4EDC` 映射，读取后恢复原绑定；它不修改 v65 源码或冻结。读取前后都核对 SQLite 文件字节摘要，任何变化都失败关闭。该兼容层只做重载和取证，不是新运行器，也不把兼容读取写成模型证据。

在 `原型/实验/关系试衣间/` 目录可运行：

```powershell
python v70\run_v70.py status
python v70\run_v70.py inspect
```

CLI 只提供 `status` 与 `inspect`；两者均调用同一只读核验，不提供 `live`、`offline`、重试或补跑命令。

## 证据与验证

- 运行目录位于仓库外 `%LOCALAPPDATA%\DormAgent\development\v69-counterfactual-branch-2526dd4c4edc\run-1`。
- `v69-report-v1.json` 为 `3,362` 字节，文件 SHA-256 `67190759c7b3321cd27501795e2035d23fb573ea206b39bd9a60e97134ef5f8d`，内部摘要 `346ce5c13055851ecba74e5c53c4a5ccd3327d339907dcff0e49ee025da44757`。
- `live-report-v1.json` 为 `27,456` 字节，SHA-256 `4f801d8ecb29dda924413bfc4774f4d6ee1cde0b0c117479bf3f48e97aa31f8f`；其中记录 `8` 条请求/响应、阶段各 `2` 次、遗漏 `0`。
- `live-evidence-v1.dpapi` 为 `8,406` 字节，SHA-256 `92ff00ab0065a074f9341efbf30328d3081e2920bf280841450ed7a4294407c9`；DPAPI 重载 `8/8` 成功，载荷摘要 `fc1f9012db86bdc1e921c452b65fb778ec2e1af9cc03d2b55127c2a986aff9cd`，`plaintext_exported=false`。
- 独立归档 `%LOCALAPPDATA%\DormAgent\relationship-fitting-room-v69-live-branches.sqlite3` 文件 SHA-256 `daf79d19775056c9068c85498dc417679dcb362539b80fe274a929a9e0e7560b`；SQLite 完整性 `ok`，含 `1` 个案例、`1` 条审计事件、`7` 个时间线位置、`2` 条人物气泡和 `5` 条主机记录。案例 artifact 摘要 `9ddb699ed35f7e06cf43015c7b6de17c775702288e7429fda143be1485c65455`，记录哈希 `233a8d65b69181a29fdcbb3674a2b6012d7e3f852e43aafde81e1fecde6918cb`，审计链头 `c82cbe20fd3ff0aa05a2698813b39deeeb1787ce61258531ef48788589f8ec0a`。
- 正式 v43 归档保持 `823,296` 字节、SHA-256 `f3caa3898c03f7b13be80dcd28d243a93bfe2eb5128ec938d921703f089ed015`，没有被本轮改变。
- v70 专项 `8/8`，四个 Python 文件通过 `py_compile`，`run_v70.py inspect` 通过；测试确认读取前后 v69 归档与正式 v43 归档字节摘要不变，并恢复 v65 旧绑定。

仓库内取证快照为 `artifacts/real-run-inspection-v1.json`，`6,594` 字节，文件 SHA-256 `26dff085014747781285a30751c2e9143be5a8f07ea77459ade871a23baf8ea1`。它保存真实重载结果，不含明文凭据。

冻结 `artifacts/development-freeze-v1.json` 为 `3,415` 字节，文件 SHA-256 `93019a17b839e737ecc68d75bb695a42be8574d73b5274f962e486b11123a2fc`，内部摘要 `7dc7e8eb575ccaa88a33d92e16db53ee5b09969f8fd7cd3596f698a6127a492f`。冻结明确记录 `read_only=true`、v70 模型调用 `0`、无凭据或网络访问、无归档写入口、无自动重试，并注明底层 v69 真实运行已经消费授权。

## 结论边界

本次观察到真实模型在提议中保留新条件，闻舟直接接受，主机逐字采用最后公开接受的条件并在模拟内完成安排。它没有证明其他反事实条件、拒绝、反提议、隐私边界或多人长期场景的表现；也没有独立裁判、真人盲评、真实画像或正式留出证据。人工审阅仍需完成，报告中的 `manual_review_required=true` 保持不变。

当前准确状态是“唯一获授权的 v69 真实分支运行成功并归档，授权已消费；v70 只读重载、证据和费用核验通过；不重试、不补跑、不扩案”。
