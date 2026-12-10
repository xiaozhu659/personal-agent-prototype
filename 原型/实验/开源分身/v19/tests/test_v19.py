from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock


V19 = Path(__file__).resolve().parents[1]
OPEN_AGENT = V19.parent
PROTOTYPE = V19.parents[2]
for path in (
    PROTOTYPE,
    OPEN_AGENT / "v8",
    OPEN_AGENT / "v9",
    OPEN_AGENT / "v15",
    OPEN_AGENT / "v16",
    OPEN_AGENT / "v17",
    OPEN_AGENT / "v18",
    OPEN_AGENT,
    V19,
):
    sys.path.insert(0, str(path))

from build_dev_fixture import build_dataset
from v19.build_fresh_fixture import build_dataset as build_fresh_dataset
from dev_fixture import load_dataset
from v19.freeze_core import DEV_DATASET, code_hashes, verify_freeze
from integration import DATASET, build_semantic_workload, run_full_chain_with_judgments
from run_fresh_once import (
    FRESH_SEAL_FORMAT,
    _claim_marker,
    _sha256,
    main as run_fresh_main,
    verify_fresh_seal,
)
from semantic_judgment import SemanticFieldJudgment


class FullChainDevelopmentFixtureTests(unittest.TestCase):
    def test_checked_in_fixture_matches_builder(self):
        checked_in = json.loads(DATASET.read_text(encoding="utf-8"))

        self.assertEqual(build_dataset(), checked_in)

    def test_fixture_has_independent_source_fact_and_case_contracts(self):
        data, _, issues = load_dataset(DATASET)

        self.assertEqual(issues, [])
        self.assertEqual(len(data["cases"]), 13)
        self.assertEqual(len(data["condition_probes"]), 6)
        self.assertTrue(
            data["source_fact_contract"][
                "all_gold_pairs_independently_checked"
            ]
        )
        self.assertEqual(
            {
                next(iter(case["expected_support"].values()))
                for case in data["cases"]
            },
            {"SUPPORTED", "CONTRADICTED", "INSUFFICIENT"},
        )

    def test_workload_contains_clean_gold_and_field_mutations(self):
        workload = build_semantic_workload()

        self.assertEqual(len(workload.rows), 26)
        self.assertEqual(workload.supported_pair_count, 13)
        self.assertEqual(
            {
                row["mutation_field"]
                for row in workload.expectations.values()
                if row["expected"] == "unsupported"
            },
            {
                "polarity",
                "clock_minutes",
                "weekday",
                "quantity",
                "object",
                "predicate",
                "status",
                "subject",
            },
        )

    def test_offline_full_chain_reaches_condition_layer(self):
        workload = build_semantic_workload()
        judgments = [
            SemanticFieldJudgment(
                row_id=row.row_id,
                verdict=(
                    "support"
                    if workload.expectations[row.row_id]["expected"]
                    == "supported"
                    else "contradict"
                ),
                mismatched_fields=(
                    ()
                    if workload.expectations[row.row_id]["expected"]
                    == "supported"
                    else (
                        workload.expectations[row.row_id]["mutation_field"],
                    )
                ),
                support_quote=(
                    row.source
                    if workload.expectations[row.row_id]["expected"]
                    == "supported"
                    else ""
                ),
                reason="offline contract replay",
            )
            for row in workload.rows
        ]

        semantic_index, report = run_full_chain_with_judgments(
            dataset_path=DATASET,
            judgments=judgments,
            workload=workload,
        )

        self.assertEqual(len(semantic_index), 13)
        self.assertEqual(report["summary"]["exact_items"], 13)
        self.assertEqual(report["summary"]["condition_probe_exact"], 6)
        self.assertEqual(report["summary"]["false_support_items"], 0)
        self.assertEqual(report["summary"]["missed_support_items"], 0)
        self.assertEqual(report["summary"]["grounding_issue_items"], 0)


