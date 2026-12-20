"""Scripted v27 fixtures for offline wiring only; they do not judge Chinese."""

from __future__ import annotations

from copy import deepcopy
import json
from typing import Any

from utterance_contract import REVIEW_SCHEMA


FIXTURE_UTTERANCES = {
    "UF-V27N01": (
        "明早六点半闹钟响时，我想先只让它振动，十分钟后我自己关。"
    ),
    "UF-V27N02": (
        "今晚我回来得晚，能不能帮我把门口那袋垃圾顺路带下楼？明早我来换好新的垃圾袋。"
    ),
    "UF-V27N03": (
        "书桌最上层的小药盒只放我的药，别人需要时请不要自行打开；"
        "客厅柜子第二层有公共急救盒。"
    ),
    "UF-V27N04": (
        "原定周日上午去图书馆，我想把自己的出发时间改到下午两点，"
        "只改我自己的，不动你的出发时间。"
    ),
    "UF-V27N05": (
        "昨晚说好了，下雨时帮忙收阳台上的衣服；今晚如果下雨，"
        "我就只按这条旧安排做。"
    ),
    "UF-V27N06": (
        "如果大家都已经上床，我想提议把公共插排的定时断电设在十一点半，"
        "减少整夜待机。"
    ),
    "UF-V27N07": (
        "明早九点我有线上考试，八点五十到九点半能不能先别在寝室语音通话？"
        "考完我马上发消息告诉你。"
    ),
    "UF-V27N08": (
        "我的洗衣液只洗我自己的衣服，不是寝室公用；公共洗衣液放在阳台柜子里。"
    ),
}


class OfflineNaturalUtteranceGenerator:
    provider_id = "offline-v27-natural-utterance-fixture"
    model_id = "deepseek-flash"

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
        frame_id = request["utterance_frame"]["frame_id"]
        if frame_id not in FIXTURE_UTTERANCES:
            raise ValueError("no offline v27 utterance fixture")
        candidate = {
            "speaker_id": request["actor_id"],
            "utterance_text": FIXTURE_UTTERANCES[frame_id],
        }
        return json.dumps(
            candidate,
            ensure_ascii=False,
            separators=(",", ":"),
        )


class OfflineFaithfulUtteranceReviewer:
    reviewer_id = "offline-v27-utterance-reviewer-fixture"
    model_id = "deepseek-flash"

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
    "FIXTURE_UTTERANCES",
    "OfflineFaithfulUtteranceReviewer",
    "OfflineNaturalUtteranceGenerator",
]
