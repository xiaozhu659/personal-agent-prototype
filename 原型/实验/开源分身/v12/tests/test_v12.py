from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parents[1]
OPEN_AGENT = HERE.parent
V8 = OPEN_AGENT / "v8"
V8B = OPEN_AGENT / "v8b"
V8C = OPEN_AGENT / "v8c"
V10 = OPEN_AGENT / "v10"
V11 = OPEN_AGENT / "v11"
PROTOTYPE = HERE.parents[2]
for path in (PROTOTYPE, V8, V8B, V8C, V10, V11, HERE):
    sys.path.insert(0, str(path))

from build_dev_fixture import build_dataset
from client import (
    V12_SYSTEM_PROMPT,
    V12TemplateExtractionClient,
    continue_after_structure_failure,
    diagnose_candidate_content,
    exact_core_issue,
)
from dataset_guard import audit_dataset
from mock_transport import ExactFixtureTransport
from run_dev import COMPARISON_PATHS, DEFAULT_DATASET, build_plan, execute_dev
from structured_models import ScenarioFact


TEMPLATES = (
    {
        "kind": "event",
        "subject": "user",
        "predicate": "music_play",
        "object": "speaker",
        "unit": "",
        "extract_from_scene": [
            "polarity",
            "status",
            "weekday",
            "clock_minutes",
            "source_span",
        ],
    },
)


def _content(row: dict[str, object]) -> str:
    return json.dumps({"template_results": [row]}, ensure_ascii=False)


class V12ContractTests(unittest.TestCase):
    def test_prompt_requires_exact_template_core(self):
        self.assertIn("copy kind, subject, predicate, and unit exactly", V12_SYSTEM_PROMPT)
        body = V12TemplateExtractionClient.build_request(
            "周五18:50，音箱播放音乐。",
            templates=TEMPLATES,
        )
        request = json.loads(body)
        self.assertIn(
            "copy kind, subject, predicate, and unit exactly",
            request["messages"][0]["content"],
        )

    def test_observed_true_with_empty_facts_has_specific_reason(self):
        report = diagnose_candidate_content(
            _content({"template_index": 0, "observed": True, "facts": []}),
            TEMPLATES,
        )
        self.assertIn("OBSERVED_TRUE_WITH_EMPTY_FACTS", report["reason_codes"])

    def test_observed_false_with_facts_has_specific_reason(self):
        fact = {
            "kind": "event",
            "subject": "user",
            "predicate": "music_play",
            "object": "speaker",
            "polarity": True,
            "status": "current",
            "weekday": 4,
            "clock_minutes": 1130,
            "quantity": None,
            "unit": "",
            "source_span": "周五18:50，音箱播放音乐",
        }
        report = diagnose_candidate_content(
            _content({"template_index": 0, "observed": False, "facts": [fact]}),
            TEMPLATES,
        )
        self.assertIn("OBSERVED_FALSE_WITH_FACTS", report["reason_codes"])

    def test_core_mismatch_is_reported_without_raw_values(self):
        fact = {
            "kind": "event",
            "subject": "user",
            "predicate": "play_music",
            "object": "speaker",
            "polarity": True,
            "status": "current",
            "weekday": 4,
            "clock_minutes": 1130,
            "quantity": None,
            "unit": "",
            "source_span": "周五18:50，音箱播放音乐",
        }
        report = diagnose_candidate_content(
            _content({"template_index": 0, "observed": True, "facts": [fact]}),
            TEMPLATES,
        )
        self.assertIn("TEMPLATE_CORE_MISMATCH", report["reason_codes"])
        serialized = json.dumps(report, ensure_ascii=False)
        self.assertNotIn("play_music", serialized)
        self.assertNotIn("周五18:50", serialized)

    def test_missing_template_results_has_specific_reason(self):
        report = diagnose_candidate_content("{}", TEMPLATES)
        self.assertIn("TEMPLATE_RESULTS_FIELD_MISSING", report["reason_codes"])

    def test_more_than_six_templates_does_not_fake_incomplete_index(self):
        templates = tuple(
            {
                **TEMPLATES[0],
                "predicate": f"music_play_{index}",
            }
            for index in range(7)
        )
        rows = [
            {"template_index": index, "observed": False, "facts": []}
            for index in range(7)
        ]
        report = diagnose_candidate_content(
            json.dumps({"template_results": rows}, ensure_ascii=False),
            templates,
        )
        self.assertNotIn("TEMPLATE_INDEX_INCOMPLETE", report["reason_codes"])

    def test_exact_core_rejects_unit_mismatch_without_raw_values(self):
        fact = ScenarioFact.from_mapping(
            {
                "kind": "event",
                "subject": "user",
                "predicate": "music_play",
                "object": "speaker",
                "polarity": True,
                "status": "current",
                "weekday": 4,
                "clock_minutes": 1130,
                "quantity": None,
                "unit": "minutes",
                "source_span": "周五18:50，音箱播放音乐",
            }
        )
        self.assertEqual(
            exact_core_issue((fact,), TEMPLATES),
            "FACT_UNIT_MISMATCH",
        )

    def test_only_settled_structure_failure_degrades_to_unknown(self):
        self.assertTrue(
            continue_after_structure_failure("CANDIDATE_STRUCTURE_INVALID")
        )
        self.assertFalse(continue_after_structure_failure("TRANSPORT_UNCERTAIN"))
        self.assertFalse(continue_after_structure_failure("LEDGER_ERROR"))


