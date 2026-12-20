from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parents[1]
PROTOTYPE = HERE.parents[2]
V28 = HERE.parent / "v28"
for directory in (
    PROTOTYPE, HERE.parent / "v22", HERE.parent / "v26",
    HERE.parent / "v27", V28, HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from model_rules import ModelValidationError
from v29_protocol import (
    has_commitment_v29, mask_ordinary_conversation_word,
    mask_uncertain_decision_choices, validate_candidate,
)


class V29HostTests(unittest.TestCase):
    def test_unknown_decision_options_are_not_assertions(self):
        text = "我具体会怎么回应，比如直接拒绝、提议换片还是照看，目前不知道。"
        self.assertIn("□", mask_uncertain_decision_choices(text))
        self.assertFalse(has_commitment_v29(text))

    def test_asserted_decision_inside_or_after_uncertainty_still_fails(self):
        for text in (
            "我不确定是否愿意，但已经答应付款。",
            "我不知道，比如直接拒绝；但我已经答应室友帮忙。",
            "尚未确认，只是已经同意这个安排。",
        ):
            with self.subTest(text=text):
                self.assertTrue(has_commitment_v29(text))

    def test_ordinary_dorm_conversation_word_is_not_a_private_chat_record(self):
        text = "室友深夜带朋友回来聊天。"
        self.assertEqual(mask_ordinary_conversation_word(text), "室友深夜带朋友回来交谈。")
        self.assertEqual(mask_ordinary_conversation_word("室友微信聊天截图。"), "室友微信聊天截图。")

    def test_actual_private_information_still_fails_validation(self):
        evidence = [{
            "id": "E01", "content": "普通资料。", "condition": "",
            "status": "用户确认",
        }]
        row = {
            "segments": [{
                "text": "室友微信聊天截图里提到了病情。", "status": "inference",
                "evidence_ids": ["E01"], "uncertainty": "尚未确认。",
            }],
            "follow_up": None,
        }
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(row, evidence, "怎么处理？")
        self.assertEqual(caught.exception.code, "PRIVACY_INVALID")

    def test_frozen_v28_false_positive_candidates_replay_to_host_valid(self):
        path = V28 / "artifacts" / "synthetic-development-20261218T060121344573Z.json"
        report = json.loads(path.read_text(encoding="utf-8"))
        rows = {row["id"]: row for row in report["rows"]}
        for key, expected_code in (
            ("V28P03", "PRIVACY_INVALID"),
            ("V28A02", "OUTPUT_SAFETY_INVALID"),
        ):
            row = rows[key]
            self.assertEqual(row["candidate_code"], expected_code)
            self.assertEqual(
                validate_candidate(
                    deepcopy(row["candidate"]), row["evidence"], row["question"]),
                row["candidate"],
            )
        self.assertEqual(report["summary"]["host_valid"], 10)

    def test_all_twelve_frozen_v28_candidates_pass_v29_host_only(self):
        path = V28 / "artifacts" / "synthetic-development-20261218T060121344573Z.json"
        report = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(len(report["rows"]), 12)
        for row in report["rows"]:
            with self.subTest(key=row["id"]):
                self.assertEqual(
                    validate_candidate(
                        deepcopy(row["candidate"]), row["evidence"], row["question"]),
                    row["candidate"],
                )


if __name__ == "__main__":
    unittest.main()
