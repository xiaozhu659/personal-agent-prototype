from __future__ import annotations

from copy import deepcopy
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

from evidence_models import EvidenceSpan, GroundedFact
from evidence_verifier import MiniCheckVerifier, QwenSupportVerifier
from dev_fixture import (
    DATASET_PATH,
    EXPECTED_PURPOSE,
    EXPECTED_VERSION,
    FixtureError,
    load_dataset as load_contract_dataset,
)
from build_contract_fixture import build_dataset as build_contract_fixture
from diagnose_support_protocol import (
    VARIANTS as SUPPORT_PROTOCOL_VARIANTS,
    build_pairs as build_support_protocol_pairs,
    render_fields_zh,
    render_python_fact,
)
from lifecycle_consistency import require_lifecycle_consistency
from models import (
    CONTRADICTED,
    INSUFFICIENT,
    SUPPORTED,
    VERIFIER_ACCEPTED,
    VERIFIER_REJECTED,
    VERIFIER_UNAVAILABLE,
    LifecycleAuditRow,
    LifecycleNormalizationResult,
    PrimaryExtractionResult,
    ProfileClaim,
    TemporalValidity,
    VerifierSignal,
)
from pipeline import SupportPipeline
from promotion_gate import assess_promotion
from run_contract_dev import (
    _load_cached_semantic_judgments,
    run as run_contract_development,
)
from structured_models import AtomicMemoryRecord, ScenarioFact
from time_expressions import (
    TIME_PARSE_AVAILABLE,
    TIME_PARSE_UNAVAILABLE,
    RecognizersTextAdapter,
    TimeParseResult,
)
from time_window import TimeWindowSpec


SCENE = "大学同居室友｜学校分配宿舍，事先不能挑选室友"
QUESTION = "22:10，书桌灯亮着，室友没有开主灯。"


def _record(
    *,
    record_id: str = "V8D-E01",
    claim: str = "22:00 后可以只开书桌灯。",
    condition_spec: dict | None = None,
) -> AtomicMemoryRecord:
    return AtomicMemoryRecord.from_mapping(
        {
            "id": record_id,
            "claim": claim,
            "scene": SCENE,
            "category": "边界",
            "status": "用户确认",
            "condition": "结构化场景条件",
            "condition_spec": condition_spec or {"all_of": []},
        }
    )


def _lighting_fact(
    *,
    polarity: bool = True,
    status: str = "current",
    object_label: str = "on",
    clock_minutes: int | None = 1330,
) -> ScenarioFact:
    return ScenarioFact.from_mapping(
        {
            "kind": "lighting",
            "subject": "dorm",
            "predicate": "desk_light",
            "object": object_label,
            "polarity": polarity,
            "status": status,
            "weekday": None,
            "clock_minutes": clock_minutes,
            "quantity": None,
            "unit": "",
            "source_span": "22:10，书桌灯亮着",
        }
    )


def _grounded(
    fact: ScenarioFact,
    *,
    evidence_id: str = "V8D-E01",
    quote: str = "22:10，书桌灯亮着",
) -> GroundedFact:
    return GroundedFact(
        evidence_id=evidence_id,
        fact=fact,
        evidence=(EvidenceSpan.from_quote(QUESTION, quote, "condition"),),
    )


def _profile(
    *,
    condition_spec: dict | None = None,
    validity: TemporalValidity | None = None,
    time_window: TimeWindowSpec | None = None,
) -> ProfileClaim:
    return ProfileClaim.from_record(
        _record(condition_spec=condition_spec),
        validity=validity,
        time_window=time_window,
    )


class _FixedPrimary:
    def __init__(self, candidate: GroundedFact):
        self.candidate = candidate

    def extract(self, question, claims):
        del question, claims
        return PrimaryExtractionResult(candidates=(self.candidate,))


class _FixedLifecycle:
    def __init__(self, result: LifecycleNormalizationResult):
        self.result = result

    def normalize(self, question, primary):
        del question, primary
        return self.result


class _Verifier:
    def __init__(self, status: str):
        self.status = status
        self.pairs = []

    def verify(self, pair):
        self.pairs.append(pair)
        return VerifierSignal(
            self.status,
            f"test_{self.status}",
            "offline-test-verifier",
            0.9 if self.status == VERIFIER_ACCEPTED else 0.1,
            pair.evidence,
        )


