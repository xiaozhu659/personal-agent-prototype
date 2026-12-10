"""v19 workload helpers built on the audited v18 full-chain integration."""

from __future__ import annotations

from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
OPEN_AGENT = HERE.parent
sys.path.insert(0, str(OPEN_AGENT))

from v18.integration import (  # noqa: E402
    DEFAULT_QWEN_THRESHOLD,
    SemanticWorkload,
    build_semantic_workload as _build_semantic_workload,
    run_full_chain_with_judgments,
    semantic_index_from_judgments,
)


DATASET = HERE / "cases" / "full_chain_semantic_dev_v19.json"


def build_semantic_workload(
    dataset_path: Path = DATASET,
) -> SemanticWorkload:
    return _build_semantic_workload(dataset_path)


__all__ = [
    "DATASET",
    "DEFAULT_QWEN_THRESHOLD",
    "SemanticWorkload",
    "build_semantic_workload",
    "run_full_chain_with_judgments",
    "semantic_index_from_judgments",
]

