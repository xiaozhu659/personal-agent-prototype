from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

PROTOTYPE = Path(__file__).resolve().parents[1]
EXPERIMENT = PROTOTYPE / "实验" / "开源分身"
sys.path.insert(0, str(EXPERIMENT))

from real_profile_metadata_attribution import (
    LEGACY_VALIDATION_CODE_MISSING,
    attribute,
)


class RealProfileMetadataAttributionTests(unittest.TestCase):
    def test_attributes_only_whitelisted_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run_log = root / "runs.jsonl"
            ledger = root / "ledger.json"
            rows = [
                {
                    "event": "attempt",
                    "request_id": "a" * 32,
                    "answer": "PRIVATE ANSWER",
                    "candidate": "PRIVATE CANDIDATE",
                },
                {
                    "event": "condition_result",
                    "question_id": "P01",
                    "condition": "甲",
                    "request_id": "a" * 32,
                    "candidate_status": "valid",
                    "retrieved": [],
                    "result_status": "调用后回退",
                    "rendering_source": "本机规则或模板",
                    "reason_code": "MODEL_VALIDATION_FALLBACK",
                    "displayed": True,
                    "profile_text": "PRIVATE PROFILE",
                },
                {
                    "event": "condition_result",
                    "question_id": "P02",
                    "condition": "乙",
                    "request_id": "b" * 32,
                    "candidate_status": "invalid",
                    "retrieved": [{"id": "A-1", "status": "用户确认"}],
                    "result_status": "调用后回退",
                    "rendering_source": "本机规则或模板",
                    "reason_code": "MODEL_VALIDATION_FALLBACK",
                    "validation_code": "CANDIDATE_STRUCTURE_INVALID",
                    "displayed": True,
                },
            ]
            run_log.write_text(
                "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
                encoding="utf-8",
            )
            ledger.write_text(json.dumps({
                "calls": [
                    {
                        "request_id": "a" * 32,
                        "status": "settled",
                        "candidate_status": "valid",
                        "error_code": "",
                        "response_text": "PRIVATE RESPONSE",
                    },
                    {
                        "request_id": "c" * 32,
                        "status": "settled",
                        "candidate_status": "valid",
                        "error_code": "",
                    },
                ],
            }), encoding="utf-8")

            report = attribute(run_log, ledger)

        rendered = json.dumps(report, ensure_ascii=False)
        for private in (
            "PRIVATE ANSWER", "PRIVATE CANDIDATE", "PRIVATE PROFILE",
            "PRIVATE RESPONSE",
        ):
            self.assertNotIn(private, rendered)
        self.assertEqual(report["result_count"], 2)
        self.assertEqual(report["ledger_call_count"], 2)
        self.assertEqual(report["evidence_presence"], {
            "without_evidence": 1,
            "with_evidence": 1,
        })
        self.assertEqual(
            report["validation_code"][LEGACY_VALIDATION_CODE_MISSING], 1,
        )
        self.assertEqual(
            report["validation_code"]["CANDIDATE_STRUCTURE_INVALID"], 1,
        )
        self.assertTrue(report["legacy_validation_code_missing"])
        self.assertEqual(
            report["request_reconciliation"]["ledger_calls_without_result"], 1,
        )

    def test_new_log_with_complete_validation_codes_is_identified(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            run_log = Path(temp) / "runs.jsonl"
            run_log.write_text(json.dumps({
                "event": "condition_result",
                "question_id": "P01",
                "condition": "乙",
                "request_id": "d" * 32,
                "candidate_status": "valid",
                "retrieved": [{"id": "A-1", "status": "用户确认"}],
                "result_status": "模型通过",
                "rendering_source": "本机依据渲染",
                "reason_code": "MODEL_PASSED",
                "validation_code": "MODEL_PASSED",
                "displayed": True,
            }, ensure_ascii=False) + "\n", encoding="utf-8")

            report = attribute(run_log)

        self.assertFalse(report["legacy_validation_code_missing"])
        self.assertEqual(report["validation_code"], {"MODEL_PASSED": 1})


if __name__ == "__main__":
    unittest.main(verbosity=2)
