"""Default-closed v65 runner for an essential public-condition case.

The offline command exercises the same v65 clients, ledgers, evidence vault,
archive, and failure paths with injected fixtures. The live command is the
only path that can use the saved credential and real network, and requires
the exact separately approved authorization marker.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
from dataclasses import dataclass
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
from typing import Any, Callable


HERE = Path(__file__).resolve().parent
RELATIONSHIP = HERE.parent
PROJECT = HERE.parents[3]
V43 = RELATIONSHIP / "v43"
V44 = RELATIONSHIP / "v44"
V46 = RELATIONSHIP / "v46"
for directory in (
    RELATIONSHIP,
    HERE,
    V43,
    V44,
    V46,
    RELATIONSHIP / "v41",
    RELATIONSHIP / "v34",
    RELATIONSHIP / "v35",
    RELATIONSHIP / "v42",
    RELATIONSHIP / "v33",
    RELATIONSHIP / "v23",
    RELATIONSHIP / "v25",
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from controlled_provider import (  # noqa: E402
    ControlledDecisionProvider,
    DecisionPortError,
)
from v65.evidence_vault import (  # noqa: E402
    LiveEvidenceVault,
    canonical_sha256,
    file_sha256,
    utc_now,
)
from v65.execution_witness import ObservedPort  # noqa: E402
from v65.condition_grounding import (  # noqa: E402
    ConditionGroundingError,
    REVIEW_POLICY_SCHEMA,
    SCHEMA as CONDITION_GROUNDING_SCHEMA,
    validate_candidate_conditions,
)
from v65.counter_willingness import (  # noqa: E402
    CHECK_SCHEMA as COUNTER_WILLINGNESS_CHECK_SCHEMA,
    CounterWillingnessError,
    SCHEMA as COUNTER_WILLINGNESS_SCHEMA,
    check_counter_willingness,
)
from v65.expression_scope import (  # noqa: E402
    SCHEMA as EXPRESSION_SCOPE_SCHEMA,
)
from expression_contract import execute_expression  # noqa: E402
from v65.expression_projection import project_single_case  # noqa: E402
from v65.bounded_life import run_bounded_life_simulation  # noqa: E402
from v65.live_archive import LiveArchive  # noqa: E402
from v65.live_case import (  # noqa: E402
    PROVENANCE_SCHEMA,
    build_live_case,
)
from v65.negotiation_guidance import SCHEMA as GUIDANCE_SCHEMA  # noqa: E402
from v65.progress_engine import check_candidate_progress_policy  # noqa: E402
from v65.temporal_policy import SCHEMA as TEMPORAL_POLICY_SCHEMA  # noqa: E402
from v65.negotiation_quality import build_quality_report  # noqa: E402
from v65.consistency_kernel import (  # noqa: E402
    ActorConsistencyError,
    CHECK_SCHEMA as ACTOR_CONSISTENCY_CHECK_SCHEMA,
    PROFILE_SCHEMA,
    SCHEMA as ACTOR_CONSISTENCY_SCHEMA,
    check_actor_consistency,
    profile_digest,
)
import integrated_pipeline as v42_pipeline  # noqa: E402
from schema_preflight import parse_and_validate_candidate  # noqa: E402
from decision_contract import (  # noqa: E402
    context_from_generation_request,
    parse_decision_candidate,
)

# Load the v34/v33 module graph before the v23-derived real adapters add the
# older v20 modules to this process.
from v65 import adapters_v65 as adapters  # noqa: E402
from v65.fake_transport import (  # noqa: E402
    FixtureHttpTransport,
    add_fixture_public_condition,
)
from v65.targeted_case_v65 import (  # noqa: E402
    PUBLIC_CONDITION,
    TARGET_CASE_ID,
    TARGET_EVENT_ORDER,
    build_targeted_cases,
)
import wire_fixtures as v44_wire  # noqa: E402


CASE_ID = "V65LIVE-COND"
SOURCE_CASE_ID = TARGET_CASE_ID
ARCHIVED_CASE_IDS = {TARGET_CASE_ID: CASE_ID}
MAX_DECISIONS = 4
MAX_CALLS_PER_PORT = 4
MAX_EXTERNAL_CALLS = 16
REQUEST_CEILING_BYTES = 65_536
PROGRAM_CAP_CNY = Decimal("8.00")

FREEZE_SCHEMA = "relationship-fitting-room-v65-development-freeze-v1"
REPORT_SCHEMA = "relationship-fitting-room-v65-live-report-v1"
PLAN_SCHEMA = "relationship-fitting-room-v65-one-case-live-plan-v1"
PROPOSAL_SCHEMA = "relationship-fitting-room-v65-authorization-proposal-v1"
REHEARSAL_SCHEMA = "relationship-fitting-room-v65-injected-rehearsal-v1"
ARTIFACTS = HERE / "artifacts"
FREEZE_PATH = ARTIFACTS / "development-freeze-v1.json"


class RunError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ExecutionResult:
    report: dict[str, Any]
    case: dict[str, Any] | None


class CappedDecisionProvider:
    provider_id = "v65-capped-controlled-decision-port"

    def __init__(self, provider: ControlledDecisionProvider) -> None:
        self._provider = provider
        self._attempts = 0
        self.model_id = provider.model_id

    def snapshot(self):
        return self._provider.snapshot()

    @property
    def remaining_calls(self) -> int:
        return max(0, MAX_DECISIONS - self._attempts)

    def decide(self, context: Any):
        if self._attempts >= MAX_DECISIONS:
            raise DecisionPortError(
                "v65 单案决策达到程序硬上限",
                code="V65_DECISION_CAP_REACHED",
            )
        self._attempts += 1
        return self._provider.decide(context)


def _selected_case(source_case_id: str = SOURCE_CASE_ID):
    matches = [
        item for item in build_targeted_cases()
        if item.case_id == source_case_id
    ]
    if len(matches) != 1:
        raise RunError(
            "v65 只能唯一绑定公开条件合成单案",
            code="V65_CASE_BINDING_INVALID",
        )
    return matches[0]


def _reservations(byte_count: int = REQUEST_CEILING_BYTES) -> dict[str, str]:
    return {
        "decision_generation": str(
            adapters.generator_reservation(byte_count)
        ),
        "decision_review": str(
            adapters.reviewer_reservation(byte_count)
        ),
        "expression_generation": str(
            adapters.expression_generator_reservation(byte_count)
        ),
        "expression_review": str(
            adapters.expression_reviewer_reservation(byte_count)
        ),
    }


def live_plan(
    source_case_id: str = SOURCE_CASE_ID,
) -> dict[str, Any]:
    archived_case_id = ARCHIVED_CASE_IDS.get(source_case_id)
    if archived_case_id is None:
        raise RunError(
            "v65 只能绑定已登记的一个公开条件合成单案",
            code="V65_CASE_BINDING_INVALID",
        )
    per_request = _reservations()
    by_port = {
        key: str(Decimal(value) * MAX_CALLS_PER_PORT)
        for key, value in per_request.items()
    }
    combined = sum(
        (Decimal(value) for value in by_port.values()),
        Decimal("0"),
    )
    if combined > PROGRAM_CAP_CNY:
        raise RunError(
            "v65 保守预留超过程序硬上限",
            code="V65_BUDGET_CAP_INVALID",
        )
    return {
        "schema": PLAN_SCHEMA,
        "case_count": 1,
        "source_case_id": source_case_id,
        "archived_case_id": archived_case_id,
        "model_id": adapters.MODEL_ID,
        "planned_max_decisions": MAX_DECISIONS,
        "planned_max_calls_by_port": {
            key: MAX_CALLS_PER_PORT
            for key in per_request
        },
        "max_external_model_calls": MAX_EXTERNAL_CALLS,
        "request_byte_ceiling_each": REQUEST_CEILING_BYTES,
        "conservative_reservation_per_request_cny": per_request,
        "conservative_reservation_by_port_cny": by_port,
        "combined_conservative_reservation_cny": str(combined),
        "program_hard_cap_cny": str(PROGRAM_CAP_CNY),
        "automatic_retry_allowed": False,
        "repair_or_rewrite_allowed": False,
        "failure_closes_run": True,
        "authorization_marker_reserved": adapters.AUTHORIZATION,
        "real_authorization_granted": False,
        "saved_key_read": False,
        "real_profile_in_scope": False,
        "formal_holdout_in_scope": False,
    }


def source_hashes() -> dict[str, str]:
    paths = {
        "v65/adapters_v65.py": HERE / "adapters_v65.py",
        "v65/bounded_life.py": HERE / "bounded_life.py",
        "v65/condition_grounding.py": HERE / "condition_grounding.py",
        "v65/consistency_kernel.py": HERE / "consistency_kernel.py",
        "v65/counter_willingness.py": HERE / "counter_willingness.py",
        "v65/evidence_vault.py": HERE / "evidence_vault.py",
        "v65/expression_projection.py": HERE / "expression_projection.py",
        "v65/expression_scope.py": HERE / "expression_scope.py",
        "v65/execution_witness.py": HERE / "execution_witness.py",
        "v65/fake_transport.py": HERE / "fake_transport.py",
        "v65/live_archive.py": HERE / "live_archive.py",
        "v65/live_case.py": HERE / "live_case.py",
        "v65/negotiation_guidance.py": HERE / "negotiation_guidance.py",
        "v65/negotiation_quality.py": HERE / "negotiation_quality.py",
        "v65/progress_engine.py": HERE / "progress_engine.py",
        "v65/progress_guard.py": HERE / "progress_guard.py",
        "v65/run_v65.py": HERE / "run_v65.py",
        "v65/temporal_policy.py": HERE / "temporal_policy.py",
        "v65/targeted_case_v65.py": HERE / "targeted_case_v65.py",
        "v65/profiles/actor-constraints-v1.json": (
            HERE / "profiles" / "actor-constraints-v1.json"
        ),
        "v65/workbench_runtime_v65.py": HERE / "workbench_runtime_v65.py",
        "v65/review_server.py": HERE / "review_server.py",
        "v62/review_server.py": RELATIONSHIP / "v62" / "review_server.py",
        "v62/review_store.py": RELATIONSHIP / "v62" / "review_store.py",
        "v63/workbench_runtime_v63.py": (
            RELATIONSHIP / "v63" / "workbench_runtime_v63.py"
        ),
        "v63/review_server.py": (
            RELATIONSHIP / "v63" / "review_server.py"
        ),
        "v63/web/app.js": RELATIONSHIP / "v63" / "web" / "app.js",
        "v43/workbench_runtime.py": V43 / "workbench_runtime.py",
        "v43/local_server.py": V43 / "local_server.py",
        "v43/start_workbench.pyw": V43 / "start_workbench.pyw",
        "v44/schema_preflight.py": V44 / "schema_preflight.py",
        "v44/wire_fixtures.py": V44 / "wire_fixtures.py",
        "v35/expression_contract.py": RELATIONSHIP / "v35" / "expression_contract.py",
        "v35/source_cases.py": RELATIONSHIP / "v35" / "source_cases.py",
        "v35/natural_adapters.py": RELATIONSHIP / "v35" / "natural_adapters.py",
        "v41/controlled_provider.py": RELATIONSHIP / "v41" / "controlled_provider.py",
        "v41/decision_contract.py": RELATIONSHIP / "v41" / "decision_contract.py",
        "v41/natural_adapters.py": RELATIONSHIP / "v41" / "natural_adapters.py",
        "v42/contract_tooling.py": RELATIONSHIP / "v42" / "contract_tooling.py",
        "v42/integrated_pipeline.py": RELATIONSHIP / "v42" / "integrated_pipeline.py",
        "v34/life_contracts.py": RELATIONSHIP / "v34" / "life_contracts.py",
        "v34/life_engine.py": RELATIONSHIP / "v34" / "life_engine.py",
        "v34/life_cases.py": RELATIONSHIP / "v34" / "life_cases.py",
        "v33/contracts.py": RELATIONSHIP / "v33" / "contracts.py",
        "v33/engine.py": RELATIONSHIP / "v33" / "engine.py",
        "v33/offline_provider.py": RELATIONSHIP / "v33" / "offline_provider.py",
    }
    return {
        name: hashlib.sha256(path.read_bytes()).hexdigest()
        for name, path in sorted(paths.items())
    }


def build_freeze(
    source_case_id: str = SOURCE_CASE_ID,
) -> dict[str, Any]:
    plan = live_plan(source_case_id)
    freeze: dict[str, Any] = {
        "schema": FREEZE_SCHEMA,
        "scope": (
            "one targeted one-day synthetic case whose shared-board plan "
            "changes meaning when a substantive public condition is omitted; "
            "observe whether the model retains it and whether the host and "
            "expression pipeline preserve it verbatim; outcome remains "
            "unprescribed and real call requires separate approval"
        ),
        "source_case_id": plan["source_case_id"],
        "archived_case_id": plan["archived_case_id"],
        "model_id": adapters.MODEL_ID,
        "plan": plan,
        "source_hashes": source_hashes(),
        "targeted_acceptance": {
            "case_id": TARGET_CASE_ID,
            "event_order": list(TARGET_EVENT_ORDER),
            "covered_issue_classes": [
                "shared_board_note_is_incomplete_without_its_public_scope",
                "accepted_public_conditions_appear_as_verbatim_atoms",
                "accepted_public_conditions_remain_in_archived_terms",
            ],
            "positive_controls": [
                "condition_source_is_public_brief_or_current_actor_fact",
                "empty_conditions_and_nonproposal_actions_remain_allowed",
                "real_model_response_and_outcome_are_not_prescribed",
            ],
            "deleted_or_rewritten_event_content": False,
        },
        "negotiation_control": {
            "guard": "v65_host_progress_guard",
            "pre_generation_guidance_schema": GUIDANCE_SCHEMA,
            "max_counterproposals_per_event": 2,
            "max_questions_per_event": 2,
            "max_questions_per_actor_per_event": 1,
            "question_response_policy": (
                "an_unanswered_other_question_cannot_be_answered_with_an_ask"
            ),
            "question_response_pre_review_check_enabled": True,
            "temporal_effect_policy_schema": TEMPORAL_POLICY_SCHEMA,
            "temporal_effect_policy_pre_review_check_enabled": True,
            "temporal_effect_classification_is_explicit_allow_list": True,
            "host_accepts_on_actor_behalf": False,
            "condition_grounding_schema": CONDITION_GROUNDING_SCHEMA,
            "condition_pre_review_check_enabled": True,
            "counter_willingness_schema": COUNTER_WILLINGNESS_SCHEMA,
            "counter_willingness_pre_review_check_enabled": True,
            "existing_actor_willingness_is_authoritative": True,
            "actor_consistency_schema": ACTOR_CONSISTENCY_SCHEMA,
            "actor_consistency_pre_review_check_enabled": True,
            "actor_consistency_applies_to_propose_counterpropose_and_accept": True,
            "actor_consistency_uses_own_acceptable_window": True,
            "actor_consistency_includes_structured_boundaries": True,
            "actor_consistency_includes_reviewed_fact_constraints": True,
            "actor_consistency_includes_prior_public_boundaries": True,
            "actor_consistency_enforces_defer_when_unresolved": True,
            "actor_consistency_enforces_exit_after_repeated_boundary_violation": True,
            "progress_guard_shares_actor_consistency_terms": True,
            "actor_constraint_profile_schema": PROFILE_SCHEMA,
            "actor_constraint_profile_sha256": profile_digest(),
            "actor_consistency_is_actor_local": True,
            "actor_constraint_free_text_inference_enabled": False,
            "reviewer_scene_authority_policy_schema": REVIEW_POLICY_SCHEMA,
            "condition_source_scope": [
                "own_confirmed_fact",
                "own_public_summary",
                "own_public_question",
                "own_public_boundary",
                "own_public_condition",
                "scenario_public_brief",
            ],
        },
        "expression_scope_control": {
            "schema": EXPRESSION_SCOPE_SCHEMA,
            "preserve_atomic_simulation_scope": True,
            "host_pre_review_scope_check_enabled": True,
            "reviewer_atomic_scope_exception_enabled": True,
        },
        "real_authorization_granted": False,
        "real_model_calls": 0,
        "saved_key_read": False,
        "real_profile_in_scope": False,
        "formal_holdout_in_scope": False,
    }
    freeze["freeze_sha256"] = canonical_sha256(freeze)
    return freeze


def verify_freeze(record: object) -> dict[str, Any]:
    if not isinstance(record, dict) or record.get("schema") != FREEZE_SCHEMA:
        raise RunError("v65 冻结结构无效", code="V65_FREEZE_INVALID")
    stored = record.get("freeze_sha256")
    material = deepcopy(record)
    material.pop("freeze_sha256", None)
    if stored != canonical_sha256(material):
        raise RunError("v65 冻结内部摘要不符", code="V65_FREEZE_DRIFT")
    if record.get("source_hashes") != source_hashes():
        raise RunError("v65 源码哈希漂移", code="V65_FREEZE_DRIFT")
    source_case_id = record.get("source_case_id")
    if source_case_id not in ARCHIVED_CASE_IDS:
        raise RunError(
            "v65 冻结案例绑定无效",
            code="V65_CASE_BINDING_INVALID",
        )
    if (
        record.get("archived_case_id")
        != ARCHIVED_CASE_IDS[source_case_id]
        or record.get("plan") != live_plan(source_case_id)
    ):
        raise RunError("v65 冻结计划漂移", code="V65_FREEZE_DRIFT")
    if (
        record.get("real_authorization_granted") is not False
        or record.get("real_model_calls") != 0
    ):
        raise RunError(
            "v65 冻结不得携带已完成真实授权",
            code="V65_FREEZE_BOUNDARY_INVALID",
        )
    return {
        "ok": True,
        "freeze_sha256": stored,
        "source_file_count": len(record["source_hashes"]),
        "real_authorization_granted": False,
    }


def _write_new(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _checkpoint(path: Path, value: object) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    os.replace(temporary, path)


def _default_database_path() -> Path:
    root = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    return root / "DormAgent" / "relationship-fitting-room-v43.sqlite3"


def _error_code(error: BaseException) -> str:
    current: BaseException | None = error
    seen: set[int] = set()
    codes: list[str] = []
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        code = getattr(current, "code", None)
        if isinstance(code, str) and code:
            codes.append(code)
        current = current.__cause__ or current.__context__
    return codes[-1] if codes else "V65_EXECUTION_FAILED"


def _evidence_summary(
    *,
    vault: LiveEvidenceVault,
    payload: dict[str, Any],
    reloaded: bool,
) -> dict[str, Any]:
    stages: dict[str, int] = {}
    for record in payload["records"]:
        stages[record["stage"]] = stages.get(record["stage"], 0) + 1
    return {
        "schema": payload["schema"],
        "record_count": len(payload["records"]),
        "stages": stages,
        "raw_response_count": sum(
            record["response"]["raw"] is not None
            for record in payload["records"]
        ),
        "omitted_response_count": sum(
            record["response"]["omitted_due_to_limit"]
            for record in payload["records"]
        ),
        "plaintext_exported": False,
        "reloaded_verified": reloaded,
        "file_sha256": vault.sha256() if vault.path.is_file() else None,
        "payload_sha256": canonical_sha256(payload),
    }


def _decision_candidate_schema(
    request: dict[str, Any],
) -> dict[str, Any]:
    """Export the frozen schema plus v65's question-boundary response edge."""

    schema = v44_wire.v42_tooling.decision_candidate_json_schema(request)
    context = context_from_generation_request(request)
    ask_ids = [
        item["decision_id"]
        for item in context.public_history
        if item.get("actor_id") != context.actor_id
        and item.get("action") == "ask"
    ]
    if not ask_ids:
        return schema
    for conditional in schema.get("allOf", []):
        condition = conditional.get("if", {})
        action = condition.get("properties", {}).get("action", {})
        if action.get("const") != "hold_boundary":
            continue
        reply = conditional.get("then", {}).get("properties", {}).get(
            "reply_to"
        )
        if isinstance(reply, dict) and isinstance(reply.get("enum"), list):
            for decision_id in ask_ids:
                if decision_id not in reply["enum"]:
                    reply["enum"].append(decision_id)
    return schema


