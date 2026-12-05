"""Local-only fake transport for versioned synthetic dorm scenarios."""

from __future__ import annotations

import json
import re

from deepseek_client import MODEL
from profile_fields import SCENE, Entry


def entry(data: dict) -> Entry:
    return Entry(
        id=data["id"], content=data["content"], category="偏好", status="用户确认",
        source_type="合成资料", source_ref=data["id"], recorded_at="2026-12-04",
        scene=SCENE, condition=data.get("condition", ""), confidence="高",
        sensitivity="低", last_confirmed_at="2026-12-04", source_scope="合成宿舍情境",
    )


def candidate(question: str, evidence: list[dict], *,
              unknown_conditions: list[str] | None = None,
              can_supplement: bool = True) -> dict:
    if not evidence:
        unknown = ["个人倾向尚未确认", *(unknown_conditions or [])]
        follow_up = "你更希望优先照顾哪项需要？" if can_supplement else None
        return {"answer":"可以先听取双方需要，再比较可调整的做法；个人倾向目前未知。",
                "uses":[],"unknown":unknown,"follow_up":follow_up}
    item = evidence[0]
    preference = re.sub(r"^本人(?:更)?(?:喜欢|希望|偏好|倾向于|倾向)", "",
                        item["content"]).strip(" ，。；")
    return {"answer":f"可以先把“{preference}”作为协商起点，再和室友核对是否合适；这是结合本人偏好的有限推断。",
            "uses":[{"id":item["id"],"as":"inference"}],
            "unknown":["对方是否接受该安排尚未确认"],"follow_up":None}


class FakeTransport:
    """Return a model-shaped envelope locally; no socket or HTTP request is made."""

    def __init__(self):
        self.posts = 0

    def post(self, url: str, body: bytes, headers: dict, timeout: int) -> bytes:
        self.posts += 1
        request = json.loads(body.decode("utf-8"))
        user_data = json.loads(request["messages"][1]["content"])
        output = candidate(user_data["question"], user_data["evidence"],
                           unknown_conditions=user_data.get("unknown_conditions", []),
                           can_supplement=user_data.get("can_supplement", True))
        envelope = {"model":MODEL,"system_fingerprint":"synthetic-fingerprint",
                    "choices":[{"message":{"content":json.dumps(output,ensure_ascii=False)},
                                 "finish_reason":"stop"}],
                    "usage":{"prompt_tokens":128,"completion_tokens":72}}
        return json.dumps(envelope,ensure_ascii=False).encode("utf-8")
