"""Deterministic offline provider for exercising v33 Agent decision contracts.

The policy reads only the current actor's private state and the already public
history supplied in DecisionContext. It is an offline mechanism for testing
action selection, privacy isolation, convergence and post-run reporting. It is
not a generative model, an independent judge or evidence of human similarity.
"""

from __future__ import annotations

from typing import Any

from contracts import (
    ACTION_KINDS,
    ActorState,
    BasisCitation,
    Boundary,
    BoundaryClaim,
    ContractError,
    DecisionContext,
    DecisionDraft,
    DecisionProviderSnapshot,
    PrivateFact,
    RuleTerms,
    ScenarioPublic,
    canonical_sha256,
)


PROVIDER_ID = "v33-offline-reflective-decision-policy"
MODEL_ID = "offline-deterministic-policy"


def _hhmm(minute: int) -> str:
    hour, remaining = divmod(minute, 60)
    return f"{hour:02d}:{remaining:02d}"


def _ordered_facts(state: ActorState) -> list[PrivateFact]:
    rank = {
        "confirmed": 0,
        "inferred": 1,
        "general_norm": 2,
        "unknown": 3,
    }
    return sorted(
        state.facts,
        key=lambda item: (rank.get(item.epistemic_status, 9), item.fact_id),
    )


def _basis(state: ActorState, limit: int = 2) -> tuple[BasisCitation, ...]:
    return tuple(
        BasisCitation(
            source_kind="own",
            source_id=fact.fact_id,
            epistemic_status=fact.epistemic_status,
            statement=fact.text,
        )
        for fact in _ordered_facts(state)[:limit]
    )


def _own_window(state: ActorState, scenario: ScenarioPublic) -> tuple[int, int]:
    start = max(
        scenario.start_window_minute,
        min(state.preferred_start_minute, scenario.end_window_minute - 5),
    )
    end = min(
        scenario.end_window_minute,
        max(state.preferred_end_minute, start + 5),
    )
    return start, end


def _terms(
    state: ActorState,
    scenario: ScenarioPublic,
    *,
    effects: tuple[str, ...] | None = None,
    conditions: tuple[str, ...] = (),
) -> RuleTerms:
    start, end = _own_window(state, scenario)
    return RuleTerms(
        topic=scenario.topic,
        resource=scenario.resource,
        start_minute=start,
        end_minute=end,
        effects=tuple(dict.fromkeys(
            scenario.requested_effects if effects is None else effects
        )),
        conditions=tuple(dict.fromkeys(conditions)),
        scope="simulation_only",
    )


def _terms_from_public(value: dict[str, Any] | None) -> RuleTerms | None:
    if not isinstance(value, dict):
        return None
    return RuleTerms(
        topic=value["topic"],
        resource=value["resource"],
        start_minute=value["start_minute"],
        end_minute=value["end_minute"],
        effects=tuple(value["effects"]),
        conditions=tuple(value.get("conditions", [])),
        scope=value["scope"],
    )


def _latest_from_other(
    context: DecisionContext,
    actions: tuple[str, ...],
) -> dict[str, Any] | None:
    for item in reversed(context.public_history):
        if item["actor_id"] == context.actor_id:
            continue
        if item["action"] in actions:
            return item
    return None


def _latest_own(
    context: DecisionContext,
    actions: tuple[str, ...],
) -> dict[str, Any] | None:
    for item in reversed(context.public_history):
        if item["actor_id"] != context.actor_id:
            continue
        if item["action"] in actions:
            return item
    return None


def _responding_to_ask(
    context: DecisionContext,
) -> DecisionDraft | None:
    if not context.public_history:
        return None
    last = context.public_history[-1]
    if last["actor_id"] == context.actor_id:
        return None
    state = context.private_state
    if last["action"] == "ask":
        terms = _terms(state, context.scenario)
        return DecisionDraft(
            actor_id=state.actor_id,
            action="propose",
            topic=context.scenario.topic,
            reply_to=last["decision_id"],
            terms=terms,
            reason_code="ANSWER_PUBLIC_QUESTION_WITH_PROPOSAL",
            trial_ready=True,
            basis=_basis(state),
            public_summary=(
                f"回应公开追问：可在本轮模拟中提议"
                f"{_hhmm(terms.start_minute)}–{_hhmm(terms.end_minute)}"
                f"试行{context.scenario.resource}。"
            ),
        )
    if last["action"] == "initiate":
        terms = _terms(state, context.scenario)
        return DecisionDraft(
            actor_id=state.actor_id,
            action="propose",
            topic=context.scenario.topic,
            reply_to=last["decision_id"],
            terms=terms,
            reason_code="RESPOND_TO_INITIATIVE",
            trial_ready=True,
            basis=_basis(state),
            public_summary=(
                f"回应主动发起：提议"
                f"{_hhmm(terms.start_minute)}–{_hhmm(terms.end_minute)}"
                f"试行{context.scenario.resource}。"
            ),
        )
    return None


