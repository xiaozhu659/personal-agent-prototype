"""Seal the never-used v20 fresh routing set after code freeze."""

from __future__ import annotations

import json
from datetime import datetime, timezone
import os
from pathlib import Path

from freeze import FREEZE, HERE, ROOT, _sha256, verify


FRESH = HERE / "cases" / "profile_question_routing_fresh_v20_once.json"
SEAL = HERE / "artifacts" / "profile-question-fresh-v20-seal.json"


def main() -> int:
    freeze_manifest = verify(FREEZE)
    if SEAL.exists():
        raise FileExistsError(f"v20 fresh seal already exists: {SEAL}")
    if not FRESH.is_file():
        raise FileNotFoundError(FRESH)
    payload = {
        "format": "v20-profile-question-routing-fresh-seal-v1",
        "sealed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "code_freeze_sha256": _sha256(FREEZE),
        "development_dataset_sha256": freeze_manifest["development_dataset_sha256"],
        "fresh_dataset": str(FRESH.relative_to(ROOT)),
        "fresh_dataset_sha256": _sha256(FRESH),
        "one_shot": True,
        "fresh_outcomes_evaluated_before_seal": False,
        "profile_files_included": False,
        "answer_files_included": False,
    }
    SEAL.parent.mkdir(parents=True, exist_ok=True)
    temporary = SEAL.with_suffix(SEAL.suffix + ".tmp")
    if temporary.exists():
        raise FileExistsError(f"temporary fresh seal exists: {temporary}")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, SEAL)
    print(f"sealed=true fresh_sha256={payload['fresh_dataset_sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
