from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch


V9 = Path(__file__).resolve().parents[1]
V8 = V9.parent / "v8"
PROTOTYPE = V9.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V8))
sys.path.insert(0, str(V9))

from evidence_models import EvidenceSpan, GroundedFact
from evaluate import evaluate_dataset
from record_support import evaluate_record_support
from span_verifier import (
    LettuceDetectSpanVerifier,
    SpanVerifierSignal,
    require_no_unsupported_span,
)
from structured_models import AtomicMemoryRecord, ScenarioFact


def _record(
    record_id: str,
    claim: str,
    condition_spec: dict,
    *,
    scope_terms: list[str] | None = None,
    condition: str = "结构化条件",
) -> AtomicMemoryRecord:
    return AtomicMemoryRecord.from_mapping(
        {
            "id": record_id,
            "claim": claim,
            "scene": "大学同居室友｜学校分配宿舍，事先不能挑选室友",
            "category": "边界",
            "status": "用户确认",
            "condition": condition,
            "condition_spec": condition_spec,
            "scope_terms": scope_terms or [],
            "exclusive_scope": bool(scope_terms),
        }
    )


def _grounded(
    evidence_id: str,
    *,
    fact: ScenarioFact,
    scene: str,
    condition_quote: str,
    scope_quote: str | None = None,
    source_id: str = "scene",
) -> GroundedFact:
    evidence = [
        EvidenceSpan.from_quote(
            scene,
            condition_quote,
            "condition",
            source_id=source_id,
        )
    ]
    if scope_quote is not None:
        evidence.append(
            EvidenceSpan.from_quote(
                scene,
                scope_quote,
                "scope",
                source_id=source_id,
            )
        )
    return GroundedFact(
        evidence_id=evidence_id,
        fact=fact,
        evidence=tuple(evidence),
    )


