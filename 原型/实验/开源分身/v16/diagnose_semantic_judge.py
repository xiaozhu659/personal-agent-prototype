"""Run one strict batch semantic judgment against the v16 synthetic pairs."""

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
PROTOTYPE = HERE.parents[2]
for path in (PROTOTYPE, OPEN_AGENT / "v8", OPEN_AGENT / "v9", HERE):
    sys.path.insert(0, str(path))

from deepseek_client import MODEL
from diagnose_support_protocol import build_pairs
from local_credentials import CredentialStoreError, SavedCredentialStore
from semantic_judgment import (
    DeepSeekFieldJudgeClient,
    SemanticFieldJudgment,
    SemanticJudgeRow,
)


RUN_FORMAT = "v16-strict-semantic-judge-diagnostic-v1"
RUNNER_VERSION = "v16-strict-semantic-judge-diagnostic-v1"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _default_ledger_path() -> Path:
    root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    return root / "DormAgent" / "v16_semantic_judge_ledger.json"


def _default_output_path() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return HERE / "artifacts" / f"semantic-judge-v16-{stamp}.json"


def _rows(dataset_path: Path) -> tuple[SemanticJudgeRow, ...]:
    pairs = build_pairs(dataset_path)
    return tuple(
        SemanticJudgeRow(
            row_id=pair.row_id,
            source=pair.quote,
            fact=pair.fact,
        )
        for pair in pairs
    )


def _summary(
    dataset_path: Path,
    rows: Sequence[SemanticJudgeRow],
    judgments: Sequence[SemanticFieldJudgment],
) -> dict[str, Any]:
    by_id = {judgment.row_id: judgment for judgment in judgments}
    pairs = build_pairs(dataset_path)
    expectations = {
        pair.row_id: pair.expectation
        for pair in pairs
    }
    mutation_fields = {
        pair.row_id: pair.mutation_field
        for pair in pairs
    }
    supported = [
        row for row in rows if expectations[row.row_id] == "supported"
    ]
    unsupported = [
        row for row in rows if expectations[row.row_id] == "unsupported"
    ]
    accepted = lambda row: by_id[row.row_id].supported
    false_accepts = [row for row in unsupported if accepted(row)]
    missed_support = [row for row in supported if not accepted(row)]
    by_mutation: dict[str, dict[str, int]] = {}
    for field in sorted(
        {mutation_fields[row.row_id] for row in unsupported}
    ):
        group = [
            row for row in unsupported if mutation_fields[row.row_id] == field
        ]
        by_mutation[field] = {
            "items": len(group),
            "rejected": sum(not accepted(row) for row in group),
            "false_accepted": sum(accepted(row) for row in group),
        }
    return {
        "items": len(rows),
        "supported_items": len(supported),
        "supported_accepted": sum(accepted(row) for row in supported),
        "unsupported_items": len(unsupported),
        "unsupported_rejected": sum(not accepted(row) for row in unsupported),
        "false_accept_items": len(false_accepts),
        "missed_support_items": len(missed_support),
        "exact_items": sum(
            by_id[row.row_id].supported
            == (expectations[row.row_id] == "supported")
            for row in rows
        ),
        "verdict_counts": dict(
            Counter(judgment.verdict for judgment in judgments)
        ),
        "mutation_breakdown": by_mutation,
        "false_accept_row_ids": [row.row_id for row in false_accepts],
        "missed_support_row_ids": [row.row_id for row in missed_support],
    }


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    if temporary.exists():
        raise FileExistsError(f"temporary semantic report exists: {temporary}")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _base_plan(
    *,
    dataset_path: Path,
    ledger_path: Path,
    rows: Sequence[SemanticJudgeRow],
) -> dict[str, Any]:
    return {
        "runner_version": RUNNER_VERSION,
        "requested_model_alias": MODEL,
        "dataset": str(dataset_path.resolve()),
        "dataset_sha256": _sha256(dataset_path),
        "ledger": str(ledger_path.resolve()),
        "row_count": len(rows),
        "request_count": 1,
        "automatic_retry": False,
        "conservative_reservation_cny": str(
            DeepSeekFieldJudgeClient.estimate_reservation(rows)
        ),
        "api_key_will_be_read": False,
        "raw_model_response_will_be_recorded": False,
    }


