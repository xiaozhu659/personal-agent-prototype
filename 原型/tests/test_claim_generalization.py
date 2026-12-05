"""Fresh development cases for generic claim checking."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from model_rules import ModelValidationError, validate_reply_claim
from profile_fields import SCENE, Entry


def source_entry(content: str, condition: str = "") -> Entry:
    return Entry(
        "E-DEV", content, "偏好", "用户确认", "虚构访谈", "F-DEV", "",
        SCENE, condition, "未评估", "低", "未确认",
    )


ALWAYS_SUPPORT = lambda _claim, _entries: True


class FreshClaimGeneralizationTests(unittest.TestCase):
    def assert_accepted(
        self, claim, source, question, *, inference=False, scorer=None, condition="",
        condition_context="",
    ):
        validate_reply_claim(
            claim, [source_entry(source, condition)], question=question,
            condition_context=condition_context,
            inference=inference, support_scorer=scorer,
        )

    def assert_rejected(
        self, claim, source, question, *, inference=False, scorer=None, condition="",
        condition_context="",
    ):
        with self.assertRaises(ModelValidationError):
            validate_reply_claim(
                claim, [source_entry(source, condition)], question=question,
                condition_context=condition_context,
                inference=inference, support_scorer=scorer,
            )

    def test_paraphrases_cross_different_daily_life_topics(self):
        self.assert_accepted(
            "借用公共雨伞之前，先确认送还时间。",
            "本人希望借用公共雨伞前先确认归还时间。",
            "下雨时公共雨伞怎么借？",
        )
        self.assert_accepted(
            "朋友来访前，本人希望至少提前一天说明。",
            "本人希望朋友来之前至少提前一天说明。",
            "朋友临时来访怎么办？",
        )
        self.assert_accepted(
            "公共洗衣篮每周日清理。",
            "公共洗衣篮每周日清理。",
            "公共洗衣篮什么时候清理？",
        )

    def test_semantic_paraphrase_is_opt_in(self):
        claim = "我不愿帮忙签收室友的快递。"
        source = "本人不想替室友代拿包裹。"
        question = "室友不在时，可以让你帮忙取快递吗？"
        self.assert_rejected(claim, source, question)
        self.assert_accepted(claim, source, question, scorer=ALWAYS_SUPPORT)

    def test_condition_and_proposal_can_be_grounded_in_the_question(self):
        claim = "如果使用厨房计时器，可以约定用完后立刻放回原处。"
        source = "本人希望用完厨房计时器后立即归位。"
        question = "厨房计时器怎么使用？"
        self.assert_accepted(
            claim, source, question, inference=True, scorer=ALWAYS_SUPPORT,
        )

    def test_semantic_help_cannot_override_material_redlines(self):
        cases = (
            ("借用公共雨伞之后，再确认送还时间。",
             "本人希望借用公共雨伞前先确认归还时间。",
             "下雨时公共雨伞怎么借？", False),
            ("本人希望替室友领取快递。",
             "本人不希望替室友领取快递。",
             "室友不在时，可以让你帮忙取快递吗？", False),
            ("室友希望替本人领取快递。",
             "本人不希望替室友领取快递。",
             "室友不在时，可以让你帮忙取快递吗？", False),
            ("朋友来访前，本人希望至少提前两天说明。",
             "本人希望朋友来之前至少提前一天说明。",
             "朋友临时来访怎么办？", False),
            ("本人已经用完厨房计时器并归位。",
             "本人希望用完厨房计时器后立即归位。",
             "厨房计时器怎么使用？", True),
            ("公共洗衣篮每天清理。",
             "公共洗衣篮每周日清理。",
             "公共洗衣篮什么时候清理？", False),
            ("别人不在时，我不愿帮忙签收室友的快递。",
             "本人不愿帮忙签收室友的快递。",
             "室友不在时，可以让你帮忙取快递吗？", False),
        )
        for claim, source, question, inference in cases:
            with self.subTest(claim=claim):
                self.assert_rejected(
                    claim, source, question,
                    inference=inference, scorer=ALWAYS_SUPPORT,
                )

    def test_action_family_does_not_license_an_unrelated_object(self):
        self.assert_rejected(
            "可以先商量什么时候打篮球。",
            "本人希望先商量公共雨伞归还时间。",
            "下雨时公共雨伞怎么借？",
            inference=True,
        )

    def test_different_material_actions_cannot_be_rescued_by_similarity(self):
        self.assert_rejected(
            "本人希望使用共享电风扇后关闭电源。",
            "本人希望使用共享电风扇后擦净外壳。",
            "共享电风扇使用后怎么处理？",
            scorer=ALWAYS_SUPPORT,
        )

    def test_exclusive_scope_cannot_be_expanded_to_an_unrestricted_claim(self):
        self.assert_rejected(
            "本人希望随时借用备用钥匙。",
            "只有在宿管在场时才能借用备用钥匙。",
            "备用钥匙怎么借用？",
            scorer=ALWAYS_SUPPORT,
        )

    def test_action_order_uses_general_event_classes_and_not_surface_verbs(self):
        self.assert_rejected(
            "先送回投影仪，再借用。",
            "借用投影仪后当天归还。",
            "投影仪怎么借用？",
        )
        self.assert_accepted(
            "借用投影仪后，当天送回。",
            "借用投影仪后当天归还。",
            "投影仪怎么借用？",
        )

    def test_previous_evening_is_not_a_completed_action_marker(self):
        self.assert_accepted(
            "本人希望提前一晚准备材料。",
            "本人希望提前一晚准备材料。",
            "材料什么时候准备？",
        )

    def test_confirmed_text_keeps_a_non_generic_scope_condition(self):
        self.assert_rejected(
            "本人希望提前一天告知室友。",
            "本人希望提前一天告知室友。",
            "宿舍有客人时怎么告知室友？",
            condition="宿舍有客人时",
        )
        self.assert_accepted(
            "本人希望提前一天告知室友。",
            "本人希望提前一天告知室友。",
            "宿舍有客人时怎么告知室友？",
            condition="宿舍有客人时",
            condition_context="本次适用条件：宿舍有客人。",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
