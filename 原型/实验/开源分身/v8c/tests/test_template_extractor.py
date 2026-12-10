from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
import sys
import tempfile
import unittest


V8C = Path(__file__).resolve().parents[1]
V8 = V8C.parent / "v8"
V8B = V8C.parent / "v8b"
PROTOTYPE = V8C.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V8))
sys.path.insert(0, str(V8B))
sys.path.insert(0, str(V8C))

from deepseek_client import ClientError, MODEL
from deepseek_template_extractor import (
    DeepSeekTemplateExtractionClient,
    TEMPLATE_SYSTEM_PROMPT,
)


def response(results: object) -> bytes:
    return json.dumps(
        {
            "model": MODEL,
            "system_fingerprint": "fictional",
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {"template_results": results},
                            ensure_ascii=False,
                        )
                    },
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": 240,
                "completion_tokens": 120,
            },
        },
        ensure_ascii=False,
    ).encode("utf-8")


def fact(
    *,
    kind: str,
    predicate: str,
    subject: str = "roommate",
    object_label: str = "printer",
    source_span: str,
    status: str | None = None,
    unit: str = "",
) -> dict:
    return {
        "kind": kind,
        "subject": subject,
        "predicate": predicate,
        "object": object_label,
        "polarity": True,
        "status": status or ("prospective" if kind == "event" else "current"),
        "weekday": None,
        "clock_minutes": None,
        "quantity": None,
        "unit": unit,
        "source_span": source_span,
    }


class MockTransport:
    def __init__(self, result: object):
        self.result = result
        self.calls = []

    def post(self, url, body, headers, timeout):
        self.calls.append((url, body, headers, timeout))
        if isinstance(self.result, BaseException):
            raise self.result
        return self.result


class SequencedTransport:
    def __init__(self, results: list[object]):
        self.results = list(results)
        self.calls = []

    def post(self, url, body, headers, timeout):
        self.calls.append((url, body, headers, timeout))
        result = self.results.pop(0)
        if isinstance(result, BaseException):
            raise result
        return result


class TemplateExtractorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.ledger = Path(self.temp.name) / "ledger.json"
        self.question = "室友拿着自己的A4纸，准备用打印机，你有何建议？"
        self.templates = (
            {
                "kind": "event",
                "subject": "roommate",
                "predicate": "print",
                "object": "printer",
                "unit": "",
                "extract_from_scene": ["polarity", "status", "source_span"],
            },
            {
                "kind": "supply",
                "subject": "roommate",
                "predicate": "has_paper",
                "object": "printer",
                "unit": "",
                "extract_from_scene": ["polarity", "status", "source_span"],
            },
        )

    def client(self, transport):
        return DeepSeekTemplateExtractionClient(
            "fictional-secret",
            self.ledger,
            transport=transport,
            live_enabled=True,
        )

    def valid_results(self):
        return [
            {
                "template_index": 0,
                "observed": True,
                "facts": [
                    fact(
                        kind="event",
                        predicate="print",
                        source_span="准备用打印机",
                    )
                ],
            },
            {
                "template_index": 1,
                "observed": True,
                "facts": [
                    fact(
                        kind="supply",
                        predicate="has_paper",
                        source_span="室友拿着自己的A4纸",
                    )
                ],
            },
        ]

    def test_every_template_gets_an_independent_result(self):
        transport = MockTransport(response(self.valid_results()))
        client = self.client(transport)
        facts = client.extract(self.question, templates=self.templates)
        self.assertEqual(len(facts), 2)
        request = json.loads(transport.calls[0][1])
        system = request["messages"][0]["content"]
        payload = json.loads(request["messages"][1]["content"])
        self.assertEqual(system, TEMPLATE_SYSTEM_PROMPT)
        self.assertEqual(payload["condition_templates"], list(self.templates))
        self.assertIn("exactly one template_results object", system)
        self.assertIn("intention, request, plan, or scheduled future action", system)
        self.assertEqual(
            client.last_metadata["candidate_diagnostic"]["template_coverage"],
            {
                "expected": 2,
                "returned": 2,
                "observed": 2,
                "not_observed": 0,
            },
        )
        state = json.loads(self.ledger.read_text(encoding="utf-8"))
        self.assertGreater(Decimal(state["spent_cny"]), Decimal(0))
        self.assertNotIn(
            "fictional-secret",
            self.ledger.read_text(encoding="utf-8"),
        )

    def test_missing_template_result_is_invalid_and_charged(self):
        transport = MockTransport(response(self.valid_results()[:1]))
        client = self.client(transport)
        with self.assertRaises(ClientError):
            client.extract(self.question, templates=self.templates)
        self.assertEqual(
            client.last_metadata["failure_code"],
            "CANDIDATE_STRUCTURE_INVALID",
        )
        self.assertEqual(
            client.last_metadata["candidate_diagnostic"][
                "template_result_count"
            ],
            1,
        )

    def test_observed_with_empty_facts_is_invalid(self):
        results = self.valid_results()
        results[1]["facts"] = []
        client = self.client(MockTransport(response(results)))
        with self.assertRaises(ClientError):
            client.extract(self.question, templates=self.templates)
        self.assertEqual(
            client.last_metadata["candidate_diagnostic"]["invalid_result_position"],
            1,
        )

    def test_unobserved_template_must_stay_empty(self):
        results = self.valid_results()
        results[1] = {
            "template_index": 1,
            "observed": False,
            "facts": [],
        }
        client = self.client(MockTransport(response(results)))
        facts = client.extract(
            self.question,
            templates=self.templates,
        )
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0].predicate, "print")
        self.assertEqual(len(client.transport.calls), 2)

    def test_result_metadata_is_ignored_without_weakening_fact_validation(self):
        results = self.valid_results()
        results[0]["audit_note"] = "candidate rechecked against the scene"
        client = self.client(MockTransport(response(results)))
        facts = client.extract(
            self.question,
            templates=self.templates,
        )
        self.assertEqual(len(facts), 2)
        self.assertEqual(
            client.last_metadata["candidate_diagnostic"][
                "template_coverage"
            ]["observed"],
            2,
        )

    def test_unobserved_result_may_omit_empty_facts_array(self):
        results = self.valid_results()
        results[1] = {
            "template_index": 1,
            "observed": False,
        }
        client = self.client(MockTransport(response(results)))
        facts = client.extract(
            self.question,
            templates=self.templates,
        )
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0].predicate, "print")

    def test_invalid_result_diagnostic_records_schema_shape(self):
        results = self.valid_results()
        results[0] = {
            "observed": True,
            "facts": results[0]["facts"],
        }
        client = self.client(MockTransport(response(results)))
        with self.assertRaises(ClientError):
            client.extract(self.question, templates=self.templates)
        diagnostic = client.last_metadata["candidate_diagnostic"]
        self.assertEqual(diagnostic["invalid_result_position"], 0)
        self.assertEqual(
            diagnostic["missing_required_fields"],
            ["template_index"],
        )
        self.assertEqual(
            diagnostic["result_field_names"],
            ["facts", "observed"],
        )

    def test_explicit_conflicting_object_is_preserved_for_safe_rejection(self):
        question = "空调开着送风模式，室友想开窗，你会怎么办？"
        templates = (
            {
                "kind": "hvac",
                "subject": "dorm",
                "predicate": "air_conditioner",
                "object": "cooling",
                "unit": "",
                "extract_from_scene": ["polarity", "status", "source_span"],
            },
        )
        results = [
            {
                "template_index": 0,
                "observed": True,
                "facts": [
                    fact(
                        kind="hvac",
                        predicate="air_conditioner",
                        subject="dorm",
                        object_label="fan",
                        source_span="空调开着送风模式",
                    )
                ],
            }
        ]
        facts = self.client(MockTransport(response(results))).extract(
            question,
            templates=templates,
        )
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0].object, "fan")

    def test_empty_template_unit_accepts_and_normalizes_model_unit(self):
        template = (
            {
                "kind": "supply",
                "subject": "roommate",
                "predicate": "has_paper",
                "object": "printer",
                "unit": "",
                "extract_from_scene": ["polarity", "status", "source_span"],
            },
        )
        results = [
            {
                "template_index": 0,
                "observed": True,
                "facts": [
                    fact(
                        kind="supply",
                        predicate="has_paper",
                        source_span="室友拿着一包A4纸",
                        unit="pack",
                    )
                ],
            }
        ]
        transport = MockTransport(response(results))
        facts = self.client(transport).extract(
            "室友拿着一包A4纸，想用打印机，你会借吗？",
            templates=template,
        )
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0].unit, "")

    def test_candidate_audit_corrects_template_echo_to_actual_scene_object(self):
        question = "早上六点半，你在宿舍浴室冲澡，需要套用洗漱习惯吗？"
        template = (
            {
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
            },
        )
        primary = response(
            [
                {
                    "template_index": 0,
                    "observed": True,
                    "facts": [
                        fact(
                            kind="event",
                            predicate="wash_up",
                            subject="user",
                            object_label="bathroom",
                            source_span="早上六点半，你在宿舍浴室冲澡",
                            status="current",
                        )
                    ],
                }
            ]
        )
        audited = response(
            [
                {
                    "template_index": 0,
                    "observed": True,
                    "facts": [
                        fact(
                            kind="event",
                            predicate="wash_up",
                            subject="user",
                            object_label="shower",
                            source_span="早上六点半，你在宿舍浴室冲澡",
                            status="current",
                        )
                    ],
                }
            ]
        )
        transport = SequencedTransport([primary, audited])
        client = self.client(transport)
        facts = client.extract(question, templates=template)
        self.assertEqual(len(transport.calls), 2)
        self.assertEqual(facts[0].object, "shower")
        audit_payload = json.loads(
            json.loads(transport.calls[1][1])["messages"][1]["content"]
        )
        self.assertEqual(
            audit_payload["candidate_facts"][0]["object"],
            "bathroom",
        )
        self.assertEqual(
            client.last_metadata["candidate_diagnostic"][
                "audit_replaced_template_cores"
            ],
            1,
        )

    def test_candidate_audit_fills_relation_missed_in_primary_pass(self):
        primary_results = self.valid_results()
        primary_results[1] = {
            "template_index": 1,
            "observed": False,
            "facts": [],
        }
        transport = SequencedTransport(
            [
                response(primary_results),
                response(self.valid_results()),
            ]
        )
        facts = self.client(transport).extract(
            self.question,
            templates=self.templates,
        )
        self.assertEqual(len(transport.calls), 2)
        self.assertEqual(
            {(item.kind, item.predicate) for item in facts},
            {("event", "print"), ("supply", "has_paper")},
        )

    def test_invalid_candidate_audit_fails_closed_after_primary_is_retained(self):
        transport = SequencedTransport(
            [
                response(self.valid_results()),
                response(self.valid_results()[:1]),
            ]
        )
        client = self.client(transport)
        with self.assertRaises(ClientError):
            client.extract(self.question, templates=self.templates)
        self.assertEqual(len(transport.calls), 2)
        self.assertEqual(client.last_metadata["api_request_count"], 2)
        self.assertEqual(
            client.last_metadata["candidate_diagnostic"]["audit_requests"],
            1,
        )
        self.assertEqual(
            client.last_metadata["failure_code"],
            "CANDIDATE_STRUCTURE_INVALID",
        )

    def test_negated_status_is_canonicalized_to_polarity_only(self):
        template = (
            {
                "kind": "supply",
                "subject": "roommate",
                "predicate": "has_paper",
                "object": "printer",
                "unit": "",
                "extract_from_scene": ["polarity", "status", "source_span"],
            },
        )
        results = [
            {
                "template_index": 0,
                "observed": True,
                "facts": [
                    {
                        **fact(
                            kind="supply",
                            predicate="has_paper",
                            source_span="他自己没带纸",
                        ),
                        "polarity": False,
                        "status": "negated",
                    }
                ],
            }
        ]
        facts = self.client(MockTransport(response(results))).extract(
            "室友自己没带纸，想借打印机，你会借吗？",
            templates=template,
        )
        self.assertFalse(facts[0].polarity)
        self.assertEqual(facts[0].status, "current")

    def test_completed_non_event_state_is_canonicalized_to_current(self):
        template = (
            {
                "kind": "supply",
                "subject": "roommate",
                "predicate": "has_paper",
                "object": "printer",
                "unit": "",
                "extract_from_scene": ["polarity", "status", "source_span"],
            },
        )
        results = [
            {
                "template_index": 0,
                "observed": True,
                "facts": [
                    fact(
                        kind="supply",
                        predicate="has_paper",
                        source_span="已经把自己的纸张放进打印机纸盒",
                        status="completed",
                    )
                ],
            }
        ]
        facts = self.client(MockTransport(response(results))).extract(
            "室友已经把自己的纸张放进打印机纸盒，随后问能不能打印。",
            templates=template,
        )
        self.assertTrue(facts[0].polarity)
        self.assertEqual(facts[0].status, "current")


if __name__ == "__main__":
    unittest.main()
