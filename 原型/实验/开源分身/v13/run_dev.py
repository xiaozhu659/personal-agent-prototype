"""Dry-run-first v13 live-development runner without a fresh seal."""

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
V11 = OPEN_AGENT / "v11"
V12 = OPEN_AGENT / "v12"
PROTOTYPE = HERE.parents[2]
for path in (PROTOTYPE, V8, V8B, V8C, V9, V10, V11, V12, HERE):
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
    UrllibTransport,
)
from deepseek_template_extractor import MAX_CASE_REQUESTS
from evaluate import evaluate_dataset
from experiment import load_dataset
from extraction import condition_templates_for_case_v11, load_records
from run_extraction import (
    _standard_ledger_usage,
    cumulative_ledger_usage as _v11_cumulative_ledger_usage,
)
from structured_models import ScenarioFact

from client import (
    DiagnosticTransport,
    V13TemplateExtractionClient,
    continue_after_structure_failure,
)


DEFAULT_DATASET = HERE / "cases" / "model_extraction_dev_v13.json"
RUN_FORMAT = "v13-model-extraction-dev-run-v1"
DATA_PROCESSING_WARNING = (
    "真实开发调用会把每道合成宿舍题面发送给 DeepSeek。输入输出可能用于服务改进，"
    "API 专属留存期限、训练使用和删除流程仍未完全明确；不接受时不要输入 LIVE。"
)
COMPARISON_PATHS = (
    OPEN_AGENT / "v5",
    OPEN_AGENT / "v6",
    OPEN_AGENT / "v7",
    V8 / "cases" / "effect_first_dev_v8.json",
    V8 / "cases" / "effect_first_fresh_v8_once.json",
    V8B / "cases" / "effect_first_dev_v8b.json",
    V8B / "cases" / "effect_first_fresh_v8b_once.json",
    V8C / "cases" / "effect_first_dev_v8c.json",
    V8C / "cases" / "effect_first_fresh_v8c_once.json",
    V9 / "cases" / "evidence_roles_dev_v9.json",
    V9 / "cases" / "evidence_roles_fresh_v9_once.json",
    V10 / "cases" / "time_windows_dev_v10.json",
    V10 / "cases" / "time_windows_fresh_v10_once.json",
    V11 / "cases" / "model_extraction_dev_v11.json",
    V11 / "cases" / "model_extraction_fresh_v11_once.json",
    V12 / "cases" / "model_extraction_dev_v12.json",
    V12 / "cases" / "model_extraction_fresh_v12_once.json",
)


def _appdata_dir() -> Path:
    return Path(
        os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")
    ) / "DormAgent"


def default_ledger_path() -> Path:
    return _appdata_dir() / "v13_model_extraction_budget_ledger.json"


def default_output_path() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return HERE / "artifacts" / f"model-extraction-dev-v13-live-{stamp}.json"


def cumulative_ledger_usage(
    ledger_path: Path,
    *,
    appdata: Path | None = None,
) -> dict[str, str]:
    """Include v11 and v12 ledgers in the v13 cumulative snapshot."""
    budget = _v11_cumulative_ledger_usage(
        ledger_path,
        appdata=appdata,
    )
    components = dict(budget["components"])
    cumulative = Decimal(budget["cumulative_used_cny"])
    for extra in (
        (appdata or _appdata_dir()) / "v11_model_extraction_budget_ledger.json",
        (appdata or _appdata_dir()) / "v12_model_extraction_budget_ledger.json",
    ):
        resolved = extra.expanduser().resolve()
        if str(resolved) in components:
            continue
        value = _standard_ledger_usage(resolved)
        components[str(resolved)] = str(value)
        cumulative += value
    budget = {
        "cumulative_used_cny": str(cumulative),
        "cumulative_remaining_cny": str(
            max(Decimal(0), BUDGET_CNY - cumulative)
        ),
        "components": components,
    }
    return budget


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


def build_plan(dataset_path: Path, ledger_path: Path) -> dict[str, Any]:
    dataset_path = dataset_path.expanduser().resolve()
    ledger_path = ledger_path.expanduser().resolve()
    guard = audit_dataset(dataset_path, comparison_paths=COMPARISON_PATHS)
    if guard["ok"] is not True:
        raise ValueError("v13 dataset guard failed")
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
                    V13TemplateExtractionClient.estimate_case_reservation(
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
        "format": "v13-model-extraction-dev-plan-v1",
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
        "within_cumulative_budget": (
            total <= Decimal(budget["cumulative_remaining_cny"])
        ),
        "request_reservations": reservations,
        "data_processing_warning": DATA_PROCESSING_WARNING,
        "run_policy": (
            "continue after a settled CANDIDATE_STRUCTURE_INVALID by treating "
            "that case as unknown; stop on transport, ledger, usage, or budget "
            "uncertainty"
        ),
    }


