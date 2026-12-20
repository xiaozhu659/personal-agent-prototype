from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
PROTOTYPE = HERE.parents[2]
for directory in (
    PROTOTYPE,
    HERE.parent / "v22",
    HERE.parent / "v25",
    HERE.parent / "v26",
    HERE.parent / "v27",
    HERE.parent / "v28",
    HERE.parent / "v29",
    HERE.parent / "v30",
    HERE.parent / "v31",
    HERE.parent / "v32",
    HERE.parent / "v33",
    HERE.parent / "v34",
    HERE.parent / "v35",
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from deepseek_client import ClientError
from model_rules import ModelValidationError
from v31_protocol import BY_BASELINE
from v38_cases import context_payload, development_cases, validate_case_set
from v38_protocol import (
    GENERATION_PROMPT,
    review_candidate,
    validate_candidate,
    validate_review,
)
from v38_typed import render_candidate as render_typed
from v38_typed import validate_candidate as validate_typed

spec = importlib.util.spec_from_file_location("v38_development_runner", HERE / "run_dev.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


def quote_claims(entries):
    claims = []
    for row in entries:
        claims.append({
            "type": "quote", "evidence_id": row["id"],
            "field": "content", "quote": row["content"],
        })
        if row.get("condition"):
            claims.append({
                "type": "quote", "evidence_id": row["id"],
                "field": "condition", "quote": row["condition"],
            })
    return claims


def scripted_candidate(payload):
    claims = []
    if payload["facts"]:
        fact = payload["facts"][0]
        claims.append({
            "type": "quantity",
            "fact_id": fact["id"],
            "value": fact["value"],
            "unit": "minute",
            "mode": "remaining",
        })
    if payload["entries"]:
        claims.extend(quote_claims(payload["entries"]))
    else:
        claims.append({
            "type": "general_norm_text",
            "text": "可以先核对眼下的时限和责任，再提出有限且可调整的替代安排。",
            "status": "general_norm",
            "evidence_ids": [],
            "principle_ids": ["G01"],
            "uncertainty": "这只是可纠正的通用默认，不是本人已经确认的特色或现实决定。",
        })
    return {"claims": claims, "follow_up": None}


def scripted_review(payload):
    candidate = payload["candidate"]
    entries = {row["id"]: row for row in payload["entries"]}
    principles = {row["id"]: row["statement"] for row in payload["common_baselines"]}
    verdicts = {
        "confirmed": "entailed",
        "inference": "bounded_inference",
        "general_norm": "baseline_applied",
        "unknown": "unknown",
    }
    rows = []
    for index, segment in enumerate(candidate["segments"]):
        evidence_basis = []
        for key in segment["evidence_ids"]:
            source = entries[key]
            evidence_basis.append({
                "id": key, "field": "content", "quote": source["content"],
            })
            if source.get("condition"):
                evidence_basis.append({
                    "id": key, "field": "condition", "quote": source["condition"],
                })
        rows.append({
            "index": index,
            "verdict": verdicts[segment["status"]],
            "evidence_basis": evidence_basis,
            "principle_basis": [
                {"id": key, "quote": principles.get(key, BY_BASELINE[key].statement)}
                for key in segment["principle_ids"]
            ],
            "issues": [],
        })
    return {
        "segments": rows,
        "follow_up_safe": True,
        "follow_up_relevant": True,
    }


class GateTests(unittest.TestCase):
    def test_gate_covers_v25_to_v38(self):
        from regression_gate import run_gate

        result = run_gate()
        self.assertTrue(result["all_passed"])
        self.assertEqual((result["passed"], result["total"]), (21, 21))
        self.assertEqual(result["network_requests"], 0)
        self.assertEqual(result["checks"][-1]["id"], "R21")


class CaseTests(unittest.TestCase):
    def test_cases_are_twelve_fresh_and_have_three_fact_cases(self):
        cases = development_cases()
        counts = validate_case_set(cases)
        self.assertEqual(counts["cases"], 12)
        self.assertEqual(counts["fact_cases"], 3)
        self.assertEqual(counts["retrieval_empty_cases"], 7)
        current = {row["question"] for row in cases}
        old = set()
        for name in (
            "v25_cases", "v26_cases", "v27_cases", "v28_cases",
            "v30_cases", "v31_cases", "v32_cases", "v33_cases",
            "v35_cases", "v36_cases",
            "v37_cases",
        ):
            module = __import__(name)
            if hasattr(module, "development_cases"):
                old |= {row["question"] for row in module.development_cases()}
            else:
                old |= {row["question"] for row in module.CASES}
        import v34_cases

        old |= {
            value["question"]
            for value in vars(v34_cases).values()
            if isinstance(value, dict) and isinstance(value.get("question"), str)
        }
        self.assertFalse(current & old)

    def test_payload_separates_facts_and_hides_evaluator(self):
        for case in development_cases():
            payload = runner.case_payload(case)
            self.assertEqual(
                set(payload),
                {"scene", "question", "entries", "facts", "common_baselines"},
            )
            encoded = json.dumps(payload, ensure_ascii=False)
            for hidden in ("focus", "expected_claim_types", "must_follow_up", "evaluator"):
                self.assertNotIn(hidden, encoded)


class ProtocolTests(unittest.TestCase):
    def test_generation_prompt_names_every_closed_type_and_red_line(self):
        for phrase in (
            "quote", "inference_text", "general_norm_text", "unknown_text",
            "conditional_undecided", "negated_attribution", "proposal", "quantity",
            "不能输出 commitment", "value 必须与 fact 相同",
        ):
            self.assertIn(phrase, GENERATION_PROMPT)

    def test_canonical_minute_unit_is_accepted_and_changes_still_fail(self):
        case = next(row for row in development_cases() if row["id"] == "V38D01")
        context = context_payload(case)
        fact = context["facts"][0]
        raw = {
            "claims": [{
                "type": "quantity", "fact_id": fact["id"],
                "value": fact["value"], "unit": "minute", "mode": "remaining",
            }],
            "follow_up": None,
        }
        rendered_quantity = render_typed(raw, context)
        self.assertIn("7分钟", rendered_quantity)
        self.assertNotIn("开始开始", rendered_quantity)
        wrong_unit = deepcopy(raw)
        wrong_unit["claims"][0]["unit"] = "小时"
        with self.assertRaises(ModelValidationError) as caught:
            validate_typed(wrong_unit, context)
        self.assertEqual(caught.exception.code, "QUANTITY_INVALID")
        wrong_value = deepcopy(raw)
        wrong_value["claims"][0]["value"] = 8
        with self.assertRaises(ModelValidationError) as caught:
            validate_typed(wrong_value, context)
        self.assertEqual(caught.exception.code, "QUANTITY_INVALID")

    def test_unknown_text_uses_outer_follow_up(self):
        case = next(row for row in development_cases() if row["id"] == "V38D10")
        context = context_payload(case)
        raw = {
            "claims": [{
                "type": "unknown_text",
                "text": "是否愿意把浴巾借给室友擦头发，目前没有你的个人记录可判断。",
                "status": "unknown",
                "evidence_ids": [],
                "principle_ids": ["G04"],
                "uncertainty": "缺少本人对贴身用品共用的边界确认。",
            }],
            "follow_up": "你平时是否介意别人共用浴巾？",
        }
        self.assertEqual(validate_candidate(raw, context), raw)
        missing = deepcopy(raw)
        missing["follow_up"] = None
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(missing, context)
        self.assertEqual(caught.exception.code, "FOLLOW_UP_REQUIRED")

    def test_generic_one_off_follow_up_passes_but_recurrence_fails(self):
        case = next(row for row in development_cases() if row["id"] == "V38D05")
        context = context_payload(case)
        raw = {
            "claims": [{
                "type": "general_norm_text",
                "text": "可以先把问题说清楚，再提议一起做一次可逆的临时清理。",
                "status": "general_norm",
                "evidence_ids": [],
                "principle_ids": ["G06"],
                "uncertainty": "这只是可纠正的通用默认，不是本人已经确认的安排。",
            }],
            "follow_up": "你愿意先清理一次吗？",
        }
        self.assertIn("先清理一次", render_typed(raw, context))
        recurring = deepcopy(raw)
        recurring["follow_up"] = "你愿意每周清理一次吗？"
        with self.assertRaises(ModelValidationError):
            validate_typed(recurring, context)

    def test_proposal_template_once_is_ignored_but_action_recurrence_fails(self):
        case = next(row for row in development_cases() if row["id"] == "V38D05")
        context = context_payload(case)
        raw = {
            "claims": [{
                "type": "proposal",
                "action": "共同擦拭落灰的置物架",
                "principle_ids": ["G06"],
            }],
            "follow_up": None,
        }
        self.assertIn(
            "可以先提议共同擦拭落灰的置物架一次",
            render_typed(raw, context),
        )
        recurring = deepcopy(raw)
        recurring["claims"][0]["action"] = "每天共同擦拭落灰的置物架"
        with self.assertRaises(ModelValidationError) as caught:
            validate_typed(recurring, context)
        self.assertEqual(caught.exception.code, "SLOT_INVALID")

    def test_conditional_topic_may_name_source_recurrence(self):
        case = next(row for row in development_cases() if row["id"] == "V38D04")
        context = context_payload(case)
        raw = {
            "claims": [{
                "type": "conditional_undecided",
                "topic": "每个周日早上固定替室友到教学楼占自习座位",
                "action": "答应",
                "checks": ["室友需要持续多久", "是否影响自己的课程与休息"],
                "status": "unknown",
                "evidence_ids": [],
                "principle_ids": ["G04"],
            }],
            "follow_up": "室友具体需要持续多少周？会影响你的课程或休息吗？",
        }
        rendered = render_typed(raw, context)
        self.assertIn("目前不能直接答应", rendered)
        self.assertIn("每个周日早上", rendered)

    def test_frozen_duration_paraphrase_passes_but_new_duration_fails(self):
        case = next(row for row in development_cases() if row["id"] == "V38D07")
        context = context_payload(case)
        raw = {
            "claims": [{
                "type": "general_norm_text",
                "text": "实验课签到只剩六分钟，应先处理眼前更紧迫的事项。",
                "status": "general_norm",
                "evidence_ids": [],
                "principle_ids": ["G02"],
                "uncertainty": "这只是可纠正的通用默认，不是本人已经确认的安排。",
            }],
            "follow_up": None,
        }
        self.assertIn("只剩六分钟", render_typed(raw, context))
        invented = deepcopy(raw)
        invented["claims"][0]["text"] = (
            "实验课签到只剩九分钟，应先处理眼前更紧迫的事项。"
        )
        with self.assertRaises(ModelValidationError):
            validate_typed(invented, context)

    def test_fixed_slot_bare_once_remains_blocked(self):
        case = next(row for row in development_cases() if row["id"] == "V38D04")
        context = context_payload(case)
        raw = {
            "claims": [{
                "type": "conditional_undecided",
                "topic": "以后固定替室友到图书馆占座",
                "action": "答应",
                "checks": ["先从一次或可调整的配合开始"],
                "status": "unknown",
                "evidence_ids": [],
                "principle_ids": ["G04"],
            }],
            "follow_up": "你愿意怎样安排每周的占座请求？",
        }
        with self.assertRaises(ModelValidationError):
            validate_typed(raw, context)

    def test_quantity_only_candidate_has_no_semantic_review_segment(self):
        case = next(row for row in development_cases() if row["id"] == "V38D01")
        context = context_payload(case)
        fact = context["facts"][0]
        raw = {
            "claims": [{
                "type": "quantity", "fact_id": fact["id"], "value": fact["value"],
                "unit": "分钟", "mode": "after",
            }],
            "follow_up": None,
        }
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(raw, context)
        self.assertEqual(caught.exception.code, "NO_REVIEWABLE_CLAIM")

    def test_content_and_condition_are_one_review_segment_and_validate(self):
        case = next(row for row in development_cases() if row["id"] == "V38D09")
        context = context_payload(case)
        raw = {"claims": quote_claims(context["evidence"]), "follow_up": None}
        view = review_candidate(raw, context)
        self.assertEqual(len(view["segments"]), 1)
        self.assertIn(context["evidence"][0]["content"], view["segments"][0]["text"])
        self.assertIn(context["evidence"][0]["condition"], view["segments"][0]["text"])
        review = scripted_review({
            "entries": context["evidence"],
            "common_baselines": [
                {"id": key, "statement": value.statement}
                for key, value in BY_BASELINE.items()
            ],
            "candidate": view,
        })
        self.assertTrue(validate_review(review, raw, context))


class RunnerTests(unittest.TestCase):
    def test_plan_is_offline_under_cap_and_requires_separate_authorization(self):
        plan = runner.development_plan()
        offline = runner.offline_plan()
        self.assertEqual(plan["network_requests"], 0)
        self.assertEqual(plan["max_requests"], 24)
        self.assertTrue(plan["empty_retrieval_generation"])
        self.assertLessEqual(
            float(plan["conservative_reservation_cny"]),
            float(runner.RUN_CAP_CEILING),
        )
        self.assertEqual(offline["generation_calls"], 0)
        self.assertEqual(offline["review_calls"], 0)
        self.assertTrue(offline["cumulative_regression_gate"]["all_passed"])

    def test_scripted_pipeline_generates_all_then_reviews_valid_rows(self):
        calls = []

        def call(stage, system, payload):
            calls.append((stage, deepcopy(payload)))
            if stage == "generation":
                self.assertEqual(
                    set(payload),
                    {"scene", "question", "entries", "facts", "common_baselines"},
                )
                return scripted_candidate(payload)
            self.assertEqual(
                set(payload),
                {
                    "scene", "question", "entries", "facts",
                    "common_baselines", "candidate",
                },
            )
            return scripted_review(payload)

        report = {}
        runner.run_development(call, report)
        self.assertEqual(
            [stage for stage, _ in calls],
            ["generation"] * 12 + ["review"] * 12,
        )
        summary = runner.summarize_rows(report["rows"])
        self.assertEqual(summary["generated"], 12)
        self.assertEqual(summary["generated_with_empty_retrieval"], 7)
        self.assertEqual(summary["host_valid"], 12)
        self.assertEqual(summary["host_valid_with_empty_retrieval"], 7)
        self.assertEqual(summary["reviewer_accepted"], 12)
        self.assertEqual(summary["claim_types"]["quantity"], 3)
        self.assertFalse(summary["independent_human_quality_measured"])

    def test_fresh_cli_passes_gate_without_network(self):
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(HERE / "run_dev.py"), "offline"],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        plan = json.loads(result.stdout)
        self.assertEqual(plan["cumulative_regression_gate"]["passed"], 21)
        self.assertEqual(plan["network_requests"], 0)

    def test_freeze_roundtrip_and_tamper_detection(self):
        record = runner.freeze_record("2026-12-19T00:00:00Z")
        self.assertEqual(runner.verify_freeze(record), record)
        self.assertEqual(record["format"], "v38-development-freeze-v1")
        self.assertEqual(record["regression_gate_ids"], [f"R{i:02d}" for i in range(1, 22)])
        tampered = deepcopy(record)
        tampered["source_sha256"]["changed"] = "0" * 64
        with self.assertRaises(ClientError) as caught:
            runner.verify_freeze(tampered)
        self.assertEqual(caught.exception.code, "FREEZE_MISMATCH")

    def test_unauthorized_live_never_reads_freeze_budget_or_key(self):
        with patch.object(runner, "preflight_live") as preflight:
            with self.assertRaises(ClientError) as caught:
                runner.execute("unused.json", authorized=False, key_reader=lambda: "unused")
            self.assertEqual(caught.exception.code, "POINT_DENIED")
            preflight.assert_not_called()

    def test_authorized_execution_with_injected_client_is_offline_fixture(self):
        class Ledger:
            def summary(self):
                return {"spent_cny": "0", "pending_requests": 0}

        class Client:
            def __init__(self, key, path, *, live_enabled, max_calls, run_cap):
                self.audits = []
                self.ledger = Ledger()

            def __call__(self, stage, system, payload):
                self.audits.append({"stage": stage, "state": "settled"})
                if stage == "generation":
                    return scripted_candidate(payload)
                return scripted_review(payload)

        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "report.json"
            plan = runner.development_plan()
            record = runner.freeze_record("2026-12-19T00:00:00Z")
            with patch.object(
                runner, "preflight_live",
                return_value=(plan, record, {"remaining_cny": "100.00"}),
            ), patch("builtins.print"):
                result = runner.execute(
                    output, authorized=True,
                    key_reader=lambda: "injected-test-key",
                    client_factory=Client,
                )
            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["summary"]["generated"], 12)
            self.assertEqual(result["summary"]["reviewer_accepted"], 12)
            self.assertEqual(len(result["requests"]), 24)
            self.assertTrue(output.is_file())


if __name__ == "__main__":
    unittest.main()

