"""Freeze v21 online-run code after offline runner checks."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Any

from online_runner import HERE, PROTOTYPE, ROOT, sha256


FREEZE = HERE / "artifacts" / "profile-question-online-code-freeze-v21.json"
DEV_CHECKS = ROOT / "原型" / "tests" / "test_v21_profile_question_online.py"
DEV_CASES = HERE / "cases" / "profile_question_online_dev_v21.json"


def _code_files() -> tuple[Path, ...]:
    return (
        PROTOTYPE / "core.py",
        PROTOTYPE / "deepseek_client.py",
        PROTOTYPE / "local_credentials.py",
        PROTOTYPE / "local_embedding.py",
        PROTOTYPE / "local_reranker.py",
        PROTOTYPE / "model_gate.py",
        PROTOTYPE / "model_profiles.py",
        PROTOTYPE / "model_rules.py",
        PROTOTYPE / "profile_fields.py",
        PROTOTYPE / "retrieval.py",
        PROTOTYPE / "retrieval_judge.py",
        PROTOTYPE / "run_stage_c.py",
        PROTOTYPE / "stage_c_formal_eval_hanxu_v3.py",
        PROTOTYPE / "local_reranker.py",
        HERE / "online_runner.py",
        HERE / "freeze.py",
        HERE / "seal_fresh.py",
        HERE / "run_fresh_once.py",
    )


def code_hashes() -> dict[str, str]:
    return {
        str(path.resolve().relative_to(ROOT.resolve())): sha256(path.resolve())
        for path in dict.fromkeys(_code_files())
    }


def build_manifest() -> dict[str, Any]:
    return {
        "format": "v21-profile-question-online-code-freeze-v1",
        "frozen": True,
        "frozen_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "development_checks": str(DEV_CHECKS.relative_to(ROOT)),
        "development_checks_sha256": sha256(DEV_CHECKS),
        "development_dataset": str(DEV_CASES.relative_to(ROOT)),
        "development_dataset_sha256": sha256(DEV_CASES),
        "code_files": code_hashes(),
        "development_dataset_created_before_freeze": True,
        "fresh_dataset_created_after_freeze": True,
        "fresh_outcomes_evaluated_before_freeze": False,
        "max_profile_api_calls": 8,
    }


def verify(path: Path) -> dict[str, Any]:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(manifest, dict)
        or manifest.get("format") != "v21-profile-question-online-code-freeze-v1"
        or manifest.get("frozen") is not True
        or manifest.get("code_files") != code_hashes()
        or manifest.get("development_checks_sha256") != sha256(DEV_CHECKS)
        or manifest.get("development_dataset_sha256") != sha256(DEV_CASES)
    ):
        raise ValueError("v21 code freeze verification failed")
    return manifest


def write(path: Path = FREEZE) -> dict[str, Any]:
    if path.exists():
        raise FileExistsError(f"v21 freeze already exists: {path}")
    manifest = build_manifest()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    if temporary.exists():
        raise FileExistsError(f"v21 temporary freeze exists: {temporary}")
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
