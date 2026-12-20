"""Plan, freeze, rehearse and separately authorize v27 natural utterances.

No command performs a real network call without explicit owner authorization.
The live path requires the exact v27 marker, saved-key or injected credentials,
an untouched freeze, unused v27 ledgers, a new run directory and sufficient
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
from typing import Any, Callable


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[3]
PROTOTYPE = HERE.parents[2]
V22_ROOT = HERE.parent / "v22"
V23_ROOT = HERE.parent / "v23"
V24_ROOT = HERE.parent / "v24"
V25_ROOT = HERE.parent / "v25"
V26_ROOT = HERE.parent / "v26"
for directory in (
    V22_ROOT,
    V23_ROOT,
    V24_ROOT,
    V25_ROOT,
    V26_ROOT,
    HERE,
    PROTOTYPE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import natural_adapters  # noqa: E402
while str(HERE) in sys.path:
    sys.path.remove(str(HERE))
sys.path.insert(0, str(HERE))

import development_cases  # noqa: E402
from evidence_vault import (  # noqa: E402
    EvidenceVault,
    EvidenceVaultError,
    VAULT_FILE_NAME,
    VAULT_SCHEMA,
    empty_evidence_payload,
    new_run_id,
    utc_now,
)
from natural_execution import execute_captured_natural_case  # noqa: E402
from offline_fixture_ports import (  # noqa: E402
    OfflineFaithfulUtteranceReviewer,
    OfflineNaturalUtteranceGenerator,
)
from utterance_contract import (  # noqa: E402
    GENERATION_SCHEMA,
    REVIEW_REQUEST_SCHEMA,
    REVIEW_SCHEMA,
    REVIEW_SUBJECT,
    UtteranceBundle,
    UtteranceContractError,
    canonical_sha256,
    generation_request,
    review_request,
    seal_utterance_frame,
)
from v22_client import budget_inventory  # noqa: E402


AUTHORIZATION = natural_adapters.AUTHORIZATION
ARTIFACTS = HERE / "artifacts"
FREEZE_PATH = ARTIFACTS / "development-freeze-v1.json"
FREEZE_FORMAT = "relationship-fitting-room-v27-natural-utterance-freeze-v1"
PLAN_FORMAT = "relationship-fitting-room-v27-natural-utterance-plan-v1"
OFFLINE_FORMAT = "relationship-fitting-room-v27-offline-natural-rehearsal-v1"
REPORT_FORMAT = "relationship-fitting-room-v27-natural-utterance-report-v1"
MAX_RUN_CAP_CNY = Decimal("3.00")
OFFLINE_SYNTHETIC_KEY = "sk-v27-offline-fixture-00000001"
FATAL_RESULT_CODES = frozenset(
    {
        "AUTHORIZATION_INVALID",
        "BUDGET_LIMIT",
        "CREDENTIAL_INVALID",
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
    }
)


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
        "presentation_contract_version": "v26",
        "utterance_channel": "natural_scene_speech_only",
        "generation_exposes_presentation_atoms": False,
        "generation_exposes_scope_or_commitment_value": False,
        "review_subject": REVIEW_SUBJECT,
        "review_schema": REVIEW_SCHEMA,
        "host_suffix_appended": False,
        "labels_source": "host_structured_decision_only",
        "model_text_used_to_choose_labels": False,
        "boundary_note_in_speech_bubble": False,
        "typed_v38_used_in_v27": False,
        "v38_remains_upstream_personal_core_requirement": True,
    }


def _reviewer_upper_bound_request(case: dict[str, Any]) -> dict[str, Any]:
    placeholder = "测" * 300
    bundle = UtteranceBundle(
        frame=seal_utterance_frame(case),
        candidate_text=placeholder,
        candidate_digest="f" * 64,
        rendered_text=placeholder,
    )
    return review_request(case, bundle)


def development_plan(
    cases: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    selected = development_cases.validate_case_set(
        development_cases.development_cases() if cases is None else cases
    )
    rows: list[dict[str, Any]] = []
    generation_total = Decimal("0")
    review_upper_total = Decimal("0")
    for case in selected:
        generation_body = natural_adapters.generator_request_body(
            generation_request(case)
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
        frame = seal_utterance_frame(case)
        rows.append(
            {
                "case_id": case["case_id"],
                "frame_digest": frame["frame_digest"],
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
            }
        )
    combined = generation_total + review_upper_total
    if (
        generation_total > natural_adapters.MAX_PORT_RUN_CAP_CNY
        or review_upper_total > natural_adapters.MAX_PORT_RUN_CAP_CNY
        or combined > MAX_RUN_CAP_CNY
    ):
        raise DevelopmentError(
            "v27 计划超过保守预算硬上限",
            code="BUDGET_LIMIT",
        )
    return {
        "format": PLAN_FORMAT,
        "catalog_id": development_cases.CATALOG_ID,
        "boundary": boundary_metadata(),
        "generator": {
            "provider_id": natural_adapters.GENERATOR_PROVIDER_ID,
            "model_id": natural_adapters.GENERATOR_MODEL_ID,
            "max_calls": len(rows),
            "max_output_tokens_per_request": (
                natural_adapters.GENERATOR_MAX_OUTPUT_TOKENS
            ),
            "conservative_reservation_cny": str(generation_total),
            "run_cap_cny": str(generation_total),
        },
        "reviewer": {
            "reviewer_id": natural_adapters.REVIEWER_ID,
            "model_id": natural_adapters.REVIEWER_MODEL_ID,
            "max_calls": len(rows),
            "max_output_tokens_per_request": (
                natural_adapters.REVIEWER_MAX_OUTPUT_TOKENS
            ),
            "conservative_reservation_cny": str(review_upper_total),
            "run_cap_cny": str(review_upper_total),
            "planning_basis": "worst_case_300_character_model_utterance",
        },
        "max_external_model_calls": len(rows) * 2,
        "combined_conservative_reservation_cny": str(combined),
        "combined_run_cap_cny": str(MAX_RUN_CAP_CNY),
        "cases": rows,
    }


def source_hashes() -> dict[str, str]:
    paths = [
        HERE / "utterance_contract.py",
        HERE / "development_cases.py",
        HERE / "natural_adapters.py",
        HERE / "offline_fixture_ports.py",
        HERE / "natural_execution.py",
        HERE / "run_natural_development.py",
        V26_ROOT / "presentation_contract.py",
        V25_ROOT / "revision_adapters.py",
        V23_ROOT / "fidelity_adapters.py",
        PROTOTYPE / "model_profiles.py",
        PROTOTYPE / "deepseek_client.py",
        V22_ROOT / "fidelity_contract.py",
        V24_ROOT / "evidence_vault.py",
        PROTOTYPE / "local_credentials.py",
    ]
    missing = [str(path) for path in paths if not path.is_file()]
    if missing:
        raise FileNotFoundError("v27 绑定源码缺失：" + ", ".join(missing))
    return {
        str(path.relative_to(PROJECT)).replace("\\", "/"): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in sorted(paths)
    }


def create_freeze() -> dict[str, Any]:
    cases = development_cases.validate_case_set(
        development_cases.development_cases()
    )
    plan = development_plan(cases)
    record: dict[str, Any] = {
        "format": FREEZE_FORMAT,
        "catalog_id": development_cases.CATALOG_ID,
        "fresh_development_only": True,
        "real_profile_or_key_access": False,
        "formal_holdout": False,
        "authorization_marker": AUTHORIZATION,
        "live_requires_separate_authorization": True,
        "real_model_calls_executed": 0,
        "evidence_vault_schema": VAULT_SCHEMA,
        "boundary": boundary_metadata(),
        "cases": cases,
        "case_set_sha256": canonical_sha256(cases),
        "plan": plan,
        "source_hashes": source_hashes(),
    }
    record["freeze_sha256"] = canonical_sha256(record)
    return record


def verify_freeze(record: object) -> list[dict[str, Any]]:
    expected_keys = {
        "format",
        "catalog_id",
        "fresh_development_only",
        "real_profile_or_key_access",
        "formal_holdout",
        "authorization_marker",
        "live_requires_separate_authorization",
        "real_model_calls_executed",
        "evidence_vault_schema",
        "boundary",
        "cases",
        "case_set_sha256",
        "plan",
        "source_hashes",
        "freeze_sha256",
    }
    if not isinstance(record, dict) or set(record) != expected_keys:
        raise DevelopmentError("v27 冻结结构无效", code="FREEZE_INVALID")
    body = {
        key: value for key, value in record.items() if key != "freeze_sha256"
    }
    if record["freeze_sha256"] != canonical_sha256(body):
        raise DevelopmentError("v27 冻结摘要不一致", code="FREEZE_TAMPERED")
    cases = development_cases.validate_case_set(record["cases"])
    if (
        record["format"] != FREEZE_FORMAT
        or record["catalog_id"] != development_cases.CATALOG_ID
        or record["fresh_development_only"] is not True
        or record["real_profile_or_key_access"] is not False
        or record["formal_holdout"] is not False
        or record["authorization_marker"] != AUTHORIZATION
        or record["live_requires_separate_authorization"] is not True
        or record["real_model_calls_executed"] != 0
        or record["evidence_vault_schema"] != VAULT_SCHEMA
        or record["boundary"] != boundary_metadata()
        or record["case_set_sha256"] != canonical_sha256(cases)
        or record["plan"] != development_plan(cases)
        or record["source_hashes"] != source_hashes()
    ):
        raise DevelopmentError("v27 冻结内容或源码已漂移", code="FREEZE_DRIFT")
    return deepcopy(cases)


def load_freeze(path: Path = FREEZE_PATH) -> dict[str, Any]:
    try:
        record = json.loads(
            Path(path).read_text(encoding="utf-8"),
            object_pairs_hook=_unique_object,
        )
    except (OSError, ValueError, TypeError):
        raise DevelopmentError("v27 冻结无法读取", code="FREEZE_INVALID") from None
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
            "v27-process-local-rehearsal-not-cryptography-"
            + secrets.token_hex(16)
        ).encode("ascii")
        self._values[token] = bytes(plaintext)
        return token

    def unprotect(self, ciphertext: bytes, entropy: bytes) -> bytes:
        if ciphertext not in self._values:
            raise EvidenceVaultError(
                "离线演练密文不可读取",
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
                "choices": [
                    {
                        "message": {"content": content},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": min(len(body), 100),
                    "completion_tokens": completion_tokens,
                },
                "system_fingerprint": "v27-offline-scripted-transport",
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")


class ScriptedGeneratorTransport(_ScriptedModelTransport):
    def __init__(self) -> None:
        super().__init__()
        self._fixture = OfflineNaturalUtteranceGenerator()

    def post(self, url, body, headers, timeout):
        self.posts += 1
        model, request = self._decode(body)
        if (
            model != natural_adapters.GENERATOR_MODEL_ID
            or request.get("schema") != GENERATION_SCHEMA
        ):
            raise AssertionError("脚本运输收到的 v27 生成请求不符")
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
        self._fixture = OfflineFaithfulUtteranceReviewer()

    def post(self, url, body, headers, timeout):
        self.posts += 1
        model, request = self._decode(body)
        if (
            model != natural_adapters.REVIEWER_MODEL_ID
            or request.get("schema") != REVIEW_REQUEST_SCHEMA
        ):
            raise AssertionError("脚本运输收到的 v27 复核请求不符")
        content = self._fixture.review(request)
        return self._response(
            body=body,
            model_id=natural_adapters.REVIEWER_MODEL_ID,
            content=content,
            completion_tokens=150,
        )


def _evidence_summary(
    vault: EvidenceVault,
    payload: dict[str, Any],
    *,
    cipher_label: str,
) -> dict[str, Any]:
    return {
        "schema": payload["schema"],
        "run_id": payload["run_id"],
        "file_name": VAULT_FILE_NAME,
        "vault_sha256": vault.sha256(),
        "record_count": len(payload["cases"]),
        "candidate_raw_captured": sum(
            case["generated"]["raw"] is not None
            for case in payload["cases"]
        ),
        "review_raw_captured": sum(
            case["reviewed"]["raw"] is not None
            for case in payload["cases"]
        ),
        "cipher": cipher_label,
        "plaintext_exported": False,
        "storage_format_reused_from": "v24",
        "host_suffix_appended": False,
    }


def _run_clients(
    cases: list[dict[str, Any]],
    generator: Any,
    reviewer: Any,
    vault: EvidenceVault,
    payload: dict[str, Any],
    *,
    on_checkpoint: (
        Callable[[list[dict[str, Any]], dict[str, Any]], None] | None
    ) = None,
) -> tuple[list[dict[str, Any]], str]:
    rows: list[dict[str, Any]] = []
    fatal_code = ""
    for sequence, case in enumerate(cases, start=1):
        row, evidence = execute_captured_natural_case(
            case,
            generator,
            reviewer,
            sequence=sequence,
        )
        rows.append(row)
        payload["cases"].append(evidence)
        payload["updated_at"] = utc_now()
        vault.save(payload)
        if on_checkpoint is not None:
            on_checkpoint(rows, payload)
        if row["result_code"] in FATAL_RESULT_CODES:
            fatal_code = row["result_code"]
            break
    return rows, fatal_code


def run_offline(
    cases: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    selected = development_cases.validate_case_set(
        development_cases.development_cases() if cases is None else cases
    )
    plan = development_plan(selected)
    generation_transport = ScriptedGeneratorTransport()
    reviewer_transport = ScriptedReviewerTransport()
    with tempfile.TemporaryDirectory(prefix="dorm-v27-offline-") as temporary:
        root = Path(temporary)
        generation_ledger, reviewer_ledger = default_ledger_paths(root)
        cipher = ProcessLocalRehearsalCipher()
        vault = EvidenceVault(root / VAULT_FILE_NAME, cipher=cipher)
        payload = empty_evidence_payload(new_run_id(), "0" * 64)
        vault.save(payload)
        generator = natural_adapters.DeepSeekNaturalUtteranceGeneratorClient(
            generation_ledger,
            authorization=AUTHORIZATION,
            max_calls=plan["generator"]["max_calls"],
            run_cap=Decimal(plan["generator"]["run_cap_cny"]),
            credential_loader=lambda: OFFLINE_SYNTHETIC_KEY,
            transport=generation_transport,
            budget_reader=lambda _root: {"remaining_cny": "100"},
        )
        reviewer = natural_adapters.DeepSeekUtteranceReviewerClient(
            reviewer_ledger,
            authorization=AUTHORIZATION,
            max_calls=plan["reviewer"]["max_calls"],
            run_cap=Decimal(plan["reviewer"]["run_cap_cny"]),
            credential_loader=lambda: OFFLINE_SYNTHETIC_KEY,
            transport=reviewer_transport,
            budget_reader=lambda _root: {"remaining_cny": "100"},
        )
        rows, fatal_code = _run_clients(
            selected,
            generator,
            reviewer,
            vault,
            payload,
        )
        reloaded = vault.load()
        evidence = _evidence_summary(
            vault,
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
        "mode": "offline_scripted_transport_with_temporary_evidence_vault",
        "status": "stopped" if fatal_code else "completed",
        "fatal_code": fatal_code,
        "offline": True,
        "real_profile_or_key_access": False,
        "real_network_calls": 0,
        "boundary": boundary_metadata(),
        "scripted_generation_transport_posts": generation_transport.posts,
        "scripted_reviewer_transport_posts": reviewer_transport.posts,
        "scripted_external_model_calls_reported": reported_external,
        "accepted": accepted,
        "rejected": len(rows) - accepted,
        "processed": len(rows),
        "total": len(selected),
        "rows": rows,
        "generator_audits": generation_audits,
        "reviewer_audits": reviewer_audits,
        "generator_ledger": generation_summary,
        "reviewer_ledger": reviewer_summary,
        "evidence": evidence,
        "public_report_contains_candidate_text": False,
        "evidence_vault_is_temporary_and_deleted": True,
        "same_flash_model_two_call_review": True,
        "review_model_independence": False,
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
    budget_reader: Callable[[Path], dict[str, Any]] = budget_inventory,
    generation_ledger_path: Path | None = None,
    reviewer_ledger_path: Path | None = None,
    freeze_path: Path = FREEZE_PATH,
    cipher: Any = None,
) -> dict[str, Any]:
    if authorization != AUTHORIZATION:
        raise DevelopmentError(
            "v27 自然台词开发调用尚未得到精确授权",
            code="AUTHORIZATION_REQUIRED",
        )
    if credential_loader is None and not use_saved_key:
        raise DevelopmentError(
            "live 必须显式选择保存的 DPAPI 凭据或注入测试读取器",
            code="CREDENTIAL_SOURCE_REQUIRED",
        )
    run_dir = Path(run_dir).expanduser().resolve()
    if run_dir.exists():
        raise FileExistsError("v27 运行目录已存在，不覆盖、不重跑")

    record = load_freeze(freeze_path)
    cases = development_cases.validate_case_set(record["cases"])
    plan = development_plan(cases)
    if plan != record["plan"]:
        raise DevelopmentError("v27 计划与冻结不一致", code="FREEZE_DRIFT")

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
            "v27 生成与复核必须使用独立费用台账",
            code="LEDGER_POLICY",
        )
    if generation_ledger_path.parent != reviewer_ledger_path.parent:
        raise DevelopmentError(
            "v27 双端口台账必须位于同一预算范围",
            code="LEDGER_POLICY",
        )
    if generation_ledger_path.exists() or reviewer_ledger_path.exists():
        raise FileExistsError("v27 台账已存在，不自动覆盖或重跑")
    ledger_root = generation_ledger_path.parent
    required = Decimal(plan["combined_conservative_reservation_cny"])
    if required > MAX_RUN_CAP_CNY:
        raise DevelopmentError("v27 计划超过本轮上限", code="BUDGET_LIMIT")
    try:
        inventory = budget_reader(ledger_root)
        remaining = Decimal(inventory["remaining_cny"])
    except Exception:
        raise DevelopmentError(
            "v27 累计预算状态无效",
            code="BUDGET_LIMIT",
        ) from None
    if not remaining.is_finite() or remaining < required:
        raise DevelopmentError("v27 累计预算不足", code="BUDGET_LIMIT")

    run_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
    report_path = run_dir / "live-report-v1.json"
    vault_path = run_dir / VAULT_FILE_NAME
    run_id = new_run_id()
    report: dict[str, Any] = {
        "format": REPORT_FORMAT,
        "mode": "controlled_v27_natural_utterance",
        "status": "prepared",
        "offline": False,
        "run_id": run_id,
        "real_profile_or_key_access": False,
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
    }
    write_new(report_path, report)
    cipher_label = (
        "windows_dpapi_current_user"
        if cipher is None
        else "injected_test_cipher"
    )
    vault = EvidenceVault(vault_path, cipher=cipher)
    payload = empty_evidence_payload(run_id, record["freeze_sha256"])
    vault.save(payload)
    report["evidence"] = _evidence_summary(
        vault,
        payload,
        cipher_label=cipher_label,
    )
    report["evidence"]["reloaded_verified"] = False
    checkpoint(report_path, report)

    generator: Any = None
    reviewer: Any = None
    rows: list[dict[str, Any]] = []
    fatal_code = ""
    try:
        generator = natural_adapters.DeepSeekNaturalUtteranceGeneratorClient(
            generation_ledger_path,
            authorization=AUTHORIZATION,
            max_calls=plan["generator"]["max_calls"],
            run_cap=Decimal(plan["generator"]["run_cap_cny"]),
            credential_loader=credential_loader,
            transport=generator_transport,
            budget_reader=budget_reader,
        )
        reviewer = natural_adapters.DeepSeekUtteranceReviewerClient(
            reviewer_ledger_path,
            authorization=AUTHORIZATION,
            max_calls=plan["reviewer"]["max_calls"],
            run_cap=Decimal(plan["reviewer"]["run_cap_cny"]),
            credential_loader=credential_loader,
            transport=reviewer_transport,
            budget_reader=budget_reader,
        )

        def on_case(
            partial_rows: list[dict[str, Any]],
            current_payload: dict[str, Any],
        ) -> None:
            report["rows"] = deepcopy(partial_rows)
            report["processed"] = len(partial_rows)
            report["evidence"] = _evidence_summary(
                vault,
                current_payload,
                cipher_label=cipher_label,
            )
            report["evidence"]["reloaded_verified"] = False
            checkpoint(report_path, report)

        rows, fatal_code = _run_clients(
            cases,
            generator,
            reviewer,
            vault,
            payload,
            on_checkpoint=on_case,
        )
        report.update(
            {
                "status": "stopped" if fatal_code else "completed",
                "fatal_code": fatal_code,
                "accepted": sum(bool(row["accepted"]) for row in rows),
                "rejected": sum(not row["accepted"] for row in rows),
                "processed": len(rows),
                "total": len(cases),
                "rows": rows,
            }
        )
    except KeyboardInterrupt:
        report.update(
            status="stopped",
            fatal_code="INTERRUPTED",
            rows=rows,
            processed=len(rows),
            total=len(cases),
        )
    except Exception as error:
        report.update(
            status="stopped",
            fatal_code=str(
                getattr(error, "code", "EVIDENCE_DEVELOPMENT_FAILED")
            ),
            rows=rows,
            processed=len(rows),
            total=len(cases),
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
        final_payload = vault.load()
        report["evidence"] = _evidence_summary(
            vault,
            final_payload,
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
        description="v27 自然台词与主机标签运行器"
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
            print(
                json.dumps(
                    development_plan(),
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0
        if args.command == "freeze":
            record = create_freeze()
            write_new(args.output, record)
            print(f"v27 冻结完成：{args.output}")
            return 0
        if args.command == "offline":
            record = load_freeze(args.freeze)
            report = run_offline(record["cases"])
            if args.output is not None:
                write_new(args.output, report)
                print(f"v27 离线自然台词演练：{args.output}")
            else:
                print(
                    f"v27 离线自然台词演练 {report['accepted']}/{report['total']}，"
                    f"捕获候选 {report['evidence']['candidate_raw_captured']}，"
                    "真实网络调用 0"
                )
            return (
                0
                if report["status"] == "completed"
                and report["accepted"] == report["total"]
                and report["evidence"]["reloaded_verified"]
                else 1
            )
        report = execute_live(
            args.run_dir,
            authorization=args.authorization,
            use_saved_key=args.use_saved_key,
            freeze_path=args.freeze,
        )
        print(
            f"v27 自然台词开发状态：{report['status']}，"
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
    "FREEZE_FORMAT",
    "FREEZE_PATH",
    "MAX_RUN_CAP_CNY",
    "OFFLINE_FORMAT",
    "OFFLINE_SYNTHETIC_KEY",
    "REPORT_FORMAT",
    "boundary_metadata",
    "create_freeze",
    "default_ledger_paths",
    "development_plan",
    "execute_live",
    "load_freeze",
    "run_offline",
    "source_hashes",
    "verify_freeze",
]
