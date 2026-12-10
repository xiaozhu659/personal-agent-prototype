"""Exercise the Tkinter workflow with a fictional, in-memory profile."""

from pathlib import Path
import sqlite3
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import DormAgentApp


def run() -> None:
    app = DormAgentApp(":memory:")
    try:
        app.update()
        print(f"Python {sys.version.split()[0]} · Tcl {app.tk.call('info', 'patchlevel')} · "
              f"Tk {app.tk.call('package', 'provide', 'Tk')} · SQLite {sqlite3.sqlite_version}")
        print(f"窗口 {app.title()}")
        state = app.store.permissions()
        assert state == {
            "external_enabled": False,
            "point_1": False,
            "point_4": False,
            "point_5": False,
            "point_6": False,
        }
        print(state)

        app.new_entry()
        app.content_text.insert("1.0", "虚构偏好：希望先商量宿舍关灯时间")
        app.vars["category"].set("偏好")
        app.vars["status"].set("模型推断")
        app.vars["source_type"].set("虚构访谈")
        app.vars["source_ref"].set("F-UI-01")
        app.vars["source_scope"].set("仅讨论关灯安排时")
        app.vars["confidence"].set("中")
        app.save_entry()
        app.update()
        entry_id = app.active_id
        assert app.store.get_entry(entry_id).status == "模型推断"
        app.vars["reason"].set("虚构被测用户逐条核对")
        app.confirm_entry()
        app.update()
        assert app.store.get_entry(entry_id).status == "用户确认"
        assert app.store.history_for(entry_id)[-1]["action"] == "user_confirmed"
        print("画像新增、逐条确认及历史已检查")

        app.question_text.insert("1.0", "宿舍关灯时间怎么商量？")
        app.run_answer()
        evidence = app.evidence_tree.item(entry_id, "values")
        assert evidence[:3] == (entry_id, "用户确认", "中")
        assert evidence[3] and evidence[4] == "虚构访谈 · F-UI-01"
        print(app.reply_text.get("1.0", "end-1c"))
        print(f"本机依据显示编号、状态、置信度、适用范围和来源（状态 {evidence[1]}）")
        app.show_roommate_preview()
        preview = app.last_answer.roommate_text
        assert "F-UI-01" not in preview and entry_id not in preview
        print(f"室友预览 {preview}")

        app.new_proposal()
        app.proposal_content.insert("1.0", "虚构偏好：希望先商量宿舍关灯和开灯的时间")
        app.proposal_vars["target_entry_id"].set(entry_id)
        app.proposal_vars["category"].set("偏好")
        app.proposal_vars["source_ref"].set("F-UI-02")
        app.proposal_vars["source_scope"].set("仅限本次虚构更正")
        app.save_proposal()
        app.update()
        proposal_id = app.proposal_id
        assert app.store.get_proposal(proposal_id).entry_status == "模型推断"
        assert "开灯" not in app.store.get_entry(entry_id).content
        app.proposal_vars["reason"].set("本人核对后批准虚构修订")
        app.approve_proposal()
        app.update()
        assert app.store.get_entry(entry_id).status == "用户确认"
        assert "开灯" in app.store.get_entry(entry_id).content
        assert app.store.history_for(entry_id)[-1]["action"] == "proposal_approved"
        print("手工提议、逐条批准和修改历史已检查")

        app.delete_entry()
        assert app.store.get_entry(entry_id) is None
        assert app.store.get_proposal(proposal_id) is None
        assert [row["action"] for row in app.store.history_for(entry_id)] == ["deleted"]
        print("删除后只保留必要操作记录")
    finally:
        app._close()


if __name__ == "__main__":
    with (
        patch("app.messagebox.askyesno", return_value=True),
        patch("app.messagebox.showinfo"),
        patch("app.messagebox.showerror", side_effect=AssertionError),
    ):
        run()