def _decision_validator(
    request: dict[str, Any],
    raw: str,
    checks: list[dict[str, Any]] | None = None,
    willingness_checks: list[dict[str, Any]] | None = None,
    constraint_checks: list[dict[str, Any]] | None = None,
) -> None:
    schema = _decision_candidate_schema(request)
    parse_and_validate_candidate(raw, schema)
    context = context_from_generation_request(request)
    bundle = parse_decision_candidate(raw, context)
    check_candidate_progress_policy(context, bundle.draft)
    try:
        constraint_check = check_actor_consistency(
            context,
            bundle.draft,
        )
    except ActorConsistencyError as error:
        if constraint_checks is not None:
            constraint_checks.append({
                "sequence": len(constraint_checks) + 1,
                **deepcopy(error.record),
            })
        raise
    if constraint_checks is not None:
        constraint_checks.append({
            "sequence": len(constraint_checks) + 1,
            **constraint_check,
        })
    try:
        willingness = check_counter_willingness(
            context,
            bundle.draft,
        )
    except CounterWillingnessError as error:
        if willingness_checks is not None:
            willingness_checks.append({
                "sequence": len(willingness_checks) + 1,
                "schema": COUNTER_WILLINGNESS_CHECK_SCHEMA,
                "actor_id": context.actor_id,
                "willingness_to_counter": (
                    context.private_state.willingness_to_counter
                ),
                "counterproposal_allowed": False,
                "candidate_action": bundle.draft.action,
                "accepted": False,
                "result_code": error.code,
                "enforcement_stage": "host_before_model_review",
                "action_appended": False,
            })
        raise
    if willingness_checks is not None:
        willingness_checks.append({
            "sequence": len(willingness_checks) + 1,
            **willingness,
        })
    try:
        checked = validate_candidate_conditions(request, raw)
    except ConditionGroundingError as error:
        if checks is not None:
            checks.append({
                "sequence": len(checks) + 1,
                "accepted": False,
                "result_code": error.code,
            })
        raise
    if checks is not None:
        checks.append({
            "sequence": len(checks) + 1,
            **checked,
        })


