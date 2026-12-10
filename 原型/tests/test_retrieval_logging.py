from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import core
import run_stage_c
from core import (
    LOCAL_TAKEOVER, MODEL_FALLBACK, MODEL_NOT_RUN, Answer, ModelOutcome,
    answer_stage_c_pair,
)
from model_rules import ModelValidationError


class _Store:
    def __init__(self, *, can_call: bool) -> None:
        self._can_call = can_call

    def list_entries(self):
        return []

    def can_call(self, point: int) -> bool:
        return point == 4 and self._can_call


class _Adapter:
    def __init__(self) -> None:
        self.last_metadata = {}

    def call(self, _point: int, _payload: dict) -> dict:
        return {}


class RetrievalLoggingTests(unittest.TestCase):
    question = "遇到需要共同决定的事项时，通常怎么商量？"

    @staticmethod
    def stores(*, can_call: bool) -> dict[str, _Store]:
        return {
            "甲": _Store(can_call=can_call),
            "乙": _Store(can_call=can_call),
        }

    def test_outcome_code_accepts_retrieval_codes_and_rejects_bad_format(self) -> None:
        outcome = ModelOutcome(
            MODEL_NOT_RUN, "外部点未授权", "RETRIEVAL_ALL_BELOW_ACCEPT",
        )

        self.assertEqual(outcome.code, "RETRIEVAL_ALL_BELOW_ACCEPT")
        with self.assertRaisesRegex(ValueError, "诊断码无效"):
            ModelOutcome(MODEL_NOT_RUN, "外部点未授权", "retrieval_lowercase")

    def test_empty_retrieval_code_reaches_validation_log_channel(self) -> None:
        results = answer_stage_c_pair(
            self.stores(can_call=False), self.question, _Adapter(),
        )

        for answer, _metadata in results.values():
            self.assertEqual(answer.outcome.status, MODEL_NOT_RUN)
            self.assertEqual(answer.outcome.code, "RETRIEVAL_NO_ELIGIBLE")
            logged = run_stage_c._metadata(
                answer, {}, "SYN-01", "乙", "R", {"甲": "K", "乙": "R"},
            )
            self.assertEqual(logged["validation_code"], "RETRIEVAL_NO_ELIGIBLE")

    def test_post_call_fallback_keeps_validation_code_over_retrieval_code(self) -> None:
        adapter = _Adapter()
        with patch.object(
            core,
            "validate_natural_response",
            side_effect=ModelValidationError(
                "虚构候选校验失败", code="CANDIDATE_STRUCTURE_INVALID",
            ),
        ):
            results = answer_stage_c_pair(
                self.stores(can_call=True), self.question, adapter,
            )

        for answer, _metadata in results.values():
            self.assertEqual(answer.outcome.status, MODEL_FALLBACK)
            self.assertEqual(answer.outcome.code, "CANDIDATE_STRUCTURE_INVALID")
            logged = run_stage_c._metadata(
                answer, {}, "SYN-01", "甲", "K", {"甲": "K", "乙": "R"},
            )
            self.assertEqual(
                logged["validation_code"], "CANDIDATE_STRUCTURE_INVALID",
            )

    def test_retrieval_code_never_overwrites_an_existing_outcome_code(self) -> None:
        outcome = ModelOutcome(
            LOCAL_TAKEOVER, "本机接管", "CANDIDATE_STRUCTURE_INVALID",
        )
        decorated = core._with_retrieval_code(
            outcome,
            {
                "has_retrieval_results": False,
                "retrieval_code": "RETRIEVAL_GATE_BLOCKED",
            },
        )
        unchanged = core._with_retrieval_code(
            ModelOutcome(MODEL_FALLBACK, "调用后回退"),
            {
                "has_retrieval_results": True,
                "retrieval_code": "RETRIEVAL_ACCEPTED",
            },
        )

        self.assertEqual(decorated.code, "CANDIDATE_STRUCTURE_INVALID")
        self.assertEqual(unchanged.code, "")


if __name__ == "__main__":
    unittest.main()
