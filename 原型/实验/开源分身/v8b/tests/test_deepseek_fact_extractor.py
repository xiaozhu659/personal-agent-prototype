from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
import sys
import tempfile
import unittest


V8B = Path(__file__).resolve().parents[1]
PROTOTYPE = V8B.parents[2]
sys.path.insert(0, str(V8B))
sys.path.insert(0, str(PROTOTYPE))

from deepseek_client import ClientError, MODEL
from deepseek_fact_extractor import (
    DeepSeekFactExtractionClient,
    FACT_MAX_OUTPUT_TOKENS,
)


def response(
    *,
    facts: object | None = None,
    model: str = MODEL,
    usage: dict | None = None,
) -> bytes:
    facts = facts if facts is not None else [
        {
            "kind": "event",
            "subject": "user",
            "predicate": "wash_up",
            "object": "bathroom",
            "polarity": True,
            "status": "current",
            "weekday": None,
            "clock_minutes": 415,
            "quantity": None,
            "unit": "",
            "source_span": "清晨六点五十五，你在卫生间洗漱",
        }
    ]
    return json.dumps(
        {
            "model": model,
            "system_fingerprint": "fictional",
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {"facts": facts},
                            ensure_ascii=False,
                        )
                    },
                    "finish_reason": "stop",
                }
            ],
            "usage": usage or {
                "prompt_tokens": 180,
                "completion_tokens": 60,
            },
        },
        ensure_ascii=False,
    ).encode("utf-8")


class MockTransport:
    def __init__(self, result: object):
        self.result = result
        self.calls = []

    def post(self, url, body, headers, timeout):
        self.calls.append((url, body, headers, timeout))
        if isinstance(self.result, BaseException):
            raise self.result
        return self.result


class DeepSeekFactExtractorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.ledger_path = Path(self.temp.name) / "ledger.json"
        self.question = "清晨六点五十五，你在卫生间洗漱，室友还在睡，你会注意什么？"

    def client(self, transport, *, live: bool = True):
        return DeepSeekFactExtractionClient(
            "fictional-secret",
            self.ledger_path,
            transport=transport,
            live_enabled=live,
        )

    def test_dry_run_does_not_use_transport_or_ledger(self):
        transport = MockTransport(response())
        with self.assertRaises(ClientError) as raised:
            self.client(transport, live=False).extract(self.question)
        self.assertEqual(raised.exception.code, "DRY_RUN")
        self.assertEqual(transport.calls, [])
        self.assertFalse(self.ledger_path.exists())

    def test_valid_response_is_schema_checked_and_secret_is_not_logged(self):
        transport = MockTransport(response())
        client = self.client(transport)
        template = {
            "kind": "event",
            "subject": "user",
            "predicate": "wash_up",
            "object": "bathroom",
            "unit": "",
            "extract_from_scene": [
                "polarity",
                "status",
                "clock_minutes",
                "source_span",
            ],
        }
        facts = client.extract(self.question, templates=(template,))
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0].clock_minutes, 415)
        url, raw, headers, timeout = transport.calls[0]
        request = json.loads(raw)
        self.assertEqual(url, "https://api.deepseek.com/chat/completions")
        self.assertEqual(headers["Authorization"], "Bearer fictional-secret")
        self.assertEqual(timeout, 30)
        self.assertEqual(request["response_format"], {"type": "json_object"})
        self.assertEqual(request["thinking"], {"type": "disabled"})
        self.assertEqual(request["max_tokens"], FACT_MAX_OUTPUT_TOKENS)
        self.assertEqual(request["max_tokens"], 512)
        self.assertEqual(request["temperature"], 0.0)
        payload = json.loads(request["messages"][1]["content"])
        self.assertEqual(payload["scene"], self.question)
        self.assertEqual(payload["condition_templates"], [template])
        ledger_text = self.ledger_path.read_text(encoding="utf-8")
        self.assertNotIn("fictional-secret", ledger_text)
        state = json.loads(ledger_text)
        self.assertEqual(state["calls"][0]["candidate_status"], "valid")
        self.assertGreater(Decimal(state["spent_cny"]), Decimal("0"))
        self.assertEqual(
            client.last_metadata["candidate_diagnostic"]["json_contract"],
            "valid",
        )

    def test_condition_templates_drive_labels_and_filter_unrelated_facts(self):
        template = {
            "kind": "event",
            "subject": "user",
            "predicate": "wash_up",
            "object": "bathroom",
            "unit": "",
            "extract_from_scene": [
                "polarity",
                "status",
                "clock_minutes",
                "source_span",
            ],
        }
        transport = MockTransport(response())
        client = self.client(transport)
        facts = client.extract(self.question, templates=(template,))
        self.assertEqual(len(facts), 1)
        request = json.loads(transport.calls[0][1])
        payload = json.loads(request["messages"][1]["content"])
        self.assertEqual(payload["condition_templates"], [template])

        mismatched = dict(template, predicate="different_event")
        client = self.client(MockTransport(response()))
        self.assertEqual(
            client.extract(self.question, templates=(mismatched,)),
            (),
        )

    def test_request_prompt_contains_canonical_field_contract(self):
        request = json.loads(
            DeepSeekFactExtractionClient.build_request(
                self.question,
                templates=(
                    {
                        "kind": "event",
                        "subject": "user",
                        "predicate": "wash_up",
                        "object": "bathroom",
                        "unit": "",
                        "extract_from_scene": ["clock_minutes", "source_span"],
                    },
                ),
            )
        )
        system = request["messages"][0]["content"]
        self.assertIn("Monday=0", system)
        self.assertIn("20% is 0.2", system)
        self.assertIn("absence of a statement is not a false fact", system)

    def test_invalid_fact_shape_is_charged_and_marked_invalid(self):
        transport = MockTransport(response(facts=[{"kind": "event"}]))
        client = self.client(transport)
        with self.assertRaises(ClientError) as raised:
            client.extract(self.question)
        self.assertEqual(
            raised.exception.code,
            "CANDIDATE_STRUCTURE_INVALID",
        )
        state = json.loads(self.ledger_path.read_text(encoding="utf-8"))
        self.assertEqual(state["calls"][0]["candidate_status"], "invalid")
        self.assertGreater(Decimal(state["spent_cny"]), Decimal("0"))
        diagnostic = client.last_metadata["candidate_diagnostic"]
        self.assertEqual(diagnostic["json_parse"], "valid")
        self.assertEqual(diagnostic["facts_count"], 1)
        self.assertIn("subject", diagnostic["fact_shapes"][0]["missing_fields"])
        self.assertNotIn("event", json.dumps(diagnostic))

    def test_wrong_field_type_is_reported_without_recording_values(self):
        fact = {
            "kind": "event",
            "subject": "user",
            "predicate": "wash_up",
            "object": "bathroom",
            "polarity": True,
            "status": "current",
            "weekday": None,
            "clock_minutes": "415",
            "quantity": None,
            "unit": "",
            "source_span": "清晨六点五十五，你在卫生间洗漱",
        }
        transport = MockTransport(response(facts=[fact]))
        client = self.client(transport)
        with self.assertRaises(ClientError):
            client.extract(self.question)
        diagnostic = client.last_metadata["candidate_diagnostic"]
        constraints = diagnostic["fact_shapes"][0]["constraints"]
        self.assertFalse(constraints["clock_minutes_is_integer_or_null"])
        serialized = json.dumps(diagnostic, ensure_ascii=False)
        self.assertNotIn("415", serialized)
        self.assertNotIn("清晨六点五十五", serialized)

    def test_timeout_is_not_retried_and_locks_budget_state(self):
        transport = MockTransport(TimeoutError("fictional timeout"))
        client = self.client(transport)
        with self.assertRaises(ClientError) as raised:
            client.extract(self.question)
        self.assertEqual(raised.exception.code, "TRANSPORT_UNCERTAIN")
        with self.assertRaises(ClientError):
            client.extract(self.question)
        self.assertEqual(len(transport.calls), 1)
        state = json.loads(self.ledger_path.read_text(encoding="utf-8"))
        self.assertTrue(state["blocked"])
        self.assertEqual(
            state["calls"][0]["status"],
            "pending_reconciliation",
        )


if __name__ == "__main__":
    unittest.main()
