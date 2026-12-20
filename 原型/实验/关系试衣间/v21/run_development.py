"""Freeze and run the v21 controlled-expression development set.

The default commands are offline.  ``live`` requires the exact authorization
marker, an intact frozen manifest, an absent output path, a fresh offline
rehearsal, cumulative budget availability and an explicitly requested saved
DPAPI credential.  No command in this module changes v20 artifacts or reads a
real profile.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any, Callable


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[3]
PROTOTYPE = HERE.parents[2]
OPEN_SOURCE = HERE.parent.parent / "开源分身"
V20_ROOT = HERE.parent / "v20"
V22_ROOT = OPEN_SOURCE / "v22"
V38_ROOT = OPEN_SOURCE / "v38"
for directory in (PROTOTYPE, V38_ROOT, V22_ROOT, V20_ROOT, HERE):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from development_cases import (  # noqa: E402
    CATALOG_ID,
    canonical_sha256,
    development_cases,
    validate_case_set,
)
from expression_adapter import (  # noqa: E402
    AUTHORIZATION,
    MAX_CALLS_CEILING,
    MAX_OUTPUT_TOKENS,
    MAX_RUN_CAP_CNY,
    AdapterError,
    DeepSeekExpressionClient,
    default_ledger_path,
    request_body,
    reservation,
)
from generation_port import InjectedGenerativeExpressionProvider  # noqa: E402
from typed_expression import (  # noqa: E402
    MODEL_PORT_PROVIDER,
    ModelValidationError,
    OfflineTypedExpressionProvider,
    TypedExpressionError,
    build_provider_audit,
    expression_request,
    seal_context,
    validate_typed_expression,
)
from v22_client import budget_inventory  # noqa: E402


ARTIFACTS = HERE / "artifacts"
FREEZE_PATH = ARTIFACTS / "development-freeze-v1.json"
FREEZE_FORMAT = "relationship-fitting-room-v21-expression-freeze-v1"
PLAN_FORMAT = "relationship-fitting-room-v21-expression-plan-v1"
REPORT_FORMAT = "relationship-fitting-room-v21-expression-report-v1"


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


def _sealed(case: dict[str, Any]):
    return seal_context(
        case["profile"],
        actor_id=case["decision"]["actor_id"],
        decision=case["decision"],
        preferred_evidence_ids=case["preferred_evidence_ids"],
    )


def development_plan(cases: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    selected = validate_case_set(
        development_cases() if cases is None else cases
    )
    rows: list[dict[str, Any]] = []
    total = Decimal("0")
    for case in selected:
        context = _sealed(case)
        request = expression_request(context, case["decision"])
        body = request_body(request)
        reserved = reservation(len(body))
        total += reserved
        rows.append(
            {
                "case_id": case["case_id"],
                "actor_id": case["decision"]["actor_id"],
                "action_type": case["decision"]["action_type"],
                "request_bytes": len(body),
                "conservative_reservation_cny": str(reserved),
                "request_digest": hashlib.sha256(body).hexdigest(),
            }
        )
    if len(rows) > MAX_CALLS_CEILING:
        raise DevelopmentError("v21 计划超过调用数上限", code="CALL_LIMIT")
    if total > MAX_RUN_CAP_CNY:
        raise DevelopmentError("v21 计划超过单轮预算上限", code="BUDGET_LIMIT")
    return {
        "format": PLAN_FORMAT,
        "catalog_id": CATALOG_ID,
        "model_id": "deepseek-flash",
        "max_requests": len(rows),
        "max_output_tokens_per_request": MAX_OUTPUT_TOKENS,
        "conservative_reservation_cny": str(total),
        "run_cap_cny": str(MAX_RUN_CAP_CNY),
        "cases": rows,
    }


def source_hashes() -> dict[str, str]:
    paths = [
        HERE / "expression_adapter.py",
        HERE / "development_cases.py",
        HERE / "run_development.py",
        V20_ROOT / "generation_port.py",
        V20_ROOT / "typed_expression.py",
        V20_ROOT / "engine.py",
        V20_ROOT / "contracts.py",
        V38_ROOT / "v38_protocol.py",
        V38_ROOT / "v38_typed.py",
        V22_ROOT / "v22_client.py",
        PROTOTYPE / "deepseek_client.py",
        PROTOTYPE / "local_credentials.py",
        PROTOTYPE / "model_profiles.py",
        PROTOTYPE / "model_rules.py",
    ]
    missing = [str(path) for path in paths if not path.is_file()]
    if missing:
        raise FileNotFoundError("v21 绑定源码缺失：" + ", ".join(missing))
    return {
        str(path.relative_to(PROJECT)).replace("\\", "/"): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in sorted(paths)
    }


def create_freeze() -> dict[str, Any]:
    cases = development_cases()
    record: dict[str, Any] = {
        "format": FREEZE_FORMAT,
        "catalog_id": CATALOG_ID,
        "fresh_development_only": True,
        "real_profile_or_key_access": False,
        "formal_holdout": False,
        "cases": cases,
        "case_set_sha256": canonical_sha256(cases),
        "plan": development_plan(cases),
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
        "cases",
        "case_set_sha256",
        "plan",
        "source_hashes",
        "freeze_sha256",
    }
    if not isinstance(record, dict) or set(record) != expected_keys:
        raise DevelopmentError("v21 冻结结构无效", code="FREEZE_INVALID")
    body = {key: value for key, value in record.items() if key != "freeze_sha256"}
    if record["freeze_sha256"] != canonical_sha256(body):
        raise DevelopmentError("v21 冻结摘要不一致", code="FREEZE_TAMPERED")
    cases = validate_case_set(record["cases"])
    if (
        record["format"] != FREEZE_FORMAT
        or record["catalog_id"] != CATALOG_ID
        or record["fresh_development_only"] is not True
        or record["real_profile_or_key_access"] is not False
        or record["formal_holdout"] is not False
        or record["case_set_sha256"] != canonical_sha256(cases)
        or record["plan"] != development_plan(cases)
        or record["source_hashes"] != source_hashes()
    ):
        raise DevelopmentError("v21 冻结内容或源码已漂移", code="FREEZE_DRIFT")
    return deepcopy(cases)


def write_new(path: Path, value: object) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def checkpoint(path: Path, value: object) -> None:
    path = Path(path)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    temporary.replace(path)


def load_freeze(path: Path = FREEZE_PATH) -> dict[str, Any]:
    try:
        record = json.loads(
            Path(path).read_text(encoding="utf-8"),
            object_pairs_hook=_unique_object,
        )
    except (OSError, ValueError, TypeError):
        raise DevelopmentError("v21 冻结无法读取", code="FREEZE_INVALID") from None
    verify_freeze(record)
    return record


def _offline_case(case: dict[str, Any], provider: OfflineTypedExpressionProvider):
    context = _sealed(case)
    before = provider.snapshot()
    candidate = provider.generate(context, deepcopy(case["decision"]))
    after = provider.snapshot()
    audit = build_provider_audit(
        provider_id=provider.provider_id,
        before=before,
        after=after,
        candidate=candidate,
        context=context,
        decision=case["decision"],
    )
    result = validate_typed_expression(
        candidate,
        context,
        case["decision"],
        provider_id=provider.provider_id,
        provider_audit=audit,
    )
    return result.provider_audit


def run_offline(cases: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    selected = validate_case_set(
        development_cases() if cases is None else cases
    )
    provider = OfflineTypedExpressionProvider()
    rows: list[dict[str, Any]] = []
    for case in selected:
        audit = _offline_case(case, provider)
        rows.append(
            {
                "case_id": case["case_id"],
                "accepted": True,
                "validator": "v38_protocol.review_candidate",
                "generation_calls": audit["generation_calls"],
                "external_model_calls": audit["external_model_calls"],
            }
        )
    return {
        "format": REPORT_FORMAT,
        "mode": "offline_deterministic_rehearsal",
        "status": "completed",
        "offline": True,
        "real_profile_or_key_access": False,
        "external_model_calls": 0,
        "accepted": len(rows),
        "total": len(selected),
        "rows": rows,
        "provider": provider.provider_id,
    }


def run_injected(
    client: DeepSeekExpressionClient,
    cases: list[dict[str, Any]],
) -> dict[str, Any]:
    provider = InjectedGenerativeExpressionProvider(client)
    rows: list[dict[str, Any]] = []
    stopped = False
    for case in cases:
        context = _sealed(case)
        before = provider.snapshot()
        candidate = None
        code = ""
        stage = "generate"
        try:
            candidate = provider.generate(context, deepcopy(case["decision"]))
        except TypedExpressionError as error:
            code = error.code
        after = provider.snapshot()
        row: dict[str, Any] = {
            "case_id": case["case_id"],
            "request_digest": hashlib.sha256(
                json.dumps(
                    expression_request(context, case["decision"]),
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode("utf-8")
            ).hexdigest(),
            "generation_calls": after["generation_calls"] - before["generation_calls"],
            "external_model_calls": (
                after["external_model_calls"] - before["external_model_calls"]
            ),
            "accepted": False,
        }
        if candidate is not None:
            try:
                stage = "provider_audit"
                audit = build_provider_audit(
                    provider_id=provider.provider_id,
                    before=before,
                    after=after,
                    candidate=candidate,
                    context=context,
                    decision=case["decision"],
                )
                row["provider_audit"] = audit
                stage = "v38_review"
                result = validate_typed_expression(
                    candidate,
                    context,
                    case["decision"],
                    provider_id=provider.provider_id,
                    provider_audit=audit,
                )
                row["accepted"] = True
                row["validation_digest"] = result.validation_digest
                code = ""
            except TypedExpressionError as error:
                code = error.code
            except ModelValidationError as error:
                code = error.code
        row["failed_stage"] = "" if row["accepted"] else stage
        row["result_code"] = code
        rows.append(row)
        if code == "MODEL_GENERATION_FAILED":
            stopped = True
            break

    return {
        "format": REPORT_FORMAT,
        "mode": "controlled_generative_execution",
        "status": "stopped" if stopped else "completed",
        "offline": False,
        "real_profile_or_key_access": False,
        "provider": provider.provider_id,
        "model_id": client.model_id,
        "external_model_calls": client.external_model_calls,
        "generation_calls": provider.snapshot()["generation_calls"],
        "accepted": sum(bool(row["accepted"]) for row in rows),
        "rejected": sum(not bool(row["accepted"]) for row in rows),
        "processed": len(rows),
        "total": len(cases),
        "rows": rows,
        "adapters_audits": client.audits,
        "credential_source": client.credential_source,
        "ledger": client.ledger.summary(),
        "automatic_acceptance_is_not_naturalness_quality": True,
        "exact_fixed_intent_prevents_free_wording_evaluation": True,
    }


def execute_live(
    output: Path,
    *,
    authorization: str | None,
    use_saved_key: bool = False,
    credential_loader: Callable[[], str] | None = None,
    transport=None,
    budget_reader: Callable[[Path], dict[str, Any]] = budget_inventory,
    ledger_path: Path | None = None,
    freeze_path: Path = FREEZE_PATH,
) -> dict[str, Any]:
    if authorization != AUTHORIZATION:
        raise DevelopmentError(
            "v21 真实表达开发调用尚未得到精确授权",
            code="AUTHORIZATION_REQUIRED",
        )
    record = load_freeze(freeze_path)
    cases = validate_case_set(record["cases"])
    plan = development_plan(cases)
    if plan != record["plan"]:
        raise DevelopmentError("v21 计划与冻结不一致", code="FREEZE_DRIFT")
    required = Decimal(plan["conservative_reservation_cny"])
    if required > MAX_RUN_CAP_CNY:
        raise DevelopmentError("v21 计划超过本轮上限", code="BUDGET_LIMIT")
    if credential_loader is None and not use_saved_key:
        raise DevelopmentError(
            "live 必须显式选择已保存 DPAPI 凭据或注入测试读取器",
            code="CREDENTIAL_SOURCE_REQUIRED",
        )
    output = Path(output)
    if output.exists() or output.with_suffix(output.suffix + ".tmp").exists():
        raise FileExistsError("v21 输出路径已存在，不覆盖、不自动重跑")

    rehearsal = run_offline(cases)
    if rehearsal["accepted"] != rehearsal["total"]:
        raise DevelopmentError("v21 离线复核未全通过", code="OFFLINE_REHEARSAL_FAILED")
    inventory = budget_reader(Path(ledger_path or default_ledger_path()).parent)
    try:
        remaining = Decimal(inventory["remaining_cny"])
    except (KeyError, ValueError, TypeError):
        raise DevelopmentError("v21 累计预算状态无效", code="BUDGET_LIMIT") from None
    if not remaining.is_finite() or remaining < required:
        raise DevelopmentError("v21 累计预算不足", code="BUDGET_LIMIT")

    report: dict[str, Any] = {
        "format": REPORT_FORMAT,
        "status": "prepared",
        "plan": plan,
        "freeze_sha256": record["freeze_sha256"],
        "budget_before": inventory,
        "credential_source": "not_loaded",
    }
    write_new(output, report)
    client: DeepSeekExpressionClient | None = None
    try:
        client = DeepSeekExpressionClient(
            Path(ledger_path or default_ledger_path()),
            authorization=authorization,
            max_calls=plan["max_requests"],
            run_cap=required,
            credential_loader=credential_loader,
            transport=transport,
            budget_reader=budget_reader,
        )
        report.update(run_injected(client, cases))
    except KeyboardInterrupt:
        report.update(status="stopped", fatal_code="INTERRUPTED")
    except Exception as error:
        report.update(
            status="stopped",
            fatal_code=getattr(error, "code", "UNEXPECTED_FAILURE"),
        )
    if client is not None:
        report["external_model_calls_total"] = client.external_model_calls
        report["credential_source"] = client.credential_source
        report["budget_after"] = client.ledger.summary()
    checkpoint(output, report)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="v21 受控模型表达离线开发运行器")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("plan")
    freeze_command = commands.add_parser("freeze")
    freeze_command.add_argument("--output", type=Path, default=FREEZE_PATH)
    offline_command = commands.add_parser("offline")
    offline_command.add_argument("--freeze", type=Path, default=FREEZE_PATH)
    live_command = commands.add_parser("live")
    live_command.add_argument("--freeze", type=Path, default=FREEZE_PATH)
    live_command.add_argument("--output", type=Path, required=True)
    live_command.add_argument("--authorization")
    live_command.add_argument("--use-saved-key", action="store_true")
    args = parser.parse_args(argv)

    try:
        if args.command == "plan":
            print(json.dumps(development_plan(), ensure_ascii=False, indent=2))
            return 0
        elif args.command == "freeze":
            record = create_freeze()
            write_new(args.output, record)
            print(f"v21 冻结完成：{args.output}")
            return 0
        elif args.command == "offline":
            record = load_freeze(args.freeze)
            report = run_offline(record["cases"])
            print(
                f"v21 离线复核 {report['accepted']}/{report['total']}，"
                "外部模型调用 0"
            )
            return 0
        else:
            report = execute_live(
                args.output,
                authorization=args.authorization,
                use_saved_key=args.use_saved_key,
                freeze_path=args.freeze,
            )
            print(
                f"v21 真实开发状态：{report['status']}，"
                f"外部调用 {report.get('external_model_calls_total', 0)}"
            )
            return 0 if report.get("status") in {"completed", "stopped"} else 1
    except (AdapterError, DevelopmentError, FileExistsError) as error:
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
    "REPORT_FORMAT",
    "checkpoint",
    "create_freeze",
    "development_plan",
    "execute_live",
    "load_freeze",
    "run_injected",
    "run_offline",
    "source_hashes",
    "verify_freeze",
    "write_new",
]
