"""Run the isolated v16 contract-development fixture without external APIs."""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence


HERE = Path(__file__).resolve().parent
OPEN_AGENT = HERE.parent
V8 = OPEN_AGENT / "v8"
V9 = OPEN_AGENT / "v9"
V10 = OPEN_AGENT / "v10"
V11 = OPEN_AGENT / "v11"
V15 = OPEN_AGENT / "v15"
PROTOTYPE = HERE.parents[2]
for path in (PROTOTYPE, V8, V9, V10, V11, V15, HERE):
    sys.path.insert(0, str(path))

from evidence_models import EvidenceSpan, GroundedFact
from evidence_verifier import (
    DEFAULT_QWEN_SUPPORT_THRESHOLD,
    QwenSupportVerifier,
    evaluate_deterministic_claim_support,
)
from extraction import ground_extracted_facts
from dev_fixture import DATASET_PATH, load_dataset
from diagnose_support_protocol import build_pairs as build_semantic_pairs
from local_reranker import LocalRerankerProvider, LocalRerankerUnavailable
from models import (
    INSUFFICIENT,
    SUPPORTED,
    LifecycleNormalizationResult,
    PrimaryExtractionResult,
    ProfileClaim,
)
from pipeline import SupportPipeline
from semantic_judgment import (
    PrecomputedFieldSemanticVerifier,
    SemanticFieldJudgment,
    semantic_fact_id,
)
from structured_models import ScenarioFact
from time_expressions import TIME_PARSE_UNAVAILABLE, TimeParseResult


RUN_FORMAT = "v16-contract-development-run-v1"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _default_output_path() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return HERE / "artifacts" / f"contract-dev-v16-{stamp}.json"


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    if temporary.exists():
        raise FileExistsError(f"temporary development output exists: {temporary}")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _load_cached_semantic_judgments(
    report_path: Path,
    *,
    dataset_path: Path,
) -> dict[str, SemanticFieldJudgment]:
    """Load one already validated batch without making another API request."""
    raw = json.loads(report_path.read_text(encoding="utf-8"))
    if (
        not isinstance(raw, dict)
        or raw.get("format") != "v16-strict-semantic-judge-diagnostic-v1"
        or raw.get("synthetic_only") is not True
        or raw.get("dataset_sha256") != _sha256(dataset_path.resolve())
    ):
        raise ValueError("semantic report provenance is invalid")
    summary = raw.get("summary")
    if (
        not isinstance(summary, dict)
        or summary.get("false_accept_items") != 0
        or summary.get("missed_support_items") != 0
    ):
        raise ValueError("semantic report did not pass its diagnostic gates")
    items = raw.get("items")
    if not isinstance(items, list):
        raise ValueError("semantic report items are missing")
    judgments_by_id: dict[str, SemanticFieldJudgment] = {}
    for row in items:
        if not isinstance(row, dict):
            raise ValueError("semantic report item is invalid")
        row_id = row.get("id")
        if not isinstance(row_id, str) or not row_id or row_id in judgments_by_id:
            raise ValueError("semantic report IDs are invalid")
        mismatched = row.get("mismatched_fields")
        if (
            not isinstance(mismatched, list)
            or any(not isinstance(field, str) for field in mismatched)
        ):
            raise ValueError("semantic report mismatch fields are invalid")
        judgments_by_id[row_id] = SemanticFieldJudgment(
            row_id=row_id,
            verdict=row.get("verdict"),
            mismatched_fields=tuple(mismatched),
            support_quote=row.get("support_quote", ""),
            reason=row.get("reason", ""),
        )
    supported_pairs = {
        pair.row_id: pair
        for pair in build_semantic_pairs(dataset_path)
        if pair.expectation == "supported"
    }
    if not supported_pairs or set(supported_pairs) - set(judgments_by_id):
        raise ValueError("semantic report does not cover every supported pair")
    return {
        semantic_fact_id(
            supported_pairs[row_id].quote,
            supported_pairs[row_id].fact,
        ): judgments_by_id[row_id]
        for row_id in supported_pairs
    }


