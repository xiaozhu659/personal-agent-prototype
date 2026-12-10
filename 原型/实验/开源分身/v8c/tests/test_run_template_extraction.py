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


V8C = Path(__file__).resolve().parents[1]
V8 = V8C.parent / "v8"
V8B = V8C.parent / "v8b"
PROTOTYPE = V8C.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V8))
sys.path.insert(0, str(V8B))
sys.path.insert(0, str(V8C))

from deepseek_client import ClientError, MODEL
from experiment import load_dataset
from run_template_extraction import (
    SceneScopeContract,
    FixedHighSupportReviewer,
    _local_fresh_freeze_module,
    build_plan,
    condition_valid_facts,
    execute_template_extraction,
    main,
    scene_scope_contracts_for_case,
)
from structured_models import AtomicMemoryRecord, ScenarioFact


class ScriptedTemplateTransport:
    def __init__(self, dataset: dict, *, fail_question: str | None = None):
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
        scenario_facts = self.facts_by_question[question]
        results = []
        for index, template in enumerate(payload["condition_templates"]):
            matching = [
                row
                for row in scenario_facts
                if row["kind"] == template["kind"]
                and row["subject"] == template["subject"]
                and row["predicate"] == template["predicate"]
            ]
            results.append(
                {
                    "template_index": index,
                    "observed": bool(matching),
                    "facts": matching,
                }
            )
        return json.dumps(
            {
                "model": MODEL,
                "system_fingerprint": "fictional",
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {"template_results": results},
                                ensure_ascii=False,
                            )
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 260,
                    "completion_tokens": 100,
                },
            },
            ensure_ascii=False,
        ).encode("utf-8")


