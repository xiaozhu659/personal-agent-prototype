"""Public timeline and run-result contracts for v34 life integration."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from contracts import canonical_sha256


SCHEMA = "relationship-fitting-room-v34-decision-driven-life-v1"


@dataclass
class TimelineEntry:
    entry_id: str
    sequence: int
    day: int
    minute: int
    time_label: str
    kind: str
    actor_id: str | None
    actor_name: str
    title: str
    text: str
    provenance: str
    event_id: str | None = None
    negotiation_id: str | None = None
    decision_id: str | None = None
    action: str | None = None
    rule_id: str | None = None
    labels: list[str] = field(default_factory=list)
    detail: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Arrangement:
    arrangement_id: str
    event_id: str
    source_day: int
    source_minute: int
    source_negotiation_id: str
    source_rule_draft_id: str
    source_decision_ids: list[str]
    terms: dict[str, Any]
    terms_sha256: str
    status: str
    human_confirmed: bool
    applied_entries: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SimulationRunResult:
    schema: str
    title: str
    planned_days: int
    days_started: int
    completed_planned_period: bool
    stopped_by_explicit_exit: bool
    stopped_at_entry_id: str | None
    timeline: list[dict[str, Any]]
    negotiations: list[dict[str, Any]]
    arrangements: list[dict[str, Any]]
    open_items: list[dict[str, Any]]
    pending_human: list[dict[str, Any]]
    final_agents: list[dict[str, Any]]
    counts: dict[str, int]
    external_model_calls: int
    api_key_access: bool
    real_profile_access: bool
    report_sha256: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def seal(self) -> None:
        material = self.to_dict()
        material.pop("report_sha256", None)
        self.report_sha256 = canonical_sha256(material)


__all__ = [
    "Arrangement",
    "SCHEMA",
    "SimulationRunResult",
    "TimelineEntry",
]