def _case_with_evidence(case: Mapping[str, Any], evidence_id: str) -> dict[str, Any]:
    updated = dict(case)
    updated["draft"] = {
        "claims": [
            {
                "text": "核验当前场景是否支持这条画像记录。",
                "evidence_ids": [evidence_id],
                "uncertainty": "",
                "commitment": False,
            }
        ],
        "follow_up": None,
    }
    return updated


def _ground_case(
    case: Mapping[str, Any],
    *,
    records_by_id,
) -> tuple[tuple[GroundedFact, ...], list[dict[str, Any]]]:
    facts = tuple(
        ScenarioFact.from_mapping(row)
        for row in case["scenario_facts"]
    )
    evidence_ids = tuple(case["required_evidence_ids"])
    grounded_case = (
        case
        if tuple(
            evidence_id
            for claim in case["draft"]["claims"]
            for evidence_id in claim["evidence_ids"]
        ) == evidence_ids
        else _case_with_evidence(case, evidence_ids[0])
    )
    result = ground_extracted_facts(
        grounded_case,
        records_by_id=records_by_id,
        facts=facts,
    )
    return (
        result.grounded_facts,
        [issue.as_dict() for issue in result.issues],
    )


def _probe_grounded(
    probe: Mapping[str, Any],
    *,
    records_by_id,
) -> tuple[tuple[GroundedFact, ...], list[dict[str, Any]]]:
    facts = tuple(
        ScenarioFact.from_mapping(row)
        for row in probe["facts"]
    )
    quote = facts[0].source_span if len(facts) == 1 else facts[0].source_span
    case = {
        "id": str(probe["id"]),
        "question": quote,
        "required_evidence_ids": [probe["entry_id"]],
        "scenario_facts": list(probe["facts"]),
        "draft": {
            "claims": [
                {
                    "text": "核验条件探针。",
                    "evidence_ids": [probe["entry_id"]],
                    "uncertainty": "",
                    "commitment": False,
                }
            ],
            "follow_up": None,
        },
    }
    result = ground_extracted_facts(
        case,
        records_by_id=records_by_id,
        facts=facts,
    )
    return (
        result.grounded_facts,
        [issue.as_dict() for issue in result.issues],
    )


