"""Read-only v61 workbench view over the v43-v61 archives."""

from __future__ import annotations

from v61.workbench_runtime_v61_archive import (
    WorkbenchError,
    WorkbenchRuntimeV61Archive,
)


class WorkbenchRuntimeV61(WorkbenchRuntimeV61Archive):
    """Keep archive readers unchanged and reject archive mutations."""

    def start_or_restore(self) -> dict[str, object]:
        raise WorkbenchError(
            "v61 只读取已有模拟归档，不生成或改写案例",
            code="V61_ARCHIVE_READ_ONLY",
        )

    def health(self) -> dict[str, object]:
        report = super().health()
        report.update({
            "workbench_revision": "v61-result-first-negotiation-workbench-v1",
            "human_review_supported": True,
            "human_review_export_supported": True,
            "human_review_does_not_change_archive": True,
            "archive_read_only": True,
            "presentation_collapses_negotiation_history_by_default": True,
            "full_negotiation_process_remains_available": True,
        })
        return report


WorkbenchRuntime = WorkbenchRuntimeV61


__all__ = ["WorkbenchError", "WorkbenchRuntime", "WorkbenchRuntimeV61"]
