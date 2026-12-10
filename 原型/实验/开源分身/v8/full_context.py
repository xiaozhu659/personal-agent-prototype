"""Whole-profile context assembly for the effect-first path."""

from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Sequence

from structured_models import AtomicMemoryRecord


DEFAULT_FULL_CONTEXT_CHAR_LIMIT = 120_000


@dataclass(frozen=True)
class FullProfileContext:
    text: str
    record_ids: tuple[str, ...]
    characters: int
    fallback_required: bool


def build_full_profile_context(
    records: Sequence[AtomicMemoryRecord],
    *,
    char_limit: int = DEFAULT_FULL_CONTEXT_CHAR_LIMIT,
) -> FullProfileContext:
    """Render the complete authorized profile without retrieval truncation."""
    if char_limit <= 0:
        raise ValueError("full profile context limit must be positive")
    rows = []
    for record in records:
        source = record.source_ref or record.id
        validity = f"；有效期：{record.valid_until}" if record.valid_until else ""
        exception = f"；例外：{record.exception}" if record.exception else ""
        rows.append(
            f"- {record.render_for_context()}"
            f"；来源：{source}{validity}{exception}"
        )
    text = "\n".join(rows)
    return FullProfileContext(
        text=text,
        record_ids=tuple(record.id for record in records),
        characters=len(text),
        fallback_required=len(text) > char_limit,
    )
