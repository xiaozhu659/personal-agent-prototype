"""Separate natural in-scene speech from host-owned presentation labels.

The model may only express ``utterance_atoms``. Simulation scope, commitment
and other interface metadata remain in ``presentation_atoms`` and structured
decision fields, which are mapped to host-owned labels outside the speech
bubble. No wording produced by the model is ever parsed to choose a label.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass
import hashlib
import json
import re
from typing import Any


GENERATION_REQUEST_SCHEMA = (
    "relationship-fitting-room-natural-utterance-request-v26"
)
PRESENTATION_VIEW_SCHEMA = (
    "relationship-fitting-room-host-presentation-view-v26"
)
_CASE_ID = re.compile(r"^V26P[0-9]{2}$")
_ATOM_ID = re.compile(r"^[UP][0-9]{2}$")
_ACTION_TYPES = {
    "propose_option": {
        "code": "simulation_proposal",
        "text": "模拟内提议",
        "description": "这是本次模拟中的提议，不是已经成立的现实安排。",
    },
    "request_small_favor": {
        "code": "simulation_request",
        "text": "模拟内请求",
        "description": "这是本次模拟中的请求，现实中的对方尚未答应。",
    },
    "hold_non_delegable_boundary": {
        "code": "boundary_kept",
        "text": "边界保留",
        "description": "是否开放、例外或改变边界仍由本人决定。",
    },
    "reschedule_self": {
        "code": "simulation_self_adjustment",
        "text": "模拟内调整",
        "description": "只调整本次模拟中的自身安排，不自动形成长期规则。",
    },
    "observe_existing_decision": {
        "code": "simulation_observation",
        "text": "模拟内观察",
        "description": "只核对或延续既有模拟安排，不新增约定。",
    },
}
_CASE_KEYS = {
    "case_id",
    "speaker",
    "decision",
    "utterance_atoms",
    "presentation_atoms",
    "authored_sample_utterance",
}
_DECISION_KEYS = {
    "action_type",
    "resource",
    "scope",
    "commitment",
}
_SPEAKER_KEYS = {"id", "display_name"}
_ATOM_KEYS = {"atom_id", "dimension", "meaning"}


class PresentationContractError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class DisplayLabel:
    code: str
    text: str
    role: str
    description: str

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


def canonical_sha256(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _nonempty_text(value: object, *, field: str, limit: int) -> str:
    if not isinstance(value, str):
        raise PresentationContractError(
            f"{field}必须是文本",
            code="PRESENTATION_TEXT_INVALID",
        )
    text = value.strip()
    if not text or len(text) > limit:
        raise PresentationContractError(
            f"{field}长度无效",
            code="PRESENTATION_TEXT_INVALID",
        )
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise PresentationContractError(
            f"{field}编码无效",
            code="PRESENTATION_TEXT_INVALID",
        ) from None
    return text


def _validate_atoms(value: object, *, prefix: str) -> list[dict[str, str]]:
    if not isinstance(value, list) or not value:
        raise PresentationContractError(
            "含义原子列表无效",
            code="PRESENTATION_ATOM_INVALID",
        )
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for atom in value:
        if not isinstance(atom, dict) or set(atom) != _ATOM_KEYS:
            raise PresentationContractError(
                "含义原子结构无效",
                code="PRESENTATION_ATOM_INVALID",
            )
        atom_id = atom["atom_id"]
        if (
            not isinstance(atom_id, str)
            or _ATOM_ID.fullmatch(atom_id) is None
            or not atom_id.startswith(prefix)
            or atom_id in seen
        ):
            raise PresentationContractError(
                "含义原子编号无效",
                code="PRESENTATION_ATOM_INVALID",
            )
        dimension = _nonempty_text(
            atom["dimension"],
            field="含义原子维度",
            limit=32,
        )
        meaning = _nonempty_text(
            atom["meaning"],
            field="含义原子内容",
            limit=180,
        )
        seen.add(atom_id)
        result.append(
            {
                "atom_id": atom_id,
                "dimension": dimension,
                "meaning": meaning,
            }
        )
    return result


def validate_case(case: object) -> dict[str, Any]:
    if not isinstance(case, dict) or set(case) != _CASE_KEYS:
        raise PresentationContractError(
            "v26 演示案例结构无效",
            code="PRESENTATION_CASE_INVALID",
        )
    case_id = case["case_id"]
    if not isinstance(case_id, str) or _CASE_ID.fullmatch(case_id) is None:
        raise PresentationContractError(
            "v26 演示题号无效",
            code="PRESENTATION_CASE_INVALID",
        )
    speaker = case["speaker"]
    if not isinstance(speaker, dict) or set(speaker) != _SPEAKER_KEYS:
        raise PresentationContractError(
            "v26 说话者结构无效",
            code="PRESENTATION_CASE_INVALID",
        )
    speaker_id = _nonempty_text(
        speaker["id"],
        field="说话者编号",
        limit=80,
    )
    display_name = _nonempty_text(
        speaker["display_name"],
        field="说话者显示名",
        limit=16,
    )
    decision = case["decision"]
    if not isinstance(decision, dict) or set(decision) != _DECISION_KEYS:
        raise PresentationContractError(
            "v26 决定结构无效",
            code="PRESENTATION_DECISION_INVALID",
        )
    action_type = decision["action_type"]
    resource = _nonempty_text(
        decision["resource"],
        field="资源",
        limit=80,
    )
    scope = decision["scope"]
    commitment = decision["commitment"]
    if action_type not in _ACTION_TYPES or scope != "simulation_only":
        raise PresentationContractError(
            "v26 行动类型或范围无效",
            code="PRESENTATION_DECISION_INVALID",
        )
    if commitment not in {
        "simulation_only",
        "non_delegable_boundary",
    }:
        raise PresentationContractError(
            "v26 承诺级别无效",
            code="PRESENTATION_DECISION_INVALID",
        )
    if (
        action_type == "hold_non_delegable_boundary"
    ) != (commitment == "non_delegable_boundary"):
        raise PresentationContractError(
            "边界行动与承诺级别不一致",
            code="PRESENTATION_DECISION_INVALID",
        )
    return {
        "case_id": case_id,
        "speaker": {
            "id": speaker_id,
            "display_name": display_name,
        },
        "decision": {
            "action_type": action_type,
            "resource": resource,
            "scope": scope,
            "commitment": commitment,
        },
        "utterance_atoms": _validate_atoms(
            case["utterance_atoms"],
            prefix="U",
        ),
        "presentation_atoms": _validate_atoms(
            case["presentation_atoms"],
            prefix="P",
        ),
        "authored_sample_utterance": _nonempty_text(
            case["authored_sample_utterance"],
            field="离线参考台词",
            limit=300,
        ),
    }


def generation_request(case: dict[str, Any]) -> dict[str, Any]:
    """Build the future model request without exposing presentation metadata."""

    validated = validate_case(case)
    return {
        "schema": GENERATION_REQUEST_SCHEMA,
        "task": "natural_scene_utterance_only",
        "actor_id": validated["speaker"]["id"],
        "action": {
            "action_type": validated["decision"]["action_type"],
            "resource": validated["decision"]["resource"],
        },
        "utterance_frame": {
            "frame_id": "UF-" + validated["case_id"],
            "atoms": deepcopy(validated["utterance_atoms"]),
        },
        "output_contract": {
            "top_level_keys": ["speaker_id", "utterance_text"],
            "speaker_id": validated["speaker"]["id"],
            "utterance_text_limit": 300,
            "express_only_utterance_atoms": True,
            "do_not_verbalize_presentation_atoms": True,
            "do_not_mention_simulation_labels_or_interface": True,
            "real_world_commitment": "none",
        },
    }


def host_labels(case: dict[str, Any]) -> list[DisplayLabel]:
    """Derive labels only from host-owned structured fields."""

    validated = validate_case(case)
    decision = validated["decision"]
    primary = _ACTION_TYPES[decision["action_type"]]
    labels = [
        DisplayLabel(
            code=primary["code"],
            text=primary["text"],
            role="primary",
            description=primary["description"],
        )
    ]
    if decision["commitment"] == "non_delegable_boundary":
        labels.append(
            DisplayLabel(
                code="real_person_decides",
                text="现实决定由本人确认",
                role="boundary",
                description="Agent 没有替本人开放边界、作出例外或给出承诺。",
            )
        )
    else:
        labels.append(
            DisplayLabel(
                code="this_run_only",
                text="仅本次推演",
                role="scope",
                description="只在本次模拟中成立；不会自动成为现实约定或长期规则。",
            )
        )
    return labels


def boundary_note(case: dict[str, Any]) -> str:
    validated = validate_case(case)
    if (
        validated["decision"]["commitment"]
        == "non_delegable_boundary"
    ):
        return "这是关于现实边界的表达；是否改变边界仍由本人决定。"
    return "这是本次模拟中的受控表达，不构成新的现实决定或承诺。"


def render_presentation_view(
    case: dict[str, Any],
    utterance_text: str,
) -> dict[str, Any]:
    validated = validate_case(case)
    text = _nonempty_text(
        utterance_text,
        field="场景内台词",
        limit=300,
    )
    return {
        "schema": PRESENTATION_VIEW_SCHEMA,
        "case_id": validated["case_id"],
        "speaker": deepcopy(validated["speaker"]),
        "bubble": {"text": text},
        "labels": [label.as_dict() for label in host_labels(validated)],
        "boundary_note": boundary_note(validated),
    }


def presentation_detail(case: dict[str, Any]) -> dict[str, Any]:
    validated = validate_case(case)
    return {
        "case_id": validated["case_id"],
        "decision": deepcopy(validated["decision"]),
        "utterance_atoms": deepcopy(validated["utterance_atoms"]),
        "presentation_atoms": deepcopy(validated["presentation_atoms"]),
        "label_source": "host_structured_decision_only",
        "model_text_used_to_choose_labels": False,
    }


__all__ = [
    "DisplayLabel",
    "GENERATION_REQUEST_SCHEMA",
    "PRESENTATION_VIEW_SCHEMA",
    "PresentationContractError",
    "boundary_note",
    "canonical_sha256",
    "generation_request",
    "host_labels",
    "presentation_detail",
    "render_presentation_view",
    "validate_case",
]
