"""Create and verify the isolated v10 code and one-shot fresh seals."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
OPEN_AGENT = HERE.parent
V8 = OPEN_AGENT / "v8"
V8B = OPEN_AGENT / "v8b"
V9 = OPEN_AGENT / "v9"
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V8))
sys.path.insert(0, str(V8B))
sys.path.insert(0, str(V9))
sys.path.insert(0, str(HERE))

from dataset_guard import audit_dataset
from evaluate import DEFAULT_DEV_DATASET, RETIRED_COMPARISON_PATHS


CODE_FREEZE_FORMAT = "v10-time-window-code-freeze-v1"
FRESH_FREEZE_FORMAT = "v10-time-window-fresh-freeze-v1"
DEFAULT_CODE_FREEZE = HERE / "artifacts" / "time-window-code-v10-freeze.json"
DEFAULT_FRESH = HERE / "cases" / "time_windows_fresh_v10_once.json"
DEFAULT_FRESH_FREEZE = HERE / "artifacts" / "time-window-fresh-v10-freeze.json"
CODE_FILES = (
    PROTOTYPE / "profile_fields.py",
    V8 / "structured_models.py",
    V8 / "condition_state.py",
    V8 / "experiment.py",
    V8B / "dataset_guard.py",
    V9 / "evidence_models.py",
    V9 / "record_support.py",
    HERE / "time_window.py",
    HERE / "records.py",
    HERE / "evaluate.py",
    HERE / "freeze.py",
    HERE / "run_fresh.py",
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _hashes(paths: tuple[Path, ...]) -> dict[str, str]:
    return {
        str(path.relative_to(PROTOTYPE)).replace("\\", "/"): _sha256(path)
        for path in paths
    }


def _metadata(path: Path, key: str) -> str:
    row = json.loads(path.read_text(encoding="utf-8"))
    value = row.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"dataset {key} is required")
    return value


def create_code_freeze(
    development_dataset: Path = DEFAULT_DEV_DATASET,
    output: Path = DEFAULT_CODE_FREEZE,
) -> dict[str, Any]:
    development_dataset = development_dataset.expanduser().resolve()
    output = output.expanduser().resolve()
    if output.exists():
        raise FileExistsError(f"v10 code freeze already exists: {output}")
    guard = audit_dataset(
        development_dataset,
        comparison_paths=RETIRED_COMPARISON_PATHS,
    )
    manifest = {
        "format": CODE_FREEZE_FORMAT,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "synthetic_only": True,
        "development_dataset": str(development_dataset),
        "development_dataset_sha256": _sha256(development_dataset),
        "development_version": _metadata(development_dataset, "version"),
        "development_purpose": _metadata(development_dataset, "purpose"),
        "development_guard": guard,
        "code_files": _hashes(CODE_FILES),
        "policy": {
            "fresh_questions_built_after_this_manifest": True,
            "fresh_outcomes_not_evaluated_before_fresh_manifest": True,
            "one_shot_fresh_evaluation": True,
        },
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest


def verify_code_freeze(
    freeze_path: Path = DEFAULT_CODE_FREEZE,
    development_dataset: Path = DEFAULT_DEV_DATASET,
) -> dict[str, Any]:
    freeze_path = freeze_path.expanduser().resolve()
    development_dataset = development_dataset.expanduser().resolve()
    if not freeze_path.is_file():
        raise ValueError(f"v10 code freeze is missing: {freeze_path}")
    manifest = json.loads(freeze_path.read_text(encoding="utf-8"))
    if manifest.get("format") != CODE_FREEZE_FORMAT:
        raise ValueError("invalid v10 code freeze format")
    if manifest.get("development_dataset_sha256") != _sha256(
        development_dataset
    ):
        raise ValueError("v10 development dataset changed after code freeze")
    if manifest.get("code_files") != _hashes(CODE_FILES):
        raise ValueError("v10 code changed after freeze")
    return manifest


def _marker_path(path: Path) -> Path:
    return path.with_suffix(".used.json")


def seal_fresh(
    *,
    code_freeze_path: Path = DEFAULT_CODE_FREEZE,
    development_dataset: Path = DEFAULT_DEV_DATASET,
    fresh_dataset: Path = DEFAULT_FRESH,
    output: Path = DEFAULT_FRESH_FREEZE,
) -> dict[str, Any]:
    code_manifest = verify_code_freeze(code_freeze_path, development_dataset)
    fresh_dataset = fresh_dataset.expanduser().resolve()
    output = output.expanduser().resolve()
    if output.exists():
        raise FileExistsError(f"v10 fresh freeze already exists: {output}")
    guard = audit_dataset(
        fresh_dataset,
        comparison_paths=(
            *RETIRED_COMPARISON_PATHS,
            development_dataset.expanduser().resolve(),
        ),
    )
    manifest = {
        "format": FRESH_FREEZE_FORMAT,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "synthetic_only": True,
        "code_freeze": str(code_freeze_path.expanduser().resolve()),
        "code_freeze_sha256": _sha256(code_freeze_path.expanduser().resolve()),
        "code_files": code_manifest["code_files"],
        "development_dataset": str(development_dataset.expanduser().resolve()),
        "development_dataset_sha256": code_manifest[
            "development_dataset_sha256"
        ],
        "fresh_dataset": str(fresh_dataset),
        "fresh_dataset_sha256": _sha256(fresh_dataset),
        "fresh_version": _metadata(fresh_dataset, "version"),
        "fresh_purpose": _metadata(fresh_dataset, "purpose"),
        "fresh_guard": guard,
        "one_shot": True,
        "fresh_outcomes_evaluated_before_seal": False,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest


def verify_fresh_seal(
    *,
    fresh_freeze_path: Path = DEFAULT_FRESH_FREEZE,
    fresh_dataset: Path = DEFAULT_FRESH,
    code_freeze_path: Path = DEFAULT_CODE_FREEZE,
    development_dataset: Path = DEFAULT_DEV_DATASET,
) -> dict[str, Any]:
    fresh_freeze_path = fresh_freeze_path.expanduser().resolve()
    fresh_dataset = fresh_dataset.expanduser().resolve()
    manifest = json.loads(fresh_freeze_path.read_text(encoding="utf-8"))
    if manifest.get("format") != FRESH_FREEZE_FORMAT:
        raise ValueError("invalid v10 fresh freeze format")
    if manifest.get("one_shot") is not True:
        raise ValueError("v10 fresh freeze is not one-shot")
    if manifest.get("fresh_dataset_sha256") != _sha256(fresh_dataset):
        raise ValueError("v10 fresh dataset changed after sealing")
    code_manifest = verify_code_freeze(code_freeze_path, development_dataset)
    if manifest.get("code_files") != code_manifest["code_files"]:
        raise ValueError("v10 code manifest differs from the fresh seal")
    if manifest.get("code_freeze_sha256") != _sha256(code_freeze_path):
        raise ValueError("v10 code freeze file changed after fresh sealing")
    return manifest


def claim_one_shot(*, fresh_freeze_path: Path) -> dict[str, Any]:
    fresh_freeze_path = fresh_freeze_path.expanduser().resolve()
    marker = {
        "format": "v10-time-window-fresh-consumption-v1",
        "claimed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "fresh_freeze": str(fresh_freeze_path),
        "fresh_freeze_sha256": _sha256(fresh_freeze_path),
    }
    marker_path = _marker_path(fresh_freeze_path)
    marker_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(
            marker_path,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
        )
    except FileExistsError:
        raise ValueError(
            f"v10 fresh one-shot already consumed: {marker_path}"
        ) from None
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        json.dump(marker, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    return marker


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)
    code_parser = subparsers.add_parser("freeze-code")
    code_parser.add_argument("--development", type=Path, default=DEFAULT_DEV_DATASET)
    code_parser.add_argument("--output", type=Path, default=DEFAULT_CODE_FREEZE)
    seal_parser = subparsers.add_parser("seal-fresh")
    seal_parser.add_argument("--code-freeze", type=Path, default=DEFAULT_CODE_FREEZE)
    seal_parser.add_argument("--development", type=Path, default=DEFAULT_DEV_DATASET)
    seal_parser.add_argument("--fresh", type=Path, default=DEFAULT_FRESH)
    seal_parser.add_argument("--output", type=Path, default=DEFAULT_FRESH_FREEZE)
    verify_parser = subparsers.add_parser("verify")
    verify_parser.add_argument("--code-freeze", type=Path, default=DEFAULT_CODE_FREEZE)
    verify_parser.add_argument("--development", type=Path, default=DEFAULT_DEV_DATASET)
    verify_parser.add_argument("--fresh-freeze", type=Path, default=DEFAULT_FRESH_FREEZE)
    verify_parser.add_argument("--fresh", type=Path, default=DEFAULT_FRESH)
    args = parser.parse_args(argv)
    if args.command == "freeze-code":
        result = create_code_freeze(args.development, args.output)
    elif args.command == "seal-fresh":
        result = seal_fresh(
            code_freeze_path=args.code_freeze,
            development_dataset=args.development,
            fresh_dataset=args.fresh,
            output=args.output,
        )
    else:
        result = verify_fresh_seal(
            fresh_freeze_path=args.fresh_freeze,
            fresh_dataset=args.fresh,
            code_freeze_path=args.code_freeze,
            development_dataset=args.development,
        )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
