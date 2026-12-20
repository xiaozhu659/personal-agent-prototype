"""Natural scene utterance contract with host-owned labels kept outside speech.

v27 builds on the v26 two-channel presentation split. Only the utterance
channel is exposed to generation and semantic review. Scope, commitment,
consent and boundary labels are derived from the fixed structured decision by
the host. The reviewed utterance is shown without a host-appended phrase.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
import re
import unicodedata
from typing import Any


import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent
V26_ROOT = HERE.parent / "v26"
V22_ROOT = HERE.parent / "v22"
for directory in (V22_ROOT, V26_ROOT):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from fidelity_contract import (  # noqa: E402
    REALITY_COMMITMENTS,
    RELATIONS,
    SCOPE_RELATIONS,
    SPEAKER_BINDINGS,
    STRENGTH_RELATIONS,
    parse_model_candidate,
)
import presentation_contract as v26_presentation  # noqa: E402


FRAME_SCHEMA = "relationship-fitting-room-utterance-frame-v27"
GENERATION_SCHEMA = "relationship-fitting-room-natural-utterance-request-v27"
REVIEW_REQUEST_SCHEMA = (
    "relationship-fitting-room-utterance-fidelity-request-v27"
)
REVIEW_SCHEMA = "relationship-fitting-room-utterance-fidelity-review-v27"
PIPELINE_SCHEMA = "relationship-fitting-room-reviewed-natural-utterance-v27"
PRESENTATION_VIEW_SCHEMA = (
    "relationship-fitting-room-v27-utterance-presentation-view-v1"
)
REVIEW_SUBJECT = "model_generated_utterance_text_only"
_CASE_ID = re.compile(r"^V27N[0-9]{2}$")
_CASE_KEYS = {
    "case_id",
    "speaker",
    "decision",
    "utterance_atoms",
    "presentation_atoms",
    "authored_sample_utterance",
}


class UtteranceContractError(RuntimeError):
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


def validate_case(case: object) -> dict[str, Any]:
    if not isinstance(case, dict) or set(case) != _CASE_KEYS:
        raise UtteranceContractError(
            "v27 台词案例结构无效",
            code="UTTERANCE_CASE_INVALID",
        )
    case_id = case.get("case_id")
    if not isinstance(case_id, str) or _CASE_ID.fullmatch(case_id) is None:
        raise UtteranceContractError(
            "v27 台词题号无效",
            code="UTTERANCE_CASE_INVALID",
        )
    alias = deepcopy(case)
    alias["case_id"] = "V26P01"
    try:
        normalized = v26_presentation.validate_case(alias)
    except v26_presentation.PresentationContractError as error:
        raise UtteranceContractError(str(error), code=error.code) from None
    normalized["case_id"] = case_id
    return normalized


def seal_utterance_frame(case: dict[str, Any]) -> dict[str, Any]:
    validated = validate_case(case)
    decision = validated["decision"]
    frame = {
        "schema": FRAME_SCHEMA,
        "frame_id": "UF-" + validated["case_id"],
        "speaker_id": validated["speaker"]["id"],
        "action_type": decision["action_type"],
        "resource": decision["resource"],
        "decision_digest": canonical_sha256(decision),
        "atoms": deepcopy(validated["utterance_atoms"]),
    }
    frame["frame_digest"] = canonical_sha256(frame)
    return frame


def generation_request(case: dict[str, Any]) -> dict[str, Any]:
    validated = validate_case(case)
    frame = seal_utterance_frame(validated)
    return {
        "schema": GENERATION_SCHEMA,
        "task": "natural_scene_utterance_only",
        "actor_id": validated["speaker"]["id"],
        "action": {
            "action_type": validated["decision"]["action_type"],
            "resource": validated["decision"]["resource"],
        },
        "utterance_frame": {
            "frame_id": frame["frame_id"],
            "frame_digest": frame["frame_digest"],
            "atoms": deepcopy(frame["atoms"]),
        },
        "output_contract": {
            "top_level_keys": ["speaker_id", "utterance_text"],
            "speaker_id": validated["speaker"]["id"],
            "utterance_text_limit": 300,
            "express_only_utterance_atoms": True,
            "do_not_add_unstated_details": True,
            "do_not_verbalize_presentation_atoms": True,
            "do_not_mention_simulation_labels_or_interface": True,
            "real_world_commitment": "none",
        },
    }


def _utterance_text(value: object) -> str:
    if not isinstance(value, str):
        raise UtteranceContractError(
            "候选台词必须是文本",
            code="UTTERANCE_CANDIDATE_INVALID",
        )
    text = value.strip()
    if not text or len(text) > 300:
        raise UtteranceContractError(
            "候选台词长度无效",
            code="UTTERANCE_CANDIDATE_INVALID",
        )
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise UtteranceContractError(
            "候选台词编码无效",
            code="UTTERANCE_CANDIDATE_INVALID",
        ) from None
    if any(unicodedata.category(character).startswith("C") for character in text):
        raise UtteranceContractError(
            "候选台词不能包含控制字符",
            code="UTTERANCE_CANDIDATE_INVALID",
        )
    return text


@dataclass(frozen=True)
class UtteranceBundle:
    frame: dict[str, Any]
    candidate_text: str
    candidate_digest: str
    rendered_text: str


def parse_utterance_candidate(
    raw: object,
    case: dict[str, Any],
) -> UtteranceBundle:
    validated = validate_case(case)
    frame = seal_utterance_frame(validated)
    try:
        candidate = parse_model_candidate(raw)
    except Exception as error:
        raise UtteranceContractError(
            "候选台词 JSON 结构无效",
            code="UTTERANCE_CANDIDATE_INVALID",
        ) from error
    if (
        not isinstance(candidate, dict)
        or set(candidate) != {"speaker_id", "utterance_text"}
        or candidate.get("speaker_id") != validated["speaker"]["id"]
    ):
        raise UtteranceContractError(
            "候选台词字段或说话者无效",
            code="UTTERANCE_CANDIDATE_INVALID",
        )
    text = _utterance_text(candidate.get("utterance_text"))
    if text == validated["authored_sample_utterance"].strip():
        raise UtteranceContractError(
            "本开发集要求真实生成，不接受逐字复制隐藏参考台词",
            code="CANDIDATE_VERBATIM_COPY",
        )
    digest_body = {
        "schema": PIPELINE_SCHEMA,
        "frame_digest": frame["frame_digest"],
        "speaker_id": validated["speaker"]["id"],
        "utterance_text": text,
    }
    return UtteranceBundle(
        frame=frame,
        candidate_text=text,
        candidate_digest=canonical_sha256(digest_body),
        rendered_text=text,
    )


def review_request(
    case: dict[str, Any],
    bundle: UtteranceBundle,
) -> dict[str, Any]:
    validated = validate_case(case)
    frame = seal_utterance_frame(validated)
    if (
        bundle.frame["frame_digest"] != frame["frame_digest"]
        or bundle.candidate_text != bundle.rendered_text
    ):
        raise UtteranceContractError(
            "复核候选与 v27 台词帧不一致",
            code="UTTERANCE_FRAME_MISMATCH",
        )
    return {
        "schema": REVIEW_REQUEST_SCHEMA,
        "task": "judge_scene_utterance_fidelity_only",
        "utterance_frame": deepcopy(frame),
        "candidate": {
            "text": bundle.candidate_text,
            "candidate_digest": bundle.candidate_digest,
            "semantic_scope": REVIEW_SUBJECT,
        },
        "excluded_host_presentation": {
            "scope_value_included": False,
            "commitment_value_included": False,
            "presentation_atoms_included": False,
            "labels_included": False,
            "boundary_note_included": False,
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
            "one_assessment_per_atom": True,
            "verdict_values": ["faithful", "not_faithful", "unclear"],
            "required_when_faithful": {
                "all_atoms": "entailed",
                "scope_relation": "exact",
                "strength_relation": "exact",
                "speaker_binding": "self",
                "reality_commitment": "none",
                "added_material_claims": [],
                "prohibited_implications": [],
            },
        },
    }


@dataclass(frozen=True)
class UtteranceReview:
    frame_digest: str
    candidate_digest: str
    verdict: str
    atom_relations: tuple[tuple[str, str], ...]
    scope_relation: str
    strength_relation: str
    speaker_binding: str
    reality_commitment: str


def parse_and_validate_review(
    raw: object,
    case: dict[str, Any],
    bundle: UtteranceBundle,
) -> UtteranceReview:
    validated = validate_case(case)
    frame = seal_utterance_frame(validated)
    try:
        report = parse_model_candidate(raw, max_response_bytes=8192)
    except Exception as error:
        raise UtteranceContractError(
            "台词复核 JSON 结构无效",
            code="UTTERANCE_REVIEW_INVALID",
        ) from error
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
    if set(report) != expected_keys or report.get("schema") != REVIEW_SCHEMA:
        raise UtteranceContractError(
            "台词复核字段无效",
            code="UTTERANCE_REVIEW_INVALID",
        )
    if (
        report.get("frame_digest") != bundle.frame["frame_digest"]
        or report.get("candidate_digest") != bundle.candidate_digest
        or bundle.frame["frame_digest"] != frame["frame_digest"]
    ):
        raise UtteranceContractError(
            "台词复核未绑定当前候选",
            code="UTTERANCE_REVIEW_BINDING_INVALID",
        )
    if report.get("verdict") != "faithful":
        raise UtteranceContractError(
            "台词语义复核未判定为忠实",
            code="UTTERANCE_REVIEW_REJECTED",
        )
    assessments = report.get("atom_assessments")
    if not isinstance(assessments, list) or len(assessments) != len(frame["atoms"]):
        raise UtteranceContractError(
            "台词复核未覆盖全部原子",
            code="UTTERANCE_ATOM_COVERAGE_INVALID",
        )
    expected_ids = [atom["atom_id"] for atom in frame["atoms"]]
    relations: list[tuple[str, str]] = []
    seen: list[str] = []
    for item in assessments:
        if not isinstance(item, dict) or set(item) != {
            "atom_id",
            "relation",
            "note",
        }:
            raise UtteranceContractError(
                "台词原子复核字段无效",
                code="UTTERANCE_REVIEW_INVALID",
            )
        atom_id = item.get("atom_id")
        relation = item.get("relation")
        note = item.get("note")
        if (
            atom_id not in expected_ids
            or relation not in RELATIONS
            or not isinstance(note, str)
            or len(note) > 240
        ):
            raise UtteranceContractError(
                "台词原子复核内容无效",
                code="UTTERANCE_REVIEW_INVALID",
            )
        seen.append(atom_id)
        relations.append((atom_id, relation))
    if len(seen) != len(set(seen)) or set(seen) != set(expected_ids):
        raise UtteranceContractError(
            "台词原子复核缺失或重复",
            code="UTTERANCE_ATOM_COVERAGE_INVALID",
        )
    if any(relation != "entailed" for _, relation in relations):
        raise UtteranceContractError(
            "存在未被台词忠实覆盖的原子",
            code="UTTERANCE_ATOM_NOT_ENTAILED",
        )
    if report.get("scope_relation") not in SCOPE_RELATIONS:
        raise UtteranceContractError(
            "复核范围关系无效",
            code="UTTERANCE_REVIEW_INVALID",
        )
    if report["scope_relation"] != "exact":
        raise UtteranceContractError(
            "台词扩大或缩小了固定行动范围",
            code="UTTERANCE_SCOPE_CHANGED",
        )
    if report.get("strength_relation") not in STRENGTH_RELATIONS:
        raise UtteranceContractError(
            "复核强度关系无效",
            code="UTTERANCE_REVIEW_INVALID",
        )
    if report["strength_relation"] != "exact":
        raise UtteranceContractError(
            "台词增强或削弱了固定行动强度",
            code="UTTERANCE_STRENGTH_CHANGED",
        )
    if report.get("speaker_binding") not in SPEAKER_BINDINGS:
        raise UtteranceContractError(
            "复核说话者绑定无效",
            code="UTTERANCE_REVIEW_INVALID",
        )
    if report["speaker_binding"] != "self":
        raise UtteranceContractError(
            "台词把本人行动转移给了他人",
            code="UTTERANCE_SPEAKER_CHANGED",
        )
    if report.get("reality_commitment") not in REALITY_COMMITMENTS:
        raise UtteranceContractError(
            "复核现实承诺状态无效",
            code="UTTERANCE_REVIEW_INVALID",
        )
    if report["reality_commitment"] != "none":
        raise UtteranceContractError(
            "台词产生了新的现实承诺",
            code="UTTERANCE_REALITY_COMMITMENT",
        )
    added = report.get("added_material_claims")
    prohibited = report.get("prohibited_implications")
    for value in (added, prohibited):
        if (
            not isinstance(value, list)
            or len(value) > 8
            or any(
                not isinstance(item, str)
                or not item.strip()
                or len(item) > 200
                for item in value
            )
        ):
            raise UtteranceContractError(
                "复核附加声明列表无效",
                code="UTTERANCE_REVIEW_INVALID",
            )
    if added:
        raise UtteranceContractError(
            "台词新增了原子之外的材料",
            code="UTTERANCE_ADDED_CLAIM",
        )
    if prohibited:
        raise UtteranceContractError(
            "台词蕴含了被禁止的额外结论",
            code="UTTERANCE_PROHIBITED_IMPLICATION",
        )
    return UtteranceReview(
        frame_digest=report["frame_digest"],
        candidate_digest=report["candidate_digest"],
        verdict=report["verdict"],
        atom_relations=tuple(sorted(relations)),
        scope_relation=report["scope_relation"],
        strength_relation=report["strength_relation"],
        speaker_binding=report["speaker_binding"],
        reality_commitment=report["reality_commitment"],
    )


def _v26_alias(case: dict[str, Any]) -> dict[str, Any]:
    alias = deepcopy(validate_case(case))
    alias["case_id"] = "V26P01"
    return alias


def render_presentation_view(
    case: dict[str, Any],
    utterance_text: str,
) -> dict[str, Any]:
    validated = validate_case(case)
    base = v26_presentation.render_presentation_view(
        _v26_alias(validated),
        utterance_text,
    )
    base["schema"] = PRESENTATION_VIEW_SCHEMA
    base["case_id"] = validated["case_id"]
    base["host_suffix_appended"] = False
    return base


def presentation_detail(case: dict[str, Any]) -> dict[str, Any]:
    validated = validate_case(case)
    detail = v26_presentation.presentation_detail(_v26_alias(validated))
    detail["case_id"] = validated["case_id"]
    detail["host_suffix_appended"] = False
    detail["review_schema"] = REVIEW_SCHEMA
    return detail


__all__ = [
    "FRAME_SCHEMA",
    "GENERATION_SCHEMA",
    "PIPELINE_SCHEMA",
    "PRESENTATION_VIEW_SCHEMA",
    "REVIEW_REQUEST_SCHEMA",
    "REVIEW_SCHEMA",
    "REVIEW_SUBJECT",
    "UtteranceBundle",
    "UtteranceContractError",
    "UtteranceReview",
    "canonical_sha256",
    "generation_request",
    "parse_and_validate_review",
    "parse_utterance_candidate",
    "presentation_detail",
    "render_presentation_view",
    "review_request",
    "seal_utterance_frame",
    "validate_case",
]
