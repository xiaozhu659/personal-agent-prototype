from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

EXPERIMENT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EXPERIMENT))

import reranker_retrieval_diagnostic as diagnostic


class RerankerRetrievalDiagnosticTests(unittest.TestCase):
    def test_freeze_payload_records_production_hashes_and_parameters(self) -> None:
        payload = diagnostic._freeze_payload()

        self.assertEqual(
            set(payload["production_files"]),
            {"retrieval.py", "local_reranker.py"},
        )
        self.assertTrue(all(
            len(value) == 64 for value in payload["production_files"].values()
        ))
        self.assertEqual(
            payload["parameters"],
            {
                "semantic_recall_limit": 8,
                "support_accept_score": 0.8,
            },
        )

    def test_one_shot_marker_cannot_be_claimed_twice(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "validation.json"
            marker = diagnostic._claim_one_shot_marker(output, "A" * 64)
            persisted = json.loads(marker.read_text(encoding="utf-8"))

            self.assertEqual(persisted["dataset_sha256"], "A" * 64)
            with self.assertRaisesRegex(ValueError, "already exists"):
                diagnostic._claim_one_shot_marker(output, "A" * 64)


if __name__ == "__main__":
    unittest.main(verbosity=2)