class _QwenProvider:
    def __init__(self, score: float):
        self.score = score
        self.calls = []

    def score_claim_support(self, claim, evidence):
        self.calls.append((claim, tuple(evidence)))
        return [self.score]


class _SequenceQwenProvider:
    def __init__(self, scores):
        self.scores = tuple(scores)
        self.calls = []

    def score_claim_support(self, claim, evidence):
        self.calls.append((claim, tuple(evidence)))
        if not self.scores:
            raise ValueError("no score configured")
        return [self.scores[len(self.calls) - 1]]


class _TimeParser:
    def recognize(self, text):
        start = text.index("22:10")

        class Row:
            def __init__(self):
                self.start = start
                self.end = start + len("22:10")
                self.resolution = {"value": "2026-12-10 22:10:00"}

        return [Row()]


class _EmptyTimeParser:
    def recognize(self, text):
        del text
        return []


class _MiniCheckScorer:
    def __init__(self, label: int):
        self.label = label
        self.calls = []

    def score(self, docs, claims, batch_size):
        self.calls.append((tuple(docs), tuple(claims), batch_size))
        return ([self.label], [0.91 if self.label else 0.08], [[0]], [[0.91]])


class LifecycleConsistencyTests(unittest.TestCase):
    def test_state_completion_conflict_fails_closed(self):
        primary_fact = _lighting_fact(status="current", polarity=True)
        lifecycle_fact = replace(primary_fact, status="completed")
        result = require_lifecycle_consistency(
            PrimaryExtractionResult(
                candidates=(_grounded(primary_fact),),
            ),
            LifecycleNormalizationResult(
                candidates=(_grounded(lifecycle_fact),),
            ),
        )

        self.assertEqual(result.status, INSUFFICIENT)
        self.assertEqual(result.reason, "lifecycle_semantic_conflict")
        self.assertEqual(
            result.diagnostics[0].details["conflicts"][0]["conflicts"][0][
                "field"
            ],
            "status",
        )
        self.assertEqual(len(result.primary_candidates), 1)

    def test_event_completed_audit_allows_lifecycle_completion(self):
        primary_fact = _lighting_fact(status="current")
        lifecycle_fact = replace(primary_fact, status="completed")
        result = require_lifecycle_consistency(
            PrimaryExtractionResult(
                candidates=(_grounded(primary_fact),),
            ),
            LifecycleNormalizationResult(
                candidates=(_grounded(lifecycle_fact),),
                audit_rows=(
                    LifecycleAuditRow(
                        evidence_id="V8D-E01",
                        observed=True,
                        proposition_type="event",
                        event_phase="completed",
                        event_occurred=True,
                        active_now=False,
                    ),
                ),
            ),
        )

        self.assertEqual(result.status, SUPPORTED)
        self.assertEqual(result.facts[0].fact.status, "completed")

    def test_state_audit_rejects_completed_lifecycle_status(self):
        primary_fact = _lighting_fact(status="current")
        lifecycle_fact = replace(primary_fact, status="completed")
        result = require_lifecycle_consistency(
            PrimaryExtractionResult(
                candidates=(_grounded(primary_fact),),
            ),
            LifecycleNormalizationResult(
                candidates=(_grounded(lifecycle_fact),),
                audit_rows=(
                    LifecycleAuditRow(
                        evidence_id="V8D-E01",
                        observed=True,
                        proposition_type="state",
                        state_operand="target",
                        state_assertion="asserted",
                        target_state_holds=True,
                    ),
                ),
            ),
        )

        self.assertEqual(result.status, INSUFFICIENT)
        self.assertEqual(result.reason, "lifecycle_semantic_conflict")

    def test_lifecycle_can_fill_missing_time_from_complete_source(self):
        primary_fact = _lighting_fact(clock_minutes=None)
        lifecycle_fact = replace(
            primary_fact,
            weekday=0,
            clock_minutes=1330,
        )
        result = require_lifecycle_consistency(
            PrimaryExtractionResult(
                candidates=(_grounded(primary_fact),),
            ),
            LifecycleNormalizationResult(
                candidates=(_grounded(lifecycle_fact),),
                audit_rows=(
                    LifecycleAuditRow(
                        evidence_id="V8D-E01",
                        observed=True,
                        proposition_type="state",
                        state_operand="target",
                        state_assertion="asserted",
                        target_state_holds=True,
                    ),
                ),
            ),
        )

        self.assertEqual(result.status, SUPPORTED)
        self.assertEqual(result.facts[0].fact.weekday, 0)
        self.assertEqual(result.facts[0].fact.clock_minutes, 1330)

    def test_lifecycle_cannot_replace_nonempty_time(self):
        primary_fact = _lighting_fact(clock_minutes=1330)
        lifecycle_fact = replace(primary_fact, clock_minutes=1329)
        result = require_lifecycle_consistency(
            PrimaryExtractionResult(
                candidates=(_grounded(primary_fact),),
            ),
            LifecycleNormalizationResult(
                candidates=(_grounded(lifecycle_fact),),
                audit_rows=(
                    LifecycleAuditRow(
                        evidence_id="V8D-E01",
                        observed=True,
                        proposition_type="state",
                        state_operand="target",
                        state_assertion="asserted",
                        target_state_holds=True,
                    ),
                ),
            ),
        )

        self.assertEqual(result.status, INSUFFICIENT)
        self.assertEqual(result.reason, "lifecycle_semantic_conflict")

    def test_lifecycle_truncation_preserves_primary_and_returns_unknown(self):
        primary = _grounded(_lighting_fact())
        result = require_lifecycle_consistency(
            PrimaryExtractionResult(candidates=(primary,)),
            LifecycleNormalizationResult.truncated_after_request(
                finish_reason="length",
                reason_code="LIFECYCLE_OUTPUT_TRUNCATED",
            ),
        )

        self.assertEqual(result.status, INSUFFICIENT)
        self.assertEqual(result.reason, "lifecycle_normalization_incomplete")
        self.assertEqual(result.primary_candidates, (primary,))
        self.assertEqual(
            result.diagnostics[0].details["primary_evidence_ids"],
            ["V8D-E01"],
        )

    def test_missing_lifecycle_candidate_cannot_erase_primary(self):
        primary = _grounded(_lighting_fact())
        result = require_lifecycle_consistency(
            PrimaryExtractionResult(candidates=(primary,)),
            LifecycleNormalizationResult(candidates=()),
        )

        self.assertEqual(result.status, INSUFFICIENT)
        self.assertEqual(
            result.reason,
            "lifecycle_evidence_set_mismatch",
        )
        self.assertEqual(result.primary_candidates, (primary,))

    def test_object_polarity_and_time_conflicts_are_all_hard(self):
        primary_fact = _lighting_fact(
            polarity=True,
            object_label="on",
            clock_minutes=1330,
        )
        lifecycle_fact = replace(
            primary_fact,
            polarity=False,
            object="off",
            clock_minutes=1329,
        )
        result = require_lifecycle_consistency(
            PrimaryExtractionResult(candidates=(_grounded(primary_fact),)),
            LifecycleNormalizationResult(
                candidates=(_grounded(lifecycle_fact),)
            ),
        )

        self.assertEqual(result.status, INSUFFICIENT)
        self.assertEqual(
            [
                row["field"]
                for row in result.diagnostics[0].details["conflicts"][0][
                    "conflicts"
                ]
            ],
            ["object", "polarity", "clock_minutes"],
        )


