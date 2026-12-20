# 关系试衣间 v8：受控本机 HTTP API

更新日期：2026-12-19

v8 在全新隔离目录中把 v7 的 SQLite 持久化后端接到一个只监听 `127.0.0.1` 的受控 HTTP API。客户端不再需要把后端对象放进同一进程，但仍只能从本机回环地址调用；接口只负责鉴权、严格解析、错误映射和传输，所有房间生命周期、协商、并发、幂等和持久化规则继续由 v7 执行。

本轮仍是大学宿舍、两位合成参与者和确定性离线夹具。没有读取真实画像、私人答案、保存 Key 或正式留出，没有调用外部模型，费用增量 `¥0`。

## 启动

先把配置方凭据放进服务进程环境变量。该值至少 `32` 个字符，只用于新建房间和读取完整性报告，不写入数据库或演示产物。

```powershell
$env:DORMAGENT_V8_PROVISIONING_TOKEN = '<本地生成的至少 32 字符随机凭据>'
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\关系试衣间\v8\run_api.py' --port 8770
```

启动后健康检查为 `GET http://127.0.0.1:8770/v1/health`。服务拒绝绑定 `0.0.0.0`、局域网地址和 `localhost` 等其他绑定名。

## 鉴权与作用域

有两类本机 Bearer 凭据：

- **配置方凭据**：服务启动时由环境变量提供，只在创建房间和读取完整性报告时使用。它不是用户账号，也没有直接读取参与者私人房间的入口。
- **参与者能力凭据**：创建房间时一次性返回。调用者同时发送 `Authorization: Bearer <token>`、`X-Room-Id` 和 `X-Actor-Id`；v7 验证 token 哈希、房间和角色三者完全匹配。凭据错误、越权或撤销后统一返回 `403 capability_invalid`。

v7 数据库仍只保存参与者能力凭据的 SHA-256。创建响应会包含原始凭据，因此客户端应自行保管；当前没有重新签发、找回或轮换接口，凭据遗失后不能从数据库恢复。

## 接口

| 方法与路径 | 凭据 | 用途 |
| --- | --- | --- |
| `GET /v1/health` | 无 | 本机服务存活信息 |
| `POST /v1/rooms` | 配置方 | 用 `room_id`、`fixture_key` 创建合成房间并返回两位参与者能力 |
| `GET /v1/me` | 参与者 | 当前版本、协议状态和只属于该参与者的私人澄清/画像候选 |
| `GET /v1/history` | 参与者 | 当前房间的连续事件索引 |
| `GET /v1/snapshots/{revision}` | 参与者 | 读取指定历史版本的脱敏房间视图 |
| `POST /v1/commands` | 参与者 | 提交带 `command_id` 与 `expected_revision` 的协议命令 |
| `POST /v1/capability/revoke` | 参与者 | 撤销当前能力凭据；请求体必须为空对象 |
| `GET /v1/admin/rooms/{room_id}/integrity` | 配置方 | 检查状态版本、摘要、事件链和当前指针 |

命令请求体：

```json
{
  "command_id": "client-r003-xu-initiative",
  "expected_revision": 2,
  "action": "initiative.decide",
  "payload": {
    "initiative_id": "initiative-001",
    "decision": "accept"
  }
}
```

v8 不重新实现动作语义。`lifecycle.*`、`exit.request`、`initiative.decide`、`event.run`、`clarification.*`、`negotiation.run`、`rules.propose`、`rule.*`、`reenact` 和 `profile_candidate.review` 的字段及约束继续由 v7 决定。

## 传输与错误边界

- 请求体必须是 UTF-8 JSON 对象和 `application/json`，最大 `65,536` 字节；不接受查询参数、分块传输或未声明长度。
- 每个响应都关闭连接并返回 `no-store`、`nosniff`、`DENY` 和 CSP；不提供 CORS。`Host` 只接受当前端口的 `127.0.0.1` 或 `localhost`，带 `Origin` 时只接受同源回环页面。
- 旧版本写入返回 `412 stale_revision` 和当前版本；重复使用命令编号但改变参与者、动作或参数返回 `409 idempotency_conflict`；生命周期不允许返回 `409 lifecycle_conflict`。
- 无效动作或持久化层拒绝的参数通常返回 `400 request_rejected`；存储错误返回 `503 storage_unavailable`，未知内部错误只返回不含堆栈的 `500 internal_error`。
- 服务不记录请求体或 Authorization 值，不在控制台打印参与者凭据。

## 演示与测试

```powershell
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 '.\原型\实验\关系试衣间\v8\demo_v8.py'
& '.\原型\.venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s '.\原型\实验\关系试衣间\v8\tests' -p 'test_*.py' -v
```

演示只连接 `127.0.0.1`。它先创建许、陆公共插线板房间，通过 HTTP 完成双方启动；在 `r2` 停止服务，用同一数据库和原参与者能力重新启动；再用 HTTP 完成双方参加决定、事件、三轮协商、规则起草、双方批准、重演、双方完成和归档。

当前结果：

- `13` 个命令全部通过 HTTP 提交并持久化；
- 重启前 `r2`，最终 `r13`、生命周期 `archived`；
- `1` 条经双方确认的规则，`r9` 历史快照为 `confirmed`，`r0` 为无规则草稿；
- `14` 个状态版本、`13` 个事件，完整性校验 `true`；
- API 轨迹含 `14` 个请求（一次创建和十三个命令），不含凭据；外部模型调用 `0`。

产物：

- `artifacts/demo-v8.sqlite3`
- `artifacts/api-demo-v8.json`
- `artifacts/api-trace-v8.json`

当前回归：v8 `10/10`、v7 `10/10`、v6 `11/11`、v5 `9/9`、v4 `13/13`、v38 `19/19`、主项目 `431/431`；v8 Python 文件通过 `py_compile`。

## 文件

| 文件 | 职责 |
| --- | --- |
| `local_api.py` | 回环 HTTP 服务、两类 Bearer、严格请求解析、错误映射和安全响应 |
| `run_api.py` | 从环境变量读取配置方凭据并启动本机 API |
| `demo_v8.py` | 通过真实回环 HTTP 完成全流程、重启恢复并输出两份公开报告 |
| `tests/test_local_api_v8.py` | 鉴权、Host/Origin、请求边界、幂等、并发冲突、撤销、完整流程和重启集成测试 |

## 仍未完成

- HTTP 只用于本机回环，没有 TLS、远程监听、正式账号、密码找回、登录会话、权限管理或跨机访问。配置方凭据是本机实验配置，不是生产管理员系统。
- 没有能力轮换、重新签发、凭据恢复、限流、审计后台或数据库加密。API 层只增加控制端点，不会自动清理已经落盘的数据库历史。
- v3 工作台尚未改为调用 v8；当前 v3 仍是内存会话，v8 也没有页面。
- 没有接入真实模型、真实画像或新的外部调用授权。真实模型协商质量、条款公平、独立忠实度、通知、备份和生产运维仍未完成。
