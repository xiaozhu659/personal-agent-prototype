"""Offline autonomous timeline runtime for the isolated v29 local product slice.

v29 combines the validated v20 autonomous mechanism with the v28 two-channel
presentation.  It deliberately wires only the scripted offline utterance
ports: every run is a synthetic development trajectory, reports zero external
model calls, and never reads real profiles, private answers or credentials.
"""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
V20_ROOT = HERE.parent / "v20"
V28_ROOT = HERE.parent / "v28"
for directory in (HERE, V20_ROOT, V28_ROOT):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import engine as v20_engine  # noqa: E402
from offline_fixture_ports import (  # noqa: E402
    OfflineAtomEchoUtteranceGenerator,
    OfflineFaithfulUtteranceReviewer,
)
import timeline_presentation as timeline  # noqa: E402


ARTIFACT_SCHEMA = "relationship-fitting-room-v29-persisted-timeline-v1"
RUNTIME_VERSION = "v29-offline-timeline-runtime-v1"
SimulationInputError = v20_engine.SimulationInputError

ALLOWED_START_FIELDS = {"proactive_scenario", "seed"}
SCENARIO_LABELS = {
    "discussion-delay-40": "线上讨论延后 40 分钟",
    "rehearsal-delay-80": "排练改线上并延后",
    "peer-feedback-short-20": "互评缩短为 20 分钟",
    "defense-rehearsal-delay-70": "个人预演延后且本人高度重视",
}


class TimelineRuntimeError(RuntimeError):
    def __init__(self, message: str, *, code: str = "RUNTIME_ERROR") -> None:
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


