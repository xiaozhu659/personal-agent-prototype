"""Read-only comparison of the one v39 probe against its consumed v38 probe."""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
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

from model_rules import ModelValidationError
from v38_cases import context_payload, development_cases
from v39_naturalness import EXPLANATORY_TYPES, diagnose_candidate
from v39_protocol import validate_candidate


DEFAULT_CURRENT = (
    HERE / "artifacts" / "generation-three-20261221T090942534344Z.json"
)
DEFAULT_PREVIOUS = (
    SHARED / "探针" / "v38-generation-three-v1" / "artifacts"
    / "generation-three-20261219T032435526625Z.json"
)


def _shape(row: dict) -> dict:
    claims = (row.get("candidate") or {}).get("claims", [])
    counts = Counter(
        claim.get("type") for claim in claims if isinstance(claim, dict)
    )
    return {
        "candidate_valid": row.get("candidate_valid"),
        "candidate_code": row.get("candidate_code"),
        "total_claims": len(claims),
        "claim_types": dict(sorted(counts.items())),
        "explanatory_claims": sum(
            counts.get(kind, 0) for kind in EXPLANATORY_TYPES
        ),
        "general_norm_claims": counts.get("general_norm_text", 0),
        "rendered_chars": len(row.get("rendered") or ""),
    }


def _validation_error(candidate: dict, context: dict) -> dict | None:
    try:
        validate_candidate(candidate, context)
    except ModelValidationError as error:
        return {
            "code": getattr(error, "code", None) or "VALIDATION_INVALID",
            "message": str(error),
        }
    return None


def analyze(current_path: Path, previous_path: Path) -> dict:
    current_bytes = current_path.read_bytes()
    previous_bytes = previous_path.read_bytes()
    current = json.loads(current_bytes.decode("utf-8"))
    previous = json.loads(previous_bytes.decode("utf-8"))
    old_by_id = {row["id"]: row for row in previous["rows"]}
    cases = {row["id"]: row for row in development_cases()}
    comparisons = []
    for row in current["rows"]:
        old = old_by_id[row["id"]]
        context = context_payload(cases[row["id"]])
        current_shape = _shape(row)
        old_shape = _shape(old)
        current_diagnostic = (
            diagnose_candidate(row["candidate"], context)
            if row.get("candidate_valid") is True else None
        )
        old_diagnostic = (
            diagnose_candidate(old["candidate"], context)
            if old.get("candidate_valid") is True else None
        )
        comparisons.append({
            "id": row["id"],
            "v38_probe": {
                **old_shape,
                "validation_error": _validation_error(old["candidate"], context),
                "naturalness_attention_codes": (
                    old_diagnostic["attention_codes"] if old_diagnostic else None
                ),
            },
            "v39_probe": {
                **current_shape,
                "validation_error": _validation_error(row["candidate"], context),
                "naturalness_attention_codes": (
                    current_diagnostic["attention_codes"]
                    if current_diagnostic else None
                ),
            },
        })
    return {
        "format": "v39-answer-organization-probe-analysis-v1",
        "read_only_reanalysis": True,
        "additional_model_calls": 0,
        "current_report": {
            "file": current_path.name,
            "bytes": len(current_bytes),
            "sha256": hashlib.sha256(current_bytes).hexdigest(),
        },
        "previous_report": {
            "file": previous_path.name,
            "bytes": len(previous_bytes),
            "sha256": hashlib.sha256(previous_bytes).hexdigest(),
        },
        "current_status": current["status"],
        "current_summary": current["summary"],
        "current_ledger": current["ledger"],
        "token_totals": {
            "prompt": sum(row["prompt_tokens"] for row in current["requests"]),
            "completion": sum(
                row["completion_tokens"] for row in current["requests"]
            ),
        },
        "comparisons": comparisons,
        "limits": {
            "semantic_review_calls": 0,
            "independent_quality_measurement": False,
            "formal_holdout": False,
            "host_acceptance_is_not_naturalness": True,
            "diagnostic_clear_does_not_rule_out_semantic_repetition": True,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current", type=Path, default=DEFAULT_CURRENT)
    parser.add_argument("--previous", type=Path, default=DEFAULT_PREVIOUS)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    result = analyze(args.current, args.previous)
    encoded = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output is None:
        print(encoded, end="")
        return 0
    with args.output.open("xb") as handle:
        handle.write(encoded.encode("utf-8"))
    digest = hashlib.sha256(args.output.read_bytes()).hexdigest()
    print(json.dumps({
        "status": "written",
        "output": str(args.output),
        "sha256": digest,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
