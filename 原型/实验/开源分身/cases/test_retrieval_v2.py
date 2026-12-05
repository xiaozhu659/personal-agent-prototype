from datetime import date
import math
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))
from profile_fields import SCENE, Entry
from retrieval import VectorRetrievalUnavailable
from retrieval_v2 import (
    entries_for_prompt, qualify_supplied, retrieve, retrieve_with_trace, for_prompt,
)


TODAY = date(2026, 12, 4)
NIGHT_RULES = {"ok":{"daypart":"night"}}
NIGHT = {"daypart":{"value":"night","status":"confirmed"}}


def make_entry(ref, content, **changes):
    values = {"id":ref,"content":content,"category":"偏好","status":"用户确认",
              "source_type":"合成资料","source_ref":ref,"recorded_at":"2026-12-01",
              "scene":SCENE,"condition":"夜里","confidence":"中","sensitivity":"低",
              "last_confirmed_at":"2026-12-01","source_scope":"合成测试"}
    values.update(changes)
    return Entry(**values)


class RetrievalV2Tests(unittest.TestCase):
    def test_explicit_conditions_and_existing_scope_filters_run_before_ranking(self):
        rows = [
            make_entry("ok", "风扇朝墙侧"),
            make_entry("wrong-scene", "风扇朝墙侧", scene="旅行搭子"),
            make_entry("expired", "风扇朝墙侧", valid_until="2020-01-01"),
            make_entry("sensitive", "风扇朝墙侧", sensitivity="高"),
            make_entry("third-party", "风扇朝墙侧", material_kind="涉及他人，待处理"),
            make_entry("anonymized-third-party", "风扇朝墙侧",
                       material_kind="已询问并去识别的摘要"),
        ]
        rules = {"ok":{"daypart":"night"}}
        trace = retrieve_with_trace(rows, "风扇朝向怎么安排？", scene=SCENE,
                                    condition_requirements=rules, active_conditions=NIGHT,
                                    today=TODAY)
        self.assertEqual([item.entry.id for item in trace.ranked], ["ok"])
        self.assertEqual(trace.qualification.excluded["scene_mismatch"], 1)
        self.assertEqual(trace.qualification.excluded["expired"], 1)
        self.assertEqual(trace.qualification.excluded["privacy_or_source"], 3)

    def test_paraphrases_keep_condition_judgment_and_changed_fact_excludes_old_evidence(self):
        item = make_entry("ok", "本人更喜欢风扇朝墙侧", condition="夜里")
        questions = ("夜间怎样安排风扇？", "晚上风扇朝向如何协调？")
        judgments = []
        for question in questions:
            result = retrieve_with_trace([item], question, condition_requirements=NIGHT_RULES,
                                         active_conditions=NIGHT, today=TODAY)
            judgments.append((result.qualification.entries, result.qualification.excluded))
        self.assertEqual([row[0][0].id for row in judgments], ["ok", "ok"])
        day = {"daypart":{"value":"day","status":"confirmed"}}
        changed = retrieve_with_trace([item], questions[0], condition_requirements=NIGHT_RULES,
                                      active_conditions=day, today=TODAY)
        self.assertEqual(changed.ranked, [])
        self.assertEqual(changed.qualification.excluded["condition_mismatch:daypart"], 1)

    def test_unconfirmed_condition_stays_unknown_and_is_not_sent_as_evidence(self):
        item = make_entry("ok", "本人更喜欢风扇朝墙侧")
        unknown = {"daypart":{"value":"night","status":"unknown"}}
        result = retrieve_with_trace([item], "不要忘了今晚有访客；风扇怎么安排？",
                                     condition_requirements=NIGHT_RULES,
                                     active_conditions=unknown, today=TODAY)
        self.assertEqual(result.ranked, [])
        self.assertEqual(result.qualification.unknown_conditions, ("ok",))
        self.assertEqual(result.qualification.excluded["condition_unconfirmed:daypart"], 1)

    def test_free_text_negation_does_not_change_explicit_fact(self):
        item = make_entry("visitor", "本人在有访客时偏好通风", condition="有访客")
        rules = {"visitor":{"visitor_present":"yes"}}
        facts = {"visitor_present":{"value":"yes","status":"confirmed"}}
        result = qualify_supplied([item], condition_requirements=rules,
                                  active_conditions=facts, today=TODAY)
        self.assertEqual([row.id for row in result.entries], ["visitor"])

    def test_condition_metadata_missing_remains_unknown(self):
        item = make_entry("missing", "本人只在有访客时偏好开窗", condition="有访客")
        result = qualify_supplied([item], active_conditions={}, today=TODAY)
        self.assertEqual(result.entries, [])
        self.assertEqual(result.unknown_conditions, ("missing",))

    def test_injected_fixed_vectors_change_ranking_without_numpy(self):
        question = "query"
        rows = [make_entry("target", "alpha", condition="", confidence="高"),
                make_entry("other", "beta", condition="", confidence="低")]
        vectors = {question:(1.0,0.0), "alpha":(1.0,0.0), "beta":(0.0,1.0)}
        result = retrieve(rows, question, vector_provider=lambda text: vectors[text], limit=1,
                          today=TODAY)
        self.assertEqual([item.entry.id for item in result], ["target"])

    def test_vector_mode_ignores_lexical_overlap_and_importance_in_ranking(self):
        rows = [make_entry("lexical", "风扇风扇风扇", condition="", confidence="高"),
                make_entry("semantic", "完全不同文字", condition="", confidence="低")]
        question = "风扇怎样安排？"
        vectors = {
            question: (1.0, 0.0),
            "风扇风扇风扇": (0.0, 1.0),
            "完全不同文字": (0.7, math.sqrt(1 - 0.7 ** 2)),
        }

        result = retrieve(
            rows, question, vector_provider=lambda text: vectors[text],
            today=TODAY,
        )

        self.assertEqual([item.entry.id for item in result], ["semantic"])
        self.assertAlmostEqual(result[0].score, 0.7)

    def test_vector_mode_fails_explicitly_for_invalid_provider_vectors(self):
        row = make_entry("target", "alpha", condition="")

        class WrongDimensionProvider:
            def __call__(self, text):
                return (1.0, 0.0) if text == "query" else (1.0,)

        with self.assertRaisesRegex(VectorRetrievalUnavailable, "维度不一致"):
            retrieve(
                [row], "query", vector_provider=WrongDimensionProvider(),
                today=TODAY,
            )

    def test_vector_provider_exception_is_not_hidden_by_keyword_fallback(self):
        row = make_entry("target", "风扇朝墙侧", condition="")

        def broken_provider(_text):
            raise RuntimeError("synthetic embedding failure")

        with self.assertRaisesRegex(VectorRetrievalUnavailable, "查询向量编码失败"):
            retrieve([row], "风扇怎样安排？", vector_provider=broken_provider, today=TODAY)

    def test_payload_keeps_only_current_evidence_fields_and_caps_at_twelve(self):
        rows = [make_entry(f"E{i:02}", "风扇朝墙侧", condition="", source_ref=f"private-{i}")
                for i in range(15)]
        ranked = retrieve(rows, "风扇怎样安排？", limit=12, today=TODAY)
        payload = for_prompt(ranked)
        direct = entries_for_prompt([row.entry for row in ranked])
        self.assertEqual(len(payload), 12)
        self.assertEqual(payload, direct)
        self.assertEqual(set(payload[0]), {"id", "status", "content", "condition"})
        self.assertNotIn("private-", str(payload))


if __name__ == "__main__":
    unittest.main()
