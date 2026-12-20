"""Plan, freeze, rehearse and explicitly run v24 auditable wording development.

The public report is sanitized.  Model wording and review responses are only
persisted inside the DPAPI evidence vault created in a new run directory.
The ``live`` command is disabled unless this version's exact authorization
marker, credential source, freeze, budget and a new run directory all pass.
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
V23_ROOT = HERE.parent / "v23"
V22_ROOT = HERE.parent / "v22"
for directory in (PROTOTYPE, V23_ROOT, V22_ROOT, HERE):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from development_cases import validate_case_set  # noqa: E402
from evidence_vault import (  # noqa: E402
    EvidenceVault,
    EvidenceVaultError,
    VAULT_FILE_NAME,
    VAULT_SCHEMA,
    empty_evidence_payload,
    file_sha256,
    new_run_id,
    utc_now,
)
from fidelity_contract import FidelityError, canonical_sha256  # noqa: E402
from local_credentials import CredentialStoreError  # noqa: E402
from review_export import (  # noqa: E402
    EXPORT_CONFIRMATION,
    ReviewExportError,
    render_review_html,
    write_review_html,
)
from v22_client import budget_inventory  # noqa: E402
import fidelity_adapters as v23_adapters  # noqa: E402
import run_fidelity_development as v23_runner  # noqa: E402
from audited_execution import execute_captured_case  # noqa: E402


AUTHORIZATION = "V24_CONTROLLED_EVIDENCE_DEVELOPMENT"
ARTIFACTS = HERE / "artifacts"
FREEZE_PATH = ARTIFACTS / "development-freeze-v1.json"
V23_FREEZE_PATH = V23_ROOT / "artifacts" / "development-freeze-v2.json"
FREEZE_FORMAT = "relationship-fitting-room-v24-evidence-freeze-v1"
PLAN_FORMAT = "relationship-fitting-room-v24-evidence-plan-v1"
REPORT_FORMAT = "relationship-fitting-room-v24-evidence-development-report-v1"
OFFLINE_FORMAT = "relationship-fitting-room-v24-offline-evidence-rehearsal-v1"
MAX_RUN_CAP_CNY = Decimal("3.00")
OFFLINE_SYNTHETIC_KEY = "sk-v24-offline-fixture-00000001"
V24_GENERATION_LEDGER = "v24_evidence_generation_budget_ledger.json"
V24_REVIEWER_LEDGER = "v24_evidence_reviewer_budget_ledger.json"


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


def development_plan(
    cases: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    base = v23_runner.development_plan(cases)
    plan = deepcopy(base)
    plan["format"] = PLAN_FORMAT
    plan["upstream_v23_plan_format"] = base["format"]
    return plan


def source_hashes() -> dict[str, str]:
    paths = [
        HERE / "evidence_vault.py",
        HERE / "audited_execution.py",
        HERE / "review_export.py",
        HERE / "run_evidence_development.py",
        V23_ROOT / "fidelity_adapters.py",
        V23_ROOT / "flash_execution.py",
        V23_ROOT / "run_fidelity_development.py",
        V23_FREEZE_PATH,
        PROTOTYPE / "local_credentials.py",
    ]
    missing = [str(path) for path in paths if not path.is_file()]
    if missing:
        raise FileNotFoundError("v24 绑定源码缺失：" + ", ".join(missing))
    return {
        str(path.relative_to(PROJECT)).replace("\\", "/"): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in sorted(paths)
    }


def _load_v23_freeze(
    path: Path = V23_FREEZE_PATH,
) -> tuple[dict[str, Any], str]:
    try:
        raw = Path(path).read_bytes()
        record = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique_object,
        )
        v23_runner.verify_freeze(record)
    except DevelopmentError:
        raise
    except Exception:
        raise DevelopmentError(
            "v23 上游冻结无法验证",
            code="UPSTREAM_FREEZE_INVALID",
        ) from None
    return record, hashlib.sha256(raw).hexdigest()


def create_freeze(
    upstream_path: Path = V23_FREEZE_PATH,
) -> dict[str, Any]:
    upstream, upstream_file_sha256 = _load_v23_freeze(upstream_path)
    cases = validate_case_set(upstream["cases"])
    plan = development_plan(cases)
    record: dict[str, Any] = {
        "format": FREEZE_FORMAT,
        "catalog_id": upstream["catalog_id"],
        "fresh_development_only": True,
        "real_profile_or_key_access": False,
        "formal_holdout": False,
        "authorization_marker": AUTHORIZATION,
        "live_requires_separate_authorization": True,
        "real_model_calls_executed": 0,
        "evidence_vault_schema": VAULT_SCHEMA,
        "plaintext_export_requires_confirmation": EXPORT_CONFIRMATION,
        "upstream_v23_freeze_file_sha256": upstream_file_sha256,
        "upstream_v23_freeze_sha256": upstream["freeze_sha256"],
        "cases": cases,
        "case_set_sha256": canonical_sha256(cases),
        "plan": plan,
        "source_hashes": source_hashes(),
    }
    record["freeze_sha256"] = canonical_sha256(record)
    return record


def verify_freeze(record: object) -> dict[str, Any]:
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
        "plaintext_export_requires_confirmation",
        "upstream_v23_freeze_file_sha256",
        "upstream_v23_freeze_sha256",
        "cases",
        "case_set_sha256",
        "plan",
        "source_hashes",
        "freeze_sha256",
    }
    if not isinstance(record, dict) or set(record) != expected_keys:
        raise DevelopmentError("v24 冻结结构无效", code="FREEZE_INVALID")
    body = {
        key: value for key, value in record.items() if key != "freeze_sha256"
    }
    if record["freeze_sha256"] != canonical_sha256(body):
        raise DevelopmentError("v24 冻结摘要不一致", code="FREEZE_TAMPERED")
    cases = validate_case_set(record["cases"])
    upstream, upstream_file_sha256 = _load_v23_freeze()
    if (
        record["format"] != FREEZE_FORMAT
        or record["catalog_id"] != upstream["catalog_id"]
        or record["fresh_development_only"] is not True
        or record["real_profile_or_key_access"] is not False
        or record["formal_holdout"] is not False
        or record["authorization_marker"] != AUTHORIZATION
        or record["live_requires_separate_authorization"] is not True
        or record["real_model_calls_executed"] != 0
        or record["evidence_vault_schema"] != VAULT_SCHEMA
        or record["plaintext_export_requires_confirmation"]
        != EXPORT_CONFIRMATION
        or record["upstream_v23_freeze_file_sha256"]
        != upstream_file_sha256
        or record["upstream_v23_freeze_sha256"]
        != upstream["freeze_sha256"]
        or record["cases"] != upstream["cases"]
        or record["case_set_sha256"] != canonical_sha256(cases)
        or record["plan"] != development_plan(cases)
        or record["source_hashes"] != source_hashes()
    ):
        raise DevelopmentError(
            "v24 冻结内容、上游或源码已漂移",
            code="FREEZE_DRIFT",
        )
    return deepcopy(cases)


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
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


def load_freeze(path: Path = FREEZE_PATH) -> dict[str, Any]:
    try:
        record = json.loads(
            Path(path).read_text(encoding="utf-8"),
            object_pairs_hook=_unique_object,
        )
    except (OSError, ValueError, TypeError):
        raise DevelopmentError(
            "v24 冻结无法读取",
            code="FREEZE_INVALID",
        ) from None
    verify_freeze(record)
    return record


def default_ledger_paths(
    root: Path | None = None,
) -> tuple[Path, Path]:
    if root is None:
        local_appdata = os.environ.get("LOCALAPPDATA", "").strip()
        if not local_appdata:
            raise DevelopmentError(
                "LOCALAPPDATA 不可用",
                code="LEDGER_PATH_UNAVAILABLE",
            )
        root = Path(local_appdata).expanduser().resolve() / "DormAgent"
    else:
        root = Path(root).expanduser().resolve()
    return root / V24_GENERATION_LEDGER, root / V24_REVIEWER_LEDGER


class ProcessLocalRehearsalCipher:
    """Non-durable test cipher used only by the offline rehearsal command."""

    def __init__(self) -> None:
        self._values: dict[bytes, bytes] = {}

    def protect(self, plaintext: bytes, entropy: bytes) -> bytes:
        token = (
            "v24-process-local-rehearsal-not-cryptography-"
            + secrets.token_hex(16)
        ).encode("ascii")
        self._values[token] = bytes(plaintext)
        return token

    def unprotect(self, ciphertext: bytes, entropy: bytes) -> bytes:
        if ciphertext not in self._values:
            raise CredentialStoreError(
                "离线演练密文不可读取",
                code="REHEARSAL_CIPHER_MISSING",
            )
        return self._values[ciphertext]


def _evidence_summary(
    vault: EvidenceVault,
    payload: dict[str, Any],
    *,
    cipher_label: str,
    plaintext_exported: bool = False,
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
        "plaintext_exported": plaintext_exported,
    }


def _run_clients(
    cases: list[dict[str, Any]],
    generator: Any,
    reviewer: Any,
    vault: EvidenceVault,
    payload: dict[str, Any],
    *,
    on_checkpoint: Callable[[list[dict[str, Any]], dict[str, Any]], None]
    | None = None,
) -> tuple[list[dict[str, Any]], str]:
    rows: list[dict[str, Any]] = []
    fatal_code = ""
    for sequence, case in enumerate(cases, start=1):
        row, evidence = execute_captured_case(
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
        if row["result_code"] in v23_runner.FATAL_RESULT_CODES:
            fatal_code = row["result_code"]
            break
    return rows, fatal_code


def run_offline(
    cases: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    selected = validate_case_set(
        v23_runner.development_cases() if cases is None else cases
    )
    plan = development_plan(selected)
    generation_transport = v23_runner.ScriptedGeneratorTransport()
    reviewer_transport = v23_runner.ScriptedReviewerTransport()
    with tempfile.TemporaryDirectory(prefix="dorm-v24-offline-") as temporary:
        root = Path(temporary)
        generation_ledger, reviewer_ledger = default_ledger_paths(root)
        cipher = ProcessLocalRehearsalCipher()
        vault = EvidenceVault(root / VAULT_FILE_NAME, cipher=cipher)
        payload = empty_evidence_payload(new_run_id(), "0" * 64)
        vault.save(payload)
        generator = v23_adapters.DeepSeekParaphraseGeneratorClient(
            generation_ledger,
            authorization=v23_adapters.AUTHORIZATION,
            max_calls=plan["generator"]["max_calls"],
            run_cap=Decimal(plan["generator"]["run_cap_cny"]),
            credential_loader=lambda: OFFLINE_SYNTHETIC_KEY,
            transport=generation_transport,
            budget_reader=lambda _root: {"remaining_cny": "100"},
        )
        reviewer = v23_adapters.DeepSeekSemanticFidelityReviewerClient(
            reviewer_ledger,
            authorization=v23_adapters.AUTHORIZATION,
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
        real_external_calls = (
            generator.external_model_calls
            + reviewer.external_model_calls
        )
    accepted = sum(bool(row["accepted"]) for row in rows)
    return {
        "format": OFFLINE_FORMAT,
        "mode": "offline_scripted_http_transport_with_temporary_evidence_vault",
        "status": "stopped" if fatal_code else "completed",
        "fatal_code": fatal_code,
        "offline": True,
        "real_profile_or_key_access": False,
        "real_network_calls": 0,
        "scripted_generation_transport_posts": generation_transport.posts,
        "scripted_reviewer_transport_posts": reviewer_transport.posts,
        "scripted_external_model_calls_reported": real_external_calls,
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
        "automatic_scripted_acceptance_is_not_human_review": True,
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
            "v24 证据开发调用尚未得到精确授权",
            code="AUTHORIZATION_REQUIRED",
        )
    if credential_loader is None and not use_saved_key:
        raise DevelopmentError(
            "live 必须显式选择保存的 DPAPI 凭据或注入测试读取器",
            code="CREDENTIAL_SOURCE_REQUIRED",
        )
    run_dir = Path(run_dir).expanduser().resolve()
    if run_dir.exists():
        raise FileExistsError("v24 运行目录已存在，不覆盖、不重跑")

    record = load_freeze(freeze_path)
    cases = validate_case_set(record["cases"])
    plan = development_plan(cases)
    if plan != record["plan"]:
        raise DevelopmentError("v24 计划与冻结不一致", code="FREEZE_DRIFT")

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
            "v24 生成与复核必须使用独立费用台账",
            code="LEDGER_POLICY",
        )
    if generation_ledger_path.parent != reviewer_ledger_path.parent:
        raise DevelopmentError(
            "v24 双端口台账必须位于同一预算范围",
            code="LEDGER_POLICY",
        )
    if generation_ledger_path.exists() or reviewer_ledger_path.exists():
        raise FileExistsError("v24 台账已存在，不自动覆盖或重跑")
    ledger_root = generation_ledger_path.parent
    required = Decimal(plan["combined_conservative_reservation_cny"])
    if required > MAX_RUN_CAP_CNY:
        raise DevelopmentError("v24 计划超过本轮上限", code="BUDGET_LIMIT")
    try:
        inventory = budget_reader(ledger_root)
        remaining = Decimal(inventory["remaining_cny"])
    except Exception:
        raise DevelopmentError(
            "v24 累计预算状态无效",
            code="BUDGET_LIMIT",
        ) from None
    if not remaining.is_finite() or remaining < required:
        raise DevelopmentError("v24 累计预算不足", code="BUDGET_LIMIT")

    run_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
    report_path = run_dir / "live-report-v1.json"
    vault_path = run_dir / VAULT_FILE_NAME
    run_id = new_run_id()
    report: dict[str, Any] = {
        "format": REPORT_FORMAT,
        "mode": "controlled_flash_evidence_development",
        "status": "prepared",
        "offline": False,
        "run_id": run_id,
        "real_profile_or_key_access": False,
        "formal_holdout": False,
        "plan": plan,
        "freeze_sha256": record["freeze_sha256"],
        "upstream_v23_freeze_sha256": record["upstream_v23_freeze_sha256"],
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
        "windows_dpapi_current_user" if cipher is None else "injected_test_cipher"
    )
    vault = EvidenceVault(
        vault_path,
        cipher=cipher,
    )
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
        generator = v23_adapters.DeepSeekParaphraseGeneratorClient(
            generation_ledger_path,
            authorization=v23_adapters.AUTHORIZATION,
            max_calls=plan["generator"]["max_calls"],
            run_cap=Decimal(plan["generator"]["run_cap_cny"]),
            credential_loader=credential_loader,
            transport=generator_transport,
            budget_reader=budget_reader,
        )
        reviewer = v23_adapters.DeepSeekSemanticFidelityReviewerClient(
            reviewer_ledger_path,
            authorization=v23_adapters.AUTHORIZATION,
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
            report["evidence"]["record_count"] = len(
                current_payload["cases"]
            )
            report["evidence"]["candidate_raw_captured"] = sum(
                item["generated"]["raw"] is not None
                for item in current_payload["cases"]
            )
            report["evidence"]["review_raw_captured"] = sum(
                item["reviewed"]["raw"] is not None
                for item in current_payload["cases"]
            )
            report["evidence"]["vault_sha256"] = vault.sha256()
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
        if report["status"] == "prepared":
            report["status"] = "stopped"
            report["fatal_code"] = "EVIDENCE_RELOAD_UNVERIFIED"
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


def export_review(
    vault_path: Path,
    output: Path,
    *,
    confirmation: str | None,
    freeze_path: Path = FREEZE_PATH,
    cipher: Any = None,
) -> dict[str, Any]:
    record = load_freeze(freeze_path)
    vault = EvidenceVault(vault_path, cipher=cipher)
    payload = vault.load()
    if payload["freeze_sha256"] != record["freeze_sha256"]:
        raise DevelopmentError(
            "证据库与当前冻结不匹配",
            code="EVIDENCE_FREEZE_MISMATCH",
        )
    html_text = render_review_html(payload, record["cases"])
    path = write_review_html(output, html_text, confirmation=confirmation)
    encoded = path.read_bytes()
    return {
        "output": str(path),
        "bytes": len(encoded),
        "sha256": hashlib.sha256(encoded).hexdigest(),
        "run_id": payload["run_id"],
        "records": len(payload["cases"]),
        "plaintext_exported": True,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="v24 Flash-only 措辞加密证据与人工复核运行器"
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
    export_command = commands.add_parser("export-review")
    export_command.add_argument("--freeze", type=Path, default=FREEZE_PATH)
    export_command.add_argument("--vault", type=Path, required=True)
    export_command.add_argument("--output", type=Path, required=True)
    export_command.add_argument("--confirmation")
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
            print(f"v24 冻结完成：{args.output}")
            return 0
        if args.command == "offline":
            record = load_freeze(args.freeze)
            report = run_offline(record["cases"])
            if args.output is not None:
                write_new(args.output, report)
                print(f"v24 离线证据演练：{args.output}")
            else:
                print(
                    f"v24 离线证据演练 {report['accepted']}/{report['total']}，"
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
        if args.command == "export-review":
            result = export_review(
                args.vault,
                args.output,
                confirmation=args.confirmation,
                freeze_path=args.freeze,
            )
            print(
                json.dumps(
                    result,
                    ensure_ascii=False,
                )
            )
            return 0
        report = execute_live(
            args.run_dir,
            authorization=args.authorization,
            use_saved_key=args.use_saved_key,
            freeze_path=args.freeze,
        )
        print(
            f"v24 真实证据开发状态：{report['status']}，"
            f"外部调用 {report.get('external_model_calls_reported', 0)}，"
            "明文未自动导出"
        )
        return 0 if report.get("status") in {"completed", "stopped"} else 1
    except (
        DevelopmentError,
        EvidenceVaultError,
        ReviewExportError,
        v23_adapters.AdapterError,
        FileExistsError,
    ) as error:
        code = getattr(error, "code", "OUTPUT_EXISTS")
        print(json.dumps({"ok": False, "code": code}, ensure_ascii=False))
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
    "checkpoint",
    "create_freeze",
    "default_ledger_paths",
    "development_plan",
    "execute_live",
    "export_review",
    "load_freeze",
    "run_offline",
    "source_hashes",
    "verify_freeze",
    "write_new",
]
