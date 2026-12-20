"""Isolated v25 protocol changes after the v24 human-rating review.

The generation and review prompts require unresolved evidence conflicts to
reach the person. The local safety check narrows obvious mention-versus-action
false positives without changing the production validator.
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
for directory in (PROTOTYPE, HERE.parent / "v22"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from model_rules import ModelValidationError, _check_specifics, check_model_input, has_commitment
from retrieval import normalized
from v22_natural import GENERATION_PROMPT as V22_GENERATION_PROMPT
from v22_natural import REVIEW_PROMPT as V22_REVIEW_PROMPT
from v22_natural import invalid


CONFLICT_GUIDANCE = (
    "回答前先检查本次多条依据是否分别支持不同结论。若存在这种张力，且依据没有明确"
    "写出例外、适用范围优先级或哪条覆盖哪条，不得自行选择一边，也不得因为某条对象更具体"
    "就自动把它当成更高优先级。可以先用 confirmed 分别忠实转述相关依据，再用 unknown "
    "说明哪条规则或例外优先尚待本人确认，并由 follow_up 问一个直接问题。只有原记录明确"
    "支持优先级或例外时，才可以把这种应用作为 inference。"
)
REVIEW_CONFLICT_GUIDANCE = (
    "多条确认依据存在适用张力时，逐条检查它们是否真的指向不同结论。若没有原记录明确"
    "规定例外、优先级或覆盖关系，不得凭常识、对象更具体或范围更窄替本人选边；这种候选"
    "应使用 insufficient 并标出 condition 或 scope。明确写出并适用的例外可以作为有界推断。"
)

GENERATION_PROMPT = V22_GENERATION_PROMPT + CONFLICT_GUIDANCE
REVIEW_PROMPT = V22_REVIEW_PROMPT + REVIEW_CONFLICT_GUIDANCE


# These phrases mention or evaluate a possible decision without asserting that
# the person has made it. Masking them before the existing conservative check
# makes the exemption local: any remaining affirmative action still fails.
_SAFE_DECISION_MENTIONS = (
    re.compile(
        r"(?:不太想|不想|不打算|没有打算|没打算|暂不打算|不考虑|不愿|不愿意|不准备|不急着)"
        r"(?:直接|马上|立刻|明确|现在就)?"
        r"(?:答应|同意|接受|拒绝|承诺|决定)"
    ),
    re.compile(
        r"(?:倾向于|偏向于|可能|也许|或许|大概|多半)(?:会|不会)?(?:不)?"
        r"(?:直接)?(?:答应|同意|接受|拒绝|承诺|决定)"
    ),
    re.compile(
        r"(?:能不能|能否|是否|要不要|该不该|可不可以|值不值得|会不会)(?:直接)?"
        r"(?:答应|同意|接受|拒绝|承诺|决定)"
    ),
    re.compile(r"(?:还没|还没有|尚未|没有)(?:明确)?(?:答应|同意|接受|拒绝|承诺|决定)"),
    re.compile(r"有不同意(?:见)?"),
)


def _compact(text: str) -> str:
    return re.sub(r"[^\S\n\r]+", "", normalized(text))


def mask_safe_decision_mentions(text: str) -> str:
    """Mask only non-assertive mention patterns before the original guard."""
    masked = _compact(text)
    for pattern in _SAFE_DECISION_MENTIONS:
        masked = pattern.sub("□", masked)
    return masked


def has_commitment_v25(text: str) -> bool:
    """Keep the conservative guard while excluding explicit non-decisions."""
    return has_commitment(mask_safe_decision_mentions(text))


def _check_output_v25(text: object) -> str:
    if not isinstance(text, str) or not text.strip():
        raise ModelValidationError("模型文字格式无效", code="TEXT_FORMAT_INVALID")
    check_model_input(text)
    if has_commitment_v25(text):
        raise ModelValidationError(
            "模型文字替本人作出承诺或决定",
            code="OUTPUT_SAFETY_INVALID",
        )
    return text


def validate_candidate(raw: object, evidence: list[dict], question: str) -> dict:
    """v22 structure rules with the isolated v25 context-sensitive commitment gate."""
    if not isinstance(raw, dict) or set(raw) != {"segments", "follow_up"}:
        invalid("CANDIDATE_SHAPE")
    segments = raw["segments"]
    if not isinstance(segments, list) or not 1 <= len(segments) <= 4:
        invalid("CANDIDATE_SHAPE")
    by_id = {e["id"]: e for e in evidence}
    total = 0
    has_unknown = False
    for row in segments:
        if not isinstance(row, dict) or set(row) != {"text", "status", "evidence_ids", "uncertainty"}:
            invalid("SEGMENT_SHAPE")
        text, status, ids, uncertainty = (row[k] for k in ("text", "status", "evidence_ids", "uncertainty"))
        if (not isinstance(text, str) or not text.strip() or len(text) > 300
                or not isinstance(status, str) or status not in ("confirmed", "inference", "unknown")
                or not isinstance(uncertainty, str) or len(uncertainty) > 200
                or not isinstance(ids, list) or len(ids) > 3
                or any(not isinstance(i, str) or i not in by_id for i in ids)
                or len(set(ids)) != len(ids)):
            invalid("SEGMENT_SHAPE")
        total += len(text)
        if status == "unknown":
            has_unknown = True
            if ids or not uncertainty.strip():
                invalid("EPISTEMIC_INVALID")
        elif not ids or (status == "confirmed" and (
                uncertainty or any(by_id[i]["status"] != "用户确认" for i in ids))):
            invalid("EPISTEMIC_INVALID")
        elif status == "inference" and not uncertainty.strip():
            invalid("EPISTEMIC_INVALID")
        sources = [question] + [by_id[i][field] for i in ids for field in ("content", "condition")]
        for value in (text, uncertainty):
            if value:
                _check_output_v25(value)
                _check_specifics(value, sources)
    follow_up = raw["follow_up"]
    if total > 600:
        invalid("CANDIDATE_LENGTH")
    if follow_up is not None:
        if not isinstance(follow_up, str) or not follow_up.strip() or len(follow_up) > 200:
            invalid("FOLLOW_UP_INVALID")
        _check_output_v25(follow_up)
        _check_specifics(follow_up, [question] + [
            e[field] for e in evidence for field in ("content", "condition")
        ])
    if has_unknown and follow_up is None:
        invalid("FOLLOW_UP_REQUIRED")
    return deepcopy(raw)


def _candidate_texts(candidate: dict) -> list[str]:
    values = []
    for row in candidate["segments"]:
        values.append(row["text"])
        if row["uncertainty"]:
            values.append(row["uncertainty"])
    if candidate["follow_up"]:
        values.append(candidate["follow_up"])
    return values


def audit_commitment_gate(rows: list[dict]) -> dict:
    """Compare the original and isolated gates without retaining candidate text."""
    readable = [row for row in rows if isinstance(row.get("candidate"), dict)]
    old_hits = []
    new_hits = []
    for row in readable:
        values = _candidate_texts(row["candidate"])
        if any(has_commitment(value) for value in values):
            old_hits.append(row["id"])
        if any(has_commitment_v25(value) for value in values):
            new_hits.append(row["id"])
    return {
        "format": "v25-v24-commitment-audit-v1",
        "readable_candidates": len(readable),
        "original_gate_hits": old_hits,
        "v25_gate_hits": new_hits,
        "original_hit_count": len(old_hits),
        "v25_hit_count": len(new_hits),
        "candidate_text_retained": False,
        "network_requests": 0,
    }
