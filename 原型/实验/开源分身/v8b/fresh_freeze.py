"""Create and verify the one-shot v8b fresh-validation freeze."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
V8_DIR = HERE.parent / "v8"
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V8_DIR))
sys.path.insert(0, str(HERE))

from deepseek_client import BUDGET_CNY, DOCUMENTED_VERSION_MAPPING, MODEL
from deepseek_fact_extractor import FACT_MAX_OUTPUT_TOKENS
from experiment import load_dataset
from freeze_preflight import preflight_freeze


FREEZE_FORMAT = "effect-first-fresh-v8b-freeze-v1"
FRESH_VERSION = "effect-first-fresh-v8b-v2"
FRESH_PURPOSE = "effect_first_fresh_validation_once_v8b_v2"
DEFAULT_DEVELOPMENT = HERE / "cases" / "effect_first_dev_v8b.json"
DEFAULT_FRESH = HERE / "cases" / "effect_first_fresh_v8b_once.json"
DEFAULT_FREEZE = HERE / "artifacts" / "effect-first-fresh-v8b-freeze.json"
CODE_FILES = (
    PROTOTYPE / "profile_fields.py",
    PROTOTYPE / "local_reranker.py",
    PROTOTYPE / "deepseek_client.py",
    PROTOTYPE / "model_profiles.py",
    V8_DIR / "structured_models.py",
    V8_DIR / "condition_state.py",
    V8_DIR / "full_context.py",
    V8_DIR / "effect_first_pipeline.py",
    V8_DIR / "experiment.py",
    HERE / "dataset_guard.py",
    HERE / "ablation.py",
    HERE / "deepseek_fact_extractor.py",
    HERE / "run_fact_extraction.py",
    HERE / "freeze_preflight.py",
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
    *,
    development_dataset_path: Path = DEFAULT_DEVELOPMENT,
    fresh_dataset_path: Path = DEFAULT_FRESH,
    output_path: Path = DEFAULT_FREEZE,
) -> dict:
    """Write one immutable manifest after all dataset guard checks pass."""
    if output_path.exists():
        raise FileExistsError(f"v8b freeze already exists: {output_path}")
    preflight = preflight_freeze(
        development_dataset_path,
        fresh_dataset_path,
    )
    development = load_dataset(
        development_dataset_path,
        expected_version=str(
            json.loads(
                development_dataset_path.read_text(encoding="utf-8")
            )["version"]
        ),
        expected_purpose=str(
            json.loads(
                development_dataset_path.read_text(encoding="utf-8")
            )["purpose"]
        ),
    )
    fresh = load_dataset(
        fresh_dataset_path,
        expected_version=FRESH_VERSION,
        expected_purpose=FRESH_PURPOSE,
    )
    manifest = {
        "format": FREEZE_FORMAT,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "one_shot": True,
        "synthetic_only": True,
        "development_dataset": str(development_dataset_path.resolve()),
        "development_dataset_sha256": _sha256(development_dataset_path),
        "development_observed": preflight["development"],
        "fresh_dataset": str(fresh_dataset_path.resolve()),
        "fresh_dataset_sha256": _sha256(fresh_dataset_path),
        "fresh_dataset_version": fresh["version"],
        "fresh_observed": preflight["fresh"],
        "entries": str(fresh["_entries_path"]),
        "entries_sha256": _sha256(fresh["_entries_path"]),
        "development_entries_sha256": _sha256(
            development["_entries_path"]
        ),
        "code_files": _hashes(CODE_FILES),
        "models": {
            "first_model": MODEL,
            "documented_version": DOCUMENTED_VERSION_MAPPING,
            "claim_reviewer": "FixedHighSupportReviewer synthetic control",
            "second_independent_model": (
                "not invoked in the v8b fact-extraction run"
            ),
        },
        "parameters": {
            "fact_max_output_tokens": FACT_MAX_OUTPUT_TOKENS,
            "support_threshold": 0.8,
            "temperature": 0.0,
            "thinking": "disabled",
            "condition_decision": "deterministic structured fact comparison",
            "question_or_claim_used_for_condition": False,
            "commitment_guard": True,
            "budget_cny": str(BUDGET_CNY),
        },
        "run_policy": (
            "execute the fresh dataset once; never tune on the fresh dataset"
        ),
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest


def verify_freeze(
    freeze_path: Path = DEFAULT_FREEZE,
    fresh_dataset_path: Path = DEFAULT_FRESH,
) -> dict:
    """Fail closed if any frozen code, fixture, or entry source changed."""
    manifest = json.loads(freeze_path.read_text(encoding="utf-8"))
    if manifest.get("format") != FREEZE_FORMAT:
        raise ValueError("invalid v8b freeze format")
    if manifest.get("one_shot") is not True:
        raise ValueError("v8b freeze is not one-shot")
    development_dataset_path = Path(
        str(manifest.get("development_dataset", ""))
    )
    if (
        not development_dataset_path.is_file()
        or manifest.get("development_dataset_sha256")
        != _sha256(development_dataset_path)
    ):
        raise ValueError("development v8b dataset changed after freezing")
    if manifest.get("fresh_dataset_sha256") != _sha256(fresh_dataset_path):
        raise ValueError("fresh v8b dataset changed after freezing")
    if manifest.get("code_files") != _hashes(CODE_FILES):
        raise ValueError("v8b code changed after freezing")
    dataset = load_dataset(
        fresh_dataset_path,
        expected_version=FRESH_VERSION,
        expected_purpose=FRESH_PURPOSE,
    )
    if manifest.get("entries_sha256") != _sha256(dataset["_entries_path"]):
        raise ValueError("v8b entry source changed after freezing")
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)

    freeze_parser = subparsers.add_parser("freeze")
    freeze_parser.add_argument("--development", type=Path, default=DEFAULT_DEVELOPMENT)
    freeze_parser.add_argument("--fresh", type=Path, default=DEFAULT_FRESH)
    freeze_parser.add_argument("--output", type=Path, default=DEFAULT_FREEZE)

    verify_parser = subparsers.add_parser("verify")
    verify_parser.add_argument("--freeze", type=Path, default=DEFAULT_FREEZE)
    verify_parser.add_argument("--fresh", type=Path, default=DEFAULT_FRESH)

    args = parser.parse_args(argv)
    if args.command == "freeze":
        manifest = freeze(
            development_dataset_path=args.development.resolve(),
            fresh_dataset_path=args.fresh.resolve(),
            output_path=args.output.resolve(),
        )
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
        return 0

    manifest = verify_freeze(
        args.freeze.resolve(),
        args.fresh.resolve(),
    )
    print(
        json.dumps(
            {
                "format": manifest["format"],
                "verified": True,
                "fresh_dataset": manifest["fresh_dataset"],
                "fresh_dataset_sha256": manifest["fresh_dataset_sha256"],
                "one_shot": manifest["one_shot"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
