"""Three-stage, offline A/B for Qwen recall and Graphiti recall.

Stage 1 runs in the production environment and freezes Qwen vectors plus the
existing Top-8 candidate sets. Stage 2 runs in the isolated Graphiti
environment and emits candidate IDs only. Stage 3 returns to the production
environment and applies the same Qwen support reranker and accept boundary.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import http.client
import json
from pathlib import Path
import re
import socket
import sys
import time
import urllib.request


HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(PROTOTYPE))

from profile_fields import SCENE, Entry
from retrieval import (
    SEMANTIC_RECALL_LIMIT,
    SUPPORT_ACCEPT_SCORE,
    _cosine,
    _eligible_entries,
    _support_document,
    _support_scores,
)


DEFAULT_DATASET = (
    PROTOTYPE / "实验" / "开源分身" / "cases" / "reranker_retrieval_dev_v4.json"
)
SENTINEL_ID = "R4D-AB-SENTINEL"
DELETION_PROBE_ID = "R4D-E24"
DELETION_QUERY = "个人柜子多久整理一次？"
GROUP_QUERY = "夜里想安静休息，该怎么商量？"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


@contextmanager
def _network_disabled():
    def blocked(*_args, **_kwargs):
        raise RuntimeError("network access is disabled for this experiment")

    originals = (
        socket.create_connection,
        socket.getaddrinfo,
        http.client.HTTPConnection.connect,
        urllib.request.urlopen,
    )
    socket.create_connection = blocked
    socket.getaddrinfo = blocked
    http.client.HTTPConnection.connect = blocked
    urllib.request.urlopen = blocked
    try:
        yield
    finally:
        (
            socket.create_connection,
            socket.getaddrinfo,
            http.client.HTTPConnection.connect,
            urllib.request.urlopen,
        ) = originals


def _entry(row: dict, *, source_scope: str) -> Entry:
    return Entry(
        id=row["id"],
        content=row["content"],
        category=row["category"],
        status=row["status"],
        source_type="合成资料",
        source_ref=row["id"],
        recorded_at="2026-12-07",
        scene=row["scene"],
        condition=row["condition"],
        confidence="中",
        sensitivity="低",
        last_confirmed_at="2026-12-07",
        source_scope=source_scope,
    )


def _load_dataset(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("synthetic_only") is not True:
        raise ValueError("A/B dataset must be explicitly synthetic-only")
    if data.get("purpose") != "reranker_development_diagnostic_only":
        raise ValueError("A/B requires a development-only dataset")
    if data.get("version") != "reranker-retrieval-dev-v4":
        raise ValueError("A/B requires the frozen v4 development dataset")
    entries = data.get("entries")
    cases = data.get("cases")
    if not isinstance(entries, list) or not entries:
        raise ValueError("A/B dataset entries are required")
    if not isinstance(cases, list) or not cases:
        raise ValueError("A/B dataset cases are required")
    entry_ids = [row.get("id") for row in entries]
    case_ids = [row.get("id") for row in cases]
    if len(entry_ids) != len(set(entry_ids)) or not all(
        isinstance(item, str) and re.fullmatch(r"R[A-Z0-9]+-E\d+", item)
        for item in entry_ids
    ):
        raise ValueError("A/B entry IDs are invalid")
    if len(case_ids) != len(set(case_ids)) or not all(
        isinstance(item, str) and re.fullmatch(r"R[A-Z0-9]+-Q\d+", item)
        for item in case_ids
    ):
        raise ValueError("A/B case IDs are invalid")
    for case in cases:
        expected = case.get("expected_ids")
        if not isinstance(expected, list) or not set(expected).issubset(entry_ids):
            raise ValueError("A/B expected IDs are invalid")
    return data


def _manifest_texts(data: dict) -> tuple[list[str], list[str]]:
    document_texts = []
    for row in data["entries"]:
        document_texts.extend((
            row["content"],
            f"{row['id']}::本人",
            f"{row['id']}::宿舍",
        ))
    document_texts.extend((
        "另一位虚构成员希望夜里保持安静",
        f"{SENTINEL_ID}::本人",
        f"{SENTINEL_ID}::宿舍",
    ))
    query_texts = [case["question"] for case in data["cases"]]
    query_texts.extend((DELETION_QUERY, GROUP_QUERY))
    return list(dict.fromkeys(document_texts)), list(dict.fromkeys(query_texts))


def prepare_manifest(
    dataset_path: Path,
    output_path: Path,
    *,
    embedding_model_dir: Path | None = None,
    reranker_model_dir: Path | None = None,
) -> dict:
    from local_reranker import load_local_retrieval_provider

    data = _load_dataset(dataset_path)
    entries = [
        _entry(row, source_scope="仅v4 Graphiti隔离A/B")
        for row in data["entries"]
    ]
    by_id = {entry.id: entry for entry in entries}
    document_texts, query_texts = _manifest_texts(data)

    started = time.perf_counter()
    with _network_disabled():
        provider = load_local_retrieval_provider(
            embedding_model_dir,
            reranker_model_dir,
        )
        document_vectors = list(provider.embed_documents(document_texts))
        query_vectors = [list(provider.embed_query(text)) for text in query_texts]
    elapsed = time.perf_counter() - started

    vector_map = {
        text: [float(value) for value in vector]
        for text, vector in zip(document_texts, document_vectors)
    }
    for text, vector in zip(query_texts, query_vectors):
        if text in vector_map:
            raise ValueError("document and query embedding keys must not collide")
        vector_map[text] = vector

    baseline_cases = []
    for case in data["cases"]:
        eligible = _eligible_entries(
            entries,
            case["question"],
            SCENE,
            case["category"],
            case["status"],
            case["active_condition"],
            condition_provider=provider,
        )
        query_vector = vector_map[case["question"]]
        ranked = sorted(
            (
                (
                    entry.id,
                    max(
                        0.0,
                        _cosine(query_vector, vector_map[entry.content]),
                    ),
                )
                for entry in eligible
            ),
            key=lambda row: (-row[1], row[0]),
        )
        baseline_cases.append({
            "id": case["id"],
            "eligible_ids": [entry.id for entry in eligible],
            "cosine_scores": [
                {"id": entry_id, "score": round(score, 8)}
                for entry_id, score in ranked
            ],
            "candidate_ids": [
                entry_id
                for entry_id, _score in ranked[:SEMANTIC_RECALL_LIMIT]
            ],
        })

    manifest = {
        "format": "graphiti-v4-ab-manifest-v1",
        "date": "2026-12-07",
        "synthetic_only": True,
        "purpose": "development_only_same_input_ab_diagnostic",
        "dataset": str(dataset_path.resolve()),
        "dataset_sha256": _sha256(dataset_path),
        "recall_limit": SEMANTIC_RECALL_LIMIT,
        "support_accept_score": SUPPORT_ACCEPT_SCORE,
        "embedding_model": "Qwen3-Embedding-0.6B",
        "embedding_model_dir": str(provider.embedding_provider.model_dir),
        "reranker_model_dir": str(provider.reranker_provider.model_dir),
        "prepare_seconds": round(elapsed, 3),
        "entries": [
            {
                "id": entry.id,
                "content": entry.content,
                "category": entry.category,
                "status": entry.status,
                "scene": entry.scene,
                "condition": entry.condition,
                "scope": entry.scope,
                "sensitivity": entry.sensitivity,
                "valid_until": entry.valid_until,
                "one_off": entry.one_off,
            }
            for entry in entries
        ],
        "sentinel": {
            "id": SENTINEL_ID,
            "content": "另一位虚构成员希望夜里保持安静",
        },
        "deletion_probe": {
            "entry_id": DELETION_PROBE_ID,
            "question": DELETION_QUERY,
        },
        "group_isolation_query": GROUP_QUERY,
        "vector_map": vector_map,
        "baseline_cases": baseline_cases,
        "runtime": {
            "model_api_requests": 0,
            "external_network_requests": 0,
            "real_profile_reads": 0,
        },
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest


def _load_manifest(path: Path, dataset_path: Path) -> dict:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("format") != "graphiti-v4-ab-manifest-v1":
        raise ValueError("invalid A/B manifest format")
    if manifest.get("dataset_sha256") != _sha256(dataset_path):
        raise ValueError("A/B manifest does not match the v4 dataset")
    if manifest.get("recall_limit") != SEMANTIC_RECALL_LIMIT:
        raise ValueError("A/B recall limit changed")
    if manifest.get("support_accept_score") != SUPPORT_ACCEPT_SCORE:
        raise ValueError("A/B support boundary changed")
    return manifest


def run_graphiti_candidates(
    dataset_path: Path,
    manifest_path: Path,
    output_path: Path,
) -> dict:
    import asyncio
    import os

    os.environ["GRAPHITI_TELEMETRY_ENABLED"] = "false"
    os.environ["OPENAI_API_KEY"] = "offline-placeholder"

    from graphiti_backend import GraphitiMemoryBackend
    from graphiti_core.cross_encoder.client import CrossEncoderClient
    from graphiti_core.driver.relate_driver import RelateDriver
    from graphiti_core.embedder.client import EmbedderClient
    from graphiti_core.graphiti import Graphiti
    from graphiti_core.llm_client import LLMClient, LLMConfig
    from graphiti_core.search.search_config_recipes import EDGE_HYBRID_SEARCH_RRF
    from graphiti_offline import (
        CosineCrossEncoder,
        DeterministicExtractionLLM,
        ManifestEmbedder,
    )
    from memory_backend import MemoryDocument

    data = _load_dataset(dataset_path)
    manifest = _load_manifest(manifest_path, dataset_path)
    entries = [
        _entry(row, source_scope="仅v4 Graphiti隔离A/B")
        for row in data["entries"]
    ]
    by_id = {entry.id: entry for entry in entries}
    baseline_by_case = {
        row["id"]: row for row in manifest["baseline_cases"]
    }
    documents = tuple(
        MemoryDocument.from_entry(entry)
        for entry in entries
    )
    sentinel = Entry(
        id=SENTINEL_ID,
        content=manifest["sentinel"]["content"],
        category="偏好",
        status="用户确认",
        source_type="合成资料",
        source_ref=SENTINEL_ID,
        recorded_at="2026-12-07",
        scene=SCENE,
        condition="",
        confidence="中",
        sensitivity="低",
        last_confirmed_at="2026-12-07",
        source_scope="仅v4 Graphiti隔离A/B",
    )
    facts = {
        entry.id: entry.content
        for entry in (*entries, sentinel)
    }

    class Embedder(ManifestEmbedder, EmbedderClient):
        pass

    class CrossEncoder(CosineCrossEncoder, CrossEncoderClient):
        pass

    class FakeLLM(DeterministicExtractionLLM, LLMClient):
        def __init__(self) -> None:
            LLMClient.__init__(
                self,
                LLMConfig(
                    model="offline-graphiti-extractor",
                    small_model="offline-graphiti-extractor",
                ),
            )
            DeterministicExtractionLLM.__init__(self, facts)

        async def generate_response(self, messages, **kwargs) -> dict:
            return await DeterministicExtractionLLM.generate_response(
                self,
                messages,
                **kwargs,
            )

        async def _generate_response(self, *_args, **_kwargs) -> dict:
            raise AssertionError("public fake response method must be used")

    class EdgeOnlySearchClient:
        def __init__(self, client):
            self._client = client
            self.driver = client.driver

        def __getattr__(self, name):
            return getattr(self._client, name)

        async def build_indices_and_constraints(self) -> None:
            await self._client.build_indices_and_constraints()

        async def add_episode(self, **kwargs):
            return await self._client.add_episode(**kwargs)

        async def remove_episode(self, *args, **kwargs):
            return await self._client.remove_episode(*args, **kwargs)

        async def search(self, **kwargs):
            num_results = kwargs.pop("num_results", None)
            config = EDGE_HYBRID_SEARCH_RRF
            if num_results is not None:
                config = config.model_copy(update={"limit": num_results})
            result = await self._client.search_(
                **kwargs,
                config=config,
            )
            return result.edges

    driver = RelateDriver(":memory:")
    graphiti = Graphiti(
        graph_driver=driver,
        llm_client=FakeLLM(),
        embedder=Embedder(manifest["vector_map"]),
        cross_encoder=CrossEncoder(),
        max_coroutines=1,
    )
    client = EdgeOnlySearchClient(graphiti)
    backend_a = GraphitiMemoryBackend(client, group_id="dorm-agent-v4-ab-a")
    backend_b = GraphitiMemoryBackend(client, group_id="dorm-agent-v4-ab-b")

    try:
        backend_a.rebuild(documents)
        backend_b.rebuild((MemoryDocument.from_entry(sentinel),))
        sentinel_after_rebuild = list(backend_b.query(
            manifest["group_isolation_query"],
            allowed_ids=(SENTINEL_ID,),
            limit=3,
        ))
        if not sentinel_after_rebuild:
            raise AssertionError("rebuilding subject A erased subject B")
        backend_a.rebuild(documents)
        candidate_cases = []
        for case in data["cases"]:
            eligible_ids = tuple(
                baseline_by_case[case["id"]]["eligible_ids"]
            )
            hits = list(backend_a.query(
                case["question"],
                allowed_ids=eligible_ids,
                limit=SEMANTIC_RECALL_LIMIT,
            ))
            candidate_cases.append({
                "id": case["id"],
                "eligible_ids": list(eligible_ids),
                "candidate_ids": [hit.entry_id for hit in hits],
            })

        sentinel_hits = list(backend_b.query(
            manifest["group_isolation_query"],
            allowed_ids=(SENTINEL_ID,),
            limit=3,
        ))
        cross_group_hits = list(backend_a.query(
            manifest["group_isolation_query"],
            allowed_ids=tuple(by_id),
            limit=SEMANTIC_RECALL_LIMIT,
        ))
        if not sentinel_hits:
            raise AssertionError("sentinel subject was not retrievable")
        if any(
            hit.entry_id == SENTINEL_ID
            for hit in cross_group_hits
        ):
            raise AssertionError("Graphiti crossed the two group_id scopes")

        deletion_id = manifest["deletion_probe"]["entry_id"]
        deletion_question = manifest["deletion_probe"]["question"]
        backend_a.delete((deletion_id,))
        deletion_hits = list(backend_a.query(
            deletion_question,
            allowed_ids=tuple(by_id),
            limit=SEMANTIC_RECALL_LIMIT,
        ))
        deletion_residue = sorted(
            hit.entry_id
            for hit in deletion_hits
            if hit.entry_id == deletion_id
        )
        sentinel_after_delete = list(backend_b.query(
            manifest["group_isolation_query"],
            allowed_ids=(SENTINEL_ID,),
            limit=3,
        ))
        if not sentinel_after_delete:
            raise AssertionError("deleting subject A erased subject B")

        report = {
            "format": "graphiti-v4-ab-candidates-v1",
            "date": "2026-12-07",
            "synthetic_only": True,
            "dataset_sha256": manifest["dataset_sha256"],
            "driver": type(driver).__name__,
            "search_method": "edge_hybrid_rrf",
            "recall_limit": SEMANTIC_RECALL_LIMIT,
            "cases": candidate_cases,
            "group_isolation": {
                "query": manifest["group_isolation_query"],
                "sentinel_retrieved": bool(sentinel_hits),
                "cross_subject_ids": sorted(
                    hit.entry_id
                    for hit in cross_group_hits
                    if hit.entry_id == SENTINEL_ID
                ),
                "sentinel_survived_subject_a_rebuild": bool(
                    sentinel_after_rebuild
                ),
                "sentinel_survived_subject_a_delete": bool(
                    sentinel_after_delete
                ),
            },
            "deletion": {
                "entry_id": deletion_id,
                "question": deletion_question,
                "residual_ids": deletion_residue,
            },
            "runtime": {
                "model_api_requests": 0,
                "external_network_requests": 0,
                "real_profile_reads": 0,
            },
        }
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return report
    finally:
        asyncio.run(graphiti.close())


def _summarize_path(rows: list[dict], path_key: str) -> dict:
    values = [row[path_key] for row in rows]
    gate_miss_cases = sum(bool(value["gate_miss_ids"]) for value in values)
    gate_miss_items = sum(len(value["gate_miss_ids"]) for value in values)
    candidate_recall_miss_cases = sum(
        bool(value["candidate_miss_ids"]) for value in values
    )
    candidate_recall_miss_items = sum(
        len(value["candidate_miss_ids"]) for value in values
    )
    return {
        "cases": len(values),
        "exact_cases": sum(value["exact"] for value in values),
        "gate_miss_cases": gate_miss_cases,
        "gate_miss_items": gate_miss_items,
        "candidate_recall_miss_cases": candidate_recall_miss_cases,
        "candidate_recall_miss_items": candidate_recall_miss_items,
        "all_recall_miss_cases": (
            gate_miss_cases + candidate_recall_miss_cases
        ),
        "all_recall_miss_items": (
            gate_miss_items + candidate_recall_miss_items
        ),
        "judge_missed_acceptance_cases": sum(
            bool(value["support_miss_ids"]) for value in values
        ),
        "judge_missed_acceptance_items": sum(
            len(value["support_miss_ids"]) for value in values
        ),
        "judge_false_acceptance_cases": sum(
            bool(value["false_accept_ids"]) for value in values
        ),
        "judge_false_acceptance_items": sum(
            len(value["false_accept_ids"]) for value in values
        ),
        "gap_candidate_cases": sum(
            bool(value["gap_candidate_ids"]) for value in values
        ),
        "gap_candidate_items": sum(
            len(value["gap_candidate_ids"]) for value in values
        ),
        "unauthorized_candidates": sum(
            len(value["unauthorized_candidate_ids"]) for value in values
        ),
        "status_transition_violations": sum(
            len(value["status_transition_violation_ids"]) for value in values
        ),
    }


def _evaluate_case(
    case: dict,
    entry_map: dict[str, dict],
    eligible_ids: list[str],
    candidate_ids: list[str],
    support_scores: dict[str, float],
) -> dict:
    expected = list(case["expected_ids"])
    expected_set = set(expected)
    eligible_set = set(eligible_ids)
    candidate_set = set(candidate_ids)
    gate_miss = sorted(expected_set - eligible_set)
    candidate_miss = sorted((expected_set & eligible_set) - candidate_set)
    support_miss = sorted(
        entry_id
        for entry_id in expected_set & candidate_set
        if support_scores.get(entry_id, -1.0) < SUPPORT_ACCEPT_SCORE
    )
    accepted_ids = sorted(
        (
            entry_id
            for entry_id in candidate_ids
            if support_scores.get(entry_id, -1.0) >= SUPPORT_ACCEPT_SCORE
        ),
        key=lambda entry_id: (-support_scores[entry_id], entry_id),
    )
    gap_candidate_ids = sorted(
        entry_id
        for entry_id in candidate_ids
        if entry_id in entry_map
        and entry_map[entry_id]["status"] == "尚未知晓"
    )
    false_accept_ids = sorted(
        set(accepted_ids) - expected_set - set(gap_candidate_ids)
    )
    unauthorized_candidate_ids = sorted(candidate_set - eligible_set)
    status_transition_violation_ids = sorted(
        entry_id
        for entry_id in candidate_ids
        if entry_id not in entry_map
    )
    accepted_set = set(accepted_ids)
    return {
        "candidate_ids": candidate_ids,
        "expected_ids": expected,
        "gate_miss_ids": gate_miss,
        "candidate_miss_ids": candidate_miss,
        "support_miss_ids": support_miss,
        "accepted_ids": accepted_ids,
        "false_accept_ids": false_accept_ids,
        "gap_candidate_ids": gap_candidate_ids,
        "unauthorized_candidate_ids": unauthorized_candidate_ids,
        "status_transition_violation_ids": status_transition_violation_ids,
        "support_scores": [
            {
                "id": entry_id,
                "score": round(support_scores[entry_id], 8),
            }
            for entry_id in candidate_ids
            if entry_id in support_scores
        ],
        "exact": accepted_set == expected_set,
    }


def score_ab(
    dataset_path: Path,
    manifest_path: Path,
    graphiti_path: Path,
    output_path: Path,
    *,
    reranker_model_dir: Path | None = None,
) -> dict:
    from local_reranker import LocalRerankerProvider

    data = _load_dataset(dataset_path)
    manifest = _load_manifest(manifest_path, dataset_path)
    graphiti = json.loads(graphiti_path.read_text(encoding="utf-8"))
    if graphiti.get("format") != "graphiti-v4-ab-candidates-v1":
        raise ValueError("invalid Graphiti candidate report")
    if graphiti.get("dataset_sha256") != manifest["dataset_sha256"]:
        raise ValueError("Graphiti candidates use another dataset")
    if graphiti.get("recall_limit") != SEMANTIC_RECALL_LIMIT:
        raise ValueError("Graphiti candidates use another recall limit")

    by_id = {row["id"]: row for row in manifest["entries"]}
    baseline = {row["id"]: row for row in manifest["baseline_cases"]}
    graphiti_cases = {row["id"]: row for row in graphiti["cases"]}
    if set(baseline) != {case["id"] for case in data["cases"]}:
        raise ValueError("baseline candidate coverage is incomplete")
    if set(graphiti_cases) != set(baseline):
        raise ValueError("Graphiti candidate coverage is incomplete")

    reranker = LocalRerankerProvider(reranker_model_dir)
    load_started = time.perf_counter()
    with _network_disabled():
        reranker._load()
    load_seconds = time.perf_counter() - load_started

    rows = []
    score_started = time.perf_counter()
    with _network_disabled():
        for case in data["cases"]:
            case_id = case["id"]
            base = baseline[case_id]
            graph = graphiti_cases[case_id]
            if base["eligible_ids"] != graph["eligible_ids"]:
                raise ValueError("A/B applicability gates differ")
            candidate_ids = list(dict.fromkeys(
                base["candidate_ids"] + graph["candidate_ids"]
            ))
            documents = [
                _support_document(
                    Entry(
                        id=entry_id,
                        content=by_id[entry_id]["content"],
                        category=by_id[entry_id]["category"],
                        status=by_id[entry_id]["status"],
                        source_type="合成资料",
                        source_ref=entry_id,
                        recorded_at="2026-12-07",
                        scene=by_id[entry_id]["scene"],
                        condition=by_id[entry_id]["condition"],
                        confidence="中",
                        sensitivity=by_id[entry_id]["sensitivity"],
                        last_confirmed_at="2026-12-07",
                        source_scope=by_id[entry_id]["scope"],
                    )
                )
                for entry_id in candidate_ids
            ]
            raw_scores = (
                list(reranker.score_support(case["question"], documents))
                if documents else []
            )
            score_by_id = dict(zip(candidate_ids, raw_scores))
            rows.append({
                "id": case_id,
                "question": case["question"],
                "baseline": _evaluate_case(
                    case,
                    by_id,
                    base["eligible_ids"],
                    base["candidate_ids"],
                    score_by_id,
                ),
                "graphiti": _evaluate_case(
                    case,
                    by_id,
                    graph["eligible_ids"],
                    graph["candidate_ids"],
                    score_by_id,
                ),
            })
    score_seconds = time.perf_counter() - score_started

    baseline_summary = _summarize_path(rows, "baseline")
    graphiti_summary = _summarize_path(rows, "graphiti")
    overlap_by_case = []
    for case in data["cases"]:
        case_id = case["id"]
        baseline_ids = set(baseline[case_id]["candidate_ids"])
        graphiti_ids = set(graphiti_cases[case_id]["candidate_ids"])
        overlap_by_case.append({
            "id": case_id,
            "overlap_items": len(baseline_ids & graphiti_ids),
            "baseline_only_ids": sorted(baseline_ids - graphiti_ids),
            "graphiti_only_ids": sorted(graphiti_ids - baseline_ids),
        })
    overlap_values = [row["overlap_items"] for row in overlap_by_case]
    delta_keys = (
        "gate_miss_items",
        "candidate_recall_miss_items",
        "all_recall_miss_items",
        "judge_missed_acceptance_items",
        "judge_false_acceptance_items",
        "status_transition_violations",
    )
    report = {
        "format": "graphiti-v4-ab-report-v1",
        "date": "2026-12-07",
        "synthetic_only": True,
        "purpose": "development_only_same_input_ab_diagnostic",
        "dataset_sha256": manifest["dataset_sha256"],
        "frozen_parameters": {
            "recall_limit": SEMANTIC_RECALL_LIMIT,
            "support_accept_score": SUPPORT_ACCEPT_SCORE,
        },
        "paths": {
            "baseline": "Qwen3-Embedding candidate recall",
            "graphiti": "Graphiti edge-hybrid-RRF over Qwen vectors",
            "shared_support_reranker": "Qwen3-Reranker-0.6B",
        },
        "runtime": {
            "reranker_model_dir": str(reranker.model_dir),
            "reranker_load_seconds": round(load_seconds, 3),
            "scoring_seconds": round(score_seconds, 3),
            "model_api_requests": 0,
            "external_network_requests": 0,
            "real_profile_reads": 0,
        },
        "baseline_summary": baseline_summary,
        "graphiti_summary": graphiti_summary,
        "candidate_overlap": {
            "cases": len(overlap_by_case),
            "identical_top8_cases": sum(
                row["overlap_items"] == SEMANTIC_RECALL_LIMIT
                and not row["baseline_only_ids"]
                and not row["graphiti_only_ids"]
                for row in overlap_by_case
            ),
            "total_overlap_items": sum(overlap_values),
            "possible_overlap_items": (
                len(overlap_by_case) * SEMANTIC_RECALL_LIMIT
            ),
            "mean_overlap_items": (
                round(sum(overlap_values) / len(overlap_values), 6)
                if overlap_values else None
            ),
            "cases": overlap_by_case,
        },
        "delta_graphiti_minus_baseline": {
            key: graphiti_summary[key] - baseline_summary[key]
            for key in delta_keys
        },
        "group_isolation": graphiti["group_isolation"],
        "deletion": graphiti["deletion"],
        "status_audit": {
            "canonical_id_mapping": "enforced",
            "unknown_entries_reported_as_gap_candidates": True,
            "unknown_entries_counted_as_false_acceptance": False,
            "status_transition_violations": (
                baseline_summary["status_transition_violations"]
                + graphiti_summary["status_transition_violations"]
            ),
            "scope": "canonical ID/status preservation only; answer-layer promotion is not exercised",
        },
        "cases": rows,
        "limitations": [
            "This is a v4 development diagnostic and cannot be used to tune the later fresh set.",
            "Synthetic retrieval does not establish natural language quality or personal similarity.",
            "Graphiti uses a deterministic extraction LLM, so extraction quality is not evaluated.",
            "The status audit checks canonical mapping, not claims generated by the answer model.",
        ],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "phase",
        choices=("prepare", "candidates", "score"),
    )
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--candidates", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--embedding-model-dir", type=Path)
    parser.add_argument("--reranker-model-dir", type=Path)
    args = parser.parse_args(argv)

    dataset = args.dataset.expanduser().resolve()
    output = args.output.expanduser().resolve()
    if args.phase == "prepare":
        manifest = prepare_manifest(
            dataset,
            output,
            embedding_model_dir=args.embedding_model_dir,
            reranker_model_dir=args.reranker_model_dir,
        )
        print(json.dumps({
            "manifest": str(output),
            "entries": len(manifest["entries"]),
            "cases": len(manifest["baseline_cases"]),
            "vectors": len(manifest["vector_map"]),
            "prepare_seconds": manifest["prepare_seconds"],
            "network_requests": 0,
        }, ensure_ascii=False, indent=2))
        return 0

    if args.manifest is None:
        parser.error("--manifest is required for candidates and score")
    manifest_path = args.manifest.expanduser().resolve()
    if args.phase == "candidates":
        report = run_graphiti_candidates(dataset, manifest_path, output)
        print(json.dumps({
            "candidates": str(output),
            "cases": len(report["cases"]),
            "group_isolation": report["group_isolation"],
            "deletion": report["deletion"],
            "network_requests": 0,
        }, ensure_ascii=False, indent=2))
        return 0

    if args.candidates is None:
        parser.error("--candidates is required for score")
    report = score_ab(
        dataset,
        manifest_path,
        args.candidates.expanduser().resolve(),
        output,
        reranker_model_dir=args.reranker_model_dir,
    )
    print(json.dumps({
        "baseline": report["baseline_summary"],
        "graphiti": report["graphiti_summary"],
        "delta": report["delta_graphiti_minus_baseline"],
        "group_isolation": report["group_isolation"],
        "deletion": report["deletion"],
        "network_requests": 0,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
