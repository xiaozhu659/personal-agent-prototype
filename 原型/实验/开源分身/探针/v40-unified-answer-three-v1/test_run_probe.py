from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import probe_freeze
import run_probe as probe
from deepseek_client import ClientError
from v38_cases import development_cases
from v40_fixtures import fixtures


BY_QUESTION = {row["question"]: row["id"] for row in development_cases()}
FIXTURES = fixtures()


def scripted_candidate(payload):
    case_id = BY_QUESTION[payload["question"]]
    return deepcopy(FIXTURES[case_id])


class ProbeTests(unittest.TestCase):
    def test_plan_is_three_generations_of_frozen_v40_within_cap(self):
        plan = probe.build_plan()
        self.assertEqual(plan["model"], "deepseek-flash")
        self.assertEqual(plan["case_ids"], ["V38D04", "V38D05", "V38D07"])
        self.assertEqual(plan["max_requests"], 3)
        self.assertEqual(plan["generation_calls"], 3)
        self.assertEqual(plan["semantic_review_calls"], 0)
        self.assertEqual(plan["network_requests"], 0)
        self.assertFalse(plan["real_authorization_granted"])
        self.assertEqual(plan["v38_regression_gate"], {"passed": 21, "total": 21})
        self.assertEqual(
            plan["authorization_marker_required_for_live"],
            "V40_UNIFIED_ANSWER_PROBE_3",
        )
        self.assertEqual(plan["conservative_reservation_cny"], "0.234444")
        self.assertLessEqual(
            float(plan["conservative_reservation_cny"]),
            float(probe.RUN_CAP_CEILING),
        )

    def test_fake_pipeline_uses_only_generation_and_reports_contract_trace(self):
        calls = []
        before = deepcopy(FIXTURES)

        def call(stage, system, payload):
            calls.append((stage, deepcopy(payload)))
            self.assertIsInstance(system, str)
            return scripted_candidate(payload)

        report = {}
        probe.run_probe(call, report)
        summary = probe.summarize(report["rows"])
        self.assertEqual([stage for stage, _ in calls], ["generation"] * 3)
        self.assertEqual(before, FIXTURES)
        self.assertEqual(summary["generated"], 3)
        self.assertEqual(summary["host_valid"], 3)
        self.assertEqual(summary["host_invalid"], 0)
        self.assertEqual(summary["semantic_review_calls"], 0)
        self.assertEqual(
            summary["direct_kind_counts"],
            {"judgment": 1, "proposal": 1, "unresolved": 1},
        )
        self.assertEqual(summary["support_kind_counts"], {"none": 3})
        self.assertEqual(
            summary["next_kind_counts"],
            {"follow_up": 2, "none": 1},
        )
        self.assertEqual(
            summary["visible_explanatory_paragraphs"],
            {"min": 0, "max": 1, "total": 1},
        )
        self.assertEqual(summary["fact_anchors_total"], 2)
        self.assertEqual(summary["automatic_host_mutations"], 0)
        self.assertTrue(summary["host_acceptance_is_not_semantic_quality"])
        self.assertTrue(all(row["review_run"] is False for row in report["rows"]))
        self.assertTrue(all(
            row["answer_trace"]["automatic_host_mutations"] == 0
            for row in report["rows"]
        ))

    def test_wrong_old_shape_fails_closed_without_review(self):
        def call(stage, system, payload):
            self.assertEqual(stage, "generation")
            return {"claims": [], "follow_up": None}

        report = {}
        probe.run_probe(call, report)
        summary = probe.summarize(report["rows"])
        self.assertEqual(summary["generated"], 3)
        self.assertEqual(summary["host_valid"], 0)
        self.assertEqual(summary["host_invalid"], 3)
        self.assertEqual(summary["invalid_candidate_codes"], {"CANDIDATE_SHAPE": 3})
        self.assertTrue(all(row["rendered"] is None for row in report["rows"]))
        self.assertTrue(all(row["answer_trace"] is None for row in report["rows"]))
        self.assertTrue(all(row["review_run"] is False for row in report["rows"]))

    def test_unauthorized_execute_never_reads_a_key(self):
        def key_reader():
            raise AssertionError("unauthorized probe read a key")

        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ClientError) as caught:
                probe.execute(
                    Path(folder) / "unused.json",
                    authorized=False,
                    key_reader=key_reader,
                )
        self.assertEqual(caught.exception.code, "POINT_DENIED")

    def test_live_cli_without_marker_is_denied_without_key_or_report(self):
        output = io.StringIO()
        with redirect_stdout(output):
            code = probe.main(["live", "--use-saved-key"])
        result = json.loads(output.getvalue())
        self.assertEqual(code, 2)
        self.assertEqual(result["status"], "denied")
        self.assertEqual(result["fatal_code"], "POINT_DENIED")


class ProbeFreezeTests(unittest.TestCase):
    def test_freeze_is_deterministic_and_tamper_evident(self):
        record = probe_freeze.freeze_record("2026-12-21T00:00:00Z")
        self.assertEqual(probe_freeze.verify_freeze(record), record)
        self.assertEqual(
            record["format"],
            "v40-unified-answer-three-probe-freeze-v1",
        )
        self.assertFalse(record["real_authorization_granted"])
        self.assertEqual(record["real_model_calls"], 0)
        self.assertEqual(record["network_requests"], 0)
        self.assertEqual(record["plan"]["conservative_reservation_cny"], "0.234444")
        tampered = deepcopy(record)
        tampered["plan"]["max_requests"] = 4
        with self.assertRaises(ClientError) as caught:
            probe_freeze.verify_freeze(tampered)
        self.assertEqual(caught.exception.code, "FREEZE_MISMATCH")

    def test_checked_in_freeze_matches_current_sources(self):
        record = probe_freeze.verify_freeze(probe_freeze.load_freeze())
        self.assertEqual(
            record,
            probe_freeze.freeze_record(record["frozen_at"]),
        )


if __name__ == "__main__":
    unittest.main()
