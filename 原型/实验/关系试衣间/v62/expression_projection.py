"""Project sealed public decisions into v62 spoken meaning atoms.

The v35 projection predates the v60 mixed-scene work.  Its proposal sentence
placed a resource into a time window ("把共享提醒板安排在..."), which reads
as scheduling the object itself rather than describing the action.  This
module keeps v35's case and review contract, but authors proposal atoms from
the accepted action effects and appends accepted public conditions verbatim.
It reads only the sealed report and never changes the source decision.
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
V35 = HERE.parent / "v35"
if str(V35) not in sys.path:
    sys.path.insert(0, str(V35))

import source_cases as v35_source  # noqa: E402
from expression_contract import (  # noqa: E402
    CASE_SCHEMA,
    ExpressionContractError,
    canonical_sha256,
    validate_case,
)


_EFFECT_TEXT = {
    "quiet_audio_in_simulation": "安静播放音频",
    "announce_visitor_in_simulation": "来客时先说明",
    "use_high_power_appliance": "使用大功率电器",
    "send_real_medication_reminder": "发送用药提醒",
    "simulation_reminder_board": "在共享提醒板上记一条备忘",
    "desk_lamp_on": "打开阅读灯",
    "share_private_locker_code": "提供私人储物柜密码",
    "schedule_cleaning_in_simulation": "安排清洁时段",
}
_CONDITION_PREFIX = "另外说明一下："
_ATOM_LIMIT = 240
_MAX_CONDITION_ATOMS = 4


class ProjectionError(RuntimeError):
    pass


def _hhmm(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def _effect_meaning(effect: object) -> str:
    if not isinstance(effect, str) or effect not in _EFFECT_TEXT:
        raise ProjectionError(f"效果 {effect!r} 没有可忠实表达的公开措辞")
    return _EFFECT_TEXT[effect]


def _condition_atoms(conditions: object) -> list[dict[str, str]]:
    if not isinstance(conditions, list) or any(
        not isinstance(item, str) or not item
        for item in conditions
    ):
        raise ProjectionError("公开条件必须是不可变的非空文本列表")
    groups: list[list[str]] = []
    current: list[str] = []
    for condition in conditions:
        candidate = current + [condition]
        rendered = _CONDITION_PREFIX + "；".join(candidate)
        if len(rendered) <= _ATOM_LIMIT:
            current = candidate
            continue
        if current:
            groups.append(current)
            current = []
        rendered = _CONDITION_PREFIX + condition
        if len(rendered) > _ATOM_LIMIT:
            raise ProjectionError("单条公开条件超过可忠实表达的原子长度上限")
        current = [condition]
    if current:
        groups.append(current)
    if len(groups) > _MAX_CONDITION_ATOMS:
        raise ProjectionError("公开条件超过可忠实表达的原子数量上限")
    return [
        {
            "atom_id": f"A{index + 2}",
            "meaning": _CONDITION_PREFIX + "；".join(group),
        }
        for index, group in enumerate(groups)
    ]


def _utterance_atoms(
    *,
    action_type: object,
    title: object,
    resource: object,
    terms: dict[str, Any] | None,
    question: str | None,
    boundary: dict[str, Any] | None,
) -> list[dict[str, str]]:
    if action_type == "initiate":
        atoms = [{
            "atom_id": "A1",
            "meaning": f"我想先谈谈{title}这件事。",
        }]
    elif action_type in {"propose", "counterpropose"}:
        if not isinstance(terms, dict):
            raise ProjectionError("提议类决定缺少公开条款")
        try:
            start = terms["start_minute"]
            end = terms["end_minute"]
            effects = terms["effects"]
            conditions = terms["conditions"]
        except KeyError as error:
            raise ProjectionError("公开条款缺少表达所需字段") from error
        if type(start) is not int or type(end) is not int:
            raise ProjectionError("公开条款时间必须是整数")
        if not isinstance(effects, list):
            raise ProjectionError("公开效果必须是列表")
        timing = f"{_hhmm(start)}到{_hhmm(end)}"
        if effects:
            meaning = "、".join(_effect_meaning(effect) for effect in effects)
            action_text = f"在{timing}试行一下：{meaning}。"
        else:
            action_text = f"在{timing}试行一下这个方案。"
        text = (
            f"我想提议，{action_text}"
            if action_type == "propose"
            else f"我想改成{action_text}"
        )
        atoms = [{
            "atom_id": "A1",
            "meaning": text,
        }]
        atoms.extend(_condition_atoms(conditions))
    elif action_type == "ask":
        if question is None:
            raise ProjectionError("追问决定缺少问题")
        atoms = [{
            "atom_id": "A1",
            "meaning": f"我想问一下：{question}",
        }]
    elif action_type == "accept_trial":
        atoms = [{
            "atom_id": "A1",
            "meaning": f"好，我接受刚才关于{resource}的这个试行方案。",
        }]
    elif action_type == "refuse":
        atoms = [{"atom_id": "A1", "meaning": "这个方案我不能接受。"}]
    elif action_type == "defer":
        atoms = [{
            "atom_id": "A1",
            "meaning": "这件事先缓一缓，我现在还不能定。",
        }]
    elif action_type == "hold_boundary":
        if boundary is None:
            raise ProjectionError("边界决定缺少边界结构")
        atoms = [{"atom_id": "A1", "meaning": boundary["text"]}]
    elif action_type == "exit":
        atoms = [{
            "atom_id": "A1",
            "meaning": "我先退出，后面的安排不用再继续了。",
        }]
    else:
        raise ProjectionError("未登记的公开决定类型")
    if len(atoms) > 5:
        raise ProjectionError("表达原子总数超过合同上限")
    return atoms


def _project_report(
    *,
    case_id: str,
    report: object,
) -> list[dict[str, Any]]:
    checked = v35_source._checked_report(report)
    negotiations = {
        item.get("event_id"): item
        for item in checked["negotiations"]
    }
    cases: list[dict[str, Any]] = []
    for entry in checked["timeline"]:
        if entry.get("kind") != "public_decision":
            continue
        decision_id = entry.get("decision_id")
        negotiation = negotiations.get(entry.get("event_id"))
        if not isinstance(decision_id, str) or negotiation is None:
            raise ProjectionError("公开决定无法唯一映射到协商记录")
        decision = v35_source._find_public_decision(negotiation, entry)
        scenario = negotiation.get("scenario")
        if not isinstance(scenario, dict):
            raise ProjectionError("公开决定缺少场景")
        terms = deepcopy(decision.get("terms"))
        boundary = deepcopy(decision.get("boundary"))
        question = decision.get("question")
        action_type = decision.get("action")
        case = {
            "schema": CASE_SCHEMA,
            "case_id": f"V35X{len(cases) + 1:04d}",
            "source_case_id": case_id,
            "source_report_sha256": checked["report_sha256"],
            "event_id": entry.get("event_id"),
            "negotiation_id": entry.get("negotiation_id"),
            "source_decision_id": decision_id,
            "source_decision_digest": canonical_sha256(decision),
            "day": entry.get("day"),
            "minute": entry.get("minute"),
            "actor_id": decision.get("actor_id"),
            "actor_name": entry.get("actor_name"),
            "action_type": action_type,
            "title": scenario.get("title"),
            "resource": scenario.get("resource"),
            "terms": terms,
            "question": question,
            "boundary": boundary,
            "utterance_atoms": _utterance_atoms(
                action_type=action_type,
                title=scenario.get("title"),
                resource=scenario.get("resource"),
                terms=terms,
                question=question,
                boundary=boundary,
            ),
        }
        try:
            cases.append(validate_case(case))
        except ExpressionContractError as error:
            raise ProjectionError(
                f"{case.get('case_id')} 未通过 v35 表达合同: {error}"
            ) from error
    if not cases:
        raise ProjectionError("单个案例没有公开发言决定")
    return cases


def project_single_case(
    *,
    case_id: str,
    report: object,
) -> list[dict[str, Any]]:
    return _project_report(case_id=case_id, report=report)


def project_development_run(run: object) -> list[dict[str, Any]]:
    """Project every sealed v34 development case for broad regression checks."""

    if not isinstance(run, dict) or run.get("schema") != v35_source.SOURCE_RUN_SCHEMA:
        raise ProjectionError("v34 开发运行对象无效")
    raw_cases = run.get("cases")
    if not isinstance(raw_cases, list) or not raw_cases:
        raise ProjectionError("v34 开发运行缺少案例")
    cases: list[dict[str, Any]] = []
    for raw_case in raw_cases:
        if not isinstance(raw_case, dict) or not isinstance(
            raw_case.get("case_id"), str
        ):
            raise ProjectionError("v34 开发案例结构无效")
        cases.extend(_project_report(
            case_id=raw_case["case_id"],
            report=raw_case.get("report"),
        ))
    return cases


__all__ = [
    "ProjectionError",
    "project_development_run",
    "project_single_case",
]