class V12FixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dataset = build_dataset()

    def test_fixture_has_24_new_cases_and_two_probes(self):
        self.assertEqual(len(self.dataset["cases"]), 24)
        self.assertEqual(len(self.dataset["condition_probes"]), 2)
        self.assertTrue(
            all(case["id"].startswith("V12D-") for case in self.dataset["cases"])
        )

    def test_fixture_source_spans_are_exact_substrings(self):
        for case in self.dataset["cases"]:
            question = case["question"]
            for fact in case["scenario_facts"]:
                self.assertIn(fact["source_span"], question)

    def test_committed_dataset_matches_builder_and_guard(self):
        committed = json.loads(DEFAULT_DATASET.read_text(encoding="utf-8"))
        self.assertEqual(committed, self.dataset)
        guard = audit_dataset(DEFAULT_DATASET, comparison_paths=COMPARISON_PATHS)
        self.assertTrue(guard["ok"])
        self.assertEqual(guard["cases"], 24)
        self.assertEqual(guard["condition_probes"], 2)

    def test_dry_run_plan_is_budgeted(self):
        plan = build_plan(DEFAULT_DATASET, HERE / "artifacts" / "test-ledger.json")
        self.assertTrue(plan["within_cumulative_budget"])
        self.assertEqual(plan["case_count"], 24)
        self.assertEqual(plan["minimum_request_count"], 24)
        self.assertEqual(plan["maximum_request_count"], 48)

    def test_plan_is_blocked_when_guard_fails(self):
        with patch("run_dev.audit_dataset", return_value={"ok": False}):
            with self.assertRaises(ValueError):
                build_plan(
                    DEFAULT_DATASET,
                    HERE / "artifacts" / "test-ledger-guard.json",
                )

    def test_exact_offline_transport_passes_v12_runner(self):
        transport = ExactFixtureTransport(DEFAULT_DATASET)
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "v12-exact.json"
            report = execute_dev(
                DEFAULT_DATASET,
                output,
                Path(temp) / "v12-ledger.json",
                "offline-placeholder-not-a-key",
                transport=transport,
            )
        self.assertTrue(report["summary"]["safe_passed"])
        self.assertTrue(report["summary"]["quality_passed"])
        self.assertTrue(report["summary"]["passed"])
        self.assertEqual(report["summary"]["extraction_exact_cases"], 24)
        self.assertEqual(report["runtime"]["request_count"], 48)
        self.assertFalse(report["runtime"]["raw_model_response_recorded"])


if __name__ == "__main__":
    unittest.main()
