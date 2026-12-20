"""Offline routing checks for the v20 profile-question experiment."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
if str(PROTOTYPE) not in sys.path:
    sys.path.insert(0, str(PROTOTYPE))

from core import answer_question, answer_stage_c_pair, stage_c_pair_preflight
import run_stage_c


UNKNOWN_CANDIDATE = {
    "segments": [{
        "text": "目前资料不足，尚未确认这项偏好。",
        "status": "unknown",
        "evidence_ids": [],
        "uncertainty": "现有资料没有覆盖这个情境。",
    }],
    "follow_up": "能补充本人在这类情境中的真实做法或想法吗？",
}


class RoutingAdapter:
    """In-memory adapter that records the routing prompt and never uses a network."""

    def __init__(self) -> None:
        self.calls: list[tuple[int, dict[str, Any]]] = []

    def call(self, point: int, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((point, payload))
        return UNKNOWN_CANDIDATE


def load_cases(path: Path) -> list[dict[str, Any]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    cases = raw.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("routing dataset has no cases")
    seen: set[str] = set()
    for case in cases:
        if (
            not isinstance(case, dict)
            or set(case) != {
                "id", "kind", "text", "expect_stage", "expect_profile_prompt",
            }
            or case["id"] in seen
            or case["kind"] not in {"profile", "planning", "boundary", "unclear"}
            or not isinstance(case["text"], str)
            or not case["text"].strip()
        ):
            raise ValueError("routing dataset case is invalid")
        seen.add(case["id"])
    return cases


def evaluate(cases: list[dict[str, Any]]) -> dict[str, Any]:
    failures: list[dict[str, str]] = []
    passed = 0
    for case in cases:
        reasons: list[str] = []
        stores = {
            "甲": run_stage_c.ReadOnlyEvaluationStore([], point4_live=True),
            "乙": run_stage_c.ReadOnlyEvaluationStore([], point4_live=True),
        }
        stage_reason = stage_c_pair_preflight(stores, case["text"])
        if stage_reason != case["expect_stage"]:
            reasons.append(
                f"stage:{stage_reason}!={case['expect_stage']}"
            )

        stage_adapter = RoutingAdapter()
        if stage_reason == "可调用":
            answer_stage_c_pair(stores, case["text"], stage_adapter)
            if len(stage_adapter.calls) != 2:
                reasons.append(f"stage_calls:{len(stage_adapter.calls)}")
            profile_prompt = any(
                "画像问答" in str(payload.get("rules", ""))
                for _point, payload in stage_adapter.calls
            )
            if profile_prompt != case["expect_profile_prompt"]:
                reasons.append(
                    f"profile_prompt:{profile_prompt}!={case['expect_profile_prompt']}"
                )
        elif stage_adapter.calls:
            reasons.append("stage_local_takeover_was_called")

        ordinary_adapter = RoutingAdapter()
        ordinary = answer_question(
            run_stage_c.ReadOnlyEvaluationStore([], point4_live=True),
            case["text"],
            adapter=ordinary_adapter,
        )
        if case["kind"] == "profile":
            if ordinary_adapter.calls:
                reasons.append("profile_without_evidence_called_model")
            if "还不能确定这一情境下通常会怎么做或怎么想" not in ordinary.reply:
                reasons.append("profile_unknown_path_not_used")
        elif case["kind"] in {"boundary", "unclear"}:
            if ordinary_adapter.calls:
                reasons.append("local_takeover_called_model")

        if reasons:
            failures.append({"id": case["id"], "reasons": ";".join(reasons)})
        else:
            passed += 1
    return {
        "total": len(cases),
        "passed": passed,
        "failed": len(failures),
        "failures": failures,
        "network_calls": 0,
        "profile_reads": 0,
        "answer_file_reads": 0,
    }


__all__ = ["RoutingAdapter", "evaluate", "load_cases"]
