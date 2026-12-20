"""Local runtime for the v43 offline integrated-case workbench."""

from __future__ import annotations

from copy import deepcopy
import os
from pathlib import Path
import re
import sys
import threading
from typing import Any


HERE = Path(__file__).resolve().parent
RELATIONSHIP = HERE.parent
V42_ROOT = HERE.parent / "v42"
V45_ROOT = HERE.parent / "v45"
for directory in (RELATIONSHIP, V42_ROOT, V45_ROOT):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from integrated_archive import (  # noqa: E402
    ArchiveError,
    CaseNotFoundError,
    IntegratedArchive,
)
from integrated_pipeline import (  # noqa: E402
    run_integrated_offline_pipeline,
)
from live_archive import (  # noqa: E402
    LiveArchive,
    LiveCaseNotFoundError,
)
from v47.live_archive import (  # noqa: E402
    LiveArchive as V47LiveArchive,
    LiveCaseNotFoundError as V47LiveCaseNotFoundError,
)
from v49.live_archive import (  # noqa: E402
    LiveArchive as V49LiveArchive,
    LiveCaseNotFoundError as V49LiveCaseNotFoundError,
)
from v50.live_archive import (  # noqa: E402
    LiveArchive as V50LiveArchive,
    LiveCaseNotFoundError as V50LiveCaseNotFoundError,
)
from v51.live_archive import (  # noqa: E402
    LiveArchive as V51LiveArchive,
    LiveCaseNotFoundError as V51LiveCaseNotFoundError,
)
from v52.live_archive import (  # noqa: E402
    LiveArchive as V52LiveArchive,
    LiveCaseNotFoundError as V52LiveCaseNotFoundError,
)


WORKBENCH_SCHEMA = "relationship-fitting-room-v43-workbench-state-v1"
WORKBENCH_REVISION = "v49-guided-negotiation-v1"
CASE_ID_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9-]{1,79}$")


class WorkbenchError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def default_database_path() -> Path:
    root = Path(
        os.environ.get("LOCALAPPDATA")
        or os.environ.get("XDG_DATA_HOME")
        or Path.home() / ".local" / "share"
    )
    return (
        root
        / "DormAgent"
        / "relationship-fitting-room-v43.sqlite3"
    )