class EvidenceRoleTests(unittest.TestCase):
    def test_condition_and_scope_can_be_supported_by_different_spans(self):
        scene = "雨点正砸在窗玻璃上，室友把折叠伞放在门边。"
        record = _record(
            "V8D-E01",
            "下雨时可临时借用雨伞。",
            {
                "all_of": [
                    {
                        "kind": "weather",
                        "subject": "outdoor",
                        "predicate": "raining",
                        "object": "weather",
                        "polarity": True,
                        "status": "current",
                    }
                ]
            },
            scope_terms=["雨伞", "伞"],
        )
        fact = ScenarioFact.from_mapping(
            {
                "kind": "weather",
                "subject": "outdoor",
                "predicate": "raining",
                "object": "weather",
                "polarity": True,
                "status": "current",
                "source_span": "雨点正砸在窗玻璃上",
            }
        )
        support = evaluate_record_support(
            record,
            (
                _grounded(
                    record.id,
                    fact=fact,
                    scene=scene,
                    condition_quote="雨点正砸在窗玻璃上",
                    scope_quote="折叠伞",
                ),
            ),
            sources={"scene": scene},
        )
        self.assertEqual(support.status, "SUPPORTED")
        self.assertEqual(support.scope_quotes, ("折叠伞",))
        self.assertEqual(support.condition_evaluation.status, "holds")

    def test_temperature_condition_and_fan_scope_are_independent(self):
        scene = "宿舍温度计显示31摄氏度，桌上风扇正开着。"
        record = _record(
            "V8D-E09",
            "高温时可以打开桌面风扇。",
            {
                "all_of": [
                    {
                        "kind": "weather",
                        "subject": "outdoor",
                        "predicate": "temperature",
                        "object": "air",
                        "polarity": True,
                        "status": "current",
                        "quantity_gte": 31,
                        "unit": "celsius",
                    }
                ]
            },
            scope_terms=["风扇"],
        )
        fact = ScenarioFact.from_mapping(
            {
                "kind": "weather",
                "subject": "outdoor",
                "predicate": "temperature",
                "object": "air",
                "polarity": True,
                "status": "current",
                "quantity": 31,
                "unit": "celsius",
                "source_span": "宿舍温度计显示31摄氏度",
            }
        )
        support = evaluate_record_support(
            record,
            (
                _grounded(
                    record.id,
                    fact=fact,
                    scene=scene,
                    condition_quote="宿舍温度计显示31摄氏度",
                    scope_quote="桌上风扇正开着",
                ),
            ),
            sources={"scene": scene},
        )
        self.assertEqual(support.status, "SUPPORTED")
        self.assertEqual(support.reason, "condition_and_scope_grounded")

    def test_specific_shower_scope_is_not_covered_by_broader_bathroom_span(self):
        scene = "室友正在淋浴间洗澡，洗手台旁边放着吹风机。"
        record = _record(
            "V8D-E10",
            "本人洗澡时临时借用吹风机需要先说明。",
            {
                "all_of": [
                    {
                        "kind": "event",
                        "subject": "roommate",
                        "predicate": "showering",
                        "object": "shower",
                        "polarity": True,
                        "status": "current",
                    }
                ]
            },
            scope_terms=["淋浴间", "淋浴"],
        )
        fact = ScenarioFact.from_mapping(
            {
                "kind": "event",
                "subject": "roommate",
                "predicate": "showering",
                "object": "bathroom",
                "polarity": True,
                "status": "current",
                "source_span": "室友正在淋浴间洗澡",
            }
        )
        support = evaluate_record_support(
            record,
            (
                _grounded(
                    record.id,
                    fact=fact,
                    scene=scene,
                    condition_quote="室友正在淋浴间洗澡",
                    scope_quote="洗手台旁边放着吹风机",
                ),
            ),
            sources={"scene": scene},
        )
        self.assertEqual(support.status, "INSUFFICIENT")
        self.assertEqual(
            support.reason,
            "scope_evidence_does_not_match_record",
        )

    def test_profile_quote_cannot_act_as_scene_condition(self):
        scene = "室友询问能不能借吹风机。"
        profile_text = "洗澡后可以借用吹风机。"
        record = _record(
            "V8D-E11",
            "洗澡后可以借用吹风机。",
            {
                "all_of": [
                    {
                        "kind": "event",
                        "subject": "user",
                        "predicate": "finished_shower",
                        "object": "shower",
                        "polarity": True,
                        "status": "completed",
                    }
                ]
            },
        )
        fact = ScenarioFact.from_mapping(
            {
                "kind": "event",
                "subject": "user",
                "predicate": "finished_shower",
                "object": "shower",
                "polarity": True,
                "status": "completed",
                "source_span": "洗澡后可以借用吹风机",
            }
        )
        support = evaluate_record_support(
            record,
            (
                _grounded(
                    record.id,
                    fact=fact,
                    scene=profile_text,
                    condition_quote="洗澡后可以借用吹风机",
                    source_id="profile",
                ),
            ),
            sources={"scene": scene, "profile": profile_text},
        )
        self.assertEqual(support.status, "INSUFFICIENT")
        self.assertEqual(support.reason, "evidence_validation_failed")
        self.assertEqual(
            support.evidence_issues[0].code,
            "decision_evidence_not_scene",
        )

    def test_prospective_visitor_event_keeps_future_status(self):
        scene = "姨父半小时后会来，目前还没到。"
        record = _record(
            "V8D-E06",
            "室友带人进入宿舍前，希望至少提前十五分钟告知。",
            {
                "all_of": [
                    {
                        "kind": "event",
                        "subject": "roommate",
                        "predicate": "bring_guest",
                        "object": "dorm",
                        "polarity": True,
                        "status": "prospective",
                    }
                ]
            },
            scope_terms=["访客", "姨父"],
        )
        fact = ScenarioFact.from_mapping(
            {
                "kind": "event",
                "subject": "roommate",
                "predicate": "bring_guest",
                "object": "dorm",
                "polarity": True,
                "status": "prospective",
                "source_span": "姨父半小时后会来，目前还没到",
            }
        )
        support = evaluate_record_support(
            record,
            (
                _grounded(
                    record.id,
                    fact=fact,
                    scene=scene,
                    condition_quote="姨父半小时后会来，目前还没到",
                    scope_quote="姨父",
                ),
            ),
            sources={"scene": scene},
        )
        self.assertEqual(support.status, "SUPPORTED")
        self.assertEqual(support.condition_evaluation.status, "holds")

    def test_unconditional_record_can_be_supported_by_scope_evidence(self):
        scene = "室友问你的移动电源能不能借半天。"
        record = _record(
            "V8D-E12",
            "充电宝可以借半天，但需要当天归还。",
            {"all_of": []},
            scope_terms=["充电宝", "移动电源"],
        )
        fact = ScenarioFact.from_mapping(
            {
                "kind": "object",
                "subject": "shared",
                "predicate": "power_bank",
                "object": "available",
                "polarity": True,
                "status": "current",
                "source_span": "移动电源",
            }
        )
        support = evaluate_record_support(
            record,
            (
                GroundedFact(
                    evidence_id=record.id,
                    fact=fact,
                    evidence=(
                        EvidenceSpan.from_quote(
                            scene,
                            "移动电源",
                            "scope",
                        ),
                    ),
                ),
            ),
            sources={"scene": scene},
        )
        self.assertEqual(support.status, "SUPPORTED")
        self.assertEqual(support.reason, "condition_and_scope_grounded")
        self.assertEqual(support.condition_evaluation.status, "holds")

    def test_hypothetical_question_text_cannot_prove_current_condition(self):
        scene = "如果明天下雨，能不能借你的伞？"
        span = EvidenceSpan.from_quote(
            scene,
            "如果明天下雨",
            "condition",
        )
        issues = span.validate({"scene": scene}, location="test")
        self.assertEqual(
            [issue.code for issue in issues],
            ["hypothetical_condition_evidence"],
        )


