"""Persistence, restart recovery and audit-chain tests for v19."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
V18_ROOT = HERE.parent
if str(V18_ROOT) not in sys.path:
    sys.path.insert(0, str(V18_ROOT))

from store import (  # noqa: E402
    GENESIS_HASH,
    RunNotFoundError,
    SimulationStore,
    StoreCapacityError,
    StoreIntegrityError,
)


class SimulationStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp.name) / "runs.sqlite3"
        self.store = SimulationStore(self.db_path, max_runs=20)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_start_get_and_read_only_replay_survive_store_reconstruction(self) -> None:
        run = self.store.start()
        run_id = run["run_id"]
        self.assertEqual(run["result"]["stats"]["planned_days"], 5)
        self.assertEqual(run["result"]["stats"]["typed_expressions_validated"], 20)
        self.assertEqual(
            run["action_contract_summary"]["by_expression_provider"],
            {"offline_v38_typed_personal_core": 20},
        )
        self.assertEqual(run["external_model_calls"], 0)
        saved = self.store.get(run_id)
        self.assertEqual(saved, run)
        self.assertIsNot(saved, run)
        saved["nodes"][0]["title"] = "mutated local copy"
        self.assertNotEqual(self.store.get(run_id)["nodes"][0]["title"], "mutated local copy")
        reopened = SimulationStore(self.db_path, max_runs=20)
        self.assertEqual(reopened.get(run_id), run)
        summary = reopened.summary()
        self.assertEqual(summary["saved_runs"], 1)
        self.assertEqual(summary["saved_audit_events"], 1)
        self.assertTrue(summary["persistent_sqlite"])
        integrity = reopened.verify_integrity()
        self.assertTrue(integrity["ok"], integrity)
        self.assertEqual(integrity["checked_runs"], 1)
        self.assertEqual(integrity["checked_events"], 1)
        events = reopened.audit_events()
        self.assertEqual(events[0]["event_type"], "run_created")
        self.assertEqual(events[0]["prev_hash"], GENESIS_HASH)

    def test_branch_restores_checkpoints_and_continues_after_restart(self) -> None:
        source = self.store.start(
            {"proactive_scenario": "discussion-delay-40"},
        )
        branch = self.store.branch(
            source["run_id"],
            from_node="N01",
            changes=[
                {
                    "actor_id": "synthetic-tang",
                    "traits": {"fairness": 0.85, "generosity": 0.85},
                }
            ],
        )
        self.assertEqual(branch["parent"]["run_id"], source["run_id"])
        self.assertEqual(branch["nodes"][0], source["nodes"][0])
        self.assertEqual(
            branch["result"]["proactive"]["decisions"][0]["decision"],
            "offer_bounded_alternative",
        )
        self.assertEqual(self.store.get(source["run_id"]), source)
        reopened = SimulationStore(self.db_path, max_runs=20)
        branch_again = reopened.branch(
            branch["run_id"],
            from_node="N01",
            changes=[
                {
                    "actor_id": "synthetic-tang",
                    "traits": {"order": 0.95, "planning": 0.95},
                }
            ],
        )
        self.assertEqual(branch_again["parent"]["run_id"], branch["run_id"])
        self.assertEqual(
            branch_again["result"]["proactive"]["decisions"][0]["decision"],
            "move_own_speaking_task",
        )
        events = reopened.audit_events()
        self.assertEqual(
            [event["event_type"] for event in events],
            ["run_created", "branch_created", "branch_created"],
        )
        self.assertEqual([event["event_seq"] for event in events], [1, 2, 3])
        for previous, current in zip(events, events[1:]):
            self.assertEqual(current["prev_hash"], previous["event_hash"])
        self.assertTrue(reopened.verify_integrity()["ok"])

    def test_missing_run_and_capacity_fail_closed(self) -> None:
        with self.assertRaises(RunNotFoundError):
            self.store.get("run-0000000000")
        limited = SimulationStore(Path(self.temp.name) / "limited.sqlite3", max_runs=2)
        first = limited.start()
        limited.branch(
            first["run_id"],
            from_node="N01",
            changes=[
                {
                    "actor_id": "synthetic-tang",
                    "traits": {"fairness": 0.85},
                }
            ],
        )
        with self.assertRaises(StoreCapacityError):
            limited.start()
        self.assertEqual(limited.summary()["saved_runs"], 2)
        self.assertTrue(limited.verify_integrity()["ok"])

    def test_artifact_tampering_is_detected_by_verify_and_get(self) -> None:
        run = self.store.start()
        run_id = run["run_id"]
        with closing(sqlite3.connect(self.db_path)) as connection:
            raw = connection.execute(
                "SELECT artifact_json FROM simulation_runs WHERE run_id = ?",
                (run_id,),
            ).fetchone()[0]
            payload = json.loads(raw)
            payload["run"]["result"]["headline"] = "tampered"
            connection.execute(
                "UPDATE simulation_runs SET artifact_json = ? WHERE run_id = ?",
                (json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")), run_id),
            )
            connection.commit()
        integrity = self.store.verify_integrity()
        self.assertFalse(integrity["ok"])
        self.assertTrue(any("artifact hash mismatch" in item for item in integrity["errors"]))
        with self.assertRaises(StoreIntegrityError):
            self.store.get(run_id)

    def test_trace_tampering_with_rehashed_artifact_is_detected(self) -> None:
        run = self.store.start()
        run_id = run["run_id"]
        with closing(sqlite3.connect(self.db_path)) as connection:
            row = connection.execute(
                "SELECT artifact_json, artifact_hash FROM simulation_runs WHERE run_id = ?",
                (run_id,),
            ).fetchone()
            payload = json.loads(row[0])
            payload["run"]["result"]["headline"] = "tampered and rehashed"
            encoded = json.dumps(
                payload,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            new_hash = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
            connection.execute(
                "UPDATE simulation_runs SET artifact_json = ?, artifact_hash = ? WHERE run_id = ?",
                (encoded, new_hash, run_id),
            )
            connection.commit()
        with self.assertRaises(StoreIntegrityError):
            self.store.get(run_id)
        integrity = self.store.verify_integrity()
        self.assertFalse(integrity["ok"])
        self.assertTrue(any("trace digest" in item for item in integrity["errors"]))

    def test_audit_event_tampering_breaks_hash_chain(self) -> None:
        self.store.start()
        with closing(sqlite3.connect(self.db_path)) as connection:
            connection.execute(
                "UPDATE simulation_audit_events SET event_type = 'edited' WHERE event_seq = 1"
            )
            connection.commit()
        integrity = self.store.verify_integrity()
        self.assertFalse(integrity["ok"])
        self.assertTrue(any("hash mismatch" in item for item in integrity["errors"]))

    def test_parallel_creations_append_one_contiguous_audit_chain(self) -> None:
        def create(index: int) -> str:
            return self.store.start({"seed": index})["run_id"]

        with ThreadPoolExecutor(max_workers=4) as pool:
            run_ids = list(pool.map(create, range(8)))
        self.assertEqual(len(set(run_ids)), 8)
        events = self.store.audit_events()
        self.assertEqual(len(events), 8)
        self.assertEqual([event["event_seq"] for event in events], list(range(1, 9)))
        for previous, current in zip(events, events[1:]):
            self.assertEqual(current["prev_hash"], previous["event_hash"])
        self.assertTrue(self.store.verify_integrity()["ok"])


if __name__ == "__main__":
    unittest.main()
