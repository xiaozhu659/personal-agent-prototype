"""Six-generation v37 probe with no semantic-review API calls.

Uses the already-frozen v37 cases and validator. This probe is a diagnostic,
not a replacement for the twelve-case v37 development run.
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
V37 = SHARED / "v37"
PROTOTYPE = HERE.parents[3]
PROJECT = PROTOTYPE.parent
if str(V37) not in sys.path:
    sys.path.insert(0, str(V37))

import run_dev as v37_runner
from deepseek_client import ClientError, DOCUMENTED_VERSION_MAPPING
from local_credentials import CredentialStoreError
from model_rules import ModelValidationError
from v22_client import JsonClient, MODEL, budget_inventory, request_body, reservation
from v37_cases import canonical_case_sha256, context_payload, development_cases
from v37_protocol import GENERATION_PROMPT, validate_candidate
from v37_typed import render_candidate


APPDATA = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "DormAgent"
ARTIFACTS = HERE / "artifacts"
LEDGER_FILE = "v37_generation_six_probe_budget_ledger.json"
AUTHORIZATION = "V37_TARGETED_GENERATION_PROBE_6"
PROBE_IDS = (
    "V37D01", "V37D04", "V37D05", "V37D07", "V37D11", "V37D12",
)
MAX_CALLS = 6
RUN_CAP_CEILING = Decimal("1.20")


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
    if len(rows) != MAX_CALLS:
        raise AssertionError("探针题数必须与调用上限一致")
    return rows


def build_plan():
    record = v37_runner.load_freeze()
    v37_runner.verify_freeze(record)
    gate = v37_runner.run_gate()
    if not gate["all_passed"]:
        raise ClientError("v37 累计回归门未通过", code="REGRESSION_GATE_FAILED")
    cases = selected_cases()
    sizes = [
        len(request_body(GENERATION_PROMPT, v37_runner.case_payload(case)))
        for case in cases
    ]
    required = sum((reservation(size) for size in sizes), Decimal(0))
    if required > RUN_CAP_CEILING:
        raise ClientError("六题生成探针保守预留超过自设上限", code="BUDGET_LIMIT")
    return {
        "format": "v37-targeted-generation-six-probe-plan-v1",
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
        "v37_freeze_sha256": hashlib.sha256(v37_runner.FREEZE_PATH.read_bytes()).hexdigest(),
        "probe_source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "generation_prompt_sha256": hashlib.sha256(GENERATION_PROMPT.encode("utf-8")).hexdigest(),
        "v37_regression_gate": {"passed": gate["passed"], "total": gate["total"]},
        "data_scope": "预先固定的六道 v37 合成题；只生成，不做语义复核",
        "real_person_data_read": False,
        "end_to_end_real_retrieval_evaluated": False,
        "network_requests": 0,
    }


def run_probe(call, report, save=lambda: None):
    cases = selected_cases()
    report["rows"] = []
    for case in cases:
        payload = v37_runner.case_payload(case)
        context = context_payload(case)
        row = {
            "id": case["id"],
            "category": case["category"],
            "question": case["question"],
            "retrieval_code": v37_runner.retrieval_code(case),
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
            "review_run": False,
        }
        report["rows"].append(row)
        try:
            raw = call("generation", GENERATION_PROMPT, deepcopy(payload))
            row["candidate"] = deepcopy(raw)
            validate_candidate(raw, context)
            row["rendered"] = render_candidate(raw, context)
            row["candidate_valid"] = True
            row["candidate_code"] = "OK"
        except ModelValidationError as error:
            row["candidate_code"] = getattr(error, "code", None) or "VALIDATION_INVALID"
        save()
    return report


def summarize(rows):
    return {
        "questions": len(rows),
        "generated": sum(isinstance(row.get("candidate"), dict) for row in rows),
        "host_valid": sum(row.get("candidate_valid") is True for row in rows),
        "host_invalid": sum(row.get("candidate_valid") is False for row in rows),
        "semantic_review_calls": 0,
        "host_acceptance_is_not_semantic_quality": True,
    }


def execute(output, *, authorized=False, use_saved_key=False, key_reader=None, client_factory=JsonClient):
    if not authorized:
        raise ClientError("六题生成探针尚未确认", code="POINT_DENIED")
    if not use_saved_key and key_reader is None:
        raise ClientError("六题生成探针只准备使用保存的 DPAPI Key", code="POINT_DENIED")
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
        "authorization": "负责人已要求继续，并允许测试时减少 API 使用",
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
            "message": "live 需要显式选择六题生成探针授权；未授权时不读取 Key 或预算",
        }, ensure_ascii=False))
        return 2
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    output = args.output or ARTIFACTS / f"generation-six-{stamp}.json"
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

