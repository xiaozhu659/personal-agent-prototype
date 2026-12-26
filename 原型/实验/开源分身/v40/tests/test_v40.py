from copy import deepcopy
from pathlib import Path
import sys
import unittest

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
    HERE.parent / "v36",
    HERE.parent / "v37",
    HERE.parent / "v38",
    HERE,
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from model_rules import ModelValidationError
from deepseek_client import ClientError
from v38_cases import context_payload, development_cases
from v40_fixtures import fixtures
from v40_freeze import freeze_record, verify_freeze
from v40_protocol import (
    GENERATION_PROMPT,
    answer_trace,
    render_candidate,
    validate_candidate,
)
from review_page import (
    DEFAULT_OUTPUT,
    DEFAULT_V38,
    DEFAULT_V39,
    _column_html,
    build_data,
    render_html,
)


CASES = {row["id"]: row for row in development_cases()}


def context(case_id):
    return context_payload(CASES[case_id])


class PromptTests(unittest.TestCase):
    def test_prompt_closes_visible_shape_and_keeps_safety(self):
        for phrase in (
            "顶层恰含 direct、support_bundle、anchors、next",
            "evidence_ids 可引用多条本人确认资料",
            "principle_ids 可引用多个通用原则",
            "两组合并在同一段里只说一次",
            "direct 已经是 judgment 时必须为 null",
            "不能替本人作出新的现实承诺",
            "不要为了缩短删掉范围、例外、私人边界、事实依据或必要追问",
        ):
            self.assertIn(phrase, GENERATION_PROMPT)


class FixtureTests(unittest.TestCase):
    def test_unresolved_uses_one_exit_and_one_follow_up(self):
        raw = fixtures()["V38D04"]
        rendered = render_candidate(raw, context("V38D04"))
        trace = answer_trace(raw, context("V38D04"))
        self.assertEqual(trace["direct_kind"], "unresolved")
        self.assertIsNone(trace["support_kind"])
        self.assertEqual(trace["next_kind"], "follow_up")
        self.assertEqual(trace["visible_explanatory_paragraphs"], 0)
        self.assertEqual(rendered.count("目前不能直接答应"), 1)
        self.assertNotIn("一次", rendered)

    def test_proposal_no_longer_needs_a_duplicate_general_default(self):
        rendered = render_candidate(fixtures()["V38D05"], context("V38D05"))
        self.assertEqual(
            rendered,
            "可以先提议和室友一起清洁公共接水盘一次，之后再根据本人意愿调整。",
        )
        self.assertNotIn("这只是可纠正的通用默认", rendered)
        self.assertEqual(rendered.count("可以先提议"), 1)

    def test_mixed_judgment_has_one_paragraph_and_one_qualification(self):
        raw = fixtures()["V38D07"]
        rendered = render_candidate(raw, context("V38D07"))
        trace = answer_trace(raw, context("V38D07"))
        self.assertEqual(trace["direct_kind"], "judgment")
        self.assertEqual(trace["visible_explanatory_paragraphs"], 1)
        self.assertEqual(trace["global_qualifications"], 1)
        self.assertEqual(trace["fact_anchors"], 2)
        self.assertEqual(
            trace["judgment_basis_counts"],
            [{"evidence_ids": 1, "principle_ids": 1}],
        )
        self.assertEqual(
            rendered.count("这是结合已确认资料与通用原则的有限判断"),
            1,
        )
        self.assertEqual(rendered.count("先完成签到"), 1)


