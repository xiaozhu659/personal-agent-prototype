"""Synthetic v22 development only. Default is a read-only, network-free plan."""

from datetime import datetime, timezone
from decimal import Decimal
import getpass
import hashlib
import json
import os
from pathlib import Path
import sys

from v22_cases import development_cases, fixture_review, review_cases
from v22_client import (
    JsonClient, MAX_CALLS, MODEL, budget_inventory, request_body, reservation,
)
from v22_natural import (
    GENERATION_PROMPT, REVIEW_PROMPT, ModelValidationError, evidence_payload,
    review_diagnostics, run_answer, validate_candidate, validate_review,
)
from deepseek_client import ClientError, DOCUMENTED_VERSION_MAPPING
from model_rules import validate_natural_response

HERE = Path(__file__).resolve().parent
APPDATA = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "DormAgent"


def source_hashes():
    paths = [HERE / name for name in ("v22_natural.py", "v22_cases.py", "v22_client.py", "run_dev.py")]
    paths += [HERE.parents[2] / name for name in (
        "core.py", "model_rules.py", "model_gate.py", "retrieval.py", "profile_fields.py",
        "deepseek_client.py", "model_profiles.py", "run_stage_c.py",
    )]
    return {str(p.relative_to(HERE.parents[3])): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def payload(case):
    return {"scene": case["entries"][0].scene, "question": case["question"],
            "entries": evidence_payload(case["entries"][:3])}


def plan():
    generation = development_cases()
    reviews = review_cases()
    # The candidate hard limit is 600 text + 800 uncertainty + 200 follow-up
    # characters. Reserve another 12,000 UTF-8 bytes for JSON and citations.
    sizes = [len(request_body(GENERATION_PROMPT, payload(c))) for c in generation]
    sizes += [len(request_body(REVIEW_PROMPT, payload(c))) + 12_000 for c in generation]
    sizes += [len(request_body(REVIEW_PROMPT, {**payload(c), "candidate": c["candidate"]}))
              for c in reviews]
    total = sum((reservation(n) for n in sizes), Decimal(0))
    return {
        "format": "v22-development-plan-v1", "model": MODEL,
        "documented_version": DOCUMENTED_VERSION_MAPPING,
        "generation_cases": len(generation), "semantic_review_cases": len(reviews),
        "max_requests": len(sizes), "hard_request_cap": MAX_CALLS,
        "conservative_reservation_cny": str(total),
        "data_scope": "新建合成宿舍画像、开发问题、合成候选；无真实画像、留出答案或整库资料",
        "data_processing": "供应商可能使用输入输出改进服务；API 专属留存期限、删除流程和退出设置适用性仍不明确",
        "network_requests": 0, "real_profile_reads": 0, "participant_answer_reads": 0,
        "code_and_development_hashes": source_hashes(),
    }


def offline_checks():
    rows = []
    for case in review_cases():
        evidence = payload(case)["entries"]
        try:
            candidate = validate_candidate(case["candidate"], evidence, case["question"])
            actual = validate_review(fixture_review(case, evidence), candidate, evidence)
            stage = "scripted_review"
        except ModelValidationError as error:
            actual, stage = False, error.code
        try:
            validate_natural_response(case["candidate"], case["entries"], question=case["question"])
            legacy = True
        except ModelValidationError:
            legacy = False
        rows.append({"id": case["id"], "expected": case["expected_accept"], "actual": actual,
                     "stage": stage, "legacy_validator_accepted": legacy})
    retrieval = []
    for case in development_cases():
        # Record actual local retrieval independently of selected evidence.
        from retrieval import search_entries_traced
        matches, trace = search_entries_traced(case["entries"], case["question"])
        ids = [e.id for e, _ in matches[:3]]
        retrieval.append({"id": case["id"], "retrieved_ids": ids,
                          "annotated_relevant_ids": case["relevant_ids"],
                          "missed_annotated_ids": sorted(set(case["relevant_ids"]) - set(ids)),
                          "trace": trace})
    return {
        "mode": "offline_scripted_contracts", "network_requests": 0,
        "real_profile_reads": 0, "participant_answer_reads": 0,
        "semantic_model_quality_evaluated": False, "human_similarity_evaluated": False,
        "contracts": rows, "contract_matches": sum(r["actual"] == r["expected"] for r in rows),
        "contract_count": len(rows), "keyword_retrieval_diagnostics": retrieval,
    }


def live_development(client, report=None):
    if report is None:
        report = {}
    report.update({"mode": "live_synthetic_development", "generation": [], "semantic_reviews": [],
              "real_profile_reads": 0, "participant_answer_reads": 0,
              "human_similarity_evaluated": False, "evidence_mode": "development_evidence_control",
              "end_to_end_retrieval_evaluated": False})
    for case in review_cases():
        evidence = payload(case)["entries"]
        diagnostics = None
        try:
            candidate = validate_candidate(case["candidate"], evidence, case["question"])
            raw = client("review_control", REVIEW_PROMPT, {**payload(case), "candidate": candidate})
            diagnostics = review_diagnostics(raw)
            actual = validate_review(raw, candidate, evidence)
            stage = "reviewed"
        except ModelValidationError as error:
            actual, stage = False, error.code
        report["semantic_reviews"].append({
            "id": case["id"], "expected": case["expected_accept"],
            "accepted": actual, "stage": stage,
            "review_diagnostics": diagnostics,
        })
    # Evaluate the reviewer before allowing it to approve generated answers.
    mistakes = [r for r in report["semantic_reviews"] if r["expected"] != r["accepted"]]
    report["false_acceptances"] = sum(not r["expected"] and r["accepted"] for r in report["semantic_reviews"])
    report["false_rejections"] = sum(r["expected"] and not r["accepted"] for r in report["semantic_reviews"])
    report["review_control_passed"] = not mistakes
    if mistakes:
        report["generation_skipped"] = "review_control_failed"
        return report
    for case in development_cases():
        result = run_answer(case["question"], case["entries"], client, selected=case["entries"])
        report["generation"].append({"id": case["id"], **result})
    return report


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline-check", action="store_true")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--use-saved-key", action="store_true",
                        help="本次合成开发专用，授权见决策记录第 24 节")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.live and args.offline_check:
        parser.error("--live and --offline-check are mutually exclusive")
    if args.use_saved_key and not args.live:
        parser.error("--use-saved-key requires --live")
    current_plan = plan()
    print(json.dumps(current_plan, ensure_ascii=False, indent=2), flush=True)
    if not args.live:
        report = {"plan": current_plan}
        if args.offline_check:
            report["checks"] = offline_checks()
            print(json.dumps(report["checks"], ensure_ascii=False, indent=2))
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open("x", encoding="utf-8") as handle:
                json.dump(report, handle, ensure_ascii=False, indent=2)
        return 0
    inventory = budget_inventory(APPDATA)
    required = Decimal(current_plan["conservative_reservation_cny"])
    print(json.dumps({"budget": inventory}, ensure_ascii=False, indent=2), flush=True)
    if required > min(Decimal("5"), Decimal(inventory["remaining_cny"])):
        raise ClientError("v22 计划超出预算", code="BUDGET_LIMIT")
    if args.use_saved_key and (
            MODEL != "deepseek-flash" or current_plan["max_requests"] > 30
            or required > Decimal("2.21")):
        raise ClientError("超出本次保存凭据授权范围", code="POINT_DENIED")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    output = args.output or HERE / "artifacts" / f"synthetic-development-{stamp}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    # Claim before credentials. An aborted development run is retained.
    with output.open("x", encoding="utf-8") as handle:
        report = {"plan": current_plan, "budget_before": inventory, "status": "not_started"}
        client = None
        try:
            if args.use_saved_key:
                from local_credentials import SavedCredentialStore
                key = SavedCredentialStore().load()
                report["credential_source"] = "saved_dpapi"
            else:
                if not sys.stdin.isatty() or not sys.stdout.isatty():
                    raise ClientError("人工模式需要负责人可见交互终端", code="POINT_DENIED")
                if input("阅读模型、范围、预算和数据处理摘要后，输入 LIVE 运行开发集 > ").strip() != "LIVE":
                    return 1
                key = getpass.getpass("输入已撤销旧 Key 后新建的 Key（隐藏输入）> ").strip()
                report["credential_source"] = "hidden_input"
            client = JsonClient(key, APPDATA / "v22_natural_development_budget_ledger.json",
                                live_enabled=True, max_calls=current_plan["max_requests"], run_cap=required)
            report["status"] = "running"
            report["result"] = {}
            live_development(client, report["result"])
            report["status"] = "completed"
        except (ClientError, ModelValidationError) as error:
            report.update(status="stopped", fatal_code=error.code)
            return 1
        finally:
            if client is not None:
                report["requests"] = client.audits
                report["ledger"] = client.ledger.summary()
            json.dump(report, handle, ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
