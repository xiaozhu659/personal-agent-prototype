"""Optional Graphiti adapter for the verified long-term memory boundary.

The module deliberately does not import or initialize Graphiti at import time.
Callers must provide an existing Graphiti-compatible client to the experiment
entry point. This keeps the default desktop path offline and dependency-free.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Collection, Sequence
from datetime import datetime, timezone
import json
from typing import Any, Protocol
from uuid import NAMESPACE_URL, uuid5

from memory_backend import MemoryBackendError, MemoryDocument, MemoryHit


class GraphitiClient(Protocol):
    """The small Graphiti surface used by the adapter."""

    driver: object

    async def build_indices_and_constraints(self) -> None: ...

    async def add_episode(self, **kwargs: Any) -> object: ...

    async def search(self, **kwargs: Any) -> Sequence[object]: ...

    async def remove_episode(self, *args: Any, **kwargs: Any) -> object: ...


def graphiti_episode_uuid(group_id: str, entry_id: str) -> str:
    """Return a stable episode UUID without storing a second ID mapping."""
    if not group_id.strip():
        raise ValueError("Graphiti group_id 不能为空")
    if not entry_id.strip():
        raise ValueError("画像条目 ID 不能为空")
    return str(uuid5(NAMESPACE_URL, f"dorm-agent:{group_id}:{entry_id}"))


def _episode_body(document: MemoryDocument) -> str:
    return json.dumps({
        "entry_id": document.entry_id,
        "content": document.content,
        "category": document.category,
        "status": document.status,
        "scene": document.scene,
        "condition": document.condition,
        "scope": document.scope,
        "valid_until": document.valid_until,
        "one_off": document.one_off,
    }, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class GraphitiBackendError(MemoryBackendError):
    """The optional Graphiti adapter could not complete an operation."""


class GraphitiMemoryBackend:
    """Graphiti adapter that returns only canonical entry IDs.

    Scores are rank-derived ordering hints. They must never be treated as
    evidence-support scores by the main answer chain.
    """

    name = "graphiti"

    def __init__(
        self,
        client: GraphitiClient,
        *,
        group_id: str,
        reset_group: Callable[[], Awaitable[None]] | None = None,
        episode_source: object | None = None,
        reference_time: datetime | None = None,
    ):
        if not group_id.strip():
            raise ValueError("Graphiti group_id 不能为空")
        self._client = client
        self.group_id = group_id
        self._reset_group = reset_group or self._default_reset_group
        self._episode_source = episode_source
        self._reference_time = reference_time
        self._indices_ready = False

    async def _default_reset_group(self) -> None:
        from graphiti_core.nodes import EpisodicNode

        await EpisodicNode.delete_by_group_id(
            self._client.driver,
            self.group_id,
        )

    @staticmethod
    def _run(operation: Callable[[], Awaitable[Any]]) -> Any:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(operation())
        raise GraphitiBackendError(
            "Graphiti 同步适配器不能在已运行的事件循环中调用"
        )

    def _source(self) -> object:
        if self._episode_source is None:
            from graphiti_core.nodes import EpisodeType

            return EpisodeType.json
        return self._episode_source

    def _time(self) -> datetime:
        return self._reference_time or datetime.now(timezone.utc)

    async def _rebuild(self, documents: Sequence[MemoryDocument]) -> None:
        if not self._indices_ready:
            await self._client.build_indices_and_constraints()
            self._indices_ready = True
        await self._reset_group()
        for document in documents:
            episode_uuid = graphiti_episode_uuid(
                self.group_id,
                document.entry_id,
            )
            await self._prepare_episode(
                document,
                episode_uuid,
            )
            await self._client.add_episode(
                name=f"memory:{document.entry_id}",
                episode_body=_episode_body(document),
                source_description="dorm-agent canonical profile entry",
                reference_time=self._time(),
                source=self._source(),
                group_id=self.group_id,
                uuid=episode_uuid,
            )

    async def _prepare_episode(
        self,
        document: MemoryDocument,
        episode_uuid: str,
    ) -> None:
        """Pre-register a deterministic ID for Graphiti 0.32.1.

        Graphiti treats ``add_episode(uuid=...)`` as an existing-episode
        lookup. The public constructor has no separate insertion-only UUID
        argument, so the adapter creates the episode row first and then lets
        Graphiti run its normal extraction and indexing pipeline.
        """
        resolver = getattr(self._client, "_resolve_request_scope", None)
        if resolver is None:
            # Small test doubles can provide their own UUID semantics.
            return

        from graphiti_core.errors import NodeNotFoundError
        from graphiti_core.nodes import EpisodicNode

        group_id, driver, _ = resolver(self.group_id)
        try:
            await EpisodicNode.get_by_uuid(
                driver,
                episode_uuid,
                group_id=group_id,
            )
            return
        except NodeNotFoundError:
            pass

        episode = EpisodicNode(
            uuid=episode_uuid,
            name=f"memory:{document.entry_id}",
            group_id=group_id,
            labels=[],
            source=self._source(),
            content=_episode_body(document),
            source_description="dorm-agent canonical profile entry",
            created_at=self._time(),
            valid_at=self._time(),
        )
        await episode.save(driver)

    def rebuild(self, documents: Sequence[MemoryDocument]) -> None:
        try:
            self._run(lambda: self._rebuild(documents))
        except MemoryBackendError:
            raise
        except Exception as error:
            raise GraphitiBackendError("Graphiti 记忆索引重建失败") from error

    async def _query(
        self,
        question: str,
        allowed_ids: Collection[str],
        limit: int,
    ) -> Sequence[MemoryHit]:
        by_episode = {
            graphiti_episode_uuid(self.group_id, entry_id): entry_id
            for entry_id in allowed_ids
        }
        edges = await self._client.search(
            query=question,
            group_ids=[self.group_id],
            num_results=max(limit * 4, limit),
        )
        best: dict[str, float] = {}
        for rank, edge in enumerate(edges):
            score = 1.0 / (rank + 1)
            for episode_uuid in getattr(edge, "episodes", ()):
                entry_id = by_episode.get(episode_uuid)
                if entry_id is not None:
                    best[entry_id] = max(best.get(entry_id, 0.0), score)
        return [
            MemoryHit(entry_id, score)
            for entry_id, score in sorted(
                best.items(),
                key=lambda item: (-item[1], item[0]),
            )[:limit]
        ]

    def query(
        self,
        question: str,
        *,
        allowed_ids: Collection[str],
        limit: int,
    ) -> Sequence[MemoryHit]:
        if not question.strip() or not allowed_ids:
            return []
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 64:
            raise ValueError("Graphiti 检索数量必须是 1 到 64 的整数")
        try:
            return self._run(
                lambda: self._query(question.strip(), allowed_ids, limit)
            )
        except MemoryBackendError:
            raise
        except Exception as error:
            raise GraphitiBackendError("Graphiti 记忆检索失败") from error

    async def _delete(self, entry_ids: Collection[str]) -> None:
        for entry_id in entry_ids:
            try:
                await self._client.remove_episode(
                    graphiti_episode_uuid(self.group_id, entry_id),
                    group_id=self.group_id,
                )
            except Exception as error:
                # Graphiti raises NodeNotFoundError when the episode is absent.
                if error.__class__.__name__ != "NodeNotFoundError":
                    raise

    def delete(self, entry_ids: Collection[str]) -> None:
        ids = tuple(dict.fromkeys(entry_id for entry_id in entry_ids if entry_id))
        if not ids:
            return
        try:
            self._run(lambda: self._delete(ids))
        except MemoryBackendError:
            raise
        except Exception as error:
            raise GraphitiBackendError("Graphiti 派生记忆删除失败") from error
