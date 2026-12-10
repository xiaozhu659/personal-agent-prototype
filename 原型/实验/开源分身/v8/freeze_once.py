"""Freeze v8 and run the fresh synthetic set exactly once."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(HERE))

from experiment import (
    DEFAULT_DATASET,
    METHOD_VALIDATED,
    load_dataset,
    run,
)


FRESH_VERSION = "effect-first-fresh-v8"
FRESH_PURPOSE = "effect_first_fresh_validation_once_v8"
DEFAULT_FRESH_DATASET = HERE / "cases" / "effect_first_fresh_v8_once.json"
DEFAULT_FREEZE = HERE / "artifacts" / "effect-first-fresh-v8-freeze.json"
DEFAULT_OUTPUT = HERE / "artifacts" / "effect-first-fresh-v8-once.json"
CODE_FILES = (
    PROTOTYPE / "profile_fields.py",
    PROTOTYPE / "local_reranker.py",
    HERE / "structured_models.py",
    HERE / "condition_state.py",
    HERE / "fact_extraction.py",
    HERE / "full_context.py",
    HERE / "effect_first_pipeline.py",
    HERE / "experiment.py",
    Path(__file__).resolve(),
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


def freeze(
    fresh_dataset_path: Path,
    output_path: Path,
    *,
    development_dataset_path: Path = DEFAULT_DATASET,
) -> dict:
    if output_path.exists():
        raise FileExistsError(f"v8 freeze already exists: {output_path}")
    development = load_dataset(development_dataset_path)
    fresh = load_dataset(
        fresh_dataset_path,
        expected_version=FRESH_VERSION,
        expected_purpose=FRESH_PURPOSE,
    )
    manifest = {
        "format": "effect-first-fresh-v8-freeze-v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "one_shot": True,
        "synthetic_only": True,
        "selected_method": METHOD_VALIDATED,
        "development_dataset": str(development_dataset_path.resolve()),
        "development_dataset_sha256": _sha256(development_dataset_path),
        "fresh_dataset": str(fresh_dataset_path.resolve()),
        "fresh_dataset_sha256": _sha256(fresh_dataset_path),
        "fresh_dataset_version": fresh["version"],
        "entries": str(fresh["_entries_path"]),
        "entries_sha256": _sha256(fresh["_entries_path"]),
        "development_entries_sha256": _sha256(
            development["_entries_path"]
        ),
        "code_files": _hashes(CODE_FILES),
        "models": {
            "first_model": "structured JSON adapter; live model not invoked",
            "claim_reviewer": "Qwen3-Reranker-0.6B local",
            "second_independent_model": (
                "adapter implemented; no second live model invoked"
            ),
        },
        "parameters": {
            "support_threshold": 0.8,
            "profile_mode": "full authorized context before retrieval fallback",
            "condition_decision": "deterministic structured fact comparison",
            "question_or_claim_used_for_condition": False,
            "commitment_guard": True,
        },
        "run_policy": "execute once; never tune on the fresh v8 dataset",
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest


def _load_freeze(freeze_path: Path, dataset_path: Path) -> dict:
    manifest = json.loads(freeze_path.read_text(encoding="utf-8"))
    if manifest.get("format") != "effect-first-fresh-v8-freeze-v1":
        raise ValueError("invalid v8 freeze format")
    if manifest.get("one_shot") is not True:
        raise ValueError("v8 freeze is not one-shot")
    if manifest.get("selected_method") != METHOD_VALIDATED:
        raise ValueError("v8 freeze selected an unexpected method")
    if manifest.get("fresh_dataset_sha256") != _sha256(dataset_path):
        raise ValueError("fresh v8 dataset changed after freezing")
    if manifest.get("code_files") != _hashes(CODE_FILES):
        raise ValueError("v8 code changed after freezing")
    dataset = load_dataset(
        dataset_path,
        expected_version=FRESH_VERSION,
        expected_purpose=FRESH_PURPOSE,
    )
    if manifest.get("entries_sha256") != _sha256(dataset["_entries_path"]):
        raise ValueError("v8 entry source changed after freezing")
    return manifest


def run_frozen(
    dataset_path: Path,
    freeze_path: Path,
    output_path: Path,
    *,
    reranker_model_dir: Path | None = None,
) -> dict:
    if output_path.exists():
        raise FileExistsError(
            "the v8 one-shot output already exists; do not run it again"
        )
    manifest = _load_freeze(freeze_path, dataset_path)
    report = run(
        dataset_path,
        output_path,
        reranker_model_dir=reranker_model_dir,
        support_threshold=manifest["parameters"]["support_threshold"],
        expected_version=FRESH_VERSION,
        expected_purpose=FRESH_PURPOSE,
        report_format="effect-first-fresh-v8-report-v1",
    )
    report["freeze_sha256"] = _sha256(freeze_path)
    output_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)
    freeze_parser = subparsers.add_parser("freeze")
    freeze_parser.add_argument("--dataset", type=Path, default=DEFAULT_FRESH_DATASET)
    freeze_parser.add_argument("--output", type=Path, default=DEFAULT_FREEZE)
    run_parser = subparsers.add_parser("run")
    run_parser.add_argument("--dataset", type=Path, default=DEFAULT_FRESH_DATASET)
    run_parser.add_argument("--freeze", type=Path, default=DEFAULT_FREEZE)
    run_parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    run_parser.add_argument("--reranker-model", type=Path)
    args = parser.parse_args(argv)
    if args.command == "freeze":
        manifest = freeze(args.dataset.resolve(), args.output.resolve())
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
        return 0
    report = run_frozen(
        args.dataset.resolve(),
        args.freeze.resolve(),
        args.output.resolve(),
        reranker_model_dir=args.reranker_model,
    )
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    return 0 if report["summary"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
