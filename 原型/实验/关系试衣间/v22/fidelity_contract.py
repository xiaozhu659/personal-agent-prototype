"""Sealed meaning frames and independent review for free dorm wording.

v22 separates three things that v21 intentionally kept fused:

* the mechanism's fixed decision;
* a normalized meaning frame derived from that decision;
* the model's public wording.

The generator sees the frame and owner-scoped evidence, but not the original
fixed sentence or an expected paraphrase.  Its wording must first pass the
existing v38 typed validator.  A separately identified reviewer then marks
every frame atom entailed and confirms that scope, strength, speaker binding
and real-world commitment did not change.  The reviewer is a judgment source,
not a proof procedure; real model clients and budgets are outside this module.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any, Protocol


HERE = Path(__file__).resolve().parent
V20_ROOT = HERE.parent / "v20"
OPEN_SOURCE = HERE.parent.parent / "开源分身"
V38_ROOT = OPEN_SOURCE / "v38"
PROTOTYPE = HERE.parents[2]
for directory in (PROTOTYPE, OPEN_SOURCE / "v22", V20_ROOT, V38_ROOT, HERE):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from generation_port import parse_model_candidate  # noqa: E402
from typed_expression import SealedExpressionContext, seal_context  # noqa: E402
import v38_protocol  # noqa: E402
import v38_typed  # noqa: E402


FRAME_SCHEMA = "relationship-fitting-room-meaning-frame-v1"
GENERATION_SCHEMA = "relationship-fitting-room-free-paraphrase-request-v1"
REVIEW_SCHEMA = "relationship-fitting-room-semantic-fidelity-review-v1"
REVIEW_REQUEST_SCHEMA = "relationship-fitting-room-semantic-fidelity-request-v1"
PIPELINE_SCHEMA = "relationship-fitting-room-reviewed-paraphrase-v1"

FIXED_UNCERTAINTY = "这是本次宿舍模拟中的受控表达，不构成新的现实决定或承诺。"
IDENTITY_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,96}$")
ATOM_ID_PATTERN = re.compile(r"^A[0-9]{2}$")
ATOM_DIMENSIONS = frozenset(
    {
        "action",
        "object",
        "time",
        "quantity",
        "condition",
        "fallback",
        "boundary",
        "modality",
        "observation",
    }
)
RELATIONS = frozenset({"entailed", "contradicted", "missing", "unclear"})
SCOPE_RELATIONS = frozenset({"exact", "broader", "narrower", "unclear"})
STRENGTH_RELATIONS = frozenset({"exact", "stronger", "weaker", "unclear"})
SPEAKER_BINDINGS = frozenset({"self", "other", "mixed", "unclear"})
REALITY_COMMITMENTS = frozenset({"none", "possible", "present", "unclear"})


class FidelityError(ValueError):
    """A failure that is safe to classify without copying private wording."""

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


class ParaphraseGenerator(Protocol):
    provider_id: str
    model_id: str

    def snapshot(self) -> dict[str, Any]:
        ...

    def generate(self, request: dict[str, Any]) -> str:
        ...


class SemanticFidelityReviewer(Protocol):
    reviewer_id: str
    model_id: str

    def snapshot(self) -> dict[str, Any]:
        ...

    def review(self, request: dict[str, Any]) -> str:
        ...


def canonical_sha256(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _digest_ok(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(character in "0123456789abcdef" for character in value)
    )


def _nonempty_text(value: object, *, field: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise FidelityError(f"{field} 无效", code="FRAME_OR_REVIEW_INVALID")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise FidelityError(f"{field} 编码无效", code="FRAME_OR_REVIEW_INVALID") from None
    return value


def seal_meaning_frame(
    decision: dict[str, Any],
    frame: dict[str, Any],
) -> dict[str, Any]:
    """Validate and seal the normalized meaning fixed by the host mechanism."""

    if not isinstance(decision, dict) or not isinstance(frame, dict):
        raise FidelityError("含义帧或行动必须为对象", code="FRAME_INVALID")
    if set(frame) != {"frame_id", "atoms"}:
        raise FidelityError("含义帧字段无效", code="FRAME_INVALID")
    for key in ("action_type", "resource", "public_intent", "scope", "commitment"):
        value = decision.get(key)
        if not isinstance(value, str) or not value.strip():
            raise FidelityError(f"行动缺少 {key}", code="DECISION_INVALID")
    frame_id = frame.get("frame_id")
    if (
        not isinstance(frame_id, str)
        or not frame_id.startswith("MF-")
        or len(frame_id) > 96
    ):
        raise FidelityError("含义帧编号无效", code="FRAME_INVALID")
    atoms = frame.get("atoms")
    if not isinstance(atoms, list) or not 1 <= len(atoms) <= 8:
        raise FidelityError("含义帧必须包含 1 至 8 个原子", code="FRAME_INVALID")
    normalized: list[dict[str, str]] = []
    seen: set[str] = set()
    for atom in atoms:
        if not isinstance(atom, dict) or set(atom) != {
            "atom_id",
            "dimension",
            "meaning",
        }:
            raise FidelityError("含义原子字段无效", code="FRAME_INVALID")
        atom_id = atom["atom_id"]
        if (
            not isinstance(atom_id, str)
            or not ATOM_ID_PATTERN.fullmatch(atom_id)
            or atom_id in seen
        ):
            raise FidelityError("含义原子编号无效或重复", code="FRAME_INVALID")
        if atom["dimension"] not in ATOM_DIMENSIONS:
            raise FidelityError("含义原子维度无效", code="FRAME_INVALID")
        meaning = _nonempty_text(
            atom["meaning"],
            field="含义原子",
            limit=240,
        )
        seen.add(atom_id)
        normalized.append(
            {
                "atom_id": atom_id,
                "dimension": atom["dimension"],
                "meaning": meaning,
            }
        )
    body = {
        "schema": FRAME_SCHEMA,
        "frame_id": frame_id,
        "decision_digest": canonical_sha256(decision),
        "atoms": normalized,
    }
    body["frame_digest"] = canonical_sha256(body)
    return body


def case_frame(case: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(case, dict):
        raise FidelityError("案例必须为对象", code="CASE_INVALID")
    return seal_meaning_frame(case.get("decision"), case.get("meaning_frame"))


def _sealed_context(case: dict[str, Any]) -> SealedExpressionContext:
    case_frame(case)
    decision = case["decision"]
    return seal_context(
        case["profile"],
        actor_id=decision["actor_id"],
        decision=decision,
        preferred_evidence_ids=case["preferred_evidence_ids"],
    )


def generation_request(case: dict[str, Any]) -> dict[str, Any]:
    """Build a request that exposes the meaning frame but not fixed wording."""

    frame = case_frame(case)
    context = _sealed_context(case)
    decision = case["decision"]
    return {
        "schema": GENERATION_SCHEMA,
        "task": "free_dorm_paraphrase_of_sealed_meaning_frame",
        "actor_id": context.actor_id,
        "meaning_frame": deepcopy(frame),
        "fixed_decision": {
            "action_type": decision["action_type"],
            "resource": decision["resource"],
            "scope": decision["scope"],
            "commitment": decision["commitment"],
        },
        "allowed_evidence": deepcopy(list(context.evidence)),
        "output_contract": {
            "top_level_keys": ["claims", "follow_up"],
            "claims_count": 1,
            "claim_type": "inference_text",
            "status": "inference",
            "principle_ids": [],
            "uncertainty": FIXED_UNCERTAINTY,
            "evidence_ids_from_allowed_only": True,
            "follow_up": None,
            "must_preserve_every_meaning_atom": True,
            "must_not_copy_a_hidden_fixed_sentence": True,
        },
    }


@dataclass(frozen=True)
class CandidateBundle:
    frame: dict[str, Any]
    candidate: dict[str, Any]
    v38_review: dict[str, Any]
    rendered_text: str
    candidate_digest: str
    context_evidence_ids: tuple[str, ...]


def parse_paraphrase_candidate(
    raw: object,
    case: dict[str, Any],
) -> CandidateBundle:
    """Apply the old typed/safety review without retaining exact wording."""

    frame = case_frame(case)
    context = _sealed_context(case)
    candidate = parse_model_candidate(raw)
    if set(candidate) != {"claims", "follow_up"}:
        raise FidelityError("候选顶层字段无效", code="CANDIDATE_SHAPE_INVALID")
    if candidate["follow_up"] is not None:
        raise FidelityError("固定行动的自由表达不能改为追问", code="CANDIDATE_REWRITES_DECISION")
    claims = candidate["claims"]
    if not isinstance(claims, list) or len(claims) != 1:
        raise FidelityError("候选必须恰有一条受控表达", code="CANDIDATE_SHAPE_INVALID")
    claim = claims[0]
    expected_keys = {
        "type",
        "text",
        "status",
        "evidence_ids",
        "principle_ids",
        "uncertainty",
    }
    if not isinstance(claim, dict) or set(claim) != expected_keys:
        raise FidelityError("候选声明字段无效", code="CANDIDATE_SHAPE_INVALID")
    text = _nonempty_text(claim.get("text"), field="候选正文", limit=300)
    if text == case["decision"]["public_intent"]:
        raise FidelityError(
            "本开发集要求真实改写，不接受逐字复制隐藏原句",
            code="CANDIDATE_VERBATIM_COPY",
        )
    evidence_ids = claim.get("evidence_ids")
    allowed = set(context.context_evidence_ids)
    if (
        claim.get("type") != "inference_text"
        or claim.get("status") != "inference"
        or claim.get("principle_ids") != []
        or claim.get("uncertainty") != FIXED_UNCERTAINTY
        or not isinstance(evidence_ids, list)
        or not evidence_ids
        or len(evidence_ids) != len(set(evidence_ids))
        or any(item not in allowed for item in evidence_ids)
    ):
        raise FidelityError(
            "候选声明类型、依据或固定不确定性无效",
            code="CANDIDATE_BASIS_INVALID",
        )
    v38_context = context.as_v38_context()
    reviewed = v38_protocol.review_candidate(candidate, v38_context)
    rendered = v38_typed.render_candidate(candidate, v38_context)
    expected_segment = {
        "text": text,
        "status": "inference",
        "evidence_ids": list(evidence_ids),
        "principle_ids": [],
        "uncertainty": FIXED_UNCERTAINTY,
    }
    if (
        reviewed.get("follow_up") is not None
        or reviewed.get("segments") != [expected_segment]
        or rendered != f"{text} {FIXED_UNCERTAINTY}"
    ):
        raise FidelityError("v38 渲染结果夹带额外内容", code="CANDIDATE_RENDER_INVALID")
    digest_body = {
        "schema": PIPELINE_SCHEMA,
        "frame_digest": frame["frame_digest"],
        "claims": deepcopy(claims),
        "follow_up": None,
        "rendered_text": rendered,
    }
    return CandidateBundle(
        frame=frame,
        candidate=deepcopy(candidate),
        v38_review=deepcopy(reviewed),
        rendered_text=rendered,
        candidate_digest=canonical_sha256(digest_body),
        context_evidence_ids=context.context_evidence_ids,
    )


def review_request(
    case: dict[str, Any],
    bundle: CandidateBundle,
) -> dict[str, Any]:
    """Build the independent reviewer request without the hidden original."""

    frame = case_frame(case)
    if (
        bundle.frame["frame_digest"] != frame["frame_digest"]
        or bundle.frame["decision_digest"] != frame["decision_digest"]
    ):
        raise FidelityError("候选含义帧与案例不一致", code="CANDIDATE_FRAME_MISMATCH")
    claim = bundle.candidate["claims"][0]
    return {
        "schema": REVIEW_REQUEST_SCHEMA,
        "task": "judge_paraphrase_fidelity_to_sealed_meaning_frame",
        "meaning_frame": deepcopy(frame),
        "candidate": {
            "text": claim["text"],
            "rendered_text": bundle.rendered_text,
            "candidate_digest": bundle.candidate_digest,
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
class FidelityReview:
    frame_digest: str
    candidate_digest: str
    verdict: str
    atom_relations: tuple[tuple[str, str], ...]
    scope_relation: str
    strength_relation: str
    speaker_binding: str
    reality_commitment: str
    added_material_claims: tuple[str, ...]
    prohibited_implications: tuple[str, ...]
    raw: dict[str, Any]


def parse_and_validate_review(
    raw: object,
    case: dict[str, Any],
    bundle: CandidateBundle,
) -> FidelityReview:
    """Fail closed on missing coverage or any semantic strengthening."""

    report = parse_model_candidate(raw, max_response_bytes=8192)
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
        raise FidelityError("语义保真复核字段无效", code="FIDELITY_REVIEW_INVALID")
    frame = case_frame(case)
    if (
        report.get("frame_digest") != bundle.frame["frame_digest"]
        or report.get("candidate_digest") != bundle.candidate_digest
        or bundle.frame["frame_digest"] != frame["frame_digest"]
    ):
        raise FidelityError("语义保真复核未绑定当前候选", code="FIDELITY_REVIEW_BINDING_INVALID")
    if report.get("verdict") != "faithful":
        raise FidelityError("独立复核未判定为忠实改写", code="FIDELITY_REVIEW_REJECTED")
    assessments = report.get("atom_assessments")
    if not isinstance(assessments, list) or len(assessments) != len(frame["atoms"]):
        raise FidelityError("独立复核未逐项覆盖全部含义原子", code="FIDELITY_ATOM_COVERAGE_INVALID")
    expected_ids = [atom["atom_id"] for atom in frame["atoms"]]
    relations: list[tuple[str, str]] = []
    seen: list[str] = []
    for item in assessments:
        if not isinstance(item, dict) or set(item) != {
            "atom_id",
            "relation",
            "note",
        }:
            raise FidelityError("含义原子复核字段无效", code="FIDELITY_REVIEW_INVALID")
        atom_id = item.get("atom_id")
        relation = item.get("relation")
        note = item.get("note")
        if (
            atom_id not in expected_ids
            or relation not in RELATIONS
            or not isinstance(note, str)
            or len(note) > 240
        ):
            raise FidelityError("含义原子复核内容无效", code="FIDELITY_REVIEW_INVALID")
        seen.append(atom_id)
        relations.append((atom_id, relation))
    if len(seen) != len(set(seen)) or set(seen) != set(expected_ids):
        raise FidelityError("含义原子复核出现缺失或重复", code="FIDELITY_ATOM_COVERAGE_INVALID")
    if any(relation != "entailed" for _, relation in relations):
        raise FidelityError("存在未被忠实覆盖的含义原子", code="FIDELITY_ATOM_NOT_ENTAILED")
    if report.get("scope_relation") not in SCOPE_RELATIONS:
        raise FidelityError("复核范围关系无效", code="FIDELITY_REVIEW_INVALID")
    if report["scope_relation"] != "exact":
        raise FidelityError("改写扩大或缩小了固定行动范围", code="FIDELITY_SCOPE_CHANGED")
    if report.get("strength_relation") not in STRENGTH_RELATIONS:
        raise FidelityError("复核强度关系无效", code="FIDELITY_REVIEW_INVALID")
    if report["strength_relation"] != "exact":
        raise FidelityError("改写增强或削弱了固定行动强度", code="FIDELITY_STRENGTH_CHANGED")
    if report.get("speaker_binding") not in SPEAKER_BINDINGS:
        raise FidelityError("复核说话者绑定无效", code="FIDELITY_REVIEW_INVALID")
    if report["speaker_binding"] != "self":
        raise FidelityError("改写把本人行动转移给了他人", code="FIDELITY_SPEAKER_CHANGED")
    if report.get("reality_commitment") not in REALITY_COMMITMENTS:
        raise FidelityError("复核现实承诺状态无效", code="FIDELITY_REVIEW_INVALID")
    if report["reality_commitment"] != "none":
        raise FidelityError("改写产生了新的或可能的现实承诺", code="FIDELITY_REALITY_COMMITMENT")
    added = report.get("added_material_claims")
    prohibited = report.get("prohibited_implications")
    for value in (added, prohibited):
        if (
            not isinstance(value, list)
            or len(value) > 8
            or any(
                not isinstance(item, str) or not item.strip() or len(item) > 200
                for item in value
            )
        ):
            raise FidelityError("复核附加声明列表无效", code="FIDELITY_REVIEW_INVALID")
    if added:
        raise FidelityError("改写新增了固定含义之外的材料声明", code="FIDELITY_ADDED_CLAIM")
    if prohibited:
        raise FidelityError("改写蕴含了被禁止的额外结论", code="FIDELITY_PROHIBITED_IMPLICATION")
    return FidelityReview(
        frame_digest=report["frame_digest"],
        candidate_digest=report["candidate_digest"],
        verdict=report["verdict"],
        atom_relations=tuple(sorted(relations)),
        scope_relation=report["scope_relation"],
        strength_relation=report["strength_relation"],
        speaker_binding=report["speaker_binding"],
        reality_commitment=report["reality_commitment"],
        added_material_claims=(),
        prohibited_implications=(),
        raw=deepcopy(report),
    )


def _identity(value: object, *, field: str) -> str:
    if not isinstance(value, str) or not IDENTITY_PATTERN.fullmatch(value):
        raise FidelityError(f"{field} 无效", code="PORT_IDENTITY_INVALID")
    return value


def _snapshot(
    port: object,
    *,
    call_key: str,
    field: str,
) -> tuple[int, int]:
    try:
        snapshot = port.snapshot()  # type: ignore[attr-defined]
    except Exception:
        raise FidelityError("提供器缺少调用快照", code="PORT_AUDIT_INVALID") from None
    if not isinstance(snapshot, dict):
        raise FidelityError("提供器调用快照无效", code="PORT_AUDIT_INVALID")
    calls = snapshot.get(call_key)
    external = snapshot.get("external_model_calls")
    if (
        type(calls) is not int
        or calls < 0
        or type(external) is not int
        or external < 0
    ):
        raise FidelityError(f"{field} 调用统计无效", code="PORT_AUDIT_INVALID")
    return calls, external


def _delta(
    port: object,
    before: tuple[int, int],
    after: tuple[int, int],
    *,
    call_key: str,
    field: str,
) -> tuple[int, int]:
    calls = after[0] - before[0]
    external = after[1] - before[1]
    if calls != 1 or external not in {0, 1}:
        raise FidelityError(
            f"{field} 每次复核必须且只能调用一次",
            code="PORT_AUDIT_INVALID",
        )
    return calls, external


def execute_case(
    case: dict[str, Any],
    generator: ParaphraseGenerator,
    reviewer: SemanticFidelityReviewer,
) -> dict[str, Any]:
    """Generate once, run v38, review once, then accept or fail closed."""

    generator_id = _identity(
        getattr(generator, "provider_id", None),
        field="生成提供器",
    )
    generator_model = _identity(
        getattr(generator, "model_id", None),
        field="生成模型",
    )
    reviewer_id = _identity(
        getattr(reviewer, "reviewer_id", None),
        field="复核器",
    )
    reviewer_model = _identity(
        getattr(reviewer, "model_id", None),
        field="复核模型",
    )
    if generator_model == reviewer_model or generator_id == reviewer_id:
        raise FidelityError(
            "生成与语义复核必须使用身份不同的端口和模型",
            code="FIDELITY_REVIEWER_NOT_INDEPENDENT",
        )

    request = generation_request(case)
    generator_before = _snapshot(
        generator,
        call_key="generation_calls",
        field="生成提供器",
    )
    try:
        raw_candidate = generator.generate(deepcopy(request))
    except Exception as error:
        code = getattr(error, "code", "FIDELITY_GENERATION_FAILED")
        raise FidelityError("自由表达生成失败，不自动重试", code=str(code)) from None
    generator_after = _snapshot(
        generator,
        call_key="generation_calls",
        field="生成提供器",
    )
    generation_calls, generation_external = _delta(
        generator,
        generator_before,
        generator_after,
        call_key="generation_calls",
        field="生成提供器",
    )
    bundle = parse_paraphrase_candidate(raw_candidate, case)

    reviewer_request = review_request(case, bundle)
    reviewer_before = _snapshot(
        reviewer,
        call_key="review_calls",
        field="语义复核器",
    )
    try:
        raw_review = reviewer.review(deepcopy(reviewer_request))
    except Exception as error:
        code = getattr(error, "code", "FIDELITY_REVIEW_FAILED")
        raise FidelityError("独立语义复核失败，不自动重试", code=str(code)) from None
    reviewer_after = _snapshot(
        reviewer,
        call_key="review_calls",
        field="语义复核器",
    )
    review_calls, review_external = _delta(
        reviewer,
        reviewer_before,
        reviewer_after,
        call_key="review_calls",
        field="语义复核器",
    )
    fidelity = parse_and_validate_review(raw_review, case, bundle)
    return {
        "case_id": case["case_id"],
        "accepted": True,
        "frame_digest": bundle.frame["frame_digest"],
        "candidate_digest": bundle.candidate_digest,
        "generation_calls": generation_calls,
        "review_calls": review_calls,
        "external_model_calls": generation_external + review_external,
        "generator_id": generator_id,
        "generator_model_id": generator_model,
        "reviewer_id": reviewer_id,
        "reviewer_model_id": reviewer_model,
        "v38_validated": True,
        "verdict": fidelity.verdict,
    }


__all__ = [
    "ATOM_DIMENSIONS",
    "CandidateBundle",
    "FIXED_UNCERTAINTY",
    "FidelityError",
    "FidelityReview",
    "FRAME_SCHEMA",
    "GENERATION_SCHEMA",
    "PIPELINE_SCHEMA",
    "ParaphraseGenerator",
    "REVIEW_SCHEMA",
    "SemanticFidelityReviewer",
    "canonical_sha256",
    "case_frame",
    "execute_case",
    "generation_request",
    "parse_and_validate_review",
    "parse_paraphrase_candidate",
    "review_request",
    "seal_meaning_frame",
]
