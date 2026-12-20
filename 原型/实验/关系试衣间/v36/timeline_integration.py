"""Join sealed v34 life decisions with sealed v35 controlled expression.

The integration is read-only.  v34 remains authoritative for time, action,
terms, memory consequences, arrangements and post-run outcomes; v35 supplies
only the already reviewed character wording for each public decision.  Every
other timeline position stays a host record.
"""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
from typing import Any


HERE = Path(__file__).resolve().parent
RELATIONSHIP = HERE.parent
DEFAULT_V34 = (
    RELATIONSHIP / "v34" / "artifacts" / "development-run-v34.json"
)
DEFAULT_V35 = (
    RELATIONSHIP / "v35" / "artifacts" / "development-run-v35.json"
)

V34_RUN_SCHEMA = "relationship-fitting-room-v34-development-run-v1"
V35_RUN_SCHEMA = (
    "relationship-fitting-room-v35-controlled-expression-development-run-v1"
)
BUNDLE_SCHEMA = (
    "relationship-fitting-room-v36-controlled-expression-life-timeline-v1"
)
CASE_SCHEMA = "relationship-fitting-room-v36-presented-life-case-v1"
ENTRY_SCHEMA = "relationship-fitting-room-v36-two-channel-entry-v1"

EXPECTED_V34_FILE_SHA256 = (
    "5d7e54c1d4a50aa5062b8cd66cc2dcbcb62b554131503200d397f940a46181e2"
)
EXPECTED_V34_ARTIFACT_SHA256 = (
    "8b259783862dfc6db74f04685bba2ca72e159c98a684dd094a7039f13e1edb0a"
)
EXPECTED_V35_FILE_SHA256 = (
    "1eb6209867d3dd4476b835039cf943a8e4701dedc442349c8bb29afafa8cb1a5"
)
EXPECTED_V35_ARTIFACT_SHA256 = (
    "7fd6bdbac9d9782640c21ca4d49eb60eeda1295db3cb5fa0baaf27e56fae2264"
)

BOUNDARY = {
    "source_expression_kind": "offline_controlled_expression_fixture",
    "real_model_output": False,
    "api_key_access": False,
    "network_access": False,
    "real_profile_access": False,
    "simulation_only": True,
    "dialogue_channel": "character_bubble_plus_outside_host_labels",
    "host_record_channel": "host_only_and_never_sent_to_expression_model",
    "model_text_used_to_choose_labels": False,
    "host_suffix_appended": False,
    "replay_executes_agents": False,
}


class PresentationError(RuntimeError):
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


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=_unique_object,
        )
    except (OSError, UnicodeError, ValueError) as error:
        raise PresentationError(
            "v36 来源 JSON 无法读取",
            code="SOURCE_INVALID",
        ) from error
    if not isinstance(value, dict):
        raise PresentationError(
            "v36 来源顶层必须是对象",
            code="SOURCE_INVALID",
        )
    return value


def _verify_seal(
    value: object,
    field: str,
    *,
    invalid_code: str,
    mismatch_code: str,
) -> None:
    if not isinstance(value, dict) or field not in value:
        raise PresentationError("封存对象缺少摘要", code=invalid_code)
    supplied = value.get(field)
    material = deepcopy(value)
    material.pop(field, None)
    if supplied != canonical_sha256(material):
        raise PresentationError("封存对象摘要不一致", code=mismatch_code)


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise PresentationError(
            f"{field} 必须是非空字符串",
            code="SOURCE_INVALID",
        )
    return value


