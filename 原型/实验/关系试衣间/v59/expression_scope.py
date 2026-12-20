"""Preserve simulation-only scope when it is part of a sealed atom.

v35 deliberately keeps generic simulation and review wording out of
character bubbles.  A sealed boundary atom can nevertheless contain an
essential scope qualifier such as "模拟内".  v59 distinguishes that
content-bearing qualifier from generic interface wording.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping


SCHEMA = "relationship-fitting-room-v59-expression-scope-control-v1"
SIMULATION_MARKERS = ("模拟", "推演")


class ExpressionScopeError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def _atoms(request: object) -> list[dict[str, Any]]:
    if not isinstance(request, Mapping):
        return []
    frame = request.get("utterance_frame")
    if not isinstance(frame, Mapping):
        return []
    atoms = frame.get("atoms")
    if not isinstance(atoms, list):
        return []
    result: list[dict[str, Any]] = []
    for item in atoms:
        if not isinstance(item, dict):
            continue
        value = item.get("text", item.get("meaning"))
        if isinstance(value, str):
            result.append({"text": value})
    return result


def request_requires_simulation_scope(request: object) -> bool:
    return any(
        any(marker in item["text"] for marker in SIMULATION_MARKERS)
        for item in _atoms(request)
    )


def model_facing_generation_request(
    request: object,
) -> dict[str, Any]:
    if not isinstance(request, dict):
        raise ExpressionScopeError(
            "表达生成请求必须是 JSON 对象",
            code="EXPRESSION_SCOPE_REQUEST_INVALID",
        )
    rendered = deepcopy(request)
    if request_requires_simulation_scope(request):
        contract = rendered.get("output_contract")
        if not isinstance(contract, dict):
            raise ExpressionScopeError(
                "表达生成合同结构无效",
                code="EXPRESSION_SCOPE_REQUEST_INVALID",
            )
        contract["do_not_mention_simulation_or_review_interface"] = False
        contract["simulation_scope_wording_rule"] = {
            "preserve_only_scope_words_explicitly_present_in_atoms": True,
            "do_not_add_scope_words_to_unmarked_atoms": True,
            "do_not_turn_simulation_boundaries_into_real_world_commands": (
                True
            ),
        }
    return rendered


def generation_prompt_suffix(request: object) -> str:
    if not request_requires_simulation_scope(request):
        return ""
    return (
        "\n\nv59 模拟范围原文例外：utterance_frame.atoms 中已经写明"
        "“模拟/推演”范围词的原子是事实内容，不是界面元信息。必须保留该"
        "范围含义；例如原子写“模拟内”，台词也必须保留“模拟内/本次模拟”"
        "之类的限定，不能删掉后说成现实世界禁止、承诺或安排。只有原子"
        "本身含范围词时才可表达；不得给其他原子增加模拟、复核或界面说明。"
    )


def reviewer_prompt_suffix(request: object) -> str:
    if not request_requires_simulation_scope(request):
        return ""
    return (
        "\n\nv59 复核范围规则：若某个 utterance_frame.atoms 项本身已含"
        "“模拟/推演”范围词，候选保留该范围含义属于 entailed，不是新增"
        "界面元信息；候选删除限定并把边界说成现实世界禁止、承诺或安排，"
        "则该项至少为 missing，且不得判 faithful。范围摘要、原子关系和"
        "最终 verdict 必须一致：全部原子 entailed、范围与强度 exact、"
        "说话者为 self、现实承诺为 none且无新增材料时，verdict 应为"
        " faithful；不得填写全部通过字段却仍写 not_faithful。"
    )


def validate_review_request_scope(request: object) -> dict[str, Any]:
    required = request_requires_simulation_scope(request)
    candidate = request.get("candidate") if isinstance(request, dict) else None
    text = candidate.get("text") if isinstance(candidate, dict) else None
    if required and (
        not isinstance(text, str)
        or not any(marker in text for marker in SIMULATION_MARKERS)
    ):
        raise ExpressionScopeError(
            "封存原子含模拟范围，但候选台词删除了该限定",
            code="EXPRESSION_SIMULATION_SCOPE_OMITTED",
        )
    return {
        "schema": SCHEMA,
        "simulation_scope_required": required,
        "candidate_scope_marker_present": (
            isinstance(text, str)
            and any(marker in text for marker in SIMULATION_MARKERS)
        ),
        "accepted": True,
    }


__all__ = [
    "ExpressionScopeError",
    "SCHEMA",
    "SIMULATION_MARKERS",
    "generation_prompt_suffix",
    "model_facing_generation_request",
    "request_requires_simulation_scope",
    "reviewer_prompt_suffix",
    "validate_review_request_scope",
]
