"""Packaged, local-only launcher for reviewing supplement profile entries.

The standalone package shows only records extracted from the supplement
handbook. It reuses the existing desktop UI and audit-preserving storage layer,
with network-dependent tabs hidden and local model loading disabled.
"""

from __future__ import annotations

import os
from pathlib import Path
import sys


ENTRY_SOURCE_TYPE = "画像补充手册"
DATABASE_RELATIVE_PATH = Path("画像") / "画像库-v2-补充待确认.sqlite3"


def application_directory() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def build_review_app(
    database_path: Path,
    *,
    entry_source_type: str = ENTRY_SOURCE_TYPE,
    title_prefix: str = "宿舍画像逐条确认",
):
    os.environ["DORM_AGENT_DISABLE_LOCAL_RETRIEVAL"] = "1"
    from app import DormAgentApp

    class SupplementReviewApp(DormAgentApp):
        def refresh_entries(self, select_id: str = "") -> None:
            for iid in self.entry_tree.get_children():
                self.entry_tree.delete(iid)
            entries = [
                entry
                for entry in self.store.list_entries()
                if entry.source_type == entry_source_type
            ]
            for entry in entries:
                self.entry_tree.insert(
                    "",
                    "end",
                    iid=entry.id,
                    values=(entry.content, entry.status, entry.category),
                )
            self._refresh_targets()
            pending = sum(entry.status == "模型推断" for entry in entries)
            unknown = sum(entry.status == "尚未知晓" for entry in entries)
            confirmed = sum(entry.status == "用户确认" for entry in entries)
            self.title(
                f"{title_prefix}  |  待确认 {pending}  |  "
                f"未知 {unknown}  |  已确认 {confirmed}"
            )
            if select_id and self.entry_tree.exists(select_id):
                self.entry_tree.selection_set(select_id)
                self.entry_tree.focus(select_id)
                self._load_entry(select_id)
            else:
                self.active_id = ""
                self._clear_form()

    app = SupplementReviewApp(str(database_path))
    notebook = app.profile_tab.master
    for tab in (app.answer_tab, app.feedback_tab, app.proposal_tab, app.permission_tab):
        notebook.forget(tab)
    return app


def run_packaged_review(
    database_relative_path: Path,
    entry_source_type: str,
    title_prefix: str,
) -> int:
    override = os.environ.get("DORM_REVIEW_DATABASE", "").strip()
    database_path = (
        Path(override).resolve()
        if override
        else application_directory() / database_relative_path
    )
    if not database_path.is_file():
        import tkinter.messagebox

        tkinter.messagebox.showerror(
            "文件不完整",
            "找不到包内的画像副本：\n"
            f"{database_path}\n\n请重新解压整个压缩包，不要只移动程序文件。",
        )
        return 1
    app = build_review_app(
        database_path,
        entry_source_type=entry_source_type,
        title_prefix=title_prefix,
    )
    if "--smoke-test" in sys.argv:
        app.update_idletasks()
        app.destroy()
        return 0
    app.mainloop()
    return 0


def main() -> int:
    return run_packaged_review(
        DATABASE_RELATIVE_PATH,
        ENTRY_SOURCE_TYPE,
        "宿舍画像逐条确认",
    )


if __name__ == "__main__":
    raise SystemExit(main())
