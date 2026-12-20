"""Read-only v58 workbench view over the v43-v57 archives."""

from __future__ import annotations

from v57.workbench_runtime_v57 import (
    WorkbenchError,
    WorkbenchRuntimeV57,
)


class WorkbenchRuntimeV58(WorkbenchRuntimeV57):
    """Keep archive readers unchanged and reject archive mutations."""

    def start_or_restore(self) -> dict[str, object]:
        raise WorkbenchError(
            "v58 只读取已有模拟归档，不生成或改写案例",
            code="V58_ARCHIVE_READ_ONLY",
        )

    def health(self) -> dict[str, object]:
        report = super().health()
        report.update({
            "workbench_revision": "v58-human-review-v1",
            "human_review_supported": True,
            "human_review_export_supported": True,
            "human_review_does_not_change_archive": True,
            "archive_read_only": True,
        })
        return report


WorkbenchRuntime = WorkbenchRuntimeV58


__all__ = ["WorkbenchError", "WorkbenchRuntime", "WorkbenchRuntimeV58"]