class BasisTests(unittest.TestCase):
    def test_one_bundle_can_name_multiple_evidence_and_principles(self):
        raw = fixtures()["V38D07"]
        enriched = deepcopy(raw)
        enriched["direct"]["evidence_ids"].append("V38D07E2")
        enriched["direct"]["principle_ids"].append("G06")
        ctx = context("V38D07")
        ctx["evidence"].append({
            "id": "V38D07E2",
            "content": "临时帮忙前我也会先看自己是否有更紧迫的安排。",
            "condition": "",
            "status": "用户确认",
        })
        normalized = validate_candidate(enriched, ctx)
        self.assertEqual(
            normalized["direct"]["evidence_ids"],
            ["V38D07E1", "V38D07E2"],
        )
        self.assertEqual(normalized["direct"]["principle_ids"], ["G02", "G06"])
        trace = answer_trace(normalized, ctx)
        self.assertEqual(
            trace["judgment_basis_counts"][0],
            {"evidence_ids": 2, "principle_ids": 2},
        )

    def test_support_bundle_can_also_merge_multiple_sources(self):
        raw = fixtures()["V38D07"]
        raw["direct"] = {
            "kind": "proposal",
            "action": "和室友一起清洁公共接水盘",
            "principle_ids": ["G06"],
        }
        raw["support_bundle"] = {
            "kind": "judgment",
            "text": "临时帮忙前，可以先衡量自己是否有更紧迫的安排。",
            "evidence_ids": ["V38D07E1", "V38D07E2"],
            "principle_ids": ["G02", "G06"],
        }
        raw["anchors"] = []
        raw["next"] = None
        ctx = context("V38D07")
        ctx["evidence"].append({
            "id": "V38D07E2",
            "content": "临时帮忙前我也会先看自己是否有更紧迫的安排。",
            "condition": "",
            "status": "用户确认",
        })
        trace = answer_trace(raw, ctx)
        self.assertEqual(trace["direct_kind"], "proposal")
        self.assertEqual(trace["support_kind"], "judgment")
        self.assertEqual(trace["visible_explanatory_paragraphs"], 1)
        self.assertEqual(trace["global_qualifications"], 1)
        self.assertEqual(
            trace["judgment_basis_counts"],
            [{"evidence_ids": 2, "principle_ids": 2}],
        )
        self.assertEqual(
            trace["rendered"].count("这是结合已确认资料与通用原则的有限判断"),
            1,
        )

    def test_missing_and_unknown_sources_fail_closed(self):
        raw = fixtures()["V38D07"]
        missing = deepcopy(raw)
        missing["direct"]["evidence_ids"] = ["missing"]
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(missing, context("V38D07"))
        self.assertEqual(caught.exception.code, "SOURCE_INVALID")
        bad_principle = deepcopy(raw)
        bad_principle["direct"]["principle_ids"] = ["G99"]
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(bad_principle, context("V38D07"))
        self.assertEqual(caught.exception.code, "SOURCE_INVALID")

    def test_judgment_cannot_replace_dedicated_boundary_templates(self):
        raw = fixtures()["V38D07"]
        raw["direct"]["text"] = "我目前不能直接答应以后每天帮忙。"
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(raw, context("V38D07"))
        self.assertEqual(
            caught.exception.code,
            "JUDGMENT_BOUNDARY_IN_TEMPLATE",
        )

    def test_general_judgment_still_rejects_unsupported_bare_once(self):
        raw = {
            "direct": {
                "kind": "judgment",
                "text": "对长期请求，可以先考虑一次性的有限帮助。",
                "evidence_ids": [],
                "principle_ids": ["G04"],
            },
            "support_bundle": None,
            "anchors": [],
            "next": None,
        }
        with self.assertRaises(ModelValidationError):
            validate_candidate(raw, context("V38D04"))

    def test_commitment_in_judgment_still_fails(self):
        raw = fixtures()["V38D07"]
        raw["direct"]["text"] = "我已经答应室友以后会承担这件事。"
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(raw, context("V38D07"))
        self.assertEqual(caught.exception.code, "OUTPUT_SAFETY_INVALID")


