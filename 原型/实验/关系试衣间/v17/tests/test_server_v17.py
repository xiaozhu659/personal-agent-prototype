"""Loopback API and saved-timeline tests for the v17 prototype."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen


HERE = Path(__file__).resolve().parent
V16_ROOT = HERE.parent
if str(V16_ROOT) not in sys.path:
    sys.path.insert(0, str(V16_ROOT))

from server import make_server  # noqa: E402
from store import SimulationStore  # noqa: E402


class V17ServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.server = make_server(0, store=SimulationStore(max_runs=10))
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.assertFalse(self.thread.is_alive())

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

    def _start(self) -> dict[str, object]:
        status, _headers, payload = self._json(
            "/api/runs",
            body={"config": {}},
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
        self.assertIn("冲突升级时间线 · v17", html)
        self.assertIn("五天连续生活", html)
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)
        script = self._raw("/app.js")[2].decode("utf-8")
        self.assertIn("function renderEscalation", script)
        self.assertIn("function createBranch", script)
        self.assertIn("const esc =", script)
        self.assertNotIn("innerHTML = message", script)
        self.assertNotIn("http://", script)
        self.assertNotIn("https://", script)

    def test_health_declares_emergent_planning_capabilities(self) -> None:
        status, _headers, payload = self._json("/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(payload["service"], "relationship-fitting-room-v17-escalation-timeline")
        self.assertTrue(payload["local_only"])
        self.assertTrue(payload["offline_synthetic_engine"])
        self.assertTrue(payload["emergent_daily_planning"])
        self.assertTrue(payload["repeat_conflict_escalation"])
        self.assertTrue(payload["reversible_simulation_exit"])
        self.assertTrue(payload["autonomous_loop"])
        self.assertTrue(payload["saved_replay"])
        self.assertTrue(payload["branch_rerun"])
        self.assertEqual(payload["external_model_calls"], 0)

    def test_one_post_runs_five_days_and_get_replays_saved_trace(self) -> None:
        run = self._start()
        self.assertEqual(run["mode"], "offline_synthetic_escalation_planning_agents")
        self.assertEqual(run["result"]["stats"]["planned_days"], 5)
        self.assertEqual(run["result"]["stats"]["timeline_nodes"], 13)
        self.assertEqual(run["result"]["stats"]["max_conflict_escalation"], 3)
        self.assertEqual(run["result"]["stats"]["simulation_exit_actions"], 1)
        self.assertEqual(run["external_model_calls"], 0)
        self.assertNotIn("checkpoints", run)
        run_id = run["run_id"]
        status, _headers, payload = self._json(f"/api/runs/{run_id}")
        self.assertEqual(status, 200)
        self.assertEqual(payload["run"], run)
        self.assertTrue(payload["replayed_saved_trace"])
        self.assertEqual(self._json("/api/health")[2]["saved_runs"], 1)

    def test_branch_endpoint_keeps_source_and_returns_new_future(self) -> None:
        source = self._start()
        run_id = source["run_id"]
        status, _headers, payload = self._json(
            f"/api/runs/{run_id}/branches",
            headers={"Origin": self.base},
            body={
                "from_node": "N01",
                "changes": [
                    {
                        "actor_id": "synthetic-tang",
                        "traits": {"fairness": 0.05, "generosity": 0.05},
                    }
                ],
            },
        )
        self.assertEqual(status, 201, payload)
        branch = payload["run"]
        assert isinstance(branch, dict)
        self.assertEqual(branch["parent"]["run_id"], run_id)
        self.assertEqual(branch["nodes"][0], source["nodes"][0])
        differing = [
            index
            for index, node in enumerate(branch["nodes"][1:], start=1)
            if index >= len(source["nodes"]) or node != source["nodes"][index]
        ]
        self.assertTrue(differing)
        self.assertEqual(branch["result"]["stats"]["simulated_arrangements"], [])
        self.assertEqual(branch["result"]["stats"]["simulation_exit_actions"], 1)
        unchanged = self._json(f"/api/runs/{run_id}")[2]["run"]
        self.assertEqual(unchanged, source)

    def test_origin_shape_and_validation_fail_closed(self) -> None:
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
            body={"config": {"simulation_hours": 1}},
            headers={"Origin": self.base},
        )
        self.assertEqual(status, 400)
        status, _headers, payload = self._json("/api/runs/run-0000000000")
        self.assertEqual(status, 404)
        self.assertEqual(payload["error"]["code"], "RUN_NOT_FOUND")
        status, _headers, payload = self._json("/api/runs?actor=x")
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "QUERY_NOT_ALLOWED")


if __name__ == "__main__":
    unittest.main()
