"""Offline tests for the v21 DeepSeek expression adapter and freeze runner.

Every transport in this file is a synthetic in-memory fixture.  The tests do
not read a saved credential, inspect a real profile or open a socket.
"""

from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
V21_ROOT = HERE.parent
if str(V21_ROOT) not in sys.path:
    sys.path.insert(0, str(V21_ROOT))

import development_cases  # noqa: E402
import expression_adapter  # noqa: E402
import generation_port  # noqa: E402
import run_development  # noqa: E402
import typed_expression  # noqa: E402

import engine  # noqa: E402


SYNTHETIC_KEY = "sk-v21-offline-fixture-00000001"


def request_for_case(case: dict[str, object]) -> dict[str, object]:
    context = run_development._sealed(case)
    return typed_expression.expression_request(context, case["decision"])


def response_content(request: dict[str, object]) -> str:
    fixed = request["fixed_decision"]
    evidence = request["allowed_evidence"]
    assert isinstance(fixed, dict)
    assert isinstance(evidence, list)
    return json.dumps(
        {
            "claims": [
                {
                    "type": "inference_text",
                    "text": fixed["public_intent"],
                    "status": "inference",
                    "evidence_ids": [row["id"] for row in evidence],
                    "principle_ids": [],
                    "uncertainty": typed_expression.FIXED_UNCERTAINTY,
                }
            ],
            "follow_up": None,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )


class FakeTransport:
    def __init__(self, *, model: str = "deepseek-flash", finish: str = "stop") -> None:
        self.model = model
        self.finish = finish
        self.posts = 0
        self.request_digests: list[str] = []

    def post(self, url, body, headers, timeout):
        self.posts += 1
        self.request_digests.append(
            hashlib_digest(body)
        )
        envelope = json.loads(body.decode("utf-8"))
        request = json.loads(envelope["messages"][1]["content"])
        return json.dumps(
            {
                "model": self.model,
                "choices": [
                    {
                        "message": {"content": response_content(request)},
                        "finish_reason": self.finish,
                    }
                ],
                "usage": {
                    "prompt_tokens": min(len(body), 100),
                    "completion_tokens": 90,
                },
                "system_fingerprint": "offline-test-fingerprint",
            },
            ensure_ascii=False,
        ).encode("utf-8")


def hashlib_digest(value: bytes) -> str:
    import hashlib

    return hashlib.sha256(value).hexdigest()


class RaisingTransport:
    def __init__(self) -> None:
        self.posts = 0

    def post(self, url, body, headers, timeout):
        self.posts += 1
        raise OSError("synthetic transport failure")


class AdapterAndDevelopmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cases = development_cases.development_cases()
        cls.first_case = cls.cases[0]
        cls.first_request = request_for_case(cls.first_case)

    def test_new_cases_plan_is_bounded_and_offline_review_passes(self):
        self.assertEqual(len(self.cases), 8)
        self.assertEqual(
            len({case["case_id"] for case in self.cases}),
            8,
        )
        self.assertTrue(
            all(
                case["decision"]["scope"] == "simulation_only"
                for case in self.cases
            )
        )
        plan = run_development.development_plan(self.cases)
        self.assertEqual(plan["max_requests"], 8)
        self.assertLessEqual(
            Decimal(plan["conservative_reservation_cny"]),
            expression_adapter.MAX_RUN_CAP_CNY,
        )
        with patch.object(
            socket,
            "socket",
            side_effect=AssertionError("离线复核不得创建套接字"),
        ):
            report = run_development.run_offline(self.cases)
        self.assertEqual(report["accepted"], 8)
        self.assertEqual(report["total"], 8)
        self.assertEqual(report["external_model_calls"], 0)
        self.assertTrue(
            all(row["external_model_calls"] == 0 for row in report["rows"])
        )

    def test_unauthorized_adapter_reads_no_key_and_never_transports(self):
        with tempfile.TemporaryDirectory() as temporary:
            adapter = expression_adapter.DeepSeekExpressionClient(
                Path(temporary) / "ledger.json",
                authorization=None,
                max_calls=1,
                run_cap=Decimal("1.00"),
                credential_loader=lambda: self.fail("不得读取 Key"),
                transport=RaisingTransport(),
                budget_reader=lambda _root: self.fail("不得读取预算"),
            )
            with self.assertRaises(expression_adapter.AdapterError) as caught:
                adapter.generate(self.first_request)
            self.assertEqual(caught.exception.code, "LIVE_AUTHORIZATION_REQUIRED")
            self.assertEqual(adapter.external_model_calls, 0)
            self.assertEqual(adapter.credential_source, "not_loaded")
            self.assertFalse(adapter.ledger.path.exists())

    def test_authorized_fake_transport_is_sanitized_and_budgeted(self):
        with tempfile.TemporaryDirectory() as temporary:
            transport = FakeTransport()
            loads = 0

            def load_key():
                nonlocal loads
                loads += 1
                return SYNTHETIC_KEY

            adapter = expression_adapter.DeepSeekExpressionClient(
                Path(temporary) / "ledger.json",
                authorization=expression_adapter.AUTHORIZATION,
                max_calls=1,
                run_cap=Decimal("1.00"),
                credential_loader=load_key,
                transport=transport,
                budget_reader=lambda _root: {"remaining_cny": "100"},
            )
            raw = adapter.generate(self.first_request)
            parsed = generation_port.parse_model_candidate(raw)
            self.assertEqual(
                parsed["claims"][0]["text"],
                self.first_case["decision"]["public_intent"],
            )
            self.assertEqual(transport.posts, 1)
            self.assertEqual(loads, 1)
            self.assertEqual(adapter.credential_source, "injected_loader")
            self.assertEqual(adapter.external_model_calls, 1)
            self.assertEqual(adapter.ledger.summary()["status"], "ready")
            serialized = json.dumps(
                {"audits": adapter.audits, "summary": adapter.ledger.summary()},
                ensure_ascii=False,
            )
            self.assertNotIn(SYNTHETIC_KEY, serialized)
            self.assertNotIn(self.first_case["decision"]["public_intent"], serialized)
            with self.assertRaises(expression_adapter.AdapterError) as caught:
                adapter.generate(self.first_request)
            self.assertEqual(caught.exception.code, "REQUEST_LIMIT")
            self.assertEqual(transport.posts, 1)

    def test_per_run_and_cumulative_budget_stop_before_key_or_network(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "ledger.json"
            body = expression_adapter.request_body(self.first_request)
            held = expression_adapter.reservation(len(body))
            adapter = expression_adapter.DeepSeekExpressionClient(
                path,
                authorization=expression_adapter.AUTHORIZATION,
                max_calls=1,
                run_cap=held - Decimal("0.000001"),
                credential_loader=lambda: self.fail("不得读取 Key"),
                transport=RaisingTransport(),
                budget_reader=lambda _root: {"remaining_cny": "100"},
            )
            with self.assertRaises(expression_adapter.AdapterError) as caught:
                adapter.generate(self.first_request)
            self.assertEqual(caught.exception.code, "BUDGET_LIMIT")
            self.assertEqual(adapter.external_model_calls, 0)
            self.assertFalse(path.exists())

            adapter.run_cap = held
            adapter._budget_reader = lambda _root: {"remaining_cny": "0"}
            with self.assertRaises(expression_adapter.AdapterError) as caught:
                adapter.generate(self.first_request)
            self.assertEqual(caught.exception.code, "BUDGET_LIMIT")
            self.assertEqual(adapter.external_model_calls, 0)
            self.assertFalse(path.exists())

    def test_transport_failure_is_pending_and_never_retried(self):
        with tempfile.TemporaryDirectory() as temporary:
            transport = RaisingTransport()
            adapter = expression_adapter.DeepSeekExpressionClient(
                Path(temporary) / "ledger.json",
                authorization=expression_adapter.AUTHORIZATION,
                max_calls=2,
                run_cap=Decimal("1.00"),
                credential_loader=lambda: SYNTHETIC_KEY,
                transport=transport,
                budget_reader=lambda _root: {"remaining_cny": "100"},
            )
            with self.assertRaises(expression_adapter.AdapterError) as caught:
                adapter.generate(self.first_request)
            self.assertEqual(caught.exception.code, "TRANSPORT_UNCERTAIN")
            self.assertEqual(transport.posts, 1)
            self.assertEqual(adapter.external_model_calls, 1)
            self.assertEqual(
                adapter.ledger.summary()["status"],
                "pending_reconciliation",
            )
            with self.assertRaises(expression_adapter.AdapterError) as caught:
                adapter.generate(self.first_request)
            self.assertIn(
                caught.exception.code,
                {"LEDGER_PENDING", "LEDGER_BLOCKED"},
            )
            self.assertEqual(transport.posts, 1)
            self.assertEqual(adapter.external_model_calls, 1)

    def test_model_usage_mismatch_blocks_subsequent_call(self):
        with tempfile.TemporaryDirectory() as temporary:
            transport = FakeTransport(model="wrong-model")
            adapter = expression_adapter.DeepSeekExpressionClient(
                Path(temporary) / "ledger.json",
                authorization=expression_adapter.AUTHORIZATION,
                max_calls=2,
                run_cap=Decimal("1.00"),
                credential_loader=lambda: SYNTHETIC_KEY,
                transport=transport,
                budget_reader=lambda _root: {"remaining_cny": "100"},
            )
            with self.assertRaises(expression_adapter.AdapterError) as caught:
                adapter.generate(self.first_request)
            self.assertEqual(caught.exception.code, "MODEL_USAGE_UNVERIFIED")
            self.assertEqual(transport.posts, 1)
            self.assertEqual(adapter.external_model_calls, 1)
            with self.assertRaises(expression_adapter.AdapterError) as caught:
                adapter.generate(self.first_request)
            self.assertEqual(caught.exception.code, "LEDGER_BLOCKED")
            self.assertEqual(transport.posts, 1)

    def test_incomplete_finish_is_rejected_after_settlement(self):
        with tempfile.TemporaryDirectory() as temporary:
            transport = FakeTransport(finish="length")
            adapter = expression_adapter.DeepSeekExpressionClient(
                Path(temporary) / "ledger.json",
                authorization=expression_adapter.AUTHORIZATION,
                max_calls=1,
                run_cap=Decimal("1.00"),
                credential_loader=lambda: SYNTHETIC_KEY,
                transport=transport,
                budget_reader=lambda _root: {"remaining_cny": "100"},
            )
            with self.assertRaises(expression_adapter.AdapterError) as caught:
                adapter.generate(self.first_request)
            self.assertEqual(caught.exception.code, "OUTPUT_INCOMPLETE")
            self.assertEqual(transport.posts, 1)
            self.assertEqual(adapter.ledger.summary()["status"], "ready")

    def test_adapter_plugs_into_v20_twenty_action_timeline(self):
        with tempfile.TemporaryDirectory() as temporary:
            transport = FakeTransport()
            adapter = expression_adapter.DeepSeekExpressionClient(
                Path(temporary) / "ledger.json",
                authorization=expression_adapter.AUTHORIZATION,
                max_calls=20,
                run_cap=Decimal("1.00"),
                credential_loader=lambda: SYNTHETIC_KEY,
                transport=transport,
                budget_reader=lambda _root: {"remaining_cny": "100"},
            )
            provider = generation_port.InjectedGenerativeExpressionProvider(adapter)
            with patch.object(
                socket,
                "socket",
                side_effect=AssertionError("假运输不得创建套接字"),
            ):
                run = engine.run_autonomous(
                    "v21-adapter-integration",
                    expression_provider=provider,
                ).run
            self.assertEqual(transport.posts, 20)
            self.assertEqual(adapter.external_model_calls, 20)
            self.assertEqual(run["external_model_calls"], 20)
            self.assertEqual(run["result"]["stats"]["typed_expressions_validated"], 20)
            audits = [
                action["structured_action"]["expression"]["typed_validation"][
                    "provider_audit"
                ]
                for node in run["nodes"]
                for action in node["actions"]
            ]
            self.assertEqual(len(audits), 20)
            self.assertTrue(
                all(
                    audit["model_id"] == "deepseek-flash"
                    and audit["external_model_calls"] == 1
                    for audit in audits
                )
            )

    def test_freeze_is_exclusive_and_tamper_evident(self):
        record = run_development.create_freeze()
        run_development.verify_freeze(record)
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "freeze.json"
            run_development.write_new(path, record)
            loaded = run_development.load_freeze(path)
            self.assertEqual(loaded["case_set_sha256"], record["case_set_sha256"])
            with self.assertRaises(FileExistsError):
                run_development.write_new(path, record)
        tampered = deepcopy(record)
        tampered["cases"][0]["decision"]["public_intent"] += "篡改"
        with self.assertRaises(run_development.DevelopmentError) as caught:
            run_development.verify_freeze(tampered)
        self.assertEqual(caught.exception.code, "FREEZE_TAMPERED")

    def test_live_gate_precedes_freeze_credential_budget_and_output(self):
        missing = Path(tempfile.gettempdir()) / "v21-does-not-exist-freeze.json"
        with self.assertRaises(run_development.DevelopmentError) as caught:
            run_development.execute_live(
                Path(tempfile.gettempdir()) / "v21-should-not-exist.json",
                authorization=None,
                credential_loader=lambda: self.fail("不得读取 Key"),
                freeze_path=missing,
            )
        self.assertEqual(caught.exception.code, "AUTHORIZATION_REQUIRED")

    def test_live_runner_with_fake_transport_reports_all_cases_without_key_leak(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            freeze = root / "freeze.json"
            output = root / "report.json"
            ledger = root / "budget-ledger.json"
            run_development.write_new(freeze, run_development.create_freeze())
            transport = FakeTransport()
            loads = 0

            def load_key():
                nonlocal loads
                loads += 1
                return SYNTHETIC_KEY

            report = run_development.execute_live(
                output,
                authorization=expression_adapter.AUTHORIZATION,
                credential_loader=load_key,
                transport=transport,
                budget_reader=lambda _root: {"remaining_cny": "100"},
                ledger_path=ledger,
                freeze_path=freeze,
            )
            self.assertEqual(report["status"], "completed")
            self.assertEqual(report["accepted"], 8)
            self.assertEqual(report["total"], 8)
            self.assertEqual(report["external_model_calls"], 8)
            self.assertEqual(transport.posts, 8)
            self.assertEqual(loads, 1)
            self.assertEqual(report["credential_source"], "injected_loader")
            self.assertTrue(report["exact_fixed_intent_prevents_free_wording_evaluation"])
            persisted = output.read_text(encoding="utf-8")
            self.assertNotIn(SYNTHETIC_KEY, persisted)
            self.assertNotIn("Authorization", persisted)
            with self.assertRaises(FileExistsError):
                run_development.execute_live(
                    output,
                    authorization=expression_adapter.AUTHORIZATION,
                    credential_loader=load_key,
                    transport=transport,
                    budget_reader=lambda _root: {"remaining_cny": "100"},
                    ledger_path=ledger,
                    freeze_path=freeze,
                )
            self.assertEqual(loads, 1)


if __name__ == "__main__":
    unittest.main()