def execute_gated(
    run_dir: Path,
    *,
    authorization: str | None,
    use_saved_key: bool = False,
    credential_loader: Callable[[], str] | None = None,
    transports: tuple[Any, Any, Any, Any] | None = None,
    freeze_record: dict[str, Any] | None = None,
    freeze_path: Path = FREEZE_PATH,
    ledger_paths: tuple[Path, Path, Path, Path] | None = None,
    budget_reader: Callable[[Path], dict[str, Any]] = (
        adapters.v41.v23_adapters.budget_inventory
    ),
    database_path: Path | None = None,
    cipher: Any = None,
) -> ExecutionResult:
    if authorization != adapters.AUTHORIZATION:
        raise RunError(
            "v65 尚未得到精确真实运行授权",
            code="V65_AUTHORIZATION_REQUIRED",
        )
    if credential_loader is None and not use_saved_key:
        raise RunError(
            "v65 必须显式选择保存凭据或注入测试读取器",
            code="V65_CREDENTIAL_SOURCE_REQUIRED",
        )
    if transports is not None and len(transports) != 4:
        raise RunError(
            "v65 注入运输必须完整提供四个端口",
            code="V65_TRANSPORT_CONFIG_INVALID",
        )
    if transports is not None and use_saved_key:
        raise RunError(
            "注入运输不得同时读取保存的真实凭据",
            code="V65_CREDENTIAL_POLICY_INVALID",
        )
    if transports is None and credential_loader is not None:
        raise RunError(
            "真实网络入口只接受延迟加载的保存凭据",
            code="V65_CREDENTIAL_POLICY_INVALID",
        )
    if freeze_record is None:
        try:
            loaded_freeze = json.loads(
                Path(freeze_path).read_text(encoding="utf-8")
            )
        except Exception:
            raise RunError(
                "无法读取 v65 冻结",
                code="V65_FREEZE_INVALID",
            ) from None
        verify_freeze(loaded_freeze)
        freeze = loaded_freeze
    else:
        verify_freeze(freeze_record)
        freeze = deepcopy(freeze_record)
    plan = freeze["plan"]
    source_case_id = plan["source_case_id"]
    archived_case_id = plan["archived_case_id"]

    resolved_run = Path(run_dir).expanduser().resolve()
    project = PROJECT.resolve()
    if resolved_run == project or project in resolved_run.parents:
        raise RunError(
            "v65 真实或注入运行目录必须在仓库外",
            code="V65_RUN_DIRECTORY_INVALID",
        )
    if resolved_run.exists():
        raise FileExistsError("v65 运行目录已存在，不覆盖、不重跑")
    if ledger_paths is None:
        resolved_ledgers = adapters.default_ledger_paths()
    else:
        if len(ledger_paths) != 4:
            raise RunError(
                "v65 必须提供四本独立费用台账",
                code="V65_LEDGER_POLICY_INVALID",
            )
        resolved_ledgers = tuple(
            Path(item).expanduser().resolve()
            for item in ledger_paths
        )
    if len(set(resolved_ledgers)) != 4:
        raise RunError(
            "v65 四个端口必须使用不同费用台账",
            code="V65_LEDGER_POLICY_INVALID",
        )
    if len({path.parent for path in resolved_ledgers}) != 1:
        raise RunError(
            "v65 四本台账必须位于同一预算范围",
            code="V65_LEDGER_POLICY_INVALID",
        )
    if any(path.exists() for path in resolved_ledgers):
        raise FileExistsError("v65 独立台账已存在，不覆盖或重跑")
    ledger_root = resolved_ledgers[0].parent
    required = Decimal(plan["combined_conservative_reservation_cny"])
    if required > PROGRAM_CAP_CNY:
        raise RunError(
            "v65 计划超过程序硬上限",
            code="V65_BUDGET_CAP_INVALID",
        )
    try:
        before_inventory = budget_reader(ledger_root)
        remaining = Decimal(before_inventory["remaining_cny"])
    except Exception:
        raise RunError(
            "v65 累计预算状态无效",
            code="V65_BUDGET_LIMIT",
        ) from None
    if not remaining.is_finite() or remaining < required:
        raise RunError(
            "v65 累计预算不足",
            code="V65_BUDGET_LIMIT",
        )

    resolved_database = (
        Path(database_path).expanduser().resolve()
        if database_path is not None
        else _default_database_path().expanduser().resolve()
    )
    transport_mode = (
        "injected_test_transport"
        if transports is not None
        else "real_network"
    )
    run_id = secrets.token_hex(16)
    resolved_run.mkdir(mode=0o700, parents=True, exist_ok=False)
    report_path = resolved_run / "live-report-v1.json"
    vault = LiveEvidenceVault(
        resolved_run / "live-evidence-v1.dpapi",
        cipher=cipher,
    )
    now = utc_now()
    payload: dict[str, Any] = {
        "schema": "relationship-fitting-room-v65-live-evidence-v1",
        "run_id": run_id,
        "created_at": now,
        "updated_at": now,
        "freeze_sha256": freeze["freeze_sha256"],
        "transport_mode": transport_mode,
        "records": [],
    }
    vault.save(payload)
    report: dict[str, Any] = {
        "schema": REPORT_SCHEMA,
        "run_id": run_id,
        "mode": {
            "real_network": "controlled_one_case_real_live",
            "injected_test_transport": (
                "controlled_one_case_injected_transport_rehearsal"
            ),
        }[transport_mode],
        "transport_mode": transport_mode,
        "real_model_output": transport_mode == "real_network",
        "authorization_marker_used": True,
        "real_authorization_granted": transport_mode == "real_network",
        "case_id": archived_case_id,
        "source_case_id": source_case_id,
        "freeze_sha256": freeze["freeze_sha256"],
        "status": "running",
        "fatal_code": "",
        "decision_attempts": 0,
        "accepted_decisions": None,
        "decision_port_attempts": 0,
        "decision_model_review_accepted": 0,
        "host_committed_decisions": None,
        "expression_attempts": 0,
        "accepted_expressions": 0,
        "underlying_external_model_calls": 0,
        "automatic_retry_allowed": False,
        "repair_or_rewrite_allowed": False,
        "negotiation_control": deepcopy(
            freeze["negotiation_control"]
        ),
        "guidance": {
            "schema": GUIDANCE_SCHEMA,
            "records": [],
            "dynamic_host_guidance_enabled": True,
        },
        "grounding_control": {
            "schema": CONDITION_GROUNDING_SCHEMA,
            "review_policy_schema": REVIEW_POLICY_SCHEMA,
            "host_pre_review_condition_check_enabled": True,
            "reviewer_scene_authority_policy_enabled": True,
            "checks": [],
            "reviewer_policy_records": [],
        },
        "counter_willingness_control": {
            "schema": COUNTER_WILLINGNESS_SCHEMA,
            "freeze_policy": deepcopy(
                freeze["negotiation_control"]
            ),
            "checks": [],
            "host_pre_review_check_enabled": True,
        },
        "expression_scope_control": {
            "schema": EXPRESSION_SCOPE_SCHEMA,
            "freeze_policy": deepcopy(
                freeze["expression_scope_control"]
            ),
            "generator_records": [],
            "reviewer_precheck_records": [],
        },
        "quality_evidence": None,
        "budget_before": deepcopy(before_inventory),
        "evidence": _evidence_summary(
            vault=vault,
            payload=payload,
            reloaded=False,
        ),
        "created_at": now,
        "updated_at": now,
    }
    _checkpoint(report_path, report)

    def save_record(record: dict[str, Any]) -> None:
        checked = deepcopy(record)
        checked["sequence"] = len(payload["records"]) + 1
        payload["records"].append(checked)
        payload["updated_at"] = utc_now()
        vault.save(payload)
        report["underlying_external_model_calls"] = len(payload["records"])
        report["evidence"] = _evidence_summary(
            vault=vault,
            payload=payload,
            reloaded=False,
        )
        report["updated_at"] = utc_now()
        _checkpoint(report_path, report)

    if transports is None:
        generator_transport = reviewer_transport = None
        expression_generator_transport = expression_reviewer_transport = None
    else:
        (
            generator_transport,
            reviewer_transport,
            expression_generator_transport,
            expression_reviewer_transport,
        ) = transports
    generator = reviewer = expression_generator = expression_reviewer = None
    observed_ports: list[ObservedPort] = []
    views: list[dict[str, Any]] = []
    life_report: dict[str, Any] | None = None
    case: dict[str, Any] | None = None
    archive_receipt: dict[str, Any] | None = None
    condition_checks: list[dict[str, Any]] = []
    counter_willingness_checks: list[dict[str, Any]] = []
    consistency_checks: list[dict[str, Any]] = []
    controlled: ControlledDecisionProvider | None = None
    fatal_code = ""
    try:
        generator = adapters.DecisionGeneratorClient(
            resolved_ledgers[0],
            authorization=adapters.AUTHORIZATION,
            max_calls=MAX_CALLS_PER_PORT,
            run_cap=Decimal(plan["conservative_reservation_by_port_cny"][
                "decision_generation"
            ]),
            credential_loader=credential_loader,
            transport=generator_transport,
            budget_reader=budget_reader,
        )
        reviewer = adapters.DecisionReviewerClient(
            resolved_ledgers[1],
            authorization=adapters.AUTHORIZATION,
            max_calls=MAX_CALLS_PER_PORT,
            run_cap=Decimal(plan["conservative_reservation_by_port_cny"][
                "decision_review"
            ]),
            credential_loader=credential_loader,
            transport=reviewer_transport,
            budget_reader=budget_reader,
        )
        expression_generator = adapters.ExpressionGeneratorClient(
            resolved_ledgers[2],
            authorization=adapters.AUTHORIZATION,
            max_calls=MAX_CALLS_PER_PORT,
            run_cap=Decimal(plan["conservative_reservation_by_port_cny"][
                "expression_generation"
            ]),
            credential_loader=credential_loader,
            transport=expression_generator_transport,
            budget_reader=budget_reader,
        )
        expression_reviewer = adapters.ExpressionReviewerClient(
            resolved_ledgers[3],
            authorization=adapters.AUTHORIZATION,
            max_calls=MAX_CALLS_PER_PORT,
            run_cap=Decimal(plan["conservative_reservation_by_port_cny"][
                "expression_review"
            ]),
            credential_loader=credential_loader,
            transport=expression_reviewer_transport,
            budget_reader=budget_reader,
        )
        observed_generator = ObservedPort(
            generator,
            stage="decision_generation",
            on_record=save_record,
            validator=lambda request, raw: _decision_validator(
                request,
                raw,
                condition_checks,
                counter_willingness_checks,
                consistency_checks,
            ),
        )
        observed_reviewer = ObservedPort(
            reviewer,
            stage="decision_review",
            on_record=save_record,
        )
        observed_expression_generator = ObservedPort(
            expression_generator,
            stage="expression_generation",
            on_record=save_record,
        )
        observed_expression_reviewer = ObservedPort(
            expression_reviewer,
            stage="expression_review",
            on_record=save_record,
        )
        observed_ports = [
            observed_generator,
            observed_reviewer,
            observed_expression_generator,
            observed_expression_reviewer,
        ]
        controlled = ControlledDecisionProvider(
            observed_generator,
            observed_reviewer,
            allow_external_model_calls=True,
        )
        outcome = run_bounded_life_simulation(
            _selected_case(source_case_id),
            provider=CappedDecisionProvider(controlled),
            max_decisions=MAX_DECISIONS,
        )
        life_report = outcome.to_public_dict()
        decision_count = life_report["counts"]["decisions"]
        report["decision_attempts"] = len(controlled.public_attempts)
        report["accepted_decisions"] = decision_count
        report["decision_port_attempts"] = len(
            controlled.public_attempts
        )
        report["decision_model_review_accepted"] = sum(
            item.get("review_accepted") is True
            for item in controlled.public_attempts
        )
        report["host_committed_decisions"] = decision_count
        report["decision_public_attempts"] = deepcopy(
            controlled.public_attempts
        )
        expression_cases = project_single_case(
            case_id=source_case_id,
            report=life_report,
        )
        if len(expression_cases) != decision_count:
            raise RunError(
                "接受的决定与表达输入不是一一对应",
                code="V65_EXPRESSION_MAPPING_INVALID",
            )
        for expression_case in expression_cases:
            view = execute_expression(
                expression_case,
                observed_expression_generator,
                observed_expression_reviewer,
                allow_external_model_calls=True,
            )
            views.append(view)
            report["expression_attempts"] = len(views)
            report["accepted_expressions"] = len(views)
    except BaseException as error:
        if not isinstance(error, Exception):
            raise
        fatal_code = _error_code(error)

    observed_attempts = (
        controlled.public_attempts if controlled is not None else []
    )
    report["decision_attempts"] = len(observed_attempts)
    report["decision_port_attempts"] = len(observed_attempts)
    report["decision_model_review_accepted"] = sum(
        item.get("review_accepted") is True
        for item in observed_attempts
    )
    report["host_committed_decisions"] = (
        life_report["counts"]["decisions"]
        if life_report is not None
        else None
    )
    report["accepted_decisions"] = report["host_committed_decisions"]
    report["decision_public_attempts"] = deepcopy(observed_attempts)
    guidance_records = (
        deepcopy(generator.guidance_records)
        if generator is not None
        else []
    )
    report["guidance"] = {
        "schema": GUIDANCE_SCHEMA,
        "records": guidance_records,
        "dynamic_host_guidance_enabled": True,
        "guidance_was_serialized_into_actual_request_body": bool(
            guidance_records
        ),
    }
    reviewer_policy_records = (
        deepcopy(reviewer.policy_records)
        if reviewer is not None
        else []
    )
    report["grounding_control"] = {
        "schema": CONDITION_GROUNDING_SCHEMA,
        "review_policy_schema": REVIEW_POLICY_SCHEMA,
        "host_pre_review_condition_check_enabled": True,
        "reviewer_scene_authority_policy_enabled": True,
        "checks": deepcopy(condition_checks),
        "reviewer_policy_records": reviewer_policy_records,
        "reviewer_policy_was_serialized_into_actual_request_body": bool(
            reviewer_policy_records
        ),
    }
    report["counter_willingness_control"] = {
        "schema": COUNTER_WILLINGNESS_SCHEMA,
        "freeze_policy": deepcopy(freeze["negotiation_control"]),
        "checks": deepcopy(counter_willingness_checks),
        "host_pre_review_check_enabled": True,
        "rejected_before_model_review": sum(
            item.get("accepted") is False
            for item in counter_willingness_checks
        ),
    }
    report["actor_consistency_control"] = {
        "schema": ACTOR_CONSISTENCY_SCHEMA,
        "check_schema": ACTOR_CONSISTENCY_CHECK_SCHEMA,
        "freeze_policy": deepcopy(freeze["negotiation_control"]),
        "checks": deepcopy(consistency_checks),
        "host_pre_review_check_enabled": True,
        "rejected_before_model_review": sum(
            item.get("accepted") is False
            for item in consistency_checks
        ),
    }
    expression_scope_generator_records = (
        deepcopy(expression_generator.scope_records)
        if expression_generator is not None
        else []
    )
    expression_scope_reviewer_records = (
        deepcopy(expression_reviewer.scope_review_checks)
        if expression_reviewer is not None
        else []
    )
    report["expression_scope_control"] = {
        "schema": EXPRESSION_SCOPE_SCHEMA,
        "freeze_policy": deepcopy(
            freeze["expression_scope_control"]
        ),
        "generator_records": expression_scope_generator_records,
        "reviewer_precheck_records": (
            expression_scope_reviewer_records
        ),
        "atomic_scope_exception_was_serialized": any(
            item["atomic_scope_exception_serialized"]
            for item in expression_scope_generator_records
        ),
        "reviewer_precheck_rejections": sum(
            item["accepted"] is False
            for item in expression_scope_reviewer_records
        ),
    }
    report["quality_evidence"] = build_quality_report(
        life_report=life_report,
        attempts=observed_attempts,
        guidance_records=guidance_records,
        transport_mode=transport_mode,
    )

    reloaded_payload = payload
    reloaded = False
    try:
        reloaded_payload = vault.load()
        reloaded = reloaded_payload == payload
        if not reloaded:
            fatal_code = fatal_code or "V65_EVIDENCE_RELOAD_MISMATCH"
    except Exception as error:
        fatal_code = fatal_code or _error_code(error)
    report["evidence"] = _evidence_summary(
        vault=vault,
        payload=reloaded_payload,
        reloaded=reloaded,
    )

    port_objects = (
        generator,
        reviewer,
        expression_generator,
        expression_reviewer,
    )
    port_names = (
        "decision_generator",
        "decision_reviewer",
        "expression_generator",
        "expression_reviewer",
    )
    credential_sources = {
        name: (
            port.credential_source
            if port is not None
            else "not_loaded"
        )
        for name, port in zip(port_names, port_objects)
    }
    port_summaries: dict[str, Any] = {}
    external_calls = 0
    for name, path, port in zip(
        port_names,
        resolved_ledgers,
        port_objects,
    ):
        if port is None:
            port_summaries[name] = {
                "status": "not_constructed",
                "external_model_calls": 0,
            }
            continue
        calls = port.external_model_calls
        external_calls += calls
        port_summaries[name] = {
            "provider_id": getattr(
                port,
                "provider_id",
                getattr(port, "reviewer_id", None),
            ),
            "model_id": port.model_id,
            "external_model_calls": calls,
            "credential_source": port.credential_source,
            "ledger_path": str(path),
            "ledger": port.ledger.summary(),
            "audits": port.audits,
        }
    report["ports"] = port_summaries
    report["credential_sources"] = credential_sources
    report["underlying_external_model_calls"] = external_calls

    if (
        not fatal_code
        and life_report is not None
        and len(views) == life_report["counts"]["decisions"]
        and 0 < len(views) <= MAX_DECISIONS
        and external_calls <= MAX_EXTERNAL_CALLS
    ):
        try:
            if reloaded_payload != payload:
                raise RunError(
                    "模型证据重载不一致",
                    code="V65_EVIDENCE_RELOAD_MISMATCH",
                )
            provenance = {
                "schema": PROVENANCE_SCHEMA,
                "execution_mode": transport_mode,
                "source_case_id": source_case_id,
                "model_id": adapters.MODEL_ID,
                "same_model_two_call_review": True,
                "review_model_independence": False,
                "decision_count": len(views),
                "expression_count": len(views),
                "underlying_external_model_calls": external_calls,
                "real_model_output": transport_mode == "real_network",
                "credential_sources": deepcopy(credential_sources),
                "freeze_sha256": freeze["freeze_sha256"],
                "evidence_file_sha256": vault.sha256(),
                "evidence_payload_sha256": canonical_sha256(
                    reloaded_payload
                ),
                "run_id": run_id,
                "automatic_retry_allowed": False,
                "manual_review_required": True,
                "source_report_sha256": life_report["report_sha256"],
            }
            case = build_live_case(
                case_id=archived_case_id,
                source_case_id=source_case_id,
                participant_order=list(
                    _selected_case(source_case_id).participant_order
                ),
                report=life_report,
                views=views,
                provenance=provenance,
            )
            archive_receipt = LiveArchive(
                resolved_database
            ).append_case(case)
        except Exception as error:
            fatal_code = _error_code(error)
            case = None
            archive_receipt = None
    elif not fatal_code:
        fatal_code = "V65_CASE_COMPLETION_INVALID"

    after_inventory: dict[str, Any]
    try:
        after_inventory = budget_reader(ledger_root)
    except Exception:
        after_inventory = {"status": "unverified"}
    report.update({
        "status": "archived" if case is not None and not fatal_code else "stopped",
        "fatal_code": fatal_code,
        "real_model_output": (
            transport_mode == "real_network"
            and case is not None
            and not fatal_code
        ),
        "real_case_completed": case is not None and not fatal_code,
        "manual_review_required": True,
        "underlying_external_model_calls": external_calls,
        "archive": archive_receipt,
        "database": str(resolved_database),
        "budget_after": after_inventory,
        "updated_at": utc_now(),
    })
    if case is not None and not fatal_code:
        report["case_artifact_sha256"] = case["artifact_sha256"]
    _checkpoint(report_path, report)
    return ExecutionResult(report=deepcopy(report), case=case)