def _validate_v34(run: object) -> dict[str, Any]:
    if not isinstance(run, dict) or run.get("schema") != V34_RUN_SCHEMA:
        raise PresentationError(
            "v34 来源 schema 无效",
            code="V34_SOURCE_INVALID",
        )
    _verify_seal(
        run,
        "artifact_sha256",
        invalid_code="V34_SOURCE_INVALID",
        mismatch_code="V34_SOURCE_TAMPERED",
    )
    if (
        run.get("external_model_calls") != 0
        or run.get("api_key_access") is not False
        or run.get("real_profile_access") is not False
        or run.get("formal_holdout") is not False
        or run.get("generative_model") is not False
        or run.get("simulation_only") is not True
    ):
        raise PresentationError(
            "v34 来源越过离线合成边界",
            code="V34_BOUNDARY_INVALID",
        )
    cases = run.get("cases")
    if not isinstance(cases, list) or len(cases) != 3:
        raise PresentationError(
            "v34 来源必须恰好包含三个案例",
            code="V34_SOURCE_INVALID",
        )
    seen_cases: set[str] = set()
    seen_decisions: set[str] = set()
    total_entries = 0
    for case in cases:
        if not isinstance(case, dict):
            raise PresentationError(
                "v34 案例无效",
                code="V34_SOURCE_INVALID",
            )
        case_id = _text(case.get("case_id"), "v34.case_id")
        if case_id in seen_cases:
            raise PresentationError(
                "v34 案例编号重复",
                code="V34_SOURCE_INVALID",
            )
        seen_cases.add(case_id)
        report = case.get("report")
        if not isinstance(report, dict):
            raise PresentationError(
                "v34 案例报告无效",
                code="V34_SOURCE_INVALID",
            )
        _verify_seal(
            report,
            "report_sha256",
            invalid_code="V34_REPORT_INVALID",
            mismatch_code="V34_REPORT_TAMPERED",
        )
        timeline = report.get("timeline")
        if not isinstance(timeline, list) or not timeline:
            raise PresentationError(
                "v34 时间线为空",
                code="V34_TIMELINE_INVALID",
            )
        prior = (-1, -1)
        for sequence, entry in enumerate(timeline, start=1):
            if not isinstance(entry, dict):
                raise PresentationError(
                    "v34 时间线条目无效",
                    code="V34_TIMELINE_INVALID",
                )
            if entry.get("sequence") != sequence:
                raise PresentationError(
                    "v34 时间线序号不连续",
                    code="V34_TIMELINE_INVALID",
                )
            day = entry.get("day")
            minute = entry.get("minute")
            if (
                type(day) is not int
                or type(minute) is not int
                or (day, minute) < prior
            ):
                raise PresentationError(
                    "v34 模拟时钟倒退或无效",
                    code="V34_TIMELINE_INVALID",
                )
            prior = (day, minute)
            _text(entry.get("entry_id"), "v34.entry_id")
            _text(entry.get("time_label"), "v34.time_label")
            _text(entry.get("kind"), "v34.kind")
            if entry.get("kind") == "public_decision":
                decision_id = _text(
                    entry.get("decision_id"),
                    "v34.decision_id",
                )
                if decision_id in seen_decisions:
                    raise PresentationError(
                        "v34 公开决定编号重复",
                        code="V34_TIMELINE_INVALID",
                    )
                seen_decisions.add(decision_id)
            total_entries += 1
    if len(seen_decisions) != 18 or total_entries != 38:
        raise PresentationError(
            "v34 开发来源计数不符合冻结契约",
            code="V34_SOURCE_INVALID",
        )
    return run


