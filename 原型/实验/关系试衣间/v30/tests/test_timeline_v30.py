"""Focused tests for isolated v30 nested-branch timeline presentation."""

from __future__ import annotations

from contextlib import closing
import http.client
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import unittest


HERE = Path(__file__).resolve().parent
V30_ROOT = HERE.parent
if str(V30_ROOT) not in sys.path:
    sys.path.insert(0, str(V30_ROOT))

import runtime  # noqa: E402
from local_server import make_server  # noqa: E402
from presentation_adapter import project_host_boundary_clauses  # noqa: E402
from timeline_store import STORE_SCHEMA, TimelineStore  # noqa: E402


LOW_COOPERATION = [
    {
        "actor_id": "synthetic-tang",
        "traits": {"fairness": 0.05, "generosity": 0.05},
    }
]
HIGH_COOPERATION = [
    {
        "actor_id": "synthetic-tang",
        "traits": {"fairness": 0.85, "generosity": 0.85},
    }
]
UI_BRANCH_PRESETS = {
    "tang_high_cooperation": HIGH_COOPERATION,
    "tang_low_cooperation": LOW_COOPERATION,
    "tang_high_structure": [
        {
            "actor_id": "synthetic-tang",
            "traits": {"order": 0.95, "planning": 0.95},
        }
    ],
    "shen_low_initiative": [
        {
            "actor_id": "synthetic-shen",
            "traits": {"quiet_sensitivity": 0.12, "initiative": 0.1},
        }
    ],
}


class ProjectionTests(unittest.TestCase):
    def test_complete_real_promise_clause_removed_with_punctuation_preserved(self) -> None:
        variants = (
            (
                "可以，只在这次模拟里这样试：先说明。它不是真人的现实承诺。",
                "可以，只在这次模拟里这样试：先说明。",
            ),
            (
                "可以，只在这次模拟里这样试：先说明；它不是真人的现实承诺。",
                "可以，只在这次模拟里这样试：先说明。",
            ),
            (
                "可以，只在这次模拟里这样试：先说明。它不是我们真人的现实承诺。",
                "可以，只在这次模拟里这样试：先说明。",
            ),
        )
        for original, expected in variants:
            projection = project_host_boundary_clauses(original)
            self.assertEqual(projection["dialogue_content"], expected)
            self.assertEqual(len(projection["removed_host_atoms"]), 1)
            self.assertEqual(
                projection["removed_host_atoms"][0]["kind"],
                "host_boundary_clause",
            )

    def test_this_run_arrangement_clause_is_projected_not_broad_keyword_scrubbed(self) -> None:
        original = "我收到这个备选：今晚仍按原计划休息；这是本次模拟里的安排，不是现实承诺。"
        projection = project_host_boundary_clauses(original)
        self.assertEqual(
            projection["dialogue_content"],
            "我收到这个备选：今晚仍按原计划休息。",
        )
        self.assertEqual(len(projection["removed_host_atoms"]), 1)
        untouched = project_host_boundary_clauses("我不把现实承诺当成普通条件。")
        self.assertEqual(
            untouched["dialogue_content"],
            "我不把现实承诺当成普通条件。",
        )
        self.assertEqual(untouched["removed_host_atoms"], [])

    def test_private_v30_module_extends_without_changing_ordinary_v28_function(self) -> None:
        import timeline_presentation as original_v28

        sample = (
            "可以，只在这次模拟里这样试：先说明。它不是真人的现实承诺。"
        )
        self.assertIsNot(runtime.timeline, original_v28)
        self.assertEqual(runtime.timeline.__name__, "relationship_v30_timeline_presentation_private")
        with self.assertRaises(original_v28.TimelinePresentationError) as previous:
            original_v28._dialogue_meaning("accept_simulated_option", sample)
        self.assertEqual(previous.exception.code, "DIALOGUE_ATOM_CONTAINS_HOST_META")
        projected = runtime.timeline._dialogue_meaning(
            "accept_simulated_option",
            sample,
        )
        self.assertEqual(projected, "可以，试行：先说明。")


