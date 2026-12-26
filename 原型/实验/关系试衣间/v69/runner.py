"""Default-closed real runner for one reviewed v67 counterfactual branch.

The public live entry requires the exact reserved authorization marker and an
explicit saved-credential choice before it reaches the frozen v65 transport
pipeline. Importing this module, reading status, or running injected fixtures
never reads a saved credential or opens a real network connection.
"""

from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import sys
import threading
from typing import Any, Callable, Iterator


HERE = Path(__file__).resolve().parent
RELATIONSHIP = HERE.parent
PROJECT = HERE.parents[3]
for directory in (
    RELATIONSHIP,
    RELATIONSHIP / "v65",
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from v65 import run_v65  # noqa: E402
from v65 import adapters_v65 as adapters  # noqa: E402
from v65 import live_case as v65_live_case  # noqa: E402
from v65.evidence_vault import canonical_sha256  # noqa: E402
from v65.fake_transport import (  # noqa: E402
    FixtureHttpTransport,
    add_fixture_public_condition,
)
from v65.targeted_case_v65 import (  # noqa: E402
    TARGET_CASE_ID,
    build_targeted_cases,
)
from v67.branch_runtime import BranchError, BranchStore  # noqa: E402
from v68.preparation import (  # noqa: E402
    AUTHORIZATION_MARKER_RESERVED,
    V67_FREEZE_FILE_SHA256,
    V67_FREEZE_INTERNAL_SHA256,
    verify_v67_release,
)


AUTHORIZATION_MARKER = AUTHORIZATION_MARKER_RESERVED
BRANCH_ID = "V67BR-2526DD4C4EDC"
BRANCH_ARTIFACT_SHA256 = (
    "66f3ae41d138e7cd3eee9bd0de070c245dbb276f9777cc8dbc6d2d2be691550b"
)
PUBLIC_CONDITION = (
    "共享提醒板只记录双方已经同意公开的复习备忘，"
    "不把任何人的私人安排写上去。"
)
PARENT_CASE_ID = "V65LIVE-COND"
PARENT_ARTIFACT_SHA256 = (
    "797e3cdd8cdead382429315893b373129768c781c51702646fceb2e2a7fe93b4"
)
SOURCE_CASE_ID = TARGET_CASE_ID
LIVE_CASE_ID = "V69LIVE-BRANCH-2526DD4C4EDC"
CHECKPOINT_ID = "before:life-entry-0002"

V68_FREEZE_FILE_SHA256 = (
    "90179e7b45e39c0fb22af6322344b1883d24edf3387ee0349c41dee41d207dae"
)
V68_FREEZE_INTERNAL_SHA256 = (
    "a58c9936cb59adffdd66f1d68dc881c35076a9602569dc34cd777c1b0e96a48d"
)
PROPOSAL_RELATIVE = Path(
    "artifacts/human-branch-proposal-2526dd4c4edc-v1.json"
)
PROPOSAL_FILE_SHA256 = (
    "c932f4d6529e81fd38f0a97599a76d7fb1ce90294037b98890e9ef1b07bfdb48"
)
PROPOSAL_INTERNAL_SHA256 = (
    "35a3ed1016c92da0615fe8aaf01e667fb396d27e56b575c79fac0ed1859ae3f2"
)
REVIEW_RELATIVE = Path("artifacts/human-branch-review-v1.json")
REVIEW_FILE_SHA256 = (
    "6feb54b5de68bc37464885f1907395ec8ca184dcacbbf5a54f5f4583e8c2f0a1"
)

FREEZE_SCHEMA = "relationship-fitting-room-v69-development-freeze-v1"
REPORT_SCHEMA = "relationship-fitting-room-v69-branch-live-report-v1"
OFFLINE_REHEARSAL_SCHEMA = (
    "relationship-fitting-room-v69-offline-rehearsal-v1"
)

MAX_DECISIONS = 4
MAX_CALLS_PER_PORT = 4
MAX_EXTERNAL_CALLS = 16
REQUEST_CEILING_BYTES = 65_536
COMBINED_RESERVATION_CNY = "7.129728"
PROGRAM_HARD_CAP_CNY = "8.00"

_PIPELINE_LOCK = threading.RLock()


class RunError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ExecutionResult:
    report: dict[str, Any]
    case: dict[str, Any] | None


def utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_new(path: Path, value: object) -> None:
    encoded = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(encoded)


def _local_root() -> Path:
    local = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME")
    base = Path(local) if local else Path.home() / ".local" / "share"
    return base / "DormAgent"


def default_ledger_paths() -> tuple[Path, Path, Path, Path]:
    root = _local_root()
    return (
        root / "v69_decision_generation_budget_ledger.json",
        root / "v69_decision_reviewer_budget_ledger.json",
        root / "v69_expression_generation_budget_ledger.json",
        root / "v69_expression_reviewer_budget_ledger.json",
    )


def default_database_path() -> Path:
    return _local_root() / "relationship-fitting-room-v69-live-branches.sqlite3"


def plan() -> dict[str, Any]:
    return {
        "schema": "relationship-fitting-room-v69-one-branch-live-plan-v1",
        "case_count": 1,
        "source_branch_id": BRANCH_ID,
        "source_branch_artifact_sha256": BRANCH_ARTIFACT_SHA256,
        "parent_case_id": PARENT_CASE_ID,
        "parent_artifact_sha256": PARENT_ARTIFACT_SHA256,
        "checkpoint_id": CHECKPOINT_ID,
        "source_case_id": SOURCE_CASE_ID,
        "archived_case_id": LIVE_CASE_ID,
        "model_id": adapters.MODEL_ID,
        "public_condition": PUBLIC_CONDITION,
        "planned_max_decisions": MAX_DECISIONS,
        "planned_max_calls_by_port": {
            "decision_generation": MAX_CALLS_PER_PORT,
            "decision_review": MAX_CALLS_PER_PORT,
            "expression_generation": MAX_CALLS_PER_PORT,
            "expression_review": MAX_CALLS_PER_PORT,
        },
        "max_external_model_calls": MAX_EXTERNAL_CALLS,
        "request_byte_ceiling_each": REQUEST_CEILING_BYTES,
        "combined_conservative_reservation_cny": COMBINED_RESERVATION_CNY,
        "program_hard_cap_cny": PROGRAM_HARD_CAP_CNY,
        "automatic_retry_allowed": False,
        "repair_or_rewrite_allowed": False,
        "scope_expansion_allowed": False,
        "failure_closes_run": True,
        "outcome_prescribed": False,
        "authorization_marker_reserved": AUTHORIZATION_MARKER,
        "real_authorization_granted": False,
        "saved_key_read": False,
        "real_profile_in_scope": False,
        "formal_holdout_in_scope": False,
    }


def verify_v68_release() -> dict[str, Any]:
    root = RELATIONSHIP / "v68"
    path = root / "artifacts" / "development-freeze-v1.json"
    try:
        actual_file = _file_sha256(path)
        freeze = json.loads(path.read_text(encoding="utf-8"))
    except Exception as error:
        raise RunError(
            "无法读取 v68 授权准备冻结",
            code="V68_RELEASE_UNAVAILABLE",
        ) from error
    if actual_file != V68_FREEZE_FILE_SHA256:
        raise RunError("v68 冻结文件字节摘要已变化", code="V68_RELEASE_DRIFT")
    if not isinstance(freeze, dict):
        raise RunError("v68 冻结结构无效", code="V68_RELEASE_DRIFT")
    material = deepcopy(freeze)
    stored = material.pop("freeze_sha256", None)
    if (
        stored != V68_FREEZE_INTERNAL_SHA256
        or canonical_sha256(material) != stored
    ):
        raise RunError("v68 冻结内部摘要不符", code="V68_RELEASE_DRIFT")
    for relative, expected in freeze.get("source_hashes", {}).items():
        path = RELATIONSHIP / relative
        if not path.is_file() or _file_sha256(path) != expected:
            raise RunError(
                f"v68 冻结源码已变化：{relative}",
                code="V68_RELEASE_DRIFT",
            )
    for relative, expected in freeze.get("artifact_file_sha256", {}).items():
        path = root / relative
        if not path.is_file() or _file_sha256(path) != expected:
            raise RunError(
                f"v68 冻结产物已变化：{relative}",
                code="V68_RELEASE_DRIFT",
            )
    boundary = freeze.get("execution_boundary", {})
    if (
        boundary.get("real_authorization_granted") is not False
        or boundary.get("execution_allowed") is not False
        or boundary.get("live_runner_available") is not False
    ):
        raise RunError("v68 冻结边界无效", code="V68_RELEASE_DRIFT")
    try:
        dependency = verify_v67_release()
    except Exception as error:
        raise RunError(
            "v68 依赖的 v65/v67 冻结校验失败",
            code="UPSTREAM_RELEASE_DRIFT",
        ) from error
    if (
        freeze["release_bindings"]["v67"]["freeze_file_sha256"]
        != V67_FREEZE_FILE_SHA256
        or freeze["release_bindings"]["v67"]["freeze_internal_sha256"]
        != V67_FREEZE_INTERNAL_SHA256
        or dependency.get("file_sha256") != V67_FREEZE_FILE_SHA256
    ):
        raise RunError("v68 上游冻结绑定不符", code="V68_RELEASE_DRIFT")
    return {
        "ok": True,
        "file_sha256": actual_file,
        "freeze_sha256": stored,
        "dependency": dependency,
    }


def verify_proposal() -> dict[str, Any]:
    path = RELATIONSHIP / "v68" / PROPOSAL_RELATIVE
    try:
        actual_file = _file_sha256(path)
        proposal = json.loads(path.read_text(encoding="utf-8"))
    except Exception as error:
        raise RunError(
            "无法读取负责人分支授权建议",
            code="PROPOSAL_UNAVAILABLE",
        ) from error
    if actual_file != PROPOSAL_FILE_SHA256:
        raise RunError("授权建议文件字节摘要已变化", code="PROPOSAL_DRIFT")
    if not isinstance(proposal, dict):
        raise RunError("授权建议结构无效", code="PROPOSAL_DRIFT")
    material = deepcopy(proposal)
    stored = material.pop("proposal_sha256", None)
    if (
        stored != PROPOSAL_INTERNAL_SHA256
        or canonical_sha256(material) != stored
    ):
        raise RunError("授权建议内部摘要不符", code="PROPOSAL_DRIFT")
    expected_plan = plan()
    checks = (
        proposal.get("source_branch", {}).get("branch_id") == BRANCH_ID,
        proposal.get("source_branch", {}).get("artifact_sha256")
        == BRANCH_ARTIFACT_SHA256,
        proposal.get("human_choice", {}).get("actor") == "human_operator",
        proposal.get("human_choice", {}).get("user_supplied") is True,
        proposal.get("human_choice", {}).get("public_condition")
        == PUBLIC_CONDITION,
        proposal.get("human_choice", {}).get("only_public_condition_changed")
        is True,
        proposal.get("parent", {}).get("case_id") == PARENT_CASE_ID,
        proposal.get("parent", {}).get("artifact_sha256")
        == PARENT_ARTIFACT_SHA256,
        proposal.get("parent", {}).get("checkpoint_id") == CHECKPOINT_ID,
        proposal.get("plan", {}).get("model_id") == adapters.MODEL_ID,
        proposal.get("plan", {}).get("planned_max_decisions")
        == MAX_DECISIONS,
        proposal.get("plan", {}).get("max_external_model_calls")
        == MAX_EXTERNAL_CALLS,
        proposal.get("plan", {}).get("combined_conservative_reservation_cny")
        == COMBINED_RESERVATION_CNY,
        proposal.get("plan", {}).get("program_hard_cap_cny")
        == PROGRAM_HARD_CAP_CNY,
        proposal.get("plan", {}).get("automatic_retry_allowed") is False,
        proposal.get("plan", {}).get("repair_or_rewrite_allowed") is False,
        proposal.get("plan", {}).get("scope_expansion_allowed") is False,
        proposal.get("plan", {}).get("failure_closes_run") is True,
        proposal.get("authorization", {}).get("marker_reserved")
        == AUTHORIZATION_MARKER,
        proposal.get("authorization", {}).get("real_authorization_granted")
        is False,
        proposal.get("authorization", {}).get("live_runner_available")
        is False,
        proposal.get("authorization", {}).get("execution_allowed") is False,
        proposal.get("release_binding", {}).get(
            "v67_release_verified_strictly"
        )
        is True,
        proposal.get("real_profile_in_scope") is False,
        proposal.get("formal_holdout_in_scope") is False,
    )
    if not all(checks):
        raise RunError("授权建议范围与 v69 固定计划不符", code="PROPOSAL_DRIFT")
    # Keep the exact proposal values in one place while the public plan uses
    # v69 labels. The shared limits above are checked independently.
    if expected_plan["model_id"] != proposal["plan"]["model_id"]:
        raise RunError("模型绑定不符", code="PROPOSAL_DRIFT")
    return {
        "ok": True,
        "file_sha256": actual_file,
        "proposal_sha256": stored,
        "branch_id": BRANCH_ID,
        "public_condition": PUBLIC_CONDITION,
    }


def verify_review() -> dict[str, Any]:
    path = RELATIONSHIP / "v68" / REVIEW_RELATIVE
    try:
        actual_file = _file_sha256(path)
        review = json.loads(path.read_text(encoding="utf-8"))
    except Exception as error:
        raise RunError("无法读取负责人分支审阅记录", code="REVIEW_UNAVAILABLE") from error
    if actual_file != REVIEW_FILE_SHA256:
        raise RunError("负责人分支审阅记录已变化", code="REVIEW_DRIFT")
    if (
        not isinstance(review, dict)
        or review.get("schema")
        != "relationship-fitting-room-v68-human-branch-review-v1"
        or review.get("reviewer_role") != "project_owner"
        or review.get("owner_statement") != "符合预期"
        or review.get("conclusion")
        != "accepted_as_expected_for_next_offline_step"
        or review.get("reported_severe_concern") is not False
        or review.get("branch", {}).get("branch_id") != BRANCH_ID
        or review.get("branch", {}).get("artifact_sha256")
        != BRANCH_ARTIFACT_SHA256
        or review.get("branch", {}).get("condition") != PUBLIC_CONDITION
        or review.get("live_authorization_granted") is not False
        or review.get("saved_key_read") is not False
        or review.get("real_model_calls") != 0
    ):
        raise RunError("负责人审阅结论或范围无效", code="REVIEW_DRIFT")
    return {
        "ok": True,
        "file_sha256": actual_file,
        "owner_statement": review["owner_statement"],
        "live_authorization_granted": False,
    }


def _verify_source_branch() -> dict[str, Any]:
    try:
        record = BranchStore().load(BRANCH_ID)
    except BranchError as error:
        raise RunError(str(error), code="SOURCE_BRANCH_DRIFT") from error
    if (
        record.get("artifact_sha256") != BRANCH_ARTIFACT_SHA256
        or record.get("change", {}).get("actor") != "human_operator"
        or record.get("change", {}).get("user_supplied") is not True
        or record.get("change", {}).get("after") != PUBLIC_CONDITION
        or record.get("change", {}).get("scope")
        != "public_simulation_condition"
        or record.get("change", {}).get("private_state_identical") is not True
        or record.get("parent", {}).get("case_id") != PARENT_CASE_ID
        or record.get("parent", {}).get("artifact_sha256")
        != PARENT_ARTIFACT_SHA256
        or record.get("parent", {}).get("checkpoint", {}).get("checkpoint_id")
        != CHECKPOINT_ID
        or record.get("execution", {}).get("kind")
        != "v65_injected_transport_fixture_branch"
        or record.get("execution", {}).get("real_model_output") is not False
        or record.get("execution", {}).get("real_model_calls") != 0
        or record.get("lineage", {}).get("child_branch_id") != BRANCH_ID
    ):
        raise RunError("人工分支内容已漂移", code="SOURCE_BRANCH_DRIFT")
    return {
        "ok": True,
        "branch_id": BRANCH_ID,
        "artifact_sha256": BRANCH_ARTIFACT_SHA256,
    }


def verify_v69_release(record: object) -> dict[str, Any]:
    if not isinstance(record, dict) or record.get("schema") != FREEZE_SCHEMA:
        raise RunError("v69 冻结结构无效", code="V69_FREEZE_INVALID")
    material = deepcopy(record)
    stored = material.pop("freeze_sha256", None)
    if not isinstance(stored, str) or canonical_sha256(material) != stored:
        raise RunError("v69 冻结内部摘要不符", code="V69_FREEZE_DRIFT")
    for relative, expected in record.get("source_hashes", {}).items():
        path = RELATIONSHIP / relative
        if not path.is_file() or _file_sha256(path) != expected:
            raise RunError(
                f"v69 冻结源码已变化：{relative}",
                code="V69_FREEZE_DRIFT",
            )
    for relative, expected in record.get("artifact_file_sha256", {}).items():
        path = HERE / relative
        if not path.is_file() or _file_sha256(path) != expected:
            raise RunError(
                f"v69 冻结产物已变化：{relative}",
                code="V69_FREEZE_DRIFT",
            )
    if (
        record.get("real_authorization_granted") is not False
        or record.get("real_model_calls") != 0
        or record.get("saved_key_read") is not False
        or record.get("bindings", {}).get("v68_freeze_file_sha256")
        != V68_FREEZE_FILE_SHA256
        or record.get("bindings", {}).get("proposal_file_sha256")
        != PROPOSAL_FILE_SHA256
        or record.get("bindings", {}).get("review_file_sha256")
        != REVIEW_FILE_SHA256
    ):
        raise RunError("v69 冻结边界无效", code="V69_FREEZE_DRIFT")
    return {
        "ok": True,
        "file_sha256": _file_sha256(
            HERE / "artifacts" / "development-freeze-v1.json"
        ),
        "freeze_sha256": stored,
        "source_file_count": len(record.get("source_hashes", {})),
    }


def verify_context(*, verify_release: bool = True) -> dict[str, Any]:
    v68 = verify_v68_release()
    proposal = verify_proposal()
    review = verify_review()
    branch = _verify_source_branch()
    release = None
    if verify_release:
        path = HERE / "artifacts" / "development-freeze-v1.json"
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except Exception as error:
            raise RunError("无法读取 v69 冻结", code="V69_FREEZE_INVALID") from error
        release = verify_v69_release(record)
    return {
        "ok": True,
        "status": "ready_default_closed",
        "branch": branch,
        "proposal": proposal,
        "review": review,
        "v68_release": v68,
        "v69_release": release,
        "plan": plan(),
        "real_authorization_granted": False,
        "saved_key_read": False,
        "authorization_marker_required": AUTHORIZATION_MARKER,
    }


def _branch_case() -> Any:
    original = build_targeted_cases()[0]
    if original.case_id != TARGET_CASE_ID or len(original.events) != 1:
        raise RunError(
            "v65 源案例结构漂移",
            code="V69_SOURCE_CASE_DRIFT",
        )
    event = original.events[0]
    scenario = replace(event.scenario, public_brief=PUBLIC_CONDITION)
    changed_event = replace(event, scenario=scenario)
    return replace(original, events=(changed_event,))


@contextmanager
def _bound_v65_pipeline() -> Iterator[None]:
    with _PIPELINE_LOCK:
        original_mapping = run_v65.ARCHIVED_CASE_IDS
        original_case_bindings = v65_live_case.CASE_BINDINGS
        original_selector = run_v65._selected_case
        original_authorization = adapters.AUTHORIZATION
        branch_case = _branch_case()
        try:
            run_v65.ARCHIVED_CASE_IDS = {SOURCE_CASE_ID: LIVE_CASE_ID}
            v65_live_case.CASE_BINDINGS = {SOURCE_CASE_ID: LIVE_CASE_ID}
            run_v65._selected_case = (
                lambda source_case_id=SOURCE_CASE_ID: branch_case
            )
            adapters.AUTHORIZATION = AUTHORIZATION_MARKER
            yield
        finally:
            run_v65.ARCHIVED_CASE_IDS = original_mapping
            v65_live_case.CASE_BINDINGS = original_case_bindings
            run_v65._selected_case = original_selector
            adapters.AUTHORIZATION = original_authorization


def _derived_v65_freeze() -> dict[str, Any]:
    freeze = run_v65.build_freeze(SOURCE_CASE_ID)
    verified = run_v65.verify_freeze(freeze)
    if (
        verified.get("ok") is not True
        or freeze["plan"]["archived_case_id"] != LIVE_CASE_ID
        or freeze["plan"]["authorization_marker_reserved"]
        != AUTHORIZATION_MARKER
    ):
        raise RunError("派生 v65 冻结无效", code="V69_DERIVED_FREEZE_INVALID")
    return freeze


def _write_v69_report(
    run_dir: Path,
    *,
    report: dict[str, Any],
    case: dict[str, Any] | None,
    freeze: dict[str, Any],
    context: dict[str, Any],
) -> dict[str, Any]:
    derived_path = run_dir / "v69-derived-v65-freeze-v1.json"
    _write_new(derived_path, freeze)
    source_report_path = run_dir / "live-report-v1.json"
    source_report_hash = _file_sha256(source_report_path)
    transport_mode = report.get("transport_mode")
    value: dict[str, Any] = {
        "schema": REPORT_SCHEMA,
        "title": "v69 单个人工反事实分支真实运行报告",
        "created_at": utc_now(),
        "runner_version": "v69-default-closed-counterfactual-branch-v1",
        "status": report.get("status"),
        "fatal_code": report.get("fatal_code", ""),
        "transport_mode": transport_mode,
        "real_model_output": (
            transport_mode == "real_network"
            and report.get("status") == "archived"
            and not report.get("fatal_code")
        ),
        "real_authorization_granted": transport_mode == "real_network",
        "saved_key_read": (
            transport_mode == "real_network"
            and any(
                source == "saved_dpapi"
                for source in report.get("credential_sources", {}).values()
            )
        ),
        "branch": context["branch"],
        "proposal": {
            "file_sha256": context["proposal"]["file_sha256"],
            "proposal_sha256": context["proposal"]["proposal_sha256"],
        },
        "review": {
            "file_sha256": context["review"]["file_sha256"],
            "owner_statement": context["review"]["owner_statement"],
            "live_authorization_granted_by_review": False,
        },
        "model": {
            "model_id": adapters.MODEL_ID,
            "decision_generation": "deepseek-flash",
            "decision_review": "deepseek-flash",
            "expression_generation": "deepseek-flash",
            "expression_review": "deepseek-flash",
            "review_model_independence": False,
        },
        "scope": {
            "case_count": 1,
            "archived_case_id": LIVE_CASE_ID,
            "planned_max_decisions": MAX_DECISIONS,
            "max_external_model_calls": MAX_EXTERNAL_CALLS,
            "combined_conservative_reservation_cny": COMBINED_RESERVATION_CNY,
            "program_hard_cap_cny": PROGRAM_HARD_CAP_CNY,
            "automatic_retry_allowed": False,
            "repair_or_rewrite_allowed": False,
            "scope_expansion_allowed": False,
            "outcome_prescribed": False,
        },
        "authorization_marker": AUTHORIZATION_MARKER,
        "authorization_marker_used": transport_mode == "real_network",
        "internal_pipeline_capability_marker_used": True,
        "underlying_v65_report": {
            "schema": report.get("schema"),
            "file_sha256": source_report_hash,
            "freeze_sha256": freeze["freeze_sha256"],
            "status": report.get("status"),
            "fatal_code": report.get("fatal_code", ""),
            "accepted_decisions": report.get("accepted_decisions"),
            "accepted_expressions": report.get("accepted_expressions"),
            "external_model_calls": report.get(
                "underlying_external_model_calls"
            ),
            "archive": deepcopy(report.get("archive")),
            "database": report.get("database"),
            "credential_sources": deepcopy(
                report.get("credential_sources", {})
            ),
        },
        "derived_v65_freeze": {
            "file_sha256": _file_sha256(derived_path),
            "freeze_sha256": freeze["freeze_sha256"],
        },
        "case_artifact_sha256": (
            case.get("artifact_sha256") if case is not None else None
        ),
        "manual_review_required": True,
        "real_profile_in_scope": False,
        "formal_holdout_in_scope": False,
    }
    value["report_sha256"] = canonical_sha256(value)
    _write_new(run_dir / "v69-report-v1.json", value)
    return value


def _execute_bound_branch(
    run_dir: Path,
    *,
    context: dict[str, Any],
    use_saved_key: bool = False,
    credential_loader: Callable[[], str] | None = None,
    transports: tuple[Any, Any, Any, Any] | None = None,
    ledger_paths: tuple[Path, Path, Path, Path] | None = None,
    database_path: Path | None = None,
    cipher: Any = None,
) -> ExecutionResult:
    resolved_run = Path(run_dir).expanduser().resolve()
    project = PROJECT.resolve()
    if resolved_run == project or project in resolved_run.parents:
        raise RunError(
            "v69 运行目录必须在仓库外",
            code="V69_RUN_DIRECTORY_INVALID",
        )
    if resolved_run.exists():
        raise FileExistsError("v69 运行目录已存在，不覆盖、不重跑")
    with _bound_v65_pipeline():
        freeze = _derived_v65_freeze()
        result = run_v65.execute_gated(
            resolved_run,
            authorization=AUTHORIZATION_MARKER,
            use_saved_key=use_saved_key,
            credential_loader=credential_loader,
            transports=transports,
            freeze_record=freeze,
            ledger_paths=ledger_paths or default_ledger_paths(),
            database_path=database_path or default_database_path(),
            cipher=cipher,
        )
    if (
        result.report.get("case_id") != LIVE_CASE_ID
        or (
            result.case is not None
            and result.case.get("case_id") != LIVE_CASE_ID
        )
    ):
        raise RunError("运行结果未绑定 v69 分支案例", code="V69_CASE_BINDING_INVALID")
    value = _write_v69_report(
        resolved_run,
        report=result.report,
        case=result.case,
        freeze=freeze,
        context=context,
    )
    return ExecutionResult(report=value, case=result.case)


def execute_live(
    run_dir: Path,
    *,
    authorization: str | None,
    use_saved_key: bool = False,
    database_path: Path | None = None,
) -> ExecutionResult:
    if authorization != AUTHORIZATION_MARKER:
        raise RunError(
            "v69 尚未得到精确真实分支运行授权",
            code="V69_AUTHORIZATION_REQUIRED",
        )
    if use_saved_key is not True:
        raise RunError(
            "v69 必须显式选择保存凭据",
            code="V69_CREDENTIAL_SOURCE_REQUIRED",
        )
    context = verify_context(verify_release=True)
    return _execute_bound_branch(
        run_dir,
        context=context,
        use_saved_key=True,
        database_path=database_path,
    )


def run_injected_rehearsal(
    root: Path,
    *,
    cipher: Any = None,
    verify_release: bool = True,
) -> ExecutionResult:
    resolved = Path(root).expanduser().resolve()
    resolved.mkdir(parents=True, exist_ok=True)
    context = verify_context(verify_release=verify_release)
    transports = (
        FixtureHttpTransport(
            "decision_generation",
            transform=lambda raw: add_fixture_public_condition(
                raw,
                PUBLIC_CONDITION,
            ),
        ),
        FixtureHttpTransport("decision_review"),
        FixtureHttpTransport("expression_generation"),
        FixtureHttpTransport("expression_review"),
    )
    return _execute_bound_branch(
        resolved / "run",
        context=context,
        credential_loader=lambda: "sk-v69-injected-fixture-only-000000000000",
        transports=transports,
        ledger_paths=tuple(
            resolved / f"ledger-{index}.json" for index in range(1, 5)
        ),
        database_path=resolved / "v69-offline-archive.sqlite3",
        cipher=cipher,
    )


def public_offline_summary(result: ExecutionResult) -> dict[str, Any]:
    report = deepcopy(result.report)
    if (
        report.get("transport_mode") != "injected_test_transport"
        or report.get("real_model_output") is not False
    ):
        raise RunError("离线摘要不得包装真实运行", code="V69_OFFLINE_BOUNDARY_INVALID")
    return {
        "schema": OFFLINE_REHEARSAL_SCHEMA,
        "status": report["status"],
        "branch_id": BRANCH_ID,
        "archived_case_id": LIVE_CASE_ID,
        "transport_mode": "injected_test_transport",
        "real_model_output": False,
        "real_authorization_granted": False,
        "saved_key_read": False,
        "api_key_access": False,
        "network_access": False,
        "fixture_requests_reported": report["underlying_v65_report"][
            "external_model_calls"
        ],
        "accepted_decisions": report["underlying_v65_report"][
            "accepted_decisions"
        ],
        "accepted_expressions": report["underlying_v65_report"][
            "accepted_expressions"
        ],
        "case_artifact_sha256": report.get("case_artifact_sha256"),
        "report_sha256": report["report_sha256"],
        "manual_review_required": True,
    }


__all__ = [
    "AUTHORIZATION_MARKER",
    "BRANCH_ID",
    "BRANCH_ARTIFACT_SHA256",
    "ExecutionResult",
    "FREEZE_SCHEMA",
    "LIVE_CASE_ID",
    "PROGRAM_HARD_CAP_CNY",
    "PUBLIC_CONDITION",
    "REPORT_SCHEMA",
    "RunError",
    "default_database_path",
    "default_ledger_paths",
    "execute_live",
    "plan",
    "public_offline_summary",
    "run_injected_rehearsal",
    "verify_context",
    "verify_proposal",
    "verify_review",
    "verify_v68_release",
    "verify_v69_release",
]
