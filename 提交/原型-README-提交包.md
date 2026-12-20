# DormAgent 原型：提交包说明

本目录是“关系试衣间”的当前可运行原型。当前只验证大学宿舍分配场景中的单个人 Agent，
不是已经完成的多 Agent 关系模拟产品。

## 当前状态

- 生产原型测试：`349/349`
- 默认外部模型：`deepseek-flash`
- v19 fresh 对照模型：`deepseek-v4-pro`
- 当前隔离实验：v16、v17、v18、v19
- v19 fresh 已完成一次性复验并永久退役
- 真实画像留出评测尚未运行

## 主要入口

- `app.py`：桌面端画像、检索、依据和变更提议界面。
- `run_stage_c.py`：阶段 C 本地预检和受控外部调用入口。
- `run_real_profile_pilot.py`：真实画像定性小样入口，默认不联网。
- `storage.py`：画像、历史、提议和许可状态存储。
- `retrieval.py`、`retrieval_judge.py`：本地 Qwen3 召回与支持性重排。
- `model_rules.py`：回答结构、隐私、承诺、认识状态和确定性校验。
- `deepseek_client.py`：外部模型客户端、预算台账和请求边界。
- `实验/开源分身/v19/`：本月全证据链语义集成与一次性 fresh 复验。

## 当前实验链路

```text
场景题面
  -> 本地 Qwen3 Embedding 召回
  -> Qwen3 Reranker 支持性重排
  -> 场景事实与事件生命周期归一化
  -> 小批次逐字段严格语义判断
  -> 确定性条件层
  -> 逐条证据核验
  -> SUPPORTED / CONTRADICTED / INSUFFICIENT
```

v19 的 fresh 只证明这套封存组合在完整合成画像和合成宿舍夹具上通过，不证明真实画像、
自然语言表达、有限推断、本人认可度或多 Agent 交流已经通过。

## 安装

要求 Python 3.12。

```powershell
python -m venv .venv
& '.\.venv\Scripts\python.exe' -m pip install -r requirements-embedding.txt
& '.\.venv\Scripts\python.exe' download_qwen3_embedding.py
& '.\.venv\Scripts\python.exe' download_qwen3_reranker.py
```

模型默认保存在本机：

- `%LOCALAPPDATA%\DormAgent\models\Qwen3-Embedding-0.6B`
- `%LOCALAPPDATA%\DormAgent\models\Qwen3-Reranker-0.6B`

模型权重不随提交包分发。缺失模型、依赖或本地推理失败时，生产检索会明确报错并停止，
不会静默降级成关键词检索。

## 常用命令

运行生产测试：

```powershell
& '.\.venv\Scripts\python.exe' -B -X utf8 `
  -m unittest discover -s tests -q
```

打开桌面原型：

```powershell
& '.\.venv\Scripts\python.exe' -B -X utf8 app.py --db ':memory:'
```

运行不读取真实画像、不联网的本地预检：

```powershell
& '.\.venv\Scripts\python.exe' -B -X utf8 run_stage_c.py --preflight
```

运行 v19 隔离测试：

```powershell
& '.\.venv\Scripts\python.exe' -B -X utf8 `
  -m unittest discover -s '实验\开源分身\v19\tests' -q
```

运行 v19 dry-run：

```powershell
& '.\.venv\Scripts\python.exe' -B -X utf8 `
  '实验\开源分身\v19\run_dev.py'
```

## 当前提交包中的实验范围

- `v8/`、`v8b/`、`v9/`、`v10/`、`v11/`：v19 冻结校验依赖。
- `v15/`：完整合成画像、归因题集和已保存的 V4 Pro 归因产物。
- `v16/`：事实生命周期、时间有效性和逐条证据契约。
- `v17/`：小批次严格语义判断。
- `v18/`：严格语义与完整条件链接线。
- `v19/`：当前全证据链语义集成和一次性 fresh 复验。

已退役的 v5-v7 历史题集、v8c/v12-v14 旧开发入口和 80 余份历史交付说明没有进入本次
提交包。v15 只保留 v19 所需的合成画像、归因题集、说明和已保存产物，不保留其旧版运行
入口。

## 安全边界

- 默认不调用外部模型。
- live 入口必须显式确认，并先显示模型、预算和数据处理摘要。
- 已消费的 fresh marker 不得删除后重跑。
- 不针对已退役题补题号、关键词、阈值或固定答句。
- API Key 不进入命令参数、项目文件、报告、日志或聊天。
- 提交包不包含本机数据库、凭据、缓存和运行日志。
