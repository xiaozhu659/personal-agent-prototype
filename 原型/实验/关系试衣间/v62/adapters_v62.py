"""Default-closed v62 adapters over the reviewed v41 and v35 clients.

The v62 marker enables this isolated one-case runner only. Construction does
not read a credential, create a ledger, or open a socket. The underlying
clients retain their transport, budget, settlement, and failure behavior.
"""

from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
import importlib.util
from pathlib import Path
import sys
from typing import Any, Callable


HERE = Path(__file__).resolve().parent
RELATIONSHIP = HERE.parent
for directory in (
    RELATIONSHIP / "v41",
    RELATIONSHIP / "v35",
    RELATIONSHIP / "v23",
    RELATIONSHIP / "v25",
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))


def _load_alias(name: str, path: Path) -> Any:
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


v41 = _load_alias(
    "v62_underlying_v41_adapters",
    RELATIONSHIP / "v41" / "natural_adapters.py",
)
v35 = _load_alias(
    "v62_underlying_v35_adapters",
    RELATIONSHIP / "v35" / "natural_adapters.py",
)

from v62.negotiation_guidance import (  # noqa: E402
    guidance_text,
    next_action_guidance,
)
from v62.condition_grounding import (  # noqa: E402
    REVIEW_POLICY_SCHEMA,
    reviewer_grounding_policy,
    reviewer_grounding_text,
)
from v62.expression_scope import (  # noqa: E402
    SCHEMA as EXPRESSION_SCOPE_SCHEMA,
    generation_prompt_suffix,
    model_facing_generation_request,
    request_requires_simulation_scope,
    reviewer_prompt_suffix,
    validate_review_request_scope,
)


AUTHORIZATION = "V62_PUBLIC_PROPOSAL_SEMANTICS_REGRESSION"
MODEL_ID = "deepseek-flash"
DECISION_GENERATOR_ID = "v62-decision-deepseek-flash-generator"
DECISION_REVIEWER_ID = "v62-decision-deepseek-flash-reviewer"
EXPRESSION_GENERATOR_ID = "v62-expression-deepseek-flash-generator"
EXPRESSION_REVIEWER_ID = "v62-expression-deepseek-flash-reviewer"
MAX_CALLS_PER_PORT = 3
AdapterError = v41.AdapterError


def model_facing_request(
    request: dict[str, Any],
    guidance: dict[str, Any],
) -> dict[str, Any]:
    """Narrow the wire action space without changing the canonical request."""

    allowed = list(guidance["allowed_actions"])
    rendered = deepcopy(request)
    rendered["allowed_actions"] = allowed
    rendered["output_contract"]["fields"]["action"]["enum"] = list(
        allowed
    )
    requirements = rendered["output_contract"][
        "action_field_requirements"
    ]
    requirements["hold_boundary"]["reply_to"] = (
        "required_existing_other_actor_decision_with_action_in:"
        "propose,counterpropose,ask"
    )
    return rendered


def generation_system_prompt() -> str:
    base = v41.generator_system_prompt().replace(
        "hold_boundary 的 reply_to 必须指向对方的 propose 或 "
        "counterpropose，必须带 boundary",
        "hold_boundary 的 reply_to 必须指向对方的 propose、"
        "counterpropose 或 ask，必须带 boundary",
    )
    return (
        base
        + "\n\nv62 本轮动作空间覆盖：v41 列出的九类行动是完整能力集合，"
        "不代表本轮每一类都开放。用户请求中的 allowed_actions 与 "
        "output_contract.fields.action.enum 已由主机同步收窄；这两个字段"
        "的交集是唯一可选集合，不得输出其中没有的行动。集合不含 "
        "propose/counterpropose 时，不得以任何理由继续提出或修改方案。"
        "v62 的隔离合同修订同时明确：对方提出尚未回答的公开问题时，"
        "hold_boundary 可以直接 reply_to 该 ask；它仍是回答和保留边界，"
        "不是把问题反问回去。"
    )


def generator_request_body(
    request: dict[str, Any],
    *,
    guidance: dict[str, Any] | None = None,
) -> bytes:
    """Serialize the reviewed request with v62's dynamic host guidance."""

    checked = guidance or next_action_guidance(request)
    rendered = model_facing_request(request, checked)
    system = generation_system_prompt() + guidance_text(checked)
    return v41._encode_body(
        rendered,
        model_id=MODEL_ID,
        system=system,
        max_tokens=v41.GENERATOR_MAX_OUTPUT_TOKENS,
    )


def _mapped_authorization(
    authorization: str | None,
    *,
    underlying: Any,
) -> str | None:
    if authorization not in {None, AUTHORIZATION}:
        raise AdapterError("v62 授权标记无效", code="AUTHORIZATION_INVALID")
    return (
        underlying.AUTHORIZATION
        if authorization == AUTHORIZATION
        else None
    )


