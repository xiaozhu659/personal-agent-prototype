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
    HERE.parent / "v25",
    HERE.parent / "v26",
    HERE.parent / "v27",
    HERE.parent / "v28",
    HERE.parent / "v29",
    HERE.parent / "v30",
    HERE.parent / "v31",
    HERE.parent / "v32",
    HERE.parent / "v33",
    HERE.parent / "v34",
    HERE.parent / "v35",
    HERE.parent / "v36",
    HERE.parent / "v37",
    HERE.parent / "v38",
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from deepseek_client import ClientError
from v38_cases import context_payload, development_cases
import v38_protocol
from v39_freeze import freeze_record, verify_freeze
from v39_naturalness import (
    aggregate_diagnostics,
    diagnose_candidate,
    saved_cohort_report,
)
from v39_protocol import (
    ANSWER_ORGANIZATION_GUIDANCE,
    GENERATION_PROMPT,
    V38_GENERATION_PROMPT,
    validate_candidate,
)


class PromptTests(unittest.TestCase):
    def test_prompt_preserves_v38_prefix_and_safety(self):
        self.assertTrue(GENERATION_PROMPT.startswith(V38_GENERATION_PROMPT))
        for phrase in (
            "不能输出 commitment",
            "不能把个人依据和通用原则混在同一条声明里",
            "所有 id 必须来自本次输入且不可重复",
            "不要为了缩短回答而删掉范围、例外、私人边界、事实依据或必要追问",
        ):
            self.assertIn(phrase, GENERATION_PROMPT)

    def test_prompt_adds_the_audited_organization_rules(self):
        for phrase in (
            "先给最直接的核心判断",
            "quote 与 quantity 是事实锚点，不计入解释性声明篇幅",
            "解释性声明通常不超过两段",
            "general_norm_text 最多一段",
            "没有另外的必要边界",
            "不再另写同义 unknown_text；不同缺口仍可分别保留",
            "不逐声明重复",
        ):
            self.assertIn(phrase, ANSWER_ORGANIZATION_GUIDANCE)

    def test_acceptance_boundary_is_still_v38(self):
        self.assertIs(validate_candidate, v38_protocol.validate_candidate)


class DiagnosticTests(unittest.TestCase):
    def _context(self, case_id):
        case = next(row for row in development_cases() if row["id"] == case_id)
        return context_payload(case)

    def test_fact_anchors_do_not_count_as_explanatory_claims(self):
        context = self._context("V38D01")
        raw = {
            "claims": [
                {
                    "type": "quantity", "fact_id": "V38D01F1", "value": 7,
                    "unit": "minute", "mode": "remaining",
                },
                {
                    "type": "general_norm_text",
                    "text": "应先处理眼前更紧迫的责任，再决定是否代取物品。",
                    "status": "general_norm",
                    "evidence_ids": [],
                    "principle_ids": ["G02"],
                    "uncertainty": "这只是可纠正的通用默认，不是本人已确认的安排。",
                },
            ],
            "follow_up": None,
        }
        before = deepcopy(raw)
        result = diagnose_candidate(raw, context)
        self.assertEqual(raw, before)
        self.assertEqual(result["total_claims"], 2)
        self.assertEqual(result["fact_anchor_claims"], 1)
        self.assertEqual(result["explanatory_claims"], 1)
        self.assertEqual(result["attention_codes"], [])
        self.assertFalse(result["candidate_mutated"])

    def test_repeated_general_norm_and_proposal_are_flagged_not_deleted(self):
        context = self._context("V38D05")
        raw = {
            "claims": [
                {
                    "type": "general_norm_text",
                    "text": "可以先提出一次可调整的共同清理，再询问本人意愿。",
                    "status": "general_norm",
                    "evidence_ids": [],
                    "principle_ids": ["G06"],
                    "uncertainty": "这只是可纠正的通用默认，不是本人已确认的安排。",
                },
                {
                    "type": "proposal",
                    "action": "和室友一起清洁公共接水盘",
                    "principle_ids": ["G06"],
                },
            ],
            "follow_up": None,
        }
        before = deepcopy(raw)
        accepted = validate_candidate(raw, context)
        result = diagnose_candidate(accepted, context)
        self.assertEqual(accepted, before)
        self.assertIn("REPEATED_PRINCIPLE", result["attention_codes"])
        self.assertIn(
            "GENERAL_NORM_AND_PROPOSAL_SHARE_PRINCIPLE",
            result["attention_codes"],
        )
        self.assertEqual(result["general_and_proposal_principle_overlap"], ["G06"])
        self.assertTrue(result["candidate_mutated"] is False)

    def test_saved_cohort_reproduces_the_audit_baseline(self):
        report = saved_cohort_report()
        aggregate = report["aggregate"]
        self.assertEqual(report["network_requests"], 0)
        self.assertEqual(aggregate["candidates"], 14)
        self.assertEqual(
            aggregate["rendered_chars"],
            {"min": 37, "median": 271.0, "mean": 236.6, "max": 409},
        )
        self.assertEqual(aggregate["over_300_chars"], 6)
        self.assertEqual(aggregate["multiple_general_norms"], 5)
        self.assertEqual(aggregate["any_repeated_principle_id"], 9)
        self.assertEqual(aggregate["mutations_applied"], 0)

    def test_empty_aggregate_fails_closed(self):
        with self.assertRaises(ValueError):
            aggregate_diagnostics([])


class FreezeTests(unittest.TestCase):
    def test_freeze_is_deterministic_and_tamper_evident(self):
        record = freeze_record("2026-12-21T00:00:00Z")
        self.assertEqual(verify_freeze(record), record)
        self.assertEqual(record["format"], "v39-answer-organization-freeze-v1")
        self.assertFalse(record["real_authorization_granted"])
        self.assertEqual(record["real_model_calls"], 0)
        self.assertTrue(record["prompt_preserves_v38_as_prefix"])
        self.assertEqual(record["v38_regression_gate"], {"passed": 21, "total": 21})
        tampered = deepcopy(record)
        tampered["generation_prompt_sha256"] = "0" * 64
        with self.assertRaises(ClientError) as caught:
            verify_freeze(tampered)
        self.assertEqual(caught.exception.code, "FREEZE_MISMATCH")


if __name__ == "__main__":
    unittest.main()
