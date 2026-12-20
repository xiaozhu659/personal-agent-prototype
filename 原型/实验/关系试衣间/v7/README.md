# 关系试衣间 v7：可持久化本机协议后端

更新日期：2026-12-19

v7 在全新隔离目录中把关系试衣间从单进程内存状态推进到 SQLite 持久化本机后端。服务实例重建后，参与者仍可凭原来的本机能力凭据读取同一房间并继续已有协议；每次有效命令同时写入命令、事件、状态版本和当前房间指针。

本轮仍是大学宿舍、两位合成参与者、本机实验，没有读取真实画像、私人答案、保存 Key 或正式留出，没有调用外部模型。外部模型调用为 `0`。

## 持久化与一致性

- SQLite 使用 WAL、`BEGIN IMMEDIATE`、`synchronous=FULL` 和 `secure_delete`。每个房间保存当前状态、连续的 `r0` 至 `rN` 状态版本、完整命令记录和逐版事件哈希链。
- 命令必须携带 `expected_revision`。基于旧版本的提交收到 `StaleRevisionError`，当前状态不会被覆盖；两个线程同时基于同一版本提交时只有一个能落库。
- `command_id` 在房间内幂等。同一参与者以同一动作、参数和预期版本重放时，返回首次提交的版本与哈希；复用同一编号却改变参与者、动作或参数时收到 `IdempotencyConflict`。
- `snapshot_at` 可读取指定历史版本的脱敏房间视图；`history` 返回事件索引；`verify_integrity` 检查状态版本连续性、状态摘要、事件链、命令对应关系与当前指针。
- 当前状态、历史状态或事件被直接篡改后，完整性检查失败。当前状态摘要不符时，读取和下一次写入都失败关闭，不能拿损坏状态继续生成新版本。
- 哈希链用于发现未同步重签的数据变化，不是数字签名。拥有数据库写权限的管理员仍可同时重写状态、摘要和哈希链；本版不提供对抗宿主机管理员的不可伪造保证。

SQLite 文件包含脱敏前的完整本地合成状态，包括私人澄清文本。`view` 和 `snapshot_at` 只向当前能力对应的参与者返回其私人澄清与画像候选；这只限制应用视图，不把数据库文件本身变成密文。即使演示全部使用合成资料，也应把数据库按敏感本地数据处理。

## 本机能力与生命周期

创建房间时，每位参与者得到一枚仅限该房间和本人编号的本机能力凭据。数据库只保存 SHA-256，不保存明文 token；错误房间、错误角色、伪造或已撤销凭据均被拒绝。凭据可以自行撤销，当前没有重新签发或轮换接口。它是本机实验的参与者能力边界，不是账号、密码、HTTPS 会话或远程身份认证。

协议生命周期如下：

1. `draft`：双方分别提交 `lifecycle.activate` 后才进入 `active`；只有一方同意时仍停留在草稿。
2. `active`：允许事件、协商、规则、重演和画像候选等业务动作。
3. `paused`：任意一方可暂停，暂停会清空尚未完成的完成票；业务动作被拒绝。
4. `paused -> active`：双方分别提交 `lifecycle.resume` 后才恢复。
5. 双方分别提交 `lifecycle.complete` 后进入 `completed`。
6. 已完成或已退出的协议可归档为 `archived`；已退出、已完成和已归档状态不能继续执行业务动作。

任一参与方可在草稿、进行中或暂停状态调用 `exit.request`，协议立即进入 `exited` 并保留此前历史。当前版本允许双方为完成协议投票，但没有自动超时、通知或后台任务。

## 命令范围

后端提供以下动作，并继续执行原 v1、v4、v6 的权限、隔离和协议约束：

- `lifecycle.activate`、`lifecycle.pause`、`lifecycle.resume`、`lifecycle.complete`、`lifecycle.archive`
- `exit.request`
- `initiative.decide`
- `event.run`
- `clarification.answer`、`clarification.keep_unknown`
- `negotiation.run`
- `rules.propose`
- `rule.approve`、`rule.reject`、`rule.edit`
- `reenact`
- `profile_candidate.review`

`view` 返回当前版本的公开房间状态、协议票数和只属于调用者的私人澄清与画像候选。每次成功命令生成一个事件和一个新状态版本；重放不新增事件。被拒绝的命令回滚，不保留部分写入。

## 演示

演示复用 v6 的许、陆公共插线板离线夹具：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\关系试衣间\v7\run_demo.py'
```

脚本先创建房间、由许和陆分别启动，再重建后端实例以验证服务重启恢复，之后完成双方参加决定、事件、三轮协商、规则起草、双方批准、重演、双方完成和归档。

当前结果：

- 生命周期 `archived`，最终版本 `r13`
- `13` 个持久化命令和事件、`14` 个状态版本
- 一条经双方确认的规则
- 完整性校验 `true`
- 跨服务实例读取、版本 `r0` 与确认规则版本 `r9` 历史快照可用
- 外部模型调用 `0`

产物：

- `artifacts/demo-v7.sqlite3`
- `artifacts/durable-demo-v7.json`
- `artifacts/durable-history-v7.json`
- `artifacts/durability-report-v7.json`

专项测试：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '.\原型\实验\关系试衣间\v7\tests' -p 'test_*.py' -v
```

当前结果：v7 `10/10`、v6 `11/11`、v5 `9/9`、v4 `13/13`、v38 `19/19`、主项目 `431/431`。v7 全部 Python 文件通过 `py_compile`；完整演示在禁止创建套接字的测试中通过。

## 文件

| 文件 | 职责 |
| --- | --- |
| `state_codec.py` | 显式序列化、恢复数据类、枚举、容器与房间可变状态 |
| `durable_backend.py` | SQLite 房间、能力、生命周期、并发、幂等、快照和完整性校验 |
| `development_fixture.py` | 登记 v6 许、陆公共插线板离线夹具和主动提议 |
| `demo_v7.py` | 重启恢复、完整协议、历史快照与三份公开报告 |
| `run_demo.py` | 演示入口薄包装 |
| `tests/test_durable_backend_v7.py` | 持久化与控制测试 |

## 仍未完成

- v7 是 SQLite 本机后端，不是远程数据库服务、正式账号认证、HTTPS 服务或可运维部署。没有登录、多机并发、备份策略、凭据轮换、通知、后台任务或用户管理。
- 所有参与者仍是明确标记的合成人物，房间仍是两位参与者。没有接入真实画像、经过验证的自然语言模型、真实模型协商质量、条款公平性或独立条款忠实度复核。
- 当前不提供数据库加密、密钥管理或防管理员篡改。能力凭据撤销只作用于之后的应用读取和写入，不会删除已经落盘的历史副本。
- 当前只实现大学宿舍。其他生活场景、现实承诺、自动发送、正式留出和阶段 D 均未启动。
