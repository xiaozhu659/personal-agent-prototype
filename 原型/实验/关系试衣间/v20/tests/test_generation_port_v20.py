"""Controlled generative-model port tests for v20.

All clients here are offline fixtures.  They exercise request minimization,
strict response parsing, host-owned call accounting and fail-closed v38
binding without loading credentials or opening a socket.
"""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import socket
import sys
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
V20_ROOT = HERE.parent
if str(V20_ROOT) not in sys.path:
    sys.path.insert(0, str(V20_ROOT))

import contracts  # noqa: E402
import engine  # noqa: E402
import generation_port  # noqa: E402
import typed_expression  # noqa: E402


def exact_response(request: dict[str, object]) -> str:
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


class ScriptedModelClient:
    model_id = "offline-scripted-model-v1"

    def __init__(self, *, external_increment: int = 0) -> None:
        self.external_model_calls = 0
        self.external_increment = external_increment
        self.requests: list[dict[str, object]] = []

    def generate(self, request: dict[str, object]) -> str:
        self.requests.append(deepcopy(request))
        self.external_model_calls += self.external_increment
        return exact_response(request)


class ResponseMutator(ScriptedModelClient):
    def __init__(self, mutate) -> None:
        super().__init__()
        self.mutate = mutate

    def generate(self, request: dict[str, object]) -> str:
        self.requests.append(deepcopy(request))
        raw = exact_response(request)
        return self.mutate(request, raw)


class RaisingClient(ScriptedModelClient):
    def generate(self, request: dict[str, object]) -> str:
        raise RuntimeError("synthetic client failure")


class OvercountingClient(ScriptedModelClient):
    def __init__(self) -> None:
        super().__init__()
        self.external_model_calls = -1


class UnregisteredProvider(typed_expression.OfflineTypedExpressionProvider):
    provider_id = "unregistered_generative_provider"


class SpoofedModelPortProvider(typed_expression.OfflineTypedExpressionProvider):
    provider_id = typed_expression.MODEL_PORT_PROVIDER


class ControlledGenerationPortTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = ScriptedModelClient()
        cls.provider = generation_port.InjectedGenerativeExpressionProvider(cls.client)
        with patch.object(
            socket,
            "socket",
            side_effect=AssertionError("离线注入夹具不得创建套接字"),
        ):
            cls.artifact = engine.run_autonomous(
                "injected-port-v20",
                expression_provider=cls.provider,
            )
        cls.run_data = cls.artifact.run

    def test_request_is_minimal_owner_scoped_and_call_is_audited(self) -> None:
        actions = [
            action
            for node in self.run_data["nodes"]
            for action in node["actions"]
        ]
        self.assertEqual(len(actions), 20)
        self.assertEqual(len(self.client.requests), 20)
        self.assertEqual(
            self.run_data["expression_generation_calls"],
            len(self.client.requests),
        )
        self.assertEqual(self.run_data["external_model_calls"], 0)
        self.assertEqual(
            self.run_data["result"]["stats"]["expression_provider"],
            typed_expression.MODEL_PORT_PROVIDER,
        )
        for request, action in zip(self.client.requests, actions):
            self.assertEqual(
                set(request),
                {"schema", "task", "actor_id", "fixed_decision", "allowed_evidence", "output_contract"},
            )
            self.assertEqual(
                request["schema"],
                typed_expression.REQUEST_SCHEMA,
            )
            self.assertEqual(request["actor_id"], action["actor_id"])
            self.assertEqual(
                set(request["fixed_decision"]),
                {"action_type", "resource", "scope", "commitment", "public_intent"},
            )
            serialized = json.dumps(request, ensure_ascii=False)
            self.assertNotIn("private_reason", serialized)
            self.assertNotIn('"payload"', serialized)
            prefix = "S-" if action["actor_id"] == engine.SHEN else "T-"
            self.assertTrue(
                all(
                    row["id"].startswith(prefix)
                    for row in request["allowed_evidence"]
                )
            )
            audit = action["structured_action"]["expression"]["typed_validation"][
                "provider_audit"
            ]
            self.assertEqual(audit["kind"], "injected_generative_client")
            self.assertEqual(audit["model_id"], self.client.model_id)
            self.assertEqual(audit["generation_calls"], 1)
            self.assertEqual(audit["external_model_calls"], 0)
            self.assertEqual(len(audit["request_digest"]), 64)
            self.assertEqual(len(audit["response_digest"]), 64)

    def test_injected_expression_revalidates_and_contracts_stay_sealed(self) -> None:
        checked = 0
        for node in self.run_data["nodes"]:
            for action in node["actions"]:
                contract = action["structured_action"]
                contracts.validate_contract(
                    contract,
                    action_id=action["id"],
                    action_public_text=action["public_text"],
                )
                metadata = contract["expression"]["typed_validation"]
                result = typed_expression.revalidate_saved_expression(
                    metadata,
                    contract["decision"],
                    profile=self.run_data["profiles"][action["actor_id"]],
                    actor_id=action["actor_id"],
                )
                self.assertEqual(result.provider_id, typed_expression.MODEL_PORT_PROVIDER)
                self.assertEqual(result.provider_audit, metadata["provider_audit"])
                self.assertEqual(result.validation_digest, metadata["validation_digest"])
                checked += 1
        self.assertEqual(checked, 20)

    def test_external_call_count_comes_from_before_after_client_delta(self) -> None:
        client = ScriptedModelClient(external_increment=1)
        run = engine.run_autonomous(
            "accounted-model-calls",
            expression_provider=generation_port.InjectedGenerativeExpressionProvider(
                client
            ),
        ).run
        self.assertEqual(run["expression_generation_calls"], 20)
        self.assertEqual(run["external_model_calls"], 20)
        self.assertEqual(run["result"]["stats"]["external_model_calls"], 20)
        for node in run["nodes"]:
            for action in node["actions"]:
                audit = action["structured_action"]["expression"]["typed_validation"][
                    "provider_audit"
                ]
                self.assertEqual(audit["generation_calls"], 1)
                self.assertEqual(audit["external_model_calls"], 1)

    def test_raw_response_parser_rejects_repair_and_unsafe_shapes(self) -> None:
        request = self.client.requests[0]
        valid = exact_response(request)
        cases = (
            (None, "MODEL_RESPONSE_TYPE_INVALID"),
            ("  ", "MODEL_RESPONSE_TYPE_INVALID"),
            ("```json\n" + valid + "\n```", "MODEL_RESPONSE_JSON_INVALID"),
            ('{"claims":[],"claims":[],"follow_up":null}', "MODEL_RESPONSE_JSON_INVALID"),
            ('{"claims":[],"follow_up":NaN}', "MODEL_RESPONSE_JSON_INVALID"),
            ('{"claims":[],"follow_up":1e400}', "MODEL_RESPONSE_JSON_INVALID"),
            ('{"claims":[],"follow_up":"\\ud800"}', "MODEL_RESPONSE_JSON_INVALID"),
            ('{"claims":[],"\\ud800":null}', "MODEL_RESPONSE_JSON_INVALID"),
            ('{"claims":[],"follow_up":null} trailing', "MODEL_RESPONSE_JSON_INVALID"),
            ("[]", "MODEL_RESPONSE_SHAPE_INVALID"),
        )
        for raw, code in cases:
            with self.subTest(code=code, raw=repr(raw)[:80]):
                with self.assertRaises(typed_expression.TypedExpressionError) as caught:
                    generation_port.parse_model_candidate(raw)
                self.assertEqual(caught.exception.code, code)
        with self.assertRaises(typed_expression.TypedExpressionError) as caught:
            generation_port.parse_model_candidate("x" * 300, max_response_bytes=256)
        self.assertEqual(caught.exception.code, "MODEL_RESPONSE_TOO_LARGE")

    def test_model_cannot_rewrite_intent_or_borrow_other_owner_evidence(self) -> None:
        def rewrite_intent(request: dict[str, object], raw: str) -> str:
            payload = json.loads(raw)
            payload["claims"][0]["text"] = "我想换一种没有经过机制固定的说法。"
            return json.dumps(payload, ensure_ascii=False)

        def borrow_other_actor(request: dict[str, object], raw: str) -> str:
            payload = json.loads(raw)
            payload["claims"][0]["evidence_ids"] = [
                "T-F06" if request["actor_id"] == engine.SHEN else "S-F01"
            ]
            return json.dumps(payload, ensure_ascii=False)

        with self.assertRaises(typed_expression.TypedExpressionError) as caught:
            engine.run_autonomous(
                "rewrite-through-port",
                expression_provider=generation_port.InjectedGenerativeExpressionProvider(
                    ResponseMutator(rewrite_intent)
                ),
            )
        self.assertEqual(caught.exception.code, "EXPRESSION_REWRITES_INTENT")

        with self.assertRaises(typed_expression.ModelValidationError) as caught:
            engine.run_autonomous(
                "borrow-through-port",
                expression_provider=generation_port.InjectedGenerativeExpressionProvider(
                    ResponseMutator(borrow_other_actor)
                ),
            )
        self.assertEqual(caught.exception.code, "SEGMENT_SHAPE")

    def test_client_failure_accounting_and_provider_registration_fail_closed(self) -> None:
        with self.assertRaises(typed_expression.TypedExpressionError) as caught:
            engine.run_autonomous(
                "raising-client",
                expression_provider=generation_port.InjectedGenerativeExpressionProvider(
                    RaisingClient()
                ),
            )
        self.assertEqual(caught.exception.code, "MODEL_GENERATION_FAILED")

        with self.assertRaises(typed_expression.TypedExpressionError) as caught:
            generation_port.InjectedGenerativeExpressionProvider(OvercountingClient())
        self.assertEqual(caught.exception.code, "MODEL_CALL_ACCOUNTING_INVALID")

        class TwoCallsClient(ScriptedModelClient):
            def generate(self, request: dict[str, object]) -> str:
                self.external_model_calls += 2
                return exact_response(request)

        with self.assertRaises(typed_expression.TypedExpressionError) as caught:
            engine.run_autonomous(
                "two-calls",
                expression_provider=generation_port.InjectedGenerativeExpressionProvider(
                    TwoCallsClient()
                ),
            )
        self.assertEqual(caught.exception.code, "EXPRESSION_AUDIT_INVALID")

        with self.assertRaises(engine.SimulationInputError):
            engine.run_autonomous(
                "unregistered-provider",
                expression_provider=UnregisteredProvider(),
            )
        with self.assertRaises(engine.SimulationInputError):
            engine.run_autonomous(
                "spoofed-model-port",
                expression_provider=SpoofedModelPortProvider(),
            )

    def test_provider_audit_tampering_is_rejected(self) -> None:
        victim = next(
            action
            for node in self.run_data["nodes"]
            for action in node["actions"]
            if action["kind"] == "reschedule"
        )
        original = victim["structured_action"]
        mutations: list[dict[str, object]] = []

        changed = deepcopy(original)
        changed["expression"]["typed_validation"]["provider_audit"][
            "response_digest"
        ] = "0" * 64
        mutations.append(changed)

        changed = deepcopy(original)
        changed["expression"]["typed_validation"]["provider_audit"]["model_id"] = (
            "other-model"
        )
        mutations.append(changed)

        changed = deepcopy(original)
        changed["expression"]["typed_validation"]["provider_audit"][
            "external_model_calls"
        ] = 2
        mutations.append(changed)

        changed = deepcopy(original)
        changed["expression"]["provider"] = typed_expression.PROVIDER
        mutations.append(changed)

        for contract in mutations:
            with self.subTest(contract=contract["expression"]["provider"]):
                with self.assertRaises(contracts.ActionContractError):
                    contracts.validate_contract(contract, action_id=victim["id"])


if __name__ == "__main__":
    unittest.main()
