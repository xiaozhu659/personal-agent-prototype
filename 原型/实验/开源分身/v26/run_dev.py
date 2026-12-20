"""Plan, freeze and run the isolated v26 synthetic development set.

Default mode is a read-only, network-free plan. Live execution requires the
explicit v26 authorization flag, a verified freeze record and a separate Key
step. No frozen v25 or production code is modified.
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
for directory in (PROTOTYPE, HERE.parent / "v22", HERE):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from deepseek_client import ClientError, DOCUMENTED_VERSION_MAPPING
from local_credentials import CredentialStoreError
from model_rules import ModelValidationError
from profile_fields import SCENE
from v22_client import JsonClient, MODEL, budget_inventory, request_body, reservation
from v22_natural import evidence_payload, review_diagnostics, validate_review
from v26_cases import (
    canonical_case_sha256, development_cases, validate_case_set,
)
from v26_protocol import GENERATION_PROMPT, REVIEW_PROMPT, validate_candidate

APPDATA = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "DormAgent"
ARTIFACTS = HERE / "artifacts"
MANIFEST_PATH = ARTIFACTS / "new-development-set-manifest-v1.json"
FREEZE_PATH = ARTIFACTS / "development-freeze-v1.json"
LEDGER_FILE = "v26_synthetic_development_budget_ledger.json"
FORMAT_PLAN = "v26-synthetic-development-plan-v1"
FORMAT_FREEZE = "v26-development-freeze-v1"
AUTHORIZATION = "V26_SYNTHETIC_DEVELOPMENT"
MAX_REQUESTS = 24
MAX_CANDIDATE_BYTES = 12_000
RUN_CAP_CEILING = Decimal("2.50")


def source_hashes():
    paths = [HERE / name for name in ("v26_cases.py", "v26_protocol.py", "run_dev.py")]
    paths += [HERE.parent / "v22" / name for name in ("v22_natural.py", "v22_client.py")]
    paths += [PROTOTYPE / name for name in (
        "core.py", "model_rules.py", "model_gate.py", "retrieval.py", "profile_fields.py",
        "deepseek_client.py", "model_profiles.py", "run_stage_c.py",
        "local_credentials.py", "storage.py",
    )]
    return {
        str(path.relative_to(PROJECT)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in paths
    }


def case_payload(case):
    """Only scene, question and displayed evidence may reach the model."""
    return {
        "scene": SCENE,
        "question": case["question"],
        "entries": evidence_payload(list(case["entries"])),
    }


def _verify_case_manifest(cases, counts):
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    actual = canonical_case_sha256(cases)
    if (manifest.get("format") != "v26-new-development-set-manifest-v1"
            or manifest.get("cases") != len(cases)
            or manifest.get("category_counts") != counts["categories"]
            or manifest.get("canonical_case_sha256") != actual):
        raise ClientError("v26 开发集与清单不一致", code="CASE_MANIFEST_MISMATCH")
    if manifest.get("synthetic_only") is not True or manifest.get("real_person_data") is not False:
        raise ClientError("v26 开发集必须仅含合成资料", code="CASE_MANIFEST_MISMATCH")
    return manifest


def development_plan():
    cases = development_cases()
    counts = validate_case_set(cases)
    _verify_case_manifest(cases, counts)
    generation_sizes = []
    review_sizes = []
    for case in cases:
        payload = case_payload(case)
        generation_sizes.append(len(request_body(GENERATION_PROMPT, payload)))
        review_sizes.append(len(request_body(REVIEW_PROMPT, payload)) + MAX_CANDIDATE_BYTES)
    reservations = [reservation(size) for size in generation_sizes + review_sizes]
    total = sum(reservations, Decimal(0))
    return {
        "format": FORMAT_PLAN,
        "model": MODEL,
        "documented_version": DOCUMENTED_VERSION_MAPPING,
        "cases": len(cases),
        "categories": counts["categories"],
        "generation_cases": len(cases),
        "review_cases_upper_bound": len(cases),
        "max_requests": len(cases) * 2,
        "hard_request_cap": MAX_REQUESTS,
        "conservative_reservation_cny": str(total),
        "run_cap_ceiling_cny": str(RUN_CAP_CEILING),
        "canonical_case_sha256": canonical_case_sha256(cases),
        "evidence_mode": "development_evidence_control",
        "data_scope": "十二道全新合成宿舍开发题、每题一至两条合成确认资料及模型候选；无真人画像、私人答案或留出材料",
        "data_processing": "供应商可能使用输入输出改进服务；API 专属留存期限、删除流程和退出设置适用性仍不明确",
        "local_storage": "合成开发报告保存在本机项目 artifacts；费用台账保存在仓库外 AppData",
        "live_authorization": "尚未授权；需负责人明确选择允许本次 v26 合成开发调用",
        "network_requests": 0,
        "real_person_data_read": False,
        "code_sha256": source_hashes(),
    }


def offline_plan():
    return {
        **development_plan(),
        "generation_calls": 0,
        "review_calls": 0,
        "network_requests": 0,
        "real_person_data_read": False,
        "generation_prompt_distinguishes_three_cases": all(
            phrase in GENERATION_PROMPT
            for phrase in ("已写出的例外", "没有说明例外", "已经直接、一致")
        ),
        "review_prompt_requires_accepting_empty_issues": (
            "接受时 issues 必须为空列表" in REVIEW_PROMPT
        ),
        "scoring_requires_both_over_answer_and_over_unknown": True,
    }


def freeze_record(stamp=None, *, cases=None):
    rows = development_cases() if cases is None else tuple(cases)
    counts = validate_case_set(rows)
    _verify_case_manifest(rows, counts)
    plan = development_plan()
    return {
        "format": FORMAT_FREEZE,
        "frozen_at": stamp or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"),
        "frozen_for_live_run": True,
        "canonical_case_sha256": canonical_case_sha256(rows),
        "case_count": len(rows),
        "category_counts": counts["categories"],
        "model": MODEL,
        "documented_version": DOCUMENTED_VERSION_MAPPING,
        "max_requests": plan["max_requests"],
        "conservative_reservation_cny": plan["conservative_reservation_cny"],
        "prompt_sha256": {
            "generation": hashlib.sha256(GENERATION_PROMPT.encode("utf-8")).hexdigest(),
            "review": hashlib.sha256(REVIEW_PROMPT.encode("utf-8")).hexdigest(),
        },
        "source_sha256": source_hashes(),
    }


def verify_freeze(record, *, cases=None):
    if (not isinstance(record, dict) or record.get("format") != FORMAT_FREEZE
            or record.get("frozen_for_live_run") is not True
            or not isinstance(record.get("frozen_at"), str) or not record["frozen_at"].strip()):
        raise ClientError("v26 开发冻结记录无效", code="FREEZE_INVALID")
    expected = freeze_record(record["frozen_at"], cases=cases)
    for key in (
        "canonical_case_sha256", "case_count", "category_counts", "model",
        "documented_version", "max_requests", "conservative_reservation_cny",
        "prompt_sha256", "source_sha256",
    ):
        if record.get(key) != expected[key]:
            raise ClientError("v26 冻结记录与当前代码、题目或参数不一致", code="FREEZE_MISMATCH")
    return record


def write_freeze(path=FREEZE_PATH):
    record = freeze_record()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(record, handle, ensure_ascii=False, indent=2)
    return record


def load_freeze(path=FREEZE_PATH):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ClientError("v26 尚未生成开发冻结记录", code="FREEZE_MISSING") from None
    except (OSError, ValueError):
        raise ClientError("v26 开发冻结记录无法读取", code="FREEZE_INVALID") from None


def summarize_rows(rows):
    return {
        "generated": sum(isinstance(row.get("candidate"), dict) for row in rows),
        "host_valid": sum(row.get("candidate_valid") is True for row in rows),
        "reviewer_accepted": sum(row.get("reviewer_accepted") is True for row in rows),
        "reviewer_rejected": sum(row.get("reviewer_accepted") is False for row in rows),
        "review_invalid": sum(
            row.get("candidate_valid") is True
            and row.get("review_code") not in (None, "OK", "NOT_RUN", "SKIPPED_INVALID_CANDIDATE")
            for row in rows
        ),
        "review_skipped": sum(row.get("review_code") == "SKIPPED_INVALID_CANDIDATE" for row in rows),
        "independent_human_quality_measured": False,
        "formal_holdout": False,
        "end_to_end_retrieval_evaluated": False,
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
            "evidence": payload["entries"],
            "evaluator": deepcopy({"focus": case["focus"], "expected": case["expected"]}),
            "candidate": None,
            "candidate_valid": False,
            "candidate_code": "NOT_RUN",
            "reviewer_accepted": None,
            "review_code": "NOT_RUN",
        }
        report["rows"].append(row)
        try:
            raw = call("generation", GENERATION_PROMPT, payload)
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
            raw = call("review", REVIEW_PROMPT, {**payload, "candidate": row["candidate"]})
            row["review"] = deepcopy(raw)
            row["review_diagnostics"] = review_diagnostics(raw)
            row["reviewer_accepted"] = bool(
                validate_review(raw, row["candidate"], payload["entries"])
            )
            row["review_code"] = "OK"
        except ModelValidationError as error:
            row["review_code"] = error.code
        save()
    return report


def write_new(path, value):
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)


def checkpoint(path, value):
    temporary = path.with_suffix(".json.tmp")
    with temporary.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
    temporary.replace(path)


def execute(output, *, authorized=False, use_saved_key=False, key_reader=None,
            client_factory=JsonClient):
    if not authorized:
        raise ClientError("v26 合成开发调用尚未确认", code="POINT_DENIED")
    if MODEL != "deepseek-flash":
        raise ClientError("v26 合成开发只准备 Flash 方案", code="POINT_DENIED")
    record = load_freeze()
    verify_freeze(record)
    current_plan = development_plan()
    required = Decimal(current_plan["conservative_reservation_cny"])
    if required > RUN_CAP_CEILING:
        raise ClientError("v26 计划保守预留超过单轮上限", code="BUDGET_LIMIT")
    inventory = budget_inventory(APPDATA)
    if required > Decimal(inventory["remaining_cny"]):
        raise ClientError("v26 累计预算不足", code="BUDGET_LIMIT")
    output = Path(output)
    if output.exists() or output.with_suffix(".json.tmp").exists():
        raise FileExistsError("本轮报告或临时文件已存在，不覆盖、不自动重跑")
    print(json.dumps({
        "plan": current_plan,
        "freeze": record,
        "budget": inventory,
        "authorization": "本次 v26 合成开发调用已由负责人明确确认",
    }, ensure_ascii=False, indent=2), flush=True)
    report = {
        "plan": current_plan,
        "freeze": record,
        "budget_before": inventory,
        "status": "not_started",
        "rows": [],
        "real_person_data_read": False,
        "participant_answers_read": False,
        "end_to_end_retrieval_evaluated": False,
        "automatic_acceptance_is_not_quality": True,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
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
            answer = input("阅读模型、范围、预算和数据处理摘要后，输入 LIVE 运行 v26 开发集 > ")
            if answer.strip() != "LIVE":
                report["status"] = "cancelled"
                return report
            key = getpass.getpass("输入已撤销旧 Key 后新建的 Key（隐藏输入）> ").strip()
            report["credential_source"] = "hidden_input"
        client = client_factory(
            key, APPDATA / LEDGER_FILE, live_enabled=True,
            max_calls=current_plan["max_requests"], run_cap=required,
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
        if isinstance(error, KeyboardInterrupt):
            code = "INTERRUPTED"
        else:
            code = getattr(error, "code", "UNEXPECTED_FAILURE")
        report.update(status="stopped", fatal_code=code)
    except Exception:
        report.update(status="stopped", fatal_code="UNEXPECTED_FAILURE")
        raise
    finally:
        if client is not None:
            report["requests"] = client.audits
            report["ledger"] = client.ledger.summary()
        report["summary"] = summarize_rows(report.get("rows", []))
        checkpoint(output, report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", nargs="?", choices=("plan", "offline", "freeze", "live"),
                        default="plan")
    parser.add_argument("--authorization", choices=(AUTHORIZATION,))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--use-saved-key", action="store_true",
                        help="只能与 --live 和显式授权一起使用")
    args = parser.parse_args(argv)
    if args.use_saved_key and args.mode != "live":
        parser.error("--use-saved-key requires --live")
    if args.mode in ("plan", "offline"):
        print(json.dumps(offline_plan(), ensure_ascii=False, indent=2))
        return 0
    if args.mode == "freeze":
        record = write_freeze()
        print(json.dumps(record, ensure_ascii=False, indent=2))
        return 0
    if args.authorization != AUTHORIZATION:
        print(json.dumps({
            "status": "denied",
            "fatal_code": "POINT_DENIED",
            "message": "live 需要显式 --authorization V26_SYNTHETIC_DEVELOPMENT",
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
