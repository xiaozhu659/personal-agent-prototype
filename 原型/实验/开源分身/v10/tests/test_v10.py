from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import unittest


V10 = Path(__file__).resolve().parents[1]
PROTOTYPE = V10.parents[2]
sys.path.insert(0, str(PROTOTYPE))
sys.path.insert(0, str(V10))

from evaluate import DEFAULT_DEV_DATASET, evaluate_dataset
from records import V10RecordSupport, evaluate_record_support_v10, load_v10_records
from structured_models import ScenarioFact
from time_window import TimeWindowSpec, evaluate_time_window


def _fact(
    *,
    clock_minutes: int | None,
    weekday: int | None = None,
    status: str = "current",
) -> ScenarioFact:
    return ScenarioFact.from_mapping(
        {
            "kind": "lighting",
            "subject": "dorm",
            "predicate": "main_light",
            "object": "on",
            "polarity": True,
            "status": status,
            "clock_minutes": clock_minutes,
            "weekday": weekday,
            "source_span": "主灯开启",
        }
    )


class TimeWindowTests(unittest.TestCase):
    def setUp(self):
        self.spec = TimeWindowSpec.from_mapping(
            {
                "kind": "lighting",
                "subject": "dorm",
                "predicate": "main_light",
                "object": "on",
                "polarity": True,
                "status": "current",
                "start_minutes": 1410,
                "end_minutes": 420,
                "end_day_offset": 1,
                "anchor_weekday": None,
                "timezone": "Asia/Shanghai",
            }
        )

    def test_cross_midnight_before_and_after_midnight(self):
        before = evaluate_time_window(
            self.spec,
            (_fact(clock_minutes=1420),),
            timezone="Asia/Shanghai",
        )
        after = evaluate_time_window(
            self.spec,
            (_fact(clock_minutes=5),),
            timezone="Asia/Shanghai",
        )
        self.assertEqual(before.status, "holds")
        self.assertEqual(after.status, "holds")

    def test_boundaries_are_left_closed_right_open(self):
        start = evaluate_time_window(
            self.spec,
            (_fact(clock_minutes=1410),),
            timezone="Asia/Shanghai",
        )
        end = evaluate_time_window(
            self.spec,
            (_fact(clock_minutes=420),),
            timezone="Asia/Shanghai",
        )
        self.assertEqual(start.status, "holds")
        self.assertEqual(end.status, "fails")

    def test_missing_timezone_is_unknown_not_supported(self):
        result = evaluate_time_window(
            self.spec,
            (_fact(clock_minutes=5),),
            timezone=None,
        )
        self.assertEqual(result.status, "unknown")

    def test_missing_clock_is_unknown_not_fails(self):
        result = evaluate_time_window(
            self.spec,
            (_fact(clock_minutes=None),),
            timezone="Asia/Shanghai",
        )
        self.assertEqual(result.status, "unknown")

    def test_weekday_anchor_is_explicit(self):
        spec = TimeWindowSpec.from_mapping(
            {
                "kind": "lighting",
                "subject": "dorm",
                "predicate": "main_light",
                "object": "on",
                "polarity": True,
                "status": "current",
                "start_minutes": 1410,
                "end_minutes": 420,
                "end_day_offset": 1,
                "anchor_weekday": 5,
                "timezone": "Asia/Shanghai",
            }
        )
        matching = evaluate_time_window(
            spec,
            (_fact(clock_minutes=5, weekday=5),),
            rule_day_weekday=5,
            timezone="Asia/Shanghai",
        )
        mismatch = evaluate_time_window(
            spec,
            (_fact(clock_minutes=5, weekday=5),),
            rule_day_weekday=6,
            timezone="Asia/Shanghai",
        )
        self.assertEqual(matching.status, "holds")
        self.assertEqual(mismatch.status, "fails")

    def test_development_fixture_passes(self):
        report = evaluate_dataset(DEFAULT_DEV_DATASET)
        self.assertTrue(report["summary"]["passed"])
        self.assertEqual(report["summary"]["false_support_items"], 0)
        self.assertEqual(report["summary"]["time_window_probe_failed"], 0)

    def test_v10_entry_parser_rejects_unknown_time_window_field(self):
        row = {
            "id": "V8D-E19",
            "claim": "测试记录。",
            "scene": "大学同居室友｜学校分配宿舍，事先不能挑选室友",
            "category": "偏好",
            "status": "用户确认",
            "condition_spec": {},
            "time_window": {
                "kind": "lighting",
                "subject": "dorm",
                "predicate": "main_light",
                "object": "on",
                "polarity": True,
                "status": "current",
                "start_minutes": 1410,
                "end_minutes": 420,
                "end_day_offset": 1,
                "anchor_weekday": None,
                "timezone": "Asia/Shanghai",
                "unexpected": True,
            },
        }
        with self.assertRaises(ValueError):
            load_v10_records((row,))

    def test_condition_evidence_missing_is_insufficient(self):
        record = load_v10_records(
            (
                {
                    "id": "V8D-E19",
                    "claim": "测试记录。",
                    "scene": "大学同居室友｜学校分配宿舍，事先不能挑选室友",
                    "category": "偏好",
                    "status": "用户确认",
                    "condition_spec": {},
                    "scope_terms": ["主灯"],
                    "exclusive_scope": True,
                    "time_window": {
                        "kind": "lighting",
                        "subject": "dorm",
                        "predicate": "main_light",
                        "object": "on",
                        "polarity": True,
                        "status": "current",
                        "start_minutes": 1410,
                        "end_minutes": 420,
                        "end_day_offset": 1,
                        "anchor_weekday": None,
                        "timezone": "Asia/Shanghai",
                    },
                },
            )
        )[0]
        support = evaluate_record_support_v10(
            record,
            (),
            sources={"scene": "23:40，主灯开着。"},
            timezone="Asia/Shanghai",
        )
        self.assertIsInstance(support, V10RecordSupport)
        self.assertEqual(support.status, "INSUFFICIENT")

    def test_runner_resolves_the_v10_freeze_module(self):
        script = (
            "import sys; "
            f"sys.path.insert(0, {str(V10)!r}); "
            "import run_fresh; "
            "print(run_fresh.DEFAULT_FRESH_FREEZE.resolve())"
        )
        completed = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", "-c", script],
            cwd=PROTOTYPE,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(
            Path(completed.stdout.strip()),
            V10 / "artifacts" / "time-window-fresh-v10-freeze.json",
        )


if __name__ == "__main__":
    unittest.main()
