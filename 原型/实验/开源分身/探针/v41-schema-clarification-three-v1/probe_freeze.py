"""Freeze the v41 three-case probe plan without granting live access."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import run_probe as probe
from deepseek_client import ClientError


FORMAT = "v41-schema-clarification-three-probe-freeze-v1"
FREEZE_PATH = HERE / "artifacts" / "probe-freeze-v1.json"


def source_hashes() -> dict[str, str]:
    return {
        "run_probe.py": hashlib.sha256(
            (HERE / "run_probe.py").read_bytes()
        ).hexdigest(),
        "probe_freeze.py": hashlib.sha256(
            (HERE / "probe_freeze.py").read_bytes()
        ).hexdigest(),
    }


def freeze_record(stamp: str | None = None) -> dict:
    return {
        "format": FORMAT,
        "frozen_at": stamp or datetime.now(timezone.utc).strftime(
            "%Y%m%dT%H%M%S%fZ"
        ),
        "real_authorization_granted": False,
        "real_model_calls": 0,
        "network_requests": 0,
        "fee_delta_cny": 0,
        "plan": probe.build_plan(),
        "probe_source_sha256": source_hashes(),
    }


def verify_freeze(record: object) -> dict:
    if not isinstance(record, dict) or record.get("format") != FORMAT:
        raise ClientError("v41 三题探针冻结记录无效", code="FREEZE_INVALID")
    expected = freeze_record(record.get("frozen_at"))
    if record != expected:
        raise ClientError(
            "v41 三题探针冻结记录与当前计划或源码不一致",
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
        raise ClientError("v41 三题探针尚未生成冻结记录", code="FREEZE_MISSING") from None
    except (OSError, ValueError):
        raise ClientError("v41 三题探针冻结记录无法读取", code="FREEZE_INVALID") from None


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
        "max_requests": record["plan"]["max_requests"],
        "reservation": record["plan"]["conservative_reservation_cny"],
        "v41_freeze_sha256": record["plan"]["v41_freeze_sha256"],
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
