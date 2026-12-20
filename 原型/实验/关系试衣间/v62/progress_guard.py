"""Host-side no-progress rules for bounded synthetic negotiation.

The guard never accepts an offer on an actor's behalf. It only refuses to
append another non-settlement action when:

* the exact substantive terms have already been proposed;
* an offer is already inside every participant's declared acceptable range,
  so the next actor must respond explicitly instead of haggling again;
* two counterproposals have already been recorded for one event;
* one actor answers an unresolved question with another question instead of
  giving a substantive response;
* one actor repeats the same question or both actors exceed the clarification
  limit; or
* an actor repeats the same publicly stated boundary.

Explanatory fields such as reason_code, basis, public summary and reply_to do
not count as substantive progress.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Mapping

from contracts import ActorState, DecisionDraft, RuleTerms, canonical_sha256
from v62.consistency_kernel import terms_allowed_for_state


MAX_RECORDED_COUNTERPROPOSALS = 2
MAX_RECORDED_QUESTIONS = 2
MAX_QUESTIONS_PER_ACTOR = 1
PROPOSAL_ACTIONS = {"propose", "counterpropose"}
EXPLICIT_RESPONSE_ACTIONS = (
    "accept_trial",
    "defer",
    "refuse",
    "hold_boundary",
    "exit",
)


@dataclass(frozen=True)
class ProgressPolicy:
    """Bounded per-event allowances; the whole-case budget is only a backstop."""

    max_counterproposals: int = MAX_RECORDED_COUNTERPROPOSALS
    max_questions: int = MAX_RECORDED_QUESTIONS
    max_questions_per_actor: int = MAX_QUESTIONS_PER_ACTOR

    def __post_init__(self) -> None:
        for name in (
            "max_counterproposals",
            "max_questions",
            "max_questions_per_actor",
        ):
            value = getattr(self, name)
            if type(value) is not int or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if self.max_questions < self.max_questions_per_actor:
            raise ValueError(
                "max_questions cannot be lower than max_questions_per_actor"
            )


def substantive_terms(terms: RuleTerms | Mapping[str, Any] | None) -> dict[str, Any]:
    """Return only the fields that can change what is being agreed."""

    if isinstance(terms, RuleTerms):
        value = terms.to_dict()
    elif isinstance(terms, Mapping):
        value = dict(terms)
    else:
        raise ValueError("proposal terms are required")
    return {
        "topic": value["topic"],
        "resource": value["resource"],
        "start_minute": value["start_minute"],
        "end_minute": value["end_minute"],
        "effects": sorted(value.get("effects") or []),
        "conditions": sorted(value.get("conditions") or []),
        "scope": value["scope"],
    }


def substantive_signature(terms: RuleTerms | Mapping[str, Any] | None) -> str:
    return canonical_sha256(substantive_terms(terms))


def within_acceptable_range(
    terms: RuleTerms | Mapping[str, Any] | None,
    state: ActorState,
) -> bool:
    return terms_allowed_for_state(terms, state)


def mutually_acceptable(
    terms: RuleTerms | Mapping[str, Any] | None,
    states: Mapping[str, ActorState],
    history: list[dict[str, Any]] | None = None,
) -> bool:
    return bool(states) and all(
        terms_allowed_for_state(
            terms,
            state,
            public_history=history or (),
        )
        for state in states.values()
    )


def _normalized_text(value: str | None) -> str:
    return " ".join((value or "").split())


def unanswered_other_question(
    history: list[dict[str, Any]],
    *,
    actor_id: str,
    topic: str,
) -> dict[str, Any] | None:
    """Return the newest still-open question asked by the other actor.

