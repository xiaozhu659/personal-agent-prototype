"""Freeze, guard, and report the formal Han Xu v3 real-profile evaluation.

This contract is intentionally separate from the legacy v1 formal evaluation.
It binds the already-confirmed Han Xu v3 database while keeping answer files
and reserve questions out of every freeze and reporting path.
"""

from __future__ import annotations

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from typing import Any, Mapping

from profile_fields import Entry
import stage_c_formal_eval as base


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROTOTYPE = PROJECT_ROOT / "原型"

EVALUATION_ID = "hanxu-v3-formal"
PROFILE_OWNER = "韩旭"
PROFILE_VERSION = "v3"
EXPECTED_PROFILE_ENTRY_COUNT = 256
EXPECTED_PROFILE_SHA256 = (
    "34EDDB997BDEAAF727ED42235AAED8B75FEBF57883B5C2110DDBD6CDE57561EC"
)

MANIFEST_FORMAT = "stage-c-hanxu-v3-formal-evaluation-freeze-v1"
REPORT_FORMAT = "stage-c-hanxu-v3-formal-evaluation-report-v1"
MARKER_FORMAT = base.MARKER_FORMAT

INITIAL_QUESTIONS = (
    PROJECT_ROOT / "留出" / "题面" / "阶段C-首轮20题-v1.md"
)
PROFILE = (
    PROJECT_ROOT
    / "画像"
    / "人物"
    / "韩旭"
    / "画像库-v3-本人已确认.sqlite3"
)
SCORING_TEMPLATE = (
    PROJECT_ROOT / "评测" / "准备" / "阶段C-评分模板-v1.csv"
)
DEFAULT_MANIFEST = (
    PROJECT_ROOT / "评测" / "准备" / "韩旭-v3-正式评测冻结-v1.json"
)
DEFAULT_REPORT = (
    PROJECT_ROOT / "评测" / "准备" / "韩旭-v3-正式评测报告-v1.json"
)
DEFAULT_MARKDOWN = (
    PROJECT_ROOT / "评测" / "准备" / "韩旭-v3-正式评测报告-v1.md"
)

CODE_FILES = tuple(dict.fromkeys((
    *base.CODE_FILES,
    Path("原型/stage_c_formal_eval_hanxu_v3.py"),
    Path("原型/run_stage_c_hanxu_v3.py"),
)))

FormalEvaluationError = base.FormalEvaluationError


def _relative_to_root(root: Path, path: Path) -> Path:
    if path.is_absolute():
        try:
            return path.resolve().relative_to(root.resolve())
        except ValueError:
            raise FormalEvaluationError(
                f"冻结输入位于项目目录之外：{path}"
            ) from None
    return path


def _resolve(root: Path, path: Path) -> Path:
    return root / _relative_to_root(root, path)


def _project_root(root: Path | None) -> Path:
    return PROJECT_ROOT if root is None else root


def _hash_paths(root: Path, paths: tuple[Path, ...]) -> dict[str, str]:
    relative = tuple(_relative_to_root(root, path) for path in paths)
    return base.file_hashes(root, relative)


def question_path(root: Path | None = None) -> Path:
    return _resolve(_project_root(root), INITIAL_QUESTIONS)


def profile_path(root: Path | None = None) -> Path:
    return _resolve(_project_root(root), PROFILE)


def scoring_template_path(root: Path | None = None) -> Path:
    return _resolve(_project_root(root), SCORING_TEMPLATE)


