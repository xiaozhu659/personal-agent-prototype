"""Loopback API and saved-timeline tests for the v15 prototype."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen


HERE = Path(__file__).resolve().parent
V15_ROOT = HERE.parent
if str(V15_ROOT) not in sys.path:
    sys.path.insert(0, str(V15_ROOT))

from server import make_server  # noqa: E402
from store import SimulationStore  # noqa: E402


class V15ServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.server = make_server(0, store=SimulationStore(max_runs=10))
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(
            target=self.server.serve_forever,
            daemon=True,
        )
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
        method: str | None = None,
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
            method=method or ("POST" if body is not None else "GET"),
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
        method: str | None = None,
    ) -> tuple[int, dict[str, str], dict[str, object]]:
        status, response_headers, raw = self._raw(
            path,
            body=body,
            headers=headers,
            method=method,
        )
        return status, response_headers, json.loads(raw.decode("utf-8"))

    def _start(self, config: dict[str, object] | None = None) -> dict[str, object]:
        status, _headers, payload = self._json(
            "/api/runs",
            body={"config": config or {}},
            headers={"Origin": self.base},
        )
        self.assertEqual(status, 201, payload)
        self.assertTrue(payload["ok"])
        run = payload["run"]
        assert isinstance(run, dict)
        return run

    def test_static_files_are_local_hardened_and_self_contained(self) -> None:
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
        self.assertIn('<script src="/vendor/lucide.min.js" defer></script>', html)
        self.assertIn('<script src="/app.js" defer></script>', html)
        self.assertIn('href="/styles.css"', html)
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)
        script = self._raw("/app.js")[2].decode("utf-8")
        self.assertIn("function renderTimeline", script)
        self.assertIn("function createBranch", script)
        self.assertIn("const esc =", script)
        self.assertNotIn("innerHTML = message", script)
        self.assertNotIn("http://", script)
        self.assertNotIn("https://", script)
        css = self._raw("/styles.css")[2].decode("utf-8")
        self.assertNotIn("@import", css)
        self.assertNotIn("url(http", css)

    def test_health_declares_offline_autonomous_capabilities(self) -> None:
        status, _headers, payload = self._json("/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(payload["ok"], True)
        self.assertTrue(payload["local_only"])
        self.assertTrue(payload["offline_synthetic_engine"])
        self.assertTrue(payload["autonomous_loop"])
        self.assertTrue(payload["saved_replay"])
        self.assertTrue(payload["branch_rerun"])
        self.assertEqual(payload["external_model_calls"], 0)
        self.assertEqual(payload["saved_runs"], 0)

    def test_one_post_runs_complete_and_get_is_read_only_replay(self) -> None:
        run = self._start()
        self.assertEqual(run["mode"], "offline_synthetic_rule_agents")
        self.assertEqual(run["external_model_calls"], 0)
        self.assertEqual(len(run["nodes"]), 7)
        self.assertNotIn("checkpoints", run)
        self.assertNotIn("_checkpoints", json.dumps(run))
        run_id = run["run_id"]
        status, _headers, payload = self._json(f"/api/runs/{run_id}")
        self.assertEqual(status, 200)
        self.assertEqual(payload["run"], run)
        self.assertTrue(payload["replayed_saved_trace"])
        health = self._json("/api/health")[2]
        self.assertEqual(health["saved_runs"], 1)
        self.assertEqual(
            self._json(f"/api/runs/{run_id}")[2]["run"],
            run,
        )

    def test_branch_endpoint_runs_new_future_and_keeps_source(self) -> None:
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
        self.assertEqual(branch["parent"]["branch_from_node_id"], "N01")
        self.assertEqual(branch["nodes"][0], source["nodes"][0])
        self.assertNotEqual(branch["nodes"][1], source["nodes"][1])
        self.assertEqual(branch["result"]["stats"]["simulated_arrangements"], [])
        self.assertGreater(branch["result"]["stats"]["open_simulation_items"], 0)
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
        self.assertEqual(payload["error"]["code"], "SIMULATION_INPUT_INVALID")
        status, _headers, payload = self._json(
            "/api/runs/run-0000000000"
        )
        self.assertEqual(status, 404)
        self.assertEqual(payload["error"]["code"], "RUN_NOT_FOUND")
        status, _headers, payload = self._json("/api/runs?actor=x")
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "QUERY_NOT_ALLOWED")
        status, _headers, payload = self._json(
            "/api/runs",
            body={"config": {}},
            headers={
                "Origin": self.base,
                "Sec-Fetch-Site": "cross-site",
            },
        )
        self.assertEqual(status, 403)
        self.assertEqual(payload["error"]["code"], "LOCAL_ORIGIN_REQUIRED")


if __name__ == "__main__":
    unittest.main()
