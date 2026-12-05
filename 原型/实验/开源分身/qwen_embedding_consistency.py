"""Check batch-independent Qwen pooling with fresh caches on every round."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(PROTOTYPE))

from local_embedding import load_local_embedding_provider
from retrieval import _cosine


def _valid(vector, expected_dimension: int) -> bool:
    return (
        len(vector) == expected_dimension
        and all(math.isfinite(float(value)) for value in vector)
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dataset", type=Path,
        default=HERE / "cases" / "qwen_embedding_consistency_dev_v1.json",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    data = json.loads(args.dataset.resolve().read_text(encoding="utf-8"))
    if data.get("synthetic_only") is not True or data.get("purpose") != "development_embedding_consistency_check_only":
        raise ValueError("consistency check requires the versioned fictional dataset")

    batch_provider = load_local_embedding_provider()
    batch_query = batch_provider.embed_query(data["query"])
    batch_documents = batch_provider.embed_documents(data["documents"])

    individual_provider = load_local_embedding_provider()
    individual_query = individual_provider.embed_query(data["query"])
    individual_documents = [
        individual_provider.embed_documents([text])[0]
        for text in data["documents"]
    ]

    dimension = len(batch_query)
    comparisons = [
        {
            "text": text,
            "cosine": round(_cosine(batch_vector, individual_vector), 9),
            "batch_finite": _valid(batch_vector, dimension),
            "individual_finite": _valid(individual_vector, dimension),
        }
        for text, batch_vector, individual_vector
        in zip(data["documents"], batch_documents, individual_documents)
    ]
    query_cosine = _cosine(batch_query, individual_query)
    report = {
        "dataset": str(args.dataset.resolve()),
        "version": data["version"],
        "synthetic_only": True,
        "query_dimension": dimension,
        "document_dimensions": [len(vector) for vector in batch_documents],
        "query_all_finite": _valid(batch_query, dimension),
        "documents_all_finite": all(
            _valid(vector, dimension) for vector in batch_documents
        ),
        "query_batch_vs_individual_cosine": round(query_cosine, 9),
        "document_comparisons": comparisons,
        "cache_policy": "A fresh provider object was created for each round; no vector was reused between rounds.",
        "model_api_requests": 0,
        "network_requests": 0,
        "passed": (
            dimension == 1024
            and query_cosine >= 0.9999
            and all(row["cosine"] >= 0.9999 for row in comparisons)
            and all(row["batch_finite"] and row["individual_finite"] for row in comparisons)
            and _valid(batch_query, dimension)
        ),
    }
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