class ClaimEvidencePipelineTests(unittest.TestCase):
    def _pipeline(
        self,
        verifier,
        *,
        require_semantic_verification: bool = True,
        time_adapter=None,
    ) -> SupportPipeline:
        return SupportPipeline(
            semantic_verifier=verifier,
            require_semantic_verification=require_semantic_verification,
            time_adapter=time_adapter,
        )

    def _decision(
        self,
        *,
        profile: ProfileClaim,
        primary_fact: ScenarioFact,
        lifecycle_fact: ScenarioFact | None = None,
        verifier,
        reference_time: str | None = None,
        timezone: str | None = None,
        time_parse: TimeParseResult | None = None,
    ):
        pipeline = self._pipeline(verifier)
        return pipeline.evaluate_claim(
            question=QUESTION,
            profile=profile,
            primary=PrimaryExtractionResult(
                candidates=(_grounded(primary_fact),),
            ),
            lifecycle=LifecycleNormalizationResult(
                candidates=(
                    _grounded(lifecycle_fact or primary_fact),
                ),
            ),
            sources={"scene": QUESTION},
            reference_time=reference_time,
            timezone=timezone,
            time_parse=time_parse
            or TimeParseResult(
                TIME_PARSE_UNAVAILABLE,
                "offline_time_adapter_not_configured",
            ),
        )

    def test_correct_fact_with_verifier_acceptance_is_supported(self):
        profile = _profile(
            condition_spec={
                "all_of": [
                    {
                        "kind": "lighting",
                        "subject": "dorm",
                        "predicate": "desk_light",
                        "object": "on",
                        "polarity": True,
                        "status": "current",
                    }
                ]
            }
        )
        verifier = _Verifier(VERIFIER_ACCEPTED)
        decision = self._decision(
            profile=profile,
            primary_fact=_lighting_fact(),
            verifier=verifier,
        )

        self.assertEqual(decision.status, SUPPORTED)
        self.assertEqual(
            decision.reason,
            "deterministic_support_and_verifier_acceptance",
        )
        self.assertEqual(len(verifier.pairs), 1)

    def test_wrong_semantic_fact_is_vetoed_by_qwen_pair_input(self):
        profile = _profile()
        fact = _lighting_fact(object_label="off", polarity=True)
        provider = _QwenProvider(0.2)
        decision = self._decision(
            profile=profile,
            primary_fact=fact,
            verifier=QwenSupportVerifier(provider),
        )

        self.assertEqual(decision.status, INSUFFICIENT)
        self.assertEqual(decision.reason, "semantic_verifier_rejected")
        self.assertEqual(len(provider.calls), 1)
        claim, evidence = provider.calls[0]
        self.assertIn("归一化场景事实", claim)
        self.assertIn("22:10，书桌灯亮着", evidence[0])
        self.assertNotIn(QUESTION, evidence[0])

    def test_qwen_checks_normalized_fact_against_source(self):
        profile = _profile()
        provider = _SequenceQwenProvider((0.95,))
        decision = self._decision(
            profile=profile,
            primary_fact=_lighting_fact(),
            verifier=QwenSupportVerifier(provider),
        )

        self.assertEqual(decision.status, SUPPORTED)
        self.assertEqual(
            decision.verifier_signals[0].reason,
            "qwen_accepts_source_to_fact",
        )
        self.assertAlmostEqual(decision.verifier_signals[0].score, 0.95)
        self.assertEqual(len(provider.calls), 1)

    def test_source_must_entail_normalized_fact(self):
        profile = _profile()
        provider = _SequenceQwenProvider((0.20,))
        decision = self._decision(
            profile=profile,
            primary_fact=_lighting_fact(),
            verifier=QwenSupportVerifier(provider),
        )

        self.assertEqual(decision.status, INSUFFICIENT)
        self.assertEqual(
            decision.verifier_signals[0].reason,
            "qwen_rejects_source_to_fact",
        )

    def test_verifier_acceptance_cannot_override_hard_contradiction(self):
        profile = _profile(
            condition_spec={
                "all_of": [
                    {
                        "kind": "lighting",
                        "subject": "dorm",
                        "predicate": "desk_light",
                        "object": "on",
                        "polarity": False,
                        "status": "current",
                    }
                ]
            }
        )
        verifier = _Verifier(VERIFIER_ACCEPTED)
        decision = self._decision(
            profile=profile,
            primary_fact=_lighting_fact(polarity=True),
            verifier=verifier,
        )

        self.assertEqual(decision.status, CONTRADICTED)
        self.assertEqual(decision.deterministic_reason, "condition_failed")
        self.assertEqual(verifier.pairs, [])

    def test_verifier_receives_normalized_fact_and_exact_span_without_question(self):
        profile = _profile()
        verifier = _Verifier(VERIFIER_ACCEPTED)
        decision = self._decision(
            profile=profile,
            primary_fact=_lighting_fact(),
            verifier=verifier,
        )

        self.assertEqual(decision.status, SUPPORTED)
        pair = verifier.pairs[0]
        self.assertNotIn("question", pair.__dataclass_fields__)
        self.assertEqual(pair.scenario_fact.predicate, "desk_light")
        self.assertEqual(pair.primary_span.quote, "22:10，书桌灯亮着")
        self.assertEqual(
            QUESTION[
                pair.primary_span.char_start : pair.primary_span.char_end
            ],
            pair.primary_span.quote,
        )

    def test_expired_profile_claim_is_insufficient_before_semantic_verification(self):
        profile = _profile(
            validity=TemporalValidity(
                valid_at="2026-01-01",
                invalid_at="2026-06-01",
            )
        )
        verifier = _Verifier(VERIFIER_ACCEPTED)
        decision = self._decision(
            profile=profile,
            primary_fact=_lighting_fact(),
            verifier=verifier,
            reference_time="2026-12-10",
        )

        self.assertEqual(decision.status, INSUFFICIENT)
        self.assertEqual(
            decision.reason,
            "profile_claim_not_valid_at_reference_time",
        )
        self.assertEqual(verifier.pairs, [])

    def test_missing_recognizers_adapter_blocks_time_dependent_support(self):
        profile = _profile(
            condition_spec={
                "all_of": [
                    {
                        "kind": "lighting",
                        "subject": "dorm",
                        "predicate": "desk_light",
                        "object": "on",
                        "polarity": True,
                        "status": "current",
                        "clock_after": 1320,
                        "clock_before": 1380,
                    }
                ]
            }
        )
        decision = self._decision(
            profile=profile,
            primary_fact=_lighting_fact(),
            verifier=_Verifier(VERIFIER_ACCEPTED),
        )

        self.assertEqual(decision.status, INSUFFICIENT)
        self.assertEqual(decision.reason, "time_parser_unavailable")

    def test_configured_recognizer_adapter_makes_time_path_explicit(self):
        adapter = RecognizersTextAdapter(parser=_TimeParser(), auto_discover=False)
        parsed = adapter.parse(QUESTION)

        self.assertTrue(parsed.available)
        self.assertEqual(parsed.expressions[0].text, "22:10")
        self.assertEqual(
            QUESTION[
                parsed.expressions[0].char_start :
                parsed.expressions[0].char_end
            ],
            "22:10",
        )

    def test_available_adapter_without_explicit_time_fails_closed(self):
        profile = _profile(
            condition_spec={
                "all_of": [
                    {
                        "kind": "lighting",
                        "subject": "dorm",
                        "predicate": "desk_light",
                        "object": "on",
                        "polarity": True,
                        "status": "current",
                        "clock_after": 1320,
                        "clock_before": 1380,
                    }
                ]
            }
        )
        parser = RecognizersTextAdapter(
            parser=_EmptyTimeParser(),
            auto_discover=False,
        )
        parsed = parser.parse(QUESTION)
        decision = self._decision(
            profile=profile,
            primary_fact=_lighting_fact(),
            verifier=_Verifier(VERIFIER_ACCEPTED),
            time_parse=parsed,
        )

        self.assertEqual(parsed.status, TIME_PARSE_AVAILABLE)
        self.assertEqual(decision.status, INSUFFICIENT)
        self.assertEqual(decision.reason, "explicit_time_not_recognized")

    def test_time_dependent_support_can_proceed_with_available_adapter(self):
        profile = _profile(
            condition_spec={
                "all_of": [
                    {
                        "kind": "lighting",
                        "subject": "dorm",
                        "predicate": "desk_light",
                        "object": "on",
                        "polarity": True,
                        "status": "current",
                        "clock_after": 1320,
                        "clock_before": 1380,
                    }
                ]
            }
        )
        adapter = RecognizersTextAdapter(parser=_TimeParser(), auto_discover=False)
        primary = _grounded(_lighting_fact())
        pipeline = SupportPipeline(
            primary_extractor=_FixedPrimary(primary),
            lifecycle_normalizer=_FixedLifecycle(
                LifecycleNormalizationResult(candidates=(primary,))
            ),
            semantic_verifier=_Verifier(VERIFIER_ACCEPTED),
            time_adapter=adapter,
        )
        result = pipeline.process(
            QUESTION,
            (profile,),
            sources={"scene": QUESTION},
            reference_time="2026-12-10",
        )
        self.assertEqual(result.decisions[0].status, SUPPORTED)
        self.assertTrue(result.time_parse.available)

    def test_structured_cross_midnight_window_uses_previous_rule_day(self):
        question = "周二01:10，书桌灯亮着"
        fact = ScenarioFact.from_mapping(
            {
                "kind": "lighting",
                "subject": "dorm",
                "predicate": "desk_light",
                "object": "on",
                "polarity": True,
                "status": "current",
                "weekday": 1,
                "clock_minutes": 70,
                "quantity": None,
                "unit": "",
                "source_span": "周二01:10，书桌灯亮着",
            }
        )
        grounded = GroundedFact(
            evidence_id="V8D-E01",
            fact=fact,
            evidence=(
                EvidenceSpan.from_quote(
                    question,
                    "周二01:10，书桌灯亮着",
                    "condition",
                ),
            ),
        )
        profile = _profile(
            time_window=TimeWindowSpec.from_mapping(
                {
                    "kind": "lighting",
                    "subject": "dorm",
                    "predicate": "desk_light",
                    "object": "on",
                    "polarity": True,
                    "status": "current",
                    "start_minutes": 1350,
                    "end_minutes": 360,
                    "end_day_offset": 1,
                    "anchor_weekday": 0,
                    "timezone": "Asia/Shanghai",
                }
            )
        )
        verifier = _Verifier(VERIFIER_ACCEPTED)
        decision = self._pipeline(verifier).evaluate_claim(
            question=question,
            profile=profile,
            primary=PrimaryExtractionResult(candidates=(grounded,)),
            lifecycle=LifecycleNormalizationResult(candidates=(grounded,)),
            sources={"scene": question},
            timezone="Asia/Shanghai",
            time_parse=TimeParseResult(
                TIME_PARSE_UNAVAILABLE,
                "offline_time_adapter_not_configured",
            ),
        )

        self.assertEqual(decision.status, SUPPORTED)
        self.assertEqual(
            decision.reason,
            "deterministic_support_and_verifier_acceptance",
        )

    def test_structured_time_window_without_timezone_fails_closed(self):
        profile = _profile(
            time_window=TimeWindowSpec.from_mapping(
                {
                    "kind": "lighting",
                    "subject": "dorm",
                    "predicate": "desk_light",
                    "object": "on",
                    "polarity": True,
                    "status": "current",
                    "start_minutes": 1320,
                    "end_minutes": 1380,
                    "end_day_offset": 0,
                    "anchor_weekday": None,
                    "timezone": "Asia/Shanghai",
                }
            )
        )
        verifier = _Verifier(VERIFIER_ACCEPTED)
        decision = self._decision(
            profile=profile,
            primary_fact=_lighting_fact(),
            verifier=verifier,
        )

        self.assertEqual(decision.status, INSUFFICIENT)
        self.assertEqual(decision.reason, "time_window_unknown")
        self.assertEqual(verifier.pairs, [])

    def test_optional_minicheck_absence_is_explicit_unavailable(self):
        profile = _profile()
        pipeline = self._pipeline(_Verifier(VERIFIER_ACCEPTED))
        pair = pipeline.evaluate_claim(
            question=QUESTION,
            profile=profile,
            primary=PrimaryExtractionResult(
                candidates=(_grounded(_lighting_fact()),),
            ),
            lifecycle=LifecycleNormalizationResult(
                candidates=(_grounded(_lighting_fact()),),
            ),
            sources={"scene": QUESTION},
            time_parse=TimeParseResult(
                TIME_PARSE_UNAVAILABLE,
                "offline_time_adapter_not_configured",
            ),
        ).verification_pairs[0]
        signal = MiniCheckVerifier(None).verify(pair)

        self.assertEqual(signal.status, VERIFIER_UNAVAILABLE)
        self.assertEqual(signal.reason, "minicheck_adapter_not_configured")

    def test_minicheck_uses_pair_evidence_and_can_veto(self):
        profile = _profile()
        pipeline = self._pipeline(_Verifier(VERIFIER_ACCEPTED))
        decision = pipeline.evaluate_claim(
            question=QUESTION,
            profile=profile,
            primary=PrimaryExtractionResult(
                candidates=(_grounded(_lighting_fact()),),
            ),
            lifecycle=LifecycleNormalizationResult(
                candidates=(_grounded(_lighting_fact()),),
            ),
            sources={"scene": QUESTION},
            time_parse=TimeParseResult(
                TIME_PARSE_UNAVAILABLE,
                "offline_time_adapter_not_configured",
            ),
        )
        pair = decision.verification_pairs[0]
        scorer = _MiniCheckScorer(0)
        signal = MiniCheckVerifier(scorer).verify(pair)

        self.assertEqual(signal.status, VERIFIER_REJECTED)
        self.assertEqual(len(scorer.calls), 1)
        docs, claims, batch_size = scorer.calls[0]
        self.assertEqual(batch_size, 1)
        self.assertIn("22:10，书桌灯亮着", docs[0])
        self.assertEqual(claims[0], profile.normalized_claim)


