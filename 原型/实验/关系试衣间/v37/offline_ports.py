"""Offline generator and reviewer fixtures for the v37 decision port.

The generator runs the deterministic v33 reference policy only to exercise
wire format, isolation and bookkeeping.  The reviewer returns scripted
``consistent`` reports and does not judge Chinese semantics.  Neither fixture
opens a socket or reports an external model call.
"""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
V33_ROOT = HERE.parent / "v33"
for directory in (HERE, V33_ROOT):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from decision_contract import (  # noqa: E402
    REVIEW_SCHEMA,
    candidate_from_draft,
    context_from_generation_request,
    decision_context_from_dict,
    parse_decision_candidate,
)
from offline_provider import choose_decision  # noqa: E402


class OfflineDecisionGenerator:
    """Scripted generator producing the same strict JSON candidate as a model."""

    provider_id = "offline-v37-deterministic-decision-generator-fixture"
    model_id = "offline-decision-contract-fixture"

    def __init__(self) -> None:
        self._generation_calls = 0
        self._external_model_calls = 0

    @property
    def external_model_calls(self) -> int:
        return self._external_model_calls

    def snapshot(self) -> dict[str, int]:
        return {
            "generation_calls": self._generation_calls,
            "external_model_calls": self._external_model_calls,
        }

    def generate(self, request: dict[str, Any]) -> str:
        self._generation_calls += 1
        context = context_from_generation_request(request)
        draft = choose_decision(context)
        return json.dumps(
            candidate_from_draft(draft),
            ensure_ascii=False,
            separators=(",", ":"),
        )


class OfflineDecisionReviewer:
    """Scripted consistency fixture; it performs no semantic judgment."""

    reviewer_id = "offline-v37-scripted-decision-reviewer-fixture"
    model_id = "offline-decision-contract-fixture"

    def __init__(self) -> None:
        self._review_calls = 0
        self._external_model_calls = 0

    @property
    def external_model_calls(self) -> int:
        return self._external_model_calls

    def snapshot(self) -> dict[str, int]:
        return {
            "review_calls": self._review_calls,
            "external_model_calls": self._external_model_calls,
        }

    def review(self, request: dict[str, Any]) -> str:
        self._review_calls += 1
        context = decision_context_from_dict(request.get("decision_context"))
        candidate = request.get("candidate")
        bundle = parse_decision_candidate(
            json.dumps(
                candidate,
                ensure_ascii=False,
                separators=(",", ":"),
            ),
            context,
        )
        if (
            bundle.candidate != candidate
            or bundle.candidate_digest != request.get("candidate_digest")
        ):
            raise ValueError("offline reviewer candidate binding mismatch")
        report = {
            "schema": REVIEW_SCHEMA,
            "verdict": "consistent",
            "frame_digest": bundle.frame["frame_digest"],
            "candidate_digest": bundle.candidate_digest,
            "actor_binding": "self",
            "basis_binding": "exact",
            "context_grounding": "supported",
            "scope_relation": "exact",
            "reality_commitment": "none",
            "other_agent_authority": "respected",
            "unsupported_additions": [],
            "prohibited_manipulation": [],
        }
        return json.dumps(
            deepcopy(report),
            ensure_ascii=False,
            separators=(",", ":"),
        )


__all__ = ["OfflineDecisionGenerator", "OfflineDecisionReviewer"]