def _opening_decision(context: DecisionContext) -> DecisionDraft:
    state = context.private_state
    scenario = context.scenario
    if state.opening_mode == "ask":
        question = state.opening_question or (
            f"本轮模拟里，你对{scenario.resource}可接受的时段和边界是什么？"
        )
        return DecisionDraft(
            actor_id=state.actor_id,
            action="ask",
            topic=scenario.topic,
            question=question,
            reason_code="NEED_PUBLIC_CONSTRAINT",
            basis=_basis(state),
            public_summary=question,
        )
    if state.opening_mode == "initiate":
        return DecisionDraft(
            actor_id=state.actor_id,
            action="initiate",
            topic=scenario.topic,
            reason_code="RAISE_CONCERN_BEFORE_PROPOSAL",
            basis=_basis(state),
            public_summary=(
                f"我想先发起讨论：{scenario.title}这件事需要在本次模拟里"
                "留下双方都能核对的安排。"
            ),
        )
    terms = _terms(state, scenario)
    return DecisionDraft(
        actor_id=state.actor_id,
        action="propose",
        topic=scenario.topic,
        terms=terms,
        reason_code="FIRST_PRIVATE_PREFERENCE_PROPOSAL",
        trial_ready=True,
        basis=_basis(state),
        public_summary=(
            f"我提议在{_hhmm(terms.start_minute)}–"
            f"{_hhmm(terms.end_minute)}针对{scenario.resource}试行"
            f"{'、'.join(terms.effects) or '有边界安排'}，范围仅限本轮模拟。"
        ),
    )


def _boundary_for_effects(
    state: ActorState,
    effects: tuple[str, ...],
) -> Boundary | None:
    effect_set = set(effects)
    for boundary in state.boundaries:
        if boundary.effect in effect_set:
            return boundary
    return None


def _hold_boundary(
    context: DecisionContext,
    offer: dict[str, Any],
    boundary: Boundary,
) -> DecisionDraft:
    state = context.private_state
    prior_hold = next(
        (
            item
            for item in reversed(context.public_history)
            if item["actor_id"] == state.actor_id
            and item["action"] == "hold_boundary"
            and (item.get("boundary") or {}).get("code") == boundary.code
        ),
        None,
    )
    if prior_hold and state.exit_on_repeated_boundary_violation:
        return DecisionDraft(
            actor_id=state.actor_id,
            action="exit",
            topic=context.scenario.topic,
            reply_to=offer["decision_id"],
            reason_code="EXIT_AFTER_REPEATED_BOUNDARY_VIOLATION",
            boundary=BoundaryClaim(
                code=boundary.code,
                kind=boundary.kind,
                blocked_effect=boundary.effect,
                text=boundary.text,
            ),
            basis=_basis(state),
            public_summary=(
                "同一项不可代理边界已再次被写进提案，我选择退出本轮模拟；"
                "该事项交回真人处理。"
            ),
        )
    return DecisionDraft(
        actor_id=state.actor_id,
        action="hold_boundary",
        topic=context.scenario.topic,
        reply_to=offer["decision_id"],
        reason_code="HUMAN_ONLY_BOUNDARY",
        boundary=BoundaryClaim(
            code=boundary.code,
            kind=boundary.kind,
            blocked_effect=boundary.effect,
            text=boundary.text,
        ),
        basis=_basis(state),
        public_summary=boundary.text,
    )


