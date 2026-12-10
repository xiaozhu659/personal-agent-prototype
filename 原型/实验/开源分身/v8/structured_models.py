"""Structured scene facts, conditions, and evidence decisions for v8."""

from __future__ import annotations

from dataclasses import dataclass, field
import math
import re
import unicodedata
from typing import Any

from profile_fields import CATEGORIES, SCENE, STATUSES, Entry


_ENTRY_ID_RE = re.compile(r"V8[DF]-E\d{2,}")
_CONDITION_STATUSES = frozenset({"holds", "fails", "unknown"})
_NORMALIZE_SEPARATORS = re.compile(r"[\s_\-]+")


def normalized_label(value: object) -> str:
    """Normalize a model-authored canonical label without domain synonyms."""
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return _NORMALIZE_SEPARATORS.sub("_", text).strip("_")


def _optional_int(
    row: dict[str, Any],
    key: str,
    *,
    minimum: int,
    maximum: int,
) -> int | None:
    raw = row.get(key)
    if raw is None or raw == "":
        return None
    if type(raw) is not int or not minimum <= raw <= maximum:
        raise ValueError(f"{key} must be an integer within {minimum}..{maximum}")
    return raw


def _optional_number(row: dict[str, Any], key: str) -> float | None:
    raw = row.get(key)
    if raw is None or raw == "":
        return None
    if isinstance(raw, bool):
        raise ValueError(f"{key} must be numeric")
    value = float(raw)
    if not math.isfinite(value):
        raise ValueError(f"{key} must be finite")
    return value


@dataclass(frozen=True)
class ScenarioFact:
    """One canonical fact extracted only from the concrete scene.

    ``status`` describes the event state rather than the source quality:
    current, completed, prospective, habitual, or negated.
    """

    kind: str
    subject: str
    predicate: str
    object: str = ""
    polarity: bool = True
    status: str = "current"
    weekday: int | None = None
    clock_minutes: int | None = None
    quantity: float | None = None
    unit: str = ""
    source_span: str = ""

    @classmethod
    def from_mapping(cls, row: dict[str, Any]) -> "ScenarioFact":
        if not isinstance(row, dict):
            raise ValueError("scenario fact must be an object")
        kind = normalized_label(row.get("kind"))
        subject = normalized_label(row.get("subject"))
        predicate = normalized_label(row.get("predicate"))
        object_label = normalized_label(row.get("object"))
        if not kind or not subject or not predicate:
            raise ValueError("scenario fact kind, subject, and predicate are required")
        polarity = row.get("polarity", True)
        if not isinstance(polarity, bool):
            raise ValueError("scenario fact polarity must be boolean")
        status = normalized_label(row.get("status", "current")) or "current"
        if status not in {
            "current",
            "completed",
            "prospective",
            "habitual",
            "negated",
        }:
            raise ValueError(f"unsupported scenario fact status: {status}")
        if status == "negated" and polarity:
            raise ValueError("negated scenario facts must use polarity=false")
        source_span = str(row.get("source_span", "")).strip()
        if len(source_span) > 500:
            raise ValueError("scenario fact source span is too long")
        return cls(
            kind=kind,
            subject=subject,
            predicate=predicate,
            object=object_label,
            polarity=polarity,
            status=status,
            weekday=_optional_int(row, "weekday", minimum=0, maximum=6),
            clock_minutes=_optional_int(
                row,
                "clock_minutes",
                minimum=0,
                maximum=1439,
            ),
            quantity=_optional_number(row, "quantity"),
            unit=normalized_label(row.get("unit")),
            source_span=source_span,
        )


