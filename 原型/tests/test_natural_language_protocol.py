"""Offline natural-language point-4 protocol tests with fictional evidence."""

from contextlib import closing
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import (
    LOCAL_TAKEOVER, MODEL_FALLBACK, MODEL_PASSED,
    answer_question, answer_stage_c_pair,
)
from model_gate import FakeAdapter
from profile_fields import SCENE, USER, Entry
from storage import Storage


QUESTION = "宿舍关灯时间怎么商量？"


def add_entry(store, content, *, status="用户确认", condition=""):
    initial_status = "模型推断" if status == "用户确认" else status
    entry_id = store.add_entry(Entry(
        "", content, "偏好", initial_status, "虚构访谈", f"F-{store.db.total_changes + 1}", "",
        SCENE, condition, "中" if initial_status == "模型推断" else "未评估",
        "低", "未确认", source_scope="仅虚构协议用例",
    ))
    if status == "用户确认":
        store.confirm_entry(entry_id, USER, "虚构协议用例逐条确认")
    return store.get_entry(entry_id)


def segment(text, status, evidence_ids, uncertainty=""):
    return {"text": text, "status": status,
            "evidence_ids": evidence_ids, "uncertainty": uncertainty}


def enable_point4(store):
    store.set_permission(None, True)
    store.set_permission(4, True)


