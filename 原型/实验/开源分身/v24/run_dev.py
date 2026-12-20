"""Theme-covered real development. Default is a plan, without profile or Key reads."""

import argparse
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import sys

from v24_prepare import (
    APPDATA, DEFAULT_DIRECTORY, RUN_CAP, external_directory, plan,
    prepare_to, verify_preparation,
)
from v22_client import JsonClient, MODEL, budget_inventory
from v22_natural import (
    GENERATION_PROMPT, REVIEW_PROMPT, ModelValidationError,
    validate_candidate, validate_review,
)
from deepseek_client import ClientError
from run_stage_c import external_settings_disabled
from v24_review import review_bundle, review_page, analyze_ratings

RESULT = "model-development.json"
REVIEW = "本人评分.html"
AUTHORIZATION = "V24_REAL_DEVELOPMENT"


def write_new(path, value):
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)


def checkpoint(path, value):
    temporary = path.with_suffix(".json.tmp")
    with temporary.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
    temporary.replace(path)


def run_candidates(prepared, call, report, save=lambda: None):
    report["rows"] = []
    for item in prepared["items"]:
        row = {"id": item["id"], "candidate": None, "candidate_valid": False,
               "reviewer_accepted": None, "development_only": True}
        report["rows"].append(row)
        try:
            raw = call("generation", GENERATION_PROMPT, item["payload"])
            row["candidate"] = deepcopy(raw)
            validate_candidate(raw, item["payload"]["entries"], item["payload"]["question"])
            row.update(candidate_valid=True, candidate_code="OK")
        except ModelValidationError as error:
            row["candidate_code"] = error.code
        save()
    for item, row in zip(prepared["items"], report["rows"]):
        if not row["candidate_valid"]:
            row["review_code"] = "SKIPPED_INVALID_CANDIDATE"
            continue
        try:
            review = call("review", REVIEW_PROMPT,
                          {**item["payload"], "candidate": row["candidate"]})
            row["review"] = deepcopy(review)
            row["reviewer_accepted"] = validate_review(
                review, row["candidate"], item["payload"]["entries"])
            row["review_code"] = "OK"
        except ModelValidationError as error:
            row["review_code"] = error.code
        save()


def execute(directory, *, authorized=False, key_reader=None, client_factory=JsonClient):
    # CLI confirmation records the owner's authorization for this new real-data
    # scope. Prior synthetic authorizations are intentionally not consulted.
    if not authorized:
        raise ClientError("本轮真人开发调用尚未确认", code="POINT_DENIED")
    directory = external_directory(directory)
    output = directory / RESULT
    if any(p.exists() for p in (output, output.with_suffix(".json.tmp"), directory / REVIEW)):
        raise FileExistsError("本轮已有模型结果或临时文件，不覆盖、不自动重跑")
    prepared = json.loads((directory / "preparation.json").read_text(encoding="utf-8"))
    verify_preparation(prepared)
    if MODEL != "deepseek-flash":
        raise ClientError("本轮只准备了 Flash 方案", code="POINT_DENIED")
    if not external_settings_disabled(APPDATA / "profile.sqlite3"):
        raise ClientError("正式应用外部开关应保持关闭", code="POINT_DENIED")
    inventory = budget_inventory(APPDATA)
    if Decimal(RUN_CAP) > Decimal(inventory["remaining_cny"]):
        raise ClientError("累计预算不足", code="BUDGET_LIMIT")
    print(json.dumps({"plan": plan(prepared), "budget": inventory,
                      "authorization": "本次真人主题开发调用已由负责人确认"},
                     ensure_ascii=False, indent=2), flush=True)
    report = {"prepared": prepared, "status": "not_started", "rows": [],
              "participant_answers_read": False, "participant_ratings": 0,
              "authorization": "本次真人主题开发调用已由负责人确认",
              "budget_before": inventory}
    write_new(output, report)  # Reserve the local run before decrypting the Key.
    client = None
    try:
        if key_reader is None:
            from local_credentials import SavedCredentialStore
            key_reader = SavedCredentialStore().load
        key = key_reader()
        client = client_factory(key, APPDATA / "v24_real_development_budget_ledger.json",
                                live_enabled=True, max_calls=24, run_cap=Decimal(RUN_CAP))
        del key
        report["status"] = "running"

        def save():
            report["requests"] = client.audits
            report["ledger"] = client.ledger.summary()
            checkpoint(output, report)

        run_candidates(prepared, client, report, save)
        report["status"] = "completed"
    except (ClientError, KeyboardInterrupt) as error:
        report.update(status="stopped", fatal_code=getattr(error, "code", "INTERRUPTED"))
    except Exception:
        report.update(status="stopped", fatal_code="UNEXPECTED_FAILURE")
        raise
    finally:
        if client is not None:
            report.update(requests=client.audits, ledger=client.ledger.summary())
        report["summary"] = {
            "generated": sum(r["candidate"] is not None for r in report["rows"]),
            "host_valid": sum(r["candidate_valid"] for r in report["rows"]),
            "reviewer_accepted": sum(r["reviewer_accepted"] is True for r in report["rows"]),
            "independent_human_quality_measured": False,
            "formal_holdout": False,
        }
        checkpoint(output, report)
    raw = output.read_bytes()
    bundle = review_bundle(report, sha256(raw).hexdigest())
    with (directory / REVIEW).open("x", encoding="utf-8") as handle:
        handle.write(review_page(bundle))
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", nargs="?", choices=("plan", "prepare", "live", "analyze"), default="plan")
    parser.add_argument("--directory", type=Path, default=DEFAULT_DIRECTORY)
    parser.add_argument("--retrieval", choices=("not_run", "keyword", "vector"), default="not_run")
    parser.add_argument("--authorization", choices=(AUTHORIZATION,))
    parser.add_argument("--ratings", type=Path)
    args = parser.parse_args(argv)
    if args.mode == "plan":
        print("v24 真人主题开发准备，12 题、最多 24 请求、本轮保守预留硬上限 ¥3；"
              "本模式不读画像、不读凭据、不调用 API。")
    elif args.mode == "prepare":
        prepared = prepare_to(args.directory, retrieval_mode=args.retrieval)
        print(json.dumps({"directory": str(args.directory), "plan": prepared["plan"],
                          "api_requests": 0}, ensure_ascii=False, indent=2))
    elif args.mode == "live":
        report = execute(args.directory, authorized=args.authorization == AUTHORIZATION)
        print(json.dumps({"status": report["status"], "candidates": len(report["rows"]),
                          "participant_ratings": 0}, ensure_ascii=False))
        return 0 if report["status"] == "completed" else 1
    else:
        if args.ratings is None:
            parser.error("analyze requires --ratings，不能传入私人答案文件")
        # Check rating file type before reading contents, then validate all keys.
        if args.ratings.name != "v24-self-ratings.json":
            parser.error("只接收 v24-self-ratings.json 评分文件，不读取私人答案")
        directory = external_directory(args.directory)
        raw = (directory / RESULT).read_bytes()
        summary = analyze_ratings(json.loads(args.ratings.read_text(encoding="utf-8")),
                                  json.loads(raw), sha256(raw).hexdigest())
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
