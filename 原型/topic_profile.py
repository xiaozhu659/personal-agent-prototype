"""Read-only topic index over the local dorm profile database.

Topic membership comes from the source questionnaire section, never from
keyword matching on entry text. The index helps choose which theme to ask
about; support for an individual answer still requires evidence verification.
"""

from __future__ import annotations

import argparse
from collections import Counter
from contextlib import ExitStack, closing
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys

from profile_fields import Entry


@dataclass(frozen=True)
class ThemeDefinition:
    id: str
    name: str
    description: str
    question_angles: tuple[str, ...]


@dataclass(frozen=True)
class ThemeAssignment:
    primary: str
    secondary: tuple[str, ...] = ()


THEMES: tuple[ThemeDefinition, ...] = (
    ThemeDefinition(
        "T01",
        "作息与时间",
        "起床、午休、熄灯、入睡、课程与临时时间安排，以及早八、晚归和紧急情况下的调整。",
        (
            "近期起床、午休、熄灯和入睡的大致时间",
            "有早八与没有早八等不同条件下的时间差异",
            "临时变化时是否提前告知，以及接受的通知方式",
            "什么情况下会优先按自己的节奏",
        ),
    ),
    ThemeDefinition(
        "T02",
        "声音、光线与空气",
        "对安静、较暗、通风和温度的需要，对外放、通话、灯光等的可接受范围及受影响时的做法。",
        (
            "休息或专注时最需要的环境",
            "哪些声音、灯光或温度做法可以接受，哪些需要调整",
            "什么时候会自己解决，什么时候会向室友提出",
            "影响持续、对方不听或自己无法接受时会怎样升级处理",
        ),
    ),
    ThemeDefinition(
        "T03",
        "清洁与共用区域",
        "个人和共用区域的清洁频率、值日分工、责任归属、替班补位和卫生底线。",
        (
            "通常多久处理一次，哪些区域最常使用",
            "共用区域如何分工，轮值内容是否相同",
            "对方忘记、很忙或长期不做时会提醒、补位还是升级处理",
            "最低可接受状态和明确不能接受的做法",
        ),
    ),
    ThemeDefinition(
        "T04",
        "物品与空间",
        "桌面、床铺、衣物和共用物品的借用、归还、移动、损坏，以及共用收纳和空间调整。",
        (
            "哪些物品可以共用，哪些属于不外借的私人物品",
            "借用前是否要先问，紧急情况下能否先用后告知",
            "如何判断信誉、拒绝请求和提醒归还",
            "共用空间不足或需要调整时会考虑什么",
        ),
    ),
    ThemeDefinition(
        "T05",
        "费用与共同购买",
        "共同购买、AA分摊、用途告知、明细核对、垫付结清及金额或用途变化。",
        (
            "愿意参与哪些共同开销，哪些用途需要由本人决定",
            "购买前怎样征求意见，分摊和核对需要哪些信息",
            "更在意省钱、方便还是公平，条件不同会怎样变化",
            "金额变化、用途变化或紧急情况下会如何重新考虑",
        ),
    ),
    ThemeDefinition(
        "T06",
        "隐私、访客与个人边界",
        "访客、私人空间、休息时间、私人信息、转述边界、个人决定权和安全优先事项。",
        (
            "访客通常何时来、待多久，哪些情况可以接受",
            "自己休息或需要安静时，对来访会怎样处理",
            "哪些私人空间、时间和信息不能默认分享或转述",
            "涉及安全、隐私或个人决定时哪些事项不能退让",
        ),
    ),
    ThemeDefinition(
        "T07",
        "沟通与冲突",
        "第一次提出、私下或公开沟通、语气、反复出现的问题、升级处理、第三方介入和表达样例。",
        (
            "遇到宿舍问题时先观察、私下说还是直接说",
            "直接说清与维持气氛冲突时会怎样选择",
            "哪些说法不能接受，问题反复或对方不听时怎么办",
            "提出请求、拒绝、提醒和缓和气氛时可能怎样表达",
        ),
    ),
    ThemeDefinition(
        "T08",
        "互助与应急",
        "打饭、拿快递等日常互助，时间精力与责任限制，哪些事不帮，以及紧急求助和求助表达。",
        (
            "过去实际帮过或接受过哪些帮助",
            "帮助别人与自己的时间、精力或责任冲突时怎样取舍",
            "哪些小事可以主动帮，哪些请求会拒绝",
            "急需帮助、安全事件或自己需要帮助时会怎样表达和处理",
        ),
    ),
    ThemeDefinition(
        "T09",
        "相处期待与共同活动",
        "室友关系距离、共同活动频率、独立安排、协作分工、公平感和长期约定的维持。",
        (
            "希望与室友保持怎样的熟悉程度和日常互动",
            "共同吃饭、游戏等活动希望多频繁，何时更想各自安排",
            "共同做事时怎样分工、比较方案和处理公平问题",
            "什么条件下愿意调整或重新商量一项共同安排",
        ),
    ),
)

