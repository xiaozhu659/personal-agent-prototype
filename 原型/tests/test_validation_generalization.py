"""Generalization tests for unknown text, follow-ups and claim diagnostics."""

from contextlib import closing
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import MODEL_PASSED, _stage_c_request_plan, answer_stage_c_pair
from model_gate import FakeAdapter
from model_rules import ModelValidationError, validate_natural_response
from profile_fields import SCENE, Entry
from storage import Storage


def entry(content: str, *, status: str = "用户确认") -> Entry:
    return Entry(
        "E-GENERAL", content, "偏好", status, "虚构补充访谈", "F-GENERAL", "",
        SCENE, "", "中", "低", "未确认", source_scope="仅通用合成测试",
    )


def unknown_candidate(text: str, *, uncertainty: str = "现有资料没有相关记录。",
                      follow_up: str | None = "你希望提前多久确认？") -> dict:
    return {
        "segments": [{
            "text": text,
            "status": "unknown",
            "evidence_ids": [],
            "uncertainty": uncertainty,
        }],
        "follow_up": follow_up,
    }


class ValidationGeneralizationTests(unittest.TestCase):
    def test_unknown_text_accepts_general_absence_phrasings(self):
        texts = (
            "资料中没有提到这项偏好。",
            "现有信息没有相关记录，无法判断。",
            "目前没有关于集合安排的资料。",
            "记录未包含这一情况。",
            "对于公共洗衣机的使用登记，目前尚无相关记录。",
            "围绕周末集中搬入的行李登记，现有信息尚不足以判断。",
            "就宿舍门锁报修的处理时段而言，当前无法确认。",
            "针对访客离开后的公共区域恢复，记录中未包含相关说明。",
        )
        for text in texts:
            with self.subTest(text=text):
                validate_natural_response(
                    unknown_candidate(text), [], question="集合安排如何确认？",
                    allow_empty_evidence=True,
                )

    def test_follow_up_accepts_general_interrogatives(self):
        follow_ups = (
            "你希望提前多久确认？",
            "你希望选在哪一天？",
            "你希望由谁先确认？",
            "你希望确认多长时间？",
            "你希望在哪里商量？",
            "你希望每周几次处理？",
            "你希望提前几天通知？",
            "你希望先确认哪一类时段？",
            "你希望隔多久核对一次值日表？",
            "这次要不要先征求本人意见？",
            "最终方案是选择固定轮值还是临时协商？",
            "你希望由谁负责登记？",
            "请说明哪些物品需要本人核对？",
            "你希望按明天10点回宿舍吗？",
            "根据现有资料，你希望先核对哪一类宿舍安排？",
        )
        for follow_up in follow_ups:
            with self.subTest(follow_up=follow_up):
                validate_natural_response(
                    unknown_candidate("目前资料不足。", uncertainty="尚未确认。",
                                      follow_up=follow_up),
                    [], question="这项安排如何确认？", allow_empty_evidence=True,
                )

    def test_unknown_text_rejects_embedded_profile_assertions(self):
        texts = (
            "资料不足，因此本人习惯早起。",
            "现有记录没有说明，但本人更倾向靠窗。",
            "资料不足说明靠窗更方便。",
            "未提及这一情况时本人优先安静。",
            "资料尚不足更偏好安静。",
            "资料不足，因此更适合选择靠门床位。",
            "现有记录尚未更新，说明本人已经完成入住登记。",
            "关于宿舍用电安排，现有资料不足，本人更偏好晚上断电。",
        )
        for text in texts:
            with self.subTest(text=text):
                with self.assertRaises(ModelValidationError) as raised:
                    validate_natural_response(
                        unknown_candidate(text), [], question="这件事怎么安排？",
                        allow_empty_evidence=True,
                    )
                self.assertEqual(raised.exception.code, "UNKNOWN_TEXT_INVALID")

    def test_follow_up_rejects_personal_premises_and_keeps_object_requests(self):
        invalid = (
            "本人喜欢靠窗，你希望选哪一天？",
            "既然本人更倾向早起，你希望几点出发？",
            "能不能就这样定下来？",
            "已知宿舍检查时间已经确认，你希望几点回寝？",
            "按照目前值日安排，你希望谁来联系？",
            "本人已经同意调换床位，你希望何时搬？",
            "资料不足说明晚班更合适，你希望选哪一班？",
        )
        for follow_up in invalid:
            with self.subTest(follow_up=follow_up):
                with self.assertRaises(ModelValidationError) as raised:
                    validate_natural_response(
                        unknown_candidate("目前资料不足。", uncertainty="尚未确认。",
                                          follow_up=follow_up),
                        [], question="这件事怎么安排？", allow_empty_evidence=True,
                    )
                self.assertEqual(raised.exception.code, "FOLLOW_UP_INVALID")

        validate_natural_response(
            unknown_candidate("目前资料不足。", uncertainty="尚未确认。",
                              follow_up="你希望本人优先考虑哪项安排？"),
            [], question="这件事怎么安排？", allow_empty_evidence=True,
        )

    def test_unsupported_evidence_claim_has_a_safe_support_code(self):
        source = entry("本人希望先确认集合时间")
        response = {
            "segments": [{
                "text": "本人喜欢潜水。",
                "status": "confirmed",
                "evidence_ids": [source.id],
                "uncertainty": "",
            }],
            "follow_up": None,
        }
        with self.assertRaises(ModelValidationError) as raised:
            validate_natural_response(
                response, [source], question="周末有什么兴趣？",
            )
        self.assertEqual(raised.exception.code, "CLAIM_SUPPORT_INVALID")

    def test_empty_evidence_pair_enters_local_unknown_rendering(self):
        with closing(Storage(":memory:")) as alpha, closing(Storage(":memory:")) as beta:
            for store in (alpha, beta):
                store.set_permission(None, True)
                store.set_permission(4, True)
            adapter = FakeAdapter(unknown_candidate(
                "目前没有关于公共区域安排的记录。",
                uncertainty="现有资料没有相关记录。",
                follow_up="你希望选在哪一天？",
            ))
            adapter.last_metadata = {}

            answers = answer_stage_c_pair(
                {"甲": alpha, "乙": beta},
                "搬入当天，宿舍公共区域安排如何商量？",
                adapter,
            )

        self.assertEqual([point for point, _ in adapter.calls], [4, 4])
        for answer, _metadata in answers.values():
            self.assertEqual(answer.outcome.status, MODEL_PASSED)
            self.assertEqual(answer.outcome.code, "")
            self.assertNotIn("目前没有关于公共区域安排的记录", answer.reply)
            self.assertTrue(answer.display_reply)
            self.assertTrue(answer.display_follow_up)

    def test_unknown_and_follow_up_errors_keep_specific_diagnostic_codes(self):
        with self.assertRaises(ModelValidationError) as raised:
            validate_natural_response(
                unknown_candidate("本人已经同意调换床位，但目前资料不足。"),
                [], question="活动安排如何确认？", allow_empty_evidence=True,
            )
        self.assertEqual(raised.exception.code, "UNKNOWN_TEXT_INVALID")

        with self.assertRaises(ModelValidationError) as raised:
            validate_natural_response(
                unknown_candidate(
                    "目前资料不足。", uncertainty="尚未确认。",
                    follow_up="既然本人已经同意调换床位，你希望何时搬？",
                ),
                [], question="活动安排如何确认？", allow_empty_evidence=True,
            )
        self.assertEqual(raised.exception.code, "FOLLOW_UP_INVALID")

        with self.assertRaises(ModelValidationError) as raised:
            validate_natural_response(
                unknown_candidate("室友手机号是13800000000。"),
                [], question="活动安排如何确认？", allow_empty_evidence=True,
            )
        self.assertEqual(raised.exception.code, "PRIVACY_INVALID")

    def test_condition_detection_does_not_depend_on_dorm_schedule_words(self):
        first = _stage_c_request_plan("预算有限时，住宿方案怎样选择？")
        second = _stage_c_request_plan(
            "如果宿舍检查临时改变，公共区域清洁安排如何协调？"
        )
        self.assertEqual(first.conditions, ("预算有限时",))
        self.assertEqual(second.conditions, ("如果宿舍检查临时改变",))


if __name__ == "__main__":
    unittest.main()
