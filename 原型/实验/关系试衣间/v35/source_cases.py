"""Read sealed v34 public decisions and project them into v35 cases.

The projection is deliberately one-way and read-only.  v34 remains the
authority for the action, terms, question and boundary.  The utterance atoms
added here are host-authored offline fixture text; they are not model output
and do not change the saved decision.
"""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
from typing import Any

from expression_contract import (
    CASE_SCHEMA,
    ExpressionContractError,
    canonical_sha256,
    validate_case,
)


HERE = Path(__file__).resolve().parent
DEFAULT_SOURCE = (
    HERE.parent / "v34" / "artifacts" / "development-run-v34.json"
)
SOURCE_RUN_SCHEMA = "relationship-fitting-room-v34-development-run-v1"
EXPECTED_SOURCE_FILE_SHA256 = (
    "5d7e54c1d4a50aa5062b8cd66cc2dcbcb62b554131503200d397f940a46181e2"
)
EXPECTED_SOURCE_ARTIFACT_SHA256 = (
    "8b259783862dfc6db74f04685bba2ca72e159c98a684dd094a7039f13e1edb0a"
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


class SourceCaseError(RuntimeError):
    pass


def _load_unique_json(raw: str) -> Any:
    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise SourceCaseError("v34 来源存在重复 JSON 键")
            result[key] = value
        return result

    try:
        return json.loads(raw, object_pairs_hook=unique)
    except SourceCaseError:
        raise
    except Exception as error:
        raise SourceCaseError("v34 来源不是有效 JSON") from error


def load_source_run(path: str | Path | None = None) -> tuple[dict[str, Any], str]:
    source = Path(path) if path is not None else DEFAULT_SOURCE
    try:
        encoded = source.read_bytes()
    except OSError as error:
        raise SourceCaseError("无法读取 v34 来源产物") from error
    file_sha256 = hashlib.sha256(encoded).hexdigest()
    if file_sha256 != EXPECTED_SOURCE_FILE_SHA256:
        raise SourceCaseError("v34 来源文件摘要与冻结值不符")
    try:
        run = _load_unique_json(encoded.decode("utf-8"))
    except UnicodeDecodeError as error:
        raise SourceCaseError("v34 来源编码无效") from error
    if not isinstance(run, dict) or run.get("schema") != SOURCE_RUN_SCHEMA:
        raise SourceCaseError("v34 来源 schema 无效")
    stored = run.get("artifact_sha256")
    material = deepcopy(run)
    material.pop("artifact_sha256", None)
    if (
        stored != EXPECTED_SOURCE_ARTIFACT_SHA256
        or canonical_sha256(material) != stored
    ):
        raise SourceCaseError("v34 来源内部摘要校验失败")
    return run, file_sha256


def _checked_report(report: object) -> dict[str, Any]:
    if not isinstance(report, dict):
        raise SourceCaseError("v34 案例报告无效")
    stored = report.get("report_sha256")
    material = deepcopy(report)
    material.pop("report_sha256", None)
    if not isinstance(stored, str) or canonical_sha256(material) != stored:
        raise SourceCaseError("v34 案例报告摘要校验失败")
    if not isinstance(report.get("timeline"), list):
        raise SourceCaseError("v34 时间线无效")
    if not isinstance(report.get("negotiations"), list):
        raise SourceCaseError("v34 协商记录无效")
    return report


def _hhmm(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def _effects_text(effects: list[str]) -> str:
    if not effects:
        return "当前约定"
    return "、".join(
        _EFFECT_TEXT.get(effect, effect.replace("_", " "))
        for effect in effects
    )


def _utterance_atoms(
    *,
    action_type: str,
    title: str,
    resource: str,
    terms: dict[str, Any] | None,
    question: str | None,
    boundary: dict[str, Any] | None,
) -> list[dict[str, str]]:
    if action_type == "initiate":
        text = f"我想先谈谈{title}这件事。"
    elif action_type in {"propose", "counterpropose"}:
        if terms is None:
            raise SourceCaseError("提议类决定缺少条款")
        timing = (
            f"{_hhmm(terms['start_minute'])}到"
            f"{_hhmm(terms['end_minute'])}"
        )
        effects = _effects_text(terms["effects"])
        prefix = "我提议把" if action_type == "propose" else "我改成"
        text = f"{prefix}{resource}安排在{timing}，试行{effects}。"
    elif action_type == "ask":
        if question is None:
            raise SourceCaseError("追问决定缺少问题")
        text = f"我想问一下：{question}"
    elif action_type == "accept_trial":
        text = f"好，我接受刚才关于{resource}的这个试行方案。"
    elif action_type == "refuse":
        text = "这个方案我不能接受。"
    elif action_type == "defer":
        text = "这件事先缓一缓，我现在还不能定。"
    elif action_type == "hold_boundary":
        if boundary is None:
            raise SourceCaseError("边界决定缺少边界结构")
        text = boundary["text"]
    elif action_type == "exit":
        text = "我先退出，后面的安排不用再继续了。"
    else:
        raise SourceCaseError("未登记的公开决定类型")
    return [{"atom_id": "A1", "meaning": text}]


def _find_public_decision(
    negotiation: dict[str, Any],
    timeline_entry: dict[str, Any],
) -> dict[str, Any]:
    global_id = timeline_entry["decision_id"]
    event_id = timeline_entry["event_id"]
    if (
        not isinstance(global_id, str)
        or not global_id.startswith(event_id + ":")
    ):
        raise SourceCaseError("公开决定的全局编号与事件不一致")
    local_id = global_id[len(event_id) + 1:]
    matches = [
        item
        for item in negotiation.get("decisions", [])
        if item.get("decision_id") == local_id
    ]
    if len(matches) != 1:
        raise SourceCaseError("无法唯一对应 v34 公开决定")
    decision = matches[0]
    for key in ("actor_id", "action"):
        if decision.get(key) != timeline_entry.get(key):
            raise SourceCaseError("公开时间线与原始决定不一致")
    detail = timeline_entry.get("detail")
    if not isinstance(detail, dict):
        raise SourceCaseError("公开决定 detail 无效")
    for key in ("terms", "boundary"):
        if detail.get(key) != decision.get(key):
            raise SourceCaseError(f"公开时间线 {key} 与原始决定不一致")
    return decision


def build_expression_cases(run: object) -> list[dict[str, Any]]:
    if not isinstance(run, dict) or run.get("schema") != SOURCE_RUN_SCHEMA:
        raise SourceCaseError("v34 来源对象无效")
    raw_cases = run.get("cases")
    if not isinstance(raw_cases, list) or len(raw_cases) != 3:
        raise SourceCaseError("v34 来源案例数量无效")
    cases: list[dict[str, Any]] = []
    seen_decision_ids: set[str] = set()
    for raw_case in raw_cases:
        if not isinstance(raw_case, dict):
            raise SourceCaseError("v34 案例项无效")
        report = _checked_report(raw_case.get("report"))
        negotiations_by_event = {
            item.get("event_id"): item
            for item in report["negotiations"]
        }
        for entry in report["timeline"]:
            if entry.get("kind") != "public_decision":
                continue
            decision_id = entry.get("decision_id")
            if (
                not isinstance(decision_id, str)
                or decision_id in seen_decision_ids
            ):
                raise SourceCaseError("公开决定编号缺失或重复")
            seen_decision_ids.add(decision_id)
            negotiation = negotiations_by_event.get(entry.get("event_id"))
            if negotiation is None:
                raise SourceCaseError("公开决定缺少对应协商记录")
            decision = _find_public_decision(negotiation, entry)
            scenario = negotiation.get("scenario")
            if not isinstance(scenario, dict):
                raise SourceCaseError("协商场景无效")
            terms = deepcopy(decision.get("terms"))
            boundary = deepcopy(decision.get("boundary"))
            question = decision.get("question")
            action_type = decision.get("action")
            resource = scenario.get("resource")
            title = scenario.get("title")
            case = {
                "schema": CASE_SCHEMA,
                "case_id": f"V35X{len(cases) + 1:04d}",
                "source_case_id": raw_case.get("case_id"),
                "source_report_sha256": report["report_sha256"],
                "event_id": entry.get("event_id"),
                "negotiation_id": entry.get("negotiation_id"),
                "source_decision_id": decision_id,
                "source_decision_digest": canonical_sha256(decision),
                "day": entry.get("day"),
                "minute": entry.get("minute"),
                "actor_id": decision.get("actor_id"),
                "actor_name": entry.get("actor_name"),
                "action_type": action_type,
                "title": title,
                "resource": resource,
                "terms": terms,
                "question": question,
                "boundary": boundary,
                "utterance_atoms": _utterance_atoms(
                    action_type=action_type,
                    title=title,
                    resource=resource,
                    terms=terms,
                    question=question,
                    boundary=boundary,
                ),
            }
            try:
                cases.append(validate_case(case))
            except ExpressionContractError as error:
                raise SourceCaseError(
                    f"{case.get('case_id')} 未通过表达合同: {error}"
                ) from error
    if not cases:
        raise SourceCaseError("v34 来源没有公开决定")
    return cases


def load_expression_cases(
    path: str | Path | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    run, file_sha256 = load_source_run(path)
    cases = build_expression_cases(run)
    metadata = {
        "source_schema": SOURCE_RUN_SCHEMA,
        "source_file_sha256": file_sha256,
        "source_artifact_sha256": run["artifact_sha256"],
        "source_case_count": len(run["cases"]),
    }
    return cases, metadata


__all__ = [
    "DEFAULT_SOURCE",
    "EXPECTED_SOURCE_ARTIFACT_SHA256",
    "EXPECTED_SOURCE_FILE_SHA256",
    "SourceCaseError",
    "build_expression_cases",
    "load_expression_cases",
    "load_source_run",
]
