from contextlib import redirect_stderr, redirect_stdout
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
from v41_protocol import SCHEMA_CLARIFICATION, V40_GENERATION_PROMPT


BY_QUESTION = {row["question"]: row["id"] for row in development_cases()}
FIXTURES = fixtures()


def scripted_candidate(payload):
    case_id = BY_QUESTION[payload["question"]]
    return deepcopy(FIXTURES[case_id])


class ProbeTests(unittest.TestCase):
    def test_plan_is_three_generations_of_frozen_v41_within_cap(self):
        plan = probe.build_plan()
        self.assertEqual(
            plan["format"],
            "v41-schema-clarification-three-probe-plan-v1",
        )
        self.assertEqual(plan["model"], "deepseek-flash")
        self.assertEqual(plan["case_ids"], ["V38D04", "V38D05", "V38D07"])
        self.assertEqual(plan["cases"], 3)
        self.assertEqual(plan["max_requests"], 3)
        self.assertEqual(plan["generation_calls"], 3)
        self.assertEqual(plan["semantic_review_calls"], 0)
        self.assertEqual(plan["network_requests"], 0)
        self.assertFalse(plan["real_authorization_granted"])
        self.assertEqual(plan["v38_regression_gate"], {"passed": 21, "total": 21})
        self.assertEqual(
            plan["authorization_marker_required_for_live"],
            "V41_SCHEMA_CLARIFICATION_PROBE_3",
        )
        self.assertEqual(plan["conservative_reservation_cny"], "0.260364")
        self.assertLessEqual(
            float(plan["conservative_reservation_cny"]),
            float(probe.RUN_CAP_CEILING),
        )
        self.assertEqual(
            plan["v40_freeze_sha256"],
            "9a512a7d4bb647444b76011dac6089083f0d951fac7fa6f4e32998c605ace7dc",
        )
        self.assertEqual(
            plan["v41_freeze_sha256"],
            "ba2ea69a2c2195364505b46423bae21e30a86dadfa79aeb118d934b3f14d76d6",
        )
        self.assertEqual(
            plan["generation_prompt_sha256"],
            "508343660d05603e0fd55d6841c2ccc7b2b8be42d18f4199dbe912d74edc2211",
        )
        self.assertEqual(
            plan["schema_clarification_sha256"],
            "f196e068358a1b5546edcffe5a1dd3c962e7019bdbf72bddb23f98eae2557a63",
        )

    def test_probe_prompt_is_v41_clarification_over_verbatim_v40(self):
        self.assertEqual(
            probe.GENERATION_PROMPT,
            V40_GENERATION_PROMPT + "\n\n" + SCHEMA_CLARIFICATION,
        )
        self.assertTrue(probe.GENERATION_PROMPT.endswith(SCHEMA_CLARIFICATION))

    def test_fake_pipeline_uses_only_generation_and_reports_contract_trace(self):
        calls = []
        before = deepcopy(FIXTURES)

        def call(stage, system, payload):
            calls.append((stage, system, deepcopy(payload)))
            return scripted_candidate(payload)

        report = {}
        probe.run_probe(call, report)
        summary = probe.summarize(report["rows"])
        self.assertEqual([stage for stage, _, _ in calls], ["generation"] * 3)
        self.assertTrue(all(system == probe.GENERATION_PROMPT for _, system, _ in calls))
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
        self.assertTrue(summary["schema_clarification_is_not_host_relaxation"])
        self.assertTrue(all(row["review_run"] is False for row in report["rows"]))
        self.assertTrue(all(
            row["answer_trace"]["automatic_host_mutations"] == 0
            for row in report["rows"]
        ))

    def test_v40_real_failure_shapes_stay_rejected_and_unmodified(self):
        candidates = {
            case_id: deepcopy(raw)
            for case_id, raw in FIXTURES.items()
        }
        candidates["V38D04"]["direct"]["checks"].append(
            "能否改为一次性、可调整的帮忙或提出替代办法"
        )
        candidates["V38D07"]["anchors"][1]["mode"] = "duration_before_event"
        sent = deepcopy(candidates)

        def call(stage, system, payload):
            case_id = BY_QUESTION[payload["question"]]
            return deepcopy(candidates[case_id])

        report = {}
        probe.run_probe(call, report)
        rows = {row["id"]: row for row in report["rows"]}
        summary = probe.summarize(report["rows"])
        self.assertEqual(summary["generated"], 3)
        self.assertEqual(summary["host_valid"], 1)
        self.assertEqual(summary["host_invalid"], 2)
        self.assertEqual(summary["valid_candidate_codes"], {"OK": 1})
        self.assertEqual(
            summary["invalid_candidate_codes"],
            {"QUANTITY_INVALID": 1, "VALIDATION_INVALID": 1},
        )
        self.assertEqual(rows["V38D04"]["candidate_code"], "VALIDATION_INVALID")
        self.assertEqual(rows["V38D05"]["candidate_code"], "OK")
        self.assertEqual(rows["V38D07"]["candidate_code"], "QUANTITY_INVALID")
        for case_id in ("V38D04", "V38D07"):
            self.assertFalse(rows[case_id]["candidate_valid"])
            self.assertIsNone(rows[case_id]["rendered"])
            self.assertIsNone(rows[case_id]["answer_trace"])
            self.assertFalse(rows[case_id]["review_run"])
            self.assertEqual(rows[case_id]["candidate"], sent[case_id])
        self.assertEqual(sent, candidates)
        self.assertEqual(
            rows["V38D05"]["rendered"],
            "可以先提议和室友一起清洁公共接水盘一次，之后再根据本人意愿调整。",
        )
        self.assertEqual(rows["V38D05"]["answer_trace"]["automatic_host_mutations"], 0)
        self.assertEqual(rows["V38D05"]["answer_trace"]["rendered_chars"], 32)
        self.assertEqual(summary["automatic_host_mutations"], 0)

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

    def test_live_cli_rejects_consumed_v40_marker_before_key_or_report(self):
        errors = io.StringIO()
        with redirect_stderr(errors):
            with self.assertRaises(SystemExit) as caught:
                probe.main([
                    "live",
                    "--authorization",
                    "V40_UNIFIED_ANSWER_PROBE_3",
                    "--use-saved-key",
                ])
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("invalid choice", errors.getvalue())
        self.assertIn("V41_SCHEMA_CLARIFICATION_PROBE_3", errors.getvalue())


class ProbeFreezeTests(unittest.TestCase):
    def test_freeze_is_deterministic_and_tamper_evident(self):
        record = probe_freeze.freeze_record("2026-12-21T00:00:00Z")
        self.assertEqual(probe_freeze.verify_freeze(record), record)
        self.assertEqual(
            record["format"],
            "v41-schema-clarification-three-probe-freeze-v1",
        )
        self.assertFalse(record["real_authorization_granted"])
        self.assertEqual(record["real_model_calls"], 0)
        self.assertEqual(record["network_requests"], 0)
        self.assertEqual(record["fee_delta_cny"], 0)
        self.assertEqual(record["plan"]["conservative_reservation_cny"], "0.260364")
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
