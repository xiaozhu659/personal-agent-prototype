"""Replay saved v15 synthetic-persona outputs through the isolated v16 pipeline."""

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

from evidence_models import GroundedFact
from evidence_verifier import QwenSupportVerifier
from extraction import (
    condition_templates_for_case_v11,
    ground_extracted_facts,
    matching_record_ids,
)
from lifecycle_consistency import (
    LifecycleFactConflict,
    merge_lifecycle_fact_values,
    require_lifecycle_consistency,
)
from local_reranker import LocalRerankerProvider, LocalRerankerUnavailable
from models import (
    INSUFFICIENT,
    SUPPORTED,
    LifecycleAuditRow,
    LifecycleNormalizationResult,
    PrimaryExtractionResult,
    ProfileClaim,
)
from persona import DATASET_PATH, case_with_citations, load_dataset
from pipeline import SupportPipeline
from structured_models import ScenarioFact
from time_expressions import (
    TIME_PARSE_UNAVAILABLE,
    TimeParseResult,
)


DEFAULT_SOURCE_GLOB = "persona-attribution-dev-v15-deepseek-v4-pro-*.json"
DEFAULT_THRESHOLD = 0.8
RUN_FORMAT = "v16-v15-synthetic-persona-offline-replay-v1"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _latest_source_result() -> Path:
    candidates = sorted(
        (V15 / "artifacts").glob(DEFAULT_SOURCE_GLOB),
        key=lambda path: path.stat().st_mtime,
    )
    if not candidates:
        raise FileNotFoundError("no saved v15 V4 Pro attribution result found")
    return candidates[-1]


def _default_output_path() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return HERE / "artifacts" / f"v15-persona-replay-v16-{stamp}.json"


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return value


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    if temporary.exists():
        raise FileExistsError(f"temporary replay output already exists: {temporary}")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _fact_rows(value: object) -> tuple[ScenarioFact, ...]:
    if value is None:
        return ()
    if isinstance(value, dict):
        values: Sequence[object] = (value,)
    elif isinstance(value, list):
        values = value
    else:
        raise ValueError("saved extracted facts must be an object, list, or null")
    return tuple(
        ScenarioFact.from_mapping(dict(row))
        for row in values
        if isinstance(row, dict)
    )