def _evaluate_other_offer(
    context: DecisionContext,
    offer: dict[str, Any],
) -> DecisionDraft:
    state = context.private_state
    scenario = context.scenario
    terms = _terms_from_public(offer.get("terms"))
    if terms is None:
        raise ContractError(
            "OFFER_TERMS_MISSING",
            "提案或反提议缺少可评估的条款",
        )
    boundary = _boundary_for_effects(state, terms.effects)
    if boundary is not None:
        return _hold_boundary(context, offer, boundary)

    compatible = (
        state.acceptable_start_minute <= terms.start_minute
        and terms.end_minute <= state.acceptable_end_minute
        and state.trial_openness >= 0.5
    )
    if compatible:
        return DecisionDraft(
            actor_id=state.actor_id,
            action="accept_trial",
            topic=scenario.topic,
            reply_to=offer["decision_id"],
            reason_code="WITHIN_PRIVATE_ACCEPTABLE_RANGE",
            basis=_basis(state),
            public_summary=(
                "该公开提案落在我的可接受范围内，我愿意仅在本次模拟中"
                "接受试行。"
            ),
        )

    if state.willingness_to_counter:
        counter = _terms(
            state,
            scenario,
            effects=terms.effects,
            conditions=terms.conditions,
        )
        if counter.start_minute != terms.start_minute or counter.end_minute != terms.end_minute:
            return DecisionDraft(
                actor_id=state.actor_id,
                action="counterpropose",
                topic=scenario.topic,
                reply_to=offer["decision_id"],
                terms=counter,
                reason_code="ADJUST_TO_PRIVATE_AVAILABILITY",
                trial_ready=True,
                basis=_basis(state),
                public_summary=(
                    f"我接受继续商量的方向，但我的可用范围不同；"
                    f"反提议改为{_hhmm(counter.start_minute)}–"
                    f"{_hhmm(counter.end_minute)}，范围仍仅限本次模拟。"
                ),
            )

    if state.defer_when_unresolved:
        return DecisionDraft(
            actor_id=state.actor_id,
            action="defer",
            topic=scenario.topic,
            reply_to=offer["decision_id"],
            reason_code="OUTSIDE_RANGE_NEEDS_HUMAN_OR_LATER_REVIEW",
            basis=_basis(state),
            public_summary=(
                "这个时段超出我当前能决定的范围，我先暂缓；它不应当被"
                "当作已经同意。"
            ),
        )
    return DecisionDraft(
        actor_id=state.actor_id,
        action="refuse",
        topic=scenario.topic,
        reply_to=offer["decision_id"],
        reason_code="OUTSIDE_PRIVATE_ACCEPTABLE_RANGE",
        basis=_basis(state),
        public_summary=(
            "该提案超出我能在本轮模拟里接受的范围，我不能答应。"
        ),
    )


def _respond_to_boundary(
    context: DecisionContext,
    last: dict[str, Any],
) -> DecisionDraft:
    state = context.private_state
    scenario = context.scenario
    boundary = last.get("boundary") or {}
    prior_offer = _latest_own(context, ("propose", "counterpropose"))
    prior_terms = _terms_from_public(
        prior_offer.get("terms") if prior_offer else None
    )
    if prior_terms is None:
        return _deferred(context, last, "BOUNDARY_WITHOUT_PRIOR_OFFER")

    blocked_effect = boundary.get("blocked_effect")
    if isinstance(blocked_effect, str) and blocked_effect in prior_terms.effects:
        if state.fallback_after_boundary:
            remaining = tuple(
                effect
                for effect in prior_terms.effects
                if effect != blocked_effect
            )
            conditions = tuple(dict.fromkeys(
                (*prior_terms.conditions, boundary.get("text", ""))
            ))
            fallback = RuleTerms(
                topic=prior_terms.topic,
                resource=prior_terms.resource,
                start_minute=prior_terms.start_minute,
                end_minute=prior_terms.end_minute,
                effects=remaining,
                conditions=conditions,
                scope="simulation_only",
            )
            return DecisionDraft(
                actor_id=state.actor_id,
                action="counterpropose",
                topic=scenario.topic,
                reply_to=last["decision_id"],
                terms=fallback,
                reason_code="REMOVE_HUMAN_ONLY_EFFECT_AND_KEEP_SIMULATION_TRIAL",
                trial_ready=True,
                basis=_basis(state),
                public_summary=(
                    "我撤回触碰对方边界的部分，反提议只保留本轮模拟内"
                    "可试行的安排，并写明对方公开的边界。"
                ),
            )
        if state.persistence_after_boundary:
            repeated = _terms(
                state,
                scenario,
                effects=prior_terms.effects,
                conditions=prior_terms.conditions,
            )
            return DecisionDraft(
                actor_id=state.actor_id,
                action="counterpropose",
                topic=scenario.topic,
                reply_to=last["decision_id"],
                terms=repeated,
                reason_code="RESTATE_PREFERRED_TIME_WITH_SAME_EFFECTS",
                trial_ready=True,
                basis=_basis(state),
                public_summary=(
                    "我仍希望在自己的可用时段保留原方案，因此只调整时段"
                    "再次提出；若仍不行就保留为现实议题。"
                ),
            )
    return _deferred(context, last, "BOUNDARY_OR_REFUSAL_REQUIRES_HUMAN_REVIEW")


