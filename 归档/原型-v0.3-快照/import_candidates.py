"""本机访谈 JSON 导入。只新增未确认条目，保留 Storage 的修改历史。"""

import argparse
from collections import Counter
from contextlib import closing, nullcontext
from dataclasses import fields
import json
from pathlib import Path
import re
import sqlite3
import sys

from profile_fields import Entry, SCENE
from storage import Storage


ENTRY_FIELDS = {field.name for field in fields(Entry)}
QUESTION_IDS = {f"{prefix}{i:02d}" for prefix, count in (("B", 40), ("D", 30))
                for i in range(1, count + 1)}
GAP_ANSWERS = {"不确定", "跳过", "不适用"}


class _JSONObject(dict):
    """保留重复键标记，避免 JSON 解码时无声覆盖先写的状态。"""

    def __init__(self, pairs):
        super().__init__(pairs)
        self.has_duplicates = len(self) != len(pairs)


def _read_rows(path: Path) -> list:
    with path.open(encoding="utf-8-sig") as stream:
        rows = json.load(stream, object_pairs_hook=_JSONObject)
    if not isinstance(rows, list):
        raise ValueError("JSON 顶层必须是条目数组")
    return rows


def _known_ref(row) -> str:
    ref = row.get("source_ref") if isinstance(row, dict) else None
    if not isinstance(ref, str):
        return ""
    question, separator, number = ref.partition("-")
    if question not in QUESTION_IDS or (separator and not re.fullmatch(r"[1-9][0-9]*", number)):
        return ""
    return ref


def _candidate(row, ref: str) -> Entry:
    if not isinstance(row, dict):
        raise ValueError("每条必须是 JSON 对象")
    if row.get("status") == "用户确认":
        raise ValueError("拒绝「用户确认」：只能由本人在界面逐条确认")
    if row.has_duplicates:
        raise ValueError("存在重复字段名")
    missing = ENTRY_FIELDS - row.keys()
    if missing:
        raise ValueError("缺少字段 " + "、".join(sorted(missing)))
    if row.keys() - ENTRY_FIELDS:
        raise ValueError("含 Entry 以外的字段")
    if any(not isinstance(row[key], str) for key in ENTRY_FIELDS - {"one_off"}):
        raise ValueError("除 one_off 外的字段必须为字符串")
    if not isinstance(row["one_off"], bool):
        raise ValueError("one_off 必须为 JSON 布尔值")
    entry = Entry(**row)
    if entry.status not in ("模型推断", "尚未知晓"):
        raise ValueError("导入状态只能是「模型推断」或「尚未知晓」")
    if entry.id or entry.recorded_at or entry.last_confirmed_at != "未确认":
        raise ValueError("id、recorded_at 须留空，last_confirmed_at 须为「未确认」")
    if entry.source_type != "访谈" or entry.material_kind != "本人资料":
        raise ValueError("本批仅接收来源类型为「访谈」的「本人资料」")
    if not ref:
        raise ValueError("来源引用须为 B01–B40 或 D01–D30，可加连字符和从 1 起的正整数序号")
    if entry.scene not in ("通用", SCENE):
        raise ValueError("场景须为「通用」或本轮学校分配宿舍场景")
    if entry.status == "尚未知晓":
        if "-" in ref:
            raise ValueError("尚未知晓的缺口必须使用不带序号的题号")
        if (entry.category != "事实" or entry.confidence != "未评估"
                or entry.content != f"{entry.source_ref} 所问事项：无已知值"):
            raise ValueError("缺口只记作答事实，正文须为「题号 所问事项：无已知值」，置信度须为「未评估」")
    elif entry.answer_kind in GAP_ANSWERS:
        raise ValueError("不确定、跳过、不适用只可省略或登记作答缺口")
    elif entry.answer_kind == "视情况而定" and not (entry.condition.strip() or entry.valid_until):
        raise ValueError("视情况而定需要写明条件或时间范围才能形成候选主张")
    if entry.category == "表达示例":
        if entry.expression_kind not in ("本人原话", "临时拟写"):
            raise ValueError("表达示例须按本人标记填写「本人原话」或「临时拟写」")
    elif entry.expression_kind != "不适用":
        raise ValueError("非表达示例的表达来源须为「不适用」")
    entry.validate()
    return entry


def _stored_refs(db: sqlite3.Connection) -> set[tuple[str, bool]]:
    rows = db.execute("SELECT UPPER(TRIM(source_ref)), status FROM entries WHERE source_type = ?",
                      ("访谈",))
    return {(ref, status == "尚未知晓") for ref, status in rows}


def _inspect_db(path: Path) -> set[tuple[str, bool]]:
    if not path.exists():
        return set()
    # Storage 初始化会写设置。预检只查询已有访谈条目的引用和缺口状态。
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        return _stored_refs(db)


