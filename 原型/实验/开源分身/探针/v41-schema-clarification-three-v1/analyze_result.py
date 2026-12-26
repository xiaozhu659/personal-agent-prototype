"""Read-only post-run analysis of the single authorized v41 probe."""

from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import probe_freeze
import run_probe as probe
import v40_protocol as protocol
import v41_protocol as clarified
from model_rules import ModelValidationError
from v22_client import budget_inventory
from v38_cases import context_payload, development_cases


DEFAULT_REPORT = (
    HERE / "artifacts" / "generation-three-20261221T101823124694Z.json"
)
DEFAULT_OUTPUT = HERE / "artifacts" / "post-run-analysis-v1.json"


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _result(call) -> dict:
    try:
        call()
    except ModelValidationError as error:
        return {
            "ok": False,
            "code": getattr(error, "code", None) or "VALIDATION_INVALID",
            "message": str(error),
        }
    return {"ok": True, "code": "OK", "message": ""}


def _component_checks(raw: object, context: dict) -> list[dict]:
    if not isinstance(raw, dict):
        return [{
            "component": "candidate",
            **_result(lambda: protocol._exact_keys(raw, protocol._TOP_KEYS, "CANDIDATE_SHAPE")),
        }]
    checks = []
    direct = raw.get("direct")
    kind = direct.get("kind") if isinstance(direct, dict) else None
    if kind == "unresolved":
        checks.append({
            "component": "direct.unresolved.topic",
            **_result(lambda: protocol._validate_slot(direct.get("topic"), "topic", context)),
        })
        checks_value = direct.get("checks")
        if isinstance(checks_value, list):
            for index, value in enumerate(checks_value, 1):
                checks.append({
                    "component": f"direct.unresolved.check[{index}]",
                    **_result(lambda value=value: protocol._validate_slot(value, "check", context)),
                })
    else:
        checks.append({
            "component": "direct",
            **_result(lambda: protocol._direct(direct, context)),
        })
    support = raw.get("support_bundle")
    if support is not None:
        checks.append({
            "component": "support_bundle",
            **_result(lambda: protocol._judgment(support, context)),
        })
    anchors = raw.get("anchors")
    if isinstance(anchors, list):
        for index, value in enumerate(anchors, 1):
            checks.append({
                "component": f"anchors[{index}]",
                **_result(lambda value=value: protocol._anchor(value, context)),
            })
    next_unit = raw.get("next")
    if isinstance(next_unit, dict) and next_unit.get("kind") == "follow_up":
        checks.append({
            "component": "next.follow_up",
            **_result(lambda: protocol._validate_follow_up(next_unit.get("text"), context)),
        })
    elif next_unit is not None:
        if isinstance(next_unit, dict) and next_unit.get("kind") == "proposal":
            checks.append({
                "component": "next.proposal.action",
                **_result(lambda: protocol._validate_slot(
                    next_unit.get("action"), "action", context
                )),
            })
        checks.append({
            "component": "next",
            **_result(lambda: protocol._next(next_unit, context)),
        })
    return checks


def _shape(raw: object) -> dict:
    if not isinstance(raw, dict):
        return {"top_keys": None, "direct_kind": None}
    direct = raw.get("direct")
    support = raw.get("support_bundle")
    anchors = raw.get("anchors")
    next_unit = raw.get("next")
    return {
        "top_keys": sorted(raw),
        "direct_kind": direct.get("kind") if isinstance(direct, dict) else None,
        "support_kind": (
            support.get("kind") if isinstance(support, dict) else None
        ),
        "anchor_types": [
            item.get("type") if isinstance(item, dict) else None
            for item in anchors
        ] if isinstance(anchors, list) else None,
        "next_kind": (
            next_unit.get("kind") if isinstance(next_unit, dict) else None
        ),
    }


def analyze(report_path: Path = DEFAULT_REPORT, ledger_path: Path | None = None) -> dict:
    report_bytes = report_path.read_bytes()
    report = json.loads(report_bytes.decode("utf-8"))
    frozen = probe_freeze.verify_freeze(probe_freeze.load_freeze())
    cases = {row["id"]: row for row in development_cases()}
    rows = []
    for row in report["rows"]:
        context = context_payload(cases[row["id"]])
        full = _result(lambda row=row, context=context: clarified.validate_candidate(
            deepcopy(row.get("candidate")), context
        ))
        rows.append({
            "id": row["id"],
            "report_candidate_valid": row.get("candidate_valid"),
            "report_candidate_code": row.get("candidate_code"),
            "full_validation": full,
            "observed_shape": _shape(row.get("candidate")),
            "component_checks": _component_checks(row.get("candidate"), context),
            "rendered": row.get("rendered"),
            "answer_trace": row.get("answer_trace"),
        })
    ledger = ledger_path or probe.APPDATA / probe.LEDGER_FILE
    ledger_bytes = ledger.read_bytes()
    ledger_state = json.loads(ledger_bytes.decode("utf-8"))
    request_ids = [item["request_id"] for item in report.get("requests", [])]
    ledger_calls = [
        item for item in ledger_state.get("calls", [])
        if item.get("request_id") in request_ids
    ]
    return {
        "format": "v41-schema-clarification-three-post-run-analysis-v1",
        "read_only_analysis": True,
        "additional_model_calls": 0,
        "authorization_marker": probe.AUTHORIZATION,
        "authorization_consumed": report.get("status") == "completed",
        "rerun_allowed": False,
        "report": {
            "file": report_path.name,
            "bytes": len(report_bytes),
            "sha256": _sha256(report_bytes),
            "status": report.get("status"),
            "plan_matches_probe_freeze": report.get("plan") == frozen["plan"],
        },
        "summary": report.get("summary"),
        "token_totals": {
            "prompt": sum(item.get("prompt_tokens", 0) for item in report.get("requests", [])),
            "completion": sum(item.get("completion_tokens", 0) for item in report.get("requests", [])),
        },
        "cost": {
            "actual_settled_cny": report.get("ledger", {}).get("spent_cny"),
            "conservative_reservation_cny": report["plan"]["conservative_reservation_cny"],
            "run_cap_ceiling_cny": report["plan"]["run_cap_ceiling_cny"],
            "not_a_bill": True,
        },
        "budget": {
            "before": report.get("budget_before"),
            "after_observed": budget_inventory(ledger.parent),
        },
        "ledger": {
            "file": ledger.name,
            "bytes": len(ledger_bytes),
            "sha256": _sha256(ledger_bytes),
            "status": report.get("ledger", {}).get("status"),
            "pending_requests": report.get("ledger", {}).get("pending_requests"),
            "reserved_cny": report.get("ledger", {}).get("reserved_cny"),
            "report_request_ids_match_closed_ledger": (
                len(ledger_calls) == len(request_ids) == 3
                and all(item.get("status") == "settled" for item in ledger_calls)
            ),
        },
        "rows": rows,
        "limits": {
            "synthetic_development_only": True,
            "manual_semantic_review_completed": False,
            "independent_judge": False,
            "formal_holdout": False,
            "host_acceptance_is_not_quality": True,
            "component_checks_are_diagnostic_not_acceptance": True,
            "component_helpers_from_unchanged_v40_host": True,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--ledger", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    result = analyze(args.report, args.ledger)
    encoded = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output is None:
        print(encoded, end="")
        return 0
    with args.output.open("x", encoding="utf-8") as handle:
        handle.write(encoded)
    print(json.dumps({
        "status": "written",
        "output": str(args.output),
        "sha256": _sha256(args.output.read_bytes()),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
