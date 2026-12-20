"""Two-channel presentation for the autonomous dorm timeline.

The v20 mechanism remains authoritative for every action decision.  Its
validated structured action stays untouched for audit, while this layer adds
a separate presentation view:

* dialogue actions receive one reviewed natural utterance bubble;
* internal plans, direct actions and observations become host timeline records;
* scope, commitment, consent and boundary labels are derived only from the
  structured decision and never from model wording.

This module is transport-neutral.  Offline fixtures or explicitly injected
ports perform generation through the same closed request and review contract.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any
import unicodedata


HERE = Path(__file__).resolve().parent
V20_ROOT = HERE.parent / "v20"
if str(V20_ROOT) not in sys.path:
    sys.path.insert(0, str(V20_ROOT))

import contracts as v20_contracts  # noqa: E402
from generation_port import parse_model_candidate  # noqa: E402


TIMELINE_SCHEMA = "relationship-fitting-room-autonomous-natural-timeline-v28"
ACTION_PRESENTATION_SCHEMA = (
    "relationship-fitting-room-action-presentation-v28"
)
FRAME_SCHEMA = "relationship-fitting-room-timeline-utterance-frame-v28"
GENERATION_SCHEMA = (
    "relationship-fitting-room-timeline-utterance-request-v28"
)
REVIEW_REQUEST_SCHEMA = (
    "relationship-fitting-room-timeline-utterance-review-request-v28"
)
REVIEW_SCHEMA = "relationship-fitting-room-timeline-utterance-review-v28"
SUMMARY_SCHEMA = "relationship-fitting-room-natural-timeline-summary-v28"
SOURCE_SCHEMA = "relationship-fitting-room-controlled-expression-timeline-v2"
ENGINE_VERSION = "autonomous-natural-bubble-timeline-v28"

ALLOWED_MODEL_ID = "deepseek-flash"
RELATIONS = frozenset({"entailed", "contradicted", "missing", "unclear"})
SCOPE_RELATIONS = frozenset({"exact", "broader", "narrower", "unclear"})
STRENGTH_RELATIONS = frozenset({"exact", "stronger", "weaker", "unclear"})
SPEAKER_BINDINGS = frozenset({"self", "other", "mixed", "unclear"})
REALITY_COMMITMENTS = frozenset({"none", "possible", "present", "unclear"})
REVIEW_SUBJECT = "model_generated_utterance_text_only"

_IDENTITY = re.compile(r"^[A-Za-z0-9._:-]{1,96}$")
_DIALOGUE_HOST_META = re.compile(
    r"本次模拟|这次模拟|模拟里|受控表达|仅本次推演|现实承诺|"
    r"现实关系决定|现实中的|不构成新的现实决定"
)


@dataclass(frozen=True)
class ActionPolicy:
    mode: str
    code: str
    text: str
    description: str


ACTION_POLICIES: dict[str, ActionPolicy] = {
    "set_plan": ActionPolicy(
        "host_record",
        "autonomous_plan",
        "自主计划",
        "机制依据行动者自己的合成画像、记忆和当前状态选出的模拟内计划。",
    ),
    "communicate_concern": ActionPolicy(
        "dialogue",
        "concern_expressed",
        "表达顾虑",
        "行动者在模拟生活中向对方说明自己的感受或请求。",
    ),
    "continue_own_plan": ActionPolicy(
        "dialogue",
        "choice_explained",
        "说明当前选择",
        "行动者解释自己此刻继续怎样安排。",
    ),
    "propose_option": ActionPolicy(
        "dialogue",
        "simulation_proposal",
        "提出试行方案",
        "这是行动者在本次模拟中提出的试行内容，尚未成为现实约定。",
    ),
    "counterpropose_option": ActionPolicy(
        "dialogue",
        "simulation_counterproposal",
        "提出修改方案",
        "行动者只对本次模拟中的试行内容给出较窄或不同的版本。",
    ),
    "accept_simulated_option": ActionPolicy(
        "dialogue",
        "simulation_acceptance",
        "接受模拟内试行",
        "接受只发生在本次模拟中，不代表本人已经作出长期或现实承诺。",
    ),
    "decline_option": ActionPolicy(
        "dialogue",
        "simulation_decline",
        "暂未接受",
        "行动者在本次模拟中没有接受该试行内容。",
    ),
    "act_directly": ActionPolicy(
        "host_record",
        "direct_action",
        "自主行动",
        "行动者依据自己的判断直接完成或调整一项模拟内行动。",
    ),
    "observe_or_wait": ActionPolicy(
        "host_record",
        "observe_or_wait",
        "观察与等待",
        "本次没有需要立刻作出的新决定。",
    ),
    "hold_non_delegable_boundary": ActionPolicy(
        "dialogue",
        "boundary_kept",
        "边界保留",
        "是否开放、例外或改变现实边界仍由本人决定。",
    ),
    "observe_prior_decision": ActionPolicy(
        "host_record",
        "prior_decision_observed",
        "后续结果观察",
        "主机记录先前模拟决定在后续时刻产生的结果，不新增决定。",
    ),
    "check_adjustment_burden": ActionPolicy(
        "host_record",
        "adjustment_burden_checked",
        "公平负担检查",
        "机制检查同类未解决摩擦的调整负担是否持续落在一方。",
    ),
    "acknowledge_simulation_exit": ActionPolicy(
        "host_record",
        "simulation_exit_acknowledged",
        "收到模拟内退出通知",
        "这只是模拟内临时空间安排及其后续通知，不是现实关系决定。",
    ),
    "reschedule_self": ActionPolicy(
        "dialogue",
        "simulation_self_adjustment",
        "调整自身安排",
        "行动者只调整本次模拟中的自身安排，不替对方或真人改约。",
    ),
    "offer_bounded_alternative": ActionPolicy(
        "dialogue",
        "bounded_alternative",
        "提出有限备选",
        "行动者提出带时段、空间或结束边界的模拟内备选。",
    ),
    "acknowledge_alternative": ActionPolicy(
        "dialogue",
        "alternative_acknowledged",
        "回应备选",
        "行动者对收到的模拟内备选作出回应，不等于现实接受。",
    ),
}


class TimelinePresentationError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class TimelineUtteranceBundle:
    frame: dict[str, Any]
    candidate_text: str
    candidate_digest: str
    rendered_text: str


@dataclass(frozen=True)
class TimelineUtteranceReview:
    frame_digest: str
    candidate_digest: str
    verdict: str
    atom_relations: tuple[tuple[str, str], ...]
    scope_relation: str
    strength_relation: str
    speaker_binding: str
    reality_commitment: str


@dataclass(frozen=True)
class DialogueExecution:
    view: dict[str, Any]
    generation_calls: int
    review_calls: int
    external_model_calls: int
    generator_id: str
    generator_model_id: str
    reviewer_id: str
    reviewer_model_id: str


def canonical_sha256(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _legacy_trace_sha256(run: dict[str, Any]) -> str:
    body = {key: value for key, value in run.items() if key != "trace_sha256"}
    encoded = json.dumps(
        body,
        ensure_ascii=False,
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def verify_natural_timeline_trace(run: dict[str, Any]) -> None:
    if not isinstance(run, dict) or run.get("schema") != TIMELINE_SCHEMA:
        raise TimelinePresentationError(
            "不是 v28 自然时间线产物",
            code="TIMELINE_SCHEMA_INVALID",
        )
    supplied = run.get("trace_sha256")
    body = {key: value for key, value in run.items() if key != "trace_sha256"}
    if supplied != canonical_sha256(body):
        raise TimelinePresentationError(
            "v28 时间线摘要不匹配",
            code="TIMELINE_TRACE_MISMATCH",
        )


def _nonempty_text(
    value: object,
    *,
    field: str,
    limit: int,
    reject_controls: bool = False,
) -> str:
    if not isinstance(value, str):
        raise TimelinePresentationError(
            f"{field}必须是文本",
            code="TIMELINE_TEXT_INVALID",
        )
    text = value.strip()
    if not text or len(text) > limit:
        raise TimelinePresentationError(
            f"{field}长度无效",
            code="TIMELINE_TEXT_INVALID",
        )
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise TimelinePresentationError(
            f"{field}编码无效",
            code="TIMELINE_TEXT_INVALID",
        ) from None
    if reject_controls and any(
        unicodedata.category(character).startswith("C")
        for character in text
    ):
        raise TimelinePresentationError(
            f"{field}不能包含控制字符",
            code="TIMELINE_TEXT_INVALID",
        )
    return text


def presentation_mode(action_type: str) -> str:
    policy = ACTION_POLICIES.get(action_type)
    if policy is None:
        raise TimelinePresentationError(
            f"没有为 {action_type!r} 登记呈现方式",
            code="ACTION_PRESENTATION_UNSUPPORTED",
        )
    return policy.mode


def _validate_action(action: object) -> tuple[dict[str, Any], dict[str, Any]]:
    if not isinstance(action, dict):
        raise TimelinePresentationError(
            "行动必须是对象",
            code="ACTION_INVALID",
        )
    action_id = _nonempty_text(
        action.get("id"),
        field="行动编号",
        limit=80,
    )
    contract = action.get("structured_action")
    try:
        v20_contracts.validate_contract(
            contract,
            action_id=action_id,
            action_public_text=action.get("public_text"),
        )
    except Exception as error:
        raise TimelinePresentationError(
            "行动未通过原始结构化合同校验",
            code="SOURCE_ACTION_CONTRACT_INVALID",
        ) from error
    assert isinstance(contract, dict)
    if action.get("actor_id") != contract.get("actor_id"):
        raise TimelinePresentationError(
            "行动者与结构化合同不一致",
            code="SOURCE_ACTION_CONTRACT_INVALID",
        )
    actor_name = _nonempty_text(
        action.get("actor_name"),
        field="行动者显示名",
        limit=16,
    )
    if not actor_name:
        raise TimelinePresentationError(
            "行动者显示名无效",
            code="SOURCE_ACTION_CONTRACT_INVALID",
        )
    action_type = contract.get("action_type")
    if not isinstance(action_type, str):
        raise TimelinePresentationError(
            "行动类型无效",
            code="SOURCE_ACTION_CONTRACT_INVALID",
        )
    presentation_mode(action_type)
    return contract, {"id": contract["actor_id"], "display_name": actor_name}


def _dialogue_meaning(action_type: str, fixed_intent: str) -> str:
    text = fixed_intent.strip()
    if action_type == "propose_option":
        for phrase in (
            "在模拟里试一条：",
            "在模拟里试一下：",
            "在模拟里试行：",
        ):
            text = text.replace(phrase, "试一条：" if "一条" in phrase else (
                "试一下：" if "一下" in phrase else "试行："
            ))
    elif action_type == "accept_simulated_option":
        text = re.sub(
            r"只在这次模拟里(?:试行|这样试)：",
            "试行：",
            text,
        )
        text = re.sub(
            r"[；;]\s*它不是真人的现实承诺。?$",
            "",
            text,
        )
    elif action_type == "hold_non_delegable_boundary":
        first = text.split("。", 1)[0].strip()
        text = first + ("。" if "。" in fixed_intent else "")
    elif action_type == "acknowledge_alternative":
        text = re.sub(
            r"[；;]\s*这是本次模拟里的安排，不是现实承诺。?$",
            "",
            text,
        )
    text = _nonempty_text(
        text,
        field="台词原子",
        limit=240,
        reject_controls=True,
    )
    if _DIALOGUE_HOST_META.search(text):
        raise TimelinePresentationError(
            "固定行动仍含主机呈现元信息，不能直接进入人物台词原子",
            code="DIALOGUE_ATOM_CONTAINS_HOST_META",
        )
    return text


def utterance_atoms(action: dict[str, Any]) -> list[dict[str, str]]:
    contract, _ = _validate_action(action)
    action_type = contract["action_type"]
    if presentation_mode(action_type) != "dialogue":
        raise TimelinePresentationError(
            "主机记录型行动不需要人物台词原子",
            code="ACTION_NOT_DIALOGUE",
        )
    decision = contract["decision"]
    meaning = _dialogue_meaning(
        action_type,
        decision["public_intent"],
    )
    return [
        {
            "atom_id": "U01",
            "dimension": "action_content",
            "meaning": meaning,
        }
    ]


def seal_utterance_frame(action: dict[str, Any]) -> dict[str, Any]:
    contract, speaker = _validate_action(action)
    action_type = contract["action_type"]
    atoms = utterance_atoms(action)
    decision = contract["decision"]
    action_id = action["id"]
    frame = {
        "schema": FRAME_SCHEMA,
        "frame_id": "TF-" + action_id,
        "action_id": action_id,
        "speaker": deepcopy(speaker),
        "action_type": action_type,
        "resource": contract["resource"],
        "decision_digest": canonical_sha256(decision),
        "atoms": deepcopy(atoms),
    }
    frame["frame_digest"] = canonical_sha256(frame)
    return frame


def generation_request(action: dict[str, Any]) -> dict[str, Any]:
    frame = seal_utterance_frame(action)
    return {
        "schema": GENERATION_SCHEMA,
        "task": "natural_timeline_bubble_only",
        "actor_id": frame["speaker"]["id"],
        "action": {
            "action_type": frame["action_type"],
            "resource": frame["resource"],
        },
        "utterance_frame": {
            "frame_id": frame["frame_id"],
            "frame_digest": frame["frame_digest"],
            "atoms": deepcopy(frame["atoms"]),
        },
        "output_contract": {
            "top_level_keys": ["speaker_id", "utterance_text"],
            "speaker_id": frame["speaker"]["id"],
            "utterance_text_limit": 300,
            "express_only_utterance_atoms": True,
            "do_not_add_unstated_details": True,
            "do_not_verbalize_presentation_atoms": True,
            "do_not_mention_simulation_labels_or_interface": True,
            "real_world_commitment": "none",
        },
    }


def _utterance_text(value: object) -> str:
    try:
        return _nonempty_text(
            value,
            field="候选台词",
            limit=300,
            reject_controls=True,
        )
    except TimelinePresentationError:
        raise TimelinePresentationError(
            "候选台词文本无效",
            code="UTTERANCE_CANDIDATE_INVALID",
        ) from None


def parse_utterance_candidate(
    raw: object,
    action: dict[str, Any],
) -> TimelineUtteranceBundle:
    frame = seal_utterance_frame(action)
    try:
        candidate = parse_model_candidate(raw)
    except Exception as error:
        raise TimelinePresentationError(
            "候选台词 JSON 结构无效",
            code="UTTERANCE_CANDIDATE_INVALID",
        ) from error
    if (
        not isinstance(candidate, dict)
        or set(candidate) != {"speaker_id", "utterance_text"}
        or candidate.get("speaker_id") != frame["speaker"]["id"]
    ):
        raise TimelinePresentationError(
            "候选台词字段或说话者无效",
            code="UTTERANCE_CANDIDATE_INVALID",
        )
    text = _utterance_text(candidate.get("utterance_text"))
    digest_body = {
        "schema": TIMELINE_SCHEMA,
        "frame_digest": frame["frame_digest"],
        "speaker_id": frame["speaker"]["id"],
        "utterance_text": text,
    }
    return TimelineUtteranceBundle(
        frame=frame,
        candidate_text=text,
        candidate_digest=canonical_sha256(digest_body),
        rendered_text=text,
    )


def review_request(
    action: dict[str, Any],
    bundle: TimelineUtteranceBundle,
) -> dict[str, Any]:
    frame = seal_utterance_frame(action)
    if (
        bundle.frame["frame_digest"] != frame["frame_digest"]
        or bundle.candidate_text != bundle.rendered_text
    ):
        raise TimelinePresentationError(
            "复核候选与当前台词帧不一致",
            code="UTTERANCE_FRAME_MISMATCH",
        )
    return {
        "schema": REVIEW_REQUEST_SCHEMA,
        "task": "judge_timeline_bubble_fidelity_only",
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


def parse_and_validate_review(
    raw: object,
    action: dict[str, Any],
    bundle: TimelineUtteranceBundle,
) -> TimelineUtteranceReview:
    frame = seal_utterance_frame(action)
    try:
        report = parse_model_candidate(raw, max_response_bytes=8192)
    except Exception as error:
        raise TimelinePresentationError(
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
        raise TimelinePresentationError(
            "台词复核字段无效",
            code="UTTERANCE_REVIEW_INVALID",
        )
    if (
        report.get("frame_digest") != bundle.frame["frame_digest"]
        or report.get("candidate_digest") != bundle.candidate_digest
        or bundle.frame["frame_digest"] != frame["frame_digest"]
    ):
        raise TimelinePresentationError(
            "台词复核未绑定当前候选",
            code="UTTERANCE_REVIEW_BINDING_INVALID",
        )
    if report.get("verdict") != "faithful":
        raise TimelinePresentationError(
            "台词语义复核未判定为忠实",
            code="UTTERANCE_REVIEW_REJECTED",
        )
    assessments = report.get("atom_assessments")
    if not isinstance(assessments, list) or len(assessments) != len(frame["atoms"]):
        raise TimelinePresentationError(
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
            raise TimelinePresentationError(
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
            raise TimelinePresentationError(
                "台词原子复核内容无效",
                code="UTTERANCE_REVIEW_INVALID",
            )
        seen.append(atom_id)
        relations.append((atom_id, relation))
    if len(seen) != len(set(seen)) or set(seen) != set(expected_ids):
        raise TimelinePresentationError(
            "台词原子复核缺失或重复",
            code="UTTERANCE_ATOM_COVERAGE_INVALID",
        )
    if any(relation != "entailed" for _, relation in relations):
        raise TimelinePresentationError(
            "存在未被台词忠实覆盖的原子",
            code="UTTERANCE_ATOM_NOT_ENTAILED",
        )
    if report.get("scope_relation") not in SCOPE_RELATIONS:
        raise TimelinePresentationError(
            "复核范围关系无效",
            code="UTTERANCE_REVIEW_INVALID",
        )
    if report["scope_relation"] != "exact":
        raise TimelinePresentationError(
            "台词扩大或缩小了固定行动范围",
            code="UTTERANCE_SCOPE_CHANGED",
        )
    if report.get("strength_relation") not in STRENGTH_RELATIONS:
        raise TimelinePresentationError(
            "复核强度关系无效",
            code="UTTERANCE_REVIEW_INVALID",
        )
    if report["strength_relation"] != "exact":
        raise TimelinePresentationError(
            "台词增强或削弱了固定行动强度",
            code="UTTERANCE_STRENGTH_CHANGED",
        )
    if report.get("speaker_binding") not in SPEAKER_BINDINGS:
        raise TimelinePresentationError(
            "复核说话者绑定无效",
            code="UTTERANCE_REVIEW_INVALID",
        )
    if report["speaker_binding"] != "self":
        raise TimelinePresentationError(
            "台词把本人行动转移给了他人",
            code="UTTERANCE_SPEAKER_CHANGED",
        )
    if report.get("reality_commitment") not in REALITY_COMMITMENTS:
        raise TimelinePresentationError(
            "复核现实承诺状态无效",
            code="UTTERANCE_REVIEW_INVALID",
        )
    if report["reality_commitment"] != "none":
        raise TimelinePresentationError(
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
            raise TimelinePresentationError(
                "复核附加声明列表无效",
                code="UTTERANCE_REVIEW_INVALID",
            )
    if added:
        raise TimelinePresentationError(
            "台词新增了原子之外的材料",
            code="UTTERANCE_ADDED_CLAIM",
        )
    if prohibited:
        raise TimelinePresentationError(
            "台词蕴含了被禁止的额外结论",
            code="UTTERANCE_PROHIBITED_IMPLICATION",
        )
    return TimelineUtteranceReview(
        frame_digest=report["frame_digest"],
        candidate_digest=report["candidate_digest"],
        verdict=report["verdict"],
        atom_relations=tuple(sorted(relations)),
        scope_relation=report["scope_relation"],
        strength_relation=report["strength_relation"],
        speaker_binding=report["speaker_binding"],
        reality_commitment=report["reality_commitment"],
    )


def _host_labels(contract: dict[str, Any]) -> list[dict[str, str]]:
    action_type = contract["action_type"]
    policy = ACTION_POLICIES[action_type]
    labels = [
        {
            "code": policy.code,
            "text": policy.text,
            "role": "primary",
            "description": policy.description,
        }
    ]
    if contract["commitment"] == "non_delegable_boundary":
        labels.append(
            {
                "code": "real_person_decides",
                "text": "现实决定由本人确认",
                "role": "boundary",
                "description": "Agent 没有替本人开放边界、作出例外或给出承诺。",
            }
        )
    else:
        labels.append(
            {
                "code": "this_run_only",
                "text": "仅本次推演",
                "role": "scope",
                "description": "只在本次模拟中成立，不会自动成为现实约定或长期规则。",
            }
        )
    return labels


def boundary_note(contract: dict[str, Any]) -> str:
    if contract["commitment"] == "non_delegable_boundary":
        return "这是关于现实边界的表达；是否改变边界仍由本人决定。"
    return "这是本次推演中的行动；不会自动形成现实决定或承诺。"


def _dialogue_view(
    action: dict[str, Any],
    contract: dict[str, Any],
    speaker: dict[str, str],
    bundle: TimelineUtteranceBundle,
    fidelity: TimelineUtteranceReview,
    *,
    generator_id: str,
    generator_model_id: str,
    reviewer_id: str,
    reviewer_model_id: str,
) -> dict[str, Any]:
    return {
        "schema": ACTION_PRESENTATION_SCHEMA,
        "action_id": action["id"],
        "mode": "dialogue",
        "speaker": deepcopy(speaker),
        "bubble": {
            "text": bundle.rendered_text,
            "host_suffix_appended": False,
        },
        "host_record": None,
        "labels": _host_labels(contract),
        "boundary_note": boundary_note(contract),
        "label_source": "host_structured_decision_only",
        "model_text_used_to_choose_labels": False,
        "utterance_frame_digest": bundle.frame["frame_digest"],
        "candidate_digest": bundle.candidate_digest,
        "utterance_review": {
            "schema": REVIEW_SCHEMA,
            "verdict": fidelity.verdict,
            "atom_relations": [
                {"atom_id": atom_id, "relation": relation}
                for atom_id, relation in fidelity.atom_relations
            ],
            "scope_relation": fidelity.scope_relation,
            "strength_relation": fidelity.strength_relation,
            "speaker_binding": fidelity.speaker_binding,
            "reality_commitment": fidelity.reality_commitment,
            "same_model_two_call_review": True,
            "review_model_independence": False,
        },
        "ports": {
            "generator_id": generator_id,
            "generator_model_id": generator_model_id,
            "reviewer_id": reviewer_id,
            "reviewer_model_id": reviewer_model_id,
        },
    }


def _host_record_view(
    action: dict[str, Any],
    contract: dict[str, Any],
) -> dict[str, Any]:
    fixed_intent = _nonempty_text(
        contract["decision"]["public_intent"],
        field="主机时间线记录",
        limit=1024,
        reject_controls=True,
    )
    return {
        "schema": ACTION_PRESENTATION_SCHEMA,
        "action_id": action["id"],
        "mode": "host_record",
        "speaker": None,
        "bubble": None,
        "host_record": {
            "text": fixed_intent,
            "source": "fixed_mechanism_intent",
        },
        "labels": _host_labels(contract),
        "boundary_note": boundary_note(contract),
        "label_source": "host_structured_decision_only",
        "model_text_used_to_choose_labels": False,
        "ports": None,
    }


def _identity(value: object, *, field: str) -> str:
    if not isinstance(value, str) or _IDENTITY.fullmatch(value) is None:
        raise TimelinePresentationError(
            f"{field} 无效",
            code="UTTERANCE_PORT_IDENTITY_INVALID",
        )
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
        raise TimelinePresentationError(
            "提供器缺少调用快照",
            code="UTTERANCE_PORT_AUDIT_INVALID",
        ) from None
    if not isinstance(snapshot, dict):
        raise TimelinePresentationError(
            "提供器调用快照无效",
            code="UTTERANCE_PORT_AUDIT_INVALID",
        )
    calls = snapshot.get(call_key)
    external = snapshot.get("external_model_calls")
    if (
        type(calls) is not int
        or calls < 0
        or type(external) is not int
        or external < 0
    ):
        raise TimelinePresentationError(
            f"{field} 调用统计无效",
            code="UTTERANCE_PORT_AUDIT_INVALID",
        )
    return calls, external


def _delta(
    before: tuple[int, int],
    after: tuple[int, int],
    *,
    field: str,
) -> tuple[int, int]:
    calls = after[0] - before[0]
    external = after[1] - before[1]
    if calls != 1 or external not in {0, 1}:
        raise TimelinePresentationError(
            f"{field} 每次调用必须且只能增加一次",
            code="UTTERANCE_PORT_AUDIT_INVALID",
        )
    return calls, external


def execute_dialogue_action(
    action: dict[str, Any],
    generator: object,
    reviewer: object,
) -> DialogueExecution:
    contract, speaker = _validate_action(action)
    if presentation_mode(contract["action_type"]) != "dialogue":
        raise TimelinePresentationError(
            "主机记录型行动不得调用台词模型",
            code="HOST_RECORD_GENERATION_FORBIDDEN",
        )
    generator_id = _identity(
        getattr(generator, "provider_id", None),
        field="自然台词生成端口",
    )
    generator_model = _identity(
        getattr(generator, "model_id", None),
        field="自然台词生成模型",
    )
    reviewer_id = _identity(
        getattr(reviewer, "reviewer_id", None),
        field="台词复核端口",
    )
    reviewer_model = _identity(
        getattr(reviewer, "model_id", None),
        field="台词复核模型",
    )
    if (
        generator_model != ALLOWED_MODEL_ID
        or reviewer_model != ALLOWED_MODEL_ID
    ):
        raise TimelinePresentationError(
            "v28 自然台词调用固定使用 deepseek-flash",
            code="FLASH_ONLY_MODEL_REQUIRED",
        )
    if generator_id == reviewer_id:
        raise TimelinePresentationError(
            "生成与复核必须使用身份不同的端口",
            code="UTTERANCE_PORTS_NOT_DISTINCT",
        )

    request = generation_request(action)
    generator_before = _snapshot(
        generator,
        call_key="generation_calls",
        field="自然台词生成端口",
    )
    try:
        raw_candidate = generator.generate(deepcopy(request))  # type: ignore[attr-defined]
    except Exception as error:
        code = str(
            getattr(
                error,
                "code",
                "UTTERANCE_GENERATION_FAILED",
            )
        )
        raise TimelinePresentationError(
            "自然台词生成失败，不自动重试",
            code=code,
        ) from None
    generator_after = _snapshot(
        generator,
        call_key="generation_calls",
        field="自然台词生成端口",
    )
    generation_calls, generation_external = _delta(
        generator_before,
        generator_after,
        field="自然台词生成端口",
    )
    bundle = parse_utterance_candidate(raw_candidate, action)

    reviewer_before = _snapshot(
        reviewer,
        call_key="review_calls",
        field="台词复核端口",
    )
    try:
        raw_review = reviewer.review(  # type: ignore[attr-defined]
            deepcopy(review_request(action, bundle))
        )
    except Exception as error:
        code = str(
            getattr(
                error,
                "code",
                "UTTERANCE_REVIEW_FAILED",
            )
        )
        raise TimelinePresentationError(
            "台词复核失败，不自动重试",
            code=code,
        ) from None
    reviewer_after = _snapshot(
        reviewer,
        call_key="review_calls",
        field="台词复核端口",
    )
    review_calls, review_external = _delta(
        reviewer_before,
        reviewer_after,
        field="台词复核端口",
    )
    fidelity = parse_and_validate_review(raw_review, action, bundle)
    view = _dialogue_view(
        action,
        contract,
        speaker,
        bundle,
        fidelity,
        generator_id=generator_id,
        generator_model_id=generator_model,
        reviewer_id=reviewer_id,
        reviewer_model_id=reviewer_model,
    )
    return DialogueExecution(
        view=view,
        generation_calls=generation_calls,
        review_calls=review_calls,
        external_model_calls=generation_external + review_external,
        generator_id=generator_id,
        generator_model_id=generator_model,
        reviewer_id=reviewer_id,
        reviewer_model_id=reviewer_model,
    )


def present_timeline(
    source_run: dict[str, Any],
    generator: object,
    reviewer: object,
) -> dict[str, Any]:
    """Add natural bubbles to one completed v20 run without changing decisions."""

    if not isinstance(source_run, dict) or source_run.get("schema") != SOURCE_SCHEMA:
        raise TimelinePresentationError(
            "v28 只消费已完成的 v20 结构化时间线",
            code="SOURCE_TIMELINE_SCHEMA_INVALID",
        )
    supplied_trace = source_run.get("trace_sha256")
    if supplied_trace != _legacy_trace_sha256(source_run):
        raise TimelinePresentationError(
            "v20 源时间线摘要不匹配",
            code="SOURCE_TIMELINE_TRACE_MISMATCH",
        )
    source = deepcopy(source_run)
    output = deepcopy(source)
    seen_action_ids: set[str] = set()
    by_mode = {"dialogue": 0, "host_record": 0}
    by_type: dict[str, int] = {}
    label_counts: dict[str, int] = {}
    dialogue_external = 0
    timeline_entries: list[dict[str, Any]] = []

    for node in output.get("nodes", []):
        for action in node.get("actions", []):
            action_id = _nonempty_text(
                action.get("id") if isinstance(action, dict) else None,
                field="行动编号",
                limit=80,
            )
            if action_id in seen_action_ids:
                raise TimelinePresentationError(
                    f"时间线出现重复行动编号 {action_id}",
                    code="DUPLICATE_ACTION_ID",
                )
            seen_action_ids.add(action_id)
            contract, _ = _validate_action(action)
            action_type = contract["action_type"]
            mode = presentation_mode(action_type)
            if mode == "dialogue":
                execution = execute_dialogue_action(action, generator, reviewer)
                view = execution.view
                dialogue_external += execution.external_model_calls
            else:
                view = _host_record_view(action, contract)
            action["natural_presentation"] = view
            by_mode[mode] += 1
            by_type[action_type] = by_type.get(action_type, 0) + 1
            for label in view["labels"]:
                code = label["code"]
                label_counts[code] = label_counts.get(code, 0) + 1
            timeline_entries.append(
                {
                    "node_id": node.get("id"),
                    "time_label": node.get("time_label"),
                    "action_id": action_id,
                    "actor_name": action.get("actor_name"),
                    "action_type": action_type,
                    "mode": mode,
                    "bubble_text": (
                        view["bubble"]["text"]
                        if view["bubble"] is not None
                        else None
                    ),
                    "host_record_text": (
                        view["host_record"]["text"]
                        if view["host_record"] is not None
                        else None
                    ),
                    "labels": [
                        {
                            "code": label["code"],
                            "text": label["text"],
                            "role": label["role"],
                        }
                        for label in view["labels"]
                    ],
                }
            )

    base_external = source.get("external_model_calls")
    if type(base_external) is not int or base_external < 0:
        raise TimelinePresentationError(
            "源时间线外部调用统计无效",
            code="SOURCE_CALL_ACCOUNTING_INVALID",
        )
    summary = {
        "schema": SUMMARY_SCHEMA,
        "source_schema": SOURCE_SCHEMA,
        "source_trace_sha256": supplied_trace,
        "action_count": sum(by_mode.values()),
        "by_mode": by_mode,
        "by_action_type": dict(sorted(by_type.items())),
        "label_counts": dict(sorted(label_counts.items())),
        "dialogue_generation_calls": by_mode["dialogue"],
        "dialogue_review_calls": by_mode["dialogue"],
        "natural_external_model_calls_reported": dialogue_external,
        "combined_external_model_calls_reported": (
            base_external + dialogue_external
        ),
        "host_suffix_appended_inside_bubbles": False,
        "legacy_v20_public_text_used_as_bubble": False,
        "user_visible_source": "actions[].natural_presentation",
        "label_source": "host_structured_decision_only",
        "model_text_used_to_choose_labels": False,
        "dialogue_action_types": sorted(
            action_type
            for action_type, policy in ACTION_POLICIES.items()
            if policy.mode == "dialogue"
        ),
        "host_record_action_types": sorted(
            action_type
            for action_type, policy in ACTION_POLICIES.items()
            if policy.mode == "host_record"
        ),
    }
    output["source_schema"] = source["schema"]
    output["source_trace_sha256"] = supplied_trace
    output["schema"] = TIMELINE_SCHEMA
    output["engine_version"] = ENGINE_VERSION
    output["mode"] = "offline_synthetic_autonomous_timeline_with_presentation_layer"
    output["evidence_level"] = (
        "synthetic_two_channel_presentation_integration_prototype"
    )
    output["presentation_boundary"] = (
        "机制先固定并校验结构化行动；人物气泡只表达行动者自己的台词原子，"
        "范围、承诺、边界与同意归属由主机写进气泡外标签；计划、直接行动、"
        "观察和公平检查显示为主机时间线记录。旧 v20 public_text 仅留在审计合同，"
        "不得作为 v28 用户气泡。"
    )
    output["legacy_fields_not_for_user_presentation"] = [
        "nodes[].actions[].public_text",
        "nodes[].actions[].structured_action",
    ]
    output["natural_presentation"] = summary
    output["natural_timeline_entries"] = timeline_entries
    output["external_model_calls"] = (
        base_external + dialogue_external
    )
    output["natural_presentation_generation_calls"] = by_mode["dialogue"]
    output["natural_presentation_review_calls"] = by_mode["dialogue"]
    output["natural_presentation_external_model_calls"] = dialogue_external
    stats = output.get("result", {}).get("stats")
    if isinstance(stats, dict):
        stats["external_model_calls"] = base_external + dialogue_external
        stats["natural_bubbles"] = by_mode["dialogue"]
        stats["host_timeline_records"] = by_mode["host_record"]
        stats["natural_presentation_generation_calls"] = by_mode["dialogue"]
        stats["natural_presentation_review_calls"] = by_mode["dialogue"]
    output.pop("trace_sha256", None)
    output["trace_sha256"] = canonical_sha256(output)
    verify_natural_timeline_trace(output)
    return output


def replay_saved(run: dict[str, Any]) -> dict[str, Any]:
    verify_natural_timeline_trace(run)
    return deepcopy(run)


__all__ = [
    "ACTION_POLICIES",
    "ACTION_PRESENTATION_SCHEMA",
    "ALLOWED_MODEL_ID",
    "ActionPolicy",
    "DialogueExecution",
    "ENGINE_VERSION",
    "FRAME_SCHEMA",
    "GENERATION_SCHEMA",
    "REALITY_COMMITMENTS",
    "RELATIONS",
    "REVIEW_REQUEST_SCHEMA",
    "REVIEW_SCHEMA",
    "REVIEW_SUBJECT",
    "SCOPE_RELATIONS",
    "SOURCE_SCHEMA",
    "SPEAKER_BINDINGS",
    "STRENGTH_RELATIONS",
    "SUMMARY_SCHEMA",
    "TIMELINE_SCHEMA",
    "TimelinePresentationError",
    "TimelineUtteranceBundle",
    "TimelineUtteranceReview",
    "boundary_note",
    "canonical_sha256",
    "execute_dialogue_action",
    "generation_request",
    "parse_and_validate_review",
    "parse_utterance_candidate",
    "present_timeline",
    "presentation_mode",
    "replay_saved",
    "review_request",
    "seal_utterance_frame",
    "utterance_atoms",
    "verify_natural_timeline_trace",
]
