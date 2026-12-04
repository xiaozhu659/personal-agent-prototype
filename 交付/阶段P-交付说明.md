# 阶段 P 交付说明

日期为 2026-11-30。P5 与 P6 已完成，冻结 v1 的 SHA-256 为 `eaef7bf265e545026eab31895de90427a362415c06960f4f0d335c45feb00e43`。交付待项目负责人安排复验。

## 1. 完成了什么

- P5 按 A2 的九个宿舍主题和库内六个画像类别完成覆盖统计。180 条现存记录均为「用户确认」，其中宿舍主题 70 条、基础画像 110 条、未归类 0 条。九个宿舍主题均有记录。见[画像覆盖报告](阶段P-画像覆盖报告.md)。
- P6 将已通过 P4 复验的回传库逐字节复制为 `画像/画像库-v1.sqlite3`，设置只读属性。两个文件均为 516096 字节，散列一致。冻结时间为 `2026-11-30T22:48:20+08:00`。见[画像冻结记录](阶段P-画像冻结记录-v1.md)。

## 2. 没做、没做完、与大纲不一致的地方

P5、P6 无偏差。阶段 C 待另行开工，画像纠正留待阶段 D 由被测队员逐条批准。

## 3. 需要用户决定的事项

| 待处理事项 | 可选安排与建议 |
| --- | --- |
| 外部服务和数据范围 | 可保持关闭，或在后续明确服务、用途和允许发送的数据范围。建议在具体授权明确前维持关闭。 |
| 预算 | 可继续待定，或在服务与用量明确后确定上限。建议届时再按用量核算。 |
| Z-01、Z-02 | 继续按原验收记录待处理。建议沿用既有要求处理并复核后，再决定阶段 C 开工。 |
| 留出安排 | 题量、被测队员的作答时间和开工安排待后续决定。建议阶段 P 复验后单独确认。 |

## 4. 运行与复现

运行环境为 Windows PowerShell 7.6.9、项目虚拟环境 Python 3.12.10 和 SQLite 3.49.1。命令在项目根目录执行。

### 输入散列、大小和伴随文件

```powershell
$ErrorActionPreference = 'Stop'
$p4Source = '画像/备份/画像库-P4回传.sqlite3'
$p4Expected = 'eaef7bf265e545026eab31895de90427a362415c06960f4f0d335c45feb00e43'
$p4Hash = (Get-FileHash -LiteralPath $p4Source -Algorithm SHA256).Hash.ToLowerInvariant()
$p4Bytes = (Get-Item -LiteralPath $p4Source).Length
"input=${p4Source}"
"bytes=${p4Bytes}"
"sha256=${p4Hash}"
$p4Sidecars = @('-wal', '-shm', '-journal' | Where-Object { Test-Path -LiteralPath ($p4Source + $_) })
"sidecars=$($p4Sidecars.Count)"
if ($p4Sidecars.Count -gt 0) { $p4Sidecars | ForEach-Object { "sidecar=$p4Source$_" } }
if ($p4Hash -ne $p4Expected -or $p4Bytes -ne 516096 -or $p4Sidecars.Count -ne 0) { exit 1 }
```

实际输出如下。

```text
input=画像/备份/画像库-P4回传.sqlite3
bytes=516096
sha256=eaef7bf265e545026eab31895de90427a362415c06960f4f0d335c45feb00e43
sidecars=0
```

### 输入只读核对

数据库使用 `mode=ro` 打开，并在确认无伴随文件后使用 `immutable=1`。核对读取状态、历史及外部开关等元数据。命令如下。

```powershell
$PSVersionTable.PSVersion.ToString()
@'
from contextlib import closing
from pathlib import Path
import sqlite3
import sys

p4 = Path("画像/备份/画像库-P4回传.sqlite3").resolve()
sidecars = sum(Path(str(p4) + suffix).exists() for suffix in ("-wal", "-shm", "-journal"))
if sidecars:
    print(f"sidecars={sidecars}")
    raise SystemExit(1)

print(f"Python={sys.version.split()[0]} SQLite={sqlite3.sqlite_version}")
checks = []
with closing(sqlite3.connect(p4.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
    integrity = db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    print("integrity_check=" + ("ok" if integrity else "未通过"))
    if not integrity:
        raise SystemExit(1)
    def count(sql, args=()):
        return db.execute(sql, args).fetchone()[0]

    checks.extend([
        ("foreign_key_errors", len(db.execute("PRAGMA foreign_key_check").fetchall()), 0),
        ("entries", count("SELECT COUNT(*) FROM entries"), 180),
    ])
    for status, expected in (("用户确认", 180), ("模型推断", 0), ("尚未知晓", 0)):
        checks.append((status, count("SELECT COUNT(*) FROM entries WHERE status=?", (status,)), expected))
    checks.append(("有本人确认历史的现存条目", count("""
        SELECT COUNT(*) FROM entries AS e WHERE EXISTS (
            SELECT 1 FROM history AS h WHERE h.entry_id=e.id
            AND h.action='user_confirmed' AND h.actor='被测用户'
        )
    """), 180))
    checks.append(("有创建历史的现存条目", count("""
        SELECT COUNT(*) FROM entries AS e WHERE EXISTS (
            SELECT 1 FROM history AS h WHERE h.entry_id=e.id AND h.action='created'
        )
    """), 180))
    checks.append(("确认事件涉及的条目", count(
        "SELECT COUNT(DISTINCT entry_id) FROM history WHERE action='user_confirmed'"), 180))
    checks.append(("history", count("SELECT COUNT(*) FROM history"), 396))
    for action, expected in (("created", 180), ("updated", 32), ("deleted", 2), ("user_confirmed", 182)):
        checks.append((action, count("SELECT COUNT(*) FROM history WHERE action=?", (action,)), expected))
        if action != "created":
            checks.append((f"{action}/被测用户", count(
                "SELECT COUNT(*) FROM history WHERE action=? AND actor='被测用户'", (action,)), expected))
    checks.append(("对应已移除条目的删除事件", count("""
        SELECT COUNT(DISTINCT h.entry_id) FROM history AS h
        WHERE h.action='deleted' AND NOT EXISTS (SELECT 1 FROM entries AS e WHERE e.id=h.entry_id)
    """), 2))
    checks.append(("proposals", count("SELECT COUNT(*) FROM proposals"), 0))
    for key in ("external_enabled", "point_1", "point_4", "point_5"):
        row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        value = row[0] if row and row[0] in ("0", "1") else ("缺失" if row is None else "非预期值")
        checks.append((key, value, "0"))

for label, observed, expected in checks:
    suffix = "" if observed == expected else f"（预期 {expected}）"
    print(f"{label}={observed}{suffix}")
raise SystemExit(0 if all(observed == expected for _, observed, expected in checks) else 1)
'@ | & '.\原型\.venv\Scripts\python.exe' -B -X utf8 -
```

