"""Create, verify, and consume the one-shot v8c fresh freeze."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
V8_DIR = HERE.parent / "v8"
V8B_DIR = HERE.parent / "v8b"
PROTOTYPE = HERE.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V8_DIR))
sys.path.insert(0, str(V8B_DIR))
sys.path.insert(0, str(HERE))

from deepseek_client import BUDGET_CNY, DOCUMENTED_VERSION_MAPPING, MODEL
from deepseek_fact_extractor import FACT_MAX_OUTPUT_TOKENS
from deepseek_template_extractor import MAX_CASE_REQUESTS
from experiment import load_dataset


def _local_preflight_module():
    """Load v8c's preflight without colliding with v8b's same module name."""
    path = HERE / "freeze_preflight.py"
    spec = importlib.util.spec_from_file_location(
        "v8c_freeze_preflight",
        path,
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load v8c freeze preflight: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_PREFLIGHT_MODULE = _local_preflight_module()
preflight_freeze = _PREFLIGHT_MODULE.preflight_freeze


FREEZE_FORMAT = "effect-first-fresh-v8c-freeze-v1"
FRESH_VERSION = "effect-first-fresh-v8c-v1"
FRESH_PURPOSE = "effect_first_fresh_validation_once_v8c_v1"
DEFAULT_DEVELOPMENT = HERE / "cases" / "effect_first_dev_v8c.json"
DEFAULT_FRESH = HERE / "cases" / "effect_first_fresh_v8c_once.json"
DEFAULT_FREEZE = HERE / "artifacts" / "effect-first-fresh-v8c-freeze.json"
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
    V8B_DIR / "dataset_guard.py",
    V8B_DIR / "ablation.py",
    V8B_DIR / "deepseek_fact_extractor.py",
    V8B_DIR / "run_fact_extraction.py",
    HERE / "deepseek_template_extractor.py",
    HERE / "run_template_extraction.py",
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


def _one_shot_marker_path(freeze_path: Path) -> Path:
    return freeze_path.with_suffix(".used.json")


def freeze(
    *,
    development_dataset_path: Path = DEFAULT_DEVELOPMENT,
    fresh_dataset_path: Path = DEFAULT_FRESH,
    output_path: Path = DEFAULT_FREEZE,
) -> dict:
    """Write one immutable manifest after all dataset guard checks pass."""
    if output_path.exists():
        raise FileExistsError(f"v8c freeze already exists: {output_path}")
    preflight = preflight_freeze(
        development_dataset_path,
        fresh_dataset_path,
    )
    development_data = json.loads(
        development_dataset_path.read_text(encoding="utf-8")
    )
    development = load_dataset(
        development_dataset_path,
        expected_version=str(development_data["version"]),
        expected_purpose=str(development_data["purpose"]),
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
        "development_dataset": str(
            development_dataset_path.resolve()
        ),
        "development_dataset_sha256": _sha256(
            development_dataset_path
        ),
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
                "not invoked in the v8c template-extraction run"
            ),
        },
        "parameters": {
            "fact_max_output_tokens": FACT_MAX_OUTPUT_TOKENS,
            "max_case_requests": MAX_CASE_REQUESTS,
            "support_threshold": 0.8,
            "temperature": 0.0,
            "thinking": "disabled",
            "condition_decision": "deterministic structured fact comparison",
            "scope_grounding": "record-level exclusive-scope source check",
            "question_or_claim_used_for_extraction_grounding": False,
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
        raise ValueError("invalid v8c freeze format")
    if manifest.get("one_shot") is not True:
        raise ValueError("v8c freeze is not one-shot")
    development_dataset_path = Path(
        str(manifest.get("development_dataset", ""))
    )
    if (
        not development_dataset_path.is_file()
        or manifest.get("development_dataset_sha256")
        != _sha256(development_dataset_path)
    ):
        raise ValueError("development v8c dataset changed after freezing")
    if manifest.get("fresh_dataset_sha256") != _sha256(
        fresh_dataset_path
    ):
        raise ValueError("fresh v8c dataset changed after freezing")
    if manifest.get("code_files") != _hashes(CODE_FILES):
        raise ValueError("v8c code changed after freezing")
    dataset = load_dataset(
        fresh_dataset_path,
        expected_version=FRESH_VERSION,
        expected_purpose=FRESH_PURPOSE,
    )
    if manifest.get("entries_sha256") != _sha256(
        dataset["_entries_path"]
    ):
        raise ValueError("v8c entry source changed after freezing")
    return manifest


def claim_one_shot(
    freeze_path: Path = DEFAULT_FREEZE,
    fresh_dataset_path: Path = DEFAULT_FRESH,
) -> dict:
    """Atomically reserve the single permitted fresh execution."""
    freeze_path = freeze_path.expanduser().resolve()
    manifest = verify_freeze(freeze_path, fresh_dataset_path)
    marker_path = _one_shot_marker_path(freeze_path)
    marker = {
        "format": "effect-first-fresh-v8c-consumption-v1",
        "claimed_at": datetime.now(timezone.utc).isoformat(),
        "freeze": str(freeze_path),
        "freeze_sha256": _sha256(freeze_path),
        "fresh_dataset": str(fresh_dataset_path.resolve()),
        "fresh_dataset_sha256": manifest["fresh_dataset_sha256"],
    }
    marker_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(
            marker_path,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
        )
    except FileExistsError:
        raise ValueError(
            f"v8c fresh one-shot already consumed: {marker_path}"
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

    freeze_parser = subparsers.add_parser("freeze")
    freeze_parser.add_argument(
        "--development",
        type=Path,
        default=DEFAULT_DEVELOPMENT,
    )
    freeze_parser.add_argument(
        "--fresh",
        type=Path,
        default=DEFAULT_FRESH,
    )
    freeze_parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_FREEZE,
    )

    verify_parser = subparsers.add_parser("verify")
    verify_parser.add_argument(
        "--freeze",
        type=Path,
        default=DEFAULT_FREEZE,
    )
    verify_parser.add_argument(
        "--fresh",
        type=Path,
        default=DEFAULT_FRESH,
    )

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
                "fresh_dataset_sha256": manifest[
                    "fresh_dataset_sha256"
                ],
                "one_shot": manifest["one_shot"],
                "consumed": _one_shot_marker_path(
                    args.freeze.resolve()
                ).exists(),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
