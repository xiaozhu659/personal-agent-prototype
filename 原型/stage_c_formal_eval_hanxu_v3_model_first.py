"""Model-first contract for Han Xu's confirmed v3 real-profile evaluation.

The model answers the frozen 20 questions before the participant exports an
answer file. Displayed answers are kept only under local AppData, never under
the project tree or in the run log. A separate offline comparison page can be
released after the participant has completed their own answers.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any, Mapping

import stage_c_formal_eval as base
import stage_c_formal_eval_hanxu_v3 as profile_contract


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROTOTYPE = PROJECT_ROOT / "原型"

EVALUATION_ID = "hanxu-v3-formal-model-first"
PROFILE_OWNER = profile_contract.PROFILE_OWNER
PROFILE_VERSION = profile_contract.PROFILE_VERSION
QUESTION_SET_ID = "stage-c-initial-20-v1"

MANIFEST_FORMAT = "stage-c-hanxu-v3-model-first-freeze-v1"
ANSWER_ARCHIVE_FORMAT = "stage-c-hanxu-v3-model-first-answers-v1"
MARKER_FORMAT = base.MARKER_FORMAT

DEFAULT_MANIFEST = (
    PROJECT_ROOT / "评测" / "准备" / "韩旭-v3-模型先答冻结-v1.json"
)

CODE_FILES = tuple(dict.fromkeys((
    *profile_contract.CODE_FILES,
    Path("原型/stage_c_formal_eval_hanxu_v3_model_first.py"),
    Path("原型/run_stage_c_hanxu_v3_model_first.py"),
    Path("原型/stage_c_hanxu_v3_compare.py"),
)))

FormalEvaluationError = base.FormalEvaluationError


def _project_root(root: Path | None) -> Path:
    return PROJECT_ROOT if root is None else root


def _relative_to_root(root: Path, path: Path) -> Path:
    if path.is_absolute():
        try:
            return path.resolve().relative_to(root.resolve())
        except ValueError:
            raise FormalEvaluationError(
                f"冻结输入位于项目目录之外：{path}"
            ) from None
    return path


def _hash_paths(root: Path, paths: tuple[Path, ...]) -> dict[str, str]:
    relative = tuple(_relative_to_root(root, path) for path in paths)
    return base.file_hashes(root, relative)


def _fixed_inputs(root: Path | None = None) -> tuple[Path, ...]:
    root = _project_root(root)
    return (
        profile_contract._resolve(root, profile_contract.INITIAL_QUESTIONS),
        profile_contract._resolve(root, profile_contract.PROFILE),
    )


def _outside_project(path: Path, *, label: str) -> Path:
    resolved = path.resolve()
    try:
        resolved.relative_to(PROJECT_ROOT.resolve())
    except ValueError:
        return resolved
    raise FormalEvaluationError(f"{label}不能写入项目工作树：{resolved}")


def build_manifest(root: Path | None = None) -> dict[str, Any]:
    root = _project_root(root)
    questions = profile_contract.question_path(root)
    profile = profile_contract.profile_path(root)
    scoring = profile_contract.scoring_template_path(root)
    base.read_question_metadata(questions)
    profile_details = profile_contract.validate_profile(profile)
    return {
        "format": MANIFEST_FORMAT,
        "evaluation_id": EVALUATION_ID,
        "profile_owner": PROFILE_OWNER,
        "profile_version": PROFILE_VERSION,
        "profile": profile_details,
        "frozen": True,
        "one_shot": True,
        "frozen_at": base._utc_now(),
        "code_files": _hash_paths(root, CODE_FILES),
        "fixed_inputs": _hash_paths(root, _fixed_inputs(root)),
        "scoring_schema": base.scoring_schema(scoring),
        "workflow_order": [
            "model_answers_sealed",
            "participant_answers_completed",
            "offline_comparison",
            "blind_scoring",
        ],
        "answer_files_included": False,
        "answer_files_read": False,
        "reserve_questions_read": False,
        "score_values_in_freeze": False,
        "model_answers_in_participant_materials": False,
        "model_answers_exposed_before_participant_completion": False,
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
        "model_answers_in_participant_materials",
        "model_answers_exposed_before_participant_completion",
    ):
        if manifest.get(field) is not False:
            raise FormalEvaluationError(f"冻结清单边界字段无效：{field}")
    if manifest.get("workflow_order") != [
        "model_answers_sealed",
        "participant_answers_completed",
        "offline_comparison",
        "blind_scoring",
    ]:
        raise FormalEvaluationError("冻结清单中的模型先答顺序无效")
    if manifest.get("code_files") != _hash_paths(root, CODE_FILES):
        raise FormalEvaluationError("冻结后运行代码发生变化")
    if manifest.get("fixed_inputs") != _hash_paths(root, _fixed_inputs(root)):
        raise FormalEvaluationError("冻结后题面或韩旭 v3 画像发生变化")
    details = profile_contract.validate_profile(
        profile_contract.profile_path(root)
    )
    if manifest.get("profile") != details:
        raise FormalEvaluationError("冻结清单中的画像合同与实测不一致")
    if manifest.get("scoring_schema") != base.scoring_schema(
        profile_contract.scoring_template_path(root)
    ):
        raise FormalEvaluationError("评分表结构发生变化")
    return manifest


def _local_appdata() -> Path:
    local = Path(
        os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")
    )
    return local / "DormAgent"


def default_marker_path() -> Path:
    return (
        _local_appdata()
        / "stage_c_hanxu_v3_model_first_evaluation_v1.marker"
    )


def default_run_log_path() -> Path:
    return _local_appdata() / "stage_c_hanxu_v3_model_first_runs.jsonl"


def default_answer_archive_path() -> Path:
    return (
        _local_appdata()
        / "hanxu_v3_model_first_model_answers_v1.json"
    )


def default_comparison_page_path() -> Path:
    return (
        _local_appdata()
        / "韩旭-v3-模型先答-匿名对照与盲评.html"
    )


def claim_one_shot_marker(
    path: Path,
    *,
    manifest_sha256: str,
) -> dict[str, Any]:
    if path.exists():
        raise FileExistsError(f"韩旭 v3 模型先答评测已运行或标记已存在：{path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise FileExistsError(
            f"韩旭 v3 模型先答评测已运行或标记已存在：{path}"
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
        raise FormalEvaluationError("一次性运行标记不属于韩旭 v3 模型先答评测")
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


def _expected_question_ids() -> tuple[str, ...]:
    return base.EXPECTED_QUESTION_IDS


def _validate_answer_items(
    items: list[Mapping[str, Any]],
    *,
    require_complete: bool,
) -> list[dict[str, str]]:
    expected_ids = set(_expected_question_ids())
    normalized: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    coverage: dict[str, set[str]] = {question_id: set() for question_id in expected_ids}
    for index, item in enumerate(items, start=1):
        if not isinstance(item, Mapping):
            raise FormalEvaluationError(f"模型回答封存第 {index} 项不是对象")
        question_id = item.get("question_id")
        condition = item.get("condition")
        code = item.get("blind_code", item.get("label"))
        answer = item.get("answer")
        if (
            question_id not in expected_ids
            or condition not in {"甲", "乙"}
            or code not in base.EXPECTED_BLIND_CODES
            or not isinstance(answer, str)
            or not answer.strip()
        ):
            raise FormalEvaluationError(f"模型回答封存第 {index} 项字段无效")
        key = (question_id, condition, code)
        if key in seen:
            raise FormalEvaluationError(f"模型回答封存出现重复项：{key}")
        seen.add(key)
        coverage[question_id].add(code)
        normalized.append({
            "question_id": question_id,
            "condition": condition,
            "blind_code": code,
            "answer": answer,
        })
    if require_complete:
        complete = (
            len(normalized) == 40
            and all(codes == {"K", "R"} for codes in coverage.values())
            and len({
                (item["question_id"], item["blind_code"])
                for item in normalized
            }) == 40
        )
        if not complete:
            raise FormalEvaluationError("模型回答封存尚未完整覆盖 20 题 × K/R")
    return normalized


class ModelAnswerArchive:
    """Write displayed answers atomically to a repository-external local file."""

    def __init__(
        self,
        path: Path,
        *,
        manifest_sha256: str,
        marker_claimed_at: str,
    ) -> None:
        self.path = _outside_project(path, label="模型回答封存")
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        if self.path.exists():
            raise FileExistsError(f"模型回答封存已存在：{self.path}")
        if temporary.exists():
            raise FileExistsError(f"模型回答封存临时文件已存在：{temporary}")
        if not manifest_sha256 or not marker_claimed_at:
            raise FormalEvaluationError("模型回答封存缺少冻结或运行绑定")
        self.manifest_sha256 = manifest_sha256
        self.marker_claimed_at = marker_claimed_at
        self.created_at = base._utc_now()
        self._items: list[dict[str, str]] = []

    def append(self, item: Mapping[str, Any]) -> None:
        self._items.append(dict(item))
        _validate_answer_items(self._items, require_complete=False)
        self._write(status="incomplete")

    def finalize(self, summary: Any) -> dict[str, Any]:
        complete = (
            getattr(summary, "status", "") == "completed"
            and getattr(summary, "completed_questions", 0) == 20
        )
        if complete:
            _validate_answer_items(self._items, require_complete=True)
        payload = self._write(status="complete" if complete else "incomplete")
        if not complete:
            payload["stopped_reason"] = str(
                getattr(summary, "reason_code", "") or ""
            )
            payload["completed_questions"] = int(
                getattr(summary, "completed_questions", 0) or 0
            )
            self._replace(payload)
        return payload

    def _payload(self, *, status: str) -> dict[str, Any]:
        normalized = _validate_answer_items(
            self._items,
            require_complete=(status == "complete"),
        )
        normalized.sort(
            key=lambda item: (
                base.EXPECTED_QUESTION_IDS.index(item["question_id"]),
                base.EXPECTED_BLIND_CODES.index(item["blind_code"]),
            )
        )
        return {
            "format": ANSWER_ARCHIVE_FORMAT,
            "evaluation_id": EVALUATION_ID,
            "profile_owner": PROFILE_OWNER,
            "profile_version": PROFILE_VERSION,
            "question_set_id": QUESTION_SET_ID,
            "manifest_sha256": self.manifest_sha256,
            "marker_claimed_at": self.marker_claimed_at,
            "created_at": self.created_at,
            "updated_at": base._utc_now(),
            "status": status,
            "participant_answers_read": False,
            "contains_api_key": False,
            "answers": normalized,
        }

    def _write(self, *, status: str) -> dict[str, Any]:
        payload = self._payload(status=status)
        self._replace(payload)
        return payload

    def _replace(self, payload: Mapping[str, Any]) -> None:
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with temporary.open("w", encoding="utf-8", newline="\n") as output:
                output.write(
                    json.dumps(
                        payload, ensure_ascii=False, indent=2, sort_keys=True,
                    )
                    + "\n"
                )
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, self.path)
        finally:
            if temporary.exists():
                temporary.unlink()


def read_answer_archive(
    path: Path,
    *,
    manifest_path: Path | None = None,
    require_complete: bool = True,
) -> dict[str, Any]:
    if not path.is_file():
        raise FormalEvaluationError(f"模型回答封存不存在：{path}")
    try:
        archive = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise FormalEvaluationError(f"模型回答封存无法读取：{error}") from None
    if not isinstance(archive, dict):
        raise FormalEvaluationError("模型回答封存格式无效")
    identity = (
        archive.get("format") == ANSWER_ARCHIVE_FORMAT
        and archive.get("evaluation_id") == EVALUATION_ID
        and archive.get("profile_owner") == PROFILE_OWNER
        and archive.get("profile_version") == PROFILE_VERSION
        and archive.get("question_set_id") == QUESTION_SET_ID
    )
    if not identity:
        raise FormalEvaluationError("模型回答封存身份或格式无效")
    if (
        archive.get("participant_answers_read") is not False
        or archive.get("contains_api_key") is not False
    ):
        raise FormalEvaluationError("模型回答封存边界字段无效")
    if manifest_path is not None and (
        archive.get("manifest_sha256") != base._sha256(manifest_path)
    ):
        raise FormalEvaluationError("模型回答封存与当前冻结清单不匹配")
    status = archive.get("status")
    if status not in {"incomplete", "complete"}:
        raise FormalEvaluationError("模型回答封存状态无效")
    if require_complete and status != "complete":
        raise FormalEvaluationError("模型回答封存尚未完成；不能进入对照")
    raw_answers = archive.get("answers")
    if not isinstance(raw_answers, list):
        raise FormalEvaluationError("模型回答封存 answers 字段无效")
    normalized = _validate_answer_items(
        raw_answers,
        require_complete=(status == "complete"),
    )
    checked = dict(archive)
    checked["answers"] = normalized
    return checked


def live_command(args: argparse.Namespace) -> int:
    manifest_path = args.manifest.resolve()
    marker_path = args.marker.resolve()
    answers_path = _outside_project(args.answers, label="模型回答封存")
    verify_manifest(manifest_path)
    temporary = answers_path.with_suffix(answers_path.suffix + ".tmp")
    if answers_path.exists() or temporary.exists():
        raise FileExistsError(f"模型回答封存或临时文件已存在：{answers_path}")
    print(json.dumps({
        "warning": (
            "一次性标记将在输入 LIVE 和 API Key 前占用；取消也会退役本轮。"
            "模型回答完成后只封存在仓库外的本机路径，"
            "韩旭提交自己的答案前不得查看或发送模型回答。"
        ),
        "manifest": str(manifest_path),
        "marker": str(marker_path),
        "run_log": str(default_run_log_path()),
        "model_answers_archive": str(answers_path),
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
        str(PROTOTYPE / "run_stage_c_hanxu_v3_model_first.py"),
        "--live",
        "--manifest",
        str(manifest_path),
        "--marker",
        str(marker_path),
        "--answers",
        str(answers_path),
    ]
    if args.keyword_retrieval:
        command.append("--keyword-retrieval")
    return subprocess.call(command, cwd=PROJECT_ROOT)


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
        "model_answers_in_participant_materials": False,
        "answer_files_included": False,
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def verify_command(args: argparse.Namespace) -> int:
    manifest = verify_manifest(args.manifest.resolve())
    marker = args.marker.resolve()
    answers = args.answers.resolve()
    print(json.dumps({
        "status": "verified",
        "manifest": str(args.manifest.resolve()),
        "manifest_sha256": base._sha256(args.manifest.resolve()),
        "profile_owner": PROFILE_OWNER,
        "profile_version": PROFILE_VERSION,
        "profile": manifest["profile"],
        "marker": str(marker),
        "marker_exists": marker.exists(),
        "model_answers_archive": str(answers),
        "model_answers_archive_exists": answers.exists(),
        "one_shot": manifest["one_shot"],
        "answer_files_read": False,
        "reserve_questions_read": False,
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def comparison_page_command(args: argparse.Namespace) -> int:
    from stage_c_hanxu_v3_compare import write_comparison_page

    archive = read_answer_archive(
        args.answers.resolve(),
        manifest_path=args.manifest.resolve(),
        require_complete=True,
    )
    output = write_comparison_page(
        archive,
        args.output.resolve(),
    )
    print(json.dumps({
        "status": "comparison_page_ready",
        "output": str(output),
        "contains_model_answers": True,
        "contains_participant_answers": False,
        "warning": (
            "该文件包含模型回答。只能在确认韩旭本人已完成并保存私人作答后发送；"
            "页面不联网，本人载入自己的私人 JSON 后才显示对照。"
        ),
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "韩旭 v3 模型先答评测：冻结、一次性运行及离线对照页"
        ),
    )
    commands = parser.add_subparsers(dest="command", required=True)

    freeze = commands.add_parser("freeze", help="创建模型先答合同")
    freeze.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    freeze.set_defaults(handler=freeze_command)

    verify = commands.add_parser("verify", help="只读核验模型先答合同")
    verify.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    verify.add_argument("--marker", type=Path, default=default_marker_path())
    verify.add_argument(
        "--answers", type=Path, default=default_answer_archive_path(),
    )
    verify.set_defaults(handler=verify_command)

    live = commands.add_parser(
        "live", help="核验后占用一次性标记并先运行模型回答",
    )
    live.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    live.add_argument("--marker", type=Path, default=default_marker_path())
    live.add_argument(
        "--answers", type=Path, default=default_answer_archive_path(),
    )
    live.add_argument("--keyword-retrieval", action="store_true")
    live.set_defaults(handler=live_command)

    page = commands.add_parser(
        "comparison-page",
        help="本人提交答案后，从本机模型回答封存生成离线对照盲评页",
    )
    page.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    page.add_argument(
        "--answers", type=Path, default=default_answer_archive_path(),
    )
    page.add_argument(
        "--output", type=Path, default=default_comparison_page_path(),
    )
    page.set_defaults(handler=comparison_page_command)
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
