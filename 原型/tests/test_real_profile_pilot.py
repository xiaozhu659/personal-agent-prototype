from __future__ import annotations

from contextlib import nullcontext, redirect_stdout
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import Answer, MODEL_PASSED, ModelOutcome
import run_real_profile_pilot as real_profile_pilot
import run_stage_c


class RealProfilePilotTests(unittest.TestCase):
    def test_question_file_has_five_fixed_non_holdout_categories(self):
        questions = real_profile_pilot.read_pilot_questions()
        self.assertEqual(
            [question["id"] for question in questions],
            ["P01", "P02", "P03", "P04", "P05"],
        )
        self.assertEqual(
            [question["category"] for question in questions],
            list(run_stage_c.CATEGORIES),
        )
        self.assertTrue(all(question["tag"] == "真实画像小样" for question in questions))

    def test_default_dry_run_does_not_load_model_or_read_profile(self):
        output = io.StringIO()
        with (
            patch.object(
                real_profile_pilot,
                "load_local_retrieval_provider",
                side_effect=AssertionError("model load"),
            ),
            patch.object(
                real_profile_pilot,
                "frozen_readonly_copy",
                side_effect=AssertionError("profile read"),
            ),
            redirect_stdout(output),
        ):
            result = real_profile_pilot.main([])
        self.assertEqual(result, 0)
        self.assertIn("profile_reads=0", output.getvalue())
        self.assertIn("requests=0", output.getvalue())

    def test_list_mode_does_not_load_model_or_read_profile(self):
        output = io.StringIO()
        with (
            patch.object(
                real_profile_pilot,
                "load_local_retrieval_provider",
                side_effect=AssertionError("model load"),
            ),
            patch.object(
                real_profile_pilot,
                "frozen_readonly_copy",
                side_effect=AssertionError("profile read"),
            ),
            redirect_stdout(output),
        ):
            result = real_profile_pilot.main(["--list"])
        self.assertEqual(result, 0)
        self.assertIn("P01 [个人事实]", output.getvalue())
        self.assertIn("P05 [画像里没有答案的未知题]", output.getvalue())

    def test_pilot_question_ids_survive_local_log_sanitizing(self):
        self.assertEqual(run_stage_c._safe_question_id("P01"), "P01")
        self.assertEqual(run_stage_c._safe_question_id("P05"), "P05")

    def test_revealed_conditions_use_separate_pilot_log(self):
        class FakeAdapter:
            ledger = None
            last_metadata = {}

        def fake_pair(_stores, _question, _view, *, call_order, on_condition,
                      on_result, **_kwargs):
            answer = Answer("试点答复", [], outcome=ModelOutcome(MODEL_PASSED))
            for condition in call_order:
                on_condition(condition)
                on_result(condition, answer, {})
            return {}

        question = {
            "id": "P01",
            "category": "个人事实",
            "text": "虚构小样问题",
            "tag": "真实画像小样",
        }
        with tempfile.TemporaryDirectory() as temp:
            log_path = Path(temp) / "pilot.jsonl"
            output = io.StringIO()
            with (
                patch.object(run_stage_c, "external_settings_disabled", return_value=True),
                patch.object(run_stage_c, "frozen_readonly_copy",
                             return_value=nullcontext([])),
                patch.object(run_stage_c, "StageCEvaluationAdapter",
                             return_value=FakeAdapter()),
                patch.object(run_stage_c, "answer_stage_c_pair", side_effect=fake_pair),
                redirect_stdout(output),
            ):
                summary = run_stage_c.run_live(
                    [question],
                    "fictional-key",
                    Path(temp) / "unused-ledger.json",
                    order_factory=lambda: (
                        ["甲", "乙"], {"甲": "K", "乙": "R"},
                    ),
                    run_log_path=log_path,
                    reveal_conditions=True,
                )
            self.assertEqual(summary.completed_questions, 1)
            self.assertIn("P01 [甲-无画像]", output.getvalue())
            self.assertIn("P01 [乙-有画像]", output.getvalue())
            self.assertTrue(log_path.is_file())

    def test_live_answers_can_be_buffered_and_rendered_together(self):
        class FakeAdapter:
            ledger = None
            last_metadata = {}

        def fake_pair(_stores, _question, _view, *, call_order, on_condition,
                      on_result, **_kwargs):
            for index, condition in enumerate(call_order):
                answer = Answer(f"集中答复{index}", [], outcome=ModelOutcome(MODEL_PASSED))
                on_condition(condition)
                on_result(condition, answer, {})
            return {}

        question = {
            "id": "P01",
            "category": "个人事实",
            "text": "虚构集中输出问题",
            "tag": "真实画像小样",
        }
        buffered_results = []
        live_output = io.StringIO()
        with tempfile.TemporaryDirectory() as temp:
            with (
                patch.object(run_stage_c, "external_settings_disabled", return_value=True),
                patch.object(run_stage_c, "frozen_readonly_copy",
                             return_value=nullcontext([])),
                patch.object(run_stage_c, "StageCEvaluationAdapter",
                             return_value=FakeAdapter()),
                patch.object(run_stage_c, "answer_stage_c_pair", side_effect=fake_pair),
                redirect_stdout(live_output),
            ):
                real_profile_pilot.run_live(
                    [question],
                    "fictional-key",
                    Path(temp) / "unused-ledger.json",
                    order_factory=lambda: (
                        ["甲", "乙"], {"甲": "K", "乙": "R"},
                    ),
                    run_log_path=Path(temp) / "pilot.jsonl",
                    reveal_conditions=True,
                    buffered_results=buffered_results,
                )

        self.assertNotIn("集中答复", live_output.getvalue())
        self.assertEqual([item["condition"] for item in buffered_results], ["甲", "乙"])

        rendered = io.StringIO()
        with redirect_stdout(rendered):
            real_profile_pilot._print_buffered_results([question], buffered_results)
        output = rendered.getvalue()
        self.assertLess(output.index("[甲-无画像]"), output.index("[乙-有画像]"))
        self.assertIn("[甲-无画像]", output)
        self.assertIn("[乙-有画像]", output)
        self.assertIn("集中答复0", output)
        self.assertIn("集中答复1", output)


if __name__ == "__main__":
    unittest.main()