THEME_BY_ID = {theme.id: theme for theme in THEMES}
STATUSES = ("用户确认", "模型推断", "尚未知晓")


# Each value is (primary theme, supporting themes).
LEGACY_B_ASSIGNMENTS: dict[str, ThemeAssignment] = {
    "B01": ThemeAssignment("T01"),
    "B02": ThemeAssignment("T07", ("T06",)),
    "B03": ThemeAssignment("T07"),
    "B04": ThemeAssignment("T07", ("T09",)),
    "B05": ThemeAssignment("T09", ("T07",)),
    "B06": ThemeAssignment("T06", ("T07",)),
    "B07": ThemeAssignment("T07", ("T06",)),
    "B08": ThemeAssignment("T01", ("T07",)),
    "B09": ThemeAssignment("T06", ("T05", "T07")),
    "B10": ThemeAssignment("T07", ("T01",)),
    "B11": ThemeAssignment("T08", ("T09",)),
    "B12": ThemeAssignment("T09"),
    "B13": ThemeAssignment("T07", ("T01",)),
    "B14": ThemeAssignment("T01", ("T07",)),
    "B15": ThemeAssignment("T09"),
    "B16": ThemeAssignment("T07"),
    "B17": ThemeAssignment("T08"),
    "B18": ThemeAssignment("T06", ("T07",)),
    "B19": ThemeAssignment("T07"),
    "B20": ThemeAssignment("T07", ("T09",)),
    "B21": ThemeAssignment("T07", ("T09",)),
    "B22": ThemeAssignment("T07", ("T06",)),
    "B23": ThemeAssignment("T07"),
    "B24": ThemeAssignment("T07"),
    "B25": ThemeAssignment("T07"),
    "B26": ThemeAssignment("T08", ("T07",)),
    "B27": ThemeAssignment("T06"),
    "B28": ThemeAssignment("T09", ("T07",)),
    "B29": ThemeAssignment("T07", ("T09",)),
    "B30": ThemeAssignment("T07"),
    "B31": ThemeAssignment("T09"),
    "B32": ThemeAssignment("T06"),
    "B33": ThemeAssignment("T02"),
    "B34": ThemeAssignment("T09", ("T07",)),
    "B35": ThemeAssignment("T09"),
    "B36": ThemeAssignment("T07"),
    "B37": ThemeAssignment("T06", ("T04",)),
    "B38": ThemeAssignment("T07"),
    "B39": ThemeAssignment("T07"),
    "B40": ThemeAssignment("T07", ("T06",)),
}

