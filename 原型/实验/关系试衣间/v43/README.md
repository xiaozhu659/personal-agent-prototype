# 关系试衣间 v43：可操作的离线集成工作台

更新日期：2026-12-20

v43 把 v42 的统一离线链路做成一个可以直接点击操作的本机界面。它不修改 v42 产物，也不增加新的模型实验：页面第一次点击“开始离线模拟”时，在未加密的本机 SQLite 中生成并封存 v42 的三案；之后只重开、切换、查看和重演。

## 使用

Windows 可以直接双击 `start_workbench.cmd`。它会复用已运行的本机 v43 服务，或在 `8792` 至 `8801` 中选择首个空闲回环端口启动并打开页面；仓库内同时提供 `start_workbench.pyw`。本机桌面快捷方式指向同一个命令，不需要再打开 PowerShell。

也可以在本机运行：

```powershell
python -X utf8 '原型/实验/关系试衣间/v43/local_server.py'
```

然后打开 <http://127.0.0.1:8792>。默认数据库位于当前用户的 `%LOCALAPPDATA%\DormAgent\relationship-fitting-room-v43.sqlite3`，与 v42 开发归档分开。

页面上可以直接完成：

1. 第一次点击“开始离线模拟”，生成并保存 `V34LIFE-A/B/C`；
2. 在左侧切换三个案例，查看 `38` 个双通道时间线位置；
3. 点击任一时间线位置，展开行动、原因机器码、条款、边界、问题、主机标签、表达证据和来源摘要；
4. 点击“重演时间线”，按后端封存的只读顺序逐个高亮，不执行代理或模型；
5. 刷新或关闭后重新打开，归档和上次选择的案例仍在；
6. 点击“校验归档”，检查案例字节、审计事件与哈希链。

页面顶部、模拟面板和时间线详情都明确标注“离线确定性演示”“不是真实模型输出”和“离线脚本表达”。人物气泡与主机记录的边框、头像和标签分别呈现，页面不会把离线夹具描述为真实 Flash 结果。

## 运行时与边界

- `workbench_runtime.py` 只创建一个 v43 归档。空库首次启动才调用 `run_integrated_offline_pipeline()` 并 `save_run`；已有案例时直接恢复，不重复追加。
- `local_server.py` 只绑定 `127.0.0.1`，拒绝错误 Host、跨站 Origin、查询参数、非 JSON POST 与任何额外启动字段。唯一可写接口是空对象 `POST /api/start`。
- `/api/state` 只返回案例概况；`/api/cases/{id}` 读取已通过 v42 封存校验的案例；`/api/cases/{id}/replay` 返回只读重演清单；`/api/integrity` 检查归档。
- 默认关闭真实模型：健康检查固定报告 `external_model_calls=0`、`api_key_access=false`、`real_profile_access=false`、`network_access=false`、`real_model_output=false`。
- SQLite 是明文开发归档，不是账号系统、远程服务、加密数据库或生产运维方案。

## 验收

专项 `5/5`：首次生成、三案计数、刷新重开不重复追加、单案详情与只读重演、篡改检出、Host/Origin/字段边界和静态页离线标识。

真实 Chromium 验收在独立临时库完成。页面实际完成“空状态 → 开始模拟 → V34LIFE-A → 展开首个决定 → 切换 V34LIFE-B → 重演并停止 → 刷新恢复”。三档视口 `1440×1000`、`500×920`、`390×844` 均无横向溢出、越界事件或控件裁切，控制台、页面和网络运行错误均为 `0`。截图与浏览器报告位于仓库外，不包含在源码提交中。

复验命令：

```powershell
python -X utf8 -m unittest '原型/实验/关系试衣间/v43/tests/test_offline_workbench_v43.py' -v
node --check '原型/实验/关系试衣间/v43/web/app.js'
python -X utf8 '原型/实验/关系试衣间/v43/tests/browser_v43.py'
```

浏览器脚本需要当前 Python 安装 `websockets`，并使用本机 Chrome；它不读取真实画像、Key 或 DPAPI 证据。

## 仍未完成

v43 的默认三案仍是离线确定性夹具。v45 的 `V45LIVE-A` 可追加到同一个本机 SQLite，页面会按案例来源切换为“受控真实模型单案”或“注入运输演练”，不会继续用离线标签描述真实案例。真实调用仍由 v45 独立冻结、预算、精确授权和失败关闭把关；页面本身不启动模型或读取 Key。
