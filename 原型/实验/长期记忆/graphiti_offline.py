"""Deterministic offline clients shared by Graphiti experiments."""

from __future__ import annotations

from collections.abc import Mapping
import json
import math
import re


def vectorize(text: str, dimension: int = 8) -> list[float]:
    vector = [0.01] * dimension
    themes = {
        "清洁": 0,
        "打扫": 0,
        "关灯": 1 % dimension,
        "灯光": 1 % dimension,
        "声音": 2 % dimension,
        "安静": 2 % dimension,
        "床位": 3 % dimension,
        "通风": 4 % dimension,
    }
    for token, index in themes.items():
        if token in text:
            vector[index] += 1.0
    if max(vector) == 0.01:
        digest = sum((index + 1) * ord(char) for index, char in enumerate(text))
        vector[digest % dimension] += 0.5
    norm = math.sqrt(sum(value * value for value in vector))
    return [value / norm for value in vector]


def cosine(left: list[float], right: list[float]) -> float:
    return sum(a * b for a, b in zip(left, right))


class HashEmbedder:
    async def create(self, input_data) -> list[float]:
        if isinstance(input_data, str):
            return vectorize(input_data)
        if isinstance(input_data, list) and input_data:
            return vectorize(str(input_data[0]))
        raise ValueError("offline embedder requires at least one input")

    async def create_batch(self, input_data_list: list[str]) -> list[list[float]]:
        return [vectorize(text) for text in input_data_list]


class ManifestEmbedder:
    """Serve precomputed vectors and reject any unrecorded Graphiti input."""

    def __init__(self, vectors: Mapping[str, list[float]]):
        if not vectors:
            raise ValueError("manifest embedder requires vectors")
        normalized: dict[str, tuple[float, ...]] = {}
        dimension = None
        for text, values in vectors.items():
            if not isinstance(text, str) or not text:
                raise ValueError("manifest embedder keys must be non-empty text")
            vector = tuple(float(value) for value in values)
            if not vector or not all(math.isfinite(value) for value in vector):
                raise ValueError("manifest embedder vectors must be finite")
            if dimension is None:
                dimension = len(vector)
            elif len(vector) != dimension:
                raise ValueError("manifest embedder vectors must share one dimension")
            normalized[text] = vector
        self._vectors = normalized

    @property
    def texts(self) -> frozenset[str]:
        return frozenset(self._vectors)

    def _lookup(self, text: str) -> list[float]:
        if text not in self._vectors:
            preview = text.replace("\n", " ")[:80]
            raise KeyError(f"manifest embedder has no vector for: {preview!r}")
        return list(self._vectors[text])

    async def create(self, input_data) -> list[float]:
        if isinstance(input_data, str):
            return self._lookup(input_data)
        if isinstance(input_data, list) and len(input_data) == 1:
            return self._lookup(str(input_data[0]))
        raise ValueError("manifest embedder requires exactly one input")

    async def create_batch(self, input_data_list: list[str]) -> list[list[float]]:
        return [self._lookup(text) for text in input_data_list]


class CosineCrossEncoder:
    async def rank(self, query: str, passages: list[str]) -> list[tuple[str, float]]:
        query_vector = vectorize(query)
        ranked = [
            (passage, cosine(query_vector, vectorize(passage)))
            for passage in passages
        ]
        return sorted(ranked, key=lambda item: (-item[1], item[0]))


class DeterministicExtractionLLM:
    """Turn canonical entry facts into Graphiti episodes without a model call."""

    def __init__(self, facts: Mapping[str, str]):
        if not facts:
            raise ValueError("offline extraction facts must not be empty")
        self.facts = dict(facts)

    def _entry_id(self, messages) -> str:
        text = "\n".join(
            getattr(message, "content", str(message)) for message in messages
        )
        matches = [
            (text.rfind(entry_id), entry_id)
            for entry_id in self.facts
            if entry_id in text
        ]
        if matches:
            return max(matches, key=lambda item: item[0])[1]
        raise RuntimeError("offline LLM could not identify a canonical entry")

    async def generate_response(
        self,
        messages,
        response_model=None,
        **kwargs,
    ) -> dict:
        prompt_name = str(kwargs.get("prompt_name", ""))
        model_name = getattr(response_model, "__name__", "")

        if prompt_name == "extract_nodes.extract_json":
            entry_id = self._entry_id(messages)
            return {
                "extracted_entities": [
                    {"name": f"{entry_id}::本人", "entity_type_id": 0},
                    {"name": f"{entry_id}::宿舍", "entity_type_id": 0},
                ]
            }

        if prompt_name == "extract_edges.edge":
            entry_id = self._entry_id(messages)
            return {
                "edges": [{
                    "source_entity_name": f"{entry_id}::本人",
                    "target_entity_name": f"{entry_id}::宿舍",
                    "relation_type": "HAS_DORM_PREFERENCE",
                    "fact": self.facts[entry_id],
                    "valid_at": "2026-12-07T00:00:00Z",
                    "invalid_at": None,
                    "episode_indices": [0],
                }]
            }

        if prompt_name == "dedupe_nodes.nodes":
            text = "\n".join(
                getattr(message, "content", str(message))
                for message in messages
            )
            match = re.search(
                r"<ENTITIES>\s*(\[.*?\])\s*</ENTITIES>",
                text,
                flags=re.DOTALL,
            )
            if match is None:
                raise RuntimeError("offline LLM could not parse extracted entities")
            entities = json.loads(match.group(1))
            return {
                "entity_resolutions": [
                    {
                        "id": int(entity["id"]),
                        "name": str(entity["name"]),
                        "duplicate_candidate_id": -1,
                    }
                    for entity in entities
                ]
            }
        if prompt_name == "dedupe_edges.resolve_edge":
            return {"duplicate_facts": [], "contradicted_facts": []}
        if prompt_name in {
            "extract_nodes.extract_summaries_batch",
            "extract_nodes.extract_entity_summaries_from_episodes",
        }:
            return {"summaries": []}
        if prompt_name == "extract_edges.extract_timestamps":
            return {"valid_at": None, "invalid_at": None}
        if prompt_name == "extract_edges.extract_timestamps_batch":
            return {"timestamps": []}
        if "summar" in prompt_name:
            return {"summary": ""}

        if model_name == "ExtractedEntities":
            return {"extracted_entities": []}
        if model_name == "ExtractedEdges":
            return {"edges": []}
        if model_name == "NodeResolutions":
            return {"entity_resolutions": []}
        if model_name == "EdgeDuplicate":
            return {"duplicate_facts": [], "contradicted_facts": []}
        if model_name == "SummarizedEntities":
            return {"summaries": []}

        raise RuntimeError(
            f"unexpected offline Graphiti prompt: {prompt_name or model_name}"
        )
