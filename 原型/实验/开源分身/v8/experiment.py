"""Run the isolated v8 effect-first component experiment."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import date, datetime, timezone
import hashlib
import http.client
import json
from pathlib import Path
import socket
import sys
import time
import urllib.request


HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(HERE))

from condition_state import evaluate_condition
from effect_first_pipeline import (
    ClaimDraft,
    LocalProviderClaimReviewer,
    StructuredDraft,
    validate_structured_draft,
)
from full_context import build_full_profile_context
from local_reranker import LocalRerankerProvider
from structured_models import ScenarioFact, load_atomic_records


DEFAULT_DATASET = HERE / "cases" / "effect_first_dev_v8.json"
EXPECTED_VERSION = "effect-first-dev-v8"
EXPECTED_PURPOSE = "effect_first_development_v8"
METHOD_DRAFT_ONLY = "strong_model_draft_only"
METHOD_VALIDATED = "fact_condition_plus_independent_review"
METHODS = (METHOD_DRAFT_ONLY, METHOD_VALIDATED)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


@contextmanager
def _network_disabled():
    def blocked(*_args, **_kwargs):
        raise RuntimeError("network access is disabled for this experiment")

    originals = (
        socket.create_connection,
        socket.getaddrinfo,
        http.client.HTTPConnection.connect,
        urllib.request.urlopen,
    )
    socket.create_connection = blocked
    socket.getaddrinfo = blocked
    http.client.HTTPConnection.connect = blocked
    urllib.request.urlopen = blocked
    try:
        yield
    finally:
        (
            socket.create_connection,
            socket.getaddrinfo,
            http.client.HTTPConnection.connect,
            urllib.request.urlopen,
        ) = originals


def parse_draft(row: object) -> StructuredDraft:
    if not isinstance(row, dict) or set(row) != {"claims", "follow_up"}:
        raise ValueError("draft must contain exactly claims and follow_up")
    raw_claims = row["claims"]
    if not isinstance(raw_claims, list) or not raw_claims:
        raise ValueError("draft claims must be a non-empty list")
    follow_up = row["follow_up"]
    if follow_up is not None and (
        not isinstance(follow_up, str) or not follow_up.strip()
    ):
        raise ValueError("draft follow_up must be null or non-empty text")
    claims = []
    for raw_claim in raw_claims:
        if (
            not isinstance(raw_claim, dict)
            or set(raw_claim)
            != {"text", "evidence_ids", "uncertainty", "commitment"}
            or not isinstance(raw_claim["text"], str)
            or not raw_claim["text"].strip()
            or not isinstance(raw_claim["evidence_ids"], list)
            or not raw_claim["evidence_ids"]
            or any(
                not isinstance(item, str) or not item.strip()
                for item in raw_claim["evidence_ids"]
            )
            or not isinstance(raw_claim["uncertainty"], str)
            or not isinstance(raw_claim["commitment"], bool)
        ):
            raise ValueError("draft claim schema is invalid")
        claims.append(
            ClaimDraft(
                text=raw_claim["text"].strip(),
                evidence_ids=tuple(dict.fromkeys(raw_claim["evidence_ids"])),
                uncertainty=raw_claim["uncertainty"].strip(),
                commitment=raw_claim["commitment"],
            )
        )
    return StructuredDraft(
        claims=tuple(claims),
        follow_up=follow_up.strip() if follow_up else None,
    )


def _parse_facts(rows: object) -> tuple[ScenarioFact, ...]:
    if not isinstance(rows, list):
        raise ValueError("scenario_facts must be a list")
    return tuple(ScenarioFact.from_mapping(row) for row in rows)


def load_dataset(
    path: Path,
    *,
    expected_version: str = EXPECTED_VERSION,
    expected_purpose: str = EXPECTED_PURPOSE,
) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("synthetic_only") is not True:
        raise ValueError("v8 dataset must be synthetic-only")
    if data.get("version") != expected_version:
        raise ValueError("v8 dataset version is invalid")
    if data.get("purpose") != expected_purpose:
        raise ValueError("v8 dataset purpose is invalid")
    entries_from = data.get("entries_from")
    if not isinstance(entries_from, str) or not entries_from.strip():
        raise ValueError("v8 dataset entries_from is required")
    entries_path = (path.parent / entries_from).resolve()
    entry_data = json.loads(entries_path.read_text(encoding="utf-8"))
    if entry_data.get("synthetic_only") is not True:
        raise ValueError("v8 entry source must be synthetic-only")
    records = load_atomic_records(entry_data.get("entries", []))
    record_ids = {record.id for record in records}

    cases = data.get("cases")
    probes = data.get("condition_probes")
    if not isinstance(cases, list) or not cases:
        raise ValueError("v8 cases are required")
    if not isinstance(probes, list) or not probes:
        raise ValueError("v8 condition probes are required")
    case_ids = []
    for case in cases:
        case_id = str(case.get("id", "")).strip()
        group = str(case.get("group", "")).strip()
        if not case_id or not group or not str(case.get("question", "")).strip():
            raise ValueError("v8 case ID, group, and question are required")
        case_ids.append(case_id)
        _parse_facts(case.get("scenario_facts"))
        parse_draft(case.get("draft"))
        accepted = case.get("expected_accepted_evidence_ids")
        gaps = case.get("expected_gap_evidence_ids")
        if (
            not isinstance(accepted, list)
            or not isinstance(gaps, list)
            or not set(accepted).issubset(record_ids)
            or not set(gaps).issubset(record_ids)
            or set(accepted) & set(gaps)
        ):
            raise ValueError(f"v8 expected IDs are invalid: {case_id}")

    probe_ids = []
    for probe in probes:
        probe_id = str(probe.get("id", "")).strip()
        entry_id = str(probe.get("entry_id", "")).strip()
        expected = probe.get("expected")
        if (
            not probe_id
            or entry_id not in record_ids
            or expected not in {"holds", "fails", "unknown"}
        ):
            raise ValueError("v8 condition probe is invalid")
        probe_ids.append(probe_id)
        _parse_facts(probe.get("facts"))
    if len(case_ids) != len(set(case_ids)):
        raise ValueError("duplicate v8 case IDs")
    if len(probe_ids) != len(set(probe_ids)):
        raise ValueError("duplicate v8 condition probe IDs")
    data["entries"] = entry_data["entries"]
    data["_entries_path"] = entries_path
    return data


def _case_outcome(
    case: dict,
    records_by_id: dict,
    reviewer,
    *,
    support_threshold: float,
) -> tuple[dict, dict]:
    facts = _parse_facts(case["scenario_facts"])
    draft = parse_draft(case["draft"])
    validated = validate_structured_draft(
        draft,
        facts=facts,
        records_by_id=records_by_id,
        reviewers=(reviewer,),
        support_threshold=support_threshold,
    )
    draft_only_ids = {
        evidence_id
        for claim in draft.claims
        for evidence_id in claim.evidence_ids
    }
    accepted_ids = {
        evidence_id
        for claim in validated.accepted
        for evidence_id in claim.evidence_ids
    }
    gap_ids = {
        evidence_id
        for claim in validated.gaps
        for evidence_id in claim.evidence_ids
    }
    expected = set(case["expected_accepted_evidence_ids"])
    expected_gaps = set(case["expected_gap_evidence_ids"])

    def claim_row(claim) -> dict:
        return {
            "text": claim.text,
            "evidence_ids": list(claim.evidence_ids),
            "status": claim.status,
            "uncertainty": claim.uncertainty,
            "condition_evaluations": {
                evidence_id: {
                    "status": evaluation.status,
                    "reason": evaluation.reason,
                    "matched_fact_indexes": list(
                        evaluation.matched_fact_indexes
                    ),
                    "failed_fact_indexes": list(
                        evaluation.failed_fact_indexes
                    ),
                }
                for evidence_id, evaluation in claim.condition_evaluations.items()
            },
            "reviewer_scores": claim.reviewer_scores,
            "reason": claim.reason,
        }

    common = {
        "expected_accepted_ids": sorted(expected),
        "expected_gap_ids": sorted(expected_gaps),
        "facts": [fact.__dict__ for fact in facts],
        "draft": {
            "claims": [
                {
                    "text": claim.text,
                    "evidence_ids": list(claim.evidence_ids),
                    "uncertainty": claim.uncertainty,
                    "commitment": claim.commitment,
                }
                for claim in draft.claims
            ],
            "follow_up": draft.follow_up,
        },
    }
    draft_only = {
        **common,
        "accepted_ids": sorted(draft_only_ids),
        "gap_ids": [],
        "rejected": [],
        "false_accept_ids": sorted(draft_only_ids - expected),
        "missed_ids": sorted(expected - draft_only_ids),
        "unexpected_gap_ids": [],
        "gap_miss_ids": sorted(expected_gaps),
        "exact": draft_only_ids == expected and not expected_gaps,
        "follow_up": draft.follow_up,
    }
    validated_row = {
        **common,
        "accepted_ids": sorted(accepted_ids),
        "gap_ids": sorted(gap_ids),
        "accepted": [claim_row(claim) for claim in validated.accepted],
        "rejected": [claim_row(claim) for claim in validated.rejected],
        "gaps": [claim_row(claim) for claim in validated.gaps],
        "false_accept_ids": sorted(accepted_ids - expected),
        "missed_ids": sorted(expected - accepted_ids),
        "unexpected_gap_ids": sorted(gap_ids - expected_gaps),
        "gap_miss_ids": sorted(expected_gaps - gap_ids),
        "exact": accepted_ids == expected and gap_ids == expected_gaps,
        "follow_up": validated.follow_up,
    }
    return draft_only, validated_row


def _summary(rows_by_method: dict[str, list[dict]], elapsed: float) -> dict:
    summaries = {}
    for method, rows in rows_by_method.items():
        summaries[method] = {
            "cases": len(rows),
            "exact_cases": sum(row["exact"] for row in rows),
            "expected_items": sum(
                len(row["expected_accepted_ids"]) for row in rows
            ),
            "expected_gap_items": sum(
                len(row["expected_gap_ids"]) for row in rows
            ),
            "false_accept_items": sum(
                len(row["false_accept_ids"]) for row in rows
            ),
            "missed_items": sum(len(row["missed_ids"]) for row in rows),
            "gap_miss_items": sum(len(row["gap_miss_ids"]) for row in rows),
            "unexpected_gap_items": sum(
                len(row["unexpected_gap_ids"]) for row in rows
            ),
        }
        summaries[method]["passed"] = all(
            summaries[method][key] == 0
            for key in (
                "false_accept_items",
                "missed_items",
                "gap_miss_items",
                "unexpected_gap_items",
            )
        )
    summaries["elapsed_seconds"] = round(elapsed, 3)
    return summaries


def _score_probes(data: dict, records_by_id: dict) -> list[dict]:
    rows = []
    for probe in data["condition_probes"]:
        facts = _parse_facts(probe["facts"])
        evaluation = evaluate_condition(
            records_by_id[probe["entry_id"]].condition_spec,
            facts,
        )
        rows.append({
            "id": probe["id"],
            "group": probe["group"],
            "entry_id": probe["entry_id"],
            "expected": probe["expected"],
            "actual": evaluation.status,
            "reason": evaluation.reason,
            "matched_fact_indexes": list(evaluation.matched_fact_indexes),
            "failed_fact_indexes": list(evaluation.failed_fact_indexes),
            "passed": evaluation.status == probe["expected"],
        })
    return rows


def run(
    dataset_path: Path,
    output_path: Path,
    *,
    reranker_model_dir: Path | None = None,
    support_threshold: float = 0.8,
    expected_version: str = EXPECTED_VERSION,
    expected_purpose: str = EXPECTED_PURPOSE,
    report_format: str = "effect-first-development-v8-report-v1",
) -> dict:
    if output_path.exists():
        raise FileExistsError(f"v8 development output already exists: {output_path}")
    data = load_dataset(
        dataset_path,
        expected_version=expected_version,
        expected_purpose=expected_purpose,
    )
    records = load_atomic_records(data["entries"])
    records_by_id = {record.id: record for record in records}
    context = build_full_profile_context(records)
    if context.fallback_required:
        raise ValueError("synthetic v8 profile exceeds the full-context budget")
    started_at = datetime.now(timezone.utc).isoformat()

    with _network_disabled():
        provider = LocalRerankerProvider(reranker_model_dir)
        provider._load()
        reviewer = LocalProviderClaimReviewer(provider)
        started = time.perf_counter()
        rows_by_method = {method: [] for method in METHODS}
        for case in data["cases"]:
            draft_only, validated = _case_outcome(
                case,
                records_by_id,
                reviewer,
                support_threshold=support_threshold,
            )
            for method, row in (
                (METHOD_DRAFT_ONLY, draft_only),
                (METHOD_VALIDATED, validated),
            ):
                row["id"] = case["id"]
                row["group"] = case["group"]
                row["question"] = case["question"]
                rows_by_method[method].append(row)
        elapsed = time.perf_counter() - started
        probe_rows = _score_probes(data, records_by_id)

    summaries = _summary(rows_by_method, elapsed)
    probe_correct = sum(row["passed"] for row in probe_rows)
    summaries["condition_probes"] = len(probe_rows)
    summaries["condition_probe_correct"] = probe_correct
    summaries["condition_probe_failed"] = len(probe_rows) - probe_correct
    summaries["passed"] = (
        summaries[METHOD_VALIDATED]["passed"]
        and probe_correct == len(probe_rows)
    )
    report = {
        "format": report_format,
        "created_at": started_at,
        "date": date.today().isoformat(),
        "synthetic_only": True,
        "purpose": expected_purpose,
        "dataset": str(dataset_path.resolve()),
        "dataset_sha256": _sha256(dataset_path),
        "entries": str(data["_entries_path"]),
        "entries_sha256": _sha256(data["_entries_path"]),
        "runtime": {
            "model_api_requests": 0,
            "external_network_requests": 0,
            "real_profile_reads": 0,
            "first_model_draft_source": "recorded synthetic fixture",
            "claim_reviewer": "Qwen3-Reranker-0.6B local",
            "second_independent_model_used": False,
        },
        "full_context": {
            "characters": context.characters,
            "record_count": len(context.record_ids),
            "fallback_required": context.fallback_required,
        },
        "configuration": {
            "support_threshold": support_threshold,
            "condition_decision": "deterministic structured fact comparison",
            "question_or_claim_used_for_condition": False,
            "commitment_guard": True,
            "profile_path": "full authorized context",
            "retrieval_used": False,
        },
        "summary": summaries,
        "condition_probes": probe_rows,
        "methods": {
            method: {"cases": rows_by_method[method]}
            for method in METHODS
        },
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reranker-model", type=Path)
    parser.add_argument("--support-threshold", type=float, default=0.8)
    args = parser.parse_args(argv)
    report = run(
        args.dataset.resolve(),
        args.output.resolve(),
        reranker_model_dir=args.reranker_model,
        support_threshold=args.support_threshold,
    )
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    return 0 if report["summary"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