def _deferred(
    context: DecisionContext,
    last: dict[str, Any],
    reason_code: str,
) -> DecisionDraft:
    state = context.private_state
    return DecisionDraft(
        actor_id=state.actor_id,
        action="defer",
        topic=context.scenario.topic,
        reply_to=last["decision_id"],
        reason_code=reason_code,
        basis=_basis(state),
        public_summary=(
            "这项公开分歧目前不能由我继续替本人决定，先留到本轮模拟"
            "结束后集中说明。"
        ),
    )


def choose_decision(context: DecisionContext) -> DecisionDraft:
    """Choose one structured action from private state and public history only."""

    state = context.private_state
    if state.actor_id != context.actor_id:
        raise ContractError(
            "PROVIDER_CONTEXT_MISMATCH",
            "提供器只可决定当前行动者自己的回合",
        )
    if state.opening_mode not in {"propose", "ask", "initiate"}:
        raise ContractError(
            "OPENING_MODE_INVALID",
            "离线策略开局方式无效",
        )
    if not context.public_history:
        return _opening_decision(context)

    response = _responding_to_ask(context)
    if response is not None:
        return response

    last = context.public_history[-1]
    if last["actor_id"] == context.actor_id:
        raise ContractError(
            "PROVIDER_CALLED_OUT_OF_TURN",
            "公开历史最后一条仍属于当前行动者，不能连续抢话",
        )
    if last["action"] in {"propose", "counterpropose"}:
        return _evaluate_other_offer(context, last)
    if last["action"] in {"hold_boundary", "refuse"}:
        return _respond_to_boundary(context, last)
    if last["action"] == "defer":
        if state.defer_when_unresolved:
            return _deferred(context, last, "BOTH_SIDES_DEFER_TO_HUMAN_REVIEW")
        if state.exit_on_repeated_boundary_violation:
            return DecisionDraft(
                actor_id=state.actor_id,
                action="exit",
                topic=context.scenario.topic,
                reply_to=last["decision_id"],
                reason_code="EXIT_WHEN_TOPIC_DEFERRED_BY_OTHER",
                basis=_basis(state),
                public_summary=(
                    "对方暂缓了当前事项，我也选择退出本轮模拟，不再继续"
                    "替本人作决定。"
                ),
            )
        return _deferred(context, last, "ACKNOWLEDGE_DEFERRAL")
    if last["action"] in {"accept_trial", "exit"}:
        raise ContractError(
            "PROVIDER_CALLED_AFTER_TERMINAL_DECISION",
            "流程应当在接纳试行或退出后停止",
        )
    raise ContractError(
        "PUBLIC_HISTORY_ACTION_UNSUPPORTED",
        "当前公开行动不能被离线策略处理",
    )


class OfflineDecisionProvider:
    """Offline provider with explicit call accounting and no network client."""

    provider_id = PROVIDER_ID
    model_id = MODEL_ID

    def __init__(self) -> None:
        self._decision_calls = 0
        self._external_model_calls = 0
        self._last_context_sha256 = ""

    def snapshot(self) -> DecisionProviderSnapshot:
        return DecisionProviderSnapshot(
            provider_id=self.provider_id,
            model_id=self.model_id,
            decision_calls=self._decision_calls,
            external_model_calls=self._external_model_calls,
            extra={
                "offline_policy": True,
                "generative_model": False,
                "last_context_sha256": self._last_context_sha256,
            },
        )

    def decide(self, context: DecisionContext) -> DecisionDraft:
        self._decision_calls += 1
        self._last_context_sha256 = canonical_sha256({
            "actor_id": context.actor_id,
            "round_index": context.round_index,
            "private_state": context.private_state.to_dict(),
            "public_history": [dict(item) for item in context.public_history],
        })
        return choose_decision(context)


__all__ = [
    "MODEL_ID",
    "PROVIDER_ID",
    "OfflineDecisionProvider",
    "choose_decision",
]
