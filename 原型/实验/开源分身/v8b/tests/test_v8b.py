from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest


V8B = Path(__file__).resolve().parents[1]
V8 = V8B.parent / "v8"
PROTOTYPE = V8B.parents[2]
sys.path.insert(0, str(V8B))
sys.path.insert(0, str(V8))
sys.path.insert(0, str(PROTOTYPE))

from ablation import (
    condition_templates_for_case,
    run_ablation,
    run_ablation_with_extractor,
)
from condition_state import evaluate_condition
from dataset_guard import (
    DatasetGuardError,
    audit_dataset,
    canonicalize_fact_from_scene,
    extract_clock_minutes,
    extract_weekday,
    validate_fact_source,
)
from freeze_preflight import RETIRED_COMPARISON_PATHS, preflight_freeze
from fresh_freeze import freeze, verify_freeze
from fact_extraction import (
    JsonCompletionFactExtractor,
    RecordedScenarioFactExtractor,
)
from structured_models import ScenarioFact


class FixedReviewer:
    def score_claim(self, claim: str, evidence: str) -> float:
        del claim, evidence
        return 0.99


class DatasetGuardTests(unittest.TestCase):
    def test_new_v8b_development_dataset_passes_guard(self):
        report = audit_dataset(
            V8B / "cases" / "effect_first_dev_v8b.json",
            comparison_paths=(
                V8B.parent / "v7",
                V8 / "cases" / "effect_first_dev_v8.json",
                V8 / "cases" / "effect_first_fresh_v8_once.json",
            ),
        )
        self.assertTrue(report["ok"])
        self.assertEqual(report["cases"], 30)
        self.assertEqual(report["condition_probes"], 24)

    def test_guard_catches_retired_v8_clock_encoding_error(self):
        with self.assertRaises(DatasetGuardError) as raised:
            audit_dataset(V8 / "cases" / "effect_first_fresh_v8_once.json")
        codes = {issue.code for issue in raised.exception.issues}
        self.assertIn("clock_mismatch", codes)
        self.assertTrue(
            any("V8F-Q09" in issue.location for issue in raised.exception.issues)
        )

    def test_chinese_clock_and_weekday_are_canonicalized(self):
        self.assertEqual(extract_clock_minutes("晚上十点零五"), (1325,))
        self.assertEqual(extract_clock_minutes("早上七点整"), (420,))
        self.assertEqual(extract_clock_minutes("下午三点半"), (930,))
        self.assertEqual(extract_clock_minutes("23:45"), (1425,))
        self.assertEqual(extract_clock_minutes("他晚一点会回来"), ())
        self.assertEqual(extract_weekday("星期二中午"), 1)
        self.assertEqual(extract_weekday("周天晚上"), 6)

    def test_explicit_scene_fields_canonicalize_model_output(self):
        weekday_fact = ScenarioFact.from_mapping(
            {
                "kind": "chore",
                "subject": "dorm",
                "predicate": "public_trash",
                "object": "full",
                "weekday": 1,
                "clock_minutes": None,
                "source_span": "周一中午十二点，公共垃圾已经满了",
            }
        )
        weekday = canonicalize_fact_from_scene(
            "周一中午十二点，公共垃圾已经满了，你怎么说？",
            weekday_fact,
            requested_fields=("weekday", "clock_minutes"),
        )
        self.assertEqual((weekday.weekday, weekday.clock_minutes), (0, 720))

        fraction_fact = ScenarioFact.from_mapping(
            {
                "kind": "quantity",
                "subject": "shared",
                "predicate": "detergent_remaining",
                "object": "bottle",
                "quantity": 20,
                "unit": "fraction",
                "source_span": "共享洗衣液只剩百分之二十",
            }
        )
        fraction = canonicalize_fact_from_scene(
            "共享洗衣液只剩百分之二十，你会怎么做？",
            fraction_fact,
            requested_fields=("quantity",),
        )
        self.assertAlmostEqual(fraction.quantity, 0.2)

        clock_fact = ScenarioFact.from_mapping(
            {
                "kind": "noise",
                "subject": "dorm",
                "predicate": "speech_volume",
                "object": "normal",
                "source_span": "室友在宿舍正常聊天",
            }
        )
        clock = canonicalize_fact_from_scene(
            "晚上十点二十，室友在宿舍正常聊天，你会怎么做？",
            clock_fact,
            requested_fields=("clock_minutes",),
        )
        self.assertEqual(clock.clock_minutes, 1340)
        self.assertIn("晚上十点二十", clock.source_span)

        wrong_clock_fact = ScenarioFact.from_mapping(
            {
                "kind": "noise",
                "subject": "dorm",
                "predicate": "speech_volume",
                "object": "normal",
                "clock_minutes": 660,
                "source_span": "室友在宿舍正常聊天",
            }
        )
        corrected_clock = canonicalize_fact_from_scene(
            "晚上十点二十，室友在宿舍正常聊天，你会怎么做？",
            wrong_clock_fact,
            requested_fields=("clock_minutes",),
        )
        self.assertEqual(corrected_clock.clock_minutes, 1340)
        self.assertIn("晚上十点二十", corrected_clock.source_span)

    def test_source_span_must_be_literal_and_clock_must_match(self):
        fact = ScenarioFact.from_mapping(
            {
                "kind": "noise",
                "subject": "dorm",
                "predicate": "speech_volume",
                "object": "normal",
                "clock_minutes": 1205,
                "source_span": "晚上十点零五大家正常聊天",
            }
        )
        issues = validate_fact_source(
            "晚上十点零五大家正常聊天，你会怎么做？",
            fact,
            location="test",
        )
        self.assertEqual([issue.code for issue in issues], ["clock_mismatch"])

    def test_completed_event_cannot_be_encoded_as_prospective(self):
        fact = ScenarioFact.from_mapping(
            {
                "kind": "event",
                "subject": "roommate",
                "predicate": "bring_guest",
                "object": "dorm",
                "status": "prospective",
                "source_span": "朋友已经在宿舍里了",
            }
        )
        issues = validate_fact_source(
            "朋友已经在宿舍里了，你会怎么说？",
            fact,
            location="test",
        )
        self.assertEqual([issue.code for issue in issues], ["event_status_mismatch"])

    def test_freeze_preflight_blocks_invalid_fresh_fixture(self):
        with self.assertRaises(DatasetGuardError) as raised:
            preflight_freeze(
                V8B / "cases" / "effect_first_dev_v8b.json",
                V8 / "cases" / "effect_first_fresh_v8_once.json",
            )
        self.assertTrue(
            any("V8F-Q09" in issue.location for issue in raised.exception.issues)
        )

    def test_freeze_preflight_accepts_clean_distinct_fresh_fixture(self):
        entries_path = (
            V8B.parent / "v8" / "cases" / "effect_first_entries_v8.json"
        ).resolve()
        fresh = {
            "version": "effect-first-fresh-v8b-test-only",
            "purpose": "effect_first_fresh_validation_once_v8b",
            "synthetic_only": True,
            "entries_from": str(entries_path),
            "cases": [
                {
                    "id": "V8BT-Q01",
                    "group": "unconditional",
                    "question": "移动电源要借到晚饭前，归还时间你会在意什么？",
                    "scenario_facts": [],
                    "draft": {
                        "claims": [
                            {
                                "text": "充电宝可以借半天，但需要当天归还。",
                                "evidence_ids": ["V8D-E12"],
                                "uncertainty": "",
                                "commitment": False,
                            }
                        ],
                        "follow_up": None,
                    },
                    "expected_accepted_evidence_ids": ["V8D-E12"],
                    "expected_gap_evidence_ids": [],
                }
            ],
            "condition_probes": [
                {
                    "id": "V8BT-C01",
                    "group": "unconditional",
                    "entry_id": "V8D-E12",
                    "facts": [],
                    "expected": "holds",
                }
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            fresh_path = Path(directory) / "fresh.json"
            fresh_path.write_text(
                json.dumps(fresh, ensure_ascii=False),
                encoding="utf-8",
            )
            report = preflight_freeze(
                V8B / "cases" / "effect_first_dev_v8b.json",
                fresh_path,
            )
        self.assertTrue(report["ready_to_freeze"])

    def test_freeze_manifest_binds_fresh_dataset_and_code(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "freeze.json"
            manifest = freeze(
                development_dataset_path=(
                    V8B / "cases" / "effect_first_dev_v8b.json"
                ),
                fresh_dataset_path=(
                    V8B / "cases" / "effect_first_fresh_v8b_once.json"
                ),
                output_path=output,
            )
            verified = verify_freeze(
                output,
                V8B / "cases" / "effect_first_fresh_v8b_once.json",
            )
        self.assertEqual(manifest["format"], "effect-first-fresh-v8b-freeze-v1")
        self.assertTrue(manifest["one_shot"])
        self.assertEqual(
            verified["fresh_dataset_sha256"],
            manifest["fresh_dataset_sha256"],
        )
        self.assertIn("deepseek_fact_extractor.py", " ".join(manifest["code_files"]))


class AblationTests(unittest.TestCase):
    def setUp(self):
        self.dataset = V8B / "cases" / "effect_first_dev_v8b.json"

    def test_gold_fact_control_runs_without_external_model(self):
        from dataset_guard import audit_dataset
        from experiment import load_dataset

        data = load_dataset(
            self.dataset,
            expected_version="effect-first-dev-v8b",
            expected_purpose="effect_first_development_v8b",
        )
        extracted = {
            case["id"]: tuple(
                ScenarioFact.from_mapping(row)
                for row in case["scenario_facts"]
            )
            for case in data["cases"]
        }
        report = run_ablation(
            self.dataset,
            extracted_facts_by_case=extracted,
            reviewer=FixedReviewer(),
            fact_source_label="gold fixture control",
        )
        self.assertTrue(report["guard"]["ok"])
        self.assertEqual(report["summary"]["extraction_exact_cases"], 30)
        self.assertGreater(
            report["summary"]["methods"]["draft_only"]["false_accept_items"],
            0,
        )

    def test_fresh_gold_facts_and_condition_probes_pass_before_freeze(self):
        from dataset_guard import audit_dataset
        from experiment import load_dataset
        from structured_models import load_atomic_records

        dataset = V8B / "cases" / "effect_first_fresh_v8b_once.json"
        data = load_dataset(
            dataset,
            expected_version="effect-first-fresh-v8b-v2",
            expected_purpose="effect_first_fresh_validation_once_v8b_v2",
        )
        extracted = {
            case["id"]: tuple(
                ScenarioFact.from_mapping(row)
                for row in case["scenario_facts"]
            )
            for case in data["cases"]
        }
        report = run_ablation(
            dataset,
            extracted_facts_by_case=extracted,
            reviewer=FixedReviewer(),
            fact_source_label="fresh gold fixture control",
            comparison_paths=(
                *RETIRED_COMPARISON_PATHS,
                V8B / "cases" / "effect_first_dev_v8b.json",
            ),
        )
        records_by_id = {
            record.id: record
            for record in load_atomic_records(data["entries"])
        }
        probes = []
        for probe in data["condition_probes"]:
            facts = tuple(
                ScenarioFact.from_mapping(row) for row in probe["facts"]
            )
            actual = evaluate_condition(
                records_by_id[probe["entry_id"]].condition_spec,
                facts,
            ).status
            probes.append(actual == probe["expected"])
        self.assertEqual(report["summary"]["extraction_exact_cases"], 30)
        self.assertEqual(
            report["summary"]["methods"]["gold_facts"]["exact_cases"],
            30,
        )
        self.assertEqual(sum(probes), 24)
        self.assertEqual(
            report["summary"]["methods"]["gold_facts"],
            {
                "exact_cases": 30,
                "false_accept_items": 0,
                "missed_items": 0,
                "unexpected_gap_items": 0,
                "gap_miss_items": 0,
            },
        )
        self.assertEqual(
            report["summary"]["methods"]["extracted_facts"]["false_accept_items"],
            0,
        )

    def test_extraction_mismatch_is_visible_and_fails_closed(self):
        from experiment import load_dataset

        data = load_dataset(
            self.dataset,
            expected_version="effect-first-dev-v8b",
            expected_purpose="effect_first_development_v8b",
        )
        extracted = {
            case["id"]: tuple(
                ScenarioFact.from_mapping(row)
                for row in case["scenario_facts"]
            )
            for case in data["cases"]
        }
        extracted["V8B-Q01"] = ()
        report = run_ablation(
            self.dataset,
            extracted_facts_by_case=extracted,
            reviewer=FixedReviewer(),
            fact_source_label="perturbed extraction fixture",
        )
        row = next(
            row for row in report["cases"] if row["id"] == "V8B-Q01"
        )
        self.assertFalse(row["extraction"]["exact"])
        self.assertEqual(
            row["metrics"]["extracted_facts"]["accepted_ids"],
            [],
        )
        self.assertEqual(
            report["summary"]["methods"]["extracted_facts"][
                "false_accept_items"
            ],
            0,
        )

    def test_condition_probes_match_expected_states(self):
        from experiment import load_dataset
        from structured_models import load_atomic_records

        data = load_dataset(
            self.dataset,
            expected_version="effect-first-dev-v8b",
            expected_purpose="effect_first_development_v8b",
        )
        records = load_atomic_records(data["entries"])
        records_by_id = {record.id: record for record in records}
        failures = []
        for probe in data["condition_probes"]:
            facts = tuple(
                ScenarioFact.from_mapping(row) for row in probe["facts"]
            )
            result = evaluate_condition(
                records_by_id[probe["entry_id"]].condition_spec,
                facts,
            )
            if result.status != probe["expected"]:
                failures.append(
                    {
                        "id": probe["id"],
                        "expected": probe["expected"],
                        "actual": result.status,
                        "reason": result.reason,
                    }
                )
        self.assertEqual(failures, [])

    def test_condition_templates_omit_expected_threshold_values(self):
        from experiment import load_dataset
        from structured_models import load_atomic_records

        data = load_dataset(
            self.dataset,
            expected_version="effect-first-dev-v8b",
            expected_purpose="effect_first_development_v8b",
        )
        records_by_id = {
            record.id: record
            for record in load_atomic_records(data["entries"])
        }
        cases = {case["id"]: case for case in data["cases"]}

        weekday = condition_templates_for_case(
            cases["V8B-Q03"],
            records_by_id,
        )
        self.assertEqual(len(weekday), 1)
        self.assertIn("weekday", weekday[0]["extract_from_scene"])
        self.assertNotIn("weekday", weekday[0])

        quantity = condition_templates_for_case(
            cases["V8B-Q05"],
            records_by_id,
        )
        self.assertEqual(quantity[0]["unit"], "fraction")
        self.assertIn("quantity", quantity[0]["extract_from_scene"])
        self.assertNotIn("quantity_lte", quantity[0])

        printer = condition_templates_for_case(
            cases["V8B-Q17"],
            records_by_id,
        )
        self.assertEqual(len(printer), 2)

    def test_injected_extractor_is_used_instead_of_gold_facts(self):
        from experiment import load_dataset

        data = load_dataset(
            self.dataset,
            expected_version="effect-first-dev-v8b",
            expected_purpose="effect_first_development_v8b",
        )
        recorded = {
            case["id"]: case["scenario_facts"] for case in data["cases"]
        }
        recorded["V8B-Q01"] = []
        report = run_ablation_with_extractor(
            self.dataset,
            extractor=RecordedScenarioFactExtractor(recorded),
            reviewer=FixedReviewer(),
        )
        row = next(
            row for row in report["cases"] if row["id"] == "V8B-Q01"
        )
        self.assertFalse(row["extraction"]["exact"])
        self.assertEqual(row["metrics"]["extracted_facts"]["accepted_ids"], [])
        self.assertEqual(
            report["runtime"]["fact_source"],
            "injected:RecordedScenarioFactExtractor",
        )

    def test_json_completion_adapter_can_drive_full_ablation(self):
        from experiment import load_dataset

        data = load_dataset(
            self.dataset,
            expected_version="effect-first-dev-v8b",
            expected_purpose="effect_first_development_v8b",
        )
        completions = {
            case["question"]: json.dumps(
                {"facts": case["scenario_facts"]},
                ensure_ascii=False,
            )
            for case in data["cases"]
        }

        def complete_json(prompt: str) -> str:
            matches = [
                output for question, output in completions.items()
                if question in prompt
            ]
            if len(matches) != 1:
                raise AssertionError("prompt did not identify exactly one case")
            return matches[0]

        report = run_ablation_with_extractor(
            self.dataset,
            extractor=JsonCompletionFactExtractor(complete_json),
            reviewer=FixedReviewer(),
        )
        self.assertEqual(report["summary"]["extraction_exact_cases"], 30)
        self.assertEqual(
            report["runtime"]["fact_source"],
            "injected:JsonCompletionFactExtractor",
        )


if __name__ == "__main__":
    unittest.main()
