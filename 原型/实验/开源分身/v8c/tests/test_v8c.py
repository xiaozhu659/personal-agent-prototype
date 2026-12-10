from __future__ import annotations

from pathlib import Path
import sys
import unittest


V8C = Path(__file__).resolve().parents[1]
V8 = V8C.parent / "v8"
V8B = V8C.parent / "v8b"
PROTOTYPE = V8C.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V8))
sys.path.insert(0, str(V8B))
sys.path.insert(0, str(V8C))

from ablation import condition_templates_for_case, run_ablation
from dataset_guard import audit_dataset
from experiment import load_dataset
from run_template_extraction import COMPARISON_PATHS, FixedHighSupportReviewer
from structured_models import ScenarioFact, load_atomic_records


class V8CDevelopmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dataset_path = V8C / "cases" / "effect_first_dev_v8c.json"
        cls.data = load_dataset(
            cls.dataset_path,
            expected_version="effect-first-dev-v8c",
            expected_purpose="effect_first_development_v8c",
        )
        cls.records_by_id = {
            record.id: record
            for record in load_atomic_records(cls.data["entries"])
        }

    def test_development_fixture_is_new_and_source_bound(self):
        report = audit_dataset(
            self.dataset_path,
            comparison_paths=COMPARISON_PATHS,
        )
        self.assertTrue(report["ok"])
        self.assertEqual(report["cases"], 30)
        self.assertEqual(report["condition_probes"], 24)
        self.assertEqual(report["source_bound_facts"], 40)

    def test_gold_facts_keep_all_development_outcomes_exact(self):
        extracted = {
            case["id"]: tuple(
                ScenarioFact.from_mapping(row)
                for row in case["scenario_facts"]
            )
            for case in self.data["cases"]
        }
        report = run_ablation(
            self.dataset_path,
            extracted_facts_by_case=extracted,
            reviewer=FixedHighSupportReviewer(),
            fact_source_label="gold-control",
            comparison_paths=COMPARISON_PATHS,
        )
        self.assertEqual(report["summary"]["extraction_exact_cases"], 30)
        self.assertEqual(
            report["summary"]["methods"]["gold_facts"]["exact_cases"],
            30,
        )
        self.assertEqual(
            report["summary"]["methods"]["extracted_facts"]["exact_cases"],
            30,
        )
        self.assertEqual(
            report["summary"]["methods"]["extracted_facts"]["false_accept_items"],
            0,
        )

    def test_all_condition_probes_match(self):
        from condition_state import evaluate_condition

        failures = []
        for probe in self.data["condition_probes"]:
            facts = tuple(
                ScenarioFact.from_mapping(row) for row in probe["facts"]
            )
            result = evaluate_condition(
                self.records_by_id[probe["entry_id"]].condition_spec,
                facts,
            )
            if result.status != probe["expected"]:
                failures.append((probe["id"], probe["expected"], result.status))
        self.assertEqual(failures, [])

    def test_multi_condition_templates_remain_independent(self):
        cases = {case["id"]: case for case in self.data["cases"]}
        printer = condition_templates_for_case(
            cases["V8C-Q01"],
            self.records_by_id,
        )
        exam_noise = condition_templates_for_case(
            cases["V8C-Q07"],
            self.records_by_id,
        )
        self.assertEqual(len(printer), 2)
        self.assertEqual(len(exam_noise), 2)
        self.assertEqual(
            {
                (row["kind"], row["predicate"])
                for row in printer
            },
            {
                ("event", "print"),
                ("supply", "has_paper"),
            },
        )
        for rows in (printer, exam_noise):
            for row in rows:
                self.assertNotIn("clock_after", row)
                self.assertNotIn("polarity", row)
                self.assertNotIn("weekday", row)


class V8CFreshFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dataset_path = (
            V8C / "cases" / "effect_first_fresh_v8c_once.json"
        )
        cls.data = load_dataset(
            cls.dataset_path,
            expected_version="effect-first-fresh-v8c-v1",
            expected_purpose="effect_first_fresh_validation_once_v8c_v1",
        )

    def test_fresh_fixture_is_new_and_source_bound_without_running_it(self):
        report = audit_dataset(
            self.dataset_path,
            comparison_paths=(
                *COMPARISON_PATHS,
                V8C / "cases" / "effect_first_dev_v8c.json",
            ),
        )
        self.assertTrue(report["ok"])
        self.assertEqual(report["cases"], 32)
        self.assertEqual(report["condition_probes"], 26)
        self.assertEqual(report["source_bound_facts"], 29)

    def test_fresh_gold_facts_keep_all_expected_outcomes_exact(self):
        extracted = {
            case["id"]: tuple(
                ScenarioFact.from_mapping(row)
                for row in case["scenario_facts"]
            )
            for case in self.data["cases"]
        }
        report = run_ablation(
            self.dataset_path,
            extracted_facts_by_case=extracted,
            reviewer=FixedHighSupportReviewer(),
            fact_source_label="fresh-gold-control",
            comparison_paths=(
                *COMPARISON_PATHS,
                V8C / "cases" / "effect_first_dev_v8c.json",
            ),
        )
        self.assertEqual(
            report["summary"]["extraction_exact_cases"],
            32,
        )
        self.assertEqual(
            report["summary"]["methods"]["extracted_facts"],
            {
                "exact_cases": 32,
                "false_accept_items": 0,
                "missed_items": 0,
                "unexpected_gap_items": 0,
                "gap_miss_items": 0,
            },
        )

    def test_all_fresh_condition_probes_match(self):
        from condition_state import evaluate_condition

        records_by_id = {
            record.id: record
            for record in load_atomic_records(self.data["entries"])
        }
        failures = []
        for probe in self.data["condition_probes"]:
            facts = tuple(
                ScenarioFact.from_mapping(row)
                for row in probe["facts"]
            )
            result = evaluate_condition(
                records_by_id[probe["entry_id"]].condition_spec,
                facts,
            )
            if result.status != probe["expected"]:
                failures.append(
                    (
                        probe["id"],
                        probe["expected"],
                        result.status,
                    )
                )
        self.assertEqual(failures, [])


if __name__ == "__main__":
    unittest.main()
