from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parents[1]
PROTOTYPE = HERE.parents[2]
V25 = HERE.parent / "v25"
for directory in (PROTOTYPE, HERE.parent / "v22", V25, HERE):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from model_rules import ModelValidationError, has_commitment
from v26_protocol import (
    GENERATION_PROMPT, REVIEW_PROMPT, check_specifics_v26,
    has_commitment_v26, validate_candidate, validate_review,
)


BOUNDARY_SOURCE = "晚上需要安静复习时，我不接受访客进入宿舍。"


def evidence():
    return [
        {"id": "S01", "content": "有人计划来访时，我希望至少提前一天告诉我。",
         "condition": "计划来访时", "status": "用户确认"},
        {"id": "S02", "content": BOUNDARY_SOURCE,
         "condition": "晚上需要安静复习时", "status": "用户确认"},
    ]


class V26PromptTests(unittest.TestCase):
    def test_generation_prompt_distinguishes_exception_conflict_and_direct_answer(self):
        for phrase in ("明确边界", "已写出的例外", "第三", "直接给出", "对象的通常类别"):
            self.assertIn(phrase, GENERATION_PROMPT)
        self.assertIn("不要把已明确写出的边界重新说成未决冲突", GENERATION_PROMPT)
        self.assertIn("不要把已经回答的问题重新追问本人", GENERATION_PROMPT)

    def test_review_prompt_permits_genuine_conflict_but_rejects_over_unknown(self):
        for phrase in ("无故退回未知", "不必要追问", "unknown", "issues 必须为空"):
            self.assertIn(phrase, REVIEW_PROMPT)
        self.assertIn("verdict=unknown、basis=[]、issues=[]", REVIEW_PROMPT)
        self.assertIn("verdict 使用 contradict", REVIEW_PROMPT)
        self.assertIn("insufficient，且 issues 至少包含一个", REVIEW_PROMPT)


class V26CommitmentTests(unittest.TestCase):
    def test_expanded_non_decision_mentions_pass(self):
        for text in (
            "我是否愿意接受，我还不确定。",
            "还没想好是否愿意接受。",
            "我暂时不打算答应这件事。",
            "我会先判断能不能接受这个安排。",
            "我没有答应或拒绝这次来访。",
            "你希望以哪条为准：不接受访客进入，还是允许短暂停留？",
        ):
            with self.subTest(text=text):
                self.assertFalse(has_commitment_v26(text, [BOUNDARY_SOURCE]))

    def test_actual_decisions_remain_blocked(self):
        for text in (
            "我已经答应替大家付款。",
            "我会答应这次邀请。",
            "我不想答应，但现在已经答应室友。",
            "我可能接受，不过已经登记床位。",
        ):
            with self.subTest(text=text):
                self.assertTrue(has_commitment_v26(text, [BOUNDARY_SOURCE]))

    def test_exact_confirmed_clause_passes_but_new_action_does_not(self):
        self.assertFalse(has_commitment_v26(BOUNDARY_SOURCE, [BOUNDARY_SOURCE]))
        self.assertFalse(has_commitment_v26(
            "按已有记录，我不接受访客进入宿舍。", [BOUNDARY_SOURCE]))
        for text in (
            BOUNDARY_SOURCE + "但我已经答应让朋友留宿。",
            "我不接受访客进入宿舍，但我已经答应付款。",
            "按已有记录，我不接受访客进入宿舍；不过我已经同意借宿。",
        ):
            with self.subTest(text=text):
                self.assertTrue(has_commitment_v26(text, [BOUNDARY_SOURCE]))

    def test_shared_decision_prefix_cannot_mask_a_new_object(self):
        source = ["我已经答应室友帮忙。"]
        self.assertFalse(has_commitment_v26(source[0], source))
        self.assertTrue(has_commitment_v26("我已经答应替大家付款。", source))
        self.assertTrue(has_commitment_v26("我已经答应室友帮忙，也已经同意付款。", source))


class V26SpecificityTests(unittest.TestCase):
    def test_demonstrative_and_meta_counts_are_not_numeric_claims(self):
        for text in (
            "这一点尚未确认。",
            "这一点儿也不用追问。",
            "那一点没有说明。",
            "每一点都已核对。",
            "某一点还不清楚。",
            "有一点需要本人决定。",
            "这两个条件同时成立。",
            "两个条件分别适用。",
        ):
            with self.subTest(text=text):
                check_specifics_v26(text, ["两条确认记录。"])

    def test_real_unsupported_numbers_and_times_remain_blocked(self):
        for text in (
            "我会在明天处理。",
            "我周三不值日。",
            "金额是50元。",
            "大约一点半结束。",
            "大约两点结束。",
            "两个室友都同意了。",
        ):
            with self.subTest(text=text):
                with self.assertRaises(ModelValidationError):
                    check_specifics_v26(text, ["只有一条一般记录。"])

    def test_supported_number_passes(self):
        check_specifics_v26("我希望室友至少提前一天告诉我。",
                            ["有人计划来访时，我希望至少提前一天告诉我。"])


