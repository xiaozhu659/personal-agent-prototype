"""Shared lifecycle contract for structured scenario facts.

The model selects semantic labels. This module owns the deterministic mapping
from those labels to canonical fact polarity and status values.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import os


FACT_LIFECYCLE_ENV = "DORM_AGENT_FACT_LIFECYCLE"
LEGACY_FACT_LIFECYCLE = "legacy"
V14_FACT_LIFECYCLE = "v14"
DEFAULT_FACT_LIFECYCLE = V14_FACT_LIFECYCLE
FACT_LIFECYCLE_MODES = frozenset(
    {LEGACY_FACT_LIFECYCLE, V14_FACT_LIFECYCLE}
)

STATE_OPERANDS = frozenset({"target", "complement"})
STATE_ASSERTIONS = frozenset({"asserted", "denied"})
EVENT_PHASES = frozenset(
    {
        "ongoing",
        "completed",
        "habitual",
        "prospective",
        "prospective_negative",
        "absent",
    }
)

_STATE_COMPOSITION_TO_POLARITY = {
    ("target", "asserted"): True,
    ("target", "denied"): False,
    ("complement", "asserted"): False,
    ("complement", "denied"): True,
}

_EVENT_PHASE_TO_LIFECYCLE = {
    "ongoing": ("current", True, True, True),
    "completed": ("completed", True, True, False),
    "habitual": ("habitual", True, True, False),
    "prospective": ("prospective", True, False, False),
    "prospective_negative": ("prospective", False, False, False),
    "absent": ("current", False, False, False),
}


class LifecycleContractError(ValueError):
    """A stable, auditable lifecycle contract violation."""

    def __init__(self, reason_code: str):
        super().__init__(reason_code)
        self.reason_code = reason_code


@dataclass(frozen=True)
class FactLifecycle:
    status: str
    polarity: bool
    event_occurred: bool | None = None
    active_now: bool | None = None


def resolve_fact_lifecycle_mode(
    explicit: str | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> str:
    """Resolve the configured lifecycle backend, failing on unknown values."""
    source = os.environ if environ is None else environ
    raw = explicit if explicit is not None else source.get(
        FACT_LIFECYCLE_ENV,
        DEFAULT_FACT_LIFECYCLE,
    )
    mode = raw.strip().casefold() if isinstance(raw, str) else ""
    if mode not in FACT_LIFECYCLE_MODES:
        raise ValueError(
            f"{FACT_LIFECYCLE_ENV} must be one of: "
            f"{', '.join(sorted(FACT_LIFECYCLE_MODES))}"
        )
    return mode


def compose_lifecycle(
    *,
    proposition_type: str,
    state_operand: str | None,
    state_assertion: str | None,
    event_phase: str | None,
) -> FactLifecycle:
    """Map model-selected semantics to the canonical fact lifecycle."""
    if proposition_type == "state":
        if state_operand not in STATE_OPERANDS:
            raise LifecycleContractError("STATE_OPERAND_ENUM_INVALID")
        if state_assertion not in STATE_ASSERTIONS:
            raise LifecycleContractError("STATE_ASSERTION_ENUM_INVALID")
        if event_phase is not None:
            raise LifecycleContractError("STATE_ROW_EVENT_PHASE_NOT_NULL")
        target_state_holds = _STATE_COMPOSITION_TO_POLARITY[
            (state_operand, state_assertion)
        ]
        return FactLifecycle(
            status="current",
            polarity=target_state_holds,
        )
    if proposition_type != "event":
        raise LifecycleContractError("PROPOSITION_TYPE_ENUM_INVALID")
    if state_operand is not None:
        raise LifecycleContractError("EVENT_ROW_STATE_OPERAND_NOT_NULL")
    if state_assertion is not None:
        raise LifecycleContractError("EVENT_ROW_STATE_ASSERTION_NOT_NULL")
    try:
        status, polarity, event_occurred, active_now = (
            _EVENT_PHASE_TO_LIFECYCLE[event_phase]
        )
    except (KeyError, TypeError):
        raise LifecycleContractError("EVENT_PHASE_ENUM_INVALID") from None
    return FactLifecycle(
        status=status,
        polarity=polarity,
        event_occurred=event_occurred,
        active_now=active_now,
    )


__all__ = [
    "DEFAULT_FACT_LIFECYCLE",
    "EVENT_PHASES",
    "FACT_LIFECYCLE_ENV",
    "FACT_LIFECYCLE_MODES",
    "FactLifecycle",
    "LEGACY_FACT_LIFECYCLE",
    "LifecycleContractError",
    "STATE_ASSERTIONS",
    "STATE_OPERANDS",
    "V14_FACT_LIFECYCLE",
    "compose_lifecycle",
    "resolve_fact_lifecycle_mode",
]