LEGACY_D_ASSIGNMENTS: dict[str, ThemeAssignment] = {
    "D01": ThemeAssignment("T01", ("T02",)),
    "D02": ThemeAssignment("T03"),
    "D03": ThemeAssignment("T02"),
    "D04": ThemeAssignment("T04", ("T03",)),
    "D05": ThemeAssignment("T04", ("T06",)),
    "D06": ThemeAssignment("T07"),
    "D07": ThemeAssignment("T04", ("T06",)),
    "D08": ThemeAssignment("T05"),
    "D09": ThemeAssignment("T09"),
    "D10": ThemeAssignment("T07"),
    "D11": ThemeAssignment("T01"),
    "D12": ThemeAssignment("T02", ("T04",)),
    "D13": ThemeAssignment("T01", ("T07", "T06")),
    "D14": ThemeAssignment("T03"),
    "D15": ThemeAssignment("T04", ("T03",)),
    "D16": ThemeAssignment("T06"),
    "D17": ThemeAssignment("T02"),
    "D18": ThemeAssignment("T05", ("T04",)),
    "D19": ThemeAssignment("T04", ("T09",)),
    "D20": ThemeAssignment("T05"),
    "D21": ThemeAssignment("T07"),
    "D22": ThemeAssignment("T07"),
    "D23": ThemeAssignment("T09"),
    "D24": ThemeAssignment("T07"),
    "D25": ThemeAssignment("T03"),
    "D26": ThemeAssignment("T02"),
    "D27": ThemeAssignment("T04"),
    "D28": ThemeAssignment("T05"),
    "D29": ThemeAssignment("T06", ("T07",)),
    "D30": ThemeAssignment("T07", ("T06",)),
}

SUPPLEMENT_PREFIX_ASSIGNMENTS: dict[str, ThemeAssignment] = {
    "SUP-A": ThemeAssignment("T01"),
    "SUP-B": ThemeAssignment("T02"),
    "SUP-C": ThemeAssignment("T03"),
    "SUP-D": ThemeAssignment("T04"),
    "SUP-E": ThemeAssignment("T05"),
    "SUP-F": ThemeAssignment("T06"),
    "SUP-G": ThemeAssignment("T07"),
    "SUP-H": ThemeAssignment("T08"),
    "SUP-W": ThemeAssignment("T01"),
    "SUP-X": ThemeAssignment("T07"),
}

SUPPLEMENT_ASSIGNMENT_OVERRIDES: dict[str, ThemeAssignment] = {
    # Seven-day material: one primary theme per atomic entry.
    "SUP-W-01": ThemeAssignment("T01", ("T02",)),
    "SUP-W-02": ThemeAssignment("T02"),
    "SUP-W-03": ThemeAssignment("T09"),
    "SUP-W-04": ThemeAssignment("T09"),
    "SUP-W-05": ThemeAssignment("T01", ("T02", "T09")),
    "SUP-W-06": ThemeAssignment("T01", ("T02",)),
    # A 作息与时间
    "SUP-A-06": ThemeAssignment("T09", ("T01", "T02")),
    "SUP-A-07": ThemeAssignment("T01", ("T07",)),
    "SUP-A-08": ThemeAssignment("T01", ("T07", "T06")),
    "SUP-A-09": ThemeAssignment("T07", ("T01",)),
    "SUP-A-10": ThemeAssignment("T01", ("T07",)),
    # C 清洁与共用区域
    "SUP-C-04": ThemeAssignment("T03", ("T09",)),
    "SUP-C-09": ThemeAssignment("T03", ("T07",)),
    # D 物品与空间
    "SUP-D-03": ThemeAssignment("T04", ("T09",)),
    "SUP-D-05": ThemeAssignment("T04", ("T07",)),
    "SUP-D-06": ThemeAssignment("T04", ("T07",)),
    "SUP-D-07": ThemeAssignment("T04", ("T07",)),
    # E 费用与共同购买
    "SUP-E-02": ThemeAssignment("T05", ("T04", "T09")),
    "SUP-E-05": ThemeAssignment("T05", ("T07",)),
    "SUP-E-06": ThemeAssignment("T05", ("T07",)),
    # F 隐私、访客与安全
    "SUP-F-04": ThemeAssignment("T06", ("T02", "T07")),
    "SUP-F-05": ThemeAssignment("T06", ("T07",)),
    "SUP-F-08": ThemeAssignment("T06", ("T07",)),
    # H 互助与应急
    "SUP-H-05": ThemeAssignment("T08", ("T07",)),
    "SUP-H-06": ThemeAssignment("T08", ("T07",)),
    "SUP-H-07": ThemeAssignment("T08", ("T07",)),
    # Four dilemmas
    "SUP-X-01": ThemeAssignment("T02", ("T01", "T07")),
    "SUP-X-02": ThemeAssignment("T02", ("T07",)),
    "SUP-X-03": ThemeAssignment("T03", ("T07",)),
    "SUP-X-04": ThemeAssignment("T03"),
    "SUP-X-05": ThemeAssignment("T06", ("T02", "T07")),
    "SUP-X-06": ThemeAssignment("T06", ("T02", "T09")),
    "SUP-X-07": ThemeAssignment("T07", ("T09",)),
    "SUP-X-08": ThemeAssignment("T07", ("T09",)),
}

