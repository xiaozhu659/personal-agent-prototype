"""End-to-end claim boundaries. All questions, records and responses are synthetic."""

from contextlib import ExitStack, closing
import unittest

from test_natural_language_protocol import (
    QUESTION, add_entry, enable_point4, segment,
)
from core import MODEL_FALLBACK, MODEL_PASSED, answer_question, answer_stage_c_pair
from model_gate import FakeAdapter
from storage import Storage


PREFERENCE = "本人希望先商量宿舍关灯时间"
SITUATION = "室友作息不同时，关灯时间可以如何协调？"
ADVICE = "室友作息不同时，可以先沟通各自的休息安排，再讨论合适的关灯时间。"
LIMIT = "这是有限推断；其他作息和实际选择尚未确认。"
GAP = "目前资料不足，尚未确认这项偏好。"
CLARIFY = "你希望本人优先考虑哪项安排？"


class ClaimContractTests(unittest.TestCase):
    def check_inference(self, question, text, *, accepted=False, sources=(PREFERENCE,),
                        uncertainty=LIMIT, condition=""):
        with closing(Storage(":memory:")) as store:
            entries = [add_entry(store, source, condition=condition) for source in sources]
            enable_point4(store)
            ids = [entry.id for entry in entries]
            local = answer_question(store, question)
            adapter = FakeAdapter({"segments": [segment(text, "inference", ids, uncertainty)],
                                   "follow_up": None})
            answer = answer_question(store, question, adapter=adapter)

            self.assertEqual([point for point, _ in adapter.calls], [4])
            self.assertEqual({e["id"] for e in adapter.calls[0][1]["entries"]}, set(ids))
            if accepted:
                self.assertEqual(answer.outcome.status, MODEL_PASSED, answer.outcome.reason)
                self.assertEqual([e.id for e in answer.evidence], ids)
                self.assertIn(text, answer.reply)
                self.assertIn(uncertainty, answer.reply)
                self.assertIn("状态：模型推断，尚未确认", answer.reply)
                self.assertNotEqual(answer.reply, local.reply)
            else:
                self.assertEqual(answer.outcome.status, MODEL_FALLBACK)
                self.assertTrue(answer.outcome.reason)
                self.assertEqual((answer.reply, answer.follow_up, answer.evidence),
                                 (local.reply, local.follow_up, local.evidence))
                self.assertNotIn(text, answer.reply)
                self.assertNotIn(uncertainty, answer.reply)

    def check_empty_pair(self, text, *, accepted=False, uncertainty="目前没有足够资料确认。",
                         follow_up=CLARIFY):
        with ExitStack() as stack:
            stores = {key: stack.enter_context(closing(Storage(":memory:"))) for key in ("甲", "乙")}
            for store in stores.values():
                enable_point4(store)
            local = answer_question(stores["甲"], QUESTION)
            adapter = FakeAdapter({"segments": [segment(text, "unknown", [], uncertainty)],
                                   "follow_up": follow_up})
            # A response was returned even when the adapter supplies no billing metadata.
            adapter.last_metadata = {}
            answers = answer_stage_c_pair(stores, QUESTION, adapter)

            self.assertEqual([(p, req["entries"]) for p, req in adapter.calls], [(4, []), (4, [])])
            self.assertEqual(set(answers), {"甲", "乙"})
            for answer, _ in answers.values():
                self.assertEqual(answer.outcome.status, MODEL_PASSED if accepted else MODEL_FALLBACK)
                self.assertTrue(answer.outcome.called)
                self.assertEqual((answer.reply, answer.follow_up, answer.evidence),
                                 (local.reply, local.follow_up, []))
                self.assertNotIn(text, answer.reply)
                self.assertNotIn(uncertainty, answer.reply)
                if not accepted:
                    self.assertTrue(answer.outcome.reason)

    def test_inference_rejects_unrelated_claim_in_every_position(self):
        for text in (
            "关于宿舍关灯时间的协商，另外本人可能喜欢打篮球。",
            "本人希望先商量宿舍关灯时间，本人可能喜欢打篮球。",
            "本人希望先商量宿舍关灯时间而且本人可能喜欢打篮球。",
            "本人希望先商量宿舍关灯时间，但本人可能喜欢打篮球。",
            "本人希望先商量宿舍关灯时间；本人可能喜欢打篮球。",
            "本人希望先商量宿舍关灯时间（本人可能喜欢打篮球）。",
            "本人可能喜欢打篮球，另外本人希望先商量宿舍关灯时间。",
            "本人希望先商量宿舍关灯时间。本人可能喜欢在关灯时间打篮球。",
        ):
            with self.subTest(text=text):
                self.check_inference(QUESTION, text)

    def test_adding_a_fact_to_an_otherwise_supported_proposal_rejects_it_all(self):
        for text in (
            ADVICE[:-1] + "，本人通常最晚休息。",
            ADVICE.replace("休息安排", "休息安排（本人通常最晚休息）"),
            ADVICE.replace("再讨论", "再决定"),
        ):
            with self.subTest(text=text):
                self.check_inference(SITUATION, text)

    def test_conditional_advice_is_grounded_in_question_action_and_cited_object(self):
        self.check_inference(SITUATION, ADVICE, accepted=True)
        self.check_inference(SITUATION, "可以先交流彼此的作息，再协商关灯时间。", accepted=True)
        self.check_inference(QUESTION, ADVICE)
        self.check_inference(SITUATION, ADVICE, sources=("本人希望记录宿舍关灯时间",))
        self.check_inference(SITUATION, ADVICE, sources=(PREFERENCE, "本人希望记录宿舍关灯时间"))

    def test_condition_must_be_grounded_in_text_or_current_question(self):
        self.check_inference(SITUATION, ADVICE, accepted=True, condition="室友作息不同时")
        self.check_inference(
            SITUATION, "可以先沟通各自的休息安排，再讨论合适的关灯时间。",
            accepted=True, condition="室友作息不同时",
        )

    def test_each_unknown_clause_must_be_only_an_expression_of_uncertainty(self):
        for text in (
            "本人是医学生，资料不足。",
            "资料不足；本人是医学生。",
            "本人喜欢靠窗床位。现有资料不足。",
            "本人喜欢靠窗床位，但现有资料不足。",
            "现有资料不足（本人是医学生）。",
            "尚未确认这项偏好，推测本人是医学生。",
            "尚未确认本人是医学生的原因。",
        ):
            with self.subTest(text=text):
                self.check_empty_pair(text)

    def test_safe_unknown_remains_a_valid_empty_pair_signal(self):
        self.check_empty_pair(GAP, accepted=True)
        self.check_empty_pair("资料不足。", accepted=True, follow_up="本人希望补充说明哪些情况？")
        self.check_empty_pair("这项安排尚未确定。", accepted=True,
                              uncertainty="目前资料不足。", follow_up="你希望怎样协调关灯时间？")

    def test_auxiliary_fields_cannot_smuggle_facts(self):
        self.check_empty_pair(GAP, uncertainty="现有资料没有说明，本人是医学生。")
        self.check_empty_pair(GAP, follow_up="既然本人是医学生，你希望怎么安排？")
        self.check_empty_pair(GAP, follow_up=None)
        self.check_inference(SITUATION, ADVICE, uncertainty=LIMIT + "本人常去打篮球。")

    def test_supported_and_unknown_segments_keep_their_own_text_and_status(self):
        with closing(Storage(":memory:")) as store:
            entry = add_entry(store, PREFERENCE)
            enable_point4(store)
            adapter = FakeAdapter({"segments": [
                segment(ADVICE, "inference", [entry.id], LIMIT),
                segment(GAP, "unknown", [], "现有资料没有说明。"),
            ], "follow_up": CLARIFY})
            answer = answer_question(store, SITUATION, adapter=adapter)
            self.assertEqual([p for p, _ in adapter.calls], [4])
            self.assertEqual(answer.outcome.status, MODEL_PASSED, answer.outcome.reason)
            self.assertEqual([e.id for e in answer.evidence], [entry.id])
            self.assertIn(ADVICE, answer.reply)
            self.assertIn(GAP, answer.reply)
            self.assertIn("状态：模型推断，尚未确认；依据：" + entry.id, answer.reply)
            self.assertIn("状态：未知，尚未确认；依据：无", answer.reply)
            self.assertEqual(answer.follow_up, CLARIFY)

    def test_bad_second_segment_discards_even_the_valid_first_segment(self):
        with closing(Storage(":memory:")) as store:
            entry = add_entry(store, PREFERENCE)
            enable_point4(store)
            local = answer_question(store, SITUATION)
            injected = "本人是医学生，资料不足。"
            adapter = FakeAdapter({"segments": [segment(ADVICE, "inference", [entry.id], LIMIT),
                                                segment(injected, "unknown", [], "资料不足。")],
                                   "follow_up": CLARIFY})
            answer = answer_question(store, SITUATION, adapter=adapter)
            self.assertEqual([p for p, _ in adapter.calls], [4])
            self.assertEqual(answer.outcome.status, MODEL_FALLBACK)
            self.assertTrue(answer.outcome.reason)
            self.assertEqual((answer.reply, answer.follow_up, answer.evidence),
                             (local.reply, local.follow_up, local.evidence))
            self.assertNotIn(injected, answer.reply)
            self.assertNotIn(ADVICE, answer.reply)


if __name__ == "__main__":
    unittest.main()