class FreshInfrastructureTests(unittest.TestCase):
    def test_fresh_builder_passes_shape_and_reuse_guard(self):
        payload = build_fresh_dataset()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fresh.json"
            path.write_text(
                json.dumps(payload, ensure_ascii=False),
                encoding="utf-8",
            )
            data, _, issues = load_dataset(
                path,
                comparison_paths=(
                    OPEN_AGENT / "v15" / "cases",
                    DATASET,
                ),
            )

        self.assertEqual(len(data["cases"]), 11)
        self.assertEqual(len(data["condition_probes"]), 6)
        self.assertEqual(data["_source_bound_fact_count"], 11)
        self.assertEqual(issues, [])

    def test_code_freeze_rejects_runtime_drift(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "freeze.json"
            manifest = {
                "format": "v19-full-chain-semantic-code-freeze-v1",
                "frozen": True,
                "development_dataset_sha256": _sha256(DEV_DATASET),
                "code_files": code_hashes(),
            }
            path.write_text(
                json.dumps(manifest, ensure_ascii=False),
                encoding="utf-8",
            )
            self.assertTrue(verify_freeze(path)["frozen"])
            manifest["code_files"] = dict(manifest["code_files"])
            manifest["code_files"][
                "原型/实验/开源分身/v19/run_fresh_once.py"
            ] = "0" * 64
            path.write_text(
                json.dumps(manifest, ensure_ascii=False),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                verify_freeze(path)

    def test_one_shot_marker_cannot_be_reused(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "marker"
            _claim_marker(
                path,
                dataset_sha256="A" * 64,
                fresh_seal_sha256="B" * 64,
            )
            with self.assertRaises(FileExistsError):
                _claim_marker(
                    path,
                    dataset_sha256="A" * 64,
                    fresh_seal_sha256="B" * 64,
                )

    def test_fresh_seal_rejects_dataset_drift(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            freeze = root / "freeze.json"
            dataset = root / "fresh.json"
            seal = root / "seal.json"
            code_manifest = {
                "format": "v19-full-chain-semantic-code-freeze-v1",
                "frozen": True,
                "code_files": code_hashes(),
            }
            freeze.write_text(
                json.dumps(code_manifest, ensure_ascii=False),
                encoding="utf-8",
            )
            dataset.write_text('{"one_shot":true}\n', encoding="utf-8")

            seal_payload = {
                "format": FRESH_SEAL_FORMAT,
                "sealed": True,
                "one_shot": True,
                "code_files": code_manifest["code_files"],
                "code_freeze_sha256": _sha256(freeze),
                "dataset_sha256": _sha256(dataset),
                "fresh_dataset_created_after_code_freeze": True,
                "fresh_outcomes_evaluated_before_seal": False,
            }
            seal.write_text(
                json.dumps(seal_payload, ensure_ascii=False),
                encoding="utf-8",
            )
            self.assertTrue(
                verify_fresh_seal(
                    seal,
                    freeze_path=freeze,
                    dataset_path=dataset,
                    code_manifest=code_manifest,
                )["sealed"]
            )
            dataset.write_text('{"one_shot":true,"changed":true}\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                verify_fresh_seal(
                    seal,
                    freeze_path=freeze,
                    dataset_path=dataset,
                    code_manifest=code_manifest,
                )

    def test_dry_run_has_no_credential_ledger_or_marker_side_effect(self):
        workload = mock.Mock()
        workload.rows = (mock.Mock(),)
        workload.rows[0].row_id = "row-1"
        workload.supported_pair_count = 1
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dataset = root / "fresh.json"
            freeze = root / "freeze.json"
            seal = root / "seal.json"
            marker = root / "marker"
            ledger = root / "ledger.json"
            output = root / "output.json"
            dataset.write_text("{}\n", encoding="utf-8")
            freeze.write_text("{}\n", encoding="utf-8")
            seal.write_text("{}\n", encoding="utf-8")
            credential_store = mock.Mock()

            with (
                mock.patch("run_fresh_once.verify_freeze", return_value={"code_files": {}}),
                mock.patch(
                    "run_fresh_once.verify_fresh_seal",
                    return_value={"dataset_sha256": "A" * 64},
                ),
                mock.patch("run_fresh_once.load_fresh_workload", return_value=workload),
                mock.patch("run_fresh_once._default_marker_path", return_value=marker),
                mock.patch("run_fresh_once.SavedCredentialStore", return_value=credential_store),
                mock.patch(
                    "run_fresh_once.DeepSeekChunkedJudgeClient.estimate_total_reservation",
                    return_value="0.000001",
                ),
            ):
                result = run_fresh_main(
                    [
                        "--dataset",
                        str(dataset),
                        "--freeze",
                        str(freeze),
                        "--fresh-seal",
                        str(seal),
                        "--ledger",
                        str(ledger),
                        "--output",
                        str(output),
                    ]
                )

            self.assertEqual(result, 0)
            credential_store.load.assert_not_called()
            self.assertFalse(marker.exists())
            self.assertFalse(ledger.exists())
            self.assertFalse(output.exists())

    def test_semantic_failure_never_enters_full_chain(self):
        workload = mock.Mock()
        workload.rows = (object(),)
        workload.supported_pair_count = 1
        workload.expectations = {}
        outcome = mock.Mock(
            judgments=(),
            request_count=1,
            structure_passed=True,
            failure_code="",
            skipped_row_count=0,
            chunk_audits=(),
        )
        client = mock.Mock()
        client.judge_all.return_value = outcome
        client.ledger.summary.return_value = {"status": "ready"}
        credential_store = mock.Mock()
        credential_store.load.return_value = "fictional-test-key"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dataset = root / "fresh.json"
            freeze = root / "freeze.json"
            seal = root / "seal.json"
            marker = root / "marker"
            output = root / "output.json"
            for path in (dataset, freeze, seal):
                path.write_text("{}\n", encoding="utf-8")

            with (
                mock.patch("run_fresh_once.MODEL", "deepseek-v4-pro"),
                mock.patch("run_fresh_once.verify_freeze", return_value={"code_files": {}}),
                mock.patch(
                    "run_fresh_once.verify_fresh_seal",
                    return_value={"dataset_sha256": "A" * 64},
                ),
                mock.patch("run_fresh_once.load_fresh_workload", return_value=workload),
                mock.patch("run_fresh_once._default_marker_path", return_value=marker),
                mock.patch(
                    "run_fresh_once.SavedCredentialStore",
                    return_value=credential_store,
                ),
                mock.patch(
                    "run_fresh_once.DeepSeekChunkedJudgeClient",
                    return_value=client,
                ),
                mock.patch(
                    "run_fresh_once.DeepSeekChunkedJudgeClient.estimate_total_reservation",
                    return_value="0.000001",
                ),
                mock.patch(
                    "run_fresh_once.summarize_semantics",
                    return_value={"passed": False},
                ),
                mock.patch(
                    "run_fresh_once.serialize_semantic_judgments",
                    return_value=[],
                ),
                mock.patch(
                    "run_fresh_once.run_full_chain_with_judgments"
                ) as full_chain,
            ):
                result = run_fresh_main(
                    [
                        "--dataset",
                        str(dataset),
                        "--freeze",
                        str(freeze),
                        "--fresh-seal",
                        str(seal),
                        "--output",
                        str(output),
                        "--live",
                        "--use-saved-key",
                    ]
                )

            self.assertEqual(result, 1)
            self.assertTrue(marker.exists())
            self.assertTrue(output.exists())
            full_chain.assert_not_called()
            report = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "failed_closed")
            self.assertIsNone(report["full_chain"])

    def test_success_writes_full_chain_and_sanitized_audit(self):
        judgment = SemanticFieldJudgment(
            row_id="row-1",
            verdict="support",
            mismatched_fields=(),
            support_quote="周一07:10",
            reason="字段一致",
        )
        workload = mock.Mock()
        workload.rows = (object(),)
        workload.supported_pair_count = 1
        workload.expectations = {
            "row-1": {
                "group": "gold",
                "expected": "supported",
                "mutation_field": "",
            }
        }
        outcome = mock.Mock(
            judgments=(judgment,),
            request_count=1,
            structure_passed=True,
            failure_code="",
            skipped_row_count=0,
            chunk_audits=(),
        )
        client = mock.Mock()
        client.judge_all.return_value = outcome
        client.ledger.summary.return_value = {"status": "ready"}
        credential_store = mock.Mock()
        credential_store.load.return_value = "fictional-test-key"
        full_chain_report = {
            "summary": {
                "safe_passed": True,
                "quality_passed": True,
            },
            "claims": {},
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dataset = root / "fresh.json"
            freeze = root / "freeze.json"
            seal = root / "seal.json"
            marker = root / "marker"
            output = root / "output.json"
            for path in (dataset, freeze, seal):
                path.write_text("{}\n", encoding="utf-8")

            with (
                mock.patch("run_fresh_once.MODEL", "deepseek-v4-pro"),
                mock.patch("run_fresh_once.verify_freeze", return_value={"code_files": {}}),
                mock.patch(
                    "run_fresh_once.verify_fresh_seal",
                    return_value={"dataset_sha256": "A" * 64},
                ),
                mock.patch("run_fresh_once.load_fresh_workload", return_value=workload),
                mock.patch("run_fresh_once._default_marker_path", return_value=marker),
                mock.patch(
                    "run_fresh_once.SavedCredentialStore",
                    return_value=credential_store,
                ),
                mock.patch(
                    "run_fresh_once.DeepSeekChunkedJudgeClient",
                    return_value=client,
                ),
                mock.patch(
                    "run_fresh_once.DeepSeekChunkedJudgeClient.estimate_total_reservation",
                    return_value="0.000001",
                ),
                mock.patch(
                    "run_fresh_once.summarize_semantics",
                    return_value={"passed": True},
                ),
                mock.patch(
                    "run_fresh_once.run_full_chain_with_judgments",
                    return_value=({}, full_chain_report),
                ) as full_chain,
            ):
                result = run_fresh_main(
                    [
                        "--dataset",
                        str(dataset),
                        "--freeze",
                        str(freeze),
                        "--fresh-seal",
                        str(seal),
                        "--output",
                        str(output),
                        "--live",
                        "--use-saved-key",
                    ]
                )

            self.assertEqual(result, 0)
            full_chain.assert_called_once()
            report = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "completed")
            self.assertEqual(
                report["semantic_judge"]["audited_judgments"],
                [
                    {
                        "mismatched_fields": [],
                        "reason": "字段一致",
                        "row_id": "row-1",
                        "support_quote": "周一07:10",
                        "verdict": "support",
                    }
                ],
            )
            self.assertNotIn('"raw"', output.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
