# 阶段 P 画像覆盖报告

统计基准为 P4 回传库 `画像/备份/画像库-P4回传.sqlite3`，与 v1 关联的 SHA-256 为 `eaef7bf265e545026eab31895de90427a362415c06960f4f0d335c45feb00e43`。

## 九个宿舍主题

统计单位为当前库内的一条画像记录。来源类型为「访谈」且来源引用有效时，去掉分条序号，D01–D30 按 A2 主题表归类，B01–B40 汇入基础画像。其余条目计入未归类。

| 主题 | 用户确认 | 模型推断 | 尚未知晓 | 合计 |
| --- | ---: | ---: | ---: | ---: |
| 作息 | 9 | 0 | 0 | 9 |
| 卫生 | 6 | 0 | 0 | 6 |
| 噪音 | 8 | 0 | 0 | 8 |
| 共用空间 | 10 | 0 | 0 | 10 |
| 物品 | 6 | 0 | 0 | 6 |
| 费用 | 8 | 0 | 0 | 8 |
| 冲突沟通 | 10 | 0 | 0 | 10 |
| 个人边界 | 4 | 0 | 0 | 4 |
| 相处期待 | 9 | 0 | 0 | 9 |
| 九个宿舍主题小计 | 70 | 0 | 0 | 70 |
| 基础画像小计 | 110 | 0 | 0 | 110 |
| 未归类小计 | 0 | 0 | 0 | 0 |
| 合计 | 180 | 0 | 0 | 180 |

## 六个画像类别

统计单位为当前库内的一条画像记录，按库内类别字段计数。

| 类别 | 用户确认 | 模型推断 | 尚未知晓 | 合计 |
| --- | ---: | ---: | ---: | ---: |
| 事实 | 18 | 0 | 0 | 18 |
| 偏好 | 31 | 0 | 0 | 31 |
| 价值观 | 31 | 0 | 0 | 31 |
| 边界 | 32 | 0 | 0 | 32 |
| 典型选择 | 59 | 0 | 0 | 59 |
| 表达示例 | 9 | 0 | 0 | 9 |
| 合计 | 180 | 0 | 0 | 180 |

## 总状态

统计单位为当前库内的一条画像记录，按库内状态字段计数。九个宿舍主题 70 条、基础画像 110 条和未归类 0 条，共 180 条，与类别合计及总状态逐列一致。

| 统计对象 | 用户确认 | 模型推断 | 尚未知晓 | 合计 |
| --- | ---: | ---: | ---: | ---: |
| 现存条目 | 180 | 0 | 0 | 180 |

历史另计，单位为一次动作。创建 180 次，修改 32 次，删除 2 次，确认 182 次，共 396 次。确认历史涉及 180 条现存画像。历史计数的复算命令见交付说明第 4 项。[交付说明](阶段P-交付说明.md)

## 补访建议

零条目的宿舍主题为 0 个。建议优先核对「个人边界」主题还有哪些需要补充的适用范围（**补访用**）。该主题有 4 条，在九个主题中条目数最少。是否补访由被测队员根据覆盖需求决定。

## 可复算命令

在项目根目录运行以下 PowerShell 命令，按同一 SHA-256 的 v1 只读复算。末行应显示 `三表逐状态核对=一致`。如要复算 P4 回传库，将最后一个参数换为 `画像/备份/画像库-P4回传.sqlite3`。

```powershell
@'
from collections import Counter
from contextlib import closing
from pathlib import Path
import re
import sqlite3
import sys

topics = ("作息", "卫生", "噪音", "共用空间", "物品", "费用", "冲突沟通", "个人边界", "相处期待")
categories = ("事实", "偏好", "价值观", "边界", "典型选择", "表达示例")
statuses = ("用户确认", "模型推断", "尚未知晓")
basic = {f"B{n:02d}" for n in range(1, 41)}
dorm = {f"D{n:02d}" for n in range(1, 31)}
a2 = Path("设计/访谈题集.md").read_text(encoding="utf-8-sig")
rows = re.findall(r"(?m)^\|\s*([BD][0-9]{2})\s*\|\s*([^|\r\n]+?)\s*\|", a2)
if len(rows) != 70 or {ref for ref, _ in rows} != basic | dorm:
    raise SystemExit("A2 题号核对失败")
topic_by_ref = {ref: label for ref, label in rows if ref in dorm}
if set(topic_by_ref.values()) != set(topics):
    raise SystemExit("A2 主题核对失败")

topic_counts = {name: Counter() for name in (*topics, "基础画像", "未归类")}
category_counts = {name: Counter() for name in categories}
state_counts = Counter()
unexpected = 0
data = Path(sys.argv[1]).resolve()
if any(Path(str(data) + ext).exists() for ext in ("-wal", "-shm", "-journal")):
    raise SystemExit("检测到 SQLite 伴随文件")
with closing(sqlite3.connect(data.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
    for status, category, source_type, source_ref in db.execute(
        "SELECT status, category, source_type, source_ref FROM entries"
    ):
        if status not in statuses or category not in categories:
            unexpected += 1
            continue
        ref = re.fullmatch(r"([BD][0-9]{2})(?:-[1-9][0-9]*)?", source_ref or "")
        question = ref[1] if source_type == "访谈" and ref else ""
        topic = "基础画像" if question in basic else topic_by_ref.get(question, "未归类")
        topic_counts[topic][status] += 1
        category_counts[category][status] += 1
        state_counts[status] += 1
if unexpected:
    raise SystemExit(f"非预期状态或类别条目={unexpected}")

def subtotal(counts, names):
    return Counter({status: sum(counts[name][status] for name in names) for status in statuses})

topic_subtotal = subtotal(topic_counts, topics)
if subtotal(topic_counts, topic_counts) != state_counts or subtotal(category_counts, categories) != state_counts:
    raise SystemExit("分类合计与总状态不一致")

def table(label, rows):
    print(f"| {label} | " + " | ".join(statuses) + " | 合计 |")
    print("| --- | ---: | ---: | ---: | ---: |")
    for name, counts in rows:
        numbers = [counts[status] for status in statuses]
        print(f"| {name} | " + " | ".join(map(str, [*numbers, sum(numbers)])) + " |")

table("主题", [(name, topic_counts[name]) for name in topics] + [
    ("九个宿舍主题小计", topic_subtotal), ("基础画像小计", topic_counts["基础画像"]),
    ("未归类小计", topic_counts["未归类"]), ("合计", state_counts),
])
print()
table("类别", list(category_counts.items()) + [("合计", state_counts)])
print()
table("统计对象", [("现存条目", state_counts)])
print("三表逐状态核对=一致")
'@ | & '.\原型\.venv\Scripts\python.exe' -B -X utf8 - '画像/画像库-v1.sqlite3'
```
