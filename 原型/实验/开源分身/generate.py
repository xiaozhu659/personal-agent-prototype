"""Open-ended candidate generation and structural/redline checks."""

from __future__ import annotations

import json
from typing import Protocol

from prompts import build_messages
from redlines import RedlineViolation, check_before_send, check_candidate


OUTPUT_TOKEN_LIMIT = 800
MAX_ANSWER_CHARS = 4000
MAX_USE_COUNT = 12


class Generator(Protocol):
    def generate(self, messages: list[dict[str, str]], *, max_tokens: int) -> object: ...


class CandidateError(ValueError):
    def __init__(self, message: str, *, code: str = "CANDIDATE_STRUCTURE_INVALID"):
        super().__init__(message)
        self.code = code


def parse_candidate(raw: object) -> dict:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            raise CandidateError("模型输出不是可解析的 JSON 对象") from None
    if not isinstance(raw, dict) or set(raw) != {"answer", "uses", "unknown", "follow_up"}:
        raise CandidateError("模型答复字段不符合开放式协议")
    answer, uses, unknown, follow_up = (
        raw["answer"], raw["uses"], raw["unknown"], raw["follow_up"]
    )
    if not isinstance(answer, str) or not answer.strip() or len(answer) > MAX_ANSWER_CHARS:
        raise CandidateError("模型答复文字无效")
    if not isinstance(uses, list) or len(uses) > MAX_USE_COUNT:
        raise CandidateError("模型依据列表无效")
    if not isinstance(unknown, list) or len(unknown) > 12:
        raise CandidateError("未知信息列表无效")
    if any(not isinstance(item, str) or not item.strip() for item in unknown):
        raise CandidateError("未知信息项无效")
    if follow_up is not None and (
        not isinstance(follow_up, str) or not follow_up.strip() or len(follow_up) > 500
    ):
        raise CandidateError("追问字段无效")
    seen: set[str] = set()
    for use in uses:
        if not isinstance(use, dict) or set(use) != {"id", "as"}:
            raise CandidateError("依据引用结构无效")
        if (not isinstance(use["id"], str) or not use["id"] or use["id"] in seen
                or use["as"] not in ("confirmed", "inference")):
            raise CandidateError("依据编号或认识状态无效")
        seen.add(use["id"])
    return raw


def generate_answer(
    *, question: str, scene: str, evidence: list[dict], adapter: Generator,
    history: list[dict] | None = None, can_supplement: bool = True,
    unknown_conditions: list[str] | None = None,
) -> dict:
    """Call the injected generator, parse the open schema, then enforce four redlines."""
    if hasattr(adapter, "last_request_id"):
        adapter.last_request_id = ""
    if hasattr(adapter, "last_metadata"):
        adapter.last_metadata = {"request_started": False, "request_state": "not_started"}
    check_before_send(question, evidence, history,
                      extra_context=[scene, *(unknown_conditions or [])])
    messages = build_messages(
        question=question, scene=scene, evidence=evidence,
        history=history, can_supplement=can_supplement,
        unknown_conditions=unknown_conditions,
    )
    try:
        raw = adapter.generate(messages, max_tokens=OUTPUT_TOKEN_LIMIT)
    except Exception as error:
        raise CandidateError("生成请求失败", code=getattr(error, "code", "GENERATION_FAILED")) from None
    try:
        candidate = parse_candidate(raw)
        if not can_supplement and candidate["follow_up"] is not None:
            raise CandidateError("当前无法补充信息时不能追问")
        check_candidate(candidate, question, evidence)
    except (CandidateError, RedlineViolation):
        metadata = getattr(adapter, "last_metadata", {})
        if (getattr(adapter, "last_request_id", "")
                and metadata.get("request_state") in ("settled", "settled_unverified")
                and hasattr(adapter, "mark_candidate")):
            adapter.mark_candidate(False)
        raise
    metadata = getattr(adapter, "last_metadata", {})
    if (getattr(adapter, "last_request_id", "")
            and metadata.get("request_state") == "settled"
            and hasattr(adapter, "mark_candidate")):
        adapter.mark_candidate(True)
    return candidate
