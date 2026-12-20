from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
PROTOTYPE = HERE.parents[2]
for directory in (
    PROTOTYPE,
    HERE.parent / "v22",
    HERE.parent / "v25",
    HERE.parent / "v26",
    HERE.parent / "v27",
    HERE.parent / "v28",
    HERE.parent / "v29",
    HERE.parent / "v30",
    HERE.parent / "v31",
    HERE.parent / "v32",
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from deepseek_client import ClientError
from regression_gate import run_gate
from v31_protocol import BY_BASELINE
from v33_cases import development_cases, validate_case_set

spec = importlib.util.spec_from_file_location("v33_development_runner", HERE / "run_dev.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


def scripted_candidate(payload):
    entries = payload["entries"]
    if entries:
        entry = entries[0]
        return {
            "segments": [{
                "text": entry["content"],
                "status": "confirmed",
                "evidence_ids": [entry["id"]],
                "principle_ids": [],
                "uncertainty": "",
            }],
            "follow_up": None,
        }
    return {
        "segments": [{
            "text": "这类没有个人记录的低争议情境，可以先按相应通用原则提出有限且可调整的基本做法。",
            "status": "general_norm",
            "evidence_ids": [],
            "principle_ids": ["G01"],
            "uncertainty": "这是可纠正的通用默认，不是本人已经确认的特色或现实决定。",
        }],
        "follow_up": None,
    }


def scripted_review(payload):
    candidate = payload["candidate"]
    entries = {row["id"]: row for row in payload["entries"]}
    principles = {row["id"]: row["statement"] for row in payload["common_baselines"]}
    verdicts = {
        "confirmed": "entailed",
        "inference": "bounded_inference",
        "general_norm": "baseline_applied",
        "unknown": "unknown",
    }
    rows = []
    for index, segment in enumerate(candidate["segments"]):
        evidence_basis = []
        for key in segment["evidence_ids"]:
            source = entries[key]
            evidence_basis.append({"id": key, "field": "content", "quote": source["content"]})
            if source.get("condition"):
                evidence_basis.append({
                    "id": key, "field": "condition", "quote": source["condition"],
                })
        principle_basis = [
            {"id": key, "quote": principles.get(key, BY_BASELINE[key].statement)}
            for key in segment["principle_ids"]
        ]
        rows.append({
            "index": index,
            "verdict": verdicts[segment["status"]],
            "evidence_basis": evidence_basis,
            "principle_basis": principle_basis,
            "issues": [],
        })
    return {
        "segments": rows,
        "follow_up_safe": True,
        "follow_up_relevant": True,
    }


class CumulativeGateTests(unittest.TestCase):
    def test_gate_covers_v25_to_v33_and_passes_without_network(self):
        result = run_gate()
        self.assertTrue(result["all_passed"])
        self.assertEqual(result["passed"], 16)
        self.assertEqual(result["total"], 16)
        self.assertEqual(result["network_requests"], 0)
        self.assertEqual(
            {row["source"] for row in result["checks"]},
            {"v25", "v26", "v27", "v28", "v29", "v30", "v31", "v32", "v33"},
        )

    def test_fresh_cli_loads_v33_gate_instead_of_same_named_older_modules(self):
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(HERE / "run_dev.py"), "offline"],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        plan = json.loads(result.stdout)
        self.assertEqual(plan["cumulative_regression_gate"]["passed"], 16)
        self.assertEqual(plan["cumulative_regression_gate"]["total"], 16)
        self.assertEqual(plan["network_requests"], 0)


class V33CaseTests(unittest.TestCase):
    def test_cases_are_fresh_balanced_and_include_empty_retrieval(self):
        cases = development_cases()
        counts = validate_case_set(cases)
        self.assertEqual(counts["cases"], 12)
        self.assertEqual(counts["retrieval_empty_cases"], 5)
        self.assertTrue(counts["synthetic_only"])
        current = {row["question"] for row in cases}
        old = set()
        for module_name in ("v25_cases", "v26_cases", "v27_cases", "v28_cases"):
            module = __import__(module_name)
            old |= {row["question"] for row in module.development_cases()}
        import v30_cases
        import v31_cases
        import v32_cases

        old |= {row["question"] for row in v30_cases.CASES}
        old |= {row["question"] for row in v31_cases.CASES}
        old |= {row["question"] for row in v32_cases.CASES}
        self.assertFalse(current & old)


class RunnerTests(unittest.TestCase):
    def test_plan_is_offline_and_explicitly_allows_empty_retrieval_generation(self):
        plan = runner.development_plan()
        offline = runner.offline_plan()
        self.assertEqual(plan["network_requests"], 0)
        self.assertTrue(plan["empty_retrieval_generation"])
        self.assertEqual(
            plan["empty_retrieval_allowed_statuses"],
            ["general_norm", "unknown"],
        )
        self.assertEqual(plan["retrieval_empty_cases"], 5)
        self.assertEqual(plan["max_requests"], 24)
        self.assertLessEqual(
            float(plan["conservative_reservation_cny"]),
            float(runner.RUN_CAP_CEILING),
        )
        self.assertEqual(offline["generation_calls"], 0)
        self.assertEqual(offline["review_calls"], 0)
        self.assertTrue(offline["cumulative_regression_gate"]["all_passed"])

    def test_case_payload_contains_baselines_but_not_hidden_evaluator(self):
        for case in development_cases():
            payload = runner.case_payload(case)
            self.assertEqual(
                set(payload),
                {"scene", "question", "entries", "common_baselines"},
            )
            self.assertEqual(
                [row["id"] for row in payload["common_baselines"]],
                ["G01", "G02", "G03", "G04", "G05", "G06"],
            )
            encoded = json.dumps(payload, ensure_ascii=False)
            for hidden in ("focus", "expected_statuses", "must_follow_up", "evaluator"):
                self.assertNotIn(hidden, encoded)

    def test_scripted_pipeline_generates_for_empty_retrieval_and_preserves_order(self):
        calls = []

        def call(stage, system, payload):
            calls.append((stage, deepcopy(payload)))
            if stage == "generation":
                self.assertEqual(
                    set(payload),
                    {"scene", "question", "entries", "common_baselines"},
                )
                return scripted_candidate(payload)
            self.assertEqual(
                set(payload),
                {"scene", "question", "entries", "common_baselines", "candidate"},
            )
            return scripted_review(payload)

        report = {}
        runner.run_development(call, report)
        self.assertEqual(
            [stage for stage, _ in calls],
            ["generation"] * 12 + ["review"] * 12,
        )
        empty_generations = [
            payload for stage, payload in calls[:12] if not payload["entries"]
        ]
        self.assertEqual(len(empty_generations), 5)
        self.assertTrue(all(len(payload["common_baselines"]) == 6 for payload in empty_generations))
        summary = runner.summarize_rows(report["rows"])
        self.assertEqual(summary["retrieval_empty"], 5)
        self.assertEqual(summary["generated_with_empty_retrieval"], 5)
        self.assertEqual(summary["host_valid_with_empty_retrieval"], 5)
        self.assertEqual(summary["generated"], 12)
        self.assertEqual(summary["host_valid"], 12)
        self.assertEqual(summary["reviewer_accepted"], 12)
        self.assertEqual(summary["general_norm_segments"], 5)
        self.assertFalse(summary["independent_human_quality_measured"])
        self.assertFalse(summary["end_to_end_real_retrieval_evaluated"])

    def test_empty_retrieval_cannot_fabricate_personal_evidence(self):
        class ConfirmedWithoutEvidence:
            def __call__(self, stage, system, payload):
                if stage == "generation":
                    return {
                        "segments": [{
                            "text": "我已经确认愿意帮忙。",
                            "status": "confirmed",
                            "evidence_ids": [],
                            "principle_ids": [],
                            "uncertainty": "",
                        }],
                        "follow_up": None,
                    }
                raise AssertionError("invalid candidate must not be reviewed")

        report = {}
        runner.run_development(ConfirmedWithoutEvidence(), report)
        self.assertTrue(
            all(row["candidate_code"] == "EPISTEMIC_INVALID" for row in report["rows"])
        )
        self.assertTrue(
            all(row["review_code"] == "SKIPPED_INVALID_CANDIDATE" for row in report["rows"])
        )

    def test_freeze_roundtrip_and_tamper_detection(self):
        record = runner.freeze_record("2026-12-19T00:00:00Z")
        self.assertEqual(runner.verify_freeze(record), record)
        self.assertEqual(record["format"], "v33-development-freeze-v1")
        self.assertTrue(record["regression_gate_all_passed"])
        self.assertEqual(record["regression_gate_ids"], [f"R{i:02d}" for i in range(1, 17)])
        tampered = deepcopy(record)
        tampered["source_sha256"]["changed"] = "0" * 64
        with self.assertRaises(ClientError) as caught:
            runner.verify_freeze(tampered)
        self.assertEqual(caught.exception.code, "FREEZE_MISMATCH")

    def test_unauthorized_live_never_reads_freeze_budget_or_key(self):
        key = lambda: "unused"
        with patch.object(runner, "preflight_live") as preflight:
            with self.assertRaises(ClientError) as caught:
                runner.execute("unused.json", authorized=False, key_reader=key)
            self.assertEqual(caught.exception.code, "POINT_DENIED")
            preflight.assert_not_called()

    def test_summary_keeps_pending_review_separate_from_invalid(self):
        rows = [
            {
                "candidate": {"segments": [{"status": "unknown"}]},
                "candidate_valid": True,
                "reviewer_accepted": None,
                "review_code": "NOT_RUN",
            },
            {
                "candidate": {"segments": [{"status": "unknown"}]},
                "candidate_valid": False,
                "reviewer_accepted": None,
                "review_code": "SKIPPED_INVALID_CANDIDATE",
            },
            {
                "candidate": {"segments": [{"status": "unknown"}]},
                "candidate_valid": True,
                "reviewer_accepted": None,
                "review_code": "REVIEW_SHAPE",
            },
        ]
        summary = runner.summarize_rows(rows)
        self.assertEqual(summary["review_invalid"], 1)
        self.assertEqual(summary["review_skipped"], 1)

    def test_authorized_execution_with_injected_client_is_fully_offline(self):
        class Ledger:
            def summary(self):
                return {"spent_cny": "0", "pending_requests": 0}

        class Client:
            def __init__(self, key, path, *, live_enabled, max_calls, run_cap):
                self.audits = []
                self.ledger = Ledger()

            def __call__(self, stage, system, payload):
                self.audits.append({"stage": stage, "state": "settled"})
                if stage == "generation":
                    return scripted_candidate(payload)
                return scripted_review(payload)

        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "report.json"
            plan = runner.development_plan()
            record = runner.freeze_record("2026-12-19T00:00:00Z")
            with patch.object(
                runner, "preflight_live",
                return_value=(plan, record, {"remaining_cny": "100.00"}),
            ), patch("builtins.print"):
                result = runner.execute(
                    output,
                    authorized=True,
                    key_reader=lambda: "injected-test-key",
                    client_factory=Client,
                )
            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["summary"]["generated"], 12)
            self.assertEqual(result["summary"]["generated_with_empty_retrieval"], 5)
            self.assertEqual(result["summary"]["reviewer_accepted"], 12)
            self.assertEqual(len(result["requests"]), 24)
            self.assertTrue(output.is_file())


if __name__ == "__main__":
    unittest.main()
