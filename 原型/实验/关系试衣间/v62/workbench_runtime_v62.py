"""Read-only v62 workbench view over the v43-v62 archives."""

from __future__ import annotations

from v62.workbench_runtime_v62_archive import (
    WorkbenchError,
    WorkbenchRuntimeV62Archive,
)


class WorkbenchRuntimeV62(WorkbenchRuntimeV62Archive):
    """Keep archive readers unchanged and reject archive mutations."""

    def start_or_restore(self) -> dict[str, object]:
        raise WorkbenchError(
            "v62 只读取已有模拟归档，不生成或改写案例",
            code="V62_ARCHIVE_READ_ONLY",
        )

    def health(self) -> dict[str, object]:
        report = super().health()
        report.update({
            "workbench_revision": "v62-semantic-projection-workbench-v1",
            "human_review_supported": True,
            "human_review_export_supported": True,
            "human_review_does_not_change_archive": True,
            "archive_read_only": True,
            "presentation_collapses_negotiation_history_by_default": True,
            "full_negotiation_process_remains_available": True,
        })
        return report


WorkbenchRuntime = WorkbenchRuntimeV62


__all__ = ["WorkbenchError", "WorkbenchRuntime", "WorkbenchRuntimeV62"]
