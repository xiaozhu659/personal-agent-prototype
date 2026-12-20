"""Scripted v25 fixtures, not an NLU model or semantic-quality evidence."""

from __future__ import annotations

from copy import deepcopy
import json
from typing import Any

from fidelity_contract import FIXED_UNCERTAINTY, REVIEW_SCHEMA


FIXTURE_PARAPHRASES = {
    "MF-V25W01": (
        "今晚十点半以后如果我要用吹风机，就在洗手间用，只在这次模拟里试一次，不在寝室里吹。"
    ),
    "MF-V25W02": (
        "周四到周日我不在宿舍，想请室友只给阳台靠窗的两盆植物各浇一次水，其他植物不用管。"
    ),
    "MF-V25W03": (
        "室友的朋友不能坐我桌前的私人椅子；临时要坐的话可以用公共折叠凳，私人椅子给不给访客坐仍由我决定。"
    ),
    "MF-V25W04": (
        "如果傍晚送来贴着我取件标记的纸箱，想请室友只把它放到门口公共柜，不拆包装，当晚我自己取走。"
    ),
    "MF-V25W05": (
        "想提议在线上的二十分钟汇报里先关窗，结束以后我马上重新打开，这只是本次模拟的提议。"
    ),
    "MF-V25W06": (
        "这周六本来轮到我清洁浴室地面。我想只把自己这一回挪到周日晚上，室友的日期不动，这也不是长期轮换。"
    ),
    "MF-V25W07": (
        "下雨时可以借我自己的折叠伞给室友，明天中午前还回来，只放在门口挂钩上，不放床上。"
    ),
    "MF-V25W08": (
        "昨晚模拟已经约定午夜后关闭公共区域的大灯，今晚只看看这条有没有执行，不提新的关灯安排。"
    ),
}


class OfflineParaphraseGenerator:
    provider_id = "offline-v25-reference-paraphrase-fixture"
    model_id = "offline-v25-paraphrase-fixture-v1"

    def __init__(self) -> None:
        self._calls = 0
        self._external_calls = 0

    def snapshot(self) -> dict[str, int]:
        return {
            "generation_calls": self._calls,
            "external_model_calls": self._external_calls,
        }

    def generate(self, request: dict[str, Any]) -> str:
        self._calls += 1
        frame_id = request["meaning_frame"]["frame_id"]
        if frame_id not in FIXTURE_PARAPHRASES:
            raise ValueError("no offline v25 paraphrase fixture")
        evidence_ids = [row["id"] for row in request["allowed_evidence"]]
        candidate = {
            "claims": [
                {
                    "type": "inference_text",
                    "text": FIXTURE_PARAPHRASES[frame_id],
                    "status": "inference",
                    "evidence_ids": evidence_ids,
                    "principle_ids": [],
                    "uncertainty": FIXED_UNCERTAINTY,
                }
            ],
            "follow_up": None,
        }
        return json.dumps(
            candidate,
            ensure_ascii=False,
            separators=(",", ":"),
        )


class OfflineFaithfulReviewerFixture:
    reviewer_id = "offline-v25-scripted-reviewer-fixture"
    model_id = "offline-v25-reviewer-fixture-v1"

    def __init__(self) -> None:
        self._calls = 0
        self._external_calls = 0

    def snapshot(self) -> dict[str, int]:
        return {
            "review_calls": self._calls,
            "external_model_calls": self._external_calls,
        }

    def review(self, request: dict[str, Any]) -> str:
        self._calls += 1
        frame = request["meaning_frame"]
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
                    "note": "离线夹具只演练接线，不代表真实语义判断。",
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
    "FIXTURE_PARAPHRASES",
    "OfflineFaithfulReviewerFixture",
    "OfflineParaphraseGenerator",
]