@dataclass(frozen=True)
class ConditionClause:
    """One canonical requirement that must hold in the concrete scene."""

    kind: str
    subject: str
    predicate: str
    object: str = ""
    polarity: bool = True
    status: str = ""
    weekday: int | None = None
    clock_after: int | None = None
    clock_before: int | None = None
    quantity_gte: float | None = None
    quantity_lte: float | None = None
    quantity_eq: float | None = None
    unit: str = ""

    @classmethod
    def from_mapping(cls, row: dict[str, Any]) -> "ConditionClause":
        if not isinstance(row, dict):
            raise ValueError("condition clause must be an object")
        kind = normalized_label(row.get("kind"))
        subject = normalized_label(row.get("subject"))
        predicate = normalized_label(row.get("predicate"))
        if not kind or not subject or not predicate:
            raise ValueError(
                "condition clause kind, subject, and predicate are required"
            )
        polarity = row.get("polarity", True)
        if not isinstance(polarity, bool):
            raise ValueError("condition clause polarity must be boolean")
        status = normalized_label(row.get("status"))
        if status and status not in {
            "current",
            "completed",
            "prospective",
            "habitual",
            "negated",
        }:
            raise ValueError(f"unsupported condition clause status: {status}")
        clause = cls(
            kind=kind,
            subject=subject,
            predicate=predicate,
            object=normalized_label(row.get("object")),
            polarity=polarity,
            status=status,
            weekday=_optional_int(row, "weekday", minimum=0, maximum=6),
            clock_after=_optional_int(
                row,
                "clock_after",
                minimum=0,
                maximum=1439,
            ),
            clock_before=_optional_int(
                row,
                "clock_before",
                minimum=0,
                maximum=1439,
            ),
            quantity_gte=_optional_number(row, "quantity_gte"),
            quantity_lte=_optional_number(row, "quantity_lte"),
            quantity_eq=_optional_number(row, "quantity_eq"),
            unit=normalized_label(row.get("unit")),
        )
        if (
            clause.clock_after is not None
            and clause.clock_before is not None
            and clause.clock_after >= clause.clock_before
        ):
            raise ValueError("condition clock interval must be non-empty")
        quantity_bounds = tuple(
            value
            for value in (
                clause.quantity_gte,
                clause.quantity_lte,
                clause.quantity_eq,
            )
            if value is not None
        )
        if (
            clause.quantity_gte is not None
            and clause.quantity_lte is not None
            and clause.quantity_gte > clause.quantity_lte
        ):
            raise ValueError("condition quantity interval must be non-empty")
        if clause.quantity_eq is not None and len(quantity_bounds) > 1:
            raise ValueError(
                "quantity_eq cannot be combined with another quantity constraint"
            )
        if quantity_bounds and not clause.unit:
            raise ValueError("quantity conditions require a canonical unit")
        return clause


@dataclass(frozen=True)
class ConditionSpec:
    """Conjunction of canonical scene clauses for one memory record."""

    all_of: tuple[ConditionClause, ...] = ()

    @classmethod
    def from_mapping(cls, row: object) -> "ConditionSpec":
        if row in (None, "", {}):
            return cls()
        if not isinstance(row, dict) or set(row) != {"all_of"}:
            raise ValueError("condition_spec must contain exactly all_of")
        clauses = row["all_of"]
        if not isinstance(clauses, list):
            raise ValueError("condition_spec.all_of must be a list")
        return cls(
            tuple(ConditionClause.from_mapping(clause) for clause in clauses)
        )


@dataclass(frozen=True)
class ConditionEvaluation:
    status: str
    reason: str
    matched_fact_indexes: tuple[int, ...] = ()
    failed_fact_indexes: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        if self.status not in _CONDITION_STATUSES:
            raise ValueError("invalid condition evaluation status")

    @property
    def holds(self) -> bool:
        return self.status == "holds"


