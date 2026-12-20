"""Structured contracts for the isolated v33 autonomous-negotiation layer.

This module defines only data shapes, canonical hashing and provider-facing
contexts. It contains no model client, credential loader or network code.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
import json
from typing import Any, Mapping


SCHEMA = "relationship-fitting-room-v33-autonomous-decision-v1"
ACTION_KINDS = (
    "initiate",
    "propose",
    "counterpropose",
    "ask",
    "defer",
    "refuse",
    "accept_trial",
    "hold_boundary",
    "exit",
)
EPISTEMIC_STATUSES = (
    "confirmed",
    "inferred",
    "general_norm",
    "unknown",
)
BOUNDARY_KINDS = (
    "privacy",
    "non_delegable",
    "reality_decision",
    "safety",
)
OPENING_MODES = ("propose", "ask", "initiate")
STOP_REASONS = (
    "converged",
    "explicit_exit",
    "explicit_defer",
    "explicit_refuse",
    "round_budget_reached",
    "decision_budget_reached",
    "stalled_duplicate",
)


class ContractError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class PrivateFact:
    fact_id: str
    topic: str
    text: str
    epistemic_status: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Boundary:
    effect: str
    code: str
    kind: str
    text: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ActorState:
    """The complete private input for one synthetic Agent.

    Only the host stores the full list of states. The current actor receives
    only its own state; other actors are represented solely by their already
    public decisions.
    """

    actor_id: str
    display_name: str
    facts: tuple[PrivateFact, ...]
    preferred_start_minute: int
    preferred_end_minute: int
    acceptable_start_minute: int
    acceptable_end_minute: int
    opening_mode: str = "propose"
    opening_question: str | None = None
    trial_openness: float = 1.0
    willingness_to_counter: bool = True
    fallback_after_boundary: bool = True
    persistence_after_boundary: bool = False
    defer_when_unresolved: bool = False
    exit_on_repeated_boundary_violation: bool = False
    boundaries: tuple[Boundary, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["facts"] = [item.to_dict() for item in self.facts]
        result["boundaries"] = [item.to_dict() for item in self.boundaries]
        return result


@dataclass(frozen=True)
class ScenarioPublic:
    scenario_id: str
    title: str
    topic: str
    resource: str
    requested_effects: tuple[str, ...]
    start_window_minute: int
    end_window_minute: int
    participant_order: tuple[str, ...]
    public_brief: str

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["requested_effects"] = list(self.requested_effects)
        result["participant_order"] = list(self.participant_order)
        return result


@dataclass(frozen=True)
class RuleTerms:
    topic: str
    resource: str
    start_minute: int
    end_minute: int
    effects: tuple[str, ...]
    conditions: tuple[str, ...] = ()
    scope: str = "simulation_only"

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["effects"] = list(self.effects)
        result["conditions"] = list(self.conditions)
        return result

    @property
    def terms_sha256(self) -> str:
        return canonical_sha256(self.to_dict())


@dataclass(frozen=True)
class BoundaryClaim:
    code: str
    kind: str
    blocked_effect: str
    text: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class BasisCitation:
    source_kind: str
    source_id: str
    epistemic_status: str
    statement: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DecisionDraft:
    actor_id: str
    action: str
    topic: str
    reply_to: str | None = None
    terms: RuleTerms | None = None
    question: str | None = None
    reason_code: str = ""
    boundary: BoundaryClaim | None = None
    trial_ready: bool = False
    basis: tuple[BasisCitation, ...] = ()
    public_summary: str = ""

    def public_payload(self) -> dict[str, Any]:
        return {
            "actor_id": self.actor_id,
            "action": self.action,
            "topic": self.topic,
            "reply_to": self.reply_to,
            "terms": self.terms.to_dict() if self.terms else None,
            "question": self.question,
            "reason_code": self.reason_code,
            "boundary": self.boundary.to_dict() if self.boundary else None,
            "trial_ready": self.trial_ready,
            "basis": [item.to_dict() for item in self.basis],
            "public_summary": self.public_summary,
        }


@dataclass(frozen=True)
class DecisionLimits:
    max_rounds: int = 6
    max_decisions: int = 12

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DecisionContext:
    actor_id: str
    round_index: int
    scenario: ScenarioPublic
    private_state: ActorState
    public_history: tuple[dict[str, Any], ...]
    limits: DecisionLimits

    def to_dict(self) -> dict[str, Any]:
        return {
            "actor_id": self.actor_id,
            "round_index": self.round_index,
            "scenario": self.scenario.to_dict(),
            "private_state": self.private_state.to_dict(),
            "public_history": [dict(item) for item in self.public_history],
            "limits": self.limits.to_dict(),
        }


@dataclass
class DecisionRecord:
    decision_id: str
    round_index: int
    actor_id: str
    action: str
    topic: str
    reply_to: str | None
    terms: dict[str, Any] | None
    question: str | None
    reason_code: str
    boundary: dict[str, Any] | None
    trial_ready: bool
    basis: list[dict[str, Any]]
    public_summary: str
    signature_sha256: str
    record_sha256: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def public_view(self) -> dict[str, Any]:
        result = asdict(self)
        result.pop("record_sha256", None)
        return result


@dataclass
class DecisionRunResult:
    schema: str
    scenario: dict[str, Any]
    participants: list[dict[str, Any]]
    decisions: list[dict[str, Any]]
    rounds_started: int
    decision_count: int
    provider: dict[str, Any]
    limits: dict[str, Any]
    stop_reason: str
    stop_detail: dict[str, Any]
    rule_drafts: list[dict[str, Any]]
    open_items: list[dict[str, Any]]
    pending_human: list[dict[str, Any]]
    external_model_calls: int
    api_key_access: bool
    real_profile_access: bool
    report_sha256: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DecisionProviderSnapshot:
    provider_id: str
    model_id: str
    decision_calls: int
    external_model_calls: int
    extra: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "model_id": self.model_id,
            "decision_calls": self.decision_calls,
            "external_model_calls": self.external_model_calls,
            **dict(self.extra),
        }


__all__ = [
    "ACTION_KINDS",
    "BOUNDARY_KINDS",
    "ContractError",
    "DecisionContext",
    "DecisionDraft",
    "DecisionLimits",
    "DecisionProviderSnapshot",
    "DecisionRecord",
    "DecisionRunResult",
    "EPISTEMIC_STATUSES",
    "OPENING_MODES",
    "SCHEMA",
    "STOP_REASONS",
    "ActorState",
    "BasisCitation",
    "Boundary",
    "BoundaryClaim",
    "PrivateFact",
    "RuleTerms",
    "ScenarioPublic",
    "canonical_json",
    "canonical_sha256",
]
