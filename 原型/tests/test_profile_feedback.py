"""Synthetic tests for follow-up feedback, profile review and later retrieval."""

from dataclasses import replace
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import Answer, answer_question
from profile_feedback import FeedbackSession
from profile_fields import USER
from storage import Storage


class SyntheticProvider:
    """Deterministic transport fixture. It does not measure Qwen quality."""

    def embed_query(self, text):
        return [1.0, 0.0]

    def embed_documents(self, texts):
        return [[1.0, 0.0] for text in texts]

    def score_support(self, question, documents):
        return [0.99] * len(documents)


class ScopedSyntheticProvider(SyntheticProvider):
    """Explicit fixture mappings for wiring tests, without semantic inference."""

    def __init__(self, applicable_pairs):
        self.applicable_pairs = set(applicable_pairs)

    def score_condition_applicability(self, question, conditions):
        return [
            0.99 if (question, condition) in self.applicable_pairs else 0.0
            for condition in conditions
        ]


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "profile.sqlite3"
        self.store = Storage(str(self.path))
        self.provider = SyntheticProvider()
        self.session = self.new_session()

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def new_session(self, question="讨论宿舍关灯安排时，你偏好怎么沟通？"):
        answer = answer_question(self.store, question, USER, embedding_provider=self.provider)
        return FeedbackSession.from_answer(self.store, question, answer)

    def propose(self, session=None, **kwargs):
        session = session or self.session
        if not session.reply:
            session.record_reply("我更喜欢提前商量关灯时间，但考试周另行沟通。", actor=USER)
        return session.propose(actor=USER, scope="长期适用", condition="不限", **kwargs)

    def approve(self, proposal_id):
        return self.store.approve_proposal(proposal_id, USER, "本人核对内容与适用范围")

    def test_reply_and_current_continuation_do_not_write(self):
        before = self.path.read_bytes()
        with patch("socket.socket", side_effect=AssertionError("不允许联网")):
            self.session.record_reply("这次讨论关灯，希望提前商量。", actor=USER)
            result = self.session.continue_current(embedding_provider=self.provider)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.store.list_entries(), [])
        self.assertEqual(self.store.list_proposals(), [])
        self.assertTrue(any(item.id.startswith("SESSION-") for item in result.evidence))
        self.assertIn("一次", result.reply)

    def test_confirm_then_new_event_reads_same_profile(self):
        proposal_id = self.propose()
        self.assertEqual(self.store.list_entries(), [])
        self.assertEqual(self.store.get_proposal(proposal_id).review_status, "待审核")
        version = self.store.profile_version()
        entry_id = self.approve(proposal_id)
        result = answer_question(
            self.store, "宿舍关灯时间怎么协商更合适？", USER,
            embedding_provider=self.provider,
        )
        self.assertIn(entry_id, [item.id for item in result.evidence])
        self.assertIn("提前商量", result.reply)
        self.assertGreater(self.store.profile_version(), version)
        self.assertFalse(any(self.store.permissions().values()))

    def test_condition_exceptions_and_raw_reply_remain_separate(self):
        self.session.record_reply("只在普通教学周这样，考试周不一定。", actor=USER)
        proposal_id = self.propose(exceptions="考试周须重新沟通")
        proposal = self.store.get_proposal(proposal_id)
        self.assertEqual(proposal.content, self.session.reply)
        self.assertIn("考试周须重新沟通", proposal.condition)
        source = self.store.feedback_source(proposal_id)
        self.assertEqual(source["reply"], self.session.reply)
        self.assertEqual(source["question"], self.session.turn.question)
        self.assertEqual(source["follow_up"], self.session.turn.follow_up)
        self.assertEqual(source["profile_version"], self.session.turn.profile_version)

    def test_only_current_saved_example_is_scoped(self):
        self.session.record_reply("这次可以先商量关灯。", actor=USER)
        proposal_id = self.session.propose(actor=USER, scope="仅本次", condition="")
        proposal = self.store.get_proposal(proposal_id)
        self.assertTrue(proposal.one_off)
        self.assertIn(self.session.turn.id, proposal.condition)
        self.assertIn(self.session.turn.question, proposal.condition)

    def test_long_term_requires_explicit_scope(self):
        self.session.record_reply("希望先商量关灯。", actor=USER)
        with self.assertRaises(ValueError):
            self.session.propose(actor=USER, scope="长期适用", condition="")
        self.assertEqual(self.store.list_proposals(), [])

    def test_missing_local_provider_does_not_fall_back_to_keywords(self):
        self.session.record_reply("希望先商量关灯。", actor=USER)
        with self.assertRaisesRegex(ValueError, "未改用关键词"):
            self.session.continue_current(embedding_provider=None)
        self.assertEqual(self.store.list_entries(), [])

    def test_duplicate_submission_is_idempotent_including_after_approval(self):
        first = self.propose()
        self.assertEqual(self.propose(), first)
        self.approve(first)
        self.assertEqual(self.propose(), first)
        self.assertEqual(len(self.store.list_proposals()), 1)

    def test_rejected_candidate_never_changes_profile(self):
        proposal_id = self.propose()
        self.store.reject_proposal(proposal_id, USER, "暂不形成稳定偏好")
        self.assertEqual(self.store.list_entries(), [])
        with self.assertRaises(ValueError):
            self.approve(proposal_id)

    def test_edit_then_approve_preserves_original_reply(self):
        proposal_id = self.propose()
        original = self.session.reply
        proposal = self.store.get_proposal(proposal_id)
        self.store.edit_proposal(
            replace(proposal, content="普通教学周希望提前沟通关灯时间。", expression_kind="整理者概括"),
            USER, "本人改写并核对",
        )
        entry_id = self.approve(proposal_id)
        self.assertNotEqual(self.store.get_entry(entry_id).content, original)
        self.assertEqual(self.store.feedback_source(proposal_id)["reply"], original)

    def test_correction_and_undo_restore_original_version(self):
        entry_id = self.approve(self.propose())
        original = self.store.get_entry(entry_id)
        session = self.new_session()
        session.record_reply("讨论宿舍关灯时，我希望当面沟通。", actor=USER)
        proposal_id = self.propose(session, target_entry_id=entry_id)
        self.approve(proposal_id)
        self.assertNotEqual(self.store.get_entry(entry_id).content, original.content)
        self.store.undo_feedback_approval(proposal_id, USER, "撤销这次更正")
        self.assertEqual(self.store.get_entry(entry_id), original)
        self.assertEqual(self.store.get_proposal(proposal_id).review_status, "已撤销")
        with self.assertRaises(ValueError):
            self.store.undo_feedback_approval(proposal_id, USER, "不能撤销两次")

    def test_undo_added_entry_removes_it_from_later_answers(self):
        proposal_id = self.propose()
        entry_id = self.approve(proposal_id)
        self.store.undo_feedback_approval(proposal_id, USER, "不再保留这项偏好")
        self.assertIsNone(self.store.get_entry(entry_id))
        result = answer_question(self.store, self.session.turn.question, USER, embedding_provider=self.provider)
        self.assertEqual(result.evidence, [])
        self.assertEqual(self.store.history_for(entry_id)[-1]["action"], "feedback_approval_undone")

    def test_later_edits_block_undo_and_stale_approval(self):
        proposal_id = self.propose()
        entry_id = self.approve(proposal_id)
        pending = self.propose(self.new_session(), target_entry_id=entry_id)
        entry = self.store.get_entry(entry_id)
        self.store.update_entry(replace(entry, content="先商量关灯时间，必要时调整。"), USER, "后续修改")
        with self.assertRaises(ValueError):
            self.store.undo_feedback_approval(proposal_id, USER, "不能覆盖后续修改")
        with self.assertRaises(ValueError):
            self.approve(pending)

    def test_other_people_evaluation_and_cross_store_rejected(self):
        with self.assertRaises(ValueError):
            self.session.record_reply("他喜欢先商量。", actor="评委")
        with self.assertRaises(ValueError):
            FeedbackSession.from_answer(self.store, "虚构评测", Answer("", []), purpose="正式留出")
        other = Storage(":memory:")
        try:
            with self.assertRaises(ValueError):
                FeedbackSession(other, self.session.turn)
        finally:
            other.close()

    def test_third_party_material_rejected_before_write(self):
        with self.assertRaises(ValueError):
            self.session.record_reply("室友的手机号是13800000000", actor=USER)
        self.assertEqual(self.store.list_proposals(), [])

    def test_atomic_creation_rolls_back_on_source_write_failure(self):
        self.store.db.execute(
            "CREATE TRIGGER reject_feedback BEFORE INSERT ON feedback_sources "
            "BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END"
        )
        with self.assertRaises(Exception):
            self.propose()
        self.assertEqual(self.store.list_proposals(), [])
        self.assertEqual(self.store.profile_version(), 0)

    def test_deletion_erases_source_and_history_content(self):
        marker = "虚构反馈唯一内容FBSENSITIVE"
        self.session.record_reply(marker, actor=USER)
        proposal_id = self.propose()
        entry_id = self.approve(proposal_id)
        self.store.delete_entry(entry_id, USER)
        self.assertIsNone(self.store.feedback_source(proposal_id))
        self.assertNotIn(marker.encode("utf-8"), self.path.read_bytes())

    def test_pending_deletion_erases_source(self):
        proposal_id = self.propose()
        self.store.delete_proposal(proposal_id, USER)
        self.assertIsNone(self.store.feedback_source(proposal_id))

    def test_deletion_after_undo_erases_orphan_entry_snapshots(self):
        marker = "虚构撤销后待删除FBERASE"
        self.session.record_reply(marker, actor=USER)
        proposal_id = self.propose()
        self.approve(proposal_id)
        self.store.undo_feedback_approval(proposal_id, USER, "先撤销")
        self.store.delete_proposal(proposal_id, USER)
        self.assertNotIn(marker.encode("utf-8"), self.path.read_bytes())

    def test_reopen_retains_source_and_undo(self):
        proposal_id = self.propose()
        entry_id = self.approve(proposal_id)
        self.store.close()
        self.store = Storage(str(self.path))
        self.assertEqual(self.store.feedback_source(proposal_id)["reply"], self.session.reply)
        self.store.undo_feedback_approval(proposal_id, USER, "重新打开后撤销")
        self.assertIsNone(self.store.get_entry(entry_id))


if __name__ == "__main__":
    unittest.main()