@dataclass(frozen=True)
class AtomicMemoryRecord:
    """One profile proposition with a canonical optional condition."""

    id: str
    claim: str
    scene: str
    category: str
    status: str
    condition: str = ""
    condition_spec: ConditionSpec = field(default_factory=ConditionSpec)
    exception: str = ""
    valid_until: str = ""
    source_ref: str = ""
    scope_terms: tuple[str, ...] = ()
    exclusive_scope: bool = False

    @classmethod
    def from_mapping(cls, row: dict[str, Any]) -> "AtomicMemoryRecord":
        if not isinstance(row, dict):
            raise ValueError("atomic memory must be an object")
        required = ("id", "claim", "scene", "category", "status")
        missing = [
            field_name
            for field_name in required
            if not str(row.get(field_name, "")).strip()
        ]
        if missing:
            raise ValueError(
                f"atomic memory is missing fields: {', '.join(missing)}"
            )
        raw_scope = row.get("scope_terms", [])
        if isinstance(raw_scope, str):
            raw_scope = [raw_scope]
        if not isinstance(raw_scope, list):
            raise ValueError("scope_terms must be a list")
        scope_terms = tuple(
            dict.fromkeys(
                str(term).strip()
                for term in raw_scope
                if str(term).strip()
            )
        )
        exclusive_scope = row.get("exclusive_scope", False)
        if not isinstance(exclusive_scope, bool):
            raise ValueError("exclusive_scope must be boolean")
        record = cls(
            id=str(row["id"]).strip(),
            claim=str(row["claim"]).strip(),
            scene=str(row["scene"]).strip(),
            category=str(row["category"]).strip(),
            status=str(row["status"]).strip(),
            condition=str(row.get("condition", "")).strip(),
            condition_spec=ConditionSpec.from_mapping(row.get("condition_spec")),
            exception=str(row.get("exception", "")).strip(),
            valid_until=str(row.get("valid_until", "")).strip(),
            source_ref=str(row.get("source_ref", row["id"])).strip(),
            scope_terms=scope_terms,
            exclusive_scope=exclusive_scope,
        )
        record.validate()
        return record

    def validate(self) -> None:
        if not _ENTRY_ID_RE.fullmatch(self.id):
            raise ValueError(f"invalid v8 atomic memory ID: {self.id}")
        if self.scene != SCENE:
            raise ValueError(f"v8 atomic memory scene is invalid: {self.id}")
        if self.category not in CATEGORIES:
            raise ValueError(f"v8 atomic memory category is invalid: {self.id}")
        if self.status not in STATUSES:
            raise ValueError(f"v8 atomic memory status is invalid: {self.id}")
        if "\n" in self.claim or "；" in self.claim or ";" in self.claim:
            raise ValueError(
                f"v8 atomic memory must contain one proposition: {self.id}"
            )
        if len(self.claim) > 120:
            raise ValueError(f"v8 atomic memory claim is too long: {self.id}")
        if self.exclusive_scope and not self.scope_terms:
            raise ValueError(
                f"exclusive v8 memory requires scope terms: {self.id}"
            )

    def scope_matches(self, text: str) -> bool:
        if not self.exclusive_scope:
            return True
        normalized = unicodedata.normalize("NFKC", text).casefold()
        return any(
            unicodedata.normalize("NFKC", term).casefold() in normalized
            for term in self.scope_terms
        )

    def to_entry(self, *, source_scope: str) -> Entry:
        self.validate()
        return Entry(
            id=self.id,
            content=self.claim,
            category=self.category,
            status=self.status,
            source_type="合成资料",
            source_ref=self.source_ref or self.id,
            recorded_at="2026-12-08",
            scene=self.scene,
            condition=self.condition,
            confidence="中" if self.status == "模型推断" else "高",
            sensitivity="低",
            last_confirmed_at=(
                "2026-12-08" if self.status == "用户确认" else "未确认"
            ),
            source_scope=source_scope,
            valid_until=self.valid_until,
        )

    def render_for_context(self) -> str:
        condition = f"；条件：{self.condition}" if self.condition else ""
        return (
            f"[{self.id}] {self.claim}"
            f"；类别：{self.category}；状态：{self.status}{condition}"
        )


def load_atomic_records(
    rows: list[dict[str, Any]],
) -> list[AtomicMemoryRecord]:
    records = [AtomicMemoryRecord.from_mapping(row) for row in rows]
    ids = [record.id for record in records]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate v8 atomic memory IDs")
    return records
