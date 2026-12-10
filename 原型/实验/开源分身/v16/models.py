"""Typed contracts shared by the isolated v16 support pipeline."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
OPEN_AGENT = HERE.parent
V8 = OPEN_AGENT / "v8"
V9 = OPEN_AGENT / "v9"
V10 = OPEN_AGENT / "v10"
PROTOTYPE = HERE.parents[2]
for path in (PROTOTYPE, V8, V9, V10):
    sys.path.insert(0, str(path))

from evidence_models import EvidenceSpan, GroundedFact
from structured_models import AtomicMemoryRecord, ScenarioFact
from time_window import TimeWindowSpec


SUPPORTED = "SUPPORTED"
CONTRADICTED = "CONTRADICTED"
INSUFFICIENT = "INSUFFICIENT"
SUPPORT_STATUSES = frozenset({SUPPORTED, CONTRADICTED, INSUFFICIENT})

VERIFIER_ACCEPTED = "accepted"
VERIFIER_REJECTED = "rejected"
VERIFIER_UNAVAILABLE = "unavailable"
VERIFIER_STATUSES = frozenset(
    {VERIFIER_ACCEPTED, VERIFIER_REJECTED, VERIFIER_UNAVAILABLE}
)


def _parse_timestamp(value: str | None, *, field_name: str) -> datetime | None:
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be ISO-8601 text or null")
    normalized = value.strip()
    if not normalized:
        return None
    try:
        return datetime.fromisoformat(normalized.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError(f"{field_name} must be ISO-8601 text") from error


@dataclass(frozen=True)
class TemporalValidity:
    """Graphiti-style transaction and semantic validity fields.

    ``expired_at`` is when the memory system retired the record.  ``invalid_at``
    is when the real-world proposition stopped being valid.  Both are hard
    upper bounds; ``valid_at`` is an inclusive lower bound.
    """

    valid_at: str | None = None
    invalid_at: str | None = None
    expired_at: str | None = None
    reference_time: str | None = None

    def __post_init__(self) -> None:
        for field_name in ("valid_at", "invalid_at", "expired_at", "reference_time"):
            _parse_timestamp(getattr(self, field_name), field_name=field_name)
        start = _parse_timestamp(self.valid_at, field_name="valid_at")
        end_values = tuple(
            value
            for value in (
                _parse_timestamp(self.invalid_at, field_name="invalid_at"),
                _parse_timestamp(self.expired_at, field_name="expired_at"),
            )
            if value is not None
        )
        if start is not None and any(
            not _timestamps_comparable(start, end) or end < start
            for end in end_values
        ):
            raise ValueError("temporal validity interval is invalid")

    @classmethod
    def from_mapping(cls, row: object) -> "TemporalValidity":
        if row in (None, ""):
            return cls()
        if not isinstance(row, Mapping):
            raise ValueError("temporal validity must be an object")
        allowed = {"valid_at", "invalid_at", "expired_at", "reference_time"}
        if set(row) - allowed:
            raise ValueError("temporal validity contains unsupported fields")
        return cls(
            valid_at=row.get("valid_at"),
            invalid_at=row.get("invalid_at"),
            expired_at=row.get("expired_at"),
            reference_time=row.get("reference_time"),
        )

    @property
    def has_bounds(self) -> bool:
        return any((self.valid_at, self.invalid_at, self.expired_at))

    def is_active_at(self, reference_time: str | None = None) -> bool | None:
        """Return active state, or ``None`` when comparison is impossible."""
        if not self.has_bounds:
            return True
        raw_reference = reference_time if reference_time is not None else self.reference_time
        try:
            reference = _parse_timestamp(raw_reference, field_name="reference_time")
            start = _parse_timestamp(self.valid_at, field_name="valid_at")
            invalid = _parse_timestamp(self.invalid_at, field_name="invalid_at")
            expired = _parse_timestamp(self.expired_at, field_name="expired_at")
        except ValueError:
            return None
        if reference is None:
            return None
        comparisons = (start, invalid, expired)
        if any(
            value is not None and not _timestamps_comparable(reference, value)
            for value in comparisons
        ):
            return None
        if start is not None and reference < start:
            return False
        if invalid is not None and reference >= invalid:
            return False
        if expired is not None and reference >= expired:
            return False
        return True

    def as_dict(self) -> dict[str, str | None]:
        return {
            "valid_at": self.valid_at,
            "invalid_at": self.invalid_at,
            "expired_at": self.expired_at,
            "reference_time": self.reference_time,
        }


def _timestamps_comparable(left: datetime, right: datetime) -> bool:
    return (left.tzinfo is None) == (right.tzinfo is None)


@dataclass(frozen=True)
class ProfileClaim:
    """One atomic profile proposition plus its validity metadata."""

    claim_id: str
    text: str
    record: AtomicMemoryRecord
    validity: TemporalValidity = field(default_factory=TemporalValidity)
    time_window: TimeWindowSpec | None = None

    def __post_init__(self) -> None:
        if not self.claim_id.strip():
            raise ValueError("profile claim ID is required")
        if self.claim_id != self.record.id:
            raise ValueError("profile claim ID must match its atomic record")
        if not self.text.strip():
            raise ValueError("profile claim text is required")
        if self.text != self.record.claim:
            raise ValueError("profile claim text must match its atomic record")
        if self.time_window is not None and not isinstance(
            self.time_window,
            TimeWindowSpec,
        ):
            raise ValueError("profile claim time_window must be a TimeWindowSpec")

    @classmethod
    def from_record(
        cls,
        record: AtomicMemoryRecord,
        *,
        validity: TemporalValidity | None = None,
        time_window: TimeWindowSpec | None = None,
    ) -> "ProfileClaim":
        return cls(
            claim_id=record.id,
            text=record.claim,
            record=record,
            validity=validity or TemporalValidity(),
            time_window=time_window,
        )

    @property
    def normalized_claim(self) -> str:
        if self.record.condition:
            return f"{self.text}；适用条件：{self.record.condition}"
        return self.text

    @property
    def requires_explicit_time(self) -> bool:
        return any(
            clause.weekday is not None
            or clause.clock_after is not None
            or clause.clock_before is not None
            for clause in self.record.condition_spec.all_of
        )


@dataclass(frozen=True)
class Diagnostic:
    """A stable, auditable pipeline issue."""

    code: str
    stage: str
    message: str
    details: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.code.strip() or not self.stage.strip():
            raise ValueError("diagnostic code and stage are required")

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "stage": self.stage,
            "message": self.message,
            "details": dict(self.details),
        }


@dataclass(frozen=True)
class PrimaryExtractionResult:
    """Primary model candidates with independently validated exact spans."""

    candidates: tuple[GroundedFact, ...] = ()
    finish_reason: str = "stop"
    truncated: bool = False
    error_code: str = ""
    diagnostics: tuple[Diagnostic, ...] = ()

    def __post_init__(self) -> None:
        if self.finish_reason != "stop" and not self.truncated:
            object.__setattr__(self, "truncated", True)


@dataclass(frozen=True)
class LifecycleAuditRow:
    """One independently audited state/event interpretation.

    The row is attached to an evidence ID by the adapter that owns the model
    output. It lets the consistency gate distinguish a legitimate lifecycle
    transition from an arbitrary status rewrite.
    """

    evidence_id: str = ""
    template_index: int | None = None
    observed: bool = True
    proposition_type: str | None = None
    state_operand: str | None = None
    state_assertion: str | None = None
    event_phase: str | None = None
    target_state_holds: bool | None = None
    event_occurred: bool | None = None
    active_now: bool | None = None

    def __post_init__(self) -> None:
        if self.evidence_id and not self.evidence_id.strip():
            raise ValueError("lifecycle audit evidence_id must be non-empty")
        if self.template_index is not None and (
            type(self.template_index) is not int or self.template_index < 0
        ):
            raise ValueError("lifecycle template_index must be non-negative")
        if type(self.observed) is not bool:
            raise ValueError("lifecycle observed must be boolean")
        if not self.observed:
            if any(
                value is not None
                for value in (
                    self.proposition_type,
                    self.state_operand,
                    self.state_assertion,
                    self.event_phase,
                    self.target_state_holds,
                    self.event_occurred,
                    self.active_now,
                )
            ):
                raise ValueError(
                    "unobserved lifecycle audit row must contain no semantics"
                )
            return
        if self.proposition_type not in {"state", "event"}:
            raise ValueError(
                "observed lifecycle audit requires state or event proposition"
            )
        if self.proposition_type == "state":
            if self.event_phase is not None:
                raise ValueError("state lifecycle audit cannot have event_phase")
            if self.state_operand not in {"target", "complement"}:
                raise ValueError("state lifecycle audit requires state_operand")
            if self.state_assertion not in {"asserted", "denied"}:
                raise ValueError("state lifecycle audit requires state_assertion")
        else:
            if self.state_operand is not None or self.state_assertion is not None:
                raise ValueError("event lifecycle audit cannot have state fields")
            if self.event_phase not in {
                "ongoing",
                "completed",
                "habitual",
                "prospective",
                "prospective_negative",
                "absent",
            }:
                raise ValueError("event lifecycle audit requires a valid phase")

    @classmethod
    def from_mapping(
        cls,
        row: object,
        *,
        evidence_id: str = "",
    ) -> "LifecycleAuditRow":
        if not isinstance(row, Mapping):
            raise ValueError("lifecycle audit row must be an object")
        return cls(
            evidence_id=evidence_id,
            template_index=row.get("template_index"),
            observed=row.get("observed"),
            proposition_type=row.get("proposition_type"),
            state_operand=row.get("state_operand"),
            state_assertion=row.get("state_assertion"),
            event_phase=row.get("event_phase"),
            target_state_holds=row.get("target_state_holds"),
            event_occurred=row.get("event_occurred"),
            active_now=row.get("active_now"),
        )

    @property
    def expected_status(self) -> str | None:
        if not self.observed:
            return None
        if self.proposition_type == "state":
            return "current"
        return {
            "ongoing": "current",
            "completed": "completed",
            "habitual": "habitual",
            "prospective": "prospective",
            "prospective_negative": "prospective",
            "absent": "current",
        }.get(self.event_phase)


@dataclass(frozen=True)
class LifecycleNormalizationResult:
    """Independent lifecycle pass; it never silently replaces primary facts."""

    candidates: tuple[GroundedFact, ...] = ()
    audit_rows: tuple[LifecycleAuditRow, ...] = ()
    finish_reason: str = "stop"
    truncated: bool = False
    error_code: str = ""
    diagnostics: tuple[Diagnostic, ...] = ()

    def __post_init__(self) -> None:
        if self.finish_reason != "stop" and not self.truncated:
            object.__setattr__(self, "truncated", True)

    @classmethod
    def truncated_after_request(
        cls,
        *,
        finish_reason: str,
        reason_code: str,
    ) -> "LifecycleNormalizationResult":
        return cls(
            finish_reason=finish_reason,
            truncated=True,
            error_code=reason_code,
            diagnostics=(
                Diagnostic(
                    code=reason_code,
                    stage="lifecycle",
                    message="lifecycle normalization did not complete",
                    details={"finish_reason": finish_reason},
                ),
            ),
        )


GroundedScenarioFact = GroundedFact


@dataclass(frozen=True)
class ConsistencyResult:
    status: str
    reason: str
    facts: tuple[GroundedFact, ...] = ()
    primary_candidates: tuple[GroundedFact, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()

    def __post_init__(self) -> None:
        if self.status not in SUPPORT_STATUSES:
            raise ValueError("invalid lifecycle consistency status")

    @property
    def consistent(self) -> bool:
        return self.status == SUPPORTED


@dataclass(frozen=True)
class ClaimEvidencePair:
    """The only payload a semantic verifier is allowed to score."""

    profile_claim_id: str
    evidence_id: str
    claim_text: str
    scenario_fact: ScenarioFact
    evidence: tuple[EvidenceSpan, ...]

    def __post_init__(self) -> None:
        if not self.profile_claim_id.strip() or not self.evidence_id.strip():
            raise ValueError("claim-evidence IDs are required")
        if not self.claim_text.strip():
            raise ValueError("claim text is required")
        if not self.evidence:
            raise ValueError("claim-evidence pair requires exact source spans")

    @property
    def primary_span(self) -> EvidenceSpan:
        condition_rows = tuple(
            span for span in self.evidence if span.support_role == "condition"
        )
        if condition_rows:
            return condition_rows[0]
        return self.evidence[0]

    def render_source_evidence(self) -> str:
        return (
            f"来源ID：{self.primary_span.source_id}；"
            f"字符范围：[{self.primary_span.char_start},{self.primary_span.char_end})；"
            f"逐字原文：{self.primary_span.quote}"
        )

    def render_normalized_fact(self) -> str:
        fact = {
            "kind": self.scenario_fact.kind,
            "subject": self.scenario_fact.subject,
            "predicate": self.scenario_fact.predicate,
            "object": self.scenario_fact.object,
            "polarity": self.scenario_fact.polarity,
            "status": self.scenario_fact.status,
            "weekday": self.scenario_fact.weekday,
            "clock_minutes": self.scenario_fact.clock_minutes,
            "quantity": self.scenario_fact.quantity,
            "unit": self.scenario_fact.unit,
        }
        return f"归一化场景事实：{fact!r}"

    def render_evidence(self) -> str:
        """Backward-compatible source-only view for generic verifiers."""
        return self.render_source_evidence()


VerificationRequest = ClaimEvidencePair


@dataclass(frozen=True)
class VerifierSignal:
    status: str
    reason: str
    model_id: str = ""
    score: float | None = None
    used_spans: tuple[EvidenceSpan, ...] = ()

    def __post_init__(self) -> None:
        if self.status not in VERIFIER_STATUSES:
            raise ValueError("invalid verifier status")
        if self.score is not None and not 0.0 <= self.score <= 1.0:
            raise ValueError("verifier score must be within 0..1")


@dataclass(frozen=True)
class SupportDecision:
    status: str
    reason: str
    claim_id: str
    deterministic_status: str = ""
    deterministic_reason: str = ""
    verifier_signals: tuple[VerifierSignal, ...] = ()
    verification_pairs: tuple[ClaimEvidencePair, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()

    def __post_init__(self) -> None:
        if self.status not in SUPPORT_STATUSES:
            raise ValueError("invalid support decision status")

    @property
    def supported(self) -> bool:
        return self.status == SUPPORTED

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "reason": self.reason,
            "claim_id": self.claim_id,
            "deterministic_status": self.deterministic_status,
            "deterministic_reason": self.deterministic_reason,
            "verifier_signals": [
                {
                    "status": signal.status,
                    "reason": signal.reason,
                    "model_id": signal.model_id,
                    "score": signal.score,
                }
                for signal in self.verifier_signals
            ],
            "verification_pair_count": len(self.verification_pairs),
            "diagnostics": [
                diagnostic.as_dict()
                for diagnostic in self.diagnostics
            ],
        }


__all__ = [
    "CONTRADICTED",
    "INSUFFICIENT",
    "SUPPORTED",
    "SUPPORT_STATUSES",
    "VERIFIER_ACCEPTED",
    "VERIFIER_REJECTED",
    "VERIFIER_UNAVAILABLE",
    "ClaimEvidencePair",
    "ConsistencyResult",
    "Diagnostic",
    "GroundedScenarioFact",
    "LifecycleAuditRow",
    "LifecycleNormalizationResult",
    "PrimaryExtractionResult",
    "ProfileClaim",
    "SupportDecision",
    "TemporalValidity",
    "VerificationRequest",
    "VerifierSignal",
]
