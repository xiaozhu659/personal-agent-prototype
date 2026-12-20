"""Seal the never-used v21 online question set after code freeze."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path

from freeze import FREEZE, HERE, ROOT, verify
from online_runner import sha256


FRESH = HERE / "cases" / "profile_question_online_fresh_v21_once.json"
SEAL = HERE / "artifacts" / "profile-question-online-fresh-v21-seal.json"


def main() -> int:
    freeze_manifest = verify(FREEZE)
    if SEAL.exists():
        raise FileExistsError(f"v21 fresh seal already exists: {SEAL}")
    if not FRESH.is_file():
        raise FileNotFoundError(FRESH)
    payload = {
        "format": "v21-profile-question-online-fresh-seal-v1",
        "sealed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "code_freeze_sha256": sha256(FREEZE),
        "development_checks_sha256": freeze_manifest["development_checks_sha256"],
        "fresh_dataset": str(FRESH.relative_to(ROOT)),
        "fresh_dataset_sha256": sha256(FRESH),
        "one_shot": True,
        "fresh_outcomes_evaluated_before_seal": False,
        "max_profile_api_calls": 8,
        "answers_in_project": False,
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
