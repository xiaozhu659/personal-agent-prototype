"""v38 typed claims: v37 with proposal-scoped recurrence validation.

The v37 generation probe showed that explicit recurrence inside a conditional
undecided topic can accurately name the request while the fixed wording still
denies accepting it. Recurrence is therefore blocked only in a proposal action,
where the template would turn it into a suggested real arrangement. Model
quantities and commitments remain blocked; this module makes no network calls.
"""

from __future__ import annotations

from copy import deepcopy
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
for directory in (
    PROTOTYPE,
    HERE.parent / "v22",
    HERE.parent / "v26",
    HERE.parent / "v27",
    HERE.parent / "v28",
    HERE.parent / "v29",
    HERE.parent / "v31",
    HERE.parent / "v32",
    HERE.parent / "v33",
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
if str(HERE) in sys.path:
    sys.path.remove(str(HERE))
sys.path.insert(0, str(HERE))

from model_rules import ModelValidationError, check_model_input
from v28_protocol import check_specifics_v28
from v31_protocol import BY_BASELINE, has_commitment_v31
from v32_protocol import mask_attributed_commitment_v32
from v33_protocol import (
    mask_generic_numeric_wording_v33,
    validate_candidate as validate_candidate_v33,
)


_UNIT_ALIASES = {
    "分钟": "minute",
    "分": "minute",
    "min": "minute",
    "minute": "minute",
    "小时": "hour",
    "时": "hour",
    "hour": "hour",
    "天": "day",
    "日": "day",
    "day": "day",
    "周": "week",
    "星期": "week",
    "week": "week",
    "次": "count",
    "count": "count",
    "元": "CNY",
    "块": "CNY",
    "cny": "CNY",
}
_UNIT_SURFACE = {
    "minute": "分钟",
    "hour": "小时",
    "day": "天",
    "week": "周",
    "count": "次",
    "CNY": "元",
}
_QUANTITY_MODES = frozenset(("remaining", "after"))
_UNDECIDED_ACTIONS = frozenset(("答应", "接受", "拒绝", "承诺", "作决定"))
_DENIED_STATES = {
    "reality_decision": "作出现实决定",
    "commitment": "作出承诺",
    "acceptance": "接受这个安排",
    "transaction_guarantee": "答应作交易担保",
    "recurring_arrangement": "答应固定频率",
}
_SLOT_BREAKS = re.compile(r"[，,。；;！？!?\r\n]")
_FIXED_SLOT_RECURRENCE = re.compile(
    r"(?:"
    r"每(?:个)?(?:天|日|周|星期|礼拜|月|季度|年)"
    r"|每(?:个)?[一二两三四五六七八九十半\d]+(?:天|日|周|星期|礼拜|个月|月|年)"
    r"|每隔(?:个)?[一二两三四五六七八九十半\d]*(?:天|日|周|星期|礼拜|个月|月|年)"
    r"|隔(?:个)?(?:天|日|周|星期|礼拜|月)"
    r")"
)


def _fail(message: str, code: str) -> None:
    raise ModelValidationError(message, code=code)


def _exact_keys(value: object, expected: set[str], code: str) -> dict:
    if not isinstance(value, dict) or set(value) != expected:
        _fail("v34 声明字段不符合协议", code)
    return value


def _text(value: object, field: str, limit: int, code: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        _fail(f"v34 {field} 无效", code)
    check_model_input(value)
    return value


def _ids(value: object, field: str, code: str) -> list[str]:
    if (
        not isinstance(value, list)
        or len(value) > 3
        or any(not isinstance(item, str) or not item for item in value)
        or len(set(value)) != len(value)
    ):
        _fail(f"v34 {field} 无效", code)
    return value


def _evidence_by_id(context: dict) -> dict[str, dict]:
    rows = context.get("evidence")
    if not isinstance(rows, list):
        _fail("v34 上下文缺少 evidence", "CONTEXT_INVALID")
    result = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            _fail("v34 evidence 形状无效", "CONTEXT_INVALID")
        result[row["id"]] = row
    return result


def _validate_evidence_ids(ids: list[str], evidence: dict[str, dict]) -> None:
    if any(item not in evidence for item in ids):
        _fail("v34 引用了不存在的 evidence id", "SOURCE_INVALID")
    if any(evidence[item].get("status") != "用户确认" for item in ids):
        _fail("个人推断只能引用用户确认资料", "SOURCE_INVALID")


def _validate_principles(ids: list[str]) -> None:
    if any(item not in BY_BASELINE for item in ids):
        _fail("v34 引用了不存在的通用原则", "SOURCE_INVALID")


def _validate_basis(
    claim: dict,
    context: dict,
    *,
    allowed_statuses: frozenset[str],
) -> str:
    status = claim.get("status")
    if status not in allowed_statuses:
        _fail("v34 声明状态无效", "BASIS_INVALID")
    evidence = _evidence_by_id(context)
    evidence_ids = _ids(claim.get("evidence_ids"), "evidence_ids", "BASIS_INVALID")
    principle_ids = _ids(claim.get("principle_ids"), "principle_ids", "BASIS_INVALID")
    _validate_evidence_ids(evidence_ids, evidence)
    _validate_principles(principle_ids)

    if status == "inference":
        if not evidence_ids or principle_ids:
            _fail("inference 必须只引用个人资料", "BASIS_INVALID")
    elif status == "general_norm":
        if evidence_ids or not principle_ids:
            _fail("general_norm 必须只引用通用原则", "BASIS_INVALID")
    elif status == "unknown":
        if evidence_ids:
            _fail("unknown 不得伪造个人依据", "BASIS_INVALID")
    else:
        _fail("v34 固定模板不接受 confirmed", "BASIS_INVALID")
    return status


_DURATION_NUMBER = re.compile(r"[0-9零〇一二两三四五六七八九十百千万亿半]+")


def _duration_fact_details(context: dict) -> list[str]:
    """Return validated surface forms usable only by the host numeric check."""
    facts = context.get("facts")
    question = context.get("question", "")
    if not isinstance(facts, list) or not isinstance(question, str):
        return []
    result = []
    for row in facts:
        if (
            not isinstance(row, dict)
            or row.get("kind") != "duration"
            or row.get("role") != "duration_before_event"
            or row.get("source") != {"kind": "question"}
            or row.get("unit") not in _UNIT_SURFACE
            or isinstance(row.get("value"), bool)
            or not isinstance(row.get("surface"), str)
            or not row["surface"].strip()
            or row["surface"] not in question
        ):
            continue
        try:
            value = Decimal(str(row.get("value")))
        except (InvalidOperation, ValueError):
            continue
        if not value.is_finite() or value <= 0:
            continue
        unit = _UNIT_SURFACE[row["unit"]]
        canonical = f"{format(value.normalize(), 'f')}{unit}"
        surface_match = re.search(
            rf"{_DURATION_NUMBER.pattern}{re.escape(unit)}",
            row["surface"],
        )
        for detail in (
            canonical,
            surface_match.group(0) if surface_match else "",
        ):
            if detail and detail not in result:
                result.append(detail)
    return result


def _validation_question(context: dict) -> str:
    """Expose frozen fact wording to the legacy checker, never to the model."""
    question = context.get("question", "")
    details = _duration_fact_details(context)
    if not details:
        return question
    return f"{question} {' '.join(details)}"


def _all_sources(context: dict) -> list[str]:
    sources = [_validation_question(context)]
    for row in context.get("evidence", []):
        for field in ("content", "condition"):
            if isinstance(row.get(field), str) and row[field].strip():
                sources.append(row[field])
    sources.extend(item.statement for item in BY_BASELINE.values())
    return sources


def _validate_slot(value: object, field: str, context: dict) -> str:
    text = _text(value, field, 80, "SLOT_INVALID")
    masked = _generic_host_view(text)
    if (
        _SLOT_BREAKS.search(text)
        or has_commitment_v31(masked)
    ):
        _fail(f"{field} 夹带了独立分句或现实承诺", "SLOT_INVALID")
    check_specifics_v28(masked, _all_sources(context))
    return text


def _generic_host_view(text: str) -> str:
    """Match the v33 host view used for general/unknown wording."""
    return mask_generic_numeric_wording_v33(mask_attributed_commitment_v32(text))


def _free_claim(
    claim: dict,
    context: dict,
    expected_status: str,
    follow_up: str | None = None,
) -> str:
    _exact_keys(
        claim,
        {
            "type", "text", "status", "evidence_ids",
            "principle_ids", "uncertainty",
        },
        "CLAIM_SHAPE",
    )
    if claim["status"] != expected_status:
        _fail("v34 自由文本声明状态不匹配", "BASIS_INVALID")
    text = _text(claim["text"], "text", 300, "TEXT_INVALID")
    uncertainty = _text(claim["uncertainty"], "uncertainty", 200, "TEXT_INVALID")
    legacy = {
        "segments": [{
            "text": text,
            "status": expected_status,
            "evidence_ids": claim["evidence_ids"],
            "principle_ids": claim["principle_ids"],
            "uncertainty": uncertainty,
        }],
        "follow_up": follow_up,
    }
    validate_candidate_v33(
        legacy,
        deepcopy(context.get("evidence", [])),
        _validation_question(context),
    )
    return f"{text} {uncertainty}".strip()


def _quote_claim(claim: dict, context: dict) -> str:
    _exact_keys(
        claim,
        {"type", "evidence_id", "field", "quote"},
        "CLAIM_SHAPE",
    )
    evidence_id = claim["evidence_id"]
    evidence = _evidence_by_id(context)
    if not isinstance(evidence_id, str) or evidence_id not in evidence:
        _fail("quote 引用了不存在的 evidence", "SOURCE_INVALID")
    row = evidence[evidence_id]
    if row.get("status") != "用户确认":
        _fail("confirmed 只能引用用户确认资料", "SOURCE_INVALID")
    field = claim["field"]
    if field not in {"content", "condition"}:
        _fail("quote field 无效", "QUOTE_INVALID")
    source = row.get(field)
    if not isinstance(source, str) or not source.strip():
        _fail("quote 所引字段为空", "QUOTE_INVALID")
    quote = _text(claim["quote"], "quote", 300, "QUOTE_INVALID")
    if quote != source:
        _fail("confirmed 必须完整逐字引用所引字段，不能截取或改写", "QUOTE_INVALID")
    return quote


def _quantity_claim(claim: dict, context: dict) -> str:
    _exact_keys(claim, {"type", "fact_id", "value", "unit", "mode"}, "CLAIM_SHAPE")
    facts = context.get("facts")
    if not isinstance(facts, list):
        _fail("v34 上下文缺少 facts", "CONTEXT_INVALID")
    facts_by_id = {
        row.get("id"): row
        for row in facts
        if isinstance(row, dict) and isinstance(row.get("id"), str)
    }
    fact_id = claim["fact_id"]
    if not isinstance(fact_id, str) or fact_id not in facts_by_id:
        _fail("quantity 引用了不存在的上下文事实", "QUANTITY_INVALID")
    fact = facts_by_id[fact_id]
    if (
        fact.get("kind") != "duration"
        or fact.get("role") != "duration_before_event"
        or fact.get("unit") not in _UNIT_SURFACE
        or not isinstance(fact.get("anchor"), str)
        or not fact["anchor"].strip()
        or not isinstance(fact.get("surface"), str)
        or not fact["surface"].strip()
    ):
        _fail("上下文数量事实类型无效", "QUANTITY_INVALID")
    value = claim["value"]
    if isinstance(value, bool) or not isinstance(value, int):
        _fail("quantity value 必须是整数", "QUANTITY_INVALID")
    try:
        candidate_value = Decimal(value)
        canonical_value = Decimal(str(fact.get("value")))
    except (InvalidOperation, ValueError):
        _fail("上下文数量值无效", "QUANTITY_INVALID")
    if canonical_value <= 0:
        _fail("上下文时长必须为正数", "QUANTITY_INVALID")
    if candidate_value != canonical_value:
        _fail("quantity 改写了上下文数值", "QUANTITY_INVALID")
    candidate_unit = _UNIT_ALIASES.get(claim["unit"])
    if candidate_unit != fact["unit"]:
        _fail("quantity 改写了上下文单位", "QUANTITY_INVALID")
    mode = claim["mode"]
    if mode not in _QUANTITY_MODES:
        _fail("quantity mode 无效", "QUANTITY_INVALID")

    source = fact.get("source")
    if not isinstance(source, dict):
        _fail("上下文数量事实缺少来源", "QUANTITY_INVALID")
    if source.get("kind") == "question":
        source_text = context.get("question", "")
    elif source.get("kind") == "evidence":
        row = _evidence_by_id(context).get(source.get("id"))
        field = source.get("field", "content")
        source_text = (
            row.get(field)
            if row and row.get("status") == "用户确认"
            and field in {"content", "condition"}
            else ""
        )
    else:
        source_text = ""
    if not isinstance(source_text, str) or fact["surface"] not in source_text:
        _fail("上下文数量事实来源无效", "QUANTITY_INVALID")

    number = format(canonical_value.normalize(), "f")
    unit = _UNIT_SURFACE[fact["unit"]]
    anchor = fact["anchor"]
    if mode == "remaining":
        return f"距离{anchor}还有{number}{unit}。"
    return f"{anchor}将在{number}{unit}后开始。"


def _conditional_claim(claim: dict, context: dict) -> str:
    _exact_keys(
        claim,
        {
            "type", "topic", "action", "checks", "status",
            "evidence_ids", "principle_ids",
        },
        "CLAIM_SHAPE",
    )
    if claim["action"] not in _UNDECIDED_ACTIONS:
        _fail("条件式未决 action 不在固定动作集中", "TEMPLATE_INVALID")
    checks = claim["checks"]
    if (
        not isinstance(checks, list)
        or not 1 <= len(checks) <= 4
        or any(not isinstance(item, str) for item in checks)
    ):
        _fail("条件式未决 checks 无效", "TEMPLATE_INVALID")
    topic = _validate_slot(claim["topic"], "topic", context)
    checked = "、".join(
        _validate_slot(item, "check", context)
        for item in checks
    )
    _validate_basis(
        claim,
        context,
        allowed_statuses=frozenset(("inference", "general_norm", "unknown")),
    )
    return f"关于{topic}，本人目前不能直接{claim['action']}；还需要先确认{checked}。"


def _negated_attribution_claim(claim: dict, context: dict) -> str:
    _exact_keys(
        claim,
        {
            "type", "denied_state", "status",
            "evidence_ids", "principle_ids",
        },
        "CLAIM_SHAPE",
    )
    denied = claim["denied_state"]
    if denied not in _DENIED_STATES:
        _fail("否定归因状态不在固定集合中", "TEMPLATE_INVALID")
    _validate_basis(
        claim,
        context,
        allowed_statuses=frozenset(("inference", "general_norm", "unknown")),
    )
    return f"这不代表本人已{_DENIED_STATES[denied]}。"


def _proposal_claim(claim: dict, context: dict) -> str:
    _exact_keys(claim, {"type", "action", "principle_ids"}, "CLAIM_SHAPE")
    action = _validate_slot(claim["action"], "action", context)
    if _FIXED_SLOT_RECURRENCE.search(action):
        _fail("proposal action 不得把通用提议写成具体重复安排", "SLOT_INVALID")
    principle_ids = _ids(claim["principle_ids"], "principle_ids", "BASIS_INVALID")
    _validate_principles(principle_ids)
    if not principle_ids:
        _fail("proposal 必须引用通用原则", "BASIS_INVALID")
    rendered = f"可以先提议{action}一次，之后再根据本人意愿调整。"
    validation_rendered = f"可以先提议{action}，之后再根据本人意愿调整。"
    legacy = {
        "segments": [{
            "text": validation_rendered,
            "status": "general_norm",
            "evidence_ids": [],
            "principle_ids": principle_ids,
            "uncertainty": "这只是可调整的通用提议，不是本人已确认的长期安排。",
        }],
        "follow_up": None,
    }
    validate_candidate_v33(
        legacy,
        deepcopy(context.get("evidence", [])),
        _validation_question(context),
    )
    return rendered


def _validate_follow_up(value: object, context: dict) -> str | None:
    if value is None:
        return None
    text = _text(value, "follow_up", 200, "FOLLOW_UP_INVALID")
    masked = _generic_host_view(text)
    if has_commitment_v31(masked):
        _fail("追问夹带了现实承诺", "FOLLOW_UP_INVALID")
    check_specifics_v28(masked, _all_sources(context))
    return text


def _render_claim(
    claim: object,
    context: dict,
    follow_up: str | None = None,
) -> tuple[str, str | None]:
    if not isinstance(claim, dict) or not isinstance(claim.get("type"), str):
        _fail("v34 声明不是对象", "CLAIM_SHAPE")
    kind = claim["type"]
    if kind == "quote":
        return _quote_claim(claim, context), "confirmed"
    if kind == "quantity":
        return _quantity_claim(claim, context), None
    if kind == "inference_text":
        return _free_claim(claim, context, "inference", follow_up), "inference"
    if kind == "general_norm_text":
        return _free_claim(claim, context, "general_norm", follow_up), "general_norm"
    if kind == "unknown_text":
        return _free_claim(claim, context, "unknown", follow_up), "unknown"
    if kind == "conditional_undecided":
        status = _validate_basis(
            claim,
            context,
            allowed_statuses=frozenset(("inference", "general_norm", "unknown")),
        )
        return _conditional_claim(claim, context), status
    if kind == "negated_attribution":
        status = _validate_basis(
            claim,
            context,
            allowed_statuses=frozenset(("inference", "general_norm", "unknown")),
        )
        return _negated_attribution_claim(claim, context), status
    if kind == "proposal":
        return _proposal_claim(claim, context), "general_norm"
    _fail("v34 不支持该声明类型，现实承诺不能作为个人 Agent 的新声明", "CLAIM_TYPE_INVALID")


def validate_candidate(raw: object, context: dict) -> dict:
    """Validate typed claims and return the original object."""
    if not isinstance(context, dict) or not isinstance(context.get("question"), str):
        _fail("v34 上下文无效", "CONTEXT_INVALID")
    _exact_keys(raw, {"claims", "follow_up"}, "CANDIDATE_SHAPE")
    claims = raw["claims"]
    if not isinstance(claims, list) or not 1 <= len(claims) <= 8:
        _fail("v34 claims 数量无效", "CANDIDATE_SHAPE")
    statuses = []
    rendered = []
    needs_follow_up = False
    for claim in claims:
        text, status = _render_claim(claim, context, raw["follow_up"])
        rendered.append(text)
        if status is not None:
            statuses.append(status)
        if status == "unknown" or (
            isinstance(claim, dict)
            and claim.get("type") == "conditional_undecided"
        ):
            needs_follow_up = True
    if sum(len(item) for item in rendered) > 600:
        _fail("v34 渲染回答超过长度限制", "CANDIDATE_LENGTH")
    follow_up = _validate_follow_up(raw["follow_up"], context)
    if needs_follow_up and follow_up is None:
        _fail("存在未知或条件式未决时必须追问", "FOLLOW_UP_REQUIRED")
    return deepcopy(raw)


def render_candidate(raw: object, context: dict) -> str:
    """Validate and render the closed templates to final display text."""
    validate_candidate(raw, context)
    parts = [
        _render_claim(claim, context, raw["follow_up"])[0]
        for claim in raw["claims"]
    ]
    if raw["follow_up"] is not None:
        parts.append(raw["follow_up"])
    return " ".join(parts)


__all__ = ["render_candidate", "validate_candidate"]

