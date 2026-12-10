from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from dataclasses import replace


HERE = Path(__file__).resolve().parents[1]
OPEN_AGENT = HERE.parent
V8 = OPEN_AGENT / "v8"
V8B = OPEN_AGENT / "v8b"
V8C = OPEN_AGENT / "v8c"
V9 = OPEN_AGENT / "v9"
V10 = OPEN_AGENT / "v10"
V11 = OPEN_AGENT / "v11"
PROTOTYPE = HERE.parents[2]
for path in (
    PROTOTYPE,
    V8,
    V8B,
    V8C,
    V9,
    V10,
    V11,
    HERE,
):
    sys.path.insert(0, str(path))

from build_dev_fixture import build_dataset
from build_fresh_fixture import (
    DEFAULT_OUTPUT as DEFAULT_FRESH_OUTPUT,
    build_dataset as build_fresh_dataset,
)
from client import (
    V13_SYSTEM_PROMPT,
    V13TemplateExtractionClient,
    continue_after_structure_failure,
    exact_core_issue,
    normalize_fact_semantics,
)
from dataset_guard import audit_dataset
from deepseek_template_extractor import TEMPLATE_AUDIT_PROMPT
from mock_transport import ExactFixtureTransport
from run_dev import COMPARISON_PATHS, DEFAULT_DATASET, build_plan, execute_dev
from structured_models import ScenarioFact


TEMPLATES = (
    {
        "kind": "door",
        "subject": "balcony",
        "predicate": "door",
        "object": "open",
        "unit": "",
        "extract_from_scene": [
            "polarity",
            "status",
            "clock_minutes",
            "source_span",
        ],
    },
)


def _fact(*, polarity: bool, status: str) -> ScenarioFact:
    return ScenarioFact.from_mapping(
        {
            "kind": "door",
            "subject": "balcony",
            "predicate": "door",
            "object": "open",
            "polarity": polarity,
            "status": status,
            "weekday": None,
            "clock_minutes": 1400,
            "quantity": None,
            "unit": "",
            "source_span": "23:20，阳台门没有合上",
        }
    )


class V13ContractTests(unittest.TestCase):
    def test_prompt_separates_polarity_and_status(self):
        self.assertIn("Never use status=negated", V13_SYSTEM_PROMPT)
        self.assertIn(
            "status records only temporal mode",
            V13_SYSTEM_PROMPT,
        )
        self.assertIn("five canonical fields", V13_SYSTEM_PROMPT)

    def test_exact_core_rejects_opposite_object_substitution(self):
        fact = replace(
            _fact(polarity=True, status="current"),
            object="closed",
        )
        self.assertEqual(
            exact_core_issue((fact,), TEMPLATES),
            "FACT_OBJECT_MISMATCH",
        )

    def test_audit_request_preserves_audit_prompt(self):
        body = V13TemplateExtractionClient.build_request(
            "23:20，阳台门没有合上。",
            templates=TEMPLATES,
            context_facts=(_fact(polarity=True, status="current"),),
        )
        request = json.loads(body)
        system_prompt = request["messages"][0]["content"]
        self.assertIn(V13_SYSTEM_PROMPT, system_prompt)
        self.assertIn(TEMPLATE_AUDIT_PROMPT, system_prompt)
        self.assertIn("candidate_facts", request["messages"][1]["content"])

    def test_primary_request_does_not_add_audit_prompt(self):
        body = V13TemplateExtractionClient.build_request(
            "23:20，阳台门没有合上。",
            templates=TEMPLATES,
        )
        request = json.loads(body)
        self.assertNotIn(
            TEMPLATE_AUDIT_PROMPT,
            request["messages"][0]["content"],
        )

    def test_current_negated_status_normalizes_to_current(self):
        normalized = normalize_fact_semantics(
            _fact(polarity=False, status="negated")
        )
        self.assertEqual(normalized.status, "current")
        self.assertFalse(normalized.polarity)

    def test_prospective_negative_keeps_temporal_status(self):
        normalized = normalize_fact_semantics(
            _fact(polarity=False, status="prospective")
        )
        self.assertEqual(normalized.status, "prospective")
        self.assertFalse(normalized.polarity)

    def test_only_settled_structure_failure_degrades_to_unknown(self):
        self.assertTrue(
            continue_after_structure_failure("CANDIDATE_STRUCTURE_INVALID")
        )
        self.assertFalse(continue_after_structure_failure("TRANSPORT_UNCERTAIN"))
        self.assertFalse(continue_after_structure_failure("LEDGER_ERROR"))


