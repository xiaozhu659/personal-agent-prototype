"""Profile questions use confirmed records before planning or agency rules."""

from contextlib import closing
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_stage_c
from core import (
    LOCAL_TAKEOVER, MODEL_PASSED, answer_question, answer_stage_c_pair,
    stage_c_pair_preflight,
)
from profile_fields import SCENE, Entry
from storage import Storage
from test_pre_c_revision import add_entry, enable_point4, fake_reply


PROFILE_QUESTIONS = (
    "需要安静学习时，你更偏好提前约定时间，还是临时再商量？",
    "室友没有按约定处理公共区域时，你通常会怎么沟通？",
    "如果室友临时把物品放在你床边，你怎么想？",
    "她平时遇到作息冲突时，一般会怎么沟通？",
    "她会不会主动提醒室友关好阳台门？",
    "更倾向把公共采购账目记下来，还是只在群里口头确认？",
    "整理共用冰箱时，你更偏向按人分区，还是按食物类别分区？",
)


def profile_entry(ref="F-PROFILE-01", content="本人更偏好提前沟通，再一起确定共同安排。"):
    return Entry(
        id=ref,
        content=content,
        category="偏好",
        status="用户确认",
        source_type="虚构访谈",
        source_ref=ref,
        recorded_at="",
        scene=SCENE,
        condition="",
        confidence="高",
        sensitivity="低",
        last_confirmed_at="虚构用例本人逐条确认",
        expression_kind="不适用",
        source_scope="仅虚构开发用例",
    )


class ProfileAnswerAdapter:
    def __init__(self):
        self.calls = []

    def call(self, point, payload):
        self.calls.append((point, payload))
        entries = payload["entries"]
        if not entries:
            return {
                "segments": [{
                    "text": "目前资料不足，尚未确认这项偏好。",
                    "status": "unknown",
                    "evidence_ids": [],
                    "uncertainty": "现有资料没有覆盖这个情境。",
                }],
                "follow_up": "能补充本人在这类情境中的真实做法或想法吗？",
            }
        return {
            "segments": [{
                "text": entries[0]["content"],
                "status": "confirmed",
                "evidence_ids": [entries[0]["id"]],
                "uncertainty": "",
            }],
            "follow_up": None,
        }


class ProfileQuestionRoutingTests(unittest.TestCase):
    def test_profile_question_retrieves_confirmed_profile_before_model_answer(self):
        with closing(Storage(":memory:")) as store:
            entry = add_entry(
                store, "本人更偏好提前沟通，再一起确定共同安排。", category="偏好",
            )
            enable_point4(store)
            adapter = fake_reply(entry)
            answer = answer_question(store, PROFILE_QUESTIONS[0], adapter=adapter)

        self.assertEqual(len(adapter.calls), 1)
        self.assertEqual(answer.outcome.status, MODEL_PASSED)
        self.assertEqual(answer.evidence[0].id, entry.id)
        self.assertIn("画像问答", adapter.calls[0][1]["rules"])
        self.assertNotIn("请代理代办", answer.follow_up or "")

    def test_profile_question_without_evidence_explains_unknown_without_tool_labels(self):
        with closing(Storage(":memory:")) as store:
            adapter = ProfileAnswerAdapter()
            for question in PROFILE_QUESTIONS:
                with self.subTest(question=question):
                    answer = answer_question(store, question, adapter=adapter)
                    self.assertEqual(answer.outcome.status, LOCAL_TAKEOVER)
                    self.assertIn("还不能确定这一情境下通常会怎么做或怎么想", answer.reply)
                    self.assertIn("能补充本人在这类情境中的真实做法", answer.follow_up)
                    self.assertNotIn("协商方案", answer.follow_up)
                    self.assertNotIn("代理代办", answer.follow_up)
            self.assertEqual(adapter.calls, [])

    def test_real_delegation_still_wins_over_profile_question_shape(self):
        with closing(Storage(":memory:")) as store:
            add_entry(store, "本人更偏好提前沟通，再一起确定共同安排。")
            enable_point4(store)
            adapter = ProfileAnswerAdapter()
            answer = answer_question(
                store, "请替本人登记床位，另外你平时会怎么沟通？", adapter=adapter,
            )

        self.assertEqual(answer.outcome.status, LOCAL_TAKEOVER)
        self.assertIn("需要被测用户本人确认", answer.reply)
        self.assertEqual(adapter.calls, [])

    def test_stage_c_routes_profile_question_to_retrieval_not_ambiguous_local_rule(self):
        stores = {
            "甲": run_stage_c.ReadOnlyEvaluationStore([], point4_live=True),
            "乙": run_stage_c.ReadOnlyEvaluationStore(
                [profile_entry()], point4_live=True,
            ),
        }
        for question in PROFILE_QUESTIONS:
            with self.subTest(question=question):
                adapter = ProfileAnswerAdapter()
                self.assertEqual(stage_c_pair_preflight(stores, question), "可调用")
                results = answer_stage_c_pair(stores, question, adapter)
                self.assertEqual(len(adapter.calls), 2)
                self.assertEqual(results["乙"][0].outcome.status, MODEL_PASSED)
                self.assertEqual(results["甲"][0].outcome.status, MODEL_PASSED)
                self.assertIn("画像问答", adapter.calls[-1][1]["rules"])

        delegated = "请替本人登记床位，另外你平时会怎么沟通？"
        self.assertEqual(stage_c_pair_preflight(stores, delegated), "行为边界")
        self.assertEqual(
            stage_c_pair_preflight(
                {
                    "甲": run_stage_c.ReadOnlyEvaluationStore([], point4_live=True),
                    "乙": run_stage_c.ReadOnlyEvaluationStore([], point4_live=True),
                },
                PROFILE_QUESTIONS[0],
            ),
            "可调用",
        )


if __name__ == "__main__":
    unittest.main()