A reply with another ``ask`` is not an answer. The next turn must contain a
substantive action linked to the open question before another question is
allowed on that topic.
    """

    records = [
        item for item in history
        if item.get("topic") == topic
    ]
    for index in range(len(records) - 1, -1, -1):
        question = records[index]
        if (
            question.get("action") != "ask"
            or question.get("actor_id") == actor_id
        ):
            continue
        answered = any(
            later.get("actor_id") != question.get("actor_id")
            and later.get("reply_to") == question.get("decision_id")
            and later.get("action") != "ask"
            for later in records[index + 1:]
        )
        if not answered:
            return question
    return None


def boundary_signature(boundary: Any) -> str:
    value = boundary.to_dict() if hasattr(boundary, "to_dict") else dict(boundary)
    return canonical_sha256({
        "code": value["code"],
        "kind": value["kind"],
        "blocked_effect": value["blocked_effect"],
        "text": _normalized_text(value["text"]),
    })


class ProgressGuard:
    """Decide whether a proposed action would merely prolong an event."""

    def __init__(
        self,
        states: Mapping[str, ActorState],
        *,
        policy: ProgressPolicy | None = None,
        max_counterproposals: int | None = None,
    ) -> None:
        checked = policy or ProgressPolicy()
        if max_counterproposals is not None:
            checked = replace(
                checked,
                max_counterproposals=max_counterproposals,
            )
        self._states = dict(states)
        self._policy = checked

    @property
    def policy(self) -> ProgressPolicy:
        return self._policy

    def required_actions(self, history: list[dict[str, Any]]) -> tuple[str, ...]:
        """Actions that may close the next turn without another proposal."""

        offers = [
            item for item in history
            if item.get("action") in PROPOSAL_ACTIONS
        ]
        if any(
            mutually_acceptable(
                item.get("terms"),
                self._states,
                history,
            )
            for item in offers
        ):
            return EXPLICIT_RESPONSE_ACTIONS
        return ()

    def evaluate(
        self,
        history: list[dict[str, Any]],
        draft: DecisionDraft,
    ) -> dict[str, Any] | None:
        topic_history = [
            item for item in history
            if item.get("topic") == draft.topic
        ]
        offers = [
            item for item in topic_history
            if item.get("action") in PROPOSAL_ACTIONS
        ]
        mutual_offer = next(
            (
                item for item in reversed(offers)
                if mutually_acceptable(
                    item.get("terms"),
                    self._states,
                    topic_history,
                )
            ),
            None,
        )
        if (
            mutual_offer is not None
            and draft.action not in EXPLICIT_RESPONSE_ACTIONS
        ):
            return {
                "rule": "mutual_acceptability_reached_requires_explicit_response",
                "prior_decision_id": mutual_offer["decision_id"],
                "required_actions": list(EXPLICIT_RESPONSE_ACTIONS),
                "attempted_actor_id": draft.actor_id,
                "attempted_action": draft.action,
                "attempted_not_appended": True,
            }

        if draft.action == "ask":
            unanswered = unanswered_other_question(
                topic_history,
                actor_id=draft.actor_id,
                topic=draft.topic,
            )
            if unanswered is not None:
                return {
                    "rule": "question_answered_with_question",
                    "prior_decision_id": unanswered["decision_id"],
                    "prior_question": unanswered.get("question"),
                    "required_behavior": (
                        "answer_or_take_substantive_action_before_new_question"
                    ),
                    "attempted_actor_id": draft.actor_id,
                    "attempted_action": draft.action,
                    "attempted_not_appended": True,
                }
            prior_questions = [
                item for item in topic_history
                if item.get("action") == "ask"
            ]
            if len(prior_questions) >= self._policy.max_questions:
                return {
                    "rule": "question_limit_reached",
                    "prior_decision_id": prior_questions[-1]["decision_id"],
                    "recorded_questions": len(prior_questions),
                    "limit": self._policy.max_questions,
                    "attempted_actor_id": draft.actor_id,
                    "attempted_action": draft.action,
                    "attempted_not_appended": True,
                }
            prior_actor_questions = [
                item for item in topic_history
                if item.get("action") == "ask"
                and item.get("actor_id") == draft.actor_id
            ]
            if len(prior_actor_questions) >= self._policy.max_questions_per_actor:
                return {
                    "rule": "actor_question_limit_reached",
                    "prior_decision_id": prior_actor_questions[-1]["decision_id"],
                    "questions_by_actor": len(prior_actor_questions),
                    "per_actor_limit": self._policy.max_questions_per_actor,
                    "attempted_actor_id": draft.actor_id,
                    "attempted_action": draft.action,
                    "attempted_not_appended": True,
                }
            current_question = _normalized_text(draft.question)
            prior_same = next(
                (
                    item for item in reversed(prior_questions)
                    if _normalized_text(item.get("question")) == current_question
                ),
                None,
            )
            if prior_same is not None:
                return {
                    "rule": "question_repeated",
                    "prior_decision_id": prior_same["decision_id"],
                    "attempted_actor_id": draft.actor_id,
                    "attempted_action": draft.action,
                    "attempted_not_appended": True,
                }
            return None

        if draft.action == "hold_boundary":
            current_boundary = boundary_signature(draft.boundary)
            prior_same = next(
                (
                    item for item in reversed(topic_history)
                    if item.get("action") == "hold_boundary"
                    and item.get("actor_id") == draft.actor_id
                    and boundary_signature(item.get("boundary"))
                    == current_boundary
                ),
                None,
            )
            if prior_same is not None:
                return {
                    "rule": "boundary_already_stated",
                    "prior_decision_id": prior_same["decision_id"],
                    "attempted_actor_id": draft.actor_id,
                    "attempted_action": draft.action,
                    "attempted_not_appended": True,
                }
            return None

        if draft.action != "counterpropose":
            return None
        current_signature = substantive_signature(draft.terms)
        prior_same = next(
            (
                item for item in reversed(offers)
                if substantive_signature(item.get("terms")) == current_signature
            ),
            None,
        )
        if prior_same is not None:
            return {
                "rule": "substantive_terms_repeated",
                "prior_decision_id": prior_same["decision_id"],
                "attempted_actor_id": draft.actor_id,
                "attempted_action": draft.action,
                "attempted_not_appended": True,
            }

        recorded_counters = [
            item for item in topic_history
            if item.get("action") == "counterpropose"
        ]
        if len(recorded_counters) >= self._policy.max_counterproposals:
            return {
                "rule": "counterproposal_limit_reached",
                "prior_decision_id": recorded_counters[-1]["decision_id"],
                "recorded_counterproposals": len(recorded_counters),
                "limit": self._policy.max_counterproposals,
                "attempted_actor_id": draft.actor_id,
                "attempted_action": draft.action,
                "attempted_not_appended": True,
            }
        return None


__all__ = [
    "EXPLICIT_RESPONSE_ACTIONS",
    "MAX_RECORDED_COUNTERPROPOSALS",
    "MAX_RECORDED_QUESTIONS",
    "MAX_QUESTIONS_PER_ACTOR",
    "ProgressPolicy",
    "ProgressGuard",
    "boundary_signature",
    "mutually_acceptable",
    "substantive_signature",
    "substantive_terms",
    "unanswered_other_question",
    "within_acceptable_range",
]
