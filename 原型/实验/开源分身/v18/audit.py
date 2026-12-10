"""Sanitized audit serialization for semantic field judgments."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from semantic_judgment import SemanticFieldJudgment


def serialize_semantic_judgments(
    judgments: Sequence[SemanticFieldJudgment],
) -> list[dict[str, Any]]:
    """Return only validated judgment fields, never raw model responses."""
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for judgment in judgments:
        if not isinstance(judgment, SemanticFieldJudgment):
            raise ValueError("semantic audit contains a non-judgment value")
        if judgment.row_id in seen:
            raise ValueError("semantic audit contains duplicate row IDs")
        seen.add(judgment.row_id)
        rows.append(
            {
                "row_id": judgment.row_id,
                "verdict": judgment.verdict,
                "mismatched_fields": list(judgment.mismatched_fields),
                "support_quote": judgment.support_quote,
                "reason": judgment.reason,
            }
        )
    return sorted(rows, key=lambda row: row["row_id"])


def serialize_semantic_index(
    judgments: Mapping[str, SemanticFieldJudgment],
) -> list[dict[str, Any]]:
    """Serialize the validated judgments held by a verifier index."""
    return serialize_semantic_judgments(tuple(judgments.values()))


__all__ = [
    "serialize_semantic_index",
    "serialize_semantic_judgments",
]
