"""Read-only v60 workbench view over the v43-v60 archives."""

from __future__ import annotations

from v60.workbench_runtime_v60_archive import (
    WorkbenchError,
    WorkbenchRuntimeV60Archive,
)


class WorkbenchRuntimeV60(WorkbenchRuntimeV60Archive):
    """Keep archive readers unchanged and reject archive mutations."""

    def start_or_restore(self) -> dict[str, object]:
        raise WorkbenchError(
            "v60 只读取已有模拟归档，不生成或改写案例",
            code="V60_ARCHIVE_READ_ONLY",
        )

    def health(self) -> dict[str, object]:
        report = super().health()
        report.update({
            "workbench_revision": "v60-result-first-negotiation-workbench-v1",
            "human_review_supported": True,
            "human_review_export_supported": True,
            "human_review_does_not_change_archive": True,
            "archive_read_only": True,
            "presentation_collapses_negotiation_history_by_default": True,
            "full_negotiation_process_remains_available": True,
        })
        return report


WorkbenchRuntime = WorkbenchRuntimeV60


__all__ = ["WorkbenchError", "WorkbenchRuntime", "WorkbenchRuntimeV60"]
