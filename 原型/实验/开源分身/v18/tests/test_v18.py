from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest


V18 = Path(__file__).resolve().parents[1]
OPEN_AGENT = V18.parent
PROTOTYPE = V18.parents[2]
V16 = OPEN_AGENT / "v16"
V17 = OPEN_AGENT / "v17"
for path in (PROTOTYPE, OPEN_AGENT / "v8", OPEN_AGENT / "v9", V16, V17, V18):
    sys.path.insert(0, str(path))

from integration import (
    DATASET,
    DEFAULT_CACHED_SEMANTIC_REPORT,
    build_semantic_workload,
    run_cached_full_chain,
    semantic_index_from_judgments,
)
from audit import serialize_semantic_judgments
from semantic_judgment import SemanticFieldJudgment


class SemanticWorkloadTests(unittest.TestCase):
    def test_workload_contains_one_gold_and_one_mutation_per_case(self):
        workload = build_semantic_workload(DATASET)

        self.assertEqual(len(workload.rows), 36)
        self.assertEqual(workload.supported_pair_count, 18)
        self.assertEqual(
            sum(row["expected"] == "unsupported" for row in workload.expectations.values()),
            18,
        )
        self.assertEqual(
            len({row["mutation_field"] for row in workload.expectations.values()
                 if row["expected"] == "unsupported"}),
            8,
        )

    def test_semantic_index_rejects_missing_pair(self):
        workload = build_semantic_workload(DATASET)
        judgments = [
            SemanticFieldJudgment(
                row_id=row.row_id,
                verdict=(
                    "support"
                    if workload.expectations[row.row_id]["expected"] == "supported"
                    else "contradict"
                ),
                mismatched_fields=(
                    ()
                    if workload.expectations[row.row_id]["expected"] == "supported"
                    else (workload.expectations[row.row_id]["mutation_field"],)
                ),
                support_quote=row.source if workload.expectations[row.row_id]["expected"] == "supported" else "",
                reason="test",
            )
            for row in workload.rows[:-1]
        ]
        with self.assertRaises(ValueError):
            semantic_index_from_judgments(judgments, workload)

    def test_complete_judgments_map_to_all_gold_pairs(self):
        workload = build_semantic_workload(DATASET)
        judgments = [
            SemanticFieldJudgment(
                row_id=row.row_id,
                verdict=(
                    "support"
                    if workload.expectations[row.row_id]["expected"] == "supported"
                    else "contradict"
                ),
                mismatched_fields=(
                    ()
                    if workload.expectations[row.row_id]["expected"] == "supported"
                    else (workload.expectations[row.row_id]["mutation_field"],)
                ),
                support_quote=(
                    row.source
                    if workload.expectations[row.row_id]["expected"] == "supported"
                    else ""
                ),
                reason="test",
            )
            for row in workload.rows
        ]

        semantic_index = semantic_index_from_judgments(judgments, workload)

        self.assertEqual(len(semantic_index), 18)

    def test_cached_replay_reaches_full_chain(self):
        semantic_index, report = run_cached_full_chain(
            dataset_path=DATASET,
            semantic_report_path=DEFAULT_CACHED_SEMANTIC_REPORT,
        )

        self.assertEqual(len(semantic_index), 18)
        self.assertEqual(report["summary"]["exact_items"], 18)
        self.assertEqual(report["summary"]["false_support_items"], 0)
        self.assertEqual(report["summary"]["missed_support_items"], 0)
        self.assertEqual(report["summary"]["condition_probe_exact"], 6)
        self.assertEqual(report["summary"]["deepseek_api_requests"], 0)

    def test_semantic_audit_persists_only_validated_judgment_fields(self):
        judgments = (
            SemanticFieldJudgment(
                row_id="row-b",
                verdict="contradict",
                mismatched_fields=("weekday",),
                support_quote="周四",
                reason="星期不一致",
            ),
            SemanticFieldJudgment(
                row_id="row-a",
                verdict="support",
                mismatched_fields=(),
                support_quote="床铺只给自己使用",
                reason="字段一致",
            ),
        )

        rows = serialize_semantic_judgments(judgments)

        self.assertEqual([row["row_id"] for row in rows], ["row-a", "row-b"])
        self.assertEqual(set(rows[0]), {
            "row_id",
            "verdict",
            "mismatched_fields",
            "support_quote",
            "reason",
        })
        self.assertNotIn("source", rows[0])
        self.assertNotIn("raw", rows[0])


if __name__ == "__main__":
    unittest.main()
