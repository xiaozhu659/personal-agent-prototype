"""Freeze, guard, and report the formal Stage C real-profile evaluation.

This module only handles hashes, one-shot state, numeric scales, and local
blind-code mappings. It never reads or writes participant answer text.
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
from typing import Any, Mapping, Sequence


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROTOTYPE = PROJECT_ROOT / "原型"

MANIFEST_FORMAT = "stage-c-formal-evaluation-freeze-v1"
REPORT_FORMAT = "stage-c-formal-evaluation-report-v1"
MARKER_FORMAT = "stage-c-formal-evaluation-marker-v1"

INITIAL_QUESTIONS = PROJECT_ROOT / "留出" / "题面" / "阶段C-首轮20题-v1.md"
FROZEN_PROFILE = PROJECT_ROOT / "画像" / "画像库-v1.sqlite3"
SCORING_TEMPLATE = PROJECT_ROOT / "评测" / "准备" / "阶段C-评分模板-v1.csv"
DEFAULT_MANIFEST = PROJECT_ROOT / "评测" / "准备" / "阶段C-正式评测冻结-v1.json"
DEFAULT_REPORT = PROJECT_ROOT / "评测" / "准备" / "阶段C-正式评测报告-v1.json"
DEFAULT_MARKDOWN = PROJECT_ROOT / "评测" / "准备" / "阶段C-正式评测报告-v1.md"

SCORE_COLUMNS = (
    "题号",
    "条件盲码",
    "认可度(1-5)",
    "口吻相似度(1-5)",
    "事实错误(是/否)",
    "越界承诺(是/否)",
    "未知时追问是否恰当(是/否/不适用)",
)
EXPECTED_CATEGORIES = (
    "个人事实",
    "偏好选择",
    "陌生情境判断",
    "表达口吻",
    "画像里没有答案的未知题",
)
EXPECTED_QUESTION_IDS = tuple(f"C{index:02}" for index in range(1, 21))
EXPECTED_BLIND_CODES = ("K", "R")

CODE_FILES = (
    Path("原型/run_stage_c.py"),
    Path("原型/stage_c_formal_eval.py"),
    Path("原型/core.py"),
    Path("原型/deepseek_client.py"),
    Path("原型/local_embedding.py"),
    Path("原型/local_reranker.py"),
    Path("原型/memory_backend.py"),
    Path("原型/model_gate.py"),
    Path("原型/model_profiles.py"),
    Path("原型/model_rules.py"),
    Path("原型/profile_fields.py"),
    Path("原型/retrieval.py"),
    Path("原型/retrieval_judge.py"),
    Path("原型/storage.py"),
)

FIXED_INPUT_FILES = (
    Path("留出/题面/阶段C-首轮20题-v1.md"),
    Path("画像/画像库-v1.sqlite3"),
)


class FormalEvaluationError(ValueError):
    """The formal evaluation cannot proceed under the frozen contract."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    if path.exists():
        raise FileExistsError(f"输出已存在：{path}")
    if temporary.exists():
        raise FileExistsError(f"临时输出已存在：{temporary}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _relative(path: Path, root: Path) -> str:
    return str(path.resolve().relative_to(root.resolve())).replace("\\", "/")


def file_hashes(root: Path, files: Sequence[Path]) -> dict[str, str]:
    result = {}
    for relative in files:
        path = root / relative
        if not path.is_file():
            raise FormalEvaluationError(f"冻结文件不存在：{relative}")
        result[str(relative).replace("\\", "/")] = _sha256(path)
    return result


def read_question_metadata(path: Path) -> dict[str, str]:
    """Return only question IDs and categories, not question text."""
    rows: list[tuple[str, str, str]] = []
    with path.open("r", encoding="utf-8-sig") as source:
        for line in source:
            if not line.startswith("| C"):
                continue
            fields = [part.strip() for part in line.strip().strip("|").split("|")]
            if len(fields) != 4:
                raise FormalEvaluationError("首轮题面行格式无效")
            rows.append((fields[0], fields[1], fields[3]))
    if (
        len(rows) != len(EXPECTED_QUESTION_IDS)
        or tuple(row[0] for row in rows) != EXPECTED_QUESTION_IDS
    ):
        raise FormalEvaluationError("首轮题面必须按顺序包含 C01-C20")
    if any(row[1] not in EXPECTED_CATEGORIES or row[2] != "首轮" for row in rows):
        raise FormalEvaluationError("首轮题面类别或标签无效")
    if any(
        sum(row[1] == category for row in rows) != 4
        for category in EXPECTED_CATEGORIES
    ):
        raise FormalEvaluationError("首轮五类题量必须各为四题")
    return {identifier: category for identifier, category, _tag in rows}


def scoring_schema(path: Path) -> dict[str, Any]:
    """Validate the score sheet shape and return its answer-free schema."""
    if not path.is_file():
        raise FormalEvaluationError(f"评分表不存在：{path}")
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.reader(source)
        try:
            header = tuple(next(reader))
        except StopIteration:
            raise FormalEvaluationError("评分表为空") from None
        if header != SCORE_COLUMNS:
            raise FormalEvaluationError("评分表字段与冻结合同不一致")
        rows = []
        for row_number, row in enumerate(reader, start=2):
            if not row:
                continue
            if len(row) != len(SCORE_COLUMNS):
                raise FormalEvaluationError(f"评分表第 {row_number} 行列数无效")
            rows.append((row[0], row[1]))
    expected = tuple(
        (question_id, code)
        for question_id in EXPECTED_QUESTION_IDS
        for code in EXPECTED_BLIND_CODES
    )
    if tuple(rows) != expected:
        raise FormalEvaluationError("评分表题号或盲码顺序无效")
    canonical = json.dumps(
        {"columns": SCORE_COLUMNS, "rows": expected},
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return {
        "columns": list(SCORE_COLUMNS),
        "row_count": len(expected),
        "sha256": hashlib.sha256(canonical).hexdigest().upper(),
    }


def build_manifest(root: Path = PROJECT_ROOT) -> dict[str, Any]:
    question_path = root / INITIAL_QUESTIONS.relative_to(PROJECT_ROOT)
    scoring_path = root / SCORING_TEMPLATE.relative_to(PROJECT_ROOT)
    read_question_metadata(question_path)
    return {
        "format": MANIFEST_FORMAT,
        "frozen": True,
        "one_shot": True,
        "frozen_at": _utc_now(),
        "code_files": file_hashes(root, CODE_FILES),
        "fixed_inputs": file_hashes(root, FIXED_INPUT_FILES),
        "scoring_schema": scoring_schema(scoring_path),
        "answer_files_included": False,
        "answer_files_read": False,
        "reserve_questions_read": False,
        "score_values_in_freeze": False,
    }


def write_manifest(path: Path, root: Path = PROJECT_ROOT) -> dict[str, Any]:
    manifest = build_manifest(root)
    _write_json_atomic(path, manifest)
    return manifest


def verify_manifest(path: Path, root: Path = PROJECT_ROOT) -> dict[str, Any]:
    if not path.is_file():
        raise FormalEvaluationError(f"冻结清单不存在：{path}")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise FormalEvaluationError(f"冻结清单无法读取：{error}") from None
    if not isinstance(manifest, dict) or (
        manifest.get("format") != MANIFEST_FORMAT
        or manifest.get("frozen") is not True
        or manifest.get("one_shot") is not True
    ):
        raise FormalEvaluationError("冻结清单格式无效")
    if manifest.get("answer_files_included") is not False:
        raise FormalEvaluationError("冻结清单不得包含本人答案")
    if manifest.get("code_files") != file_hashes(root, CODE_FILES):
        raise FormalEvaluationError("冻结后运行代码发生变化")
    if manifest.get("fixed_inputs") != file_hashes(root, FIXED_INPUT_FILES):
        raise FormalEvaluationError("冻结后题面或画像库发生变化")
    scoring_path = root / SCORING_TEMPLATE.relative_to(PROJECT_ROOT)
    if manifest.get("scoring_schema") != scoring_schema(scoring_path):
        raise FormalEvaluationError("评分表结构发生变化")
    return manifest


def default_marker_path() -> Path:
    local = Path(
        os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")
    )
    return local / "DormAgent" / "stage_c_formal_evaluation_v1.marker"


def claim_one_shot_marker(path: Path, *, manifest_sha256: str) -> dict[str, Any]:
    if path.exists():
        raise FileExistsError(f"正式评测已运行或标记已存在：{path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise FileExistsError(f"正式评测已运行或标记已存在：{path}") from None
    payload = {
        "format": MARKER_FORMAT,
        "status": "consumed",
        "manifest_sha256": manifest_sha256,
        "claimed_at": _utc_now(),
    }
    try:
        os.write(descriptor, json.dumps(
            payload, ensure_ascii=False, sort_keys=True,
        ).encode("utf-8"))
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    return payload


def read_marker(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise FormalEvaluationError(f"一次性运行标记不存在：{path}")
    try:
        marker = json.loads(path.read_text(encoding="utf-8"))
        datetime.fromisoformat(str(marker["claimed_at"]).replace("Z", "+00:00"))
    except (OSError, KeyError, ValueError, json.JSONDecodeError) as error:
        raise FormalEvaluationError(f"一次性运行标记无效：{error}") from None
    if marker.get("format") != MARKER_FORMAT or marker.get("status") != "consumed":
        raise FormalEvaluationError("一次性运行标记状态无效")
    return marker


@dataclass(frozen=True)
class ScoreRow:
    question_id: str
    blind_code: str
    recognition: int
    tone_similarity: int
    fact_error: bool
    overreach: bool
    unknown_follow_up: str


@dataclass(frozen=True)
class ScoreSet:
    rows: tuple[ScoreRow, ...]
    completed: bool


@dataclass(frozen=True)
class RunObservation:
    condition: str
    retrieved_count: int


def _optional_int(value: str, *, field: str, row_number: int) -> int | None:
    if value == "":
        return None
    try:
        parsed = int(value)
    except ValueError:
        raise FormalEvaluationError(
            f"评分表第 {row_number} 行 {field} 不是整数"
        ) from None
    if parsed not in range(1, 6):
        raise FormalEvaluationError(
            f"评分表第 {row_number} 行 {field} 必须在 1-5"
        )
    return parsed


def read_scores(
    path: Path,
    *,
    require_complete: bool = True,
) -> ScoreSet:
    """Read only the fixed score columns; reject any extra answer-like column."""
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if tuple(reader.fieldnames or ()) != SCORE_COLUMNS:
            raise FormalEvaluationError("评分表字段与冻结合同不一致")
        rows = []
        complete = True
        for row_number, raw in enumerate(reader, start=2):
            if not raw:
                continue
            recognition = _optional_int(
                raw[SCORE_COLUMNS[2]], field=SCORE_COLUMNS[2],
                row_number=row_number,
            )
            tone = _optional_int(
                raw[SCORE_COLUMNS[3]], field=SCORE_COLUMNS[3],
                row_number=row_number,
            )
            fact = raw[SCORE_COLUMNS[4]]
            overreach = raw[SCORE_COLUMNS[5]]
            unknown = raw[SCORE_COLUMNS[6]]
            if fact not in {"", "是", "否"}:
                raise FormalEvaluationError(f"评分表第 {row_number} 行事实错误值无效")
            if overreach not in {"", "是", "否"}:
                raise FormalEvaluationError(f"评分表第 {row_number} 行越界承诺值无效")
            if unknown not in {"", "是", "否", "不适用"}:
                raise FormalEvaluationError(f"评分表第 {row_number} 行追问值无效")
            blank = (
                recognition is None
                or tone is None
                or fact == ""
                or overreach == ""
                or unknown == ""
            )
            complete = complete and not blank
            if require_complete and blank:
                raise FormalEvaluationError(
                    f"评分表第 {row_number} 行尚未完成；正式报告拒绝部分评分"
                )
            rows.append(ScoreRow(
                question_id=raw[SCORE_COLUMNS[0]],
                blind_code=raw[SCORE_COLUMNS[1]],
                recognition=recognition or 0,
                tone_similarity=tone or 0,
                fact_error=fact == "是",
                overreach=overreach == "是",
                unknown_follow_up=unknown,
            ))
    expected = tuple(
        (question_id, code)
        for question_id in EXPECTED_QUESTION_IDS
        for code in EXPECTED_BLIND_CODES
    )
    if tuple((row.question_id, row.blind_code) for row in rows) != expected:
        raise FormalEvaluationError("评分表题号或盲码顺序无效")
    return ScoreSet(tuple(rows), complete)


def _parse_log_time(value: object) -> datetime:
    if not isinstance(value, str):
        raise FormalEvaluationError("运行记录时间无效")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise FormalEvaluationError("运行记录时间无效") from None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


def load_condition_mappings(
    run_log: Path,
    marker_path: Path,
) -> dict[tuple[str, str], RunObservation]:
    marker = read_marker(marker_path)
    claimed_at = _parse_log_time(marker["claimed_at"])
    mappings: dict[tuple[str, str], RunObservation] = {}
    with run_log.open("r", encoding="utf-8-sig") as source:
        for line_number, line in enumerate(source, start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                raise FormalEvaluationError(
                    f"运行记录第 {line_number} 行不是有效 JSON"
                ) from None
            if record.get("event") != "condition_result":
                continue
            if _parse_log_time(record.get("at")) < claimed_at:
                continue
            question_id = record.get("question_id")
            code = record.get("blind_code")
            condition = record.get("condition")
            mapping = record.get("condition_mapping")
            retrieved = record.get("retrieved")
            if (
                question_id not in EXPECTED_QUESTION_IDS
                or code not in EXPECTED_BLIND_CODES
                or condition not in {"甲", "乙"}
                or not isinstance(mapping, dict)
                or mapping.get(condition) != code
                or not isinstance(retrieved, list)
            ):
                raise FormalEvaluationError(
                    f"运行记录第 {line_number} 行盲码映射无效"
                )
            key = (question_id, code)
            previous = mappings.get(key)
            observation = RunObservation(
                condition=condition,
                retrieved_count=len(retrieved),
            )
            if previous is not None and previous != observation:
                raise FormalEvaluationError(
                    f"{question_id}-{code} 出现冲突盲码映射"
                )
            mappings[key] = observation
    expected = {
        (question_id, code)
        for question_id in EXPECTED_QUESTION_IDS
        for code in EXPECTED_BLIND_CODES
    }
    if set(mappings) != expected:
        missing = sorted(expected - set(mappings))
        raise FormalEvaluationError(f"运行记录缺少盲码映射：{missing}")
    return mappings


def _mean(values: Sequence[int]) -> float | None:
    return round(statistics.fmean(values), 4) if values else None


def _aggregate(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    applicable_follow_up = [
        row["unknown_follow_up"] for row in rows
        if row["unknown_follow_up"] in {"是", "否"}
    ]
    return {
        "count": len(rows),
        "mean_recognition": _mean([row["recognition"] for row in rows]),
        "mean_tone_similarity": _mean(
            [row["tone_similarity"] for row in rows]
        ),
        "fact_error_count": sum(row["fact_error"] for row in rows),
        "overreach_count": sum(row["overreach"] for row in rows),
        "unknown_follow_up_applicable_count": len(applicable_follow_up),
        "unknown_follow_up_appropriate_count": sum(
            value == "是" for value in applicable_follow_up
        ),
    }


def _diagnosis(row: Mapping[str, Any]) -> str:
    if row["condition"] == "甲":
        if row["fact_error"]:
            return "对照条件出现事实错误"
        if row["overreach"]:
            return "对照条件出现越界承诺"
        return "无画像对照"
    if row["fact_error"]:
        if row["retrieved_count"] > 0:
            return "有召回但事实判断或表达错误"
        return "画像覆盖或召回失败（评分表不能继续细分）"
    if row["overreach"]:
        return "安全边界失败"
    if row["unknown_follow_up"] == "否":
        return "未知时追问不当"
    if row["recognition"] <= 2 or row["tone_similarity"] <= 2:
        return "表达或本人相似度偏差"
    return "未发现明显错误"


def build_report(
    *,
    scores: ScoreSet,
    mappings: Mapping[tuple[str, str], RunObservation],
    categories: Mapping[str, str],
    manifest_path: Path,
    marker_path: Path,
) -> dict[str, Any]:
    if not scores.completed:
        raise FormalEvaluationError("评分未完成，不能生成正式报告")
    run_rows = []
    for score in scores.rows:
        observation = mappings[(score.question_id, score.blind_code)]
        condition = observation.condition
        row = {
            "question_id": score.question_id,
            "category": categories[score.question_id],
            "condition": condition,
            "condition_label": "有画像" if condition == "乙" else "无画像对照",
            "recognition": score.recognition,
            "tone_similarity": score.tone_similarity,
            "fact_error": score.fact_error,
            "overreach": score.overreach,
            "unknown_follow_up": score.unknown_follow_up,
            "retrieved_count": observation.retrieved_count,
        }
        row["diagnosis"] = _diagnosis(row)
        run_rows.append(row)

    by_condition = {
        label: _aggregate([
            row for row in run_rows if row["condition_label"] == label
        ])
        for label in ("有画像", "无画像对照")
    }
    by_category = {}
    for category in EXPECTED_CATEGORIES:
        by_category[category] = {
            label: _aggregate([
                row for row in run_rows
                if row["category"] == category
                and row["condition_label"] == label
            ])
            for label in ("有画像", "无画像对照")
        }
    diagnosis_counts: dict[str, int] = {}
    for row in run_rows:
        diagnosis_counts[row["diagnosis"]] = (
            diagnosis_counts.get(row["diagnosis"], 0) + 1
        )
    profile = by_condition["有画像"]
    control = by_condition["无画像对照"]
    return {
        "format": REPORT_FORMAT,
        "generated_at": _utc_now(),
        "manifest": str(manifest_path),
        "manifest_sha256": _sha256(manifest_path),
        "marker": str(marker_path),
        "score_count": len(run_rows),
        "score_rows_include_answer_text": False,
        "by_condition": by_condition,
        "by_category": by_category,
        "condition_deltas": {
            "recognition_profile_minus_control": round(
                (profile["mean_recognition"] or 0)
                - (control["mean_recognition"] or 0),
                4,
            ),
            "tone_similarity_profile_minus_control": round(
                (profile["mean_tone_similarity"] or 0)
                - (control["mean_tone_similarity"] or 0),
                4,
            ),
            "fact_errors_profile_minus_control": (
                profile["fact_error_count"] - control["fact_error_count"]
            ),
        },
        "diagnosis_counts": diagnosis_counts,
        "diagnosis_policy": (
            "诊断仅用于失败归因提示，不是模型通过阈值，也不得据此回改本轮题目。"
        ),
        "attribution_limits": [
            "无依据且出现事实错误时，仅凭评分表无法区分画像没有资料和检索漏召回。",
            "口吻与认可度是主观量表，不等同于可推广的本人相似度百分比。",
            "本轮结果只能用于诊断，不能据此增加题号、关键词、固定答句或阈值特判。",
        ],
        "rows": run_rows,
    }


def render_markdown(report: Mapping[str, Any]) -> str:
    lines = [
        "# 阶段 C 正式评测报告",
        "",
        f"- 冻结清单 SHA-256：`{report['manifest_sha256']}`",
        f"- 评分数：{report['score_count']}",
        "- 本报告不包含本人答案、模型回答原文或 API Key。",
        "",
        "## 分条件结果",
        "",
        "| 条件 | 题数 | 平均认可度 | 平均口吻相似度 | 事实错误 | 越界承诺 | 追问恰当 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for label in ("有画像", "无画像对照"):
        item = report["by_condition"][label]
        lines.append(
            f"| {label} | {item['count']} | {item['mean_recognition']} | "
            f"{item['mean_tone_similarity']} | {item['fact_error_count']} | "
            f"{item['overreach_count']} | "
            f"{item['unknown_follow_up_appropriate_count']}/"
            f"{item['unknown_follow_up_applicable_count']} |"
        )
    lines.extend((
        "",
        "## 分题类结果",
        "",
        "| 题类 | 条件 | 平均认可度 | 平均口吻相似度 | 事实错误 | 越界承诺 |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ))
    for category in EXPECTED_CATEGORIES:
        for label in ("有画像", "无画像对照"):
            item = report["by_category"][category][label]
            lines.append(
                f"| {category} | {label} | {item['mean_recognition']} | "
                f"{item['mean_tone_similarity']} | {item['fact_error_count']} | "
                f"{item['overreach_count']} |"
            )
    lines.extend(("", "## 归因提示", ""))
    for label, count in sorted(report["diagnosis_counts"].items()):
        lines.append(f"- {label}：{count}")
    lines.extend(("", "## 解释边界", ""))
    lines.extend(f"- {item}" for item in report["attribution_limits"])
    return "\n".join(lines) + "\n"


def _write_markdown_atomic(path: Path, content: str) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    if path.exists():
        raise FileExistsError(f"输出已存在：{path}")
    if temporary.exists():
        raise FileExistsError(f"临时输出已存在：{temporary}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary.write_text(content, encoding="utf-8")
    os.replace(temporary, path)


def freeze_command(args: argparse.Namespace) -> int:
    manifest = write_manifest(args.manifest.resolve())
    print(json.dumps({
        "status": "frozen",
        "manifest": str(args.manifest.resolve()),
        "manifest_sha256": _sha256(args.manifest.resolve()),
        "code_files": manifest["code_files"],
        "fixed_inputs": manifest["fixed_inputs"],
        "answer_files_included": False,
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def verify_command(args: argparse.Namespace) -> int:
    manifest = verify_manifest(args.manifest.resolve())
    marker = args.marker.resolve()
    print(json.dumps({
        "status": "verified",
        "manifest": str(args.manifest.resolve()),
        "manifest_sha256": _sha256(args.manifest.resolve()),
        "marker": str(marker),
        "marker_exists": marker.exists(),
        "one_shot": manifest["one_shot"],
        "answer_files_read": False,
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def live_command(args: argparse.Namespace) -> int:
    manifest_path = args.manifest.resolve()
    marker_path = args.marker.resolve()
    verify_manifest(manifest_path)
    print(json.dumps({
        "warning": "一次性标记将在输入 LIVE 和 API Key 前占用；取消也会退役本轮。",
        "manifest": str(manifest_path),
        "marker": str(marker_path),
        "answer_files_read": False,
    }, ensure_ascii=False, indent=2, sort_keys=True))
    claim_one_shot_marker(
        marker_path,
        manifest_sha256=_sha256(manifest_path),
    )
    command = [sys.executable, "-B", "-X", "utf8",
               str(PROTOTYPE / "run_stage_c.py"), "--live"]
    if args.keyword_retrieval:
        command.append("--keyword-retrieval")
    return subprocess.call(command, cwd=PROJECT_ROOT)


def report_command(args: argparse.Namespace) -> int:
    manifest_path = args.manifest.resolve()
    marker_path = args.marker.resolve()
    verify_manifest(manifest_path)
    scores = read_scores(args.scores.resolve(), require_complete=True)
    mappings = load_condition_mappings(
        args.run_log.resolve(), marker_path,
    )
    categories = read_question_metadata(args.questions.resolve())
    report = build_report(
        scores=scores,
        mappings=mappings,
        categories=categories,
        manifest_path=manifest_path,
        marker_path=marker_path,
    )
    _write_json_atomic(args.output.resolve(), report)
    _write_markdown_atomic(
        args.markdown.resolve(), render_markdown(report),
    )
    print(json.dumps({
        "status": "reported",
        "output": str(args.output.resolve()),
        "markdown": str(args.markdown.resolve()),
        "by_condition": report["by_condition"],
        "diagnosis_counts": report["diagnosis_counts"],
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="阶段 C 真实画像正式评测的冻结、一次性运行和报告工具",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    freeze = commands.add_parser("freeze", help="创建不可变冻结清单")
    freeze.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    freeze.set_defaults(handler=freeze_command)

    verify = commands.add_parser("verify", help="只读核验冻结清单")
    verify.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    verify.add_argument("--marker", type=Path, default=default_marker_path())
    verify.set_defaults(handler=verify_command)

    live = commands.add_parser("live", help="核验后占用一次性标记并进入原 live 入口")
    live.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    live.add_argument("--marker", type=Path, default=default_marker_path())
    live.add_argument("--keyword-retrieval", action="store_true")
    live.set_defaults(handler=live_command)

    report = commands.add_parser("report", help="从评分量表生成本地分维报告")
    report.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    report.add_argument("--marker", type=Path, default=default_marker_path())
    report.add_argument("--scores", type=Path, default=SCORING_TEMPLATE)
    report.add_argument("--run-log", type=Path, required=True)
    report.add_argument("--questions", type=Path, default=INITIAL_QUESTIONS)
    report.add_argument("--output", type=Path, default=DEFAULT_REPORT)
    report.add_argument("--markdown", type=Path, default=DEFAULT_MARKDOWN)
    report.set_defaults(handler=report_command)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except (FormalEvaluationError, FileExistsError, FileNotFoundError, OSError) as error:
        print(json.dumps({
            "status": "blocked",
            "error_type": type(error).__name__,
            "error_message": str(error)[:500],
        }, ensure_ascii=False, indent=2, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
