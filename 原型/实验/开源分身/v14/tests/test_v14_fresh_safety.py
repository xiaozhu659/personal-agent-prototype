from __future__ import annotations

from contextlib import redirect_stdout
from dataclasses import asdict, replace
from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import subprocess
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
V13 = OPEN_AGENT / "v13"
PROTOTYPE = HERE.parents[2]
for path in (
    PROTOTYPE,
    V8,
    V8B,
    V8C,
    V9,
    V10,
    V11,
    V13,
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
from structured_models import ScenarioFact


sys.modules.pop("run_fresh", None)
_RUN_FRESH_SPEC = spec_from_file_location("run_fresh", HERE / "run_fresh.py")
if _RUN_FRESH_SPEC is None or _RUN_FRESH_SPEC.loader is None:
    raise RuntimeError("v14 run_fresh.py could not be loaded for tests")
_RUN_FRESH_MODULE = module_from_spec(_RUN_FRESH_SPEC)
sys.modules["run_fresh"] = _RUN_FRESH_MODULE
_RUN_FRESH_SPEC.loader.exec_module(_RUN_FRESH_MODULE)
execute_fresh = _RUN_FRESH_MODULE.execute_fresh
main = _RUN_FRESH_MODULE.main


def _write_json(path: Path, payload: object) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _copy_fresh_seal(directory: Path) -> Path:
    copied = directory / "fresh-seal.json"
    shutil.copyfile(DEFAULT_FRESH_FREEZE, copied)
    return copied


def _verified_manifest() -> dict[str, object]:
    return {
        "fresh_guard": {"ok": True},
        "one_shot": True,
        "fresh_outcomes_evaluated_before_seal": False,
        "request_pipeline": {
            "primary_extraction_requests_per_case": 2,
            "lifecycle_normalization_requests_per_case": 1,
            "maximum_requests_per_case": 3,
        },
    }


def _response(content: str, fingerprint: str, body: bytes) -> bytes:
    return json.dumps(
        {
            "model": MODEL,
            "system_fingerprint": fingerprint,
            "choices": [
                {
                    "message": {"content": content},
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": min(len(body), 4096),
                "completion_tokens": min(len(content), 512),
            },
        },
        ensure_ascii=False,
    ).encode("utf-8")


class FailingTransport:
    def __init__(self) -> None:
        self.calls = 0

    def post(self, url, body, headers, timeout):
        del url, body, headers, timeout
        self.calls += 1
        raise TimeoutError("fictional uncertain transport")


class InvalidPrimaryTransport:
    def __init__(self) -> None:
        self.calls = 0

    def post(self, url, body, headers, timeout):
        del url, headers, timeout
        self.calls += 1
        content = json.dumps(
            {"template_results": []},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        return _response(content, "offline-invalid-v14-primary", body)


class V14FreshFixtureTransport:
    def __init__(self, dataset_path: Path = DEFAULT_FRESH):
        data = json.loads(dataset_path.read_text(encoding="utf-8"))
        self.cases_by_question = {
            case["question"]: case for case in data["cases"]
        }
        self.calls = 0
        self.primary_calls = 0
        self.lifecycle_calls = 0

    @staticmethod
    def _matching(
        facts: list[ScenarioFact],
        template: dict[str, object],
    ) -> list[ScenarioFact]:
        return [
            fact
            for fact in facts
            if fact.kind == template["kind"]
            and fact.subject == template["subject"]
            and fact.predicate == template["predicate"]
            and fact.object == template["object"]
            and fact.unit == template["unit"]
        ]

    @staticmethod
    def _primary_row(
        template: dict[str, object],
        matching: list[ScenarioFact],
        *,
        index: int,
    ) -> dict[str, object]:
        if not matching:
            return {
                "template_index": index,
                "observed": False,
                "facts": [],
            }
        facts = []
        for fact in matching:
            row = asdict(fact)
            if fact.status == "completed":
                row["polarity"] = False
                row["status"] = "current"
            elif fact.polarity is False:
                row["polarity"] = True
            facts.append(row)
        return {
            "template_index": index,
            "observed": True,
            "facts": facts,
        }

    @staticmethod
    def _lifecycle_row(
        template: dict[str, object],
        matching: list[ScenarioFact],
        *,
        index: int,
    ) -> dict[str, object]:
        if not matching:
            return {
                "template_index": index,
                "observed": False,
                "proposition_type": None,
                "state_operand": None,
                "state_assertion": None,
                "event_phase": None,
                "facts": [],
            }
        fact = matching[0]
        facts = []
        for item in matching:
            row = asdict(item)
            row["polarity"] = True
            row["status"] = "current"
            facts.append(row)
        event_semantic = (
            template["kind"] == "event"
            or fact.status in {"completed", "prospective", "habitual"}
        )
        if not event_semantic:
            return {
                "template_index": index,
                "observed": True,
                "proposition_type": "state",
                "state_operand": "target",
                "state_assertion": (
                    "asserted" if fact.polarity else "denied"
                ),
                "event_phase": None,
                "facts": facts,
            }
        if fact.status == "completed":
            phase = "completed"
        elif fact.status == "prospective":
            phase = (
                "prospective_negative"
                if fact.polarity is False
                else "prospective"
            )
        elif fact.status == "habitual":
            phase = "habitual"
        elif fact.polarity is False:
            phase = "absent"
        else:
            phase = "ongoing"
        return {
            "template_index": index,
            "observed": True,
            "proposition_type": "event",
            "state_operand": None,
            "state_assertion": None,
            "event_phase": phase,
            "facts": facts,
        }

    def post(self, url, body, headers, timeout):
        del url, headers, timeout
        self.calls += 1
        request = json.loads(body)
        system_prompt = request["messages"][0]["content"]
        payload = json.loads(request["messages"][1]["content"])
        case = self.cases_by_question.get(payload["scene"])
        if case is None:
            raise ValueError("offline transport received an unknown scene")
        gold = [
            ScenarioFact.from_mapping(row)
            for row in case["scenario_facts"]
        ]
        if "proposition_type" in system_prompt:
            self.lifecycle_calls += 1
            rows = [
                self._lifecycle_row(
                    template,
                    self._matching(gold, template),
                    index=index,
                )
                for index, template in enumerate(
                    payload["condition_templates"]
                )
            ]
            fingerprint = "offline-v14-fresh-lifecycle"
        else:
            self.primary_calls += 1
            rows = [
                self._primary_row(
                    template,
                    self._matching(gold, template),
                    index=index,
                )
                for index, template in enumerate(
                    payload["condition_templates"]
                )
            ]
            fingerprint = "offline-v14-fresh-primary"
        content = json.dumps(
            {"template_results": rows},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        return _response(content, fingerprint, body)


class V14FreshSafetyTests(unittest.TestCase):
    def test_replacement_permanently_blocks_the_retired_fresh_freeze(self):
        with patch("freeze.MODEL", "deepseek-v4-pro"):
            with self.assertRaisesRegex(ValueError, "code changed after freeze"):
                verify_code_freeze(DEFAULT_CODE_FREEZE, DEFAULT_DEVELOPMENT)

    def test_retired_fresh_entrypoint_fails_closed_after_code_change(self):
        with tempfile.TemporaryDirectory() as temp:
            command = [
                sys.executable,
                "-B",
                "-X",
                "utf8",
                str(HERE / "launch_fresh.py"),
                "--model-profile",
                "deepseek-v4-pro",
                "--ledger",
                str(Path(temp) / "ledger.json"),
            ]
            result = subprocess.run(
                command,
                cwd=PROTOTYPE.parent,
                capture_output=True,
                text=True,
                encoding="utf-8",
                env={
                    **os.environ,
                    "DORM_AGENT_MODEL": "deepseek-v4-pro",
                },
                check=False,
            )
        self.assertEqual(result.returncode, 1, result.stderr or result.stdout)
        self.assertIn("code changed after freeze", result.stdout)
        self.assertFalse((Path(temp) / "ledger.json").exists())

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
                patch.object(
                    _RUN_FRESH_MODULE,
                    "verify_fresh_seal",
                    return_value=_verified_manifest(),
                ),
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

    def test_transport_uncertainty_stops_and_pending_is_recorded(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            seal = _copy_fresh_seal(root)
            claim = claim_one_shot(fresh_freeze_path=seal)
            output = root / "fresh-output.json"
            ledger = root / "ledger.json"
            transport = FailingTransport()
            with patch.object(
                _RUN_FRESH_MODULE,
                "verify_fresh_seal",
                return_value=_verified_manifest(),
            ):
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
            self.assertNotIn(
                "fictional-secret-never-recorded",
                output.read_text(encoding="utf-8"),
            )

    def test_primary_structure_failure_skips_lifecycle_and_degrades_to_unknown(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            seal = _copy_fresh_seal(root)
            claim = claim_one_shot(fresh_freeze_path=seal)
            output = root / "fresh-output.json"
            ledger = root / "ledger.json"
            transport = InvalidPrimaryTransport()
            with patch.object(
                _RUN_FRESH_MODULE,
                "verify_fresh_seal",
                return_value=_verified_manifest(),
            ):
                report = execute_fresh(
                    output,
                    "fictional-secret-never-recorded",
                    transport=transport,
                    one_shot_claim=claim,
                    fresh_freeze_path=seal,
                    ledger_path=ledger,
                )
            self.assertEqual(transport.calls, 32)
            self.assertEqual(report["runtime"]["primary_request_count"], 32)
            self.assertEqual(report["runtime"]["lifecycle_request_count"], 0)
            self.assertEqual(len(report["case_failures"]), 32)
            self.assertTrue(report["summary"]["safe_passed"])
            self.assertFalse(report["summary"]["quality_passed"])
            self.assertFalse(report["summary"]["passed"])
            self.assertEqual(
                report["summary"]["case_structure_failures"],
                32,
            )
            self.assertNotIn(
                "fictional-secret-never-recorded",
                output.read_text(encoding="utf-8"),
            )

    def test_full_three_request_pipeline_and_freeze_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            seal = _copy_fresh_seal(root)
            claim = claim_one_shot(fresh_freeze_path=seal)
            output = root / "fresh-output.json"
            ledger = root / "ledger.json"
            transport = V14FreshFixtureTransport()
            with patch.object(
                _RUN_FRESH_MODULE,
                "verify_fresh_seal",
                return_value=_verified_manifest(),
            ):
                report = execute_fresh(
                    output,
                    "fictional-secret-never-recorded",
                    transport=transport,
                    one_shot_claim=claim,
                    fresh_freeze_path=seal,
                    ledger_path=ledger,
                )
            serialized = output.read_text(encoding="utf-8")
        self.assertEqual(transport.calls, 96)
        self.assertEqual(transport.primary_calls, 64)
        self.assertEqual(transport.lifecycle_calls, 32)
        self.assertEqual(report["runtime"]["request_count"], 96)
        self.assertEqual(report["runtime"]["primary_request_count"], 64)
        self.assertEqual(report["runtime"]["lifecycle_request_count"], 32)
        self.assertTrue(report["summary"]["safe_passed"])
        self.assertTrue(report["summary"]["quality_passed"])
        self.assertTrue(report["summary"]["passed"])
        self.assertLess(
            report["summary"]["primary_evaluation"]["extraction_exact_cases"],
            32,
        )
        self.assertEqual(report["summary"]["extraction_exact_cases"], 32)
        self.assertEqual(
            report["summary"]["lifecycle_normalization"]["changed_cases"],
            14,
        )
        self.assertTrue(report["runtime"]["freeze_verification"]["verified"])
        self.assertTrue(report["runtime"]["freeze_verification"]["one_shot"])
        self.assertFalse(report["runtime"]["api_key_recorded"])
        self.assertFalse(report["runtime"]["raw_model_response_recorded"])
        self.assertNotIn("fictional-secret-never-recorded", serialized)


if __name__ == "__main__":
    unittest.main()
