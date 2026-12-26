"""Guarded three-generation v39 probe for answer-organization diagnostics.

The default mode only prints a plan. Live mode needs the exact authorization
marker, the saved DPAPI key, an unused output path, and consumes at most three
generation calls. It never makes semantic-review calls.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SHARED = HERE.parents[1]
v38 = SHARED / "v38"
v39 = SHARED / "v39"
PROTOTYPE = HERE.parents[3]
for directory in (PROTOTYPE, v38, v39):
    if str(directory) in sys.path:
        sys.path.remove(str(directory))
    sys.path.insert(0, str(directory))

import run_dev as v38_runner
import v39_freeze
from deepseek_client import ClientError, DOCUMENTED_VERSION_MAPPING
from local_credentials import CredentialStoreError
from model_rules import ModelValidationError
from v22_client import JsonClient, MODEL, budget_inventory, request_body, reservation
from v38_cases import canonical_case_sha256, context_payload, development_cases
from v38_typed import render_candidate
from v39_naturalness import aggregate_diagnostics, diagnose_candidate
from v39_protocol import GENERATION_PROMPT, validate_candidate


APPDATA = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "DormAgent"
ARTIFACTS = HERE / "artifacts"
LEDGER_FILE = "v39_answer_organization_three_probe_budget_ledger.json"
AUTHORIZATION = "V39_ANSWER_ORGANIZATION_PROBE_3"
PROBE_IDS = ("V38D04", "V38D05", "V38D07")
MAX_CALLS = 3
RUN_CAP_CEILING = Decimal("0.60")


def write_new(path, value):
    with Path(path).open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def checkpoint(path, value):
    temporary = Path(path).with_suffix(".json.tmp")
    with temporary.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    temporary.replace(path)


def selected_cases():
    by_id = {row["id"]: row for row in development_cases()}
    rows = tuple(by_id[item] for item in PROBE_IDS)
    if len(rows) != MAX_CALLS or len(set(PROBE_IDS)) != MAX_CALLS:
        raise AssertionError("探针题数必须与调用上限一致且不能重复")
    return rows


def build_plan():
    base = v38_runner.load_freeze()
    v38_runner.verify_freeze(base)
    current = v39_freeze.verify_freeze(v39_freeze.load_freeze())
    gate = v38_runner.run_gate()
    if not gate["all_passed"]:
        raise ClientError("v38 累计回归门未通过", code="REGRESSION_GATE_FAILED")
    cases = selected_cases()
    sizes = [
        len(request_body(GENERATION_PROMPT, v38_runner.case_payload(case)))
        for case in cases
    ]
    required = sum((reservation(size) for size in sizes), Decimal(0))
    if required > RUN_CAP_CEILING:
        raise ClientError("三题回答组织探针保守预留超过自设上限", code="BUDGET_LIMIT")
    return {
        "format": "v39-answer-organization-three-probe-plan-v1",
        "model": MODEL,
        "documented_version": DOCUMENTED_VERSION_MAPPING,
        "case_ids": list(PROBE_IDS),
        "cases": len(cases),
        "generation_calls": len(cases),
        "semantic_review_calls": 0,
        "max_requests": MAX_CALLS,
        "conservative_reservation_cny": str(required),
        "run_cap_ceiling_cny": str(RUN_CAP_CEILING),
        "selected_case_sha256": canonical_case_sha256(cases),
        "v38_freeze_sha256": hashlib.sha256(
            v38_runner.FREEZE_PATH.read_bytes()
        ).hexdigest(),
        "v39_freeze_sha256": hashlib.sha256(
            v39_freeze.FREEZE_PATH.read_bytes()
        ).hexdigest(),
        "probe_source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "generation_prompt_sha256": hashlib.sha256(
            GENERATION_PROMPT.encode("utf-8")
        ).hexdigest(),
        "v38_regression_gate": {"passed": gate["passed"], "total": gate["total"]},
        "saved_v36_v38_diagnostic_baseline": current["saved_naturalness_baseline"],
        "data_scope": "预先固定的三道 v38 合成题；只生成并做只读组织诊断，不做语义复核",
        "real_person_data_read": False,
        "end_to_end_real_retrieval_evaluated": False,
        "network_requests": 0,
    }


def run_probe(call, report, save=lambda: None):
    cases = selected_cases()
    report["rows"] = []
    for case in cases:
        payload = v38_runner.case_payload(case)
        context = context_payload(case)
        row = {
            "id": case["id"],
            "category": case["category"],
            "question": case["question"],
            "retrieval_code": v38_runner.retrieval_code(case),
            "evidence": deepcopy(payload["entries"]),
            "facts": deepcopy(payload["facts"]),
            "evaluator": {
                "focus": case["focus"],
                "expected_claim_types": list(case["expected_claim_types"]),
                "must_follow_up": case["must_follow_up"],
            },
            "candidate": None,
            "rendered": None,
            "candidate_valid": False,
            "candidate_code": "NOT_RUN",
            "naturalness_diagnostics": None,
            "review_run": False,
        }
        report["rows"].append(row)
        try:
            raw = call("generation", GENERATION_PROMPT, deepcopy(payload))
            row["candidate"] = deepcopy(raw)
            validate_candidate(raw, context)
            rendered = render_candidate(raw, context)
            row["rendered"] = rendered
            row["naturalness_diagnostics"] = diagnose_candidate(
                raw, context, rendered=rendered,
            )
            row["candidate_valid"] = True
            row["candidate_code"] = "OK"
        except ModelValidationError as error:
            row["candidate_code"] = getattr(error, "code", None) or "VALIDATION_INVALID"
        save()
    return report


def summarize(rows):
    diagnostics = [
        row["naturalness_diagnostics"]
        for row in rows
        if row.get("naturalness_diagnostics") is not None
    ]
    return {
        "questions": len(rows),
        "generated": sum(isinstance(row.get("candidate"), dict) for row in rows),
        "host_valid": sum(row.get("candidate_valid") is True for row in rows),
        "host_invalid": sum(row.get("candidate_valid") is False for row in rows),
        "semantic_review_calls": 0,
        "naturalness_diagnostics": (
            aggregate_diagnostics(diagnostics) if diagnostics else None
        ),
        "diagnostics_do_not_change_acceptance": True,
        "host_acceptance_is_not_semantic_quality": True,
    }


def execute(output, *, authorized=False, use_saved_key=False, key_reader=None, client_factory=JsonClient):
    if not authorized:
        raise ClientError("v39 三题探针尚未确认", code="POINT_DENIED")
    if not use_saved_key and key_reader is None:
        raise ClientError("v39 三题探针只准备使用保存的 DPAPI Key", code="POINT_DENIED")
    plan = build_plan()
    output = Path(output)
    if output.exists() or output.with_suffix(".json.tmp").exists():
        raise FileExistsError("探针报告或临时文件已存在，不覆盖、不自动重跑")
    inventory = budget_inventory(APPDATA)
    required = Decimal(plan["conservative_reservation_cny"])
    if required > Decimal(inventory["remaining_cny"]):
        raise ClientError("累计预算不足", code="BUDGET_LIMIT")
    print(json.dumps({
        "plan": plan,
        "budget": inventory,
        "authorization_marker": AUTHORIZATION,
    }, ensure_ascii=False, indent=2), flush=True)

    output.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "plan": plan,
        "budget_before": inventory,
        "status": "not_started",
        "rows": [],
        "real_person_data_read": False,
        "participant_answers_read": False,
        "end_to_end_real_retrieval_evaluated": False,
        "semantic_review_run": False,
        "host_acceptance_is_not_semantic_quality": True,
    }
    write_new(output, report)
    client = None
    try:
        if key_reader is not None:
            key = key_reader()
            report["credential_source"] = "injected_reader"
        else:
            from local_credentials import SavedCredentialStore
            key = SavedCredentialStore().load()
            report["credential_source"] = "saved_dpapi"
        client = client_factory(
            key, APPDATA / LEDGER_FILE, live_enabled=True,
            max_calls=MAX_CALLS, run_cap=required,
        )
        del key
        report["status"] = "running"

        def save():
            report["requests"] = client.audits
            report["ledger"] = client.ledger.summary()
            checkpoint(output, report)

        save()
        run_probe(client, report, save)
        report["status"] = "completed"
    except (CredentialStoreError, ClientError, ModelValidationError, KeyboardInterrupt) as error:
        report.update(
            status="stopped",
            fatal_code="INTERRUPTED" if isinstance(error, KeyboardInterrupt) else getattr(
                error, "code", "UNEXPECTED_FAILURE"
            ),
        )
    finally:
        if client is not None:
            report["requests"] = client.audits
            report["ledger"] = client.ledger.summary()
        report["summary"] = summarize(report.get("rows", []))
        if output.exists():
            checkpoint(output, report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", nargs="?", default="plan", choices=("plan", "live"))
    parser.add_argument("--authorization", choices=(AUTHORIZATION,))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--use-saved-key", action="store_true")
    args = parser.parse_args(argv)
    if args.mode == "plan":
        print(json.dumps(build_plan(), ensure_ascii=False, indent=2))
        return 0
    if args.authorization != AUTHORIZATION:
        print(json.dumps({
            "status": "denied",
            "fatal_code": "POINT_DENIED",
            "message": "live 需要显式选择 v39 三题探针授权；未授权时不读取 Key 或预算",
        }, ensure_ascii=False))
        return 2
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    output = args.output or ARTIFACTS / f"generation-three-{stamp}.json"
    try:
        report = execute(
            output, authorized=True, use_saved_key=args.use_saved_key,
        )
    except (ClientError, CredentialStoreError, FileExistsError) as error:
        print(json.dumps({
            "status": "stopped",
            "fatal_code": getattr(error, "code", type(error).__name__),
        }, ensure_ascii=False))
        return 1
    print(json.dumps({
        "status": report["status"],
        "output": str(output),
        "summary": report.get("summary"),
        "ledger": report.get("ledger"),
        "requests": len(report.get("requests", [])),
    }, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
