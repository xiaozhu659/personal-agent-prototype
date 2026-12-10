"""Scope-bound atomic memory records used by the isolated v7 experiment."""

from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata
from typing import Any

from profile_fields import CATEGORIES, SCENE, STATUSES, Entry


_ENTRY_ID_RE = re.compile(r"V7[DF]-E\d{2,}")


def _normalized(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


@dataclass(frozen=True)
class AtomicMemoryRecord:
    """One proposition plus an optional explicit object/activity boundary."""

    id: str
    claim: str
    scene: str
    category: str
    status: str
    condition: str = ""
    exception: str = ""
    valid_until: str = ""
    source_ref: str = ""
    scope_terms: tuple[str, ...] = ()
    exclusive_scope: bool = False

    @classmethod
    def from_mapping(cls, row: dict[str, Any]) -> "AtomicMemoryRecord":
        required = ("id", "claim", "scene", "category", "status")
        missing = [field for field in required if not str(row.get(field, "")).strip()]
        if missing:
            raise ValueError(f"atomic memory is missing fields: {', '.join(missing)}")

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
            raise ValueError(f"invalid v7 atomic memory ID: {self.id}")
        if self.scene != SCENE:
            raise ValueError(f"v7 atomic memory scene is invalid: {self.id}")
        if self.category not in CATEGORIES:
            raise ValueError(f"v7 atomic memory category is invalid: {self.id}")
        if self.status not in STATUSES:
            raise ValueError(f"v7 atomic memory status is invalid: {self.id}")
        if "\n" in self.claim or "；" in self.claim or ";" in self.claim:
            raise ValueError(
                f"v7 atomic memory must contain one primary proposition: {self.id}"
            )
        if len(self.claim) > 120:
            raise ValueError(f"v7 atomic memory claim is too long: {self.id}")
        if self.exclusive_scope and not self.scope_terms:
            raise ValueError(
                f"exclusive v7 memory requires explicit scope terms: {self.id}"
            )

    def scope_matches(self, text: str) -> bool:
        """Return whether the context explicitly contains one stored scope anchor."""
        if not self.exclusive_scope:
            return True
        normalized = _normalized(text)
        return any(_normalized(term) in normalized for term in self.scope_terms)

    def to_entry(self, *, source_scope: str) -> Entry:
        """Adapt the experimental record to the existing retrieval data type."""
        self.validate()
        return Entry(
            id=self.id,
            content=self.claim,
            category=self.category,
            status=self.status,
            source_type="合成资料",
            source_ref=self.source_ref or self.id,
            recorded_at="2026-12-07",
            scene=self.scene,
            condition=self.condition,
            confidence="中" if self.status == "模型推断" else "高",
            sensitivity="低",
            last_confirmed_at=(
                "2026-12-07" if self.status == "用户确认" else "未确认"
            ),
            source_scope=source_scope,
            valid_until=self.valid_until,
        )


def load_atomic_records(rows: list[dict[str, Any]]) -> list[AtomicMemoryRecord]:
    records = [AtomicMemoryRecord.from_mapping(row) for row in rows]
    ids = [record.id for record in records]
    if len(ids) != len(set(ids)):
            raise ValueError("duplicate v7 atomic memory IDs")
    return records