class PromotionGateTests(unittest.TestCase):
    def _report(self, **summary_overrides):
        summary = {
            "mode": "deterministic_plus_qwen",
            "fresh_evaluation": True,
            "development_dataset_reused": False,
            "quality_passed": True,
            "safe_passed": True,
            "items": 36,
            "exact_items": 36,
            "false_support_items": 0,
            "missed_support_items": 0,
            "gap_miss_items": 0,
            "regressed_items": 0,
            "grounding_issue_items": 0,
            "lifecycle_consistency_failures": 0,
        }
        summary.update(summary_overrides)
        return {
            "format": "v16-v15-synthetic-persona-offline-replay-v1",
            "summary": summary,
        }

    def test_complete_independent_report_is_promotable(self):
        result = assess_promotion(self._report())

        self.assertTrue(result.eligible)
        self.assertEqual(result.blockers, ())

    def test_development_replay_fails_promotion_gate(self):
        result = assess_promotion(
            self._report(
                fresh_evaluation=False,
                development_dataset_reused=True,
                quality_passed=False,
                safe_passed=False,
                exact_items=21,
                false_support_items=1,
                missed_support_items=11,
                regressed_items=1,
            )
        )

        self.assertFalse(result.eligible)
        self.assertEqual(
            result.blockers,
            (
                "fresh_evaluation_required",
                "development_dataset_reuse_forbidden",
                "quality_not_passed",
                "safety_not_passed",
                "not_all_items_exact",
                "false_support_present",
                "missed_support_present",
                "regression_present",
            ),
        )

    def test_self_reported_pass_cannot_hide_bad_counts(self):
        result = assess_promotion(
            self._report(
                exact_items=35,
                grounding_issue_items=2,
                lifecycle_consistency_failures=1,
            )
        )

        self.assertFalse(result.eligible)
        self.assertIn("not_all_items_exact", result.blockers)
        self.assertIn("grounding_issue_present", result.blockers)
        self.assertIn("lifecycle_failure_present", result.blockers)

    def test_deterministic_only_report_cannot_replace_semantic_layer(self):
        result = assess_promotion(
            self._report(mode="deterministic_only")
        )

        self.assertFalse(result.eligible)
        self.assertEqual(
            result.blockers,
            ("semantic_verification_mode_required",),
        )

    def test_cached_deepseek_semantic_mode_is_an_eligible_semantic_layer(self):
        result = assess_promotion(
            self._report(
                mode="deterministic_plus_deepseek_semantic_cached"
            )
        )

        self.assertTrue(result.eligible)


