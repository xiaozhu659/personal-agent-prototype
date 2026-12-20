# 关系试衣间 v12：v3 会话协议的持久化 API 适配器

更新日期：2026-12-19

v11 已有 DPAPI 加密凭据库和 v10 容错客户端，但 v3 工作台仍把房间放在单进程内存中。v12 在全新隔离目录里补一层后端适配：保留 v3 的 `view(actor)` 与 `perform(actor, action, payload)` 会话表面，把动作转成 v10 带修订号、命令编号和幂等重放的持久化命令，并返回按当前角色过滤的兼容视图。

这版没有把 v3 页面直接接上。v10 使用的是**许、陆两位合成参与者和一个公共插线板事件**；v3 页面固定按林、周与两个事件显示阶段。静默把许、陆换成林、周，或让页面继续显示不存在的“次日事件”，都会误导呈现。v12 先把真实身份、夹具、阶段、动作和重置语义在 API 后端正确定义下来；新的页面适配留给下一隔离版本。

## 运行

启动本机 v12 JSON 后端：

```powershell
$env:DORMAGENT_V12_PROVISIONING_TOKEN = '<至少 32 个字符的随机值>'
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\关系试衣间\v12\server.py' --port 8780
```

只提供以下回环 JSON 接口，不提供静态页面：

- `GET /api/health`
- `GET /api/state?actor=synthetic-xu`
- `GET /api/state?actor=synthetic-lu`
- `POST /api/action`

服务只绑定 `127.0.0.1`，要求同源回环 `Host`/可选 `Origin`，请求体上限 `65,536` 字节，拒绝未知字段；响应带 `no-store`、`CSP`、`nosniff`、`DENY` 与 `no-referrer`。配置方凭据只从环境变量进入进程内存。参与者凭据写入 Windows 当前用户 DPAPI 加密库，默认沿用 v11 的 `%LOCALAPPDATA%\DormAgent\relationship-fitting-room\participant-credentials-v1.dpapi`，按 API 地址、房间和参与者区分。

本机角色选择仍不是登录认证。v12 只是让会话层每次选择该角色的加密能力调用 v10，不能阻止同一台电脑的操作者自行改为另一个公开角色编号。

## 动作映射

| v3 会话动作 | v10 持久化命令 | 适配语义 |
| --- | --- | --- |
| `decide_initiative / accept` | `lifecycle.activate`，双方都启动后为双方写 `initiative.decide / accept` | 第一次同意只提交该角色的启动票；第二票使生命周期进入 `active` 后，适配器代两位已同意参加的角色补齐提议接受。草稿期的启动票投影成页面可见的参加票。 |
| `decide_initiative / decline` | `exit.request` | 用固定原因前缀记录拒绝参加；房间在数据库中结束且不可继续写。兼容视图把这次拒绝投影为 `declined`，允许创建新房间。 |
| `run_event` | `event.run` | 原样传事件编号，由 v10 验证事件和阶段。 |
| `answer_clarification` | `clarification.answer` | 保留是否允许本轮模拟使用、是否形成画像候选。 |
| `keep_unknown` | `clarification.keep_unknown` | 原样传请求编号和备注。 |
| `run_negotiation` | `negotiation.run` | 使用 v10 默认轮数上限，方案仍由 v10 的离线结构化会话产生。 |
| `propose_rules` | `rules.propose` | 默认取房间首个事件；请求明确带 `event_id` 时传该编号。 |
| `approve_rule` / `reject_rule` / `edit_rule` | `rule.approve` / `rule.reject` / `rule.edit` | 保留规则编号、备注、修改标题、正文与说明；版本和旧批准失效由 v10 管理。 |
| `re_enact` | `reenact` | 只重演 v10 已确认规则版本。 |
| `review_candidate` | `profile_candidate.review` | 仅处理当前能力持有者自己的候选。 |
| `request_exit` | `exit.request` | 原样传退出原因，结束该房间并保留历史。 |
| `reset` | 配置方创建新房间 | 签发并加密保存新房间的两位参与者凭据；旧房间、旧凭据和旧历史都不删除。 |

当前 v10 夹具只有一个事件，因此适配器在重演后直接进入 `manual`；若将来的隔离夹具登记第二个事件，映射已能返回 `ready_second`、`clarify_second` 和最终的 `manual`。外部客户端若把房间暂停，v12 没有暂停/恢复界面映射，读取会以 `SESSION_PAUSED_UNSUPPORTED` 失败关闭，不伪装成可继续状态。