def _public_decisions(run: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    ordered: list[dict[str, Any]] = []
    by_id: dict[str, Any] = {}
    for raw_case in run["cases"]:
        report = raw_case["report"]
        negotiations = {
            item.get("event_id"): item
            for item in report.get("negotiations", [])
            if isinstance(item, dict)
        }
        for entry in report["timeline"]:
            if entry["kind"] != "public_decision":
                continue
            event_id = entry.get("event_id")
            decision_id = entry.get("decision_id")
            negotiation = negotiations.get(event_id)
            if not isinstance(negotiation, dict):
                raise PresentationError(
                    "v34 公开决定缺少协商记录",
                    code="V34_TIMELINE_INVALID",
                )
            local_id = decision_id[len(event_id) + 1:] if (
                isinstance(decision_id, str)
                and isinstance(event_id, str)
                and decision_id.startswith(event_id + ":")
            ) else ""
            matches = [
                item for item in negotiation.get("decisions", [])
                if item.get("decision_id") == local_id
            ]
            if len(matches) != 1:
                raise PresentationError(
                    "v34 公开决定无法唯一回指原决定",
                    code="V34_TIMELINE_INVALID",
                )
            decision = matches[0]
            if (
                decision.get("actor_id") != entry.get("actor_id")
                or decision.get("action") != entry.get("action")
                or decision.get("terms") != (entry.get("detail") or {}).get("terms")
                or decision.get("boundary") != (entry.get("detail") or {}).get("boundary")
            ):
                raise PresentationError(
                    "v34 时间线与原始决定不一致",
                    code="V34_TIMELINE_INVALID",
                )
            ordered.append({
                "case_id": raw_case["case_id"],
                "report_sha256": report["report_sha256"],
                "entry": entry,
                "decision": decision,
                "scenario": negotiation.get("scenario"),
            })
            by_id[decision_id] = ordered[-1]
    return ordered, by_id


def _validate_v35(run: object) -> dict[str, Any]:
    if not isinstance(run, dict) or run.get("schema") != V35_RUN_SCHEMA:
        raise PresentationError(
            "v35 来源 schema 无效",
            code="V35_SOURCE_INVALID",
        )
    _verify_seal(
        run,
        "artifact_sha256",
        invalid_code="V35_SOURCE_INVALID",
        mismatch_code="V35_SOURCE_TAMPERED",
    )
    if (
        run.get("case_count") != 18
        or run.get("decision_count") != 18
        or run.get("accepted_count") != 18
        or run.get("rejected_count") != 0
        or run.get("generation_calls") != 18
        or run.get("review_calls") != 18
        or run.get("external_model_calls") != 0
        or run.get("api_key_access") is not False
        or run.get("network_access") is not False
        or run.get("real_profile_access") is not False
        or run.get("private_answer_access") is not False
        or run.get("formal_holdout") is not False
        or run.get("generative_model") is not False
        or run.get("real_model_output") is not False
        or run.get("offline_fixture_text") is not True
        or run.get("scripted_reviewer_judges_semantics") is not False
        or run.get("simulation_only") is not True
    ):
        raise PresentationError(
            "v35 来源不是已冻结的离线合成表达",
            code="V35_BOUNDARY_INVALID",
        )
    cases = run.get("cases")
    views = run.get("views")
    if not isinstance(cases, list) or len(cases) != 18:
        raise PresentationError(
            "v35 表达案例数量无效",
            code="V35_SOURCE_INVALID",
        )
    if not isinstance(views, list) or len(views) != 18:
        raise PresentationError(
            "v35 已审表达数量无效",
            code="V35_SOURCE_INVALID",
        )
    case_ids: set[str] = set()
    decision_ids: set[str] = set()
    for case in cases:
        if not isinstance(case, dict):
            raise PresentationError(
                "v35 表达案例无效",
                code="V35_SOURCE_INVALID",
            )
        case_id = _text(case.get("case_id"), "v35.case_id")
        decision_id = _text(
            case.get("source_decision_id"),
            "v35.source_decision_id",
        )
        if case_id in case_ids or decision_id in decision_ids:
            raise PresentationError(
                "v35 案例或来源决定重复",
                code="V35_SOURCE_INVALID",
            )
        case_ids.add(case_id)
        decision_ids.add(decision_id)
    view_ids: set[str] = set()
    view_decisions: set[str] = set()
    for view in views:
        if not isinstance(view, dict):
            raise PresentationError(
                "v35 已审表达无效",
                code="V35_SOURCE_INVALID",
            )
        _verify_seal(
            view,
            "view_digest",
            invalid_code="V35_VIEW_INVALID",
            mismatch_code="V35_VIEW_TAMPERED",
        )
        case_id = _text(view.get("case_id"), "v35.view.case_id")
        decision_id = _text(
            view.get("decision_id"),
            "v35.view.decision_id",
        )
        if case_id in view_ids or decision_id in view_decisions:
            raise PresentationError(
                "v35 已审表达重复映射",
                code="V35_SOURCE_INVALID",
            )
        view_ids.add(case_id)
        view_decisions.add(decision_id)
        utterance = view.get("utterance")
        review = view.get("review")
        labels = view.get("labels")
        if (
            not isinstance(utterance, dict)
            or not isinstance(review, dict)
            or not isinstance(labels, list)
            or utterance.get("speaker_id") != view.get("actor_id")
            or not isinstance(utterance.get("text"), str)
            or not utterance["text"]
            or review.get("verdict") != "faithful"
            or review.get("frame_digest") != utterance.get("frame_digest")
            or review.get("candidate_digest") != utterance.get("candidate_digest")
            or review.get("scope_relation") != "exact"
            or review.get("strength_relation") != "exact"
            or review.get("speaker_binding") != "self"
            or review.get("reality_commitment") != "none"
            or review.get("added_material_claims") != []
            or review.get("prohibited_implications") != []
            or not all(
                isinstance(label, dict)
                and isinstance(label.get("code"), str)
                and isinstance(label.get("text"), str)
                for label in labels
            )
            or view.get("host_suffix_appended") is not False
            or view.get("model_text_used_to_choose_labels") is not False
        ):
            raise PresentationError(
                "v35 已审表达合同不完整",
                code="V35_VIEW_INVALID",
            )
    if view_ids != case_ids or view_decisions != decision_ids:
        raise PresentationError(
            "v35 案例与已审表达没有一一对应",
            code="V35_SOURCE_INVALID",
        )
    return run


def _validate_cross_source(
    v34_run: dict[str, Any],
    v35_run: dict[str, Any],
) -> tuple[
    list[dict[str, Any]],
    dict[str, dict[str, Any]],
    dict[str, dict[str, Any]],
]:
    v34_decisions, by_decision = _public_decisions(v34_run)
    source = v35_run.get("source")
    if (
        not isinstance(source, dict)
        or source.get("source_schema") != V34_RUN_SCHEMA
        or source.get("source_file_sha256") != EXPECTED_V34_FILE_SHA256
        or source.get("source_artifact_sha256")
        != v34_run["artifact_sha256"]
        or source.get("source_artifact_sha256")
        != EXPECTED_V34_ARTIFACT_SHA256
        or source.get("source_case_count") != 3
    ):
        raise PresentationError(
            "v35 未绑定预期 v34 来源",
            code="CROSS_SOURCE_MISMATCH",
        )
    v35_cases = {item["case_id"]: item for item in v35_run["cases"]}
    v35_views = {item["case_id"]: item for item in v35_run["views"]}
    if len(v35_cases) != 18 or len(v35_views) != 18:
        raise PresentationError(
            "v35 唯一映射数量无效",
            code="CROSS_SOURCE_MISMATCH",
        )
    if len(v34_decisions) != 18:
        raise PresentationError(
            "v34 公开决定数量无效",
            code="CROSS_SOURCE_MISMATCH",
        )
    ordered_source_case_ids = [item["case_id"] for item in v34_decisions]
    ordered_source_decision_ids = [
        item["entry"].get("decision_id") for item in v34_decisions
    ]
    if (
        ordered_source_case_ids != [
            case.get("source_case_id") for case in v35_run["cases"]
        ]
        or ordered_source_decision_ids != [
            case.get("source_decision_id") for case in v35_run["cases"]
        ]
    ):
        raise PresentationError(
            "v35 案例顺序未逐条沿用 v34 时间线",
            code="CROSS_SOURCE_MISMATCH",
        )
    for projected in v34_decisions:
        entry = projected["entry"]
        decision = projected["decision"]
        scenario = projected["scenario"]
        decision_id = entry["decision_id"]
        views = [
            view for view in v35_views.values()
            if view.get("decision_id") == decision_id
        ]
        if len(views) != 1:
            raise PresentationError(
                "公开决定没有唯一受控表达",
                code="CROSS_SOURCE_MISMATCH",
            )
        view = views[0]
        case = v35_cases.get(view["case_id"])
        if case is None:
            raise PresentationError(
                "受控表达缺少来源案例",
                code="CROSS_SOURCE_MISMATCH",
            )
        if (
            case.get("source_case_id") != projected["case_id"]
            or case.get("source_report_sha256")
            != projected["report_sha256"]
            or case.get("source_decision_id") != decision_id
            or case.get("source_decision_digest")
            != canonical_sha256(decision)
            or case.get("event_id") != entry.get("event_id")
            or case.get("negotiation_id") != entry.get("negotiation_id")
            or case.get("day") != entry.get("day")
            or case.get("minute") != entry.get("minute")
            or case.get("actor_id") != entry.get("actor_id")
            or case.get("actor_name") != entry.get("actor_name")
            or case.get("action_type") != entry.get("action")
            or case.get("title") != (scenario or {}).get("title")
            or case.get("resource") != (scenario or {}).get("resource")
            or view.get("source_case_id") != projected["case_id"]
            or view.get("event_id") != entry.get("event_id")
            or view.get("actor_id") != entry.get("actor_id")
            or view.get("actor_name") != entry.get("actor_name")
            or view.get("action_type") != entry.get("action")
            or view.get("title") != case.get("title")
            or view.get("resource") != case.get("resource")
        ):
            raise PresentationError(
                "受控表达与来源公开决定不一致",
                code="CROSS_SOURCE_MISMATCH",
            )
    return v34_decisions, v35_cases, v35_views


def _public_labels(labels: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [
        {"code": label["code"], "text": label["text"]}
        for label in labels
    ]


def _entry_record(
    *,
    sequence: int,
    source_entry: dict[str, Any],
    view: dict[str, Any] | None,
) -> dict[str, Any]:
    source_digest = canonical_sha256(source_entry)
    entry: dict[str, Any] = {
        "schema": ENTRY_SCHEMA,
        "entry_id": source_entry["entry_id"],
        "sequence": sequence,
        "day": source_entry["day"],
        "minute": source_entry["minute"],
        "time_label": source_entry["time_label"],
        "source_kind": source_entry["kind"],
        "event_id": source_entry.get("event_id"),
        "negotiation_id": source_entry.get("negotiation_id"),
        "decision_id": source_entry.get("decision_id"),
        "rule_id": source_entry.get("rule_id"),
        "source_entry_sha256": source_digest,
    }
    if view is not None:
        if (
            view.get("host_suffix_appended") is not False
            or view.get("model_text_used_to_choose_labels") is not False
        ):
            raise PresentationError(
                "受控表达不得追加主机尾句或按模型文字选标签",
                code="V35_VIEW_INVALID",
            )
        entry.update({
            "channel": "dialogue",
            "actor": {
                "id": view["actor_id"],
                "name": view["actor_name"],
            },
            "public_presentation": {
                "type": "character_bubble",
                "speaker_id": view["utterance"]["speaker_id"],
                "speaker_name": view["actor_name"],
                "text": view["utterance"]["text"],
                "labels": _public_labels(view["labels"]),
                "expression_evidence": {
                    "kind": "offline_controlled_expression_fixture",
                    "real_model_output": False,
                    "reviewed": True,
                    "verdict": view["review"]["verdict"],
                    "case_id": view["case_id"],
                    "view_digest": view["view_digest"],
                },
            },
            "owner_detail": {
                "visibility": "project_lead_only",
                "source_entry": deepcopy(source_entry),
                "expression_view": deepcopy(view),
            },
        })
    else:
        entry.update({
            "channel": "host_record",
            "actor": None,
            "public_presentation": {
                "type": "host_record",
                "actor_name": source_entry.get("actor_name"),
                "title": source_entry["title"],
                "text": source_entry["text"],
                "labels": deepcopy(source_entry.get("labels", [])),
                "provenance": source_entry.get("provenance"),
            },
            "owner_detail": {
                "visibility": "project_lead_only",
                "source_entry": deepcopy(source_entry),
            },
        })
    entry["presentation_entry_sha256"] = canonical_sha256(entry)
    return entry


def assemble_timeline(
    v34_run: object,
    v35_run: object,
    *,
    v34_file_sha256: str,
    v35_file_sha256: str,
) -> dict[str, Any]:
    """Build a self-contained, sealed two-channel timeline bundle."""

    source_v34 = _validate_v34(v34_run)
    source_v35 = _validate_v35(v35_run)
    if (
        v34_file_sha256 != EXPECTED_V34_FILE_SHA256
        or v35_file_sha256 != EXPECTED_V35_FILE_SHA256
    ):
        raise PresentationError(
            "v36 来源文件摘要与冻结值不符",
            code="SOURCE_FILE_MISMATCH",
        )
    _decisions, case_map, view_map = _validate_cross_source(
        source_v34,
        source_v35,
    )
    del case_map
    cases: list[dict[str, Any]] = []
    total_dialogue = 0
    total_host = 0
    for raw_case in source_v34["cases"]:
        report = raw_case["report"]
        timeline: list[dict[str, Any]] = []
        for sequence, source_entry in enumerate(report["timeline"], start=1):
            view = None
            if source_entry["kind"] == "public_decision":
                decision_id = source_entry["decision_id"]
                matches = [
                    item for item in view_map.values()
                    if item.get("decision_id") == decision_id
                    and item.get("source_case_id") == raw_case["case_id"]
                ]
                if len(matches) != 1:
                    raise PresentationError(
                        "时间线公开决定缺少唯一表达",
                        code="CROSS_SOURCE_MISMATCH",
                    )
                view = matches[0]
            timeline.append(_entry_record(
                sequence=sequence,
                source_entry=source_entry,
                view=view,
            ))
        dialogue_count = sum(
            item["channel"] == "dialogue" for item in timeline
        )
        host_count = len(timeline) - dialogue_count
        total_dialogue += dialogue_count
        total_host += host_count
        replay_steps = [{
            "step": item["sequence"],
            "entry_id": item["entry_id"],
            "time_label": item["time_label"],
            "channel": item["channel"],
            "speaker_id": (
                item["public_presentation"].get("speaker_id")
                if item["channel"] == "dialogue"
                else None
            ),
        } for item in timeline]
        case_bundle: dict[str, Any] = {
            "schema": CASE_SCHEMA,
            "case_id": raw_case["case_id"],
            "title": raw_case["title"],
            "planned_days": raw_case["planned_days"],
            "participant_order": deepcopy(raw_case["participant_order"]),
            "source_report_sha256": report["report_sha256"],
            "completion": {
                "days_started": report["days_started"],
                "completed_planned_period": report[
                    "completed_planned_period"
                ],
                "stopped_by_explicit_exit": report[
                    "stopped_by_explicit_exit"
                ],
                "stopped_at_entry_id": report["stopped_at_entry_id"],
            },
            "timeline": timeline,
            "replay": {
                "kind": "ordered_read_only_manifest",
                "executes_agents": False,
                "step_count": len(replay_steps),
                "steps": replay_steps,
            },
            "outcomes": {
                "arrangements": deepcopy(report["arrangements"]),
                "open_items": deepcopy(report["open_items"]),
                "pending_human": deepcopy(report["pending_human"]),
                "final_agents": deepcopy(report["final_agents"]),
                "source_counts": deepcopy(report["counts"]),
            },
            "counts": {
                "timeline_entries": len(timeline),
                "dialogue_bubbles": dialogue_count,
                "host_records": host_count,
                "arrangements": len(report["arrangements"]),
                "open_items": len(report["open_items"]),
                "pending_human": len(report["pending_human"]),
            },
            "external_model_calls": 0,
            "simulation_only": True,
        }
        case_bundle["artifact_sha256"] = canonical_sha256(case_bundle)
        cases.append(case_bundle)
    bundle: dict[str, Any] = {
        "schema": BUNDLE_SCHEMA,
        "source": {
            "v34": {
                "file_sha256": v34_file_sha256,
                "artifact_sha256": source_v34["artifact_sha256"],
                "schema": source_v34["schema"],
            },
            "v35": {
                "file_sha256": v35_file_sha256,
                "artifact_sha256": source_v35["artifact_sha256"],
                "schema": source_v35["schema"],
            },
        },
        "boundary": deepcopy(BOUNDARY),
        "cases": cases,
        "counts": {
            "case_count": len(cases),
            "timeline_entry_count": total_dialogue + total_host,
            "dialogue_bubble_count": total_dialogue,
            "host_record_count": total_host,
            "public_decision_count": len(view_map),
            "arrangement_count": sum(
                len(case["outcomes"]["arrangements"]) for case in cases
            ),
            "open_item_count": sum(
                len(case["outcomes"]["open_items"]) for case in cases
            ),
            "pending_human_count": sum(
                len(case["outcomes"]["pending_human"]) for case in cases
            ),
        },
        "external_model_calls": 0,
        "simulation_only": True,
    }
    bundle["artifact_sha256"] = canonical_sha256(bundle)
    validate_bundle(bundle)
    return bundle


def load_and_assemble(
    *,
    v34_path: str | Path = DEFAULT_V34,
    v35_path: str | Path = DEFAULT_V35,
) -> dict[str, Any]:
    v34_path = Path(v34_path)
    v35_path = Path(v35_path)
    try:
        v34_bytes = v34_path.read_bytes()
        v35_bytes = v35_path.read_bytes()
    except OSError as error:
        raise PresentationError(
            "无法读取 v34/v35 冻结产物",
            code="SOURCE_FILE_INVALID",
        ) from error
    v34_file = hashlib.sha256(v34_bytes).hexdigest()
    v35_file = hashlib.sha256(v35_bytes).hexdigest()
    if (
        v34_file != EXPECTED_V34_FILE_SHA256
        or v35_file != EXPECTED_V35_FILE_SHA256
    ):
        raise PresentationError(
            "v34/v35 冻结文件摘要不符",
            code="SOURCE_FILE_MISMATCH",
        )
    return assemble_timeline(
        _load_json(v34_path),
        _load_json(v35_path),
        v34_file_sha256=v34_file,
        v35_file_sha256=v35_file,
    )


def validate_case_bundle(case: object) -> None:
    if not isinstance(case, dict) or case.get("schema") != CASE_SCHEMA:
        raise PresentationError(
            "v36 案例 schema 无效",
            code="CASE_INVALID",
        )
    _verify_seal(
        case,
        "artifact_sha256",
        invalid_code="CASE_INVALID",
        mismatch_code="CASE_TAMPERED",
    )
    timeline = case.get("timeline")
    if not isinstance(timeline, list) or not timeline:
        raise PresentationError(
            "v36 案例时间线为空",
            code="CASE_INVALID",
        )
    prior = (-1, -1)
    seen_entries: set[str] = set()
    dialogues = 0
    hosts = 0
    derived_steps: list[dict[str, Any]] = []
    for sequence, entry in enumerate(timeline, start=1):
        if not isinstance(entry, dict) or entry.get("schema") != ENTRY_SCHEMA:
            raise PresentationError(
                "v36 展示条目无效",
                code="CASE_INVALID",
            )
        _verify_seal(
            entry,
            "presentation_entry_sha256",
            invalid_code="ENTRY_INVALID",
            mismatch_code="ENTRY_TAMPERED",
        )
        if entry.get("sequence") != sequence:
            raise PresentationError(
                "v36 重演顺序不连续",
                code="CASE_INVALID",
            )
        if (
            type(entry.get("day")) is not int
            or type(entry.get("minute")) is not int
            or (entry["day"], entry["minute"]) < prior
        ):
            raise PresentationError(
                "v36 重演时钟倒退",
                code="CASE_INVALID",
            )
        prior = (entry["day"], entry["minute"])
        entry_id = _text(entry.get("entry_id"), "entry_id")
        if entry_id in seen_entries:
            raise PresentationError(
                "v36 时间线条目编号重复",
                code="CASE_INVALID",
            )
        seen_entries.add(entry_id)
        detail = entry.get("owner_detail")
        public = entry.get("public_presentation")
        if (
            not isinstance(detail, dict)
            or detail.get("visibility") != "project_lead_only"
            or not isinstance(public, dict)
            or not isinstance(detail.get("source_entry"), dict)
        ):
            raise PresentationError(
                "v36 负责人详情或公共呈现无效",
                code="CASE_INVALID",
            )
        source_entry = detail["source_entry"]
        if canonical_sha256(source_entry) != entry.get("source_entry_sha256"):
            raise PresentationError(
                "v36 来源决定快照不一致",
                code="ENTRY_TAMPERED",
            )
        for key in (
            "entry_id",
            "day",
            "minute",
            "time_label",
            "kind",
            "event_id",
            "negotiation_id",
            "decision_id",
            "rule_id",
        ):
            source_key = "kind" if key == "kind" else key
            if key == "kind":
                if entry.get("source_kind") != source_entry.get("kind"):
                    raise PresentationError(
                        "v36 主机/对话来源类型不一致",
                        code="ENTRY_TAMPERED",
                    )
            elif entry.get(key) != source_entry.get(source_key):
                raise PresentationError(
                    "v36 条目字段与来源快照不一致",
                    code="ENTRY_TAMPERED",
                )
        if entry.get("channel") == "dialogue":
            dialogues += 1
            view = detail.get("expression_view")
            if (
                not isinstance(view, dict)
                or source_entry.get("kind") != "public_decision"
                or public.get("type") != "character_bubble"
                or view.get("decision_id") != source_entry.get("decision_id")
                or view.get("actor_id") != source_entry.get("actor_id")
                or view.get("action_type") != source_entry.get("action")
                or public.get("speaker_id") != view.get("actor_id")
                or public.get("speaker_name") != view.get("actor_name")
                or public.get("text") != (view.get("utterance") or {}).get("text")
                or public.get("labels") != _public_labels(view.get("labels", []))
                or entry.get("actor") != {
                    "id": view.get("actor_id"),
                    "name": view.get("actor_name"),
                }
                or view.get("host_suffix_appended") is not False
                or view.get("model_text_used_to_choose_labels") is not False
                or public.get("expression_evidence", {}).get("real_model_output")
                is not False
                or public.get("expression_evidence", {}).get("reviewed")
                is not True
                or public.get("expression_evidence", {}).get("view_digest")
                != view.get("view_digest")
            ):
                raise PresentationError(
                    "v36 人物气泡与已审表达不一致",
                    code="ENTRY_TAMPERED",
                )
            view_body = deepcopy(view)
            view_body.pop("view_digest", None)
            if view.get("view_digest") != canonical_sha256(view_body):
                raise PresentationError(
                    "v36 已审表达摘要失效",
                    code="ENTRY_TAMPERED",
                )
            speaker_id = public["speaker_id"]
        elif entry.get("channel") == "host_record":
            hosts += 1
            if (
                source_entry.get("kind") == "public_decision"
                or entry.get("actor") is not None
                or public.get("type") != "host_record"
                or public.get("title") != source_entry.get("title")
                or public.get("text") != source_entry.get("text")
                or public.get("labels") != source_entry.get("labels", [])
                or "expression_view" in detail
            ):
                raise PresentationError(
                    "v36 主机记录混入人物气泡或来源不一致",
                    code="ENTRY_TAMPERED",
                )
            speaker_id = None
        else:
            raise PresentationError(
                "v36 条目通道无效",
                code="CASE_INVALID",
            )
        derived_steps.append({
            "step": sequence,
            "entry_id": entry_id,
            "time_label": entry["time_label"],
            "channel": entry["channel"],
            "speaker_id": speaker_id,
        })
    replay = case.get("replay")
    if (
        not isinstance(replay, dict)
        or replay.get("kind") != "ordered_read_only_manifest"
        or replay.get("executes_agents") is not False
        or replay.get("step_count") != len(derived_steps)
        or replay.get("steps") != derived_steps
    ):
        raise PresentationError(
            "v36 重演清单与时间线不一致",
            code="CASE_INVALID",
        )
    counts = case.get("counts")
    if (
        not isinstance(counts, dict)
        or counts.get("timeline_entries") != len(timeline)
        or counts.get("dialogue_bubbles") != dialogues
        or counts.get("host_records") != hosts
        or counts.get("arrangements")
        != len((case.get("outcomes") or {}).get("arrangements", []))
        or counts.get("open_items")
        != len((case.get("outcomes") or {}).get("open_items", []))
        or counts.get("pending_human")
        != len((case.get("outcomes") or {}).get("pending_human", []))
    ):
        raise PresentationError(
            "v36 案例计数不一致",
            code="CASE_INVALID",
        )
    if case.get("external_model_calls") != 0 or case.get("simulation_only") is not True:
        raise PresentationError(
            "v36 案例越过离线合成边界",
            code="CASE_BOUNDARY_INVALID",
        )


def validate_bundle(bundle: object) -> None:
    if not isinstance(bundle, dict) or bundle.get("schema") != BUNDLE_SCHEMA:
        raise PresentationError(
            "v36 交付物 schema 无效",
            code="BUNDLE_INVALID",
        )
    _verify_seal(
        bundle,
        "artifact_sha256",
        invalid_code="BUNDLE_INVALID",
        mismatch_code="BUNDLE_TAMPERED",
    )
    boundary = bundle.get("boundary")
    if boundary != BOUNDARY:
        raise PresentationError(
            "v36 交付物边界被改写",
            code="BUNDLE_BOUNDARY_INVALID",
        )
    source = bundle.get("source")
    if (
        not isinstance(source, dict)
        or (source.get("v34") or {}).get("file_sha256")
        != EXPECTED_V34_FILE_SHA256
        or (source.get("v34") or {}).get("artifact_sha256")
        != EXPECTED_V34_ARTIFACT_SHA256
        or (source.get("v35") or {}).get("file_sha256")
        != EXPECTED_V35_FILE_SHA256
        or (source.get("v35") or {}).get("artifact_sha256")
        != EXPECTED_V35_ARTIFACT_SHA256
    ):
        raise PresentationError(
            "v36 来源绑定无效",
            code="SOURCE_BINDING_INVALID",
        )
    cases = bundle.get("cases")
    if not isinstance(cases, list) or len(cases) != 3:
        raise PresentationError(
            "v36 必须包含三个案例",
            code="BUNDLE_INVALID",
        )
    case_ids: set[str] = set()
    totals = {
        "case_count": len(cases),
        "timeline_entry_count": 0,
        "dialogue_bubble_count": 0,
        "host_record_count": 0,
        "public_decision_count": 0,
        "arrangement_count": 0,
        "open_item_count": 0,
        "pending_human_count": 0,
    }
    for case in cases:
        validate_case_bundle(case)
        case_id = case.get("case_id")
        if case_id in case_ids:
            raise PresentationError(
                "v36 案例编号重复",
                code="BUNDLE_INVALID",
            )
        case_ids.add(case_id)
        totals["timeline_entry_count"] += case["counts"]["timeline_entries"]
        totals["dialogue_bubble_count"] += case["counts"]["dialogue_bubbles"]
        totals["host_record_count"] += case["counts"]["host_records"]
        totals["public_decision_count"] += case["counts"]["dialogue_bubbles"]
        totals["arrangement_count"] += case["counts"]["arrangements"]
        totals["open_item_count"] += case["counts"]["open_items"]
        totals["pending_human_count"] += case["counts"]["pending_human"]
    if bundle.get("counts") != totals:
        raise PresentationError(
            "v36 汇总计数与案例不一致",
            code="BUNDLE_INVALID",
        )
    if (
        totals != {
            "case_count": 3,
            "timeline_entry_count": 38,
            "dialogue_bubble_count": 18,
            "host_record_count": 20,
            "public_decision_count": 18,
            "arrangement_count": 3,
            "open_item_count": 3,
            "pending_human_count": 2,
        }
        or bundle.get("external_model_calls") != 0
        or bundle.get("simulation_only") is not True
    ):
        raise PresentationError(
            "v36 冻结汇总或离线边界不符合预期",
            code="BUNDLE_BOUNDARY_INVALID",
        )


def replay_case(case: object) -> dict[str, Any]:
    validate_case_bundle(case)
    assert isinstance(case, dict)
    return {
        "schema": "relationship-fitting-room-v36-read-only-replay-v1",
        "case_id": case["case_id"],
        "source_case_artifact_sha256": case["artifact_sha256"],
        "executes_agents": False,
        "external_model_calls": 0,
        "steps": deepcopy(case["replay"]["steps"]),
        "outcomes": deepcopy(case["outcomes"]),
    }


__all__ = [
    "BOUNDARY",
    "BUNDLE_SCHEMA",
    "CASE_SCHEMA",
    "DEFAULT_V34",
    "DEFAULT_V35",
    "ENTRY_SCHEMA",
    "EXPECTED_V34_ARTIFACT_SHA256",
    "EXPECTED_V34_FILE_SHA256",
    "EXPECTED_V35_ARTIFACT_SHA256",
    "EXPECTED_V35_FILE_SHA256",
    "PresentationError",
    "assemble_timeline",
    "canonical_sha256",
    "load_and_assemble",
    "replay_case",
    "validate_bundle",
    "validate_case_bundle",
]
