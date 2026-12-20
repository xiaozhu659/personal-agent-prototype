"""Focused tests for the isolated v29 persistent timeline workspace."""

from __future__ import annotations

from contextlib import closing
from copy import deepcopy
import http.client
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import unittest


HERE = Path(__file__).resolve().parent
V29_ROOT = HERE.parent
if str(V29_ROOT) not in sys.path:
    sys.path.insert(0, str(V29_ROOT))

import runtime  # noqa: E402
from local_server import make_server  # noqa: E402
from timeline_store import (  # noqa: E402
    StoreCapacityError,
    TimelineStore,
)


HIGH_COOPERATION = [
    {
        "actor_id": "synthetic-tang",
        "traits": {"fairness": 0.85, "generosity": 0.85},
    }
]
UI_BRANCH_PRESETS = {
    "tang_high_cooperation": HIGH_COOPERATION,
    "tang_low_cooperation": [
        {
            "actor_id": "synthetic-tang",
            "traits": {"fairness": 0.05, "generosity": 0.05},
        }
    ],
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


class TimelineStoreTests(unittest.TestCase):
    def test_default_run_is_complete_time_tagged_offline_timeline(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = TimelineStore(Path(temporary) / "timeline.sqlite3")
            run = store.start()
            self.assertRegex(run["run_id"], r"^run-[0-9a-f]{10}$")
            self.assertEqual(run["schema"], runtime.timeline.TIMELINE_SCHEMA)
            self.assertEqual(run["source_schema"], runtime.timeline.SOURCE_SCHEMA)
            self.assertEqual(run["mode"], "offline_synthetic_autonomous_timeline_with_presentation_layer")
            self.assertEqual(run["external_model_calls"], 0)
            self.assertEqual(run["natural_presentation_generation_calls"], 7)
            self.assertEqual(run["natural_presentation_review_calls"], 7)
            self.assertEqual(run["natural_presentation_external_model_calls"], 0)
            summary = runtime.summarize_presented_run(run)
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
            entries = run["natural_timeline_entries"]
            self.assertEqual(len(entries), 20)
            self.assertTrue(all(entry["time_label"].strip() for entry in entries))
            self.assertEqual(
                [entry["action_id"] for entry in entries if entry["mode"] == "dialogue"],
                ["A-003", "A-004", "A-008", "A-009", "A-010", "A-011", "A-012"],
            )
            for entry in entries:
                if entry["mode"] == "dialogue":
                    self.assertIsInstance(entry["bubble_text"], str)
                    self.assertTrue(entry["bubble_text"])
                    self.assertIsNone(entry["host_record_text"])
                else:
                    self.assertIsNone(entry["bubble_text"])
                    self.assertIsInstance(entry["host_record_text"], str)
                    self.assertTrue(entry["host_record_text"])

    def test_saved_run_survives_restart_and_read_does_not_rerun_or_append(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "timeline.sqlite3"
            store = TimelineStore(path)
            saved = store.start({"seed": 1, "proactive_scenario": "discussion-delay-40"})
            self.assertEqual(store.summary()["saved_audit_events"], 1)
            reopened = TimelineStore(path)
            recovered = reopened.get(saved["run_id"])
            self.assertEqual(recovered, saved)
            self.assertEqual(recovered["trace_sha256"], saved["trace_sha256"])
            reopened.get(saved["run_id"])
            self.assertEqual(reopened.summary()["saved_runs"], 1)
            self.assertEqual(reopened.summary()["saved_audit_events"], 1)
            report = reopened.verify_integrity()
            self.assertTrue(report["ok"])
            self.assertEqual(report["checked_runs"], 1)
            self.assertEqual(report["checked_events"], 1)

    def test_branch_changes_only_future_and_preserves_saved_source(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "timeline.sqlite3"
            store = TimelineStore(path)
            root = store.start()
            source_before = deepcopy(root)
            branch = store.branch(
                root["run_id"],
                from_node="N01",
                changes=HIGH_COOPERATION,
            )
            self.assertRegex(branch["run_id"], r"^branch-[0-9a-f]{10}$")
            self.assertEqual(branch["parent"]["run_id"], root["run_id"])
            self.assertEqual(branch["parent"]["branch_from_node_id"], "N01")
            self.assertEqual(branch["parent"]["changes"], HIGH_COOPERATION)
            self.assertEqual(store.get(root["run_id"]), source_before)
            source_index = [node["id"] for node in root["nodes"]].index("N01")
            self.assertEqual(branch["nodes"][: source_index + 1], root["nodes"][: source_index + 1])
            self.assertNotEqual(branch["trace_sha256"], root["trace_sha256"])
            branch_summary = runtime.summarize_presented_run(branch)
            self.assertEqual(
                {
                    key: branch_summary[key]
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
                    "nodes": 12,
                    "actions": 21,
                    "bubbles": 7,
                    "host_records": 14,
                    "open_items": 0,
                    "pending_human": 1,
                    "simulated_arrangements": 1,
                },
            )
            self.assertTrue(all(entry["time_label"].strip() for entry in branch["natural_timeline_entries"]))
            reopened = TimelineStore(path)
            self.assertEqual(reopened.get(branch["run_id"]), branch)
            self.assertEqual(reopened.get(root["run_id"]), source_before)
            self.assertEqual(
                [item["kind"] for item in reopened.list_runs()],
                ["branch", "run"],
            )
            self.assertEqual(
                [item["event_type"] for item in reopened.audit_events()],
                ["run_created", "branch_created"],
            )

    def test_invalid_start_config_and_capacity_fail_without_extra_rows(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = TimelineStore(Path(temporary) / "timeline.sqlite3", max_runs=2)
            for bad in (
                {"seed": -1},
                {"seed": 100000},
                {"seed": True},
                {"proactive_scenario": "not-a-scenario"},
                {"simulation_hours": 100},
                {"expression_provider": "live"},
            ):
                with self.assertRaises(runtime.SimulationInputError):
                    store.start(bad)
            self.assertEqual(store.summary()["saved_runs"], 0)
            store.start()
            store.start({"seed": 3})
            with self.assertRaises(StoreCapacityError):
                store.start({"seed": 5})
            self.assertEqual(store.summary()["saved_runs"], 2)

    def test_unsupported_presentation_combination_is_a_user_input_error(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = TimelineStore(Path(temporary) / "timeline.sqlite3")
            with self.assertRaises(runtime.SimulationInputError):
                store.start({"seed": 2})
            self.assertEqual(store.summary()["saved_runs"], 0)

    def test_unsupported_nested_branch_fails_without_partial_save(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = TimelineStore(Path(temporary) / "timeline.sqlite3")
            root = store.start()
            first = store.branch(
                root["run_id"],
                from_node="N01",
                changes=UI_BRANCH_PRESETS["tang_low_cooperation"],
            )
            with self.assertRaises(runtime.SimulationInputError):
                store.branch(
                    first["run_id"],
                    from_node="N06",
                    changes=HIGH_COOPERATION,
                )
            self.assertEqual(store.summary()["saved_runs"], 2)
            self.assertEqual(store.summary()["saved_branches"], 1)
            self.assertTrue(store.verify_integrity()["ok"])

    def test_artifact_tamper_is_reported_by_integrity_check(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "timeline.sqlite3"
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
            with self.assertRaises(Exception):
                store.get(saved["run_id"])

    def test_audit_tamper_is_detected_without_changing_runs(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "timeline.sqlite3"
            store = TimelineStore(path)
            store.start()
            with closing(sqlite3.connect(path)) as connection:
                connection.execute(
                    "UPDATE timeline_audit_events SET event_hash = ? WHERE event_seq = 1",
                    ("f" * 64,),
                )
                connection.commit()
            report = store.verify_integrity()
            self.assertFalse(report["ok"])
            self.assertTrue(any("audit" in item and "mismatch" in item for item in report["errors"]))

    def test_bundle_validation_rejects_changed_source_or_presentation(self) -> None:
        bundle = runtime.run_offline_timeline("run-validation")
        runtime.validate_bundle(bundle)
        changed_source = deepcopy(bundle)
        changed_source["source_run"]["private_boundary"] = "tampered"
        with self.assertRaises(runtime.TimelineRuntimeError) as caught:
            runtime.validate_bundle(changed_source)
        self.assertEqual(caught.exception.code, "SOURCE_TRACE_MISMATCH")
        changed_presentation = deepcopy(bundle)
        changed_presentation["presented_run"]["natural_timeline_entries"][0][
            "bubble_text"
        ] = "tampered"
        with self.assertRaises(runtime.TimelineRuntimeError) as caught:
            runtime.validate_bundle(changed_presentation)
        self.assertEqual(caught.exception.code, "TIMELINE_TRACE_MISMATCH")
        missing_time = deepcopy(bundle)
        missing_time["presented_run"]["natural_timeline_entries"][0][
            "time_label"
        ] = ""
        missing_time["presented_run"].pop("trace_sha256", None)
        missing_time["presented_run"]["trace_sha256"] = runtime.canonical_sha256(
            missing_time["presented_run"]
        )
        with self.assertRaises(runtime.TimelineRuntimeError) as caught:
            runtime.validate_bundle(missing_time)
        self.assertEqual(caught.exception.code, "TIMELINE_INCOMPLETE")

    def test_same_config_keeps_mechanism_counts_while_identity_is_unique(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = TimelineStore(Path(temporary) / "timeline.sqlite3")
            first = store.start({"seed": 7, "proactive_scenario": "peer-feedback-short-20"})
            second = store.start({"seed": 7, "proactive_scenario": "peer-feedback-short-20"})
            self.assertNotEqual(first["run_id"], second["run_id"])
            self.assertEqual(first["result"]["stats"], second["result"]["stats"])
            self.assertEqual(
                first["natural_timeline_entries"],
                second["natural_timeline_entries"],
            )
            self.assertNotEqual(first["trace_sha256"], second["trace_sha256"])

    def test_every_ui_branch_node_and_preset_presents_and_persists(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = TimelineStore(Path(temporary) / "timeline.sqlite3")
            root = store.start()
            source_before = deepcopy(root)
            created = 0
            for node in root["nodes"][:-1]:
                for changes in UI_BRANCH_PRESETS.values():
                    branch = store.branch(
                        root["run_id"],
                        from_node=node["id"],
                        changes=changes,
                    )
                    self.assertEqual(branch["parent"]["run_id"], root["run_id"])
                    self.assertEqual(
                        branch["parent"]["branch_from_node_id"],
                        node["id"],
                    )
                    summary = runtime.summarize_presented_run(branch)
                    self.assertGreaterEqual(summary["actions"], 20)
                    self.assertTrue(
                        all(
                            entry["time_label"].strip()
                            for entry in branch["natural_timeline_entries"]
                        )
                    )
                    created += 1
            self.assertEqual(created, 44)
            self.assertEqual(store.get(root["run_id"]), source_before)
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
        origin: bool = True,
        extra_headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers: dict[str, str] = {}
        raw: bytes | None = None
        if body is not None:
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if origin and method == "POST":
            headers["Origin"] = f"http://127.0.0.1:{self.port}"
        if extra_headers:
            headers.update(extra_headers)
        connection.request(method, path, body=raw, headers=headers)
        response = connection.getresponse()
        response_body = response.read()
        response_headers = {key.lower(): value for key, value in response.getheaders()}
        connection.close()
        return response.status, response_headers, response_body

    def _json(self, payload: bytes) -> dict[str, object]:
        return json.loads(payload.decode("utf-8"))

    def test_static_assets_security_headers_and_health_declaration(self) -> None:
        status, headers, body = self._request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers["content-type"])
        self.assertIn("default-src 'self'", headers["content-security-policy"])
        self.assertIn("connect-src 'self'", headers["content-security-policy"])
        self.assertIn("frame-ancestors 'none'", headers["content-security-policy"])
        self.assertEqual(headers["x-frame-options"], "DENY")
        self.assertEqual(headers["referrer-policy"], "no-referrer")
        html = body.decode("utf-8")
        self.assertNotIn("<script>", html)
        self.assertNotIn("style=", html)
        self.assertIn('src="/app.js" defer', html)
        status, headers, body = self._request("GET", "/api/health")
        self.assertEqual(status, 200)
        health = self._json(body)
        self.assertTrue(health["ok"])
        self.assertTrue(health["offline_synthetic_engine"])
        self.assertTrue(health["offline_atom_echo_presentation_fixture"])
        self.assertTrue(health["persistent_sqlite"])
        self.assertTrue(health["saved_replay_without_rerun"])
        self.assertTrue(health["branch_rerun"])
        self.assertEqual(health["external_model_calls"], 0)
        self.assertFalse(health["real_profile_or_key_access"])
        self.assertFalse(health["production_ready"])
        self.assertEqual(health["saved_runs"], 0)
        status, _headers, body = self._request("GET", "/vendor/LUCIDE-LICENSE.txt")
        self.assertEqual(status, 200)
        self.assertIn(b"Lucide", body)

    def test_full_loopback_api_start_list_read_branch_integrity(self) -> None:
        status, _headers, body = self._request(
            "POST",
            "/api/runs",
            body={"config": {"seed": 1, "proactive_scenario": "discussion-delay-40"}},
        )
        self.assertEqual(status, 201)
        root = self._json(body)["run"]
        self.assertEqual(root["external_model_calls"], 0)
        self.assertEqual(len(root["natural_timeline_entries"]), 20)
        status, _headers, body = self._request("GET", "/api/runs")
        self.assertEqual(status, 200)
        listing = self._json(body)["runs"]
        self.assertEqual([item["run_id"] for item in listing], [root["run_id"]])
        self.assertEqual(listing[0]["actions"], 20)
        status, _headers, body = self._request("GET", f"/api/runs/{root['run_id']}")
        self.assertEqual(status, 200)
        replay = self._json(body)
        self.assertEqual(replay["run"], root)
        self.assertTrue(replay["replayed_saved_trace"])
        self.assertFalse(replay["agent_rerun"])
        status, _headers, body = self._request(
            "POST",
            f"/api/runs/{root['run_id']}/branches",
            body={"from_node": "N01", "changes": HIGH_COOPERATION},
        )
        self.assertEqual(status, 201)
        branch = self._json(body)["run"]
        self.assertEqual(branch["parent"]["run_id"], root["run_id"])
        self.assertEqual(runtime.summarize_presented_run(branch)["actions"], 21)
        self.assertEqual(runtime.summarize_presented_run(branch)["open_items"], 0)
        status, _headers, body = self._request("GET", "/api/integrity")
        self.assertEqual(status, 200)
        integrity = self._json(body)["integrity"]
        self.assertTrue(integrity["ok"])
        self.assertEqual(integrity["checked_runs"], 2)
        self.assertEqual(integrity["checked_events"], 2)
        status, _headers, body = self._request("GET", "/api/health")
        health = self._json(body)
        self.assertEqual(health["saved_runs"], 2)
        self.assertEqual(health["saved_root_runs"], 1)
        self.assertEqual(health["saved_branches"], 1)
        self.assertEqual(health["external_model_calls"], 0)

    def test_origin_shape_input_and_missing_record_failures(self) -> None:
        status, _headers, body = self._request(
            "POST",
            "/api/runs",
            body={"config": {}},
            origin=False,
        )
        self.assertEqual(status, 403)
        self.assertEqual(self._json(body)["error"]["code"], "LOCAL_ORIGIN_REQUIRED")
        status, _headers, body = self._request(
            "GET",
            "/api/runs",
            extra_headers={"Host": f"localhost:{self.port}"},
        )
        self.assertEqual(status, 403)
        self.assertEqual(self._json(body)["error"]["code"], "LOCAL_ORIGIN_REQUIRED")
        for payload in (
            {"config": {"seed": True}},
            {"config": {"unknown": 1}},
            {"config": {}, "extra": 1},
        ):
            status, _headers, body = self._request("POST", "/api/runs", body=payload)
            self.assertEqual(status, 400)
            self.assertEqual(self._json(body)["error"]["code"], "SIMULATION_INPUT_INVALID")
        self.assertEqual(self.store.summary()["saved_runs"], 0)
        status, _headers, body = self._request("GET", "/api/runs/run-0000000000")
        self.assertEqual(status, 404)
        self.assertEqual(self._json(body)["error"]["code"], "RUN_NOT_FOUND")
        status, _headers, body = self._request(
            "POST",
            "/api/runs/run-0000000000/branches",
            body={"from_node": "N01", "changes": HIGH_COOPERATION},
        )
        self.assertEqual(status, 404)
        root = self.store.start()
        status, _headers, body = self._request(
            "POST",
            f"/api/runs/{root['run_id']}/branches",
            body={"from_node": "N99", "changes": HIGH_COOPERATION},
        )
        self.assertEqual(status, 400)
        self.assertEqual(self._json(body)["error"]["code"], "SIMULATION_INPUT_INVALID")
        status, _headers, body = self._request(
            "POST",
            f"/api/runs/{root['run_id']}/branches",
            body={"from_node": "N01", "changes": []},
        )
        self.assertEqual(status, 400)
        self.assertEqual(self._json(body)["error"]["code"], "SIMULATION_INPUT_INVALID")
        self.assertEqual(self.store.summary()["saved_runs"], 1)
        self.assertEqual(self.store.summary()["saved_branches"], 0)


class FrontendAssetTests(unittest.TestCase):
    def test_ui_uses_two_channel_timeline_and_escapes_dynamic_text(self) -> None:
        html = (V29_ROOT / "web" / "index.html").read_text(encoding="utf-8")
        script = (V29_ROOT / "web" / "app.js").read_text(encoding="utf-8")
        styles = (V29_ROOT / "web" / "styles.css").read_text(encoding="utf-8")
        for required in (
            'id="scenario-select"',
            'id="seed-input"',
            'id="saved-runs"',
            'id="timeline"',
            'id="mode-simple"',
            'id="mode-owner"',
            'id="replay-button"',
            'id="branch-dialog"',
            'id="compare-band"',
            'id="pending-human"',
            'id="open-items"',
        ):
            self.assertIn(required, html)
        self.assertIn("entry.mode === \"dialogue\" ? entry.bubble_text : entry.host_record_text", script)
        self.assertNotIn("public_text", script)
        self.assertIn("const esc =", script)
        self.assertIn("esc(text || \"\")", script)
        self.assertIn("JSON.stringify(action.structured_action, null, 2)", script)
        self.assertIn("fetch(path", script)
        self.assertNotIn("http://", script)
        self.assertNotIn("https://", script)
        self.assertIn("const BRANCH_PRESETS", script)
        self.assertIn("const canCreateBranch = !run.parent", script)
        self.assertIn("canCreateBranch && group.nodeId !== lastNodeId", script)
        self.assertIn('from_node: branchNode', script)
        self.assertIn("window.setInterval(advanceReplay, 1150)", script)
        self.assertIn("@media (max-width: 620px)", styles)
        self.assertIn("min-width: 0", styles)
        self.assertIn("overflow-wrap: anywhere", styles)
        self.assertIn("prefers-reduced-motion", styles)
        self.assertIn("var(--red)", styles)
        self.assertIn("var(--blue)", styles)
        self.assertNotIn("linear-gradient", styles)


if __name__ == "__main__":
    unittest.main()