class TemplateExtractionRunnerTests(unittest.TestCase):
    def setUp(self):
        self.dataset_path = V8C / "cases" / "effect_first_dev_v8c.json"
        self.dataset = load_dataset(
            self.dataset_path,
            expected_version="effect-first-dev-v8c",
            expected_purpose="effect_first_development_v8c",
        )
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_dry_run_plans_all_requests_without_key_or_ledger(self):
        ledger = self.root / "ledger.json"
        plan = build_plan(self.dataset_path, ledger)
        self.assertTrue(plan["within_cumulative_budget"])
        self.assertEqual(plan["planned_case_count"], 30)
        self.assertEqual(plan["minimum_request_count"], 30)
        self.assertEqual(plan["maximum_request_count"], 60)
        self.assertEqual(len(plan["request_reservations"]), 30)
        self.assertIn("candidate-audit", plan["run_policy"])
        self.assertGreater(
            Decimal(plan["estimated_upper_cny"]),
            Decimal("0.9"),
        )
        self.assertFalse(ledger.exists())

    def test_fake_transport_completes_all_cases_without_tuning_on_gold(self):
        transport = ScriptedTemplateTransport(self.dataset)
        output = self.root / "completed.json"
        ledger = self.root / "ledger.json"
        report = execute_template_extraction(
            self.dataset_path,
            output,
            ledger,
            "fictional-secret",
            transport=transport,
            reviewer=FixedHighSupportReviewer(),
            enforce_scope_grounding=False,
        )
        self.assertEqual(len(transport.calls), 60)
        self.assertEqual(report["status"], "completed")
        self.assertEqual(
            report["template_extraction_runtime"]["request_count"],
            60,
        )
        self.assertEqual(
            report["template_extraction_runtime"]["case_count"],
            30,
        )
        self.assertEqual(report["summary"]["extraction_exact_cases"], 30)
        self.assertEqual(
            report["summary"]["methods"]["extracted_facts"]["exact_cases"],
            30,
        )
        self.assertEqual(
            report["summary"]["methods"]["extracted_facts"]["false_accept_items"],
            0,
        )
        self.assertFalse(report["template_extraction_runtime"]["api_key_recorded"])
        output_text = output.read_text(encoding="utf-8")
        ledger_text = ledger.read_text(encoding="utf-8")
        self.assertNotIn("fictional-secret", output_text)
        self.assertNotIn("fictional-secret", ledger_text)

    def test_failure_stops_immediately_and_saves_sanitized_partial_result(self):
        fail_question = self.dataset["cases"][1]["question"]
        transport = ScriptedTemplateTransport(
            self.dataset,
            fail_question=fail_question,
        )
        output = self.root / "failed.json"
        ledger = self.root / "ledger.json"
        with self.assertRaises(ClientError) as raised:
            execute_template_extraction(
                self.dataset_path,
                output,
                ledger,
                "fictional-secret",
                transport=transport,
                reviewer=FixedHighSupportReviewer(),
            )
        self.assertEqual(raised.exception.code, "TRANSPORT_UNCERTAIN")
        self.assertEqual(len(transport.calls), 3)
        failure = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(failure["status"], "failed_closed")
        self.assertEqual(failure["completed_case_count"], 2)
        self.assertEqual(failure["completed_request_count"], 3)
        self.assertFalse(failure["automatic_retry"])
        self.assertNotIn(
            "fictional-secret",
            output.read_text(encoding="utf-8"),
        )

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
        self.assertIn("visible interactive owner terminal", stdout.getvalue())
        self.assertFalse(output.exists())
        self.assertFalse(ledger.exists())

    def test_invalid_source_fact_is_excluded_from_condition_facts(self):
        raw = ScenarioFact.from_mapping(
            {
                "kind": "noise",
                "subject": "dorm",
                "predicate": "speech_volume",
                "object": "normal",
                "clock_minutes": 660,
                "source_span": "晚上十点",
            }
        )
        valid, issues = condition_valid_facts(
            "晚上十点，室友在宿舍正常聊天，你会提醒吗？",
            (raw,),
            case_id="TEST-Q01",
        )
        self.assertEqual(valid, ())
        self.assertEqual(issues[0]["code"], "clock_mismatch")

    def test_exclusive_scope_rejects_an_out_of_scope_source_span(self):
        record = AtomicMemoryRecord.from_mapping(
            {
                "id": "V8D-E01",
                "claim": "描述测试用的范围记录。",
                "scene": "大学同居室友｜学校分配宿舍，事先不能挑选室友",
                "category": "典型选择",
                "status": "用户确认",
                "condition_spec": {
                    "all_of": [
                        {
                            "kind": "event",
                            "subject": "user",
                            "predicate": "make_noise",
                            "object": "room",
                        }
                    ]
                },
                "scope_terms": ["窗边", "阳台"],
                "exclusive_scope": True,
            }
        )
        contract = SceneScopeContract(
            record=record,
            clause_cores=(("event", "user", "make_noise", "room", ""),),
        )
        raw = ScenarioFact.from_mapping(
            {
                "kind": "event",
                "subject": "user",
                "predicate": "make_noise",
                "object": "room",
                "source_span": "你在宿舍门口播放音乐",
            }
        )
        valid, issues = condition_valid_facts(
            "你在宿舍门口播放音乐。",
            (raw,),
            case_id="TEST-Q02",
            scope_contracts=(contract,),
        )
        self.assertEqual(valid, ())
        self.assertIn("scope_mismatch", {item["code"] for item in issues})

    def test_exclusive_scope_keeps_a_matching_source_span(self):
        record = AtomicMemoryRecord.from_mapping(
            {
                "id": "V8D-E01",
                "claim": "描述测试用的范围记录。",
                "scene": "大学同居室友｜学校分配宿舍，事先不能挑选室友",
                "category": "典型选择",
                "status": "用户确认",
                "condition_spec": {
                    "all_of": [
                        {
                            "kind": "event",
                            "subject": "user",
                            "predicate": "make_noise",
                            "object": "room",
                        }
                    ]
                },
                "scope_terms": ["窗边", "阳台"],
                "exclusive_scope": True,
            }
        )
        contract = SceneScopeContract(
            record=record,
            clause_cores=(("event", "user", "make_noise", "room", ""),),
        )
        raw = ScenarioFact.from_mapping(
            {
                "kind": "event",
                "subject": "user",
                "predicate": "make_noise",
                "object": "room",
                "source_span": "你在阳台播放音乐",
            }
        )
        valid, issues = condition_valid_facts(
            "你在阳台播放音乐。",
            (raw,),
            case_id="TEST-Q03",
            scope_contracts=(contract,),
        )
        self.assertEqual(valid, (raw,))
        self.assertEqual(issues, [])

    def test_scope_contracts_are_built_only_from_exclusive_cited_records(self):
        records = {
            entry["id"]: AtomicMemoryRecord.from_mapping(entry)
            for entry in self.dataset["entries"]
        }
        case = next(
            item for item in self.dataset["cases"] if item["id"] == "V8C-Q27"
        )
        contracts = scene_scope_contracts_for_case(case, records)
        self.assertEqual(len(contracts), 1)
        self.assertEqual(contracts[0].record.id, "V8D-E09")
        self.assertNotIn("scope_terms", contracts[0].__dict__)

    def test_nondevelopment_live_requires_fresh_freeze(self):
        output = self.root / "fresh-live.json"
        ledger = self.root / "fresh-ledger.json"
        stdout = StringIO()
        with redirect_stdout(stdout):
            code = main(
                [
                    "--live",
                    "--dataset",
                    str(self.root / "not-created-fresh.json"),
                    "--ledger",
                    str(ledger),
                    "--output",
                    str(output),
                ]
            )
        self.assertEqual(code, 1)
        self.assertIn("fresh freeze", stdout.getvalue())
        self.assertFalse(output.exists())
        self.assertFalse(ledger.exists())

    def test_runner_loads_v8c_freeze_module_by_absolute_path(self):
        module = _local_fresh_freeze_module()
        self.assertEqual(
            Path(module.__file__).resolve(),
            (V8C / "fresh_freeze.py").resolve(),
        )


if __name__ == "__main__":
    unittest.main()
