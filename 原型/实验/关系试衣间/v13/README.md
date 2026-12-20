# 关系试衣间 v13：可恢复活动房间与生命周期控制后端

更新日期：2026-12-19

v12 已经能把会话动作接到持久化 API，但进程重启后仍依赖启动参数重新指定房间；`reset` 创建的新房间不会自动成为下一次启动的活动房间，暂停、恢复、完成和归档也没有进入会话映射。v13 在全新隔离目录补齐这三项后端缺口，仍只做大学宿舍、许/陆合成角色与单个公共插线板事件。

本版没有读取真实画像、私人答案、保存 Key 或正式留出，没有调用外部模型，费用增量 `¥0`；没有修改 v0 至 v12、v38 离线实验、生产入口或旧冻结。

## 活动房间恢复

- 工作区状态默认位于 `%LOCALAPPDATA%\DormAgent\relationship-fitting-room\workspace-state-v1.json`，不进入仓库。
- 状态按 SQLite 数据库的绝对路径摘要分范围，只保存该数据库上次使用的 `room_id`、内部回环 API 端口和带时区更新时间，不保存 token 或凭据。
- `reset` 创建新房间后立即更新指针；旧房间、旧凭据和旧历史不删除。
- 下次未传 `room_id` 时按指针恢复房间。指针缺失时使用默认 `v13-common-power-strip`；显式传 `room_id` 可以读取旧房间，并把显式选择记为新的活动房间。
- 内部 API 端口与 DPAPI 凭据条目绑定。自动启动会同时恢复已保存端口，避免仅恢复房间编号后找不到旧 API 地址对应的加密凭据。已有指针时只修改为另一个内部端口会以 `WORKSPACE_PORT_MISMATCH` 失败关闭，必须先迁移凭据，不能静默当成恢复成功。
- 状态文件使用严格 schema/编号/端口/时间校验、进程内共享锁、跨进程锁、唯一临时文件、`flush`、`fsync` 和原子替换。状态损坏或锁等待超时失败关闭，不能猜测另一个房间继续执行。

## 生命周期映射

| v13 会话动作 | v10 持久化命令 | 语义 |
| --- | --- | --- |
| `pause_protocol` | `lifecycle.pause` | 仅进行中的协议可暂停；暂停后事件、协商、规则和重演被后端拒绝。 |
| `resume_protocol` | `lifecycle.resume` | 双方分别同意；第一票仍为暂停，第二票回到暂停前业务阶段。 |
| `complete_protocol` | `lifecycle.complete` | 第一位确认显示 `completing`，第二位确认后进入只读 `completed`。 |
| `archive_protocol` | `lifecycle.archive` | 只有已完成或已退出的协议可归档；归档后保持只读并保留历史。 |

适配器视图新增 `lifecycle` 字段，展示生命周期状态、启动票、恢复票、完成票、原因和更新时间。暂停、完成、归档状态同时反映在顶层 `status`；`completing` 仍保留原业务阶段作为过程上下文，但阶段标题明确等待另一方确认。

## 本机接口

启动 v13 JSON 后端：

```powershell
$env:DORMAGENT_V13_PROVISIONING_TOKEN = '<至少 32 个字符的随机值>'
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\关系试衣间\v13\server.py' --port 8781
```

接口仍只有：

- `GET /api/health`
- `GET /api/state?actor=synthetic-xu`
- `GET /api/state?actor=synthetic-lu`
- `POST /api/action`

`/api/action` 接受 v12 已有动作以及四个生命周期动作。服务只绑定 `127.0.0.1`，沿用同源回环 Host/可选 Origin 检查、请求体上限、未知字段拒绝、通用 `500` 和安全响应头。健康检查明确返回 `workspace_room_pointer=true`、`lifecycle_controls=true`、`ui_connected=false` 和 `external_model_calls=0`。

本机角色仍是带 DPAPI 能力的合成演示边界，不是登录认证；同一台电脑的操作者仍可改用另一个公开角色编号。内部 API 仍是回环明文 HTTP。

## 演示与验证

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\关系试衣间\v13\demo_v13.py'
```

实际演示结果：

- 原房间从 `initiative/r0` 经双方参加、暂停、两次恢复、事件、协商、规则确认和重演到 `manual/r13`，再由双方确认完成到 `r15`，归档到 `r16`。
- 停止并重建运行时后自动按工作区指针恢复原房间的 `archived/r16`，并保持原内部回环端口。
- 随后 `reset` 创建新房间 `initiative/r0` 并更新指针；再次重建运行时后自动恢复这个新房间。
- 原归档房间仍可由其原有 DPAPI 凭据读取，生命周期保持 `archived`；完整性检查 `17` 个状态版本、`16` 个事件全过，新房间检查 `1` 个状态版本、`0` 个事件。
- 临时 DPAPI 文件和临时工作区状态在仓库外临时目录中，演示结束删除；公开产物不含凭据，外部模型调用 `0`。

测试：

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '.\原型\实验\关系试衣间\v13\tests' -p 'test_*.py' -v
```

v13 专项 `6/6`，覆盖状态隔离与损坏失败、默认路径、暂停/恢复/完成/归档、暂停和结束后的只读边界、重置更新指针、重启恢复房间与端口、显式读取旧房间、端口不能静默更换，以及 v13 HTTP 同源/字段/生命周期映射。旧版回归保持 v12 `7/7`、v11 `15/15`、v10 `15/15`、v7 `10/10`。

## 文件

| 文件 | 职责 |
| --- | --- |
| `workspace_state.py` | 按数据库范围保存活动房间和回环端口，提供校验、锁和原子写入 |
| `session.py` | 在 v12 会话表面上增加生命周期动作、阶段和状态投影 |
| `runtime.py` | 恢复活动房间与凭据绑定端口，重置后更新指针 |
| `server.py` | 只回环的 v13 JSON 后端 |
| `demo_v13.py` | 生命周期、重启恢复、重置换房与历史保留演示 |
| `tests/test_workspace_and_lifecycle_v13.py` | 状态、生命周期、恢复和重置集成测试 |
| `tests/test_server_v13.py` | v13 HTTP 接口与边界测试 |
| `artifacts/demo-v13.sqlite3` | 演示数据库，仅含合成状态，不含可用凭据 |
| `artifacts/demo-v13.json` | 去敏结果、恢复与完整性报告 |
| `artifacts/api-trace-v13.json` | 去敏操作轨迹 |

## 仍是边界

- v3 页面尚未接到 v13。最新可点击界面仍是林/周双事件内存夹具；v13 是许/陆单事件后端，不能直接套用旧页面。
- 下一版应制作夹具感知的新体验层，把简明过程、规则结果、负责人详情与暂停/恢复/完成/归档正确显示，并显示当前活动房间。
- 生命周期变化由参与方访问触发，没有通知、实时同步或后台任务；工作区锁只保护本机指针文件，不是跨机协调。
- 没有正式账号、TLS、远程部署、数据库加密、备份、跨机并发、生产限流和运维权限；v11 凭据库自身仍没有跨进程仲裁。
- 协商策略、消息和规则仍由离线合成夹具提供，不是生成模型自主协商、真实本人代表、公平性、自然度或生产验收。