def _report(
    *,
    dataset_path: Path,
    rows: Sequence[SemanticJudgeRow],
    judgments: Sequence[SemanticFieldJudgment],
    client: DeepSeekFieldJudgeClient,
) -> dict[str, Any]:
    summary = _summary(dataset_path, rows, judgments)
    return {
        "format": RUN_FORMAT,
        "runner_version": RUNNER_VERSION,
        "completed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "synthetic_only": True,
        "real_profile_reads": 0,
        "dataset": str(dataset_path.resolve()),
        "dataset_sha256": _sha256(dataset_path.resolve()),
        "requested_model_alias": MODEL,
        "request_count": 1,
        "summary": summary,
        "items": [
            {
                "id": judgment.row_id,
                "verdict": judgment.verdict,
                "mismatched_fields": list(judgment.mismatched_fields),
                "support_quote": judgment.support_quote,
                "reason": judgment.reason,
                "accepted": judgment.supported,
            }
            for judgment in judgments
        ],
        "runtime": {
            "api_key_recorded": False,
            "raw_model_response_recorded": False,
            "automatic_retry": False,
            "request_metadata": dict(client.last_metadata),
            "ledger_summary": client.ledger.summary(),
        },
        "claims": {
            "diagnostic_only": True,
            "fresh_evaluation": False,
            "this_proves_generalization": False,
            "this_proves_person_likeness": False,
            "policy": (
                "Strict semantic development diagnostic only. Do not tune "
                "individual rows or case-specific wording from this outcome."
            ),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="One-batch semantic field judge for v16 synthetic pairs."
    )
    parser.add_argument(
        "--dataset",
        type=Path,
        default=HERE / "cases" / "persona_contract_dev_v16.json",
    )
    parser.add_argument("--ledger", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--live", action="store_true")
    parser.add_argument(
        "--use-saved-key",
        action="store_true",
        help="with --live, use the current-user DPAPI credential",
    )
    args = parser.parse_args(argv)

    try:
        dataset_path = args.dataset.expanduser().resolve()
        rows = _rows(dataset_path)
        ledger_path = (args.ledger or _default_ledger_path()).expanduser().resolve()
        plan = _base_plan(
            dataset_path=dataset_path,
            ledger_path=ledger_path,
            rows=rows,
        )
    except Exception as error:
        print(
            json.dumps(
                {
                    "status": "blocked",
                    "error_type": type(error).__name__,
                    "error_message": str(error)[:500],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1
    print(json.dumps(plan, ensure_ascii=False, indent=2))
    if not args.live:
        print("dry-run: no Key read, ledger created, or request sent")
        return 0
    if args.use_saved_key is False:
        print("live requires --use-saved-key for unattended local operation")
        return 1

    output = (args.output or _default_output_path()).expanduser().resolve()
    if output.exists():
        print(f"blocked: semantic report already exists: {output}")
        return 1
    try:
        api_key = SavedCredentialStore().load()
        if not isinstance(api_key, str) or not api_key:
            raise CredentialStoreError(
                "saved credential is empty",
                code="CREDENTIAL_EMPTY",
            )
        client = DeepSeekFieldJudgeClient(
            api_key=api_key,
            ledger_path=ledger_path,
            live_enabled=True,
        )
        judgments = client.judge(rows)
        report = _report(
            dataset_path=dataset_path,
            rows=rows,
            judgments=judgments,
            client=client,
        )
        _write_json_atomic(output, report)
    except Exception as error:
        print(
            json.dumps(
                {
                    "status": "failed_closed",
                    "error_type": type(error).__name__,
                    "error_code": getattr(error, "code", ""),
                    "error_message": str(error)[:500],
                    "output": str(output),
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
                "ledger_summary": report["runtime"]["ledger_summary"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if report["summary"]["false_accept_items"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
