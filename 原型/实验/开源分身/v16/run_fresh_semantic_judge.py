"""One-shot fresh validation for the frozen v16 strict semantic judge."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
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
from local_credentials import SavedCredentialStore
from semantic_judgment import (
    DeepSeekFieldJudgeClient,
    SemanticFieldJudgment,
    SemanticJudgeRow,
)
from structured_models import ScenarioFact


FIXTURE_VERSION = "v16-strict-semantic-fresh-v1"
FIXTURE_PURPOSE = "v16_strict_semantic_post_freeze_fresh"
RUN_FORMAT = "v16-strict-semantic-fresh-run-v1"
EXPECTED_VALUES = frozenset({"supported", "unsupported"})
MARKER_NAME = "fresh-semantic-v16-once.marker"


class FreshFixtureError(ValueError):
    pass


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _default_output_path() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return HERE / "artifacts" / f"fresh-semantic-v16-{stamp}.json"


def _code_files() -> tuple[Path, ...]:
    return (
        PROTOTYPE / "deepseek_client.py",
        HERE / "semantic_judgment.py",
        HERE / "run_fresh_semantic_judge.py",
    )


def code_hashes() -> dict[str, str]:
    root = PROTOTYPE.parent
    return {
        str(path.resolve().relative_to(root.resolve())): _sha256(path.resolve())
        for path in _code_files()
    }


def verify_freeze(manifest_path: Path) -> dict[str, Any]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if (
        not isinstance(manifest, dict)
        or manifest.get("format") != "v16-strict-semantic-code-freeze-v1"
        or manifest.get("frozen") is not True
    ):
        raise FreshFixtureError("semantic code freeze manifest is invalid")
    expected = manifest.get("code_files")
    actual = code_hashes()
    if expected != actual:
        raise FreshFixtureError("semantic code changed after freeze")
    return manifest


def load_fresh_fixture(
    path: Path,
) -> tuple[tuple[SemanticJudgeRow, ...], dict[str, dict[str, str]]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(raw, dict)
        or raw.get("version") != FIXTURE_VERSION
        or raw.get("purpose") != FIXTURE_PURPOSE
        or raw.get("synthetic_only") is not True
        or raw.get("one_shot") is not True
    ):
        raise FreshFixtureError("fresh semantic fixture provenance is invalid")
    raw_rows = raw.get("rows")
    if not isinstance(raw_rows, list) or not raw_rows:
        raise FreshFixtureError("fresh semantic rows are required")
    rows: list[SemanticJudgeRow] = []
    expectations: dict[str, dict[str, str]] = {}
    for raw_row in raw_rows:
        if not isinstance(raw_row, dict) or set(raw_row) != {
            "id",
            "group",
            "source",
            "fact",
            "expected",
            "mutation_field",
        }:
            raise FreshFixtureError("fresh semantic row shape is invalid")
        row_id = raw_row["id"]
        group = raw_row["group"]
        source = raw_row["source"]
        expected = raw_row["expected"]
        mutation_field = raw_row["mutation_field"]
        if (
            not isinstance(row_id, str)
            or not row_id.strip()
            or row_id in expectations
            or not isinstance(group, str)
            or not group.strip()
            or not isinstance(source, str)
            or not source.strip()
            or expected not in EXPECTED_VALUES
            or not isinstance(mutation_field, str)
        ):
            raise FreshFixtureError("fresh semantic row values are invalid")
        try:
            fact = ScenarioFact.from_mapping(raw_row["fact"])
        except Exception as error:
            raise FreshFixtureError("fresh semantic fact is invalid") from error
        if fact.source_span not in source:
            raise FreshFixtureError("fresh source span is not verbatim")
        rows.append(
            SemanticJudgeRow(
                row_id=row_id,
                source=source,
                fact=fact,
            )
        )
        expectations[row_id] = {
            "group": group,
            "expected": expected,
            "mutation_field": mutation_field,
        }
    if len({expectation["expected"] for expectation in expectations.values()}) != 2:
        raise FreshFixtureError("fresh fixture needs supported and unsupported rows")
    return tuple(rows), expectations


def _summary(
    judgments: Sequence[SemanticFieldJudgment],
    expectations: Mapping[str, Mapping[str, str]],
) -> dict[str, Any]:
    by_id = {judgment.row_id: judgment for judgment in judgments}
    if set(by_id) != set(expectations):
        raise FreshFixtureError("fresh judgments do not match fixture IDs")
    supported = [
        row_id
        for row_id, row in expectations.items()
        if row["expected"] == "supported"
    ]
    unsupported = [
        row_id
        for row_id, row in expectations.items()
        if row["expected"] == "unsupported"
    ]
    false_accepts = [row_id for row_id in unsupported if by_id[row_id].supported]
    missed = [row_id for row_id in supported if not by_id[row_id].supported]
    by_mutation: dict[str, dict[str, int]] = defaultdict(
        lambda: {"items": 0, "rejected": 0, "false_accepted": 0}
    )
    for row_id in unsupported:
        field = expectations[row_id]["mutation_field"]
        by_mutation[field]["items"] += 1
        if by_id[row_id].supported:
            by_mutation[field]["false_accepted"] += 1
        else:
            by_mutation[field]["rejected"] += 1
    return {
        "items": len(expectations),
        "supported_items": len(supported),
        "supported_accepted": len(supported) - len(missed),
        "unsupported_items": len(unsupported),
        "unsupported_rejected": len(unsupported) - len(false_accepts),
        "false_accept_items": len(false_accepts),
        "missed_support_items": len(missed),
        "exact_items": len(expectations) - len(false_accepts) - len(missed),
        "passed": not false_accepts and not missed,
        "false_accept_row_ids": false_accepts,
        "missed_support_row_ids": missed,
        "verdict_counts": dict(
            Counter(judgment.verdict for judgment in judgments)
        ),
        "mutation_breakdown": dict(sorted(by_mutation.items())),
    }


def _claim_marker(path: Path, *, dataset_sha256: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    try:
        payload = json.dumps(
            {
                "status": "consumed",
                "dataset_sha256": dataset_sha256,
                "claimed_at": datetime.now(timezone.utc).isoformat(
                    timespec="seconds"
                ),
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        os.write(descriptor, payload.encode("utf-8"))
    finally:
        os.close(descriptor)


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    if temporary.exists():
        raise FileExistsError(f"temporary fresh report exists: {temporary}")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="One-shot fresh semantic judge validation."
    )
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--freeze", type=Path, required=True)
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
        freeze_path = args.freeze.expanduser().resolve()
        manifest = verify_freeze(freeze_path)
        rows, expectations = load_fresh_fixture(dataset_path)
        dataset_sha256 = _sha256(dataset_path)
        ledger_path = (
            args.ledger
            or (
                Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
                / "DormAgent"
                / "v16_semantic_judge_fresh_ledger.json"
            )
        ).expanduser().resolve()
        marker_path = HERE / "artifacts" / MARKER_NAME
        output = (args.output or _default_output_path()).expanduser().resolve()
        plan = {
            "requested_model_alias": MODEL,
            "dataset": str(dataset_path),
            "dataset_sha256": dataset_sha256,
            "freeze": str(freeze_path),
            "freeze_sha256": _sha256(freeze_path),
            "freeze_code_files": manifest["code_files"],
            "row_count": len(rows),
            "request_count": 1,
            "automatic_retry": False,
            "conservative_reservation_cny": str(
                DeepSeekFieldJudgeClient.estimate_reservation(rows)
            ),
            "marker": str(marker_path),
            "marker_exists": marker_path.exists(),
            "output": str(output),
            "output_exists": output.exists(),
        }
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
        print("dry-run: no Key read, marker created, or request sent")
        return 0
    if not args.use_saved_key:
        print("live requires --use-saved-key")
        return 1
    if MODEL != "deepseek-v4-pro":
        print("fresh semantic validation requires DORM_AGENT_MODEL=deepseek-v4-pro")
        return 1
    if marker_path.exists() or output.exists():
        print("blocked: fresh semantic batch was already consumed")
        return 1
    try:
        _claim_marker(marker_path, dataset_sha256=dataset_sha256)
        api_key = SavedCredentialStore().load()
        client = DeepSeekFieldJudgeClient(
            api_key=api_key,
            ledger_path=ledger_path,
            live_enabled=True,
        )
        judgments = client.judge(rows)
        summary = _summary(judgments, expectations)
        report = {
            "format": RUN_FORMAT,
            "completed_at": datetime.now(timezone.utc).isoformat(
                timespec="seconds"
            ),
            "synthetic_only": True,
            "real_profile_reads": 0,
            "dataset": str(dataset_path),
            "dataset_sha256": dataset_sha256,
            "freeze": str(freeze_path),
            "freeze_sha256": _sha256(freeze_path),
            "requested_model_alias": MODEL,
            "request_count": 1,
            "one_shot_marker": str(marker_path),
            "summary": {
                **summary,
                "fresh_evaluation": True,
                "development_dataset_reused": False,
                "generalization_claim_scope": "strict_semantic_judge_only",
            },
            "items": [
                {
                    "id": judgment.row_id,
                    "verdict": judgment.verdict,
                    "mismatched_fields": list(judgment.mismatched_fields),
                    "support_quote": judgment.support_quote,
                    "reason": judgment.reason,
                    "accepted": judgment.supported,
                    "group": expectations[judgment.row_id]["group"],
                    "expected": expectations[judgment.row_id]["expected"],
                    "mutation_field": expectations[judgment.row_id][
                        "mutation_field"
                    ],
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
                "fresh_batch_consumed": True,
                "this_proves_generalization": summary["passed"],
                "this_proves_person_likeness": False,
                "policy": (
                    "One-shot strict semantic judge validation only. "
                    "Do not rerun or add row-specific rules after this run."
                ),
            },
        }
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
    return 0 if report["summary"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
