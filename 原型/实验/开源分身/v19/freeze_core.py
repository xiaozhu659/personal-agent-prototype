"""Freeze and verify the v19 full-chain runtime before fresh creation."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from typing import Any, Mapping


HERE = Path(__file__).resolve().parent
OPEN_AGENT = HERE.parent
PROTOTYPE = HERE.parents[2]

FREEZE_FORMAT = "v19-full-chain-semantic-code-freeze-v1"
DEV_DATASET = HERE / "cases" / "full_chain_semantic_dev_v19.json"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _code_files() -> tuple[Path, ...]:
    return (
        PROTOTYPE / "deepseek_client.py",
        PROTOTYPE / "local_credentials.py",
        PROTOTYPE / "local_embedding.py",
        PROTOTYPE / "local_reranker.py",
        PROTOTYPE / "model_gate.py",
        PROTOTYPE / "model_profiles.py",
        PROTOTYPE / "model_rules.py",
        PROTOTYPE / "profile_fields.py",
        PROTOTYPE / "retrieval.py",
        PROTOTYPE / "storage.py",
        OPEN_AGENT / "v8" / "condition_state.py",
        OPEN_AGENT / "v8" / "experiment.py",
        OPEN_AGENT / "v8" / "structured_models.py",
        OPEN_AGENT / "v8b" / "dataset_guard.py",
        OPEN_AGENT / "v9" / "evidence_models.py",
        OPEN_AGENT / "v9" / "record_support.py",
        OPEN_AGENT / "v10" / "records.py",
        OPEN_AGENT / "v10" / "time_window.py",
        OPEN_AGENT / "v11" / "extraction.py",
        OPEN_AGENT / "v16" / "dev_fixture.py",
        OPEN_AGENT / "v16" / "diagnose_support_protocol.py",
        OPEN_AGENT / "v16" / "evidence_verifier.py",
        OPEN_AGENT / "v16" / "lifecycle_consistency.py",
        OPEN_AGENT / "v16" / "models.py",
        OPEN_AGENT / "v16" / "pipeline.py",
        OPEN_AGENT / "v16" / "run_contract_dev.py",
        OPEN_AGENT / "v16" / "semantic_judgment.py",
        OPEN_AGENT / "v16" / "time_expressions.py",
        OPEN_AGENT / "v17" / "chunked_judgment.py",
        OPEN_AGENT / "v17" / "fixtures.py",
        OPEN_AGENT / "v18" / "audit.py",
        OPEN_AGENT / "v18" / "integration.py",
        HERE / "freeze_core.py",
        HERE / "integration.py",
        HERE / "run_fresh_once.py",
        HERE / "seal_fresh.py",
        HERE / "build_fresh_fixture.py",
    )


def code_hashes() -> dict[str, str]:
    root = PROTOTYPE.parent.resolve()
    return {
        str(path.resolve().relative_to(root)): _sha256(path.resolve())
        for path in _code_files()
    }


def verify_freeze(path: Path) -> dict[str, Any]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(raw, dict)
        or raw.get("format") != FREEZE_FORMAT
        or raw.get("frozen") is not True
    ):
        raise ValueError("v19 freeze manifest is invalid")
    if raw.get("code_files") != code_hashes():
        raise ValueError("v19 runtime code changed after freeze")
    if raw.get("development_dataset_sha256") != _sha256(DEV_DATASET):
        raise ValueError("v19 development dataset changed after freeze")
    return raw


def freeze(output: Path) -> dict[str, Any]:
    if output.exists():
        raise FileExistsError(f"v19 freeze manifest already exists: {output}")
    payload = {
        "format": FREEZE_FORMAT,
        "frozen": True,
        "frozen_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "development_dataset": str(DEV_DATASET),
        "development_dataset_sha256": _sha256(DEV_DATASET),
        "code_files": code_hashes(),
        "fresh_dataset_created_after_freeze": True,
        "fresh_outcomes_evaluated_before_freeze": False,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    if temporary.exists():
        raise FileExistsError(f"temporary v19 freeze manifest exists: {temporary}")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, output)
    return payload


__all__ = [
    "DEV_DATASET",
    "FREEZE_FORMAT",
    "code_hashes",
    "freeze",
    "verify_freeze",
]

