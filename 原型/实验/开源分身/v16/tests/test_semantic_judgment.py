from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import unittest


V16 = Path(__file__).resolve().parents[1]
OPEN_AGENT = V16.parent
PROTOTYPE = V16.parents[2]
for path in (PROTOTYPE, OPEN_AGENT / "v8", OPEN_AGENT / "v9", V16):
    sys.path.insert(0, str(path))

from deepseek_client import MODEL, ClientError
from evidence_models import EvidenceSpan
from models import (
    VERIFIER_ACCEPTED,
    VERIFIER_REJECTED,
    VERIFIER_UNAVAILABLE,
    ClaimEvidencePair,
)
from semantic_judgment import (
    CandidateStructureError,
    DeepSeekFieldJudgeClient,
    PrecomputedFieldSemanticVerifier,
    SemanticFieldJudgment,
    SemanticJudgeRow,
    parse_judgments,
    semantic_pair_id,
)
from structured_models import ScenarioFact


SOURCE = "22:10，书桌灯亮着，主灯关着。"


def _fact(
    *,
    subject: str = "desk",
    predicate: str = "desk_lamp",
    object_label: str = "on",
) -> ScenarioFact:
    return ScenarioFact.from_mapping(
        {
            "kind": "lighting",
            "subject": subject,
            "predicate": predicate,
            "object": object_label,
            "polarity": True,
            "status": "current",
            "weekday": None,
            "clock_minutes": 1330,
            "quantity": None,
            "unit": "",
            "source_span": "22:10，书桌灯亮着",
        }
    )


def _rows() -> tuple[SemanticJudgeRow, ...]:
    return (
        SemanticJudgeRow("row-gold", SOURCE, _fact()),
        SemanticJudgeRow(
            "row-wrong-object",
            SOURCE,
            _fact(object_label="off"),
        ),
    )


def _response(content: str, *, completion_tokens: int = 120) -> bytes:
    return json.dumps(
        {
            "model": MODEL,
            "usage": {
                "prompt_tokens": 100,
                "completion_tokens": completion_tokens,
            },
            "system_fingerprint": "offline-test-fingerprint",
            "choices": [
                {
                    "message": {"content": content},
                    "finish_reason": "stop",
                }
            ],
        },
        ensure_ascii=False,
    ).encode("utf-8")


def _judgment_content() -> str:
    return json.dumps(
        {
            "judgments": [
                {
                    "id": "row-gold",
                    "verdict": "support",
                    "mismatched_fields": [],
                    "support_quote": "书桌灯亮着",
                    "reason": "主体、对象、极性和时刻一致",
                },
                {
                    "id": "row-wrong-object",
                    "verdict": "contradict",
                    "mismatched_fields": ["object", "polarity"],
                    "support_quote": "",
                    "reason": "来源表明灯亮，不支持 off",
                },
            ]
        },
        ensure_ascii=False,
    )


class _Transport:
    def __init__(self, raw: bytes):
        self.raw = raw
        self.calls = []

    def post(self, url, body, headers, timeout):
        self.calls.append((url, body, dict(headers), timeout))
        return self.raw


class SemanticParsingTests(unittest.TestCase):
    def test_request_is_one_strict_data_only_batch(self):
        body = DeepSeekFieldJudgeClient.build_request(_rows())
        request = json.loads(body)
        self.assertEqual(request["model"], MODEL)
        self.assertEqual(request["response_format"], {"type": "json_object"})
        self.assertEqual(request["temperature"], 0.0)
        user = json.loads(request["messages"][1]["content"])
        self.assertEqual(len(user["rows"]), 2)
        self.assertIn("数据", request["messages"][0]["content"])

    def test_parser_requires_exact_row_set_and_verbatim_support_quote(self):
        parsed = parse_judgments(_judgment_content(), _rows())
        self.assertEqual([row.row_id for row in parsed], ["row-gold", "row-wrong-object"])
        self.assertTrue(parsed[0].supported)
        self.assertEqual(parsed[1].mismatched_fields, ("object", "polarity"))

        missing = json.loads(_judgment_content())
        missing["judgments"].pop()
        with self.assertRaises(CandidateStructureError):
            parse_judgments(json.dumps(missing), _rows())

        bad_quote = json.loads(_judgment_content())
        bad_quote["judgments"][0]["support_quote"] = "不存在的来源"
        with self.assertRaises(CandidateStructureError):
            parse_judgments(json.dumps(bad_quote), _rows())

    def test_support_requires_a_quote_and_contradiction_requires_a_field(self):
        content = json.loads(_judgment_content())
        content["judgments"][0]["support_quote"] = ""
        with self.assertRaises(CandidateStructureError):
            parse_judgments(json.dumps(content), _rows())

        content = json.loads(_judgment_content())
        content["judgments"][1]["mismatched_fields"] = []
        with self.assertRaises(CandidateStructureError):
            parse_judgments(json.dumps(content), _rows())