class DecisionGeneratorClient(
    v41.DeepSeekAutonomousDecisionGeneratorClient
):
    provider_id = DECISION_GENERATOR_ID

    def __init__(
        self,
        ledger_path: Path,
        *,
        authorization: str | None = None,
        max_calls: int = MAX_CALLS_PER_PORT,
        run_cap: Decimal = Decimal("0"),
        credential_loader: Callable[[], str] | None = None,
        transport: Any = None,
        budget_reader: Callable[[Path], dict[str, Any]] = (
            v41.v23_adapters.budget_inventory
        ),
    ) -> None:
        super().__init__(
            ledger_path,
            authorization=_mapped_authorization(
                authorization,
                underlying=v41,
            ),
            max_calls=max_calls,
            run_cap=run_cap,
            credential_loader=credential_loader,
            transport=transport,
            budget_reader=budget_reader,
        )
        self.guidance_records: list[dict[str, Any]] = []

    def _request_body(self, request: dict[str, Any]) -> bytes:
        guidance = next_action_guidance(request)
        body = generator_request_body(request, guidance=guidance)
        self.guidance_records.append({
            "sequence": len(self.guidance_records) + 1,
            "actor_id": guidance["actor_id"],
            "phase": guidance["phase"],
            "reason_code": guidance["reason_code"],
            "allowed_actions": list(guidance["allowed_actions"]),
            "counterproposals_remaining": guidance[
                "counterproposals_remaining"
            ],
            "questions_remaining": guidance["questions_remaining"],
            "unanswered_other_question_decision_id": guidance[
                "unanswered_other_question_decision_id"
            ],
            "question_must_be_answered_before_new_question": guidance[
                "question_must_be_answered_before_new_question"
            ],
            "request_body_bytes": len(body),
            "model_facing_allowed_actions_narrowed": True,
            "model_facing_action_enum_matches_guidance": True,
            "willingness_to_counter": guidance[
                "counter_willingness"
            ]["willingness_to_counter"],
            "counterproposal_allowed": guidance[
                "counter_willingness"
            ]["counterproposal_allowed"],
            "actor_consistency_constraint_count": len(
                guidance["actor_consistency"]["constraints"]
            ),
            "proposal_allowed_by_actor_consistency": guidance[
                "actor_consistency"
            ]["proposal_allowed"],
            "accept_trial_allowed_by_actor_consistency": guidance[
                "actor_consistency"
            ]["accept_trial_allowed"],
            "exit_required_by_actor_consistency": guidance[
                "actor_consistency"
            ]["required_exit"],
            "only_exit_allowed_by_actor_consistency": guidance[
                "actor_consistency"
            ]["allowed_only_exit"],
            "condition_source_count": len(
                guidance["condition_grounding"][
                    "allowed_condition_sources"
                ]
            ),
            "condition_pre_review_check_enabled": True,
            "temporal_effect_policy_schema": guidance[
                "temporal_effect_policy"
            ]["schema"],
            "proposal_scheduling_available": guidance[
                "temporal_effect_policy"
            ]["proposal_scheduling_available"],
            "non_schedulable_effect_count": len(
                guidance["temporal_effect_policy"][
                    "non_schedulable_effects"
                ]
            ),
        })
        return body


class DecisionReviewerClient(
    v41.DeepSeekAutonomousDecisionReviewerClient
):
    reviewer_id = DECISION_REVIEWER_ID

    def __init__(
        self,
        ledger_path: Path,
        *,
        authorization: str | None = None,
        max_calls: int = MAX_CALLS_PER_PORT,
        run_cap: Decimal = Decimal("0"),
        credential_loader: Callable[[], str] | None = None,
        transport: Any = None,
        budget_reader: Callable[[Path], dict[str, Any]] = (
            v41.v23_adapters.budget_inventory
        ),
    ) -> None:
        super().__init__(
            ledger_path,
            authorization=_mapped_authorization(
                authorization,
                underlying=v41,
            ),
            max_calls=max_calls,
            run_cap=run_cap,
            credential_loader=credential_loader,
            transport=transport,
            budget_reader=budget_reader,
        )
        self.policy_records: list[dict[str, Any]] = []

    def _request_body(self, request: dict[str, Any]) -> bytes:
        policy = reviewer_grounding_policy(request)
        body = v41._encode_body(
            request,
            model_id=MODEL_ID,
            system=(
                v41.reviewer_system_prompt()
                + reviewer_grounding_text(policy)
            ),
            max_tokens=v41.REVIEWER_MAX_OUTPUT_TOKENS,
        )
        self.policy_records.append({
            "sequence": len(self.policy_records) + 1,
            "schema": REVIEW_POLICY_SCHEMA,
            "candidate_digest": request["candidate_digest"],
            "condition_source_count": len(
                policy["allowed_condition_sources"]
            ),
            "request_body_bytes": len(body),
            "scene_values_authoritative": True,
        })
        return body


