"""Run the sealed v20 fresh routing set once; offline only."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys

from freeze import FREEZE, HERE, ROOT, _sha256, verify
from routing import evaluate, load_cases
from seal_fresh import FRESH, SEAL


RESULT = HERE / "artifacts" / "profile-question-fresh-v20-once.json"
MARKER = HERE / "artifacts" / "profile-question-fresh-v20-once.marker"


def main() -> int:
    freeze_manifest = verify(FREEZE)
    if not SEAL.is_file() or not FRESH.is_file():
        raise FileNotFoundError("v20 fresh seal or dataset is missing")
    seal = json.loads(SEAL.read_text(encoding="utf-8"))
    if (
        seal.get("format") != "v20-profile-question-routing-fresh-seal-v1"
        or seal.get("one_shot") is not True
        or seal.get("fresh_dataset_sha256") != _sha256(FRESH)
        or seal.get("development_dataset_sha256")
        != freeze_manifest["development_dataset_sha256"]
    ):
        raise ValueError("v20 fresh seal verification failed")
    if RESULT.exists() or MARKER.exists():
        raise FileExistsError("v20 fresh set was already consumed")
    marker_payload = {
        "format": "v20-profile-question-fresh-marker-v1",
        "status": "consumed",
        "fresh_dataset_sha256": _sha256(FRESH),
    }
    descriptor = os.open(MARKER, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    with os.fdopen(descriptor, "w", encoding="utf-8") as output:
        output.write(json.dumps(marker_payload, ensure_ascii=False, sort_keys=True))
        output.flush()
        os.fsync(output.fileno())
    result = evaluate(load_cases(FRESH)) | {
        "fresh_dataset_sha256": _sha256(FRESH),
        "seal_sha256": _sha256(SEAL),
    }
    temporary = RESULT.with_suffix(RESULT.suffix + ".tmp")
    temporary.write_text(
        json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, RESULT)
    print(
        f"fresh_once=true total={result['total']} passed={result['passed']} "
        f"failed={result['failed']} network_calls=0 profile_reads=0"
    )
    return 0 if result["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
