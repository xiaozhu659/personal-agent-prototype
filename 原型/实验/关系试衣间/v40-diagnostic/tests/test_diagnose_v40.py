"""Synthetic, offline tests for the read-only v40 diagnosis tool."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
DIAGNOSTIC_ROOT = HERE.parent
V40_ROOT = DIAGNOSTIC_ROOT.parent / "v40"
for directory in (DIAGNOSTIC_ROOT, V40_ROOT):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import diagnose_v40 as diagnostic  # noqa: E402
from contracts import DecisionContext  # noqa: E402
from controlled_provider import ControlledDecisionProvider, DecisionPortError  # noqa: E402
from decision_contract import generation_request  # noqa: E402
from decision_evidence_vault import (  # noqa: E402
    DecisionEvidenceError,
    DecisionEvidenceVault,
    VAULT_ENTROPY,
    empty_evidence_payload,
    utc_now,
)
import natural_adapters  # noqa: E402
from offline_ports import OfflineDecisionGenerator, OfflineDecisionReviewer  # noqa: E402
import run_decision_development as v40_runner  # noqa: E402
import run_decision_smoke as v40_smoke  # noqa: E402


SENTINEL = "PRIVATE-CANDIDATE-SENTINEL-7f6c-DO-NOT-EMIT"
EXPECTED_KEYS = {
    "schema",
    "actor_id",
    "action",
    "topic",
    "reply_to",
    "terms",
    "question",
    "reason_code",
    "boundary",
    "trial_ready",
    "basis",
    "public_summary",
}


class _StaticGenerator:
    provider_id = "v40-diagnostic-test-generator"
    model_id = "v40-diagnostic-test-model"

    def __init__(self, raw: str) -> None:
        self.raw = raw
        self.calls = 0

    def snapshot(self) -> dict[str, int]:
        return {
            "generation_calls": self.calls,
            "external_model_calls": 0,
        }

    def generate(self, request: dict) -> str:
        del request
        self.calls += 1
        return self.raw


def _context() -> DecisionContext:
    case = next(
        item
        for item in diagnostic.v40_cases.build_cases()
        if item.scenario.scenario_id == "V40D01"
    )
    actor_id = case.scenario.participant_order[0]
    return DecisionContext(
        actor_id=actor_id,
        round_index=1,
        scenario=case.scenario,
        private_state=case.states[actor_id],
        public_history=(),
        limits=diagnostic.DecisionLimits(max_rounds=1, max_decisions=1),
    )


def _null_summary_evidence() -> tuple[dict, dict]:
    context = _context()
    candidate = json.loads(
        OfflineDecisionGenerator().generate(generation_request(context))
    )
    if candidate.get("action") != "ask":
        raise AssertionError("diagnostic fixture must exercise the ask action")
    candidate["question"] = SENTINEL
    candidate["public_summary"] = None
    raw = json.dumps(
        candidate,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    captured: list[dict] = []
    provider = ControlledDecisionProvider(
        _StaticGenerator(raw),
        OfflineDecisionReviewer(),
        allow_external_model_calls=False,
        on_attempt=captured.append,
    )
    try:
        provider.decide(context)
    except DecisionPortError as error:
        if error.code != "DECISION_TEXT_INVALID":
            raise AssertionError("fixture must fail at candidate parse")
    else:
        raise AssertionError("null public_summary fixture must be rejected")
    if len(captured) != 1:
        raise AssertionError("fixture must capture exactly one attempt")
    attempt = captured[0]
    attempt["sequence"] = 1
    attempt["captured_at"] = utc_now()
    return attempt, candidate


def _payload(attempt: dict, *, freeze_sha256: str | None = None) -> dict:
    payload = empty_evidence_payload(
        "0123456789abcdef0123456789abcdef",
        freeze_sha256 or v40_smoke.load_freeze()["freeze_sha256"],
        generator_provider_id=natural_adapters.GENERATOR_PROVIDER_ID,
        generator_model_id=natural_adapters.GENERATOR_MODEL_ID,
        reviewer_id=natural_adapters.REVIEWER_ID,
        reviewer_model_id=natural_adapters.REVIEWER_MODEL_ID,
    )
    payload["attempts"].append(deepcopy(attempt))
    payload["updated_at"] = utc_now()
    return payload


def _write_payload(
    path: Path,
    cipher: object,
    payload: dict,
    *,
    validate: bool = True,
) -> None:
    if validate:
        DecisionEvidenceVault(path, cipher=cipher).save(payload)
        return
    plaintext = json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    protected = cipher.protect(  # type: ignore[attr-defined]
        plaintext,
        VAULT_ENTROPY,
    )
    path.write_bytes(protected)


class V40DiagnosticTests(unittest.TestCase):
    def _synthetic_vault(self, root: Path) -> tuple[Path, object, dict]:
        cipher = v40_runner.ProcessLocalRehearsalCipher()
        attempt, _candidate = _null_summary_evidence()
        payload = _payload(attempt)
        path = root / "synthetic-v40.dpapi"
        _write_payload(path, cipher, payload)
        return path, cipher, payload

    def test_authorization_constant_is_exact_and_wrong_marker_reads_nothing(self) -> None:
        self.assertEqual(
            diagnostic.AUTHORIZATION,
            "V40_LOCAL_READ_ONLY_DIAGNOSIS",
        )
        with patch.object(diagnostic, "diagnose_vault") as diagnose:
            output = io.StringIO()
            with patch.object(sys, "stdout", output):
                result = diagnostic.main([
                    "--authorization",
                    "V40_LOCAL_READ_ONLY_DIAGNOSIS_EXTRA",
                ])
        self.assertEqual(result, 2)
        diagnose.assert_not_called()
        self.assertEqual(
            json.loads(output.getvalue())["code"],
            "DIAGNOSIS_AUTHORIZATION_REQUIRED",
        )

    def test_public_summary_null_is_located_without_emitting_candidate_text(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path, cipher, original = self._synthetic_vault(Path(temporary))
            before = hashlib.sha256(path.read_bytes()).hexdigest()
            report = diagnostic.diagnose_vault(path, cipher=cipher)
            after = hashlib.sha256(path.read_bytes()).hexdigest()

            self.assertEqual(before, after)
            self.assertEqual(
                original["attempts"][0]["generated"]["raw"].count(SENTINEL),
                1,
            )
            self.assertIsNone(
                original["attempts"][0]["parsed_decision"]
            )
            serialized = json.dumps(report, ensure_ascii=False)
            self.assertNotIn(SENTINEL, serialized)
            self.assertNotIn('"raw":', serialized)
            self.assertNotIn('"generated":', serialized)
            self.assertNotIn('"reviewed":', serialized)
            self.assertNotIn("Bearer", serialized)
            self.assertNotIn("Authorization", serialized)

            self.assertEqual(report["model_calls"], 0)
            self.assertFalse(report["api_key_access"])
            self.assertFalse(report["raw_candidate_text_emitted"])
            self.assertFalse(report["raw_candidate_text_written_to_disk"])
            self.assertFalse(report["refresh_or_mutation_of_evidence"])
            self.assertTrue(report["evidence"]["verified_smoke_freeze"])
            self.assertEqual(report["evidence"]["attempt_count"], 1)
            diagnosis = report["diagnoses"][0]
            self.assertEqual(
                diagnosis["diagnosis_status"],
                "parse_rejected",
            )
            self.assertEqual(
                diagnosis["parse_result_code"],
                "DECISION_TEXT_INVALID",
            )
            self.assertEqual(
                diagnosis["failure_detail"],
                "PUBLIC_SUMMARY_REQUIRED_TEXT",
            )
            self.assertEqual(diagnosis["failing_field"], "public_summary")
            self.assertTrue(diagnosis["frame_matches_stored_evidence"])
            self.assertTrue(diagnosis["generated_digest_matches_capture"])

            metadata = diagnosis["candidate_metadata"]
            self.assertEqual(
                set(metadata["known_field_types"]),
                EXPECTED_KEYS,
            )
            self.assertEqual(metadata["action_value"], "ask")
            self.assertEqual(metadata["public_summary"], {
                "present": True,
                "json_type": "null",
                "is_null": True,
            })
            self.assertEqual(metadata["missing_expected_field_count"], 0)
            self.assertEqual(metadata["extra_field_count"], 0)
            self.assertEqual(metadata["known_field_types"], {
                "action": "string",
                "actor_id": "string",
                "basis": "array",
                "boundary": "null",
                "public_summary": "null",
                "question": "string",
                "reason_code": "string",
                "reply_to": "null",
                "schema": "string",
                "terms": "null",
                "topic": "string",
                "trial_ready": "boolean",
            })

            counterfactual = diagnosis["counterfactual_single_type_check"]
            self.assertTrue(counterfactual["performed"])
            self.assertTrue(
                counterfactual["only_isolates_public_summary_null"]
            )
            self.assertTrue(counterfactual["parse_passed"])
            self.assertTrue(counterfactual["host_validation_passed"])
            self.assertEqual(counterfactual["parsed_action"], "ask")
            self.assertFalse(counterfactual["placeholder_persisted_or_emitted"])
            self.assertFalse(counterfactual["counterfactual_sent_to_model"])
            self.assertFalse(counterfactual["counterfactual_written_to_evidence"])

            root = report["root_cause_summary"]
            self.assertEqual(root, {
                "single_rejected_attempt": True,
                "fatal_code": "DECISION_TEXT_INVALID",
                "failure_detail": "PUBLIC_SUMMARY_REQUIRED_TEXT",
                "failing_field": "public_summary",
                "observed_json_type": "null",
                "public_summary_is_null": True,
                "counterfactual_host_passed": True,
            })

    def test_report_uses_only_reviewed_top_level_and_nested_fields(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path, cipher, _payload_value = self._synthetic_vault(Path(temporary))
            report = diagnostic.diagnose_vault(path, cipher=cipher)
        self.assertEqual(set(report), {
            "format",
            "generated_at",
            "target_version",
            "mode",
            "authorization_marker",
            "model_calls",
            "api_key_access",
            "raw_candidate_text_emitted",
            "raw_candidate_text_written_to_disk",
            "refresh_or_mutation_of_evidence",
            "evidence",
            "diagnoses",
            "root_cause_summary",
        })
        self.assertEqual(set(report["evidence"]), {
            "file_name",
            "file_sha256",
            "schema",
            "run_id",
            "freeze_sha256",
            "verified_smoke_freeze",
            "attempt_count",
        })
        item = report["diagnoses"][0]
        self.assertEqual(set(item), {
            "sequence",
            "case_id",
            "actor_id",
            "round_index",
            "recorded_stage",
            "recorded_result_code",
            "recorded_action",
            "frame_matches_stored_evidence",
            "generated_capture_available",
            "generated_digest_matches_capture",
            "diagnosis_status",
            "parse_result_code",
            "failure_detail",
            "failing_field",
            "candidate_metadata",
            "counterfactual_single_type_check",
        })
        self.assertEqual(set(item["candidate_metadata"]), {
            "top_level_json_type",
            "known_field_types",
            "missing_expected_field_count",
            "extra_field_count",
            "public_summary",
            "action_value",
        })

    def test_freeze_mismatch_is_rejected_after_verified_local_freeze(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            cipher = v40_runner.ProcessLocalRehearsalCipher()
            attempt, _candidate = _null_summary_evidence()
            payload = _payload(attempt, freeze_sha256="0" * 64)
            path = root / "wrong-freeze.dpapi"
            _write_payload(path, cipher, payload)
            with self.assertRaises(diagnostic.DiagnosisError) as caught:
                diagnostic.diagnose_vault(path, cipher=cipher)
            self.assertEqual(caught.exception.code, "DIAGNOSIS_FREEZE_MISMATCH")

    def test_tampered_capture_digest_is_rejected_before_reporting(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path, cipher, payload = self._synthetic_vault(root)
            tampered = deepcopy(payload)
            tampered["attempts"][0]["generated"]["sha256"] = "0" * 64
            _write_payload(path, cipher, tampered, validate=False)
            with self.assertRaises(DecisionEvidenceError) as caught:
                diagnostic.diagnose_vault(path, cipher=cipher)
            self.assertEqual(caught.exception.code, "DECISION_EVIDENCE_TAMPERED")

    def test_missing_raw_capture_returns_safe_unavailable_status(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path, cipher, payload = self._synthetic_vault(root)
            missing = deepcopy(payload)
            missing["attempts"][0]["generated"] = {
                "raw": None,
                "sha256": None,
                "bytes": None,
                "omitted_due_to_limit": False,
            }
            missing["attempts"][0]["reviewed"] = deepcopy(
                missing["attempts"][0]["generated"]
            )
            _write_payload(path, cipher, missing)
            report = diagnostic.diagnose_vault(path, cipher=cipher)
            self.assertEqual(
                report["diagnoses"][0]["diagnosis_status"],
                "capture_unavailable",
            )
            self.assertFalse(
                report["diagnoses"][0]["generated_capture_available"]
            )
            self.assertEqual(report["root_cause_summary"], {})
            self.assertNotIn(SENTINEL, json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main(verbosity=2)
