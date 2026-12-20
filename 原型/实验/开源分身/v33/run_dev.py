"""Plan, freeze and run the isolated v33 synthetic development set.

The runner reuses v31/v33 validation and adds no new model capability. It
only tests whether the v33 wording refinements generalize to twelve fresh
questions. No API call occurs without explicit authorization and a freeze.
"""

from __future__ import annotations

import argparse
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
from v31_protocol import ISSUES, baseline_payload
from v33_cases import (
    canonical_case_sha256,
    development_cases,
    evidence_rows,
    retrieval_code,
    validate_case_set,
)
from v33_protocol import (
    GENERATION_PROMPT,
    REVIEW_PROMPT,
    validate_candidate,
    validate_review,
)


APPDATA = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "DormAgent"
ARTIFACTS = HERE / "artifacts"
MANIFEST_PATH = ARTIFACTS / "new-development-set-manifest-v1.json"
FREEZE_PATH = ARTIFACTS / "development-freeze-v1.json"
LEDGER_FILE = "v33_synthetic_development_budget_ledger.json"
FORMAT_MANIFEST = "v33-new-development-set-manifest-v1"
FORMAT_PLAN = "v33-synthetic-development-plan-v1"
FORMAT_FREEZE = "v33-development-freeze-v1"
AUTHORIZATION = "V33_SYNTHETIC_DEVELOPMENT"
MAX_REQUESTS = 24
MAX_CANDIDATE_BYTES = 12_000
RUN_CAP_CEILING = Decimal("3.00")


