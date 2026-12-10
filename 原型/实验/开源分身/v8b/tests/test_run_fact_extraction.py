from __future__ import annotations

from contextlib import redirect_stdout
from decimal import Decimal
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock


V8B = Path(__file__).resolve().parents[1]
V8 = V8B.parent / "v8"
PROTOTYPE = V8B.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V8))
sys.path.insert(0, str(V8B))

from deepseek_client import BUDGET_CNY, ClientError, MODEL
from experiment import load_dataset
from run_fact_extraction import (
    FixedHighSupportReviewer,
    build_plan,
    execute_fact_extraction,
    main,
)


class ScriptedFactTransport:
    def __init__(
        self,
        dataset: dict,
        *,
        fail_question: str | None = None,
    ):
        self.facts_by_question = {
            case["question"]: case["scenario_facts"]
            for case in dataset["cases"]
        }
        self.fail_question = fail_question
        self.calls = []

    def post(self, url, body, headers, timeout):
        self.calls.append(
            {
                "url": url,
                "body": body,
                "headers": headers,
                "timeout": timeout,
            }
        )
        request = json.loads(body)
        payload = json.loads(request["messages"][1]["content"])
        question = payload["scene"]
        if question == self.fail_question:
            raise TimeoutError("fictional timeout")
        facts = self.facts_by_question[question]
        return json.dumps(
            {
                "model": MODEL,
                "system_fingerprint": "fictional",
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {"facts": facts},
                                ensure_ascii=False,
                            )
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 160,
                    "completion_tokens": 40,
                },
            },
            ensure_ascii=False,
        ).encode("utf-8")


class FactExtractionRunnerTests(unittest.TestCase):
    def setUp(self):
        self.dataset_path = V8B / "cases" / "effect_first_dev_v8b.json"
        self.dataset = load_dataset(
            self.dataset_path,
            expected_version="effect-first-dev-v8b",
            expected_purpose="effect_first_development_v8b",
        )
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_dry_run_plans_all_requests_without_key_or_ledger(self):
        ledger = self.root / "ledger.json"
        plan = build_plan(self.dataset_path, ledger)
        self.assertTrue(plan["within_cumulative_budget"])
        self.assertEqual(plan["request_count"], 30)
        self.assertEqual(len(plan["request_reservations"]), 30)
        self.assertLessEqual(
            Decimal(plan["estimated_upper_cny"]),
            BUDGET_CNY,
        )
        self.assertFalse(ledger.exists())
        self.assertIn("留存期限", plan["data_processing_warning"])

    def test_fake_transport_full_run_outputs_all_sanitized_results(self):
        transport = ScriptedFactTransport(self.dataset)
        output = self.root / "completed.json"
        ledger = self.root / "ledger.json"
        report = execute_fact_extraction(
            self.dataset_path,
            output,
            ledger,
            "fictional-secret",
            transport=transport,
            reviewer=FixedHighSupportReviewer(),
        )
        self.assertEqual(len(transport.calls), 30)
        self.assertEqual(report["status"], "completed")
        self.assertLess(report["summary"]["extraction_exact_cases"], 30)
        self.assertEqual(
            report["summary"]["methods"]["extracted_facts"]["exact_cases"],
            30,
        )
        self.assertEqual(report["runtime"]["model_api_requests"], 30)
        self.assertEqual(report["fact_extraction_runtime"]["request_count"], 30)
        self.assertEqual(len(report["extracted_facts"]), 30)
        output_text = output.read_text(encoding="utf-8")
        ledger_text = ledger.read_text(encoding="utf-8")
        self.assertNotIn("fictional-secret", output_text)
        self.assertNotIn("fictional-secret", ledger_text)
        self.assertFalse(report["fact_extraction_runtime"]["api_key_recorded"])

    def test_failure_stops_immediately_and_saves_sanitized_partial_result(self):
        fail_question = self.dataset["cases"][1]["question"]
        transport = ScriptedFactTransport(
            self.dataset,
            fail_question=fail_question,
        )
        output = self.root / "failed.json"
        ledger = self.root / "ledger.json"
        with self.assertRaises(ClientError) as raised:
            execute_fact_extraction(
                self.dataset_path,
                output,
                ledger,
                "fictional-secret",
                transport=transport,
                reviewer=FixedHighSupportReviewer(),
            )
        self.assertEqual(raised.exception.code, "TRANSPORT_UNCERTAIN")
        self.assertEqual(len(transport.calls), 2)
        failure = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(failure["status"], "failed_closed")
        self.assertEqual(failure["completed_request_count"], 2)
        self.assertFalse(failure["automatic_retry"])
        self.assertNotIn(
            "fictional-secret",
            output.read_text(encoding="utf-8"),
        )
        state = json.loads(ledger.read_text(encoding="utf-8"))
        self.assertTrue(state["blocked"])

    def test_live_mode_rejects_noninteractive_terminal_before_key(self):
        output = self.root / "live.json"
        ledger = self.root / "ledger.json"
        stdout = StringIO()
        with (
            mock.patch("sys.stdin.isatty", return_value=False),
            redirect_stdout(stdout),
        ):
            code = main(
                [
                    "--live",
                    "--dataset",
                    str(self.dataset_path),
                    "--ledger",
                    str(ledger),
                    "--output",
                    str(output),
                ]
            )
        self.assertEqual(code, 1)
        self.assertIn("必须在负责人可见的本机交互终端运行", stdout.getvalue())
        self.assertFalse(output.exists())
        self.assertFalse(ledger.exists())

    def test_nondevelopment_live_requires_verified_freeze(self):
        output = self.root / "fresh-live.json"
        ledger = self.root / "fresh-ledger.json"
        stdout = StringIO()
        with redirect_stdout(stdout):
            code = main(
                [
                    "--live",
                    "--dataset",
                    str(V8B / "cases" / "effect_first_fresh_v8b_once.json"),
                    "--ledger",
                    str(ledger),
                    "--output",
                    str(output),
                ]
            )
        self.assertEqual(code, 1)
        self.assertIn("freeze manifest", stdout.getvalue())
        self.assertFalse(output.exists())
        self.assertFalse(ledger.exists())


if __name__ == "__main__":
    unittest.main()