实际输出如下。

```text
7.6.9
Python=3.12.10 SQLite=3.49.1
integrity_check=ok
foreign_key_errors=0
entries=180
用户确认=180
模型推断=0
尚未知晓=0
有本人确认历史的现存条目=180
有创建历史的现存条目=180
确认事件涉及的条目=180
history=396
created=180
updated=32
updated/被测用户=32
deleted=2
deleted/被测用户=2
user_confirmed=182
user_confirmed/被测用户=182
对应已移除条目的删除事件=2
proposals=0
external_enabled=0
point_1=0
point_4=0
point_5=0
```

### 覆盖和冻结核对

P5 的复算命令见[覆盖报告](阶段P-画像覆盖报告.md)。本轮分别以回传库和 v1 为参数运行，两次输出相同。实际输出末四行如下。

```text
| 统计对象 | 用户确认 | 模型推断 | 尚未知晓 | 合计 |
| --- | ---: | ---: | ---: | ---: |
| 现存条目 | 180 | 0 | 0 | 180 |
三表逐状态核对=一致
```

P6 首次冻结命令及其实际输出见[画像冻结记录](阶段P-画像冻结记录-v1.md)。完成后，用以下 PowerShell 命令独立核对两个文件。

```powershell
$ErrorActionPreference = 'Stop'
foreach ($path in @('画像/备份/画像库-P4回传.sqlite3', '画像/画像库-v1.sqlite3')) {
    $file = Get-Item -LiteralPath $path
    $hash = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
    $sidecars = @('-wal', '-shm', '-journal' | Where-Object { Test-Path -LiteralPath ($path + $_) })
    "$path bytes=$($file.Length) sha256=$hash sidecars=$($sidecars.Count)"
    if ($path -eq '画像/画像库-v1.sqlite3') { "v1_readonly=$($file.IsReadOnly)" }
}
```

实际输出如下。

```text
画像/备份/画像库-P4回传.sqlite3 bytes=516096 sha256=eaef7bf265e545026eab31895de90427a362415c06960f4f0d335c45feb00e43 sidecars=0
画像/画像库-v1.sqlite3 bytes=516096 sha256=eaef7bf265e545026eab31895de90427a362415c06960f4f0d335c45feb00e43 sidecars=0
v1_readonly=True
```

## 5. 外部调用清单

无。回传库的总开关与点 1、4、5 均为 `0`，v1 与回传库的 SHA-256 一致。

## 6. 第三方依赖与许可证

本轮使用现有运行环境，无新增第三方包、模型或数据集。下列链接为上游许可资料，本轮未联网复核。

| 工具 | 实测版本 | 许可证 | 来源 |
| --- | --- | --- | --- |
| PowerShell | 7.6.9 | MIT | [PowerShell 许可](https://github.com/PowerShell/PowerShell/blob/master/LICENSE.txt) |
| Python 及标准库 | 3.12.10 | PSF License | [Python 许可](https://docs.python.org/3.12/license.html) |
| SQLite（随 `sqlite3` 使用） | 3.49.1 | 公有领域 | [SQLite 版权说明](https://www.sqlite.org/copyright.html) |

## 7. 七条硬规则自查表

| 硬规则 | 自查 | 证据 |
| --- | --- | --- |
| 1. 未决事项不当定案 | 符合 | 外部服务、数据范围与预算保持待处理，见第 3 项。 |
| 2. 留出测试隔离 | 符合 | 本轮无 `留出/` 或 `评测/` 的读取和写入操作。复算只依赖 A2 编号、主题及已核验画像库的元数据。 |
| 3. 画像每条记录带状态 | 符合 | 第 4 项核对 180 条「用户确认」均有本人确认历史。v1 与 P4 回传库散列一致。 |
| 4. Agent 行为规则 | 不适用 | 本轮工作为画像覆盖统计与冻结。 |
| 5. 隐私 | 符合 | 查询限于所需元数据，文档与输出只记录校验结果、固定标签、模板主题、汇总数字和路径。外部调用见第 5 项。 |
| 6. 第三方代码与数据许可证 | 符合 | 运行工具与许可资料见第 6 项，本轮无第三方代码、模型或数据集复用。 |
| 7. 评测按维度与场景报告 | 不适用 | 阶段 C 待另行开工，本轮结论限于条目覆盖。 |

## 8. 已知问题与风险

被测队员的实际操作和逐条阅读过程、此前的外发情况沿用 P4 复验的未能验证范围。此次核对只验证库内元数据及快照文件的完整性。Z-01、Z-02 与留出安排仍待处理。
