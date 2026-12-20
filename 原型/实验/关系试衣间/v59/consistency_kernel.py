"""General actor consistency rules for proposals, acceptance, and review.

The kernel never infers semantics from arbitrary free text.  It combines:

* the actor's reviewed acceptable window;
* structured ``ActorState.boundaries``;
* reviewed fact constraints from the frozen profile data; and
* boundaries the same actor already stated publicly in this negotiation.

The same rules are evaluated before generation, after strict candidate parse
and before model review, and again by the decision engine.  They apply to every
actor and scenario; there are no scenario-id branches in this module.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Any, Iterable, Mapping

from contracts import ActorState, DecisionContext, DecisionDraft, RuleTerms


PROFILE_SCHEMA = "relationship-fitting-room-v59-reviewed-actor-constraints-v1"
SCHEMA = "relationship-fitting-room-v59-actor-consistency-policy-v1"
CHECK_SCHEMA = "relationship-fitting-room-v59-actor-consistency-check-v1"
PROFILE_PATH = Path(__file__).resolve().parent / "profiles" / "actor-constraints-v1.json"
PROPOSAL_ACTIONS = frozenset({"propose", "counterpropose"})
DEFERRED_ACTIONS = frozenset({"propose", "counterpropose", "accept_trial"})
DAY_END_MINUTE = 24 * 60

WINDOW_CODE = "DECISION_OWN_ACCEPTABLE_WINDOW_CONFLICT"
BOUNDARY_CODE = "DECISION_OWN_BOUNDARY_CONFLICT"
DEFER_CODE = "DECISION_ACTOR_DEFERS_UNRESOLVED_TOPIC"
EXIT_CODE = "DECISION_ACTOR_MUST_EXIT_AFTER_REPEATED_BOUNDARY_VIOLATION"
SOURCE_CODE = "ACTOR_CONSTRAINT_PROFILE_INVALID"


@dataclass(frozen=True)
class ReviewedFactConstraint:
    constraint_id: str
    actor_id: str
    topic: str
    source_fact_id: str
    source_fact_text: str
    blocked_effect: str
    forbidden_from_minute: int | None
    forbidden_until_minute: int | None


@dataclass(frozen=True)
class FormalConstraint:
    constraint_id: str
    actor_id: str
    blocked_effect: str
    forbidden_from_minute: int | None
    forbidden_until_minute: int | None
    source_kind: str
    source_id: str
    source_statement_sha256: str


class ActorConsistencyError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        code: str,
        record: dict[str, Any],
    ) -> None:
        super().__init__(message)
        self.code = code
        self.record = deepcopy(record)


class ConstraintProfileError(RuntimeError):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.code = SOURCE_CODE


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _time_pair(
    value: Mapping[str, Any],
    *,
    required: bool = False,
) -> int | None:
    minute = value.get("forbidden_from_minute")
    until = value.get("forbidden_until_minute")
    if minute is None and until is None:
        if required:
            raise ConstraintProfileError("约束缺少禁止时段")
        return None
    if (
        type(minute) is not int
        or type(until) is not int
        or not 0 <= minute < until <= DAY_END_MINUTE
    ):
        raise ConstraintProfileError("约束禁止时段无效")
    return minute


def load_reviewed_constraints(
    path: Path = PROFILE_PATH,
) -> tuple[ReviewedFactConstraint, ...]:
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except Exception as error:
        raise ConstraintProfileError("无法读取已审核约束画像") from error
    if (
        not isinstance(record, dict)
        or record.get("schema") != PROFILE_SCHEMA
        or not isinstance(record.get("constraints"), list)
    ):
        raise ConstraintProfileError("已审核约束画像结构无效")
    result: list[ReviewedFactConstraint] = []
    seen: set[str] = set()
    for item in record["constraints"]:
        if not isinstance(item, dict):
            raise ConstraintProfileError("约束条目必须是对象")
        constraint_id = item.get("constraint_id")
        if (
            not isinstance(constraint_id, str)
            or not constraint_id
            or constraint_id in seen
        ):
            raise ConstraintProfileError("约束编号为空或重复")
        seen.add(constraint_id)
        for key in (
            "actor_id",
            "topic",
            "source_fact_id",
            "source_fact_text",
            "blocked_effect",
        ):
            if not isinstance(item.get(key), str) or not item[key]:
                raise ConstraintProfileError(f"约束字段 {key} 无效")
        minute = _time_pair(item, required=True)
        assert minute is not None
        result.append(
            ReviewedFactConstraint(
                constraint_id=constraint_id,
                actor_id=item["actor_id"],
                topic=item["topic"],
                source_fact_id=item["source_fact_id"],
                source_fact_text=item["source_fact_text"],
                blocked_effect=item["blocked_effect"],
                forbidden_from_minute=item["forbidden_from_minute"],
                forbidden_until_minute=item[
                    "forbidden_until_minute"
                ],
            )
        )
    return tuple(result)


def profile_digest(path: Path = PROFILE_PATH) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except Exception as error:
        raise ConstraintProfileError("无法计算约束画像摘要") from error


def _state_constraints(
    actor_id: str,
    state: ActorState,
    reviewed: Iterable[ReviewedFactConstraint],
    *,
    topic: str | None = None,
) -> list[FormalConstraint]:
    if state.actor_id != actor_id:
        raise ConstraintProfileError("当前行动者与私人状态不一致")
    facts = {item.fact_id: item for item in state.facts}
    constraints: list[FormalConstraint] = []
    for item in reviewed:
        if (
            item.actor_id != actor_id
            or topic is None
            or item.topic != topic
        ):
            continue
        fact = facts.get(item.source_fact_id)
        if fact is None:
            raise ConstraintProfileError(
                "已审核约束的来源事实在当前主题中缺失，主机拒绝跳过约束"
            )
        if fact.text != item.source_fact_text:
            raise ConstraintProfileError(
                "已审核约束的来源事实被改写，主机拒绝继续猜测"
            )
        constraints.append(
            FormalConstraint(
                constraint_id=item.constraint_id,
                actor_id=actor_id,
                blocked_effect=item.blocked_effect,
                forbidden_from_minute=item.forbidden_from_minute,
                forbidden_until_minute=item.forbidden_until_minute,
                source_kind="reviewed_fact_constraint",
                source_id=item.source_fact_id,
                source_statement_sha256=_sha256_text(fact.text),
            )
        )
    for boundary in state.boundaries:
        if not boundary.effect:
            continue
        constraints.append(
            FormalConstraint(
                constraint_id=f"actor-boundary:{boundary.code}",
                actor_id=actor_id,
                blocked_effect=boundary.effect,
                forbidden_from_minute=None,
                forbidden_until_minute=None,
                source_kind="reviewed_actor_state_boundary",
                source_id=boundary.code,
                source_statement_sha256=_sha256_text(boundary.text),
            )
        )
    return constraints


def _prior_public_constraints(
    *,
    actor_id: str,
    topic: str,
    public_history: Iterable[Mapping[str, Any]],
) -> list[FormalConstraint]:
    constraints: list[FormalConstraint] = []
    for item in public_history:
        boundary = item.get("boundary")
        if (
            item.get("topic") != topic
            or item.get("actor_id") != actor_id
            or item.get("action") != "hold_boundary"
            or not isinstance(boundary, dict)
        ):
            continue
        effect = boundary.get("blocked_effect")
        if not isinstance(effect, str) or not effect:
            continue
        constraints.append(
            FormalConstraint(
                constraint_id=f"public-boundary:{item.get('decision_id')}",
                actor_id=actor_id,
                blocked_effect=effect,
                forbidden_from_minute=None,
                forbidden_until_minute=None,
                source_kind="own_prior_public_boundary",
                source_id=str(item.get("decision_id") or "unknown"),
                source_statement_sha256=_sha256_text(
                    str(boundary.get("text") or "")
                ),
            )
        )
    return constraints


def effective_constraints(
    context: DecisionContext,
    *,
    reviewed: Iterable[ReviewedFactConstraint] | None = None,
) -> list[FormalConstraint]:
    """Return actor-local constraints, including prior public boundaries."""

    checked = (
        tuple(reviewed)
        if reviewed is not None
        else load_reviewed_constraints()
    )
    constraints = _state_constraints(
        context.actor_id,
        context.private_state,
        checked,
        topic=context.scenario.topic,
    )
    constraints.extend(_prior_public_constraints(
        actor_id=context.actor_id,
        topic=context.scenario.topic,
        public_history=context.public_history,
    ))
    return constraints


def _forbidden_interval(
    constraint: FormalConstraint,
) -> tuple[int, int]:
    if (
        constraint.forbidden_from_minute is None
        or constraint.forbidden_until_minute is None
    ):
        return 0, DAY_END_MINUTE
    return (
        constraint.forbidden_from_minute,
        constraint.forbidden_until_minute,
    )


def _available_minutes(
    *,
    effect: str,
    start_minute: int,
    end_minute: int,
    constraints: Iterable[FormalConstraint],
) -> int:
    blocked: list[tuple[int, int]] = []
    for constraint in constraints:
        if constraint.blocked_effect != effect:
            continue
        first, last = _forbidden_interval(constraint)
        left = max(start_minute, first)
        right = min(end_minute, last)
        if left < right:
            blocked.append((left, right))
    blocked.sort()
    cursor = start_minute
    available = 0
    for left, right in blocked:
        if right <= cursor:
            continue
        if left > cursor:
            available += left - cursor
        cursor = max(cursor, right)
        if cursor >= end_minute:
            break
    if cursor < end_minute:
        available += end_minute - cursor
    return available


def _constraint_record(item: FormalConstraint) -> dict[str, Any]:
    return {
        "constraint_id": item.constraint_id,
        "actor_id": item.actor_id,
        "blocked_effect": item.blocked_effect,
        "forbidden_from_minute": item.forbidden_from_minute,
        "forbidden_until_minute": item.forbidden_until_minute,
        "applies_all_day": (
            item.forbidden_from_minute is None
            and item.forbidden_until_minute is None
        ),
        "source_kind": item.source_kind,
        "source_id": item.source_id,
        "source_statement_sha256": item.source_statement_sha256,
    }


def _terms_from_value(value: Any) -> RuleTerms | dict[str, Any] | None:
    if isinstance(value, (RuleTerms, dict)):
        return value
    return None


def _terms_values(
    terms: RuleTerms | Mapping[str, Any],
) -> tuple[int, int, list[str]]:
    if isinstance(terms, RuleTerms):
        return (
            terms.start_minute,
            terms.end_minute,
            list(terms.effects),
        )
    return (
        terms.get("start_minute"),
        terms.get("end_minute"),
        list(terms.get("effects") or []),
    )


def _terms_fit(
    terms: RuleTerms | Mapping[str, Any] | None,
    state: ActorState,
    constraints: Iterable[FormalConstraint],
) -> dict[str, Any]:
    if terms is None:
        return {
            "time_window_ok": False,
            "conflicts": [],
            "start_minute": None,
            "end_minute": None,
            "effects": [],
        }
    start, end, effects = _terms_values(terms)
    time_ok = (
        type(start) is int
        and type(end) is int
        and state.acceptable_start_minute <= start < end
        <= state.acceptable_end_minute
    )
    conflicts: list[dict[str, Any]] = []
    if type(start) is int and type(end) is int and end > start:
        seen: set[str] = set()
        for constraint in constraints:
            if (
                constraint.constraint_id in seen
                or constraint.blocked_effect not in effects
            ):
                continue
            first, last = _forbidden_interval(constraint)
            if start < last and end > first:
                seen.add(constraint.constraint_id)
                conflicts.append(_constraint_record(constraint))
    return {
        "time_window_ok": time_ok,
        "conflicts": conflicts,
        "start_minute": start,
        "end_minute": end,
        "effects": effects,
    }


def evaluate_terms_for_state(
    terms: RuleTerms | Mapping[str, Any] | None,
    state: ActorState,
    *,
    public_history: Iterable[Mapping[str, Any]] = (),
    topic: str | None = None,
    reviewed: Iterable[ReviewedFactConstraint] | None = None,
) -> dict[str, Any]:
    """Evaluate formal actor constraints without requiring a scenario id.

    The progress guard only has terms and public history.  Sharing this
    function keeps its "mutually acceptable" decision aligned with the
    pre-generation and pre-review consistency checks.
    """

    checked = (
        tuple(reviewed)
        if reviewed is not None
        else load_reviewed_constraints()
    )
    value = _terms_from_value(terms)
    if topic is None and value is not None:
        topic = (
            value.topic
            if isinstance(value, RuleTerms)
            else value.get("topic")
        )
    if not isinstance(topic, str) or not topic:
        invalid = _terms_fit(value, state, ())
        invalid.update({
            "topic_valid": False,
            "invalid_reason_code": "TERMS_TOPIC_REQUIRED",
            "time_window_ok": False,
        })
        return invalid
    constraints = _state_constraints(
        state.actor_id,
        state,
        checked,
        topic=topic,
    )
    constraints.extend(_prior_public_constraints(
        actor_id=state.actor_id,
        topic=topic,
        public_history=public_history,
    ))
    fit = _terms_fit(value, state, constraints)
    fit["topic_valid"] = True
    return fit


def terms_allowed_for_state(
    terms: RuleTerms | Mapping[str, Any] | None,
    state: ActorState,
    *,
    public_history: Iterable[Mapping[str, Any]] = (),
    topic: str | None = None,
    reviewed: Iterable[ReviewedFactConstraint] | None = None,
) -> bool:
    fit = evaluate_terms_for_state(
        terms,
        state,
        public_history=public_history,
        topic=topic,
        reviewed=reviewed,
    )
    return (
        fit.get("topic_valid") is True
        and fit["time_window_ok"]
        and not fit["conflicts"]
    )


def _public_offers(context: DecisionContext) -> list[dict[str, Any]]:
    return [
        item for item in context.public_history
        if item.get("topic") == context.scenario.topic
        and item.get("actor_id") != context.actor_id
        and item.get("action") in PROPOSAL_ACTIONS
        and isinstance(item.get("terms"), dict)
    ]


def _repeated_boundary_violations(
    context: DecisionContext,
) -> list[dict[str, Any]]:
    """Return effects proposed again after this actor publicly held them."""

    if not context.private_state.exit_on_repeated_boundary_violation:
        return []
    records: list[dict[str, Any]] = []
    history = list(context.public_history)
    for index, item in enumerate(history):
        if (
            item.get("topic") != context.scenario.topic
            or item.get("actor_id") != context.actor_id
            or item.get("action") != "hold_boundary"
        ):
            continue
        boundary = item.get("boundary")
        if not isinstance(boundary, dict):
            continue
        effect = boundary.get("blocked_effect")
        if not isinstance(effect, str) or not effect:
            continue
        repeated: list[str] = []
        for later in history[index + 1:]:
            terms = _terms_from_value(later.get("terms"))
            if (
                later.get("topic") != context.scenario.topic
                or later.get("actor_id") == context.actor_id
                or later.get("action") not in PROPOSAL_ACTIONS
                or terms is None
            ):
                continue
            _, _, effects = _terms_values(terms)
            if effect in effects:
                repeated.append(str(later.get("decision_id") or "unknown"))
        if repeated:
            records.append({
                "prior_boundary_decision_id": str(
                    item.get("decision_id") or "unknown"
                ),
                "blocked_effect": effect,
                "repeated_offer_decision_ids": repeated,
                "policy": "exit_on_repeated_boundary_violation",
            })
    return records


def actor_consistency_policy(
    context: DecisionContext,
    *,
    reviewed: Iterable[ReviewedFactConstraint] | None = None,
) -> dict[str, Any]:
    """Describe feasible proposal and acceptance space for this actor."""

    constraints = effective_constraints(context, reviewed=reviewed)
    relevant = [
        item for item in constraints
        if item.blocked_effect in context.scenario.requested_effects
    ]
    overlap_start = max(
        context.scenario.start_window_minute,
        context.private_state.acceptable_start_minute,
    )
    overlap_end = min(
        context.scenario.end_window_minute,
        context.private_state.acceptable_end_minute,
    )
    feasible_effects = [
        effect for effect in context.scenario.requested_effects
        if overlap_start < overlap_end
        and _available_minutes(
            effect=effect,
            start_minute=overlap_start,
            end_minute=overlap_end,
            constraints=constraints,
        ) > 0
    ]
    acceptable_offers = []
    rejected_offers = []
    for offer in _public_offers(context):
        fit = _terms_fit(
            _terms_from_value(offer.get("terms")),
            context.private_state,
            constraints,
        )
        row = {
            "decision_id": offer.get("decision_id"),
            "actor_id": offer.get("actor_id"),
            "action": offer.get("action"),
            **fit,
        }
        if fit["time_window_ok"] and not fit["conflicts"]:
            acceptable_offers.append(row)
        else:
            rejected_offers.append(row)
    deferred = bool(context.private_state.defer_when_unresolved)
    repeated_boundary_violations = _repeated_boundary_violations(context)
    required_exit = bool(repeated_boundary_violations)
    return {
        "schema": SCHEMA,
        "actor_id": context.actor_id,
        "scenario_id": context.scenario.scenario_id,
        "own_acceptable_window": {
            "start_minute": context.private_state.acceptable_start_minute,
            "end_minute": context.private_state.acceptable_end_minute,
        },
        "scenario_overlap_window": {
            "start_minute": overlap_start if overlap_start < overlap_end else None,
            "end_minute": overlap_end if overlap_start < overlap_end else None,
        },
        "constraints": [_constraint_record(item) for item in relevant],
        "feasible_proposal_effects": feasible_effects,
        "proposal_allowed": not deferred and bool(feasible_effects),
        "defer_when_unresolved": deferred,
        "accept_trial_allowed": not deferred and bool(acceptable_offers),
        "exit_on_repeated_boundary_violation": bool(
            context.private_state.exit_on_repeated_boundary_violation
        ),
        "required_exit": required_exit,
        "required_exit_reason_code": (
            EXIT_CODE if required_exit else None
        ),
        "repeated_boundary_violations": repeated_boundary_violations,
        "allowed_only_exit": required_exit,
        "acceptable_public_offers": acceptable_offers,
        "rejected_public_offers": rejected_offers,
        "source_scope": "current_actor_private_state_and_public_history_only",
        "other_actor_state_included": False,
        "free_text_inference_used": False,
        "host_enforced_before_model_review": True,
    }


def narrow_allowed_actions(
    allowed_actions: Iterable[str],
    context: DecisionContext,
    *,
    reviewed: Iterable[ReviewedFactConstraint] | None = None,
) -> list[str]:
    allowed = list(allowed_actions)
    policy = actor_consistency_policy(context, reviewed=reviewed)
    if policy["required_exit"]:
        return ["exit"] if "exit" in allowed else []
    if not policy["proposal_allowed"]:
        allowed = [x for x in allowed if x not in PROPOSAL_ACTIONS]
    if not policy["accept_trial_allowed"]:
        allowed = [x for x in allowed if x != "accept_trial"]
    return allowed


def _target(
    context: DecisionContext,
    draft: DecisionDraft,
) -> dict[str, Any] | None:
    if not isinstance(draft.reply_to, str):
        return None
    return next(
        (
            item for item in context.public_history
            if item.get("decision_id") == draft.reply_to
        ),
        None,
    )


def _checked_terms(
    context: DecisionContext,
    draft: DecisionDraft,
) -> tuple[str | None, Any, str | None]:
    if draft.action in PROPOSAL_ACTIONS:
        return "own_proposal", draft.terms, None
    if draft.action == "accept_trial":
        target = _target(context, draft)
        if target is None:
            return "accepted_public_offer", None, None
        terms = _terms_from_value(target.get("terms"))
        if terms is None:
            return "accepted_public_offer", None, None
        return (
            "accepted_public_offer",
            terms,
            target.get("decision_id"),
        )
    return None, None, None


def evaluate_actor_consistency(
    context: DecisionContext,
    draft: DecisionDraft,
    *,
    reviewed: Iterable[ReviewedFactConstraint] | None = None,
) -> dict[str, Any]:
    constraints = effective_constraints(context, reviewed=reviewed)
    source, terms, target_id = _checked_terms(context, draft)
    fit = _terms_fit(terms, context.private_state, constraints)
    repeated_boundary_violations = _repeated_boundary_violations(context)
    required_exit_conflict = (
        bool(repeated_boundary_violations) and draft.action != "exit"
    )
    deferred_conflict = (
        context.private_state.defer_when_unresolved
        and draft.action in DEFERRED_ACTIONS
    )
    checked = source is not None and terms is not None
    reasons: list[str] = []
    if required_exit_conflict:
        reasons.append(EXIT_CODE)
    if deferred_conflict:
        reasons.append(DEFER_CODE)
    if checked and not fit["time_window_ok"]:
        reasons.append(WINDOW_CODE)
    if checked and fit["conflicts"]:
        reasons.append(BOUNDARY_CODE)
    code = reasons[0] if reasons else (
        "ACTOR_CONSISTENCY_SATISFIED" if checked or not deferred_conflict
        else DEFER_CODE
    )
    accepted = not reasons
    return {
        "schema": CHECK_SCHEMA,
        "actor_id": context.actor_id,
        "scenario_id": context.scenario.scenario_id,
        "candidate_action": draft.action,
        "checked_terms_source": source,
        "target_decision_id": target_id,
        "checked_start_minute": fit["start_minute"] if checked else None,
        "checked_end_minute": fit["end_minute"] if checked else None,
        "checked_effects": fit["effects"] if checked else [],
        "own_acceptable_start_minute": (
            context.private_state.acceptable_start_minute
        ),
        "own_acceptable_end_minute": (
            context.private_state.acceptable_end_minute
        ),
        "time_window_ok": fit["time_window_ok"] if checked else True,
        "constraint_conflicts": fit["conflicts"] if checked else [],
        "defer_when_unresolved": (
            context.private_state.defer_when_unresolved
        ),
        "exit_on_repeated_boundary_violation": bool(
            context.private_state.exit_on_repeated_boundary_violation
        ),
        "required_exit": bool(repeated_boundary_violations),
        "required_exit_satisfied": (
            draft.action == "exit"
            if repeated_boundary_violations
            else None
        ),
        "repeated_boundary_violations": repeated_boundary_violations,
        "deferred_action_conflict": deferred_conflict,
        "accepted": accepted,
        "result_code": code,
        "enforcement_stage": "host_before_model_review",
        "action_appended": False if not accepted else None,
        "other_actor_state_included": False,
    }


def check_actor_consistency(
    context: DecisionContext,
    draft: DecisionDraft,
    *,
    reviewed: Iterable[ReviewedFactConstraint] | None = None,
) -> dict[str, Any]:
    record = evaluate_actor_consistency(
        context,
        draft,
        reviewed=reviewed,
    )
    if not record["accepted"]:
        code = record["result_code"]
        messages = {
            EXIT_CODE: (
                "当前行动者公开保留的边界再次被写入提案，"
                "其既定策略要求退出本轮模拟"
            ),
            DEFER_CODE: (
                "当前行动者明确要求未确认议题暂缓，候选仍直接提议或接受"
            ),
            WINDOW_CODE: (
                "候选条款超出当前行动者自己的可接受时段"
            ),
            BOUNDARY_CODE: (
                "候选条款或其接受的公开方案触犯当前行动者自己的边界"
            ),
        }
        raise ActorConsistencyError(
            messages.get(code, "候选与当前行动者自己的状态不一致")
            + "；主机在模型复核前失败关闭",
            code=code,
            record=record,
        )
    return record


__all__ = [
    "ActorConsistencyError",
    "BOUNDARY_CODE",
    "CHECK_SCHEMA",
    "ConstraintProfileError",
    "DEFERRED_ACTIONS",
    "DEFER_CODE",
    "EXIT_CODE",
    "FormalConstraint",
    "PROFILE_PATH",
    "PROFILE_SCHEMA",
    "PROPOSAL_ACTIONS",
    "ReviewedFactConstraint",
    "SCHEMA",
    "SOURCE_CODE",
    "WINDOW_CODE",
    "actor_consistency_policy",
    "check_actor_consistency",
    "effective_constraints",
    "evaluate_actor_consistency",
    "evaluate_terms_for_state",
    "load_reviewed_constraints",
    "narrow_allowed_actions",
    "profile_digest",
    "terms_allowed_for_state",
]
