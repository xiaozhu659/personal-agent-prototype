"""Read-only v65 view over v43-v63 archives plus v65 live cases."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

from v43.workbench_runtime import WorkbenchError
from v63.workbench_runtime_v63 import WorkbenchRuntimeV63
from v65.live_archive import LiveArchive, LiveCaseNotFoundError


class WorkbenchRuntimeV65:
    """Preserve every older reader and add only the v65 archive layer."""

    def __init__(self, database_path: str | Path | None = None) -> None:
        self._base = WorkbenchRuntimeV63(database_path)
        self._v65_archive = LiveArchive(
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
            "v65_real_model_case"
            if provenance.get("real_model_output") is True
            else "v65_injected_transport_rehearsal"
        )
        provenance["essential_public_condition_case"] = True
        provenance["condition_source_grounding"] = True
        provenance["condition_preserved_in_archive_terms"] = True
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
            self._overview(self._v65_archive.load_case(item["case_id"]))
            for item in self._v65_archive.list_cases()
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
        raise WorkbenchError(
            "v65 只读取已有模拟归档，不生成或改写案例",
            code="V65_ARCHIVE_READ_ONLY",
        )

    def case(self, case_id: str) -> dict[str, Any]:
        try:
            return self._v65_archive.load_case(case_id)
        except LiveCaseNotFoundError:
            return self._base.case(case_id)

    def replay(self, case_id: str) -> dict[str, Any]:
        try:
            manifest = self._v65_archive.replay(case_id)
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

    def integrity(self) -> dict[str, Any]:
        outer = self._base.integrity()
        report = deepcopy(outer["integrity"])
        archive = self._v65_archive.integrity_check()
        for key in (
            "case_count",
            "audit_event_count",
            "timeline_entry_count",
            "dialogue_bubble_count",
            "host_record_count",
            "external_model_calls",
        ):
            report[key] = report[key] + archive[key]
        report["v65_archive"] = archive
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
            "workbench_revision": (
                "v65-essential-public-condition-workbench-v1"
            ),
            "essential_public_condition_case_supported": True,
            "real_model_output": state["real_model_output"],
            "external_model_calls": state["external_model_calls"],
            "api_key_access": state["api_key_access"],
            "network_access": state["network_access"],
            "status": state["status"],
            "case_count": state["case_count"],
            "live_case_count": state["live_case_count"],
            "archive_read_only": True,
        })
        return base


WorkbenchRuntime = WorkbenchRuntimeV65


__all__ = ["WorkbenchError", "WorkbenchRuntime", "WorkbenchRuntimeV65"]