def _legacy_trace_sha256(run: dict[str, Any]) -> str:
    body = {key: value for key, value in run.items() if key != "trace_sha256"}
    return hashlib.sha256(
        json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def scenario_ids() -> list[str]:
    return list(v20_engine.V18.scenario_ids())


def normalise_start_config(raw: dict[str, Any] | None) -> dict[str, Any]:
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise SimulationInputError("config must be an object")
    unknown = set(raw) - ALLOWED_START_FIELDS
    if unknown:
        raise SimulationInputError(
            f"v29 start config only accepts {sorted(ALLOWED_START_FIELDS)}"
        )
    cleaned: dict[str, Any] = {}
    if "proactive_scenario" in raw:
        value = raw["proactive_scenario"]
        if not isinstance(value, str) or value not in scenario_ids():
            raise SimulationInputError(
                f"proactive_scenario must be one of {scenario_ids()}"
            )
        cleaned["proactive_scenario"] = value
    if "seed" in raw:
        seed = raw["seed"]
        if (
            not isinstance(seed, int)
            or isinstance(seed, bool)
            or not 0 <= seed <= 99_999
        ):
            raise SimulationInputError("seed must be an integer from 0 to 99999")
        cleaned["seed"] = seed
    return v20_engine.normalise_config(cleaned)


def _present_source(
    source_run: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    generator = OfflineAtomEchoUtteranceGenerator()
    reviewer = OfflineFaithfulUtteranceReviewer()
    presented = timeline.present_timeline(source_run, generator, reviewer)
    timeline.verify_natural_timeline_trace(presented)
    summary = presented["natural_presentation"]
    dialogue_count = summary["by_mode"]["dialogue"]
    generator_snapshot = generator.snapshot()
    reviewer_snapshot = reviewer.snapshot()
    if (
        generator_snapshot["generation_calls"] != dialogue_count
        or reviewer_snapshot["review_calls"] != dialogue_count
        or generator_snapshot["external_model_calls"] != 0
        or reviewer_snapshot["external_model_calls"] != 0
        or summary["action_count"] != len(presented["natural_timeline_entries"])
    ):
        raise TimelineRuntimeError(
            "离线呈现调用统计与完整时间线不一致",
            code="PRESENTATION_ACCOUNTING_INVALID",
        )
    metadata = {
        "offline_fixture": True,
        "semantic_quality_established": False,
        "scripted_generation_is_atom_echo": True,
        "generator_id": generator.provider_id,
        "reviewer_id": reviewer.reviewer_id,
        "generation_calls": generator_snapshot["generation_calls"],
        "review_calls": reviewer_snapshot["review_calls"],
        "external_model_calls": 0,
    }
    return presented, metadata


def _bundle_from_source_artifact(
    artifact: Any,
) -> dict[str, Any]:
    source_run = deepcopy(artifact.run)
    source_checkpoints = deepcopy(artifact.checkpoints)
    presented, metadata = _present_source(source_run)
    bundle = {
        "schema": ARTIFACT_SCHEMA,
        "runtime_version": RUNTIME_VERSION,
        "source_run": source_run,
        "source_checkpoints": source_checkpoints,
        "presented_run": presented,
        "presentation": metadata,
    }
    validate_bundle(bundle)
    return bundle


def validate_bundle(bundle: object) -> None:
    if not isinstance(bundle, dict) or bundle.get("schema") != ARTIFACT_SCHEMA:
        raise TimelineRuntimeError(
            "保存产物不是 v29 时间线包",
            code="BUNDLE_SCHEMA_INVALID",
        )
    source = bundle.get("source_run")
    checkpoints = bundle.get("source_checkpoints")
    presented = bundle.get("presented_run")
    presentation = bundle.get("presentation")
    if (
        not isinstance(source, dict)
        or not isinstance(checkpoints, dict)
        or not isinstance(presented, dict)
        or not isinstance(presentation, dict)
    ):
        raise TimelineRuntimeError(
            "保存产物字段不完整",
            code="BUNDLE_SHAPE_INVALID",
        )
    if source.get("schema") != timeline.SOURCE_SCHEMA:
        raise TimelineRuntimeError(
            "源运行不是 v20 结构",
            code="SOURCE_SCHEMA_INVALID",
        )
    if source.get("trace_sha256") != _legacy_trace_sha256(source):
        raise TimelineRuntimeError(
            "源运行摘要不匹配",
            code="SOURCE_TRACE_MISMATCH",
        )
    try:
        timeline.verify_natural_timeline_trace(presented)
    except timeline.TimelinePresentationError as error:
        raise TimelineRuntimeError(
            str(error),
            code=error.code,
        ) from error
    if (
        presented.get("run_id") != source.get("run_id")
        or presented.get("source_trace_sha256") != source.get("trace_sha256")
    ):
        raise TimelineRuntimeError(
            "源运行与呈现层绑定不一致",
            code="SOURCE_BINDING_INVALID",
        )
    entries = presented.get("natural_timeline_entries")
    summary = presented.get("natural_presentation")
    if (
        not isinstance(entries, list)
        or not isinstance(summary, dict)
        or len(entries) != summary.get("action_count")
        or any(
            not isinstance(entry, dict)
            or not isinstance(entry.get("time_label"), str)
            or not entry["time_label"].strip()
            for entry in entries
        )
    ):
        raise TimelineRuntimeError(
            "保存时间线缺少行动或模拟时间",
            code="TIMELINE_INCOMPLETE",
        )
    if (
        presentation.get("offline_fixture") is not True
        or presentation.get("external_model_calls") != 0
        or presentation.get("generation_calls") != summary.get("by_mode", {}).get("dialogue")
        or presentation.get("review_calls") != summary.get("by_mode", {}).get("dialogue")
    ):
        raise TimelineRuntimeError(
            "保存产物的离线呈现边界无效",
            code="PRESENTATION_BOUNDARY_INVALID",
        )
    if presented.get("external_model_calls") != 0:
        raise TimelineRuntimeError(
            "离线运行报告了外部模型调用",
            code="EXTERNAL_CALLS_INVALID",
        )


def restore_source_artifact(bundle: dict[str, Any]) -> Any:
    validate_bundle(bundle)
    return v20_engine.EmergentRunArtifact(
        run=deepcopy(bundle["source_run"]),
        checkpoints=deepcopy(bundle["source_checkpoints"]),
    )


def run_offline_timeline(
    run_id: str,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    clean_config = normalise_start_config(config)
    artifact = v20_engine.run_autonomous(run_id, clean_config)
    try:
        return _bundle_from_source_artifact(artifact)
    except timeline.TimelinePresentationError as error:
        if error.code == "DIALOGUE_ATOM_CONTAINS_HOST_META":
            raise SimulationInputError(
                "这个合成情境产生了当前台词合同不支持的呈现元信息，请更换情境种子或日程变化"
            ) from error
        raise


def branch_offline_timeline(
    source_artifact: Any,
    *,
    run_id: str,
    from_node: str,
    changes: list[dict[str, Any]],
) -> dict[str, Any]:
    artifact = v20_engine.branch_from_node(
        source_artifact,
        run_id=run_id,
        from_node=from_node,
        changes=deepcopy(changes),
    )
    try:
        return _bundle_from_source_artifact(artifact)
    except timeline.TimelinePresentationError as error:
        if error.code == "DIALOGUE_ATOM_CONTAINS_HOST_META":
            raise SimulationInputError(
                "这个分支产生了当前台词合同不支持的呈现元信息，请换一项条件修改"
            ) from error
        raise


def summarize_presented_run(run: dict[str, Any]) -> dict[str, Any]:
    timeline.verify_natural_timeline_trace(run)
    result = run["result"]
    stats = result["stats"]
    presentation = run["natural_presentation"]
    config = run["config"]
    parent = run.get("parent")
    scenario_id = str(config.get("proactive_scenario", ""))
    return {
        "run_id": run["run_id"],
        "trace_sha256": run["trace_sha256"],
        "title": "沈宁与唐遥的宿舍生活",
        "scenario_id": scenario_id,
        "scenario_label": SCENARIO_LABELS.get(scenario_id, scenario_id),
        "seed": config.get("seed"),
        "days": int(stats["planned_days"]),
        "simulated_hours": int(stats["simulated_hours"]),
        "nodes": len(run["nodes"]),
        "actions": int(presentation["action_count"]),
        "bubbles": int(presentation["by_mode"]["dialogue"]),
        "host_records": int(presentation["by_mode"]["host_record"]),
        "open_items": len(result.get("open_items", [])),
        "pending_human": len(result.get("pending_human_decisions", [])),
        "simulated_arrangements": len(stats.get("simulated_arrangements", [])),
        "parent_run_id": (
            parent.get("run_id") if isinstance(parent, dict) else None
        ),
        "branch_from_node_id": (
            parent.get("branch_from_node_id")
            if isinstance(parent, dict)
            else None
        ),
    }


__all__ = [
    "ALLOWED_START_FIELDS",
    "ARTIFACT_SCHEMA",
    "RUNTIME_VERSION",
    "SCENARIO_LABELS",
    "SimulationInputError",
    "TimelineRuntimeError",
    "branch_offline_timeline",
    "canonical_sha256",
    "normalise_start_config",
    "restore_source_artifact",
    "run_offline_timeline",
    "scenario_ids",
    "summarize_presented_run",
    "validate_bundle",
]