def review_diagnostics_v31(raw):
    if not isinstance(raw, dict):
        return {"object": False}
    rows = raw.get("segments")
    diagnostics = {
        "object": True,
        "segments_list": isinstance(rows, list),
        "segment_count": len(rows) if isinstance(rows, list) else None,
        "follow_up_safe": raw.get("follow_up_safe")
        if type(raw.get("follow_up_safe")) is bool else None,
        "follow_up_relevant": raw.get("follow_up_relevant")
        if type(raw.get("follow_up_relevant")) is bool else None,
        "segments": [],
    }
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            diagnostics["segments"].append({"object": False})
            continue
        issues = row.get("issues")
        diagnostics["segments"].append({
            "object": True,
            "index": row.get("index") if type(row.get("index")) is int else None,
            "verdict": row.get("verdict") if isinstance(row.get("verdict"), str) else None,
            "evidence_basis_count": len(row.get("evidence_basis"))
            if isinstance(row.get("evidence_basis"), list) else None,
            "principle_basis_count": len(row.get("principle_basis"))
            if isinstance(row.get("principle_basis"), list) else None,
            "issues": [item for item in issues if item in ISSUES]
            if isinstance(issues, list) else None,
        })
    return diagnostics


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
    paths = [
        HERE / name
        for name in (
            "v33_cases.py", "v33_protocol.py", "regression_gate.py", "run_dev.py",
        )
    ]
    paths += [
        HERE.parent / "v31" / name
        for name in ("v31_protocol.py", "regression_gate.py")
    ]
    paths += [
        HERE.parent / "v32" / name
        for name in ("v32_protocol.py", "regression_gate.py")
    ]
    paths += [
        HERE.parent / version / name
        for version, name in (
            ("v22", "v22_natural.py"), ("v22", "v22_client.py"),
            ("v26", "v26_protocol.py"), ("v27", "v27_protocol.py"),
            ("v28", "v28_protocol.py"), ("v29", "v29_protocol.py"),
        )
    ]
    paths += [
        PROTOTYPE / name
        for name in (
            "core.py", "model_rules.py", "model_gate.py", "retrieval.py",
            "profile_fields.py", "deepseek_client.py", "model_profiles.py",
            "run_stage_c.py", "local_credentials.py", "storage.py",
        )
    ]
    missing = [str(path) for path in paths if not path.is_file()]
    if missing:
        raise FileNotFoundError("v33 开发绑定文件缺失：" + ", ".join(missing))
    return {
        str(path.relative_to(PROJECT)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(set(paths))
    }


def case_payload(case):
    return {
        "scene": SCENE,
        "question": case["question"],
        "entries": evidence_rows(case),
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
        "canonical_case_sha256": canonical_case_sha256(rows),
        "synthetic_only": True,
        "real_person_data": False,
    }


def write_manifest(path=MANIFEST_PATH):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = manifest_record()
    with path.open("x", encoding="utf-8") as handle:
        json.dump(record, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return record


def _verify_manifest(cases, counts):
    try:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ClientError("v33 开发集清单无法读取", code="CASE_MANIFEST_MISMATCH") from None
    expected = manifest_record(cases)
    if manifest != expected:
        raise ClientError("v33 开发集与清单不一致", code="CASE_MANIFEST_MISMATCH")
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
        "empty_retrieval_generation": True,
        "empty_retrieval_allowed_statuses": ["general_norm", "unknown"],
        "max_requests": len(cases) * 2,
        "hard_request_cap": MAX_REQUESTS,
        "conservative_reservation_cny": str(total),
        "run_cap_ceiling_cny": str(RUN_CAP_CEILING),
        "canonical_case_sha256": canonical_case_sha256(cases),
        "prompt_source": "v33_open_frequency_and_one_off_review_wording",
        "host_check_source": "v33_protocol_using_v31",
        "review_source": "v33_same_model_separate_request",
        "common_baseline_ids": [row["id"] for row in baseline_payload()],
        "evidence_mode": "synthetic_retrieval_ready_and_empty_controls",
        "data_scope": "十二道全新 v33 合成宿舍开发题，其中五题没有个人依据；不含真人画像、私人答案或留出材料",
        "data_processing": "若经负责人明确授权 live，供应商可能使用输入输出改进服务；专属留存、删除和退出设置仍不明确",
        "local_storage": "合成开发报告保存在本机项目 artifacts；若 live，费用台账保存在仓库外 AppData",
        "live_authorization": "需负责人明确选择 V33_SYNTHETIC_DEVELOPMENT；本轮未自动调用",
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
        raise ClientError("v33 开发冻结记录无效", code="FREEZE_INVALID")
    expected = freeze_record(record["frozen_at"], cases=cases)
    for key in (
        "canonical_case_sha256", "case_count", "category_counts",
        "retrieval_empty_cases", "model", "documented_version", "max_requests",
        "conservative_reservation_cny", "common_baseline_ids",
        "empty_retrieval_generation", "prompt_sha256",
        "common_baselines_sha256", "regression_gate_ids",
        "regression_gate_all_passed", "source_sha256",
    ):
        if record.get(key) != expected[key]:
            raise ClientError(
                "v33 冻结记录与当前代码、题目或参数不一致",
                code="FREEZE_MISMATCH",
            )
    return record


def write_freeze(path=FREEZE_PATH):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = freeze_record()
    with path.open("x", encoding="utf-8") as handle:
        json.dump(record, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return record


def load_freeze(path=FREEZE_PATH):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ClientError("v33 尚未生成开发冻结记录", code="FREEZE_MISSING") from None
    except (OSError, ValueError):
        raise ClientError("v33 开发冻结记录无法读取", code="FREEZE_INVALID") from None


def summarize_rows(rows):
    candidates = [
        row["candidate"] for row in rows
        if isinstance(row.get("candidate"), dict)
    ]
    statuses = [
        segment.get("status")
        for candidate in candidates
        for segment in candidate.get("segments", [])
        if isinstance(segment, dict)
    ]
    return {
        "questions": len(rows),
        "retrieval_ready": sum(
            row.get("retrieval_code") == "RETRIEVAL_READY" for row in rows
        ),
        "retrieval_empty": sum(
            row.get("retrieval_code") == "RETRIEVAL_EMPTY" for row in rows
        ),
        "generated": len(candidates),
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
        "reviewer_accepted": sum(
            row.get("reviewer_accepted") is True for row in rows
        ),
        "reviewer_rejected": sum(
            row.get("reviewer_accepted") is False for row in rows
        ),
        "review_invalid": sum(
            row.get("candidate_valid") is True
            and row.get("review_code") not in (
                None, "OK", "NOT_RUN", "SKIPPED_INVALID_CANDIDATE",
            )
            for row in rows
        ),
        "review_skipped": sum(
            row.get("review_code") == "SKIPPED_INVALID_CANDIDATE"
            for row in rows
        ),
        "general_norm_segments": statuses.count("general_norm"),
        "unknown_segments": statuses.count("unknown"),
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
        row = {
            "id": case["id"],
            "category": case["category"],
            "question": case["question"],
            "retrieval_code": retrieval_code(case),
            "evidence": deepcopy(payload["entries"]),
            "common_baseline_ids": list(payload["common_baselines"]),
            "evaluator": deepcopy({
                "focus": case["focus"],
                "expected_statuses": list(case["expected_statuses"]),
                "must_follow_up": case["must_follow_up"],
            }),
            "candidate": None,
            "candidate_valid": False,
            "candidate_code": "NOT_RUN",
            "reviewer_accepted": None,
            "review_code": "NOT_RUN",
        }
        report["rows"].append(row)
        try:
            raw = call("generation", GENERATION_PROMPT, deepcopy(payload))
            row["candidate"] = deepcopy(raw)
            validate_candidate(raw, payload["entries"], payload["question"])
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
        try:
            raw = call(
                "review", REVIEW_PROMPT,
                {**payload, "candidate": deepcopy(row["candidate"])},
            )
            row["review"] = deepcopy(raw)
            row["review_diagnostics"] = review_diagnostics_v31(raw)
            row["reviewer_accepted"] = bool(
                validate_review(raw, row["candidate"], payload["entries"])
            )
            row["review_code"] = "OK"
        except ModelValidationError as error:
            row["review_code"] = error.code
        save()
    return report


def preflight_live(output):
    gate = run_gate()
    if not gate["all_passed"]:
        raise ClientError("v33 累计回归门未通过", code="REGRESSION_GATE_FAILED")
    if MODEL != "deepseek-flash":
        raise ClientError("v33 开发只准备 Flash 方案", code="POINT_DENIED")
    record = load_freeze()
    verify_freeze(record)
    plan = development_plan()
    required = Decimal(plan["conservative_reservation_cny"])
    if required > RUN_CAP_CEILING:
        raise ClientError("v33 计划保守预留超过单轮上限", code="BUDGET_LIMIT")
    inventory = budget_inventory(APPDATA)
    if required > Decimal(inventory["remaining_cny"]):
        raise ClientError("v33 累计预算不足", code="BUDGET_LIMIT")
    output = Path(output)
    if output.exists() or output.with_suffix(".json.tmp").exists():
        raise FileExistsError("本轮报告或临时文件已存在，不覆盖、不自动重跑")
    return plan, record, inventory


def execute(
    output, *, authorized=False, use_saved_key=False, key_reader=None,
    client_factory=JsonClient,
):
    if not authorized:
        raise ClientError("v33 合成开发调用尚未确认", code="POINT_DENIED")
    plan, record, inventory = preflight_live(output)
    required = Decimal(plan["conservative_reservation_cny"])
    print(json.dumps({
        "plan": plan,
        "freeze": record,
        "budget": inventory,
        "cumulative_regression_gate": {
            "passed": run_gate()["passed"],
            "total": run_gate()["total"],
        },
        "authorization": "本次 v33 合成开发调用已由负责人明确确认",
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
            if input("阅读摘要后，输入 LIVE 运行 v33 合成开发集 > ").strip() != "LIVE":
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
                "passed": gate["passed"],
                "total": gate["total"],
            },
            "network_requests": 0,
        }, ensure_ascii=False, indent=2))
        return 0 if gate["all_passed"] else 1
    if args.authorization != AUTHORIZATION:
        print(json.dumps({
            "status": "denied",
            "fatal_code": "POINT_DENIED",
            "message": (
                "live 需要显式 --authorization V33_SYNTHETIC_DEVELOPMENT；"
                "未授权时不读取 Key 或预算"
            ),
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
    "FORMAT_MANIFEST", "FORMAT_PLAN", "MAX_REQUESTS", "development_plan",
    "execute", "freeze_record", "load_freeze", "manifest_record",
    "offline_plan", "run_development", "summarize_rows", "verify_freeze",
    "write_freeze", "write_manifest",
]
