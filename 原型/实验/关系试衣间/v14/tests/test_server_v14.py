"""Loopback, fixture-awareness and lifecycle tests for the v14 experience."""

from __future__ import annotations

import json
from pathlib import Path
import secrets
import sys
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen


HERE = Path(__file__).resolve().parent
V14_ROOT = HERE.parent
V13_ROOT = V14_ROOT.parent / "v13"
V12_ROOT = V14_ROOT.parent / "v12"
for path in (
    V14_ROOT.parent / "v7",
    V14_ROOT.parent / "v10",
    V14_ROOT.parent / "v11",
    V12_ROOT,
    V13_ROOT,
    V14_ROOT,
):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from server import ENV_NAME, make_workbench_server  # noqa: E402
from runtime import V13Runtime  # noqa: E402


XU = "synthetic-xu"
LU = "synthetic-lu"


class V14ServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.database = root / "service.sqlite3"
        self.vault = root / "service.dpapi"
        self.workspace = root / "workspace.json"
        self.token = secrets.token_urlsafe(32)
        self.runtime = V13Runtime(
            database=self.database,
            vault_path=self.vault,
            provisioning_token=self.token,
            workspace_state_path=self.workspace,
        )
        self.server = make_workbench_server(self.runtime, 0)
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
        self.temp.cleanup()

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
            request_headers["Content-Type"] = "application/json"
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

    def _action(
        self,
        actor: str,
        action: str,
        payload: dict[str, object] | None = None,
    ) -> dict[str, object]:
        status, _headers, response = self._json(
            "/api/action",
            body={"actor": actor, "action": action, "payload": payload or {}},
        )
        self.assertEqual(status, 200, response)
        self.assertTrue(response["ok"])
        view = response["view"]
        assert isinstance(view, dict)
        return view

    def test_static_files_are_self_contained_and_hardened(self) -> None:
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
            self.assertIn("script-src 'self'", policy)
            self.assertIn("style-src 'self'", policy)
            self.assertNotIn("unsafe-inline", policy)
            self.assertNotIn("unsafe-eval", policy)
            self.assertGreater(len(raw), 100, path)

        status, _headers, raw = self._raw("/")
        html = raw.decode("utf-8")
        self.assertIn('<script src="/vendor/lucide.min.js" defer></script>', html)
        self.assertIn('<script src="/app.js" defer></script>', html)
        self.assertIn('href="/styles.css"', html)
        self.assertNotIn("onclick=", html.lower())
        self.assertNotIn("<style", html.lower())
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)

        status, _headers, raw = self._raw("/app.js")
        script = raw.decode("utf-8")
        self.assertIn("lucide.createIcons", script)
        self.assertIn("/api/action", script)
        self.assertIn("/api/state", script)
        self.assertNotIn("http://", script)
        self.assertNotIn("https://", script)
        self.assertNotIn("innerHTML = user", script)

        status, _headers, raw = self._raw("/vendor/lucide.min.js")
        self.assertIn(b"lucide", raw[:5000].lower())
        status, _headers, raw = self._raw("/vendor/LUCIDE-LICENSE.txt")
        self.assertIn(b"ISC", raw)

        status, _headers, raw = self._raw("/styles.css")
        css = raw.decode("utf-8")
        self.assertNotIn("@import", css)
        self.assertNotIn("url(http", css)

    def test_pages_use_xu_and_lu_only_and_escape_dynamic_content(self) -> None:
        for path in ("/", "/app.js", "/styles.css"):
            status, _headers, raw = self._raw(path)
            self.assertEqual(status, 200)
            text = raw.decode("utf-8")
            for legacy in (
                "synthetic-lin",
                "synthetic-zhou",
                "林（合成）",
                "周（合成）",
                "次日事件",
                "访客离开",
                "周五观影",
            ):
                self.assertNotIn(legacy, text, f"{legacy} in {path}")

        status, _headers, raw = self._raw("/app.js")
        script = raw.decode("utf-8")
        self.assertIn('"synthetic-xu"', script)
        self.assertIn('"synthetic-lu"', script)
        self.assertIn("许、陆合成演练", self._raw("/")[2].decode("utf-8"))
        self.assertIn("const esc =", script)
        self.assertIn("ESCAPES", script)
        self.assertIn("function renderResult", script)
        self.assertIn("function renderOwnerPositions", script)
        self.assertIn("function renderOwnerRules", script)
        self.assertIn("function renderOwnerAudit", script)
        self.assertNotIn("respond_questions", script)

    def test_local_origin_and_request_shape_boundaries(self) -> None:
        for path in ("/", "/app.js", "/api/health"):
            status, _headers, payload = self._json(
                path,
                headers={"Origin": "http://127.0.0.1:9999"},
            )
            self.assertEqual(status, 403, path)
            self.assertEqual(payload["error"]["code"], "LOCAL_ORIGIN_REQUIRED")

        status, _headers, payload = self._json("/missing")
        self.assertEqual(status, 404)
        self.assertEqual(payload["error"]["code"], "NOT_FOUND")

        status, _headers, payload = self._json("/api/state?actor=synthetic-lin")
        self.assertEqual(status, 403)
        self.assertEqual(payload["error"]["code"], "ROLE_REQUIRED")

        status, _headers, payload = self._json(
            "/api/action",
            body={
                "actor": XU,
                "action": "decide_initiative",
                "payload": {"decision": "accept"},
                "token": "must-not-be-accepted",
            },
        )
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "REQUEST_ERROR")

        status, _headers, payload = self._json(
            "/api/action",
            body={"actor": XU, "action": "resume_protocol", "payload": {}},
        )
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "ACTION_REJECTED")

    def test_health_declares_fixture_aware_connected_ui(self) -> None:
        self.assertEqual(ENV_NAME, "DORMAGENT_V14_PROVISIONING_TOKEN")
        status, headers, health = self._json("/api/health")
        self.assertEqual(status, 200)
        self.assertTrue(health["ok"])
        self.assertEqual(
            health["service"],
            "relationship-fitting-room-v14-experience",
        )
        self.assertEqual(
            health["backend_service"],
            "relationship-fitting-room-v13-backend",
        )
        self.assertTrue(health["ui_connected"])
        self.assertTrue(health["fixture_aware_ui"])
        self.assertTrue(health["lifecycle_controls"])
        self.assertTrue(health["workspace_room_pointer"])
        self.assertTrue(health["local_only"])
        self.assertTrue(health["persistent_api"])
        self.assertEqual(health["presentation_modes"], ["experience", "owner"])
        self.assertEqual(health["external_model_calls"], 0)
        self.assertEqual(health["room_id"], "v13-common-power-strip")
        self.assertEqual(health["room_selection"], "default")
        self.assertEqual(headers["Cache-Control"], "no-store")
        serialized = json.dumps(health, ensure_ascii=False)
        self.assertNotIn(self.token, serialized)
        self.assertNotIn("Bearer", serialized)
        self.assertNotIn("participant-credentials", serialized)

    def test_ui_state_contract_versions_and_full_lifecycle(self) -> None:
        status, _headers, before = self._json(f"/api/state?actor={XU}")
        self.assertEqual(status, 200)
        view = before["view"]
        assert isinstance(view, dict)
        self.assertEqual(
            view["schema"],
            "relationship-fitting-room-v13-api-adapter-view",
        )
        self.assertEqual(view["stage"]["id"], "initiative")
        self.assertEqual(view["lifecycle"]["lifecycle_state"], "draft")
        self.assertEqual(
            [role["name"] for role in view["roles"]],
            ["许（合成）", "陆（合成）"],
        )
        self.assertEqual(view["events"][0]["event_id"], "v6-common-power-strip")
        self.assertEqual(view["events"][0]["title"], "工作日晚间公共插线板")
        self.assertEqual(len(view["events"]), 1)
        self.assertEqual(view["core"]["respond_questions"], 0)
        for field in (
            "trajectories",
            "messages",
            "rules",
            "comparisons",
            "manual",
            "audit",
            "counts",
            "lifecycle",
        ):
            self.assertIn(field, view)

        self._action(XU, "decide_initiative", {"decision": "accept"})
        ready = self._action(LU, "decide_initiative", {"decision": "accept"})
        self.assertEqual(ready["stage"]["id"], "ready_first")
        self.assertEqual(ready["lifecycle"]["lifecycle_state"], "active")
        paused = self._action(XU, "pause_protocol", {"reason": "先核对一条边界"})
        self.assertEqual(paused["stage"]["id"], "paused")
        self.assertEqual(paused["lifecycle"]["resume_votes"], [])
        self.assertEqual(paused["lifecycle"]["lifecycle_reason"], "先核对一条边界")
        one_resume = self._action(XU, "resume_protocol")
        self.assertEqual(one_resume["stage"]["id"], "paused")
        self.assertEqual(one_resume["lifecycle"]["resume_votes"], [XU])
        resumed = self._action(LU, "resume_protocol")
        self.assertEqual(resumed["stage"]["id"], "ready_first")
        self.assertEqual(resumed["lifecycle"]["resume_votes"], [])

        event_id = resumed["events"][0]["event_id"]
        initial = self._action(XU, "run_event", {"event_id": event_id})
        self.assertEqual(initial["stage"]["id"], "ready_negotiation")
        self.assertEqual(len(initial["trajectories"]), 1)
        first = initial["trajectories"][0]
        self.assertEqual(first["kind"], "initial")
        self.assertEqual(len(first["responses"]), 2)
        self.assertEqual(first["responses"][0]["positions"][0]["evidence_refs"], ["xu-power-1"])

        negotiated = self._action(XU, "run_negotiation", {"event_id": event_id})
        self.assertEqual(negotiated["stage"]["id"], "ready_rules")
        self.assertEqual(
            [message["kind"] for message in negotiated["messages"]],
            ["concern", "proposal", "response"],
        )
        proposed = self._action(XU, "propose_rules", {"event_id": event_id})
        self.assertEqual(proposed["stage"]["id"], "rule_review")
        rule = proposed["rules"][0]
        rule_id = rule["rule_id"]
        self.assertEqual(rule["status"], "pending")
        self.assertEqual(rule["current_version"], 1)
        self.assertEqual(len(rule["versions"]), 1)
        self.assertEqual(rule["approval_history"], [])

        partly = self._action(LU, "approve_rule", {"rule_id": rule_id, "note": "陆确认"})
        self.assertEqual(partly["rules"][0]["status"], "partially_approved")
        edited = self._action(
            XU,
            "edit_rule",
            {
                "rule_id": rule_id,
                "title": "公共插线板学习时段与收线安排（修订）",
                "text": "仅用于本轮模拟的合成修订条款。",
                "rationale": "许补充整理责任",
            },
        )
        edited_rule = edited["rules"][0]
        self.assertEqual(edited["stage"]["id"], "rule_review")
        self.assertEqual(edited_rule["status"], "pending")
        self.assertEqual(edited_rule["current_version"], 2)
        self.assertEqual([item["version"] for item in edited_rule["versions"]], [1, 2])
        self.assertEqual(len(edited_rule["approval_history"]), 1)
        self.assertEqual(edited_rule["approval_history"][0]["version"], 1)
        self.assertEqual(edited_rule["versions"][1]["rationale"], "许补充整理责任")

        self._action(XU, "approve_rule", {"rule_id": rule_id, "note": "许确认 v2"})
        confirmed = self._action(
            LU,
            "approve_rule",
            {"rule_id": rule_id, "note": "陆确认 v2"},
        )
        self.assertEqual(confirmed["stage"]["id"], "ready_reenact")
        self.assertEqual(confirmed["rules"][0]["status"], "confirmed")
        self.assertEqual(len(confirmed["rules"][0]["approval_history"]), 3)

        reenacted = self._action(LU, "re_enact", {"event_id": event_id})
        self.assertEqual(reenacted["stage"]["id"], "manual")
        self.assertEqual(reenacted["trajectories"][-1]["kind"], "reenactment")
        self.assertEqual(
            reenacted["trajectories"][-1]["applied_rules"][0]["version"],
            2,
        )
        self.assertEqual(reenacted["manual"]["confirmed_rules"][0]["version"], 2)
        self.assertEqual(
            reenacted["manual"]["confirmed_rules"][0]["title"],
            "公共插线板学习时段与收线安排（修订）",
        )
        self.assertEqual(len(reenacted["audit"]), 13)

        self._action(XU, "pause_protocol", {"reason": "重演后再核对"})
        self._action(XU, "resume_protocol")
        back = self._action(LU, "resume_protocol")
        self.assertEqual(back["stage"]["id"], "manual")
        completing = self._action(XU, "complete_protocol")
        self.assertEqual(completing["stage"]["id"], "completing")
        self.assertEqual(completing["lifecycle"]["completion_votes"], [XU])
        completed = self._action(LU, "complete_protocol")
        self.assertEqual(completed["stage"]["id"], "completed")
        self.assertEqual(completed["lifecycle"]["lifecycle_state"], "completed")
        archived = self._action(XU, "archive_protocol")
        self.assertEqual(archived["stage"]["id"], "archived")
        self.assertEqual(archived["lifecycle"]["lifecycle_state"], "archived")
        self.assertEqual(archived["status"], "archived")
        self.assertEqual(archived["manual"]["confirmed_rules"][0]["version"], 2)

        serialized = json.dumps(archived, ensure_ascii=False)
        for forbidden in (
            self.token,
            "Bearer",
            "participant-credentials",
            "DPAPI",
        ):
            self.assertNotIn(forbidden, serialized)

    def test_reset_creates_new_room_and_moves_workspace_pointer(self) -> None:
        original = "v13-common-power-strip"
        before = json.loads(self.workspace.read_text(encoding="utf-8"))
        self.assertEqual(before["schema"], "relationship-fitting-room-workspace-v1")
        self.assertEqual(len(before["rooms"]), 1)
        entry = next(iter(before["rooms"].values()))
        self.assertEqual(entry["room_id"], original)
        self.assertEqual(entry["api_port"], self.runtime.api_port)

        reset = self._action(LU, "reset")
        new_room = reset["room_id"]
        self.assertNotEqual(new_room, original)
        self.assertTrue(new_room.startswith(f"{original}-r1-"))
        self.assertEqual(reset["stage"]["id"], "initiative")
        self.assertEqual(reset["actor"], LU)
        self.assertEqual(reset["revision"], 0)
        self.assertEqual(reset["lifecycle"]["lifecycle_state"], "draft")

        status, _headers, health = self._json("/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["room_id"], new_room)
        after = json.loads(self.workspace.read_text(encoding="utf-8"))
        restored = next(iter(after["rooms"].values()))
        self.assertEqual(restored["room_id"], new_room)
        self.assertEqual(restored["api_port"], self.runtime.api_port)
        self.assertNotIn(self.token, self.workspace.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