## 一致性与恢复

- 每次写入先读取当前修订号，用参与者、修订、动作和参数生成确定的命令编号。命令响应丢失时，适配器保留待确认命令；下一次读取或其他动作先以同一编号、修订和参数重试 v10 的幂等接口，成功后才会继续新动作。
- 同一适配器进程内的请求由锁串行化。另一个客户端抢先写入时，旧修订得到 `SESSION_REVISION_CONFLICT`，适配器不会悄悄覆盖对方结果。
- 已提交的写入在进程重启后仍由 v10 的版本、命令和哈希链保留。若重启后环境没有变化且用户重复尚未提交的动作，确定命令编号仍能提供幂等保护；若状态已改变，应按当前版本重新判断。
- `view` 只把当前角色的 `my_clarifications` 与 `my_profile_candidates` 放进兼容视图；私有正文仍来自 v10 按能力过滤的本人视图。公开消息、规则、轨迹和说明书是双方共享内容。
- v10 不暴露个人核心调用计数，因此兼容视图的 `core.respond_questions`、`negotiation_questions` 固定为 `0` 并带 `counter_note`，不能把它们写成真实核心次数；`external_model_calls` 仍来自房间快照，当前为 `0`。

进程重启会回到启动参数指定的 `--room-id`。`reset` 创建的新房间编号保存在本次进程内存与 DPAPI 凭据库中；若重启后想继续重置后的房间，需要显式把该房间编号传给 `--room-id`。v12 尚未单独持久化“最后活动房间”指针。

## 演示与测试

运行演示：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\关系试衣间\v12\demo_v12.py'
```

结果：

- 从 `initiative / r0` 经许、陆分别同意后到 `ready_first / r4`；补齐提议接受时共写入两个生命周期票和两个提议接受票。
- 完成公共插线板事件、三轮公开协商、一条规则草案、双方批准和按规则重演，到 `manual / r10`。
- 停止并重建 v12 与 v10 服务，重新解密同一临时 DPAPI 库，仍读到 `manual / r10`。
- 最终一条确认规则、3 条公开消息、2 轮轨迹；完整性检查 11 个状态版本、10 个事件，全部通过。
- 临时 DPAPI 凭据库位于仓库外临时目录并在演示结束后删除；报告和业务轨迹不含 token；外部模型调用 `0`，费用增量 `¥0`。

测试：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '.\原型\实验\关系试衣间\v12\tests' -p 'test_*.py' -v
```

专项 `7/7`，覆盖真实 DPAPI 与 v10 回环 HTTP 的完整流程、服务重建、拒绝参加、重置新房间并保留旧历史、未知角色、外部暂停失败关闭、提交后响应丢失的幂等重放，以及 v12 JSON 服务的同源与请求边界。

## 文件

| 文件 | 职责 |
| --- | --- |
| `session_adapter.py` | v3 会话表面到 v10 命令、兼容视图、阶段和恢复的映射 |
| `server.py` | v10 服务、DPAPI 库、适配器与仅回环 v12 JSON 接口的进程入口 |
| `demo_v12.py` | 真实回环服务与 DPAPI 下的完整流程、重启和完整性演示 |
| `tests/test_session_adapter_v12.py` | 适配器、持久化、重置、失败关闭和响应丢失测试 |
| `tests/test_server_v12.py` | v12 JSON 传输、同源、字段与无凭据产物测试 |
| `artifacts/demo-v12.sqlite3` | 演示后的合成房间数据库，不含可用凭据 |
| `artifacts/demo-v12.json` | 去敏演示结果与完整性报告 |
| `artifacts/api-trace-v12.json` | 去敏操作轨迹 |

## 仍是边界

- 尚未把 v3 或新前端接到 v12；静态页面仍是 v3 的林/周内存夹具。
- v12 使用 v6/v10 的离线统一回合合成夹具，不是生成模型自主协商，也不证明本人相似度、条款公平或自然语言质量。
- 生命周期暂停、恢复、双方完成、归档没有映射到 v3 动作；当前只暴露原先工作台支持的参加、事件、协商、规则、重演、候选、退出和新建房间。
- 没有跨进程凭据库锁、最后活动房间指针、后台清理、正式账号、TLS、远程部署、限流或生产运维。

