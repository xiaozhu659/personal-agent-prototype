"""Synthetic paired development. Default planning never reads a Key or calls APIs."""

import argparse
from datetime import datetime, timezone
from decimal import Decimal
import getpass
import hashlib
import json
import os
from pathlib import Path
import sys

from v23_experiment import prepare, run_development, summarize, HERE
from v23_cases import corpus, cases
from v22_client import JsonClient, MODEL, budget_inventory, request_body, reservation
from v22_natural import GENERATION_PROMPT, REVIEW_PROMPT, evidence_payload
from deepseek_client import ClientError

APPDATA = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "DormAgent"


def source_hashes():
    paths = list(HERE.glob("*.py"))
    paths += [HERE.parent / "v22" / name for name in
              ("v22_natural.py", "v22_client.py")]
    paths += [HERE.parents[2] / name for name in (
        "core.py", "model_rules.py", "model_gate.py", "retrieval.py",
        "profile_fields.py", "deepseek_client.py", "model_profiles.py",
        "run_stage_c.py", "local_embedding.py", "local_reranker.py",
    )]
    return {str(p.relative_to(HERE.parents[3])): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(paths)}


def plan(prepared=None):
    if prepared is None:
        # Reserve the largest possible three-record payload for each arm.
        longest = sorted(corpus(), key=lambda e: len(json.dumps(evidence_payload([e]),
                         ensure_ascii=False).encode("utf-8")), reverse=True)[:3]
        payloads = [{"scene": longest[0].scene, "question": c["question"],
                     "entries": evidence_payload(longest)} for c in cases() for _ in range(2)]
    else:
        payloads = [item["payload"] for item in prepared["items"]]
    sizes = [len(request_body(GENERATION_PROMPT, p)) for p in payloads]
    sizes += [len(request_body(REVIEW_PROMPT, p)) + 12_000 for p in payloads]
    worst_case = sum((reservation(n) for n in sizes), Decimal(0))
    return {
        "model": MODEL, "synthetic_only": True, "questions": len(cases()),
        "generation_candidates": len(payloads), "max_requests": len(sizes),
        "conservative_reservation_cny": str(min(worst_case, Decimal("2.21"))),
        "uncapped_worst_case_reservation_cny": str(worst_case),
        "budget_policy": "逐请求按实际请求字节保守预留，累计预留硬上限 ¥2.21，达到上限即停止，不保证完成全部 32 次",
        "data_scope": "仅新建合成宿舍问题、每次最多三条合成依据及合成候选，无真人资料或留出答案",
        "data_processing": "供应商可能使用输入输出改进服务，API 留存期限、删除和退出设置仍不明确",
        "same_model_generation_and_review": True,
        "network_requests": 0, "code_and_development_hashes": source_hashes(),
    }


def write_new(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)


def checkpoint(path, report):
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)


def execute(prepared, output, *, use_saved_key=False, key_reader=None, client_factory=JsonClient):
    current_plan = plan(prepared)
    inventory = budget_inventory(APPDATA)
    print(json.dumps({"plan": current_plan, "budget": inventory}, ensure_ascii=False, indent=2),
          flush=True)
    required = Decimal(current_plan["conservative_reservation_cny"])
    if MODEL != "deepseek-flash" or current_plan["max_requests"] > 32:
        raise ClientError("超出本轮 Flash 合成开发范围", code="POINT_DENIED")
    if required > min(Decimal("2.21"), Decimal(inventory["remaining_cny"])):
        raise ClientError("本轮预留超过预算", code="BUDGET_LIMIT")
    report = {"plan": current_plan, "budget_before": inventory, "prepared": prepared,
              "status": "not_started", "result": {}}
    write_new(output, report)  # Claim the output before ever decrypting credentials.
    client = None
    try:
        if key_reader is not None:
            key = key_reader()
        elif use_saved_key:
            from local_credentials import SavedCredentialStore
            key = SavedCredentialStore().load()
            report["credential_source"] = "saved_dpapi"
        else:
            if not sys.stdin.isatty() or not sys.stdout.isatty():
                raise ClientError("隐藏输入模式需要负责人可见终端", code="POINT_DENIED")
            if input("阅读上述摘要后输入 LIVE > ").strip() != "LIVE":
                raise ClientError("本次调用未确认", code="POINT_DENIED")
            key = getpass.getpass("输入新 Key（隐藏输入）> ").strip()
            report["credential_source"] = "hidden_input"
        client = client_factory(key, APPDATA / "v23_generation_development_budget_ledger.json",
                                live_enabled=True, max_calls=32, run_cap=required)
        del key
        report["status"] = "running"

        def save():
            report["requests"] = client.audits
            report["ledger"] = client.ledger.summary()
            checkpoint(output, report)

        run_development(prepared, client, report["result"], checkpoint=save)
        report["status"] = "completed"
    except (ClientError, KeyboardInterrupt) as error:
        report.update(status="stopped", fatal_code=getattr(error, "code", "INTERRUPTED"))
    except Exception:
        report.update(status="stopped", fatal_code="UNEXPECTED_FAILURE")
        raise
    finally:
        if client is not None:
            report["requests"] = client.audits
            report["ledger"] = client.ledger.summary()
        report["result"]["summary"] = summarize(report["result"].get("rows", []))
        checkpoint(output, report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--use-saved-key", action="store_true")
    parser.add_argument("--retrieval", choices=("vector", "keyword"), default="vector")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.prepare and args.live:
        parser.error("--prepare and --live are mutually exclusive")
    if args.use_saved_key and not args.live:
        parser.error("--use-saved-key requires --live")
    if not (args.prepare or args.live):
        result = {"plan": plan()}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if args.output:
            write_new(args.output, result)
        return 0
    # Check conflict before loading local weights as well as before credentials.
    if args.output and args.output.exists():
        raise FileExistsError(args.output)
    provider = None
    if args.retrieval == "vector":
        from local_reranker import load_local_retrieval_provider
        provider = load_local_retrieval_provider()
    prepared = prepare(provider, mode=args.retrieval)
    if args.prepare:
        result = {"plan": plan(prepared), "prepared": prepared}
        if args.output:
            write_new(args.output, result)
        print(json.dumps({"plan": result["plan"], "retrieval": [
            {"id": item["id"], "ids": [e["id"] for e in item["payload"]["entries"]],
             "missing": item["evaluator"]["missed_annotated_ids"]}
            for item in prepared["items"] if item["arm"] == "retrieved"
        ]}, ensure_ascii=False, indent=2), flush=True)
        return 0
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    output = args.output or HERE / "artifacts" / f"synthetic-development-{stamp}.json"
    report = execute(prepared, output, use_saved_key=args.use_saved_key)
    print(json.dumps({"output": str(output), "status": report["status"],
                      "summary": report["result"]["summary"]}, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
