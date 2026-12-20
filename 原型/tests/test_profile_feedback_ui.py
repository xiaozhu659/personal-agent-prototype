"""Exercise the real feedback widgets using synthetic local retrieval."""

from pathlib import Path
import sys
import tkinter as tk
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import DormAgentApp
from test_profile_feedback import ScopedSyntheticProvider


class FeedbackUITests(unittest.TestCase):
    def setUp(self):
        question = "宿舍关灯时间怎么商量？"
        condition = "仅适用于大学宿舍中与原问题直接相关的情境。\n原问题：" + question
        provider = ScopedSyntheticProvider({(question, condition)})
        self.patches = [
            patch("app.try_load_local_retrieval_provider", return_value=(provider, "合成检索夹具")),
            patch("app.messagebox.askyesno", return_value=True),
            patch("app.messagebox.showinfo"),
            patch("app.messagebox.showerror", side_effect=lambda title, text: self.fail(f"{title} {text}")),
            patch("socket.socket", side_effect=AssertionError("界面测试不允许联网")),
        ]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)
        try:
            self.app = DormAgentApp(":memory:")
        except tk.TclError as error:
            self.skipTest(f"当前环境不能创建 Tk 窗口 {error}")
        self.app.withdraw()
        self.addCleanup(self.app._close)
        self.app.update()

    def start_feedback(self):
        app = self.app
        app.question_text.insert("1.0", "宿舍关灯时间怎么商量？")
        app.run_answer()
        app.open_feedback()
        app.feedback_reply.insert("1.0", "我希望提前商量关灯时间。")
        app.update()

    def test_reply_automatically_creates_candidate_for_approval_and_undo(self):
        app = self.app
        self.start_feedback()
        app.continue_feedback()
        self.assertEqual(len(app.store.list_proposals()), 1)
        self.assertEqual(app.store.list_entries(), [])
        self.assertIn("本次补充后的答复", app.feedback_context.get("1.0", "end"))
        proposal_id = app.proposal_id
        self.assertEqual(app.tabs.select(), str(app.proposal_tab))
        proposal = app.store.get_proposal(proposal_id)
        self.assertEqual(proposal.content, "我希望提前商量关灯时间。")
        self.assertIn("宿舍", proposal.condition)
        self.assertEqual(proposal.review_status, "待审核")
        self.assertEqual(app.store.list_entries(), [])
        app.show_feedback_source()
        self.assertEqual(app.proposal_vars["reason"].get(), "")
        app.approve_proposal()
        app.update()
        entry = app.store.list_entries()[0]
        self.assertEqual(app.store.get_proposal(proposal_id).review_status, "已批准")
        self.assertIsNone(app.feedback_session)
        self.assertEqual(app.feedback_reply.get("1.0", "end").strip(), "")
        self.assertEqual(app.store.get_entry(entry.id).status, "用户确认")
        self.assertEqual(app.store.get_entry(entry.id).content, "我希望提前商量关灯时间。")
        app.run_answer()
        app.update()
        app.evidence_tree.selection_set(entry.id)
        app._show_evidence()
        self.assertIn(entry.content, app.evidence_details.get("1.0", "end"))
        app.refresh_proposals(proposal_id)
        app.update()
        app.undo_feedback()
        self.assertEqual(app.store.list_entries(), [])
        self.assertEqual(app.store.get_proposal(proposal_id).review_status, "已撤销")
        app.run_answer()
        self.assertNotIn(entry.id, app.evidence_tree.get_children())

    def test_automatic_candidate_is_deduplicated_and_can_be_rejected_without_reason(self):
        self.start_feedback()
        app = self.app
        app.continue_feedback()
        proposal_id = app.proposal_id
        app.continue_feedback()
        self.assertEqual(len(app.store.list_proposals()), 1)
        self.assertEqual(app.proposal_id, proposal_id)
        app.reject_proposal()
        self.assertEqual(app.store.list_entries(), [])
        self.assertEqual(app.store.get_proposal(proposal_id).review_status, "已驳回")

    def test_new_question_clears_previous_event_reply_before_submission(self):
        app = self.app
        self.start_feedback()
        turn_id = app.feedback_session.turn.id
        app.run_answer()
        self.assertNotEqual(app.feedback_session.turn.id, turn_id)
        self.assertEqual(app.feedback_reply.get("1.0", "end").strip(), "")
        self.assertEqual(app.store.list_proposals(), [])

    def test_discard_clears_unsent_reply_without_changing_created_candidate(self):
        self.start_feedback()
        app = self.app
        app.continue_feedback()
        proposal_id = app.proposal_id
        self.assertIn("本人回复原话", app.feedback_context.get("1.0", "end"))
        app.discard_feedback()
        self.assertNotIn("本人回复原话", app.feedback_context.get("1.0", "end"))
        self.assertEqual(app.feedback_session.reply, "")
        self.assertEqual(app.feedback_reply.get("1.0", "end").strip(), "")
        self.assertEqual(app.store.get_proposal(proposal_id).review_status, "待审核")


if __name__ == "__main__":
    unittest.main()