class SemanticClientTests(unittest.TestCase):
    def test_live_client_sends_one_request_and_records_valid_candidate(self):
        with tempfile.TemporaryDirectory() as directory:
            transport = _Transport(_response(_judgment_content()))
            client = DeepSeekFieldJudgeClient(
                api_key="fictional-offline-test-key",
                ledger_path=Path(directory) / "ledger.json",
                transport=transport,
                live_enabled=True,
            )
            judgments = client.judge(_rows())

        self.assertEqual(len(transport.calls), 1)
        self.assertEqual(len(judgments), 2)
        self.assertEqual(client.last_metadata["request_state"], "settled")
        self.assertEqual(client.last_metadata["candidate_status"], "valid")
        self.assertNotIn(
            "fictional-offline-test-key",
            json.dumps(client.last_metadata, ensure_ascii=False),
        )

    def test_dry_run_does_not_call_transport_or_read_ledger(self):
        with tempfile.TemporaryDirectory() as directory:
            transport = _Transport(_response(_judgment_content()))
            ledger_path = Path(directory) / "ledger.json"
            client = DeepSeekFieldJudgeClient(
                api_key="fictional-offline-test-key",
                ledger_path=ledger_path,
                transport=transport,
            )
            with self.assertRaises(ClientError):
                client.judge(_rows())
            self.assertEqual(transport.calls, [])
            self.assertFalse(ledger_path.exists())

    def test_invalid_candidate_is_marked_invalid_and_fails_closed(self):
        content = json.loads(_judgment_content())
        content["judgments"] = content["judgments"][:1]
        with tempfile.TemporaryDirectory() as directory:
            client = DeepSeekFieldJudgeClient(
                api_key="fictional-offline-test-key",
                ledger_path=Path(directory) / "ledger.json",
                transport=_Transport(_response(json.dumps(content))),
                live_enabled=True,
            )
            with self.assertRaises(CandidateStructureError):
                client.judge(_rows())
            self.assertEqual(client.last_metadata["candidate_status"], "invalid")


class PrecomputedVerifierTests(unittest.TestCase):
    def _pair(self) -> ClaimEvidencePair:
        fact = _fact()
        span = EvidenceSpan.from_quote(SOURCE, fact.source_span, "condition")
        return ClaimEvidencePair(
            profile_claim_id="V16-P001",
            evidence_id="V16-P001",
            claim_text="22:00 后可以使用书桌灯。",
            scenario_fact=fact,
            evidence=(span,),
        )

    def test_validated_batch_can_only_accept_reject_or_remain_unavailable(self):
        pair = self._pair()
        pair_id = semantic_pair_id(pair)
        accepted = PrecomputedFieldSemanticVerifier(
            {
                pair_id: SemanticFieldJudgment(
                    pair_id,
                    "support",
                    (),
                    "书桌灯亮着",
                    "全部字段一致",
                )
            }
        ).verify(pair)
        self.assertEqual(accepted.status, VERIFIER_ACCEPTED)

        rejected = PrecomputedFieldSemanticVerifier(
            {
                pair_id: SemanticFieldJudgment(
                    pair_id,
                    "contradict",
                    ("object",),
                    "",
                    "对象不一致",
                )
            }
        ).verify(pair)
        self.assertEqual(rejected.status, VERIFIER_REJECTED)

        unavailable = PrecomputedFieldSemanticVerifier({}).verify(pair)
        self.assertEqual(unavailable.status, VERIFIER_UNAVAILABLE)

    def test_pair_id_changes_when_any_fact_field_changes(self):
        pair = self._pair()
        changed = replace(pair, scenario_fact=_fact(subject="roommate"))
        self.assertNotEqual(semantic_pair_id(pair), semantic_pair_id(changed))


if __name__ == "__main__":
    unittest.main()