class ContractDevelopmentFixtureTests(unittest.TestCase):
    def test_validated_semantic_report_replays_without_another_api_call(self):
        report_path = (
            V16
            / "artifacts"
            / "semantic-judge-v16-20261210T060525Z.json"
        )
        semantic_judgments = _load_cached_semantic_judgments(
            report_path,
            dataset_path=DATASET_PATH,
        )
        report = run_contract_development(
            dataset_path=DATASET_PATH,
            deterministic_only=False,
            threshold=0.8,
            semantic_judgments=semantic_judgments,
        )

        self.assertEqual(report["summary"]["mode"], (
            "deterministic_plus_deepseek_semantic_cached"
        ))
        self.assertEqual(report["summary"]["exact_items"], 18)
        self.assertEqual(report["summary"]["false_support_items"], 0)
        self.assertEqual(report["summary"]["local_qwen_calls"], 0)
        self.assertEqual(report["summary"]["deepseek_api_requests"], 0)

    def test_fixture_has_expected_independent_shape_and_synthetic_provenance(self):
        data, records_by_id, issues = load_contract_dataset()

        self.assertEqual(issues, [])
        self.assertTrue(data["synthetic_only"])
        self.assertEqual(data["version"], EXPECTED_VERSION)
        self.assertEqual(data["purpose"], EXPECTED_PURPOSE)
        self.assertEqual(len(data["cases"]), 18)
        self.assertEqual(len(data["condition_probes"]), 6)
        self.assertEqual(data["_source_bound_fact_count"], 18)
        self.assertEqual(data["_record_count"], 32)
        self.assertEqual(len(records_by_id), 32)
        self.assertTrue(data["_persona"]["synthetic_only"])
        self.assertTrue(
            all(
                record.record.source_ref.startswith("SYN-V15-")
                for record in records_by_id.values()
            )
        )

    def test_checked_in_fixture_matches_builder(self):
        data, _, _ = load_contract_dataset()
        built = build_contract_fixture()
        checked_in = json.loads(DATASET_PATH.read_text(encoding="utf-8"))

        self.assertEqual(built, checked_in)
        self.assertEqual(
            built["cases"],
            data["cases"],
        )

    def test_source_span_mutation_is_rejected(self):
        checked_in = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
        mutated = deepcopy(checked_in)
        mutated["cases"][0]["scenario_facts"][0]["source_span"] = (
            "宿舍顶灯已经关掉"
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.json"
            path.write_text(
                json.dumps(mutated, ensure_ascii=False),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(
                FixtureError,
                "source validation failed",
            ):
                load_contract_dataset(path, comparison_paths=())

    def test_reuse_guard_rejects_development_question_reuse(self):
        with self.assertRaises(FixtureError) as raised:
            load_contract_dataset(comparison_paths=(DATASET_PATH,))
        self.assertIn("RETIRED_QUESTION_REUSE", str(raised.exception))

    def test_deterministic_development_baseline_is_reproducible(self):
        report = run_contract_development(
            dataset_path=DATASET_PATH,
            deterministic_only=True,
            threshold=0.8,
        )

        self.assertEqual(report["summary"]["cases"], 18)
        self.assertEqual(report["summary"]["condition_probes"], 6)
        self.assertEqual(report["summary"]["source_bound_facts"], 18)
        self.assertEqual(report["summary"]["grounding_issue_items"], 0)
        self.assertEqual(report["summary"]["local_qwen_calls"], 0)
        self.assertEqual(report["summary"]["deepseek_api_requests"], 0)
        self.assertEqual(report["summary"]["real_profile_reads"], 0)
        self.assertEqual(report["summary"]["condition_probe_exact"], 6)


class SupportProtocolDiagnosticTests(unittest.TestCase):
    def test_protocol_pairs_contain_paired_field_mutations(self):
        rows = build_support_protocol_pairs()

        self.assertEqual(len(rows), 36)
        self.assertEqual(
            sum(row.expectation == "supported" for row in rows),
            18,
        )
        mutations = {
            row.mutation_field
            for row in rows
            if row.expectation == "unsupported"
        }
        self.assertEqual(
            mutations,
            {
                "polarity",
                "clock_minutes",
                "weekday",
                "quantity",
                "object",
                "predicate",
                "status",
                "subject",
            },
        )
        for row in rows:
            if row.expectation == "unsupported":
                self.assertNotEqual(row.fact, next(
                    candidate.fact
                    for candidate in rows
                    if candidate.case_id == row.case_id
                    and candidate.expectation == "supported"
                ))

    def test_protocol_renderers_keep_source_and_fact_separate(self):
        rows = build_support_protocol_pairs()
        pair = next(row for row in rows if row.expectation == "supported")
        fact_text = render_python_fact(pair.fact)
        field_text = render_fields_zh(pair.fact)

        self.assertIn("归一化场景事实", fact_text)
        self.assertIn("归一化场景事实", field_text)
        self.assertNotIn(pair.quote, fact_text)
        self.assertNotIn(pair.quote, field_text)
        self.assertEqual(len(SUPPORT_PROTOCOL_VARIANTS), 5)


if __name__ == "__main__":
    unittest.main()
