"""One offline pipeline across the v41, v34 and v35 contracts.

The module composes the existing frozen layers without modifying them:

* v41 turns each v33 decision context into a strict candidate and review;
* v34 advances the multi-day simulation and applies accepted arrangements;
* v35 renders each already accepted public decision as controlled wording.

Both upstream model-facing ports are deterministic offline fixtures.  No API
client, credential loader, real profile or network transport is imported here.
"""

from __future__ import annotations

from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
RELATIONSHIP = HERE.parent
V41_ROOT = RELATIONSHIP / "v41"
V35_ROOT = RELATIONSHIP / "v35"
V34_ROOT = RELATIONSHIP / "v34"
V33_ROOT = RELATIONSHIP / "v33"
for _root in (V41_ROOT, V35_ROOT, V34_ROOT, V33_ROOT):
    if str(_root) not in sys.path:
        sys.path.insert(0, str(_root))


def _load_aliased(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载模块: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_v41_ports = _load_aliased(
    "v42_v41_offline_ports",
    V41_ROOT / "offline_ports.py",
)
_v41_provider = _load_aliased(
    "v42_v41_controlled_provider",
    V41_ROOT / "controlled_provider.py",
)
_v35_ports = _load_aliased(
    "v42_v35_offline_ports",
    V35_ROOT / "offline_ports.py",
)

from expression_contract import execute_expression  # noqa: E402
from life_cases import build_life_cases  # noqa: E402
from life_engine import run_life_simulation  # noqa: E402
from source_cases import build_expression_cases  # noqa: E402


RUN_SCHEMA = "relationship-fitting-room-v42-integrated-offline-run-v1"
CASE_SCHEMA = "relationship-fitting-room-v42-integrated-case-v1"
ENTRY_SCHEMA = "relationship-fitting-room-v42-integrated-timeline-entry-v1"
REPLAY_SCHEMA = "relationship-fitting-room-v42-read-only-replay-v1"
V34_DEVELOPMENT_SCHEMA = "relationship-fitting-room-v34-development-run-v1"

BOUNDARY = {
    "execution_mode": "offline_deterministic_contract_fixture",
    "real_model_output": False,
    "generative_model": False,
    "external_model_calls": 0,
    "network_access": False,
    "api_key_access": False,
    "real_profile_access": False,
    "private_answer_access": False,
    "formal_holdout": False,
    "simulation_only": True,
    "replay_executes_agents": False,
    "scripted_reviewer_judges_semantics": False,
}


class PipelineError(RuntimeError):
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


def _seal(value: dict[str, Any], field: str) -> None:
    material = deepcopy(value)
    material.pop(field, None)
    value[field] = canonical_sha256(material)


def _verify_seal(
    value: object,
    field: str,
    *,
    invalid_code: str,
    mismatch_code: str,
) -> None:
    if not isinstance(value, dict) or not isinstance(value.get(field), str):
        raise PipelineError("封存对象缺少摘要", code=invalid_code)
    supplied = value[field]
    material = deepcopy(value)
    material.pop(field, None)
    if supplied != canonical_sha256(material):
        raise PipelineError("封存对象摘要不一致", code=mismatch_code)


def _provider_public_summary(provider: Any) -> dict[str, Any]:
    snapshot = provider.snapshot()
    extra = deepcopy(snapshot.extra)
    if (
        extra.get("underlying_external_model_calls") != 0
        or extra.get("underlying_generator_external_model_calls") != 0
        or extra.get("underlying_reviewer_external_model_calls") != 0
    ):
        raise PipelineError(
            "离线决策端口报告了外部模型调用",
            code="PIPELINE_BOUNDARY_VIOLATION",
        )
    return {
        "provider_id": snapshot.provider_id,
        "model_id": snapshot.model_id,
        "decision_calls": snapshot.decision_calls,
        "v33_host_external_model_calls_shadow": (
            snapshot.external_model_calls
        ),
        "generation_calls": extra["underlying_generation_calls"],
        "review_calls": extra["underlying_review_calls"],
        "underlying_external_model_calls": extra[
            "underlying_external_model_calls"
        ],
        "review_model_independence": False,
    }


def _run_decisions_and_life() -> tuple[
    dict[str, Any],
    list[dict[str, Any]],
    dict[str, Any],
]:
    case_reports: list[dict[str, Any]] = []
    decision_ports: dict[str, dict[str, Any]] = {}
    for case in build_life_cases():
        generator = _v41_ports.OfflineDecisionGenerator()
        reviewer = _v41_ports.OfflineDecisionReviewer()
        provider = _v41_provider.ControlledDecisionProvider(
            generator,
            reviewer,
            allow_external_model_calls=False,
        )
        outcome = run_life_simulation(case, provider=provider)
        report = outcome.to_public_dict()
        case_reports.append({
            "case_id": case.case_id,
            "title": case.title,
            "planned_days": case.planned_days,
            "participant_order": list(case.participant_order),
            "report": report,
        })
        decision_ports[case.case_id] = _provider_public_summary(provider)

    development: dict[str, Any] = {
        "schema": V34_DEVELOPMENT_SCHEMA,
        "cases": case_reports,
        "external_model_calls": 0,
        "api_key_access": False,
        "real_profile_access": False,
        "formal_holdout": False,
        "generative_model": False,
        "private_memories_omitted_from_artifact": True,
        "simulation_only": True,
    }
    _seal(development, "artifact_sha256")
    return development, case_reports, decision_ports


def _run_expression_layer(
    development: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    expression_cases = build_expression_cases(development)
    generator = _v35_ports.OfflineAtomEchoExpressionGenerator()
    reviewer = _v35_ports.OfflineFaithfulExpressionReviewer()
    views: list[dict[str, Any]] = []
    for case in expression_cases:
        view = execute_expression(
            case,
            generator,
            reviewer,
            allow_external_model_calls=False,
        )
        if view.get("external_model_calls") != 0:
            raise PipelineError(
                "离线表达端口报告了外部模型调用",
                code="PIPELINE_BOUNDARY_VIOLATION",
            )
        views.append(view)
    generator_snapshot = generator.snapshot()
    reviewer_snapshot = reviewer.snapshot()
    if (
        generator_snapshot.get("external_model_calls") != 0
        or reviewer_snapshot.get("external_model_calls") != 0
    ):
        raise PipelineError(
            "离线表达端口快照越界",
            code="PIPELINE_BOUNDARY_VIOLATION",
        )
    expression_port = {
        "generator_id": generator.provider_id,
        "generator_model_id": generator.model_id,
        "reviewer_id": reviewer.reviewer_id,
        "reviewer_model_id": reviewer.model_id,
        "generation_calls": generator_snapshot["generation_calls"],
        "review_calls": reviewer_snapshot["review_calls"],
        "external_model_calls": 0,
        "review_model_independence": False,
    }
    return expression_cases, views, expression_port


def _timeline_entry(
    *,
    sequence: int,
    source_entry: dict[str, Any],
    view: dict[str, Any] | None,
) -> dict[str, Any]:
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
        "source_entry_sha256": canonical_sha256(source_entry),
    }
    if view is not None:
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
                "labels": deepcopy(view["labels"]),
                "expression_evidence": {
                    "kind": "offline_deterministic_contract_fixture",
                    "real_model_output": False,
                    "reviewed_by_scripted_fixture": True,
                    "verdict": view["review"]["verdict"],
                    "case_id": view["case_id"],
                    "view_digest": view["view_digest"],
                },
            },
            "owner_detail": {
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
                "source_entry": deepcopy(source_entry),
            },
        })
    entry["entry_sha256"] = canonical_sha256(entry)
    return entry


