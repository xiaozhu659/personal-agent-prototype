"""Plan, freeze, rehearse and separately authorize v35 Flash expression.

No command performs a real network call without a new explicit owner
authorization.  The live path requires the exact v35 marker, saved-key or
injected credentials, an untouched v2 freeze, unused v35 ledgers, a new run
directory and sufficient conservative cumulative budget.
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
from typing import Any, Callable


HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
PROJECT = HERE.parents[3]
RELATIONSHIP = HERE.parent
V22_ROOT = RELATIONSHIP / "v22"
V23_ROOT = RELATIONSHIP / "v23"
V24_ROOT = RELATIONSHIP / "v24"
V25_ROOT = RELATIONSHIP / "v25"
OPEN_SOURCE_V22 = HERE.parents[1] / "开源分身" / "v22"
for directory in (HERE, V24_ROOT):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import natural_adapters  # noqa: E402
from expression_contract import (  # noqa: E402
    ExpressionBundle,
    canonical_sha256,
    generation_request,
    review_request,
    seal_expression_frame,
)
from expression_execution import execute_captured_expression  # noqa: E402
from offline_ports import (  # noqa: E402
    OfflineAtomEchoExpressionGenerator,
    OfflineFaithfulExpressionReviewer,
)
from source_cases import load_expression_cases  # noqa: E402
from evidence_vault import (  # noqa: E402
    EvidenceVault,
    EvidenceVaultError,
    VAULT_SCHEMA,
    empty_evidence_payload,
    new_run_id,
    utc_now,
)

# Importing the adapters above installs the shared budget reader's module path.
from fidelity_adapters import budget_inventory  # noqa: E402


AUTHORIZATION = natural_adapters.AUTHORIZATION
ARTIFACTS = HERE / "artifacts"
FREEZE_PATH = ARTIFACTS / "development-freeze-v2.json"
OFFLINE_PATH = ARTIFACTS / "offline-flash-development-rehearsal-v1.json"
PLAN_FORMAT = "relationship-fitting-room-v35-decision-expression-plan-v1"
FREEZE_FORMAT = "relationship-fitting-room-v35-decision-expression-freeze-v2"
OFFLINE_FORMAT = (
    "relationship-fitting-room-v35-offline-flash-expression-rehearsal-v1"
)
REPORT_FORMAT = "relationship-fitting-room-v35-decision-expression-report-v1"
CATALOG_ID = "v34-public-decisions-controlled-expression-18"
MAX_RUN_CAP_CNY = Decimal("3.00")
OFFLINE_SYNTHETIC_KEY = "sk-v35-offline-fixture-00000001"
EVIDENCE_BATCH_SIZE = 8
EVIDENCE_FILE_NAMES = (
    "wording-evidence-batch-01.dpapi",
    "wording-evidence-batch-02.dpapi",
    "wording-evidence-batch-03.dpapi",
)
FATAL_RESULT_CODES = frozenset({
    "AUTHORIZATION_INVALID",
    "BUDGET_LIMIT",
    "CREDENTIAL_INVALID",
    "EXPRESSION_CALL_COUNT_INVALID",
    "EXPRESSION_PROVIDER_INVALID",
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
        "presentation_contract_version": "v35",
        "source_decision_owner": "v34_public_decision",
        "dialogue_channel": "reviewed_natural_speech_bubble",
        "host_labels": "derived_only_from_fixed_decision_structure",
        "generation_exposes_private_basis": False,
        "generation_exposes_conditions_or_boundary_structure": False,
        "model_text_used_to_choose_labels": False,
        "host_suffix_appended": False,
        "same_flash_model_two_call_review": True,
        "review_model_independence": False,
    }


def _reviewer_upper_bound_request(
    case: dict[str, Any],
) -> dict[str, Any]:
    placeholder = "测" * 300
    bundle = ExpressionBundle(
        frame=seal_expression_frame(case),
        candidate_text=placeholder,
        candidate_digest="f" * 64,
        rendered_text=placeholder,
    )
    return review_request(case, bundle)


def development_plan() -> dict[str, Any]:
    cases, source = load_expression_cases()
    rows: list[dict[str, Any]] = []
    generation_total = Decimal("0")
    review_upper_total = Decimal("0")
    for case in cases:
        generation_object = generation_request(case)
        generation_body = natural_adapters.generator_request_body(
            generation_object
        )
        generation_held = natural_adapters.generator_reservation(
            len(generation_body)
        )
        review_body = natural_adapters.reviewer_request_body(
            _reviewer_upper_bound_request(case)
        )
        review_held = natural_adapters.reviewer_reservation(len(review_body))
        generation_total += generation_held
        review_upper_total += review_held
        rows.append({
            "case_id": case["case_id"],
            "source_decision_id": case["source_decision_id"],
            "actor_id": case["actor_id"],
            "action_type": case["action_type"],
            "frame_digest": seal_expression_frame(case)["frame_digest"],
            "generation_request_canonical_sha256": canonical_sha256(
                generation_object
            ),
            "generation_request_bytes": len(generation_body),
            "generation_reservation_cny": str(generation_held),
            "generation_request_digest": hashlib.sha256(
                generation_body
            ).hexdigest(),
            "reviewer_upper_bound_request_bytes": len(review_body),
            "reviewer_upper_bound_reservation_cny": str(review_held),
            "reviewer_upper_bound_request_digest": hashlib.sha256(
                review_body
            ).hexdigest(),
            "planned_generator_calls": 1,
            "planned_reviewer_calls": 1,
        })
    combined = generation_total + review_upper_total
    if (
        generation_total > natural_adapters.MAX_PORT_RUN_CAP_CNY
        or review_upper_total > natural_adapters.MAX_PORT_RUN_CAP_CNY
        or combined > MAX_RUN_CAP_CNY
    ):
        raise DevelopmentError(
            "v35 计划超过保守预算硬上限",
            code="BUDGET_LIMIT",
        )
    return {
        "format": PLAN_FORMAT,
        "catalog_id": CATALOG_ID,
        "source": deepcopy(source),
        "case_count": len(cases),
        "action_counts": {
            action: sum(case["action_type"] == action for case in cases)
            for action in sorted({case["action_type"] for case in cases})
        },
        "cases": rows,
        "boundary": boundary_metadata(),
        "generator": {
            "provider_id": natural_adapters.GENERATOR_PROVIDER_ID,
            "model_id": natural_adapters.GENERATOR_MODEL_ID,
            "max_calls": len(cases),
            "max_output_tokens_per_request": (
                natural_adapters.GENERATOR_MAX_OUTPUT_TOKENS
            ),
            "conservative_reservation_cny": str(generation_total),
            "run_cap_cny": str(generation_total),
        },
        "reviewer": {
            "reviewer_id": natural_adapters.REVIEWER_ID,
            "model_id": natural_adapters.REVIEWER_MODEL_ID,
            "max_calls": len(cases),
            "max_output_tokens_per_request": (
                natural_adapters.REVIEWER_MAX_OUTPUT_TOKENS
            ),
            "conservative_reservation_cny": str(review_upper_total),
            "run_cap_cny": str(review_upper_total),
            "planning_basis": "worst_case_300_character_bubble_per_case",
        },
        "max_external_model_calls": len(cases) * 2,
        "combined_conservative_reservation_cny": str(combined),
        "combined_run_cap_cny": str(MAX_RUN_CAP_CNY),
    }


def source_hashes() -> dict[str, str]:
    paths = [
        HERE / "expression_contract.py",
        HERE / "source_cases.py",
        HERE / "offline_ports.py",
        HERE / "natural_adapters.py",
        HERE / "expression_execution.py",
        HERE / "run_expression_development.py",
        V25_ROOT / "revision_adapters.py",
        V25_ROOT / "wording_boundary.py",
        V23_ROOT / "fidelity_adapters.py",
        V22_ROOT / "fidelity_contract.py",
        V24_ROOT / "evidence_vault.py",
        OPEN_SOURCE_V22 / "v22_client.py",
        PROTOTYPE / "model_profiles.py",
        PROTOTYPE / "deepseek_client.py",
        PROTOTYPE / "local_credentials.py",
    ]
    missing = [str(path) for path in paths if not path.is_file()]
    if missing:
        raise FileNotFoundError("v35 绑定源码缺失：" + ", ".join(missing))
    return {
        str(path.relative_to(PROJECT)).replace("\\", "/"): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in sorted(paths)
    }


def _expected_freeze_body() -> dict[str, Any]:
    cases, source = load_expression_cases()
    return {
        "format": FREEZE_FORMAT,
        "catalog_id": CATALOG_ID,
        "fresh_development_only": True,
        "real_profile_or_key_access": False,
        "formal_holdout": False,
        "authorization_marker": AUTHORIZATION,
        "live_requires_separate_authorization": True,
        "real_model_calls_executed": 0,
        "evidence_vault_schema": VAULT_SCHEMA,
        "evidence_batch_size": EVIDENCE_BATCH_SIZE,
        "source": source,
        "cases": cases,
        "cases_sha256": canonical_sha256(cases),
        "plan": development_plan(),
        "source_hashes": source_hashes(),
    }


def create_freeze() -> dict[str, Any]:
    record = _expected_freeze_body()
    record["freeze_sha256"] = canonical_sha256(record)
    return record


def verify_freeze(record: object) -> list[dict[str, Any]]:
    if not isinstance(record, dict) or "freeze_sha256" not in record:
        raise DevelopmentError("v35 冻结结构无效", code="FREEZE_INVALID")
    supplied = record.get("freeze_sha256")
    body = {
        key: value for key, value in record.items() if key != "freeze_sha256"
    }
    if supplied != canonical_sha256(body):
        raise DevelopmentError("v35 冻结摘要不一致", code="FREEZE_TAMPERED")
    expected = _expected_freeze_body()
    if body != expected:
        raise DevelopmentError(
            "v35 冻结内容、来源或源码已漂移",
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
            "v35 v2 冻结无法读取",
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
            "v35-process-local-rehearsal-not-cryptography-"
            + secrets.token_hex(16)
        ).encode("ascii")
        self._values[token] = bytes(plaintext)
        return token

    def unprotect(self, ciphertext: bytes, entropy: bytes) -> bytes:
        if ciphertext not in self._values:
            raise EvidenceVaultError(
                "v35 离线演练密文不可读取",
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
                    "prompt_tokens": min(len(body), 100),
                    "completion_tokens": completion_tokens,
                },
                "system_fingerprint": "v35-offline-scripted-transport",
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")


class ScriptedGeneratorTransport(_ScriptedModelTransport):
    def __init__(self) -> None:
        super().__init__()
        self._fixture = OfflineAtomEchoExpressionGenerator()

    def post(self, url, body, headers, timeout):
        self.posts += 1
        model, request = self._decode(body)
        if (
            model != natural_adapters.GENERATOR_MODEL_ID
            or request.get("schema")
            != "relationship-fitting-room-v35-utterance-request-v1"
        ):
            raise AssertionError("脚本运输收到的 v35 生成请求不符")
        content = self._fixture.generate(request)
        return self._response(
            body=body,
            model_id=natural_adapters.GENERATOR_MODEL_ID,
            content=content,
            completion_tokens=80,
        )


class ScriptedReviewerTransport(_ScriptedModelTransport):
    def __init__(self) -> None:
        super().__init__()
        self._fixture = OfflineFaithfulExpressionReviewer()

    def post(self, url, body, headers, timeout):
        self.posts += 1
        model, request = self._decode(body)
        if (
            model != natural_adapters.REVIEWER_MODEL_ID
            or request.get("schema")
            != "relationship-fitting-room-v35-utterance-review-request-v1"
        ):
            raise AssertionError("脚本运输收到的 v35 复核请求不符")
        content = self._fixture.review(request)
        return self._response(
            body=body,
            model_id=natural_adapters.REVIEWER_MODEL_ID,
            content=content,
            completion_tokens=150,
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
    generator = natural_adapters.DeepSeekDecisionExpressionGeneratorClient(
        generation_ledger,
        authorization=authorization,
        max_calls=plan["generator"]["max_calls"],
        run_cap=Decimal(plan["generator"]["run_cap_cny"]),
        credential_loader=credential_loader,
        transport=generator_transport,
        budget_reader=budget_reader,
    )
    reviewer = natural_adapters.DeepSeekDecisionExpressionReviewerClient(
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
) -> tuple[list[EvidenceVault], list[dict[str, Any]]]:
    vaults: list[EvidenceVault] = []
    payloads: list[dict[str, Any]] = []
    for path in _evidence_paths(root):
        vault = EvidenceVault(path, cipher=cipher)
        payload = empty_evidence_payload(run_id, freeze_sha256)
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
        payload = EvidenceVault(path, cipher=cipher).load()
        if payload["freeze_sha256"] != freeze_sha256:
            raise EvidenceVaultError(
                "v35 证据库冻结摘要不匹配",
                code="EVIDENCE_FREEZE_MISMATCH",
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
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "record_count": len(payload["cases"]),
        })
    cases = [case for payload in payloads for case in payload["cases"]]
    return {
        "schema": VAULT_SCHEMA,
        "storage_format_reused_from": "v24",
        "batch_count": len(payloads),
        "max_cases_per_batch": EVIDENCE_BATCH_SIZE,
        "record_count": len(cases),
        "candidate_raw_captured": sum(
            case["generated"]["raw"] is not None for case in cases
        ),
        "review_raw_captured": sum(
            case["reviewed"]["raw"] is not None for case in cases
        ),
        "cipher": cipher_label,
        "plaintext_exported": False,
        "host_suffix_appended": False,
        "batches": batches,
    }


def _run_cases(
    cases: list[dict[str, Any]],
    generator: Any,
    reviewer: Any,
    vaults: list[EvidenceVault],
    payloads: list[dict[str, Any]],
    *,
    on_checkpoint: (
        Callable[[list[dict[str, Any]], list[dict[str, Any]]], None] | None
    ) = None,
) -> tuple[list[dict[str, Any]], str]:
    rows: list[dict[str, Any]] = []
    fatal_code = ""
    for sequence, case in enumerate(cases, start=1):
        batch_index = (sequence - 1) // EVIDENCE_BATCH_SIZE
        batch_sequence = (sequence - 1) % EVIDENCE_BATCH_SIZE + 1
        row, evidence = execute_captured_expression(
            deepcopy(case),
            generator,
            reviewer,
            sequence=batch_sequence,
        )
        rows.append(row)
        payloads[batch_index]["cases"].append(evidence)
        payloads[batch_index]["updated_at"] = utc_now()
        vaults[batch_index].save(payloads[batch_index])
        if on_checkpoint is not None:
            on_checkpoint(rows, payloads)
        if row["result_code"] in FATAL_RESULT_CODES:
            fatal_code = row["result_code"]
            break
    return rows, fatal_code


def run_offline(record: dict[str, Any] | None = None) -> dict[str, Any]:
    frozen = create_freeze() if record is None else record
    verify_freeze(frozen)
    cases = deepcopy(frozen["cases"])
    plan = frozen["plan"]
    generation_transport = ScriptedGeneratorTransport()
    reviewer_transport = ScriptedReviewerTransport()
    with tempfile.TemporaryDirectory(prefix="dorm-v35-offline-") as temporary:
        root = Path(temporary)
        generation_ledger, reviewer_ledger = default_ledger_paths(root)
        cipher = ProcessLocalRehearsalCipher()
        run_id = new_run_id()
        vaults, payloads = _init_evidence_vaults(
            root,
            cipher=cipher,
            run_id=run_id,
            freeze_sha256=frozen["freeze_sha256"],
        )
        generator, reviewer = _new_clients(
            plan,
            generation_ledger,
            reviewer_ledger,
            authorization=AUTHORIZATION,
            credential_loader=lambda: OFFLINE_SYNTHETIC_KEY,
            generator_transport=generation_transport,
            reviewer_transport=reviewer_transport,
            budget_reader=lambda _root: {"remaining_cny": "100"},
        )
        rows, fatal_code = _run_cases(
            cases,
            generator,
            reviewer,
            vaults,
            payloads,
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
        generation_audits = generator.audits
        reviewer_audits = reviewer.audits
        generation_summary = generator.ledger.summary()
        reviewer_summary = reviewer.ledger.summary()
        reported_external = (
            generator.external_model_calls
            + reviewer.external_model_calls
        )
    accepted = sum(bool(row["accepted"]) for row in rows)
    return {
        "format": OFFLINE_FORMAT,
        "mode": "offline_scripted_transport_with_temporary_evidence_batches",
        "status": "stopped" if fatal_code else "completed",
        "fatal_code": fatal_code,
        "offline": True,
        "real_profile_or_key_access": False,
        "real_network_calls": 0,
        "source": deepcopy(frozen["source"]),
        "freeze_sha256": frozen["freeze_sha256"],
        "boundary": boundary_metadata(),
        "plan": plan,
        "scripted_generation_transport_posts": generation_transport.posts,
        "scripted_reviewer_transport_posts": reviewer_transport.posts,
        "scripted_external_model_calls_reported": reported_external,
        "accepted": accepted,
        "rejected": len(rows) - accepted,
        "processed": len(rows),
        "total": len(cases),
        "rows": rows,
        "generator_audits": generation_audits,
        "reviewer_audits": reviewer_audits,
        "generator_ledger": generation_summary,
        "reviewer_ledger": reviewer_summary,
        "evidence": evidence,
        "evidence_vaults_are_temporary_and_deleted": True,
        "same_flash_model_two_call_review": True,
        "review_model_independence": False,
        "automatic_scripted_acceptance_is_not_semantic_quality": True,
        "public_report_contains_candidate_text": False,
    }


def execute_live(
    run_dir: Path,
    *,
    authorization: str | None,
    use_saved_key: bool = False,
    credential_loader: Callable[[], str] | None = None,
    generator_transport: Any = None,
    reviewer_transport: Any = None,
    budget_reader: Callable[[Path], dict[str, Any]] = budget_inventory,
    generation_ledger_path: Path | None = None,
    reviewer_ledger_path: Path | None = None,
    freeze_path: Path = FREEZE_PATH,
    cipher: Any = None,
) -> dict[str, Any]:
    if authorization != AUTHORIZATION:
        raise DevelopmentError(
            "v35 固定决定表达调用尚未得到精确授权",
            code="AUTHORIZATION_REQUIRED",
        )
    if credential_loader is None and not use_saved_key:
        raise DevelopmentError(
            "live 必须显式选择保存的 DPAPI 凭据或注入测试读取器",
            code="CREDENTIAL_SOURCE_REQUIRED",
        )
    run_dir = Path(run_dir).expanduser().resolve()
    if run_dir.exists():
        raise FileExistsError("v35 运行目录已存在，不覆盖、不重跑")
    record = load_freeze(freeze_path)
    plan = record["plan"]
    cases = deepcopy(record["cases"])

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
            "v35 生成与复核必须使用独立费用台账",
            code="LEDGER_POLICY",
        )
    if generation_ledger_path.parent != reviewer_ledger_path.parent:
        raise DevelopmentError(
            "v35 双端口台账必须位于同一预算范围",
            code="LEDGER_POLICY",
        )
    if generation_ledger_path.exists() or reviewer_ledger_path.exists():
        raise FileExistsError("v35 台账已存在，不自动覆盖或重跑")
    ledger_root = generation_ledger_path.parent
    required = Decimal(plan["combined_conservative_reservation_cny"])
    if required > MAX_RUN_CAP_CNY:
        raise DevelopmentError("v35 计划超过本轮上限", code="BUDGET_LIMIT")
    try:
        inventory = budget_reader(ledger_root)
        remaining = Decimal(inventory["remaining_cny"])
    except Exception:
        raise DevelopmentError(
            "v35 累计预算状态无效",
            code="BUDGET_LIMIT",
        ) from None
    if not remaining.is_finite() or remaining < required:
        raise DevelopmentError("v35 累计预算不足", code="BUDGET_LIMIT")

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
    )
    report: dict[str, Any] = {
        "format": REPORT_FORMAT,
        "mode": "controlled_v35_decision_expression",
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
        "same_flash_model_two_call_review": True,
        "review_model_independence": False,
        "public_report_contains_candidate_text": False,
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
    fatal_code = ""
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

        def on_case(
            partial_rows: list[dict[str, Any]],
            current_payloads: list[dict[str, Any]],
        ) -> None:
            report["rows"] = deepcopy(partial_rows)
            report["processed"] = len(partial_rows)
            report["evidence"] = _evidence_summary(
                run_dir,
                current_payloads,
                cipher_label=cipher_label,
            )
            report["evidence"]["reloaded_verified"] = False
            checkpoint(report_path, report)

        rows, fatal_code = _run_cases(
            cases,
            generator,
            reviewer,
            vaults,
            payloads,
            on_checkpoint=on_case,
        )
        report.update({
            "status": "stopped" if fatal_code else "completed",
            "fatal_code": fatal_code,
            "accepted": sum(bool(row["accepted"]) for row in rows),
            "rejected": sum(not row["accepted"] for row in rows),
            "processed": len(rows),
            "total": len(cases),
            "rows": rows,
            "expression_complete": (
                len(rows) == len(cases)
                and all(bool(row["accepted"]) for row in rows)
            ),
        })
    except KeyboardInterrupt:
        report.update(
            status="stopped",
            fatal_code="INTERRUPTED",
            rows=rows,
            processed=len(rows),
            total=len(cases),
            expression_complete=False,
        )
    except Exception as error:
        report.update(
            status="stopped",
            fatal_code=str(
                getattr(error, "code", "EXPRESSION_DEVELOPMENT_FAILED")
            ),
            rows=rows,
            processed=len(rows),
            total=len(cases),
            expression_complete=False,
        )

    if generator is not None:
        report["credential_sources"]["generator"] = generator.credential_source
        report["generator_transport_attempts"] = generator.external_model_calls
        report["generator_audits"] = generator.audits
        report["generator_ledger"] = generator.ledger.summary()
    if reviewer is not None:
        report["credential_sources"]["reviewer"] = reviewer.credential_source
        report["reviewer_transport_attempts"] = reviewer.external_model_calls
        report["reviewer_audits"] = reviewer.audits
        report["reviewer_ledger"] = reviewer.ledger.summary()
    report["external_model_calls_reported"] = (
        getattr(generator, "external_model_calls", 0)
        + getattr(reviewer, "external_model_calls", 0)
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
            getattr(error, "code", "EVIDENCE_RELOAD_FAILED")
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
        description="v35 固定决定受控表达冻结与单独授权开发运行器"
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
            print(f"v35 v2 冻结完成：{args.output}")
            return 0
        if args.command == "offline":
            report = run_offline(load_freeze(args.freeze))
            if args.output is not None:
                write_new(args.output, report)
                print(f"v35 Flash 离线演练：{args.output}")
            else:
                print(json.dumps({
                    "status": report["status"],
                    "accepted": report["accepted"],
                    "total": report["total"],
                    "real_network_calls": 0,
                }, ensure_ascii=False))
            return 0 if (
                report["status"] == "completed"
                and report["accepted"] == report["total"]
                and report["evidence"]["reloaded_verified"]
            ) else 1
        report = execute_live(
            args.run_dir,
            authorization=args.authorization,
            use_saved_key=args.use_saved_key,
            freeze_path=args.freeze,
        )
        print(
            f"v35 固定决定表达状态：{report['status']}，"
            f"外部调用 {report.get('external_model_calls_reported', 0)}"
        )
        return 0 if report.get("status") in {"completed", "stopped"} else 1
    except (DevelopmentError, FileExistsError, EvidenceVaultError) as error:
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
    "EVIDENCE_BATCH_SIZE",
    "EVIDENCE_FILE_NAMES",
    "FREEZE_FORMAT",
    "FREEZE_PATH",
    "MAX_RUN_CAP_CNY",
    "OFFLINE_FORMAT",
    "OFFLINE_PATH",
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
