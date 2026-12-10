from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest


V16 = Path(__file__).resolve().parents[1]
PROTOTYPE = V16.parents[2]
for path in (PROTOTYPE, V16.parent / "v8", V16.parent / "v9", V16):
    sys.path.insert(0, str(path))

from run_fresh_semantic_judge import (
    FIXTURE_PURPOSE,
    FIXTURE_VERSION,
    FreshFixtureError,
    _claim_marker,
    code_hashes,
    load_fresh_fixture,
    verify_freeze,
)


def _fact(source_span: str) -> dict:
    return {
        "kind": "lighting",
        "subject": "dorm",
        "predicate": "main_light",
        "object": "off",
        "polarity": True,
        "status": "current",
        "weekday": 0,
        "clock_minutes": 1420,
        "quantity": None,
        "unit": "",
        "source_span": source_span,
    }


def _fixture() -> dict:
    source = "周一23:40，宿舍主灯已经关闭。"
    return {
        "version": FIXTURE_VERSION,
        "purpose": FIXTURE_PURPOSE,
        "synthetic_only": True,
        "one_shot": True,
        "rows": [
            {
                "id": "fresh-gold",
                "group": "gold",
                "source": source,
                "fact": _fact(source),
                "expected": "supported",
                "mutation_field": "",
            },
            {
                "id": "fresh-wrong",
                "group": "field_mutation",
                "source": source,
                "fact": {**_fact(source), "polarity": False},
                "expected": "unsupported",
                "mutation_field": "polarity",
            },
        ],
    }


class FreshSemanticFixtureTests(unittest.TestCase):
    def test_fresh_fixture_requires_synthetic_one_shot_verbatim_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fresh.json"
            path.write_text(
                json.dumps(_fixture(), ensure_ascii=False),
                encoding="utf-8",
            )
            rows, expectations = load_fresh_fixture(path)

        self.assertEqual(len(rows), 2)
        self.assertEqual(expectations["fresh-gold"]["expected"], "supported")
        self.assertEqual(expectations["fresh-wrong"]["mutation_field"], "polarity")

        raw = _fixture()
        raw["one_shot"] = False
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fresh.json"
            path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(FreshFixtureError):
                load_fresh_fixture(path)

    def test_non_verbatim_source_is_rejected(self):
        raw = _fixture()
        raw["rows"][0]["fact"]["source_span"] = "主灯关闭"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fresh.json"
            path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(FreshFixtureError):
                load_fresh_fixture(path)

    def test_freeze_manifest_rejects_code_drift(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "freeze.json"
            manifest = {
                "format": "v16-strict-semantic-code-freeze-v1",
                "frozen": True,
                "code_files": code_hashes(),
            }
            path.write_text(json.dumps(manifest), encoding="utf-8")
            self.assertEqual(verify_freeze(path)["frozen"], True)

            manifest["code_files"] = dict(manifest["code_files"])
            manifest["code_files"]["changed.py"] = "0" * 64
            path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(FreshFixtureError):
                verify_freeze(path)

    def test_one_shot_marker_cannot_be_reused(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "marker"
            _claim_marker(path, dataset_sha256="A" * 64)
            with self.assertRaises(FileExistsError):
                _claim_marker(path, dataset_sha256="A" * 64)


if __name__ == "__main__":
    unittest.main()