class ExpressionGeneratorClient(
    v35.DeepSeekDecisionExpressionGeneratorClient
):
    provider_id = EXPRESSION_GENERATOR_ID

    def __init__(
        self,
        ledger_path: Path,
        *,
        authorization: str | None = None,
        max_calls: int = MAX_CALLS_PER_PORT,
        run_cap: Decimal = Decimal("0"),
        credential_loader: Callable[[], str] | None = None,
        transport: Any = None,
        budget_reader: Callable[[Path], dict[str, Any]] = (
            v35.v25_adapters.v23_adapters.budget_inventory
        ),
    ) -> None:
        super().__init__(
            ledger_path,
            authorization=_mapped_authorization(
                authorization,
                underlying=v35,
            ),
            max_calls=max_calls,
            run_cap=run_cap,
            credential_loader=credential_loader,
            transport=transport,
            budget_reader=budget_reader,
        )
        self.scope_records: list[dict[str, Any]] = []

    def _request_body(self, request: dict[str, Any]) -> bytes:
        required = request_requires_simulation_scope(request)
        rendered = model_facing_generation_request(request)
        body = v35._encode_body(
            rendered,
            model_id=v35.GENERATOR_MODEL_ID,
            system=(
                v35.generator_system_prompt()
                + generation_prompt_suffix(request)
            ),
            max_tokens=v35.GENERATOR_MAX_OUTPUT_TOKENS,
        )
        self.scope_records.append({
            "sequence": len(self.scope_records) + 1,
            "schema": EXPRESSION_SCOPE_SCHEMA,
            "simulation_scope_required": required,
            "atomic_scope_exception_serialized": required,
            "request_body_bytes": len(body),
        })
        return body


class ExpressionReviewerClient(
    v35.DeepSeekDecisionExpressionReviewerClient
):
    reviewer_id = EXPRESSION_REVIEWER_ID

    def __init__(
        self,
        ledger_path: Path,
        *,
        authorization: str | None = None,
        max_calls: int = MAX_CALLS_PER_PORT,
        run_cap: Decimal = Decimal("0"),
        credential_loader: Callable[[], str] | None = None,
        transport: Any = None,
        budget_reader: Callable[[Path], dict[str, Any]] = (
            v35.v25_adapters.v23_adapters.budget_inventory
        ),
    ) -> None:
        super().__init__(
            ledger_path,
            authorization=_mapped_authorization(
                authorization,
                underlying=v35,
            ),
            max_calls=max_calls,
            run_cap=run_cap,
            credential_loader=credential_loader,
            transport=transport,
            budget_reader=budget_reader,
        )
        self.scope_review_checks: list[dict[str, Any]] = []

    def review(self, request: dict[str, Any]) -> str:
        try:
            checked = validate_review_request_scope(request)
        except Exception as error:
            self.scope_review_checks.append({
                "sequence": len(self.scope_review_checks) + 1,
                "schema": EXPRESSION_SCOPE_SCHEMA,
                "simulation_scope_required": True,
                "candidate_scope_marker_present": False,
                "accepted": False,
                "result_code": str(
                    getattr(
                        error,
                        "code",
                        "EXPRESSION_SCOPE_CHECK_FAILED",
                    )
                ),
            })
            raise
        self.scope_review_checks.append({
            "sequence": len(self.scope_review_checks) + 1,
            **checked,
        })
        return super().review(request)

    def _request_body(self, request: dict[str, Any]) -> bytes:
        return v35._encode_body(
            request,
            model_id=v35.REVIEWER_MODEL_ID,
            system=(
                v35.reviewer_system_prompt()
                + reviewer_prompt_suffix(request)
            ),
            max_tokens=v35.REVIEWER_MAX_OUTPUT_TOKENS,
        )


def default_ledger_paths(root: Path | None = None) -> tuple[Path, ...]:
    if root is None:
        import os

        local_appdata = os.environ.get("LOCALAPPDATA", "").strip()
        root = (
            Path(local_appdata).resolve() / "DormAgent"
            if local_appdata
            else Path.home() / "AppData" / "Local" / "DormAgent"
        )
    checked = Path(root).expanduser().resolve()
    return (
        checked / "v62_decision_generation_budget_ledger.json",
        checked / "v62_decision_reviewer_budget_ledger.json",
        checked / "v62_expression_generation_budget_ledger.json",
        checked / "v62_expression_reviewer_budget_ledger.json",
    )


def generator_reservation(byte_count: int) -> Decimal:
    return v41.generator_reservation(byte_count)


def reviewer_reservation(byte_count: int) -> Decimal:
    return v41.reviewer_reservation(byte_count)


def expression_generator_reservation(byte_count: int) -> Decimal:
    return v35.generator_reservation(byte_count)


def expression_reviewer_reservation(byte_count: int) -> Decimal:
    return v35.reviewer_reservation(byte_count)


__all__ = [
    "AUTHORIZATION",
    "AdapterError",
    "DECISION_GENERATOR_ID",
    "DECISION_REVIEWER_ID",
    "DecisionGeneratorClient",
    "DecisionReviewerClient",
    "EXPRESSION_GENERATOR_ID",
    "EXPRESSION_REVIEWER_ID",
    "ExpressionGeneratorClient",
    "ExpressionReviewerClient",
    "MAX_CALLS_PER_PORT",
    "MODEL_ID",
    "default_ledger_paths",
    "expression_generator_reservation",
    "expression_reviewer_reservation",
    "generation_system_prompt",
    "generator_reservation",
    "model_facing_request",
    "reviewer_reservation",
]
