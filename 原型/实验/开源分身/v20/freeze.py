"""Freeze v20 routing code after development checks and before fresh creation."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from typing import Any


HERE = Path(__file__).resolve().parent
OPEN_AGENT = HERE.parent
PROTOTYPE = HERE.parents[2]
ROOT = PROTOTYPE.parent
FREEZE = HERE / "artifacts" / "profile-question-code-freeze-v20.json"
DEV = HERE / "cases" / "profile_question_routing_dev_v20.json"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _code_files() -> tuple[Path, ...]:
    return (
        PROTOTYPE / "core.py",
        PROTOTYPE / "model_gate.py",
        PROTOTYPE / "model_rules.py",
        PROTOTYPE / "profile_fields.py",
        PROTOTYPE / "retrieval.py",
        PROTOTYPE / "retrieval_judge.py",
        PROTOTYPE / "storage.py",
        PROTOTYPE / "run_stage_c.py",
        HERE / "routing.py",
        HERE / "freeze.py",
        HERE / "seal_fresh.py",
        HERE / "run_fresh_once.py",
    )


def code_hashes() -> dict[str, str]:
    return {
        str(path.resolve().relative_to(ROOT.resolve())): _sha256(path.resolve())
        for path in _code_files()
    }


def build_manifest() -> dict[str, Any]:
    return {
        "format": "v20-profile-question-routing-code-freeze-v1",
        "frozen": True,
        "frozen_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "development_dataset": str(DEV.relative_to(ROOT)),
        "development_dataset_sha256": _sha256(DEV),
        "code_files": code_hashes(),
        "fresh_dataset_created_after_freeze": True,
        "fresh_outcomes_evaluated_before_freeze": False,
    }


def verify(path: Path) -> dict[str, Any]:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(manifest, dict)
        or manifest.get("format") != "v20-profile-question-routing-code-freeze-v1"
        or manifest.get("frozen") is not True
        or manifest.get("code_files") != code_hashes()
        or manifest.get("development_dataset_sha256") != _sha256(DEV)
    ):
        raise ValueError("v20 code freeze verification failed")
    return manifest


def write(path: Path = FREEZE) -> dict[str, Any]:
    if path.exists():
        raise FileExistsError(f"v20 freeze already exists: {path}")
    manifest = build_manifest()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    if temporary.exists():
        raise FileExistsError(f"v20 temporary freeze exists: {temporary}")
    temporary.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.write:
        manifest = write()
        print(f"frozen=true code_files={len(manifest['code_files'])}")
        return 0
    if args.verify:
        manifest = verify(FREEZE)
        print(f"verified=true code_files={len(manifest['code_files'])}")
        return 0
    raise SystemExit("choose --write or --verify")


if __name__ == "__main__":
    raise SystemExit(main())