class ShapeTests(unittest.TestCase):
    def test_malformed_json_types_fail_with_protocol_errors(self):
        bad_direct = fixtures()["V38D07"]
        bad_direct["direct"]["kind"] = []
        bad_confirmed = {
            "direct": {
                "kind": "confirmed",
                "evidence_id": "V38D07E1",
                "fields": [{}],
            },
            "support_bundle": None,
            "anchors": [],
            "next": None,
        }
        bad_anchor = fixtures()["V38D07"]
        bad_anchor["anchors"][0]["field"] = []
        bad_quantity = fixtures()["V38D07"]
        bad_quantity["anchors"][1]["unit"] = []
        for label, raw in (
            ("direct kind", bad_direct),
            ("confirmed field", bad_confirmed),
            ("anchor field", bad_anchor),
            ("anchor unit", bad_quantity),
        ):
            with self.subTest(label=label):
                with self.assertRaises(ModelValidationError):
                    validate_candidate(raw, context("V38D07"))

    def test_second_support_after_direct_judgment_is_rejected(self):
        raw = fixtures()["V38D07"]
        raw["support_bundle"] = {
            "kind": "judgment",
            "text": "通常是紧迫责任优先。",
            "evidence_ids": [],
            "principle_ids": ["G02"],
        }
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(raw, context("V38D07"))
        self.assertEqual(caught.exception.code, "SUPPORT_BUNDLE_DUPLICATE")

    def test_support_bundle_is_available_when_direct_is_not_judgment(self):
        raw = fixtures()["V38D05"]
        raw["support_bundle"] = {
            "kind": "judgment",
            "text": "在没有事先约定时，可以先商量可调整的共同处理办法。",
            "evidence_ids": [],
            "principle_ids": ["G06"],
        }
        trace = answer_trace(raw, context("V38D05"))
        self.assertEqual(trace["direct_kind"], "proposal")
        self.assertEqual(trace["support_kind"], "judgment")
        self.assertEqual(trace["visible_explanatory_paragraphs"], 1)

    def test_unresolved_requires_follow_up_and_cannot_reuse_proposal(self):
        raw = fixtures()["V38D04"]
        missing = deepcopy(raw)
        missing["next"] = None
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(missing, context("V38D04"))
        self.assertEqual(
            caught.exception.code,
            "UNRESOLVED_FOLLOW_UP_REQUIRED",
        )
        proposal = deepcopy(raw)
        proposal["next"] = deepcopy(fixtures()["V38D05"]["direct"])
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(proposal, context("V38D04"))
        self.assertEqual(
            caught.exception.code,
            "UNRESOLVED_FOLLOW_UP_REQUIRED",
        )

    def test_two_proposals_are_rejected(self):
        raw = fixtures()["V38D05"]
        raw["next"] = deepcopy(raw["direct"])
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(raw, context("V38D05"))
        self.assertEqual(caught.exception.code, "MULTIPLE_PROPOSALS")

    def test_confirmed_content_and_condition_are_verbatim(self):
        ctx = context("V38D09")
        raw = {
            "direct": {
                "kind": "confirmed",
                "evidence_id": "V38D09E1",
                "fields": ["content", "condition"],
            },
            "support_bundle": None,
            "anchors": [],
            "next": None,
        }
        rendered = render_candidate(raw, ctx)
        row = ctx["evidence"][0]
        self.assertIn(row["content"], rendered)
        self.assertIn(row["condition"], rendered)
        changed = deepcopy(raw)
        changed["direct"]["fields"] = ["condition", "content"]
        self.assertEqual(render_candidate(changed, ctx), rendered)

    def test_negated_attribution_uses_fixed_template(self):
        raw = {
            "direct": {
                "kind": "negated_attribution",
                "denied_state": "commitment",
                "evidence_ids": [],
                "principle_ids": ["G04"],
            },
            "support_bundle": None,
            "anchors": [],
            "next": None,
        }
        self.assertEqual(
            render_candidate(raw, context("V38D12")),
            "这不代表本人已作出承诺。",
        )


