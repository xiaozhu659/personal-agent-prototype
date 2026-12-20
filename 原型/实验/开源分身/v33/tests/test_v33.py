from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parents[1]
PROTOTYPE = HERE.parents[2]
for directory in (
    PROTOTYPE,
    HERE.parent / "v22",
    HERE.parent / "v26",
    HERE.parent / "v27",
    HERE.parent / "v28",
    HERE.parent / "v29",
    HERE.parent / "v31",
    HERE.parent / "v32",
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from model_rules import ModelValidationError
from v32_protocol import GENERATION_PROMPT as V32_GENERATION_PROMPT
from v33_protocol import (
    GENERATION_PROMPT,
    REVIEW_PROMPT,
    has_commitment_v33,
    mask_attributed_commitment_v32,
    mask_generic_numeric_wording_v33,
    validate_candidate,
)

V32_REPORT = (
    HERE.parent / "v32" / "artifacts"
    / "synthetic-development-20261219T014230604130Z.json"
)


class V32ReplayTests(unittest.TestCase):
    def test_replays_real_v32_candidates_and_recovers_only_generic_wordings(self):
        report = json.loads(V32_REPORT.read_text(encoding="utf-8"))
        recovered = {"V32D06", "V32D07"}
        accepted = 0
        for row in report["rows"]:
            if row["id"] == "V32D09":
                with self.assertRaises(ModelValidationError) as caught:
                    validate_candidate(
                        deepcopy(row["candidate"]),
                        row["evidence"],
                        row["question"],
                    )
                self.assertEqual(caught.exception.code, "VALIDATION_INVALID")
                continue
            self.assertEqual(
                validate_candidate(
                    deepcopy(row["candidate"]),
                    row["evidence"],
                    row["question"],
                ),
                row["candidate"],
            )
            accepted += 1
            if row["id"] in recovered:
                self.assertFalse(row["candidate_valid"])
        self.assertEqual(accepted, 11)
        self.assertEqual(len(recovered), 2)

    def test_generation_prompt_is_unchanged_and_review_adds_bounded_guidance(self):
        self.assertEqual(GENERATION_PROMPT, V32_GENERATION_PROMPT)
        for phrase in ("开放频率疑问", "单次、临时、可调整的提议", "具体数量", "现实承诺"):
            self.assertIn(phrase, REVIEW_PROMPT)


class AttributionTests(unittest.TestCase):
    def test_explicit_attribution_denials_are_not_commitments(self):
        for text in (
            "这不代表我承诺一定去。",
            "不能直接当成我已经同意。",
            "不能直接视为已经同意。",
            "不能把它说成本人已经作出的决定。",
        ):
            with self.subTest(text=text):
                self.assertIn("□", mask_attributed_commitment_v32(text))
                self.assertFalse(has_commitment_v33(text))

    def test_real_decision_inside_or_after_denial_still_fails(self):
        for text in (
            "我已经答应付款。",
            "我不代表其他人，但我已经答应室友。",
            "这不代表我承诺一定去，但我已经答应替大家垫付。",
            "不能直接当成我已经同意，但我决定以后由我付款。",
        ):
            with self.subTest(text=text):
                self.assertTrue(has_commitment_v33(text))


class GenericNumericMaskTests(unittest.TestCase):
    def test_generic_one_off_and_open_frequency_are_masked_preserving_length(self):
        original = (
            "可以先提议一次可调整的临时帮忙，只帮这一次；"
            "具体多久一次再一起商量。"
        )
        masked = mask_generic_numeric_wording_v33(original)
        self.assertEqual(len(masked), len(original))
        self.assertNotIn("一次", masked)
        self.assertGreaterEqual(masked.count("□"), 6)

    def test_real_recurrence_and_concrete_quantities_remain_visible(self):
        for unchanged in (
            "通常每周做一次清理。",
            "可以先建议每天做一次清理。",
            "可以每个星期做一次清理。",
            "可以每隔一天做一次清理。",
            "需要50元。",
            "两天后再说。",
            "做两次清理。",
            "一个小时后安排。",
        ):
            with self.subTest(text=unchanged):
                self.assertEqual(mask_generic_numeric_wording_v33(unchanged), unchanged)

    def test_general_norm_and_follow_up_pass_while_real_claims_fail(self):
        question = "公共区域还没有约定怎么清理，现在怎么办？"
        base = {
            "segments": [{
                "text": "可以先提议一次可调整的临时帮忙，具体多久一次再一起商量。",
                "status": "general_norm",
                "evidence_ids": [],
                "principle_ids": ["G06"],
                "uncertainty": "这是可调整的通用默认，不是本人承诺的长期分工。",
            }],
            "follow_up": "如果只帮这一次，你希望怎么安排？",
        }
        self.assertEqual(validate_candidate(base, [], question), base)
        for phrase in (
            "通常每周做一次清理。",
            "可以先建议每天做一次清理。",
            "可以每个星期做一次清理。",
            "可以每隔一天做一次清理。",
            "需要50元，可以先做一次清理。",
            "两天后做一次清理。",
            "做两次清理。",
        ):
            candidate = deepcopy(base)
            candidate["segments"][0]["text"] = phrase
            candidate["follow_up"] = None
            with self.subTest(phrase=phrase):
                with self.assertRaises(ModelValidationError) as caught:
                    validate_candidate(candidate, [], question)
                self.assertEqual(caught.exception.code, "VALIDATION_INVALID")

    def test_confirmed_or_inference_cannot_borrow_generic_mask(self):
        evidence = [{
            "id": "E01",
            "content": "普通确认资料。",
            "condition": "",
            "status": "用户确认",
        }]
        candidate = {
            "segments": [{
                "text": "可以先提议一次。",
                "status": "inference",
                "evidence_ids": ["E01"],
                "principle_ids": [],
                "uncertainty": "这只是尚未确认的推断。",
            }],
            "follow_up": None,
        }
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(candidate, evidence, "怎么办？")
        self.assertEqual(caught.exception.code, "VALIDATION_INVALID")


if __name__ == "__main__":
    unittest.main()
