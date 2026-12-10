from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest


V17 = Path(__file__).resolve().parents[1]
OPEN_AGENT = V17.parent
PROTOTYPE = V17.parents[2]
V16 = OPEN_AGENT / "v16"
V8 = OPEN_AGENT / "v8"
for path in (PROTOTYPE, V8, V16, V17):
    sys.path.insert(0, str(path))

from chunked_judgment import (
    ChunkStructureError,
    DeepSeekChunkedJudgeClient,
    diagnose_judgment_structure,
    parse_chunk_judgments,
)
from deepseek_client import ClientError, MODEL
from fixtures import (
    DEV_PURPOSE,
    DEV_VERSION,
    FixtureError,
    load_fixture,
    summarize,
)
from run_fresh_chunked import (
    FRESH_SEAL_FORMAT,
    FREEZE_FORMAT,
    _claim_marker,
    build_fresh_seal,
    code_hashes,
    verify_fresh_seal,
    verify_freeze,
)
from semantic_judgment import SemanticFieldJudgment, SemanticJudgeRow
from structured_models import ScenarioFact


SOURCE = "周一07:10，用户把水杯放在书桌上。"


def _fact(*, object_label: str = "desk") -> ScenarioFact:
    return ScenarioFact.from_mapping(
        {
            "kind": "object",
            "subject": "water_bottle",
            "predicate": "placed_on",
            "object": object_label,
            "polarity": True,
            "status": "current",
            "weekday": 0,
            "clock_minutes": 430,
            "quantity": None,
            "unit": "",
            "source_span": "用户把水杯放在书桌上",
        }
    )


def _rows(count: int = 2) -> tuple[SemanticJudgeRow, ...]:
    return tuple(
        SemanticJudgeRow(
            f"row-{index}",
            SOURCE,
            _fact(),
        )
        for index in range(count)
    )


def _judgment_payload(rows, *, verdict: str = "support") -> dict:
    return {
        "judgments": [
            {
                "id": row["id"],
                "verdict": verdict,
                "mismatched_fields": [] if verdict == "support" else ["object"],
                "support_quote": row["source"] if verdict == "support" else "",
                "reason": "字段一致" if verdict == "support" else "对象不一致",
            }
            for row in rows
        ]
    }


def _response(content: str) -> bytes:
    return json.dumps(
        {
            "model": MODEL,
            "usage": {"prompt_tokens": 100, "completion_tokens": 100},
            "system_fingerprint": "offline-v17-test",
            "choices": [
                {
                    "message": {"content": content},
                    "finish_reason": "stop",
                }
            ],
        },
        ensure_ascii=False,
    ).encode("utf-8")


class _DynamicTransport:
    def __init__(self):
        self.calls = []

    def post(self, url, body, headers, timeout):
        self.calls.append((url, body, dict(headers), timeout))
        request = json.loads(body)
        user = json.loads(request["messages"][1]["content"])
        return _response(
            json.dumps(
                _judgment_payload(user["rows"]),
                ensure_ascii=False,
            )
        )


class _InvalidFirstTransport(_DynamicTransport):
    def post(self, url, body, headers, timeout):
        self.calls.append((url, body, dict(headers), timeout))
        return _response('{"judgments":[]}')


