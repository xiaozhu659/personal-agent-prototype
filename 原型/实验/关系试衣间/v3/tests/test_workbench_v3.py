"""Contract and local HTTP tests for the v3 two-person workbench."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server import make_server
from session import RehearsalSession


LIN = "synthetic-lin"
ZHOU = "synthetic-zhou"


class RehearsalSessionTests(unittest.TestCase):
    def setUp(self):
        self.app = RehearsalSession()

    def accept_both_and_start(self):
        self.app.perform(LIN, "decide_initiative", {"decision": "accept"})
        self.app.perform(ZHOU, "decide_initiative", {"decision": "accept"})
        return self.app.perform(LIN, "run_event", {"event_id": self.app.view(LIN)["events"][0]["event_id"]})

    def answer_movie_gaps(self):
        self.accept_both_and_start()
        lin_view = self.app.view(LIN)
        zhou_view = self.app.view(ZHOU)
        lin_request = next(
            item for item in lin_view["my_clarifications"] if item["status"] == "open"
        )
        zhou_request = next(
            item for item in zhou_view["my_clarifications"] if item["status"] == "open"
        )
        public_text = "这次最多接受一位访客，22:30 前离开；不表示以后自动接受。"
        private_text = "这次我本人可以参加，但请只按这一次理解，别写成每周习惯。"
        self.app.perform(
            LIN,
            "answer_clarification",
            {
                "request_id": lin_request["request_id"],
                "text": public_text,
                "use_in_simulation": True,
                "propose_profile_update": True,
            },
        )
        self.app.perform(
            ZHOU,
            "answer_clarification",
            {
                "request_id": zhou_request["request_id"],
                "text": private_text,
                "use_in_simulation": False,
                "propose_profile_update": True,
            },
        )
        return public_text, private_text

    def rules_ready(self):
        self.answer_movie_gaps()
        first_event = self.app.view(LIN)["events"][0]["event_id"]
        self.app.perform(LIN, "run_negotiation", {"event_id": first_event})
        view = self.app.perform(LIN, "propose_rules")
        return {item["topic"]: item["rule_id"] for item in view["rules"]}

    def confirm_all_rules(self):
        rules = self.rules_ready()
        first = rules["movie_plan"]
        self.app.perform(LIN, "approve_rule", {"rule_id": first, "note": "同意"})
        self.app.perform(
            ZHOU,
            "edit_rule",
            {
                "rule_id": first,
                "title": "有早课时的晚间结束与例外",
                "text": "若次日有早课，晚间活动在 23:00 前结束；无法达成新同意时不视为已经答应。",
                "rationale": "补充未达成一致时的处理",
            },
        )
        self.app.perform(LIN, "approve_rule", {"rule_id": first})
        self.app.perform(ZHOU, "approve_rule", {"rule_id": first})
        second = rules["invite_scope"]
        self.app.perform(LIN, "approve_rule", {"rule_id": second})
        self.app.perform(ZHOU, "approve_rule", {"rule_id": second})
        return rules

    def test_role_view_contains_own_private_fields_and_never_other_private_fields(self):
        public_text, private_text = self.answer_movie_gaps()
        lin_view = self.app.view(LIN)
        zhou_view = self.app.view(ZHOU)
        lin_json = json.dumps(lin_view, ensure_ascii=False)
        zhou_json = json.dumps(zhou_view, ensure_ascii=False)
        self.assertIn(public_text, lin_json)
        self.assertIn(private_text, zhou_json)
        self.assertNotIn(private_text, lin_json)
        self.assertNotIn(public_text, zhou_json)
        self.assertEqual(lin_view["authentication"], "self_asserted_local_role")
        self.assertTrue(lin_view["local_demo_only"])
        self.assertTrue(all(item["owner_id"] == LIN for item in lin_view["my_clarifications"]))
        self.assertTrue(all(item["owner_id"] == ZHOU for item in zhou_view["my_clarifications"]))

    def test_only_explicitly_allowed_supplement_becomes_public(self):
        public_text, private_text = self.answer_movie_gaps()
        first_event = self.app.view(LIN)["events"][0]["event_id"]
        view = self.app.perform(LIN, "run_negotiation", {"event_id": first_event})
        public = json.dumps(view["messages"], ensure_ascii=False)
        self.assertIn(public_text, public)
        self.assertNotIn(private_text, public)
        self.assertGreaterEqual(len(view["messages"]), 3)
        self.assertEqual(view["stage"]["id"], "ready_rules")

    def test_other_role_cannot_answer_or_review_private_items(self):
        self.accept_both_and_start()
        request = next(
            item
            for item in self.app.view(LIN)["my_clarifications"]
            if item["status"] == "open"
        )
        with self.assertRaisesRegex(PermissionError, "被追问的本人"):
            self.app.perform(
                ZHOU,
                "answer_clarification",
                {"request_id": request["request_id"], "text": "越权回答"},
            )
        self.app.perform(LIN, "reset")
        self.answer_movie_gaps()
        candidate = self.app.view(LIN)["my_candidates"][0]
        with self.assertRaisesRegex(PermissionError, "候选人所属本人"):
            self.app.perform(
                ZHOU,
                "review_candidate",
                {"candidate_id": candidate["candidate_id"], "decision": "approve"},
            )

    def test_editing_rule_clears_old_approval_and_reenact_uses_new_version(self):
        rules = self.confirm_all_rules()
        view = self.app.view(LIN)
        self.assertEqual(view["stage"]["id"], "ready_reenact")
        movie = next(item for item in view["rules"] if item["rule_id"] == rules["movie_plan"])
        self.assertEqual(movie["current_version"], 2)
        self.assertEqual(movie["status"], "confirmed")
        first_event = view["events"][0]["event_id"]
        replay = self.app.perform(LIN, "re_enact", {"event_id": first_event})
        self.assertEqual(replay["stage"]["id"], "ready_second")
        reenactment = [
            item
            for item in replay["trajectories"]
            if item["event_id"] == first_event and item["kind"] == "reenactment"
        ][0]
        applied = {item["rule_id"]: item["version"] for item in reenactment["applied_rules"]}
        self.assertEqual(applied[rules["movie_plan"]], 2)
        self.assertEqual(applied[rules["invite_scope"]], 1)

    def test_full_workbench_flow_finishes_with_manual_candidates_and_exit(self):
        rules = self.confirm_all_rules()
        first_event = self.app.view(LIN)["events"][0]["event_id"]
        self.app.perform(LIN, "re_enact", {"event_id": first_event})
        second_view = self.app.perform(
            LIN,
            "run_event",
            {"event_id": "synthetic-dorm-next-morning-cleanup"},
        )
        self.assertEqual(second_view["stage"]["id"], "clarify_second")
        for actor in (LIN, ZHOU):
            task = next(
                item
                for item in self.app.view(actor)["my_clarifications"]
                if item["status"] == "open"
            )
            self.app.perform(
                actor,
                "keep_unknown",
                {"request_id": task["request_id"], "note": "保留为现实沟通"},
            )
        view = self.app.view(LIN)
        self.assertEqual(view["stage"]["id"], "manual")
        self.assertEqual(len(view["manual"]["confirmed_rules"]), 2)
        self.assertEqual(view["counts"]["confirmed_rules"], 2)

        candidate = view["my_candidates"][0]
        reviewed = self.app.perform(
            LIN,
            "review_candidate",
            {"candidate_id": candidate["candidate_id"], "decision": "approve"},
        )
        reviewed_candidate = next(
            item for item in reviewed["my_candidates"] if item["candidate_id"] == candidate["candidate_id"]
        )
        self.assertEqual(reviewed_candidate["status"], "approved_for_profile_workflow")
        self.assertFalse(reviewed_candidate["applied_to_profile"])
        self.assertEqual(reviewed["core"]["external_model_calls"], 0)

        exited = self.app.perform(LIN, "request_exit", {"reason": "本次合成演练结束"})
        self.assertEqual(exited["status"], "exited")
        self.assertEqual(exited["stage"]["id"], "exited")
        self.assertEqual(len(exited["manual"]["confirmed_rules"]), 2)
        with self.assertRaisesRegex(PermissionError, "已退出"):
            self.app.perform(
                LIN,
                "edit_rule",
                {
                    "rule_id": rules["movie_plan"],
                    "title": "不应成功",
                    "text": "退出后不能修改",
                },
            )

    def test_reset_clears_private_replies_and_returns_to_initial_consent(self):
        public_text, private_text = self.answer_movie_gaps()
        self.assertIn(public_text, json.dumps(self.app.view(LIN), ensure_ascii=False))
        view = self.app.perform(ZHOU, "reset")
        payload = json.dumps(view, ensure_ascii=False)
        self.assertEqual(view["stage"]["id"], "initiative")
        self.assertEqual(view["messages"], [])
        self.assertEqual(view["trajectories"], [])
        self.assertNotIn(public_text, payload)
        self.assertNotIn(private_text, payload)

    def test_stage_gates_prevent_skipping_mandatory_human_steps(self):
        first = self.app.view(LIN)["events"][0]["event_id"]
        with self.assertRaisesRegex(PermissionError, "双方真人同意"):
            self.app.perform(LIN, "run_event", {"event_id": first})
        self.accept_both_and_start()
        with self.assertRaisesRegex(PermissionError, "待本人处理"):
            self.app.perform(LIN, "run_negotiation", {"event_id": first})
        with self.assertRaisesRegex(ValueError, "先完成"):
            self.app.perform(LIN, "propose_rules")

    def test_invalid_role_and_payloads_are_rejected(self):
        with self.assertRaises(PermissionError):
            self.app.view("real-person")
        with self.assertRaisesRegex(ValueError, "参加决定"):
            self.app.perform(LIN, "decide_initiative", {"decision": "maybe"})
        with self.assertRaisesRegex(ValueError, "必须是布尔值"):
            self.app.perform(LIN, "decide_initiative", {"decision": "accept"})
            self.app.perform(ZHOU, "decide_initiative", {"decision": "accept"})
            first = self.app.view(LIN)["events"][0]["event_id"]
            self.app.perform(LIN, "run_event", {"event_id": first})
            request = self.app.view(LIN)["my_clarifications"][0]
            self.app.perform(
                LIN,
                "answer_clarification",
                {
                    "request_id": request["request_id"],
                    "text": "回答",
                    "use_in_simulation": "yes",
                },
            )


class WorkbenchHttpTests(unittest.TestCase):
    def setUp(self):
        self.server = make_server(0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)

    def request_json(self, path, payload=None):
        data = None
        headers = {}
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = Request(self.base + path, data=data, headers=headers)
        with urlopen(request, timeout=3) as response:
            return response.status, json.loads(response.read().decode("utf-8"))

    def test_static_page_health_and_security_headers(self):
        with urlopen(self.base + "/", timeout=3) as response:
            html = response.read().decode("utf-8")
            self.assertEqual(response.status, 200)
            self.assertIn("本机双人演练", html)
            self.assertIn("简明体验", html)
            self.assertIn("负责人详情", html)
            self.assertIn("default-src 'self'", response.headers["Content-Security-Policy"])
            self.assertEqual(response.headers["X-Frame-Options"], "DENY")
        with urlopen(self.base + "/app.js", timeout=3) as response:
            script = response.read().decode("utf-8")
            self.assertIn("loadView()", script)
            self.assertIn("renderExperienceTimeline", script)
            self.assertIn("renderExperienceManual", script)
            self.assertIn("负责人审阅视图", script)
        with urlopen(self.base + "/styles.css", timeout=3) as response:
            styles = response.read().decode("utf-8")
            self.assertIn("--teal", styles)
            self.assertIn(".mode-switch", styles)
            self.assertIn(".result-hero", styles)
        status, health = self.request_json("/api/health")
        self.assertEqual(status, 200)
        self.assertTrue(health["local_only"])
        self.assertEqual(health["external_model_calls"], 0)

    def test_http_action_and_role_filtered_state_round_trip(self):
        status, view = self.request_json(f"/api/state?actor={LIN}")
        self.assertEqual(status, 200)
        self.assertEqual(view["view"]["stage"]["id"], "initiative")
        status, result = self.request_json(
            "/api/action",
            {"actor": LIN, "action": "decide_initiative", "payload": {"decision": "accept"}},
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["view"]["actor"], LIN)
        status, zhou = self.request_json(f"/api/state?actor={ZHOU}")
        self.assertEqual(status, 200)
        self.assertEqual(zhou["view"]["stage"]["id"], "initiative")
        zhou_vote = next(item for item in zhou["view"]["initiative"]["votes"] if item["actor"] == LIN)
        self.assertEqual(zhou_vote["decision"], "accept")

    def test_http_permission_error_is_403_without_mutating_room(self):
        self.request_json("/api/action", {"actor": LIN, "action": "decide_initiative", "payload": {"decision": "accept"}})
        self.request_json("/api/action", {"actor": ZHOU, "action": "decide_initiative", "payload": {"decision": "accept"}})
        _, state = self.request_json(f"/api/state?actor={LIN}")
        first = state["view"]["events"][0]["event_id"]
        self.request_json("/api/action", {"actor": LIN, "action": "run_event", "payload": {"event_id": first}})
        _, state = self.request_json(f"/api/state?actor={LIN}")
        request_id = state["view"]["my_clarifications"][0]["request_id"]
        payload = json.dumps(
            {
                "actor": ZHOU,
                "action": "answer_clarification",
                "payload": {"request_id": request_id, "text": "越权"},
            },
            ensure_ascii=False,
        ).encode("utf-8")
        request = Request(
            self.base + "/api/action",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        with self.assertRaises(HTTPError) as caught:
            urlopen(request, timeout=3)
        self.assertEqual(caught.exception.code, 403)
        error = json.loads(caught.exception.read().decode("utf-8"))
        self.assertEqual(error["error"]["code"], "PERMISSION_DENIED")
        with self.assertRaises(HTTPError) as missing:
            urlopen(self.base + "/../server.py", timeout=3)
        self.assertEqual(missing.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