class V13FixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dataset = build_dataset()

    def test_fixture_has_32_new_cases_and_four_probes(self):
        self.assertEqual(len(self.dataset["cases"]), 32)
        self.assertEqual(len(self.dataset["condition_probes"]), 4)
        self.assertTrue(
            all(case["id"].startswith("V13D-") for case in self.dataset["cases"])
        )

    def test_fresh_builder_matches_committed_set_and_records_one_shot_state(self):
        fresh = build_fresh_dataset()
        committed = json.loads(DEFAULT_FRESH_OUTPUT.read_text(encoding="utf-8"))
        self.assertEqual(committed, fresh)
        self.assertEqual(len(fresh["cases"]), 32)
        self.assertEqual(len(fresh["condition_probes"]), 4)
        self.assertTrue(
            all(case["id"].startswith("V13F-") for case in fresh["cases"])
        )
        artifacts = DEFAULT_FRESH_OUTPUT.parent.parent / "artifacts"
        used = artifacts / "model-extraction-fresh-v13-freeze.used.json"
        result_paths = list(
            artifacts.glob("model-extraction-fresh-v13-2*.json")
        )
        if used.exists():
            self.assertEqual(len(result_paths), 1)
            result = json.loads(result_paths[0].read_text(encoding="utf-8"))
            self.assertEqual(result["status"], "completed")
            self.assertTrue(result["summary"]["safe_passed"])
            self.assertFalse(result["summary"]["quality_passed"])
        else:
            self.assertEqual(result_paths, [])

    def test_fresh_builder_passes_guard_before_freeze(self):
        fresh = build_fresh_dataset()
        temporary = DEFAULT_FRESH_OUTPUT.parent / ".v13-fresh-guard-test.json"
        if temporary.exists():
            raise AssertionError(f"unexpected temporary fixture: {temporary}")
        try:
            temporary.write_text(
                json.dumps(fresh, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            guard = audit_dataset(
                temporary,
                comparison_paths=(*COMPARISON_PATHS, DEFAULT_DATASET),
            )
        finally:
            temporary.unlink(missing_ok=True)
        self.assertTrue(guard["ok"])
        self.assertEqual(guard["cases"], 32)
        self.assertEqual(guard["condition_probes"], 4)

    def test_fixture_covers_negation_and_temporal_modes(self):
        statuses = {
            fact["status"]
            for case in self.dataset["cases"]
            for fact in case["scenario_facts"]
        }
        negative_current = [
            fact
            for case in self.dataset["cases"]
            for fact in case["scenario_facts"]
            if fact["polarity"] is False and fact["status"] == "current"
        ]
        self.assertIn("completed", statuses)
        self.assertIn("prospective", statuses)
        self.assertGreaterEqual(len(negative_current), 8)
        self.assertNotIn("negated", statuses)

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
        self.assertEqual(guard["cases"], 32)
        self.assertEqual(guard["condition_probes"], 4)

    def test_dry_run_plan_is_budgeted(self):
        plan = build_plan(DEFAULT_DATASET, HERE / "artifacts" / "test-ledger.json")
        self.assertTrue(plan["within_cumulative_budget"])
        self.assertEqual(plan["case_count"], 32)
        self.assertEqual(plan["minimum_request_count"], 32)
        self.assertEqual(plan["maximum_request_count"], 64)

    def test_plan_is_blocked_when_guard_fails(self):
        with patch("run_dev.audit_dataset", return_value={"ok": False}):
            with self.assertRaises(ValueError):
                build_plan(
                    DEFAULT_DATASET,
                    HERE / "artifacts" / "test-ledger-guard.json",
                )

    def test_exact_offline_transport_passes_v13_runner(self):
        transport = ExactFixtureTransport(DEFAULT_DATASET)
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "v13-exact.json"
            report = execute_dev(
                DEFAULT_DATASET,
                output,
                Path(temp) / "v13-ledger.json",
                "offline-placeholder-not-a-key",
                transport=transport,
            )
        self.assertTrue(report["summary"]["safe_passed"])
        self.assertTrue(report["summary"]["quality_passed"])
        self.assertTrue(report["summary"]["passed"])
        self.assertEqual(report["summary"]["extraction_exact_cases"], 32)
        self.assertEqual(report["runtime"]["request_count"], 64)
        self.assertFalse(report["runtime"]["raw_model_response_recorded"])


if __name__ == "__main__":
    unittest.main()