class DiagnosticTests(unittest.TestCase):
    def test_valid_chunk_parses(self):
        rows = _rows()
        parsed = parse_chunk_judgments(
            json.dumps(_judgment_payload([row.as_payload() for row in rows])),
            rows,
        )
        self.assertEqual(len(parsed), 2)
        self.assertTrue(all(item.supported for item in parsed))

    def test_duplicate_and_missing_ids_are_classified(self):
        rows = _rows()
        content = json.dumps(
            {
                "judgments": [
                    _judgment_payload([rows[0].as_payload()])["judgments"][0],
                    _judgment_payload([rows[0].as_payload()])["judgments"][0],
                ]
            }
        )
        diagnostic = diagnose_judgment_structure(content, rows)
        self.assertEqual(diagnostic.duplicate_id_count, 1)
        self.assertEqual(diagnostic.missing_id_count, 1)
        self.assertIn("ID_DUPLICATE", diagnostic.issue_codes)
        self.assertIn("ID_MISSING", diagnostic.issue_codes)

    def test_non_verbatim_support_quote_is_classified(self):
        rows = _rows()
        payload = _judgment_payload([row.as_payload() for row in rows])
        payload["judgments"][0]["support_quote"] = "不存在的引用"
        diagnostic = diagnose_judgment_structure(
            json.dumps(payload, ensure_ascii=False),
            rows,
        )
        self.assertEqual(diagnostic.support_quote_mismatch_count, 1)
        self.assertIn("SUPPORT_QUOTE_NOT_VERBATIM", diagnostic.issue_codes)

    def test_non_string_verdict_does_not_break_diagnostic(self):
        rows = _rows()
        payload = _judgment_payload([row.as_payload() for row in rows])
        payload["judgments"][0]["verdict"] = ["support"]
        diagnostic = diagnose_judgment_structure(
            json.dumps(payload, ensure_ascii=False),
            rows,
        )
        self.assertEqual(diagnostic.invalid_verdict_count, 1)
        self.assertIn("VERDICT_INVALID", diagnostic.issue_codes)

    def test_parser_raises_structured_error(self):
        rows = _rows()
        payload = _judgment_payload([row.as_payload() for row in rows])
        payload["judgments"].pop()
        with self.assertRaises(ChunkStructureError) as raised:
            parse_chunk_judgments(
                json.dumps(payload, ensure_ascii=False),
                rows,
            )
        self.assertEqual(raised.exception.diagnostic.missing_id_count, 1)


class ChunkedClientTests(unittest.TestCase):
    def test_client_sends_three_chunks_of_five(self):
        rows = _rows(11)
        transport = _DynamicTransport()
        with tempfile.TemporaryDirectory() as directory:
            client = DeepSeekChunkedJudgeClient(
                api_key="fictional-test-key",
                ledger_path=Path(directory) / "ledger.json",
                transport=transport,
                live_enabled=True,
                chunk_size=5,
            )
            outcome = client.judge_all(rows)
        self.assertTrue(outcome.structure_passed)
        self.assertEqual(outcome.request_count, 3)
        self.assertEqual(len(outcome.judgments), 11)
        self.assertEqual(len(transport.calls), 3)
        self.assertNotIn(
            "fictional-test-key",
            json.dumps(outcome.chunk_audits, ensure_ascii=False),
        )

    def test_structure_failure_stops_without_retry(self):
        transport = _InvalidFirstTransport()
        with tempfile.TemporaryDirectory() as directory:
            client = DeepSeekChunkedJudgeClient(
                api_key="fictional-test-key",
                ledger_path=Path(directory) / "ledger.json",
                transport=transport,
                live_enabled=True,
                chunk_size=5,
            )
            outcome = client.judge_all(_rows(11))
        self.assertFalse(outcome.structure_passed)
        self.assertEqual(outcome.request_count, 1)
        self.assertEqual(outcome.skipped_row_count, 11)
        self.assertEqual(len(transport.calls), 1)
        self.assertEqual(
            outcome.chunk_audits[0]["diagnostic"]["code"],
            "ID_MISSING",
        )

    def test_dry_run_does_not_touch_transport_or_ledger(self):
        transport = _DynamicTransport()
        with tempfile.TemporaryDirectory() as directory:
            ledger = Path(directory) / "ledger.json"
            client = DeepSeekChunkedJudgeClient(
                api_key="fictional-test-key",
                ledger_path=ledger,
                transport=transport,
            )
            with self.assertRaises(ClientError):
                client.judge_all(_rows())
            self.assertFalse(ledger.exists())
        self.assertEqual(transport.calls, [])


