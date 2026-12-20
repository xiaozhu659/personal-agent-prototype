"""Read-only v59 workbench view over the v43-v59 archives."""

from __future__ import annotations

from v59.workbench_runtime_v59_archive import (
    WorkbenchError,
    WorkbenchRuntimeV59Archive,
)


class WorkbenchRuntimeV59(WorkbenchRuntimeV59Archive):
    """Keep archive readers unchanged and reject archive mutations."""

    def start_or_restore(self) -> dict[str, object]:
        raise WorkbenchError(
            "v59 只读取已有模拟归档，不生成或改写案例",
            code="V59_ARCHIVE_READ_ONLY",
        )

    def health(self) -> dict[str, object]:
        report = super().health()
        report.update({
            "workbench_revision": "v59-result-first-negotiation-workbench-v1",
            "human_review_supported": True,
            "human_review_export_supported": True,
            "human_review_does_not_change_archive": True,
            "archive_read_only": True,
            "presentation_collapses_negotiation_history_by_default": True,
            "full_negotiation_process_remains_available": True,
        })
        return report


WorkbenchRuntime = WorkbenchRuntimeV59


__all__ = ["WorkbenchError", "WorkbenchRuntime", "WorkbenchRuntimeV59"]