def run_injected_rehearsal(
    root: Path,
    *,
    source_case_id: str = SOURCE_CASE_ID,
    cipher: Any = None,
    database_path: Path | None = None,
) -> ExecutionResult:
    root = Path(root).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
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
    freeze = build_freeze(source_case_id)

    return execute_gated(
        root / "run",
        authorization=adapters.AUTHORIZATION,
        credential_loader=lambda: "sk-v65-injected-fixture-only-000000000000",
        transports=transports,
        freeze_record=freeze,
        ledger_paths=tuple(
            root / f"ledger-{index}.json"
            for index in range(1, 5)
        ),  # type: ignore[arg-type]
        database_path=database_path or root / "v43.sqlite3",
        cipher=cipher,
    )


def authorization_proposal(freeze: dict[str, Any]) -> dict[str, Any]:
    plan = freeze["plan"]
    proposal: dict[str, Any] = {
        "schema": PROPOSAL_SCHEMA,
        "title": "v65 必要公开条件单案授权建议（尚未授权）",
        "freeze_sha256": freeze["freeze_sha256"],
        "model": "deepseek-flash",
        "source_case_id": plan["source_case_id"],
        "archived_case_id": plan["archived_case_id"],
        "scope": (
            "仅 V65COND 一个单日合成共享提醒板案例：公开条件限定"
            "提醒板只能记录双方同意公开的事项，缺少它会把方案扩大成"
            "无限制共享备忘。观察模型是否在结构化决定中保留该条件，"
            "并验证主机接纳、表达和归档逐字保存。条件为空、接受、"
            "反提议、拒绝、边界、暂缓或退出都允许，不预设结果。"
            "沿用 v62 隔离合同，决策生成、决策复核、表达生成、"
            "表达复核均固定 deepseek-flash。决策上限 4、总请求"
            "上限 16；失败关闭，不修字、不重试、不扩大范围。"
        ),
        "hard_limits": {
            "decisions": MAX_DECISIONS,
            "external_model_calls": MAX_EXTERNAL_CALLS,
            "calls_by_port": {
                "decision_generation": MAX_CALLS_PER_PORT,
                "decision_review": MAX_CALLS_PER_PORT,
                "expression_generation": MAX_CALLS_PER_PORT,
                "expression_review": MAX_CALLS_PER_PORT,
            },
        },
        "budget": {
            "combined_conservative_reservation_cny": plan[
                "combined_conservative_reservation_cny"
            ],
            "program_hard_cap_cny": plan["program_hard_cap_cny"],
            "not_actual_bill": True,
        },
        "authorization_marker": adapters.AUTHORIZATION,
        "new_run_directory_outside_repository_required": True,
        "new_v65_ledgers_required": True,
        "automatic_retry_fixup_scope_expansion_allowed": False,
        "host_accepts_on_actor_behalf": False,
        "dynamic_guidance_in_scope": True,
        "owner_actor_consistency_enforcement_in_scope": True,
        "manual_review_required": True,
        "targeted_acceptance": {
            "event_order": list(TARGET_EVENT_ORDER),
            "issue_classes": [
                "shared_board_note_is_incomplete_without_its_public_scope",
                "accepted_public_conditions_appear_as_verbatim_atoms",
                "accepted_public_conditions_remain_in_archived_terms",
            ],
            "positive_controls": [
                "condition_source_is_public_brief_or_current_actor_fact",
                "empty_conditions_and_nonproposal_actions_remain_allowed",
                "real_model_response_and_outcome_are_not_prescribed",
            ],
        },
        "real_authorization_granted": False,
        "decision": "等待负责人另行明确批准后，才可执行 live",
    }
    proposal["proposal_sha256"] = canonical_sha256(proposal)
    return proposal


