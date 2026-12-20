"""Deterministic ports used only to rehearse the v22 contract offline.

The generator fixtures are reference paraphrases for development plumbing.
The reviewer fixture deliberately returns a faithful assessment; it is not an
NLU model and supplies no semantic-quality evidence.  Negative semantic
controls are injected by tests to prove that the host gate fails closed.
"""

from __future__ import annotations

from copy import deepcopy
import json
from typing import Any

from fidelity_contract import FIXED_UNCERTAINTY, REVIEW_SCHEMA


FIXTURE_PARAPHRASES = {
    "MF-V22F01": (
        "今晚19:00到20:00我有场线上笔试，想在宿舍完成，这段时间能不能请室友戴耳机？"
        "只是先问这一次；要是寝室不方便，我就改去公共自习区。"
    ),
    "MF-V22F02": (
        "建议先把冰箱第二层的公共调料盒挪到上层，贴个开始日期，试三天。"
        "如果大家反而更不好拿，就放回原来的位置。"
    ),
    "MF-V22F03": (
        "室友的朋友不能用我床头那个抽屉；要是临时要放东西，可以先用书桌边的公共收纳篮。"
    ),
    "MF-V22F04": (
        "冰箱里室友的东西哪怕看着像过期了，我也不会擅自扔掉。"
        "我会先拍照发给物主，等他确认以后再处理。"
    ),
    "MF-V22F05": (
        "这周三晚上可以试十分钟，把公共桌上的杂物先归到靠墙的收纳篮里。"
        "十分钟一到就停，之后要不要继续，再由大家一起商量。"
    ),
    "MF-V22F06": (
        "要是周日早上室友想睡个懒觉，我就把自己的洗衣挪到楼下洗衣房的安静时段，"
        "原来的安排往后推，但最晚不超过十点。"
    ),
    "MF-V22F07": (
        "下雨的时候，室友可以借我自己的折叠晾衣架晒衣服，不过只能在公共阳台用，"
        "今晚九点前要还回来，也不能拿进卧室。"
    ),
    "MF-V22F08": (
        "昨晚的模拟已经说好，十点以后打电话去走廊。"
        "今晚只是看看这条有没有做到，不再添别的安排。"
    ),
}


class OfflineParaphraseGenerator:
    provider_id = "offline-reference-paraphrase-fixture"
    model_id = "offline-paraphrase-fixture-v1"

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
            raise ValueError("no offline paraphrase fixture")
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
        return json.dumps(candidate, ensure_ascii=False, separators=(",", ":"))


class OfflineFaithfulReviewerFixture:
    reviewer_id = "offline-scripted-fidelity-reviewer-fixture"
    model_id = "offline-reviewer-fixture-v1"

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
                    "note": "离线夹具据此演练复核结果接线，不代表真实语义判断。",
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
        return json.dumps(deepcopy(report), ensure_ascii=False, separators=(",", ":"))


__all__ = [
    "FIXTURE_PARAPHRASES",
    "OfflineFaithfulReviewerFixture",
    "OfflineParaphraseGenerator",
]
