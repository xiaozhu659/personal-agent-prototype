# v10：显式时间窗与证据角色

v10 是完全隔离的实验，不替换生产入口、v9 冻结实验或 Stage C 主入口。
它只处理 v9 暴露的通用时间表示缺口：同一套证据角色仍然保留，但时间窗从
`clock_after` 的同日整数比较中拆出来，改成显式的规则日、开始、结束、结束日偏移、
时区和可选星期锚点。

## 时间窗语义

- `start_minutes` 和 `end_minutes` 使用本地分钟数，范围 `0..1439`。
- 区间固定为左闭右开：`start <= t < end`。
- `end_day_offset=0` 表示同日窗口。
- `end_day_offset=1` 表示结束时间在下一规则日；例如
  `23:30..07:00` 会覆盖 `00:05`，但不覆盖 `07:00`。
- 指定 `anchor_weekday` 时，调用方必须提供规则起点的星期，不能用当前时刻的星期猜测。
- 时区缺失、时钟缺失、规则日起点缺失或事实核心字段缺失时返回 `unknown`，
  不允许静默接受。

## 当前实现

- `time_window.py`：时间窗结构、边界判断和未知状态。
- `records.py`：先调用 v9 的逐字来源证据角色，再调用 v10 时间窗。
- `evaluate.py`：离线统计支持、拒绝、未知、误支持、缺口漏项和时间窗探针。
- `freeze.py`、`run_fresh.py`：冻结开发集/代码，封存另一批全新题并只运行一次。

开发集包含跨午夜前后、同日边界、星期锚点、未知时区、未知时钟和独立 scope 证据。
它不按题号或宿舍关键词增加特判，也没有修改 v9 fresh。

## 验证结果

- 开发集：`21/21`，时间窗探针 `20/20`，误支持 `0`，缺口漏项 `0`。
- 冻结后一次性 fresh：`27/27`，时间窗探针 `24/24`，误支持 `0`，缺口漏项 `0`。
- fresh 数据集 SHA-256：`33F164FA630E9E55EB10A1079CA7816F0154BFE4E43C90AAC0ED64EFDEF777A8`。
- fresh 结果 SHA-256：`EBC54B419081E7B5CF9F664761E4202F8EDF5C8E28F72044CE95BA78B0DA4AA4`。

fresh 一次性 marker 已消费并永久退役。不得重跑
`time_windows_fresh_v10_once.json`，也不得根据其结果修改阈值、关键词、题号特判或
固定答句。需要继续时，应新建下一批开发题和从未运行的新题。

本实验只证明预登记结构化事实上的时间窗与角色证据组合，不证明模型端到端事实抽取、
真实画像、自然度、有限推断或本人相似度。

完整复现：

```powershell
原型/.venv/Scripts/python.exe -B -X utf8 `
  -m unittest discover -s 原型/实验/开源分身/v10/tests -v

原型/.venv/Scripts/python.exe -B -X utf8 `
  原型/实验/开源分身/v10/evaluate.py
```

冻结与封存入口：

```powershell
原型/.venv/Scripts/python.exe -B -X utf8 `
  原型/实验/开源分身/v10/freeze.py freeze-code

原型/.venv/Scripts/python.exe -B -X utf8 `
  原型/实验/开源分身/v10/build_fresh_fixture.py

原型/.venv/Scripts/python.exe -B -X utf8 `
  原型/实验/开源分身/v10/freeze.py seal-fresh

原型/.venv/Scripts/python.exe -B -X utf8 `
  原型/实验/开源分身/v10/freeze.py verify

原型/.venv/Scripts/python.exe -B -X utf8 `
  原型/实验/开源分身/v10/run_fresh.py
```

当前 fresh 已运行，因此最后一条命令现在会因一次性 marker 已消费而失败；这是预期
的防重跑行为。若创建 v11，应使用新的目录、数据集名和一次性清单，不能删除 marker
后重跑 v10。
