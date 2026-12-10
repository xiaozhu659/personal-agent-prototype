from __future__ import annotations

from datetime import datetime, timezone
from contextlib import closing
import json
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from graphiti_backend import (
    GraphitiBackendError,
    GraphitiMemoryBackend,
    graphiti_episode_uuid,
)
from memory_backend import MemoryDocument, VerifiedMemoryIndex
from profile_fields import SCENE, USER, Entry, timestamp
from storage import Storage


class FakeGraphiti:
    def __init__(self):
        self.driver = object()
        self.index_builds = 0
        self.episodes = []
        self.search_results = []
        self.removed = []
        self.search_calls = []

    async def build_indices_and_constraints(self):
        self.index_builds += 1

    async def add_episode(self, **kwargs):
        self.episodes.append(kwargs)
        return object()

    async def search(self, **kwargs):
        self.search_calls.append(kwargs)
        return list(self.search_results)

    async def remove_episode(self, *args, **kwargs):
        self.removed.append((args, kwargs))


class GraphitiBackendTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = FakeGraphiti()
        self.reset_calls = 0
        self.reference_time = datetime(2026, 12, 7, tzinfo=timezone.utc)

        async def reset_group():
            self.reset_calls += 1

        self.backend = GraphitiMemoryBackend(
            self.client,
            group_id="subject-a",
            reset_group=reset_group,
            episode_source="json",
            reference_time=self.reference_time,
        )

    def document(self, entry_id: str, content: str) -> MemoryDocument:
        return MemoryDocument(
            entry_id=entry_id,
            content=content,
            category="偏好",
            status="用户确认",
            scene="大学同居室友｜学校分配宿舍，事先不能挑选室友",
            condition="",
            scope="虚构测试范围",
            sensitivity="低",
            valid_until="",
            one_off=False,
        )

    def test_rebuild_uses_deterministic_group_scoped_episode_ids(self) -> None:
        documents = (
            self.document("P-A", "希望先商量公共区清洁安排"),
            self.document("P-B", "希望提前商量宿舍关灯时间"),
        )

        self.backend.rebuild(documents)
        self.backend.rebuild(documents)

        self.assertEqual(self.client.index_builds, 1)
        self.assertEqual(self.reset_calls, 2)
        self.assertEqual(len(self.client.episodes), 4)
        self.assertEqual(
            [call["uuid"] for call in self.client.episodes[:2]],
            [
                graphiti_episode_uuid("subject-a", "P-A"),
                graphiti_episode_uuid("subject-a", "P-B"),
            ],
        )
        self.assertNotEqual(
            graphiti_episode_uuid("subject-a", "P-A"),
            graphiti_episode_uuid("subject-b", "P-A"),
        )
        body = json.loads(self.client.episodes[0]["episode_body"])
        self.assertEqual(body["entry_id"], "P-A")
        self.assertNotIn("source_ref", body)
        self.assertEqual(self.client.episodes[0]["reference_time"], self.reference_time)

    def test_rebuild_pre_registers_deterministic_episode_for_real_client(self) -> None:
        class NodeNotFoundError(Exception):
            pass

        saved = []

        class EpisodicNode:
            def __init__(self, **kwargs):
                self.values = kwargs

            @classmethod
            async def get_by_uuid(cls, _driver, _uuid, *, group_id):
                raise NodeNotFoundError(group_id)

            async def save(self, driver):
                saved.append((driver, self.values))

        graphiti_module = type(sys)("graphiti_core")
        errors_module = type(sys)("graphiti_core.errors")
        nodes_module = type(sys)("graphiti_core.nodes")
        errors_module.NodeNotFoundError = NodeNotFoundError
        nodes_module.EpisodicNode = EpisodicNode
        self.client._resolve_request_scope = lambda group_id: (
            group_id,
            "graph-driver",
            object(),
        )

        with patch.dict(sys.modules, {
            "graphiti_core": graphiti_module,
            "graphiti_core.errors": errors_module,
            "graphiti_core.nodes": nodes_module,
        }):
            self.backend.rebuild((self.document("P-A", "希望先商量清洁安排"),))

        self.assertEqual(len(saved), 1)
        driver, values = saved[0]
        self.assertEqual(driver, "graph-driver")
        self.assertEqual(values["uuid"], graphiti_episode_uuid("subject-a", "P-A"))
        self.assertEqual(values["group_id"], "subject-a")
        self.assertEqual(values["valid_at"], self.reference_time)
        self.assertEqual(json.loads(values["content"])["entry_id"], "P-A")

    def test_query_maps_edges_back_to_allowed_entry_ids(self) -> None:
        first_uuid = graphiti_episode_uuid("subject-a", "P-A")
        second_uuid = graphiti_episode_uuid("subject-a", "P-B")
        forbidden_uuid = graphiti_episode_uuid("subject-a", "P-FORBIDDEN")
        self.client.search_results = [
            SimpleNamespace(episodes=[first_uuid, "unknown"]),
            SimpleNamespace(episodes=[second_uuid]),
            SimpleNamespace(episodes=[first_uuid]),
            SimpleNamespace(episodes=[forbidden_uuid]),
        ]

        hits = self.backend.query(
            "宿舍安排怎么商量",
            allowed_ids={"P-A", "P-B"},
            limit=2,
        )

        self.assertEqual([(hit.entry_id, hit.score) for hit in hits], [
            ("P-A", 1.0),
            ("P-B", 0.5),
        ])
        self.assertEqual(self.client.search_calls[0]["group_ids"], ["subject-a"])
        self.assertEqual(self.client.search_calls[0]["num_results"], 8)

    def test_delete_uses_the_same_deterministic_ids(self) -> None:
        self.backend.delete(("P-A", "P-A", ""))

        self.assertEqual(len(self.client.removed), 1)
        args, kwargs = self.client.removed[0]
        self.assertEqual(args, (graphiti_episode_uuid("subject-a", "P-A"),))
        self.assertEqual(kwargs, {"group_id": "subject-a"})

    def test_missing_episode_is_idempotent_but_other_errors_fail(self) -> None:
        class NodeNotFoundError(Exception):
            pass

        async def missing(*_args, **_kwargs):
            raise NodeNotFoundError("already absent")

        self.client.remove_episode = missing
        self.backend.delete(("P-A",))

        async def broken(*_args, **_kwargs):
            raise OSError("database unavailable")

        self.client.remove_episode = broken
        with self.assertRaisesRegex(GraphitiBackendError, "删除失败"):
            self.backend.delete(("P-A",))

    def test_verified_index_keeps_sqlite_as_fact_source(self) -> None:
        with tempfile.TemporaryDirectory() as directory, closing(
            Storage(str(Path(directory) / "profile.sqlite3"))
        ) as store:
            entry_id = store.add_entry(Entry(
                "", "希望先商量公共区清洁安排", "偏好", "模型推断",
                "虚构访谈", "F-GRAPHITI", "", SCENE, "", "中", "低",
                "未确认", source_scope="仅虚构情形",
            ), USER, "虚构 Graphiti 测试")
            store.confirm_entry(entry_id, USER, "虚构逐条确认")
            entry = store.get_entry(entry_id)
            self.client.search_results = [
                SimpleNamespace(episodes=[
                    graphiti_episode_uuid("subject-a", entry_id),
                ]),
            ]
            index = VerifiedMemoryIndex(store, self.backend)

            self.assertEqual(index.rebuild(), 1)
            result = index.search("公共区怎么清洁", [entry])

            self.assertEqual(len(result), 1)
            self.assertEqual(result[0][0].id, entry_id)
            self.assertEqual(result[0][0].status, "用户确认")


if __name__ == "__main__":
    unittest.main(verbosity=2)