def _present_cases(
    case_reports: list[dict[str, Any]],
    views: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    by_decision: dict[tuple[str, str], dict[str, Any]] = {}
    for view in views:
        key = (view["source_case_id"], view["decision_id"])
        if key in by_decision:
            raise PipelineError(
                "同一公开决定出现多条表达",
                code="PIPELINE_EXPRESSION_MAPPING_INVALID",
            )
        by_decision[key] = view

    cases: list[dict[str, Any]] = []
    consumed: set[tuple[str, str]] = set()
    for raw_case in case_reports:
        case_id = raw_case["case_id"]
        report = raw_case["report"]
        timeline: list[dict[str, Any]] = []
        for sequence, source_entry in enumerate(report["timeline"], start=1):
            view = None
            if source_entry["kind"] == "public_decision":
                key = (case_id, source_entry["decision_id"])
                view = by_decision.get(key)
                if view is None:
                    raise PipelineError(
                        "公开决定缺少受控表达",
                        code="PIPELINE_EXPRESSION_MAPPING_INVALID",
                    )
                consumed.add(key)
            timeline.append(_timeline_entry(
                sequence=sequence,
                source_entry=source_entry,
                view=view,
            ))

        dialogue_count = sum(
            entry["channel"] == "dialogue" for entry in timeline
        )
        host_count = len(timeline) - dialogue_count
        replay_steps = [{
            "step": entry["sequence"],
            "entry_id": entry["entry_id"],
            "time_label": entry["time_label"],
            "channel": entry["channel"],
            "speaker_id": (
                entry["public_presentation"].get("speaker_id")
                if entry["channel"] == "dialogue"
                else None
            ),
        } for entry in timeline]
        case_bundle: dict[str, Any] = {
            "schema": CASE_SCHEMA,
            "case_id": case_id,
            "title": raw_case["title"],
            "planned_days": raw_case["planned_days"],
            "participant_order": deepcopy(raw_case["participant_order"]),
            "source_report_sha256": report["report_sha256"],
            "timeline": timeline,
            "replay": {
                "schema": REPLAY_SCHEMA,
                "kind": "ordered_read_only_manifest",
                "executes_agents": False,
                "external_model_calls": 0,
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
            "external_model_calls": 0,
            "simulation_only": True,
        }
        _seal(case_bundle, "artifact_sha256")
        cases.append(case_bundle)

    expected = set(by_decision)
    if consumed != expected:
        raise PipelineError(
            "表达结果与公开决定不是一一对应",
            code="PIPELINE_EXPRESSION_MAPPING_INVALID",
        )
    return cases


def run_integrated_offline_pipeline() -> dict[str, Any]:
    """Run v41 decisions, v34 multi-day life and v35 wording end to end."""

    development, case_reports, decision_ports = _run_decisions_and_life()
    expression_cases, views, expression_port = _run_expression_layer(
        development
    )
    cases = _present_cases(case_reports, views)
    action_counts: dict[str, int] = {}
    for report_case in case_reports:
        for negotiation in report_case["report"]["negotiations"]:
            for decision in negotiation["decisions"]:
                action = decision["action"]
                action_counts[action] = action_counts.get(action, 0) + 1

    totals = {
        "case_count": len(cases),
        "timeline_entry_count": sum(
            case["counts"]["timeline_entries"] for case in cases
        ),
        "dialogue_bubble_count": sum(
            case["counts"]["dialogue_bubbles"] for case in cases
        ),
        "host_record_count": sum(
            case["counts"]["host_records"] for case in cases
        ),
        "decision_count": sum(
            decision_port["decision_calls"]
            for decision_port in decision_ports.values()
        ),
        "expression_count": len(views),
        "arrangement_count": sum(
            case["counts"]["arrangements"] for case in cases
        ),
        "open_item_count": sum(
            case["counts"]["open_items"] for case in cases
        ),
        "pending_human_count": sum(
            case["counts"]["pending_human"] for case in cases
        ),
    }
    if (
        totals["decision_count"] != totals["expression_count"]
        or totals["expression_count"] != totals["dialogue_bubble_count"]
        or totals["decision_count"] != len(expression_cases)
    ):
        raise PipelineError(
            "决定、表达和人物气泡计数不一致",
            code="PIPELINE_COUNT_MISMATCH",
        )

    run: dict[str, Any] = {
        "schema": RUN_SCHEMA,
        "boundary": deepcopy(BOUNDARY),
        "stages": {
            "v41_decision": {
                "schema_ref": development["schema"],
                "provider": "v41-controlled-offline-fixture",
                "cases": decision_ports,
                "decision_calls": totals["decision_count"],
                "generation_calls": sum(
                    item["generation_calls"]
                    for item in decision_ports.values()
                ),
                "review_calls": sum(
                    item["review_calls"]
                    for item in decision_ports.values()
                ),
                "external_model_calls": 0,
            },
            "v34_life": {
                "development_artifact_sha256": development[
                    "artifact_sha256"
                ],
                "case_count": len(case_reports),
                "decision_count": totals["decision_count"],
                "action_counts": dict(sorted(action_counts.items())),
                "external_model_calls": 0,
            },
            "v35_expression": {
                "source_artifact_sha256": development["artifact_sha256"],
                "ports": expression_port,
                "case_count": len(expression_cases),
                "accepted_count": len(views),
                "external_model_calls": 0,
            },
        },
        "cases": cases,
        "counts": totals,
        "external_model_calls": 0,
        "simulation_only": True,
    }
    _seal(run, "artifact_sha256")
    validate_run(run)
    return run


def validate_case(case: object) -> None:
    if not isinstance(case, dict) or case.get("schema") != CASE_SCHEMA:
        raise PipelineError("v42 案例结构无效", code="CASE_INVALID")
    _verify_seal(
        case,
        "artifact_sha256",
        invalid_code="CASE_INVALID",
        mismatch_code="CASE_TAMPERED",
    )
    timeline = case.get("timeline")
    if not isinstance(timeline, list) or not timeline:
        raise PipelineError("v42 时间线为空", code="CASE_INVALID")
    dialogue = 0
    host = 0
    prior_time = (-1, -1)
    for sequence, entry in enumerate(timeline, start=1):
        if (
            not isinstance(entry, dict)
            or entry.get("schema") != ENTRY_SCHEMA
            or entry.get("sequence") != sequence
        ):
            raise PipelineError(
                "v42 时间线条目顺序或结构无效",
                code="CASE_INVALID",
            )
        _verify_seal(
            entry,
            "entry_sha256",
            invalid_code="ENTRY_INVALID",
            mismatch_code="ENTRY_TAMPERED",
        )
        current_time = (entry.get("day"), entry.get("minute"))
        if (
            type(current_time[0]) is not int
            or type(current_time[1]) is not int
            or current_time < prior_time
        ):
            raise PipelineError(
                "v42 时间线时钟倒退",
                code="CASE_INVALID",
            )
        prior_time = current_time
        channel = entry.get("channel")
        presentation = entry.get("public_presentation")
        if not isinstance(presentation, dict):
            raise PipelineError(
                "v42 公开呈现缺失",
                code="CASE_INVALID",
            )
        if channel == "dialogue":
            dialogue += 1
            if (
                entry.get("source_kind") != "public_decision"
                or presentation.get("type") != "character_bubble"
                or not isinstance(presentation.get("text"), str)
                or not presentation["text"]
                or presentation.get("speaker_id")
                != (entry.get("actor") or {}).get("id")
            ):
                raise PipelineError(
                    "v42 人物气泡未绑定公开决定",
                    code="CASE_INVALID",
                )
        elif channel == "host_record":
            host += 1
            if (
                entry.get("source_kind") == "public_decision"
                or presentation.get("type") != "host_record"
            ):
                raise PipelineError(
                    "v42 主机记录通道无效",
                    code="CASE_INVALID",
                )
        else:
            raise PipelineError(
                "v42 时间线通道无效",
                code="CASE_INVALID",
            )
    counts = case.get("counts")
    if (
        not isinstance(counts, dict)
        or counts.get("timeline_entries") != len(timeline)
        or counts.get("dialogue_bubbles") != dialogue
        or counts.get("host_records") != host
        or case.get("external_model_calls") != 0
        or case.get("simulation_only") is not True
    ):
        raise PipelineError("v42 案例计数或边界无效", code="CASE_INVALID")
    replay = case.get("replay")
    if (
        not isinstance(replay, dict)
        or replay.get("executes_agents") is not False
        or replay.get("external_model_calls") != 0
        or replay.get("step_count") != len(timeline)
        or replay.get("steps") != [
            {
                "step": entry["sequence"],
                "entry_id": entry["entry_id"],
                "time_label": entry["time_label"],
                "channel": entry["channel"],
                "speaker_id": (
                    entry["public_presentation"].get("speaker_id")
                    if entry["channel"] == "dialogue"
                    else None
                ),
            }
            for entry in timeline
        ]
    ):
        raise PipelineError("v42 只读重演清单无效", code="CASE_INVALID")


def validate_run(run: object) -> None:
    if not isinstance(run, dict) or run.get("schema") != RUN_SCHEMA:
        raise PipelineError("v42 运行结构无效", code="RUN_INVALID")
    _verify_seal(
        run,
        "artifact_sha256",
        invalid_code="RUN_INVALID",
        mismatch_code="RUN_TAMPERED",
    )
    if (
        run.get("boundary") != BOUNDARY
        or run.get("external_model_calls") != 0
        or run.get("simulation_only") is not True
    ):
        raise PipelineError("v42 运行越过离线边界", code="RUN_BOUNDARY_INVALID")
    cases = run.get("cases")
    if not isinstance(cases, list) or len(cases) != 3:
        raise PipelineError("v42 必须包含三个案例", code="RUN_INVALID")
    seen: set[str] = set()
    totals = {
        "case_count": len(cases),
        "timeline_entry_count": 0,
        "dialogue_bubble_count": 0,
        "host_record_count": 0,
        "decision_count": 0,
        "expression_count": 0,
        "arrangement_count": 0,
        "open_item_count": 0,
        "pending_human_count": 0,
    }
    for case in cases:
        validate_case(case)
        assert isinstance(case, dict)
        case_id = case.get("case_id")
        if not isinstance(case_id, str) or not case_id or case_id in seen:
            raise PipelineError("v42 案例编号无效或重复", code="RUN_INVALID")
        seen.add(case_id)
        counts = case["counts"]
        totals["timeline_entry_count"] += counts["timeline_entries"]
        totals["dialogue_bubble_count"] += counts["dialogue_bubbles"]
        totals["host_record_count"] += counts["host_records"]
        totals["decision_count"] += counts["dialogue_bubbles"]
        totals["expression_count"] += counts["dialogue_bubbles"]
        totals["arrangement_count"] += counts["arrangements"]
        totals["open_item_count"] += counts["open_items"]
        totals["pending_human_count"] += counts["pending_human"]
    if run.get("counts") != totals:
        raise PipelineError("v42 汇总计数不一致", code="RUN_INVALID")
    stages = run.get("stages")
    if (
        not isinstance(stages, dict)
        or stages.get("v41_decision", {}).get("external_model_calls") != 0
        or stages.get("v34_life", {}).get("external_model_calls") != 0
        or stages.get("v35_expression", {}).get("external_model_calls") != 0
    ):
        raise PipelineError("v42 阶段边界无效", code="RUN_BOUNDARY_INVALID")


def replay_case(case: object) -> dict[str, Any]:
    validate_case(case)
    assert isinstance(case, dict)
    return {
        "schema": REPLAY_SCHEMA,
        "case_id": case["case_id"],
        "source_case_artifact_sha256": case["artifact_sha256"],
        "executes_agents": False,
        "external_model_calls": 0,
        "steps": deepcopy(case["replay"]["steps"]),
        "outcomes": deepcopy(case["outcomes"]),
    }


__all__ = [
    "BOUNDARY",
    "CASE_SCHEMA",
    "ENTRY_SCHEMA",
    "PipelineError",
    "REPLAY_SCHEMA",
    "RUN_SCHEMA",
    "canonical_sha256",
    "replay_case",
    "run_integrated_offline_pipeline",
    "validate_case",
    "validate_run",
]
