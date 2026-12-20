"""Offline tests for v23 dual-port DeepSeek fidelity development."""

from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
V23_ROOT = HERE.parent
V22_ROOT = V23_ROOT.parent / "v22"
for directory in (V22_ROOT, V23_ROOT):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import development_cases  # noqa: E402
import fidelity_adapters as adapters  # noqa: E402
import fidelity_contract as contract  # noqa: E402
import flash_execution  # noqa: E402
import offline_fixture_ports  # noqa: E402
import run_fidelity_development as runner  # noqa: E402
from v22_client import budget_inventory  # noqa: E402


SYNTHETIC_KEY = runner.OFFLINE_SYNTHETIC_KEY


def _bundle(case: dict[str, object]) -> contract.CandidateBundle:
    request = contract.generation_request(case)
    raw = offline_fixture_ports.OfflineParaphraseGenerator().generate(request)
    return contract.parse_paraphrase_candidate(raw, case)


def _reviewer_request(case: dict[str, object]) -> dict[str, object]:
    return contract.review_request(case, _bundle(case))


class FakeTransport:
    def __init__(
        self,
        *,
        model_id: str,
        responder,
        finish: str = "stop",
        completion_tokens: int | None = None,
        response_model: str | None = None,
        malformed: bytes | None = None,
        raises: bool = False,
    ) -> None:
        self.model_id = model_id
        self.responder = responder
        self.finish = finish
        self.completion_tokens = completion_tokens
        self.response_model = response_model or model_id
        self.malformed = malformed
        self.raises = raises
        self.posts = 0
        self.last_body = b""
        self.last_request: dict[str, object] = {}

    def post(self, url, body, headers, timeout):
        self.posts += 1
        self.last_body = body
        if self.raises:
            raise OSError("synthetic v23 transport failure")
        if self.malformed is not None:
            return self.malformed
        envelope = json.loads(body.decode("utf-8"))
        self.last_request = json.loads(envelope["messages"][1]["content"])
        content = self.responder(self.last_request)
        completion = (
            self.completion_tokens
            if self.completion_tokens is not None
            else min(120, max(1, len(content)))
        )
        return json.dumps(
            {
                "model": self.response_model,
                "choices": [
                    {
                        "message": {"content": content},
                        "finish_reason": self.finish,
                    }
                ],
                "usage": {
                    "prompt_tokens": min(len(body), 100),
                    "completion_tokens": completion,
                },
                "system_fingerprint": "v23-offline-fixture",
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")


def generator_transport(**overrides) -> FakeTransport:
    fixture = offline_fixture_ports.OfflineParaphraseGenerator()
    return FakeTransport(
        model_id=adapters.GENERATOR_MODEL_ID,
        responder=fixture.generate,
        **overrides,
    )


def reviewer_transport(**overrides) -> FakeTransport:
    fixture = offline_fixture_ports.OfflineFaithfulReviewerFixture()
    overrides.setdefault("completion_tokens", 140)
    return FakeTransport(
        model_id=adapters.REVIEWER_MODEL_ID,
        responder=fixture.review,
        **overrides,
    )


class AdapterAndRunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cases = development_cases.development_cases()
        cls.first = cls.cases[0]

    def test_plan_bounds_one_flash_model_on_two_ports_and_worst_case_reviewer(self):
        plan = runner.development_plan(self.cases)
        self.assertEqual(plan["generator"]["model_id"], "deepseek-flash")
        self.assertEqual(plan["reviewer"]["model_id"], "deepseek-flash")
        self.assertNotEqual(
            plan["generator"]["provider_id"],
            plan["reviewer"]["reviewer_id"],
        )
        self.assertEqual(plan["generator"]["max_calls"], 8)
        self.assertEqual(plan["reviewer"]["max_calls"], 8)
        self.assertEqual(plan["max_external_model_calls"], 16)
        self.assertLessEqual(
            Decimal(plan["combined_conservative_reservation_cny"]),
            runner.MAX_RUN_CAP_CNY,
        )
        self.assertTrue(
            all(
                row["reviewer_upper_bound_request_bytes"]
                >= row["generation_request_bytes"]
                for row in plan["cases"]
            )
        )
        for case, row in zip(self.cases, plan["cases"]):
            generation_body = adapters.generator_request_body(
                contract.generation_request(case)
            )
            review_body = adapters.reviewer_request_body(
                _reviewer_request(case)
            )
            self.assertEqual(
                row["generation_request_digest"],
                hashlib.sha256(generation_body).hexdigest(),
            )
            self.assertLessEqual(
                len(review_body),
                row["reviewer_upper_bound_request_bytes"],
            )

    def test_unauthorized_clients_read_no_key_budget_or_network(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            gen = adapters.DeepSeekParaphraseGeneratorClient(
                root / "generation-ledger.json",
                authorization=None,
                max_calls=1,
                run_cap=Decimal("1.00"),
                credential_loader=lambda: self.fail("不得读取 Key"),
                transport=FakeTransport(
                    model_id=adapters.GENERATOR_MODEL_ID,
                    responder=lambda request: self.fail("不得联网"),
                ),
                budget_reader=lambda _root: self.fail("不得读取预算"),
            )
            reviewer = adapters.DeepSeekSemanticFidelityReviewerClient(
                root / "reviewer-ledger.json",
                authorization=None,
                max_calls=1,
                run_cap=Decimal("1.00"),
                credential_loader=lambda: self.fail("不得读取 Key"),
                transport=FakeTransport(
                    model_id=adapters.REVIEWER_MODEL_ID,
                    responder=lambda request: self.fail("不得联网"),
                ),
                budget_reader=lambda _root: self.fail("不得读取预算"),
            )
            for client, request in (
                (gen, contract.generation_request(self.first)),
                (reviewer, _reviewer_request(self.first)),
            ):
                with self.subTest(client=type(client).__name__):
                    method = (
                        client.generate
                        if isinstance(
                            client,
                            adapters.DeepSeekParaphraseGeneratorClient,
                        )
                        else client.review
                    )
                    with self.assertRaises(adapters.AdapterError) as caught:
                        method(request)
                    self.assertEqual(
                        caught.exception.code,
                        "LIVE_AUTHORIZATION_REQUIRED",
                    )
                    self.assertEqual(client.external_model_calls, 0)
                    self.assertEqual(client.credential_source, "not_loaded")
            self.assertEqual(list(root.iterdir()), [])

    def test_wrong_authorization_marker_fails_at_construction(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(adapters.AdapterError) as caught:
                adapters.DeepSeekParaphraseGeneratorClient(
                    Path(temporary) / "ledger.json",
                    authorization="V22_NOT_V23",
                    credential_loader=lambda: self.fail("不得读取 Key"),
                )
            self.assertEqual(caught.exception.code, "AUTHORIZATION_INVALID")

    def test_real_clients_pass_v22_generation_and_review_contracts(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            generation_http = generator_transport()
            review_http = reviewer_transport()
            generator = adapters.DeepSeekParaphraseGeneratorClient(
                root / "v23_generation_ledger.json",
                authorization=adapters.AUTHORIZATION,
                max_calls=1,
                run_cap=Decimal("8.00"),
                credential_loader=lambda: SYNTHETIC_KEY,
                transport=generation_http,
                budget_reader=lambda _root: {"remaining_cny": "100"},
            )
            reviewer = adapters.DeepSeekSemanticFidelityReviewerClient(
                root / "v23_reviewer_ledger.json",
                authorization=adapters.AUTHORIZATION,
                max_calls=1,
                run_cap=Decimal("8.00"),
                credential_loader=lambda: SYNTHETIC_KEY,
                transport=review_http,
                budget_reader=lambda _root: {"remaining_cny": "100"},
            )
            raw = generator.generate(contract.generation_request(self.first))
            bundle = contract.parse_paraphrase_candidate(raw, self.first)
            raw_review = reviewer.review(
                contract.review_request(self.first, bundle)
            )
            fidelity = contract.parse_and_validate_review(
                raw_review,
                self.first,
                bundle,
            )
            self.assertEqual(fidelity.verdict, "faithful")
            self.assertEqual(generation_http.posts, 1)
            self.assertEqual(review_http.posts, 1)
            self.assertEqual(generator.provider_id, adapters.GENERATOR_PROVIDER_ID)
            self.assertEqual(reviewer.reviewer_id, adapters.REVIEWER_ID)
            self.assertEqual(generator.model_id, reviewer.model_id)
            self.assertEqual(generator.model_id, "deepseek-flash")
            self.assertNotEqual(generator.provider_id, reviewer.reviewer_id)

    def test_transport_bodies_hide_original_and_two_flash_ledgers_are_separate(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            generation_http = generator_transport()
            review_http = reviewer_transport()
            generator = adapters.DeepSeekParaphraseGeneratorClient(
                root / "v23_generation_ledger.json",
                authorization=adapters.AUTHORIZATION,
                max_calls=1,
                run_cap=Decimal("8.00"),
                credential_loader=lambda: SYNTHETIC_KEY,
                transport=generation_http,
                budget_reader=lambda _root: {"remaining_cny": "100"},
            )
            reviewer = adapters.DeepSeekSemanticFidelityReviewerClient(
                root / "v23_reviewer_ledger.json",
                authorization=adapters.AUTHORIZATION,
                max_calls=1,
                run_cap=Decimal("8.00"),
                credential_loader=lambda: SYNTHETIC_KEY,
                transport=review_http,
                budget_reader=lambda _root: {"remaining_cny": "100"},
            )
            raw = generator.generate(contract.generation_request(self.first))
            bundle = contract.parse_paraphrase_candidate(raw, self.first)
            reviewer.review(contract.review_request(self.first, bundle))
            generation_wire = generation_http.last_body.decode("utf-8")
            review_wire = review_http.last_body.decode("utf-8")
            hidden = self.first["decision"]["public_intent"]
            reference = offline_fixture_ports.FIXTURE_PARAPHRASES[
                "MF-V22F01"
            ]
            self.assertNotIn(hidden, generation_wire)
            self.assertNotIn(reference, generation_wire)
            self.assertNotIn(hidden, review_wire)
            self.assertIn(adapters.GENERATOR_MODEL_ID, generation_wire)
            self.assertIn(adapters.REVIEWER_MODEL_ID, review_wire)

            generation_state = json.loads(
                (root / "v23_generation_ledger.json").read_text(
                    encoding="utf-8"
                )
            )
            review_state = json.loads(
                (root / "v23_reviewer_ledger.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(
                generation_state["calls"][0]["requested_model_alias"],
                "deepseek-flash",
            )
            self.assertEqual(
                review_state["calls"][0]["requested_model_alias"],
                "deepseek-flash",
            )
            inventory = budget_inventory(root)
            self.assertEqual(inventory["ledger_count"], 2)
            self.assertEqual(inventory["historical_open_requests"], 0)
            self.assertGreater(
                Decimal(inventory["conservative_used_cny"]),
                Decimal("0"),
            )

    def test_per_run_and_cumulative_budget_stop_before_key_or_ledger(self):
        requests = (
            (
                adapters.DeepSeekParaphraseGeneratorClient,
                contract.generation_request(self.first),
                adapters.generator_request_body,
                adapters.generator_reservation,
                "generate",
            ),
            (
                adapters.DeepSeekSemanticFidelityReviewerClient,
                _reviewer_request(self.first),
                adapters.reviewer_request_body,
                adapters.reviewer_reservation,
                "review",
            ),
        )
        for client_class, request, body_fn, reserve_fn, method_name in requests:
            with self.subTest(client=client_class.__name__):
                with tempfile.TemporaryDirectory() as temporary:
                    ledger = Path(temporary) / "v23-ledger.json"
                    body = body_fn(request)
                    held = reserve_fn(len(body))
                    client = client_class(
                        ledger,
                        authorization=adapters.AUTHORIZATION,
                        max_calls=1,
                        run_cap=held - Decimal("0.000001"),
                        credential_loader=lambda: self.fail("不得读取 Key"),
                        transport=FakeTransport(
                            model_id=client_class.model_id,
                            responder=lambda request: self.fail("不得联网"),
                        ),
                        budget_reader=lambda _root: {"remaining_cny": "100"},
                    )
                    with self.assertRaises(adapters.AdapterError) as caught:
                        getattr(client, method_name)(request)
                    self.assertEqual(caught.exception.code, "BUDGET_LIMIT")
                    self.assertEqual(client.external_model_calls, 0)
                    self.assertFalse(ledger.exists())

                    client.run_cap = held
                    client._budget_reader = lambda _root: {"remaining_cny": "0"}
                    with self.assertRaises(adapters.AdapterError) as caught:
                        getattr(client, method_name)(request)
                    self.assertEqual(caught.exception.code, "BUDGET_LIMIT")
                    self.assertEqual(client.external_model_calls, 0)
                    self.assertFalse(ledger.exists())

    def test_transport_or_envelope_failure_is_pending_and_never_retried(self):
        variants = (
            ("transport", {"raises": True}, "TRANSPORT_UNCERTAIN"),
            (
                "envelope",
                {"malformed": b"not-json"},
                "RESPONSE_UNVERIFIED",
            ),
        )
        for label, overrides, expected_code in variants:
            with self.subTest(label=label):
                with tempfile.TemporaryDirectory() as temporary:
                    ledger = Path(temporary) / "v23_generation_ledger.json"
                    transport = generator_transport(**overrides)
                    client = adapters.DeepSeekParaphraseGeneratorClient(
                        ledger,
                        authorization=adapters.AUTHORIZATION,
                        max_calls=2,
                        run_cap=Decimal("8.00"),
                        credential_loader=lambda: SYNTHETIC_KEY,
                        transport=transport,
                        budget_reader=lambda _root: {"remaining_cny": "100"},
                    )
                    request = contract.generation_request(self.first)
                    with self.assertRaises(adapters.AdapterError) as caught:
                        client.generate(request)
                    self.assertEqual(caught.exception.code, expected_code)
                    self.assertEqual(client.external_model_calls, 1)
                    self.assertEqual(transport.posts, 1)
                    self.assertEqual(
                        client.ledger.summary()["status"],
                        "pending_reconciliation",
                    )
                    with self.assertRaises(adapters.AdapterError) as caught:
                        client.generate(request)
                    self.assertEqual(caught.exception.code, "LEDGER_BLOCKED")
                    self.assertEqual(transport.posts, 1)
                    self.assertEqual(client.external_model_calls, 1)

    def test_model_or_usage_mismatch_blocks_both_ports(self):
        configs = (
            (
                adapters.DeepSeekParaphraseGeneratorClient,
                generator_transport,
                contract.generation_request,
                "generate",
                adapters.GENERATOR_MODEL_ID,
                adapters.GENERATOR_MAX_OUTPUT_TOKENS,
            ),
            (
                adapters.DeepSeekSemanticFidelityReviewerClient,
                reviewer_transport,
                _reviewer_request,
                "review",
                adapters.REVIEWER_MODEL_ID,
                adapters.REVIEWER_MAX_OUTPUT_TOKENS,
            ),
        )
        for (
            client_class,
            transport_factory,
            request_factory,
            method_name,
            correct_model,
            max_output,
        ) in configs:
            for label, overrides in (
                ("model", {"response_model": "wrong-model"}),
                ("usage", {"completion_tokens": max_output + 1}),
            ):
                with self.subTest(port=client_class.__name__, label=label):
                    with tempfile.TemporaryDirectory() as temporary:
                        transport = transport_factory(**overrides)
                        client = client_class(
                            Path(temporary) / "v23-ledger.json",
                            authorization=adapters.AUTHORIZATION,
                            max_calls=2,
                            run_cap=Decimal("8.00"),
                            credential_loader=lambda: SYNTHETIC_KEY,
                            transport=transport,
                            budget_reader=lambda _root: {
                                "remaining_cny": "100"
                            },
                        )
                        request = request_factory(self.first)
                        with self.assertRaises(adapters.AdapterError) as caught:
                            getattr(client, method_name)(request)
                        self.assertEqual(
                            caught.exception.code,
                            "MODEL_USAGE_UNVERIFIED",
                        )
                        self.assertEqual(transport.posts, 1)
                        self.assertEqual(
                            client.ledger.summary()["status"],
                            "blocked",
                        )
                        with self.assertRaises(adapters.AdapterError) as caught:
                            getattr(client, method_name)(request)
                        self.assertEqual(caught.exception.code, "LEDGER_BLOCKED")
                        self.assertEqual(transport.posts, 1)

    def test_incomplete_finish_is_settled_but_rejected_without_retry(self):
        with tempfile.TemporaryDirectory() as temporary:
            transport = generator_transport(finish="length")
            client = adapters.DeepSeekParaphraseGeneratorClient(
                Path(temporary) / "v23_generation_ledger.json",
                authorization=adapters.AUTHORIZATION,
                max_calls=1,
                run_cap=Decimal("8.00"),
                credential_loader=lambda: SYNTHETIC_KEY,
                transport=transport,
                budget_reader=lambda _root: {"remaining_cny": "100"},
            )
            with self.assertRaises(adapters.AdapterError) as caught:
                client.generate(contract.generation_request(self.first))
            self.assertEqual(caught.exception.code, "OUTPUT_INCOMPLETE")
            self.assertEqual(transport.posts, 1)
            self.assertEqual(client.ledger.summary()["status"], "ready")
            persisted = json.dumps(
                {
                    "audits": client.audits,
                    "ledger": client.ledger.summary(),
                    "state": json.loads(
                        (
                            Path(temporary) / "v23_generation_ledger.json"
                        ).read_text(encoding="utf-8")
                    ),
                },
                ensure_ascii=False,
            )
            self.assertNotIn(SYNTHETIC_KEY, persisted)
            self.assertNotIn("Authorization", persisted)
            self.assertNotIn(self.first["decision"]["public_intent"], persisted)

    def test_fake_http_transports_drive_real_clients_through_eight_cases(self):
        generation_http = runner.ScriptedGeneratorTransport()
        review_http = runner.ScriptedReviewerTransport()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            plan = runner.development_plan(self.cases)
            generator = adapters.DeepSeekParaphraseGeneratorClient(
                root / "v23_generation_ledger.json",
                authorization=adapters.AUTHORIZATION,
                max_calls=8,
                run_cap=Decimal(plan["generator"]["run_cap_cny"]),
                credential_loader=lambda: SYNTHETIC_KEY,
                transport=generation_http,
                budget_reader=lambda _root: {"remaining_cny": "100"},
            )
            reviewer = adapters.DeepSeekSemanticFidelityReviewerClient(
                root / "v23_reviewer_ledger.json",
                authorization=adapters.AUTHORIZATION,
                max_calls=8,
                run_cap=Decimal(plan["reviewer"]["run_cap_cny"]),
                credential_loader=lambda: SYNTHETIC_KEY,
                transport=review_http,
                budget_reader=lambda _root: {"remaining_cny": "100"},
            )
            with patch.object(
                socket,
                "socket",
                side_effect=AssertionError("v23 离线运输不得创建套接字"),
            ):
                rows = [
                    flash_execution.execute_flash_case(case, generator, reviewer)
                    for case in self.cases
                ]
            self.assertEqual(len(rows), 8)
            self.assertTrue(all(row["accepted"] for row in rows))
            self.assertTrue(all(row["v38_validated"] for row in rows))
            self.assertTrue(
                all(row["same_model_two_call_review"] is True for row in rows)
            )
            self.assertTrue(
                all(row["review_model_independence"] is False for row in rows)
            )
            self.assertEqual(generation_http.posts, 8)
            self.assertEqual(review_http.posts, 8)
            self.assertEqual(generator.external_model_calls, 8)
            self.assertEqual(reviewer.external_model_calls, 8)
            self.assertEqual(
                sum(row["external_model_calls"] for row in rows),
                16,
            )
            self.assertEqual(
                generator.ledger.summary()["pending_requests"],
                0,
            )
            self.assertEqual(
                reviewer.ledger.summary()["pending_requests"],
                0,
            )

    def test_flash_execution_rejects_a_shared_port_identity(self):
        generation_http = generator_transport()
        review_http = reviewer_transport()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            generator = adapters.DeepSeekParaphraseGeneratorClient(
                root / "v23_generation_ledger.json",
                authorization=adapters.AUTHORIZATION,
                max_calls=1,
                run_cap=Decimal("8.00"),
                credential_loader=lambda: SYNTHETIC_KEY,
                transport=generation_http,
                budget_reader=lambda _root: {"remaining_cny": "100"},
            )
            reviewer = adapters.DeepSeekSemanticFidelityReviewerClient(
                root / "v23_reviewer_ledger.json",
                authorization=adapters.AUTHORIZATION,
                max_calls=1,
                run_cap=Decimal("8.00"),
                credential_loader=lambda: SYNTHETIC_KEY,
                transport=review_http,
                budget_reader=lambda _root: {"remaining_cny": "100"},
            )
            reviewer.reviewer_id = generator.provider_id
            with self.assertRaises(contract.FidelityError) as caught:
                flash_execution.execute_flash_case(
                    self.first,
                    generator,
                    reviewer,
                )
            self.assertEqual(
                caught.exception.code,
                "FIDELITY_PORTS_NOT_DISTINCT",
            )
            self.assertEqual(generation_http.posts, 0)
            self.assertEqual(review_http.posts, 0)

    def test_offline_runner_reports_scripted_transport_not_real_network(self):
        with patch.object(
            socket,
            "socket",
            side_effect=AssertionError("v23 run_offline 不得创建套接字"),
        ):
            report = runner.run_offline(self.cases)
        self.assertEqual(report["status"], "completed")
        self.assertEqual(report["accepted"], 8)
        self.assertEqual(report["rejected"], 0)
        self.assertEqual(report["real_network_calls"], 0)
        self.assertEqual(report["scripted_generation_transport_posts"], 8)
        self.assertEqual(report["scripted_reviewer_transport_posts"], 8)
        self.assertEqual(report["scripted_external_model_calls_reported"], 16)
        self.assertTrue(
            report["automatic_scripted_acceptance_is_not_semantic_quality"]
        )
        self.assertTrue(
            report["scripted_reviewer_is_not_an_nlu_or_real_model"]
        )
        self.assertTrue(report["same_flash_model_two_call_review"])
        self.assertFalse(report["review_model_independence"])
        serialized = json.dumps(report, ensure_ascii=False, sort_keys=True)
        self.assertNotIn(SYNTHETIC_KEY, serialized)
        self.assertNotIn("Authorization", serialized)
        hidden = self.first["decision"]["public_intent"]
        self.assertNotIn(hidden, serialized)
        reference = offline_fixture_ports.FIXTURE_PARAPHRASES["MF-V22F01"]
        self.assertNotIn(reference, serialized)

    def test_freeze_is_exclusive_tamper_evident_and_binds_v22(self):
        record = runner.create_freeze()
        runner.verify_freeze(record)
        self.assertEqual(record["real_model_calls_executed"], 0)
        self.assertFalse(record["real_profile_or_key_access"])
        self.assertTrue(record["live_requires_separate_authorization"])
        self.assertEqual(
            record["upstream_v22_freeze_sha256"],
            "3e92140ef145e36b8aff1475e7c63af868e8ae9d4839b7b9c38cc1db3fcd2e28",
        )
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "freeze.json"
            runner.write_new(path, record)
            with self.assertRaises(FileExistsError):
                runner.write_new(path, record)
        tampered = deepcopy(record)
        tampered["cases"][0]["decision"]["public_intent"] += "篡改"
        with self.assertRaises(runner.DevelopmentError) as caught:
            runner.verify_freeze(tampered)
        self.assertEqual(caught.exception.code, "FREEZE_TAMPERED")
        drifted = deepcopy(record)
        drifted["plan"]["reviewer"]["model_id"] = "wrong-model"
        body = {
            key: value
            for key, value in drifted.items()
            if key != "freeze_sha256"
        }
        drifted["freeze_sha256"] = contract.canonical_sha256(body)
        with self.assertRaises(runner.DevelopmentError) as caught:
            runner.verify_freeze(drifted)
        self.assertEqual(caught.exception.code, "FREEZE_DRIFT")

    def test_live_gates_precede_freeze_key_budget_and_output(self):
        missing = Path(tempfile.gettempdir()) / "v23-missing-freeze.json"
        with self.assertRaises(runner.DevelopmentError) as caught:
            runner.execute_live(
                Path(tempfile.gettempdir()) / "v23-should-not-exist.json",
                authorization=None,
                credential_loader=lambda: self.fail("不得读取 Key"),
                budget_reader=lambda _root: self.fail("不得读取预算"),
                freeze_path=missing,
            )
        self.assertEqual(caught.exception.code, "AUTHORIZATION_REQUIRED")
        with self.assertRaises(runner.DevelopmentError) as caught:
            runner.execute_live(
                Path(tempfile.gettempdir()) / "v23-should-not-exist.json",
                authorization=adapters.AUTHORIZATION,
                freeze_path=missing,
            )
        self.assertEqual(caught.exception.code, "CREDENTIAL_SOURCE_REQUIRED")

    def test_execute_live_fake_transports_report_all_cases_without_leak(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            freeze = root / "freeze.json"
            output = root / "report.json"
            generation_ledger = root / "v23_generation_ledger.json"
            reviewer_ledger = root / "v23_reviewer_ledger.json"
            runner.write_new(freeze, runner.create_freeze())
            generation_http = generator_transport()
            review_http = reviewer_transport()
            loads = 0

            def load_key():
                nonlocal loads
                loads += 1
                return SYNTHETIC_KEY

            report = runner.execute_live(
                output,
                authorization=adapters.AUTHORIZATION,
                credential_loader=load_key,
                generator_transport=generation_http,
                reviewer_transport=review_http,
                budget_reader=lambda _root: {"remaining_cny": "100"},
                generation_ledger_path=generation_ledger,
                reviewer_ledger_path=reviewer_ledger,
                freeze_path=freeze,
            )
            self.assertEqual(report["status"], "completed")
            self.assertEqual(report["accepted"], 8)
            self.assertEqual(report["total"], 8)
            self.assertEqual(report["external_model_calls_reported"], 16)
            self.assertTrue(report["same_flash_model_two_call_review"])
            self.assertFalse(report["review_model_independence"])
            self.assertEqual(generation_http.posts, 8)
            self.assertEqual(review_http.posts, 8)
            self.assertEqual(loads, 2)
            self.assertEqual(
                report["credential_sources"],
                {
                    "generator": "injected_loader",
                    "reviewer": "injected_loader",
                },
            )
            persisted = output.read_text(encoding="utf-8")
            self.assertNotIn(SYNTHETIC_KEY, persisted)
            self.assertNotIn("Authorization", persisted)
            self.assertNotIn(
                self.first["decision"]["public_intent"],
                persisted,
            )
            reference = offline_fixture_ports.FIXTURE_PARAPHRASES["MF-V22F01"]
            self.assertNotIn(reference, persisted)
            with self.assertRaises(FileExistsError):
                runner.execute_live(
                    output,
                    authorization=adapters.AUTHORIZATION,
                    credential_loader=load_key,
                    generator_transport=generation_http,
                    reviewer_transport=review_http,
                    budget_reader=lambda _root: {"remaining_cny": "100"},
                    generation_ledger_path=generation_ledger,
                    reviewer_ledger_path=reviewer_ledger,
                    freeze_path=freeze,
                )
            self.assertEqual(loads, 2)

    def test_live_runner_stops_after_uncertain_transport_without_retry(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            freeze = root / "freeze.json"
            runner.write_new(freeze, runner.create_freeze())
            failed_generation = generator_transport(raises=True)
            review_http = reviewer_transport()
            report = runner.execute_live(
                root / "report.json",
                authorization=adapters.AUTHORIZATION,
                credential_loader=lambda: SYNTHETIC_KEY,
                generator_transport=failed_generation,
                reviewer_transport=review_http,
                budget_reader=lambda _root: {"remaining_cny": "100"},
                generation_ledger_path=root / "v23_generation_ledger.json",
                reviewer_ledger_path=root / "v23_reviewer_ledger.json",
                freeze_path=freeze,
            )
            self.assertEqual(report["status"], "stopped")
            self.assertEqual(report["fatal_code"], "TRANSPORT_UNCERTAIN")
            self.assertEqual(report["processed"], 1)
            self.assertEqual(failed_generation.posts, 1)
            self.assertEqual(review_http.posts, 0)
            self.assertEqual(report["generator_transport_attempts"], 1)
            self.assertEqual(report["reviewer_transport_attempts"], 0)
            self.assertEqual(
                report["generator_ledger"]["status"],
                "pending_reconciliation",
            )
            self.assertEqual(
                report["reviewer_ledger"]["status"],
                "not_created",
            )


if __name__ == "__main__":
    unittest.main()
