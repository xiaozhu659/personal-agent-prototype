"""Explicit repeated time-window conditions for the v10 experiment."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any


_TIME_WINDOW_FIELDS = frozenset(
    {
        "kind",
        "subject",
        "predicate",
        "object",
        "polarity",
        "status",
        "start_minutes",
        "end_minutes",
        "end_day_offset",
        "anchor_weekday",
        "timezone",
    }
)
_STATUSES = frozenset(
    {"current", "completed", "prospective", "habitual", "negated"}
)


def _integer(
    row: Mapping[str, Any],
    key: str,
    *,
    default: int | None = None,
    minimum: int,
    maximum: int,
) -> int | None:
    raw = row.get(key, default)
    if raw is None:
        return None
    if type(raw) is not int or not minimum <= raw <= maximum:
        raise ValueError(f"{key} must be an integer within {minimum}..{maximum}")
    return raw


@dataclass(frozen=True)
class TimeWindowSpec:
    """A literal repeated window using local clock minutes.

    ``end_day_offset`` is 0 for a same-day window and 1 when the end belongs
    to the following rule day. The interval is always left-closed/right-open.
    """

    kind: str
    subject: str
    predicate: str
    object: str = ""
    polarity: bool = True
    status: str = "current"
    start_minutes: int = 0
    end_minutes: int = 0
    end_day_offset: int = 0
    anchor_weekday: int | None = None
    timezone: str = "Asia/Shanghai"

    @classmethod
    def from_mapping(cls, row: object) -> "TimeWindowSpec":
        if not isinstance(row, dict) or set(row) != _TIME_WINDOW_FIELDS:
            raise ValueError(
                "time_window must contain exactly "
                f"{len(_TIME_WINDOW_FIELDS)} fields"
            )
        kind = str(row["kind"]).strip().casefold()
        subject = str(row["subject"]).strip().casefold()
        predicate = str(row["predicate"]).strip().casefold()
        object_label = str(row.get("object", "")).strip().casefold()
        if not kind or not subject or not predicate:
            raise ValueError("time_window kind, subject, and predicate are required")
        polarity = row.get("polarity", True)
        if not isinstance(polarity, bool):
            raise ValueError("time_window polarity must be boolean")
        status = str(row.get("status", "current")).strip().casefold() or "current"
        if status not in _STATUSES:
            raise ValueError(f"unsupported time_window status: {status}")
        start_minutes = _integer(
            row,
            "start_minutes",
            minimum=0,
            maximum=1439,
        )
        end_minutes = _integer(
            row,
            "end_minutes",
            minimum=0,
            maximum=1439,
        )
        if start_minutes is None or end_minutes is None:
            raise ValueError("time_window start_minutes and end_minutes are required")
        end_day_offset = _integer(
            row,
            "end_day_offset",
            default=0,
            minimum=0,
            maximum=1,
        )
        assert end_day_offset is not None
        if end_day_offset == 0 and start_minutes >= end_minutes:
            raise ValueError("same-day time_window must have start before end")
        if end_day_offset == 1 and start_minutes == end_minutes:
            raise ValueError("cross-day time_window cannot be a full 24-hour window")
        anchor_weekday = _integer(
            row,
            "anchor_weekday",
            minimum=0,
            maximum=6,
        )
        timezone = row.get("timezone", "Asia/Shanghai")
        if not isinstance(timezone, str) or not timezone.strip():
            raise ValueError("time_window timezone must be non-empty text")
        return cls(
            kind=kind,
            subject=subject,
            predicate=predicate,
            object=object_label,
            polarity=polarity,
            status=status,
            start_minutes=start_minutes,
            end_minutes=end_minutes,
            end_day_offset=end_day_offset,
            anchor_weekday=anchor_weekday,
            timezone=timezone.strip(),
        )

    def contains(self, clock_minutes: int) -> bool:
        """Return membership for a local clock value in [0, 1439]."""
        if type(clock_minutes) is not int or not 0 <= clock_minutes <= 1439:
            raise ValueError("clock_minutes must be within 0..1439")
        if self.end_day_offset == 0:
            return self.start_minutes <= clock_minutes < self.end_minutes
        return clock_minutes >= self.start_minutes or clock_minutes < self.end_minutes


@dataclass(frozen=True)
class TimeWindowObservation:
    """Scene-side values needed to evaluate a time window.

    ``rule_day_weekday`` is the weekday of the day on which the window starts.
    For a same-day window it is the observed weekday. For a cross-midnight
    window, callers must supply the previous day's weekday explicitly.
    """

    clock_minutes: int | None = None
    rule_day_weekday: int | None = None
    timezone: str | None = None

    def __post_init__(self) -> None:
        if self.clock_minutes is not None and (
            type(self.clock_minutes) is not int
            or not 0 <= self.clock_minutes <= 1439
        ):
            raise ValueError("observation clock_minutes must be within 0..1439")
        if self.rule_day_weekday is not None and (
            type(self.rule_day_weekday) is not int
            or not 0 <= self.rule_day_weekday <= 6
        ):
            raise ValueError("observation rule_day_weekday must be within 0..6")
        if self.timezone is not None and not self.timezone.strip():
            raise ValueError("observation timezone must be non-empty or None")


@dataclass(frozen=True)
class TimeWindowEvaluation:
    status: str
    reason: str
    matched_fact_indexes: tuple[int, ...] = ()
    failed_fact_indexes: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        if self.status not in {"holds", "fails", "unknown"}:
            raise ValueError("invalid time-window evaluation status")
        if self.status == "holds" and not self.matched_fact_indexes:
            raise ValueError("a holding time window must have a matched fact")


def _core_matches(fact: Any, spec: TimeWindowSpec) -> bool:
    return (
        fact.kind == spec.kind
        and fact.subject == spec.subject
        and fact.predicate == spec.predicate
    )


def _observation_for_fact(
    fact: Any,
    *,
    rule_day_weekday: int | None,
    timezone: str | None,
) -> TimeWindowObservation:
    return TimeWindowObservation(
        clock_minutes=fact.clock_minutes,
        rule_day_weekday=rule_day_weekday,
        timezone=timezone,
    )


def evaluate_time_window(
    spec: TimeWindowSpec,
    facts: Sequence[Any],
    *,
    rule_day_weekday: int | None = None,
    timezone: str | None = None,
) -> TimeWindowEvaluation:
    """Evaluate one time window against scene facts without reading the question."""
    core_rows = [
        (index, fact)
        for index, fact in enumerate(facts)
        if _core_matches(fact, spec)
    ]
    if not core_rows:
        return TimeWindowEvaluation("unknown", "core_fact_missing")

    matched: set[int] = set()
    failed: set[int] = set()
    unknown = False
    for index, fact in core_rows:
        if spec.object and fact.object != spec.object:
            failed.add(index)
            continue
        if fact.polarity != spec.polarity:
            failed.add(index)
            continue
        if spec.status and fact.status != spec.status:
            failed.add(index)
            continue
        if spec.anchor_weekday is not None:
            if rule_day_weekday is None:
                unknown = True
                continue
            if rule_day_weekday != spec.anchor_weekday:
                failed.add(index)
                continue
        if timezone is None or timezone.strip().casefold() != (
            spec.timezone.strip().casefold()
        ):
            unknown = True
            continue
        observation = _observation_for_fact(
            fact,
            rule_day_weekday=rule_day_weekday,
            timezone=timezone,
        )
        if observation.clock_minutes is None:
            unknown = True
            continue
        if spec.contains(observation.clock_minutes):
            matched.add(index)
        else:
            failed.add(index)

    if matched:
        return TimeWindowEvaluation(
            "holds",
            "clock_inside_window",
            tuple(sorted(matched)),
            tuple(sorted(failed)),
        )
    if unknown:
        return TimeWindowEvaluation(
            "unknown",
            "clock_or_anchor_unknown",
            (),
            tuple(sorted(failed)),
        )
    return TimeWindowEvaluation(
        "fails",
        "clock_outside_window_or_fact_conflict",
        (),
        tuple(sorted(failed)),
    )