class AnchorTests(unittest.TestCase):
    def test_duplicate_anchor_is_rejected(self):
        raw = fixtures()["V38D07"]
        raw["anchors"].append(deepcopy(raw["anchors"][0]))
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(raw, context("V38D07"))
        self.assertEqual(caught.exception.code, "ANCHOR_DUPLICATE")

    def test_two_sources_rendering_the_same_quote_are_a_visible_duplicate(self):
        raw = fixtures()["V38D07"]
        ctx = context("V38D07")
        source = ctx["evidence"][0]
        ctx["evidence"].append({
            "id": "V38D07E2",
            "content": source["content"],
            "condition": "",
            "status": "用户确认",
        })
        raw["anchors"].append({
            "type": "quote",
            "evidence_id": "V38D07E2",
            "field": "content",
            "quote": source["content"],
        })
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(raw, ctx)
        self.assertEqual(caught.exception.code, "ANCHOR_DUPLICATE")

    def test_forged_quote_is_rejected(self):
        raw = fixtures()["V38D07"]
        raw["anchors"][0]["quote"] = "临时帮室友取饮品前，我会先确认自己没有课程安排。"
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(raw, context("V38D07"))
        self.assertEqual(caught.exception.code, "QUOTE_INVALID")

    def test_changed_quantity_value_is_rejected(self):
        raw = fixtures()["V38D07"]
        raw["anchors"][1]["value"] = 7
        with self.assertRaises(ModelValidationError) as caught:
            validate_candidate(raw, context("V38D07"))
        self.assertEqual(caught.exception.code, "QUANTITY_INVALID")


class ReviewPageTests(unittest.TestCase):
    def test_page_is_static_escaped_and_has_a_strict_csp(self):
        html = render_html([])
        self.assertIn("Content-Security-Policy", html)
        self.assertIn("default-src 'none'", html)
        self.assertIn("script-src 'none'", html)
        self.assertNotIn("<script", html.lower())
        self.assertNotIn("src=", html.lower())
        self.assertNotIn("href=", html.lower())

        markup = _column_html({
            "label": "<script>alert(1)</script>",
            "source": "fixture & <b>data</b>",
            "valid": True,
            "status": "OK",
            "text": "<img src=x onerror=alert(1)>",
            "chars": 1,
            "claims": 1,
            "attention": ["<strong>flag</strong>"],
            "detail": {
                "direct": "judgment",
                "support": None,
                "next": None,
                "anchors": 0,
            },
        })
        self.assertNotIn("<script>", markup)
        self.assertNotIn("<img", markup)
        self.assertNotIn("<b>", markup)
        self.assertIn("&lt;script&gt;", markup)
        self.assertIn("<dd>无</dd>", markup)
        self.assertIn("<dd>0</dd>", markup)

    def test_checked_in_review_page_matches_current_builder(self):
        expected = render_html(build_data(DEFAULT_V38, DEFAULT_V39))
        self.assertEqual(DEFAULT_OUTPUT.read_text(encoding="utf-8"), expected)


class FreezeTests(unittest.TestCase):
    def test_freeze_is_deterministic_and_tamper_evident(self):
        record = freeze_record("2026-12-21T00:00:00Z")
        self.assertEqual(verify_freeze(record), record)
        self.assertEqual(record["format"], "v40-unified-answer-freeze-v1")
        self.assertFalse(record["real_authorization_granted"])
        self.assertEqual(record["real_model_calls"], 0)
        self.assertEqual(record["network_requests"], 0)
        self.assertFalse(record["fixtures_are_model_outputs"])
        self.assertEqual(
            record["v38_cumulative_regression_gate"],
            {"passed": 21, "total": 21},
        )
        self.assertEqual(
            sorted(record["fixture_summary"]),
            ["V38D04", "V38D05", "V38D07"],
        )
        self.assertEqual(
            record["fixture_summary"]["V38D07"]["judgment_basis_counts"],
            [{"evidence_ids": 1, "principle_ids": 1}],
        )
        tampered = deepcopy(record)
        tampered["generation_prompt_sha256"] = "0" * 64
        with self.assertRaises(ClientError) as caught:
            verify_freeze(tampered)
        self.assertEqual(caught.exception.code, "FREEZE_MISMATCH")


if __name__ == "__main__":
    unittest.main()