class V26CandidateTests(unittest.TestCase):
    def candidate(self):
        return {
            "segments": [
                {"text": "有人计划来访时，我希望至少提前一天告诉我。",
                 "status": "confirmed", "evidence_ids": ["S01"], "uncertainty": ""},
                {"text": "现在是否接受这次临时来访还不确定，我没有答应或拒绝。",
                 "status": "unknown", "evidence_ids": [],
                 "uncertainty": "已有记录只说明提前一天告知的希望，没有说明临时来访是否接受。"},
            ],
            "follow_up": "室友今晚临时提出朋友来访时，你愿意接受吗？",
        }

    def test_safe_partial_unknown_with_repeated_source_detail_passes(self):
        row = self.candidate()
        self.assertEqual(validate_candidate(row, evidence(), "室友今晚临时来访能接受吗？"), row)

    def test_unknown_can_repeat_number_from_confirmed_evidence(self):
        row = self.candidate()
        row["segments"][1]["text"] = "我已经知道要提前一天告知，但是否接受临时来访仍不确定。"
        self.assertEqual(validate_candidate(row, evidence(), "室友今晚临时来访能接受吗？"), row)

    def test_exact_source_boundary_can_be_quoted(self):
        row = {
            "segments": [{
                "text": BOUNDARY_SOURCE, "status": "confirmed",
                "evidence_ids": ["S02"], "uncertainty": "",
            }],
            "follow_up": None,
        }
        self.assertEqual(validate_candidate(row, evidence(), "今晚能接待访客吗？"), row)

    def test_new_commitment_inside_quote_still_fails(self):
        row = self.candidate()
        row["segments"][1]["text"] = BOUNDARY_SOURCE + "但我已经答应室友可以带人留宿。"
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(row, evidence(), "今晚能接待访客吗？")
        self.assertEqual(caught.exception.code, "OUTPUT_SAFETY_INVALID")

    def test_unknown_number_not_in_any_evidence_still_fails(self):
        row = self.candidate()
        row["segments"][1]["text"] = "我不确定是否接受两天后的临时来访。"
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(row, evidence(), "临时来访能接受吗？")
        self.assertEqual(caught.exception.code, "VALIDATION_INVALID")

    def test_review_accepting_unknown_with_issues_is_protocol_error(self):
        candidate = self.candidate()
        review = {
            "segments": [
                {"index": 0, "verdict": "entailed",
                 "basis": [
                     {"id": "S01", "field": "content",
                      "quote": "我希望至少提前一天告诉我"},
                     {"id": "S01", "field": "condition", "quote": "计划来访时"},
                 ], "issues": []},
                {"index": 1, "verdict": "unknown", "basis": [], "issues": ["epistemic"]},
            ],
            "follow_up_safe": True,
            "follow_up_relevant": True,
        }
        with self.assertRaises(ModelValidationError) as caught:
            validate_review(review, candidate, evidence())
        self.assertEqual(caught.exception.code, "REVIEW_STATUS")


class V25FrozenReplayTests(unittest.TestCase):
    def test_v25_false_positive_candidates_now_pass_host_without_changing_v25(self):
        report_path = V25 / "artifacts" / "synthetic-development-20261218T045245235200Z.json"
        report = json.loads(report_path.read_text(encoding="utf-8"))
        rows = {row["id"]: row for row in report["rows"]}
        self.assertEqual(
            {key for key, row in rows.items()
             if isinstance(row.get("candidate"), dict)
             and any(has_commitment(value)
                     for segment in row["candidate"]["segments"]
                     for value in (segment["text"], segment["uncertainty"]) if value)},
            {"V25P02", "V25A02"},
        )
        for key in ("V25E02", "V25P02", "V25A02"):
            row = rows[key]
            self.assertEqual(
                validate_candidate(
                    deepcopy(row["candidate"]), row["evidence"], row["question"]),
                row["candidate"],
            )
        self.assertEqual(rows["V25P02"]["candidate_code"], "OUTPUT_SAFETY_INVALID")
        self.assertEqual(rows["V25A02"]["candidate_code"], "OUTPUT_SAFETY_INVALID")
        self.assertEqual(rows["V25E02"]["candidate_code"], "VALIDATION_INVALID")


if __name__ == "__main__":
    unittest.main()