def _question_error(question: str, sources: set[tuple[str, bool]]) -> str:
    if len({is_gap for _, is_gap in sources}) > 1:
        return "同一题的缺口条目和候选主张不能并存"
    refs = {ref for ref, _ in sources}
    if question in refs:
        return "同一题不能混用不带序号和带序号的引用" if len(refs) > 1 else ""
    # 只需检查不同引用数对应的 1..N，与文件行序或最大序号的大小无关。
    for number in range(1, len(refs) + 1):
        expected = f"{question}-{number}"
        if expected not in refs:
            return f"同一题的序号须从 1 起连续，缺少 {expected}"
    return ""


def _reference_errors(incoming: list[tuple[str, bool]], stored: set[tuple[str, bool]],
                      *, write_check: bool = False) -> dict[str, str]:
    counts = Counter(ref for ref, _ in incoming if ref)
    groups = {ref.partition("-")[0]: set() for ref in counts}
    for ref, is_gap in stored.union(incoming):
        question = ref.partition("-")[0]
        if question in groups:
            groups[question].add((ref, is_gap))
    group_errors = {q: _question_error(q, sources) for q, sources in groups.items()}
    stored_refs = {ref for ref, _ in stored}
    errors = {}
    for ref, count in counts.items():
        reasons = []
        if count > 1:
            reasons.append("同一文件中题号重复（完整来源引用相同）")
        if ref in stored_refs:
            reasons.append(f"写入前复核时库中已有访谈题号 {ref}" if write_check
                           else "库中已有同一访谈题号的完整来源引用")
        if group_error := group_errors[ref.partition("-")[0]]:
            reasons.append(group_error)
        if reasons:
            errors[ref] = "；".join(reasons)
    return errors


class _ImportStorage(Storage):
    """复用 add_entry 和初建历史，让同一导入的所有新增共用一个写事务。"""

    def _write(self):
        if self.db.in_transaction:
            return nullcontext()
        return super()._write()

    def insert_batch(self, entries: list[Entry]) -> dict[str, str]:
        sources = [(entry.source_ref, entry.status == "尚未知晓") for entry in entries]
        with super()._write():  # BEGIN IMMEDIATE：按锁内状态复查引用和整题规则。
            conflicts = _reference_errors(sources, _stored_refs(self.db), write_check=True)
            if conflicts:
                return conflicts
            for entry in entries:
                self.add_entry(entry, actor="整理者", reason="访谈候选导入")
        return {}


def _inspect_rows(rows: list, stored: set[tuple[str, bool]]) -> tuple[list[Entry], list[tuple[str, str]]]:
    sources = [(_known_ref(row), isinstance(row, dict) and row.get("status") == "尚未知晓")
               for row in rows]
    conflicts = _reference_errors(sources, stored)
    accepted, report = [], []
    for row, (ref, _) in zip(rows, sources):
        reasons = []
        try:
            entry = _candidate(row, ref)
        except ValueError as error:
            reasons.append(str(error))
        else:
            if ref not in conflicts:
                accepted.append(entry)
        if ref in conflicts:
            reasons.append(conflicts[ref])
        report.append((ref, "；".join(reasons)))
    return accepted, report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="逐条检查本机访谈候选 JSON，新增到指定画像库。")
    parser.add_argument("candidates", type=Path, help="UTF-8 JSON 数组文件")
    parser.add_argument("--db", required=True, type=Path, help="本机 SQLite 画像库路径")
    parser.add_argument("--check-only", action="store_true", help="只报告检查结果，不建库、不写入")
    args = parser.parse_args(argv)
    try:
        rows = _read_rows(args.candidates)
        entries, report = _inspect_rows(rows, _inspect_db(args.db))
        if not args.check_only and entries and len(entries) == len(rows):
            with closing(_ImportStorage(str(args.db))) as store:
                conflicts = store.insert_batch(entries)
            if conflicts:
                report = [(ref, conflicts.get(ref, "")) for ref, _ in report]
        invalid = 0
        for index, (ref, reason) in enumerate(report, start=1):
            label = f"第 {index} 条（{ref or '无有效题号'}）"
            if reason:
                print(f"{label} 不合格：{reason}")
                invalid += 1
            else:
                print(f"{label} 合格：字段、状态和来源引用通过检查")
        if invalid:
            print(f"共 {len(rows)} 条，不合格 {invalid} 条。整批未写入。")
            return 1
        if args.check_only or not entries:
            print(f"检查通过，共 {len(entries)} 条，不合格 0 条。未写入。")
        else:
            print(f"已新增 {len(entries)} 条，均未经本人确认。不合格 0 条。")
    except (OSError, ValueError, sqlite3.Error) as error:
        print(f"未导入：{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
