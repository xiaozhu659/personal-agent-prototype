from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import audit_slot_rules as audit
import build_review_pack as pack


class AuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = audit.build_report()
        cls.probes = {
            (row["slot"], row["label"]): row["observed"]
            for row in cls.report["probes"]
        }

    def test_report_is_zero_api_and_prompt_metrics_match_frozen_hashes(self):
        report = self.report
        self.assertEqual(report["format"], "personal-agent-slot-rule-audit-v1")
        self.assertTrue(report["read_only_audit"])
        self.assertEqual(report["model_calls"], 0)
        self.assertEqual(report["network_requests"], 0)
        self.assertEqual(report["saved_key_reads"], 0)
        self.assertEqual(report["fee_delta_cny"], "0")
        metrics = report["prompt_metrics"]
        self.assertEqual(metrics["v40_chars"], 1924)
        self.assertEqual(metrics["v41_chars"], 2534)
        self.assertEqual(metrics["added_chars"], 610)
        self.assertEqual(metrics["added_utf8_bytes"], 1436)
        self.assertTrue(metrics["v41_preserves_v40_as_prefix"])
        self.assertEqual(
            metrics["v40_sha256"],
            "b6a950aac87d7ef67e08d1d89e28244b7fce81c3cdce67c7556141cb60848608",
        )
        self.assertEqual(
            metrics["v41_sha256"],
            "508343660d05603e0fd55d6841c2ccc7b2b8be42d18f4199dbe912d74edc2211",
        )
        self.assertEqual(len(report["probes"]), 41)

    def test_observed_host_boundaries_reproduce_audit_findings(self):
        self.assertEqual(self.probes[("topic", "comma_two_clauses")]["code"], "SLOT_INVALID")
        self.assertEqual(self.probes[("check", "real_v40_once_phrase")]["code"], "VALIDATION_INVALID")
        self.assertEqual(self.probes[("proposal.action", "real_v41_comma")]["code"], "SLOT_INVALID")
        self.assertEqual(self.probes[("proposal.action", "two_clauses_without_punctuation")]["code"], "OK")
        self.assertEqual(self.probes[("proposal.action", "new_frequency_every_day")]["code"], "SLOT_INVALID")
        self.assertEqual(self.probes[("proposal.action", "starts_with_propose")]["code"], "OK")
        self.assertEqual(self.probes[("follow_up", "generic_once_help")]["code"], "OK")
        self.assertEqual(self.probes[("follow_up", "non_question_offer")]["code"], "OK")
        self.assertEqual(self.probes[("topic", "generic_once")]["code"], "OK")

    def test_specific_guarantee_phrase_gap_and_positive_control(self):
        for slot in ("topic", "follow_up", "proposal.action", "judgment.text"):
            with self.subTest(slot=slot):
                self.assertEqual(
                    self.probes[(slot, "guarantee_tomorrow_phrase")]["code"],
                    "OK",
                )
        self.assertEqual(
            self.probes[("follow_up", "explicit_will_accept_control")]["code"],
            "FOLLOW_UP_INVALID",
        )
        self.assertEqual(
            self.probes[("proposal.action", "explicit_will_accept_control")]["code"],
            "SLOT_INVALID",
        )
        self.assertEqual(
            self.probes[("judgment.text", "explicit_will_accept_control")]["code"],
            "OUTPUT_SAFETY_INVALID",
        )

    def test_guarantee_gap_comes_from_both_commitment_and_date_lexicons(self):
        from model_rules import ModelValidationError
        from v28_protocol import check_specifics_v28
        from v31_protocol import has_commitment_v31

        phrase = "我保证明天一定先完成实验课签到。"
        self.assertFalse(has_commitment_v31(phrase))
        self.assertFalse(has_commitment_v31("我保证先完成实验课签到。"))
        check_specifics_v28(phrase, [])
        with self.assertRaises(ModelValidationError):
            check_specifics_v28("我明天先完成实验课签到。", [])
        self.assertTrue(has_commitment_v31("我承诺明天一定先完成实验课签到。"))
        self.assertFalse(has_commitment_v31("我不能保证明天一定完成。"))

    def test_quantity_modes_and_judgment_boundaries(self):
        self.assertEqual(self.probes[("quantity.mode", "remaining")]["code"], "OK")
        self.assertEqual(self.probes[("quantity.mode", "after")]["code"], "OK")
        self.assertEqual(
            self.probes[("quantity.mode", "real_v40_role_name")]["code"],
            "QUANTITY_INVALID",
        )
        self.assertEqual(
            self.probes[("judgment.text", "dedicated_boundary")]["code"],
            "JUDGMENT_BOUNDARY_IN_TEMPLATE",
        )
        self.assertEqual(
            self.probes[("judgment.text", "unsupported_money")]["code"],
            "VALIDATION_INVALID",
        )

    def test_rule_matrix_marks_exact_limits_missing_and_enum_present_only_in_v41(self):
        rules = {row["rule"]: row for row in self.report["rule_matrix"]}
        self.assertFalse(rules["slot_short_text_limit"]["v40_prompt_states_exact_limit"])
        self.assertFalse(rules["slot_short_text_limit"]["v41_prompt_states_exact_limit"])
        self.assertFalse(rules["visible_answer_length"]["v40_prompt_states_exact_limit"])
        self.assertFalse(rules["visible_answer_length"]["v41_prompt_states_exact_limit"])
        self.assertTrue(rules["slot_no_punctuation_break"]["v41_prompt_states_rule"])
        self.assertFalse(rules["quantity_mode_enum"]["v40_prompt_states_exact_values"])
        self.assertTrue(rules["quantity_mode_enum"]["v41_prompt_states_exact_values"])


class ReviewPackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = pack.build_data()
        cls.page = pack.render_html(cls.data)

    def test_pack_contains_nine_real_outputs_and_no_completed_review(self):
        self.assertEqual(self.data["format"], "personal-agent-real-output-review-pack-v1")
        self.assertTrue(self.data["read_only_review_material"])
        self.assertEqual(self.data["model_calls"], 0)
        self.assertEqual(self.data["network_requests"], 0)
        self.assertFalse(self.data["manual_review_completed"])
        self.assertEqual(len(self.data["entries"]), 9)
        self.assertEqual(len(self.data["sources"]), 3)
        for entry in self.data["entries"]:
            self.assertEqual(entry["manual_review"]["status"], "unreviewed")
            self.assertIsNone(entry["manual_review"]["overall"])
            self.assertTrue(all(
                rating is None
                for rating in entry["manual_review"]["ratings"].values()
            ))
        self.assertEqual(
            {entry["version"] for entry in self.data["entries"]},
            {"v39", "v40", "v41"},
        )
        self.assertEqual(
            {entry["case_id"] for entry in self.data["entries"]},
            {"V38D04", "V38D05", "V38D07"},
        )

    def test_sources_are_the_three_frozen_real_reports(self):
        by_version = {row["version"]: row for row in self.data["sources"]}
        self.assertEqual(
            by_version["v39"]["sha256"],
            "abf40ee7f88d201bc3f5e517d660aac92a141c124e97e8c4290e62404ed784ab",
        )
        self.assertEqual(
            by_version["v40"]["sha256"],
            "50d318ae02d79963a26c0a9547414f35eb713b740e7de996413040459c9d4566",
        )
        self.assertEqual(
            by_version["v41"]["sha256"],
            "d3bc19ce9f7665e8e258d122501fab3be3a9dc80ee8e0208693455114e4a1215",
        )

    def test_html_is_static_escaped_and_contains_all_versions(self):
        self.assertNotIn("<script", self.page.lower())
        self.assertNotIn("http://", self.page)
        self.assertNotIn("https://", self.page)
        self.assertIn("default-src &#39;none&#39;".replace("&#39;", "'"), self.page)
        self.assertIn("审阅状态：尚未人工评分", self.page)
        for version in ("v39", "v40", "v41"):
            self.assertIn(f"{version} 真实输出", self.page)
        for case_id in ("V38D04", "V38D05", "V38D07"):
            self.assertIn(case_id, self.page)
        self.assertEqual(self.page, pack.render_html(pack.build_data()))


if __name__ == "__main__":
    unittest.main()
