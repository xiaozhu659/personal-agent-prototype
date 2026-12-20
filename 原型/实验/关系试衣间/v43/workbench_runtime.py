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
V42_ROOT = HERE.parent / "v42"
if str(V42_ROOT) not in sys.path:
    sys.path.insert(0, str(V42_ROOT))

from integrated_archive import (  # noqa: E402
    ArchiveError,
    CaseNotFoundError,
    IntegratedArchive,
)
from integrated_pipeline import (  # noqa: E402
    run_integrated_offline_pipeline,
)


WORKBENCH_SCHEMA = "relationship-fitting-room-v43-workbench-state-v1"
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
        self._archive = IntegratedArchive(
            Path(database_path)
            if database_path is not None
            else default_database_path()
        )

    @property
    def database_path(self) -> Path:
        return self._archive.path

    def _overview(self, case: dict[str, Any]) -> dict[str, Any]:
        return {
            "case_id": case["case_id"],
            "title": case["title"],
            "planned_days": case["planned_days"],
            "participant_order": case["participant_order"],
            "counts": deepcopy(case["counts"]),
            "artifact_sha256": case["artifact_sha256"],
            "completion": deepcopy(case["completion"]),
        }

    def _state(self, *, created: bool) -> dict[str, Any]:
        metadata = self._archive.list_cases()
        cases = [
            self._overview(self._archive.load_case(item["case_id"]))
            for item in metadata
        ]
        return {
            "schema": WORKBENCH_SCHEMA,
            "status": "ready" if cases else "empty",
            "simulation_created": created,
            "restored_from_archive": bool(cases) and not created,
            "case_count": len(cases),
            "cases": cases,
            "database_persists_across_restart": True,
            "database_encrypted": False,
            "executes_agents": False,
            "external_model_calls": 0,
            "api_key_access": False,
            "network_access": False,
        }

    def state(self) -> dict[str, Any]:
        with self._lock:
            return self._state(created=False)

    def start_or_restore(self) -> dict[str, Any]:
        """Run deterministic offline fixtures only when the archive is empty."""

        with self._lock:
            if self._archive.list_cases():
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
        except CaseNotFoundError as error:
            raise WorkbenchError(
                "找不到这个已封存案例",
                code="CASE_NOT_FOUND",
            ) from error

    def replay(self, case_id: str) -> dict[str, Any]:
        if not CASE_ID_PATTERN.fullmatch(case_id):
            raise WorkbenchError("案例编号无效", code="CASE_ID_INVALID")
        try:
            manifest = self._archive.replay(case_id)
        except CaseNotFoundError as error:
            raise WorkbenchError(
                "找不到这个已封存案例",
                code="CASE_NOT_FOUND",
            ) from error
        return {
            "case_id": case_id,
            "replay": manifest,
            "replayed_saved_timeline": True,
            "executes_agents": False,
            "external_model_calls": 0,
        }

    def integrity(self) -> dict[str, Any]:
        report = self._archive.integrity_check()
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
        return {
            "ok": True,
            "service": "relationship-fitting-room-v43-offline-workbench",
            "local_only": True,
            "offline_deterministic_demo": True,
            "real_model_output": False,
            "external_model_calls": 0,
            "api_key_access": False,
            "real_profile_access": False,
            "network_access": False,
            "production_ready": False,
            "database_persists_across_restart": True,
            "database_encrypted": False,
            "status": state["status"],
            "case_count": state["case_count"],
            **totals,
        }


__all__ = [
    "CASE_ID_PATTERN",
    "WORKBENCH_SCHEMA",
    "WorkbenchError",
    "WorkbenchRuntime",
    "default_database_path",
]
