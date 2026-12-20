"""Offline tests for the local Gradio chat companion."""

from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor
import asyncio
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from gradio_chat import LocalChatService, _NoExternalAdapter, build_app
from profile_fields import Entry, SCENE, USER
from storage import Storage
from test_profile_feedback import ScopedSyntheticProvider, SyntheticProvider


class GradioChatTests(unittest.TestCase):
    @staticmethod
    def build_during_running_loop(service):
        async def build():
            return build_app(service)
        return asyncio.run(build())

    def setUp(self):
        self.store = Storage(":memory:", check_same_thread=False)
        self.provider = SyntheticProvider()
        self.service = LocalChatService(self.store, self.provider, "合成检索")

    def tearDown(self):
        self.service.close()
        self.store.close()

    def add_confirmed_entry(self):
        entry = Entry(
            "SYN-GRADIO-01", "讨论宿舍关灯时希望提前商量。",
            "偏好", "用户确认", "虚构访谈", "SYN-F-01", "",
            SCENE, "不限", "高", "低", "2026-12-17",
            "不适用", "虚构事件中的沟通偏好", "", "有描述", "本人资料", False,
        )
        self.store._insert("entries", entry)
        self.store.db.commit()
        return entry

    def create_candidate(self):
        conversation = self.service.new_conversation()
        self.service.ask(conversation, "讨论宿舍关灯时间时，我通常偏好怎么沟通？")
        _answer, _details, proposal_id = self.service.reply_to_follow_up(
            conversation, "我喜欢先讨论作息，再确定关灯时间。",
        )
        return conversation, proposal_id

    def test_chat_uses_existing_answer_core_and_shows_evidence(self):
        self.add_confirmed_entry()
        conversation = self.service.new_conversation()
        answer, details = self.service.ask(
            conversation, "讨论宿舍关灯安排时，我更倾向怎样沟通？",
        )
        self.assertIn("提前商量", answer.reply)
        self.assertIn("本机模板", details)
        self.assertIn("模型推断段落", details)
        self.assertIn("SYN-GRADIO-01", self.service.evidence_markdown(answer))
        self.assertFalse(any(self.store.permissions().values()))

    def test_chat_never_calls_external_adapter_even_when_permission_is_enabled(self):
        self.add_confirmed_entry()
        self.store.set_permission(None, True)
        self.store.set_permission(4, True)
        conversation = self.service.new_conversation()
        with patch("socket.socket", side_effect=AssertionError("聊天入口禁止联网")), \
                patch.object(_NoExternalAdapter, "call", autospec=True,
                             side_effect=RuntimeError("本机阻止")) as blocked:
            answer, _details = self.service.ask(
                conversation, "讨论宿舍关灯安排时，我更倾向怎样沟通？",
            )
        blocked.assert_called_once()
        self.assertFalse(answer.used_model)
        self.assertTrue(self.store.can_call(4))

    def test_follow_up_reply_creates_pending_candidate_without_updating_profile(self):
        conversation = self.service.new_conversation()
        _first, _detail = self.service.ask(conversation, "我在宿舍通常几点睡？")
        before_entries = self.store.list_entries()
        before_proposals = self.store.list_proposals()
        answer, _detail, proposal_id = self.service.reply_to_follow_up(
            conversation, "考试周会晚一点，平时尽量规律。",
        )
        self.assertTrue(answer.reply)
        self.assertEqual(self.store.list_entries(), before_entries)
        self.assertEqual(len(self.store.list_proposals()), len(before_proposals) + 1)
        proposal = self.store.get_proposal(proposal_id)
        self.assertEqual(proposal.content, "考试周会晚一点，平时尽量规律。")
        self.assertEqual(proposal.review_status, "待审核")
        self.assertEqual(proposal.category, "典型选择")
        self.assertIn("大学宿舍", proposal.condition)
        self.assertIn("我在宿舍通常几点睡", proposal.condition)
        self.assertIn(
            "考试周会晚一点",
            self.service.evidence_markdown(answer, conversation),
        )
        source = self.store.feedback_source(proposal_id)
        self.assertEqual(source["reply"], "考试周会晚一点，平时尽量规律。")
        self.service.ask(conversation, "宿舍卫生任务怎样安排？")
        self.assertEqual(self.service._temporary_evidence[conversation], {})

    def test_automatically_created_candidate_updates_profile_only_after_approval(self):
        _conversation, proposal_id = self.create_candidate()
        proposal = self.store.get_proposal(proposal_id)
        self.assertEqual(proposal.content, "我喜欢先讨论作息，再确定关灯时间。")
        self.assertIn("大学宿舍", proposal.condition)
        self.assertEqual(self.store.list_entries(), [])

        message = self.service.review_proposal(
            proposal_id, "approve", "本人已核对原话、条件与例外",
        )
        self.assertIn("已逐条批准", message)
        self.assertEqual(self.store.list_entries()[0].status, "用户确认")
        self.assertEqual(self.store.get_proposal(proposal_id).review_status, "已批准")

    def test_edit_then_reject_does_not_update_profile(self):
        _conversation, proposal_id = self.create_candidate()
        proposal = self.store.get_proposal(proposal_id)
        self.service.edit_proposal(
            proposal_id, "我希望先共同讨论关灯安排。",
            proposal.category, proposal.scene, proposal.condition,
            proposal.valid_until, proposal.sensitivity, proposal.expression_kind,
            proposal.answer_kind, proposal.one_off, "本人调整原话表达",
        )
        self.service.review_proposal(proposal_id, "reject", "这次不保存")
        self.assertEqual(self.store.list_entries(), [])
        self.assertEqual(self.store.get_proposal(proposal_id).review_status, "已驳回")

    def test_correction_undo_is_blocked_after_later_edit(self):
        entry = self.add_confirmed_entry()
        # Build a correction through the same public feedback path.
        conversation = self.service.new_conversation()
        answer, _ = self.service.ask(conversation, "讨论宿舍关灯安排时，我更倾向怎样沟通？")
        session = self.service._session(conversation)
        session.record_reply("考试周我会重新讨论关灯安排。", actor=USER)
        correction_id = session.propose(
            actor=USER, scope="长期适用", condition="宿舍关灯安排",
            category="偏好", target_entry_id=entry.id,
        )
        self.service.review_proposal(correction_id, "approve", "本人确认更正")
        updated = self.store.get_entry(entry.id)
        self.store.update_entry(
            replace(updated, content="后续本人确认的新内容。"), USER, "后续新确认",
        )
        with self.assertRaisesRegex(ValueError, "不能直接撤销"):
            self.service.review_proposal(correction_id, "undo", "尝试撤销旧更正")

    def test_blocks_unknown_or_expired_conversation(self):
        with self.assertRaisesRegex(ValueError, "已结束"):
            self.service.reply_to_follow_up("missing", "某条回复")
        conversation = self.service.new_conversation()
        self.service.end_conversation(conversation)
        with self.assertRaisesRegex(ValueError, "已结束"):
            self.service.ask(conversation, "宿舍里如何商量？")

    def test_builds_gradio_blocks_without_launching_or_network(self):
        with patch("gradio.Blocks.launch",
                   side_effect=AssertionError("测试中不启动服务")) as launch:
            app = self.build_during_running_loop(self.service)
        launch.assert_not_called()
        self.assertIn("宿舍 Agent 聊天体验", app.config["title"])
        self.assertFalse(app.analytics_enabled)
        self.assertEqual(os.environ["GRADIO_ANALYTICS_ENABLED"], "False")
        self.assertGreater(len(app.config["components"]), 10)
        for dependency in app.config["dependencies"]:
            self.assertEqual(len(dependency["outputs"]), len(set(dependency["outputs"])))

    def test_ui_callbacks_run_in_worker_thread_and_clear_previous_event(self):
        app = self.build_during_running_loop(self.service)
        callbacks = {item.fn.__name__: item.fn for item in app.fns.values()}
        with ThreadPoolExecutor(max_workers=1) as worker:
            result = worker.submit(
                callbacks["submit"], "我在宿舍通常几点睡？", [], "", USER,
            ).result()
            self.assertEqual(len(result), 9)
            conversation = result[1]
            continued = worker.submit(
                callbacks["continue_answer"], "平时尽量规律，考试周再沟通。",
                result[0], conversation,
            ).result()
            self.assertIn("本人本次补充", continued[6])
            self.assertIn("自动整理为待审核候选", continued[7])
            self.assertEqual(len(continued), 21)
            proposal_id = continued[8]["value"]
            self.assertEqual(continued[9], "平时尽量规律，考试周再沟通。")
            snapshot = worker.submit(
                self.service.proposal_snapshot, proposal_id,
            ).result()
            self.assertIn("我在宿舍通常几点睡", snapshot[9])
            self.assertIn("本人回复原话", snapshot[9])
            self.assertEqual(
                self.store.get_proposal(proposal_id).review_status, "待审核",
            )
            self.assertEqual(self.store.list_entries(), [])
            fresh = worker.submit(
                callbacks["submit"], "宿舍卫生怎么分配？", continued[0],
                conversation, USER,
            ).result()
            self.assertEqual(len(fresh), 9)
            failed_submit = worker.submit(
                callbacks["submit"], " ", [], "", USER,
            ).result()
            self.assertEqual(len(failed_submit), 9)
            failed_continue = worker.submit(
                callbacks["continue_answer"], "", continued[0], conversation,
            ).result()
            self.assertEqual(len(failed_continue), 21)
            self.assertIn("请先填写本人补充", failed_continue[2])
            cleared = worker.submit(callbacks["new_chat"], conversation).result()
            self.assertEqual(len(cleared), 9)
            self.assertNotIn(conversation, self.service._conversations)

    def test_approval_is_used_by_next_question_and_can_be_undone(self):
        _conversation, proposal_id = self.create_candidate()
        proposal = self.store.get_proposal(proposal_id)
        question = "宿舍关灯安排如何商量？"
        self.service.retrieval_provider = ScopedSyntheticProvider({(question, proposal.condition)})
        conversation = self.service.new_conversation()
        before, _ = self.service.ask(conversation, question)
        self.assertEqual(before.evidence, [])
        self.service.review_proposal(proposal_id, "approve")
        conversation = self.service.new_conversation()
        answer, _ = self.service.ask(conversation, question)
        entry = self.store.list_entries()[0]
        self.assertIn(entry.id, [item.id for item in answer.evidence])
        self.assertIn(entry.content, answer.reply)
        self.assertEqual(self.store.list_entries()[0].status, "用户确认")
        self.service.review_proposal(proposal_id, "undo")
        self.assertEqual(self.store.list_entries(), [])
        after, _ = self.service.ask(conversation, question)
        self.assertEqual(after.evidence, [])

    def test_same_reply_is_deduplicated_and_rejection_needs_no_reason(self):
        conversation, proposal_id = self.create_candidate()
        _, _, repeated_id = self.service.reply_to_follow_up(
            conversation, "我喜欢先讨论作息，再确定关灯时间。",
        )
        self.assertEqual(proposal_id, repeated_id)
        self.assertEqual(len(self.store.list_proposals()), 1)
        self.service.review_proposal(proposal_id, "reject")
        self.assertEqual(self.store.list_entries(), [])
        self.assertEqual(self.store.get_proposal(proposal_id).review_status, "已驳回")


if __name__ == "__main__":
    unittest.main()
