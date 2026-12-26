"""Freeze the v40 unified answer contract over the verified v38/v39 bases."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
PROJECT = PROTOTYPE.parent
for directory in (
    HERE.parent / "v39",
    HERE.parent / "v38",
    HERE,
    PROTOTYPE,
):
    if str(directory) in sys.path:
        sys.path.remove(str(directory))
    sys.path.insert(0, str(directory))

import run_dev as v38_runner
import v39_freeze as v39_freezer
from deepseek_client import ClientError
from v38_cases import context_payload, development_cases
from v40_fixtures import fixtures
from v40_protocol import GENERATION_PROMPT, answer_trace


FORMAT = "v40-unified-answer-freeze-v1"
FREEZE_PATH = HERE / "artifacts" / "development-freeze-v1.json"
REVIEW_PATH = HERE / "artifacts" / "interaction-review-v1.html"


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def source_hashes() -> dict[str, str]:
    result = v38_runner.source_hashes()
    for path in (
        HERE / "v40_protocol.py",
        HERE / "v40_fixtures.py",
        HERE / "review_page.py",
        HERE / "v40_freeze.py",
    ):
        result[str(path.relative_to(PROJECT))] = _sha256_bytes(path.read_bytes())
    return dict(sorted(result.items()))


def _fixture_summary() -> dict[str, dict]:
    cases = {row["id"]: row for row in development_cases()}
    result = {}
    for case_id, raw in fixtures().items():
        trace = answer_trace(raw, context_payload(cases[case_id]))
        result[case_id] = {
            "direct_kind": trace["direct_kind"],
            "support_kind": trace["support_kind"],
            "next_kind": trace["next_kind"],
            "visible_explanatory_paragraphs": trace[
                "visible_explanatory_paragraphs"
            ],
            "global_qualifications": trace["global_qualifications"],
            "fact_anchors": trace["fact_anchors"],
            "judgment_basis_counts": trace["judgment_basis_counts"],
            "rendered_chars": trace["rendered_chars"],
            "automatic_host_mutations": trace["automatic_host_mutations"],
        }
    return result


def freeze_record(stamp: str | None = None) -> dict:
    freeze_v38 = v38_runner.load_freeze()
    v38_runner.verify_freeze(freeze_v38)
    freeze_v39 = v39_freezer.load_freeze()
    v39_freezer.verify_freeze(freeze_v39)
    gate = v38_runner.run_gate()
    if not gate["all_passed"]:
        raise ClientError("v38 累计回归门未通过", code="REGRESSION_GATE_FAILED")
    review_bytes = REVIEW_PATH.read_bytes()
    return {
        "format": FORMAT,
        "frozen_at": stamp or datetime.now(timezone.utc).strftime(
            "%Y%m%dT%H%M%S%fZ"
        ),
        "real_authorization_granted": False,
        "real_model_calls": 0,
        "network_requests": 0,
        "fee_delta_cny": 0,
        "fixtures_are_model_outputs": False,
        "base_v38_freeze_sha256": _sha256_bytes(
            v38_runner.FREEZE_PATH.read_bytes()
        ),
        "base_v39_freeze_sha256": _sha256_bytes(
            v39_freezer.FREEZE_PATH.read_bytes()
        ),
        "generation_prompt_sha256": _sha256_text(GENERATION_PROMPT),
        "v38_cumulative_regression_gate": {
            "passed": gate["passed"],
            "total": gate["total"],
        },
        "fixture_summary": _fixture_summary(),
        "review_artifact": {
            "path": str(REVIEW_PATH.relative_to(PROJECT)),
            "bytes": len(review_bytes),
            "sha256": _sha256_bytes(review_bytes),
        },
        "source_sha256": source_hashes(),
    }


def verify_freeze(record: object) -> dict:
    if not isinstance(record, dict) or record.get("format") != FORMAT:
        raise ClientError("v40 冻结记录无效", code="FREEZE_INVALID")
    expected = freeze_record(record.get("frozen_at"))
    if record != expected:
        raise ClientError(
            "v40 冻结记录与当前合同、夹具、审阅页或源码不一致",
            code="FREEZE_MISMATCH",
        )
    return record


def write_freeze(path: Path = FREEZE_PATH) -> dict:
    record = freeze_record()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(record, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return record


def load_freeze(path: Path = FREEZE_PATH) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ClientError("v40 尚未生成冻结记录", code="FREEZE_MISSING") from None
    except (OSError, ValueError):
        raise ClientError("v40 冻结记录无法读取", code="FREEZE_INVALID") from None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("write", "verify"))
    args = parser.parse_args(argv)
    if args.mode == "write":
        record = write_freeze()
        print(json.dumps({
            "status": "written",
            "format": record["format"],
            "frozen_at": record["frozen_at"],
        }, ensure_ascii=False))
        return 0
    record = verify_freeze(load_freeze())
    print(json.dumps({
        "status": "verified",
        "format": record["format"],
        "regression_gate": record["v38_cumulative_regression_gate"],
        "fixtures": sorted(record["fixture_summary"]),
        "review_artifact": record["review_artifact"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "FORMAT",
    "FREEZE_PATH",
    "REVIEW_PATH",
    "freeze_record",
    "load_freeze",
    "source_hashes",
    "verify_freeze",
    "write_freeze",
]
