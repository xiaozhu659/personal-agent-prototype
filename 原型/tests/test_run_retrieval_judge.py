from __future__ import annotations

from decimal import Decimal
import io
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.request
from contextlib import redirect_stdout

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_retrieval_judge as runner
from deepseek_client import (
    BUDGET_CNY, BudgetLedger, DOCUMENTATION_CHECKED_AT, DOCUMENTED_VERSION_MAPPING,
    FINGERPRINT_RETURNED, MODEL, POLICY_FINGERPRINT,
)
from profile_fields import SCENE


def synthetic_dataset(path: Path) -> Path:
    data = {
        "version": "reranker-runner-synthetic-v1",
        "purpose": "reranker_development_diagnostic_only",
        "synthetic_only": True,
        "entries": [
            {
                "id": "R4T-E01",
                "content": "虚构候选条目甲",
                "scene": SCENE,
                "category": "偏好",
                "status": "用户确认",
                "condition": "",
            }
        ],
        "cases": [
            {
                "id": "R4T-Q01",
                "question": "抽象事项的范围应如何确定？",
                "category": "全部",
                "status": "全部",
                "active_condition": "",
                "expected_ids": ["R4T-E01"],
            }
        ],
    }
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def spent_ledger(path: Path, amount: str) -> None:
    state = {
        "policy": POLICY_FINGERPRINT,
        "budget_cny": str(BUDGET_CNY),
        "spent_cny": amount,
        "reserved_cny": "0",
        "blocked": "",
        "calls": [{
            "at": "2026-12-07T00:00:00+00:00",
            "requested_model_alias": MODEL,
            "response_model_alias": MODEL,
            "documented_version_mapping": DOCUMENTED_VERSION_MAPPING,
            "version_mapping_checked_at": DOCUMENTATION_CHECKED_AT,
            "deployed_version": "未核实",
            "system_fingerprint": FINGERPRINT_RETURNED,
            "prompt_tokens": 1,
            "completion_tokens": 1,
            "estimated_cny_at_ceiling": amount,
        }],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")


def pilot_ledger(path: Path, *, base: str, spent: str, reserved: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "blocked": "",
        "base_spent_cny": base,
        "spent_cny": spent,
        "reserved_cny": reserved,
    }, ensure_ascii=False), encoding="utf-8")


class FakeProvider:
    def embed_query(self, _text):
        return [1.0, 0.0]

    def embed_documents(self, texts):
        return [[1.0, 0.0] for _text in texts]


class FakeJudge:
    def __init__(self) -> None:
        self.payload = None
        self.last_metadata = {
            "prompt_tokens": 11,
            "completion_tokens": 4,
            "request_state": "settled",
            "candidate_status": "valid",
        }

    def judge(self, payload: dict) -> str:
        self.payload = payload
        judgments = []
        for row in payload["candidates"]:
            judgments.append({
                "id": row["id"],
                "support": "直接支持",
                "condition": "无条件",
                "condition_basis": row["condition"],
                "condition_quote": "",
                "reason": "抽象候选能够回答题面",
            })
        return json.dumps(
            {"judgments": judgments, "jointly_sufficient": False},
            ensure_ascii=False,
        )


class RetrievalJudgeRunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.dataset = synthetic_dataset(self.root / "dataset.json")
        self.appdata = self.root / "appdata"

    def test_default_dry_run_does_not_load_models_prompt_or_network(self):
        output = io.StringIO()
        with (
            patch.object(runner, "_appdata_dir", return_value=self.appdata),
            patch.object(
                runner, "load_local_retrieval_provider",
                side_effect=AssertionError("models must not load"),
            ),
            patch.object(runner, "input", side_effect=AssertionError("confirmation")),
            patch.object(runner.getpass, "getpass",
                         side_effect=AssertionError("secret prompt")),
            patch.object(socket, "socket", side_effect=AssertionError("socket")),
            patch.object(socket, "create_connection",
                         side_effect=AssertionError("connect")),
            patch.object(socket, "getaddrinfo", side_effect=AssertionError("dns")),
            patch.object(urllib.request, "urlopen",
                         side_effect=AssertionError("network")),
            redirect_stdout(output),
        ):
            result = runner.main(["--dataset", str(self.dataset)])

        self.assertEqual(result, 0)
        text = output.getvalue()
        self.assertIn("mode=dry-run", text)
        self.assertIn("planned_requests=1", text)
        self.assertIn("candidate_limit=8", text)
        self.assertIn("estimated_upper_cny=", text)
        self.assertIn("model_loaded=no", text)
        self.assertIn("api_requests=0", text)
        self.assertIn("fields=question,candidates[].id", text)

    def test_case_limit_reduces_dry_run_plan(self):
        data = json.loads(self.dataset.read_text(encoding="utf-8"))
        data["cases"].append(dict(data["cases"][0], id="R4T-Q02"))
        self.dataset.write_text(
            json.dumps(data, ensure_ascii=False), encoding="utf-8",
        )
        output = io.StringIO()
        with (
            patch.object(runner, "_appdata_dir", return_value=self.appdata),
            redirect_stdout(output),
        ):
            result = runner.main([
                "--dataset", str(self.dataset), "--limit", "1",
            ])

        self.assertEqual(result, 0)
        self.assertIn("planned_requests=1", output.getvalue())

    def test_live_cancellation_happens_before_model_or_key_access(self):
        output = io.StringIO()
        with (
            patch.object(runner, "_appdata_dir", return_value=self.appdata),
            patch.object(runner, "external_settings_disabled", return_value=True),
            patch.object(runner, "input", return_value="NO"),
            patch.object(
                runner, "load_local_retrieval_provider",
                side_effect=AssertionError("models must not load"),
            ),
            patch.object(runner.getpass, "getpass",
                         side_effect=AssertionError("secret prompt")),
            patch.object(
                runner, "DeepSeekRetrievalJudge",
                side_effect=AssertionError("adapter must not construct"),
            ),
            redirect_stdout(output),
        ):
            result = runner.main(["--live", "--dataset", str(self.dataset)])

        self.assertEqual(result, 1)
        self.assertIn("live_status=cancelled api_requests=0", output.getvalue())

    def test_budget_limits_are_checked_before_live_confirmation(self):
        stage_snapshot = runner.LedgerSnapshot(
            stage_used_cny=Decimal("19.9999"),
            cumulative_used_cny=Decimal("20"),
            stage_remaining_cny=Decimal("0.0001"),
            cumulative_remaining_cny=Decimal("80"),
        )
        with (
            patch.object(runner, "_appdata_dir", return_value=self.appdata),
            patch.object(runner, "external_settings_disabled", return_value=True),
            patch.object(runner, "_ledger_snapshot", return_value=stage_snapshot),
            patch.object(runner, "input",
                         side_effect=AssertionError("confirmation")),
            patch.object(runner.getpass, "getpass",
                         side_effect=AssertionError("secret prompt")),
            patch.object(
                runner, "load_local_retrieval_provider",
                side_effect=AssertionError("models must not load"),
            ),
            redirect_stdout(io.StringIO()),
        ):
            result = runner.main(["--live", "--dataset", str(self.dataset)])

        self.assertEqual(result, 1)

    def test_existing_stage_ledger_is_read_and_can_block_live(self):
        ledger_path = self.appdata / "retrieval_judge_budget_ledger.json"
        spent_ledger(ledger_path, "20")
        output = io.StringIO()
        with (
            patch.object(runner, "_appdata_dir", return_value=self.appdata),
            patch.object(runner, "external_settings_disabled", return_value=True),
            patch.object(runner, "input",
                         side_effect=AssertionError("confirmation")),
            patch.object(runner.getpass, "getpass",
                         side_effect=AssertionError("secret prompt")),
            redirect_stdout(output),
        ):
            result = runner.main(["--live", "--dataset", str(self.dataset)])

        self.assertEqual(result, 1)
        self.assertIn("BUDGET_STAGE_LIMIT", output.getvalue())

    def test_live_fake_judge_writes_only_safe_metadata(self):
        fake = FakeJudge()
        output = io.StringIO()
        report_path = self.root / "report.json"
        with (
            patch.object(runner, "_appdata_dir", return_value=self.appdata),
            patch.object(runner, "external_settings_disabled", return_value=True),
            patch.object(runner, "input", return_value="LIVE"),
            patch.object(runner.getpass, "getpass",
                         return_value="fictional-hidden-key"),
            patch.object(
                runner, "load_local_retrieval_provider",
                return_value=FakeProvider(),
            ),
            patch.object(runner, "DeepSeekRetrievalJudge", return_value=fake),
            redirect_stdout(output),
        ):
            result = runner.main([
                "--live", "--dataset", str(self.dataset),
                "--output", str(report_path),
            ])

        self.assertEqual(result, 0)
        self.assertIn("run_status=completed", output.getvalue())
        self.assertEqual(fake.payload["question"], "抽象事项的范围应如何确定？")
        self.assertEqual(
            set(fake.payload),
            {"question", "candidates"},
        )
        self.assertTrue(all(
            set(row) == {"id", "status", "category", "condition", "content"}
            for row in fake.payload["candidates"]
        ))
        report_text = report_path.read_text(encoding="utf-8")
        log_path = self.appdata / "retrieval_judge_v4_runs.jsonl"
        log_text = log_path.read_text(encoding="utf-8")
        for text in (report_text, log_text):
            self.assertNotIn("fictional-hidden-key", text)
            self.assertNotIn("虚构候选条目甲", text)
            self.assertNotIn("抽象候选能够回答题面", text)
            self.assertIn("R4T-E01", text)
        report = json.loads(report_text)
        self.assertEqual(report["evaluation"]["exact_cases"], 1)
        self.assertEqual(report["runtime"]["external_network_requests"], 1)

    def test_budget_helper_reports_both_cap_failures(self):
        stage_snapshot = runner.LedgerSnapshot(
            stage_used_cny=Decimal("19"),
            cumulative_used_cny=Decimal("10"),
            stage_remaining_cny=Decimal("1"),
            cumulative_remaining_cny=Decimal("90"),
        )
        cumulative_snapshot = runner.LedgerSnapshot(
            stage_used_cny=Decimal("0"),
            cumulative_used_cny=Decimal("99"),
            stage_remaining_cny=Decimal("20"),
            cumulative_remaining_cny=Decimal("1"),
        )
        with self.assertRaisesRegex(
            runner.RetrievalJudgeRunError, "20 CNY",
        ) as stage_error:
            runner._check_budget(stage_snapshot, Decimal("2"))
        self.assertEqual(stage_error.exception.code, "BUDGET_STAGE_LIMIT")
        with self.assertRaisesRegex(
            runner.RetrievalJudgeRunError, "100 CNY",
        ) as cumulative_error:
            runner._check_budget(cumulative_snapshot, Decimal("2"))
        self.assertEqual(
            cumulative_error.exception.code, "BUDGET_CUMULATIVE_LIMIT",
        )

    def test_ledger_snapshot_uses_pilot_base_without_adding_legacy_stage_c(self):
        current = self.appdata / "retrieval_judge_budget_ledger.json"
        spent_ledger(current, "0.25")
        spent_ledger(self.appdata / "stage_c_budget_ledger.json", "7")
        spent_ledger(self.appdata / "real_profile_pilot_budget_ledger.json", "0.5")
        pilot_ledger(
            self.appdata / "open_agent_pilot_budget_ledger.json",
            base="5", spent="2", reserved="1",
        )

        snapshot = runner._ledger_snapshot(current, self.appdata)

        self.assertEqual(snapshot.stage_used_cny, Decimal("0.25"))
        self.assertEqual(snapshot.cumulative_used_cny, Decimal("8.75"))

    def test_safe_case_record_logs_entry_statuses_without_content_or_reason(self):
        data = json.loads(self.dataset.read_text(encoding="utf-8"))
        entries = [runner._entry(row) for row in data["entries"]]
        plans, _skipped = runner._preview_batch(entries, data["cases"])
        plan = plans[0]
        result = runner.judge_candidates(
            plan.question, list(plan.candidates), FakeJudge(), seed=plan.seed,
        )

        record = runner._safe_case_record(plan, result, {
            "prompt_tokens": 11,
            "completion_tokens": 4,
            "request_state": "settled",
            "candidate_status": "valid",
        })

        self.assertEqual(
            record["candidate_entries"],
            [{"id": "R4T-E01", "status": "用户确认"}],
        )
        self.assertEqual(
            record["accepted_entries"],
            [{"id": "R4T-E01", "status": "用户确认"}],
        )
        self.assertEqual(record["gap_entries"], [])
        serialized = json.dumps(record, ensure_ascii=False)
        self.assertNotIn("虚构候选条目甲", serialized)
        self.assertNotIn("抽象候选能够回答题面", serialized)

    def test_high_sensitivity_entry_is_removed_before_judge_payload(self):
        data = json.loads(self.dataset.read_text(encoding="utf-8"))
        high = dict(data["entries"][0])
        high["id"] = "R4T-E02"
        high["content"] = "抽象高敏感候选"
        high["sensitivity"] = "高"
        low = dict(data["entries"][0])
        low["sensitivity"] = "低"
        data["entries"] = [high, low]
        data["cases"][0]["expected_ids"] = ["R4T-E01"]
        self.dataset.write_text(
            json.dumps(data, ensure_ascii=False), encoding="utf-8",
        )
        loaded = runner._load_dataset(self.dataset)
        entries = [runner._entry(row) for row in loaded["entries"]]

        plans, skipped = runner._actual_batch(
            entries, loaded["cases"], FakeProvider(),
        )

        self.assertEqual(skipped, [])
        self.assertEqual(
            [entry.id for entry in plans[0].candidates],
            ["R4T-E01"],
        )
        sent = json.dumps(plans[0].payload, ensure_ascii=False)
        self.assertNotIn("R4T-E02", sent)
        self.assertNotIn("抽象高敏感候选", sent)

    def test_evaluation_reports_format_pass_and_failures_separately(self):
        records = [
            {
                "expected_ids": ["A"],
                "accepted_ids": ["A"],
                "exact": True,
                "recall_missed_ids": [],
                "acceptance_missed_ids": [],
                "false_positive_ids": [],
                "gap_routed_ids": [],
                "judge_format_valid": True,
                "judge_legacy_fallback_allowed": True,
                "judge_code": "JUDGE_ACCEPTED",
            },
            {
                "expected_ids": ["B"],
                "accepted_ids": [],
                "exact": False,
                "recall_missed_ids": [],
                "acceptance_missed_ids": ["B"],
                "false_positive_ids": [],
                "gap_routed_ids": [],
                "judge_format_valid": False,
                "judge_legacy_fallback_allowed": False,
                "judge_code": "JUDGE_TECHNICAL_FAILURE",
            },
        ]

        summary = runner._evaluation_summary(records)

        self.assertEqual(summary["format"]["valid_cases"], 1)
        self.assertEqual(summary["format"]["failed_cases"], 1)
        self.assertEqual(summary["format"]["pass_rate"], 0.5)
        self.assertEqual(summary["format_valid_metrics"]["cases"], 1)
        self.assertEqual(
            summary["format_valid_metrics"]["acceptance_missed_items"], 0,
        )
        self.assertEqual(
            summary["judge_failures"]["by_judge_code"],
            {"JUDGE_TECHNICAL_FAILURE": 1},
        )

    def test_live_auto_settles_pending_reservation_without_extra_prompt(self):
        ledger_path = self.appdata / "retrieval_judge_budget_ledger.json"
        ledger = BudgetLedger(ledger_path)
        ledger.reserve(Decimal("1"), "fictional-pending")
        ledger.mark_attempt("fictional-pending")
        ledger.mark_pending("fictional-pending", "RESPONSE_UNVERIFIED")
        output = io.StringIO()
        with (
            patch.object(runner, "_appdata_dir", return_value=self.appdata),
            patch.object(runner, "external_settings_disabled", return_value=True),
            patch.object(runner, "input", return_value="LIVE") as confirmation,
            patch.object(runner.getpass, "getpass",
                         return_value="fictional-hidden-key"),
            patch.object(
                runner, "load_local_retrieval_provider",
                return_value=FakeProvider(),
            ),
            patch.object(runner, "DeepSeekRetrievalJudge", return_value=FakeJudge()),
            redirect_stdout(output),
        ):
            result = runner.main([
                "--live", "--dataset", str(self.dataset),
                "--output", str(self.root / "report.json"),
            ])

        self.assertEqual(result, 0)
        self.assertEqual(confirmation.call_count, 1)
        self.assertIn(
            "pending_reconciliation=settled_at_reserved_upper",
            output.getvalue(),
        )
        summary = BudgetLedger(ledger_path).summary()
        self.assertEqual(summary["status"], "ready")
        self.assertEqual(Decimal(summary["spent_cny"]), Decimal("1"))
        self.assertEqual(Decimal(summary["reserved_cny"]), Decimal("0"))

    def test_run_batch_prints_safe_adapter_diagnostic_without_logging_content(self):
        data = json.loads(self.dataset.read_text(encoding="utf-8"))
        entries = [runner._entry(row) for row in data["entries"]]
        plans, _skipped = runner._preview_batch(entries, data["cases"])

        class FailingJudge:
            last_metadata = {}

            def judge(self, _payload):
                raise runner.JudgeAdapterError(
                    "虚构失败",
                    code="RESPONSE_SHAPE_INVALID",
                    detail="http_status=200,type=str,str_len=42,wrapper_json=invalid",
                )

        log_path = self.appdata / "retrieval_judge_v4_runs.jsonl"
        output = io.StringIO()
        with (
            redirect_stdout(output),
            self.assertRaises(runner.JudgeAdapterError),
        ):
            runner._run_batch(plans, FailingJudge(), log_path)

        text = output.getvalue()
        self.assertIn("judge_error=RESPONSE_SHAPE_INVALID", text)
        self.assertIn("type=str", text)
        self.assertIn("wrapper_json=invalid", text)
        self.assertNotIn("虚构候选条目甲", text)
        self.assertFalse(log_path.exists())


if __name__ == "__main__":
    unittest.main()
