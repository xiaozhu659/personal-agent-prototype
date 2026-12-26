"""Freeze the v41 generation clarification over the unchanged v40 host."""

from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
PROJECT = PROTOTYPE.parent
for directory in (
    HERE.parent / "v40",
    HERE,
    PROTOTYPE,
):
    if str(directory) in sys.path:
        sys.path.remove(str(directory))
    sys.path.insert(0, str(directory))

import v40_freeze as v40_freezer
from deepseek_client import ClientError
from model_rules import ModelValidationError
from v38_cases import context_payload, development_cases
from v40_fixtures import fixtures
from v41_protocol import (
    GENERATION_PROMPT,
    SCHEMA_CLARIFICATION,
    V40_GENERATION_PROMPT,
    answer_trace,
)


FORMAT = "v41-schema-clarification-freeze-v1"
FREEZE_PATH = HERE / "artifacts" / "development-freeze-v1.json"


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def source_hashes() -> dict[str, str]:
    result = v40_freezer.source_hashes()
    for path in (HERE / "v41_protocol.py", HERE / "v41_freeze.py"):
        result[str(path.relative_to(PROJECT))] = _sha256_bytes(path.read_bytes())
    return dict(sorted(result.items()))


def _validation_code(raw: object, context: dict) -> str:
    try:
        answer_trace(raw, context)
    except ModelValidationError as error:
        return getattr(error, "code", None) or "VALIDATION_INVALID"
    return "OK"


def _control_summary() -> dict:
    cases = {row["id"]: row for row in development_cases()}
    raw_fixtures = fixtures()
    contexts = {
        case_id: context_payload(cases[case_id])
        for case_id in raw_fixtures
    }
    d04 = deepcopy(raw_fixtures["V38D04"])
    d04["direct"]["checks"].append("能否改为一次性、可调整的帮忙或提出替代办法")
    d07 = deepcopy(raw_fixtures["V38D07"])
    d07["anchors"][1]["mode"] = "duration_before_event"
    return {
        "valid_v40_fixtures": {
            case_id: _validation_code(raw, contexts[case_id])
            for case_id, raw in raw_fixtures.items()
        },
        "d04_unsupported_once_phrase": _validation_code(d04, contexts["V38D04"]),
        "d07_unregistered_mode": _validation_code(d07, contexts["V38D07"]),
        "host_still_rejects_both_real_failure_shapes": True,
    }


def freeze_record(stamp: str | None = None) -> dict:
    base = v40_freezer.verify_freeze(v40_freezer.load_freeze())
    control = _control_summary()
    if control["d04_unsupported_once_phrase"] != "VALIDATION_INVALID":
        raise ClientError("v41 对照未复现 D04 失败", code="CONTROL_MISMATCH")
    if control["d07_unregistered_mode"] != "QUANTITY_INVALID":
        raise ClientError("v41 对照未复现 D07 失败", code="CONTROL_MISMATCH")
    if any(value != "OK" for value in control["valid_v40_fixtures"].values()):
        raise ClientError("v41 对照未保留原合法夹具", code="CONTROL_MISMATCH")
    return {
        "format": FORMAT,
        "frozen_at": stamp or datetime.now(timezone.utc).strftime(
            "%Y%m%dT%H%M%S%fZ"
        ),
        "real_authorization_granted": False,
        "real_model_calls": 0,
        "network_requests": 0,
        "fee_delta_cny": 0,
        "base_v40_freeze_sha256": _sha256_bytes(
            v40_freezer.FREEZE_PATH.read_bytes()
        ),
        "generation_prompt_sha256": _sha256_text(GENERATION_PROMPT),
        "schema_clarification_sha256": _sha256_text(SCHEMA_CLARIFICATION),
        "prompt_preserves_v40_as_prefix": GENERATION_PROMPT.startswith(
            V40_GENERATION_PROMPT
        ),
        "host_validation_source": "v40_protocol_unchanged",
        "v38_cumulative_regression_gate": base["v38_cumulative_regression_gate"],
        "control_summary": control,
        "source_sha256": source_hashes(),
    }


def verify_freeze(record: object) -> dict:
    if not isinstance(record, dict) or record.get("format") != FORMAT:
        raise ClientError("v41 冻结记录无效", code="FREEZE_INVALID")
    expected = freeze_record(record.get("frozen_at"))
    if record != expected:
        raise ClientError(
            "v41 冻结记录与当前提示、对照或源码不一致",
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
        raise ClientError("v41 尚未生成冻结记录", code="FREEZE_MISSING") from None
    except (OSError, ValueError):
        raise ClientError("v41 冻结记录无法读取", code="FREEZE_INVALID") from None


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
        "control_summary": record["control_summary"],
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
