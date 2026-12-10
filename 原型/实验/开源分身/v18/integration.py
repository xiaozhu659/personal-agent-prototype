"""Wire v17 chunked semantic judgments into the v16 support pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import sys
from typing import Mapping, Sequence


HERE = Path(__file__).resolve().parent
OPEN_AGENT = HERE.parent
PROTOTYPE = HERE.parents[2]
V8 = OPEN_AGENT / "v8"
V9 = OPEN_AGENT / "v9"
V15 = OPEN_AGENT / "v15"
V16 = OPEN_AGENT / "v16"
V17 = OPEN_AGENT / "v17"
for path in (PROTOTYPE, V8, V9, V15, V16, V17, HERE):
    sys.path.insert(0, str(path))

from diagnose_support_protocol import PairRow, build_pairs
from run_contract_dev import (
    _load_cached_semantic_judgments,
    run as run_v16_contract,
)
from semantic_judgment import (
    SemanticFieldJudgment,
    SemanticJudgeRow,
    semantic_fact_id,
)


DATASET = V16 / "cases" / "persona_contract_dev_v16.json"
DEFAULT_CACHED_SEMANTIC_REPORT = (
    V16 / "artifacts" / "semantic-judge-v16-20261210T060525Z.json"
)
DEFAULT_QWEN_THRESHOLD = 0.8


@dataclass(frozen=True)
class SemanticWorkload:
    pairs: tuple[PairRow, ...]
    rows: tuple[SemanticJudgeRow, ...]
    expectations: dict[str, dict[str, str]]

    @property
    def supported_pair_count(self) -> int:
        return sum(pair.expectation == "supported" for pair in self.pairs)


def build_semantic_workload(dataset_path: Path = DATASET) -> SemanticWorkload:
    pairs = build_pairs(dataset_path)
    rows: list[SemanticJudgeRow] = []
    expectations: dict[str, dict[str, str]] = {}
    for pair in pairs:
        if pair.row_id in expectations:
            raise ValueError("semantic workload row IDs must be unique")
        rows.append(
            SemanticJudgeRow(
                row_id=pair.row_id,
                source=pair.quote,
                fact=pair.fact,
            )
        )
        expectations[pair.row_id] = {
            "group": (
                "gold"
                if pair.expectation == "supported"
                else "field_mutation"
            ),
            "expected": (
                "supported"
                if pair.expectation == "supported"
                else "unsupported"
            ),
            "mutation_field": pair.mutation_field,
        }
    return SemanticWorkload(
        pairs=pairs,
        rows=tuple(rows),
        expectations=expectations,
    )


def semantic_index_from_judgments(
    judgments: Sequence[SemanticFieldJudgment],
    workload: SemanticWorkload,
) -> dict[str, SemanticFieldJudgment]:
    """Map only support-expected pairs into the v16 verifier index."""
    by_id = {judgment.row_id: judgment for judgment in judgments}
    if len(by_id) != len(judgments):
        raise ValueError("semantic judgments contain duplicate IDs")
    expected_ids = {row.row_id for row in workload.rows}
    if set(by_id) != expected_ids:
        raise ValueError("semantic judgments do not cover the complete workload")
    index: dict[str, SemanticFieldJudgment] = {}
    for pair in workload.pairs:
        if pair.expectation != "supported":
            continue
        judgment = by_id[pair.row_id]
        if not judgment.supported:
            raise ValueError("a gold source-fact pair was not supported")
        index[semantic_fact_id(pair.quote, pair.fact)] = judgment
    if len(index) != workload.supported_pair_count:
        raise ValueError("semantic verifier index is incomplete")
    return index


def run_cached_full_chain(
    *,
    dataset_path: Path = DATASET,
    semantic_report_path: Path = DEFAULT_CACHED_SEMANTIC_REPORT,
    threshold: float = DEFAULT_QWEN_THRESHOLD,
) -> tuple[dict[str, SemanticFieldJudgment], dict]:
    """Offline replay of the full v16 chain using its validated cached judgments."""
    semantic_index = _load_cached_semantic_judgments(
        semantic_report_path,
        dataset_path=dataset_path,
    )
    report = run_v16_contract(
        dataset_path=dataset_path,
        deterministic_only=False,
        threshold=threshold,
        semantic_judgments=semantic_index,
    )
    return semantic_index, report


def run_full_chain_with_judgments(
    *,
    dataset_path: Path,
    judgments: Sequence[SemanticFieldJudgment],
    workload: SemanticWorkload | None = None,
    threshold: float = DEFAULT_QWEN_THRESHOLD,
) -> tuple[dict[str, SemanticFieldJudgment], dict]:
    workload = workload or build_semantic_workload(dataset_path)
    semantic_index = semantic_index_from_judgments(judgments, workload)
    report = run_v16_contract(
        dataset_path=dataset_path,
        deterministic_only=False,
        threshold=threshold,
        semantic_judgments=semantic_index,
    )
    return semantic_index, report


__all__ = [
    "DATASET",
    "DEFAULT_CACHED_SEMANTIC_REPORT",
    "DEFAULT_QWEN_THRESHOLD",
    "SemanticWorkload",
    "build_semantic_workload",
    "run_cached_full_chain",
    "run_full_chain_with_judgments",
    "semantic_index_from_judgments",
]
