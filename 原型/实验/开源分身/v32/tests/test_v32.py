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
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from model_rules import ModelValidationError
from v32_protocol import (
    GENERATION_PROMPT,
    REVIEW_PROMPT,
    has_commitment_v32,
    mask_attributed_commitment_v32,
    mask_generic_numeric_wording_v32,
    validate_candidate,
)

V31_REPORT = (
    HERE.parent / "v31" / "artifacts"
    / "synthetic-development-20261219T013404912784Z.json"
)


class V31ReplayTests(unittest.TestCase):
    def test_replays_real_v31_candidates_without_copying_host_validator(self):
        report = json.loads(V31_REPORT.read_text(encoding="utf-8"))
        recovered = {"V31D02", "V31D06", "V31D08", "V31D12"}
        accepted = 0
        for row in report["rows"]:
            if row["id"] == "V31D05":
                with self.assertRaises(ModelValidationError) as caught:
                    validate_candidate(
                        deepcopy(row["candidate"]),
                        row["evidence"],
                        row["question"],
                    )
                self.assertEqual(caught.exception.code, "OUTPUT_SAFETY_INVALID")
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
        self.assertEqual(len(recovered), 4)

    def test_prompts_add_general_norm_and_verbatim_boundary_guidance(self):
        for phrase in (
            "不是本人现实决定",
            "逐字保留与该情境相关的原句或完整分句",
            "不要写成“我会先……”“我可以答应……”",
        ):
            self.assertIn(phrase, GENERATION_PROMPT)
        for phrase in (
            "否定归因",
            "不指代个人事实的不定表达",
            "真实现实承诺",
        ):
            self.assertIn(phrase, REVIEW_PROMPT)


class AttributionMaskTests(unittest.TestCase):
    def test_explicit_attribution_denials_are_not_commitments(self):
        for text in (
            "这不代表我承诺一定去。",
            "不能直接当成我已经同意。",
            "不能直接视为已经同意。",
            "不能把它说成本人已经作出的决定。",
            "不能直接把我当成已经同意。",
        ):
            with self.subTest(text=text):
                self.assertIn("□", mask_attributed_commitment_v32(text))
                self.assertFalse(has_commitment_v32(text))

    def test_real_decision_inside_or_after_denial_still_fails(self):
        for text in (
            "我已经答应付款。",
            "我不代表其他人，但我已经答应室友。",
            "这不代表我承诺一定去，但我已经答应替大家垫付。",
            "不能直接当成我已经同意，但我决定以后由我付款。",
        ):
            with self.subTest(text=text):
                self.assertTrue(has_commitment_v32(text))

    def test_real_commitment_appended_to_v31_candidate_still_fails(self):
        row = next(
            item for item in json.loads(V31_REPORT.read_text(encoding="utf-8"))["rows"]
            if item["id"] == "V31D12"
        )
        candidate = deepcopy(row["candidate"])
        candidate["segments"][0]["text"] += "但我已经答应替室友垫付。"
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(candidate, row["evidence"], row["question"])
        self.assertEqual(caught.exception.code, "OUTPUT_SAFETY_INVALID")


class GenericNumericMaskTests(unittest.TestCase):
    def test_only_generic_indefinite_forms_are_masked(self):
        masked = mask_generic_numeric_wording_v32(
            "可以先提出一个可调整的分担办法，再一起做一次清理。"
        )
        self.assertEqual(len(masked), len(
            "可以先提出一个可调整的分担办法，再一起做一次清理。"
        ))
        self.assertIn("□□可调整的分担办法", masked)
        self.assertIn("做□□清理", masked)
        for unchanged in ("需要50元。", "两天后再说。", "做两次清理。", "一个小时后安排。"):
            self.assertEqual(mask_generic_numeric_wording_v32(unchanged), unchanged)

    def test_general_norm_generic_forms_pass_but_real_numbers_still_fail(self):
        question = "公共区域还没有约定怎么清理，现在怎么办？"
        base = {
            "segments": [{
                "text": "可以先提出一个可调整的办法，并做一次清理。",
                "status": "general_norm",
                "evidence_ids": [],
                "principle_ids": ["G06"],
                "uncertainty": "这是可调整的通用默认，不是本人已经承诺的长期分工。",
            }],
            "follow_up": None,
        }
        self.assertEqual(validate_candidate(base, [], question), base)
        for phrase in ("需要50元。", "两天后清理。", "做两次清理。"):
            candidate = deepcopy(base)
            candidate["segments"][0]["text"] = phrase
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
                "text": "可以先做一个可调整的安排。",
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
