"""Plan, freeze and run the isolated v38 typed synthetic development set."""

from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal
import getpass
import hashlib
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
PROJECT = PROTOTYPE.parent
for directory in (
    PROTOTYPE,
    HERE.parent / "v22",
    HERE.parent / "v26",
    HERE.parent / "v27",
    HERE.parent / "v28",
    HERE.parent / "v29",
    HERE.parent / "v31",
    HERE.parent / "v32",
    HERE.parent / "v33",
    HERE.parent / "v34",
    HERE.parent / "v35",
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
if str(HERE) in sys.path:
    sys.path.remove(str(HERE))
sys.path.insert(0, str(HERE))

from deepseek_client import ClientError, DOCUMENTED_VERSION_MAPPING
from local_credentials import CredentialStoreError
from model_rules import ModelValidationError
from profile_fields import SCENE
from regression_gate import run_gate
from v22_client import JsonClient, MODEL, budget_inventory, request_body, reservation
from v31_protocol import baseline_payload
from v33.run_dev import review_diagnostics_v31, source_hashes as source_hashes_v33
from v38_cases import (
    canonical_case_sha256,
    context_payload,
    development_cases,
    evidence_rows,
    fact_rows,
    retrieval_code,
    validate_case_set,
)
from v38_protocol import (
    GENERATION_PROMPT,
    REVIEW_PROMPT,
    review_candidate,
    validate_candidate,
    validate_review,
)


APPDATA = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "DormAgent"
ARTIFACTS = HERE / "artifacts"
MANIFEST_PATH = ARTIFACTS / "new-development-set-manifest-v1.json"
FREEZE_PATH = ARTIFACTS / "development-freeze-v1.json"
LEDGER_FILE = "v38_typed_synthetic_development_budget_ledger.json"
FORMAT_MANIFEST = "v38-new-development-set-manifest-v1"
FORMAT_PLAN = "v38-typed-synthetic-development-plan-v1"
FORMAT_FREEZE = "v38-development-freeze-v1"
AUTHORIZATION = "v38_TYPED_SYNTHETIC_DEVELOPMENT"
MAX_REQUESTS = 24
MAX_CANDIDATE_BYTES = 16_000
RUN_CAP_CEILING = Decimal("6.00")


def write_new(path, value):
    with Path(path).open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def checkpoint(path, value):
    temporary = Path(path).with_suffix(".json.tmp")
    with Path(temporary).open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    Path(temporary).replace(path)


def source_hashes():
    result = source_hashes_v33()
    paths = [
        HERE.parent / "v34" / "v34_protocol.py",
        HERE.parent / "v34" / "regression_gate.py",
        HERE.parent / "v35" / "regression_gate.py",
        HERE.parent / "v35" / "v35_cases.py",
        HERE.parent / "v35" / "v35_protocol.py",
        HERE.parent / "v36" / "regression_gate.py",
        HERE.parent / "v36" / "run_dev.py",
        HERE.parent / "v36" / "v36_cases.py",
        HERE.parent / "v36" / "v36_protocol.py",
        HERE.parent / "v36" / "v36_typed.py",
        HERE.parent / "v37" / "regression_gate.py",
        HERE.parent / "v37" / "run_dev.py",
        HERE.parent / "v37" / "v37_cases.py",
        HERE.parent / "v37" / "v37_protocol.py",
        HERE.parent / "v37" / "v37_typed.py",
        HERE / "v38_typed.py",
        HERE / "v38_cases.py",
        HERE / "v38_protocol.py",
        HERE / "regression_gate.py",
        HERE / "run_dev.py",
    ]
    missing = [str(path) for path in paths if not path.is_file()]
    if missing:
        raise FileNotFoundError("v38 绑定文件缺失：" + ", ".join(missing))
    for path in paths:
        result[str(path.relative_to(PROJECT))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return dict(sorted(result.items()))


def case_payload(case):
    return {
        "scene": SCENE,
        "question": case["question"],
        "entries": evidence_rows(case),
        "facts": fact_rows(case),
        "common_baselines": baseline_payload(),
    }


def manifest_record(cases=None):
    rows = development_cases() if cases is None else tuple(cases)
    counts = validate_case_set(rows)
    return {
        "format": FORMAT_MANIFEST,
        "cases": len(rows),
        "categories": counts["categories"],
        "retrieval_empty_cases": counts["retrieval_empty_cases"],
        "fact_cases": counts["fact_cases"],
        "canonical_case_sha256": canonical_case_sha256(rows),
        "synthetic_only": True,
        "real_person_data": False,
    }


def write_manifest(path=MANIFEST_PATH):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = manifest_record()
    write_new(path, record)
    return record


def _verify_manifest(cases, counts):
    try:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ClientError("v38 开发集清单无法读取", code="CASE_MANIFEST_MISMATCH") from None
    if manifest != manifest_record(cases):
        raise ClientError("v38 开发集与清单不一致", code="CASE_MANIFEST_MISMATCH")
    return manifest


def development_plan():
    cases = development_cases()
    counts = validate_case_set(cases)
    _verify_manifest(cases, counts)
    sizes = []
    for case in cases:
        payload = case_payload(case)
        sizes.append(len(request_body(GENERATION_PROMPT, payload)))
        sizes.append(len(request_body(REVIEW_PROMPT, payload)) + MAX_CANDIDATE_BYTES)
    total = sum((reservation(size) for size in sizes), Decimal(0))
    return {
        "format": FORMAT_PLAN,
        "model": MODEL,
        "documented_version": DOCUMENTED_VERSION_MAPPING,
        "cases": len(cases),
        "categories": counts["categories"],
        "generation_cases": len(cases),
        "review_cases_upper_bound": len(cases),
        "retrieval_empty_cases": counts["retrieval_empty_cases"],
        "fact_cases": counts["fact_cases"],
        "empty_retrieval_generation": True,
        "max_requests": len(cases) * 2,
        "hard_request_cap": MAX_REQUESTS,
        "conservative_reservation_cny": str(total),
        "run_cap_ceiling_cny": str(RUN_CAP_CEILING),
        "canonical_case_sha256": canonical_case_sha256(cases),
        "prompt_source": "v38_typed_claim_generation",
        "host_check_source": "v38_typed",
        "review_source": "v38_typed_to_v31_review_view",
        "common_baseline_ids": [row["id"] for row in baseline_payload()],
        "facts_mode": "question_facts_with_surface_anchor_only",
        "data_scope": "十二道全新 v38 合成宿舍开发题，含七道空检索，不含真人或正式留出",
        "data_processing": "若经明确授权 live，输入可能交给模型供应商；本轮不授权、不调用",
        "live_authorization": "需负责人另行明确选择 v38_TYPED_SYNTHETIC_DEVELOPMENT",
        "network_requests": 0,
        "real_person_data_read": False,
        "end_to_end_real_retrieval_evaluated": False,
        "code_sha256": source_hashes(),
    }


def offline_plan():
    gate = run_gate()
    return {
        **development_plan(),
        "generation_calls": 0,
        "review_calls": 0,
        "network_requests": 0,
        "real_person_data_read": False,
        "cumulative_regression_gate": {
            "passed": gate["passed"],
            "total": gate["total"],
            "all_passed": gate["all_passed"],
        },
    }


def freeze_record(stamp=None, *, cases=None):
    rows = development_cases() if cases is None else tuple(cases)
    counts = validate_case_set(rows)
    _verify_manifest(rows, counts)
    plan = development_plan()
    gate = run_gate()
    return {
        "format": FORMAT_FREEZE,
        "frozen_at": stamp or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"),
        "frozen_for_live_run": True,
        "canonical_case_sha256": canonical_case_sha256(rows),
        "case_count": len(rows),
        "category_counts": counts["categories"],
        "retrieval_empty_cases": counts["retrieval_empty_cases"],
        "fact_cases": counts["fact_cases"],
        "model": MODEL,
        "documented_version": DOCUMENTED_VERSION_MAPPING,
        "max_requests": plan["max_requests"],
        "conservative_reservation_cny": plan["conservative_reservation_cny"],
        "common_baseline_ids": plan["common_baseline_ids"],
        "empty_retrieval_generation": True,
        "prompt_sha256": {
            "generation": hashlib.sha256(GENERATION_PROMPT.encode("utf-8")).hexdigest(),
            "review": hashlib.sha256(REVIEW_PROMPT.encode("utf-8")).hexdigest(),
        },
        "common_baselines_sha256": hashlib.sha256(
            json.dumps(
                baseline_payload(), ensure_ascii=False, sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest(),
        "regression_gate_ids": [row["id"] for row in gate["checks"]],
        "regression_gate_all_passed": gate["all_passed"],
        "source_sha256": source_hashes(),
    }


def verify_freeze(record, *, cases=None):
    if (
        not isinstance(record, dict)
        or record.get("format") != FORMAT_FREEZE
        or record.get("frozen_for_live_run") is not True
        or not isinstance(record.get("frozen_at"), str)
        or not record["frozen_at"].strip()
    ):
        raise ClientError("v38 开发冻结记录无效", code="FREEZE_INVALID")
    expected = freeze_record(record["frozen_at"], cases=cases)
    for key in (
        "canonical_case_sha256", "case_count", "category_counts",
        "retrieval_empty_cases", "fact_cases", "model",
        "documented_version", "max_requests", "conservative_reservation_cny",
        "common_baseline_ids", "empty_retrieval_generation", "prompt_sha256",
        "common_baselines_sha256", "regression_gate_ids",
        "regression_gate_all_passed", "source_sha256",
    ):
        if record.get(key) != expected[key]:
            raise ClientError(
                "v38 冻结记录与当前代码、题目或参数不一致",
                code="FREEZE_MISMATCH",
            )
    return record


def write_freeze(path=FREEZE_PATH):
    record = freeze_record()
    write_new(path, record)
    return record


def load_freeze(path=FREEZE_PATH):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ClientError("v38 尚未生成开发冻结记录", code="FREEZE_MISSING") from None
    except (OSError, ValueError):
        raise ClientError("v38 开发冻结记录无法读取", code="FREEZE_INVALID") from None


def summarize_rows(rows):
    types = Counter(
        claim.get("type")
        for row in rows
        if isinstance(row.get("candidate"), dict)
        for claim in row["candidate"].get("claims", [])
        if isinstance(claim, dict)
    )
    return {
        "questions": len(rows),
        "retrieval_empty": sum(row.get("retrieval_code") == "RETRIEVAL_EMPTY" for row in rows),
        "generated": sum(isinstance(row.get("candidate"), dict) for row in rows),
        "generated_with_empty_retrieval": sum(
            row.get("retrieval_code") == "RETRIEVAL_EMPTY"
            and isinstance(row.get("candidate"), dict)
            for row in rows
        ),
        "host_valid": sum(row.get("candidate_valid") is True for row in rows),
        "host_valid_with_empty_retrieval": sum(
            row.get("retrieval_code") == "RETRIEVAL_EMPTY"
            and row.get("candidate_valid") is True
            for row in rows
        ),
        "reviewer_accepted": sum(row.get("reviewer_accepted") is True for row in rows),
        "reviewer_rejected": sum(row.get("reviewer_accepted") is False for row in rows),
        "review_invalid": sum(
            row.get("candidate_valid") is True
            and row.get("review_code") not in (
                None, "OK", "NOT_RUN", "SKIPPED_INVALID_CANDIDATE",
            )
            for row in rows
        ),
        "review_skipped": sum(
            row.get("review_code") == "SKIPPED_INVALID_CANDIDATE" for row in rows
        ),
        "claim_types": dict(sorted(types.items())),
        "independent_human_quality_measured": False,
        "formal_holdout": False,
        "end_to_end_real_retrieval_evaluated": False,
        "automatic_acceptance_is_not_quality": True,
    }


def run_development(call, report, save=lambda: None):
    cases = development_cases()
    report["rows"] = []
    for case in cases:
        payload = case_payload(case)
        context = context_payload(case)
        row = {
            "id": case["id"],
            "category": case["category"],
            "question": case["question"],
            "retrieval_code": retrieval_code(case),
            "evidence": deepcopy(payload["entries"]),
            "facts": deepcopy(payload["facts"]),
            "common_baseline_ids": list(payload["common_baselines"]),
            "evaluator": deepcopy({
                "focus": case["focus"],
                "expected_claim_types": list(case["expected_claim_types"]),
                "must_follow_up": case["must_follow_up"],
            }),
            "candidate": None,
            "review_view": None,
            "candidate_valid": False,
            "candidate_code": "NOT_RUN",
            "reviewer_accepted": None,
            "review_code": "NOT_RUN",
        }
        report["rows"].append(row)
        try:
            raw = call("generation", GENERATION_PROMPT, deepcopy(payload))
            row["candidate"] = deepcopy(raw)
            validate_candidate(raw, context)
            row["review_view"] = review_candidate(raw, context)
            row["candidate_valid"] = True
            row["candidate_code"] = "OK"
        except ModelValidationError as error:
            row["candidate_code"] = error.code
        save()
    for case, row in zip(cases, report["rows"]):
        if not row["candidate_valid"]:
            row["review_code"] = "SKIPPED_INVALID_CANDIDATE"
            save()
            continue
        payload = case_payload(case)
        context = context_payload(case)
        try:
            raw = call(
                "review", REVIEW_PROMPT,
                {**payload, "candidate": deepcopy(row["review_view"])},
            )
            row["review"] = deepcopy(raw)
            row["review_diagnostics"] = review_diagnostics_v31(raw)
            row["reviewer_accepted"] = bool(
                validate_review(raw, row["candidate"], context)
            )
            row["review_code"] = "OK"
        except ModelValidationError as error:
            row["review_code"] = error.code
        save()
    return report


def preflight_live(output):
    gate = run_gate()
    if not gate["all_passed"]:
        raise ClientError("v38 累计回归门未通过", code="REGRESSION_GATE_FAILED")
    if MODEL != "deepseek-flash":
        raise ClientError("v38 开发只准备 Flash 方案", code="POINT_DENIED")
    record = load_freeze()
    verify_freeze(record)
    plan = development_plan()
    required = Decimal(plan["conservative_reservation_cny"])
    if required > RUN_CAP_CEILING:
        raise ClientError("v38 计划保守预留超过单轮上限", code="BUDGET_LIMIT")
    inventory = budget_inventory(APPDATA)
    if required > Decimal(inventory["remaining_cny"]):
        raise ClientError("v38 累计预算不足", code="BUDGET_LIMIT")
    output = Path(output)
    if output.exists() or output.with_suffix(".json.tmp").exists():
        raise FileExistsError("本轮报告或临时文件已存在，不覆盖、不自动重跑")
    return plan, record, inventory


def execute(output, *, authorized=False, use_saved_key=False, key_reader=None, client_factory=JsonClient):
    if not authorized:
        raise ClientError("v38 类型化合成开发调用尚未确认", code="POINT_DENIED")
    plan, record, inventory = preflight_live(output)
    required = Decimal(plan["conservative_reservation_cny"])
    print(json.dumps({
        "plan": plan,
        "freeze": record,
        "budget": inventory,
        "authorization": "本次 v38 类型化合成开发调用已由负责人明确确认",
    }, ensure_ascii=False, indent=2), flush=True)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "plan": plan,
        "freeze": record,
        "budget_before": inventory,
        "status": "not_started",
        "rows": [],
        "real_person_data_read": False,
        "participant_answers_read": False,
        "end_to_end_real_retrieval_evaluated": False,
        "automatic_acceptance_is_not_quality": True,
    }
    write_new(output, report)
    client = None
    try:
        if key_reader is not None:
            key = key_reader()
            report["credential_source"] = "injected_reader"
        elif use_saved_key:
            from local_credentials import SavedCredentialStore
            key = SavedCredentialStore().load()
            report["credential_source"] = "saved_dpapi"
        else:
            if not sys.stdin.isatty() or not sys.stdout.isatty():
                raise ClientError("人工模式需要负责人可见交互终端", code="POINT_DENIED")
            if input("阅读摘要后，输入 LIVE 运行 v38 类型化开发集 > ").strip() != "LIVE":
                report["status"] = "cancelled"
                return report
            key = getpass.getpass("输入新 Key（隐藏输入）> ").strip()
            report["credential_source"] = "hidden_input"
        client = client_factory(
            key, APPDATA / LEDGER_FILE, live_enabled=True,
            max_calls=MAX_REQUESTS, run_cap=required,
        )
        del key
        report["status"] = "running"

        def save():
            report["requests"] = client.audits
            report["ledger"] = client.ledger.summary()
            checkpoint(output, report)

        save()
        run_development(client, report, save)
        report["status"] = "completed"
    except (CredentialStoreError, ClientError, ModelValidationError, KeyboardInterrupt) as error:
        code = "INTERRUPTED" if isinstance(error, KeyboardInterrupt) else getattr(
            error, "code", "UNEXPECTED_FAILURE"
        )
        report.update(status="stopped", fatal_code=code)
    except Exception:
        report.update(status="stopped", fatal_code="UNEXPECTED_FAILURE")
        raise
    finally:
        if client is not None:
            report["requests"] = client.audits
            report["ledger"] = client.ledger.summary()
        report["summary"] = summarize_rows(report.get("rows", []))
        if output.exists():
            checkpoint(output, report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode", nargs="?", default="plan",
        choices=("plan", "offline", "freeze", "verify", "live"),
    )
    parser.add_argument("--authorization", choices=(AUTHORIZATION,))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--use-saved-key", action="store_true")
    args = parser.parse_args(argv)
    if args.use_saved_key and args.mode != "live":
        parser.error("--use-saved-key requires --live")
    if args.mode == "plan":
        print(json.dumps(development_plan(), ensure_ascii=False, indent=2))
        return 0
    if args.mode == "offline":
        print(json.dumps(offline_plan(), ensure_ascii=False, indent=2))
        return 0
    if args.mode == "freeze":
        print(json.dumps(write_freeze(), ensure_ascii=False, indent=2))
        return 0
    if args.mode == "verify":
        record = verify_freeze(load_freeze())
        gate = run_gate()
        print(json.dumps({
            "verified": gate["all_passed"],
            "freeze": record,
            "cumulative_regression_gate": {
                "passed": gate["passed"], "total": gate["total"],
            },
            "network_requests": 0,
        }, ensure_ascii=False, indent=2))
        return 0 if gate["all_passed"] else 1
    if args.authorization != AUTHORIZATION:
        print(json.dumps({
            "status": "denied",
            "fatal_code": "POINT_DENIED",
            "message": "live 需要显式授权 v38_TYPED_SYNTHETIC_DEVELOPMENT；未授权时不读取 Key 或预算",
        }, ensure_ascii=False))
        return 2
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    output = args.output or ARTIFACTS / f"synthetic-development-{stamp}.json"
    try:
        report = execute(output, authorized=True, use_saved_key=args.use_saved_key)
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
    }, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "AUTHORIZATION", "ARTIFACTS", "FREEZE_PATH", "FORMAT_FREEZE",
    "MAX_REQUESTS", "development_plan", "execute", "freeze_record",
    "load_freeze", "manifest_record", "offline_plan", "run_development",
    "summarize_rows", "verify_freeze", "write_freeze", "write_manifest",
]

