"""Dry-run-first entry for development and new-synthetic-question pilots."""

from __future__ import annotations

import argparse
import getpass
import json
import os
from pathlib import Path
import re
import sys
import tempfile


HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(PROTOTYPE))

from client import PilotDeepSeekClient, default_ledger_path, read_legacy_spent
from core import MODEL_FALLBACK, MODEL_NOT_RUN, MODEL_PASSED, LOCAL_TAKEOVER
from deepseek_client import (
    BUDGET_CNY, DOCUMENTED_VERSION_MAPPING, INPUT_USD_PER_MILLION, MODEL,
    OUTPUT_USD_PER_MILLION, POLICY_FINGERPRINT, USD_TO_CNY_CEILING,
)
from generate import generate_answer
from profile_fields import SCENE
from redlines import RedlineViolation
from report import grouped_report
from pilot_pipeline import run_sample
from synthetic_transport import FakeTransport


LEGACY_LEDGER = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "DormAgent" / "stage_c_budget_ledger.json"
DEV_DATASET = HERE / "cases" / "pilot_scenarios_v1.json"
MAX_SAMPLE_REQUESTS = 10


def _redline_suite() -> dict:
    data = json.loads((HERE / "cases" / "redline_cases_v3.json").read_text(encoding="utf-8"))
    results = []
    for case in data["cases"]:
        class CandidateGenerator:
            calls = 0
            def generate(self, messages, *, max_tokens):
                self.calls += 1
                return case["candidate"]
        adapter, actual, outcome = CandidateGenerator(), "pass", MODEL_PASSED
        try:
            generate_answer(question=case["question"],scene=SCENE,
                            evidence=case["entries"],adapter=adapter)
        except RedlineViolation as error:
            actual = "reject_input" if adapter.calls == 0 else "reject_candidate"
            outcome = LOCAL_TAKEOVER if adapter.calls == 0 else MODEL_FALLBACK
        results.append({"id":case["id"],"expected":case["expect"],"actual":actual,
                        "outcome":outcome,"passed":actual == case["expect"],
                        "semantic_review":case.get("semantic_review", "")})
    manual_review_ids = [row["id"] for row in results if row["semantic_review"]]
    return {"version":data["version"],"passed":sum(row["passed"] for row in results),
            "total":len(results),"manual_review":len(manual_review_ids),
            "manual_review_scope":"commitment_semantics_cases_only",
            "manual_review_ids":manual_review_ids,"results":results}


def _resolve_dataset(value: str | None, *, live: bool) -> Path:
    if live and value is None:
        raise ValueError("真实小样必须明确指定新题集 cases/pilot_scenarios_v2.json")
    path = Path(value) if value else DEV_DATASET
    if not path.is_absolute():
        path = HERE / path
    path = path.resolve()
    if path.parent != (HERE / "cases").resolve() or not path.is_file():
        raise ValueError("题集必须来自实验目录的 cases/ 版本化文件")
    if live:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not _is_new_trial_dataset(data):
            raise ValueError("真实小样须明确指定标为 new_synthetic_generation_trial 的 v2+ 题集")
    return path


def _is_new_trial_dataset(data: dict) -> bool:
    if not isinstance(data, dict) or data.get("synthetic_only") is not True:
        return False
    if data.get("purpose") != "new_synthetic_generation_trial":
        return False
    version = data.get("version")
    match = re.fullmatch(r"pilot-scenarios-v(\d+)-trial", version) if isinstance(version, str) else None
    return bool(match and int(match.group(1)) >= 2)


def _resolve_mode(value: str | None, *, live: bool) -> str:
    if live and value != "generation-comparison":
        raise ValueError("首轮真实小样必须明确使用 --mode generation-comparison")
    return value or "automatic"


def _live_summary(base_spent: str) -> None:
    conservative_input = INPUT_USD_PER_MILLION * USD_TO_CNY_CEILING
    conservative_output = OUTPUT_USD_PER_MILLION * USD_TO_CNY_CEILING
    print(f"模型：{MODEL}（文档映射 {DOCUMENTED_VERSION_MAPPING}）")
    print("输出上限：每次 800 token；最多 10 次；累计硬上限：人民币 100 元。")
    print(
        "保守估价：输入/输出每百万 token 分别按 "
        f"{conservative_input}/{conservative_output} 元计算，另乘 2 倍预留。"
    )
    print(f"旧台账只读累计：人民币 {base_spent} 元；新路径使用独立台账。")
    print("仅发送 synthetic_only 新题集及合成依据；API 专属留存、删除和改进退出范围仍未明确。")


def _synthetic_legacy_ledger(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"policy":POLICY_FINGERPRINT,"budget_cny":str(BUDGET_CNY),
               "spent_cny":"0","reserved_cny":"0","blocked":"","calls":[]}
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def main() -> int:
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--dry-run", action="store_true", help="default: local fake transport only")
    modes.add_argument("--live", action="store_true", help="owner-operated only; not used by this task")
    parser.add_argument("--dataset", help="versioned JSON under cases/; live requires a v2+ synthetic trial set")
    parser.add_argument("--mode", choices=("automatic","generation-comparison"))
    args = parser.parse_args()
    try:
        dataset = _resolve_dataset(args.dataset, live=args.live)
        run_mode = _resolve_mode(args.mode, live=args.live)
    except ValueError as error:
        parser.error(str(error))

    if args.live:
        base_spent = read_legacy_spent(LEGACY_LEDGER)
        _live_summary(str(base_spent))
        if input("负责人读完摘要后输入 LIVE 继续：").strip() != "LIVE":
            print("已退出；没有请求。")
            return 1
        api_key = getpass.getpass("在本机输入新的 DeepSeek API Key（隐藏输入）：")
        adapter = PilotDeepSeekClient(api_key,default_ledger_path(),
                                      legacy_ledger_path=LEGACY_LEDGER,live_enabled=True)
        records, summary, diagnostic = run_sample(adapter,dataset,run_mode)
        api_requests = adapter.requests_started
    else:
        transport = FakeTransport()
        with tempfile.TemporaryDirectory(prefix="open-agent-pilot-") as temp:
            legacy_stub = _synthetic_legacy_ledger(Path(temp)/"legacy"/"synthetic_ledger.json")
            adapter = PilotDeepSeekClient("synthetic-placeholder",Path(temp)/"pilot_ledger.json",
                                          legacy_ledger_path=legacy_stub,transport=transport)
            records, summary, diagnostic = run_sample(adapter,dataset,run_mode)
            ledger_summary = adapter.ledger.summary()
        api_requests = 0
        print(json.dumps({"mode":"dry-run","dataset":dataset.name,"generation_mode":run_mode,
                          "synthetic_requests":adapter.requests_started,"fake_transport_posts":transport.posts,
                          "model_api_requests":0,"output_token_limit":800,
                          "temporary_ledger_summary":ledger_summary},ensure_ascii=False,indent=2))

    redlines = _redline_suite()
    print(json.dumps({"sample_version":json.loads(dataset.read_text(encoding="utf-8"))["version"],
                      "sample_cases":len(records),"sample_requests_max":MAX_SAMPLE_REQUESTS,
                      "model_api_requests":api_requests,"diagnostics":diagnostic,
                      "outcome_summary":summary,"redline_cases":redlines,
                      "grouped_report":grouped_report(records),"records":records},
                     ensure_ascii=False,indent=2))
    return 0 if redlines["passed"] == redlines["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
