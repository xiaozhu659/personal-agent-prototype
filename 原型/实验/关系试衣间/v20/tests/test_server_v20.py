"""Loopback API, restart recovery and hardened static UI tests for v20."""

from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen


HERE = Path(__file__).resolve().parent
V20_ROOT = HERE.parent
if str(V20_ROOT) not in sys.path:
    sys.path.insert(0, str(V20_ROOT))

from server import make_server  # noqa: E402
from store import SimulationStore  # noqa: E402


class V20ServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp.name) / "server.sqlite3"
        self._start_server()

    def tearDown(self) -> None:
        self._stop_server()
        self.temp.cleanup()

    def _start_server(self) -> None:
        self.server = make_server(
            0,
            store=SimulationStore(self.db_path, max_runs=20),
        )
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def _stop_server(self) -> None:
        if not getattr(self, "server", None):
            return
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.assertFalse(self.thread.is_alive())
        self.server = None

    def _raw(
        self,
        path: str,
        *,
        body: dict[str, object] | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        encoded = None
        request_headers = dict(headers or {})
        if body is not None:
            encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
            request_headers.setdefault("Content-Type", "application/json")
        request = Request(
            self.base + path,
            data=encoded,
            headers=request_headers,
            method="POST" if body is not None else "GET",
        )
        try:
            with urlopen(request, timeout=5) as response:
                return response.status, dict(response.headers), response.read()
        except HTTPError as error:
            return error.code, dict(error.headers), error.read()

    def _json(
        self,
        path: str,
        *,
        body: dict[str, object] | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], dict[str, object]]:
        status, response_headers, raw = self._raw(path, body=body, headers=headers)
        return status, response_headers, json.loads(raw.decode("utf-8"))

    def _start_run(self, scenario: str = "discussion-delay-40") -> dict[str, object]:
        status, _headers, payload = self._json(
            "/api/runs",
            body={"config": {"proactive_scenario": scenario}},
            headers={"Origin": self.base},
        )
        self.assertEqual(status, 201, payload)
        run = payload["run"]
        assert isinstance(run, dict)
        return run

    def test_static_assets_are_local_hardened_and_self_contained(self) -> None:
        expected = {
            "/": "text/html; charset=utf-8",
            "/app.js": "text/javascript; charset=utf-8",
            "/styles.css": "text/css; charset=utf-8",
            "/vendor/lucide.min.js": "text/javascript; charset=utf-8",
            "/vendor/LUCIDE-LICENSE.txt": "text/plain; charset=utf-8",
        }
        for path, content_type in expected.items():
            status, headers, raw = self._raw(path)
            self.assertEqual(status, 200, path)
            self.assertEqual(headers["Content-Type"], content_type)
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertEqual(headers["Referrer-Policy"], "no-referrer")
            self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
            self.assertEqual(headers["X-Frame-Options"], "DENY")
            policy = headers["Content-Security-Policy"]
            self.assertIn("default-src 'self'", policy)
            self.assertNotIn("unsafe-inline", policy)
            self.assertNotIn("unsafe-eval", policy)
            self.assertGreater(len(raw), 100, path)
        html = self._raw("/")[2].decode("utf-8")
        self.assertIn("受控模型表达端口与 v38 复核 · v20", html)
        self.assertIn('id="scenario-select"', html)
        self.assertIn("讨论延后 40 分钟", html)
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)
        script = self._raw("/app.js")[2].decode("utf-8")
        self.assertIn("function renderProactive", script)
        self.assertIn("structured_action", script)
        self.assertIn("contract.decision", script)
        self.assertIn("contract.expression", script)
        self.assertIn("typed_validation", script)
        self.assertIn("typed.source_evidence_ids", script)
        self.assertIn("scenario-select", script)
        self.assertNotIn("innerHTML = message", script)
        self.assertNotIn("http://", script)
        self.assertNotIn("https://", script)

    def test_health_declares_proactive_persistence_and_contract_capabilities(self) -> None:
        status, _headers, payload = self._json("/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(
            payload["service"],
            "relationship-fitting-room-v20-controlled-expression-persistent-timeline",
        )
        self.assertTrue(payload["local_only"])
        self.assertTrue(payload["offline_synthetic_engine"])
        self.assertTrue(payload["proactive_rescheduling"])
        self.assertTrue(payload["bounded_alternative_offers"])
        self.assertTrue(payload["structured_scenario_contracts"])
        self.assertEqual(payload["proactive_scenario_variants"], 4)
        self.assertTrue(payload["structured_action_contracts"])
        self.assertTrue(payload["separate_decision_and_expression"])
        self.assertTrue(payload["typed_personal_expression"])
        self.assertTrue(payload["injected_generative_expression_port"])
        self.assertFalse(payload["generative_model_enabled_by_default"])
        self.assertTrue(payload["v38_review_before_checkpoint"])
        self.assertTrue(payload["sealed_decision_expression_binding"])
        self.assertTrue(payload["no_unvalidated_template_fallback"])
        self.assertTrue(payload["persistent_sqlite_store"])
        self.assertTrue(payload["audit_hash_chain"])
        self.assertTrue(payload["restart_recovery"])
        self.assertEqual(payload["external_model_calls"], 0)
        self.assertEqual(payload["saved_runs"], 0)

    def test_post_runs_get_replays_saved_trace_and_integrity_endpoint(self) -> None:
        run = self._start_run()
        self.assertEqual(run["result"]["stats"]["planned_days"], 5)
        self.assertEqual(run["result"]["stats"]["proactive_plan_changes"], 1)
        self.assertEqual(run["result"]["stats"]["typed_expressions_validated"], 20)
        self.assertEqual(run["external_model_calls"], 0)
        run_id = run["run_id"]
        status, _headers, payload = self._json(f"/api/runs/{run_id}")
        self.assertEqual(status, 200)
        self.assertEqual(payload["run"], run)
        self.assertTrue(payload["replayed_saved_trace"])
        health = self._json("/api/health")[2]
        self.assertEqual(health["saved_runs"], 1)
        self.assertEqual(health["saved_audit_events"], 1)
        integrity = self._json("/api/integrity")[2]
        self.assertTrue(integrity["ok"])
        self.assertTrue(integrity["integrity"]["ok"])
        self.assertEqual(integrity["integrity"]["checked_runs"], 1)

    def test_scenario_choice_is_honored_and_branch_is_persisted(self) -> None:
        run = self._start_run("rehearsal-delay-80")
        self.assertEqual(
            run["result"]["proactive"]["decisions"][0]["decision"],
            "offer_bounded_alternative",
        )
        self.assertEqual(run["result"]["stats"]["alternative_offers"], 1)
        status, _headers, payload = self._json(
            f"/api/runs/{run['run_id']}/branches",
            headers={"Origin": self.base},
            body={
                "from_node": "N01",
                "changes": [
                    {
                        "actor_id": "synthetic-tang",
                        "traits": {"order": 0.95, "planning": 0.95},
                    }
                ],
            },
        )
        self.assertEqual(status, 201, payload)
        branch = payload["run"]
        self.assertEqual(branch["parent"]["run_id"], run["run_id"])
        self.assertEqual(
            branch["config"]["proactive_scenario"],
            "rehearsal-delay-80",
        )
        self.assertEqual(self._json("/api/health")[2]["saved_runs"], 2)
        self.assertTrue(self._json("/api/integrity")[2]["ok"])

    def test_service_restart_recovers_saved_run_and_can_continue_branch(self) -> None:
        run = self._start_run("defense-rehearsal-delay-70")
        run_id = run["run_id"]
        self._stop_server()
        self._start_server()
        status, _headers, payload = self._json(f"/api/runs/{run_id}")
        self.assertEqual(status, 200)
        self.assertEqual(payload["run"], run)
        status, _headers, payload = self._json(
            f"/api/runs/{run_id}/branches",
            headers={"Origin": self.base},
            body={
                "from_node": "N01",
                "changes": [
                    {
                        "actor_id": "synthetic-tang",
                        "traits": {
                            "fairness": 0.95,
                            "generosity": 0.95,
                            "planning": 0.9,
                        },
                    }
                ],
            },
        )
        self.assertEqual(status, 201, payload)
        self.assertEqual(payload["run"]["parent"]["run_id"], run_id)
        events = self._json("/api/integrity")[2]["integrity"]
        self.assertTrue(events["ok"])
        self.assertEqual(events["checked_runs"], 2)

    def test_origin_shape_scenario_and_integrity_errors_fail_closed(self) -> None:
        status, _headers, payload = self._json(
            "/api/runs",
            body={"config": {}},
            headers={"Origin": "http://127.0.0.1:9"},
        )
        self.assertEqual(status, 403)
        self.assertEqual(payload["error"]["code"], "LOCAL_ORIGIN_REQUIRED")
        status, _headers, payload = self._json(
            "/api/runs",
            body={"config": {}, "unexpected": True},
            headers={"Origin": self.base},
        )
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "SIMULATION_INPUT_INVALID")
        status, _headers, payload = self._json(
            "/api/runs",
            body={"config": {"proactive_scenario": "not-real"}},
            headers={"Origin": self.base},
        )
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "SIMULATION_INPUT_INVALID")
        status, _headers, payload = self._json("/api/runs/run-0000000000")
        self.assertEqual(status, 404)
        self.assertEqual(payload["error"]["code"], "RUN_NOT_FOUND")
        status, _headers, payload = self._json("/api/runs?actor=x")
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "QUERY_NOT_ALLOWED")
        run = self._start_run()
        with closing(sqlite3.connect(self.db_path)) as connection:
            connection.execute(
                "UPDATE simulation_runs SET artifact_json = '{}' WHERE run_id = ?",
                (run["run_id"],),
            )
            connection.commit()
        status, _headers, payload = self._json(f"/api/runs/{run['run_id']}")
        self.assertEqual(status, 500)
        self.assertEqual(payload["error"]["code"], "STORE_INTEGRITY_ERROR")
        status, _headers, payload = self._json("/api/integrity")
        self.assertEqual(status, 500)
        self.assertFalse(payload["ok"])


if __name__ == "__main__":
    unittest.main()
