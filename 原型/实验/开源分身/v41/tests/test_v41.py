from copy import deepcopy
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parents[1]
PROTOTYPE = HERE.parents[2]
for directory in (
    PROTOTYPE,
    HERE.parent / "v38",
    HERE.parent / "v40",
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from deepseek_client import ClientError
from model_rules import ModelValidationError
from v38_cases import context_payload, development_cases
import v40_protocol
from v40_fixtures import fixtures
from v41_freeze import freeze_record, load_freeze, verify_freeze
from v41_protocol import (
    GENERATION_PROMPT,
    SCHEMA_CLARIFICATION,
    V40_GENERATION_PROMPT,
    answer_trace,
    render_candidate,
    render_validated,
    validate_candidate,
)


CASES = {row["id"]: row for row in development_cases()}


def context(case_id):
    return context_payload(CASES[case_id])


class PromptTests(unittest.TestCase):
    def test_prompt_preserves_v40_prefix_and_adds_only_explicit_clarification(self):
        self.assertTrue(GENERATION_PROMPT.startswith(V40_GENERATION_PROMPT))
        self.assertEqual(
            GENERATION_PROMPT,
            V40_GENERATION_PROMPT + "\n\n" + SCHEMA_CLARIFICATION,
        )
        for phrase in (
            "mode 只能精确写 remaining 或 after",
            "mode 不是 facts.role",
            "duration_before_event",
            "不得自行新增任何数量、时长、金额、日期、次数或固定频率",
            "“一次”“一次性”“两次”“每天”“每周”“每月”",
            "想问缺口时可以使用“多少”“是否”",
            "改为“可调整的帮忙”“范围较小的帮忙”",
            "action 自身仍不得写“一次”“一次性”或固定频率",
        ):
            self.assertIn(phrase, SCHEMA_CLARIFICATION)

    def test_prompt_clarifies_both_host_quantity_modes(self):
        self.assertIn("remaining 表示距离所引事件还剩这段时间", GENERATION_PROMPT)
        self.assertIn("after 表示该事件将在这段时间后开始", GENERATION_PROMPT)


class HostBoundaryTests(unittest.TestCase):
    def test_all_four_host_entrypoints_are_still_v40(self):
        self.assertIs(validate_candidate, v40_protocol.validate_candidate)
        self.assertIs(render_candidate, v40_protocol.render_candidate)
        self.assertIs(render_validated, v40_protocol.render_validated)
        self.assertIs(answer_trace, v40_protocol.answer_trace)

    def test_all_three_v40_fixtures_keep_the_same_trace(self):
        for case_id, raw in fixtures().items():
            with self.subTest(case_id=case_id):
                ctx = context(case_id)
                self.assertEqual(
                    answer_trace(raw, ctx),
                    v40_protocol.answer_trace(raw, ctx),
                )

    def test_real_d04_failure_shape_still_fails_closed(self):
        raw = fixtures()["V38D04"]
        raw["direct"]["checks"].append(
            "能否改为一次性、可调整的帮忙或提出替代办法"
        )
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(raw, context("V38D04"))
        self.assertEqual(caught.exception.code, "VALIDATION_INVALID")

    def test_real_d07_failure_shape_still_fails_closed(self):
        raw = fixtures()["V38D07"]
        raw["anchors"][1]["mode"] = "duration_before_event"
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(raw, context("V38D07"))
        self.assertEqual(caught.exception.code, "QUANTITY_INVALID")

    def test_both_documented_quantity_modes_remain_valid(self):
        for mode in ("remaining", "after"):
            with self.subTest(mode=mode):
                raw = fixtures()["V38D07"]
                raw["anchors"][1]["mode"] = mode
                trace = answer_trace(raw, context("V38D07"))
                self.assertEqual(trace["fact_anchors"], 2)
                self.assertEqual(trace["automatic_host_mutations"], 0)

    def test_d05_direct_proposal_and_43_character_shape_stay_unchanged(self):
        raw = fixtures()["V38D05"]
        raw["direct"]["action"] = "和室友商量一起清理接水盘茶渍并定个可调整的分工"
        rendered = render_candidate(raw, context("V38D05"))
        self.assertEqual(
            rendered,
            "可以先提议和室友商量一起清理接水盘茶渍并定个可调整的分工一次，"
            "之后再根据本人意愿调整。",
        )
        self.assertEqual(len(rendered), 43)


class FreezeTests(unittest.TestCase):
    def test_freeze_is_deterministic_tamper_evident_and_prompt_only(self):
        record = freeze_record("2026-12-21T00:00:00Z")
        self.assertEqual(verify_freeze(record), record)
        self.assertEqual(record["format"], "v41-schema-clarification-freeze-v1")
        self.assertTrue(record["prompt_preserves_v40_as_prefix"])
        self.assertEqual(record["host_validation_source"], "v40_protocol_unchanged")
        self.assertFalse(record["real_authorization_granted"])
        self.assertEqual(record["real_model_calls"], 0)
        self.assertEqual(record["network_requests"], 0)
        self.assertEqual(
            record["control_summary"]["valid_v40_fixtures"],
            {"V38D04": "OK", "V38D05": "OK", "V38D07": "OK"},
        )
        self.assertEqual(
            record["control_summary"]["d04_unsupported_once_phrase"],
            "VALIDATION_INVALID",
        )
        self.assertEqual(
            record["control_summary"]["d07_unregistered_mode"],
            "QUANTITY_INVALID",
        )
        tampered = deepcopy(record)
        tampered["generation_prompt_sha256"] = "0" * 64
        with self.assertRaises(ClientError) as caught:
            verify_freeze(tampered)
        self.assertEqual(caught.exception.code, "FREEZE_MISMATCH")

    def test_checked_in_freeze_matches_current_sources(self):
        record = verify_freeze(load_freeze())
        self.assertEqual(
            record,
            freeze_record(record["frozen_at"]),
        )


if __name__ == "__main__":
    unittest.main()