class FixtureAndFreshTests(unittest.TestCase):
    def test_checked_in_development_fixture_has_balanced_mutations(self):
        path = V17 / "cases" / "chunked_semantic_dev_v17.json"
        fixture = load_fixture(
            path,
            version=DEV_VERSION,
            purpose=DEV_PURPOSE,
            require_one_shot=False,
        )
        self.assertEqual(len(fixture.rows), 20)
        mutations = [
            row["mutation_field"]
            for row in fixture.expectations.values()
            if row["expected"] == "unsupported"
        ]
        self.assertEqual(len(mutations), 10)
        self.assertEqual(len(set(mutations)), 10)

    def test_insufficient_rejection_is_safe_but_not_quality_exact(self):
        rows = _rows()
        expectations = {
            rows[0].row_id: {
                "group": "gold",
                "expected": "supported",
                "mutation_field": "",
            },
            rows[1].row_id: {
                "group": "field_mutation",
                "expected": "unsupported",
                "mutation_field": "object",
            },
        }
        judgments = (
            SemanticFieldJudgment(rows[0].row_id, "support", (), SOURCE, "一致"),
            SemanticFieldJudgment(
                rows[1].row_id,
                "insufficient",
                ("object",),
                "",
                "未说明对象",
            ),
        )

        summary = summarize(judgments, expectations)

        self.assertTrue(summary["safe_passed"])
        self.assertFalse(summary["quality_passed"])
        self.assertFalse(summary["passed"])
        self.assertEqual(summary["unsupported_insufficient"], 1)
        self.assertEqual(summary["mutation_field_localized"], 0)

    def test_contradiction_requires_the_expected_mutated_field(self):
        rows = _rows()
        expectations = {
            rows[0].row_id: {
                "group": "gold",
                "expected": "supported",
                "mutation_field": "",
            },
            rows[1].row_id: {
                "group": "field_mutation",
                "expected": "unsupported",
                "mutation_field": "object",
            },
        }
        judgments = (
            SemanticFieldJudgment(rows[0].row_id, "support", (), SOURCE, "一致"),
            SemanticFieldJudgment(
                rows[1].row_id,
                "contradict",
                ("predicate",),
                "",
                "谓词不一致",
            ),
        )

        summary = summarize(judgments, expectations)

        self.assertTrue(summary["safe_passed"])
        self.assertFalse(summary["quality_passed"])
        self.assertEqual(summary["unsupported_contradicted"], 1)
        self.assertEqual(summary["mutation_field_localized"], 0)
        self.assertEqual(
            summary["field_localization_miss_row_ids"],
            [rows[1].row_id],
        )

    def test_freeze_manifest_rejects_code_drift(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "freeze.json"
            manifest = {
                "format": FREEZE_FORMAT,
                "frozen": True,
                "code_files": code_hashes(),
            }
            path.write_text(json.dumps(manifest), encoding="utf-8")
            self.assertTrue(verify_freeze(path)["frozen"])
            manifest["code_files"] = dict(manifest["code_files"])
            manifest["code_files"]["changed.py"] = "0" * 64
            path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(FixtureError):
                verify_freeze(path)

    def test_one_shot_marker_cannot_be_reused(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "marker"
            _claim_marker(path, dataset_sha256="A" * 64)
            with self.assertRaises(FileExistsError):
                _claim_marker(path, dataset_sha256="A" * 64)

    def test_fresh_seal_binds_code_freeze_and_dataset(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            freeze = root / "freeze.json"
            dataset = root / "fresh.json"
            seal = root / "seal.json"
            code_manifest = {
                "format": FREEZE_FORMAT,
                "frozen": True,
                "code_files": code_hashes(),
            }
            freeze.write_text(
                json.dumps(code_manifest, ensure_ascii=False),
                encoding="utf-8",
            )
            dataset.write_text('{"rows":[]}', encoding="utf-8")
            payload = build_fresh_seal(
                freeze_path=freeze,
                dataset_path=dataset,
                code_manifest=code_manifest,
            )
            self.assertEqual(payload["format"], FRESH_SEAL_FORMAT)
            seal.write_text(
                json.dumps(payload, ensure_ascii=False),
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
            dataset.write_text('{"rows":[1]}', encoding="utf-8")
            with self.assertRaises(FixtureError):
                verify_fresh_seal(
                    seal,
                    freeze_path=freeze,
                    dataset_path=dataset,
                    code_manifest=code_manifest,
                )


if __name__ == "__main__":
    unittest.main()
