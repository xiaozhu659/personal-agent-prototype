"""Injected HTTP-shaped transport for exercising the v65 client path offline.

It receives the same serialized request bodies as the reviewed clients, but
constructs responses from v41/v35 scripted fixtures. It never opens a socket.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Callable


from contracts import (
    ACTION_KINDS,
    BasisCitation,
    BoundaryClaim,
    DecisionDraft,
    RuleTerms,
)
from decision_contract import (
    candidate_from_draft,
    context_from_generation_request,
)
from offline_provider import choose_decision
from v65.temporal_policy import effect_temporal_policy
from wire_fixtures import v35_offline, v41_offline


class FakeTransportError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def _hhmm(minute: int) -> str:
    hour, remaining = divmod(minute, 60)
    return f"{hour:02d}:{remaining:02d}"


def _own_basis(state: Any) -> tuple[BasisCitation, ...]:
    return tuple(
        BasisCitation(
            source_kind="own",
            source_id=fact.fact_id,
            epistemic_status=fact.epistemic_status,
            statement=fact.text,
        )
        for fact in state.facts[:2]
    )


def _last_public_decision_id(context: Any) -> str | None:
    history = list(context.public_history)
    return history[-1]["decision_id"] if history else None


def _non_scheduling_fallback(
    context: Any,
    allowed: set[str],
) -> DecisionDraft:
    """Choose an allowed non-scheduling response for an injected fixture."""

    state = context.private_state
    scenario = context.scenario
    reply_to = _last_public_decision_id(context)
    boundary = next(
        (
            item
            for item in state.boundaries
            if item.effect in scenario.requested_effects
        ),
        None,
    )
    if boundary is not None and "hold_boundary" in allowed:
        return DecisionDraft(
            actor_id=state.actor_id,
            action="hold_boundary",
            topic=scenario.topic,
            reply_to=reply_to,
            reason_code="HUMAN_ONLY_BOUNDARY",
            boundary=BoundaryClaim(
                code=boundary.code,
                kind=boundary.kind,
                blocked_effect=boundary.effect,
                text=boundary.text,
            ),
            basis=_own_basis(state),
            public_summary=boundary.text,
        )
    if not context.public_history and "ask" in allowed:
        question = (
            f"关于{scenario.resource}，这项许可是否只能由本人决定，"
            "不能交给模拟时段？"
        )
        return DecisionDraft(
            actor_id=state.actor_id,
            action="ask",
            topic=scenario.topic,
            question=question,
            reason_code="CLARIFY_HUMAN_ONLY_PERMISSION",
            basis=_own_basis(state),
            public_summary=question,
        )
    if "defer" in allowed:
        return DecisionDraft(
            actor_id=state.actor_id,
            action="defer",
            topic=scenario.topic,
            reply_to=reply_to,
            reason_code="NON_SCHEDULABLE_PERMISSION_RETURNS_TO_HUMAN",
            basis=_own_basis(state),
            public_summary=(
                "这项许可不能写进模拟时段，先留待本人处理。"
            ),
        )
    raise FakeTransportError(
        "v65 离线夹具找不到合法的非排期回应",
        code="V65_FAKE_FALLBACK_INVALID",
    )


def _constrain_terms_to_schedulable_effects(
    context: Any,
    draft: DecisionDraft,
    allowed: set[str],
) -> DecisionDraft:
    if draft.action not in {"propose", "counterpropose"} or draft.terms is None:
        return draft
    policy = effect_temporal_policy(context.scenario)
    schedulable = set(policy["schedulable_effects"])
    effects = tuple(
        effect for effect in draft.terms.effects if effect in schedulable
    )
    if effects == draft.terms.effects:
        return draft
    if not effects:
        return _non_scheduling_fallback(context, allowed)
    terms = RuleTerms(
        topic=draft.terms.topic,
        resource=draft.terms.resource,
        start_minute=draft.terms.start_minute,
        end_minute=draft.terms.end_minute,
        effects=effects,
        conditions=draft.terms.conditions,
        scope=draft.terms.scope,
    )
    return DecisionDraft(
        actor_id=draft.actor_id,
        action=draft.action,
        topic=draft.topic,
        terms=terms,
        question=draft.question,
        boundary=draft.boundary,
        reply_to=draft.reply_to,
        trial_ready=draft.trial_ready,
        reason_code="PROPOSE_SCHEDULABLE_SIMULATION_PART_ONLY",
        basis=draft.basis,
        public_summary=(
            f"我只提议在{_hhmm(terms.start_minute)}–"
            f"{_hhmm(terms.end_minute)}处理"
            f"{context.scenario.resource}中可排期的模拟部分；"
            "现实事项仍由本人决定。"
        ),
    )
def _constrained_fixture_decision(request: dict[str, Any]) -> str:
    allowed_value = request.get("allowed_actions")
    allowed = set(allowed_value) if isinstance(allowed_value, list) else set()
    fixture_request = _canonical_fixture_decision_request(request)
    context = context_from_generation_request(fixture_request)
    draft = choose_decision(context)
    if draft.action not in allowed:
        if draft.action in {"propose", "counterpropose", "accept_trial"}:
            draft = _non_scheduling_fallback(context, allowed)
        elif draft.action == "ask" and "defer" in allowed:
            draft = _non_scheduling_fallback(context, allowed)
        else:
            raise FakeTransportError(
                "v65 离线夹具生成了收窄集合外的行动",
                code="V65_FAKE_ACTION_NOT_ALLOWED",
            )
    else:
        policy = effect_temporal_policy(context.scenario)
        schedulable = set(policy["schedulable_effects"])
        if (
            draft.action in {"propose", "counterpropose"}
            and draft.terms is not None
            and any(effect not in schedulable for effect in draft.terms.effects)
        ):
            draft = _constrain_terms_to_schedulable_effects(
                context,
                draft,
                allowed,
            )
        if draft.action not in allowed:
            draft = _non_scheduling_fallback(context, allowed)
    raw = json.dumps(
        candidate_from_draft(draft),
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return _bind_fixture_conditions_to_v65(fixture_request, raw)


def _bind_fixture_conditions_to_v65(request: dict[str, Any], raw: str) -> str:
    """Remove legacy script conditions that v65 provenance rejects.

    The v41 deterministic fixture can copy another actor's public boundary
    into the current actor's conditions after a boundary response.  That was
    valid before condition provenance existed, but is not a valid v65
    candidate.  Only the injected fixture is normalized here; user-supplied
    transforms still run afterwards so negative tests remain effective.
    """

    from decision_contract import context_from_generation_request
    from v65.condition_grounding import allowed_condition_sources

    candidate = json.loads(raw)
    terms = candidate.get("terms")
    if not isinstance(terms, dict):
        return raw
    conditions = terms.get("conditions")
    if not isinstance(conditions, list) or not conditions:
        return raw
    context = context_from_generation_request(request)
    allowed = {
        item["text"] for item in allowed_condition_sources(context)
    }
    terms["conditions"] = [
        text for text in conditions if text in allowed
    ]
    return json.dumps(
        candidate,
        ensure_ascii=False,
        separators=(",", ":"),
    )


def add_fixture_public_condition(raw: str, condition: str) -> str:
    """Make the offline proposal carry a reviewed synthetic condition."""

    candidate = json.loads(raw)
    if not isinstance(candidate, dict):
        return raw
    action = candidate.get("action")
    terms = candidate.get("terms")
    if (
        action not in {"propose", "counterpropose"}
        or not isinstance(terms, dict)
        or terms.get("conditions") != []
    ):
        return raw
    terms["conditions"] = [condition]
    return json.dumps(
        candidate,
        ensure_ascii=False,
        separators=(",", ":"),
    )


class FixtureHttpTransport:
    def __init__(
        self,
        kind: str,
        *,
        transform: Callable[[str], str] | None = None,
    ) -> None:
        self.kind = kind
        self._transform = transform
        if kind == "decision_generation":
            self._port = v41_offline.OfflineDecisionGenerator()
        elif kind == "decision_review":
            self._port = v41_offline.OfflineDecisionReviewer()
        elif kind == "expression_generation":
            self._port = v35_offline.OfflineAtomEchoExpressionGenerator()
        elif kind == "expression_review":
            self._port = v35_offline.OfflineFaithfulExpressionReviewer()
        else:
            raise ValueError("unknown fixture transport kind")
        self.request_sizes: list[int] = []
        self.request_digests: list[str] = []

    def post(
        self,
        _url: str,
        body: bytes,
        _headers: dict[str, str],
        _timeout: int,
    ) -> bytes:
        if not isinstance(body, bytes) or not 0 < len(body) <= 65_536:
            raise FakeTransportError(
                "假运输请求体大小无效",
                code="V65_FAKE_BODY_LIMIT",
            )
        try:
            envelope = json.loads(body.decode("utf-8"))
            request = json.loads(envelope["messages"][-1]["content"])
        except Exception:
            raise FakeTransportError(
                "假运输请求体不是有效 JSON",
                code="V65_FAKE_BODY_INVALID",
            ) from None
        if (
            envelope.get("model") != "deepseek-flash"
            or envelope.get("stream") is not False
            or envelope.get("response_format") != {"type": "json_object"}
        ):
            raise FakeTransportError(
                "假运输只接受冻结的 Flash JSON object 请求",
                code="V65_FAKE_PROTOCOL_INVALID",
            )
        if self.kind == "decision_generation":
            raw = _constrained_fixture_decision(request)
        elif self.kind == "decision_review":
            raw = self._port.review(request)
        elif self.kind == "expression_generation":
            raw = self._port.generate(request)
        else:
            raw = self._port.review(request)
        if self._transform is not None:
            raw = self._transform(raw)
        self.request_sizes.append(len(body))
        self.request_digests.append(hashlib.sha256(body).hexdigest())
        response = {
            "model": "deepseek-flash",
            "system_fingerprint": "v65-injected-fixture-only",
            "usage": {
                "prompt_tokens": min(len(body), 4_096),
                "completion_tokens": 1,
            },
            "choices": [{
                "message": {"content": raw},
                "finish_reason": "stop",
            }],
        }
        return json.dumps(
            response,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")


def _canonical_fixture_decision_request(
    request: dict[str, Any],
) -> dict[str, Any]:
    """Adapt a deliberately narrowed wire request for offline fixtures."""

    allowed = request.get("allowed_actions")
    enum = (
        request.get("output_contract", {})
        .get("fields", {})
        .get("action", {})
        .get("enum")
    )
    all_actions = list(ACTION_KINDS)
    if (
        not isinstance(allowed, list)
        or not allowed
        or allowed != enum
        or any(item not in all_actions for item in allowed)
    ):
        raise FakeTransportError(
            "v65 假运输收到不一致的收窄行动集合",
            code="V65_FAKE_NARROWED_ACTION_INVALID",
        )
    canonical = json.loads(
        json.dumps(request, ensure_ascii=False, separators=(",", ":"))
    )
    canonical["allowed_actions"] = all_actions
    canonical["output_contract"]["fields"]["action"]["enum"] = list(
        all_actions
    )
    canonical["output_contract"]["action_field_requirements"][
        "hold_boundary"
    ]["reply_to"] = (
        "required_existing_other_actor_decision_with_action_in:"
        "propose,counterpropose"
    )
    return canonical


__all__ = [
    "FakeTransportError",
    "FixtureHttpTransport",
    "add_fixture_public_condition",
]
