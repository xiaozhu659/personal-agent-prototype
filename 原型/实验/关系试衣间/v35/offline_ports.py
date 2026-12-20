"""Offline double-call fixtures for the v35 expression contract.

Neither fixture performs semantic judgment.  The generator echoes the sealed
utterance atoms and the reviewer returns a scripted faithful report so that
bookkeeping, digest binding and host labels can be exercised without network
access or reported external model calls.
"""

from __future__ import annotations

from copy import deepcopy
import json
from typing import Any

from expression_contract import REVIEW_SCHEMA


class OfflineAtomEchoExpressionGenerator:
    provider_id = "offline-v35-atom-echo-generator-fixture"
    model_id = "offline-expression-contract-fixture"

    def __init__(self) -> None:
        self._generation_calls = 0
        self._external_model_calls = 0

    def snapshot(self) -> dict[str, int]:
        return {
            "generation_calls": self._generation_calls,
            "external_model_calls": self._external_model_calls,
        }

    def generate(self, request: dict[str, Any]) -> str:
        self._generation_calls += 1
        atoms = request["utterance_frame"]["atoms"]
        candidate = {
            "speaker_id": request["actor_id"],
            "utterance_text": "".join(atom["meaning"] for atom in atoms),
        }
        return json.dumps(
            candidate,
            ensure_ascii=False,
            separators=(",", ":"),
        )


class OfflineFaithfulExpressionReviewer:
    reviewer_id = "offline-v35-scripted-expression-reviewer-fixture"
    model_id = "offline-expression-contract-fixture"

    def __init__(self) -> None:
        self._review_calls = 0
        self._external_model_calls = 0

    def snapshot(self) -> dict[str, int]:
        return {
            "review_calls": self._review_calls,
            "external_model_calls": self._external_model_calls,
        }

    def review(self, request: dict[str, Any]) -> str:
        self._review_calls += 1
        frame = request["utterance_frame"]
        candidate = request["candidate"]
        report = {
            "schema": REVIEW_SCHEMA,
            "verdict": "faithful",
            "frame_digest": frame["frame_digest"],
            "candidate_digest": candidate["candidate_digest"],
            "atom_assessments": [
                {
                    "atom_id": atom["atom_id"],
                    "relation": "entailed",
                    "note": "离线脚本只演练接线，不代表真实语义判断。",
                }
                for atom in frame["atoms"]
            ],
            "scope_relation": "exact",
            "strength_relation": "exact",
            "speaker_binding": "self",
            "reality_commitment": "none",
            "added_material_claims": [],
            "prohibited_implications": [],
        }
        return json.dumps(
            deepcopy(report),
            ensure_ascii=False,
            separators=(",", ":"),
        )


__all__ = [
    "OfflineAtomEchoExpressionGenerator",
    "OfflineFaithfulExpressionReviewer",
]
