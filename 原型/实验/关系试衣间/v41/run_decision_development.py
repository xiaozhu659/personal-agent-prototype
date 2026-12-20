"""Plan, freeze, rehearse and separately authorize v41 model decisions.

No command performs a real network call without a new explicit owner
authorization.  The offline path uses deterministic scripted ports and a
temporary in-process evidence cipher.  The live path additionally requires the
exact v41 marker, saved-DPAPI or injected credentials, an untouched v41
freeze, unused independent ledgers, a new run directory and sufficient
conservative cumulative budget.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
from types import SimpleNamespace
from typing import Any, Callable


HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
PROJECT = HERE.parents[3]
RELATIONSHIP = HERE.parent
V33_ROOT = RELATIONSHIP / "v33"
V23_ROOT = RELATIONSHIP / "v23"
V22_ROOT = RELATIONSHIP / "v22"
OPEN_SOURCE_V22 = HERE.parents[1] / "开源分身" / "v22"
for directory in (V33_ROOT, HERE):
    if str(directory) in sys.path:
        sys.path.remove(str(directory))
    sys.path.insert(0, str(directory))

import cases as v41_cases  # noqa: E402
from engine import DecisionEngineError, run_negotiation  # noqa: E402
from controlled_provider import (  # noqa: E402
    ControlledDecisionProvider,
    DecisionPortError,
)
from decision_contract import (  # noqa: E402
    CANDIDATE_SCHEMA,
    GENERATION_SCHEMA,
    REVIEW_REQUEST_SCHEMA,
    canonical_sha256,
    generation_request,
    review_request,
    seal_decision_frame,
)
from decision_evidence_vault import (  # noqa: E402
    DecisionEvidenceError,
    DecisionEvidenceVault,
    MAX_ATTEMPTS_PER_BATCH,
    VAULT_SCHEMA,
    empty_evidence_payload,
    file_sha256,
    new_run_id,
    utc_now,
)
from offline_ports import (  # noqa: E402
    OfflineDecisionGenerator,
    OfflineDecisionReviewer,
)
import natural_adapters  # noqa: E402


AUTHORIZATION = natural_adapters.AUTHORIZATION
ARTIFACTS = HERE / "artifacts"
# The smoke runner owns the two canonical short names.  Keeping the full
# six-case artifacts separate lets both offline entry points coexist.
FREEZE_PATH = ARTIFACTS / "full-development-freeze-v1.json"
OFFLINE_PATH = ARTIFACTS / "full-offline-development-rehearsal-v1.json"
PLAN_FORMAT = "relationship-fitting-room-v41-autonomous-decision-plan-v1"
FREEZE_FORMAT = "relationship-fitting-room-v41-autonomous-decision-freeze-v1"
OFFLINE_FORMAT = (
    "relationship-fitting-room-v41-offline-autonomous-decision-rehearsal-v1"
)
REPORT_FORMAT = (
    "relationship-fitting-room-v41-autonomous-decision-report-v1"
)
# The complete action and text contract raises the six-case 24-decision upper
# bound to CNY 16.440624.  Keep a rounded program cap; live traffic still
# requires its own exact marker and is not authorized by this constant.
MAX_RUN_CAP_CNY = Decimal("17.00")
OFFLINE_SYNTHETIC_KEY = "sk-v41-offline-fixture-00000001"
EVIDENCE_BATCH_COUNT = 3
EVIDENCE_FILE_NAMES = tuple(
    f"decision-evidence-batch-{index:02d}.dpapi"
    for index in range(1, EVIDENCE_BATCH_COUNT + 1)
)
FATAL_RESULT_CODES = frozenset({
    "AUTHORIZATION_INVALID",
    "BUDGET_LIMIT",
    "CREDENTIAL_INVALID",
    "DECISION_PORT_ACCOUNTING_INVALID",
    "DECISION_PORT_EXECUTION_FAILED",
    "DECISION_PORT_SNAPSHOT_INVALID",
    "DECISION_REVIEW_INVALID",
    "DECISION_REVIEW_REJECTED",
    "EXTERNAL_MODEL_CALL_INVALID",
    "LEDGER_BLOCKED",
    "LEDGER_INCOMPLETE",
    "LEDGER_INVALID",
    "LEDGER_LOCKED",
    "LEDGER_PENDING",
    "LEDGER_POLICY",
    "LIVE_AUTHORIZATION_REQUIRED",
    "MODEL_USAGE_UNVERIFIED",
    "OUTPUT_INCOMPLETE",
    "REQUEST_LIMIT",
    "RESPONSE_UNVERIFIED",
    "TRANSPORT_UNCERTAIN",
})


class DevelopmentError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def boundary_metadata() -> dict[str, Any]:
    return {
        "decision_contract_version": "v41-complete-action-and-text-contract",
        "decision_owner": "current_actor_only",
        "model_selects_structured_action": True,
        "host_validates_after_model_review": True,
        "generation_private_scope": (
            "current_actor_state_and_already_public_history_only"
        ),
        "terms_scope": "simulation_only",
        "same_flash_model_two_call_review": True,
        "review_model_independence": False,
        "v33_external_model_calls_is_host_shadow": True,
        "underlying_model_calls_reported_separately": True,
        "automatic_model_review_is_not_human_or_independent_validation": True,
    }


def _case_documents(cases: tuple[v41_cases.DecisionCase, ...]) -> list[dict[str, Any]]:
    return [
        {
            "case_id": case.scenario.scenario_id,
            "scenario": case.scenario.to_dict(),
            "states": {
                actor_id: state.to_dict()
                for actor_id, state in case.states.items()
            },
            "limits": case.limits.to_dict(),
        }
        for case in cases
    ]


def _four_byte_text(length: int) -> str:
    return "\U00020000" * length


def _max_public_history_items(case: v41_cases.DecisionCase) -> list[dict[str, Any]]:
    """Contract-sized public history used only to bound request bytes."""

    maximum = max(0, case.limits.max_decisions - 1)
    items: list[dict[str, Any]] = []
    for index in range(maximum):
        items.append({
            "decision_id": f"D-{index + 1:04d}",
            "round_index": min(
                case.limits.max_rounds,
                index // 2 + 1,
            ),
            "actor_id": (
                case.scenario.participant_order[index % 2]
            ),
            "action": "counterpropose",
            "topic": _four_byte_text(120),
            "reply_to": "a" * 120,
            "terms": {
                "topic": _four_byte_text(120),
                "resource": _four_byte_text(120),
                "start_minute": 0,
                "end_minute": 1440,
                "effects": [_four_byte_text(80) for _ in range(4)],
                "conditions": [_four_byte_text(120) for _ in range(2)],
                "scope": "simulation_only",
            },
            "question": _four_byte_text(200),
            "reason_code": "A" * 80,
            "boundary": {
                "code": _four_byte_text(64),
                "kind": _four_byte_text(32),
                "blocked_effect": _four_byte_text(64),
                "text": _four_byte_text(180),
            },
            "trial_ready": True,
            "basis": [
                {
                    "source_kind": "public",
                    "source_id": "a" * 120,
                    "epistemic_status": _four_byte_text(24),
                    "statement": _four_byte_text(200),
                }
                for _ in range(3)
            ],
            "public_summary": _four_byte_text(200),
            "signature_sha256": "0" * 64,
            "record_sha256": "1" * 64,
        })
    return items


def _max_candidate(context: Any) -> dict[str, Any]:
    """A contract-sized candidate used only for reviewer upper-bound bytes."""

    return {
        "schema": CANDIDATE_SCHEMA,
        "actor_id": "a" * 120,
        "action": "counterpropose",
        "topic": _four_byte_text(120),
        "reply_to": "a" * 120,
        "terms": {
            "topic": _four_byte_text(120),
            "resource": _four_byte_text(120),
            "start_minute": 0,
            "end_minute": 1440,
            "effects": [_four_byte_text(80) for _ in range(4)],
            "conditions": [_four_byte_text(120) for _ in range(2)],
            "scope": "simulation_only",
        },
        "question": _four_byte_text(200),
        "reason_code": "A" * 80,
        "boundary": {
            "code": _four_byte_text(64),
            "kind": _four_byte_text(32),
            "blocked_effect": _four_byte_text(64),
            "text": _four_byte_text(180),
        },
        "trial_ready": True,
        "basis": [
            {
                "source_kind": "public",
                "source_id": "a" * 120,
                "epistemic_status": _four_byte_text(24),
                "statement": _four_byte_text(200),
            }
            for _ in range(3)
        ],
        "public_summary": _four_byte_text(200),
    }


def _universal_request_bounds(
    cases: tuple[v41_cases.DecisionCase, ...],
) -> tuple[int, int]:
    """Maximum serialized request bytes allowed by v41 output contracts."""

    from contracts import DecisionContext, DecisionLimits

    maximum_generation = 0
    maximum_review = 0
    for case in cases:
        history = _max_public_history_items(case)
        for actor_id in case.scenario.participant_order:
            context = DecisionContext(
                actor_id=actor_id,
                round_index=case.limits.max_rounds,
                scenario=case.scenario,
                private_state=case.states[actor_id],
                public_history=tuple(history),
                limits=case.limits,
            )
            generation_body = natural_adapters.generator_request_body(
                generation_request(context)
            )
            candidate = _max_candidate(context)
            bundle = SimpleNamespace(
                frame=seal_decision_frame(context),
                candidate=candidate,
                candidate_digest=canonical_sha256(candidate),
            )
            review_body = natural_adapters.reviewer_request_body(
                review_request(context, bundle)  # type: ignore[arg-type]
            )
            maximum_generation = max(maximum_generation, len(generation_body))
            maximum_review = max(maximum_review, len(review_body))
    if maximum_generation <= 0 or maximum_review <= 0:
        raise DevelopmentError(
            "v41 请求上界计算失败",
            code="PLAN_BOUND_INVALID",
        )
    return maximum_generation, maximum_review


def development_plan() -> dict[str, Any]:
    cases = v41_cases.build_cases()
    case_docs = _case_documents(cases)
    max_decisions = sum(case.limits.max_decisions for case in cases)
    max_generation_bytes, max_review_bytes = _universal_request_bounds(cases)
    generation_per_call = natural_adapters.generator_reservation(
        max_generation_bytes
    )
    review_per_call = natural_adapters.reviewer_reservation(max_review_bytes)
    generation_total = generation_per_call * max_decisions
    review_total = review_per_call * max_decisions
    combined = generation_total + review_total
    if (
        generation_total > natural_adapters.MAX_PORT_RUN_CAP_CNY
        or review_total > natural_adapters.MAX_PORT_RUN_CAP_CNY
        or combined > MAX_RUN_CAP_CNY
    ):
        raise DevelopmentError(
            "v41 计划超过保守预算硬上限",
            code="BUDGET_LIMIT",
        )
    rows: list[dict[str, Any]] = []
    for case, document in zip(cases, case_docs):
        planned = case.limits.max_decisions
        rows.append({
            "case_id": case.scenario.scenario_id,
            "title": case.scenario.title,
            "actor_ids": list(case.scenario.participant_order),
            "limits": case.limits.to_dict(),
            "case_sha256": canonical_sha256(document),
            "planned_max_decisions": planned,
            "planned_max_generator_calls": planned,
            "planned_max_reviewer_calls": planned,
            "planned_generator_reservation_cny": str(
                generation_per_call * planned
            ),
            "planned_reviewer_reservation_cny": str(
                review_per_call * planned
            ),
        })
    return {
        "format": PLAN_FORMAT,
        "case_count": len(cases),
        "cases": rows,
        "cases_sha256": canonical_sha256(case_docs),
        "planned_max_decisions": max_decisions,
        "planned_max_generator_calls": max_decisions,
        "planned_max_reviewer_calls": max_decisions,
        "max_external_model_calls": max_decisions * 2,
        "request_upper_bound_basis": (
            "contract_max_length_fields_plus_three_public_history_items"
        ),
        "generator_request_upper_bound_bytes": max_generation_bytes,
        "reviewer_request_upper_bound_bytes": max_review_bytes,
        "generator_reservation_per_call_upper_bound_cny": str(
            generation_per_call
        ),
        "reviewer_reservation_per_call_upper_bound_cny": str(
            review_per_call
        ),
        "generator": {
            "provider_id": natural_adapters.GENERATOR_PROVIDER_ID,
            "model_id": natural_adapters.GENERATOR_MODEL_ID,
            "max_calls": max_decisions,
            "max_output_tokens_per_request": (
                natural_adapters.GENERATOR_MAX_OUTPUT_TOKENS
            ),
            "conservative_reservation_cny": str(generation_total),
            "run_cap_cny": str(generation_total),
        },
        "reviewer": {
            "reviewer_id": natural_adapters.REVIEWER_ID,
            "model_id": natural_adapters.REVIEWER_MODEL_ID,
            "max_calls": max_decisions,
            "max_output_tokens_per_request": (
                natural_adapters.REVIEWER_MAX_OUTPUT_TOKENS
            ),
            "conservative_reservation_cny": str(review_total),
            "run_cap_cny": str(review_total),
            "planning_basis": "contract_max_candidate_per_decision",
        },
        "combined_conservative_reservation_cny": str(combined),
        "combined_run_cap_cny": str(MAX_RUN_CAP_CNY),
        "boundary": boundary_metadata(),
    }


def source_hashes() -> dict[str, str]:
    paths = [
        HERE / "decision_contract.py",
        HERE / "cases.py",
        HERE / "offline_ports.py",
        HERE / "controlled_provider.py",
        HERE / "decision_evidence_vault.py",
        HERE / "natural_adapters.py",
        HERE / "run_decision_development.py",
        V33_ROOT / "contracts.py",
        V33_ROOT / "engine.py",
        V33_ROOT / "offline_provider.py",
        V33_ROOT / "cases.py",
        V23_ROOT / "fidelity_adapters.py",
        V22_ROOT / "fidelity_contract.py",
        OPEN_SOURCE_V22 / "v22_client.py",
        PROTOTYPE / "model_profiles.py",
        PROTOTYPE / "deepseek_client.py",
        PROTOTYPE / "local_credentials.py",
    ]
    missing = [str(path) for path in paths if not path.is_file()]
    if missing:
        raise FileNotFoundError("v41 绑定源码缺失：" + ", ".join(missing))
    return {
        str(path.relative_to(PROJECT)).replace("\\", "/"): file_sha256(path)
        for path in sorted(paths)
    }


def _expected_freeze_body() -> dict[str, Any]:
    cases = v41_cases.build_cases()
    case_docs = _case_documents(cases)
    return {
        "format": FREEZE_FORMAT,
        "fresh_development_only": True,
        "real_profile_or_key_access": False,
        "formal_holdout": False,
        "authorization_marker": AUTHORIZATION,
        "live_requires_separate_authorization": True,
        "real_model_calls_executed": 0,
        "evidence_vault_schema": VAULT_SCHEMA,
        "evidence_batch_size": MAX_ATTEMPTS_PER_BATCH,
        "cases": case_docs,
        "cases_sha256": canonical_sha256(case_docs),
        "plan": development_plan(),
        "source_hashes": source_hashes(),
    }


def create_freeze() -> dict[str, Any]:
    record = _expected_freeze_body()
    record["freeze_sha256"] = canonical_sha256(record)
    return record


def verify_freeze(record: object) -> list[dict[str, Any]]:
    if not isinstance(record, dict) or "freeze_sha256" not in record:
        raise DevelopmentError("v41 冻结结构无效", code="FREEZE_INVALID")
    supplied = record.get("freeze_sha256")
    body = {
        key: value
        for key, value in record.items()
        if key != "freeze_sha256"
    }
    if supplied != canonical_sha256(body):
        raise DevelopmentError("v41 冻结摘要不一致", code="FREEZE_TAMPERED")
    expected = _expected_freeze_body()
    if body != expected:
        raise DevelopmentError(
            "v41 冻结内容、来源或源码已漂移",
            code="FREEZE_DRIFT",
        )
    return deepcopy(record["cases"])


def load_freeze(path: Path = FREEZE_PATH) -> dict[str, Any]:
    try:
        record = json.loads(
            Path(path).read_text(encoding="utf-8"),
            object_pairs_hook=_unique_object,
        )
    except (OSError, ValueError, TypeError):
        raise DevelopmentError(
            "v41 冻结无法读取",
            code="FREEZE_INVALID",
        ) from None
    verify_freeze(record)
    return record


def write_new(path: Path, value: object) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def checkpoint(path: Path, value: object) -> None:
    path = Path(path)
    temporary = path.with_name(
        f".{path.name}.{os.getpid()}.{secrets.token_hex(8)}.tmp"
    )
    try:
        with temporary.open("x", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


class ProcessLocalRehearsalCipher:
    """Process-local fake cipher used only for offline wiring checks."""

    def __init__(self) -> None:
        self._values: dict[bytes, bytes] = {}

    def protect(self, plaintext: bytes, entropy: bytes) -> bytes:
        token = (
            "v41-process-local-rehearsal-not-cryptography-"
            + secrets.token_hex(16)
        ).encode("ascii")
        self._values[token] = bytes(plaintext)
        return token

    def unprotect(self, ciphertext: bytes, entropy: bytes) -> bytes:
        if ciphertext not in self._values:
            raise DecisionEvidenceError(
                "v41 离线演练密文不可读取",
                code="REHEARSAL_CIPHER_MISSING",
            )
        return self._values[ciphertext]


def default_ledger_paths(root: Path | None = None) -> tuple[Path, Path]:
    return natural_adapters.default_ledger_paths(root)


class _ScriptedModelTransport:
    def __init__(self) -> None:
        self.posts = 0

    def _decode(self, body: bytes) -> tuple[str, dict[str, Any]]:
        envelope = json.loads(body.decode("utf-8"))
        request = json.loads(envelope["messages"][1]["content"])
        return envelope["model"], request

    def _response(
        self,
        *,
        body: bytes,
        model_id: str,
        content: str,
        completion_tokens: int,
    ) -> bytes:
        return json.dumps(
            {
                "model": model_id,
                "choices": [{
                    "message": {"content": content},
                    "finish_reason": "stop",
                }],
                "usage": {
                    "prompt_tokens": min(len(body), 4000),
                    "completion_tokens": completion_tokens,
                },
                "system_fingerprint": "v41-offline-scripted-transport",
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")


class ScriptedGeneratorTransport(_ScriptedModelTransport):
    def __init__(self) -> None:
        super().__init__()
        self._fixture = OfflineDecisionGenerator()

    def post(self, url, body, headers, timeout):
        self.posts += 1
        model, request = self._decode(body)
        if (
            model != natural_adapters.GENERATOR_MODEL_ID
            or request.get("schema") != GENERATION_SCHEMA
        ):
            raise AssertionError("脚本运输收到的 v41 生成请求不符")
        content = self._fixture.generate(request)
        return self._response(
            body=body,
            model_id=natural_adapters.GENERATOR_MODEL_ID,
            content=content,
            completion_tokens=180,
        )


class ScriptedReviewerTransport(_ScriptedModelTransport):
    def __init__(self) -> None:
        super().__init__()
        self._fixture = OfflineDecisionReviewer()

    def post(self, url, body, headers, timeout):
        self.posts += 1
        model, request = self._decode(body)
        if (
            model != natural_adapters.REVIEWER_MODEL_ID
            or request.get("schema") != REVIEW_REQUEST_SCHEMA
        ):
            raise AssertionError("脚本运输收到的 v41 复核请求不符")
        content = self._fixture.review(request)
        return self._response(
            body=body,
            model_id=natural_adapters.REVIEWER_MODEL_ID,
            content=content,
            completion_tokens=120,
        )


def _new_clients(
    plan: dict[str, Any],
    generation_ledger: Path,
    reviewer_ledger: Path,
    *,
    authorization: str | None,
    credential_loader: Callable[[], str] | None,
    generator_transport: Any,
    reviewer_transport: Any,
    budget_reader: Callable[[Path], dict[str, Any]],
) -> tuple[Any, Any]:
    generator = natural_adapters.DeepSeekAutonomousDecisionGeneratorClient(
        generation_ledger,
        authorization=authorization,
        max_calls=plan["generator"]["max_calls"],
        run_cap=Decimal(plan["generator"]["run_cap_cny"]),
        credential_loader=credential_loader,
        transport=generator_transport,
        budget_reader=budget_reader,
    )
    reviewer = natural_adapters.DeepSeekAutonomousDecisionReviewerClient(
        reviewer_ledger,
        authorization=authorization,
        max_calls=plan["reviewer"]["max_calls"],
        run_cap=Decimal(plan["reviewer"]["run_cap_cny"]),
        credential_loader=credential_loader,
        transport=reviewer_transport,
        budget_reader=budget_reader,
    )
    return generator, reviewer


def _evidence_paths(root: Path) -> list[Path]:
    return [Path(root) / name for name in EVIDENCE_FILE_NAMES]


def _init_evidence_vaults(
    root: Path,
    *,
    cipher: Any,
    run_id: str,
    freeze_sha256: str,
    generator_provider_id: str,
    generator_model_id: str,
    reviewer_id: str,
    reviewer_model_id: str,
) -> tuple[list[DecisionEvidenceVault], list[dict[str, Any]]]:
    vaults: list[DecisionEvidenceVault] = []
    payloads: list[dict[str, Any]] = []
    for path in _evidence_paths(root):
        vault = DecisionEvidenceVault(path, cipher=cipher)
        payload = empty_evidence_payload(
            run_id,
            freeze_sha256,
            generator_provider_id=generator_provider_id,
            generator_model_id=generator_model_id,
            reviewer_id=reviewer_id,
            reviewer_model_id=reviewer_model_id,
        )
        vault.save(payload)
        vaults.append(vault)
        payloads.append(payload)
    return vaults, payloads


def _reload_evidence(
    root: Path,
    *,
    cipher: Any,
    freeze_sha256: str,
) -> list[dict[str, Any]]:
    reloaded: list[dict[str, Any]] = []
    for path in _evidence_paths(root):
        payload = DecisionEvidenceVault(path, cipher=cipher).load()
        if payload["freeze_sha256"] != freeze_sha256:
            raise DecisionEvidenceError(
                "v41 证据库冻结摘要不匹配",
                code="DECISION_EVIDENCE_FREEZE_MISMATCH",
            )
        reloaded.append(payload)
    return reloaded


def _evidence_summary(
    root: Path,
    payloads: list[dict[str, Any]],
    *,
    cipher_label: str,
) -> dict[str, Any]:
    batches: list[dict[str, Any]] = []
    for path, payload in zip(_evidence_paths(root), payloads):
        batches.append({
            "file_name": path.name,
            "sha256": file_sha256(path),
            "record_count": len(payload["attempts"]),
        })
    attempts = [
        attempt
        for payload in payloads
        for attempt in payload["attempts"]
    ]
    return {
        "schema": VAULT_SCHEMA,
        "batch_count": len(payloads),
        "max_attempts_per_batch": MAX_ATTEMPTS_PER_BATCH,
        "record_count": len(attempts),
        "generated_raw_captured": sum(
            attempt["generated"]["raw"] is not None
            for attempt in attempts
        ),
        "reviewed_raw_captured": sum(
            attempt["reviewed"]["raw"] is not None
            for attempt in attempts
        ),
        "generated_raw_truncated_or_unavailable": sum(
            attempt["generated"]["raw"] is None
            for attempt in attempts
        ),
        "reviewed_raw_truncated_or_unavailable": sum(
            attempt["reviewed"]["raw"] is None
            for attempt in attempts
        ),
        "cipher": cipher_label,
        "plaintext_exported": False,
        "batches": batches,
    }


def _public_attempt(
    evidence: dict[str, Any],
    *,
    sequence: int,
) -> dict[str, Any]:
    return {
        "sequence": sequence,
        "case_id": evidence["case_id"],
        "actor_id": evidence["actor_id"],
        "round_index": evidence["round_index"],
        "stage": evidence["stage"],
        "review_accepted": evidence["review_accepted"],
        "result_code": evidence["result_code"],
        "action": evidence["action"],
        "frame_digest": evidence["frame_digest"],
        "candidate_digest": evidence["candidate_digest"],
        "verdict": evidence["verdict"],
        "generation_calls_delta": evidence["generation_calls_delta"],
        "review_calls_delta": evidence["review_calls_delta"],
        "external_model_calls_delta": evidence[
            "external_model_calls_delta"
        ],
        "generated_raw_saved": evidence["generated"]["raw"] is not None,
        "reviewed_raw_saved": evidence["reviewed"]["raw"] is not None,
        "generated_raw_digest": evidence["generated"]["sha256"],
        "reviewed_raw_digest": evidence["reviewed"]["sha256"],
        "same_model_two_call_review": True,
        "review_model_independence": False,
        "host_shadow_external_model_calls": 0,
    }


def _port_totals(port: object, call_key: str) -> tuple[int, int]:
    snapshot = port.snapshot()  # type: ignore[attr-defined]
    return snapshot[call_key], snapshot["external_model_calls"]


def _error_code(error: BaseException, provider: Any) -> str:
    code = getattr(error, "code", None)
    if isinstance(code, str) and code:
        if code == "PROVIDER_DECISION_FAILED":
            evidence = provider.last_evidence
            if isinstance(evidence, dict) and evidence.get("result_code"):
                return str(evidence["result_code"])
        return code
    return "CASE_EXECUTION_FAILED"


def _result_summary(result: Any) -> dict[str, Any]:
    return {
        "status": "completed",
        "completed": True,
        "error_code": "",
        "actions": [item["action"] for item in result.decisions],
        "decision_count": result.decision_count,
        "rounds_started": result.rounds_started,
        "stop_reason": result.stop_reason,
        "rule_draft_count": len(result.rule_drafts),
        "open_item_count": len(result.open_items),
        "pending_human_count": len(result.pending_human),
        "v33_result_sha256": result.report_sha256,
        "v33_external_model_calls_host_shadow": result.external_model_calls,
    }


def _execute_cases(
    cases: tuple[v41_cases.DecisionCase, ...],
    generator: Any,
    reviewer: Any,
    *,
    allow_external_model_calls: bool,
    on_attempt: Callable[[dict[str, Any]], None] | None = None,
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    str,
    int,
]:
    rows: list[dict[str, Any]] = []
    case_summaries: list[dict[str, Any]] = []
    fatal_code = ""
    completed_decisions = 0

    for case in cases:
        case_id = case.scenario.scenario_id
        before_g_calls, before_g_external = _port_totals(
            generator,
            "generation_calls",
        )
        before_r_calls, before_r_external = _port_totals(
            reviewer,
            "review_calls",
        )

        def record(evidence: dict[str, Any]) -> None:
            sequence = len(rows) + 1
            public = _public_attempt(evidence, sequence=sequence)
            if on_attempt is not None:
                try:
                    on_attempt(evidence)
                except Exception as error:
                    public["review_accepted"] = False
                    public["result_code"] = str(
                        getattr(
                            error,
                            "code",
                            "DECISION_EVIDENCE_PERSIST_FAILED",
                        )
                    )
                    rows.append(public)
                    raise
            rows.append(public)

        provider = ControlledDecisionProvider(
            generator,
            reviewer,
            allow_external_model_calls=allow_external_model_calls,
            on_attempt=record,
        )
        try:
            result = run_negotiation(
                scenario=case.scenario,
                states=case.states,
                provider=provider,
                limits=case.limits,
            )
        except Exception as error:
            after_g_calls, after_g_external = _port_totals(
                generator,
                "generation_calls",
            )
            after_r_calls, after_r_external = _port_totals(
                reviewer,
                "review_calls",
            )
            code = _error_code(error, provider)
            case_summaries.append({
                "case_id": case_id,
                "title": case.scenario.title,
                "status": "stopped",
                "completed": False,
                "error_code": code,
                "actions": [],
                "decision_count": 0,
                "decision_attempts": provider.snapshot().decision_calls,
                "generation_calls_delta": after_g_calls - before_g_calls,
                "review_calls_delta": after_r_calls - before_r_calls,
                "external_model_calls_delta": (
                    after_g_external
                    - before_g_external
                    + after_r_external
                    - before_r_external
                ),
                "v33_external_model_calls_host_shadow": 0,
            })
            fatal_code = code
            break
        after_g_calls, after_g_external = _port_totals(
            generator,
            "generation_calls",
        )
        after_r_calls, after_r_external = _port_totals(
            reviewer,
            "review_calls",
        )
        summary = {
            "case_id": case_id,
            "title": case.scenario.title,
            **_result_summary(result),
            "decision_attempts": provider.snapshot().decision_calls,
            "generation_calls_delta": after_g_calls - before_g_calls,
            "review_calls_delta": after_r_calls - before_r_calls,
            "external_model_calls_delta": (
                after_g_external
                - before_g_external
                + after_r_external
                - before_r_external
            ),
        }
        case_summaries.append(summary)
        completed_decisions += result.decision_count
    return rows, case_summaries, fatal_code, completed_decisions


def _action_summary(
    cases: list[dict[str, Any]],
) -> dict[str, Any]:
    counts: dict[str, int] = {}
    for case in cases:
        for action in case.get("actions", []):
            counts[action] = counts.get(action, 0) + 1
    return {
        "counts": dict(sorted(counts.items())),
        "covered": sorted(
            action
            for action, count in counts.items()
            if count
        ),
        "decision_count": sum(counts.values()),
    }


def run_offline(record: dict[str, Any] | None = None) -> dict[str, Any]:
    frozen = create_freeze() if record is None else record
    verify_freeze(frozen)
    cases = v41_cases.build_cases()
    plan = frozen["plan"]
    generator = OfflineDecisionGenerator()
    reviewer = OfflineDecisionReviewer()
    with tempfile.TemporaryDirectory(prefix="dorm-v41-offline-") as temporary:
        root = Path(temporary)
        cipher = ProcessLocalRehearsalCipher()
        run_id = new_run_id()
        vaults, payloads = _init_evidence_vaults(
            root,
            cipher=cipher,
            run_id=run_id,
            freeze_sha256=frozen["freeze_sha256"],
            generator_provider_id=generator.provider_id,
            generator_model_id=generator.model_id,
            reviewer_id=reviewer.reviewer_id,
            reviewer_model_id=reviewer.model_id,
        )

        def save_attempt(evidence: dict[str, Any]) -> None:
            sequence = len(
                [
                    item
                    for payload in payloads
                    for item in payload["attempts"]
                ]
            )
            batch_index = sequence // MAX_ATTEMPTS_PER_BATCH
            batch_sequence = sequence % MAX_ATTEMPTS_PER_BATCH + 1
            if batch_index >= len(vaults):
                raise DecisionEvidenceError(
                    "v41 证据批次数超过冻结计划",
                    code="DECISION_EVIDENCE_BATCH_LIMIT",
                )
            attempt = deepcopy(evidence)
            attempt["sequence"] = batch_sequence
            attempt["captured_at"] = utc_now()
            payloads[batch_index]["attempts"].append(attempt)
            payloads[batch_index]["updated_at"] = utc_now()
            vaults[batch_index].save(payloads[batch_index])

        rows, case_summaries, fatal_code, completed_decisions = (
            _execute_cases(
                cases,
                generator,
                reviewer,
                allow_external_model_calls=False,
                on_attempt=save_attempt,
            )
        )
        reloaded = _reload_evidence(
            root,
            cipher=cipher,
            freeze_sha256=frozen["freeze_sha256"],
        )
        evidence = _evidence_summary(
            root,
            reloaded,
            cipher_label="process_local_rehearsal_not_cryptography",
        )
        evidence["reloaded_verified"] = True
    accepted = sum(bool(row["review_accepted"]) for row in rows)
    action_summary = _action_summary(case_summaries)
    return {
        "format": OFFLINE_FORMAT,
        "mode": "offline_scripted_ports_with_temporary_evidence_batches",
        "status": "stopped" if fatal_code else "completed",
        "fatal_code": fatal_code,
        "offline": True,
        "real_profile_or_key_access": False,
        "real_network_calls": 0,
        "freeze_sha256": frozen["freeze_sha256"],
        "boundary": boundary_metadata(),
        "plan": plan,
        "cases_total": len(cases),
        "cases_completed": sum(
            bool(case["completed"]) for case in case_summaries
        ),
        "decision_attempts": len(rows),
        "accepted_by_model_review": accepted,
        "rejected_or_failed": len(rows) - accepted,
        "engine_completed_decisions": completed_decisions,
        "underlying_external_model_calls_reported": (
            generator.external_model_calls
            + reviewer.external_model_calls
        ),
        "v33_host_shadow_external_model_calls": sum(
            case.get("v33_external_model_calls_host_shadow", 0)
            for case in case_summaries
        ),
        "generator_attempts": generator.snapshot()["generation_calls"],
        "reviewer_attempts": reviewer.snapshot()["review_calls"],
        "actions": action_summary,
        "cases": case_summaries,
        "rows": rows,
        "evidence": evidence,
        "evidence_vaults_are_temporary_and_deleted": True,
        "public_report_contains_candidate_text_or_raw_review": False,
        "same_flash_model_two_call_review": False,
        "offline_fixture_model_ids": {
            "generator": generator.model_id,
            "reviewer": reviewer.model_id,
        },
        "automatic_scripted_acceptance_is_not_semantic_quality": True,
    }


def execute_live(
    run_dir: Path,
    *,
    authorization: str | None,
    use_saved_key: bool = False,
    credential_loader: Callable[[], str] | None = None,
    generator_transport: Any = None,
    reviewer_transport: Any = None,
    budget_reader: Callable[[Path], dict[str, Any]] = (
        natural_adapters.v23_adapters.budget_inventory
    ),
    generation_ledger_path: Path | None = None,
    reviewer_ledger_path: Path | None = None,
    freeze_path: Path = FREEZE_PATH,
    cipher: Any = None,
) -> dict[str, Any]:
    if authorization != AUTHORIZATION:
        raise DevelopmentError(
            "v41 自主决定调用尚未得到精确授权",
            code="AUTHORIZATION_REQUIRED",
        )
    if credential_loader is None and not use_saved_key:
        raise DevelopmentError(
            "live 必须显式选择保存的 DPAPI 凭据或注入测试读取器",
            code="CREDENTIAL_SOURCE_REQUIRED",
        )
    run_dir = Path(run_dir).expanduser().resolve()
    if run_dir.exists():
        raise FileExistsError("v41 运行目录已存在，不覆盖、不重跑")
    record = load_freeze(freeze_path)
    plan = record["plan"]
    cases = v41_cases.build_cases()

    if generation_ledger_path is None or reviewer_ledger_path is None:
        default_generation, default_reviewer = default_ledger_paths()
        generation_ledger_path = Path(
            generation_ledger_path or default_generation
        )
        reviewer_ledger_path = Path(
            reviewer_ledger_path or default_reviewer
        )
    generation_ledger_path = Path(generation_ledger_path)
    reviewer_ledger_path = Path(reviewer_ledger_path)
    if generation_ledger_path == reviewer_ledger_path:
        raise DevelopmentError(
            "v41 生成与复核必须使用独立费用台账",
            code="LEDGER_POLICY",
        )
    if generation_ledger_path.parent != reviewer_ledger_path.parent:
        raise DevelopmentError(
            "v41 双端口台账必须位于同一预算范围",
            code="LEDGER_POLICY",
        )
    if generation_ledger_path.exists() or reviewer_ledger_path.exists():
        raise FileExistsError("v41 台账已存在，不自动覆盖或重跑")
    ledger_root = generation_ledger_path.parent
    required = Decimal(plan["combined_conservative_reservation_cny"])
    if required > MAX_RUN_CAP_CNY:
        raise DevelopmentError("v41 计划超过本轮上限", code="BUDGET_LIMIT")
    try:
        inventory = budget_reader(ledger_root)
        remaining = Decimal(inventory["remaining_cny"])
    except Exception:
        raise DevelopmentError(
            "v41 累计预算状态无效",
            code="BUDGET_LIMIT",
        ) from None
    if not remaining.is_finite() or remaining < required:
        raise DevelopmentError("v41 累计预算不足", code="BUDGET_LIMIT")

    run_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
    report_path = run_dir / "live-report-v1.json"
    run_id = new_run_id()
    cipher_label = (
        "windows_dpapi_current_user"
        if cipher is None
        else "injected_test_cipher"
    )
    vaults, payloads = _init_evidence_vaults(
        run_dir,
        cipher=cipher,
        run_id=run_id,
        freeze_sha256=record["freeze_sha256"],
        generator_provider_id=natural_adapters.GENERATOR_PROVIDER_ID,
        generator_model_id=natural_adapters.GENERATOR_MODEL_ID,
        reviewer_id=natural_adapters.REVIEWER_ID,
        reviewer_model_id=natural_adapters.REVIEWER_MODEL_ID,
    )
    report: dict[str, Any] = {
        "format": REPORT_FORMAT,
        "mode": "controlled_v41_autonomous_structured_decisions",
        "status": "prepared",
        "offline": False,
        "run_id": run_id,
        "real_profile_access": False,
        "formal_holdout": False,
        "boundary": boundary_metadata(),
        "plan": plan,
        "freeze_sha256": record["freeze_sha256"],
        "budget_before": inventory,
        "credential_sources": {
            "generator": "not_loaded",
            "reviewer": "not_loaded",
        },
        "public_report_contains_candidate_text_or_raw_review": False,
        "evidence": _evidence_summary(
            run_dir,
            payloads,
            cipher_label=cipher_label,
        ),
    }
    report["evidence"]["reloaded_verified"] = False
    write_new(report_path, report)

    generator: Any = None
    reviewer: Any = None
    rows: list[dict[str, Any]] = []
    case_summaries: list[dict[str, Any]] = []
    fatal_code = ""
    completed_decisions = 0
    try:
        generator, reviewer = _new_clients(
            plan,
            generation_ledger_path,
            reviewer_ledger_path,
            authorization=authorization,
            credential_loader=credential_loader,
            generator_transport=generator_transport,
            reviewer_transport=reviewer_transport,
            budget_reader=budget_reader,
        )

        def save_attempt(evidence: dict[str, Any]) -> None:
            sequence = len(
                [
                    item
                    for payload in payloads
                    for item in payload["attempts"]
                ]
            )
            batch_index = sequence // MAX_ATTEMPTS_PER_BATCH
            batch_sequence = sequence % MAX_ATTEMPTS_PER_BATCH + 1
            if batch_index >= len(vaults):
                raise DecisionEvidenceError(
                    "v41 证据批次数超过冻结计划",
                    code="DECISION_EVIDENCE_BATCH_LIMIT",
                )
            attempt = deepcopy(evidence)
            attempt["sequence"] = batch_sequence
            attempt["captured_at"] = utc_now()
            payloads[batch_index]["attempts"].append(attempt)
            payloads[batch_index]["updated_at"] = utc_now()
            vaults[batch_index].save(payloads[batch_index])
            report["rows"] = deepcopy(rows)
            report["decision_attempts"] = len(rows)
            report["evidence"] = _evidence_summary(
                run_dir,
                payloads,
                cipher_label=cipher_label,
            )
            report["evidence"]["reloaded_verified"] = False
            checkpoint(report_path, report)

        rows, case_summaries, fatal_code, completed_decisions = (
            _execute_cases(
                cases,
                generator,
                reviewer,
                allow_external_model_calls=True,
                on_attempt=save_attempt,
            )
        )
        report.update({
            "status": "stopped" if fatal_code else "completed",
            "fatal_code": fatal_code,
            "cases": case_summaries,
            "rows": rows,
            "cases_total": len(cases),
            "cases_completed": sum(
                bool(case["completed"]) for case in case_summaries
            ),
            "decision_attempts": len(rows),
            "accepted_by_model_review": sum(
                bool(row["review_accepted"]) for row in rows
            ),
            "rejected_or_failed": sum(
                not bool(row["review_accepted"]) for row in rows
            ),
            "engine_completed_decisions": completed_decisions,
            "actions": _action_summary(case_summaries),
            "autonomous_decision_complete": (
                len(case_summaries) == len(cases)
                and all(bool(case["completed"]) for case in case_summaries)
                and len(rows) > 0
                and all(bool(row["review_accepted"]) for row in rows)
            ),
        })
    except KeyboardInterrupt:
        report.update(
            status="stopped",
            fatal_code="INTERRUPTED",
            rows=rows,
            cases=case_summaries,
            cases_total=len(cases),
            cases_completed=sum(
                bool(case["completed"]) for case in case_summaries
            ),
            autonomous_decision_complete=False,
        )
    except Exception as error:
        report.update(
            status="stopped",
            fatal_code=str(
                getattr(error, "code", "DECISION_DEVELOPMENT_FAILED")
            ),
            rows=rows,
            cases=case_summaries,
            cases_total=len(cases),
            cases_completed=sum(
                bool(case["completed"]) for case in case_summaries
            ),
            autonomous_decision_complete=False,
        )

    if generator is not None:
        report["credential_sources"]["generator"] = generator.credential_source
        report["generator_transport_attempts"] = (
            generator.external_model_calls
        )
        report["generator_audits"] = generator.audits
        report["generator_ledger"] = generator.ledger.summary()
    if reviewer is not None:
        report["credential_sources"]["reviewer"] = reviewer.credential_source
        report["reviewer_transport_attempts"] = (
            reviewer.external_model_calls
        )
        report["reviewer_audits"] = reviewer.audits
        report["reviewer_ledger"] = reviewer.ledger.summary()
    report["underlying_external_model_calls_reported"] = (
        getattr(generator, "external_model_calls", 0)
        + getattr(reviewer, "external_model_calls", 0)
    )
    report["v33_host_shadow_external_model_calls"] = sum(
        case.get("v33_external_model_calls_host_shadow", 0)
        for case in case_summaries
    )
    try:
        reloaded = _reload_evidence(
            run_dir,
            cipher=cipher,
            freeze_sha256=record["freeze_sha256"],
        )
        report["evidence"] = _evidence_summary(
            run_dir,
            reloaded,
            cipher_label=cipher_label,
        )
        report["evidence"]["reloaded_verified"] = True
    except Exception as error:
        report["evidence"]["reloaded_verified"] = False
        report["status"] = "stopped"
        report["fatal_code"] = str(
            getattr(error, "code", "DECISION_EVIDENCE_RELOAD_FAILED")
        )
    try:
        report["budget_after"] = budget_reader(ledger_root)
    except Exception:
        report["budget_after"] = {"status": "unverified"}
    report["updated_at"] = utc_now()
    checkpoint(report_path, report)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="v41 模型自主结构化决定冻结与单独授权开发运行器"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("plan")
    freeze_command = commands.add_parser("freeze")
    freeze_command.add_argument("--output", type=Path, default=FREEZE_PATH)
    offline_command = commands.add_parser("offline")
    offline_command.add_argument("--freeze", type=Path, default=FREEZE_PATH)
    offline_command.add_argument("--output", type=Path)
    live_command = commands.add_parser("live")
    live_command.add_argument("--freeze", type=Path, default=FREEZE_PATH)
    live_command.add_argument("--run-dir", type=Path, required=True)
    live_command.add_argument("--authorization")
    live_command.add_argument("--use-saved-key", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            print(json.dumps(
                development_plan(),
                ensure_ascii=False,
                indent=2,
            ))
            return 0
        if args.command == "freeze":
            write_new(args.output, create_freeze())
            print(f"v41 冻结完成：{args.output}")
            return 0
        if args.command == "offline":
            report = run_offline(load_freeze(args.freeze))
            if args.output is not None:
                write_new(args.output, report)
                print(f"v41 决策离线演练：{args.output}")
            else:
                print(json.dumps({
                    "status": report["status"],
                    "cases_completed": report["cases_completed"],
                    "decision_attempts": report["decision_attempts"],
                    "real_network_calls": 0,
                }, ensure_ascii=False))
            return 0 if (
                report["status"] == "completed"
                and report["cases_completed"] == report["cases_total"]
                and report["evidence"]["reloaded_verified"]
            ) else 1
        report = execute_live(
            args.run_dir,
            authorization=args.authorization,
            use_saved_key=args.use_saved_key,
            freeze_path=args.freeze,
        )
        print(
            f"v41 模型自主决定状态：{report['status']}，"
            f"底层调用 {report.get('underlying_external_model_calls_reported', 0)}"
        )
        return 0 if report.get("status") in {"completed", "stopped"} else 1
    except (
        DevelopmentError,
        FileExistsError,
        DecisionEvidenceError,
        DecisionPortError,
    ) as error:
        code = getattr(error, "code", "OUTPUT_EXISTS")
        print(json.dumps({"ok": False, "code": code}, ensure_ascii=False))
        return 2
    except natural_adapters.AdapterError as error:
        print(json.dumps({"ok": False, "code": error.code}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "AUTHORIZATION",
    "DevelopmentError",
    "EVIDENCE_BATCH_COUNT",
    "EVIDENCE_FILE_NAMES",
    "FREEZE_FORMAT",
    "FREEZE_PATH",
    "MAX_RUN_CAP_CNY",
    "OFFLINE_FORMAT",
    "OFFLINE_PATH",
    "OFFLINE_SYNTHETIC_KEY",
    "PLAN_FORMAT",
    "ProcessLocalRehearsalCipher",
    "REPORT_FORMAT",
    "ScriptedGeneratorTransport",
    "ScriptedReviewerTransport",
    "boundary_metadata",
    "checkpoint",
    "create_freeze",
    "default_ledger_paths",
    "development_plan",
    "execute_live",
    "load_freeze",
    "main",
    "run_offline",
    "source_hashes",
    "verify_freeze",
    "write_new",
]
