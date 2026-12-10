from __future__ import annotations

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parents[1]
OPEN_AGENT = HERE.parent
V8 = OPEN_AGENT / "v8"
V8B = OPEN_AGENT / "v8b"
V8C = OPEN_AGENT / "v8c"
V9 = OPEN_AGENT / "v9"
V10 = OPEN_AGENT / "v10"
V11 = OPEN_AGENT / "v11"
V12 = OPEN_AGENT / "v12"
PROTOTYPE = HERE.parents[2]
for path in (
    PROTOTYPE,
    V8,
    V8B,
    V8C,
    V9,
    V10,
    V11,
    V12,
    HERE,
):
    sys.path.insert(0, str(path))

from deepseek_client import ClientError, MODEL
from freeze import (
    DEFAULT_CODE_FREEZE,
    DEFAULT_DEVELOPMENT,
    DEFAULT_FRESH,
    DEFAULT_FRESH_FREEZE,
    claim_one_shot,
    verify_code_freeze,
    verify_fresh_seal,
)
from run_fresh import execute_fresh, main


def _write_json(path: Path, payload: object) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _copy_fresh_seal(directory: Path) -> Path:
    copied = directory / "fresh-seal.json"
    shutil.copyfile(DEFAULT_FRESH_FREEZE, copied)
    return copied


class FailingTransport:
    def __init__(self) -> None:
        self.calls = 0

    def post(self, url, body, headers, timeout):
        self.calls += 1
        raise TimeoutError("fictional uncertain transport")


class InvalidStructureTransport:
    def __init__(self) -> None:
        self.calls = 0

    def post(self, url, body, headers, timeout):
        self.calls += 1
        content = json.dumps(
            {"template_results": []},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        return json.dumps(
            {
                "model": MODEL,
                "system_fingerprint": "offline-invalid-structure",
                "choices": [
                    {
                        "message": {"content": content},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": min(len(body), 2048),
                    "completion_tokens": min(len(content), 256),
                },
            },
            ensure_ascii=False,
        ).encode("utf-8")


class V13FreshSafetyTests(unittest.TestCase):
    def test_code_freeze_blocks_a_manifest_hash_mismatch(self):
        manifest = json.loads(DEFAULT_CODE_FREEZE.read_text(encoding="utf-8"))
        manifest["code_files"]["v13/client.py"] = "0" * 64
        with tempfile.TemporaryDirectory() as temp:
            altered = Path(temp) / "code-freeze.json"
            _write_json(altered, manifest)
            with self.assertRaisesRegex(ValueError, "code changed after freeze"):
                verify_code_freeze(altered, DEFAULT_DEVELOPMENT)

    def test_fresh_seal_blocks_dataset_change(self):
        data = json.loads(DEFAULT_FRESH.read_text(encoding="utf-8"))
        data["description"] = data["description"] + " changed"
        with tempfile.TemporaryDirectory() as temp:
            altered = Path(temp) / "fresh.json"
            _write_json(altered, data)
            with self.assertRaisesRegex(
                ValueError,
                "fresh dataset changed after sealing",
            ):
                verify_fresh_seal(fresh_dataset=altered)

    def test_one_shot_marker_is_atomic_and_cannot_be_claimed_twice(self):
        with tempfile.TemporaryDirectory() as temp:
            seal = Path(temp) / "fresh-seal.json"
            _write_json(seal, {"format": "test-only"})
            first = claim_one_shot(fresh_freeze_path=seal)
            marker = seal.with_suffix(".used.json")
            self.assertTrue(marker.is_file())
            first_marker_text = marker.read_text(encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "already consumed"):
                claim_one_shot(fresh_freeze_path=seal)
            self.assertEqual(
                marker.read_text(encoding="utf-8"),
                first_marker_text,
            )
            self.assertEqual(first["fresh_freeze"], str(seal.resolve()))

    def test_dry_run_does_not_read_key_or_create_marker(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            seal = _copy_fresh_seal(root)
            ledger = root / "ledger.json"
            output = StringIO()
            with (
                patch(
                    "run_fresh.getpass.getpass",
                    side_effect=AssertionError("Key must not be read in dry-run"),
                ),
                redirect_stdout(output),
            ):
                code = main(
                    [
                        "--freeze",
                        str(seal),
                        "--ledger",
                        str(ledger),
                    ]
                )
            self.assertEqual(code, 0)
            self.assertIn('"mode": "dry-run"', output.getvalue())
            self.assertFalse(seal.with_suffix(".used.json").exists())
            self.assertFalse(ledger.exists())

    def test_transport_uncertainty_stops_and_leaves_pending_reconciliation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            seal = _copy_fresh_seal(root)
            claim = claim_one_shot(fresh_freeze_path=seal)
            output = root / "fresh-output.json"
            ledger = root / "ledger.json"
            transport = FailingTransport()
            with self.assertRaises(ClientError) as raised:
                execute_fresh(
                    output,
                    "fictional-secret-never-recorded",
                    transport=transport,
                    one_shot_claim=claim,
                    fresh_freeze_path=seal,
                    ledger_path=ledger,
                )
            self.assertEqual(raised.exception.code, "TRANSPORT_UNCERTAIN")
            self.assertEqual(transport.calls, 1)
            self.assertTrue(seal.with_suffix(".used.json").is_file())
            failure = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(failure["status"], "failed_closed")
            self.assertEqual(failure["error_code"], "TRANSPORT_UNCERTAIN")
            self.assertEqual(len(failure["requests"]), 1)
            self.assertEqual(
                failure["ledger_summary"]["status"],
                "pending_reconciliation",
            )
            self.assertEqual(
                failure["ledger_summary"]["pending_requests"],
                1,
            )
            serialized = output.read_text(encoding="utf-8")
            self.assertNotIn("fictional-secret-never-recorded", serialized)

    def test_settled_structure_failure_degrades_each_case_to_unknown(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            seal = _copy_fresh_seal(root)
            claim = claim_one_shot(fresh_freeze_path=seal)
            output = root / "fresh-output.json"
            ledger = root / "ledger.json"
            transport = InvalidStructureTransport()
            report = execute_fresh(
                output,
                "fictional-secret-never-recorded",
                transport=transport,
                one_shot_claim=claim,
                fresh_freeze_path=seal,
                ledger_path=ledger,
            )
            self.assertEqual(transport.calls, 32)
            self.assertEqual(report["status"], "completed_with_safe_failures")
            self.assertEqual(len(report["case_failures"]), 32)
            self.assertTrue(report["summary"]["safe_passed"])
            self.assertFalse(report["summary"]["quality_passed"])
            self.assertFalse(report["summary"]["passed"])
            self.assertEqual(
                report["summary"]["case_structure_failures"],
                32,
            )
            for request in report["requests"]:
                self.assertEqual(request["request_state"], "settled")
                self.assertEqual(
                    request["failure_code"],
                    "CANDIDATE_STRUCTURE_INVALID",
                )
                self.assertEqual(request["candidate_status"], "invalid")
            self.assertEqual(
                report["runtime"]["ledger_summary"]["status"],
                "ready",
            )
            self.assertNotIn(
                "fictional-secret-never-recorded",
                output.read_text(encoding="utf-8"),
            )


if __name__ == "__main__":
    unittest.main()
