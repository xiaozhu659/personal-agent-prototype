"""Create the deterministic v35 offline development freeze.

This manifest binds the source artifact, projected cases, contract sources and
offline rehearsal result.  It is intentionally not a live-call authorization:
no real Flash adapter or cost ledger is enabled by this module.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from expression_contract import canonical_sha256  # noqa: E402
from run_expression import run_all  # noqa: E402
from source_cases import load_expression_cases  # noqa: E402


ARTIFACTS = HERE / "artifacts"
FREEZE_SCHEMA = "relationship-fitting-room-v35-development-freeze-v1"
BOUND_SOURCES = (
    "expression_contract.py",
    "source_cases.py",
    "offline_ports.py",
    "run_expression.py",
    "freeze_expression.py",
)


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_freeze() -> dict[str, Any]:
    cases, source = load_expression_cases()
    report, summary = run_all()
    action_counts: dict[str, int] = {}
    for case in cases:
        action = case["action_type"]
        action_counts[action] = action_counts.get(action, 0) + 1
    manifest = {
        "schema": FREEZE_SCHEMA,
        "source": source,
        "bound_sources": {
            name: _file_sha256(HERE / name)
            for name in BOUND_SOURCES
        },
        "projected_case_count": len(cases),
        "projected_decision_count": len({
            case["source_decision_id"] for case in cases
        }),
        "projected_cases_sha256": canonical_sha256(cases),
        "action_counts": dict(sorted(action_counts.items())),
        "offline_rehearsal": {
            "report_schema": report["schema"],
            "report_artifact_sha256": report["artifact_sha256"],
            "summary_artifact_sha256": summary["artifact_sha256"],
            "generation_calls": report["generation_calls"],
            "review_calls": report["review_calls"],
            "accepted_count": report["accepted_count"],
            "rejected_count": report["rejected_count"],
            "external_model_calls": 0,
            "offline_fixture_text": True,
            "scripted_reviewer_judges_semantics": False,
        },
        "future_real_validation": {
            "authorized": False,
            "live_execution_enabled": False,
            "flash_adapter_implemented": False,
            "allowed_model_if_separately_authorized": "deepseek-flash",
            "required_generation_calls": len(cases),
            "required_review_calls": len(cases),
            "maximum_requests_for_one_pass": len(cases) * 2,
            "new_explicit_cost_and_scope_authorization_required": True,
        },
        "real_model_calls_executed": 0,
        "api_key_access": False,
        "network_access": False,
        "real_profile_access": False,
        "formal_holdout": False,
    }
    manifest["freeze_sha256"] = canonical_sha256(manifest)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", default=str(ARTIFACTS))
    args = parser.parse_args(argv)
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    manifest = build_freeze()
    (output / "development-freeze-v1.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