class RuntimeAndStoreTests(unittest.TestCase):
    def test_default_root_keeps_v29_counts_under_v30_bundle_schema(self) -> None:
        root = runtime.run_offline_timeline("run-0000000030", {})
        self.assertEqual(root["schema"], runtime.ARTIFACT_SCHEMA)
        summary = runtime.summarize_presented_run(root["presented_run"])
        self.assertEqual(
            {
                key: summary[key]
                for key in (
                    "days",
                    "simulated_hours",
                    "nodes",
                    "actions",
                    "bubbles",
                    "host_records",
                    "open_items",
                    "pending_human",
                    "simulated_arrangements",
                )
            },
            {
                "days": 5,
                "simulated_hours": 110,
                "nodes": 12,
                "actions": 20,
                "bubbles": 7,
                "host_records": 13,
                "open_items": 2,
                "pending_human": 1,
                "simulated_arrangements": 0,
            },
        )
        self.assertEqual(root["presented_run"]["external_model_calls"], 0)
        self.assertTrue(root["presentation"]["offline_fixture"])

    def test_previously_rejected_nested_branch_now_presents_full_timeline(self) -> None:
        root = runtime.run_offline_timeline("run-0000000030", {})
        first = runtime.branch_offline_timeline(
            runtime.restore_source_artifact(root),
            run_id="branch-0000000001",
            from_node="N01",
            changes=LOW_COOPERATION,
        )
        second = runtime.branch_offline_timeline(
            runtime.restore_source_artifact(first),
            run_id="branch-8000000001",
            from_node="N06",
            changes=HIGH_COOPERATION,
        )
        summary = runtime.summarize_presented_run(second["presented_run"])
        self.assertEqual(
            {
                key: summary[key]
                for key in (
                    "nodes",
                    "actions",
                    "bubbles",
                    "host_records",
                    "open_items",
                    "pending_human",
                    "simulated_arrangements",
                )
            },
            {
                "nodes": 14,
                "actions": 24,
                "bubbles": 11,
                "host_records": 13,
                "open_items": 2,
                "pending_human": 1,
                "simulated_arrangements": 2,
            },
        )
        entry = next(
            item
            for item in second["presented_run"]["natural_timeline_entries"]
            if item["action_id"] == "A-019"
        )
        self.assertEqual(
            entry["bubble_text"],
            "可以，试行：工作日晚九点后线上活动默认戴耳机，确需外放先说明。",
        )
        self.assertNotIn("现实承诺", entry["bubble_text"])
        self.assertEqual(
            [label["text"] for label in entry["labels"]],
            ["接受模拟内试行", "仅本次推演"],
        )
        self.assertEqual(second["presented_run"]["parent"]["run_id"], first["presented_run"]["run_id"])
        self.assertTrue(
            all(
                item["time_label"].strip()
                for item in second["presented_run"]["natural_timeline_entries"]
            )
        )

    def test_sqlite_root_and_two_level_branch_survive_restart_with_integrity(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "v30.sqlite3"
            store = TimelineStore(path)
            root = store.start()
            root_before = store.get(root["run_id"])
            first = store.branch(
                root["run_id"],
                from_node="N01",
                changes=LOW_COOPERATION,
            )
            first_before = store.get(first["run_id"])
            second = store.branch(
                first["run_id"],
                from_node="N06",
                changes=HIGH_COOPERATION,
            )
            reopened = TimelineStore(path)
            self.assertEqual(reopened.get(root["run_id"]), root_before)
            self.assertEqual(reopened.get(first["run_id"]), first_before)
            self.assertEqual(reopened.get(second["run_id"]), second)
            self.assertEqual(second["parent"]["run_id"], first["run_id"])
            events_before = len(reopened.audit_events())
            reopened.get(root["run_id"])
            reopened.get(first["run_id"])
            reopened.get(second["run_id"])
            self.assertEqual(len(reopened.audit_events()), events_before)
            report = reopened.verify_integrity()
            self.assertTrue(report["ok"])
            self.assertEqual(report["schema"], STORE_SCHEMA)
            self.assertEqual(report["checked_runs"], 3)
            self.assertEqual(report["checked_events"], 3)

    def test_artifact_tamper_is_detected_in_v30_store(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "v30.sqlite3"
            store = TimelineStore(path)
            saved = store.start()
            with closing(sqlite3.connect(path)) as connection:
                connection.execute(
                    "UPDATE timeline_runs SET artifact_json = '{}' WHERE run_id = ?",
                    (saved["run_id"],),
                )
                connection.commit()
            report = store.verify_integrity()
            self.assertFalse(report["ok"])
            self.assertTrue(any("artifact hash mismatch" in item for item in report["errors"]))

    def test_all_forty_four_root_ui_branch_combinations_still_present(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = TimelineStore(Path(temporary) / "v30.sqlite3", max_runs=50)
            root = store.start()
            created = 0
            for node in root["nodes"][:-1]:
                for changes in UI_BRANCH_PRESETS.values():
                    branch = store.branch(
                        root["run_id"],
                        from_node=node["id"],
                        changes=changes,
                    )
                    self.assertGreaterEqual(
                        runtime.summarize_presented_run(branch)["actions"],
                        20,
                    )
                    created += 1
            self.assertEqual(created, 44)
            report = store.verify_integrity()
            self.assertTrue(report["ok"])
            self.assertEqual(report["checked_runs"], 45)


class LocalServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.store = TimelineStore(Path(self.temporary.name) / "server.sqlite3")
        self.server = make_server(0, store=self.store)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.temporary.cleanup()

    def _request(
        self,
        method: str,
        path: str,
        *,
        body: dict[str, object] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers: dict[str, str] = {}
        raw: bytes | None = None
        if body is not None:
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if method == "POST":
            headers["Origin"] = f"http://127.0.0.1:{self.port}"
        connection.request(method, path, body=raw, headers=headers)
        response = connection.getresponse()
        response_body = response.read()
        response_headers = {key.lower(): value for key, value in response.getheaders()}
        connection.close()
        return response.status, response_headers, response_body

    def _json(self, payload: bytes) -> dict[str, object]:
        return json.loads(payload.decode("utf-8"))

    def test_health_and_checked_ui_overlay_declare_nested_branch_capability(self) -> None:
        status, headers, body = self._request("GET", "/api/health")
        self.assertEqual(status, 200)
        health = self._json(body)
        self.assertEqual(
            health["service"],
            "relationship-fitting-room-v30-nested-branch-timeline",
        )
        self.assertTrue(health["nested_branch_rerun"])
        self.assertTrue(health["extended_host_boundary_projection"])
        self.assertTrue(health["reused_v29_workbench_ui_with_v30_branch_flag"])
        self.assertEqual(health["external_model_calls"], 0)
        self.assertIn("DormAgentNestedBranchTimeline/30", headers.get("server", ""))
        status, headers, body = self._request("GET", "/")
        self.assertEqual(status, 200)
        html = body.decode("utf-8")
        self.assertIn("持久时间线工作台 · v30", html)
        self.assertNotIn("v29", html)
        self.assertIn("default-src 'self'", headers["content-security-policy"])
        status, _headers, body = self._request("GET", "/app.js")
        self.assertEqual(status, 200)
        script = body.decode("utf-8")
        self.assertIn(
            "const canCreateBranch = true; // v30 enables nested branch reruns",
            script,
        )
        self.assertNotIn("const canCreateBranch = !run.parent;", script)

    def test_http_runs_root_then_branches_from_branch_and_verifies_three_records(self) -> None:
        status, _headers, body = self._request(
            "POST",
            "/api/runs",
            body={"config": {"seed": 1, "proactive_scenario": "discussion-delay-40"}},
        )
        self.assertEqual(status, 201)
        root = self._json(body)["run"]
        status, _headers, body = self._request(
            "POST",
            f"/api/runs/{root['run_id']}/branches",
            body={"from_node": "N01", "changes": LOW_COOPERATION},
        )
        self.assertEqual(status, 201)
        first = self._json(body)["run"]
        self.assertEqual(first["parent"]["run_id"], root["run_id"])
        status, _headers, body = self._request(
            "POST",
            f"/api/runs/{first['run_id']}/branches",
            body={"from_node": "N06", "changes": HIGH_COOPERATION},
        )
        self.assertEqual(status, 201)
        second = self._json(body)["run"]
        self.assertEqual(second["parent"]["run_id"], first["run_id"])
        self.assertEqual(second["parent"]["branch_from_node_id"], "N06")
        self.assertEqual(second["natural_presentation"]["action_count"], 24)
        self.assertEqual(second["natural_presentation"]["by_mode"]["dialogue"], 11)
        status, _headers, body = self._request("GET", "/api/integrity")
        self.assertEqual(status, 200)
        integrity = self._json(body)["integrity"]
        self.assertTrue(integrity["ok"])
        self.assertEqual(integrity["schema"], STORE_SCHEMA)
        self.assertEqual(integrity["checked_runs"], 3)
        self.assertEqual(integrity["checked_events"], 3)
        status, _headers, body = self._request("GET", "/api/health")
        health = self._json(body)
        self.assertEqual(health["saved_runs"], 3)
        self.assertEqual(health["saved_branches"], 2)


if __name__ == "__main__":
    unittest.main()