class EvidenceStructureTests(unittest.TestCase):
    def setUp(self):
        self.scene = "雨点正砸在窗玻璃上，室友把折叠伞放在门边。"
        self.fact = ScenarioFact.from_mapping(
            {
                "kind": "weather",
                "subject": "outdoor",
                "predicate": "raining",
                "object": "weather",
                "polarity": True,
                "status": "current",
                "source_span": "雨点正砸在窗玻璃上",
            }
        )

    def test_offset_or_quote_mismatch_fails_closed(self):
        record = _record(
            "V8D-E01",
            "下雨时可临时借用雨伞。",
            {
                "all_of": [
                    {
                        "kind": "weather",
                        "subject": "outdoor",
                        "predicate": "raining",
                        "object": "weather",
                        "polarity": True,
                        "status": "current",
                    }
                ]
            },
        )
        wrong_quote_text = "雨点正砸在玻璃"
        wrong_quote = GroundedFact(
            evidence_id=record.id,
            fact=ScenarioFact.from_mapping(
                {
                    "kind": "weather",
                    "subject": "outdoor",
                    "predicate": "raining",
                    "object": "weather",
                    "polarity": True,
                    "status": "current",
                    "source_span": wrong_quote_text,
                }
            ),
            evidence=(
                EvidenceSpan("scene", 0, 8, wrong_quote_text, "condition"),
            ),
        )
        support = evaluate_record_support(
            record,
            (wrong_quote,),
            sources={"scene": self.scene},
        )
        self.assertEqual(support.status, "INSUFFICIENT")
        self.assertEqual(
            support.evidence_issues[0].code,
            "evidence_quote_mismatch",
        )

        out_of_bounds = GroundedFact(
            evidence_id=record.id,
            fact=ScenarioFact.from_mapping(
                {
                    "kind": "weather",
                    "subject": "outdoor",
                    "predicate": "raining",
                    "object": "weather",
                    "polarity": True,
                    "status": "current",
                    "source_span": "窗",
                }
            ),
            evidence=(
                EvidenceSpan(
                    "scene",
                    len(self.scene),
                    len(self.scene) + 1,
                    "窗",
                    "condition",
                ),
            ),
        )
        support = evaluate_record_support(
            record,
            (out_of_bounds,),
            sources={"scene": self.scene},
        )
        self.assertEqual(support.status, "INSUFFICIENT")
        self.assertEqual(
            support.evidence_issues[0].code,
            "evidence_offsets_invalid",
        )

    def test_missing_condition_role_fails_closed(self):
        record = _record(
            "V8D-E01",
            "下雨时可临时借用雨伞。",
            {
                "all_of": [
                    {
                        "kind": "weather",
                        "subject": "outdoor",
                        "predicate": "raining",
                        "object": "weather",
                        "polarity": True,
                        "status": "current",
                    }
                ]
            },
        )
        only_scope = GroundedFact(
            evidence_id=record.id,
            fact=self.fact,
            evidence=(
                EvidenceSpan.from_quote(
                    self.scene,
                    "折叠伞",
                    "scope",
                ),
            ),
        )
        support = evaluate_record_support(
            record,
            (only_scope,),
            sources={"scene": self.scene},
        )
        self.assertEqual(support.status, "INSUFFICIENT")
        self.assertEqual(support.reason, "condition_evidence_missing")


@dataclass(frozen=True)
class _RawSpan:
    start: int
    end: int
    text: str
    score: float


@dataclass(frozen=True)
class _Detection:
    spans: tuple[_RawSpan, ...]


class _Detector:
    def __init__(self, spans=()):
        self.spans = spans
        self.requests = []

    def detect(self, request):
        self.requests.append(request)
        return _Detection(tuple(self.spans))


