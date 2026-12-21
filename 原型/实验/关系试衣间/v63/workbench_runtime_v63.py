"""Read-only v63 workbench preserving every v62 archive and review record."""

from __future__ import annotations

from v62.workbench_runtime_v62 import WorkbenchError, WorkbenchRuntimeV62


class WorkbenchRuntimeV63(WorkbenchRuntimeV62):
    """Keep v62 readers unchanged and revise only the presentation version."""

    def start_or_restore(self) -> dict[str, object]:
        raise WorkbenchError(
            "v63 只读取已有模拟归档，不生成或改写案例",
            code="V63_ARCHIVE_READ_ONLY",
        )

    def health(self) -> dict[str, object]:
        report = super().health()
        report.update({
            "workbench_revision": "v63-complete-result-terms-workbench-v1",
            "complete_result_terms_supported": True,
            "result_summary_includes_registered_effects": True,
            "result_summary_includes_public_conditions_verbatim": True,
            "archive_read_only": True,
        })
        return report


WorkbenchRuntime = WorkbenchRuntimeV63


__all__ = ["WorkbenchError", "WorkbenchRuntime", "WorkbenchRuntimeV63"]