def _public_rehearsal(
    report: dict[str, Any],
    case: dict[str, Any] | None,
) -> dict[str, Any]:
    value = deepcopy(report)
    value["schema"] = REHEARSAL_SCHEMA
    value["real_authorization_granted"] = False
    value["real_model_output"] = False
    value["injected_transport_only"] = True
    value["api_key_access"] = False
    value["real_profile_access"] = False
    value["formal_holdout"] = False
    value["prepared_case_artifact_sha256"] = (
        case["artifact_sha256"] if case is not None else None
    )
    value["database"] = "<temporary-v43-compatible-database>"
    for port in value.get("ports", {}).values():
        if isinstance(port, dict) and "ledger_path" in port:
            port["ledger_path"] = "<temporary-v65-ledger>"
    return value


def write_artifacts(
    output_dir: Path,
    *,
    freeze: dict[str, Any],
    result: ExecutionResult,
) -> dict[str, Any]:
    public = _public_rehearsal(result.report, result.case)
    _write_new(output_dir / "development-freeze-v1.json", freeze)
    _write_new(output_dir / "injected-rehearsal-v1.json", public)
    if result.case is not None:
        _write_new(output_dir / "prepared-case-v65.json", result.case)
    _write_new(
        output_dir / "authorization-proposal-v1.json",
        authorization_proposal(freeze),
    )
    return {
        "status": public["status"],
        "decisions": public["accepted_decisions"],
        "expressions": public["accepted_expressions"],
        "external_calls_reported": public[
            "underlying_external_model_calls"
        ],
        "real_model_output": False,
        "manual_review_required": True,
        "freeze": verify_freeze(freeze),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="v65 单案默认关闭真实入口与注入运输演练"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    case_choices = tuple(ARCHIVED_CASE_IDS)
    plan_command = commands.add_parser("plan")
    plan_command.add_argument(
        "--source-case",
        choices=case_choices,
        default=SOURCE_CASE_ID,
    )
    freeze_command = commands.add_parser("freeze")
    freeze_command.add_argument("--output", type=Path, default=FREEZE_PATH)
    freeze_command.add_argument(
        "--source-case",
        choices=case_choices,
        default=SOURCE_CASE_ID,
    )
    offline_command = commands.add_parser("offline")
    offline_command.add_argument("--output-dir", type=Path, default=ARTIFACTS)
    offline_command.add_argument(
        "--source-case",
        choices=case_choices,
        default=SOURCE_CASE_ID,
    )
    live_command = commands.add_parser("live")
    live_command.add_argument("--run-dir", type=Path, required=True)
    live_command.add_argument("--authorization")
    live_command.add_argument("--use-saved-key", action="store_true")
    live_command.add_argument("--freeze", type=Path, default=FREEZE_PATH)
    live_command.add_argument("--database", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            print(json.dumps(
                live_plan(args.source_case),
                ensure_ascii=False,
                indent=2,
            ))
            return 0
        if args.command == "freeze":
            freeze = build_freeze(args.source_case)
            _write_new(args.output, freeze)
            print(json.dumps(verify_freeze(freeze), ensure_ascii=False, indent=2))
            return 0
        if args.command == "offline":
            with tempfile.TemporaryDirectory(prefix="v65-injected-") as temp:
                result = run_injected_rehearsal(
                    Path(temp),
                    source_case_id=args.source_case,
                )
                freeze = build_freeze(args.source_case)
                summary = write_artifacts(
                    args.output_dir,
                    freeze=freeze,
                    result=result,
                )
            print(json.dumps(summary, ensure_ascii=False, indent=2))
            return 0 if summary["status"] == "archived" else 2
        result = execute_gated(
            args.run_dir,
            authorization=args.authorization,
            use_saved_key=args.use_saved_key,
            freeze_path=args.freeze,
            database_path=args.database,
        )
        print(json.dumps(result.report, ensure_ascii=False, indent=2))
        return 0 if result.report["status"] == "archived" else 2
    except Exception as error:
        print(json.dumps({
            "ok": False,
            "code": str(getattr(error, "code", "V65_COMMAND_FAILED")),
            "message": str(error),
        }, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
