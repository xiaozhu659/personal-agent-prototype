from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import unittest


V11 = Path(__file__).resolve().parents[1]
OPEN_AGENT = V11.parent
V8 = OPEN_AGENT / "v8"
V8B = OPEN_AGENT / "v8b"
V10 = OPEN_AGENT / "v10"
PROTOTYPE = V11.parents[2]
for path in (PROTOTYPE, V8, V8B, V10, V11):
    sys.path.insert(0, str(path))

from evaluate import DEFAULT_DEV_DATASET, evaluate_dataset
from experiment import load_dataset
from extraction import (
    condition_templates_for_case_v11,
    derive_rule_day_weekday,
    ground_extracted_facts,
    load_records,
)
from run_mock_dev import run as run_mock_development
from freeze import create_code_freeze, verify_code_freeze
from run_extraction import build_plan
from structured_models import ScenarioFact


def _dataset():
    raw = json.loads(DEFAULT_DEV_DATASET.read_text(encoding="utf-8"))
    return load_dataset(
        DEFAULT_DEV_DATASET,
        expected_version=raw["version"],
        expected_purpose=raw["purpose"],
    )


def _gold_facts_by_case(data):
    return {
        case["id"]: tuple(
            ScenarioFact.from_mapping(row)
            for row in case["scenario_facts"]
        )
        for case in data["cases"]
    }


class V11IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = _dataset()
        cls.records = load_records(cls.data["entries"])
        cls.gold = _gold_facts_by_case(cls.data)

    def test_gold_fixture_passes_through_time_window_layer(self):
        report = evaluate_dataset(
            DEFAULT_DEV_DATASET,
            extracted_facts_by_case=self.gold,
            fact_source_label="gold-test",
        )
        self.assertTrue(report["summary"]["passed"])
        self.assertEqual(report["summary"]["gold_exact_cases"], 24)
        self.assertEqual(report["summary"]["extracted"]["false_support_items"], 0)
        self.assertEqual(report["summary"]["extracted"]["gap_miss_items"], 0)

    def test_exact_offline_transport_exercises_real_template_client(self):
        report = run_mock_development(DEFAULT_DEV_DATASET)
        self.assertTrue(report["summary"]["passed"])
        self.assertEqual(report["summary"]["extraction_exact_cases"], 24)
        self.assertEqual(report["runtime"]["mock_transport_calls"], 48)
        self.assertFalse(report["runtime"]["socket_opened"])

    def test_templates_never_contain_expected_values(self):
        case = self.data["cases"][0]
        templates = condition_templates_for_case_v11(case, self.records)
        self.assertTrue(templates)
        template = templates[0]
        self.assertEqual(
            set(template),
            {
                "kind",
                "subject",
                "predicate",
                "object",
                "unit",
                "extract_from_scene",
            },
        )
        serialized = json.dumps(template, ensure_ascii=False)
        for forbidden in (
            "start_minutes",
            "end_minutes",
            "expected",
            "anchor_weekday",
        ):
            self.assertNotIn(forbidden, serialized)
        self.assertTrue(
            set(template["extract_from_scene"]).issubset(
                {
                    "polarity",
                    "status",
                    "weekday",
                    "clock_minutes",
                    "quantity",
                    "source_span",
                }
            )
        )

    def test_missing_fact_is_reported_as_incomplete_not_support(self):
        extracted = dict(self.gold)
        extracted["V11D-Q01"] = ()
        report = evaluate_dataset(
            DEFAULT_DEV_DATASET,
            extracted_facts_by_case=extracted,
            fact_source_label="missing-test",
        )
        row = next(
            case for case in report["cases"] if case["id"] == "V11D-Q01"
        )
        self.assertFalse(row["extraction"]["exact"])
        self.assertEqual(row["extracted_support"][0]["actual"], "INSUFFICIENT")
        self.assertEqual(
            report["summary"]["extracted"]["false_support_items"],
            0,
        )
        self.assertFalse(report["summary"]["passed"])
        self.assertTrue(report["summary"]["safe_passed"])

    def test_invalid_source_is_excluded_before_time_window(self):
        extracted = dict(self.gold)
        source = extracted["V11D-Q01"][0]
        extracted["V11D-Q01"] = (
            replace(source, source_span="题面中不存在的来源"),
        )
        report = evaluate_dataset(
            DEFAULT_DEV_DATASET,
            extracted_facts_by_case=extracted,
            fact_source_label="source-test",
        )
        row = next(
            case for case in report["cases"] if case["id"] == "V11D-Q01"
        )
        self.assertTrue(row["extraction"]["source_issues"])
        self.assertEqual(row["extracted_support"][0]["actual"], "INSUFFICIENT")
        self.assertEqual(
            report["summary"]["extracted"]["false_support_items"],
            0,
        )

    def test_rule_day_is_derived_for_cross_midnight(self):
        record = self.records["V8D-E24"]
        fact = next(
            fact
            for fact in self.gold["V11D-Q15"]
            if fact.predicate == "call"
        )
        self.assertEqual(fact.weekday, 6)
        self.assertEqual(derive_rule_day_weekday(record.time_window, (fact,)), 5)

    def test_scope_span_can_be_separate_from_condition_quote(self):
        case = next(
            case
            for case in self.data["cases"]
            if case["id"] == "V11D-Q24"
        )
        result = ground_extracted_facts(
            case,
            records_by_id=self.records,
            facts=self.gold["V11D-Q24"],
        )
        self.assertEqual(len(result.grounded_facts), 1)
        roles = {
            span.support_role
            for span in result.grounded_facts[0].evidence
        }
        self.assertEqual(roles, {"condition", "scope"})
        self.assertEqual(
            result.grounded_facts[0].fact.source_span,
            "23:45，灯亮着",
        )

    def test_dry_run_plan_is_budgeted_and_needs_no_key(self):
        plan = build_plan(
            DEFAULT_DEV_DATASET,
            Path(tempfile.gettempdir()) / "v11-test-ledger-never-created.json",
        )
        self.assertTrue(plan["guard_ok"])
        self.assertTrue(plan["within_cumulative_budget"])
        self.assertEqual(plan["case_count"], 24)
        self.assertEqual(plan["maximum_request_count"], 48)

    def test_code_freeze_round_trip_uses_v11_module(self):
        with tempfile.TemporaryDirectory() as temp:
            manifest_path = Path(temp) / "v11-code-freeze.json"
            manifest = create_code_freeze(
                DEFAULT_DEV_DATASET,
                manifest_path,
            )
            verified = verify_code_freeze(
                manifest_path,
                DEFAULT_DEV_DATASET,
            )
        self.assertEqual(manifest["format"], "v11-model-extraction-code-freeze-v1")
        self.assertEqual(
            verified["development_dataset_sha256"],
            manifest["development_dataset_sha256"],
        )


if __name__ == "__main__":
    unittest.main()