# Zhang Zixuan's first handbook uses ZZX-* source references. The same nine
# dorm themes apply, while entries stay in a separate person database.
ZZX_PREFIX_ASSIGNMENTS: dict[str, ThemeAssignment] = {
    "ZZX-W": ThemeAssignment("T01"),
    "ZZX-A": ThemeAssignment("T01"),
    "ZZX-B": ThemeAssignment("T02"),
    "ZZX-C": ThemeAssignment("T03"),
    "ZZX-D": ThemeAssignment("T04"),
    "ZZX-E": ThemeAssignment("T05"),
    "ZZX-F": ThemeAssignment("T06"),
    "ZZX-G": ThemeAssignment("T07"),
    "ZZX-H": ThemeAssignment("T08"),
    "ZZX-X": ThemeAssignment("T07"),
}

ZZX_ASSIGNMENT_OVERRIDES: dict[str, ThemeAssignment] = {
    "ZZX-A-05": ThemeAssignment("T01", ("T02",)),
    "ZZX-W-02": ThemeAssignment("T01", ("T02",)),
    "ZZX-W-04": ThemeAssignment("T02", ("T01",)),
    "ZZX-W-05": ThemeAssignment("T02", ("T01",)),
    "ZZX-W-06": ThemeAssignment("T02", ("T01",)),
    "ZZX-W-07": ThemeAssignment("T02", ("T01",)),
    "ZZX-W-08": ThemeAssignment("T09"),
    "ZZX-W-09": ThemeAssignment("T09", ("T01",)),
    "ZZX-X-01": ThemeAssignment("T02", ("T01", "T07")),
    "ZZX-X-02": ThemeAssignment("T03", ("T07",)),
    "ZZX-X-03": ThemeAssignment("T06", ("T02", "T07")),
    "ZZX-X-04": ThemeAssignment("T07", ("T06",)),
}


def _normalize_ref(source_ref: str) -> str:
    return (source_ref or "").strip().upper()


def classify_entry(source_type: str, source_ref: str) -> ThemeAssignment | None:
    """Return an explicit source-based theme assignment, or None if unknown."""
    ref = _normalize_ref(source_ref)
    if source_type == "访谈":
        question = ref.split("-", 1)[0]
        return LEGACY_B_ASSIGNMENTS.get(question) or LEGACY_D_ASSIGNMENTS.get(question)
    if source_type == "画像补充手册":
        if ref in SUPPLEMENT_ASSIGNMENT_OVERRIDES:
            return SUPPLEMENT_ASSIGNMENT_OVERRIDES[ref]
        prefix = ref.rsplit("-", 1)[0] if "-" in ref else ref
        return SUPPLEMENT_PREFIX_ASSIGNMENTS.get(prefix)
    if source_type == "画像填写手册":
        if ref in ZZX_ASSIGNMENT_OVERRIDES:
            return ZZX_ASSIGNMENT_OVERRIDES[ref]
        prefix = ref.rsplit("-", 1)[0] if "-" in ref else ref
        return ZZX_PREFIX_ASSIGNMENTS.get(prefix)
    return None