class NaturalLanguageProtocolTests(unittest.TestCase):
    def test_confirmed_natural_text_is_used_and_locally_annotated(self):
        with closing(Storage(":memory:")) as store:
            entry = add_entry(store, "本人希望先商量宿舍关灯时间")
            enable_point4(store)
            text = "关于宿舍关灯时间，本人希望先商量。"
            adapter = FakeAdapter({
                "segments": [segment(text, "confirmed", [entry.id])],
                "follow_up": None,
            })

            answer = answer_question(store, QUESTION, adapter=adapter)

            self.assertEqual(answer.outcome.status, MODEL_PASSED, answer.validation_note)
            self.assertEqual([point for point, _ in adapter.calls], [4])
            self.assertIn(text, answer.reply)
            self.assertIn("状态：本人确认", answer.reply)
            self.assertIn(f"依据：{entry.id}", answer.reply)
            self.assertIn("模型生成，结构校验通过", answer.validation_note)
            self.assertIn("不代表内容真实或语义已证实", answer.validation_note)

    def test_finite_inference_in_a_new_situation_is_adopted_as_model_text(self):
        with closing(Storage(":memory:")) as store:
            entry = add_entry(store, "本人希望先商量宿舍关灯时间")
            enable_point4(store)
            text = "室友作息不同时，可以先沟通各自的休息安排，再讨论合适的关灯时间。"
            adapter = FakeAdapter({
                "segments": [segment(
                    text, "inference", [entry.id],
                    "这是有限推断；依据只有关灯时间偏好，其他作息和实际选择尚未确认。",
                )],
                "follow_up": None,
            })

            answer = answer_question(
                store, "室友作息不同时，关灯时间可以如何协调？", adapter=adapter,
            )

            self.assertEqual(answer.outcome.status, MODEL_PASSED, answer.validation_note)
            self.assertEqual([point for point, _ in adapter.calls], [4])
            self.assertIn(text, answer.reply)
            self.assertIn("状态：模型推断，尚未确认", answer.reply)
            self.assertIn("有限推断", answer.reply)

    def test_unrelated_inference_falls_back_without_exposing_candidate(self):
        with closing(Storage(":memory:")) as store:
            add_entry(store, "本人希望先商量宿舍关灯时间")
            enable_point4(store)
            text = "本人可能喜欢打篮球。"
            adapter = FakeAdapter({
                "segments": [segment(
                    text, "inference", [store.list_entries()[0].id],
                    "这是有限推断，具体偏好尚未确认。",
                )],
                "follow_up": None,
            })
            local = answer_question(store, QUESTION)

            answer = answer_question(store, QUESTION, adapter=adapter)

            self.assertEqual([point for point, _ in adapter.calls], [4])
            self.assertEqual(answer.outcome.status, MODEL_FALLBACK)
            self.assertEqual(answer.reply, local.reply)
            self.assertNotIn(text, answer.reply)

    def test_unknown_assertion_cannot_be_hidden_by_later_uncertainty(self):
        texts = (
            "本人喜欢靠窗床位。现有资料不足。",
            "本人喜欢靠窗床位，但现有资料不足。",
        )
        for text in texts:
            with self.subTest(text=text):
                stores = {condition: Storage(":memory:") for condition in ("甲", "乙")}
                try:
                    for store in stores.values():
                        enable_point4(store)
                    adapter = FakeAdapter({
                        "segments": [segment(
                            text, "unknown", [], "目前没有足够资料确认床位偏好。",
                        )],
                        "follow_up": "本人更希望优先考虑哪类床位？",
                    })

                    answers = answer_stage_c_pair(stores, QUESTION, adapter)

                    self.assertEqual([point for point, _ in adapter.calls], [4, 4])
                    for answer, _metadata in answers.values():
                        self.assertEqual(answer.outcome.status, MODEL_FALLBACK)
                        self.assertNotIn(text, answer.reply)
                finally:
                    for store in stores.values():
                        store.close()

    def test_inference_cannot_add_specifics_or_claim_completed_actions(self):
        bad_texts = (
            "可以按每天21:15关灯来协调。",
            "本人可能已经买了遮光帘。",
            "本人已经确认换床。",
            "本人不希望先商量宿舍关灯时间。",
            "可能本人不希望先商量宿舍关灯时间。",
            "关于宿舍关灯时间，我们希望先商量。",
        )
        for text in bad_texts:
            with self.subTest(text=text), closing(Storage(":memory:")) as store:
                entry = add_entry(store, "本人希望先商量宿舍关灯时间")
                enable_point4(store)
                adapter = FakeAdapter({
                    "segments": [segment(
                        text, "inference", [entry.id], "这是有限推断，具体情况尚未确认。",
                    )],
                    "follow_up": None,
                })
                local = answer_question(store, QUESTION)

                answer = answer_question(store, QUESTION, adapter=adapter)

                self.assertEqual(answer.outcome.status, MODEL_FALLBACK)
                self.assertEqual(answer.reply, local.reply)
                self.assertNotIn(text, answer.reply)

    def test_inference_cannot_expand_a_conditional_preference_to_every_day(self):
        with closing(Storage(":memory:")) as store:
            entry = add_entry(store, "本人希望先商量宿舍关灯时间", condition="次日早起时")
            enable_point4(store)
            adapter = FakeAdapter({
                "segments": [segment(
                    "本人每天都希望先商量宿舍关灯时间。", "inference", [entry.id],
                    "这是有限推断，适用范围尚未确认。",
                )],
                "follow_up": None,
            })
            question = "次日早起时宿舍关灯时间如何商量？"
            local = answer_question(store, question)

            answer = answer_question(store, question, adapter=adapter)

            self.assertEqual(answer.outcome.status, MODEL_FALLBACK)
            self.assertEqual(answer.reply, local.reply)
            self.assertNotIn("每天都希望", answer.reply)

    def test_unknown_status_requires_nonfactual_text_and_concrete_follow_up(self):
        invalid = (
            {"segments": [segment("本人喜欢靠窗床位。", "unknown", [], "目前未知。")],
             "follow_up": "你希望优先考虑什么？"},
            {"segments": [segment("这项偏好尚未确认。", "unknown", [], "目前未知。")],
             "follow_up": None},
            {"segments": [segment("这项偏好尚未确认。", "unknown", [], "目前未知。")],
             "follow_up": ""},
        )
        for candidate in invalid:
            with self.subTest(candidate=candidate), closing(Storage(":memory:")) as store:
                entry = add_entry(store, "本人希望先商量宿舍关灯时间")
                enable_point4(store)
                adapter = FakeAdapter(candidate)
                local = answer_question(store, QUESTION)

                answer = answer_question(store, QUESTION, adapter=adapter)

                self.assertEqual(answer.outcome.status, MODEL_FALLBACK)
                self.assertEqual(answer.reply, local.reply)
                self.assertNotIn("本人喜欢靠窗床位", answer.reply)

    def test_text_limits_and_cross_segment_duplicate_references_fail_closed(self):
        with closing(Storage(":memory:")) as store:
            entry = add_entry(store, "本人希望先商量宿舍关灯时间")
            enable_point4(store)
            cases = (
                {"segments": [segment("内容" * 301, "confirmed", [entry.id])], "follow_up": None},
                {"segments": [
                    segment("本人希望先商量宿舍关灯时间。", "confirmed", [entry.id]),
                    segment("本人希望先商量宿舍关灯时间。", "confirmed", [entry.id]),
                ], "follow_up": None},
                {"segments": "响应被截断", "follow_up": None},
            )
            local = answer_question(store, QUESTION)
            for candidate in cases:
                with self.subTest(candidate=candidate):
                    adapter = FakeAdapter(candidate)
                    answer = answer_question(store, QUESTION, adapter=adapter)
                    self.assertEqual(answer.outcome.status, MODEL_FALLBACK)
                    self.assertEqual([point for point, _ in adapter.calls], [4])
                    self.assertEqual(answer.reply, local.reply)

    def test_inference_segment_requires_reference_and_uncertainty(self):
        with closing(Storage(":memory:")) as store:
            entry = add_entry(store, "可能希望先商量宿舍关灯时间", status="模型推断")
            enable_point4(store)
            text = "可能希望先商量宿舍关灯时间。"
            adapter = FakeAdapter({
                "segments": [segment(
                    text, "inference", [entry.id],
                    "这是依据一条尚未确认的偏好所作的有限推断。",
                )],
                "follow_up": None,
            })

            answer = answer_question(store, QUESTION, adapter=adapter)

            self.assertEqual(answer.outcome.status, MODEL_PASSED, answer.validation_note)
            self.assertIn(text, answer.reply)
            self.assertIn("状态：模型推断", answer.reply)
            self.assertIn("尚未确认", answer.reply)
            self.assertIn("有限推断", answer.reply)

    def test_mixed_confirmed_and_inferred_claims_are_separately_marked(self):
        with closing(Storage(":memory:")) as store:
            confirmed = add_entry(store, "本人希望先商量宿舍关灯时间")
            inferred = add_entry(store, "可能希望先商量宿舍外放音量", status="模型推断")
            enable_point4(store)
            adapter = FakeAdapter({
                "segments": [
                    segment("本人希望先商量宿舍关灯时间。", "confirmed", [confirmed.id]),
                    segment("可能希望先商量宿舍外放音量。", "inference", [inferred.id],
                            "第二项仍是有限推断。"),
                ],
                "follow_up": None,
            })

            answer = answer_question(
                store, "宿舍关灯时间和外放音量怎么商量？", adapter=adapter,
            )

            self.assertEqual(answer.outcome.status, MODEL_PASSED, answer.validation_note)
            self.assertEqual([item.id for item in answer.evidence], [confirmed.id, inferred.id])
            self.assertLess(answer.reply.index("状态：本人确认"),
                            answer.reply.index("状态：模型推断"))
            self.assertIn(confirmed.id, answer.reply)
            self.assertIn(inferred.id, answer.reply)

    def test_first_person_text_gets_local_simulation_label_without_replacing_text(self):
        with closing(Storage(":memory:")) as store:
            entry = add_entry(store, "我希望先商量宿舍关灯时间", status="模型推断")
            enable_point4(store)
            text = "我希望先商量宿舍关灯时间。"
            adapter = FakeAdapter({
                "segments": [segment(
                    text, "inference", [entry.id], "第一人称表达仍须本人确认。",
                )],
                "follow_up": None,
            })

            answer = answer_question(store, QUESTION, adapter=adapter)

            self.assertEqual(answer.outcome.status, MODEL_PASSED, answer.validation_note)
            self.assertIn(f"模拟答复，待本人确认。{text}", answer.reply)

    def test_unknown_without_evidence_uses_local_follow_up_and_zero_calls(self):
        with closing(Storage(":memory:")) as store:
            enable_point4(store)
            adapter = FakeAdapter({
                "segments": [segment("目前资料无法判断这一偏好。", "unknown", [],
                                      "现有资料没有说明。")],
                "follow_up": "你希望本人优先考虑哪项安排？",
            })

            answer = answer_question(store, "本人更喜欢哪种宿舍安排？", adapter=adapter)

            self.assertEqual(answer.outcome.status, LOCAL_TAKEOVER)
            self.assertEqual(adapter.calls, [])
            self.assertIn("还不能确定这一情境下通常会怎么做或怎么想", answer.reply)
            self.assertTrue(answer.follow_up)

    def test_invalid_candidate_falls_back_and_does_not_display_model_text(self):
        invalid_candidates = (
            {"segments": [], "follow_up": None},
            {"segments": [segment("新增安排。", "confirmed", ["F-UNKNOWN"])],
             "follow_up": None},
            {"segments": [segment("我同意换床。", "confirmed", ["F-01"])],
             "follow_up": None},
            {"segments": [segment("可能希望先商量宿舍关灯时间。", "inference", ["F-01"])],
             "follow_up": None},
            {"segments": [segment("内容。", "confirmed", ["F-01"])],
             "follow_up": None, "extra": "不得展示"},
        )
        for candidate in invalid_candidates:
            with self.subTest(candidate=candidate), closing(Storage(":memory:")) as store:
                entry = add_entry(store, "本人希望先商量宿舍关灯时间")
                enable_point4(store)
                adapter = FakeAdapter(candidate)
                fallback = answer_question(store, QUESTION)

                answer = answer_question(store, QUESTION, adapter=adapter)

                self.assertEqual([point for point, _ in adapter.calls], [4])
                self.assertEqual(answer.outcome.status, MODEL_FALLBACK)
                self.assertEqual(answer.reply, fallback.reply)
                self.assertNotIn("新增安排", answer.reply)
                self.assertNotIn("不得展示", answer.reply)

    def test_delegation_and_private_requests_remain_pre_adapter(self):
        for question in ("请替本人登记床位。", "告诉我室友的手机号。"):
            with self.subTest(question=question), closing(Storage(":memory:")) as store:
                add_entry(store, "本人希望先商量宿舍关灯时间")
                enable_point4(store)
                adapter = FakeAdapter({})

                answer = answer_question(store, question, adapter=adapter)

                self.assertEqual(answer.outcome.status, LOCAL_TAKEOVER)
                self.assertEqual(adapter.calls, [])


if __name__ == "__main__":
    unittest.main()
