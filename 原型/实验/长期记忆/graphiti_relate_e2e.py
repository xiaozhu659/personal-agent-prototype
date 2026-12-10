"""Offline Graphiti + Relate end-to-end experiment.

This script uses fictional profile entries, deterministic fake model clients,
and an in-memory Relate graph. It never reads API keys, real profile content,
or makes a network model request.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import json
import os
from pathlib import Path
import sys

os.environ["GRAPHITI_TELEMETRY_ENABLED"] = "false"
os.environ["OPENAI_API_KEY"] = "offline-placeholder"

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from graphiti_backend import GraphitiMemoryBackend
from graphiti_offline import (
    CosineCrossEncoder,
    DeterministicExtractionLLM,
    HashEmbedder,
)
from memory_backend import MemoryDocument


@dataclass(frozen=True)
class FictionalEntry:
    entry_id: str
    content: str


ENTRIES_A = (
    FictionalEntry("A-CLEAN", "希望先商量公共区清洁安排"),
    FictionalEntry("A-LIGHT", "希望提前商量宿舍关灯时间"),
)
ENTRIES_B = (FictionalEntry("B-CLEAN", "愿意轮流负责公共区清洁"),)


def _document(entry: FictionalEntry) -> MemoryDocument:
    return MemoryDocument(
        entry_id=entry.entry_id,
        content=entry.content,
        category="偏好",
        status="用户确认",
        scene="大学同居室友｜学校分配宿舍，事先不能挑选室友",
        condition="",
        scope="仅虚构宿舍实验",
        sensitivity="低",
        valid_until="",
        one_off=False,
    )


def _assert_hits(
    backend: GraphitiMemoryBackend,
    question: str,
    allowed: tuple[str, ...],
    expected_first: str,
) -> None:
    hits = list(backend.query(question, allowed_ids=allowed, limit=3))
    if not hits or hits[0].entry_id != expected_first:
        raise AssertionError(
            f"expected {expected_first} first for {question!r}, got {hits!r}"
        )
    if any(hit.entry_id not in allowed for hit in hits):
        raise AssertionError(f"backend returned an ID outside its allowed set: {hits!r}")


def main() -> None:
    from graphiti_core.cross_encoder.client import CrossEncoderClient
    from graphiti_core.driver.relate_driver import RelateDriver
    from graphiti_core.embedder.client import EmbedderClient
    from graphiti_core.graphiti import Graphiti
    from graphiti_core.llm_client import LLMConfig, LLMClient

    class Embedder(HashEmbedder, EmbedderClient):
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
            DeterministicExtractionLLM.__init__(
                self,
                {
                    entry.entry_id: entry.content
                    for entry in (*ENTRIES_A, *ENTRIES_B)
                },
            )

        async def generate_response(self, messages, **kwargs) -> dict:
            return await DeterministicExtractionLLM.generate_response(
                self,
                messages,
                **kwargs,
            )

        async def _generate_response(self, *_args, **_kwargs) -> dict:
            raise AssertionError("the public fake response method must be used")

    driver = RelateDriver(":memory:")
    graphiti = Graphiti(
        graph_driver=driver,
        llm_client=FakeLLM(),
        embedder=Embedder(),
        cross_encoder=CrossEncoder(),
        max_coroutines=1,
    )

    try:
        backend_a = GraphitiMemoryBackend(graphiti, group_id="fictional-subject-a")
        backend_b = GraphitiMemoryBackend(graphiti, group_id="fictional-subject-b")

        backend_a.rebuild(tuple(_document(entry) for entry in ENTRIES_A))
        backend_b.rebuild(tuple(_document(entry) for entry in ENTRIES_B))

        ids_a = tuple(entry.entry_id for entry in ENTRIES_A)
        ids_b = tuple(entry.entry_id for entry in ENTRIES_B)
        _assert_hits(backend_a, "公共区清洁怎么安排", ids_a, "A-CLEAN")
        _assert_hits(backend_a, "晚上关灯时间怎么商量", ids_a, "A-LIGHT")
        _assert_hits(backend_b, "公共区清洁怎么安排", ids_b, "B-CLEAN")

        # Rebuilding one subject must not erase another subject's projection.
        backend_a.rebuild(tuple(_document(entry) for entry in ENTRIES_A))
        _assert_hits(backend_b, "公共区清洁怎么安排", ids_b, "B-CLEAN")

        backend_a.delete(("A-CLEAN",))
        remaining_a = tuple(backend_a.query(
            "公共区清洁怎么安排",
            allowed_ids=ids_a,
            limit=3,
        ))
        if any(hit.entry_id == "A-CLEAN" for hit in remaining_a):
            raise AssertionError("deleted canonical entry remained searchable")
        _assert_hits(backend_b, "公共区清洁怎么安排", ids_b, "B-CLEAN")

        summary = {
            "driver": type(driver).__name__,
            "indexed_subject_a": len(ENTRIES_A),
            "indexed_subject_b": len(ENTRIES_B),
            "group_isolation": "passed",
            "rebuild_isolation": "passed",
            "deletion": "passed",
            "canonical_id_mapping": "passed",
            "external_model_calls": 0,
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    finally:
        asyncio.run(graphiti.close())


if __name__ == "__main__":
    main()
