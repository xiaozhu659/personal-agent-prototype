"""Read-only v62 archive overlay over the v61 and v62 runtimes.

Older freezes bind their original runtimes, so v62 composes the v61 reader
and contributes its own additive layer instead of editing a frozen file.
Existing v61 archives keep their original provenance; v62 cases use separate
SQLite tables.
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

from v43.workbench_runtime import WorkbenchError
from v61.workbench_runtime_v61_archive import (
    WorkbenchRuntimeV61Archive as V61WorkbenchRuntime,
)
from v62.live_archive import (
    LiveArchive,
    LiveCaseNotFoundError,
)


class WorkbenchRuntimeV62Archive:
    """Expose v61 history plus v62's independent archive."""

    def __init__(self, database_path: str | Path | None = None) -> None:
        self._base = V61WorkbenchRuntime(database_path)
        self._v62_archive = LiveArchive(
            self._base.database_path,
            create_if_missing=False,
        )

    @property
    def database_path(self) -> Path:
        return self._base.database_path

    @staticmethod
    def _overview(case: dict[str, Any]) -> dict[str, Any]:
        provenance = deepcopy(case["provenance"])
        provenance["kind"] = (
            "v62_real_model_case"
            if provenance.get("real_model_output") is True
            else "v62_injected_transport_rehearsal"
        )
        provenance["negotiation_progress_guard"] = True
        provenance["pre_delivery_action_guidance"] = True
        provenance["condition_source_grounding"] = True
        provenance["reviewer_scene_authority_policy"] = True
        provenance["wire_action_space_narrowed"] = True
        provenance["atomic_simulation_scope_preserved"] = True
        provenance["counter_willingness_guard"] = True
        provenance["actor_consistency_guard"] = True
        provenance["proposal_and_acceptance_narrowed_by_own_state"] = True
        provenance["temporal_effect_policy"] = True
        provenance["non_temporal_effect_requires_non_scheduling_action"] = True
        provenance["unanswered_question_cannot_be_answered_with_question"] = True
        return {
            "case_id": case["case_id"],
            "title": case["title"],
            "planned_days": case["planned_days"],
            "participant_order": deepcopy(case["participant_order"]),
            "counts": deepcopy(case["counts"]),
            "artifact_sha256": case["artifact_sha256"],
            "completion": deepcopy(case["completion"]),
            "provenance": provenance,
        }

    def state(self) -> dict[str, Any]:
        state = self._base.state()
        additions = [
            self._overview(
                self._v62_archive.load_case(item["case_id"])
            )
            for item in self._v62_archive.list_cases()
        ]
        cases = [*state["cases"], *additions]
        live_cases = [
            item for item in cases
            if item["provenance"].get("kind")
            not in {None, "offline_fixture"}
        ]
        state.update({
            "status": "ready" if cases else "empty",
            "restored_from_archive": bool(cases) and not state[
                "simulation_created"
            ],
            "case_count": len(cases),
            "live_case_count": len(live_cases),
            "cases": cases,
            "external_model_calls": sum(
                int(item["provenance"].get(
                    "underlying_external_model_calls",
                    item["provenance"].get("external_model_calls", 0),
                ))
                for item in live_cases
            ),
            "api_key_access": bool(live_cases),
            "network_access": any(
                item["provenance"].get("execution_mode") == "real_network"
                for item in live_cases
            ),
            "real_model_output": any(
                item["provenance"].get("real_model_output") is True
                for item in live_cases
            ),
        })
        return state

    def start_or_restore(self) -> dict[str, Any]:
        self._base.start_or_restore()
        return self.state()

    def case(self, case_id: str) -> dict[str, Any]:
        try:
            return self._v62_archive.load_case(case_id)
        except LiveCaseNotFoundError:
            return self._base.case(case_id)

    def replay(self, case_id: str) -> dict[str, Any]:
        try:
            manifest = self._v62_archive.replay(case_id)
        except LiveCaseNotFoundError:
            return self._base.replay(case_id)
        return {
            "case_id": case_id,
            "replay": manifest,
            "live_case": True,
            "replayed_saved_timeline": True,
            "executes_agents": False,
            "external_model_calls": 0,
        }

    @staticmethod
    def _add_integrity(
        report: dict[str, Any],
        archive: dict[str, Any],
    ) -> None:
        for key in (
            "case_count",
            "audit_event_count",
            "timeline_entry_count",
            "dialogue_bubble_count",
            "host_record_count",
            "external_model_calls",
        ):
            report[key] = report[key] + archive[key]

    def integrity(self) -> dict[str, Any]:
        outer = self._base.integrity()
        report = deepcopy(outer["integrity"])
        archive = self._v62_archive.integrity_check()
        self._add_integrity(report, archive)
        report["v62_archive"] = archive
        report["status"] = (
            "ok"
            if outer["integrity"]["status"] == "ok"
            and archive["status"] == "ok"
            else "invalid"
        )
        return {"ok": report["status"] == "ok", "integrity": report}

    def health(self) -> dict[str, Any]:
        base = self._base.health()
        state = self.state()
        totals = {
            "timeline_entry_count": 0,
            "dialogue_bubble_count": 0,
            "host_record_count": 0,
            "decision_count": 0,
            "arrangement_count": 0,
            "open_item_count": 0,
            "pending_human_count": 0,
        }
        for case in state["cases"]:
            counts = case["counts"]
            totals["timeline_entry_count"] += counts["timeline_entries"]
            totals["dialogue_bubble_count"] += counts["dialogue_bubbles"]
            totals["host_record_count"] += counts["host_records"]
            totals["decision_count"] += counts["dialogue_bubbles"]
            totals["arrangement_count"] += counts["arrangements"]
            totals["open_item_count"] += counts["open_items"]
            totals["pending_human_count"] += counts["pending_human"]
        base.update(totals)
        base.update({
            "workbench_revision": "v62-semantic-projection-workbench-v1",
            "counter_willingness_guard_supported": True,
            "actor_consistency_guard_supported": True,
            "acceptance_consistency_guard_supported": True,
            "temporal_effect_policy_supported": True,
            "question_ping_pong_guard_supported": True,
            "real_model_output": state["real_model_output"],
            "external_model_calls": state["external_model_calls"],
            "api_key_access": state["api_key_access"],
            "network_access": state["network_access"],
            "status": state["status"],
            "case_count": state["case_count"],
            "live_case_count": state["live_case_count"],
        })
        return base


WorkbenchRuntime = WorkbenchRuntimeV62Archive


__all__ = [
    "WorkbenchError",
    "WorkbenchRuntimeV62Archive",
]