def _fake_lettucedetect_modules():
    package = types.ModuleType("lettucedetect")
    detectors = types.ModuleType("lettucedetect.detectors")
    type_module = types.ModuleType("lettucedetect.detectors.types")

    @dataclass(frozen=True)
    class Chunk:
        id: str
        text: str

    @dataclass(frozen=True)
    class SourcesInput:
        sources: list[Chunk]
        answer: str

    type_module.Chunk = Chunk
    type_module.SourcesInput = SourcesInput
    return {
        "lettucedetect": package,
        "lettucedetect.detectors": detectors,
        "lettucedetect.detectors.types": type_module,
    }


class SpanVerifierTests(unittest.TestCase):
    def test_missing_detector_is_unavailable_not_supported(self):
        signal = LettuceDetectSpanVerifier(None).verify(
            claim="可以借伞。",
            sources={"scene": "外面在下雨。"},
        )
        self.assertEqual(signal.status, "unavailable")
        self.assertEqual(
            require_no_unsupported_span("SUPPORTED", signal),
            ("INSUFFICIENT", "independent_verifier_unavailable"),
        )

    def test_missing_lettucedetect_package_is_unavailable(self):
        detector = _Detector()
        with patch.dict(sys.modules, {"lettucedetect": None}):
            signal = LettuceDetectSpanVerifier(detector).verify(
                claim="可以借伞。",
                sources={"scene": "外面在下雨。"},
            )
        self.assertEqual(signal.status, "unavailable")
        self.assertEqual(signal.reason, "lettucedetect_not_installed")

    def test_flagged_span_downgrades_deterministically_supported_claim(self):
        detector = _Detector(
            spans=(
                _RawSpan(0, 2, "可以", 0.98),
            )
        )
        with patch.dict(sys.modules, _fake_lettucedetect_modules()):
            signal = LettuceDetectSpanVerifier(
                detector,
                model_id="fake-cn-verifier",
            ).verify(
                claim="可以借伞。",
                sources={"scene": "外面在下雨。"},
            )
        self.assertEqual(signal.status, "flagged")
        self.assertEqual(signal.spans[0].text, "可以")
        self.assertEqual(len(detector.requests), 1)
        self.assertEqual(
            require_no_unsupported_span("SUPPORTED", signal),
            ("INSUFFICIENT", "independent_verifier_flagged_span"),
        )

    def test_no_flagged_span_preserves_supported_claim(self):
        signal = SpanVerifierSignal("no_unsupported_span")
        self.assertEqual(
            require_no_unsupported_span("SUPPORTED", signal),
            ("SUPPORTED", "deterministic_support_and_no_flagged_span"),
        )

    def test_verifier_does_not_create_support_when_deterministic_layer_fails(self):
        signal = SpanVerifierSignal("no_unsupported_span")
        self.assertEqual(
            require_no_unsupported_span("INSUFFICIENT", signal),
            ("INSUFFICIENT", "deterministic_support_not_satisfied"),
        )


class V9DevelopmentFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dataset_path = V9 / "cases" / "evidence_roles_dev_v9.json"
        cls.report = evaluate_dataset(cls.dataset_path)

    def test_fixture_is_new_and_source_bound(self):
        self.assertTrue(self.report["guard"]["ok"])
        self.assertEqual(self.report["guard"]["cases"], 24)
        self.assertEqual(self.report["guard"]["condition_probes"], 20)
        self.assertEqual(self.report["guard"]["source_bound_facts"], 27)

    def test_all_role_separated_outcomes_match(self):
        self.assertEqual(self.report["summary"]["support_items"], 24)
        self.assertEqual(self.report["summary"]["exact_cases"], 24)
        self.assertEqual(self.report["summary"]["false_support_items"], 0)
        self.assertEqual(self.report["summary"]["missed_support_items"], 0)
        self.assertEqual(self.report["summary"]["gap_miss_items"], 0)
        self.assertEqual(self.report["summary"]["condition_probe_failed"], 0)
        self.assertTrue(self.report["summary"]["passed"])

    def test_reported_offsets_are_explicit_and_resolve_exactly(self):
        raw = json.loads(self.dataset_path.read_text(encoding="utf-8"))
        cases = {case["id"]: case for case in raw["cases"]}
        scene = cases["V9D-Q01"]["question"]
        rows = cases["V9D-Q01"]["grounded_facts"]
        facts = tuple(GroundedFact.from_mapping(row) for row in rows)
        self.assertEqual(
            {
                span.support_role
                for span in facts[0].evidence
            },
            {"condition", "scope"},
        )
        for span in facts[0].evidence:
            self.assertEqual(
                scene[span.char_start : span.char_end],
                span.quote,
            )


if __name__ == "__main__":
    unittest.main()