class WorkbenchRuntime:
    """Own one local archive and make the first simulation append-only."""

    def __init__(self, database_path: str | Path | None = None) -> None:
        self._lock = threading.RLock()
        path = (
            Path(database_path)
            if database_path is not None
            else default_database_path()
        )
        self._archive = IntegratedArchive(path)
        self._live_archive = LiveArchive(path)
        self._v47_archive = V47LiveArchive(path)
        self._v49_archive = V49LiveArchive(path)
        self._v50_archive = V50LiveArchive(path)
        self._v51_archive = V51LiveArchive(path)
        self._v52_archive = V52LiveArchive(path)

    @property
    def database_path(self) -> Path:
        return self._archive.path

    def _overview(
        self,
        case: dict[str, Any],
        *,
        live_version: str | None,
    ) -> dict[str, Any]:
        if live_version == "v45":
            provenance = deepcopy(case["provenance"])
            provenance["kind"] = (
                "v45_real_model_case"
                if provenance.get("real_model_output") is True
                else "v45_injected_transport_rehearsal"
            )
        elif live_version == "v47":
            provenance = deepcopy(case["provenance"])
            provenance["kind"] = (
                "v47_real_model_case"
                if provenance.get("real_model_output") is True
                else "v47_injected_transport_rehearsal"
            )
        elif live_version == "v49":
            provenance = deepcopy(case["provenance"])
            provenance["kind"] = (
                "v49_real_model_case"
                if provenance.get("real_model_output") is True
                else "v49_injected_transport_rehearsal"
            )
            provenance["negotiation_progress_guard"] = True
            provenance["pre_delivery_action_guidance"] = True
        elif live_version == "v50":
            provenance = deepcopy(case["provenance"])
            provenance["kind"] = (
                "v50_real_model_case"
                if provenance.get("real_model_output") is True
                else "v50_injected_transport_rehearsal"
            )
            provenance["negotiation_progress_guard"] = True
            provenance["pre_delivery_action_guidance"] = True
            provenance["condition_source_grounding"] = True
            provenance["reviewer_scene_authority_policy"] = True
        elif live_version == "v51":
            provenance = deepcopy(case["provenance"])
            provenance["kind"] = (
                "v51_real_model_case"
                if provenance.get("real_model_output") is True
                else "v51_injected_transport_rehearsal"
            )
            provenance["negotiation_progress_guard"] = True
            provenance["pre_delivery_action_guidance"] = True
            provenance["condition_source_grounding"] = True
            provenance["reviewer_scene_authority_policy"] = True
            provenance["wire_action_space_narrowed"] = True
        elif live_version == "v52":
            provenance = deepcopy(case["provenance"])
            provenance["kind"] = (
                "v52_real_model_case"
                if provenance.get("real_model_output") is True
                else "v52_injected_transport_rehearsal"
            )
            provenance["negotiation_progress_guard"] = True
            provenance["pre_delivery_action_guidance"] = True
            provenance["condition_source_grounding"] = True
            provenance["reviewer_scene_authority_policy"] = True
            provenance["wire_action_space_narrowed"] = True
            provenance["atomic_simulation_scope_preserved"] = True
        else:
            provenance = {
                "kind": "offline_fixture",
                "real_model_output": False,
                "deterministic_scripted": True,
                "external_model_calls": 0,
            }
        return {
            "case_id": case["case_id"],
            "title": case["title"],
            "planned_days": case["planned_days"],
            "participant_order": case["participant_order"],
            "counts": deepcopy(case["counts"]),
            "artifact_sha256": case["artifact_sha256"],
            "completion": deepcopy(case["completion"]),
            "provenance": provenance,
        }

    def _case_metadata(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for item in self._archive.list_cases():
            result.append({
                "case_id": item["case_id"],
                "created_at": item["created_at"],
                "archive": "offline",
            })
        for item in self._live_archive.list_cases():
            result.append({
                "case_id": item["case_id"],
                "created_at": item["created_at"],
                "archive": "v45",
            })
        for item in self._v47_archive.list_cases():
            result.append({
                "case_id": item["case_id"],
                "created_at": item["created_at"],
                "archive": "v47",
            })
        for item in self._v49_archive.list_cases():
            result.append({
                "case_id": item["case_id"],
                "created_at": item["created_at"],
                "archive": "v49",
            })
        for item in self._v50_archive.list_cases():
            result.append({
                "case_id": item["case_id"],
                "created_at": item["created_at"],
                "archive": "v50",
            })
        for item in self._v51_archive.list_cases():
            result.append({
                "case_id": item["case_id"],
                "created_at": item["created_at"],
                "archive": "v51",
            })
        for item in self._v52_archive.list_cases():
            result.append({
                "case_id": item["case_id"],
                "created_at": item["created_at"],
                "archive": "v52",
            })
        return sorted(
            result,
            key=lambda item: (item["created_at"], item["case_id"]),
        )

    def _state(self, *, created: bool) -> dict[str, Any]:
        cases: list[dict[str, Any]] = []
        for item in self._case_metadata():
            if item["archive"] == "v45":
                source = self._live_archive
            elif item["archive"] == "v47":
                source = self._v47_archive
            elif item["archive"] == "v49":
                source = self._v49_archive
            elif item["archive"] == "v50":
                source = self._v50_archive
            elif item["archive"] == "v51":
                source = self._v51_archive
            elif item["archive"] == "v52":
                source = self._v52_archive
            else:
                source = self._archive
            cases.append(self._overview(
                source.load_case(item["case_id"]),
                live_version=(
                    item["archive"]
                    if item["archive"] != "offline"
                    else None
                ),
            ))
        live_case_count = sum(
            item["provenance"].get("kind") not in {None, "offline_fixture"}
            for item in cases
        )
        stored_external_calls = sum(
            int(item["provenance"].get(
                "underlying_external_model_calls",
                item["provenance"].get("external_model_calls", 0),
            ))
            for item in cases
            if item["provenance"].get("kind")
            not in {None, "offline_fixture"}
        )
        any_real_output = any(
            item["provenance"].get("real_model_output") is True
            for item in cases
        )
        return {
            "schema": WORKBENCH_SCHEMA,
            "status": "ready" if cases else "empty",
            "simulation_created": created,
            "restored_from_archive": bool(cases) and not created,
            "case_count": len(cases),
            "live_case_count": live_case_count,
            "cases": cases,
            "database_persists_across_restart": True,
            "database_encrypted": False,
            "executes_agents": False,
            "external_model_calls": stored_external_calls,
            "api_key_access": bool(live_case_count),
            "network_access": any(
                item["provenance"].get("execution_mode") == "real_network"
                for item in cases
                if item["provenance"].get("kind")
                not in {None, "offline_fixture"}
            ),
            "real_model_output": any_real_output,
        }

    def state(self) -> dict[str, Any]:
        with self._lock:
            return self._state(created=False)

    def start_or_restore(self) -> dict[str, Any]:
        """Run deterministic offline fixtures only when the archive is empty."""

        with self._lock:
            if self._case_metadata():
                return self._state(created=False)
            try:
                run = run_integrated_offline_pipeline()
                self._archive.save_run(run)
            except ArchiveError:
                raise
            except Exception as error:
                raise WorkbenchError(
                    "离线模拟未能完成，归档没有追加",
                    code="OFFLINE_SIMULATION_FAILED",
                ) from error
            return self._state(created=True)

    def case(self, case_id: str) -> dict[str, Any]:
        if not CASE_ID_PATTERN.fullmatch(case_id):
            raise WorkbenchError("案例编号无效", code="CASE_ID_INVALID")
        try:
            return self._archive.load_case(case_id)
        except (
            CaseNotFoundError,
            LiveCaseNotFoundError,
            V47LiveCaseNotFoundError,
            V49LiveCaseNotFoundError,
            V50LiveCaseNotFoundError,
            V51LiveCaseNotFoundError,
            V52LiveCaseNotFoundError,
        ) as error:
            try:
                return self._live_archive.load_case(case_id)
            except LiveCaseNotFoundError:
                try:
                    return self._v47_archive.load_case(case_id)
                except V47LiveCaseNotFoundError:
                    try:
                        return self._v49_archive.load_case(case_id)
                    except V49LiveCaseNotFoundError:
                        try:
                            return self._v50_archive.load_case(case_id)
                        except V50LiveCaseNotFoundError:
                            try:
                                return self._v51_archive.load_case(
                                    case_id
                                )
                            except V51LiveCaseNotFoundError:
                                try:
                                    return self._v52_archive.load_case(
                                        case_id
                                    )
                                except V52LiveCaseNotFoundError:
                                    raise WorkbenchError(
                                        "找不到这个已封存案例",
                                        code="CASE_NOT_FOUND",
                                    ) from error

    def replay(self, case_id: str) -> dict[str, Any]:
        if not CASE_ID_PATTERN.fullmatch(case_id):
            raise WorkbenchError("案例编号无效", code="CASE_ID_INVALID")
        try:
            try:
                manifest = self._archive.replay(case_id)
                live = False
            except CaseNotFoundError:
                try:
                    manifest = self._live_archive.replay(case_id)
                    live = True
                except LiveCaseNotFoundError:
                    try:
                        manifest = self._v47_archive.replay(case_id)
                        live = True
                    except V47LiveCaseNotFoundError:
                        try:
                            manifest = self._v49_archive.replay(case_id)
                            live = True
                        except V49LiveCaseNotFoundError:
                            try:
                                manifest = self._v50_archive.replay(
                                    case_id
                                )
                                live = True
                            except V50LiveCaseNotFoundError:
                                try:
                                    manifest = self._v51_archive.replay(
                                        case_id
                                    )
                                    live = True
                                except V51LiveCaseNotFoundError:
                                    manifest = self._v52_archive.replay(
                                        case_id
                                    )
                                    live = True
        except (
            CaseNotFoundError,
            LiveCaseNotFoundError,
            V47LiveCaseNotFoundError,
            V49LiveCaseNotFoundError,
            V50LiveCaseNotFoundError,
            V51LiveCaseNotFoundError,
            V52LiveCaseNotFoundError,
        ) as error:
            raise WorkbenchError(
                "找不到这个已封存案例",
                code="CASE_NOT_FOUND",
            ) from error
        return {
            "case_id": case_id,
            "replay": manifest,
            "live_case": live,
            "replayed_saved_timeline": True,
            "executes_agents": False,
            "external_model_calls": 0,
        }

    def integrity(self) -> dict[str, Any]:
        offline = self._archive.integrity_check()
        live = self._live_archive.integrity_check()
        v47 = self._v47_archive.integrity_check()
        v49 = self._v49_archive.integrity_check()
        v50 = self._v50_archive.integrity_check()
        v51 = self._v51_archive.integrity_check()
        v52 = self._v52_archive.integrity_check()
        report = deepcopy(offline)
        report["case_count"] = (
            offline["case_count"]
            + live["case_count"]
            + v47["case_count"]
            + v49["case_count"]
            + v50["case_count"]
            + v51["case_count"]
            + v52["case_count"]
        )
        report["audit_event_count"] = (
            offline["audit_event_count"]
            + live["audit_event_count"]
            + v47["audit_event_count"]
            + v49["audit_event_count"]
            + v50["audit_event_count"]
            + v51["audit_event_count"]
            + v52["audit_event_count"]
        )
        report["timeline_entry_count"] = (
            offline["timeline_entry_count"]
            + live["timeline_entry_count"]
            + v47["timeline_entry_count"]
            + v49["timeline_entry_count"]
            + v50["timeline_entry_count"]
            + v51["timeline_entry_count"]
            + v52["timeline_entry_count"]
        )
        report["dialogue_bubble_count"] = (
            offline["dialogue_bubble_count"]
            + live["dialogue_bubble_count"]
            + v47["dialogue_bubble_count"]
            + v49["dialogue_bubble_count"]
            + v50["dialogue_bubble_count"]
            + v51["dialogue_bubble_count"]
            + v52["dialogue_bubble_count"]
        )
        report["host_record_count"] = (
            offline["host_record_count"] + live["host_record_count"]
            + v47["host_record_count"]
            + v49["host_record_count"]
            + v50["host_record_count"]
            + v51["host_record_count"]
            + v52["host_record_count"]
        )
        report["external_model_calls"] = (
            live["external_model_calls"] + v47["external_model_calls"]
            + v49["external_model_calls"]
            + v50["external_model_calls"]
            + v51["external_model_calls"]
            + v52["external_model_calls"]
        )
        report["offline_archive"] = offline
        report["live_archive"] = live
        report["v47_archive"] = v47
        report["v49_archive"] = v49
        report["v50_archive"] = v50
        report["v51_archive"] = v51
        report["v52_archive"] = v52
        report["status"] = (
            "ok"
            if (
                offline["status"] == "ok"
                and live["status"] == "ok"
                and v47["status"] == "ok"
                and v49["status"] == "ok"
                and v50["status"] == "ok"
                and v51["status"] == "ok"
                and v52["status"] == "ok"
            )
            else "invalid"
        )
        return {
            "ok": report["status"] == "ok",
            "integrity": report,
        }

    def health(self) -> dict[str, Any]:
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
        live_cases = [
            item for item in state["cases"]
            if item["provenance"].get("kind")
            not in {None, "offline_fixture"}
        ]
        stored_external_calls = sum(
            int(item["provenance"].get(
                "underlying_external_model_calls",
                item["provenance"].get("external_model_calls", 0),
            ))
            for item in live_cases
        )
        any_real_output = any(
            item["provenance"].get("real_model_output") is True
            for item in live_cases
        )
        return {
            "ok": True,
            "service": "relationship-fitting-room-v43-offline-workbench",
            "workbench_revision": WORKBENCH_REVISION,
            "condition_grounded_archive_supported": True,
            "narrowed_wire_actions_supported": True,
            "atomic_simulation_scope_guard_supported": True,
            "local_only": True,
            "offline_deterministic_demo": not live_cases,
            "real_model_output": any_real_output,
            "external_model_calls": stored_external_calls,
            "api_key_access": bool(live_cases),
            "real_profile_access": False,
            "network_access": any(
                item["provenance"].get("execution_mode") == "real_network"
                for item in live_cases
            ),
            "production_ready": False,
            "database_persists_across_restart": True,
            "database_encrypted": False,
            "status": state["status"],
            "case_count": state["case_count"],
            "live_case_count": state["live_case_count"],
            **totals,
        }


__all__ = [
    "CASE_ID_PATTERN",
    "WORKBENCH_SCHEMA",
    "WORKBENCH_REVISION",
    "WorkbenchError",
    "WorkbenchRuntime",
    "default_database_path",
]