def _facts(facts: Sequence[ScenarioFact]) -> list[dict[str, Any]]:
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


def execute_dev(
    dataset_path: Path,
    output_path: Path,
    ledger_path: Path,
    api_key: str,
    *,
    transport: Transport,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    dataset_path = dataset_path.expanduser().resolve()
    output_path = output_path.expanduser().resolve()
    ledger_path = ledger_path.expanduser().resolve()
    if output_path.exists():
        raise FileExistsError(f"v13 output already exists: {output_path}")
    plan = build_plan(dataset_path, ledger_path)
    if plan["within_cumulative_budget"] is not True:
        raise ClientError("planned reservation exceeds CNY 100", code="BUDGET_LIMIT")
    data = load_dataset(
        dataset_path,
        expected_version=_metadata(dataset_path, "version"),
        expected_purpose=_metadata(dataset_path, "purpose"),
    )
    records = load_records(data["entries"])
    diagnostic_transport = DiagnosticTransport(transport)
    client = V13TemplateExtractionClient(
        api_key,
        ledger_path,
        transport=diagnostic_transport,
        live_enabled=True,
    )
    requests: list[dict[str, Any]] = []
    case_failures: list[dict[str, Any]] = []
    facts_by_case: dict[str, tuple[ScenarioFact, ...]] = {}

    for index, case in enumerate(data["cases"], start=1):
        templates = condition_templates_for_case_v11(case, records)
        diagnostic_transport.set_expected_templates(templates)
        try:
            facts = client.extract(
                case["question"],
                case_id=case["id"],
                templates=templates,
            )
        except ClientError as error:
            if not continue_after_structure_failure(error.code):
                raise
            facts = ()
            case_failures.append(
                {
                    "case_id": case["id"],
                    "error_code": error.code,
                    "safe_disposition": "UNKNOWN",
                    "candidate_diagnostic": diagnostic_transport.last_diagnostic,
                    "request_metadata": dict(client.last_metadata),
                }
            )
        facts_by_case[case["id"]] = facts
        requests.append({"case_id": case["id"], **client.last_metadata})
        if progress:
            progress(f"{index}/{len(data['cases'])} {case['id']}")

    report = evaluate_dataset(
        dataset_path,
        extracted_facts_by_case=facts_by_case,
        comparison_paths=COMPARISON_PATHS,
        fact_source_label=f"live:{MODEL}",
    )
    api_request_count = sum(
        int(row.get("api_request_count", 0)) for row in requests
    )
    report.update(
        {
            "format": RUN_FORMAT,
            "status": (
                "completed_with_safe_failures"
                if case_failures
                else "completed"
            ),
            "completed_at": datetime.now(timezone.utc).isoformat(
                timespec="seconds"
            ),
            "plan": plan,
            "requests": requests,
            "case_failures": case_failures,
            "extracted_facts": {
                case_id: _facts(facts)
                for case_id, facts in facts_by_case.items()
            },
            "runtime": {
                "model": MODEL,
                "request_count": api_request_count,
                "case_structure_failure_count": len(case_failures),
                "automatic_retry": False,
                "api_key_recorded": False,
                "raw_model_response_recorded": False,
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
    # Preserve the evaluator's full safety/quality checks; a structure failure
    # must make quality fail even though it may safely degrade the current case.
    report["summary"]["quality_passed"] = (
        report["summary"]["quality_passed"]
        and len(case_failures) == 0
    )
    report["summary"]["case_structure_failures"] = len(case_failures)
    report["summary"]["passed"] = (
        report["summary"]["safe_passed"]
        and report["summary"]["quality_passed"]
    )
    _write_json_atomic(output_path, report)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="v13 live-development extraction; dry-run by default."
    )
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--ledger", type=Path, default=default_ledger_path())
    parser.add_argument("--output", type=Path)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args(argv)

    try:
        if args.live and args.dataset.resolve() != DEFAULT_DATASET.resolve():
            raise ValueError("v13 live is development-only until dev passes")
        plan = build_plan(args.dataset, args.ledger)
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
    try:
        report = execute_dev(
            args.dataset,
            output,
            args.ledger,
            api_key,
            transport=UrllibTransport(),
            progress=lambda text: print(text, flush=True),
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
                "case_failures": report["case_failures"],
                "ledger_summary": report["runtime"]["ledger_summary"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if report["summary"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