def validate_profile(path: Path) -> dict[str, Any]:
    """Verify the exact confirmed v3 profile without returning its contents."""
    sidecars = [
        Path(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal")
    ]
    if not path.is_file():
        raise FormalEvaluationError(f"韩旭 v3 画像不存在：{path}")
    if any(sidecar.exists() for sidecar in sidecars):
        raise FormalEvaluationError("韩旭 v3 画像存在 SQLite 伴随文件；停止")
    digest = base._sha256(path)
    if digest != EXPECTED_PROFILE_SHA256:
        raise FormalEvaluationError("韩旭 v3 画像哈希与冻结合同不一致")
    uri = path.resolve().as_uri() + "?mode=ro&immutable=1"
    try:
        with closing(sqlite3.connect(uri, uri=True)) as database:
            database.row_factory = sqlite3.Row
            integrity_row = database.execute(
                "PRAGMA integrity_check"
            ).fetchone()
            if integrity_row is None or integrity_row[0] != "ok":
                raise FormalEvaluationError("韩旭 v3 画像完整性校验失败")
            entries = [
                Entry(**dict(row))
                for row in database.execute("SELECT * FROM entries")
            ]
    except FormalEvaluationError:
        raise
    except (sqlite3.Error, TypeError, ValueError) as error:
        raise FormalEvaluationError(
            f"韩旭 v3 画像无法读取或结构无效：{type(error).__name__}"
        ) from None

    if len(entries) != EXPECTED_PROFILE_ENTRY_COUNT:
        raise FormalEvaluationError(
            "韩旭 v3 画像条目数与冻结合同不一致"
        )
    confirmed = sum(entry.status == "用户确认" for entry in entries)
    if confirmed != len(entries):
        raise FormalEvaluationError(
            "韩旭 v3 画像仍含未确认条目；不能进入正式评测"
        )
    for index, entry in enumerate(entries, start=1):
        try:
            entry.validate()
        except ValueError:
            raise FormalEvaluationError(
                f"韩旭 v3 画像第 {index} 条未通过条目合同校验"
            ) from None
    return {
        "owner": PROFILE_OWNER,
        "version": PROFILE_VERSION,
        "sha256": digest,
        "entry_count": len(entries),
        "confirmed_entry_count": confirmed,
        "status_counts": {"用户确认": confirmed},
        "integrity_check": "ok",
    }


def build_manifest(root: Path | None = None) -> dict[str, Any]:
    root = _project_root(root)
    questions = question_path(root)
    profile = profile_path(root)
    scoring = scoring_template_path(root)
    base.read_question_metadata(questions)
    profile_contract = validate_profile(profile)
    fixed_inputs = _hash_paths(root, (INITIAL_QUESTIONS, PROFILE))
    return {
        "format": MANIFEST_FORMAT,
        "evaluation_id": EVALUATION_ID,
        "profile_owner": PROFILE_OWNER,
        "profile_version": PROFILE_VERSION,
        "profile": profile_contract,
        "frozen": True,
        "one_shot": True,
        "frozen_at": base._utc_now(),
        "code_files": _hash_paths(root, CODE_FILES),
        "fixed_inputs": fixed_inputs,
        "scoring_schema": base.scoring_schema(scoring),
        "answer_files_included": False,
        "answer_files_read": False,
        "reserve_questions_read": False,
        "score_values_in_freeze": False,
    }


def write_manifest(
    path: Path,
    root: Path | None = None,
) -> dict[str, Any]:
    manifest = build_manifest(root)
    base._write_json_atomic(path, manifest)
    return manifest


def verify_manifest(
    path: Path,
    root: Path | None = None,
) -> dict[str, Any]:
    root = _project_root(root)
    if not path.is_file():
        raise FormalEvaluationError(f"冻结清单不存在：{path}")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise FormalEvaluationError(f"冻结清单无法读取：{error}") from None
    if not isinstance(manifest, dict):
        raise FormalEvaluationError("冻结清单格式无效")
    identity = (
        manifest.get("format") == MANIFEST_FORMAT
        and manifest.get("evaluation_id") == EVALUATION_ID
        and manifest.get("profile_owner") == PROFILE_OWNER
        and manifest.get("profile_version") == PROFILE_VERSION
        and manifest.get("frozen") is True
        and manifest.get("one_shot") is True
    )
    if not identity:
        raise FormalEvaluationError("冻结清单身份或格式无效")
    for field in (
        "answer_files_included",
        "answer_files_read",
        "reserve_questions_read",
        "score_values_in_freeze",
    ):
        if manifest.get(field) is not False:
            raise FormalEvaluationError(f"冻结清单边界字段无效：{field}")
    if manifest.get("code_files") != _hash_paths(root, CODE_FILES):
        raise FormalEvaluationError("冻结后运行代码发生变化")
    if manifest.get("fixed_inputs") != _hash_paths(
        root, (INITIAL_QUESTIONS, PROFILE)
    ):
        raise FormalEvaluationError("冻结后题面或韩旭 v3 画像发生变化")
    profile_contract = validate_profile(profile_path(root))
    if manifest.get("profile") != profile_contract:
        raise FormalEvaluationError("冻结清单中的画像合同与实测不一致")
    if manifest.get("scoring_schema") != base.scoring_schema(
        scoring_template_path(root)
    ):
        raise FormalEvaluationError("评分表结构发生变化")
    return manifest


def default_marker_path() -> Path:
    local = Path(
        os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")
    )
    return (
        local
        / "DormAgent"
        / "stage_c_hanxu_v3_formal_evaluation_v1.marker"
    )


def default_run_log_path() -> Path:
    local = Path(
        os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")
    )
    return local / "DormAgent" / "stage_c_hanxu_v3_runs.jsonl"


def claim_one_shot_marker(
    path: Path,
    *,
    manifest_sha256: str,
) -> dict[str, Any]:
    if path.exists():
        raise FileExistsError(f"韩旭 v3 正式评测已运行或标记已存在：{path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise FileExistsError(
            f"韩旭 v3 正式评测已运行或标记已存在：{path}"
        ) from None
    payload = {
        "format": MARKER_FORMAT,
        "evaluation_id": EVALUATION_ID,
        "profile_owner": PROFILE_OWNER,
        "profile_version": PROFILE_VERSION,
        "status": "consumed",
        "manifest_sha256": manifest_sha256,
        "claimed_at": base._utc_now(),
    }
    try:
        os.write(
            descriptor,
            json.dumps(
                payload, ensure_ascii=False, sort_keys=True,
            ).encode("utf-8"),
        )
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    return payload


def read_owned_marker(
    path: Path,
    *,
    manifest_path: Path | None = None,
    manifest_sha256: str | None = None,
) -> dict[str, Any]:
    marker = base.read_marker(path)
    if (
        marker.get("evaluation_id") != EVALUATION_ID
        or marker.get("profile_owner") != PROFILE_OWNER
        or marker.get("profile_version") != PROFILE_VERSION
    ):
        raise FormalEvaluationError("一次性运行标记不属于韩旭 v3 正式评测")
    expected_sha256 = (
        manifest_sha256
        if manifest_sha256 is not None
        else base._sha256(manifest_path)
        if manifest_path is not None
        else None
    )
    if expected_sha256 is not None and (
        marker.get("manifest_sha256") != expected_sha256
    ):
        raise FormalEvaluationError("一次性运行标记与当前冻结清单不匹配")
    return marker


def load_condition_mappings(
    run_log: Path,
    marker_path: Path,
    manifest_path: Path,
) -> dict[tuple[str, str], base.RunObservation]:
    read_owned_marker(marker_path, manifest_path=manifest_path)
    return base.load_condition_mappings(run_log, marker_path)


def build_report(
    *,
    scores: base.ScoreSet,
    mappings: Mapping[tuple[str, str], base.RunObservation],
    categories: Mapping[str, str],
    manifest_path: Path,
    marker_path: Path,
) -> dict[str, Any]:
    report = base.build_report(
        scores=scores,
        mappings=mappings,
        categories=categories,
        manifest_path=manifest_path,
        marker_path=marker_path,
    )
    report["format"] = REPORT_FORMAT
    report["evaluation"] = {
        "id": EVALUATION_ID,
        "profile_owner": PROFILE_OWNER,
        "profile_version": PROFILE_VERSION,
        "profile_sha256": EXPECTED_PROFILE_SHA256,
        "profile_entry_count": EXPECTED_PROFILE_ENTRY_COUNT,
    }
    return report


def render_markdown(report: Mapping[str, Any]) -> str:
    rendered = base.render_markdown(report)
    rendered = rendered.replace(
        "# 阶段 C 正式评测报告",
        "# 韩旭 v3 正式评测报告",
        1,
    )
    return rendered.replace(
        "- 评分数：",
        (
            f"- 被测者：{PROFILE_OWNER}\n"
            f"- 画像版本：{PROFILE_VERSION}（{EXPECTED_PROFILE_ENTRY_COUNT} 条，"
            "全部本人确认）\n"
            f"- 画像 SHA-256：`{EXPECTED_PROFILE_SHA256}`\n"
            "- 评分数："
        ),
        1,
    )


def freeze_command(args: argparse.Namespace) -> int:
    manifest = write_manifest(args.manifest.resolve())
    print(json.dumps({
        "status": "frozen",
        "manifest": str(args.manifest.resolve()),
        "manifest_sha256": base._sha256(args.manifest.resolve()),
        "profile_owner": PROFILE_OWNER,
        "profile_version": PROFILE_VERSION,
        "profile": manifest["profile"],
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
        "manifest_sha256": base._sha256(args.manifest.resolve()),
        "profile_owner": PROFILE_OWNER,
        "profile_version": PROFILE_VERSION,
        "profile": manifest["profile"],
        "marker": str(marker),
        "marker_exists": marker.exists(),
        "one_shot": manifest["one_shot"],
        "answer_files_read": False,
        "reserve_questions_read": False,
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def live_command(args: argparse.Namespace) -> int:
    manifest_path = args.manifest.resolve()
    marker_path = args.marker.resolve()
    verify_manifest(manifest_path)
    print(json.dumps({
        "warning": (
            "一次性标记将在输入 LIVE 和 API Key 前占用；"
            "取消也会退役本轮韩旭 v3 正式评测。"
        ),
        "manifest": str(manifest_path),
        "marker": str(marker_path),
        "run_log": str(default_run_log_path()),
        "profile_owner": PROFILE_OWNER,
        "profile_version": PROFILE_VERSION,
        "answer_files_read": False,
        "reserve_questions_read": False,
    }, ensure_ascii=False, indent=2, sort_keys=True))
    claim_one_shot_marker(
        marker_path,
        manifest_sha256=base._sha256(manifest_path),
    )
    command = [
        sys.executable,
        "-B",
        "-X",
        "utf8",
        str(PROTOTYPE / "run_stage_c_hanxu_v3.py"),
        "--live",
        "--manifest",
        str(manifest_path),
        "--marker",
        str(marker_path),
    ]
    if args.keyword_retrieval:
        command.append("--keyword-retrieval")
    return subprocess.call(command, cwd=PROJECT_ROOT)


def report_command(args: argparse.Namespace) -> int:
    manifest_path = args.manifest.resolve()
    marker_path = args.marker.resolve()
    verify_manifest(manifest_path)
    scores = base.read_scores(args.scores.resolve(), require_complete=True)
    mappings = load_condition_mappings(
        args.run_log.resolve(),
        marker_path,
        manifest_path,
    )
    categories = base.read_question_metadata(
        args.questions.resolve()
    )
    report = build_report(
        scores=scores,
        mappings=mappings,
        categories=categories,
        manifest_path=manifest_path,
        marker_path=marker_path,
    )
    base._write_json_atomic(args.output.resolve(), report)
    base._write_markdown_atomic(
        args.markdown.resolve(),
        render_markdown(report),
    )
    print(json.dumps({
        "status": "reported",
        "output": str(args.output.resolve()),
        "markdown": str(args.markdown.resolve()),
        "profile_owner": PROFILE_OWNER,
        "profile_version": PROFILE_VERSION,
        "by_condition": report["by_condition"],
        "diagnosis_counts": report["diagnosis_counts"],
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "韩旭 v3 本人已确认画像的正式评测冻结、一次性运行和报告工具"
        ),
    )
    commands = parser.add_subparsers(dest="command", required=True)

    freeze = commands.add_parser("freeze", help="创建不可变冻结清单")
    freeze.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    freeze.set_defaults(handler=freeze_command)

    verify = commands.add_parser("verify", help="只读核验冻结清单")
    verify.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    verify.add_argument("--marker", type=Path, default=default_marker_path())
    verify.set_defaults(handler=verify_command)

    live = commands.add_parser(
        "live",
        help="核验后占用一次性标记并进入韩旭 v3 专用 live 入口",
    )
    live.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    live.add_argument("--marker", type=Path, default=default_marker_path())
    live.add_argument("--keyword-retrieval", action="store_true")
    live.set_defaults(handler=live_command)

    report = commands.add_parser(
        "report",
        help="从评分量表生成本地分维报告",
    )
    report.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    report.add_argument("--marker", type=Path, default=default_marker_path())
    report.add_argument("--scores", type=Path, default=SCORING_TEMPLATE)
    report.add_argument(
        "--run-log",
        type=Path,
        default=default_run_log_path(),
    )
    report.add_argument("--questions", type=Path, default=INITIAL_QUESTIONS)
    report.add_argument("--output", type=Path, default=DEFAULT_REPORT)
    report.add_argument("--markdown", type=Path, default=DEFAULT_MARKDOWN)
    report.set_defaults(handler=report_command)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except (
        FormalEvaluationError,
        FileExistsError,
        FileNotFoundError,
        OSError,
    ) as error:
        print(json.dumps({
            "status": "blocked",
            "error_type": type(error).__name__,
            "error_message": str(error)[:500],
        }, ensure_ascii=False, indent=2, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