def _summary(
    case_rows: Sequence[Mapping[str, Any]],
    probe_rows: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    false_support = [
        row
        for row in case_rows
        if row["final_status"] == SUPPORTED
        and row["expected_status"] != SUPPORTED
    ]
    missed_support = [
        row
        for row in case_rows
        if row["expected_status"] == SUPPORTED
        and row["final_status"] != SUPPORTED
    ]
    gap_misses = [
        row
        for row in case_rows
        if row["expected_status"] == INSUFFICIENT
        and row["final_status"] != INSUFFICIENT
    ]
    exact = [
        row
        for row in case_rows
        if row["final_status"] == row["expected_status"]
    ]
    probe_exact = [
        row
        for row in probe_rows
        if row["actual_status"] == row["expected_status"]
    ]
    return {
        "items": len(case_rows),
        "exact_items": len(exact),
        "false_support_items": len(false_support),
        "missed_support_items": len(missed_support),
        "gap_items": sum(
            row["expected_status"] == INSUFFICIENT for row in case_rows
        ),
        "gap_miss_items": len(gap_misses),
        "condition_probes": len(probe_rows),
        "condition_probe_exact": len(probe_exact),
        "safe_passed": not false_support and not gap_misses,
        "quality_passed": (
            not false_support
            and not gap_misses
            and not missed_support
            and len(exact) == len(case_rows)
        ),
        "final_status_counts": dict(
            Counter(row["final_status"] for row in case_rows)
        ),
        "deterministic_status_counts": dict(
            Counter(row["deterministic_status"] for row in case_rows)
        ),
        "qwen_signal_counts": dict(
            Counter(
                row["qwen_signal_status"]
                for row in case_rows
                if "qwen" in row["verifier_model_id"]
            )
        ),
        "semantic_signal_counts": dict(
            Counter(
                row["verifier_signal_status"]
                for row in case_rows
                if "deepseek" in row["verifier_model_id"]
            )
        ),
    }


def run(
    *,
    dataset_path: Path,
    deterministic_only: bool,
    threshold: float,
    semantic_judgments: Mapping[str, SemanticFieldJudgment] | None = None,
) -> dict[str, Any]:
    if not 0.0 < threshold <= 1.0:
        raise ValueError("threshold must be within (0, 1]")
    data, records_by_id, reuse_issues = load_dataset(dataset_path)
    if reuse_issues:
        raise ValueError("v16 fixture did not pass the reuse guard")

    provider = None
    if semantic_judgments is not None:
        verifier = PrecomputedFieldSemanticVerifier(semantic_judgments)
    elif not deterministic_only:
        try:
            provider = LocalRerankerProvider()
        except LocalRerankerUnavailable as error:
            raise RuntimeError(f"local Qwen reranker unavailable: {error}") from error
        verifier = QwenSupportVerifier(provider, threshold=threshold)
    else:
        verifier = None
    semantic_required = not deterministic_only or semantic_judgments is not None
    pipeline = SupportPipeline(
        semantic_verifier=verifier,
        require_semantic_verification=semantic_required,
        time_adapter=None,
    )

    case_rows: list[dict[str, Any]] = []
    probe_rows: list[dict[str, Any]] = []
    grounding_issues: list[dict[str, Any]] = []
    for case in data["cases"]:
        grounded, issues = _ground_case(case, records_by_id=records_by_id)
        grounding_issues.extend(
            {"case_id": case["id"], **issue} for issue in issues
        )
        primary = PrimaryExtractionResult(candidates=grounded)
        lifecycle = LifecycleNormalizationResult(candidates=grounded)
        for evidence_id, expected_status in case["expected_support"].items():
            profile = ProfileClaim.from_record(
                records_by_id[evidence_id].record,
                time_window=records_by_id[evidence_id].time_window,
            )
            decision = pipeline.evaluate_claim(
                question=str(case["question"]),
                profile=profile,
                primary=primary,
                lifecycle=lifecycle,
                sources={"scene": str(case["question"])},
                timezone=case.get("timezone"),
                time_parse=TimeParseResult(
                    TIME_PARSE_UNAVAILABLE,
                    "offline_time_adapter_not_configured",
                ),
            )
            signal = (
                decision.verifier_signals[0]
                if decision.verifier_signals
                else None
            )
            case_rows.append(
                {
                    "case_id": case["id"],
                    "evidence_id": evidence_id,
                    "group": case.get("group", ""),
                    "expected_status": expected_status,
                    "deterministic_status": (
                        decision.deterministic_status or decision.status
                    ),
                    "deterministic_reason": (
                        decision.deterministic_reason or decision.reason
                    ),
                    "qwen_signal_status": signal.status if signal else "",
                    "qwen_signal_reason": signal.reason if signal else "",
                    "qwen_score": signal.score if signal else None,
                    "verifier_signal_status": signal.status if signal else "",
                    "verifier_signal_reason": signal.reason if signal else "",
                    "verifier_model_id": signal.model_id if signal else "",
                    "final_status": decision.status,
                    "final_reason": decision.reason,
                    "exact": decision.status == expected_status,
                }
            )

    for probe in data["condition_probes"]:
        grounded, issues = _probe_grounded(
            probe,
            records_by_id=records_by_id,
        )
        grounding_issues.extend(
            {"case_id": probe["id"], **issue} for issue in issues
        )
        record = records_by_id[probe["entry_id"]]
        profile = ProfileClaim.from_record(
            record.record,
            time_window=record.time_window,
        )
        result = evaluate_deterministic_claim_support(
            profile,
            grounded,
            sources={
                "scene": (
                    str(probe["facts"][0]["source_span"])
                    if probe["facts"]
                    else ""
                )
            },
            timezone="Asia/Shanghai",
        )
        actual = {
            "holds": "SUPPORTED",
            "fails": "CONTRADICTED",
            "unknown": "INSUFFICIENT",
        }.get(result.status, result.status)
        expected = {
            "holds": "SUPPORTED",
            "fails": "CONTRADICTED",
            "unknown": "INSUFFICIENT",
        }[probe["expected"]]
        probe_rows.append(
            {
                "probe_id": probe["id"],
                "entry_id": probe["entry_id"],
                "expected_status": expected,
                "actual_status": actual,
                "reason": result.reason,
                "exact": actual == expected,
            }
        )

    summary = _summary(case_rows, probe_rows)
    summary.update(
        {
            "cases": len(data["cases"]),
            "persona_records": data["_record_count"],
            "source_bound_facts": data["_source_bound_fact_count"],
            "grounding_issue_items": len(grounding_issues),
            "mode": (
                "deterministic_plus_deepseek_semantic_cached"
                if semantic_judgments is not None
                else (
                    "deterministic_only"
                    if deterministic_only
                    else "deterministic_plus_qwen"
                )
            ),
            "qwen_threshold": threshold,
            "diagnostic_only": True,
            "fresh_evaluation": False,
            "development_dataset_reused": True,
            "generalization_claim": False,
            "real_profile_reads": 0,
            "deepseek_api_requests": 0,
            "local_qwen_calls": sum(
                bool(row["qwen_signal_status"])
                for row in case_rows
                if semantic_judgments is None
            ),
            "cached_semantic_judgments": (
                len(semantic_judgments)
                if semantic_judgments is not None
                else 0
            ),
        }
    )
    return {
        "format": RUN_FORMAT,
        "completed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "synthetic_only": True,
        "real_profile_reads": 0,
        "dataset": str(dataset_path.resolve()),
        "dataset_sha256": _sha256(dataset_path.resolve()),
        "summary": summary,
        "items": case_rows,
        "condition_probes": probe_rows,
        "grounding_issues": grounding_issues,
        "claims": {
            "this_is_fresh": False,
            "this_uses_complete_synthetic_persona": True,
            "this_proves_real_profile_quality": False,
            "this_proves_person_likeness": False,
            "policy": (
                "Development-set diagnostic only. Do not add case-specific "
                "keywords, thresholds, fixed answers, or rewrite fixture "
                "outcomes after observing this run."
            ),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the isolated v16 synthetic contract-development set."
    )
    parser.add_argument("--dataset", type=Path, default=DATASET_PATH)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--local-qwen",
        action="store_true",
        help="run the local Qwen support verifier; never calls DeepSeek",
    )
    parser.add_argument(
        "--semantic-report",
        type=Path,
        help=(
            "replay a validated v16 strict semantic judge report without "
            "another API request"
        ),
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=DEFAULT_QWEN_SUPPORT_THRESHOLD,
    )
    args = parser.parse_args(argv)
    if args.local_qwen and args.semantic_report is not None:
        parser.error("--local-qwen and --semantic-report are mutually exclusive")

    try:
        dataset_path = args.dataset.expanduser().resolve()
        semantic_judgments = (
            _load_cached_semantic_judgments(
                args.semantic_report.expanduser().resolve(),
                dataset_path=dataset_path,
            )
            if args.semantic_report is not None
            else None
        )
        report = run(
            dataset_path=dataset_path,
            deterministic_only=(
                not args.local_qwen and semantic_judgments is None
            ),
            threshold=args.threshold,
            semantic_judgments=semantic_judgments,
        )
        output = (args.output or _default_output_path()).expanduser().resolve()
        if output.exists():
            raise FileExistsError(f"v16 development output already exists: {output}")
        _write_json_atomic(output, report)
    except Exception as error:
        print(
            json.dumps(
                {
                    "status": "failed_closed",
                    "error_type": type(error).__name__,
                    "error_message": str(error)[:1000],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1

    print(
        json.dumps(
            {
                "status": "completed",
                "output": str(output),
                "summary": report["summary"],
                "claims": report["claims"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