def _connect_readonly(path: Path) -> sqlite3.Connection:
    resolved = path.resolve()
    if not resolved.exists():
        raise FileNotFoundError(resolved)
    db = sqlite3.connect(resolved.as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def _entry_dict(row: sqlite3.Row) -> dict:
    return Entry(**dict(row)).__dict__.copy()


def load_profile_entries(path: str | Path) -> list[Entry]:
    with closing(_connect_readonly(Path(path))) as db:
        rows = db.execute("SELECT * FROM entries ORDER BY id").fetchall()
    return [Entry(**dict(row)) for row in rows]


def entries_for_topic(
    path: str | Path,
    theme_id: str,
    *,
    include_secondary: bool = True,
    statuses: tuple[str, ...] | None = None,
) -> list[Entry]:
    if theme_id not in THEME_BY_ID:
        raise ValueError(f"未知主题：{theme_id}")
    if statuses is not None and any(status not in STATUSES for status in statuses):
        raise ValueError("状态筛选只能使用用户确认、模型推断、尚未知晓")
    allowed = set(statuses) if statuses is not None else None
    result: list[Entry] = []
    for entry in load_profile_entries(path):
        assignment = classify_entry(entry.source_type, entry.source_ref)
        if assignment is None or (allowed is not None and entry.status not in allowed):
            continue
        belongs = assignment.primary == theme_id
        if include_secondary and theme_id in assignment.secondary:
            belongs = True
        if belongs:
            result.append(entry)
    return result


def list_available_topics(
    path: str | Path,
    *,
    statuses: tuple[str, ...] = ("用户确认",),
    include_secondary: bool = True,
) -> list[dict]:
    """List themes that currently have entries in the requested statuses."""
    allowed = set(statuses)
    if any(status not in STATUSES for status in allowed):
        raise ValueError("状态筛选只能使用用户确认、模型推断、尚未知晓")
    counts = {
        theme.id: {"unique": set(), "primary": set(), "secondary": set()}
        for theme in THEMES
    }
    for entry in load_profile_entries(path):
        if entry.status not in allowed:
            continue
        assignment = classify_entry(entry.source_type, entry.source_ref)
        if assignment is None:
            continue
        counts[assignment.primary]["unique"].add(entry.id)
        counts[assignment.primary]["primary"].add(entry.id)
        for secondary in assignment.secondary:
            counts[secondary]["unique"].add(entry.id)
            counts[secondary]["secondary"].add(entry.id)
    available = []
    for theme in THEMES:
        item = counts[theme.id]
        count = len(item["unique"]) if include_secondary else len(item["primary"])
        if count:
            available.append({
                "id": theme.id,
                "name": theme.name,
                "entry_count": count,
                "primary_count": len(item["primary"]),
                "secondary_count": len(item["secondary"]),
                "statuses": list(statuses),
            })
    return available


def _public_entry(entry: dict) -> dict:
    keys = (
        "id", "source_type", "source_ref", "category", "status", "confidence",
        "content", "condition", "source_scope", "expression_kind", "one_off",
        "sensitivity", "valid_until", "answer_kind", "scene",
    )
    return {key: entry[key] for key in keys}


def _ordered(values: set[str], order: tuple[str, ...]) -> list[str]:
    known = [value for value in order if value in values]
    return known + sorted(values - set(order))


def build_topic_profile(
    path: str | Path,
    generated_at: str | None = None,
    *,
    owner_name: str | None = None,
) -> dict:
    db_path = Path(path).resolve()
    db_bytes = db_path.read_bytes()
    with closing(_connect_readonly(db_path)) as db:
        rows = db.execute("SELECT * FROM entries ORDER BY id").fetchall()
    entries = [_entry_dict(row) for row in rows]
    by_theme: dict[str, dict[str, list[dict]]] = {
        theme.id: {"primary": [], "secondary": [], "unknown": []}
        for theme in THEMES
    }
    unclassified: list[dict] = []
    assignment_rows: list[dict] = []
    for entry in entries:
        assignment = classify_entry(entry["source_type"], entry["source_ref"])
        if assignment is None:
            unclassified.append(_public_entry(entry))
            assignment_rows.append({
                "id": entry["id"], "source_ref": entry["source_ref"],
                "primary": None, "secondary": [],
            })
            continue
        record = _public_entry(entry)
        by_theme[assignment.primary]["primary"].append(record)
        if entry["status"] == "尚未知晓":
            by_theme[assignment.primary]["unknown"].append(record)
        for theme_id in assignment.secondary:
            by_theme[theme_id]["secondary"].append(record)
            if entry["status"] == "尚未知晓":
                by_theme[theme_id]["unknown"].append(record)
        assignment_rows.append({
            "id": entry["id"], "source_ref": entry["source_ref"],
            "primary": assignment.primary, "secondary": list(assignment.secondary),
        })

    profiles = []
    for theme in THEMES:
        groups = by_theme[theme.id]
        unique = {row["id"]: row for row in groups["primary"] + groups["secondary"]}
        status_counts = Counter(row["status"] for row in unique.values())
        primary_status = Counter(row["status"] for row in groups["primary"])
        primary_category = Counter(row["category"] for row in groups["primary"])
        profiles.append({
            "id": theme.id,
            "name": theme.name,
            "description": theme.description,
            "question_angles": list(theme.question_angles),
            "primary_count": len(groups["primary"]),
            "secondary_count": len(groups["secondary"]),
            "unique_entry_count": len(unique),
            "by_status": {
                status: status_counts.get(status, 0) for status in STATUSES
            },
            "primary_by_status": {
                status: primary_status.get(status, 0) for status in STATUSES
            },
            "primary_by_category": {
                category: primary_category.get(category, 0)
                for category in ("事实", "偏好", "价值观", "边界", "典型选择", "表达示例")
            },
            "available_for_confirmed_questions": status_counts.get("用户确认", 0) > 0,
            "available_for_review_questions": bool(unique),
            "primary_entries": groups["primary"],
            "secondary_entries": groups["secondary"],
            "unknown_gaps": groups["unknown"],
        })

    beijing = timezone(timedelta(hours=8))
    generated = generated_at or datetime.now(beijing).isoformat(timespec="seconds")
    return {
        "schema": "dorm-topic-profile-v1",
        "taxonomy_version": "dorm-themes-v1",
        "generated_at": generated,
        "profile_owner": owner_name,
        "source_database": {
            "path": db_path.name,
            "sha256": sha256(db_bytes).hexdigest(),
            "bytes": len(db_bytes),
        },
        "usage_boundary": (
            "主题标签只用于选择提问方向和组织画像，不代表证据支持。"
            "默认只用「用户确认」条目回答；模型推断候选须先逐条复核，尚未知晓项用于追问。"
        ),
        "default_question_statuses": ["用户确认"],
        "summary": {
            "total_entries": len(entries),
            "classified_primary_entries": sum(
                row["primary"] is not None for row in assignment_rows
            ),
            "unclassified_entries": len(unclassified),
            "theme_count": len(THEMES),
            "themes_with_confirmed_entries": sum(
                theme["available_for_confirmed_questions"] for theme in profiles
            ),
            "themes_with_any_entries": sum(
                theme["available_for_review_questions"] for theme in profiles
            ),
            "statuses": dict(Counter(entry["status"] for entry in entries)),
        },
        "themes": profiles,
        "unclassified": unclassified,
        "assignment_index": assignment_rows,
    }


def render_markdown(profile: dict) -> str:
    summary = profile["summary"]
    db = profile["source_database"]
    owner = profile.get("profile_owner")
    lines = [
        f"# {owner}的按主题画像" if owner else "# 按主题画像",
        "",
        *(
            [f"- 画像本人：{owner}"]
            if owner else []
        ),
        f"- 来源数据库：`{db['path']}`",
        f"- SHA-256：`{db['sha256']}`",
        f"- 生成时间：{profile['generated_at']}",
        f"- 资料总数：{summary['total_entries']}；已归类 {summary['classified_primary_entries']}；未归类 {summary['unclassified_entries']}",
        f"- 可用主题：{summary['themes_with_any_entries']}/{summary['theme_count']}（其中含用户确认依据的主题 {summary['themes_with_confirmed_entries']} 个）",
        "",
        "> 主题标签只负责组织与选择提问方向；回答时默认只采用「用户确认」条目。"
        "「模型推断」候选需逐条复核，「尚未知晓」用于追问，不能当作已知答案。",
        "",
    ]
    for theme in profile["themes"]:
        lines += [
            f"## {theme['id']} {theme['name']}",
            "",
            theme["description"],
            "",
            "**已覆盖情况**",
            "",
            f"- 主归属：{theme['primary_count']} 条；关联补充：{theme['secondary_count']} 条；去重合计：{theme['unique_entry_count']} 条",
            f"- 状态：用户确认 {theme['by_status']['用户确认']}；模型推断 {theme['by_status']['模型推断']}；尚未知晓 {theme['by_status']['尚未知晓']}",
            f"- 适合确认资料提问：{'是' if theme['available_for_confirmed_questions'] else '否'}",
            "",
            "**可提问方向**",
            "",
        ]
        lines += [f"- {angle}" for angle in theme["question_angles"]]

        for label, rows in (
            ("用户确认依据（主归属）", [r for r in theme["primary_entries"] if r["status"] == "用户确认"]),
            ("待复核候选（模型推断，主归属）", [r for r in theme["primary_entries"] if r["status"] == "模型推断"]),
            ("尚未知晓（主归属）", [r for r in theme["primary_entries"] if r["status"] == "尚未知晓"]),
        ):
            lines += ["", f"**{label}：{len(rows)} 条**", ""]
            if not rows:
                lines.append("- 暂无")
                continue
            for row in rows:
                detail = f"- `{row['source_ref']}`｜{row['category']}｜{row['confidence']}：{row['content']}"
                if row["condition"]:
                    detail += f"（条件：{row['condition']}）"
                if row["expression_kind"] != "不适用":
                    detail += f"（表达来源：{row['expression_kind']}）"
                lines.append(detail)

        if theme["secondary_entries"]:
            lines += ["", f"**跨主题关联：{len(theme['secondary_entries'])} 条**", ""]
            for row in theme["secondary_entries"]:
                lines.append(
                    f"- `{row['source_ref']}`｜{row['status']}｜{row['category']}：{row['content']}"
                )
        lines.append("")
    if profile["unclassified"]:
        lines += ["## 未归类条目", ""]
        lines += [
            f"- `{row['source_ref']}`｜{row['source_type']}｜{row['status']}：{row['content']}"
            for row in profile["unclassified"]
        ]
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _export_directory(export_dir: str | Path, prefix: str) -> Path:
    """Validate destinations before reading any profile data or creating files."""
    reserved = {"CON", "PRN", "AUX", "NUL"} | {
        f"{kind}{number}" for kind in ("COM", "LPT") for number in range(1, 10)
    }
    if (
        not prefix or prefix in {".", ".."} or prefix.endswith((" ", "."))
        or any(char in '<>:"/\\|?*' or ord(char) < 32 for char in prefix)
        or prefix.split(".")[0].upper() in reserved
    ):
        raise ValueError("导出前缀必须是有效的单个文件名，不能包含路径或 Windows 保留名称")

    requested = Path(export_dir).absolute()
    directory = requested.resolve()
    # Check both spellings so links into and out of a working tree are covered.
    for location in (requested, directory):
        for parent in (location, *location.parents):
            marker = parent / ".git"
            if marker.exists() or marker.is_symlink():
                raise ValueError("画像索引不能导出到 Git 仓库内，请选择仓库外的本机目录")
            # A bare repository stores Git metadata at its root instead of in .git.
            if (
                (parent / "HEAD").is_file()
                and (parent / "config").is_file()
                and (parent / "objects").is_dir()
                and (parent / "refs").is_dir()
            ):
                raise ValueError("画像索引不能导出到 Git 仓库内，请选择仓库外的本机目录")
    for suffix in ("json", "md"):
        output = directory / f"{prefix}.{suffix}"
        if output.exists() or output.is_symlink():
            raise FileExistsError(f"导出文件已存在，请更换目录或前缀，已有文件保留不变 {output}")
    return directory


def export_topic_profile(
    path: str | Path,
    export_dir: str | Path,
    prefix: str = "主题画像",
    *,
    owner_name: str | None = None,
) -> tuple[Path, Path, dict]:
    directory = _export_directory(export_dir, prefix)
    json_path = directory / f"{prefix}.json"
    md_path = directory / f"{prefix}.md"
    profile = (
        build_topic_profile(path)
        if owner_name is None
        else build_topic_profile(path, owner_name=owner_name)
    )
    documents = (
        (json_path, json.dumps(profile, ensure_ascii=False, indent=2) + "\n"),
        (md_path, render_markdown(profile)),
    )
    directory.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []
    try:
        with ExitStack() as stack:
            outputs = []
            for output, content in documents:
                stream = stack.enter_context(output.open("x", encoding="utf-8"))
                created.append(output)
                outputs.append((stream, content))
            for stream, content in outputs:
                stream.write(content)
    except Exception:
        # Only remove this attempt's files, including when the second reservation fails.
        for output in created:
            output.unlink(missing_ok=True)
        raise
    return json_path, md_path, profile


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="按主题查看或导出本地画像索引")
    parser.add_argument("--db", required=True, type=Path, help="本机 SQLite 画像库")
    parser.add_argument("--export-dir", type=Path, help="仓库外的本机导出目录，已有文件不会覆盖")
    parser.add_argument("--prefix", default="主题画像", help="导出文件名前缀")
    parser.add_argument("--owner", help="画像本人姓名；用于明确标注，不参与自动推断")
    parser.add_argument(
        "--statuses",
        nargs="+",
        choices=STATUSES,
        default=["用户确认"],
        help="列出可用主题时采用的状态；默认只用用户确认",
    )
    parser.add_argument(
        "--primary-only",
        action="store_true",
        help="列出可用主题时忽略跨主题关联条目",
    )
    parser.add_argument(
        "--list-available",
        action="store_true",
        help="只输出当前资料下可提问的主题清单",
    )
    args = parser.parse_args(argv)
    if args.export_dir:
        try:
            json_path, md_path, profile = export_topic_profile(
                args.db, args.export_dir, args.prefix, owner_name=args.owner
            )
        except (OSError, ValueError) as error:
            parser.error(str(error))
        print(json.dumps({
            "json": str(json_path),
            "markdown": str(md_path),
            "summary": profile["summary"],
        }, ensure_ascii=False, indent=2))
        return 0
    available = list_available_topics(
        args.db,
        statuses=tuple(args.statuses),
        include_secondary=not args.primary_only,
    )
    print(json.dumps({
        "statuses": args.statuses,
        "include_secondary": not args.primary_only,
        "available_themes": available,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
