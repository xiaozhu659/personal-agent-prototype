"""Dry-run-first v11 model extraction followed by v10 time-window checks."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict
from datetime import datetime, timezone
from decimal import Decimal
import getpass
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
OPEN_AGENT = HERE.parent
V8 = OPEN_AGENT / "v8"
V8B = OPEN_AGENT / "v8b"
V8C = OPEN_AGENT / "v8c"
V9 = OPEN_AGENT / "v9"
V10 = OPEN_AGENT / "v10"
PROTOTYPE = HERE.parents[2]
for path in (PROTOTYPE, V8, V8B, V8C, V9, V10, HERE):
    sys.path.insert(0, str(path))

from dataset_guard import audit_dataset
from deepseek_client import (
    BUDGET_CNY,
    DOCUMENTATION_CHECKED_AT,
    DOCUMENTED_VERSION_MAPPING,
    MODEL,
    BudgetLedger,
    ClientError,
    Transport,
)
from deepseek_template_extractor import (
    MAX_CASE_REQUESTS,
    DeepSeekTemplateExtractionClient,
)
from evaluate import (
    DEFAULT_DEV_DATASET,
    RETIRED_COMPARISON_PATHS,
    evaluate_dataset,
)
from experiment import load_dataset
from extraction import condition_templates_for_case_v11, load_records
from structured_models import ScenarioFact


RUN_FORMAT = "v11-model-extraction-time-window-run-v1"
DATA_PROCESSING_WARNING = (
    "真实调用会把每道合成宿舍题面发送给 DeepSeek。输入输出可能用于服务改进，"
    "API 专属留存期限、训练使用和删除流程仍未完全明确；不接受时不要输入 LIVE。"
)


def _appdata_dir() -> Path:
    return Path(
        os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")
    ) / "DormAgent"


def default_ledger_path() -> Path:
    return _appdata_dir() / "v11_model_extraction_budget_ledger.json"


def default_output_path() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return HERE / "artifacts" / f"model-extraction-v11-live-{stamp}.json"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _metadata(path: Path, key: str) -> str:
    row = json.loads(path.read_text(encoding="utf-8"))
    value = row.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"dataset {key} is required")
    return value


def _standard_ledger_usage(path: Path) -> Decimal:
    summary = BudgetLedger(path).summary()
    status = summary.get("status")
    if status == "not_created":
        return Decimal(0)
    if status != "ready":
        raise ClientError(
            "existing budget ledger is not safe to read",
            code="LEDGER_NOT_READY",
        )
    try:
        spent = Decimal(summary["spent_cny"])
        reserved = Decimal(summary["reserved_cny"])
    except Exception:
        raise ClientError("budget ledger amount is invalid", code="LEDGER_INVALID") from None
    if (
        not spent.is_finite()
        or not reserved.is_finite()
        or spent < 0
        or reserved < 0
    ):
        raise ClientError("budget ledger amount is invalid", code="LEDGER_INVALID")
    return spent + reserved


def _open_pilot_ledger_usage(path: Path) -> Decimal:
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(state, dict) or state.get("blocked"):
            raise ValueError
        amounts = [
            Decimal(state[key])
            for key in ("base_spent_cny", "spent_cny", "reserved_cny")
        ]
    except Exception:
        raise ClientError(
            "open-agent pilot ledger is not safe to read",
            code="LEDGER_NOT_READY",
        ) from None
    if any(not amount.is_finite() or amount < 0 for amount in amounts):
        raise ClientError("budget ledger amount is invalid", code="LEDGER_INVALID")
    return sum(amounts, Decimal(0))


def cumulative_ledger_usage(
    ledger_path: Path,
    *,
    appdata: Path | None = None,
) -> dict[str, str]:
    appdata = (appdata or _appdata_dir()).expanduser().resolve()
    stage_c = appdata / "stage_c_budget_ledger.json"
    open_pilot = appdata / "open_agent_pilot_budget_ledger.json"
    extras = (
        appdata / "real_profile_pilot_budget_ledger.json",
        appdata / "retrieval_judge_budget_ledger.json",
        appdata / "v8b_fact_extraction_budget_ledger.json",
        appdata / "v8c_template_extraction_budget_ledger.json",
        ledger_path.expanduser().resolve(),
    )
    if open_pilot.is_file():
        base = open_pilot.resolve()
        amount = _open_pilot_ledger_usage(base)
    else:
        base = stage_c.resolve()
        amount = _standard_ledger_usage(base)
    components = {str(base): str(amount)}
    counted = {base}
    cumulative = amount
    for path in extras:
        resolved = path.expanduser().resolve()
        if resolved in counted:
            continue
        value = _standard_ledger_usage(resolved)
        components[str(resolved)] = str(value)
        cumulative += value
        counted.add(resolved)
    return {
        "cumulative_used_cny": str(cumulative),
        "cumulative_remaining_cny": str(max(Decimal(0), BUDGET_CNY - cumulative)),
        "components": components,
    }


def build_plan(dataset_path: Path, ledger_path: Path) -> dict[str, Any]:
    dataset_path = dataset_path.expanduser().resolve()
    ledger_path = ledger_path.expanduser().resolve()
    guard = audit_dataset(
        dataset_path,
        comparison_paths=RETIRED_COMPARISON_PATHS,
    )
    data = load_dataset(
        dataset_path,
        expected_version=_metadata(dataset_path, "version"),
        expected_purpose=_metadata(dataset_path, "purpose"),
    )
    records = load_records(data["entries"])
    reservations = []
    for case in data["cases"]:
        templates = condition_templates_for_case_v11(case, records)
        reservations.append(
            {
                "case_id": case["id"],
                "condition_template_count": len(templates),
                "maximum_requests": MAX_CASE_REQUESTS,
                "reserved_upper_cny": str(
                    DeepSeekTemplateExtractionClient.estimate_case_reservation(
                        case["question"],
                        templates=templates,
                    )
                ),
            }
        )
    total = sum(
        (Decimal(row["reserved_upper_cny"]) for row in reservations),
        Decimal(0),
    )
    budget = cumulative_ledger_usage(ledger_path)
    return {
        "format": "v11-model-extraction-plan-v1",
        "mode": "dry-run",
        "dataset": str(dataset_path),
        "dataset_sha256": _sha256(dataset_path),
        "dataset_version": data["version"],
        "guard_ok": guard["ok"],
        "case_count": len(reservations),
        "minimum_request_count": len(reservations),
        "maximum_request_count": len(reservations) * MAX_CASE_REQUESTS,
        "model": MODEL,
        "documented_version": DOCUMENTED_VERSION_MAPPING,
        "documentation_checked_at": DOCUMENTATION_CHECKED_AT,
        "ledger_path": str(ledger_path),
        "estimated_upper_cny": str(total),
        "budget": budget,
        "within_cumulative_budget": total
        <= Decimal(budget["cumulative_remaining_cny"]),
        "request_reservations": reservations,
        "data_processing_warning": DATA_PROCESSING_WARNING,
        "run_policy": (
            "one primary extraction plus at most one candidate audit per scene; "
            "stop on first structural failure; no transport retry or repair"
        ),
    }


def _fact_rows(facts: Sequence[ScenarioFact]) -> list[dict[str, Any]]:
    return [asdict(fact) for fact in facts]


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    if temp.exists():
        raise FileExistsError(f"temporary output already exists: {temp}")
    temp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temp, path)


def _failure_payload(
    *,
    dataset_path: Path,
    output_path: Path,
    requests: Sequence[Mapping[str, Any]],
    facts_by_case: Mapping[str, Sequence[ScenarioFact]],
    error: BaseException,
) -> dict[str, Any]:
    return {
        "format": RUN_FORMAT,
        "status": "failed_closed",
        "failed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dataset": str(dataset_path),
        "dataset_sha256": _sha256(dataset_path),
        "error_type": type(error).__name__,
        "error_code": str(getattr(error, "code", type(error).__name__)),
        "requests": list(requests),
        "extracted_facts": {
            case_id: _fact_rows(facts)
            for case_id, facts in facts_by_case.items()
        },
        "automatic_retry": False,
        "api_key_recorded": False,
        "raw_model_response_recorded": False,
        "synthetic_only": True,
    }


def execute_extraction(
    dataset_path: Path,
    output_path: Path,
    ledger_path: Path,
    api_key: str,
    *,
    transport: Transport,
    progress: Callable[[str], None] | None = None,
    freeze_verification: Mapping[str, Any] | None = None,
    one_shot_claim: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    dataset_path = dataset_path.expanduser().resolve()
    output_path = output_path.expanduser().resolve()
    ledger_path = ledger_path.expanduser().resolve()
    if output_path.exists():
        raise FileExistsError(f"v11 output already exists: {output_path}")
    plan = build_plan(dataset_path, ledger_path)
    if not plan["within_cumulative_budget"]:
        raise ClientError("planned reservation exceeds CNY 100", code="BUDGET_LIMIT")
    data = load_dataset(
        dataset_path,
        expected_version=_metadata(dataset_path, "version"),
        expected_purpose=_metadata(dataset_path, "purpose"),
    )
    records = load_records(data["entries"])
    client = DeepSeekTemplateExtractionClient(
        api_key,
        ledger_path,
        transport=transport,
        live_enabled=True,
    )
    requests: list[dict[str, Any]] = []
    facts_by_case: dict[str, tuple[ScenarioFact, ...]] = {}

    for index, case in enumerate(data["cases"], start=1):
        templates = condition_templates_for_case_v11(case, records)
        try:
            facts = client.extract(
                case["question"],
                case_id=case["id"],
                templates=templates,
            )
        except BaseException as error:
            if client.last_metadata:
                requests.append({"case_id": case["id"], **client.last_metadata})
            _write_json_atomic(
                output_path,
                _failure_payload(
                    dataset_path=dataset_path,
                    output_path=output_path,
                    requests=requests,
                    facts_by_case=facts_by_case,
                    error=error,
                ),
            )
            raise
        facts_by_case[case["id"]] = facts
        requests.append({"case_id": case["id"], **client.last_metadata})
        if progress:
            progress(f"{index}/{len(data['cases'])} {case['id']}")

    try:
        report = evaluate_dataset(
            dataset_path,
            extracted_facts_by_case=facts_by_case,
            fact_source_label=f"live:{MODEL}",
        )
    except BaseException as error:
        _write_json_atomic(
            output_path,
            _failure_payload(
                dataset_path=dataset_path,
                output_path=output_path,
                requests=requests,
                facts_by_case=facts_by_case,
                error=error,
            ),
        )
        raise

    api_request_count = sum(
        int(row.get("api_request_count", 0)) for row in requests
    )
    report.update(
        {
            "format": RUN_FORMAT,
            "status": "completed",
            "completed_at": datetime.now(timezone.utc).isoformat(
                timespec="seconds"
            ),
            "plan": plan,
            "requests": requests,
            "extracted_facts": {
                case_id: _fact_rows(facts)
                for case_id, facts in facts_by_case.items()
            },
            "extraction_runtime": {
                "model": MODEL,
                "request_count": api_request_count,
                "automatic_retry": False,
                "api_key_recorded": False,
                "raw_model_response_recorded": False,
                "freeze_verification": (
                    dict(freeze_verification)
                    if freeze_verification is not None
                    else None
                ),
                "one_shot_claim": (
                    dict(one_shot_claim)
                    if one_shot_claim is not None
                    else None
                ),
                "ledger_summary": client.ledger.summary(),
            },
        }
    )
    report["runtime"].update(
        {
            "external_network_requests": api_request_count,
            "model_api_requests": api_request_count,
            "fact_source": f"live:{MODEL}",
        }
    )
    _write_json_atomic(output_path, report)
    return report


def _load_freeze_module():
    import importlib.util

    path = HERE / "freeze.py"
    spec = importlib.util.spec_from_file_location("v11_freeze", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load v11 freeze module: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="v11 extraction plus explicit time windows; dry-run default."
    )
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DEV_DATASET)
    parser.add_argument("--ledger", type=Path, default=default_ledger_path())
    parser.add_argument("--output", type=Path)
    parser.add_argument("--freeze", type=Path)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args(argv)

    try:
        if (
            args.live
            and args.dataset.resolve() != DEFAULT_DEV_DATASET.resolve()
            and args.freeze is None
        ):
            raise ValueError(
                "non-development live runs require a verified one-shot freeze"
            )
        freeze_manifest = None
        if args.freeze is not None:
            freeze_manifest = _load_freeze_module().verify_fresh_seal(
                fresh_freeze_path=args.freeze.resolve(),
                fresh_dataset=args.dataset.resolve(),
            )
        plan = build_plan(args.dataset, args.ledger)
        if freeze_manifest is not None:
            plan["freeze_verification"] = {
                "verified": True,
                "fresh_dataset_sha256": freeze_manifest[
                    "fresh_dataset_sha256"
                ],
                "one_shot": True,
            }
    except Exception as error:
        print(
            json.dumps(
                {
                    "mode": "blocked",
                    "error_type": type(error).__name__,
                    "error_code": getattr(error, "code", ""),
                    "error_message": str(error)[:500],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1
    print(json.dumps(plan, ensure_ascii=False, indent=2))
    if not plan["within_cumulative_budget"]:
        print("blocked: planned reservation exceeds the CNY 100 budget")
        return 1
    if not args.live:
        print("dry-run: no Key read, ledger created, or network request sent")
        return 0

    output = (args.output or default_output_path()).expanduser().resolve()
    if output.exists():
        print(f"blocked: output already exists: {output}")
        return 1
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("blocked: live mode requires a visible interactive owner terminal")
        return 1
    if input(
        "type LIVE after reviewing and accepting the data summary: "
    ).strip() != "LIVE":
        print("exited without reading a Key or sending a request")
        return 1
    api_key = getpass.getpass(
        "enter a new DeepSeek API Key locally (hidden): "
    )
    if not api_key:
        print("exited: empty Key")
        return 1

    one_shot_claim = None
    if args.freeze is not None:
        one_shot_claim = _load_freeze_module().claim_one_shot(
            fresh_freeze_path=args.freeze.resolve()
        )

    from deepseek_client import UrllibTransport

    try:
        report = execute_extraction(
            args.dataset,
            output,
            args.ledger,
            api_key,
            transport=UrllibTransport(),
            progress=lambda text: print(text, flush=True),
            freeze_verification=plan.get("freeze_verification"),
            one_shot_claim=one_shot_claim,
        )
    except Exception as error:
        print(
            json.dumps(
                {
                    "status": "failed_closed",
                    "error_type": type(error).__name__,
                    "error_code": getattr(error, "code", ""),
                    "output": str(output),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1
    print(
        json.dumps(
            {
                "status": report["status"],
                "output": str(output),
                "summary": report["summary"],
                "ledger_summary": report["extraction_runtime"][
                    "ledger_summary"
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if report["summary"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
