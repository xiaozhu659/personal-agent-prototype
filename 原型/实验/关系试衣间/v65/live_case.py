"""Sealed v65 case format shared by the live runner and the v43 workbench."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
V42 = HERE.parent / "v42"
if str(V42) not in sys.path:
    sys.path.insert(0, str(V42))

import integrated_pipeline as v42_pipeline  # noqa: E402


CASE_SCHEMA = "relationship-fitting-room-v65-live-case-v1"
PROVENANCE_SCHEMA = "relationship-fitting-room-v65-case-provenance-v1"
EXECUTION_MODES = {
    "real_network",
    "injected_test_transport",
}
EXPRESSION_EVIDENCE = {
    "real_network": {
        "kind": "v65_controlled_real_model_case",
        "execution_mode": "real_network",
        "real_model_output": True,
        "reviewed_by_scripted_fixture": False,
    },
    "injected_test_transport": {
        "kind": "v65_injected_transport_rehearsal",
        "execution_mode": "injected_test_transport",
        "real_model_output": False,
        "reviewed_by_scripted_fixture": True,
    },
}
CASE_BINDINGS = {
    "V65COND": "V65LIVE-COND",
}
MAX_DECISIONS = 4
MAX_EXTERNAL_MODEL_CALLS = 16
_DIGEST = re.compile(r"^[0-9a-f]{64}$")
_RUN_ID = re.compile(r"^[0-9a-f]{32}$")


class LiveCaseError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _seal(case: dict[str, Any]) -> None:
    material = deepcopy(case)
    material.pop("artifact_sha256", None)
    case["artifact_sha256"] = v42_pipeline.canonical_sha256(material)


def build_live_case(
    *,
    case_id: str,
    source_case_id: str,
    participant_order: list[str],
    report: dict[str, Any],
    views: list[dict[str, Any]],
    provenance: dict[str, Any],
) -> dict[str, Any]:
    checked_provenance = validate_provenance(provenance)
    execution_mode = checked_provenance["execution_mode"]
    by_decision = {item["decision_id"]: item for item in views}
    if len(by_decision) != len(views):
        raise LiveCaseError(
            "表达结果包含重复决定编号",
            code="V65_LIVE_CASE_MAPPING_INVALID",
        )
    timeline: list[dict[str, Any]] = []
    consumed: set[str] = set()
    for sequence, source_entry in enumerate(report["timeline"], start=1):
        view = None
        if source_entry["kind"] == "public_decision":
            decision_id = source_entry["decision_id"]
            view = by_decision.get(decision_id)
            if view is None:
                raise LiveCaseError(
                    "公开决定缺少真实表达结果",
                    code="V65_LIVE_CASE_MAPPING_INVALID",
                )
            consumed.add(decision_id)
        entry = v42_pipeline._timeline_entry(
            sequence=sequence,
            source_entry=source_entry,
            view=view,
        )
        if view is not None:
            evidence = entry["public_presentation"]["expression_evidence"]
            evidence.update(deepcopy(EXPRESSION_EVIDENCE[execution_mode]))
            entry.pop("entry_sha256", None)
            entry["entry_sha256"] = v42_pipeline.canonical_sha256(entry)
        timeline.append(entry)
    if consumed != set(by_decision):
        raise LiveCaseError(
            "表达结果与公开决定不是一一对应",
            code="V65_LIVE_CASE_MAPPING_INVALID",
        )
    dialogue = sum(item["channel"] == "dialogue" for item in timeline)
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
    case: dict[str, Any] = {
        "schema": CASE_SCHEMA,
        "case_id": case_id,
        "title": report["title"],
        "planned_days": report["planned_days"],
        "participant_order": deepcopy(participant_order),
        "source_case_id": source_case_id,
        "source_report_sha256": report["report_sha256"],
        "timeline": timeline,
        "replay": {
            "schema": v42_pipeline.REPLAY_SCHEMA,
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
            "dialogue_bubbles": dialogue,
            "host_records": len(timeline) - dialogue,
            "arrangements": len(report["arrangements"]),
            "open_items": len(report["open_items"]),
            "pending_human": len(report["pending_human"]),
        },
        "completion": {
            "days_started": report["days_started"],
            "completed_planned_period": report["completed_planned_period"],
            "stopped_by_explicit_exit": report["stopped_by_explicit_exit"],
            "stopped_at_entry_id": report["stopped_at_entry_id"],
        },
        "provenance": checked_provenance,
        "external_model_calls": checked_provenance[
            "underlying_external_model_calls"
        ],
        "real_model_output": checked_provenance["real_model_output"],
        "simulation_only": True,
    }
    _seal(case)
    validate_live_case(case)
    return case


def validate_provenance(provenance: object) -> dict[str, Any]:
    expected = {
        "schema",
        "execution_mode",
        "source_case_id",
        "model_id",
        "same_model_two_call_review",
        "review_model_independence",
        "decision_count",
        "expression_count",
        "underlying_external_model_calls",
        "real_model_output",
        "credential_sources",
        "freeze_sha256",
        "evidence_file_sha256",
        "evidence_payload_sha256",
        "run_id",
        "automatic_retry_allowed",
        "manual_review_required",
        "source_report_sha256",
    }
    if not isinstance(provenance, dict) or set(provenance) != expected:
        raise LiveCaseError(
            "v65 案例来源结构无效",
            code="V65_LIVE_CASE_PROVENANCE_INVALID",
        )
    mode = provenance.get("execution_mode")
    if (
        provenance.get("schema") != PROVENANCE_SCHEMA
        or mode not in EXECUTION_MODES
        or provenance.get("source_case_id") not in CASE_BINDINGS
        or provenance.get("model_id") != "deepseek-flash"
        or provenance.get("same_model_two_call_review") is not True
        or provenance.get("review_model_independence") is not False
        or type(provenance.get("decision_count")) is not int
        or type(provenance.get("expression_count")) is not int
        or not 0 < provenance["decision_count"] <= MAX_DECISIONS
        or provenance.get("expression_count") != provenance["decision_count"]
        or type(provenance.get("underlying_external_model_calls")) is not int
        or not 0 < provenance["underlying_external_model_calls"]
        <= MAX_EXTERNAL_MODEL_CALLS
        or provenance.get("real_model_output")
        is not (mode == "real_network")
        or provenance.get("automatic_retry_allowed") is not False
        or provenance.get("manual_review_required") is not True
        or not _DIGEST.fullmatch(str(provenance.get("freeze_sha256", "")))
        or not _DIGEST.fullmatch(
            str(provenance.get("evidence_file_sha256", ""))
        )
        or not _DIGEST.fullmatch(
            str(provenance.get("evidence_payload_sha256", ""))
        )
        or not _RUN_ID.fullmatch(str(provenance.get("run_id", "")))
        or not _DIGEST.fullmatch(
            str(provenance.get("source_report_sha256", ""))
        )
    ):
        raise LiveCaseError(
            "v65 案例来源字段无效",
            code="V65_LIVE_CASE_PROVENANCE_INVALID",
        )
    sources = provenance.get("credential_sources")
    source_keys = {
        "decision_generator",
        "decision_reviewer",
        "expression_generator",
        "expression_reviewer",
    }
    if (
        not isinstance(sources, dict)
        or set(sources) != source_keys
        or any(
            value not in {"not_loaded", "saved_dpapi", "injected_loader"}
            for value in sources.values()
        )
    ):
        raise LiveCaseError(
            "v65 凭据来源摘要无效",
            code="V65_LIVE_CASE_PROVENANCE_INVALID",
        )
    if mode == "injected_test_transport" and any(
        value != "injected_loader" for value in sources.values()
    ):
        raise LiveCaseError(
            "注入运输演练必须报告注入凭据",
            code="V65_LIVE_CASE_PROVENANCE_INVALID",
        )
    if mode == "real_network" and any(
        value != "saved_dpapi" for value in sources.values()
    ):
        raise LiveCaseError(
            "真实网络案例必须报告保存的 DPAPI 凭据",
            code="V65_LIVE_CASE_PROVENANCE_INVALID",
        )
    return deepcopy(provenance)


def validate_live_case(case: object) -> None:
    if not isinstance(case, dict) or case.get("schema") != CASE_SCHEMA:
        raise LiveCaseError(
            "v65 案例结构无效",
            code="V65_LIVE_CASE_INVALID",
        )
    stored = case.get("artifact_sha256")
    material = deepcopy(case)
    material.pop("artifact_sha256", None)
    if stored != v42_pipeline.canonical_sha256(material):
        raise LiveCaseError(
            "v65 案例摘要不符",
            code="V65_LIVE_CASE_TAMPERED",
        )
    provenance = validate_provenance(case.get("provenance"))
    if (
        case.get("source_case_id") not in CASE_BINDINGS
        or case.get("case_id")
        != CASE_BINDINGS[case["source_case_id"]]
        or case.get("source_report_sha256")
        != provenance["source_report_sha256"]
        or case.get("external_model_calls")
        != provenance["underlying_external_model_calls"]
        or case.get("real_model_output")
        is not provenance["real_model_output"]
        or case.get("simulation_only") is not True
    ):
        raise LiveCaseError(
            "v65 案例来源与运行边界不一致",
            code="V65_LIVE_CASE_PROVENANCE_INVALID",
        )
    expected_evidence = EXPRESSION_EVIDENCE[provenance["execution_mode"]]
    for entry in case.get("timeline", []):
        if not isinstance(entry, dict) or entry.get("channel") != "dialogue":
            continue
        presentation = entry.get("public_presentation")
        evidence = (
            presentation.get("expression_evidence")
            if isinstance(presentation, dict)
            else None
        )
        if not isinstance(evidence, dict) or any(
            evidence.get(key) != value
            for key, value in expected_evidence.items()
        ):
            raise LiveCaseError(
                "v65 气泡来源与案例执行模式不一致",
                code="V65_LIVE_CASE_PROVENANCE_INVALID",
            )

    # Reuse the reviewed v42 structural validator on an offline-shaped shadow.
    # The shadow is in memory only and is never written as an offline case.
    shadow = deepcopy(case)
    shadow["schema"] = v42_pipeline.CASE_SCHEMA
    shadow["external_model_calls"] = 0
    shadow.pop("artifact_sha256", None)
    shadow.pop("real_model_output", None)
    v42_pipeline._seal(shadow, "artifact_sha256")
    v42_pipeline.validate_case(shadow)
    if (
        case["counts"]["dialogue_bubbles"] != provenance["decision_count"]
        or provenance["expression_count"] != provenance["decision_count"]
    ):
        raise LiveCaseError(
            "v65 案例决定与表达计数不一致",
            code="V65_LIVE_CASE_INVALID",
        )


__all__ = [
    "CASE_SCHEMA",
    "LiveCaseError",
    "PROVENANCE_SCHEMA",
    "build_live_case",
    "validate_live_case",
    "validate_provenance",
]
