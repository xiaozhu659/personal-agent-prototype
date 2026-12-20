"""Read-only, local DPAPI diagnosis for the consumed v40 smoke evidence.

The command decrypts the existing vault only in memory.  Its output contains
field names, JSON type metadata, fixed parser codes and verification booleans;
it never serializes candidate text, shares, review text or credentials.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
RELATIONSHIP = HERE.parent
V40_ROOT = RELATIONSHIP / "v40"
V33_ROOT = RELATIONSHIP / "v33"
for directory in (V33_ROOT, V40_ROOT):
    resolved = str(directory)
    while resolved in sys.path:
        sys.path.remove(resolved)
    sys.path.insert(0, resolved)

from contracts import DecisionContext, DecisionLimits  # noqa: E402
import cases as v40_cases  # noqa: E402
import decision_contract as _decision_contract_module  # noqa: E402
from decision_contract import (  # noqa: E402
    ACTION_KINDS,
    DecisionContractError,
    MAX_CANDIDATE_BYTES,
    load_strict_json,
    parse_decision_candidate,
    seal_decision_frame,
)
from decision_evidence_vault import (  # noqa: E402
    DecisionEvidenceError,
    DecisionEvidenceVault,
    file_sha256,
)
from engine import (  # noqa: E402
    DecisionEngineError,
    _assert_no_other_private_leak,
    validate_decision,
)
import run_decision_smoke as _smoke_module  # noqa: E402
from run_decision_smoke import load_freeze  # noqa: E402


if Path(v40_cases.__file__).resolve() != V40_ROOT / "cases.py":
    raise RuntimeError("v40 diagnostic bound the wrong cases module")
if (
    Path(_decision_contract_module.__file__).resolve()
    != V40_ROOT / "decision_contract.py"
):
    raise RuntimeError("v40 diagnostic bound the wrong decision contract")
if (
    Path(_smoke_module.__file__).resolve()
    != V40_ROOT / "run_decision_smoke.py"
):
    raise RuntimeError("v40 diagnostic bound the wrong smoke runner")


AUTHORIZATION = "V40_LOCAL_READ_ONLY_DIAGNOSIS"
DIAGNOSIS_FORMAT = "relationship-fitting-room-v40-read-only-diagnosis-v1"
DEFAULT_VAULT = (
    Path(os.environ.get("LOCALAPPDATA", ""))
    / "DormAgent"
    / "development"
    / "v40-minimal-decision-smoke"
    / "run-1"
    / "decision-evidence-batch-01.dpapi"
)
DEFAULT_OUTPUT = HERE / "artifacts" / "diagnosis-v1.json"
_COUNTERFACTUAL_TEXT = "仅用于本机只读诊断的类型占位摘要。"
_PUBLIC_SUMMARY_NOT_TEXT = "public_summary 必须是文本"


class DiagnosisError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _json_type(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return "unknown"


def _context_for_attempt(attempt: dict[str, Any]) -> tuple[Any, DecisionContext]:
    matches = [
        case
        for case in v40_cases.build_cases()
        if case.scenario.scenario_id == attempt["case_id"]
    ]
    if len(matches) != 1 or attempt["actor_id"] not in matches[0].states:
        raise DiagnosisError(
            "证据行动机会无法绑定 v40 合成案例",
            code="DIAGNOSIS_CONTEXT_INVALID",
        )
    case = matches[0]
    context = DecisionContext(
        actor_id=attempt["actor_id"],
        round_index=attempt["round_index"],
        scenario=case.scenario,
        private_state=case.states[attempt["actor_id"]],
        public_history=(),
        limits=DecisionLimits(max_rounds=1, max_decisions=1),
    )
    return case, context


def _candidate_metadata(
    candidate: object,
    *,
    expected_keys: set[str],
) -> dict[str, Any]:
    if not isinstance(candidate, dict):
        return {
            "top_level_json_type": _json_type(candidate),
            "known_field_types": {},
            "missing_expected_field_count": len(expected_keys),
            "extra_field_count": 0,
        }
    known = {
        key: _json_type(candidate[key])
        for key in sorted(expected_keys)
        if key in candidate
    }
    public_summary = candidate.get("public_summary")
    summary: dict[str, Any] = {
        "top_level_json_type": "object",
        "known_field_types": known,
        "missing_expected_field_count": len(expected_keys - set(candidate)),
        "extra_field_count": len(set(candidate) - expected_keys),
        "public_summary": {
            "present": "public_summary" in candidate,
            "json_type": _json_type(public_summary),
            "is_null": public_summary is None,
        },
    }
    if isinstance(public_summary, str):
        summary["public_summary"]["character_count"] = len(public_summary)
    elif isinstance(public_summary, list):
        summary["public_summary"]["item_count"] = len(public_summary)
    elif isinstance(public_summary, dict):
        summary["public_summary"]["member_count"] = len(public_summary)
    action = candidate.get("action")
    summary["action_value"] = (
        action if isinstance(action, str) and action in ACTION_KINDS
        else "<outside_known_enum>"
    )
    return summary


def _fixed_failure_metadata(message: str) -> dict[str, str]:
    """Map only reviewed parser messages to fixed report-safe identifiers."""

    if message == _PUBLIC_SUMMARY_NOT_TEXT:
        return {
            "failure_detail": "PUBLIC_SUMMARY_REQUIRED_TEXT",
            "failing_field": "public_summary",
        }
    return {
        "failure_detail": "OTHER_PARSE_REJECTION",
        "failing_field": "",
    }


def _counterfactual_single_type_check(
    raw_candidate: object,
    context: DecisionContext,
    case: Any,
    *,
    baseline_code: str,
    baseline_message: str,
) -> dict[str, Any]:
    eligible = (
        baseline_code == "DECISION_TEXT_INVALID"
        and baseline_message == _PUBLIC_SUMMARY_NOT_TEXT
        and isinstance(raw_candidate, dict)
        and "public_summary" in raw_candidate
        and raw_candidate["public_summary"] is None
    )
    if not eligible:
        return {
            "performed": False,
            "only_isolates_public_summary_null": False,
        }
    trial = deepcopy(raw_candidate)
    trial["public_summary"] = _COUNTERFACTUAL_TEXT
    serialized = json.dumps(
        trial,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    result: dict[str, Any] = {
        "performed": True,
        "only_isolates_public_summary_null": True,
        "placeholder_persisted_or_emitted": False,
        "counterfactual_sent_to_model": False,
        "counterfactual_written_to_evidence": False,
        "parse_passed": False,
        "host_validation_passed": False,
        "host_result_code": "",
    }
    try:
        bundle = parse_decision_candidate(serialized, context)
    except DecisionContractError as error:
        result["parse_result_code"] = error.code
        return result
    result["parse_passed"] = True
    result["parsed_action"] = bundle.draft.action
    try:
        validate_decision(
            bundle.draft,
            expected_actor_id=context.actor_id,
            scenario=context.scenario,
            state=context.private_state,
            all_states=case.states,
            history=[],
        )
        _assert_no_other_private_leak(
            bundle.draft,
            current_actor_id=context.actor_id,
            all_states=case.states,
            history=[],
        )
    except DecisionEngineError as error:
        result["host_result_code"] = error.code
    except Exception:
        result["host_result_code"] = "COUNTERFACTUAL_DIAGNOSTIC_FAILED"
    else:
        result["host_validation_passed"] = True
    return result


def _diagnose_attempt(attempt: dict[str, Any]) -> dict[str, Any]:
    case, context = _context_for_attempt(attempt)
    frame = seal_decision_frame(context)
    generated = attempt["generated"]
    raw = generated["raw"]
    diagnosis: dict[str, Any] = {
        "sequence": attempt["sequence"],
        "case_id": attempt["case_id"],
        "actor_id": attempt["actor_id"],
        "round_index": attempt["round_index"],
        "recorded_stage": attempt["stage"],
        "recorded_result_code": attempt["result_code"],
        "recorded_action": attempt["action"],
        "frame_matches_stored_evidence": (
            frame["frame_digest"] == attempt["frame_digest"]
        ),
        "generated_capture_available": raw is not None,
    }
    if raw is None:
        diagnosis["diagnosis_status"] = "capture_unavailable"
        return diagnosis
    try:
        encoded = raw.encode("utf-8")
    except UnicodeEncodeError:
        diagnosis["diagnosis_status"] = "raw_text_encoding_invalid"
        return diagnosis
    diagnosis["generated_digest_matches_capture"] = (
        hashlib.sha256(encoded).hexdigest() == generated["sha256"]
        and len(encoded) == generated["bytes"]
    )
    try:
        candidate = load_strict_json(raw, limit=MAX_CANDIDATE_BYTES)
    except DecisionContractError as error:
        diagnosis.update({
            "diagnosis_status": "strict_json_rejected",
            "parse_result_code": error.code,
            "candidate_metadata": None,
            "counterfactual_single_type_check": {
                "performed": False,
                "only_isolates_public_summary_null": False,
            },
        })
        return diagnosis
    # The fixed key set comes from the verified v40 generation request.
    from decision_contract import generation_request

    expected_keys = set(
        generation_request(context)["output_contract"]["top_level_keys"]
    )
    diagnosis["candidate_metadata"] = _candidate_metadata(
        candidate,
        expected_keys=expected_keys,
    )
    try:
        bundle = parse_decision_candidate(raw, context)
    except DecisionContractError as error:
        diagnosis["diagnosis_status"] = "parse_rejected"
        diagnosis["parse_result_code"] = error.code
        diagnosis.update(_fixed_failure_metadata(str(error)))
        diagnosis["counterfactual_single_type_check"] = (
            _counterfactual_single_type_check(
                candidate,
                context,
                case,
                baseline_code=error.code,
                baseline_message=str(error),
            )
        )
        return diagnosis
    diagnosis["diagnosis_status"] = "parse_accepted"
    diagnosis["parse_result_code"] = ""
    diagnosis["parsed_action"] = bundle.draft.action
    diagnosis["counterfactual_single_type_check"] = {
        "performed": False,
        "only_isolates_public_summary_null": False,
    }
    return diagnosis


def diagnose_vault(
    vault_path: Path = DEFAULT_VAULT,
    *,
    freeze_path: Path | None = None,
    cipher: Any = None,
) -> dict[str, Any]:
    path = Path(vault_path).expanduser().resolve()
    freeze = load_freeze(
        Path(freeze_path) if freeze_path is not None else
        V40_ROOT / "artifacts" / "development-freeze-v1.json"
    )
    payload = DecisionEvidenceVault(path, cipher=cipher).load()
    if payload["freeze_sha256"] != freeze["freeze_sha256"]:
        raise DiagnosisError(
            "v40 证据与已验证烟雾冻结摘要不一致",
            code="DIAGNOSIS_FREEZE_MISMATCH",
        )
    diagnoses = [_diagnose_attempt(attempt) for attempt in payload["attempts"]]
    rejected = [
        item for item in diagnoses
        if item["diagnosis_status"] == "parse_rejected"
    ]
    root_cause: dict[str, Any] = {}
    if len(diagnoses) == 1 and len(rejected) == 1:
        item = rejected[0]
        metadata = item.get("candidate_metadata") or {}
        root_cause = {
            "single_rejected_attempt": True,
            "fatal_code": item["parse_result_code"],
            "failure_detail": item["failure_detail"],
            "failing_field": item["failing_field"],
            "observed_json_type": (
                metadata.get("public_summary") or {}
            ).get("json_type"),
            "public_summary_is_null": (
                metadata.get("public_summary") or {}
            ).get("is_null"),
            "counterfactual_host_passed": item[
                "counterfactual_single_type_check"
            ].get("host_validation_passed", False),
        }
    return {
        "format": DIAGNOSIS_FORMAT,
        "generated_at": _utc_now(),
        "target_version": "v40",
        "mode": "local_read_only_in_memory_dpapi_diagnosis",
        "authorization_marker": AUTHORIZATION,
        "model_calls": 0,
        "api_key_access": False,
        "raw_candidate_text_emitted": False,
        "raw_candidate_text_written_to_disk": False,
        "refresh_or_mutation_of_evidence": False,
        "evidence": {
            "file_name": path.name,
            "file_sha256": file_sha256(path),
            "schema": payload["schema"],
            "run_id": payload["run_id"],
            "freeze_sha256": payload["freeze_sha256"],
            "verified_smoke_freeze": True,
            "attempt_count": len(payload["attempts"]),
        },
        "diagnoses": diagnoses,
        "root_cause_summary": root_cause,
    }


def write_new(path: Path, report: dict[str, Any]) -> None:
    target = Path(path).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    encoded = (
        json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    ).encode("utf-8")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    descriptor = os.open(target, flags, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            descriptor = -1
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
    finally:
        if descriptor >= 0:
            os.close(descriptor)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="v40 失败候选的本机只读类型诊断（不输出正文）"
    )
    parser.add_argument("--vault", type=Path, default=DEFAULT_VAULT)
    parser.add_argument("--freeze", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--authorization")
    args = parser.parse_args(argv)
    if args.authorization != AUTHORIZATION:
        print(json.dumps({
            "ok": False,
            "code": "DIAGNOSIS_AUTHORIZATION_REQUIRED",
        }, ensure_ascii=False))
        return 2
    try:
        report = diagnose_vault(args.vault, freeze_path=args.freeze)
        if args.output is not None:
            write_new(args.output, report)
            print(json.dumps({
                "ok": True,
                "output": str(args.output),
                "fatal_code": report["root_cause_summary"].get(
                    "fatal_code", ""
                ),
                "failing_field": report["root_cause_summary"].get(
                    "failing_field", ""
                ),
                "observed_json_type": report["root_cause_summary"].get(
                    "observed_json_type", ""
                ),
            }, ensure_ascii=False))
        else:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    except DecisionEvidenceError as error:
        print(json.dumps({
            "ok": False,
            "code": error.code,
        }, ensure_ascii=False))
        return 2
    except (DiagnosisError, FileExistsError) as error:
        code = getattr(error, "code", "OUTPUT_EXISTS")
        print(json.dumps({"ok": False, "code": code}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "AUTHORIZATION",
    "DEFAULT_OUTPUT",
    "DEFAULT_VAULT",
    "DIAGNOSIS_FORMAT",
    "DiagnosisError",
    "diagnose_vault",
    "main",
    "write_new",
]