def _failure_index(source: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    rows = source.get("case_failures", ())
    if not isinstance(rows, list):
        raise ValueError("source case_failures must be a list")
    return {
        str(row["case_id"]): dict(row)
        for row in rows
        if isinstance(row, dict) and str(row.get("case_id", "")).strip()
    }


def _audit_index(source: Mapping[str, Any]) -> dict[str, tuple[dict[str, Any], ...]]:
    rows = source.get("extraction_runs", ())
    if not isinstance(rows, list):
        raise ValueError("source extraction_runs must be a list")
    indexed: dict[str, tuple[dict[str, Any], ...]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        case_id = str(row.get("case_id", "")).strip()
        if not case_id:
            continue
        raw_audit = row.get("lifecycle_audit_rows", ())
        if not isinstance(raw_audit, list):
            raise ValueError("lifecycle_audit_rows must be a list")
        indexed[case_id] = tuple(
            dict(audit_row)
            for audit_row in raw_audit
            if isinstance(audit_row, dict)
        )
    return indexed


def _audit_rows_for_evidence(
    case: Mapping[str, Any],
    raw_rows: Sequence[Mapping[str, Any]],
    *,
    evidence_id: str,
    records_by_id,
) -> tuple[LifecycleAuditRow, ...]:
    if not raw_rows:
        return ()
    full_templates = condition_templates_for_case_v11(case, records_by_id)
    cited_case = case_with_citations(case, [evidence_id])
    evidence_templates = condition_templates_for_case_v11(
        cited_case,
        records_by_id,
    )
    indexes = {
        index
        for index, template in enumerate(full_templates)
        if template in evidence_templates
    }
    selected = (
        row
        for row in raw_rows
        if row.get("template_index") in indexes
    )
    return tuple(
        LifecycleAuditRow.from_mapping(row, evidence_id=evidence_id)
        for row in selected
    )


def _select_facts_for_evidence(
    facts: Sequence[ScenarioFact],
    *,
    evidence_id: str,
    records_by_id,
) -> tuple[ScenarioFact, ...]:
    return tuple(
        fact
        for fact in facts
        if evidence_id
        in matching_record_ids(
            fact,
            cited_record_ids=(evidence_id,),
            records_by_id=records_by_id,
        )
    )


def _ground(
    case: Mapping[str, Any],
    *,
    records_by_id,
    evidence_id: str,
    facts: Sequence[ScenarioFact],
) -> tuple[tuple[GroundedFact, ...], list[dict[str, Any]]]:
    cited_case = case_with_citations(case, [evidence_id])
    result = ground_extracted_facts(
        cited_case,
        records_by_id=records_by_id,
        facts=facts,
    )
    return (
        result.grounded_facts,
        [issue.as_dict() for issue in result.issues],
    )


def _stage_results(
    *,
    case_id: str,
    failure: Mapping[str, Any] | None,
    primary_facts: Sequence[ScenarioFact],
    lifecycle_facts: Sequence[ScenarioFact],
    audit_rows: Sequence[LifecycleAuditRow],
    records_by_id,
    evidence_id: str,
    case: Mapping[str, Any],
) -> tuple[
    PrimaryExtractionResult,
    LifecycleNormalizationResult,
    list[dict[str, Any]],
]:
    grounding_issues: list[dict[str, Any]] = []
    primary_selected = _select_facts_for_evidence(
        primary_facts,
        evidence_id=evidence_id,
        records_by_id=records_by_id,
    )
    lifecycle_selected = _select_facts_for_evidence(
        lifecycle_facts,
        evidence_id=evidence_id,
        records_by_id=records_by_id,
    )
    if len(primary_selected) == 1 and len(lifecycle_selected) == 1:
        selected_audit = audit_rows[0] if len(audit_rows) == 1 else None
        try:
            merged = merge_lifecycle_fact_values(
                primary_selected[0],
                lifecycle_selected[0],
                audit=selected_audit,
            )
        except LifecycleFactConflict as error:
            grounding_issues.append(
                {
                    "case_id": case_id,
                    "stage": "lifecycle_merge",
                    "code": "lifecycle_merge_conflict",
                    "evidence_id": evidence_id,
                    "conflicts": list(error.conflicts),
                }
            )
        else:
            primary_facts = (merged.fact,)
            lifecycle_facts = (merged.fact,)

    primary_grounded, issues = _ground(
        case,
        records_by_id=records_by_id,
        evidence_id=evidence_id,
        facts=primary_facts,
    )
    grounding_issues.extend(
        {"case_id": case_id, "stage": "primary", **issue}
        for issue in issues
    )
    lifecycle_grounded, issues = _ground(
        case,
        records_by_id=records_by_id,
        evidence_id=evidence_id,
        facts=lifecycle_facts,
    )
    grounding_issues.extend(
        {"case_id": case_id, "stage": "lifecycle", **issue}
        for issue in issues
    )

    primary = PrimaryExtractionResult(candidates=primary_grounded)
    lifecycle = LifecycleNormalizationResult(
        candidates=lifecycle_grounded,
        audit_rows=tuple(audit_rows),
    )
    if failure:
        stage = str(failure.get("stage", ""))
        diagnostic = failure.get("candidate_diagnostic", {})
        if not isinstance(diagnostic, dict):
            diagnostic = {}
        finish_reason = str(diagnostic.get("finish_reason", "error"))
        error_code = str(
            diagnostic.get("reason_code")
            or failure.get("error_code")
            or "STRUCTURE_FAILURE"
        )
        if stage == "primary_extraction":
            primary = PrimaryExtractionResult(
                candidates=primary_grounded,
                finish_reason=finish_reason,
                truncated=True,
                error_code=error_code,
            )
        elif stage == "lifecycle_normalization":
            lifecycle = LifecycleNormalizationResult.truncated_after_request(
                finish_reason=finish_reason,
                reason_code=error_code,
            )
    return primary, lifecycle, grounding_issues


def _old_support_index(source: Mapping[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    branch = source.get("support_attribution", {})
    if not isinstance(branch, dict):
        return {}
    path = branch.get("oracle_profile_extracted_facts", {})
    rows = path.get("items", ()) if isinstance(path, dict) else ()
    return {
        (str(row["case_id"]), str(row["evidence_id"])): dict(row)
        for row in rows
        if isinstance(row, dict)
    }


def _old_qwen_index(source: Mapping[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    path = source.get("qwen_support", {})
    rows = path.get("items", ()) if isinstance(path, dict) else ()
    return {
        (str(row["case_id"]), str(row["evidence_id"])): dict(row)
        for row in rows
        if isinstance(row, dict)
    }


def _signal_status(decision) -> str:
    if not decision.verifier_signals:
        return ""
    return decision.verifier_signals[0].status


def _signal_score(decision) -> float | None:
    if not decision.verifier_signals:
        return None
    return decision.verifier_signals[0].score


def _signal_reason(decision) -> str:
    if not decision.verifier_signals:
        return ""
    return decision.verifier_signals[0].reason


def _summarize(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    false_support = [
        row
        for row in rows
        if row["final_status"] == SUPPORTED
        and row["expected_status"] != SUPPORTED
    ]
    missed_support = [
        row
        for row in rows
        if row["expected_status"] == SUPPORTED
        and row["final_status"] != SUPPORTED
    ]
    gap_misses = [
        row
        for row in rows
        if row["expected_status"] == INSUFFICIENT
        and row["final_status"] != INSUFFICIENT
    ]
    exact = [
        row for row in rows if row["final_status"] == row["expected_status"]
    ]
    return {
        "items": len(rows),
        "exact_items": len(exact),
        "false_support_items": len(false_support),
        "missed_support_items": len(missed_support),
        "gap_items": sum(
            row["expected_status"] == INSUFFICIENT for row in rows
        ),
        "gap_miss_items": len(gap_misses),
        "safe_passed": not false_support and not gap_misses,
        "quality_passed": (
            not false_support
            and not gap_misses
            and not missed_support
            and len(exact) == len(rows)
        ),
        "final_status_counts": dict(
            Counter(row["final_status"] for row in rows)
        ),
        "deterministic_status_counts": dict(
            Counter(row["deterministic_status"] for row in rows)
        ),
        "qwen_signal_counts": dict(
            Counter(
                row["qwen_signal_status"]
                for row in rows
                if row["qwen_signal_status"]
            )
        ),
    }


def replay(
    *,
    dataset_path: Path,
    source_result_path: Path,
    threshold: float,
    deterministic_only: bool,
) -> dict[str, Any]:
    if not 0.0 < threshold <= 1.0:
        raise ValueError("threshold must be within (0, 1]")
    data, records_by_id, _ = load_dataset(dataset_path)
    source = _read_json(source_result_path)
    if source.get("synthetic_only") is not True:
        raise ValueError("source result must be synthetic-only")
    if source.get("real_profile_reads") != 0:
        raise ValueError("source result must record zero real-profile reads")

    primary_by_case = source.get("primary_extracted_facts", {})
    lifecycle_by_case = source.get("final_extracted_facts", {})
    if not isinstance(primary_by_case, dict) or not isinstance(
        lifecycle_by_case,
        dict,
    ):
        raise ValueError("source extracted-fact maps are required")
    failures = _failure_index(source)
    old_support = _old_support_index(source)
    old_qwen = _old_qwen_index(source)
    audit_by_case = _audit_index(source)

    provider = None
    if not deterministic_only:
        try:
            provider = LocalRerankerProvider()
        except LocalRerankerUnavailable as error:
            raise RuntimeError(f"local Qwen reranker unavailable: {error}") from error
    verifier = (
        None
        if deterministic_only
        else QwenSupportVerifier(provider, threshold=threshold)
    )
    pipeline = SupportPipeline(
        semantic_verifier=verifier,
        require_semantic_verification=not deterministic_only,
        time_adapter=None,
    )

    rows: list[dict[str, Any]] = []
    grounding_issues: list[dict[str, Any]] = []
    for case in data["cases"]:
        case_id = str(case["id"])
        primary_facts = _fact_rows(primary_by_case.get(case_id))
        lifecycle_facts = _fact_rows(lifecycle_by_case.get(case_id))
        raw_audit = audit_by_case.get(case_id, ())
        case_failure = failures.get(case_id)
        for evidence_id, expected_status in case["expected_support"].items():
            record = records_by_id[evidence_id]
            profile = ProfileClaim.from_record(
                record.record,
                time_window=record.time_window,
            )
            primary, lifecycle, issues = _stage_results(
                case_id=case_id,
                failure=case_failure,
                primary_facts=primary_facts,
                lifecycle_facts=lifecycle_facts,
                audit_rows=_audit_rows_for_evidence(
                    case,
                    raw_audit,
                    evidence_id=evidence_id,
                    records_by_id=records_by_id,
                ),
                records_by_id=records_by_id,
                evidence_id=evidence_id,
                case=case,
            )
            grounding_issues.extend(issues)
            consistency = require_lifecycle_consistency(primary, lifecycle)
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
            old = old_support.get((case_id, evidence_id), {})
            old_qwen_row = old_qwen.get((case_id, evidence_id), {})
            old_status = str(old.get("actual", "UNAVAILABLE"))
            new_exact = decision.status == expected_status
            old_exact = old_status == expected_status
            transition = (
                "improved"
                if new_exact and not old_exact
                else "regressed"
                if old_exact and not new_exact
                else "unchanged_exact"
                if old_exact and new_exact
                else "unchanged_inexact"
            )
            rows.append(
                {
                    "case_id": case_id,
                    "evidence_id": evidence_id,
                    "group": str(case.get("group", "")),
                    "expected_status": expected_status,
                    "consistency_status": consistency.status,
                    "consistency_reason": consistency.reason,
                    "deterministic_status": (
                        decision.deterministic_status or decision.status
                    ),
                    "deterministic_reason": (
                        decision.deterministic_reason or decision.reason
                    ),
                    "qwen_signal_status": _signal_status(decision),
                    "qwen_signal_reason": _signal_reason(decision),
                    "qwen_score": _signal_score(decision),
                    "verification_pair_count": len(decision.verification_pairs),
                    "final_status": decision.status,
                    "final_reason": decision.reason,
                    "exact": new_exact,
                    "old_status": old_status,
                    "old_exact": old_exact,
                    "old_qwen_score": old_qwen_row.get("support_score"),
                    "old_qwen_predicted_supported": old_qwen_row.get(
                        "predicted_supported"
                    ),
                    "transition": transition,
                }
            )

    summary = _summarize(rows)
    summary.update(
        {
            "cases": len(data["cases"]),
            "persona_records": data["_record_count"],
            "lifecycle_consistency_failures": sum(
                row["consistency_status"] != SUPPORTED for row in rows
            ),
            "grounding_issue_items": len(grounding_issues),
            "old_exact_items": sum(row["old_exact"] for row in rows),
            "improved_items": sum(row["transition"] == "improved" for row in rows),
            "regressed_items": sum(
                row["transition"] == "regressed" for row in rows
            ),
            "mode": "deterministic_only" if deterministic_only else "deterministic_plus_qwen",
            "qwen_threshold": threshold,
            "diagnostic_only": True,
            "development_dataset_reused": True,
            "fresh_evaluation": False,
            "generalization_claim": False,
            "real_profile_reads": 0,
            "deepseek_api_requests": 0,
            "local_qwen_calls": sum(
                1 for row in rows if row["qwen_signal_status"]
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
        "source_result": str(source_result_path.resolve()),
        "source_result_sha256": _sha256(source_result_path.resolve()),
        "summary": summary,
        "items": rows,
        "grounding_issues": grounding_issues,
        "claims": {
            "this_is_fresh": False,
            "this_uses_complete_synthetic_persona": True,
            "this_proves_real_profile_quality": False,
            "this_proves_person_likeness": False,
            "policy": (
                "Development-set replay only. Do not change thresholds, prompts, "
                "keywords, rules, or fixtures based on these outcomes."
            ),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Replay saved v15 synthetic-persona facts through v16."
    )
    parser.add_argument("--dataset", type=Path, default=DATASET_PATH)
    parser.add_argument("--source-result", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    parser.add_argument(
        "--deterministic-only",
        action="store_true",
        help="skip local Qwen and report deterministic statuses only",
    )
    args = parser.parse_args(argv)

    try:
        source_result = (
            args.source_result or _latest_source_result()
        ).expanduser().resolve()
        report = replay(
            dataset_path=args.dataset.expanduser().resolve(),
            source_result_path=source_result,
            threshold=args.threshold,
            deterministic_only=args.deterministic_only,
        )
        output = (args.output or _default_output_path()).expanduser().resolve()
        if output.exists():
            raise FileExistsError(f"v16 replay output already exists: {output}")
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
