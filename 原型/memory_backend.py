"""Backend-neutral memory projection with canonical-entry verification.

External memory systems may rank candidate records, but they cannot change
profile status, bypass eligibility gates, or return records that no longer
exist in canonical SQLite storage.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
import math
from typing import Protocol

from profile_fields import Entry
from storage import Storage


class MemoryBackendError(RuntimeError):
    """A long-term memory backend failed or returned an invalid response."""


@dataclass(frozen=True)
class MemoryDocument:
    """The non-secret fields exposed to a derived memory index."""

    entry_id: str
    content: str
    category: str
    status: str
    scene: str
    condition: str
    scope: str
    sensitivity: str
    valid_until: str
    one_off: bool

    @classmethod
    def from_entry(cls, entry: Entry) -> "MemoryDocument":
        return cls(
            entry_id=entry.id,
            content=entry.content,
            category=entry.category,
            status=entry.status,
            scene=entry.scene,
            condition=entry.condition,
            scope=entry.scope,
            sensitivity=entry.sensitivity,
            valid_until=entry.valid_until,
            one_off=entry.one_off,
        )


@dataclass(frozen=True)
class MemoryHit:
    """A backend candidate. The score only ranks recall; it is not support."""

    entry_id: str
    score: float
    reason: str = ""


class MemoryIndexBackend(Protocol):
    """Adapter contract for Graphiti, Mem0, Memobase, or other indexes."""

    name: str

    def rebuild(self, documents: Sequence[MemoryDocument]) -> None:
        """Replace the subject projection with the supplied canonical records."""

    def query(
        self,
        question: str,
        *,
        allowed_ids: Collection[str],
        limit: int,
    ) -> Sequence[MemoryHit]:
        """Return ranked IDs from the supplied eligible set."""

    def delete(self, entry_ids: Collection[str]) -> None:
        """Remove every derived trace for the listed canonical entry IDs."""


def _expired(entry: Entry) -> bool:
    return bool(
        entry.valid_until
        and date.fromisoformat(entry.valid_until) < date.today()
    )


def _gate_signature(entry: Entry) -> tuple:
    """Fields that must not change between the gate and backend lookup."""
    return (
        entry.scene,
        entry.category,
        entry.status,
        entry.condition,
        entry.sensitivity,
        entry.valid_until,
        entry.one_off,
    )


class VerifiedMemoryIndex:
    """Use an external index without surrendering canonical profile authority."""

    def __init__(
        self,
        storage: Storage,
        backend: MemoryIndexBackend,
        *,
        include_sensitive: bool = False,
    ):
        self._storage = storage
        self._backend = backend
        self._include_sensitive = include_sensitive

    @property
    def backend_name(self) -> str:
        name = getattr(self._backend, "name", "")
        if not isinstance(name, str) or not name.strip():
            raise MemoryBackendError("记忆后端缺少非空名称")
        return name.strip()

    def _indexable(self, entry: Entry) -> bool:
        if _expired(entry):
            return False
        if not self._include_sensitive and entry.sensitivity == "高":
            return False
        return True

    def rebuild(self) -> int:
        """Rebuild the derived projection and return its document count."""
        documents = tuple(
            MemoryDocument.from_entry(entry)
            for entry in self._storage.list_entries()
            if self._indexable(entry)
        )
        try:
            self._backend.rebuild(documents)
        except Exception as error:
            raise MemoryBackendError(
                f"{self.backend_name} 无法重建记忆索引"
            ) from error
        return len(documents)

    def search(
        self,
        question: str,
        eligible_entries: Sequence[Entry],
        *,
        limit: int = 8,
    ) -> list[tuple[Entry, float]]:
        """Return verified candidates from records already allowed by the gate."""
        question = question.strip()
        if not question:
            return []
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 64:
            raise ValueError("记忆检索数量必须是 1 到 64 的整数")

        canonical = {
            entry.id: entry for entry in self._storage.list_entries()
        }
        allowed = {}
        for eligible in eligible_entries:
            entry = canonical.get(eligible.id)
            if (
                entry is not None
                and _gate_signature(entry) == _gate_signature(eligible)
                and self._indexable(entry)
            ):
                allowed[entry.id] = entry
        if not allowed:
            return []
        try:
            raw_hits = self._backend.query(
                question,
                allowed_ids=frozenset(allowed),
                limit=limit,
            )
        except Exception as error:
            raise MemoryBackendError(
                f"{self.backend_name} 无法检索记忆索引"
            ) from error

        verified: list[tuple[Entry, float]] = []
        seen: set[str] = set()
        for hit in raw_hits:
            if not isinstance(hit, MemoryHit):
                raise MemoryBackendError("记忆后端返回了无效候选类型")
            if hit.entry_id in seen or hit.entry_id not in allowed:
                continue
            if isinstance(hit.score, bool):
                raise MemoryBackendError("记忆后端返回了无效分数")
            try:
                score = float(hit.score)
            except (TypeError, ValueError) as error:
                raise MemoryBackendError("记忆后端返回了非数值分数") from error
            if not math.isfinite(score):
                raise MemoryBackendError("记忆后端返回了非有限分数")
            seen.add(hit.entry_id)
            verified.append((allowed[hit.entry_id], score))

        verified.sort(key=lambda item: (-item[1], item[0].id))
        return verified[:limit]

    def delete(self, entry_ids: Iterable[str]) -> None:
        """Delete derived copies after the canonical deletion is committed."""
        ids = tuple(dict.fromkeys(
            entry_id for entry_id in entry_ids if entry_id
        ))
        if not ids:
            return
        try:
            self._backend.delete(ids)
        except Exception as error:
            raise MemoryBackendError(
                f"{self.backend_name} 无法删除派生记忆"
            ) from error
