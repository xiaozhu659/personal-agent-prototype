"""One-attempt v39 smoke runner over the frozen v38 decision contract.

This layer never expands the frozen v38 six-case plan.  It executes at most one
action opportunity for ``V38D01``: one generation request, and one reviewer
request only if that generated candidate parses.  The real path uses separately
named v39 ledgers and a new caller-supplied run directory outside the repo.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
from decimal import Decimal
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Any, Callable


HERE = Path(__file__).resolve().parent
RELATIONSHIP = HERE.parent
PROJECT = HERE.parents[3]
V38_ROOT = RELATIONSHIP / "v38"
V33_ROOT = RELATIONSHIP / "v33"
for directory in (V33_ROOT, V38_ROOT):
    if str(directory) in sys.path:
        sys.path.remove(str(directory))
    sys.path.insert(0, str(directory))

import cases as v38_cases  # noqa: E402
from contracts import DecisionLimits  # noqa: E402
from controlled_provider import (  # noqa: E402
    ControlledDecisionProvider,
    DecisionPortError,
)
from decision_contract import canonical_sha256  # noqa: E402
from decision_evidence_vault import (  # noqa: E402
    DecisionEvidenceError,
    DecisionEvidenceVault,
    VAULT_SCHEMA,
    empty_evidence_payload,
    file_sha256,
    new_run_id,
    utc_now,
)
from engine import run_negotiation  # noqa: E402
import natural_adapters as v38_adapters  # noqa: E402
from offline_ports import (  # noqa: E402
    OfflineDecisionGenerator,
    OfflineDecisionReviewer,
)
import run_decision_development as v38_runner  # noqa: E402


AUTHORIZATION = "V39_MINIMAL_DECISION_SMOKE"
V38_AUTHORIZATION = v38_adapters.AUTHORIZATION
CASE_ID = "V38D01"
MAX_ROUNDS = 1
MAX_DECISIONS = 1
MAX_GENERATOR_CALLS = 1
MAX_REVIEWER_CALLS = 1
MAX_EXTERNAL_CALLS = 2
GENERATOR_RUN_CAP_CNY = Decimal("0.284088")
REVIEWER_RUN_CAP_CNY = Decimal("0.329184")
COMBINED_RUN_CAP_CNY = Decimal("0.613272")
V38_FREEZE_PATH = V38_ROOT / "artifacts" / "development-freeze-v1.json"
V39_ROOT = HERE
FREEZE_PATH = HERE / "artifacts" / "development-freeze-v2.json"
OFFLINE_PATH = HERE / "artifacts" / "offline-development-rehearsal-v2.json"
PLAN_FORMAT = "relationship-fitting-room-v39-minimal-decision-smoke-plan-v1"
FREEZE_FORMAT = "relationship-fitting-room-v39-minimal-decision-smoke-freeze-v1"
OFFLINE_FORMAT = "relationship-fitting-room-v39-minimal-decision-smoke-offline-v1"
REPORT_FORMAT = "relationship-fitting-room-v39-minimal-decision-smoke-report-v1"
EVIDENCE_FILE_NAMES = ("decision-evidence-batch-01.dpapi",)


class SmokeError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def _single_case() -> v38_cases.DecisionCase:
    matches = [
        case
        for case in v38_cases.build_cases()
        if case.scenario.scenario_id == CASE_ID
    ]
    if len(matches) != 1:
        raise SmokeError(
            "v39 必须恰好绑定一个 v38 合成烟雾案例",
            code="SMOKE_CASE_BINDING_INVALID",
        )
    return matches[0]


def _smoke_limits() -> DecisionLimits:
    return DecisionLimits(
        max_rounds=MAX_ROUNDS,
        max_decisions=MAX_DECISIONS,
    )


def _v38_record() -> dict[str, Any]:
    record = v38_runner.load_freeze(V38_FREEZE_PATH)
    plan = record["plan"]
    if (
        plan["generator"]["max_calls"] != 24
        or plan["reviewer"]["max_calls"] != 24
        or Decimal(plan["generator"]["conservative_reservation_cny"])
        != GENERATOR_RUN_CAP_CNY * 24
        or Decimal(plan["reviewer"]["conservative_reservation_cny"])
        != REVIEWER_RUN_CAP_CNY * 24
        or Decimal(plan["combined_conservative_reservation_cny"])
        != COMBINED_RUN_CAP_CNY * 24
    ):
        raise SmokeError(
            "v38 冻结计划与 v39 单次上界不一致",
            code="SMOKE_V38_PLAN_MISMATCH",
        )
    return record


def boundary_metadata() -> dict[str, Any]:
    return {
        "decision_contract_version": "v38-frozen-reused-by-v39-smoke",
        "smoke_layer_version": "v39",
        "decision_owner": "current_actor_only",
        "one_action_opportunity_only": True,
        "full_case_completion_claimed": False,
        "generation_private_scope": (
            "current_actor_state_and_already_public_history_only"
        ),
        "terms_scope": "simulation_only",
        "same_flash_model_two_call_review": True,
        "review_model_independence": False,
        "v33_external_model_calls_is_host_shadow": True,
        "automatic_model_review_is_not_human_or_independent_validation": True,
    }


def development_plan() -> dict[str, Any]:
    case = _single_case()
    actor_id = case.scenario.participant_order[0]
    return {
        "format": PLAN_FORMAT,
        "case_count": 1,
        "case_id": CASE_ID,
        "actor_id": actor_id,
        "title": case.scenario.title,
        "smoke_limits": {
            "max_rounds": MAX_ROUNDS,
            "max_decisions": MAX_DECISIONS,
        },
        "planned_max_decisions": MAX_DECISIONS,
        "planned_max_generator_calls": MAX_GENERATOR_CALLS,
        "planned_max_reviewer_calls": MAX_REVIEWER_CALLS,
        "max_external_model_calls": MAX_EXTERNAL_CALLS,
        "generator": {
            "provider_id": v38_adapters.GENERATOR_PROVIDER_ID,
            "model_id": v38_adapters.GENERATOR_MODEL_ID,
            "max_calls": MAX_GENERATOR_CALLS,
            "max_output_tokens_per_request": (
                v38_adapters.GENERATOR_MAX_OUTPUT_TOKENS
            ),
            "conservative_reservation_cny": str(GENERATOR_RUN_CAP_CNY),
            "run_cap_cny": str(GENERATOR_RUN_CAP_CNY),
        },
        "reviewer": {
            "reviewer_id": v38_adapters.REVIEWER_ID,
            "model_id": v38_adapters.REVIEWER_MODEL_ID,
            "max_calls": MAX_REVIEWER_CALLS,
            "max_output_tokens_per_request": (
                v38_adapters.REVIEWER_MAX_OUTPUT_TOKENS
            ),
            "conservative_reservation_cny": str(REVIEWER_RUN_CAP_CNY),
            "run_cap_cny": str(REVIEWER_RUN_CAP_CNY),
            "only_called_after_candidate_parse": True,
        },
        "combined_conservative_reservation_cny": str(COMBINED_RUN_CAP_CNY),
        "combined_run_cap_cny": str(COMBINED_RUN_CAP_CNY),
        "boundary": boundary_metadata(),
    }


def source_hashes() -> dict[str, str]:
    path = Path(__file__).resolve()
    return {
        str(path.relative_to(PROJECT)).replace("\\", "/"): file_sha256(path),
    }


def _expected_freeze_body() -> dict[str, Any]:
    record = _v38_record()
    case = _single_case()
    case_document = {
        "case_id": CASE_ID,
        "actor_id": case.scenario.participant_order[0],
        "scenario": case.scenario.to_dict(),
        "smoke_limits": _smoke_limits().to_dict(),
    }
    return {
        "format": FREEZE_FORMAT,
        "fresh_development_only": True,
        "real_profile_or_key_access": False,
        "formal_holdout": False,
        "authorization_marker": AUTHORIZATION,
        "authorized_scope": (
            "one_generation_and_conditional_one_review_for_one_action_attempt"
        ),
        "real_model_calls_executed": 0,
        "v38_freeze_file_sha256": file_sha256(V38_FREEZE_PATH),
        "v38_freeze_internal_sha256": record["freeze_sha256"],
        "v38_cases_sha256": record["cases_sha256"],
        "smoke_case": case_document,
        "smoke_case_sha256": canonical_sha256(case_document),
        "plan": development_plan(),
        "source_hashes": source_hashes(),
    }


def create_freeze() -> dict[str, Any]:
    record = _expected_freeze_body()
    record["freeze_sha256"] = canonical_sha256(record)
    return record


def verify_freeze(record: object) -> dict[str, Any]:
    if not isinstance(record, dict) or "freeze_sha256" not in record:
        raise SmokeError("v39 冻结结构无效", code="FREEZE_INVALID")
    body = {
        key: value
        for key, value in record.items()
        if key != "freeze_sha256"
    }
    if record["freeze_sha256"] != canonical_sha256(body):
        raise SmokeError("v39 冻结摘要不一致", code="FREEZE_TAMPERED")
    if body != _expected_freeze_body():
        raise SmokeError("v39 冻结内容或源码已漂移", code="FREEZE_DRIFT")
    return deepcopy(record)


def load_freeze(path: Path = FREEZE_PATH) -> dict[str, Any]:
    try:
        record = json.loads(
            Path(path).read_text(encoding="utf-8"),
            object_pairs_hook=v38_runner._unique_object,
        )
    except (OSError, ValueError, TypeError):
        raise SmokeError("v39 冻结无法读取", code="FREEZE_INVALID") from None
    return verify_freeze(record)


def _default_root(root: Path | None = None) -> Path:
    if root is not None:
        return Path(root).expanduser().resolve()
    local_appdata = os.environ.get("LOCALAPPDATA", "").strip()
    if local_appdata:
        return Path(local_appdata).resolve() / "DormAgent"
    return Path.home() / "AppData" / "Local" / "DormAgent"


def default_ledger_paths(root: Path | None = None) -> tuple[Path, Path]:
    budget_root = _default_root(root)
    return (
        budget_root / "v39_decision_smoke_generation_budget_ledger.json",
        budget_root / "v39_decision_smoke_reviewer_budget_ledger.json",
    )


def _evidence_path(run_dir: Path) -> Path:
    return Path(run_dir) / EVIDENCE_FILE_NAMES[0]


def _initialize_vault(
    run_dir: Path,
    *,
    cipher: Any,
    run_id: str,
    freeze_sha256: str,
) -> tuple[DecisionEvidenceVault, dict[str, Any]]:
    vault = DecisionEvidenceVault(_evidence_path(run_dir), cipher=cipher)
    payload = empty_evidence_payload(
        run_id,
        freeze_sha256,
        generator_provider_id=v38_adapters.GENERATOR_PROVIDER_ID,
        generator_model_id=v38_adapters.GENERATOR_MODEL_ID,
        reviewer_id=v38_adapters.REVIEWER_ID,
        reviewer_model_id=v38_adapters.REVIEWER_MODEL_ID,
    )
    vault.save(payload)
    return vault, payload


def _reload_vault(
    run_dir: Path,
    *,
    cipher: Any,
    freeze_sha256: str,
) -> dict[str, Any]:
    payload = DecisionEvidenceVault(
        _evidence_path(run_dir),
        cipher=cipher,
    ).load()
    if payload["freeze_sha256"] != freeze_sha256:
        raise DecisionEvidenceError(
            "v39 证据库冻结摘要不匹配",
            code="DECISION_EVIDENCE_FREEZE_MISMATCH",
        )
    return payload


def _save_attempt(
    evidence: dict[str, Any],
    *,
    vault: DecisionEvidenceVault,
    payload: dict[str, Any],
    rows: list[dict[str, Any]],
) -> None:
    if payload["attempts"]:
        raise DecisionEvidenceError(
            "v39 烟雾只允许一个行动尝试",
            code="SMOKE_EVIDENCE_ATTEMPT_LIMIT",
        )
    attempt = deepcopy(evidence)
    attempt["sequence"] = 1
    attempt["captured_at"] = utc_now()
    payload["attempts"].append(attempt)
    payload["updated_at"] = utc_now()
    vault.save(payload)
    rows.append(v38_runner._public_attempt(evidence, sequence=1))


def _report_evidence(
    run_dir: Path,
    payload: dict[str, Any],
    *,
    cipher_label: str,
) -> dict[str, Any]:
    return v38_runner._evidence_summary(
        run_dir,
        [payload],
        cipher_label=cipher_label,
    )


def _base_report(
    freeze: dict[str, Any],
    *,
    report_format: str,
    mode: str,
    offline: bool,
) -> dict[str, Any]:
    return {
        "format": report_format,
        "mode": mode,
        "status": "prepared",
        "offline": offline,
        "real_profile_access": False,
        "formal_holdout": False,
        "boundary": boundary_metadata(),
        "plan": deepcopy(freeze["plan"]),
        "freeze_sha256": freeze["freeze_sha256"],
        "v38_freeze_sha256": freeze["v38_freeze_internal_sha256"],
        "authorization_marker": AUTHORIZATION,
        "public_report_contains_candidate_text_or_raw_review": False,
        "same_flash_model_two_call_review": False,
        "automatic_scripted_acceptance_is_not_semantic_quality": offline,
    }


def run_offline(freeze: dict[str, Any]) -> dict[str, Any]:
    verify_freeze(freeze)
    case = _single_case()
    limits = _smoke_limits()
    generator = OfflineDecisionGenerator()
    reviewer = OfflineDecisionReviewer()
    rows: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="dorm-v39-smoke-offline-") as temp:
        run_dir = Path(temp)
        cipher = v38_runner.ProcessLocalRehearsalCipher()
        vault, payload = _initialize_vault(
            run_dir,
            cipher=cipher,
            run_id=new_run_id(),
            freeze_sha256=freeze["freeze_sha256"],
        )

        def on_attempt(evidence: dict[str, Any]) -> None:
            _save_attempt(
                evidence,
                vault=vault,
                payload=payload,
                rows=rows,
            )

        provider = ControlledDecisionProvider(
            generator,
            reviewer,
            allow_external_model_calls=False,
            on_attempt=on_attempt,
        )
        result = run_negotiation(
            scenario=case.scenario,
            states=case.states,
            provider=provider,
            limits=limits,
        )
        reloaded = _reload_vault(
            run_dir,
            cipher=cipher,
            freeze_sha256=freeze["freeze_sha256"],
        )
        evidence = _report_evidence(
            run_dir,
            reloaded,
            cipher_label="process_local_offline_fake_cipher",
        )
        evidence["reloaded_verified"] = True

    report = _base_report(
        freeze,
        report_format=OFFLINE_FORMAT,
        mode="offline_scripted_one_attempt_smoke",
        offline=True,
    )
    report.update(
        status="accepted",
        fatal_code="",
        rows=deepcopy(rows),
        decision_attempts=len(rows),
        accepted_by_model_review=sum(
            bool(row["review_accepted"]) for row in rows
        ),
        rejected_or_failed=sum(
            not bool(row["review_accepted"]) for row in rows
        ),
        generator_attempts=generator.snapshot()["generation_calls"],
        reviewer_attempts=reviewer.snapshot()["review_calls"],
        underlying_external_model_calls_reported=0,
        v33_host_shadow_external_model_calls=result.external_model_calls,
        host_validated_action=result.decisions[0]["action"],
        engine_completed_decisions=result.decision_count,
        stop_reason=result.stop_reason,
        smoke_action_opportunity_completed=True,
        full_case_completion_claimed=False,
        evidence=evidence,
    )
    return report


def _new_live_clients(
    generation_ledger: Path,
    reviewer_ledger: Path,
    *,
    credential_loader: Callable[[], str] | None,
    generator_transport: Any,
    reviewer_transport: Any,
    budget_reader: Callable[[Path], dict[str, Any]],
) -> tuple[Any, Any]:
    generator = v38_adapters.DeepSeekAutonomousDecisionGeneratorClient(
        generation_ledger,
        authorization=V38_AUTHORIZATION,
        max_calls=MAX_GENERATOR_CALLS,
        run_cap=GENERATOR_RUN_CAP_CNY,
        credential_loader=credential_loader,
        transport=generator_transport,
        budget_reader=budget_reader,
    )
    reviewer = v38_adapters.DeepSeekAutonomousDecisionReviewerClient(
        reviewer_ledger,
        authorization=V38_AUTHORIZATION,
        max_calls=MAX_REVIEWER_CALLS,
        run_cap=REVIEWER_RUN_CAP_CNY,
        credential_loader=credential_loader,
        transport=reviewer_transport,
        budget_reader=budget_reader,
    )
    return generator, reviewer


def execute_live(
    run_dir: Path,
    *,
    authorization: str | None,
    use_saved_key: bool = False,
    credential_loader: Callable[[], str] | None = None,
    generator_transport: Any = None,
    reviewer_transport: Any = None,
    budget_reader: Callable[[Path], dict[str, Any]] = (
        v38_adapters.v23_adapters.budget_inventory
    ),
    generation_ledger_path: Path | None = None,
    reviewer_ledger_path: Path | None = None,
    freeze_path: Path = FREEZE_PATH,
    cipher: Any = None,
) -> dict[str, Any]:
    if authorization != AUTHORIZATION:
        raise SmokeError(
            "v39 最小真实烟雾尚未得到精确授权",
            code="AUTHORIZATION_REQUIRED",
        )
    if credential_loader is None and not use_saved_key:
        raise SmokeError(
            "live 必须显式选择保存的 DPAPI 凭据或注入测试读取器",
            code="CREDENTIAL_SOURCE_REQUIRED",
        )
    run_dir = Path(run_dir).expanduser().resolve()
    project_root = PROJECT.resolve()
    if run_dir == project_root or project_root in run_dir.parents:
        raise SmokeError(
            "v39 真实运行目录必须在仓库外",
            code="RUN_DIRECTORY_INVALID",
        )
    if run_dir.exists():
        raise FileExistsError("v39 运行目录已存在，不覆盖、不重跑")
    freeze = load_freeze(freeze_path)
    plan = freeze["plan"]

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
        raise SmokeError(
            "v39 生成与复核必须使用独立费用台账",
            code="LEDGER_POLICY",
        )
    if generation_ledger_path.parent != reviewer_ledger_path.parent:
        raise SmokeError(
            "v39 双端口台账必须位于同一预算范围",
            code="LEDGER_POLICY",
        )
    if generation_ledger_path.exists() or reviewer_ledger_path.exists():
        raise FileExistsError("v39 台账已存在，不覆盖或重跑")
    ledger_root = generation_ledger_path.parent
    required = Decimal(plan["combined_conservative_reservation_cny"])
    if required > COMBINED_RUN_CAP_CNY:
        raise SmokeError("v39 计划超过本轮上限", code="BUDGET_LIMIT")
    try:
        inventory = budget_reader(ledger_root)
        remaining = Decimal(inventory["remaining_cny"])
    except Exception:
        raise SmokeError("v39 累计预算状态无效", code="BUDGET_LIMIT") from None
    if not remaining.is_finite() or remaining < required:
        raise SmokeError("v39 累计预算不足", code="BUDGET_LIMIT")

    run_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
    report_path = run_dir / "live-report-v1.json"
    run_id = new_run_id()
    cipher_label = (
        "windows_dpapi_current_user"
        if cipher is None
        else "injected_test_cipher"
    )
    vault, payload = _initialize_vault(
        run_dir,
        cipher=cipher,
        run_id=run_id,
        freeze_sha256=freeze["freeze_sha256"],
    )
    report = _base_report(
        freeze,
        report_format=REPORT_FORMAT,
        mode="controlled_one_action_real_smoke",
        offline=False,
    )
    report["same_flash_model_two_call_review"] = True
    report.update(
        run_id=run_id,
        budget_before=inventory,
        credential_sources={
            "generator": "not_loaded",
            "reviewer": "not_loaded",
        },
        evidence=_report_evidence(
            run_dir,
            payload,
            cipher_label=cipher_label,
        ),
    )
    report["evidence"]["reloaded_verified"] = False
    v38_runner.write_new(report_path, report)

    generator: Any = None
    reviewer: Any = None
    rows: list[dict[str, Any]] = []
    provider: ControlledDecisionProvider | None = None
    fatal_code = ""
    result: Any = None
    try:
        generator, reviewer = _new_live_clients(
            generation_ledger_path,
            reviewer_ledger_path,
            credential_loader=credential_loader,
            generator_transport=generator_transport,
            reviewer_transport=reviewer_transport,
            budget_reader=budget_reader,
        )

        def on_attempt(evidence: dict[str, Any]) -> None:
            _save_attempt(
                evidence,
                vault=vault,
                payload=payload,
                rows=rows,
            )
            report["rows"] = deepcopy(rows)
            report["decision_attempts"] = len(rows)
            report["evidence"] = _report_evidence(
                run_dir,
                payload,
                cipher_label=cipher_label,
            )
            report["evidence"]["reloaded_verified"] = False
            v38_runner.checkpoint(report_path, report)

        provider = ControlledDecisionProvider(
            generator,
            reviewer,
            allow_external_model_calls=True,
            on_attempt=on_attempt,
        )
        case = _single_case()
        result = run_negotiation(
            scenario=case.scenario,
            states=case.states,
            provider=provider,
            limits=_smoke_limits(),
        )
    except KeyboardInterrupt:
        fatal_code = "INTERRUPTED"
    except Exception as error:
        if provider is not None:
            fatal_code = v38_runner._error_code(error, provider)
        else:
            fatal_code = str(
                getattr(error, "code", "SMOKE_EXECUTION_FAILED")
            )

    accepted = (
        not fatal_code
        and result is not None
        and result.decision_count == 1
        and len(rows) == 1
        and bool(rows[0]["review_accepted"])
    )
    if not accepted and not fatal_code:
        fatal_code = "SMOKE_DECISION_NOT_ACCEPTED"
    report.update(
        status="accepted" if accepted else "stopped",
        fatal_code=fatal_code,
        rows=deepcopy(rows),
        decision_attempts=len(rows),
        accepted_by_model_review=sum(
            bool(row["review_accepted"]) for row in rows
        ),
        rejected_or_failed=sum(
            not bool(row["review_accepted"]) for row in rows
        ),
        host_validated_action=(
            result.decisions[0]["action"]
            if result is not None and result.decision_count == 1
            else None
        ),
        engine_completed_decisions=(
            result.decision_count if result is not None else 0
        ),
        stop_reason=result.stop_reason if result is not None else "",
        smoke_action_opportunity_completed=len(rows) == 1,
        full_case_completion_claimed=False,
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
    generation_attempts = getattr(generator, "external_model_calls", 0)
    review_attempts = getattr(reviewer, "external_model_calls", 0)
    report["generator_attempts"] = generation_attempts
    report["reviewer_attempts"] = review_attempts
    report["underlying_external_model_calls_reported"] = (
        generation_attempts + review_attempts
    )
    report["v33_host_shadow_external_model_calls"] = (
        result.external_model_calls if result is not None else 0
    )
    if (
        generation_attempts > MAX_GENERATOR_CALLS
        or review_attempts > MAX_REVIEWER_CALLS
        or report["underlying_external_model_calls_reported"]
        > MAX_EXTERNAL_CALLS
    ):
        report["status"] = "stopped"
        report["fatal_code"] = "SMOKE_CALL_CAP_EXCEEDED"

    try:
        reloaded = _reload_vault(
            run_dir,
            cipher=cipher,
            freeze_sha256=freeze["freeze_sha256"],
        )
        report["evidence"] = _report_evidence(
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
    v38_runner.checkpoint(report_path, report)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="v39 单行动机会最小真实决策烟雾运行器"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("plan")
    freeze_command = commands.add_parser("freeze")
    freeze_command.add_argument("--output", type=Path, default=FREEZE_PATH)
    offline_command = commands.add_parser("offline")
    offline_command.add_argument("--freeze", type=Path, default=FREEZE_PATH)
    offline_command.add_argument("--output", type=Path, default=OFFLINE_PATH)
    live_command = commands.add_parser("live")
    live_command.add_argument("--freeze", type=Path, default=FREEZE_PATH)
    live_command.add_argument("--run-dir", type=Path, required=True)
    live_command.add_argument("--authorization")
    live_command.add_argument("--use-saved-key", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            print(json.dumps(development_plan(), ensure_ascii=False, indent=2))
            return 0
        if args.command == "freeze":
            v38_runner.write_new(args.output, create_freeze())
            print(f"v39 冻结完成：{args.output}")
            return 0
        if args.command == "offline":
            report = run_offline(load_freeze(args.freeze))
            v38_runner.write_new(args.output, report)
            print(json.dumps({
                "status": report["status"],
                "decision_attempts": report["decision_attempts"],
                "generator_attempts": report["generator_attempts"],
                "reviewer_attempts": report["reviewer_attempts"],
                "host_validated_action": report["host_validated_action"],
                "real_network_calls": 0,
            }, ensure_ascii=False))
            return 0 if report["status"] == "accepted" else 1
        report = execute_live(
            args.run_dir,
            authorization=args.authorization,
            use_saved_key=args.use_saved_key,
            freeze_path=args.freeze,
        )
        print(json.dumps({
            "status": report["status"],
            "fatal_code": report["fatal_code"],
            "decision_attempts": report["decision_attempts"],
            "generator_attempts": report.get("generator_attempts", 0),
            "reviewer_attempts": report.get("reviewer_attempts", 0),
            "host_validated_action": report.get("host_validated_action"),
        }, ensure_ascii=False))
        return 0 if report["status"] in {"accepted", "stopped"} else 1
    except (
        SmokeError,
        FileExistsError,
        DecisionEvidenceError,
        DecisionPortError,
    ) as error:
        code = getattr(error, "code", "OUTPUT_EXISTS")
        print(json.dumps({"ok": False, "code": code}, ensure_ascii=False))
        return 2
    except v38_adapters.AdapterError as error:
        print(json.dumps({"ok": False, "code": error.code}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "AUTHORIZATION",
    "CASE_ID",
    "COMBINED_RUN_CAP_CNY",
    "FREEZE_PATH",
    "MAX_EXTERNAL_CALLS",
    "OFFLINE_PATH",
    "SmokeError",
    "create_freeze",
    "default_ledger_paths",
    "development_plan",
    "execute_live",
    "load_freeze",
    "run_offline",
    "verify_freeze",
]
