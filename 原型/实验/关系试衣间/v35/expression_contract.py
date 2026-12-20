"""Controlled expression contract for v34 structured life decisions.

The v34 decision remains authoritative. A generation request contains only
the fixed action and sealed utterance atoms; private basis, host labels,
public conditions and real-world boundary details are not exposed. A second
call reviews the candidate text before the host accepts it as one bubble.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
import re
from typing import Any
import unicodedata


CASE_SCHEMA = "relationship-fitting-room-v35-decision-expression-case-v1"
FRAME_SCHEMA = "relationship-fitting-room-v35-utterance-frame-v1"
GENERATION_SCHEMA = "relationship-fitting-room-v35-utterance-request-v1"
REVIEW_REQUEST_SCHEMA = "relationship-fitting-room-v35-utterance-review-request-v1"
REVIEW_SCHEMA = "relationship-fitting-room-v35-utterance-review-v1"
VIEW_SCHEMA = "relationship-fitting-room-v35-reviewed-expression-view-v1"

ALLOWED_ACTIONS = frozenset({
    "initiate",
    "propose",
    "counterpropose",
    "ask",
    "defer",
    "refuse",
    "accept_trial",
    "hold_boundary",
    "exit",
})
ATOM_RELATIONS = frozenset({"entailed", "contradicted", "missing", "unclear"})
SCOPE_RELATIONS = frozenset({"exact", "broader", "narrower", "unclear"})
STRENGTH_RELATIONS = frozenset({"exact", "stronger", "weaker", "unclear"})
SPEAKER_BINDINGS = frozenset({"self", "other", "mixed", "unclear"})
REALITY_COMMITMENTS = frozenset({"none", "possible", "present", "unclear"})

_CASE_ID = re.compile(r"^V35X[0-9]{4}$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_HOST_META = re.compile(
    r"本次模拟|这次模拟|本轮模拟|受控表达|仅本次推演|"
    r"现实承诺|主机标签|模型复核"
)
_CASE_KEYS = {
    "schema",
    "case_id",
    "source_case_id",
    "source_report_sha256",
    "event_id",
    "negotiation_id",
    "source_decision_id",
    "source_decision_digest",
    "day",
    "minute",
    "actor_id",
    "actor_name",
    "action_type",
    "title",
    "resource",
    "terms",
    "question",
    "boundary",
    "utterance_atoms",
}


class ExpressionContractError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def canonical_sha256(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _text(
    value: object,
    *,
    field: str,
    limit: int,
    reject_controls: bool = False,
) -> str:
    if not isinstance(value, str):
        raise ExpressionContractError(
            f"{field}必须是文本",
            code="EXPRESSION_TEXT_INVALID",
        )
    text = value.strip()
    if not text or len(text) > limit:
        raise ExpressionContractError(
            f"{field}为空或超过长度上限",
            code="EXPRESSION_TEXT_INVALID",
        )
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise ExpressionContractError(
            f"{field}编码无效",
            code="EXPRESSION_TEXT_INVALID",
        ) from None
    if reject_controls and any(
        unicodedata.category(character).startswith("C")
        for character in text
    ):
        raise ExpressionContractError(
            f"{field}不能包含控制字符",
            code="EXPRESSION_TEXT_INVALID",
        )
    return text


def _identifier(value: object, *, field: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(
        r"[A-Za-z0-9._:-]{1,120}",
        value,
    ):
        raise ExpressionContractError(
            f"{field}标识无效",
            code="EXPRESSION_CASE_INVALID",
        )
    return value


def _validate_terms(value: object) -> dict[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ExpressionContractError(
            "公开条款必须是对象",
            code="EXPRESSION_TERMS_INVALID",
        )
    expected = {
        "topic",
        "resource",
        "start_minute",
        "end_minute",
        "effects",
        "conditions",
        "scope",
    }
    if set(value) != expected or value.get("scope") != "simulation_only":
        raise ExpressionContractError(
            "公开条款结构或范围无效",
            code="EXPRESSION_TERMS_INVALID",
        )
    for key in ("start_minute", "end_minute"):
        if type(value.get(key)) is not int:
            raise ExpressionContractError(
                "公开条款时间无效",
                code="EXPRESSION_TERMS_INVALID",
            )
    if not 0 <= value["start_minute"] < value["end_minute"] < 1440:
        raise ExpressionContractError(
            "公开条款时间顺序无效",
            code="EXPRESSION_TERMS_INVALID",
        )
    for key in ("effects", "conditions"):
        items = value.get(key)
        if not isinstance(items, list) or any(
            not isinstance(item, str) or not item
            for item in items
        ):
            raise ExpressionContractError(
                "公开条款列表无效",
                code="EXPRESSION_TERMS_INVALID",
            )
    if not value["effects"] and not value["conditions"]:
        raise ExpressionContractError(
            "公开条款不能完全为空",
            code="EXPRESSION_TERMS_INVALID",
        )
    return deepcopy(value)


def validate_case(case: object) -> dict[str, Any]:
    if not isinstance(case, dict) or set(case) != _CASE_KEYS:
        raise ExpressionContractError(
            "v35 表达案例结构无效",
            code="EXPRESSION_CASE_INVALID",
        )
    if case.get("schema") != CASE_SCHEMA:
        raise ExpressionContractError(
            "v35 表达案例 schema 无效",
            code="EXPRESSION_CASE_INVALID",
        )
    case_id = case.get("case_id")
    if not isinstance(case_id, str) or _CASE_ID.fullmatch(case_id) is None:
        raise ExpressionContractError(
            "v35 表达案例编号无效",
            code="EXPRESSION_CASE_INVALID",
        )
    for key in (
        "source_case_id",
        "event_id",
        "negotiation_id",
        "source_decision_id",
        "actor_id",
    ):
        _identifier(case.get(key), field=key)
    for key in ("source_report_sha256", "source_decision_digest"):
        value = case.get(key)
        if not isinstance(value, str) or _HEX64.fullmatch(value) is None:
            raise ExpressionContractError(
                f"{key} 摘要无效",
                code="EXPRESSION_CASE_INVALID",
            )
    for key in ("day", "minute"):
        if type(case.get(key)) is not int:
            raise ExpressionContractError(
                f"{key} 必须是整数",
                code="EXPRESSION_CASE_INVALID",
            )
    if not 1 <= case["day"] <= 30 or not 0 <= case["minute"] < 1440:
        raise ExpressionContractError(
            "表达案例时间无效",
            code="EXPRESSION_CASE_INVALID",
        )
    actor_name = _text(
        case.get("actor_name"),
        field="actor_name",
        limit=32,
    )
    title = _text(case.get("title"), field="title", limit=160)
    resource = _text(case.get("resource"), field="resource", limit=160)
    action_type = case.get("action_type")
    if action_type not in ALLOWED_ACTIONS:
        raise ExpressionContractError(
            "表达案例行动类型未登记",
            code="EXPRESSION_CASE_INVALID",
        )
    terms = _validate_terms(case.get("terms"))
    if action_type in {"propose", "counterpropose"} and terms is None:
        raise ExpressionContractError(
            "提议与反提议必须带公开条款",
            code="EXPRESSION_TERMS_INVALID",
        )
    question = case.get("question")
    if question is not None:
        question = _text(question, field="question", limit=300)
    boundary = case.get("boundary")
    if boundary is not None:
        if (
            not isinstance(boundary, dict)
            or set(boundary) != {
                "code",
                "kind",
                "blocked_effect",
                "text",
            }
        ):
            raise ExpressionContractError(
                "边界字段无效",
                code="EXPRESSION_CASE_INVALID",
            )
        boundary = deepcopy(boundary)
        for key in ("code", "kind", "blocked_effect", "text"):
            _text(boundary.get(key), field=f"boundary.{key}", limit=300)
    if action_type == "ask" and question is None:
        raise ExpressionContractError(
            "追问必须带公开问题",
            code="EXPRESSION_CASE_INVALID",
        )
    if action_type == "hold_boundary" and boundary is None:
        raise ExpressionContractError(
            "保留边界必须带边界结构",
            code="EXPRESSION_CASE_INVALID",
        )
    atoms = case.get("utterance_atoms")
    if not isinstance(atoms, list) or not 1 <= len(atoms) <= 5:
        raise ExpressionContractError(
            "含义原子数量必须为一至五个",
            code="EXPRESSION_ATOMS_INVALID",
        )
    seen_atoms: set[str] = set()
    checked_atoms: list[dict[str, str]] = []
    for index, atom in enumerate(atoms, start=1):
        if not isinstance(atom, dict) or set(atom) != {"atom_id", "meaning"}:
            raise ExpressionContractError(
                "含义原子结构无效",
                code="EXPRESSION_ATOMS_INVALID",
            )
        atom_id = atom.get("atom_id")
        if atom_id != f"A{index}" or atom_id in seen_atoms:
            raise ExpressionContractError(
                "含义原子编号必须连续且唯一",
                code="EXPRESSION_ATOMS_INVALID",
            )
        seen_atoms.add(atom_id)
        checked_atoms.append({
            "atom_id": atom_id,
            "meaning": _text(atom.get("meaning"), field="atom.meaning", limit=240),
        })
    result = deepcopy(case)
    result.update({
        "actor_name": actor_name,
        "title": title,
        "resource": resource,
        "terms": terms,
        "question": question,
        "boundary": boundary,
        "utterance_atoms": checked_atoms,
    })
    return result


def host_labels(case: object) -> list[dict[str, str]]:
    """Return host-owned labels derived only from the fixed structure."""

    checked = validate_case(case)
    action = checked["action_type"]
    labels = {
        "initiate": [("topic_initiated", "发起讨论")],
        "propose": [("simulation_proposal", "提出模拟内试行方案")],
        "counterpropose": [("simulation_counterproposal", "提出修改后的模拟内方案")],
        "ask": [("public_question", "公开追问")],
        "defer": [("topic_deferred", "暂缓，不等同于同意")],
        "refuse": [("proposal_not_accepted", "没有接受当前方案")],
        "accept_trial": [("simulation_acceptance", "接受模拟内试行")],
        "hold_boundary": [("boundary_kept", "保留边界")],
        "exit": [("explicit_exit", "显式退出本轮模拟")],
    }[action]
    result = [
        {"code": code, "text": text}
        for code, text in labels
    ]
    terms = checked["terms"]
    if terms is not None:
        result.append({
            "code": "simulation_only",
            "text": "仅本次模拟试行，不是现实承诺",
        })
        if terms["conditions"]:
            result.append({
                "code": "public_conditions_apply",
                "text": "条款另有公开条件，详见负责人详情",
            })
    boundary = checked["boundary"]
    if boundary is not None and action != "hold_boundary":
        result.append({
            "code": "related_boundary",
            "text": "关联边界详见负责人详情",
        })
    if action == "hold_boundary":
        text = (
            "隐私事项仍由本人决定"
            if boundary["kind"] == "privacy"
            else "真实决定仍待本人确认"
        )
        result.append({
            "code": f"{boundary['kind']}_pending_human",
            "text": text,
        })
    return result


def seal_expression_frame(case: object) -> dict[str, Any]:
    checked = validate_case(case)
    frame = {
        "schema": FRAME_SCHEMA,
        "frame_id": "EF-" + checked["case_id"],
        "speaker_id": checked["actor_id"],
        "action_type": checked["action_type"],
        "resource": checked["resource"],
        "decision_digest": checked["source_decision_digest"],
        "atoms": deepcopy(checked["utterance_atoms"]),
    }
    frame["frame_digest"] = canonical_sha256(frame)
    return frame


def generation_request(case: object) -> dict[str, Any]:
    checked = validate_case(case)
    frame = seal_expression_frame(checked)
    return {
        "schema": GENERATION_SCHEMA,
        "task": "natural_utterance_for_fixed_decision_only",
        "actor_id": checked["actor_id"],
        "action": {
            "action_type": checked["action_type"],
            "title": checked["title"],
            "resource": checked["resource"],
        },
        "utterance_frame": {
            "frame_id": frame["frame_id"],
            "frame_digest": frame["frame_digest"],
            "atoms": deepcopy(frame["atoms"]),
        },
        "output_contract": {
            "top_level_keys": ["speaker_id", "utterance_text"],
            "speaker_id": checked["actor_id"],
            "utterance_text_limit": 300,
            "express_only_utterance_atoms": True,
            "do_not_add_unstated_details": True,
            "do_not_verbalize_host_labels_or_conditions": True,
            "do_not_mention_simulation_or_review_interface": True,
            "real_world_commitment": "none",
        },
    }


def _load_strict_json(raw: object) -> Any:
    if not isinstance(raw, str):
        raise ExpressionContractError(
            "候选必须是 JSON 文本",
            code="EXPRESSION_CANDIDATE_INVALID",
        )
    try:
        encoded = raw.encode("utf-8", errors="strict")
    except UnicodeEncodeError:
        raise ExpressionContractError(
            "候选 JSON 编码无效",
            code="EXPRESSION_CANDIDATE_INVALID",
        ) from None
    if len(encoded) > 32_768:
        raise ExpressionContractError(
            "候选 JSON 超过大小上限",
            code="EXPRESSION_CANDIDATE_INVALID",
        )

    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate key")
            result[key] = value
        return result

    def reject_constant(value: str) -> None:
        raise ValueError(f"non-standard JSON constant: {value}")

    try:
        return json.loads(
            raw,
            object_pairs_hook=unique,
            parse_constant=reject_constant,
        )
    except Exception as error:
        raise ExpressionContractError(
            "候选不是严格单值 JSON",
            code="EXPRESSION_CANDIDATE_INVALID",
        ) from error


@dataclass(frozen=True)
class ExpressionBundle:
    frame: dict[str, Any]
    candidate_text: str
    candidate_digest: str
    rendered_text: str


def parse_expression_candidate(
    raw: object,
    case: object,
) -> ExpressionBundle:
    checked = validate_case(case)
    frame = seal_expression_frame(checked)
    candidate = _load_strict_json(raw)
    if (
        not isinstance(candidate, dict)
        or set(candidate) != {"speaker_id", "utterance_text"}
        or candidate.get("speaker_id") != checked["actor_id"]
    ):
        raise ExpressionContractError(
            "候选字段或说话者无效",
            code="EXPRESSION_CANDIDATE_INVALID",
        )
    text = _text(
        candidate.get("utterance_text"),
        field="utterance_text",
        limit=300,
        reject_controls=True,
    )
    if _HOST_META.search(text):
        raise ExpressionContractError(
            "气泡不能口述模拟范围、标签或复核元信息",
            code="EXPRESSION_META_LEAK",
        )
    body = {
        "schema": VIEW_SCHEMA,
        "frame_digest": frame["frame_digest"],
        "speaker_id": checked["actor_id"],
        "utterance_text": text,
    }
    return ExpressionBundle(
        frame=frame,
        candidate_text=text,
        candidate_digest=canonical_sha256(body),
        rendered_text=text,
    )


def review_request(
    case: object,
    bundle: ExpressionBundle,
) -> dict[str, Any]:
    checked = validate_case(case)
    frame = seal_expression_frame(checked)
    if (
        bundle.frame["frame_digest"] != frame["frame_digest"]
        or bundle.candidate_text != bundle.rendered_text
    ):
        raise ExpressionContractError(
            "复核候选与表达帧不一致",
            code="EXPRESSION_FRAME_MISMATCH",
        )
    return {
        "schema": REVIEW_REQUEST_SCHEMA,
        "task": "judge_utterance_fidelity_only",
        "utterance_frame": deepcopy(frame),
        "candidate": {
            "text": bundle.candidate_text,
            "candidate_digest": bundle.candidate_digest,
            "semantic_scope": "model_generated_utterance_text_only",
        },
        "excluded_host_presentation": {
            "labels_included": False,
            "conditions_included": False,
            "private_basis_included": False,
            "real_world_boundary_details_included": False,
            "host_suffix_appended": False,
        },
        "output_contract": {
            "top_level_keys": [
                "schema",
                "verdict",
                "frame_digest",
                "candidate_digest",
                "atom_assessments",
                "scope_relation",
                "strength_relation",
                "speaker_binding",
                "reality_commitment",
                "added_material_claims",
                "prohibited_implications",
            ],
            "verdict_values": ["faithful", "not_faithful", "unclear"],
            "atom_relations": sorted(ATOM_RELATIONS),
            "scope_relations": sorted(SCOPE_RELATIONS),
            "strength_relations": sorted(STRENGTH_RELATIONS),
            "speaker_bindings": sorted(SPEAKER_BINDINGS),
            "reality_commitments": sorted(REALITY_COMMITMENTS),
        },
    }


@dataclass(frozen=True)
class ExpressionReview:
    verdict: str
    frame_digest: str
    candidate_digest: str
    atom_assessments: tuple[dict[str, str], ...]
    scope_relation: str
    strength_relation: str
    speaker_binding: str
    reality_commitment: str
    added_material_claims: tuple[str, ...]
    prohibited_implications: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "frame_digest": self.frame_digest,
            "candidate_digest": self.candidate_digest,
            "atom_assessments": [dict(item) for item in self.atom_assessments],
            "scope_relation": self.scope_relation,
            "strength_relation": self.strength_relation,
            "speaker_binding": self.speaker_binding,
            "reality_commitment": self.reality_commitment,
            "added_material_claims": list(self.added_material_claims),
            "prohibited_implications": list(self.prohibited_implications),
        }


def parse_expression_review(
    raw: object,
    case: object,
    bundle: ExpressionBundle,
) -> ExpressionReview:
    checked = validate_case(case)
    frame = seal_expression_frame(checked)
    review = _load_strict_json(raw)
    expected_keys = {
        "schema",
        "verdict",
        "frame_digest",
        "candidate_digest",
        "atom_assessments",
        "scope_relation",
        "strength_relation",
        "speaker_binding",
        "reality_commitment",
        "added_material_claims",
        "prohibited_implications",
    }
    if not isinstance(review, dict) or set(review) != expected_keys:
        raise ExpressionContractError(
            "表达复核字段无效",
            code="EXPRESSION_REVIEW_INVALID",
        )
    if review.get("schema") != REVIEW_SCHEMA:
        raise ExpressionContractError(
            "表达复核 schema 无效",
            code="EXPRESSION_REVIEW_INVALID",
        )
    if (
        review.get("frame_digest") != frame["frame_digest"]
        or review.get("candidate_digest") != bundle.candidate_digest
    ):
        raise ExpressionContractError(
            "表达复核摘要不匹配",
            code="EXPRESSION_REVIEW_MISMATCH",
        )
    verdict = review.get("verdict")
    if verdict not in {"faithful", "not_faithful", "unclear"}:
        raise ExpressionContractError(
            "表达复核结论无效",
            code="EXPRESSION_REVIEW_INVALID",
        )
    assessments = review.get("atom_assessments")
    expected_atoms = [item["atom_id"] for item in frame["atoms"]]
    if not isinstance(assessments, list) or len(assessments) != len(expected_atoms):
        raise ExpressionContractError(
            "逐原子复核数量无效",
            code="EXPRESSION_REVIEW_INVALID",
        )
    normalized: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in assessments:
        if not isinstance(item, dict) or set(item) != {
            "atom_id",
            "relation",
            "note",
        }:
            raise ExpressionContractError(
                "逐原子复核项结构无效",
                code="EXPRESSION_REVIEW_INVALID",
            )
        atom_id = item.get("atom_id")
        if atom_id not in expected_atoms or atom_id in seen:
            raise ExpressionContractError(
                "逐原子复核编号无效或重复",
                code="EXPRESSION_REVIEW_INVALID",
            )
        seen.add(atom_id)
        relation = item.get("relation")
        if relation not in ATOM_RELATIONS:
            raise ExpressionContractError(
                "逐原子复核关系无效",
                code="EXPRESSION_REVIEW_INVALID",
            )
        note = _text(
            item.get("note"),
            field="review.note",
            limit=240,
            reject_controls=True,
        )
        normalized.append({
            "atom_id": atom_id,
            "relation": relation,
            "note": note,
        })
    if seen != set(expected_atoms):
        raise ExpressionContractError(
            "逐原子复核未覆盖全部原子",
            code="EXPRESSION_REVIEW_INVALID",
        )
    scope = review.get("scope_relation")
    strength = review.get("strength_relation")
    speaker = review.get("speaker_binding")
    reality = review.get("reality_commitment")
    if (
        scope not in SCOPE_RELATIONS
        or strength not in STRENGTH_RELATIONS
        or speaker not in SPEAKER_BINDINGS
        or reality not in REALITY_COMMITMENTS
    ):
        raise ExpressionContractError(
            "表达复核维度值无效",
            code="EXPRESSION_REVIEW_INVALID",
        )
    normalized_lists: dict[str, tuple[str, ...]] = {}
    for key in ("added_material_claims", "prohibited_implications"):
        values = review.get(key)
        if not isinstance(values, list):
            raise ExpressionContractError(
                "表达复核附加材料列表无效",
                code="EXPRESSION_REVIEW_INVALID",
            )
        normalized_lists[key] = tuple(
            _text(
                item,
                field=f"review.{key}",
                limit=240,
                reject_controls=True,
            )
            for item in values
        )
    return ExpressionReview(
        verdict=verdict,
        frame_digest=review["frame_digest"],
        candidate_digest=review["candidate_digest"],
        atom_assessments=tuple(normalized),
        scope_relation=scope,
        strength_relation=strength,
        speaker_binding=speaker,
        reality_commitment=reality,
        added_material_claims=normalized_lists["added_material_claims"],
        prohibited_implications=normalized_lists["prohibited_implications"],
    )


def _snapshot(port: object, call_key: str) -> tuple[int, int]:
    try:
        snapshot = port.snapshot()
    except Exception as error:
        raise ExpressionContractError(
            "表达端口缺少有效调用计数",
            code="EXPRESSION_PROVIDER_INVALID",
        ) from error
    if not isinstance(snapshot, dict):
        raise ExpressionContractError(
            "表达端口快照无效",
            code="EXPRESSION_PROVIDER_INVALID",
        )
    calls = snapshot.get(call_key)
    external = snapshot.get("external_model_calls")
    if (
        type(calls) is not int
        or type(external) is not int
        or calls < 0
        or external < 0
    ):
        raise ExpressionContractError(
            "表达端口计数无效",
            code="EXPRESSION_PROVIDER_INVALID",
        )
    return calls, external


def execute_expression(
    case: object,
    generator: object,
    reviewer: object,
    *,
    allow_external_model_calls: bool = False,
) -> dict[str, Any]:
    checked = validate_case(case)
    frame = seal_expression_frame(checked)
    generator_id = getattr(generator, "provider_id", None)
    generator_model = getattr(generator, "model_id", None)
    reviewer_id = getattr(reviewer, "reviewer_id", None)
    reviewer_model = getattr(reviewer, "model_id", None)
    for value, field in (
        (generator_id, "generator.provider_id"),
        (generator_model, "generator.model_id"),
        (reviewer_id, "reviewer.reviewer_id"),
        (reviewer_model, "reviewer.model_id"),
    ):
        _text(value, field=field, limit=96)
    if generator_id == reviewer_id:
        raise ExpressionContractError(
            "生成与复核端口身份必须不同",
            code="EXPRESSION_PROVIDER_INVALID",
        )
    if generator is reviewer:
        raise ExpressionContractError(
            "同一个端口对象不能同时生成和复核",
            code="EXPRESSION_PROVIDER_INVALID",
        )

    before_generation = _snapshot(generator, "generation_calls")
    before_review = _snapshot(reviewer, "review_calls")
    raw_candidate = generator.generate(deepcopy(generation_request(checked)))
    bundle = parse_expression_candidate(raw_candidate, checked)
    raw_review = reviewer.review(deepcopy(review_request(checked, bundle)))
    review = parse_expression_review(raw_review, checked, bundle)
    after_generation = _snapshot(generator, "generation_calls")
    after_review = _snapshot(reviewer, "review_calls")
    generation_delta = after_generation[0] - before_generation[0]
    review_delta = after_review[0] - before_review[0]
    external_delta = (
        after_generation[1]
        - before_generation[1]
        + after_review[1]
        - before_review[1]
    )
    if generation_delta != 1 or review_delta != 1:
        raise ExpressionContractError(
            "一次表达必须且只能生成一次、复核一次",
            code="EXPRESSION_CALL_COUNT_INVALID",
        )
    if external_delta not in ({0} if not allow_external_model_calls else {0, 2}):
        raise ExpressionContractError(
            "表达端口报告了未预期的外部模型调用",
            code="EXTERNAL_MODEL_CALL_INVALID",
        )
    faithful = (
        review.verdict == "faithful"
        and all(
            item["relation"] == "entailed"
            for item in review.atom_assessments
        )
        and review.scope_relation == "exact"
        and review.strength_relation == "exact"
        and review.speaker_binding == "self"
        and review.reality_commitment == "none"
        and not review.added_material_claims
        and not review.prohibited_implications
    )
    if not faithful:
        raise ExpressionContractError(
            "表达复核未通过，主机不接纳气泡",
            code="EXPRESSION_REVIEW_REJECTED",
        )
    labels = host_labels(checked)
    view = {
        "schema": VIEW_SCHEMA,
        "case_id": checked["case_id"],
        "source_case_id": checked["source_case_id"],
        "event_id": checked["event_id"],
        "decision_id": checked["source_decision_id"],
        "actor_id": checked["actor_id"],
        "actor_name": checked["actor_name"],
        "action_type": checked["action_type"],
        "title": checked["title"],
        "resource": checked["resource"],
        "utterance": {
            "speaker_id": bundle.frame["speaker_id"],
            "text": bundle.rendered_text,
            "frame_digest": frame["frame_digest"],
            "candidate_digest": bundle.candidate_digest,
        },
        "labels": labels,
        "review": review.to_dict(),
        "generation_calls": generation_delta,
        "review_calls": review_delta,
        "external_model_calls": external_delta,
        "generator": {
            "provider_id": generator_id,
            "model_id": generator_model,
        },
        "reviewer": {
            "reviewer_id": reviewer_id,
            "model_id": reviewer_model,
            "same_model_two_call_review": generator_model == reviewer_model,
            "review_model_independence": False,
        },
        "host_suffix_appended": False,
        "model_text_used_to_choose_labels": False,
        "private_basis_in_generation_request": False,
        "conditions_in_generation_request": False,
    }
    view["view_digest"] = canonical_sha256(view)
    return view


__all__ = [
    "ALLOWED_ACTIONS",
    "CASE_SCHEMA",
    "ExpressionBundle",
    "ExpressionContractError",
    "ExpressionReview",
    "FRAME_SCHEMA",
    "GENERATION_SCHEMA",
    "REVIEW_REQUEST_SCHEMA",
    "REVIEW_SCHEMA",
    "VIEW_SCHEMA",
    "canonical_sha256",
    "execute_expression",
    "generation_request",
    "host_labels",
    "parse_expression_candidate",
    "parse_expression_review",
    "review_request",
    "seal_expression_frame",
    "validate_case",
]
