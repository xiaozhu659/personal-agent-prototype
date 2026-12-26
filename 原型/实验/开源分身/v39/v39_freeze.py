"""Freeze the v39 prompt and read-only diagnostics over the frozen v38 base."""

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
for directory in (HERE, HERE.parent / "v38", PROTOTYPE):
    if str(directory) in sys.path:
        sys.path.remove(str(directory))
    sys.path.insert(0, str(directory))

import run_dev as v38_runner
from deepseek_client import ClientError
from v39_naturalness import saved_cohort_report
from v39_protocol import (
    ANSWER_ORGANIZATION_GUIDANCE,
    GENERATION_PROMPT,
    REVIEW_PROMPT,
)


FORMAT = "v39-answer-organization-freeze-v1"
FREEZE_PATH = HERE / "artifacts" / "development-freeze-v1.json"


def source_hashes() -> dict[str, str]:
    result = v38_runner.source_hashes()
    for path in (
        HERE / "v39_protocol.py",
        HERE / "v39_naturalness.py",
        HERE / "v39_freeze.py",
    ):
        result[str(path.relative_to(PROJECT))] = hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
    return dict(sorted(result.items()))


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def freeze_record(stamp: str | None = None) -> dict:
    base = v38_runner.load_freeze()
    v38_runner.verify_freeze(base)
    gate = v38_runner.run_gate()
    if not gate["all_passed"]:
        raise ClientError("v38 累计回归门未通过", code="REGRESSION_GATE_FAILED")
    cohort = saved_cohort_report()
    return {
        "format": FORMAT,
        "frozen_at": stamp or datetime.now(timezone.utc).strftime(
            "%Y%m%dT%H%M%S%fZ"
        ),
        "real_authorization_granted": False,
        "real_model_calls": 0,
        "base_v38_freeze_sha256": hashlib.sha256(
            v38_runner.FREEZE_PATH.read_bytes()
        ).hexdigest(),
        "generation_prompt_sha256": _sha256_text(GENERATION_PROMPT),
        "answer_organization_guidance_sha256": _sha256_text(
            ANSWER_ORGANIZATION_GUIDANCE
        ),
        "review_prompt_sha256": _sha256_text(REVIEW_PROMPT),
        "prompt_preserves_v38_as_prefix": GENERATION_PROMPT.startswith(
            v38_runner.GENERATION_PROMPT
        ),
        "v38_regression_gate": {
            "passed": gate["passed"],
            "total": gate["total"],
        },
        "saved_naturalness_baseline": cohort["aggregate"],
        "source_sha256": source_hashes(),
    }


def verify_freeze(record: object) -> dict:
    if not isinstance(record, dict) or record.get("format") != FORMAT:
        raise ClientError("v39 冻结记录无效", code="FREEZE_INVALID")
    expected = freeze_record(record.get("frozen_at"))
    if record != expected:
        raise ClientError(
            "v39 冻结记录与当前提示、诊断或源码不一致",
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
        raise ClientError("v39 尚未生成冻结记录", code="FREEZE_MISSING") from None
    except (OSError, ValueError):
        raise ClientError("v39 冻结记录无法读取", code="FREEZE_INVALID") from None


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
        "regression_gate": record["v38_regression_gate"],
        "candidates": record["saved_naturalness_baseline"]["candidates"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "FORMAT",
    "FREEZE_PATH",
    "freeze_record",
    "load_freeze",
    "source_hashes",
    "verify_freeze",
    "write_freeze",
]
